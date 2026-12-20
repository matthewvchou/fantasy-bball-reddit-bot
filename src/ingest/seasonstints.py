"""Builds season-level stints: one row per player, team and season, from the stored stat lines."""

import sqlite3

from src.ingest.ingestlog import runLoggedUnit
from src.ingest.schema import createSchema

SEASON_STINTS_KIND = "seasonStints"
SEASON_STINTS_UNIT_KEY = "all"


def loadSeasonStints(db: sqlite3.Connection) -> None:
    """
    Rebuild every season-level stint from the stored stat lines and Did Not Play rows, as one logged unit.

    A player traded within a season gets one row per team. No API calls are made. Dated stints are
    left alone, and rerunning, or running after more Did Not Play rows load, leaves one row per
    player, team and season.

    Args:
        db: Open SQLite connection.
    """
    createSchema(db)
    runLoggedUnit(db, SEASON_STINTS_KIND, SEASON_STINTS_UNIT_KEY, lambda: loadSeasonStintUnit(db), shouldRefresh=True)


def loadSeasonStintUnit(db: sqlite3.Connection) -> int:
    """Replace all season-level stints with ones derived from the player game rows, without committing; return the rows stored."""
    db.execute("DELETE FROM stint WHERE isSeasonLevel = 1")
    db.execute(
        "INSERT INTO stint (playerId, teamId, season, isSeasonLevel) "
        "SELECT DISTINCT playerGame.playerId, playerGame.teamId, game.season, 1 "
        "FROM playerGame JOIN game ON game.gameId = playerGame.gameId"
    )
    return db.execute("SELECT COUNT(*) FROM stint WHERE isSeasonLevel = 1").fetchone()[0]
