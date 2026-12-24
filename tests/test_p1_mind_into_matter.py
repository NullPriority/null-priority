from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.hand_entry_queries import (
    CAST_X_PERMANENT_HAND_KIND,
    cast_x_permanent_hand_query,
    decode_hand_entry_queries,
    hand_entry_query_capabilities,
)
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


_FIXTURE_CARDS = [
    {
        "oracle_id": "2383e88c-46f7-41dc-8e9f-5b9d50e0e7de",
        "name": "Mind into Matter",
        "mana_cost": "{X}{U}",
        "cmc": 1.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "Draw X cards. Then you may put a permanent card with mana value X or less "
            "from your hand onto the battlefield tapped."
        ),
        "power": None,
        "toughness": None,
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-06-01",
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
        "oracle_id": "254c3906-1f90-4a8e-8a3f-9d98b0f0a001",
        "name": "Hill Giant",
        "mana_cost": "{3}{R}",
        "cmc": 4.0,
        "type_line": "Creature — Giant",
        "oracle_text": "",
        "power": "3",
        "toughness": "3",
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "0a70f660-1d4e-4b08-9e08-29c8df6a0002",
        "name": "Centaur Courser",
        "mana_cost": "{2}{G}",
        "cmc": 3.0,
        "type_line": "Creature — Centaur Warrior",
        "oracle_text": "",
        "power": "3",
        "toughness": "3",
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-01-01",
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


class P1MindIntoMatterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "p1_mind_into_matter.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "p1_mind_into_matter.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "p1-mim",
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
            self.assertEqual(real.name, name)
            self.assertEqual(
                " ".join(real.oracle_text.split()),
                "Draw X cards. Then you may put a permanent card with mana value X or less "
                "from your hand onto the battlefield tapped.",
            )
            ir = compile_oracle_card(
                real,
                capability_registry=self.registry,
                capability_profile="commander_review",
            )
            self.assertEqual(ir.status, "exact", ir.material_residuals)
            self.assertEqual(ir.material_residuals, ())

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
        oid = f"mim-{ref}"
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

    def _drain_to_choice_or_empty(self, session) -> None:
        engine = session.engine
        for _ in range(40):
            dec = engine.state.pending_decision
            if dec is not None and dec.kind != "priority":
                return
            if not engine.state.stack:
                return
            if not session.pending_principals():
                engine._issue_priority(engine.state.priority_player or engine.state.active_player)
            pass_current(session)

    def _assert_state_roundtrip(self, session) -> None:
        before_hash = authoritative_state_hash(session.engine.state)
        restored = GameState.from_dict(session.engine.state.to_dict())
        self.assertEqual(before_hash, authoritative_state_hash(restored))

    def test_p1_mind_into_matter_pinned_exact_and_guards(self) -> None:
        self._assert_matches_pinned_if_available("Mind into Matter")

        valid_query = cast_x_permanent_hand_query()
        self.assertEqual(
            valid_query,
            {"kind": CAST_X_PERMANENT_HAND_KIND, "schema_version": 1, "limit": "$context.announced_x"},
        )
        self.assertEqual(
            hand_entry_query_capabilities(valid_query),
            ("quantity_expression.declared_effect_amount", "state_query.permanent.mana_value_filter"),
        )
        # Unresolved rejects numeric limit, resolved rejects placeholder / bool / negative.
        self.assertTrue(decode_hand_entry_queries(valid_query, resolved=False))
        with self.assertRaises(ValueError):
            decode_hand_entry_queries(valid_query, resolved=True)
        for bad_resolved in (
            {**valid_query, "limit": True},
            {**valid_query, "limit": -1},
            {**valid_query, "limit": "2"},
            {**valid_query, "extra": 1},
        ):
            with self.subTest(bad_resolved=bad_resolved):
                with self.assertRaises(ValueError):
                    decode_hand_entry_queries(bad_resolved, resolved=True)

    def test_p1_mind_into_matter_x_values_privacy_and_replay(self) -> None:
        # Case 1: X=3 draws 3, allows MV<=3 permanent tapped, excludes MV 4+, hides hand choice from opponents.
        with self.subTest(case="x_3_put_mv3_tapped_private"):
            session = self._make_game(5601, "Mind into Matter")
            engine = session.engine
            spell = self._put_card(session, "Mind into Matter", owner="A", zone="hand", ref="mim-3")
            courser = self._put_card(session, "Centaur Courser", owner="A", zone="hand", ref="mv3")
            giant = self._put_card(session, "Hill Giant", owner="A", zone="hand", ref="mv4")
            dragon = self._put_card(session, "Shivan Dragon", owner="A", zone="hand", ref="mv6")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 4, "B": 0, "R": 0, "G": 0, "C": 0}
            hand_before = len(engine.state.players["A"].zones["hand"])

            engine._cast("A", {"card": spell.ref, "x": 3})
            self._drain_to_choice_or_empty(session)

            # Spell left hand (-1), drew 3 (+3) -> net +2 before choice.
            self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 2)
            dec = engine.state.pending_decision
            self.assertIsNotNone(dec)
            self.assertEqual(dec.kind, "semantic.choice")
            self._assert_state_roundtrip(session)

            # Privacy: only A has the prompt and legal refs.
            a_packet = session.packet("pilot:A", full=True)
            b_packet = session.packet("pilot:B", full=True)
            a_decision = a_packet["decision"]
            self.assertIsNotNone(a_decision)
            self.assertIn(courser.ref, json.dumps(a_decision))
            self.assertNotIn(giant.ref, json.dumps(a_decision))
            self.assertNotIn(dragon.ref, json.dumps(a_decision))
            self.assertNotIn(courser.ref, json.dumps(b_packet))

            # Negative: B cannot act and A cannot pick MV 4.
            wrong_seat = session.act("pilot:B", {"action_id": "choose", "card": courser.ref})
            self.assertFalse(wrong_seat.ok)
            wrong_mv = session.act("pilot:A", {"action_id": "choose", "card": giant.ref})
            self.assertFalse(wrong_mv.ok)

            # Put Centaur Courser onto battlefield tapped.
            result = session.act("pilot:A", {"action_id": "choose", "card": courser.ref})
            self.assertTrue(result.ok, result.summary)
            self._drain_to_choice_or_empty(session)
            courser = session.state.cards[courser.object_id]
            giant = session.state.cards[giant.object_id]
            self.assertEqual(courser.zone, "battlefield")
            self.assertTrue(courser.tapped)
            self.assertEqual(giant.zone, "hand")
            self._assert_state_roundtrip(session)

        # Case 2: X=0 draws 0, offers only MV 0 permanents (Ornithopter/Plains), excludes MV 3.
        with self.subTest(case="x_0_allows_only_mv0_and_optional_decline"):
            session = self._make_game(5602, "Mind into Matter")
            engine = session.engine
            spell = self._put_card(session, "Mind into Matter", owner="A", zone="hand", ref="mim-0")
            thopter = self._put_card(session, "Ornithopter", owner="A", zone="hand", ref="mv0")
            courser = self._put_card(session, "Centaur Courser", owner="A", zone="hand", ref="mv3-no")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0}
            hand_before = len(engine.state.players["A"].zones["hand"])

            engine._cast("A", {"card": spell.ref, "x": 0})
            self._drain_to_choice_or_empty(session)

            # Drew 0, spell left hand -> net -1.
            self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before - 1)
            dec = engine.state.pending_decision
            self.assertIsNotNone(dec)
            a_decision = session.packet("pilot:A", full=True)["decision"]
            self.assertIn(thopter.ref, json.dumps(a_decision))
            self.assertNotIn(courser.ref, json.dumps(a_decision))

            # Decline optional put.
            result = session.act("pilot:A", {"action_id": "choose", "card": ""})
            self.assertTrue(result.ok, result.summary)
            self._drain_to_choice_or_empty(session)
            thopter = session.state.cards[thopter.object_id]
            self.assertEqual(thopter.zone, "hand")
            self._assert_state_roundtrip(session)


if __name__ == "__main__":
    unittest.main()
