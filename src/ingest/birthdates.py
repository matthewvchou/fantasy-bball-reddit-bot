"""Loads each player's birthdate, which the player index lacks, from the NBA's common player info."""

import sqlite3
from functools import partial
from typing import Any

from src.ingest.ingestlog import runLoggedUnit
from src.ingest.schema import createSchema
from src.ingest.source import NbaSource

BIRTHDATE_KIND = "playerBirthdate"
DATE_LENGTH = len("YYYY-MM-DD")


def loadBirthdates(source: NbaSource, db: sqlite3.Connection, shouldRefresh: bool = False) -> None:
    """
    Load the birthdate of every stored player that has not been loaded yet.

    Each player is one logged unit that commits on its own, so a stopped run keeps the players
    already done. A player the NBA has no birthdate for is still logged as done and stays NULL,
    so a rerun does not ask again; only shouldRefresh asks again.

    Args:
        source: Where the NBA API responses come from.
        db: Open SQLite connection whose player table is already loaded.
        shouldRefresh: True to ask for every player again instead of skipping the finished ones.
    """
    createSchema(db)
    playerIds = [row[0] for row in db.execute("SELECT playerId FROM player ORDER BY playerId")]
    for playerId in playerIds:
        runLoggedUnit(db, BIRTHDATE_KIND, str(playerId), partial(loadBirthdateUnit, source, db, playerId), shouldRefresh)


def loadBirthdateUnit(source: NbaSource, db: sqlite3.Connection, playerId: int) -> int:
    """Store one player's birthdate, or NULL when the NBA has none, without committing; return 1."""
    birthdate = parseBirthdate(source.fetchPlayerInfo(playerId))
    db.execute("UPDATE player SET birthdate = ? WHERE playerId = ?", (birthdate, playerId))
    return 1


def parseBirthdate(response: dict[str, Any]) -> str | None:
    """
    Read the birthdate from a common player info response as 'YYYY-MM-DD'.

    The NBA writes '1959-08-14T00:00:00'; the time part is always midnight, so it is dropped.
    A missing player row, a null, or a blank value all mean there is no birthdate.
    """
    info = response["resultSets"][0]
    if not info["rowSet"]:
        return None
    birthdate = dict(zip(info["headers"], info["rowSet"][0])).get("BIRTHDATE")
    if birthdate is None or not birthdate.strip():
        return None
    return birthdate.strip()[:DATE_LENGTH]
