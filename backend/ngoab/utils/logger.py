import os
import sys
from pathlib import Path

from loguru import logger


def _env_flag(name: str, default: bool = False) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)
LOGURU_ENQUEUE = _env_flag("LOGURU_ENQUEUE", default=False)
LOGURU_FILE_LOGGING = _env_flag("LOGURU_FILE_LOGGING", default=True)
LOG_JSON = _env_flag("LOG_JSON", default=False)

logger.remove()

if LOG_JSON:
    logger.add(
        sys.stdout,
        format="{message}",
        serialize=True,
        level="INFO",
        enqueue=LOGURU_ENQUEUE,
    )
else:
    logger.add(
        sys.stdout,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
        level="INFO",
        enqueue=LOGURU_ENQUEUE,
        backtrace=False,
        diagnose=False,
    )

if LOGURU_FILE_LOGGING:
    try:
        if LOG_JSON:
            logger.add(
                LOG_DIR / "app.json.log",
                rotation="10 MB",
                retention="7 days",
                compression="zip",
                serialize=True,
                level="DEBUG",
                enqueue=LOGURU_ENQUEUE,
            )
        else:
            logger.add(
                LOG_DIR / "app.log",
                rotation="10 MB",
                retention="7 days",
                compression="zip",
                level="DEBUG",
                encoding="utf-8",
                enqueue=LOGURU_ENQUEUE,
                backtrace=False,
                diagnose=False,
            )
    except OSError:
        logger.warning("File logging disabled because logs directory is not writable.")
