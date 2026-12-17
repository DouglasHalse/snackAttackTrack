"""Restart the application process after a restore or update."""

import os
import sys
from typing import Callable, Optional, Sequence

from logger import get_logger

logger = get_logger(__name__)


def restart_app(
    execv: Callable = os.execv,
    python_executable: Optional[str] = None,
    argv: Optional[Sequence[str]] = None,
) -> None:
    """Replace the current process with a freshly started application."""
    python = python_executable or sys.executable
    # Kivy removes the leading "--" from sys.argv on startup; put it back so
    # the relaunched process hands the app flags to argparse, not to Kivy.
    raw_args = list(argv if argv is not None else sys.argv)
    if raw_args and "--" not in raw_args:
        raw_args.insert(1, "--")
    args = [python] + raw_args
    logger.info("Restarting application: %s", args)
    execv(python, args)
