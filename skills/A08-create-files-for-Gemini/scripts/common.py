"""Shared bootstrap utilities for A08 Office CLI scripts."""

from pathlib import Path
import sys

SCRIPTS_DIR = Path(__file__).resolve().parent


def setup_script_env() -> None:
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.append(str(SCRIPTS_DIR))
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
