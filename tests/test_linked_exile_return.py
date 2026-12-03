from __future__ import annotations

"""CR 400.7j/603.7c: follow the exiled incarnation, never a reused card ID."""

import unittest
import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from quorune.carddb import CardRecord
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.compiler.linked_exile_return_templates import linked_exile_return_effect_template
from quorune.rules.linked_exile_return_shapes import linked_exile_return_node_capabilities
from quorune.linked_exile_return import resolve_linked_exile_return, return_linked_exiled_objects
from quorune.linked_exile_return_model import LinkedExileReturnSpec
from quorune.errors import GameRuleError
from pathlib import Path
import tempfile
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.session import CommanderSession
from quorune.record import checkpoint_envelope, authoritative_state_hash, replay_record
from quorune.oracle_ir import register_generated_programs
from common import ROOT, keep_all
from inherited_composition_fixture import InheritedNativeFixture
from scripts.build_test_database import build_fixture_database


def record(text: str, *, type_line: str = "Instant") -> CardRecord:
    return CardRecord(
        oracle_id="fixture:linked-exile-return", name="Generic Exile Return Fixture",
        mana_cost="{1}{W}", mana_value=2, type_line=type_line,
        oracle_text=text, power="2" if "Creature" in type_line else None,
        toughness="3" if "Creature" in type_line else None, loyalty=None,
        defense=None, colors=("W",), color_identity=("W",), keywords=(),
        produced_mana=(), layout="normal", released_at="2026-01-01",
        legalities={"commander": "legal"}, faces=(), raw={},
    )


