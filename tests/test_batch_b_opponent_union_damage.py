"""Original opponent/creature/planeswalker target-domain and loyalty witnesses."""
import scenario_protocol_fixture as scenario
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.damage_capability_shapes import fixed_damage_node_capabilities
from quorune.rules.opponent_damage_target import opponent_damage_target_template
from scripts.build_test_database import build_fixture_database


class OpponentUnionDamageWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "opponent-union-damage.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000905103", "name": "Umbral Guard",
             "type_line": "Creature — Human Soldier", "power": "2", "toughness": "8"},
            {"oracle_id": "00000000-0000-4000-8000-000000906103", "name": "Umbral Marker",
             "type_line": "Artifact"},
            {"oracle_id": "00000000-0000-4000-8000-000000907103", "name": "Opposing Seer",
             "type_line": "Planeswalker — Seer", "loyalty": "9"},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "opponent-union-damage.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/nicol-bolas-god-pharaoh-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Opposing target domains", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_source_parser_consumes_the_whole_typed_target_clause(self):
        text = ("Umbral Strategist deals 7 damage to target opponent, creature an opponent controls, "
                "or planeswalker an opponent controls.")
        compiled = opponent_damage_target_template(text, card_name="Umbral Strategist", source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(7, compiled[1][0]["amount"])
        self.assertEqual("player_or_creature_or_planeswalker", compiled[2]["predicate"])
        self.assertTrue(fixed_damage_node_capabilities(effects=compiled[1], target_schema=compiled[2], mechanic_ids=compiled[3]))
        for changed in ({**compiled[2], "count": True}, {**compiled[2], "controller_relation": "any"},
                        {**compiled[2], "predicate": "damageable"}):
            self.assertFalse(fixed_damage_node_capabilities(effects=compiled[1], target_schema=changed, mechanic_ids=compiled[3]))
        for changed in (text + " Draw a card.", text.replace("opponent controls", "you control"),
                        text.replace("Umbral Strategist", "Another Object")):
            self.assertIsNone(opponent_damage_target_template(changed, card_name="Umbral Strategist", source_is_permanent=True))

    def _scene(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Nicol Bolas, God-Pharaoh")
        own = self.add(game.engine, "Umbral Guard", ref="OWN")
        opposing = self.add(game.engine, "Umbral Guard", seat="B", ref="OPPOSING")
        opposing_walker = self.add(game.engine, "Opposing Seer", seat="C", ref="OPPOSING-WALKER")
        artifact = self.add(game.engine, "Umbral Marker", seat="D", ref="ARTIFACT")
        source.counters["loyalty"] = 7
        opposing_walker.counters["loyalty"] = 9
        scenario.prepare_checkpoint(self, game, source)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith("activate:" + source.ref + ":")
                      and (row.get("cost_summary") or {}).get("loyalty") == -4)
        return game, source, own, opposing, opposing_walker, artifact, action

    def test_target_domain_excludes_self_and_nondamageable_permanents(self):
        game, source, own, opposing, opposing_walker, artifact, action = self._scene(904103)
        legal = set(action["target_schema"]["legal_refs"])
        self.assertTrue({"B", "C", "D", opposing.ref, opposing_walker.ref}.issubset(legal))
        self.assertFalse({"A", own.ref, source.ref, artifact.ref} & legal)
        before = authoritative_state_hash(game.state)
        for ref in ("A", own.ref, source.ref, artifact.ref):
            result = game.act("pilot:A", {"action_id": action["id"], "targets": [ref]})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": action["id"], "targets": ["B"]})
        self.assertTrue(result.ok, result.summary)
        game.engine.move_card(source.object_id, "graveyard", reason="Lose the original planeswalker")
        self.checkpoint(game)
        game = self.replay(game, load=True)
        previous = game.state.players["B"].life
        self.assertIsNone(self.resolve(game))
        self.assertEqual(previous - 7, game.state.players["B"].life)
        self.replay(game, load=True)
