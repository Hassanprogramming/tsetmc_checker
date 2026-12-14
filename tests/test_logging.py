import io
import json
import logging

import structlog
from structlog.contextvars import bound_contextvars

from core.logging import logging_config


def test_stdlib_and_structlog_share_json_format_and_context() -> None:
    configuration = logging_config("INFO")
    formatter_options = dict(configuration["formatters"]["json"])
    formatter_class = formatter_options.pop("()")
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(formatter_class(**formatter_options))
    logger = logging.Logger("json-test", level=logging.INFO)
    logger.addHandler(handler)
    with bound_contextvars(request_id="request-123", task_id="task-456"):
        logger.info("stdlib-event")
        structlog.wrap_logger(logger).info("structlog-event", rows=5)
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert [event["event"] for event in events] == ["stdlib-event", "structlog-event"]
    for event in events:
        assert event["request_id"] == "request-123"
        assert event["task_id"] == "task-456"
        assert event["level"] == "info"
        assert event["logger"] == "json-test"
        assert event["timestamp"].endswith("Z")
        assert "_record" not in event
        assert "_from_structlog" not in event
    assert events[1]["rows"] == 5
