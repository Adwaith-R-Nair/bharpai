"""Write the made-up probe logs for the sample buyer.

These logs are NOT measurements. Nobody ran these checks. They exist so the
public page can show what the agent does when a buyer supplies logs:

  vercel.csv      one run of failed checks inside a window Vercel flagged on
                  20 December 2026, and one run outside any flagged window,
                  which must not count.
  cloudflare.csv  every check passes, all month. Cloudflare flagged many
                  regional incidents; a buyer who was not affected has no claim.

Every other fact on the page (incidents, SLA sentences, deadlines) is real and
read live. Run from the repository root:

    python3 tenants/make_sample_logs.py
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent / "sample-logs"
START = datetime(2026, 12, 1, tzinfo=timezone.utc)
UNTIL = datetime(2026, 12, 30, 8, 0, tzinfo=timezone.utc)   # when this file was last run
STEP = timedelta(minutes=5)

HEADER = """# SAMPLE DATA. Written by tenants/make_sample_logs.py. Not a measurement.
# Nobody ran these checks. Format: time,target,ok|fail
"""


def stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def write(name: str, target: str, failing: list[tuple[datetime, datetime]]) -> None:
    lines = [HEADER.rstrip("\n")]
    moment = START
    while moment < UNTIL:
        failed = any(start <= moment < end for start, end in failing)
        lines.append(f"{stamp(moment)},{target},{'fail' if failed else 'ok'}")
        moment += STEP
    (HERE / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(name, len(lines) - 2, "checks,", sum(1 for line in lines if line.endswith(",fail")), "failed")


def utc(day: int, hour: int, minute: int) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


if __name__ == "__main__":
    HERE.mkdir(exist_ok=True)
    write("vercel.csv", "https://shop.example/health", [
        (utc(3, 4, 10), utc(3, 4, 20)),      # outside any window Vercel flagged
        (utc(20, 20, 25), utc(20, 20, 50)),  # inside the incident Vercel flagged that evening
    ])
    write("cloudflare.csv", "https://api.example/health", [])
