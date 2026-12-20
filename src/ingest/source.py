from typing import Any, Protocol


class NbaSource(Protocol):
    """Where the ingest gets NBA API responses: the live API, or recorded fixtures in tests."""

    def fetchPlayerGameLog(self, season: str, seasonType: str) -> dict[str, Any]:
        """
        Return the raw season game log response with one row per player per game.

        seasonType is one of 'Pre Season', 'Regular Season', 'Playoffs', 'PlayIn' or 'Summer League'.
        The live API has no Summer League season type; a live source asks league 15 for 'Regular Season'.
        """
        ...

    def fetchTeamGameLog(self, season: str, seasonType: str) -> dict[str, Any]:
        """Return the raw season game log response with one row per team per game; seasonType as for fetchPlayerGameLog."""
        ...

    def fetchSeasonTotals(self, season: str, seasonType: str) -> dict[str, Any]:
        """
        Return the NBA's season totals, one row per player with PLAYER_ID, PLAYER_NAME, GP and PTS.

        seasonType as for fetchPlayerGameLog. Empty for seasons before 1996-97, which the NBA has no totals for.
        """
        ...

    def fetchFranchiseHistory(self) -> dict[str, Any]:
        """Return the raw franchise history response: a frame of current teams and one of defunct teams."""
        ...

    def fetchPlayerIndex(self, season: str) -> dict[str, Any]:
        """
        Return the raw all-time player index, one row per player.

        The season label does not change which players are listed, but a player who was traded
        that season appears once per team.
        """
        ...

    def fetchPlayerInfo(self, playerId: int) -> dict[str, Any]:
        """Return the raw common player info response for one player; its BIRTHDATE is empty when the NBA has none."""
        ...

    def fetchTeamRoster(self, teamId: int, season: str) -> dict[str, Any]:
        """Return the raw roster of one team for a season label such as '2023-24'; empty when the NBA has no data."""
        ...

    def fetchBoxScore(self, gameId: str) -> dict[str, Any]:
        """
        Return the raw per-game box score (V3) for one game ID.

        Minutes are 'MM:SS' text, empty for a player who did not play, whose stats read 0.
        """
        ...

    def fetchPlayerMovement(self) -> dict[str, Any]:
        """
        Return the raw Player Movement file: every signing, waive and trade since 2015-07-01, newest first.

        Its rows sit under NBA_Player_Movement.rows, not in result sets like the stats API responses.
        """
        ...
