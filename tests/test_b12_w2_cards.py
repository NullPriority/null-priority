from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.compiler.fixed_resolution_characteristics import (
    fixed_resolution_characteristics_effect_template,
)
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.regeneration import create_regeneration_shield
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.damage_permanent_recipients import (
    damaged_creature_destroy_effect,
    damaged_creature_destroy_node_capabilities,
)
from quorune.rules.modal_capability_shapes import FIXED_MODAL_WRAPPER_MECHANICS
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


_FIXTURE_CARDS = [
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
        "oracle_id": "c645a616-0d7d-416c-b5f3-057b3a1666a0",
        "name": "Ironclaw Orcs",
        "mana_cost": "{1}{R}",
        "cmc": 2.0,
        "type_line": "Creature — Orc",
        "oracle_text": "This creature can't block creatures with power 2 or greater.",
        "power": "2",
        "toughness": "2",
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1993-12-01",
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
        "oracle_id": "c180ed02-07f4-4538-9bea-8c249234a8e2",
        "name": "Drudge Skeletons",
        "mana_cost": "{1}{B}",
        "cmc": 2.0,
        "type_line": "Creature — Skeleton",
        "oracle_text": (
            "{B}: Regenerate this creature. (The next time this creature would be destroyed "
            "this turn, instead tap it, remove it from combat, and heal all damage on it.)"
        ),
        "power": "1",
        "toughness": "1",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": ["Regenerate"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2005-07-29",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "6ad8011d-3471-4369-9d68-b264cc027487",
        "name": "Sol Ring",
        "mana_cost": "{1}",
        "cmc": 1.0,
        "type_line": "Artifact",
        "oracle_text": "{T}: Add {C}{C}.",
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": [],
        "keywords": [],
        "produced_mana": ["C"],
        "layout": "normal",
        "released_at": "2026-01-23",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "6ec24c24-7e87-4c12-b94e-3cd5b184beb5",
        "name": "Putrid Warrior",
        "mana_cost": "{W}{B}",
        "cmc": 2.0,
        "type_line": "Creature — Zombie Soldier Warrior",
        "oracle_text": (
            "Whenever this creature deals damage, choose one —\n"
            "• Each player loses 1 life.\n"
            "• Each player gains 1 life."
        ),
        "power": "2",
        "toughness": "2",
        "colors": ["B", "W"],
        "color_identity": ["B", "W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2024-02-09",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "1f696446-30ba-42ab-b4fc-ee9c956b0a62",
        "name": "Orc General",
        "mana_cost": "{2}{R}",
        "cmc": 3.0,
        "type_line": "Creature — Orc Warrior",
        "oracle_text": "{T}, Sacrifice another Orc or Goblin: Other Orc creatures get +1/+1 until end of turn.",
        "power": "2",
        "toughness": "2",
        "colors": ["R"],
        "color_identity": ["R"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "1994-08-01",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "230e0bf3-3f17-4968-8723-3fb6a0909816",
        "name": "Mephitic Ooze",
        "mana_cost": "{4}{B}",
        "cmc": 5.0,
        "type_line": "Creature — Ooze",
        "oracle_text": (
            "This creature gets +1/+0 for each artifact you control.\n"
            "Whenever this creature deals combat damage to a creature, destroy that creature. "
            "The creature can't be regenerated."
        ),
        "power": "0",
        "toughness": "5",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2004-02-06",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "bf0c85d7-16a0-46a5-a3a6-5591849bef60",
        "name": "Dripping Dead",
        "mana_cost": "{4}{B}{B}",
        "cmc": 6.0,
        "type_line": "Creature — Zombie",
        "oracle_text": (
            "This creature can't block.\n"
            "Whenever this creature deals combat damage to a creature, destroy that creature. "
            "It can't be regenerated."
        ),
        "power": "4",
        "toughness": "1",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2003-02-03",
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
    {
        "oracle_id": "56719f6a-1a6c-4c0a-8d21-18f7d7350b68",
        "name": "Swamp",
        "mana_cost": "",
        "cmc": 0.0,
        "type_line": "Basic Land — Swamp",
        "oracle_text": "({T}: Add {B}.)",
        "power": None,
        "toughness": None,
        "colors": [],
        "color_identity": ["B"],
        "keywords": [],
        "produced_mana": ["B"],
        "layout": "normal",
        "released_at": "2020-07-17",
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
        "oracle_id": "b34bb2dc-c1af-4d77-b0b3-a0fb342a5fc6",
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
        "released_at": "2024-08-02",
        "legalities": {"commander": "legal"},
    },
]

_BY_NAME = {card["name"]: card for card in _FIXTURE_CARDS}
_WAVE2_NAMES = ("Putrid Warrior", "Orc General", "Mephitic Ooze", "Dripping Dead")


class Batch12Wave2CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "b12-w2-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "b12-w2.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "b12-w2",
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

    def _put_card(self, session, name: str, *, owner: str, zone: str, ref: str, tapped: bool = False) -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        engine = session.engine
        oid = f"b12w2-{ref}"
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

    def _assert_state_roundtrip(self, session) -> None:
        before_hash = authoritative_state_hash(session.engine.state)
        restored = GameState.from_dict(session.engine.state.to_dict())
        self.assertEqual(before_hash, authoritative_state_hash(restored))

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

    def test_b12w2_pinned_catalog_exact_parity(self):
        for name in _WAVE2_NAMES:
            with self.subTest(card=name):
                self._assert_matches_pinned_if_available(name)
                record = self.db.lookup(name, fuzzy=False)
                compiled = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual(compiled.status, "exact", compiled.material_residuals)
                self.assertEqual(compiled.material_residuals, ())
        # Negative guard: without regeneration-prohibition mechanic, prohibited destroy is rejected.
        self.assertEqual(
            damaged_creature_destroy_node_capabilities(
                effects=(damaged_creature_destroy_effect(regeneration_prohibited=True),),
                target_schema=None,
                mechanic_ids=("destroy",),
            ),
            (),
        )
        self.assertIn(
            "permanent.destroy.regeneration_prohibition",
            damaged_creature_destroy_node_capabilities(
                effects=(damaged_creature_destroy_effect(regeneration_prohibited=True),),
                target_schema=None,
                mechanic_ids=("destroy", "regeneration-prohibition"),
            ),
        )
        # Negative guard: modal wrapper registry includes normalized damage trigger events.
        self.assertIn("trigger-event-normalized-damage", FIXED_MODAL_WRAPPER_MECHANICS)

    def _pt(self, engine, card: CardInstance) -> tuple[int, int]:
        chars = engine._effective_card_data(card)
        return (int(chars["power"]), int(chars["toughness"]))

    def test_b12w2_putrid_warrior_both_modes_and_replay(self):
        for mode_id, expected_delta in (("mode_1", -1), ("mode_2", 1)):
            with self.subTest(mode=mode_id):
                session = self._make_game(1210 + (0 if mode_id == "mode_1" else 1), "Putrid Warrior")
                engine = session.engine
                warrior = self._put_card(session, "Putrid Warrior", owner="A", zone="battlefield", ref="pw-1")
                before_life = {seat: engine.state.players[seat].life for seat in ("A", "B", "C", "D")}

                resolve_damage_batch(
                    engine,
                    [
                        damage_proposal(
                            engine,
                            proposal_id=f"pw-{mode_id}",
                            actor="A",
                            source_ref=warrior.ref,
                            target="B",
                            amount=2,
                            combat=False,
                            reason="test_putrid_warrior",
                        )
                    ],
                )
                engine._stabilize()
                decision = engine.state.pending_decision
                if decision is not None and decision.kind != "priority":
                    self.assertIn("A", decision.actors)
                    res = session.act("pilot:A", {"action_id": "choose", "modes": [mode_id]})
                self.assertTrue(res.ok, res.summary)
                engine._stabilize()
                self.assertEqual(len(engine.state.stack), 1)
                self._drain_stack(session)

                # B took 2 damage from the hit; every seat gets expected_delta from Putrid Warrior.
                for seat in ("A", "B", "C", "D"):
                    dmg = -2 if seat == "B" else 0
                    self.assertEqual(
                        engine.state.players[seat].life,
                        before_life[seat] + dmg + expected_delta,
                    )
                self._assert_state_roundtrip(session)

    def test_b12w2_orc_general_pumps_all_other_orcs_and_rejects_bad_sacrifice(self):
        # Negative compiler guard: query excludes source and has no controller restriction.
        compiled = fixed_resolution_characteristics_effect_template(
            "Other Orc creatures get +1/+1 until end of turn.",
            source_name="Orc General",
            source_is_permanent=True,
            source_card_types=("creature",),
        )
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, _ = compiled
        self.assertEqual(template_id, "source-excluded-public-fixed-stats-eot-v1")
        self.assertIsNone(target_schema)
        self.assertIsNone(effects[0]["predicate"]["controller"])
        self.assertEqual(effects[0]["predicate"]["exclude_ref"], "$source.zone_object")
        self.assertEqual(effects[0]["predicate"]["subtypes_all"], ["orc"])

        session = self._make_game(1220, "Orc General")
        engine = session.engine
        general = self._put_card(session, "Orc General", owner="A", zone="battlefield", ref="og-1")
        own_orc = self._put_card(session, "Ironclaw Orcs", owner="A", zone="battlefield", ref="orc-a")
        own_goblin = self._put_card(session, "Raging Goblin", owner="A", zone="battlefield", ref="gob-a")
        opp_orc = self._put_card(session, "Ironclaw Orcs", owner="B", zone="battlefield", ref="orc-b")
        opp_bear = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="bear-b")

        ability_id = engine._activated_abilities(general)[0].ability_id
        action_id = f"activate:{general.ref}:{ability_id}"
        self.assertFalse(general.tapped)
        # Negative: cannot sacrifice a non-Orc/non-Goblin or Orc General itself (session rolls back atomically).
        engine._issue_priority("A")
        bad_self = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {"action_id": action_id, "source": general.ref, "ability": ability_id, "targets": [], "cost_cards": [general.ref]},
        )
        self.assertNotIn("Unknown or stale", bad_self.summary)
        self.assertNotIn("No pending capability", bad_self.summary)
        self.assertFalse(engine.state.cards[general.object_id].tapped, "failed self-sacrifice activation must not tap source")
        if not session.pending_principals():
            engine._issue_priority("A")
        bad_other = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {"action_id": action_id, "source": general.ref, "ability": ability_id, "targets": [], "cost_cards": [opp_bear.ref]},
        )
        self.assertNotIn("Unknown or stale", bad_other.summary)
        self.assertNotIn("No pending capability", bad_other.summary)
        self.assertFalse(engine.state.cards[general.object_id].tapped, "failed invalid-sacrifice activation must not tap source")

        # Positive: sacrifice own Goblin -> pumps both own and opponent's Orcs, excludes self and Bear.
        if not session.pending_principals():
            engine._issue_priority("A")
        ok = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": action_id, "source": general.ref, "ability": ability_id, "targets": [], "cost_cards": [own_goblin.ref]},
        )
        self._drain_stack(session)
        cards = engine.state.cards
        self.assertEqual(cards[own_goblin.object_id].zone, "graveyard")
        self.assertEqual(self._pt(engine, cards[own_orc.object_id]), (3, 3))
        self.assertEqual(self._pt(engine, cards[opp_orc.object_id]), (3, 3))
        self.assertEqual(self._pt(engine, cards[general.object_id]), (2, 2))
        self.assertEqual(self._pt(engine, cards[opp_bear.object_id]), (2, 2))
        self._assert_state_roundtrip(session)

        # Cleanup expires the +1/+1 pump.
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual(self._pt(engine, cards[own_orc.object_id]), (2, 2))
        self.assertEqual(self._pt(engine, cards[opp_orc.object_id]), (2, 2))

    def test_b12w2_mephitic_ooze_destroys_through_regeneration_and_scales_with_artifacts(self):
        session = self._make_game(1230, "Mephitic Ooze")
        engine = session.engine
        ooze = self._put_card(session, "Mephitic Ooze", owner="A", zone="battlefield", ref="ooze-1")
        self._put_card(session, "Sol Ring", owner="A", zone="battlefield", ref="sr-1")
        self._put_card(session, "Sol Ring", owner="A", zone="battlefield", ref="sr-2")
        self.assertEqual(self._pt(engine, ooze), (2, 5))

        # Noncombat damage must NOT trigger destruction.
        bear = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="bear-nc")
        create_regeneration_shield(engine, bear.ref, actor="B", reason="test_shield_nc", logical_object_id=bear.logical_object_id)
        resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine,
                    proposal_id="ooze-nc",
                    actor="A",
                    source_ref=ooze.ref,
                    target=bear.ref,
                    amount=1,
                    combat=False,
                    reason="test_ooze_noncombat",
                )
            ],
        )
        engine._stabilize()
        self.assertEqual(len(engine.state.stack), 0)
        self.assertEqual(bear.zone, "battlefield")

        # Combat damage destroys a creature even with an active regeneration shield.
        skeleton = self._put_card(session, "Drudge Skeletons", owner="B", zone="battlefield", ref="skel-c")
        create_regeneration_shield(engine, skeleton.ref, actor="B", reason="test_shield_c", logical_object_id=skeleton.logical_object_id)
        resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine,
                    proposal_id="ooze-c",
                    actor="A",
                    source_ref=ooze.ref,
                    target=skeleton.ref,
                    amount=1,
                    combat=True,
                    reason="test_ooze_combat",
                )
            ],
        )
        engine._stabilize()
        self.assertEqual(len(engine.state.stack), 1)
        self._drain_stack(session)
        self.assertEqual(skeleton.zone, "graveyard")
        self._assert_state_roundtrip(session)

    def test_b12w2_dripping_dead_cannot_block_and_destroys_without_regeneration(self):
        session = self._make_game(1240, "Dripping Dead")
        engine = session.engine
        dead = self._put_card(session, "Dripping Dead", owner="A", zone="battlefield", ref="dd-1")
        attacker = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="bear-atk")
        # Negative: Dripping Dead cannot block.
        allowed, _ = engine._can_block(attacker, dead)
        self.assertFalse(allowed)

        # Positive: Combat damage destroys target creature through regeneration shield.
        target = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="bear-dd")
        create_regeneration_shield(engine, target.ref, actor="B", reason="test_shield_dd", logical_object_id=target.logical_object_id)
        resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine,
                    proposal_id="dd-c",
                    actor="A",
                    source_ref=dead.ref,
                    target=target.ref,
                    amount=1,
                    combat=True,
                    reason="test_dd_combat",
                )
            ],
        )
        engine._stabilize()
        self.assertEqual(len(engine.state.stack), 1)
        self._drain_stack(session)
        self.assertEqual(target.zone, "graveyard")
        self._assert_state_roundtrip(session)


if __name__ == "__main__":
    unittest.main()
