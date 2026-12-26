"""
Pre-release review, December 2026 (F1-F9).

The finding numbers are the reviewer's. F2 is a dependency update; what
is tested here is that the lock cannot slip back below the fixed versions.
"""

import json
import re
from pathlib import Path

import pytest

import core.master_rotation as mr
import core.password_change as pc
from core import Database, Encryption
from core.config import Config
from core.database import get_setting, set_setting
from utils import backup

PASSWORD = "CorrectHorse-Battery9"
ROOT = Path(__file__).resolve().parent.parent
N = 12


class PowerCut(BaseException):
    """Not an Exception, so no handler in the app tidies up after it."""


@pytest.fixture
def archive(app, client):
    """A real archive made through the front door, with mail in one folder."""
    from web.blueprints.api.commit import _save_email_to_archive

    assert client.post("/auth/setup", data={"password": PASSWORD, "confirm": PASSWORD}).status_code
    with client.session_transaction() as s:
        headers = {"X-CSRF-Token": s["csrf_token"]}
    folder = client.post("/api/folders", json={"name": "Clients"}, headers=headers).get_json()
    fid = folder["folder"]["id"]
    for i in range(N):
        raw = f"Message-ID: <{i}@x>\r\nSubject: Mail {i}\r\n\r\nBody {i}".encode()
        _save_email_to_archive(raw, fid, None, f"m{i}")
    Database.commit()
    backup.create_full_backup()
    yield {"client": client, "headers": headers, "folder": fid, "app": app}
    Database.close()
    Encryption.lock()


def readable() -> int:
    ok = 0
    for row in Database.fetchall("SELECT filepath FROM messages"):
        try:
            Encryption.decrypt((Config.get_base_path() / row["filepath"]).read_bytes())
            ok += 1
        except Exception:  # noqa: BLE001
            pass
    return ok


def restart(app):
    """What a new process starts with: nothing in memory."""
    from web.blueprints import auth

    Encryption._rekey_in_progress = False
    if Database._migration_active:
        Database.release_after_migration()
    Database.close()
    Encryption.lock()
    auth._database_unreadable = False
    auth._login_attempts.clear()
    return app.test_client()


def login(client, password=PASSWORD):
    return client.post("/auth/login", data={"password": password})


def cut_after(monkeypatch, files: int):
    done = {"n": 0}
    real = pc._rekey_file

    def rekey(path, old, new):
        if done["n"] == files:
            raise PowerCut()
        done["n"] += 1
        return real(path, old, new)

    monkeypatch.setattr(pc, "_rekey_file", rekey)


def interrupt_rotation(monkeypatch, files=5):
    with monkeypatch.context() as m:
        cut_after(m, files)
        with pytest.raises(PowerCut):
            mr.rotate_master_key(PASSWORD)


class TestF1InterruptedRotation:
    def test_the_next_login_screen_explains_it(self, archive, monkeypatch):
        interrupt_rotation(monkeypatch)
        client = restart(archive["app"])
        page = client.get("/auth/login").get_data(as_text=True)
        assert "master-key rotation was interrupted" in page
        assert login(client).status_code == 302
        assert readable() < N

    def test_running_it_again_finishes_it_and_clears_the_notice(self, archive, monkeypatch):
        interrupt_rotation(monkeypatch)
        client = restart(archive["app"])
        login(client)
        mr.rotate_master_key(PASSWORD)
        assert readable() == N
        assert "interrupted" not in restart(archive["app"]).get("/auth/login").get_data(
            as_text=True
        )

    @pytest.mark.parametrize("kind", ["full", "incremental"])
    def test_a_backup_taken_in_between_restores_to_a_finishable_state(
        self, archive, monkeypatch, kind
    ):
        interrupt_rotation(monkeypatch)
        client = restart(archive["app"])
        login(client)
        made = backup.create_full_backup() if kind == "full" else backup.create_backup()
        assert made["type"] == kind
        point = backup.get_restore_points()[0]
        backup.prepare_restore(point["id"])
        # As on another machine: nothing of the live state survives.
        restart(archive["app"])
        mr.get_rotation_state_path().unlink()
        backup.complete_restore()

        client = restart(archive["app"])
        assert "interrupted" in client.get("/auth/login").get_data(as_text=True)
        assert login(client).status_code == 302
        backup.create_full_backup()
        mr.rotate_master_key(PASSWORD)
        assert readable() == N

    def test_a_crash_while_finishing_the_restore_keeps_the_state(self, archive, monkeypatch):
        interrupt_rotation(monkeypatch)
        login(restart(archive["app"]))
        backup.create_full_backup()
        backup.prepare_restore(backup.get_restore_points()[0]["id"])
        restart(archive["app"])

        staging = backup.get_restore_staging_dir()
        real = backup.shutil.rmtree

        def die(path, *a, **k):
            if Path(path) == staging:
                # The worst order: the staged state goes, the marker stays.
                (staging / "data" / ".master_rotation_state").unlink()
                raise PowerCut()
            return real(path, *a, **k)

        with monkeypatch.context() as m:
            m.setattr(backup.shutil, "rmtree", die)
            with pytest.raises(PowerCut):
                backup.complete_restore()
        backup.complete_restore()
        assert mr.get_rotation_state_path().exists()

    def test_restoring_an_ordinary_backup_still_drops_foreign_state(self, archive, monkeypatch):
        """State of the archive being replaced must not leak into the restored one."""
        point = backup.get_restore_points()[0]
        interrupt_rotation(monkeypatch)
        backup.prepare_restore(point["id"])
        restart(archive["app"])
        backup.complete_restore()
        assert not mr.get_rotation_state_path().exists()
        assert pc.check_password_change_interrupted() is None
        login(restart(archive["app"]))
        assert readable() == N


