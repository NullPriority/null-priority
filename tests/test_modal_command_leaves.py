"""Focused tests for neutral nonrepeating command modal mode leaves."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.compiler.modal_command_leaves_templates import (
    compile_modal_command_leaf,
    lose_x_life_target_player_template,
    mill_then_return_graveyard_card_template,
    noncreature_nonland_destroy_template,
    power_damage_then_sacrifice_template,
    reanimate_own_graveyard_mana_value_x_template,
    shared_x_command_modal_template,
    up_to_x_creatures_gain_fear_template,
)
from quorune.continuous_effect_model import ContinuousOperation, Layer
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import modal_command_leaves as owner
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.zone_transitions import ZoneTransitionOwner


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


_LEAF_1_TEXT = (
    "Target player mills three cards, then you return a land card from your graveyard to your hand."
)
_LEAF_2_TEXT = (
    "Destroy target noncreature, nonland permanent with mana value 2 or less."
)
_LEAF_3_TEXT = (
    "Target creature you control deals damage equal to its power to any other target. Then sacrifice it."
)
_LEAF_4_TEXT = "Target player loses X life."
_LEAF_5_TEXT = (
    "Return target creature card with mana value X or less from your graveyard to the battlefield."
)
_LEAF_6_TEXT = (
    "Up to X target creatures gain fear until end of turn. "
    "(They can't be blocked except by artifact creatures and/or black creatures.)"
)
_SHRINK_X_TEXT = "Target creature gets -X/-X until end of turn."


class ModalCommandLeafTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_all_reused_capabilities_are_trusted(self) -> None:
        all_deps = (
            *owner.MILL_THEN_RETURN_DEPENDENCIES,
            *owner.NONCREATURE_NONLAND_DESTROY_DEPENDENCIES,
            *owner.POWER_DAMAGE_THEN_SACRIFICE_DEPENDENCIES,
            *owner.SHARED_X_COMMAND_DEPENDENCIES,
        )
        closure = self.registry.closure(sorted(set(all_deps)), profile="traditional")
        self.assertTrue(closure.trusted, msg=f"Untrusted closure: {closure.to_dict()}")

    def test_mill_then_return_template_and_negatives(self) -> None:
        compiled = mill_then_return_graveyard_card_template(_LEAF_1_TEXT)
        self.assertIsNotNone(compiled)
        tid, effects, schema, mechanics = compiled
        self.assertEqual(tid, owner.MILL_THEN_RETURN_TEMPLATE)
        self.assertEqual(schema, owner.mill_then_return_graveyard_card_target_schema())
        self.assertEqual(
            effects,
            owner.mill_then_return_graveyard_card_effects(count=3, card_types=("land",)),
        )
        self.assertEqual(
            owner.mill_then_return_graveyard_card_capabilities(effects, schema, mechanics),
            owner.MILL_THEN_RETURN_DEPENDENCIES,
        )

        # Generalized count and card type
        creature = mill_then_return_graveyard_card_template(
            "Target player mills four cards, then you return a creature card from your graveyard to your hand."
        )
        self.assertIsNotNone(creature)
        self.assertEqual(creature[1][0]["count"], 4)
        self.assertEqual(creature[1][1]["selection"]["types_any"], ["creature"])

        # Negative nearby wordings fail closed
        for bad in (
            "",
            "Target player mills three cards, then you return a target land card from your graveyard to your hand.",
            "Target player mills three cards, then you return a land card from that player's graveyard to your hand.",
            "Target player mills three cards, then you return a land card milled this way to your hand.",
            "Target player mills three cards, then you may return a land card from your graveyard to your hand.",
            "Target player mills three cards, then you return a land card from your graveyard to the battlefield.",
            "Target player mills zero cards, then you return a land card from your graveyard to your hand.",
            "Target player mills three cards, then you return a land card from your graveyard to your hand. Draw a card.",
            "Mill three cards, then you return a land card from your graveyard to your hand.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(mill_then_return_graveyard_card_template(bad))

    def test_noncreature_nonland_destroy_template_and_negatives(self) -> None:
        compiled = noncreature_nonland_destroy_template(_LEAF_2_TEXT)
        self.assertIsNotNone(compiled)
        tid, effects, schema, mechanics = compiled
        self.assertEqual(tid, "destroy-target-permanent-non-creature-and-land-mana-value-2-or-less-v2")
        self.assertEqual(schema, owner.noncreature_nonland_destroy_target_schema(2))
        self.assertEqual(effects, ({"op": "destroy", "card": "$target.0"},))
        self.assertEqual(
            capability_dependencies_for_node(
                effects=effects, target_schema=schema, mechanic_ids=mechanics
            ),
            owner.NONCREATURE_NONLAND_DESTROY_DEPENDENCIES,
        )

        zero = noncreature_nonland_destroy_template(
            "Destroy target noncreature, nonland permanent with mana value 0 or less."
        )
        self.assertIsNotNone(zero)
        self.assertEqual(zero[2]["mana_value_max"], 0)

        for bad in (
            "",
            "Destroy target noncreature, nonland permanent with mana value 2 or more.",
            "Destroy target nonland permanent with mana value 2 or less.",
            "Destroy target noncreature permanent with mana value 2 or less.",
            "Destroy target noncreature nonland permanent with mana value 2 or less.",
            "Destroy target noncreature, nonland permanent with mana value -1 or less.",
            "Destroy target noncreature, nonland permanent with mana value 2 or less. Draw a card.",
            "Exile target noncreature, nonland permanent with mana value 2 or less.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(noncreature_nonland_destroy_template(bad))

    def test_power_damage_then_sacrifice_template_and_negatives(self) -> None:
        compiled = power_damage_then_sacrifice_template(_LEAF_3_TEXT)
        self.assertIsNotNone(compiled)
        tid, effects, schema, mechanics = compiled
        self.assertEqual(tid, owner.POWER_DAMAGE_THEN_SACRIFICE_TEMPLATE)
        self.assertEqual(effects, owner.power_damage_then_sacrifice_effects())
        self.assertEqual(schema, owner.power_damage_then_sacrifice_target_schema())
        self.assertEqual(
            owner.power_damage_then_sacrifice_capabilities(effects, schema, mechanics),
            owner.POWER_DAMAGE_THEN_SACRIFICE_DEPENDENCIES,
        )

        for bad in (
            "",
            "Target creature you control deals damage equal to its power to any target. Then sacrifice it.",
            "Target creature you control deals damage equal to twice its power to any other target. Then sacrifice it.",
            "Target creature deals damage equal to its power to any other target. Then sacrifice it.",
            "Target creature you control deals damage equal to its power to any other target. Then destroy it.",
            "Target creature you control deals damage equal to its power to any other target.",
            "Target creature you control deals damage equal to its power to any other target. Then sacrifice it. Draw a card.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(power_damage_then_sacrifice_template(bad))

    def test_shared_x_leaf_templates_and_whole_modal(self) -> None:
        life = lose_x_life_target_player_template(_LEAF_4_TEXT)
        reanimate = reanimate_own_graveyard_mana_value_x_template(_LEAF_5_TEXT)
        fear = up_to_x_creatures_gain_fear_template(_LEAF_6_TEXT)
        self.assertIsNotNone(life)
        self.assertIsNotNone(reanimate)
        self.assertIsNotNone(fear)
        self.assertIsNone(reanimate_own_graveyard_mana_value_x_template(_LEAF_5_TEXT, has_cast_x=False))
        self.assertIsNone(lose_x_life_target_player_template("Target opponent loses X life."))
        self.assertIsNone(up_to_x_creatures_gain_fear_template("X target creatures gain fear until end of turn."))

        # Convenience dispatcher gates X leaves on has_cast_x
        self.assertIsNone(compile_modal_command_leaf(_LEAF_4_TEXT, has_cast_x=False))
        self.assertIsNotNone(compile_modal_command_leaf(_LEAF_4_TEXT, has_cast_x=True))

        # Whole choose-two shared-X four-mode template
        lines = (
            "Choose two \u2014",
            "\u2022 " + _LEAF_4_TEXT,
            "\u2022 " + _LEAF_5_TEXT,
            "\u2022 " + _SHRINK_X_TEXT,
            "\u2022 " + _LEAF_6_TEXT,
        )
        rows = tuple((line, line, None) for line in lines)
        record = SimpleNamespace(
            name="Generic Command",
            mana_cost="{X}{B}{B}",
            layout="normal",
            faces=(),
        )
        modal = shared_x_command_modal_template(record, rows)
        self.assertIsNotNone(modal)
        schema = modal.target_schema
        self.assertTrue(owner.uses_shared_x_command_modal(schema))
        self.assertEqual(
            owner.shared_x_command_modal_capabilities(schema),
            owner.SHARED_X_COMMAND_DEPENDENCIES,
        )

        # Binding X=0 and X=3
        bound_0 = owner.bind_shared_x_command_modal_targets(schema, 0)
        self.assertEqual(bound_0["modes"]["mode_2"]["groups"][0]["mana_value_max"], 0)
        self.assertEqual(bound_0["modes"]["mode_4"]["groups"][0]["up_to"], 0)
        bound_3 = owner.bind_shared_x_command_modal_targets(schema, 3)
        self.assertEqual(bound_3["modes"]["mode_2"]["groups"][0]["mana_value_max"], 3)
        self.assertEqual(bound_3["modes"]["mode_4"]["groups"][0]["up_to"], 3)

        # Reject double-X, missing X, wrong header
        self.assertIsNone(
            shared_x_command_modal_template(
                SimpleNamespace(name="Bad", mana_cost="{X}{X}{B}", layout="normal", faces=()),
                rows,
            )
        )
        self.assertIsNone(
            shared_x_command_modal_template(
                SimpleNamespace(name="Bad", mana_cost="{2}{B}{B}", layout="normal", faces=()),
                rows,
            )
        )
        wrong_header = (("Choose one \u2014", "Choose one \u2014", None), *rows[1:])
        self.assertIsNone(shared_x_command_modal_template(record, wrong_header))

        # Mutation checks fail closed
        tampered = copy.deepcopy(dict(schema))
        tampered["mode_count"] = 1
        with self.assertRaises(ValueError):
            owner.validate_shared_x_command_modal_schema(tampered)

        tampered_fear = copy.deepcopy(dict(schema))
        tampered_fear["modes"]["mode_4"]["effects"][0]["announced_target_count"] = False
        with self.assertRaises(ValueError):
            owner.validate_shared_x_command_modal_schema(tampered_fear)

        tampered_mill = list(owner.mill_then_return_graveyard_card_effects(count=3))
        tampered_mill[1] = {**tampered_mill[1], "player": "$target.0"}
        self.assertEqual(
            owner.mill_then_return_graveyard_card_capabilities(
                tampered_mill,
                owner.mill_then_return_graveyard_card_target_schema(),
                owner.MILL_THEN_RETURN_MECHANICS,
            ),
            (),
        )


class ModalCommandLeafRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Modal command leaves",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _clear_library(self, game, seat: str) -> None:
        for oid in tuple(game.state.players[seat].zones["library"]):
            game.engine.move_card(oid, "exile", log=False, semantic_events=False)

    def test_mill_self_returns_freshly_milled_land_and_privacy(self) -> None:
        game = self.session(90410001)
        self._clear_library(game, "A")
        secret_hand_a = self.add(game.engine, "Island", seat="A", zone="hand", ref="sentinel-hand-a")
        self.add(game.engine, "Swamp", seat="A", zone="library", ref="deeper-lib-a")
        self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="mill-a-1")
        self.add(game.engine, "Forest", seat="A", zone="library", ref="mill-a-2")
        self.add(game.engine, "Grizzly Bears", seat="A", zone="library", ref="mill-a-3")
        preexisting = self.add(game.engine, "Plains", seat="A", zone="graveyard", ref="gy-land-old")

        self.checkpoint(game)
        state_before = authoritative_state_hash(game.state)
        result = owner.resolve_mill_then_return_graveyard_card(
            game.engine,
            actor="A",
            target_player="A",
            count=3,
            card_types=("land",),
            chosen_card_ref="mill-a-2",
        )
        self.assertFalse(result.fizzled)
        self.assertEqual(len(result.milled_refs), 3)
        self.assertIn("mill-a-2", result.candidate_refs)
        self.assertIn(preexisting.ref, result.candidate_refs)
        self.assertEqual(result.returned_ref, "mill-a-2")

        hand_refs = {game.state.cards[oid].ref for oid in game.state.players["A"].zones["hand"]}
        gy_refs = {game.state.cards[oid].ref for oid in game.state.players["A"].zones["graveyard"]}
        self.assertIn("mill-a-2", hand_refs)
        self.assertNotIn("mill-a-2", gy_refs)
        self.assertIn(preexisting.ref, gy_refs)

        # Privacy: opponent and spectator views must not expose deeper library or hand sentinel;
        # moving from the public graveyard to hand is logged as a public zone.move event.
        for principal in ("pilot:B", "spectator"):
            pkt = packet_without_decision_capability(game.packet(principal, full=True))
            opp_view = json.dumps(pkt)
            self.assertNotIn(secret_hand_a.ref, opp_view)
            self.assertNotIn("deeper-lib-a", opp_view)
            self.assertNotIn("hand", pkt["state"]["players"]["A"])
            self.assertTrue(
                any(
                    ev.get("c") == "zone.move"
                    and any(c.get("id") == "mill-a-2" for c in ev.get("cards", ()))
                    for ev in pkt["events"]
                )
            )
        self.assertNotEqual(authoritative_state_hash(game.state), state_before)

        # Record v3 replay(load=True) preserves exact authoritative_state_hash
        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_mill_opponent_multiplayer_returns_only_own_graveyard_land(self) -> None:
        game = self.session(90410002)
        self._clear_library(game, "B")
        self.add(game.engine, "Forest", seat="B", zone="library", ref="opp-lib-1")
        self.add(game.engine, "Plains", seat="B", zone="library", ref="opp-lib-2")
        self.add(game.engine, "Swamp", seat="B", zone="library", ref="opp-lib-3")
        own_land = self.add(game.engine, "Island", seat="A", zone="graveyard", ref="own-gy-land")
        self.checkpoint(game)

        with self.assertRaises(GameRuleError):
            owner.resolve_mill_then_return_graveyard_card(
                game.engine,
                actor="A",
                target_player="B",
                count=3,
                card_types=("land",),
                chosen_card_ref="opp-lib-2",
            )

        # Fresh session: valid choice returns controller's own graveyard land
        game2 = self.session(90410003)
        self._clear_library(game2, "B")
        self.add(game2.engine, "Forest", seat="B", zone="library", ref="opp2-lib-1")
        self.add(game2.engine, "Plains", seat="B", zone="library", ref="opp2-lib-2")
        self.add(game2.engine, "Swamp", seat="B", zone="library", ref="opp2-lib-3")
        own_land2 = self.add(game2.engine, "Island", seat="A", zone="graveyard", ref="own2-gy-land")
        self.checkpoint(game2)

        res = owner.resolve_mill_then_return_graveyard_card(
            game2.engine,
            actor="A",
            target_player="B",
            count=3,
            card_types=("land",),
            chosen_card_ref=own_land2.ref,
        )
        self.assertFalse(res.fizzled)
        self.assertEqual(res.returned_ref, own_land2.ref)
        self.assertEqual(len(res.milled_refs), 3)
        # Empty own graveyard with no land milled returns None cleanly
        game3 = self.session(90410004)
        self._clear_library(game3, "A")
        self.add(game3.engine, "Grizzly Bears", seat="A", zone="library", ref="nonland-1")
        self.checkpoint(game3)
        res_empty = owner.resolve_mill_then_return_graveyard_card(
            game3.engine,
            actor="A",
            target_player="A",
            count=3,
            card_types=("land",),
        )
        self.assertFalse(res_empty.fizzled)
        self.assertEqual(len(res_empty.milled_refs), 1)
        self.assertIsNone(res_empty.returned_ref)

    def test_noncreature_nonland_destroy_legality_and_indestructible(self) -> None:
        game = self.session(90410010)
        ring = self.add(game.engine, "Sol Ring", seat="B", ref="target-ring")
        bears = self.add(game.engine, "Grizzly Bears", seat="B", ref="target-bears")
        plains = self.add(game.engine, "Plains", seat="B", ref="target-plains")
        ornithopter = self.add(game.engine, "Ornithopter", seat="B", ref="target-artifact-creature")
        citadel = self.add(game.engine, "Darksteel Citadel", seat="B", ref="target-artifact-land")
        indestr_ring = self.add(game.engine, "Sol Ring", seat="B", ref="target-indestr-ring")
        create_resolution_continuous_effect(
            game.engine,
            source=ResolutionEffectSource("test:indestructible-grant"),
            targets=(indestr_ring,),
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation("add_ability", "Indestructible"),),
        )
        self.checkpoint(game)

        self.assertTrue(owner.validate_noncreature_nonland_destroy_target(game.engine, ring.ref, mana_value_max=2, actor="A"))
        self.assertFalse(owner.validate_noncreature_nonland_destroy_target(game.engine, bears.ref, mana_value_max=2, actor="A"))
        self.assertFalse(owner.validate_noncreature_nonland_destroy_target(game.engine, plains.ref, mana_value_max=2, actor="A"))
        self.assertFalse(owner.validate_noncreature_nonland_destroy_target(game.engine, ornithopter.ref, mana_value_max=2, actor="A"))
        self.assertFalse(owner.validate_noncreature_nonland_destroy_target(game.engine, citadel.ref, mana_value_max=2, actor="A"))
        self.assertTrue(owner.validate_noncreature_nonland_destroy_target(game.engine, indestr_ring.ref, mana_value_max=2, actor="A"))
        # MV 0 rejects MV 1 Sol Ring
        self.assertFalse(owner.validate_noncreature_nonland_destroy_target(game.engine, ring.ref, mana_value_max=0, actor="A"))

        res_ind = owner.resolve_noncreature_nonland_destroy(game.engine, actor="A", target_ref=indestr_ring.ref, mana_value_max=2)
        self.assertFalse(res_ind.destroyed)
        self.assertFalse(res_ind.fizzled)
        self.assertEqual(res_ind.fizzle_reason, "indestructible")
        self.assertEqual(indestr_ring.zone, "battlefield")

        res_ok = owner.resolve_noncreature_nonland_destroy(game.engine, actor="A", target_ref=ring.ref, mana_value_max=2)
        self.assertTrue(res_ok.destroyed)
        self.assertFalse(res_ok.fizzled)
        self.assertEqual(ring.zone, "graveyard")

        res_illegal = owner.resolve_noncreature_nonland_destroy(game.engine, actor="A", target_ref=bears.ref, mana_value_max=2)
        self.assertFalse(res_illegal.destroyed)
        self.assertTrue(res_illegal.fizzled)
        self.assertEqual(bears.zone, "battlefield")

    def test_power_damage_then_sacrifice_edge_cases(self) -> None:
        game = self.session(90410020)
        fighter = self.add(game.engine, "Grizzly Bears", seat="A", ref="bite-fighter")
        zero_fighter = self.add(game.engine, "Grizzly Bears", seat="A", ref="bite-zero")
        create_resolution_continuous_effect(
            game.engine,
            source=ResolutionEffectSource("test:zero-power-fighter"),
            targets=(zero_fighter,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", (-2, 0)),),
        )
        indestr_fighter = self.add(game.engine, "Grizzly Bears", seat="A", ref="bite-indestr")
        create_resolution_continuous_effect(
            game.engine,
            source=ResolutionEffectSource("test:indestr-fighter"),
            targets=(indestr_fighter,),
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation("add_ability", "Indestructible"),),
        )
        opp_creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-creature")
        self.checkpoint(game)

        # Same target is rejected
        with self.assertRaises(GameRuleError):
            owner.resolve_power_damage_then_sacrifice(
                game.engine, actor="A", fighter_ref=fighter.ref, recipient_ref=fighter.ref
            )

        # Normal case: deals 2 damage to opponent B then sacrifices fighter
        life_b_before = game.state.players["B"].life
        res = owner.resolve_power_damage_then_sacrifice(
            game.engine, actor="A", fighter_ref=fighter.ref, recipient_ref="B"
        )
        self.assertFalse(res.fizzled)
        self.assertEqual(res.damage_dealt, 2)
        self.assertTrue(res.sacrificed)
        self.assertEqual(game.state.players["B"].life, life_b_before - 2)
        self.assertEqual(fighter.zone, "graveyard")

        # Indestructible fighter is STILL sacrificed
        res_ind = owner.resolve_power_damage_then_sacrifice(
            game.engine, actor="A", fighter_ref=indestr_fighter.ref, recipient_ref="B"
        )
        self.assertEqual(res_ind.damage_dealt, 2)
        self.assertTrue(res_ind.sacrificed)
        self.assertEqual(indestr_fighter.zone, "graveyard")

        # Zero-power fighter deals 0 damage then still sacrifices
        res_zero = owner.resolve_power_damage_then_sacrifice(
            game.engine, actor="A", fighter_ref=zero_fighter.ref, recipient_ref="B"
        )
        self.assertEqual(res_zero.damage_dealt, 0)
        self.assertTrue(res_zero.sacrificed)
        self.assertEqual(zero_fighter.zone, "graveyard")

        # Illegal recipient (left battlefield) still sacrifices legal fighter (CR 608.2b)
        fighter2 = self.add(game.engine, "Grizzly Bears", seat="A", ref="bite-fighter-2")
        ZoneTransitionOwner(game.engine).move_card(opp_creature.object_id, "exile", reason="test")
        res_partial = owner.resolve_power_damage_then_sacrifice(
            game.engine, actor="A", fighter_ref=fighter2.ref, recipient_ref=opp_creature.ref
        )
        self.assertFalse(res_partial.fizzled)
        self.assertEqual(res_partial.damage_dealt, 0)
        self.assertTrue(res_partial.sacrificed)
        self.assertEqual(fighter2.zone, "graveyard")

        # Illegal fighter (left battlefield) prevents both damage and sacrifice
        life_b_before_2 = game.state.players["B"].life
        res_illegal_fighter = owner.resolve_power_damage_then_sacrifice(
            game.engine, actor="A", fighter_ref=fighter2.ref, recipient_ref="B"
        )
        self.assertTrue(res_illegal_fighter.fizzled)
        self.assertEqual(res_illegal_fighter.damage_dealt, 0)
        self.assertFalse(res_illegal_fighter.sacrificed)
        self.assertEqual(game.state.players["B"].life, life_b_before_2)

    def test_reanimate_mv_x_and_fear_evasion_predicates(self) -> None:
        game = self.session(90410030)
        own_mv0 = self.add(game.engine, "Ornithopter", seat="A", zone="graveyard", ref="gy-mv0")
        own_mv2 = self.add(game.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="gy-mv2")
        own_noncreature = self.add(game.engine, "Sol Ring", seat="A", zone="graveyard", ref="gy-ring")
        opp_mv0 = self.add(game.engine, "Ornithopter", seat="B", zone="graveyard", ref="opp-gy-mv0")

        attacker = self.add(game.engine, "Grizzly Bears", seat="A", ref="fear-attacker")
        green_blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="blocker-green")
        black_blocker = self.add(game.engine, "Black Knight", seat="B", ref="blocker-black")
        artifact_blocker = self.add(game.engine, "Ornithopter", seat="B", ref="blocker-artifact")
        self.checkpoint(game)

        # MV <= X validation
        self.assertTrue(owner.validate_own_graveyard_reanimate_target(game.engine, actor="A", target_ref=own_mv0.ref, announced_x=0))
        self.assertFalse(owner.validate_own_graveyard_reanimate_target(game.engine, actor="A", target_ref=own_mv2.ref, announced_x=0))
        self.assertTrue(owner.validate_own_graveyard_reanimate_target(game.engine, actor="A", target_ref=own_mv2.ref, announced_x=2))
        self.assertFalse(owner.validate_own_graveyard_reanimate_target(game.engine, actor="A", target_ref=own_noncreature.ref, announced_x=5))
        self.assertFalse(owner.validate_own_graveyard_reanimate_target(game.engine, actor="A", target_ref=opp_mv0.ref, announced_x=5))

        # Before fear: all blockers allowed
        self.assertTrue(owner.can_block_fear_attacker(game.engine, attacker, green_blocker).allowed)
        self.assertTrue(owner.can_block_fear_attacker(game.engine, attacker, black_blocker).allowed)
        self.assertTrue(owner.can_block_fear_attacker(game.engine, attacker, artifact_blocker).allowed)

        # Grant fear via canonical continuous effect
        create_resolution_continuous_effect(
            game.engine,
            source=ResolutionEffectSource("test:fear-grant"),
            targets=(attacker,),
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation("add_ability", "Fear"),),
        )
        verdict_green = owner.can_block_fear_attacker(game.engine, attacker, green_blocker)
        self.assertFalse(verdict_green.allowed)
        self.assertEqual(verdict_green.reason, "attacker_has_fear")
        self.assertTrue(owner.can_block_fear_attacker(game.engine, attacker, black_blocker).allowed)
        self.assertTrue(owner.can_block_fear_attacker(game.engine, attacker, artifact_blocker).allowed)

        # Record v3 replay(load=True) preserves fear effect and hash
        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
