from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Mapping
import unittest
from unittest.mock import patch

from fixed_trigger_runtime_fixture import FixedTriggerRuntimeFixture
from common import ROOT, pass_current
from inherited_composition_fixture import InheritedNativeFixture
from fixture_db_support import write_fixture_card_subset
from native_database_fixture import bound_native_database_setup, finish_native_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database
from quorune.attachments import attach_objects
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.damage_modifier_state import (
    DamageModifierDuration,
    DamagePreventionShield,
    DamageSubject,
    GainLifePreventionAftermath,
    PreventionMode,
)
from quorune.effect_runtime import dispatch_effect
from quorune.compiler.fixed_counter_trigger_nodes import (
    FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS,
    FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS,
)
from quorune.engine import TURN_STEPS
from quorune.kicker import KICKER_CAST_OPTION_ID
from quorune.impulse_access import temporary_play_permission_is_current
from quorune.model import CardInstance, CombatState
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import (
    compile_oracle_card,
    generated_programs,
    register_generated_programs,
)
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
)
from quorune.semantic_runtime import LifeChangeIntent
from quorune.zone_trigger_events import ZoneTransitionKind
from common import assert_saved_fixture_replay
from engine_advance_support import (
    clear_engine_priority,
    reset_session_checkpoint_and_logs,
    set_phase_step,
    start_precombat_main,
)
from tests.engine_card_fixture_support import place_zone_card


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
TEMPLATE_IDS = set(FIXED_COUNTER_EVENT_TRIGGER_TEMPLATE_IDS)
OPTIONAL_TEMPLATE_IDS = {
    template_id.removesuffix("-v1") + "-optional-v1"
    for template_id in TEMPLATE_IDS
}
ALL_TEMPLATE_IDS = TEMPLATE_IDS | OPTIONAL_TEMPLATE_IDS
FIXED_TYPED_EVENT_TEMPLATE_IDS = set(
    FIXED_TYPED_EVENT_EFFECT_TRIGGER_TEMPLATE_IDS
)


