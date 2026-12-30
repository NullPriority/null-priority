"""Rank distinct cards with shared lowering gaps. This does not grant runtime coverage."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import gzip
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import capture_programs as capture
import project_corpus as project


def digest(value):
    return capture.sha256(capture.canonical_json(value))


def _roster(source, db):
    fields = ("format", "schema_version", "block_size", "provenance", "roster")
    if (source["status"] != "complete" or source["differences"] or source["block_size"] <= 0
            or (source["format"], source["schema_version"]) != (capture.FORMAT, capture.VERSION)
            or source["input_key"] != digest({key: source[key] for key in fields})
            or source["provenance"]["capture_protocol_sha256"] != capture.file_sha256(Path(capture.__file__))
            or source["provenance"]["database_bytes_sha256"] != capture.file_sha256(db)):
        raise ValueError("Incomplete capture or input identity mismatch")
    sizes = {"all": source["roster"]["rows"], "commander": source["roster"]["commander_legal_rows"]}
    expected = {scope: [{"total_oracle_ids": count}] for scope, count in sizes.items()}
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
        roster = capture.corpus_roster(SimpleNamespace(connection=conn), expected)
    if (len(dict(roster)) != len(roster) or digest(roster) != source["roster"]["sha256"]
            or len(source["blocks"]) != len(range(0, len(roster), source["block_size"]))):
        raise ValueError("Capture roster or block count mismatch")
    return roster


def _header(directory, source):
    index = json.loads((directory / "index.json").read_bytes())
    summary = json.loads((directory / "summary.json").read_bytes())
    desc = {k: v for k, v in index.items() if k not in ("projection_key", "blocks")}
    if ((index["format"], index["schema_version"]) != (project.FORMAT, project.VERSION)
            or index["projection_key"] != digest(desc) or index["projection_key"] != summary["projection_key"]
            or index["capture_input_key"] != source["input_key"]
            or index["capture_producer_revision"] != source["producer_revision"]
            or len(index["blocks"]) != len(source["blocks"]) or summary["status"] != "complete"
            or summary["rows"] != source["roster"]["rows"]):
        raise ValueError(f"Inconsistent projection headers in {directory}")
    return index, summary


def _verify_abilities(abilities, issue, oid):
    # A strictly bound program can contain provisional nodes. The projector
    # retains every failure and retains exact successes on incomplete cards.
    original = {a["semantic_key"]: a for a in abilities}
    failures = issue["ability_issues"] if issue else []
    retained = issue["exact_lowerable_nodes_on_incomplete_card"] if issue else []
    counts = Counter(lowered=len(abilities) - len(failures)) if len(abilities) > len(failures) else Counter()
    exact = {k for k, a in original.items() if a["runtime"]["trust_level"] == "trusted"
             and a["runtime"]["requires_arbiter"] is False}
    keys = [a["key"] for a in failures + retained]
    if (len(original) != len(abilities) or len(set(keys)) != len(keys) or not set(keys) <= original.keys()
            or issue and {a["key"] for a in retained} != exact.difference(a["key"] for a in failures)):
        raise ValueError(f"Inconsistent ability ledger for {oid}")
    for ability in failures:
        key = ability["key"]
        ref = original[key]
        runtime = ref["runtime"]
        status = "blocked_native" if key in exact else "blocked_upstream"
        if (ability["status"] != status or not ability["reason"]
                or ability["event"] != ref["timing_permissions"]["event"]
                or ability["template"] != runtime["provenance"].get("template_id")
                or ability["handler_ids"] != [h.get("handler_id") for h in runtime["handlers"]]
                or ability["effect_ops"] != [e.get("op") for e in ref["effect_nodes"]]):
            raise ValueError(f"Ranked shape disagrees with captured ability {key}")
        counts[status] += 1
    return counts


def _verify_scope(cards, row):
    issues = {issue["oracle_id"]: issue for issue in row["issues"]}
    if len(issues) != len(row["issues"]) or not issues.keys() <= {card["oracle_id"] for card in cards}:
        raise ValueError("Duplicate or foreign issue ID")
    totals = {scope: defaultdict(Counter) for scope in capture.CENSUS_NAMES}
    for card in cards:
        oid = card["oracle_id"]
        issue = issues.get(oid)
        strict = card.get("runtime_binding", {}).get("strict_capability_ready") is True
        binding = "strict" if strict else "blocked" if "runtime_binding" in card else "unavailable"
        status = "lowered" if issue is None else "blocked_native" if strict else "blocked_upstream"
        if (strict and card["program_status"] != "trusted") or (issue is None and not strict):
            raise ValueError(f"Invalid lowered or strictly bound card {oid}")
        if issue is not None:
            if (issue["commander_legal"] != card["commander_legal"] or issue["strict_binding"] != binding
                    or issue["compiler_status"] != card["program_status"] or issue["projection"] != status):
                raise ValueError(f"Projection and capture disagree on {oid}")
        ability_counts = _verify_abilities(card.get("program", {}).get("abilities", []), issue, oid)
        for scope in (("all", "commander") if card["commander_legal"] else ("all",)):
            if ability_counts:
                totals[scope]["ability_projection"].update(ability_counts)
            totals[scope]["strict_binding"][binding] += 1
            totals[scope]["card_projection"][status] += 1
    for scope, fields in totals.items():
        for name, counts in fields.items():
            if counts != row["scopes"][scope][name]:
                raise ValueError(f"{scope} {name} totals do not reconcile")


def checked_groups(capture_dir, db, projections):
    """Yield original cards and aligned projection blocks. Consume fully before publishing."""
    source = json.loads((capture_dir / "index.json").read_bytes())
    roster = _roster(source, db)
    headers = [_header(path, source) for path in projections]
    counts = [{s: defaultdict(Counter) for s in capture.CENSUS_NAMES} for _ in headers]
    for number, part in enumerate(source["blocks"]):
        size = source["block_size"]
        members = roster[number * size:(number + 1) * size]
        capture.check_block(source, capture_dir, part, number, members)
        data = (capture_dir / part["name"]).read_bytes()
        if capture.sha256(data) != part["sha256"]:
            raise ValueError("Capture changed during verification")
        cards = json.loads(gzip.decompress(data))["cards"]
        blocks = []
        for path, (header, _), totals in zip(projections, headers, counts, strict=True):
            receipt = header["blocks"][number]
            if receipt["name"] != f"projection-{number:05d}.json.gz" or receipt["rows"] != len(cards):
                raise ValueError("Projection order or row count mismatch")
            row = project._checked_projection(path / receipt["name"], receipt, part["raw_sha256"],
                                              header["projection_key"], members, vars(capture))
            _verify_scope(cards, row)
            for scope, fields in row["scopes"].items():
                for field, values in fields.items():
                    totals[scope][field].update(values)
            blocks.append(row)
        yield cards, blocks
    for (_, summary), observed in zip(headers, counts, strict=True):
        if observed != summary["scopes"]:
            raise ValueError("Projection summary differs from verified blocks")


def _features(issue):
    abilities = issue["ability_issues"]
    shapes = set()
    for ability in abilities:
        event = ability["event"]
        shape = (event, ability["template"], tuple(ability["effect_ops"]), tuple(ability["handler_ids"]))
        shapes.add(shape)
        yield "event", event
        yield "behavior", shape
        for field in ("effect_ops", "handler_ids"):
            for value in ability[field]:
                yield field, value
    if len(abilities) == 1:
        yield "single_rejected_ability", next(iter(shapes))
    elif len(shapes) > 1:
        yield "cooccurrence", tuple(sorted(shapes, key=capture.canonical_json))


def _rejected_nodes(block):
    return {
        (card["oracle_id"], ability["key"]): (card, ability)
        for card in block["issues"]
        for ability in card["ability_issues"]
    }


def _compare_nodes(current, previous, changes):
    now, before = _rejected_nodes(current), _rejected_nodes(previous)
    for label, rejected, accepted in (("regressed", now, before), ("newly_lowered", before, now)):
        for oracle_id, key in sorted(rejected.keys() - accepted.keys()):
            card, node = rejected[(oracle_id, key)]
            changes[label].append({
                "oracle_id": oracle_id, "key": key, "commander_legal": card["commander_legal"],
                "card_strict": card["strict_binding"] == "strict", "prior_or_current_rejection": node["status"],
                "event": node["event"], "template": node["template"], "rejection_reason": node["reason"],
            })


def analyze(capture_dir, db, projections, limit, *, baseline=None):
    demand = None
    if baseline is not None:
        from capability_demand import CapabilityDemand
        demand = CapabilityDemand(baseline)
    inputs = [capture_dir / "index.json"] + [path / "index.json" for path in projections]
    inputs.extend(path / "summary.json" for path in projections)
    indices = [capture.file_sha256(path) for path in inputs]
    source = json.loads((capture_dir / "index.json").read_bytes())
    headers = [_header(path, source) for path in projections]
    ranks = {s: defaultdict(Counter) for s in capture.CENSUS_NAMES}
    lowered = [set() for _ in projections]
    changes = {"regressed": [], "newly_lowered": []}
    counts = defaultdict(Counter)
    for cards, blocks in checked_groups(capture_dir, db, projections):
        if demand is not None:
            demand.record(cards, blocks[0])
        if len(blocks) == 2:
            _compare_nodes(blocks[0], blocks[1], changes)
        universe = {card["oracle_id"] for card in cards}
        for ids, block in zip(lowered, blocks, strict=True):
            ids.update(universe.difference(issue["oracle_id"] for issue in block["issues"]))
        for issue in blocks[0]["issues"]:
            if issue["strict_binding"] != "strict":
                continue
            features = set(_features(issue))
            for scope in (("all", "commander") if issue["commander_legal"] else ("all",)):
                counts[scope][len(issue["ability_issues"])] += 1
                for kind, shape in features:
                    ranks[scope][kind][shape] += 1
    if indices != [capture.file_sha256(path) for path in inputs]:
        raise ValueError("Index or summary changed during analysis")
    result = {
        "schema_version": 1, "runtime_admission": "not_run",
        "unit": "distinct strictly bound cards per shape; overlapping ranks are not additive",
        "behavior_fields": ["event", "template", "effect_ops", "handler_ids"],
        "capture_input_key": source["input_key"], "capture_index_sha256": indices[0],
        "projection_index_sha256": indices[1:1 + len(projections)],
        "projection_summary_sha256": indices[1 + len(projections):],
        "projection_keys": [i["projection_key"] for i, _ in headers],
        "lowered_oracle_ids": sorted(lowered[0]), "scopes": {},
    }
    if demand is not None:
        result["capability_demand"] = demand.summary()
    if len(lowered) == 2:
        result["newly_lowered"] = sorted(lowered[0] - lowered[1])
        result["regressed"] = sorted(lowered[1] - lowered[0])
        for context in ranks:
            after, before = (hdr[1]["scopes"][context]["ability_projection"] for hdr in headers)
            def total(field):
                return sum(context == "all" or r["commander_legal"] for r in changes[field])
            if after.get("lowered", 0) - before.get("lowered", 0) != total("newly_lowered") - total("regressed"):
                raise ValueError(f"Lost or repeated ability key in {context} comparison")
        result["abilities"] = changes
    for scope, fields in ranks.items():
        result["scopes"][scope] = {
            "card_projection": headers[0][1]["scopes"][scope]["card_projection"],
            "strict_rejected_ability_counts": dict(counts[scope]),
            "card_level_only_blocks": counts[scope][0],
            "ranks": {kind: sorted(values.items(), key=lambda p: (-p[1], capture.canonical_json(p[0])))[:limit]
                      for kind, values in fields.items()},
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("capture", "db", "projection", "output"):
        parser.add_argument("--" + flag, required=True, type=Path)
    parser.add_argument("--previous", type=Path, help="Earlier projection directory for the same capture")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--baseline", type=Path, help="Also count shared dependencies using frozen baseline.json")
    args = parser.parse_args()
    if args.limit < 1 or args.output.exists():
        parser.error("Use a positive limit and a fresh output file")
    projections = [args.projection] + ([args.previous] if args.previous else [])
    report = analyze(args.capture, args.db, projections, args.limit, baseline=args.baseline)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    capture.write_index(args.output, report)
    for scope, row in report["scopes"].items():
        print(scope, row["card_projection"], "single rejected ability", row["strict_rejected_ability_counts"].get(1, 0))
    if args.previous:
        print("newly lowered", len(report["newly_lowered"]), "regressed", len(report["regressed"]))
        print("ability changes", {kind: len(rows) for kind, rows in report["abilities"].items()})
        if report["regressed"] or report["abilities"]["regressed"]:
            raise SystemExit("Check regressed card and ability IDs before accepting the new projection")


if __name__ == "__main__":
    main()
