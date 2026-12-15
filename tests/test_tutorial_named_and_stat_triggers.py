"""CR 603.4 and 701 search contracts for pinned tutorial creatures."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.qualified_library_search_model import (
    CREATURE_STAT_LIBRARY_SEARCH_CAPABILITY, QualifiedLibrarySearchSpec,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.named_creature_entry_condition import (
    NAMED_CREATURE_ENTRY_CAPABILITIES, NamedCreatureEntryCondition,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


YEW = "Rootless Yew"
FAERIE = "Faerie Miscreant"
PROFILE = "commander_review"


class TutorialNamedAndStatTriggerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "tutorial-triggers.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "tutorial-named-and-stat-trigger-cards.json",
            fixtures / "bound-effect-program-cards.json",
            fixtures / "cast-power-discover-cards.json",
            fixtures / "entry-number-cast-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition(
            "Tutorial triggers", [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)], [commander],
        )

    def test_pinned_triggers_are_exact_and_reject_changed_contracts(self):
        cases = (
            (YEW, "creature.dies.self", (CREATURE_STAT_LIBRARY_SEARCH_CAPABILITY,), (
                ("dies", "enters"),
                ("power or toughness 6", "power and toughness 6"),
                ("6 or greater", "6 or less"),
                ("reveal it, ", ""),
            )),
            (FAERIE, "permanent.enter.self", NAMED_CREATURE_ENTRY_CAPABILITIES, (
                ("another creature", "a creature"),
                ("you control", "an opponent controls"),
                ("a card.", "two cards."),
                ("this creature enters", "this creature dies"),
            )),
        )
        for name, event, required, mutations in cases:
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                admitted, registry = register_card(self.db, self.registry, name)
                self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
                self.assertEqual("capability_closed", admitted["trust_basis"])
                program, = (p for p in registry.programs_for_oracle(record.oracle_id) if p.event == event)
                if name == YEW:
                    search = QualifiedLibrarySearchSpec.from_effect(program.effects[0])
                    self.assertEqual(
                        {"characteristic": "power_or_toughness", "comparison": "at_least", "value": 6},
                        search.stat_bound.to_dict(),
                    )
                else:
                    ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                    self.assertEqual(2, len(ir.faces[0].nodes), ir)
                    condition = NamedCreatureEntryCondition.from_dict(program.event_condition["condition"])
                    self.assertEqual(FAERIE, condition.name)
                    with self.assertRaises(ValueError):
                        NamedCreatureEntryCondition.from_dict({**condition.to_dict(), "schema_version": True})
                for removed in required:
                    self.assertIn(removed, program.capability_dependencies)
                    deps = tuple(capability for capability in program.capability_dependencies if capability != removed)
                    changed = replace(
                        program, capability_dependencies=deps,
                        capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict(),
                    )
                    result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                    self.assertFalse(result["strict"], result)
                    self.assertIn(f"capability:undeclared_runtime_dependency:{removed}", result["blockers"])
                for phrase, replacement in mutations:
                    with self.subTest(mutation=replacement):
                        changed = replace(record, oracle_text=record.oracle_text.replace(phrase, replacement))
                        result = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
                        self.assertNotEqual("exact", result.status, result)

    def assert_private(self, game, card, readers):
        for principal in readers:
            packet = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(card.ref, packet)
            self.assertNotIn(card.printed_name, packet)

    def test_yew_searches_for_either_stat_and_keeps_other_cards_private(self):
        for index, choose_toughness in enumerate((True, False)):
            with self.subTest(choose_toughness=choose_toughness):
                game = self.session(60300460 + index)
                game.state.config.semantic_policy = "trusted_only"
                yew = self.add(game.engine, YEW, seat="B")
                murder = self.add(game.engine, "Murder", zone="hand")
                cards = {
                    key: self.add(game.engine, name, seat="B", zone="library", ref=f"yew-private-{key}")
                    for key, name in (
                        ("power", "Craw Wurm"), ("toughness", "Fortress Crab"),
                        ("low", "Gurmag Angler"), ("vehicle", "Consulate Dreadnought"),
                    )
                }
                foreign = self.add(game.engine, "Craw Wurm", zone="library", ref="foreign-library-wurm")
                self.assert_closed(game, yew)
                self.assert_closed(game, murder)
                self.prepare(game, mana={"B": 2, "C": 1})
                self.checkpoint(game)
                actor = "pilot:B"
                before_shuffle = game.state.players["B"].stats.get("shuffle_count", 0)
                foreign_library = tuple(game.state.players["A"].zones["library"])
                self.cast(game, "A", murder, [yew.ref])
                decision = self.resolve(game)
                self.assertEqual("graveyard", game.state.cards[yew.object_id].zone)
                self.assertEqual(("semantic.search", ["B"]), (decision.kind, list(decision.actors)))
                packet = game.packet(actor, full=True)["decision"]
                options = {row["id"] for row in packet["ctx"]["search_cards"]}
                self.assertEqual({cards["power"].ref, cards["toughness"].ref}, options)
                choose, = (action for action in packet["legal_actions"] if action["id"] == "choose")
                schema = choose["choice_schema"]
                self.assertEqual((0, 1), (schema["minimum"], schema["maximum"]))
                self.assertTrue(schema["rules_may_fail_to_find"])

                other_readers = ("pilot:A", "pilot:C", "pilot:D", "spectator")
                for card in (cards["toughness"], cards["low"], cards["vehicle"]):
                    self.assert_private(game, card, other_readers)
                for principal, rejected in (
                    ("pilot:A", cards["toughness"]), (actor, cards["low"]),
                    (actor, cards["vehicle"]), (actor, foreign),
                ):
                    before = authoritative_state_hash(game.state)
                    denied = game.act(principal, {"action_id": "choose", "search_cards": [rejected.ref]})
                    self.assertFalse(denied.ok, denied.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))

                game = self.replay(game, load=True)
                card = cards["toughness"]
                accepted = game.act(actor, {"action_id": "choose", "search_cards": [card.ref] if choose_toughness else []})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if choose_toughness else "library", game.state.cards[card.object_id].zone)
                self.assertEqual(before_shuffle + 1, game.state.players["B"].stats.get("shuffle_count", 0))
                self.assertEqual(foreign_library, tuple(game.state.players["A"].zones["library"]))
                search, = (event for event in game.state.events if event.code == "library.search")
                self.assertEqual([card.ref] if choose_toughness else [], search.details["objects"])
                if choose_toughness:
                    self.assertTrue(search.details["revealed"])
                    reveal, = game.projector.event_page("spectator", after=search.event_id - 1, limit=1)["events"]
                    self.assertIn(card.printed_name, reveal["summary"])
                self.assert_private(game, cards["vehicle"], other_readers)
                self.replay(game)

    def test_faerie_checks_for_another_controlled_named_creature_at_both_windows(self):
        cases = (("alone", 0, False), ("opponent", 0, False), ("other_leaves", 1, False), ("source_leaves", 1, True))
        for index, (case, count, draws) in enumerate(cases):
            with self.subTest(case=case):
                game = self.session(60300480 + index)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, FAERIE, zone="hand", ref="entering-miscreant")
                other = None
                if case != "alone":
                    other = self.add(
                        game.engine, FAERIE, seat="B" if case == "opponent" else "A", ref="other-miscreant",
                    )
                bounce = self.add(game.engine, "Unsummon", zone="hand")
                secret = self.add(game.engine, "Air Elemental", zone="library", ref="private-faerie-draw")
                self.assert_closed(game, source)
                self.prepare(game, mana={"U": 2})
                self.checkpoint(game)
                self.cast(game, "A", source)
                self.resolve_top(game)
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
                self.assertEqual(count, self.trigger_count(game, source))
                if case in {"other_leaves", "source_leaves"}:
                    target = source if case == "source_leaves" else other
                    self.cast(game, "A", bounce, [target.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[target.object_id].zone)
                    self.assertEqual(1, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if draws else "library", game.state.cards[secret.object_id].zone)
                self.assert_private(game, secret, ("pilot:B", "pilot:C", "pilot:D", "spectator"))
                self.replay(game)


if __name__ == "__main__":
    unittest.main()
