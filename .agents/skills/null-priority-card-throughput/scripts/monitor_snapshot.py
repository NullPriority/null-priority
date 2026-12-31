"""One-command read-only P2 throughput & health monitor snapshot.

Replaces the 130-line inline Python heredoc previously regenerated every 15m.

Usage:
    python monitor_snapshot.py [--since <prev_head_sha>] [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRATCH_DIR = Path(__file__).resolve().parent
LINT_SCRIPT = SCRATCH_DIR / "lint_card_test.py"

DEFAULT_LEDGER = Path(r"F:\NullPriority-development\pr617-integration-evidence\gemini-617-next\m28-ledger.jsonl")
DEFAULT_WT = Path(r"F:\NullPriority-development\worktrees\gemini-617-m28")
DEFAULT_CODEX = Path(r"C:\Users\josht\SpannerCG\NullPriority-616")
DEFAULT_CHECK_DIRS = [
    Path(r"F:\NullPriority-development\pr617-integration-evidence\checks"),
    Path(r"F:\NullPriority-development\pr617-integration-evidence\gemini-617-next\checks"),
]


def read_text_auto(p: Path) -> str:
    b = p.read_bytes()
    return b.decode("utf-16" if b.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8", errors="replace")


def run_git(cwd: Path, *args: str, strip: bool = True) -> str:
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=15)
        if r.returncode != 0:
            return f"ERR:{r.returncode}:{r.stderr.strip()}"
        return r.stdout.strip() if strip else r.stdout
    except Exception as exc:
        return f"EXC:{exc}"


def collect_ledger(path: Path, now: datetime) -> dict:
    unique_all, unique_ts, recent_rows = set(), {}, []
    bad_rows = total_rows = 0
    if path.is_file():
        for line in read_text_auto(path).splitlines():
            line = line.strip()
            if not line:
                continue
            total_rows += 1
            try:
                row = json.loads(line)
            except Exception:
                bad_rows += 1
                continue
            oid = row.get("oracle_id") or row.get("id") or row.get("card_id") or row.get("card")
            if not oid:
                continue
            ts_str = row.get("accepted_at") or row.get("timestamp") or row.get("ts")
            dt = None
            if ts_str:
                try:
                    dt = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                except Exception:
                    dt = None
            unique_all.add(oid)
            if dt is not None:
                if oid not in unique_ts or dt > unique_ts[oid]:
                    unique_ts[oid] = dt
                if 0 <= (now - dt).total_seconds() <= 3600:
                    recent_rows.append((dt, row.get("name") or oid))
    recent_rows.sort()
    last_60m = sum(1 for dt in unique_ts.values() if 0 <= (now - dt).total_seconds() <= 3600)
    last_30m = sum(1 for dt in unique_ts.values() if 0 <= (now - dt).total_seconds() <= 1800)
    last_15m = sum(1 for dt in unique_ts.values() if 0 <= (now - dt).total_seconds() <= 900)
    latest_dt = max(unique_ts.values()) if unique_ts else None
    return {
        "rows": total_rows,
        "bad": bad_rows,
        "unique": len(unique_all),
        "last_60m": last_60m,
        "last_30m": last_30m,
        "last_15m": last_15m,
        "last_15mx4": last_15m * 4,
        "delta_pace": last_15m * 4 - last_60m,
        "latest_local": latest_dt.astimezone().strftime("%H:%M:%S") if latest_dt else None,
        "age_min": round((now - latest_dt).total_seconds() / 60, 1) if latest_dt else None,
        "tail": [f"{dt.astimezone().strftime('%H:%M:%S')} | {name}" for dt, name in recent_rows[-12:]],
    }


def collect_sys() -> dict:
    ps = r"""
