<!--
  Meta description (for search engines / site conversion):
  Free step-by-step guide: set up a Discord voice bot with the local, self-hosted
  Hermes Agent AI assistant. Register a Discord application, create channels, add
  the bot, configure permissions and intents, talk live in a voice channel — plus
  a watchdog script that keeps an eye on your voice channel. No subscriptions.
-->

# Free AI Voice Chat on Discord with Hermes Agent — Complete Setup Guide

Talk to a **local AI assistant in a Discord voice channel** — for free, without any paid bot service. This guide walks you through everything: registering your Discord application, creating the bot user, enabling the right intents and permissions, inviting the bot to your server, configuring [Hermes Agent](https://hermes-agent.nousresearch.com/docs) on your own machine, and using live voice chat (`/voice join`, speech-to-text, text-to-speech). It also includes a **watchdog script** that monitors your voice channel and reminds you to reconnect the bot if it ever drops out.

Everything runs on hardware you control: Discord's free tier + a self-hosted AI agent. No per-message fees, no cloud subscription for the chat itself.

## Table of Contents

1. [What You'll Build](#what-youll-build)
2. [How It Works (Architecture)](#how-it-works-architecture)
3. [Prerequisites](#prerequisites)
4. [Part 1 — Discord Side: Register, Create Channels, Add the Bot](#part-1--discord-side-register-create-channels-add-the-bot)
5. [Part 2 — Hermes Side: Configure Your Local AI Agent](#part-2--hermes-side-configure-your-local-ai-agent)
6. [Part 3 — Using Voice Chat (User Side)](#part-3--using-voice-chat-user-side)
7. [Part 4 — Watchdog Script: Monitor Your Voice Channel](#part-4--watchdog-script-monitor-your-voice-channel)
8. [Keeping the Bot in the Voice Channel (Optional)](#keeping-the-bot-in-the-voice-channel-optional)
9. [Tuning and Tips](#tuning-and-tips)
10. [Troubleshooting / FAQ](#troubleshooting-faq)
11. [Security Checklist](#security-checklist)
12. [Publishing This Guide (SEO Notes)](#publishing-this-guide-seo-notes)

---

## What You'll Build

- A **Discord bot** that lives in your own server and answers in text channels and DMs.
- **Live voice chat**: join a voice channel, type `/voice join`, and speak to your AI agent — it listens with speech-to-text (STT) and replies out loud with text-to-speech (TTS).
- Automatic **transcripts** posted to the text channel you joined from.
- A **watchdog script** that polls your voice channel via the Discord REST API and posts a reminder (`/voice join`) if a member is in the channel but the bot is not connected.

```
 You (mic) ──► Discord voice channel ◄── Hermes Agent bot user
                    │        ▲                │
                    │        └── TTS audio ───┤  (local model + local STT/TTS)
                    ▼                         │
              text channel ◄── transcripts ───┘
```

## How It Works (Architecture)

The Hermes Agent gateway connects to Discord over the official Bot API (WebSocket gateway + REST). When you run `/voice join` in a text channel while sitting in a voice channel, the agent joins that voice channel as a bot user, streams your microphone audio into local speech-to-text, runs the conversation through your configured AI model, and speaks the answer back with TTS. All inference happens on **your** machine — Discord is only the transport for audio and messages.

## Prerequisites

| Requirement | Notes |
|---|---|
| A Discord account | Free tier is enough; no Nitro required |
| A Discord server where you have **Manage Server** | Or ask an admin to invite the bot |
| A computer running **Hermes Agent** | Linux, macOS or Windows — see the [installation docs](https://hermes-agent.nousresearch.com/docs) |
| Python 3.11+ | For Hermes and the watchdog script (stdlib only) |
| An AI model configured in Hermes | Local (e.g. llama.cpp / GGUF) or API-based, whatever your setup uses |
| Optional: STT + TTS enabled | See the "Use Voice Mode with Hermes" page in the official docs for speech-to-text and voice selection |

> **Costs:** Discord bot hosting on your own machine = free. Discord itself is free for this use. Your only costs are electricity and hardware you already run.

---

## Part 1 — Discord Side: Register, Create Channels, Add the Bot

### Step 1: Create a Discord Application

1. Open the [Discord Developer Portal](https://discord.com/developers/applications) and sign in with your Discord account.
2. Click **New Application** (top-right).
3. Enter a name (e.g. `My AI Assistant`) and accept the Developer Terms of Service.
4. Click **Create**.

You land on the **General Information** page. Note your **Application ID** — you need it for the invite URL in Step 5.

### Step 2: Create the Bot User

1. In the left sidebar, click **Bot**. Discord creates a bot user automatically; customize its username and avatar here (this is what members see).
2. Under **Authorization Flow**:
   - Set **Public Bot** to **ON** (recommended — required for the Discord-provided install link).
   - Leave **Require OAuth2 Code Grant** **OFF**.

### Step 3: Enable Privileged Gateway Intents ⚠️ (the #1 setup failure)

On the **Bot** page, scroll to **Privileged Gateway Intents** and toggle:

| Intent | Purpose | Required? |
|---|---|---|
| **Message Content Intent** | Read message text | **Yes — without it Discord refuses the bot connection entirely** |
| **Server Members Intent** | Resolve usernames / member list | **Yes** (needed for allowlists by username) |
| Presence Intent | See online status | Optional |

Click **Save Changes**. If your bot stays offline later, this page is almost always the reason — see [Troubleshooting](#troubleshooting-faq).

> Personal servers with fewer than 100 bots can toggle these freely; verification is only required at scale.

### Step 4: Get Your Bot Token

Still on the **Bot** page → **Token** section → **Reset Token** (2FA code if enabled) → copy it immediately. The token is shown **once**. Anyone who has it controls your bot completely — store it in a password manager and never commit it to Git or paste it into chats. You'll need it in Part 2.

### Step 5: Build the Invite URL (with the right permissions)

Voice chat needs more than text permissions. Use this URL format, replacing `YOUR_APP_ID` with your Application ID:

```
https://discord.com/oauth2/authorize?client_id=YOUR_APP_ID&scope=bot+applications.commands&permissions=309240908864
```

The permission integer `309240908864` ("Full") includes everything Hermes needs:

| Level | Integer | Includes |
|---|---|---|
| Minimal (text only) | `117760` | View Channels, Send Messages, Embed Links, Attach Files, Read Message History |
| Recommended (text + threads) | `309237763136` | Minimal + Create Public Threads, Send Messages in Threads, Add Reactions |
| **Full (voice-ready)** ✅ | `309240908864` | Recommended + **Connect** and **Speak** (voice channels) |

The Hermes voice docs additionally recommend granting **Use Voice Activity**. If you prefer the UI route: Developer Portal → your app → **Installation** → enable **Guild Install**, scopes `bot` + `applications.commands`, then tick View Channels, Send Messages, Embed Links, Attach Files, Read Message History, Connect, Speak and Use Voice Activity.

> Existing installations don't gain new permissions automatically — if you invited the bot earlier with a smaller integer, re-invite it with the URL above.

### Step 6: Invite the Bot to Your Server

1. Open the invite URL in your browser.
2. Pick your server in the **Add to Server** dropdown → **Continue** → **Authorize** (CAPTCHA if prompted).
3. You need **Manage Server** on that server; otherwise an admin must use the link.

The bot now appears in your member list — offline until you start the Hermes gateway in Part 2.

### Step 7: Create Your Channels

In Discord (desktop or web):

1. **Voice channel** for the AI conversations: *Create Channel* → **Voice**. Name it something like `AI Voice Chat`.
2. **Text channel** where you'll type `/voice join` and receive transcripts: *Create Channel* → **Text**, e.g. `#ai-chat`. The transcript of a voice session is posted to the text channel you joined from, so keep both channels in the same category.
3. Check permissions on both channels: your bot's role needs **View Channel** (inherited by default), and for the voice channel also **Connect**, **Speak** and **Use Voice Activity**.

### Step 8: Find Your Discord User ID

Hermes uses an allowlist so only *you* can talk to the bot:

1. Discord **Settings → Advanced → Developer Mode: ON**.
2. Right-click your own username (message, member list or profile) → **Copy User ID**.

It's a long number like `123456789012345678`. Developer Mode also lets you copy **Channel IDs** and the **Server ID** — handy for configuration.

---

## Part 2 — Hermes Side: Configure Your Local AI Agent

### Option A: Interactive setup wizard (recommended)

```bash
hermes gateway setup
```

Select **Discord**, paste your bot token. The wizard verifies the token against Discord, checks that Message Content Intent is enabled, prints a ready-made invite link, and allowlists you as the owner. Then start the gateway:

```bash
hermes gateway
```

The bot comes online in Discord within seconds. Send it a DM or mention it in a channel to test.

### Option B: Manual configuration

Add to `~/.hermes/.env` (secrets only — never put tokens in `config.yaml`):

```bash
# Required
DISCORD_BOT_TOKEN=your-b…here
DISCORD_ALLOWED_USERS=YOUR_DISCORD_USER_ID

# Multiple allowed users (comma-separated)
# DISCORD_ALLOWED_USERS=USER_ID_1,USER_ID_2
```

Optional but useful:

```bash
# Channel where the bot posts proactive messages (reminders, cron output)
DISCORD_HOME_CHANNEL=YOUR_TEXT_CHANNEL_ID
```

And in `~/.hermes/config.yaml` (structured settings; env vars win over these):

```yaml
discord:
  require_mention: true    # respond only when @mentioned in server channels
  auto_thread: true        # isolate each conversation in its own thread
  reactions: true          # 👀 / ✅ / ❌ processing feedback
  voice_channel_inactivity_timeout_seconds: 300   # leave VC after 5 min silence (0 = stay until /voice leave)
```

Then start the gateway (`hermes gateway`, or run it as a systemd service for persistence — see the deployment docs).

> **Security:** without `DISCORD_ALLOWED_USERS` (or an explicit allow-all opt-in), the gateway denies everyone. Keep the allowlist on — never set `DISCORD_ALLOW_ALL_USERS=true` except in private experiments.

---

## Part 3 — Using Voice Chat (User Side)

1. **Join your voice channel** in Discord (click it — you must be connected *before* joining the bot).
2. In the paired text channel, type:

   ```
   /voice join
   ```

   The bot joins your voice channel and announces itself. From now on, everything you say is transcribed and answered out loud.
3. Talk naturally — interruption handling works like a normal conversation; the agent stops listening playback while you speak.
4. Check state any time with `/voice status`; leave with `/voice leave`.

### Voice commands reference

| Command | What it does |
|---|---|
| `/voice join` | Bot joins **your current** voice channel (run it from the text channel paired with that VC) |
| `/voice status` | Shows connection, session and playback state |
| `/voice leave` | Bot leaves the voice channel cleanly |
| `/voice tts` | Pick / change the text-to-speech voice for replies |

### Transcripts

Every voice session writes a transcript to the text channel you joined from — so you can re-read what was said, and follow up in text.

### Speech engines (STT / TTS)

Voice mode needs speech-to-text on your machine and a TTS voice configured in Hermes. The official docs page **"Use Voice Mode with Hermes"** covers both setups (including local Whisper-based STT and choosing voices such as Austrian-German female/male options). If the bot joins but doesn't hear or speak, check that page first — see also [Troubleshooting](#troubleshooting-faq).

---

## Part 4 — Watchdog Script: Monitor Your Voice Channel

### What it does (and what it deliberately doesn't do)

`scripts/voice_watchdog.py` polls your voice channel through the official Discord REST API and posts a reminder to your text channel when **a member is in the voice channel but the Hermes bot is not connected** — e.g. after a gateway restart, a network drop, or the inactivity timeout. The reminder says: *"Type `/voice join` and I'll rejoin right away."*

**Why doesn't it re-join automatically?** The voice pipeline lives inside the Hermes gateway process and can only be started by a real Discord slash command issued by a member who is physically in the voice channel. Discord's API design does not allow any external program (or bot) to issue a slash command on a user's behalf — there is no supported injection point, and running a second bot client just for "presence" cannot carry Hermes' audio. The watchdog therefore provides the next best thing: an instant nudge with a cooldown, so re-joining takes one tap.

> 💡 **Reduce drops entirely:** set `voice_channel_inactivity_timeout_seconds: 0` in your `config.yaml` — then the bot stays in the voice channel until you explicitly run `/voice leave`, and the watchdog almost never has anything to report.

### Installation

The script uses the **Python standard library only** (no pip installs). Copy the folder anywhere on the machine that runs Hermes, e.g.:

```bash
cp -r hermes-discord-voice-guide ~/voice-watchdog
cd ~/voice-watchdog
cp .env.example .env
# edit .env: bot token, guild ID, voice channel name, notify channel ID
chmod +x scripts/voice_watchdog.py
```

### Configuration (`.env`)

| Variable | Required | Description |
|---|---|---|
| `DISCORD_BOT_TOKEN` | ✅ | Your bot token (same one Hermes uses). Keep it secret. |
| `WATCH_GUILD_ID` | ✅ | Server ID — right-click the server name → **Copy ID** (Developer Mode) |
| `WATCH_VOICE_CHANNEL_NAME` | ✅* | Exact voice channel name (*or use the ID below; ID wins if both set*) |
| `WATCH_VOICE_CHANNEL_ID` | — | Voice channel ID, more robust than the name |
| `NOTIFY_CHANNEL_ID` | — | Text channel that receives reminders (right-click → Copy ID) |
| `WATCH_USER_IDS` | — | Comma-separated user IDs to watch; empty = **any** human member counts |
| `POLL_INTERVAL_SECONDS` | — | Loop mode interval, default `30` |
| `REMINDER_COOLDOWN_SECONDS` | — | Minimum seconds between reminders, default `300` (anti-spam) |
| `STATE_FILE` | — | Cooldown state path, default `/tmp/hermes-voice-watchdog.state` |

### Run modes

```bash
# Loop mode (foreground / service): check every POLL_INTERVAL_SECONDS
python3 scripts/voice_watchdog.py

# One-shot check (for cron or a systemd timer) — respects the cooldown via the state file
python3 scripts/voice_watchdog.py --once

# Snapshot: print who is in the channel and whether the bot is connected, then exit
python3 scripts/voice_watchdog.py --status

# Use a specific env file
python3 scripts/voice_watchdog.py --env-file /path/to/.env
```

### Run it as a systemd service (Linux)

`systemd/voice-watchdog.service` (adjust paths and user):

```ini
[Unit]
Description=Hermes Discord voice watchdog
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=your-user
EnvironmentFile=%h/voice-watchdog/.env
ExecStart=/usr/bin/python3 %h/voice-watchdog/scripts/voice_watchdog.py
Restart=on-failure
RestartSec=10

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now voice-watchdog.service
journalctl --user -u voice-watchdog.service -f
```

### Cron alternative (one-shot every 5 minutes)

```cron
*/5 * * * * /usr/bin/python3 /home/YOU/voice-watchdog/scripts/voice_watchdog.py --once >> /tmp/voice-watchdog.log 2>&1
```

Exit codes: `0` = healthy check, `2` = configuration or API error (bad token, missing channel, rate limit) — so cron/systemd can alert you.

---

## Tuning and Tips

- **Stay connected longer:** `voice_channel_inactivity_timeout_seconds: 0` keeps the bot in the VC until `/voice leave`.
- **Free-response channels:** if you want the bot to answer *without* @mention in your AI text channel, list its ID in `DISCORD_FREE_RESPONSE_CHANNELS` (or `discord.free_response_channels`). Voice-linked channels ignore auto-threading by design.
- **Multiple users:** add their IDs to `DISCORD_ALLOWED_USERS`; each gets an isolated session (`group_sessions_per_user: true` is the default).
- **Home channel:** `DISCORD_HOME_CHANNEL` decides where proactive messages (reminders, scheduled output) land — often the same channel as your transcripts.
- **Rate limits:** the watchdog sends at most one reminder per cooldown window and backs off on HTTP 429 automatically.

## Keeping the Bot in the Voice Channel (Optional)

If your bot gets disconnected from voice after periods of inactivity, you can run a lightweight keepalive script that checks every 30 minutes and reconnects automatically:

```bash
# Install dependency
pip install "discord.py[voice]>=2.4,<3"

# Run the keepalive (token read from DISCORD_BOT_TOKEN env or ~/.hermes/.env)
python scripts/discord_voice_keepalive.py
```

**Configuration via environment variables:**
- `DISCORD_BOT_TOKEN` — your bot token (required; falls back to `$HERMES_HOME/.env`)
- `KEEPALIVE_GUILD_ID` — server ID to watch (optional; auto-detects first guild with voice channels)
- `KEEPALIVE_CHANNEL_ID` — specific voice channel ID (optional; defaults to bot's current or first voice channel)
- `KEEPALIVE_INTERVAL_MIN` — check interval in minutes (default: 30)

**Note:** This script keeps the bot *present* in the voice channel. The full AI voice session is managed by Hermes — after a keepalive rejoin, use `/voice join` in Discord to (re)attach the complete voice pipeline with TTS/STT.

For production deployments, run it as a systemd service or cron job. See `systemd/voice-watchdog.service` for an example unit file pattern.

## Troubleshooting / FAQ

**Q: My Discord bot stays offline / never comes online.**
A: 95% of cases are privileged intents. Developer Portal → your app → **Bot** → enable **Message Content Intent** (and Server Members Intent) → Save Changes → restart the gateway. The gateway log will say *"Discord rejected the connection because privileged Gateway Intents are not enabled"*.

**Q: The bot is online but ignores me in a channel.**
A: You're probably not allowlisted (`DISCORD_ALLOWED_USERS`) or `require_mention: true` and you didn't @mention it. DMs always work; check your user ID with Developer Mode → Copy User ID.

**Q: `/voice join` says I'm not in a voice channel.**
A: You must be *connected to the voice channel yourself* before typing the command, and type it in the text channel paired with that VC.

**Q: The bot joins but doesn't hear me / doesn't speak.**
A: STT/TTS aren't configured or no audio device is available to the gateway process. Follow the official "Use Voice Mode with Hermes" docs page; on headless servers make sure an audio output device exists for TTS playback.

**Q: Can the bot rejoin the voice channel automatically?**
A: Not from outside — Discord only accepts slash commands issued by a real member in the channel, and there is no supported API to inject one (see [Part 4](#part-4--watchdog-script-monitor-your-voice-channel)). Use the watchdog script for an instant reminder, and/or set `voice_channel_inactivity_timeout_seconds: 0` so the bot simply never leaves on its own.

**Q: Is this really free?**
A: Yes — Discord's free tier + Hermes Agent running on your own hardware. No Nitro, no paid bot hosting, no per-message API fees for the chat itself (your AI model may have its own costs if you use a cloud provider; local models are free).

**Q: Does it work on mobile?**
A: Yes — voice channels and slash commands work in the Discord mobile app; the agent runs on your computer/server regardless.

**Q: The watchdog says "authentication failed (401)".**
A: Wrong or reset bot token in `.env`. Reset it again in the Developer Portal and update both `~/.hermes/.env` and the watchdog `.env`.

**Q: The watchdog can't find my voice channel.**
A: Names must match exactly (case-insensitive). More robust: set `WATCH_VOICE_CHANNEL_ID` instead — right-click the channel → Copy ID.

## Security Checklist

- [ ] Bot token stored only in `.env` files / password manager — never in Git, chats or screenshots
- [ ] `DISCORD_ALLOWED_USERS` configured (bot is not open to everyone)
- [ ] `@everyone`/role pings disabled (`allow_mentions.everyone: false`, the default)
- [ ] Watchdog `.env` file permissions restricted (`chmod 600 .env`)
- [ ] Bot role limited to the channels it actually needs

## Publishing This Guide (SEO Notes)

If you publish this repository on GitHub or as a static site, use:

- **Repo/page title:** `Free Discord AI Voice Chat — Hermes Agent Setup Guide`
- **Description (~155 chars):** `Step-by-step guide to run a free AI voice bot in your own Discord server with the self-hosted Hermes Agent. Intents, permissions, /voice commands, watchdog script.`
- **Topics/tags:** `discord-bot`, `ai-assistant`, `voice-chat`, `self-hosted`, `hermes-agent`, `local-ai`, `python`, `setup-guide`

The headings and FAQ above are written to match common search queries ("discord voice bot free", "add ai to discord voice channel", "discord bot message content intent", "/voice join not working").

---

## Package Contents

```
hermes-discord-voice-guide/
├── README.md                          # This guide (SEO-optimized, English)
├── scripts/
│   ├── voice_watchdog.py              # Part 4: channel activity watchdog (stdlib only)
│   └── discord_voice_keepalive.py     # Optional: keep bot in voice channel (discord.py[voice])
└── examples/
    └── config-snippet.yaml            # Hermes config example (placeholders only)
```

## Credits & Links

- Hermes Agent documentation: https://hermes-agent.nousresearch.com/docs (see *Discord Setup* and *Use Voice Mode with Hermes*)
- Discord Developer Portal: https://discord.com/developers/applications
- Watchdog script: [`scripts/voice_watchdog.py`](scripts/voice_watchdog.py) — Python stdlib only, MIT licensed
- Keepalive script: [`scripts/discord_voice_keepalive.py`](scripts/discord_voice_keepalive.py) — requires `discord.py[voice]`, MIT licensed

*This guide contains no personal or server-specific data — every ID and name is a placeholder you fill in yourself.*