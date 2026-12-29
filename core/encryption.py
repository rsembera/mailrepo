"""
MailRepo - Encryption utilities.

  KDF:          Argon2id (m=256 MiB, t=6, p=1) -> 32-byte master key,
                then HKDF-Expand with domain-separated info strings
                into the file key and the SQLCipher DB key. Memory-hard,
                GPU/ASIC-resistant.
  File cipher:  AES-256-GCM with a 12-byte random nonce per file and
                the version byte bound into GCM AAD.
  File format:  [0x02][12-byte nonce][ciphertext][16-byte GCM tag]
  Salt file:    "MRC2"[32-byte salt][AES-256-GCM verification token]

The 0x02 version byte and "MRC2" magic are forward infrastructure: a
future v3 crypto migration can detect "this archive is on v2" and act
accordingly. They are NOT used to disambiguate from a legacy v1 format -
no such format exists in this codebase anymore. The v1 (PBKDF2 + Fernet)
era and its migration code were removed after every archive reached v2.
See notes/Session_Log.md for the May 29, 2026 migration; the migration
itself lives in git history as commits 7745391 / 685ebe9 / df81c9a /
4b9a9fa if it ever needs to be referenced for pattern.

Key management & threat model:
  Keys are held as class-level attributes on Encryption for the
  lifetime of an unlocked session. This is deliberate, not an
  oversight. MailRepo is architecturally single-user and
  single-archive: there is exactly one master key per process, ever,
  so module-global state models a genuinely global fact. Instance-based
  injection would not change the security posture - the keys must live
  in process memory while the archive is unlocked regardless of which
  object holds the reference, and CPython offers no reliable
  mlock/zeroize for bytes objects (the interpreter copies immutable
  data freely). Memory-disclosure attacks against the running process
  (debugger attach, /proc/<pid>/mem, swap, core dumps) are outside the
  threat model, which defends data at rest. lock() drops all key
  references when the session ends.
"""

import base64
import os
import secrets
from contextlib import contextmanager
from typing import Optional

from argon2.low_level import Type as Argon2Type
from argon2.low_level import hash_secret_raw
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF, HKDFExpand

from .config import Config

# ============================================================
# EXCEPTIONS
# ============================================================


class EncryptionError(Exception):
    """Raised when encryption/decryption fails."""

    pass


class InvalidPasswordError(Exception):
    """Raised when the master password is incorrect."""

    pass


# ============================================================
# CONSTANTS
# ============================================================

SALT_LENGTH = 32
VERIFICATION_TOKEN = b"MAILREPO_PASSWORD_OK"

# Argon2id parameters measured on the MacBook Air M4: ~750ms at t=6.
# Memory is the GPU-resistance knob; 256 MiB is invisible on machines with
# >=8 GB RAM and meaningfully raises offline cracking cost.
#
# **THESE ARE THE PRODUCTION NUMBERS AND A TEST PINS THEM** (test_kdf_cost.py).
# They are also nearly the entire runtime of the test suite, which is why
# `argon2_parameters()` below exists.
ARGON2_TIME_COST = 6  # iterations
ARGON2_MEMORY_COST = 262_144  # 256 MiB, in KiB
ARGON2_PARALLELISM = 1  # cleaner than p=2 for a latency-bound single derivation
ARGON2_KEY_LENGTH = 32

# The cheap parameters the suite runs under. Still real Argon2id, still the
# same code path, still a genuinely encrypted archive genuinely reopened —
# only the work factor changes. Nothing is mocked. (Ported from Daybook,
# August 16.)
ARGON2_FAST_TIME_COST = 1
ARGON2_FAST_MEMORY_COST = 1_024  # 1 MiB


def argon2_parameters() -> tuple[int, int, int]:
    """(time_cost, memory_cost, parallelism) for password derivation.

    WHY THIS IS A FUNCTION. At production strength every password hash
    costs most of a second, and the suite performs hundreds of them — a
    full run took ~10 minutes on the M4 and ~12 on Apollo (Session 80),
    slow enough to shape how the work gets done: suites backgrounded,
    batching, and once a run left going while another started beside it.
    The parameters are nearly the whole runtime.

    **NOT MOCKING, AND THE DISTINCTION MATTERS.** This is the same
    algorithm through the same call site with a smaller work factor: the
    archive is still encrypted by Argon2id-derived keys and still
    reopened by re-deriving them. What a lower cost stops proving is that
    the derivation is SLOW — so test_kdf_cost.py asserts the production
    numbers directly and runs a full v3 round trip at full cost.

    **BOTH VARIABLES ARE REQUIRED, AND THAT IS THE SAFETY.** The
    parameters are not recorded in the key file — unwrapping recomputes
    them from these constants — so an archive created cheaply CANNOT be
    opened at production strength, or the reverse. Getting this wrong
    does not degrade security quietly; it locks someone out of their
    archive permanently.

    So `MAILREPO_FAST_KDF` alone does nothing. `MAILREPO_DATA_DIR` must
    also be set, which throughout this project means "this is not the
    real install" — the tests set it to a per-test temp dir, and a real
    install never sets it, so a real archive cannot reach the cheap path
    however the environment is misconfigured.
    """
    if os.environ.get("MAILREPO_FAST_KDF") and os.environ.get("MAILREPO_DATA_DIR"):
        return ARGON2_FAST_TIME_COST, ARGON2_FAST_MEMORY_COST, ARGON2_PARALLELISM

    return ARGON2_TIME_COST, ARGON2_MEMORY_COST, ARGON2_PARALLELISM


# HKDF-Expand info strings. The .v2 suffix means a future v3 KDF would
# derive cryptographically distinct keys even if the master collided.
HKDF_INFO_FILE_V2 = b"mailrepo.file.v2"
HKDF_INFO_DB_V2 = b"mailrepo.db.v2"

