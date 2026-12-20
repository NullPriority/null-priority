"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-266``
(``p2-b6-26``).

1. ``CorporealProjectionChoiceHandler`` — Selects normal vs overload cast mode
   (or auto-applies overload when ``overloaded=True`` in the effect/context).
2. ``CorporealProjectionTargetChoiceHandler`` — Selects target creature you
   control for a non-overloaded Corporeal Projection and emits
   ``CorporealProjectionIntent``.
3. ``CovetousElegyChoiceHandler`` — In APNAP order, asks each in-game player
   to choose up to two creatures they control to keep, then emits
   ``CovetousElegyIntent`` for simultaneous sacrifice and Treasure creation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_26_runtime import (
    CORPOREAL_PROJECTION_CAPABILITY,
    CORPOREAL_PROJECTION_HANDLER_ID,
    CORPOREAL_PROJECTION_MODE_NORMAL,
    CORPOREAL_PROJECTION_MODE_OVERLOAD,
    CORPOREAL_PROJECTION_NAME,
    CORPOREAL_PROJECTION_OP,
    CORPOREAL_PROJECTION_TARGET_HANDLER_ID,
    CORPOREAL_PROJECTION_TARGET_OP,
    COVETOUS_ELEGY_CAPABILITY,
    COVETOUS_ELEGY_HANDLER_ID,
    COVETOUS_ELEGY_KEEP_MAX,
    COVETOUS_ELEGY_NAME,
    COVETOUS_ELEGY_OP,
    CorporealProjectionIntent,
    CovetousElegyIntent,
    _current_turn_sequence,
    _ordered_in_game_players,
    legal_controlled_creatures,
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


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "option", "mode"):
            if key in response:
                val = response[key]
                if isinstance(val, str):
                    return val
    raise SemanticChoiceError(
        f"Unsupported scalar response for {field_name}: {type(response).__name__}"
    )


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str) and response:
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 1 and isinstance(response[0], str) and response[0]:
            return response[0]
        raise SemanticChoiceError(
            f"Expected exactly 1 ref for {field_name}, got {len(response)}"
        )
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported single-ref response for {field_name}: {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for entry in response:
            if not isinstance(entry, str) or not entry:
                raise SemanticChoiceError(
                    f"Non-string ref in {field_name}: {entry!r}"
                )
            out.append(entry)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "kept_refs",
            "object_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response for {field_name}: {type(response).__name__}"
    )


def _decode_choices_by_player(raw: Any) -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    if isinstance(raw, Mapping):
        for seat, refs in raw.items():
            if isinstance(refs, (list, tuple)):
                out[str(seat)] = tuple(str(r) for r in refs)
    return out


def _encode_choices_by_player(choices: Mapping[str, tuple[str, ...]]) -> dict[str, list[str]]:
    return {str(seat): list(refs) for seat, refs in choices.items()}