class TestCrashBetweenRekeyAndKeyFile:
    def crash(self, monkeypatch):
        def die(_blob):
            raise PowerCut()

        with monkeypatch.context() as m:
            m.setattr(Encryption, "write_v3_salt_file", staticmethod(die))
            with pytest.raises(PowerCut):
                mr.rotate_master_key(PASSWORD)

    def test_the_old_password_still_logs_in_and_rotation_completes(self, archive, monkeypatch):
        self.crash(monkeypatch)
        client = restart(archive["app"])
        assert login(client).status_code == 302
        mr.rotate_master_key(PASSWORD)
        assert readable() == N
        assert login(restart(archive["app"])).status_code == 302

    def test_a_wrong_password_gets_nowhere_near_it(self, archive, monkeypatch):
        self.crash(monkeypatch)
        page = login(restart(archive["app"]), "not-the-password-1").get_data(as_text=True)
        assert "Invalid password" in page
        assert not Encryption.is_unlocked()


class TestF3BackupsAfterRotation:
    def test_older_backups_still_verify_and_restore(self, archive):
        old_point = backup.get_restore_points()[0]
        mr.rotate_master_key(PASSWORD)
        assert backup.verify_restore_point_files(old_point) == []
        assert backup.get_verified_latest_restore_point()[1] == []
        backup.create_backup()
        mr.rotate_master_key(PASSWORD)  # twice: two retired keys
        for point in backup.get_restore_points():
            assert backup.verify_restore_point_files(point) == []
        backup.prepare_restore(old_point["id"])
        restart(archive["app"])
        backup.complete_restore()
        assert login(restart(archive["app"])).status_code == 302
        assert readable() == N

    def test_a_modified_old_backup_is_still_refused(self, archive):
        point = backup.get_restore_points()[0]
        mr.rotate_master_key(PASSWORD)
        import zipfile

        with zipfile.ZipFile(point["files_needed"][0], "a") as zf:
            zf.writestr("data/extra", "x")
        with pytest.raises(ValueError, match="integrity check FAILED"):
            backup.prepare_restore(point["id"])

    def test_going_back_past_a_rotation_does_not_condemn_later_backups(self, archive):
        old_point = backup.get_restore_points()[0]
        mr.rotate_master_key(PASSWORD)
        backup.create_full_backup()
        newer = backup.get_restore_points()[0]
        backup.prepare_restore(old_point["id"])
        restart(archive["app"])
        backup.complete_restore()
        login(restart(archive["app"]))
        # The restored archive never knew the later master.
        assert backup.verify_restore_point_files(newer) == []

    def test_retired_keys_stay_inside_the_encrypted_database(self, archive):
        key = Encryption.backup_mac_key().hex()
        mr.rotate_master_key(PASSWORD)
        assert key in json.loads(get_setting(backup.RETIRED_MAC_KEYS_SETTING))
        assert key not in backup.get_manifest_file().read_text()


