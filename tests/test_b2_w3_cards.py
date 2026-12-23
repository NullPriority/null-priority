from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import keep_all, make_session, pass_current
from quorune.carddb import CardDatabase
from quorune.compiler.affected_player_discard_templates import damage_player_discard_result
from quorune.compiler.fixed_counter_trigger_nodes import fixed_counter_trigger_binding
from quorune.compiler.public_history_conditions import fixed_public_history_condition
from quorune.compiler.scheduled_player_triggers import scheduled_player_binding_spec
from quorune.compiler.spell_cast_predicates import fixed_spell_cast_binding_spec
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.deck import DeckDefinition, DeckEntry
from quorune.projection import ProjectionCursor
from quorune.model import CardInstance, GameState
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.affected_player_discard_capability_shapes import (
    fixed_context_player_discard_node_capabilities,
)
from quorune.rules.capabilities import load_default_capability_registry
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
        "released_at": "2004-10-01",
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
        "released_at": "1993-08-05",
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
        "released_at": "1993-08-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "095d9719-0db6-43de-8e4f-a0035a4c65ed",
        "name": "Melek, Izzet Paragon",
        "mana_cost": "{4}{U}{R}",
        "cmc": 6.0,
        "type_line": "Legendary Creature — Weird Wizard",
        "oracle_text": (
            "Play with the top card of your library revealed.\n"
            "You may cast instant and sorcery spells from the top of your library.\n"
            "Whenever you cast an instant or sorcery spell from your library, copy it. "
            "You may choose new targets for the copy."
        ),
        "power": "2",
        "toughness": "4",
        "colors": ["R", "U"],
        "color_identity": ["R", "U"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2013-05-03",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "97332d4e-a55c-4e4f-9040-bf426a7c8e39",
        "name": "Liliana's Reaver",
        "mana_cost": "{2}{B}{B}",
        "cmc": 4.0,
        "type_line": "Creature — Zombie",
        "oracle_text": (
            "Deathtouch\n"
            "Whenever this creature deals combat damage to a player, that player discards a card "
            "and you create a tapped 2/2 black Zombie creature token."
        ),
        "power": "4",
        "toughness": "3",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": ["Deathtouch"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2013-07-19",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "038a8b6b-4529-4e06-bdff-9ee7ba291776",
        "name": "Patron of the Nezumi",
        "mana_cost": "{5}{B}{B}",
        "cmc": 7.0,
        "type_line": "Legendary Creature — Spirit",
        "oracle_text": (
            "Rat offering (You may cast this spell any time you could cast an instant by sacrificing "
            "a Rat and paying the difference in mana costs between this and the sacrificed Rat. "
            "Mana cost includes color.)\n"
            "Whenever a permanent is put into an opponent's graveyard, that player loses 1 life."
        ),
        "power": "6",
        "toughness": "6",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": ["Offering"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2005-02-04",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "abd9ed47-e3ef-40f3-9c18-769228e68792",
        "name": "Titan Hunter",
        "mana_cost": "{4}{B}",
        "cmc": 5.0,
        "type_line": "Creature — Human Warrior",
        "oracle_text": (
            "At the beginning of each player's end step, if no creatures died this turn, "
            "this creature deals 4 damage to that player.\n"
            "{1}{B}, Sacrifice a creature: You gain 4 life."
        ),
        "power": "4",
        "toughness": "5",
        "colors": ["B"],
        "color_identity": ["B"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2020-04-17",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w3-0000-0000-0000-000000009001",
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
        "released_at": "1993-08-05",
        "legalities": {"commander": "legal"},
    },
]


