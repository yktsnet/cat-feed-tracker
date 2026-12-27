"""
cat-feed-tracker / server/app/config.py
Loads config/cats.yaml at startup and exposes the list of cat profiles.
Startup fails with an error if the file does not exist (there are no defaults).
The environment variables TIMEZONE / NOTIFY_SLOTS are also managed here.
"""

import os
from pathlib import Path
from zoneinfo import ZoneInfo
import yaml

# server/app/config.py -> server/app/ -> server/ -> project root
_CONFIG_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "cats.yaml"


def _load_cats() -> list[dict]:
    if not _CONFIG_PATH.exists():
        raise FileNotFoundError(
            f"cats.yaml not found: {_CONFIG_PATH}\n"
            "Create config/cats.yaml in the project root."
        )
    with _CONFIG_PATH.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    cats = data.get("cats", [])
    if not cats:
        raise ValueError("The cats list in cats.yaml is empty.")
    return cats


def _parse_notify_slots(raw: str) -> list[tuple[int, int]]:
    """'11:00,16:00,21:00' → [(11, 0), (16, 0), (21, 0)]"""
    result = []
    for s in raw.split(","):
        h, m = s.strip().split(":")
        result.append((int(h), int(m)))
    return result


def get_tz() -> ZoneInfo:
    """Return the ZoneInfo from the TIMEZONE environment variable (default: Asia/Tokyo)"""
    return ZoneInfo(os.getenv("TIMEZONE", "Asia/Tokyo"))


CAT_PROFILES: list[dict] = _load_cats()
TZ_NAME: str = os.getenv("TIMEZONE", "Asia/Tokyo")
NOTIFY_SLOTS: list[tuple[int, int]] = _parse_notify_slots(
    os.getenv("NOTIFY_SLOTS", "11:00,16:00,21:00")
)
