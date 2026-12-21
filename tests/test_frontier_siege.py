"""Verification of Frontier Siege (TDC Temur Roar).

Covers:
1. Exact whole-card compilation via `compile_oracle_card()` and strict runtime
   binding via `bind_semantic_program_runtime()` under the fragment-only
   capability declaration at `tests/fixtures/cap-fragments/frontier_siege.json`.
2. Fail-closed rejection without the fragment capability, on mutated printed
   Oracle text (entry order, mana bundle, flying keyword, opponent restriction),
   and on mutated runtime program shapes.
3. Official Scryfall rulings & 4-seat multiplayer gameplay:
   - Entry designation privacy while pending, wrong-principal/forged-choice
     rejection with unchanged authoritative state hash, public committed choice.
   - Khans: triggers at the beginning of BOTH precombat main and postcombat
     main phases, adds `{G}{G}` only to controller (not opponents), unused mana
     empties at phase end, Dragons flying ETB does not trigger, Mirage Mirror
     copy does not inherit the original permanent's choice, CR 400.7 reset on
     leaving the battlefield, and exact replay hash.
   - Dragons: triggers when a creature with flying enters under controller's
     control (ignores non-flyers and opponents' flyers), targets only a creature
     controller doesn't control (4-seat: B/C/D legal, A illegal), offers the
     optional fight choice AS THE ABILITY RESOLVES, simultaneous fight damage
     and SBAs, declining deals no damage, target leaving/control-change
     revalidation deals no damage, entrant leaving battlefield before resolution
     deals no damage, Khans main-phase triggers do not fire, privacy, and replay.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import sys
import unittest

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from test_controller_creature_keyword_absence import register_card as _register_card
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_designations import ENTRY_DESIGNATION_CAPABILITY, ENTRY_FACTION_CAPABILITY
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.frontier_siege import FRONTIER_SIEGE_CAPABILITY, frontier_siege_branch
from quorune.rules.khans_dragons_faction import khans_dragons_runtime_dependencies

PINNED_DB = resolve_pinned_card_db()
FRAGMENT_PATH = TESTS_DIR / "fixtures" / "cap-fragments" / "frontier_siege.json"
PROFILE = "commander_review"
REGISTRY_JSON = Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"


def _registry_with_fragment_caps(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(REGISTRY_JSON)
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    entries = caps if isinstance(caps, list) else list(caps.values())
    template = next(c for c in entries if c.get("status") == "trusted")
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field] = tests
        if isinstance(caps, list):
            if promoted["id"] in existing_ids:
                caps[:] = [promoted if c["id"] == promoted["id"] else c for c in caps]
            else:
                caps.append(promoted)
                existing_ids.add(promoted["id"])
        else:
            caps[promoted["id"]] = promoted
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class FrontierSiegeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not Path(PINNED_DB).exists():
            raise unittest.SkipTest(f"Pinned card database not found: {PINNED_DB}")
        cls.db = CardDatabase(Path(PINNED_DB))
        cls.base_registry = load_default_capability_registry()
        cls.registry = _registry_with_fragment_caps(cls.base_registry)
        cls.deck = DeckDefinition(
            "Frontier Siege verification",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session_with_frontier_cap(self, seed: int):
        game = self.session(seed)
        # Swap the engine's registry to the fragment-promoted registry so Frontier Siege
        # registers as trusted/strict in real gameplay without touching central shards.
        game.engine.capability_registry = self.registry
        return game

    def _register_frontier_siege(self, game) -> None:
        card = self.db.lookup("Frontier Siege", fuzzy=False)
        register_generated_programs(
            self.db,
            game.engine.semantics,
            (card,),
            capability_registry=self.registry,
            capability_profile=PROFILE,
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        programs = list(game.engine.semantics.programs_for_oracle(card.oracle_id))
        self.assertEqual(3, len(programs))

    def _commit_siege_faction(self, game, card, faction: str, pending):
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        packet = game.packet("pilot:A", full=True)["decision"]
        offered = {row["id"].rsplit(":", 1)[-1]: row["id"] for row in packet["ctx"]["options"]}
        self.assertEqual({"Khans", "Dragons"}, set(offered))
        self.assertEqual("stack", game.state.cards[card.object_id].zone)
        command = {"action_id": "choose", "choices": {"replacement": offered[faction]}}
        before = authoritative_state_hash(game.state)
        for viewer in "BCD":
            self.assertIsNone(game.packet(f"pilot:{viewer}", full=True)["decision"])
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "choices": {"replacement": "forged"}}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        entered = game.state.cards[card.object_id]
        self.assertEqual("battlefield", entered.zone)
        self.assertEqual(faction, entered.annotations.get("chosen_faction"))
        return entered

    def _trigger(self, game, source, event: str):
        return next(
            (
                item
                for item in game.state.stack
                if item.source_object_id == source.object_id and item.context.get("event") == event
            ),
            None,
        )

    def _advance_to_phase_step(self, game, target_seat: str, target_phase: str, target_step: str, *, max_steps: int = 120):
        for _ in range(max_steps):
            if (
                game.state.active_player == target_seat
                and game.state.phase == target_phase
                and game.state.step == target_step
            ):
                return
            pending = game.state.pending_decision
            if pending is None:
                game.engine.advance_step()
                continue
            if pending.kind == "priority":
                res = game.act(f"pilot:{pending.actors[0]}", {"action_id": "pass"})
                self.assertTrue(res.ok, res.summary)
                continue
            if pending.kind == "combat.attackers":
                res = game.act(f"pilot:{pending.actors[0]}", {"action_id": "attack", "attackers": {}})
                self.assertTrue(res.ok, res.summary)
                continue
            if pending.kind == "combat.blockers":
                res = game.act(f"pilot:{pending.actors[0]}", {"action_id": "block", "blocks": {}})
                self.assertTrue(res.ok, res.summary)
                continue
            if pending.kind == "cleanup.discard":
                actor = pending.actors[0]
                ctx = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
                res = game.act(
                    f"pilot:{actor}",
                    {"action_id": "discard", "cards": [r["id"] for r in ctx["hand"][:ctx["count"]]]},
                )
                self.assertTrue(res.ok, res.summary)
                continue
            raise AssertionError(f"Unexpected pending decision: {pending.kind} ({pending.actors})")
        raise AssertionError(
            f"Did not reach ({target_seat}, {target_phase}, {target_step}); "
            f"at ({game.state.active_player}, {game.state.phase}, {game.state.step})"
        )

    def _optional_choice(self, game, seat: str, accept: bool):
        pending = game.state.pending_decision
        self.assertIsNotNone(pending, "expected optional fight decision at resolution")
        self.assertEqual("semantic.choice", pending.kind)
        self.assertEqual([seat], pending.actors)
        for viewer in "ABCD":
            if viewer != seat:
                self.assertIsNone(game.packet(f"pilot:{viewer}", full=True)["decision"])
        # Wrong principal rejected with unchanged hash
        before = authoritative_state_hash(game.state)
        other = "B" if seat == "A" else "A"
        self.assertFalse(game.act(f"pilot:{other}", {"action_id": "choose", "choice": "yes"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        payload = pending.payload_by_actor[seat]
        options = payload.get("options") or payload.get("choices") or ()
        if options:
            want_decline = not accept
            chosen = next(
                (
                    o for o in options
                    if (
                        ("decline" in str(o).casefold() or "no" == str(o).casefold() or "skip" in str(o).casefold())
                        if want_decline
                        else ("decline" not in str(o).casefold() and "no" != str(o).casefold() and "skip" not in str(o).casefold())
                    )
                ),
                None,
            )
            value = chosen["id"] if isinstance(chosen, dict) and "id" in chosen else chosen
            res = game.act(f"pilot:{seat}", {"action_id": "choose", "choice": value})
            self.assertTrue(res.ok, f"{res.summary} payload={payload!r}")
            return
        res = game.act(f"pilot:{seat}", {"action_id": "choose", "choice": "apply" if accept else "decline"})
        self.assertTrue(res.ok, f"{res.summary} payload={payload!r}")

    def test_frontier_siege_exact_under_fragment_and_fails_closed_without_or_on_mutation(self) -> None:
        from tests.common import registry_without_capability

        withdrawn = registry_without_capability(FRONTIER_SIEGE_CAPABILITY)
        card = self.db.lookup("Frontier Siege", fuzzy=False)

        # Without fragment cap: honestly fails closed.
        unpromoted_ir = compile_oracle_card(
            card, capability_registry=withdrawn, capability_profile=PROFILE
        )
        self.assertNotEqual("exact", unpromoted_ir.status)
        self.assertTrue(unpromoted_ir.material_residuals)

        # Under fragment cap: compiles exact with zero residuals and strict runtime binding.
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), tuple(ir.material_residuals))

        report, semantics = _register_card(self.db, self.registry, "Frontier Siege")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        programs = list(semantics.programs_for_oracle(card.oracle_id))
        self.assertEqual(3, len(programs))
        for program in programs:
            self.assertIn(ENTRY_DESIGNATION_CAPABILITY, program.capability_dependencies)
            self.assertIn(ENTRY_FACTION_CAPABILITY, program.capability_dependencies)

        # Mutated Oracle text fails closed.
        for old, new in (
            ("choose Khans or Dragons", "choose Dragons or Khans"),
            ("add {G}{G}.", "add {G}{G}{G}."),
            ("with flying enters", "with trample enters"),
            ("creature you don't control", "creature an opponent controls"),
        ):
            mutated = replace(card, oracle_text=card.oracle_text.replace(old, new))
            mut_ir = compile_oracle_card(mutated, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertNotEqual("exact", mut_ir.status, (old, new))
            self.assertTrue(mut_ir.material_residuals, (old, new))

        # Mutated runtime program shapes fail closed.
        branches = [p for p in programs if p.event in ("step.begin", "permanent.enter")]
        self.assertEqual(2, len(branches))
        for branch in branches:
            deps = khans_dragons_runtime_dependencies(branch)
            self.assertIn(FRONTIER_SIEGE_CAPABILITY, deps)
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, event_condition=None))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, active_zone="graveyard"))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, cost_schema={"mana": "{1}"}))
            with self.assertRaises(ValueError):
                khans_dragons_runtime_dependencies(replace(branch, trigger_limit={"per_turn": 1}))
            stripped = [d for d in branch.capability_dependencies if d != ENTRY_FACTION_CAPABILITY]
            altered = replace(
                branch,
                capability_dependencies=stripped,
                capability_closure=self.registry.closure(stripped, profile=PROFILE).to_dict(),
            )
            decision = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(decision["strict"])
            self.assertIn(
                f"capability:undeclared_runtime_dependency:{ENTRY_FACTION_CAPABILITY}",
                decision["blockers"],
            )

        with self.assertRaises(ValueError):
            frontier_siege_branch("Jeskai")

    def test_frontier_siege_khans_adds_gg_each_main_phase_with_privacy_copy_and_replay(self) -> None:
        game = self._session_with_frontier_cap(30461001)
        self._register_frontier_siege(game)
        siege = self.add(game.engine, "Frontier Siege", zone="hand")
        flyer = self.add(game.engine, "Suntail Hawk", zone="hand")
        opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="fs-k-opp-bear")
        mirror = self.add(game.engine, "Mirage Mirror")
        remove_siege = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        for idx in range(2):
            self.add(game.engine, "Plains", ref=f"fs-mirror-mana-{idx}")
        self.add(game.engine, "Plains", seat="B", ref="fs-k-b-plains-1")
        self.add(game.engine, "Plains", seat="B", ref="fs-k-b-plains-2")
        for card in (siege, flyer, opp_bear, mirror, remove_siege):
            self.assert_closed(game, card)

        self.prepare(game, mana={"C": 3, "G": 1, "W": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", siege)
        pending = self.resolve(game)
        entered = self._commit_siege_faction(game, siege, "Khans", pending)

        # Official ruling: copy does NOT inherit the original permanent's choice.
        mirror_action = next(
            action
            for action in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if action["id"].startswith(f"activate:{mirror.ref}:")
        )
        res = game.act("pilot:A", {"action_id": mirror_action["id"], "targets": [entered.ref], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.resolve_top(game)
        self.assertEqual("Frontier Siege", game.engine.display_name(mirror.object_id))
        self.assertNotIn("chosen_faction", game.state.cards[mirror.object_id].annotations)

        # Casting a flying creature under A must NOT trigger Dragons when Khans was chosen.
        self.prepare(game, mana={"W": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", flyer)
        self.resolve_top(game)
        self.assertEqual(0, self.trigger_count(game, siege))

        # Opponent B's main phase must NOT trigger A's Khans ability.
        self._advance_to_phase_step(game, "B", "precombat_main", "main")
        self.assertIsNone(self._trigger(game, siege, "step.begin"))
        self.assertEqual(0, game.state.players["A"].mana_pool.get("G", 0))

        # Advance to A's precombat main phase -> triggers and adds {G}{G}.
        self._advance_to_phase_step(game, "A", "precombat_main", "main")
        pre_trigger = self._trigger(game, siege, "step.begin")
        self.assertIsNotNone(pre_trigger)
        self.assertEqual(0, self.trigger_count(game, mirror))
        before_g = game.state.players["A"].mana_pool.get("G", 0)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(before_g + 2, game.state.players["A"].mana_pool.get("G", 0))

        # Advance to A's postcombat main phase -> unused mana emptied at phase end, then adds {G}{G} again!
        self._advance_to_phase_step(game, "A", "postcombat_main", "main")
        post_trigger = self._trigger(game, siege, "step.begin")
        self.assertIsNotNone(post_trigger)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("G", 0))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(2, game.state.players["A"].mana_pool.get("G", 0))

        # CR 400.7: leaving battlefield clears chosen_faction.
        game.state.players["B"].mana_pool["W"] = 2
        self.checkpoint(game)
        self.cast_for(game, "B", remove_siege, [entered.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[siege.object_id].zone)
        self.assertNotIn("chosen_faction", game.state.cards[siege.object_id].annotations)
        self.replay(game, load=True)

    def test_frontier_siege_dragons_flying_etb_optional_fight_multiplayer_and_replay(self) -> None:
        game = self._session_with_frontier_cap(30461002)
        self._register_frontier_siege(game)
        siege = self.add(game.engine, "Frontier Siege", zone="hand")
        ground_ally = self.add(game.engine, "Grizzly Bears", zone="hand", ref="fs-d-ground")
        flyer_a = self.add(game.engine, "Serra Angel", zone="hand", ref="fs-d-serra")
        opp_flyer = self.add(game.engine, "Suntail Hawk", seat="B", ref="fs-d-opp-flyer")
        opp_c_creature = self.add(game.engine, "Grizzly Bears", seat="C", ref="fs-d-c-bear")
        own_blocker = self.add(game.engine, "Grizzly Bears", seat="A", ref="fs-d-own-bear")
        for card in (siege, ground_ally, flyer_a, opp_flyer, opp_c_creature, own_blocker):
            self.assert_closed(game, card)

        self.prepare(game, mana={"C": 3, "G": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", siege)
        pending = self.resolve(game)
        self._commit_siege_faction(game, siege, "Dragons", pending)

        # Non-flying creature entering under A does NOT trigger Dragons.
        self.prepare(game, mana={"C": 1, "G": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", ground_ally)
        self.resolve_top(game)
        self.assertIsNone(self._trigger(game, siege, "permanent.enter"))

        # Flying creature entering under opponent B does NOT trigger A's Dragons.
        game.engine.move_card(opp_flyer.object_id, "battlefield", reason="test_opp_flyer_entry")
        self.assertIsNone(self._trigger(game, siege, "permanent.enter"))

        # Flying creature entering under A triggers Dragons!
        self.prepare(game, mana={"C": 3, "W": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", flyer_a)
        self.resolve_top(game)
        trigger = self._trigger(game, siege, "permanent.enter")
        self.assertIsNotNone(trigger)

        # Target must be a creature controller A does NOT control (A's own bear excluded, C's bear legal).
        pending_target = game.state.pending_decision
        self.assertIsNotNone(pending_target)
        self.assertEqual(("semantic.target", ["A"]), (pending_target.kind, pending_target.actors))
        legal_refs = set(pending_target.payload_by_actor["A"]["target_schema"]["legal_refs"])
        self.assertNotIn(own_blocker.ref, legal_refs)
        self.assertIn(opp_c_creature.ref, legal_refs)
        self.assertIn(opp_flyer.ref, legal_refs)

        # Choose C's 2/2 bear (4-seat multiplayer targeting!).
        self.target(game, "A", [opp_c_creature.ref])
        game = self.replay(game, load=True)

        # Optional fight is decided AS THE ABILITY RESOLVES.
        self.resolve(game)
        self._optional_choice(game, "A", accept=True)
        self.settle(game)

        # Serra Angel (4/4) fights Grizzly Bears (2/2): bear dies, Serra Angel survives with 2 damage marked.
        self.assertEqual("graveyard", game.state.cards[opp_c_creature.object_id].zone)
        serra_state = game.state.cards[flyer_a.object_id]
        self.assertEqual("battlefield", serra_state.zone)
        self.assertEqual(2, serra_state.marked_damage)

        # Next main phase must NOT trigger Khans when Dragons was chosen.
        self._advance_to_phase_step(game, "A", "postcombat_main", "main")
        self.assertIsNone(self._trigger(game, siege, "step.begin"))
        self.replay(game, load=True)

    def test_frontier_siege_dragons_decline_and_target_or_entrant_revalidation(self) -> None:
        game = self._session_with_frontier_cap(30461003)
        self._register_frontier_siege(game)
        siege = self.add(game.engine, "Frontier Siege", zone="hand")
        flyer_1 = self.add(game.engine, "Serra Angel", zone="hand", ref="fs-r-flyer-1")
        flyer_2 = self.add(game.engine, "Serra Angel", zone="hand", ref="fs-r-flyer-2")
        flyer_3 = self.add(game.engine, "Serra Angel", zone="hand", ref="fs-r-flyer-3")
        opp_bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="fs-r-opp-bear")
        remove_bear = self.add(game.engine, "Swords to Plowshares", seat="C", zone="hand", ref="fs-r-stp-c")
        remove_flyer = self.add(game.engine, "Swords to Plowshares", seat="D", zone="hand", ref="fs-r-stp-d")
        self.add(game.engine, "Plains", seat="C", ref="fs-r-c-plains")
        self.add(game.engine, "Plains", seat="D", ref="fs-r-d-plains")
        for card in (siege, flyer_1, flyer_2, flyer_3, opp_bear, remove_bear, remove_flyer):
            self.assert_closed(game, card)

        self.prepare(game, mana={"C": 3, "G": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", siege)
        pending = self.resolve(game)
        self._commit_siege_faction(game, siege, "Dragons", pending)

        # Case 1: Controller declines optional fight -> NO damage dealt.
        self.prepare(game, mana={"C": 3, "W": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", flyer_1)
        self.resolve_top(game)
        self.target(game, "A", [opp_bear.ref])
        self.resolve(game)
        self._optional_choice(game, "A", accept=False)
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[opp_bear.object_id].zone)
        self.assertEqual(0, game.state.cards[opp_bear.object_id].marked_damage)
        self.assertEqual(0, game.state.cards[flyer_1.object_id].marked_damage)
        game = self.replay(game, load=True)

        # Case 2: Target creature removed before resolution -> fizzles, NO damage to entrant.
        self.prepare(game, mana={"C": 3, "W": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", flyer_2)
        self.resolve_top(game)
        self.target(game, "A", [opp_bear.ref])
        game.engine.move_card(opp_bear.object_id, "exile", reason="test_target_removed")
        self.checkpoint(game)
        self.resolve_top(game)
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[flyer_2.object_id].zone)
        self.assertEqual(0, game.state.cards[flyer_2.object_id].marked_damage)
        game = self.replay(game, load=True)

        # Case 3: Entering creature leaves battlefield before resolution -> NO damage to target.
        opp_bear_2 = self.add(game.engine, "Grizzly Bears", seat="B", ref="fs-r-opp-bear-2")
        self.prepare(game, mana={"C": 3, "W": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", flyer_3)
        self.resolve_top(game)
        self.target(game, "A", [opp_bear_2.ref])
        game.engine.move_card(flyer_3.object_id, "exile", reason="test_entrant_removed")
        self.checkpoint(game)
        self.resolve(game)
        if game.state.pending_decision is not None and game.state.pending_decision.kind != "priority":
            self._optional_choice(game, "A", accept=True)
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[opp_bear_2.object_id].zone)
        self.assertEqual(0, game.state.cards[opp_bear_2.object_id].marked_damage)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
