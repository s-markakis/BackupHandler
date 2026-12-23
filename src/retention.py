"""
retention.py - Backup Retention Policy Enforcement

Automatically cleans up old backup artefacts based on two complementary
strategies:
  - Age-based:   Remove artefacts older than N days.
  - Count-based: Keep only the N most recent artefacts of each series.

Only files this tool generates with a timestamp in their name are eligible:
ZIP archives (``backup_<ts>.zip``) and database dumps (``<db>_backup_<ts>.sql``),
encrypted or not. Everything else in a backup directory is the mirrored source
tree. Those files keep the mtime of the original, so an old one is a live file
that has not been edited lately, not a stale backup.
"""

import re
from datetime import datetime, timedelta
from pathlib import Path

_ARTEFACT = re.compile(
    r"(?P<series>backup_(?=.*\.zip)|.+_backup_(?=.*\.sql))(?P<ts>\d{8}_\d{6})\.(zip|sql)(\.enc)?"
)


def _collect_artefacts(backup_path):
    """Group generated artefacts by series, newest first: ``{series: [(when, path)]}``."""
    series = {}
    for entry in backup_path.iterdir():
        match = _ARTEFACT.fullmatch(entry.name)
        if not match or entry.is_symlink() or not entry.is_file():
            continue
        try:
            when = datetime.strptime(match["ts"], "%Y%m%d_%H%M%S")
        except ValueError:
            continue
        series.setdefault(match["series"], []).append((when, entry))
    for items in series.values():
        items.sort(reverse=True)
    return series


def cleanup_old_backups(logger, backup_dirs, max_age_days=0, max_count=0):
    """
    Remove old backup artefacts based on age and count retention policies.

    Parameters:
    - logger: Logger instance.
    - backup_dirs (list of str): Backup directories to apply retention to.
    - max_age_days (int): Remove artefacts older than this many days. 0 = disabled.
    - max_count (int): Keep only the N most recent artefacts per series. 0 = unlimited.
    """
    if max_age_days <= 0 and max_count <= 0:
        return

    cutoff = datetime.now() - timedelta(days=max_age_days) if max_age_days > 0 else datetime.min

    for backup_dir in backup_dirs:
        backup_path = Path(backup_dir)
        if not backup_path.is_dir():
            continue

        removed = 0
        for items in _collect_artefacts(backup_path).values():
            for position, (when, entry) in enumerate(items):
                if when < cutoff or (max_count > 0 and position >= max_count):
                    removed += _remove_file(logger, entry)

        if removed:
            logger.info(f"Retention cleanup: removed {removed} old backup(s) from {backup_dir}")


def _remove_file(logger, entry):
    """Delete one artefact. Errors are logged, not raised. Returns True if removed."""
    try:
        entry.unlink()
    except OSError as e:
        logger.error(f"Failed to remove {entry}: {e}")
        return False
    logger.info(f"Removed old backup file: {entry}")
    return True
