"""Consolidated P2 Stage B choices module: modal_spells_04_choices.

Bundles: p2_b2_12_choices, p2_b4_40_choices, p2_b7_13_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.modal_spells_death_displaced_runtime import (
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
from ..semantic_runtime.modal_spells_02_runtime import (
    CRUEL_ENTERTAINMENT_CAPABILITY,
    CRUEL_ENTERTAINMENT_HANDLER_ID,
    CRUEL_ENTERTAINMENT_NAME,
    CRUEL_ENTERTAINMENT_OP,
    GRAB_THE_REINS_CAPABILITY,
    GRAB_THE_REINS_HANDLER_ID,
    GRAB_THE_REINS_MODES,
    GRAB_THE_REINS_NAME,
    GRAB_THE_REINS_OP,
    CruelEntertainmentIntent,
    GrabTheReinsIntent,
    controlled_battlefield_creatures,
    legal_any_targets,
    legal_battlefield_creatures,
    legal_players,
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
from ..semantic_runtime.modal_spells_lorehold_meteor_runtime import (
    LOREHOLD_COMMAND_CAPABILITY,
    LOREHOLD_COMMAND_HANDLER_ID,
    LOREHOLD_COMMAND_NAME,
    LOREHOLD_COMMAND_OP,
    LOREHOLD_MODE_DAMAGE_AND_LIFE,
    LOREHOLD_MODE_PAIRS,
    LOREHOLD_MODE_SACRIFICE_DRAW,
    METEOR_SWARM_CAPABILITY,
    METEOR_SWARM_HANDLER_ID,
    METEOR_SWARM_NAME,
    METEOR_SWARM_OP,
    METEOR_SWARM_TOTAL_DAMAGE,
    LoreholdCommandIntent,
    MeteorSwarmIntent,
    legal_meteor_swarm_target_refs,
    normalize_lorehold_modes,
    validate_meteor_swarm_division,
)


# === p2_b2_12_choices ===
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


# === p2_b4_40_choices ===
def _extract_selected_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get(field_name, ())
    else:
        raw = response
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(r) for r in raw if r)
    return ()


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        return str(response.get(field_name) or "")
    return str(response or "")


# ---------------------------------------------------------------------------
# 1. Cruel Entertainment — two distinct target players
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CruelEntertainmentChoiceHandler:
    operation: str = CRUEL_ENTERTAINMENT_OP
    handler_id: str = CRUEL_ENTERTAINMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.mutual_next_turn_player_control"
    rule_references: tuple[str, ...] = ("115.3", "608.2b", "718.1", "718.1a", "718.4")
    capability_dependencies: tuple[str, ...] = (CRUEL_ENTERTAINMENT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_40_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_first_player",
        "_second_player",
        "_stage",
    )

    def _base_effect(self, effect: Mapping[str, Any], context: Any) -> dict[str, Any]:
        return {
            "op": CRUEL_ENTERTAINMENT_OP,
            "p2_b4_40_version": int(effect.get("p2_b4_40_version", 1)),
            "_actor": str(effect.get("_actor") or getattr(context, "actor", "") or ""),
            "_source_ref": str(effect.get("_source_ref") or ""),
            "_stack_ref": str(effect.get("_stack_ref") or ""),
            "_first_player": str(effect.get("_first_player") or ""),
            "_second_player": str(effect.get("_second_player") or ""),
        }

    def prepare(self, context: Any, effect: Mapping[str, Any], query: Any) -> SemanticChoicePreparation:
        base = self._base_effect(effect, context)
        actor = base["_actor"]
        first_player = base["_first_player"]
        second_player = base["_second_player"]
        players = legal_players(query)

        if not first_player:
            if len(players) < 2:
                base["_stage"] = "done"
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="cruel_entertainment_insufficient_players"),
                    continuation_effect=FrozenMap(base),
                )
            base["_stage"] = "choose_first_player"
            request = SemanticChoiceRequest(
                prompt=f"{CRUEL_ENTERTAINMENT_NAME}: Choose the first target player.",
                choice=ScalarChoice(
                    field_name="first_player",
                    legal_values=players,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": CRUEL_ENTERTAINMENT_NAME,
                        "actor": actor,
                        "stage": "choose_first_player",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(base),
            )

        if not second_player:
            other_players = tuple(p for p in players if p != first_player)
            if not other_players:
                base["_stage"] = "done"
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="cruel_entertainment_no_second_player"),
                    continuation_effect=FrozenMap(base),
                )
            base["_stage"] = "choose_second_player"
            request = SemanticChoiceRequest(
                prompt=f"{CRUEL_ENTERTAINMENT_NAME}: Choose another target player.",
                choice=ScalarChoice(
                    field_name="second_player",
                    legal_values=other_players,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": CRUEL_ENTERTAINMENT_NAME,
                        "actor": actor,
                        "stage": "choose_second_player",
                        "first_player": first_player,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(base),
            )

        if first_player == second_player:
            raise SemanticChoiceError(
                "Cruel Entertainment requires two distinct target players."
            )

        base["_stage"] = "ready"
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="cruel_entertainment_ready"),
            continuation_effect=FrozenMap(base),
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        stage = str(effect.get("_stage") or "")
        next_eff = self._base_effect(effect, context)
        players = legal_players(query)

        if stage == "choose_first_player":
            chosen = _extract_scalar(response, "first_player")
            if chosen not in players:
                raise SemanticChoiceError(f"Illegal first player target: {chosen!r}")
            next_eff["_first_player"] = chosen
            next_eff["_stage"] = "choose_second_player"
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_eff),),
            )

        if stage == "choose_second_player":
            first_player = next_eff["_first_player"]
            chosen = _extract_scalar(response, "second_player")
            if chosen not in players or chosen == first_player:
                raise SemanticChoiceError(f"Illegal second player target: {chosen!r}")
            next_eff["_second_player"] = chosen
            return SemanticChoiceCompletion(
                intents=(
                    CruelEntertainmentIntent(
                        actor=next_eff["_actor"],
                        source_ref=next_eff["_source_ref"],
                        stack_ref=next_eff["_stack_ref"],
                        first_player=first_player,
                        second_player=chosen,
                    ),
                ),
            )

        if stage == "ready":
            first_player = next_eff["_first_player"]
            second_player = next_eff["_second_player"]
            if first_player and second_player and first_player != second_player:
                return SemanticChoiceCompletion(
                    intents=(
                        CruelEntertainmentIntent(
                            actor=next_eff["_actor"],
                            source_ref=next_eff["_source_ref"],
                            stack_ref=next_eff["_stack_ref"],
                            first_player=first_player,
                            second_player=second_player,
                        ),
                    ),
                )
            return SemanticChoiceCompletion(intents=())

        if stage == "done":
            return SemanticChoiceCompletion(intents=())

        raise SemanticChoiceError(f"Unknown Cruel Entertainment choice stage: {stage!r}")


# ---------------------------------------------------------------------------
# 2. Grab the Reins — modal instant with Entwine {2}{R}
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GrabTheReinsChoiceHandler:
    operation: str = GRAB_THE_REINS_OP
    handler_id: str = GRAB_THE_REINS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_entwine_threaten_fling"
    rule_references: tuple[str, ...] = ("608.2b", "608.2h", "613.2", "613.6", "700.2", "701.17", "702.42")
    capability_dependencies: tuple[str, ...] = (GRAB_THE_REINS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_40_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_entwined",
        "_mode",
        "_target_creature_ref",
        "_target_creature_chosen",
        "_damage_target",
        "_damage_target_chosen",
        "_sacrifice_creature_ref",
        "_sacrifice_creature_chosen",
        "_stage",
    )

    def _base_effect(self, effect: Mapping[str, Any], context: Any) -> dict[str, Any]:
        entwined = bool(effect.get("_entwined", False))
        mode = str(effect.get("_mode") or ("both" if entwined else ""))
        return {
            "op": GRAB_THE_REINS_OP,
            "p2_b4_40_version": int(effect.get("p2_b4_40_version", 1)),
            "_actor": str(effect.get("_actor") or getattr(context, "actor", "") or ""),
            "_source_ref": str(effect.get("_source_ref") or ""),
            "_stack_ref": str(effect.get("_stack_ref") or ""),
            "_entwined": entwined,
            "_mode": mode,
            "_target_creature_ref": str(effect.get("_target_creature_ref") or ""),
            "_target_creature_chosen": bool(effect.get("_target_creature_chosen", bool(effect.get("_target_creature_ref")))),
            "_damage_target": str(effect.get("_damage_target") or ""),
            "_damage_target_chosen": bool(effect.get("_damage_target_chosen", bool(effect.get("_damage_target")))),
            "_sacrifice_creature_ref": str(effect.get("_sacrifice_creature_ref") or ""),
            "_sacrifice_creature_chosen": bool(effect.get("_sacrifice_creature_chosen", bool(effect.get("_sacrifice_creature_ref")))),
        }

    def prepare(self, context: Any, effect: Mapping[str, Any], query: Any) -> SemanticChoicePreparation:
        base = self._base_effect(effect, context)
        actor = base["_actor"]
        mode = base["_mode"]

        if not mode:
            base["_stage"] = "choose_mode"
            request = SemanticChoiceRequest(
                prompt=f"{GRAB_THE_REINS_NAME}: Choose a mode (or both if Entwine {{2}}{{R}} was paid).",
                choice=ScalarChoice(
                    field_name="mode",
                    legal_values=GRAB_THE_REINS_MODES,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": GRAB_THE_REINS_NAME,
                        "actor": actor,
                        "stage": "choose_mode",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(base),
            )

        if mode not in GRAB_THE_REINS_MODES:
            raise SemanticChoiceError(f"Illegal Grab the Reins mode: {mode!r}")

        if mode in ("steal", "both") and not base["_target_creature_chosen"]:
            creatures = legal_battlefield_creatures(query)
            if not creatures:
                base["_target_creature_chosen"] = True
                base["_target_creature_ref"] = ""
            else:
                base["_stage"] = "choose_steal_target"
                request = SemanticChoiceRequest(
                    prompt=f"{GRAB_THE_REINS_NAME}: Choose target creature to gain control of until end of turn.",
                    choice=ObjectChoice(
                        field_name="target_creature_ref",
                        legal_refs=creatures,
                        zones=("battlefield",),
                        minimum=1,
                        maximum=1,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": GRAB_THE_REINS_NAME,
                            "actor": actor,
                            "stage": "choose_steal_target",
                            "mode": mode,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    auto_continue=None,
                    continuation_effect=FrozenMap(base),
                )

        if mode in ("fling", "both") and not base["_damage_target_chosen"]:
            targets = legal_any_targets(query)
            if not targets:
                base["_damage_target_chosen"] = True
                base["_damage_target"] = ""
            else:
                base["_stage"] = "choose_damage_target"
                request = SemanticChoiceRequest(
                    prompt=f"{GRAB_THE_REINS_NAME}: Choose any target for damage.",
                    choice=ScalarChoice(
                        field_name="damage_target",
                        legal_values=targets,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": GRAB_THE_REINS_NAME,
                            "actor": actor,
                            "stage": "choose_damage_target",
                            "mode": mode,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    auto_continue=None,
                    continuation_effect=FrozenMap(base),
                )

        if mode in ("fling", "both") and not base["_sacrifice_creature_chosen"]:
            extra = base["_target_creature_ref"] if mode == "both" else ""
            sac_candidates = controlled_battlefield_creatures(query, actor, extra_ref=extra)
            if not sac_candidates:
                base["_sacrifice_creature_chosen"] = True
                base["_sacrifice_creature_ref"] = ""
            else:
                base["_stage"] = "choose_sacrifice"
                request = SemanticChoiceRequest(
                    prompt=f"{GRAB_THE_REINS_NAME}: Choose a creature to sacrifice.",
                    choice=ObjectChoice(
                        field_name="sacrifice_creature_ref",
                        legal_refs=sac_candidates,
                        zones=("battlefield",),
                        minimum=1,
                        maximum=1,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": GRAB_THE_REINS_NAME,
                            "actor": actor,
                            "stage": "choose_sacrifice",
                            "mode": mode,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    auto_continue=None,
                    continuation_effect=FrozenMap(base),
                )

        base["_stage"] = "ready"
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="grab_the_reins_ready"),
            continuation_effect=FrozenMap(base),
        )

    def _emit_intent(self, base: Mapping[str, Any]) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(
            intents=(
                GrabTheReinsIntent(
                    actor=str(base["_actor"]),
                    source_ref=str(base["_source_ref"]),
                    stack_ref=str(base["_stack_ref"]),
                    mode=str(base["_mode"]),
                    entwined=bool(base["_entwined"]),
                    target_creature_ref=str(base["_target_creature_ref"]),
                    sacrifice_creature_ref=str(base["_sacrifice_creature_ref"]),
                    damage_target=str(base["_damage_target"]),
                ),
            ),
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        stage = str(effect.get("_stage") or "")
        next_eff = self._base_effect(effect, context)

        if stage == "choose_mode":
            chosen = _extract_scalar(response, "mode")
            if chosen not in GRAB_THE_REINS_MODES:
                raise SemanticChoiceError(f"Illegal Grab the Reins mode: {chosen!r}")
            next_eff["_mode"] = chosen
            if chosen == "both":
                next_eff["_entwined"] = True
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_eff),),
            )

        if stage == "choose_steal_target":
            refs = _extract_selected_refs(response, "target_creature_ref")
            if len(refs) != 1 or refs[0] not in legal_battlefield_creatures(query):
                raise SemanticChoiceError(f"Illegal creature target for Grab the Reins: {response!r}")
            next_eff["_target_creature_ref"] = refs[0]
            next_eff["_target_creature_chosen"] = True
            if next_eff["_mode"] == "steal":
                return self._emit_intent(next_eff)
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_eff),),
            )

        if stage == "choose_damage_target":
            chosen = _extract_scalar(response, "damage_target")
            if chosen not in legal_any_targets(query):
                raise SemanticChoiceError(f"Illegal damage target for Grab the Reins: {chosen!r}")
            next_eff["_damage_target"] = chosen
            next_eff["_damage_target_chosen"] = True
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_eff),),
            )

        if stage == "choose_sacrifice":
            extra = next_eff["_target_creature_ref"] if next_eff["_mode"] == "both" else ""
            legal_sac = controlled_battlefield_creatures(query, next_eff["_actor"], extra_ref=extra)
            refs = _extract_selected_refs(response, "sacrifice_creature_ref")
            if len(refs) != 1 or refs[0] not in legal_sac:
                raise SemanticChoiceError(f"Illegal sacrifice choice for Grab the Reins: {response!r}")
            next_eff["_sacrifice_creature_ref"] = refs[0]
            next_eff["_sacrifice_creature_chosen"] = True
            return self._emit_intent(next_eff)

        if stage == "ready":
            if next_eff["_mode"] in GRAB_THE_REINS_MODES:
                return self._emit_intent(next_eff)
            return SemanticChoiceCompletion(intents=())

        raise SemanticChoiceError(f"Unknown Grab the Reins choice stage: {stage!r}")


P2_B4_40_CHOICE_HANDLERS = (
    CruelEntertainmentChoiceHandler(),
    GrabTheReinsChoiceHandler(),
)


# === p2_b7_13_choices ===
def _extract_modes_from_response(response: Any) -> tuple[str, str]:
    if isinstance(response, Mapping):
        if "modes" in response:
            return normalize_lorehold_modes(response["modes"])
        if "mode_pair" in response:
            return normalize_lorehold_modes(response["mode_pair"])
        if "value" in response:
            return normalize_lorehold_modes(response["value"])
        if "choice" in response:
            return normalize_lorehold_modes(response["choice"])
    return normalize_lorehold_modes(response)


def _build_lorehold_intent(
    controller: str,
    source_ref: str,
    modes: tuple[str, str],
    data: Mapping[str, Any],
) -> LoreholdCommandIntent:
    damage_target_ref = str(data.get("damage_target_ref") or "")
    life_target_seat = str(data.get("life_target_seat") or "")
    sacrifice_ref = str(data.get("sacrifice_ref") or "")
    if LOREHOLD_MODE_DAMAGE_AND_LIFE in modes:
        if not damage_target_ref:
            raise SemanticChoiceError(
                f"{LOREHOLD_COMMAND_NAME} mode '{LOREHOLD_MODE_DAMAGE_AND_LIFE}' requires damage_target_ref"
            )
        if not life_target_seat:
            raise SemanticChoiceError(
                f"{LOREHOLD_COMMAND_NAME} mode '{LOREHOLD_MODE_DAMAGE_AND_LIFE}' requires life_target_seat"
            )
    return LoreholdCommandIntent(
        controller=controller,
        source_ref=source_ref,
        modes=modes,
        damage_target_ref=damage_target_ref,
        life_target_seat=life_target_seat,
        sacrifice_ref=sacrifice_ref,
    )


@dataclass(frozen=True)
class LoreholdCommandChoiceHandler:
    handler_id: str = LOREHOLD_COMMAND_HANDLER_ID
    operation: str = LOREHOLD_COMMAND_OP
    capability: str = LOREHOLD_COMMAND_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 115.1a",
        "CR 119.3",
        "CR 120.3",
        "CR 121.1",
        "CR 611.2a",
        "CR 613.4c",
        "CR 700.2",
        "CR 700.2f",
        "CR 701.17a",
        "CR 702.10",
        "CR 702.12",
    )
    capability_dependencies: tuple[str, ...] = (LOREHOLD_COMMAND_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")

        if "modes" in effect and effect["modes"] is not None:
            try:
                modes = normalize_lorehold_modes(effect["modes"])
            except Exception as exc:
                raise SemanticChoiceError(str(exc)) from exc
            intent = _build_lorehold_intent(controller, source_ref, modes, effect)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="lorehold_command_modes_preselected"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        request = SemanticChoiceRequest(
            prompt=(
                f"{LOREHOLD_COMMAND_NAME}: Choose two distinct modes "
                "(executed in printed order)."
            ),
            choice=ScalarChoice(
                field_name="mode_pair",
                legal_values=LOREHOLD_MODE_PAIRS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LOREHOLD_COMMAND_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode_pairs": list(LOREHOLD_MODE_PAIRS),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        try:
            modes = _extract_modes_from_response(response)
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc

        merged: dict[str, Any] = dict(effect)
        if isinstance(response, Mapping):
            for key in ("damage_target_ref", "life_target_seat", "sacrifice_ref"):
                if key in response:
                    merged[key] = response[key]

        intent = _build_lorehold_intent(controller, source_ref, modes, merged)
        if LOREHOLD_MODE_SACRIFICE_DRAW in modes and not intent.sacrifice_ref:
            # Allowed at resolution if controller has no permanents.
            pass
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


def _extract_meteor_swarm_division(
    x_value: int,
    response: Any,
) -> tuple[tuple[str, int], ...]:
    if isinstance(response, Mapping):
        if "damage_division" in response:
            raw_div = response["damage_division"]
            try:
                return validate_meteor_swarm_division(x_value, raw_div)
            except Exception as exc:
                raise SemanticChoiceError(str(exc)) from exc
        if x_value == 1:
            for key in ("target_refs", "selected_refs", "refs", "values"):
                refs = response.get(key)
                if isinstance(refs, (list, tuple)) and len(refs) == 1:
                    try:
                        return validate_meteor_swarm_division(
                            x_value, {str(refs[0]): METEOR_SWARM_TOTAL_DAMAGE}
                        )
                    except Exception as exc:
                        raise SemanticChoiceError(str(exc)) from exc
    if x_value == 1 and isinstance(response, str):
        try:
            return validate_meteor_swarm_division(
                x_value, {response: METEOR_SWARM_TOTAL_DAMAGE}
            )
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc
    if x_value == 1 and isinstance(response, (list, tuple)) and len(response) == 1:
        try:
            return validate_meteor_swarm_division(
                x_value, {str(response[0]): METEOR_SWARM_TOTAL_DAMAGE}
            )
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc
    raise SemanticChoiceError(
        f"{METEOR_SWARM_NAME} requires valid damage_division summing to "
        f"{METEOR_SWARM_TOTAL_DAMAGE} across {x_value} distinct targets, got {response!r}"
    )


@dataclass(frozen=True)
class MeteorSwarmChoiceHandler:
    handler_id: str = METEOR_SWARM_HANDLER_ID
    operation: str = METEOR_SWARM_OP
    capability: str = METEOR_SWARM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 115.1a",
        "CR 120.3",
        "CR 601.2d",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (METEOR_SWARM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = effect.get("x_value", 0)
        if type(x_value) is not int or x_value < 0 or x_value > METEOR_SWARM_TOTAL_DAMAGE:
            raise SemanticChoiceError(
                f"{METEOR_SWARM_NAME} x_value must be an integer in 0..{METEOR_SWARM_TOTAL_DAMAGE}, got {x_value!r}"
            )

        if x_value == 0:
            intent = MeteorSwarmIntent(
                controller=controller,
                source_ref=source_ref,
                x_value=0,
                damage_division=(),
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="meteor_swarm_x_zero"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        if "damage_division" in effect and effect["damage_division"] is not None:
            try:
                division = validate_meteor_swarm_division(
                    x_value, effect["damage_division"]
                )
            except Exception as exc:
                raise SemanticChoiceError(str(exc)) from exc
            intent = MeteorSwarmIntent(
                controller=controller,
                source_ref=source_ref,
                x_value=x_value,
                damage_division=division,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="meteor_swarm_division_preselected"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        legal_refs = legal_meteor_swarm_target_refs(host_or_query)
        if len(legal_refs) < x_value:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="meteor_swarm_insufficient_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["x_value"] = x_value
        request = SemanticChoiceRequest(
            prompt=(
                f"{METEOR_SWARM_NAME}: Choose {x_value} target creature(s) and/or "
                f"planeswalker(s) and divide {METEOR_SWARM_TOTAL_DAMAGE} damage among them "
                "(at least 1 damage each)."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=x_value,
                maximum=min(x_value, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": METEOR_SWARM_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                    "total_damage": METEOR_SWARM_TOTAL_DAMAGE,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = int(effect.get("x_value", 0) or 0)
        division = _extract_meteor_swarm_division(x_value, response)
        legal_set = set(legal_meteor_swarm_target_refs(host_or_query))
        for ref, _ in division:
            if ref not in legal_set:
                raise SemanticChoiceError(
                    f"{METEOR_SWARM_NAME} target {ref!r} is not a legal creature or planeswalker"
                )
        intent = MeteorSwarmIntent(
            controller=controller,
            source_ref=source_ref,
            x_value=x_value,
            damage_division=division,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B7_13_CHOICE_HANDLERS: tuple[Any, ...] = (
    LoreholdCommandChoiceHandler(),
    MeteorSwarmChoiceHandler(),
)


__all__ = [
    "DoomsdayConfluenceChoiceHandler",
]
