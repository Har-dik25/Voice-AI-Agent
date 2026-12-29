"""Local repair dispatch simulator. No outbound telephone integration."""

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
WINDOWS = ("08:00-10:00", "10:00-12:00", "12:00-14:00", "14:00-16:00")
MENU = "Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule."


def tomorrow():
    return (datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)).isoformat()
