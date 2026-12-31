from __future__ import annotations

import json
import unittest
from types import SimpleNamespace

from quorune.compiler.explore_templates import (
    ExploreExplorerEntry,
    SimultaneousExploreCoordinator,
    multi_explore_effect_template,
    single_explore_effect_template,
)
from quorune.compiler.mill_templates import (
    fixed_mill_effect_template,
    linked_milled_cards_binding_template,
)
from quorune.compiler.surveil_templates import (
    fixed_surveil_effect_template,
    optional_surveil_effect_template,
    targeted_surveil_effect_template,
)
from quorune.drawing.coordinator import (
    PendingProcessDrawHold,
    can_pay_characteristic_cost_with_held_draw,
    characteristics_for_held_draw,
    hold_draw_during_process,
    project_held_draw_for_viewer,
    resolve_held_draws_for_process,
)
from quorune.errors import GameRuleError
from quorune.milling import (
    MillObjectIdentity,
    MillResult,
    MilledCardResult,
    expanded_single_mill_permissions,
    expanded_single_mill_targets,
    resolve_expanded_single_mill_info,
    resolve_linked_milled_cards,
    sum_expanded_single_mill_value,
)
from quorune.model import CardInstance
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.surveil import (
    can_decline_optional_surveil,
    validate_targeted_surveil_actor,
)
from tests.engine_card_fixture_support import build_card_instance


def _card(
    object_id: str,
    *,
    owner: str = "A",
    zone: str = "graveyard",
    zone_change_counter: int = 1,
    ref: str | None = None,
    face_down: bool = False,
    name: str = "Test Card",
) -> CardInstance:
    return build_card_instance(
        object_id,
        ref or f"ref-{object_id}",
        f"oracle-{object_id}",
        name,
        owner,
        zone=zone,
        zone_change_counter=zone_change_counter,
        face_down=face_down,
    )


def _host_with_cards(*cards: CardInstance):
    return SimpleNamespace(state=SimpleNamespace(cards={c.object_id: c for c in cards}))


