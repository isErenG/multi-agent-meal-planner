"""
Structured logging configuration with trace ID support.
"""

import json
import logging
import sys
import time
from contextvars import ContextVar
from typing import Any, Optional

# Context variable for trace ID
trace_id_var: ContextVar[Optional[str]] = ContextVar("trace_id", default=None)


class StructuredFormatter(logging.Formatter):
    """
    JSON formatter for structured logging.
    """

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            "timestamp": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Add trace ID if available
        trace_id = trace_id_var.get()
        if trace_id:
            log_data["trace_id"] = trace_id

        # Add extra fields
        if hasattr(record, "extra_fields"):
            log_data.update(record.extra_fields)

        # Add exception info
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_data)


class ConsoleFormatter(logging.Formatter):
    """
    Human-readable formatter for console output.
    """

    COLORS = {
        "DEBUG": "\033[36m",  # Cyan
        "INFO": "\033[32m",  # Green
        "WARNING": "\033[33m",  # Yellow
        "ERROR": "\033[31m",  # Red
        "CRITICAL": "\033[35m",  # Magenta
    }
    RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, "")
        reset = self.RESET

        # Format trace ID
        trace_id = trace_id_var.get()
        trace_str = f"[{trace_id[:8]}] " if trace_id else ""

        # Format timestamp
        timestamp = self.formatTime(record, "%H:%M:%S")

        # Format message
        msg = record.getMessage()

        # Build log line
        log_line = f"{timestamp} {color}{record.levelname:8}{reset} {trace_str}{record.name}: {msg}"

        # Add exception
        if record.exc_info:
            log_line += "\n" + self.formatException(record.exc_info)

        return log_line


def setup_logging(
    level: str = "INFO",
    json_output: bool = False,
) -> None:
    """
    Configure logging for the application.

    Args:
        level: Log level (DEBUG, INFO, WARNING, ERROR)
        json_output: If True, output JSON logs; otherwise human-readable
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper()))

    # Remove existing handlers
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # Create handler
    handler = logging.StreamHandler(sys.stdout)

    if json_output:
        handler.setFormatter(StructuredFormatter())
    else:
        handler.setFormatter(ConsoleFormatter())

    root_logger.addHandler(handler)

    # Reduce noise from third-party libraries
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Get a logger with the given name."""
    return logging.getLogger(name)


def set_trace_id(trace_id: str) -> None:
    """Set the trace ID for the current context."""
    trace_id_var.set(trace_id)


def get_trace_id() -> Optional[str]:
    """Get the current trace ID."""
    return trace_id_var.get()


class LogContext:
    """
    Context manager for setting trace ID.
    """

    def __init__(self, trace_id: str):
        self.trace_id = trace_id
        self.token = None

    def __enter__(self):
        self.token = trace_id_var.set(self.trace_id)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        trace_id_var.reset(self.token)


def log_with_context(
    logger: logging.Logger,
    level: int,
    msg: str,
    **extra_fields: Any,
) -> None:
    """
    Log a message with extra context fields.
    """
    record = logger.makeRecord(
        logger.name,
        level,
        "",
        0,
        msg,
        (),
        None,
    )
    record.extra_fields = extra_fields
    logger.handle(record)

