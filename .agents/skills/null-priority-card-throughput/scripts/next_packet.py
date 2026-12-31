"""Instant packet selector from p2-clusters-ranked.json (read-only).

Offloads repeated manual triage per wave:
  - Filters out every oracle_id already in m28-ledger.jsonl
  - Filters by mat0/mat1, min cluster size, or substring pattern
  - Checks existing references in tests/*.py via git grep (avoids wasting waves
    on cards that already have tests!)
  - Emits ready-to-dispatch JSON packets (2-5 cards per shared-owner cluster)

Usage:
    python next_packet.py [--count 5] [--mat 0] [--min-size 2] [--pattern enter] [--json]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

DEFAULT_CLUSTERS = Path(r"F:\NullPriority-development\pr617-integration-evidence\gemini-617-next\m28-recensus\p2-clusters-ranked.json")
DEFAULT_LEDGER = Path(r"F:\NullPriority-development\pr617-integration-evidence\gemini-617-next\m28-ledger.jsonl")
DEFAULT_WT = Path(r"F:\NullPriority-development\worktrees\gemini-617-m28")
DEFAULT_CLAIMS = Path(r"F:\NullPriority-development\shared-development\claims.json")


def load_accepted_oids(ledger_path: Path) -> set[str]:
    oids: set[str] = set()
    if not ledger_path.is_file():
        return oids
    for line in ledger_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
            if row.get("oracle_id"):
                oids.add(str(row["oracle_id"]))
        except Exception:
            continue
    return oids


def load_claimed_tokens(claims_path: Path) -> set[str]:
    tokens: set[str] = set()
    if not claims_path.is_file():
        return tokens
    try:
        data = json.loads(claims_path.read_text(encoding="utf-8", errors="replace"))
        claims = data.get("claims", data) if isinstance(data, dict) else data
        if isinstance(claims, dict):
            tokens.update(str(k) for k in claims.keys())
            for v in claims.values():
                if isinstance(v, dict):
                    for fld in ("oracle_id", "path", "target"):
                        if v.get(fld):
                            tokens.add(str(v[fld]))
        elif isinstance(claims, list):
            for v in claims:
                if isinstance(v, dict):
                    for fld in ("oracle_id", "path", "target", "id"):
                        if v.get(fld):
                            tokens.add(str(v[fld]))
    except Exception:
        pass
    return tokens


def load_p2_stub_names(repo: Path) -> set[str]:
    """Load card_name entries declared in quorune/compiler/p2_wire_specs/*.json."""
    names: set[str] = set()
    sd = repo / "quorune" / "compiler" / "p2_wire_specs"
    if not sd.is_dir():
        return names
    for p in sd.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8", errors="replace"))
            for h in data.get("handlers", []):
                if isinstance(h, dict):
                    cn = h.get("card_name") or h.get("name")
                    if cn:
                        names.add(str(cn))
        except Exception:
            continue
    return names


def load_tests_index(repo: Path) -> list[tuple[str, str]]:
    """Read tests/test_*.py once into memory so packet lookups take <1s total."""
    out: list[tuple[str, str]] = []
    td = repo / "tests"
    if not td.is_dir():
        return out
    for p in td.glob("test_*.py"):
        try:
            out.append((p.name, p.read_text(encoding="utf-8", errors="replace")))
        except Exception:
            continue
    return out


def test_ref_count(tests_index: list[tuple[str, str]], card_name: str) -> int:
    return sum(1 for _, txt in tests_index if card_name in txt)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Pick ready-to-dispatch P2 residual packets.")
    ap.add_argument("--clusters", type=Path, default=DEFAULT_CLUSTERS)
    ap.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    ap.add_argument("--wt", type=Path, default=DEFAULT_WT)
    ap.add_argument("--claims", type=Path, default=DEFAULT_CLAIMS)
    ap.add_argument("--count", type=int, default=5, help="Max packets to emit")
    ap.add_argument("--packet-size", type=int, default=5, help="Max cards per packet")
    ap.add_argument("--mat", choices=("0", "1", "any"), default="any")
    ap.add_argument("--min-size", type=int, default=2)
    ap.add_argument("--pattern", default="", help="Case-insensitive substring filter on cluster pattern")
    ap.add_argument("--max-test-refs", type=int, default=999, help="Skip cards already referenced in >N test files (use 0 for completely unmentioned cards)")
    stub_grp = ap.add_mutually_exclusive_group()
    stub_grp.add_argument("--exclude-p2-stubs", action="store_true", help="Exclude Stage-A p2_wire_specs/*.json stub cards")
    stub_grp.add_argument("--only-p2-stubs", action="store_true", help="Include ONLY Stage-A p2_wire_specs/*.json stub cards")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    accepted = load_accepted_oids(args.ledger)
    claimed = load_claimed_tokens(args.claims)
    stub_names = load_p2_stub_names(args.wt)
    tests_index = load_tests_index(args.wt)
    raw = json.loads(args.clusters.read_text(encoding="utf-8", errors="replace"))
    clusters = raw.get("clusters", []) if isinstance(raw, dict) else raw

    packets: list[dict] = []
    pat_lc = args.pattern.lower()
    skipped_stubs = 0

    for cl in clusters:
        pat = str(cl.get("pattern", ""))
        if args.mat != "any" and not pat.startswith(f"mat{args.mat}:"):
            continue
        if pat_lc and pat_lc not in pat.lower():
            continue
        eligible: list[dict] = []
        for card in cl.get("cards", []):
            oid = str(card.get("oracle_id", ""))
            name = str(card.get("name", ""))
            if not oid or oid in accepted or oid in claimed or name in claimed:
                continue
            is_stub = name in stub_names
            if args.exclude_p2_stubs and is_stub:
                skipped_stubs += 1
                continue
            if args.only_p2_stubs and not is_stub:
                continue
            refs = test_ref_count(tests_index, name)
            if refs > args.max_test_refs:
                continue
            eligible.append({"oracle_id": oid, "name": name, "test_refs": refs, "p2_stub": is_stub})
            if len(eligible) >= args.packet_size:
                break
        if len(eligible) >= args.min_size:
            packets.append({"pattern": pat, "cluster_total": cl.get("count", len(cl.get("cards", []))), "cards": eligible})
            if len(packets) >= args.count:
                break

    if args.json:
        print(json.dumps({"accepted_excluded": len(accepted), "p2_stub_names": len(stub_names), "skipped_stubs": skipped_stubs, "packets": packets}, indent=2))
    else:
        mode = "non-stub" if args.exclude_p2_stubs else ("stubs-only" if args.only_p2_stubs else "all")
        print(f"NEXT_PACKETS: count={len(packets)} mode={mode} accepted_excluded={len(accepted)} stubs_known={len(stub_names)} skipped_stubs={skipped_stubs} mat={args.mat} min_size={args.min_size}")
        for i, pk in enumerate(packets, 1):
            names = ", ".join(f"{c['name']}(refs={c['test_refs']}{',stub' if c['p2_stub'] else ''})" for c in pk["cards"])
            print(f"  {i}. [{len(pk['cards'])}/{pk['cluster_total']}] {pk['pattern'][:78]}")
            print(f"     cards: {names}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
