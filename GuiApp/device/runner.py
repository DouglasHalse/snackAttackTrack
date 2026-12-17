"""Subprocess wrapper used by device services.

Always invokes command argument lists (never a shell), forces a stable C
locale for parser-friendly output, and returns failures as values rather than
raising, so UI callers can map errors to friendly messages.
"""

import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Mapping, Optional, Sequence, Tuple

DEFAULT_TIMEOUT = 15


@dataclass
class CommandResult:
    args: Tuple[str, ...]
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    @property
    def detail(self) -> str:
        return (self.stderr or self.stdout or "").strip()


class CommandRunner:
    """Run system commands with timeouts and a C locale."""

    def __init__(self, which=shutil.which):
        self._which = which

    def which(self, name: str) -> Optional[str]:
        return self._which(name)

    def run(
        self,
        args: Sequence[str],
        timeout: float = DEFAULT_TIMEOUT,
        env: Optional[Mapping[str, str]] = None,
        stdin_text: Optional[str] = None,
    ) -> CommandResult:
        command = [str(arg) for arg in args]
        merged_env = os.environ.copy()
        merged_env["LC_ALL"] = "C"
        merged_env["LANG"] = "C"
        if env:
            merged_env.update(env)

        try:
            completed = subprocess.run(
                command,
                input=stdin_text,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=merged_env,
                check=False,
            )
        except FileNotFoundError as error:
            return CommandResult(tuple(command), 127, "", str(error))
        except subprocess.TimeoutExpired as error:
            stdout = self._decode(error.stdout)
            stderr = self._decode(error.stderr)
            detail = f"Timed out after {timeout:g} seconds"
            return CommandResult(tuple(command), 124, stdout, stderr or detail)
        except OSError as error:
            return CommandResult(tuple(command), 126, "", str(error))

        return CommandResult(
            tuple(command),
            completed.returncode,
            completed.stdout or "",
            completed.stderr or "",
        )

    @staticmethod
    def _decode(value) -> str:
        if value is None:
            return ""
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return str(value)
