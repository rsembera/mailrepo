"""
MailRepo - v2-native master password change.

Re-encrypts every .eml.enc file and every stored IMAP credential under
the new password\'s derived keys, then PRAGMA-rekeys the SQLCipher DB,
then writes a new v2 salt file with the new verification token. The
session\'s in-memory keys are swapped to the new values so the running
app keeps working without forcing a logout.

This is structurally similar to the v1->v2 crypto migration in
core/migration.py, with two differences:

1. No version-byte distinction between "old key" and "new key" output —
   both are 0x02-prefixed v2. To support resumability after an interrupted
   walk, the file step tries the OLD key first, then the NEW key as a
   fallback. A file decryptable only by NEW means it was already re-
   encrypted in a previous attempt and we skip it.

2. Phase split is implicit, not marker-based. The file walk + credentials
   re-encryption happens first; the DB rekey + salt file rewrite happen
   at the end. If a crash happens between the two, recovery is restore-
   from-backup. The backup <=24h check at the top is non-overridable, same
   policy as the migration\'s Phase 2.

Halt-loud on corruption: if a file decrypts cleanly with neither the old
nor the new file_key, the function raises PasswordChangeCorruptionError
naming the specific file. We do not silently skip.
"""

import base64
import json
import os
import secrets
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator, Optional

from utils.backup import get_verified_latest_restore_point
from utils.log import get_logger

from .config import Config
from .database import Database
from .database import sqlite3 as _sqlcipher
from .encryption import (
    GCM_NONCE_LENGTH,
    GCM_TAG_LENGTH,
    Encryption,
    InvalidPasswordError,
)

log = get_logger(__name__)

# ============================================================
# EXCEPTIONS
# ============================================================


class PasswordChangeError(Exception):
    """Raised when password change cannot proceed or fails partway."""

    pass


class PasswordChangeCorruptionError(PasswordChangeError):
    """Raised when a file decrypts with neither the old nor the new key."""

    def __init__(self, filepath: str, original_error: Exception):
        self.filepath = filepath
        self.original_error = original_error
        super().__init__(
            f"Corruption detected during password change: {filepath} could "
            f"not be decrypted with either the old or the new file key. "
            f"({type(original_error).__name__}: {original_error}). Password "
            f"change halted. Restore from backup or investigate the file."
        )


# Backup-age threshold mirrors the migration\'s Phase 2 policy.
MAX_BACKUP_AGE_HOURS = 24.0


