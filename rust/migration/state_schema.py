"""Account for pinned M0 declarations and evidenced native storage.

Reads pinned Git objects, never imports or executes the Python rules engine.
The adjacent declarative contract is the pinned M0 semantic partition.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
import hashlib
import importlib.util
import json
import re
import subprocess
from pathlib import Path

M0 = "403081a5a76d11e28db3ef5b862d66ecdfc4e320"
SCHEMA_VERSION = 1
SUITE_SCHEMA_VERSION = 1
EXPECTED_DECLARED_FIELDS = 370
EXPECTED_SUPPLEMENTS = 8
EXPECTED_OPEN_CARRIERS = 7
EXPECTED_STATE_MARKERS = 72
EXPECTED_CONFIG_MARKERS = 6
EXPECTED_MARKER_SLOTS = EXPECTED_STATE_MARKERS + EXPECTED_CONFIG_MARKERS
RUST_ROOT = Path(__file__).resolve().parents[1]
RULES_RUNTIME_SRC = RUST_ROOT / "rules-runtime" / "src" / "game"
RULES_PROFILE_PATH = RUST_ROOT / "game-types" / "src" / "markers.rs"
ARTIFACTS_PATH = RUST_ROOT / "game-types" / "src" / "card.rs"
OBJECT_FORMS_PATH = RULES_RUNTIME_SRC / "state" / "object_forms.rs"
# Extended native paths recorded when --sync-rules-profile is requested (kept
# separate from NATIVE_PATH so existing m1/m2 --check baselines stay unchanged).
EXTENDED_NATIVE_PATH = {
    ("CardInstance", "face_down"): "card.face_down, card.face_down_form (FaceDownForm), card.turn_face_up_cost, card.manifest_arrival",
}
GIT_COMMIT_RE = re.compile(r"[0-9a-f]{40}")
SUMMARY_RE = re.compile(
    r"^test result: (ok|FAILED)\. (\d+) passed; (\d+) failed; (\d+) ignored; "
    r"(\d+) measured; (\d+) filtered out",
    flags=re.M,
)
TARGET_RE = re.compile(
    r"^\s*(?:Running (?:unittests )?([^\s(]+\.rs)(?= )|Doc-tests ([^\s]+))",
    flags=re.M,
)
PASSED_RE = re.compile(r"^test (\S+) \.\.\. ok$", flags=re.M)
ERROR_RE = re.compile(r"^error(?:\[|:)", flags=re.M)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git_blob(repo: Path, revision: str, path: str) -> bytes:
    return subprocess.check_output(
        ["git", "show", f"{revision}:{path}"], cwd=repo,
    )

# A prefix here describes the historic storage boundary, not an executed path.
STORAGE = {
    "GameState": "state",
    "GameConfig": "state.config",
    "PlayerState": "state.players.*",
    "CardInstance": "state.cards.*",
    "CombatState": "state.combat",
    "StackItem": "state.stack.*",
    "DelayedTrigger": "state.delayed_triggers.*",
    "DecisionGroup": "state.pending_decision",
    "Capability": "active_capabilities.*",
    "Event": "events.jsonl.*",
    "YieldPolicy": "state.players.*.yield_policy",
    "TurnEntry": "state.current_turn or state.extra_turns.*",
}
OUT_OF_BODY = {
    ("GameState", "_draft_colors"): "private draft setup",
    ("GameState", "_registered_reveals"): "private draft setup",
    ("GameState", "_scheme_registration"): "private scheme setup",
    ("GameState", "planar_table"): "private planar setup",
    ("GameState", "events"): "events.jsonl",
    ("GameState", "capabilities"): "active_capabilities metadata, credentials omitted",
    ("GameState", "action_opportunities"): "state.action_opportunities or opportunities.jsonl",
    ("GameState", "influence_snapshot"): "state.influence_seats / influence_turn_marker / influence_turn_version",
    ("GameState", "turn_reversal_count"): "state.turn_direction",
}
# Exact declaration rows with a writer/reader in the native cohort. The
# remaining rows are preserved verbatim in compatible archives only.
NATIVE = {
    "GameState": "game_id config players cards turn_order stack delayed_triggers damage_prevention_shields damage_redirections continuous_effects pending_trigger_batches combat events pending_decision active_player priority_player priority_passes turn_sequence step game_over winner draw revision timestamp_sequence ref_counters",
    "GameConfig": "starting_life poison_to_lose commander_damage_to_lose opening_hand_size free_mulligans first_player_draws_on_turn_one seed",
    "PlayerState": "seat name life poison in_game mana_pool zones commander_casts commander_damage_received turns_begun land_plays_remaining max_hand_size mulligans_taken kept_hand attempted_empty_draw",
    "CardInstance": "object_id ref oracle_id owner controller zone is_token is_commander commander_designation_id commander_zone_choice_logical_id zone_change_counter zone_timestamp has_left_battlefield tapped counters marked_damage deathtouch_damage acquired_control_turn_count acquired_control_timestamp entered_battlefield_turn_sequence revealed_to known_to object_kind",
    "CombatState": "attackers_declared blockers_declared attackers blockers damage_step_index first_strike_step",
    "StackItem": "stack_id kind controller card_object_id source_object_id semantic_key targets",
    "DecisionGroup": "decision_id kind actors allowed_actions payload_by_actor responses continuation",
    "Event": "event_id actor code details visibility",
    "TurnEntry": "player",
}
# Public/attached/legacy fields or general schedules with deliberately narrow
# native behavior. Values can exist in a snapshot without an admitted producer.
PARTIAL = {
    "GameState": "stack delayed_triggers damage_prevention_shields damage_redirections continuous_effects pending_trigger_batches combat events pending_decision step ref_counters",
    "PlayerState": "poison zones commander_casts commander_damage_received",
    "CardInstance": "ref object_id is_token is_commander commander_zone_choice_logical_id counters object_kind revealed_to known_to acquired_control_turn_count",
    "CombatState": "attackers_declared blockers_declared attackers blockers damage_step_index first_strike_step",
    "StackItem": "kind targets",
    "DecisionGroup": "kind allowed_actions payload_by_actor responses continuation",
    "Event": "actor code details visibility",
}
TYPED_ONLY = {
    "CardInstance": "face_down phased_out attached_to attachments",
    "PlayerState": "energy attachments",
}
NATIVE_PREFIX = {
    "GameState": "state",
    "GameConfig": "state.config",
    "PlayerState": "player",
    "CardInstance": "card",
    "CombatState": "state.combat",
    "StackItem": "state.scheduler.stack[*]",
    "DecisionGroup": "state.scheduler.pending",
    "Event": "state.events.journal[*]",
    "TurnEntry": "state.scheduler.turn",
}
# Python declaration name to current native storage where the spelling or
# owning region differs. Identical ordinary field names need no override.
NATIVE_PATH = {
    ("GameState", "turn_order"): "state.players order",
    ("GameState", "active_player"): "state.scheduler.turn.active",
    ("GameState", "priority_player"): "state.scheduler.turn.priority",
    ("GameState", "priority_passes"): "state.scheduler pass state",
    ("GameState", "step"): "state.scheduler.turn.step",
    ("GameState", "turn_sequence"): "state.scheduler.turn.number",
    ("GameState", "stack"): "state.scheduler.stack",
    ("GameState", "pending_decision"): "state.scheduler pending decision",
    ("GameState", "game_over"): "state.result",
    ("GameState", "winner"): "state.result",
    ("GameState", "draw"): "state.result",
    ("GameState", "timestamp_sequence"): "state.timestamp",
    ("GameState", "ref_counters"): "native object/physical/decision/stack/occurrence counter owners",
    ("GameState", "delayed_triggers"): "state.events.triggers delayed work",
    ("GameState", "pending_trigger_batches"): "state.events.triggers pending occurrences",
    ("GameState", "damage_prevention_shields"): "state.events.damage prevention rules",
    ("GameState", "damage_redirections"): "state.events.damage redirection rules",
    ("GameState", "events"): "state.events.journal",
    ("GameConfig", "seed"): "state.rng.seed",
    ("PlayerState", "seat"): "player.id",
    ("PlayerState", "name"): "player.label",
    ("PlayerState", "mana_pool"): "player.mana",
    ("PlayerState", "commander_damage_received"): "player.commander_damage",
    ("CardInstance", "object_id"): "card.id and card.physical",
    ("CardInstance", "ref"): "card.public_ref",
    ("CardInstance", "oracle_id"): "card.definition",
    ("CardInstance", "is_token"): "card.kind",
    ("CardInstance", "object_kind"): "card.kind",
    ("CardInstance", "is_commander"): "card.commander",
    ("CardInstance", "commander_designation_id"): "card.commander",
    ("CardInstance", "commander_zone_choice_logical_id"): "card.commander_zone_pending and card.incarnation",
    ("CardInstance", "zone_change_counter"): "card.incarnation",
    ("CardInstance", "zone_timestamp"): "card.timestamp",
    ("CardInstance", "acquired_control_turn_count"): "card.control_since",
    ("CardInstance", "acquired_control_timestamp"): "card.control_timestamp",
    ("CardInstance", "entered_battlefield_turn_sequence"): "card.entered_on",
    ("CombatState", "attackers"): "state.combat.attacks",
    ("CombatState", "blockers"): "state.combat.blocks",
    ("CombatState", "damage_step_index"): "state.combat.damage",
    ("CombatState", "first_strike_step"): "state.combat.damage",
    ("StackItem", "stack_id"): "state.scheduler.stack[*].id",
    ("StackItem", "kind"): "state.scheduler.stack[*].object.kind",
    ("StackItem", "controller"): "state.scheduler.stack[*].object.controller",
    ("StackItem", "card_object_id"): "state.scheduler.stack[*].object.source for spells",
    ("StackItem", "source_object_id"): "state.scheduler.stack[*].object.source",
    ("StackItem", "semantic_key"): "state.scheduler.stack[*].object.program",
    ("StackItem", "targets"): "state.scheduler.stack[*].object.targets",
    ("DecisionGroup", "decision_id"): "state.scheduler.pending.id",
    ("DecisionGroup", "actors"): "state.scheduler.pending.actor and scheduler opening/combat queues",
    ("DecisionGroup", "allowed_actions"): "native scheduler and action offer generation",
    ("DecisionGroup", "payload_by_actor"): "native scheduler choice formation",
    ("DecisionGroup", "responses"): "native scheduler typed progression",
    ("DecisionGroup", "continuation"): "state.scheduler.pending.kind typed variants",
    ("Event", "event_id"): "state.events.journal[*].id",
    ("Event", "actor"): "typed fields of state.events.journal[*].kind",
    ("Event", "code"): "state.events.journal[*].kind",
    ("Event", "details"): "state.events.journal[*].kind",
    ("Event", "visibility"): "event projection scoped by viewer and private event form",
    ("TurnEntry", "player"): "state.scheduler.turn.active",
}



# Rows here describe the native representation; v3 admission is maintained
# independently in state_compatibility.py. Evidence must come from the tested
# source candidate and exact passing selectors, not declarations alone.
# Anchors name project-relative canonical owners, including shared leaf crates.
M2_PROOFS = {
    "equipment": {
        "anchors": [
            ("rust/rules-runtime/src/game/state/links.rs", "attach_to_object"),
            ("rust/rules-runtime/src/game/state/objects.rs", "validate_object_links"),
            ("rust/rules-runtime/src/game/effects/modifiers.rs", "attach_to_object"),
        ],
        "tests": [
            "game::state::tests::reattachment_and_departure_keep_exact_reciprocal_edges",
            "game::actions::tests::equip_uses_sorcery_timing_explicit_controlled_target_and_shared_attachment",
        ],
    },
    "layer_keyword": {
        "anchors": [("rust/rules-runtime/src/game/layers/modifiers.rs", "TimedModifier"),
                    ("rust/rules-runtime/src/game/state.rs", "continuous_effects")],
        "tests": [
            "game::layers::tests::temporary_keywords_and_invalid_journal_shapes_are_checked",
            "game::layers::tests::native_real_skill_protects_an_artifact_creature_from_a_prior_bolt",
        ],
    },
    "stack_context": {
        "anchors": [
            ("rust/rules-runtime/src/game/scheduler/types.rs", "trigger_context"),
            ("rust/rules-runtime/src/game/scheduler/continuation.rs", "validate_stack_entry"),
            ("rust/rules-runtime/src/game/events/occurrences.rs", "TriggerReceiptId"),
        ],
        "tests": [
            "real_sram_binds_to_equipment_cast_but_not_an_unqualified_artifact_spell",
            "native_v2_held_cast_entry_token_and_live_damage_interaction",
            "triggered_targets_are_nominated_from_the_live_offer_and_rechecked_on_resolution",
        ],
    },
    "opening_clock": {
        "anchors": [
            ("rust/rules-runtime/src/game/scheduler/types.rs", "TurnState"),
            ("rust/rules-runtime/src/game/scheduler/execution.rs", "begin_turn"),
            ("rust/rules-runtime/src/game/view/browser.rs", "step_name"),
        ],
        "tests": ["initial_commander_turn_draw_uses_starting_roster"],
    },
    "decision_stamp": {
        "anchors": [("rust/rules-runtime/src/game/scheduler/types.rs", "issued_revision"),
                    ("rust/rules-runtime/src/game/scheduler.rs", "validate_pending_header")],
        "tests": ["final_pass_on_a_spell_resumes_once_after_declining_commander_move"],
    },
    "history": {
        "anchors": [
            ("rust/rules-runtime/src/game/events.rs", "departures: DepartureHistory"),
            ("rust/rules-runtime/src/game/events/departures.rs", "pub(super) fn validate("),
        ],
        "tests": [
            "equivalent_raid_order_is_a_private_suggestion_and_keeps_six_stack_items",
            "native_v2_held_cast_entry_token_and_live_damage_interaction",
        ],
    },
    "combat": {
        "anchors": [
            ("rust/rules-runtime/src/game/combat.rs", "ordinary_second_damage"),
            ("rust/rules-runtime/src/game/combat/declarations.rs", "had_attackers"),
            ("rust/rules-runtime/src/game/combat/damage.rs", "ordinary_second_damage"),
        ],
        "tests": [
            "first_strike_commander_choice_resumes_then_ordinary_damage_replays_once",
            "ordinary_combat_damage_is_simultaneous_and_grants_priority_after_both_deaths",
            "equivalent_raid_order_is_a_private_suggestion_and_keeps_six_stack_items",
        ],
    },
    "delayed": {
        "anchors": [
            ("rust/rules-runtime/src/game/effects/delayed.rs", "pub(crate) struct DelayedTrigger {"),
            ("rust/rules-runtime/src/game/effects/delayed.rs", "pub enum DelayClock {"),
        ],
        "tests": ["delayed_work_places_apnap_and_keeps_a_started_batch_closed"],
    },
    "terminal": {
        "anchors": [("rust/rules-runtime/src/game/state.rs", "pub enum GameResult"),
                    ("rust/rules-runtime/src/game/scheduler/types.rs", "PlayerEliminated")],
        "tests": [
            "unblocked_lethal_damage_closes_the_duel_through_normal_priority",
            "four_player_commander_damage_eliminates_by_physical_designation",
        ],
    },
    "object_discriminants": {
        "anchors": [("rust/game-types/src/object.rs", "pub enum ObjectKind {"),
                    ("rust/rules-runtime/src/game/state.rs", "pub commander:")],
        "tests": [
            "game::state::tests::cessation_removes_token_membership_without_movement_or_rng",
            "game::state::tests::commander_choices_are_incarnation_local_and_control_is_not_a_zone_change",
        ],
    },
    "event_tail": {
        "anchors": [("rust/rules-runtime/src/game/events.rs", "fn last_event"),
                    ("rust/rules-runtime/src/game/events.rs", "pub fn tail")],
        "tests": ["native_v2_held_cast_entry_token_and_live_damage_interaction"],
    },
}

# status, actual location, proof, first supported wave or prior-accounting
# correction, and the remaining boundary for the legacy declaration.
M2_DELTA = {
    ("CardInstance", "attached_to"): (
        "native_subset", "card.attached_to", "equipment", "M2",
        "Exact reciprocal Equipment to phased-in battlefield object; broader Aura, player and historical variant links remain gated.",
    ),
    ("CardInstance", "attachments"): (
        "native_subset", "card.attachments", "equipment", "M2",
        "Exact reciprocal incoming Equipment links and departure detach; this does not admit player attachments.",
    ),
    ("CardInstance", "temporary_keywords"): (
        "native_subset", "state.continuous_effects[*].modifier", "layer_keyword", "M1 correction; M2 expanded",
        "Owned resolution-created keyword/duration journal scoped by current incarnation; legacy annotation and arbitrary durations stay gated.",
    ),
    ("StackItem", "context"): (
        "native_subset", "state.scheduler.stack[*].{trigger_context,trigger_occurrence,trigger_source_damage,public_announcement}", "stack_context", "M2",
        "Typed cast, entry, attack, damage and life trigger context and causal source receipts; legacy open payloads are not admitted by this row.",
    ),
    ("GameState", "turn_history"): (
        "native_subset", "state.events.{journal,departures}", "history", "M2",
        "Native frozen occurrence facts and bounded exact attack departure history; full historical turn ledger is not mapped.",
    ),
    ("GameState", "current_turn"): (
        "native_subset", "state.scheduler.turn", "opening_clock", "M1 correction",
        "Ordinary active seat/turn/stage. Extra-turn legacy TurnEntry source and skip families are not implied.",
    ),
    ("GameState", "phase"): (
        "native_derived", "scheduler.turn.step via view.browser.step_name", "opening_clock", "M1 correction",
        "Phase derives from typed stage for admitted native turns; no second phase scalar.",
    ),
    ("GameState", "started"): (
        "native_derived", "state.scheduler.turn.number > 0", "opening_clock", "M1 correction",
        "Ordinary started transition derives from a real first turn, not initialization of the opening decision.",
    ),
    ("GameState", "event_sequence"): (
        "native_derived", "state.events.journal.last().id via events.tail", "event_tail", "M1 correction",
        "Native event ID tail only; exact v3 trace gaps and historic offset remain separate codec obligations.",
    ),
    ("GameState", "eliminated_players"): (
        "native_derived", "state.players[*].in_game and SchedulerEvent::PlayerEliminated in native journal order", "terminal", "M1 correction",
        "Derived native inactive cohort and emitted departure order; unconverted legacy chronology is not admitted.",
    ),
    ("GameState", "game_over"): (
        "native_derived", "state.result.is_some()", "terminal", "M1 accounting correction",
        "Presence of authoritative native GameResult is the terminal signal; no second mutable flag.",
    ),
    ("GameState", "winner"): (
        "native_derived", "state.result == GameResult::Winner(seat)", "terminal", "M1 accounting correction",
        "Ordinary terminal winner seat projects from the single result enum.",
    ),
    ("GameState", "draw"): (
        "native_derived", "state.result == GameResult::Draw", "terminal", "M1 accounting correction",
        "The draw flag is a projection of the same result enum, not separate storage. The witness observes the stock false flag on a terminal win.",
    ),
    ("CardInstance", "is_commander"): (
        "native_derived", "card.commander.is_some()", "object_discriminants", "M1 accounting correction",
        "Presence of a physical designation; no separate mutable boolean.",
    ),
    ("CardInstance", "is_token"): (
        "native_derived", "card.kind == ObjectKind::Token", "object_discriminants", "M1 accounting correction",
        "The token flag derives from the runtime object kind; exact cessation is separately witnessed.",
    ),
    ("CombatState", "had_attacking_creature"): (
        "native_subset", "state.combat.had_attackers", "combat", "M1 correction",
        "Declaration occurrence survives immediate combat relationship changes for admitted attack forms.",
    ),
    ("CombatState", "ordinary_second_damage_combatants"): (
        "native_subset", "state.combat.ordinary_second_damage", "combat", "M1 correction",
        "Exact identities for native regular step after first strike; legacy alternate forms remain gated.",
    ),
    ("CombatState", "attack_target_context"): (
        "native_subset", "state.combat.attacks and EventKind::AttackersDeclared frozen recipient facts", "combat", "M2",
        "Typed native public declaration recipient/ordinary defending-seat relation; active M2 receipt uses player recipients.",
    ),
    ("DecisionGroup", "created_revision"): (
        "native", "state.scheduler.pending.issued_revision", "decision_stamp", "M1.1 correction",
        "Every new decision binds its actual native revision; old native snapshot absence resolves through its compatibility rule.",
    ),
    ("DelayedTrigger", "trigger_id"): (
        "native_subset", "state.events.triggers.delayed[*].id", "delayed", "M1 correction",
        "First-class retained numeric delayed-work identity; expiration and prior v3 IDs remain separate.",
    ),
    ("DelayedTrigger", "controller"): (
        "native_subset", "state.events.triggers.delayed[*].spec.controller", "delayed", "M1 correction",
        "Delayed transition preserves controller through checked clock and APNAP placement.",
    ),
    ("DelayedTrigger", "source_object_id"): (
        "native_subset", "state.events.triggers.delayed[*].spec.source.id", "delayed", "M1 correction",
        "Typed optional exact delay source; a new physical incarnation cannot replace it.",
    ),
    ("DelayedTrigger", "source_logical_object_id"): (
        "native_subset", "state.events.triggers.delayed[*].spec.source.incarnation", "delayed", "M1 correction",
        "Generation-stamped delay source reference; legacy encoded composite name not a live field.",
    ),
    ("DelayedTrigger", "event_kind"): (
        "native_subset", "state.events.triggers.delayed[*].clock boundary discriminator", "delayed", "M1 correction",
        "Only typed EndStep/Upkeep delay clocks are supported.",
    ),
    ("DelayedTrigger", "condition"): (
        "native_subset", "state.events.triggers.delayed[*].clock", "delayed", "M1 correction",
        "Typed turn-and-seat clock predicate; arbitrary old event dictionaries are not supported.",
    ),
    ("DelayedTrigger", "stack_template"): (
        "native_subset", "state.events.triggers.delayed[*].spec.{source,controller,card,ability}", "delayed", "M1 correction",
        "Bound pinned ability creates actual ordered stack work; no live arbitrary old stack-template dictionary.",
    ),
}

def git_source(repo: Path, path: str) -> str:
    return git_blob(repo, M0, path).decode("utf-8")


def declarations(repo: Path, model_map: dict):
    paths = {name.rsplit(".", 1)[0].replace(".", "/") + ".py" for name in model_map}
    trees = {path: ast.parse(git_source(repo, path), filename=path) for path in paths}
    for name, groups in model_map.items():
        module, model = name.rsplit(".", 1)
        path = module.replace(".", "/") + ".py"
        kind = next(node for node in trees[path].body if isinstance(node, ast.ClassDef) and node.name == model)
        fields = {entry.target.id: entry for entry in kind.body
                  if isinstance(entry, ast.AnnAssign) and isinstance(entry.target, ast.Name)}
        families = {}
        for family, selector in groups.items():
            if selector.startswith("@suffix:"):
                names = [key for key in fields if key.endswith(selector.removeprefix("@suffix:"))]
            else:
                names = selector.split()
            for field in names:
                assert field in fields and field not in families, (model, field)
                families[field] = family
        assert set(families) == set(fields), model
        native_slots = set(NATIVE.get(model, "").split())
        partial_slots = set(PARTIAL.get(model, "").split())
        typed_slots = set(TYPED_ONLY.get(model, "").split())
        assert partial_slots <= native_slots, (model, partial_slots - native_slots)
        assert not typed_slots.intersection(native_slots), model
        assert native_slots | typed_slots <= set(fields), (model, (native_slots | typed_slots) - set(fields))
        for field, entry in fields.items():
            wire = OUT_OF_BODY.get((model, field), f"{STORAGE[model]}.{field}")
            status = "archive"
            if field in partial_slots:
                status = "native_subset"
            elif field in native_slots:
                status = "native"
            elif field in typed_slots:
                status = "typed_only"
            yield {
                "model": model,
                "field": field,
                "family": families[field],
                "origin": f"{path}:{entry.lineno}",
                "python_type": ast.unparse(entry.annotation),
                "legacy_location": wire,
                "native_status": status,
                "native_location": (
                    NATIVE_PATH.get((model, field), f"{NATIVE_PREFIX[model]}.{field}")
                    if status != "archive" else None
                ),
            }



def verify_independent_roots(contract: dict) -> None:
    for key, item_key, count in (
        ("supplemental_state_roots", "root", EXPECTED_SUPPLEMENTS),
        ("open_carrier_contracts", "field", EXPECTED_OPEN_CARRIERS),
    ):
        rows = contract[key]
        if len(rows) != count or len({row[item_key] for row in rows}) != count:
            raise ValueError(f"expected {count} distinct {key}")


def m2_storage_report(
    repo: Path, rows: list[dict], source_receipt: Path, verification_log: Path,
    suite_receipt: Path,
) -> dict:
    source_bytes = source_receipt.read_bytes()
    packaged = json.loads(source_bytes)
    tree = packaged["source"]["candidate_tree"]
    if not GIT_COMMIT_RE.fullmatch(tree):
        raise ValueError("expected an exact packaged source tree")
    suite_bytes = suite_receipt.read_bytes()
    suite = json.loads(suite_bytes)
    source_hash = sha256_bytes(source_bytes)
    verification_bytes = verification_log.read_bytes()
    verification_hash = sha256_bytes(verification_bytes)
    if (
        suite.get("schema_version") != SUITE_SCHEMA_VERSION
        or suite.get("kind") != "native-game-full-strict-verification"
        or suite.get("result") != "pass"
        or suite.get("candidate_tree") != tree
        or suite.get("source_receipt_sha256") != source_hash
    ):
        raise ValueError("full strict-suite receipt does not bind the packaged source tree")
    verification = "\n".join(verification_bytes.decode("utf-8-sig").splitlines())
    summaries = SUMMARY_RE.findall(verification)
    targets = TARGET_RE.findall(verification)
    passed_rows = PASSED_RE.findall(verification)
    passed = set(passed_rows)
    passing_count = sum(int(count) for _, count, *_ in summaries)
    if (
        not summaries
        or not passed_rows
        or len(targets) != len(summaries)
        or any(status != "ok" or any(map(int, other)) for status, _, *other in summaries)
        or len(passed_rows) != passing_count
        or ERROR_RE.search(verification)
    ):
        raise ValueError("M2 evidence requires a complete passing unfiltered strict suite")
    if suite.get("strict_log_sha256") != verification_hash:
        raise ValueError("strict-suite log differs from the verified suite receipt")

    path_blobs = {}
    proof_manifest = {}
    for name, proof in M2_PROOFS.items():
        missing = set(proof["tests"]) - passed
        if missing:
            raise ValueError(f"missing passing {name} fixtures: {sorted(missing)}")
        anchors = []
        for path, symbol in proof["anchors"]:
            if path not in path_blobs:
                path_blobs[path] = git_blob(repo, tree, path)
            blob = path_blobs[path]
            raw_hash = sha256_bytes(blob)
            lf_blob = blob.replace(b"\r\n", b"\n")
            translated_hashes = {
                raw_hash,
                sha256_bytes(lf_blob),
                sha256_bytes(lf_blob.replace(b"\n", b"\r\n")),
            }
            packaged_hash = packaged["rust_input_sha256"].get(path)
            if packaged_hash not in translated_hashes:
                raise ValueError(f"packaged Rust input digest differs from M2 Git blob: {path}")
            lines = blob.decode("utf-8-sig").splitlines()
            line = next((index for index, text in enumerate(lines, start=1) if symbol in text), None)
            if line is None:
                raise ValueError(f"source tree does not contain {symbol} in {path}")
            anchors.append({
                "file": path,
                "line": line,
                "anchor": symbol,
                "git_blob_sha256": raw_hash,
                "compiled_input_sha256": packaged_hash,
                "source_match": "exact" if packaged_hash == raw_hash else "line_endings_only",
            })
        proof_manifest[name] = {"source": anchors, "passing_tests": proof["tests"]}

    changed = set()
    before = Counter(row["native_status"] for row in rows)
    for row in rows:
        identity = row["model"], row["field"]
        delta = M2_DELTA.get(identity)
        if delta is None:
            continue
        status, location, proof, provenance, scope = delta
        if status == row["native_status"] and location == row["native_location"]:
            raise ValueError(f"redundant storage delta for {identity}")
        row["m1_native_status"] = row["native_status"]
        row["m1_native_location"] = row["native_location"]
        row["native_status"] = status
        row["native_location"] = location
        row["native_storage_evidence"] = {
            "proof": proof,
            "provenance": provenance,
            "scope": scope,
        }
        changed.add(identity)
    if changed != set(M2_DELTA):
        raise ValueError(f"unknown state declarations in delta: {sorted(set(M2_DELTA) - changed)}")
    return {
        "storage_contract": "m2",
        "storage_source": packaged["source"],
        "storage_source_receipt_sha256": source_hash,
        "strict_suite_receipt_sha256": sha256_bytes(suite_bytes),
        "verification_log_sha256": verification_hash,
        "strict_suite_summaries": len(summaries),
        "strict_suite_passed_tests": passing_count,
        "m1_native_counts": dict(sorted(before.items())),
        "m2_native_counts": dict(sorted(Counter(row["native_status"] for row in rows).items())),
        "changed_declarations": len(changed),
        "storage_proofs": proof_manifest,
    }

def _load_compatibility_module():
    path = Path(__file__).with_name("state_compatibility.py")
    spec = importlib.util.spec_from_file_location("np_state_compatibility", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rules_profile_sync_summary(
    rules_profile_path: Path = RULES_PROFILE_PATH,
    artifacts_path: Path = ARTIFACTS_PATH,
    object_forms_path: Path = OBJECT_FORMS_PATH,
    *,
    keywords_path: Path | None = None,
) -> dict[str, object]:
    compat = _load_compatibility_module()
    report = compat.rules_profile_sync_report(
        rules_profile_path=rules_profile_path,
        artifacts_path=artifacts_path,
        object_forms_path=object_forms_path,
        keywords_path=keywords_path,
    )
    if (
        report["state_markers"] != EXPECTED_STATE_MARKERS
        or report["config_markers"] != EXPECTED_CONFIG_MARKERS
        or report["total_markers"] != EXPECTED_MARKER_SLOTS
        or report["unpinned_markers"] != 0
    ):
        raise ValueError("rules_profile.rs marker table is out of sync or contains None entries")
    return {
        "state_markers": report["state_markers"],
        "config_markers": report["config_markers"],
        "total_markers": report["total_markers"],
        "unpinned_markers": report["unpinned_markers"],
        "marker_table_sha256": report["marker_table_sha256"],
        "native_vocabulary": report["native_vocabulary"],
        "extended_native_paths": {
            f"{model}.{field}": location
            for (model, field), location in EXTENDED_NATIVE_PATH.items()
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--contract", default=Path(__file__).with_name("state_contract.json"), type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--storage-contract", choices=("m1", "m2"), default="m1")
    parser.add_argument("--source-receipt", type=Path)
    parser.add_argument("--verification-log", type=Path)
    parser.add_argument("--suite-receipt", type=Path)
    parser.add_argument("--sync-rules-profile", action="store_true",
                        help="Verify all 78 rules_profile.rs markers (0 None) and embed live CardType/Keyword/FaceDownForm vocabulary")
    parser.add_argument("--check-markers", action="store_true",
                        help="Verify rules_profile.rs markers and live enum vocabulary without reading M0 git history")
    parser.add_argument("--rules-profile", type=Path, default=RULES_PROFILE_PATH)
    parser.add_argument("--artifacts", type=Path, default=ARTIFACTS_PATH)
    parser.add_argument("--keywords", type=Path,
                        help="Separate Keyword enum source; custom --artifacts files otherwise retain the combined-enum contract")
    parser.add_argument("--object-forms", type=Path, default=OBJECT_FORMS_PATH)
    args = parser.parse_args()
    if args.check_markers:
        summary = rules_profile_sync_summary(
            args.rules_profile, args.artifacts, args.object_forms, keywords_path=args.keywords,
        )
        if args.output:
            args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(summary, indent=2, sort_keys=True))
        return
    if not args.repo or not args.output:
        parser.error("--repo and --output are required unless --check-markers is used")
    contract = json.loads(args.contract.read_text(encoding="utf-8-sig"))
    if contract["commit"] != M0:
        raise ValueError("incorrectly pinned State contract")
    verify_independent_roots(contract)
    rows = list(declarations(args.repo, contract["models"]))
    if len(rows) != EXPECTED_DECLARED_FIELDS:
        raise ValueError(f"expected all {EXPECTED_DECLARED_FIELDS} declared State fields, found {len(rows)}")
    data = {
        "version": SCHEMA_VERSION,
        "baseline_commit": M0,
        "notice": "Legacy locations are attribution paths. Raw bytes preserve all historical keys, including aliases. Native status describes the implementation scope of a field, not fixture execution evidence. Typed-only fields exist in a native state shape but supported creation or restore for their full behavior remains unavailable.",
        "fields": rows,
        "supplements": contract["supplemental_state_roots"],
        "open_carriers": contract["open_carrier_contracts"],
    }
    if args.storage_contract == "m2":
        if not all((args.source_receipt, args.verification_log, args.suite_receipt)):
            parser.error("M2 storage reporting requires --source-receipt, --verification-log and --suite-receipt")
        data["version"] = 2
        data["notice"] = (
            "Storage is independent from historical v3 import. Native-derived rows reuse "
            "existing authoritative values, not separate slots. A native subset names its "
            "supported boundary. Unchanged rows retain the M1.1 census classification."
        )
        data.update(m2_storage_report(
            args.repo, rows, args.source_receipt, args.verification_log, args.suite_receipt,
        ))
    if args.sync_rules_profile:
        data["rules_profile_sync"] = rules_profile_sync_summary(
            args.rules_profile, args.artifacts, args.object_forms,
            keywords_path=args.keywords,
        )
    result = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if args.check:
        if args.output.read_text(encoding="utf-8-sig") != result:
            raise ValueError("stale generated State schema")
    else:
        args.output.write_text(result, encoding="utf-8")
    print(f"State schema v{data['version']}: {len(rows)} declarations from {M0}")


if __name__ == "__main__":
    main()
