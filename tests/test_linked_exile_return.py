from __future__ import annotations
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

"""CR 400.7j/603.7c: follow the exiled incarnation, never a reused card ID."""

import unittest
import json
from copy import deepcopy
from dataclasses import replace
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
from fixture_db_support import write_fixture_card_subset
from inherited_composition_fixture import InheritedNativeFixture
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


_ANNOUNCED_DELAYED_RETURN = (
    "Exile X target creatures and/or artifacts. At the beginning of the next end step, "
    "return those cards to the battlefield under their owners' control."
)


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
    def test_exact_announced_union_requires_paid_x_and_a_closed_linked_pair(self):
        from dataclasses import replace

        from quorune.rules.fixed_homogeneous_target_set_capability_shapes import announced_target_runtime_dependencies
        from quorune.target_cardinality import ANNOUNCED_TARGET_SET_CAPABILITY

        registry = load_default_capability_registry()
        card = replace(record(_ANNOUNCED_DELAYED_RETURN), mana_cost="{X}{W}")
        ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(("artifact", "creature"), tuple(node.target_schema["types_any"]))
        self.assertEqual("exact", node.target_schema["count_parameter"]["selection"])
        self.assertIn(ANNOUNCED_TARGET_SET_CAPABILITY, node.capability_dependencies)
        self.assertIn("target.revalidate_resolution", node.capability_dependencies)
        program = {
            "effects": node.effects, "target_schema": node.target_schema, "coverage": node.mechanics,
            "event": "resolve", "active_zone": "stack", "ability_id": "spell:front",
            "cost_schema": None, "event_condition": None, "handlers": (),
            "capability_dependencies": node.capability_dependencies,
        }
        runtime_required = announced_target_runtime_dependencies(SimpleNamespace(**program))
        self.assertIn(ANNOUNCED_TARGET_SET_CAPABILITY, runtime_required)
        self.assertTrue(set(runtime_required) <= set(node.capability_dependencies))
        for altered in ({"event": "activate", "active_zone": "battlefield"}, {"effects": node.effects[:1]}):
            with self.subTest(program=altered), self.assertRaises(ValueError):
                announced_target_runtime_dependencies(SimpleNamespace(**{**program, **altered}))
        for altered in (
            {**node.target_schema, "types_any": ["creature"]},
            {**node.target_schema, "controller_relation": "you"},
            {**node.target_schema, "count_parameter": {**node.target_schema["count_parameter"], "selection": "up_to"}},
        ):
            with self.subTest(target_schema=altered):
                self.assertEqual((), linked_exile_return_node_capabilities(
                    effects=node.effects, target_schema=altered, mechanic_ids=node.mechanics,
                ))
        missing_cost = compile_oracle_card(replace(card, mana_cost="{W}"), capability_registry=registry,
                                         capability_profile="commander_review")
        self.assertTrue(missing_cost.material_residuals)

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
                           event=node.event, event_condition=None, handlers=(), cost_schema=None,
                           capability_dependencies=node.capability_dependencies, coverage=node.mechanics,
                           provenance={"template_id": node.template_id})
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

    def test_hand_return_requires_its_own_printed_hand_exile(self):
        from quorune.rules.etb_hand_exile_until_ltb import PAIR_LINKED_TWO_TRIGGER, SPEC_FIELD, TEMPLATE_LINKED_RETURN

        hand_entry = ("When this creature enters, target opponent reveals their hand and you choose a "
                      "nonland card from it. Exile that card.")
        battlefield_entry = "When this creature enters, you may exile another target creature."
        leave = "When this creature leaves the battlefield, return the exiled card to its owner's hand."
        options = dict(capability_registry=load_default_capability_registry(), capability_profile="commander_review")

        for entry, is_paired in ((hand_entry, True), (battlefield_entry, False)):
            with self.subTest(is_paired=is_paired):
                ir = compile_oracle_card(record(f"{entry}\n{leave}", type_line="Creature — Cleric"), **options)
                arrival, departure = ir.faces[0].nodes
                self.assertTrue(arrival.exact, ir.material_residuals)
                self.assertEqual(is_paired, departure.exact)
                self.assertEqual(is_paired, "zone.exile.linked_ability_pair" in departure.capability_dependencies)
                if is_paired:
                    self.assertEqual(TEMPLATE_LINKED_RETURN, departure.template_id)
                    self.assertEqual(PAIR_LINKED_TWO_TRIGGER, arrival.effects[0][SPEC_FIELD]["ability_pair"])
                    self.assertEqual(PAIR_LINKED_TWO_TRIGGER, departure.effects[0]["ability_pair"])
                else:
                    self.assertTrue(departure.residual_ids)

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
        value = read_capability_registry_document(Path(__file__).parents[1] / "quorune/rules/capability-registry.json")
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
        item = SimpleNamespace(ref="STACK", stack_id="stack:fixture", kind="spell", controller="A", context={})
        host = SimpleNamespace(
            state=SimpleNamespace(cards={"object":card}, stack=[item], turn_sequence=1, event_sequence=1),
            active_seats=("A", "B", "C", "D"),
            card_record=lambda current: None,
        )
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


