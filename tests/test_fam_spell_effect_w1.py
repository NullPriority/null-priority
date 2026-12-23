from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase
from quorune.compiler.main_phase_combats import controlled_attacker_combat_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.turn_history import record_creature_attack_history
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


_FIXTURE_CARDS = [
    {
        "oracle_id": "10991b1a-7dd3-4fbf-a4c8-200dc62fc605",
        "name": "Waves of Aggression",
        "mana_cost": "{3}{R/W}{R/W}",
        "cmc": 5.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "Untap all creatures that attacked this turn. After this main phase, "
            "there is an additional combat phase followed by an additional main phase.\n"
            "Retrace (You may cast this card from your graveyard by discarding a land card "
            "in addition to paying its other costs.)"
        ),
        "power": None,
        "toughness": None,
        "colors": ["R", "W"],
        "color_identity": ["R", "W"],
        "keywords": ["Retrace"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-03-06",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "c90e2db7-6973-4243-9645-265fd3bc8546",
        "name": "Fury of the Horde",
        "mana_cost": "{5}{R}{R}",
        "cmc": 7.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "You may exile two red cards from your hand rather than pay this spell's mana cost.\n"
            "Untap all creatures that attacked this turn. After this main phase, "
            "there is an additional combat phase followed by an additional main phase."
        ),
        "power": None,
        "toughness": None,
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2014-09-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "4a9bfeb2-b4b3-4c69-9739-a878c2704f46",
        "name": "Own the Day",
        "mana_cost": "{4}{R}{R}",
        "cmc": 6.0,
        "type_line": "Sorcery",
        "oracle_text": (
            "Battlefront — This spell costs {1} less to cast for each opponent you attacked this turn.\n"
            "Untap all creatures that attacked this turn. After this main phase, "
            "there is an additional combat phase followed by an additional main phase."
        ),
        "power": None,
        "toughness": None,
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": ["Battlefront"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2026-11-13",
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
        "oracle_id": "30997b43-fc13-41d3-8064-1ccc2cb6fd2b",
        "name": "Raging Goblin",
        "mana_cost": "{R}",
        "cmc": 1.0,
        "type_line": "Creature — Goblin Berserker",
        "oracle_text": "Haste (This creature can attack and {T} as soon as it comes under your control.)",
        "power": "1",
        "toughness": "1",
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": ["Haste"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2003-07-28",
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
    {
        "oracle_id": "a3fb7228-e76b-4e96-a40e-20b5fed75685",
        "name": "Mountain",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land — Mountain",
        "oracle_text": "({T}: Add {R}.)",
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": ["R"],
        "keywords": [],
        "produced_mana": ["R"],
        "layout": "normal",
        "released_at": "1993-12-01",
        "legalities": {"commander": "legal"},
    },
]

_COMBAT_LINE = (
    "Untap all creatures that attacked this turn. After this main phase, "
    "there is an additional combat phase followed by an additional main phase."
)


