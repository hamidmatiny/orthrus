"""The only place in ``src/`` that reads the wall clock (BUILD_PROMPT §0.7).

Only the CLI entry point and the log sidecar entry point may call these functions.
Everything else receives dates and times as explicit arguments.
"""

from __future__ import annotations

import datetime as _dt


def now_utc() -> _dt.datetime:
    """Current time in UTC, timezone-aware."""
    return _dt.datetime.now(tz=_dt.UTC)


def today_utc() -> _dt.date:
    """Current UTC date, used as the default ``--as-of``."""
    return now_utc().date()
