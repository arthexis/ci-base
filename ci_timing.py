#!/usr/bin/env python3
"""Report observed GitHub Actions job/step durations from exported JSON only."""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any


def stamp(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("missing timestamp")
    date = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if date.tzinfo is None:
        raise ValueError("timestamp must carry timezone")
    return date


def seconds(start: datetime, end: datetime) -> float:
    if end < start:
        raise ValueError("completion precedes start")
    return round((end - start).total_seconds(), 3)


def job_records(data: Any) -> list[dict]:
    """Accept a REST jobs result or paginated --slurp list of such results."""
    pages = data if isinstance(data, list) else [data]
    result: list[dict] = []
    ids = set()
    totals: set[int] = set()
    for page in pages:
        if not isinstance(page, dict) or not isinstance(page.get("jobs"), list):
            raise ValueError("expected REST jobs response(s)")
        if "total_count" in page:
            if type(page["total_count"]) is not int or page["total_count"] < 0:
                raise ValueError("invalid total_count")
            totals.add(page["total_count"])
        for job in page["jobs"]:
            if not isinstance(job, dict) or type(job.get("id")) is not int:
                raise ValueError("job ID missing")
            if job["id"] in ids:
                raise ValueError("duplicate job ID; use one run attempt")
            ids.add(job["id"])
            result.append(job)
    if totals and totals != {len(result)}:
        raise ValueError("incomplete or inconsistent job pagination")
    return result


def timing(data: Any) -> dict:
    rows, steps, outstanding = [], [], []
    intervals = []
    skipped = 0
    for job in job_records(data):
        name = job.get("name")
        if not isinstance(name, str):
            raise ValueError("job name missing")
        if job.get("conclusion") == "skipped":
            skipped += 1
            continue
        if job.get("status") != "completed" or not job.get("started_at") or not job.get("completed_at"):
            outstanding.append(name)
            continue
        start, end = stamp(job["started_at"]), stamp(job["completed_at"])
        duration = seconds(start, end)
        intervals.append((start, end))
        rows.append({"name": name, "id": job["id"], "seconds": duration,
                     "conclusion": job.get("conclusion")})
        for step in job.get("steps", []):
            if step.get("status") != "completed" or step.get("conclusion") == "skipped":
                continue
            if step.get("started_at") and step.get("completed_at"):
                steps.append({"job": name, "step": step["name"],
                              "seconds": seconds(stamp(step["started_at"]), stamp(step["completed_at"]))})
    wall = seconds(min(a for a, _ in intervals), max(b for _, b in intervals)) if intervals else 0
    busy = sum((b - a).total_seconds() for a, b in intervals)
    return {
        "complete": not outstanding and bool(intervals),
        "observed_job_span_seconds": wall,
        "runner_seconds": round(busy, 3),
        "average_parallel_jobs": round(busy / wall, 3) if wall else None,
        "skipped": skipped, "outstanding": outstanding,
        "jobs": sorted(rows, key=lambda x: (-x["seconds"], x["name"], x["id"])),
        "steps": sorted(steps, key=lambda x: (-x["seconds"], x["job"], x["step"])),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jobs_json", type=Path)
    args = parser.parse_args()
    try:
        report = timing(json.loads(args.jobs_json.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"Invalid jobs evidence: {exc}\n")
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
