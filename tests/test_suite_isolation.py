"""The suite must not be able to touch a real archive (2026-12-29).

The guard is tried on a stand-in folder holding a copy of conftest.py and
one dummy file, never on a real copy of MailRepo.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from core.config import Config
from tests.conftest import REAL_DATA, ROOT, SUITE_TMP


def _start_suite_in(repo: Path):
    (repo / "tests").mkdir(parents=True)
    shutil.copy(ROOT / "tests" / "conftest.py", repo / "tests" / "conftest.py")
    return subprocess.run(
        [sys.executable, "-B", str(repo / "tests" / "conftest.py")],
        capture_output=True, text=True, cwd=repo, timeout=60,
    )


@pytest.mark.parametrize("name", REAL_DATA)
def test_refuses_beside_real_data(tmp_path, name):
    marker = tmp_path / "repo" / name
    marker.parent.mkdir(parents=True)
    marker.write_text("dummy")
    result = _start_suite_in(tmp_path / "repo")
    assert result.returncode != 0
    assert "NOT RUN" in result.stderr and name in result.stderr


def test_the_list_covers_what_a_real_install_has(monkeypatch):
    monkeypatch.setattr(Config, "_base_path", Path("/repo"))
    real = {
        str(p.relative_to("/repo"))
        for p in (
            Config.get_database_path(),
            Config.get_salt_path(),
            Config.get_archive_path(),
            Config.get_backup_path(),
        )
    }
    assert real <= set(REAL_DATA)


def test_guard_comes_before_any_project_import(tmp_path):
    """With nothing to refuse, it gets as far as the first project import."""
    result = _start_suite_in(tmp_path / "repo")
    assert "NOT RUN" not in result.stderr
    assert "No module named 'web'" in result.stderr


def test_an_empty_path_is_not_the_repository():
    assert Path("").resolve() == SUITE_TMP
    assert ROOT not in SUITE_TMP.parents and SUITE_TMP != ROOT


def test_temp_files_stay_in_the_suite_folder(tmp_path):
    assert Path(tempfile.gettempdir()).resolve() == SUITE_TMP
    assert SUITE_TMP in tmp_path.resolve().parents


def test_data_folder_stays_inside_once_the_fixtures_are_gone(monkeypatch):
    """What a thread that outlives its test would see."""
    monkeypatch.undo()
    monkeypatch.setattr(Config, "_base_path", None)
    assert SUITE_TMP in Config.get_archive_path().parents
    assert SUITE_TMP in Config.get_state_path().parents
    assert os.environ["MAILREPO_DATA_DIR"].startswith(str(SUITE_TMP))


def test_simulated_data_loss_refuses_other_folders(tmp_path, monkeypatch):
    from tests import test_disaster_recovery

    monkeypatch.setattr(test_disaster_recovery.Config, "_base_path", Path("/nonexistent/mailrepo"))
    with pytest.raises(AssertionError, match="refusing to delete"):
        test_disaster_recovery._wipe_local_data()
