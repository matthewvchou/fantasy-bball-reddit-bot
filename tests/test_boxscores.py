import sqlite3
from typing import Any

import pytest

from src.ingest.boxscores import ingestBoxScores
from src.ingest.ingest import ingestSeason
from tests.fakesource import FixtureSource

NUGGETS = 1610612743
NIKOLA_JOKIC = 203999
JRUE_HOLIDAY = 203200
OPENING_NIGHT_GAME = "0022300061"


class RecordingSource(FixtureSource):
    """Records every box score asked for, and can fail on one game to mimic an API error."""

    def __init__(self, failingGameId: str | None = None) -> None:
        """Start with no box scores asked for; failingGameId, when set, raises instead of serving that game."""
        self.askedFor: list[str] = []
        self.failingGameId = failingGameId

    def fetchBoxScore(self, gameId: str) -> dict[str, Any]:
        """Note the game, then raise for the failing game and serve the recorded box score otherwise."""
        self.askedFor.append(gameId)
        if gameId == self.failingGameId:
            raise ConnectionError("NBA API unreachable")
        return super().fetchBoxScore(gameId)


class NoReasonSource(FixtureSource):
    """Serves the opening night box score with Jrue Holiday's reason for sitting out removed."""

    def fetchBoxScore(self, gameId: str) -> dict[str, Any]:
        """Blank the comment of the player who did not play in the opening night game."""
        response = super().fetchBoxScore(gameId)
        if gameId == OPENING_NIGHT_GAME:
            for player in response["boxScoreTraditional"]["homeTeam"]["players"]:
                if player["personId"] == JRUE_HOLIDAY:
                    player["comment"] = ""
        return response


def loadSeason(db: sqlite3.Connection, season: str, source: FixtureSource | None = None) -> None:
    """Load the game list from the game log, then the box scores, as a run does."""
    source = source or FixtureSource()
    ingestSeason(source, db, season)
    ingestBoxScores(source, db)


def testStoresAStatLineWithExactSecondsOfMinutes(dbConnection: sqlite3.Connection) -> None:
    loadSeason(dbConnection, "2023-24")

    # Nikola Jokic, Denver vs. Los Angeles on 2023-10-24; the source lists 36:15.
    statLine = dbConnection.execute(
        "SELECT teamId, isDidNotPlay, didNotPlayReason, minutes, fgm, fga, fg3m, fg3a, ftm, fta, "
        "oreb, dreb, reb, ast, stl, blk, tov, pf, pts, plusMinus "
        "FROM playerGame WHERE gameId = ? AND playerId = ?",
        (OPENING_NIGHT_GAME, NIKOLA_JOKIC),
    ).fetchone()
    assert statLine == (NUGGETS, 0, None, 2175, 12, 22, 3, 5, 2, 4, 3, 10, 13, 11, 1, 1, 2, 2, 29, 15)


def testStoresAPlayerWithEmptyMinutesAsDidNotPlayWithNullStats(dbConnection: sqlite3.Connection) -> None:
    loadSeason(dbConnection, "2023-24")

    # Jrue Holiday sat out the same game; the source reads his stats as 0 and his minutes as empty.
    row = dbConnection.execute(
        "SELECT isDidNotPlay, didNotPlayReason, minutes, fgm, pts, plusMinus FROM playerGame WHERE gameId = ? AND playerId = ?",
        (OPENING_NIGHT_GAME, JRUE_HOLIDAY),
    ).fetchone()
    assert row == (1, "DNP - Coach's Decision", None, None, None, None)


def testStoresAGameWithNoReasonGivenAsDidNotPlayWithNullReason(dbConnection: sqlite3.Connection) -> None:
    source = NoReasonSource()
    loadSeason(dbConnection, "2023-24", source)

    row = dbConnection.execute(
        "SELECT isDidNotPlay, didNotPlayReason FROM playerGame WHERE gameId = ? AND playerId = ?",
        (OPENING_NIGHT_GAME, JRUE_HOLIDAY),
    ).fetchone()
    assert row == (1, None)


def testLoadsEveryGameTypeIncludingPlayInAndSummerLeague(dbConnection: sqlite3.Connection) -> None:
    loadSeason(dbConnection, "2023-24")
    loadSeason(dbConnection, "2024-25")

    gameTypes = dbConnection.execute(
        "SELECT game.gameType, game.isPlayIn, COUNT(*) FROM playerGame JOIN game USING (gameId) "
        "GROUP BY game.gameType, game.isPlayIn ORDER BY 1, 2"
    ).fetchall()
    assert [(gameType, isPlayIn) for gameType, isPlayIn, _ in gameTypes] == [
        ("Postseason", 0), ("Postseason", 1), ("Preseason", 0), ("Regular Season", 0), ("Summer League", 0),
    ]


def testDoesNotFetchAFinishedGameAgainOnARerun(dbConnection: sqlite3.Connection) -> None:
    loadSeason(dbConnection, "2023-24")
    source = RecordingSource()

    ingestBoxScores(source, dbConnection)

    assert source.askedFor == []


def testResumesAfterAFailureByFetchingOnlyTheUnfinishedGames(dbConnection: sqlite3.Connection) -> None:
    failingSource = RecordingSource(failingGameId="0022300061")
    ingestSeason(failingSource, dbConnection, "2023-24")
    with pytest.raises(ConnectionError):
        ingestBoxScores(failingSource, dbConnection)
    finishedBeforeFailure = [gameId for gameId in failingSource.askedFor if gameId != "0022300061"]

    resumingSource = RecordingSource()
    ingestBoxScores(resumingSource, dbConnection)

    assert finishedBeforeFailure != []
    assert set(resumingSource.askedFor).isdisjoint(finishedBeforeFailure)
    assert "0022300061" in resumingSource.askedFor
    assert dbConnection.execute("SELECT COUNT(*) FROM playerGame WHERE gameId = ?", ("0022300061",)).fetchone()[0] == 27


def testLoadsNoGamesBefore1996(dbConnection: sqlite3.Connection) -> None:
    source = RecordingSource()
    ingestSeason(source, dbConnection, "1970-71")
    statLinesFromGameLog = dbConnection.execute("SELECT COUNT(*) FROM playerGame").fetchone()[0]

    ingestBoxScores(source, dbConnection)

    assert source.askedFor == []
    assert dbConnection.execute("SELECT COUNT(*) FROM playerGame").fetchone()[0] == statLinesFromGameLog


def testRefreshingAGameReplacesItsRowsWithoutDuplicates(dbConnection: sqlite3.Connection) -> None:
    loadSeason(dbConnection, "2023-24")
    before = dbConnection.execute("SELECT COUNT(*) FROM playerGame").fetchone()[0]

    ingestBoxScores(FixtureSource(), dbConnection, shouldRefresh=True)

    assert dbConnection.execute("SELECT COUNT(*) FROM playerGame").fetchone()[0] == before