class LinkedExileReturnCompilerTests(unittest.TestCase):
    def test_printed_linked_abilities_share_one_pair_and_preserve_trigger_and_target_scope(self):
        from quorune.rules.linked_exile_return_shapes import linked_ability_exile_runtime_dependencies

        text = ("When this creature enters, you may exile another target creature.\n"
                "When this creature leaves the battlefield, return the exiled card to the battlefield under its owner's control.")
        options = dict(capability_registry=load_default_capability_registry(), capability_profile="commander_review")
        card = record(text, type_line="Creature — Cleric")
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, departure = ir.faces[0].nodes
        self.assertEqual(("permanent.enter.self", "permanent.leave.self"), (entry.event, departure.event))
        self.assertEqual((1, 2), (entry.span.line, departure.span.line))
        self.assertIs(entry.target_schema["source_exclusion"], True)
        self.assertIsNone(departure.target_schema)
        self.assertEqual("offer_optional_effect", entry.effects[0]["op"])
        exiling, = entry.effects[0]["effects"]
        returning, = departure.effects
        self.assertEqual(exiling["binding_id"], returning["binding_id"])
        self.assertEqual(("exile", "return"), (exiling["phase"], returning["phase"]))
        self.assertEqual("linked_ability", exiling["spec"]["timing"])
        self.assertEqual(3, returning["spec"]["schema_version"])
        for node in (entry, departure):
            program = dict(effects=node.effects, target_schema=node.target_schema, active_zone=node.active_zone,
                           event=node.event, event_condition=None, handlers=(), cost_schema=None)
            required = linked_ability_exile_runtime_dependencies(SimpleNamespace(**program))
            self.assertIn("zone.exile.linked_ability_pair", required)
            self.assertIn("zone.linked_exile_return.fixed", required)
            for change in ({"event": "resolve"}, {"active_zone": "graveyard"}, {"event_condition": {"field": "card"}}):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    linked_ability_exile_runtime_dependencies(SimpleNamespace(**{**program, **change}))
        for unsupported in (
            text + "\nWhen this creature enters, exile target land.",
            text.replace("When this creature leaves", "When another creature leaves"),
            text.replace("to the battlefield under its owner's control", "to its owner's hand"),
        ):
            with self.subTest(unsupported=unsupported):
                candidate = compile_oracle_card(record(unsupported, type_line="Creature — Cleric"), **options)
                self.assertFalse(any("zone.exile.linked_ability_pair" in node.capability_dependencies
                                     for node in candidate.faces[0].nodes))

    def test_optional_cardinality_and_source_exclusion_are_independent(self):
        registry = load_default_capability_registry()
        for subject, maximum, optional, excluded in (
            ("up to one target creature you control", 1, True, False),
            ("another target creature you control", 1, False, True),
            ("up to one other target creature you control", 1, True, True),
            ("up to two other target creatures you control", 2, True, True),
        ):
            with self.subTest(subject=subject):
                reference = "those cards" if maximum > 1 else "that card"
                card = record(
                    "{W}: Exile " + subject + ", then return " + reference + " to the battlefield.",
                    type_line="Creature — Test",
                )
                ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                schema = ir.faces[0].nodes[0].target_schema
                self.assertEqual(excluded, bool(schema.get("source_exclusion")), schema)
                self.assertEqual(maximum, schema.get("up_to" if optional else "count"), schema)
                self.assertNotIn("count" if optional else "up_to", schema)

    def test_optional_qualifier_erasure_compiler_mutant_is_killed(self):
        import quorune.compiler.resolution_effect_templates as owner

        original = owner.linked_exile_return_effect_template

        def erase_optional_qualifier(text, **kwargs):
            return original(text.replace("up to one other target", "another target"), **kwargs)

        registry = load_default_capability_registry()
        card = record(
            "{W}: Exile up to one other target creature you control, then return that card to the battlefield.",
            type_line="Creature — Test",
        )
        with patch.object(owner, "linked_exile_return_effect_template", erase_optional_qualifier):
            ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status)
        with self.assertRaises(AssertionError):
            self.assertEqual(1, ir.faces[0].nodes[0].target_schema.get("up_to"))

    def test_cohort_measurement_counts_net_exact_nodes_not_promoted_carriers(self):
        from scripts.work_selection_cohort_measurements import _bound_effect_program_measurement
        frontier={"cards":[{"oracle_id":"fixture:composition","oracle_ir_status":"partial","abilities":[
            {"face_id":"front","ability_id":"old","status":"exact","residuals":[]},
            {"face_id":"front","ability_id":"first","status":"unresolved","residuals":[{}]},
            {"face_id":"front","ability_id":"second","status":"unresolved","residuals":[{}]},
        ]}]}
        nodes=tuple(SimpleNamespace(node_id=identity,exact=True,capability_dependencies=("zone.linked_exile_return.fixed",)) for identity in ("first","second"))
        ir=SimpleNamespace(status="partial",faces=(SimpleNamespace(face_id="front",nodes=nodes),))
        with patch("scripts.work_selection_cohort_measurements.compile_oracle_card",return_value=ir):
            measurement=_bound_effect_program_measurement(frontier=frontier,bundle_id="bundle:fixture",probe_id="linked-exile-return-existing-owner-v2",
                cards_by_oracle_id={"fixture:composition":SimpleNamespace(oracle_text="Exile target creature, then return it to the battlefield.")},
                coverage={"minimum_complete_card_gain":50,"minimum_exact_ability_gain":100,"minimum_material_residual_reduction":100},cohort_fingerprint="fixture",database=object())
        self.assertEqual(1,measurement["exact_ability_gain"])
        self.assertEqual(2,measurement["material_residual_reduction"])

    def test_closed_descriptor_has_exact_capability_shape(self):
        compiled = linked_exile_return_effect_template("Exile target creature, then return that card to the battlefield under its owner's control.", card_name="Generic")
        self.assertIsNotNone(compiled)
        _, effects, schema, mechanics = compiled
        self.assertIn("zone.linked_exile_return.fixed", linked_exile_return_node_capabilities(effects=effects, target_schema=schema, mechanic_ids=mechanics))
        for altered in (
            ({**effects[0], "unknown": True}, effects[1]),
            (effects[0], {**effects[1], "binding_id": "blink:different"}),
            ({**effects[0], "spec": {**effects[0]["spec"], "tapped": 1}}, effects[1]),
        ):
            with self.subTest(altered=altered):
                self.assertEqual((), linked_exile_return_node_capabilities(effects=altered, target_schema=schema, mechanic_ids=mechanics))

    def test_missing_linked_return_dependency_is_fail_closed(self):
        from quorune.rules.capabilities import CapabilityRegistry
        import json
        from pathlib import Path
        value = json.loads((Path(__file__).parents[1] / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        for dependency in ("target.revalidate_resolution", "zone.change.destination_replacement", "trigger.placement.apnap"):
            changed = deepcopy(value)
            next(row for row in changed["capabilities"] if row["id"] == dependency)["status"] = "blocked"
            registry = CapabilityRegistry(changed)
            closure = registry.closure(("zone.linked_exile_return.fixed",), profile="commander_review")
            self.assertFalse(closure.trusted)
            self.assertIn("status:"+dependency+":blocked",closure.blockers)


class LinkedExileReturnRuntimeContractTests(unittest.TestCase):
    def test_loop_witness_retains_one_anchor_and_rejects_malformed_history(self):
        from quorune.mandatory_loop_model import MandatoryLinkedLoopWatch

        witness = MandatoryLinkedLoopWatch()
        for index, digest in enumerate(("a" * 64, "b" * 64, "c" * 64, "a" * 64, "b" * 64, "c" * 64)):
            witness, repeated = witness.observe(digest, f"trigger-{index}")
            self.assertFalse(repeated)
            self.assertEqual(witness, MandatoryLinkedLoopWatch.from_dict(witness.to_dict()))
        self.assertFalse(witness.observe("a" * 64, "trigger-5")[1])
        self.assertTrue(witness.observe("a" * 64, "trigger-6")[1])
        for change in ({"schema_version": True}, {"stride": 3}, {"distance": 4}, {"cursor": None}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                MandatoryLinkedLoopWatch.from_dict({**witness.to_dict(), **change})

    def test_source_placeholder_excludes_absent_and_reentered_incarnations(self):
        from quorune.semantic_runtime.values import resolve_semantic_value
        card=SimpleNamespace(object_id="source",ref="SOURCE",logical_object_id="new",zone="battlefield",phased_out=False)
        host=SimpleNamespace(state=SimpleNamespace(cards={"source":card}))
        item=SimpleNamespace(source_object_id="source",context={"source_logical_object_id":"old"})
        self.assertIsNone(resolve_semantic_value(host,"$source.zone_object",item))
        card.logical_object_id="old";card.zone="hand"
        self.assertIsNone(resolve_semantic_value(host,"$source.zone_object",item))
        card.zone="battlefield"
        self.assertEqual("SOURCE",resolve_semantic_value(host,"$source.zone_object",item))

    def test_return_keyword_uses_new_identity_and_cleanup_expiration(self):
        from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
        from quorune.model import GameState
        host,card,_=self.host()
        host.state=GameState(game_id='linked-return-contract',config=GameConfig(seed=1),players={},
            cards=host.state.cards,deck_names={},commander_oracle_ids={},turn_order=list(host.active_seats),
            current_turn=None,last_normal_turn_player=None,stack=host.state.stack,turn_sequence=1,event_sequence=1)
        host._effective_card_data=lambda current:{'prohibited_keywords':()}
        card.zone="exile";card.logical_object_id="exile@2"
        host.state.continuous_effects=[]
        host._next_ref=lambda prefix:prefix+"1"
        host._next_zone_timestamp=lambda:1
        def move(owner,changes,**kwargs):
            card.zone="battlefield";card.logical_object_id="returned@3"
            return [card]
        effect={"op":"return_linked_exiled_objects","objects":[{"object_id":card.object_id,"ref":card.ref,"logical_object_id":"exile@2"}],"spec":LinkedExileReturnSpec(keywords=("First Strike",)).to_dict(),"_runtime_source":self.source()}
        with patch("quorune.linked_exile_return.ZoneTransitionOwner.move_cards_simultaneously",move):
            self.assertEqual([card.ref],return_linked_exiled_objects(host,effect,actor="A",operation=effect["op"],reason="fixture"))
        self.assertEqual("returned@3",host.state.continuous_effects[0].locked_objects[0].logical_object_id)
        self.assertEqual('add_ability',host.state.continuous_effects[0].operations[0].op)
        self.assertEqual('First Strike',host.state.continuous_effects[0].operations[0].value)
        self.assertEqual(1,expire_end_of_turn_continuous_effects(host.state))
        self.assertEqual([],host.state.continuous_effects)

    def host(self):
        card = SimpleNamespace(object_id="object", ref="OBJECT", logical_object_id="object@1", zone="battlefield", owner="B", controller="A", phased_out=False, is_token=False, is_spell_copy=False)
        item = SimpleNamespace(ref="STACK", context={})
        host = SimpleNamespace(state=SimpleNamespace(cards={"object":card}, stack=[item], turn_sequence=1, event_sequence=1), active_seats=("A", "B", "C", "D"))
        host._resolve_object = lambda actor, ref, zones: card if card.ref == ref and card.zone in zones else self.fail("Invalid generic fixture reference")
        return host, card, item

    @staticmethod
    def source():
        return {"stack_ref":"STACK", "object_id":None, "logical_object_id":None, "card_ref":None}

    def test_committed_exile_identity_and_return_incarnation_are_distinct(self):
        host, card, item = self.host()
        def move(owner, changes, **kwargs):
            for _, zone in changes:
                card.zone = zone
                card.logical_object_id = "object@2" if zone == "exile" else "object@3"
                if zone == "battlefield": card.controller = kwargs["destination_controllers"]["object"]
            return [card]
        spec = LinkedExileReturnSpec().to_dict()
        common = {"op":"linked_exile_return", "binding_id":"blink:fixture", "spec":spec, "_runtime_source":self.source()}
        with patch("quorune.linked_exile_return.ZoneTransitionOwner.move_cards_simultaneously", move):
            resolve_linked_exile_return(host, {**common,"phase":"exile","cards":["OBJECT"]}, actor="A",operation="linked_exile_return",reason="fixture")
            binding = item.context["linked_exile_returns"]["blink:fixture"]
            self.assertEqual("object@2", binding["objects"][0]["logical_object_id"])
            resolve_linked_exile_return(host, {**common,"phase":"return"}, actor="A",operation="linked_exile_return",reason="fixture")
        self.assertEqual(("battlefield", "B", "object@3"), (card.zone, card.controller, card.logical_object_id))
        self.assertTrue(binding["completed"])
        with self.assertRaises(GameRuleError):
            resolve_linked_exile_return(host, {**common,"phase":"return"},actor="A",operation="linked_exile_return",reason="fixture")

    def test_stale_exiled_incarnations_and_tokens_do_not_return(self):
        host, card, _ = self.host()
        objects=[{"object_id":"object","ref":"OBJECT","logical_object_id":"object@2"}]
        effect={"op":"return_linked_exiled_objects","objects":objects,"spec":LinkedExileReturnSpec().to_dict()}
        for zone, incarnation, token in (("exile","object@3",False),("hand","object@2",False),("exile","object@2",True)):
            with self.subTest(zone=zone, incarnation=incarnation, token=token):
                card.zone, card.logical_object_id, card.is_token = zone, incarnation, token
                with patch("quorune.linked_exile_return.ZoneTransitionOwner.move_cards_simultaneously") as move:
                    self.assertEqual([],return_linked_exiled_objects(host,effect,actor="A",operation=effect["op"],reason="fixture"))
                    move.assert_not_called()

    def test_identity_guard_mutant_is_killed(self):
        host, card, _ = self.host()
        card.zone = "exile"
        effect={"op":"return_linked_exiled_objects","objects":[{"object_id":"object","ref":"OBJECT","logical_object_id":"old"}],"spec":LinkedExileReturnSpec().to_dict()}
        with patch("quorune.linked_exile_return._eligible_exiled",return_value=(card,)), patch("quorune.linked_exile_return.ZoneTransitionOwner.move_cards_simultaneously",return_value=[card]):
            card.zone = "battlefield"
            with self.assertRaises(AssertionError):
                self.assertEqual([],return_linked_exiled_objects(host,effect,actor="A",operation=effect["op"],reason="fixture"))

class LinkedExileReturnIntegratedCompilerTests(unittest.TestCase):
    def test_repeated_modal_blink_instructions_have_distinct_binding_ids(self):
        from quorune.targets import mode_effects
        ir=compile_oracle_card(record("Choose two —\n• Exile target creature, then return it to the battlefield under its owner's control.\n• Exile target creature, then return it to the battlefield under its owner's control.\n• Draw a card."),capability_registry=load_default_capability_registry(),capability_profile="commander_review")
        self.assertEqual("exact",ir.status)
        node=ir.faces[0].nodes[0]
        effects=mode_effects(node.target_schema,["mode_1","mode_2"],target_groups={"mode_1_target_1":["FIRST"],"mode_2_target_1":["SECOND"]})
        bindings=[effect["binding_id"] for effect in effects if effect.get("phase")=="exile"]
        self.assertEqual(2,len(bindings));self.assertEqual(2,len(set(bindings)))

    def test_immediate_and_delayed_blink_share_a_typed_lifecycle(self):
        cases = (
            ("Exile target creature you control, then return that card to the battlefield under its owner's control.", "Instant", "immediate", False),
            ("Exile another target nonland permanent. Return it to the battlefield tapped under your control at the beginning of the next end step.", "Instant", "next_end_step", True),
            ("{1}{W}: Exile this creature. Return it to the battlefield under its owner's control at the beginning of the next end step.", "Creature — Test", "next_end_step", False),
            ("Whenever this creature attacks, exile another target creature. Return that card to the battlefield under its owner's control at the beginning of the next end step.", "Creature — Test", "next_end_step", False),
            ("Exile up to two target creatures you control, then return those cards to the battlefield under their owner's control.", "Instant", "immediate", False),
        )
        registry = load_default_capability_registry()
        for text, type_line, timing, tapped in cases:
            with self.subTest(text=text):
                ir = compile_oracle_card(record(text, type_line=type_line), capability_registry=registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status)
                effects = [effect for face in ir.faces for node in face.nodes for effect in node.effects]
                blink = next(effect for effect in effects if effect.get("op") == "linked_exile_return")
                self.assertEqual(timing, blink["spec"]["timing"])
                self.assertIs(tapped, blink["spec"]["tapped"])

    def test_optional_blink_is_one_choice_over_the_validated_pair(self):
        registry=load_default_capability_registry()
        ir=compile_oracle_card(record("When this creature enters, you may exile another target creature you control, then return it to the battlefield under its owner's control.",type_line="Creature — Test"),capability_registry=registry,capability_profile="commander_review")
        self.assertEqual("exact",ir.status)
        node=ir.faces[0].nodes[0]
        self.assertEqual("offer_optional_effect",node.effects[0]["op"])
        self.assertEqual(["exile","return"],[effect["phase"] for effect in node.effects[0]["effects"]])

    def test_unrepresented_linked_and_transformed_forms_remain_residual(self):
        registry = load_default_capability_registry()
        for text in (
            "Exile target creature until this creature leaves the battlefield.",
            "Exile target creature, then return that card to the battlefield transformed under your control.",
            "Exile target creature. If it was a Pirate, draw a card. Return it to the battlefield under your control.",
            "Exile target creature and all Auras attached to it, then return those cards to the battlefield under your control.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_oracle_card(record(text), capability_registry=registry, capability_profile="commander_review").status)


class LinkedAbilityExileNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "linked-ability-exile.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/linked-exile-return-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Linked ability exile", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 24),
        ], ["Generic Bound Commander"])

    def linked_loop(self, name, seed, *, interrupt=False, alternative=False, historical=False):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_ability_exile_state import record_linked_ability_exile
        from quorune.linked_exile_return_model import ExiledObjectIdentity

        session = self.session(seed)
        held = self.add(session.engine, name, seat="A", zone="exile", ref="loop-held")
        holder = self.add(session.engine, name, seat="B", ref="loop-holder")
        entrant = self.add(session.engine, name, seat="C", zone="hand", ref="loop-entrant")
        removal = self.add(session.engine, "Disenchant", seat="C", zone="hand", ref="loop-interruption") if interrupt else None
        other = self.add(session.engine, "Generic Bound Body", seat="D", ref="loop-alternative") if alternative else None
        self.assert_closed(session, entrant)
        return_program, = session.engine.semantics.programs_for_oracle(
            holder.oracle_id, active_zone="battlefield", event="permanent.leave.self",
        )
        # Start after the second owner's entry has already established its link.
        record_linked_ability_exile(
            session.engine, source=ContinuousObjectIdentity(holder.object_id, holder.logical_object_id),
            ability_pair=return_program.effects[0]["binding_id"],
            objects=(ExiledObjectIdentity(held.object_id, held.ref, held.logical_object_id),),
        )
        if historical:
            session.state.mandatory_linked_loop = None
        self.prepare(session, actor="C", active="C", mana={"C": 6, "W": 4, "B": 4})
        self.checkpoint(session)
        self.cast(session, "C", entrant)
        return session, removal, other

    def advance_linked_loop(self, session):
        for _ in range(24):
            session.engine.pump()
            if session.state.game_over or not session.state.stack and not session.state.pending_trigger_batches:
                return None
            decision = session.state.pending_decision
            if decision.kind != "priority":
                return decision
            result = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("The linked sequence did not reach its next decision")

    def choose_loop_target(self, session, decision, *, excluded=None, target=None):
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.target", decision.kind)
        actor, = decision.actors
        refs = session.packet("pilot:" + actor, full=True)["decision"]["ctx"]["target_schema"]["legal_refs"]
        if target is None:
            target, = [ref for ref in refs if ref != excluded]
        self.assertIn(target, refs)
        result = session.act("pilot:" + actor, {"action_id": "choose", "targets": [target]})
        self.assertTrue(result.ok, result.summary)

    def assert_loop_draw(self, session):
        for _ in range(12):
            decision = self.advance_linked_loop(session)
            if session.state.game_over:
                break
            self.choose_loop_target(session, decision)
        self.assertTrue(session.state.game_over)
        self.assertTrue(session.state.draw)
        self.assertIsNone(session.state.winner)
        self.assertIsNone(session.state.pending_decision)
        self.assertIsNone(session.state.priority_player)
        self.assertEqual(["A", "B", "C", "D"], session.state.active_seats())
        self.assertEqual(1, sum(event.code == "game.draw" for event in session.state.events))
        self.assertGreaterEqual(
            sum(event.kind == "card_arrived_exile" for event in session.state.turn_history.events), 3,
        )
        self.replay(session, load=True)

    def test_mandatory_ring_loop_draws_after_resume_and_a_legal_response_can_interrupt(self):
        session, removal, _other = self.linked_loop("Oblivion Ring", 104040101, interrupt=True)
        self.choose_loop_target(session, self.advance_linked_loop(session))
        decision = self.advance_linked_loop(session)
        self.assertEqual("semantic.target", decision.kind)
        self.assertIsNotNone(session.state.mandatory_linked_loop.cursor)
        resumed = self.replay(session, load=True)
        interrupted = self.replay(session, load=True)
        source = interrupted.state.cards[interrupted.state.stack[-1].source_object_id]
        self.choose_loop_target(interrupted, interrupted.state.pending_decision)
        self.cast(interrupted, "C", removal, [source.ref])
        self.assertIsNone(self.advance_linked_loop(interrupted))
        self.assertFalse(interrupted.state.game_over)
        self.assertIsNone(interrupted.state.mandatory_linked_loop.cursor)
        self.replay(interrupted, load=True)
        self.assert_loop_draw(resumed)

    def test_mandatory_creature_exile_loop_draws_under_distinct_owners(self):
        for index, name in enumerate(("Faceless Butcher", "Faceless Devourer")):
            with self.subTest(name=name):
                session, _removal, _other = self.linked_loop(name, 104040102 + index * 10)
                self.assert_loop_draw(session)

    def test_optional_exile_loop_keeps_offering_decline(self):
        session, _removal, _other = self.linked_loop("Fiend Hunter", 104040103)
        for index in range(8):
            self.choose_loop_target(session, self.advance_linked_loop(session))
            decision = self.advance_linked_loop(session)
            self.assertIsNotNone(decision)
            self.assertEqual("semantic.choice", decision.kind)
            actor, = decision.actors
            result = session.act("pilot:" + actor, {
                "action_id": "choose", "choice": "decline" if index == 7 else "apply",
            })
            self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.advance_linked_loop(session))
        self.assertFalse(session.state.game_over)
        self.assertIsNone(session.state.mandatory_linked_loop.cursor)
        self.replay(session, load=True)

    def test_another_legal_target_leaves_the_loop_avoidable(self):
        session, _removal, alternative = self.linked_loop("Oblivion Ring", 104040104, alternative=True)
        for _ in range(7):
            self.choose_loop_target(session, self.advance_linked_loop(session), excluded=alternative.ref)
        self.choose_loop_target(session, self.advance_linked_loop(session), target=alternative.ref)
        self.assertIsNone(self.advance_linked_loop(session))
        self.assertFalse(session.state.game_over)
        self.assertEqual("exile", session.state.cards[alternative.object_id].zone)

    def test_historical_v3_without_the_witness_preserves_its_command_behavior(self):
        session, _removal, _other = self.linked_loop("Oblivion Ring", 104040105, historical=True)
        for _ in range(8):
            self.choose_loop_target(session, self.advance_linked_loop(session))
        self.assertFalse(session.state.game_over)
        self.assertNotIn("mandatory_linked_loop", session.state.to_dict(include_ephemeral=False))
        self.replay(session, load=True)

    def test_journey_early_departure_returns_nothing_and_entry_still_checks_the_old_target(self):
        session = self.session(607020101)
        journey = self.add(session.engine, "Journey to Nowhere", zone="hand", ref="linked-journey")
        body = self.add(session.engine, "Generic Bound Body", seat="B", ref="linked-journey-body")
        removal = self.add(session.engine, "Disenchant", zone="hand", ref="linked-journey-removal")
        blink = self.add(session.engine, "Cloudshift", seat="B", zone="hand", ref="linked-journey-target-blink")
        self.add(session.engine, "Generic Bound Plains", seat="B", ref="linked-journey-response-mana")
        self.assert_closed(session, journey)
        self.prepare(session, mana={"C": 2, "W": 2})
        self.checkpoint(session)
        self.cast(session, "A", journey)
        self.target(session, "A", [body.ref])
        blinked = self.replay(session, load=True)

        self.cast(session, "A", removal, [journey.ref])
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[journey.object_id].zone)
        self.assertEqual(2, len(session.state.stack))
        self.assertFalse(session.state.stack[-1].targets)
        self.resolve_top(session)
        self.assertEqual("battlefield", session.state.cards[body.object_id].zone)
        self.resolve_top(session)
        self.assertEqual("exile", session.state.cards[body.object_id].zone)
        self.assertFalse(session.state.stack)
        self.replay(session, load=True)

        previous = blinked.state.cards[body.object_id].logical_object_id
        self.cast(blinked, "B", blink, [body.ref])
        self.assertIsNone(self.resolve(blinked))
        recipient = blinked.state.cards[body.object_id]
        self.assertNotEqual(previous, recipient.logical_object_id)
        self.assertEqual("battlefield", recipient.zone)
        self.replay(blinked, load=True)

    def test_fiend_hunter_optional_exile_and_blinked_source_keep_separate_links(self):
        session = self.session(607020102)
        hunter = self.add(session.engine, "Fiend Hunter", zone="hand", ref="linked-fiend")
        first = self.add(session.engine, "Generic Bound Body", seat="B", ref="linked-fiend-first")
        second = self.add(session.engine, "Generic Bound Body", seat="C", ref="linked-fiend-second")
        blink = self.add(session.engine, "Cloudshift", zone="hand", ref="linked-fiend-source-blink")
        bounce = self.add(session.engine, "Unsummon", zone="hand", ref="linked-fiend-source-bounce")
        self.assert_closed(session, hunter)
        self.add(session.engine, "Generic Bound Plains", ref="linked-fiend-blink-mana")
        self.prepare(session, mana={"C": 4, "W": 5, "U": 3})
        self.checkpoint(session)
        self.cast(session, "A", hunter)
        self.target(session, "A", [first.ref])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        declined = self.replay(session, load=True)
        result = declined.act("pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(declined))
        self.assertEqual("battlefield", declined.state.cards[first.object_id].zone)
        self.replay(declined, load=True)

        result = session.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[first.object_id].zone)
        original = session.state.cards[hunter.object_id].logical_object_id
        self.cast(session, "A", blink, [hunter.ref])
        self.target(session, "A", [second.ref])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        result = session.act("pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertNotEqual(original, session.state.cards[hunter.object_id].logical_object_id)
        self.assertEqual(("battlefield", "B"), (session.state.cards[first.object_id].zone,
                                              session.state.cards[first.object_id].controller))
        self.assertEqual("exile", session.state.cards[second.object_id].zone)

        self.cast(session, "A", bounce, [hunter.ref])
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(("battlefield", "C"), (session.state.cards[second.object_id].zone,
                                              session.state.cards[second.object_id].controller))
        self.replay(session, load=True)

    def test_ring_returns_both_linked_auras_only_after_their_owners_choose(self):
        from quorune.attachments import attach_objects

        session = self.session(607020103)
        ring = self.add(session.engine, "Oblivion Ring", zone="hand", ref="linked-ring")
        doubler = self.add(session.engine, "Yarok, the Desecrated", ref="linked-entry-doubler")
        pacifism = self.add(session.engine, "Pacifism", seat="B", ref="linked-aura-z-b")
        robe = self.add(session.engine, "Robe of Mirrors", seat="C", ref="linked-aura-a-c")
        first = self.add(session.engine, "Generic Bound Body", seat="B", ref="linked-aura-target-b")
        second = self.add(session.engine, "Generic Bound Body", seat="C", ref="linked-aura-target-c")
        removal = self.add(session.engine, "Disenchant", zone="hand", ref="linked-ring-removal")
        wipe = self.add(session.engine, "Wrath of God", zone="hand", ref="linked-aura-no-attachment")
        private = self.add(session.engine, "Generic Bound Growth", seat="D", zone="hand", ref="linked-private-hand")
        for aura, target in ((pacifism, first), (robe, second)):
            attach_objects(session.state.cards, aura, target, source_timestamp=aura.zone_timestamp,
                           players=session.state.players)
        for card in (ring, doubler, pacifism, robe, wipe):
            self.assert_closed(session, card)
        self.prepare(session, mana={"C": 5, "W": 4})
        self.checkpoint(session)
        self.cast(session, "A", ring)
        self.target(session, "A", [pacifism.ref])
        self.target(session, "A", [robe.ref])
        self.assertIsNone(self.resolve(session))
        exiled = {aura.object_id: session.state.cards[aura.object_id].logical_object_id for aura in (pacifism, robe)}
        self.assertTrue(all(session.state.cards[key].zone == "exile" for key in exiled))
        no_subject = self.replay(session, load=True)

        self.cast(session, "A", removal, [ring.ref])
        self.assertEqual("aura.entry", self.resolve(session).kind)
        chosen = {}
        for expected_actor in ("B", "C"):
            self.assertTrue(all(session.state.cards[key].zone == "exile" for key in exiled))
            actor, = session.state.pending_decision.actors
            self.assertEqual(expected_actor, actor)
            packet = session.packet("pilot:" + actor, full=True)["decision"]
            if actor == "C":
                self.assertEqual([{"aura": pacifism.ref, "aura_target": first.ref}],
                                 packet["ctx"]["chosen_attachments"])
            target = first if actor == "B" else second
            command = {"action_id": "choose", "aura_target": target.ref}
            before = authoritative_state_hash(session.state)
            self.assertFalse(session.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            session = self.replay(session, load=True)
            result = session.act("pilot:" + actor, command)
            self.assertTrue(result.ok, result.summary)
            chosen[actor] = target.object_id
        self.assertIsNone(self.resolve(session))
        for aura in (pacifism, robe):
            returned = session.state.cards[aura.object_id]
            self.assertEqual(("battlefield", aura.owner, chosen[aura.owner]),
                             (returned.zone, returned.controller, returned.attached_to))
            self.assertNotEqual(exiled[aura.object_id], returned.logical_object_id)
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
        self.replay(session, load=True)

        self.cast(no_subject, "A", wipe)
        self.assertIsNone(self.resolve(no_subject))
        self.cast(no_subject, "A", removal, [ring.ref])
        self.assertIsNone(self.resolve(no_subject))
        self.assertTrue(all(no_subject.state.cards[key].zone == "exile" for key in exiled))
        self.replay(no_subject, load=True)


class LinkedExileReturnActionTests(unittest.TestCase):
    def register_tap_fixtures(self, session):
        register_generated_programs(
            self.db, session.engine.semantics,
            tuple(card for card in self.db.iter_cards() if card.oracle_text),
            trust_level="provisional", capability_registry=load_default_capability_registry(),
            capability_profile="commander_review", promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        for name in ("Generic Tap Transition Witness", "Generic Event Controller Mill Witness"):
            programs = session.engine.semantics.programs_for_oracle(self.db.lookup(name).oracle_id)
            self.assertTrue(programs)
            self.assertTrue(all(session.engine.semantic_program_is_current_trusted(program) for program in programs))

    def optional_other_fixture(self, seed, *, eligible, extra_other=False):
        session = self.session(seed)
        register_generated_programs(
            self.db, session.engine.semantics,
            tuple(card for card in self.db.iter_cards() if card.oracle_text),
            trust_level="provisional", capability_registry=load_default_capability_registry(),
            capability_profile="commander_review", promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        source = self.add(session, "Generic Optional Other Blink", "OPTIONAL-SOURCE", zone="battlefield")
        victim = self.add(session, "Generic Blink Victim", "OPTIONAL-VICTIM", zone="battlefield") if eligible else None
        if extra_other:
            self.add(session, "Generic Blink Victim", "OPTIONAL-EXTRA", zone="battlefield")
        for program in session.engine.semantics.programs_for_oracle(source.oracle_id):
            self.assertTrue(session.engine.semantic_program_is_current_trusted(program))
        self.seal(session)
        decision = session.packet("pilot:A", full=True)["decision"]
        actions = [action for action in decision["ctx"]["legal"]["actions"]
                   if action.get("source") == source.ref and action["id"].startswith("activate:")]
        self.assertEqual(1, len(actions), "An up-to-one activation remains offered without an eligible target")
        return session, source, victim, actions[0]

    def optional_other_zero_targets(self, seed, *, eligible):
        session, source, victim, action = self.optional_other_fixture(seed, eligible=eligible)
        original = victim.logical_object_id if victim else None
        self.assertEqual(1, action["target_schema"]["up_to"])
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        # No target was selected; there is no later optional-effect decline.
        self.assertEqual([], session.state.stack[-1].targets)
        self.finish(session)
        if victim:
            self.assertEqual(original, session.state.cards[victim.object_id].logical_object_id)
        self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
        self.assertEqual(7, session.state.players["A"].mana_pool["W"])
        self.replay(session)

    def test_optional_other_zero_targets_with_eligible_object_and_replay(self):
        self.optional_other_zero_targets(24700201, eligible=True)

    def test_optional_other_zero_targets_without_eligible_object_and_replay(self):
        self.optional_other_zero_targets(24700202, eligible=False)

    def test_optional_other_one_target_illegal_source_excess_rollback_and_replay(self):
        session, source, victim, action = self.optional_other_fixture(
            24700203, eligible=True, extra_other=True,
        )
        extra = next(card for card in session.state.cards.values() if card.ref == "OPTIONAL-EXTRA")
        for refs in ([source.ref], [victim.ref, extra.ref]):
            before = authoritative_state_hash(session.state)
            result = session.act("pilot:A", {"action_id": action["id"], "targets": refs, "pay": "auto"})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        original = victim.logical_object_id
        result = session.act("pilot:A", {"action_id": action["id"], "targets": [victim.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.finish(session)
        returned = session.state.cards[victim.object_id]
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertEqual("battlefield", returned.zone)
        self.assertEqual(2, returned.zone_change_counter)
        self.replay(session)

    def test_exact_blink_does_not_admit_unsupported_target_siblings(self):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry
        registry=load_default_capability_registry()
        for sibling in (
            "{W}: Two target creatures with different names each get +1/+1 until end of turn.",
            "{W}: Target creature with the chosen name gains flying until end of turn.",
        ):
            with self.subTest(sibling=sibling):
                card=record("{W}: Exile this creature, then return it to the battlefield.\n"+sibling,type_line="Creature — Test")
                ir=compile_oracle_card(card,capability_registry=registry,capability_profile="commander_review")
                self.assertTrue(any(node.exact and "zone.linked_exile_return.fixed" in node.capability_dependencies for face in ir.faces for node in face.nodes))
                self.assertTrue(ir.material_residuals)
                program=compile_best_available_card_program(self.db,card,semantic_registry=SemanticRegistry(),capability_registry=registry,capability_profile="commander_review")
                binding=bind_card_program_runtime(program,capability_registry=registry,profile="commander_review")
                self.assertFalse(binding["strict_capability_ready"])
                self.assertFalse(binding["compatible_ready"])
                self.assertEqual("unresolved",binding["trust_basis"])
                self.assertTrue(binding["blockers"])

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "blink.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/linked-exile-return-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.deck = DeckDefinition("Generic blink", [DeckEntry("Generic Blink Commander",1,"commander"), DeckEntry("Generic Blink Plains",15)], ["Generic Blink Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close(); cls.temporary.cleanup()

    def session(self, seed=24400001):
        session = CommanderSession.create(self.db, {seat:deepcopy(self.deck) for seat in "ABCD"}, first_player="A", seed=seed, config=GameConfig(seed=seed,auto_pass_empty_priority=False))
        keep_all(session)
        session.state.pending_decision = None
        session.state.priority_player = None
        session.state.priority_passes = []
        session.state.active_player = "A"
        session.state.started = True
        session.state.phase = "precombat_main"; session.state.step = "main"
        session.state.phase_index = 3
        session.state.players["A"].mana_pool["W"] = 8
        return session

    def add(self, session, name, ref, *, owner="A", controller=None, zone="hand"):
        row = self.db.lookup(name); controller = controller or owner
        card = CardInstance(object_id="blink:"+ref, ref=ref, oracle_id=row.oracle_id, printed_name=row.name, owner=owner, controller=controller,zone=zone,zone_timestamp=session.engine._next_zone_timestamp(),known_to=list("ABCD") if zone=="battlefield" else [owner])
        session.state.cards[card.object_id]=card
        session.state.players[controller if zone=="battlefield" else owner].zones[zone].append(card.object_id)
        return card

    def test_actual_zone_owner_returns_owner_and_seals_departure_history(self):
        session = self.session()
        card = self.add(session,"Generic Blink Victim","VICTIM",owner="B",controller="A",zone="battlefield")
        item = StackItem(stack_id="fixture:stack",ref="STACK",kind="triggered_ability",controller="A",label="Generic diagnostic")
        session.state.stack.append(item)
        spec = LinkedExileReturnSpec().to_dict()
        common={"op":"linked_exile_return","binding_id":"blink:direct","spec":spec,"_runtime_source": {"stack_ref":"STACK","object_id":None,"logical_object_id":None,"card_ref":None}}
        original=card.logical_object_id
        resolve_linked_exile_return(session.engine,{**common,"phase":"exile","cards":[card.ref]},actor="A",operation=common["op"],reason="generic boundary diagnostic")
        exiled=card.logical_object_id
        self.assertEqual("exile",card.zone); self.assertNotEqual(original,exiled)
        resolve_linked_exile_return(session.engine,{**common,"phase":"return"},actor="A",operation=common["op"],reason="generic boundary diagnostic")
        self.assertEqual(("battlefield","B"),(card.zone,card.controller))
        self.assertNotEqual(exiled,card.logical_object_id)
        self.assertIn(card.object_id,session.state.players["B"].zones["battlefield"])
        session.state.stack.clear()

    def register(self, session):
        register_generated_programs(self.db,session.engine.semantics,tuple(record for record in self.db.iter_cards() if record.oracle_text),
            trust_level="trusted",capability_registry=load_default_capability_registry(),capability_profile="commander_review",
            promote_exact_runtime_handlers=True,promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,promote_exact_capability_declarations=True)

    def seal(self, session):
        session.engine._grant_priority("A"); session.engine.pump()
        session.initial_checkpoint=checkpoint_envelope(session.state)
        session.commands.clear(); session.decisions.clear()

    def cast(self, session, spell, targets):
        session.engine.pump()
        decision=session.packet("pilot:A",full=True)["decision"]
        action=next(action for action in decision["ctx"]["legal"]["actions"] if action["id"]=="cast:"+spell.ref)
        if targets:
            self.assertTrue(set(targets)<=set(action["target_schema"]["legal_refs"]))
        result=session.act("pilot:A",{"action_id":action["id"],"targets":list(targets),"pay":"auto"})
        self.assertTrue(result.ok,result.summary)

    def finish(self, session):
        for _ in range(40):
            if not session.state.stack and not session.state.pending_trigger_batches: return
            session.engine.pump()
            principal=session.pending_principals()[0]
            decision=session.packet(principal,full=True)["decision"]
            self.assertEqual("priority",decision["kind"])
            result=session.act(principal,{"action_id":"pass"});self.assertTrue(result.ok,result.summary)
        self.fail("Generic linked return did not finish")

    def advance(self, session, phase, step):
        for _ in range(120):
            if (session.state.phase,session.state.step)==(phase,step): return
            session.engine.pump()
            principal=session.pending_principals()[0]
            decision=session.packet(principal,full=True)["decision"]
            action={"action_id":"pass"} if decision["kind"]=="priority" else {"action_id":"attack","attackers":[]} if decision["kind"]=="declare_attackers" else None
            self.assertIsNotNone(action,decision)
            result=session.act(principal,action);self.assertTrue(result.ok,result.summary)
        self.fail("Generic turn did not reach its end step")

    def replay(self,session):
        expected=authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"record";session.save(path)
            loaded=CommanderSession.load(self.db,path)
            self.assertEqual(expected,authoritative_state_hash(loaded.state))
            replay=replay_record(path,self.db,verify=True)
            self.assertTrue(replay["ok"],replay)
            self.assertEqual(expected,replay["final_state_hash"])

    def test_trusted_tap_cost_and_untap_effect_dispatch_and_replay(self):
        session = self.session(24800001)
        self.register_tap_fixtures(session)
        source = self.add(session, "Generic Tap Transition Witness", "TAP_SOURCE", zone="battlefield")
        spell = self.add(session, "Generic Untap Transition Spell", "UNTAP")
        self.add(session, "Generic Event Controller Mill Witness", "OBSERVER", controller="B", owner="B", zone="battlefield")
        self.seal(session)
        before_hand = len(session.state.players["A"].zones["hand"])
        decision = session.packet("pilot:A", full=True)["decision"]
        action = next(value for value in decision["ctx"]["legal"]["actions"]
                      if value.get("source") == source.ref and value["id"].startswith("activate:"))
        result = session.act("pilot:A", {"action_id": action["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(source.tapped)
        self.assertTrue(session.state.stack or session.state.pending_trigger_batches)
        before_rejected = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": action["id"]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before_rejected, authoritative_state_hash(session.state))
        self.finish(session)
        self.assertEqual(before_hand + 1, len(session.state.players["A"].zones["hand"]))
        drawn_id = session.state.players["A"].zones["hand"][-1]
        drawn = session.state.cards[drawn_id]
        for seat in "BCD":
            self.assertNotIn(drawn.oracle_id, json.dumps(session.packet(f"pilot:{seat}", full=True)))
        before_life = session.state.players["A"].life
        before_graveyard = len(session.state.players["A"].zones["graveyard"])
        self.cast(session, spell, [source.ref])
        self.finish(session)
        self.assertFalse(source.tapped)
        self.assertEqual(before_life + 2, session.state.players["A"].life)
        self.assertEqual(before_graveyard + 2, len(session.state.players["A"].zones["graveyard"]))
        self.replay(session)

    def test_trusted_untap_step_holds_trigger_and_preserves_incarnation(self):
        session = self.session(24800002)
        self.register_tap_fixtures(session)
        source = self.add(session, "Generic Tap Transition Witness", "UNTAP_STEP_SOURCE", zone="battlefield")
        source.tapped = True
        before_life = session.state.players["A"].life
        from quorune.engine import TURN_STEPS
        session.state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
        session.state.phase = "ending"
        session.state.step = "cleanup"
        self.seal(session)
        # This direct boundary witness is distinct from the command witness
        # above: the existing turn coordinator holds triggers through no-priority
        # untap and places them only when upkeep supplies priority.
        session.state.phase_index = TURN_STEPS.index(("beginning", "untap"))
        session.engine._enter_step()
        self.assertFalse(source.tapped)
        self.assertEqual(("beginning", "upkeep"), (session.state.phase, session.state.step))
        self.assertEqual(before_life, session.state.players["A"].life)
        self.assertTrue(session.state.stack or session.state.pending_trigger_batches)
        self.finish(session)
        self.assertEqual(before_life + 2, session.state.players["A"].life)

    def test_trusted_immediate_blink_offer_payment_owner_privacy_and_replay(self):
        session=self.session(24400002)
        self.register(session)
        victim=self.add(session,"Generic Blink Entry Witness","VICTIM",owner="B",controller="A",zone="battlefield")
        spell=self.add(session,"Generic Immediate Blink","BLINK")
        opponent=self.add(session,"Generic Blink Victim","OPPONENT",owner="C",zone="battlefield")
        for program in session.engine.semantics.programs_for_oracle(spell.oracle_id):
            self.assertTrue(session.engine.semantic_program_is_current_trusted(program))
        self.seal(session)
        before=authoritative_state_hash(session.state)
        result=session.act("pilot:A",{"action_id":"cast:"+spell.ref,"targets":[opponent.ref],"pay":"auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before,authoritative_state_hash(session.state))
        old=session.state.cards[victim.object_id].logical_object_id
        self.cast(session,session.state.cards[spell.object_id],[victim.ref])
        self.finish(session)
        returned=session.state.cards[victim.object_id]
        self.assertEqual(("battlefield","B"),(returned.zone,returned.controller))
        self.assertNotEqual(old,returned.logical_object_id)
        self.assertEqual("graveyard",session.state.cards[spell.object_id].zone)
        self.assertEqual(8,len(session.state.players["B"].zones["hand"]))
        packet=session.packet("pilot:C",full=True)
        self.assertNotIn("library_order",str(packet))
        self.replay(session)

    def test_trusted_delayed_blink_save_load_then_returns_once_and_replays(self):
        session=self.session(24400003);self.register(session)
        victim=self.add(session,"Generic Blink Victim","DELAY-VICTIM",owner="B",zone="battlefield")
        spell=self.add(session,"Generic Delayed Blink","DELAY")
        self.seal(session);old=victim.logical_object_id
        self.cast(session,spell,[victim.ref]);self.finish(session)
        self.assertEqual("exile",session.state.cards[victim.object_id].zone)
        delayed=[trigger for trigger in session.state.delayed_triggers if trigger.active]
        self.assertEqual(1,len(delayed));self.assertEqual("A",delayed[0].controller)
        exiled=session.state.cards[victim.object_id].logical_object_id
        self.assertNotEqual(old,exiled)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"pending";session.save(path)
            session=CommanderSession.load(self.db,path)
        self.advance(session,"ending","end_step");self.finish(session)
        returned=session.state.cards[victim.object_id]
        self.assertEqual(("battlefield","B"),(returned.zone,returned.controller))
        self.assertNotEqual(exiled,returned.logical_object_id)
        self.assertEqual(1,len(session.state.delayed_triggers))
        self.assertFalse(session.state.delayed_triggers[0].active)
        self.replay(session)

    def test_trusted_group_partial_illegal_target_replays(self):
        session=self.session(24400004);self.register(session)
        first=self.add(session,"Generic Blink Victim","FIRST",zone="battlefield")
        second=self.add(session,"Generic Blink Victim","SECOND",zone="battlefield")
        group=self.add(session,"Generic Group Blink","GROUP")
        destroy=self.add(session,"Generic Blink Destroy","DESTROY")
        self.seal(session);first_old=first.logical_object_id;second_old=second.logical_object_id
        self.cast(session,group,[first.ref,second.ref])
        self.cast(session,destroy,[first.ref]);self.finish(session)
        self.assertEqual("graveyard",session.state.cards[first.object_id].zone)
        self.assertEqual("battlefield",session.state.cards[second.object_id].zone)
        self.assertEqual(1,session.state.cards[first.object_id].zone_change_counter)
        self.assertEqual(2,session.state.cards[second.object_id].zone_change_counter)
        self.assertNotEqual(first_old,session.state.cards[first.object_id].logical_object_id)
        self.assertNotEqual(second_old,session.state.cards[second.object_id].logical_object_id)
        self.replay(session)

    def test_trusted_counter_entry_replacement_choice_checkpoint_resumes_return_only(self):
        session=self.session(24400005);self.register(session)
        victim=self.add(session,"Generic Blink Victim","COUNTER-VICTIM",zone="battlefield")
        doubler=self.add(session,"Generic Blink Counter Doubler","DOUBLE",zone="battlefield")
        addition=self.add(session,"Generic Blink Counter Addition","PLUS",zone="battlefield")
        spell=self.add(session,"Generic Counter Blink","COUNTER-BLINK")
        for source in (doubler,addition):
            self.assertTrue(all(session.engine.semantic_program_is_current_trusted(program) for program in session.engine.semantics.programs_for_oracle(source.oracle_id)))
        self.seal(session);self.cast(session,spell,[victim.ref])
        for _ in range(16):
            session.engine.pump()
            if session.state.pending_decision.kind=="replacement.order":break
            principal=session.pending_principals()[0]
            self.assertTrue(session.act(principal,{"action_id":"pass"}).ok)
        self.assertEqual("replacement.order",session.state.pending_decision.kind)
        self.assertEqual("exile",session.state.cards[victim.object_id].zone)
        exile_identity=session.state.cards[victim.object_id].logical_object_id
        self.assertEqual(1,session.state.cards[victim.object_id].zone_change_counter)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"choice";session.save(path)
            session=CommanderSession.load(self.db,path)
        choice=session.state.pending_decision
        principal=session.pending_principals()[0]
        self.assertEqual("pilot:A",principal)
        options=session.packet(principal,full=True)["decision"]["ctx"]["options"]
        selected=next(option["id"] for option in options if "PLUS" in option["id"])
        result=session.act(principal,{"action_id":"choose","replacement":selected})
        self.assertTrue(result.ok,result.summary)
        self.finish(session)
        returned=session.state.cards[victim.object_id]
        self.assertEqual("battlefield",returned.zone)
        self.assertEqual(4,returned.counters["+1/+1"])
        self.assertEqual(2,returned.zone_change_counter)
        self.assertNotEqual(exile_identity,returned.logical_object_id)
        self.replay(session)

    def test_trusted_self_activation_and_optional_entry_decline(self):
        session=self.session(24400006);self.register(session)
        source=self.add(session,"Generic Self Blink","SELF",zone="battlefield")
        victim=self.add(session,"Generic Blink Victim","OPTIONAL-VICTIM",zone="battlefield")
        entry=self.add(session,"Generic Optional Entry Blink","OPTIONAL")
        apply_entry=self.add(session,"Generic Optional Entry Blink","APPLY-ENTRY")
        self.seal(session)
        decision=session.packet("pilot:A",full=True)["decision"]
        action=next(action for action in decision["ctx"]["legal"]["actions"] if action.get("source")==source.ref and action["id"].startswith("activate:"))
        result=session.act("pilot:A",{"action_id":action["id"],"pay":"auto"})
        self.assertTrue(result.ok,result.summary);self.finish(session)
        self.assertEqual("exile",session.state.cards[source.object_id].zone)
        self.assertEqual(1,len([trigger for trigger in session.state.delayed_triggers if trigger.active]))
        self.cast(session,entry,())
        for _ in range(24):
            session.engine.pump();principal=session.pending_principals()[0]
            decision=session.packet(principal,full=True)["decision"]
            if decision["kind"]=="semantic.target":
                schema=decision["ctx"]["target_schema"]
                self.assertNotIn(entry.ref,schema["legal_refs"])
                result=session.act(principal,{"action_id":"choose","targets":{"target_0":[victim.ref]}})
            elif decision["kind"]=="semantic.choice":break
            else:
                self.assertEqual("priority",decision["kind"])
                result=session.act(principal,{"action_id":"pass"})
            self.assertTrue(result.ok,result.summary)
        self.assertEqual("semantic.choice",session.state.pending_decision.kind)
        original=session.state.cards[victim.object_id].logical_object_id
        result=session.act("pilot:A",{"action_id":"choose","choice":"decline"})
        self.assertTrue(result.ok,result.summary);self.finish(session)
        self.assertEqual(original,session.state.cards[victim.object_id].logical_object_id)
        self.cast(session,apply_entry,())
        for _ in range(24):
            session.engine.pump();principal=session.pending_principals()[0]
            decision=session.packet(principal,full=True)["decision"]
            if decision["kind"]=="semantic.target":
                result=session.act(principal,{"action_id":"choose","targets":{"target_0":[victim.ref]}})
            elif decision["kind"]=="semantic.choice":break
            else:
                self.assertEqual("priority",decision["kind"])
                result=session.act(principal,{"action_id":"pass"})
            self.assertTrue(result.ok,result.summary)
        result=session.act("pilot:A",{"action_id":"choose","choice":"apply"})
        self.assertTrue(result.ok,result.summary);self.finish(session)
        self.assertNotEqual(original,session.state.cards[victim.object_id].logical_object_id)
        self.assertEqual("battlefield",session.state.cards[victim.object_id].zone)
        self.replay(session)

    def test_trusted_self_old_activation_ignores_absent_source_and_keyword_grants(self):
        session=self.session(24400007);self.register(session)
        source=self.add(session,"Generic Self Blink","STALE-SELF",zone="battlefield")
        bounce=self.add(session,"Generic Blink Bounce","BOUNCE")
        keyword=self.add(session,"Generic Keyword Blink","KEYWORD")
        victim=self.add(session,"Generic Blink Victim","KEYWORD-VICTIM",zone="battlefield")
        self.seal(session)
        action=next(action for action in session.packet("pilot:A",full=True)["decision"]["ctx"]["legal"]["actions"] if action.get("source")==source.ref and action["id"].startswith("activate:"))
        self.assertTrue(session.act("pilot:A",{"action_id":action["id"],"pay":"auto"}).ok)
        self.cast(session,bounce,[source.ref])
        # Resolve only the response, retaining the old source-pinned activation.
        for _ in range(16):
            if len(session.state.stack)==1:break
            session.engine.pump();principal=session.pending_principals()[0]
            self.assertTrue(session.act(principal,{"action_id":"pass"}).ok)
        self.assertEqual("hand",session.state.cards[source.object_id].zone)
        self.finish(session)
        self.assertFalse(session.state.delayed_triggers)
        self.cast(session,session.state.cards[source.object_id],());self.finish(session)
        new_identity=session.state.cards[source.object_id].logical_object_id
        self.assertEqual("battlefield",session.state.cards[source.object_id].zone)
        self.cast(session,keyword,[victim.ref]);self.finish(session)
        self.assertIn("First Strike",session.engine._effective_card_data(session.state.cards[victim.object_id])["keywords"])
        self.assertEqual(new_identity,session.state.cards[source.object_id].logical_object_id)
        self.replay(session)

    def test_trusted_zero_target_token_and_immediate_commander_blink(self):
        session=self.session(24400008);self.register(session)
        empty=self.add(session,"Generic Group Blink","EMPTY")
        token_spell=self.add(session,"Generic Immediate Blink","TOKEN-BLINK")
        commander_spell=self.add(session,"Generic Immediate Blink","COMMANDER-BLINK")
        token=self.add(session,"Generic Blink Victim","TOKEN",zone="battlefield")
        token.is_token=True;token.object_kind="token"
        commander=next(card for card in session.state.cards.values() if card.owner=="A" and card.zone=="command")
        session.engine.move_card(commander.object_id,"battlefield",controller="A",reason="generic checkpoint fixture")
        self.seal(session)
        self.cast(session,empty,());self.finish(session)
        self.assertEqual("graveyard",session.state.cards[empty.object_id].zone)
        self.cast(session,token_spell,[token.ref]);self.finish(session)
        self.assertNotEqual("battlefield",session.state.cards[token.object_id].zone)
        old=session.state.cards[commander.object_id].logical_object_id
        self.cast(session,commander_spell,[commander.ref]);self.finish(session)
        returned=session.state.cards[commander.object_id]
        self.assertEqual("battlefield",returned.zone)
        self.assertTrue(returned.is_commander)
        self.assertNotEqual(old,returned.logical_object_id)
        self.assertEqual(0,len([decision for decision in session.decisions if decision.get("kind")=="commander.zone"]))
        self.replay(session)

    def test_trusted_group_blink_commits_two_simultaneous_movements(self):
        session=self.session(24400009);self.register(session)
        first=self.add(session,"Generic Blink Victim","GROUP-FIRST",zone="battlefield")
        second=self.add(session,"Generic Blink Victim","GROUP-SECOND",owner="B",controller="A",zone="battlefield")
        spell=self.add(session,"Generic Group Blink","GROUP-BLINK")
        self.seal(session);self.cast(session,spell,[first.ref,second.ref]);self.finish(session)
        first=session.state.cards[first.object_id];second=session.state.cards[second.object_id]
        self.assertEqual(("A","B"),(first.controller,second.controller))
        self.assertEqual(2,first.zone_change_counter);self.assertEqual(2,second.zone_change_counter)
        self.assertEqual(first.zone_timestamp,second.zone_timestamp)
        departures=[event for event in session.state.turn_history.events if event.kind=="permanent_left"]
        self.assertEqual({first.logical_object_id.rsplit("@",1)[0],second.logical_object_id.rsplit("@",1)[0]}, {event.object_incarnation.rsplit("@",1)[0] for event in departures})
        self.replay(session)


if __name__ == "__main__":
    unittest.main()

FLUX_INSTRUCTION = (
    "Exile target creature you control, then return that card to the battlefield under its owner's control. "
    "If it's a Spirit, put a +1/+1 counter on it."
)


class EssenceFluxNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "essence-flux.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / path for path in (
            "bound-effect-program-cards.json", "linked-exile-return-cards.json",
            "linked-exile-and-life-cards.json", "shared-type-library-cards.json", "fixed-disturb-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Returned subtype witness", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 25),
        ], ["Generic Bound Commander"])

    @staticmethod
    def subtype(game, card):
        from quorune.characteristic_evaluation import type_parts

        return type_parts(game.engine._effective_card_data(card)["type_line"])[1]

    def flux(self, game, target, *, forbidden=None, resolve=True):
        source = self.add(game.engine, "Essence Flux", zone="hand", ref="flux-spell")
        self.assert_closed(game, source)
        self.prepare(game, mana={"U": 1})
        offer = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                     if row["id"] == f"cast:{source.ref}")
        self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
        self.checkpoint(game)
        if forbidden is not None:
            before = authoritative_state_hash(game.state)
            self.assertNotIn(forbidden.ref, offer["target_schema"]["legal_refs"])
            result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto", "targets": [forbidden.ref]})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "A", source, [target.ref])
        if resolve:
            return self.resolve(game)
        return None

    def test_flux_uses_the_returned_controller_and_current_spirit_subtype(self):
        for nexus_seat, expected in (("A", 0), ("B", 1)):
            with self.subTest(nexus=nexus_seat):
                game = self.session(4007001 + expected)
                target = self.add(game.engine, "Generic Bound Body", seat="B", ref="flux-borrowed-target")
                enemy = self.add(game.engine, "Generic Bound Body", seat="C", ref="flux-forbidden")
                self.add(game.engine, "Maskwood Nexus", seat=nexus_seat, ref="flux-type-source")
                game.engine.change_control(target.object_id, "A", reason="borrowed creature fixture")
                target.counters["+1/+1"] = 3
                self.assertEqual(nexus_seat == "A", "spirit" in self.subtype(game, target))
                old = target.logical_object_id
                self.assertIsNone(self.flux(game, target, forbidden=enemy))
                returned = game.state.cards[target.object_id]
                self.assertEqual(("B", "battlefield", 2), (returned.controller, returned.zone, returned.zone_change_counter))
                self.assertNotEqual(old, returned.logical_object_id)
                self.assertEqual(bool(expected), "spirit" in self.subtype(game, returned))
                self.assertEqual(expected, returned.counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_flux_ignores_token_and_transformed_departure_characteristics(self):
        game = self.session(4007004)
        target = self.add(game.engine, "Dennick, Pious Apprentice // Dennick, Pious Apparition", ref="flux-back-face")
        target.active_face = "Dennick, Pious Apparition"
        self.assertIn("spirit", self.subtype(game, target))
        self.assertIsNone(self.flux(game, target))
        returned = game.state.cards[target.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertEqual(2, returned.zone_change_counter)
        self.assertIn("human", self.subtype(game, returned))
        self.assertNotIn("spirit", self.subtype(game, returned))
        self.assertNotIn("+1/+1", returned.counters)
        self.replay(game, load=True)

        game = self.session(4007005)
        token_ref, = game.engine.create_token("A", name="Flux Spirit token", characteristics={
            "type_line": "Creature — Spirit", "power": "1", "toughness": "1", "colors": ["W"],
        })
        token = game.engine._resolve_object("A", token_ref, zones={"battlefield"})
        self.assertIsNone(self.flux(game, token))
        self.assertNotIn(token.object_id, game.state.players["A"].zones["battlefield"])
        residual = game.state.cards.get(token.object_id)
        if residual is not None:
            self.assertNotIn("+1/+1", residual.counters)
        self.replay(game, load=True)

        game = self.session(4007006)
        target = self.add(game.engine, "Generic Bound Body", ref="flux-stale-target")
        bounce = self.add(game.engine, "Generic Blink Bounce", seat="B", zone="hand", ref="flux-response")
        game.state.players["B"].mana_pool["W"] = 1
        self.flux(game, target, resolve=False)
        self.cast(game, "B", bounce, [target.ref])
        self.assertIsNone(self.resolve(game))
        stale = game.state.cards[target.object_id]
        self.assertEqual(("hand", 1), (stale.zone, stale.zone_change_counter))
        self.assertNotIn("+1/+1", stale.counters)
        self.replay(game, load=True)

    def test_flux_counter_replacement_order_resumes_after_committed_return(self):
        game = self.session(4007008)
        engine = game.engine
        target = self.add(engine, "Generic Bound Body", seat="B", ref="flux-replacement-subject")
        self.add(engine, "Maskwood Nexus", seat="B", ref="flux-replacement-spirit")
        self.add(engine, "Generic Blink Counter Doubler", seat="B", ref="flux-double")
        self.add(engine, "Generic Blink Counter Addition", seat="B", ref="flux-plus")
        private = self.add(engine, "Generic Bound Growth", seat="C", zone="hand", ref="flux-private")
        engine.change_control(target.object_id, "A", reason="borrowed creature fixture")
        original = target.logical_object_id
        decision = self.flux(game, target)
        self.assertIsNotNone(decision)
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual(["pilot:B"], game.pending_principals())
        returned = game.state.cards[target.object_id]
        self.assertEqual(("battlefield", "B", 2), (returned.zone, returned.controller, returned.zone_change_counter))
        identity = returned.logical_object_id
        self.assertNotEqual(original, identity)
        self.assertNotIn("+1/+1", returned.counters)
        game = self.replay(game, load=True)
        option = next(row["id"] for row in game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
                      if "flux-plus" in row["id"])
        command = {"action_id": "choose", "replacement": option}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:B", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[target.object_id]
        self.assertEqual((identity, 2, 4), (returned.logical_object_id, returned.zone_change_counter, returned.counters["+1/+1"]))
        for seat in "ABD":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_flux_strict_shape_and_rider_dependency_withdrawal(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.linked_return_subtype_counter import LINKED_RETURN_SUBTYPE_COUNTER_CAPABILITY as capability

        ir = compile_oracle_card(record(FLUX_INSTRUCTION), capability_registry=self.registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((0, len(FLUX_INSTRUCTION)), (node.span.start, node.span.end))
        self.assertEqual(["exile", "return", "post_return_counter"], [row["phase"] for row in node.effects])
        self.assertIn(capability, node.capability_dependencies)
        for effects, target in (
            (tuple(node.effects[:-1]), node.target_schema),
            ((node.effects[0], node.effects[2], node.effects[1]), node.target_schema),
            (node.effects, {**node.target_schema, "controller_relation": "opponent"}),
        ):
            self.assertEqual((), linked_exile_return_node_capabilities(
                effects=effects, target_schema=target, mechanic_ids=node.mechanics,
            ))
        for text in (
            FLUX_INSTRUCTION.replace("a Spirit", "a Zombie"),
            FLUX_INSTRUCTION.replace("a +1/+1 counter", "two +1/+1 counters"),
            FLUX_INSTRUCTION.replace("under its owner's control", "under your control"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(record(text), capability_registry=self.registry).status)
        game = self.session(4007010)
        source = self.add(game.engine, "Essence Flux", zone="hand")
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        deps = tuple(value for value in program.capability_dependencies if value != capability)
        mutant = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{capability}", binding["blockers"])


class SoulherderExileNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "soulherder-exile-events.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/soulherder-exile-event-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original Soulherder exile events", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def play(self, seed):
        game = self.session(seed)
        for player in game.state.players.values():
            for object_id in tuple(player.zones["hand"][3:]):
                game.engine.move_card(object_id, "library", log=False)
        return game

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def act(self, game, seat, action_id, **fields):
        result = game.act(f"pilot:{seat}", {"action_id": action_id, **fields})
        self.assertTrue(result.ok, result.summary)

    def refuse(self, game, seat, action_id, **fields):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", {"action_id": action_id, **fields})
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def exile_triggers(self, game, observer):
        return [item for item in game.state.stack if item.source_object_id == observer.object_id
                and item.context.get("event") == "permanent.leave"]

    def test_actual_simultaneous_exile_counts_every_creature_including_tokens_and_command(self):
        game = self.play(1303001)
        soulherder = self.add(game.engine, "Soulherder", ref="soulherder-observer")
        commander_id, = game.state.players["B"].zones["command"]
        commander = game.state.cards[commander_id]
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="soulherder-bear")
        old_card = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="soulherder-grave-card")
        plain_ring = self.add(game.engine, "Sol Ring", seat="B", ref="soulherder-noncreature")
        animated_ring = self.add(game.engine, "Sol Ring", seat="B", ref="soulherder-animated")
        animation = self.add(game.engine, "Ensoul Artifact", seat="B", zone="hand")
        exile = self.add(game.engine, "Sudden Disappearance", seat="B", zone="hand")
        alarm = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand")
        crypt = self.add(game.engine, "Tormod's Crypt", seat="B")
        for card in (soulherder, animation, exile, alarm, crypt):
            self.assert_closed(game, card)
        self.prepare(game, active="B", actor="B", mana={"C": 7, "U": 1, "W": 3})
        self.checkpoint(game)

        action = next(item["id"] for item in game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                      if item["id"].startswith("activate:" + crypt.ref + ":"))
        self.act(game, "B", action, targets=["C"], pay="auto")
        self.resolve_top(game)
        self.assertEqual("exile", self.current(game, old_card).zone)
        self.assertEqual([], self.exile_triggers(game, soulherder))

        self.cast_for(game, "B", commander, reserve={"C": 7, "U": 1, "W": 2})
        self.resolve_top(game)
        self.cast_for(game, "B", animation, [animated_ring.ref], reserve={"C": 6, "W": 2})
        self.resolve_top(game)
        self.cast_for(game, "B", alarm, reserve={"C": 5, "W": 1})
        self.resolve_top(game)
        tokens = [card for card in game.state.cards.values()
                  if card.is_token and card.zone == "battlefield" and card.controller == "B"]
        self.assertEqual(2, len(tokens))
        before = {card.ref: self.current(game, card).logical_object_id
                  for card in (commander, bear, animated_ring, *tokens)}
        original_source = self.current(game, soulherder).logical_object_id

        self.cast_for(game, "B", exile, ["B"])
        pending = self.resolve(game)
        self.assertEqual(("state.commander_zone", ["B"]), (pending.kind, pending.actors))
        self.assertEqual("exile", self.current(game, commander).zone)
        self.refuse(game, "A", "command")
        game = self.replay(game, load=True)
        self.act(game, "B", "command")
        self.assertEqual("command", self.current(game, commander).zone)
        pending = self.resolve(game)
        self.assertEqual(("trigger.order", ["A"]), (pending.kind, pending.actors))
        queued = [item for batch in game.state.pending_trigger_batches for item in batch.items]
        self.act(game, "A", "order", triggers=[item.ref for item in queued])

        triggers = self.exile_triggers(game, soulherder)
        self.assertEqual(len(before), len(triggers))
        self.assertEqual(before, {item.context["card"]: item.context["card_object_identity"] for item in triggers})
        for item in triggers:
            self.assertEqual(("A", [], "battlefield", "exile", original_source),
                             (item.controller, item.targets, item.context["from"], item.context["to"],
                              item.context["source_logical_object_id"]))
            self.assertIn("creature", item.context["types"])
        self.assertEqual("exile", self.current(game, plain_ring).zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(len(before), self.current(game, soulherder).counters.get("+1/+1"))
        self.assertEqual("command", self.current(game, commander).zone)
        self.assertTrue(all(card.object_id not in game.state.players["B"].zones["battlefield"] for card in tokens))
        self.replay(game, load=True)

    def prepare_own_end_step(self, seed):
        game = self.play(seed)
        soulherder = self.add(game.engine, "Soulherder", ref="soulherder-end-step")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="D", ref="soulherder-borrowed")
        opponent = self.add(game.engine, "Grizzly Bears", seat="C", ref="soulherder-opponent")
        artifact = self.add(game.engine, "Sol Ring", ref="soulherder-artifact")
        seize = self.add(game.engine, "Act of Treason", zone="hand")
        flicker = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand")
        self.add(game.engine, "Plains", seat="B", ref="soulherder-blink-plains-one")
        self.add(game.engine, "Plains", seat="B", ref="soulherder-blink-plains-two")
        for card in (soulherder, seize, flicker):
            self.assert_closed(game, card)
        borrowed.counters["+1/+1"] = 1
        self.prepare(game, mana={"C": 2, "R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", seize, [borrowed.ref])
        self.resolve_top(game)
        self.assertEqual(("D", "A"), (self.current(game, borrowed).owner, self.current(game, borrowed).controller))
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.until(game, lambda s: s.state.step == "end_step")
        self.assertEqual("A", game.state.active_player)
        self.assertEqual("semantic.target", game.state.pending_decision.kind,
                         [(item.label, item.controller, item.context.get("event")) for item in game.state.stack])
        for ref in (soulherder.ref, opponent.ref, artifact.ref):
            self.refuse(game, "A", "choose", targets=[ref])
        self.refuse(game, "B", "choose", targets=[borrowed.ref])
        self.act(game, "A", "choose", targets=[borrowed.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        return game, soulherder, borrowed, flicker

    def test_actual_optional_end_step_blinks_the_announced_other_creature_for_its_owner(self):
        declined, observer, kept, _ = self.prepare_own_end_step(1303002)
        old_kept = self.current(declined, kept).logical_object_id
        declined = self.replay(declined, load=True)
        self.act(declined, "A", "choose", choice="decline")
        self.assertIsNone(self.resolve(declined))
        self.assertEqual(old_kept, self.current(declined, kept).logical_object_id)
        self.assertEqual([], self.exile_triggers(declined, observer))
        self.replay(declined)

        game, soulherder, borrowed, flicker = self.prepare_own_end_step(1303003)
        prior_bear = self.current(game, borrowed).logical_object_id
        original_source = self.current(game, soulherder).logical_object_id
        game = self.replay(game, load=True)
        self.act(game, "A", "choose", choice="apply")
        returned = self.current(game, borrowed)
        self.assertEqual(("battlefield", "D", {}), (returned.zone, returned.controller, returned.counters))
        self.assertNotEqual(prior_bear, returned.logical_object_id)
        counter, = self.exile_triggers(game, soulherder)
        self.assertEqual(prior_bear, counter.context["card_object_identity"])

        resolved = self.replay(game, load=True)
        self.assertIsNone(self.resolve(resolved))
        self.assertEqual(1, self.current(resolved, soulherder).counters.get("+1/+1"))
        self.replay(resolved)

        self.cast_for(game, "B", flicker, [soulherder.ref])
        self.resolve_top(game)
        self.assertNotEqual(original_source, self.current(game, soulherder).logical_object_id)
        old_triggers = self.exile_triggers(game, soulherder)
        self.assertEqual({borrowed.ref, soulherder.ref}, {item.context["card"] for item in old_triggers})
        self.assertEqual({original_source}, {item.context["source_logical_object_id"] for item in old_triggers})
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({}, self.current(game, soulherder).counters)
        self.replay(game, load=True)


class ExiledNonlandOwnerCastTests(InheritedNativeFixture, unittest.TestCase):
    """CR 400.7, 601.2, 603.3, and 608.2b."""

    SOURCE = "Quarry Skywarden"
    ORACLE_ID = "d44f1c83-ad40-4701-86fa-86a6a1035a9a"
    COST = "{3}{W}"
    EXILE = ("When this creature enters or deals combat damage to a player, exile up to one target nonland "
             "permanent. Its owner may cast that card for as long as it remains in exile.")
    DRAW = "Whenever an opponent casts a spell from anywhere other than their hand, draw two cards."
    BODY = f"Flying\n{EXILE}\n{DRAW}"
    CAP = "permanent.exile.target_owner_cast_result"
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        scratch = Path(cls.temporary.name)
        fixture = scratch / "skywarden-witnesses.json"
        defaults = {"layout": "normal", "legalities": {"commander": "legal"}, "mana_cost": "{0}", "cmc": 0}
        cards = [
            {"name": cls.SOURCE, "oracle_id": cls.ORACLE_ID, "type_line": "Creature", "oracle_text": cls.BODY,
             "mana_cost": cls.COST, "cmc": 4, "power": "3", "toughness": "4", "keywords": ["Flying"],
             "colors": ["W"], "color_identity": ["W"]},
            {"name": "Fenglass Signal", "oracle_id": "218df953-b3ae-47b2-96ad-31888ddeb9cb",
             "type_line": "Artifact", "mana_cost": "{G}", "cmc": 1, "colors": ["G"], "color_identity": ["G"]},
            {"name": "Brushwood Bend", "oracle_id": "de7d0c16-2b94-478a-8c23-8d751ac3fd78",
             "type_line": "Basic Land — Forest", "mana_cost": "", "color_identity": ["G"], "produced_mana": ["G"]},
            {"name": "Locked Inlet", "oracle_id": "f1ba07f5-7c8e-4dd1-9905-d087dd70fdcb",
             "type_line": "Instant", "oracle_text": "Exile target artifact or enchantment."},
            {"name": "Dusk Scour", "oracle_id": "3091acd6-aae7-4c5c-bb3b-2a19f276a309",
             "type_line": "Instant", "oracle_text": "Dusk Scour deals 5 damage to any target."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [defaults | card for card in cards],
                                      "rulings": []}), encoding="utf-8")
        database = scratch / "skywarden.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Skywarden contract", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_owner_first_scope_keeps_two_self_event_branches_and_old_draw_sibling(self):
        from dataclasses import replace

        from quorune.targets import target_plan

        source = replace(record(self.BODY, type_line="Creature"), oracle_id=self.ORACLE_ID, name=self.SOURCE,
                         mana_cost=self.COST, mana_value=4, power="3", toughness="4", keywords=("Flying",))
        settings = {"capability_registry": self.registry, "capability_profile": self.PROFILE}
        ir = compile_oracle_card(source, **settings)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        occurrence = [node for node in ir.faces[0].nodes if self.CAP in node.capability_dependencies]
        exile, = occurrence
        self.assertEqual(self.EXILE, self.BODY[exile.span.start:exile.span.end])
        group, = target_plan(exile.target_schema).groups
        self.assertEqual((0, 1, ("battlefield",), ("permanent",)),
                         (group.min_targets, group.max_targets, group.zones, group.categories))
        effect, = exile.effects
        self.assertEqual(("exile_all", 1), (effect["op"], effect["owner_cast_exiled_nonland_version"]))
        sibling, = [node for node in ir.faces[0].nodes if node.event == "spell.cast"]
        self.assertNotIn(self.CAP, sibling.capability_dependencies)
        self.assertEqual(("draw", 2), (sibling.effects[0]["op"], sibling.effects[0]["count"]))
        for text in (self.BODY.replace("Its owner", "Its controller"),
                     self.BODY.replace("may cast that card", "may play that card"),
                     self.BODY.replace("nonland permanent", "permanent")):
            with self.subTest(text=text):
                altered = compile_oracle_card(replace(source, oracle_text=text), **settings)
                self.assertFalse(any(self.CAP in node.capability_dependencies for node in altered.faces[0].nodes))

    def scene(self, seed, *, combat=False):
        game = self.session(seed)
        source = self.add(game.engine, self.SOURCE, zone="battlefield" if combat else "hand")
        source.acquired_control_turn_count = -1
        victim = self.add(game.engine, "Fenglass Signal", seat="B")
        game.engine.change_control(victim.object_id, "C", reason="Fixture lends the public artifact")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        return game, source, victim

    def start(self, game):
        self.prepare(game, mana={"C": 3, "W": 1})
        self.checkpoint(game)

    def actions_for(self, game, seat):
        self.priority(game, seat)
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]

    def choose_target(self, game, *targets):
        result = game.act("pilot:A", {"action_id": "choose", "targets": [target.ref for target in targets]})
        self.assertTrue(result.ok, result.summary)

    @staticmethod
    def permission(game, seat, victim):
        return game.engine._temporary_play_permission(seat, game.state.cards[victim.object_id])

    def test_physical_owner_casts_for_printed_color_and_old_exile_incarnation_expires(self):
        game, source, victim = self.scene(400225401)
        green = self.add(game.engine, "Brushwood Bend", seat="B")
        white = self.add(game.engine, "Generic Bound Plains", seat="B", ref="skywarden-white-mana")
        reexile = self.add(game.engine, "Locked Inlet", seat="C", zone="hand")
        private = self.add(game.engine, "Dusk Scour", seat="D", zone="hand", ref="skywarden-private")
        self.start(game)
        self.assertEqual(("B", "C"), (victim.owner, victim.controller))
        self.cast_for(game, "A", source)
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        before = authoritative_state_hash(game.state)
        command = {"action_id": "choose", "targets": [victim.ref]}
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertFalse(game.act("pilot:A", {**command, "targets": [green.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.choose_target(game, victim)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[victim.object_id]
        first_exile = current.logical_object_id
        self.assertEqual("exile", current.zone)
        permission = self.permission(game, "B", victim)
        self.assertEqual((True, False, False), tuple(permission[flag] for flag in ("allow_spell", "allow_land", "without_mana_cost")))
        self.assertTrue(all(self.permission(game, seat, victim) is None for seat in "ACD"))
        action_id = f"cast:{victim.ref}"
        self.assertNotIn(action_id, {row["id"] for row in self.actions_for(game, "B")})
        for viewer in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
        game = self.replay(game, load=True)
        self.until(game, lambda current: current.state.active_player == "B" and current.state.phase == "precombat_main")
        for land, symbol in ((white, "W"), (green, "G")):
            mana, = [row["id"] for row in self.actions_for(game, "B")
                     if row.get("mana_ability") and land.ref in row["id"]]
            result = game.act("pilot:B", {"action_id": mana, "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(1, game.state.players["B"].mana_pool[symbol])
        self.assertIn(action_id, {row["id"] for row in self.actions_for(game, "B")})
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": action_id, "pay": "manual", "payment": {"W": 1}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        prior = len(game.state.players["A"].zones["hand"])
        result = game.act("pilot:B", {"action_id": action_id, "pay": "manual", "payment": {"G": 1}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 1), tuple(game.state.players["B"].mana_pool.get(symbol, 0) for symbol in "GW"))
        self.assertEqual(prior + 2, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(("battlefield", "B"), (game.state.cards[victim.object_id].zone,
                                              game.state.cards[victim.object_id].controller))
        self.cast_for(game, "C", reexile, [victim.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[victim.object_id]
        self.assertEqual("exile", current.zone)
        self.assertNotEqual(first_exile, current.logical_object_id)
        self.assertIsNone(self.permission(game, "B", victim))
        self.assertNotIn(action_id, {row["id"] for row in self.actions_for(game, "B")})
        self.assertEqual(prior + 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_combat_trigger_remains_optional_and_grants_after_its_source_leaves(self):
        for selected in (False, True):
            with self.subTest(selected=selected):
                game, source, victim = self.scene(400225410 + selected, combat=True)
                removal = self.add(game.engine, "Dusk Scour", seat="B", zone="hand")
                self.start(game)
                self.attack(game, [(source, "B")])
                self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
                self.assertEqual(["pilot:A"], game.pending_principals())
                self.choose_target(game, *([victim] if selected else []))
                if selected:
                    self.cast_for(game, "B", removal, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("exile" if selected else "battlefield", game.state.cards[victim.object_id].zone)
                self.assertEqual(selected, self.permission(game, "B", victim) is not None)
                self.assertIsNone(self.permission(game, "C", victim))
                self.replay(game, load=True)

    def test_cast_permission_rejects_stale_or_foreign_receipts_and_kills_incarnation_omission(self):
        from quorune import impulse_access as owner

        receipt = {"schema_version": 1, "player": "B", "zone": "exile", "allow_land": False,
                   "allow_spell": True, "without_mana_cost": False, "duration": "until_used",
                   "owner_exile_cast_incarnation": "signal@4"}
        field = owner.OWNER_EXILE_CAST_PERMISSION_FIELD
        card = SimpleNamespace(owner="B", zone="exile", face_down=False, is_card_object=True,
                               logical_object_id="signal@4", annotations={field: receipt})
        self.assertEqual(receipt, owner.current_owner_exile_cast_permission("B", card))
        self.assertIsNone(owner.current_owner_exile_cast_permission("C", card))
        card.logical_object_id = "signal@7"
        self.assertIsNone(owner.current_owner_exile_cast_permission("B", card))
        with patch.object(owner, "_owner_exile_cast_incarnation_is_current", return_value=True):
            self.assertIsNotNone(owner.current_owner_exile_cast_permission("B", card))
        card.logical_object_id = "signal@4"
        for field_name, value in (("allow_land", True), ("without_mana_cost", True), ("schema_version", True)):
            with self.subTest(field=field_name):
                card.annotations[field] = {**receipt, field_name: value}
                self.assertIsNone(owner.current_owner_exile_cast_permission("B", card))
        card.annotations[field] = receipt
        for field_name, value in (("owner", "C"), ("zone", "graveyard"), ("face_down", True), ("is_card_object", False)):
            with self.subTest(field=field_name):
                altered = SimpleNamespace(**(vars(card) | {field_name: value}))
                self.assertIsNone(owner.current_owner_exile_cast_permission("B", altered))
