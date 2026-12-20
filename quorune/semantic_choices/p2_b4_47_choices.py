"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-167``
(``p2-b4-47``).

1. ``KarmicJusticeChoiceHandler`` — Prompts controller via optional
   ``ObjectChoice`` to pick a target permanent controlled by the specific
   opponent whose spell or ability destroyed a noncreature permanent they
   controlled (CR 603.2, 603.5, 603.10a, 701.7), or auto-continues if declined /
   pre-supplied / no legal targets exist.
2. ``SealOfTheGuildpactChooseColorsChoiceHandler`` — Prompts controller to
   choose two distinct colors from W/U/B/R/G as Seal of the Guildpact enters
   the battlefield (CR 105.1, 614.1c, 614.12), or auto-continues if
   pre-supplied.
3. ``SealOfTheGuildpactCostReductionChoiceHandler`` — Auto-continues with
   ``SealOfTheGuildpactCostReductionIntent`` computing generic mana cost
   reduction for a spell cast by the controller (CR 601.2f, 400.7).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_47_runtime import (
    KARMIC_JUSTICE_CAPABILITY,
    KARMIC_JUSTICE_HANDLER_ID,
    KARMIC_JUSTICE_NAME,
    KARMIC_JUSTICE_OP,
    SEAL_CHOOSE_COLORS_CAPABILITY,
    SEAL_CHOOSE_COLORS_HANDLER_ID,
    SEAL_CHOOSE_COLORS_OP,
    SEAL_COST_REDUCTION_CAPABILITY,
    SEAL_COST_REDUCTION_HANDLER_ID,
    SEAL_COST_REDUCTION_OP,
    SEAL_OF_THE_GUILDPACT_NAME,
    KarmicJusticeDestroyIntent,
    SealOfTheGuildpactChooseColorsIntent,
    SealOfTheGuildpactCostReductionIntent,
    _card_by_ref,
    _card_colors,
    _card_mana_cost,
    _current_turn_sequence,
    apply_generic_cost_reduction,
    compute_seal_cost_reduction,
    legal_karmic_justice_targets,
    normalize_two_distinct_colors,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)

LEGAL_TWO_COLOR_PAIRS: tuple[str, ...] = (
    "W,U",
    "W,B",
    "W,R",
    "W,G",
    "U,B",
    "U,R",
    "U,G",
    "B,R",
    "B,G",
    "R,G",
)


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "chosen_ref",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_two_colors(response: Any) -> tuple[str, str]:
    raw = response
    if isinstance(response, Mapping):
        for key in ("chosen_colors", "colors", "selected_colors", "value"):
            if key in response:
                raw = response[key]
                break
        else:
            raise SemanticChoiceError(
                f"Missing chosen_colors in response: {sorted(response.keys())}"
            )
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        raw = parts
    try:
        return normalize_two_distinct_colors(raw)
    except Exception as exc:
        raise SemanticChoiceError(str(exc)) from exc


