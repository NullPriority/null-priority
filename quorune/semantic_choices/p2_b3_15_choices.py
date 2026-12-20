"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-75``
(``p2-b3-15``).

1. ``GilraenBlinkChoiceHandler`` — Exiles another target creature you control.
   If the exiled object is a non-token card, asks controller whether to return
   it to the battlefield now (no counters) or at the beginning of the next end
   step (with a vigilance counter and a lifelink counter). If the target is a
   token, auto-continues with exile only (tokens cease to exist per ruling
   12765).
2. ``GilraenDelayedReturnChoiceHandler`` — Auto-continues the once-only
   beginning-of-next-end-step delayed trigger that returns the exiled card
   under its owner's control with a vigilance counter and a lifelink counter.
3. ``HithlainRopeSearchLandChoiceHandler`` — Searches controller's library for
   an optional basic land card, puts it onto the battlefield tapped, shuffles,
   and passes control of Hithlain Rope to the player to controller's right.
4. ``HithlainRopeDrawChoiceHandler`` — Auto-continues drawing a card and
   passing control of Hithlain Rope to the player to controller's right.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_15_runtime import (
    GILRAEN_BLINK_HANDLER_ID,
    GILRAEN_BLINK_OP,
    GILRAEN_CAPABILITY,
    GILRAEN_CHOICES,
    GILRAEN_DELAYED_RETURN_HANDLER_ID,
    GILRAEN_DELAYED_RETURN_OP,
    GILRAEN_NAME,
    GilraenBlinkIntent,
    GilraenDelayedReturnIntent,
    HITHLAIN_ROPE_DRAW_CAPABILITY,
    HITHLAIN_ROPE_DRAW_HANDLER_ID,
    HITHLAIN_ROPE_DRAW_OP,
    HITHLAIN_ROPE_NAME,
    HITHLAIN_ROPE_RAMP_CAPABILITY,
    HITHLAIN_ROPE_RAMP_HANDLER_ID,
    HITHLAIN_ROPE_RAMP_OP,
    HithlainRopeDrawIntent,
    HithlainRopeSearchLandIntent,
    is_basic_land_row,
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


def _query_object_by_ref(query: Any, ref: str) -> Any | None:
    if hasattr(query, "object"):
        found = query.object(ref)
        if found is not None:
            return found
    for row in query.objects(zones=("battlefield",)):
        if str(getattr(row, "ref", "")) == ref:
            return row
    return None


def _basic_land_candidates(query: Any, actor: str) -> dict[str, str]:
    rows = query.objects(zones=("library",), owner=actor)
    out: dict[str, str] = {}
    for row in rows:
        if row.owner == actor and is_basic_land_row(row):
            out[str(row.ref)] = str(row.logical_object_id)
    return out


