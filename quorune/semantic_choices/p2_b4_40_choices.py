"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-160``
(``p2-b4-40``).

1. ``CruelEntertainmentChoiceHandler`` — Prompts controller for two distinct
   target players (``first_player`` and ``second_player``), then emits
   ``CruelEntertainmentIntent``.
2. ``GrabTheReinsChoiceHandler`` — Prompts controller for mode (``steal``,
   ``fling``, or ``both``; forced to ``both`` when entwined), then prompts for
   the mode's targets (steal target creature, damage target, and creature to
   sacrifice at resolution), then emits ``GrabTheReinsIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_40_runtime import (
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