def change_master_password(
    old_password: str,
    new_password: str,
    progress_cb: Optional[Callable[[dict], None]] = None,
) -> dict:
    """Change the master password for a v2 archive.

    Walks every .eml.enc file decrypting with the old file_key and re-
    encrypting with the new one; does the same for stored credentials;
    then rekeys SQLCipher to the new db_key and rewrites the v2 salt file
    with a new verification token.

    progress_cb is called with status dicts matching the existing
    settings.js vocabulary so the frontend works without changes:
      {"status": "counting", "message": "Counting encrypted files..."}
      {"status": "counted", "total": int, "message": "Found N files"}
      {"status": "encrypting", "total": int, "current": int, "message": ...}
      {"status": "credentials", "message": "Re-encrypting credentials..."}
      {"status": "database", "message": "Rekeying database..."}
      {"status": "finalizing", "message": "Updating salt file..."}
      {"status": "complete", "message": "Password changed successfully"}

    Refuses to proceed if no backup is <=24h old (non-overridable). The
    DB rekey + salt file write window is not resumable; the backup is the
    recovery path.

    Returns a summary dict on success. Raises:
      PasswordChangeError: backup too old, wrong password, or db rekey fail.
      PasswordChangeCorruptionError: a file decrypted with neither key.
    """
    # v3 archives take a completely different route: the master key is
    # random and wrapped, so changing the password means replacing one
    # wrapper. No file walk, no database rekey, no irreversible window.
    if Encryption.is_initialized() and Encryption.salt_file_version() == 3:
        return _change_password_v3(old_password, new_password, progress_cb)

    # 1. Non-overridable backup check: recent AND verified usable on disk.
    #
    #    The manifest is a claim, not evidence. Before opening the rekey
    #    window we open every file in the newest restore chain — that is
    #    what catches a deleted backup, a truncated write, or an
    #    iCloud-evicted placeholder that still looks present to exists().
    point, problems = get_verified_latest_restore_point()
    if problems:
        detail = "; ".join(problems)
        raise PasswordChangeError(
            f"Password change refused: the most recent backup did not "
            f"verify. {detail}. The DB rekey window is not resumable; the "
            f"backup is the recovery path. Take a fresh backup and retry."
        )

    age = _restore_point_age_hours(point)
    if age is None or age > MAX_BACKUP_AGE_HOURS:
        age_repr = f"{age:.1f}h" if age is not None else "unknown age"
        raise PasswordChangeError(
            f"Password change refused: most recent verified backup is {age_repr}. "
            f"The DB rekey window is not resumable; the backup is the "
            f"recovery path. Take a fresh backup and retry."
        )

    # 2. Encryption must be unlocked (it normally is — the user is logged in).
    if not Encryption.is_unlocked():
        raise PasswordChangeError("Encryption is locked. Log in and retry.")

    # 3. Verify the old password by deriving its v2 file_key and comparing
    #    against the in-memory current key. We don\'t re-derive via salt
    #    decrypt because that would be slow; instead we derive once and
    #    check equality against what\'s already loaded.
    try:
        old_file_key = Encryption.derive_v2_file_key_for_password(old_password)
    except Exception as e:
        raise PasswordChangeError(f"Failed to derive old keys: {e}")

    if not secrets.compare_digest(old_file_key, Encryption._file_key_v2):
        raise InvalidPasswordError("Current password is incorrect.")

    # 4. Derive new keys.
    try:
        new_file_key = Encryption.derive_v2_file_key_for_password(new_password)
        new_db_key_hex = Encryption.derive_v2_db_key_for_password(new_password)
    except Exception as e:
        raise PasswordChangeError(f"Failed to derive new keys: {e}")

    if new_file_key == old_file_key:
        raise PasswordChangeError(
            "New password derives to the same keys as the old one. Choose a different password."
        )

    # 5. File walk: decrypt with old, encrypt with new, atomic replace.
    #
    #    Marked, even though the walk is resumable. A crash here leaves a
    #    mixed-key archive that OPENS FINE with the old password and then
    #    fails to decrypt scattered messages — the most confusing state
    #    this code can produce, because nothing looks broken until you
    #    open the wrong email. Re-running the change with the same two
    #    passwords heals it (each file is tried old-key-then-new-key), but
    #    only a user who knows that will try it.
    _write_interruption_marker(point, phase="file_walk")

    with Encryption.rekeying():
        # 5-6. Files and stored credentials, then a second pass that
        #      confirms everything opens under the new key.
        summary = reencrypt_archive(old_file_key, new_file_key, progress_cb)
        _finish_v2_password_change(point, new_file_key, new_db_key_hex, progress_cb)

    if progress_cb:
        progress_cb(
            {
                "status": "complete",
                "message": "Password changed successfully.",
            }
        )

    return summary


def _finish_v2_password_change(point, new_file_key, new_db_key_hex, progress_cb) -> None:
    """The irreversible tail of a v2 password change."""
    # 7. Database rekey + salt file rewrite. These two operations together
    #    form an irreversible commit point; if anything fails between them,
    #    recovery is restore-from-backup.
    #
    #    Write the interruption marker BEFORE entering the window. If we
    #    crash inside it, the next startup finds the marker and can say
    #    what actually happened. Without it, a half-rekeyed archive
    #    presents as "invalid master password" — the single most
    #    misleading message we could show someone whose password is
    #    correct and whose data is still recoverable.
    _write_interruption_marker(point)

    if progress_cb:
        progress_cb({"status": "database", "message": "Rekeying database..."})

    Database.acquire_for_migration()
    try:
        rekey_database(new_db_key_hex)

        if progress_cb:
            progress_cb({"status": "finalizing", "message": "Updating salt file..."})

        # Swap in-memory keys to new BEFORE writing salt file (write_v2_salt_file
        # uses the in-memory file_key to encrypt the verification token).
        Encryption._file_key_v2 = new_file_key
        Encryption._db_key_v2 = new_db_key_hex
        Encryption.write_v2_salt_file()
    finally:
        Database.release_after_migration()

    # Window closed successfully — the marker's job is done.
    clear_interruption_marker()


