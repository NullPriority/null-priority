"""CR 702.29. Cycling cost identity, combined triggers and private search."""

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
import test_bound_effect_programs as bound
from test_linked_abilities import move_choosing_entry_name
import test_self_public_zone_casting as public
from quorune.carddb import CardDatabase
from quorune.cycling_abilities import (
    CyclingActivation,
    compile_ordinary_cycling_ability,
    compile_typecycling_ability,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.activation.ability_kinds import activation_matches_cost_scope
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.cycling_abilities import (
    cycling_specs_from_descriptors,
    ordinary_cycling_specs_from_descriptors,
)
from scripts.build_test_database import build_fixture_database


class CyclingIdentityTests(unittest.TestCase):
    def test_conflicting_identity_cannot_hide_in_ordinary_filter(self):
        ordinary = compile_ordinary_cycling_ability(
            material_line="Cycling {2}", oracle_line="Cycling {2}", line_index=0,
        )
        typed = compile_typecycling_ability(
            material_line="Mountaincycling {2}", oracle_line="Mountaincycling {2}", line_index=0,
        )
        draw = CyclingActivation(ordinary)
        search = CyclingActivation(typed)
        self.assertEqual(("cycling", "typecycling"), (draw.event_kind, search.event_kind))
        for activation in (draw, search):
            for version in (True, 1.0, "1"):
                with self.assertRaises(SemanticNodeError):
                    cycling_specs_from_descriptors([
                        {**activation.descriptor(), "schema_version": version}
                    ])
        for lower in (cycling_specs_from_descriptors, ordinary_cycling_specs_from_descriptors):
            for duplicate in (draw, search):
                with self.assertRaisesRegex(SemanticNodeError, "Duplicate cycling"):
                    lower([draw.descriptor(), duplicate.descriptor()])
        first, second = (
            replace(typed, ability_id=f"ab1:typecycling-instance:{n}") for n in (1, 2)
        )
        descriptors = [CyclingActivation(spec).descriptor() for spec in (first, second)]
        self.assertEqual((first, second), cycling_specs_from_descriptors(descriptors))
        self.assertEqual((), ordinary_cycling_specs_from_descriptors(descriptors))


class CyclingPaymentTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = bound.BoundEffectProgramRuntimeTests.session
    add = bound.BoundEffectProgramRuntimeTests.add
    checkpoint = bound.BoundEffectProgramRuntimeTests.checkpoint
    resolve = bound.BoundEffectProgramRuntimeTests.resolve
    replay = bound.BoundEffectProgramRuntimeTests.replay
    prepare = public.SelfPublicZoneRuntimeTests.prepare

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        path = Path(tmp.name) / "cycling.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / (name + ".json") for name in (
            "bound-effect-program-cards", "paired-typecycling-cards",
            "ability-kind-cost-modifier-cards", "cycle-or-discard-event-cards",
            "entry-card-name-static-restrictions-cards",
        )], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Cycling costs", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def offers(self, session, source):
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row["id"] for row in actions if row["id"].startswith(f"activate:{source.ref}:")]

    def reject(self, session, action):
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:A", action)
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_mountaincycling_reduced_exiled_and_counted_once(self):
        game = self.session(70229421)
        engine = game.engine
        self.add(engine, "Fluctuator")
        self.add(engine, "Dauthi Voidwalker", seat="B")
        observer = self.add(engine, "Hekma Sentinels")
        source = self.add(engine, "Valley Rannet", zone="hand")
        self.prepare(game)
        offers = self.offers(game, source)
        self.assertEqual(2, len(offers))
        first = next(action for action in offers if action.endswith(":typecycling-instance:1"))
        ability = next(a for a in engine._activated_abilities(source)
                       if first == f"activate:{source.ref}:{a.ability_id}")
        self.assertIn("Mountain", ability.effect_text)
        self.assertTrue(activation_matches_cost_scope(engine, source, ability, "cycling"))
        self.assertFalse(activation_matches_cost_scope(
            engine, source, replace(ability, effect_text="Draw a card."), "cycling",
        ))
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": first, "pay": "manual", "payment": {}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        activation, trigger = game.state.stack
        self.assertEqual(source.object_id, activation.source_object_id)
        self.assertEqual(observer.object_id, trigger.source_object_id)
        self.assertEqual("card.discarded", trigger.context["event"])
        self.assertEqual(source.ref, trigger.context["card"])
        self.assertEqual("exile", trigger.context["to"])
        game = self.replay(game, load=True)
        self.assertEqual("semantic.search", self.resolve(game).kind)
        self.assertEqual(3, game.engine._numeric_stat(observer.object_id, "power"))
        chosen = game.act("pilot:A", {"action_id": "choose", "search_cards": []})
        self.assertTrue(chosen.ok, chosen.summary)
        self.replay(game)

    def test_plain_discard_of_a_cycler_is_one_discard_and_no_activation(self):
        game = self.session(70229426)
        engine = game.engine
        for object_id in tuple(game.state.players["A"].zones["hand"]):
            engine.move_card(object_id, "library", log=False)
        observer = self.add(engine, "Hekma Sentinels")
        source = self.add(engine, "Drifting Meadow", zone="hand")
        spell = self.add(engine, "One with Nothing", zone="hand")
        self.prepare(game, mana={"B": 1})
        draws = len(game.state.players["A"].draw_history)
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": "cast:" + spell.ref, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(3, game.engine._numeric_stat(observer.object_id, "power"))
        self.assertEqual(draws, len(game.state.players["A"].draw_history))
        self.assertFalse(game.state.players["A"].zones["hand"])
        self.replay(game)

    def test_named_nonmana_ban_stops_both_cycling_results(self):
        for index, name in enumerate(("Drifting Meadow", "Valley Rannet")):
            with self.subTest(name=name):
                game = self.session(70229422 + index)
                engine = game.engine
                self.add(engine, "Fluctuator")
                source = self.add(engine, name, zone="hand")
                self.prepare(game)
                offers = self.offers(game, source)
                self.assertEqual(index + 1, len(offers))
                needle = self.add(engine, "Pithing Needle", zone="hand")
                move_choosing_entry_name(self, engine, needle, name)
                self.prepare(game)
                self.assertFalse(self.offers(game, source))
                for action in offers:
                    self.reject(game, {"action_id": action, "pay": "auto"})
                self.assertEqual("hand", game.state.cards[source.object_id].zone)

    def test_basic_landcycling_rejects_nonbasic_and_shuffles_on_failure_to_find(self):
        for index, find in enumerate((False, True)):
            with self.subTest(find=find):
                game = self.session(70229424 + index)
                source = self.add(game.engine, "Ash Barrens", zone="hand")
                nonbasic = self.add(game.engine, "Drifting Meadow", zone="library", ref="private-meadow")
                self.prepare(game, mana={"C": 1})
                action, = self.offers(game, source)
                self.checkpoint(game)
                result = game.act("pilot:A", {"action_id": action, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("semantic.search", self.resolve(game).kind)
                decision = game.packet("pilot:A", full=True)["decision"]
                candidates = {card["id"] for card in decision["ctx"]["search_cards"]}
                self.assertTrue(candidates)
                self.assertNotIn(nonbasic.ref, candidates)
                for seat in "BCD":
                    view = json.dumps(game.packet("pilot:" + seat, full=True))
                    self.assertNotIn("search_cards", view)
                    self.assertNotIn(nonbasic.ref, view)
                self.reject(game, {"action_id": "choose", "search_card": nonbasic.ref})
                game = self.replay(game, load=True)
                before = list(game.state.players["A"].zones["library"])
                selected = min(candidates)
                answer = [selected] if find else []
                result = game.act("pilot:A", {"action_id": "choose", "search_cards": answer})
                self.assertTrue(result.ok, result.summary)
                after = game.state.players["A"].zones["library"]
                hit = next(card for card in game.state.cards.values() if card.ref == selected)
                self.assertEqual("hand" if find else "library", hit.zone)
                if find:
                    before.remove(hit.object_id)
                self.assertCountEqual(before, after)
                self.assertNotEqual(before, list(after))
                for seat in "BCD":
                    view = json.dumps(game.packet("pilot:" + seat, full=True))
                    self.assertEqual(find, json.dumps(selected) in view)
                    self.assertNotIn(nonbasic.ref, view)
                self.replay(game)
