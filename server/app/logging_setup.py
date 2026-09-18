"""Give the application's own log records somewhere to go.

uvicorn configures handlers for its own loggers and leaves the root logger alone, so records from
`app.*` had no handler at all and were dropped: Python's handler of last resort emits WARNING and
above, and everything below that vanished silently. The visible half of that was the console
mailer, whose entire job is to print a verification link at INFO on a deployment with no mail
credential - the account could never be confirmed, and the link existed only inside a call nobody
could see. A run of the gated flow locally would sit there waiting for mail that was printed
nowhere.

Called from both entry points - `python -m app.serve`, and the module uvicorn imports for
`uvicorn app.main:app` - because neither can assume the other ran. `basicConfig` does nothing when
the root logger already has handlers, so a second call costs nothing, and a test run that installs
its own capture is left alone.
"""

from __future__ import annotations

import logging

FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def configure_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(level=level, format=FORMAT)
