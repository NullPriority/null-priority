from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.paid_exile_creature_power import (
    PAID_EXILE_POWER_CONTEXT,
    bind_paid_exile_power_damage,
    corpse_explosion_effect,
    paid_exile_power_damage_capabilities,
)
from scripts.build_test_database import build_fixture_database


_FIXTURE_CARDS = [
    {
        "oracle_id": "ab715312-0103-4681-b559-520026abd350",
        "name": "Corpse Explosion",
        "mana_cost": "{1}{B}{R}",
        "cmc": 3.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "As an additional cost to cast this spell, exile a creature card from your graveyard.\n"
            "Corpse Explosion deals damage equal to the exiled card's power to each creature and each planeswalker."
        ),
        "power": None,
        "toughness": None,
        "loyalty": None,
        "colors": ["B", "R"],
        "color_identity": ["B", "R"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2022-04-29",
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
        "loyalty": None,
        "colors": ["G"],
        "color_identity": ["G"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2022-04-29",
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
        "loyalty": None,
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": ["Flying"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2022-04-29",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "cc2b6e58-2d6f-495e-95f3-9496105c4cba",
        "name": "Jace Beleren",
        "mana_cost": "{1}{U}{U}",
        "cmc": 3.0,
        "type_line": "Legendary Planeswalker — Jace",
        "oracle_text": "+2: Each player draws a card.\n−1: Target player draws a card.\n−10: Target player mills twenty cards.",
        "power": None,
        "toughness": None,
        "loyalty": "3",
        "colors": ["U"],
        "color_identity": ["U"],
        "keywords": ["Mill"],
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
        "loyalty": None,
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
        "loyalty": None,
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
        "loyalty": None,
        "colors": ["W"],
        "color_identity": ["W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-01-01",
        "legalities": {"commander": "legal"},
    },
]


class P1CorpseExplosionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "p1_corpse_explosion.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "p1_corpse_explosion.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "p1-ce",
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
        oid = f"ce-{ref}"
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
            if record.loyalty is not None:
                card.counters["loyalty"] = int(record.loyalty)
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

    def test_p1_corpse_explosion_pinned_exact_and_guards(self) -> None:
        self._assert_matches_pinned_if_available("Corpse Explosion")
        ir = compile_oracle_card(
            self.db.lookup("Corpse Explosion", fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())

        valid = corpse_explosion_effect()
        self.assertTrue(paid_exile_power_damage_capabilities(valid, None))
        for bad in (
            {**valid, "extra": 1},
            {**valid, "source": "$controller"},
            {**valid, "amount": {"kind": "paid_exile_creature_power", "schema_version": True}},
            {**valid, "amount": {"kind": "paid_exile_creature_power", "schema_version": 2}},
        ):
            with self.subTest(bad=bad):
                self.assertEqual(paid_exile_power_damage_capabilities(bad, None), ())
        self.assertEqual(paid_exile_power_damage_capabilities(valid, {"count": 1}), ())

        # Missing snapshot fails closed.
        missing_item = type("Item", (), {"context": {}})()
        with self.assertRaises(ValueError):
            bind_paid_exile_power_damage(None, missing_item, valid)

        # Power 0 returns None (CR 120.8: zero damage does not happen).
        zero_item = type("Item", (), {"context": {
            PAID_EXILE_POWER_CONTEXT: {
                "schema_version": 1, "logical_object_id": "ce-o1@1", "power": 0, "toughness": 2,
            }
        }})()
        self.assertIsNone(bind_paid_exile_power_damage(None, zero_item, valid))

    def test_p1_corpse_explosion_requires_creature_and_deals_exiled_power_with_replay(self) -> None:
        # Cannot cast without a creature card in graveyard.
        with self.subTest(case="no_creature_in_graveyard_rejected"):
            session = self._make_game(5401, "Corpse Explosion")
            engine = session.engine
            spell = self._put_card(session, "Corpse Explosion", owner="A", zone="hand", ref="ce-fail")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 1, "R": 1, "G": 0, "C": 1}
            with self.assertRaises(GameRuleError):
                engine._cast("A", {"card": spell.ref})

        # Exile 2/2 -> kills B's 2/2, leaves C's 5/5 with 2 marked damage, leaves D's Jace at 1 loyalty.
        with self.subTest(case="exile_power_2"):
            session = self._make_game(5402, "Corpse Explosion")
            engine = session.engine
            gy_bear = self._put_card(session, "Grizzly Bears", owner="A", zone="graveyard", ref="gy-bear")
            b_bear = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="b-bear")
            c_dragon = self._put_card(session, "Shivan Dragon", owner="C", zone="battlefield", ref="c-dragon")
            d_jace = self._put_card(session, "Jace Beleren", owner="D", zone="battlefield", ref="d-jace")
            spell = self._put_card(session, "Corpse Explosion", owner="A", zone="hand", ref="ce-2")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 1, "R": 1, "G": 0, "C": 1}

            engine._cast("A", {"card": spell.ref, "exile_cards": [gy_bear.ref]})
            self.assertEqual(engine.state.cards[gy_bear.object_id].zone, "exile")
            self.assertEqual(engine.state.stack[-1].context[PAID_EXILE_POWER_CONTEXT]["power"], 2)
            # Round-trip mid-stack to verify LKI snapshot survives save/load!
            self._assert_state_roundtrip(session)

            self._drain_stack(session)
            self.assertEqual(engine.state.cards[b_bear.object_id].zone, "graveyard")
            self.assertEqual(engine.state.cards[c_dragon.object_id].zone, "battlefield")
            self.assertEqual(engine.state.cards[c_dragon.object_id].marked_damage, 2)
            self.assertEqual(engine.state.cards[d_jace.object_id].zone, "battlefield")
            self.assertEqual(engine.state.cards[d_jace.object_id].counters.get("loyalty", 0), 1)
            self._assert_state_roundtrip(session)

        # Exile 5/5 -> kills B's 2/2, C's 5/5, and D's Jace (3 loyalty)!
        with self.subTest(case="exile_power_5"):
            session = self._make_game(5403, "Corpse Explosion")
            engine = session.engine
            gy_dragon = self._put_card(session, "Shivan Dragon", owner="A", zone="graveyard", ref="gy-dragon")
            b_bear = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="b-bear5")
            c_dragon = self._put_card(session, "Shivan Dragon", owner="C", zone="battlefield", ref="c-dragon5")
            d_jace = self._put_card(session, "Jace Beleren", owner="D", zone="battlefield", ref="d-jace5")
            spell = self._put_card(session, "Corpse Explosion", owner="A", zone="hand", ref="ce-5")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 1, "R": 1, "G": 0, "C": 1}

            engine._cast("A", {"card": spell.ref, "exile_cards": [gy_dragon.ref]})
            self._drain_stack(session)
            self.assertEqual(engine.state.cards[gy_dragon.object_id].zone, "exile")
            self.assertEqual(engine.state.cards[b_bear.object_id].zone, "graveyard")
            self.assertEqual(engine.state.cards[c_dragon.object_id].zone, "graveyard")
            self.assertEqual(engine.state.cards[d_jace.object_id].zone, "graveyard")
            self._assert_state_roundtrip(session)

        # Exile 0/2 Ornithopter -> resolves cleanly with 0 damage (all survive)!
        with self.subTest(case="exile_power_0"):
            session = self._make_game(5404, "Corpse Explosion")
            engine = session.engine
            gy_zero = self._put_card(session, "Ornithopter", owner="A", zone="graveyard", ref="gy-zero")
            b_bear = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="b-bear0")
            d_jace = self._put_card(session, "Jace Beleren", owner="D", zone="battlefield", ref="d-jace0")
            spell = self._put_card(session, "Corpse Explosion", owner="A", zone="hand", ref="ce-0")
            engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 1, "R": 1, "G": 0, "C": 1}

            engine._cast("A", {"card": spell.ref, "exile_cards": [gy_zero.ref]})
            self._drain_stack(session)
            self.assertEqual(engine.state.cards[gy_zero.object_id].zone, "exile")
            self.assertEqual(engine.state.cards[b_bear.object_id].zone, "battlefield")
            self.assertEqual(engine.state.cards[b_bear.object_id].marked_damage, 0)
            self.assertEqual(engine.state.cards[d_jace.object_id].counters.get("loyalty", 0), 3)
            self._assert_state_roundtrip(session)


