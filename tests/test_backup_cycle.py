"""
Code review 2026-11, finding 17: one backup cycle for logout, app exit
and Backup Now. The exit path had drifted: no retention cleanup, and the
post-backup command still went through a plain subprocess.run.
"""

import main
import utils
from core import Database, Encryption
from core.database import set_setting
from utils import backup


def _something_to_back_up():
    Database.execute("INSERT INTO folders (name) VALUES ('F')")
    Database.commit()


def _spy(monkeypatch):
    calls = {"commands": [], "retention": []}
    monkeypatch.setattr(
        utils,
        "run_shell_command",
        lambda cmd, timeout=300: (calls["commands"].append(cmd), (True, "ok", "out"))[1],
    )
    real_cleanup = backup.cleanup_old_backups
    monkeypatch.setattr(
        backup,
        "cleanup_old_backups",
        lambda retention, location=None: (
            calls["retention"].append(retention),
            real_cleanup(retention, location),
        )[1],
    )
    return calls


class TestRunDueBackup:
    def test_takes_the_backup_prunes_and_runs_the_command(self, initialized_app, monkeypatch):
        calls = _spy(monkeypatch)
        _something_to_back_up()
        set_setting("backup_frequency", "daily")
        set_setting("backup_retention", "6_months")
        set_setting("post_backup_command", "echo done")

        result = backup.run_due_backup()

        assert result is not None and result["type"] == "full"
        assert calls["retention"] == ["6_months"]
        assert calls["commands"] == ["echo done"]
        assert backup.load_manifest().get("last_backup_check")  # the check was recorded

    def test_does_nothing_when_no_backup_is_due(self, initialized_app, monkeypatch):
        calls = _spy(monkeypatch)
        _something_to_back_up()
        set_setting("backup_frequency", "manual")
        assert backup.run_due_backup() is None
        assert calls == {"commands": [], "retention": []}

    def test_a_failing_command_does_not_fail_the_backup(self, initialized_app, monkeypatch):
        monkeypatch.setattr(
            utils, "run_shell_command", lambda cmd, timeout=300: (False, "timed out", "")
        )
        _something_to_back_up()
        set_setting("post_backup_command", "false")
        assert backup.run_due_backup() is not None


class TestAppExit:
    def test_exit_runs_the_shared_cycle(self, app, initialized_app, monkeypatch):
        ran = []
        monkeypatch.setattr(backup, "run_due_backup", lambda: ran.append(True))
        monkeypatch.setattr(main, "_cleanup_done", False)
        main._cleanup(app)
        assert ran == [True]

    def test_exit_after_a_lock_does_not_touch_the_archive(self, app, initialized_app, monkeypatch):
        ran = []
        monkeypatch.setattr(backup, "run_due_backup", lambda: ran.append(True))
        monkeypatch.setattr(main, "_cleanup_done", False)
        Database.close()
        Encryption.lock()
        main._cleanup(app)
        assert ran == []
        assert Database._connection is None

    def test_exit_no_longer_shells_out_on_its_own(self):
        import inspect

        assert "subprocess" not in inspect.getsource(main._cleanup)


class TestAFailedBackupIsSaid:
    """It went to the log and nowhere else (2026-12-31)."""

    def _main_window(self, client):
        Database.execute("INSERT INTO folders (name) VALUES ('Shown')")
        Database.commit()
        return client.get("/").get_data(as_text=True)

    def test_until_a_backup_works(self, authenticated_client, monkeypatch):
        def full_disk(location=None):
            raise OSError(28, "No space left on device")

        assert "Backups are failing" not in self._main_window(authenticated_client)
        real = backup.create_backup
        monkeypatch.setattr(backup, "create_backup", full_disk)
        for _ in range(2):
            try:
                backup.run_due_backup()
            except OSError:
                pass
        page = self._main_window(authenticated_client)
        assert "Backups are failing" in page and "No space left on device" in page

        monkeypatch.setattr(backup, "create_backup", real)
        assert backup.run_due_backup() is not None
        assert "Backups are failing" not in self._main_window(authenticated_client)

    def test_the_first_date_stands(self, initialized_app):
        backup.note_backup_failed(ValueError("one"))
        first = backup._read_backup_state()["backup_failure"]["since"]
        backup.note_backup_failed(ValueError("two"))
        again = backup._read_backup_state()["backup_failure"]
        assert again == {"since": first, "reason": "two"}

    def test_a_failing_command_is_said_too(self, initialized_app, monkeypatch):
        monkeypatch.setattr(utils, "run_shell_command", lambda c, timeout=300: (False, "no", ""))
        _something_to_back_up()
        set_setting("post_backup_command", "false")
        assert backup.run_due_backup() is not None
        assert "command after the last backup failed" in backup.backup_problem()
        monkeypatch.setattr(utils, "run_shell_command", lambda c, timeout=300: (True, "ok", ""))
        backup.finish_backup({}, None)
        assert backup.backup_problem() is None

    def test_old_backups_that_will_not_go_do_not_fail_it(self, initialized_app, monkeypatch):
        def refuses(retention, location=None):
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(backup, "cleanup_old_backups", refuses)
        _something_to_back_up()
        set_setting("backup_retention", "6_months")
        assert backup.run_due_backup() is not None
        assert backup.backup_problem() is None
