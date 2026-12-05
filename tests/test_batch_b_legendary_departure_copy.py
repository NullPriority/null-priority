"""Original prior-battlefield legendary copy coverage for functional-01 enrollment."""

import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.linked_death_token_copy import OTHER_LEGENDARY_DEATH_COPY_CAPABILITY
from scripts.build_test_database import build_fixture_database


class LegendaryDepartureCopyWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        path = folder / "workshop.json"
        shared = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1,
                  "type_line": "Legendary Creature — Gnome", "power": "4", "toughness": "5",
                  "oracle_text": ""}
        originals = [
            {"oracle_id": "00000000-0000-4000-8000-000000902137", "name": "Toven the Glasswright",
             "oracle_text": "Whenever another legendary creature you control dies, create a token that's a copy of that creature, except it isn't legendary and it's a 2/4 blue Illusion in addition to its other colors and types."},
            {"oracle_id": "00000000-0000-4000-8000-000000903137", "name": "Marin the Beacon Tender",
             "colors": ["R"], "color_identity": ["R"], "mana_cost": "{R}",
             "type_line": "Legendary Creature — Scout", "oracle_text": "Vigilance"},
            {"oracle_id": "00000000-0000-4000-8000-000000904137", "name": "Workshop Dismantling",
             "type_line": "Sorcery", "power": None, "toughness": None,
             "oracle_text": "Destroy all creatures."},
        ]
        path.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                    "cards": [{**shared, **row} for row in originals]}), encoding="utf-8")
        database = folder / "workshop.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", path], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Glasswright Workbench", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _scene(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Toven the Glasswright")
        model = self.add(game.engine, "Marin the Beacon Tender", seat="B", ref="BORROWED")
        foreign = self.add(game.engine, "Marin the Beacon Tender", seat="C", ref="FOREIGN")
        spells = self.add(game.engine, "Workshop Dismantling", zone="hand")
        self.prepare(game, mana={"C": 1})
        game.engine.change_control(model.object_id, "A", reason="Prior controller differs from owner")
        model.tapped = True
        model.counters["+1/+1"] = 2
        token_name = "Enduring Tile"
        token_ref, = game.engine.create_token("A", name=token_name, characteristics={
            "type_line": "Legendary Token Creature — Golem",
            "power": "3", "toughness": "3", "colors": ["G"],
        }, reason="Fixture's legendary token")
        token = next(card for card in game.state.cards.values() if card.ref == token_ref)
        game.engine.create_token("A", name="Ordinary Tile", characteristics={
            "type_line": "Token Creature — Golem", "power": "1", "toughness": "1", "colors": [],
        }, reason="Fixture's nonlegendary exclusion")
        for card in (source, model, foreign, spells):
            self.assert_closed(game, card)
        self.checkpoint(game)
        return game, source, model, token, spells

    def _resolve_departures(self, game):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual("trigger.order", decision.kind)
        self.assertEqual(["A"], decision.actors)
        triggers = [row["id"] for row in decision.payload_by_actor["A"]["triggers"]]
        result = game.act("pilot:A", {"action_id": "order", "triggers": triggers})
        self.assertTrue(result.ok, result.summary)

    def _new_models(self, game, observed):
        return {card.printed_name: card for key, card in game.state.cards.items()
                if key not in observed and card.is_token and card.zone == "battlefield"}

    def test_other_controlled_legendary_card_and_token_survive_as_copiable_results_and_replay(self):
        game, source, model, token, spell = self._scene(902137)
        seen = set(game.state.cards)
        self.cast(game, "A", spell, [])
        self._resolve_departures(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        pending = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(2, len(pending))
        for item in pending:
            occurrence = item.context.get("event_context", item.context)
            self.assertIn("copiable_snapshot", occurrence)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self.resolve(game))
        copies = self._new_models(game, seen)
        self.assertEqual({model.printed_name, token.printed_name}, set(copies))
        for original, original_color in ((model, "R"), (token, "G")):
            copy = copies[original.printed_name]
            values = game.engine._copyable_characteristics(copy)
            self.assertEqual({"U", original_color}, set(values["colors"]))
            types, subtypes, supertypes = game.engine._type_parts(values["type_line"])
            self.assertIn("creature", types)
            self.assertIn("illusion", subtypes)
            self.assertNotIn("legendary", supertypes)
            self.assertEqual((2, 4), tuple(game.engine._numeric_stat(copy.object_id, field)
                                           for field in ("power", "toughness")))
            self.assertEqual("A", copy.controller)
            self.assertFalse(copy.tapped)
            self.assertFalse(copy.counters)
        self.replay(game, load=True)

    def test_malformed_or_missing_exact_event_scope_is_rejected(self):
        game, source, _, _, _ = self._scene(903137)
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertIn(OTHER_LEGENDARY_DEATH_COPY_CAPABILITY, program.capability_dependencies)
        variants = (
            replace(program, event="creature.enter"),
            replace(program, event_condition={"field": "controller", "op": "eq", "value": "$source.controller"}),
            replace(program, effects=({**program.effects[0], "controller": "$event.owner"},)),
        )
        for variant in variants:
            with self.subTest(variant=variant.event):
                result = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(result["strict"], result)

    def test_removing_sealed_copy_observation_denies_original_resolution(self):
        game, source, _, _, spell = self._scene(904137)
        self.cast(game, "A", spell, [])
        self._resolve_departures(game)
        trigger = game.state.stack[-1]
        self.assertEqual(source.object_id, trigger.source_object_id)
        original = game.engine.semantics.get(trigger.semantic_key)
        effect, = original.effects
        from quorune.rules.linked_death_token_copy import other_legendary_death_copy_reference
        from quorune.token_copy_recipes import TokenCopyRecipeError, TokenCopyRecipeSpec

        recipe = TokenCopyRecipeSpec.from_dict(effect["copy_spec"])
        trigger.context["currently_resolving"] = True
        self.assertEqual("battlefield", other_legendary_death_copy_reference(game.engine, trigger, recipe)["zone"])
        key = "event_context" if "event_context" in trigger.context else None
        observed = trigger.context[key] if key is not None else trigger.context
        changed = {name: value for name, value in observed.items() if name != "copiable_snapshot"}
        if key is not None:
            changed = {**trigger.context, key: changed}
        with patch.object(trigger, "context", changed):
            with self.assertRaisesRegex(TokenCopyRecipeError, "sealed|prior"):
                other_legendary_death_copy_reference(game.engine, trigger, recipe)