class TestF4DamagedDatabase:
    def damage(self):
        Database.close()
        path = Config.get_database_path()
        for ext in ("-wal", "-shm"):
            Path(str(path) + ext).unlink(missing_ok=True)
        path.write_bytes(b"\0" * path.stat().st_size)

    def test_login_explains_and_offers_restore(self, archive):
        restart(archive["app"])
        self.damage()
        client = restart(archive["app"])
        response = login(client)
        page = response.get_data(as_text=True)
        assert response.status_code == 200
        assert "database is damaged" in page and "/auth/restore" in page
        assert not Encryption.is_unlocked()
        assert client.get("/auth/restore").status_code == 200

    def test_the_restore_it_offers_works(self, archive):
        restart(archive["app"])
        self.damage()
        client = restart(archive["app"])
        login(client)
        client.get("/auth/restore")
        with client.session_transaction() as s:
            token = s["recovery_csrf"] if "recovery_csrf" in s else None
        if token is None:
            page = client.get("/auth/restore").get_data(as_text=True)
            token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
        headers = {"X-CSRF-Token": token}
        folder = str(backup.get_backups_dir())
        scan = client.post("/auth/restore/scan", json={"folder": folder}, headers=headers)
        point = scan.get_json()["restore_points"][0]
        staged = client.post(
            "/auth/restore/prepare",
            json={"folder": folder, "restore_point_id": point["id"]},
            headers=headers,
        )
        assert staged.get_json()["success"], staged.get_json()
        restart(archive["app"])
        backup.complete_restore()
        assert login(restart(archive["app"])).status_code == 302
        assert readable() == N

    def test_the_door_stays_shut_without_the_password(self, archive):
        restart(archive["app"])
        self.damage()
        client = restart(archive["app"])
        login(client, "not-the-password-1")
        assert client.get("/auth/restore").status_code == 302

    def test_a_working_login_shuts_it_again(self, archive):
        from web.blueprints import auth

        client = restart(archive["app"])
        auth._database_unreadable = True
        login(client)
        assert auth._database_unreadable is False

    def test_a_busy_database_is_not_called_damaged(self, archive, monkeypatch):
        from core.database import sqlite3

        def locked():
            raise sqlite3.OperationalError("database is locked")

        client = restart(archive["app"])
        monkeypatch.setattr(Database, "initialize", staticmethod(locked))
        page = login(client).get_data(as_text=True)
        assert "already running" in page and "damaged" not in page
        assert client.get("/auth/restore").status_code == 302


def test_f2_pinned_versions_are_past_the_known_holes():
    pins = dict(
        line.strip().lower().split("==")
        for line in (ROOT / "requirements.lock").read_text().splitlines()
        if "==" in line and not line.startswith("#")
    )
    floor = {"weasyprint": (70, 0), "pillow": (13, 0), "brotli": (1, 2, 1), "pypdf": (7, 2)}
    for name, minimum in floor.items():
        assert tuple(int(p) for p in pins[name].split(".")) >= minimum, name


class TestF5OpenAttachment:
    @pytest.mark.parametrize(
        "name",
        ["Statement.terminal", "a.command", "a.pdf.app", "a.html", "a", "a.pdf.", "a.PDF.sh", ""],
    )
    def test_anything_not_inert_is_refused_and_not_written(self, name, monkeypatch):
        import launcher

        opened = []
        api = launcher.DesktopApi()
        monkeypatch.setattr(api, "_open", opened.append)
        monkeypatch.setattr(api, "_place", lambda *a: pytest.fail("written to disk"))
        assert api.open_bytes(name, "eA==") is False
        assert opened == []

    @pytest.mark.parametrize("name", ["a.pdf", "Scan.JPG", "mail.eml.txt"])
    def test_ordinary_files_still_open(self, name, monkeypatch, tmp_path):
        import launcher

        opened = []
        api = launcher.DesktopApi()
        monkeypatch.setattr(api, "_open", opened.append)
        monkeypatch.setattr(api, "_place", lambda n, d: tmp_path / n)
        assert api.open_bytes(name, "eA==") is True
        assert [p.name for p in opened] == [name]

    def test_page_and_shell_agree_on_the_list(self):
        import launcher

        js = (ROOT / "web/static/js/attachment-types.js").read_text()
        listed = re.search(r"viewableExts = \[([^\]]+)\]", js).group(1)
        assert {"." + e for e in re.findall(r"'(\w+)'", listed)} == set(
            launcher.OPENABLE_EXTENSIONS
        )