# ---------------------------------------------------------------------------
# 1. Karmic Justice — optional destroy target permanent opponent controls
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KarmicJusticeChoiceHandler:
    operation: str = KARMIC_JUSTICE_OP
    handler_id: str = KARMIC_JUSTICE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.permanent_destroyed.destroy_opponent_permanent"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.2",
        "603.5",
        "603.10a",
        "701.7",
    )
    capability_dependencies: tuple[str, ...] = (KARMIC_JUSTICE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_47_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "opponent_seat",
        "destroyed_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "opponent_seat",
        "destroyed_ref",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "players.stats")
    replay_fixture: str = "karmic_justice_trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_167",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_47_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_47_version for Karmic Justice"
            )
        actor = str(
            effect.get("player")
            or effect.get("_actor")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = effect.get("_source_object_id")
        opponent_seat = str(effect.get("opponent_seat") or "")
        destroyed_ref = effect.get("destroyed_ref")
        turn_seq = _current_turn_sequence(context)

        legal = legal_karmic_justice_targets(context, opponent_seat=opponent_seat)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {KARMIC_JUSTICE_NAME}: {target_ref}"
                )
            intent = KarmicJusticeDestroyIntent(
                player=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                opponent_seat=opponent_seat,
                target_ref=target_ref,
                destroyed_ref=str(destroyed_ref) if destroyed_ref else None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = KarmicJusticeDestroyIntent(
                player=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                opponent_seat=opponent_seat,
                target_ref=None,
                destroyed_ref=str(destroyed_ref) if destroyed_ref else None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=legal,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{KARMIC_JUSTICE_NAME}: you may destroy target permanent "
                f"controlled by {opponent_seat}."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": KARMIC_JUSTICE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "opponent_seat": opponent_seat,
                    "destroyed_ref": destroyed_ref,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": KARMIC_JUSTICE_OP,
                    "p2_b4_47_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "opponent_seat": opponent_seat,
                    "destroyed_ref": destroyed_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_47_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_47_version for Karmic Justice"
            )
        actor = str(
            effect.get("player")
            or effect.get("_actor")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = effect.get("_source_object_id")
        opponent_seat = str(effect.get("opponent_seat") or "")
        destroyed_ref = effect.get("destroyed_ref")
        legal = legal_karmic_justice_targets(context, opponent_seat=opponent_seat)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is not None and target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {KARMIC_JUSTICE_NAME}: {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = KarmicJusticeDestroyIntent(
            player=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            opponent_seat=opponent_seat,
            target_ref=target_ref,
            destroyed_ref=str(destroyed_ref) if destroyed_ref else None,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            continuation_effect=FrozenMap(
                {
                    "op": KARMIC_JUSTICE_OP,
                    "p2_b4_47_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "opponent_seat": opponent_seat,
                    "destroyed_ref": destroyed_ref,
                    "target_ref": target_ref,
                }
            ),
            intents=(intent,),
        )


# ---------------------------------------------------------------------------
# 2. Seal of the Guildpact — choose two colors as it enters
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SealOfTheGuildpactChooseColorsChoiceHandler:
    operation: str = SEAL_CHOOSE_COLORS_OP
    handler_id: str = SEAL_CHOOSE_COLORS_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.enters_choose_two_colors"
    rule_references: tuple[str, ...] = ("105.1", "400.7", "614.1c", "614.12")
    capability_dependencies: tuple[str, ...] = (SEAL_CHOOSE_COLORS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_47_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "chosen_colors",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_pairs",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "players.stats")
    replay_fixture: str = "seal_of_the_guildpact_choose_colors"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_167",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_47_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_47_version for Seal of the Guildpact"
            )
        actor = str(
            effect.get("player")
            or effect.get("_actor")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = effect.get("_source_object_id")
        turn_seq = _current_turn_sequence(context)

        if "chosen_colors" in effect and effect.get("chosen_colors") is not None:
            colors = _extract_two_colors(effect.get("chosen_colors"))
            intent = SealOfTheGuildpactChooseColorsIntent(
                player=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                chosen_colors=colors,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_colors",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="chosen_colors",
            legal_values=LEGAL_TWO_COLOR_PAIRS,
            nonempty=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{SEAL_OF_THE_GUILDPACT_NAME}: choose two distinct colors "
                "(W, U, B, R, or G)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": SEAL_OF_THE_GUILDPACT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_pairs": LEGAL_TWO_COLOR_PAIRS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SEAL_CHOOSE_COLORS_OP,
                    "p2_b4_47_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_47_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_47_version for Seal of the Guildpact"
            )
        actor = str(
            effect.get("player")
            or effect.get("_actor")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = effect.get("_source_object_id")
        colors = _extract_two_colors(response)
        turn_seq = _current_turn_sequence(context)
        intent = SealOfTheGuildpactChooseColorsIntent(
            player=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            chosen_colors=colors,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            continuation_effect=FrozenMap(
                {
                    "op": SEAL_CHOOSE_COLORS_OP,
                    "p2_b4_47_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "chosen_colors": list(colors),
                }
            ),
            intents=(intent,),
        )


# ---------------------------------------------------------------------------
# 3. Seal of the Guildpact — static spell cost reduction
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SealOfTheGuildpactCostReductionChoiceHandler:
    operation: str = SEAL_COST_REDUCTION_OP
    handler_id: str = SEAL_COST_REDUCTION_HANDLER_ID
    schema_version: int = 1
    family: str = "static.cost_reduction.chosen_colors"
    rule_references: tuple[str, ...] = ("105.1", "400.7", "601.2f")
    capability_dependencies: tuple[str, ...] = (SEAL_COST_REDUCTION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_47_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "spell_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "spell_ref",
        "reduction",
    )
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "seal_of_the_guildpact_cost_reduction"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_167",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_47_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_47_version for Seal of the Guildpact"
            )
        actor = str(
            effect.get("player")
            or effect.get("_actor")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = effect.get("_source_object_id")
        spell_ref = effect.get("spell_ref")
        db = getattr(context, "db", None)
        spell_colors = tuple(effect.get("spell_colors") or ())
        mana_cost_before = str(effect.get("mana_cost_before") or "")
        if spell_ref:
            card = _card_by_ref(context, str(spell_ref))
            if card is not None:
                if not spell_colors:
                    spell_colors = _card_colors(card, db)
                if not mana_cost_before:
                    mana_cost_before = _card_mana_cost(card, db)
        reduction = compute_seal_cost_reduction(
            context,
            caster_seat=actor,
            spell_colors=spell_colors,
            db=db,
        )
        mana_cost_after = apply_generic_cost_reduction(mana_cost_before, reduction)
        turn_seq = _current_turn_sequence(context)
        intent = SealOfTheGuildpactCostReductionIntent(
            player=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            spell_ref=str(spell_ref) if spell_ref else None,
            spell_colors=spell_colors,
            reduction=reduction,
            mana_cost_before=mana_cost_before,
            mana_cost_after=mana_cost_after,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="static_cost_reduction",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "SealOfTheGuildpactCostReductionChoiceHandler does not accept responses"
        )


P2_B4_47_CHOICE_HANDLERS = (
    KarmicJusticeChoiceHandler(),
    SealOfTheGuildpactChooseColorsChoiceHandler(),
    SealOfTheGuildpactCostReductionChoiceHandler(),
)
