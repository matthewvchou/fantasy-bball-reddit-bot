import sqlite3
from typing import Any

import pytest

from src.ingest.boxscores import ingestBoxScores
from src.ingest.ingest import STAT_COLUMNS, ingestSeason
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
    source = EarlyEraSource()
    ingestSeason(source, dbConnection, "1970-71")
    statLinesFromGameLog = dbConnection.execute("SELECT COUNT(*) FROM playerGame").fetchone()[0]

    ingestBoxScores(source, dbConnection)

    assert dbConnection.execute("SELECT COUNT(*) FROM playerGame").fetchone()[0] == statLinesFromGameLog


def testRefreshingAGameReplacesItsRowsWithoutDuplicates(dbConnection: sqlite3.Connection) -> None:
    loadSeason(dbConnection, "2023-24")
    before = dbConnection.execute("SELECT COUNT(*) FROM playerGame").fetchone()[0]

    ingestBoxScores(FixtureSource(), dbConnection, shouldRefresh=True)

    assert dbConnection.execute("SELECT COUNT(*) FROM playerGame").fetchone()[0] == before


EARLY_SEASON = "1980-81"
OTHER_EARLY_SEASON = "1979-80"
EARLY_GAME_COUNT = 12
CELTICS = 1610612738
KNICKS = 1610612752
SAMPLE_KIND = "boxScoreEraSample"


class EarlyEraSource(RecordingSource):
    """Serves made-up regular seasons before 1996-97 whose box scores are empty, as the source has none for old games."""

    def __init__(self, modernSeasons: tuple[str, ...] = ()) -> None:
        """Games in modernSeasons get a box score like a 1996-97 one, with Did Not Play rows and MM:SS minutes."""
        super().__init__()
        self.modernSeasons = modernSeasons

    def fetchTeamGameLog(self, season: str, seasonType: str) -> dict[str, Any]:
        """Return twelve regular season games for the early seasons, and the recorded log otherwise."""
        if season not in (EARLY_SEASON, OTHER_EARLY_SEASON) or seasonType != "Regular Season":
            return super().fetchTeamGameLog(season, seasonType)
        rows = []
        for number in range(EARLY_GAME_COUNT):
            gameId = f"002{season[2:4]}{number:05d}"
            date = f"{season[:4]}-11-{number + 1:02d}"
            rows += [[gameId, CELTICS, "BOS vs. NYK", date, 100], [gameId, KNICKS, "NYK @ BOS", date, 90]]
        return {"resultSets": [{"headers": ["GAME_ID", "TEAM_ID", "MATCHUP", "GAME_DATE", "PTS"], "rowSet": rows}]}

    def fetchBoxScore(self, gameId: str) -> dict[str, Any]:
        """Serve an empty or a modern box score for an early game, and the recorded one for any other."""
        seasonStartYear = 1900 + int(gameId[3:5])
        if seasonStartYear >= 1996:
            return super().fetchBoxScore(gameId)
        self.askedFor.append(gameId)
        if f"{seasonStartYear}-{(seasonStartYear + 1) % 100:02d}" in self.modernSeasons:
            return FixtureSource().fetchBoxScore(OPENING_NIGHT_GAME)
        return {"boxScoreTraditional": {"homeTeam": {"players": []}, "awayTeam": {"players": []}}}


def getSampleLog(db: sqlite3.Connection, season: str) -> tuple[Any, ...]:
    """Read the status, row count and message the era sample logged for a season."""
    return db.execute(
        "SELECT status, rowCount, message FROM ingestLog WHERE kind = ? AND unitKey = ?", (SAMPLE_KIND, season),
    ).fetchone()


