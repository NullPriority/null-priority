from __future__ import annotations

import json
import unittest

from common import pass_current
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.tap_state_capability_shapes import targeted_tap_state_node_capabilities
from native_database_fixture import native_database_teardown
from tests.engine_card_fixture_support import assert_matches_pinned_if_available, make_card_suite_game, put_named_card, setup_inline_card_suite_cls
from runtime_assertion_support import assert_state_dict_roundtrip_hash


_FIXTURE_CARDS = [
    {
        "oracle_id": "106ae855-574b-411d-8689-cbb9eeb4f602",
        "name": "Energy Tap",
        "mana_cost": "{U}",
        "cmc": 1.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "Tap target untapped creature you control. "
            "If you do, add an amount of {C} equal to that creature's mana value."
        ),
        "power": None,
        "toughness": None,
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": [],
        "produced_mana": ["C"],
        "layout": "normal",
        "released_at": "1994-06-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "711eea87-0fa3-46e0-a42b-fa5a86455f04",
        "name": "Shivan Dragon",
        "mana_cost": "{4}{R}{R}",
        "cmc": 6.0,
        "type_line": "Creature — Dragon",
        "oracle_text": "Flying\n{R}: This creature gets +1/+0 until end of turn.",
        "power": "5",
        "toughness": "5",
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": ["Flying"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2022-04-29",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "a3a98bc9-caa0-49b7-951c-fe4e4f54e4ba",
        "name": "Ornithopter",
        "mana_cost": "{0}",
        "cmc": 0.0,
        "type_line": "Artifact Creature — Thopter",
        "oracle_text": "Flying",
        "power": "0",
        "toughness": "2",
        "colors": [],
        "color_identity": [],
        "keywords": ["Flying"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2022-04-29",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "2c88c4b8-5e2a-4989-9a04-b785f30062e2",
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
        "released_at": "2020-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "f456f20b-f8b6-4d58-9214-ef6640d5c036",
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
        "released_at": "2020-01-01",
        "legalities": {"commander": "legal"},
    },
]


