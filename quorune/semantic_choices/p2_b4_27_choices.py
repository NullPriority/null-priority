"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-147``
(``p2-b4-27``).

1. ``CuriousHerdChoiceHandler`` — Prompts controller via ``PlayerChoice`` to
   choose a target opponent (or auto-continues if preset or no legal opponent),
   then creates X 3/3 green Beast tokens equal to that opponent's artifacts.
2. ``DecoyGambitChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   choose up to one target creature per opponent (or auto-continues if preset or
   no legal opponent creatures exist), then resolves bounce-unless-draw in APNAP
   order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_27_runtime import (
    CURIOUS_HERD_CAPABILITY,
    CURIOUS_HERD_HANDLER_ID,
    CURIOUS_HERD_NAME,
    CURIOUS_HERD_OP,
    DECOY_GAMBIT_CAPABILITY,
    DECOY_GAMBIT_HANDLER_ID,
    DECOY_GAMBIT_NAME,
    DECOY_GAMBIT_OP,
    CuriousHerdIntent,
    DecoyGambitIntent,
    _card_controller,
    legal_opponent_creatures,
    legal_opponents,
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
        if field_name in response:
            raw = response[field_name]
        elif "selected_refs" in response:
            raw = response["selected_refs"]
        elif "target_refs" in response:
            raw = response["target_refs"]
        elif "refs" in response:
            raw = response["refs"]
        elif "target_ref" in response:
            raw = (response["target_ref"],)
        elif "object_ref" in response:
            raw = (response["object_ref"],)
        elif "selected_ref" in response:
            raw = (response["selected_ref"],)
        else:
            raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,)
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


