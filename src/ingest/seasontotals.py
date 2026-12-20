"""Checks each player's summed points and games played against the NBA's season totals."""

import sqlite3
from typing import Any

from src.ingest.ingestlog import replaceMismatches
from src.ingest.source import NbaSource

SEASON_TOTALS_MISMATCH_KIND = "seasonTotalsMismatch"

# The season totals endpoint has no data before this season, so earlier seasons are not checked.
SEASON_TOTALS_FIRST_SEASON = 1996


def checkSeasonTotals(
    source: NbaSource, db: sqlite3.Connection, season: str, seasonType: str, gameIdPrefix: str,
) -> None:
    """
    Compare each player's summed points and games played in one season and source season type with the NBA's totals.

    Each mismatch is logged as one 'seasonTotalsMismatch' row naming the player and both values;
    a matching player logs nothing. A rerun replaces the unit's earlier mismatches. A mismatch
    never raises, so the load goes on. Seasons before SEASON_TOTALS_FIRST_SEASON are skipped.
    Only stat lines with points count as a game played, since Did Not Play rows carry NULL stats.

    Args:
        source: Where the NBA API responses come from.
        db: Open SQLite connection with the season's games and stat lines loaded.
        season: Season label such as '2023-24'.
        seasonType: The source's season type name, as in the game log.
        gameIdPrefix: The first three digits of the game IDs of this season type.
    """
    seasonStartYear = int(season[:4])
    if seasonStartYear < SEASON_TOTALS_FIRST_SEASON:
        return
    unitKey = f"{season}/{seasonType}"
    nbaTotals = readNbaTotals(source.fetchSeasonTotals(season, seasonType))
    ownTotals = readOwnTotals(db, seasonStartYear, gameIdPrefix)
    mismatches = [(f"{unitKey}/{playerId}", message) for playerId, message in findMismatches(nbaTotals, ownTotals)]
    replaceMismatches(db, SEASON_TOTALS_MISMATCH_KIND, "unitKey LIKE ?", (f"{unitKey}/%",), mismatches)


def findMismatches(
    nbaTotals: dict[int, tuple[str, int, int]], ownTotals: dict[int, tuple[int, int]],
) -> list[tuple[int, str]]:
    """Return (player ID, message) for each player whose games played or points differ between the two sides."""
    mismatches = []
    for playerId in sorted(nbaTotals.keys() | ownTotals.keys()):
        name, nbaGames, nbaPoints = nbaTotals.get(playerId, (str(playerId), 0, 0))
        ownGames, ownPoints = ownTotals.get(playerId, (0, 0))
        if (ownGames, ownPoints) == (nbaGames, nbaPoints):
            continue
        mismatches.append((playerId, (
            f"{name} ({playerId}): points {ownPoints} in the database and {nbaPoints} from the NBA, "
            f"games played {ownGames} in the database and {nbaGames} from the NBA"
        )))
    return mismatches


def readNbaTotals(response: dict[str, Any]) -> dict[int, tuple[str, int, int]]:
    """Map each player ID in a season totals response to (name, games played, points)."""
    resultSet = response["resultSets"][0]
    rows = (dict(zip(resultSet["headers"], row)) for row in resultSet["rowSet"])
    return {row["PLAYER_ID"]: (row["PLAYER_NAME"], row["GP"], row["PTS"]) for row in rows}


def readOwnTotals(db: sqlite3.Connection, seasonStartYear: int, gameIdPrefix: str) -> dict[int, tuple[int, int]]:
    """Map each player ID to (games played, points) summed from the stored stat lines of the season and game ID prefix."""
    rows = db.execute(
        "SELECT playerId, COUNT(pts), SUM(pts) FROM playerGame WHERE pts IS NOT NULL AND gameId IN "
        "(SELECT gameId FROM game WHERE season = ? AND substr(gameId, 1, 3) = ?) GROUP BY playerId",
        (seasonStartYear, gameIdPrefix),
    )
    return {row[0]: (row[1], row[2]) for row in rows}
