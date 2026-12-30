"""Reconcile bounded observations against the pinned stock decision and resume routes."""

import argparse
import json
from pathlib import Path
import re

from join_runtime_evidence import decode, keyed, open_pinned, require
from reconcile_native import checked_digest, digest, source_identity


BASELINE_COMMIT = "403081a5a76d11e28db3ef5b862d66ecdfc4e320"
BASELINE_SHA256 = "3f0fc4de422e6a90a9fd34c21beed8aa7c83fa2b894b156a297b4bc39f933c53"
DISPATCH = {
    "common_decision_dispatch": "quorune/decision_completion.py",
    "engine_decision_prefix": "quorune/engine.py",
    "scheme_additional_decision": "quorune/schemes.py",
}
CASE_ID = re.compile(r"[a-z0-9][a-z0-9_.-]*\Z")
EVIDENCE_SCOPES = {"related", "bounded_stock", "bounded_native", "bounded_pair"}
OBSERVATION_FIELDS = {
    "group", "stock_route", "case_id", "evidence_scope", "scope", "observed_source", "evidence",
}

DECISION_LEADS = {
    "state": {
        "opening.hand", "mulligan.declare", "mulligan.bottom", "graveyard.order", "cleanup.discard", "state.sector",
    },
    "actions": {"cast.assist", "selection.cascade_action", "selection.exile_cast", "selection.splice_cast"},
    "combat": {
        "aura.entry", "combat.attackers", "combat.block_entry", "combat.block_payment", "combat.blockers",
        "combat.choose_lone_blocker", "combat.damage", "battle.enter_protector", "battle.siege_defeated",
        "state.battle_protector",
    },
    "events": {
        "replacement.order", "draw.team_order", "draw.discard", "draw.library_bottom",
        "draw.library_kind", "draw.miracle_reveal", "draw.replacement", "draw.reveal",
    },
    "effects": {
        "exile.pile_choice", "search.exile_replacement", "search.fetch", "semantic.choice",
        "semantic.search", "semantic.storm", "semantic.target",
    },
    "layers": {"permanent.composition_order", "permanent.timestamp_order", "permanent.transform_opponent"},
    "scheduler": {
        "priority", "trigger.nominate", "trigger.order", "untap.optional_source",
        "choice.apnap", "state.commander_zone", "state.legend", "arbiter.resolve",
    },
    "artifacts": {"scheme.bottom"},
}

RESUME_LEADS = {
    "state": {"opening_hand_entry", "draw_library_choice_move"},
    "actions": {"special_discard", "mana_payment", "priority_action_cost", "land_entry"},
    "combat": {"combat_damage", "combat_token_aftermath", "state_based_destruction", "state_based_zone_change"},
    "events": {"scheduled_draw_result", "draw_dredge_mill", "draw_discard_or_mill", "resolving_entry"},
    "layers": {"face_up_copy"},
    "effects": {"conditional_return", "semantic_counter_completion", "semantic_intent_completion", "semantic_preparation"},
    "scheduler": {"turn_boundary_skip", "turn_counter_action", "turn_start_skip"},
}


def leads_for(routes, leads):
    owners = {route: owner for owner, names in leads.items() for route in names}
    require(sum(map(len, leads.values())) == len(owners) and owners.keys() == routes.keys(),
            "Pinned route identities and ownership do not reconcile")
    return owners


def route_rows(raw):
    require(digest(raw) == BASELINE_SHA256, "The archived stock decision audit has changed")
    audit = decode(raw)
    decisions = {name: (path, lines) for field, path in DISPATCH.items() for name, lines in audit[field].items()}
    resumes = {
        name: ("quorune/replacement_decisions.py", lines)
        for name, lines in audit["explicit_replacement_order_resume_kinds"].items()
    }
    require(len(decisions) == sum(len(audit[field]) for field in DISPATCH) == 47 and len(resumes) == 22,
            "A pinned decision or literal resume is missing")
    rows = {}
    for group, routes, leads in (
        ("decision", decisions, DECISION_LEADS),
        ("replacement_resume", resumes, RESUME_LEADS),
    ):
        owners = leads_for(routes, leads)
        for name, (path, lines) in sorted(routes.items()):
            rows[(group, name)] = {
                "group": group, "stock_route": name, "stock_source": path, "m0_lines": lines,
                "semantic_lead": owners[name], "grant_owner": "scheduler",
                "observations": [], "complete_native_route_credit": False,
            }
    return rows