# ============================================================
# v3 PASSWORD CHANGE (rewrap)
# ============================================================


def _change_password_v3(
    old_password: str,
    new_password: str,
    progress_cb: Optional[Callable[[dict], None]] = None,
) -> dict:
    """Change the master password on a v3 archive by rewrapping the master.

    The master key is random and independent of any password, so a
    password change replaces 61 bytes in the key file and touches nothing
    else. No file walk, no SQLCipher rekey, no in-memory key changes --
    file_key and db_key derive from the master, which does not move.

    NO BACKUP GATE. The v2 gate exists because the rekey window is not
    resumable and the backup is the only recovery path. Here the entire
    operation is one atomic file replacement: after os.replace either the
    old key file is intact (old password works) or the new one is (new
    password works). There is no state in between, so requiring a fresh
    backup would be ceremony rather than protection. Note this is a
    deliberate removal, not an oversight.

    The recovery key is untouched and keeps working.
    """
    if not Encryption.is_unlocked():
        raise PasswordChangeError("Encryption is locked. Log in and retry.")

    if old_password == new_password:
        raise PasswordChangeError(
            "New password is the same as the current one. Choose a different password."
        )

    if progress_cb:
        progress_cb({"status": "counting", "message": "Verifying current password..."})

    blob = Encryption.read_salt_blob()

    # Unwrap with the old password. This both verifies the password and
    # yields the master we are about to rewrap. A wrong password fails the
    # GCM tag and raises InvalidPasswordError from here.
    master = Encryption.unwrap_master_with_password(blob, old_password)

    if progress_cb:
        progress_cb({"status": "finalizing", "message": "Updating key file..."})

    new_blob = Encryption.rewrap_password(blob, master, new_password)
    from core.keyfile_binding import record_current_tag

    record_current_tag(new_blob)
    Encryption.write_v3_salt_file(new_blob)

    if progress_cb:
        progress_cb(
            {
                "status": "complete",
                "message": "Password changed successfully.",
            }
        )

    log.info("v3 password change complete (rewrap; no re-encryption needed)")
    return {"files": 0, "credentials": 0, "rewrapped": True}


def reset_password_with_recovery_key(recovery_key: str, new_password: str) -> dict:
    """Set a new master password using only the recovery key.

    Requires NO unlocked session and grants none. The recovery key
    unwraps the master directly from the key file; the master is rewrapped
    under the new password and written back, and nothing is adopted into
    Encryption's class state.

    This replaces set_password_after_recovery(), which required the
    archive to already be unlocked by a recovery-key login. That design
    made the recovery key a way IN — a second password — which is exactly
    what a break-glass credential should not be. See
    Post_1_0_Backlog "Recovery key should reset the password, not grant a
    session".

    Raises InvalidPasswordError if the key does not open this archive,
    EncryptionError if it is malformed.
    """
    if not Encryption.is_initialized():
        raise PasswordChangeError("Encryption is not initialized.")

    if Encryption.salt_file_version() != 3:
        raise PasswordChangeError(
            "This archive predates recovery keys and cannot be opened with one."
        )

    blob = Encryption.read_salt_blob()

    # Raises InvalidPasswordError (wrong key) or EncryptionError
    # (malformed) — the caller distinguishes them for the user.
    master = Encryption.unwrap_master_with_recovery_key(blob, recovery_key)

    new_blob = Encryption.rewrap_password(blob, master, new_password)
    # Record the tag BEFORE the file lands: if we crash in between, the
    # database knows the new tag and the old file's tag is still the
    # "previous" one, so either state logs in (core/keyfile_binding.py).
    from core.keyfile_binding import record_tag_with_master

    record_tag_with_master(master, new_blob)
    Encryption.write_v3_salt_file(new_blob)

    log.info("Master password reset via recovery key (no session granted)")
    return {"files": 0, "credentials": 0, "rewrapped": True}


