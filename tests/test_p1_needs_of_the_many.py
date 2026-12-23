from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase
from quorune.compiler.all_player_turn_rules import all_player_turn_rules_template
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.all_player_turn_rules import (
    controller_turn_hexproof_instruction,
    decode_controller_turn_hexproof,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.player_target_protection import current_player_target_keywords
from scripts.build_test_database import build_fixture_database


_FIXTURE_CARDS = [
    {
        "oracle_id": "984e0426-10ba-4c17-b26e-ce21100ec398",
        "name": "The Needs of the Many",
        "mana_cost": "{1}{W}",
        "cmc": 2.0,
        "type_line": "Instant",
        "oracle_text": (
            "As an additional cost to cast this spell, sacrifice a creature.\n"
            "Creatures you control gain hexproof and indestructible until end of turn. "
            "You gain hexproof until end of turn. "
            "Prevent all damage that would be dealt to you this turn. "
            "Exile The Needs of the Many."
        ),
        "power": None,
        "toughness": None,
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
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
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "60ba93eb-39e6-4af2-9c66-cd38f72daff2",
        "name": "Savannah Lions",
        "mana_cost": "{W}",
        "cmc": 1.0,
        "type_line": "Creature — Cat",
        "oracle_text": "",
        "power": "2",
        "toughness": "1",
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "4457ed35-7c10-48c8-9776-456485fdf070",
        "name": "Lightning Bolt",
        "mana_cost": "{R}",
        "cmc": 1.0,
        "type_line": "Instant",
        "oracle_text": "Lightning Bolt deals 3 damage to any target.",
        "power": None,
        "toughness": None,
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-01-01",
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


class P1NeedsOfTheManyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "p1_needs.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "p1_needs.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "p1-needs",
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
        register_generated_programs(
            self.db,
            session.engine.semantics,
            records,
            trust_level="provisional",
            promote_exact_effect_programs=True,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_capability_declarations=True,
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
        oid = f"nm-{ref}"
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
                return
            if not session.pending_principals():
                engine._issue_priority(engine.state.priority_player or engine.state.active_player)
            pass_current(session)

    def _assert_state_roundtrip(self, session) -> None:
        before_hash = authoritative_state_hash(session.engine.state)
        restored = GameState.from_dict(session.engine.state.to_dict())
        self.assertEqual(before_hash, authoritative_state_hash(restored))

    def test_p1_needs_of_the_many_pinned_exact_and_guards(self) -> None:
        self._assert_matches_pinned_if_available("The Needs of the Many")
        ir = compile_oracle_card(
            self.db.lookup("The Needs of the Many", fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())

        for bad in (
            "Target player gains hexproof until end of turn.",
            "You gain shroud until end of turn.",
            "You gain hexproof until your next turn.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(all_player_turn_rules_template(bad))

        valid = controller_turn_hexproof_instruction()
        decode_controller_turn_hexproof(valid)
        for bad_effect in (
            {**valid, "schema_version": True},
            {**valid, "player": "B"},
            {**valid, "rule": "no_life_loss"},
        ):
            with self.subTest(bad_effect=bad_effect):
                with self.assertRaises(ValueError):
                    decode_controller_turn_hexproof(bad_effect)

    def test_registered_sacrifice_terminal_exile_and_protection(self):
        from quorune.compiler.program_generation import _is_closed_effect_program
        from server.deck_readiness import assess_deck, _trusted_row

        name = "The Needs of the Many"
        checked = {}
        report = assess_deck(self.db, DeckDefinition("Needs", [DeckEntry(name)], []),
                             checked_card_programs=checked)
        row, = report["cards"]
        self.assertEqual("fully_playable", row["status"])
        self.assertTrue(_trusted_row(row))
        binding = row["card_program_runtime_binding"]
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        self.assertEqual(["spell:front"], [b["ability_id"] for b in binding["ability_bindings"]])
        program, = checked.values()
        spell, = program.abilities
        self.assertTrue(_is_closed_effect_program(spell))
        price, = spell.cost_schema["additional_costs"]
        with self.assertRaisesRegex(ValueError, "Capability closure requested IDs"):
            replace(spell, capability_dependencies=[
                dep for dep in spell.capability_dependencies if dep != "casting.additional_cost.fixed_sacrifice"
            ])
        for changed in (
            replace(spell, destination="graveyard"),
            replace(spell, cost_schema={"additional_costs": [{**price, "count": 2}]}),

        ):
            self.assertFalse(_is_closed_effect_program(changed))
        from quorune.card_programs.binding import bind_semantic_program_runtime
        redirected = replace(spell, effects=[spell.effects[0], {**spell.effects[1], "player": "B"}, spell.effects[2]])
        rejected = bind_semantic_program_runtime(
            redirected, capability_registry=self.registry, profile="commander_review",
        )
        self.assertFalse(rejected["strict"], rejected)
        self.assertTrue(any("turn_rule" in reason for reason in rejected["blockers"]), rejected["blockers"])
        # A legal additional effect changes the source program even when the
        # component recognizer can execute the longer sequence.
        from quorune.card_programs.validation import serialized_effect_proof
        extra = replace(spell, effects=[*spell.effects, {"op": "draw", "count": 1, "player": "$controller"}])
        self.assertNotEqual(serialized_effect_proof(spell), serialized_effect_proof(extra))

        game = self.session(5302)
        payment = self.add(game.engine, "Grizzly Bears")
        kept = self.add(game.engine, "Savannah Lions")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-bear")
        card = self.add(game.engine, name, zone="hand")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"W": 2, "R": 1})
        before = authoritative_state_hash(game.state)
        self.assertNotIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
        command = {"action_id": self.action(game, "A", card)["id"], "pay": "auto"}
        for bad in ([], [foreign.ref], [payment.ref, kept.ref]):
            self.assertFalse(game.act("pilot:A", {**command, "sacrifice_cards": bad}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {**command, "sacrifice_cards": [payment.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[payment.object_id].zone)
        self.assertEqual("stack", game.state.cards[card.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[card.object_id].zone)
        for body, protected in ((kept, True), (foreign, False)):
            data = game.engine._effective_card_data(game.state.cards[body.object_id])
            keywords = {k.casefold() for k in data.get("keywords", [])}
            for keyword in ("hexproof", "indestructible"):
                self.assertEqual(protected, keyword in keywords)
        for seat in "ABCD":
            self.assertEqual(seat == "A", "hexproof" in current_player_target_keywords(game.engine, seat))
        self.priority(game, "A")
        life = game.state.players["A"].life
        result = game.act("pilot:A", {"action_id": self.action(game, "A", bolt)["id"],
                                      "targets": ["A"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life, game.state.players["A"].life)
        self.replay(game)

    def test_p1_needs_of_the_many_protects_controller_and_creatures_and_replays(self) -> None:
        session = self._make_game(5301, "The Needs of the Many", "Lightning Bolt")
        engine = session.engine
        bear = self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="bear-1")
        lion = self._put_card(session, "Savannah Lions", owner="A", zone="battlefield", ref="lion-1")
        spell = self._put_card(session, "The Needs of the Many", owner="A", zone="hand", ref="nm-1")
        a_bolt = self._put_card(session, "Lightning Bolt", owner="A", zone="hand", ref="bolt-a")
        b_bolt = self._put_card(session, "Lightning Bolt", owner="B", zone="hand", ref="bolt-b")

        engine.state.players["A"].mana_pool = {"W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 1}
        engine.state.players["B"].mana_pool = {"W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0}
        a_life_before = engine.state.players["A"].life
        c_life_before = engine.state.players["C"].life

        engine._cast("A", {"card": spell.ref, "sacrifice_cards": [bear.ref]})
        self._drain_stack(session)

        # Bear sacrificed, spell exiled (self-exile), Lions has hexproof + indestructible.
        self.assertEqual(engine.state.cards[bear.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[spell.object_id].zone, "exile")
        lion_kw = {kw.casefold() for kw in (engine._effective_card_data(lion).get("keywords") or ())}
        self.assertTrue({"hexproof", "indestructible"} <= lion_kw, lion_kw)

        # Controller A has hexproof; opponent C does not.
        self.assertIn("hexproof", current_player_target_keywords(engine, "A"))
        self.assertNotIn("hexproof", current_player_target_keywords(engine, "C"))
        self._assert_state_roundtrip(session)

        # Opponent B cannot target A or A's Lions, but CAN target C.
        engine.permissions.invalidate_current()
        engine._grant_priority("B")
        with self.assertRaises(GameRuleError):
            engine._cast("B", {"card": b_bolt.ref, "targets": ["A"]})
        with self.assertRaises(GameRuleError):
            engine._cast("B", {"card": b_bolt.ref, "targets": [lion.ref]})
        engine._cast("B", {"card": b_bolt.ref, "targets": ["C"]})
        self._drain_stack(session)
        self.assertEqual(engine.state.players["C"].life, c_life_before - 3)

        # Controller A can target self (hexproof allows self-targeting), and damage is prevented!
        engine.state.players["A"].mana_pool["R"] = 1
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine._cast("A", {"card": a_bolt.ref, "targets": ["A"]})
        self._drain_stack(session)
        self.assertEqual(engine.state.players["A"].life, a_life_before)
        self._assert_state_roundtrip(session)

        # Cleanup expires controller hexproof.
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertNotIn("hexproof", current_player_target_keywords(engine, "A"))


if __name__ == "__main__":
    unittest.main()