class RulesB11W4DrawHold1218Tests(unittest.TestCase):
    """CR 121.8 face-down holding primitive for draws during cast/activation."""

    def test_b11w4_121_8_cast_and_activate_completion_and_deferred_reveal(self):
        underlying = {"name": "Opt", "types": ("Instant",), "colors": ("U",), "mana_value": 1}
        cast_hold = hold_draw_during_process(
            "A",
            process_kind="cast",
            process_id="cast:1",
            object_id="obj-1",
            logical_object_id="log-1",
            ref="c1",
            reveal_requested=True,
        )
        act_hold = hold_draw_during_process(
            "A",
            process_kind="activate",
            process_id="act:1",
            object_id="obj-2",
            logical_object_id="log-2",
            ref="c2",
            reveal_requested=False,
        )

        # While face down, no characteristics and characteristic-requiring costs are illegal.
        self.assertEqual({}, dict(characteristics_for_held_draw(cast_hold, underlying)))
        self.assertFalse(can_pay_characteristic_cost_with_held_draw(cast_hold, requires_characteristics=True))
        self.assertTrue(can_pay_characteristic_cost_with_held_draw(cast_hold, requires_characteristics=False))

        # Hidden information: reveal is deferred until enclosing cast completes.
        opp_before = project_held_draw_for_viewer(cast_hold, viewer="B", underlying=underlying)
        own_before = project_held_draw_for_viewer(cast_hold, viewer="A", underlying=underlying)
        self.assertTrue(opp_before["face_down"])
        self.assertTrue(opp_before["reveal_deferred"])
        self.assertEqual({}, opp_before["characteristics"])
        self.assertNotIn("ref", opp_before)
        self.assertFalse(opp_before["owner_visible_slot"])
        self.assertTrue(own_before["owner_visible_slot"])
        self.assertEqual({}, own_before["characteristics"])

        # Completing cast releases cast hold only and executes deferred reveal.
        after_cast, revealed = resolve_held_draws_for_process(
            (cast_hold, act_hold),
            process_kind="cast",
            process_id="cast:1",
            outcome="completed",
        )
        self.assertEqual(1, len(revealed))
        self.assertEqual("c1", revealed[0].ref)
        self.assertTrue(after_cast[0].resolved)
        self.assertEqual("completed", after_cast[0].outcome)
        self.assertTrue(after_cast[0].revealed)
        self.assertFalse(after_cast[1].resolved)
        self.assertEqual(underlying, dict(characteristics_for_held_draw(after_cast[0], underlying)))
        self.assertTrue(can_pay_characteristic_cost_with_held_draw(after_cast[0], requires_characteristics=True))

        opp_after = project_held_draw_for_viewer(after_cast[0], viewer="B", underlying=underlying)
        self.assertTrue(opp_after["revealed"])
        self.assertEqual("c1", opp_after["ref"])
        self.assertEqual(underlying, opp_after["characteristics"])

        # Completing activation without reveal_requested keeps card private to owner.
        after_act, revealed_act = resolve_held_draws_for_process(
            after_cast,
            process_kind="activate",
            process_id="act:1",
            outcome="completed",
        )
        self.assertEqual((), revealed_act)
        opp_priv = project_held_draw_for_viewer(after_act[1], viewer="B", underlying=underlying)
        own_priv = project_held_draw_for_viewer(after_act[1], viewer="A", underlying=underlying)
        self.assertTrue(opp_priv["hidden"])
        self.assertNotIn("ref", opp_priv)
        self.assertEqual("c2", own_priv["ref"])

    def test_b11w4_121_8_reversal_suppresses_reveal_and_round_trips_replay(self):
        hold = hold_draw_during_process(
            "A",
            process_kind="cast",
            process_id="cast:rev",
            object_id="obj-9",
            logical_object_id="log-9",
            ref="c9",
            reveal_requested=True,
        )
        encoded = json.dumps(hold.to_dict())
        reloaded = PendingProcessDrawHold.from_dict(json.loads(encoded))
        self.assertEqual(hold, reloaded)

        after_rev, revealed = resolve_held_draws_for_process(
            (reloaded,),
            process_kind="cast",
            process_id="cast:rev",
            outcome="reversed",
        )
        self.assertEqual((), revealed)
        self.assertTrue(after_rev[0].resolved)
        self.assertEqual("reversed", after_rev[0].outcome)
        self.assertFalse(after_rev[0].revealed)

        rev_opp = project_held_draw_for_viewer(after_rev[0], viewer="B", underlying={"name": "Secret"})
        self.assertTrue(rev_opp["hidden"])
        self.assertNotIn("ref", rev_opp)

        reloaded_after = PendingProcessDrawHold.from_dict(json.loads(json.dumps(after_rev[0].to_dict())))
        self.assertEqual(after_rev[0], reloaded_after)

    def test_b11w4_121_8_negative_invariants_rejected(self):
        from quorune.drawing.model import DrawError

        with self.assertRaises(DrawError):
            hold_draw_during_process(
                "A", process_kind="resolve", process_id="x",
                object_id="o", logical_object_id="l", ref="r",
            )
        with self.assertRaises(DrawError):
            PendingProcessDrawHold(
                process_kind="cast", process_id="p", player="A",
                object_id="o", logical_object_id="l", ref="r",
                reveal_requested=True, revealed=True, resolved=True, outcome="reversed",
            )
        with self.assertRaises(DrawError):
            PendingProcessDrawHold(
                process_kind="cast", process_id="p", player="A",
                object_id="o", logical_object_id="l", ref="r",
                reveal_requested=False, revealed=True, resolved=True, outcome="completed",
            )
        hold = hold_draw_during_process(
            "A", process_kind="cast", process_id="p",
            object_id="o", logical_object_id="l", ref="r",
        )
        with self.assertRaises(DrawError):
            resolve_held_draws_for_process((hold,), process_kind="cast", process_id="other", outcome="completed")
        resolved, _ = resolve_held_draws_for_process((hold,), process_kind="cast", process_id="p", outcome="completed")
        with self.assertRaises(DrawError):
            resolve_held_draws_for_process(resolved, process_kind="cast", process_id="p", outcome="reversed")


