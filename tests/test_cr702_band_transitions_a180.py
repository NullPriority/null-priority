"""CR 702.22h-i through declared, entering and status-only blocks."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attack_transition_engine_adapter import commit_engine_attack_declaration
from quorune.block_transition_engine_adapter import (
    commit_engine_block_declaration, commit_engine_blocked_status, commit_engine_put_blocking,
)
from quorune.block_transitions import BlockTransitionEvent
from quorune.carddb import CardDatabase
from quorune.combat_relationship_state import BlockDeclarationAssignment
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import StateInvariantError
from quorune.model import CombatState
from quorune.record import authoritative_state_hash
from quorune.rules import fight_block_group_draw
from quorune.rules.banding import prepare_attack_bands
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class BlockedBandTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "blocked-bands.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "banding-cards.json", "forced-block-status-cards.json",
            "rampage-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Blocked bands", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def attackers(self, game):
        hero = self.add(game.engine, "Benalish Hero")
        partner = self.add(game.engine, "Wind Drake")
        separate = self.add(game.engine, "Grizzly Bears")
        for card in (hero, partner, separate):
            card.acquired_control_turn_count = -1
        return hero, partner, separate

    def staged_band(self, seed):
        game = self.session(seed)
        engine = game.engine
        hero, partner, separate = self.attackers(game)
        blocker = self.add(engine, "Generic Bound Body", seat="B")
        engine.state.active_player = "A"
        engine.state.phase, engine.state.step = "combat", "declare_blockers"
        engine.state.combat = CombatState()
        chosen = [(card, {"target": "B", "kind": "player", "defending_player": "B"})
                  for card in (hero, partner, separate)]
        bands = prepare_attack_bands(engine, chosen, [[partner.ref, hero.ref]])
        commit_engine_attack_declaration(engine, controller="A", chosen=chosen, bands=bands)
        engine.state.combat.attackers_declared = True
        engine.state.combat.blockers_declared = True
        return engine, hero, partner, separate, blocker

    def test_entering_and_declared_creatures_create_the_same_pairs(self):
        # 702.22h. Two anchor choices never double a relationship. A ground
        # creature indirectly blocking the flyer does not need flying or reach.
        for mode in ("declared", "enter", "enter-both"):
            with self.subTest(mode=mode):
                engine, hero, partner, separate, blocker = self.staged_band(702221001)
                pairs = tuple(BlockDeclarationAssignment(blocker.object_id, target.object_id)
                              for target in (hero, partner))
                if mode == "declared":
                    committed = commit_engine_block_declaration(
                        engine, controller="B", chosen=((blocker, hero),),
                    )
                else:
                    with patch.object(engine, "_dispatch_semantic_event",
                                      wraps=engine._dispatch_semantic_event) as events:
                        committed = commit_engine_put_blocking(
                            engine, controller="B", assignments=pairs[:1] if mode == "enter" else pairs,
                        )
                    kinds = [call.args[0] for call in events.call_args_list]
                    self.assertEqual(2, kinds.count("creature.becomes_blocked"))
                    self.assertEqual(2, kinds.count("creature.becomes_blocked_by"))
                    self.assertNotIn("creature.blocks", kinds)
                    before = authoritative_state_hash(engine.state)
                    self.assertEqual((), commit_engine_put_blocking(engine, controller="B", assignments=pairs))
                    self.assertEqual(before, authoritative_state_hash(engine.state))
                self.assertEqual(pairs, committed)
                self.assertEqual({hero.object_id: [blocker.object_id], partner.object_id: [blocker.object_id]},
                                 engine.state.combat.blockers)
                self.assertNotIn(separate.object_id, engine.state.combat.blockers)

    def test_invalid_and_repeated_entry_cannot_partially_expand_a_band(self):
        engine, hero, partner, _, blocker = self.staged_band(702221002)
        pair = BlockDeclarationAssignment(blocker.object_id, hero.object_id)
        bad = BlockDeclarationAssignment("missing", partner.object_id)
        before = authoritative_state_hash(engine.state)
        for assignments in ((pair, pair), (pair, bad)):
            with self.assertRaises(StateInvariantError):
                commit_engine_put_blocking(engine, controller="B", assignments=assignments)
            self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertEqual((), commit_engine_put_blocking(engine, controller="C", assignments=(pair,)))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        with patch.object(engine, "_dispatch_semantic_event", side_effect=RuntimeError("observer")):
            with self.assertRaisesRegex(RuntimeError, "observer"):
                commit_engine_put_blocking(engine, controller="B", assignments=(pair,))
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertIsNone(engine.state.cards[blocker.object_id].blocking)
        self.assertEqual(2, len(commit_engine_put_blocking(engine, controller="B", assignments=(pair,))))

    def test_status_batch_is_simultaneous_and_does_not_manufacture_a_blocker(self):
        engine, hero, partner, separate, blocker = self.staged_band(702221003)
        members = {hero.object_id, partner.object_id}
        calls = []

        def observe(name, context, **kwargs):
            if name == "creature.becomes_blocked":
                self.assertEqual(members, set(engine.state.combat.blockers))
                calls.append(context["card"])
            return []

        with (
            patch.object(engine, "_dispatch_semantic_event", side_effect=observe),
            patch.object(fight_block_group_draw, "observed", return_value=True),
            patch.object(fight_block_group_draw, "dispatch", return_value=[]) as group,
        ):
            self.assertTrue(commit_engine_blocked_status(engine, partner))
            self.assertCountEqual([hero.ref, partner.ref], calls)
            group.assert_called_once()
            self.assertEqual(2, len(group.call_args.kwargs["participants"]))
            self.assertEqual("blocked", group.call_args.kwargs["origin"])
            self.assertEqual({oid: [] for oid in members}, engine.state.combat.blockers)
            self.assertIsNone(blocker.blocking)
            before = authoritative_state_hash(engine.state)
            self.assertFalse(commit_engine_blocked_status(engine, hero))
            self.assertEqual(before, authoritative_state_hash(engine.state))
            self.assertEqual(1, group.call_count)
            self.assertNotIn(separate.object_id, engine.state.combat.blockers)
            # Adding a creature after blocked status cannot retrigger it.
            committed = commit_engine_put_blocking(engine, controller="B", assignments=(
                BlockDeclarationAssignment(blocker.object_id, hero.object_id),
            ))
            self.assertEqual(2, len(committed))
            self.assertEqual(2, len(calls))
            self.assertEqual(1, group.call_count)

    def test_second_status_failure_rolls_back_first_status_and_all_trigger_work(self):
        engine, hero, partner, _, _ = self.staged_band(702221004)
        before = authoritative_state_hash(engine.state)
        with patch.object(engine, "_dispatch_semantic_event",
                          side_effect=[[], RuntimeError("second member")]) as dispatch:
            with self.assertRaisesRegex(RuntimeError, "second member"):
                commit_engine_blocked_status(engine, hero)
        self.assertEqual(2, dispatch.call_count)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertFalse(engine.state.combat.blockers)
        self.assertTrue(commit_engine_blocked_status(engine, engine.state.cards[partner.object_id]))
        self.assertEqual({hero.object_id: [], partner.object_id: []}, engine.state.combat.blockers)

    def test_paid_curtain_blocks_both_members_and_keeps_the_draw_private_on_replay(self):
        game = self.session(702221005)
        hero, partner, separate = self.attackers(game)
        curtain = self.add(game.engine, "Curtain of Light", seat="B", zone="hand")
        for n in range(2):
            self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"curtain-mana-{n}")
        self.prepare(game)
        self.checkpoint(game)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.attackers")
        command = {"action_id": "attack", "attacks": {card.ref: "B" for card in (hero, partner, separate)},
                   "bands": {hero.ref: hero.ref, partner.ref: hero.ref}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.until(game, lambda s: s.state.step == "declare_blockers" and s.state.combat.blockers_declared)
        self.assertEqual({}, game.state.combat.blockers)
        self.cast(game, "B", curtain, [partner.ref])
        hand = set(game.state.players["B"].zones["hand"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({hero.object_id: [], partner.object_id: []}, game.state.combat.blockers)
        transitions = [
            BlockTransitionEvent.from_dict(event.details["transition"])
            for event in game.state.events if event.code == "combat.block_transition"
            and event.details["transition"]["schema_version"] == 2
        ]
        self.assertEqual(2, len({event.transition_id for event in transitions}))
        self.assertEqual([hero.object_id, partner.object_id],
                         [event.participants[0].object_id for event in transitions])
        self.assertTrue(all(not event.assignments for event in transitions))
        drawn, = set(game.state.players["B"].zones["hand"]) - hand
        game = self.replay(game, load=True)
        for seat in "ACD":
            self.assertNotIn(game.state.cards[drawn].ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.until(game, lambda s: s.state.step == "end_combat")
        self.assertEqual(38, game.state.players["B"].life, "only the separate Bears deal damage")
        self.replay(game, load=True)

    def test_status_only_block_creates_one_rampage_without_a_phantom_blocker(self):
        # 702.22i, 702.23a-b, 702.19d. The untargeted trampler becomes blocked
        # once, counts zero creatures, then assigns all power to the defender.
        game = self.session(702221006)
        hero = self.add(game.engine, "Benalish Hero")
        giant = self.add(game.engine, "Craw Giant")
        curtain = self.add(game.engine, "Curtain of Light", seat="C", zone="hand")
        for n in range(2):
            self.add(game.engine, "Generic Bound Plains", seat="C", ref=f"rampage-mana-{n}")
        hero.acquired_control_turn_count = giant.acquired_control_turn_count = -1
        self.prepare(game)
        self.checkpoint(game)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.attackers")
        accepted = game.act("pilot:A", {
            "action_id": "attack", "attacks": {hero.ref: "B", giant.ref: "B"},
            "bands": [[hero.ref, giant.ref]],
        })
        self.assertTrue(accepted.ok, accepted.summary)
        self.until(game, lambda s: s.state.step == "declare_blockers" and s.state.combat.blockers_declared)
        self.cast(game, "C", curtain, [hero.ref])
        self.resolve_top(game)
        self.assertEqual({hero.object_id: [], giant.object_id: []}, game.state.combat.blockers)
        rampage, = game.state.stack
        self.assertEqual("rampage", rampage.context["block_keyword_trigger"]["kind"])
        self.assertEqual(giant.object_id, rampage.source_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(6, game.engine._numeric_stat(giant.object_id, "power"))
        self.until(game, lambda s: s.state.step == "end_combat")
        self.assertEqual(34, game.state.players["B"].life)
        self.assertEqual(40, game.state.players["C"].life)
        self.replay(game, load=True)
