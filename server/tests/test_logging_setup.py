"""The application's own log records have somewhere to go.

This is a defect that was invisible until something needed the log to *be* the delivery
mechanism: uvicorn configures handlers for its own loggers and leaves the root alone, so records
from `app.*` had no handler and Python's last-resort handler - WARNING and above - dropped the
rest. The console mailer prints the verification link at INFO, so on a deployment or a local run
with no mail credential the link was printed nowhere: the account could never be confirmed and the
reason sat in a call nobody could see.

Asserted on the handler and the effective level rather than on a captured line, because the
property is "there is somewhere for it to go", and a test that captures its own output would pass
even if the process had nothing installed.
"""

from __future__ import annotations

import logging

from app.logging_setup import configure_logging


def test_it_installs_a_handler_when_the_process_has_none(monkeypatch):
    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(root, "level", logging.WARNING)

    configure_logging()

    assert root.handlers, "nothing would have received an application log record"
    # The level matters as much as the handler: a handler at WARNING still drops the mail link.
    assert logging.getLogger("app.mailer").isEnabledFor(logging.INFO)


def test_it_leaves_an_already_configured_process_alone(monkeypatch):
    """A second call is free, and must not mean a second copy of every line."""
    root = logging.getLogger()
    existing = logging.StreamHandler()
    monkeypatch.setattr(root, "handlers", [existing])

    configure_logging()

    assert root.handlers == [existing]
