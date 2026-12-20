import sqlite3
from typing import Any

from src.ingest.boxscores import ingestBoxScores
from src.ingest.ingest import ingestSeason
from src.ingest.seasonstints import loadSeasonStints
from src.ingest.stints import loadStints
from tests.fakesource import FixtureSource

NUGGETS = 1610612743
NIKOLA_JOKIC = 203999
JRUE_HOLIDAY = 203200
OTHER_TEAM = 1610612747
OPENING_NIGHT_GAME = "0022300061"
SEASON_LEVEL_ROWS = "SELECT playerId, teamId, season, startDate, endDate, isSeasonLevel FROM stint WHERE isSeasonLevel = 1"


class EmptyOldBoxScoreSource(FixtureSource):
    """Serves an empty box score for pre-1996 games, as the source has none, so the era sample finds no modern data."""

    def fetchBoxScore(self, gameId: str) -> dict[str, Any]:
        if int(gameId[3:5]) >= 96 or int(gameId[3:5]) < 50:
            return super().fetchBoxScore(gameId)
        return {"boxScoreTraditional": {"homeTeam": {"players": []}, "awayTeam": {"players": []}}}


def loadOldAndModernSeasons(db: sqlite3.Connection) -> None:
    """Load 1970-71 from the game log and 2023-24 from box scores, as the backfill does."""
    source = EmptyOldBoxScoreSource()
    ingestSeason(source, db, "1970-71")
    ingestSeason(source, db, "2023-24")
    ingestBoxScores(source, db)


def testAPlayerWithAStatLineHasOneSeasonLevelRowWithEmptyDates(dbConnection: sqlite3.Connection) -> None:
    loadOldAndModernSeasons(dbConnection)

    loadSeasonStints(dbConnection)

    rows = dbConnection.execute(SEASON_LEVEL_ROWS + " AND playerId = ?", (NIKOLA_JOKIC,)).fetchall()
    assert rows == [(NIKOLA_JOKIC, NUGGETS, 2023, None, None, 1)]


def testAPlayerWhoDidNotPlayStillGetsASeasonLevelRow(dbConnection: sqlite3.Connection) -> None:
    loadOldAndModernSeasons(dbConnection)

    loadSeasonStints(dbConnection)

    # Jrue Holiday has a Did Not Play row in the opening night game and no stat line.
    count = dbConnection.execute(
        "SELECT COUNT(*) FROM stint WHERE playerId = ? AND season = 2023", (JRUE_HOLIDAY,),
    ).fetchone()[0]
    assert count == 1


def testSeasonsBeforeDatedStintsAlsoGetSeasonLevelRows(dbConnection: sqlite3.Connection) -> None:
    loadOldAndModernSeasons(dbConnection)

    loadSeasonStints(dbConnection)

    seasons = {row[0] for row in dbConnection.execute("SELECT season FROM stint WHERE isSeasonLevel = 1")}
    assert seasons == {1970, 2023}


def testAPlayerTradedWithinASeasonHasOneRowPerTeam(dbConnection: sqlite3.Connection) -> None:
    loadOldAndModernSeasons(dbConnection)
    # Jokic has one stat line in the fixtures, so give him a Did Not Play row for another team in a second 2023 game.
    dbConnection.execute(
        "INSERT INTO playerGame (gameId, playerId, teamId, isDidNotPlay) "
        "SELECT gameId, ?, ?, 1 FROM game WHERE season = 2023 AND gameId != ? LIMIT 1",
        (NIKOLA_JOKIC, OTHER_TEAM, OPENING_NIGHT_GAME),
    )

    loadSeasonStints(dbConnection)

    teams = {row[1] for row in dbConnection.execute(SEASON_LEVEL_ROWS + " AND playerId = ?", (NIKOLA_JOKIC,))}
    assert teams == {NUGGETS, OTHER_TEAM}


def testEveryStatLineMatchesExactlyOneSeasonLevelRow(dbConnection: sqlite3.Connection) -> None:
    loadOldAndModernSeasons(dbConnection)

    loadSeasonStints(dbConnection)

    matchCounts = dbConnection.execute(
        "SELECT COUNT(stint.playerId) FROM playerGame "
        "JOIN game ON game.gameId = playerGame.gameId "
        "LEFT JOIN stint ON stint.isSeasonLevel = 1 AND stint.playerId = playerGame.playerId "
        "AND stint.teamId = playerGame.teamId AND stint.season = game.season "
        "GROUP BY playerGame.gameId, playerGame.playerId"
    ).fetchall()
    assert matchCounts and all(count == 1 for (count,) in matchCounts)


def testARerunLeavesOneRowPerPlayerTeamAndSeason(dbConnection: sqlite3.Connection) -> None:
    loadOldAndModernSeasons(dbConnection)
    loadSeasonStints(dbConnection)
    before = dbConnection.execute("SELECT COUNT(*) FROM stint").fetchone()[0]

    loadSeasonStints(dbConnection)

    assert dbConnection.execute("SELECT COUNT(*) FROM stint").fetchone()[0] == before


def testDatedStintsAreKeptAlongsideAndSurviveEitherJobRerunning(dbConnection: sqlite3.Connection) -> None:
    loadOldAndModernSeasons(dbConnection)
    loadStints(FixtureSource(), dbConnection)
    datedCount = dbConnection.execute("SELECT COUNT(*) FROM stint").fetchone()[0]

    loadSeasonStints(dbConnection)
    loadStints(FixtureSource(), dbConnection)

    assert dbConnection.execute("SELECT COUNT(*) FROM stint WHERE isSeasonLevel = 0").fetchone()[0] == datedCount
    assert dbConnection.execute("SELECT COUNT(*) FROM stint WHERE isSeasonLevel = 1").fetchone()[0] > 0
