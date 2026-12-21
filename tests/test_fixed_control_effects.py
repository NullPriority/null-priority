from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import copy
import json
from pathlib import Path
import tempfile
from unittest.mock import patch
import unittest

from common import ROOT, advance_fixture_turn, keep_all, load_assets, make_session, pass_current
from quorune.compiler.fixed_control_templates import fixed_control_effect_template
from quorune.compiler.fixed_control_templates import fixed_control_set_effect_template
from quorune.compiler.untap_step_templates import static_untap_step_handler
from quorune.continuous_effect_model import ContinuousEffectDuration as Duration
from quorune.continuous_effect_state import ResolutionEffectSource, expire_end_of_turn_continuous_effects
from quorune.control_effects import (
    ControlEffectError, end_player_control_effects, gain_control_of_refs,
    has_control_origin, synchronize_control_effects,
)
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import GameState, CardInstance
from quorune.oracle_ir import _reviewed_effect_template, register_generated_programs
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry, CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY
from quorune.rules.evidence import _capability_validation_snapshot
from quorune.rules.control_capability_shapes import fixed_control_node_capabilities
from quorune.semantic_runtime.control_handlers import FixedControlHandler, FixedControlSetHandler
from quorune.semantic_runtime.context import ReadOnlyHandlerContext, ReadOnlyRulesQuery, SemanticSourceContext, SemanticNodeError
from quorune.semantic_runtime.untap_steps import OptionalSourceUntapStepHandler, StaticUntapStepParticipationHandler, UntapStepSourceContext
from quorune.untap_step import UntapInstruction, plan_untap_step
from quorune.object_query import ObjectQueryResult
from quorune.session import CommanderSession
from quorune.optional_untap import OptionalUntapContinuation, OptionalUntapSubject
from quorune.semantic_runtime.control_intents import GainControlSetIntent
from quorune.object_predicate import ObjectQuerySpec
from quorune.untap_step import UntapStepPlan
from quorune.errors import GameRuleError
from scripts.build_test_database import build_fixture_database


