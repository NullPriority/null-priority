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
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.mana_casting_02_runtime import (
    EXTERMINATE_CAPABILITY,
    EXTERMINATE_NAME,
    EXTERMINATE_ORACLE_ID,
    EXTERMINATE_REPLICATE_OP,
    EXTERMINATE_TEMPLATE_ID,
    ExterminateReplicateCopiesIntent,
    P2_B2_34_CAPABILITIES,
    RAMIREZ_CAPABILITY,
    RAMIREZ_EXILE_OP,
    RAMIREZ_NAME,
    RAMIREZ_ORACLE_ID,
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
from quorune.semantics import SemanticProgram
from quorune.session import CommanderSession
from quorune.trigger_processing import begin_pending_trigger_batch
from tests.capability_registry_support import integrated_registry as _integrated_registry
from session_fixture_support import (
    build_predicate_promoted_session,
)
from tests.engine_card_fixture_support import attach_engine_record_card
from engine_advance_support import resolve_stack_until_choice_or_empty

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_49.json"

_TARGET_ORACLE_IDS = (RAMIREZ_ORACLE_ID, EXTERMINATE_ORACLE_ID)


def _is_sb49_program(prog: SemanticProgram) -> bool:
    caps = set(prog.capability_dependencies or ())
    return bool(caps & set(P2_B2_34_CAPABILITIES))


def _build_session(
    db: CardDatabase,
    *,
    seats: tuple[str, ...] = ("A", "B", "C"),
    seed: int = 49,
) -> tuple[CommanderSession, CapabilityRegistry]:
    trusted_reg = _integrated_registry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    session = build_predicate_promoted_session(
        db,
        records,
        deck_name="P2 SB49 Test",
        seats=seats,
        seed=seed,
        capability_registry=trusted_reg,
        promote_predicate=lambda prog: (
            _is_sb49_program(prog)
            or (
                bool(prog.capability_dependencies)
                and trusted_reg.closure(tuple(prog.capability_dependencies), profile="commander_review").trusted
            )
        ),
    )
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
    return attach_engine_record_card(
        engine,
        record,
        seat,
        zone,
        seq_attr="_p2_sb49_seq",
        id_format="sb49obj{seq:08d}",
        ref_suffix_mode="id_suffix6",
        require_zone=True,
        ref=ref,
        is_token=is_token,
        tapped=tapped,
        face_down=face_down,
        entered_turn=entered_turn,
        phased_out=phased_out,
    )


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
    resolve_stack_until_choice_or_empty(
        session,
        max_steps,
        clear_priority_fn=_clear_priority,
        begin_pending_trigger_batch_fn=begin_pending_trigger_batch,
    )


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


class P2Sb49RamirezTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from common import resolve_pinned_card_db
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Registered ability", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _registered_pirate_combat(self, *, split=False, game=None):
        if game is None:
            game = self.session(12760310 + split)
        source = self.add(game.engine, RAMIREZ_NAME)
        pirates = [self.add(game.engine, "Wily Goblin", ref=f"pirate-{i}") for i in range(2)]
        for p in pirates:
            p.acquired_control_turn_count = -1
        prize = self.add(game.engine, "Lightning Bolt", seat="B", zone="library", ref="unrevealed-reward")
        self.add(game.engine, "Mountain")
        scenario.prepare_checkpoint(self, game, source, mana={})
        self.assertNotIn(prize.ref, json.dumps(game.packet("pilot:D", full=True)))
        self.attack(game, [(pirates[0], "B"), (pirates[1], "C" if split else "B")])
        self.until(game, lambda g: bool(g.state.stack) or g.state.pending_decision.kind == "trigger.order"
                   or g.state.phase == "postcombat_main")
        if game.state.pending_decision.kind == "trigger.order":
            refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs})
        return game, source, prize

    def test_registered_pirate_entry_payment_and_treasure_mana(self):
        game = self.session(12760301)
        card = self.add(game.engine, RAMIREZ_NAME, zone="hand")
        spell = self.add(game.engine, "Counterspell", zone="hand")
        scenario.prepare_checkpoint(self, game, card, mana={"C": 2, "U": 1, "B": 1})
        self.cast(game, "A", card)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["A"].life)
        treasures = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"
                     and c.controller == "A" and "Treasure" in game.engine._effective_card_data(c)["type_line"]]
        self.assertEqual(2, len(treasures))
        self.assertTrue(all(not t.tapped for t in treasures))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        # The ordinary mana owner must expose the two distinct untapped Treasures.
        payers = {row.object_id for row in game.engine.available_mana_sources("A")}
        self.assertTrue({t.object_id for t in treasures} <= payers)
        self.assertNotIn(spell.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game, load=True)

    def test_registered_pirate_damage_groups_hits_by_recipient(self):
        for split in (True, False):
            with self.subTest(split=split):
                game, source, prize = self._registered_pirate_combat(split=split)
                triggers = [i for i in game.state.stack if i.source_object_id == source.object_id]
                self.assertCountEqual(["B", "C"] if split else ["B"], [i.context["player"] for i in triggers])
                self.assertEqual("library", game.state.cards[prize.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile", game.state.cards[prize.object_id].zone)
                self.assertIn(prize.ref, json.dumps(game.packet("pilot:D", full=True)))
                self.replay(game, load=True)

    def test_registered_pirate_permission_survives_source_not_exile_identity(self):
        game = self.session(12760310)
        removal = self.add(game.engine, "Murder", seat="B", zone="hand")
        reexile = self.add(game.engine, "Cremate", seat="B", zone="hand")
        other_bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand", ref="owner-bolt")
        for i in range(3):
            self.add(game.engine, "Swamp", seat="B", ref=f"removal-mana-{i}")
        self.add(game.engine, "Mountain", seat="B", ref="owner-red")
        self.add(game.engine, "Mountain", ref="spare-red")
        game, source, prize = self._registered_pirate_combat(game=game)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[prize.object_id]
        self.assertTrue(ramirez_can_cast_exiled(game.engine, current, "A", is_land_card=False))
        self.assertFalse(ramirez_can_cast_exiled(game.engine, current, "B", is_land_card=False))
        self.assertFalse(ramirez_can_cast_exiled(game.engine, current, "A", is_land_card=True))
        self.assertEqual("B", current.owner)
        grant_id = current.logical_object_id
        self.assertEqual(grant_id, current.annotations["temporary_play_permission"]["linked_play_incarnation"])
        self.priority(game, "A")
        original = self.action(game, "A", current)
        self.assertEqual("exile", original["from"])
        self.assertIn(source.ref, original["target_schema"]["legal_refs"])

        # A paid removal closes the existing priority window. The Bolt's
        # next offer must reflect the changed battlefield.
        self.cast(game, "B", removal, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        current = game.state.cards[prize.object_id]
        self.assertEqual(grant_id, current.logical_object_id)
        self.assertTrue(ramirez_can_cast_exiled(game.engine, current, "A", is_land_card=False))
        self.priority(game, "A")
        refreshed = self.action(game, "A", current)
        self.assertNotIn(source.ref, refreshed["target_schema"]["legal_refs"])
        self.assertIn("C", refreshed["target_schema"]["legal_refs"])

        # The grant survives a turn change. B owns both Bolts and has red
        # mana, but may cast only the one in hand.
        turn = game.state.turn_sequence
        self.until(game, lambda s: s.state.turn_sequence > turn and s.state.phase == "precombat_main")
        self.priority(game, "B")
        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        ids = {row["id"] for row in actions}
        self.assertIn("cast:" + other_bolt.ref, ids)
        self.assertNotIn("cast:" + current.ref, ids)
        self.priority(game, "A")
        game = self.replay(game, load=True)
        current = game.state.cards[prize.object_id]
        self.assertEqual(grant_id, current.logical_object_id)
        offer = self.action(game, "A", current)
        self.assertEqual(("exile", "{R}"), (offer["from"], offer["cost"]))
        command = {"action_id": offer["id"], "targets": ["C"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "targets": [source.ref]})
        self.assertEqual(grant_id, game.state.cards[prize.object_id].logical_object_id)
        self.cast(game, "A", game.state.cards[prize.object_id], ["C"])
        item, = game.state.stack
        self.assertEqual(("A", prize.object_id, ["C"]), (item.controller, item.card_object_id, item.targets))
        self.assertEqual(1, sum(c.tapped for c in game.state.cards.values()
                                if c.controller == "A" and c.zone == "battlefield" and c.printed_name == "Mountain"))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(37, game.state.players["C"].life)
        spent = game.state.cards[prize.object_id]
        self.assertEqual(("B", "graveyard"), (spent.owner, spent.zone))
        self.assertIn(prize.object_id, game.state.players["B"].zones["graveyard"])

        self.cast(game, "B", reexile, [spent.ref])
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        game = self.replay(game, load=True)
        returned = game.state.cards[prize.object_id]
        self.assertEqual("exile", returned.zone)
        self.assertNotEqual(grant_id, returned.logical_object_id)
        self.assertFalse(ramirez_can_cast_exiled(game.engine, returned, "A", is_land_card=False))
        self.assertTrue(any(not c.tapped and c.controller == "A" and c.zone == "battlefield"
                            and c.printed_name == "Mountain" for c in game.state.cards.values()))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn("cast:" + returned.ref, {row["id"] for row in actions})
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self.replay(game, load=True)

    def test_pirate_access_denies_adjacent_shapes_and_missing_batch_producer(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.rules.combat_damage_library_access import combat_damage_library_program_dependencies
        from quorune.rules import aggregated_arrival_counters

        self.assert_shared_capability_required(RAMIREZ_ORACLE_ID, RAMIREZ_CAPABILITY)
        game, source, _ = self._registered_pirate_combat()
        self.assertEqual(1, self.trigger_count(game, source))
        program = _ramirez_trigger_prog(game.engine)
        self.assertIn(RAMIREZ_CAPABILITY, combat_damage_library_program_dependencies(program))
        for changed in (replace(program, event="damage.dealt.self"), replace(program, event_condition=None),
                        replace(program, coverage=[k for k in program.coverage if k != "one_or_more_event_batch"])):
            with self.assertRaises(ValueError):
                combat_damage_library_program_dependencies(changed)
        with patch.object(aggregated_arrival_counters, "coalesce_trigger_aggregation", return_value=False) as omitted:
            game, source, _ = self._registered_pirate_combat()
            self.assertGreater(omitted.call_count, 0)
            self.assertEqual(2, self.trigger_count(game, source))
        game, source, _ = self._registered_pirate_combat()
        self.assertEqual(1, self.trigger_count(game, source))

    def test_ramirez_compile_and_fail_closed_spec_p2_sb_49(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        rec = db.lookup(RAMIREZ_NAME)
        self.assertEqual(rec.oracle_id, RAMIREZ_ORACLE_ID)

        from common import registry_without_capability
        withdrawn = registry_without_capability(RAMIREZ_CAPABILITY, EXTERMINATE_CAPABILITY)
        ir_default = compile_oracle_card(rec, capability_registry=withdrawn)
        self.assertEqual(ir_default.status, "partial")
        self.assertTrue(ir_default.faces[0].nodes[0].exact)
        self.assertFalse(ir_default.faces[0].nodes[1].exact)

        trusted_reg = _integrated_registry()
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

        from common import registry_without_capability
        withdrawn = registry_without_capability(RAMIREZ_CAPABILITY, EXTERMINATE_CAPABILITY)
        ir_default = compile_oracle_card(rec, capability_registry=withdrawn)
        self.assertEqual(ir_default.status, "partial")
        self.assertFalse(ir_default.faces[0].nodes[0].exact)
        self.assertTrue(ir_default.faces[0].nodes[1].exact)

        trusted_reg = _integrated_registry()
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
