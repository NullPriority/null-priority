"""E2E catalog action tests for graveyard self-return cards.

Target cards (m28 free_exact non-stub residuals):
- Balustrade Wurm (2dd32fec-5bc3-4cc0-a9b4-814229a64914) [C]
  Delirium — {2}{G}{G}: return from graveyard with a finality counter (sorcery).
- Uchbenbak, the Great Mistake (36bfcc4a-7f66-4649-ab6b-18d360299d46) [C]
  Descend 8 — {4}{U}{B}: return from graveyard with a finality counter (sorcery).
- Gastal Thrillroller (86d67952-19b8-4bb8-b7d7-b2751e86591c) [P]
  ETB animate Vehicle until end of turn; {2}{R}, Discard a card: return from
  graveyard with a finality counter (sorcery).
- Arden Angel (82d51c8a-d42b-48b3-a726-3a8d28d057e5) [P]
  Upkeep trigger in graveyard: roll a d4, return to battlefield on 1.
"""

from __future__ import annotations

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
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry


BALUSTRADE_WURM_ORACLE_ID = "2dd32fec-5bc3-4cc0-a9b4-814229a64914"
UCHBENBAK_ORACLE_ID = "36bfcc4a-7f66-4649-ab6b-18d360299d46"
GASTAL_THRILLROLLER_ORACLE_ID = "86d67952-19b8-4bb8-b7d7-b2751e86591c"
ARDEN_ANGEL_ORACLE_ID = "82d51c8a-d42b-48b3-a726-3a8d28d057e5"


