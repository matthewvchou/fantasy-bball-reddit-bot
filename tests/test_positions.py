import sqlite3
from typing import Any

import pytest

from src.ingest.ingest import ingestSeason
from src.ingest.players import loadPlayers
from src.ingest.positions import loadPositions
from src.ingest.schema import createSchema
from tests.fakesource import FixtureSource

LEBRON_JAMES = 2544
ANTHONY_DAVIS = 203076
CAVALIERS = 1610612739
CELTICS = 1610612738
TIMBERWOLVES = 1610612750


class TwoTeamSource(FixtureSource):
    """
    Serves a Celtics 2023-24 roster that lists LeBron James as a G, next to the real Lakers roster that lists him as an F.

    MADE UP: the NBA lists a traded player on one team only (none of the 419 players in 1995-96
    were on two), so the two-team case has no real example. The edit is in
    teamRoster_1610612738_2023-24_madeUp.json, a copy of the real Lakers file cut to one player.
    """

    def __init__(self, celticsPosition: str = "G") -> None:
        """Set the position the made-up Celtics roster gives LeBron James."""
        self.celticsPosition = celticsPosition

    def fetchTeamRoster(self, teamId: int, season: str) -> dict[str, Any]:
        """Serve the made-up Celtics roster for 2023-24 and the recorded rosters otherwise."""
        if teamId == CELTICS and season == "2023-24":
            roster = self.loadInfoFile("teamRoster_1610612738_2023-24_madeUp.json")
            rowSet = roster["resultSets"][0]["rowSet"]
            positionColumn = roster["resultSets"][0]["headers"].index("POSITION")
            for row in rowSet:
                row[positionColumn] = self.celticsPosition
            return roster
        return super().fetchTeamRoster(teamId, season)


class FailingSource(FixtureSource):
    """Fails on the Timberwolves roster, which loads after the Lakers (teams load in ID order), so real rows are written first."""

    def fetchTeamRoster(self, teamId: int, season: str) -> dict[str, Any]:
        """Raise for the Timberwolves and serve the recorded rosters otherwise."""
        if teamId == TIMBERWOLVES:
            raise RuntimeError("NBA unreachable")
        return super().fetchTeamRoster(teamId, season)


class CountingSource(FixtureSource):
    """Records every roster asked for."""

    def __init__(self) -> None:
        """Start with no rosters asked for."""
        self.askedFor: list[tuple[int, str]] = []

    def fetchTeamRoster(self, teamId: int, season: str) -> dict[str, Any]:
        """Note the team and season, then serve the recorded roster."""
        self.askedFor.append((teamId, season))
        return super().fetchTeamRoster(teamId, season)


def getPositions(db: sqlite3.Connection, playerId: int, season: int) -> list[str]:
    """Return the stored positions of a player in a season, sorted."""
    rows = db.execute(
        "SELECT position FROM playerSeasonPosition WHERE playerId = ? AND season = ? ORDER BY position", (playerId, season),
    )
    return [row[0] for row in rows]


def seedGame(db: sqlite3.Connection, gameId: str, season: int, homeTeamId: int, awayTeamId: int) -> None:
    """Store one bare game, so the loader knows which teams played that season."""
    createSchema(db)
    db.execute(
        "INSERT INTO game VALUES (?, '2000-01-01', ?, 'Regular Season', 0, ?, ?, 100, 90)",
        (gameId, season, homeTeamId, awayTeamId),
    )
    db.commit()


def testAHyphenatedPositionSplitsIntoLetterRows(dbConnection: sqlite3.Connection) -> None:
    ingestSeason(FixtureSource(), dbConnection, "2023-24")

    loadPositions(FixtureSource(), dbConnection, currentSeason=2025)

    # The Lakers list Anthony Davis as F-C and LeBron James as F.
    assert getPositions(dbConnection, ANTHONY_DAVIS, 2023) == ["C", "F"]
    assert getPositions(dbConnection, LEBRON_JAMES, 2023) == ["F"]


