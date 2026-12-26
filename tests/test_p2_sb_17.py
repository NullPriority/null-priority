"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-17`` (``p2-b2-02``).

Covers:
1. Survivor's Med Kit (fa08400f-b7ca-4c5c-b7ca-a6583b783878, PIP)
   - {1}, {T}: Choose one that hasn't been chosen —
     • Stimpak — Draw a card.
     • Fancy Lads Snack Cakes — Create a Food token.
     • RadAway — Target player loses all rad counters. Sacrifice this artifact.
2. The Nipton Lottery (8af798a9-2198-4f39-aa6d-5420a0f1203c, PIP)
   - Choose a creature at random. You gain control of that creature until end of turn.
     Untap it. It gains haste until end of turn. Then destroy all other creatures.
3. Three Dog, Galaxy News DJ (cc504f00-f177-4def-956d-92a2217438bb, PIP)
   - Whenever you attack, you may pay {2} and sacrifice an Aura attached to Three Dog.
     When you sacrifice an Aura this way, for each other attacking creature you control,
     create a token that's a copy of that Aura attached to that creature.
"""

from __future__ import annotations


import copy
from dataclasses import replace
import json
from pathlib import Path
import random
import unittest
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash as reject_unchanged
from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.counter_state import CounterChange, commit_counter_changes, plan_counter_changes, player_counter_snapshot
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rad_counter_model import RAD_COUNTER
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.static_control_03_choices import (
    MedKitModeChoiceHandler,
    MedKitRadAwayTargetChoiceHandler,
    ThreeDogAttackChoiceHandler,
)
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.static_control_05_runtime import (
    MED_KIT_ACTIVATE_OP,
    MED_KIT_MODES,
    MED_KIT_NAME,
    MED_KIT_ORACLE_ID,
    MED_KIT_RADAWAY_TARGET_OP,
    MED_KIT_TEMPLATE_ID,
    MedKitResolveIntent,
    NIPTON_LOTTERY_NAME,
    NIPTON_LOTTERY_OP,
    NIPTON_LOTTERY_ORACLE_ID,
    NIPTON_LOTTERY_TEMPLATE_ID,
    NiptonLotteryHandler,
    P2_B2_02_CAPABILITIES,
    P2_B2_02_OPS,
    THREE_DOG_ATTACK_OP,
    THREE_DOG_NAME,
    THREE_DOG_ORACLE_ID,
    THREE_DOG_REFLEXIVE_RESOLVE_OP,
    THREE_DOG_TEMPLATE_ID,
    ThreeDogReflexiveResolveHandler,
    execute_med_kit_resolve_intent,
    med_kit_chosen_modes,
    med_kit_unchosen_modes,
    record_med_kit_mode,
)
from quorune.session import CommanderSession
from session_fixture_support import (
    build_predicate_promoted_session,
)
from tests.capability_registry_support import integrated_registry as _integrated_registry
from tests.engine_card_fixture_support import attach_engine_record_card

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_17.json"

_TARGET_ORACLE_IDS = (MED_KIT_ORACLE_ID, NIPTON_LOTTERY_ORACLE_ID, THREE_DOG_ORACLE_ID)


def _is_sb17_program(prog) -> bool:
    return any(
        (isinstance(e, dict) or hasattr(e, "get")) and e.get("op") in P2_B2_02_OPS
        for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 1701) -> tuple[CommanderSession, CapabilityRegistry]:
    default_reg = load_default_capability_registry()
    trusted_reg = _integrated_registry()
    aura_records = [db.lookup("Holy Strength"), db.lookup("Pacifism")]
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    session = build_predicate_promoted_session(
        db,
        [*records, *aura_records],
        deck_name="P2 SB17 Test",
        seed=seed,
        capability_registry=default_reg,
        promote_predicate=lambda prog: prog.oracle_id not in _TARGET_ORACLE_IDS or _is_sb17_program(prog),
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
        seq_attr="_p2_sb17_seq",
        id_format="sb17obj{seq:08d}",
        ref_suffix_mode="id_prefix6",
        ref=ref,
        is_token=is_token,
    )


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    ref: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, ref=ref)


def _pass_all_priority(session: CommanderSession, max_steps: int = 32) -> None:
    from quorune.trigger_processing import begin_pending_trigger_batch

    engine = session.engine
    for _ in range(max_steps):
        if engine.state.pending_trigger_batches and (
            engine.state.pending_decision is None or engine.state.pending_decision.kind == "priority"
        ):
            begin_pending_trigger_batch(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                return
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
            return


def _resolve_med_kit_via_stack(
    session: CommanderSession,
    med_kit: CardInstance,
    *,
    actor: str,
    mode: str,
    target_player: str | None = None,
) -> None:
    engine = session.engine
    ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="activated_ability",
        controller=actor,
        label=f"{MED_KIT_NAME} — modal",
        source_object_id=med_kit.object_id,
        visibility=list(engine.seats),
        context={
            "source_logical_object_id": med_kit.logical_object_id,
            "dynamic_effects": [
                {"op": MED_KIT_ACTIVATE_OP, "p2_b2_02_version": 1},
            ],
        },
    )
    engine.state.stack.append(item)
    _pass_all_priority(session)
    dec = session.state.pending_decision
    if dec is not None and dec.kind != "priority":
        res = session.act(f"pilot:{actor}", {"action_id": "choose", "mode": mode})
        if not res.ok:
            raise AssertionError(f"Med Kit mode response failed: {res.summary}")
        dec2 = session.state.pending_decision
        if mode == "radaway" and dec2 is not None and dec2.kind != "priority":
            res2 = session.act(f"pilot:{actor}", {"action_id": "choose", "target_player": target_player})
            if not res2.ok:
                raise AssertionError(f"Med Kit RadAway target response failed: {res2.summary}")
    _pass_all_priority(session)


class P2Sb17RegistrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_registry_and_fragment_are_aligned(self) -> None:
        handlers = discover_p2_face_handlers()
        sources = {str(h.source) for h in handlers}
        self.assertTrue(any("p2-b2-02-survivors-med-kit" in s for s in sources))
        self.assertTrue(any("p2-b2-02-the-nipton-lottery" in s for s in sources))
        self.assertTrue(any("p2-b2-02-three-dog-galaxy-news-dj" in s for s in sources))

        runtime_reg = default_semantic_handler_registry()
        rinv = {row["operation"]: row["handler_id"] for row in runtime_reg.inventory()}
        self.assertEqual(rinv.get(NIPTON_LOTTERY_OP), NiptonLotteryHandler().handler_id)
        self.assertEqual(rinv.get(THREE_DOG_REFLEXIVE_RESOLVE_OP), ThreeDogReflexiveResolveHandler().handler_id)

        choice_reg = default_semantic_choice_registry()
        self.assertIsInstance(choice_reg.handler_for_operation(MED_KIT_ACTIVATE_OP), MedKitModeChoiceHandler)
        self.assertIsInstance(choice_reg.handler_for_operation(MED_KIT_RADAWAY_TARGET_OP), MedKitRadAwayTargetChoiceHandler)
        self.assertIsInstance(choice_reg.handler_for_operation(THREE_DOG_ATTACK_OP), ThreeDogAttackChoiceHandler)

        # Verify all 3 cards compile declaratively with zero unmatched residuals on the target nodes.
        med_ir = compile_oracle_card(self.db.by_oracle_id(MED_KIT_ORACLE_ID))
        self.assertEqual(med_ir.faces[0].nodes[0].template_id, MED_KIT_TEMPLATE_ID)
        self.assertEqual(med_ir.faces[0].nodes[0].kind, "activated_ability")
        self.assertIsNotNone(med_ir.faces[0].nodes[0].cost)
        self.assertTrue(med_ir.faces[0].nodes[0].cost["tap_source"])
        self.assertEqual(med_ir.faces[0].nodes[0].cost["mana"]["GENERIC"], 1)

        nipton_ir = compile_oracle_card(self.db.by_oracle_id(NIPTON_LOTTERY_ORACLE_ID))
        self.assertEqual(nipton_ir.faces[0].nodes[0].template_id, NIPTON_LOTTERY_TEMPLATE_ID)
        self.assertEqual(nipton_ir.faces[0].nodes[0].kind, "spell_ability")

        td_ir = compile_oracle_card(self.db.by_oracle_id(THREE_DOG_ORACLE_ID))
        self.assertEqual(td_ir.faces[0].nodes[0].template_id, THREE_DOG_TEMPLATE_ID)
        self.assertEqual(td_ir.faces[0].nodes[0].event, "player.attacks")

        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_17.json absent in detached worktree")
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        frag_ids = {c["id"] for c in fragment["capabilities"]}
        self.assertEqual(frag_ids, set(P2_B2_02_CAPABILITIES))
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "tested")


class P2Sb17MedKitEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_med_kit_all_three_modes_and_incarnation_reset(self) -> None:
        session, _ = _build_session(self.db, seed=1702)
        engine = session.engine
        med_kit = _add_card(engine, MED_KIT_ORACLE_ID, "A", "battlefield", by_oid=True)

        # Give A 4 rad counters.
        plan = plan_counter_changes(engine, (CounterChange("player", "A", RAD_COUNTER, 4),))
        commit_counter_changes(engine, plan)
        self.assertEqual(player_counter_snapshot(engine.state.players["A"]).get(RAD_COUNTER, 0), 4)

        hand_before = len(engine.state.players["A"].zones["hand"])
        _resolve_med_kit_via_stack(session, med_kit, actor="A", mode="stimpak")
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)
        self.assertEqual(med_kit_chosen_modes(med_kit), ("stimpak",))
        self.assertEqual(med_kit_unchosen_modes(med_kit), ("fancy_lads_snack_cakes", "radaway"))

        _resolve_med_kit_via_stack(session, med_kit, actor="A", mode="fancy_lads_snack_cakes")
        food_tokens = [
            engine.state.cards[oid]
            for oid in engine.state.players["A"].zones["battlefield"]
            if engine.state.cards[oid].is_token and engine.state.cards[oid].printed_name == "Food"
        ]
        self.assertEqual(len(food_tokens), 1)
        self.assertEqual(med_kit_chosen_modes(med_kit), ("stimpak", "fancy_lads_snack_cakes"))

        # Blink simulation: incrementing zone_change_counter produces a new logical_object_id
        # (CR 400.7 / 700.2j), resetting all chosen modes.
        old_lid = med_kit.logical_object_id
        med_kit.zone_change_counter += 1
        self.assertNotEqual(med_kit.logical_object_id, old_lid)
        self.assertEqual(med_kit_chosen_modes(med_kit), ())
        self.assertEqual(med_kit_unchosen_modes(med_kit), MED_KIT_MODES)

        _resolve_med_kit_via_stack(session, med_kit, actor="A", mode="radaway", target_player="A")
        self.assertEqual(player_counter_snapshot(engine.state.players["A"]).get(RAD_COUNTER, 0), 0)
        self.assertEqual(med_kit.zone, "graveyard")

        # Privacy check: B cannot see A's hand card drawn by Stimpak.
        view_b = session.packet("pilot:B", full=True)
        self.assertIsInstance(view_b, dict)
        # B's packet should expose only public/own hand cards, never A's hand refs.
        a_hand_refs = {engine.state.cards[oid].ref for oid in engine.state.players["A"].zones["hand"]}
        self.assertFalse(any(ref in str(view_b.get("hand", ())) for ref in a_hand_refs))

    def test_med_kit_rejects_repeated_mode_and_exhausted_auto_continues(self) -> None:
        session, _ = _build_session(self.db, seed=1703)
        engine = session.engine
        med_kit = _add_card(engine, MED_KIT_ORACLE_ID, "A", "battlefield", by_oid=True)

        record_med_kit_mode(med_kit, "stimpak")
        record_med_kit_mode(med_kit, "fancy_lads_snack_cakes")
        record_med_kit_mode(med_kit, "radaway")
        self.assertEqual(med_kit_unchosen_modes(med_kit), ())

        hand_before = len(engine.state.players["A"].zones["hand"])
        _resolve_med_kit_via_stack(session, med_kit, actor="A", mode="stimpak")
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)
        self.assertEqual(med_kit.zone, "battlefield")

    def test_med_kit_radaway_can_target_opponent_and_food_token_is_usable(self) -> None:
        session, _ = _build_session(self.db, seed=1704)
        engine = session.engine
        med_kit = _add_card(engine, MED_KIT_ORACLE_ID, "A", "battlefield", by_oid=True)

        # Give opponent B 3 rad counters; A removes them with RadAway.
        plan = plan_counter_changes(engine, (CounterChange("player", "B", RAD_COUNTER, 3),))
        commit_counter_changes(engine, plan)
        _resolve_med_kit_via_stack(session, med_kit, actor="A", mode="radaway", target_player="B")
        self.assertEqual(player_counter_snapshot(engine.state.players["B"]).get(RAD_COUNTER, 0), 0)
        self.assertEqual(med_kit.zone, "graveyard")

        # Verify Fizzling when target player already left the game: Med Kit is NOT sacrificed (CR 608.2b).
        med_kit2 = _add_card(engine, MED_KIT_ORACLE_ID, "A", "battlefield", by_oid=True)
        engine.state.players["C"].in_game = False
        engine.state.eliminated_players.append("C")
        ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="activated_ability",
            controller="A",
            label=MED_KIT_NAME,
            source_object_id=med_kit2.object_id,
            visibility=list(engine.seats),
            context={"currently_resolving": True, "source_logical_object_id": med_kit2.logical_object_id},
        )
        engine.state.stack.append(item)
        res = execute_med_kit_resolve_intent(
            engine,
            MedKitResolveIntent(
                actor="A",
                stack_ref=ref,
                source_object_id=med_kit2.object_id,
                source_logical_object_id=med_kit2.logical_object_id,
                mode="radaway",
                target_player="C",
                reason=MED_KIT_NAME,
            ),
        )
        self.assertTrue(res.get("fizzled"))
        self.assertEqual(med_kit2.zone, "battlefield")


class P2Sb17NiptonLotteryEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Random control", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 40),
        ], [commander])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _lottery_game(self, seed):
        game = self.session(seed)
        card = self.add(game.engine, NIPTON_LOTTERY_NAME, zone="hand", ref="lottery-spell")
        self.assertEqual("8af798a9-2198-4f39-aa6d-5420a0f1203c", card.oracle_id)
        program, = game.engine.semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual("spell:front", program.ability_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertFalse(program.requires_arbiter)
        return game, card

    def _pay_lottery(self, game, card):
        payment = {"B": 1, "R": 1, "C": 2}
        scenario.prepare_checkpoint(self, game, card, mana=payment)
        offer = self.action(game, "A", card)
        command = {"action_id": offer["id"], "pay": "manual", "payment": payment}
        reject_unchanged(self, game, "pilot:B", command)
        reject_unchanged(self, game, "pilot:A", {**command, "payment": {"B": 1, "C": 2}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        item, = game.state.stack
        self.assertEqual(("spell", "A", card.object_id, card.oracle_id + ":spell:front"),
                         (item.kind, item.controller, item.card_object_id, item.semantic_key))
        self.assertFalse(item.targets)
        self.assertFalse(item.context.get("dynamic_effects"))
        self.assertEqual("stack", game.state.cards[card.object_id].zone)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertFalse(any(e.code == "permanent.random_choice" for e in game.state.events))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        reject_unchanged(self, game, "pilot:A", command)
        return item.ref

    def _assert_lottery_result(self, game, spell, stack_ref, eligible, indestructible=()):
        # CR 608.2c. One logged selection, then the complete uninterrupted
        # sequence. The expected set is the scenario's independent roster.
        self.assertFalse(game.state.stack)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        choices = [e for e in game.state.events if e.code == "permanent.random_choice"]
        if not eligible:
            self.assertEqual([], choices)
            return None
        choice, = choices
        self.assertEqual(("A", stack_ref), (choice.actor, choice.details["stack"]))
        ids = sorted(c.object_id for c in eligible)
        expected = random.Random(f"{game.state.config.seed}|{stack_ref}|p2-b2-02-nipton-lottery|A").choice(ids)
        winner = game.state.cards[expected]
        self.assertEqual(winner.ref, choice.details["object"])
        self.assertEqual(("battlefield", "A", False), (winner.zone, winner.controller, winner.tapped))
        self.assertIn("haste", game.engine._combat_keywords(winner), "missing lottery haste")
        for oid in set(ids) - {expected}:
            other = game.state.cards[oid]
            if oid in indestructible:
                self.assertEqual(("battlefield", other.owner), (other.zone, other.controller))
                self.assertTrue(other.tapped)
                self.assertNotIn("haste", game.engine._combat_keywords(other))
            else:
                self.assertEqual("graveyard", other.zone)
                self.assertIn(oid, game.state.players[other.owner].zones["graveyard"])
        return winner

    def test_lottery_registered_spell(self):
        from quorune.preflight import semantic_preflight
        from server.deck_readiness import programs_ready

        record = self.db.by_oracle_id(NIPTON_LOTTERY_ORACLE_ID)
        self.assertEqual(("{2}{B}{R}", "Sorcery"), (record.mana_cost, record.type_line))
        self.assertEqual(
            "Choose a creature at random. You gain control of that creature until end of turn. "
            "Untap it. It gains haste until end of turn. Then destroy all other creatures.",
            record.oracle_text,
        )
        self.assertCountEqual([
            "The creature chosen at random isn’t targeted, so a creature with shroud or an opponent’s "
            "creature with hexproof can be chosen this way.",
            "Players can’t take actions between the time the creature is randomly chosen and the time at "
            "which the rest of the effects occur.",
        ], [r.comment for r in self.db.rulings(record)])
        report = semantic_preflight(self.db, DeckDefinition("Random control", [DeckEntry(record.name)], []))
        row, = report["cards"]
        self.assertEqual((record.oracle_id, "fully_playable", True, []),
                         (row["oracle_id"], row["status"], row["source_hash_match"], row["unresolved"]))
        self.assertTrue(row["card_program_strict_capability_ready"])
        self.assertTrue(programs_ready(report), row)
        exercised = set()
        for index, (name, keyword) in enumerate((("Nimble Mongoose", "shroud"), ("Gladecover Scout", "hexproof"))):
            with self.subTest(oracle_id=record.oracle_id, recipient=keyword):
                game, card = self._lottery_game(17140 + index)
                enemy = self.add(game.engine, name, seat="B", ref="opposing-creature")
                enemy.tapped = True
                owner_identity = enemy.logical_object_id
                self.assertIn(keyword, game.engine._combat_keywords(enemy))
                private = self.add(game.engine, "Grizzly Bears", seat="C", zone="hand", ref="not-a-recipient")
                ref = self._pay_lottery(game, card)
                self.priority(game, "B")
                self.assertEqual(1, len(game.state.stack))
                self.assertFalse(any(e.code == "permanent.random_choice" for e in game.state.events))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                winner = self._assert_lottery_result(game, card, ref, [enemy])
                self.assertEqual((owner_identity, "B"), (winner.logical_object_id, winner.owner))
                for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                    packet = json.dumps(game.packet(principal, full=True))
                    self.assertIn(winner.ref, packet)
                    self.assertNotIn(private.ref, packet)
                self.attack(game, [(winner, "D")])
                self.assertIn(winner.object_id, game.state.combat.attackers)
                self.until(game, lambda s: s.state.active_player == "B")
                returned = game.state.cards[enemy.object_id]
                self.assertEqual((owner_identity, "B"), (returned.logical_object_id, returned.controller))
                self.assertNotIn("haste", game.engine._combat_keywords(returned))
                self.replay(game, load=True)
                exercised.add((card.oracle_id, keyword))
        self.assertEqual({(NIPTON_LOTTERY_ORACLE_ID, k) for k in ("hexproof", "shroud")}, exercised)

    def test_lottery_response_and_replay(self):
        exercised = set()
        for index, case in enumerate(("empty", "counter", "bounce", "pod")):
            with self.subTest(oracle_id=NIPTON_LOTTERY_ORACLE_ID, case=case):
                game, card = self._lottery_game(17150 + index)
                land = self.add(game.engine, "Plains", seat="B", ref="not-a-creature")
                phased = self.add(game.engine, "Hill Giant", seat="D", ref="phased-creature")
                phased.phased_out = True
                active, protected = [], set()
                if case != "empty":
                    active.append(self.add(game.engine, "Grizzly Bears", seat="C", ref="bear"))
                if case == "bounce":
                    departing = self.add(game.engine, "Hill Giant", seat="B", ref="pending-departure")
                if case == "pod":
                    active.append(self.add(game.engine, "Hill Giant", seat="A", ref="giant"))
                    for seat in ("B", "D"):
                        myr = self.add(game.engine, "Darksteel Myr", seat=seat, ref="steel-" + seat)
                        protected.add(myr.object_id)
                        active.append(myr)
                for subject in active:
                    subject.tapped = True
                if case in ("counter", "bounce"):
                    spell = "Counterspell" if case == "counter" else "Unsummon"
                    reply = self.add(game.engine, spell, seat="B", zone="hand", ref="response")
                    game.state.players["B"].mana_pool.update(U=2 if case == "counter" else 1)
                ref = self._pay_lottery(game, card)
                if case in ("counter", "bounce"):
                    target = ref if case == "counter" else departing.ref
                    self.cast_for(game, "B", reply, [target])
                    self.assertEqual(2, len(game.state.stack))
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[reply.object_id].zone)
                    self.assertFalse(any(e.code == "permanent.random_choice" for e in game.state.events))
                if case == "counter":
                    self.assertFalse(game.state.stack)
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                    untouched = game.state.cards[active[0].object_id]
                    self.assertEqual(("battlefield", "C", True), (untouched.zone, untouched.controller, untouched.tapped))
                else:
                    if case == "bounce":
                        self.assertEqual("hand", game.state.cards[departing.object_id].zone)
                    self.assertEqual([ref], [item.ref for item in game.state.stack])
                    resumed = self.replay(game, load=True)
                    for branch in (game, resumed):
                        self.resolve_top(branch)
                        self._assert_lottery_result(branch, card, ref, active, protected)
                    self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(resumed.state))
                self.assertTrue(game.state.cards[phased.object_id].phased_out)
                self.assertEqual("battlefield", game.state.cards[phased.object_id].zone)
                self.assertEqual(("battlefield", "B"), (game.state.cards[land.object_id].zone,
                                                        game.state.cards[land.object_id].controller))
                self.replay(game, load=True)
                exercised.add((card.oracle_id, case))
        self.assertEqual({(NIPTON_LOTTERY_ORACLE_ID, k) for k in ("empty", "counter", "bounce", "pod")}, exercised)

    def _lottery_admission(self):
        from common import register_current_fixture_programs
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.program_generation import _is_closed_effect_program
        from quorune.oracle_ir import register_generated_programs
        from quorune.preflight import _card_source_hashes
        from quorune.semantics import SemanticRegistry

        card = self.db.by_oracle_id(NIPTON_LOTTERY_ORACLE_ID)
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        raw = SemanticRegistry()
        register_generated_programs(self.db, raw, (card,), **options)
        provisional, = raw.programs_for_oracle(card.oracle_id)
        self.assertEqual(("provisional", True), (provisional.trust_level, provisional.requires_arbiter))
        self.assertTrue(_is_closed_effect_program(provisional))
        registry = SemanticRegistry()
        result = register_current_fixture_programs(self.db, registry, (card,), capability_registry=self.registry)
        self.assertEqual(1, result["exact_effect_programs_promoted"])
        current, = registry.programs_for_oracle(card.oracle_id)
        self.assertTrue(_is_closed_effect_program(current))
        self.assertEqual(("trusted", False, "resolve", "stack", "graveyard"),
                         (current.trust_level, current.requires_arbiter, current.event, current.active_zone,
                          current.destination))
        self.assertEqual(card.oracle_id + ":spell:front", current.key)
        self.assertEqual(NIPTON_LOTTERY_TEMPLATE_ID, current.provenance["template_id"])
        self.assertEqual({"line": 1, "start": 0, "end": len(card.oracle_text)}, current.provenance["source_span"])
        self.assertEqual(_card_source_hashes(self.db, card), (
            current.provenance["source_oracle_hash"], current.provenance["source_rulings_hash"],
        ))
        self.assertEqual([{"op": NIPTON_LOTTERY_OP, "p2_b2_02_version": 1}], current.effects)
        self.assertIs(type(current.effects[0]["p2_b2_02_version"]), int)
        self.assertIsNone(current.target_schema)
        self.assertFalse(current.handlers)
        for registered, ready in ((raw, False), (registry, True), (registry, True)):
            card_program = compile_best_available_card_program(self.db, card, semantic_registry=registered, **options)
            self.assertEqual(["spell:front"], [entry.ability_id for entry in card_program.abilities])
            report = bind_card_program_runtime(
                card_program, capability_registry=self.registry, profile="commander_review",
            )
            self.assertEqual(ready, report["strict_capability_ready"], report)
        return current, registry

    def _lottery_dependency_controls(self, program, bind):
        from capability_registry_support import registry_without_cap_transitive
        from quorune.compiler.program_generation import _is_closed_effect_program

        expected = {
            "spell.random.nipton_lottery_steal_untap_haste_wipe", "permanent.destroy.effect",
            "permanent.untap.effect", "continuous.resolution.fixed_characteristics_until_end_of_turn",
        }
        self.assertEqual(expected, set(program.capability_dependencies))
        proof = bind(program)
        self.assertTrue(proof["strict"], proof["blockers"])
        self.assertTrue(expected <= set(proof["required_registered_capabilities"]))
        handler, = proof["semantic_handlers"]
        self.assertEqual(("p2.b2_02.nipton-lottery.v1", 1, NIPTON_LOTTERY_OP),
                         (handler["handler_id"], handler["schema_version"], handler["operation"]))
        self.assertFalse(proof["unregistered_legacy_operations"])
        card = self.db.by_oracle_id(program.oracle_id)
        for key in sorted(expected):
            with self.subTest(dependency=key):
                deps = [v for v in program.capability_dependencies if v != key]
                reduced = replace(program, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                self.assertFalse(_is_closed_effect_program(reduced))
                self.assertFalse(bind(reduced)["strict"])
                # Removing a shared supplier would invalidate unrelated aggregates
                # before the compiler can observe that the supplier is unavailable.
                if key in {"permanent.destroy.effect", "permanent.untap.effect"}:
                    raw = read_capability_registry_document(_REGISTRY_PATH)
                    row = next(r for r in raw["capabilities"] if r["id"] == key)
                    self.assertEqual("trusted", row["status"])
                    row.update(status="blocked", blockers=["Withheld in dependency test"])
                    withheld = CapabilityRegistry(raw)
                    withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
                    reasons = {f"status:{key}:blocked", f"capability:status:{key}:blocked"}
                else:
                    withheld = registry_without_cap_transitive(_REGISTRY_PATH, key)
                    reasons = {"capability:missing:" + key}
                ir = compile_oracle_card(card, capability_registry=withheld, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertTrue(reasons.intersection(blockers), blockers)
                self.assertNotIn("evidence_index:unverified", blockers)
                self.assertFalse(bind(program, withheld)["strict"])
        self.assertEqual(proof, bind(program))

        # Omit the registered operation itself. Hiding a descriptor alone
        # leaves a broken inventory and would fail during fingerprinting.
        owner = default_semantic_handler_registry()
        others = [entry for entry in owner._inventory_handlers() if entry.operation != NIPTON_LOTTERY_OP]
        for fault, replacement in (
            ("absent", ()),
            ("identity", (replace(NiptonLotteryHandler(), handler_id="invalid.other.v1"),)),
            ("version", (replace(NiptonLotteryHandler(), schema_version=2),)),
        ):
            changed = type(owner)((*others, *replacement)).freeze()
            self.assertNotEqual(owner.fingerprint, changed.fingerprint)
            with (
                self.subTest(runtime=fault),
                patch("quorune.semantic_runtime.default_semantic_handler_registry", return_value=changed),
                patch("quorune.card_programs.binding.default_semantic_handler_registry", return_value=changed),
            ):
                self.assertFalse(_is_closed_effect_program(program))
                denied = bind(program)
                self.assertFalse(denied["strict"])
                self.assertTrue(any(b.startswith("runtime_direct_resolution:invalid:") for b in denied["blockers"]))
            self.assertTrue(_is_closed_effect_program(program))
            self.assertEqual(proof, bind(program))

    def _lottery_live_mutations(self):
        from quorune import continuous_effect_state, destruction
        from quorune.continuous_effect_model import Layer

        create = continuous_effect_state.create_resolution_continuous_effect
        destroy = destruction.destroy_permanent_refs
        for case in ("omit-haste", "destroy-selected", "restored"):
            with self.subTest(outcome=case):
                game, card = self._lottery_game(17159)
                active = [self.add(game.engine, "Grizzly Bears", seat=seat, ref="body-" + seat) for seat in "BC"]
                refs_before = {c.ref: c.object_id for c in active}
                ref = self._pay_lottery(game, card)
                seen = []

                def no_haste(host, **fields):
                    if fields["layer"] == Layer.ABILITY:
                        seen.append(case)
                        return None
                    return create(host, **fields)

                def include_winner(host, refs, **fields):
                    selected, = [e.details["object"] for e in host.state.events if e.code == "permanent.random_choice"]
                    self.assertNotIn(selected, refs)
                    seen.append(case)
                    return destroy(host, [*refs, selected], **fields)

                if case == "restored":
                    self.resolve_top(game)
                    self._assert_lottery_result(game, card, ref, active)
                    self.replay(game, load=True)
                else:
                    mutation = (patch.object(continuous_effect_state, "create_resolution_continuous_effect", no_haste)
                                if case == "omit-haste" else
                                patch.object(destruction, "destroy_permanent_refs", include_winner))
                    with mutation:
                        self.resolve_top(game)
                    self.assertEqual([case], seen)
                    self.assertFalse(game.state.stack)
                    winner, = [e.details["object"] for e in game.state.events if e.code == "permanent.random_choice"]
                    chosen = game.state.cards[refs_before[winner]]
                    if case == "omit-haste":
                        self.assertEqual("A", chosen.controller)
                        self.assertNotIn("haste", game.engine._combat_keywords(chosen))
                    else:
                        self.assertEqual("graveyard", chosen.zone)
                    with self.assertRaises(AssertionError):
                        self._assert_lottery_result(game, card, ref, active)

    def test_lottery_scope_and_withdrawal(self):
        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.compiler.program_generation import _is_closed_effect_program
        from quorune.preflight import card_semantic_status

        program, registered = self._lottery_admission()

        def bind(candidate, registry=self.registry):
            return bind_semantic_program_runtime(candidate, capability_registry=registry, profile="commander_review")

        self._lottery_dependency_controls(program, bind)
        effect, = program.effects
        for name, fields in (
            ("bool", {"effects": [{**effect, "p2_b2_02_version": True}]}),
            ("float", {"effects": [{**effect, "p2_b2_02_version": 1.0}]}),
            ("version", {"effects": [{**effect, "p2_b2_02_version": 2}]}),
            ("player", {"effects": [{**effect, "player": "D"}]}),
            ("continuation", {"effects": [{**effect, "then": [effect]}]}),
            ("second", {"effects": [effect, effect]}),
            ("target", {"target_schema": {"count": 1, "zones": ["battlefield"]}}),
            ("owner", {"provenance": {**program.provenance, "template_id": MED_KIT_TEMPLATE_ID}}),
            ("zone", {"active_zone": "battlefield"}),
            ("event", {"event": "cast"}),
        ):
            with self.subTest(mutation=name):
                mutant = replace(program, **fields)
                self.assertFalse(_is_closed_effect_program(mutant))
                self.assertFalse(bind(mutant)["strict"])
        card = self.db.by_oracle_id(program.oracle_id)
        for text in (card.oracle_text.replace("at random", "of your choice"),
                     card.oracle_text.replace("all other creatures", "all creatures"),
                     card.oracle_text + "\nDraw a card."):
            altered = replace(card, oracle_text=text)
            ir = compile_oracle_card(altered, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotIn(NIPTON_LOTTERY_TEMPLATE_ID, [n.template_id for f in ir.faces for n in f.nodes])
        registered.put(replace(program, provenance={**program.provenance, "source_rulings_hash": "0" * 64}))
        self.assertIn("semantic_source_hash_drift", card_semantic_status(card, registered, db=self.db)["unresolved"])
        registered.put(program)
        self.assertEqual("fully_playable", card_semantic_status(card, registered, db=self.db)["status"])
        self.assertTrue(bind(program)["strict"])
        self._lottery_live_mutations()

    def _cast_nipton_via_stack(self, session: CommanderSession, actor: str = "A") -> None:
        engine = session.engine
        spell_card = _add_card(engine, NIPTON_LOTTERY_ORACLE_ID, actor, "stack", by_oid=True)
        ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="spell",
            controller=actor,
            label=NIPTON_LOTTERY_NAME,
            card_object_id=spell_card.object_id,
            visibility=list(engine.seats),
            context={"dynamic_effects": [{"op": NIPTON_LOTTERY_OP, "p2_b2_02_version": 1}]},
        )
        engine.state.stack.append(item)
        _pass_all_priority(session)

    def test_nipton_lottery_steals_untaps_grants_haste_and_destroys_others(self) -> None:
        session, _ = _build_session(self.db, seed=1710)
        engine = session.engine
        c_a = _add_card(engine, "Grizzly Bears", "A", "battlefield")
        c_b = _add_card(engine, "Hill Giant", "B", "battlefield")
        c_b.tapped = True
        c_c = _add_card(engine, "Llanowar Elves", "C", "battlefield")

        self._cast_nipton_via_stack(session, "A")
        survivors = [c for c in (c_a, c_b, c_c) if c.zone == "battlefield"]
        destroyed = [c for c in (c_a, c_b, c_c) if c.zone == "graveyard"]
        self.assertEqual(len(survivors), 1)
        self.assertEqual(len(destroyed), 2)
        winner = survivors[0]
        self.assertEqual(winner.controller, "A")
        self.assertFalse(winner.tapped)
        keywords = {str(k).casefold() for k in engine._combat_keywords(winner)}
        self.assertIn("haste", keywords)

    def test_nipton_lottery_empty_board_and_indestructible_survivor(self) -> None:
        # Empty battlefield is a clean no-op.
        s1, _ = _build_session(self.db, seed=1711)
        self._cast_nipton_via_stack(s1, "A")
        self.assertEqual(len(s1.engine.state.stack), 0)

        # Indestructible creature survives even when NOT chosen.
        s2, _ = _build_session(self.db, seed=1712)
        indestructible = _add_card(s2.engine, "Darksteel Myr", "B", "battlefield")
        other = _add_card(s2.engine, "Grizzly Bears", "C", "battlefield")
        self._cast_nipton_via_stack(s2, "A")
        self.assertEqual(indestructible.zone, "battlefield")
        self.assertIn(other.zone, ("battlefield", "graveyard"))

    def test_nipton_lottery_picks_hexproof_shroud_and_expires_at_eot(self) -> None:
        session, _ = _build_session(self.db, seed=1713)
        engine = session.engine
        # Only creature on board has shroud — must still be chosen (untargeted!).
        mongoose = _add_card(engine, "Nimble Mongoose", "B", "battlefield")
        mongoose.tapped = True
        self._cast_nipton_via_stack(session, "A")
        self.assertEqual(mongoose.zone, "battlefield")
        self.assertEqual(mongoose.controller, "A")
        self.assertFalse(mongoose.tapped)
        self.assertIn("haste", {str(k).casefold() for k in engine._combat_keywords(mongoose)})

    def test_nipton_lottery_deterministic_replay(self) -> None:
        base_session, _ = _build_session(self.db, seed=1714)
        base_engine = base_session.engine
        _add_card(base_engine, "Grizzly Bears", "A", "battlefield")
        _add_card(base_engine, "Hill Giant", "B", "battlefield")
        _add_card(base_engine, "Llanowar Elves", "C", "battlefield")
        deck = DeckDefinition(
            "P2 SB17 Test",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
            ["Isamaru, Hound of Konda"],
        )
        base_decks = {"A": deck, "B": deck, "C": deck, "D": deck}
        base_sem = base_engine.semantics
        base_trusted = base_engine.semantic_program_is_current_trusted

        hashes: list[str] = []
        chosen_refs: list[list[str]] = []
        for _ in range(2):
            state_copy = copy.deepcopy(base_engine.state)
            eng = CommanderEngine(self.db, state_copy, base_sem)
            eng.semantic_program_is_current_trusted = base_trusted  # type: ignore[method-assign]
            eng._p2_sb17_seq = getattr(base_engine, "_p2_sb17_seq", 0)  # type: ignore[attr-defined]
            sess = CommanderSession._from_opening(self.db, base_decks, eng)
            self._cast_nipton_via_stack(sess, "A")
            hashes.append(authoritative_state_hash(sess.engine.state))
            chosen_refs.append(
                sorted(
                    c.ref
                    for c in sess.engine.state.cards.values()
                    if c.zone == "battlefield" and c.printed_name in {"Grizzly Bears", "Hill Giant", "Llanowar Elves"}
                )
            )
        self.assertEqual(chosen_refs[0], chosen_refs[1])
        self.assertEqual(len(chosen_refs[0]), 1)
        self.assertEqual(hashes[0], hashes[1])


class P2Sb17ThreeDogEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _setup_three_dog_combat(
        self,
        session: CommanderSession,
        *,
        attackers: list[CardInstance],
        defending: str = "B",
    ) -> None:
        engine = session.engine
        from quorune.combat_relationship_state import AttackDeclarationAssignment, commit_attack_declaration
        from quorune.model import CombatState

        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        if engine.state.combat is None:
            engine.state.combat = CombatState()
        assignments = tuple(
            AttackDeclarationAssignment(
                attacker_object_id=c.object_id,
                target=defending,
                target_kind="player",
                defending_player=defending,
            )
            for c in attackers
        )
        commit_attack_declaration(
            engine.state.combat,
            engine.state.cards,
            controller="A",
            assignments=assignments,
        )

    def _attach_aura(self, engine: CommanderEngine, aura_name: str, controller: str, target: CardInstance) -> CardInstance:
        from quorune.attachments import attach_objects

        aura = _add_card(engine, aura_name, controller, "battlefield")
        attach_objects(
            engine.state.cards,
            aura,
            target,
            source_timestamp=engine._next_zone_timestamp(),
            players=engine.state.players,
        )
        return aura

    def _push_three_dog_trigger(self, session: CommanderSession, three_dog: CardInstance) -> None:
        engine = session.engine
        ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller=three_dog.controller,
            label=THREE_DOG_NAME,
            source_object_id=three_dog.object_id,
            visibility=list(engine.seats),
            context={
                "event": "player.attacks",
                "player": three_dog.controller,
                "source_logical_object_id": three_dog.logical_object_id,
                "dynamic_effects": [{"op": THREE_DOG_ATTACK_OP, "p2_b2_02_version": 1}],
            },
        )
        engine.state.stack.append(item)

    def test_three_dog_pays_two_sacrifices_aura_and_copies_to_other_attackers(self) -> None:
        session, _ = _build_session(self.db, seed=1720)
        engine = session.engine
        three_dog = _add_card(engine, THREE_DOG_ORACLE_ID, "A", "battlefield", by_oid=True)
        attacker_1 = _add_card(engine, "Grizzly Bears", "A", "battlefield")
        attacker_2 = _add_card(engine, "Hill Giant", "A", "battlefield")
        non_attacker = _add_card(engine, "Llanowar Elves", "A", "battlefield")
        aura = self._attach_aura(engine, "Holy Strength", "A", three_dog)

        # Provide {2} mana in A's mana pool.
        engine.state.players["A"].mana_pool["C"] = engine.state.players["A"].mana_pool.get("C", 0) + 2
        self._setup_three_dog_combat(session, attackers=[three_dog, attacker_1, attacker_2])
        self._push_three_dog_trigger(session, three_dog)
        _pass_all_priority(session)

        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        res = session.act("pilot:A", {"action_id": "choose", "cards": [aura.ref]})
        self.assertTrue(res.ok, msg=str(res.summary))
        # Original Aura was sacrificed, {2} mana was paid, reflexive trigger resolves.
        self.assertEqual(aura.zone, "graveyard")
        self.assertEqual(engine.state.players["A"].mana_pool.get("C", 0), 0)
        _pass_all_priority(session)

        aura_tokens = [
            engine.state.cards[oid]
            for oid in engine.state.players["A"].zones["battlefield"]
            if engine.state.cards[oid].is_token and engine.state.cards[oid].printed_name == "Holy Strength"
        ]
        attached_ids = {tok.attached_to for tok in aura_tokens}
        self.assertEqual(attached_ids, {attacker_1.object_id, attacker_2.object_id})
        self.assertNotIn(three_dog.object_id, attached_ids)
        self.assertNotIn(non_attacker.object_id, attached_ids)

    def test_three_dog_decline_opponent_aura_and_no_mana(self) -> None:
        # 1. Opponent's Aura attached to Three Dog cannot be sacrificed -> auto-continues.
        s1, _ = _build_session(self.db, seed=1721)
        td1 = _add_card(s1.engine, THREE_DOG_ORACLE_ID, "A", "battlefield", by_oid=True)
        atk1 = _add_card(s1.engine, "Grizzly Bears", "A", "battlefield")
        opp_aura = self._attach_aura(s1.engine, "Pacifism", "B", td1)
        s1.engine.state.players["A"].mana_pool["C"] = 2
        self._setup_three_dog_combat(s1, attackers=[td1, atk1])
        self._push_three_dog_trigger(s1, td1)
        _pass_all_priority(s1)
        self.assertEqual(opp_aura.zone, "battlefield")

        # 2. Controlled Aura, but cannot pay {2} -> auto-continues.
        s2, _ = _build_session(self.db, seed=1722)
        td2 = _add_card(s2.engine, THREE_DOG_ORACLE_ID, "A", "battlefield", by_oid=True)
        atk2 = _add_card(s2.engine, "Grizzly Bears", "A", "battlefield")
        own_aura = self._attach_aura(s2.engine, "Holy Strength", "A", td2)
        self._setup_three_dog_combat(s2, attackers=[td2, atk2])
        self._push_three_dog_trigger(s2, td2)
        _pass_all_priority(s2)
        self.assertEqual(own_aura.zone, "battlefield")

        # 3. Decline optional choice -> no mana paid, Aura remains.
        s3, _ = _build_session(self.db, seed=1723)
        td3 = _add_card(s3.engine, THREE_DOG_ORACLE_ID, "A", "battlefield", by_oid=True)
        atk3 = _add_card(s3.engine, "Grizzly Bears", "A", "battlefield")
        own_aura3 = self._attach_aura(s3.engine, "Holy Strength", "A", td3)
        s3.engine.state.players["A"].mana_pool["C"] = 2
        self._setup_three_dog_combat(s3, attackers=[td3, atk3])
        self._push_three_dog_trigger(s3, td3)
        _pass_all_priority(s3)
        res = s3.act("pilot:A", {"action_id": "choose", "cards": []})
        self.assertTrue(res.ok, msg=str(res.summary))
        _pass_all_priority(s3)
        self.assertEqual(own_aura3.zone, "battlefield")
        # Declining does not pay {2} mana (note: unspent pool mana may drain on automatic CR 500.4 step advance).
        self.assertFalse(any(e.code == "mana.pay" for e in s3.engine.state.events))
        self.assertEqual(
            [
                oid
                for oid in s3.engine.state.players["A"].zones["battlefield"]
                if s3.engine.state.cards[oid].is_token and s3.engine.state.cards[oid].printed_name == "Holy Strength"
            ],
            [],
        )

    def test_three_dog_allows_shroud_and_skips_protection_from_color(self) -> None:
        session, _ = _build_session(self.db, seed=1724)
        engine = session.engine
        three_dog = _add_card(engine, THREE_DOG_ORACLE_ID, "A", "battlefield", by_oid=True)
        shroud_atk = _add_card(engine, "Nimble Mongoose", "A", "battlefield")
        prot_white_atk = _add_card(engine, "Black Knight", "A", "battlefield")
        aura = self._attach_aura(engine, "Holy Strength", "A", three_dog)

        engine.state.players["A"].mana_pool["C"] = 2
        self._setup_three_dog_combat(session, attackers=[three_dog, shroud_atk, prot_white_atk])
        self._push_three_dog_trigger(session, three_dog)
        _pass_all_priority(session)
        res = session.act("pilot:A", {"action_id": "choose", "cards": [aura.ref]})
        self.assertTrue(res.ok, msg=str(res.summary))
        _pass_all_priority(session)

        aura_tokens = [
            engine.state.cards[oid]
            for oid in engine.state.players["A"].zones["battlefield"]
            if engine.state.cards[oid].is_token and engine.state.cards[oid].printed_name == "Holy Strength"
        ]
        attached_ids = {tok.attached_to for tok in aura_tokens}
        # Shroud DOES receive the copy (non-targeting); protection from white does NOT (CR 303.4g).
        self.assertIn(shroud_atk.object_id, attached_ids)
        self.assertNotIn(prot_white_atk.object_id, attached_ids)
        self.assertEqual(len(shroud_atk.attachments), 1)
        self.assertEqual(len(prot_white_atk.attachments), 0)
        self.assertEqual(aura.zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
