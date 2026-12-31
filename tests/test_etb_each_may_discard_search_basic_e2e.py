"""Focused unit and E2E tests for ETB each-player optional discard then basic-land search.

Covers:
- Borderland Explorer (65bc4f8a-3226-4648-862b-3f62736ff1ae)
- WotC ruling (2016-08-23):
  - Players decide whether to discard in APNAP turn order.
  - Later players know whether earlier players chose to discard (boolean only),
    never which card was chosen.
  - All chosen discards are revealed and discarded simultaneously.
  - Only players who actually discarded a card this way may search for a basic land.
  - All searched basic land cards are revealed simultaneously, put into hand, then shuffled.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.etb_each_may_discard_search_basic_templates import (
    etb_each_may_discard_search_basic_body_template,
    etb_each_may_discard_search_basic_template,
)
from quorune.rules import etb_each_may_discard_search_basic as owner
from quorune.rules.capabilities import load_default_capability_registry

CARD_NAME = "Borderland Explorer"
CARD_ORACLE_ID = "65bc4f8a-3226-4648-862b-3f62736ff1ae"
PRINTED_ETB_LINE = (
    "When this creature enters, each player may discard a card. "
    "Each player who discarded a card this way may search their library for a "
    "basic land card, reveal it, put it into their hand, then shuffle."
)
LEGACY_ETB_LINE = (
    "When this creature enters the battlefield, each player may discard a card. "
    "Each player who discarded a card this way may search their library for a "
    "basic land card, reveal it, put it into their hand, then shuffle their library."
)
BODY_LINE = (
    "each player may discard a card. "
    "Each player who discarded a card this way may search their library for a "
    "basic land card, reveal it, put it into their hand, then shuffle."
)


class EtbEachMayDiscardSearchBasicUnitTests(unittest.TestCase):
    def test_template_matching_and_fail_closed(self) -> None:
        compiled = etb_each_may_discard_search_basic_template(
            PRINTED_ETB_LINE,
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (owner.etb_each_may_discard_search_basic_effect(controller="$controller", card_filter="basic_land"),),
        )

        # Legacy phrasing and body template both compile identically.
        self.assertEqual(
            etb_each_may_discard_search_basic_template(LEGACY_ETB_LINE, source_is_permanent=True),
            compiled,
        )
        self.assertEqual(
            etb_each_may_discard_search_basic_body_template(BODY_LINE, source_is_permanent=True),
            compiled,
        )

        # Fail closed on non-permanent sources and near-miss texts.
        self.assertIsNone(
            etb_each_may_discard_search_basic_template(PRINTED_ETB_LINE, source_is_permanent=False)
        )
        self.assertIsNone(
            etb_each_may_discard_search_basic_template(PRINTED_ETB_LINE, source_is_permanent=None)
        )
        for bad_line in (
            # Mandatory discard instead of optional
            "When this creature enters, each player discards a card. Each player who discarded a card this way may search their library for a basic land card, reveal it, put it into their hand, then shuffle.",
            # Restricted player scope
            "When this creature enters, each opponent may discard a card. Each player who discarded a card this way may search their library for a basic land card, reveal it, put it into their hand, then shuffle.",
            # Non-basic land filter
            "When this creature enters, each player may discard a card. Each player who discarded a card this way may search their library for a land card, reveal it, put it into their hand, then shuffle.",
            # Wrong destination
            "When this creature enters, each player may discard a card. Each player who discarded a card this way may search their library for a basic land card, reveal it, put it onto the battlefield tapped, then shuffle.",
            # Missing shuffle
            "When this creature enters, each player may discard a card. Each player who discarded a card this way may search their library for a basic land card, reveal it, and put it into their hand.",
            # Trailing clause
            PRINTED_ETB_LINE + " You gain 1 life.",
        ):
            self.assertIsNone(
                etb_each_may_discard_search_basic_template(bad_line, source_is_permanent=True),
                f"Expected fail-closed rejection for: {bad_line!r}",
            )

    def test_capabilities_reused_and_trusted_all_profiles(self) -> None:
        reg = load_default_capability_registry()
        for profile in ("traditional", "commander_duel", "commander_review"):
            missing = [
                cap
                for cap in owner.DEPENDENCIES
                if profile not in (reg.capability(cap).get("supported_profiles") or ())
            ]
            self.assertEqual(missing, [], f"Missing trusted capabilities for {profile}: {missing}")
        self.assertEqual(len(owner.DEPENDENCIES), 7)

        eff = owner.etb_each_may_discard_search_basic_effect()
        self.assertEqual(
            owner.etb_each_may_discard_search_basic_node_capabilities((eff,), None, None),
            owner.DEPENDENCIES,
        )
        self.assertEqual(
            owner.etb_each_may_discard_search_basic_node_capabilities((eff,), {"count": 1}, None),
            (),
        )
        self.assertEqual(
            owner.etb_each_may_discard_search_basic_runtime_dependencies(
                SimpleNamespace(
                    coverage=(owner.MECHANIC,),
                    effects=(eff,),
                    handlers=(),
                    target_schema=None,
                    cost_schema=None,
                    trigger_limit=None,
                    event=owner.EVENT,
                    active_zone=owner.ACTIVE_ZONE,
                    event_condition={"field": "card", "op": "eq", "value": "$source.ref"},
                )
            ),
            owner.DEPENDENCIES,
        )
        with self.assertRaises(ValueError):
            owner.etb_each_may_discard_search_basic_runtime_dependencies(
                SimpleNamespace(
                    coverage=(owner.MECHANIC,),
                    effects=(eff,),
                    handlers=(),
                    target_schema=None,
                    cost_schema=None,
                    trigger_limit=None,
                    event="resolve",
                    active_zone="stack",
                    event_condition=None,
                )
            )


class EtbEachMayDiscardSearchBasicE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "ETB each may discard search basic E2E",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Forest", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _fixture(self) -> InheritedNativeFixture:
        fixture = InheritedNativeFixture()
        fixture.db = self.db
        fixture.registry = self.registry
        fixture.deck = self.deck
        fixture.assertTrue = self.assertTrue
        fixture.assertEqual = self.assertEqual
        return fixture

    def _pass_priority_until_choice_or_empty(self, game) -> str | None:
        for _ in range(40):
            pending = game.state.pending_decision
            if pending is None:
                return None
            if pending.kind == "semantic.choice":
                return pending.kind
            if pending.kind != "priority":
                return pending.kind
            principal = game.pending_principals()[0]
            pkt = game.packet(principal, full=True)
            pass_act = find_legal_action(pkt, action_id="pass")
            self.assertIsNotNone(pass_act, f"Missing pass action for {principal}")
            res = game.act(principal, {"action_id": pass_act["id"]})
            self.assertTrue(res.ok, res.summary)
        self.fail("Exceeded priority pass limit waiting for choice or stack resolution")

    def _choice_action(self, pkt: dict) -> dict:
        actions = list((pkt.get("decision") or {}).get("legal_actions") or ())
        self.assertTrue(actions, f"Expected semantic.choice legal_actions in {pkt.get('decision')!r}")
        return dict(actions[0])

    def _cast_from_hand(self, fixture, game, seat: str, card_ref: str, *, mana: dict[str, int]) -> None:
        fixture.prepare(game, actor=seat, active="A", mana=mana)
        pkt = game.packet(f"pilot:{seat}", full=True)
        cast_act = find_legal_action(pkt, action_id=f"cast:{card_ref}")
        self.assertIsNotNone(cast_act, f"Missing cast:{card_ref} in legal['actions'] for {seat}")
        res = game.act(f"pilot:{seat}", {"action_id": cast_act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)

    def test_borderland_explorer_apnap_privacy_reveal_search_shuffle_rollback_replay(self) -> None:
        card_rec = require_catalog_card(self, self.db, CARD_NAME)
        self.assertEqual(card_rec.oracle_id, CARD_ORACLE_ID)
        card_text = card_rec.raw.get("printed_text") or card_rec.oracle_text
        self.assertIsNotNone(
            etb_each_may_discard_search_basic_template(card_text, source_is_permanent=True)
        )

        fixture = self._fixture()
        game = fixture.session(65048623)
        explorer = fixture.add(game.engine, card_rec.name, seat="A", zone="hand", ref="borderland-explorer-src")

        # Unique privacy sentinels in hands and libraries.
        hand_a_sentinel = make_unique_sentinel("borderland-explorer", "hand-a")
        hand_b_sentinel = make_unique_sentinel("borderland-explorer", "hand-b")
        hand_c_sentinel = make_unique_sentinel("borderland-explorer", "hand-c")
        lib_a_basic = make_unique_sentinel("borderland-explorer", "lib-a-basic")
        lib_a_nonbasic = make_unique_sentinel("borderland-explorer", "lib-a-nonbasic")
        lib_c_basic = make_unique_sentinel("borderland-explorer", "lib-c-basic")
        lib_c_hidden = make_unique_sentinel("borderland-explorer", "lib-c-hidden")

        card_hand_a = fixture.add(game.engine, "Grizzly Bears", seat="A", zone="hand", ref=hand_a_sentinel)
        card_hand_b = fixture.add(game.engine, "Plains", seat="B", zone="hand", ref=hand_b_sentinel)
        card_hand_c = fixture.add(game.engine, "Mountain", seat="C", zone="hand", ref=hand_c_sentinel)
        # Seat D has empty hand -> must be skipped automatically.
        for oid in list(game.state.players["D"].zones["hand"]):
            d_card = game.state.cards[oid]
            game.state.players["D"].zones["hand"].remove(oid)
            d_card.zone = "library"
            game.state.players["D"].zones["library"].append(oid)

        basic_a = fixture.add(game.engine, "Forest", seat="A", zone="library", ref=lib_a_basic)
        fixture.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref=lib_a_nonbasic)
        basic_c = fixture.add(game.engine, "Island", seat="C", zone="library", ref=lib_c_basic)
        fixture.add(game.engine, "Swamp", seat="C", zone="library", ref=lib_c_hidden)
        fixture.checkpoint(game)

        # Baseline privacy before casting.
        assert_sentinel_hidden(self, game, hand_a_sentinel, ("pilot:B", "pilot:C", "pilot:D"))
        assert_sentinel_hidden(self, game, lib_a_basic, ("pilot:B", "pilot:C", "pilot:D"))
        assert_sentinel_hidden(self, game, lib_c_basic, ("pilot:A", "pilot:B", "pilot:D"))

        # Cast Borderland Explorer via unmodified legal["actions"] -> game.act(...)
        self._cast_from_hand(fixture, game, "A", explorer.ref, mana={"G": 1, "C": 1})
        kind = self._pass_priority_until_choice_or_empty(game)
        self.assertEqual(kind, "semantic.choice")
        self.assertEqual(game.state.cards[explorer.object_id].zone, "battlefield")

        # --- APNAP discard phase ---
        # Seat A chooses to discard hand_a_sentinel.
        self.assertEqual(game.pending_principals(), ["pilot:A"])
        pkt_a = game.packet("pilot:A", full=True)
        choose_a = self._choice_action(pkt_a)
        self.assertIsNotNone(choose_a)
        self.assertIn(hand_a_sentinel, choose_a["choice_schema"]["legal_refs"])
        # Negative rollback: A cannot discard B's card or submit 2 cards.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": choose_a["id"], "objects": [hand_b_sentinel]}),
        )
        res_a = game.act("pilot:A", {"action_id": choose_a["id"], "objects": [hand_a_sentinel]})
        self.assertTrue(res_a.ok, res_a.summary)

        # Seat B sees A chose to discard (boolean True), NEVER what A chose!
        self.assertEqual(game.pending_principals(), ["pilot:B"])
        assert_sentinel_hidden(self, game, hand_a_sentinel, ("pilot:B", "pilot:C", "pilot:D"))
        pkt_b = game.packet("pilot:B", full=True)
        self.assertEqual((pkt_b.get("decision") or {}).get("ctx", {}).get("discard_decisions"), {"A": True})
        # Seat B declines to discard.
        choose_b = self._choice_action(pkt_b)
        res_b = game.act("pilot:B", {"action_id": choose_b["id"], "objects": []})
        self.assertTrue(res_b.ok, res_b.summary)

        # Seat C sees {"A": True, "B": False} and chooses to discard hand_c_sentinel.
        self.assertEqual(game.pending_principals(), ["pilot:C"])
        assert_sentinel_hidden(self, game, hand_a_sentinel, ("pilot:C", "pilot:D"))
        assert_sentinel_hidden(self, game, hand_b_sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        pkt_c = game.packet("pilot:C", full=True)
        self.assertEqual(
            (pkt_c.get("decision") or {}).get("ctx", {}).get("discard_decisions"),
            {"A": True, "B": False},
        )
        choose_c = self._choice_action(pkt_c)
        res_c = game.act("pilot:C", {"action_id": choose_c["id"], "objects": [hand_c_sentinel]})
        self.assertTrue(res_c.ok, res_c.summary)

        # After C decides, simultaneous reveal & discard occurs; D (empty hand) is skipped.
        self.assertEqual(game.state.cards[card_hand_a.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[card_hand_b.object_id].zone, "hand")
        self.assertEqual(game.state.cards[card_hand_c.object_id].zone, "graveyard")
        reveal_hand_events = [e for e in game.state.events if e.code == "hand.reveal"]
        self.assertTrue(reveal_hand_events, "Expected simultaneous hand.reveal event")
        self.assertTrue(reveal_hand_events[-1].details.get("simultaneous"))

        # --- APNAP search phase (only A and C discarded!) ---
        self.assertEqual(game.pending_principals(), ["pilot:A"])
        assert_sentinel_hidden(self, game, lib_c_basic, ("pilot:A", "pilot:B", "pilot:D"))
        assert_sentinel_hidden(self, game, lib_c_hidden, ("pilot:A", "pilot:B", "pilot:D"))
        pkt_sa = game.packet("pilot:A", full=True)
        choose_sa = self._choice_action(pkt_sa)
        legal_sa = choose_sa["choice_schema"]["legal_refs"]
        self.assertIn(lib_a_basic, legal_sa)
        self.assertNotIn(lib_a_nonbasic, legal_sa)
        # Negative rollback: A cannot choose non-basic card or C's basic land.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": choose_sa["id"], "objects": [lib_a_nonbasic]}),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": choose_sa["id"], "objects": [lib_c_basic]}),
        )
        shuffles_a_before = int(game.state.players["A"].stats.get("shuffle_count", 0))
        shuffles_b_before = int(game.state.players["B"].stats.get("shuffle_count", 0))
        shuffles_c_before = int(game.state.players["C"].stats.get("shuffle_count", 0))
        res_sa = game.act("pilot:A", {"action_id": choose_sa["id"], "objects": [lib_a_basic]})
        self.assertTrue(res_sa.ok, res_sa.summary)

        # Seat B is NEVER asked to search; C goes next.
        self.assertEqual(game.pending_principals(), ["pilot:C"])
        # A's searched card is NOT yet moved or revealed before C decides (simultaneous ruling!).
        self.assertEqual(game.state.cards[basic_a.object_id].zone, "library")
        assert_sentinel_hidden(self, game, lib_a_basic, ("pilot:B", "pilot:C", "pilot:D"))
        choose_sc = self._choice_action(game.packet("pilot:C", full=True))
        res_sc = game.act("pilot:C", {"action_id": choose_sc["id"], "objects": [lib_c_basic]})
        self.assertTrue(res_sc.ok, res_sc.summary)

        # Now BOTH searched basic lands are revealed simultaneously, in hand, and A & C shuffled (B did not!).
        self.assertEqual(game.state.cards[basic_a.object_id].zone, "hand")
        self.assertEqual(game.state.cards[basic_c.object_id].zone, "hand")
        self.assertEqual(int(game.state.players["A"].stats.get("shuffle_count", 0)), shuffles_a_before + 1)
        self.assertEqual(int(game.state.players["B"].stats.get("shuffle_count", 0)), shuffles_b_before)
        self.assertEqual(int(game.state.players["C"].stats.get("shuffle_count", 0)), shuffles_c_before + 1)
        reveal_lib_events = [e for e in game.state.events if e.code == "library.reveal"]
        self.assertTrue(reveal_lib_events, "Expected simultaneous library.reveal event")
        self.assertTrue(reveal_lib_events[-1].details.get("simultaneous"))
        # Unselected hidden library card remains private.
        assert_sentinel_hidden(self, game, lib_c_hidden, ("pilot:A", "pilot:B", "pilot:D"))

        # Replay(load=True) yields exact authoritative_state_hash.
        reloaded = assert_replay_hash_match(self, fixture, game)
        self.assertEqual(reloaded.state.cards[basic_a.object_id].zone, "hand")
        self.assertEqual(reloaded.state.cards[basic_c.object_id].zone, "hand")


if __name__ == "__main__":
    unittest.main()
