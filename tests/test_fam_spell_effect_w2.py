from __future__ import annotations

import json
import unittest

from quorune.compiler.resolution_condition_templates import _conditional_optional_draw_discard_template
from quorune.model import CardInstance
from quorune.oracle_ir import _effect_template, compile_oracle_card
from native_database_fixture import native_database_teardown
from tests.engine_card_fixture_support import assert_matches_pinned_if_available, drain_stack_until_choice, make_card_suite_game, put_named_card, setup_inline_card_suite_cls
from runtime_assertion_support import assert_state_dict_roundtrip_hash


_FIXTURE_CARDS = [
    {
        "oracle_id": "4770ec88-bc7b-457e-8f67-ae46e2cf4caa",
        "name": "Force Away",
        "mana_cost": "{1}{U}",
        "cmc": 2.0,
        "type_line": "Instant",
        "oracle_text": (
            "Return target creature to its owner's hand.\n"
            "Ferocious — If you control a creature with power 4 or greater, "
            "you may draw a card. If you do, discard a card."
        ),
        "power": None,
        "toughness": None,
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": ["Ferocious"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2014-09-26",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "3191c6ca-4d25-4ba3-bfe1-4aeab1295573",
        "name": "Rumbling Baloth",
        "mana_cost": "{2}{G}{G}",
        "cmc": 4.0,
        "type_line": "Creature — Beast",
        "oracle_text": "",
        "power": "4",
        "toughness": "4",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-07-17",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "14c8f55d-d177-4c25-a931-ebeb9e6062a0",
        "name": "Grizzly Bears",
        "mana_cost": "{1}{G}",
        "cmc": 2.0,
        "type_line": "Creature — Bear",
        "oracle_text": "",
        "power": "2",
        "toughness": "2",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1999-04-21",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "cfb756dd-6fe1-430a-8f04-8b10cac62a86",
        "name": "Isamaru, Hound of Konda",
        "mana_cost": "{W}",
        "cmc": 1.0,
        "type_line": "Legendary Creature — Dog",
        "oracle_text": "",
        "power": "2",
        "toughness": "2",
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-03-13",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "bc71ebf6-2056-41f7-be35-b2e5c34afa99",
        "name": "Plains",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land — Plains",
        "oracle_text": "({T}: Add {W}.)",
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": ["W"],
        "layout": "normal",
        "released_at": "2017-06-09",
        "legalities": {"commander": "legal"},
    },
]


class FamilySpellEffectWave2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import json
        import tempfile
        from pathlib import Path
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "fam-se-w2-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "fam-se-w2.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "fam-se-w2",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 99)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute='_tmpdir')

    def _assert_matches_pinned_if_available(self, name: str) -> None:
        assert_matches_pinned_if_available(
            self,
            self.db.lookup(name, fuzzy=False),
            fields=("oracle_id", "mana_cost", "type_line", "oracle_text"),
        )

    def _make_game(self, seed: int, *records):
        return make_card_suite_game(
            self.db,
            self.deck,
            self.registry,
            seed,
            *records,
        )

    def _put_card(self, session, name: str, *, owner: str, zone: str, ref: str) -> CardInstance:
        return put_named_card(session, "famse2", self.db.lookup(name, fuzzy=False), owner=owner, zone=zone, ref=ref)

    def _drain_stack(self, session) -> None:
        drain_stack_until_choice(session)

    def _assert_state_roundtrip(self, session) -> None:
        assert_state_dict_roundtrip_hash(self, session)

    def test_fam_se2_force_away_pinned_exact_and_guards(self) -> None:
        self._assert_matches_pinned_if_available("Force Away")
        ir = compile_oracle_card(
            self.db.lookup("Force Away", fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())

        # Negative guards: malformed condition or non-loot body must return None.
        compiler = lambda body: _effect_template(body, card_name="Force Away", source_is_permanent=False)
        self.assertIsNone(
            _conditional_optional_draw_discard_template(
                "If you control a BogusType, you may draw a card. If you do, discard a card.",
                source_name="Force Away",
                compile_component=compiler,
            )
        )
        self.assertIsNone(
            _conditional_optional_draw_discard_template(
                "If you control a creature with power 4 or greater, you may draw a card. If you do, gain 2 life.",
                source_name="Force Away",
                compile_component=compiler,
            )
        )

    def test_fam_se2_force_away_skips_loot_without_ferocious(self) -> None:
        session = self._make_game(4201, self.db.lookup("Force Away", fuzzy=False))
        engine = session.engine
        self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="own-bear")
        target = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="opp-bear")
        spell = self._put_card(session, "Force Away", owner="A", zone="hand", ref="fa-no")
        hand_before = len(engine.state.players["A"].zones["hand"]) - 1

        engine.state.players["A"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 1}
        engine._cast("A", {"card": spell.ref, "targets": [target.ref]})
        self._drain_stack(session)

        self.assertEqual(engine.state.cards[target.object_id].zone, "hand")
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)
        decision = engine.state.pending_decision
        self.assertTrue(decision is None or decision.kind == "priority")
        self._assert_state_roundtrip(session)

    def test_fam_se2_force_away_ferocious_accept_and_decline_loot_and_replay(self) -> None:
        for accept in (True, False):
            with self.subTest(accept=accept):
                session = self._make_game(4210 + int(accept), self.db.lookup("Force Away", fuzzy=False))
                engine = session.engine
                self._put_card(session, "Rumbling Baloth", owner="A", zone="battlefield", ref="baloth")
                target = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="opp-b")
                spell = self._put_card(session, "Force Away", owner="A", zone="hand", ref="fa-yes")
                hand_after_cast = len(engine.state.players["A"].zones["hand"]) - 1
                gy_before = len(engine.state.players["A"].zones["graveyard"])

                engine.state.players["A"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 1}
                engine._cast("A", {"card": spell.ref, "targets": [target.ref]})
                self._drain_stack(session)

                self.assertEqual(engine.state.cards[target.object_id].zone, "hand")
                decision = engine.state.pending_decision
                self.assertIsNotNone(decision)
                self.assertNotEqual(decision.kind, "priority")
                self.assertIn("A", decision.actors)
                res = session.act("pilot:A", {"action_id": "choose", "choice": "apply" if accept else "decline"})
                self.assertTrue(res.ok, res.summary)

                if accept:
                    discard_decision = engine.state.pending_decision
                    self.assertIsNotNone(discard_decision)
                    self.assertIn("A", discard_decision.actors)
                    card_id = engine.state.players["A"].zones["hand"][0]
                    discard_ref = engine.state.cards[card_id].ref
                    d_res = session.act("pilot:A", {"action_id": "choose", "cards": [discard_ref]})
                    self.assertTrue(d_res.ok, d_res.summary)
                    # Drew 1, discarded 1 -> net hand size unchanged, graveyard gained spell + discarded card.
                    self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_after_cast)
                    self.assertEqual(len(engine.state.players["A"].zones["graveyard"]), gy_before + 2)
                else:
                    self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_after_cast)
                    self.assertEqual(len(engine.state.players["A"].zones["graveyard"]), gy_before + 1)
                self._assert_state_roundtrip(session)


if __name__ == "__main__":
    unittest.main()
