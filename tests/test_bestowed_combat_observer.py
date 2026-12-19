from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class BestowedCombatObserverTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "bestowed-combat-observer.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/bestowed-combat-observer-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Bestowed combat observer", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_self_or_attached_scope_requires_the_original_relation(self):
        for name in ("Thassa's Emissary", "Spiteful Returned"):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                observer, = (node for node in ir.faces[0].nodes if node.kind == "triggered_ability")
                self.assertIn("attachment.reference.current_or_lki", observer.capability_dependencies)
                changed = replace(record, oracle_text=record.oracle_text.replace("or enchanted creature", "or another creature"))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def scene(self, name, seed, bestowed):
        game = self.session(seed)
        source = self.add(game.engine, name, zone="hand" if bestowed else "battlefield")
        bearer = self.add(game.engine, "Grizzly Bears", ref="bearer")
        other = self.add(game.engine, "Grizzly Bears", ref="unrelated")
        for card in (source, bearer, other):
            card.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game, mana={"U": 1, "B": 1, "C": 6})
        self.checkpoint(game)
        if bestowed:
            action = self.action(game, "A", source)
            cast = game.act("pilot:A", {"action_id": action["id"], "cost_option": "bestow",
                                        "targets": [bearer.ref], "pay": "auto"})
            self.assertTrue(cast.ok, cast.summary)
            self.resolve_top(game)
            self.assertEqual(bearer.object_id, game.state.cards[source.object_id].attached_to)
        return game, source, bearer if bestowed else source, other

    def test_combat_hit_draws_for_the_aura_or_creature_controller_only_once(self):
        for bestowed in (False, True):
            with self.subTest(bestowed=bestowed):
                game, source, attacker, other = self.scene("Thassa's Emissary", 818415 + int(bestowed), bestowed)
                before = len(game.state.players["A"].draw_history)
                self.attack(game, [(attacker, "B"), (other, "C")])
                self.assertEqual(0, self.trigger_count(game, source))
                self.until(game, lambda current: self.trigger_count(current, source) > 0)
                trigger, = (item for item in game.state.stack if item.source_object_id == source.object_id)
                self.assertEqual(attacker.ref, trigger.context["source"])
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(before + 1, len(game.state.players["A"].draw_history))
                self.replay(game, load=True)

    def test_attack_loss_precedes_combat_damage_and_uses_only_the_matching_defender(self):
        for bestowed in (False, True):
            with self.subTest(bestowed=bestowed):
                game, source, attacker, other = self.scene("Spiteful Returned", 818425 + int(bestowed), bestowed)
                before = {seat: game.state.players[seat].life for seat in "ABCD"}
                self.attack(game, [(attacker, "B"), (other, "C")])
                self.assertEqual(1, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.resolve_top(game)
                before["B"] -= 2
                self.assertEqual(before, {seat: game.state.players[seat].life for seat in "ABCD"})
                self.replay(game, load=True)

    def test_heliods_emissary_self_or_enchanted_attack_tap_and_replay(self):
        import json
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.semantics import SemanticRegistry

        fixture_cards = [
            {
                "oracle_id": "182c9af9-d867-4848-ab36-ac7b1914f41a",
                "name": "Heliod's Emissary",
                "mana_cost": "{3}{W}", "cmc": 4.0,
                "type_line": "Enchantment Creature — Elk",
                "oracle_text": (
                    "Bestow {6}{W} (If you cast this card for its bestow cost, it's an Aura spell with enchant creature. "
                    "It becomes a creature again if it's not attached.)\n"
                    "Whenever this creature or enchanted creature attacks, tap target creature an opponent controls.\n"
                    "Enchanted creature gets +3/+3."
                ),
                "power": "3", "toughness": "3", "loyalty": None, "defense": None,
                "colors": ["W"], "color_identity": ["W"], "keywords": ["Bestow"],
                "produced_mana": [], "layout": "normal", "legalities": {"commander": "legal"},
                "released_at": "2013-09-27",
            },
        ]
        with TemporaryDirectory() as tmp:
            fixture = Path(tmp) / "heliods_emissary.json"
            fixture.write_text(json.dumps({
                "schema_version": 1, "source": "Pinned Heliod's Emissary witness", "cards": fixture_cards,
            }), encoding="utf-8")
            db_path = Path(tmp) / "heliods_emissary.sqlite3"
            build_fixture_database([
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
                ROOT / "tests/fixtures/bestowed-combat-observer-cards.json",
                fixture,
            ], db_path)
            db = CardDatabase(db_path)
            try:
                rec = db.lookup("Heliod's Emissary", fuzzy=False)
                options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(rec, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                prog = compile_best_available_card_program(db, rec, semantic_registry=SemanticRegistry(), **options)
                bound = bind_card_program_runtime(prog, capability_registry=self.registry, profile="commander_review")
                self.assertTrue(bound["strict_capability_ready"], bound)
                self.assertEqual("capability_closed", bound["trust_basis"])
                # Negative: broadening "or enchanted creature" fails closed.
                bad = replace(rec, oracle_text=rec.oracle_text.replace("or enchanted creature", "or another creature"))
                self.assertNotEqual("exact", compile_oracle_card(bad, **options).status)

                saved = self.db
                try:
                    self.db = db
                    for bestowed in (False, True):
                        with self.subTest(bestowed=bestowed):
                            game = self.session(818435 + int(bestowed))
                            source = self.add(game.engine, "Heliod's Emissary", zone="hand" if bestowed else "battlefield")
                            bearer = self.add(game.engine, "Grizzly Bears", ref="bearer")
                            opp_target = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-target")
                            for card in (source, bearer, opp_target):
                                card.acquired_control_turn_count = -1
                            self.assert_closed(game, source)
                            self.prepare(game, mana={"W": 1, "C": 6})
                            self.checkpoint(game)
                            if bestowed:
                                action = self.action(game, "A", source)
                                cast = game.act("pilot:A", {"action_id": action["id"], "cost_option": "bestow",
                                                            "targets": [bearer.ref], "pay": "auto"})
                                self.assertTrue(cast.ok, cast.summary)
                                self.resolve_top(game)
                                self.assertEqual(bearer.object_id, game.state.cards[source.object_id].attached_to)
                            attacker = bearer if bestowed else source
                            self.attack(game, [(attacker, "B")])
                            self.assertEqual(1, self.trigger_count(game, source))
                            pending = game.state.pending_decision
                            self.assertIsNotNone(pending)
                            self.assertEqual("semantic.target", pending.kind)
                            game = self.replay(game, load=True)
                            choose = game.act("pilot:A", {"action_id": "choose", "targets": [opp_target.ref]})
                            self.assertTrue(choose.ok, choose.summary)
                            self.resolve_top(game)
                            self.assertTrue(game.state.cards[opp_target.object_id].tapped)
                            self.replay(game, load=True)
                finally:
                    self.db = saved
            finally:
                db.close()