$os = Get-CimInstance Win32_OperatingSystem
$cpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
$py = Get-Process python*,py* -ErrorAction SilentlyContinue
$pyCount = @($py).Count
$pyMB = [math]::Round((($py | Measure-Object -Property WorkingSet64 -Sum).Sum) / 1MB, 1)
$freeGiB = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
$totalGiB = [math]::Round($os.TotalVisibleMemorySize / 1MB, 2)
Write-Output "$freeGiB|$totalGiB|$cpu|$pyCount|$pyMB"
"""
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=20)
    parts = r.stdout.strip().split("|")
    if len(parts) == 5:
        return {"free_gib": float(parts[0]), "total_gib": float(parts[1]), "cpu_pct": float(parts[2]), "py_procs": int(parts[3]), "py_mb": float(parts[4])}
    return {"error": r.stderr.strip() or r.stdout.strip()}


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    ap.add_argument("--wt", type=Path, default=DEFAULT_WT)
    ap.add_argument("--codex", type=Path, default=DEFAULT_CODEX)
    ap.add_argument("--since", default=None, help="Prior HEAD sha for quorune/ red-flag diff")
    ap.add_argument("--top-logs", type=int, default=14)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    ledger = collect_ledger(args.ledger, now)

    head = run_git(args.wt, "rev-parse", "--short", "HEAD")
    branch = run_git(args.wt, "rev-parse", "--abbrev-ref", "HEAD")
    status_lines = [l for l in run_git(args.wt, "status", "--porcelain", strip=False).splitlines() if l.strip()]
    dirty_top: dict[str, int] = {}
    dirty_tests: list[str] = []
    for l in status_lines:
        path_part = l[3:].strip().split(" -> ")[-1].strip('"')
        top = path_part.split("/")[0] if "/" in path_part else path_part
        dirty_top[top] = dirty_top.get(top, 0) + 1
        if path_part.startswith("tests/") and path_part.endswith(".py"):
            fp = args.wt / path_part
            if fp.is_file():
                dirty_tests.append(str(fp))

    commits = run_git(args.wt, "log", "-n", "6", "--pretty=format:%h %ai %s").splitlines()
    m28_py = sum(1 for p in args.wt.rglob("*_m28.py") if ".git" not in p.parts)

    redflags = {"checked": False}
    if args.since and args.since != head and not head.startswith("ERR:"):
        qd = run_git(args.wt, "diff", "--unified=0", f"{args.since}..HEAD", "--", "quorune/")
        added = [l[1:] for l in qd.splitlines() if l.startswith("+") and not l.startswith("+++")]
        redflags = {
            "checked": True,
            "range": f"{args.since}..HEAD",
            "added": len(added),
            "oracle_id": sum(1 for l in added if "oracle_id" in l.lower()),
            "wave_slice": sum(1 for l in added if re.search(r"\b(wave|slice)_?\d+", l, re.I)),
            "name_eq": sum(1 for l in added if re.search(r"\b(name|card_name)\s*==\s*['\"]", l)),
        }

    codex = {}
    if args.codex.is_dir():
        codex = {
            "head": run_git(args.codex, "rev-parse", "--short", "HEAD"),
            "dirty": len([l for l in run_git(args.codex, "status", "--porcelain", strip=False).splitlines() if l.strip()]),
            "top_commit": run_git(args.codex, "log", "-n", "1", "--pretty=format:%h %ai %s"),
        }

    sys_info = collect_sys()

    logs = []
    for d in DEFAULT_CHECK_DIRS:
        if d.is_dir():
            for p in d.rglob("*"):
                if p.is_file() and p.suffix.lower() in (".log", ".txt"):
                    st = p.stat()
                    logs.append((st.st_mtime, p, st.st_size))
    logs.sort(reverse=True)
    latest_logs = []
    for mt, p, sz in logs[: args.top_logs]:
        tail = ""
        if sz < 2_500_000:
            lines_t = [l.strip() for l in read_text_auto(p).splitlines() if l.strip()]
            tail = " | ".join(lines_t[-2:])[-140:]
        latest_logs.append({
            "time": datetime.fromtimestamp(mt).strftime("%H:%M:%S"),
            "age_min": round((now.timestamp() - mt) / 60.0, 1),
            "path": f"{p.parent.name}/{p.name}",
            "tail": tail,
        })
    sc = next((
        {"time": datetime.fromtimestamp(mt).strftime("%H:%M:%S"), "age_min": round((now.timestamp() - mt) / 60.0, 1), "path": f"{p.parent.name}/{p.name}"}
        for mt, p, _ in logs
        if any(k in p.name.lower() for k in ("source-check", "validate-arch", "validate_arch"))
    ), None)

    lint_summary = {"checked": len(dirty_tests), "rc_max": 0, "issues": []}
    if LINT_SCRIPT.is_file() and dirty_tests:
        for i in range(0, len(dirty_tests), 40):
            lr = subprocess.run([sys.executable, str(LINT_SCRIPT), *dirty_tests[i : i + 40]], capture_output=True, text=True, timeout=30)
            lint_summary["rc_max"] = max(lint_summary["rc_max"], lr.returncode)
            if lr.returncode != 0:
                lint_summary["issues"].extend((lr.stdout + lr.stderr).strip().splitlines()[:10])

    data = {
        "now_local": now.astimezone().strftime("%Y-%m-%d %H:%M:%S"),
        "ledger": ledger,
        "git": {"branch": branch, "head": head, "dirty": len(status_lines), "dirty_top": sorted(dirty_top.items(), key=lambda x: -x[1]), "m28_named_py": m28_py, "commits": commits},
        "redflags": redflags,
        "codex": codex,
        "sys": sys_info,
        "latest_logs": latest_logs,
        "latest_source_check": sc,
        "lint_dirty": lint_summary,
    }
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(f"NOW={data['now_local']}")
        print(f"LEDGER: unique={ledger['unique']} 60m={ledger['last_60m']}/hr 15m={ledger['last_15m']} (15mx4={ledger['last_15mx4']}/hr, delta={ledger['delta_pace']:+d}/hr) latest={ledger['latest_local']} ({ledger['age_min']}m)")
        for r in ledger["tail"][-8:]:
            print(f"  {r}")
        print(f"GIT: branch={branch} head={head} dirty={len(status_lines)} {data['git']['dirty_top']} m28_py={m28_py}")
        for c in commits[:5]:
            print(f"  {c}")
        print(f"REDFLAGS: {redflags}")
        print(f"CODEX: {codex}")
        print(f"SYS: {sys_info}")
        print(f"LATEST_SOURCE_CHECK: {sc}")
        print("LATEST_LOGS:")
        for lg in latest_logs[:10]:
            print(f"  {lg['time']} ({lg['age_min']:4.1f}m) | {lg['path']} | {lg['tail']}")
        print(f"LINT_DIRTY: checked={lint_summary['checked']} rc_max={lint_summary['rc_max']} issues={len(lint_summary['issues'])}")
        for iss in lint_summary["issues"][:8]:
            print(f"  {iss}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
