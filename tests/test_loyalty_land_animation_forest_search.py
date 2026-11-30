"""Native loyalty, retained land layers, and private tapped Forest search."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.emblem_program_model import EMBLEM_THEN_LAND_SEARCH_CAPABILITY
from quorune.library_search_model import ANY_NUMBER_TAPPED_LAND_TYPE_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.loyalty_land_animation import CAPABILITY as ANIMATION
from scripts.build_test_database import build_fixture_database


SOURCE = "Nissa, Who Shakes the World"
PROFILE = "commander_review"


class LoyaltyLandAnimationForestSearchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "loyalty-land-results.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/loyalty-land-animation-forest-search-cards.json",
        ], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Retained land form and Forest search", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def ready(self, game, source, *, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        self.prepare(game, mana=mana or {"C": 0})
        self.checkpoint(game)

    def command(self, game, actor, command, *, accepted=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, command)
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def activation(self, game, source, delta):
        self.priority(game, "A")
        current = game.state.cards[source.object_id]
        ability, = [ability for ability in game.engine._activated_abilities(current)
                    if ability.loyalty_delta == delta]
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"] == f"activate:{current.ref}:{ability.ability_id}"]
        return offer

    def test_whole_card_and_independent_shape_withdrawal(self):
        row = self.db.lookup(SOURCE)
        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)

        ir = compile_card(row)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        caps = {cap for node in ir.faces[0].nodes for cap in node.capability_dependencies}
        self.assertTrue({ANIMATION, EMBLEM_THEN_LAND_SEARCH_CAPABILITY, ANY_NUMBER_TAPPED_LAND_TYPE_CAPABILITY} <= caps)
        for old, new in (("up to one target noncreature", "target"),
                         ("three +1/+1", "two +1/+1"),
                         ("tapped, then shuffle", "untapped, then shuffle")):
            self.assertNotEqual("exact", compile_card(replace(row, oracle_text=row.oracle_text.replace(old, new))).status)
        with patch("quorune.rules.loyalty_land_animation.loyalty_land_animation_template", return_value=None):
            self.assertNotEqual("exact", compile_card(row).status)
        with patch("quorune.compiler.library_search_templates.any_number_tapped_land_type_search_template", return_value=None):
            self.assertNotEqual("exact", compile_card(row).status)
        game = self.session(162001)
        source = self.add(game.engine, SOURCE)
        for cap in (ANIMATION, EMBLEM_THEN_LAND_SEARCH_CAPABILITY, ANY_NUMBER_TAPPED_LAND_TYPE_CAPABILITY):
            program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                        if cap in p.capability_dependencies]
            deps = tuple(d for d in program.capability_dependencies if d != cap)
            binding = bind_semantic_program_runtime(replace(program, capability_dependencies=deps,
                capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict()),
                capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(binding["strict"], binding)

    def test_plus_one_pays_then_animates_same_land_and_survives_source_and_cleanup(self):
        game = self.session(162002)
        source = self.add(game.engine, SOURCE)
        source.counters["loyalty"] = 5
        land = self.add(game.engine, "Tree of Tales", ref="retaining-artifact-land")
        land.tapped = True
        forest = self.add(game.engine, "Forest", ref="mana-forest")
        opponent = self.add(game.engine, "Forest", seat="B", ref="opponent-forest")
        creature_land = self.add(game.engine, "Dryad Arbor", ref="already-creature-land")
        for seat in "ABCD":
            for oid in tuple(game.state.players[seat].zones["hand"][4:]):
                game.engine.move_card(oid, "library", log=False)
        bounce = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"U": 2})
        self.ready(game, source)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        forest_mana, = [row for row in actions if row.get("source") == forest.ref and row.get("mana_ability")]
        self.command(game, "A", {"action_id": forest_mana["id"], "pay": "auto"})
        self.assertEqual(2, game.state.players["A"].mana_pool["G"])
        offer = self.activation(game, source, 1)
        self.assertEqual({land.ref, forest.ref}, set(offer["target_schema"]["legal_refs"]))
        for illegal in (opponent.ref, creature_land.ref):
            self.command(game, "A", {"action_id": offer["id"], "targets": [illegal], "pay": "auto"}, accepted=False)
        self.command(game, "A", {"action_id": offer["id"], "targets": [land.ref], "pay": "auto"})
        self.assertEqual(6, game.state.cards[source.object_id].counters["loyalty"])
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.cast(game, "B", bounce, [source.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        state = game.state.cards[land.object_id]
        self.assertFalse(state.tapped)
        self.assertEqual(3, state.counters["+1/+1"])

        def check_layers(restored):
            current = restored.state.cards[land.object_id]
            effective = restored.engine._effective_card_data(current)
            types, subtypes, _ = restored.engine._type_parts(effective["type_line"])
            self.assertEqual({"artifact", "land", "creature"}, types)
            self.assertIn("elemental", subtypes)
            self.assertTrue({"haste", "vigilance"} <= set(restored.engine._combat_keywords(current)))
            for stat in ("power", "toughness"):
                self.assertEqual(3, restored.engine._numeric_stat(current.object_id, stat))

        check_layers(game)
        turn = game.state.turn_sequence
        self.until(game, lambda s: s.state.turn_sequence > turn and s.state.pending_decision.kind == "priority")
        check_layers(game)
        self.replay(game, load=True)

    def test_zero_target_and_lost_land_keep_the_paid_loyalty(self):
        for index, mode in enumerate(("zero", "bounce", "creature")):
            with self.subTest(mode=mode):
                game = self.session(162010 + index)
                source = self.add(game.engine, SOURCE)
                source.counters["loyalty"] = 5
                land = self.add(game.engine, "Treetop Village" if mode == "creature" else "Forest", ref="optional-land")
                land.tapped = True
                bounce = self.add(game.engine, "Boomerang", seat="B", zone="hand")
                game.state.players["B"].mana_pool.update({"U": 2})
                self.ready(game, source, mana={"C": 1, "G": 1})
                offer = self.activation(game, source, 1)
                self.command(game, "A", {"action_id": offer["id"],
                                         "targets": [] if mode == "zero" else [land.ref], "pay": "auto"})
                self.assertEqual(6, game.state.cards[source.object_id].counters["loyalty"])
                if mode == "bounce":
                    self.cast(game, "B", bounce, [land.ref])
                if mode == "creature":
                    self.priority(game, "A")
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    animate, = [row for row in actions if row.get("source") == land.ref and not row.get("mana_ability")]
                    self.command(game, "A", {"action_id": animate["id"], "pay": "auto"})
                    self.resolve_top(game)
                    self.assertIn("Creature", game.engine._effective_card_data(game.state.cards[land.object_id])["type_line"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards[land.object_id]
                self.assertEqual("hand" if mode == "bounce" else "battlefield", current.zone)
                self.assertEqual(0, current.counters.get("+1/+1", 0))
                if mode != "bounce":
                    self.assertTrue(current.tapped)
                self.replay(game, load=True)

    def start_ultimate(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, SOURCE)
        source.counters["loyalty"] = 8
        own = self.add(game.engine, "Forest", ref="battlefield-forest")
        opponent = self.add(game.engine, "Forest", seat="B", ref="opposing-forest")
        forest = self.add(game.engine, "Forest", zone="library", ref="find-forest")
        garden = self.add(game.engine, "Temple Garden", zone="library", ref="find-temple-garden")
        ground = self.add(game.engine, "Stomping Ground", zone="library", ref="find-stomping-ground")
        excluded = self.add(game.engine, "Mountain", zone="library", ref="exclude-mountain")
        destroy_own = self.add(game.engine, "Stone Rain", zone="hand", ref="test-own-indestructible")
        destroy_opponent = self.add(game.engine, "Stone Rain", zone="hand", ref="test-opposing-land")
        self.ready(game, source, mana={"C": 4, "R": 2})
        before = game.state.players["A"].stats.get("shuffle_count", 0)
        offer = self.activation(game, source, -8)
        self.command(game, "A", {"action_id": offer["id"], "pay": "auto"})
        self.assertEqual("semantic.search", self.resolve(game).kind)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        emblem, = [card for card in game.state.cards.values() if card.object_kind == "emblem"]
        self.assertEqual(("A", "command"), (emblem.controller, emblem.zone))
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[own.object_id]))
        self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[opponent.object_id]))
        return game, own, opponent, (forest, garden, ground), excluded, before, destroy_own, destroy_opponent

    def test_ultimate_searches_privately_and_commits_all_forests_together_tapped(self):
        game, own, opponent, found, excluded, before, _, _ = self.start_ultimate(162020)
        decision = game.packet("pilot:A", full=True)["decision"]
        schema = decision["legal_actions"][0]["choice_schema"]
        refs = [card.ref for card in found]
        self.assertEqual((0, 3, set(refs)), (schema["minimum"], schema["maximum"], set(schema["legal_refs"])))
        for observer in "BCD":
            view = game.packet("pilot:" + observer, full=True)
            self.assertIsNone(view["decision"])
            self.assertNotIn(found[1].ref, json.dumps(view))
        for actor, chosen in (("B", refs), ("A", [excluded.ref]), ("A", [refs[0], refs[0]])):
            self.command(game, actor, {"action_id": "choose", "search_cards": chosen}, accepted=False)
        self.command(game, "A", {"action_id": "choose", "search_cards": refs,
                                 "land_entry_pending_paid_refs": [refs[1]]}, accepted=False)
        game = self.replay(game, load=True)
        self.command(game, "A", {"action_id": "choose", "search_cards": refs})
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        life = game.state.players["A"].life
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        garden, = [row for row in options if row["label"] == "Pay 2 life for Temple Garden"]
        self.command(game, "A", {"action_id": "choose", "choice": garden["id"]})
        self.assertEqual(life, game.state.players["A"].life)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "library" for card in found))
        game = self.replay(game, load=True)
        self.command(game, "A", {"action_id": "choose", "choice": "finish"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 2, game.state.players["A"].life)
        self.assertEqual(before + 1, game.state.players["A"].stats["shuffle_count"])
        self.assertEqual("library", game.state.cards[excluded.object_id].zone)
        cards = [game.state.cards[row.object_id] for row in found]
        self.assertEqual(1, len({row.zone_timestamp for row in cards}))
        self.assertTrue(all(row.zone == "battlefield" and row.tapped for row in cards))
        self.assertTrue(all("indestructible" in game.engine._combat_keywords(row) for row in cards))
        self.replay(game, load=True)

    def test_ultimate_allows_zero_and_the_emblem_keeps_own_lands_indestructible(self):
        game, own, opponent, found, _, before, destroy_own, destroy_opponent = self.start_ultimate(162021)
        self.command(game, "A", {"action_id": "choose", "search_cards": []})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, game.state.players["A"].stats["shuffle_count"])
        self.assertTrue(all(game.state.cards[row.object_id].zone == "library" for row in found))
        game = self.replay(game, load=True)
        self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[own.object_id]))
        self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[opponent.object_id]))
        self.cast(game, "A", destroy_own, [own.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[own.object_id].zone)
        self.cast(game, "A", destroy_opponent, [opponent.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[opponent.object_id].zone)
        self.replay(game, load=True)