from inherited_composition_fixture import InheritedNativeFixture


class PaidExilePowerNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Paid exile", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_production_paid_power_and_price_guard(self):
        from dataclasses import replace
        from quorune.preflight import semantic_preflight
        from quorune.rules.paid_exile_creature_power import is_closed_paid_exile_power_spell
        from quorune.semantics import SemanticRegistry

        registry = SemanticRegistry()
        name = "Corpse Explosion"
        row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name)], []), registry=registry,
                                  collect_source_diagnostics=True, capability_profile="commander_review")["cards"]
        program, = registry.programs_for_oracle(self.db.lookup(name).oracle_id)
        self.assertTrue(is_closed_paid_exile_power_spell(program), program)
        self.assertFalse(is_closed_paid_exile_power_spell(replace(program, cost_schema=None)))
        self.assertEqual(("fully_playable", []), (row["status"], row["unresolved"]), row)
        self.assert_shared_capability_required(self.db.lookup(name).oracle_id, "damage.batch.fixed_set")

    def test_exile_is_paid_before_priority_and_power_survives_replay(self):
        # CR 601.2h, 608.2h. The source of the value is the card in the graveyard.
        for name, power in (("Grizzly Bears", 2), ("Ornithopter", 0)):
            with self.subTest(name=name):
                game = self.session(601204)
                spell = self.add(game.engine, "Corpse Explosion", zone="hand")
                cost = self.add(game.engine, name, zone="graveyard", ref="payment")
                wrong = self.add(game.engine, "Goblin Piker", seat="C", zone="graveyard")
                other = self.add(game.engine, "Lightning Bolt", zone="graveyard")
                bear = self.add(game.engine, "Grizzly Bears", seat="B")
                dragon = self.add(game.engine, "Shivan Dragon", seat="C")
                walker = self.add(game.engine, "Jace Beleren", seat="D")
                walker.counters["loyalty"] = 3
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 1, "B": 1, "R": 1})
                self.checkpoint(game)
                self.priority(game, "A")
                offer = self.action(game, "A", spell)
                command = {"action_id": offer["id"], "pay": "auto", "targets": []}
                for cards in ([wrong.ref], [other.ref], [cost.ref, cost.ref]):
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", {**command, "exile_cards": cards}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {**command, "exile_cards": [cost.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("exile", game.state.cards[cost.object_id].zone)
                self.assertEqual(0, game.state.cards[dragon.object_id].marked_damage)
                game = self.replay(game, load=True)
                self.assertEqual(power, game.state.stack[-1].context[PAID_EXILE_POWER_CONTEXT]["power"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if power else "battlefield", game.state.cards[bear.object_id].zone)
                self.assertEqual(power, game.state.cards[dragon.object_id].marked_damage)
                self.assertEqual(3 - power, game.state.cards[walker.object_id].counters["loyalty"])
                packet = json.dumps(game.packet("spectator", full=True))
                for oid in game.state.players["A"].zones["hand"]:
                    self.assertNotIn(game.state.cards[oid].ref, packet)
                self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
