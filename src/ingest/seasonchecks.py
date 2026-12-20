"""Runs the season totals and points checks over whole seasons once their box scores are loaded."""

import sqlite3
from collections.abc import Iterable

from src.ingest.ingest import SEASON_TYPE_PREFIXES, formatSeasonLabel
from src.ingest.pointscheck import checkSeasonPoints
from src.ingest.seasontotals import checkSeasonTotals
from src.ingest.source import NbaSource


def checkSeasons(source: NbaSource, db: sqlite3.Connection, seasonStartYears: Iterable[int]) -> None:
    """
    Check each season's stat lines against the NBA's season totals and the final scores, logging mismatches.

    Meant to run after the box score pass: the checks in ingestSeason run before 1996-97 and later
    stat lines exist, so they cannot see them. A mismatch is logged and never raised.
    """
    for seasonStartYear in sorted(set(seasonStartYears)):
        season = formatSeasonLabel(seasonStartYear)
        for seasonType, gameIdPrefix in SEASON_TYPE_PREFIXES.items():
            checkSeasonTotals(source, db, season, seasonType, gameIdPrefix)
        checkSeasonPoints(db, seasonStartYear)