class FamilySpellEffectWave1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "fam-se-w1-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "fam-se-w1.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "fam-se-w1",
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
        engine.state.phase = "postcombat_main"
        engine.state.step = "main"
        engine.state.active_player = "A"
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        return session

    def _put_card(self, session, name: str, *, owner: str, zone: str, ref: str, tapped: bool = False) -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        engine = session.engine
        oid = f"famse1-{ref}"
        card = CardInstance(
            object_id=oid,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=owner,
            zone=zone,
            ref=ref,
            tapped=tapped,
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

    def _record_attacker(self, engine, attacker: CardInstance, *, defender: str = "B") -> None:
        record_creature_attack_history(engine, attacker, {"target": defender, "kind": "player"})

    def test_famse1_pinned_exact_parity_and_template_guards(self) -> None:
        for name in ("Waves of Aggression", "Fury of the Horde"):
            with self.subTest(card=name):
                self._assert_matches_pinned_if_available(name)
                ir = compile_oracle_card(
                    self.db.lookup(name, fuzzy=False),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact", ir.material_residuals)
                self.assertEqual(ir.material_residuals, ())

        # Own the Day's extra-combat and Battlefront cost-reduction clauses are both exact.
        self._assert_matches_pinned_if_available("Own the Day")
        own_ir = compile_oracle_card(
            self.db.lookup("Own the Day", fuzzy=False),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(own_ir.status, "exact", own_ir.material_residuals)
        self.assertEqual(own_ir.material_residuals, ())

        # Template guard: immediate untap returns empty mechanics so dependency_gate derives from effects.
        compiled = controlled_attacker_combat_template(_COMBAT_LINE)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, "fixed-combat-and-main-after-attacker-untap-v1")
        self.assertEqual(len(effects), 1)
        self.assertIsNone(target_schema)
        self.assertEqual(mechanics, ())
        # Negative guard: unrelated line must not match.
        self.assertIsNone(controlled_attacker_combat_template("Untap all creatures."))

    def test_famse1_fury_of_the_horde_alt_cost_untaps_only_attackers_and_schedules_phases(self) -> None:
        session = self._make_game(4101, "Fury of the Horde")
        engine = session.engine
        attacker = self._put_card(session, "Raging Goblin", owner="A", zone="battlefield", ref="atk-gob", tapped=True)
        bystander = self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="stay-bear", tapped=True)
        fury = self._put_card(session, "Fury of the Horde", owner="A", zone="hand", ref="fury-1")
        red1 = self._put_card(session, "Raging Goblin", owner="A", zone="hand", ref="red-1")
        red2 = self._put_card(session, "Raging Goblin", owner="A", zone="hand", ref="red-2")
        nonred = self._put_card(session, "Plains", owner="A", zone="hand", ref="nonred-1")
        self._record_attacker(engine, attacker, defender="B")

        # Negative: cannot pay alternative cost with a non-red card.
        bad = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {
                "action_id": f"cast:{fury.ref}",
                "card": fury.ref,
                "cost_option": "plain-alternative-ab1",
                "exile_cards": [red1.ref, nonred.ref],
            },
        )
        self.assertEqual(engine.state.cards[fury.object_id].zone, "hand")

        # Positive: exile two red cards from hand -> casts for zero mana, untaps only attacker, schedules combat+main.
        if not session.pending_principals():
            engine._issue_priority("A")
        ok = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": f"cast:{fury.ref}",
                "card": fury.ref,
                "cost_option": "plain-alternative-ab1",
                "exile_cards": [red1.ref, red2.ref],
            },
        )
        self._drain_stack(session)
        self.assertEqual(engine.state.cards[red1.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[red2.object_id].zone, "exile")
        self.assertFalse(engine.state.cards[attacker.object_id].tapped)
        self.assertTrue(engine.state.cards[bystander.object_id].tapped)
        schedule = engine.state.main_phase_combat_schedule
        self.assertIsNotNone(schedule)
        self.assertEqual(schedule.pending, ("combat", "postcombat_main"))
        self._assert_state_roundtrip(session)

    def test_famse1_waves_of_aggression_retrace_untaps_attackers_and_schedules_phases(self) -> None:
        session = self._make_game(4102, "Waves of Aggression")
        engine = session.engine
        attacker = self._put_card(session, "Raging Goblin", owner="A", zone="battlefield", ref="atk-w", tapped=True)
        bystander = self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="stay-w", tapped=True)
        waves = self._put_card(session, "Waves of Aggression", owner="A", zone="hand", ref="waves-1")
        self._record_attacker(engine, attacker, defender="C")

        engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 0, "R": 2, "G": 0, "C": 3}
        engine._cast("A", {"card": waves.ref, "hybrid_choices": ["R", "R"]})
        self._drain_stack(session)
        self.assertFalse(engine.state.cards[attacker.object_id].tapped)
        self.assertTrue(engine.state.cards[bystander.object_id].tapped)
        schedule = engine.state.main_phase_combat_schedule
        self.assertIsNotNone(schedule)
        self.assertEqual(schedule.pending, ("combat", "postcombat_main"))
        self._assert_state_roundtrip(session)


if __name__ == "__main__":
    unittest.main()