# ---------------------------------------------------------------------------
# 1. Gilraen, Dúnedain Protector — exile & choose immediate vs end-step return
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GilraenBlinkChoiceHandler:
    operation: str = GILRAEN_BLINK_OP
    handler_id: str = GILRAEN_BLINK_HANDLER_ID
    schema_version: int = 1
    family: str = "choice.blink_timing"
    rule_references: tuple[str, ...] = ("122.1b", "400.7", "602.2", "603.7", "608.2c", "701.10")
    capability_dependencies: tuple[str, ...] = (GILRAEN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_15_version",
        "_actor",
        "_target_ref",
        "_target_logical_id",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "target_ref")
    mutation_path: tuple[str, ...] = ("move_object_intent", "change_control", "schedule_delayed_trigger")
    replay_fixture: str = "tests.test_p2_sb_75.P2Sb75GilraenTests.test_gilraen_delayed_return_adds_vigilance_and_lifelink_counters_p2_sb_75"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_75",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_15_version") != 1:
            raise SemanticChoiceError("Gilraen blink effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        target_ref = effect.get("_target_ref")
        expected_logical_id = effect.get("_target_logical_id")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Gilraen blink requires a valid actor")
        if (
            type(target_ref) is not str
            or not target_ref
            or type(expected_logical_id) is not str
            or not expected_logical_id
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Gilraen target unavailable."),
            )
        target_row = _query_object_by_ref(context.query, target_ref)
        if target_row is None or getattr(target_row, "zone", None) != "battlefield":
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Gilraen target left the battlefield."),
            )
        if getattr(target_row, "controller", None) != actor:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Gilraen target no longer controlled by actor."),
            )
        if getattr(target_row, "token", False):
            # Ruling 12765: token ceases to exist in exile, no return choice needed.
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    GilraenBlinkIntent(
                        actor=actor,
                        target_ref=target_ref,
                        expected_target_logical_id=expected_logical_id,
                        return_now=False,
                        source_object_id=effect.get("_source_object_id"),
                        source_logical_object_id=effect.get("_source_logical_object_id"),
                        reason=GILRAEN_NAME,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="Exiled token ceases to exist and cannot return.",
                ),
            )
        continuation = FrozenMap(dict(effect))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GILRAEN_NAME}: Return the exiled card to the battlefield "
                    "now (return_now), or wait until the beginning of the next end "
                    "step with a vigilance counter and a lifelink counter "
                    "(return_at_end_step)?"
                ),
                choice=ScalarChoice(
                    field_name="choice",
                    legal_values=GILRAEN_CHOICES,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": GILRAEN_NAME,
                        "target_ref": target_ref,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        target_ref = effect.get("_target_ref")
        expected_logical_id = effect.get("_target_logical_id")
        if (
            effect.get("p2_b3_15_version") != 1
            or type(actor) is not str
            or not actor
            or type(target_ref) is not str
            or not target_ref
            or type(expected_logical_id) is not str
            or not expected_logical_id
        ):
            raise SemanticChoiceError("Gilraen blink continuation is invalid")

        chosen = response.get("choice")
        if type(chosen) is not str or chosen not in GILRAEN_CHOICES:
            raise SemanticChoiceError(
                f"Gilraen return choice must be one of {GILRAEN_CHOICES}, got {chosen!r}"
            )

        return SemanticChoiceCompletion(
            intents=(
                GilraenBlinkIntent(
                    actor=actor,
                    target_ref=target_ref,
                    expected_target_logical_id=expected_logical_id,
                    return_now=(chosen == "return_now"),
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                    reason=GILRAEN_NAME,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Gilraen, Dúnedain Protector — delayed end-step return trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GilraenDelayedReturnChoiceHandler:
    operation: str = GILRAEN_DELAYED_RETURN_OP
    handler_id: str = GILRAEN_DELAYED_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed"
    rule_references: tuple[str, ...] = ("122.1b", "400.7", "603.7")
    capability_dependencies: tuple[str, ...] = (GILRAEN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_15_version",
        "actor",
        "object_id",
        "expected_logical_object_id",
        "expected_zone_change_counter",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("move_object_intent", "change_control")
    replay_fixture: str = "tests.test_p2_sb_75.P2Sb75GilraenTests.test_gilraen_delayed_return_adds_vigilance_and_lifelink_counters_p2_sb_75"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_75",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        del context
        if effect.get("p2_b3_15_version") != 1:
            raise SemanticChoiceError("Gilraen delayed return effect version is invalid")
        intent = GilraenDelayedReturnIntent(
            actor=str(effect["actor"]),
            object_id=str(effect["object_id"]),
            expected_logical_object_id=str(effect["expected_logical_object_id"]),
            expected_zone_change_counter=int(effect["expected_zone_change_counter"]),
            reason=f"{GILRAEN_NAME} (next end step)",
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="Gilraen delayed trigger returns exiled card with vigilance and lifelink counters.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Gilraen delayed return auto-continues and takes no selection")


# ---------------------------------------------------------------------------
# 3. Hithlain Rope — search basic land, put tapped, shuffle, pass right
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HithlainRopeSearchLandChoiceHandler:
    operation: str = HITHLAIN_ROPE_RAMP_OP
    handler_id: str = HITHLAIN_ROPE_RAMP_HANDLER_ID
    schema_version: int = 1
    family: str = "search.library"
    rule_references: tuple[str, ...] = ("205.4c", "602.2", "701.19", "701.20", "800.4a")
    capability_dependencies: tuple[str, ...] = (HITHLAIN_ROPE_RAMP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_15_version",
        "_actor",
        "_candidates",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ("_candidates",)
    projected_fields: tuple[str, ...] = ("card_name", "optional")
    mutation_path: tuple[str, ...] = ("move_object_intent", "shuffle_library_intent", "change_control")
    replay_fixture: str = "tests.test_p2_sb_75.P2Sb75HithlainRopeTests.test_hithlain_rope_search_basic_land_tapped_and_passes_right_p2_sb_75"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_75",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_15_version") != 1:
            raise SemanticChoiceError("Hithlain Rope search effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Hithlain Rope search requires a valid actor")
        candidates = _basic_land_candidates(context.query, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    HithlainRopeSearchLandIntent(
                        actor=actor,
                        selected_ref=None,
                        expected_logical_id=None,
                        source_object_id=effect.get("_source_object_id"),
                        source_logical_object_id=effect.get("_source_logical_object_id"),
                        reason=HITHLAIN_ROPE_NAME,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="No basic land cards in library; shuffle and pass control right.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{HITHLAIN_ROPE_NAME}: Search your library for up to one basic "
                    "land card to put onto the battlefield tapped, then shuffle."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("library",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": HITHLAIN_ROPE_NAME,
                        "optional": True,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_candidates": candidates,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        candidates = effect.get("_candidates")
        if (
            effect.get("p2_b3_15_version") != 1
            or type(actor) is not str
            or not actor
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Hithlain Rope search continuation is invalid")

        raw_selected = response.get("cards", ())
        if raw_selected is None:
            raw_selected = ()
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) > 1:
            raise SemanticChoiceError("Hithlain Rope allows selecting at most one basic land card")

        selected_ref: str | None = None
        expected_logical_id: str | None = None
        if len(raw_selected) == 1:
            ref = raw_selected[0]
            if type(ref) is not str or ref not in candidates:
                raise SemanticChoiceError(
                    f"Card {ref!r} is not an eligible basic land card in your library"
                )
            selected_ref = ref
            expected_logical_id = str(candidates[ref])

        return SemanticChoiceCompletion(
            intents=(
                HithlainRopeSearchLandIntent(
                    actor=actor,
                    selected_ref=selected_ref,
                    expected_logical_id=expected_logical_id,
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                    reason=HITHLAIN_ROPE_NAME,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 4. Hithlain Rope — draw a card, pass right
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HithlainRopeDrawChoiceHandler:
    operation: str = HITHLAIN_ROPE_DRAW_OP
    handler_id: str = HITHLAIN_ROPE_DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "draw.and_pass_control"
    rule_references: tuple[str, ...] = ("121.1", "602.2", "800.4a")
    capability_dependencies: tuple[str, ...] = (HITHLAIN_ROPE_DRAW_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_15_version",
        "_actor",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("draw", "change_control")
    replay_fixture: str = "tests.test_p2_sb_75.P2Sb75HithlainRopeTests.test_hithlain_rope_draw_and_passes_right_2p_and_4p_p2_sb_75"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_75",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_15_version") != 1:
            raise SemanticChoiceError("Hithlain Rope draw effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Hithlain Rope draw requires a valid actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                HithlainRopeDrawIntent(
                    actor=actor,
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                    reason=HITHLAIN_ROPE_NAME,
                ),
            ),
            auto_continue=AutoContinue(
                reason="Draw a card and pass control of Hithlain Rope to the player to your right.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Hithlain Rope draw auto-continues and takes no selection")


P2_B3_15_CHOICE_HANDLERS: tuple[Any, ...] = (
    GilraenBlinkChoiceHandler(),
    GilraenDelayedReturnChoiceHandler(),
    HithlainRopeSearchLandChoiceHandler(),
    HithlainRopeDrawChoiceHandler(),
)

__all__ = [
    "GilraenBlinkChoiceHandler",
    "GilraenDelayedReturnChoiceHandler",
    "HithlainRopeDrawChoiceHandler",
    "HithlainRopeSearchLandChoiceHandler",
    "P2_B3_15_CHOICE_HANDLERS",
]
