[🇬🇧 English](README.md) | [🇯🇵 日本語](README.ja.md)

# cat-feed-tracker

[![CI](https://github.com/yktsnet/cat-feed-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/yktsnet/cat-feed-tracker/actions/workflows/ci.yml)

An IoT system that detects open/close events of a feeding shelf via a reed switch on a Pico W and delivers LINE notifications to family members.

```mermaid
flowchart TD
    Cat(["🐱 Feeding Shelf"]) == "Opens" ==> Switch["🔌 Reed Switch"]
    
    subgraph Pico["Pico W"]
        Switch --> Logic["🧠 MicroPython"]
    end

    subgraph Server["VPS (Hetzner)"]
        API["🌐 FastAPI"] --> DB[("🗄️ PostgreSQL 16")]
    end
    
    subgraph LINE["LINE Messaging API"]
        Webhook["📥 Webhook"]
        Push["📤 Broadcast / Reply"]
    end

    Logic -. "HTTPS POST" .-> API
    API -. "Summary / Alert" .-> Push
    Webhook -. "User Command" .-> API
```


## Quick start

Docker Compose starts the whole environment, including PostgreSQL, with one command.

### Prerequisites

- **Hardware**: Raspberry Pi Pico W, reed switch, magnet
- **External services**: LINE Developers account (Messaging API channel)
- **Runtime**: Docker Compose (for production, a domain capable of HTTPS termination)

### Setup

```bash
git clone https://github.com/yktsnet/cat-feed-tracker.git
cd cat-feed-tracker

# Create the environment file and fill in the LINE tokens
cp .env.example .env
# Replace LINE_CHANNEL_SECRET and LINE_CHANNEL_ACCESS_TOKEN with actual values

# Edit to match your cats if needed
# vi config/cats.yaml

# Start the server (includes DB initialization on first run)
docker compose up -d
```

Once it is up, register the Pico W's DEVICE_TOKEN in the DB:

```bash
docker compose exec db psql -U cat_feed -d cat_feed \
  -c "INSERT INTO devices (device_key, name) VALUES ('your-device-token', 'shelf-1');"
```

- API Documentation (Swagger UI): http://localhost:8001/docs

---

## Overview

This tool records each open/close of a reed switch on the feeding shelf door as a "feeding event" and sends a digest to LINE, the chat the family already uses, so everyone naturally knows who fed the cats and when. It sends three summaries a day instead of notifying on every event, which avoids notification fatigue and still catches overfeeding.

## Key features

- **Automatic Event Detection**: Detects open/close events from the reed switch (200ms debounce, 30-second cooldown).
- **Scheduled Summary Notifications**: Sends a LINE broadcast with feeding records grouped by time slot, 3 times daily (JST 11:00 / 16:00 / 21:00).
- **Over-Limit Alert**: Sends a warning, at most once a day, when the day's feeding count exceeds the configured limit.
- **Weight Management**: Records per-cat weight from LINE and displays it alongside feeding history and average feeding counts.
- **LINE Rich Menu**: One-tap access from LINE to "Today's records", "Feeding Average", "Weight", and "Settings".

## Architecture

```
[Pico W]
  Reed switch on GP14 (PULL_UP)
  CLOSED→OPEN edge detection + 200ms debounce + 30-second cooldown
  → HTTPS POST /api/events (Bearer token auth)

[VPS (NixOS / systemd etc.)]
  Nginx (reverse proxy, HTTPS termination via Cloudflare)
  FastAPI (:8001)
  └── PostgreSQL 16 (persistence)

[LINE Messaging API]
  Scheduled notifications (11:00 / 16:00 / 21:00 JST)
  Rich menu integration: Today's records / Average / Weight / Settings
```

## Tech stack

| Layer | Technology | Reason |
|---|---|---|
| **Device** | Raspberry Pi Pico W (MicroPython) | Cheap, and enough to read a reed switch. With built-in Wi-Fi, one board also does the HTTPS sending. |
| **Backend** | FastAPI (Python 3.11+) | Lightweight API with auto-generated OpenAPI docs. Hosts APScheduler for scheduled notifications. |
| **Database** | PostgreSQL 16 | Accessed with raw SQL through psycopg2. Leaving out an ORM keeps the design simple. |
| **Notification** | LINE Messaging API | Broadcasts to a channel the family already uses. The rich menu adds interactive operation. |
| **Infra** | Docker Compose / Nginx / Cloudflare | One command starts everything, including the DB. Cloudflare terminates HTTPS. |

## Design decisions

- **Raw SQL via psycopg2, no ORM**: The schema is small and applying migrations by hand is enough, so we don't pay for an abstraction layer.
- **Scheduled digests instead of per-event notifications**: A notification on every open/close is noisy, so there are only three time-slot digests a day, plus an immediate alert, at most once a day, on overfeeding.
- **Externalized configuration for cat names, notification times, etc.**: Values that differ between households are kept out of the code: cat names in `config/cats.yaml`, and the time zone and notification times in the `TIMEZONE` and `NOTIFY_SLOTS` environment variables.

## Scope

**Focus:**
- Detecting and recording when the feeding shelf opens and closes, sending LINE notifications about it, and managing weights
- Day-to-day sharing of who has fed the cats within a small family

**Out of Scope:**
- Measuring the actual amount of food (it only counts openings and closings)
- Recording images or video, for example with a camera
- Multi-tenant operation across multiple households

The behaviors this project guarantees, and the tests that protect them, are listed in [Guarantees](docs/guarantees.md), which is generated from the `Guarantee:` comments right before the tests.

## Development

Steps for developing and running locally without Docker.

### 1. Clone and set environment variables

```bash
git clone https://github.com/yktsnet/cat-feed-tracker.git
cd cat-feed-tracker

cp .env.example .env
# Fill in PostgreSQL connection info, DEVICE_TOKEN, and LINE settings in the server-side .env

cp pico/secrets.py.example pico/secrets.py
# Fill in Wi-Fi info, SERVER_URL, and DEVICE_TOKEN in the Pico W-side secrets.py
```

### 2. Set up the database

```bash
# Create role and database
sudo -u postgres psql -c "CREATE ROLE cat_feed_tracker LOGIN PASSWORD 'your_db_password';"
createdb -O cat_feed_tracker cat_feed_tracker

# Apply schema
psql cat_feed_tracker < server/migrations/001_initial.sql
psql cat_feed_tracker < server/migrations/002_m2.sql
psql cat_feed_tracker < server/migrations/003_weight.sql

# Register the device (use the same token as on the Pico W)
psql cat_feed_tracker -c "
  INSERT INTO devices (device_key, name) VALUES ('your-token', 'shelf-1');
"
```

### 3. Start the development server

```bash
cd server
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

After you start the server, the auto-generated Swagger UI (`http://localhost:8001/docs`) shows the API endpoints in detail.

### 4. Wire and flash the Pico W

- **Wiring**: Connect the reed switch between GP14 and GND.
- **Flashing**: Use [mpremote](https://docs.micropython.org/en/latest/reference/mpremote.html) to write the program.

```bash
mpremote connect /dev/ttyACM0 fs cp pico/secrets.py :secrets.py
mpremote connect /dev/ttyACM0 fs cp pico/main.py :main.py + reset
```

## Documentation

See these documents for configuration details and production operation.

- **[Production deployment guide](./docs/deploy.md)** (systemd, Nginx, connectivity checks, etc.)
- **[LINE rich menu and Webhook integration spec](./docs/rich_menu.md)** (rich menu setup, interactive command flow, sample data)

## How this was built

Development follows an issue-driven workflow that separates design (interactive AI), implementation (autonomous AI), and verification (human merge). An AI agent implements each change starting from an issue file, and dangerous operations are blocked by configuration rather than by convention. The workflow lives in [sdlc-kit](https://github.com/yktsnet/sdlc-kit), the hooks and settings that stop dangerous operations are in [dotfiles-public](https://github.com/yktsnet/dotfiles-public), and this repository's issues and PRs record the process.

## License

MIT
