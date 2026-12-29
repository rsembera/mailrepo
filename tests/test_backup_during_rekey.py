"""Backups and key changes keep out of each other's way (2026-12-29).

On 2026-12-28 a full backup ran while a key rotation was re-encrypting the
archive. One file was replaced after it had been copied into the zip and
before its hash was taken, so the backup held the old version and MailRepo's
records said it held the new one. No later incremental would have picked it up.
"""

import hashlib
import os
import threading
import zipfile

import pytest

from core.config import Config
from core.encryption import Encryption
from utils import backup
from web.blueprints import auth

REL = "archive/1/a.eml.enc"


@pytest.fixture
def archive(initialized_app):
    path = Config.get_base_path() / REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(Encryption.encrypt(b"first"))
    return path


def _replace_once_copied(monkeypatch, path, data):
    """Replace ``path`` the moment its copy in the zip is complete."""

    class Zip(zipfile.ZipFile):
        def open(self, name, mode="r", **kwargs):
            handle = super().open(name, mode, **kwargs)
            if mode == "w" and getattr(name, "filename", name) == REL:
                close = handle.close

                def close_then_replace():
                    close()
                    tmp = path.with_suffix(".tmp")
                    tmp.write_bytes(data)
                    os.replace(tmp, path)

                handle.close = close_then_replace
            return handle

    monkeypatch.setattr(backup.zipfile, "ZipFile", Zip)


def _in_zip(info):
    with zipfile.ZipFile(Config.get_backup_path() / info["filename"]) as zf:
        return zf.read(REL)


@pytest.mark.parametrize("kind", ["full", "incremental"])
def test_file_replaced_during_a_backup_is_in_the_next_one(archive, monkeypatch, kind):
    if kind == "incremental":
        backup.create_full_backup()
        archive.write_bytes(Encryption.encrypt(b"second, longer"))
    old = archive.read_bytes()
    new = Encryption.encrypt(b"replacement")

    with monkeypatch.context() as m:
        _replace_once_copied(m, archive, new)
        make = backup.create_full_backup if kind == "full" else backup.create_incremental_backup
        info = make()

    assert archive.read_bytes() == new
    assert _in_zip(info) == old
    assert backup._get_baseline_hashes()[REL] == hashlib.sha256(old).hexdigest()
    following = backup.create_incremental_backup()
    assert following is not None and _in_zip(following) == new


def test_zip_entries_are_still_compressed(archive):
    archive.write_bytes(b"x" * 100_000)
    info = backup.create_full_backup()
    with zipfile.ZipFile(Config.get_backup_path() / info["filename"]) as zf:
        entry = zf.getinfo(REL)
    assert entry.file_size == 100_000 and entry.compress_size < 5_000


def test_a_backup_waits_for_a_key_change(archive):
    done = threading.Event()

    def run():
        backup.create_full_backup()
        done.set()

    with Encryption.rekeying():
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        assert not done.wait(0.5)
    assert done.wait(20)
    thread.join()


def test_rotation_holds_backups_off_from_the_start(monkeypatch):
    """From before its state file is written, not only during the file walk."""
    from core import master_rotation

    free = []

    def try_lock():
        got = backup.backup_lock.acquire(blocking=False)
        free.append(got)
        if got:
            backup.backup_lock.release()

    def pass_(*args, **kwargs):
        t = threading.Thread(target=try_lock)
        t.start()
        t.join()
        return "KEY"

    monkeypatch.setattr(master_rotation, "_rotate_once", pass_)
    master_rotation.rotate_master_key("whatever")
    assert free == [False]


class TestOneRotationAtATime:
    PASSWORD = "TestPassword123!"

    def _start(self, client):
        return client.post("/auth/api/rotate-master-key", json={"password": self.PASSWORD})

    def test_start_is_refused_while_one_runs(self, authenticated_client):
        assert auth._claim_rotation()
        try:
            response = self._start(authenticated_client)
            assert response.status_code == 409
            assert "already running" in response.get_json()["error"]
        finally:
            auth._release_rotation()
        assert self._start(authenticated_client).status_code == 200

    def test_two_queued_jobs_do_not_both_run(self, authenticated_client, monkeypatch):
        """Both forms were submitted before either stream was opened."""
        ran = []
        monkeypatch.setattr("core.master_rotation.rotate_master_key", lambda *a, **k: ran.append(1))
        job = self._start(authenticated_client).get_json()["job_id"]
        url = f"/auth/api/rotate-master-key-progress/{job}"
        assert auth._claim_rotation()
        try:
            stream = authenticated_client.get(url).get_data(as_text=True)
        finally:
            auth._release_rotation()
        assert "already running" in stream and not ran

    def test_a_failed_rotation_lets_the_next_one_start(self, authenticated_client, monkeypatch):
        def fail(*args, **kwargs):
            raise RuntimeError("boom")

        monkeypatch.setattr("core.master_rotation.rotate_master_key", fail)
        job = self._start(authenticated_client).get_json()["job_id"]
        stream = authenticated_client.get(f"/auth/api/rotate-master-key-progress/{job}")
        assert "boom" in stream.get_data(as_text=True)
        assert self._start(authenticated_client).status_code == 200
