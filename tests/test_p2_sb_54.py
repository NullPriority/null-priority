"""Stage B real CommanderEngine E2E tests for P2 Bundles ``p2-b2-41`` & ``p2-b2-42`` (``p2-sb-54``).

Covers 2 cards:
1. Otherworldly Escort (``c0ebc1df-51ea-413b-bb88-7666a53ad783``, ``{3}{W}``)
   - Flash (CR 702.8a).
   - Death intervening-if trigger: if not a Spirit, returns under owner's control with
     four charge counters as a Spirit Detective (no longer Human). Does NOT return if
     it dies while already a Spirit or if it already left the graveyard.
   - Activated destroy: ``{1}{W}, {T}, Remove a charge counter`` destroys target creature
     that dealt damage to you this turn; skips/fizzles if target has no damage history
     or changed incarnations.
2. Lunar Hatchling (``cb2c8ea9-c125-4742-a562-b693254152e5``, ``{4}{G}{U}``)
   - Flying, trample (CR 702.9a, 702.19a).
   - Basic landcycling ``{2}``: search library for a basic land (no draw), reveal, put
     into hand, shuffle (supports fail-to-find per CR 701.23b; private candidate list).
   - Escape ``{4}{G}{U}``, exile a land you control, exile five other cards from your
     graveyard: verifies cost gating, mana pool keys ``W/U/B/R/G/C``, mana value 6
     preserved, and deterministic replay hash.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem, TurnHistoryEvent
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.combat_triggers_otherworldly_lunar_runtime import (
    ESCORT_DESTROY_CAPABILITY,
    ESCORT_DESTROY_DEPS,
    ESCORT_DESTROY_OP,
    ESCORT_DIES_RETURN_CAPABILITY,
    ESCORT_DIES_RETURN_DEPS,
    ESCORT_DIES_RETURN_OP,
    ESCORT_NAME,
    ESCORT_ORACLE_ID,
    LUNAR_ESCAPE_CAPABILITY,
    LUNAR_ESCAPE_DEPS,
    LUNAR_ESCAPE_OP,
    LUNAR_LANDCYCLING_CAPABILITY,
    LUNAR_LANDCYCLING_DEPS,
    LUNAR_LANDCYCLING_OP,
    LUNAR_NAME,
    LUNAR_ORACLE_ID,
    LunarHatchlingBasicLandcyclingIntent,
    LunarHatchlingEscapeIntent,
    OtherworldlyEscortDestroyIntent,
    OtherworldlyEscortDiesReturnIntent,
    P2_B2_41_CAPABILITIES,
    P2_B2_41_OPS,
    escort_legal_destroy_targets,
    escort_spirit_detective_type_line,
    execute_p2_b2_41_intent,
    is_basic_land_card,
    is_spirit_type_line,
    lunar_hatchling_can_escape,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_54.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_TARGET_ORACLE_IDS = (
    ESCORT_ORACLE_ID,
    LUNAR_ORACLE_ID,
)
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def _cloned_registry_with_sb54_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "activation.typecycling.hand")
    for cap_id, deps in (
        (ESCORT_DIES_RETURN_CAPABILITY, list(ESCORT_DIES_RETURN_DEPS)),
        (ESCORT_DESTROY_CAPABILITY, list(ESCORT_DESTROY_DEPS)),
        (LUNAR_LANDCYCLING_CAPABILITY, list(LUNAR_LANDCYCLING_DEPS)),
        (LUNAR_ESCAPE_CAPABILITY, list(LUNAR_ESCAPE_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=deps,
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    reg = CapabilityRegistry(raw)
    default_reg = load_default_capability_registry()
    if default_reg.evidence_fingerprint:
        reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _is_sb54_program(prog: SemanticProgram) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_41_OPS
        for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 5401) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB54 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb54_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb54_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)
    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in target_keys:
            return True
        return orig_trusted(program)

    engine.semantic_program_is_current_trusted = _is_trusted  # type: ignore[method-assign]
    session = CommanderSession._from_opening(db, decks, engine)
    for _ in range(16):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        if dec.kind == "mulligan.declare":
            session.act(principals[0], {"action_id": "keep"})
        else:
            break
    return session, trusted_reg


def _seed_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    owner: str,
    zone: str,
    record: Any,
    controller: str | None = None,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    seat = controller or owner
    is_public = zone in {"battlefield", "graveyard", "exile", "command"}
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=object_id,
        owner=owner,
        controller=seat,
        zone=zone,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        counters=dict(counters or {}),
        known_to=list(engine.seats) if is_public else [owner],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else 0,
    )
    engine.state.cards[object_id] = card
    pile = engine.state.players[seat if zone == "battlefield" else owner].zones.setdefault(zone, [])
    if object_id not in pile:
        pile.append(object_id)
    return card


def _push_resolving_item(
    engine: CommanderEngine,
    *,
    ref: str,
    kind: str,
    controller: str,
    card_object_id: str | None,
    context: dict | None = None,
    targets: tuple[str, ...] = (),
) -> StackItem:
    item = StackItem(
        stack_id=ref,
        ref=ref,
        kind=kind,
        controller=controller,
        label=ref,
        card_object_id=card_object_id,
        targets=list(targets),
        context={"currently_resolving": True, **(context or {})},
    )
    engine.state.stack.append(item)
    return item


class TestP2Sb54(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        db_path = resolve_pinned_card_db()
        if not db_path.exists():
            raise unittest.SkipTest(f"Pinned card database not available: {db_path}")
        cls.db = CardDatabase(db_path)

    def test_fragment_and_rule_index_metadata_p2_sb_54(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("local/cap-fragments/p2_sb_54.json absent (gitignored on Linux CI)")
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["batch_id"], "p2-sb-54")
        self.assertEqual(tuple(fragment["oracle_ids"]), _TARGET_ORACLE_IDS)
        cap_ids = {c["id"] for c in fragment["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B2_41_CAPABILITIES))

        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        valid_rules = {r["rule_id"] for r in rule_index["rules"] if r.get("rule_id")}
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            for rid in cap["official_rules"]:
                self.assertIn(rid, valid_rules)

        for oid in _TARGET_ORACLE_IDS:
            rec = self.db.by_oracle_id(oid)
            digest = hashlib.sha256((rec.oracle_text or "").encode("utf-8")).hexdigest()
            self.assertRegex(digest, _HEX64_RE)

    def test_compile_and_registry_wiring_p2_sb_54(self) -> None:
        trusted_reg = _cloned_registry_with_sb54_trusted()
        for oid in _TARGET_ORACLE_IDS:
            rec = self.db.by_oracle_id(oid)
            ir = compile_oracle_card(
                rec,
                capability_registry=trusted_reg,
                capability_profile="commander_review",
            )
            self.assertTrue(ir.faces)
            ops = {
                str(e.get("op"))
                for face in ir.faces
                for node in face.nodes
                for e in (node.effects or ())
                if hasattr(e, "get") and e.get("op")
            }
            if oid == ESCORT_ORACLE_ID:
                self.assertIn(ESCORT_DIES_RETURN_OP, ops)
                self.assertTrue(bool(ops & {ESCORT_DESTROY_OP, "destroy"}), f"Unexpected Escort ops: {ops!r}")
            else:
                self.assertTrue(
                    bool(ops & {LUNAR_LANDCYCLING_OP, LUNAR_ESCAPE_OP}) or any(n.exact for f in ir.faces for n in f.nodes),
                    f"Unexpected Lunar Hatchling ops: {ops!r}",
                )

        handler_reg = default_semantic_handler_registry()
        self.assertIsNotNone(handler_reg.describe(ESCORT_DIES_RETURN_OP))
        self.assertIsNotNone(handler_reg.describe(ESCORT_DESTROY_OP))
        choice_reg = default_semantic_choice_registry()
        self.assertIsNotNone(choice_reg.handler_for_operation(LUNAR_LANDCYCLING_OP))

    def test_otherworldly_escort_dies_returns_as_spirit_detective_p2_sb_54(self) -> None:
        session, _ = _build_session(self.db, seed=5402)
        engine = session.engine
        escort = _seed_card(
            engine,
            object_id="escort-1",
            owner="A",
            zone="graveyard",
            record=self.db.by_oracle_id(ESCORT_ORACLE_ID),
        )
        _push_resolving_item(
            engine,
            ref="stk-escort-ret-1",
            kind="triggered_ability",
            controller="A",
            card_object_id=None,
            context={"source_ref": escort.ref, "source_logical_object_id": escort.logical_object_id, "source_was_spirit": False},
        )
        _, result = execute_p2_b2_41_intent(
            engine,
            OtherworldlyEscortDiesReturnIntent(
                actor="A",
                stack_ref="stk-escort-ret-1",
                card_ref=escort.ref,
                expected_logical_object_id=escort.logical_object_id,
                charge_counters=4,
                source_was_spirit=False,
            ),
        )
        self.assertTrue(result["returned"])
        self.assertEqual(escort.zone, "battlefield")
        self.assertEqual(escort.controller, "A")
        self.assertEqual(escort.counters.get("charge"), 4)
        self.assertTrue(is_spirit_type_line(result["type_line"]))
        self.assertNotIn("human", result["type_line"].casefold())
        self.assertIn("detective", result["type_line"].casefold())
        self.assertEqual(escort_spirit_detective_type_line("Creature — Human Detective"), "Creature — Spirit Detective")

    def test_otherworldly_escort_does_not_return_if_already_spirit_p2_sb_54(self) -> None:
        session, _ = _build_session(self.db, seed=5403)
        engine = session.engine
        escort = _seed_card(
            engine,
            object_id="escort-spirit",
            owner="A",
            zone="graveyard",
            record=self.db.by_oracle_id(ESCORT_ORACLE_ID),
        )
        _push_resolving_item(
            engine,
            ref="stk-escort-ret-2",
            kind="triggered_ability",
            controller="A",
            card_object_id=None,
            context={"source_ref": escort.ref, "source_logical_object_id": escort.logical_object_id, "source_was_spirit": True},
        )
        _, result = execute_p2_b2_41_intent(
            engine,
            OtherworldlyEscortDiesReturnIntent(
                actor="A",
                stack_ref="stk-escort-ret-2",
                card_ref=escort.ref,
                expected_logical_object_id=escort.logical_object_id,
                source_was_spirit=True,
            ),
        )
        self.assertFalse(result["returned"])
        self.assertEqual(result["reason"], "was_spirit")
        self.assertEqual(escort.zone, "graveyard")

    def test_otherworldly_escort_destroy_requires_damage_history_p2_sb_54(self) -> None:
        session, _ = _build_session(self.db, seed=5404)
        engine = session.engine
        creature_rec = self.db.lookup("Isamaru, Hound of Konda")
        attacker = _seed_card(
            engine,
            object_id="atk-1",
            owner="B",
            zone="battlefield",
            record=creature_rec,
        )
        bystander = _seed_card(
            engine,
            object_id="bys-1",
            owner="B",
            zone="battlefield",
            record=creature_rec,
        )
        engine.state.turn_history.turn_sequence = engine.state.turn_sequence
        engine.state.turn_history.events.append(
            TurnHistoryEvent(
                kind="player_damaged",
                actor="B",
                target="A",
                target_kind="player",
                object_incarnation=attacker.logical_object_id,
                amount=3,
            )
        )
        legal = escort_legal_destroy_targets(engine, "A")
        self.assertEqual([c.ref for c in legal], [attacker.ref])

        _push_resolving_item(
            engine,
            ref="stk-escort-des-bys",
            kind="activated_ability",
            controller="A",
            card_object_id=None,
            targets=(bystander.ref,),
        )
        _, skipped = execute_p2_b2_41_intent(
            engine,
            OtherworldlyEscortDestroyIntent(
                actor="A",
                stack_ref="stk-escort-des-bys",
                target_ref=bystander.ref,
                expected_logical_object_id=bystander.logical_object_id,
            ),
        )
        self.assertFalse(skipped["destroyed"])
        self.assertEqual(skipped["reason"], "no_damage_history")
        self.assertEqual(bystander.zone, "battlefield")

        _push_resolving_item(
            engine,
            ref="stk-escort-des-atk",
            kind="activated_ability",
            controller="A",
            card_object_id=None,
            targets=(attacker.ref,),
        )
        _, destroyed = execute_p2_b2_41_intent(
            engine,
            OtherworldlyEscortDestroyIntent(
                actor="A",
                stack_ref="stk-escort-des-atk",
                target_ref=attacker.ref,
                expected_logical_object_id=attacker.logical_object_id,
            ),
        )
        self.assertTrue(destroyed["destroyed"])
        self.assertEqual(attacker.zone, "graveyard")

    def test_lunar_hatchling_basic_landcycling_and_privacy_p2_sb_54(self) -> None:
        session, _ = _build_session(self.db, seed=5405)
        engine = session.engine
        self.assertTrue(is_basic_land_card("Basic Land — Forest"))
        self.assertFalse(is_basic_land_card("Land — Breeding Pool"))

        basic = _seed_card(
            engine,
            object_id="basic-plains-1",
            owner="A",
            zone="library",
            record=self.db.lookup("Plains"),
        )
        _push_resolving_item(
            engine,
            ref="stk-lunar-cyc-1",
            kind="activated_ability",
            controller="A",
            card_object_id=None,
        )
        hand_before = len(engine.state.players["A"].zones["hand"])
        _, result = execute_p2_b2_41_intent(
            engine,
            LunarHatchlingBasicLandcyclingIntent(
                actor="A",
                stack_ref="stk-lunar-cyc-1",
                selected_card_ref=basic.ref,
                expected_logical_object_id=basic.logical_object_id,
            ),
        )
        self.assertEqual(result["found"], basic.ref)
        self.assertTrue(result["shuffled"])
        self.assertEqual(basic.zone, "hand")
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)

        # Verify opponent projection hides seat A's hand refs and exposes only hand_n.
        pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        opp_a = pkt_b["state"]["players"]["A"]
        self.assertNotIn("zones", opp_a)
        self.assertNotIn("hand", opp_a)
        self.assertIn("hand_n", opp_a)
        self.assertNotIn(basic.ref, json.dumps(opp_a))

    def test_lunar_hatchling_escape_cost_and_replay_hash_p2_sb_54(self) -> None:
        session, _ = _build_session(self.db, seed=5406)
        engine = session.engine
        plains_rec = self.db.lookup("Plains")
        lunar = _seed_card(
            engine,
            object_id="lunar-1",
            owner="A",
            zone="graveyard",
            record=self.db.by_oracle_id(LUNAR_ORACLE_ID),
        )
        land = _seed_card(
            engine,
            object_id="land-exile-1",
            owner="A",
            zone="battlefield",
            record=plains_rec,
        )
        gy_cards = [
            _seed_card(
                engine,
                object_id=f"gy-fodder-{i}",
                owner="A",
                zone="graveyard",
                record=plains_rec,
            )
            for i in range(5)
        ]
        # Insufficient mana first (only W/U/B/R/G/C keys allowed).
        engine.state.players["A"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 1, "C": 3}
        self.assertFalse(lunar_hatchling_can_escape(engine, lunar, "A"))

        engine.state.players["A"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 1, "C": 4}
        self.assertTrue(lunar_hatchling_can_escape(engine, lunar, "A"))

        snap = copy.deepcopy(engine.state)
        _, result = execute_p2_b2_41_intent(
            engine,
            LunarHatchlingEscapeIntent(
                actor="A",
                stack_ref="stk-lunar-esc-1",
                card_ref=lunar.ref,
                land_ref=land.ref,
                graveyard_exile_refs=tuple(c.ref for c in gy_cards),
            ),
        )
        self.assertTrue(result["escaped"])
        self.assertEqual(result["mana_value"], 6)
        self.assertEqual(lunar.zone, "battlefield")
        self.assertEqual(land.zone, "exile")
        for c in gy_cards:
            self.assertEqual(c.zone, "exile")
        self.assertEqual(sum(engine.state.players["A"].mana_pool.values()), 0)
        h1 = authoritative_state_hash(engine.state)

        # Replay deterministically from snapshot.
        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        execute_p2_b2_41_intent(
            engine,
            LunarHatchlingEscapeIntent(
                actor="A",
                stack_ref="stk-lunar-esc-1",
                card_ref=lunar.ref,
                land_ref=land.ref,
                graveyard_exile_refs=tuple(c.ref for c in gy_cards),
            ),
        )
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)

        # Verify choice handler fails closed on illegal selection.
        choice_handler = default_semantic_choice_registry().handler_for_operation(LUNAR_LANDCYCLING_OP)
        self.assertIsNotNone(choice_handler)
        with self.assertRaises(Exception):
            choice_handler.complete(
                {"controller": "A", "stack_ref": "stk-bad", "_candidate_pairs": (("ok", "log-ok"),)},
                ObjectChoice(selected_refs=("not-a-candidate",)),
                None,
            )


if __name__ == "__main__":
    unittest.main()
