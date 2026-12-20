import sqlite3
from typing import Any

from datetime import datetime, timezone

from src.ingest.boxscores import ingestBoxScores
from src.ingest.ingest import ingestSeason
from src.ingest.nightly import ingestNightly
from src.ingest.schema import createSchema
from tests.fakesource import FixtureSource

LEBRON_JAMES = 2544
ANTHONY_DAVIS = 203076
NIKOLA_JOKIC = 203999
LAKERS = 1610612747
DENVER_LAKERS_GAME = "0022300061"
CLEVELAND_INDIANA_GAME = "0022300001"
TOTALS_KIND = "seasonTotalsMismatch"


class TotalsSource(FixtureSource):
    """
    Serves the recorded game logs with season totals for the Regular Season given as (playerId, name, gamesPlayed, points).

    MADE UP: the totals are not a recording. Only their layout follows the NBA's season totals response.
    """

    def __init__(self, totals: list[tuple[int, str, int, int]]) -> None:
        """Set the players the NBA reports totals for."""
        self.totals = totals
        self.askedFor: list[tuple[str, str]] = []

    def fetchSeasonTotals(self, season: str, seasonType: str) -> dict[str, Any]:
        """Return the made-up totals for the Regular Season and none for any other season type."""
        self.askedFor.append((season, seasonType))
        rows = [list(total) for total in self.totals] if seasonType == "Regular Season" else []
        return {"resultSets": [{"headers": ["PLAYER_ID", "PLAYER_NAME", "GP", "PTS"], "rowSet": rows}]}


def seedStatLine(db: sqlite3.Connection, gameId: str, playerId: int, points: int | None) -> None:
    """Store one stat line, as the box score load would, with only the points that the check reads."""
    createSchema(db)
    db.execute(
        "INSERT INTO playerGame (gameId, playerId, teamId, minutes, pts) VALUES (?, ?, ?, 0, ?)",
        (gameId, playerId, LAKERS, points),
    )


def getMismatches(db: sqlite3.Connection) -> list[str]:
    """Return the logged mismatch messages."""
    return [row[0] for row in db.execute("SELECT message FROM ingestLog WHERE kind = ? ORDER BY unitKey", (TOTALS_KIND,))]


def testAMismatchInPointsIsLoggedWithThePlayerAndBothValues(dbConnection: sqlite3.Connection) -> None:
    seedStatLine(dbConnection, DENVER_LAKERS_GAME, LEBRON_JAMES, 25)

    ingestSeason(TotalsSource([(LEBRON_JAMES, "LeBron James", 1, 27)]), dbConnection, "2023-24")

    [message] = getMismatches(dbConnection)
    assert "LeBron James" in message
    assert str(LEBRON_JAMES) in message
    assert "25" in message
    assert "27" in message


def testAMatchingPlayerLogsNothing(dbConnection: sqlite3.Connection) -> None:
    seedStatLine(dbConnection, DENVER_LAKERS_GAME, LEBRON_JAMES, 25)
    seedStatLine(dbConnection, CLEVELAND_INDIANA_GAME, LEBRON_JAMES, 30)

    ingestSeason(TotalsSource([(LEBRON_JAMES, "LeBron James", 2, 55)]), dbConnection, "2023-24")

    assert getMismatches(dbConnection) == []


def testAMismatchInGamesPlayedIsLoggedWithBothValues(dbConnection: sqlite3.Connection) -> None:
    seedStatLine(dbConnection, DENVER_LAKERS_GAME, LEBRON_JAMES, 25)

    ingestSeason(TotalsSource([(LEBRON_JAMES, "LeBron James", 3, 25)]), dbConnection, "2023-24")

    [message] = getMismatches(dbConnection)
    assert "games played 1 in the database and 3 from the NBA" in message


def testAPlayerMissingFromOneSideIsLogged(dbConnection: sqlite3.Connection) -> None:
    seedStatLine(dbConnection, DENVER_LAKERS_GAME, LEBRON_JAMES, 25)

    ingestSeason(TotalsSource([(ANTHONY_DAVIS, "Anthony Davis", 1, 20)]), dbConnection, "2023-24")

    assert len(getMismatches(dbConnection)) == 2


def testSeasonsBeforeTheTotalsExistAreSkippedWithoutACall(dbConnection: sqlite3.Connection) -> None:
    source = TotalsSource([(LEBRON_JAMES, "LeBron James", 1, 99)])

    ingestSeason(source, dbConnection, "1970-71")

    assert source.askedFor == []
    assert getMismatches(dbConnection) == []


def testAMismatchDoesNotStopTheLoad(dbConnection: sqlite3.Connection) -> None:
    seedStatLine(dbConnection, DENVER_LAKERS_GAME, LEBRON_JAMES, 25)

    ingestSeason(TotalsSource([(LEBRON_JAMES, "LeBron James", 1, 27)]), dbConnection, "2023-24")

    unitStatuses = {row[0] for row in dbConnection.execute("SELECT status FROM ingestLog WHERE kind = 'seasonGameLog'")}
    playoffGames = dbConnection.execute("SELECT COUNT(*) FROM game WHERE gameType = 'Postseason'").fetchone()[0]
    assert unitStatuses == {"done"}
    assert playoffGames > 0


def testARerunReplacesTheMismatchesInsteadOfDuplicatingThem(dbConnection: sqlite3.Connection) -> None:
    seedStatLine(dbConnection, DENVER_LAKERS_GAME, LEBRON_JAMES, 25)
    source = TotalsSource([(LEBRON_JAMES, "LeBron James", 1, 27)])

    ingestSeason(source, dbConnection, "2023-24")
    ingestSeason(source, dbConnection, "2023-24")

    assert len(getMismatches(dbConnection)) == 1


def testTheCheckRunsAgainstBoxScoreRowsAfterTheBoxScorePass(dbConnection: sqlite3.Connection) -> None:
    source = TotalsSource([(NIKOLA_JOKIC, "Nikola Jokic", 1, 30)])
    ingestSeason(source, dbConnection, "2023-24")
    [messageBefore] = [m for m in getMismatches(dbConnection) if "Nikola Jokic" in m]
    assert "points 0 in the database" in messageBefore

    ingestBoxScores(source, dbConnection)

    [messageAfter] = [m for m in getMismatches(dbConnection) if "Nikola Jokic" in m]
    assert "points 29 in the database and 30 from the NBA" in messageAfter


def testTheNightlyRefreshChecksTheSeasonsOfTheGamesItReloaded(dbConnection: sqlite3.Connection) -> None:
    source = TotalsSource([(NIKOLA_JOKIC, "Nikola Jokic", 1, 30)])
    ingestSeason(source, dbConnection, "2023-24")

    ingestNightly(source, dbConnection, datetime(2023, 10, 25, 12, tzinfo=timezone.utc))

    [message] = [m for m in getMismatches(dbConnection) if "Nikola Jokic" in m]
    assert "points 29 in the database and 30 from the NBA" in message
