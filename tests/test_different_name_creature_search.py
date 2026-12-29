"""Native differently named creature selection, public results, and replay."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.library_search_model import DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY, FixedCountedLibrarySearchTemplate
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash


class DifferentNameCreatureSearchTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="different-name-creature-search.sqlite3",
        sources=("different-name-creature-search-cards.json",),
        deck_name="Different-name creature search",
    )

    def compile(self, record):
        return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

    def test_exact_different_name_selector_fails_closed(self):
        original = self.db.lookup("Shared Summons", fuzzy=False)
        ir = self.compile(original)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY, node.capability_dependencies)
        self.assertIsNone(node.target_schema)
        effect, = node.effects
        self.assertEqual({"types": ["creature"]}, effect["selector"])
        self.assertIs(True, effect["different_names"])
        self.assertIs(True, effect["reveal"])
        self.assertIs(True, effect["shuffle_after"])
        self.assertEqual("hand", effect["destination"])
        for fields in ({"different_names": 1}, {"different_names": False}, {"reveal": False},
                       {"selector": {"types": ["land"]}}, {"count": {"minimum": 0, "maximum": 1}}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                FixedCountedLibrarySearchTemplate.from_effect({**effect, **fields})
        changed = replace(original, oracle_text=original.oracle_text.replace(" with different names", ""))
        self.assertFalse(any(DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY in node.capability_dependencies
                             for node in self.compile(changed).faces[0].nodes))

    def setup_search(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Shared Summons", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", zone="library", ref="first-copy-bears")
        second = self.add(game.engine, "Grizzly Bears", zone="library", ref="second-copy-bears")
        other = self.add(game.engine, "Llanowar Elves", zone="library", ref="distinct-elf")
        wrong = self.add(game.engine, "Plains", zone="library", ref="not-a-creature")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 3, "G": 2})
        count = game.state.players["A"].stats.get("shuffle_count", 0)
        self.cast_for(game, "A", source)
        self.assertEqual("semantic.search", self.resolve(game).kind)
        return game, first, second, other, wrong, count

    def select(self, game, cards, *, accepted=True, seat="A"):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", {"action_id": "choose", "search_cards": [card.ref for card in cards]})
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))
        return result

    def public_result(self, game):
        result = next(event for event in reversed(game.state.events) if event.code == "library.search")
        self.assertIs(True, result.details["revealed"])
        return result.details

    def test_actual_search_rejects_two_copies_and_reveals_only_distinct_selected_cards(self):
        game, first, second, other, wrong, before = self.setup_search(747044001)
        schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertEqual((0, 2), (schema["minimum"], schema["maximum"]))
        self.assertEqual({first.ref, second.ref, other.ref}, set(schema["legal_refs"]))
        for observer in "BCD":
            packet = game.packet("pilot:" + observer, full=True)
            self.assertIsNone(packet["decision"])
            for card in (first, second, other, wrong):
                self.assertNotIn(card.ref, json.dumps(packet))
        declined = self.select(game, [first, second], accepted=False)
        self.assertIn("different names", declined.summary)
        self.select(game, [wrong], accepted=False)
        self.select(game, [other], accepted=False, seat="B")
        self.assertEqual(before, game.state.players["A"].stats.get("shuffle_count", 0))
        game = self.replay(game, load=True)
        self.select(game, [second, other])
        self.assertEqual(before + 1, game.state.players["A"].stats["shuffle_count"])
        self.assertEqual({second.ref, other.ref}, set(self.public_result(game)["objects"]))
        for card in (second, other):
            self.assertEqual("hand", game.state.cards[card.object_id].zone)
        for card in (first, wrong):
            self.assertEqual("library", game.state.cards[card.object_id].zone)
        self.assertNotIn(first.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.replay(game, load=True)

    def test_actual_zero_and_one_replay_partial_search_and_one_shuffle(self):
        for count in (0, 1):
            with self.subTest(count=count):
                game, first, second, other, _, before = self.setup_search(747044010 + count)
                self.select(game, [first] if count else [])
                self.assertEqual(before + 1, game.state.players["A"].stats["shuffle_count"])
                self.assertEqual(count, self.public_result(game)["count"])
                self.assertEqual("hand" if count else "library", game.state.cards[first.object_id].zone)
                self.assertTrue(all(game.state.cards[card.object_id].zone == "library" for card in (second, other)))
                self.replay(game, load=True)


class DistinctAuraSearchTests(InheritedNativeFixture, unittest.TestCase):
    select = DifferentNameCreatureSearchTests.select
    public_result = DifferentNameCreatureSearchTests.public_result

    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        import tempfile
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        source = folder / "distinct-auras.json"
        card = {
            "oracle_id": "b3f9da94-c822-49b8-a1fc-be82189206af", "name": "Three Dreams",
            "mana_cost": "{4}{W}", "cmc": 5, "type_line": "Sorcery", "released_at": "2025-11-21",
            "oracle_text": (
                "Search your library for up to three Aura cards with different names, reveal them, "
                "put them into your hand, then shuffle."
            ),
            "colors": ["W"], "color_identity": ["W"], "keywords": [], "produced_mana": [], "faces": [],
            "power": None, "toughness": None, "loyalty": None, "defense": None, "layout": "normal",
            "legalities": {
                **dict.fromkeys((
                    "brawl commander competitivebrawl duel gladiator historic legacy modern oathbreaker "
                    "penny predh timeless vintage"
                ).split(), "legal"),
                **dict.fromkeys((
                    "alchemy future oldschool pauper paupercommander pioneer premodern standard standardbrawl tlr"
                ).split(), "not_legal"),
            },
        }
        source.write_text(json.dumps({
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [card], "rulings": [],
        }), encoding="utf-8")
        support = [
            write_fixture_card_subset(fixtures, folder, filename, names)
            for filename, names in (
                ("different-name-creature-search-cards.json", ["Shared Summons"]),
                ("distinct-dragon-search-cards.json", ["Tiamat"]),
                ("state-qualified-zone-cards.json", ["Plains", "Pacifism", "Oakenform", "Confiscate", "Garruk's Uprising"]),
                ("fixed-stack-spell-copy-cards.json", ["Twincast"]),
                ("awaken-cards.json", ["Island"]),
            )
        ]
        path = folder / "distinct-auras.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", source, *support], path)
        finish_bound_native_database(cls, path, deck_name="Different-name Aura search")

    def test_distinct_searches_preserve_their_own_qualified_count_and_authority(self):
        from quorune.library_search_model import (
            DISTINCT_QUALIFIED_SEARCH_CAPABILITY, FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID,
            counted_search_bound_dependencies,
        )
        from test_controller_creature_keyword_absence import register_card

        for name, count, selector, capability in (
            ("Three Dreams", 3, {"types": ["enchantment"], "subtypes_any": ["aura"]}, DISTINCT_QUALIFIED_SEARCH_CAPABILITY),
            ("Shared Summons", 2, {"types": ["creature"]}, DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY),
            ("Tiamat", 5, {"subtypes_any": ["dragon"], "excluded_name": "Tiamat"}, DISTINCT_QUALIFIED_SEARCH_CAPABILITY),
        ):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                node, = (node for node in ir.faces[0].nodes if any(e["op"] == "search" for e in node.effects))
                self.assertIsNone(node.target_schema)
                self.assertIn(capability, node.capability_dependencies)
                effect, = node.effects
                self.assertEqual(selector, effect["selector"])
                self.assertEqual({"minimum": 0, "maximum": count}, effect["count"])
                self.assertEqual(("library", "hand"), (effect["zone"], effect["destination"]))
                self.assertIs(effect["different_names"], True)
                self.assertIs(effect["reveal"], True)
                self.assertIs(effect["shuffle_after"], True)
                self.assertIs(effect["shuffle_before_placement"], False)
                self.assertEqual((FIXED_COUNTED_LIBRARY_SEARCH_CAPABILITY_ID, capability),
                                 counted_search_bound_dependencies(effect))
                self.assertEqual(effect, FixedCountedLibrarySearchTemplate.from_effect(effect).effect())
                if name == "Three Dreams":
                    self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
                    self.assertNotIn(DIFFERENT_NAME_CREATURE_SEARCH_CAPABILITY, node.capability_dependencies)
                    self.assert_shared_capability_required(card.oracle_id, capability)
                else:
                    self.assertNotIn("instruction", effect)
                    with self.assertRaises(ValueError):
                        FixedCountedLibrarySearchTemplate.from_effect({**effect, "instruction": "Choose Aura cards."})
                binding, _ = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding)
                self.assertEqual("capability_closed", binding["trust_basis"])

    def test_aura_descriptor_rejects_changes_to_scope_result_or_name_rule(self):
        from quorune.rules.library_search_capability_shapes import fixed_counted_library_search_node_capabilities

        card = self.db.lookup("Three Dreams", fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry)
        node, = ir.faces[0].nodes
        search, = node.effects
        self.assertTrue(FixedCountedLibrarySearchTemplate.from_effect(search).is_distinct_aura_search)
        self.assertTrue(fixed_counted_library_search_node_capabilities(
            effects=(search,), target_schema=None, mechanic_ids=node.mechanics))
        self.assertFalse(fixed_counted_library_search_node_capabilities(
            effects=(search,), target_schema={"count": 1, "zones": ["player"]}, mechanic_ids=node.mechanics))
        for change in (
            {"selector": {"types": ["enchantment"]}}, {"selector": {"subtypes_any": ["aura"]}},
            {"selector": {"types": ["creature"]}}, {"selector": {"types": ["artifact"], "subtypes_any": ["equipment"]}},
            {"count": {"minimum": 0, "maximum": 2}}, {"count": {"minimum": 3, "maximum": 3}},
            {"different_names": False}, {"different_names": 1}, {"instruction": "Choose any cards."},
            {"zone": "graveyard"}, {"reveal": False}, {"shuffle_after": False}, {"shuffle_before_placement": True},
            {"destination": "battlefield"}, {"player": "$target.0"},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                FixedCountedLibrarySearchTemplate.from_effect({**search, **change})
        for omitted in ("instruction", "different_names", "selector"):
            with self.subTest(omitted=omitted), self.assertRaises(ValueError):
                FixedCountedLibrarySearchTemplate.from_effect({k: v for k, v in search.items() if k != omitted})
        for old, new in (
            ("three Aura", "three creature"), ("three Aura", "two Aura"), ("three Aura", "three enchantment"),
            ("different names", "the same name"), ("reveal them, ", ""), ("then shuffle.", "then shuffle twice."),
        ):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual(card.oracle_text, changed.oracle_text)
            self.assertTrue(compile_oracle_card(changed, capability_registry=self.registry).material_residuals, changed.oracle_text)

    def begin_search(self, seed, *, copied=False):
        game = self.session(seed)
        source = self.add(game.engine, "Three Dreams", zone="hand")
        for i in range(5):
            self.add(game.engine, "Plains", ref=f"white-source-{i}")
        auras = [self.add(game.engine, name, zone="library", ref=f"eligible-aura-{i}") for i, name in enumerate((
            "Pacifism", "Pacifism", "Oakenform", "Control Magic", "Confiscate",
        ))]
        other = self.add(game.engine, "Garruk's Uprising", zone="library", ref="unrelated-enchantment")
        foreign = self.add(game.engine, "Oakenform", seat="B", zone="library", ref="foreign-aura")
        if copied:
            echo = self.add(game.engine, "Twincast", seat="B", zone="hand")
            for i in range(2):
                self.add(game.engine, "Island", seat="B", ref=f"blue-source-{i}")
            self.assert_closed(game, echo)
        scenario.prepare_checkpoint(self, game, source)
        before = {seat: game.state.players[seat].stats.get("shuffle_count", 0) for seat in "AB"}
        self.cast(game, "A", source)
        self.assertFalse(game.state.stack[-1].targets)
        if copied:
            self.cast(game, "B", echo, [game.state.stack[-1].ref])
            self.resolve_top(game)
            self.assertEqual(("spell_copy", "B"), (game.state.stack[-1].kind, game.state.stack[-1].controller))
        self.assertEqual("semantic.search", self.resolve(game).kind)
        return game, auras, other, foreign, before

    def assert_search(self, game, actor, candidates, maximum):
        decision = game.state.pending_decision
        self.assertEqual(("semantic.search", [actor]), (decision.kind, list(decision.actors)))
        self.assertEqual("Choose up to three Aura cards with different names.", decision.payload_by_actor[actor]["instruction"])
        schema = game.packet("pilot:" + actor, full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertEqual((0, maximum), (schema["minimum"], schema["maximum"]))
        self.assertEqual({c.ref for c in candidates}, set(schema["legal_refs"]))
        for observer in set("ABCD") - {actor}:
            packet = game.packet("pilot:" + observer, full=True)
            self.assertIsNone(packet["decision"])
            for card in candidates:
                self.assertNotIn(card.ref, json.dumps(packet))

    def test_hidden_aura_membership_and_duplicate_names_are_checked_before_reveal(self):
        game, auras, wrong, foreign, before = self.begin_search(747044031)
        self.assert_search(game, "A", auras, 3)
        for observer in "BCD":
            self.assertNotIn(wrong.ref, json.dumps(game.packet("pilot:" + observer, full=True)))
        rejected = self.select(game, auras[:2], accepted=False)
        self.assertIn("Aura cards with different names", rejected.summary)
        for selection in ([auras[1], auras[1]], auras[1:], [wrong], [foreign]):
            self.select(game, selection, accepted=False)
        self.select(game, [auras[0]], seat="B", accepted=False)
        self.assertEqual(before["A"], game.state.players["A"].stats.get("shuffle_count", 0))
        game = self.replay(game, load=True)
        self.assert_search(game, "A", auras, 3)
        chosen = auras[1:4]
        self.select(game, chosen)
        self.assertEqual(before["A"] + 1, game.state.players["A"].stats["shuffle_count"])
        result = self.public_result(game)
        self.assertEqual(("hand", 3), (result["destination"], result["count"]))
        self.assertCountEqual([card.ref for card in chosen], result["objects"])
        for card in chosen:
            self.assertIn(card.object_id, game.state.players["A"].zones["hand"])
        for card in (auras[0], auras[-1], wrong):
            self.assertEqual("library", game.state.cards[card.object_id].zone)
            for seat in "BCD":
                self.assertNotIn(card.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_finding_zero_one_or_two_auras_still_shuffles_once(self):
        for count in range(3):
            with self.subTest(count=count):
                game, auras, _, _, before = self.begin_search(747044032 + count)
                chosen = auras[2:2 + count]
                self.select(game, chosen)
                self.assertEqual(before["A"] + 1, game.state.players["A"].stats["shuffle_count"])
                self.assertCountEqual([card.ref for card in chosen], self.public_result(game)["objects"])
                for card in auras:
                    self.assertEqual("hand" if card in chosen else "library", game.state.cards[card.object_id].zone)
                self.replay(game, load=True)

    def test_opponents_copy_searches_only_its_controllers_library_then_original_resolves(self):
        game, auras, _, foreign, before = self.begin_search(747044035, copied=True)
        self.assert_search(game, "B", [foreign], 1)
        self.select(game, [auras[2]], seat="B", accepted=False)
        game = self.replay(game, load=True)
        self.select(game, [foreign], seat="B")
        self.assertIn(foreign.object_id, game.state.players["B"].zones["hand"])
        self.assertEqual(before["B"] + 1, game.state.players["B"].stats["shuffle_count"])
        self.assertEqual(before["A"], game.state.players["A"].stats.get("shuffle_count", 0))
        self.assertEqual("semantic.search", self.resolve(game).kind)
        self.assert_search(game, "A", auras, 3)
        self.select(game, [auras[2]])
        self.assertIn(auras[2].object_id, game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        for seat in "AB":
            self.assertEqual(before[seat] + 1, game.state.players[seat].stats["shuffle_count"])
        self.replay(game, load=True)
