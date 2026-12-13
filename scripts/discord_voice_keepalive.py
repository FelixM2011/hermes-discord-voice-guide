#!/usr/bin/env python3
"""Discord voice-channel keepalive for a Hermes bot.

Checks every N minutes whether the bot is still connected to its voice
channel. If it was disconnected (e.g. by an inactivity timeout), the script
reconnects so the bot is present in the channel again and logs the event.
The full AI voice session itself is managed by Hermes — after a keepalive
rejoin, use /voice join in Discord to (re)attach it.

Configuration via environment variables:
  DISCORD_BOT_TOKEN        Bot token (required). If unset, read from
                           $HERMES_HOME/.env or ~/.hermes/.env.
  KEEPALIVE_GUILD_ID       Guild (server) ID to watch. Optional — if unset,
                           the first guild with a voice channel is used.
  KEEPALIVE_CHANNEL_ID     Voice channel ID to watch. Optional — defaults to
                           the bot's current/first voice channel in that guild.
  KEEPALIVE_INTERVAL_MIN   Check interval in minutes (default: 30).

Dependencies: pip install "discord.py[voice]>=2.4,<3"
"""
import asyncio
import os
import sys
from pathlib import Path

try:
    import discord
except ImportError:
    sys.exit("Missing dependency: pip install 'discord.py[voice]'")

GUILD_ID = int(os.environ["KEEPALIVE_GUILD_ID"]) if os.environ.get("KEEPALIVE_GUILD_ID") else None
CHANNEL_ID = int(os.environ["KEEPALIVE_CHANNEL_ID"]) if os.environ.get("KEEPALIVE_CHANNEL_ID") else None
INTERVAL_MIN = float(os.environ.get("KEEPALIVE_INTERVAL_MIN", "30"))


def load_token() -> str:
    """Token from the environment, else from the Hermes .env file."""
    token = os.environ.get("DISCORD_BOT_TOKEN", "")
    if token:
        return token
    for base in (os.environ.get("HERMES_HOME"), Path.home() / ".hermes"):
        if not base:
            continue
        env_file = Path(base) / ".env"
        if env_file.exists():
            for line in env_file.read_text().splitlines():
                if line.startswith("DISCORD_BOT_TOKEN="):
                    return line.split("=", 1)[1].strip()
    sys.exit("No bot token found: set DISCORD_BOT_TOKEN or add it to ~/.hermes/.env")


def log(msg: str) -> None:
    print(f"[keepalive] {msg}", flush=True)


async def main(token: str) -> None:
    client = discord.Client(intents=discord.Intents.default())

    @client.event
    async def on_ready():
        guild = None
        if GUILD_ID:
            guild = client.get_guild(GUILD_ID)
        else:
            guild = next(
                (g for g in client.guilds if any(c.type == discord.ChannelType.voice for c in g.channels)),
                None,
            )
        if guild is None:
            log("No suitable guild found — check KEEPALIVE_GUILD_ID.")
            return

        voice_channels = [c for c in guild.channels if isinstance(c, discord.VoiceChannel)]
        channel = None
        if CHANNEL_ID:
            channel = guild.get_channel(CHANNEL_ID)
        elif voice_channels:
            me_voice = next(
                (vc for vc in voice_channels if guild.me and guild.me.voice and guild.me.voice.channel == vc),
                None,
            )
            channel = me_voice or voice_channels[0]

        if channel is None:
            log(f"Guild '{guild.name}': no voice channel found.")
            return

        log(f"Watching guild '{guild.name}' / voice channel '{channel.name}' every {INTERVAL_MIN:g} min.")

        while True:
            me = guild.me
            in_channel = bool(me and me.voice and me.voice.channel == channel)
            if not in_channel:
                log(f"Not in '{channel.name}' — reconnecting...")
                try:
                    await channel.connect(self_deaf=True, self_mute=False, reconnect=True)
                    log("Reconnected to voice channel.")
                except Exception as exc:  # keep the loop alive on transient errors
                    log(f"Reconnect failed: {exc}")
            else:
                log(f"Still in '{channel.name}' — OK.")
            await asyncio.sleep(INTERVAL_MIN * 60)

    await client.start(token)


if __name__ == "__main__":
    try:
        asyncio.run(main(load_token()))
    except KeyboardInterrupt:
        log("Stopped.")