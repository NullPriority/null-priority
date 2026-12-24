from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase
from quorune.compiler.player_maximum_templates import opponent_more_metric_condition
from quorune.compiler.public_state_queries import fixed_public_state_condition
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


_FIXTURE_CARDS = [
    {
        "oracle_id": "5fb8be5a-3666-4680-84e2-341cb269df07",
        "name": "Survival Cache",
        "mana_cost": "{2}{W}",
        "cmc": 3.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "You gain 2 life. Then if you have more life than an opponent, draw a card.\n"
            "Rebound (If you cast this spell from your hand, exile it as it resolves. "
            "At the beginning of your next upkeep, you may cast this card from exile without paying its mana cost.)"
        ),
        "power": None,
        "toughness": None,
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": ["Rebound"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "4dacd89b-5983-4905-9f6c-43aa6a12149d",
        "name": "Feudkiller's Verdict",
        "mana_cost": "{4}{W}{W}",
        "cmc": 6.0,
        "type_line": "Kindred Sorcery — Giant",
        "oracle_text": (
            "You gain 10 life. Then if you have more life than an opponent, "
            "create a 5/5 white Giant Warrior creature token."
        ),
        "power": None,
        "toughness": None,
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "3dcbbbeb-4efe-4363-bfb4-b7d7f803bafa",
        "name": "Glorious Enforcer",
        "mana_cost": "{5}{W}{W}",
        "cmc": 7.0,
        "type_line": "Creature — Angel",
        "oracle_text": (
            "Flying, lifelink\n"
            "At the beginning of each combat, if you have more life than an opponent, "
            "this creature gains double strike until end of turn."
        ),
        "power": "5",
        "toughness": "5",
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": ["Flying", "Lifelink"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "64f4f0ed-e924-459e-86a4-8202fae6ef3e",
        "name": "Timely Reinforcements",
        "mana_cost": "{2}{W}",
        "cmc": 3.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "If you have less life than an opponent, you gain 6 life. "
            "If you control fewer creatures than an opponent, create three 1/1 white Soldier creature tokens."
        ),
        "power": None,
        "toughness": None,
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-01-01",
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
        "released_at": "2020-01-01",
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
        "oracle_id": "8e454736-50e5-4ec4-9e77-d0e9c210f438",
        "name": "Forest",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land — Forest",
        "oracle_text": "({T}: Add {G}.)",
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": ["G"],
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


