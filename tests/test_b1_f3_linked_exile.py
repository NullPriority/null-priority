"""Focused F3 Pass #2 tests for unified normal-cost linked exile play."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as untap_fixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.deck import DeckDefinition, DeckEntry
from quorune.linked_ability_exile_model import (
    LINKED_ABILITY_EXILE_ANNOTATION,
    LINKED_ABILITY_EXILE_CAPABILITY,
)
from quorune.linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.activation.turn_event_conditions import ACTIVATION_TURN_EVENT_CAPABILITY
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.linked_exile_play import (
    LINKED_EXILE_PLAY_CAPABILITY,
    LINKED_EXILE_PLAY_FIELD,
    LINKED_EXILE_PLAY_HANDLER,
    MODE_COMBAT_DAMAGE_PLAYER_TOP,
    MODE_UPKEEP_OWN_TOP,
    LinkedExilePlaySpec,
    linked_exile_play_dependencies,
    linked_exile_play_top_effect,
)
from quorune.rules.linked_landfall_play import exploration_program_dependencies
from quorune.semantic_runtime.linked_exile_play import controller_linked_exile_play_permissions
from test_controller_creature_keyword_absence import register_card


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        str(ROOT / "local" / "test-data" / "ci.sqlite3"),
    )
)
PROFILE = "commander_review"


class F3LinkedExilePlayTests(InheritedNativeFixture, unittest.TestCase):
    playing = untap_fixture.NextPlayerUntapRestrictionTests.playing
    activate = untap_fixture.NextPlayerUntapRestrictionTests.activate

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "F3 Linked Exile Fixture",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def pass_stack(self, game, *, stop_for_decision: bool = False) -> None:
        for _ in range(40):
            if not game.state.stack:
                return
            decision = game.state.pending_decision
            if decision.kind != "priority":
                if stop_for_decision:
                    return
                raise AssertionError(f"Unexpected pending decision while resolving stack: {decision.kind}")
            seat = decision.actors[0]
            result = game.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(result.ok, result.summary)
        raise AssertionError("Stack did not empty within 40 passes")

    def advance_to(self, game, *, target_player: str, target_step: str) -> None:
        for _ in range(400):
            if game.state.active_player == target_player and game.state.step == target_step:
                return
            decision = game.state.pending_decision
            seat = decision.actors[0]
            if decision.kind == "priority":
                result = game.act(f"pilot:{seat}", {"action_id": "pass"})
            elif decision.kind == "combat.attackers":
                result = game.act(f"pilot:{seat}", {"action_id": "attack", "attacks": {}})
            elif decision.kind == "combat.blockers":
                result = game.act(f"pilot:{seat}", {"action_id": "block", "blocks": {}})
            else:
                raise AssertionError(f"Unexpected decision advancing to {target_player}/{target_step}: {decision.kind}")
            self.assertTrue(result.ok, result.summary)
        raise AssertionError(
            f"Did not reach {target_player}/{target_step} (at {game.state.active_player}/{game.state.step}, "
            f"phase={game.state.phase}, decision={game.state.pending_decision.kind}, stack={len(game.state.stack)})"
        )

    def test_compiler_and_binding_fail_closed_for_all_three_cards(self) -> None:
        cases = (
            (
                "Nightveil Specter",
                (
                    ("deals combat damage to a player", "deals damage to a player"),
                    ("exiled with this creature", "exiled with another creature"),
                ),
                (LINKED_EXILE_PLAY_CAPABILITY, LINKED_ABILITY_EXILE_CAPABILITY),
            ),
            (
                "Theater of Horrors",
                (
                    ("During your turn, if an opponent lost life this turn, ", "If an opponent lost life this turn, "),
                    ("At the beginning of your upkeep,", "At the beginning of your end step,"),
                ),
                (LINKED_EXILE_PLAY_CAPABILITY, LINKED_ABILITY_EXILE_CAPABILITY, ACTIVATION_TURN_EVENT_CAPABILITY),
            ),
            (
                "Savvy Trader",
                (
                    ("target permanent card from your graveyard", "target creature card from your graveyard"),
                    ("from your graveyard", "from an opponent's graveyard"),
                ),
                (LINKED_EXILE_PLAY_CAPABILITY, LINKED_ABILITY_EXILE_CAPABILITY),
            ),
        )
        for name, mutations, required_caps in cases:
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                compiled = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", compiled.status, compiled.material_residuals)
                self.assertEqual((), compiled.material_residuals)

                binding, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                self.assertTrue(binding["compatible_ready"], binding["blockers"])

                programs = semantics.programs_for_oracle(record.oracle_id)
                for cap in required_caps:
                    program = next(p for p in programs if cap in p.capability_dependencies)
                    reduced = [c for c in program.capability_dependencies if c != cap]
                    closure = self.registry.closure(reduced, profile=PROFILE).to_dict() if reduced else None
                    tampered = replace(program, capability_dependencies=reduced, capability_closure=closure)
                    self.assertFalse(
                        bind_semantic_program_runtime(
                            tampered, capability_registry=self.registry, profile=PROFILE,
                        )["strict"],
                        f"Expected missing {cap} to fail strict binding for {name}",
                    )

                for old, new in mutations:
                    self.assertIn(old, record.oracle_text)
                    changed = replace(record, oracle_text=record.oracle_text.replace(old, new, 1))
                    mutated = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
                    self.assertNotEqual("exact", mutated.status, f"Mutation {old!r}->{new!r} stayed exact for {name}")

        # Descriptor and payload validation must fail closed.
        pair = LINKED_ABILITY_BINDING_PREFIX + "a" * 24
        valid = LinkedExilePlaySpec(pair, own_turn_only=True, require_opponent_lost_life=True).descriptor()
        self.assertEqual(valid, LinkedExilePlaySpec.from_descriptor(valid).descriptor())
        for bad in (
            {**valid, "own_turn_only": "yes"},
            {**valid, "extra": 1},
            {**valid, "event": "continuous"},
            {**valid, "schema_version": True},
        ):
            with self.assertRaises(ValueError):
                LinkedExilePlaySpec.from_descriptor(bad)

        # Forged linked_exile_play effect with wrong player binding must fail closed.
        specter = self.db.lookup("Nightveil Specter", fuzzy=False)
        _, semantics = register_card(self.db, self.registry, "Nightveil Specter")
        combat_prog = next(
            p for p in semantics.programs_for_oracle(specter.oracle_id)
            if p.event == "damage.dealt"
        )
        bad_effect = linked_exile_play_top_effect(
            combat_prog.effects[0][LINKED_EXILE_PLAY_FIELD]["binding_id"],
            MODE_COMBAT_DAMAGE_PLAYER_TOP,
            player="$controller",
        )
        with self.assertRaises(ValueError):
            linked_exile_play_dependencies(replace(combat_prog, effects=(bad_effect,)))

        # Forged exploration capability without matching marker must still be rejected by linked_landfall_play.
        random_prog = replace(
            combat_prog,
            effects=({"op": "draw", "player": "$controller", "amount": 1},),
            capability_dependencies=(LINKED_EXILE_PLAY_CAPABILITY,),
            capability_closure=self.registry.closure([LINKED_EXILE_PLAY_CAPABILITY], profile=PROFILE).to_dict(),
        )
        with self.assertRaises(ValueError):
            exploration_program_dependencies(random_prog)

    def test_nightveil_specter_exiles_opponent_top_allows_off_turn_cast_and_stops_on_departure(self) -> None:
        game = self.playing(61604001)
        specter = self.add(game.engine, "Nightveil Specter", seat="A", ref="specter-a")
        specter.entered_battlefield_turn_sequence = 0
        self.add(game.engine, "Mountain", seat="A", ref="mtn-a")
        exiled_instant = self.add(game.engine, "Shock", seat="B", zone="library", ref="opp-shock")
        # Ensure Shock is on top of B's library and Forest is directly underneath.
        lib_b = game.state.players["B"].zones["library"]
        lib_b.remove(exiled_instant.object_id)
        lib_b.append(exiled_instant.object_id)
        exiled_land = self.add(game.engine, "Forest", seat="B", zone="library", ref="opp-forest")
        lib_b.remove(exiled_land.object_id)
        lib_b.insert(len(lib_b) - 1, exiled_land.object_id)
        draw_pad = self.add(game.engine, "Plains", seat="B", zone="library", ref="opp-draw-pad")
        lib_b.remove(draw_pad.object_id)
        lib_b.insert(len(lib_b) - 1, draw_pad.object_id)

        self.assert_closed(game, specter)
        self.assert_closed(game, exiled_instant)
        self.prepare(game, mana={}, active="A")
        self.checkpoint(game)
        self.advance_to(game, target_player="A", target_step="declare_attackers")

        # Attack B with Nightveil Specter, resolve combat damage trigger.
        atk = game.act(
            "pilot:A",
            {"action_id": "attack", "attacks": {specter.ref: "B"}},
        )
        self.assertTrue(atk.ok, atk.summary)
        for _ in range(30):
            card_now = game.state.cards[exiled_instant.object_id]
            if card_now.zone == "exile" and not game.state.stack:
                break
            decision = game.state.pending_decision
            seat = decision.actors[0]
            if decision.kind == "combat.blockers":
                res = game.act(f"pilot:{seat}", {"action_id": "block", "blocks": {}})
            else:
                res = game.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)

        card_now = game.state.cards[exiled_instant.object_id]
        self.assertEqual("exile", card_now.zone)
        self.assertFalse(card_now.face_down)
        self.assertIn(LINKED_ABILITY_EXILE_ANNOTATION, card_now.annotations)
        self.assertTrue(controller_linked_exile_play_permissions(game.engine, "A", card_now))

        # Advance to B's turn — Nightveil Specter allows casting off-turn (own_turn_only=False).
        self.advance_to(game, target_player="B", target_step="main")
        self.priority(game, "A")
        offer = self.action(game, "A", card_now)
        cast = game.act(
            "pilot:A",
            {"action_id": offer["id"], "targets": ["B"], "pay": "auto"},
        )
        self.assertTrue(cast.ok, cast.summary)
        self.pass_stack(game)
        self.assertEqual("graveyard", game.state.cards[exiled_instant.object_id].zone)
        self.assertEqual(36, game.state.players["B"].life)

        # Hit again to exile the Forest, then verify departure revokes permission!
        self.advance_to(game, target_player="A", target_step="declare_attackers")
        game.state.cards[specter.object_id].tapped = False
        game.state.cards[specter.object_id].entered_battlefield_turn_sequence = 0
        atk2 = game.act("pilot:A", {"action_id": "attack", "attacks": {specter.ref: "B"}})
        self.assertTrue(atk2.ok, atk2.summary)
        for _ in range(30):
            land_now = game.state.cards[exiled_land.object_id]
            if land_now.zone == "exile" and not game.state.stack:
                break
            decision = game.state.pending_decision
            seat = decision.actors[0]
            if decision.kind == "combat.blockers":
                res = game.act(f"pilot:{seat}", {"action_id": "block", "blocks": {}})
            else:
                res = game.act(f"pilot:{seat}", {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)

        land_now = game.state.cards[exiled_land.object_id]
        self.assertEqual("exile", land_now.zone)
        self.assertTrue(game.engine._compiled_land_play_permission("A", land_now))
        self.replay(game, load=True)

        # Remove Nightveil Specter from battlefield — permission must vanish immediately (CR 607.2a).
        game.engine.move_card(specter.object_id, "graveyard", reason="test_departure", semantic_events=True)
        self.assertFalse(controller_linked_exile_play_permissions(game.engine, "A", land_now))
        self.assertFalse(game.engine._compiled_land_play_permission("A", land_now))

    def test_theater_of_horrors_gates_by_own_turn_and_opponent_life_loss_and_replays(self) -> None:
        game = self.playing(61604002)
        theater = self.add(game.engine, "Theater of Horrors", seat="A", ref="theater-a")
        for i in range(4):
            self.add(game.engine, "Plains", seat="A", ref=f"plains-a-{i}")
        self.add(game.engine, "Mountain", seat="A", ref="mtn-a")
        self.add(game.engine, "Forest", seat="A", ref="forest-a")
        top_spell = self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="theater-bears")
        lib_a = game.state.players["A"].zones["library"]
        lib_a.remove(top_spell.object_id)
        lib_a.append(top_spell.object_id)
        second_instant = self.add(game.engine, "Shock", seat="A", zone="library", ref="theater-shock")
        lib_a.remove(second_instant.object_id)
        lib_a.insert(len(lib_a) - 1, second_instant.object_id)
        extra_draw = self.add(game.engine, "Plains", seat="A", zone="library", ref="theater-draw-pad")
        lib_a.remove(extra_draw.object_id)
        lib_a.insert(len(lib_a) - 1, extra_draw.object_id)

        self.assert_closed(game, theater)
        self.assert_closed(game, top_spell)
        self.assert_closed(game, second_instant)
        self.prepare(game, mana={}, active="D")
        game.state.phase = "ending"
        game.state.step = "end_step"
        self.checkpoint(game)

        # Advance into A's upkeep so Theater's upkeep trigger fires and exiles Grizzly Bears.
        self.advance_to(game, target_player="A", target_step="upkeep")
        self.pass_stack(game)
        self.advance_to(game, target_player="A", target_step="main")

        exiled = game.state.cards[top_spell.object_id]
        self.assertEqual("exile", exiled.zone)
        self.assertFalse(exiled.face_down)

        # Before an opponent loses life this turn: casting must be blocked.
        self.priority(game, "A")
        self.assertFalse(game.engine._compiled_zone_cast_permission("A", exiled))
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse([a for a in actions if a.get("card") == exiled.ref])

        # Tap Plains + Mountain manually first so Forest + Plains remain for Grizzly Bears.
        for ref in ("plains-a-0", "plains-a-1", "plains-a-2"):
            self.assertTrue(game.act("pilot:A", {"action_id": f"activate:{ref}:intrinsic_plains"}).ok)
        self.assertTrue(game.act("pilot:A", {"action_id": "activate:mtn-a:intrinsic_mountain"}).ok)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ping_action, = [a for a in actions if a["id"].startswith(f"activate:{theater.ref}:")]
        ping = game.act("pilot:A", {"action_id": ping_action["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(ping.ok, ping.summary)
        self.pass_stack(game)
        self.assertTrue(game.engine._compiled_zone_cast_permission("A", exiled))

        self.priority(game, "A")
        offer = self.action(game, "A", exiled)
        cast = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(cast.ok, cast.summary)
        self.pass_stack(game)
        self.assertEqual("battlefield", game.state.cards[top_spell.object_id].zone)

        # Exile Shock on A's next upkeep, then pass to B's turn and verify own_turn_only=True blocks casting.
        self.advance_to(game, target_player="A", target_step="upkeep")
        self.pass_stack(game)
        exiled_shock = game.state.cards[second_instant.object_id]
        self.assertEqual("exile", exiled_shock.zone)
        self.advance_to(game, target_player="B", target_step="main")
        self.priority(game, "A")
        # Even if opponent B has lost life on B's turn, A cannot cast from Theater during B's turn.
        self.assertFalse(game.engine._compiled_zone_cast_permission("A", exiled_shock))
        self.replay(game, load=True)

        # Also verify removal of Theater revokes permission on own turn too.
        game.engine.move_card(theater.object_id, "graveyard", reason="test_departure", semantic_events=True)
        self.assertFalse(controller_linked_exile_play_permissions(game.engine, "A", exiled_shock))

    def test_savvy_trader_exiles_own_permanent_discounts_and_persists_after_departure(self) -> None:
        game = self.playing(61604003)
        trader = self.add(game.engine, "Savvy Trader", seat="A", zone="hand", ref="trader-a")
        bears = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="gy-bears")
        bolt = self.add(game.engine, "Lightning Bolt", seat="A", zone="graveyard", ref="gy-bolt")
        # Exactly one Forest left after casting Savvy Trader: enough ONLY with the {1} discount!
        self.add(game.engine, "Forest", seat="A", ref="forest-a")

        self.assert_closed(game, trader)
        self.assert_closed(game, bears)
        self.assert_closed(game, bolt)
        self.prepare(game, mana={"C": 3, "G": 1}, active="A")
        self.checkpoint(game)

        cast_trader = game.act("pilot:A", {"action_id": f"cast:{trader.ref}", "pay": "auto"})
        self.assertTrue(cast_trader.ok, cast_trader.summary)
        self.pass_stack(game, stop_for_decision=True)
        # Ensure non-permanent Lightning Bolt is NOT offered as a legal target.
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        options_text = repr(game.state.pending_decision.to_dict())
        self.assertIn(bears.ref, options_text)
        self.assertNotIn(bolt.ref, options_text)
        pick = game.act("pilot:A", {"action_id": "choose", "targets": [bears.ref]})
        self.assertTrue(pick.ok, pick.summary)
        self.pass_stack(game)

        exiled = game.state.cards[bears.object_id]
        self.assertEqual("exile", exiled.zone)
        self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
        self.assertIn("temporary_play_permission", exiled.annotations)

        # While Savvy Trader is on BF, casting Grizzly Bears from exile costs {G} (discounted by {1}).
        self.priority(game, "A")
        offer = self.action(game, "A", exiled)
        cast_discounted = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(cast_discounted.ok, cast_discounted.summary)
        self.pass_stack(game)
        self.assertEqual("battlefield", game.state.cards[bears.object_id].zone)

        self.replay(game, load=True)

    def test_savvy_trader_permission_persists_after_leaving_battlefield(self) -> None:
        game = self.playing(61604004)
        trader = self.add(game.engine, "Savvy Trader", seat="A", zone="hand", ref="trader-b")
        bears = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="gy-bears-b")
        removal = self.add(game.engine, "Murder", seat="B", zone="hand", ref="murder-b")
        self.add(game.engine, "Forest", seat="A", ref="forest-b")
        self.add(game.engine, "Plains", seat="A", ref="plains-b")
        self.add(game.engine, "Swamp", seat="B", ref="swamp-b-0")
        self.add(game.engine, "Swamp", seat="B", ref="swamp-b-1")
        self.add(game.engine, "Plains", seat="B", ref="plains-b-0")

        self.assert_closed(game, trader)
        self.assert_closed(game, bears)
        self.assert_closed(game, removal)
        self.prepare(game, mana={"C": 3, "G": 1}, active="A")
        self.checkpoint(game)

        cast_trader = game.act("pilot:A", {"action_id": f"cast:{trader.ref}", "pay": "auto"})
        self.assertTrue(cast_trader.ok, cast_trader.summary)
        self.pass_stack(game, stop_for_decision=True)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        pick = game.act("pilot:A", {"action_id": "choose", "targets": [bears.ref]})
        self.assertTrue(pick.ok, pick.summary)
        self.pass_stack(game)

        exiled = game.state.cards[bears.object_id]
        self.assertEqual("exile", exiled.zone)
        # B destroys Savvy Trader with Murder; play permission MUST persist ("for as long as it remains exiled").
        self.priority(game, "B")
        murder_offer = self.action(game, "B", removal)
        kill = game.act("pilot:B", {"action_id": murder_offer["id"], "targets": [trader.ref], "pay": "auto"})
        self.assertTrue(kill.ok, kill.summary)
        self.pass_stack(game)
        self.assertEqual("graveyard", game.state.cards[trader.object_id].zone)
        self.assertTrue(game.engine._compiled_zone_cast_permission("A", exiled))

        # Discount is gone now that Savvy Trader left BF, so {1}{G} is paid (both Forest and Plains tap).
        self.priority(game, "A")
        offer = self.action(game, "A", exiled)
        cast_full = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(cast_full.ok, cast_full.summary)
        self.pass_stack(game)
        self.assertEqual("battlefield", game.state.cards[bears.object_id].zone)
        self.assertTrue(game.state.cards[next(
            oid for oid, c in game.state.cards.items() if c.ref == "forest-b"
        )].tapped)
        self.assertTrue(game.state.cards[next(
            oid for oid, c in game.state.cards.items() if c.ref == "plains-b"
        )].tapped)

        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
