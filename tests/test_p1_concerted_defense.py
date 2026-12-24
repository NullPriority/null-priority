from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase
from quorune.compiler.counter_templates import targeted_controller_payment_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


_FIXTURE_CARDS = [
    {
        "oracle_id": "77f02ae6-2411-4378-b5e0-cc1cf5964458",
        "name": "Concerted Defense",
        "mana_cost": "{U}",
        "cmc": 1.0,
        "type_line": "Instant",
        "oracle_text": (
            "Counter target noncreature spell unless its controller pays {1} plus an additional {1} "
            "for each creature in your party. "
            "(Your party consists of up to one each of Cleric, Rogue, Warrior, and Wizard.)"
        ),
        "power": None,
        "toughness": None,
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "273b339c-964b-4a18-8eb5-ceb8abcdfd9e",
        "name": "Divination",
        "mana_cost": "{2}{U}",
        "cmc": 3.0,
        "type_line": "Sorcery",
        "oracle_text": "Draw two cards.",
        "power": None,
        "toughness": None,
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "381fa2a9-69fc-4558-a0ac-fb99c6f8d77f",
        "name": "Fugitive Wizard",
        "mana_cost": "{U}",
        "cmc": 1.0,
        "type_line": "Creature — Human Wizard",
        "oracle_text": "",
        "power": "1",
        "toughness": "1",
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "a61ef0cc-1da9-49f9-b0dc-01cf9f6205be",
        "name": "Changeling Outcast",
        "mana_cost": "{B}",
        "cmc": 1.0,
        "type_line": "Creature — Shapeshifter",
        "oracle_text": (
            "Changeling (This card is every creature type.)\n"
            "This creature can't block and can't be blocked."
        ),
        "power": "1",
        "toughness": "1",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": ["Changeling"],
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


class P1ConcertedDefenseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "p1_concerted_defense.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "p1_concerted_defense.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "p1-cd",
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
        engine.state.active_player = "B"
        engine.permissions.invalidate_current()
        engine._grant_priority("B")
        return session

    def _put_card(self, session, name: str, *, owner: str, zone: str, ref: str) -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        engine = session.engine
        oid = f"cd-{ref}"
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

    def _assert_state_roundtrip(self, session) -> None:
        before_hash = authoritative_state_hash(session.engine.state)
        restored = GameState.from_dict(session.engine.state.to_dict())
        self.assertEqual(before_hash, authoritative_state_hash(restored))

    def _run_payment_case(
        self,
        *,
        seed: int,
        a_creatures: tuple[str, ...],
        b_creatures: tuple[str, ...],
        b_mana_after_cast: int,
        expect_countered: bool,
        expected_tax: int,
    ) -> None:
        session = self._make_game(seed, "Concerted Defense", "Divination", "Changeling Outcast")
        engine = session.engine
        for idx, name in enumerate(a_creatures):
            self._put_card(session, name, owner="A", zone="battlefield", ref=f"a-{idx}-{seed}")
        for idx, name in enumerate(b_creatures):
            self._put_card(session, name, owner="B", zone="battlefield", ref=f"b-{idx}-{seed}")
        div = self._put_card(session, "Divination", owner="B", zone="hand", ref=f"div-{seed}")
        cd = self._put_card(session, "Concerted Defense", owner="A", zone="hand", ref=f"cd-{seed}")
        b_hand_before = len(engine.state.players["B"].zones["hand"]) - 1

        engine.state.players["B"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 2 + b_mana_after_cast}
        engine.state.players["A"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0}
        engine._cast("B", {"card": div.ref})
        div_stack_ref = engine.state.stack[-1].ref
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine._cast("A", {"card": cd.ref, "targets": [div_stack_ref]})

        # Pass priority around so Concerted Defense resolves to its payment prompt.
        for _ in range(8):
            dec = engine.state.pending_decision
            if dec is not None and dec.kind != "priority":
                break
            if not session.pending_principals():
                engine._issue_priority(engine.state.priority_player or engine.state.active_player)
            pass_current(session)

        dec = engine.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual(dec.kind, "semantic.choice")
        self.assertEqual(dec.actors, ["B"])
        payload = dec.payload_by_actor["B"]
        self.assertEqual(payload["cost"]["GENERIC"], expected_tax)
        self.assertEqual(payload["payable"], not expect_countered)
        self._assert_state_roundtrip(session)

        # Decline if expecting counter, otherwise pay.
        res = session.act("pilot:B", {"action_id": "choose", "pay": not expect_countered})
        self.assertTrue(res.ok, res.summary)
        for _ in range(16):
            if not engine.state.stack:
                break
            dec = engine.state.pending_decision
            if dec is not None and dec.kind != "priority":
                break
            if not session.pending_principals():
                engine._issue_priority(engine.state.priority_player or engine.state.active_player)
            pass_current(session)

        self.assertEqual(engine.state.cards[div.object_id].zone, "graveyard")
        expected_hand = b_hand_before if expect_countered else b_hand_before + 2
        self.assertEqual(len(engine.state.players["B"].zones["hand"]), expected_hand)
        self._assert_state_roundtrip(session)

    def test_p1_concerted_defense_pinned_exact_and_guards(self) -> None:
        self._assert_matches_pinned_if_available("Concerted Defense")
        ir = compile_oracle_card(
            self.db.lookup("Concerted Defense", fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())

        for bad in (
            "Counter target noncreature spell unless its controller pays {2} plus an additional {1} for each creature in your party.",
            "Counter target noncreature spell unless its controller pays {1} for each creature in your party.",
            "Counter target noncreature spell unless its controller pays {1} plus an additional {1} for each creature in target player's party.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(targeted_controller_payment_template(bad, source_name="Concerted Defense"))

    def test_p1_concerted_defense_party_tax_cr700_8_and_replay(self) -> None:
        # Party 0 (opponent's Wizard must NOT count): tax is {1}.
        with self.subTest(case="party_0_ignores_opponent_wizard"):
            self._run_payment_case(
                seed=5101,
                a_creatures=(),
                b_creatures=("Fugitive Wizard",),
                b_mana_after_cast=1,
                expect_countered=False,
                expected_tax=1,
            )

        # Party 2 (Wizard + Changeling counts as 2, NOT 4): tax is {3}.
        with self.subTest(case="party_2_changeling_counts_once_countered"):
            self._run_payment_case(
                seed=5102,
                a_creatures=("Fugitive Wizard", "Changeling Outcast"),
                b_creatures=(),
                b_mana_after_cast=2,
                expect_countered=True,
                expected_tax=3,
            )

        # Party 2 paid {3}: Divination resolves and draws 2.
        with self.subTest(case="party_2_paid"):
            self._run_payment_case(
                seed=5103,
                a_creatures=("Fugitive Wizard", "Changeling Outcast"),
                b_creatures=(),
                b_mana_after_cast=3,
                expect_countered=False,
                expected_tax=3,
            )


if __name__ == "__main__":
    unittest.main()
