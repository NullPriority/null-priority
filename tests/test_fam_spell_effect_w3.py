from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase
from quorune.compiler.resolution_condition_templates import resolution_condition_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import _effect_template, compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


_FIXTURE_CARDS = [
    {
        "oracle_id": "3ceac6ce-acde-42ab-b79d-ff153074d2d8",
        "name": "The Spot's Portal",
        "mana_cost": "{2}{B}",
        "cmc": 3.0,
        "type_line": "Instant",
        "oracle_text": (
            "Put target creature on the bottom of its owner's library. "
            "You lose 2 life unless you control a Villain."
        ),
        "power": None,
        "toughness": None,
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2025-09-23",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "38176df1-77f3-4cc9-b7b3-d576c71af14e",
        "name": "Robot Villain",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Token Artifact Creature — Robot Villain",
        "oracle_text": "",
        "power": "2",
        "toughness": "2",
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "produced_mana": [],
        "layout": "token",
        "released_at": "2026-06-26",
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


class FamilySpellEffectWave3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "fam-se-w3-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "fam-se-w3.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "fam-se-w3",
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
        oid = f"famse3-{ref}"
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

    def test_fam_se3_spots_portal_pinned_exact_and_guards(self) -> None:
        self._assert_matches_pinned_if_available("The Spot's Portal")
        ir = compile_oracle_card(
            self.db.lookup("The Spot's Portal", fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())

        # Negative guards: invalid subtype and "another" exclusion must NOT normalize.
        compiler = lambda body: _effect_template(body, card_name="The Spot's Portal", source_is_permanent=False)
        for bad in (
            "You lose 2 life unless you control a BogusType.",
            "You lose 2 life unless you control another Villain.",
            "You lose 2 life unless you control a colorless creature.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(
                    resolution_condition_template(bad, source_name="The Spot's Portal", compile_component=compiler)
                )

    def test_fam_se3_spots_portal_life_loss_depends_on_own_villain_and_replays(self) -> None:
        cases = (
            ("no_villain", 4301, None, -2),
            ("opponent_villain", 4302, "B", -2),
            ("own_villain", 4303, "A", 0),
        )
        for label, seed, villain_seat, expected_delta in cases:
            with self.subTest(case=label):
                session = self._make_game(seed, "The Spot's Portal")
                engine = session.engine
                if villain_seat is not None:
                    self._put_card(session, "Robot Villain", owner=villain_seat, zone="battlefield", ref=f"vil-{label}")
                target = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref=f"tgt-{label}")
                spell = self._put_card(session, "The Spot's Portal", owner="A", zone="hand", ref=f"sp-{label}")
                life_before = engine.state.players["A"].life

                engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 1, "R": 0, "G": 0, "C": 2}
                engine._cast("A", {"card": spell.ref, "targets": [target.ref]})
                self._drain_stack(session)

                # Target creature is on the bottom of owner B's library.
                b_lib = engine.state.players["B"].zones["library"]
                self.assertEqual(engine.state.cards[target.object_id].zone, "library")
                self.assertEqual(b_lib[0], target.object_id)
                self.assertEqual(engine.state.players["A"].life, life_before + expected_delta)
                self._assert_state_roundtrip(session)


if __name__ == "__main__":
    unittest.main()
