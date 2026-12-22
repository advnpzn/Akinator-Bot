"""SQLite online backup; safe while the bot is writing to its WAL."""

import argparse
import contextlib
import os
import sqlite3
import time
from pathlib import Path


def prune_backups(directory: Path, retention_days: int) -> int:
    if retention_days < 1 or not directory.is_dir():
        return 0
    cutoff = time.time() - retention_days * 86400
    removed = 0
    for path in directory.glob("backup-*.db"):
        try:
            if path.is_file() and path.stat().st_mtime < cutoff:
                path.unlink()
                removed += 1
        except OSError:
            continue
    return removed


def backup(source: Path, destination: Path) -> None:
    if source.resolve() == destination.resolve():
        raise ValueError("Backup destination must differ from the database")
    if not source.is_file():
        raise FileNotFoundError(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation protects existing backups; permissions protect profiles.
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with contextlib.closing(
            sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
        ) as src:
            with contextlib.closing(sqlite3.connect(destination)) as dst:
                src.backup(dst)
                dst.execute("PRAGMA journal_mode=DELETE")
                if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("Backup integrity check failed")
    except BaseException:
        destination.unlink(missing_ok=True)
        for suffix in ("-wal", "-shm"):
            Path(str(destination) + suffix).unlink(missing_ok=True)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument(
        "--source", type=Path, default=Path(os.getenv("DATABASE_PATH", "data/akinator.db"))
    )
    args = parser.parse_args()
    backup(args.source, args.destination)


if __name__ == "__main__":
    main()
