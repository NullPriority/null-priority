from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import unittest

from quorune.compiler.fixed_library_selection_templates import fixed_library_selection_effect_template
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor
from quorune.rules.library_selection_capability_shapes import (
    revealed_top_hand_life_effect,
    validate_revealed_top_hand_life,
)
from native_database_fixture import native_database_teardown
from tests.engine_card_fixture_support import assert_matches_pinned_if_available, drain_stack_until_choice, make_card_suite_game, put_named_card, setup_inline_card_suite_cls
from runtime_assertion_support import assert_state_dict_roundtrip_hash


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
        "oracle_id": "74fedfc4-3eb7-4845-9d3e-9d5243a0062a",
        "name": "Court Hussar",
        "mana_cost": "{2}{U}",
        "cmc": 3.0,
        "type_line": "Creature — Vedalken Knight",
        "oracle_text": (
            "Vigilance\n"
            "When this creature enters, look at the top three cards of your library, "
            "then put one of them into your hand and the rest on the bottom of your library in any order.\n"
            "When this creature enters, sacrifice it unless {W} was spent to cast it."
        ),
        "power": "1",
        "toughness": "3",
        "colors": ["U"],
        "color_identity": ["U", "W"],
        "keywords": ["Vigilance"],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2006-05-05",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "be5a65fd-0d06-4771-bee7-0e42cc9871da",
        "name": "Augury Adept",
        "mana_cost": "{1}{W/U}{W/U}",
        "cmc": 3.0,
        "type_line": "Creature — Kithkin Wizard",
        "oracle_text": (
            "Whenever this creature deals combat damage to a player, reveal the top card of your library "
            "and put that card into your hand. You gain life equal to its mana value."
        ),
        "power": "2",
        "toughness": "2",
        "colors": ["U", "W"],
        "color_identity": ["U", "W"],
        "keywords": [],
        "produced_mana": [],
        "layout": "normal",
        "released_at": "2008-05-02",
        "legalities": {"commander": "legal"},
    },
    {
        "oracle_id": "b2w4-0000-0000-0000-000000000006",
        "name": "Craw Wurm",
        "mana_cost": "{4}{G}{G}",
        "cmc": 6.0,
        "type_line": "Creature — Wurm",
        "oracle_text": "",
        "power": "6",
        "toughness": "4",
        "colors": ["G"],
        "color_identity": ["G"],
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
        "oracle_id": "b2w4-0000-0000-0000-000000009001",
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


class Batch2Wave4CardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import json
        import tempfile
        from pathlib import Path
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        fixture_path = root / "b2-w4-cards.json"
        fixture_path.write_text(
            json.dumps({"schema_version": 1, "cards": _FIXTURE_CARDS}),
            encoding="utf-8",
        )
        db_path = root / "b2-w4.sqlite3"
        build_fixture_database([fixture_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "b2-w4",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 99)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute='_tmpdir')

    def _assert_matches_pinned_if_available(self, name: str) -> None:
        assert_matches_pinned_if_available(
            self,
            self.db.lookup(name, fuzzy=False),
            fields=("oracle_id", "mana_cost", "type_line", "oracle_text"),
        )

    def _make_game(self, seed: int, *records):
        return make_card_suite_game(
            self.db,
            self.deck,
            self.registry,
            seed,
            *records,
        )

    def _put_card(self, session, name: str, *, owner: str, zone: str, ref: str) -> CardInstance:
        return put_named_card(session, "b2w4", self.db.lookup(name, fuzzy=False), owner=owner, zone=zone, ref=ref)

    def _assert_state_roundtrip(self, session) -> None:
        assert_state_dict_roundtrip_hash(self, session)

    def _drain_stack(self, session) -> None:
        drain_stack_until_choice(session)

    def test_b2w4_court_hussar_and_augury_adept_compile_exact_and_match_pinned(self) -> None:
        for name in ("Court Hussar", "Augury Adept"):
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

    def test_b2w4_court_hussar_private_top_three_selection_and_white_mana_check(self) -> None:
        # Negative grammar check: ", then" must still reject unrepresented selections.
        self.assertIsNone(
            fixed_library_selection_effect_template(
                "Look at the top three cards of your library, then draw a card."
            )
        )

        # Positive runtime: cast Court Hussar spending {W}{U}{U} -> keeps Hussar and picks 1 of top 3 privately.
        session = self._make_game(48101, self.db.lookup("Court Hussar", fuzzy=False))
        engine = session.engine
        hussar = self._put_card(session, "Court Hussar", owner="A", zone="hand", ref="hussar-w")
        top1 = self._put_card(session, "Craw Wurm", owner="A", zone="library", ref="top-wurm")
        top2 = self._put_card(session, "Grizzly Bears", owner="A", zone="library", ref="top-bear")
        top3 = self._put_card(session, "Plains", owner="A", zone="library", ref="top-plains")
        lib = engine.state.players["A"].zones["library"]
        for c in (top1, top2, top3):
            lib.remove(c.object_id)
        # Library top is the last element; put top1 on very top, then top2, then top3.
        lib.extend([top3.object_id, top2.object_id, top1.object_id])

        engine.state.players["A"].mana_pool = {"W": 1, "U": 2, "B": 0, "R": 0, "G": 0, "C": 0}
        engine._cast("A", {"card": hussar.ref})
        self._drain_stack(session)
        # Order the two ETB triggers bottom-to-top (look-top-3 on top so it resolves first, then sacrifice-unless-{W}).
        decision = engine.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("trigger.order", decision.kind)
        triggers = decision.payload_by_actor["A"]["triggers"]
        self.assertEqual(2, len(triggers))
        order_res = session.act("pilot:A", {"action_id": "order", "order": [t["id"] for t in reversed(triggers)]})
        self.assertTrue(order_res.ok, order_res.summary)
        self._drain_stack(session)

        decision = engine.state.pending_decision
        self.assertEqual("battlefield", engine.state.cards[hussar.object_id].zone)
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.choice", decision.kind)
        self.assertEqual(("A",), tuple(decision.actors))
        # Privacy check: opponent C must NOT see the looked-at cards.
        c_packet = json.dumps(session.projector.packet("pilot:C", ProjectionCursor(), force_full=True))
        for ref in (top1.ref, top2.ref, top3.ref):
            self.assertNotIn(ref, c_packet)
        self._assert_state_roundtrip(session)

        res = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"hand": [top1.ref], "bottom": [top2.ref, top3.ref]},
            },
        )
        self._drain_stack(session)

        self.assertEqual("battlefield", engine.state.cards[hussar.object_id].zone)
        self.assertEqual("hand", engine.state.cards[top1.object_id].zone)
        self.assertEqual("library", engine.state.cards[top2.object_id].zone)
        self.assertEqual("library", engine.state.cards[top3.object_id].zone)
        self._assert_state_roundtrip(session)

        # Negative runtime: casting Court Hussar WITHOUT {W} sacrifices it!
        hussar2 = self._put_card(session, "Court Hussar", owner="A", zone="hand", ref="hussar-no-w")
        engine.state.players["A"].mana_pool = {"W": 0, "U": 3, "B": 0, "R": 0, "G": 0, "C": 0}
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine._cast("A", {"card": hussar2.ref})
        self._drain_stack(session)
        for _ in range(6):
            decision = engine.state.pending_decision
            if decision is not None and decision.kind == "trigger.order":
                trigs = decision.payload_by_actor["A"]["triggers"]
                res = session.act("pilot:A", {"action_id": "order", "order": [t["id"] for t in trigs]})
                self.assertTrue(res.ok, res.summary)
            elif decision is not None and decision.kind == "semantic.choice":
                cands = [
                    engine.state.cards[oid].ref
                    for oid in reversed(engine.state.players["A"].zones["library"][-3:])
                ]
                res = scenario.accepted_action(self, session.act,
                    "pilot:A",
                    {"action_id": "choose", "cards": {"hand": [cands[0]], "bottom": cands[1:]}},
                )
            self._drain_stack(session)
            if not engine.state.stack:
                break
        self.assertEqual("graveyard", engine.state.cards[hussar2.object_id].zone)
        self._assert_state_roundtrip(session)

    def test_b2w4_augury_adept_reveals_top_card_and_gains_mana_value_life(self) -> None:
        # Negative validation checks: reject dicts with both life_loss and life_gain, or extra keys.
        self.assertFalse(validate_revealed_top_hand_life(revealed_top_hand_life_effect(gain=False)))
        self.assertTrue(validate_revealed_top_hand_life(revealed_top_hand_life_effect(gain=True)))
        with self.assertRaises(ValueError):
            validate_revealed_top_hand_life(
                {**revealed_top_hand_life_effect(gain=False), "life_gain": "revealed_top_mana_value"}
            )
        with self.assertRaises(ValueError):
            validate_revealed_top_hand_life(
                {**revealed_top_hand_life_effect(gain=True), "extra": 1}
            )

        session = self._make_game(55901, self.db.lookup("Augury Adept", fuzzy=False))
        engine = session.engine
        adept = self._put_card(session, "Augury Adept", owner="A", zone="battlefield", ref="adept-1")
        wurm = self._put_card(session, "Craw Wurm", owner="A", zone="library", ref="top-mv6")
        land = self._put_card(session, "Plains", owner="A", zone="library", ref="top-mv0")
        lib = engine.state.players["A"].zones["library"]
        lib.remove(wurm.object_id)
        lib.remove(land.object_id)
        lib.extend([land.object_id, wurm.object_id])

        life_a = engine.state.players["A"].life

        # Negative runtime: noncombat damage must NOT trigger Augury Adept.
        resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine,
                    proposal_id="adept-noncombat",
                    actor="A",
                    source_ref=adept.ref,
                    target="B",
                    amount=2,
                    combat=False,
                    reason="noncombat",
                )
            ],
        )
        engine._stabilize()
        self.assertEqual([], engine.state.stack)
        self.assertEqual(life_a, engine.state.players["A"].life)

        # Positive runtime: combat damage reveals Craw Wurm (MV 6), moves to hand, gains 6 life!
        resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine,
                    proposal_id="adept-combat-1",
                    actor="A",
                    source_ref=adept.ref,
                    target="B",
                    amount=2,
                    combat=True,
                    reason="combat",
                )
            ],
        )
        engine._stabilize()
        self.assertEqual(1, len(engine.state.stack))
        self._drain_stack(session)
        self.assertEqual("hand", engine.state.cards[wurm.object_id].zone)
        self.assertEqual(life_a + 6, engine.state.players["A"].life)
        # Public reveal: opponent C's view shows the revealed card in A's hand/events.
        self.assertTrue(wurm.revealed_to)
        self._assert_state_roundtrip(session)

        # Second combat hit reveals Plains (MV 0): moves to hand, gains 0 life.
        resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine,
                    proposal_id="adept-combat-2",
                    actor="A",
                    source_ref=adept.ref,
                    target="B",
                    amount=2,
                    combat=True,
                    reason="combat",
                )
            ],
        )
        engine._stabilize()
        self._drain_stack(session)
        self.assertEqual("hand", engine.state.cards[land.object_id].zone)
        self.assertEqual(life_a + 6, engine.state.players["A"].life)
        self._assert_state_roundtrip(session)


if __name__ == "__main__":
    unittest.main()