class TestF6TrashedDestination:
    def test_mail_is_not_fetched_filed_or_reported(self, archive):
        from web.blueprints.api.commit import commit_imap_email

        archive["client"].delete(f"/api/folders/{archive['folder']}", headers=archive["headers"])
        results = {"success": [], "skipped": [], "failed": []}
        outcome = commit_imap_email(None, 1, {"uid": "9"}, archive["folder"], "INBOX", results, {})
        assert outcome["status"] == "failed"
        assert results["success"] == [] and "in the trash" in str(results["failed"])

    def test_no_subfolder_is_made_under_it(self, archive):
        from web.blueprints.api.commit import create_archive_folder_from_path

        archive["client"].delete(f"/api/folders/{archive['folder']}", headers=archive["headers"])
        for path in ("New/Sub", ""):
            with pytest.raises(ValueError, match="in the trash"):
                create_archive_folder_from_path(path, archive["folder"])
        assert Database.fetchone("SELECT COUNT(*) AS n FROM folders")["n"] == 1


class TestF7PurgeAfterDiscard:
    def pending(self, folder, status):
        Database.execute(
            "INSERT INTO pending_commit (commit_id, item_type, item_data, "
            "destination_folder_id, status) VALUES ('c', 'email', '{}', ?, ?)",
            (folder, status),
        )
        Database.commit()

    def test_a_leftover_row_does_not_block_deletion(self, archive):
        """Archives that already hold such rows must work too."""
        self.pending(archive["folder"], "post_action_done")
        url = f"/api/folders/{archive['folder']}"
        archive["client"].delete(url, headers=archive["headers"])
        r = archive["client"].delete(url + "/permanent", headers=archive["headers"])
        assert r.status_code == 200
        assert Database.fetchone("SELECT COUNT(*) AS n FROM messages")["n"] == 0
        assert list(Config.get_archive_path().rglob("*.enc")) == []

    def test_if_the_rows_cannot_go_the_files_stay(self, archive, monkeypatch):
        from core import purge

        real = Database.execute

        def refuse(sql, params=()):
            if sql.startswith("DELETE FROM folders"):
                raise RuntimeError("refused")
            return real(sql, params)

        monkeypatch.setattr(Database, "execute", staticmethod(refuse))
        with pytest.raises(RuntimeError):
            purge.purge_folders([archive["folder"]])
        assert len(list(Config.get_archive_path().rglob("*.enc"))) == N


class TestF9GmailMixedActions:
    class Client:
        def __init__(self):
            self.selected, self.acted = "INBOX", []

        def select_folder(self, name):
            self.selected = name

        def delete_email_via_trash(self, uid, _source):
            self.acted.append(("delete", self.selected, uid))
            self.selected = "[Gmail]/Trash"

        def archive_email(self, uid):
            self.acted.append(("archive", self.selected, uid))

        def trash_email(self, uid):
            self.acted.append(("trash", self.selected, uid))

    def test_every_action_runs_in_the_source_folder(self):
        from web.blueprints.api.commit import apply_email_action

        client = self.Client()
        for uid, action in enumerate(["delete", "archive", "delete", "trash", "archive"]):
            apply_email_action(client, action, str(uid), "INBOX", True)
        assert {where for _, where, _ in client.acted} == {"INBOX"}


def test_no_native_dialogs_left_in_the_interface():
    pattern = re.compile(r"(?<![\w.])(?:window\.)?(?:alert|confirm|prompt)\(")
    for path in (ROOT / "web/static/js").rglob("*.js"):
        if path.name != "lucide.min.js":
            assert not pattern.search(path.read_text()), path.name


def test_settings_are_unaffected_by_a_rotation(archive):
    set_setting("session_timeout", "15")
    mr.rotate_master_key(PASSWORD)
    login(restart(archive["app"]))
    assert get_setting("session_timeout", "30") == "15"


def test_f8_every_place_an_email_is_drawn_goes_through_the_one_that_strips():
    """The viewer and the print frame each write a document of their own."""
    js = (ROOT / "web/static/js/views/mail.js").read_text()
    assert js.count("placeEmailHtml(") == 2
    assert '<div id="mr-email-root"></div>' in js and "${html}" not in js