class FixedControlCompilerTests(unittest.TestCase):
    def test_control_and_optional_untap_dependency_closures_fail_closed(self):
        registry = load_default_capability_registry()
        raw = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
        for row in raw["capabilities"]:
            if row["id"] == "permanent.untap.effect":
                row["status"] = "blocked"
                row["blockers"] = ["dependency failure diagnostic"]
        unavailable = CapabilityRegistry(raw)
        for capability in ("continuous.control.fixed_resolution", "untap.step.optional_source"):
            with self.subTest(capability=capability):
                self.assertTrue(registry.closure((capability,), profile="commander_review").trusted)
                closure = unavailable.closure((capability,), profile="commander_review")
                self.assertFalse(closure.trusted)
                self.assertIn("status:permanent.untap.effect:blocked", closure.blockers)

    def test_retained_optional_untap_rejects_coerced_clocks_and_subjects(self):
        frame = OptionalUntapContinuation(
            active_player="A", turn_sequence=1, phase_index=0,
            plan=UntapStepPlan("A", (), (), optional_object_ids=("object",)),
            rows=(OptionalUntapSubject("object", "object:original", "P1", "A", True),),
            available_object_ids=("object",), waiting_triggers=(),
        )
        mutations = (
            ("boolean turn", lambda value: value.update(turn_sequence=True)),
            ("wrong step index", lambda value: value.update(phase_index=1)),
            ("string subject array", lambda value: value["plan"].update(optional_object_ids="object")),
            ("boolean tapped coercion", lambda value: value["rows"][0].update(tapped="true")),
            ("duplicate incarnation", lambda value: value["rows"].append(copy.deepcopy(value["rows"][0]))),
            ("unavailable selection", lambda value: value.update(available_object_ids=["another-object"])),
            ("malformed held trigger", lambda value: value.update(waiting_triggers=[{}])),
        )
        self.assertEqual(frame, OptionalUntapContinuation.from_dict(frame.to_dict()))
        for label, mutate in mutations:
            with self.subTest(label=label):
                raw = frame.to_dict()
                mutate(raw)
                with self.assertRaises(GameRuleError):
                    OptionalUntapContinuation.from_dict(raw)

    def test_control_shapes_reject_other_principals_and_missing_duration_identity(self):
        template = fixed_control_effect_template(
            "Gain control of target creature for as long as you control this creature.",
            card_name="Control Witness", source_is_permanent=True, source_card_types=("creature",),
        )
        _, effects, schema, mechanics = template.compiled()
        self.assertIn("continuous.control.fixed_resolution", fixed_control_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics))
        for replacement in ({"controller": "$target.current_controller.0"}, {"duration_source": "$target.0"}, {"extra": True}):
            mutated = ({**effects[0], **replacement},)
            self.assertEqual((), fixed_control_node_capabilities(
                effects=mutated, target_schema=schema, mechanic_ids=mechanics))

    def test_registered_control_lowering_retains_original_source_and_controller(self):
        context = ReadOnlyHandlerContext(
            actor="A", default_reason="control witness",
            query=ReadOnlyRulesQuery(("A", "B", "C"), ("A", "B", "C"), ("A", "B", "C")),
            source=SemanticSourceContext(stack_ref="S-control", object_id="source", logical_object_id="source@0", card_ref="P-source"),
        )
        effect = {"op": "gain_control", "card": "P-target", "controller": "A",
                  "source": "P-source", "duration": "zone_object"}
        intent = FixedControlHandler().lower(effect, context).intents[0]
        self.assertEqual("A", intent.controller)
        self.assertEqual("source@0", intent.source.logical_object_id)
        for extra in ({"controller": "B"}, {"duration": True}, {"amount": 2}):
            with self.assertRaises(SemanticNodeError):
                FixedControlHandler().lower({**effect, **extra}, context)

    def test_optional_untap_is_not_admitted_through_the_original_static_contract(self):
        _, descriptor, _ = static_untap_step_handler(
            "You may choose not to untap this artifact during your untap step.", source_name="Control Witness",
        )
        self.assertEqual(UntapInstruction.OPTIONAL, OptionalSourceUntapStepHandler().validate(descriptor).instruction)
        old = copy.deepcopy(descriptor)
        old["handler_id"] = StaticUntapStepParticipationHandler().handler_id
        with self.assertRaises(SemanticNodeError):
            StaticUntapStepParticipationHandler().validate(old)

    def test_control_and_optional_compiler_mutations_are_killed(self):
        text = "Gain control of target creature."
        self.assertIsNotNone(_reviewed_effect_template(text, card_name="Control Witness")[0])
        with patch("quorune.compiler.resolution_effect_templates.fixed_control_effect_template", return_value=None):
            self.assertIsNone(_reviewed_effect_template(text, card_name="Control Witness")[0])
        descriptor = static_untap_step_handler(
            "You may choose not to untap this artifact during your untap step.", source_name="Control Witness",
        )[1]
        participations = OptionalSourceUntapStepHandler().lower(
            descriptor, UntapStepSourceContext("source", "P-source", "A", True, "optional-source"),
        )
        rows = (ObjectQueryResult(object_id="source", logical_object_id="source@0", ref="P-source",
            printed_name="Control Witness", owner="B", controller="A", zone="battlefield", tapped=True),)
        plan = plan_untap_step(active_player="A", participations=participations, rows=rows)
        self.assertEqual(("source",), plan.optional_object_ids)
        with patch("quorune.untap_step._turn_matches", return_value=False):
            mutant = plan_untap_step(active_player="A", participations=participations, rows=rows)
        self.assertNotEqual(plan.optional_object_ids, mutant.optional_object_ids)

    def test_direct_control_and_untap_first_preserve_printed_order(self):
        for text, operations in (
            ("Gain control of target creature.", ["gain_control"]),
            ("Gain control of target artifact or creature until end of turn.", ["gain_control"]),
            ("Untap target creature and gain control of it until end of turn.", ["untap", "gain_control"]),
        ):
            with self.subTest(text=text):
                template = fixed_control_effect_template(text)
                self.assertIsNotNone(template)
                self.assertEqual(operations, [effect["op"] for effect in template.compiled()[1]])
        text = ("Untap target creature and gain control of it until end of turn. "
                "That creature gains haste until end of turn.")
        compiled = _reviewed_effect_template(text, card_name="Threaten")
        self.assertEqual(["untap", "gain_control", "grant_keyword_until_end_of_turn"],
                         [effect["op"] for effect in compiled[1]])

    def test_unsupported_control_subjects_and_durations_are_not_consumed(self):
        for text in (
            "Gain control of target spell.",
            "Gain control of target opponent during that player's next turn.",
            "Gain control of target creature for as long as you control this creature.",
            "Gain control of target creature until the end of your next turn.",
            "Gain control of target creature. You may sacrifice it.",
            "Untap target creature and gain control of another creature until end of turn.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(fixed_control_effect_template(text))

    def test_source_duration_requires_the_original_permanent_context(self):
        text = "Gain control of target creature for as long as you control this creature."
        self.assertIsNone(fixed_control_effect_template(text))
        template = fixed_control_effect_template(
            text, card_name="Control Witness", source_is_permanent=True,
            source_card_types=("creature",),
        )
        self.assertEqual(Duration.UNTIL_SOURCE_CONTROL_CHANGES, template.duration)
        self.assertEqual("$source.zone_object", template.compiled()[1][0]["duration_source"])
        self.assertIsNone(fixed_control_effect_template(
            "Gain control of target creature for as long as you control another creature.",
            card_name="Control Witness", source_is_permanent=True, source_card_types=("creature",),
        ))

    def test_set_sequence_retains_explicit_order_and_ownership_selection(self):
        template = fixed_control_set_effect_template(
            "Untap all creatures and gain control of them until end of turn. They gain haste until end of turn."
        )
        self.assertEqual(("untap", "gain_control", "haste"), template.steps)
        own = fixed_control_set_effect_template("Gain control of all permanents you own.")
        self.assertEqual("$controller", own.predicate.owner)
        self.assertIsNone(fixed_control_set_effect_template(
            "Gain control of all creatures until end of turn. Untap another creature."
        ))

    def test_optional_untap_grammar_keeps_the_controller_as_chooser(self):
        template, handler, capability = static_untap_step_handler(
            "You may choose not to untap this artifact during your untap step.",
            source_name="Control Witness",
        )
        self.assertEqual("untap-step-optional-source-v1", template)
        self.assertEqual("source_controller", handler["subject"]["controller_relation"])
        self.assertEqual("untap.step.optional_source", capability)
        for text in (
            "Your opponents may choose not to untap this artifact during your untap step.",
            "You may choose not to untap target artifact during your untap step.",
            "You may choose not to untap this artifact during each player's untap step.",
        ):
            self.assertIsNone(static_untap_step_handler(text, source_name="Control Witness"))


class FixedControlJournalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def setUp(self):
        self.session = make_session(self.db, self.mishra, self.zimone, players=4, seed=61120001)
        keep_all(self.session)
        self.engine = self.session.engine
        ref = self.engine.create_token("B", name="Control Bear", characteristics={
            "type_line": "Creature — Bear", "power": "2", "toughness": "2", "colors": ["G"],
        })[0]
        self.card = self.engine._resolve_object("B", ref, zones={"battlefield"})
        self.source = ResolutionEffectSource(stack_ref="control-test-stack")

    def gain(self, seat, duration=Duration.UNTIL_END_OF_TURN):
        return gain_control_of_refs(
            self.engine, actor=seat, object_refs=(self.card.ref,), controller=seat,
            duration=duration, source=self.source, reason="control journal diagnostic",
        )

    def expire(self):
        expire_end_of_turn_continuous_effects(self.engine.state)
        synchronize_control_effects(self.engine, reason="temporary control expired")

    def test_expiration_restores_original_controller_rather_than_owner(self):
        self.engine.change_control(self.card.object_id, "C", reason="initial custody")
        self.gain("A")
        self.assertEqual("A", self.card.controller)
        self.assertEqual("B", self.card.owner)
        self.expire()
        self.assertEqual("C", self.card.controller)
        self.assertIn(self.card.object_id, self.engine.state.players["C"].zones["battlefield"])
        self.assertNotIn(self.card.object_id, self.engine.state.players["A"].zones["battlefield"])

    def test_overlapping_temporary_and_indefinite_effects_follow_timestamps(self):
        self.gain("A")
        self.gain("C", Duration.ZONE_OBJECT)
        self.gain("D")
        self.assertEqual("D", self.card.controller)
        self.expire()
        self.assertEqual("C", self.card.controller)

    def test_same_controller_indefinite_effect_supersedes_legacy_restoration(self):
        self.engine.apply_effect({"op": "change_control_until_end_of_turn", "card": self.card.ref}, actor="A")
        acquired = self.card.acquired_control_timestamp
        self.gain("A", Duration.ZONE_OBJECT)
        self.assertEqual(acquired, self.card.acquired_control_timestamp)
        self.assertNotIn("control_previous", self.card.annotations.get("until_end_of_turn", {}))
        self.expire()
        self.assertEqual("A", self.card.controller)

    def test_legacy_temporary_effect_migrates_before_later_temporary_effect(self):
        self.engine.apply_effect({"op": "change_control_until_end_of_turn", "card": self.card.ref}, actor="C")
        self.gain("A")
        self.expire()
        self.assertEqual("B", self.card.controller)

    def test_control_journal_round_trip_preserves_hash_and_future_expiration(self):
        self.gain("A", Duration.ZONE_OBJECT)
        self.gain("C")
        expected = authoritative_state_hash(self.engine.state)
        self.engine.state = GameState.from_dict(copy.deepcopy(self.engine.state.to_dict()))
        self.card = self.engine.state.cards[self.card.object_id]
        self.assertEqual(expected, authoritative_state_hash(self.engine.state))
        self.expire()
        self.assertEqual("A", self.card.controller)

    def test_departing_controller_ends_its_effect_and_preserves_earlier_custody(self):
        self.gain("A", Duration.ZONE_OBJECT)
        self.gain("C")
        self.engine.state.players["C"].in_game = False
        self.assertEqual(1, end_player_control_effects(self.engine.state, "C"))
        synchronize_control_effects(self.engine, reason="controller left")
        self.assertEqual("A", self.card.controller)

    def test_duplicate_or_unavailable_journal_rejects_before_mutation(self):
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaises(ControlEffectError):
            gain_control_of_refs(self.engine, actor="A", object_refs=(self.card.ref, self.card.ref),
                controller="A", duration=Duration.UNTIL_END_OF_TURN, source=self.source, reason="invalid")
        self.assertEqual(before, authoritative_state_hash(self.engine.state))
        self.assertFalse(has_control_origin(self.engine.state, self.card))
        self.engine.state.continuous_effects = None
        before = authoritative_state_hash(self.engine.state)
        with self.assertRaises(ControlEffectError):
            self.gain("A")
        self.assertEqual(before, authoritative_state_hash(self.engine.state))


class ControlDamageCompositionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db, _, _ = load_assets()
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Control", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 99),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_original_beast_control_and_damage_to_owner_compose_with_stun_and_private_draw(self):
        game = self.session(61120131)
        game.state.config.semantic_policy = "trusted_only"
        beast = self.add(game.engine, "The Beast, Deathless Prince", zone="hand")
        stolen = self.add(game.engine, "Llanowar Elves", seat="B")
        stolen.tapped = True
        self.prepare(game, mana={"C": 2, "B": 1, "R": 1})
        self.checkpoint(game)
        self.assert_closed(game, beast)
        self.cast(game, "A", beast)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        response = game.act("pilot:A", {"action_id": "choose", "targets": [stolen.ref]})
        self.assertTrue(response.ok, response.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("A", "B", False), (stolen.controller, stolen.owner, stolen.tapped))
        self.assertTrue({"menace", "haste"} <= set(game.engine._combat_keywords(stolen)))
        self.assertTrue(beast.tapped)
        self.assertEqual(6, beast.counters.get("stun"))
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        attack = game.act("pilot:A", {"action_id": "attack", "attackers": {stolen.ref: "B"}})
        self.assertTrue(attack.ok, attack.summary)
        self.until(game, lambda s: s.state.step == "combat_damage" and bool(s.state.stack))
        player = game.state.players["A"]
        top = player.zones["library"][-1]
        self.assertIsNone(self.resolve(game))
        self.assertTrue(beast.tapped)
        self.assertEqual(5, beast.counters.get("stun"))
        self.assertIn(top, player.zones["hand"])
        self.assertNotIn(game.state.cards[top].ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game)


class FixedControlGameplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.capabilities = load_default_capability_registry()
        cls.prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        cls.prepared_rules_by_players.clear()
        cls.db.close()
        del cls.capabilities

    def session(self, seed):
        session = make_session(
            self.db, self.mishra, self.zimone, players=4, seed=seed,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        return session

    def card(self, session, name, seat, zone="battlefield", *, tapped=False):
        engine = session.engine
        record = self.db.lookup(name)
        ref = engine._next_ref("P")
        card = CardInstance(
            object_id=f"control-fixture:{ref}", ref=ref, oracle_id=record.oracle_id,
            printed_name=record.name, owner=seat, controller=seat, zone=zone,
            tapped=tapped, zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone == "battlefield" else [seat],
            revealed_to=list(engine.seats) if zone == "battlefield" else [],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        register_generated_programs(
            self.db, engine.semantics, (record,), trust_level="trusted",
            capability_registry=self.capabilities, capability_profile="commander_review",
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
        )
        return card

    def priority(self, session):
        engine = session.engine
        engine.state.started = True
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine._grant_priority("A")
        engine.pump()

    def checkpoint(self, session):
        session.initial_checkpoint = checkpoint_envelope(session.engine.state)
        session.commands.clear()
        session.decisions.clear()

    @_capability_validation_snapshot()
    def replay(self, session):
        expected = authoritative_state_hash(session.engine.state)
        with tempfile.TemporaryDirectory() as directory:
            session.save(directory)
            replay = replay_record(directory, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected, replay["final_state_hash"])

    def test_printed_typed_aura_control_and_attachment_loss_replay(self):
        # The pinned Aura enchants a Giant its controller controls. Its enter
        # trigger controls a separate nonland permanent only while it remains.
        session = self.session(61120124)
        engine = session.engine
        aura = self.card(session, "Giant's Grasp", "A", "hand")
        giant = self.card(session, "Blind-Spot Giant", "C", "hand")
        engine.move_card(giant.object_id, "battlefield", controller="A", reason="foreign-owned controlled Giant fixture", log=False)
        other_giant = self.card(session, "Blind-Spot Giant", "A", "hand")
        engine.move_card(other_giant.object_id, "battlefield", controller="C", reason="owned opponent-controlled Giant fixture", log=False)
        target = self.card(session, "Llanowar Elves", "B", "hand")
        engine.move_card(target.object_id, "battlefield", controller="D", reason="initial custody fixture", log=False)
        bolt = self.card(session, "Lightning Bolt", "B", "hand")
        engine.state.players["A"].mana_pool.update(C=2, U=2)
        engine.state.players["B"].mana_pool.update(R=1)
        self.priority(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"] == f"cast:{aura.ref}")
        legal = action["target_schema"]["legal_refs"]
        self.assertIn(giant.ref, legal)
        self.assertNotIn(other_giant.ref, legal)
        self.assertNotIn(target.ref, legal)
        self.checkpoint(session)
        before = authoritative_state_hash(engine.state)
        rejected = session.act("pilot:A", {"action_id": action["id"], "targets": [other_giant.ref], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        # Transaction rollback restores authoritative instances; retain their
        # identities, then read subsequent consequences from the restored set.
        aura = engine.state.cards[aura.object_id]
        giant = engine.state.cards[giant.object_id]
        target = engine.state.cards[target.object_id]
        bolt = engine.state.cards[bolt.object_id]
        cast = session.act("pilot:A", {"action_id": action["id"], "targets": [giant.ref], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        for _ in range(12):
            if engine.state.pending_decision.kind == "semantic.target":
                break
            pass_current(session)
        self.assertEqual("battlefield", aura.zone)
        self.assertEqual(giant.object_id, aura.attached_to)
        self.assertEqual("semantic.target", engine.state.pending_decision.kind)
        chosen = session.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertEqual("A", target.controller)
        self.assertEqual("B", target.owner)
        for _ in range(8):
            if engine.state.priority_player == "B":
                break
            pass_current(session)
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"] == f"cast:{bolt.ref}")
        self.assertIn(giant.ref, action["target_schema"]["legal_refs"])
        cast = session.act("pilot:B", {"action_id": action["id"], "targets": [giant.ref], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertEqual("graveyard", giant.zone)
        self.assertEqual("graveyard", aura.zone)
        self.assertIsNone(aura.attached_to)
        self.assertEqual("D", target.controller)
        self.assertEqual("B", target.owner)
        self.replay(session)

    def test_original_control_carriers_with_saga_or_replacement_siblings_reject_runtime_admission(self):
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantics import SemanticRegistry

        registry = load_default_capability_registry()
        boundaries = (
            (self.db.lookup("The Akroan War"), False, ("residual.card_form.ordinary-saga-chapter-event-binding",)),
            (self.db.lookup("The Beast, Deathless Prince"), True, (
                "capability.zone.entry.tapped_state",
                "capability.counter.producer.fixed_self_entry",
                "capability.trigger.event.normalized_damage",
                "capability.trigger.combat_damage_to_owner.untap_source_and_draw",
            )),
        )
        for record, ready, pieces in boundaries:
            with self.subTest(card=record.name):
                ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
                program = compile_best_available_card_program(self.db, record,
                    semantic_registry=SemanticRegistry(), capability_registry=registry, capability_profile="commander_review")
                row = analyze_card_unlocks(ir, program=program, program_error=None,
                    capabilities=registry, profile="commander_review")
                self.assertLessEqual({"capability.continuous.control.fixed_resolution", *pieces}, _observed_piece_ids(row))
                self.assertEqual("trusted" if ready else "residual", row["card_program_status"])
                self.assertIsNone(row["hard_construction_failure"])
                self.assertEqual("capability_closed" if ready else "unresolved", program.trust_closure["trust_basis"])
                binding = bind_card_program_runtime(program, capability_registry=registry, profile="commander_review")
                self.assertEqual(ready, binding["strict_capability_ready"], binding["blockers"])
                self.assertEqual(ready, binding["compatible_ready"])
                if not ready:
                    self.assertIn("trust_basis:unresolved", binding["blockers"])

    def test_printed_control_spell_offers_accepts_principal_correct_targets_and_replays(self):
        session = self.session(61120101)
        engine = session.engine
        spell = self.card(session, "Act of Treason", "A", "hand")
        target = self.card(session, "Llanowar Elves", "B", tapped=True)
        engine.state.players["A"].mana_pool.update(C=2, R=1)
        self.priority(session)
        action_id = f"cast:{spell.ref}"
        offered = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in offered if row["id"] == action_id)
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        before = authoritative_state_hash(engine.state)
        rejected = session.act("pilot:B", {"action_id": action_id, "targets": [target.ref], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.checkpoint(session)
        accepted = session.act("pilot:A", {"action_id": action_id, "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertFalse(engine.state.stack)
        self.assertEqual("A", target.controller)
        self.assertEqual("B", target.owner)
        self.assertFalse(target.tapped)
        self.assertIn("haste", engine._combat_keywords(target))
        self.replay(session)

    def test_printed_insurrection_controls_one_original_public_set_and_replays(self):
        session = self.session(61120106)
        engine = session.engine
        spell = self.card(session, "Insurrection", "A", "hand")
        creatures = [self.card(session, "Llanowar Elves", seat, tapped=True) for seat in engine.seats]
        artifact = self.card(session, "Helm of Possession", "B", tapped=True)
        own_acquired = creatures[0].acquired_control_timestamp
        engine.state.players["A"].mana_pool.update(C=5, R=3)
        self.priority(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(f"cast:{spell.ref}", {row["id"] for row in actions})
        self.checkpoint(session)
        cast = session.act("pilot:A", {"action_id": f"cast:{spell.ref}", "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertFalse(engine.state.stack)
        for card, seat in zip(creatures, engine.seats):
            self.assertEqual("A", card.controller)
            self.assertEqual(seat, card.owner)
            self.assertFalse(card.tapped)
            self.assertIn("haste", engine._combat_keywords(card))
        self.assertEqual(own_acquired, creatures[0].acquired_control_timestamp)
        self.assertEqual("B", artifact.controller)
        self.assertTrue(artifact.tapped)
        grants = [effect for effect in engine.state.continuous_effects
                  if effect.effect_id.startswith("control-effect:")]
        self.assertEqual(1, len(grants))
        self.assertEqual({card.logical_object_id for card in creatures},
                         {identity.logical_object_id for identity in grants[0].locked_objects})
        self.replay(session)

    def test_retained_optional_choice_rejects_changed_controller_without_mutation(self):
        session = self.session(61120107)
        engine = session.engine
        source = self.card(session, "Rubinia Soulsinger", "A", tapped=True)
        engine.state.started = True
        engine.state.active_player = "A"
        engine.state.phase = "beginning"
        engine.state.step = "untap"
        engine.state.phase_index = 0
        from quorune.untap_step_coordination import coordinate_untap_step
        coordinate_untap_step(engine, phase="beginning", step="untap", active_player="A")
        self.assertEqual("untap.optional_source", engine.state.pending_decision.kind)
        engine.change_control(source.object_id, "C", reason="stale retained subject diagnostic")
        before = authoritative_state_hash(engine.state)
        selected = session.act("pilot:A", {"action_id": "choose", "refs": [source.ref]})
        self.assertFalse(selected.ok)
        self.assertIn("subjects changed", selected.summary)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertTrue(engine.state.cards[source.object_id].tapped)
        self.assertEqual("untap", engine.state.step)

    def test_optional_choice_preserves_original_printed_held_and_new_untap_triggers_once(self):
        session = self.session(61120110)
        engine = session.engine
        source = self.card(session, "Rubinia Soulsinger", "A", tapped=True)
        watcher = self.card(session, "Wake Thrasher", "A")
        previously_untapped = self.card(session, "Llanowar Elves", "A", tapped=True)
        from quorune.tap_state import untap_permanent, tap_state_occurrence_context
        from quorune.trigger_processing import collect_trigger_items
        from quorune.untap_step_coordination import coordinate_untap_step
        # Seed a previously collected trigger through the real printed-card
        # discovery owner; the continuation is the action/replay boundary.
        self.assertTrue(untap_permanent(engine, previously_untapped, actor="A", reason="held occurrence fixture"))
        held = collect_trigger_items(engine, "permanent.untap",
            tap_state_occurrence_context(engine, previously_untapped, reason="held occurrence fixture"))
        self.assertEqual(1, len(held))
        engine.state.started = True
        engine.state.active_player = "A"
        engine.state.phase = "beginning"
        engine.state.step = "untap"
        engine.state.phase_index = 0
        engine.state.players["A"].turns_begun = 1
        coordinate_untap_step(engine, phase="beginning", step="untap", active_player="A", held_triggers=held)
        frame = OptionalUntapContinuation.from_dict(engine.state.pending_decision.continuation["optional_untap"])
        self.assertEqual(1, len(frame.waiting_triggers))
        self.assertFalse(engine.state.stack)
        self.assertIsNone(engine.state.priority_player)
        self.checkpoint(session)
        chosen = session.act("pilot:A", {"action_id": "choose", "refs": [source.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertEqual("upkeep", engine.state.step)
        self.assertEqual("trigger.order", engine.state.pending_decision.kind)
        options = engine.state.pending_decision.payload_by_actor["A"]["triggers"]
        self.assertEqual(2, len(options), "One held occurrence plus one newly untapped source")
        self.assertEqual(2, len({row["id"] for row in options}))
        self.assertIn(held[0].ref, {row["id"] for row in options})
        ordered = session.act("pilot:A", {"action_id": "order", "triggers": [row["id"] for row in options]})
        self.assertTrue(ordered.ok, ordered.summary)
        self.assertEqual(2, len(engine.state.stack))
        for _ in range(16):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertFalse(engine.state.stack)
        current = engine._effective_card_data(watcher)
        self.assertEqual("3", str(current["power"]))
        self.assertEqual("3", str(current["toughness"]))
        self.replay(session)

    def test_control_set_retains_membership_after_acquisition_and_excludes_reentry(self):
        session = self.session(61120111)
        engine = session.engine
        first = self.card(session, "Llanowar Elves", "B", tapped=True)
        sibling = self.card(session, "Llanowar Elves", "C", tapped=True)
        own = self.card(session, "Llanowar Elves", "A", tapped=True)
        from quorune.control_effects import execute_control_set
        intent = GainControlSetIntent(
            actor="A", controller="A", duration=Duration.UNTIL_END_OF_TURN,
            predicate=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), excluded_controllers=("A",)),
            source=ResolutionEffectSource(stack_ref="resolved-set-diagnostic"),
            steps=("gain_control", "untap", "haste"), reason="original-set diagnostic",
        )
        original_identity = first.logical_object_id
        refs = execute_control_set(engine, intent)
        self.assertEqual({first.ref, sibling.ref}, set(refs))
        for card in (first, sibling):
            self.assertEqual("A", card.controller)
            self.assertFalse(card.tapped, "Changing the query predicate cannot erase retained membership")
            self.assertIn("haste", engine._combat_keywords(card))
        self.assertTrue(own.tapped)
        self.assertNotIn("haste", engine._combat_keywords(own))
        engine.move_card(first.object_id, "graveyard", reason="original member leaves", log=False)
        engine.move_card(first.object_id, "battlefield", controller="B", reason="new incarnation", log=False)
        self.assertNotEqual(original_identity, first.logical_object_id)
        self.assertEqual("B", first.controller)
        self.assertFalse(has_control_origin(engine.state, first))
        self.assertNotIn("haste", engine._combat_keywords(first))
        self.assertEqual("A", sibling.controller)
        self.assertIn("haste", engine._combat_keywords(sibling))

    def test_cyclic_source_guards_end_and_never_restart_when_cleanup_restores_control(self):
        session = self.session(61120116)
        engine = session.engine
        first = self.card(session, "Rubinia Soulsinger", "A", tapped=True)
        second = self.card(session, "Dragonlord Silumgar", "A", tapped=True)
        target = self.card(session, "Llanowar Elves", "D")
        from quorune.control_effects import source_continuity_snapshot

        def guarded(source, subject):
            return gain_control_of_refs(engine, actor="A", object_refs=(subject.ref,), controller="A",
                duration=(Duration.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS if source is first
                          else Duration.UNTIL_SOURCE_CONTROL_CHANGES),
                source=ResolutionEffectSource(stack_ref=f"resolved:{source.ref}", object_id=source.object_id,
                    logical_object_id=source.logical_object_id, card_ref=source.ref),
                reason="cyclic source guard diagnostic", history_snapshot=source_continuity_snapshot(source))

        guarded(first, target)
        guarded(first, second)
        guarded(second, first)
        self.assertEqual(3, sum(effect.duration.source_bound for effect in engine.state.continuous_effects))
        gain_control_of_refs(engine, actor="B", object_refs=(first.ref, second.ref), controller="B",
            duration=Duration.UNTIL_END_OF_TURN, source=ResolutionEffectSource(stack_ref="resolved-later-grant"),
            reason="later timestamp supersedes cyclic grants")
        self.assertEqual(["B", "B", "D"], [card.controller for card in (first, second, target)])
        self.assertFalse(any(effect.duration.source_bound for effect in engine.state.continuous_effects))
        expire_end_of_turn_continuous_effects(engine.state)
        synchronize_control_effects(engine, reason="cleanup source guard diagnostic")
        self.assertEqual(["A", "A", "D"], [card.controller for card in (first, second, target)])
        self.assertFalse(any(effect.duration.source_bound for effect in engine.state.continuous_effects))

    def test_manual_untap_mode_preserves_tapped_sources_without_optional_choice(self):
        session = self.session(61120117)
        engine = session.engine
        source = self.card(session, "Rubinia Soulsinger", "A", tapped=True)
        target = self.card(session, "Llanowar Elves", "B", tapped=True)
        from quorune.control_effects import source_continuity_snapshot
        gain_control_of_refs(engine, actor="A", object_refs=(target.ref,), controller="A",
            duration=Duration.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS,
            source=ResolutionEffectSource(stack_ref="resolved-manual-mode-fixture", object_id=source.object_id,
                logical_object_id=source.logical_object_id, card_ref=source.ref),
            reason="manual untap preservation", history_snapshot=source_continuity_snapshot(source))
        history = source.source_continuity
        engine.state.config.auto_untap = False
        engine.state.started = True
        engine.state.active_player = "A"
        engine.state.phase = "beginning"
        engine.state.step = "untap"
        engine.state.phase_index = 0
        from quorune.untap_step_coordination import coordinate_untap_step
        coordinate_untap_step(engine, phase="beginning", step="untap", active_player="A")
        self.assertTrue(source.tapped)
        self.assertTrue(target.tapped)
        self.assertEqual(history, source.source_continuity)
        self.assertEqual("A", target.controller)
        self.assertTrue(engine.state.pending_decision is None
                        or engine.state.pending_decision.kind != "untap.optional_source")
        self.assertEqual("upkeep", engine.state.step)

    def test_copied_control_ability_uses_fresh_continuity_and_copying_principal(self):
        session = self.session(61120112)
        engine = session.engine
        source = self.card(session, "Rubinia Soulsinger", "A")
        original_target = self.card(session, "Llanowar Elves", "B")
        copy_target = self.card(session, "Llanowar Elves", "C")
        opponent_target = self.card(session, "Llanowar Elves", "D")
        engine.state.players["A"].turns_begun = 1
        self.priority(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation = next(row["id"] for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        accepted = session.act("pilot:A", {"action_id": activation, "targets": [original_target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        original = engine.state.stack[-1]
        from quorune.tap_state import set_permanent_tapped
        # This diagnostic seeds copies through the canonical copy owner.
        # It claims the retained copied-resolution path, not a copy producer.
        set_permanent_tapped(engine, source.ref, actor="A", tapped=False, reason="copy window fixture")
        set_permanent_tapped(engine, source.ref, actor="A", tapped=True, reason="new copy window fixture")
        own_copy = engine._copy_stack_item(controller="A", target=original,
            targets=[copy_target.ref], target_groups={}, reason="copy continuity diagnostic")
        opponent_copy = engine._copy_stack_item(controller="B", target=original,
            targets=[opponent_target.ref], target_groups={}, reason="copy principal diagnostic")
        self.assertNotEqual(original.context["control_duration_snapshot"], own_copy.context["control_duration_snapshot"])
        self.assertEqual(own_copy.context["control_duration_snapshot"], opponent_copy.context["control_duration_snapshot"])
        self.checkpoint(session)
        for _ in range(24):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertFalse(engine.state.stack)
        self.assertEqual("B", original_target.controller)
        self.assertEqual("A", copy_target.controller)
        self.assertEqual("D", opponent_target.controller, "The copying principal does not control the original source")
        self.replay(session)

    def test_historical_v1_keeps_ordinary_printed_activation_and_replay(self):
        session = self.session(61120113)
        engine = session.engine
        engine.state.control_history_version = 1
        source = self.card(session, "Royal Assassin", "A")
        target = self.card(session, "Llanowar Elves", "B", tapped=True)
        engine.state.players["A"].turns_begun = 1
        self.priority(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation = next(row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        self.assertIn(target.ref, activation["target_schema"]["legal_refs"])
        self.checkpoint(session)
        accepted = session.act("pilot:A", {"action_id": activation["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertEqual("graveyard", target.zone)
        self.assertEqual(1, engine.state.control_history_version)
        self.assertIsNone(source.source_continuity)
        self.replay(session)

    def test_printed_sower_source_dies_before_trigger_resolution_and_replays(self):
        session = self.session(61120114)
        engine = session.engine
        source = self.card(session, "Sower of Temptation", "A", "hand")
        target = self.card(session, "Llanowar Elves", "B")
        bolt = self.card(session, "Lightning Bolt", "B", "hand")
        engine.state.players["A"].mana_pool.update(C=2, U=2)
        engine.state.players["B"].mana_pool.update(R=1)
        self.priority(session)
        self.checkpoint(session)
        cast = session.act("pilot:A", {"action_id": f"cast:{source.ref}", "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        for _ in range(12):
            if engine.state.pending_decision.kind == "semantic.target":
                break
            pass_current(session)
        self.assertEqual("semantic.target", engine.state.pending_decision.kind)
        selected = session.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
        self.assertTrue(selected.ok, selected.summary)
        self.assertEqual("battlefield", source.zone)
        trigger = engine.state.stack[-1]
        self.assertIn("control_duration_snapshot", trigger.context)
        for _ in range(12):
            if engine.state.priority_player == "B":
                break
            pass_current(session)
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"] == f"cast:{bolt.ref}")
        self.assertIn(source.ref, action["target_schema"]["legal_refs"])
        response = session.act("pilot:B", {"action_id": action["id"], "targets": [source.ref], "pay": "auto"})
        self.assertTrue(response.ok, response.summary)
        for _ in range(12):
            if len(engine.state.stack) == 1:
                break
            pass_current(session)
        self.assertEqual("graveyard", source.zone)
        self.assertEqual(trigger.ref, engine.state.stack[-1].ref)
        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertFalse(engine.state.stack)
        self.assertEqual("B", target.controller)
        self.assertFalse(any(effect.duration.source_bound for effect in engine.state.continuous_effects))
        self.replay(session)

    def test_actual_departures_preserve_initial_custody_and_exile_inactive_origin_with_replay(self):
        session = self.session(61120115)
        engine = session.engine
        inactive_origin = self.card(session, "Llanowar Elves", "B", "hand")
        engine.move_card(inactive_origin.object_id, "battlefield", controller="C", reason="initial custody fixture", log=False)
        ordinary_origin = self.card(session, "Llanowar Elves", "B")
        gain_control_of_refs(engine, actor="A", object_refs=(inactive_origin.ref, ordinary_origin.ref),
            controller="A", duration=Duration.UNTIL_END_OF_TURN,
            source=ResolutionEffectSource(stack_ref="resolved-prior-grant"), reason="prior resolved control fixture")
        engine.state.config.auto_pass_empty_priority = False
        self.priority(session)
        self.checkpoint(session)
        for _ in range(8):
            if engine.state.priority_player == "C":
                break
            pass_current(session)
        departed = session.act("pilot:C", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(departed.ok, departed.summary)
        self.assertFalse(engine.state.players["C"].in_game)
        self.assertEqual("A", inactive_origin.controller, "Initial custody is not an expiring grant to C")
        for _ in range(8):
            if engine.state.priority_player == "A":
                break
            pass_current(session)
        departed = session.act("pilot:A", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(departed.ok, departed.summary)
        self.assertFalse(engine.state.players["A"].in_game)
        self.assertEqual("exile", inactive_origin.zone)
        self.assertEqual("B", inactive_origin.owner)
        self.assertEqual("battlefield", ordinary_origin.zone)
        self.assertEqual("B", ordinary_origin.controller)
        self.replay(session)

    def test_printed_temporary_control_expires_at_actual_cleanup_to_initial_controller_and_replays(self):
        session = self.session(61120118)
        engine = session.engine
        spell = self.card(session, "Act of Treason", "A", "hand")
        target = self.card(session, "Llanowar Elves", "B", "hand")
        engine.move_card(target.object_id, "battlefield", controller="D", reason="initial custody fixture", log=False)
        engine.state.players["A"].mana_pool.update(C=2, R=1)
        engine.state.config.auto_pass_empty_priority = False
        self.priority(session)
        from quorune.turn_step_owner import TURN_STEPS
        engine.state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        self.checkpoint(session)
        cast = session.act("pilot:A", {"action_id": f"cast:{spell.ref}", "targets": [target.ref], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertEqual("A", target.controller)
        self.assertIn("haste", engine._combat_keywords(target))
        before_turn = engine.state.turn_sequence
        for _ in range(64):
            if engine.state.turn_sequence != before_turn:
                break
            if engine.state.pending_decision.kind == "combat.attackers":
                accepted = session.act("pilot:A", {"a": "attack", "atk": {}})
                self.assertTrue(accepted.ok, accepted.summary)
            else:
                pass_current(session)
        self.assertNotEqual(before_turn, engine.state.turn_sequence)
        self.assertEqual("D", target.controller)
        self.assertEqual("B", target.owner)
        self.assertNotIn("haste", engine._combat_keywords(target))
        self.assertFalse(any(effect.duration is Duration.UNTIL_END_OF_TURN for effect in engine.state.continuous_effects))
        self.replay(session)

    def test_printed_control_of_face_down_creature_preserves_principal_private_projection_and_replays(self):
        session = self.session(61120121)
        engine = session.engine
        spell = self.card(session, "Act of Treason", "A", "hand")
        target = self.card(session, "Llanowar Elves", "B")
        # A previously created face-down permanent is a scene fixture. The
        # offered and accepted control spell is the gameplay boundary.
        target.face_down = True
        from quorune.morph import face_down_characteristics, MORPH_FACE_DOWN_ANNOTATION
        target.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
        target.known_to = ["B"]
        target.revealed_to = ["B"]
        engine.state.players["A"].mana_pool.update(C=2, R=1)
        self.priority(session)

        def public_object(seat):
            state = session.packet(f"pilot:{seat}", full=True)["state"]
            return next(row for player in state["players"].values() for row in player["bf"]
                        if row["id"] == target.ref)

        for seat in ("A", "C", "D"):
            row = public_object(seat)
            self.assertEqual("?", row["n"])
            self.assertNotIn("cid", row)
            self.assertEqual(1, row["fd"])
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"] == f"cast:{spell.ref}")
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertEqual("A", target.controller)
        self.assertEqual(target.printed_name, public_object("A")["n"])
        for seat in ("C", "D"):
            self.assertEqual("?", public_object(seat)["n"])
            self.assertNotIn("cid", public_object(seat))
        data = engine._effective_card_data(target)
        self.assertEqual("2", str(data["power"]))
        self.assertEqual("2", str(data["toughness"]))
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"].startswith(f"activate:{target.ref}:") for row in actions),
                         "Private knowledge does not expose the face-down object's printed mana ability")
        self.replay(session)

    def test_printed_brand_uses_owner_selection_across_other_controllers_and_replays(self):
        session = self.session(61120122)
        engine = session.engine
        spell = self.card(session, "Brand", "A", "hand")
        owned_creature = self.card(session, "Llanowar Elves", "A", "hand")
        owned_artifact = self.card(session, "Helm of Possession", "A", "hand")
        foreign = self.card(session, "Llanowar Elves", "B")
        engine.move_card(owned_creature.object_id, "battlefield", controller="B", reason="initial custody fixture", log=False)
        engine.move_card(owned_artifact.object_id, "battlefield", controller="D", reason="initial custody fixture", log=False)
        engine.state.players["A"].mana_pool.update(R=1)
        self.priority(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(f"cast:{spell.ref}", {row["id"] for row in actions})
        self.checkpoint(session)
        cast = session.act("pilot:A", {"action_id": f"cast:{spell.ref}", "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertEqual(["A", "A", "B"], [card.controller for card in (owned_creature, owned_artifact, foreign)])
        grants = [effect for effect in engine.state.continuous_effects if effect.effect_id.startswith("control-effect:")]
        self.assertEqual(1, len(grants))
        self.assertEqual({owned_creature.logical_object_id, owned_artifact.logical_object_id},
                         {identity.logical_object_id for identity in grants[0].locked_objects})
        self.assertEqual(Duration.ZONE_OBJECT, grants[0].duration)
        self.replay(session)

    def test_printed_helm_pins_duration_before_tap_and_sacrifice_costs_and_replays(self):
        session = self.session(61120123)
        engine = session.engine
        source = self.card(session, "Helm of Possession", "A")
        cost = self.card(session, "Llanowar Elves", "A")
        target = self.card(session, "Llanowar Elves", "B")
        engine.state.players["A"].mana_pool.update(C=2)
        self.priority(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        accepted = session.act("pilot:A", {"action_id": action["id"], "targets": [target.ref],
            "cost_objects": [cost.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(source.tapped)
        self.assertEqual("graveyard", cost.zone)
        self.assertIn("control_duration_snapshot", engine.state.stack[-1].context)
        for _ in range(12):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertFalse(engine.state.stack)
        self.assertEqual("A", target.controller)
        guards = [effect for effect in engine.state.continuous_effects if effect.duration.source_bound]
        self.assertEqual(1, len(guards))
        self.assertEqual(source.logical_object_id, guards[0].duration_source.logical_object_id)
        self.replay(session)

    def test_historical_v1_control_keeps_annotation_cleanup_and_rejects_new_journal(self):
        session = self.session(61120119)
        engine = session.engine
        engine.state.control_history_version = 1
        target = self.card(session, "Llanowar Elves", "B")
        engine.apply_effect({"op": "change_control_until_end_of_turn", "card": target.ref}, actor="A")
        self.assertEqual("A", target.controller)
        self.assertEqual("B", target.annotations["until_end_of_turn"]["control_previous"])
        self.assertFalse(has_control_origin(engine.state, target))
        before = authoritative_state_hash(engine.state)
        with self.assertRaisesRegex(ControlEffectError, "current retained custody history"):
            gain_control_of_refs(engine, actor="A", object_refs=(target.ref,), controller="A",
                duration=Duration.ZONE_OBJECT, source=ResolutionEffectSource(stack_ref="unsupported-v1-grant"),
                reason="historical control boundary diagnostic")
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine._finish_cleanup()
        self.assertEqual("B", target.controller)
        self.assertNotIn("until_end_of_turn", target.annotations)
        self.assertEqual(1, engine.state.control_history_version)
        self.assertFalse(has_control_origin(engine.state, target))

    def test_source_reentry_cannot_restore_a_grant_or_satisfy_the_old_pending_identity(self):
        session = self.session(61120120)
        engine = session.engine
        source = self.card(session, "Rubinia Soulsinger", "A", tapped=True)
        target = self.card(session, "Llanowar Elves", "B")
        from quorune.control_effects import source_continuity_snapshot
        original = ResolutionEffectSource(stack_ref="original-source-diagnostic", object_id=source.object_id,
            logical_object_id=source.logical_object_id, card_ref=source.ref)
        history = source_continuity_snapshot(source)
        gain_control_of_refs(engine, actor="A", object_refs=(target.ref,), controller="A",
            duration=Duration.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS, source=original,
            reason="prior resolved source grant", history_snapshot=history)
        self.assertEqual("A", target.controller)
        engine.move_card(source.object_id, "graveyard", reason="source departure diagnostic", log=False)
        self.assertEqual("B", target.controller, "Expiration settles before the zone instruction returns")
        engine.move_card(source.object_id, "battlefield", controller="A", tapped=True,
            reason="source reentry diagnostic", log=False)
        self.assertNotEqual(original.logical_object_id, source.logical_object_id)
        self.assertIsNone(source.source_continuity)
        before = authoritative_state_hash(engine.state)
        result = gain_control_of_refs(engine, actor="A", object_refs=(target.ref,), controller="A",
            duration=Duration.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS, source=original,
            reason="old pending identity diagnostic", history_snapshot=history,
            resolution_timestamp=engine.state.timestamp_sequence)
        self.assertEqual((), result)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual("B", target.controller)
        self.assertFalse(any(effect.duration.source_bound for effect in engine.state.continuous_effects))

    def test_printed_optional_untap_retains_controller_authority_empty_choice_and_replays(self):
        session = self.session(61120102)
        engine = session.engine
        source = self.card(session, "Rubinia Soulsinger", "A", tapped=True)
        self.card(session, "Royal Assassin", "A")
        self.card(session, "Royal Assassin", "B", tapped=True)
        engine.state.started = True
        engine.state.active_player = "A"
        engine.state.phase = "beginning"
        engine.state.step = "untap"
        engine.state.phase_index = 0
        engine.state.players["A"].turns_begun = 1
        from quorune.untap_step_coordination import coordinate_untap_step
        coordinate_untap_step(engine, phase="beginning", step="untap", active_player="A")
        self.assertEqual("untap.optional_source", engine.state.pending_decision.kind)
        self.assertEqual(["A"], engine.state.pending_decision.actors)
        self.assertIsNone(engine.state.priority_player)
        self.checkpoint(session)
        before = authoritative_state_hash(engine.state)
        rejected = session.act("pilot:B", {"action_id": "choose", "refs": [source.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        accepted = session.act("pilot:A", {"action_id": "choose", "refs": []})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(source.tapped)
        self.assertEqual("upkeep", engine.state.step)
        self.replay(session)

    def test_printed_rubinia_activation_pins_source_duration_and_replays(self):
        session = self.session(61120103)
        engine = session.engine
        source = self.card(session, "Rubinia Soulsinger", "A")
        target = self.card(session, "Llanowar Elves", "B")
        engine.state.players["A"].turns_begun = 1
        self.priority(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        candidates = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        self.assertEqual(1, len(candidates), [row["id"] for row in actions])
        action = candidates[0]
        action_id = action["id"]
        self.assertIn(target.ref, action["target_schema"]["legal_refs"])
        self.checkpoint(session)
        accepted = session.act("pilot:A", {"action_id": action_id, "targets": [target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(source.tapped)
        self.assertIsNotNone(source.source_continuity)
        self.assertIn("control_duration_snapshot", engine.state.stack[-1].context)
        with patch("quorune.record_trust.load_default_capability_registry", wraps=load_default_capability_registry) as registry_load:
            for _ in range(12):
                if not engine.state.stack:
                    break
                pass_current(session)
            registry_load.assert_called_once_with()
        self.assertFalse(engine.state.stack)
        self.assertEqual("A", target.controller)
        self.assertEqual("B", target.owner)
        guards = [effect for effect in engine.state.continuous_effects if effect.duration.source_bound]
        self.assertEqual(1, len(guards))
        self.assertEqual(source.logical_object_id, guards[0].duration_source.logical_object_id)
        self.replay(session)

    def test_selected_optional_untap_ends_control_after_reload_and_replays(self):
        session = self.session(61120104)
        engine = session.engine
        source = self.card(session, "Rubinia Soulsinger", "A", tapped=True)
        target = self.card(session, "Llanowar Elves", "B", tapped=True)
        self.card(session, "Royal Assassin", "A")
        self.card(session, "Royal Assassin", "B", tapped=True)
        from quorune.control_effects import source_continuity_snapshot
        history = source_continuity_snapshot(source)
        gain_control_of_refs(
            engine, actor="A", object_refs=(target.ref,), controller="A",
            duration=Duration.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS,
            source=ResolutionEffectSource(stack_ref="resolved-rubinia", object_id=source.object_id,
                logical_object_id=source.logical_object_id, card_ref=source.ref),
            reason="retained resolved duration fixture", history_snapshot=history,
        )
        engine.state.started = True
        engine.state.active_player = "A"
        engine.state.phase = "beginning"
        engine.state.step = "untap"
        engine.state.phase_index = 0
        engine.state.players["A"].turns_begun = 1
        from quorune.untap_step_coordination import coordinate_untap_step
        coordinate_untap_step(engine, phase="beginning", step="untap", active_player="A")
        self.assertEqual("untap.optional_source", engine.state.pending_decision.kind)
        for seat in ("B", "C", "D"):
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
        before = authoritative_state_hash(engine.state)
        duplicate = session.act("pilot:A", {"action_id": "choose", "refs": [source.ref, source.ref]})
        self.assertFalse(duplicate.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        with tempfile.TemporaryDirectory() as directory:
            session.save(directory)
            session = CommanderSession.load(self.db, directory)
        engine = session.engine
        source = engine.state.cards[source.object_id]
        target = engine.state.cards[target.object_id]
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.checkpoint(session)
        chosen = session.act("pilot:A", {"action_id": "choose", "refs": [source.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertFalse(source.tapped)
        self.assertFalse(target.tapped, "CR 502.3 untaps the original set simultaneously")
        self.assertEqual("B", target.controller)
        self.assertFalse(any(effect.duration.source_bound for effect in engine.state.continuous_effects))
        self.assertEqual("upkeep", engine.state.step)
        self.replay(session)

    def test_source_loss_and_regain_before_resolution_never_restarts_retained_duration(self):
        session = self.session(61120105)
        engine = session.engine
        source = self.card(session, "Rubinia Soulsinger", "A", tapped=True)
        target = self.card(session, "Llanowar Elves", "B")
        from quorune.control_effects import source_continuity_snapshot
        history = source_continuity_snapshot(source)
        engine.change_control(source.object_id, "C", reason="source loss before resolution")
        engine.change_control(source.object_id, "A", reason="source regained before resolution")
        resolution_timestamp = engine._next_zone_timestamp()
        before = authoritative_state_hash(engine.state)
        result = gain_control_of_refs(
            engine, actor="A", object_refs=(target.ref,), controller="A",
            duration=Duration.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS,
            source=ResolutionEffectSource(stack_ref="pending-rubinia", object_id=source.object_id,
                logical_object_id=source.logical_object_id, card_ref=source.ref),
            reason="expired original duration", history_snapshot=history,
            resolution_timestamp=resolution_timestamp,
        )
        self.assertEqual((), result)
        self.assertEqual("B", target.controller)
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_simultaneous_source_departures_settle_prerequisite_control_before_dependent_duration(self):
        session = self.session(61120109)
        engine = session.engine
        first = self.card(session, "Rubinia Soulsinger", "A", tapped=True)
        first_helm = self.card(session, "Helm of Possession", "A", tapped=True)
        second = self.card(session, "Rubinia Soulsinger", "B", tapped=True)
        second_helm = self.card(session, "Helm of Possession", "C", tapped=True)
        target = self.card(session, "Llanowar Elves", "D")
        from quorune.control_effects import source_continuity_snapshot

        def gained_by(source, card):
            gain_control_of_refs(
                engine, actor=source.controller, object_refs=(card.ref,), controller=source.controller,
                duration=Duration.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS,
                source=ResolutionEffectSource(stack_ref=f"resolved:{source.ref}", object_id=source.object_id,
                    logical_object_id=source.logical_object_id, card_ref=source.ref),
                reason="source dependency diagnostic", history_snapshot=source_continuity_snapshot(source),
            )

        gained_by(second_helm, second)
        gained_by(second, first)
        gained_by(first_helm, first)
        gained_by(first, target)
        self.assertEqual("A", first.controller)
        self.assertEqual("C", second.controller)
        self.assertEqual("A", target.controller)
        continuity = first.source_continuity
        engine._move_cards_simultaneously(
            [(first_helm.object_id, "graveyard"), (second_helm.object_id, "graveyard")],
            reason="simultaneous source departure diagnostic",
        )
        self.assertEqual("A", first.controller)
        self.assertEqual("B", second.controller)
        self.assertEqual(continuity, first.source_continuity,
                         "Settling prerequisites must not invent an intermediate acquisition")
        self.assertEqual("A", target.controller,
                         "The original source stayed continuously controlled and tapped")
        guards = [effect for effect in engine.state.continuous_effects if effect.duration.source_bound]
        self.assertEqual(1, len(guards))
        self.assertEqual(first.logical_object_id, guards[0].duration_source.logical_object_id)

    def test_two_players_lose_in_one_stabilization_preserving_surviving_control_and_actions(self):
        # CR 704.3 performs both losses in one event; CR 800.4a removes owned
        # objects and control grants, then exiles objects with inactive custody.
        # The later A grant keeps A's tapped source continuously controlled, so
        # neither its acquisition history nor its dependent grant may reset.
        from quorune.control_effects import source_continuity_snapshot
        ordering_result = None
        for ordering in (('B', 'C'), ('C', 'B')):
            with self.subTest(departure_order=ordering):
                session = self.session(80004001)
                engine = session.engine
                stable = self.card(session, 'Rubinia Soulsinger', 'A', tapped=True)
                first_helm = self.card(session, 'Helm of Possession', 'B', tapped=True)
                second = self.card(session, 'Rubinia Soulsinger', 'D', tapped=True)
                second_helm = self.card(session, 'Helm of Possession', 'C', tapped=True)
                retained = self.card(session, 'Llanowar Elves', 'D')
                returned = self.card(session, 'Llanowar Elves', 'D')
                exiled = self.card(session, 'Llanowar Elves', 'D', 'hand')
                engine.move_card(exiled.object_id, 'battlefield', controller='C', log=False,
                    reason='initial custody independent of ownership')

                def granted(source, target):
                    gain_control_of_refs(engine, actor=source.controller,
                        object_refs=(target.ref,), controller=source.controller,
                        duration=Duration.UNTIL_SOURCE_CONTROL_CHANGES_OR_UNTAPS,
                        source=ResolutionEffectSource(stack_ref='resolved:' + source.ref,
                            object_id=source.object_id, logical_object_id=source.logical_object_id,
                            card_ref=source.ref), reason='independent source dependency fixture',
                        history_snapshot=source_continuity_snapshot(source))

                granted(second_helm, second)
                granted(second, stable)
                granted(first_helm, stable)
                gain_control_of_refs(engine, actor='A', object_refs=(stable.ref,), controller='A',
                    duration=Duration.ZONE_OBJECT,
                    source=ResolutionEffectSource(stack_ref='resolved-final-A-custody'),
                    reason='later surviving A grant')
                granted(stable, retained)
                granted(first_helm, returned)
                granted(first_helm, exiled)
                snapshot = {card.ref: (copy.deepcopy(card.source_continuity),
                    card.acquired_control_timestamp, card.acquired_control_turn_count,
                    card.logical_object_id) for card in (stable, retained)}
                advance_fixture_turn(engine)
                engine.state.players['A'].turns_begun = 2
                engine.state.players['B'].life = engine.state.players['C'].life = 0
                observed = []
                eliminate = engine._eliminate_players

                def depart(seats, *, reason):
                    observed.append(tuple(seats))
                    self.assertEqual({'B', 'C'}, set(seats))
                    return eliminate(ordering, reason=reason)

                with patch.object(engine, '_eliminate_players', side_effect=depart):
                    self.priority(session)
                self.assertEqual(1, len(observed))
                self.assertEqual(['A', 'D'], engine.active_seats)
                self.assertFalse(engine.state.game_over)
                for card, controller in ((stable, 'A'), (second, 'D'), (retained, 'A'), (returned, 'D')):
                    self.assertEqual('battlefield', card.zone)
                    self.assertEqual(controller, card.controller)
                    self.assertIn(card.object_id, engine.state.players[controller].zones['battlefield'])
                self.assertEqual('outside', first_helm.zone)
                self.assertEqual('outside', second_helm.zone)
                self.assertEqual('exile', exiled.zone)
                self.assertEqual('D', exiled.owner)
                for card in (stable, retained):
                    self.assertEqual(snapshot[card.ref], (card.source_continuity,
                        card.acquired_control_timestamp, card.acquired_control_turn_count,
                        card.logical_object_id))
                result = tuple((card.ref, card.zone, card.controller,
                    card.acquired_control_turn_count,
                    card.source_continuity.snapshot().to_dict() if card.source_continuity else None)
                    for card in (stable, second, retained, returned, exiled))
                if ordering_result is None:
                    ordering_result = result
                else:
                    self.assertEqual(ordering_result, result)
                self.assertGreater(second.acquired_control_timestamp, snapshot[stable.ref][1])
                self.assertGreater(returned.acquired_control_timestamp, snapshot[retained.ref][1])
                actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                mana = next(action for action in actions if action['id'].startswith(f'activate:{retained.ref}:'))
                self.checkpoint(session)
                before = engine.state.players['A'].mana_pool.get('G', 0)
                accepted = session.act('pilot:A', {'action_id': mana['id']})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual(before + 1, engine.state.players['A'].mana_pool.get('G', 0))
                self.assertTrue(retained.tapped)
                self.replay(session)

    def test_printed_rubinia_untapped_and_retapped_before_resolution_only_new_activation_applies(self):
        session = self.session(61120108)
        engine = session.engine
        source = self.card(session, "Rubinia Soulsinger", "A")
        original_target = self.card(session, "Llanowar Elves", "B")
        later_target = self.card(session, "Llanowar Elves", "C")
        refocus = self.card(session, "Refocus", "B", "hand")
        engine.state.players["A"].turns_begun = 1
        engine.state.players["B"].mana_pool.update(C=1, U=1)
        self.priority(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation = next(row["id"] for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
        self.checkpoint(session)
        accepted = session.act("pilot:A", {"action_id": activation, "targets": [original_target.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        original_stack_ref = engine.state.stack[-1].ref
        self.assertTrue(source.tapped)
        for _ in range(12):
            if engine.state.priority_player == "B":
                break
            pass_current(session)
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(f"cast:{refocus.ref}", {row["id"] for row in actions})
        cast = session.act("pilot:B", {"action_id": f"cast:{refocus.ref}", "targets": [source.ref], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        for _ in range(12):
            if len(engine.state.stack) == 1:
                break
            pass_current(session)
        self.assertEqual(original_stack_ref, engine.state.stack[-1].ref)
        self.assertFalse(source.tapped)
        for _ in range(12):
            if engine.state.priority_player == "A":
                break
            pass_current(session)
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertIn(activation, {row["id"] for row in actions})
        retap = session.act("pilot:A", {"action_id": activation, "targets": [later_target.ref], "pay": "auto"})
        self.assertTrue(retap.ok, retap.summary)
        self.assertTrue(source.tapped)
        for _ in range(16):
            if not engine.state.stack:
                break
            pass_current(session)
        self.assertFalse(engine.state.stack)
        self.assertEqual("B", original_target.controller, "An ended original duration cannot restart")
        self.assertEqual("A", later_target.controller, "A newly activated ability retains its own continuity")
        guards = [effect for effect in engine.state.continuous_effects if effect.duration.source_bound]
        self.assertEqual(1, len(guards))
        self.assertEqual(later_target.logical_object_id, guards[0].locked_objects[0].logical_object_id)
        self.replay(session)


class LinkedTemporaryControlNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "linked-control.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "ability-source-counter-cards.json",
            fixtures / "counter-placement-event-cards.json",
            fixtures / "optional-object-action-counters.json",
            fixtures / "linked-temporary-control-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Linked temporary control",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    def test_actual_metallic_mastery_uses_only_the_announced_artifact_and_expires(self):
        for leaves in (False, True):
            with self.subTest(leaves=leaves):
                session = self.session(611608001 + int(leaves))
                spell = self.add(session.engine, "Metallic Mastery", zone="hand")
                artifact = self.add(session.engine, "Mind Stone", seat="B")
                body = self.add(session.engine, "Generic Bound Body", seat="C")
                bounce = self.add(session.engine, "Boomerang", seat="B", zone="hand")
                artifact.tapped = True
                for source in (spell, artifact, bounce):
                    self.assert_closed(session, source)
                self.prepare(session, mana={"C": 2, "R": 1})
                session.state.players["B"].mana_pool["U"] = 2
                self.checkpoint(session)
                offered = self.action(session, "A", spell)
                self.assertIn(artifact.ref, offered["target_schema"]["legal_refs"])
                self.assertNotIn(body.ref, offered["target_schema"]["legal_refs"])
                before = authoritative_state_hash(session.state)
                for principal, ref in (("pilot:A", body.ref), ("pilot:B", artifact.ref)):
                    rejected = session.act(principal, {"action_id": offered["id"], "targets": [ref], "pay": "auto"})
                    self.assertFalse(rejected.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                original = artifact.logical_object_id
                self.cast_for(session, "A", spell, [artifact.ref])
                if leaves:
                    self.cast_for(session, "B", bounce, [artifact.ref])
                    self.assertIsNone(self.resolve(session))
                    current = session.state.cards[artifact.object_id]
                    self.assertEqual(("hand", "B"), (current.zone, current.controller))
                    self.assertNotEqual(original, current.logical_object_id)
                    self.assertFalse(session.state.continuous_effects)
                else:
                    self.assertIsNone(self.resolve(session))
                    current = session.state.cards[artifact.object_id]
                    self.assertEqual((original, "A", False), (current.logical_object_id, current.controller, current.tapped))
                    self.assertNotIn("creature", session.engine._effective_type_parts(current)[0])
                    self.assertIn("haste", session.engine._combat_keywords(current))
                    self.priority(session, "A")
                    actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    mana = next(row for row in actions if row.get("mana_ability") and current.ref in row["id"])
                    result = session.act("pilot:A", {"action_id": mana["id"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual(1, session.state.players["A"].mana_pool["C"])
                    turn = session.state.turn_sequence
                    self.until(session, lambda game: game.state.turn_sequence != turn)
                    current = session.state.cards[artifact.object_id]
                    self.assertEqual((original, "B"), (current.logical_object_id, current.controller))
                    self.assertNotIn("haste", session.engine._combat_keywords(current))
                self.replay(session, load=True)


    def test_actual_mark_of_mutiny_changes_counter_chooser_before_untapping(self):
        session = self.session(611608003)
        spell = self.add(session.engine, "Mark of Mutiny", zone="hand")
        target = self.add(session.engine, "Generic Bound Body", seat="B")
        target.tapped = True
        scales = self.add(session.engine, "Hardened Scales")
        doubler = self.add(session.engine, "Branching Evolution")
        for source in (spell, scales, doubler):
            self.assert_closed(session, source)
        self.prepare(session, mana={"C": 2, "R": 1})
        self.checkpoint(session)
        self.cast_for(session, "A", spell, [target.ref])
        decision = self.resolve(session)
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual(["pilot:A"], session.pending_principals())
        current = session.state.cards[target.object_id]
        self.assertEqual(("A", True, {}), (current.controller, current.tapped, current.counters))
        self.assertNotIn("haste", session.engine._combat_keywords(current))
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual({scales.ref, doubler.ref}, {option["source"] for option in options})
        first = next(option["id"] for option in options if option["source"] == scales.ref)
        command = {"action_id": "choose", "replacement": first}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[target.object_id]
        self.assertEqual(("A", False, {"+1/+1": 4}), (current.controller, current.tapped, current.counters))
        self.assertIn("haste", session.engine._combat_keywords(current))
        turn = session.state.turn_sequence
        self.until(session, lambda game: game.state.turn_sequence != turn)
        current = session.state.cards[target.object_id]
        self.assertEqual(("B", {"+1/+1": 4}), (current.controller, current.counters))
        self.assertNotIn("haste", session.engine._combat_keywords(current))
        self.replay(session, load=True)

    def test_actual_goatnap_and_recruiter_use_current_subtypes_and_one_layer_timestamp(self):
        for is_goat in (True, False):
            with self.subTest(is_goat=is_goat):
                session = self.session(611608004 + int(is_goat))
                spell = self.add(session.engine, "Goatnap", zone="hand")
                target = self.add(session.engine, "Mountain Goat" if is_goat else "Generic Bound Body", seat="B")
                target.tapped = True
                recruiter = self.add(session.engine, "Coercive Recruiter", zone="hand")
                recruit = self.add(session.engine, "Mountain Goat", seat="C", ref="recruiter-other-goat")
                for source in (spell, recruiter):
                    self.assert_closed(session, source)
                engine = session.engine
                power = engine._numeric_stat(target.object_id, "power")
                self.prepare(session, mana={"C": 6, "R": 2})
                self.checkpoint(session)
                self.cast_for(session, "A", spell, [target.ref], reserve={"R": 1})
                self.assertIsNone(self.resolve(session))
                current = session.state.cards[target.object_id]
                self.assertEqual(("A", False), (current.controller, current.tapped))
                self.assertIn("haste", engine._combat_keywords(current))
                self.assertEqual(power + (3 if is_goat else 0), engine._numeric_stat(target.object_id, "power"))
                if is_goat:
                    self.cast_for(session, "A", recruiter)
                    self.target(session, "A", [recruit.ref])
                    self.assertIsNone(self.resolve(session))
                    current = session.state.cards[recruit.object_id]
                    self.assertEqual("A", current.controller)
                    self.assertEqual({"goat", "pirate"}, engine._effective_type_parts(current)[1])
                    self.assertIn("haste", engine._combat_keywords(current))
                    layers = [effect for effect in session.state.continuous_effects if effect.sublayer in {"4", "6"}]
                    self.assertEqual(1, len({effect.timestamp for effect in layers if effect.source_id == recruiter.object_id}))
                    self.assertEqual({"4", "6"}, {effect.sublayer for effect in layers if effect.source_id == recruiter.object_id})
                self.replay(session, load=True)

class SuspectNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "suspect.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "ability-source-counter-cards.json",
            fixtures / "fixed-evasion-grants.json",
            fixtures / "suspect-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Suspect designation",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    def test_suspect_shape_and_production_fail_closed(self):
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.rules.suspect_shapes import suspect_node_capabilities
        from quorune.suspect_model import SUSPECT_CAPABILITY, SUSPECT_MECHANIC, SUSPECT_OPERATION
        from scripts.update_capability_evidence import build_index, discover_tests

        source = self.db.lookup("Caught Red-Handed")
        self.assertEqual("exact", compile_oracle_card(source, capability_registry=self.registry).status)
        with patch("quorune.compiler.resolution_effect_templates.suspect_effect_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(source, capability_registry=self.registry).status)
        schema = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["artifact"], "count": 1}
        self.assertEqual((), suspect_node_capabilities(
            effects=({"op": SUSPECT_OPERATION, "card": "$target.0"},),
            target_schema=schema, mechanic_ids=(SUSPECT_MECHANIC, "cr-115-targets"),
        ))
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == SUSPECT_CAPABILITY).update(
            status="blocked", blockers=["test withdraws Suspect authority"],
        )
        registry = CapabilityRegistry(raw)
        evidence = build_index(
            registry_value=raw,
            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()),
        )
        registry.mark_evidence_verified(validate_capability_evidence_index(evidence, registry=registry))
        self.assertNotEqual("exact", compile_oracle_card(source, capability_registry=registry).status)

    def test_actual_caught_keeps_suspicion_after_control_and_haste_expire(self):
        session = self.session(70160001)
        spell = self.add(session.engine, "Caught Red-Handed", zone="hand")
        bounce = self.add(session.engine, "Boomerang", seat="B", zone="hand")
        self.add(session.engine, "Island", seat="B", ref="suspect-first-island")
        self.add(session.engine, "Island", seat="B", ref="suspect-second-island")
        target = self.add(session.engine, "Generic Bound Body", seat="B")
        target.tapped = True
        self.assert_closed(session, spell)
        self.prepare(session, mana={"C": 4, "R": 1})
        self.checkpoint(session)
        self.cast_for(session, "A", spell, [target.ref])
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[target.object_id]
        self.assertEqual(("A", False), (current.controller, current.tapped))
        self.assertTrue({"haste", "menace"}.issubset(session.engine._combat_keywords(current)))
        designation = current.suspected_at
        self.assertIsNotNone(designation)
        self.assertIn('"suspected": true', json.dumps(session.packet("pilot:D", full=True)))
        turn = session.state.turn_sequence
        self.until(session, lambda game: game.state.turn_sequence != turn)
        current = session.state.cards[target.object_id]
        self.assertEqual(("B", designation), (current.controller, current.suspected_at))
        self.assertIn("menace", session.engine._combat_keywords(current))
        self.assertNotIn("haste", session.engine._combat_keywords(current))
        incarnation = current.logical_object_id
        self.cast_for(session, "B", bounce, [current.ref])
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[target.object_id]
        self.assertEqual(("hand", None), (current.zone, current.suspected_at))
        self.assertNotEqual(incarnation, current.logical_object_id)
        self.replay(session, load=True)

    def test_actual_suspect_block_offers_follow_effective_ability_loss(self):
        for blanked in (False, True):
            with self.subTest(blanked=blanked):
                session = self.session(70160002 + int(blanked))
                spell = self.add(session.engine, "Caught Red-Handed", seat="B", zone="hand")
                frog = self.add(session.engine, "Turn to Frog", seat="B", zone="hand")
                attacker = self.add(session.engine, "Generic Bound Body", ref="suspect-attacker")
                attacker.acquired_control_turn_count = -1
                target = self.add(session.engine, "Generic Bound Body", seat="B", ref="suspect-blocker")
                ordinary = self.add(session.engine, "Generic Bound Body", seat="B", ref="ordinary-blocker")
                for source in (spell, frog):
                    self.assert_closed(session, source)
                self.prepare(session)
                self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers")
                session.state.players["B"].mana_pool.update({"C": 5, "R": 1, "U": 1})
                self.checkpoint(session)
                self.attack(session, [(attacker, "B")])
                self.cast_for(session, "B", spell, [target.ref], reserve={"C": 1, "U": 1})
                self.assertIsNone(self.resolve(session))
                designation = session.state.cards[target.object_id].suspected_at
                if blanked:
                    self.cast_for(session, "B", frog, [target.ref])
                    self.assertIsNone(self.resolve(session))
                current = session.state.cards[target.object_id]
                self.assertIsNotNone(designation)
                self.assertEqual(designation, current.suspected_at)
                self.assertEqual(not blanked, "menace" in session.engine._combat_keywords(current))
                self.until(session, lambda game: game.state.pending_decision.kind == "combat.blockers")
                legal = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
                self.assertEqual([attacker.ref], legal[ordinary.ref])
                self.assertEqual(blanked, attacker.ref in legal.get(target.ref, ()))
                command = {"action_id": "block", "blocks": {target.ref: attacker.ref}}
                before = authoritative_state_hash(session.state)
                result = session.act("pilot:B", command)
                self.assertEqual(blanked, result.ok, result.summary)
                if not blanked:
                    self.assertEqual(before, authoritative_state_hash(session.state))
                self.replay(session, load=True)

    def test_actual_person_of_interest_makes_the_token_after_the_source_leaves(self):
        session = self.session(70160004)
        source = self.add(session.engine, "Person of Interest", zone="hand")
        bounce = self.add(session.engine, "Boomerang", seat="B", zone="hand")
        for card in (source, bounce):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 3, "R": 1})
        session.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(session)
        self.cast_for(session, "A", source)
        self.resolve_top(session)
        self.assertEqual(1, len(session.state.stack))
        self.cast_for(session, "B", bounce, [source.ref])
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[source.object_id]
        self.assertEqual(("hand", None), (current.zone, current.suspected_at))
        token, = [card for card in session.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(("A", "Detective Token", None), (token.controller, token.printed_name, token.suspected_at))
        self.assertEqual({"detective"}, session.engine._effective_type_parts(token)[1])
        self.assertEqual((2, 2), tuple(session.engine._numeric_stat(token.object_id, stat) for stat in ("power", "toughness")))
        self.replay(session, load=True)

    def test_actual_lammasu_gains_life_when_no_optional_target_is_announced(self):
        session = self.session(70160005)
        source = self.add(session.engine, "Absolving Lammasu", zone="hand")
        caught = self.add(session.engine, "Caught Red-Handed", zone="hand")
        former_suspect = self.add(session.engine, "Generic Bound Body", ref="lammasu-former-suspect")
        other = self.add(session.engine, "Generic Bound Body", seat="B")
        removal = self.add(session.engine, "Murder", seat="B", zone="hand")
        for card in (source, removal):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 10, "R": 1, "W": 1})
        session.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(session)
        self.cast_for(session, "A", caught, [former_suspect.ref], reserve={"W": 1})
        self.assertIsNone(self.resolve(session))
        self.assertIsNotNone(session.state.cards[former_suspect.object_id].suspected_at)
        self.cast_for(session, "A", source)
        self.assertIsNone(self.resolve(session))
        self.assertIsNone(session.state.cards[former_suspect.object_id].suspected_at)
        self.cast_for(session, "B", removal, [source.ref])
        self.resolve_top(session)
        self.target(session, "A", [])
        life = session.state.players["A"].life
        self.assertIsNone(self.resolve(session))
        self.assertEqual(life + 3, session.state.players["A"].life)
        self.assertIsNone(session.state.cards[other.object_id].suspected_at)
        self.replay(session, load=True)

    def grouped_payment_scene(self, seed):
        session = self.session(seed)
        doubt = self.add(session.engine, "Reasonable Doubt", zone="hand")
        spell = self.add(session.engine, "Boomerang", seat="B", zone="hand")
        response = self.add(session.engine, "Counterspell", seat="D", zone="hand")
        suspect = self.add(session.engine, "Generic Bound Body", seat="C", ref="payment-suspect")
        bounced = self.add(session.engine, "Generic Bound Body", seat="D", ref="payment-bounced")
        for card in (doubt, spell, response):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 1, "U": 1})
        session.state.players["B"].mana_pool.update({"U": 2, "C": 2})
        session.state.players["D"].mana_pool["U"] = 2
        self.checkpoint(session)
        offers = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"] == "cast:" + doubt.ref for row in offers))
        self.cast_for(session, "B", spell, [bounced.ref], reserve={"C": 2})
        stack_ref = session.state.stack[-1].ref
        self.priority(session, "A")
        return session, doubt, spell, response, suspect, bounced, stack_ref

    def test_actual_reasonable_doubt_binds_the_current_payer_and_replays_paid_resolution(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime

        session, doubt, spell, _, suspect, bounced, stack_ref = self.grouped_payment_scene(70160010)
        offered = self.action(session, "A", doubt)
        groups = {group["id"]: group for group in offered["target_schema"]["groups"]}
        self.assertIn(stack_ref, groups["clause_0"]["legal_refs"])
        self.assertIn(suspect.ref, groups["clause_1"]["legal_refs"])
        original = session.engine.semantics.get(f"{doubt.oracle_id}:spell:front")
        wrong_role = {**original.effects[0], "player": "$target_group.clause_1.current_controller.0"}
        altered = replace(original, effects=[wrong_role, *original.effects[1:]])
        self.assertFalse(bind_semantic_program_runtime(
            altered, capability_registry=self.registry, profile="commander_review",
        )["strict"])

        creature_target = {"group": "clause_1", "ref": suspect.ref}
        command = {"action_id": offered["id"], "pay": "auto"}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {**command, "targets": [creature_target]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        targets = [{"group": "clause_0", "ref": stack_ref}, creature_target]
        cast = session.act("pilot:A", {**command, "targets": targets})
        self.assertTrue(cast.ok, cast.summary)
        pending = self.resolve(session)
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual(["pilot:B"], session.pending_principals())
        self.assertEqual(2, session.packet("pilot:B", full=True)["decision"]["ctx"]["cost"]["GENERIC"])
        self.assertIsNone(session.packet("pilot:C", full=True)["decision"])
        before = authoritative_state_hash(session.state)
        payment = {"action_id": "choose", "pay": True}
        self.assertFalse(session.act("pilot:A", payment).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        result = session.act("pilot:B", payment)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, session.state.players["B"].mana_pool["C"])
        self.assertIsNotNone(session.state.cards[suspect.object_id].suspected_at)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        self.assertEqual("hand", session.state.cards[bounced.object_id].zone)
        self.replay(session, load=True)

    def test_actual_reasonable_doubt_resolves_legal_groups_and_allows_omission(self):
        cases = ((True, True), (False, True), (False, False))
        for index, (selected, remove_spell) in enumerate(cases):
            with self.subTest(selected=selected, remove_spell=remove_spell):
                session, doubt, spell, response, suspect, bounced, stack_ref = self.grouped_payment_scene(70160020 + index)
                offered = self.action(session, "A", doubt)
                targets = [{"group": "clause_0", "ref": stack_ref}]
                if selected:
                    targets.append({"group": "clause_1", "ref": suspect.ref})
                cast = session.act("pilot:A", {"action_id": offered["id"], "pay": "auto", "targets": targets})
                self.assertTrue(cast.ok, cast.summary)
                if remove_spell:
                    self.cast_for(session, "D", response, [stack_ref])
                    self.resolve_top(session)
                else:
                    self.assertEqual("semantic.choice", self.resolve(session).kind)
                    result = session.act("pilot:B", {"action_id": "choose", "pay": False})
                    self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(selected, session.state.cards[suspect.object_id].suspected_at is not None)
                self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
                self.assertEqual("graveyard", session.state.cards[doubt.object_id].zone)
                self.assertEqual("battlefield", session.state.cards[bounced.object_id].zone)
                self.replay(session, load=True)

    def test_actual_counter_and_board_clauses_resolve_in_their_separate_groups(self):
        for index, (name, zone, damage) in enumerate((
            ("Lost in the Mist", "hand", 0), ("Suffocating Blast", "battlefield", 3),
        )):
            with self.subTest(spell=name):
                session = self.session(70160030 + index)
                source = self.add(session.engine, name, zone="hand")
                victim = self.add(session.engine, "Boomerang", seat="B", zone="hand")
                board = self.add(session.engine, "Generic Bound Body", seat="C", ref="mixed-board-target")
                other = self.add(session.engine, "Generic Bound Body", seat="D", ref="mixed-bounce-target")
                for card in (source, victim):
                    self.assert_closed(session, card)
                self.prepare(session, mana={"C": 4, "U": 2, "R": 2})
                session.state.players["B"].mana_pool["U"] = 2
                self.checkpoint(session)
                self.cast_for(session, "B", victim, [other.ref])
                stack_ref = session.state.stack[-1].ref
                self.priority(session, "A")
                offer = self.action(session, "A", source)
                targets = [{"group": "clause_0", "ref": stack_ref}, {"group": "clause_1", "ref": board.ref}]
                cast = session.act("pilot:A", {"action_id": offer["id"], "pay": "auto", "targets": targets})
                self.assertTrue(cast.ok, cast.summary)
                self.assertIsNone(self.resolve(session))
                self.assertEqual("graveyard", session.state.cards[victim.object_id].zone)
                current = session.state.cards[board.object_id]
                self.assertEqual((zone, damage), (current.zone, current.marked_damage))
                self.assertEqual("battlefield", session.state.cards[other.object_id].zone)
                self.replay(session, load=True)

    def test_actual_essence_capture_uses_its_creature_spell_and_owned_creature_groups(self):
        session = self.session(70160032)
        source = self.add(session.engine, "Essence Capture", zone="hand")
        victim = self.add(session.engine, "Generic Bound Body", seat="B", zone="hand", ref="capture-victim")
        own = self.add(session.engine, "Generic Bound Body", ref="capture-owned")
        foreign = self.add(session.engine, "Generic Bound Body", seat="C", ref="capture-foreign")
        self.assert_closed(session, source)
        self.prepare(session, actor="B", active="B", mana={"W": 1})
        session.state.players["A"].mana_pool["U"] = 2
        self.checkpoint(session)
        self.cast_for(session, "B", victim)
        stack_ref = session.state.stack[-1].ref
        self.priority(session, "A")
        offer = self.action(session, "A", source)
        groups = {group["id"]: group for group in offer["target_schema"]["groups"]}
        self.assertIn(stack_ref, groups["clause_0"]["legal_refs"])
        self.assertIn(own.ref, groups["clause_1"]["legal_refs"])
        self.assertNotIn(foreign.ref, groups["clause_1"]["legal_refs"])
        targets = [{"group": "clause_0", "ref": stack_ref}, {"group": "clause_1", "ref": own.ref}]
        cast = session.act("pilot:A", {"action_id": offer["id"], "pay": "auto", "targets": targets})
        self.assertTrue(cast.ok, cast.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[victim.object_id].zone)
        self.assertEqual({"+1/+1": 1}, session.state.cards[own.object_id].counters)
        self.replay(session, load=True)

    def test_akroan_conscriptor_and_jeering_instigator_exclude_source_and_replay(self):
        from dataclasses import replace
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantics import SemanticRegistry

        fixture_cards = [
            {
                "oracle_id": "54216953-c575-4e08-9bee-384721c0bc4d",
                "name": "Akroan Conscriptor",
                "mana_cost": "{4}{R}", "cmc": 5.0,
                "type_line": "Creature — Human Shaman",
                "oracle_text": (
                    "Heroic — Whenever you cast a spell that targets this creature, "
                    "gain control of another target creature until end of turn. "
                    "Untap that creature. It gains haste until end of turn."
                ),
                "power": "3", "toughness": "2", "loyalty": None, "defense": None,
                "colors": ["R"], "color_identity": ["R"], "keywords": ["Heroic"],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2014-02-07",
            },
            {
                "oracle_id": "170adfe9-ffbe-40b1-b665-e756e7eb0302",
                "name": "Jeering Instigator",
                "mana_cost": "{1}{R}", "cmc": 2.0,
                "type_line": "Creature — Goblin Rogue",
                "oracle_text": (
                    "Morph {2}{R} (You may cast this card face down as a 2/2 creature for {3}. "
                    "Turn it face up any time for its morph cost.)\n"
                    "When this creature is turned face up, if it's your turn, "
                    "gain control of another target creature until end of turn. "
                    "Untap that creature. It gains haste until end of turn."
                ),
                "power": "2", "toughness": "1", "loyalty": None, "defense": None,
                "colors": ["R"], "color_identity": ["R"], "keywords": ["Morph"],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2015-01-17",
            },
            {
                "oracle_id": "fixture:akroan-pump",
                "name": "Test Target Growth",
                "mana_cost": "{G}", "cmc": 1.0,
                "type_line": "Instant",
                "oracle_text": "Target creature gets +1/+1 until end of turn.",
                "power": None, "toughness": None, "loyalty": None, "defense": None,
                "colors": ["G"], "color_identity": ["G"], "keywords": [],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2024-01-01",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "akroan.json"
            fixture.write_text(json.dumps({
                "schema_version": 1, "source": "Pinned Akroan Conscriptor witness", "cards": fixture_cards,
            }), encoding="utf-8")
            db_path = Path(tmp) / "akroan.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                fixture,
            ], db_path)
            db = CardDatabase(db_path)
            try:
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                sem = SemanticRegistry()
                for name in ("Akroan Conscriptor", "Jeering Instigator"):
                    with self.subTest(name=name):
                        rec = db.lookup(name, fuzzy=False)
                        ir = compile_oracle_card(rec, **options)
                        self.assertEqual("exact", ir.status, ir.material_residuals)
                        prog = compile_best_available_card_program(db, rec, semantic_registry=sem, **options)
                        bound = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                        self.assertTrue(bound["strict_capability_ready"], bound)
                        self.assertEqual("capability_closed", bound["trust_basis"])
                        # Negative: invalid target modifier fails closed.
                        bad = replace(rec, oracle_text=rec.oracle_text.replace("another target creature", "every target creature"))
                        self.assertNotEqual("exact", compile_oracle_card(bad, **options).status)

                saved = self.db
                try:
                    self.db = db
                    session = self.session(70160099)
                    conscriptor = self.add(session.engine, "Akroan Conscriptor", ref="akroan-a")
                    victim = self.add(session.engine, "Generic Bound Body", seat="B", ref="victim-b")
                    victim.tapped = True
                    pump = self.add(session.engine, "Test Target Growth", zone="hand", ref="pump-a")
                    self.assert_closed(session, conscriptor)
                    self.prepare(session, mana={"G": 1})
                    self.checkpoint(session)
                    cast = session.act("pilot:A", {"action_id": f"cast:{pump.ref}", "targets": [conscriptor.ref], "pay": "auto"})
                    self.assertTrue(cast.ok, cast.summary)
                    pending = session.state.pending_decision
                    self.assertIsNotNone(pending)
                    self.assertEqual("semantic.target", pending.kind)
                    legal = session.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
                    self.assertIn(victim.ref, legal)
                    self.assertNotIn(conscriptor.ref, legal)
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act("pilot:A", {"action_id": "choose", "targets": [conscriptor.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    session = self.replay(session, load=True)
                    choose = session.act("pilot:A", {"action_id": "choose", "targets": [victim.ref]})
                    self.assertTrue(choose.ok, choose.summary)
                    self.assertIsNone(self.resolve(session))
                    stolen = session.state.cards[victim.object_id]
                    self.assertEqual("A", stolen.controller)
                    self.assertFalse(stolen.tapped)
                    self.assertIn("haste", session.engine._combat_keywords(stolen))
                    self.replay(session, load=True)
                finally:
                    self.db = saved
            finally:
                db.close()
