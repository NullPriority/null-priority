"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-33`` (bundle ``p2-b2-18``).

Covers:
1. The Girl in the Fireplace (39068bf1-cae4-4ac9-82ef-4e81bf59446e, WHO)
   - Node 0 (I): Create a 1/1 white Human Noble creature token with vanishing 3 and
     "Prevent all damage that would be dealt to this token."
   - Node 1 (II): Create a 2/2 white Horse creature token with
     "Doctors you control have horsemanship."
   - Node 2 (III): Whenever a creature you control deals combat damage to a player
     this turn, time travel.
2. The Master, Formed Anew (e7828284-543d-4f8b-9c5e-a8f082010398, WHO)
   - Node 0 (Body Thief): When you cast this spell, you may exile a creature you
     control and put a takeover counter on it.
   - Node 1 (Static): You may have The Master enter as a copy of a creature card
     in exile with a takeover counter on it.
3. The Master, Gallifrey's End (e5e2e4ef-1d78-41eb-b634-1a90d4cb7125, WHO)
   - Node 0 (Make Them Pay): Whenever a nontoken artifact creature you control dies,
     you may exile it. If you do, choose an opponent with the most life among your
     opponents. That player faces a villainous choice — They lose 4 life, or you
     create a token that's a copy of that card.
"""

from __future__ import annotations


import json
from pathlib import Path
import unittest

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.engine import CommanderEngine
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.tokens_counters_girl_master_runtime import (
    BODY_THIEF_CAPABILITY,
    BODY_THIEF_OP,
    GIRL_CH1_CAPABILITY,
    GIRL_CH1_OP,
    GIRL_CH2_CAPABILITY,
    GIRL_CH2_OP,
    GIRL_CH3_CAPABILITY,
    GIRL_CH3_DELAY_FIELD,
    GIRL_CH3_OP,
    GIRL_HORSE_STATIC_KEY,
    GIRL_NOBLE_SACRIFICE_KEY,
    GIRL_NOBLE_UPKEEP_KEY,
    GIRL_ORACLE_ID,
    MAKE_THEM_PAY_CAPABILITY,
    MAKE_THEM_PAY_OP,
    MAKE_THEM_PAY_OPPONENT_OP,
    MAKE_THEM_PAY_VILLAINOUS_OP,
    MASTER_FORMED_COPY_CAPABILITY,
    MASTER_FORMED_COPY_KEY,
    MASTER_FORMED_ORACLE_ID,
    MASTER_GALLIFREY_ORACLE_ID,
    P2_B2_18_OPS,
    ensure_girl_horse_static_program,
    ensure_girl_noble_vanishing_programs,
    ensure_master_formed_anew_copy_program,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.zone_transitions import ZoneTransitionOwner
from quorune.zone_trigger_events import ZoneTransitionKind
from tests.capability_registry_support import integrated_registry as _integrated_registry
from session_fixture_support import build_predicate_promoted_session
from tests.engine_card_fixture_support import attach_engine_record_card

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_33.json"

_TARGET_ORACLE_IDS = (GIRL_ORACLE_ID, MASTER_FORMED_ORACLE_ID, MASTER_GALLIFREY_ORACLE_ID)


def _is_sb33_program(prog) -> bool:
    if any(
        (isinstance(e, dict) or hasattr(e, "get")) and e.get("op") in P2_B2_18_OPS
        for e in (prog.effects or ())
    ):
        return True
    return (prog.key in {GIRL_NOBLE_UPKEEP_KEY, GIRL_NOBLE_SACRIFICE_KEY, GIRL_HORSE_STATIC_KEY}
            or MASTER_FORMED_COPY_CAPABILITY in (prog.capability_dependencies or ()))


def _build_session(db: CardDatabase, seed: int = 33001) -> tuple[CommanderSession, CapabilityRegistry]:
    default_reg = load_default_capability_registry()
    trusted_reg = _integrated_registry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]

    def _pre_promote(sem: SemanticRegistry) -> None:
        chapter_one, = sem.programs_for_oracle(GIRL_ORACLE_ID, event="saga.chapter.1")
        chapter_two, = sem.programs_for_oracle(GIRL_ORACLE_ID, event="saga.chapter.2")
        ensure_girl_noble_vanishing_programs(sem, chapter_one)
        ensure_girl_horse_static_program(sem, chapter_two)
        ensure_master_formed_anew_copy_program(sem)

    session = build_predicate_promoted_session(
        db,
        records,
        deck_name="P2 SB33 Test",
        seed=seed,
        capability_registry=default_reg,
        pre_promote=_pre_promote,
        promote_predicate=lambda prog: prog.oracle_id in _TARGET_ORACLE_IDS and _is_sb33_program(prog),
        extra_trust_keys=(
            GIRL_NOBLE_UPKEEP_KEY,
            GIRL_NOBLE_SACRIFICE_KEY,
            GIRL_HORSE_STATIC_KEY,
            MASTER_FORMED_COPY_KEY,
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
    is_token: bool = False,
) -> CardInstance:
    return attach_engine_record_card(
        engine,
        record,
        seat,
        zone,
        seq_attr="_p2_sb33_seq",
        id_format="sb33obj{seq:08d}",
        ref_suffix_mode="id_suffix6",
        ref=ref,
        is_token=is_token,
    )


def _pass_all_priority(
    session: CommanderSession,
    max_steps: int = 32,
    *,
    stop_stack_len: int = 0,
) -> None:
    from runtime_assertion_support import pass_all_priority

    pass_all_priority(
        session,
        max_steps=max_steps,
        stop_stack_len=stop_stack_len,
        check_trigger_batches_on_stop=True,
    )


def _flush_triggers_and_resolve(session: CommanderSession, max_steps: int = 40) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
            if engine.state.pending_decision is None:
                engine._grant_priority(engine.state.active_player)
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
            principals = session.pending_principals()
            if not principals:
                return
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res}")


def _push_spell_on_stack(session: CommanderSession, card: CardInstance, controller: str) -> None:
    from quorune.model import StackItem

    engine = session.engine
    item_ref = engine._next_ref("stack")
    engine.state.stack.append(
        StackItem(
            stack_id=item_ref,
            ref=item_ref,
            kind="spell",
            controller=controller,
            label=card.printed_name,
            card_object_id=card.object_id,
            source_object_id=card.object_id,
            visibility=list(engine.active_seats),
        )
    )


def _resolve_semantic_trigger_on_stack(
    session: CommanderSession,
    *,
    label: str,
    controller: str,
    source_card: CardInstance,
    semantic_key: str,
    event_context: dict,
) -> None:
    engine = session.engine
    item_ref = engine._next_ref("stack")
    from quorune.model import StackItem

    item = StackItem(
        stack_id=item_ref,
        ref=item_ref,
        kind="triggered_ability",
        controller=controller,
        label=label,
        source_object_id=source_card.object_id,
        semantic_key=semantic_key,
        context={
            **event_context,
            "source_logical_object_id": source_card.logical_object_id,
        },
        visibility=list(engine.active_seats),
    )
    engine.state.stack.append(item)
    if engine.state.pending_decision is None:
        engine._issue_priority(engine.state.active_player)


def _find_program_key(engine: CommanderEngine, oracle_id: str, op_name: str) -> str:
    for prog in engine.semantics.programs_for_oracle(oracle_id):
        if any(
            (isinstance(e, dict) or hasattr(e, "get")) and e.get("op") == op_name
            for e in (prog.effects or ())
        ):
            return prog.key
    raise AssertionError(f"Program with op={op_name!r} not found for oracle {oracle_id!r}")


class P2Sb33RegistrationAndSpecTests(unittest.TestCase):
    def test_p2_sb_33_handlers_and_choices_registered(self) -> None:
        hreg = default_semantic_handler_registry()
        for op in (GIRL_CH1_OP, GIRL_CH2_OP, GIRL_CH3_OP):
            self.assertEqual(hreg.describe(op)["operation"], op)
        creg = default_semantic_choice_registry()
        for op in (BODY_THIEF_OP, MAKE_THEM_PAY_OP, MAKE_THEM_PAY_OPPONENT_OP, MAKE_THEM_PAY_VILLAINOUS_OP):
            self.assertIn(op, creg.operations)
        self.assertTrue(creg.handler_for_operation(MAKE_THEM_PAY_VILLAINOUS_OP).requires_round_responder)
        if not _FRAGMENT_PATH.exists():
            self.skipTest("local cap-fragment is gitignored in clean checkout")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["bundle"], "p2-sb-33")
        self.assertEqual(len(frag["capabilities"]), 6)


class P2Sb33GirlInFireplaceTests(InheritedNativeFixture, unittest.TestCase):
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

    def test_registered_lore_form_matches_direct_compile_and_reload(self):
        from tempfile import TemporaryDirectory

        from common import register_current_fixture_programs
        from quorune.card_programs.adapters import compile_card_program
        from quorune.util import stable_json

        record = self.db.lookup("The Girl in the Fireplace", fuzzy=False)
        args = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        direct = compile_card_program(self.db, record, trust_level="trusted", **args)
        self.assertEqual("capability_closed", direct.trust_closure["trust_basis"])
        self.assertFalse(direct.residuals)
        self.assertCountEqual((
            "static:front:intrinsic-entry-lore", "trigger:front:n2", "trigger:front:n3", "trigger:front:n4",
            "trigger:front:n2:granted:token:1", "trigger:front:n2:granted:token:2", "static:front:n3:token:1",
        ), [p.ability_id for p in direct.abilities])
        form, = (p for p in direct.abilities if p.event == "intrinsic_entry")
        self.assertEqual({
            "kind": "intrinsic_entry_counter", "required_type": "saga", "rule_id": "714.3a",
            "counter_name": "lore", "amount": 1,
        }, form.provenance["card_form_descriptor"])
        self.assertFalse(form.effects or form.handlers)

        def wire(programs):
            return sorted(stable_json(p.to_dict()) for p in programs)

        expected = wire(direct.abilities)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "registry.json"
            cold = SemanticRegistry(path)
            register_current_fixture_programs(self.db, cold, (record,), capability_registry=self.registry)
            snapshot = cold.card_program_for_oracle(GIRL_ORACLE_ID).to_dict()
            cold.save()
            for registry in (cold, SemanticRegistry(path)):
                with self.subTest(reloaded=registry is not cold):
                    # Inspect the saved group before any registration could conceal a missing form.
                    self.assertEqual(expected, wire(registry.programs_for_oracle(GIRL_ORACLE_ID)))
                    self.assertEqual(snapshot, registry.card_program_for_oracle(GIRL_ORACLE_ID).to_dict())
                    register_current_fixture_programs(self.db, registry, (record,), capability_registry=self.registry)
                    self.assertEqual(expected, wire(registry.programs_for_oracle(GIRL_ORACLE_ID)))
                    again = compile_card_program(
                        self.db, record, semantic_registry=registry, trust_level="trusted", **args,
                    )
                    self.assertEqual(expected, wire(again.abilities))

    def test_registered_lore_form_requires_every_current_chapter_and_grant(self):
        from dataclasses import replace

        from common import register_current_fixture_programs
        from quorune.card_programs.adapters import compile_card_program, retain_card_form_programs
        from quorune.util import stable_json

        record = self.db.lookup("The Girl in the Fireplace", fuzzy=False)
        args = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **args)
        direct = compile_card_program(self.db, record, trust_level="trusted", **args)
        form, = (p for p in direct.abilities if p.event == "intrinsic_entry")
        ordinary = tuple(p for p in direct.abilities if p is not form)
        chapter, = (p for p in ordinary if p.event == "saga.chapter.3")
        grant, = (p for p in ordinary if p.key == GIRL_HORSE_STATIC_KEY)
        stale = replace(grant, provenance={**grant.provenance, "source_rulings_hash": "0" * 64})
        altered = tuple(stale if p is grant else p for p in ordinary)
        partial = tuple(p for p in ordinary if p is not grant)
        for case, lowered, stored in (
            ("missing chapter", tuple(p for p in ordinary if p is not chapter), ordinary),
            ("stale grant", altered, ordinary),
            ("stored stale grant", ordinary, altered),
            ("stored partial", ordinary, partial),
            ("duplicate chapter", (*partial, chapter), ordinary),
        ):
            with self.subTest(case=case):
                registry = SemanticRegistry(include_builtin_packs=False)
                for program in stored:
                    registry.put(program)
                before = stable_json({p.key: p.to_dict() for p in stored})
                retain_card_form_programs(self.db, record, ir, registry, lowered, **args)
                self.assertEqual(before, stable_json({
                    p.key: p.to_dict() for p in registry.programs_for_oracle(GIRL_ORACLE_ID)
                }))

        for prior, retain in ((ordinary, True), (partial, False), (altered, False)):
            with self.subTest(count=len(prior), retain=retain):
                registry = SemanticRegistry(include_builtin_packs=False)
                for program in prior:
                    registry.put(program)
                register_current_fixture_programs(self.db, registry, (record,), capability_registry=self.registry)
                self.assertEqual(retain, registry.get(form.key) is not None)
                for program in prior:
                    self.assertEqual(program.to_dict(), registry.get(program.key).to_dict())

    def _chapter_game(self, chapter):
        game = self.session(12760500 + chapter)
        saga = self.add(game.engine, "The Girl in the Fireplace", zone="hand")
        scenario.prepare_checkpoint(self, game, saga, mana={"C": 2, "W": 1})
        pinned = game.engine.semantics.card_program_for_oracle(GIRL_ORACLE_ID).fingerprint
        for key in (GIRL_NOBLE_UPKEEP_KEY, GIRL_NOBLE_SACRIFICE_KEY, GIRL_HORSE_STATIC_KEY):
            child = game.engine.semantics.get(key)
            self.assertTrue(game.engine.semantic_program_is_current_trusted(child))
            self.assertEqual(GIRL_ORACLE_ID, child.oracle_id)
            self.assertIs(child.provenance.get("granted_only"), True)
        self.cast(game, "A", saga)
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[saga.object_id].counters.get("lore"))
        self.assertEqual(1, self.trigger_count(game, saga))
        self.assertIsNone(self.resolve(game))
        noble, = (c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token
                  and "Noble" in game.engine._effective_card_data(c)["type_line"])
        self.assertEqual(3, noble.counters.get("time"))
        for n in range(2, chapter + 1):
            self.enter_owner_upkeep(game)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(4 - n, game.state.cards[noble.object_id].counters.get("time"))
            self.until(game, lambda g: g.state.phase == "precombat_main" and bool(g.state.stack))
            current = game.state.cards[saga.object_id]
            self.assertEqual(("battlefield", n), (current.zone, current.counters.get("lore")))
            self.assertEqual(1, self.trigger_count(game, current))
            self.assertIsNone(self.resolve(game))
        self.assertEqual(pinned, game.engine.semantics.card_program_for_oracle(GIRL_ORACLE_ID).fingerprint)
        return game, saga, noble

    def test_registered_token_chapters_require_their_own_quoted_grants(self):
        from dataclasses import replace
        from types import SimpleNamespace
        from quorune.semantic_runtime.context import SemanticNodeError
        from quorune.semantic_runtime import tokens_counters_girl_master_runtime as tokens

        game, _, _ = self._chapter_game(2)
        registry = game.engine.semantics
        chapter_one, = registry.programs_for_oracle(GIRL_ORACLE_ID, event="saga.chapter.1")
        chapter_two, = registry.programs_for_oracle(GIRL_ORACLE_ID, event="saga.chapter.2")
        self.assertEqual((GIRL_NOBLE_UPKEEP_KEY, GIRL_NOBLE_SACRIFICE_KEY),
                         ensure_girl_noble_vanishing_programs(registry, chapter_one))
        self.assertEqual(GIRL_HORSE_STATIC_KEY, ensure_girl_horse_static_program(registry, chapter_two))
        for parent, wrong, key, check, definition in (
            (chapter_one, chapter_two, GIRL_NOBLE_UPKEEP_KEY, ensure_girl_noble_vanishing_programs, tokens._NOBLE),
            (chapter_one, chapter_two, GIRL_NOBLE_SACRIFICE_KEY, ensure_girl_noble_vanishing_programs, tokens._NOBLE),
            (chapter_two, chapter_one, GIRL_HORSE_STATIC_KEY, ensure_girl_horse_static_program, tokens._HORSE),
        ):
            with self.subTest(child=key):
                child = registry.get(key)
                with self.assertRaises(SemanticNodeError):
                    check(registry, wrong)
                with self.assertRaises(SemanticNodeError):
                    check(registry, replace(parent, effects=wrong.effects))
                for altered in ({"quantity": True}, {"name": "Foreign Token"}, {"p2_b2_18_version": True}):
                    with self.assertRaises(SemanticNodeError):
                        definition.require_instruction({**parent.effects[0], **altered}, "A")
                for changed in (
                    None, registry.get(GIRL_HORSE_STATIC_KEY if parent is chapter_one else GIRL_NOBLE_UPKEEP_KEY),
                    replace(child, oracle_id="unrelated-supplier"),
                    replace(child, ability_id=parent.ability_id),
                    replace(child, event_condition=parent.event_condition),
                    replace(child, provenance={**child.provenance, "granted_only": False}),
                    replace(child, provenance={**child.provenance, "semantic_hash": "unrelated"}),
                    replace(child, provenance={**child.provenance, "source_span": wrong.provenance["source_span"]}),
                    replace(child, handlers=[]) if parent is chapter_two else replace(child, effects=[]),
                ):
                    lookup = SimpleNamespace(get=lambda slot: changed if slot == key else registry.get(slot))
                    with self.assertRaises(SemanticNodeError):
                        check(lookup, parent)
        self.replay(game, load=True)

    def test_registered_saga_order_lore_and_final_sacrifice(self):
        game, saga, _ = self._chapter_game(3)
        self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
        watch, = (v for v in game.state.delayed_triggers if GIRL_CH3_DELAY_FIELD in v.condition)
        self.assertEqual("A", watch.controller)
        self.assertFalse(watch.once)
        self.assertEqual(game.state.turn_sequence, watch.expires_turn_sequence)
        self.replay(game, load=True)

    def test_registered_noble_vanishing_and_damage_prevention(self):
        game, _, noble = self._chapter_game(1)
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        self.cast(game, "B", bolt, [noble.ref])
        self.assertIsNone(self.resolve(game))
        token = game.state.cards[noble.object_id]
        self.assertEqual(("battlefield", 0, 3), (token.zone, token.marked_damage, token.counters["time"]))
        self.assertEqual([1, 1], [game.engine._numeric_stat(token.object_id, v) for v in ("power", "toughness")])
        self.enter_owner_upkeep(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[noble.object_id].counters["time"])
        self.replay(game, load=True)

    def test_registered_horse_live_doctor_evasion(self):
        game, _, _ = self._chapter_game(2)
        horse, = (c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token
                  and "Horse" in game.engine._effective_card_data(c)["type_line"])
        own = self.add(game.engine, "The Tenth Doctor", ref="own-doctor")
        other = self.add(game.engine, "The Tenth Doctor", ref="other-doctor", seat="B")
        ordinary = self.add(game.engine, "Grizzly Bears")
        remove = self.add(game.engine, "Unsummon", zone="hand")
        self.prepare(game, mana={"U": 1})
        self.checkpoint(game)

        def evasion(card):
            return "Horsemanship" in game.engine._effective_card_data(game.state.cards[card.object_id])["keywords"]

        self.assertEqual([True, False, False], [evasion(c) for c in (own, other, ordinary)])
        self.assertEqual([2, 2], [game.engine._numeric_stat(horse.object_id, v) for v in ("power", "toughness")])
        self.cast(game, "A", remove, [horse.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(evasion(own))
        self.replay(game, load=True)

    def test_registered_final_chapter_delayed_combat_and_simultaneous_time(self):
        game, saga, noble = self._chapter_game(3)
        clock = self.add(game.engine, "Sol Ring", ref="another-clock")
        clock.counters["time"] = 1
        other = self.add(game.engine, "Sol Ring", ref="foreign-clock", seat="C")
        other.counters["time"] = 1
        attacker = self.add(game.engine, "Grizzly Bears")
        attacker.acquired_control_turn_count = -1
        hand_a = self.add(game.engine, "Lightning Bolt", zone="hand", ref="saga-private-a")
        hand_b = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="saga-private-b")

        def check_views(*, pending):
            for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                packet = game.packet(viewer, full=True)
                visible = json.dumps(packet)
                self.assertEqual(viewer == "pilot:A", hand_a.ref in visible, viewer)
                self.assertEqual(viewer == "pilot:B", hand_b.ref in visible, viewer)
                if not pending:
                    continue
                if viewer != "pilot:A":
                    self.assertIsNone(packet.get("decision"), viewer)
                    continue
                decision = packet["decision"]
                self.assertEqual("semantic.choice", decision["kind"])
                self.assertEqual("time_travel", decision["ctx"]["operation"])
                self.assertCountEqual([clock.ref, noble.ref], decision["ctx"]["options"])
                self.assertNotIn(other.ref, json.dumps(decision))
                self.assertNotIn('"_subjects"', json.dumps(decision))

        self.prepare(game, mana={})
        self.checkpoint(game)
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "semantic.choice")
        self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
        check_views(pending=True)
        decisions = {clock.ref: "add", noble.ref: "remove"}
        command = {"action_id": "choose", "decisions": decisions}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
            {**command, "decisions": {**decisions, other.ref: "remove"}})
        game = self.replay(game, load=True)
        check_views(pending=True)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual([2, 1], [game.state.cards[c.object_id].counters["time"] for c in (clock, other)])
        current = game.state.cards[noble.object_id]
        self.assertEqual(("battlefield", 0), (current.zone, current.counters.get("time", 0)))
        sacrifice, = game.state.stack
        self.assertEqual((noble.object_id, GIRL_NOBLE_SACRIFICE_KEY, "A"),
                         (sacrifice.source_object_id, sacrifice.semantic_key, sacrifice.controller))
        self.assertEqual(("counter.removed", "time", 1, 0), tuple(
            sacrifice.context[k] for k in ("event", "counter", "counter_before", "counter_after")))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        departed = game.state.cards.get(noble.object_id)
        self.assertTrue(departed is None or departed.zone != "battlefield")
        game = self.replay(game, load=True)
        check_views(pending=False)

    def test_delayed_time_travel_withdrawal_and_omission(self):
        from unittest.mock import patch
        from quorune.semantic_runtime import tokens_counters_girl_master_runtime as owner

        for cap in (GIRL_CH1_CAPABILITY, "counter.lifecycle.vanishing", GIRL_CH2_CAPABILITY,
                    "continuous.ability.fixed_query_keyword_grant", "combat.block.horsemanship",
                    GIRL_CH3_CAPABILITY, "keyword_action.time_travel", "counter.producer.time_travel"):
            self.assert_shared_capability_required(GIRL_ORACLE_ID, cap)
        original = owner.execute_girl_chapter_3_intent
        with patch.object(owner, "execute_girl_chapter_3_intent", return_value="omitted") as omitted:
            game, _, _ = self._chapter_game(3)
            self.assertTrue(omitted.called)
            self.assertFalse(any(GIRL_CH3_DELAY_FIELD in t.condition for t in game.state.delayed_triggers))
        self.assertIs(owner.execute_girl_chapter_3_intent, original)
        game, _, _ = self._chapter_game(3)
        self.assertTrue(any(GIRL_CH3_DELAY_FIELD in t.condition for t in game.state.delayed_triggers))

    def test_compile_and_untrusted_fail_closed(self) -> None:
        from common import registry_without_capability
        withdrawn = registry_without_capability(GIRL_CH1_CAPABILITY, GIRL_CH2_CAPABILITY, GIRL_CH3_CAPABILITY, BODY_THIEF_CAPABILITY, MASTER_FORMED_COPY_CAPABILITY, MAKE_THEM_PAY_CAPABILITY)
        rec = self.db.by_oracle_id(GIRL_ORACLE_ID)
        ir_untrusted = compile_oracle_card(rec, capability_registry=withdrawn, capability_profile="commander_review")
        self.assertFalse(ir_untrusted.faces[0].exact)
        self.assertEqual(len(ir_untrusted.faces[0].nodes), 3)

        trusted_reg = _integrated_registry()
        ir_trusted = compile_oracle_card(rec, capability_registry=trusted_reg, capability_profile="commander_review")
        self.assertEqual(ir_trusted.faces[0].nodes[0].event, "saga.chapter.1")
        self.assertEqual(ir_trusted.faces[0].nodes[1].event, "saga.chapter.2")
        self.assertEqual(ir_trusted.faces[0].nodes[2].event, "saga.chapter.3")
        self.assertTrue(all(n.lowerable for n in ir_trusted.faces[0].nodes))

    def test_chapter_1_creates_human_noble_with_vanishing_3_and_prevents_damage(self) -> None:
        session, _ = _build_session(self.db, seed=33011)
        engine = session.engine
        girl = _attach_card(engine, self.db.by_oracle_id(GIRL_ORACLE_ID), "A", "battlefield")
        key = _find_program_key(engine, GIRL_ORACLE_ID, GIRL_CH1_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Girl in the Fireplace — I",
            controller="A",
            source_card=girl,
            semantic_key=key,
            event_context={"event": "saga.chapter.1", "card": girl.ref},
        )
        _pass_all_priority(session)

        nobles = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.is_token and c.controller == "A" and "Noble" in c.printed_name
        ]
        self.assertEqual(len(nobles), 1)
        noble = nobles[0]
        self.assertEqual(noble.counters.get("time", 0), 3)
        self.assertTrue(any(s.subject.object_id == noble.object_id for s in engine.state.damage_prevention_shields))

        # Deal 5 damage to the Human Noble token — all damage must be prevented (CR 615).
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "B", "battlefield")
        proposal = damage_proposal(
            engine,
            proposal_id="sb33-girl-noble-prevent-5",
            actor="B",
            source_ref=bear.ref,
            target=noble.ref,
            amount=5,
            combat=False,
            reason="sb33 damage prevention test",
        )
        resolve_damage_batch(engine, [proposal])
        self.assertEqual(noble.zone, "battlefield")
        self.assertEqual(noble.marked_damage, 0)

        # Replay hash determinism & projection sanity.
        pkt = StateProjector(engine.card_db, engine.state).packet("pilot:A", ProjectionCursor())
        self.assertIn("players", pkt["state"])
        self.assertTrue(authoritative_state_hash(engine.state))

    def test_chapter_2_creates_horse_granting_horsemanship_to_doctors(self) -> None:
        session, _ = _build_session(self.db, seed=33012)
        engine = session.engine
        girl = _attach_card(engine, self.db.by_oracle_id(GIRL_ORACLE_ID), "A", "battlefield")
        doctor_a = _attach_card(engine, self.db.lookup("The Tenth Doctor"), "A", "battlefield")
        bear_a = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        doctor_b = _attach_card(engine, self.db.lookup("The Tenth Doctor"), "B", "battlefield")

        key = _find_program_key(engine, GIRL_ORACLE_ID, GIRL_CH2_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Girl in the Fireplace — II",
            controller="A",
            source_card=girl,
            semantic_key=key,
            event_context={"event": "saga.chapter.2", "card": girl.ref},
        )
        _pass_all_priority(session)

        doc_a_data = engine._effective_card_data(doctor_a)
        bear_a_data = engine._effective_card_data(bear_a)
        doc_b_data = engine._effective_card_data(doctor_b)
        self.assertIn("Horsemanship", doc_a_data.get("keywords", ()))
        self.assertNotIn("Horsemanship", bear_a_data.get("keywords", ()))
        self.assertNotIn("Horsemanship", doc_b_data.get("keywords", ()))

    def test_chapter_3_schedules_delayed_combat_damage_time_travel(self) -> None:
        session, _ = _build_session(self.db, seed=33013)
        engine = session.engine
        girl = _attach_card(engine, self.db.by_oracle_id(GIRL_ORACLE_ID), "A", "battlefield")
        key = _find_program_key(engine, GIRL_ORACLE_ID, GIRL_CH3_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Girl in the Fireplace — III",
            controller="A",
            source_card=girl,
            semantic_key=key,
            event_context={"event": "saga.chapter.3", "card": girl.ref},
        )
        _pass_all_priority(session)
        self.assertTrue(
            any(GIRL_CH3_DELAY_FIELD in dt.condition and dt.active for dt in engine.state.delayed_triggers)
        )

    def test_chapter_3_ignores_noncombat_and_expires_next_turn(self) -> None:
        session, _ = _build_session(self.db, seed=33014)
        engine = session.engine
        girl = _attach_card(engine, self.db.by_oracle_id(GIRL_ORACLE_ID), "A", "battlefield")
        key = _find_program_key(engine, GIRL_ORACLE_ID, GIRL_CH3_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Girl in the Fireplace — III",
            controller="A",
            source_card=girl,
            semantic_key=key,
            event_context={"event": "saga.chapter.3", "card": girl.ref},
        )
        _pass_all_priority(session)

        from quorune.semantic_runtime.tokens_counters_girl_master_runtime import collect_girl_in_fireplace_combat_damage_triggers

        batch: list = []
        collect_girl_in_fireplace_combat_damage_triggers(
            engine,
            {"combat": False, "target_kind": "player", "source_controller": "A", "source_types": ("creature",)},
            batch,
        )
        self.assertEqual(batch, [])

        engine.state.turn_sequence += 1
        collect_girl_in_fireplace_combat_damage_triggers(
            engine,
            {"combat": True, "target_kind": "player", "source_controller": "A", "source_types": ("creature",)},
            batch,
        )
        self.assertEqual(batch, [])


class P2Sb33MasterFormedAnewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_body_thief_exiles_creature_with_takeover_counter_and_enters_as_copy(self) -> None:
        session, _ = _build_session(self.db, seed=33021)
        engine = session.engine
        master = _attach_card(engine, self.db.by_oracle_id(MASTER_FORMED_ORACLE_ID), "A", "stack")
        _push_spell_on_stack(session, master, "A")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        key = _find_program_key(engine, MASTER_FORMED_ORACLE_ID, BODY_THIEF_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Master, Formed Anew — Body Thief",
            controller="A",
            source_card=master,
            semantic_key=key,
            event_context={"event": "spell.cast", "card": master.ref},
        )
        _pass_all_priority(session, stop_stack_len=1)
        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        res = session.act("pilot:A", {"action_id": "choose", "cards": [bear.ref]})
        self.assertTrue(res.ok, res)
        self.assertEqual(bear.zone, "exile")
        self.assertEqual(bear.counters.get("takeover", 0), 1)

        # Verify The Master entering the battlefield offers entry-as-a-copy of the exiled creature.
        from quorune.semantic_runtime.entry_copy import entry_copy_replacement_effects
        from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot

        subject = ZoneChangeSubjectSnapshot(
            object_id=master.object_id,
            object_ref=master.ref,
            logical_object_id=master.logical_object_id,
            owner="A",
            controller="A",
            origin="stack",
            destination="battlefield",
            destination_controller="A",
            entry_face_id=master.printed_name,
            object_types=("creature",),
            is_card_object=True,
        )
        copy_effects = entry_copy_replacement_effects(engine, subject)
        self.assertTrue(any(bear.ref in (e.label or "") for e in copy_effects))
        self.assertTrue(authoritative_state_hash(engine.state))

    def test_body_thief_decline_leaves_master_as_0_1(self) -> None:
        session, _ = _build_session(self.db, seed=33022)
        engine = session.engine
        master = _attach_card(engine, self.db.by_oracle_id(MASTER_FORMED_ORACLE_ID), "A", "stack")
        _push_spell_on_stack(session, master, "A")
        bear = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        key = _find_program_key(engine, MASTER_FORMED_ORACLE_ID, BODY_THIEF_OP)
        _resolve_semantic_trigger_on_stack(
            session,
            label="The Master, Formed Anew — Body Thief",
            controller="A",
            source_card=master,
            semantic_key=key,
            event_context={"event": "spell.cast", "card": master.ref},
        )
        _pass_all_priority(session, stop_stack_len=1)
        res = session.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, res)
        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(bear.counters.get("takeover", 0), 0)

    def test_entry_copy_ignores_exiled_cards_without_takeover_or_noncreatures(self) -> None:
        session, _ = _build_session(self.db, seed=33023)
        engine = session.engine
        master = _attach_card(engine, self.db.by_oracle_id(MASTER_FORMED_ORACLE_ID), "A", "stack")
        _push_spell_on_stack(session, master, "A")
        no_counter = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "exile")
        noncreature = _attach_card(engine, self.db.lookup("Plains"), "A", "exile")
        noncreature.counters["takeover"] = 1

        from quorune.semantic_runtime.entry_copy import entry_copy_replacement_effects
        from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot

        subject = ZoneChangeSubjectSnapshot(
            object_id=master.object_id,
            object_ref=master.ref,
            logical_object_id=master.logical_object_id,
            owner="A",
            controller="A",
            origin="stack",
            destination="battlefield",
            destination_controller="A",
            entry_face_id=master.printed_name,
            object_types=("creature",),
            is_card_object=True,
        )
        copy_effects = entry_copy_replacement_effects(engine, subject)
        self.assertFalse(any(no_counter.ref in (e.label or "") for e in copy_effects))
        self.assertFalse(any(noncreature.ref in (e.label or "") for e in copy_effects))


class P2Sb33MasterGallifreyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_make_them_pay_villainous_choice_lose_life(self) -> None:
        session, _ = _build_session(self.db, seed=33031)
        engine = session.engine
        master = _attach_card(engine, self.db.by_oracle_id(MASTER_GALLIFREY_ORACLE_ID), "A", "battlefield")
        art_cre = _attach_card(engine, self.db.lookup("Ornithopter"), "A", "battlefield")
        engine.state.players["B"].life = 45
        engine.state.players["C"].life = 30
        engine.state.players["D"].life = 20

        ZoneTransitionOwner(engine).move_card(
            art_cre.object_id,
            "graveyard",
            reason="combat death",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _flush_triggers_and_resolve(session)
        # Step 1: Controller chooses to exile.
        res = session.act("pilot:A", {"action_id": "choose", "value": "exile"})
        self.assertTrue(res.ok, res)
        self.assertEqual(art_cre.zone, "exile")
        # Step 2: Only B has the most life (45), so B faces the villainous choice directly!
        self.assertEqual(session.pending_principals(), ["pilot:B"])
        res = session.act("pilot:B", {"action_id": "choose", "value": "lose_4_life"})
        self.assertTrue(res.ok, res)
        self.assertEqual(engine.state.players["B"].life, 41)
        self.assertTrue(authoritative_state_hash(engine.state))

    def test_make_them_pay_villainous_choice_create_token_copy(self) -> None:
        session, _ = _build_session(self.db, seed=33032)
        engine = session.engine
        _attach_card(engine, self.db.by_oracle_id(MASTER_GALLIFREY_ORACLE_ID), "A", "battlefield")
        art_cre = _attach_card(engine, self.db.lookup("Ornithopter"), "A", "battlefield")
        engine.state.players["B"].life = 50
        engine.state.players["C"].life = 25
        engine.state.players["D"].life = 25

        ZoneTransitionOwner(engine).move_card(
            art_cre.object_id,
            "graveyard",
            reason="destroy",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _flush_triggers_and_resolve(session)
        res = session.act("pilot:A", {"action_id": "choose", "value": "exile"})
        self.assertTrue(res.ok, res)
        self.assertEqual(session.pending_principals(), ["pilot:B"])
        res = session.act("pilot:B", {"action_id": "choose", "value": "create_token_copy"})
        self.assertTrue(res.ok, res)
        tokens = [
            c for c in engine.state.cards.values()
            if c.zone == "battlefield" and c.is_token and c.controller == "A" and c.printed_name == "Ornithopter"
        ]
        self.assertEqual(len(tokens), 1)
        self.assertEqual(engine.state.players["B"].life, 50)
        self.assertTrue(authoritative_state_hash(engine.state))

    def test_make_them_pay_tied_highest_life_opponent_selection(self) -> None:
        session, _ = _build_session(self.db, seed=33033)
        engine = session.engine
        _attach_card(engine, self.db.by_oracle_id(MASTER_GALLIFREY_ORACLE_ID), "A", "battlefield")
        art_cre = _attach_card(engine, self.db.lookup("Ornithopter"), "A", "battlefield")
        engine.state.players["B"].life = 40
        engine.state.players["C"].life = 40
        engine.state.players["D"].life = 20

        ZoneTransitionOwner(engine).move_card(
            art_cre.object_id,
            "graveyard",
            reason="destroy",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _flush_triggers_and_resolve(session)
        res = session.act("pilot:A", {"action_id": "choose", "value": "exile"})
        self.assertTrue(res.ok, res)
        # Tied between B and C — controller A chooses C!
        self.assertEqual(session.pending_principals(), ["pilot:A"])
        res = session.act("pilot:A", {"action_id": "choose", "value": "C"})
        self.assertTrue(res.ok, res)
        self.assertEqual(session.pending_principals(), ["pilot:C"])
        res = session.act("pilot:C", {"action_id": "choose", "value": "lose_4_life"})
        self.assertTrue(res.ok, res)
        self.assertEqual(engine.state.players["C"].life, 36)
        self.assertEqual(engine.state.players["B"].life, 40)

    def test_make_them_pay_ignores_tokens_nonartifacts_and_decline(self) -> None:
        session, _ = _build_session(self.db, seed=33034)
        engine = session.engine
        _attach_card(engine, self.db.by_oracle_id(MASTER_GALLIFREY_ORACLE_ID), "A", "battlefield")
        tok = _attach_card(engine, self.db.lookup("Ornithopter"), "A", "battlefield", is_token=True)
        non_art = _attach_card(engine, self.db.lookup("Grizzly Bears"), "A", "battlefield")
        ZoneTransitionOwner(engine).move_card(
            tok.object_id, "graveyard", reason="destroy", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        ZoneTransitionOwner(engine).move_card(
            non_art.object_id, "graveyard", reason="destroy", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _flush_triggers_and_resolve(session)
        self.assertEqual(session.state.pending_decision.kind, "priority")

        # Real nontoken artifact creature dies, controller declines exile -> stays in GY, no villainous choice.
        real = _attach_card(engine, self.db.lookup("Ornithopter"), "A", "battlefield")
        ZoneTransitionOwner(engine).move_card(
            real.object_id, "graveyard", reason="destroy", semantic_events=True,
            transition_kind=ZoneTransitionKind.ORDINARY,
        )
        _flush_triggers_and_resolve(session)
        res = session.act("pilot:A", {"action_id": "choose", "value": "decline"})
        self.assertTrue(res.ok, res)
        self.assertEqual(real.zone, "graveyard")
        self.assertEqual(session.state.pending_decision.kind, "priority")


if __name__ == "__main__":
    unittest.main()
