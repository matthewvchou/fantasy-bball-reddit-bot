"""Loads each player's positions by season from the NBA's team rosters."""

import sqlite3
from functools import partial
from typing import Any

from src.ingest.ingestlog import runLoggedUnit
from src.ingest.schema import createSchema
from src.ingest.source import NbaSource

SEASON_POSITIONS_KIND = "seasonPositions"
TWO_DIGIT_YEAR_MODULUS = 100


def loadPositions(source: NbaSource, db: sqlite3.Connection, currentSeason: int, shouldRefresh: bool = False) -> None:
    """
    Load player positions for every season that has games, one logged unit per season.

    A unit covers all of the season's teams: the teams that played a game that season, taken from
    the game table, so load the games first. A finished season is skipped on a rerun; the current
    season is always reloaded because its rosters keep changing.

    Args:
        source: Where the NBA API responses come from.
        db: Open SQLite connection whose game table is already loaded.
        currentSeason: Start year of the current season, such as 2025 for 2025-26.
        shouldRefresh: True to reload every season instead of skipping the finished ones.
    """
    createSchema(db)
    seasons = [row[0] for row in db.execute("SELECT DISTINCT season FROM game ORDER BY season")]
    for season in seasons:
        load = partial(loadSeason, source, db, season)
        runLoggedUnit(db, SEASON_POSITIONS_KIND, getSeasonLabel(season), load, shouldRefresh or season == currentSeason)


def loadSeason(source: NbaSource, db: sqlite3.Connection, season: int) -> int:
    """Rebuild one season's position rows from all of its teams' rosters, without committing; return the rows stored."""
    db.execute("DELETE FROM playerSeasonPosition WHERE season = ?", (season,))
    for teamId in getSeasonTeamIds(db, season):
        roster = source.fetchTeamRoster(teamId, getSeasonLabel(season))["resultSets"][0]
        # OR IGNORE: a letter already stored from another team in the season is not a second row.
        db.executemany(
            "INSERT OR IGNORE INTO playerSeasonPosition (playerId, season, position) VALUES (?, ?, ?)",
            [(playerId, season, letter) for playerId, letter in parseRosterPositions(roster)],
        )
    return db.execute("SELECT COUNT(*) FROM playerSeasonPosition WHERE season = ?", (season,)).fetchone()[0]


def getSeasonTeamIds(db: sqlite3.Connection, season: int) -> list[int]:
    """List the teams that played at least one game in the season, from the game table."""
    rows = db.execute(
        "SELECT homeTeamId FROM game WHERE season = ? UNION SELECT awayTeamId FROM game WHERE season = ? ORDER BY 1",
        (season, season),
    )
    return [row[0] for row in rows]


def parseRosterPositions(roster: dict[str, Any]) -> list[tuple[int, str]]:
    """List a (playerId, letter) pair per position letter on the roster; 'F-C' gives two and a blank position none."""
    pairs: list[tuple[int, str]] = []
    for values in roster["rowSet"]:
        row = dict(zip(roster["headers"], values))
        pairs.extend((row["PLAYER_ID"], letter) for letter in (row["POSITION"] or "").split("-") if letter)
    return pairs


def getSeasonLabel(season: int) -> str:
    """Turn a start year into the NBA's label: 2023 becomes '2023-24'."""
    return f"{season}-{(season + 1) % TWO_DIGIT_YEAR_MODULUS:02d}"
