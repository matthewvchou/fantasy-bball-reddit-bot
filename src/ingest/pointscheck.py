"""The points check: each team's player points in a game against that team's final score."""

import sqlite3

from src.ingest.ingestlog import replaceMismatches

POINTS_CHECK_KIND = "pointsCheck"

# One row per team per game that has stat lines. A game with none is left out: its stat lines are
# not loaded yet, which is not a mismatch. SUM skips NULL points, as in Did Not Play rows.
TEAM_TOTALS_QUERY = """
SELECT game.gameId, sides.teamId, sides.finalScore, SUM(playerGame.pts)
FROM game
JOIN (
    SELECT gameId, homeTeamId AS teamId, homeScore AS finalScore FROM game
    UNION ALL
    SELECT gameId, awayTeamId, awayScore FROM game
) AS sides ON sides.gameId = game.gameId
JOIN playerGame ON playerGame.gameId = sides.gameId AND playerGame.teamId = sides.teamId
WHERE game.season = ?
GROUP BY game.gameId, sides.teamId, sides.finalScore
HAVING COALESCE(SUM(playerGame.pts), 0) != sides.finalScore
"""


def checkSeasonPoints(db: sqlite3.Connection, seasonStartYear: int) -> None:
    """
    Log every team in the season whose player points differ from its final score, then commit.

    A mismatch is logged and never raised, so known early-era gaps do not stop the load. Entries
    from an earlier check of the season are replaced, so a mismatch that was fixed disappears.
    Writes one 'pointsCheck' row per team and game, keyed 'gameId/teamId'; a matching game has none.
    """
    mismatches = [
        (f"{gameId}/{teamId}", f"Game {gameId}, team {teamId}: player points {playerPoints}, final score {finalScore}")
        for gameId, teamId, finalScore, playerPoints in db.execute(TEAM_TOTALS_QUERY, (seasonStartYear,)).fetchall()
    ]
    replaceMismatches(
        db, POINTS_CHECK_KIND,
        "substr(unitKey, 1, instr(unitKey, '/') - 1) IN (SELECT gameId FROM game WHERE season = ?)", (seasonStartYear,),
        mismatches,
    )
