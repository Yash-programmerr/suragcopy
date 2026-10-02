"""Centralized logging configuration."""

import logging
import sys

from app.core.config import get_settings


def configure_logging() -> None:
    """Configure root logging once, at application startup."""
    settings = get_settings()

    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        stream=sys.stdout,
    )

    # Quiet noisy third-party loggers by default; adjust per-phase as needed.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
