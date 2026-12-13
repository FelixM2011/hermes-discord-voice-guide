#!/usr/bin/env python3
"""voice_watchdog.py — monitor a Discord voice channel for your Hermes Agent bot.

Polls the official Discord REST API and posts a reminder to a text channel when a
human member is in the watched voice channel but the Hermes bot is NOT connected
(e.g. after a gateway restart, a network drop, or the inactivity timeout). The
reminder tells the user to type `/voice join` so the agent rejoins immediately.

Why not auto-rejoin? The voice pipeline lives inside the Hermes gateway process and
can only be started by a real Discord slash command issued by a member who is in the
voice channel. Discord does not allow any external program to issue a slash command
on a user's behalf, so this watchdog provides the next best thing: an instant nudge
with an anti-spam cooldown.

Configuration via environment variables or a .env file (see .env.example):
  DISCORD_BOT_TOKEN            required — bot token (the same one Hermes uses)
  WATCH_GUILD_ID               required — server (guild) ID to watch
  WATCH_VOICE_CHANNEL_NAME     voice channel name, exact match (case-insensitive)
  WATCH_VOICE_CHANNEL_ID       voice channel ID; takes precedence over the name
  NOTIFY_CHANNEL_ID            optional — text channel that receives reminders
  WATCH_USER_IDS               optional — comma-separated user IDs; empty = any human
  POLL_INTERVAL_SECONDS        loop-mode interval (default 30)
  REMINDER_COOLDOWN_SECONDS    minimum seconds between reminders (default 300)
  STATE_FILE                   cooldown state path (default /tmp/hermes-voice-watchdog.state)

Usage:
  python3 voice_watchdog.py --once       single check (cron / systemd timer)
  python3 voice_watchdog.py              loop every POLL_INTERVAL_SECONDS
  python3 voice_watchdog.py --status     print a presence snapshot and exit
  python3 voice_watchdog.py --env-file /path/to/.env

Exit codes: 0 = healthy, 2 = configuration or API error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API_BASE = "https://discord.com/api/v10"
USER_AGENT = "HermesVoiceWatchdog/1.0 (stdlib urllib; +local setup guide)"


class ConfigError(Exception):
    """Missing or invalid configuration."""


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

def load_env_file(path: Path) -> dict[str, str]:
    """Minimal KEY=*** parser (no dependencies). Ignores comments/blank lines."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'\"")
        if key:
            values[key] = value
    return values


def build_config(env_file: Path | None) -> dict[str, str]:
    """Merge .env file values with real environment variables (env wins)."""
    merged: dict[str, str] = {}
    if env_file is not None:
        merged.update(load_env_file(env_file))
    for key in (
        "DISCORD_BOT_TOKEN", "WATCH_GUILD_ID", "WATCH_VOICE_CHANNEL_NAME",
        "WATCH_VOICE_CHANNEL_ID", "NOTIFY_CHANNEL_ID", "WATCH_USER_IDS",
        "POLL_INTERVAL_SECONDS", "REMINDER_COOLDOWN_SECONDS", "STATE_FILE",
    ):
        if os.environ.get(key):
            merged[key] = os.environ[key]

    missing = [k for k in ("DISCORD_BOT_TOKEN", "WATCH_GUILD_ID") if not merged.get(k)]
    if missing:
        raise ConfigError(f"missing required settings: {', '.join(missing)} (see .env.example)")
    if not merged.get("WATCH_VOICE_CHANNEL_ID") and not merged.get("WATCH_VOICE_CHANNEL_NAME"):
        raise ConfigError("set WATCH_VOICE_CHANNEL_ID or WATCH_VOICE_CHANNEL_NAME")

    for key, fallback in (("POLL_INTERVAL_SECONDS", 30), ("REMINDER_COOLDOWN_SECONDS", 300)):
        try:
            merged[key] = str(max(5, int(merged.get(key) or fallback)))
        except ValueError:
            raise ConfigError(f"{key} must be an integer") from None
    merged.setdefault("STATE_FILE", "/tmp/hermes-voice-watchdog.state")
    return merged


