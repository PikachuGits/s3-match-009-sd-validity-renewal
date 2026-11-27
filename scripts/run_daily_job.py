"""每日任务入口：供 cron / 调度器调用（数据库租约保证多实例部署下只有一个实例生效）。

用法：
    DATABASE_URL=postgresql+psycopg://... .venv/bin/python scripts/run_daily_job.py

建议 crontab（每日 02:00）：
    0 2 * * * cd /path/to/repo && DATABASE_URL=... .venv/bin/python scripts/run_daily_job.py
"""

from __future__ import annotations

import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app.clock import SystemClock  # noqa: E402
from app.db import make_engine, make_session_factory  # noqa: E402
from app.tasks.validity_job import run_validity_job  # noqa: E402


def main() -> int:
    engine = make_engine()
    factory = make_session_factory(engine)
    result = run_validity_job(engine, factory, now=SystemClock().now())
    if result is None:
        print("skipped: another instance holds the lease")
        return 0
    print(
        f"done: reminded={result.reminded_count} "
        f"closed={result.closed_count} stale={result.stale_count} run_id={result.run_id}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())