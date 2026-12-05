"""Native black-devotion search, disclosure, fixed life loss, and replay."""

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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.black_devotion_library_search import BOUND_FIELD, CAPABILITY
from scripts.build_test_database import build_fixture_database


class BlackDevotionLibrarySearchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "black-devotion-library-search.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/black-devotion-library-search-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Black devotion search", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def compile(self, card):
        return compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")

    def test_closed_source_entry_search_and_life_sequence(self):
        card = self.db.lookup("Grim Servant", fuzzy=False)
        ir = self.compile(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (row for row in ir.faces[0].nodes if row.event == "permanent.enter.self")
        self.assertIn(CAPABILITY, node.capability_dependencies)
        self.assertEqual(1, node.effects[0][BOUND_FIELD])
        self.assertEqual({"op": "lose_life", "player": "$controller", "amount": 3}, node.effects[1])
        for old, new in (("to black", "to red"), ("then shuffle.", "then draw a card."),
                         ("You lose 3 life.", "You lose 2 life.")):
            with self.subTest(changed=old):
                changed = self.compile(replace(card, oracle_text=card.oracle_text.replace(old, new)))
                self.assertFalse(any(CAPABILITY in row.capability_dependencies for row in changed.faces[0].nodes))
        game = self.session(749047000)
        source = self.add(game.engine, card.name)
        self.assert_closed(game, source)
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if row.event == "permanent.enter.self")
        for changed in (replace(program, effects=program.effects[:1]), replace(program, event="permanent.enter"),
                        replace(program, effects=({**program.effects[0], BOUND_FIELD: True}, program.effects[1]))):
            with self.subTest(event=changed.event, effects=changed.effects):
                bound = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                      profile="commander_review")
                self.assertFalse(bound["strict"], bound)

    def search(self, seed, *, bounce):
        game = self.session(seed)
        source = self.add(game.engine, "Grim Servant", zone="hand")
        pips = self.add(game.engine, "Vampire Nighthawk")
        self.add(game.engine, "Vampire Nighthawk", seat="C", ref="foreign-devotion")
        eligible = self.add(game.engine, "Llanowar Elves", zone="library", ref="devotion-eligible")
        higher = self.add(game.engine, "Grizzly Bears", zone="library", ref="devotion-high")
        answer = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.assert_closed(game, answer)
        self.prepare(game, mana={"C": 3, "B": 1})
        game.state.players["B"].mana_pool.update({"U": 1})
        self.checkpoint(game)
        before = (game.state.players["A"].life, game.state.players["A"].stats.get("shuffle_count", 0))
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        if bounce:
            self.cast_for(game, "B", answer, [pips.ref])
            self.resolve_top(game)
            self.assertEqual("hand", game.state.cards[pips.object_id].zone)
        decision = self.resolve(game)
        self.assertEqual("semantic.search", decision.kind)
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual({"mana_value": {"maximum": 1 if bounce else 3}}, ctx["search_spec"]["selector"])
        legal = ctx["legal_actions"][0]["choice_schema"]
        self.assertEqual((0, 1), (legal["minimum"], legal["maximum"]))
        self.assertIn(eligible.ref, legal["legal_refs"])
        self.assertEqual(not bounce, higher.ref in legal["legal_refs"])
        self.assertEqual(before[0], game.state.players["A"].life)
        return game, eligible, higher, before

    def select(self, game, cards, *, seat="A", accepted=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action_id": "choose", "search_cards": [card.ref for card in cards]})
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def check_completion(self, game, before, selected):
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before[0] - 3, game.state.players["A"].life)
        self.assertEqual(before[1] + 1, game.state.players["A"].stats["shuffle_count"])
        event = next(row for row in reversed(game.state.events) if row.code == "library.search")
        self.assertEqual(len(selected), event.details["count"])
        if selected:
            self.assertTrue(event.details["revealed"])
            self.assertEqual([card.ref for card in selected], list(event.details["objects"]))

    def test_actual_response_updates_devotion_and_reveals_only_the_selected_card(self):
        game, eligible, higher, before = self.search(749047001, bounce=True)
        for observer in "BCD":
            packet = game.packet("pilot:" + observer, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(eligible.ref, json.dumps(packet))
            self.assertNotIn(higher.ref, json.dumps(packet))
        self.select(game, [eligible], seat="B", accepted=False)
        self.select(game, [higher], accepted=False)
        game = self.replay(game, load=True)
        self.select(game, [eligible])
        self.check_completion(game, before, [eligible])
        self.assertEqual("hand", game.state.cards[eligible.object_id].zone)
        self.assertEqual("library", game.state.cards[higher.object_id].zone)
        self.assertNotIn(higher.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game, load=True)

    def test_actual_fail_to_find_still_shuffles_and_loses_three_life(self):
        game, eligible, higher, before = self.search(749047002, bounce=False)
        self.select(game, [])
        self.check_completion(game, before, [])
        for card in (eligible, higher):
            self.assertEqual("library", game.state.cards[card.object_id].zone)
        self.replay(game, load=True)


class SourcePowerLegendarySearchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("Ember Census", "Creature — Dwarf", "{2}", 2, [], "2", "2",
             "{G}: Search your library for a legendary permanent card with mana value less than Ember Census's power, put that card onto the battlefield, then shuffle."),
            ("Empty Throne", "Legendary Artifact", "{0}", 0, [], None, None, ""),
            ("High Archive", "Legendary Artifact", "{3}", 3, [], None, None, ""),
            ("Sealed Pinnacle", "Legendary Artifact", "{4}", 4, [], None, None, ""),
            ("Common Annex", "Artifact", "{2}", 2, [], None, None, ""),
            ("Ley Surge", "Instant", "{G}", 1, ["G"], None, None, "Target creature gets +2/+2 until end of turn."),
            ("Return the Herald", "Instant", "{U}", 1, ["U"], None, None, "Return target creature to its owner's hand."),
            ("Drop the Banner", "Instant", "{B}", 1, ["B"], None, None, "Target creature gets -2/-0 until end of turn."),
        ]
        records = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                   "source": "Original activation search cardinality and current incarnation fixtures", "rulings": [],
                   "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{124000 + index:012d}", "name": name, "mana_cost": mana,
             "cmc": value, "type_line": type_line, "oracle_text": oracle_text, "colors": colors,
             "color_identity": colors, "power": power, "toughness": toughness, "layout": "normal",
             "keywords": [], "legalities": {"commander": "legal"}}
            for index, (name, type_line, mana, value, colors, power, toughness, oracle_text) in enumerate(specs)]}
        fixture = folder / "source-power-legendary-search.json"
        fixture.write_text(json.dumps(records), encoding="utf-8")
        path = folder / "source-power-legendary-search.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original source power and private search", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _search(self, mode):
        game = self.session(124001)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Ember Census")
        zero = self.add(game.engine, "Empty Throne", zone="library", ref="hidden-zero-legend")
        eligible = self.add(game.engine, "High Archive", zone="library", ref="hidden-three-legend")
        equal = self.add(game.engine, "Sealed Pinnacle", zone="library", ref="hidden-four-legend")
        plain = self.add(game.engine, "Common Annex", zone="library", ref="hidden-nonlegend")
        pump = self.add(game.engine, "Ley Surge", seat="B", zone="hand")
        bounce = self.add(game.engine, "Return the Herald", seat="C", zone="hand")
        shrink = self.add(game.engine, "Drop the Banner", seat="B", zone="hand")
        for row in (source, pump, bounce, shrink):
            self.assert_closed(game, row)
        game.state.players["B"].mana_pool.update({"G": 1, "B": 1})
        game.state.players["C"].mana_pool.update({"U": 1})
        self.prepare(game, mana={"G": 1})
        self.checkpoint(game)
        before = game.state.players["A"].stats.get("shuffle_count", 0)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activate, = [action for action in actions if action["id"].startswith(f"activate:{source.ref}:")]
        result = game.act("pilot:A", {"action_id": activate["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.cast_for(game, "B", shrink if mode == "zero" else pump, [source.ref])
        self.resolve_top(game)
        self.assertEqual(0 if mode == "zero" else 4, game.engine._numeric_stat(source.object_id, "power"))
        if mode == "departed":
            self.cast_for(game, "C", bounce, [source.ref])
            self.resolve_top(game)
            self.assertEqual("hand", game.state.cards[source.object_id].zone)
        decision = self.resolve(game)
        self.assertEqual(("semantic.search", ["A"]), (decision.kind, decision.actors))
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        refs = set(context["legal_actions"][0]["choice_schema"]["legal_refs"])
        self.assertEqual(set() if mode == "zero" else {zero.ref, eligible.ref}, refs)
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertIsNone(packet["decision"])
            self.assertTrue(all(row.ref not in json.dumps(packet) for row in (zero, eligible, equal, plain)))
        unchanged = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "search_cards": [equal.ref]}).ok)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "search_cards": []}).ok)
        self.assertEqual(unchanged, authoritative_state_hash(game.state))
        return game, eligible, zero, before

    def test_current_and_departed_power_make_one_strictly_lesser_private_set(self):
        for mode in ("current", "departed"):
            with self.subTest(mode=mode):
                game, eligible, _, shuffles = self._search(mode)
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "search_cards": [eligible.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                actual = game.state.cards[eligible.object_id]
                self.assertEqual(("battlefield", False), (actual.zone, actual.tapped))
                self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
                self.replay(game, load=True)

    def test_zero_power_selects_no_card_but_still_finishes_the_search_and_shuffle(self):
        game, _, zero, shuffles = self._search("zero")
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": []})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[zero.object_id].zone)
        self.assertEqual(shuffles + 1, game.state.players["A"].stats["shuffle_count"])
        self.replay(game, load=True)

    def test_original_source_power_authority_detects_inclusive_bound_mutation(self):
        from unittest.mock import patch
        from quorune.rules.source_power_legendary_search import CAPABILITY, native

        game, _, _, _ = self._search("current")
        program = game.engine.semantics.get(game.state.stack[-1].semantic_key)
        retained = tuple(c for c in program.capability_dependencies if c != CAPABILITY)
        without = replace(program, capability_dependencies=retained,
            capability_closure=self.registry.closure(retained, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            without, capability_registry=self.registry, profile="commander_review")["strict"])
        with patch.object(native, "source_power_legendary_search_maximum", side_effect=lambda power: power):
            with self.assertRaises(AssertionError):
                self._search("current")
