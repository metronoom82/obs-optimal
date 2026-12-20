"""
Gecentraliseerde logging-module voor OBS 4K Optimizer.

Biedt een configureerbare logger met zowel console- als file-output,
logrotatie en gestructureerde logformaten.
"""

import logging
import logging.handlers
import os
from pathlib import Path
from datetime import datetime

from constants import (
    LOG_FILE_NAME,
    LOG_MAX_BYTES,
    LOG_BACKUP_COUNT,
    LOG_FORMAT,
    LOG_DATE_FORMAT,
    APP_NAME,
)


class OptimizerLogger:
    """Gecentraliseerde logger voor de OBS 4K Optimizer applicatie."""
    
    _instance = None
    _logger = None
    
    def __new__(cls, *args, **kwargs):
        """Singleton-patroon - zorgt voor één logger instantie."""
        if cls._instance is None:
            cls._instance = super(OptimizerLogger, cls).__new__(cls)
        return cls._instance
    
    def __init__(
        self,
        log_dir: Path = None,
        log_level: int = logging.INFO,
        console_output: bool = True,
    ) -> None:
        r"""
        Initialiseer de logger.
        
        Args:
            log_dir: Directory voor logbestanden. Standaard: %LOCALAPPDATA%\OBS4KOptimizer\logs
            log_level: Minimum log-level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
            console_output: Of logs ook naar console gestuurd moeten worden
        """
        # Voorkom herinitialisatie bij singleton
        if self._logger is not None:
            return
            
        # Bepaal log-directory
        if log_dir is None:
            local_appdata = os.environ.get("LOCALAPPDATA", os.environ.get("APPDATA", "."))
            log_dir = Path(local_appdata) / "OBS4KOptimizer" / "logs"
        
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        # Maak logger aan
        self._logger = logging.getLogger(APP_NAME)
        self._logger.setLevel(log_level)
        self._logger.handlers = []  # Verwijder bestaande handlers
        
        # Voeg formatter toe
        formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
        
        # File handler met rotatie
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
        
        # Console handler
        if console_output:
            console_handler = logging.StreamHandler()
            console_handler.setLevel(log_level)
            console_handler.setFormatter(formatter)
            self._logger.addHandler(console_handler)
        
        self._logger.info(f"{APP_NAME} logger geinitialiseerd")
        self._logger.info(f"Logbestand: {log_file}")
    
    @property
    def logger(self) -> logging.Logger:
        """Retourneer de geconfigureerde logger."""
        return self._logger
    
    def debug(self, msg: str, *args, **kwargs):
        """Log debug-bericht."""
        self._logger.debug(msg, *args, **kwargs)
    
    def info(self, msg: str, *args, **kwargs):
        """Log info-bericht."""
        self._logger.info(msg, *args, **kwargs)
    
    def warning(self, msg: str, *args, **kwargs):
        """Log waarschuwing."""
        self._logger.warning(msg, *args, **kwargs)
    
    def error(self, msg: str, *args, **kwargs):
        """Log fout."""
        self._logger.error(msg, *args, **kwargs)
    
    def critical(self, msg: str, *args, **kwargs):
        """Log kritieke fout."""
        self._logger.critical(msg, *args, **kwargs)
    
    def get_log_file_path(self) -> Path:
        """Retourneer het pad naar het huidige logbestand."""
        return self.log_dir / LOG_FILE_NAME
    
    def get_recent_logs(self, count: int = 5) -> list:
        """
        Retourneer de laatste logregels.
        
        Args:
            count: Aantal regels om te retourneren
            
        Returns:
            Lijst met logregels
        """
        log_file = self.get_log_file_path()
        if not log_file.exists():
            return []
        
        try:
            with open(log_file, "r", encoding="utf-8") as f:
                lines = f.readlines()
                return lines[-count:] if len(lines) > count else lines
        except Exception as e:
            self._logger.error(f"Kon logbestand niet lezen: {e}")
            return []


# Globale logger instantie
_logger_instance = None


def get_logger() -> OptimizerLogger:
    """
    Retourneer de globale logger instantie.
    
    Returns:
        OptimizerLogger instantie
    """
    global _logger_instance
    if _logger_instance is None:
        _logger_instance = OptimizerLogger()
    return _logger_instance


def init_logger(
    log_dir: Path = None,
    log_level: int = logging.INFO,
    console_output: bool = True,
) -> OptimizerLogger:
    """
    Initialiseer de globale logger.
    
    Args:
        log_dir: Directory voor logbestanden
        log_level: Minimum log-level
        console_output: Of logs naar console moeten
        
    Returns:
        Geconfigureerde OptimizerLogger
    """
    global _logger_instance
    _logger_instance = OptimizerLogger(
        log_dir=log_dir,
        log_level=log_level,
        console_output=console_output,
    )
    return _logger_instance