class GraveyardSelfReturnE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Graveyard self-return E2E",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _assert_compiles_exact(self, name: str, oracle_id: str) -> None:
        card = require_catalog_card(self, self.db, name)
        self.assertEqual(card.oracle_id, oracle_id)
        ir = compile_oracle_card(
            card,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())
        for face in ir.faces:
            for node in face.nodes:
                self.assertTrue(node.exact, (name, node.node_id))
                self.assertTrue(node.lowerable, (name, node.node_id))

    def _activate_from_graveyard(self, game, seat: str, source_ref: str):
        packet = game.packet(f"pilot:{seat}", full=True)
        action = find_legal_action(
            packet,
            predicate=lambda a: (
                a.get("kind") == "activate"
                and a.get("from") == "graveyard"
                and a.get("source") == source_ref
            ),
        )
        self.assertIsNotNone(action, f"Missing graveyard activation for {source_ref!r}")
        result = game.act(f"pilot:{seat}", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        return action

    def _assert_no_graveyard_activation_and_rollback(
        self,
        game,
        seat: str,
        source_ref: str,
        attempted_action_id: str,
    ) -> None:
        packet = game.packet(f"pilot:{seat}", full=True)
        action = find_legal_action(
            packet,
            predicate=lambda a: (
                a.get("kind") == "activate"
                and a.get("from") == "graveyard"
                and a.get("source") == source_ref
            ),
        )
        self.assertIsNone(action, f"Unexpectedly offered graveyard activation for {source_ref!r}: {action!r}")
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{seat}", {"action_id": attempted_action_id, "pay": "auto"}),
        )

    def _trim_hands_before_checkpoint(self, game, *, keep_refs: tuple[str, ...] = (), limit: int = 5) -> None:
        keep = set(keep_refs)
        for seat in ("A", "B", "C", "D"):
            hand = list(game.state.players[seat].zones["hand"])
            while len(hand) > limit:
                removable = next(
                    (oid for oid in hand if game.state.cards[oid].ref not in keep),
                    None,
                )
                if removable is None:
                    break
                game.engine.move_card(removable, "library", log=False)
                hand.remove(removable)

    def _kill_with_murder(self, game, caster: str, target_ref: str, spell) -> None:
        self.priority(game, caster)
        packet = game.packet(f"pilot:{caster}", full=True)
        cast_action = find_legal_action(packet, action_id=f"cast:{spell.ref}")
        self.assertIsNotNone(cast_action, f"Missing cast action for {spell.ref!r}")
        result = game.act(
            f"pilot:{caster}",
            {"action_id": cast_action["id"], "targets": [target_ref], "pay": "auto"},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))

    def test_graveyard_self_return_e2e_balustrade_wurm_compiles_exact(self) -> None:
        self._assert_compiles_exact("Balustrade Wurm", BALUSTRADE_WURM_ORACLE_ID)

    def test_graveyard_self_return_e2e_balustrade_wurm_delirium_return_and_finality_exile(self) -> None:
        wurm_card = require_catalog_card(self, self.db, "Balustrade Wurm")
        self.assertEqual(wurm_card.oracle_id, BALUSTRADE_WURM_ORACLE_ID)
        sentinel = make_unique_sentinel("balustrade-wurm", "opp-hand")

        game = self.session(82801001)
        wurm = self.add(game.engine, "Balustrade Wurm", seat="A", zone="graveyard", ref="bw-src")
        self.add(game.engine, "Forest", seat="A", zone="graveyard", ref="bw-gy-land")
        self.add(game.engine, "Sol Ring", seat="A", zone="graveyard", ref="bw-gy-art")
        self.add(game.engine, "Murder", seat="A", zone="graveyard", ref="bw-gy-inst")
        self.add(game.engine, "Counterspell", seat="B", zone="hand", ref=sentinel)
        for idx in range(4):
            self.add(game.engine, "Forest", seat="A", zone="battlefield", ref=f"bw-f-{idx}")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand", ref="bw-kill")
        for idx in range(3):
            self.add(game.engine, "Swamp", seat="B", zone="battlefield", ref=f"bw-s-{idx}")
        self._trim_hands_before_checkpoint(game, keep_refs=(sentinel, murder.ref))
        self.checkpoint(game)

        # Timing negative control: opponent's turn / not owner's sorcery window.
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.priority(game, "A")
        self._assert_no_graveyard_activation_and_rollback(game, "A", wurm.ref, f"activate:{wurm.ref}:ab3")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))

        # Positive: owner's main phase with 4 card types (Creature, Land, Artifact, Instant).
        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        self.priority(game, "A")
        self._activate_from_graveyard(game, "A", wurm.ref)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        self.assertIsNone(self.resolve(game))

        returned = game.state.cards[wurm.object_id]
        self.assertEqual(returned.zone, "battlefield")
        self.assertEqual(returned.controller, "A")
        self.assertEqual(returned.counters.get("finality", 0), 1)
        game = assert_replay_hash_match(self, self, game)

        # Finality counter replacement: dying exiles instead of going to graveyard.
        self._kill_with_murder(game, "B", wurm.ref, murder)
        self.assertEqual(game.state.cards[wurm.object_id].zone, "exile")
        assert_replay_hash_match(self, self, game)

    def test_graveyard_self_return_e2e_balustrade_wurm_delirium_negative_control(self) -> None:
        require_catalog_card(self, self.db, "Balustrade Wurm")
        sentinel = make_unique_sentinel("balustrade-wurm-neg", "hand")

        game = self.session(82801002)
        wurm = self.add(game.engine, "Balustrade Wurm", seat="A", zone="graveyard", ref="bw-neg-src")
        self.add(game.engine, "Forest", seat="A", zone="graveyard", ref="bw-neg-land")
        self.add(game.engine, "Sol Ring", seat="A", zone="graveyard", ref="bw-neg-art")
        # Only 3 card types (Creature, Land, Artifact) — Delirium not met.
        self.add(game.engine, "Counterspell", seat="C", zone="hand", ref=sentinel)
        for idx in range(4):
            self.add(game.engine, "Forest", seat="A", zone="battlefield", ref=f"bw-neg-f-{idx}")
        self.checkpoint(game)

        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        self.priority(game, "A")
        self._assert_no_graveyard_activation_and_rollback(game, "A", wurm.ref, f"activate:{wurm.ref}:ab3")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))
        self.assertEqual(game.state.cards[wurm.object_id].zone, "graveyard")
        assert_replay_hash_match(self, self, game)

    def test_graveyard_self_return_e2e_uchbenbak_compiles_exact(self) -> None:
        self._assert_compiles_exact("Uchbenbak, the Great Mistake", UCHBENBAK_ORACLE_ID)

    def test_graveyard_self_return_e2e_uchbenbak_descend8_return_and_finality_exile(self) -> None:
        uch_card = require_catalog_card(self, self.db, "Uchbenbak, the Great Mistake")
        self.assertEqual(uch_card.oracle_id, UCHBENBAK_ORACLE_ID)
        sentinel = make_unique_sentinel("uchbenbak", "opp-hand")

        game = self.session(82802001)
        uch = self.add(game.engine, "Uchbenbak, the Great Mistake", seat="A", zone="graveyard", ref="uch-src")
        for idx in range(7):
            self.add(game.engine, "Swamp", seat="A", zone="graveyard", ref=f"uch-gy-{idx}")
        self.add(game.engine, "Counterspell", seat="B", zone="hand", ref=sentinel)
        for idx in range(4):
            self.add(game.engine, "Swamp", seat="A", zone="battlefield", ref=f"uch-sa-{idx}")
        for idx in range(2):
            self.add(game.engine, "Island", seat="A", zone="battlefield", ref=f"uch-ia-{idx}")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand", ref="uch-kill")
        for idx in range(3):
            self.add(game.engine, "Swamp", seat="B", zone="battlefield", ref=f"uch-sb-{idx}")
        self._trim_hands_before_checkpoint(game, keep_refs=(sentinel, murder.ref))
        self.checkpoint(game)

        # Timing negative control: opponent's turn / sorcery-speed only.
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.priority(game, "A")
        self._assert_no_graveyard_activation_and_rollback(game, "A", uch.ref, f"activate:{uch.ref}:ab2")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))

        # Positive: owner's main phase with 8 permanent cards in graveyard.
        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        self.priority(game, "A")
        self._activate_from_graveyard(game, "A", uch.ref)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        self.assertIsNone(self.resolve(game))

        returned = game.state.cards[uch.object_id]
        self.assertEqual(returned.zone, "battlefield")
        self.assertEqual(returned.controller, "A")
        self.assertEqual(returned.counters.get("finality", 0), 1)
        game = assert_replay_hash_match(self, self, game)

        # Finality counter replacement: dying exiles instead of going to graveyard.
        self._kill_with_murder(game, "B", uch.ref, murder)
        self.assertEqual(game.state.cards[uch.object_id].zone, "exile")
        assert_replay_hash_match(self, self, game)

    def test_graveyard_self_return_e2e_uchbenbak_descend8_negative_control(self) -> None:
        require_catalog_card(self, self.db, "Uchbenbak, the Great Mistake")
        sentinel = make_unique_sentinel("uchbenbak-neg", "hand")

        game = self.session(82802002)
        uch = self.add(game.engine, "Uchbenbak, the Great Mistake", seat="A", zone="graveyard", ref="uch-neg-src")
        # 1 creature + 6 lands = 7 permanent cards (+ 1 instant, non-permanent) -> Descend 8 not met.
        for idx in range(6):
            self.add(game.engine, "Swamp", seat="A", zone="graveyard", ref=f"uch-neg-gy-{idx}")
        self.add(game.engine, "Murder", seat="A", zone="graveyard", ref="uch-neg-nonperm")
        self.add(game.engine, "Counterspell", seat="D", zone="hand", ref=sentinel)
        for idx in range(4):
            self.add(game.engine, "Swamp", seat="A", zone="battlefield", ref=f"uch-neg-s-{idx}")
        for idx in range(2):
            self.add(game.engine, "Island", seat="A", zone="battlefield", ref=f"uch-neg-i-{idx}")
        self.checkpoint(game)

        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        self.priority(game, "A")
        self._assert_no_graveyard_activation_and_rollback(game, "A", uch.ref, f"activate:{uch.ref}:ab2")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        self.assertEqual(game.state.cards[uch.object_id].zone, "graveyard")
        assert_replay_hash_match(self, self, game)

    def test_graveyard_self_return_e2e_gastal_thrillroller_compiles_exact(self) -> None:
        self._assert_compiles_exact("Gastal Thrillroller", GASTAL_THRILLROLLER_ORACLE_ID)

    def test_graveyard_self_return_e2e_gastal_thrillroller_cast_etb_animate(self) -> None:
        gt_card = require_catalog_card(self, self.db, "Gastal Thrillroller")
        self.assertEqual(gt_card.oracle_id, GASTAL_THRILLROLLER_ORACLE_ID)
        sentinel = make_unique_sentinel("gastal-thrillroller", "opp-hand")

        game = self.session(82803001)
        gt = self.add(game.engine, "Gastal Thrillroller", seat="A", zone="hand", ref="gt-cast")
        self.add(game.engine, "Counterspell", seat="B", zone="hand", ref=sentinel)
        for idx in range(3):
            self.add(game.engine, "Mountain", seat="A", zone="battlefield", ref=f"gt-m-{idx}")
        self.checkpoint(game)

        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        self.priority(game, "A")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))

        packet = game.packet("pilot:A", full=True)
        cast_action = find_legal_action(packet, action_id=f"cast:{gt.ref}")
        self.assertIsNotNone(cast_action, "Missing cast action for Gastal Thrillroller")
        res = game.act("pilot:A", {"action_id": cast_action["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(game))

        permanent = game.state.cards[gt.object_id]
        self.assertEqual(permanent.zone, "battlefield")
        effective = game.engine._effective_card_data(permanent)
        types, _subtypes, _supertypes = game.engine._type_parts(str(effective.get("type_line") or ""))
        self.assertIn("artifact", types)
        self.assertIn("creature", types)
        assert_replay_hash_match(self, self, game)

    def test_graveyard_self_return_e2e_gastal_thrillroller_no_discard_negative_control(self) -> None:
        require_catalog_card(self, self.db, "Gastal Thrillroller")
        sentinel = make_unique_sentinel("gastal-thrillroller-neg", "hand")

        game = self.session(82803002)
        gt = self.add(game.engine, "Gastal Thrillroller", seat="A", zone="graveyard", ref="gt-neg-src")
        self.add(game.engine, "Counterspell", seat="C", zone="hand", ref=sentinel)
        for idx in range(3):
            self.add(game.engine, "Mountain", seat="A", zone="battlefield", ref=f"gt-neg-m-{idx}")
        self.checkpoint(game)
        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        # Empty seat A's hand after the draw step, then advance to postcombat_main
        # so the engine issues a fresh sorcery-speed priority packet with 0 cards in hand.
        for oid in tuple(game.state.players["A"].zones["hand"]):
            game.engine.move_card(oid, "library", log=False)
        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "postcombat_main")
        self.priority(game, "A")
        self.assertEqual(list(game.state.players["A"].zones["hand"]), [])
        self._assert_no_graveyard_activation_and_rollback(game, "A", gt.ref, f"activate:{gt.ref}:ab4")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))
        self.assertEqual(game.state.cards[gt.object_id].zone, "graveyard")
        assert_replay_hash_match(self, self, game)

    def test_graveyard_self_return_e2e_gastal_thrillroller_graveyard_return_and_finality_exile(self) -> None:
        gt_card = require_catalog_card(self, self.db, "Gastal Thrillroller")
        self.assertEqual(gt_card.oracle_id, GASTAL_THRILLROLLER_ORACLE_ID)
        sentinel = make_unique_sentinel("gastal-thrillroller-gy", "opp-hand")

        game = self.session(82803003)
        gt = self.add(game.engine, "Gastal Thrillroller", seat="A", zone="graveyard", ref="gt-gy-src")
        disc = self.add(game.engine, "Mountain", seat="A", zone="hand", ref="gt-disc")
        self.add(game.engine, "Counterspell", seat="B", zone="hand", ref=sentinel)
        for idx in range(3):
            self.add(game.engine, "Mountain", seat="A", zone="battlefield", ref=f"gt-gy-m-{idx}")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand", ref="gt-kill")
        for idx in range(3):
            self.add(game.engine, "Swamp", seat="B", zone="battlefield", ref=f"gt-sb-{idx}")
        self._trim_hands_before_checkpoint(game, keep_refs=(disc.ref, sentinel, murder.ref))
        self.checkpoint(game)

        # Timing negative control: opponent's turn / sorcery-speed only.
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        self.priority(game, "A")
        self._assert_no_graveyard_activation_and_rollback(game, "A", gt.ref, f"activate:{gt.ref}:ab4")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))

        # Positive: owner's main phase with {2}{R} and a card to discard.
        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        self.priority(game, "A")
        packet = game.packet("pilot:A", full=True)
        action = find_legal_action(
            packet,
            predicate=lambda a: (
                a.get("kind") == "activate"
                and a.get("from") == "graveyard"
                and a.get("source") == gt.ref
            ),
        )
        self.assertIsNotNone(action, "Gastal Thrillroller graveyard activation ab4 missing from legal.actions")

        # Negative control: missing discard choice fails and leaves state hash unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": action["id"], "pay": "auto", "cost_cards": [sentinel]}),
        )

        # Valid activation discards chosen card, enters with finality counter, and ETB animates.
        res = game.act(
            "pilot:A",
            {"action_id": action["id"], "pay": "auto", "cost_cards": [disc.ref]},
        )
        self.assertTrue(res.ok, res.summary)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        self.assertIsNone(self.resolve(game))

        self.assertEqual(game.state.cards[disc.object_id].zone, "graveyard")
        returned = game.state.cards[gt.object_id]
        self.assertEqual(returned.zone, "battlefield")
        self.assertEqual(returned.controller, "A")
        self.assertEqual(returned.counters.get("finality", 0), 1)
        effective = game.engine._effective_card_data(returned)
        types, _subtypes, _supertypes = game.engine._type_parts(str(effective.get("type_line") or ""))
        self.assertIn("artifact", types)
        self.assertIn("creature", types)
        game = assert_replay_hash_match(self, self, game)

        # Finality counter replacement: dying exiles instead of going to graveyard.
        self._kill_with_murder(game, "B", gt.ref, murder)
        self.assertEqual(game.state.cards[gt.object_id].zone, "exile")
        assert_replay_hash_match(self, self, game)

    def test_graveyard_self_return_e2e_arden_angel_compiles_exact(self) -> None:
        self._assert_compiles_exact("Arden Angel", ARDEN_ANGEL_ORACLE_ID)

    def test_graveyard_self_return_e2e_arden_angel_upkeep_die_roll_hit_and_miss(self) -> None:
        aa_card = require_catalog_card(self, self.db, "Arden Angel")
        self.assertEqual(aa_card.oracle_id, ARDEN_ANGEL_ORACLE_ID)
        cases = (
            (82804003, 1, "battlefield"),
            (82804001, 2, "graveyard"),
        )
        for seed, expected_roll, expected_zone in cases:
            with self.subTest(seed=seed, expected_roll=expected_roll):
                sentinel = make_unique_sentinel(f"arden-angel-{seed}", "opp-hand")
                game = self.session(seed)
                angel = self.add(game.engine, "Arden Angel", seat="A", zone="graveyard", ref=f"aa-src-{seed}")
                self.add(game.engine, "Counterspell", seat="B", zone="hand", ref=sentinel)
                self.checkpoint(game)

                # Timing: trigger must be queued during owner's upkeep from graveyard.
                self.until(game, lambda s: s.state.active_player == "A" and s.state.step == "upkeep")
                assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
                self.assertTrue(
                    any(item.source_object_id == angel.object_id for item in game.state.stack),
                    "Expected Arden Angel upkeep trigger on the stack",
                )

                # Wrong-actor pass rejected with authoritative state hash unchanged.
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act("pilot:D", {"action_id": "pass"}),
                )

                self.assertIsNone(self.resolve(game))
                die_events = [
                    ev for ev in game.state.events
                    if getattr(ev, "code", None) == "die.roll"
                ]
                self.assertEqual(len(die_events), 1)
                self.assertEqual(die_events[0].details.get("player"), "A")
                self.assertEqual(die_events[0].details.get("sides"), 4)
                self.assertEqual(die_events[0].details.get("result"), expected_roll)
                self.assertEqual(game.state.cards[angel.object_id].zone, expected_zone)
                assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
                assert_replay_hash_match(self, self, game)

    def test_graveyard_self_return_e2e_arden_angel_non_graveyard_negative_control(self) -> None:
        require_catalog_card(self, self.db, "Arden Angel")
        sentinel = make_unique_sentinel("arden-angel-neg", "opp-hand")

        game = self.session(82804010)
        angel = self.add(game.engine, "Arden Angel", seat="A", zone="battlefield", ref="aa-bf-src")
        self.add(game.engine, "Counterspell", seat="C", zone="hand", ref=sentinel)
        self.checkpoint(game)

        # Intervening-if negative control: on the battlefield (not graveyard), upkeep does not trigger or roll.
        self.until(game, lambda s: s.state.active_player == "A" and s.state.step == "upkeep")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))
        self.assertFalse(
            any(item.source_object_id == angel.object_id for item in game.state.stack),
            "Arden Angel on battlefield must not trigger graveyard upkeep ability",
        )
        self.assertEqual(
            [ev for ev in game.state.events if getattr(ev, "code", None) == "die.roll"],
            [],
        )
        self.assertEqual(game.state.cards[angel.object_id].zone, "battlefield")
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": f"activate:{angel.ref}:ab2", "pay": "auto"}),
        )
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
