import json
from pathlib import Path
from typing import Any

FIXTURE_DIR = Path(__file__).parent / "fixtures"


class FixtureSource:
    """Serves recorded NBA API responses from the fixtures folder in place of the live API."""

    def fetchPlayerGameLog(self, season: str, seasonType: str) -> dict[str, Any]:
        """Return the recorded player-mode game log for the season and type, or an empty one."""
        return self.loadFixture("playerGameLog", season, seasonType)

    def fetchTeamGameLog(self, season: str, seasonType: str) -> dict[str, Any]:
        """Return the recorded team-mode game log for the season and type, or an empty one."""
        return self.loadFixture("teamGameLog", season, seasonType)

    def fetchSeasonTotals(self, season: str, seasonType: str) -> dict[str, Any]:
        """Return the recorded season totals, or an empty response like a season the NBA has no totals for."""
        return self.loadFixture("seasonTotals", season, seasonType)

    def fetchFranchiseHistory(self) -> dict[str, Any]:
        """Return the recorded franchise history, both the current and the defunct teams."""
        with open(FIXTURE_DIR / "franchiseHistory.json") as file:
            return json.load(file)

    def fetchPlayerIndex(self, season: str) -> dict[str, Any]:
        """Return the recorded all-time player index; the season label does not change which players it lists."""
        with open(FIXTURE_DIR / "playerIndex.json") as file:
            return json.load(file)

    def fetchPlayerInfo(self, playerId: int) -> dict[str, Any]:
        """Return the recorded player info; a player with no recording gets a response with no player row."""
        path = FIXTURE_DIR / f"playerInfo_{playerId}.json"
        if not path.exists():
            return {"resultSets": [{"name": "CommonPlayerInfo", "headers": [], "rowSet": []}]}
        return self.loadInfoFile(path.name)

    def fetchTeamRoster(self, teamId: int, season: str) -> dict[str, Any]:
        """Return the recorded team roster; a team and season with no recording gets an empty roster, like one the NBA has no data for."""
        path = FIXTURE_DIR / f"teamRoster_{teamId}_{season}.json"
        if not path.exists():
            return {"resultSets": [{"name": "CommonTeamRoster", "headers": [], "rowSet": []}]}
        return self.loadInfoFile(path.name)

    def fetchBoxScore(self, gameId: str) -> dict[str, Any]:
        """Return the recorded box score for the game; a game with no recording is an error, as the test set up the wrong game."""
        return self.loadInfoFile(f"boxScore_{gameId}.json")

    def fetchPlayerMovement(self) -> dict[str, Any]:
        """Return the recorded Player Movement file."""
        return self.loadInfoFile("playerMovement.json")

    def loadInfoFile(self, fileName: str) -> dict[str, Any]:
        """Read one recorded player info file from the fixtures folder."""
        with open(FIXTURE_DIR / fileName) as file:
            return json.load(file)

    def loadFixture(self, name: str, season: str, seasonType: str) -> dict[str, Any]:
        """Read one recorded response; a season type with no recording gets an empty response like a season without such games."""
        path = FIXTURE_DIR / f"{name}_{season}_{seasonType.replace(' ', '')}.json"
        if not path.exists():
            return {"resultSets": [{"headers": [], "rowSet": []}]}
        with open(path) as file:
            return json.load(file)