_OTHER_ENTRY_RETURN = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [{
        "oracle_id": "831e9f71-9664-4dbb-94f5-935d7cf95d77", "name": "Saltskitter",
        "mana_cost": "{3}{W}", "cmc": 4.0, "type_line": "Creature — Wurm",
        "oracle_text": ("Whenever another creature enters, exile this creature. Return this creature to the "
                        "battlefield under its owner's control at the beginning of the next end step."),
        "power": "3", "toughness": "4", "loyalty": None, "defense": None, "layout": "normal",
        "released_at": "2007-05-04", "colors": ["W"], "color_identity": ["W"], "keywords": [],
        "produced_mana": [], "faces": [],
        "legalities": {
            "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
            "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
            "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "pauper": "legal", "paupercommander": "legal", "penny": "legal", "pioneer": "not_legal",
            "predh": "legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
            "timeless": "not_legal", "tlr": "not_legal", "vintage": "legal",
        },
    }],
    "rulings": [{
        "oracle_id": "831e9f71-9664-4dbb-94f5-935d7cf95d77", "published_at": "2007-05-01", "source": "wotc",
        "comment": ('If a creature enters after "at the beginning of the end step" abilities have triggered '
                    "during that turn, Saltskitter won't return to the battlefield until the end of the following turn."),
    }],
}