@dataclass(frozen=True)
class CorporealProjectionChoiceHandler:
    handler_id: str = CORPOREAL_PROJECTION_HANDLER_ID
    operation: str = CORPOREAL_PROJECTION_OP
    capability: str = CORPOREAL_PROJECTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 608.2b", "CR 702.96a", "CR 702.116a")
    capability_dependencies: tuple[str, ...] = (CORPOREAL_PROJECTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        ctx = getattr(item, "context", None) or {}
        overloaded = effect.get("overloaded", ctx.get("overloaded", None))

        controlled = legal_controlled_creatures(host_or_query, controller)
        if not controlled:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_creatures"),
                continuation_effect=FrozenMap({}),
            )

        if overloaded is True:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="overload_already_chosen"),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "controller": controller,
                        "source_ref": source_ref,
                        "overloaded": True,
                    }
                ),
            )

        if overloaded is False:
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{CORPOREAL_PROJECTION_NAME}: Choose target creature "
                        "you control to gain myriad until end of turn."
                    ),
                    choice=ObjectChoice(
                        field_name="target_creature_ref",
                        legal_refs=controlled,
                        zones=("battlefield",),
                        minimum=1,
                        maximum=min(1, len(controlled)),
                        controller_relation="self",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": CORPOREAL_PROJECTION_NAME,
                            "capability": self.capability,
                            "controller": controller,
                            "source_ref": source_ref,
                            "overloaded": False,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "op": CORPOREAL_PROJECTION_TARGET_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "overloaded": False,
                    }
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{CORPOREAL_PROJECTION_NAME}: Cast normally (target creature "
                "you control) or overloaded (each creature you control)?"
            ),
            choice=ScalarChoice(
                field_name="cast_mode",
                legal_values=(
                    CORPOREAL_PROJECTION_MODE_NORMAL,
                    CORPOREAL_PROJECTION_MODE_OVERLOAD,
                ),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CORPOREAL_PROJECTION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "controlled_count": len(controlled),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {**dict(effect), "controller": controller, "source_ref": source_ref}
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        turn_seq = _current_turn_sequence(host_or_query)

        if isinstance(request.choice, ObjectChoice):
            target_ref = _extract_single_ref(response, "target_creature_ref")
            legal = set(legal_controlled_creatures(host_or_query, controller))
            if target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target creature for Corporeal Projection: {target_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    CorporealProjectionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        overloaded=False,
                        target_creature_refs=(target_ref,),
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        mode = _extract_scalar(response, "cast_mode")
        if mode == CORPOREAL_PROJECTION_MODE_OVERLOAD:
            controlled = legal_controlled_creatures(host_or_query, controller)
            return SemanticChoiceCompletion(
                intents=(
                    CorporealProjectionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        overloaded=True,
                        target_creature_refs=controlled,
                        turn_sequence=turn_seq,
                    ),
                ),
            )
        if mode == CORPOREAL_PROJECTION_MODE_NORMAL:
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": CORPOREAL_PROJECTION_TARGET_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "overloaded": False,
                        }
                    ),
                ),
            )
        raise SemanticChoiceError(
            f"Illegal cast_mode for Corporeal Projection: {mode!r}"
        )


