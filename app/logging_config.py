"""Structured JSON logging.

Every log line is one JSON object. The student name and ID are added to every
line so they are visible in Loki/Grafana screenshots.
"""
import json
import logging
import os
import sys
from datetime import datetime, timezone

STUDENT_NAME = "Yusuf Taha Çebi"
STUDENT_ID = "20222022788"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname.lower(),  # info / warning / error
            "logger": record.name,
            "message": record.getMessage(),
            "student": STUDENT_NAME,
            "student_id": STUDENT_ID,
        }
        # Extra fields passed with logger.info("...", extra={"fields": {...}})
        entry.update(getattr(record, "fields", {}))
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, ensure_ascii=False)


def setup_logging() -> logging.Logger:
    logger = logging.getLogger("eventix")
    logger.setLevel(os.getenv("LOG_LEVEL", "INFO"))
    logger.handlers.clear()
    formatter = JsonFormatter()

    # 1) stdout -> visible with `docker compose logs app`
    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setFormatter(formatter)
    logger.addHandler(stdout_handler)

    # 2) optional file -> read by Grafana Alloy and shipped to Loki
    log_file = os.getenv("LOG_FILE")
    if log_file:
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    logger.propagate = False
    return logger
