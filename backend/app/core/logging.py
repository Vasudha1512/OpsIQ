"""Logging configuration for OpsIQ backend."""

import logging
import sys


def configure_logging(level: str = "INFO") -> None:
    """Configure consistent console logging without leaking sensitive values."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
        force=True,
    )
    # Keep verbose third-party loggers reasonable
    logging.getLogger("pymongo").setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").setLevel(logging.INFO)
