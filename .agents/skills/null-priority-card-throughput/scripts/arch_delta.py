"""Distilled summary & delta view for validate_architecture.py JSON logs.

Replaces dumping 10 KB UTF-16 JSON logs into LLM context on every check.

Usage:
    python arch_delta.py <current.log> [--prev <previous.log>]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def load_json_auto(p: Path) -> dict:
    b = p.read_bytes()
    if b.startswith((b"\xff\xfe", b"\xfe\xff")):
        txt = b.decode("utf-16", errors="replace")
    elif b.startswith(b"\xef\xbb\xbf"):
        txt = b.decode("utf-8-sig", errors="replace")
    else:
        txt = b.decode("utf-8", errors="replace")
    return json.loads(txt)


def guard_counts(doc: dict) -> dict[str, int]:
    out: dict[str, int] = {}
    for f in doc.get("failures", []):
        g = str(f.get("guard"))
        ev = f.get("evidence")
        out[g] = len(ev) if isinstance(ev, (list, dict)) else 1
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Summarize and diff validate_architecture.py JSON logs.")
    ap.add_argument("current", type=Path)
    ap.add_argument("--prev", type=Path, default=None)
    ap.add_argument("--top", type=int, default=6)
    args = ap.parse_args(argv)

    cur = load_json_auto(args.current)
    cur_g = guard_counts(cur)
    prev = load_json_auto(args.prev) if (args.prev and args.prev.is_file()) else None
    prev_g = guard_counts(prev) if prev else {}

    print(f"ARCH: commit={str(cur.get('evaluated_commit',''))[:9]} status={cur.get('status')} guards_failing={len(cur_g)}")
    for f in cur.get("failures", []):
        g = str(f.get("guard"))
        n = cur_g[g]
        delta_s = ""
        if prev is not None:
            d = n - prev_g.get(g, 0)
            delta_s = f" ({d:+d} vs prev)"
        print(f"  [{g}] count={n}{delta_s}")
        ev = f.get("evidence")
        if isinstance(ev, list):
            for item in ev[: args.top]:
                print(f"    - {item}")
        elif isinstance(ev, dict):
            for k, v in list(ev.items())[: args.top]:
                print(f"    - {k}: {v}")

    print("  METRICS:")
    metrics = cur.get("metrics", {})
    for key in (
        "prohibited_identity_dispatch_count",
        "prohibited_runtime_oracle_text_accesses",
        "unowned_direct_game_state_writes",
        "direct_game_state_writes",
        "engine_logical_lines",
    ):
        if key in metrics:
            m = metrics[key]
            print(f"    {key}: cur={m.get('current')} base={m.get('baseline')} delta={m.get('delta'):+d}")
    return 0 if cur.get("status") == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
