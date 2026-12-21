"""
Gecentraliseerde logging-module voor OBS 4K Optimizer.

Robuust tegen ontbrekende/alleen-lezen logmappen: de logger mag nooit crashen
bij het importeren van een module.
"""

import logging
import logging.handlers
import os
from pathlib import Path

from .constants import (
    LOG_FILE_NAME,
    LOG_MAX_BYTES,
    LOG_BACKUP_COUNT,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    APP_NAME,
)


def _default_log_dir() -> Path:
    local_appdata = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if local_appdata:
        return Path(local_appdata) / "OBS4KOptimizer" / "logs"
    return Path.home() / ".local" / "share" / "OBS4KOptimizer" / "logs"


class OptimizerLogger:
    """Gecentraliseerde logger voor de OBS 4K Optimizer applicatie."""

    def __init__(
        self,
        log_dir: Path = None,
        log_level: int = logging.INFO,
        console_output: bool = False,
    ) -> None:
        self.log_dir = Path(log_dir) if log_dir is not None else _default_log_dir()
        self._logger = logging.getLogger(APP_NAME)
        self._logger.setLevel(log_level)
        self._logger.propagate = False
        # Oude handlers expliciet sluiten (anders houdt RotatingFileHandler een open bestandshandle vast,
        # wat op Windows PermissionError geeft bij het opruimen van logmappen!).
        for handler in list(self._logger.handlers):
            try:
                self._logger.removeHandler(handler)
                handler.close()
            except Exception:
                pass

        formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)

        try:
            self.log_dir.mkdir(parents=True, exist_ok=True)
            log_file = self.log_dir / LOG_FILE_NAME
            file_handler = logging.handlers.RotatingFileHandler(
                log_file,
                maxBytes=LOG_MAX_BYTES,
                backupCount=LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            file_handler.setLevel(log_level)
            file_handler.setFormatter(formatter)
            self._logger.addHandler(file_handler)
        except Exception:
            # Vallen terug op alleen console/stderr als bestand-loggen niet kan.
            self._logger.addHandler(logging.NullHandler())

        if console_output:
            console_handler = logging.StreamHandler()
            console_handler.setLevel(log_level)
            console_handler.setFormatter(formatter)
            self._logger.addHandler(console_handler)

        self._logger.info("%s logger geinitialiseerd", APP_NAME)

    def debug(self, msg, *args, **kwargs):
        self._logger.debug(msg, *args, **kwargs)

    def info(self, msg, *args, **kwargs):
        self._logger.info(msg, *args, **kwargs)

    def warning(self, msg, *args, **kwargs):
        self._logger.warning(msg, *args, **kwargs)

    def error(self, msg, *args, **kwargs):
        self._logger.error(msg, *args, **kwargs)

    def critical(self, msg, *args, **kwargs):
        self._logger.critical(msg, *args, **kwargs)

    def exception(self, msg, *args, **kwargs):
        self._logger.exception(msg, *args, **kwargs)

    def get_log_file_path(self) -> Path:
        return self.log_dir / LOG_FILE_NAME

    def get_recent_logs(self, count: int = 5) -> list:
        log_file = self.get_log_file_path()
        if not log_file.exists():
            return []
        try:
            lines = log_file.read_text(encoding="utf-8", errors="replace").splitlines(True)
            return lines[-count:] if len(lines) > count else lines
        except Exception as e:
            self._logger.error("Kon logbestand niet lezen: %s", e)
            return []


_logger_instance = None


def get_logger() -> OptimizerLogger:
    global _logger_instance
    if _logger_instance is None:
        _logger_instance = OptimizerLogger()
    return _logger_instance


def init_logger(
    log_dir: Path = None,
    log_level: int = logging.INFO,
    console_output: bool = True,
) -> OptimizerLogger:
    global _logger_instance
    _logger_instance = OptimizerLogger(
        log_dir=log_dir,
        log_level=log_level,
        console_output=console_output,
    )
    return _logger_instance