# ---- Second review, of the fixes themselves (N1-N5) ----


def old_credentials_open(master_state: bytes, old_file_key: bytes) -> bool:
    """Could someone with the old key and this state file open today's data?"""
    from core.encryption import HKDF_INFO_DB_V2

    master = Encryption._decrypt_v2_with_key(master_state, old_file_key)
    return pc.database_opens_with(Encryption._derive_subkey_v2(master, HKDF_INFO_DB_V2).hex())


class TestN1ResumedRotationStillShutsTheOldKeyOut:
    def test_state_caught_in_a_backup_opens_nothing_afterwards(self, archive, monkeypatch):
        old_file_key = Encryption._file_key_v2
        interrupt_rotation(monkeypatch)
        login(restart(archive["app"]))
        state = mr.get_rotation_state_path().read_bytes()  # what a backup would carry
        events = []
        key = mr.rotate_master_key(PASSWORD, "Another-Password-77", events.append)
        assert not old_credentials_open(state, old_file_key)
        assert "complete" not in [e["status"] for e in events]  # the route sends it
        assert readable() == N
        client = restart(archive["app"])
        assert "Invalid password" in login(client).get_data(as_text=True)
        assert login(client, "Another-Password-77").status_code == 302
        Encryption.verify_recovery_key(key)

    def test_stopped_in_the_second_pass_the_old_password_still_works(self, archive, monkeypatch):
        interrupt_rotation(monkeypatch)
        login(restart(archive["app"]))
        with monkeypatch.context() as m:
            cut_after(m, N + 3)  # all of the first pass, some of the second
            with pytest.raises(PowerCut):
                mr.rotate_master_key(PASSWORD, "Another-Password-77")
        assert login(restart(archive["app"])).status_code == 302
        mr.rotate_master_key(PASSWORD, "Another-Password-77")
        assert readable() == N

    @pytest.mark.parametrize("how", ["power cut", "refused"])
    def test_stopped_between_the_passes_the_next_login_says_so(self, archive, monkeypatch, how):
        interrupt_rotation(monkeypatch)
        login(restart(archive["app"]))
        real, calls = mr._rotate_once, []

        def once(*a, **k):
            calls.append(1)
            if len(calls) == 2:
                raise PowerCut() if how == "power cut" else mr.RotationError("backup too old")
            return real(*a, **k)

        with monkeypatch.context() as m:
            m.setattr(mr, "_rotate_once", once)
            with pytest.raises((PowerCut, mr.RotationError)):
                mr.rotate_master_key(PASSWORD)
        client = restart(archive["app"])
        page = client.get("/auth/login").get_data(as_text=True)
        assert "rotation was interrupted" in page and "new recovery key" in page
        assert login(client).status_code == 302
        mr.rotate_master_key(PASSWORD)
        assert readable() == N
        assert pc.check_password_change_interrupted() is None

    def test_planting_the_old_files_does_not_undo_a_finished_rotation(self, archive):
        """The state of a run that was never interrupted, put back afterwards."""
        old_salt = Config.get_salt_path().read_bytes()
        kept = {}
        real = mr._save_state

        def keep(master, key):
            real(master, key)
            kept["state"] = mr.get_rotation_state_path().read_bytes()

        mr._save_state, saved = keep, mr._save_state
        try:
            mr.rotate_master_key(PASSWORD, "Another-Password-77")
        finally:
            mr._save_state = saved
        new_salt = Config.get_salt_path().read_bytes()
        client = restart(archive["app"])
        Config.get_salt_path().write_bytes(old_salt)
        mr.get_rotation_state_path().write_bytes(kept["state"])
        assert login(client).status_code == 200  # refused
        assert not Encryption.is_unlocked()
        Config.get_salt_path().write_bytes(new_salt)
        assert login(restart(archive["app"]), "Another-Password-77").status_code == 302

    def test_the_pending_flag_never_outlives_a_login(self, archive):
        set_setting(mr.REKEY_PENDING_SETTING, "1")
        login(restart(archive["app"]))
        assert get_setting(mr.REKEY_PENDING_SETTING, "") == ""