def _extract_selected_player(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        for key in (field_name, "target_opponent", "player", "seat", "selected_player"):
            val = response.get(key)
            if isinstance(val, str) and val:
                return val
        return ""
    if isinstance(response, str):
        return response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported player choice response: {type(response).__name__}")


def _normalize_draw_choices(raw: Any) -> tuple[tuple[str, bool], ...]:
    if not raw:
        return ()
    if isinstance(raw, Mapping):
        return tuple(sorted((str(k), bool(v)) for k, v in raw.items()))
    if isinstance(raw, (list, tuple)):
        pairs: list[tuple[str, bool]] = []
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                pairs.append((str(item[0]), bool(item[1])))
        return tuple(sorted(pairs))
    return ()


# ---------------------------------------------------------------------------
# 1. Curious Herd
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CuriousHerdChoiceHandler:
    operation: str = CURIOUS_HERD_OP
    handler_id: str = CURIOUS_HERD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.target_opponent_artifact_count_beast_tokens"
    rule_references: tuple[str, ...] = ("111.1", "115.1a", "608.2h")
    capability_dependencies: tuple[str, ...] = (CURIOUS_HERD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_27_version",
        "_actor",
        "_source_ref",
        "target_opponent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_opponents",
    )
    mutation_path: tuple[str, ...] = ("players.zones.battlefield", "players.stats")
    replay_fixture: str = "curious_herd_artifact_beast_tokens"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_147",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_27_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_27_version for Curious Herd"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        opponents = legal_opponents(context, actor)

        preset = str(effect.get("target_opponent") or "")
        if preset:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CURIOUS_HERD_OP,
                        "p2_b4_27_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": preset,
                    }
                ),
                preparation_intents=(
                    CuriousHerdIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_opponent=preset,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{CURIOUS_HERD_NAME}: target opponent pre-selected",
                    prepend_effects=(),
                ),
            )

        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CURIOUS_HERD_OP,
                        "p2_b4_27_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": "",
                    }
                ),
                preparation_intents=(
                    CuriousHerdIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_opponent="",
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{CURIOUS_HERD_NAME}: no legal opponents",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="target_opponent",
            legal_values=opponents,
            nonempty=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target opponent for {CURIOUS_HERD_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": CURIOUS_HERD_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_opponents": opponents,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CURIOUS_HERD_OP,
                    "p2_b4_27_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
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
        if effect.get("p2_b4_27_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_27_version for Curious Herd"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        selected = _extract_selected_player(response, "target_opponent")
        opponents = set(legal_opponents(context, actor))
        valid_target = selected if selected in opponents else ""
        return SemanticChoiceCompletion(
            intents=(
                CuriousHerdIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_opponent=valid_target,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Decoy Gambit
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DecoyGambitChoiceHandler:
    operation: str = DECOY_GAMBIT_OP
    handler_id: str = DECOY_GAMBIT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.per_opponent_bounce_unless_draw"
    rule_references: tuple[str, ...] = (
        "101.4",
        "115.1a",
        "118.12",
        "121.1",
        "701.17",
    )
    capability_dependencies: tuple[str, ...] = (DECOY_GAMBIT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_27_version",
        "_actor",
        "_source_ref",
        "target_refs",
        "controller_draw_choices",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.library",
        "players.stats",
    )
    replay_fixture: str = "decoy_gambit_per_opponent_bounce_unless_draw"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_147",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_27_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_27_version for Decoy Gambit"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        draw_choices = _normalize_draw_choices(effect.get("controller_draw_choices"))

        if "target_refs" in effect and effect.get("target_refs") is not None:
            preset_refs = tuple(
                str(r) for r in (effect.get("target_refs") or ()) if r
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DECOY_GAMBIT_OP,
                        "p2_b4_27_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": preset_refs,
                        "controller_draw_choices": FrozenMap(dict(draw_choices)),
                    }
                ),
                preparation_intents=(
                    DecoyGambitIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_refs=preset_refs,
                        controller_draw_choices=draw_choices,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{DECOY_GAMBIT_NAME}: targets pre-selected",
                    prepend_effects=(),
                ),
            )

        candidates = legal_opponent_creatures(context, actor)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DECOY_GAMBIT_OP,
                        "p2_b4_27_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": (),
                        "controller_draw_choices": FrozenMap(dict(draw_choices)),
                    }
                ),
                preparation_intents=(
                    DecoyGambitIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_refs=(),
                        controller_draw_choices=draw_choices,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{DECOY_GAMBIT_NAME}: no legal opponent creatures",
                    prepend_effects=(),
                ),
            )

        opponents_with_creatures = {_card_controller(c) for c in candidates}
        choice = ObjectChoice(
            field_name="target_refs",
            legal_refs=candidate_refs,
            zones=("battlefield",),
            minimum=0,
            maximum=len(opponents_with_creatures),
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose up to one target creature per opponent for {DECOY_GAMBIT_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": DECOY_GAMBIT_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DECOY_GAMBIT_OP,
                    "p2_b4_27_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "controller_draw_choices": FrozenMap(dict(draw_choices)),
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
        if effect.get("p2_b4_27_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_27_version for Decoy Gambit"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        draw_choices = _normalize_draw_choices(effect.get("controller_draw_choices"))
        if isinstance(response, Mapping) and "controller_draw_choices" in response:
            draw_choices = _normalize_draw_choices(response.get("controller_draw_choices"))

        selected = _extract_selected_refs(response, "target_refs")
        candidates = {str(c.ref): c for c in legal_opponent_creatures(context, actor)}
        valid_unique: list[str] = []
        seen_opponents: set[str] = set()
        seen_refs: set[str] = set()
        for ref in selected:
            if ref in seen_refs or ref not in candidates:
                continue
            ctrl = _card_controller(candidates[ref])
            if ctrl in seen_opponents:
                continue
            seen_refs.add(ref)
            seen_opponents.add(ctrl)
            valid_unique.append(ref)

        return SemanticChoiceCompletion(
            intents=(
                DecoyGambitIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_refs=tuple(valid_unique),
                    controller_draw_choices=draw_choices,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_27_CHOICE_HANDLERS = (
    CuriousHerdChoiceHandler(),
    DecoyGambitChoiceHandler(),
)
