from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.ability_fragments import (
    ability_fragment_from_dict,
    ability_fragment_to_dict,
)
from quorune.compiler.ability_keyword_fragments import (
    lower_ability_keyword_fragments,
)
from quorune.compiler.trigger_participation_templates import (
    static_trigger_multiplier_handler,
)
from quorune.carddb import CardDatabase, CardRecord
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.object_predicate import ObjectQuerySpec
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnEntry
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.trigger_batches import (
    PendingTriggerItem,
    TriggerBatchError,
    TriggerOccurrence,
)
from quorune.trigger_participation import (
    StaticTriggerParticipation,
    TriggerMultiplierPredicate,
    TriggerMultiplierSpec,
    TriggerParticipationError,
    WARD_EXPERIENCE_CAPABILITY,
    WARD_EXPERIENCE_HANDLER_ID,
    WARD_MANA_AND_LIFE_CAPABILITY,
    WardSpec,
)
from quorune.trigger_discovery import applicable_trigger_multipliers
from quorune.trigger_processing import collect_ward_occurrences
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


class StaticTriggerParticipationTests(unittest.TestCase):
    def test_multiplier_snapshot_is_typed_canonical_and_source_pinned(self):
        spec = TriggerMultiplierSpec(
            predicate=(
                TriggerMultiplierPredicate.ANOTHER_CREATURE_OF_CHOSEN_TYPE
            ),
            exclude_self=True,
        )
        participation = StaticTriggerParticipation(
            source_object_id="card-physical",
            source_logical_object_id="card-logical-7",
            source_controller="A",
            active_zone="battlefield",
            spec=spec,
            chosen_creature_type="  Goblin  ",
        )

        self.assertEqual("goblin", participation.chosen_creature_type)
        self.assertEqual(
            "trigger.multiplier.another_creature_of_chosen_type",
            participation.capability_id,
        )
        self.assertEqual(participation.fingerprint, participation.fingerprint)
        self.assertEqual(
            participation.fingerprint,
            StaticTriggerParticipation(
                source_object_id="card-physical",
                source_logical_object_id="card-logical-7",
                source_controller="A",
                active_zone="battlefield",
                spec=TriggerMultiplierSpec.from_dict(spec.to_dict()),
                chosen_creature_type="goblin",
            ).fingerprint,
        )

    def test_multiplier_snapshot_rejects_missing_choice_and_wrong_self_rule(self):
        with self.assertRaises(TriggerParticipationError):
            TriggerMultiplierSpec(
                predicate=(
                    TriggerMultiplierPredicate.ANOTHER_CREATURE_OF_CHOSEN_TYPE
                ),
                exclude_self=False,
            )
        with self.assertRaises(TriggerParticipationError):
            StaticTriggerParticipation(
                source_object_id="card-physical",
                source_logical_object_id="card-logical-7",
                source_controller="A",
                active_zone="battlefield",
                spec=TriggerMultiplierSpec(
                    predicate=(
                        TriggerMultiplierPredicate.ANOTHER_CREATURE_OF_CHOSEN_TYPE
                    ),
                    exclude_self=True,
                ),
            )

    def test_multiplier_and_ward_fragments_have_closed_schemas(self):
        multiplier = TriggerMultiplierSpec(
            predicate=(
                TriggerMultiplierPredicate.ARTIFACT_OR_CREATURE_ENTERS
            ),
        )
        ward = WardSpec(generic_cost=2)
        life_ward = WardSpec(life_payment=3)
        discard_ward = WardSpec(discard_cards=1)

        self.assertEqual(
            multiplier,
            ability_fragment_from_dict(
                {
                    "kind": "trigger_multiplier",
                    "value": multiplier.to_dict(),
                }
            ),
        )
        self.assertEqual(
            ward,
            ability_fragment_from_dict(
                {"kind": "ward", "value": ward.to_dict()}
            ),
        )
        for nonmana in (life_ward, discard_ward):
            with self.subTest(payment_kind=nonmana.payment_kind):
                self.assertEqual(
                    nonmana,
                    ability_fragment_from_dict(
                        {"kind": "ward", "value": nonmana.to_dict()}
                    ),
                )
        with self.assertRaises(TriggerParticipationError):
            TriggerMultiplierSpec.from_dict(
                {**multiplier.to_dict(), "oracle_text": "live authority"}
            )
        with self.assertRaises(TriggerParticipationError):
            WardSpec.from_dict({**ward.to_dict(), "arbitrary": True})
        with self.assertRaises(TriggerParticipationError):
            WardSpec(generic_cost=2, life_payment=2)


class TriggerParticipationCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_artifact_creature_enter_multiplier_compiles_with_precise_span(self):
        result = static_trigger_multiplier_handler(
            "If an artifact or creature entering causes a triggered ability "
            "of a permanent you control to trigger, that ability triggers "
            "an additional time."
        )

        self.assertIsNotNone(result)
        assert result is not None
        template_id, descriptor, capability_id = result
        self.assertEqual(
            "static-trigger-multiplier-artifact-creature-enters-v1",
            template_id,
        )
        self.assertEqual(
            "trigger.multiplier.artifact_or_creature_enters",
            capability_id,
        )
        fragment = ability_fragment_from_dict(descriptor["fragment"])
        self.assertIsInstance(fragment, TriggerMultiplierSpec)
        record = self.db.lookup("Panharmonicon")
        oracle_ir = compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )
        handler_nodes = [
            node
            for face in oracle_ir.to_dict()["faces"]
            for node in face["nodes"]
            if any(
                handler.get("handler_id")
                == "ability.static.trigger-multiplier.v1"
                for handler in node.get("handlers", [])
            )
        ]
        self.assertEqual(1, len(handler_nodes))
        span = handler_nodes[0]["span"]
        self.assertEqual(1, span["line"])
        self.assertEqual(0, span["start"])
        self.assertGreater(span["end"], span["start"])

    def test_chosen_type_multiplier_compiles_and_uses_effective_fragment(self):
        result = static_trigger_multiplier_handler(
            "If a triggered ability of another creature you control of the "
            "chosen type triggers, it triggers an additional time."
        )
        self.assertIsNotNone(result)
        assert result is not None
        fragment = ability_fragment_from_dict(result[1]["fragment"])
        self.assertEqual(
            TriggerMultiplierPredicate.ANOTHER_CREATURE_OF_CHOSEN_TYPE,
            fragment.predicate,
        )
        self.assertTrue(fragment.exclude_self)
        self.assertIsNone(
            static_trigger_multiplier_handler(
                "If an ability of a creature you control triggers, it "
                "triggers two additional times."
            )
        )

    def test_fixed_public_ward_costs_and_keyword_composition_compile(self):
        fixed = lower_ability_keyword_fragments("Ward {2}", ("ward",))
        life = lower_ability_keyword_fragments("Ward—Pay 3 life.", ("ward",))
        discard = lower_ability_keyword_fragments(
            "Ward—Discard a card.", ("ward",)
        )
        compound = lower_ability_keyword_fragments(
            "Flying, ward {2}", ("flying", "ward")
        )

        self.assertIsNone(fixed.residual_kind)
        self.assertEqual(1, len(fixed.handlers))
        ward = ability_fragment_from_dict(fixed.handlers[0]["fragment"])
        self.assertEqual(WardSpec(generic_cost=2), ward)
        self.assertIsNone(life.residual_kind)
        self.assertEqual(
            WardSpec(life_payment=3),
            ability_fragment_from_dict(life.handlers[0]["fragment"]),
        )
        self.assertIsNone(discard.residual_kind)
        self.assertEqual(
            WardSpec(discard_cards=1),
            ability_fragment_from_dict(discard.handlers[0]["fragment"]),
        )
        from quorune.trigger_participation import WardSacrificeScope
        sacrifice = lower_ability_keyword_fragments("Ward—Sacrifice a creature.", ("ward",))
        self.assertIsNone(sacrifice.residual_kind)
        self.assertEqual(
            WardSpec(sacrifice_scope=WardSacrificeScope.CREATURE),
            ability_fragment_from_dict(sacrifice.handlers[0]["fragment"]),
        )
        self.assertIsNone(compound.residual_kind)
        self.assertEqual(1, len(compound.handlers))
        self.assertEqual(
            WardSpec(generic_cost=2),
            ability_fragment_from_dict(compound.handlers[0]["fragment"]),
        )

        for source in (
            "Ward—Discard a card at random.",
            "Ward—Pay life equal to this creature's power.",
        ):
            with self.subTest(closed_source=source):
                supported = lower_ability_keyword_fragments(source, ("ward",))
                self.assertIsNone(supported.residual_kind)
                self.assertTrue(supported.handlers)

        for source in (
            "Ward—Sacrifice two creatures with different powers.",
            "Ward—{2}, Pay life equal to this creature's power.",
        ):
            with self.subTest(source=source):
                unsupported = lower_ability_keyword_fragments(
                    source, ("ward",)
                )
                self.assertEqual(
                    "unsupported_ward_cost", unsupported.residual_kind
                )
                self.assertFalse(unsupported.handlers)

        fixtures = (
            ("Compound Ward", "Creature — Bird", "Flying, ward {2}", ("Flying", "Ward")),
            ("Life Ward", "Creature — Advisor", "Ward—Pay 3 life.", ("Ward",)),
            ("Discard Ward", "Creature — Wizard", "Ward—Discard a card.", ("Ward",)),
            ("Query Ward", "Creature — Whale", "Other creatures you control have ward {2}.", ("Ward",)),
            ("Query Characteristic Ward", "Enchantment", "Legendary creatures you control get +2/+1 and have ward {1}.", ("Ward",)),
            ("Attached Ward", "Artifact — Equipment", "Equipped creature gets +1/+1 and has flying and ward {1}.", ("Ward",)),
        )
        for index, (name, type_line, oracle_text, keywords) in enumerate(
            fixtures, start=1
        ):
            with self.subTest(card=name):
                record = CardRecord(
                    oracle_id=f"00000000-0000-4000-8000-{index:012d}",
                    name=name,
                    mana_cost="{2}",
                    mana_value=2.0,
                    type_line=type_line,
                    oracle_text=oracle_text,
                    power="2" if "Creature" in type_line else None,
                    toughness="2" if "Creature" in type_line else None,
                    loyalty=None,
                    defense=None,
                    colors=(),
                    color_identity=(),
                    keywords=keywords,
                    produced_mana=(),
                    layout="normal",
                    released_at="2026-01-01",
                    legalities={"commander": "legal"},
                    faces=(),
                    raw={},
                )
                oracle_ir = compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                ward_nodes = [
                    node
                    for face in oracle_ir.faces
                    for node in face.nodes
                    if "ward" in node.text.casefold()
                ]
                self.assertTrue(ward_nodes)
                self.assertTrue(all(node.exact for node in ward_nodes))


class TriggerProcessingOwnerIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        engine.state.pending_trigger_batches.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def card(engine, seat: str, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat and card.printed_name == name
        )

    def enter_roaming_throne(self, engine, throne):
        from quorune.replacement.ordering import ReplacementChoiceRequired

        with self.assertRaises(ReplacementChoiceRequired) as pending:
            engine.move_card(throne.object_id, "battlefield", controller="A", log=False)
        choice = pending.exception.pending.choice
        self.assertEqual("A", choice.chooser)
        goblin, = (option for option in choice.legal_selections if option.endswith(":goblin"))
        engine.move_card(throne.object_id, "battlefield", controller="A", log=False,
                         replacement_selections=(goblin,))
        self.assertEqual("goblin", throne.annotations["chosen_creature_type"])

    def prepare_panharmonicon(self, engine):
        panharmonicon = self.card(engine, "A", "Panharmonicon")
        source = self.card(engine, "A", "Ichor Wellspring")
        engine.move_card(
            panharmonicon.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        return panharmonicon, source

    @staticmethod
    def targeted_item(engine, target, *, controller: str = "B") -> StackItem:
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S-target"),
            ref="S-target",
            kind="activated_ability",
            controller=controller,
            label="Target the Ward permanent",
            semantic_key="fixture:target",
            targets=[target.ref],
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        return item

    def grant_ward(self, engine, target, spec: WardSpec) -> None:
        identity = ContinuousObjectIdentity(
            object_id=target.object_id,
            logical_object_id=target.logical_object_id,
        )
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id=f"fixture:ward:{spec.payment_kind}",
                source_id="fixture:typed-ward-source",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(
                    ContinuousOperation(
                        "add_ability_fragment",
                        ability_fragment_to_dict(spec),
                    ),
                ),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(identity,),
            ),
        )

    def prepare_ward_payment(self, session, target, spec: WardSpec):
        engine = session.engine
        self.grant_ward(engine, target, spec)
        targeted = self.targeted_item(engine, target, controller="B")
        self.assertEqual(1, len(collect_ward_occurrences(engine, targeted)))
        occurrence = engine.state.pending_trigger_batches[0].items[0]
        self.assertEqual(spec.to_dict(), occurrence.event_facts["ward_spec"])
        self.assertFalse(engine._stabilize())
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        for seat in engine.seats:
            result = session.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual(["B"], decision.actors)
        return targeted, decision

    def test_enter_multiplier_ignores_unrepresented_events_and_types(self):
        engine = self.session(603201).engine
        _panharmonicon, source = self.prepare_panharmonicon(engine)

        for event, types in (
            ("spell.cast", ["artifact"]),
            ("permanent.enter", ["land"]),
            ("permanent.leave", ["creature"]),
        ):
            with self.subTest(event=event, types=types):
                self.assertEqual(
                    (),
                    applicable_trigger_multipliers(
                        engine,
                        source=source,
                        controller="A",
                        event=event,
                        context={"types": types},
                    ),
                )

    def test_chosen_type_multiplier_excludes_self_and_wrong_type(self):
        engine = self.session(603202).engine
        throne = self.card(engine, "A", "Roaming Throne")
        engineer = self.card(engine, "A", "Goblin Engineer")
        wellspring = self.card(engine, "A", "Ichor Wellspring")
        self.enter_roaming_throne(engine, throne)
        for card in (engineer, wellspring):
            engine.move_card(
                card.object_id,
                "battlefield",
                controller="A",
                log=False,
            )
        matching = applicable_trigger_multipliers(
            engine,
            source=engineer,
            controller="A",
            event="permanent.enter",
            context={"types": ["creature"]},
        )
        self.assertEqual(1, len(matching))
        self.assertEqual(
            (),
            applicable_trigger_multipliers(
                engine,
                source=throne,
                controller="A",
                event="permanent.enter",
                context={"types": ["creature"]},
            ),
        )
        self.assertEqual(
            (),
            applicable_trigger_multipliers(
                engine,
                source=wellspring,
                controller="A",
                event="permanent.enter",
                context={"types": ["artifact"]},
            ),
        )

    def test_multiplier_source_change_and_ability_removal_are_effective(self):
        engine = self.session(603203).engine
        panharmonicon, source = self.prepare_panharmonicon(engine)

        def count() -> int:
            return len(
                applicable_trigger_multipliers(
                    engine,
                    source=source,
                    controller="A",
                    event="permanent.enter",
                    context={"types": ["artifact"]},
                )
            )

        self.assertEqual(1, count())
        panharmonicon.phased_out = True
        self.assertEqual(0, count())
        panharmonicon.phased_out = False
        engine.change_control(
            panharmonicon.object_id,
            "B",
            reason="focused trigger-owner test",
        )
        self.assertEqual(0, count())
        engine.change_control(
            panharmonicon.object_id,
            "A",
            reason="focused trigger-owner test",
        )

        identity = ContinuousObjectIdentity(
            object_id=panharmonicon.object_id,
            logical_object_id=panharmonicon.logical_object_id,
        )
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="fixture:remove-trigger-multiplier",
                source_id="fixture:remove-abilities-source",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(identity,),
            ),
        )
        self.assertEqual(0, count())
        with patch(
            "quorune.trigger_discovery.canonical_ability_fragments",
            return_value=(
                TriggerMultiplierSpec(
                    predicate=(
                        TriggerMultiplierPredicate.ARTIFACT_OR_CREATURE_ENTERS
                    )
                ),
            ),
        ):
            with self.assertRaises(AssertionError):
                self.assertEqual(0, count())

    def test_multiplier_occurrence_projection_contains_no_hidden_cards(self):
        session = self.session(603204, players=4)
        engine = session.engine
        panharmonicon = self.card(engine, "A", "Panharmonicon")
        source = self.card(engine, "A", "Ichor Wellspring")
        private_a = self.card(engine, "A", "Deflecting Swat")
        private_b = self.card(engine, "B", "Mystic Remora")
        engine.move_card(
            panharmonicon.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.move_card(source.object_id, "hand", log=False)
        engine.move_card(private_a.object_id, "hand", log=False)
        engine.move_card(private_b.object_id, "hand", log=False)
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
        )

        projection = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:B"),
            sort_keys=True,
        )
        self.assertIn(panharmonicon.ref, projection)
        self.assertIn(source.ref, projection)
        self.assertNotIn(private_a.ref, projection)
        own_projection = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:A"),
            sort_keys=True,
        )
        self.assertNotIn(private_b.ref, own_projection)

    def test_multiple_multiplier_sources_share_apnap_occurrence_batch(self):
        session = self.session(6032041, players=4)
        engine = session.engine
        first = self.card(engine, "A", "Panharmonicon")
        second = self.card(engine, "C", "Panharmonicon")
        source = self.card(engine, "A", "Ichor Wellspring")
        for multiplier in (first, second):
            engine.move_card(
                multiplier.object_id,
                "battlefield",
                controller="A",
                log=False,
            )
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
        )

        self.assertEqual(1, len(engine.state.pending_trigger_batches))
        batch = engine.state.pending_trigger_batches[0]
        self.assertEqual(("A", "B", "C", "D"), batch.apnap_order)
        occurrences = [
            item
            for item in batch.items
            if item.source_object_id == source.object_id
            and item.source_ability_id is not None
        ]
        self.assertEqual(3, len(occurrences))
        self.assertEqual(
            1,
            len({item.source_ability_id for item in occurrences}),
        )
        program = engine.semantics.get(occurrences[0].source_ability_id)
        self.assertIsNotNone(program)
        assert program is not None
        self.assertIn("fixed_multi_event_subscription", program.coverage)
        copy_sources = {
            item.copy_provenance["source_object_id"]
            for item in occurrences
            if item.copy_provenance
        }
        self.assertEqual({first.object_id, second.object_id}, copy_sources)
        self.assertFalse(engine._stabilize())
        self.assertIsNone(engine.state.pending_decision)
        self.assertFalse(engine.state.pending_trigger_batches)
        self.assertEqual({item.ref for item in occurrences}, {item.ref for item in engine.state.stack})

    def test_chosen_type_multiplier_runs_in_four_player_apnap_batch(self):
        session = self.session(6032042, players=4)
        engine = session.engine
        throne = self.card(engine, "A", "Roaming Throne")
        engineer = self.card(engine, "A", "Goblin Engineer")
        self.enter_roaming_throne(engine, throne)
        engine.move_card(engineer.object_id, "battlefield", controller="A", log=False)

        refs = engine._dispatch_semantic_event(
            "permanent.enter",
            {
                "card": engineer.ref,
                "controller": "A",
                "types": ["creature"],
            },
            sources=[engineer],
        )

        self.assertEqual(2, len(refs))
        batch = engine.state.pending_trigger_batches[0]
        self.assertEqual(("A", "B", "C", "D"), batch.apnap_order)
        self.assertEqual(
            throne.object_id,
            next(
                item
                for item in batch.items
                if item.copy_provenance
            ).copy_provenance["source_object_id"],
        )

    def test_multiplier_occurrence_replays_exactly(self):
        session = self.session(603205, players=4)
        engine = session.engine
        # Historical records can contain an explicit order for identical triggers.
        engine.state.config.identical_trigger_order_version = None
        panharmonicon = self.card(engine, "A", "Panharmonicon")
        source = self.card(engine, "A", "Ichor Wellspring")
        engine.move_card(
            panharmonicon.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
        )
        self.assertTrue(engine._stabilize())
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        assert decision is not None
        self.assertEqual("trigger.order", decision.kind)
        trigger_refs = [
            item.ref for item in engine.state.pending_trigger_batches[0].items
        ]
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act(
            "pilot:A",
            {"action_id": "order", "triggers": trigger_refs},
        )
        self.assertTrue(result.ok, result.summary)
        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "trigger-multiplier-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_ward_open_costs_remain_residual_and_removed_ability_does_not_trigger(self):
        unsupported = lower_ability_keyword_fragments(
            "Ward—Sacrifice two creatures with different powers.", ("ward",)
        )
        self.assertEqual("unsupported_ward_cost", unsupported.residual_kind)

        engine = self.session(7022101).engine
        throne = self.card(engine, "A", "Roaming Throne")
        self.enter_roaming_throne(engine, throne)
        targeted = self.targeted_item(engine, throne)
        self.assertEqual(1, len(collect_ward_occurrences(engine, targeted)))
        engine.state.pending_trigger_batches.clear()

        identity = ContinuousObjectIdentity(
            object_id=throne.object_id,
            logical_object_id=throne.logical_object_id,
        )
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="fixture:remove-ward",
                source_id="fixture:remove-abilities-source",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(identity,),
            ),
        )
        self.assertEqual([], collect_ward_occurrences(engine, targeted))
        with patch(
            "quorune.trigger_processing.canonical_ability_fragments",
            return_value=(WardSpec(generic_cost=2),),
        ):
            with self.assertRaises(AssertionError):
                self.assertEqual([], collect_ward_occurrences(engine, targeted))

    def test_multiple_ward_instances_and_control_change_use_current_state(self):
        session = self.session(7022102, players=4)
        engine = session.engine
        throne = self.card(engine, "A", "Roaming Throne")
        private_a = self.card(engine, "A", "Deflecting Swat")
        private_b = self.card(engine, "B", "Mystic Remora")
        self.enter_roaming_throne(engine, throne)
        engine.move_card(private_a.object_id, "hand", log=False)
        engine.move_card(private_b.object_id, "hand", log=False)
        engine.change_control(
            throne.object_id,
            "C",
            reason="focused Ward controller test",
        )
        identity = ContinuousObjectIdentity(
            object_id=throne.object_id,
            logical_object_id=throne.logical_object_id,
        )
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="fixture:grant-second-ward",
                source_id="fixture:ward-grant-source",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(
                    ContinuousOperation(
                        "add_ability_fragment",
                        ability_fragment_to_dict(WardSpec(generic_cost=3)),
                    ),
                ),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(identity,),
            ),
        )
        targeted = self.targeted_item(engine, throne, controller="B")

        refs = collect_ward_occurrences(engine, targeted)

        self.assertEqual(2, len(refs))
        occurrences = engine.state.pending_trigger_batches[0].items
        self.assertEqual({"C"}, {item.controller for item in occurrences})
        self.assertEqual(
            [2, 3],
            sorted(item.event_facts["cost"]["GENERIC"] for item in occurrences),
        )
        projection_a = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:A"),
            sort_keys=True,
        )
        projection_b = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:B"),
            sort_keys=True,
        )
        self.assertNotIn(private_b.ref, projection_a)
        self.assertNotIn(private_a.ref, projection_b)

        engine.state.pending_trigger_batches.clear()
        engine.change_control(
            throne.object_id,
            "B",
            reason="Ward does not trigger for its controller",
        )
        self.assertEqual([], collect_ward_occurrences(engine, targeted))

    def test_affordable_ward_offers_the_same_mana_payment_that_commits(self):
        session = self.session(7022104, players=4)
        engine = session.engine
        throne = self.card(engine, "A", "Roaming Throne")
        self.enter_roaming_throne(engine, throne)
        targeted = self.targeted_item(engine, throne, controller="B")
        self.assertEqual(1, len(collect_ward_occurrences(engine, targeted)))
        self.assertFalse(engine._stabilize())
        engine.state.players["B"].mana_pool["C"] = 2
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        for seat in engine.seats:
            passed = session.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(passed.ok, passed.summary)

        pending = engine.state.pending_decision
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        payment = pending.payload_by_actor["B"]
        self.assertTrue(payment["payable"])
        self.assertEqual([True, False], payment["legal_actions"][0]["choice_schema"]["legal_values"])
        start = authoritative_state_hash(engine.state)
        command = {"action_id": "choose", "pay": True, "plan": "auto"}
        self.assertFalse(session.act("pilot:C", command).ok)
        self.assertEqual(start, authoritative_state_hash(engine.state))
        paid = session.act("pilot:B", command)
        self.assertTrue(paid.ok, paid.summary)
        self.assertEqual(0, engine.state.players["B"].mana_pool["C"])
        self.assertIn(targeted, engine.state.stack)
        with tempfile.TemporaryDirectory() as directory:
            record_dir = Path(directory) / "affordable-ward"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(engine.state), replay["final_state_hash"])

    def test_ward_occurrence_replays_exactly(self):
        session = self.session(7022103, players=4)
        engine = session.engine
        throne = self.card(engine, "A", "Roaming Throne")
        self.enter_roaming_throne(engine, throne)
        targeted = self.targeted_item(engine, throne, controller="B")
        self.assertEqual(1, len(collect_ward_occurrences(engine, targeted)))
        self.assertFalse(engine._stabilize())
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine._issue_priority("A")
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        for seat in engine.seats:
            result = session.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        result = session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "pay": False,
                "plan": "DECLINE_WARD",
                "reason": "Preserve mana.",
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.assertNotIn(targeted, engine.state.stack)

        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "ward-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_fixed_life_and_discard_ward_payments_use_typed_intents(self):
        life_session = self.session(7022104, players=4)
        life_engine = life_session.engine
        life_target = self.card(life_engine, "A", "Ichor Wellspring")
        life_engine.move_card(
            life_target.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        life_before = life_engine.state.players["B"].life
        targeted, _decision = self.prepare_ward_payment(
            life_session,
            life_target,
            WardSpec(life_payment=3),
        )
        result = life_session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "pay": True,
                "plan": "PAY_TYPED_WARD",
                "reason": "Keep the targeting ability on the stack.",
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(life_before - 3, life_engine.state.players["B"].life)
        self.assertIn(targeted, life_engine.state.stack)

        insufficient = self.session(7022105, players=4)
        insufficient_engine = insufficient.engine
        insufficient_target = self.card(
            insufficient_engine, "A", "Ichor Wellspring"
        )
        insufficient_engine.move_card(
            insufficient_target.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        insufficient_engine.state.players["B"].life = 2
        stale_targeted, _decision = self.prepare_ward_payment(
            insufficient,
            insufficient_target,
            WardSpec(life_payment=3),
        )
        rejected = insufficient.act(
            "pilot:B",
            {
                "action_id": "choose",
                "pay": True,
                "plan": "REJECT_UNPAYABLE_WARD",
                "reason": "Prove the stale payment is rolled back.",
            },
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(2, insufficient_engine.state.players["B"].life)
        self.assertIn(stale_targeted, insufficient_engine.state.stack)
        declined = insufficient.act(
            "pilot:B",
            {
                "action_id": "choose",
                "pay": False,
                "plan": "DECLINE_TYPED_WARD",
                "reason": "The fixed life cost is unaffordable.",
            },
        )
        self.assertTrue(declined.ok, declined.summary)
        self.assertNotIn(stale_targeted, insufficient_engine.state.stack)

    def test_discard_ward_is_private_and_replays_exactly(self):
        session = self.session(7022106, players=4)
        engine = session.engine
        target = self.card(engine, "A", "Ichor Wellspring")
        payment = self.card(engine, "B", "Mystic Remora")
        private_a = self.card(engine, "A", "Deflecting Swat")
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.move_card(payment.object_id, "hand", log=False)
        engine.move_card(private_a.object_id, "hand", log=False)
        targeted, _decision = self.prepare_ward_payment(
            session,
            target,
            WardSpec(discard_cards=1),
        )
        projection_a = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:A"),
            sort_keys=True,
        )
        projection_b = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:B"),
            sort_keys=True,
        )
        self.assertNotIn(payment.ref, projection_a)
        self.assertIn(payment.ref, projection_b)
        self.assertNotIn(private_a.ref, projection_b)
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        result = session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "cards": [payment.ref],
                "plan": "DISCARD_FOR_WARD",
                "reason": "Pay the actor-private discard-one Ward cost.",
            },
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", payment.zone)
        self.assertIn(targeted, engine.state.stack)

        expected_hash = authoritative_state_hash(engine.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "discard-ward-replay"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_discard_ward_rejects_a_stale_card_incarnation(self):
        session = self.session(7022107, players=4)
        engine = session.engine
        target = self.card(engine, "A", "Ichor Wellspring")
        payment = self.card(engine, "B", "Mystic Remora")
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        engine.move_card(payment.object_id, "hand", log=False)
        targeted, _decision = self.prepare_ward_payment(
            session,
            target,
            WardSpec(discard_cards=1),
        )
        engine.move_card(payment.object_id, "graveyard", log=False)
        engine.move_card(payment.object_id, "hand", log=False)
        before_hash = authoritative_state_hash(engine.state)
        rejected = session.act(
            "pilot:B",
            {
                "action_id": "choose",
                "cards": [payment.ref],
                "plan": "REJECT_STALE_WARD_CARD",
                "reason": "The offered card is a new incarnation.",
            },
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        self.assertIn(targeted, engine.state.stack)
        self.assertEqual("hand", payment.zone)


class TriggerOccurrenceTests(unittest.TestCase):
    @staticmethod
    def payload() -> dict:
        return {
            "stack_id": "stack-1",
            "ref": "S1",
            "kind": "triggered_ability",
            "controller": "A",
            "label": "Typed trigger",
            "source_object_id": "physical-1",
            "semantic_key": "oracle:ability:ab1",
            "visibility": ["A", "B"],
            "context": {
                "event": "permanent.enter",
                "source_logical_object_id": "logical-2",
                "source_zone": "battlefield",
                "intervening_condition": {"field": "enabled"},
                "intervening_condition_controller": "A",
                "trigger_target_selection_pending": True,
                "additional_trigger_source": {
                    "source_object_id": "multiplier-1"
                },
                "one_or_more_aggregation_id": "aggregation-1",
            },
        }

    def test_occurrence_is_immutable_canonical_and_game_record_compatible(self):
        payload = self.payload()
        occurrence = TriggerOccurrence.from_dict(payload)
        payload["context"]["event"] = "tampered"

        self.assertIs(PendingTriggerItem, TriggerOccurrence)
        self.assertEqual("permanent.enter", occurrence.normalized_event_id)
        self.assertEqual("logical-2", occurrence.source_logical_object_id)
        self.assertTrue(occurrence.target_selection_required)
        self.assertEqual(
            occurrence.fingerprint,
            TriggerOccurrence.from_dict(occurrence.to_dict()).fingerprint,
        )
        self.assertEqual(occurrence.to_dict(), PendingTriggerItem.from_dict(
            occurrence.to_dict()
        ).to_dict())

    def test_occurrence_rejects_malformed_typed_context(self):
        malformed_values = (
            {"event": ""},
            {"source_logical_object_id": 4},
            {"trigger_target_selection_pending": 1},
            {"intervening_condition": []},
            {"intervening_condition_controller": 4},
            {"additional_trigger_source": "oracle text"},
        )
        for update in malformed_values:
            with self.subTest(update=update):
                payload = self.payload()
                payload["context"].update(update)
                with self.assertRaises(TriggerBatchError):
                    TriggerOccurrence.from_dict(payload)


class WardManaAndLifeNativeTests(unittest.TestCase):
    ward_name = "Quartz Mill Guardian"
    answer_name = "Break the Slab"
    ward_body = "Ward—{1}, Pay three life."

    @classmethod
    def setUpClass(cls):
        isolated = tempfile.TemporaryDirectory()
        cls.addClassCleanup(isolated.cleanup)
        cls.folder = Path(isolated.name)
        rows = []
        for index, (name, typeline, body, keywords) in enumerate((
            (cls.ward_name, "Creature — Golem", cls.ward_body, ["Ward"]),
            (cls.answer_name, "Instant", "Destroy target creature.", []),
        ), 1):
            stats = {"power": "2", "toughness": "3"} if keywords else {}
            rows.append({"oracle_id": f"15edd4aa-3ea5-49e6-b6ae-65705e29{index:04d}", "name": name,
                         "type_line": typeline, "oracle_text": body, "keywords": keywords,
                         "colors": [], "color_identity": [], "mana_cost": "{0}", "cmc": 0, "layout": "normal",
                         "legalities": {"commander": "legal"}, **stats})
        catalog = cls.folder / "original-ward-fixture.json"
        catalog.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": rows}, ensure_ascii=False),
                           encoding="utf-8")
        database = cls.folder / "original-ward-fixture.sqlite3"
        build_fixture_database(catalog, database)
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()

    def _game(self, tag, *, mana=1, life=6):
        semantic = SemanticRegistry(include_builtin_packs=False)
        ward, answer = (self.db.lookup(name) for name in (self.ward_name, self.answer_name))
        register_generated_programs(
            self.db, semantic, (ward, answer), capability_registry=self.registry, capability_profile="commander_review",
            trust_level="provisional", promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        players = {seat: PlayerState(seat, seat) for seat in "ABC"}
        players["A"].life = life
        players["A"].mana_pool["C"] = mana
        cards = {
            "warded": CardInstance("warded", "R1", ward.oracle_id, ward.name, "C", "B", "battlefield"),
            "answer": CardInstance("answer", "R2", answer.oracle_id, answer.name, "A", "A", "hand"),
        }
        players["B"].zones["battlefield"] = ["warded"]
        players["A"].zones["hand"] = ["answer"]
        state = GameState(
            game_id=f"original-atomic-mixed-ward-{tag}",
            config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                              review_profile="commander_review"),
            players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=list(players),
            current_turn=TurnEntry("original-turn", "A", False), active_player="A", last_normal_turn_player="A",
            turn_sequence=1, started=True, phase="precombat_main", step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")),
        )
        engine = CommanderEngine(self.db, state, semantic)
        assert any(engine.semantic_program_is_current_trusted(program)
                   for program in semantic.programs_for_oracle(ward.oracle_id)
                   if WARD_MANA_AND_LIFE_CAPABILITY in program.capability_dependencies)
        engine._grant_priority("A")
        engine.pump()
        game = CommanderSession(self.db, engine, StateProjector(self.db, state),
                                initial_checkpoint=checkpoint_envelope(state))
        self._accept(game, "A", {"action_id": "cast:R2", "pay": "auto", "targets": ["R1"]})
        assert len(state.stack) == 2
        spell, ward_occurrence = state.stack
        assert ward_occurrence.semantic_key == "builtin:ward"
        assert (ward_occurrence.controller, ward_occurrence.context["payer"]) == ("B", "A")
        assert ward_occurrence.context["target_stack"] == spell.ref
        self._advance(game, lambda current: current.pending_decision.kind == "semantic.choice")
        assert game.pending_principals() == ("pilot:A",) or list(game.pending_principals()) == ["pilot:A"]
        assert all(game.packet(f"pilot:{seat}", full=True)["decision"] is None for seat in "BC")
        payload = state.pending_decision.payload_by_actor["A"]
        assert payload["target_stack"] == spell.ref
        assert (payload["payment_kind"], payload["cost"], payload["life_payment"]) == ("mana_life", {"GENERIC": 1}, 3)
        assert payload["payable"] == (mana >= 1 and life >= 3)
        assert payload["legal_actions"][0]["choice_schema"]["legal_values"] == (
            [True, False] if payload["payable"] else [False]
        )
        before = authoritative_state_hash(state)
        pending = self.folder / (tag + "-pending")
        game.save(pending, include_review=False)
        loaded = CommanderSession.load(self.db, pending, verify_rules=True)
        assert authoritative_state_hash(loaded.state) == before
        return loaded

    def _accept(self, game, seat, payload):
        result = game.act(f"pilot:{seat}", payload)
        self.assertTrue(result.ok, result.summary)

    def _advance(self, game, until):
        for _ in range(24):
            if until(game.state):
                return
            self.assertEqual("priority", game.state.pending_decision.kind)
            principal, = game.pending_principals()
            self._accept(game, principal.rsplit(":", 1)[-1], {"action_id": "pass"})
        self.fail("The expected Ward boundary was never reached")

    def _denied(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        rejected = game.act(f"pilot:{seat}", command)
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        return rejected.summary

    def _finish(self, game, tag, *, paid, mana, life):
        self._advance(game, lambda current: not current.stack)
        self.assertEqual("graveyard" if paid else "battlefield", game.state.cards["warded"].zone)
        self.assertEqual("graveyard", game.state.cards["answer"].zone)
        self.assertEqual((mana, life), (game.state.players["A"].mana_pool.get("C", 0), game.state.players["A"].life))
        self.assertEqual(40, game.state.players["B"].life)
        bundle = self.folder / tag
        game.save(bundle, include_review=False)
        replay = replay_record(bundle, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(authoritative_state_hash(game.state), replay["final_state_hash"])

    def test_ward_one_fixed_mana_and_life_payment_is_atomic_and_replays(self):
        game = self._game("paid")
        pay = {"action_id": "choose", "pay": True, "plan": "auto"}
        self._denied(game, "B", pay)
        called = []

        def fail_life_after_mana(host, intent):
            self.assertEqual(0, host.state.players["A"].mana_pool.get("C", 0))
            self.assertEqual(("A", 3), (intent.actor, intent.amount))
            called.append(True)
            raise GameRuleError("Original Ward witness rejected the second debit")

        with patch.object(CommanderEngine, "pay_life_intent", fail_life_after_mana):
            self.assertIn("Original Ward witness rejected the second debit", self._denied(game, "A", pay))
        self.assertEqual([True], called)
        self.assertEqual((1, 6), (game.state.players["A"].mana_pool["C"], game.state.players["A"].life))
        self._accept(game, "A", pay)
        self._finish(game, "paid", paid=True, mana=0, life=3)

    def test_ward_decline_and_either_unavailable_component_preserve_both_balances(self):
        for tag, mana, life in (("decline", 1, 6), ("no_mana", 0, 6), ("low_life", 1, 2)):
            with self.subTest(tag=tag):
                game = self._game(tag, mana=mana, life=life)
                if tag != "decline":
                    self._denied(game, "A", {"action_id": "choose", "pay": True, "plan": "auto"})
                self._accept(game, "A", {"action_id": "choose", "pay": False})
                self._finish(game, tag, paid=False, mana=mana, life=life)

    def test_fixed_mana_and_life_ward_requires_the_exact_closed_compound_version(self):
        from dataclasses import replace
        from quorune.compiler.ward_cost_templates import fixed_ward_spec

        card = self.db.lookup(self.ward_name)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        self.assertIn(WARD_MANA_AND_LIFE_CAPABILITY, node.capability_dependencies)
        self.assertEqual(1, len(node.handlers))
        spec = fixed_ward_spec(self.ward_body)
        self.assertEqual(WardSpec.from_dict(spec.to_dict()), spec)
        self.assertIsNone(spec.fixed_query_grant_label)
        for body in ("Ward—{0}, Pay 3 life.", "Ward—{1}, Pay 0 life.", "Ward—{U}, Pay 3 life.",
                     "Ward—{1}, Pay 3 life, Discard a card.", "Ward—{1}, or Pay 3 life."):
            with self.subTest(body=body):
                self.assertIsNone(fixed_ward_spec(body))
                self.assertNotEqual(
                    "exact", compile_oracle_card(replace(card, oracle_text=body), capability_registry=self.registry,
                                                 capability_profile="commander_review").status,
                )
        for malformed in ({**spec.to_dict(), "life_payment": True},
                          {**spec.to_dict(), "discard_cards": 1},
                          {**spec.to_dict(), "schema_version": 1}):
            with self.subTest(malformed=malformed), self.assertRaises(TriggerParticipationError):
                WardSpec.from_dict(malformed)


class ExperienceWardNativeTests(unittest.TestCase):
    ward_body = "Ward {X}, where X is the number of experience counters you have."
    _accept = WardManaAndLifeNativeTests._accept
    _advance = WardManaAndLifeNativeTests._advance
    _denied = WardManaAndLifeNativeTests._denied

    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = Path(temporary.name)
        source = (
            ("Ivory Gate Keeper", "Creature — Construct", cls.ward_body, ["Ward"], {"power": "2", "toughness": "3"}),
            ("Crack the Keystone", "Instant", "Destroy target creature.", [], {}),
            ("Ivory, Gate Watcher", "Creature — Construct", "Ivory has " + cls.ward_body.lower(),
             ["Ward"], {"power": "2", "toughness": "3"}),
        )
        rows = [
            {"oracle_id": f"f8698837-bd38-4438-a577-f9051179{index:04d}", "name": name, "type_line": type_line,
             "oracle_text": body, "keywords": keywords, "colors": [], "color_identity": [],
             "mana_cost": "{0}", "cmc": 0, "layout": "normal", "legalities": {"commander": "legal"}, **stats}
            for index, (name, type_line, body, keywords, stats) in enumerate(source, 1)
        ]
        fixture = cls.folder / "original-experience-ward.json"
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": rows}), encoding="utf-8")
        database = cls.folder / "original-experience-ward.sqlite3"
        build_fixture_database(fixture, database)
        cls.db = CardDatabase(database)
        cls.addClassCleanup(cls.db.close)
        cls.printed_ward = cls.db.lookup(rows[0]["name"])
        cls.answer = cls.db.lookup(rows[1]["name"])
        cls.ward = cls.db.lookup(rows[2]["name"])
        cls.registry = load_default_capability_registry()

    def _game_with_waiting_ward(self, tag):
        programs = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db, programs, (self.ward, self.answer), capability_registry=self.registry,
            capability_profile="commander_review", trust_level="provisional", promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        players = {seat: PlayerState(seat, seat) for seat in "ABC"}
        players["A"].mana_pool["C"] = 3
        players["A"].counters["experience"] = 9
        players["C"].counters["experience"] = 7
        players["A"].zones["hand"] = ["answer"]
        players["B"].zones["battlefield"] = ["warded"]
        cards = {
            "warded": CardInstance("warded", "R1", self.ward.oracle_id, self.ward.name, "C", "B", "battlefield"),
            "answer": CardInstance("answer", "R2", self.answer.oracle_id, self.answer.name, "A", "A", "hand"),
        }
        state = GameState(
            game_id=f"original-experience-ward-{tag}",
            config=GameConfig(auto_draw=False, auto_pass_empty_priority=False, semantic_policy="trusted_only",
                              review_profile="commander_review"),
            players=players, cards=cards, deck_names={}, commander_oracle_ids={}, turn_order=list(players),
            current_turn=TurnEntry("original-turn", "A", False), active_player="A", last_normal_turn_player="A",
            turn_sequence=1, started=True, phase="precombat_main", step="main",
            phase_index=TURN_STEPS.index(("precombat_main", "main")),
        )
        engine = CommanderEngine(self.db, state, programs)
        ward_program, = (program for program in programs.programs_for_oracle(self.ward.oracle_id)
                         if WARD_EXPERIENCE_CAPABILITY in program.capability_dependencies)
        self.assertTrue(engine.semantic_program_is_current_trusted(ward_program))
        engine._grant_priority("A")
        engine.pump()
        game = CommanderSession(self.db, engine, StateProjector(self.db, state),
                                initial_checkpoint=checkpoint_envelope(state))
        self._accept(game, "A", {"action_id": "cast:R2", "pay": "auto", "targets": ["R1"]})
        spell, trigger = state.stack
        self.assertEqual(("builtin:ward", "B", "A", spell.ref),
                         (trigger.semantic_key, trigger.controller, trigger.context["payer"], trigger.context["target_stack"]))
        self.assertTrue(WardSpec.from_dict(trigger.context["ward_spec"]).experience_cost)
        return game

    def _quoted_cost(self, tag, count):
        game = self._game_with_waiting_ward(tag)
        # Set up an independent checkpoint with the same authenticated Ward
        # occurrence and a different current counter count on its controller.
        if count:
            game.state.players["B"].counters["experience"] = count
            game = CommanderSession(self.db, game.engine, StateProjector(self.db, game.state),
                                    initial_checkpoint=checkpoint_envelope(game.state))
        self._advance(game, lambda state: state.pending_decision.kind == "semantic.choice")
        self.assertEqual(["pilot:A"], list(game.pending_principals()))
        self.assertTrue(all(game.packet(f"pilot:{seat}", full=True)["decision"] is None for seat in "BC"))
        quote = game.state.pending_decision.payload_by_actor["A"]["cost"]
        self.assertEqual({"GENERIC": count}, quote, "Ward must use the original controller's current experience.")
        return game

    def test_experience_ward_uses_current_trigger_controller_and_replays_fixed_payment(self):
        for count, pay in ((0, False), (2, True)):
            with self.subTest(experience=count, pay=pay):
                game = self._quoted_cost(str(count), count)
                intent = {"action_id": "choose", "pay": pay, **({"plan": "auto"} if pay else {})}
                self._denied(game, "B", intent)
                self._accept(game, "A", intent)
                self._advance(game, lambda state: not state.stack)
                self.assertEqual("graveyard" if pay else "battlefield", game.state.cards["warded"].zone)
                self.assertEqual(3 - (count if pay else 0), game.state.players["A"].mana_pool.get("C", 0))
                path = self.folder / f"experience-ward-{count}"
                game.save(path, include_review=False)
                replayed = replay_record(path, self.db, verify=True)
                self.assertEqual(authoritative_state_hash(game.state), replayed["final_state_hash"])

    def test_experience_ward_wire_and_payment_mutation_are_closed(self):
        from dataclasses import replace
        from quorune.semantic_runtime.ability_fragments import default_ability_fragment_registry

        ir = compile_oracle_card(self.printed_ward, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        descriptor, = node.handlers
        self.assertIn(WARD_EXPERIENCE_CAPABILITY, node.capability_dependencies)
        self.assertEqual(WARD_EXPERIENCE_HANDLER_ID, descriptor["handler_id"])
        self.assertTrue(default_ability_fragment_registry().lower_registered((descriptor,), None)[0].experience_cost)
        for body in ("Ward {X}.", "Ward {X}, where X is the number of charge counters you have."):
            self.assertNotEqual("exact", compile_oracle_card(
                replace(self.ward, oracle_text=body), capability_registry=self.registry,
                capability_profile="commander_review",
            ).status)
        from quorune.rules.capabilities import CapabilityRegistry

        registry = Path(__file__).resolve().parents[1] / "quorune/rules/capability-registry.json"
        without_authority = read_capability_registry_document(registry)
        without_authority["capabilities"] = [
            row for row in without_authority["capabilities"] if row["id"] != WARD_EXPERIENCE_CAPABILITY
        ]
        rejected = compile_oracle_card(
            self.ward, capability_registry=CapabilityRegistry(without_authority),
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", rejected.status)
        spec = WardSpec(experience_cost=True)
        for malformed in ({**spec.to_dict(), "experience_cost": 1}, {**spec.to_dict(), "generic_cost": 2}):
            with self.assertRaises(TriggerParticipationError):
                WardSpec.from_dict(malformed)
        with patch("_quorune_rules_native.experience_ward_generic_price", return_value=0):
            with self.assertRaisesRegex(AssertionError, "original controller's current experience"):
                self._quoted_cost("mutated-quote", 2)


if __name__ == "__main__":
    unittest.main()