class P1EnergyTapTests(unittest.TestCase):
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
        fixture_path = root / "p1_energy_tap.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "p1_energy_tap.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "p1-et",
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
        return put_named_card(session, "et", self.db.lookup(name, fuzzy=False), owner=owner, zone=zone, ref=ref)

    def _drain_stack(self, session) -> None:
        engine = session.engine
        for _ in range(40):
            if not engine.state.stack:
                return
            dec = engine.state.pending_decision
            if dec is not None and dec.kind != "priority":
                return
            if not session.pending_principals():
                engine._issue_priority(engine.state.priority_player or engine.state.active_player)
            pass_current(session)

    def _assert_state_roundtrip(self, session) -> None:
        assert_state_dict_roundtrip_hash(self, session)

    def test_p1_energy_tap_pinned_exact_and_guards(self) -> None:
        self._assert_matches_pinned_if_available("Energy Tap")
        ir = compile_oracle_card(
            self.db.lookup("Energy Tap", fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())

        valid_target = {
            "zones": ["battlefield"], "categories": ["permanent"], "count": 1,
            "types_any": ["creature"], "controller_relation": "you",
            "state_predicate": {
                "entered_this_turn": False, "tapped": False,
                "counter_name": None, "minimum_counter_count": None,
            },
        }
        valid_effect = {"op": "tap", "card": "$target.0", "if_tapped_add_colorless_mana_value": 1}
        self.assertTrue(
            targeted_tap_state_node_capabilities(
                effects=(valid_effect,),
                target_schema=valid_target,
                mechanic_ids=("tap-and-untap", "cr-115-targets"),
            )
        )
        for bad_effect in (
            {**valid_effect, "if_tapped_add_colorless_mana_value": True},
            {**valid_effect, "if_tapped_add_colorless_mana_value": 2},
            {**valid_effect, "extra": 1},
        ):
            with self.subTest(bad_effect=bad_effect):
                self.assertEqual(
                    targeted_tap_state_node_capabilities(
                        effects=(bad_effect,),
                        target_schema=valid_target,
                        mechanic_ids=("tap-and-untap", "cr-115-targets"),
                    ),
                    (),
                )
        self.assertEqual(
            targeted_tap_state_node_capabilities(
                effects=(valid_effect,),
                target_schema={**valid_target, "controller_relation": "opponent"},
                mechanic_ids=("tap-and-untap", "cr-115-targets"),
            ),
            (),
        )

    def test_p1_energy_tap_adds_colorless_mv_and_respects_if_you_do_and_replay(self) -> None:
        # Case 1: Shivan Dragon (MV 6) -> taps Dragon and adds {C}x6.
        with self.subTest(case="dragon_mv_6"):
            session = self._make_game(5501, self.db.lookup("Energy Tap", fuzzy=False))
            engine = session.engine
            dragon = self._put_card(session, "Shivan Dragon", owner="A", zone="battlefield", ref="dragon-6")
            b_dragon = self._put_card(session, "Shivan Dragon", owner="B", zone="battlefield", ref="b-dragon")
            spell = self._put_card(session, "Energy Tap", owner="A", zone="hand", ref="et-6")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0}

            # Cannot target opponent's creature.
            with self.assertRaises(GameRuleError):
                engine._cast("A", {"card": spell.ref, "targets": [b_dragon.ref]})

            engine._cast("A", {"card": spell.ref, "targets": [dragon.ref]})
            self._assert_state_roundtrip(session)
            self._drain_stack(session)

            self.assertTrue(dragon.tapped)
            self.assertEqual(engine.state.players["A"].mana_pool.get("C", 0), 6)
            self._assert_state_roundtrip(session)

        # Case 2: Ornithopter (MV 0) -> taps Ornithopter and adds 0 mana.
        with self.subTest(case="ornithopter_mv_0"):
            session = self._make_game(5502, self.db.lookup("Energy Tap", fuzzy=False))
            engine = session.engine
            thopter = self._put_card(session, "Ornithopter", owner="A", zone="battlefield", ref="thopter-0")
            spell = self._put_card(session, "Energy Tap", owner="A", zone="hand", ref="et-0")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0}

            engine._cast("A", {"card": spell.ref, "targets": [thopter.ref]})
            self._drain_stack(session)
            self.assertTrue(thopter.tapped)
            self.assertEqual(engine.state.players["A"].mana_pool.get("C", 0), 0)
            self._assert_state_roundtrip(session)

        # Case 3: Target becomes tapped before resolution -> fizzles and adds 0 mana!
        with self.subTest(case="tapped_before_resolution_adds_zero"):
            session = self._make_game(5503, self.db.lookup("Energy Tap", fuzzy=False))
            engine = session.engine
            dragon = self._put_card(session, "Shivan Dragon", owner="A", zone="battlefield", ref="dragon-tap")
            spell = self._put_card(session, "Energy Tap", owner="A", zone="hand", ref="et-tap")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0}

            engine._cast("A", {"card": spell.ref, "targets": [dragon.ref]})
            dragon.tapped = True
            self._drain_stack(session)
            self.assertEqual(engine.state.players["A"].mana_pool.get("C", 0), 0)
            self._assert_state_roundtrip(session)

        # Case 4: Already-tapped creature cannot be targeted at cast time.
        with self.subTest(case="already_tapped_untargetable"):
            session = self._make_game(5504, self.db.lookup("Energy Tap", fuzzy=False))
            engine = session.engine
            dragon = self._put_card(session, "Shivan Dragon", owner="A", zone="battlefield", ref="dragon-bad")
            dragon.tapped = True
            spell = self._put_card(session, "Energy Tap", owner="A", zone="hand", ref="et-bad")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0}
            with self.assertRaises(GameRuleError):
                engine._cast("A", {"card": spell.ref, "targets": [dragon.ref]})


if __name__ == "__main__":
    unittest.main()
