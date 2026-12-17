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
    args = [python] + list(argv if argv is not None else sys.argv)
    logger.info("Restarting application: %s", args)
    execv(python, args)
