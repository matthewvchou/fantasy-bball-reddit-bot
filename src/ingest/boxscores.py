"""Loads player stat lines and Did Not Play rows from the per-game box score, from 1996-97 on."""

import sqlite3
from functools import partial
from typing import Any

from src.ingest.ingest import BOX_SCORE_FIRST_SEASON, SECONDS_PER_MINUTE
from src.ingest.ingestlog import runLoggedUnit
from src.ingest.schema import createSchema
from src.ingest.source import NbaSource

BOX_SCORE_KIND = "boxScore"

# Database column -> box score statistics key. Plus-minus arrives as a float such as 15.0.
BOX_SCORE_STAT_KEYS = {
    "fgm": "fieldGoalsMade", "fga": "fieldGoalsAttempted", "fg3m": "threePointersMade",
    "fg3a": "threePointersAttempted", "ftm": "freeThrowsMade", "fta": "freeThrowsAttempted",
    "oreb": "reboundsOffensive", "dreb": "reboundsDefensive", "reb": "reboundsTotal", "ast": "assists",
    "stl": "steals", "blk": "blocks", "tov": "turnovers", "pf": "foulsPersonal", "pts": "points",
    "plusMinus": "plusMinusPoints",
}


def ingestBoxScores(source: NbaSource, db: sqlite3.Connection, shouldRefresh: bool = False) -> None:
    """
    Load the box score of every game from BOX_SCORE_FIRST_SEASON on, one logged unit per game.

    The games come from the game table, so load the game list first. A game logged as done is
    not fetched again, so a rerun or a run after an interruption only fetches the rest.

    Args:
        source: Where the NBA API responses come from.
        db: Open SQLite connection whose game table is already loaded.
        shouldRefresh: True to reload games that are already done instead of skipping them.

    Raises:
        BaseException: Any error or interrupt from a game is re-raised after that game is rolled
            back and logged, so a run stops at its first failure.
    """
    createSchema(db)
    games = db.execute("SELECT gameId, homeTeamId, awayTeamId FROM game WHERE season >= ? ORDER BY gameDate, gameId", (BOX_SCORE_FIRST_SEASON,)).fetchall()
    for gameId, homeTeamId, awayTeamId in games:
        load = partial(loadGame, source, db, gameId, {"homeTeam": homeTeamId, "awayTeam": awayTeamId})
        runLoggedUnit(db, BOX_SCORE_KIND, gameId, load, shouldRefresh)


def loadGame(source: NbaSource, db: sqlite3.Connection, gameId: str, teamIds: dict[str, int]) -> int:
    """
    Replace one game's player rows with its box score, without committing; return the rows written.

    Args:
        teamIds: The game's team IDs under the box score's side names, 'homeTeam' and 'awayTeam'.
    """
    boxScore = source.fetchBoxScore(gameId)["boxScoreTraditional"]
    rows = [
        buildPlayerRow(gameId, teamIds[side], player)
        for side in teamIds
        for player in boxScore[side]["players"]
    ]
    db.execute("DELETE FROM playerGame WHERE gameId = ?", (gameId,))
    columns = ["gameId", "playerId", "teamId", "isDidNotPlay", "didNotPlayReason", "minutes", *BOX_SCORE_STAT_KEYS]
    db.executemany(
        f"INSERT INTO playerGame ({', '.join(columns)}) VALUES ({', '.join('?' for _ in columns)})", rows,
    )
    return len(rows)


def buildPlayerRow(gameId: str, teamId: int, player: dict[str, Any]) -> tuple[Any, ...]:
    """
    Turn one box score player into a playerGame row.

    A player with empty minutes did not play: the source reads their stats as 0, which would
    claim they recorded zeros, so those stats are stored as NULL.
    """
    statistics = player["statistics"]
    if not statistics["minutes"]:
        reason = player["comment"] or None
        return (gameId, player["personId"], teamId, 1, reason, None, *(None for _ in BOX_SCORE_STAT_KEYS))
    return (
        gameId, player["personId"], teamId, 0, None, parseMinutesToSeconds(statistics["minutes"]),
        *(None if statistics[key] is None else int(statistics[key]) for key in BOX_SCORE_STAT_KEYS.values()),
    )


def parseMinutesToSeconds(minutes: str) -> int:
    """Convert 'MM:SS' to whole seconds: '32:45' becomes 1965."""
    minutePart, secondPart = minutes.split(":")
    return int(minutePart) * SECONDS_PER_MINUTE + int(secondPart)
