"""E2E catalog action tests for Wave 11 Packet 2 combat-damage value cards.

Target cards (non-stub mat1 pair, refs=0):
1. Jaya's Phoenix (c6a67820-5066-462f-a621-1ecab8bf4f97)
   - front:n1: Flying, haste (exact, printed-keyword-list-v1)
   - front:n2: Whenever this creature deals combat damage to a player or
     planeswalker, copy the next loyalty ability you activate this turn when
     you activate it. You may choose new targets for the copy.
     (exact, fixed-typed-effect-public-damage-trigger-v1; trusted)
   - front:n3: Whenever you cast a planeswalker spell, you may return this
     card from your graveyard to the battlefield.
     (exact, fixed-typed-effect-graveyard-self-return-v1; trusted)
2. Fiend of the Shadows (3891a3b6-d8ac-4cd3-b2f6-d6d786e89a67)
   - front:n1: Flying (exact, printed-keyword-list-v1)
   - front:n2: Whenever this creature deals combat damage to a player, that
     player exiles a card from their hand. You may play that card for as long
     as it remains exiled.
     (partial residual: trigger_effect; hub_patches reported separately)
   - front:n3: Sacrifice a Human: Regenerate this creature.
     (exact, regenerate-this-creature-v1)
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
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry


JAYAS_PHOENIX_ORACLE_ID = "c6a67820-5066-462f-a621-1ecab8bf4f97"
FIEND_OF_THE_SHADOWS_ORACLE_ID = "3891a3b6-d8ac-4cd3-b2f6-d6d786e89a67"

JAYAS_PHOENIX_TRIGGER_TEXT = (
    "Whenever this creature deals combat damage to a player or planeswalker, "
    "copy the next loyalty ability you activate this turn when you activate it. "
    "You may choose new targets for the copy."
)
FIEND_TRIGGER_TEXT = (
    "Whenever this creature deals combat damage to a player, that player exiles "
    "a card from their hand. You may play that card for as long as it remains exiled."
)


class CombatDamageValueE2ETests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Combat damage value E2E",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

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
                hand.remove(removable)
                game.state.players[seat].zones["hand"].remove(removable)
                game.state.cards.pop(removable, None)

    def _cast_from_hand(self, game, seat: str, card_ref: str, *, targets: list[str] | None = None):
        packet = game.packet(f"pilot:{seat}", full=True)
        legal_actions = list(packet["decision"]["ctx"]["legal"]["actions"])
        self.assertTrue(legal_actions, f"No legal actions offered to seat {seat}")
        action = find_legal_action(
            packet,
            predicate=lambda a: (
                a.get("kind") == "cast"
                and a.get("card") == card_ref
            ),
        )
        self.assertIsNotNone(action, f"Missing legal cast action for {card_ref!r} by seat {seat}")
        payload = {"action_id": action["id"], "pay": "auto"}
        if targets is not None:
            payload["targets"] = list(targets)
        result = game.act(f"pilot:{seat}", payload)
        self.assertTrue(result.ok, result.summary)
        return action

    def _find_regen_action(self, game, seat: str, source_ref: str):
        packet = game.packet(f"pilot:{seat}", full=True)
        return find_legal_action(
            packet,
            predicate=lambda a: (
                a.get("kind") == "activate"
                and a.get("source") == source_ref
                and "regenerate" in str(a.get("label") or "").casefold()
            ),
        )

    def _resolve_optional_return_if_prompted(self, game, seat: str, *, accept: bool = True) -> bool:
        prompted = False
        for _ in range(30):
            principals = list(game.pending_principals())
            if not principals:
                return prompted
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision") or {}
            kind = decision.get("kind")
            if kind == "priority":
                if not game.state.stack:
                    return prompted
                res = game.act(principal, {"action_id": "pass"})
                self.assertTrue(res.ok, res.summary)
                continue
            prompted = True
            self.assertEqual(principal, f"pilot:{seat}")
            legal_actions = list(decision.get("legal_actions") or ())
            if kind == "semantic.choice" and legal_actions:
                choice_schema = legal_actions[0].get("choice_schema") or {}
                field = str(choice_schema.get("field") or "choice")
                values = list(choice_schema.get("legal_values") or ())
                wanted = ("apply", "yes", True) if accept else ("decline", "skip", "no", False)
                chosen = next(
                    (
                        val for val in values
                        if val in wanted or (str(val).casefold() in {"apply", "yes", "true"}) == accept
                    ),
                    values[0] if accept else values[-1],
                )
                res = game.act(principal, {"a": "choose", field: chosen})
                self.assertTrue(res.ok, res.summary)
                continue
            legal = (decision.get("ctx") or {}).get("legal") or {}
            options = list(legal.get("options") or legal.get("actions") or ())
            if options:
                wanted = "yes" if accept else "no"
                chosen = next(
                    (
                        opt for opt in options
                        if wanted in str(opt.get("id") or "").casefold()
                        or wanted in str(opt.get("label") or "").casefold()
                    ),
                    options[0] if accept else options[-1],
                )
                opt_id = chosen.get("id")
                res = game.act(principal, {"a": "choose", "choice": opt_id})
                self.assertTrue(res.ok, res.summary)
            else:
                res = game.act(principal, {"a": "choose", "choice": accept})
                self.assertTrue(res.ok, res.summary)
        self.fail("Optional graveyard self-return trigger did not settle within 30 steps")

    def test_combat_damage_value_e2e_jayas_phoenix_compile_audit(self) -> None:
        record = require_catalog_card(self, self.db, "Jaya's Phoenix")
        self.assertEqual(record.oracle_id, JAYAS_PHOENIX_ORACLE_ID)
        for profile in ("traditional", "commander_duel", "commander_review"):
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile=profile,
            )
            self.assertEqual(ir.status, "exact", profile)
            self.assertEqual(len(ir.material_residuals), 0, profile)

            nodes = {node.node_id: node for node in ir.faces[0].nodes}
            self.assertTrue(nodes["front:n1"].exact, profile)
            self.assertTrue(nodes["front:n1"].lowerable, profile)
            self.assertEqual(nodes["front:n1"].template_id, "printed-keyword-list-v1", profile)
            self.assertTrue(nodes["front:n2"].exact, profile)
            self.assertTrue(nodes["front:n2"].lowerable, profile)
            self.assertEqual(nodes["front:n2"].template_id, "fixed-typed-effect-public-damage-trigger-v1", profile)
            self.assertEqual(nodes["front:n2"].event, "damage.dealt", profile)
            self.assertEqual(
                set(nodes["front:n2"].capability_dependencies),
                {
                    "trigger.event.normalized_damage",
                    "trigger.effect.fixed_event",
                    "trigger.placement.apnap",
                    "target.revalidate_resolution",
                },
                profile,
            )
            self.assertTrue(nodes["front:n3"].exact, profile)
            self.assertTrue(nodes["front:n3"].lowerable, profile)
            self.assertEqual(nodes["front:n3"].template_id, "fixed-typed-effect-graveyard-self-return-v1", profile)

        sem = SemanticRegistry()
        register_generated_programs(
            self.db,
            sem,
            (record,),
            capability_registry=self.registry,
            capability_profile="commander_review",
            promote_exact_trigger_programs=True,
        )
        for node_id in ("front:n2", "front:n3"):
            trigger_program = sem.get(f"{JAYAS_PHOENIX_ORACLE_ID}:trigger:{node_id}")
            self.assertIsNotNone(trigger_program, node_id)
            self.assertEqual(trigger_program.trust_level, "trusted", node_id)
            self.assertFalse(trigger_program.requires_arbiter, node_id)

    def test_combat_damage_value_e2e_fiend_of_the_shadows_compile_audit(self) -> None:
        record = require_catalog_card(self, self.db, "Fiend of the Shadows")
        self.assertEqual(record.oracle_id, FIEND_OF_THE_SHADOWS_ORACLE_ID)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        self.assertEqual(len(ir.material_residuals), 0)

        nodes = {node.node_id: node for node in ir.faces[0].nodes}
        self.assertTrue(nodes["front:n1"].exact)
        self.assertTrue(nodes["front:n1"].lowerable)
        self.assertEqual(nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(nodes["front:n2"].exact)
        self.assertTrue(nodes["front:n2"].lowerable)
        self.assertEqual(nodes["front:n2"].event, "damage.dealt.self")
        self.assertTrue(nodes["front:n3"].exact)
        self.assertTrue(nodes["front:n3"].lowerable)
        self.assertEqual(nodes["front:n3"].template_id, "regenerate-this-creature-v1")

    def test_combat_damage_value_e2e_jayas_phoenix_graveyard_return_haste_privacy_and_replay(self) -> None:
        require_catalog_card(self, self.db, "Jaya's Phoenix")
        require_catalog_card(self, self.db, "Sarkhan, Fireblood")
        require_catalog_card(self, self.db, "Grizzly Bears")
        sentinel = make_unique_sentinel("combat-damage-value", "jaya-opp-hand")

        game = self.session(11280201)
        phoenix = self.add(game.engine, "Jaya's Phoenix", seat="A", zone="graveyard", ref="jp-src")
        sarkhan = self.add(game.engine, "Sarkhan, Fireblood", seat="A", zone="hand", ref="jp-pw")
        bears = self.add(game.engine, "Grizzly Bears", seat="A", zone="hand", ref="jp-bear")
        self.add(game.engine, "Counterspell", seat="B", zone="hand", ref=sentinel)
        for idx in range(3):
            self.add(game.engine, "Mountain", seat="A", zone="battlefield", ref=f"jp-m-{idx}")
        for idx in range(2):
            self.add(game.engine, "Forest", seat="A", zone="battlefield", ref=f"jp-f-{idx}")
        self._trim_hands_before_checkpoint(game, keep_refs=(sarkhan.ref, bears.ref, sentinel))
        self.checkpoint(game)

        # Enter A's main phase.
        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        self.priority(game, "A")

        # Negative rollback control: illegal cast of Jaya's Phoenix from graveyard leaves state unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"a": "cast", "card": phoenix.ref, "auto_pay": True}),
        )
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))

        # Negative trigger control: casting a non-planeswalker creature does not return Jaya's Phoenix.
        self._cast_from_hand(game, "A", bears.ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(game.state.cards[phoenix.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[bears.object_id].zone, "battlefield")

        # Positive flow: cast Sarkhan, Fireblood (planeswalker spell) from hand via legal catalog action.
        self._cast_from_hand(game, "A", sarkhan.ref)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        self.assertGreaterEqual(
            self.trigger_count(game, phoenix),
            1,
            "Casting a planeswalker spell must trigger Jaya's Phoenix in the graveyard",
        )
        self._resolve_optional_return_if_prompted(game, "A", accept=True)

        returned = game.state.cards[phoenix.object_id]
        self.assertEqual(returned.zone, "battlefield")
        self.assertEqual(returned.controller, "A")
        self.assertFalse(returned.tapped)
        self.assertEqual(game.state.cards[sarkhan.object_id].zone, "battlefield")

        keywords = game.engine._combat_keywords(returned)
        self.assertIn("flying", keywords)
        self.assertIn("haste", keywords)

        game = assert_replay_hash_match(self, self, game)
        reloaded = self.replay(game, load=True)
        self.assertEqual(reloaded.state.cards[phoenix.object_id].zone, "battlefield")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))

        # Haste verification: Jaya's Phoenix may legally attack the same turn it returned.
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers" and s.state.active_player == "A")
        attack_packet = game.packet("pilot:A", full=True)
        candidates = list(attack_packet["decision"]["ctx"]["candidates"])
        phoenix_candidate = next((row for row in candidates if row.get("id") == returned.ref), None)
        self.assertIsNotNone(phoenix_candidate, f"Expected {returned.ref!r} in attack candidates: {candidates!r}")
        self.assertTrue(phoenix_candidate["haste"])
        res = game.act("pilot:A", {"action_id": "attack", "attackers": {returned.ref: "B"}})
        self.assertTrue(res.ok, res.summary)
        self.assertIn(returned.object_id, game.state.combat.attackers)
        assert_replay_hash_match(self, self, game)

    def test_combat_damage_value_e2e_jayas_phoenix_combat_damage_copies_next_loyalty_and_retargets(self) -> None:
        require_catalog_card(self, self.db, "Jaya's Phoenix")
        require_catalog_card(self, self.db, "Chandra, Flame's Fury")
        sentinel = make_unique_sentinel("combat-damage-value", "jaya-copy-hand")

        game = self.session(11280205)
        phoenix = self.add(game.engine, "Jaya's Phoenix", seat="A", zone="battlefield", ref="jp-cp-src")
        phoenix.acquired_control_turn_count = -1
        chandra = self.add(game.engine, "Chandra, Flame's Fury", seat="A", zone="battlefield", ref="jp-cp-pw")
        chandra.acquired_control_turn_count = -1
        chandra.counters["loyalty"] = 4
        self.add(game.engine, "Counterspell", seat="B", zone="hand", ref=sentinel)
        self._trim_hands_before_checkpoint(game, keep_refs=(sentinel,))
        self.prepare(game)
        self.checkpoint(game)

        life_b_before = game.state.players["B"].life
        life_c_before = game.state.players["C"].life

        # Attack player B with Jaya's Phoenix; combat damage triggers front:n2.
        self.attack(game, [(phoenix, "B")])
        self.until(game, lambda s: s.state.phase == "postcombat_main" and s.state.active_player == "A")
        self.assertEqual(game.state.players["B"].life, life_b_before - 3)
        self.assertEqual(len(game.state.delayed_triggers), 1)
        dt = game.state.delayed_triggers[0]
        self.assertTrue(dt.active)
        self.assertEqual(dt.event_kind, "ability.loyalty.next_activated_copy")
        self.assertEqual(dt.expires_turn_sequence, game.state.turn_sequence)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))

        # Activate Chandra, Flame's Fury +1 via legal catalog action targeting B.
        self.priority(game, "A")
        packet = game.packet("pilot:A", full=True)
        plus_one = find_legal_action(
            packet,
            predicate=lambda a: (
                a.get("kind") == "activate"
                and a.get("source") == chandra.ref
                and (a.get("cost_summary") or {}).get("loyalty") == 1
            ),
        )
        self.assertIsNotNone(plus_one, f"Expected +1 loyalty activation on {chandra.ref!r}")
        res = game.act("pilot:A", {"action_id": plus_one["id"], "targets": ["B"]})
        self.assertTrue(res.ok, res.summary)
        self.assertFalse(dt.active, "Delayed loyalty copy trigger must be consumed on first activation")
        self.assertEqual(game.state.cards[chandra.object_id].counters.get("loyalty", 0), 5)

        # Wait for the copy trigger's optional retarget choice while copy trigger sits above original.
        self.assertGreaterEqual(len(game.state.stack), 2)
        self.assertEqual(game.state.stack[-1].kind, "triggered_ability")
        self.assertEqual(game.state.stack[-2].kind, "activated_ability")
        self.until(
            game,
            lambda s: (
                s.state.pending_decision is not None
                and s.state.pending_decision.kind == "semantic.choice"
            ),
        )
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))

        # Negative rollback control: illegal retarget selection leaves authoritative state unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"a": "choose", "target": "no-such-target"}),
        )

        # Positive flow: retarget the copy to seat C.
        choice_res = game.act("pilot:A", {"a": "choose", "target": "C"})
        self.assertTrue(choice_res.ok, choice_res.summary)
        self.assertEqual(game.state.stack[-1].targets, ["C"])
        self.assertEqual(game.state.stack[-2].targets, ["B"])

        # Copy resolves BEFORE original (Ruling 2): C loses 2, then B loses 2; loyalty stays 5 (Ruling 1).
        self.assertIsNone(self.resolve(game))
        self.assertEqual(game.state.players["C"].life, life_c_before - 2)
        self.assertEqual(game.state.players["B"].life, life_b_before - 5)
        self.assertEqual(game.state.cards[chandra.object_id].counters.get("loyalty", 0), 5)
        self.assertEqual(len([row for row in game.state.delayed_triggers if row.active]), 0)

        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        game = assert_replay_hash_match(self, self, game)
        reloaded = self.replay(game, load=True)
        self.assertEqual(reloaded.state.players["C"].life, life_c_before - 2)
        self.assertEqual(reloaded.state.players["B"].life, life_b_before - 5)

    def test_combat_damage_value_e2e_jayas_phoenix_planeswalker_damage_and_negative_controls(self) -> None:
        require_catalog_card(self, self.db, "Jaya's Phoenix")
        require_catalog_card(self, self.db, "Chandra, Flame's Fury")
        require_catalog_card(self, self.db, "Giant Spider")
        sentinel = make_unique_sentinel("combat-damage-value", "jaya-pw-neg-hand")

        # Part 1: Combat damage to a planeswalker triggers front:n2 and expires at end of turn.
        game = self.session(11280206)
        phoenix = self.add(game.engine, "Jaya's Phoenix", seat="A", zone="battlefield", ref="jp-pw-src")
        phoenix.acquired_control_turn_count = -1
        opp_pw = self.add(game.engine, "Chandra, Flame's Fury", seat="B", zone="battlefield", ref="jp-opp-pw")
        opp_pw.acquired_control_turn_count = -1
        opp_pw.counters["loyalty"] = 4
        own_pw = self.add(game.engine, "Chandra, Flame's Fury", seat="A", zone="battlefield", ref="jp-own-pw")
        own_pw.acquired_control_turn_count = -1
        own_pw.counters["loyalty"] = 4
        self.add(game.engine, "Counterspell", seat="C", zone="hand", ref=sentinel)
        self._trim_hands_before_checkpoint(game, keep_refs=(sentinel,))
        self.prepare(game)
        self.checkpoint(game)

        self.attack(game, [(phoenix, opp_pw.ref)])
        self.until(game, lambda s: s.state.phase == "postcombat_main" and s.state.active_player == "A")
        self.assertEqual(game.state.cards[opp_pw.object_id].counters.get("loyalty", 0), 1)
        self.assertEqual(len(game.state.delayed_triggers), 1)
        dt = game.state.delayed_triggers[0]
        self.assertTrue(dt.active)
        created_turn = dt.expires_turn_sequence

        # Advance to A's next turn without activating loyalty: delayed trigger has expired.
        for _ in range(400):
            if (
                game.state.active_player == "A"
                and game.state.phase == "precombat_main"
                and game.state.turn_sequence > created_turn
            ):
                break
            principals = list(game.pending_principals())
            self.assertTrue(principals, "Game stalled before advancing to A's next turn")
            principal = principals[0]
            pkt = game.packet(principal, full=True)
            kind = (pkt.get("decision") or {}).get("kind")
            if kind == "priority":
                res = game.act(principal, {"action_id": "pass"})
            elif kind == "combat.attackers":
                res = game.act(principal, {"action_id": "attack", "attackers": {}})
            elif kind == "combat.blockers":
                res = game.act(principal, {"action_id": "block", "blocks": {}})
            else:
                self.fail(f"Unexpected decision kind {kind!r} while advancing turn")
            self.assertTrue(res.ok, res.summary)
        else:
            self.fail("Did not reach A's next turn within 400 steps")
        self.priority(game, "A")
        packet = game.packet("pilot:A", full=True)
        plus_one = find_legal_action(
            packet,
            predicate=lambda a: (
                a.get("kind") == "activate"
                and a.get("source") == own_pw.ref
                and (a.get("cost_summary") or {}).get("loyalty") == 1
            ),
        )
        self.assertIsNotNone(plus_one)
        life_b_before = game.state.players["B"].life
        res = game.act("pilot:A", {"action_id": plus_one["id"], "targets": ["B"]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(len(game.state.stack), 1, "Expired delayed trigger must not copy next turn")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(game.state.players["B"].life, life_b_before - 2)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))
        assert_replay_hash_match(self, self, game)

        # Part 2: Combat damage solely to a blocking creature does NOT trigger front:n2.
        blocked_game = self.session(11280207)
        b_phoenix = self.add(blocked_game.engine, "Jaya's Phoenix", seat="A", zone="battlefield", ref="jp-blk-src")
        b_phoenix.acquired_control_turn_count = -1
        spider = self.add(blocked_game.engine, "Giant Spider", seat="B", zone="battlefield", ref="jp-blk-sp")
        spider.acquired_control_turn_count = -1
        self.add(blocked_game.engine, "Counterspell", seat="B", zone="hand", ref=sentinel)
        self._trim_hands_before_checkpoint(blocked_game, keep_refs=(sentinel,))
        self.prepare(blocked_game)
        self.checkpoint(blocked_game)

        self.attack(blocked_game, [(b_phoenix, "B")])
        self.until(blocked_game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        res = blocked_game.act("pilot:B", {"action_id": "block", "blocks": {spider.ref: b_phoenix.ref}})
        self.assertTrue(res.ok, res.summary)
        self.until(blocked_game, lambda s: s.state.phase == "postcombat_main" and s.state.active_player == "A")
        self.assertEqual(len(blocked_game.state.delayed_triggers), 0)
        assert_sentinel_hidden(self, blocked_game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_replay_hash_match(self, self, blocked_game)

    def test_combat_damage_value_e2e_fiend_of_the_shadows_no_human_rollback_control(self) -> None:
        require_catalog_card(self, self.db, "Fiend of the Shadows")
        require_catalog_card(self, self.db, "Grizzly Bears")
        sentinel = make_unique_sentinel("combat-damage-value", "fiend-no-human-hand")

        game = self.session(11280202)
        fiend = self.add(game.engine, "Fiend of the Shadows", seat="A", zone="battlefield", ref="fs-nh-src")
        self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="fs-nh-bear")
        self.add(game.engine, "Counterspell", seat="C", zone="hand", ref=sentinel)
        self._trim_hands_before_checkpoint(game, keep_refs=(sentinel,))
        self.checkpoint(game)

        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        self.priority(game, "A")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))

        self.assertIsNone(
            self._find_regen_action(game, "A", fiend.ref),
            "Fiend of the Shadows must not offer regenerate activation without a controlled Human",
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": f"activate:{fiend.ref}:ab3", "pay": "auto"}),
        )
        assert_replay_hash_match(self, self, game)

    def test_combat_damage_value_e2e_fiend_of_the_shadows_flying_evasion_privacy_and_replay(self) -> None:
        require_catalog_card(self, self.db, "Fiend of the Shadows")
        require_catalog_card(self, self.db, "Grizzly Bears")
        require_catalog_card(self, self.db, "Giant Spider")
        sentinel = make_unique_sentinel("combat-damage-value", "fiend-flying-hand")

        game = self.session(11280203)
        fiend = self.add(game.engine, "Fiend of the Shadows", seat="A", zone="battlefield", ref="fs-fly-src")
        fiend.acquired_control_turn_count = -1
        ground = self.add(game.engine, "Grizzly Bears", seat="B", zone="battlefield", ref="fs-fly-ground")
        ground.acquired_control_turn_count = -1
        reach = self.add(game.engine, "Giant Spider", seat="B", zone="battlefield", ref="fs-fly-reach")
        reach.acquired_control_turn_count = -1
        self.add(game.engine, "Counterspell", seat="B", zone="hand", ref=sentinel)
        self._trim_hands_before_checkpoint(game, keep_refs=(sentinel,))
        self.prepare(game)
        self.checkpoint(game)

        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[fiend.object_id]))

        life_before = game.state.players["B"].life
        self.attack(game, [(fiend, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        block_packet = game.packet("pilot:B", full=True)
        legal_blocks = ((block_packet.get("decision") or {}).get("ctx") or {}).get("legal_blocks") or {}
        self.assertNotIn(fiend.ref, legal_blocks.get(ground.ref, ()))
        self.assertIn(fiend.ref, legal_blocks.get(reach.ref, ()))
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:B", {"action_id": "block", "blocks": {ground.ref: fiend.ref}}),
        )
        res = game.act("pilot:B", {"action_id": "block", "blocks": {}})
        self.assertTrue(res.ok, res.summary)

        self.until(
            game,
            lambda s: (
                s.state.pending_decision is not None
                and s.state.pending_decision.kind == "choice.apnap"
            ),
        )
        self.assertEqual(game.state.players["B"].life, life_before - 3)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        sentinel_oid = next(
            oid for oid in game.state.players["B"].zones["hand"]
            if game.state.cards[oid].ref == sentinel
        )
        exile_res = game.act("pilot:B", {"action_id": "choose", "cards": [sentinel]})
        self.assertTrue(exile_res.ok, exile_res.summary)
        self.until(game, lambda s: s.state.phase_index >= 9)
        self.assertEqual(game.state.cards[sentinel_oid].zone, "exile")
        card_state = game.engine.state.cards[sentinel_oid]
        temp_perm = card_state.annotations.get("temporary_play_permission")
        self.assertIsNotNone(
            temp_perm,
            f"Expected temporary_play_permission on exiled {sentinel!r}, got annotations={card_state.annotations!r}",
        )
        self.assertEqual(temp_perm.get("player"), "A")
        self.assertEqual(temp_perm.get("zone"), "exile")
        self.assertEqual(temp_perm.get("linked_play_incarnation"), card_state.logical_object_id)
        assert_replay_hash_match(self, self, game)

    def test_combat_damage_value_e2e_fiend_of_the_shadows_regenerate_action_visibility(self) -> None:
        require_catalog_card(self, self.db, "Fiend of the Shadows")
        require_catalog_card(self, self.db, "Elite Vanguard")
        require_catalog_card(self, self.db, "Grizzly Bears")
        require_catalog_card(self, self.db, "Murder")
        sentinel = make_unique_sentinel("combat-damage-value", "fiend-regen-hand")

        game = self.session(11280204)
        fiend = self.add(game.engine, "Fiend of the Shadows", seat="A", zone="battlefield", ref="fs-rg-src")
        human = self.add(game.engine, "Elite Vanguard", seat="A", zone="battlefield", ref="fs-rg-human")
        non_human = self.add(game.engine, "Grizzly Bears", seat="A", zone="battlefield", ref="fs-rg-bear")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand", ref="fs-rg-kill")
        for idx in range(3):
            self.add(game.engine, "Swamp", seat="B", zone="battlefield", ref=f"fs-rg-s-{idx}")
        self.add(game.engine, "Counterspell", seat="C", zone="hand", ref=sentinel)
        self._trim_hands_before_checkpoint(game, keep_refs=(murder.ref, sentinel))
        self.checkpoint(game)

        self.until(game, lambda s: s.state.active_player == "A" and s.state.phase == "precombat_main")
        self.priority(game, "B")
        self._cast_from_hand(game, "B", murder.ref, targets=[fiend.ref])
        self.priority(game, "A")
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))

        regen_action = self._find_regen_action(game, "A", fiend.ref)
        self.assertIsNotNone(regen_action, "Expected legal Sacrifice-a-Human regenerate action while controlling Elite Vanguard")

        # Negative rollback control: paying Sacrifice a Human with a non-Human Bear fails atomically.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": regen_action["id"], "pay": "auto", "cost_cards": [non_human.ref]}),
        )
        self.assertEqual(game.state.cards[non_human.object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[human.object_id].zone, "battlefield")

        # Positive flow: sacrifice Elite Vanguard to grant regeneration shield, then resolve Murder.
        res = game.act("pilot:A", {"action_id": regen_action["id"], "pay": "auto", "cost_cards": [human.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.cards[human.object_id].zone, "graveyard")
        self.assertIsNone(self.resolve(game))

        saved = game.state.cards[fiend.object_id]
        self.assertEqual(saved.zone, "battlefield")
        self.assertTrue(saved.tapped)
        self.assertEqual(saved.regeneration_shields, 0)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:D"))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
