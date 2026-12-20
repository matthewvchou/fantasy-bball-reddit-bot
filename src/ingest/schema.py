"""SQLite schema for the NBA player stats database, and a guide for people who query it.

Vocabulary follows GLOSSARY.md. Column names are camelCase. Booleans are INTEGER 0 or 1.
Dates are 'YYYY-MM-DD' text. Seasons are the start-year integer (2023 is 2023-24).

Tables and keys
- game: one row per game. Key gameId (the NBA game ID, TEXT). Holds gameDate, season, gameType,
  isPlayIn, homeTeamId, awayTeamId, homeScore, awayScore. Scores are the final scores, so results
  show even where old player stats are incomplete.
- playerGame: one row per player per game. Key (gameId, playerId). Holds teamId, isDidNotPlay,
  didNotPlayReason, minutes and the box-score stats (fgm, fga, fg3m, fg3a, ftm, fta, oreb, dreb,
  reb, ast, stl, blk, tov, pf, pts, plusMinus). Join to game on gameId.
- franchise: one row per Franchise. Key teamId (the NBA team ID, which survives moves and
  renames). isDefunct marks a Franchise with no current team. A defunct team is its own Franchise.
- franchiseName: every name a Franchise has carried. Key (teamId, city, name, startYear,
  endYear). The current name is the row with the latest endYear.
- player: one row per player. Key playerId (the NBA player ID). Holds the current name and bio
  (heightInches, weightPounds, country, college, draftYear, draftRound, draftPick, birthdate) and
  the all-time primaryPosition and secondaryPosition. Missing bio fields are NULL; a NULL draft
  field does not mean undrafted. birthdate stays NULL until the birthdate job loads it.
- playerSeasonPosition: one row per player, season and Position letter. Key (playerId, season,
  position), with position G, F or C. A G-F player has two rows for the season. Seasons without
  roster data have no rows; use the all-time position on player then.
- stint: one row per period a player was on a team. No primary key; see Stints below.
- ingestLog: one row per unit of ingest work. Key (kind, unitKey). Holds status ('done', 'error',
  'interrupted' or 'mismatch'), rowCount, finishedAt and message. Completeness-check mismatches
  are logged here (kinds 'pointsCheck' and 'seasonTotalsMismatch') and never stop a load.

Game Type and Play-In
- game.gameType is 'Preseason', 'Regular Season', 'Summer League' or 'Postseason'.
- It comes from the game ID prefix: 001 Preseason, 002 Regular Season, 004 and 005 Postseason,
  152 Summer League.
- Play-In games (prefix 005) are Postseason with isPlayIn = 1. To follow the NBA and count them
  as Regular Season, filter on isPlayIn instead of reloading data.
- Games against Non-NBA Teams are not stored, so every team ID has a franchise row.

Season
- game.season applies to every Game Type, so a July 2024 Summer League game has season 2024.

Stints
- Season-level rows (isSeasonLevel = 1) exist for every season: one per player, team and season,
  with NULL startDate and endDate and the season filled in. A player traded within a season has
  one row per team. They are derived from playerGame rows, including Did Not Play rows.
- Dated rows (isSeasonLevel = 0) exist from 2015 on, from the Player Movement data. startDate is
  set, endDate is NULL while the player is still on the team, and season is NULL.
- In seasons from 2015 both kinds exist. To list a player's teams by season, use season-level
  rows only; to find where a player was on a given day, use dated rows.

NULL versus zero (Not Tracked)
- A stat the league did not record in that era (Not Tracked) is NULL. Zero means the player
  recorded a zero. Do not treat NULL as zero: SUM and AVG skip NULL rows.
- minutes is integer seconds. From 1996-97 on they are exact (MM:SS). Before that the source has
  whole minutes only, so minutes are a multiple of 60. Older minutes the source reads as 0 may
  mean not recorded; this is not yet resolved.

Did Not Play
- A Did Not Play row has isDidNotPlay = 1, NULL minutes and NULL stats, and didNotPlayReason set
  when the source gives one. These rows exist only from 1996-97 on, where the source lists them.
  Older games have none, so absence of a row does not mean the player did not play.
- A player who played and recorded zeros has isDidNotPlay = 0 and zeros, not NULL.
- Filter isDidNotPlay = 0 when counting games played.

Example: a player's stats by season and Game Type
    SELECT g.season, g.gameType, COUNT(*) AS gamesPlayed, SUM(pg.pts) AS points
    FROM playerGame pg JOIN game g ON g.gameId = pg.gameId
    WHERE pg.playerId = ? AND pg.isDidNotPlay = 0
    GROUP BY g.season, g.gameType
    ORDER BY g.season, g.gameType

Add AND g.isPlayIn = 0 to leave out Play-In games, or filter g.gameType to one type.
Advanced stats are not stored; derive them on read.
"""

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
