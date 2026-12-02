"""Global settings for synthetic dataset generation."""
from datetime import date, timedelta
from pathlib import Path

from copilot.config import COMPANY_NAME  # noqa: F401  (single source of truth for the customer name)

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "copilot.db"
CSV_DIR = DATA_DIR / "csv"
DOCS_DIR = DATA_DIR / "documents"

SEED = 42

# "Today" for the dataset. The PKG-204 scenario (last PM 18 days ago, rising
# temperature trend, overdue calibration) is anchored to this date. Re-run the
# generator with --ref-date to move the whole dataset forward before a demo.
REF_DATE = date.today()
HISTORY_YEARS = 3


def history_start(ref: date) -> date:
    return ref - timedelta(days=365 * HISTORY_YEARS)
