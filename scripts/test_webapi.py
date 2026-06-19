"""Proof script: enumerate the owned library with achievements via the Web API."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from dotenv import load_dotenv

from sam_data.webapi import SteamWebApiClient

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))


def main() -> None:
    client = SteamWebApiClient()
    games = client.get_owned_games()
    with_stats = [g for g in games if g.has_community_visible_stats]
    print(f"Owned games: {len(games)} total, {len(with_stats)} with visible community stats\n")
    for game in sorted(with_stats, key=lambda g: -g.playtime_forever_minutes)[:15]:
        hours = game.playtime_forever_minutes / 60
        print(f"  {game.app_id:>8}  {hours:>7.1f}h  {game.name}")


if __name__ == "__main__":
    main()
