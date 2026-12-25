"""Check or stage upstream source data without changing any approved pin."""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.parse import urlparse

if __package__:
    from scripts.tooling_io import read_json, write_json
else:
    _tooling_dir = str(Path(__file__).resolve().parent)
    if _tooling_dir not in sys.path:
        sys.path.insert(0, _tooling_dir)
    from tooling_io import read_json, write_json  # type: ignore[no-redef]

from quorune.bulk import (
    DATABASE_SOURCES, _download_bulk_item, build_discovered_database,
    compare_database_sources, database_metadata, fetch_bulk_manifest, source_timestamp,
)
from quorune.carddb import SCHEMA_VERSION, file_sha256
from quorune.rules.capabilities import read_capability_registry_document
from quorune.rules_corpus import (
    _download, compare_rule_indexes, locate_official_rules_txt,
    parse_comprehensive_rules, rules_version,
)

ROOT = Path(__file__).resolve().parents[1]


def printing_alias_status(entries):
    """Only flag drift. Updating bulk data never approves new lookup identities."""
    from quorune.card_printing import reviewed_printing_aliases

    review = reviewed_printing_aliases()
    return {"needs_review": any(entries.get(key, {}).get("sha256") != review[field] for key, field in
            (("all_cards", "printings_sha256"), ("oracle_cards", "oracle_sha256"))),
            "check": "python -m scripts.audit_printing_aliases"}


def source_plan(items, rules_url, include_printings):
    plan = {"rules": {"url": rules_url, "validators": rules_version(rules_url)}}
    for key in [*DATABASE_SOURCES, *(["all_cards"] if include_printings else [])]:
        if key not in items or source_timestamp(items[key].updated_at) is None:
            raise ValueError(f"missing or invalid upstream metadata for {key}")
        item = items[key]
        plan[key] = {"url": item.download_uri, "updated_at": item.updated_at}
    return plan


def matches(entry, version):
    if entry.get("url") != version["url"] or entry.get("validators") != version.get("validators"):
        return False
    return "updated_at" not in version or (
        source_timestamp(entry.get("updated_at")) == source_timestamp(version["updated_at"])
    )


def verified(directory, entry):
    name = entry.get("file")
    if not name:
        return False
    path = (directory / name).resolve()
    if not path.is_relative_to(directory.resolve()):
        raise ValueError("cache entry points outside staging directory")
    return path.is_file() and path.stat().st_size > 0 and file_sha256(path) == entry.get("sha256")


def describe(file, **fields):
    return dict(fields, file=file.name, sha256=file_sha256(file))


def rules_entry(temp, url, index):
    payload, _ = _download(url)
    file = temp / "rules.txt"
    file.write_bytes(payload)
    entry = describe(file, url=url)
    parsed = parse_comprehensive_rules(payload.decode("utf-8-sig"), source_sha256=entry["sha256"])
    ids = {row["rule_id"] for row in parsed["rules"]}
    if not ids or len(ids) != len(parsed["rules"]) or parsed["effective_date"] < index["effective_date"]:
        raise ValueError("empty, duplicate or older rules source")
    diff = compare_rule_indexes(parsed, index)
    entry.update(
        effective_date=parsed["effective_date"], count=len(ids),
        added=diff["added_rule_ids"], removed=diff["removed_rule_ids"],
        changed=diff["changed_rule_ids"], compared_to=index["source_sha256"],
    )
    return entry


def dependent_ids(seeds, edges):
    """Walk reverse dependencies once, including removed edges and cycles."""
    reverse = {}
    for key, parents in edges:
        for parent in parents:
            reverse.setdefault(parent, set()).add(key)
    affected = set(seeds)
    pending = list(affected)
    while pending:
        for dependent in reverse.get(pending.pop(), ()):
            if dependent not in affected:
                affected.add(dependent)
                pending.append(dependent)
    return affected


