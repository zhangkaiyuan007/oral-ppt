"""otk — oral talks kit: harvest, index and search top-venue oral decks."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DECKS = DATA / "decks"
CACHE = DATA / "cache"
DB_PATH = DATA / "oral.db"
