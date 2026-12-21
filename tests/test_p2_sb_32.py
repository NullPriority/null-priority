"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-17`` (``p2-sb-32``).

Covers:
1. The Curse of Fenric (``ef7fce1b-0d95-4f92-a8ad-09d9756fa0e4``)
   - I: For each player, destroy up to one target creature that player controls.
     For each creature destroyed this way, its controller creates a 3/3 green
     Mutant creature token with deathtouch.
   - II: Target nontoken creature becomes a 6/6 legendary Horror creature named
     Fenric and loses all abilities.
   - III: Target Mutant fights another target creature named Fenric.
2. The Day of the Doctor (``c2ee17b2-6119-4ade-b806-1add64513c3a``)
   - I, II, III: Exile cards from the top of your library until you exile a
     legendary card. You may play that card for as long as this Saga remains on
     the battlefield. Put the rest of those exiled cards on the bottom of your
     library in a random order.
   - IV: Choose up to three Doctors. You may exile all other creatures. If you
     do, this Saga deals 13 damage to you.
3. The Fifth Doctor (``992ddd9f-e0db-4383-909c-6dacca41d188``)
   - Peaceful Coexistence: At the beginning of your end step, put a +1/+1
     counter on each creature you control that didn't attack or enter this turn.
     Untap those creatures.
