"""Proof script: connect to Steam via steamclient.dylib, impersonate one AppID,
and list its achievements with current unlock state.

Usage: python scripts/test_bridge.py <appid>
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sam_bridge import Client, ClientInitializeError
from sam_bridge.native import default_steam_install_path
from sam_data.schema import load_user_game_stats_schema


def main() -> None:
    if len(sys.argv) != 2:
        print("usage: test_bridge.py <appid>")
        sys.exit(1)
    app_id = int(sys.argv[1])

    client = Client()
    try:
        client.initialize(app_id)
    except ClientInitializeError as e:
        print(f"FAILED to initialize ({e.failure}): {e}")
        sys.exit(1)

    print(f"Connected. pipe={client.pipe} user={client.user}")
    print(f"SteamUtils.GetAppId() = {client.steam_utils.get_app_id()}")
    print(f"SteamUser.GetSteamId() = {client.steam_user.get_steam_id()}")

    name = client.steam_apps001.get_app_data(app_id, "name")
    print(f"Game name: {name}")

    steam_id = client.steam_user.get_steam_id()
    call_handle = client.steam_user_stats.request_user_stats(steam_id)
    print(f"RequestUserStats call handle: {call_handle}")

    print("Polling callbacks for UserStatsReceived (id 1101)...")
    import time

    deadline = time.time() + 5
    received = False
    while time.time() < deadline:
        for callback_id, _data in client.run_callbacks():
            print(f"  callback id={callback_id}")
            if callback_id == 1101:
                received = True
        if received:
            break
        time.sleep(0.1)

    if not received:
        print("Never got UserStatsReceived -- aborting.")
        client.close()
        sys.exit(1)

    schema = load_user_game_stats_schema(default_steam_install_path(), app_id)
    if schema is None:
        print("No local stats schema cached for this app -- can't list definitions.")
        client.close()
        sys.exit(1)

    print(f"\n{len(schema.achievements)} achievement definitions, {len(schema.stats)} stat definitions\n")

    for ach in schema.achievements:
        ok, is_achieved, unlock_time = client.steam_user_stats.get_achievement_and_unlock_time(
            ach.id
        )
        if not ok:
            continue
        mark = "X" if is_achieved else " "
        print(f"  [{mark}] {ach.name}  ({ach.id})")

    client.close()


if __name__ == "__main__":
    main()
