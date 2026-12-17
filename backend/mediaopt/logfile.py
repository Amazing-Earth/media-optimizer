"""Send everything that would be printed to a file, for running without a window."""

from __future__ import annotations

import logging.handlers
import sys
from pathlib import Path


class _LogStream:
    """Text stream that writes whole lines to the log; there is no console."""

    encoding = "utf-8"

    def __init__(self, logger: logging.Logger):
        self._log, self._rest = logger, ""

    def write(self, text: str) -> int:
        *lines, self._rest = (self._rest + text).split("\n")
        for line in lines:
            if line.strip():
                self._log.info(line.rstrip())
        return len(text)

    def flush(self) -> None:
        pass

    def isatty(self) -> bool:
        return False


def log_to_file(file: Path) -> None:
    handler = logging.handlers.RotatingFileHandler(file, maxBytes=5_000_000, backupCount=3,
                                                   encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger = logging.getLogger("mediaopt.service")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(handler)
    # A service has none of these, and Python and pywin32 also use the __names__ when stopping.
    sys.stdout = sys.stderr = sys.__stdout__ = sys.__stderr__ = _LogStream(logger)
