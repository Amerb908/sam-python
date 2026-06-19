"""Steam Web API client for library enumeration.

Game discovery uses the Web API's GetOwnedGames (full library, independent
of what's installed locally) rather than SAM's original approach of
downloading a third-party-maintained AppID list and checking ownership one
by one. Per-game achievement/stat read+write still goes through the native
steamclient bridge (sam_bridge) -- the Web API can't unlock achievements.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import requests

GET_OWNED_GAMES_URL = "https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"


@dataclass
class OwnedGame:
    app_id: int
    name: str
    playtime_forever_minutes: int
    has_community_visible_stats: bool


class WebApiError(RuntimeError):
    pass


class SteamWebApiClient:
    def __init__(self, api_key: str | None = None, steam_id64: str | None = None):
        self.api_key = api_key or os.environ.get("STEAM_WEB_API_KEY")
        self.steam_id64 = steam_id64 or os.environ.get("STEAM_ID64")
        if not self.api_key or not self.steam_id64:
            raise WebApiError(
                "STEAM_WEB_API_KEY and STEAM_ID64 must be set (env vars or .env file)"
            )

    def get_owned_games(self, include_appinfo: bool = True) -> list[OwnedGame]:
        params = {
            "key": self.api_key,
            "steamid": self.steam_id64,
            "include_appinfo": int(include_appinfo),
            "include_played_free_games": 1,
            "format": "json",
        }
        response = requests.get(GET_OWNED_GAMES_URL, params=params, timeout=15)
        response.raise_for_status()
        payload = response.json().get("response", {})

        games = []
        for game in payload.get("games", []):
            games.append(
                OwnedGame(
                    app_id=game["appid"],
                    name=game.get("name", f"App {game['appid']}"),
                    playtime_forever_minutes=game.get("playtime_forever", 0),
                    has_community_visible_stats=game.get("has_community_visible_stats", False),
                )
            )
        return games