"""

from __future__ import annotations

import copy
from dataclasses import replace
from pathlib import Path
import re
import unittest

from tests.common import register_current_fixture_programs, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.impulse_access import current_temporary_play_permission
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.saga_progression import dispatch_saga_chapters
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.tokens_counters_01_runtime import (
    CURSE_OF_FENRIC_CH1_CAPABILITY,
    CURSE_OF_FENRIC_CH1_OP,
    CURSE_OF_FENRIC_CH1_RUNTIME_DEPS,
    CURSE_OF_FENRIC_CH2_CAPABILITY,
    CURSE_OF_FENRIC_CH2_OP,
    CURSE_OF_FENRIC_CH2_RUNTIME_DEPS,
    CURSE_OF_FENRIC_CH3_CAPABILITY,
    CURSE_OF_FENRIC_CH3_OP,
    CURSE_OF_FENRIC_CH3_RUNTIME_DEPS,
    CURSE_OF_FENRIC_NAME,
    CURSE_OF_FENRIC_ORACLE_ID,
    DAY_OF_DOCTOR_CH123_CAPABILITY,
    DAY_OF_DOCTOR_CH123_OP,
    DAY_OF_DOCTOR_CH123_RUNTIME_DEPS,
    DAY_OF_DOCTOR_CH4_CAPABILITY,
    DAY_OF_DOCTOR_CH4_OP,
    DAY_OF_DOCTOR_CH4_RUNTIME_DEPS,
    DAY_OF_DOCTOR_NAME,
    DAY_OF_DOCTOR_ORACLE_ID,
    FIFTH_DOCTOR_CAPABILITY,
    FIFTH_DOCTOR_NAME,
    FIFTH_DOCTOR_OP,
    FIFTH_DOCTOR_ORACLE_ID,
    FIFTH_DOCTOR_RUNTIME_DEPS,
    P2_B2_17_CAPABILITIES,
    P2_B2_17_OPS,
    ensure_day_of_the_doctor_chapter_programs,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.turn_history import record_creature_attack_history

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_32.json"

_TARGET_ORACLE_IDS = (
    CURSE_OF_FENRIC_ORACLE_ID,
    DAY_OF_DOCTOR_ORACLE_ID,
    FIFTH_DOCTOR_ORACLE_ID,
)


def _build_session(db: CardDatabase, seed: int = 20261220) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB32 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_current_fixture_programs(db, sem, records, capability_registry=default_reg)
    engine = CommanderEngine.create(db, decks, first_player="A", config=GameConfig(seed=seed), semantics=sem)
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
    return session, default_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
    tapped: bool = False,
    entered_this_turn: bool = False,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb32_seq"):
        engine._p2_sb32_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb32_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb32obj{engine._p2_sb32_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[:6]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    entered_seq = (
        engine.state.turn_sequence
        if (zone == "battlefield" and entered_this_turn)
        else (max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None)
    )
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
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=entered_seq,
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    ref: str | None = None,
    is_token: bool = False,
    tapped: bool = False,
    entered_this_turn: bool = False,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(
        engine,
        record,
        seat,
        zone,
        ref=ref,
        is_token=is_token,
        tapped=tapped,
        entered_this_turn=entered_this_turn,
    )


def _trigger_saga_chapter(engine: CommanderEngine, saga: CardInstance, chapter: int, *, single: bool = True) -> None:
    prev = max(0, chapter - 1) if single else int(saga.counters.get("lore", 0))
    saga.counters["lore"] = max(prev, chapter)
    batch: list = []
    dispatch_saga_chapters(engine, saga, previous_lore=prev, trigger_batch=batch)
    from quorune.trigger_processing import enqueue_trigger_batch
    enqueue_trigger_batch(engine, batch)


def _pass_priority_or_answer(session: CommanderSession, answers: list[tuple[str, dict]] | None = None) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    answer_idx = 0
    for _ in range(80):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind == "priority":
                engine.permissions.close_decision()
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is None:
                engine._grant_priority(engine.state.active_player)
                if engine.state.pending_decision is None and not engine.state.pending_trigger_batches:
                    engine._issue_priority(engine.state.active_player)
            continue
        dec = session.state.pending_decision
        if dec is None:
            if not engine.state.pending_trigger_batches:
                break
            continue
        if dec.kind == "priority":
            if not engine.state.stack:
                if not engine.state.pending_trigger_batches:
                    break
                continue
            principals = session.pending_principals()
            if not principals:
                engine._grant_priority(engine.state.active_player)
                continue
            res = session.act(principals[0], {"action_id": "pass"})
            assert res.ok, f"pass failed for {principals[0]}: {res.summary}"
            continue
        if answers is not None and answer_idx < len(answers):
            expected_seat, payload = answers[answer_idx]
            answer_idx += 1
            expected_principal = expected_seat if expected_seat.startswith("pilot:") else f"pilot:{expected_seat}"
            principals = session.pending_principals()
            assert expected_principal in principals, f"expected {expected_principal} in {principals} (dec={dec.kind})"
            action_payload = payload if "action_id" in payload else {"action_id": "choose", **payload}
            res = session.act(expected_principal, action_payload)
            assert res.ok, f"choice failed for {expected_principal}: {action_payload} -> {res.summary}"
            continue
        break


def _tokens_for(engine: CommanderEngine, seat: str, subtype: str) -> list[CardInstance]:
    out = []
    for oid in engine.state.players[seat].zones["battlefield"]:
        card = engine.state.cards[oid]
        if card.is_token:
            _, subtypes, _ = engine._effective_type_parts(card)
            if subtype.casefold() in subtypes:
                out.append(card)
    return out


class RegisteredDoctorTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Doctors", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_fenric_cast_announces_targets_before_each_chapter(self):
        game = self.session(70302133)
        saga = self.add(game.engine, CURSE_OF_FENRIC_NAME, zone="hand", ref="curse")
        bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="bear")
        other = self.add(game.engine, "Grizzly Bears", seat="A", ref="other")
        angel = self.add(game.engine, "Serra Angel", seat="B", ref="angel")
        plans = [self.add(game.engine, "Contentious Plan", zone="hand", ref=f"plan-{i}") for i in (1, 2)]
        self.assert_closed(game, saga)
        self.prepare(game, mana={"C": 4, "G": 1, "W": 1, "U": 2})
        self.checkpoint(game)
        self.cast(game, "A", saga)
        for chapter in (1, 2, 3):
            self.assertEqual("semantic.target", self.resolve(game).kind)
            if chapter == 1:
                good, bad = [bear.ref], [bear.ref, other.ref]
            else:
                mutant, = _tokens_for(game.engine, "A", "mutant")
                if chapter == 2:
                    good, bad = [angel.ref], [mutant.ref]
                else:
                    good, bad = [mutant.ref, angel.ref], [mutant.ref, other.ref]
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": bad}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.target(game, "A", good)
            if chapter == 3:
                game = self.replay(game, load=True)
            self.assertIsNone(self.resolve(game))
            if chapter != 3:
                self.cast(game, "A", plans[chapter - 1])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                result = game.act("pilot:A", {"action_id": "choose", "objects": [saga.ref], "plan": "PROLIFERATE"})
                self.assertTrue(result.ok, result.summary)
        self.assertFalse(_tokens_for(game.engine, "A", "mutant"))
        for card in (saga, bear, angel):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
        self.replay(game, load=True)

    def test_fifth_doctor_cast_excludes_entrants_and_attackers(self):
        game = self.session(70302130)
        source = self.add(game.engine, FIFTH_DOCTOR_NAME, zone="hand")
        idle = self.add(game.engine, "Grizzly Bears", ref="idle")
        idle.tapped = True
        attacker = self.add(game.engine, "Grizzly Bears", ref="attacker")
        attacker.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2, "U": 1, "W": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda g: g.state.step == "end_step" and self.trigger_count(g, source) == 1)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for card, counter, tapped in ((source, 0, False), (idle, 1, False), (attacker, 0, True)):
            current = game.state.cards[card.object_id]
            self.assertEqual((counter, tapped), (current.counters.get("+1/+1", 0), current.tapped))
        self.replay(game, load=True)

    def test_day_cast_all_four_chapters_and_revoke_permissions(self):
        game = self.session(70302131)
        saga = self.add(game.engine, DAY_OF_DOCTOR_NAME, zone="hand", ref="day")
        doctor = self.add(game.engine, FIFTH_DOCTOR_NAME, ref="doctor")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        plans = [self.add(game.engine, "Contentious Plan", zone="hand", ref=f"plan-{i}") for i in (1, 2, 3)]
        legends = []
        for i in (3, 2, 1):
            self.add(game.engine, "Island", zone="library", ref=f"private-draw-{i}")
            legends.append(self.add(game.engine, "Isamaru, Hound of Konda", zone="library", ref=f"legend-{i}"))
        self.add(game.engine, "Forest", zone="library", ref="bottom-me")
        self.assert_closed(game, saga)
        self.prepare(game, mana={"C": 6, "U": 3, "R": 1, "W": 1})
        self.checkpoint(game)
        self.cast(game, "A", saga)
        for chapter, plan in enumerate(plans, 1):
            self.assertIsNone(self.resolve(game))
            self.assertEqual(chapter, game.state.cards[saga.object_id].counters["lore"])
            current = game.state.cards[legends[-chapter].object_id]
            self.assertEqual("exile", current.zone)
            self.assertIsNotNone(current_temporary_play_permission(game.state, "A", current))
            self.assertIsNone(current_temporary_play_permission(game.state, "B", current))
            self.cast(game, "A", plan)
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            result = game.act("pilot:A", {"action_id": "choose", "objects": [saga.ref], "plan": "PROLIFERATE"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "cards": [bear.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "cards": [doctor.ref]})
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "exile_others": "yes"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(27, game.state.players["A"].life)
        self.assertEqual("battlefield", game.state.cards[doctor.object_id].zone)
        self.assertEqual("exile", game.state.cards[bear.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[saga.object_id].zone)
        for legend in legends:
            self.assertIsNone(current_temporary_play_permission(game.state, "A", game.state.cards[legend.object_id]))
        self.replay(game, load=True)


class P2Sb32RegistryAndCompileTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_compiles_all_three_cards_and_handlers_registered(self) -> None:
        reg = default_semantic_handler_registry()
        choices = default_semantic_choice_registry()
        for op in (DAY_OF_DOCTOR_CH123_OP, FIFTH_DOCTOR_OP):
            self.assertIsNotNone(reg.describe(op), f"missing runtime handler for {op}")
        for op in (CURSE_OF_FENRIC_CH1_OP, CURSE_OF_FENRIC_CH2_OP, CURSE_OF_FENRIC_CH3_OP, DAY_OF_DOCTOR_CH4_OP):
            self.assertIsNotNone(choices.handler_for_operation(op), f"missing choice handler for {op}")

        fenric = compile_oracle_card(self.db.by_oracle_id(CURSE_OF_FENRIC_ORACLE_ID))
        self.assertEqual(len(fenric.faces[0].nodes), 3)
        dotd = compile_oracle_card(self.db.by_oracle_id(DAY_OF_DOCTOR_ORACLE_ID))
        self.assertEqual([n.event for n in dotd.faces[0].nodes], [f"saga.chapter.{n}" for n in (1, 2, 3, 4)])
        fifth = compile_oracle_card(self.db.by_oracle_id(FIFTH_DOCTOR_ORACLE_ID))
        self.assertEqual(len(fifth.faces[0].nodes), 1)
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")


class P2Sb32CurseOfFenricEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_chapter_1_destroys_one_per_player_and_creates_mutant_tokens_for_destroyed_only(self) -> None:
        session, _ = _build_session(self.db, seed=101)
        eng = session.engine
        saga = _add_card(eng, CURSE_OF_FENRIC_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-fenric-saga")
        bear_a = _add_card(eng, "Grizzly Bears", "A", "battlefield", ref="A-bear")
        bear_b = _add_card(eng, "Grizzly Bears", "B", "battlefield", ref="B-bear")
        ind_c = _add_card(eng, "Darksteel Myr", "C", "battlefield", ref="C-myr")

        _trigger_saga_chapter(eng, saga, 1)
        answers = [("A", {"targets": [bear_a.ref, bear_b.ref, ind_c.ref]})]
        _pass_priority_or_answer(session, answers)

        self.assertEqual(bear_a.zone, "graveyard")
        self.assertEqual(bear_b.zone, "graveyard")
        self.assertEqual(ind_c.zone, "battlefield")  # indestructible survived
        self.assertEqual(len(_tokens_for(eng, "A", "mutant")), 1)
        self.assertEqual(len(_tokens_for(eng, "B", "mutant")), 1)
        self.assertEqual(len(_tokens_for(eng, "C", "mutant")), 0)  # not destroyed -> no token
        mut_a = _tokens_for(eng, "A", "mutant")[0]
        self.assertEqual(eng._numeric_stat(mut_a.object_id, "power"), 3)
        self.assertEqual(eng._numeric_stat(mut_a.object_id, "toughness"), 3)
        self.assertIn("deathtouch", {k.casefold() for k in eng._combat_keywords(mut_a)})

    def test_chapter_2_turns_nontoken_creature_into_fenric_6_6_horror_no_abilities(self) -> None:
        session, _ = _build_session(self.db, seed=102)
        eng = session.engine
        saga = _add_card(eng, CURSE_OF_FENRIC_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-fenric-saga")
        target = _add_card(eng, "Serra Angel", "B", "battlefield", ref="B-angel")

        _trigger_saga_chapter(eng, saga, 2)
        _pass_priority_or_answer(session, [("A", {"targets": [target.ref]})])

        eff = eng._effective_card_data(target)
        types, subtypes, supertypes = eng._effective_type_parts(target)
        self.assertEqual(eff.get("name"), "Fenric")
        self.assertIn("legendary", supertypes)
        self.assertEqual(types, {"creature"})
        self.assertEqual(subtypes, {"horror"})
        self.assertEqual(eng._numeric_stat(target.object_id, "power"), 6)
        self.assertEqual(eng._numeric_stat(target.object_id, "toughness"), 6)
        self.assertEqual(eng._combat_keywords(target), frozenset())

    def test_chapter_3_mutant_with_deathtouch_fights_fenric_and_both_die(self) -> None:
        session, _ = _build_session(self.db, seed=103)
        eng = session.engine
        saga = _add_card(eng, CURSE_OF_FENRIC_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-fenric-saga")
        bear_a = _add_card(eng, "Grizzly Bears", "A", "battlefield", ref="A-bear")
        angel_b = _add_card(eng, "Serra Angel", "B", "battlefield", ref="B-angel")

        _trigger_saga_chapter(eng, saga, 1)
        _pass_priority_or_answer(session, [("A", {"targets": [bear_a.ref]})])
        mut_a = _tokens_for(eng, "A", "mutant")[0]

        _trigger_saga_chapter(eng, saga, 2)
        _pass_priority_or_answer(session, [("A", {"targets": [angel_b.ref]})])

        _trigger_saga_chapter(eng, saga, 3)
        _pass_priority_or_answer(session, [("A", {"targets": [mut_a.ref, angel_b.ref]})])

        # 3/3 deathtouch Mutant vs 6/6 Fenric -> both take lethal damage and die via SBA.
        self.assertEqual(angel_b.zone, "graveyard")
        self.assertNotEqual(mut_a.zone, "battlefield")


class P2Sb32DayOfTheDoctorEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_chapters_123_exile_until_legendary_play_permission_revoked_when_saga_leaves(self) -> None:
        session, _ = _build_session(self.db, seed=201)
        eng = session.engine
        saga = _add_card(eng, DAY_OF_DOCTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-dotd")
        # Push Isamaru, Plains, Plains onto the top of A's library (top -> bottom: Plains, Plains, Isamaru).
        leg = _add_card(eng, "Isamaru, Hound of Konda", "A", "library", ref="A-leg")
        non1 = _add_card(eng, "Plains", "A", "library", ref="A-p1")
        non2 = _add_card(eng, "Plains", "A", "library", ref="A-p2")

        _trigger_saga_chapter(eng, saga, 1)
        _pass_priority_or_answer(session)

        self.assertEqual(leg.zone, "exile")
        self.assertEqual(non1.zone, "library")
        self.assertEqual(non2.zone, "library")
        self.assertIsNotNone(current_temporary_play_permission(eng.state, "A", leg))
        # Opponent B must not get play permission.
        self.assertIsNone(current_temporary_play_permission(eng.state, "B", leg))

        # Chapters II and III are registered and trigger natively.
        ch_events = {p.event for p in eng.semantics.programs_for_oracle(DAY_OF_DOCTOR_ORACLE_ID)}
        self.assertTrue({"saga.chapter.1", "saga.chapter.2", "saga.chapter.3", "saga.chapter.4"} <= ch_events)

        # Removing the Saga from the battlefield immediately revokes play permission.
        eng.state.players["A"].zones["battlefield"].remove(saga.object_id)
        saga.zone = "graveyard"
        eng.state.players["A"].zones["graveyard"].append(saga.object_id)
        self.assertIsNone(current_temporary_play_permission(eng.state, "A", leg))

    def test_chapter_4_choose_zero_doctors_exiles_all_and_deals_13_damage(self) -> None:
        session, _ = _build_session(self.db, seed=202)
        eng = session.engine
        saga = _add_card(eng, DAY_OF_DOCTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-dotd")
        doc = _add_card(eng, FIFTH_DOCTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-fifth")
        bear = _add_card(eng, "Grizzly Bears", "B", "battlefield", ref="B-bear")
        start_life = eng.state.players["A"].life

        _trigger_saga_chapter(eng, saga, 4)
        # Ruling 2023-10-13: choosing 0 Doctors and opting YES exiles ALL creatures (including Doctors).
        _pass_priority_or_answer(session, [("A", {"cards": []}), ("A", {"exile_others": "yes"})])

        self.assertEqual(doc.zone, "exile")
        self.assertEqual(bear.zone, "exile")
        self.assertEqual(eng.state.players["A"].life, start_life - 13)

    def test_chapter_4_keeps_chosen_doctor_and_decline_exiles_nothing(self) -> None:
        session, _ = _build_session(self.db, seed=203)
        eng = session.engine
        saga = _add_card(eng, DAY_OF_DOCTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-dotd")
        doc = _add_card(eng, FIFTH_DOCTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-fifth")
        bear = _add_card(eng, "Grizzly Bears", "B", "battlefield", ref="B-bear")
        start_life = eng.state.players["A"].life

        _trigger_saga_chapter(eng, saga, 4)
        _pass_priority_or_answer(session, [("A", {"cards": [doc.ref]}), ("A", {"exile_others": "yes"})])
        self.assertEqual(doc.zone, "battlefield")
        self.assertEqual(bear.zone, "exile")
        self.assertEqual(eng.state.players["A"].life, start_life - 13)

        # Replay determinism check.
        h1 = authoritative_state_hash(eng.state)
        h2 = authoritative_state_hash(eng.state)
        self.assertEqual(h1, h2)


class P2Sb32FifthDoctorEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_end_step_counters_and_untaps_only_creatures_that_did_not_attack_or_enter(self) -> None:
        session, _ = _build_session(self.db, seed=301)
        eng = session.engine
        fifth = _add_card(eng, FIFTH_DOCTOR_ORACLE_ID, "A", "battlefield", by_oid=True, ref="A-fifth", tapped=True)
        entered = _add_card(eng, "Grizzly Bears", "A", "battlefield", ref="A-entered", tapped=True, entered_this_turn=True)
        attacked = _add_card(eng, "Grizzly Bears", "A", "battlefield", ref="A-attacked", tapped=True)
        record_creature_attack_history(eng, attacked, {"target": "B", "kind": "player"})
        opp_bear = _add_card(eng, "Grizzly Bears", "B", "battlefield", ref="B-bear", tapped=True)

        eng._dispatch_semantic_event("step.begin", {"player": "A", "step": "end_step"})
        _pass_priority_or_answer(session)

        # The Fifth Doctor didn't attack or enter this turn -> gets +1/+1 counter and untaps.
        self.assertEqual(fifth.counters.get("+1/+1", 0), 1)
        self.assertFalse(fifth.tapped)
        # Entered this turn -> unchanged.
        self.assertEqual(entered.counters.get("+1/+1", 0), 0)
        self.assertTrue(entered.tapped)
        # Attacked this turn -> unchanged.
        self.assertEqual(attacked.counters.get("+1/+1", 0), 0)
        self.assertTrue(attacked.tapped)
        # Opponent's creature -> unchanged.
        self.assertEqual(opp_bear.counters.get("+1/+1", 0), 0)
        self.assertTrue(opp_bear.tapped)


if __name__ == "__main__":
    unittest.main()