def rotate_recovery_key(password: str) -> str:
    """Issue a new recovery key, revoking the old one. Returns the new key.

    A printed recovery key is a second full-access credential. If it is
    lost, or ended up somewhere it should not have, it must be revocable
    without forcing a password change and without re-encrypting anything.

    Requires the current password: otherwise anyone with a live unlocked
    session could silently mint themselves a durable second key.
    """
    if not Encryption.is_initialized():
        raise PasswordChangeError("Encryption is not initialized.")

    if Encryption.salt_file_version() != 3:
        raise PasswordChangeError(
            "This archive predates recovery keys. Upgrade it before rotating one."
        )

    blob = Encryption.read_salt_blob()

    # Verifying via the password wrapper also yields the master, and fails
    # with InvalidPasswordError if the password is wrong.
    master = Encryption.unwrap_master_with_password(blob, password)

    new_recovery_key = Encryption.generate_recovery_key()
    new_blob = Encryption.rewrap_recovery_key(blob, master, new_recovery_key)
    from core.keyfile_binding import record_current_tag

    record_current_tag(new_blob)
    Encryption.write_v3_salt_file(new_blob)

    log.info("Recovery key rotated; previous key revoked")
    return new_recovery_key


# ============================================================
# FILE / CREDENTIAL REKEY HELPERS
# ============================================================


def _rekey_file(path: Path, old_key: bytes, new_key: bytes) -> bool:
    """Re-encrypt one file from old_key to new_key. Atomic replace.

    Returns True if re-encrypted, False if the file was already encrypted
    under new_key (already-migrated, skipped).

    Raises PasswordChangeCorruptionError if neither key decrypts.
    """
    with open(path, "rb") as fh:
        data = fh.read()

    # Try old key first (the common case).
    try:
        plaintext = Encryption._decrypt_v2_with_key(data, old_key)
    except Exception as old_err:
        # Fall back to new key — resumability for an interrupted previous run.
        try:
            Encryption._decrypt_v2_with_key(data, new_key)
            return False  # already migrated; skip
        except Exception:
            if _is_unreferenced_stub(path, data):
                log.warning(f"Skipping {path}: too short to hold a message and not in the archive")
                return False
            raise PasswordChangeCorruptionError(str(path), old_err)

    new_data = Encryption._encrypt_v2_with_key(plaintext, new_key)

    # Prove the new ciphertext opens to the same bytes BEFORE it replaces
    # the original. A bad encryption must never overwrite a good file.
    try:
        reopened = Encryption._decrypt_v2_with_key(new_data, new_key)
    except Exception as e:
        raise PasswordChangeError(
            f"Re-encryption self-check failed for {path}: the new ciphertext does not "
            f"decrypt ({type(e).__name__}). The original file was left untouched."
        ) from e
    if reopened != plaintext:
        raise PasswordChangeError(
            f"Re-encryption self-check failed for {path}: the new ciphertext decrypts "
            f"to different bytes. The original file was left untouched."
        )

    _atomic_write_file(path, new_data)
    return True


# The shortest thing _encrypt_v2_with_key can produce (an empty message).
_MIN_CIPHERTEXT_LENGTH = 1 + GCM_NONCE_LENGTH + GCM_TAG_LENGTH


def _is_unreferenced_stub(path: Path, data: bytes) -> bool:
    """True for a file that cannot be a message and that no row points at.

    A write that failed partway (disk full) used to leave an empty
    ``.eml.enc`` behind with no database row. It opens under no key, so
    the walk called it corruption and every rotation halted on it until
    someone deleted it by hand (code review 2026-11, #13). Only files
    shorter than the smallest possible ciphertext qualify, and only if
    the archive does not know them: anything a message row references,
    or anything long enough to have been a message, still halts loudly.
    """
    if len(data) >= _MIN_CIPHERTEXT_LENGTH:
        return False
    try:
        rel = str(Path(path).relative_to(Config.get_base_path()))
        row = Database.fetchone("SELECT 1 FROM messages WHERE filepath = ?", (rel,))
    except Exception:
        return False  # cannot tell: treat as real and let the caller halt
    return row is None


