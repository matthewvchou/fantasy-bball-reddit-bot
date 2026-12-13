import sqlite3
from typing import Any

import pytest

from src.ingest.birthdates import loadBirthdates
from src.ingest.players import loadPlayers
from tests.fakesource import FixtureSource

MAGIC_JOHNSON = 77142
JOHN_CLEMENS = 76403
NEW_PLAYER_ID = 999999999


class CountingSource(FixtureSource):
    """Records which players' info was asked for."""

    def __init__(self) -> None:
        """Start with no players asked for."""
        self.askedFor: list[int] = []

    def fetchPlayerInfo(self, playerId: int) -> dict[str, Any]:
        """Note the player, then serve the recorded info."""
        self.askedFor.append(playerId)
        return super().fetchPlayerInfo(playerId)


class NoBirthdateSource(FixtureSource):
    """
    Serves John Clemens's real info with the birthdate blanked by hand.

    MADE UP: no real response in the 59 sampled had an empty birthdate, so this is the only
    non-real data in the set. The real answer is playerInfo_76403.json.
    """

    def fetchPlayerInfo(self, playerId: int) -> dict[str, Any]:
        if playerId == JOHN_CLEMENS:
            return self.loadInfoFile("playerInfo_76403_noBirthdate.json")
        return super().fetchPlayerInfo(playerId)


class FailingSource(FixtureSource):
    """Fails when asked about John Clemens."""

    def fetchPlayerInfo(self, playerId: int) -> dict[str, Any]:
        if playerId == JOHN_CLEMENS:
            raise RuntimeError("NBA unreachable")
        return super().fetchPlayerInfo(playerId)


def getBirthdate(db: sqlite3.Connection, playerId: int) -> str | None:
    """Return the stored birthdate of a player, or None when it is NULL."""
    return db.execute("SELECT birthdate FROM player WHERE playerId = ?", (playerId,)).fetchone()[0]


def testAPlayerGetsTheirBirthdateAsADate(dbConnection: sqlite3.Connection) -> None:
    loadPlayers(FixtureSource(), dbConnection, "2025-26")

    loadBirthdates(FixtureSource(), dbConnection)

    assert getBirthdate(dbConnection, MAGIC_JOHNSON) == "1959-08-14"
    assert getBirthdate(dbConnection, JOHN_CLEMENS) == "1943-05-01"
    assert getBirthdate(dbConnection, 203915) == "1993-04-06"


def testAPlayerWithNoBirthdateStaysNullAndTheRealOneArrivesOnRefresh(dbConnection: sqlite3.Connection) -> None:
    loadPlayers(FixtureSource(), dbConnection, "2025-26")

    loadBirthdates(NoBirthdateSource(), dbConnection)
    assert getBirthdate(dbConnection, JOHN_CLEMENS) is None

    # With the real answer served again, a refresh puts John Clemens's real birthdate back.
    loadBirthdates(FixtureSource(), dbConnection, shouldRefresh=True)
    assert getBirthdate(dbConnection, JOHN_CLEMENS) == "1943-05-01"


def testARerunAsksForNoPlayerAlreadyLoadedEvenOneWithNoBirthdate(dbConnection: sqlite3.Connection) -> None:
    loadPlayers(FixtureSource(), dbConnection, "2025-26")
    loadBirthdates(NoBirthdateSource(), dbConnection)

    source = CountingSource()
    loadBirthdates(source, dbConnection)

    assert source.askedFor == []


def testANewPlayerIsFetchedOnTheNextRunAndOthersAreNot(dbConnection: sqlite3.Connection) -> None:
    loadPlayers(FixtureSource(), dbConnection, "2025-26")
    loadBirthdates(FixtureSource(), dbConnection)
    dbConnection.execute(
        "INSERT INTO player (playerId, firstName, lastName) VALUES (?, ?, ?)", (NEW_PLAYER_ID, "New", "Guy"),
    )
    dbConnection.commit()

    source = CountingSource()
    loadBirthdates(source, dbConnection)

    assert source.askedFor == [NEW_PLAYER_ID]


def testRefreshingPlayersKeepsTheirBirthdates(dbConnection: sqlite3.Connection) -> None:
    loadPlayers(FixtureSource(), dbConnection, "2025-26")
    loadBirthdates(FixtureSource(), dbConnection)

    loadPlayers(FixtureSource(), dbConnection, "2025-26", shouldRefresh=True)

    assert getBirthdate(dbConnection, MAGIC_JOHNSON) == "1959-08-14"


def testAFailedCallStopsTheRunAndLogsTheMessage(dbConnection: sqlite3.Connection) -> None:
    loadPlayers(FixtureSource(), dbConnection, "2025-26")

    with pytest.raises(RuntimeError, match="NBA unreachable"):
        loadBirthdates(FailingSource(), dbConnection)

    status, message = dbConnection.execute(
        "SELECT status, message FROM ingestLog WHERE kind = 'playerBirthdate' AND status != 'done'",
    ).fetchone()
    assert status == "error"
    assert "NBA unreachable" in message
    assert getBirthdate(dbConnection, JOHN_CLEMENS) is None
