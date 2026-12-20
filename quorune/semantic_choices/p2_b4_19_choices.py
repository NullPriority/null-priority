"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-139``
(``p2-b4-19``).

1. ``WildEndeavorChoiceHandler`` — Rolls two deterministic d4 via
   ``plan_fixed_die_roll``, prompts controller to choose one result for
   3/3 green Beast creature tokens and uses the other result to search the
   library for up to that many basic land cards onto the battlefield tapped,
   then shuffles.
2. ``GeometricNexusChargeTriggerChoiceHandler`` — Auto-continues with
   ``GeometricNexusChargeTriggerIntent`` to put charge counters equal to the
   cast instant/sorcery spell's mana value on Geometric Nexus.
3. ``GeometricNexusFractalChoiceHandler`` — Auto-continues with
   ``GeometricNexusFractalIntent`` to create a 0/0 green and blue Fractal
   creature token and put X +1/+1 counters on it, where X is the number of
   charge counters removed as part of the activation cost.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_19_runtime import (
    GEOMETRIC_NEXUS_CHARGE_CAPABILITY,
    GEOMETRIC_NEXUS_CHARGE_HANDLER_ID,
    GEOMETRIC_NEXUS_CHARGE_OP,
    GEOMETRIC_NEXUS_FRACTAL_CAPABILITY,
    GEOMETRIC_NEXUS_FRACTAL_HANDLER_ID,
    GEOMETRIC_NEXUS_FRACTAL_OP,
    WILD_ENDEAVOR_CAPABILITY,
    WILD_ENDEAVOR_HANDLER_ID,
    WILD_ENDEAVOR_NAME,
    WILD_ENDEAVOR_OP,
    GeometricNexusChargeTriggerIntent,
    GeometricNexusFractalIntent,
    WildEndeavorIntent,
    legal_basic_land_library_refs,
    roll_wild_endeavor_two_d4,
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


def _extract_selected_refs(response: Any, field_name: str = "selected_land_refs") -> tuple[str, ...]:
    if isinstance(response, Mapping):
        for key in (field_name, "land_refs", "selected_refs", "refs"):
            if key in response:
                raw = response[key]
                break
        else:
            raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,) if response else ()
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported land choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


def _resolve_die_results(effect: Mapping[str, Any], context: Any, actor: str, source_ref: str) -> tuple[int, int]:
    raw = effect.get("_die_results")
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        r0, r1 = int(raw[0]), int(raw[1])
        if 1 <= r0 <= 4 and 1 <= r1 <= 4:
            return (r0, r1)
    return roll_wild_endeavor_two_d4(context, seat=actor, source_ref=source_ref)


# ---------------------------------------------------------------------------
# 1. Wild Endeavor
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WildEndeavorChoiceHandler:
    operation: str = WILD_ENDEAVOR_OP
    handler_id: str = WILD_ENDEAVOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d4_beasts_and_basic_lands"
    rule_references: tuple[str, ...] = ("111.1", "701.19", "701.20", "706.2")
    capability_dependencies: tuple[str, ...] = (WILD_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_19_version",
        "_actor",
        "_source_ref",
        "_die_results",
        "_chosen_index",
    )
    private_data: tuple[str, ...] = ("zones.library",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "die_results",
        "stage",
        "beast_count",
        "land_limit",
        "candidate_land_refs",
    )
    mutation_path: tuple[str, ...] = (
        "annotations",
        "zones.battlefield",
        "zones.library",
    )
    replay_fixture: str = "wild-endeavor-two-d4"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_139",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Wild Endeavor")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Wild Endeavor requires an actor")

        r0, r1 = _resolve_die_results(effect, context, actor, source_ref)
        chosen_index = effect.get("_chosen_index")

        if chosen_index is None:
            # Stage 1: choose which d4 result creates Beast tokens.
            # If both dice rolled the same value, auto-continue to land selection.
            if r0 == r1:
                continuation = dict(effect)
                continuation["_die_results"] = (r0, r1)
                continuation["_chosen_index"] = 0
                return self._prepare_land_stage(continuation, context, actor, source_ref, (r0, r1), 0)

            continuation = dict(effect)
            continuation["_die_results"] = (r0, r1)
            options = (
                f"0:{r0} Beast(s), search up to {r1} basic land(s)",
                f"1:{r1} Beast(s), search up to {r0} basic land(s)",
            )
            request = SemanticChoiceRequest(
                prompt="Choose one d4 result for Beast tokens (the other is for basic lands).",
                choice=ScalarChoice(
                    field_name="chosen_index",
                    legal_values=(0, 1),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": WILD_ENDEAVOR_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "die_results": (r0, r1),
                        "stage": "choose_die_result",
                        "options": options,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
            )

        idx = int(chosen_index)
        if idx not in (0, 1):
            raise SemanticChoiceError(f"Invalid Wild Endeavor chosen_index: {idx}")
        continuation = dict(effect)
        continuation["_die_results"] = (r0, r1)
        continuation["_chosen_index"] = idx
        return self._prepare_land_stage(continuation, context, actor, source_ref, (r0, r1), idx)

    def _prepare_land_stage(
        self,
        continuation: dict[str, Any],
        context: Any,
        actor: str,
        source_ref: str,
        die_results: tuple[int, int],
        chosen_index: int,
    ) -> SemanticChoicePreparation:
        land_limit = die_results[1 - chosen_index]
        candidates = legal_basic_land_library_refs(context, actor)
        if not candidates or land_limit <= 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(continuation),
                auto_continue=AutoContinue(reason="no_basic_lands_to_find"),
            )
        maximum = min(land_limit, len(candidates))
        request = SemanticChoiceRequest(
            prompt=f"Search your library for up to {land_limit} basic land card(s) to put onto the battlefield tapped.",
            choice=ObjectChoice(
                field_name="selected_land_refs",
                legal_refs=candidates,
                zones=("library",),
                minimum=0,
                maximum=maximum,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WILD_ENDEAVOR_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "die_results": die_results,
                    "stage": "choose_basic_lands",
                    "beast_count": die_results[chosen_index],
                    "land_limit": land_limit,
                    "candidate_land_refs": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Wild Endeavor")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        r0, r1 = _resolve_die_results(effect, context, actor, source_ref)
        chosen_index = effect.get("_chosen_index")

        if chosen_index is None:
            # Completing stage 1: parse chosen_index.
            idx = _parse_chosen_index(response)
            next_effect = dict(effect)
            next_effect["_die_results"] = (r0, r1)
            next_effect["_chosen_index"] = idx
            next_effect["_actor"] = actor
            next_effect["_source_ref"] = source_ref
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_effect),),
            )

        idx = int(chosen_index)
        if idx not in (0, 1):
            raise SemanticChoiceError(f"Invalid Wild Endeavor chosen_index: {idx}")
        land_limit = (r0, r1)[1 - idx]
        candidates = set(legal_basic_land_library_refs(context, actor))
        selected = _extract_selected_refs(response, "selected_land_refs")
        if len(selected) > land_limit:
            raise SemanticChoiceError(
                f"Wild Endeavor allows at most {land_limit} basic land(s); got {len(selected)}"
            )
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError("Wild Endeavor land selections must be unique")
        for ref in selected:
            if ref not in candidates:
                raise SemanticChoiceError(
                    f"Wild Endeavor selected ref is not a legal basic land in library: {ref}"
                )
        return SemanticChoiceCompletion(
            intents=(
                WildEndeavorIntent(
                    actor=actor,
                    source_ref=source_ref,
                    die_results=(r0, r1),
                    chosen_index=idx,
                    selected_land_refs=selected,
                ),
            ),
        )