# --------------------------------------------------------------------------- #
# Discord REST helpers (stdlib only; proper User-Agent is mandatory)
# --------------------------------------------------------------------------- #

def _request(token: str, method: str, path: str, payload: dict | None = None,
             retries: int = 2) -> dict | list:
    url = f"{API_BASE}{path}"
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Authorization", f"Bot {token}")
    req.add_header("User-Agent", USER_AGENT)  # Discord rejects requests without one
    if body is not None:
        req.add_header("Content-Type", "application/json")
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            if err.code == 429 and attempt < retries:  # rate limited — back off once
                retry_after = float(err.headers.get("Retry-After", "1") or 1)
                time.sleep(min(retry_after, 5))
                continue
            try:
                detail = json.loads(err.read().decode("utf-8")).get("message", err.reason)
            except Exception:
                detail = str(err.reason)
            raise ApiError(err.code, detail) from None
        except urllib.error.URLError as err:
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
                continue
            raise ApiError(0, f"network error: {err.reason}") from None
    raise ApiError(0, "unreachable")


def api_get(token: str, path: str) -> dict | list:
    return _request(token, "GET", path)


def api_post(token: str, path: str, payload: dict) -> dict:
    return _request(token, "POST", path, payload)


# --------------------------------------------------------------------------- #
# Presence logic (pure — unit-testable without network access)
# --------------------------------------------------------------------------- #

def find_voice_channel(voice_states: list[dict], channel_id: str | None,
                       channel_name: str | None) -> dict | None:
    """Return the voice state entry that identifies the watched channel.

    With a channel ID we need any member in it; with only a name we cannot resolve
    IDs via REST without extra permissions, so callers pass guild channels too —
    here we match by ID when given, otherwise return the first state (name matching
    happens against the guild's channel list in main()).
    """
    if channel_id:
        for state in voice_states:
            if str(state.get("channel_id")) == str(channel_id):
                return state
        return None
    return voice_states[0] if voice_states else None


def evaluate(voice_states: list[dict], bot_user_id: str,
             watched_user_ids: set[str]) -> dict:
    """Decide presence from raw voice-state entries. Pure function."""
    humans = [s for s in voice_states if str(s.get("user_id")) != str(bot_user_id)]
    bot_present = any(str(s.get("user_id")) == str(bot_user_id) for s in voice_states)
    if watched_user_ids:
        user_present = any(str(s.get("user_id")) in watched_user_ids for s in humans)
        human_count = len([s for s in humans if str(s.get("user_id")) in watched_user_ids])
    else:
        user_present = bool(humans)
        human_count = len(humans)
    return {
        "bot_present": bot_present,
        "user_present": user_present,
        "human_count": human_count,
        "total_states": len(voice_states),
    }


# --------------------------------------------------------------------------- #
# Reminder + cooldown state
# --------------------------------------------------------------------------- #

def load_state(path: str) -> dict:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(path: str, state: dict) -> None:
    try:
        Path(path).write_text(json.dumps(state), encoding="utf-8")
    except OSError as err:
        log(f"warning: cannot write state file {path}: {err}")


def send_reminder(token: str, channel_id: str, vc_name: str) -> bool:
    text = (
        f"\U0001f50c **Voice channel alert:** a member is in `{vc_name}` but the Hermes bot "
        "is not connected. Type `/voice join` in this channel and I'll rejoin right away."
    )
    try:
        api_post(token, f"/channels/{channel_id}/messages", {"content": text})
        return True
    except ApiError as err:
        log(f"error: could not send reminder ({err})")
        return False


# --------------------------------------------------------------------------- #
# Main check cycle
# --------------------------------------------------------------------------- #

def log(message: str) -> None:
    print(time.strftime("%Y-%m-%d %H:%M:%S"), message, flush=True)


