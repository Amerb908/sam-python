# SAM for macOS (Apple Silicon)

A native macOS port of [Steam Achievement Manager (SAM)](https://github.com/gibbed/SteamAchievementManager) —
view and toggle Steam achievements, and view/edit Steam stats, for any game
in your library. Built from scratch in Python + PySide6 for Apple Silicon;
no Windows, no Wine, no Rosetta.

> **Use at your own risk.** This tool impersonates a game's AppID to your
> local Steam client and writes achievement/stat data directly, the same way
> the original Windows SAM does. It does not interact with anti-cheat or
> VAC, but manipulating achievements/stats is against the spirit of some
> games' design and could theoretically be flagged by a game's own
> developer-side telemetry. Use on titles you own, understand what you're
> doing, and don't use it to grief leaderboards or competitive stats.

## What it does

- Lists games in your Steam library that have achievements/stats (via the Steam Web API)
- Per game: shows every achievement with current unlock state; toggle individually, or Lock All / Unlock All / Invert All
- Per game: shows every stat (integer and float) with its current value; edit and write new values (behind an explicit "enable editing" checkbox)
- Commits changes back to Steam for real, via the same internal Steam client interfaces the original SAM uses
- Runs natively on Apple Silicon — `steamclient.dylib` (the library this depends on) is a universal x86_64+arm64 binary, no Rosetta needed

## How it works

Like the original, this does **not** use the public Steamworks SDK
(`steam_api`/`libsteam_api`). It loads `steamclient.dylib` — the internal
library bundled with every Steam *client* install — and calls its
undocumented `CreateInterface` factory directly via Python's `ctypes`,
walking the same C++ vtables the original C# project does. No Valve
developer/partner account or SDK download is required.

Because `steamclient.dylib` binds the impersonated AppID once per process
for the life of that process, this app launches a separate process per game
you open (the picker window spawns a "manager" subprocess) — the same split
the original Windows SAM uses (`SAM.Picker.exe` / `SAM.Game.exe`).

## Requirements

- macOS on Apple Silicon
- Steam installed and running, logged in
- Python 3.11+
- A [Steam Web API key](https://steamcommunity.com/dev/apikey) and your SteamID64 (for listing your library — achievement/stat reading and writing itself doesn't use the Web API)

## Setup

```bash
git clone <this repo>
cd sam-python
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env` and fill in:

```
STEAM_WEB_API_KEY=your_key_here
STEAM_ID64=your_steamid64_here
```

`.env` is gitignored — never commit it.

## Running

```bash
source .venv/bin/activate
python run.py
```

This opens the game picker. Double-click a game (or type its AppID
directly) to open its achievement/stat editor in a new window.

## Project layout

```
src/sam_bridge/   native ctypes bridge to steamclient.dylib (no UI dependency)
src/sam_data/     stats-schema parsing + Steam Web API client + data models
src/sam_app/      PySide6 UI (game picker + per-game editor)
scripts/          headless scripts for debugging the bridge without the UI
run.py            entry point
```

## Known limitations

- No achievement icon downloading (out of scope, functional parity first)
- No "Reset All Stats" UI button yet (the bridge supports it; not wired up)
- Not packaged as a standalone `.app` yet — run from source via the venv
- Valve's internal interface version strings (e.g. `SteamClient018`) can
  drift after Steam client updates; if the app stops connecting, check
  whether [the original C# SAM repo](https://github.com/gibbed/SteamAchievementManager)
  has updated its version strings and match them here (`src/sam_bridge/interfaces.py`, `src/sam_bridge/client.py`)

## Credits

Ported from [gibbed/SteamAchievementManager](https://github.com/gibbed/SteamAchievementManager)
by Rick "gibbed" Gibbed, used as the logic/sequencing reference for how SAM
talks to Steam. This is an independent Python reimplementation, not a
transliteration — see `LICENSE.txt` for the zlib license this inherits.

## License

zlib License — see `LICENSE.txt`.
