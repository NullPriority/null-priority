"""Diagnose a renamed, unmerged generated-census proposal. Never write a ledger.

Run with the checkout's CPython 3.12. The optional patch is for human review
and must be a new file outside the checkout. This is not a history check.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from difflib import unified_diff
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

POLICY = "platform/rules-subsystems.json"
HISTORY = "coverage/harvest-outcome-history.json"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--base", required=True, help="Full PR base SHA")
    parser.add_argument("--base-bundle", required=True, type=Path)
    parser.add_argument("--patch", type=Path, help="New external path for a suggested policy diff")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    # Do not ask a partial clone to populate itself during a read-only probe.
    # Missing historical objects are handled only by the repository reader.
    os.environ["GIT_NO_LAZY_FETCH"] = "1"

    def git(*command):
        return subprocess.check_output(["git", "-C", str(root), *command])

    require(Path(git("rev-parse", "--show-toplevel").decode().strip()).resolve() == root, "Expected worktree root")
    head = git("rev-parse", "HEAD").decode().strip()
    sys.path.insert(0, str(root))
    from scripts import harvest_outcome_history as history
    from scripts.update_rules_scheduler import _validate_policy, validate_bundle_policy
    from scripts.batched_support_measurement import PROBE_ID

    require(history._durable_main_tip(root) == args.base, "Durable main is not the requested PR base")
    require(git("merge-base", args.base, head).decode().strip() == args.base, "Base is not an ancestor")
    require((root / HISTORY).read_bytes().replace(b"\r\n", b"\n") == git("show", head + ":" + HISTORY),
            "Review uncommitted history first")
    raw = git("show", head + ":" + POLICY).decode()
    working = (root / POLICY).read_text(encoding="utf-8")
    source = json.loads(raw)
    work = source["work_selection"]
    declaration = history.validated_semantic_transition_declaration(work["semantic_transition_declaration"])
    require(declaration["outcome_kind"] == "harvest", "Not a harvest delivery")
    base = json.loads(git("show", args.base + ":" + HISTORY))
    current = json.loads(git("show", head + ":" + HISTORY))
    for payload in (base, current):
        unsigned = dict(payload)
        require(unsigned.pop("fingerprint") == history._hash(unsigned)
                and payload["semantic_outcome_status"] == "current" and payload["pending_transition"] is None,
                "Ledger needs owner validation")
    require(current["entries"][:-1] == base["entries"]
            and current["non_harvest_transitions"] == base["non_harvest_transitions"],
            "Expected one unmerged harvest above the unchanged durable history")
    prior = history._validate_content_entry(current["entries"][-1])
    tip = history._latest_semantic_receipt(base["entries"], base["non_harvest_transitions"])
    require(prior["base_receipt"] == tip, "The existing proposal does not have the exact durable base")
    require(not history._content_transition_is_landed(root, prior["transition_id"]), "Proposal already landed")
    history.durable_report_blobs(root, args.base, base_bundle=args.base_bundle)
    report = dict(head=head, base=args.base, archive_sha256=hashlib.sha256(args.base_bundle.read_bytes()).hexdigest(),
                  prior=prior["transition_id"], proposed=declaration["transition_id"])
    if history._declaration_revises_unlanded_content_entry(declaration, prior):
        require(working == raw, "Review uncommitted policy first")
        with history._historical_semantic_projection_scope():
            _validate_policy(work)
        print(json.dumps(dict(report, identity="aligned", full_history_check_required=True)))
        return
    old, new = prior["bundle_id"], declaration["bundle_id"]
    require(old != new and prior["candidate_ids"] == [old] and declaration["candidate_ids"] == [new],
            "Unexpected candidate shape")
    require(not prior.get("measurement_id"), "Use owner review to retain an existing measured identity")
    require(prior["family_ids"] == declaration["family_ids"]
            and set(prior["capability_ids"]) <= set(declaration["capability_ids"]),
            "The legacy scope is not retained. Review the delivery separately")
    require(declaration["compiler_version"] != prior["head_receipt"]["compiler_version"],
            "Keep same-compiler proposal corrections separate")
    prior_measurement = "measurement:" + old.split(":", 1)[1]
    proposed_measurement = "measurement:" + new.split(":", 1)[1]
    require(declaration.get("measurement_id") == proposed_measurement, "Not a generated measurement")
    proposed = deepcopy(source)
    fixed = proposed["work_selection"]
    bundles = fixed["coverage_family"]["candidate_bundles"]
    require(not any(item["bundle_id"] == old for item in bundles), "Prior identity already registered")
    delivery, = [item for item in bundles if item["bundle_id"] == new]
    require(delivery["measurement_status"] == "generated_probe" and delivery["measurement_probe_id"] == PROBE_ID
            and delivery["member_family_ids"] == declaration["family_ids"]
            and delivery["canonical_owner_ids"] == ["capability:" + value for value in declaration["capability_ids"]],
            "Measurement scope does not match the declared delivery")
    delivery["bundle_id"] = old
    fixed["semantic_transition_declaration"].update(
        bundle_id=old, candidate_ids=[old], measurement_id=prior_measurement,
    )
    updated = history.validated_semantic_transition_declaration(fixed["semantic_transition_declaration"])
    require(history._declaration_revises_unlanded_content_entry(updated, prior), "Owner would not replace proposal")
    with history._historical_semantic_projection_scope():
        _validate_policy(fixed)
    bundles, _ = validate_bundle_policy(fixed["coverage_family"])
    require(sum(item["bundle_id"] == old for item in bundles) == 1, "Corrected identity is not unique")
    revised = raw.replace(json.dumps(new), json.dumps(old)).replace(
        json.dumps(proposed_measurement), json.dumps(prior_measurement))
    require(json.loads(revised) == proposed, "Additional consumers require independent review")
    require(working in (raw, revised), "Review unrelated policy changes first")
    patch = "".join(unified_diff(raw.splitlines(True), revised.splitlines(True), "a/" + POLICY, "b/" + POLICY))
    require(git("rev-parse", "HEAD").decode().strip() == head and history._durable_main_tip(root) == args.base,
            "Selected source moved during review")
    if args.patch:
        target = args.patch.resolve()
        require(not target.is_relative_to(root), "Write the patch outside the checkout")
        with target.open("xb") as artifact:
            artifact.write(patch.encode())
    print(json.dumps(dict(report, identity="renamed", working_identity="repaired" if working == revised else "renamed",
          current_bundle=new, suggested_bundle=old,
          suggested_measurement=prior_measurement, preserved_owners=len(delivery["canonical_owner_ids"]),
          preserved_families=len(delivery["member_family_ids"]), patch_sha256=hashlib.sha256(patch.encode()).hexdigest(),
          full_history_check_required=True), indent=2))


if __name__ == "__main__":
    main()
