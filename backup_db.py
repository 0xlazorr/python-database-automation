#!/usr/bin/env python3
"""backup_db.py - Automated Database Backup Utility with Compression and Rotation.

Creates a consistent logical SQL dump using SQLite's iterdump(), compresses
it into a gzip archive (.sql.gz) with timestamped naming, rotates older archives
to respect the BACKUP_KEEP retention limit, and logs all operations.
"""

from __future__ import annotations

import os
import sys
import gzip
import tempfile
from datetime import datetime
from pathlib import Path

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (
    get_db_connection,
    setup_logger,
    parse_backup_keep,
    DB_PATH,
    BACKUPS_DIR,
    BACKUP_KEEP
)

logger = setup_logger("backup_db")


def create_backup(db_path: str = None, backup_dir: Path = None, keep_count: int = None) -> tuple[Path, int, int]:
    """Generates a compressed database backup and rotates old archives.
    
    Returns:
        (backup_file_path, file_size_bytes, archives_kept_count)
    """
    path = db_path or DB_PATH
    out_dir = backup_dir or BACKUPS_DIR
    keep = parse_backup_keep(keep_count, default=BACKUP_KEEP)

    out_dir.mkdir(parents=True, exist_ok=True)

    # Verify database exists before attempting backup
    if not Path(path).exists():
        logger.error(f"Database file not found: {path}")
        raise FileNotFoundError(f"Database file not found: {path}")

    # Connect to database and atomically dump compressed SQL
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_filename = f"records_{timestamp}.sql.gz"
    backup_file_path = out_dir / backup_filename

    conn = get_db_connection(path)
    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".records_", suffix=".sql.gz.tmp", dir=str(out_dir))
    tmp_path = Path(tmp_name)
    try:
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        with os.fdopen(tmp_fd, "wb") as raw_tmp:
            with gzip.GzipFile(filename=backup_filename, mode="wb", fileobj=raw_tmp) as gz_raw:
                gz_raw.write(b"PRAGMA foreign_keys = OFF;\n")
                for line in conn.iterdump():
                    gz_raw.write(f"{line}\n".encode("utf-8"))
                gz_raw.write(b"PRAGMA foreign_keys = ON;\n")
        os.replace(tmp_path, backup_file_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    finally:
        conn.close()

    file_size = backup_file_path.stat().st_size

    # Archive Rotation: keep newest `keep` archives, delete older ones
    archives = sorted(
        out_dir.glob("records_*.sql.gz"),
        key=lambda p: p.stat().st_mtime,
        reverse=True
    )

    deleted_count = 0
    if len(archives) > keep:
        to_delete = archives[keep:]
        for old_file in to_delete:
            try:
                old_file.unlink()
                deleted_count += 1
            except OSError as e:
                logger.error(f"Failed to prune old archive {old_file}: {e}")

    # Re-evaluate remaining archives
    remaining_archives = sorted(out_dir.glob("records_*.sql.gz"))
    archives_kept = len(remaining_archives)

    # Relative display path
    rel_path = f"backups/{backup_filename}"
    logger.info(f"backup created: {rel_path} size={file_size} bytes kept={archives_kept} deleted={deleted_count}")

    print(f"Backup created : {rel_path} ({file_size} bytes)")
    print(f"Archives kept  : {archives_kept}")

    return backup_file_path, file_size, archives_kept


if __name__ == "__main__":
    create_backup()
