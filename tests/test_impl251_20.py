"""CR 702.29c/f. Bound cycling identity, post-discard source and typecycling observers."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_reflexive_payments as reflexive
from quorune.carddb import CardDatabase
from quorune.cycling_abilities import (
    CyclingAbilityError,
    CyclingActivation,
    compile_ordinary_cycling_ability,
    compile_typecycling_ability,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.activation.ability_kinds import activation_matches_cost_scope
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.cycling_abilities import cycling_specs_from_descriptors
from scripts.build_test_database import build_fixture_database


class CyclingDescriptorBindingTests(unittest.TestCase):
    def test_native_cost_input_rejects_crossed_prices_labels_and_line_ids(self):
        for compiler, text, other in (
            (compile_typecycling_ability, "Mountaincycling {2}", "Forestcycling {2}"),
            (compile_ordinary_cycling_ability, "Cycling {2}", "Mountaincycling {2}"),
            (compile_ordinary_cycling_ability, "Cycling {X}{1}{U}", "Cycling {1}{U}"),
        ):
            with self.subTest(text=text):
                spec = compiler(material_line=text, oracle_line=text, line_index=2)
                descriptor = CyclingActivation(spec).descriptor()
                self.assertEqual((spec,), cycling_specs_from_descriptors([descriptor]))
                mutations = [
                    {"oracle_line": other},
                    {"oracle_line": text.replace("{2}", "{1}").replace("{U}", "{W}")},
                    {"line_index": 3},
                    {"ability_id": "ab1"},
                ]
                if compiler is compile_ordinary_cycling_ability:
                    mutations.append({"ability_id": "ab3:typecycling-instance:1"})
                else:
                    mutations.append({"label": "Forest", "search_selector": {
                        "types": ["land"], "subtypes_any": ["forest"],
                    }})
                for changed in mutations:
                    with self.subTest(changed=changed), self.assertRaises(SemanticNodeError):
                        cycling_specs_from_descriptors([
                            {**descriptor, "ability": {**descriptor["ability"], **changed}},
                        ])
                self.assertEqual((spec,), cycling_specs_from_descriptors([descriptor]))

    def test_unsupported_versions_cannot_disappear_into_legacy_activation_fallback(self):
        from quorune.semantic_runtime.cycling_abilities import ordinary_cycling_specs_from_descriptors

        spec = compile_typecycling_ability(
            material_line="Mountaincycling {2}", oracle_line="Mountaincycling {2}", line_index=0,
        )
        indexed = CyclingActivation(replace(spec, ability_id="ab1:typecycling-instance:2")).descriptor()
        bare = CyclingActivation(spec).descriptor()
        other = {"handler_id": "activation.catalog.pinned.v1"}
        self.assertEqual((spec,), cycling_specs_from_descriptors([other, bare]))
        for lower in (cycling_specs_from_descriptors, ordinary_cycling_specs_from_descriptors):
            for family in ("cycling", "typecycling"):
                future = {**bare, "handler_id": f"ability.activated.{family}.v19"}
                for entries in ([future], [other, future], [indexed, future]):
                    with self.subTest(family=family, lower=lower), self.assertRaises(SemanticNodeError):
                        lower(entries)
            for entries in ([indexed, bare], [bare, indexed], [None]):
                with self.subTest(entries=entries, lower=lower), self.assertRaises(SemanticNodeError):
                    lower(entries)

    def test_paired_search_instances_keep_their_own_printed_cost_and_selector(self):
        specs = []
        for index, (text, label) in enumerate((
            ("Mountaincycling {2}", "mountain"), ("forestcycling {1}", "forest"),
        ), 1):
            spec = compile_typecycling_ability(
                material_line=text, oracle_line=text + " (Discard this card.)", line_index=1,
            )
            typed = replace(spec, ability_id=f"ab2:typecycling-instance:{index}")
            self.assertEqual([label], typed.search_effect()["selector"]["subtypes_any"])
            self.assertEqual(3 - index, typed.to_activated_ability().mana["GENERIC"])
            specs.append(typed)
        self.assertEqual(tuple(specs), cycling_specs_from_descriptors([
            CyclingActivation(spec).descriptor() for spec in specs
        ]))
        with self.assertRaises(CyclingAbilityError):
            replace(specs[0], oracle_line=specs[1].oracle_line)


class CyclingObserverTests(InheritedNativeFixture, unittest.TestCase):
    choose = reflexive.ReflexivePaymentRuntimeTests.choose
    pay_for_targeted_child = reflexive.ReflexivePaymentRuntimeTests.pay_for_targeted_child
    prepare = reflexive.ReflexivePaymentRuntimeTests.prepare

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "cycling-observer.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / (name + ".json") for name in (
            "bound-effect-program-cards", "reflexive-payment-cards", "event-player-subject-cards",
            "paired-typecycling-cards", "ability-kind-cost-modifier-cards", "cycle-or-discard-event-cards",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Cycling observer", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_discounted_mountaincycling_triggers_cycle_only_observer_before_search(self):
        game = self.session(702_029_601)
        engine = game.engine
        watcher = self.add(engine, "Escape Protocol")
        target = self.add(engine, "Generic Bound Body")
        original = target.logical_object_id
        self.add(engine, "Fluctuator")
        self.add(engine, "Dauthi Voidwalker", seat="B")
        source = self.add(engine, "Valley Rannet", zone="hand")
        hit = self.add(engine, "Mountain", zone="library", ref="hidden-mountain-251")
        miss = self.add(engine, "Generic Bound Plains", zone="library", ref="hidden-plains-251")
        self.prepare(game, mana={"C": 1})
        for seat in "BCD":
            self.assertNotIn(source.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        action, = [
            row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if row["id"].startswith("activate:" + source.ref + ":")
            and row["id"].endswith(":typecycling-instance:1")
        ]
        ability, = [
            spec for spec in engine._activated_abilities(source)
            if action == f"activate:{source.ref}:{spec.ability_id}"
        ]
        self.assertIn("Mountain", ability.effect_text)
        self.assertTrue(activation_matches_cost_scope(engine, source, ability, "cycling"))
        self.assertFalse(activation_matches_cost_scope(
            engine, source, replace(ability, discard_source=False), "cycling",
        ))
        self.checkpoint(game)
        library = tuple(game.state.players["A"].zones["library"])
        command = {"action_id": action, "pay": "manual", "payment": {}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        activation, trigger = game.state.stack
        self.assertEqual(watcher.object_id, trigger.source_object_id)
        self.assertEqual("card.cycled", trigger.context["event"])
        self.assertEqual("typecycling", trigger.context["cycling_kind"])
        self.assertEqual(source.ref, trigger.context["card"])
        self.assertEqual(activation.stack_id, trigger.context["event_id"])
        self.assertEqual("battlefield", trigger.context["source_zone"])
        game = self.replay(game, load=True)
        self.pay_for_targeted_child(game)
        self.choose(game, targets=[target.ref])
        self.resolve_top(game)
        self.assertNotEqual(original, game.state.cards[target.object_id].logical_object_id)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        self.assertEqual([activation.stack_id], [item.stack_id for item in game.state.stack])
        self.assertEqual("semantic.search", self.resolve(game).kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["search_cards"]
        self.assertEqual([hit.ref], [option["id"] for option in options])
        for seat in "BCD":
            view = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(hit.ref, view)
            self.assertNotIn(miss.ref, view)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "search_card": miss.ref}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.choose(game, search_card=hit.ref)
        self.assertEqual("hand", game.state.cards[hit.object_id].zone)
        self.assertCountEqual([key for key in library if key != hit.object_id],
                              game.state.players["A"].zones["library"])
        for seat in "BCD":
            view = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertIn(hit.ref, view)
            self.assertNotIn(miss.ref, view)
        self.assertFalse(game.state.stack)
        self.replay(game)

    def test_discarding_a_typecycler_without_activation_never_triggers_escape_protocol(self):
        game = self.session(702_029_602)
        engine = game.engine
        for object_id in tuple(game.state.players["A"].zones["hand"]):
            engine.move_card(object_id, "library", log=False)
        self.add(engine, "Escape Protocol")
        self.add(engine, "Generic Bound Body")
        source = self.add(engine, "Valley Rannet", zone="hand")
        spell = self.add(engine, "One with Nothing", zone="hand")
        self.prepare(game, mana={"B": 1, "C": 1})
        self.checkpoint(game)
        library = tuple(game.state.players["A"].zones["library"])
        result = game.act("pilot:A", {"action_id": "cast:" + spell.ref, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.replay(game)