def testAPlayerOnTwoTeamsInOneSeasonHasTheUnionOfLetters(dbConnection: sqlite3.Connection) -> None:
    ingestSeason(FixtureSource(), dbConnection, "2023-24")

    loadPositions(TwoTeamSource(), dbConnection, currentSeason=2025)

    assert getPositions(dbConnection, LEBRON_JAMES, 2023) == ["F", "G"]


def testTheSameLetterFromTwoTeamsIsOneRow(dbConnection: sqlite3.Connection) -> None:
    ingestSeason(FixtureSource(), dbConnection, "2023-24")

    loadPositions(TwoTeamSource(celticsPosition="F"), dbConnection, currentSeason=2025)

    assert getPositions(dbConnection, LEBRON_JAMES, 2023) == ["F"]


def testARefreshRemovesRowsTheRosterNoLongerHas(dbConnection: sqlite3.Connection) -> None:
    ingestSeason(FixtureSource(), dbConnection, "2023-24")
    loadPositions(FixtureSource(), dbConnection, currentSeason=2025)
    dbConnection.execute("INSERT INTO playerSeasonPosition VALUES (?, 2023, 'C')", (LEBRON_JAMES,))
    dbConnection.commit()

    loadPositions(FixtureSource(), dbConnection, currentSeason=2025, shouldRefresh=True)

    assert getPositions(dbConnection, LEBRON_JAMES, 2023) == ["F"]


def testAPlayersPositionCanDifferBetweenSeasons(dbConnection: sqlite3.Connection) -> None:
    seedGame(dbConnection, "0020300001", 2003, CAVALIERS, CELTICS)
    seedGame(dbConnection, "0020900001", 2009, CAVALIERS, CELTICS)

    loadPositions(FixtureSource(), dbConnection, currentSeason=2025)

    assert getPositions(dbConnection, LEBRON_JAMES, 2003) == ["G"]
    assert getPositions(dbConnection, LEBRON_JAMES, 2009) == ["F"]


def testASeasonWithNoRosterDataHasNoRowsAndTheAllTimePositionRemains(dbConnection: sqlite3.Connection) -> None:
    loadPlayers(FixtureSource(), dbConnection, "2025-26")
    # No roster is recorded for the 1970-71 teams, which is how the source answers when it has no data.
    ingestSeason(FixtureSource(), dbConnection, "1970-71")

    loadPositions(FixtureSource(), dbConnection, currentSeason=2025)

    count = dbConnection.execute("SELECT COUNT(*) FROM playerSeasonPosition WHERE season = 1970").fetchone()[0]
    allTime = dbConnection.execute("SELECT primaryPosition FROM player WHERE playerId = ?", (77142,)).fetchone()[0]
    assert count == 0
    assert allTime == "F"


def testARerunRefreshesTheCurrentSeasonWithoutDuplicatingAndSkipsFinishedSeasons(dbConnection: sqlite3.Connection) -> None:
    ingestSeason(FixtureSource(), dbConnection, "2023-24")
    loadPositions(FixtureSource(), dbConnection, currentSeason=2023)
    before = dbConnection.execute("SELECT COUNT(*) FROM playerSeasonPosition").fetchone()[0]

    source = CountingSource()
    loadPositions(source, dbConnection, currentSeason=2023)

    after = dbConnection.execute("SELECT COUNT(*) FROM playerSeasonPosition").fetchone()[0]
    assert source.askedFor != []
    assert after == before

    # Once the season is no longer the current one, a rerun asks for nothing.
    source = CountingSource()
    loadPositions(source, dbConnection, currentSeason=2024)
    assert source.askedFor == []


def testAFailedCallRollsBackTheSeasonAndLogsTheMessage(dbConnection: sqlite3.Connection) -> None:
    ingestSeason(FixtureSource(), dbConnection, "2023-24")

    with pytest.raises(RuntimeError, match="NBA unreachable"):
        loadPositions(FailingSource(), dbConnection, currentSeason=2025)

    # The Lakers' rows were written before the failure, so zero rows left means the rollback happened.
    count = dbConnection.execute("SELECT COUNT(*) FROM playerSeasonPosition").fetchone()[0]
    status, message = dbConnection.execute("SELECT status, message FROM ingestLog WHERE kind = 'seasonPositions'").fetchone()
    assert count == 0
    assert status == "error"
    assert "NBA unreachable" in message
