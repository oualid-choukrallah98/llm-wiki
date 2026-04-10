"""
watcher.py — Watch raw/ for new files and auto-trigger ingestor + indexer.

Usage:
    python watcher.py
    python watcher.py --raw-dir /custom/path
"""

import logging
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import click
from watchdog.events import FileCreatedEvent, FileMovedEvent, FileSystemEventHandler
from watchdog.observers import Observer

RAW_DIR = Path(__file__).parent.parent / "raw"
LOG_PATH = Path(__file__).parent.parent / "outputs" / "watcher.log"
SRC_DIR = Path(__file__).parent

SUPPORTED_EXTENSIONS = {".md", ".txt", ".pdf", ".html", ".htm", ".rst"}


def setup_logger() -> logging.Logger:
    LOG_PATH.parent.mkdir(exist_ok=True)
    logger = logging.getLogger("watcher")
    logger.setLevel(logging.INFO)

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    fh = logging.FileHandler(LOG_PATH, encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.addHandler(sh)

    return logger


def process_file(path: Path, logger: logging.Logger):
    """Run ingestor then indexer on a newly detected file."""
    if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        logger.info(f"Skipped (unsupported extension): {path.name}")
        return

    logger.info(f"New file detected: {path}")

    # Run ingestor
    ingestor = SRC_DIR / "ingestor.py"
    logger.info(f"Running ingestor on {path.name}...")
    result = subprocess.run(
        [sys.executable, str(ingestor), str(path), "--no-index"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        logger.error(f"Ingestor failed:\n{result.stderr}")
        return
    logger.info(f"Ingestor output:\n{result.stdout.strip()}")

    # Run indexer
    indexer = SRC_DIR / "indexer.py"
    logger.info("Running indexer...")
    result = subprocess.run(
        [sys.executable, str(indexer)],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        logger.error(f"Indexer failed:\n{result.stderr}")
    else:
        logger.info("Index updated.")


class RawDirHandler(FileSystemEventHandler):
    def __init__(self, logger: logging.Logger):
        self.logger = logger
        self._seen: set[str] = set()

    def on_created(self, event: FileCreatedEvent):
        if event.is_directory:
            return
        path = Path(event.src_path)
        if str(path) not in self._seen:
            self._seen.add(str(path))
            process_file(path, self.logger)

    def on_moved(self, event: FileMovedEvent):
        if event.is_directory:
            return
        path = Path(event.dest_path)
        if str(path) not in self._seen:
            self._seen.add(str(path))
            process_file(path, self.logger)


@click.command()
@click.option(
    "--raw-dir",
    default=None,
    help="Directory to watch (default: raw/ next to this script).",
)
def main(raw_dir: str | None):
    """Watch raw/ directory for new files and auto-ingest them."""
    watch_path = Path(raw_dir) if raw_dir else RAW_DIR
    watch_path.mkdir(exist_ok=True)

    logger = setup_logger()
    logger.info(f"Watching: {watch_path.resolve()}")
    logger.info(f"Log: {LOG_PATH.resolve()}")

    handler = RawDirHandler(logger)
    observer = Observer()
    observer.schedule(handler, str(watch_path), recursive=False)
    observer.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Watcher stopped.")
        observer.stop()

    observer.join()


if __name__ == "__main__":
    main()
