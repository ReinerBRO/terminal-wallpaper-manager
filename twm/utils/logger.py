from __future__ import annotations

import logging


DEFAULT_LOG_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"

# Third-party loggers that are excessively noisy at DEBUG level.
_NOISY_LOGGERS = ("PIL", "websockets", "asyncio", "urllib3", "httpx")


def setup_logging(level: str = "INFO") -> None:
    """Configure process-wide logging.

    The *twm* namespace uses the requested *level*; third-party loggers
    are clamped to WARNING so they don't drown out useful output.
    """
    resolved = getattr(logging, level.upper(), logging.INFO)

    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(level=resolved, format=DEFAULT_LOG_FORMAT)
    else:
        root.setLevel(resolved)

    # Let twm loggers honour the requested level.
    logging.getLogger("twm").setLevel(resolved)

    # Silence chatty third-party loggers.
    floor = max(resolved, logging.WARNING)
    for name in _NOISY_LOGGERS:
        logging.getLogger(name).setLevel(floor)
