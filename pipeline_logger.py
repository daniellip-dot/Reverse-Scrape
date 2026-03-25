"""
Pipeline logging module for centralized log management.
Provides consistent logging across all pipeline modules.
"""

import logging
import os
from datetime import datetime
from pathlib import Path

class PipelineLogger:
    """Centralized logger for PE sourcing pipeline."""

    _instance = None
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if PipelineLogger._initialized:
            return

        self.logger = logging.getLogger("pipeline")
        self.logger.setLevel(logging.DEBUG)

        # Create logs directory if it doesn't exist
        log_dir = os.path.join(os.environ.get("OUTPUT_DIR", "."), "logs")
        os.makedirs(log_dir, exist_ok=True)

        # File handler - detailed log file
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        log_file = os.path.join(log_dir, f"pipeline_{timestamp}.log")
        file_handler = logging.FileHandler(log_file)
        file_handler.setLevel(logging.DEBUG)
        file_formatter = logging.Formatter(
            "%(asctime)s | %(levelname)-8s | %(name)-20s | %(funcName)-20s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        )
        file_handler.setFormatter(file_formatter)
        self.logger.addHandler(file_handler)

        # Console handler - summary logging
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_formatter = logging.Formatter(
            "%(levelname)-8s | %(name)-20s | %(message)s"
        )
        console_handler.setFormatter(console_formatter)
        self.logger.addHandler(console_handler)

        self.log_file = log_file
        PipelineLogger._initialized = True

        self.debug(f"Logging initialized. Log file: {log_file}")

    def get_logger(self, name):
        """Get a logger for a specific module."""
        return logging.getLogger(f"pipeline.{name}")

    def debug(self, message):
        """Log debug message."""
        self.logger.debug(message)

    def info(self, message):
        """Log info message."""
        self.logger.info(message)

    def warning(self, message):
        """Log warning message."""
        self.logger.warning(message)

    def error(self, message):
        """Log error message."""
        self.logger.error(message)

    def critical(self, message):
        """Log critical message."""
        self.logger.critical(message)

    def exception(self, message):
        """Log exception with traceback."""
        self.logger.exception(message)


# Global logger instance
_pipeline_logger = None

def get_pipeline_logger():
    """Get the global pipeline logger."""
    global _pipeline_logger
    if _pipeline_logger is None:
        _pipeline_logger = PipelineLogger()
    return _pipeline_logger

def get_module_logger(module_name):
    """Get a logger for a specific module."""
    return get_pipeline_logger().get_logger(module_name)
