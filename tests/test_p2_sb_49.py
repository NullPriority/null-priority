"""Stage B real CommanderEngine E2E tests for P2 ``p2-sb-49`` (bundle ``p2-b2-34``).

Covers 2 ``life.change`` cards:
1. Ramirez DePietro, Pillager (``a3b8690e-ac47-444f-924e-ab2a12a85431``)
   - ETB: lose 2 life and create two Treasure tokens (exact & lowerable natively).
   - Combat-damage trigger: whenever one or more Pirates you control deal combat
     damage to a player, exile the top card of that player's library; castable
     for as long as it remains exiled (no lands per WotC ruling 2022-09-09 #51979;
     pay all costs & normal timing per #51980).
2. Exterminate! (``90b540ab-b05a-4d29-b896-7ff5da0b101d``)
   - Replicate—Tap an untapped Dalek you control (CR 702.56a-b, CR 302.6, CR 707.10,
     CR 115.7d).
   - Destroy target creature. Its controller loses 3 life (exact & lowerable natively).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.p2_mana_casting_02_runtime import (
    EXTERMINATE_CAPABILITY,
    EXTERMINATE_NAME,
    EXTERMINATE_ORACLE_ID,
    EXTERMINATE_REPLICATE_OP,
    EXTERMINATE_RUNTIME_DEPS,
    EXTERMINATE_TEMPLATE_ID,
    ExterminateReplicateCopiesIntent,
    P2_B2_34_CAPABILITIES,
    RAMIREZ_CAPABILITY,
    RAMIREZ_EXILE_OP,
    RAMIREZ_NAME,
    RAMIREZ_ORACLE_ID,
    RAMIREZ_RUNTIME_DEPS,
    RAMIREZ_TEMPLATE_ID,
    RamirezPirateExileCastIntent,
    collect_ramirez_combat_damage_triggers,
    eligible_exterminate_daleks,
    execute_exterminate_replicate_copies_intent,
    execute_ramirez_pirate_exile_cast_intent,
    exterminate_replicate_trigger_items,
    pay_exterminate_replicate_cost,
    ramirez_can_cast_exiled,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_49.json"

_TARGET_ORACLE_IDS = (RAMIREZ_ORACLE_ID, EXTERMINATE_ORACLE_ID)


def _cloned_registry_with_sb49_trusted() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "life.change.effect")
    for cap_id, deps in (
        (RAMIREZ_CAPABILITY, list(RAMIREZ_RUNTIME_DEPS)),
        (EXTERMINATE_CAPABILITY, list(EXTERMINATE_RUNTIME_DEPS)),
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
    if default_reg.evidence_fingerprint is not None:
        reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _is_sb49_program(prog: SemanticProgram) -> bool:
    caps = set(prog.capability_dependencies or ())
    return bool(caps & set(P2_B2_34_CAPABILITIES))


def _build_session(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B", "C"),
    seed: int = 49,
) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB49 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {seat: deck for seat in seats}
    trusted_reg = _cloned_registry_with_sb49_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=trusted_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            deps = tuple(prog.capability_dependencies or ())
            if _is_sb49_program(prog) or (
                deps and trusted_reg.closure(deps, profile="commander_review").trusted
            ):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player=seats[0], config=config, semantics=sem)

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
            res = session.act(principals[0], {"action_id": "keep"})
        else:
            break
        if not res.ok:
            break
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    tapped: bool = False,
    phased_out: bool = False,
    entered_turn: int = 0,
    is_token: bool = False,
    face_down: bool = False,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb49_seq"):
        engine._p2_sb49_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb49_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb49obj{engine._p2_sb49_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[-6:]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"} and not face_down
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        is_token=is_token,
        tapped=tapped,
        phased_out=phased_out,
        face_down=face_down,
        zone_timestamp=engine._next_zone_timestamp(),
        entered_battlefield_turn_sequence=entered_turn,
        known_to=list(engine.seats) if is_public else ([] if zone == "library" else [seat]),
        revealed_to=list(engine.seats) if is_public else [],
    )
    engine.state.cards[object_id] = card
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name: str,
    seat: str,
    zone: str,
    *,
    tapped: bool = False,
    phased_out: bool = False,
    entered_turn: int = 0,
) -> CardInstance:
    return _attach_card(
        engine,
        engine.card_db.lookup(name),
        seat,
        zone,
        tapped=tapped,
        phased_out=phased_out,
        entered_turn=entered_turn,
    )


def _clear_priority(engine: CommanderEngine) -> None:
    dec = engine.state.pending_decision
    if dec is not None and dec.kind == "priority":
        engine.permissions.invalidate_current()


def _resolve_until_empty(session: CommanderSession, max_steps: int = 40) -> None:
    engine = session.engine
    for _ in range(max_steps):
        dec = session.state.pending_decision
        if dec is not None and dec.kind == "trigger.order":
            actor = dec.actors[0]
            payload = dec.payload_by_actor.get(actor, {})
            order = [t["id"] if isinstance(t, dict) else t for t in payload.get("triggers", ())]
            res = session.act(f"pilot:{actor}", {"action_id": "order", "order": order})
            if not res.ok:
                raise AssertionError(f"trigger order failed for {actor}: {res.summary}")
            continue
        if engine.state.pending_trigger_batches and (dec is None or dec.kind == "priority"):
            _clear_priority(engine)
            begin_pending_trigger_batch(engine)
            dec = session.state.pending_decision
            if dec is not None and dec.kind != "priority":
                continue
            engine._grant_priority(engine.state.active_player)
            engine.pump()
            dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return
        if not engine.state.stack:
            if not engine.state.pending_trigger_batches:
                return
            continue
        principals = session.pending_principals()
        if not principals:
            engine._grant_priority(engine.state.active_player)
            engine.pump()
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")


def _make_damage_event(
    *,
    source_controller: str,
    target: str,
    source_subtypes: tuple[str, ...] = ("Human", "Pirate"),
    dealt_amount: int = 4,
    combat: bool = True,
    target_kind: str = "player",
    was_dealt: bool = True,
) -> SimpleNamespace:
    return SimpleNamespace(
        source_controller=source_controller,
        target=target,
        source_subtypes=source_subtypes,
        dealt_amount=dealt_amount,
        combat=combat,
        target_kind=target_kind,
        was_dealt=was_dealt,
    )


def _ramirez_trigger_prog(engine: CommanderEngine) -> SemanticProgram:
    return next(
        p for p in engine.semantics.programs_for_oracle(RAMIREZ_ORACLE_ID)
        if p.event == "damage.dealt"
    )


def _ramirez_etb_prog(engine: CommanderEngine) -> SemanticProgram:
    return next(
        p for p in engine.semantics.programs_for_oracle(RAMIREZ_ORACLE_ID)
        if p.event == "permanent.enter.self"
    )


def _push_exterminate_spell(
    engine: CommanderEngine,
    target: CardInstance,
    *,
    seat: str = "A",
) -> tuple[CardInstance, StackItem, SemanticProgram]:
    spell_prog = next(
        p for p in engine.semantics.programs_for_oracle(EXTERMINATE_ORACLE_ID)
        if p.event == "resolve"
    )
    card = _add_card(engine, EXTERMINATE_NAME, seat, "stack")
    sref = engine._next_ref("S")
    spell = StackItem(
        stack_id=engine._stable_runtime_id("stack", sref),
        ref=sref,
        kind="spell",
        controller=seat,
        label=EXTERMINATE_NAME,
        card_object_id=card.object_id,
        semantic_key=spell_prog.key,
        targets=[target.ref],
        visibility=list(engine.seats),
        context={
            "event": "resolve",
            "target_groups": {"target_0": [target.ref]},
            "target_snapshots": {target.ref: engine._target_snapshot(target.ref)},
            "targets_revalidated": False,
        },
    )
    engine.state.stack.append(spell)
    engine._grant_priority(engine.state.active_player)
    return card, spell, spell_prog


class P2Sb49FragmentHygieneTests(unittest.TestCase):
    def test_fragment_schema_and_hygiene_p2_sb_49(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_49.json not present")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["bundle"], "p2-sb-49")
        ids = {c["id"] for c in data["capabilities"]}
        self.assertEqual(ids, set(P2_B2_34_CAPABILITIES))
        rule_idx = json.loads((_ROOT / "rules" / "rule-index.json").read_text(encoding="utf-8"))
        rules_map = rule_idx.get("rules", rule_idx) if isinstance(rule_idx, dict) else rule_idx
        known_rules = set(rules_map.keys()) if isinstance(rules_map, dict) else {
            r.get("id") or r.get("rule_id") for r in rules_map if isinstance(r, dict)
        }
        for cap in data["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")
            for r in cap["official_rules"]:
                self.assertIn(r, known_rules, f"Unknown CR rule {r}")
            self.assertEqual(cap["blockers"], [])

    def test_registries_load_p2_b2_34_handlers_p2_sb_49(self) -> None:
        hreg = default_semantic_handler_registry()
        inv_ops = {h["operation"] for h in hreg.inventory()}
        self.assertIn(RAMIREZ_EXILE_OP, inv_ops)
        self.assertIn(EXTERMINATE_REPLICATE_OP, inv_ops)
        creg = default_semantic_choice_registry()
        desc = creg.describe(EXTERMINATE_REPLICATE_OP)
        self.assertEqual(desc["operation"], EXTERMINATE_REPLICATE_OP)


class P2Sb49RamirezTests(unittest.TestCase):
    def test_ramirez_compile_and_fail_closed_spec_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        rec = db.lookup(RAMIREZ_NAME)
        self.assertEqual(rec.oracle_id, RAMIREZ_ORACLE_ID)

        default_reg = load_default_capability_registry()
        ir_default = compile_oracle_card(rec, capability_registry=default_reg)
        self.assertEqual(ir_default.status, "partial")
        self.assertTrue(ir_default.faces[0].nodes[0].exact)
        self.assertFalse(ir_default.faces[0].nodes[1].exact)

        trusted_reg = _cloned_registry_with_sb49_trusted()
        ir_trusted = compile_oracle_card(rec, capability_registry=trusted_reg)
        self.assertEqual(ir_trusted.status, "exact")
        self.assertEqual(ir_trusted.faces[0].nodes[1].template_id, RAMIREZ_TEMPLATE_ID)
        self.assertTrue(ir_trusted.faces[0].nodes[1].exact)

    def test_ramirez_etb_loses_two_life_and_creates_two_treasures_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4910)
        engine = session.engine
        ramirez = _add_card(engine, RAMIREZ_NAME, "A", "battlefield")
        etb_prog = _ramirez_etb_prog(engine)
        start_life = engine.state.players["A"].life
        treasures_before = sum(
            1 for oid in engine.state.players["A"].zones["battlefield"]
            if engine.state.cards[oid].is_token and "Treasure" in engine.state.cards[oid].printed_name
        )
        sref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", sref),
            ref=sref,
            kind="triggered_ability",
            controller="A",
            label=f"{RAMIREZ_NAME} — ETB",
            source_object_id=ramirez.object_id,
            semantic_key=etb_prog.key,
            visibility=list(engine.seats),
            context={"event": "permanent.enter.self"},
        )
        engine.state.stack.append(item)
        engine._grant_priority(engine.state.active_player)
        _resolve_until_empty(session)
        self.assertEqual(engine.state.players["A"].life, start_life - 2)
        treasures_after = sum(
            1 for oid in engine.state.players["A"].zones["battlefield"]
            if engine.state.cards[oid].is_token and "Treasure" in engine.state.cards[oid].printed_name
        )
        self.assertEqual(treasures_after - treasures_before, 2)

    def test_ramirez_pirate_combat_damage_exiles_and_allows_cast_across_turns_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4911)
        engine = session.engine
        _add_card(engine, RAMIREZ_NAME, "A", "battlefield")
        target_card = _add_card(engine, "Lightning Bolt", "B", "library")

        ev = _make_damage_event(source_controller="A", target="B", dealt_amount=4, combat=True)
        triggers = collect_ramirez_combat_damage_triggers(engine, [ev])
        self.assertEqual(len(triggers), 1)
        trig = triggers[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        res = execute_ramirez_pirate_exile_cast_intent(
            engine,
            RamirezPirateExileCastIntent(
                actor="A", stack_ref=trig.ref, damaged_player="B", reason="ramirez_trigger",
            ),
        )
        self.assertEqual(res["exiled_object_id"], target_card.object_id)
        self.assertEqual(target_card.zone, "exile")
        self.assertTrue(ramirez_can_cast_exiled(engine, target_card, "A", is_land_card=False))
        # Advance turn sequence — permission remains valid across turns.
        engine.state.turn_sequence += 3
        self.assertTrue(ramirez_can_cast_exiled(engine, target_card, "A", is_land_card=False))
        self.assertFalse(ramirez_can_cast_exiled(engine, target_card, "B", is_land_card=False))
        perm = target_card.annotations["temporary_play_permission"]
        self.assertNotIn("any_color", perm)
        self.assertFalse(perm["without_mana_cost"])
        self.assertFalse(perm["allow_land"])

    def test_ramirez_exiled_land_cannot_be_played_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4912)
        engine = session.engine
        _add_card(engine, RAMIREZ_NAME, "A", "battlefield")
        land_card = _add_card(engine, "Island", "B", "library")
        trig = collect_ramirez_combat_damage_triggers(
            engine, [_make_damage_event(source_controller="A", target="B")]
        )[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        execute_ramirez_pirate_exile_cast_intent(
            engine,
            RamirezPirateExileCastIntent(actor="A", stack_ref=trig.ref, damaged_player="B", reason="ramirez"),
        )
        self.assertEqual(land_card.zone, "exile")
        self.assertFalse(ramirez_can_cast_exiled(engine, land_card, "A", is_land_card=True))
        self.assertFalse(land_card.annotations["temporary_play_permission"]["allow_land"])

    def test_ramirez_multiple_pirates_same_player_trigger_once_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4913)
        engine = session.engine
        _add_card(engine, RAMIREZ_NAME, "A", "battlefield")
        events = [
            _make_damage_event(source_controller="A", target="B", dealt_amount=4, combat=True),
            _make_damage_event(source_controller="A", target="B", dealt_amount=2, combat=True),
        ]
        triggers = collect_ramirez_combat_damage_triggers(engine, events)
        self.assertEqual(len(triggers), 1)
        self.assertEqual(triggers[0].context["damaged_player"], "B")

    def test_ramirez_distinct_damaged_players_emit_separate_triggers_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seats=("A", "B", "C"), seed=4914)
        engine = session.engine
        _add_card(engine, RAMIREZ_NAME, "A", "battlefield")
        events = [
            _make_damage_event(source_controller="A", target="B", dealt_amount=4, combat=True),
            _make_damage_event(source_controller="A", target="C", dealt_amount=3, combat=True),
        ]
        triggers = collect_ramirez_combat_damage_triggers(engine, events)
        self.assertEqual([t.context["damaged_player"] for t in triggers], ["B", "C"])

    def test_ramirez_ignores_noncombat_nonpirate_prevented_and_creature_damage_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4915)
        engine = session.engine
        _add_card(engine, RAMIREZ_NAME, "A", "battlefield")
        bad_events = [
            _make_damage_event(source_controller="A", target="B", combat=False),
            _make_damage_event(source_controller="A", target="B", source_subtypes=("Human", "Wizard")),
            _make_damage_event(source_controller="A", target="B", dealt_amount=0, was_dealt=False),
            _make_damage_event(source_controller="A", target="B", target_kind="creature"),
            _make_damage_event(source_controller="B", target="A", combat=True),
        ]
        self.assertEqual(collect_ramirez_combat_damage_triggers(engine, bad_events), ())

    def test_ramirez_empty_library_resolves_cleanly_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4916)
        engine = session.engine
        _add_card(engine, RAMIREZ_NAME, "A", "battlefield")
        engine.state.players["B"].zones["library"].clear()
        trig = collect_ramirez_combat_damage_triggers(
            engine, [_make_damage_event(source_controller="A", target="B")]
        )[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        res = execute_ramirez_pirate_exile_cast_intent(
            engine,
            RamirezPirateExileCastIntent(actor="A", stack_ref=trig.ref, damaged_player="B", reason="ramirez"),
        )
        self.assertIsNone(res["exiled_ref"])

    def test_ramirez_permission_survives_source_leaving_and_invalidates_on_reexile_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4917)
        engine = session.engine
        ramirez = _add_card(engine, RAMIREZ_NAME, "A", "battlefield")
        spell = _add_card(engine, "Lightning Bolt", "B", "library")
        trig = collect_ramirez_combat_damage_triggers(
            engine, [_make_damage_event(source_controller="A", target="B")]
        )[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        execute_ramirez_pirate_exile_cast_intent(
            engine,
            RamirezPirateExileCastIntent(actor="A", stack_ref=trig.ref, damaged_player="B", reason="ramirez"),
        )
        # Remove Ramirez from battlefield — permission persists!
        engine.state.players["A"].zones["battlefield"].remove(ramirez.object_id)
        ramirez.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(ramirez.object_id)
        self.assertTrue(ramirez_can_cast_exiled(engine, spell, "A"))
        # Simulate leaving exile & returning as a new object incarnation.
        spell.zone_change_counter += 2
        self.assertFalse(ramirez_can_cast_exiled(engine, spell, "A"))

    def test_ramirez_privacy_library_hidden_until_exiled_public_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4918)
        engine = session.engine
        _add_card(engine, RAMIREZ_NAME, "A", "battlefield")
        secret = _add_card(engine, "Lightning Bolt", "B", "library")
        before_pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertNotIn(secret.ref, json.dumps(before_pkt))
        trig = collect_ramirez_combat_damage_triggers(
            engine, [_make_damage_event(source_controller="A", target="B")]
        )[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        execute_ramirez_pirate_exile_cast_intent(
            engine,
            RamirezPirateExileCastIntent(actor="A", stack_ref=trig.ref, damaged_player="B", reason="ramirez"),
        )
        after_pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn(secret.ref, json.dumps(after_pkt))

    def test_ramirez_deterministic_replay_hash_p2_sb_49(self) -> None:
        from quorune.permissions import CapabilityManager

        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4901)
        engine = session.engine
        _add_card(engine, RAMIREZ_NAME, "A", "battlefield")
        _add_card(engine, "Lightning Bolt", "B", "library")
        snap = copy.deepcopy(engine.state)
        hashes = []
        for _ in range(2):
            engine.state = copy.deepcopy(snap)
            engine.permissions = CapabilityManager(engine.state)
            trig = collect_ramirez_combat_damage_triggers(
                engine, [_make_damage_event(source_controller="A", target="B")]
            )[0]
            trig.context["currently_resolving"] = True
            engine.state.stack.append(trig)
            execute_ramirez_pirate_exile_cast_intent(
                engine,
                RamirezPirateExileCastIntent(actor="A", stack_ref=trig.ref, damaged_player="B", reason="ramirez"),
            )
            h = authoritative_state_hash(engine.state)
            self.assertEqual(h, authoritative_state_hash(engine.state.to_dict(include_ephemeral=False)))
            hashes.append(h)
        self.assertEqual(hashes[0], hashes[1])


class P2Sb49ExterminateTests(unittest.TestCase):
    def test_exterminate_compile_and_fail_closed_spec_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        rec = db.lookup(EXTERMINATE_NAME)
        self.assertEqual(rec.oracle_id, EXTERMINATE_ORACLE_ID)

        default_reg = load_default_capability_registry()
        ir_default = compile_oracle_card(rec, capability_registry=default_reg)
        self.assertEqual(ir_default.status, "partial")
        self.assertFalse(ir_default.faces[0].nodes[0].exact)
        self.assertTrue(ir_default.faces[0].nodes[1].exact)

        trusted_reg = _cloned_registry_with_sb49_trusted()
        ir_trusted = compile_oracle_card(rec, capability_registry=trusted_reg)
        self.assertEqual(ir_trusted.status, "exact")
        self.assertEqual(ir_trusted.faces[0].nodes[0].template_id, EXTERMINATE_TEMPLATE_ID)
        self.assertTrue(ir_trusted.faces[0].nodes[0].exact)

    def test_exterminate_zero_replicate_destroys_and_loses_three_life_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4920)
        engine = session.engine
        victim = _add_card(engine, "Grizzly Bears", "B", "battlefield")
        fact = pay_exterminate_replicate_cost(engine, "A", ())
        self.assertEqual(fact["count"], 0)
        card, spell, prog = _push_exterminate_spell(engine, victim)
        self.assertEqual(
            exterminate_replicate_trigger_items(engine, spell=spell, card=card, program=prog, replicate_fact=fact),
            (),
        )
        start_b = engine.state.players["B"].life
        _resolve_until_empty(session)
        self.assertEqual(victim.zone, "graveyard")
        self.assertEqual(engine.state.players["B"].life, start_b - 3)

    def test_exterminate_replicate_taps_daleks_including_summoning_sick_and_copies_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4921)
        engine = session.engine
        d1 = _add_card(engine, "Dalek Drone", "A", "battlefield", entered_turn=engine.state.turn_sequence)
        victim1 = _add_card(engine, "Grizzly Bears", "B", "battlefield")
        victim2 = _add_card(engine, "Runeclaw Bear", "B", "battlefield")
        self.assertEqual([c.ref for c in eligible_exterminate_daleks(engine, "A")], [d1.ref])
        fact = pay_exterminate_replicate_cost(engine, "A", (d1.ref,))
        self.assertTrue(d1.tapped)
        self.assertEqual(fact["count"], 1)
        card, spell, prog = _push_exterminate_spell(engine, victim1)
        trig = exterminate_replicate_trigger_items(engine, spell=spell, card=card, program=prog, replicate_fact=fact)[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        refs = execute_exterminate_replicate_copies_intent(
            engine,
            ExterminateReplicateCopiesIntent(
                actor="A", stack_ref=trig.ref, copy_count=1,
                chosen_targets=(victim2.ref,), reason="replicate_copy",
            ),
        )
        self.assertEqual(len(refs), 1)
        engine.state.stack.remove(trig)
        copy_item = engine.state.stack[-1]
        self.assertEqual(copy_item.kind, "spell_copy")
        self.assertTrue(engine.state.cards[copy_item.card_object_id].is_spell_copy)
        start_b = engine.state.players["B"].life
        _resolve_until_empty(session)
        self.assertEqual(victim1.zone, "graveyard")
        self.assertEqual(victim2.zone, "graveyard")
        self.assertEqual(engine.state.players["B"].life, start_b - 6)

    def test_exterminate_rejects_tapped_opponent_nondalek_phased_and_duplicate_daleks_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4922)
        engine = session.engine
        d_ok = _add_card(engine, "Dalek Drone", "A", "battlefield")
        d_tapped = _add_card(engine, "Dalek Drone", "A", "battlefield", tapped=True)
        d_phased = _add_card(engine, "Dalek Drone", "A", "battlefield", phased_out=True)
        d_opp = _add_card(engine, "Dalek Drone", "B", "battlefield")
        non_dalek = _add_card(engine, "Grizzly Bears", "A", "battlefield")
        self.assertEqual([c.ref for c in eligible_exterminate_daleks(engine, "A")], [d_ok.ref])
        for bad in ((d_tapped.ref,), (d_phased.ref,), (d_opp.ref,), (non_dalek.ref,), (d_ok.ref, d_ok.ref)):
            with self.assertRaises(SemanticNodeError):
                pay_exterminate_replicate_cost(engine, "A", bad)

    def test_exterminate_indestructible_target_controller_still_loses_three_life_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4923)
        engine = session.engine
        indestr = _add_card(engine, "Darksteel Myr", "B", "battlefield")
        _push_exterminate_spell(engine, indestr)
        start_b = engine.state.players["B"].life
        _resolve_until_empty(session)
        self.assertEqual(indestr.zone, "battlefield")
        self.assertEqual(engine.state.players["B"].life, start_b - 3)

    def test_exterminate_illegal_target_fizzles_without_life_loss_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4924)
        engine = session.engine
        victim = _add_card(engine, "Grizzly Bears", "B", "battlefield")
        _push_exterminate_spell(engine, victim)
        engine.state.players["B"].zones["battlefield"].remove(victim.object_id)
        victim.zone = "graveyard"
        engine.state.players["B"].zones["graveyard"].append(victim.object_id)
        start_b = engine.state.players["B"].life
        _resolve_until_empty(session)
        self.assertEqual(engine.state.players["B"].life, start_b)

    def test_exterminate_countered_original_leaves_replicate_copies_intact_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4925)
        engine = session.engine
        d1 = _add_card(engine, "Dalek Drone", "A", "battlefield")
        victim = _add_card(engine, "Grizzly Bears", "B", "battlefield")
        fact = pay_exterminate_replicate_cost(engine, "A", (d1.ref,))
        card, spell, prog = _push_exterminate_spell(engine, victim)
        trig = exterminate_replicate_trigger_items(engine, spell=spell, card=card, program=prog, replicate_fact=fact)[0]
        engine.state.stack.remove(spell)
        card.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(card.object_id)
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        execute_exterminate_replicate_copies_intent(
            engine,
            ExterminateReplicateCopiesIntent(
                actor="A", stack_ref=trig.ref, copy_count=1,
                chosen_targets=(victim.ref,), reason="replicate_copy",
            ),
        )
        engine.state.stack.remove(trig)
        start_b = engine.state.players["B"].life
        _resolve_until_empty(session)
        self.assertEqual(victim.zone, "graveyard")
        self.assertEqual(engine.state.players["B"].life, start_b - 3)
        self.assertTrue(d1.tapped)

    def test_exterminate_two_copies_same_target_second_fizzles_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4926)
        engine = session.engine
        d1 = _add_card(engine, "Dalek Drone", "A", "battlefield")
        victim = _add_card(engine, "Grizzly Bears", "B", "battlefield")
        fact = pay_exterminate_replicate_cost(engine, "A", (d1.ref,))
        card, spell, prog = _push_exterminate_spell(engine, victim)
        trig = exterminate_replicate_trigger_items(engine, spell=spell, card=card, program=prog, replicate_fact=fact)[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        execute_exterminate_replicate_copies_intent(
            engine,
            ExterminateReplicateCopiesIntent(
                actor="A", stack_ref=trig.ref, copy_count=1,
                chosen_targets=(victim.ref,), reason="replicate_copy",
            ),
        )
        engine.state.stack.remove(trig)
        start_b = engine.state.players["B"].life
        _resolve_until_empty(session)
        self.assertEqual(victim.zone, "graveyard")
        self.assertEqual(engine.state.players["B"].life, start_b - 3)

    def test_exterminate_multiplayer_retarget_hits_two_opponents_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seats=("A", "B", "C"), seed=4927)
        engine = session.engine
        d1 = _add_card(engine, "Dalek Drone", "A", "battlefield")
        vb = _add_card(engine, "Grizzly Bears", "B", "battlefield")
        vc = _add_card(engine, "Runeclaw Bear", "C", "battlefield")
        fact = pay_exterminate_replicate_cost(engine, "A", (d1.ref,))
        card, spell, prog = _push_exterminate_spell(engine, vb)
        trig = exterminate_replicate_trigger_items(engine, spell=spell, card=card, program=prog, replicate_fact=fact)[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        execute_exterminate_replicate_copies_intent(
            engine,
            ExterminateReplicateCopiesIntent(
                actor="A", stack_ref=trig.ref, copy_count=1,
                chosen_targets=(vc.ref,), reason="replicate_copy",
            ),
        )
        engine.state.stack.remove(trig)
        start_a = engine.state.players["A"].life
        start_b = engine.state.players["B"].life
        start_c = engine.state.players["C"].life
        _resolve_until_empty(session)
        self.assertEqual(vb.zone, "graveyard")
        self.assertEqual(vc.zone, "graveyard")
        self.assertEqual(engine.state.players["A"].life, start_a)
        self.assertEqual(engine.state.players["B"].life, start_b - 3)
        self.assertEqual(engine.state.players["C"].life, start_c - 3)

    def test_exterminate_replicate_choices_and_copies_public_projection_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4928)
        engine = session.engine
        d1 = _add_card(engine, "Dalek Drone", "A", "battlefield")
        victim = _add_card(engine, "Grizzly Bears", "B", "battlefield")
        fact = pay_exterminate_replicate_cost(engine, "A", (d1.ref,))
        card, spell, prog = _push_exterminate_spell(engine, victim)
        trig = exterminate_replicate_trigger_items(engine, spell=spell, card=card, program=prog, replicate_fact=fact)[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        execute_exterminate_replicate_copies_intent(
            engine,
            ExterminateReplicateCopiesIntent(
                actor="A", stack_ref=trig.ref, copy_count=1,
                chosen_targets=(victim.ref,), reason="replicate_copy",
            ),
        )
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertIn(EXTERMINATE_NAME, json.dumps(pkt))

    def test_exterminate_deterministic_replay_hash_p2_sb_49(self) -> None:
        from quorune.permissions import CapabilityManager

        db = CardDatabase(resolve_pinned_card_db())
        session, _ = _build_session(db, seed=4902)
        engine = session.engine
        d1 = _add_card(engine, "Dalek Drone", "A", "battlefield")
        vb = _add_card(engine, "Grizzly Bears", "B", "battlefield")
        seq = getattr(engine, "_p2_sb49_seq", 0)
        snap = copy.deepcopy(engine.state)
        hashes = []
        for _ in range(2):
            engine.state = copy.deepcopy(snap)
            engine.permissions = CapabilityManager(engine.state)
            engine._p2_sb49_seq = seq  # type: ignore[attr-defined]
            fact = pay_exterminate_replicate_cost(engine, "A", (d1.ref,))
            card, spell, prog = _push_exterminate_spell(engine, vb)
            trig = exterminate_replicate_trigger_items(engine, spell=spell, card=card, program=prog, replicate_fact=fact)[0]
            trig.context["currently_resolving"] = True
            engine.state.stack.append(trig)
            execute_exterminate_replicate_copies_intent(
                engine,
                ExterminateReplicateCopiesIntent(
                    actor="A", stack_ref=trig.ref, copy_count=1,
                    chosen_targets=(vb.ref,), reason="replicate_copy",
                ),
            )
            engine.state.stack.remove(trig)
            _resolve_until_empty(session)
            h = authoritative_state_hash(engine.state)
            self.assertEqual(h, authoritative_state_hash(engine.state.to_dict(include_ephemeral=False)))
            hashes.append(h)
        self.assertEqual(hashes[0], hashes[1])
