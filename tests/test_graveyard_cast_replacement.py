"""Actual spell origin selects exactly one fixed result before existing owners act."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.cast_origin_replacement import GRAVEYARD_CAST_REPLACEMENT_VERSION
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.flashback import FLASHBACK_CAST_OPTION_ID
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


ORIGINALS = ("Increasing Ambition", "Increasing Devotion", "Increasing Savagery")


class GraveyardCastReplacementTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "graveyard-cast-replacement.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/graveyard-cast-replacement-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Actual casting zones", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_complete_originals_retain_flashback_and_reject_unowned_shapes(self):
        for name in ORIGINALS:
            with self.subTest(name=name):
                admitted, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
                card = self.db.lookup(name, fuzzy=False)
                programs = semantics.programs_for_oracle(card.oracle_id)
                spell, = (p for p in programs if p.event == "resolve")
                wrapper, = spell.effects
                self.assertEqual(GRAVEYARD_CAST_REPLACEMENT_VERSION, wrapper["schema_version"])
                self.assertEqual("$context.cast_origin", wrapper["cast_fact"])
                self.assertTrue(any("casting.flashback.fixed_mana" in p.capability_dependencies for p in programs),
                                [p.capability_dependencies for p in programs])
                for substitute in ({**wrapper, "cast_fact": True},
                                   {**wrapper, "otherwise_effects": [{"op": "lose_life", "amount": 5}]}):
                    self.assertFalse(bind_semantic_program_runtime(
                        replace(spell, effects=[substitute]), capability_registry=self.registry,
                        profile="commander_review",
                    )["strict"])
                changed = replace(card, oracle_text=card.oracle_text.replace("a graveyard", "exile"))
                compiled = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", compiled.status)
        card = self.db.lookup("Increasing Savagery", fuzzy=False)
        changed = replace(card, oracle_text=card.oracle_text.replace("that creature instead", "another target creature instead"))
        compiled = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual("exact", compiled.status)

    def cast_from_graveyard(self, game, spell, *, targets=(), flashback=True):
        self.priority(game, "A")
        offer = self.action(game, "A", spell)
        option, = (row for row in offer["cost_options"]
                   if row["id"] == FLASHBACK_CAST_OPTION_ID) if flashback else (
                       row for row in offer["cost_options"] if row.get("permission_source")
                   )
        accepted = game.act("pilot:A", {
            "action_id": offer["id"], "from": "graveyard", "cost_option": option["id"],
            "pay": "auto", "targets": list(targets),
        })
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("graveyard", game.state.stack[-1].context["cast_origin"])
        return game.state.stack[-1].ref

    def human_tokens(self, game, seat):
        tokens = [card for card in game.state.cards.values()
                  if card.zone == "battlefield" and card.controller == seat and card.object_kind == "token"]
        for token in tokens:
            data = game.engine._effective_card_data(token)
            self.assertIn("Human", data["type_line"])
            self.assertEqual(["W"], list(data["colors"]))
            self.assertEqual((1, 1), tuple(game.engine._numeric_stat(token.object_id, key)
                                           for key in ("power", "toughness")))
        return len(tokens)

    def test_actual_devotion_hand_creates_five_and_flashback_creates_ten_more(self):
        game = self.session(61415001)
        spell = self.add(game.engine, "Increasing Devotion", zone="hand")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 10, "W": 4})
        self.checkpoint(game)
        self.cast_for(game, "A", spell, reserve={"C": 7, "W": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, self.human_tokens(game, "A"))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.cast_from_graveyard(game, game.state.cards[spell.object_id])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(15, self.human_tokens(game, "A"))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_actual_stack_copy_of_a_kess_graveyard_cast_creates_only_five(self):
        game = self.session(61415002)
        source = self.add(game.engine, "Kess, Dissident Mage")
        spell = self.add(game.engine, "Increasing Devotion", zone="graveyard")
        copy_spell = self.add(game.engine, "Twincast", seat="B", zone="hand")
        for card in (source, spell, copy_spell):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "W": 2})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        original = self.cast_from_graveyard(game, spell, flashback=False)
        self.cast_for(game, "B", copy_spell, [original])
        self.resolve_top(game)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((0, 5), (self.human_tokens(game, "A"), self.human_tokens(game, "B")))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((10, 5), (self.human_tokens(game, "A"), self.human_tokens(game, "B")))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_actual_ambition_searches_for_one_or_two_privately_and_shuffles_once(self):
        for flashback in (False, True):
            with self.subTest(flashback=flashback):
                game = self.session(61415003 + flashback)
                spell = self.add(game.engine, "Increasing Ambition", zone="graveyard" if flashback else "hand")
                cards = [self.add(game.engine, "Grizzly Bears", zone="library", ref=f"ambition-private-{i}")
                         for i in range(3)]
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 7 if flashback else 4, "B": 1})
                self.checkpoint(game)
                if flashback:
                    self.cast_from_graveyard(game, spell)
                else:
                    self.cast_for(game, "A", spell)
                pending = self.resolve(game)
                self.assertEqual(("semantic.search", ["A"]), (pending.kind, pending.actors))
                schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
                count = 2 if flashback else 1
                self.assertEqual((count, count, False),
                                 (schema["minimum"], schema["maximum"], schema["rules_may_fail_to_find"]))
                self.assertTrue({card.ref for card in cards} <= set(schema["legal_refs"]))
                for card in cards:
                    self.assertNotIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
                before = authoritative_state_hash(game.state)
                picks = [card.ref for card in cards[:count]]
                for actor, refs in (("B", picks), ("A", picks[:-1]), ("A", [card.ref for card in cards])):
                    result = game.act("pilot:" + actor, {"action_id": "choose", "search_cards": refs})
                    self.assertFalse(result.ok, result.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                shuffles = game.state.players["A"].stats.get("shuffle_count", 0)
                result = game.act("pilot:A", {"action_id": "choose", "search_cards": picks})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(shuffles + 1, game.state.players["A"].stats.get("shuffle_count", 0))
                self.assertEqual(["hand"] * count + ["library"] * (3 - count),
                                 [game.state.cards[card.object_id].zone for card in cards])
                self.assertEqual("exile" if flashback else "graveyard", game.state.cards[spell.object_id].zone)
                for card in cards:
                    self.assertNotIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
                self.replay(game, load=True)

    def test_actual_savagery_keeps_the_announced_creature_for_each_cast(self):
        game = self.session(61415005)
        spell = self.add(game.engine, "Increasing Savagery", zone="hand")
        first = self.add(game.engine, "Grizzly Bears", seat="B", ref="savagery-first")
        second = self.add(game.engine, "Grizzly Bears", ref="savagery-second")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 7, "G": 4})
        self.checkpoint(game)
        self.cast_for(game, "A", spell, [first.ref], reserve={"C": 5, "G": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, game.state.cards[first.object_id].counters["+1/+1"])
        self.cast_from_graveyard(game, game.state.cards[spell.object_id], targets=[second.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(5, game.state.cards[first.object_id].counters["+1/+1"])
        self.assertEqual(10, game.state.cards[second.object_id].counters["+1/+1"])
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_actual_savagery_with_a_departed_target_has_neither_result(self):
        game = self.session(61415006)
        spell = self.add(game.engine, "Increasing Savagery", zone="graveyard")
        intended = self.add(game.engine, "Grizzly Bears", seat="B", ref="savagery-departs")
        other = self.add(game.engine, "Grizzly Bears", ref="savagery-not-targeted")
        response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, spell)
        self.assert_closed(game, response)
        self.prepare(game, mana={"C": 5, "G": 2})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_from_graveyard(game, spell, targets=[intended.ref])
        self.cast_for(game, "B", response, [intended.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[intended.object_id].zone)
        for card in (intended, other):
            self.assertFalse(game.state.cards[card.object_id].counters.get("+1/+1"))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)


ORIGIN_GUARD_NAME = "Lantern Shelter"
ORIGIN_GUARD_BODY = (
    "Permanents you control gain indestructible until end of turn. "
    "If this spell was cast from exile, prevent all damage that would be dealt to you this turn."
)


class OriginGuardCompilerTests(unittest.TestCase):
    def test_ordinary_protection_and_exile_only_shield_keep_exact_effect_scope(self):
        from types import SimpleNamespace

        from quorune.cast_origin_replacement import (
            EXILE_CAST_ADDITIVE_PREVENTION_VERSION, validate_cast_origin_replacement, was_cast_from_origin,
        )
        from test_bound_effect_programs import record

        registry = load_default_capability_registry()
        spell = replace(record(ORIGIN_GUARD_BODY + "\nForetell {W}", "Instant"),
                        name=ORIGIN_GUARD_NAME, keywords=("Foretell",))
        options = {"capability_registry": registry, "capability_profile": "commander_review"}
        exact = compile_oracle_card(spell, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        node, = (node for node in exact.faces[0].nodes if node.event == "resolve")
        wrapper, = node.effects
        condition, qualified = validate_cast_origin_replacement(wrapper)
        self.assertEqual("exile", condition.origin)
        self.assertEqual(EXILE_CAST_ADDITIVE_PREVENTION_VERSION, wrapper["schema_version"])
        self.assertEqual(tuple(wrapper["otherwise_effects"]), qualified[:1])
        self.assertEqual("create_damage_prevention_shield", qualified[1]["op"])
        self.assertIn("damage.prevention.persistent_amount", node.capability_dependencies)
        copied = SimpleNamespace(kind="spell_copy", context={"cast_origin": "exile"})
        self.assertFalse(was_cast_from_origin(copied, EXILE_CAST_ADDITIVE_PREVENTION_VERSION))
        for body in (
            ORIGIN_GUARD_BODY.replace("Permanents you control", "All permanents"),
            ORIGIN_GUARD_BODY.replace("would be dealt to you", "would be dealt to your opponents"),
            ORIGIN_GUARD_BODY.replace("was cast from exile", "was copied from exile"),
        ):
            with self.subTest(body=body):
                altered = compile_oracle_card(replace(spell, oracle_text=body + "\nForetell {W}"), **options)
                self.assertNotEqual("exact", altered.status)


class OriginGuardNativeTests(InheritedNativeFixture, unittest.TestCase):
    PING = "Watch Lamp Spark"
    ARTIFACT = "Pewter Decoy"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())

        def row(number, name, type_line, mana, colors, text, keywords=()):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{number:012d}",
                    "name": name, "type_line": type_line, "mana_cost": mana, "cmc": 2 if "{1}" in mana else 1,
                    "colors": list(colors), "color_identity": list(colors), "oracle_text": text,
                    "power": None, "toughness": None, "keywords": list(keywords)}

        additions = [row(99196, ORIGIN_GUARD_NAME, "Instant", "{1}{W}", "W", ORIGIN_GUARD_BODY + "\nForetell {W}", ("Foretell",)),
                     row(99197, cls.PING, "Instant", "{R}", "R", f"{cls.PING} deals 2 damage to target player."),
                     row(99198, cls.ARTIFACT, "Artifact", "{1}", "", "")]
        fixture = directory / "origin-guard.json"
        fixture.write_text(json.dumps({**base, "cards": [*base["cards"][:2], *additions], "rulings": []}), encoding="utf-8")
        database = directory / "origin-guard.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Original exile-sensitive shield", [DeckEntry(commander, 1, "commander"),
                                   DeckEntry("Generic Bound Plains", 30)], [commander])

    def test_current_cast_origin_protects_permanents_and_only_the_qualifying_player(self):
        from test_fixed_zone_cast_lifecycles import advance_fixture_turn

        for foretell in (False, True):
            with self.subTest(foretell=foretell):
                game = self.session(933282 + int(foretell))
                source = self.add(game.engine, ORIGIN_GUARD_NAME, zone="hand")
                body = self.add(game.engine, self.ARTIFACT)
                foreign = self.add(game.engine, self.ARTIFACT, seat="C", ref="unguarded-decoy")
                ping = self.add(game.engine, self.PING, zone="hand", seat="B")
                aside = self.add(game.engine, self.PING, zone="hand", seat="B", ref="guard-other-damage")
                game.state.players["B"].mana_pool["R"] = 2
                self.prepare(game, mana={"C": 3, "W": 1})
                for card in (source, body, ping):
                    self.assert_closed(game, card)
                self.checkpoint(game)
                if foretell:
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    stage, = (row for row in actions if row.get("action") == "stage_cast_lifecycle" and row.get("card") == source.ref)
                    accepted = game.act("pilot:A", {"action_id": stage["id"], "pay": "auto"})
                    self.assertTrue(accepted.ok, accepted.summary)
                    committed = game.state.cards[source.object_id]
                    self.assertEqual(("exile", True), (committed.zone, committed.face_down))
                    self.assertNotIn(ORIGIN_GUARD_NAME, json.dumps(game.packet("pilot:C", full=True)))
                    game = self.replay(game, load=True)
                    advance_fixture_turn(game.engine)
                    self.prepare(game, mana={"W": 1})
                    self.checkpoint(game)
                    accepted = game.act("pilot:A", {"action_id": "cast:" + source.ref, "cost_option": "foretell", "pay": "auto"})
                    self.assertTrue(accepted.ok, accepted.summary)
                else:
                    self.cast(game, "A", source)
                self.assertEqual("exile" if foretell else "hand", game.state.stack[-1].context["cast_origin"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertIn("indestructible", game.engine._combat_keywords(game.state.cards[body.object_id]))
                self.assertNotIn("indestructible", game.engine._combat_keywords(game.state.cards[foreign.object_id]))
                self.cast(game, "B", ping, ["A"])
                self.assertIsNone(self.resolve(game))
                self.cast(game, "B", aside, ["C"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual((40 if foretell else 38, 38), (game.state.players["A"].life, game.state.players["C"].life))
                self.replay(game, load=True)
