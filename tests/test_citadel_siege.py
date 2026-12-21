"""Verification tests for Citadel Siege (C16 & CM2 Breed Lethality).

Oracle text:
    As this enchantment enters, choose Khans or Dragons.
    • Khans — At the beginning of combat on your turn, put two +1/+1 counters
      on target creature you control.
    • Dragons — At the beginning of combat on each opponent's turn, tap target
      creature that player controls.

Official Scryfall rulings (oracle_id=40f66e21-5b60-4e42-927d-65397e7ad544, 2014-11-24):
1. Each of the last two abilities is linked to the first ability. If a permanent
   enters as a copy of a Siege, its controller makes a new choice. Copying an
   existing Siege on the battlefield does not inherit its chosen faction.
2. Each Siege has only the chosen ability while on the battlefield.
3. Khans and Dragons are anchor words connecting the entry choice to the ability.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from test_controller_creature_keyword_absence import register_card

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_designations import (
    ENTRY_DESIGNATION_CAPABILITY,
    ENTRY_FACTION_CAPABILITY,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.citadel_siege import CITADEL_SIEGE_CAPABILITY
from quorune.rules.khans_dragons_faction import khans_dragons_runtime_dependencies
from quorune.turn_step_owner import TURN_STEPS


PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "citadel_siege.json"
PROFILE = "commander_review"


def _registry_with_citadel_siege_fragment() -> CapabilityRegistry:
    raw_base = read_capability_registry_document(
        ROOT / "quorune" / "rules" / "capability-registry.json"
    )
    raw_frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing_ids = {entry["id"] for entry in raw_base["capabilities"]}
    extra = [
        entry for entry in raw_frag["capabilities"] if entry["id"] not in existing_ids
    ]
    raw_base["capabilities"] = [*raw_base["capabilities"], *extra]
    reg = CapabilityRegistry(raw_base)
    reg._evidence_fingerprint = load_default_capability_registry().evidence_fingerprint
    return reg


class SiegeProjectionTests(unittest.TestCase):
    def test_only_active_public_siege_choices_are_displayed(self):
        from quorune.card_inspection_projection import _project_permanent_designations
        from quorune.model import CardInstance

        def project(choice, *, visible=True, public=True, zone="battlefield", **status):
            card = CardInstance("object", "A1", "oracle", "Permanent", "A", "A", zone,
                                annotations={"chosen_faction": choice}, **status)
            row = {}
            _project_permanent_designations(row, card, visible=visible, cards={card.object_id: card},
                                            is_public=lambda _: public)
            return row

        for faction in ("Khans", "Dragons"):
            self.assertEqual(faction, project(faction)["chosen_faction"])
            for mask in ({"face_down": True}, {"phased_out": True}, {"visible": False}, {"public": False},
                         {"zone": "stack"}, {"zone": "graveyard"}, {"zone": "hand"}):
                self.assertNotIn("chosen_faction", project(faction, **mask), mask)
        for invalid in (None, "dragons", "private value", ["Khans"]):
            self.assertNotIn("chosen_faction", project(invalid))


class CitadelSiegeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not Path(PINNED_DB).exists():
            raise unittest.SkipTest(f"Pinned card database not found: {PINNED_DB}")
        cls.db = CardDatabase(Path(PINNED_DB))
        cls.default_registry = load_default_capability_registry()
        cls.registry = _registry_with_citadel_siege_fragment()
        cls.deck = DeckDefinition(
            "Citadel Siege verification",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _with_fragment_registry(self):
        return patch(
            "quorune.rules.capabilities.load_default_capability_registry",
            return_value=self.registry,
        )

    def _commit_siege_faction(self, game, card, faction: str, pending):
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        packet = game.packet("pilot:A", full=True)["decision"]
        offered = {
            row["id"].rsplit(":", 1)[-1]: row["id"]
            for row in packet["ctx"]["options"]
        }
        self.assertEqual({"Khans", "Dragons"}, set(offered))
        self.assertEqual("stack", game.state.cards[card.object_id].zone)
        before = authoritative_state_hash(game.state)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        command = {"action_id": "choose", "choices": {"replacement": offered[faction]}}
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertFalse(
            game.act(
                "pilot:A",
                {"action_id": "choose", "choices": {"replacement": "forged"}},
            ).ok
        )
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        entered = game.state.cards[card.object_id]
        self.assertEqual("battlefield", entered.zone)
        self.assertEqual(faction, entered.annotations.get("chosen_faction"))
        battlefield = game.packet("spectator", full=True)["state"]["players"]["A"]["bf"]
        self.assertEqual(faction, next(row["chosen_faction"] for row in battlefield if row["id"] == entered.ref))
        return entered

    def _enter_beginning_of_combat(self, game, seat: str) -> None:
        self.prepare(game, mana={})
        game.engine.permissions.invalidate_current()
        state = game.state
        state.pending_decision = None
        state.active_player = state.last_normal_turn_player = seat
        if state.current_turn is not None:
            state.current_turn = replace(state.current_turn, player=seat)
        state.phase_index = TURN_STEPS.index(("precombat_main", "main"))
        state.phase, state.step = "precombat_main", "main"
        state.priority_passes = []
        game.engine._grant_priority(seat)
        game.engine.pump()
        self.checkpoint(game)
        self.until(
            game,
            lambda s: (
                s.state.active_player == seat
                and s.state.step == "beginning_combat"
            ),
        )

    def _trigger(self, game, source):
        return next(
            (
                item
                for item in game.state.stack
                if item.source_object_id == source.object_id
                and item.context.get("event") == "step.begin"
            ),
            None,
        )

    def _legal_target_refs(self, game, seat: str) -> set[str]:
        decision = game.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual("semantic.target", decision.kind)
        packet = game.packet(f"pilot:{seat}", full=True)["decision"]
        return set(packet["ctx"]["target_schema"]["legal_refs"])

    def test_compile_exact_under_fragment_and_fail_closed_without_fragment(self) -> None:
        from tests.common import registry_without_capability

        withdrawn = registry_without_capability(CITADEL_SIEGE_CAPABILITY)
        citadel = self.db.lookup("Citadel Siege", fuzzy=False)
        self.assertIsNotNone(citadel)

        # Without the fragment, Citadel Siege fails closed with the fragment capability blocker.
        blocked_ir = compile_oracle_card(
            citadel,
            capability_registry=withdrawn,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", blocked_ir.status)
        self.assertTrue(blocked_ir.material_residuals)
        blockers = {
            blocker
            for residual in blocked_ir.material_residuals
            for blocker in residual.blockers
        }
        self.assertTrue(
            any(CITADEL_SIEGE_CAPABILITY in b for b in blockers),
            blockers,
        )

        # Under the fragment-augmented registry, all supported profiles compile exact.
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                exact_ir = compile_oracle_card(
                    citadel,
                    capability_registry=self.registry,
                    capability_profile=profile,
                )
                self.assertEqual("exact", exact_ir.status, exact_ir.material_residuals)
                self.assertEqual((), tuple(exact_ir.material_residuals))

        report, semantics = register_card(self.db, self.registry, "Citadel Siege")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = list(semantics.programs_for_oracle(citadel.oracle_id))
        self.assertEqual(3, len(programs))
        for program in programs:
            self.assertIn(ENTRY_DESIGNATION_CAPABILITY, program.capability_dependencies)
            self.assertIn(ENTRY_FACTION_CAPABILITY, program.capability_dependencies)

        # Mutations must fail closed in the compiler.
        for old, new in (
            ("choose Khans or Dragons", "choose Dragons or Khans"),
            ("put two +1/+1 counters", "put three +1/+1 counters"),
            ("target creature you control", "target permanent you control"),
            (
                "tap target creature that player controls",
                "destroy target creature that player controls",
            ),
        ):
            mutated = replace(citadel, oracle_text=citadel.oracle_text.replace(old, new))
            ir = compile_oracle_card(
                mutated,
                capability_registry=self.registry,
                capability_profile=PROFILE,
            )
            self.assertNotEqual("exact", ir.status, (old, new))
            self.assertTrue(ir.material_residuals, (old, new))

        # Runtime validator rejects altered branch shapes and stripped dependencies.
        branches = [p for p in programs if p.event == "step.begin"]
        self.assertEqual(2, len(branches))
        for branch in branches:
            self.assertIn(CITADEL_SIEGE_CAPABILITY, khans_dragons_runtime_dependencies(branch))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, event_condition=None))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, active_zone="graveyard"))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, cost_schema={"mana": "{1}"}))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, trigger_limit={"per_turn": 1}))
            for missing_cap in (
                ENTRY_FACTION_CAPABILITY,
                "target.revalidate_resolution",
                CITADEL_SIEGE_CAPABILITY,
            ):
                stripped = [
                    d for d in branch.capability_dependencies if d != missing_cap
                ]
                altered = replace(
                    branch,
                    capability_dependencies=stripped,
                    capability_closure=self.registry.closure(
                        stripped, profile=PROFILE
                    ).to_dict(),
                )
                decision = bind_semantic_program_runtime(
                    altered,
                    capability_registry=self.registry,
                    profile=PROFILE,
                )
                self.assertFalse(decision["strict"], missing_cap)
                self.assertIn(
                    f"capability:undeclared_runtime_dependency:{missing_cap}",
                    decision["blockers"],
                )

    def test_citadel_siege_khans_places_two_counters_at_own_beginning_of_combat(self) -> None:
        with self._with_fragment_registry():
            game = self.session(30570101)
            siege = self.add(game.engine, "Citadel Siege", zone="hand")
            bear_a = self.add(game.engine, "Grizzly Bears", seat="A", ref="citadel-a-bear")
            bear_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="citadel-b-bear")
            mirror = self.add(game.engine, "Mirage Mirror", seat="A")
            remove_siege = self.add(game.engine, "Disenchant", seat="B", zone="hand")
            for idx in range(2):
                self.add(game.engine, "Plains", seat="A", ref=f"citadel-a-plains-{idx}")
                self.add(game.engine, "Plains", seat="B", ref=f"citadel-b-plains-{idx}")
            for card in (siege, mirror, remove_siege):
                self.assert_closed(game, card)

            self.prepare(game, mana={"C": 2, "W": 2})
            self.checkpoint(game)
            self.cast_for(game, "A", siege)
            pending = self.resolve(game)
            entered = self._commit_siege_faction(game, siege, "Khans", pending)

            # Copy does NOT inherit chosen_faction.
            mirror_action = next(
                action
                for action in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                if action["id"].startswith(f"activate:{mirror.ref}:")
            )
            res = game.act(
                "pilot:A",
                {"action_id": mirror_action["id"], "targets": [entered.ref], "pay": "auto"},
            )
            self.assertTrue(res.ok, res.summary)
            self.resolve_top(game)
            self.assertEqual("Citadel Siege", game.engine.display_name(mirror.object_id))
            self.assertNotIn("chosen_faction", game.state.cards[mirror.object_id].annotations)

            # A's beginning of combat: Khans triggers once (mirror copy does not trigger).
            self._enter_beginning_of_combat(game, "A")
            trigger = self._trigger(game, siege)
            self.assertIsNotNone(trigger)
            self.assertEqual(0, self.trigger_count(game, mirror))
            legal_refs = self._legal_target_refs(game, "A")
            self.assertIn(bear_a.ref, legal_refs)
            self.assertNotIn(bear_b.ref, legal_refs)
            self.target(game, "A", [bear_a.ref])
            game = self.replay(game, load=True)
            self.resolve_top(game)
            self.assertEqual(2, game.state.cards[bear_a.object_id].counters.get("+1/+1", 0))
            self.assertEqual(0, game.state.cards[bear_b.object_id].counters.get("+1/+1", 0))
            self.assertFalse(game.state.cards[bear_b.object_id].tapped)

            # Opponent turns B, C, D do NOT trigger Khans or Dragons.
            for opp in ("B", "C", "D"):
                self._enter_beginning_of_combat(game, opp)
                self.assertIsNone(self._trigger(game, siege), opp)
                self.settle(game)

            # CR 400.7: leaving the battlefield clears chosen_faction.
            game.state.players["B"].mana_pool["W"] = 2
            self.checkpoint(game)
            self.cast_for(game, "B", remove_siege, [entered.ref])
            self.resolve_top(game)
            self.assertEqual("graveyard", game.state.cards[siege.object_id].zone)
            self.assertNotIn("chosen_faction", game.state.cards[siege.object_id].annotations)
            self.replay(game, load=True)

    def test_citadel_siege_dragons_taps_active_opponent_creature_in_four_seat_game(self) -> None:
        with self._with_fragment_registry():
            game = self.session(30570102)
            siege = self.add(game.engine, "Citadel Siege", zone="hand")
            bear_a = self.add(game.engine, "Grizzly Bears", seat="A", ref="dragons-a-bear")
            bear_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="dragons-b-bear")
            bear_c = self.add(game.engine, "Grizzly Bears", seat="C", ref="dragons-c-bear")
            self.assert_closed(game, siege)
            self.prepare(game, mana={"C": 2, "W": 2})
            self.checkpoint(game)
            self.cast_for(game, "A", siege)
            pending = self.resolve(game)
            self._commit_siege_faction(game, siege, "Dragons", pending)

            # A's beginning of combat does NOT trigger Dragons.
            self._enter_beginning_of_combat(game, "A")
            self.assertIsNone(self._trigger(game, siege))
            self.settle(game)

            # B's beginning of combat: only B's creature is a legal target.
            self._enter_beginning_of_combat(game, "B")
            trigger_b = self._trigger(game, siege)
            self.assertIsNotNone(trigger_b)
            legal_b = self._legal_target_refs(game, "A")
            self.assertEqual({bear_b.ref}, legal_b)
            self.target(game, "A", [bear_b.ref])
            game = self.replay(game, load=True)
            self.resolve_top(game)
            self.assertTrue(game.state.cards[bear_b.object_id].tapped)
            self.assertFalse(game.state.cards[bear_a.object_id].tapped)
            self.assertFalse(game.state.cards[bear_c.object_id].tapped)
            self.assertEqual(0, game.state.cards[bear_a.object_id].counters.get("+1/+1", 0))

            # C's beginning of combat: only C's creature is a legal target.
            self._enter_beginning_of_combat(game, "C")
            trigger_c = self._trigger(game, siege)
            self.assertIsNotNone(trigger_c)
            legal_c = self._legal_target_refs(game, "A")
            self.assertEqual({bear_c.ref}, legal_c)
            self.target(game, "A", [bear_c.ref])
            game = self.replay(game, load=True)
            self.resolve_top(game)
            self.assertTrue(game.state.cards[bear_c.object_id].tapped)

            # D's beginning of combat with zero creatures controlled by D: no trigger remains on stack.
            self._enter_beginning_of_combat(game, "D")
            self.settle(game)
            self.assertIsNone(self._trigger(game, siege))
            self.replay(game, load=True)

    def test_citadel_siege_khans_and_dragons_target_revalidation(self) -> None:
        with self._with_fragment_registry():
            # 1) Khans: targeted creature leaves the battlefield before resolution.
            game_k = self.session(30570103)
            siege_k = self.add(game_k.engine, "Citadel Siege", zone="hand")
            bear_k = self.add(game_k.engine, "Grizzly Bears", seat="A", ref="reval-k-bear")
            swords_k = self.add(game_k.engine, "Swords to Plowshares", seat="B", zone="hand")
            self.assert_closed(game_k, siege_k)
            self.assert_closed(game_k, swords_k)
            self.prepare(game_k, mana={"C": 2, "W": 2})
            self.checkpoint(game_k)
            self.cast_for(game_k, "A", siege_k)
            self._commit_siege_faction(game_k, siege_k, "Khans", self.resolve(game_k))
            self._enter_beginning_of_combat(game_k, "A")
            self.assertIsNotNone(self._trigger(game_k, siege_k))
            self.target(game_k, "A", [bear_k.ref])
            game_k.state.players["B"].mana_pool["W"] = 1
            self.checkpoint(game_k)
            self.cast_for(game_k, "B", swords_k, [bear_k.ref])
            self.resolve_top(game_k)
            self.assertEqual("exile", game_k.state.cards[bear_k.object_id].zone)
            # Trigger fizzles cleanly with no counters placed.
            self.resolve_top(game_k)
            self.assertEqual(0, game_k.state.cards[bear_k.object_id].counters.get("+1/+1", 0))
            self.replay(game_k, load=True)

            # 2) Dragons: targeted creature changes control before resolution -> fizzles cleanly.
            game_d = self.session(30570104)
            siege_d = self.add(game_d.engine, "Citadel Siege", zone="hand")
            bear_d = self.add(game_d.engine, "Grizzly Bears", seat="B", ref="reval-d-bear")
            self.assert_closed(game_d, siege_d)
            self.prepare(game_d, mana={"C": 2, "W": 2})
            self.checkpoint(game_d)
            self.cast_for(game_d, "A", siege_d)
            self._commit_siege_faction(game_d, siege_d, "Dragons", self.resolve(game_d))
            self._enter_beginning_of_combat(game_d, "B")
            self.assertIsNotNone(self._trigger(game_d, siege_d))
            self.target(game_d, "A", [bear_d.ref])
            # Change control from B to C through the engine owner before resolution.
            from quorune.control_effects import change_control

            change_control(
                game_d.engine,
                bear_d.object_id,
                "C",
                reason="test control change before Dragons resolution",
            )
            self.resolve_top(game_d)
            self.assertFalse(game_d.state.cards[bear_d.object_id].tapped)

    def test_citadel_siege_privacy_and_replay_deterministic(self) -> None:
        with self._with_fragment_registry():
            game = self.session(30570105)
            siege = self.add(game.engine, "Citadel Siege", zone="hand")
            bear_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="priv-b-bear")
            self.assert_closed(game, siege)
            self.prepare(game, mana={"C": 2, "W": 2})
            self.checkpoint(game)
            self.cast_for(game, "A", siege)
            pending = self.resolve(game)
            # While entry choice is pending, only controller A sees the decision packet.
            self.assertIsNotNone(game.packet("pilot:A", full=True)["decision"])
            for opp in ("B", "C", "D"):
                packet = game.packet(f"pilot:{opp}", full=True)
                self.assertIsNone(packet["decision"], opp)
                for row in packet["state"]["stack"]:
                    self.assertNotIn("chosen_faction", row)
            entered = self._commit_siege_faction(game, siege, "Dragons", pending)
            # Once on the battlefield, chosen_faction is public to all seats.
            for viewer in "ABCD":
                packet = game.packet(f"pilot:{viewer}", full=True)
                battlefield = packet["state"]["players"]["A"]["bf"]
                row = next(item for item in battlefield if item["id"] == entered.ref)
                self.assertEqual("Dragons", row["chosen_faction"], viewer)
            self.assertEqual("Dragons", entered.annotations.get("chosen_faction"))

            before_hash = authoritative_state_hash(game.state)
            replayed = self.replay(game, load=True)
            self.assertEqual(before_hash, authoritative_state_hash(replayed.state))

            battlefield = replayed.packet("spectator", full=True)["state"]["players"]["A"]["bf"]
            self.assertEqual("Dragons", next(row["chosen_faction"] for row in battlefield if row["id"] == entered.ref))
            self._enter_beginning_of_combat(replayed, "B")
            self.assertIsNotNone(self._trigger(replayed, siege))
            self.target(replayed, "A", [bear_b.ref])
            replayed = self.replay(replayed, load=True)
            self.resolve_top(replayed)
            self.assertTrue(replayed.state.cards[bear_b.object_id].tapped)
            final_hash = authoritative_state_hash(replayed.state)
            self.assertEqual(final_hash, authoritative_state_hash(self.replay(replayed, load=True).state))


if __name__ == "__main__":
    unittest.main()
