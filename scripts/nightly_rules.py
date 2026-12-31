"""Exact pinned rule assurance. Run from the repository root with -m."""
from __future__ import annotations

from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
import hashlib
import json
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if __package__:
    from scripts.tooling_io import write_json
else:
    _tooling_dir = str(Path(__file__).resolve().parent)
    if _tooling_dir not in sys.path:
        sys.path.insert(0, _tooling_dir)
    from tooling_io import write_json  # type: ignore[no-redef]
OUTPUT = ROOT / "local/nightly-rules"
PROFILE = "commander_review"


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key}")
        result[key] = value
    return result


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def indexed(rows, field):
    return unique((row[field], row) for row in rows)


class WitnessResults(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.successes = Counter()

    def startTest(self, test):
        super().startTest(test)
        if self.testsRun % 25 == 1:
            print(f"Witness {self.testsRun} {test.id()}", flush=True)

    def addSuccess(self, test):
        super().addSuccess(test)
        self.successes[test.id()] += 1


def execute_module(ids):
    sys.path.insert(0, str(ROOT / "tests"))
    loader = unittest.TestLoader()
    results = WitnessResults()
    try:
        loader.loadTestsFromNames(sorted(ids)).run(results)
    finally:
        sys.path.remove(str(ROOT / "tests"))
    passed = {key for key, count in results.successes.items() if count == 1}
    errors = sorted(set(loader.errors))
    invalid_batch = bool(errors) or results.testsRun != len(ids) or bool(passed - ids)
    outcomes = results.errors + results.failures + results.skipped + results.expectedFailures
    for test, reason in outcomes + [(t, "unexpected success") for t in results.unexpectedSuccesses]:
        parent = getattr(test, "test_case", test).id()
        if parent not in ids:
            # Fixture failures can occur after individual methods have succeeded.
            invalid_batch = True
        passed.discard(parent)
        errors.append(f"{test.id()} {reason.splitlines()[-1:]}")
    if invalid_batch or passed != ids:
        errors.append(f"execution mismatch, missing {sorted(ids - passed)}, extra {sorted(passed - ids)}")
    if invalid_batch:
        return set(), errors
    return passed & ids, errors


def execute(ids):
    from scripts.test_shards import PYTEST_XDIST_WORKERS

    groups = defaultdict(set)
    for name in sorted(ids):
        groups[name.rsplit(".", 2)[0]].add(name)
    batches = sorted(groups.values(), key=len, reverse=True)
    passed = set()
    failures = []
    with ProcessPoolExecutor(
        max_workers=PYTEST_XDIST_WORKERS, mp_context=multiprocessing.get_context("spawn")
    ) as pool:
        for successes, issues in pool.map(execute_module, batches):
            passed.update(successes)
            failures.extend(issues)
    return passed, failures


def propagate(problems, dependencies):
    """Reject unknown dependencies, cycles and every dependent of an open row."""
    pending = set(problems)
    resolved = set()
    while pending:
        ready = {k for k in pending if pending.isdisjoint(dependencies[k])}
        if not ready:
            for key in pending:
                problems[key].append("cyclic_or_depends_on_cycle")
            break
        for key in ready:
            for dep in sorted(set(dependencies[key]) - resolved):
                problems[key].append(f"dependency:{dep}")
            if not problems[key]:
                resolved.add(key)
        pending -= ready
    return resolved


def evaluate(inventory, cases, passed, *, locations):
    rules = indexed(inventory, "rule_id")
    if not rules:
        raise ValueError("empty pinned inventory")
    rows = indexed(cases, "rule_id")
    indexed(cases, "case_id")
    if rows.keys() - rules.keys():
        raise ValueError("foreign conformance rule")
    problems = {key: [] for key in rules}
    deps = {}
    counts = Counter()
    for key, rule in rules.items():
        row = rows.get(key, {})
        kind = row.get("classification", "unknown")
        counts[kind] += 1
        gaps = problems[key]
        deps[key] = set(rule["dependency_ids"]) | set(row.get("dependency_rule_ids", []))
        if not row:
            gaps.append("missing_case")
            continue
        if row["rule_text_sha256"] != rule["text_sha256"] or row["source_sha256"] != rule["source_sha256"]:
            gaps.append("stale_pin")
        if row["reviewed"] is not True or row["blockers"]:
            gaps.append("review_or_blockers")
        if kind == "definition_only":
            if (row["status"], row["assertion_kind"]) != ("definition_only", "static_traceability"):
                gaps.append("definition_traceability")
        elif kind in {"behavioral", "structural"}:
            if (row["status"], row["assertion_kind"]) != ("passing", "executable_engine"):
                gaps.append("execution_required")
            required = set(row["required_scenarios"])
            if not required or required != set(row["covered_scenarios"]):
                gaps.append("scenario_gap")
        else:
            gaps.append("unknown_type")
        tests = row["executable_test_ids"]
        if not tests or len(tests) != len(set(tests)) or not row["implementation_components"]:
            gaps.append("missing_or_duplicate_evidence")
        if row["status"] in {"passing", "definition_only"}:
            gaps.extend(f"unresolved_owner:{owner}" for owner in row["implementation_components"]
                        if not locations.get(owner))
        gaps.extend(f"unverified:{test}" for test in sorted(set(tests) - passed))
    direct = {key for key in rules if not problems[key]}
    verified = propagate(problems, deps)
    return {
        "inventory": len(rules), "accounted": len(rows), "verified": len(verified),
        "direct_behavioral": sum(rows[k]["classification"] == "behavioral" for k in direct),
        "direct": len(direct), "by_type": dict(counts),
        "verified_by_type": dict(Counter(rows[k]["classification"] for k in verified)),
        "gaps": {k: v for k, v in problems.items() if v},
    }


def scope_digest(row, source):
    payload = {k: v for k, v in row.items() if k != "review"}
    text = json.dumps([PROFILE, source, payload], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def active(row, reachable):
    predicate = row["predicate"]
    if predicate == "reachable_capability":
        return not set(row["capabilities"]).isdisjoint(reachable)
    if predicate not in {"always", "never"}:
        raise ValueError("unknown activation predicate")
    return predicate == "always"


def applicability(rules, document, capabilities, source):
    if set(document) != {"source_sha256", "profile", "entries"} or (
        document["source_sha256"] != source or document["profile"] != PROFILE
    ):
        raise ValueError("profile or source pin mismatch")
    entries = indexed(document["entries"], "rule_id")
    if entries.keys() - rules.keys():
        raise ValueError("foreign profile rule")
    problems = {key: [] for key in rules}
    deps = {}
    roots = set()
    for key, rule in rules.items():
        row = entries.get(key)
        deps[key] = set()
        gaps = problems[key]
        if not row:
            gaps.append("scope_unknown")
            continue
        if set(row) != {"rule_id", "scope", "predicate", "dependencies", "capabilities",
                        "rationale", "review", "text_sha256"}:
            raise ValueError(f"invalid profile fields {key}")
        scope = row["scope"]
        if scope not in {"universal", "inherited", "contextual", "outside"}:
            gaps.append("invalid_scope")
        if not isinstance(row["rationale"], str) or not row["rationale"].strip():
            gaps.append("missing_rationale")
        if row["text_sha256"] != rule["text_sha256"]:
            gaps.append("stale_scope")
        if row["review"] != scope_digest(row, source):
            gaps.append("independent_review_required")
        for field in ("dependencies", "capabilities"):
            values = row[field]
            if (not isinstance(values, list) or not all(type(v) is str and v for v in values)
                    or len(set(values)) != len(values)):
                raise ValueError(f"malformed {field} for {key}")
        deps[key].update(row["dependencies"])
        # A profile can add prerequisites. Active decisions must explicitly
        # review their pinned parents, even when another capability cites them.
        if scope != "outside":
            for parent in sorted(set(rule["dependency_ids"]) - deps[key]):
                gaps.append(f"missing_scope_dependency:{parent}")
        ids = row["capabilities"]
        predicate = row["predicate"]
        if scope == "outside":
            if ids or predicate != "never" or deps[key]:
                gaps.append("invalid_exclusion")
        elif scope == "contextual":
            if (predicate != "reachable_capability" or not ids
                    or active(row, ()) or not all(active(row, [cap]) for cap in ids)):
                gaps.append("unbound_context")
        else:
            if predicate != "always" or (scope == "inherited" and not deps[key]):
                gaps.append("unbound_scope")
            if scope == "universal" and not ids:
                gaps.append("missing_root")
            if any(entries.get(d, {}).get("scope") == "contextual" for d in deps[key]):
                gaps.append("ambient_depends_on_context")
            roots.update(ids)
        for cap in ids:
            info = capabilities.get(cap)
            if not info or key not in info["rules"] or info["closure_blockers"]:
                gaps.append(f"invalid_binding:{cap}")
        if any(entries.get(d, {}).get("scope") == "outside" for d in deps[key]):
            gaps.append("excluded_dependency")
    for key, row in entries.items():
        if row["scope"] != "contextual":
            continue
        for dep in sorted(deps[key]):
            target = entries.get(dep)
            if target and target["scope"] == "contextual":
                for cap in sorted(row["capabilities"]):
                    # A root can activate a prerequisite transitively.
                    reachable = capabilities.get(cap, {}).get("reachable", [cap])
                    if not active(target, reachable):
                        problems[key].append(f"inactive_dependency:{dep}:{cap}")
    reviewed = propagate(problems, deps)
    return {"reviewed": len(reviewed), "proposed": len(entries), "roots": sorted(roots),
            "gaps": {k: v for k, v in problems.items() if v}}


# This release was removed from the publisher's CDN. The mirror normalized
# CRLF to LF. Its bytes have no authority until the original digest matches.
_ARCHIVED_PIN = "68dab840bfb200a4fca4a061793269c40d57f83364cb1091ea9094b5b8f04769"
_ARCHIVE = (
    "https://raw.githubusercontent.com/nwgarne/mtg-data/"
    "1e0065d9cc88d12d8148818e925726b4d52f8512/rules/cr-raw.txt"
)


def pinned_source(manifest, cache):
    from urllib.error import HTTPError
    from urllib.request import urlopen
    from quorune.rules_corpus import _download, RulesCorpusError

    path = cache / manifest["cached_filename"]
    if path.is_file():
        payload, origin = path.read_bytes(), "cache"
    else:
        try:
            payload, origin = _download(manifest["source_url"])
        except RulesCorpusError as exc:
            cause = exc.__cause__
            if (manifest["source_sha256"] != _ARCHIVED_PIN
                    or not isinstance(cause, HTTPError) or cause.code != 404):
                raise
            with urlopen(_ARCHIVE, timeout=30) as response:
                if response.geturl() != _ARCHIVE:
                    raise ValueError("unexpected archive redirect")
                payload = response.read(977820).replace(b"\n", b"\r\n")
            origin = _ARCHIVE
    if (len(payload) != manifest["source_size_bytes"]
            or hashlib.sha256(payload).hexdigest() != manifest["source_sha256"]):
        raise ValueError("raw source digest or length mismatch")
    return payload, origin


def verify_creature_vocabulary(text, catalog):
    """Project CR 205.3m from the independent raw pin, never from option lists."""
    lines = [line for line in text.splitlines() if line.startswith("205.3m ")]
    if len(lines) != 1:
        raise ValueError("expected exactly one CR 205.3m declaration")
    fields = lines[0].split(": ")
    if len(fields) != 3 or ". " not in fields[1] or not fields[2].endswith("."):
        raise ValueError("review changed CR 205.3m list grammar")
    compound = fields[1].split(". ", 1)[0]
    parts = fields[2][:-1].split(", and ")
    if len(parts) != 2 or compound != "Time Lord":
        raise ValueError("review changed CR 205.3m compound or final type")
    singles = [*parts[0].split(", "), parts[1]]
    if any(not name or "," in name or any(ch.isspace() for ch in name) for name in singles):
        raise ValueError("malformed CR 205.3m single-word type")
    names = [name.casefold().replace("’", "'") for name in [compound, *singles]]
    if len(names) != len(set(names)):
        raise ValueError("duplicate normalized type in CR 205.3m")
    expected = set(names)
    if expected != catalog:
        raise ValueError(f"CR 205.3m missing {sorted(expected - catalog)}, extra {sorted(catalog - expected)}")
    return len(expected)


def analyze(report):
    from quorune.creature_subtypes import CREATURE_SUBTYPES
    from quorune.rules_corpus import verify_rules_corpus, parse_comprehensive_rules, RulesCorpusError
    from scripts.update_capability_evidence import build_index, discover_tests
    from quorune.rules.evidence_storage import read_evidence_document
    from scripts.audit_format_readiness import audit

    manifest = read(ROOT / "rules/manifest.json")
    index = read(ROOT / "rules/rule-index.json")
    rules = indexed(index["rules"], "rule_id")
    source = manifest["source_sha256"]
    errors = report["errors"]
    report.update(source=source, inventory=manifest["rule_count"])
    if not rules or len(rules) != manifest["rule_count"] or index["source_sha256"] != source:
        raise ValueError("manifest does not match rule index")
    cases = read(ROOT / "rules/conformance-cases.json")["cases"]
    report.update(evaluate(index["rules"], cases, set(), locations={}))
    report["raw_verified"] = False
    try:
        payload, report["raw_origin"] = pinned_source(manifest, ROOT / "local/rules")
        text = payload.decode("utf-8-sig")
        parsed = parse_comprehensive_rules(text, source_sha256=source)
        if parsed["rules"] != index["rules"]:
            raise ValueError("parsed source differs from index")
        report["raw_verified"] = True
        report["creature_type_count"] = verify_creature_vocabulary(text, CREATURE_SUBTYPES)
    except (RulesCorpusError, OSError, ValueError) as exc:
        errors.append(f"raw verification failed {exc}")
    print("Checking pinned inventory and reviews", flush=True)
    validation = verify_rules_corpus(ROOT)
    errors.extend(validation["errors"])
    from quorune.rules.capabilities import read_capability_registry_document
    for path in sorted((ROOT / "rules/conformance-reviews").glob("*.json")):
        read(path)
    read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    read_evidence_document(ROOT / "quorune/rules/capability-evidence.json")
    read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
    print("Reconciling evidence declarations", flush=True)
    expected = build_index(
        registry_value=read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json"),
        declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
        discovered_test_ids=set(discover_tests(ROOT).values()),
    )
    print("Checking profile closure", flush=True)
    audit_result = audit(PROFILE)
    if expected["fingerprint"] != audit_result["evidence"]:
        errors.append("stale capability evidence")
    report["uncited_behavior"] = {
        k: v for k, v in audit_result["rules"].items()
        if v["classification"] == "behavioral" and v["status"] == "passing" and not v["capabilities"]
    }
    report["profile"] = applicability(
        rules, read(ROOT / "rules/profile-applicability.json"),
        audit_result["capabilities"], source,
    )
    if report["profile"]["roots"] != audit_result["format_roots"]:
        errors.append("profile roots do not match runtime declaration")
    errors.extend(audit_result["format_blockers"])
    report["capability_gaps"] = capability_gaps(audit_result["capabilities"])
    ids = {test for case in cases if case["status"] in {"passing", "definition_only"}
           for test in case["executable_test_ids"]}
    if not ids:
        raise ValueError("no executable evidence")
    print(f"Executing {len(ids)} exact witnesses", flush=True)
    # A timeout must leave an explicitly incomplete diagnostic, never a pass.
    write_json(
        OUTPUT / "gaps.json",
        {**report, "ok": False, "phase": "running witnesses"},
        indent=None,
        sort_keys=True,
        ensure_ascii=True,
        trailing_newline=False,
        mkdir=False,
    )
    (OUTPUT / "summary.md").write_text(
        "# Rules coverage incomplete\nWitness execution did not finish.\n", encoding="utf-8"
    )
    passed, failures = execute(ids)
    errors.extend(failures)
    report["witnesses"] = {"requested": len(ids), "passed": len(passed)}
    locations = audit_result["owner_locations"]
    report["unresolved_owners"] = sorted(k for k, v in locations.items() if not v)
    report.update(evaluate(index["rules"], cases, passed, locations=locations))
    report["open_status"] = dict(Counter(c["status"] for c in cases))


def capability_gaps(capabilities):
    """Require the capability itself to have traceable owners and evidence."""
    if not capabilities:
        raise ValueError("empty capability inventory")
    return {
        key: row for key, row in capabilities.items()
        if (row["closure_blockers"] or row["missing_static_witness"] or row["unresolved_test_ids"]
            or not row["owners"] or row["unresolved_owners"])
    }


def complete(report):
    return (not report["errors"] and report["raw_verified"] is True and report["inventory"] > 0
            and report["verified"] == report["accounted"] == report["inventory"]
            and not report["gaps"] and not report["profile"]["gaps"]
            and report["profile"]["reviewed"] == report["inventory"]
            and not report["capability_gaps"])


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    report = {"errors": []}
    try:
        analyze(report)
        ok = complete(report)
    except Exception as exc:
        report["errors"].append(f"{type(exc).__name__} {exc}")
        ok = False
    report["ok"] = ok
    counts = {
        "inventory": report.get("inventory"), "accounted": report.get("accounted"),
        "verified": report.get("verified"), "direct": report.get("direct"),
        "unknown_scope": sum("scope_unknown" in gaps
                             for gaps in report.get("profile", {}).get("gaps", {}).values()),
        "definitions_verified": report.get("verified_by_type", {}).get("definition_only", 0),
        "unknown_type": report.get("by_type", {}).get("unclassified", 0),
        "behavioral": report.get("by_type", {}).get("behavioral"),
        "direct_behavioral": report.get("direct_behavioral"),
        "verified_behavioral": report.get("verified_by_type", {}).get("behavioral", 0),
        "profile_reviewed": report.get("profile", {}).get("reviewed"),
    }
    previous = OUTPUT / "counts.json"
    if previous.exists():
        try:
            old = read(previous)
            report["delta"] = {k: v - old[k] for k, v in counts.items()
                               if type(v) is int and type(old.get(k)) is int}
        except (ValueError, AttributeError, OSError) as exc:
            report["errors"].append(f"invalid previous summary {exc}")
            report["ok"] = ok = False
    lines = ["# Rules coverage " + ("PASS" if ok else "FAIL"), "",
             *(f"- {k} = {v}" for k, v in counts.items()),
             f"- Raw source verified = {report.get('raw_verified', False)}",
             f"- Blocked capabilities = {len(report.get('capability_gaps', {}))}",
             f"- Changes = {report.get('delta', 'no prior result')}",
             "- Inspect gaps.json for failed dependencies, evidence and profile scope.",
             *(f"- {e[:300]}" for e in report["errors"][:10])]
    summary = "\n".join(lines) + "\n"
    (OUTPUT / "summary.md").write_text(summary, encoding="utf-8")
    write_json(OUTPUT / "gaps.json", report, indent=None, sort_keys=True, ensure_ascii=True, trailing_newline=False, mkdir=False)
    write_json(OUTPUT / "counts.json", counts, indent=None, sort_keys=True, ensure_ascii=True, trailing_newline=False, mkdir=False)
    print(summary)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