def testExtendsBackwardFromAnEarlierSeasonWhoseSampleHasModernData(dbConnection: sqlite3.Connection) -> None:
    source = EarlyEraSource(modernSeasons=(EARLY_SEASON,))
    ingestSeason(source, dbConnection, OTHER_EARLY_SEASON)
    ingestSeason(source, dbConnection, EARLY_SEASON)

    ingestBoxScores(source, dbConnection)

    # Every game of the season with modern data is loaded; the earlier season, whose sample found none, is not.
    loadedGames = dbConnection.execute("SELECT DISTINCT substr(gameId, 4, 2) FROM playerGame").fetchall()
    assert loadedGames == [("80",)]
    assert dbConnection.execute("SELECT COUNT(DISTINCT gameId) FROM playerGame").fetchone()[0] == EARLY_GAME_COUNT
    assert dbConnection.execute("SELECT minutes FROM playerGame WHERE playerId = ? LIMIT 1", (NIKOLA_JOKIC,)).fetchone() == (2175,)
    assert getSampleLog(dbConnection, EARLY_SEASON) == ("done", 10, "10 of 10 sampled games had Did Not Play rows or MM:SS minutes")
    assert getSampleLog(dbConnection, OTHER_EARLY_SEASON)[1] == 0


def testSamplesTenGamesOfAnEarlierSeasonAndCreatesNoRowsWhenNoneHasModernData(dbConnection: sqlite3.Connection) -> None:
    source = EarlyEraSource()
    ingestSeason(source, dbConnection, EARLY_SEASON)

    ingestBoxScores(source, dbConnection)

    assert len(source.askedFor) == 10
    assert len(set(source.askedFor)) == 10
    assert dbConnection.execute("SELECT COUNT(*) FROM playerGame").fetchone()[0] == 0
    assert getSampleLog(dbConnection, EARLY_SEASON) == ("done", 0, "0 of 10 sampled games had Did Not Play rows or MM:SS minutes")


def testExtendsBackToTheEarliestSeasonWhoseSampleHasModernData(dbConnection: sqlite3.Connection) -> None:
    source = EarlyEraSource(modernSeasons=(OTHER_EARLY_SEASON, EARLY_SEASON))
    ingestSeason(source, dbConnection, OTHER_EARLY_SEASON)
    ingestSeason(source, dbConnection, EARLY_SEASON)

    ingestBoxScores(source, dbConnection)

    loadedSeasons = dbConnection.execute("SELECT DISTINCT substr(gameId, 4, 2) FROM playerGame ORDER BY 1").fetchall()
    assert loadedSeasons == [("79",), ("80",)]


class GameLogEarlyEraSource(EarlyEraSource):
    """Also serves whole-minute game log stat lines for the made-up early games."""

    def fetchPlayerGameLog(self, season: str, seasonType: str) -> dict[str, Any]:
        """Return one made-up 20-minute stat line per early game, and the recorded log otherwise."""
        if season not in (EARLY_SEASON, OTHER_EARLY_SEASON) or seasonType != "Regular Season":
            return super().fetchPlayerGameLog(season, seasonType)
        headers = ["GAME_ID", "PLAYER_ID", "TEAM_ID", "MIN", *STAT_COLUMNS.values()]
        rows = [[f"002{season[2:4]}{number:05d}", NIKOLA_JOKIC, CELTICS, 20, *(1 for _ in STAT_COLUMNS)] for number in range(EARLY_GAME_COUNT)]
        return {"resultSets": [{"headers": headers, "rowSet": rows}]}


def testRerunningASeasonKeepsTheBoxScoreRowsOfAnExtendedEarlySeason(dbConnection: sqlite3.Connection) -> None:
    source = GameLogEarlyEraSource(modernSeasons=(EARLY_SEASON,))
    ingestSeason(source, dbConnection, EARLY_SEASON)
    ingestBoxScores(source, dbConnection)

    ingestSeason(source, dbConnection, EARLY_SEASON, shouldRefresh=True)

    minutes = {row[0] for row in dbConnection.execute("SELECT minutes FROM playerGame WHERE playerId = ?", (NIKOLA_JOKIC,))}
    assert minutes == {2175}