class RulesB11W4Mill70117Tests(unittest.TestCase):
    """CR 701.17c linked public-zone lookup and CR 701.17d expanded single-card Mill."""

    def test_b11w4_701_17c_linked_milled_cards_public_only_and_compiler_binding(self):
        gy_card = _card("o1", zone="graveyard", name="Elf")
        exile_card = _card("o2", zone="exile", name="Bolt")
        hand_card = _card("o3", zone="hand", name="Divination")
        moved_away = _card("o4", zone="exile", zone_change_counter=2, name="Forest")
        host = _host_with_cards(gy_card, exile_card, hand_card, moved_away)
        type_map = {"o1": "Creature — Elf", "o2": "Instant", "o3": "Sorcery", "o4": "Land"}
        result = MillResult(
            player="A",
            requested_count=4,
            cards=(
                MilledCardResult(MillObjectIdentity("o1", "o1@0", "ref-o1"), "graveyard", gy_card.logical_object_id),
                MilledCardResult(MillObjectIdentity("o2", "o2@0", "ref-o2"), "exile", exile_card.logical_object_id),
                MilledCardResult(MillObjectIdentity("o3", "o3@0", "ref-o3"), "hand", hand_card.logical_object_id),
                MilledCardResult(MillObjectIdentity("o4", "o4@0", "ref-o4"), "graveyard", "o4@1"),
            ),
        )
        found = resolve_linked_milled_cards(host, result)
        self.assertEqual(("ref-o1", "ref-o2"), tuple(c.ref for c in found))
        creatures = resolve_linked_milled_cards(host, result, predicate=lambda c: "Creature" in type_map[c.object_id])
        self.assertEqual(("ref-o1",), tuple(c.ref for c in creatures))

        # Compiler binding recognizes linked phrases without loosening fixed_mill_effect_template.
        linked = linked_milled_cards_binding_template("the cards milled this way.")
        self.assertIsNotNone(linked)
        assert linked is not None
        self.assertTrue(linked.public_zones_only)
        self.assertEqual("the", linked.quantifier)
        singular_a = linked_milled_cards_binding_template("a milled card")
        self.assertIsNotNone(singular_a)
        assert singular_a is not None
        self.assertEqual("a", singular_a.quantifier)
        self.assertIsNone(linked_milled_cards_binding_template("cards in your graveyard"))
        self.assertIsNone(fixed_mill_effect_template("Mill two cards and exile cards milled this way."))

    def test_b11w4_701_17d_single_mill_replaced_into_multiple_cards(self):
        c1 = _card("m1", zone="graveyard", name="Goblin")
        c2 = _card("m2", zone="exile", name="Wrath")
        c_priv = _card("m3", zone="hand", name="Secret")
        mv = {"m1": 3, "m2": 5, "m3": 10}
        host = _host_with_cards(c1, c2, c_priv)
        expanded = MillResult(
            player="A",
            requested_count=1,
            effective_count=3,
            cards=(
                MilledCardResult(MillObjectIdentity("m1", "m1@0", "ref-m1"), "graveyard", c1.logical_object_id),
                MilledCardResult(MillObjectIdentity("m2", "m2@0", "ref-m2"), "exile", c2.logical_object_id),
                MilledCardResult(MillObjectIdentity("m3", "m3@0", "ref-m3"), "hand", c_priv.logical_object_id),
            ),
        )
        # Multiple info answers & sum (private zone destination excluded).
        self.assertEqual((3, 5), resolve_expanded_single_mill_info(host, expanded, lambda c: mv[c.object_id]))
        self.assertEqual(8, sum_expanded_single_mill_value(host, expanded, lambda c: mv[c.object_id]))

        # Permission applies to each public milled card.
        perms = expanded_single_mill_permissions(host, expanded, "cast")
        self.assertEqual((("ref-m1", "cast"), ("ref-m2", "cast")), tuple((c.ref, p) for c, p in perms))

        # "the" card affects each public milled card; "a" card requires choice.
        self.assertEqual(
            ("ref-m1", "ref-m2"),
            tuple(c.ref for c in expanded_single_mill_targets(host, expanded, quantifier="the")),
        )
        self.assertEqual(
            ("ref-m2",),
            tuple(c.ref for c in expanded_single_mill_targets(host, expanded, quantifier="a", chosen_ref="ref-m2")),
        )
        with self.assertRaises(GameRuleError):
            expanded_single_mill_targets(host, expanded, quantifier="a")
        with self.assertRaises(GameRuleError):
            expanded_single_mill_targets(host, expanded, quantifier="a", chosen_ref="ref-m3")

        # Negative: CR 701.17d applies only when requested_count == 1.
        multi = MillResult(
            player="A",
            requested_count=2,
            cards=(
                MilledCardResult(MillObjectIdentity("m1", "m1@0", "ref-m1"), "graveyard", c1.logical_object_id),
                MilledCardResult(MillObjectIdentity("m2", "m2@0", "ref-m2"), "exile", c2.logical_object_id),
            ),
        )
        with self.assertRaises(GameRuleError):
            sum_expanded_single_mill_value(host, multi, lambda c: mv[c.object_id])
        with self.assertRaises(GameRuleError):
            expanded_single_mill_permissions(host, expanded, "steal")