def _rekey_credentials(old_key: bytes, new_key: bytes) -> int:
    """Re-encrypt every accounts.credentials_encrypted from old_key to new_key.

    Uses the same try-old-then-new resumability pattern as _rekey_file.
    Returns the count of credentials successfully re-encrypted (skipped or
    already-new entries are excluded from the count).
    """
    rows = Database.fetchall(
        "SELECT id, credentials_encrypted FROM accounts WHERE credentials_encrypted IS NOT NULL"
    )
    count = 0
    for row in rows:
        enc_str = row["credentials_encrypted"]
        if not enc_str:
            continue
        try:
            raw = base64.urlsafe_b64decode(enc_str.encode("ascii"))
        except Exception:
            # Not something encrypt_string produced; no key will open it,
            # so there is nothing to carry across. Say so and move on.
            log.warning(f"accounts.id={row['id']}: stored credentials are not valid base64")
            continue

        # Try old key, fall back to new key for resumability.
        try:
            plaintext = Encryption._decrypt_v2_with_key(raw, old_key)
        except Exception as old_err:
            try:
                Encryption._decrypt_v2_with_key(raw, new_key)
                continue  # already migrated
            except Exception:
                raise PasswordChangeCorruptionError(f"accounts.id={row['id']}/credentials", old_err)

        new_raw = Encryption._encrypt_v2_with_key(plaintext, new_key)
        new_enc = base64.urlsafe_b64encode(new_raw).decode("ascii")
        Database.execute(
            "UPDATE accounts SET credentials_encrypted = ? WHERE id = ?",
            (new_enc, row["id"]),
        )
        count += 1
    Database.commit()
    return count


# ============================================================
# THE SHARED ENGINE: WALK, THEN CHECK
# ============================================================
#
# Master rotation, the recovery-key upgrade and the v2 password change
# all re-encrypt the whole archive and then cross a point of no return
# (database rekey + key file). They share this engine so that "check
# that the re-encryption worked" is one piece of code, not three
# (code review 2026-11; requested via the Hermanubis review).


def reencrypt_archive(
    old_file_key: bytes,
    new_file_key: bytes,
    progress_cb: Optional[Callable[[dict], None]] = None,
) -> dict:
    """Re-encrypt every archive file and credential, then verify the result.

    Resumable: a file or credential already under ``new_file_key`` is
    skipped, so an interrupted run can simply be run again.

    Returns ``{"files", "credentials", "verified", "late", "skipped"}``.
    Raises PasswordChangeCorruptionError if anything opens under neither
    key, and PasswordChangeError if a self-check fails. Either way
    nothing irreversible has happened yet.
    """
    if progress_cb:
        progress_cb({"status": "counting", "message": "Counting encrypted files..."})

    files = list(_iter_archive_files())
    total = len(files)

    if progress_cb:
        progress_cb(
            {"status": "counted", "total": total, "message": f"Found {total} encrypted files"}
        )

    for i, path in enumerate(files):
        _rekey_file(path, old_file_key, new_file_key)
        if progress_cb and ((i + 1) % 10 == 0 or (i + 1) == total):
            progress_cb(
                {
                    "status": "encrypting",
                    "total": total,
                    "current": i + 1,
                    "message": f"Re-encrypting {i + 1} of {total}...",
                }
            )

    if progress_cb:
        progress_cb({"status": "credentials", "message": "Re-encrypting account credentials..."})
    cred_count = _rekey_credentials(old_file_key, new_file_key)

    check = verify_reencryption(old_file_key, new_file_key, progress_cb)
    return {"files": total, "credentials": cred_count, **check}


