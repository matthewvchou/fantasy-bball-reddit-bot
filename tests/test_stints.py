import sqlite3

from src.ingest.stints import loadStints
from tests.fakesource import FixtureSource

KLINTMAN = 1641752
PEAVY = 1642877
PISTONS = 1610612765
PELICANS = 1610612740
GRIZZLIES = 1610612763
THUNDER = 1610612760


def getStints(db: sqlite3.Connection, playerId: int) -> list[tuple[int, str, str | None]]:
    """Return a player's stints as (teamId, startDate, endDate), oldest first."""
    rows = db.execute("SELECT teamId, startDate, endDate FROM stint WHERE playerId = ? ORDER BY startDate", (playerId,))
    return rows.fetchall()


def testASigningFollowedByAWaiveIsOneStintWithBothDates(dbConnection: sqlite3.Connection) -> None:
    loadStints(FixtureSource(), dbConnection)

    assert getStints(dbConnection, KLINTMAN) == [(PISTONS, "2024-07-12", "2026-04-07")]


def testATradeEndsOneStintAndStartsAnotherOnTheSameDate(dbConnection: sqlite3.Connection) -> None:
    loadStints(FixtureSource(), dbConnection)

    # Micah Peavy was traded from the Pelicans to the Grizzlies on 2026-09-08, then waived by them.
    assert getStints(dbConnection, PEAVY)[:2] == [
        (PELICANS, "2025-07-06", "2026-09-08"),
        (GRIZZLIES, "2026-09-08", "2026-10-19"),
    ]


def testAPlayerCurrentlyOnATeamHasAnOpenEnd(dbConnection: sqlite3.Connection) -> None:
    loadStints(FixtureSource(), dbConnection)

    assert getStints(dbConnection, PEAVY)[-1] == (THUNDER, "2026-10-24", None)


def testRowsWithNoPlayerAreSkipped(dbConnection: sqlite3.Connection) -> None:
    loadStints(FixtureSource(), dbConnection)

    # The fixture has a traded draft consideration, which carries player ID 0.
    count = dbConnection.execute("SELECT COUNT(*) FROM stint WHERE playerId = 0").fetchone()[0]
    assert count == 0


def testARerunReplacesTheStintsWithoutDuplicating(dbConnection: sqlite3.Connection) -> None:
    loadStints(FixtureSource(), dbConnection)
    before = dbConnection.execute("SELECT COUNT(*) FROM stint").fetchone()[0]

    loadStints(FixtureSource(), dbConnection)

    after = dbConnection.execute("SELECT COUNT(*) FROM stint").fetchone()[0]
    assert before == 4
    assert after == before


def testARunLogsTheStintCount(dbConnection: sqlite3.Connection) -> None:
    loadStints(FixtureSource(), dbConnection)

    status, rowCount = dbConnection.execute("SELECT status, rowCount FROM ingestLog WHERE kind = 'stints'").fetchone()
    assert (status, rowCount) == ("done", 4)