class Batch2Wave3CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "b2-w3-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "b2-w3.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "b2-w3",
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

    def _put_card(self, session, name: str, *, owner: str, zone: str, ref: str, controller: str | None = None) -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        engine = session.engine
        oid = f"b2w3-{ref}"
        card = CardInstance(
            object_id=oid,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=owner,
            controller=controller or owner,
            zone=zone,
            ref=ref,
        )
        engine.state.cards[oid] = card
        engine.state.players[card.controller if zone == "battlefield" else owner].zones[zone].append(oid)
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

    def test_all_four_wave3_cards_compile_exact_and_match_pinned(self) -> None:
        expected = [
            "Melek, Izzet Paragon",
            "Liliana's Reaver",
            "Patron of the Nezumi",
            "Titan Hunter",
        ]
        for name in expected:
            with self.subTest(card=name):
                self._assert_matches_pinned_if_available(name)
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)

    def test_melek_copies_only_library_instant_or_sorcery_and_roundtrips(self) -> None:
        # Negative grammar checks.
        self.assertIsNone(
            fixed_spell_cast_binding_spec("Whenever you cast a creature spell from your library, copy it.")
        )
        self.assertIsNone(
            fixed_spell_cast_binding_spec("Whenever you cast an instant or sorcery spell from a library, copy it.")
        )

        # Positive runtime: instant cast from top of library triggers Melek copy and deals 6 total damage.
        session = self._make_game(37101, "Melek, Izzet Paragon", "Lightning Bolt")
        engine = session.engine
        self._put_card(session, "Melek, Izzet Paragon", owner="A", zone="battlefield", ref="melek-1")
        bolt_top = self._put_card(session, "Lightning Bolt", owner="A", zone="library", ref="bolt-top")
        bolt_hand = self._put_card(session, "Lightning Bolt", owner="A", zone="hand", ref="bolt-hand")
        bear_top = self._put_card(session, "Grizzly Bears", owner="A", zone="library", ref="bear-top")

        lib = engine.state.players["A"].zones["library"]
        lib.remove(bolt_top.object_id)
        lib.append(bolt_top.object_id)
        engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0}

        before_b = engine.state.players["B"].life
        before_c = engine.state.players["C"].life
        engine._cast("A", {"card": bolt_top.ref, "from": "library", "targets": ["B"]})
        # Original spell + Melek triggered ability on the stack.
        self.assertEqual(2, len(engine.state.stack))
        self._assert_state_roundtrip(session)
        self._drain_stack(session)
        # Melek offers optional new target for the copy; redirect the copy to C!
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        res = session.act("pilot:A", {"action_id": "choose", "targets": ["C"]})
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(session)
        self.assertEqual(before_b - 3, engine.state.players["B"].life)
        self.assertEqual(before_c - 3, engine.state.players["C"].life)

        # Negative: instant cast from hand must NOT trigger Melek (only 3 damage).
        engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0}
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine._cast("A", {"card": bolt_hand.ref, "targets": ["B"]})
        self.assertEqual(1, len(engine.state.stack))
        self._drain_stack(session)
        self.assertEqual(before_b - 6, engine.state.players["B"].life)

        # Negative: creature card on top of library is NOT granted cast permission by Melek.
        lib.remove(bear_top.object_id)
        lib.append(bear_top.object_id)
        engine.state.players["A"].mana_pool = {"W": 0, "U": 0, "B": 0, "R": 0, "G": 2, "C": 0}
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        with self.assertRaises(Exception):
            engine._cast("A", {"card": bear_top.ref, "from": "library"})
        self.assertEqual("library", engine.state.cards[bear_top.object_id].zone)
        self._assert_state_roundtrip(session)

    def test_lilianas_reaver_private_discard_and_tapped_zombie_token(self) -> None:
        # Negative capability guard: extra unexpected token fields must fail closed.
        binding = fixed_counter_trigger_binding(
            "Whenever this creature deals combat damage to a player, that player discards a card "
            "and you create a tapped 2/2 black Zombie creature token.",
            card_name="Liliana's Reaver",
        )
        self.assertIsNotNone(binding)
        (_, effects, ts, mechs), _ = damage_player_discard_result(binding, binding.body)
        tampered = (effects[0], {**effects[1], "attacking": True})
        self.assertEqual(
            (),
            fixed_context_player_discard_node_capabilities(
                effects=tampered, target_schema=ts, mechanic_ids=mechs
            ),
        )

        # Positive runtime + privacy check.
        session = self._make_game(35801, "Liliana's Reaver")
        engine = session.engine
        reaver = self._put_card(session, "Liliana's Reaver", owner="A", zone="battlefield", ref="reaver-1")
        b_hand_card = self._put_card(session, "Grizzly Bears", owner="B", zone="hand", ref="b-bear-1")
        c_tokens_before = list(engine.state.players["A"].zones["battlefield"])

        # Noncombat damage must NOT trigger.
        resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine,
                    proposal_id="reaver-noncombat",
                    actor="A",
                    source_ref=reaver.ref,
                    target="B",
                    amount=4,
                    combat=False,
                    reason="test noncombat",
                )
            ],
        )
        self.assertEqual([], engine.state.stack)

        # Combat damage MUST trigger.
        resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine,
                    proposal_id="reaver-combat",
                    actor="A",
                    source_ref=reaver.ref,
                    target="B",
                    amount=4,
                    combat=True,
                    reason="test combat",
                )
            ],
        )
        engine._stabilize()
        self.assertEqual(1, len(engine.state.stack))
        engine._issue_priority("A")
        self._drain_stack(session)

        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual(("B",), tuple(decision.actors))
        self.assertEqual(["B"], list(decision.payload_by_actor))
        self.assertNotIn("A", decision.payload_by_actor)
        self.assertNotIn("C", decision.payload_by_actor)
        self.assertIn(b_hand_card.ref, json.dumps(session.projector.packet("pilot:B", ProjectionCursor(), force_full=True)))
        self.assertNotIn(b_hand_card.ref, json.dumps(session.projector.packet("pilot:C", ProjectionCursor(), force_full=True)))
        self._assert_state_roundtrip(session)

        # Choose discard for B (note: B has one card in hand).
        res = session.act("pilot:B", {"action_id": "choose", "cards": [b_hand_card.ref]})
        self.assertTrue(res.ok, res.summary)
        self._drain_stack(session)

        self.assertEqual("graveyard", engine.state.cards[b_hand_card.object_id].zone)
        new_permanents = [
            engine.state.cards[oid]
            for oid in engine.state.players["A"].zones["battlefield"]
            if oid not in c_tokens_before
        ]
        self.assertEqual(1, len(new_permanents))
        zombie = new_permanents[0]
        self.assertTrue(zombie.is_token)
        self.assertTrue(zombie.tapped)
        self.assertEqual("Zombie Token", zombie.printed_name)
        self._assert_state_roundtrip(session)

    def test_patron_of_the_nezumi_charges_owner_and_ignores_self_or_discard(self) -> None:
        session = self._make_game(39001, "Patron of the Nezumi")
        engine = session.engine
        self._put_card(session, "Patron of the Nezumi", owner="A", zone="battlefield", ref="patron-1")
        # Stolen permanent: owned by B, controlled by A!
        stolen = self._put_card(
            session, "Grizzly Bears", owner="B", controller="A", zone="battlefield", ref="stolen-b"
        )
        own = self._put_card(session, "Grizzly Bears", owner="A", zone="battlefield", ref="own-a")
        b_hand = self._put_card(session, "Grizzly Bears", owner="B", zone="hand", ref="b-discard")

        life_a = engine.state.players["A"].life
        life_b = engine.state.players["B"].life

        # Own permanent dying must NOT trigger.
        engine.move_card(own.object_id, "graveyard", reason="destroy", semantic_events=True)
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        self.assertEqual([], engine.state.stack)

        # Card discarded from opponent's hand (not a permanent) must NOT trigger.
        engine.move_card(b_hand.object_id, "graveyard", reason="discard", semantic_events=True)
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        self.assertEqual([], engine.state.stack)

        # Stolen permanent owned by B put into B's graveyard MUST charge B (owner), NOT A (controller).
        engine.move_card(stolen.object_id, "graveyard", reason="destroy", semantic_events=True)
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        self.assertEqual(1, len(engine.state.stack))
        self._drain_stack(session)
        self.assertEqual(life_a, engine.state.players["A"].life)
        self.assertEqual(life_b - 1, engine.state.players["B"].life)
        self._assert_state_roundtrip(session)

        # Token permanent owned by B put into B's graveyard MUST also trigger (uses permanent.graveyard).
        token_oid = "b2w3-b-token"
        bear_record = self.db.lookup("Grizzly Bears", fuzzy=False)
        token = CardInstance(
            object_id=token_oid,
            oracle_id=bear_record.oracle_id,
            printed_name="Bear Token",
            owner="B",
            controller="B",
            zone="battlefield",
            ref="b-token",
            is_token=True,
        )
        engine.state.cards[token_oid] = token
        engine.state.players["B"].zones["battlefield"].append(token_oid)
        engine._reset_zone_change(token, "battlefield")
        engine.move_card(token_oid, "graveyard", reason="destroy", semantic_events=True)
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        self.assertEqual(1, len(engine.state.stack))
        self._drain_stack(session)
        self.assertEqual(life_b - 2, engine.state.players["B"].life)
        self._assert_state_roundtrip(session)

    def test_titan_hunter_end_step_intervening_if_and_closed_scope(self) -> None:
        # Negative grammar checks: only "each player's end step" is admitted, not opponent/other.
        self.assertIsNone(
            scheduled_player_binding_spec(
                "At the beginning of each opponent's end step, this creature deals 4 damage to that player."
            )
        )
        self.assertIsNotNone(fixed_public_history_condition("no creatures died this turn"))

        # Positive runtime: end step with no creature deaths deals 4 to active player B.
        session = self._make_game(45501, "Titan Hunter")
        engine = session.engine
        self._put_card(session, "Titan Hunter", owner="A", zone="battlefield", ref="hunter-1")
        engine.state.active_player = "B"
        life_b = engine.state.players["B"].life

        engine.state.pending_decision = None
        engine.permissions.invalidate_current()
        engine._enter_step(phase="ending", step="end_step", active="B")
        self.assertEqual(1, len(engine.state.stack))
        self._drain_stack(session)
        self.assertEqual(life_b - 4, engine.state.players["B"].life)
        self._assert_state_roundtrip(session)

        # Intervening-if recheck on resolution: if a creature dies while trigger is on stack, 0 damage!
        victim = self._put_card(session, "Grizzly Bears", owner="B", zone="battlefield", ref="victim-1")
        engine.state.pending_decision = None
        engine.permissions.invalidate_current()
        engine._enter_step(phase="ending", step="end_step", active="B")
        self.assertEqual(1, len(engine.state.stack))
        engine.move_card(victim.object_id, "graveyard", reason="destroy", semantic_events=True)
        engine.permissions.invalidate_current()
        engine._grant_priority("B")
        self._drain_stack(session)
        self.assertEqual(life_b - 4, engine.state.players["B"].life)

        # Negative runtime: end step AFTER a creature died this turn must NOT trigger.
        engine.state.pending_decision = None
        engine.permissions.invalidate_current()
        engine._enter_step(phase="ending", step="end_step", active="B")
        self.assertEqual([], engine.state.stack)
        self.assertEqual(life_b - 4, engine.state.players["B"].life)
        self._assert_state_roundtrip(session)


if __name__ == "__main__":
    unittest.main()
