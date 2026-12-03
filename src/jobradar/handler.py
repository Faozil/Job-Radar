from __future__ import annotations

import json
import logging
import os
from typing import Any

from . import metrics
from .config import AppConfig, load_config
from .notify import EmailNotifier, parse_recipients
from .pipeline import run
from .sources import build_sources
from .store import DynamoStore

logger = logging.getLogger()
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

# Kept between warm invocations, so config and secrets are read once per container.
_cache: dict[str, Any] = {}


def _ssm_value(name: str) -> str:
    if "ssm" not in _cache:
        import boto3  # included in the Lambda Python runtime

        _cache["ssm"] = boto3.client("ssm")
    response = _cache["ssm"].get_parameter(Name=name, WithDecryption=True)
    return str(response["Parameter"]["Value"]).strip()


def _config() -> AppConfig:
    if "config" not in _cache:
        _cache["config"] = load_config()
    return _cache["config"]


def _notifier(config: AppConfig) -> EmailNotifier:
    if "notifier" not in _cache:
        recipients_param = os.environ.get("EMAIL_RECIPIENTS_PARAM")
        recipients = _ssm_value(recipients_param) if recipients_param else ""
        _cache["notifier"] = EmailNotifier(
            address=_ssm_value(os.environ["EMAIL_ADDRESS_PARAM"]),
            password=_ssm_value(os.environ["EMAIL_PASSWORD_PARAM"]),
            recipients=parse_recipients(recipients, (s.name for s in config.searches)),
        )
    return _cache["notifier"]


def lambda_handler(event: dict[str, Any] | None, context: Any) -> dict[str, object]:
    config = _config()
    result = run(
        build_sources(config),
        config.searches,
        DynamoStore(os.environ["SEEN_TABLE"]),
        _notifier(config),
        max_per_run=config.max_per_run,
    )
    metrics.emit(result, os.environ.get("AWS_LAMBDA_FUNCTION_NAME", "job-radar"))
    summary = result.as_dict()
    # print, not logging: Logs Insights parses a bare JSON line into fields.
    print(json.dumps({"event": "run_complete", **summary}))
    return summary