class OtherCreatureEntryReturnTests(InheritedNativeFixture, unittest.TestCase):
    """Only another entrant triggers the mandatory exile of the original source."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        source = folder / "other-entry.json"
        source.write_text(json.dumps(_OTHER_ENTRY_RETURN), encoding="utf-8")
        fixtures = ROOT / "tests/fixtures"
        support = [
            write_fixture_card_subset(fixtures, folder, filename, names)
            for filename, names in (
                ("target-player-query-amount-cards.json", {"Island", "Plains", "Memnite"}),
                ("cast-or-attack-source-exile-cards.json", {"Norin the Wary"}),
                ("bargain-cards.json", {"Raise the Alarm"}),
                ("limited-event-triggers.json", {"Pouncing Cheetah"}),
                ("state-qualified-zone-cards.json", {"Cloudshift"}),
                ("fixed-public-state-characteristics-cards.json", {"Turn to Frog"}),
            )
        ]
        database = folder / "other-entry.sqlite3"
        build_fixture_database([source, fixtures / "bound-effect-program-cards.json", *support], database)
        native_fixture.finish_bound_native_database(cls, database, deck_name="Other creature entry")

    def test_both_references_require_the_same_source_and_the_complete_mandatory_trigger(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.card_programs.binding import bind_semantic_program_runtime

        card = self.db.lookup("Saltskitter", fuzzy=False)
        self.assertEqual(_OTHER_ENTRY_RETURN["cards"][0]["oracle_id"], card.oracle_id)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
        self.assertEqual(("creature.enter", "battlefield", None), (node.event, node.active_zone, node.target_schema))
        self.assertEqual({"field": "card", "op": "ne", "value": "$source.ref"}, node.event_condition)
        exile, returning = node.effects
        self.assertEqual(("exile", "return", "$source.zone_object"),
                         (exile["phase"], returning["phase"], exile["cards"]))
        self.assertEqual(exile["binding_id"], returning["binding_id"])
        self.assertEqual(exile["spec"], returning["spec"])
        self.assertEqual(LinkedExileReturnSpec(timing="next_end_step").to_dict(), exile["spec"])
        required = {"zone.linked_exile_return.fixed", "trigger.placement.apnap",
                    "trigger.effect.fixed_event", "trigger.event.normalized_zone_change"}
        self.assertTrue(required <= set(node.capability_dependencies), node.capability_dependencies)
        self.assertNotIn("effect.choice.optional_fixed", node.capability_dependencies)
        game = self.session(607380)
        source = self.add(game.engine, card.name)
        self.assert_closed(game, source)
        program, = game.engine.semantics.programs_for_oracle(card.oracle_id)
        self.assertIn(CURRENT_ABILITY_FRAGMENT_COVERAGE, program.coverage)
        deps = tuple(d for d in program.capability_dependencies if d != "zone.linked_exile_return.fixed")
        stripped = replace(program, capability_dependencies=deps,
                           capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            stripped, capability_registry=self.registry, profile="commander_review")["strict"])
        renamed = record(card.oracle_text.replace("this creature", "Generic Exile Return Fixture"),
                         type_line="Creature — Wurm")
        self.assertEqual("exact", compile_oracle_card(renamed, **options).status)
        for old, new in (
            ("another creature", "a creature"), ("another creature", "another artifact"),
            ("exile this creature", "you may exile this creature"), ("Return this creature", "Return that creature"),
            ("its owner's control", "your control"), ("the next end step", "your next end step"),
            ("the next end step.", "the next end step. Draw a card."),
        ):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertTrue(compile_oracle_card(changed, **options).material_residuals, changed.oracle_text)

    def _start(self, game, *cards):
        self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="hidden-return-card")
        scenario.prepare_checkpoint(self, game, *cards)

    def _reload(self, game):
        loaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertEqual(viewer == "pilot:D", "hidden-return-card" in json.dumps(loaded.packet(viewer, full=True)))
        return loaded

    def _return(self, game, source, *, active, turn):
        exiled = game.state.cards[source.object_id]
        self.assertEqual("exile", exiled.zone)
        delayed, = (trigger for trigger in game.state.delayed_triggers if trigger.active)
        self.assertEqual(("A", {"step": "end_step"}), (delayed.controller, delayed.condition))
        effect, = delayed.stack_template["context"]["dynamic_effects"]
        identity, = effect["objects"]
        self.assertEqual((source.object_id, exiled.logical_object_id),
                         (identity["object_id"], identity["logical_object_id"]))
        game = self._reload(game)
        self.until(game, lambda g: any(i.label == "Return linked exiled objects" for i in g.state.stack))
        self.assertEqual((active, turn, "end_step"), (game.state.active_player, game.state.turn_sequence, game.state.step))
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", source.owner), (returned.zone, returned.controller))
        self.assertNotEqual(exiled.logical_object_id, returned.logical_object_id)
        self.assertFalse(any(trigger.active for trigger in game.state.delayed_triggers))
        return self._reload(game)

    def test_casting_the_source_does_not_trigger_itself_and_a_late_entrant_waits_one_turn(self):
        game = self.session(607381)
        source = self.add(game.engine, "Saltskitter", zone="hand")
        flash = self.add(game.engine, "Pouncing Cheetah", seat="B", zone="hand")
        for i in range(4):
            self.add(game.engine, "Plains", ref=f"return-plains-{i}")
        for i in range(3):
            self.add(game.engine, "Forest", seat="B", ref=f"late-forest-{i}")
        self._start(game, source, flash)
        offer = self.action(game, "A", source)
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": offer["id"], "pay": "auto"})
        self.cast_for(game, "A", source)
        self.assertEqual(4, game.state.stack[-1].context["mana_spent_total"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertFalse(game.state.delayed_triggers)
        self.until(game, lambda g: g.state.step == "end_step")
        turn = game.state.turn_sequence
        self.cast_for(game, "B", flash)
        self.assertEqual(0, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[flash.object_id].zone)
        self._return(game, source, active="B", turn=turn + 1)

    def test_token_entries_and_cast_regression_schedule_one_return_to_the_actual_owner(self):
        for name, on_cast, on_entry in (("Saltskitter", 0, 2), ("Norin the Wary", 1, 0)):
            with self.subTest(name=name):
                game = self.session(607382 + on_cast)
                source = self.add(game.engine, name, seat="B", zone="hand")
                game.engine.move_card(source.object_id, "battlefield", controller="A", log=False)
                source = game.state.cards[source.object_id]
                self.assertEqual(("B", "A"), (source.owner, source.controller))
                alarm = self.add(game.engine, "Raise the Alarm", seat="C", zone="hand")
                for i in range(2):
                    self.add(game.engine, "Plains", seat="C", ref=f"alarm-plains-{i}")
                self._start(game, source, alarm)
                self.cast_for(game, "C", alarm)
                self.assertEqual(on_cast, self.trigger_count(game, source))
                if on_entry:
                    self.until(game, lambda g: self.trigger_count(g, source) == on_entry)
                self.resolve_top(game)
                self.assertEqual("exile", game.state.cards[source.object_id].zone)
                game = self._reload(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, sum(c.is_token and c.zone == "battlefield" for c in game.state.cards.values()))
                self._return(game, source, active="A", turn=game.state.turn_sequence)

    def test_lost_ability_and_reentered_source_cannot_create_a_return(self):
        for lose_ability in (False, True):
            with self.subTest(lose_ability=lose_ability):
                game = self.session(607384 + lose_ability)
                source = self.add(game.engine, "Saltskitter")
                initial = source.logical_object_id
                entrant = self.add(game.engine, "Memnite", zone="hand")
                answer = self.add(game.engine, "Turn to Frog" if lose_ability else "Cloudshift", zone="hand")
                self.add(game.engine, "Plains")
                self.add(game.engine, "Island")
                self._start(game, source, answer)
                if lose_ability:
                    self.cast_for(game, "A", answer, [source.ref])
                    self.assertIsNone(self.resolve(game))
                self.cast_for(game, "A", entrant)
                self.resolve_top(game)
                self.assertEqual(0 if lose_ability else 1, self.trigger_count(game, source))
                if not lose_ability:
                    self.cast_for(game, "A", answer, [source.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(initial, game.state.cards[source.object_id].logical_object_id)
                game = self._reload(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.assertFalse(game.state.delayed_triggers)
                self._reload(game)


class LinkedAbilityExileNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='linked-ability-exile.sqlite3',
        sources=('bound-effect-program-cards.json', 'linked-exile-return-cards.json'),
        deck_name='Linked ability exile',
        land_count=24,
    )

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
        scenario.prepare_checkpoint(self, session, actor="C", active="C", mana={"C": 6, "W": 4, "B": 4})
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
        # CR 104.5: terminal draws run normal departure cleanup for all drawing seats.
        self.assertEqual([], session.state.active_seats())
        self.assertCountEqual(["A", "B", "C", "D"], session.state.eliminated_players)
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

    def test_visible_exile_belongs_to_exact_source_and_target_incarnations(self):
        session, _, _ = self.linked_loop("Faceless Butcher", 104040190)
        held, holder = (next(card for card in session.state.cards.values() if card.ref == ref)
                        for ref in ("loop-held", "loop-holder"))

        def links():
            return session.projector._obj(holder, "spectator").get("linked_exile")

        self.assertEqual([held.ref], links())
        held.face_down = True
        self.assertIsNone(links())
        held.face_down = False
        held.zone_change_counter += 1
        self.assertIsNone(links())
        held.zone_change_counter -= 1
        holder.zone_change_counter += 1
        self.assertIsNone(links())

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
            result = scenario.accepted_action(self, session.act, "pilot:" + actor, {
                "action_id": "choose", "choice": "decline" if index == 7 else "apply",
            })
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
        scenario.prepare_checkpoint(self, session, journey, mana={"C": 2, "W": 2})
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
        scenario.prepare_checkpoint(self, session, mana={"C": 4, "W": 5, "U": 3})
        self.cast(session, "A", hunter)
        self.target(session, "A", [first.ref])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        declined = self.replay(session, load=True)
        result = scenario.accepted_action(self, declined.act, "pilot:A", {"action_id": "choose", "choice": "decline"})
        self.assertIsNone(self.resolve(declined))
        self.assertEqual("battlefield", declined.state.cards[first.object_id].zone)
        self.replay(declined, load=True)

        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[first.object_id].zone)
        original = session.state.cards[hunter.object_id].logical_object_id
        self.cast(session, "A", blink, [hunter.ref])
        self.target(session, "A", [second.ref])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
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
        scenario.prepare_checkpoint(self, session, mana={"C": 5, "W": 4})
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
            assert_rejected_action_preserves_state_hash(self, session, "pilot:A", command)
            session = self.replay(session, load=True)
            result = scenario.accepted_action(self, session.act, "pilot:" + actor, command)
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
        directory = Path(cls.temporary.name)
        path = directory / "blink.sqlite3"
        extra = directory / "announced-return.json"
        original = ROOT / "tests/fixtures/linked-exile-return-cards.json"
        rows = json.loads(original.read_text(encoding="utf-8"))
        spell = next(row for row in rows["cards"] if row["name"] == "Generic Delayed Blink")
        creature = next(row for row in rows["cards"] if row["name"] == "Generic Blink Victim")
        rows["cards"] = [
            {**spell, "oracle_id": "00000000-0000-4000-8000-000000001293", "cmc": 1,
             "name": "Clockwork Detour", "mana_cost": "{X}{W}", "oracle_text": _ANNOUNCED_DELAYED_RETURN},
            {**creature, "oracle_id": "00000000-0000-4000-8000-000000001294",
             "name": "Clockwork Envoy", "type_line": "Artifact Creature — Scout"},
        ]
        rows["rulings"] = []
        extra.write_text(json.dumps(rows), encoding="utf-8")
        build_fixture_database([original, extra], path)
        cls.db = CardDatabase(path)
        cls.deck = DeckDefinition("Generic blink", [DeckEntry("Generic Blink Commander",1,"commander"), DeckEntry("Generic Blink Plains",15)], ["Generic Blink Commander"])

    tearDownClass = native_database_teardown()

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
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"]})
        self.assertTrue(source.tapped)
        self.assertTrue(session.state.stack or session.state.pending_trigger_batches)
        before_rejected = authoritative_state_hash(session.state)
        rejected = scenario.rejected_action_without_message(self, session.act, "pilot:A", {"action_id": action["id"]})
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
        session.engine.permissions.invalidate_current()
        session.state.pending_decision = None
        session.state.priority_player = None
        session.state.priority_passes = []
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

    def test_trusted_announced_union_handles_zero_partial_resolution_and_replay(self):
        session = self.session(24401293)
        self.register(session)
        zero = self.add(session, "Clockwork Detour", "DETOUR-ZERO")
        spell = self.add(session, "Clockwork Detour", "DETOUR-TWO")
        first = self.add(session, "Generic Blink Victim", "FIRST-CREATURE", owner="B", zone="battlefield")
        both = self.add(session, "Clockwork Envoy", "DUAL-TYPE", owner="C", controller="A", zone="battlefield")
        land = self.add(session, "Generic Blink Plains", "LAND", owner="B", zone="battlefield")
        destroy = self.add(session, "Generic Blink Destroy", "RESPONSE")
        self.seal(session)

        def submit(card, value, targets):
            session.engine.pump()
            return session.act("pilot:A", {
                "action_id": "cast:" + card.ref, "x": value, "targets": targets, "pay": "auto",
            })

        before = authoritative_state_hash(session.state)
        for targets in ([both.ref], [both.ref, both.ref], [both.ref, land.ref]):
            result = scenario.rejected_action_without_message(self, submit, spell, 2, targets)
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, submit, zero, 0, [])
        self.finish(session)
        self.assertFalse(any(trigger.active for trigger in session.state.delayed_triggers))
        result = scenario.accepted_action(self, submit, spell, 2, [first.ref, both.ref])
        self.cast(session, destroy, [first.ref])
        self.finish(session)
        self.assertEqual("graveyard", session.state.cards[first.object_id].zone)
        self.assertEqual("exile", session.state.cards[both.object_id].zone)
        self.assertEqual(1, sum(trigger.active for trigger in session.state.delayed_triggers))
        self.advance(session, "ending", "end_step")
        self.finish(session)
        returned = session.state.cards[both.object_id]
        self.assertEqual(("battlefield", "C", 2), (returned.zone, returned.controller, returned.zone_change_counter))
        self.assertEqual("battlefield", session.state.cards[land.object_id].zone)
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
        result = scenario.accepted_action(self, session.act, principal,{"action_id":"choose","replacement":selected})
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
        # CR 613.7m (entry_timestamp_version=1): distinct controllers receive consecutive APNAP timestamps.
        self.assertLess(first.zone_timestamp,second.zone_timestamp)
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
            "closed-effect-program-cards.json",
        )], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Returned subtype witness", land_count=25)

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

    def test_personify_returns_the_original_card_to_its_owner_then_creates_a_changeling(self):
        for case in ("borrowed", "token", "stale"):
            with self.subTest(case=case):
                game = self.session(4007040 + len(case))
                source = self.add(game.engine, "Personify", zone="hand", ref="personify-spell")
                enemy = self.add(game.engine, "Generic Bound Body", seat="C", ref="personify-enemy")
                target = self.add(game.engine, "Generic Bound Body", seat="B", ref="personify-target")
                game.engine.change_control(target.object_id, "A", reason="borrowed creature fixture")
                if case == "token":
                    ref, = game.engine.create_token("A", name="Original Spirit", characteristics={
                        "type_line": "Creature — Spirit", "power": "1", "toughness": "1", "colors": ["W"],
                    })
                    target = game.engine._resolve_object("A", ref, zones={"battlefield"})
                bounce = self.add(game.engine, "Generic Blink Bounce", seat="B", zone="hand", ref="personify-bounce")
                game.state.players["B"].mana_pool["W"] = 1
                scenario.prepare_checkpoint(self, game, source, mana={"C": 4, "W": 3})
                before = authoritative_state_hash(game.state)
                rejected = game.act("pilot:A", {"action_id": f"cast:{source.ref}", "pay": "auto",
                                                "targets": [enemy.ref]})
                self.assertFalse(rejected.ok, rejected.summary)
                self.assertEqual(before, authoritative_state_hash(game.state))
                old = target.logical_object_id
                self.cast(game, "A", source, [target.ref])
                if case == "stale":
                    self.cast(game, "B", bounce, [target.ref])
                    self.resolve_top(game)
                self.resolve_top(game)
                tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
                if case == "stale":
                    self.assertEqual("hand", game.state.cards[target.object_id].zone)
                    self.assertFalse(tokens)
                else:
                    token, = tokens
                    self.assertEqual("A", token.controller)
                    self.assertTrue({"spirit", "ninja"}.issubset(self.subtype(game, token)))
                    if case == "borrowed":
                        returned = game.state.cards[target.object_id]
                        self.assertEqual(("battlefield", "B", "B"), (returned.zone, returned.controller, returned.owner))
                        self.assertNotEqual(old, returned.logical_object_id)
                    else:
                        self.assertNotEqual(target.object_id, token.object_id)
                self.replay(game, load=True)

    def test_linked_return_token_suffix_requires_the_ordinary_owner_return(self):
        from dataclasses import replace

        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        source = self.db.lookup("Personify", fuzzy=False)
        result = compile_oracle_card(source, **options)
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = result.faces[0].nodes
        self.assertEqual(["linked_exile_return", "linked_exile_return", "create_token"],
                         [effect["op"] for effect in node.effects])
        self.assertIn("continuous.characteristics.changeling", node.capability_dependencies)
        revised = replace(source, oracle_text=source.oracle_text.replace("its owner's control", "your control"))
        self.assertTrue(compile_oracle_card(revised, **options).material_residuals)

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
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        result = scenario.accepted_action(self, game.act, "pilot:B", command)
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
    setUpClass = native_fixture.native_database_setup(
        filename='soulherder-exile-events.sqlite3',
        sources=('bound-effect-program-cards.json', 'soulherder-exile-event-cards.json'),
        deck_name='Original Soulherder exile events',
        land='Generic Bound Plains',
    )

    def play(self, seed):
        game = self.session(seed)
        for player in game.state.players.values():
            for object_id in tuple(player.zones["hand"][3:]):
                game.engine.move_card(object_id, "library", log=False)
        return game

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def act(self, game, seat, action_id, **fields):
        result = scenario.accepted_action(self, game.act, f"pilot:{seat}", {"action_id": action_id, **fields})

    def refuse(self, game, seat, action_id, **fields):
        before = authoritative_state_hash(game.state)
        result = scenario.rejected_action(self, game.act, f"pilot:{seat}", {"action_id": action_id, **fields})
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
        scenario.prepare_checkpoint(self, game, active="B", actor="B", mana={"C": 7, "U": 1, "W": 3})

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
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "R": 1})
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


class TargetedNextEndStepReturnTests(InheritedNativeFixture, unittest.TestCase):
    cards = [
        {"oracle_id": "70f14b10-8129-4249-a267-8b4be5d9befa", "name": "Astral Slide",
         "mana_cost": "{2}{W}", "cmc": 3, "type_line": "Enchantment",
         "oracle_text": ("Whenever a player cycles a card, you may exile target creature. If you do, return that "
                         "card to the battlefield under its owner's control at the beginning of the next end step."),
         "power": None, "toughness": None, "loyalty": None, "defense": None,
         "colors": ["W"], "color_identity": ["W"], "keywords": [], "produced_mana": [],
         "layout": "normal", "released_at": "2006-01-01", "faces": [],
         "legalities": {
             "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
             "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
             "legacy": "legal", "modern": "not_legal", "oathbreaker": "legal", "oldschool": "not_legal",
             "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "not_legal",
             "predh": "legal", "premodern": "legal", "standard": "not_legal", "standardbrawl": "not_legal",
             "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
         }},
        {"oracle_id": "c687af9b-2159-4965-a068-ce4db1ce801c", "name": "Blizzard Strix",
         "mana_cost": "{4}{U}", "cmc": 5, "type_line": "Snow Creature — Bird",
         "oracle_text": ("Flash\nFlying\nWhen this creature enters, if you control another snow permanent, exile "
                         "target permanent other than this creature. Return that card to the battlefield under its "
                         "owner's control at the beginning of the next end step."),
         "power": "3", "toughness": "2", "loyalty": None, "defense": None,
         "colors": ["U"], "color_identity": ["U"], "keywords": ["Flying", "Flash"], "produced_mana": [],
         "layout": "normal", "released_at": "2019-06-14", "faces": [],
         "legalities": {
             "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
             "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
             "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
             "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "not_legal",
             "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
             "timeless": "not_legal", "tlr": "not_legal", "vintage": "legal",
         }},
    ]
    rulings = [
        {"oracle_id": "70f14b10-8129-4249-a267-8b4be5d9befa", "published_at": "2004-10-04", "source": "wotc",
         "comment": ("If a player cycles a card during the end step, the creature that is exiled won't come "
                     "back until the end of the next turn.")},
        {"oracle_id": "70f14b10-8129-4249-a267-8b4be5d9befa", "published_at": "2008-08-01", "source": "wotc",
         "comment": ("If a face-down card is exiled, it turns face-up and remains face-up when it returns to "
                     "the battlefield. This does not trigger any abilities that would trigger on it being "
                     "turned face-up.")},
        {"oracle_id": "c687af9b-2159-4965-a068-ce4db1ce801c", "published_at": "2019-06-14", "source": "wotc",
         "comment": ("Auras attached to the exiled permanent will be put into their owners’ graveyards. "
                     "Equipment attached to the exiled permanent will become unattached and remain on the "
                     "battlefield. Any counters on the exiled permanent will cease to exist. Once the exiled "
                     "permanent returns, it’s considered a new object with no relation to the object that it "
                     "was.")},
        {"oracle_id": "c687af9b-2159-4965-a068-ce4db1ce801c", "published_at": "2019-06-14", "source": "wotc",
         "comment": ("If Blizzard Strix enters the battlefield during a player’s end step, the exiled permanent "
                     "will remain exiled until the next turn’s end step.")},
        {"oracle_id": "c687af9b-2159-4965-a068-ce4db1ce801c", "published_at": "2019-06-14", "source": "wotc",
         "comment": ("If a token is exiled this way, it will cease to exist and won’t return to the "
                     "battlefield.")},
    ]
    slide, strix = (row["name"] for row in cards)
    _start = OtherCreatureEntryReturnTests._start
    _reload = OtherCreatureEntryReturnTests._reload
    _return = OtherCreatureEntryReturnTests._return
    play = SoulherderExileNativeTests.play
    act = SoulherderExileNativeTests.act
    refuse = SoulherderExileNativeTests.refuse
    current = SoulherderExileNativeTests.current

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        sibling = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]["Flickerwisp"]
        rulings = json.loads((fixtures / "additional-end-step-cards.json").read_bytes())["rulings"]
        source = folder / "targeted-end-step-return.json"
        source.write_text(json.dumps({
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [*cls.cards, sibling],
            "rulings": [*cls.rulings, *(row for row in rulings if row["oracle_id"] == sibling["oracle_id"])],
        }), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, folder, basename + "-cards.json", names)
            for basename, names in (
                ("ability-kind-cost-modifier", {"Bonesplitter"}),
                ("fixed-basic-type-setting", {"Snow-Covered Island"}),
                ("target-player-query-amount", {"Island", "Plains"}),
                ("bargain", {"Raise the Alarm"}),
                ("state-qualified-zone", {"Cloudshift"}),
                ("ability-source-counter", {"Boomerang"}),
            )
        ]
        database = folder / "targeted-end-step-return.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, *support], database)
        native_fixture.finish_bound_native_database(cls, database, deck_name="Targeted end step return")

    def _lands(self, game, seat, count, name="Island"):
        return [self.add(game.engine, name, seat=seat, ref=f"{seat}-{name}-{index}")
                for index in range(count)]

    def _activate(self, game, seat, source, targets=()):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        row, = [a for a in actions if a["id"].startswith(f"activate:{source.ref}:")]
        self.act(game, seat, row["id"], targets=list(targets), pay="auto")

    def _target(self, game, source, target, *, forbidden):
        pending = game.state.pending_decision
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        legal = pending.payload_by_actor["A"]["target_schema"]["legal_refs"]
        self.assertIn(target.ref, legal)
        self.assertNotIn(forbidden.ref, legal)
        self.refuse(game, "B", "choose", targets=[target.ref])
        self.refuse(game, "A", "choose", targets=[])
        self.refuse(game, "A", "choose", targets=[forbidden.ref])
        self.act(game, "A", "choose", targets=[target.ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(("A", [target.ref]), (game.state.stack[-1].controller, game.state.stack[-1].targets))

    def test_strix_keeps_the_intervening_snow_check_on_a_mandatory_source_excluding_pair(self):
        from quorune.continuous_conditions import FixedPublicStateConditionSpec

        card = self.db.lookup(self.strix, fuzzy=False)
        self.assertEqual(self.cards[1]["oracle_id"], card.oracle_id)
        self.assertCountEqual([r["comment"] for r in self.rulings if r["oracle_id"] == card.oracle_id],
                              [r.comment for r in self.db.rulings(card)])
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        node, = (n for n in ir.faces[0].nodes if n.kind == "triggered_ability")
        self.assertEqual(card.oracle_text.splitlines()[-1], card.oracle_text[node.span.start:node.span.end])
        self.assertEqual(("permanent.enter.self", "battlefield"), (node.event, node.active_zone))
        self.assertEqual(1, node.target_schema["count"])
        self.assertNotIn("up_to", node.target_schema)
        self.assertTrue(node.target_schema["source_exclusion"])
        self.assertNotIn("effect.choice.optional_fixed", node.capability_dependencies)
        game = self.play(607411)
        source = self.add(game.engine, card.name, zone="hand")
        self.assert_closed(game, source)
        program, = (p for p in game.engine.semantics.programs_for_oracle(card.oracle_id) if p.event == node.event)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertIn("intervening_condition", program.coverage)
        clauses = node.event_condition.get("all", [node.event_condition])
        fact, = (term for term in clauses if term.get("field") == "fixed_public_state_condition")
        check = FixedPublicStateConditionSpec.from_dict(fact["condition"])
        self.assertEqual(("query_count_at_least", 1, "controller_zone", True, ("snow",)),
                         (check.kind.value, check.amount, check.quantity.scope.value,
                          check.quantity.exclude_source, check.quantity.query.supertypes_all))
        exile, returning = node.effects
        self.assertEqual(("exile", "return", "$targets"), (exile["phase"], returning["phase"], exile["cards"]))
        self.assertEqual(exile["binding_id"], returning["binding_id"])
        self.assertEqual(exile["spec"], returning["spec"])
        self.assertEqual(LinkedExileReturnSpec(timing="next_end_step").to_dict(), exile["spec"])
        withdraw = self.verified_dependency_withdrawal()
        for capability in ("zone.linked_exile_return.fixed", "trigger.condition.fixed_public_state"):
            self.assertIn(capability, node.capability_dependencies)
            self.assert_shared_capability_required(card.oracle_id, capability, withdraw=withdraw)

    def test_unsupported_optional_conditional_delay_and_malformed_neighbors_stay_residual(self):
        from quorune.compiler.public_condition_surfaces import fixed_condition_subject_extension

        slide = self.db.lookup(self.slide, fuzzy=False)
        self.assertEqual(self.cards[0]["oracle_id"], slide.oracle_id)
        self.assertEqual(self.cards[0]["oracle_text"], slide.oracle_text)
        result = linked_exile_return_effect_template(
            slide.oracle_text.split(", ", 1)[1], card_name=slide.name, source_is_permanent=True,
        )
        self.assertIsNone(result)
        ir = compile_oracle_card(slide, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)
        self.assertTrue(ir.material_residuals)
        for text in ("other snow permanent with flying", "other nonbasic permanent", "other snow permanent card"):
            self.assertIsNone(fixed_condition_subject_extension(text))
        card = self.db.lookup(self.strix, fuzzy=False)
        for before, after in (
            ("other than this creature", "other than that creature"),
            ("another snow permanent", "another snow permanent with flying"),
            ("its owner's control", "an opponent's control"),
            ("the next end step", "the next draw step"),
        ):
            with self.subTest(mutation=after):
                changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
                ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_flickerwisp_has_no_snow_requirement_and_both_triggers_ignore_a_reentered_target(self):
        for index, (name, moved) in enumerate((("Flickerwisp", False), ("Flickerwisp", True), (self.strix, True))):
            with self.subTest(name=name, moved=moved):
                game = self.play(607412 + index)
                source = self.add(game.engine, name, zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat="B")
                blink = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                if name == self.strix:
                    self.add(game.engine, "Snow-Covered Island")
                    self._lands(game, "A", 4)
                else:
                    self._lands(game, "A", 3, "Plains")
                self._lands(game, "B", 1, "Plains")
                self._start(game, source, blink)
                self._enter(game, source, target)
                if moved:
                    before = target.logical_object_id
                    self.cast_for(game, "B", blink, [target.ref])
                    self.resolve_top(game)
                    self.assertNotEqual(before, self.current(game, target).logical_object_id)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("battlefield", self.current(game, target).zone)
                    self.assertFalse(any(t.active for t in game.state.delayed_triggers))
                    self._reload(game)
                else:
                    self.assertIsNone(self.resolve(game))
                    self._return(game, target, active="A", turn=game.state.turn_sequence)

    def test_only_the_entering_object_is_excluded_even_with_an_identical_snow_creature(self):
        game = self.play(607415)
        source = self.add(game.engine, self.strix, zone="hand", ref="entering-bird")
        target = self.add(game.engine, self.strix, ref="other-bird")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self._lands(game, "A", 5)
        self._lands(game, "B", 1)
        self._start(game, source, target, bounce)
        self._enter(game, source, target)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", self.current(game, target).zone)
        self.cast_for(game, "B", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", self.current(game, source).zone)
        self._return(game, target, active="A", turn=game.state.turn_sequence)

    def _enter(self, game, source, target):
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        current = self.current(game, source)
        self.assertEqual("battlefield", current.zone)
        self.assertIn("flying", game.engine._combat_keywords(current))
        self._target(game, current, target, forbidden=current)

    def test_strix_checks_another_controlled_snow_permanent_at_placement_and_resolution(self):
        for index, snow_owner in enumerate(("B", "A")):
            with self.subTest(snow_owner=snow_owner):
                game = self.play(607417 + index)
                strix = self.add(game.engine, self.strix, zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat="D")
                snow = self.add(game.engine, "Snow-Covered Island", seat=snow_owner)
                bounce = self.add(game.engine, "Boomerang", seat="C", zone="hand")
                self._lands(game, "A", 5)
                self._lands(game, "C", 2)
                self._start(game, strix, bounce)
                prior = target.logical_object_id
                if snow_owner == "B":
                    self.cast_for(game, "A", strix)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", self.current(game, strix).zone)
                    self.assertEqual(0, self.trigger_count(game, strix))
                else:
                    self._enter(game, strix, target)
                    self.cast_for(game, "C", bounce, [snow.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", self.current(game, snow).zone)
                    self.assertEqual(1, self.trigger_count(game, strix))
                    game = self._reload(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(prior, self.current(game, target).logical_object_id)
                self.assertFalse(any(t.active for t in game.state.delayed_triggers))
                self._reload(game)

    def test_strix_flashes_during_an_opponents_end_step_and_returns_a_land_next_turn(self):
        game = self.play(607419)
        strix = self.add(game.engine, self.strix, zone="hand")
        self.add(game.engine, "Snow-Covered Island")
        target = self.add(game.engine, "Forest", seat="D")
        self._lands(game, "A", 4)
        self._start(game, strix)
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "end_step")
        turn = game.state.turn_sequence
        self._enter(game, strix, target)
        self.refuse(game, "A", "choose", choice="decline")
        self.assertIsNone(self.resolve(game))
        self._return(game, target, active="C", turn=turn + 1)

    def test_strix_returns_a_new_object_to_its_owner_without_counters_aura_or_equipment(self):
        game = self.play(607420)
        strix = self.add(game.engine, self.strix, zone="hand")
        snow = self.add(game.engine, "Snow-Covered Island")
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        target.counters["+1/+1"] = 1
        original = target.logical_object_id
        aura = self.add(game.engine, "Control Magic", zone="hand")
        equipment = self.add(game.engine, "Bonesplitter")
        self._lands(game, "A", 9)
        self._start(game, strix, aura, equipment)
        self.cast_for(game, "A", aura, [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", self.current(game, target).controller)
        self._activate(game, "A", equipment, [target.ref])
        self.assertIsNone(self.resolve(game))
        for attachment in (aura, equipment):
            self.assertEqual(target.object_id, self.current(game, attachment).attached_to)
        self._enter(game, strix, target)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", self.current(game, snow).zone)
        self.assertEqual("graveyard", self.current(game, aura).zone)
        self.assertEqual("battlefield", self.current(game, equipment).zone)
        self.assertIsNone(self.current(game, equipment).attached_to)
        game = self._return(game, target, active="A", turn=game.state.turn_sequence)
        returned = self.current(game, target)
        self.assertEqual(("B", "B", {}), (returned.owner, returned.controller, returned.counters))
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertFalse(returned.attachments)

    def test_strix_exiles_a_token_without_creating_a_return(self):
        game = self.play(607421)
        strix = self.add(game.engine, self.strix, zone="hand")
        self.add(game.engine, "Snow-Covered Island")
        alarm = self.add(game.engine, "Raise the Alarm", seat="B", zone="hand")
        self._lands(game, "A", 4)
        self._lands(game, "B", 2, "Plains")
        self._start(game, strix, alarm)
        self.cast_for(game, "B", alarm)
        self.assertIsNone(self.resolve(game))
        target, other = (c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield")
        self._enter(game, strix, target)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("outside", self.current(game, target).zone)
        self.assertFalse(any(t.active for t in game.state.delayed_triggers))
        game = self._reload(game)
        self.until(game, lambda g: g.state.step == "end_step")
        self.assertIsNone(self.resolve(game))
        self.assertEqual([other.object_id], [c.object_id for c in game.state.cards.values()
                                             if c.is_token and c.zone == "battlefield"])
        self._reload(game)
