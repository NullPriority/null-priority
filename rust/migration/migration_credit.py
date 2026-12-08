"""Count reviewed Rust-owned baseline regions without counting candidates or overlaps."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from migration_inventory import git


def counts(repo, inventory, claims):
    head = inventory["source_commit"]
    if claims["source_commit"] != head:
        raise ValueError("Claims must use the same fixed baseline as the inventory")
    tree = git(repo, "rev-parse", "--verify", f"{head}^{{tree}}").decode().strip()
    if tree != inventory["source_tree"]:
        raise ValueError("Baseline tree differs from the pinned inventory")
    paths = {row["path"]: row for row in inventory["files"]}
    baseline = inventory["baseline_weight"]
    halfway = inventory["halfway_minimum_weight"]
    if (len(paths) != len(inventory["files"]) or baseline < 1
            or baseline != sum(row["baseline_nonblank_lines"] for row in paths.values())
            or halfway != (baseline + 1) // 2):
        raise ValueError("Inventory baseline totals do not reconcile")
    sources, evidence = {}, {}
    credited = defaultdict(set)
    regions = []
    for claim in claims["regions"]:
        path = claim["path"]
        row = paths.get(path)
        if row is None:
            raise ValueError(f"Claim is outside the first-party baseline: {path}")
        if path not in sources:
            blob = git(repo, "rev-parse", "--verify", f"{head}:{path}").decode().strip()
            if blob != row["blob"]:
                raise ValueError(f"Baseline blob differs from the inventory: {path}")
            sources[path] = git(repo, "cat-file", "blob", blob).splitlines()
        source = sources[path]
        begin, end = claim["begin"], claim["end"]
        if type(begin) is not int or type(end) is not int or not 1 <= begin <= end <= len(source):
            raise ValueError(f"Invalid baseline region: {path}:{begin}-{end}")
        selected = source[begin - 1:end]
        identity = sha256(b"\n".join(selected)).hexdigest()
        if claim["source_sha256"] != identity:
            raise ValueError(f"Source region SHA-256 differs: {path}:{begin}-{end}")
        receipts = claim["evidence"]
        if not receipts:
            raise ValueError(f"No application evidence is recorded for {path}:{begin}")
        for receipt in receipts:
            file = Path(receipt["file"])
            if file not in evidence:
                evidence[file] = sha256(file.read_bytes()).hexdigest()
            if evidence[file] != receipt["sha256"]:
                raise ValueError(f"Changed verification receipt: {file}")
        nonblank = {line for line in range(begin, end + 1) if source[line - 1].strip()}
        added = nonblank - credited[path]
        credited[path].update(nonblank)
        regions.append({**claim, "baseline_nonblank_lines": len(nonblank), "unique_lines_added": len(added)})

    by_owner = Counter()
    for path, lines in credited.items():
        by_owner[paths[path]["owner"]] += len(lines)
    total = sum(by_owner.values())
    return {"source_commit": head, "source_tree": tree, "baseline_weight": baseline,
            "halfway_minimum_weight": halfway, "verified_baseline_lines": total,
            "verified_percent": round(total * 100 / baseline, 5),
            "remaining_to_halfway": max(0, halfway - total),
            "verified_by_owner": dict(by_owner), "regions": regions}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--claims", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    inventory = args.inventory.read_bytes()
    claims = args.claims.read_bytes()
    result = counts(args.repo.resolve(), json.loads(inventory), json.loads(claims))
    result.update(inventory_sha256=sha256(inventory).hexdigest(), claims_sha256=sha256(claims).hexdigest())
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in result.items() if key != "regions"}, indent=2))
