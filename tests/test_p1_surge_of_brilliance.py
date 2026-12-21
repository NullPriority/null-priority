from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current, register_current_fixture_programs, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.nonhand_cast_draw import (
    bind_nonhand_cast_draw,
    nonhand_cast_draw_effect,
    nonhand_cast_draw_payload_dependencies,
)
from scripts.build_test_database import build_fixture_database


_FIXTURE_CARDS = [
    {
        "oracle_id": "4d720849-56cd-4b78-b9a7-7b9484702f0f",
        "name": "Surge of Brilliance",
        "mana_cost": "{1}{U}",
        "cmc": 2.0,
        "type_line": "Instant",
        "oracle_text": (
            "Paradox — Draw a card for each spell you've cast this turn from anywhere other than your hand.\n"
            "Foretell {1}{U} (During your turn, you may pay {2} and exile this card from your hand face down. "
            "Cast it on a later turn for its foretell cost.)"
        ),
        "power": None,
        "toughness": None,
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": ["Paradox", "Foretell"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2023-10-13",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "713332c1-5bd8-400f-bfff-c1ca0697a043",
        "name": "Opt",
        "mana_cost": "{U}",
        "cmc": 1.0,
        "type_line": "Instant",
        "oracle_text": "Scry 1. (Look at the top card of your library. You may put that card on the bottom.)\nDraw a card.",
        "power": None,
        "toughness": None,
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": ["Scry"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2023-10-13",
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


class P1SurgeOfBrillianceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "p1_surge.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "p1_surge.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "p1-surge",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 99),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls._tmpdir.cleanup()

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
        register_current_fixture_programs(
            self.db, session.engine.semantics, records, capability_registry=self.registry,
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
        oid = f"sob-{ref}"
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
            dec = engine.state.pending_decision
            if dec is not None and dec.kind != "priority":
                if dec.kind == "scry":
                    session.act("pilot:A", {"action_id": "choose", "top": [], "bottom": []})
                    continue
                return
            if not session.pending_principals():
                engine._issue_priority(engine.state.priority_player or engine.state.active_player)
            pass_current(session)

    def _assert_state_roundtrip(self, session) -> None:
        before_hash = authoritative_state_hash(session.engine.state)
        restored = GameState.from_dict(session.engine.state.to_dict())
        self.assertEqual(before_hash, authoritative_state_hash(restored))

    def test_p1_surge_of_brilliance_pinned_exact_and_guards(self) -> None:
        self._assert_matches_pinned_if_available("Surge of Brilliance")
        ir = compile_oracle_card(
            self.db.lookup("Surge of Brilliance", fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())

        valid = nonhand_cast_draw_effect()
        self.assertEqual(
            nonhand_cast_draw_payload_dependencies(valid),
            ("zone.draw.library_to_hand", "condition.history.spell_origin"),
        )
        for bad in (
            {**valid, "private": False},
            {**valid, "extra": 1},
            {**valid, "count": {"kind": "nonhand_spells_cast_this_turn", "schema_version": True}},
            {**valid, "count": {"kind": "nonhand_spells_cast_this_turn", "schema_version": 2}},
        ):
            with self.subTest(bad=bad):
                self.assertEqual(nonhand_cast_draw_payload_dependencies(bad), ())

        # Missing spell_origin_history_version must fail closed.
        session = self._make_game(5201, "Surge of Brilliance")
        legacy_state = replace(
            session.engine.state,
            turn_history=replace(session.engine.state.turn_history, spell_origin_history_version=None),
        )
        item = type("Item", (), {"controller": "A"})()
        with self.assertRaises(ValueError):
            bind_nonhand_cast_draw(legacy_state, item, valid)

    def test_p1_surge_of_brilliance_counts_only_own_nonhand_casts_and_replays(self) -> None:
        # Case 1: cast from hand with only hand cast + opponent command cast -> draws 0.
        with self.subTest(case="hand_only_draws_zero"):
            session = self._make_game(5211, "Surge of Brilliance")
            engine = session.engine
            b_cmd = engine.state.players["B"].zones["command"][0]
            engine.state.active_player = "B"
            engine.permissions.invalidate_current()
            engine._grant_priority("B")
            engine.state.players["B"].mana_pool = {"W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}
            engine._cast("B", {"card": engine.state.cards[b_cmd].ref})
            self._drain_stack(session)
            engine.state.active_player = "A"

            first_surge = self._put_card(session, "Surge of Brilliance", owner="A", zone="hand", ref="sob-1a")
            second_surge = self._put_card(session, "Surge of Brilliance", owner="A", zone="hand", ref="sob-1b")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 2, "B": 0, "R": 0, "G": 0, "C": 2}
            engine.permissions.invalidate_current()
            engine._grant_priority("A")
            engine._cast("A", {"card": first_surge.ref})
            self._drain_stack(session)

            hand_before = len(engine.state.players["A"].zones["hand"]) - 1
            engine.permissions.invalidate_current()
            engine._grant_priority("A")
            engine._cast("A", {"card": second_surge.ref})
            self._drain_stack(session)

            self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)
            self._assert_state_roundtrip(session)

        # Case 2: cast commander from command zone, then Surge from hand -> draws 1.
        with self.subTest(case="command_cast_draws_one"):
            session = self._make_game(5212, "Surge of Brilliance")
            engine = session.engine
            a_cmd = engine.state.players["A"].zones["command"][0]
            engine.state.players["A"].mana_pool = {"W": 1, "U": 1, "B": 0, "R": 0, "G": 0, "C": 1}
            engine._cast("A", {"card": engine.state.cards[a_cmd].ref})
            self._drain_stack(session)

            surge = self._put_card(session, "Surge of Brilliance", owner="A", zone="hand", ref="sob-2")
            hand_before = len(engine.state.players["A"].zones["hand"]) - 1
            engine.permissions.invalidate_current()
            engine._grant_priority("A")
            engine._cast("A", {"card": surge.ref})
            self._drain_stack(session)

            self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)
            self._assert_state_roundtrip(session)

        # Case 3: Foretell Surge on turn 1, then cast Surge from exile on next turn -> counts itself (draws 1),
        # plus casting commander first -> draws 2!
        with self.subTest(case="foretell_self_plus_command_draws_two"):
            session = self._make_game(5213, "Surge of Brilliance")
            engine = session.engine
            surge = self._put_card(session, "Surge of Brilliance", owner="A", zone="hand", ref="sob-3")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 2}
            engine.permissions.invalidate_current()
            engine._issue_priority("A")
            actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            stage = next(
                row for row in actions
                if row.get("action") == "stage_cast_lifecycle" and row.get("card") == surge.ref
            )
            res = session.act("pilot:A", {"action_id": stage["id"], "pay": "auto"})
            self.assertTrue(res.ok, res.summary)
            self.assertEqual(engine.state.cards[surge.object_id].zone, "exile")
            self.assertTrue(engine.state.cards[surge.object_id].face_down)
            # Privacy check: opponent C cannot see the face-down foretold card name.
            self.assertNotIn("Surge of Brilliance", json.dumps(session.packet("pilot:C", full=True)))

            # Advance to next turn so Foretell becomes castable.
            engine.state.turn_sequence += 1
            a_cmd = engine.state.players["A"].zones["command"][0]
            engine.permissions.invalidate_current()
            engine._grant_priority("A")
            engine.state.players["A"].mana_pool = {"W": 1, "U": 1, "B": 0, "R": 0, "G": 0, "C": 1}
            engine._cast("A", {"card": engine.state.cards[a_cmd].ref})
            self._drain_stack(session)

            hand_before = len(engine.state.players["A"].zones["hand"])
            engine.permissions.invalidate_current()
            engine._issue_priority("A")
            res = session.act("pilot:A", {"action_id": "cast:" + surge.ref, "cost_option": "foretell", "pay": "auto"})
            self.assertTrue(res.ok, res.summary)
            self.assertEqual(engine.state.stack[-1].context["cast_origin"], "exile")
            self._drain_stack(session)

            self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 2)
            self._assert_state_roundtrip(session)


class NonhandSpellAdmissionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Paradox", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_production_nonhand_draw_and_foretell(self):
        from quorune.preflight import semantic_preflight

        deck = DeckDefinition("Paradox", [DeckEntry("Surge of Brilliance")], [])
        row, = semantic_preflight(self.db, deck)["cards"]
        self.assertEqual("fully_playable", row["status"], row["unresolved"])
        self.assertTrue(row["card_program_strict_capability_ready"])

    def test_foretold_instant_counts_itself_on_opponents_upkeep(self):
        game = self.session(5214)
        spell = self.add(game.engine, "Surge of Brilliance", zone="hand")
        self.add(game.engine, "Island")
        self.add(game.engine, "Plains")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        stage, = (row for row in rows if row.get("action") == "stage_cast_lifecycle"
                  and row.get("card") == spell.ref)
        result = game.act("pilot:A", {"action_id": stage["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(spell.printed_name, json.dumps(game.packet(viewer, full=True)))
        self.priority(game, "A")
        command = {"action_id": "cast:" + spell.ref, "cost_option": "foretell", "from": "exile", "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.until(game, lambda g: g.state.active_player == "B" and g.state.step == "upkeep")
        self.priority(game, "A")
        offer = self.action(game, "A", game.state.cards[spell.object_id])
        self.assertIn("foretell", {choice["id"] for choice in offer["cost_options"]})
        result = game.act("pilot:A", {**command, "action_id": offer["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("exile", game.state.stack[-1].context["cast_origin"])
        game = self.replay(game, load=True)
        library = game.state.players["A"].zones["library"]
        size, top = len(library), library[-1]
        self.assertIsNone(self.resolve(game))
        self.assertEqual(size - 1, len(game.state.players["A"].zones["library"]))
        self.assertIn(top, game.state.players["A"].zones["hand"])
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
