# CLAUDE.md

## Commands

- Test: `cd server && PYTHONPATH=. pytest` (mocked, no external DB needed)
- Syntax check: `python -m py_compile server/app/main.py` (per changed file)
- Dependencies: entering `nix-shell` automatically creates the venv and runs pip install. **Do not run `pip install` directly** (pip / ensurepip outside `nix-shell` is prohibited)
- Running the tests: `nix-shell --run "cd server && PYTHONPATH=. pytest"`

## Architecture essentials

- A Pico W (MicroPython) detects the reed switch of the feeding shelf opening and closing, and sends `POST /api/events` to the FastAPI server.
- The server records to PostgreSQL, and APScheduler sends a summary notification to LINE 3 times a day (JST 11:00 / 16:00 / 21:00).
- Feeding history, weight records and setting changes are operated interactively through the LINE Webhook.
- The DB uses raw SQL with psycopg2 (no ORM). Migrations are raw SQL in `server/migrations/`, applied by hand.

## Conventions

- Pass SQL parameters with `%s` placeholders.
- Server tests mock `get_conn` and do not depend on an external DB.
- `pico/main.py` uses MicroPython-specific modules (`machine`, `network`, etc.), so it does not run on standard Python. Put connection information in `pico/secrets.py` (ignored).

### Known hardcoding (to be externalized for OSS)

- Cat names and emoji: `CAT_NAMES`, `CAT_EMOJI` in `webhook.py`
- Time zone: `JST = timedelta(hours=9)` is scattered over `webhook.py` and `notify.py`
- Notification times: the cron times in `main.py` (UTC 2,7,12), and `SLOT_LABELS` / the slot boundaries in `notify.py`

## Guarantees

What the server's HTTP API (`GET /healthz`, `POST /api/events`, `POST /api/webhook/line`) and the body of the notifications delivered to LINE promise is written as `# Guarantee: <one English sentence>` right before the test that holds it. The notification body is included even where the test calls the function directly, because it reaches the user as is. The DB schema, SQL, the implementation on the Pico W side, how things look on the LINE screen, operations checked by hand, and syntax checks are not guarantees.

- Before adding, changing or removing a guarantee, put the English sentence and its Japanese translation in the issue's 保証 section and get the user's approval
- After editing the comments, regenerate `docs/guarantees.md` with `python3 .claude/scripts/guarantees.py list --write`. Do not edit it by hand
- Before committing, run `python3 .claude/scripts/guarantees.py changed` and ask the user about any guarantee it reports that was not approved

## 検証手段

- `nix-shell --run "cd server && PYTHONPATH=. pytest"`
- `python -m py_compile` on the changed `.py`
- When changing `pico/`, check MicroPython syntax compatibility by eye (it cannot be imported on standard Python)