@dataclass(frozen=True)
class CorporealProjectionTargetChoiceHandler:
    handler_id: str = CORPOREAL_PROJECTION_TARGET_HANDLER_ID
    operation: str = CORPOREAL_PROJECTION_TARGET_OP
    capability: str = CORPOREAL_PROJECTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 608.2b", "CR 702.116a")
    capability_dependencies: tuple[str, ...] = (CORPOREAL_PROJECTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        controlled = legal_controlled_creatures(host_or_query, controller)
        if not controlled:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{CORPOREAL_PROJECTION_NAME}: Choose target creature "
                "you control to gain myriad until end of turn."
            ),
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=controlled,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(controlled)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": CORPOREAL_PROJECTION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "overloaded": False,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "controller": controller,
                    "source_ref": source_ref,
                    "overloaded": False,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_ref(response, "target_creature_ref")
        legal = set(legal_controlled_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target creature for Corporeal Projection: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                CorporealProjectionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    overloaded=False,
                    target_creature_refs=(target_ref,),
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


@dataclass(frozen=True)
class CovetousElegyChoiceHandler:
    handler_id: str = COVETOUS_ELEGY_HANDLER_ID
    operation: str = COVETOUS_ELEGY_OP
    capability: str = COVETOUS_ELEGY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.4",
        "CR 111.10a",
        "CR 608.2f",
        "CR 701.17a",
    )
    capability_dependencies: tuple[str, ...] = (COVETOUS_ELEGY_CAPABILITY,)

    def _remaining_players(
        self,
        host_or_query: Any,
        controller: str,
        chosen_by_player: Mapping[str, tuple[str, ...]],
    ) -> tuple[str, ...]:
        ordered = _ordered_in_game_players(host_or_query, controller)
        return tuple(seat for seat in ordered if seat not in chosen_by_player)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        chosen_by_player = _decode_choices_by_player(effect.get("choices_by_player"))
        remaining = list(
            self._remaining_players(host_or_query, controller, chosen_by_player)
        )

        # Skip players with zero creatures automatically.
        while remaining:
            seat = remaining[0]
            controlled = legal_controlled_creatures(host_or_query, seat)
            if controlled:
                max_keep = min(COVETOUS_ELEGY_KEEP_MAX, len(controlled))
                request = SemanticChoiceRequest(
                    prompt=(
                        f"{COVETOUS_ELEGY_NAME}: {seat}, choose up to "
                        f"{COVETOUS_ELEGY_KEEP_MAX} creatures you control to keep "
                        "(the rest will be sacrificed)."
                    ),
                    choice=ObjectChoice(
                        field_name="kept_creature_refs",
                        legal_refs=controlled,
                        zones=("battlefield",),
                        minimum=0,
                        maximum=max_keep,
                        controller_relation="self",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": COVETOUS_ELEGY_NAME,
                            "capability": self.capability,
                            "controller": controller,
                            "source_ref": source_ref,
                            "choosing_player": seat,
                            "remaining_players": tuple(remaining),
                            "max_keep": max_keep,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    continuation_effect=FrozenMap(
                        {
                            "op": COVETOUS_ELEGY_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "choosing_player": seat,
                            "choices_by_player": _encode_choices_by_player(
                                chosen_by_player
                            ),
                        }
                    ),
                )
            chosen_by_player[seat] = ()
            remaining.pop(0)

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="no_players_with_creatures"),
            continuation_effect=FrozenMap(
                {
                    "op": COVETOUS_ELEGY_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "choices_by_player": _encode_choices_by_player(chosen_by_player),
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        choosing_player = str(
            effect.get("choosing_player")
            or request.public_context.get("choosing_player")
            or ""
        )
        if not choosing_player:
            raise SemanticChoiceError("Missing choosing_player for Covetous Elegy")

        controlled = set(legal_controlled_creatures(host_or_query, choosing_player))
        raw_kept = _extract_multi_refs(response, "kept_creature_refs")
        if len(raw_kept) > COVETOUS_ELEGY_KEEP_MAX:
            raise SemanticChoiceError(
                f"Too many creatures chosen for Covetous Elegy: {len(raw_kept)} > {COVETOUS_ELEGY_KEEP_MAX}"
            )
        if len(set(raw_kept)) != len(raw_kept):
            raise SemanticChoiceError(
                f"Duplicate creature ref chosen for Covetous Elegy: {raw_kept!r}"
            )
        for ref in raw_kept:
            if ref not in controlled:
                raise SemanticChoiceError(
                    f"Illegal creature chosen by {choosing_player} for Covetous Elegy: {ref!r}"
                )

        chosen_by_player = _decode_choices_by_player(effect.get("choices_by_player"))
        chosen_by_player[choosing_player] = raw_kept

        remaining = list(
            self._remaining_players(host_or_query, controller, chosen_by_player)
        )
        while remaining:
            next_seat = remaining[0]
            if legal_controlled_creatures(host_or_query, next_seat):
                return SemanticChoiceCompletion(
                    prepend_effects=(
                        FrozenMap(
                            {
                                "op": COVETOUS_ELEGY_OP,
                                "controller": controller,
                                "source_ref": source_ref,
                                "choices_by_player": _encode_choices_by_player(
                                    chosen_by_player
                                ),
                            }
                        ),
                    ),
                )
            chosen_by_player[next_seat] = ()
            remaining.pop(0)

        kept_tuple = tuple(
            (seat, tuple(refs)) for seat, refs in chosen_by_player.items()
        )
        return SemanticChoiceCompletion(
            intents=(
                CovetousElegyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    kept_by_player=kept_tuple,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            ),
        )


P2_B6_26_CHOICE_HANDLERS = (
    CorporealProjectionChoiceHandler(),
    CorporealProjectionTargetChoiceHandler(),
    CovetousElegyChoiceHandler(),
)
