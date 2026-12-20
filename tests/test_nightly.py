import sqlite3
from datetime import datetime, timezone
from typing import Any

from src.ingest.boxscores import ingestBoxScores
from src.ingest.ingest import ingestSeason
from src.ingest.nightly import ingestNightly
from tests.fakesource import FixtureSource

NIKOLA_JOKIC = 203999
OPENING_NIGHT_GAME = "0022300061"
NOVEMBER_GAME = "0022300001"


class RecordingSource(FixtureSource):
    """Records every box score asked for."""

    def __init__(self) -> None:
        """Start with no box scores asked for."""
        self.askedFor: list[str] = []

    def fetchBoxScore(self, gameId: str) -> dict[str, Any]:
        """Note the game, then serve the recorded box score."""
        self.askedFor.append(gameId)
        return super().fetchBoxScore(gameId)


class CorrectedSource(FixtureSource):
    """Serves the opening night box score with Jokic's points corrected to 31."""

    def fetchBoxScore(self, gameId: str) -> dict[str, Any]:
        """Change Jokic's points in the opening night game."""
        response = super().fetchBoxScore(gameId)
        if gameId == OPENING_NIGHT_GAME:
            for player in response["boxScoreTraditional"]["homeTeam"]["players"]:
                if player["personId"] == NIKOLA_JOKIC:
                    player["statistics"]["points"] = 31
        return response


def utc(year: int, month: int, day: int, hour: int = 12) -> datetime:
    return datetime(year, month, day, hour, tzinfo=timezone.utc)


def loadGameListAndBoxScores(db: sqlite3.Connection) -> None:
    """Load the 2023-24 game list and every box score, as a finished backfill leaves it."""
    source = FixtureSource()
    ingestSeason(source, db, "2023-24")
    ingestBoxScores(source, db)


def countPlayerGames(db: sqlite3.Connection) -> int:
    return db.execute("SELECT COUNT(*) FROM playerGame").fetchone()[0]


def testUpdatesACorrectedStatLineInsideTheWindowKeepingExactSeconds(dbConnection: sqlite3.Connection) -> None:
    loadGameListAndBoxScores(dbConnection)

    ingestNightly(CorrectedSource(), dbConnection, utc(2023, 10, 25))

    assert dbConnection.execute(
        "SELECT pts, minutes FROM playerGame WHERE gameId = ? AND playerId = ?", (OPENING_NIGHT_GAME, NIKOLA_JOKIC),
    ).fetchone() == (31, 2175)


def testRefetchesOnlyGamesInTheLastSevenDaysWhenAllAreDone(dbConnection: sqlite3.Connection) -> None:
    loadGameListAndBoxScores(dbConnection)
    source = RecordingSource()

    ingestNightly(source, dbConnection, utc(2023, 11, 4))

    assert source.askedFor == [NOVEMBER_GAME]


def testFetchesAnUnfinishedGameOlderThanTheWindowButNotOneNotYetPlayed(dbConnection: sqlite3.Connection) -> None:
    ingestSeason(FixtureSource(), dbConnection, "2023-24")
    source = RecordingSource()

    ingestNightly(source, dbConnection, utc(2023, 10, 25))

    assert sorted(source.askedFor) == ["0012300001", "0012300013", OPENING_NIGHT_GAME]


def testCatchesUpOnGamesFromANightTheJobDidNotRun(dbConnection: sqlite3.Connection) -> None:
    ingestSeason(FixtureSource(), dbConnection, "2023-24")
    ingestNightly(FixtureSource(), dbConnection, utc(2023, 10, 25))
    assert dbConnection.execute("SELECT COUNT(*) FROM playerGame WHERE gameId = ?", (NOVEMBER_GAME,)).fetchone()[0] == 0

    ingestNightly(FixtureSource(), dbConnection, utc(2023, 11, 5))

    assert dbConnection.execute("SELECT COUNT(*) FROM playerGame WHERE gameId = ?", (NOVEMBER_GAME,)).fetchone()[0] > 0


def testRerunningOnTheSameNightLeavesRowCountsUnchanged(dbConnection: sqlite3.Connection) -> None:
    loadGameListAndBoxScores(dbConnection)
    ingestNightly(FixtureSource(), dbConnection, utc(2023, 11, 4))
    before = countPlayerGames(dbConnection)

    ingestNightly(FixtureSource(), dbConnection, utc(2023, 11, 4))

    assert countPlayerGames(dbConnection) == before


def testUsesTheUsDateForALateNightRun(dbConnection: sqlite3.Connection) -> None:
    loadGameListAndBoxScores(dbConnection)
    source = RecordingSource()

    # 03:00 UTC on 11-10 is still 11-09 in the US, so the window runs 11-03 to 11-09 and holds the 11-03 game.
    ingestNightly(source, dbConnection, utc(2023, 11, 10, hour=3))

    assert source.askedFor == [NOVEMBER_GAME]
