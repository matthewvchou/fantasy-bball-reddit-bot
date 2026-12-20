import sqlite3

GAME_TABLE = """
CREATE TABLE IF NOT EXISTS game (
    gameId TEXT PRIMARY KEY,
    gameDate TEXT NOT NULL,
    season INTEGER NOT NULL,
    gameType TEXT NOT NULL,
    isPlayIn INTEGER NOT NULL,
    homeTeamId INTEGER NOT NULL,
    awayTeamId INTEGER NOT NULL,
    homeScore INTEGER NOT NULL,
    awayScore INTEGER NOT NULL
)
"""

# A Did Not Play row has NULL minutes and stats; the reason is the source's text, NULL when it gives none.
PLAYER_GAME_TABLE = """
CREATE TABLE IF NOT EXISTS playerGame (
    gameId TEXT NOT NULL,
    playerId INTEGER NOT NULL,
    teamId INTEGER NOT NULL,
    isDidNotPlay INTEGER NOT NULL DEFAULT 0,
    didNotPlayReason TEXT,
    minutes INTEGER,
    fgm INTEGER, fga INTEGER, fg3m INTEGER, fg3a INTEGER, ftm INTEGER, fta INTEGER,
    oreb INTEGER, dreb INTEGER, reb INTEGER, ast INTEGER, stl INTEGER, blk INTEGER,
    tov INTEGER, pf INTEGER, pts INTEGER, plusMinus INTEGER,
    PRIMARY KEY (gameId, playerId)
)
"""

# One row per team ID, which survives moves and renames; a defunct team is its own Franchise.
FRANCHISE_TABLE = """
CREATE TABLE IF NOT EXISTS franchise (
    teamId INTEGER PRIMARY KEY,
    isDefunct INTEGER NOT NULL
)
"""

# Every name a Franchise has carried, as the source lists them; its current name is derived on read.
FRANCHISE_NAME_TABLE = """
CREATE TABLE IF NOT EXISTS franchiseName (
    teamId INTEGER NOT NULL,
    city TEXT NOT NULL,
    name TEXT NOT NULL,
    startYear INTEGER NOT NULL,
    endYear INTEGER NOT NULL,
    PRIMARY KEY (teamId, city, name, startYear, endYear)
)
"""

# One row per NBA player ID, with the current name and the bio the all-time player index lists.
# Positions are the index's text split in order, a choice the index itself does not state: the
# first letter listed is the primary position and the second, if any, the secondary.
# birthdate is 'YYYY-MM-DD' from the common player info, loaded separately and NULL until then.
PLAYER_TABLE = """
CREATE TABLE IF NOT EXISTS player (
    playerId INTEGER PRIMARY KEY,
    firstName TEXT NOT NULL,
    lastName TEXT NOT NULL,
    heightInches INTEGER,
    weightPounds INTEGER,
    country TEXT,
    college TEXT,
    draftYear INTEGER,
    draftRound INTEGER,
    draftPick INTEGER,
    primaryPosition TEXT,
    secondaryPosition TEXT,
    birthdate TEXT
)
"""

# One row per player, season and position letter (G, F or C) from the team rosters. A G-F player has
# two rows for the season. A season the rosters have no data for has none; the player row keeps the
# all-time position. season is the start year, as in game.
PLAYER_SEASON_POSITION_TABLE = """
CREATE TABLE IF NOT EXISTS playerSeasonPosition (
    playerId INTEGER NOT NULL,
    season INTEGER NOT NULL,
    position TEXT NOT NULL,
    PRIMARY KEY (playerId, season, position)
)
"""

# One row per period a player was on a team. Dated rows are built from the Player Movement data
# (2015 on): startDate is 'YYYY-MM-DD', endDate is NULL while the player is still on the team, and
# season is NULL. Season-level rows (isSeasonLevel = 1) have NULL dates and one row per player, team
# and season, the season being the start year as in game.
STINT_TABLE = """
CREATE TABLE IF NOT EXISTS stint (
    playerId INTEGER NOT NULL,
    teamId INTEGER NOT NULL,
    startDate TEXT,
    endDate TEXT,
    season INTEGER,
    isSeasonLevel INTEGER NOT NULL DEFAULT 0
)
"""

# Keeps a rerun from adding a second season-level row for the same player, team and season.
SEASON_STINT_INDEX = """
CREATE UNIQUE INDEX IF NOT EXISTS seasonStintKey ON stint (playerId, teamId, season) WHERE isSeasonLevel = 1
"""

# One row per unit of work, so a rerun can tell which units already finished.
# message holds the error text when a unit stopped the run, and is NULL otherwise.
INGEST_LOG_TABLE = """
CREATE TABLE IF NOT EXISTS ingestLog (
    kind TEXT NOT NULL,
    unitKey TEXT NOT NULL,
    status TEXT NOT NULL,
    rowCount INTEGER NOT NULL,
    finishedAt TEXT NOT NULL,
    message TEXT,
    PRIMARY KEY (kind, unitKey)
)
"""


def createSchema(db: sqlite3.Connection) -> None:
    """Create the ingest tables if they do not exist yet."""
    db.execute(GAME_TABLE)
    db.execute(PLAYER_GAME_TABLE)
    db.execute(FRANCHISE_TABLE)
    db.execute(FRANCHISE_NAME_TABLE)
    db.execute(PLAYER_TABLE)
    db.execute(PLAYER_SEASON_POSITION_TABLE)
    db.execute(STINT_TABLE)
    db.execute(SEASON_STINT_INDEX)
    db.execute(INGEST_LOG_TABLE)
