"""Loads player stat lines and Did Not Play rows from the per-game box score, from 1996-97 on."""

import random
import sqlite3
from functools import partial
from typing import Any

from src.ingest.ingest import BOX_SCORE_FIRST_SEASON, BOX_SCORE_KIND, SECONDS_PER_MINUTE, formatSeasonLabel
from src.ingest.ingestlog import runLoggedUnit
from src.ingest.schema import createSchema
from src.ingest.seasonchecks import checkSeasons
from src.ingest.source import NbaSource

ERA_SAMPLE_KIND = "boxScoreEraSample"
ERA_SAMPLE_SIZE = 10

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

    First samples ERA_SAMPLE_SIZE random games from each earlier season. If any sampled game has
    Did Not Play rows or MM:SS minutes, the box scores load back to the earliest such season. The
    outcome of each season's sample is written to the ingest log.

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
    firstSeason = sampleEarlierSeasons(source, db, shouldRefresh)
    games = db.execute("SELECT gameId, homeTeamId, awayTeamId FROM game WHERE season >= ? ORDER BY gameDate, gameId", (firstSeason,)).fetchall()
    for gameId, homeTeamId, awayTeamId in games:
        runGameUnit(source, db, gameId, homeTeamId, awayTeamId, shouldRefresh)
    # Only now do the stat lines exist for the checks in ingestSeason to compare, so they run again here.
    checkSeasons(source, db, seasonsOf(db, firstSeason))


def seasonsOf(db: sqlite3.Connection, firstSeason: int) -> list[int]:
    """Return the start years of the seasons from firstSeason on that have games."""
    return [row[0] for row in db.execute("SELECT DISTINCT season FROM game WHERE season >= ?", (firstSeason,))]


def runGameUnit(
    source: NbaSource, db: sqlite3.Connection, gameId: str, homeTeamId: int, awayTeamId: int, shouldRefresh: bool,
) -> None:
    """Load one game's box score as a logged unit; a game already done is skipped unless shouldRefresh is set."""
    load = partial(loadGame, source, db, gameId, {"homeTeam": homeTeamId, "awayTeam": awayTeamId})
    runLoggedUnit(db, BOX_SCORE_KIND, gameId, load, shouldRefresh)


def sampleEarlierSeasons(source: NbaSource, db: sqlite3.Connection, shouldRefresh: bool) -> int:
    """
    Sample every season before BOX_SCORE_FIRST_SEASON and return the earliest season whose sample found modern data.

    Returns BOX_SCORE_FIRST_SEASON when no sample found any. Each season is one logged unit whose
    row count is how many sampled games had modern data, so a finished sample is not fetched again.
    """
    seasons = [row[0] for row in db.execute("SELECT DISTINCT season FROM game WHERE season < ? ORDER BY season", (BOX_SCORE_FIRST_SEASON,))]
    firstSeason = BOX_SCORE_FIRST_SEASON
    for season in seasons:
        label = formatSeasonLabel(season)
        runLoggedUnit(db, ERA_SAMPLE_KIND, label, partial(sampleSeason, source, db, season), shouldRefresh)
        hitCount = readSampleHitCount(db, label)
        writeSampleMessage(db, season, label, hitCount)
        db.commit()
        # Keep the earliest hit: a later season's hit must not shorten the extension.
        if hitCount:
            firstSeason = min(firstSeason, season)
    return firstSeason


def sampleSeason(source: NbaSource, db: sqlite3.Connection, season: int) -> int:
    """Fetch up to ERA_SAMPLE_SIZE random games of a season and return how many have modern data."""
    gameIds = [row[0] for row in db.execute("SELECT gameId FROM game WHERE season = ?", (season,))]
    sampledIds = random.sample(gameIds, min(ERA_SAMPLE_SIZE, len(gameIds)))
    return sum(hasModernData(source.fetchBoxScore(gameId)) for gameId in sampledIds)


def readSampleHitCount(db: sqlite3.Connection, label: str) -> int:
    """Return how many sampled games of a season had modern data, as its ingest log row counts them."""
    return db.execute("SELECT rowCount FROM ingestLog WHERE kind = ? AND unitKey = ?", (ERA_SAMPLE_KIND, label)).fetchone()[0]


def writeSampleMessage(db: sqlite3.Connection, season: int, label: str, hitCount: int) -> None:
    """Write the sample's outcome into its ingest log row, without committing."""
    # runLoggedUnit logs only the count, so the sentence is added here from it and the sample size.
    gameCount = db.execute("SELECT COUNT(*) FROM game WHERE season = ?", (season,)).fetchone()[0]
    message = f"{hitCount} of {min(ERA_SAMPLE_SIZE, gameCount)} sampled games had Did Not Play rows or MM:SS minutes"
    db.execute("UPDATE ingestLog SET message = ? WHERE kind = ? AND unitKey = ?", (message, ERA_SAMPLE_KIND, label))


def hasModernData(response: dict[str, Any]) -> bool:
    """Say whether a box score has a Did Not Play row (empty minutes) or MM:SS minutes."""
    boxScore = response["boxScoreTraditional"]
    return any(
        not player["statistics"]["minutes"] or ":" in player["statistics"]["minutes"]
        for side in ("homeTeam", "awayTeam") for player in boxScore[side]["players"]
    )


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