class TestN2RecoveryKeyWithDamagedDatabase:
    def test_it_explains_and_opens_restore(self, archive):
        key = pc.rotate_recovery_key(PASSWORD)
        restart(archive["app"])
        TestF4DamagedDatabase().damage()
        client = restart(archive["app"])
        page = client.post("/auth/login/recovery", data={"recovery_key": key})
        token = re.search(r'name="token" value="([^"]+)"', page.get_data(as_text=True)).group(1)
        r = client.post(
            "/auth/login/recovery/new-password",
            data={"token": token, "password": "Another-Pass-77", "confirm": "Another-Pass-77"},
        )
        text = r.get_data(as_text=True)
        assert r.status_code == 200 and "recovery key is correct" in text
        assert client.get("/auth/restore").status_code == 200
        assert Database._db_key is None


class TestN3SecondCrashDuringTheUndo:
    @pytest.mark.parametrize("point", ["record_current_tag", "rekey_database", "delete_setting"])
    def test_the_next_login_simply_tries_again(self, archive, monkeypatch, point):
        TestCrashBetweenRekeyAndKeyFile().crash(monkeypatch)
        import core.keyfile_binding as kb

        module = kb if point == "record_current_tag" else mr
        real = getattr(module, point)

        def after(*a, **k):
            real(*a, **k)
            raise PowerCut()

        with monkeypatch.context() as m:
            m.setattr(module, point, after)
            with pytest.raises(PowerCut):
                login(restart(archive["app"]))
        assert login(restart(archive["app"])).status_code == 302
        mr.rotate_master_key(PASSWORD)
        assert readable() == N


class TestN5TrashedAncestorAndResume:
    def test_a_live_folder_under_a_trashed_one_is_refused(self, archive):
        from web.blueprints.api.commit import require_live_destination

        child = Database.execute(
            "INSERT INTO folders (name, parent_id) VALUES ('Sub', ?)", (archive["folder"],)
        ).lastrowid
        require_live_destination(child)
        Database.execute("UPDATE folders SET deleted_at = 1 WHERE id = ?", (archive["folder"],))
        Database.commit()
        with pytest.raises(ValueError, match="in the trash"):
            require_live_destination(child)

    def test_no_new_folder_under_a_trashed_one(self, archive):
        archive["client"].delete(f"/api/folders/{archive['folder']}", headers=archive["headers"])
        r = archive["client"].post(
            "/api/folders",
            json={"name": "New", "parent_id": archive["folder"]},
            headers=archive["headers"],
        )
        assert r.status_code == 400

    def test_a_resumed_commit_leaves_the_server_copy(self, archive, monkeypatch):
        from core import pending_commit
        from web.blueprints.api import progress_commit as live

        archive["client"].delete(f"/api/folders/{archive['folder']}", headers=archive["headers"])
        touched = []
        monkeypatch.setattr(live.ImapPool, "acquire", lambda *a: touched.append(a))
        done = []
        monkeypatch.setattr(live, "mark_item_done", done.append)
        item = {
            "id": 5,
            "source_action": "delete",
            "item_data": {
                "destinationFolderId": archive["folder"],
                "sourceAccountId": 1,
                "email": {"uid": "3"},
            },
        }
        results = {"post_actions": {"success": 0, "failed": 0, "by_action": {}}}
        list(live._apply_post_actions_from_pending("c", [item], results))
        assert touched == [] and done == [5]
        assert results["post_actions"]["failed"] == 1
        assert pending_commit.get_pending_commit() is None


@pytest.mark.parametrize("interrupted", [False, True])
def test_the_first_complete_event_leads_to_the_recovery_key(archive, monkeypatch, interrupted):
    """What the page does: follow the first "complete" it is sent."""
    client, headers = archive["client"], archive["headers"]
    if interrupted:
        interrupt_rotation(monkeypatch)
        client = restart(archive["app"])
        login(client)
        with client.session_transaction() as s:
            headers = {"X-CSRF-Token": s["csrf_token"]}
    job = client.post(
        "/auth/api/rotate-master-key", json={"password": PASSWORD}, headers=headers
    ).get_json()["job_id"]
    stream = client.get(f"/auth/api/rotate-master-key-progress/{job}").get_data(as_text=True)
    events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
    first = next(e for e in events if e["status"] == "complete")
    page = client.get(f"/auth/rotate-master-key/done/{first.get('result_id')}")
    assert page.status_code == 200
    key = re.search(r"[A-Z2-7]{4}(?:-[A-Z2-7]{4}){7}", page.get_data(as_text=True)).group(0)
    Encryption.verify_recovery_key(key)