def _parse_chosen_index(response: Any) -> int:
    raw: Any = response
    if isinstance(response, Mapping):
        for key in ("chosen_index", "option", "choice", "index", "selected"):
            if key in response:
                raw = response[key]
                break
    if isinstance(raw, bool):
        raise SemanticChoiceError("chosen_index must be 0 or 1")
    if isinstance(raw, int):
        if raw in (0, 1):
            return raw
        raise SemanticChoiceError(f"chosen_index must be 0 or 1; got {raw}")
    if isinstance(raw, str):
        text = raw.strip()
        if text.startswith("0"):
            return 0
        if text.startswith("1"):
            return 1
    raise SemanticChoiceError(f"Invalid chosen_index response: {response!r}")


# ---------------------------------------------------------------------------
# 2. Geometric Nexus — charge counters trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GeometricNexusChargeTriggerChoiceHandler:
    operation: str = GEOMETRIC_NEXUS_CHARGE_OP
    handler_id: str = GEOMETRIC_NEXUS_CHARGE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.cast_instant_sorcery_charge_counters"
    rule_references: tuple[str, ...] = ("122.1", "202.3", "603.2")
    capability_dependencies: tuple[str, ...] = (GEOMETRIC_NEXUS_CHARGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_19_version",
        "_actor",
        "_source_ref",
        "_spell_ref",
        "_mana_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("source_ref", "spell_ref", "mana_value")
    mutation_path: tuple[str, ...] = ("cards.counters",)
    replay_fixture: str = "geometric-nexus-charge-trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_139",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Geometric Nexus")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            auto_continue=AutoContinue(reason="geometric_nexus_charge_counters"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Geometric Nexus")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        spell_ref = str(effect.get("_spell_ref") or "")
        mana_value = max(0, int(effect.get("_mana_value") or 0))
        return SemanticChoiceCompletion(
            intents=(
                GeometricNexusChargeTriggerIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mana_value=mana_value,
                    spell_ref=spell_ref,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Geometric Nexus — Fractal token activation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GeometricNexusFractalChoiceHandler:
    operation: str = GEOMETRIC_NEXUS_FRACTAL_OP
    handler_id: str = GEOMETRIC_NEXUS_FRACTAL_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.remove_all_charge_create_fractal"
    rule_references: tuple[str, ...] = ("111.1", "122.1", "602.2", "608.2")
    capability_dependencies: tuple[str, ...] = (GEOMETRIC_NEXUS_FRACTAL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_19_version",
        "_actor",
        "_source_ref",
        "_removed_charge_counters",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "source_ref",
        "removed_charge_counters",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield", "cards.counters")
    replay_fixture: str = "geometric-nexus-fractal-activation"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_139",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Geometric Nexus")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            auto_continue=AutoContinue(reason="geometric_nexus_fractal_token"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_19_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_19_version for Geometric Nexus")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        removed = max(0, int(effect.get("_removed_charge_counters") or 0))
        return SemanticChoiceCompletion(
            intents=(
                GeometricNexusFractalIntent(
                    actor=actor,
                    source_ref=source_ref,
                    removed_charge_counters=removed,
                ),
            ),
        )


P2_B4_19_CHOICE_HANDLERS = (
    WildEndeavorChoiceHandler(),
    GeometricNexusChargeTriggerChoiceHandler(),
    GeometricNexusFractalChoiceHandler(),
)

__all__ = [
    "GeometricNexusChargeTriggerChoiceHandler",
    "GeometricNexusFractalChoiceHandler",
    "P2_B4_19_CHOICE_HANDLERS",
    "WildEndeavorChoiceHandler",
]