class FixedCounterPlayerCastTriggerRuntimeTests(FixedTriggerRuntimeFixture, unittest.TestCase):
    def add_card(
        self,
        engine,
        *,
        seat: str,
        name: str,
        ref: str,
        zone: str,
        controller: str | None = None,
        is_token: bool = False,
    ) -> CardInstance:
        record = self.db.lookup(name)
        from common import register_current_fixture_programs
        register_current_fixture_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=self.capabilities,
            profile=engine.state.config.review_profile,
        )
        current_controller = controller or seat
        public = zone == "battlefield"
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=current_controller,
            zone=zone,
            is_token=is_token,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats) if public else [seat],
            revealed_to=list(engine.seats) if public else [],
        )
        return place_zone_card(engine.state, card, seat=seat, strict=True)

    def register_typed_event_trigger(self, engine, source: CardInstance):
        from common import current_fixture_program_for_templates

        return current_fixture_program_for_templates(
            self, engine, source, FIXED_TYPED_EVENT_TEMPLATE_IDS,
        )

    def test_draw_counter_triggers_use_public_normalized_events(self):
        session = self.session(120007)
        engine = session.engine
        source = self.add_card(
            engine,
            seat="A",
            name="Lorescale Coatl",
            ref="draw-counter-source",
            zone="battlefield",
        )
        self.register_trigger(engine, source)
        drawn = engine.state.cards[
            engine.state.players["A"].zones["library"][-1]
        ]

        engine._begin_draw_sequence("A", 1, reason="public draw occurrence")
        engine._stabilize()

        item = engine.state.stack[-1]
        self.assertEqual("card.drawn", item.context["event"])
        self.assertEqual("A", item.context["player"])
        self.assertEqual(1, item.context["draw_ordinal"])
        serialized = json.dumps(item.context, sort_keys=True)
        self.assertNotIn(drawn.ref, serialized)
        self.assertNotIn(drawn.printed_name, serialized)
        self.assertNotIn("object", item.context)
        self.resolve_top(engine)
        self.assertEqual(1, source.counters.get("+1/+1"))

    def test_draw_and_second_draw_counter_triggers_share_one_batch(self):
        session = self.session(120008, players=4)
        engine = session.engine
        draw_source = self.add_card(
            engine,
            seat="A",
            name="Lorescale Coatl",
            ref="each-draw-counter-source",
            zone="battlefield",
        )
        second_source = self.add_card(
            engine,
            seat="A",
            name="Faerie Vandal",
            ref="second-draw-counter-source",
            zone="battlefield",
        )
        self.register_trigger(engine, draw_source)
        self.register_trigger(engine, second_source)
        turn_key = str(engine.state.turn_sequence)
        engine.state.players["A"].stats.setdefault(
            "cards_drawn_by_turn", {}
        )[turn_key] = 1

        engine._begin_draw_sequence("A", 1, reason="second public draw")
        engine._stabilize()

        self.assertEqual("trigger.order", engine.state.pending_decision.kind)
        self.assertEqual(1, len(engine.state.pending_trigger_batches))
        batch = engine.state.pending_trigger_batches[0]
        self.assertEqual(2, len(batch.items))
        self.assertEqual(
            {"card.drawn", "card.second_draw"},
            {item.normalized_event_id for item in batch.items},
        )
        refs = [
            item["id"]
            for item in engine.state.pending_decision.payload_by_actor["A"][
                "triggers"
            ]
        ]
        ordered = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "order", "triggers": refs},
        )
        self.assertEqual(
            {draw_source.object_id, second_source.object_id},
            {item.source_object_id for item in engine.state.stack[-2:]},
        )
        self.resolve_top(engine)
        self.resolve_top(engine)
        self.assertEqual(1, draw_source.counters.get("+1/+1"))
        self.assertEqual(1, second_source.counters.get("+1/+1"))

    def test_life_gain_counter_trigger_uses_replacement_resolved_amount(self):
        session = self.session(120009)
        engine = session.engine
        source = self.add_card(
            engine,
            seat="A",
            name="Ajani's Pridemate",
            ref="life-counter-source",
            zone="battlefield",
        )
        register_generated_programs(
            self.db,
            engine.semantics,
            (self.db.lookup("Boon Reflection"),),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        self.add_card(
            engine,
            seat="A",
            name="Boon Reflection",
            ref="life-gain-doubler",
            zone="battlefield",
        )
        self.register_trigger(engine, source)
        before = engine.state.players["A"].life

        dispatch_effect(
            engine,
            {"op": "life", "player": "A", "delta": 1},
            actor="A",
            operation="life",
            reason="replacement-resolved gain",
        )

        self.assertEqual(before + 2, engine.state.players["A"].life)
        self.assert_player_result_trigger(
            engine,
            source,
            event="life.gained",
            amount=2,
        )

    def test_life_gain_counter_trigger_covers_effect_intent_lifelink_and_aftermath(
        self,
    ):
        producers = ("effect", "intent", "lifelink", "aftermath")
        for index, producer in enumerate(producers):
            with self.subTest(producer=producer):
                session = self.session(120010 + index)
                engine = session.engine
                controller = "B" if producer == "aftermath" else "A"
                source = self.add_card(
                    engine,
                    seat=controller,
                    name="Ajani's Pridemate",
                    ref=f"{producer}-life-counter-source",
                    zone="battlefield",
                )
                self.register_trigger(engine, source)
                if producer == "effect":
                    dispatch_effect(
                        engine,
                        {"op": "life", "player": "A", "delta": 1},
                        actor="A",
                        operation="life",
                        reason="immediate represented gain",
                    )
                    amount = 1
                elif producer == "intent":
                    engine.apply_life_change_intent(
                        LifeChangeIntent(
                            actor="A",
                            player="A",
                            amount=2,
                            reason="semantic choice gain",
                        )
                    )
                    amount = 2
                elif producer == "lifelink":
                    lifelink = self.add_card(
                        engine,
                        seat="A",
                        name="Healer's Hawk",
                        ref="lifelink-gain-source",
                        zone="battlefield",
                    )
                    resolve_damage_batch(
                        engine,
                        (
                            damage_proposal(
                                engine,
                                proposal_id="damage:player-result:lifelink",
                                actor="A",
                                source_ref=lifelink.ref,
                                target="B",
                                amount=1,
                                combat=True,
                                reason="represented Lifelink gain",
                            ),
                        ),
                    )
                    amount = 1
                else:
                    damage_source = self.add_card(
                        engine,
                        seat="A",
                        name="Mishra, Eminent One",
                        ref="aftermath-damage-source",
                        zone="battlefield",
                    )
                    engine.state.players["B"].life = 30
                    engine.state.damage_prevention_shields.append(
                        DamagePreventionShield(
                            shield_id="player-result-life-aftermath",
                            source_id="fixture:player-result-life-aftermath",
                            controller="B",
                            subject=DamageSubject(
                                ref="B", kind="player", controller="B"
                            ),
                            mode=PreventionMode.AMOUNT,
                            remaining=2,
                            duration=(
                                DamageModifierDuration.UNTIL_END_OF_TURN
                            ),
                            created_turn_sequence=engine.state.turn_sequence,
                            aftermath=(
                                GainLifePreventionAftermath(
                                    player="B", per_prevented=1
                                ),
                            ),
                        )
                    )
                    resolve_damage_batch(
                        engine,
                        (
                            damage_proposal(
                                engine,
                                proposal_id="damage:player-result:aftermath",
                                actor="A",
                                source_ref=damage_source.ref,
                                target="B",
                                amount=2,
                                combat=False,
                                reason="represented prevention aftermath",
                            ),
                        ),
                    )
                    amount = 2
                self.assert_player_result_trigger(
                    engine,
                    source,
                    event="life.gained",
                    amount=amount,
                )

    def test_player_result_counter_replacement_is_private_and_replays_exactly(
        self,
    ):
        session = self.session(120014, players=4)
        engine = session.engine
        source = self.add_card(
            engine,
            seat="C",
            name="Ajani's Pridemate",
            ref="private-life-counter-source",
            zone="battlefield",
        )
        self.add_card(
            engine,
            seat="C",
            name="Doubling Season",
            ref="private-life-doubling",
            zone="battlefield",
        )
        self.add_card(
            engine,
            seat="C",
            name="Doc Samson, Super Psychiatrist",
            ref="private-life-addition",
            zone="battlefield",
        )
        self.register_trigger(engine, source)
        dispatch_effect(
            engine,
            {"op": "life", "player": "C", "delta": 1},
            actor="C",
            operation="life",
            reason="private player-result counter replacement",
        )
        engine._stabilize()
        self.resolve_top(engine)

        self.assertEqual("replacement.order", engine.state.pending_decision.kind)
        projector = StateProjector(self.db, engine.state)
        for seat in ("A", "B", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        projected = projector._decision("pilot:C")
        self.assertIsNotNone(projected)
        self.assertNotIn(source.object_id, json.dumps(projected, sort_keys=True))

        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        self.finish_replacements(session, "C")
        self.assertIn(source.counters.get("+1/+1"), {3, 4})
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "player-result-counter-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_player_result_event_dispatch_mutants_are_killed(self):
        draw_session = self.session(120015)
        draw_engine = draw_session.engine
        draw_source = self.add_card(
            draw_engine,
            seat="A",
            name="Lorescale Coatl",
            ref="draw-dispatch-mutant-source",
            zone="battlefield",
        )
        draw_program = self.register_trigger(draw_engine, draw_source)
        with patch(
            "quorune.drawing.transaction.dispatch_card_draw_event",
            return_value=(),
        ):
            draw_engine._begin_draw_sequence(
                "A", 1, reason="draw dispatch mutation"
            )
        draw_engine._stabilize()
        self.assertFalse(
            any(
                item.semantic_key == draw_program.key
                for item in draw_engine.state.stack
            )
        )

        life_session = self.session(120016)
        life_engine = life_session.engine
        life_source = self.add_card(
            life_engine,
            seat="A",
            name="Ajani's Pridemate",
            ref="life-dispatch-mutant-source",
            zone="battlefield",
        )
        life_program = self.register_trigger(life_engine, life_source)
        before = life_engine.state.players["A"].life
        with patch(
            "quorune.effect_runtime.life_effects.dispatch_life_gain_records",
            return_value=(),
        ):
            dispatch_effect(
                life_engine,
                {"op": "life", "player": "A", "delta": 1},
                actor="A",
                operation="life",
                reason="life dispatch mutation",
            )
        life_engine._stabilize()
        self.assertEqual(before + 1, life_engine.state.players["A"].life)
        self.assertFalse(
            any(
                item.semantic_key == life_program.key
                for item in life_engine.state.stack
            )
        )

    def test_cast_counter_trigger_uses_normalized_event(self):
        session = self.session(120001)
        engine = session.engine
        source = self.add_card(
            engine,
            seat="A",
            name="Noncreature Cast Counter Trigger Fixture",
            ref="cast-counter-source",
            zone="battlefield",
        )
        program = self.register_trigger(engine, source)

        spell = self.prepare_noncreature_cast(engine)
        engine._stabilize()

        self.assertEqual("stack", spell.zone)
        self.assertEqual(program.key, engine.state.stack[-1].semantic_key)
        self.assertEqual("spell.cast", engine.state.stack[-1].context["event"])
        self.assertEqual(
            source.logical_object_id,
            engine.state.stack[-1].context["source_logical_object_id"],
        )
        self.resolve_top(engine)
        self.assertEqual(1, source.counters.get("+1/+1"))

    def test_cast_relations_and_type_predicates_share_committed_event(self):
        session = self.session(121003, players=4)
        engine = session.engine
        controller_source = self.add_card(
            engine,
            seat="A",
            name="Typed Artifact Cast Draw Trigger Fixture",
            ref="controller-artifact-cast-source",
            zone="battlefield",
        )
        opponent_source = self.add_card(
            engine,
            seat="B",
            name="Typed Opponent Cast Life Trigger Fixture",
            ref="opponent-cast-source",
            zone="battlefield",
        )
        any_source = self.add_card(
            engine,
            seat="C",
            name="Typed Any Cast Life Trigger Fixture",
            ref="any-cast-source",
            zone="battlefield",
        )
        programs = {
            source.ref: self.register_typed_event_trigger(engine, source)
            for source in (controller_source, opponent_source, any_source)
        }
        before_hand = len(engine.state.players["A"].zones["hand"])
        before_life = {
            seat: engine.state.players[seat].life for seat in ("B", "C")
        }

        spell = self.prepare_noncreature_cast(engine)
        engine._stabilize()

        self.assertEqual("stack", spell.zone)
        trigger_items = [
            item
            for item in engine.state.stack
            if item.semantic_key in {program.key for program in programs.values()}
        ]
        self.assertEqual(3, len(trigger_items))
        self.assertEqual(
            {program.key for program in programs.values()},
            {item.semantic_key for item in trigger_items},
        )
        self.assertTrue(
            all(
                item.context["event"] == "spell.cast"
                and item.context["controller"] == "A"
                and item.context["types"] == ["artifact"]
                for item in trigger_items
            )
        )
        for _ in trigger_items:
            self.resolve_top(engine)
        self.assertEqual(
            before_hand + 1,
            len(engine.state.players["A"].zones["hand"]),
        )
        self.assertEqual(before_life["B"] + 1, engine.state.players["B"].life)
        self.assertEqual(before_life["C"] + 1, engine.state.players["C"].life)

    def test_cast_characteristics_use_one_sealed_stack_snapshot(self):
        source_names = {
            "multicolored": "Typed Multicolored Cast Life Trigger Fixture",
            "colorless": "Typed Colorless Cast Life Trigger Fixture",
            "legendary_or_spirit": (
                "Typed Legendary or Spirit Cast Life Trigger Fixture"
            ),
            "red": "Typed Red Cast Life Trigger Fixture",
        }

        def setup(seed: int):
            session = self.session(seed, players=4)
            engine = session.engine
            programs = {}
            for index, (quality, name) in enumerate(source_names.items()):
                source = self.add_card(
                    engine,
                    seat="B" if quality == "legendary_or_spirit" else "A",
                    name=name,
                    ref=f"{quality}-cast-source-{seed}-{index}",
                    zone="battlefield",
                )
                programs[quality] = self.register_typed_event_trigger(
                    engine,
                    source,
                )
            return session, programs

        def cast_fixture(engine, name: str, *, mana: Mapping[str, int]):
            record = self.db.lookup(name)
            for program in generated_programs(
                self.db,
                record,
                trust_level="trusted",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            ):
                engine.semantics.put(program)
            spell = self.add_card(
                engine,
                seat="A",
                name=name,
                ref=f"cast-{name.casefold().replace(' ', '-')}",
                zone="hand",
            )
            set_phase_step(engine, 'A')
            engine.state.priority_player = "A"
            engine.state.priority_passes = []
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            for symbol, amount in mana.items():
                engine.state.players["A"].mana_pool[symbol] += amount
            engine._cast("A", {"card": spell.ref, "pay": "auto"})
            engine._stabilize()
            return spell

        session, programs = setup(121008)
        spell = cast_fixture(
            session.engine,
            "Legendary Spirit Cast Fixture",
            mana={"W": 1, "U": 1},
        )
        items = [
            item
            for item in session.engine.state.stack
            if item.semantic_key in {program.key for program in programs.values()}
        ]
        self.assertEqual("stack", spell.zone)
        self.assertEqual(
            {
                programs["multicolored"].key,
                programs["legendary_or_spirit"].key,
            },
            {item.semantic_key for item in items},
        )
        self.assertEqual(2, len(items))
        for item in items:
            self.assertEqual(["creature"], item.context["types"])
            self.assertEqual(["spirit"], item.context["subtypes"])
            self.assertEqual(["legendary"], item.context["supertypes"])
            self.assertEqual(["W", "U"], item.context["colors"])

        devoid_session, devoid_programs = setup(121009)
        devoid = cast_fixture(
            devoid_session.engine,
            "Devoid Spirit Cast Fixture",
            mana={"C": 2, "R": 1},
        )
        devoid_items = [
            item
            for item in devoid_session.engine.state.stack
            if item.semantic_key
            in {program.key for program in devoid_programs.values()}
        ]
        self.assertEqual("stack", devoid.zone)
        self.assertEqual(
            {
                devoid_programs["colorless"].key,
                devoid_programs["legendary_or_spirit"].key,
            },
            {item.semantic_key for item in devoid_items},
        )
        self.assertEqual(2, len(devoid_items))
        for item in devoid_items:
            self.assertEqual(["creature"], item.context["types"])
            self.assertEqual(["spirit"], item.context["subtypes"])
            self.assertEqual([], item.context["supertypes"])
            self.assertEqual([], item.context["colors"])

    def test_spell_cast_predicates_share_v4_event_and_stack_source(self):
        def cast_fixture(
            current_session,
            name: str,
            ref: str,
            mana: Mapping[str, int],
            response: Mapping[str, object] | None = None,
        ):
            engine = current_session.engine
            record = self.db.lookup(name)
            for program in generated_programs(
                self.db,
                record,
                trust_level="trusted",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            ):
                engine.semantics.put(program)
            spell = self.add_card(
                engine,
                seat="A",
                name=name,
                ref=ref,
                zone="hand",
            )
            set_phase_step(engine, 'A')
            engine.state.priority_player = "A"
            engine.state.priority_passes = []
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            for symbol, amount in mana.items():
                engine.state.players["A"].mana_pool[symbol] += amount
            engine._cast(
                "A",
                {
                    "card": spell.ref,
                    "pay": "auto",
                    **dict(response or {}),
                },
            )
            if (
                engine.state.pending_decision is not None
                and engine.state.pending_decision.kind == "trigger.order"
            ):
                refs = [
                    item["id"]
                    for item in engine.state.pending_decision.payload_by_actor[
                        "A"
                    ]["triggers"]
                ]
                ordered = scenario.accepted_action(self, current_session.act,
                    "pilot:A",
                    {"action_id": "order", "triggers": refs},
                )
            return spell

        session = self.session(121010, players=4)
        engine = session.engine
        sources = tuple(
            self.add_card(
                engine,
                seat="A",
                name=name,
                ref=f"cast-predicate-{index}",
                zone="battlefield",
            )
            for index, name in enumerate(
                (
                    "Typed Second Cast Life Trigger Fixture",
                    "Typed Mana Value Cast Life Trigger Fixture",
                    "Typed Historic Cast Life Trigger Fixture",
                ),
                start=1,
            )
        )
        programs = {
            self.register_typed_event_trigger(engine, source).key
            for source in sources
        }
        engine._record_turn_history(
            "spell_cast",
            actor="A",
            object_incarnation="fixture:prior-cast",
            types=("instant",),
        )

        spell = cast_fixture(
            session,
            "Legendary Spirit Cast Fixture",
            "typed-v3-cast",
            {"W": 1, "U": 1},
        )
        items = [
            item for item in engine.state.stack if item.semantic_key in programs
        ]

        self.assertEqual("stack", spell.zone)
        self.assertEqual(programs, {item.semantic_key for item in items})
        self.assertEqual(3, len(items))
        for item in items:
            self.assertEqual(8, item.context["schema_version"])
            self.assertIs(True, item.context["physical_card"])
            self.assertEqual(2, item.context["mana_spent_total"])
            self.assertEqual([], item.context["targets"])
            self.assertEqual([], item.context["creature_target_controllers"])
            self.assertEqual("precombat_main", item.context["phase"])
            self.assertEqual(2.0, item.context["mana_value"])
            self.assertEqual(2, item.context["caster_spell_number"])
            self.assertEqual("A", item.context["owner"])
            self.assertEqual("A", item.context["active_player"])
            self.assertFalse(item.context["kicked"])
            self.assertFalse(item.context["has_x_cost"])
            self.assertFalse(item.context["has_adventure"])

        self_session = self.session(121011, players=4)
        self_engine = self_session.engine
        self_spell = self.add_card(
            self_engine,
            seat="A",
            name="Typed Self Cast Life Trigger Fixture",
            ref="typed-self-cast",
            zone="hand",
        )
        self_program = self.register_typed_event_trigger(
            self_engine,
            self_spell,
        )
        set_phase_step(self_engine, 'A')
        self_engine.state.priority_player = "A"
        self_engine.state.players["A"].mana_pool["C"] += 1
        self_engine._cast("A", {"card": self_spell.ref, "pay": "auto"})
        self_item = next(
            item
            for item in self_engine.state.stack
            if item.semantic_key == self_program.key
        )
        self.assertEqual("stack", self_spell.zone)
        self.assertEqual(self_spell.ref, self_item.context["card"])
        self.assertEqual(self_spell.object_id, self_item.source_object_id)
        self.assertEqual("stack", self_item.context["source_zone"])

        fact_session = self.session(121012, players=4)
        fact_engine = fact_session.engine
        fact_programs = {}
        for index, (fact, name) in enumerate(
            (
                ("kicked", "Typed Kicked Cast Life Trigger Fixture"),
                ("has_x_cost", "Typed X Cost Cast Life Trigger Fixture"),
                (
                    "has_adventure",
                    "Typed Adventure Cast Life Trigger Fixture",
                ),
            ),
            start=1,
        ):
            source = self.add_card(
                fact_engine,
                seat="A",
                name=name,
                ref=f"typed-positive-fact-{index}",
                zone="battlefield",
            )
            fact_programs[fact] = self.register_typed_event_trigger(
                fact_engine,
                source,
            ).key

        positive_contexts = {}
        for field, name, ref, mana, response in (
            (
                "kicked",
                "Kavu Titan",
                "typed-kicked-cast",
                {"C": 3, "G": 2},
                {"cost_option": KICKER_CAST_OPTION_ID},
            ),
            (
                "has_x_cost",
                "Typed X Cast Fixture",
                "typed-x-cast",
                {"C": 2, "G": 1},
                {"x": 2},
            ),
            (
                "has_adventure",
                "Typed Adventure Cast Fixture // Typed Adventure Effect Fixture",
                "typed-adventure-cast",
                {"C": 2, "B": 1},
                {},
            ),
        ):
            cast_fixture(fact_session, name, ref, mana, response)
            item = next(
                value
                for value in fact_engine.state.stack
                if value.semantic_key == fact_programs[field]
            )
            positive_contexts[field] = dict(item.context)
            fact_engine.state.stack.clear()
            fact_engine.state.pending_trigger_batches.clear()
        for field, context in positive_contexts.items():
            self.assertTrue(context[field])
        self.assertEqual(3.0, positive_contexts["has_x_cost"]["mana_value"])

    def test_main_phase_cast_trigger_optionally_returns_source(self):
        def setup(
            seed: int,
            *,
            phase: str,
            step: str,
            active_player: str = "A",
        ):
            session = self.session(seed, players=4)
            engine = session.engine
            source = self.add_card(
                engine,
                seat="A",
                name="Typed Main Phase Self Return Trigger Fixture",
                ref=f"main-phase-return-{seed}",
                zone="battlefield",
            )
            program = self.register_typed_event_trigger(engine, source)
            spell = self.add_card(
                engine,
                seat="A",
                name="Typed Main Phase Instant Fixture",
                ref=f"main-phase-instant-{seed}",
                zone="hand",
            )
            engine.state.active_player = active_player
            engine.state.phase = phase
            engine.state.step = step
            engine.state.priority_player = "A"
            engine.state.priority_passes = []
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine.state.players["A"].mana_pool["U"] += 1
            engine._cast("A", {"card": spell.ref, "pay": "auto"})
            return session, source, program

        off_phase, off_source, off_program = setup(
            121044,
            phase="ending",
            step="end",
        )
        self.assertFalse(
            any(
                item.semantic_key == off_program.key
                for item in off_phase.engine.state.stack
            )
        )
        self.assertEqual("battlefield", off_source.zone)

        opponent_main, opponent_source, opponent_program = setup(
            121046,
            phase="precombat_main",
            step="main",
            active_player="B",
        )
        self.assertFalse(
            any(
                item.semantic_key == opponent_program.key
                for item in opponent_main.engine.state.stack
            )
        )
        self.assertEqual("battlefield", opponent_source.zone)

        session, source, program = setup(
            121045,
            phase="precombat_main",
            step="main",
        )
        engine = session.engine
        trigger = next(
            item
            for item in engine.state.stack
            if item.semantic_key == program.key
        )
        self.assertEqual("precombat_main", trigger.context["phase"])
        previous_identity = source.logical_object_id

        self.resolve_top(engine)
        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        self.assertEqual("battlefield", source.zone)
        applied = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "choice": "apply",
                "reason": "Apply the represented source-return choice.",
            },
        )
        self.assertEqual("hand", source.zone)
        self.assertNotEqual(previous_identity, source.logical_object_id)
        self.assertIn(
            source.object_id,
            engine.state.players["A"].zones["hand"],
        )

    def test_shroud_and_enchantment_cast_draw_compose(self):
        session = self.session(121007, players=4)
        engine = session.engine
        source = self.add_card(
            engine,
            seat="B",
            name="Typed Shroud Enchantment Cast Draw Trigger Fixture",
            ref="shroud-enchantment-cast-source",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(engine, source)

        legal_target = self.deck_card(engine, "A", "Emry, Lurker of the Loch")
        engine.move_card(
            legal_target.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        reb = self.deck_card(engine, "A", "Red Elemental Blast")
        engine.move_card(reb.object_id, "hand", log=False)
        engine.state.players["A"].mana_pool["R"] = 1
        engine.state.priority_player = "A"
        engine._issue_priority("A")
        hints = engine._priority_action_hints("A")
        action = next(
            row for row in hints["actions"] if row.get("card") == reb.ref
        )
        legal_refs = action["target_schema"]["legal_refs"]
        self.assertNotIn(source.ref, legal_refs)
        self.assertIn(legal_target.ref, legal_refs)
        before_rejection = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {
                "action_id": action["id"],
                "modes": ["mode_2"],
                "targets": [source.ref],
                "pay": "manual",
                "payment": {"R": 1},
            },
        )
        self.assertEqual(
            before_rejection,
            authoritative_state_hash(engine.state),
        )

        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        set_phase_step(engine, 'B')
        engine.state.priority_player = "B"
        engine.state.priority_passes = []
        enchantment = self.deck_card(engine, "B", "Mystic Remora")
        engine.move_card(enchantment.object_id, "hand", log=False)
        engine.state.players["B"].mana_pool["U"] += 1
        engine._cast("B", {"card": enchantment.ref, "pay": "auto"})
        engine._stabilize()

        trigger = next(
            item for item in engine.state.stack if item.semantic_key == program.key
        )
        self.assertEqual("spell.cast", trigger.context["event"])
        self.assertEqual(["enchantment"], trigger.context["types"])
        hand_before_draw = len(engine.state.players["B"].zones["hand"])
        library_top = engine.state.players["B"].zones["library"][-1]
        self.resolve_top(engine)
        self.assertEqual(
            hand_before_draw + 1,
            len(engine.state.players["B"].zones["hand"]),
        )
        self.assertIn(library_top, engine.state.players["B"].zones["hand"])
        self.assertEqual("battlefield", source.zone)

    def test_source_attack_trigger_uses_sealed_transition_and_replays(self):
        session = self.session(121004, players=4)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        source = self.add_card(
            engine,
            seat="A",
            name="Typed Self Attack Life Trigger Fixture",
            ref="typed-self-attack-source",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(engine, source)
        before_life = engine.state.players["A"].life

        engine._issue_attackers()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        declared = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"a": "attack", "atk": {source.ref: "B"}},
        )
        item = next(
            value
            for value in engine.state.stack
            if value.semantic_key == program.key
        )
        self.assertEqual("creature.attacks", item.context["event"])
        self.assertEqual(source.ref, item.context["card"])
        self.assertEqual(
            item.context["event_id"],
            item.context["attack_transition"]["transition_id"],
        )
        for seat in engine.active_seats:
            packet = session.packet(f"pilot:{seat}", full=True)
            packet_text = json.dumps(packet, sort_keys=True)
            self.assertNotIn(source.object_id, packet_text)
            self.assertNotIn(source.logical_object_id, packet_text)

        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertFalse(engine.state.stack)
        self.assertEqual(before_life + 1, engine.state.players["A"].life)
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "typed-self-attack-trigger")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_public_action_occurrences_share_typed_batch_owners(self):
        attack_session = self.session(121040, players=4)
        attack_engine = attack_session.engine
        attack_engine.state.active_player = "A"
        attack_engine.state.phase_index = 5
        attack_engine.state.phase = "combat"
        attack_engine.state.step = "declare_attackers"
        attack_engine.state.combat = CombatState()
        observer_a = self.add_card(
            attack_engine,
            seat="A",
            name="Typed Public Attack Trigger Fixture",
            ref="public-attack-observer-a",
            zone="battlefield",
        )
        observer_c = self.add_card(
            attack_engine,
            seat="C",
            name="Typed Public Attack Trigger Fixture",
            ref="public-attack-observer-c",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(attack_engine, observer_a)
        self.register_typed_event_trigger(attack_engine, observer_c)
        attacker = self.add_card(
            attack_engine,
            seat="A",
            name="Generic Creature Goblin Fixture",
            ref="public-attacker",
            zone="battlefield",
        )
        attack_engine._issue_attackers()
        declared = scenario.accepted_action(self, attack_session.act,
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "B"}},
        )
        attack_items = [
            item
            for item in attack_engine.state.stack
            if item.semantic_key == program.key
        ]
        self.assertEqual(
            ["A", "C"],
            [item.controller for item in attack_items],
        )
        self.assertEqual(
            {observer_a.object_id, observer_c.object_id},
            {item.source_object_id for item in attack_items},
        )
        attack_item = attack_items[0]
        self.assertEqual("creature.attacks", attack_item.context["event"])
        self.assertEqual(attacker.ref, attack_item.context["card"])
        self.assertEqual("A", attack_item.context["controller"])
        self.assertTrue(attack_item.context["attacking_alone"])

        block_session = self.session(121041, players=2)
        block_engine = block_session.engine
        block_engine.state.active_player = "A"
        block_engine.state.phase_index = 6
        block_engine.state.phase = "combat"
        block_engine.state.step = "declare_blockers"
        block_observer = self.add_card(
            block_engine,
            seat="B",
            name="Typed Public Block Trigger Fixture",
            ref="public-block-observer",
            zone="battlefield",
        )
        block_program = self.register_typed_event_trigger(
            block_engine, block_observer
        )
        attacker_ref = block_engine.create_token(
            "A",
            name="Public block attacker",
            characteristics={
                "type_line": "Token Creature — Test",
                "power": "2",
                "toughness": "2",
            },
        )[0]
        blocker_ref = block_engine.create_token(
            "B",
            name="Public defender blocker",
            characteristics={
                "type_line": "Token Creature — Wall",
                "power": "0",
                "toughness": "4",
                "keywords": ["Defender"],
            },
        )[0]
        block_attacker = block_engine._resolve_object("A", attacker_ref)
        blocker = block_engine._resolve_object("B", blocker_ref)
        block_attacker.attacking = "B"
        block_engine.state.combat = CombatState(
            attackers_declared=True,
            had_attacking_creature=True,
            attackers={block_attacker.object_id: "B"},
            defending_players=["B"],
        )
        block_engine._begin_blocker_decisions()
        blocked = scenario.accepted_action(self, block_session.act,
            "pilot:B",
            {"a": "block", "blk": {blocker.ref: block_attacker.ref}},
        )
        block_item = next(
            item
            for item in block_engine.state.stack
            if item.semantic_key == block_program.key
        )
        self.assertEqual("creature.blocks", block_item.context["event"])
        self.assertEqual(blocker.ref, block_item.context["card"])
        self.assertIn("defender", block_item.context["keywords"])
        transition_log = next(
            event
            for event in reversed(block_engine.state.events)
            if event.code == "combat.block_transition"
        )
        self.assertIn(
            block_item.ref,
            transition_log.details["semantic_trigger_refs"],
        )

        becomes_session = self.session(121044, players=2)
        becomes_engine = becomes_session.engine
        becomes_engine.state.active_player = "A"
        becomes_engine.state.phase_index = 6
        becomes_engine.state.phase = "combat"
        becomes_engine.state.step = "declare_blockers"
        becomes_attacker = self.add_card(
            becomes_engine,
            seat="A",
            name="Typed Becomes Blocked Trigger Fixture",
            ref="becomes-blocked-attacker",
            zone="battlefield",
        )
        becomes_program = self.register_typed_event_trigger(
            becomes_engine, becomes_attacker
        )
        blocker_refs = [
            becomes_engine.create_token(
                "B",
                name=f"Becomes blocked witness {index}",
                characteristics={
                    "type_line": "Token Creature — Soldier",
                    "power": "1",
                    "toughness": "3",
                },
            )[0]
            for index in (1, 2)
        ]
        becomes_attacker.attacking = "B"
        becomes_engine.state.combat = CombatState(
            attackers_declared=True,
            had_attacking_creature=True,
            attackers={becomes_attacker.object_id: "B"},
            defending_players=["B"],
        )
        becomes_engine._begin_blocker_decisions()
        blockers = [
            becomes_engine._resolve_object("B", ref)
            for ref in blocker_refs
        ]
        becomes_result = scenario.accepted_action(self, becomes_session.act,
            "pilot:B",
            {
                "a": "block",
                "blk": {
                    blocker.ref: becomes_attacker.ref
                    for blocker in blockers
                },
            },
        )
        becomes_items = [
            item
            for item in becomes_engine.state.stack
            if item.semantic_key == becomes_program.key
        ]
        self.assertEqual(1, len(becomes_items))
        self.assertEqual(
            "creature.becomes_blocked",
            becomes_items[0].context["event"],
        )
        self.assertEqual(
            becomes_attacker.ref,
            becomes_items[0].context["card"],
        )

    def test_public_action_event_dispatch_mutant_is_killed(self):
        session = self.session(121048, players=4)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        observer = self.add_card(
            engine,
            seat="C",
            name="Typed Public Attack Trigger Fixture",
            ref="public-action-mutation-observer",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(engine, observer)
        attacker = self.add_card(
            engine,
            seat="A",
            name="Typed Self Attack Life Trigger Fixture",
            ref="public-action-mutation-attacker",
            zone="battlefield",
        )
        engine._issue_attackers()

        with patch.object(
            engine,
            "_dispatch_semantic_event",
            return_value=[],
        ):
            result = session.act(
                "pilot:A",
                {"a": "attack", "atk": {attacker.ref: "B"}},
            )

        self.assertTrue(result.ok, result.summary)
        self.assertFalse(
            any(item.semantic_key == program.key for item in engine.state.stack)
        )

    def test_cycling_trigger_uses_public_hand_snapshot(self):
        session = self.session(121042, players=4)
        engine = session.engine
        observer = self.add_card(
            engine,
            seat="B",
            name="Typed Public Cycling Trigger Fixture",
            ref="public-cycle-observer",
            zone="battlefield",
        )
        observer_program = self.register_typed_event_trigger(engine, observer)
        source = self.deck_card(engine, "A", "Xander's Lounge")
        engine.move_card(source.object_id, "hand", log=False)
        register_generated_programs(
            self.db,
            engine.semantics,
            (self.db.lookup(source.printed_name),),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        engine.state.players["A"].mana_pool["C"] = 3
        start_precombat_main(engine)
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()
        action_id = f"activate:{source.ref}:ab3"
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action_id})
        engine._stabilize()
        self.assertEqual("graveyard", source.zone)
        cycle_item = next(
            item
            for item in engine.state.stack
            if item.semantic_key == observer_program.key
        )
        self.assertEqual("card.cycled", cycle_item.context["event"])
        self.assertEqual(source.ref, cycle_item.context["card"])
        self.assertEqual("A", cycle_item.context["player"])
        self.assertEqual("cycling", cycle_item.context["cycling_kind"])
        serialized = json.dumps(cycle_item.context, sort_keys=True)
        self.assertNotIn(source.object_id, serialized)
        self.assertNotIn(source.logical_object_id, serialized)
        self.assertLess(
            next(
                index
                for index, item in enumerate(engine.state.stack)
                if item.kind == "activated_ability"
                and item.source_object_id == source.object_id
            ),
            engine.state.stack.index(cycle_item),
        )

    def test_typecycling_trigger_uses_public_hand_snapshot(self):
        session = self.session(121043, players=4)
        engine = session.engine
        observer = self.add_card(
            engine,
            seat="B",
            name="Typed Public Cycling Trigger Fixture",
            ref="public-typecycle-observer",
            zone="battlefield",
        )
        observer_program = self.register_typed_event_trigger(engine, observer)
        source = self.add_card(
            engine,
            seat="A",
            name="Ash Barrens",
            ref="public-typecycle-source",
            zone="hand",
        )
        register_generated_programs(
            self.db,
            engine.semantics,
            (self.db.by_oracle_id(source.oracle_id),),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        engine.state.players["A"].mana_pool["C"] = 1
        start_precombat_main(engine)
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()

        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": f"activate:{source.ref}:ab2"},
        )
        self.assertEqual("graveyard", source.zone)
        cycle_item = next(
            item
            for item in engine.state.stack
            if item.semantic_key == observer_program.key
        )
        self.assertEqual("card.cycled", cycle_item.context["event"])
        self.assertEqual(source.ref, cycle_item.context["card"])
        self.assertEqual("typecycling", cycle_item.context["cycling_kind"])

    def test_face_up_trigger_notifies_public_battlefield_sources(self):
        session = self.session(121045, players=4)
        engine = session.engine
        source = self.add_card(
            engine,
            seat="B",
            name="Typed Public Face Up Trigger Fixture",
            ref="public-face-up-source",
            zone="hand",
        )
        program = self.register_typed_event_trigger(engine, source)
        register_generated_programs(
            self.db,
            engine.semantics,
            (self.db.by_oracle_id(source.oracle_id),),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        engine.state.players["B"].mana_pool["C"] = 4
        start_precombat_main(engine, "B")
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.permissions.invalidate_current()
        engine._grant_priority("B")
        engine.pump()
        cast_action = next(
            value
            for value in engine._priority_action_hints("B")["actions"]
            if value["id"] == f"cast-morph:{source.ref}"
        )
        result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": cast_action["id"]})
        for _ in range(12):
            if source.zone != "stack":
                break
            principal = session.pending_principals()[0]
            result = scenario.accepted_action(self, session.act, principal, {"action_id": "pass"})
        self.assertEqual("battlefield", source.zone)
        self.assertTrue(source.face_down)
        action = next(
            value
            for value in engine._priority_action_hints("B")["actions"]
            if value["id"] == f"turn-face-up:{source.ref}"
        )

        result = scenario.accepted_action(self, session.act, "pilot:B", {"action_id": action["id"]})
        self.assertFalse(source.face_down)
        item = next(
            value
            for value in engine.state.stack
            if value.semantic_key == program.key
        )
        self.assertEqual("permanent.turned_face_up", item.context["event"])
        self.assertEqual(source.ref, item.context["card"])
        self.assertEqual("B", item.context["controller"])

    def test_public_zone_trigger_uses_sealed_entry_power(self):
        session = self.session(121046, players=4)
        engine = session.engine
        observer = self.add_card(
            engine,
            seat="A",
            name="Typed Public Power Entry Trigger Fixture",
            ref="public-power-observer",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(engine, observer)

        engine.create_token(
            "A",
            name="Low-power entry witness",
            characteristics={
                "type_line": "Token Creature — Beast",
                "power": "2",
                "toughness": "2",
            },
        )
        engine._stabilize()
        self.assertFalse(
            any(item.semantic_key == program.key for item in engine.state.stack)
        )

        high_ref = engine.create_token(
            "A",
            name="High-power entry witness",
            characteristics={
                "type_line": "Token Creature — Beast",
                "power": "3",
                "toughness": "3",
            },
        )[0]
        engine._stabilize()
        item = next(
            value
            for value in engine.state.stack
            if value.semantic_key == program.key
        )
        self.assertEqual("creature.enter", item.context["event"])
        self.assertEqual(high_ref, item.context["card"])
        self.assertEqual(3, item.context["power"])

    def test_public_damage_trigger_uses_committed_damage_occurrence(self):
        session = self.session(121047, players=4)
        engine = session.engine
        observer = self.add_card(
            engine,
            seat="A",
            name="Typed Public Damage Trigger Fixture",
            ref="public-damage-observer",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(engine, observer)
        source = self.add_card(
            engine,
            seat="A",
            name="Typed Self Attack Life Trigger Fixture",
            ref="public-damage-source",
            zone="battlefield",
        )

        resolve_damage_batch(
            engine,
            (
                damage_proposal(
                    engine,
                    proposal_id="public-damage:noncombat",
                    actor="A",
                    source_ref=source.ref,
                    target="B",
                    amount=1,
                    combat=False,
                    reason="public damage negative witness",
                ),
            ),
        )
        engine._stabilize()
        self.assertFalse(
            any(item.semantic_key == program.key for item in engine.state.stack)
        )

        resolve_damage_batch(
            engine,
            (
                damage_proposal(
                    engine,
                    proposal_id="public-damage:combat",
                    actor="A",
                    source_ref=source.ref,
                    target="B",
                    amount=1,
                    combat=True,
                    reason="public damage positive witness",
                ),
            ),
        )
        engine._stabilize()
        item = next(
            value
            for value in engine.state.stack
            if value.semantic_key == program.key
        )
        self.assertEqual("damage.dealt", item.context["event"])
        self.assertEqual(source.ref, item.context["card"])
        self.assertEqual("A", item.context["source_controller"])
        self.assertEqual("B", item.context["target"])
        self.assertTrue(item.context["combat"])

    def test_public_action_occurrences_replay_exactly(self):
        session = self.session(121043, players=4)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        observer = self.add_card(
            engine,
            seat="A",
            name="Typed Public Attack Trigger Fixture",
            ref="public-replay-observer",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(engine, observer)
        attacker = self.add_card(
            engine,
            seat="A",
            name="Generic Creature Goblin Fixture",
            ref="public-replay-attacker",
            zone="battlefield",
        )
        engine._issue_attackers()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "B"}},
        )
        self.assertTrue(
            any(item.semantic_key == program.key for item in engine.state.stack)
        )
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "typed-public-action-trigger")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_attachment_attack_binding_uses_current_relation_and_ability(self):
        session = self.session(121070, players=4)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        attacker = self.add_card(
            engine,
            seat="A",
            name="Generic Creature Goblin Fixture",
            ref="attachment-attack-witness",
            zone="battlefield",
        )
        sources = []
        programs = []
        for seat, suffix in (("A", "active"), ("C", "nonactive")):
            source = self.add_card(
                engine,
                seat=seat,
                name="Generic Equipped Attack Draw Trigger Fixture",
                ref=f"attachment-attack-{suffix}",
                zone="battlefield",
            )
            sources.append(source)
            programs.append(self.register_typed_event_trigger(engine, source))
            attach_objects(
                engine.state.cards,
                source,
                attacker,
                source_timestamp=engine._next_zone_timestamp(),
            )
        muted = self.add_card(
            engine,
            seat="D",
            name="Generic Equipped Attack Draw Trigger Fixture",
            ref="attachment-attack-muted",
            zone="battlefield",
        )
        muted_program = self.register_typed_event_trigger(engine, muted)
        attach_objects(
            engine.state.cards,
            muted,
            attacker,
            source_timestamp=engine._next_zone_timestamp(),
        )
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="fixture:remove-attachment-trigger",
                source_id="fixture:remove-attachment-trigger-owner",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(
                    ContinuousObjectIdentity(
                        object_id=muted.object_id,
                        logical_object_id=muted.logical_object_id,
                    ),
                ),
            ),
        )
        self.assertEqual(
            [],
            engine._effective_card_data(muted)["ability_fragments"],
        )
        engine._issue_attackers()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        declared = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "B"}},
        )
        items = [
            item
            for item in engine.state.stack
            if item.semantic_key in {
                programs[0].key,
                programs[1].key,
                muted_program.key,
            }
        ]
        self.assertEqual(["A", "C"], [item.controller for item in items])
        self.assertEqual(
            {source.object_id for source in sources},
            {item.source_object_id for item in items},
        )
        self.assertTrue(
            all(item.context["card"] == attacker.ref for item in items)
        )
        for seat in engine.active_seats:
            packet_text = json.dumps(
                session.packet(f"pilot:{seat}", full=True),
                sort_keys=True,
            )
            for source in (*sources, muted):
                self.assertNotIn(source.object_id, packet_text)
                self.assertNotIn(source.logical_object_id, packet_text)

        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "attachment-attack-trigger")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_equipped_attack_mill_composes_with_attachment_and_zone_owner(self):
        session = self.session(121080, players=4)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        attacker = self.add_card(
            engine,
            seat="A",
            name="Generic Creature Goblin Fixture",
            ref="attachment-mill-attacker",
            zone="battlefield",
        )
        equipment = self.add_card(
            engine,
            seat="A",
            name="Generic Equipped Attack Mill Trigger Fixture",
            ref="attachment-mill-equipment",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(engine, equipment)
        attach_objects(
            engine.state.cards,
            equipment,
            attacker,
            source_timestamp=engine._next_zone_timestamp(),
        )
        top_objects = [
            engine.state.cards[object_id]
            for object_id in engine.state.players["A"].zones["library"][-2:]
        ]
        engine._issue_attackers()

        declared = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "B"}},
        )
        item = next(
            item
            for item in engine.state.stack
            if item.semantic_key == program.key
        )
        self.assertEqual(attacker.ref, item.context["card"])
        self.resolve_top(engine)
        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        projector = StateProjector(self.db, engine.state)
        self.assertIsNotNone(projector._decision("pilot:A"))
        for seat in ("B", "C", "D"):
            self.assertIsNone(projector._decision(f"pilot:{seat}"))
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        applied = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "choice": "apply",
                "reason": "Apply the represented attached attack Mill effect.",
            },
        )
        self.assertEqual(
            ["graveyard", "graveyard"],
            [card.zone for card in top_objects],
        )
        self.assertEqual(attacker.object_id, equipment.attached_to)
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "attachment-attack-mill")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_attachment_damage_and_death_bindings_use_current_and_lki_relations(
        self,
    ):
        damage_session = self.session(121071, players=4)
        damage_engine = damage_session.engine
        damage_source = self.add_card(
            damage_engine,
            seat="A",
            name="Typed Self Attack Life Trigger Fixture",
            ref="attachment-damage-witness",
            zone="battlefield",
        )
        aura = self.add_card(
            damage_engine,
            seat="A",
            name="Generic Enchanted Damage Draw Trigger Fixture",
            ref="attachment-damage-aura",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(damage_engine, aura)
        attach_objects(
            damage_engine.state.cards,
            aura,
            damage_source,
            source_timestamp=damage_engine._next_zone_timestamp(),
        )
        for target in ("A", "B"):
            resolve_damage_batch(
                damage_engine,
                (
                    damage_proposal(
                        damage_engine,
                        proposal_id=f"attachment-damage:{target}",
                        actor="A",
                        source_ref=damage_source.ref,
                        target=target,
                        amount=1,
                        combat=False,
                        reason="attachment event predicate witness",
                    ),
                ),
            )
            damage_engine._stabilize()
        damage_items = [
            item
            for item in damage_engine.state.stack
            if item.semantic_key == program.key
        ]
        self.assertEqual(1, len(damage_items))
        self.assertEqual("B", damage_items[0].context["target"])
        self.assertEqual(damage_source.ref, damage_items[0].context["source"])

        death_session = self.session(121072)
        death_engine = death_session.engine
        first = self.add_card(
            death_engine,
            seat="A",
            name="Typed Self Attack Life Trigger Fixture",
            ref="attachment-death-first",
            zone="battlefield",
        )
        second = self.add_card(
            death_engine,
            seat="A",
            name="Typed Self Attack Life Trigger Fixture",
            ref="attachment-death-second",
            zone="battlefield",
        )
        death_aura = self.add_card(
            death_engine,
            seat="A",
            name="Generic Enchanted Death Life Trigger Fixture",
            ref="attachment-death-aura",
            zone="battlefield",
        )
        death_program = self.register_typed_event_trigger(
            death_engine,
            death_aura,
        )
        attach_objects(
            death_engine.state.cards,
            death_aura,
            first,
            source_timestamp=death_engine._next_zone_timestamp(),
        )
        attach_objects(
            death_engine.state.cards,
            death_aura,
            second,
            source_timestamp=death_engine._next_zone_timestamp(),
        )

        death_engine.move_card(
            first.object_id,
            "graveyard",
            reason="detached death negative witness",
            semantic_events=True,
        )
        self.assertFalse(
            any(
                item.semantic_key == death_program.key
                for item in death_engine.state.stack
            )
        )
        self.assertFalse(
            any(
                item.semantic_key == death_program.key
                for batch in death_engine.state.pending_trigger_batches
                for item in batch.items
            )
        )
        death_engine.move_card(
            second.object_id,
            "graveyard",
            reason="attachment LKI death witness",
            semantic_events=True,
        )
        death_engine._stabilize()
        matching_items = [
            item
            for item in death_engine.state.stack
            if item.semantic_key == death_program.key
        ] + [
            item
            for batch in death_engine.state.pending_trigger_batches
            for item in batch.items
            if item.semantic_key == death_program.key
        ]
        self.assertEqual(1, len(matching_items))
        item = matching_items[0]
        self.assertEqual(second.ref, item.context["card"])
        self.assertIn(death_aura.ref, item.context["attachments"])
        self.assertNotIn(death_aura.object_id, item.context["attachments"])

    def test_closed_zone_event_predicates_use_lki_and_batching(self):
        enchantment_session = self.session(121073)
        enchantment_engine = enchantment_session.engine
        enchantment_observer = self.add_card(
            enchantment_engine,
            seat="A",
            name="Generic Enchantment Graveyard Draw Trigger Fixture",
            ref="controlled-enchantment-observer",
            zone="battlefield",
        )
        enchantment_program = self.register_typed_event_trigger(
            enchantment_engine,
            enchantment_observer,
        )
        opponent_controlled = self.add_card(
            enchantment_engine,
            seat="A",
            controller="B",
            name="Generic Enchanted Death Life Trigger Fixture",
            ref="opponent-controlled-enchantment",
            zone="battlefield",
        )
        controlled = self.add_card(
            enchantment_engine,
            seat="B",
            controller="A",
            name="Generic Enchanted Death Life Trigger Fixture",
            ref="controlled-enchantment",
            zone="battlefield",
        )
        enchantment_engine.move_card(
            opponent_controlled.object_id,
            "graveyard",
            reason="previous-controller negative witness",
            semantic_events=True,
        )
        self.assertFalse(enchantment_engine.state.pending_trigger_batches)
        enchantment_engine.move_card(
            controlled.object_id,
            "graveyard",
            reason="previous-controller positive witness",
            semantic_events=True,
        )
        enchantment_items = [
            item
            for batch in enchantment_engine.state.pending_trigger_batches
            for item in batch.items
            if item.source_ability_id == enchantment_program.key
        ]
        self.assertEqual(1, len(enchantment_items))
        self.assertEqual(
            "A",
            enchantment_items[0].event_facts["previous_controller"],
        )
        self.assertIn(
            "enchantment",
            enchantment_items[0].event_facts["types"],
        )

        death_session = self.session(121074)
        death_engine = death_session.engine
        death_observer = self.add_card(
            death_engine,
            seat="A",
            name="Generic Creature Or Artifact Death Drain Trigger Fixture",
            ref="creature-artifact-death-observer",
            zone="battlefield",
        )
        death_program = self.register_typed_event_trigger(
            death_engine,
            death_observer,
        )
        nonqualifying = self.add_card(
            death_engine,
            seat="A",
            name="Generic Enchanted Death Life Trigger Fixture",
            ref="nonartifact-death-witness",
            zone="battlefield",
        )
        artifact = self.add_card(
            death_engine,
            seat="A",
            name="Generic Equipped Attack Draw Trigger Fixture",
            ref="noncreature-artifact-death-witness",
            zone="battlefield",
        )
        death_engine.move_card(
            nonqualifying.object_id,
            "graveyard",
            reason="noncreature nonartifact negative witness",
            semantic_events=True,
        )
        self.assertFalse(death_engine.state.pending_trigger_batches)
        death_engine.move_card(
            artifact.object_id,
            "graveyard",
            reason="noncreature artifact positive witness",
            semantic_events=True,
        )
        artifact_items = [
            item
            for batch in death_engine.state.pending_trigger_batches
            for item in batch.items
            if item.source_ability_id == death_program.key
        ]
        self.assertEqual(1, len(artifact_items))
        self.assertEqual(
            "permanent.graveyard",
            artifact_items[0].normalized_event_id,
        )
        self.assertIn("artifact", artifact_items[0].event_facts["types"])

        batch_session = self.session(121075)
        batch_engine = batch_session.engine
        batch_observer = self.add_card(
            batch_engine,
            seat="A",
            name="Generic Graveyard Departure Spirit Trigger Fixture",
            ref="graveyard-departure-observer",
            zone="battlefield",
        )
        batch_program = self.register_typed_event_trigger(
            batch_engine,
            batch_observer,
        )
        creatures = [
            self.add_card(
                batch_engine,
                seat="A",
                name="Typed Self Attack Life Trigger Fixture",
                ref=f"graveyard-departure-{index}",
                zone="graveyard",
            )
            for index in (1, 2)
        ]
        noncreature = self.add_card(
            batch_engine,
            seat="A",
            name="Generic Equipped Attack Draw Trigger Fixture",
            ref="graveyard-departure-noncreature",
            zone="graveyard",
        )

        batch_engine._move_cards_simultaneously(
            tuple(
                (card.object_id, "exile")
                for card in (*creatures, noncreature)
            ),
            reason="one-or-more graveyard departure witness",
        )
        batch_engine._stabilize()

        batch_items = [
            item
            for item in batch_engine.state.stack
            if item.semantic_key == batch_program.key
        ]
        self.assertEqual(1, len(batch_items))
        self.assertEqual("card.leave_graveyard", batch_items[0].context["event"])
        self.assertIn(
            "one_or_more_aggregation_id",
            batch_items[0].context,
        )
        before_tokens = {
            card.object_id
            for card in batch_engine.state.cards.values()
            if card.is_token and card.zone == "battlefield"
        }
        self.resolve_top(batch_engine)
        created = [
            card
            for card in batch_engine.state.cards.values()
            if card.is_token
            and card.zone == "battlefield"
            and card.object_id not in before_tokens
        ]
        self.assertEqual(1, len(created))
        self.assertEqual("Spirit Token", created[0].printed_name)

    def test_attack_batch_trigger_is_once_per_declaration_and_replays(self):
        session = self.session(121081, players=4)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        observer = self.add_card(
            engine,
            seat="A",
            name="Generic Attack Batch Draw Trigger Fixture",
            ref="attack-batch-observer",
            zone="battlefield",
        )
        other_observer = self.add_card(
            engine,
            seat="C",
            name="Generic Attack Batch Draw Trigger Fixture",
            ref="attack-batch-other-observer",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(engine, observer)
        self.register_typed_event_trigger(engine, other_observer)
        attackers = [
            self.add_card(
                engine,
                seat="A",
                name="Generic Creature Goblin Fixture",
                ref=f"attack-batch-attacker-{index}",
                zone="battlefield",
            )
            for index in (1, 2)
        ]
        engine._issue_attackers()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        declared = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "a": "attack",
                "atk": {card.ref: "B" for card in attackers},
            },
        )
        items = [
            item
            for item in engine.state.stack
            if item.semantic_key == program.key
        ]
        self.assertEqual(1, len(items))
        self.assertEqual(observer.object_id, items[0].source_object_id)
        self.assertEqual(2, items[0].context["attacker_count"])
        self.assertIn("one_or_more_aggregation_id", items[0].context)
        self.assertFalse(
            any(item.source_object_id == other_observer.object_id for item in items)
        )
        for seat in engine.active_seats:
            packet_text = json.dumps(
                session.packet(f"pilot:{seat}", full=True),
                sort_keys=True,
            )
            for card in (observer, other_observer, *attackers):
                self.assertNotIn(card.object_id, packet_text)
                self.assertNotIn(card.logical_object_id, packet_text)
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "attack-batch-trigger")
        self.assertEqual(expected_hash, replay["final_state_hash"])

        negative_session = self.session(121082)
        negative_engine = negative_session.engine
        negative_engine.state.active_player = "A"
        negative_engine.state.phase_index = 5
        negative_engine.state.phase = "combat"
        negative_engine.state.step = "declare_attackers"
        negative_engine.state.combat = CombatState()
        negative_observer = self.add_card(
            negative_engine,
            seat="A",
            name="Generic Attack Batch Draw Trigger Fixture",
            ref="attack-batch-negative-observer",
            zone="battlefield",
        )
        negative_program = self.register_typed_event_trigger(
            negative_engine,
            negative_observer,
        )
        attacker = self.add_card(
            negative_engine,
            seat="A",
            name="Generic Creature Goblin Fixture",
            ref="attack-batch-negative-attacker",
            zone="battlefield",
        )
        negative_engine._issue_attackers()
        result = scenario.accepted_action(self, negative_session.act,
            "pilot:A",
            {"a": "attack", "atk": {attacker.ref: "B"}},
        )
        self.assertFalse(
            any(
                item.semantic_key == negative_program.key
                for item in negative_engine.state.stack
            )
        )

    def test_sacrifice_and_discard_predicates_use_committed_lki(self):
        sacrifice_session = self.session(121083, players=4)
        sacrifice_engine = sacrifice_session.engine
        clue_observer = self.add_card(
            sacrifice_engine,
            seat="A",
            name="Generic Clue Sacrifice Life Trigger Fixture",
            ref="clue-sacrifice-observer",
            zone="battlefield",
        )
        clue_program = self.register_typed_event_trigger(
            sacrifice_engine,
            clue_observer,
        )
        ordinary_artifact = self.add_card(
            sacrifice_engine,
            seat="A",
            name="Generic Equipped Attack Draw Trigger Fixture",
            ref="nonclue-sacrifice-witness",
            zone="battlefield",
        )
        sacrifice_engine.move_card(
            ordinary_artifact.object_id,
            "graveyard",
            reason="non-Clue sacrifice negative witness",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        self.assertFalse(
            any(
                item.semantic_key == clue_program.key
                for batch in sacrifice_engine.state.pending_trigger_batches
                for item in batch.items
            )
        )
        clue_ref = sacrifice_engine.create_token(
            "A",
            name="Clue",
            characteristics={"type_line": "Token Artifact — Clue"},
        )[0]
        clue = sacrifice_engine._resolve_object("A", clue_ref)
        before_life = sacrifice_engine.state.players["A"].life
        sacrifice_engine.move_card(
            clue.object_id,
            "graveyard",
            reason="Clue sacrifice positive witness",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        sacrifice_engine._stabilize()
        clue_item = next(
            item
            for item in sacrifice_engine.state.stack
            if item.semantic_key == clue_program.key
        )
        self.assertEqual("permanent.sacrificed", clue_item.context["event"])
        self.assertEqual("A", clue_item.context["previous_controller"])
        self.assertIn("clue", clue_item.context["subtypes"])
        self.resolve_top(sacrifice_engine)
        self.assertEqual(before_life + 1, sacrifice_engine.state.players["A"].life)

        apnap_session = self.session(121084, players=4)
        apnap_engine = apnap_session.engine
        apnap_engine.state.active_player = "A"
        observers = [
            self.add_card(
                apnap_engine,
                seat=seat,
                name="Generic Player Sacrifice Draw Trigger Fixture",
                ref=f"player-sacrifice-observer-{seat}",
                zone="battlefield",
            )
            for seat in ("A", "C")
        ]
        apnap_program = self.register_typed_event_trigger(
            apnap_engine,
            observers[0],
        )
        self.register_typed_event_trigger(apnap_engine, observers[1])
        permanent = self.add_card(
            apnap_engine,
            seat="B",
            name="Generic Equipped Attack Draw Trigger Fixture",
            ref="player-sacrifice-witness",
            zone="battlefield",
        )
        apnap_engine.move_card(
            permanent.object_id,
            "graveyard",
            reason="player sacrifice APNAP witness",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        apnap_engine._stabilize()
        apnap_items = [
            item
            for item in apnap_engine.state.stack
            if item.semantic_key == apnap_program.key
        ]
        self.assertEqual(["A", "C"], [item.controller for item in apnap_items])

        discard_session = self.session(121085)
        discard_engine = discard_session.engine
        discard_observer = self.add_card(
            discard_engine,
            seat="A",
            name="Generic Discard Land Treasure Trigger Fixture",
            ref="discard-land-observer",
            zone="battlefield",
        )
        discard_program = self.register_typed_event_trigger(
            discard_engine,
            discard_observer,
        )
        nonland = self.add_card(
            discard_engine,
            seat="A",
            name="Generic Equipped Attack Draw Trigger Fixture",
            ref="discard-nonland-witness",
            zone="hand",
        )
        discard_engine.move_card(
            nonland.object_id,
            "graveyard",
            reason="nonland discard negative witness",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.DISCARD,
        )
        self.assertFalse(
            any(
                item.semantic_key == discard_program.key
                for batch in discard_engine.state.pending_trigger_batches
                for item in batch.items
            )
        )
        land = self.add_card(
            discard_engine,
            seat="A",
            name="Generic Untapped Land Entry Draw Trigger Fixture",
            ref="discard-land-witness",
            zone="hand",
        )
        discard_engine.move_card(
            land.object_id,
            "graveyard",
            reason="land discard positive witness",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.DISCARD,
        )
        discard_engine._stabilize()
        discard_item = next(
            item
            for item in discard_engine.state.stack
            if item.semantic_key == discard_program.key
        )
        self.assertEqual("card.discarded", discard_item.context["event"])
        self.assertIn("land", discard_item.context["types"])
        for seat in discard_engine.active_seats:
            packet_text = json.dumps(
                discard_session.packet(f"pilot:{seat}", full=True),
                sort_keys=True,
            )
            self.assertNotIn(land.object_id, packet_text)
            self.assertNotIn(land.logical_object_id, packet_text)

    def test_normalized_batch_predicates_share_damage_zone_and_token_owners(self):
        session = self.session(121086, players=4)
        engine = session.engine
        damage_observer = self.add_card(
            engine,
            seat="A",
            name="Generic Combat Damage Batch Treasure Trigger Fixture",
            ref="damage-batch-observer",
            zone="battlefield",
        )
        damage_program = self.register_typed_event_trigger(
            engine,
            damage_observer,
        )
        token_observer = self.add_card(
            engine,
            seat="A",
            name="Generic Token Entry Life Trigger Fixture",
            ref="token-entry-observer",
            zone="battlefield",
        )
        token_program = self.register_typed_event_trigger(engine, token_observer)
        sources = [
            self.add_card(
                engine,
                seat="A",
                name="Typed Self Attack Life Trigger Fixture",
                ref=f"damage-batch-source-{index}",
                zone="battlefield",
            )
            for index in (1, 2)
        ]
        resolve_damage_batch(
            engine,
            tuple(
                damage_proposal(
                    engine,
                    proposal_id=f"damage-batch:{index}",
                    actor="A",
                    source_ref=source.ref,
                    target=target,
                    amount=1,
                    combat=True,
                    reason="one-or-more combat damage witness",
                )
                for index, (source, target) in enumerate(
                    zip(sources, ("B", "C"), strict=True),
                    start=1,
                )
            ),
        )
        engine._stabilize()
        self.assertEqual("trigger.order", engine.state.pending_decision.kind)
        trigger_refs = [
            item["id"]
            for item in engine.state.pending_decision.payload_by_actor["A"][
                "triggers"
            ]
        ]
        ordered = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "order", "triggers": trigger_refs},
        )
        damage_items = [
            item
            for item in engine.state.stack
            if item.semantic_key == damage_program.key
        ]
        self.assertEqual(2, len(damage_items))
        self.assertEqual(
            {"B", "C"},
            {item.context["player"] for item in damage_items},
        )
        self.assertEqual(
            2,
            len(
                {
                    item.context["one_or_more_aggregation_id"]
                    for item in damage_items
                }
            ),
        )
        life_before = {
            seat: engine.state.players[seat].life for seat in engine.active_seats
        }
        for _index in range(2):
            self.resolve_top(engine)
            token_items = [
                item
                for item in engine.state.stack
                if item.semantic_key == token_program.key
            ]
            self.assertEqual(1, len(token_items))
            self.assertTrue(token_items[0].context["token"])
            self.assertIn(
                "one_or_more_aggregation_id",
                token_items[0].context,
            )
            self.resolve_top(engine)
        self.assertFalse(
            any(
                item.semantic_key in {damage_program.key, token_program.key}
                for item in engine.state.stack
            )
        )
        self.assertEqual(life_before["A"] + 2, engine.state.players["A"].life)
        for seat in ("B", "C", "D"):
            self.assertEqual(
                life_before[seat] - 2,
                engine.state.players[seat].life,
            )

        graveyard_session = self.session(121087)
        graveyard_engine = graveyard_session.engine
        graveyard_engine.state.active_player = "A"
        observer = self.add_card(
            graveyard_engine,
            seat="A",
            name="Generic Card Departure Life Trigger Fixture",
            ref="card-departure-observer",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(graveyard_engine, observer)
        cards = [
            self.add_card(
                graveyard_engine,
                seat="A",
                name="Generic Equipped Attack Draw Trigger Fixture",
                ref=f"card-departure-{index}",
                zone="graveyard",
            )
            for index in (1, 2)
        ]
        graveyard_engine._move_cards_simultaneously(
            tuple((card.object_id, "exile") for card in cards),
            reason="one-or-more card departure witness",
        )
        graveyard_engine._stabilize()
        items = [
            item
            for item in graveyard_engine.state.stack
            if item.semantic_key == program.key
        ]
        self.assertEqual(1, len(items))
        self.assertEqual("card.leave_graveyard", items[0].context["event"])
        self.assertEqual("A", items[0].context["owner"])

    def test_combat_damage_batch_scope_preserves_temporal_apnap_and_replay(self):
        same_session = self.session(121_094, players=4)
        same_engine = same_session.engine
        observer = self.add_card(
            same_engine,
            seat="A",
            name="Generic Combat Damage Batch Treasure Trigger Fixture",
            ref="same-player-observer",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(same_engine, observer)
        same_sources = [
            self.add_card(
                same_engine,
                seat="A",
                name="Typed Self Attack Life Trigger Fixture",
                ref=f"same-player-source-{index}",
                zone="battlefield",
            )
            for index in (1, 2)
        ]
        resolve_damage_batch(
            same_engine,
            tuple(
                damage_proposal(
                    same_engine,
                    proposal_id=f"same-player:{index}",
                    actor="A",
                    source_ref=source.ref,
                    target="B",
                    amount=1,
                    combat=True,
                    reason="same damaged player batch witness",
                )
                for index, source in enumerate(same_sources, start=1)
            ),
        )
        same_engine._stabilize()
        same_items = [
            item
            for item in same_engine.state.stack
            if item.semantic_key == program.key
        ]
        self.assertEqual(1, len(same_items))
        first_aggregation = same_items[0].context[
            "one_or_more_aggregation_id"
        ]
        resolve_damage_batch(
            same_engine,
            (
                damage_proposal(
                    same_engine,
                    proposal_id="separate-occurrence",
                    actor="A",
                    source_ref=same_sources[0].ref,
                    target="B",
                    amount=1,
                    combat=True,
                    reason="separate damage occurrence witness",
                ),
            ),
        )
        same_engine._stabilize()
        same_items = [
            item
            for item in same_engine.state.stack
            if item.semantic_key == program.key
        ]
        self.assertEqual(2, len(same_items))
        aggregation_ids = {
            item.context["one_or_more_aggregation_id"]
            for item in same_items
        }
        self.assertEqual(2, len(aggregation_ids))
        self.assertIn(first_aggregation, aggregation_ids)

        prevented_session = self.session(121_095, players=4)
        prevented_engine = prevented_session.engine
        prevented_observer = self.add_card(
            prevented_engine,
            seat="A",
            name="Generic Combat Damage Batch Treasure Trigger Fixture",
            ref="prevented-observer",
            zone="battlefield",
        )
        prevented_program = self.register_typed_event_trigger(
            prevented_engine,
            prevented_observer,
        )
        prevented_sources = [
            self.add_card(
                prevented_engine,
                seat="A",
                name="Typed Self Attack Life Trigger Fixture",
                ref=f"prevented-source-{index}",
                zone="battlefield",
            )
            for index in (1, 2)
        ]
        prevented_engine.state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id="prevent-player-b",
                source_id="fixture:prevent-player-b",
                controller="B",
                subject=DamageSubject(ref="B", kind="player", controller="B"),
                mode=PreventionMode.AMOUNT,
                remaining=1,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=prevented_engine.state.turn_sequence,
            )
        )
        resolve_damage_batch(
            prevented_engine,
            tuple(
                damage_proposal(
                    prevented_engine,
                    proposal_id=f"prevented-recipient:{target}",
                    actor="A",
                    source_ref=source.ref,
                    target=target,
                    amount=1,
                    combat=True,
                    reason="fully prevented recipient witness",
                )
                for source, target in zip(
                    prevented_sources,
                    ("B", "C"),
                    strict=True,
                )
            ),
        )
        prevented_engine._stabilize()
        prevented_items = [
            item
            for item in prevented_engine.state.stack
            if item.semantic_key == prevented_program.key
        ]
        self.assertEqual(1, len(prevented_items))
        self.assertEqual("C", prevented_items[0].context["player"])

        step_session = self.session(121_096, players=4)
        step_engine = step_session.engine
        step_observer = self.add_card(
            step_engine,
            seat="A",
            name="Generic Combat Damage Batch Treasure Trigger Fixture",
            ref="damage-step-observer",
            zone="battlefield",
        )
        step_program = self.register_typed_event_trigger(
            step_engine,
            step_observer,
        )
        step_source = self.add_card(
            step_engine,
            seat="A",
            name="Typed Self Attack Life Trigger Fixture",
            ref="damage-step-source",
            zone="battlefield",
        )
        for damage_step, first_strike in ((1, True), (2, False)):
            resolve_damage_batch(
                step_engine,
                (
                    damage_proposal(
                        step_engine,
                        proposal_id=f"combat-step:{damage_step}",
                        actor="A",
                        source_ref=step_source.ref,
                        target="B",
                        amount=1,
                        combat=True,
                        damage_step=damage_step,
                        first_strike_step=first_strike,
                        reason="separate combat damage step witness",
                    ),
                ),
            )
            step_engine._stabilize()
        step_items = [
            item
            for item in step_engine.state.stack
            if item.semantic_key == step_program.key
        ]
        self.assertEqual(2, len(step_items))
        self.assertEqual(
            {True, False},
            {item.context["first_strike_step"] for item in step_items},
        )
        self.assertEqual(
            2,
            len(
                {
                    item.context["one_or_more_aggregation_id"]
                    for item in step_items
                }
            ),
        )

        apnap_session = self.session(121_097, players=4)
        apnap_engine = apnap_session.engine
        # Exercise the explicit order command retained by older game records.
        apnap_engine.state.config.identical_trigger_order_version = None
        apnap_engine.state.active_player = "A"
        observer_a = self.add_card(
            apnap_engine,
            seat="A",
            name="Generic Combat Damage Batch Treasure Trigger Fixture",
            ref="apnap-observer-a",
            zone="battlefield",
        )
        observer_c = self.add_card(
            apnap_engine,
            seat="C",
            name="Generic Combat Damage Batch Treasure Trigger Fixture",
            ref="apnap-observer-c",
            zone="battlefield",
        )
        apnap_program = self.register_typed_event_trigger(
            apnap_engine,
            observer_a,
        )
        self.register_typed_event_trigger(apnap_engine, observer_c)
        multiplier = self.add_card(
            apnap_engine,
            seat="A",
            name="Generic Chosen Rogue Trigger Multiplier Fixture",
            ref="apnap-trigger-multiplier",
            zone="battlefield",
        )
        multiplier.annotations["chosen_creature_type"] = "Rogue"
        register_generated_programs(
            self.db,
            apnap_engine.semantics,
            (self.db.by_oracle_id(multiplier.oracle_id),),
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        source_a = self.add_card(
            apnap_engine,
            seat="A",
            name="Typed Self Attack Life Trigger Fixture",
            ref="apnap-damage-source-a",
            zone="battlefield",
        )
        source_c = self.add_card(
            apnap_engine,
            seat="C",
            name="Typed Self Attack Life Trigger Fixture",
            ref="apnap-damage-source-c",
            zone="battlefield",
        )
        resolve_damage_batch(
            apnap_engine,
            (
                damage_proposal(
                    apnap_engine,
                    proposal_id="apnap-damage-a",
                    actor="A",
                    source_ref=source_a.ref,
                    target="B",
                    amount=1,
                    combat=True,
                    reason="APNAP damage batch witness",
                ),
                damage_proposal(
                    apnap_engine,
                    proposal_id="apnap-damage-c",
                    actor="C",
                    source_ref=source_c.ref,
                    target="D",
                    amount=1,
                    combat=True,
                    reason="APNAP damage batch witness",
                ),
            ),
        )
        apnap_engine._stabilize()
        self.assertEqual("trigger.order", apnap_engine.state.pending_decision.kind)
        apnap_session.initial_checkpoint = checkpoint_envelope(
            apnap_engine.state
        )
        apnap_session.commands.clear()
        apnap_session.decisions.clear()
        refs = [
            item["id"]
            for item in apnap_engine.state.pending_decision.payload_by_actor[
                "A"
            ]["triggers"]
        ]
        ordered = scenario.accepted_action(self, apnap_session.act,
            "pilot:A",
            {"action_id": "order", "triggers": refs},
        )
        apnap_items = [
            item
            for item in apnap_engine.state.stack
            if item.semantic_key == apnap_program.key
        ]
        self.assertEqual(3, len(apnap_items))
        self.assertEqual(
            ["A", "A", "C"],
            [item.controller for item in apnap_items],
        )
        self.assertEqual(
            {observer_a.object_id, observer_c.object_id},
            {item.source_object_id for item in apnap_items},
        )
        self.assertEqual(
            1,
            sum(
                "additional_trigger_source" in item.context
                for item in apnap_items
            ),
        )
        tokens_before = sum(
            card.is_token and card.zone == "battlefield"
            for card in apnap_engine.state.cards.values()
        )
        for _index in range(40):
            if not apnap_engine.state.stack:
                break
            principal = apnap_session.pending_principals()[0]
            passed = scenario.accepted_action(self, apnap_session.act, principal, {"action_id": "pass"})
        self.assertFalse(apnap_engine.state.stack)
        tokens_after = sum(
            card.is_token and card.zone == "battlefield"
            for card in apnap_engine.state.cards.values()
        )
        self.assertEqual(tokens_before + 3, tokens_after)
        expected_hash = authoritative_state_hash(apnap_engine.state)
        replay = assert_saved_fixture_replay(self, apnap_session, "damage-batch-apnap-replay")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_public_any_target_activation_cost_triggers_impulse_access(self):
        session = self.session(121090, players=4)
        engine = session.engine
        source = self.add_card(
            engine,
            seat="A",
            name="Generic Discard Damage Impulse Trigger Fixture",
            ref="discard-damage-impulse-source",
            zone="battlefield",
        )
        record = self.db.by_oracle_id(source.oracle_id)
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="trusted",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_effect_programs=True,
        )
        trigger_program = next(
            program
            for program in engine.semantics.programs_for_oracle(
                source.oracle_id,
                active_zone="battlefield",
            )
            if program.event == "card.discarded"
        )
        land = self.add_card(
            engine,
            seat="A",
            name="Generic Untapped Land Entry Draw Trigger Fixture",
            ref="discard-damage-impulse-land",
            zone="hand",
        )
        top_id = engine.state.players["A"].zones["library"][-1]
        top_card = engine.state.cards[top_id]
        life_before = engine.state.players["B"].life
        start_precombat_main(engine)
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.pending_decision = None
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.pump()
        ability = next(
            item
            for item in engine._activated_abilities(source)
            if item.choices and item.choices[0].zone == "hand"
        )
        action_id = f"activate:{source.ref}:{ability.ability_id}"
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": action_id,
                "cost_cards": [land.ref],
                "targets": ["B"],
            },
        )
        self.assertEqual("graveyard", land.zone)
        trigger = next(
            item
            for item in engine.state.stack
            if item.semantic_key == trigger_program.key
        )
        activated = next(
            item
            for item in engine.state.stack
            if item.kind == "activated_ability"
            and item.source_object_id == source.object_id
        )
        self.assertLess(
            engine.state.stack.index(activated),
            engine.state.stack.index(trigger),
        )
        self.assertEqual("card.discarded", trigger.context["event"])
        self.assertIn("land", trigger.context["types"])
        for _ in range(24):
            if not any(
                item.semantic_key == trigger_program.key
                for item in engine.state.stack
            ):
                break
            pass_current(session)
        self.assertEqual("exile", top_card.zone)
        permission = top_card.annotations["temporary_play_permission"]
        self.assertTrue(
            temporary_play_permission_is_current(
                engine.state,
                "A",
                top_card,
                permission,
            )
        )
        for _ in range(24):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertFalse(engine.state.stack)
        self.assertEqual(life_before - 2, engine.state.players["B"].life)
        for seat in engine.active_seats:
            packet_text = json.dumps(
                session.packet(f"pilot:{seat}", full=True),
                sort_keys=True,
            )
            for card in (source, land, top_card):
                self.assertNotIn(card.object_id, packet_text)
                self.assertNotIn(card.logical_object_id, packet_text)
        expected_hash = authoritative_state_hash(engine.state)
        replay = assert_saved_fixture_replay(self, session, "discard-damage-impulse-trigger")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_source_land_entry_predicate_uses_committed_tapped_state(self):
        negative_session = self.session(121088)
        negative_engine = negative_session.engine
        tapped_land = self.add_card(
            negative_engine,
            seat="A",
            name="Generic Untapped Land Entry Draw Trigger Fixture",
            ref="tapped-entry-land",
            zone="hand",
        )
        negative_program = self.register_typed_event_trigger(
            negative_engine,
            tapped_land,
        )
        negative_engine.move_card(
            tapped_land.object_id,
            "battlefield",
            tapped=True,
            reason="tapped entry negative witness",
            semantic_events=True,
        )
        self.assertFalse(
            any(
                item.semantic_key == negative_program.key
                for batch in negative_engine.state.pending_trigger_batches
                for item in batch.items
            )
        )

        positive_session = self.session(121089)
        positive_engine = positive_session.engine
        untapped_land = self.add_card(
            positive_engine,
            seat="A",
            name="Generic Untapped Land Entry Draw Trigger Fixture",
            ref="untapped-entry-land",
            zone="hand",
        )
        positive_program = self.register_typed_event_trigger(
            positive_engine,
            untapped_land,
        )
        positive_engine.move_card(
            untapped_land.object_id,
            "battlefield",
            tapped=False,
            reason="untapped entry positive witness",
            semantic_events=True,
        )
        positive_engine._stabilize()
        item = next(
            value
            for value in positive_engine.state.stack
            if value.semantic_key == positive_program.key
        )
        self.assertEqual("permanent.enter", item.context["event"])
        self.assertFalse(item.context["tapped"])
        self.assertEqual(untapped_land.ref, item.context["card"])

    def test_fixed_multi_event_source_triggers_share_events_and_replay(self):
        session = self.session(121091, players=4)
        engine = session.engine
        source = self.add_card(
            engine,
            seat="A",
            name="Generic Enter Or Attack Life Trigger Fixture",
            ref="multi-enter-attack-source",
            zone="hand",
        )
        program = self.register_typed_event_trigger(engine, source)
        life_before = engine.state.players["A"].life

        engine.move_card(
            source.object_id,
            "battlefield",
            reason="multi-event entry witness",
            semantic_events=True,
        )
        engine._stabilize()
        entry_item = next(
            item for item in engine.state.stack if item.semantic_key == program.key
        )
        self.assertEqual("permanent.enter", entry_item.context["event"])
        self.resolve_top(engine)
        self.assertEqual(life_before + 1, engine.state.players["A"].life)

        attack_session = self.session(121096, players=4)
        attack_engine = attack_session.engine
        attacker = self.add_card(
            attack_engine,
            seat="A",
            name="Generic Enter Or Attack Life Trigger Fixture",
            ref="multi-event-attack-source",
            zone="battlefield",
        )
        attack_program = self.register_typed_event_trigger(
            attack_engine,
            attacker,
        )
        muted = self.add_card(
            attack_engine,
            seat="A",
            name="Generic Enter Or Attack Life Trigger Fixture",
            ref="multi-event-muted-attacker",
            zone="battlefield",
        )
        self.register_typed_event_trigger(attack_engine, muted)
        commit_continuous_effect(
            attack_engine.state,
            ContinuousEffect(
                effect_id="fixture:remove-multi-event-trigger",
                source_id="fixture:remove-multi-event-trigger-owner",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=attack_engine._next_zone_timestamp(),
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(
                    ContinuousObjectIdentity(
                        object_id=muted.object_id,
                        logical_object_id=muted.logical_object_id,
                    ),
                ),
            ),
        )
        self.assertEqual(
            [],
            attack_engine._effective_card_data(muted)["ability_fragments"],
        )
        attack_life_before = attack_engine.state.players["A"].life
        attack_engine.state.active_player = "A"
        attack_engine.state.phase_index = 5
        attack_engine.state.phase = "combat"
        attack_engine.state.step = "declare_attackers"
        attack_engine.state.combat = CombatState()
        clear_engine_priority(attack_engine, clear_passes=True)
        attack_engine._issue_attackers()
        attack_session.initial_checkpoint = checkpoint_envelope(
            attack_engine.state
        )
        attack_session.commands.clear()
        attack_session.decisions.clear()
        declared = scenario.accepted_action(self, attack_session.act,
            "pilot:A",
            {
                "a": "attack",
                "atk": {attacker.ref: "B", muted.ref: "B"},
            },
        )
        attack_item = next(
            item
            for item in attack_engine.state.stack
            if item.semantic_key == attack_program.key
        )
        self.assertEqual("creature.attacks", attack_item.context["event"])
        self.assertFalse(
            any(
                item.source_object_id == muted.object_id
                and item.semantic_key == attack_program.key
                for item in attack_engine.state.stack
            )
        )
        for seat in attack_engine.active_seats:
            packet_text = json.dumps(
                attack_session.packet(f"pilot:{seat}", full=True),
                sort_keys=True,
            )
            for card in (attacker, muted):
                self.assertNotIn(card.object_id, packet_text)
                self.assertNotIn(card.logical_object_id, packet_text)
        for _ in range(24):
            if not attack_engine.state.stack:
                break
            pass_current(attack_session)
        self.assertFalse(attack_engine.state.stack)
        self.assertEqual(
            attack_life_before + 1,
            attack_engine.state.players["A"].life,
        )
        expected_hash = authoritative_state_hash(attack_engine.state)
        replay = assert_saved_fixture_replay(self, attack_session, "fixed-multi-event-attack")
        self.assertEqual(expected_hash, replay["final_state_hash"])

        damage_session = self.session(121092)
        damage_engine = damage_session.engine
        damage_source = self.add_card(
            damage_engine,
            seat="A",
            name="Generic Enter Or Combat Damage Draw Trigger Fixture",
            ref="multi-enter-damage-source",
            zone="battlefield",
        )
        damage_program = self.register_typed_event_trigger(
            damage_engine,
            damage_source,
        )
        resolve_damage_batch(
            damage_engine,
            (
                damage_proposal(
                    damage_engine,
                    proposal_id="multi-event:noncombat",
                    actor="A",
                    source_ref=damage_source.ref,
                    target="B",
                    amount=1,
                    combat=False,
                    reason="multi-event negative damage witness",
                ),
            ),
        )
        damage_engine._stabilize()
        self.assertFalse(
            any(
                item.semantic_key == damage_program.key
                for item in damage_engine.state.stack
            )
        )
        resolve_damage_batch(
            damage_engine,
            (
                damage_proposal(
                    damage_engine,
                    proposal_id="multi-event:combat",
                    actor="A",
                    source_ref=damage_source.ref,
                    target="B",
                    amount=1,
                    combat=True,
                    reason="multi-event positive damage witness",
                ),
            ),
        )
        damage_engine._stabilize()
        damage_item = next(
            item
            for item in damage_engine.state.stack
            if item.semantic_key == damage_program.key
        )
        self.assertEqual("damage.dealt", damage_item.context["event"])

    def test_fixed_multi_event_departure_uses_lki_and_apnap(self):
        session = self.session(121093, players=4)
        engine = session.engine
        sources = [
            self.add_card(
                engine,
                seat=seat,
                name="Generic Enter Or Die Treasure Trigger Fixture",
                ref=f"multi-enter-die-{seat}",
                zone="hand",
            )
            for seat in ("A", "C")
        ]
        program = self.register_typed_event_trigger(engine, sources[0])
        self.register_typed_event_trigger(engine, sources[1])
        engine.state.active_player = "A"
        engine._move_cards_simultaneously(
            tuple((source.object_id, "battlefield") for source in sources),
            reason="multi-event APNAP entry witness",
        )
        engine._stabilize()
        entry_items = [
            item
            for item in engine.state.stack
            if item.semantic_key == program.key
        ]
        self.assertEqual(["A", "C"], [item.controller for item in entry_items])
        self.assertTrue(
            all(item.context["event"] == "permanent.enter" for item in entry_items)
        )

        death_session = self.session(121094)
        death_engine = death_session.engine
        departed = self.add_card(
            death_engine,
            seat="B",
            controller="B",
            name="Generic Enter Or Die Treasure Trigger Fixture",
            ref="multi-event-death-source",
            zone="battlefield",
        )
        death_program = self.register_typed_event_trigger(death_engine, departed)
        death_engine.move_card(
            departed.object_id,
            "graveyard",
            reason="multi-event death LKI witness",
            semantic_events=True,
        )
        death_engine._stabilize()
        death_item = next(
            item
            for item in death_engine.state.stack
            if item.semantic_key == death_program.key
        )
        self.assertEqual("creature.dies", death_item.context["event"])
        self.assertEqual("B", death_item.controller)
        self.assertEqual("B", death_item.context["previous_controller"])

        artifact_session = self.session(121095)
        artifact_engine = artifact_session.engine
        artifact = self.add_card(
            artifact_engine,
            seat="A",
            name="Generic Artifact Entry Sacrifice Draw Trigger Fixture",
            ref="multi-event-artifact-source",
            zone="hand",
        )
        artifact_program = self.register_typed_event_trigger(
            artifact_engine,
            artifact,
        )
        hand_before = len(artifact_engine.state.players["A"].zones["hand"])
        artifact_engine.move_card(
            artifact.object_id,
            "battlefield",
            reason="multi-event artifact entry witness",
            semantic_events=True,
        )
        artifact_engine._stabilize()
        self.resolve_top(artifact_engine)
        self.assertEqual(
            hand_before,
            len(artifact_engine.state.players["A"].zones["hand"]),
        )
        artifact_engine.move_card(
            artifact.object_id,
            "graveyard",
            reason="multi-event artifact sacrifice witness",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        artifact_engine._stabilize()
        sacrifice_item = next(
            item
            for item in artifact_engine.state.stack
            if item.semantic_key == artifact_program.key
        )
        self.assertEqual("permanent.sacrificed", sacrifice_item.context["event"])
        self.resolve_top(artifact_engine)
        self.assertEqual(
            hand_before + 1,
            len(artifact_engine.state.players["A"].zones["hand"]),
        )

    def test_cycle_entry_schedule_and_block_bindings_execute(self):
        cycle_session = self.session(121076, players=4)
        cycle_engine = cycle_session.engine
        observers = []
        programs = []
        for seat in ("A", "B"):
            observer = self.add_card(
                cycle_engine,
                seat=seat,
                name="Generic Cycle Another Life Trigger Fixture",
                ref=f"cycle-another-observer-{seat}",
                zone="battlefield",
            )
            observers.append(observer)
            programs.append(
                self.register_typed_event_trigger(cycle_engine, observer)
            )
        cycled = self.deck_card(cycle_engine, "A", "Xander's Lounge")
        cycle_engine.move_card(cycled.object_id, "hand", log=False)
        register_generated_programs(
            self.db,
            cycle_engine.semantics,
            (self.db.lookup(cycled.printed_name),),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
        )
        cycle_engine.state.players["A"].mana_pool["C"] = 3
        start_precombat_main(cycle_engine)
        cycle_engine.state.priority_player = None
        cycle_engine.state.priority_passes = []
        cycle_engine.state.pending_decision = None
        cycle_engine.permissions.invalidate_current()
        cycle_engine._grant_priority("A")
        cycle_engine.pump()

        cycle_result = scenario.accepted_action(self, cycle_session.act,
            "pilot:A",
            {"action_id": f"activate:{cycled.ref}:ab3"},
        )
        cycle_engine._stabilize()
        cycle_items = [
            item
            for item in cycle_engine.state.stack
            if item.semantic_key in {program.key for program in programs}
        ]
        self.assertEqual(1, len(cycle_items))
        self.assertEqual("A", cycle_items[0].controller)
        self.assertEqual(cycled.ref, cycle_items[0].context["card"])
        self.assertEqual("A", cycle_items[0].context["player"])

        entry_session = self.session(121077)
        entry_engine = entry_session.engine
        entry_observer = self.add_card(
            entry_engine,
            seat="A",
            name="Generic Small Creature Entry Flying Trigger Fixture",
            ref="small-entry-observer",
            zone="battlefield",
        )
        entry_program = self.register_typed_event_trigger(
            entry_engine,
            entry_observer,
        )
        entry_engine.create_token(
            "A",
            name="Large entry negative witness",
            characteristics={
                "type_line": "Token Creature — Beast",
                "power": "3",
                "toughness": "3",
            },
        )
        entry_engine._stabilize()
        self.assertFalse(
            any(
                item.semantic_key == entry_program.key
                for item in entry_engine.state.stack
            )
        )
        clear_engine_priority(entry_engine)
        entry_engine.create_token(
            "A",
            name="Small entry positive witness",
            characteristics={
                "type_line": "Token Creature — Beast",
                "power": "2",
                "toughness": "2",
            },
        )
        entry_engine._stabilize()
        self.assertTrue(
            any(
                item.semantic_key == entry_program.key
                for item in entry_engine.state.stack
            )
        )
        self.resolve_top(entry_engine)
        self.assertIn(
            "Flying",
            entry_engine._effective_card_data(entry_observer)["keywords"],
        )

        schedule_session = self.session(121078)
        schedule_engine = schedule_session.engine
        scheduled = self.add_card(
            schedule_engine,
            seat="A",
            name="Generic End Step Self Return Trigger Fixture",
            ref="end-step-return-source",
            zone="battlefield",
        )
        schedule_program = self.register_typed_event_trigger(
            schedule_engine,
            scheduled,
        )
        schedule_engine.state.phase_index = TURN_STEPS.index(
            ("ending", "end_step")
        )
        schedule_engine._enter_step()
        scheduled_item = next(
            item
            for item in schedule_engine.state.stack
            if item.semantic_key == schedule_program.key
        )
        self.assertEqual("end_step", scheduled_item.context["step"])
        self.resolve_top(schedule_engine)
        self.assertEqual("hand", scheduled.zone)

        block_session = self.session(121079)
        block_engine = block_session.engine
        block_engine.state.active_player = "A"
        block_engine.state.phase_index = 6
        block_engine.state.phase = "combat"
        block_engine.state.step = "declare_blockers"
        blocked = self.add_card(
            block_engine,
            seat="A",
            name="Generic Becomes Blocked By Creature Growth Trigger Fixture",
            ref="blocked-by-creature-source",
            zone="battlefield",
        )
        block_program = self.register_typed_event_trigger(
            block_engine,
            blocked,
        )
        blocker_ref = block_engine.create_token(
            "B",
            name="Creature blocker witness",
            characteristics={
                "type_line": "Token Creature — Soldier",
                "power": "1",
                "toughness": "3",
            },
        )[0]
        blocker = block_engine._resolve_object("B", blocker_ref)
        blocked.attacking = "B"
        block_engine.state.combat = CombatState(
            attackers_declared=True,
            had_attacking_creature=True,
            attackers={blocked.object_id: "B"},
            defending_players=["B"],
        )
        block_engine._begin_blocker_decisions()
        block_result = scenario.accepted_action(self, block_session.act,
            "pilot:B",
            {"a": "block", "blk": {blocker.ref: blocked.ref}},
        )
        blocked_item = next(
            item
            for item in block_engine.state.stack
            if item.semantic_key == block_program.key
        )
        self.assertEqual(
            "creature.becomes_blocked",
            blocked_item.context["event"],
        )
        self.resolve_top(block_engine)
        self.assertEqual(3, block_engine._numeric_stat(blocked.object_id, "power"))

    def test_source_attack_counter_trigger_uses_replacement_owner(self):
        session = self.session(121006)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        source = self.add_card(
            engine,
            seat="A",
            name="Source Attack Counter Trigger Fixture",
            ref="counter-self-attack-source",
            zone="battlefield",
        )
        program = self.register_trigger(engine, source)

        engine._issue_attackers()
        declared = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"a": "attack", "atk": {source.ref: "B"}},
        )
        item = next(
            value
            for value in engine.state.stack
            if value.semantic_key == program.key
        )
        self.assertEqual("creature.attacks", item.context["event"])
        self.resolve_top(engine)
        self.assertEqual(1, source.counters.get("+1/+1"))

    def test_source_attack_event_dispatch_mutant_is_killed(self):
        session = self.session(121005)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.phase_index = 5
        engine.state.phase = "combat"
        engine.state.step = "declare_attackers"
        engine.state.combat = CombatState()
        source = self.add_card(
            engine,
            seat="A",
            name="Typed Self Attack Life Trigger Fixture",
            ref="mutated-self-attack-source",
            zone="battlefield",
        )
        program = self.register_typed_event_trigger(engine, source)

        engine._issue_attackers()
        with patch.object(
            engine,
            "_dispatch_semantic_event",
            return_value=[],
        ):
            declared = session.act(
                "pilot:A",
                {"a": "attack", "atk": {source.ref: "B"}},
            )
        self.assertTrue(declared.ok, declared.summary)
        self.assertFalse(
            any(item.semantic_key == program.key for item in engine.state.stack)
        )


class QualifiedSacrificeRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="qualified-sacrifices.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "qualified-sacrifice-cards.json",
            "activated-self-transform-cards.json",
            "source-explore-cards.json",
        ),
        deck_name="Qualified sacrifices",
    )

    def token(self, engine, seat, name):
        ref, = engine.create_token(
            seat, name=name, characteristics={"type_line": f"Token Artifact — {name}"},
            reason="Prepare the sacrifice witness",
        )
        return engine._resolve_object(seat, ref, zones={"battlefield"})

    def sacrifice(self, session, seat, altar, card):
        self.priority(session, seat)
        packet = session.packet("pilot:" + seat, full=True)
        action, = [row for row in packet["decision"]["legal_actions"]
                   if row["id"].startswith(f"activate:{altar.ref}:")]
        result = session.act("pilot:" + seat, {"action_id": action["id"], "cost_cards": [card.ref]})
        self.assertTrue(result.ok, result.summary)

    def test_grouped_sacrifice_requires_its_printed_limit_and_clear_qualifiers(self):
        from quorune.oracle_ir import compile_oracle_card

        original = self.db.lookup("Blood Hypnotist", fuzzy=False)
        for text in (
            "Whenever you sacrifice one or more Blood tokens, target creature can't block this turn.",
            "Whenever you sacrifice a Clue or a Food token, draw a card.",
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(
                    replace(original, oracle_text=text), capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)

    def test_actual_clue_food_union_and_sacrifice_actor_use_committed_facts(self):
        session = self.session(70121101)
        engine = session.engine
        captain = self.add(engine, "Captain Lannery Storm")
        jenny = self.add(engine, "Jenny Flint")
        tracker = self.add(engine, "Vengeful Tracker", seat="B")
        ironworks = self.add(engine, "Krark-Clan Ironworks")
        foreign_ironworks = self.add(engine, "Krark-Clan Ironworks", seat="B", ref="foreign-ironworks")
        dual = self.add(engine, "Generic Clue Food Artifact", seat="C")
        engine.change_control(dual.object_id, "A", reason="Prepare borrowed Clue and Food artifact")
        recipient = self.add(engine, "Generic Bound Body")
        treasure = self.token(engine, "A", "Treasure")
        foreign_treasure = self.token(engine, "B", "Treasure")
        for card in (captain, jenny, tracker, ironworks):
            self.assert_closed(session, card)
        self.prepare(session)
        life = session.state.players["A"].life
        owner_life = session.state.players["C"].life
        power = engine._numeric_stat(captain.object_id, "power")
        self.assertEqual(("C", "A"), (dual.owner, dual.controller))
        self.checkpoint(session)

        self.sacrifice(session, "B", foreign_ironworks, foreign_treasure)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(power, engine._numeric_stat(captain.object_id, "power"))
        self.assertEqual(life, session.state.players["A"].life)

        self.sacrifice(session, "A", ironworks, dual)
        self.until(session, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "semantic.target")
        before = authoritative_state_hash(session.state)
        bad = session.act("pilot:A", {"action_id": "choose", "targets": [jenny.ref]})
        self.assertFalse(bad.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.target(session, "A", [recipient.ref])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(1, session.state.cards[recipient.object_id].counters["+1/+1"])
        self.assertEqual(life - 2, session.state.players["A"].life)
        self.assertEqual(owner_life, session.state.players["C"].life)
        self.assertEqual(power, session.engine._numeric_stat(captain.object_id, "power"))

        self.sacrifice(session, "A", ironworks, treasure)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(life - 4, session.state.players["A"].life)
        self.assertEqual(power + 1, session.engine._numeric_stat(captain.object_id, "power"))
        self.replay(session, load=True)

    def test_actual_blood_limit_and_graveyard_clue_return_keep_distinct_subjects(self):
        session = self.session(70121102)
        engine = session.engine
        hypnotist = self.add(engine, "Blood Hypnotist")
        cadaver = self.add(engine, "Curious Cadaver", zone="graveyard")
        ironworks = self.add(engine, "Krark-Clan Ironworks")
        card = self.add(engine, "Generic Blood Artifact")
        blocker = self.add(engine, "Generic Bound Body", seat="B")
        first = self.token(engine, "A", "Blood")
        second = self.token(engine, "A", "Blood")
        clue = self.token(engine, "A", "Clue")
        for source in (hypnotist, cadaver):
            self.assert_closed(session, source)
        scenario.prepare_checkpoint(self, session)

        self.sacrifice(session, "A", ironworks, card)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[cadaver.object_id].zone)
        self.sacrifice(session, "A", ironworks, clue)
        item, = session.state.stack
        self.assertEqual(cadaver.object_id, item.source_object_id)
        self.assertFalse(item.targets)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[cadaver.object_id].zone)

        self.sacrifice(session, "A", ironworks, first)
        self.target(session, "A", [blocker.ref])
        item, = session.state.stack
        self.assertEqual(hypnotist.object_id, item.source_object_id)
        self.assertEqual([blocker.ref], item.targets)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.sacrifice(session, "A", ironworks, second)
        self.assertIsNone(self.resolve(session))
        self.assertFalse(session.state.stack)
        self.replay(session, load=True)

    def test_actual_tolls_requires_its_controllers_turn_and_one_use(self):
        session = self.session(70121103)
        engine = session.engine
        tolls = self.add(engine, "Tolls of War")
        ironworks = self.add(engine, "Krark-Clan Ironworks")
        first = self.add(engine, "Generic Clue Food Artifact", ref="tolls-first")
        second = self.add(engine, "Generic Clue Food Artifact", ref="tolls-second")
        third = self.add(engine, "Generic Clue Food Artifact", ref="tolls-third")
        scenario.prepare_checkpoint(self, session, tolls)

        self.sacrifice(session, "A", ironworks, first)
        self.assertIsNone(self.resolve(session))
        self.sacrifice(session, "A", ironworks, second)
        self.assertIsNone(self.resolve(session))
        self.until(session, lambda current: current.state.active_player == "B")
        self.sacrifice(session, "A", ironworks, third)
        self.assertIsNone(self.resolve(session))
        ally, = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertIn("ally", session.engine._type_parts(session.engine._effective_card_data(ally)["type_line"])[1])
        self.replay(session, load=True)

    def test_actual_astrid_explores_with_last_known_controller_after_departure(self):
        session = self.session(70121105)
        engine = session.engine
        astrid = self.add(engine, "Astrid Peth")
        ironworks = self.add(engine, "Krark-Clan Ironworks")
        bounce = self.add(engine, "Unsummon", seat="B", zone="hand")
        food = self.token(engine, "A", "Food")
        treasure = self.token(engine, "A", "Treasure")
        self.assert_closed(session, astrid)
        self.prepare(session)
        session.state.players["B"].mana_pool["U"] = 1
        library = len(session.state.players["A"].zones["library"])
        hand = len(session.state.players["A"].zones["hand"])
        private = session.state.cards[session.state.players["C"].zones["hand"][0]].ref
        self.checkpoint(session)

        self.sacrifice(session, "A", ironworks, treasure)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(library, len(session.state.players["A"].zones["library"]))
        self.sacrifice(session, "A", ironworks, food)
        item, = session.state.stack
        self.assertEqual(astrid.object_id, item.source_object_id)
        self.cast(session, "B", bounce, [astrid.ref])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[astrid.object_id].zone)
        self.assertEqual(library - 1, len(session.state.players["A"].zones["library"]))
        self.assertEqual(hand + 2, len(session.state.players["A"].zones["hand"]))
        self.assertNotIn(private, json.dumps(session.packet("pilot:B", full=True)))
        self.replay(session, load=True)

    def test_actual_kingpin_sacrificing_the_source_uses_departure_incarnation(self):
        session = self.session(70121104)
        engine = session.engine
        kingpin = self.add(engine, "Kingpin, Wilson Fisk")
        altar = self.add(engine, "Ashnod's Altar")
        scenario.prepare_checkpoint(self, session, kingpin)
        prior_identity = kingpin.logical_object_id

        self.sacrifice(session, "A", altar, kingpin)
        item, = session.state.stack
        self.assertEqual(kingpin.object_id, item.source_object_id)
        self.assertEqual(prior_identity, item.context["event_source_trigger_usage"]["logical_object_id"])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        treasures = [card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(treasures))
        self.assertTrue(all("treasure" in session.engine._type_parts(
            session.engine._effective_card_data(card)["type_line"],
        )[1] for card in treasures))
        self.replay(session, load=True)