def inspect_literal_checkpoint(route, raw):
    checkpoint = decode(raw)
    require(checkpoint["kind"] == "authoritative-checkpoint" and checkpoint["schema_version"] == 3,
            "Literal resume evidence needs the exact held stock v3 checkpoint")
    pending = checkpoint["state"]["pending_decision"]
    require(isinstance(pending, dict) and pending["kind"] == "replacement.order"
            and pending["actors"] and "choose" in pending["allowed_actions"]
            and pending["continuation"].get("replacement_resume_kind") == route,
            f"Held stock checkpoint does not have the claimed literal resume: {route}")


def attach_observations(rows, document, *, repo, source, root):
    require(set(document) == {"schema_version", "source", "inventory_sha256", "observations"}
            and type(document["schema_version"]) is int and document["schema_version"] == 1
            and document["source"] == source and document["inventory_sha256"] == BASELINE_SHA256,
            "Decision inventory annotations do not bind the exact candidate and archived audit")
    require(isinstance(document["observations"], list)
            and all(isinstance(item, dict) and OBSERVATION_FIELDS <= item.keys()
                    and item.keys() <= OBSERVATION_FIELDS | {"literal_stock_checkpoint"}
                    for item in document["observations"]),
            "Missing or unknown scoped decision annotation fields")
    observed = keyed(document["observations"],
                     lambda row: (row["group"], row["stock_route"], row["case_id"]), "decision case")
    checked_sources = {source["commit"]: source}
    for (group, route, case), item in sorted(observed.items()):
        require((group, route) in rows and isinstance(case, str) and CASE_ID.fullmatch(case),
                f"Unrecognized original route or malformed case identity: {group}/{route}/{case}")
        require(item["evidence_scope"] in EVIDENCE_SCOPES and isinstance(item["scope"], str) and item["scope"].strip(),
                f"Case requires an exact evidence scope: {case}")
        state = item["observed_source"]
        commit = state["commit"]
        if commit not in checked_sources:
            checked_sources[commit] = source_identity(repo, commit)
        require(state == checked_sources[commit], f"Case has the wrong immutable observed source: {case}")
        references = keyed(item["evidence"], lambda row: row["file"], "scoped evidence")
        require(references and len({row["sha256"] for row in references.values()}) == len(references),
                f"Expected distinct sealed raw receipt evidence: {case}")
        literal_file = item.get("literal_stock_checkpoint")
        require(literal_file is None or (isinstance(literal_file, str) and group == "replacement_resume"
                                         and literal_file in references
                                         and item["evidence_scope"] in {"bounded_stock", "bounded_pair"}),
                f"Historical literal needs its own actual held stock evidence: {case}")
        for name, reference in references.items():
            checked_digest(reference["sha256"])
            raw = open_pinned(root, reference)
            if name == literal_file:
                inspect_literal_checkpoint(route, raw)
        rows[(group, route)]["observations"].append({
            "case_id": case, "evidence_scope": item["evidence_scope"], "scope": item["scope"],
            "observed_source": state, "literal_stock_resume": route if literal_file is not None else None,
            "literal_stock_checkpoint": literal_file,
            "exact_evidence_sha256": {name: row["sha256"] for name, row in sorted(references.items())},
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("repo", "audit", "annotations", "evidence-root", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--candidate", required=True, help="Full immutable candidate commit")
    args = parser.parse_args()
    source = source_identity(args.repo, args.candidate)
    rows = route_rows(args.audit.read_bytes())
    raw = args.annotations.read_bytes()
    attach_observations(rows, decode(raw), repo=args.repo, source=source,
                        root=args.evidence_root.resolve(strict=True))
    report = {
        "schema_version": 1, "scope": "Pinned stock routes and separately sealed, bounded observations.",
        "source": source, "baseline_commit": BASELINE_COMMIT, "inventory_sha256": BASELINE_SHA256,
        "annotations_sha256": digest(raw), "stock_decision_routes": 47, "explicit_stock_replacement_resume_routes": 22,
        "outside_explicit_resume_census": [
            "generic semantic fallback", "life-team continuation", "unavailable land-payment recovery",
        ],
        "observed_routes": sum(bool(row["observations"]) for row in rows.values()),
        "complete_route_credit": 0, "rows": list(rows.values()),
    }
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(f"47 decisions, 22 literal stock resumes, {report['observed_routes']} observed routes, zero complete-route credit")


if __name__ == "__main__":
    main()