def resolve_channel_name(token: str, guild_id: str, channel_id: str | None,
                         name_hint: str | None) -> tuple[str | None, str]:
    """Return (display_name, resolved_channel_id). ID wins over name."""
    if channel_id:
        return (name_hint or f"channel {channel_id}", channel_id)
    channels = api_get(token, f"/guilds/{guild_id}/channels")
    target = next((c for c in channels
                   if c.get("type") == 2 and c.get("name", "").lower() == (name_hint or "").lower()),
                  None)
    if target is None:
        raise ConfigError(f"voice channel '{name_hint}' not found in guild {guild_id}")
    return (target["name"], str(target["id"]))


def check_once(cfg: dict, status_only: bool = False) -> int:
    token = cfg["DISCORD_BOT_TOKEN"]
    guild_id = cfg["WATCH_GUILD_ID"]

    me = api_get(token, "/users/@me")
    bot_user_id = str(me.get("id", ""))
    if not bot_user_id:
        raise ApiError(401, "token accepted but no user id returned")

    vc_name, channel_id = resolve_channel_name(
        token, guild_id, cfg.get("WATCH_VOICE_CHANNEL_ID"), cfg.get("WATCH_VOICE_CHANNEL_NAME"))

    voice_states = api_get(token, f"/guilds/{guild_id}/voice-states")
    if not isinstance(voice_states, list):
        raise ApiError(0, "unexpected voice-states response")

    watched = {u.strip() for u in (cfg.get("WATCH_USER_IDS") or "").split(",") if u.strip()}
    result = evaluate([s for s in voice_states if str(s.get("channel_id")) == channel_id],
                      bot_user_id, watched)

    log(f"voice channel '{vc_name}': humans={result['human_count']} "
        f"bot_connected={'yes' if result['bot_present'] else 'no'}")

    if status_only:
        return 0

    if result["user_present"] and not result["bot_present"]:
        notify_channel = cfg.get("NOTIFY_CHANNEL_ID")
        if not notify_channel:
            log("reminder condition met but NOTIFY_CHANNEL_ID is unset — nothing sent")
            return 0
        state = load_state(cfg["STATE_FILE"])
        cooldown = int(cfg["REMINDER_COOLDOWN_SECONDS"])
        last = float(state.get("last_reminder", 0))
        if time.time() - last < cooldown:
            log(f"reminder suppressed (cooldown, {int(cooldown - (time.time() - last))}s left)")
            return 0
        if send_reminder(token, notify_channel, vc_name):
            state["last_reminder"] = time.time()
            save_state(cfg["STATE_FILE"], state)
            log("reminder sent")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--once", action="store_true", help="single check, then exit (cron/timer)")
    parser.add_argument("--status", action="store_true", help="print presence snapshot and exit")
    parser.add_argument("--env-file", type=Path, default=None,
                        help="path to .env file (default: ./.env next to the script)")
    parser.add_argument("--interval", type=int, default=None,
                        help="override POLL_INTERVAL_SECONDS for loop mode")
    args = parser.parse_args(argv)

    env_file = args.env_file if args.env_file else Path(__file__).resolve().parent.parent / ".env"
    try:
        cfg = build_config(env_file)
        if args.interval:
            cfg["POLL_INTERVAL_SECONDS"] = str(max(5, args.interval))

        if args.status or args.once:
            return check_once(cfg, status_only=args.status)

        log(f"watching guild {cfg['WATCH_GUILD_ID']} every {cfg['POLL_INTERVAL_SECONDS']}s "
            f"(Ctrl-C to stop)")
        while True:
            try:
                check_once(cfg)
            except (ConfigError, ApiError) as err:
                log(f"error: {err}")  # keep looping; transient API issues self-heal
            time.sleep(int(cfg["POLL_INTERVAL_SECONDS"]))
    except ConfigError as err:
        log(f"configuration error: {err}")
        return 2
    except ApiError as err:
        if err.status in (401, 403):
            log(f"authentication/permission failed ({err}) — check DISCORD_BOT_TOKEN and "
                "bot permissions (View Channel on the voice channel)")
        else:
            log(f"API error: {err}")
        return 2
    except KeyboardInterrupt:
        log("stopped")
        return 0


if __name__ == "__main__":
    sys.exit(main())