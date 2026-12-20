"""The nightly refresh: re-fetches the last 7 days of box scores and catches up on games never loaded."""

import sqlite3
from datetime import date, datetime, timedelta
from functools import partial
from zoneinfo import ZoneInfo

from src.ingest.boxscores import BOX_SCORE_KIND, loadGame
from src.ingest.ingest import BOX_SCORE_FIRST_SEASON
from src.ingest.ingestlog import runLoggedUnit
from src.ingest.schema import createSchema
from src.ingest.source import NbaSource

# The NBA dates its games in US Eastern time, so a game that ends after midnight keeps its tip-off date.
NBA_TIME_ZONE = ZoneInfo("America/New_York")

# The window includes the current US date, so it spans 7 dates.
REFRESH_WINDOW_DAYS = 7


def ingestNightly(source: NbaSource, db: sqlite3.Connection, now: datetime) -> None:
    """
    Reload the box score of every game in the last 7 days and load any game never finished.

    Games dated inside the window are fetched again, which picks up corrections. A game dated
    before the window is fetched only if it has no done mark, so a night the job missed is
    caught up on the next run. Games dated after the current US date have not been played and
    are left alone. The game list must already be loaded.

    Args:
        source: Where the NBA API responses come from.
        db: Open SQLite connection whose game table is already loaded.
        now: The current time as a timezone-aware datetime; the window is counted in the NBA's US date.

    Raises:
        BaseException: Any error or interrupt from a game is re-raised after that game is rolled
            back and logged, so a run stops at its first failure.
    """
    createSchema(db)
    today = now.astimezone(NBA_TIME_ZONE).date()
    windowStart = today - timedelta(days=REFRESH_WINDOW_DAYS - 1)
    games = db.execute(
        "SELECT gameId, gameDate, homeTeamId, awayTeamId FROM game WHERE season >= ? AND gameDate <= ? "
        "ORDER BY gameDate, gameId",
        (BOX_SCORE_FIRST_SEASON, today.isoformat()),
    ).fetchall()
    for gameId, gameDate, homeTeamId, awayTeamId in games:
        load = partial(loadGame, source, db, gameId, {"homeTeam": homeTeamId, "awayTeam": awayTeamId})
        isInWindow = date.fromisoformat(gameDate) >= windowStart
        runLoggedUnit(db, BOX_SCORE_KIND, gameId, load, shouldRefresh=isInWindow)
