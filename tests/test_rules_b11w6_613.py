"""CR 613.8a keyword-scope dependency regression tests and CR 613.1/5/7/11 audit checks."""

from __future__ import annotations

import unittest
from dataclasses import replace

from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effects import (
    CharacteristicState,
    evaluate_continuous_effects,
    order_continuous_effects,
)
from quorune.object_predicate import ObjectQuerySpec


def _effect(
    effect_id: str,
    stage: str,
    timestamp: int,
    op: str,
    value=None,
    **kwargs,
) -> ContinuousEffect:
    return ContinuousEffect(
        effect_id=effect_id,
        source_id="src",
        layer=Layer(int(stage[0])),
        sublayer=stage,
        timestamp=timestamp,
        operations=(ContinuousOperation(op, value),),
        **kwargs,
    )


class Cr613KeywordScopeDependencyTests(unittest.TestCase):
    def test_positive_unchanged_keyword_scope_creates_no_false_edge(self) -> None:
        conditional = _effect(
            "condition",
            "6",
            1,
            "add_ability",
            "Vigilance",
            applies=ObjectQuerySpec(keywords_all=("flying",)),
        )
        grant = _effect("grant", "6", 3, "add_ability", "Flying")
        # Positive: already has flying -> no false edge, timestamp order preserved.
        for plan in ((grant, conditional), (conditional, grant)):
            present = CharacteristicState("Bird", controller="A", card_types={"Creature"}, abilities=["Flying"])
            result = evaluate_continuous_effects(present, plan)
            self.assertEqual(("condition", "grant"), result.applied_effects)
            self.assertEqual((), result.dependency_cycles)
            self.assertEqual(["Flying", "Vigilance"], result.characteristics["abilities"])

        # Negative: lacks flying -> live probe creates dependency, grant runs first.
        for plan in ((grant, conditional), (conditional, grant)):
            absent = CharacteristicState("Bear", controller="A", card_types={"Creature"})
            result = evaluate_continuous_effects(absent, plan)
            self.assertEqual(("grant", "condition"), result.applied_effects)
            self.assertEqual((), result.dependency_cycles)
            self.assertEqual(["Flying", "Vigilance"], result.characteristics["abilities"])

    def test_non_mutual_keyword_qualified_grant_creates_no_false_edge(self) -> None:
        conditional = _effect(
            "flying_reward",
            "6",
            1,
            "add_ability",
            "Vigilance",
            applies=ObjectQuerySpec(keywords_all=("flying",)),
        )
        # Qualified by an unrelated keyword ("trample"), does not depend on flying_reward.
        peer_grant = _effect(
            "trample_grants_flying",
            "6",
            3,
            "add_ability",
            "Flying",
            applies=ObjectQuerySpec(keywords_all=("trample",)),
        )
        already_flying = CharacteristicState(
            "Drake",
            controller="A",
            card_types={"Creature"},
            abilities=["Flying", "Trample"],
        )
        result = evaluate_continuous_effects(already_flying, (peer_grant, conditional))
        self.assertEqual(("flying_reward", "trample_grants_flying"), result.applied_effects)
        self.assertEqual((), result.dependency_cycles)

    def test_mutual_keyword_cycle_reports_cycle_and_negative_scope_remains_board_wide(self) -> None:
        ctx = {
            "object_id": "body",
            "logical_object_id": "body@0",
            "ref": "BODY",
            "zone": "battlefield",
            "owner": "A",
            "controller": "A",
        }
        menace_cond = _effect(
            "menace_cond",
            "6",
            1,
            "add_ability",
            "Flying",
            applies=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), keywords_all=("menace",)),
        )
        flying_cond = _effect(
            "flying_cond",
            "6",
            2,
            "add_ability",
            "Menace",
            applies=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), keywords_all=("flying",)),
        )
        vanilla = CharacteristicState("Body", controller="A", card_types={"Creature"}, power=2, toughness=2)
        cycle_result = evaluate_continuous_effects(vanilla, (menace_cond, flying_cond), context=ctx)
        self.assertEqual((("menace_cond", "flying_cond"),), cycle_result.dependency_cycles)
        self.assertEqual([], cycle_result.characteristics["abilities"])

        # Negative-keyword query keeps board-wide dependency on remove_all_abilities (Chaosphere + Humility).
        absence = _effect(
            "absence",
            "6",
            1,
            "add_ability",
            "Reach",
            applies=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), keywords_none=("flying",)),
        )
        removal = _effect("remove_all", "6", 3, "remove_all_abilities")
        ground = evaluate_continuous_effects(
            CharacteristicState("Ground", controller="A", card_types={"Creature"}),
            (absence, removal),
            context=ctx,
        )
        self.assertEqual(("remove_all", "absence"), ground.applied_effects)
        self.assertEqual(["Reach"], ground.characteristics["abilities"])

    def test_removal_and_prohibition_still_order_before_positive_keyword_scopes(self) -> None:
        conditional = _effect(
            "condition",
            "6",
            1,
            "add_ability",
            "Vigilance",
            applies=ObjectQuerySpec(keywords_all=("flying",)),
        )
        for op in ("remove_ability", "prohibit_ability"):
            with self.subTest(op=op):
                loss = _effect("loss", "6", 2, op, "flying")
                bird = CharacteristicState("Bird", controller="A", card_types={"Creature"}, abilities=["Flying"])
                result = evaluate_continuous_effects(bird, (conditional, loss))
                self.assertEqual(("loss",), result.applied_effects)
                self.assertEqual(("condition",), result.inapplicable_effects)
                self.assertNotIn("Vigilance", result.characteristics["abilities"])

    def test_non_live_order_continuous_effects_retains_conservative_edge(self) -> None:
        conditional = _effect(
            "condition",
            "6",
            1,
            "add_ability",
            "Vigilance",
            applies=ObjectQuerySpec(keywords_all=("flying",)),
        )
        grant = _effect("grant", "6", 3, "add_ability", "Flying")
        ordered, cycles = order_continuous_effects((conditional, grant))
        self.assertEqual(["grant", "condition"], [e.effect_id for e in ordered])
        self.assertEqual([], cycles)

    def test_instant_reevaluation_clears_expired_prohibition_and_source_departure(self) -> None:
        # CR 613.5 sanity check for declarative evaluation across state reads.
        identity = ContinuousObjectIdentity("body", "body@1")
        ban = _effect(
            "ban",
            "6",
            1,
            "prohibit_ability",
            "flying",
            duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
            source_present=True,
        )
        grant = _effect(
            "grant",
            "6",
            2,
            "add_ability",
            "Flying",
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(identity,),
        )
        reused = CharacteristicState("Body", controller="A", card_types={"Creature"})
        blocked = evaluate_continuous_effects(reused, (ban, grant), context=identity.to_dict())
        self.assertEqual([], blocked.characteristics["abilities"])
        self.assertEqual(["flying"], blocked.characteristics.get("prohibited_keywords", []))

        lifted = evaluate_continuous_effects(
            reused,
            (replace(ban, source_present=False), grant),
            context=identity.to_dict(),
        )
        self.assertEqual(["Flying"], lifted.characteristics["abilities"])
        self.assertNotIn("prohibited_keywords", lifted.characteristics)


if __name__ == "__main__":
    unittest.main()
