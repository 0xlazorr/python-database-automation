#!/usr/bin/env python3
"""generate_report.py - Automated Analytical Enrolment Report Generator.

Executes aggregated queries against the v_department_summary view and
course enrolment metrics. Exports results into a dated CSV file,
measures query execution time in milliseconds, and logs the outcome.
"""

from __future__ import annotations

import os
import sys
import time
import csv
import tempfile
from datetime import datetime
from pathlib import Path

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (
    get_db_connection,
    setup_logger,
    DB_PATH,
    REPORTS_DIR
)

logger = setup_logger("generate_report")


_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_csv_cell(value):
    """Neutralizes spreadsheet formula injection in exported CSV strings."""
    if isinstance(value, str) and value.startswith(_FORMULA_PREFIXES):
        return f"'{value}"
    return value


def generate_enrolment_report(db_path: str = None, reports_dir: Path = None) -> tuple[Path, int, float]:
    """Generates a dated CSV report summarizing departmental student counts.
    
    Returns:
        (report_file_path, department_count, execution_time_ms)
    """
    path = db_path or DB_PATH
    out_dir = reports_dir or REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    # Auto-initialize database if not yet present
    if not Path(path).exists():
        from common import init_database
        conn = init_database(path)
    else:
        conn = get_db_connection(path)

    try:
        # Measure execution time of reporting query
        start_time = time.perf_counter()

        query = """
        SELECT department_id,
               department_name,
               total_students
        FROM v_department_summary
        ORDER BY department_id ASC;
        """
        cursor = conn.cursor()
        cursor.execute(query)
        rows = cursor.fetchall()

        execution_time_ms = (time.perf_counter() - start_time) * 1000.0
    finally:
        conn.close()

    today_str = datetime.now().strftime("%Y%m%d")
    report_filename = f"enrolment_summary_{today_str}.csv"
    report_file_path = out_dir / report_filename

    tmp_fd, tmp_name = tempfile.mkstemp(prefix=".enrolment_summary_", suffix=".csv.tmp", dir=str(out_dir))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(tmp_fd, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["department_id", "department_name", "total_students"])
            for r in rows:
                writer.writerow([
                    _sanitize_csv_cell(r["department_id"]),
                    _sanitize_csv_cell(r["department_name"]),
                    _sanitize_csv_cell(r["total_students"]),
                ])
        os.replace(tmp_path, report_file_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    dept_count = len(rows)
    rel_path = f"reports/{report_filename}"

    logger.info(f"report={rel_path} departments={dept_count} run_time={execution_time_ms:.2f}ms")

    print(f"Report written : {rel_path}")
    print(f"Departments    : {dept_count} | Run time: {execution_time_ms:.2f} ms")

    return report_file_path, dept_count, execution_time_ms


if __name__ == "__main__":
    generate_enrolment_report()