# Wire format
SALT_MAGIC_V2 = b"MRC2"
VERSION_BYTE_V2 = 0x02
GCM_NONCE_LENGTH = 12
GCM_TAG_LENGTH = 16

# ------------------------------------------------------------
# v3 envelope encryption
# ------------------------------------------------------------
#
# v2 derives the master key directly from the password. That makes the
# password the only way in: forget it and the archive is gone, and
# changing it means re-encrypting every file because every key below it
# moves.
#
# v3 makes the master key a random 32 bytes and wraps it twice -- once
# under a password-derived KEK, once under a recovery-key-derived KEK.
# Either wrapper yields the same master, so file_key and db_key are
# unchanged and NOTHING below the master needs to know v3 exists. The
# ciphertext format of archive files is still v2; only the key file
# changes.
#
# Second-order benefit: a password change becomes a rewrap of 61 bytes
# instead of a walk over the whole archive, which removes the
# non-resumable rekey window entirely for password changes.
#
# The recovery key is generated, never user-chosen: 160 bits of entropy
# means no password-strength guessing to defend against, so HKDF is
# sufficient and unlock-by-recovery-key is instant. Argon2id would buy
# nothing against a uniformly random 160-bit secret.

SALT_MAGIC_V3 = b"MRC3"
HKDF_INFO_RECOVERY_V3 = b"mailrepo.recovery.v3"
# Backup authentication (security review 2026-09, #18): HMAC-SHA256 over
# each backup zip, keyed from the master so only the archive owner can
# produce a valid tag. Domain-separated like the other subkeys.
HKDF_INFO_BACKUP_MAC_V1 = b"mailrepo.backup-mac.v1"

MASTER_KEY_LENGTH = 32
RECOVERY_KEY_BYTES = 20  # 160 bits -> exactly 32 base32 chars, no padding
RECOVERY_KEY_GROUP = 4

# [version 1][nonce 12][ciphertext 32][tag 16]
WRAPPED_KEY_LENGTH = 1 + GCM_NONCE_LENGTH + MASTER_KEY_LENGTH + GCM_TAG_LENGTH

# MRC3 layout, fixed length:
#   0   4    magic "MRC3"
#   4   32   salt_pw    (Argon2id salt)
#   36  61   wrapped_pw (master under the password KEK)
#   97  32   salt_rk    (HKDF salt)
#   129 61   wrapped_rk (master under the recovery-key KEK)
V3_OFF_SALT_PW = len(SALT_MAGIC_V3)
V3_OFF_WRAPPED_PW = V3_OFF_SALT_PW + SALT_LENGTH
V3_OFF_SALT_RK = V3_OFF_WRAPPED_PW + WRAPPED_KEY_LENGTH
V3_OFF_WRAPPED_RK = V3_OFF_SALT_RK + SALT_LENGTH
V3_SALT_FILE_LENGTH = V3_OFF_WRAPPED_RK + WRAPPED_KEY_LENGTH

# MRC4 (security review 2026-09, #8): the MRC3 envelope with a binding.
#   0    4    magic "MRC4"
#   4    16   archive_id  (random, fixed for the archive's life)
#   20   186  body        (salt_pw ‖ wrapped_pw ‖ salt_rk ‖ wrapped_rk — MRC3 minus magic)
#   206  32   tag         HMAC-SHA256(bind_key, magic ‖ archive_id ‖ body)
#
# bind_key is HKDF-Expand(master, "mailrepo.keyfile-bind.v4"), so only a
# holder of the master can produce a tag. Two things fall out:
#   * the two wrapper halves are bound to each other: splicing last
#     month's recovery half into the live file fails the tag at unlock;
#   * the settings table records the current (and previous) tag, so a
#     whole old key file rolled back over the live one is refused at
#     login with an honest message instead of quietly working.
# Neither prevents offline use of an old file plus an old password —
# only rotating the master (rotate_master_key) does that.
SALT_MAGIC_V4 = b"MRC4"
HKDF_INFO_KEYFILE_BIND_V4 = b"mailrepo.keyfile-bind.v4"
ARCHIVE_ID_LENGTH = 16
KEYFILE_TAG_LENGTH = 32
V3_BODY_LENGTH = V3_SALT_FILE_LENGTH - len(SALT_MAGIC_V3)
V4_OFF_ARCHIVE_ID = len(SALT_MAGIC_V4)
V4_OFF_BODY = V4_OFF_ARCHIVE_ID + ARCHIVE_ID_LENGTH
V4_OFF_TAG = V4_OFF_BODY + V3_BODY_LENGTH
V4_SALT_FILE_LENGTH = V4_OFF_TAG + KEYFILE_TAG_LENGTH

# Base32 excludes 0/1/8, so these can only be typos for lookalikes.
_RECOVERY_KEY_FIXUPS = str.maketrans({"0": "O", "1": "I", "8": "B"})


# ============================================================
# MAIN CLASS
# ============================================================


