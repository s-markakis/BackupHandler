"""Retention must only ever remove artefacts this tool created.

Local backups mirror the source tree directly into the backup directory and
keep the source mtime, so "old" there means "not edited lately", not "stale".
"""

from __future__ import annotations

import os
import time
from datetime import datetime, timedelta

import pytest

from src.retention import cleanup_old_backups


def _stamp(days_ago):
    return (datetime.now() - timedelta(days=days_ago)).strftime("%Y%m%d_%H%M%S")


def _names(path):
    return {p.name for p in path.iterdir()}


@pytest.fixture
def mirror(tmp_dir):
    """A mirrored source tree whose files were last edited 90 days ago."""
    (tmp_dir / "docs").mkdir()
    (tmp_dir / "docs" / "deed.pdf").write_text("x")
    (tmp_dir / "contract.pdf").write_text("x")
    old = time.time() - 90 * 86400
    for p in (tmp_dir / "docs" / "deed.pdf", tmp_dir / "docs", tmp_dir / "contract.pdf"):
        os.utime(p, (old, old))
    return tmp_dir


@pytest.mark.parametrize("policy", [{"max_age_days": 30}, {"max_count": 1}])
def test_mirrored_files_are_never_removed(mirror, logger, policy):
    cleanup_old_backups(logger, [str(mirror)], **policy)
    assert _names(mirror) == {"docs", "contract.pdf"}


@pytest.mark.parametrize("suffix", ["", ".enc"])
def test_age_policy_removes_old_archives_and_dumps(tmp_dir, logger, suffix):
    old, new = _stamp(40), _stamp(1)
    for name in (
        f"backup_{old}.zip",
        f"backup_{new}.zip",
        f"shop_backup_{old}.sql",
        f"shop_backup_{new}.sql",
    ):
        (tmp_dir / (name + suffix)).write_text("x")
    cleanup_old_backups(logger, [str(tmp_dir)], max_age_days=30)
    assert _names(tmp_dir) == {f"backup_{new}.zip{suffix}", f"shop_backup_{new}.sql{suffix}"}


def test_count_policy_is_applied_per_series(tmp_dir, logger):
    """Daily database dumps must not push the archives out of the window."""
    zips = [f"backup_{_stamp(d)}.zip" for d in (5, 6, 7)]
    dumps = [f"shop_backup_{_stamp(d)}.sql" for d in (1, 2, 3)]
    for name in zips + dumps:
        (tmp_dir / name).write_text("x")
    cleanup_old_backups(logger, [str(tmp_dir)], max_count=2)
    assert _names(tmp_dir) == {*zips[:2], *dumps[:2]}


@pytest.mark.parametrize("policy", [{"max_age_days": 1}, {"max_count": 1}])
def test_smallest_policy_value_is_honoured(tmp_dir, logger, policy):
    new, old = f"backup_{_stamp(0)}.zip", f"backup_{_stamp(2)}.zip"
    for name in (new, old):
        (tmp_dir / name).write_text("x")
    cleanup_old_backups(logger, [str(tmp_dir)])  # both policies off by default
    assert _names(tmp_dir) == {new, old}
    cleanup_old_backups(logger, [str(tmp_dir)], **policy)
    assert _names(tmp_dir) == {new}


def test_lookalike_names_are_left_alone(tmp_dir, logger):
    """A user's own file, or an impossible date, is not one of our artefacts."""
    names = {"backup_final.zip", "backup_20200101.zip", "backup_20209999_000000.zip", "notes.sql"}
    for name in names:
        (tmp_dir / name).write_text("x")
    (tmp_dir / f"backup_{_stamp(90)}.zip").mkdir()  # a directory, not an archive
    before = _names(tmp_dir)
    cleanup_old_backups(logger, [str(tmp_dir)], max_age_days=1, max_count=1)
    assert _names(tmp_dir) == before


def test_disabled_policies_and_missing_directory_are_noops(tmp_dir, logger):
    (tmp_dir / f"backup_{_stamp(400)}.zip").write_text("x")
    cleanup_old_backups(logger, [str(tmp_dir)])
    cleanup_old_backups(logger, [str(tmp_dir / "missing")], max_age_days=1)
    assert len(_names(tmp_dir)) == 1