def verify_reencryption(
    old_file_key: bytes,
    new_file_key: bytes,
    progress_cb: Optional[Callable[[dict], None]] = None,
) -> dict:
    """Second pass: everything on disk must open under the new key.

    The archive is listed again from disk rather than trusting the list
    the walk started with, so a message that arrived while the walk was
    running (the walk can take minutes) is found here. Such a file is
    still under the old key; it is converted now and counted as "late".
    A file under neither key halts, exactly as in the walk.

    This costs one more read-and-authenticate pass over the archive. It
    runs BEFORE the database is rekeyed, so a failure here leaves the
    archive on its old credentials and the whole operation re-runnable.
    """
    files = list(_iter_archive_files())
    total = len(files)
    late = 0
    skipped = 0

    for i, path in enumerate(files):
        with open(path, "rb") as fh:
            data = fh.read()
        try:
            Encryption._decrypt_v2_with_key(data, new_file_key)
        except Exception:
            if _is_unreferenced_stub(path, data):
                skipped += 1
            elif _rekey_file(path, old_file_key, new_file_key):  # raises if neither key opens it
                late += 1
                log.warning(f"Converted a file that appeared during re-encryption: {path}")
        if progress_cb and ((i + 1) % 50 == 0 or (i + 1) == total):
            progress_cb(
                {
                    "status": "verifying",
                    "total": total,
                    "current": i + 1,
                    "message": f"Checking {i + 1} of {total}...",
                }
            )

    # Credentials: convert anything saved meanwhile, then every row must open.
    late += _rekey_credentials(old_file_key, new_file_key)
    rows = Database.fetchall(
        "SELECT id, credentials_encrypted FROM accounts WHERE credentials_encrypted IS NOT NULL"
    )
    for row in rows:
        enc_str = row["credentials_encrypted"]
        if not enc_str:
            continue
        try:
            raw = base64.urlsafe_b64decode(enc_str.encode("ascii"))
        except Exception:
            continue  # reported by _rekey_credentials
        try:
            Encryption._decrypt_v2_with_key(raw, new_file_key)
        except Exception as e:
            raise PasswordChangeCorruptionError(f"accounts.id={row['id']}/credentials", e)

    return {"verified": total - skipped, "late": late, "skipped": skipped}


def database_opens_with(db_key_hex: str) -> bool:
    """Does this key open the database on disk? Read-only probe."""
    path = Config.get_database_path()
    if not path.exists():
        return False
    probe = _sqlcipher.connect(str(path))
    try:
        probe.execute(f"PRAGMA key = \"x'{db_key_hex}'\"")
        probe.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return True
    except Exception:  # noqa: BLE001 - any failure means "no"
        return False
    finally:
        probe.close()


def rekey_database(new_db_key_hex: str) -> None:
    """Rekey SQLCipher and prove the new key opens it.

    Call inside Database.acquire_for_migration(). The proof is a second,
    independent connection that knows only the new key: if it cannot
    read the schema, the rekey did not take, and this raises BEFORE any
    key file is written. The archive is then still described by its old
    key file, and the operation can be run again.
    """
    conn = Database.get_connection()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.execute(f"PRAGMA rekey = \"x'{new_db_key_hex}'\"")

    probe = _sqlcipher.connect(str(Config.get_database_path()))
    try:
        probe.execute(f"PRAGMA key = \"x'{new_db_key_hex}'\"")
        probe.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except Exception as e:
        raise PasswordChangeError(
            "The database did not accept its new key, so nothing further was changed: "
            "the key file still describes the old key. Log in with your current "
            f"password and run the operation again. ({type(e).__name__}: {e})"
        ) from e
    finally:
        probe.close()

    Database._db_key = new_db_key_hex


# ============================================================
# FILE SYSTEM HELPERS
# ============================================================


def _iter_archive_files() -> Iterator[Path]:
    """Yield every .eml.enc file under the archive root."""
    try:
        archive_root = Config.get_archive_path()
    except Exception:
        return
    if not archive_root.exists():
        return
    for path in archive_root.rglob("*.eml.enc"):
        if path.is_file():
            yield path


# ============================================================
# INTERRUPTION MARKER
# ============================================================
#
# The DB rekey + salt file rewrite is a non-resumable window. If the
# process dies inside it, the archive may be half-rekeyed: the DB on the
# new key, the salt file still on the old one (or vice versa). Unlock
# then fails, and the honest-looking symptom is "invalid master
# password" — which sends the user hunting for a password problem that
# does not exist, and risks them concluding their data is lost.
#
# The marker turns that into a specific, actionable message naming the
# backup that was verified immediately beforehand.


def get_interruption_marker_path() -> Path:
    return Config.get_data_path() / ".password_change_in_progress"


def _write_interruption_marker(point, phase: str = "db_rekey_and_salt_write") -> None:
    """Record that the irreversible window is open. Best-effort by design.

    Marker-write failure must not abort a password change the user has
    already authorised and which has already re-encrypted the archive —
    that would leave a worse mess than the one the marker guards against.

    The phase argument lets the v3 migration reuse this mechanism rather
    than growing a second, subtly-different one: both operations open the
    same non-resumable window and both need the next launch to explain
    itself.
    """
    try:
        payload = {
            "started_at": datetime.now().isoformat(),
            "phase": phase,
            "verified_backup": (point or {}).get("filename"),
            "verified_backup_created_at": (point or {}).get("created_at"),
        }
        _atomic_write_file(
            get_interruption_marker_path(),
            json.dumps(payload, indent=2).encode("utf-8"),
        )
    except Exception as e:
        log.warning(f"Could not write password-change interruption marker: {e}")


