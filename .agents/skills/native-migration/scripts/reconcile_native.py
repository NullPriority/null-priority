"""Reconcile a frozen capability ledger with reviewed, exact-source native evidence.

A passing test or a bounded witness can be recorded without granting capability
credit. Only explicit review, complete scoped case coverage, production-path
evidence, and strict standalone/dependency evidence can grant full credit.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess


RULES_ROOT = PurePosixPath("quorune/rules")
REGISTRY = RULES_ROOT / "capability-registry.json"
SOURCE_FIELDS = frozenset({"commit", "tree"})
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
GIT_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")


def checked_digest(value: object) -> str:
    if not isinstance(value, str) or SHA256.fullmatch(value) is None:
        raise ValueError("Expected a lowercase SHA-256 digest")
    return value


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def record(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError(f"Duplicate JSON key: {key!r}")
        value[key] = item
    return value


def read_json(data: bytes):
    return json.loads(data, object_pairs_hook=record)


def git(repo: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(repo), *args])


def source_identity(repo: Path, commit: str) -> dict[str, str]:
    if not isinstance(commit, str) or GIT_ID.fullmatch(commit) is None:
        raise ValueError("Supply the full immutable candidate commit")
    actual = git(repo, "rev-parse", f"{commit}^{{commit}}").decode("ascii").strip()
    if actual != commit:
        raise ValueError("The selected revision is not the requested commit")
    return {
        "commit": actual,
        "tree": git(repo, "rev-parse", f"{commit}^{{tree}}").decode("ascii").strip(),
    }


def git_blob(repo: Path, commit: str, path: str | PurePosixPath) -> bytes:
    relative = PurePosixPath(path)
    if relative.is_absolute() or ".." in relative.parts or ":" in str(relative) or "\\" in str(relative):
        raise ValueError(f"Expected a Git-relative source path: {path!s}")
    return git(repo, "show", f"{commit}:{relative.as_posix()}")


def registry_at(repo: Path, commit: str):
    index = read_json(git_blob(repo, commit, REGISTRY))
    rows = {}
    for shard in index["shards"]:
        path = RULES_ROOT / shard["path"]
        raw = git_blob(repo, commit, path)
        if digest(raw) != checked_digest(shard["sha256"]):
            raise ValueError(f"Capability shard digest disagrees: {path!s}")
        content = read_json(raw)["capabilities"]
        if len(content) != shard["count"]:
            raise ValueError(f"Capability shard row count disagrees: {path!s}")
        ids = [row["id"] for row in content]
        if ids != sorted(ids) or not ids or ids[0] != shard["first_id"] or ids[-1] != shard["last_id"]:
            raise ValueError(f"Capability shard ID bounds disagree: {path!s}")
        for row in content:
            identity = row["id"]
            if identity in rows:
                raise ValueError(f"Duplicate registry capability: {identity}")
            rows[identity] = row
    if len(index["shards"]) != index["shard_count"] or len(rows) != index["capability_count"]:
        raise ValueError("Capability registry count disagrees")
    return index, rows


def ledger_at(repo: Path, summary_path: Path):
    summary = read_json(summary_path.read_bytes())
    source = source_identity(repo, summary["head"])
    if source["tree"] != summary["tree"]:
        raise ValueError("Frozen baseline tree disagrees")
    index, source_rows = registry_at(repo, source["commit"])
    ledger_file = summary["ledger"]
    if Path(ledger_file).name != ledger_file or "\\" in ledger_file:
        raise ValueError("Frozen ledger filename must be a sibling of the summary")
    raw = summary_path.with_name(ledger_file).read_bytes()
    if digest(raw) != checked_digest(summary["sha256"]):
        raise ValueError("Frozen ledger digest disagrees")
    ledger = {}
    for line in gzip.decompress(raw).splitlines():
        entry = read_json(line)
        identity = entry["id"]
        if identity in ledger:
            raise ValueError(f"Duplicate frozen capability: {identity}")
        if identity not in source_rows or entry["baseline"] != source_rows[identity]:
            raise ValueError(f"Frozen row disagrees with pinned source: {identity}")
        if (
            entry["status"] != "inventoried"
            or entry["certified"] is not False
            or entry["retired"] is not False
            or any(entry[field] is not None for field in ("native_owner", "integration_revision", "parity"))
        ):
            raise ValueError(f"Frozen baseline contains later credit: {identity}")
        ledger[identity] = entry
    if (
        ledger.keys() != source_rows.keys()
        or len(ledger) != summary["capabilities"]
        or index["registry_version"] != summary["registry"]
        or summary["certified"] != 0
        or summary["exclusions"] != []
    ):
        raise ValueError("Frozen summary and capability population disagree")
    if dict(Counter(row["status"] for row in source_rows.values())) != summary["status"]:
        raise ValueError("Frozen capability status counts disagree")
    profile_counts = Counter(profile for row in source_rows.values() for profile in row["supported_profiles"])
    if dict(profile_counts) != summary["profiles"]:
        raise ValueError("Frozen profile membership counts disagree")
    for path, expected in summary["files"].items():
        if digest(git_blob(repo, source["commit"], path)) != checked_digest(expected):
            raise ValueError(f"Frozen source digest disagrees: {path}")
    return summary, ledger


def same_source(value, source: dict[str, str]) -> bool:
    return isinstance(value, dict) and value.keys() == SOURCE_FIELDS and value == source


def load_receipts(paths: list[Path], source: dict[str, str]) -> dict:
    receipts = {}
    for path in paths:
        data = path.read_bytes()
        identity = digest(data)
        if identity in receipts:
            raise ValueError(f"Duplicate evidence digest: {identity}")
        receipt = read_json(data)
        if receipt["schema_version"] != 1 or not same_source(receipt["source"], source):
            raise ValueError(f"Evidence has wrong schema or candidate source: {path!s}")
        if receipt["kind"] not in {"native-boundary", "standalone-isolation", "native-semantic", "application"}:
            raise ValueError(f"Unknown evidence kind: {receipt['kind']!r}")
        if receipt["result"] not in {"passed", "failed", "blocked"}:
            raise ValueError(f"Unknown evidence result: {receipt['result']!r}")
        receipts[identity] = receipt
    return receipts


def evidence_by_id(receipts: dict, reference, *, kind: str):
    identity = checked_digest(reference)
    receipt = receipts.get(identity)
    if not receipt or receipt["kind"] != kind or receipt["result"] != "passed":
        raise ValueError(f"Missing passing {kind} evidence: {identity}")
    return receipt


def complete_case_profiles(receipt: dict, capability_id: str) -> set[str]:
    proven = set()
    seen = set()
    for case in receipt["cases"]:
        identity = case["id"]
        if identity in seen:
            raise ValueError(f"Duplicate semantic case: {identity}")
        seen.add(identity)
        if case["result"] != "passed" or case["coverage"] != "full":
            continue
        if capability_id in case["capability_ids"]:
            profiles = case["profiles"]
            if not isinstance(profiles, list) or not profiles or any(
                not isinstance(profile, str) or not profile for profile in profiles
            ):
                raise ValueError(f"Missing or malformed case profiles: {identity}")
            proven.update(profiles)
    return proven


def reviewed_credits(
    summary: dict, source: dict[str, str], original: dict, candidate: dict, receipts: dict, review: dict | None,
) -> dict:
    if review is None:
        return {}
    if (
        review["schema_version"] != 1
        or review["baseline_ledger_sha256"] != summary["sha256"]
        or not same_source(review["source"], source)
        or not isinstance(review["reviewer"], str)
        or not review["reviewer"].strip()
    ):
        raise ValueError("Independent review identity, schema or source does not match")
    claims = review["capabilities"]
    if not claims:
        return {}
    boundary = evidence_by_id(receipts, review["dependency_receipt"], kind="native-boundary")
    isolation = evidence_by_id(receipts, review["isolation_receipt"], kind="standalone-isolation")
    if (
        boundary["selected_graph"]["python_packages"] != []
        or boundary["linkage"]["python_libraries"] != []
        or boundary["strict_execution"]["result"] != "passed"
        or isolation["python_unavailable"] is not True
        or isolation["completed_scenarios"] < 1
        or isolation["attempted_rules_fallbacks"] != 0
        or checked_digest(boundary["binary_sha256"]) != checked_digest(isolation["binary_sha256"])
    ):
        raise ValueError("Standalone boundary evidence is incomplete or refers to another executable")
    credits = {}
    for claim in claims:
        identity = claim["id"]
        if identity in credits or identity not in candidate:
            raise ValueError(f"Duplicate claim or absent candidate capability: {identity}")
        current = candidate[identity]
        if current["status"] != "trusted":
            raise ValueError(f"Claimed candidate capability is not trusted: {identity}")
        old_profiles = set(original.get(identity, {}).get("baseline", {}).get("supported_profiles", ()))
        current_profiles = set(current["supported_profiles"])
        required = old_profiles | current_profiles
        if old_profiles - current_profiles or not required or set(claim["profiles"]) != required:
            raise ValueError(f"Claim drops or omits a supported profile: {identity}")
        if not isinstance(claim["rationale"], str) or not claim["rationale"].strip():
            raise ValueError(f"Claim omits independent review rationale: {identity}")
        semantic = evidence_by_id(receipts, claim["semantic_receipt"], kind="native-semantic")
        app = evidence_by_id(receipts, claim["application_receipt"], kind="application")
        if (
            checked_digest(semantic["binary_sha256"]) != boundary["binary_sha256"]
            or app["production_path"] is not True
            or app["shared_core"] is not True
        ):
            raise ValueError(f"Claim uses a different executable or a nonproduction path: {identity}")
        for evidence in (semantic, app):
            if not required <= complete_case_profiles(evidence, identity):
                raise ValueError(f"Evidence leaves a capability or profile incomplete: {identity}")
        credits[identity] = {
            "reviewer": review["reviewer"],
            "profiles": sorted(required),
            "rationale": claim["rationale"],
            "semantic_receipt": claim["semantic_receipt"],
            "application_receipt": claim["application_receipt"],
        }
    return credits


def reconcile(repo: Path, summary_path: Path, candidate_commit: str, evidence_paths: list[Path], review_path: Path | None):
    summary, ledger = ledger_at(repo, summary_path)
    source = source_identity(repo, candidate_commit)
    candidate_index, candidate = registry_at(repo, source["commit"])
    receipts = load_receipts(evidence_paths, source)
    review = read_json(review_path.read_bytes()) if review_path else None
    credits = reviewed_credits(summary, source, ledger, candidate, receipts, review)

    candidate_only = set(candidate) - set(ledger)
    new_trusted = {identity for identity in candidate_only if candidate[identity]["status"] == "trusted"}
    tracked = set(ledger) | new_trusted
    changes = {
        "added_trusted_ids": sorted(new_trusted),
        "added_untrusted_ids": sorted(candidate_only - new_trusted),
        "removed_baseline_ids": sorted(set(ledger) - set(candidate)),
        "changed_baseline_ids": sorted(
            identity for identity in set(ledger) & set(candidate)
            if ledger[identity]["baseline"] != candidate[identity]
        ),
        "lowered_or_removed_profiles": {
            identity: sorted(missing)
            for identity, entry in ledger.items()
            if (
                missing := set(entry["baseline"]["supported_profiles"])
                - set(candidate.get(identity, {}).get("supported_profiles", ()))
            )
        },
    }
    remaining = tracked - credits.keys()
    return {
        "schema_version": 1,
        "source": source,
        "baseline_source": {"commit": summary["head"], "tree": summary["tree"]},
        "baseline_ledger_sha256": summary["sha256"],
        "candidate_registry": candidate_index["registry_version"],
        "scope": "Registered capabilities. Whole/partial card behavior census and game completion are separate.",
        "baseline_count": len(ledger),
        "candidate_registry_count": len(candidate),
        "tracked_capability_count": len(tracked),
        "certified_count": len(credits),
        "remaining_count": len(remaining),
        "changes": changes,
        "evidence": {
            identity: {"kind": receipt["kind"], "result": receipt["result"]}
            for identity, receipt in sorted(receipts.items())
        },
        "certified": dict(sorted(credits.items())),
        "uncertified_ids": sorted(remaining),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True, help="Path to the frozen baseline.json summary")
    parser.add_argument("--candidate", required=True, help="Full immutable candidate commit")
    parser.add_argument("--evidence", type=Path, action="append", default=[])
    parser.add_argument("--review", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = reconcile(args.repo, args.baseline, args.candidate, args.evidence, args.review)
    data = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as out:
            out.write(data)
        print(
            f"{result['certified_count']} certified of {result['tracked_capability_count']} tracked"
            f" capability IDs, {result['remaining_count']} pending"
        )
    else:
        print(data, end="")


if __name__ == "__main__":
    main()
