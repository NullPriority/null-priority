import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_fixed_impulse_access as base
from quorune.impulse_access_model import GRAVEYARD_PRICE_CAPABILITY
from quorune.native_rules import native


class ConditionalImpulseTests(unittest.TestCase):
    session = base.FixedImpulseAccessRuntimeTests.session
    register = base.FixedImpulseAccessRuntimeTests.register
    add_card = base.FixedImpulseAccessRuntimeTests.add_card
    clear_library = staticmethod(base.FixedImpulseAccessRuntimeTests.clear_library)
    issue_main_priority = staticmethod(base.FixedImpulseAccessRuntimeTests.issue_main_priority)

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        db = Path(cls.tmp.name) / "conditional.sqlite3"
        fixture = Path(cls.tmp.name) / "conditional.json"
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [{
            "oracle_id": "915aa871-4c5e-4799-9a07-d7b855df4e7a", "name": "Ignite the Future",
            "mana_cost": "{3}{R}", "cmc": 4, "type_line": "Sorcery", "layout": "normal",
            "keywords": ["Flashback"], "colors": ["R"], "color_identity": ["R"],
            "released_at": "2019-08-23", "legalities": {"commander": "legal"},
            "oracle_text": ("Exile the top three cards of your library. Until the end of your next turn, "
                            "you may play those cards. If this spell was cast from a graveyard, you may play "
                            "cards this way without paying their mana costs.\nFlashback {7}{R} "
                            "(You may cast this card from your graveyard for its flashback cost. Then exile it.)"),
        }]}), encoding="utf-8")
        base.build_fixture_database([
            base.ROOT / "tests/fixtures/scryfall-exact-lists.json",
            fixture,
        ], db)
        cls.db = base.CardDatabase(db)
        cls.addClassCleanup(cls.db.close)
        cls.capabilities = base.load_default_capability_registry()
        cls.mishra, cls.zimone = base.load_fixture_decks(cls.db)
        cls.record = cls.db.lookup("Ignite the Future")

    def compile(self, registry):
        return base.compile_oracle_card(self.record, capability_registry=registry,
                                        capability_profile="commander_review")

    def test_conditional_impulse_withdrawal_and_mutation(self):
        from quorune.impulse_access_model import graveyard_price_effect
        from quorune.rules import noncombat_damage_impulse as damage
        effect = graveyard_price_effect()
        from quorune.rules.impulse_access_capability_shapes import declared_impulse_access_dependencies
        self.assertEqual(("zone.impulse_access.fixed", GRAVEYARD_PRICE_CAPABILITY),
                         declared_impulse_access_dependencies(effect))
        for mutation in ({"player": "$opponent"}, {"count": 3.0}, {"count": 2},
                         {"duration": "until_end_of_turn"}, {"schema_version": 21.0},
                         {"without_mana_cost": True}):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                declared_impulse_access_dependencies(dict(effect, **mutation))
        self.assertEqual((), damage.noncombat_impulse_child_dependencies(effect))
        with self.assertRaises(ValueError):
            damage.noncombat_impulse_child_dependencies(dict(effect, schema_version=damage.BOUND_DAMAGE_COUNT_VERSION))
        self.assertEqual("exact", self.compile(self.capabilities).status)
        text = self.record.oracle_text.splitlines()[0].casefold()
        self.assertEqual((3, "until_end_of_next_turn"), native.graveyard_price_impulse(text))
        self.assertIsNone(native.graveyard_price_impulse(text.replace("a graveyard", "your hand")))
        with patch("quorune.oracle_ir.fixed_impulse_access_effect_template", return_value=None):
            self.assertNotEqual("exact", self.compile(self.capabilities).status)
        from quorune.rules.capabilities import read_capability_registry_document
        for capability in (GRAVEYARD_PRICE_CAPABILITY, "zone.impulse_access.fixed"):
            data = read_capability_registry_document(base.REGISTRY_PATH)
            row = next(r for r in data["capabilities"] if r["id"] == capability)
            row.update(status="blocked", blockers=["withdrawn"])
            self.assertNotEqual("exact", self.compile(base.CapabilityRegistry(data)).status)

    def test_conditional_impulse_origin_rollback_replay(self):
        for zone in ("hand", "graveyard"):
            with self.subTest(zone=zone):
                game = self.session(365211073)
                engine = game.engine
                self.register(engine, self.record.name)
                self.clear_library(engine, "A")
                cards = [self.add_card(engine, name=name, seat="A", zone="library", ref=f"price-{i}")
                         for i, name in enumerate(("Panharmonicon", "Island", "Island"))]
                source = self.add_card(engine, name=self.record.name, seat="A", zone=zone, ref="price-source")
                engine.state.players["A"].mana_pool.update(C=12, R=1)
                self.issue_main_priority(engine)
                game.initial_checkpoint = base.checkpoint_envelope(engine.state)
                game.commands.clear()
                game.decisions.clear()
                flashback = zone == "graveyard"
                params = {"cost_option": "flashback"} if flashback else {}
                result = game.act("pilot:A", {"action_id": f"cast:{source.ref}", "pay": "auto", **params})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(zone, engine.state.stack[-1].context["cast_origin"])
                while engine.state.stack:
                    base.pass_current(game)
                self.assertEqual("exile" if flashback else "graveyard", source.zone)
                for card in cards:
                    self.assertEqual("exile", card.zone)
                    grant = engine._temporary_play_permission("A", card)
                    self.assertIs(grant["without_mana_cost"], flashback)
                    self.assertIsNone(engine._temporary_play_permission("B", card))
                    self.assertFalse(base.temporary_play_permission_is_current(
                        engine.state, "A", card, dict(grant, conditional_impulse_incarnation="stale")))
                    snapshot = base.StateProjector(self.db, engine.state)._snapshot("pilot:B")
                    self.assertNotIn(card.object_id, json.dumps(snapshot))
                    self.assertIn(card.ref, json.dumps(snapshot))
                action = {"action_id": f"cast:{cards[0].ref}", "pay": "auto"}
                before = base.authoritative_state_hash(engine.state)
                bad = game.act("pilot:A", {**action, "cost_option": "flashback" if flashback else "without_mana_cost"})
                self.assertFalse(bad.ok)
                self.assertEqual(before, base.authoritative_state_hash(engine.state))
                mana = dict(engine.state.players["A"].mana_pool)
                if flashback:
                    action["cost_option"] = "without_mana_cost"
                result = game.act("pilot:A", action)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(flashback, mana == engine.state.players["A"].mana_pool)
                with tempfile.TemporaryDirectory() as temporary:
                    path = Path(temporary) / "price"
                    game.save(path)
                    replay = base.replay_record(path, self.db, verify=True)
                    self.assertTrue(replay["ok"], replay)
                    self.assertEqual(base.authoritative_state_hash(engine.state), replay["final_state_hash"])