_TWO_COLOR_COMMON = {
    "type_line": "Creature — Shapeshifter", "power": "2", "toughness": "1", "loyalty": None, "defense": None,
    "layout": "normal", "keywords": [], "produced_mana": [], "faces": [], "cmc": 2.0,
    "legalities": {
        "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
        "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
        "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "legal", "paupercommander": "legal", "penny": "not_legal", "pioneer": "not_legal",
        "predh": "legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
        "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
    },
}
_TWO_COLOR_CAST_CARDS = [
    {
        **_TWO_COLOR_COMMON,
        "oracle_id": "3da837db-b3e9-46e4-939d-54ab43af94d9", "name": "Shorecrasher Mimic",
        "mana_cost": "{1}{G/U}", "released_at": "2008-07-25", "colors": ["G", "U"],
        "color_identity": ["G", "U"],
        "oracle_text": (
            "Whenever you cast a spell that's both green and blue, this creature has base power and "
            "toughness 5/3 until end of turn and gains trample until end of turn."
        ),
    },
    {
        **_TWO_COLOR_COMMON,
        "oracle_id": "ed186aea-e0dc-4d88-a619-748b2ebf0c52", "name": "Nightsky Mimic",
        "mana_cost": "{1}{W/B}", "released_at": "2008-07-25", "colors": ["B", "W"],
        "color_identity": ["B", "W"],
        "oracle_text": (
            "Whenever you cast a spell that's both white and black, this creature has base power and "
            "toughness 4/4 until end of turn and gains flying until end of turn."
        ),
    },
    {
        **_TWO_COLOR_COMMON,
        "oracle_id": "0af189d3-4de1-483e-aac4-dd5d51a57d9c", "name": "Battlegate Mimic",
        "mana_cost": "{1}{R/W}", "released_at": "2009-09-04", "colors": ["R", "W"],
        "color_identity": ["R", "W"],
        "oracle_text": (
            "Whenever you cast a spell that's both red and white, this creature has base power and "
            "toughness 4/2 until end of turn and gains first strike until end of turn."
        ),
    },
]
_TWO_COLOR_CAST_RULINGS = (
    ("2008-08-01",
     "Any other abilities the Mimic may have gained are not affected."
    ),
    ("2008-08-01",
     "If you cast a spell that’s the two appropriate colors for the second time in a turn, the "
     "ability triggers again. The Mimic will once again become the power and toughness stated in "
     "its ability, which could overwrite power- and toughness-setting effects that have been "
     "applied to it in the meantime."
    ),
    ("2008-08-01",
     "The ability triggers whenever you cast a spell that’s both of its listed colors. It doesn’t "
     "matter whether that spell also happens to be any other colors."
    ),
    ("2009-10-01",
     "The effect from the ability overwrites other effects that set power and/or toughness if and "
     "only if those effects existed before the ability resolved. It will not overwrite effects "
     "that modify power or toughness (whether from a static ability, counters, or a resolved "
     "spell or ability), nor will it overwrite effects that set power and toughness which come "
     "into existence after the ability resolves. Effects that switch the creature’s power and "
     "toughness are always applied after any other power or toughness changing effects, including "
     "this one, regardless of the order in which they are created."
    ),
)


