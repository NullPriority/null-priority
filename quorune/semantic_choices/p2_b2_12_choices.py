"""Stage B semantic choice handler for Doomsday Confluence (``p2-b2-12``).

Resolves chosen modes strictly in written order (Scryfall 2023-10-13):
1. ``sacrifice_nonartifact_creature`` — each active player in APNAP order chooses
   one nonartifact creature they control and sacrifices it.
2. ``create_dalek_token`` — controller creates a 3/3 black Dalek artifact creature
   token with menace.
3. ``each_opponent_discards`` — each opponent in APNAP order privately chooses one
   card from their hand and discards it.

Repeated modes execute sequentially without any priority window between modes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_12_runtime import (
    DOOMSDAY_CONFLUENCE_HANDLER_ID,
    DOOMSDAY_CONFLUENCE_OP,
    DOOMSDAY_CONFLUENCE_RUNTIME_DEPS,
    DoomsdayConfluenceStepIntent,
    MODE_CREATE_DALEK,
    MODE_DISCARD,
    MODE_SACRIFICE,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_nonartifact_creatures(
    query: Any,
    seat: str,
    *,
    excluded_refs: set[str],
) -> dict[str, str]:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or row.controller != seat or row.ref in excluded_refs:
            continue
        types = {str(t).casefold() for t in row.types}
        if "creature" in types and "artifact" not in types:
            rows[row.ref] = row.logical_object_id
    return rows


def _eligible_hand_cards(
    query: Any,
    seat: str,
    *,
    excluded_refs: set[str],
) -> dict[str, str]:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("hand",), owner=seat):
        if row.ref in excluded_refs:
            continue
        rows[row.ref] = row.logical_object_id
    return rows


def _auto_intent_from_entry(
    entry: Mapping[str, Any],
    *,
    stack_ref: str,
    reason: str,
) -> DoomsdayConfluenceStepIntent:
    step_kind = str(entry["step_kind"])
    seat = str(entry["seat"])
    if step_kind == MODE_CREATE_DALEK:
        return DoomsdayConfluenceStepIntent(
            actor=seat,
            stack_ref=stack_ref,
            step_kind=MODE_CREATE_DALEK,
            seat=seat,
            card_ref=None,
            expected_logical_object_id=None,
            reason=reason,
        )
    return DoomsdayConfluenceStepIntent(
        actor=seat,
        stack_ref=stack_ref,
        step_kind=step_kind,
        seat=seat,
        card_ref=str(entry["card_ref"]),
        expected_logical_object_id=str(entry["logical_object_id"]),
        reason=reason,
    )


def _next_confluence_step(
    *,
    effect: Mapping[str, Any],
    remaining_steps: list[list[str]],
    query: Any,
    stack_ref: str,
    controller: str,
    reason: str,
) -> SemanticChoicePreparation:
    pending_auto: list[dict[str, str]] = [
        dict(entry) for entry in (effect.get("_pending_auto_steps") or ())
    ]
    excluded_refs: set[str] = {
        str(entry["card_ref"])
        for entry in pending_auto
        if "card_ref" in entry and entry["card_ref"]
    }

    idx = 0
    while idx < len(remaining_steps):
        step_kind, seat = remaining_steps[idx]
        idx += 1
        if seat not in query.active_seats:
            continue
        if step_kind == MODE_CREATE_DALEK:
            pending_auto.append({"step_kind": MODE_CREATE_DALEK, "seat": controller})
            continue
        if step_kind == MODE_SACRIFICE:
            eligible = _eligible_nonartifact_creatures(query, seat, excluded_refs=excluded_refs)
            if not eligible:
                continue
            if len(eligible) == 1:
                ref = next(iter(eligible))
                excluded_refs.add(ref)
                pending_auto.append({
                    "step_kind": MODE_SACRIFICE,
                    "seat": seat,
                    "card_ref": ref,
                    "logical_object_id": eligible[ref],
                })
                continue
            legal_refs = tuple(sorted(eligible))
            cont = FrozenMap({
                **dict(effect),
                "player": seat,
                "_controller": controller,
                "_current_step": (MODE_SACRIFICE, seat),
                "_remaining_steps": remaining_steps[idx:],
                "_pending_auto_steps": pending_auto,
                "_current_candidates": FrozenMap(eligible),
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="Sacrifice a nonartifact creature of your choice.",
                    choice=ObjectChoice(
                        "cards",
                        legal_refs,
                        ("battlefield",),
                        minimum=1,
                        maximum=1,
                        optional=False,
                        visibility="public",
                        controller_relation="actor",
                    ),
                    public_context=FrozenMap({"mode": MODE_SACRIFICE}),
                ),
                continuation_effect=cont,
            )
        if step_kind == MODE_DISCARD:
            if seat != effect.get("player"):
                # Hand contents are private to ``seat``: flush prior auto-steps
                # (e.g., Dalek creation) and switch actor to ``seat`` before querying.
                auto_intents = tuple(
                    _auto_intent_from_entry(entry, stack_ref=stack_ref, reason=reason)
                    for entry in pending_auto
                )
                next_eff = FrozenMap({
                    "op": DOOMSDAY_CONFLUENCE_OP,
                    "p2_b2_12_version": 1,
                    "player": seat,
                    "_controller": controller,
                    "stack_ref": stack_ref,
                    "cast_x": effect.get("cast_x", 0),
                    "ordered_modes": effect.get("ordered_modes", ()),
                    "_remaining_steps": remaining_steps[idx - 1:],
                    "_pending_auto_steps": (),
                })
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=next_eff,
                    preparation_intents=auto_intents,
                    auto_continue=AutoContinue(
                        reason=f"Advance Doomsday Confluence discard to {seat}.",
                        prepend_effects=(next_eff,),
                    ),
                )
            eligible = _eligible_hand_cards(query, seat, excluded_refs=excluded_refs)
            if not eligible:
                continue
            if len(eligible) == 1:
                ref = next(iter(eligible))
                excluded_refs.add(ref)
                pending_auto.append({
                    "step_kind": MODE_DISCARD,
                    "seat": seat,
                    "card_ref": ref,
                    "logical_object_id": eligible[ref],
                })
                continue
            legal_refs = tuple(sorted(eligible))
            cont = FrozenMap({
                **dict(effect),
                "player": seat,
                "_controller": controller,
                "_current_step": (MODE_DISCARD, seat),
                "_remaining_steps": remaining_steps[idx:],
                "_pending_auto_steps": pending_auto,
                "_current_candidates": FrozenMap(eligible),
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="Discard a card.",
                    choice=ObjectChoice(
                        "cards",
                        legal_refs,
                        ("hand",),
                        minimum=1,
                        maximum=1,
                        optional=False,
                        visibility="actor_private",
                        owner_relation="actor",
                    ),
                    public_context=FrozenMap({"mode": MODE_DISCARD}),
                ),
                continuation_effect=cont,
            )

    intents = tuple(
        _auto_intent_from_entry(entry, stack_ref=stack_ref, reason=reason)
        for entry in pending_auto
    )
    return SemanticChoicePreparation(
        request=None,
        continuation_effect=FrozenMap(dict(effect)),
        preparation_intents=intents,
        auto_continue=AutoContinue(reason="Finish resolving Doomsday Confluence."),
    )


@dataclass(frozen=True, slots=True)
class DoomsdayConfluenceChoiceHandler:
    operation: str = DOOMSDAY_CONFLUENCE_OP
    handler_id: str = DOOMSDAY_CONFLUENCE_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("107.3", "111.1", "700.2", "701.8", "701.17")
    capability_dependencies: tuple[str, ...] = DOOMSDAY_CONFLUENCE_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_12_version",
        "player",
        "_controller",
        "stack_ref",
        "cast_x",
        "ordered_modes",
        "_current_step",
        "_remaining_steps",
        "_pending_auto_steps",
        "_current_candidates",
    )
    private_data: tuple[str, ...] = ("hand card choices for opponent discard steps",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "mode",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("DoomsdayConfluenceStepIntent",)
    replay_fixture: str = "doomsday-confluence"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_27",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("player")
        controller = effect.get("_controller") or context.stack_controller or actor
        stack_ref = effect.get("stack_ref") or (context.source.stack_ref if context.source else None)
        if (
            type(actor) is not str
            or actor not in context.query.active_seats
            or type(controller) is not str
            or not controller
            or type(stack_ref) is not str
            or not stack_ref
        ):
            raise SemanticChoiceError("Doomsday Confluence effect is malformed")
        raw_steps = effect.get("_remaining_steps") or ()
        remaining_steps = [[str(s[0]), str(s[1])] for s in raw_steps]
        return _next_confluence_step(
            effect=effect,
            remaining_steps=remaining_steps,
            query=context.query,
            stack_ref=stack_ref,
            controller=controller,
            reason=context.stack_label,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        controller = eff.get("_controller")
        stack_ref = eff.get("stack_ref")
        current = eff.get("_current_step")
        candidates = eff.get("_current_candidates")
        if (
            type(controller) is not str
            or not controller
            or type(stack_ref) is not str
            or not stack_ref
            or not isinstance(current, (list, tuple))
            or len(current) != 2
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Doomsday Confluence continuation is invalid")
        step_kind, seat = str(current[0]), str(current[1])
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError(f"Choose exactly one card for {step_kind}")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal choice for {step_kind}")
        expected_logical = candidates[ref]
        if step_kind == MODE_SACRIFICE:
            row = query.object(ref, zones=("battlefield",))
            if row is None or row.phased_out or row.controller != seat or row.logical_object_id != expected_logical:
                raise SemanticChoiceError("Selected nonartifact creature is no longer legal")
            types = {str(t).casefold() for t in row.types}
            if "creature" not in types or "artifact" in types:
                raise SemanticChoiceError("Selected permanent must be a nonartifact creature")
        elif step_kind == MODE_DISCARD:
            row = query.object(ref, zones=("hand",))
            if row is None or row.owner != seat or row.logical_object_id != expected_logical:
                raise SemanticChoiceError("Selected card is no longer in hand")
        else:
            raise SemanticChoiceError(f"Unsupported choice step {step_kind!r}")

        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else "Doomsday Confluence"
        )
        intents: list[DoomsdayConfluenceStepIntent] = [
            _auto_intent_from_entry(entry, stack_ref=stack_ref, reason=reason)
            for entry in (eff.get("_pending_auto_steps") or ())
        ]
        intents.append(
            DoomsdayConfluenceStepIntent(
                actor=seat,
                stack_ref=stack_ref,
                step_kind=step_kind,
                seat=seat,
                card_ref=ref,
                expected_logical_object_id=expected_logical,
                reason=reason,
            )
        )
        remaining_steps = [[str(s[0]), str(s[1])] for s in (eff.get("_remaining_steps") or ())]
        if not remaining_steps:
            return SemanticChoiceCompletion(intents=tuple(intents))
        next_player = remaining_steps[0][1]
        next_eff = FrozenMap({
            "op": DOOMSDAY_CONFLUENCE_OP,
            "p2_b2_12_version": 1,
            "player": next_player,
            "_controller": controller,
            "stack_ref": stack_ref,
            "cast_x": eff.get("cast_x", 0),
            "ordered_modes": eff.get("ordered_modes", ()),
            "_remaining_steps": remaining_steps,
            "_pending_auto_steps": (),
        })
        return SemanticChoiceCompletion(intents=tuple(intents), prepend_effects=(next_eff,))


__all__ = [
    "DoomsdayConfluenceChoiceHandler",
]