class Encryption:
    """
    Master encryption manager.

    Class-level state so the rest of the app can call Encryption.encrypt()
    and Encryption.decrypt() without threading an instance through every
    call site.
    """

    _salt: Optional[bytes] = None
    _file_key_v2: Optional[bytes] = None
    _db_key_v2: Optional[str] = None

    # v3 envelope state. _master is the random master key recovered by
    # unwrapping; _salt_version records which key-file format is on disk
    # so callers (password change, migration) can branch without
    # re-reading and re-sniffing the file.
    _master: Optional[bytes] = None
    _salt_version: Optional[int] = None

    # True while a re-encryption (master rotation, recovery-key upgrade,
    # v2 password change) is walking the archive. encrypt() refuses for
    # the duration: anything encrypted now would be under the outgoing
    # key and unreadable once the new one is adopted.
    _rekey_in_progress: bool = False

    @classmethod
    @contextmanager
    def rekeying(cls):
        """Hold off new encryption, and backups, while the archive changes keys.

        A backup taken during the walk is a mix of files under two keys.
        """
        from utils.backup import backup_lock

        with backup_lock:
            cls._rekey_in_progress = True
            try:
                yield
            finally:
                cls._rekey_in_progress = False

    # ----------------------------------------------------------
    # Initialization / unlock state
    # ----------------------------------------------------------

    @classmethod
    def is_initialized(cls) -> bool:
        """True if a salt file exists on disk."""
        return Config.get_salt_path().exists()

    @classmethod
    def is_unlocked(cls) -> bool:
        """True if keys are loaded in memory."""
        return cls._file_key_v2 is not None

    _lock_hooks: list = []

    @classmethod
    def on_lock(cls, hook) -> None:
        """Register a callable run every time the archive locks.

        Used by the desktop shell to wipe decrypted viewer files: plaintext
        that outlives the keys is plaintext an attacker can read.
        """
        if hook not in cls._lock_hooks:
            cls._lock_hooks.append(hook)

    @classmethod
    def lock(cls) -> None:
        """Clear all in-memory keys."""
        cls._salt = None
        cls._file_key_v2 = None
        cls._db_key_v2 = None
        cls._master = None
        cls._salt_version = None
        for hook in list(cls._lock_hooks):
            try:
                hook()
            except Exception:  # noqa: BLE001 - a hook must never block a lock
                pass

    @classmethod
    def backup_mac_key(cls) -> Optional[bytes]:
        """Key for authenticating backup zips; None while locked."""
        if cls._master is None:
            return None
        return cls._derive_subkey_v2(cls._master, HKDF_INFO_BACKUP_MAC_V1)

    @classmethod
    def read_salt_blob(cls) -> bytes:
        """Raw bytes of the key file on disk."""
        if not cls.is_initialized():
            raise EncryptionError("Encryption not initialized. Call initialize() first.")
        with open(Config.get_salt_path(), "rb") as f:
            return f.read()

    @classmethod
    def salt_file_version(cls) -> int:
        """Which key-file format is on disk: 2 (MRC2) or 3 (MRC3/MRC4 envelope)."""
        magic = cls.read_salt_blob()[:4]
        if magic in (SALT_MAGIC_V3, SALT_MAGIC_V4):
            return 3
        if magic == SALT_MAGIC_V2:
            return 2
        raise EncryptionError(
            "Key file has no recognised magic. It may have been created by an "
            "incompatible version of MailRepo, or may be corrupt."
        )

    @classmethod
    def is_v3(cls) -> bool:
        """True if the archive on disk uses the v3 envelope (MRC3 or MRC4)."""
        return cls.salt_file_version() == 3

    @classmethod
    def key_file_is_bound(cls) -> bool:
        """True if the key file on disk is MRC4 (envelope plus binding tag)."""
        return cls.is_initialized() and cls.read_salt_blob()[:4] == SALT_MAGIC_V4

    @classmethod
    def has_recovery_key(cls) -> bool:
        """True if this archive can be opened with a recovery key.

        v2 archives cannot -- there is no second wrapper to unwrap.
        """
        try:
            return cls.is_v3()
        except EncryptionError:
            return False

    @classmethod
    def _adopt_master(cls, master: bytes, version: int, salt: Optional[bytes] = None) -> None:
        """Load a recovered master key and its subkeys into class state.

        Single place where unlock state is populated, so the v2 and v3
        paths cannot drift apart in what they set.
        """
        cls._master = master
        cls._salt_version = version
        cls._salt = salt
        cls._file_key_v2 = cls._derive_subkey_v2(master, HKDF_INFO_FILE_V2)
        cls._db_key_v2 = cls._derive_subkey_v2(master, HKDF_INFO_DB_V2).hex()

    # ----------------------------------------------------------
    # Initialize / unlock
    # ----------------------------------------------------------

    @classmethod
    def initialize(cls, password: str) -> None:
        """
        Initialize encryption for a brand-new install.

        Generates a fresh salt, derives keys via Argon2id + HKDF, writes the
        salt file with the MRC2 magic and a verification token encrypted
        under the file key.
        """
        if cls.is_initialized():
            raise EncryptionError(
                "Encryption already initialized. Use the password-change flow instead."
            )

        salt = secrets.token_bytes(SALT_LENGTH)
        master = cls._derive_master_v2(password, salt)
        file_key = cls._derive_subkey_v2(master, HKDF_INFO_FILE_V2)

        verification = cls._encrypt_v2_with_key(VERIFICATION_TOKEN, file_key)

        Config.get_data_path().mkdir(parents=True, exist_ok=True)
        cls._atomic_write_salt_file(SALT_MAGIC_V2 + salt + verification)

        cls._adopt_master(master, version=2, salt=salt)

    @classmethod
    def unlock(cls, password: str) -> bool:
        """Unlock with the master password. Raises InvalidPasswordError on mismatch.

        Handles both key-file formats. v3 unwraps the random master from
        the password wrapper; v2 derives the master from the password and
        checks the verification token. Either way the same subkeys land in
        class state, so nothing downstream needs to know which ran.
        """
        if not cls.is_initialized():
            raise EncryptionError("Encryption not initialized. Call initialize() first.")

        blob = cls.read_salt_blob()

        if blob[:4] in (SALT_MAGIC_V3, SALT_MAGIC_V4):
            master = cls.unwrap_master_with_password(blob, password)
            cls._adopt_master(master, version=3)
            return True

        if blob[:4] != SALT_MAGIC_V2:
            raise EncryptionError(
                "Salt file is missing the MRC2 magic. This archive may have been "
                "created by an incompatible version of MailRepo, or the salt file "
                "may be corrupt."
            )

        salt = blob[4 : 4 + SALT_LENGTH]
        encrypted_verification = blob[4 + SALT_LENGTH :]

        # Length check BEFORE deriving, so a truncated key file is
        # reported as file damage rather than as a wrong password. The
        # old code let a short file fall through to the decrypt below,
        # where any exception became InvalidPasswordError — sending
        # someone with disk corruption hunting for a password problem
        # they do not have. (v3's fixed-length parse already gets this
        # right.)
        expected = 1 + GCM_NONCE_LENGTH + len(VERIFICATION_TOKEN) + GCM_TAG_LENGTH
        if len(salt) != SALT_LENGTH or len(encrypted_verification) != expected:
            raise EncryptionError(
                f"Key file is {len(blob)} bytes, expected "
                f"{4 + SALT_LENGTH + expected}. It appears truncated or "
                f"corrupt — this is not a password problem. Restore from backup."
            )

        master = cls._derive_master_v2(password, salt)
        file_key = cls._derive_subkey_v2(master, HKDF_INFO_FILE_V2)

        try:
            decrypted = cls._decrypt_v2_with_key(encrypted_verification, file_key)
        except Exception:
            raise InvalidPasswordError("Invalid master password.")
        if decrypted != VERIFICATION_TOKEN:
            raise InvalidPasswordError("Invalid master password.")

        cls._adopt_master(master, version=2, salt=salt)
        return True

    @classmethod
    def verify_recovery_key(cls, recovery_key: str) -> bool:
        """Check a recovery key WITHOUT unlocking or changing anything.

        Separate from unlock_with_recovery_key because verifying and
        being let in are different acts. The recovery flow verifies here,
        then resets the password — it never grants a session, so the key
        cannot become a second password.

        Raises InvalidPasswordError if the key does not open this
        archive, EncryptionError if it is malformed or the archive
        predates recovery keys.
        """
        if not cls.is_initialized():
            raise EncryptionError("Encryption not initialized.")

        blob = cls.read_salt_blob()
        if blob[:4] not in (SALT_MAGIC_V3, SALT_MAGIC_V4):
            raise EncryptionError(
                "This archive predates recovery keys and cannot be opened with one. "
                "It can only be opened with its master password."
            )

        # Discards the master deliberately: nothing is adopted into class
        # state, so a successful verification leaves the archive locked.
        cls.unwrap_master_with_recovery_key(blob, recovery_key)
        return True

    @classmethod
    def unlock_with_recovery_key(cls, recovery_key: str) -> bool:
        """Unlock using the printed recovery key instead of the password.

        Only possible on v3 archives. A v2 archive has one door, and
        saying so plainly is better than a generic failure -- someone
        reaching for a recovery key has usually forgotten their password
        and needs to know immediately whether this route exists at all.
        """
        if not cls.is_initialized():
            raise EncryptionError("Encryption not initialized. Call initialize() first.")

        blob = cls.read_salt_blob()
        if blob[:4] not in (SALT_MAGIC_V3, SALT_MAGIC_V4):
            raise EncryptionError(
                "This archive predates recovery keys and cannot be opened with one. "
                "It can only be opened with its master password."
            )

        master = cls.unwrap_master_with_recovery_key(blob, recovery_key)
        cls._adopt_master(master, version=3)
        return True

    @classmethod
    def initialize_v3(cls, password: str) -> str:
        """Initialize a brand-new archive with the v3 envelope.

        Returns the recovery key in display format. This is the ONLY time
        it exists in plaintext -- it is never stored, so if the user does
        not write it down here, it is gone. Callers must surface it.
        """
        if cls.is_initialized():
            raise EncryptionError(
                "Encryption already initialized. Use the password-change flow instead."
            )

        master = secrets.token_bytes(MASTER_KEY_LENGTH)
        recovery_key = cls.generate_recovery_key()
        blob = cls.upgrade_blob_to_v4(
            cls.build_v3_salt_blob(master, password, recovery_key), master
        )

        Config.get_data_path().mkdir(parents=True, exist_ok=True)
        cls._atomic_write_salt_file(blob)

        cls._adopt_master(master, version=3)
        return recovery_key

    @classmethod
    def write_v3_salt_file(cls, blob: bytes) -> None:
        """Atomically replace the key file with an MRC3/MRC4 blob (validated first)."""
        cls.parse_v3_salt_blob(blob)
        cls._atomic_write_salt_file(blob)

    # ----------------------------------------------------------
    # DB key access
    # ----------------------------------------------------------

    @classmethod
    def get_db_key(cls) -> str:
        """Hex-encoded DB key for SQLCipher."""
        if cls._db_key_v2 is None:
            raise EncryptionError("Encryption is locked.")
        return cls._db_key_v2

    # ----------------------------------------------------------
    # Encrypt / decrypt
    # ----------------------------------------------------------

    @classmethod
    def encrypt(cls, data: bytes) -> bytes:
        """AES-256-GCM encrypt with a fresh random nonce per call."""
        if cls._file_key_v2 is None:
            raise EncryptionError("Encryption is locked.")
        if cls._rekey_in_progress:
            raise EncryptionError(
                "The archive is being re-encrypted. Nothing can be added until that finishes."
            )
        return cls._encrypt_v2_with_key(data, cls._file_key_v2)

    @classmethod
    def decrypt(cls, data: bytes) -> bytes:
        """AES-256-GCM decrypt. Expects the 0x02 version byte prefix."""
        if cls._file_key_v2 is None:
            raise EncryptionError("Encryption is locked.")
        if len(data) < 1 or data[0] != VERSION_BYTE_V2:
            got = f"0x{data[0]:02x}" if len(data) > 0 else "empty"
            raise EncryptionError(f"Unexpected version byte: {got} (expected 0x02).")
        try:
            return cls._decrypt_v2_with_key(data, cls._file_key_v2)
        except Exception as e:
            raise EncryptionError(f"Decryption failed: {e}")

    @classmethod
    def encrypt_string(cls, text: str) -> str:
        """Encrypt a UTF-8 string, return base64-url-safe encoded result."""
        encrypted = cls.encrypt(text.encode("utf-8"))
        return base64.urlsafe_b64encode(encrypted).decode("ascii")

    @classmethod
    def decrypt_string(cls, encrypted_text: str) -> str:
        """Decrypt a base64-url-safe encoded encrypted string back to UTF-8."""
        encrypted = base64.urlsafe_b64decode(encrypted_text.encode("ascii"))
        return cls.decrypt(encrypted).decode("utf-8")

    # ----------------------------------------------------------
    # KDF primitives
    # ----------------------------------------------------------

    @classmethod
    def _derive_master_v2(cls, password: str, salt: bytes) -> bytes:
        """Argon2id derivation of the master key.

        Work factor comes from argon2_parameters(): production strength
        everywhere except the test suite's double-guarded cheap path.
        """
        time_cost, memory_cost, parallelism = argon2_parameters()
        return hash_secret_raw(
            secret=password.encode("utf-8"),
            salt=salt,
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
            hash_len=ARGON2_KEY_LENGTH,
            type=Argon2Type.ID,
        )

    @classmethod
    def _derive_subkey_v2(cls, master: bytes, info: bytes) -> bytes:
        """HKDF-Expand: derive a domain-separated subkey from the master."""
        hkdf = HKDFExpand(algorithm=hashes.SHA256(), length=32, info=info)
        return hkdf.derive(master)

    @classmethod
    def _encrypt_v2_with_key(cls, data: bytes, key: bytes) -> bytes:
        """AES-256-GCM encrypt with a fresh random 96-bit nonce.

        Wire format: [version=0x02][12-byte nonce][ciphertext][16-byte GCM tag]

        The version byte is bound into GCM AAD so a tampered version byte
        breaks the auth check.
        """
        nonce = os.urandom(GCM_NONCE_LENGTH)
        aesgcm = AESGCM(key)
        version_byte = bytes([VERSION_BYTE_V2])
        ct_and_tag = aesgcm.encrypt(nonce, data, associated_data=version_byte)
        return version_byte + nonce + ct_and_tag

    @classmethod
    def _decrypt_v2_with_key(cls, data: bytes, key: bytes) -> bytes:
        """AES-256-GCM decrypt. Verifies the version byte via AAD."""
        if len(data) < 1 + GCM_NONCE_LENGTH + GCM_TAG_LENGTH:
            raise EncryptionError("Ciphertext too short for v2 format.")
        version_byte = data[0:1]
        if version_byte[0] != VERSION_BYTE_V2:
            raise EncryptionError(f"Unexpected v2 version byte: 0x{version_byte[0]:02x}")
        nonce = data[1 : 1 + GCM_NONCE_LENGTH]
        ct_and_tag = data[1 + GCM_NONCE_LENGTH :]
        aesgcm = AESGCM(key)
        return aesgcm.decrypt(nonce, ct_and_tag, associated_data=version_byte)

    # ----------------------------------------------------------
    # Password change helpers (used by core/password_change.py)
    # ----------------------------------------------------------

    @classmethod
    def derive_v2_file_key_for_password(cls, password: str) -> bytes:
        """Derive a file_key from an arbitrary password using the current salt."""
        if cls._salt is None:
            raise EncryptionError("Encryption is not unlocked.")
        master = cls._derive_master_v2(password, cls._salt)
        return cls._derive_subkey_v2(master, HKDF_INFO_FILE_V2)

    @classmethod
    def derive_v2_db_key_for_password(cls, password: str) -> str:
        """Derive a db_key (hex) from an arbitrary password using the current salt."""
        if cls._salt is None:
            raise EncryptionError("Encryption is not unlocked.")
        master = cls._derive_master_v2(password, cls._salt)
        return cls._derive_subkey_v2(master, HKDF_INFO_DB_V2).hex()

    @classmethod
    def write_v2_salt_file(cls) -> None:
        """
        Rewrite the salt file with the current in-memory keys.

        Used by the password change flow after deriving new keys and
        rekeying SQLCipher: this writes a salt file whose verification
        token decrypts with the new file_key. Atomic write pattern (temp +
        fsync + os.replace + dir fsync) protects against torn writes on
        power loss.
        """
        if cls._salt is None or cls._file_key_v2 is None:
            raise EncryptionError("Keys not available; cannot write salt file.")
        encrypted_verification = cls._encrypt_v2_with_key(VERIFICATION_TOKEN, cls._file_key_v2)
        cls._atomic_write_salt_file(SALT_MAGIC_V2 + cls._salt + encrypted_verification)

    # ----------------------------------------------------------
    # v3 envelope: recovery key
    # ----------------------------------------------------------

    @classmethod
    def generate_recovery_key(cls) -> str:
        """Generate a fresh recovery key in display format.

        20 random bytes -> 32 base32 characters -> eight hyphenated groups
        of four. Base32 (RFC 4648) has no 0, 1 or 8, which removes the
        worst transcription ambiguities before they happen.
        """
        raw = secrets.token_bytes(RECOVERY_KEY_BYTES)
        return cls.format_recovery_key(raw)

    @staticmethod
    def format_recovery_key(raw: bytes) -> str:
        """Render recovery-key bytes as hyphenated base32 groups."""
        encoded = base64.b32encode(raw).decode("ascii").rstrip("=")
        return "-".join(
            encoded[i : i + RECOVERY_KEY_GROUP] for i in range(0, len(encoded), RECOVERY_KEY_GROUP)
        )

    @staticmethod
    def parse_recovery_key(text: str) -> bytes:
        """Parse a user-typed recovery key back to bytes.

        Tolerant of the things people actually do: lowercase, spaces
        instead of hyphens, missing hyphens, and 0/1/8 typed for O/I/B.
        Raises EncryptionError on anything that cannot be a recovery key,
        so a malformed key is distinguishable from a wrong one.
        """
        if not text:
            raise EncryptionError("No recovery key provided.")

        cleaned = (
            text.strip()
            .upper()
            .replace("-", "")
            .replace(" ", "")
            .replace("\t", "")
            .translate(_RECOVERY_KEY_FIXUPS)
        )

        expected_chars = len(base64.b32encode(b"\x00" * RECOVERY_KEY_BYTES).rstrip(b"="))
        if len(cleaned) != expected_chars:
            raise EncryptionError(
                f"Recovery key should be {expected_chars} characters "
                f"(excluding hyphens); got {len(cleaned)}."
            )

        padding = "=" * (-len(cleaned) % 8)
        try:
            raw = base64.b32decode(cleaned + padding, casefold=False)
        except Exception:
            raise EncryptionError(
                "Recovery key contains characters that are not part of the key "
                "alphabet (A-Z and 2-7)."
            )
        if len(raw) != RECOVERY_KEY_BYTES:
            raise EncryptionError("Recovery key is the wrong length.")
        return raw

    @classmethod
    def _derive_kek_from_recovery_key(cls, raw: bytes, salt_rk: bytes) -> bytes:
        """HKDF a key-encryption key from recovery-key bytes.

        Full HKDF (extract + expand) rather than expand-only: the salt
        makes two archives with the same recovery key derive different
        KEKs, which matters because recovery keys get printed, copied and
        occasionally reused by people who should not reuse them.
        """
        hkdf = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=salt_rk,
            info=HKDF_INFO_RECOVERY_V3,
        )
        return hkdf.derive(raw)

    # ----------------------------------------------------------
    # v3 envelope: salt file
    # ----------------------------------------------------------

    @classmethod
    def _assert_password_wrapper_opens(cls, blob: bytes, kek_pw: bytes, master: bytes) -> None:
        """Confirm an assembled blob's password wrapper reopens to the master.

        Reads the wrapper back out of the finished blob rather than
        checking the local variable, so a serialization error -- a field
        written at the wrong offset, a salt and wrapper transposed --
        fails here instead of producing a well-formed key file that
        nothing can open.

        Deliberately reuses the KEK already derived rather than deriving
        it again from the password: a second Argon2id pass at m=256 MiB
        would double the cost of a password change to prove only that the
        KDF is deterministic, which is not a plausible failure mode. What
        this does prove is that the bytes about to hit disk decrypt to
        the master we hold.
        """
        fields = cls.parse_v3_salt_blob(blob)
        try:
            reopened = cls._decrypt_v2_with_key(fields["wrapped_pw"], kek_pw)
        except Exception as e:
            raise EncryptionError(
                "Refusing to write the key file: the new password wrapper does not decrypt."
            ) from e
        if not secrets.compare_digest(reopened, master):
            raise EncryptionError(
                "Refusing to write the key file: the new password wrapper opens to the wrong key."
            )

    @classmethod
    def _assert_recovery_wrapper_opens(cls, blob: bytes, recovery_key: str, master: bytes) -> None:
        """Confirm an assembled blob opens with the recovery key as printed.

        Goes through the full public unwrap path, re-parsing the display
        string and re-deriving from the salt stored in the blob. That is
        the point: a recovery key is generated as bytes, rendered to a
        hyphenated base32 string, and parsed back to derive the wrapping
        key. If that round trip were ever subtly wrong, MailRepo would
        print a key, report success, and the user would discover it was
        dead on the single worst day they will ever have with this app.

        Unlike the password side this costs only HKDF, not Argon2id, so
        there is no reason not to check the whole path.
        """
        try:
            reopened = cls.unwrap_master_with_recovery_key(blob, recovery_key)
        except Exception as e:
            raise EncryptionError(
                "Refusing to write the key file: the new recovery key does not open it."
            ) from e
        if not secrets.compare_digest(reopened, master):
            raise EncryptionError(
                "Refusing to write the key file: the new recovery key opens to the wrong key."
            )

    @classmethod
    def build_v3_salt_blob(cls, master: bytes, password: str, recovery_key: str) -> bytes:
        """Wrap the master key under both a password and a recovery key."""
        if len(master) != MASTER_KEY_LENGTH:
            raise EncryptionError(
                f"Master key must be {MASTER_KEY_LENGTH} bytes, got {len(master)}."
            )

        salt_pw = secrets.token_bytes(SALT_LENGTH)
        salt_rk = secrets.token_bytes(SALT_LENGTH)

        kek_pw = cls._derive_master_v2(password, salt_pw)
        kek_rk = cls._derive_kek_from_recovery_key(cls.parse_recovery_key(recovery_key), salt_rk)

        wrapped_pw = cls._encrypt_v2_with_key(master, kek_pw)
        wrapped_rk = cls._encrypt_v2_with_key(master, kek_rk)

        blob = SALT_MAGIC_V3 + salt_pw + wrapped_pw + salt_rk + wrapped_rk
        if len(blob) != V3_SALT_FILE_LENGTH:
            raise EncryptionError(
                f"Built a v3 salt blob of {len(blob)} bytes, expected {V3_SALT_FILE_LENGTH}."
            )

        # Both doors, before this blob is allowed anywhere near disk. This
        # is the first key file an archive ever gets and the recovery key
        # is printed off the back of it.
        cls._assert_password_wrapper_opens(blob, kek_pw, master)
        cls._assert_recovery_wrapper_opens(blob, recovery_key, master)
        return blob

    @staticmethod
    def envelope_body(blob: bytes) -> bytes:
        """The 186-byte envelope body of an MRC3 or MRC4 blob."""
        if blob[:4] == SALT_MAGIC_V3:
            if len(blob) != V3_SALT_FILE_LENGTH:
                raise EncryptionError(
                    f"v3 key file is {len(blob)} bytes, expected "
                    f"{V3_SALT_FILE_LENGTH}. The file may be truncated."
                )
            return blob[len(SALT_MAGIC_V3) :]
        if blob[:4] == SALT_MAGIC_V4:
            if len(blob) != V4_SALT_FILE_LENGTH:
                raise EncryptionError(
                    f"v4 key file is {len(blob)} bytes, expected "
                    f"{V4_SALT_FILE_LENGTH}. The file may be truncated."
                )
            return blob[V4_OFF_BODY:V4_OFF_TAG]
        raise EncryptionError("Not a v3 (MRC3/MRC4) key file.")

    @classmethod
    def parse_v3_salt_blob(cls, blob: bytes) -> dict:
        """Split an MRC3 or MRC4 blob into its fields. Raises if malformed.

        The four envelope fields are the same in both formats; MRC4 adds
        ``archive_id`` and ``tag`` (None for MRC3).
        """
        body = cls.envelope_body(blob)
        off = -len(SALT_MAGIC_V3)  # body offsets = v3 offsets minus the magic
        fields = {
            "salt_pw": body[V3_OFF_SALT_PW + off : V3_OFF_WRAPPED_PW + off],
            "wrapped_pw": body[V3_OFF_WRAPPED_PW + off : V3_OFF_SALT_RK + off],
            "salt_rk": body[V3_OFF_SALT_RK + off : V3_OFF_WRAPPED_RK + off],
            "wrapped_rk": body[V3_OFF_WRAPPED_RK + off :],
            "archive_id": None,
            "tag": None,
        }
        if blob[:4] == SALT_MAGIC_V4:
            fields["archive_id"] = blob[V4_OFF_ARCHIVE_ID:V4_OFF_BODY]
            fields["tag"] = blob[V4_OFF_TAG:]
        return fields

    # ----------------------------------------------------------
    # MRC4 binding
    # ----------------------------------------------------------

    @classmethod
    def _bind_key(cls, master: bytes) -> bytes:
        return cls._derive_subkey_v2(master, HKDF_INFO_KEYFILE_BIND_V4)

    @classmethod
    def _keyfile_tag(cls, master: bytes, archive_id: bytes, body: bytes) -> bytes:
        import hashlib
        import hmac

        return hmac.new(
            cls._bind_key(master), SALT_MAGIC_V4 + archive_id + body, hashlib.sha256
        ).digest()

    @classmethod
    def build_v4_blob(cls, master: bytes, body: bytes, archive_id: bytes | None = None) -> bytes:
        """Wrap a 186-byte envelope body as MRC4 under ``master``."""
        if len(body) != V3_BODY_LENGTH:
            raise EncryptionError(f"Envelope body must be {V3_BODY_LENGTH} bytes, got {len(body)}.")
        if archive_id is None:
            archive_id = secrets.token_bytes(ARCHIVE_ID_LENGTH)
        if len(archive_id) != ARCHIVE_ID_LENGTH:
            raise EncryptionError("archive_id must be 16 bytes.")
        blob = SALT_MAGIC_V4 + archive_id + body + cls._keyfile_tag(master, archive_id, body)
        if len(blob) != V4_SALT_FILE_LENGTH:
            raise EncryptionError("Built a malformed MRC4 blob.")
        return blob

    @classmethod
    def upgrade_blob_to_v4(cls, blob: bytes, master: bytes) -> bytes:
        """MRC3 → MRC4 without touching either wrapper (no re-encryption,
        no recovery key needed). MRC4 in → same blob out."""
        if blob[:4] == SALT_MAGIC_V4:
            return blob
        return cls.build_v4_blob(master, cls.envelope_body(blob))

    @classmethod
    def verify_binding(cls, blob: bytes, master: bytes) -> None:
        """Raise if an MRC4 blob's tag does not match its contents.

        A failure means one half of the key file did not come from the
        same write as the other — a spliced-in wrapper. MRC3 has no tag
        and passes.
        """
        if blob[:4] != SALT_MAGIC_V4:
            return
        f = cls.parse_v3_salt_blob(blob)
        expected = cls._keyfile_tag(master, f["archive_id"], cls.envelope_body(blob))
        if not secrets.compare_digest(expected, f["tag"]):
            raise EncryptionError(
                "The key file failed its integrity check: its two halves were not "
                "written together. Someone may have spliced an older wrapper into "
                "it. Restore data/.salt from a trusted backup, then change your "
                "password and rotate the recovery key."
            )

    @classmethod
    def key_file_tag_hex(cls, blob: bytes | None = None) -> Optional[str]:
        """Hex tag of the key file on disk (or of ``blob``); None for MRC3."""
        blob = cls.read_salt_blob() if blob is None else blob
        if blob[:4] != SALT_MAGIC_V4:
            return None
        return blob[V4_OFF_TAG:].hex()

    @classmethod
    def archive_id_hex(cls, blob: bytes | None = None) -> Optional[str]:
        blob = cls.read_salt_blob() if blob is None else blob
        if blob[:4] != SALT_MAGIC_V4:
            return None
        return blob[V4_OFF_ARCHIVE_ID:V4_OFF_BODY].hex()

    @classmethod
    def unwrap_master_with_password(cls, blob: bytes, password: str) -> bytes:
        """Recover the master key from a v3 blob using the password.

        A wrong password fails the GCM auth tag, so the wrapper doubles as
        the verification token v2 needed a separate field for.
        """
        fields = cls.parse_v3_salt_blob(blob)
        kek = cls._derive_master_v2(password, fields["salt_pw"])
        try:
            master = cls._decrypt_v2_with_key(fields["wrapped_pw"], kek)
        except Exception:
            raise InvalidPasswordError("Invalid master password.")
        cls.verify_binding(blob, master)
        return master

    @classmethod
    def unwrap_master_with_recovery_key(cls, blob: bytes, recovery_key: str) -> bytes:
        """Recover the master key from a v3 blob using the recovery key."""
        fields = cls.parse_v3_salt_blob(blob)
        raw = cls.parse_recovery_key(recovery_key)
        kek = cls._derive_kek_from_recovery_key(raw, fields["salt_rk"])
        try:
            master = cls._decrypt_v2_with_key(fields["wrapped_rk"], kek)
        except Exception:
            raise InvalidPasswordError("That recovery key does not open this archive.")
        cls.verify_binding(blob, master)
        return master

    @classmethod
    def rewrap_password(cls, blob: bytes, master: bytes, new_password: str) -> bytes:
        """Replace the password wrapper, leaving the recovery wrapper alone.

        This is the whole point of the envelope: changing a password
        rewrites 61 bytes and revokes the old password, with no file walk
        and no database rekey. It works only because the master is random
        -- if the master were derived from the old password, that password
        would remain a permanent path to it no matter how often we rewrap.
        """
        fields = cls.parse_v3_salt_blob(blob)
        salt_pw = secrets.token_bytes(SALT_LENGTH)
        kek_pw = cls._derive_master_v2(new_password, salt_pw)
        wrapped_pw = cls._encrypt_v2_with_key(master, kek_pw)
        new_blob = SALT_MAGIC_V3 + salt_pw + wrapped_pw + fields["salt_rk"] + fields["wrapped_rk"]
        new_blob = cls._rebind_like(blob, new_blob, master)

        # A password wrapper that does not open locks the owner out of
        # their own archive with only the recovery key left standing.
        cls._assert_password_wrapper_opens(new_blob, kek_pw, master)
        return new_blob

    @classmethod
    def _rebind_like(cls, old_blob: bytes, new_v3_blob: bytes, master: bytes) -> bytes:
        """If the file being replaced is MRC4, keep it MRC4 (same archive_id)."""
        if old_blob[:4] != SALT_MAGIC_V4:
            return new_v3_blob
        archive_id = old_blob[V4_OFF_ARCHIVE_ID:V4_OFF_BODY]
        return cls.build_v4_blob(master, cls.envelope_body(new_v3_blob), archive_id)

    @classmethod
    def rewrap_recovery_key(cls, blob: bytes, master: bytes, new_recovery_key: str) -> bytes:
        """Replace the recovery wrapper, leaving the password wrapper alone.

        A printed recovery key is a second full-access credential. If it
        is lost, or was stored somewhere it should not have been, it has
        to be revocable without forcing a password change.
        """
        fields = cls.parse_v3_salt_blob(blob)
        salt_rk = secrets.token_bytes(SALT_LENGTH)
        kek_rk = cls._derive_kek_from_recovery_key(
            cls.parse_recovery_key(new_recovery_key), salt_rk
        )
        wrapped_rk = cls._encrypt_v2_with_key(master, kek_rk)
        new_blob = SALT_MAGIC_V3 + fields["salt_pw"] + fields["wrapped_pw"] + salt_rk + wrapped_rk
        new_blob = cls._rebind_like(blob, new_blob, master)

        # The key returned from here gets printed and filed away. Prove it
        # opens the blob before anyone writes it on paper.
        cls._assert_recovery_wrapper_opens(new_blob, new_recovery_key, master)
        return new_blob

    # ----------------------------------------------------------
    # Atomic file replacement
    # ----------------------------------------------------------

    @staticmethod
    def _atomic_write_salt_file(content: bytes) -> None:
        """
        Atomically replace the salt file. Crash-safe pattern:

          1. Write to a temp file in the same directory.
          2. fsync the temp file (durability of contents).
          3. os.replace (atomic on POSIX for same-filesystem rename).
          4. fsync the containing directory (durability of the rename itself).
          5. Read the file back and compare it with what was written.

        Step 4 is the one usually missed: without it, the rename can vanish
        on power loss even though the data was synced. Step 5 is cheap
        (the file is under 300 bytes) and is the only check that looks at
        the disk rather than at memory: every wrapper in ``content`` was
        already proven to open before this was called.
        """
        salt_path = Config.get_salt_path()
        tmp_path = salt_path.with_suffix(salt_path.suffix + ".v2tmp")
        with open(tmp_path, "wb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, salt_path)
        dir_fd = os.open(str(salt_path.parent), os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
        with open(salt_path, "rb") as f:
            on_disk = f.read()
        if on_disk != content:
            raise EncryptionError(
                "The key file on disk does not match what was just written "
                f"({len(on_disk)} bytes read, {len(content)} written). Do not close "
                "MailRepo: the archive is still open. Check the disk, then repeat the "
                "operation; if it fails again, restore data/.salt from backup."
            )
