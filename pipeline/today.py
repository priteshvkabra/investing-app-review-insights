"""One-time preview: the normal process, for the seven days that end on 31 December 2026 instead of the last full week."""
import sys
from datetime import datetime, timedelta

from pipeline import metrics, run

END = datetime(2027, 1, 1, tzinfo=metrics.IST)
metrics.last_full_week = lambda now: (END - timedelta(days=7), END)
if __name__ == "__main__":
    sys.argv = ["run"]
    sys.exit(run.main())