class RulesB11W4Surveil70125Tests(unittest.TestCase):
    """CR 701.25a isolated optional and targeted Surveil variants."""

    def test_b11w4_701_25a_optional_and_targeted_variants_preserve_strict_fixed_grammar(self):
        opt = optional_surveil_effect_template("You may surveil 2.")
        self.assertIsNotNone(opt)
        assert opt is not None
        self.assertTrue(can_decline_optional_surveil(opt.effect))
        self.assertIsNone(fixed_surveil_effect_template("You may surveil 2."))
        self.assertIsNone(optional_surveil_effect_template("You may surveil 0."))

        tgt_player = targeted_surveil_effect_template("Target player surveils 3.")
        tgt_opp = targeted_surveil_effect_template("Target opponent surveils 1.")
        self.assertIsNotNone(tgt_player)
        self.assertIsNotNone(tgt_opp)
        assert tgt_player is not None and tgt_opp is not None
        self.assertEqual(3, tgt_player.effect["count"])
        self.assertEqual("opponent", tgt_opp.target_schema["player_relation"])
        self.assertFalse(can_decline_optional_surveil(tgt_player.effect))
        self.assertIsNone(fixed_surveil_effect_template("Target player surveils 3."))

        # Privacy boundary: only the surveilling player may look at and partition their library.
        validate_targeted_surveil_actor(tgt_player.effect, chooser="B", target_player="B")
        with self.assertRaises(SemanticChoiceError):
            validate_targeted_surveil_actor(tgt_player.effect, chooser="A", target_player="B")
        with self.assertRaises(SemanticChoiceError):
            can_decline_optional_surveil({"op": "surveil", "player": "$controller", "count": 2, "optional": "yes"})


class RulesB11W4Explore70144Tests(unittest.TestCase):
    """CR 701.44d multi-permanent Explore lowering and APNAP coordinator."""

    def test_b11w4_701_44d_multi_explore_lowering_and_apnap_order(self):
        each_ctrl = multi_explore_effect_template("Each creature you control explores.")
        each_all = multi_explore_effect_template("Each permanent explores.")
        two_tgt = multi_explore_effect_template("Two target creatures you control explore.")
        up_to_two = multi_explore_effect_template("Up to two target creatures you control explore.")
        self.assertIsNotNone(each_ctrl)
        self.assertIsNotNone(each_all)
        self.assertIsNotNone(two_tgt)
        self.assertIsNotNone(up_to_two)
        assert up_to_two is not None
        self.assertEqual(0, up_to_two.target_schema["min_count"])

        # Existing single-explore grammar stays closed.
        self.assertIsNone(single_explore_effect_template("Each creature you control explores."))
        self.assertIsNone(multi_explore_effect_template("Each creature you control explores twice."))
        self.assertIsNone(multi_explore_effect_template("If a creature would explore, it explores twice instead."))

        # 4-player APNAP: order is (B, C, D, A); C has none; D has 1; B has 2 (one left battlefield, last-controlled by B).
        e_b1 = ExploreExplorerEntry("ob1", "lb1", "b1", "B")
        e_b2 = ExploreExplorerEntry("ob2", "lb2", "b2", "B")
        e_d1 = ExploreExplorerEntry("od1", "ld1", "d1", "D")
        e_a1 = ExploreExplorerEntry("oa1", "la1", "a1", "A")
        coord = SimultaneousExploreCoordinator(
            apnap_order=("B", "C", "D", "A"),
            remaining=(e_a1, e_d1, e_b1, e_b2),
        )
        self.assertEqual("B", coord.current_chooser())
        self.assertEqual(("b1", "b2"), tuple(e.ref for e in coord.legal_choices()))

        # Out-of-order and foreign-ref choices rejected.
        with self.assertRaises(ValueError):
            coord.choose_next("A", "a1")
        with self.assertRaises(ValueError):
            coord.choose_next("B", "d1")

        # B picks b2 first; B still has b1 so B goes again (repeat per 701.44d).
        coord, picked1 = coord.choose_next("B", "b2")
        self.assertEqual("b2", picked1.ref)
        self.assertEqual("B", coord.current_chooser())

        # Replay snapshot round-trip mid-sequence.
        coord = SimultaneousExploreCoordinator.from_dict(json.loads(json.dumps(coord.to_dict())))
        coord, picked2 = coord.choose_next("B", "b1")
        self.assertEqual("b1", picked2.ref)

        # C has no explorers, so APNAP skips directly to D, then A.
        self.assertEqual("D", coord.current_chooser())
        coord, picked3 = coord.choose_next("D", "d1")
        self.assertEqual("d1", picked3.ref)
        self.assertEqual("A", coord.current_chooser())
        coord, picked4 = coord.choose_next("A", "a1")
        self.assertEqual("a1", picked4.ref)
        self.assertTrue(coord.done)
        self.assertIsNone(coord.current_chooser())
        self.assertEqual(("b2", "b1", "d1", "a1"), tuple(e.ref for e in coord.completed))
        with self.assertRaises(ValueError):
            coord.choose_next("A", "a1")


if __name__ == "__main__":
    unittest.main()
