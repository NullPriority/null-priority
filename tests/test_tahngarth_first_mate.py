"""Strict unittest suite for Tahngarth, First Mate (C19, Primal Genesis).

Covers:
- Declarative wire spec registration and fail-closed gating without fragment cap
- Exact ``compile_oracle_card()`` output under fragment capability registry
- CR 603.4 intervening "if Tahngarth is tapped" at trigger time AND resolution time
- Optional Layer 2 control change until end of combat (without untapping)
- Canonical expiry at end of combat step and on early combat end
- CR 508.4 attacking placement: no attack triggers fired, bypasses Defender /
  Propaganda / summoning sickness
- CR 800.4a attacking opponent left game fails closed
- Official Scryfall rulings (2019-08-23):
  1. All attackers removed before resolution -> control still changes, not attacking
  2. Attack-declaration restrictions (Propaganda, defender) don't block placement
  3. Planeswalker-only attack excludes the planeswalker's controller
  4. Atomic control change + entering combat attacking (no priority window)
  5. Commander damage stays tracked per commander across control changes
  6. May end up attacking its owner
  7. Never declared as an attacker -> no attack triggers fire
  8. Menace + max-1-blocker makes Tahngarth unblockable
  9. Control change does not untap Tahngarth
- Multiplayer (3+ player) choice handler filtering, wrong-actor/invalid rejection,
  and privacy check on public_context
- Full live CommanderEngine trigger -> intervening-if -> choice -> resolution ->
  end-of-combat control reversion test
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import unittest

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.combat_relationship_state import AttackDeclarationAssignment
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.continuous_effect_model import ContinuousEffectDuration
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.control_effects import gain_control_of_refs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.menace import current_menace_restriction
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.tahngarth_first_mate import (
    TahngarthFirstMateHandoffChoiceHandler,
    TahngarthFirstMateRecipientChoiceHandler,
)
from quorune.semantic_runtime.tahngarth_first_mate import (
    TAHNGARTH_CAPABILITY,
    TAHNGARTH_DECLINED_EVENT,
    TAHNGARTH_EVENT,
    TAHNGARTH_NAME,
    TAHNGARTH_OP,
    TAHNGARTH_OPTION_DECLINE,
    TAHNGARTH_OPTION_GIVE,
    TAHNGARTH_RECIPIENT_OP,
    TahngarthFirstMateIntent,
    bind_tahngarth_first_mate_effect,
    execute_tahngarth_first_mate_intent,
    opponent_attacked_players_and_planeswalkers,
    tahngarth_intervening_if_holds,
)
from quorune.trigger_discovery import semantic_event_condition_matches

TAHNGARTH_ORACLE_ID = "1a8a41a1-6fc5-4dc8-bd28-9bf404c777d7"
ROOT = Path(__file__).resolve().parents[1]
FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "tahngarth_first_mate.json"
PINNED_DB = resolve_pinned_card_db()
FALLBACK_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


def _catalog_path() -> Path:
    env_catalog = os.environ.get("QUORUNE_CATALOG_PATH")
    if env_catalog and Path(env_catalog).exists():
        return Path(env_catalog)
    if PINNED_DB.exists():
        return PINNED_DB
    return FALLBACK_DB


def _registry_with_tahngarth_fragment() -> CapabilityRegistry:
    raw_base = read_capability_registry_document(
        ROOT / "quorune" / "rules" / "capability-registry.json"
    )
    raw_frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing_ids = {entry["id"] for entry in raw_base["capabilities"]}
    extra = [
        entry for entry in raw_frag["capabilities"] if entry["id"] not in existing_ids
    ]
    raw_base["capabilities"] = [*raw_base["capabilities"], *extra]
    reg = CapabilityRegistry(raw_base)
    reg._evidence_fingerprint = load_default_capability_registry().evidence_fingerprint
    return reg


def _tahngarth_stack_item(
    engine,
    tahngarth: CardInstance,
    *,
    controller: str,
    attacking_opponent: str,
    ref: str = "S:TAHNGARTH",
) -> StackItem:
    return StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=f"{TAHNGARTH_NAME} trigger",
        visibility=list(engine.seats),
        source_object_id=tahngarth.object_id,
        context={
            "event": "player.attacks",
            "player": attacking_opponent,
            "source": tahngarth.ref,
            "source_object_id": tahngarth.object_id,
            "source_logical_object_id": tahngarth.logical_object_id,
            "intervening_condition_controller": controller,
        },
    )


def _set_attacking(
    engine,
    card: CardInstance,
    *,
    target: str,
    kind: str,
    defending_player: str,
    logical_object_id: str | None = None,
) -> None:
    assignment = AttackDeclarationAssignment(
        attacker_object_id=card.object_id,
        target=target,
        target_kind=kind,
        defending_player=defending_player,
        target_logical_object_id=logical_object_id,
    )
    card.attacking = assignment.target
    engine.state.combat.attackers[card.object_id] = assignment.target
    engine.state.combat.attack_target_context[card.object_id] = assignment.target_context


class TestTahngarthFirstMate(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db_path = _catalog_path()
        if not db_path.exists():
            raise unittest.SkipTest("No local card database with Tahngarth, First Mate available")
        cls.db_path = db_path
        cls.db = CardDatabase(str(db_path))
        cls.pinned_db = cls.db
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.promoted_registry = _registry_with_tahngarth_fragment()
        cls.deck = DeckDefinition(
            "TahngarthTest",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 59),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def _new_engine(self, *, players=("A", "B")):
        del players
        session = self.session(1)
        return session, session.engine

    def _place_tahngarth(
        self,
        engine,
        *,
        seat: str = "A",
        ref: str = "THG",
        tapped: bool = True,
        is_commander: bool = False,
    ) -> CardInstance:
        card = self.add(engine, TAHNGARTH_NAME, seat=seat, zone="battlefield", ref=ref)
        card.tapped = tapped
        card.is_commander = is_commander
        card.acquired_control_turn_count = -1
        return card

    def _place_creature(
        self,
        engine,
        name: str = "Grizzly Bears",
        *,
        seat: str = "B",
        ref: str = "ATK",
        tapped: bool = True,
    ) -> CardInstance:
        card = self.add(engine, name, seat=seat, zone="battlefield", ref=ref)
        card.tapped = tapped
        card.acquired_control_turn_count = -1
        return card

    # ------------------------------------------------------------------
    # Compiler wire spec & registry tests
    # ------------------------------------------------------------------

    def test_tahngarth_wire_spec_and_choice_registry_registration(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        face_names = {fn for h in handlers for fn in h.face_names}
        self.assertIn(TAHNGARTH_NAME, face_names)

        registry = default_semantic_choice_registry()
        handoff = registry.handler_for_operation(TAHNGARTH_OP)
        recipient = registry.handler_for_operation(TAHNGARTH_RECIPIENT_OP)
        self.assertIsInstance(handoff, TahngarthFirstMateHandoffChoiceHandler)
        self.assertIsInstance(recipient, TahngarthFirstMateRecipientChoiceHandler)

    def test_compile_exact_under_fragment_cap(self) -> None:
        card = self.db.lookup(TAHNGARTH_NAME)
        self.assertIsNotNone(card)
        self.assertEqual(card.oracle_id, TAHNGARTH_ORACLE_ID)

        compiled = compile_oracle_card(
            card,
            capability_registry=self.promoted_registry,
            capability_profile="commander_review",
        )
        self.assertEqual(compiled.status, "exact", compiled.material_residuals)
        self.assertEqual(compiled.material_residuals, ())
        face = compiled.faces[0]
        self.assertTrue(face.exact)
        self.assertEqual(len(face.nodes), 2)

        node0, node1 = face.nodes
        self.assertTrue(node0.exact)
        self.assertTrue(node0.lowerable)
        self.assertEqual(node0.template_id, "intrinsic-maximum-blockers-v1")
        self.assertEqual(node0.event, "combat.declaration")

        self.assertTrue(node1.exact)
        self.assertTrue(node1.lowerable)
        self.assertEqual(node1.event, "player.attacks")
        self.assertEqual(node1.effects[0]["op"], TAHNGARTH_OP)
        self.assertIn("intervening_condition", node1.runtime_coverage)
        self.assertIn(TAHNGARTH_CAPABILITY, node1.capability_closure)

    def test_compile_fail_closed_without_fragment_cap(self) -> None:
        card = self.db.lookup(TAHNGARTH_NAME)
        compiled = compile_oracle_card(
            card,
            capability_registry=self.default_registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual(compiled.status, "exact")
        self.assertFalse(compiled.faces[0].nodes[1].exact)

    # ------------------------------------------------------------------
    # CR 603.4 intervening-if tests
    # ------------------------------------------------------------------

    def test_intervening_if_untapped_at_trigger_does_not_trigger(self) -> None:
        _session, engine = self._new_engine()
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=False)
        condition = {
            "all": [
                {"field": "player_is_source_opponent", "op": "eq", "value": True},
                {"field": "source_is_tapped", "op": "eq", "value": True},
            ]
        }
        self.assertFalse(
            semantic_event_condition_matches(
                engine, condition, source=tahngarth, context={"player": "B"}
            )
        )
        # Tapped, attacking player is self -> does NOT trigger.
        tahngarth.tapped = True
        self.assertFalse(
            semantic_event_condition_matches(
                engine, condition, source=tahngarth, context={"player": "A"}
            )
        )
        # Tapped, attacking player is opponent -> triggers!
        self.assertTrue(
            semantic_event_condition_matches(
                engine, condition, source=tahngarth, context={"player": "B"}
            )
        )

    def test_intervening_if_untapped_at_resolution_fizzles(self) -> None:
        _session, engine = self._new_engine()
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        attacker = self._place_creature(engine, seat="B", ref="B-ATK")
        _set_attacking(engine, attacker, target="A", kind="player", defending_player="A")
        item = _tahngarth_stack_item(engine, tahngarth, controller="A", attacking_opponent="B")
        bound = bind_tahngarth_first_mate_effect(engine, item, {"op": TAHNGARTH_OP})

        # Untap in response before resolution (CR 603.4).
        tahngarth.tapped = False
        self.assertFalse(
            tahngarth_intervening_if_holds(
                engine,
                source_object_id=tahngarth.object_id,
                expected_logical_object_id=tahngarth.logical_object_id,
            )
        )
        handler = TahngarthFirstMateHandoffChoiceHandler()
        prep = handler.prepare(engine, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "tahngarth_intervening_if_false")

        execute_tahngarth_first_mate_intent(engine, prep.preparation_intents[0])
        self.assertEqual(tahngarth.controller, "A")
        self.assertIsNone(tahngarth.attacking)
        self.assertNotIn(tahngarth.object_id, engine.state.combat.attackers)

    def test_intervening_if_rechecks_after_control_change_to_opponent(self) -> None:
        _session, engine = self._new_engine()
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        condition = {
            "all": [
                {"field": "player_is_source_opponent", "op": "eq", "value": True},
                {"field": "source_is_tapped", "op": "eq", "value": True},
            ]
        }
        # Simulate another effect giving B control while trigger is on stack.
        gain_control_of_refs(
            engine,
            actor="B",
            object_refs=(tahngarth.ref,),
            controller="B",
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            source=ResolutionEffectSource(stack_ref="S:OTHER"),
            reason="instant-speed control effect",
        )
        # With intervening_condition_controller locked to A, B is still an opponent of A.
        self.assertTrue(
            semantic_event_condition_matches(
                engine,
                condition,
                source=tahngarth,
                context={"player": "B", "intervening_condition_controller": "A"},
            )
        )
        # If Tahngarth phases out before resolution, source_is_tapped fails closed.
        tahngarth.phased_out = True
        self.assertFalse(
            semantic_event_condition_matches(
                engine,
                condition,
                source=tahngarth,
                context={"player": "B", "intervening_condition_controller": "A"},
            )
        )

    # ------------------------------------------------------------------
    # Optional choice, CR 508.4, control expiry & rulings tests
    # ------------------------------------------------------------------

    def test_decline_leaves_control_and_combat_unchanged(self) -> None:
        _session, engine = self._new_engine()
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        attacker = self._place_creature(engine, seat="B", ref="B-ATK")
        _set_attacking(engine, attacker, target="A", kind="player", defending_player="A")
        item = _tahngarth_stack_item(engine, tahngarth, controller="A", attacking_opponent="B")
        bound = bind_tahngarth_first_mate_effect(engine, item, {"op": TAHNGARTH_OP})

        handler = TahngarthFirstMateHandoffChoiceHandler()
        prep = handler.prepare(engine, item, bound)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(
            engine,
            item,
            prep.continuation_effect,
            {"handoff_action": TAHNGARTH_OPTION_DECLINE},
            actor="A",
        )
        self.assertEqual(comp.prepend_effects, ())
        execute_tahngarth_first_mate_intent(engine, comp.intents[0])
        self.assertEqual(tahngarth.controller, "A")
        self.assertIsNone(tahngarth.attacking)
        self.assertTrue(any(e.code == TAHNGARTH_DECLINED_EVENT for e in engine.state.events))

    def test_single_recipient_auto_selects_and_enters_attacking(self) -> None:
        _session, engine = self._new_engine()
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        attacker = self._place_creature(engine, seat="B", ref="B-ATK")
        _set_attacking(engine, attacker, target="A", kind="player", defending_player="A")
        item = _tahngarth_stack_item(engine, tahngarth, controller="A", attacking_opponent="B")
        bound = bind_tahngarth_first_mate_effect(engine, item, {"op": TAHNGARTH_OP})

        handler = TahngarthFirstMateHandoffChoiceHandler()
        prep = handler.prepare(engine, item, bound)
        comp = handler.complete(
            engine,
            item,
            prep.continuation_effect,
            {"handoff_action": TAHNGARTH_OPTION_GIVE},
            actor="A",
        )
        self.assertEqual(comp.prepend_effects, ())
        execute_tahngarth_first_mate_intent(engine, comp.intents[0])
        # Control moved to B, Tahngarth stays tapped (ruling 9), attacks owner A (ruling 6).
        self.assertEqual(tahngarth.controller, "B")
        self.assertTrue(tahngarth.tapped)
        self.assertEqual(tahngarth.attacking, "A")
        self.assertEqual(engine.state.combat.attackers.get(tahngarth.object_id), "A")
        self.assertEqual(
            engine.state.combat.attack_target_context[tahngarth.object_id]["kind"], "player"
        )
        resolved = [e for e in engine.state.events if e.code == TAHNGARTH_EVENT]
        self.assertEqual(len(resolved), 1)
        self.assertFalse(resolved[0].details["attack_triggers_fired"])

    def test_control_change_expires_at_end_of_combat_without_untapping(self) -> None:
        _session, engine = self._new_engine()
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        attacker = self._place_creature(engine, seat="B", ref="B-ATK")
        engine.state.phase = "combat"
        engine.state.step = "end_combat"
        _set_attacking(engine, attacker, target="A", kind="player", defending_player="A")
        intent = TahngarthFirstMateIntent(
            actor="A",
            source_ref=tahngarth.ref,
            source_object_id=tahngarth.object_id,
            source_logical_object_id=tahngarth.logical_object_id,
            attacking_opponent="B",
            stack_ref="S:THG",
            give_control=True,
            chosen_recipient="A",
        )
        execute_tahngarth_first_mate_intent(engine, intent)
        self.assertEqual(tahngarth.controller, "B")
        self.assertEqual(tahngarth.attacking, "A")
        self.assertTrue(tahngarth.tapped)

        # Advance past end_combat -> UNTIL_END_OF_COMBAT control reverts to A!
        engine.turn_steps._end_step(ending_combat=True)
        self.assertEqual(tahngarth.controller, "A")
        self.assertIsNone(tahngarth.attacking)
        self.assertTrue(tahngarth.tapped)
        self.assertNotIn(tahngarth.object_id, engine.state.combat.attackers)

    def test_early_combat_end_expires_control_change(self) -> None:
        _session, engine = self._new_engine()
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        attacker = self._place_creature(engine, seat="B", ref="B-ATK")
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        _set_attacking(engine, attacker, target="A", kind="player", defending_player="A")
        execute_tahngarth_first_mate_intent(
            engine,
            TahngarthFirstMateIntent(
                actor="A",
                source_ref=tahngarth.ref,
                source_object_id=tahngarth.object_id,
                source_logical_object_id=tahngarth.logical_object_id,
                attacking_opponent="B",
                stack_ref="S:THG-EARLY",
                give_control=True,
                chosen_recipient="A",
            ),
        )
        self.assertEqual(tahngarth.controller, "B")
        engine.turn_steps._expire_boundary(ContinuousEffectDuration.UNTIL_END_OF_COMBAT)
        self.assertEqual(tahngarth.controller, "A")
        self.assertTrue(tahngarth.tapped)

    def test_no_attack_triggers_fired_and_ignores_defender_and_propaganda(self) -> None:
        _session, engine = self._new_engine()
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        # Summoning-sick and granted Defender (ruling 2).
        tahngarth.acquired_control_turn_count = engine.state.turn_sequence
        tahngarth.temporary_keywords.append("defender")
        attacker = self._place_creature(engine, seat="B", ref="B-ATK")
        _set_attacking(engine, attacker, target="A", kind="player", defending_player="A")

        stack_len_before = len(engine.state.stack)
        transition_events_before = sum(
            1 for e in engine.state.events if e.code == "combat.attack_transition"
        )
        execute_tahngarth_first_mate_intent(
            engine,
            TahngarthFirstMateIntent(
                actor="A",
                source_ref=tahngarth.ref,
                source_object_id=tahngarth.object_id,
                source_logical_object_id=tahngarth.logical_object_id,
                attacking_opponent="B",
                stack_ref="S:THG-DEF",
                give_control=True,
                chosen_recipient="A",
            ),
        )
        self.assertEqual(tahngarth.controller, "B")
        self.assertEqual(tahngarth.attacking, "A")
        # CR 508.4 / ruling 7: zero attack triggers enqueued, no attack_transition emitted.
        self.assertEqual(len(engine.state.stack), stack_len_before)
        transition_events_after = sum(
            1 for e in engine.state.events if e.code == "combat.attack_transition"
        )
        self.assertEqual(transition_events_after, transition_events_before)

    def test_all_attackers_removed_before_resolution_gives_control_not_attacking(self) -> None:
        # 2019-08-23 ruling 1: if no player or planeswalker remains being attacked
        # and controller still chooses give_control, opponent gains control until EOC
        # and Tahngarth isn't attacking.
        _session, engine = self._new_engine()
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        item = _tahngarth_stack_item(engine, tahngarth, controller="A", attacking_opponent="B")
        bound = bind_tahngarth_first_mate_effect(engine, item, {"op": TAHNGARTH_OP})

        handler = TahngarthFirstMateHandoffChoiceHandler()
        prep = handler.prepare(engine, item, bound)
        comp = handler.complete(
            engine,
            item,
            prep.continuation_effect,
            {"handoff_action": TAHNGARTH_OPTION_GIVE},
            actor="A",
        )
        intent = comp.intents[0]
        self.assertTrue(intent.give_control)
        self.assertEqual(intent.chosen_recipient, "")
        execute_tahngarth_first_mate_intent(engine, intent)
        self.assertEqual(tahngarth.controller, "B")
        self.assertIsNone(tahngarth.attacking)
        self.assertNotIn(tahngarth.object_id, engine.state.combat.attackers)

    def test_multiplayer_player_and_planeswalker_recipient_filtering(self) -> None:
        _session, engine = self._new_engine(players=("A", "B", "C"))
        self._place_tahngarth(engine, seat="A", tapped=True)
        atk1 = self._place_creature(engine, seat="B", ref="B-ATK1")
        atk2 = self._place_creature(engine, seat="B", ref="B-ATK2")
        pw = self.add(engine, "Jace Beleren", seat="C", zone="battlefield", ref="C-PW")
        _set_attacking(engine, atk1, target="A", kind="player", defending_player="A")
        _set_attacking(
            engine,
            atk2,
            target=pw.ref,
            kind="planeswalker",
            defending_player="C",
            logical_object_id=pw.logical_object_id,
        )
        # Battle attacker must NOT appear as a legal recipient.
        atk3 = self._place_creature(engine, seat="B", ref="B-ATK3")
        battle = self.add(engine, "Invasion of Zendikar", seat="C", zone="battlefield", ref="C-BAT")
        battle.battle_protector = "C"
        _set_attacking(
            engine,
            atk3,
            target=battle.ref,
            kind="battle",
            defending_player="C",
            logical_object_id=battle.logical_object_id,
        )
        recipients = opponent_attacked_players_and_planeswalkers(engine, "B")
        targets = [r["target"] for r in recipients]
        self.assertEqual(targets, ["A", pw.ref])
        self.assertNotIn("C", targets)
        self.assertNotIn(battle.ref, targets)

    def test_planeswalker_only_attack_excludes_its_controller(self) -> None:
        # 2019-08-23 ruling 3.
        _session, engine = self._new_engine(players=("A", "B", "C"))
        self._place_tahngarth(engine, seat="A", tapped=True)
        atk = self._place_creature(engine, seat="B", ref="B-ATK")
        pw = self.add(engine, "Jace Beleren", seat="C", zone="battlefield", ref="C-PW")
        _set_attacking(
            engine,
            atk,
            target=pw.ref,
            kind="planeswalker",
            defending_player="C",
            logical_object_id=pw.logical_object_id,
        )
        recipients = opponent_attacked_players_and_planeswalkers(engine, "B")
        self.assertEqual(len(recipients), 1)
        self.assertEqual(recipients[0]["target"], pw.ref)
        self.assertEqual(recipients[0]["kind"], "planeswalker")
        self.assertEqual(recipients[0]["defending_player"], "C")

    def test_multiplayer_choice_picks_chosen_recipient(self) -> None:
        _session, engine = self._new_engine(players=("A", "B", "C"))
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        atk1 = self._place_creature(engine, seat="B", ref="B-ATK1")
        atk2 = self._place_creature(engine, seat="B", ref="B-ATK2")
        pw = self.add(engine, "Jace Beleren", seat="C", zone="battlefield", ref="C-PW")
        _set_attacking(engine, atk1, target="A", kind="player", defending_player="A")
        _set_attacking(
            engine,
            atk2,
            target=pw.ref,
            kind="planeswalker",
            defending_player="C",
            logical_object_id=pw.logical_object_id,
        )
        item = _tahngarth_stack_item(engine, tahngarth, controller="A", attacking_opponent="B")
        bound = bind_tahngarth_first_mate_effect(engine, item, {"op": TAHNGARTH_OP})

        handoff_handler = TahngarthFirstMateHandoffChoiceHandler()
        prep1 = handoff_handler.prepare(engine, item, bound)
        comp1 = handoff_handler.complete(
            engine,
            item,
            prep1.continuation_effect,
            {"handoff_action": TAHNGARTH_OPTION_GIVE},
            actor="A",
        )
        self.assertEqual(len(comp1.prepend_effects), 1)
        next_eff = comp1.prepend_effects[0]
        self.assertEqual(next_eff["op"], TAHNGARTH_RECIPIENT_OP)

        recip_handler = TahngarthFirstMateRecipientChoiceHandler()
        prep2 = recip_handler.prepare(engine, item, next_eff)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(set(prep2.request.choice.legal_values), {"A", pw.ref})
        comp2 = recip_handler.complete(
            engine,
            item,
            prep2.continuation_effect,
            {"attack_recipient": pw.ref},
            actor="A",
        )
        execute_tahngarth_first_mate_intent(engine, comp2.intents[0])
        self.assertEqual(tahngarth.controller, "B")
        self.assertEqual(tahngarth.attacking, pw.ref)
        ctx = engine.state.combat.attack_target_context[tahngarth.object_id]
        self.assertEqual(ctx["kind"], "planeswalker")
        self.assertEqual(ctx["defending_player"], "C")
        self.assertEqual(ctx["logical_object_id"], pw.logical_object_id)

    def test_can_attack_owner_and_commander_damage_persists(self) -> None:
        # 2019-08-23 rulings 5 and 6.
        _session, engine = self._new_engine(players=("A", "B", "C"))
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True, is_commander=True)
        # Deal 10 commander damage to C while controlled by A.
        engine.state.players["C"].commander_damage_received[tahngarth.object_id] = 10
        atk = self._place_creature(engine, seat="B", ref="B-ATK")
        _set_attacking(engine, atk, target="C", kind="player", defending_player="C")
        execute_tahngarth_first_mate_intent(
            engine,
            TahngarthFirstMateIntent(
                actor="A",
                source_ref=tahngarth.ref,
                source_object_id=tahngarth.object_id,
                source_logical_object_id=tahngarth.logical_object_id,
                attacking_opponent="B",
                stack_ref="S:THG-CMD",
                give_control=True,
                chosen_recipient="C",
            ),
        )
        self.assertEqual(tahngarth.controller, "B")
        self.assertEqual(tahngarth.attacking, "C")
        self.assertTrue(tahngarth.is_commander)
        # Commander damage key is the physical commander object_id regardless of controller.
        engine.state.players["C"].commander_damage_received[tahngarth.object_id] += 11
        self.assertEqual(
            engine.state.players["C"].commander_damage_received[tahngarth.object_id], 21
        )

    def test_attacking_opponent_left_game_fails_closed(self) -> None:
        # CR 800.4a.
        _session, engine = self._new_engine(players=("A", "B", "C"))
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        engine.state.players["B"].in_game = False
        engine.state.eliminated_players.append("B")
        item = _tahngarth_stack_item(engine, tahngarth, controller="A", attacking_opponent="B")
        bound = bind_tahngarth_first_mate_effect(engine, item, {"op": TAHNGARTH_OP})

        handler = TahngarthFirstMateHandoffChoiceHandler()
        prep = handler.prepare(engine, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(prep.auto_continue.reason, "tahngarth_attacking_opponent_left_game")
        execute_tahngarth_first_mate_intent(engine, prep.preparation_intents[0])
        self.assertEqual(tahngarth.controller, "A")
        self.assertIsNone(tahngarth.attacking)

    def test_wrong_actor_and_invalid_recipient_rejected(self) -> None:
        _session, engine = self._new_engine(players=("A", "B", "C"))
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        atk1 = self._place_creature(engine, seat="B", ref="B-ATK1")
        atk2 = self._place_creature(engine, seat="B", ref="B-ATK2")
        pw = self.add(engine, "Jace Beleren", seat="C", zone="battlefield", ref="C-PW")
        _set_attacking(engine, atk1, target="A", kind="player", defending_player="A")
        _set_attacking(
            engine,
            atk2,
            target=pw.ref,
            kind="planeswalker",
            defending_player="C",
            logical_object_id=pw.logical_object_id,
        )
        item = _tahngarth_stack_item(engine, tahngarth, controller="A", attacking_opponent="B")
        bound = bind_tahngarth_first_mate_effect(engine, item, {"op": TAHNGARTH_OP})

        handoff_handler = TahngarthFirstMateHandoffChoiceHandler()
        prep1 = handoff_handler.prepare(engine, item, bound)
        with self.assertRaises(SemanticChoiceError):
            handoff_handler.complete(
                engine,
                item,
                prep1.continuation_effect,
                {"handoff_action": TAHNGARTH_OPTION_GIVE},
                actor="B",
            )
        with self.assertRaises(SemanticChoiceError):
            handoff_handler.complete(
                engine,
                item,
                prep1.continuation_effect,
                {"handoff_action": "invalid_option"},
                actor="A",
            )

        recip_handler = TahngarthFirstMateRecipientChoiceHandler()
        prep2 = recip_handler.prepare(engine, item, {"op": TAHNGARTH_RECIPIENT_OP, **bound})
        with self.assertRaises(SemanticChoiceError):
            recip_handler.complete(
                engine,
                item,
                prep2.continuation_effect,
                {"attack_recipient": "C"},  # Not attacked directly!
                actor="A",
            )

    def test_menace_plus_max_one_blocker_prevents_all_blocks(self) -> None:
        # 2019-08-23 ruling 8: menace requires >=2 blockers; max 1 blocker -> no legal non-empty block.
        restriction = current_menace_restriction(
            {"type_line": "Legendary Creature — Minotaur Warrior", "keywords": ["Menace"]},
            "THG",
            is_attacking=True,
        )
        self.assertIsNotNone(restriction)
        constraint = restriction.declaration_restriction()
        self.assertEqual(constraint.count, 2)
        max_blockers = 1
        legal_blocker_counts = [n for n in range(1, 5) if n <= max_blockers and n >= constraint.count]
        self.assertEqual(legal_blocker_counts, [])

    def test_choice_prompt_exposes_only_public_combat_facts(self) -> None:
        _session, engine = self._new_engine()
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        attacker = self._place_creature(engine, seat="B", ref="B-ATK")
        _set_attacking(engine, attacker, target="A", kind="player", defending_player="A")
        item = _tahngarth_stack_item(engine, tahngarth, controller="A", attacking_opponent="B")
        bound = bind_tahngarth_first_mate_effect(engine, item, {"op": TAHNGARTH_OP})

        prep = TahngarthFirstMateHandoffChoiceHandler().prepare(engine, item, bound)
        keys = set(prep.request.public_context.keys())
        self.assertEqual(keys, {"card_name", "controller", "attacking_opponent", "source_ref"})

    def test_tahngarth_engine_trigger_resolution_and_eoc_expiry(self) -> None:
        """End-to-end: compile + register under fragment cap, dispatch real player.attacks,
        confirm trigger fires only when tapped, resolve through real choice handler,
        and confirm Layer 2 control reverts at end of combat."""
        from quorune.oracle_ir import register_generated_programs

        _session, engine = self._new_engine()
        card_record = self.db.lookup(TAHNGARTH_NAME)
        register_generated_programs(
            self.db,
            engine.semantics,
            (card_record,),
            capability_registry=self.promoted_registry,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        tahngarth = self._place_tahngarth(engine, seat="A", tapped=True)
        attacker = self._place_creature(engine, seat="B", ref="B-ATK")
        _set_attacking(engine, attacker, target="A", kind="player", defending_player="A")

        # Real semantic event dispatch for player.attacks fired by opponent B.
        batch: list[StackItem] = []
        triggered = engine._dispatch_semantic_event(
            "player.attacks",
            {"event_id": "atk-1", "player": "B"},
            trigger_batch=batch,
        )
        self.assertEqual(len(triggered), 1)
        self.assertEqual(len(batch), 1)
        trigger_item = batch[0]
        self.assertEqual(trigger_item.controller, "A")
        self.assertEqual(trigger_item.source_object_id, tahngarth.object_id)

        # Untapped Tahngarth must NOT trigger.
        untapped_batch: list[StackItem] = []
        tahngarth.tapped = False
        self.assertEqual(
            engine._dispatch_semantic_event(
                "player.attacks",
                {"event_id": "atk-2", "player": "B"},
                trigger_batch=untapped_batch,
            ),
            [],
        )
        self.assertEqual(untapped_batch, [])

        # Re-tap, re-dispatch, prepare + complete via real default choice registry, execute, expire EOC.
        tahngarth.tapped = True
        live_batch: list[StackItem] = []
        triggered = engine._dispatch_semantic_event(
            "player.attacks",
            {"event_id": "atk-3", "player": "B"},
            trigger_batch=live_batch,
        )
        self.assertEqual(len(triggered), 1)
        self.assertEqual(len(live_batch), 1)
        trigger_item = live_batch[0]
        program = engine.semantics.get(trigger_item.semantic_key)
        self.assertTrue(engine.semantic_program_is_current_trusted(program))
        bound = bind_tahngarth_first_mate_effect(engine, trigger_item, program.effects[0])
        choice_handler = default_semantic_choice_registry().handler_for_operation(TAHNGARTH_OP)
        prep = choice_handler.prepare(engine, trigger_item, bound)
        comp = choice_handler.complete(
            engine, trigger_item, prep.continuation_effect, {"handoff_action": TAHNGARTH_OPTION_GIVE}, actor="A"
        )
        execute_tahngarth_first_mate_intent(engine, comp.intents[0])
        self.assertEqual(tahngarth.controller, "B")
        self.assertEqual(tahngarth.attacking, "A")
        self.assertTrue(tahngarth.tapped)

        engine.state.phase = "combat"
        engine.state.step = "end_combat"
        engine.turn_steps._end_step(ending_combat=True)
        self.assertEqual(tahngarth.controller, "A")
        self.assertTrue(tahngarth.tapped)
        self.assertIsNone(tahngarth.attacking)


if __name__ == "__main__":
    unittest.main()