class TwoColorCastCharacteristicsTests(InheritedNativeFixture, unittest.TestCase):
    """Use one committed cast for the trigger and one source incarnation through cleanup."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = (
            "Isamaru, Hound of Konda", "Island", "Plains", "Mountain", "Forest", "Swamp",
            "Suntail Hawk", "Carrion Feeder", "Raging Goblin", "Llanowar Elves", "Merfolk of the Pearl Trident",
            "Slippery Bogle", "Orzhov Guildmage", "Boros Swiftblade",
            "Archelos, Lagoon Mystic", "Hinata, Dawn-Crowned",
            "Jump", "Giant Growth", "Twisted Image", "Grizzly Bears", "Twincast", "Counterspell", "Cloudshift",
        )
        fixture = folder / "two-color-cast.json"
        fixture.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [*_TWO_COLOR_CAST_CARDS, *(shared[name] for name in support)],
            "rulings": [
                {"oracle_id": card["oracle_id"], "published_at": date, "source": "wotc", "comment": comment}
                for card in _TWO_COLOR_CAST_CARDS for date, comment in _TWO_COLOR_CAST_RULINGS
            ],
        }), encoding="utf-8")
        database = folder / "two-color-cast.sqlite3"
        build_fixture_database([
            fixture,
            write_fixture_card_subset(fixtures, folder, "source-aura-count-base-characteristics-cards.json",
                                      {"Diminish"}),
            write_fixture_card_subset(fixtures, folder, "fixed-emblem-event-cards.json", {"Void Rend"}),
        ], database)
        finish_native_database(cls, database, commander="Isamaru, Hound of Konda", land="Plains",
                               deck_name="Two-color casting")

    cases = (
        ("Shorecrasher Mimic", "GU", (5, 3), "trample", "Slippery Bogle", "G"),
        ("Nightsky Mimic", "WB", (4, 4), "flying", "Orzhov Guildmage", "WB"),
        ("Battlegate Mimic", "RW", (4, 2), "first strike", "Boros Swiftblade", "RW"),
    )

    def fund(self, game, seat, colors):
        lands = {"W": "Plains", "U": "Island", "B": "Swamp", "R": "Mountain", "G": "Forest"}
        for i, color in enumerate(colors):
            self.add(game.engine, lands[color], seat=seat, ref=f"land-{seat}-{i}")

    def check_source(self, game, source, stats, *keywords):
        current = game.state.cards[source.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertEqual(stats, tuple(game.engine._numeric_stat(current.object_id, field)
                                      for field in ("power", "toughness")))
        self.assertEqual(set(keywords), set(game.engine._combat_keywords(current)))

    def test_exact_cast_and_source_characteristics_with_both_durations_required(self):
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name, colors, stats, keyword, _, _ in self.cases:
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual((0, len(card.oracle_text)), (node.span.start, node.span.end))
                self.assertEqual(("spell.cast", "battlefield", None),
                                 (node.event, node.active_zone, node.target_schema))
                self.assertEqual({"all": [
                    {"field": "controller", "op": "eq", "value": "$source.controller"},
                    *({"field": "colors", "op": "contains_any", "value": [color]} for color in colors),
                ]}, node.event_condition)
                self.assertTrue({
                    "trigger.event.normalized_spell_cast", "trigger.placement.apnap", "trigger.effect.fixed_event",
                    "continuous.resolution.fixed_source_characteristics_until_end_of_turn",
                }.issubset(node.capability_closure), node.capability_closure)
                effect, = node.effects
                self.assertEqual("$source.zone_object", effect["card"])
                spec = effect["characteristics"]
                self.assertFalse(spec["remove_all_abilities"])
                self.assertEqual((*stats, [keyword.title()]),
                                 (spec["base_power"], spec["base_toughness"], spec["keywords"]))
                pair = card.oracle_text.split("both ")[1].split(",")[0]
                for old, new in ((" and ", " or "), ("until end of turn and", "until your next turn and"),
                                 ("until end of turn.", "until your next turn."),
                                 (pair, "red and red"), (pair, "green and artifact")):
                    changed = replace(card, oracle_text=card.oracle_text.replace(old, new, 1))
                    self.assertTrue(compile_oracle_card(changed, **options).material_residuals, changed.oracle_text)

    def test_only_one_cast_with_both_colors_triggers_and_countering_that_spell_keeps_the_trigger(self):
        singles = {"G": "Llanowar Elves", "U": "Merfolk of the Pearl Trident",
                   "W": "Suntail Hawk", "B": "Carrion Feeder", "R": "Raging Goblin"}
        for i, (name, colors, stats, keyword, pair, cost) in enumerate(self.cases):
            with self.subTest(name=name):
                game = self.session(60340700 + i)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, name)
                spells = [self.add(game.engine, singles[color], zone="hand") for color in colors]
                dual = self.add(game.engine, pair, zone="hand")
                counter = self.add(game.engine, "Counterspell", zone="hand", seat="B", ref="hidden-response")
                self.fund(game, "A", colors + cost)
                self.fund(game, "B", "UU")
                scenario.prepare_checkpoint(self, game, source)
                for spell in spells:
                    self.cast_for(game, "A", spell)
                    self.assertEqual(0, self.trigger_count(game, source))
                    self.assertIsNone(self.resolve(game))
                self.cast_for(game, "A", dual)
                original, trigger = game.state.stack
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual(set(colors), set(trigger.context["colors"]))
                self.check_source(game, source, (2, 1))
                for seat in "ACD":
                    self.assertNotIn(counter.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                self.priority(game, "B")
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:B",
                    {"action_id": "cast:" + counter.ref, "targets": [trigger.ref], "pay": "auto"},
                )
                self.cast_for(game, "B", counter, [original.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[dual.object_id].zone)
                self.assertEqual(1, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.check_source(game, source, stats, keyword)
                self.until(game, lambda g: g.state.active_player != "A")
                self.check_source(game, source, (2, 1))
                loaded = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))

    def test_an_opponents_matching_cast_never_qualifies(self):
        for i, (name, _, _, _, pair, cost) in enumerate(self.cases):
            with self.subTest(name=name):
                game = self.session(60340710 + i)
                source = self.add(game.engine, name)
                dual = self.add(game.engine, pair, seat="B", zone="hand")
                self.fund(game, "B", cost)
                scenario.prepare_checkpoint(self, game, source, actor="B", active="B")
                self.cast_for(game, "B", dual)
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertIsNone(self.resolve(game))
                self.check_source(game, source, (2, 1))
                self.replay(game, load=True)

    def test_extra_color_is_allowed_and_a_stack_copy_is_not_a_second_cast(self):
        for i, ((name, colors, stats, keyword, _, _), (spell, price)) in enumerate(zip(self.cases, (
            ("Archelos, Lagoon Mystic", "WBGU"), ("Void Rend", "WUB"), ("Hinata, Dawn-Crowned", "GURW"),
        ), strict=True)):
            with self.subTest(name=name):
                game = self.session(60340720 + i)
                source = self.add(game.engine, name)
                multicolored = self.add(game.engine, spell, zone="hand", ref="three-color-spell")
                targets = []
                if spell == "Void Rend":
                    first = self.add(game.engine, "Grizzly Bears", seat="B", ref="first-bear")
                    second = self.add(game.engine, "Grizzly Bears", seat="C", ref="second-bear")
                    copy = self.add(game.engine, "Twincast", zone="hand")
                    targets = [first.ref]
                    price += "UU"
                self.fund(game, "A", price)
                scenario.prepare_checkpoint(self, game, source)
                self.cast_for(game, "A", multicolored, targets)
                original, trigger = game.state.stack
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertTrue(set(colors) < set(trigger.context["colors"]))
                if targets:
                    self.cast_for(game, "A", copy, [original.ref])
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    scenario.accepted_action(self, game.act, "pilot:A",
                                             {"action_id": "choose", "targets": [second.ref]})
                    self.assertEqual("spell_copy", game.state.stack[-1].kind)
                    self.assertEqual(1, self.trigger_count(game, source))
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
                self.resolve_top(game)
                self.check_source(game, source, stats, keyword)
                self.assertIsNone(self.resolve(game))
                self.replay(game, load=True)

    def test_later_base_and_repeat_trigger_keep_modifiers_grants_and_switch(self):
        game = self.session(60340730)
        source = self.add(game.engine, "Shorecrasher Mimic")
        source.counters["+1/+1"] = 1
        game.engine.move_card(game.state.players["A"].zones["hand"][0], "library", log=False)
        jump, growth, switch, base = [self.add(game.engine, name, zone="hand")
                                      for name in ("Jump", "Giant Growth", "Twisted Image", "Diminish")]
        casts = [self.add(game.engine, "Slippery Bogle", zone="hand", ref=f"bogle-{i}") for i in range(2)]
        self.fund(game, "A", "UUUUUGGG")
        scenario.prepare_checkpoint(self, game, source)
        for modifier in (jump, growth, switch):
            self.cast_for(game, "A", modifier, [source.ref])
            self.assertIsNone(self.resolve(game))
        self.check_source(game, source, (5, 6), "flying")
        for index, spell in enumerate(casts):
            self.priority(game, "A")
            offer = self.action(game, "A", spell)
            color = ("G", "U")[index]
            price, = [row for row in offer["cost_options"] if row["requirements"].get(color) == 1]
            scenario.accepted_action(self, game.act, "pilot:A", {
                "action_id": offer["id"], "cost_option": price["id"], "pay": "auto",
            })
            self.assertEqual(1, self.trigger_count(game, source))
            self.assertIsNone(self.resolve(game))
            self.check_source(game, source, (7, 9), "flying", "trample")
            if index == 0:
                self.cast_for(game, "A", base, [source.ref])
                self.assertIsNone(self.resolve(game))
                self.check_source(game, source, (5, 5), "flying", "trample")
        self.until(game, lambda g: g.state.active_player != "A")
        self.check_source(game, source, (3, 2))
        self.replay(game, load=True)

    def test_blink_in_response_does_not_change_the_new_incarnation(self):
        game = self.session(60340731)
        source = self.add(game.engine, "Battlegate Mimic")
        original = source.logical_object_id
        dual = self.add(game.engine, "Boros Swiftblade", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        self.fund(game, "A", "RWW")
        scenario.prepare_checkpoint(self, game, source, blink)
        self.cast_for(game, "A", dual)
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "A", blink, [source.ref])
        self.resolve_top(game)
        self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.check_source(game, source, (2, 1))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