def clear_interruption_marker() -> None:
    """Remove the marker after the window closes cleanly."""
    try:
        get_interruption_marker_path().unlink(missing_ok=True)
    except Exception as e:
        log.warning(f"Could not clear password-change interruption marker: {e}")


def check_password_change_interrupted() -> Optional[dict]:
    """Return marker contents if a previous password change was interrupted.

    Called at startup. Returns None in the normal case.
    """
    path = get_interruption_marker_path()
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except Exception:
        # A corrupt marker still means a change was interrupted; that fact
        # matters more than the details we failed to parse.
        return {"started_at": None, "phase": "unknown", "verified_backup": None}


def describe_interrupted_password_change(marker: dict) -> str:
    """Human-readable guidance for an interrupted password change."""
    started = marker.get("started_at") or "an earlier session"
    backup = marker.get("verified_backup")

    if marker.get("phase") == "v3_migration":
        lines = [
            "A recovery-key upgrade was interrupted before it finished.",
            f"It began at {started} and stopped partway through re-encrypting",
            "the archive.",
            "",
            "What this means: some files may be encrypted under the new key and",
            "some under the old. MailRepo handles that automatically when you",
            "log in and re-run the upgrade — it detects already-converted files",
            "and skips them. Use your existing master password.",
            "",
            "If the archive will not open at all, restore from backup.",
        ]
    elif marker.get("phase") == "master_rotation":
        lines = [
            "A master-key rotation was interrupted before it finished.",
            f"It began at {started} and stopped partway through re-encrypting",
            "the archive.",
            "",
            "What this means: some of your mail may already be encrypted under",
            "the new key, and will not open until the rotation is finished.",
            "Nothing is lost. Log in with your CURRENT password and run the",
            "rotation again from Settings — already-converted files are",
            "detected and skipped. You will be given a new recovery key at the",
            "end; until then, the one you have may not work.",
            "",
            "Do not restore a backup unless the archive will not open at all; if",
            "so, use the one taken just before the rotation.",
        ]
    elif marker.get("phase") == "file_walk":
        lines = [
            "A master password change was interrupted before it finished.",
            f"It began at {started} and stopped while re-encrypting your mail.",
            "",
            "What this means: your archive still opens with your OLD password,",
            "but some messages are already encrypted under the new one and will",
            "not open until the change is completed. Nothing is lost.",
            "",
            "To finish: log in with your old password and run the password",
            "change again, using the SAME old and new passwords. Files that",
            "were already converted are detected and skipped.",
        ]
    else:
        lines = [
            "A previous master password change was interrupted before it finished.",
            f"It began at {started} and stopped inside the database rekey step.",
            "",
            "What this means: the archive may be partly re-encrypted under the new",
            "password. If the app reports an invalid password, that is a symptom of",
            "the interruption, not necessarily a wrong password — try BOTH your old",
            "and your new password before assuming anything is lost.",
            "",
            "If neither password opens the archive, restore from backup.",
        ]

    if backup:
        lines.append(f"A backup was verified immediately beforehand: {backup}")
    return "\n".join(lines)


def _restore_point_age_hours(point) -> Optional[float]:
    """Age in hours of an already-verified restore point, or None if unparseable."""
    if not point:
        return None
    try:
        created_str = point["created_at"].rstrip("Z")
        created = datetime.fromisoformat(created_str)
        return (datetime.now() - created).total_seconds() / 3600.0
    except Exception:
        return None


def _atomic_write_file(path: Path, content: bytes) -> None:
    """Crash-safe atomic file replacement.

    Same pattern as Migration._atomic_write_file: temp + fsync(file) +
    os.replace + fsync(directory). The directory fsync is the textbook
    missing step that protects against rename loss on power failure.
    """
    path = Path(path)
    tmp_path = path.with_suffix(path.suffix + ".v2tmp")
    with open(tmp_path, "wb") as fh:
        fh.write(content)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp_path, path)
    dir_fd = os.open(str(path.parent), os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)