def migration_impact(previous, current, cases, capabilities):
    """Compare two inventories without transferring any review or trust."""
    def unique(rows, field):
        keys = {row[field] for row in rows}
        if not keys or len(keys) != len(rows):
            raise ValueError(f"empty or duplicate {field}")
        return keys

    old = unique(previous["rules"], "rule_id")
    new = unique(current["rules"], "rule_id")
    if unique(cases, "rule_id") != old:
        raise ValueError("review inventory differs from approved index")
    cap_ids = unique(capabilities, "id")
    for cap in capabilities:
        if set(cap["dependencies"]) - cap_ids or set(cap["official_rules"]) - old:
            raise ValueError(f"invalid capability references for {cap['id']}")
    diff = compare_rule_indexes(current, previous)
    prior = {r["rule_id"]: set(r["dependency_ids"]) for r in previous["rules"]}
    changed_edges = {
        r["rule_id"] for r in current["rules"]
        if r["rule_id"] in old and set(r["dependency_ids"]) != prior[r["rule_id"]]
    }
    edges = []
    for rows, keys, field in ((previous["rules"], old, "dependency_ids"),
                               (current["rules"], new, "dependency_ids"),
                               (cases, old, "dependency_rule_ids")):
        for row in rows:
            if set(row[field]) - keys:
                raise ValueError(f"unknown dependency for {row['rule_id']}")
            edges.append((row["rule_id"], row[field]))
    seeds = set(diff["invalidated_rule_ids"]) | set(diff["added_rule_ids"]) | changed_edges
    rules = dependent_ids(seeds, edges)
    reviewed = {c["rule_id"] for c in cases if c["reviewed"] is True}
    affected = {c["id"] for c in capabilities if rules.intersection(c["official_rules"])}
    direct = {c["id"] for c in capabilities if seeds.intersection(c["official_rules"])}
    all_caps = dependent_ids(affected, ((c["id"], c["dependencies"]) for c in capabilities))
    return {
        "previous_count": len(old), "current_count": len(new),
        "changed_dependencies": sorted(changed_edges),
        "direct_rules": sorted(seeds), "dependent_rules": sorted(rules - seeds),
        "direct_reviews": sorted(reviewed & seeds),
        "dependent_reviews": sorted(reviewed & (rules - seeds)),
        "direct_capabilities": sorted(direct),
        "dependent_capabilities": sorted(all_caps - direct),
    }


def profile_impact(previous, staged_sha256, capabilities, decisions, impact):
    """Trace scope-only edges without changing the global conformance diff."""
    from scripts.update_rules_derived import profile_applicability

    rows = profile_applicability(decisions, previous)["entries"]
    known = {cap["id"] for cap in capabilities}
    changed = set(impact["direct_rules"]) | set(impact["dependent_rules"])
    affected = set(impact["direct_capabilities"]) | set(impact["dependent_capabilities"])
    bindings = set()
    for row in rows:
        if len(set(row["dependencies"])) != len(row["dependencies"]):
            raise ValueError(f"duplicate profile dependency for {row['rule_id']}")
        ids = row["capabilities"]
        if (not isinstance(ids, list) or not all(isinstance(key, str) and key in known for key in ids)
                or len(ids) != len(set(ids))):
            raise ValueError(f"invalid profile capability binding for {row['rule_id']}")
        if affected.intersection(ids):
            bindings.add(row["rule_id"])
    impacted = dependent_ids(changed | bindings,
                             ((row["rule_id"], row["dependencies"]) for row in rows))
    proposed = {row["rule_id"] for row in rows}
    # Every review digest binds the whole source, even for unchanged text.
    repin = previous["source_sha256"] != staged_sha256
    return {
        "affected_proposals": sorted(proposed & impacted),
        "affected_bindings": sorted(bindings),
        "reviews_requiring_rebinding": sorted(
            row["rule_id"] for row in rows if repin and row["review"] is not None
        ),
    }


def staged_impact(directory):
    def read(path):
        return read_json(path)

    entry = read(directory / "current.json")["rules"]
    if not verified(directory, entry):
        raise ValueError("missing or damaged staged rules")
    index = read(ROOT / "rules/rule-index.json")
    cases = read(ROOT / "rules/conformance-cases.json")
    registry = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    if any(doc["source_sha256"] != index["source_sha256"] for doc in (cases, registry)):
        raise ValueError("mixed review and registry pins")
    current = parse_comprehensive_rules(
        (directory / entry["file"]).read_text(encoding="utf-8-sig"), source_sha256=entry["sha256"]
    )
    impact = migration_impact(index, current, cases["cases"], registry["capabilities"])
    decisions = read(ROOT / "platform/profile-reviews.json")
    profile = profile_impact(index, entry["sha256"], registry["capabilities"], decisions, impact)
    return dict(impact, profile=profile, approved=index["source_sha256"], staged=entry["sha256"])


def database_current(directory, entry, items):
    if not verified(directory, entry):
        return False
    metadata = database_metadata(directory / entry["file"])
    checks = compare_database_sources(metadata, items)
    return metadata.get("schema_version") == str(SCHEMA_VERSION) and all(
        check["timestamp_matches"] and check["download_uri_matches"] for check in checks.values()
    )