class FamilySpellEffectWave4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "fam_se4_cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "fam_se4.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "fam-se-w4",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 99),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute='_tmpdir')

    def _assert_matches_pinned_if_available(self, name: str) -> None:
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if not pinned or not Path(pinned).exists():
            return
        with CardDatabase(Path(pinned)) as real_db:
            real = real_db.lookup(name, fuzzy=False)
            local = self.db.lookup(name, fuzzy=False)
            self.assertEqual(real.oracle_id, local.oracle_id)
            self.assertEqual(real.mana_cost, local.mana_cost)
            self.assertEqual(real.type_line, local.type_line)
            self.assertEqual(real.oracle_text, local.oracle_text)

    def _make_game(self, seed: int, *card_names: str):
        session = make_session(self.db, self.deck, self.deck, seed=seed, players=4)
        keep_all(session)
        records = [self.db.lookup(name, fuzzy=False) for name in card_names]
        register_generated_programs(
            self.db,
            session.engine.semantics,
            records,
            trust_level="trusted",
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        engine = session.engine
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.active_player = "A"
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        return session

    def _put_card(self, session, name: str, *, owner: str, zone: str, ref: str) -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        engine = session.engine
        oid = f"famse4-{ref}"
        card = CardInstance(
            object_id=oid,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=owner,
            zone=zone,
            ref=ref,
        )
        engine.state.cards[oid] = card
        engine.state.players[owner].zones[zone].append(oid)
        if zone == "battlefield":
            engine._reset_zone_change(card, "battlefield")
        return card

    def _drain_stack(self, session) -> None:
        engine = session.engine
        for _ in range(40):
            if not engine.state.stack:
                return
            decision = engine.state.pending_decision
            if decision is not None and decision.kind != "priority":
                return
            if not session.pending_principals():
                engine._issue_priority(engine.state.priority_player or engine.state.active_player)
            pass_current(session)

    def _assert_state_roundtrip(self, session) -> None:
        before_hash = authoritative_state_hash(session.engine.state)
        restored = GameState.from_dict(session.engine.state.to_dict())
        self.assertEqual(before_hash, authoritative_state_hash(restored))

    def test_fam_se4_life_comparison_cards_pinned_exact_and_guards(self) -> None:
        for name in (
            "Survival Cache",
            "Feudkiller's Verdict",
            "Glorious Enforcer",
            "Timely Reinforcements",
        ):
            with self.subTest(card=name):
                self._assert_matches_pinned_if_available(name)
                ir = compile_oracle_card(
                    self.db.lookup(name, fuzzy=False),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact", ir.material_residuals)
                self.assertEqual(ir.material_residuals, ())

        # Negative guards: unsupported scopes must NOT match.
        for bad in (
            "you have more life than each opponent",
            "you have more life than a player",
            "you have less life than each opponent",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(fixed_public_state_condition(bad, source_name="Survival Cache"))
                self.assertIsNone(opponent_more_metric_condition(bad))

    def test_fam_se4_survival_cache_checks_life_after_gain_and_replays(self) -> None:
        cases = (
            ("tie_becomes_ahead", 4401, 40, (40, 40, 40), 42, 1),
            ("still_behind_all", 4402, 30, (40, 40, 40), 32, 0),
            ("ahead_of_one_opponent_only", 4403, 35, (34, 40, 40), 37, 1),
        )
        for label, seed, a_life, opp_lives, expected_life, expected_draw in cases:
            with self.subTest(case=label):
                session = self._make_game(seed, "Survival Cache")
                engine = session.engine
                engine.state.players["A"].life = a_life
                for seat, life in zip(("B", "C", "D"), opp_lives):
                    engine.state.players[seat].life = life
                spell = self._put_card(session, "Survival Cache", owner="A", zone="hand", ref=f"sc-{label}")
                hand_before = len(engine.state.players["A"].zones["hand"]) - 1

                engine.state.players["A"].mana_pool = {"W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 2}
                engine._cast("A", {"card": spell.ref})
                self._drain_stack(session)

                self.assertEqual(engine.state.players["A"].life, expected_life)
                self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + expected_draw)
                self.assertEqual(engine.state.cards[spell.object_id].zone, "exile")
                self._assert_state_roundtrip(session)

    def test_fam_se4_feudkillers_verdict_creates_giant_only_when_ahead(self) -> None:
        for label, seed, a_life, expected_life, expected_tokens in (
            ("behind", 4411, 25, 35, 0),
            ("becomes_ahead", 4412, 31, 41, 1),
        ):
            with self.subTest(case=label):
                session = self._make_game(seed, "Feudkiller's Verdict")
                engine = session.engine
                engine.state.players["A"].life = a_life
                for seat in ("B", "C", "D"):
                    engine.state.players[seat].life = 40
                spell = self._put_card(session, "Feudkiller's Verdict", owner="A", zone="hand", ref=f"fv-{label}")
                bf_before = len(engine.state.players["A"].zones["battlefield"])

                engine.state.players["A"].mana_pool = {"W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 4}
                engine._cast("A", {"card": spell.ref})
                self._drain_stack(session)

                self.assertEqual(engine.state.players["A"].life, expected_life)
                tokens = [
                    engine.state.cards[oid]
                    for oid in engine.state.players["A"].zones["battlefield"]
                    if engine.state.cards[oid].is_token
                ]
                self.assertEqual(len(engine.state.players["A"].zones["battlefield"]), bf_before + expected_tokens)
                self.assertEqual(len(tokens), expected_tokens)
                if expected_tokens:
                    data = engine._effective_card_data(tokens[0])
                    self.assertEqual((data.get("power"), data.get("toughness")), ("5", "5"))
                self._assert_state_roundtrip(session)

    def test_fam_se4_timely_reinforcements_checks_both_inverse_metrics(self) -> None:
        for label, seed, a_life, b_bears, expected_life, expected_tokens in (
            ("both_behind", 4421, 30, 2, 36, 3),
            ("life_only", 4422, 30, 0, 36, 0),
            ("neither", 4423, 40, 0, 40, 0),
        ):
            with self.subTest(case=label):
                session = self._make_game(seed, "Timely Reinforcements")
                engine = session.engine
                engine.state.players["A"].life = a_life
                for seat in ("B", "C", "D"):
                    engine.state.players[seat].life = 40
                for idx in range(b_bears):
                    self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref=f"bear-{label}-{idx}")
                spell = self._put_card(session, "Timely Reinforcements", owner="A", zone="hand", ref=f"tr-{label}")

                engine.state.players["A"].mana_pool = {"W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 2}
                engine._cast("A", {"card": spell.ref})
                self._drain_stack(session)

                self.assertEqual(engine.state.players["A"].life, expected_life)
                tokens = [
                    engine.state.cards[oid]
                    for oid in engine.state.players["A"].zones["battlefield"]
                    if engine.state.cards[oid].is_token
                ]
                self.assertEqual(len(tokens), expected_tokens)
                self._assert_state_roundtrip(session)

    def test_fam_se4_glorious_enforcer_triggers_only_when_more_life_than_opponent(self) -> None:
        for label, seed, a_life, expect_double_strike in (
            ("tied", 4431, 40, False),
            ("ahead", 4432, 41, True),
        ):
            with self.subTest(case=label):
                session = self._make_game(seed, "Glorious Enforcer")
                engine = session.engine
                engine.state.players["A"].life = a_life
                for seat in ("B", "C", "D"):
                    engine.state.players[seat].life = 40
                angel = self._put_card(session, "Glorious Enforcer", owner="A", zone="battlefield", ref=f"ge-{label}")
                for _ in range(8):
                    if (engine.state.phase, engine.state.step) == ("combat", "beginning_combat"):
                        break
                    engine.state.priority_player = None
                    engine.state.pending_decision = None
                    engine.state.priority_passes.clear()
                    engine._advance_step()
                self.assertEqual((engine.state.phase, engine.state.step), ("combat", "beginning_combat"))
                self._drain_stack(session)

                keywords = {
                    kw.casefold()
                    for kw in (engine._effective_card_data(angel).get("keywords") or ())
                }
                self.assertEqual("double strike" in keywords, expect_double_strike)
                self._assert_state_roundtrip(session)


if __name__ == "__main__":
    unittest.main()
