"""Loads dated team stints from the NBA's Player Movement data."""

import sqlite3
from typing import Any

from src.ingest.ingestlog import runLoggedUnit
from src.ingest.schema import createSchema
from src.ingest.source import NbaSource

STINTS_KIND = "stints"
STINTS_UNIT_KEY = "all"
DATE_LENGTH = len("YYYY-MM-DD")
JOINING_TYPES = {"Signing", "AwardOnWaivers", "Trade"}

Stint = tuple[int, int, str, str | None]


def loadStints(source: NbaSource, db: sqlite3.Connection) -> None:
    """
    Rebuild every dated stint from the Player Movement data, as one logged unit.

    The file is small and changes nightly, so each run replaces all dated stints (season-level rows are kept) instead of merging.

    Args:
        source: Where the NBA API responses come from.
        db: Open SQLite connection.
    """
    createSchema(db)
    runLoggedUnit(db, STINTS_KIND, STINTS_UNIT_KEY, lambda: loadStintUnit(source, db), shouldRefresh=True)


def loadStintUnit(source: NbaSource, db: sqlite3.Connection) -> int:
    """Replace all stints with ones built from the movement rows, without committing; return the rows stored."""
    rows = source.fetchPlayerMovement()["NBA_Player_Movement"]["rows"]
    stints = buildStints(rows)
    db.execute("DELETE FROM stint WHERE isSeasonLevel = 0")
    db.executemany("INSERT INTO stint (playerId, teamId, startDate, endDate) VALUES (?, ?, ?, ?)", stints)
    return len(stints)


def buildStints(rows: list[dict[str, Any]]) -> list[Stint]:
    """
    Pair movement rows into (playerId, teamId, startDate, endDate) stints; endDate is None while a stint is open.

    A signing, a waiver claim or a trade to a team starts a stint, ending any open stint with another
    team on the same date. A waive ends the open stint with that team. Rows that change nothing are
    ignored: a re-signing while on the team, a waive by a team the player is not on, a contract
    conversion, and rows with no player (traded draft picks).
    """
    openStints: dict[int, tuple[int, str]] = {}
    stints: list[Stint] = []
    for row in sortOldestFirst(rows):
        playerId = int(row["PLAYER_ID"])
        teamId = int(row["TEAM_ID"])
        date = row["TRANSACTION_DATE"][:DATE_LENGTH]
        openStint = openStints.get(playerId)
        isOnTeam = openStint is not None and openStint[0] == teamId
        if row["Transaction_Type"] == "Waive" and isOnTeam:
            stints.append((playerId, teamId, openStints.pop(playerId)[1], date))
        elif row["Transaction_Type"] in JOINING_TYPES and not isOnTeam:
            if openStint is not None:
                stints.append((playerId, openStint[0], openStint[1], date))
            openStints[playerId] = (teamId, date)
    stints.extend((playerId, teamId, startDate, None) for playerId, (teamId, startDate) in openStints.items())
    return stints


def sortOldestFirst(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop rows with no player and order the rest by date; the file lists newest first, so same-day rows are reversed to match."""
    playerRows = [row for row in rows if int(row["PLAYER_ID"])]
    return sorted(reversed(playerRows), key=lambda row: row["TRANSACTION_DATE"])