def run(directory, *, update=False, printings=False):
    items, payload = fetch_bulk_manifest()
    plan = source_plan(items, locate_official_rules_txt(), printings)
    receipt = directory / "current.json"
    saved = read_json(receipt) if receipt.exists() else {}
    index = read_json(ROOT / "rules/rule-index.json")
    manifest = read_json(ROOT / "rules/manifest.json")
    pending = []
    for key, version in plan.items():
        entry = saved.get(key, {})
        before, after = source_timestamp(entry.get("updated_at")), source_timestamp(version.get("updated_at"))
        if before and after and before > after:
            raise ValueError(f"refusing older upstream {key} metadata")
        if (not matches(entry, version) or not verified(directory, entry)
                or (key == "rules" and entry.get("compared_to") != index["source_sha256"])):
            pending.append(key)
    if (any(key in pending for key in DATABASE_SOURCES)
            or not database_current(directory, saved.get("database", {}), items)):
        pending.append("database")
    snapshot = manifest["card_data_snapshot"]
    report = {
        "upstream": plan, "receipt": str(receipt), "pending": pending,
        "updated": [], "approved_pin_differs": [
            key for key in DATABASE_SOURCES
            if not matches({"url": snapshot[DATABASE_SOURCES[key] + "_bulk"]["download_uri"],
                            "updated_at": snapshot[DATABASE_SOURCES[key] + "_bulk"]["updated_at"]}, plan[key])
        ],
    }
    if (manifest["source_url"] != plan["rules"]["url"]
            or ("rules" not in pending and saved["rules"]["sha256"] != index["source_sha256"])):
        report["approved_pin_differs"].append("rules")
    if printings:
        report["printing_aliases"] = printing_alias_status(saved)
    if not update or not pending:
        return report
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as work:
        temp = Path(work)
        bulk = temp / "bulk"
        bulk.mkdir()
        entries = {}
        if "rules" in pending:
            entries["rules"] = rules_entry(temp, plan["rules"]["url"], index)
            validators = rules_version(plan["rules"]["url"])
            if validators != plan["rules"]["validators"]:
                raise ValueError("rules changed during download, retry")
            entries["rules"]["validators"] = validators
            if entries["rules"]["effective_date"] < saved.get("rules", {}).get("effective_date", ""):
                raise ValueError("refusing older upstream rule release")
        if "database" in pending:
            for key in DATABASE_SOURCES:
                if key not in pending:
                    name = Path(urlparse(items[key].download_uri).path).name
                    shutil.copyfile(directory / saved[key]["file"], bulk / name)
            db = temp / "cards.sqlite3"
            build_discovered_database(db, payload, download_dir=bulk, timeout=120)
            entries["database"] = describe(db)
            if not database_current(temp, entries["database"], items):
                raise ValueError("built database does not match discovered catalog")
            metadata = database_metadata(db)
            for key, prefix in DATABASE_SOURCES.items():
                file = bulk / Path(urlparse(items[key].download_uri).path).name
                if file_sha256(file) != metadata[prefix + "_source_sha256"]:
                    raise ValueError(f"archive digest mismatch for {key}")
                entries[key] = describe(file, **plan[key])
        if "all_cards" in pending:
            file = _download_bulk_item(items["all_cards"], bulk, timeout=120, force=True)
            with gzip.open(file) as stream:
                while stream.read(1024 * 1024):
                    pass
            entries["all_cards"] = describe(file, **plan["all_cards"])
        # Publish immutable files first. The single receipt switches only after all
        # downloads, parsing, database construction and provenance checks pass.
        for key, entry in entries.items():
            folder = temp if key in ("database", "rules") else bulk
            file = folder / entry["file"]
            destination = directory / entry["sha256"] / file.name
            destination.parent.mkdir(exist_ok=True)
            if not destination.exists() or file_sha256(destination) != entry["sha256"]:
                file.replace(destination)
            entry["file"] = destination.relative_to(directory).as_posix()
        staged = temp / "current.json"
        write_json(staged, {**saved, **entries}, indent=2, sort_keys=True, ensure_ascii=True, trailing_newline=True, mkdir=False)
        staged.replace(receipt)
    if printings:
        report["printing_aliases"] = printing_alias_status({**saved, **entries})
    report.update(updated=pending, pending=[])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--impact", action="store_true", help="offline staged rule migration report")
    mode.add_argument("--check", action="store_true", help="check only (default)")
    mode.add_argument("--update", action="store_true", help="stage new or damaged sources")
    parser.add_argument("--printings", action="store_true", help="include the large All Cards export")
    parser.add_argument("--directory", type=Path, default=ROOT / "local/source-updates")
    args = parser.parse_args()
    try:
        if args.impact:
            print(json.dumps(staged_impact(args.directory), indent=2, sort_keys=True))
            return 0
        report = run(args.directory, update=args.update, printings=args.printings)
    except Exception as exc:
        print(json.dumps({"error": str(exc), "type": type(exc).__name__}))
        return 2
    print(json.dumps(report, indent=2))
    return int(bool(report["pending"]))


if __name__ == "__main__":
    raise SystemExit(main())
