"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-227``
(``p2-b5-47``).

1. ``TurtleDuckChoiceHandler`` — Auto-continues with ``TurtleDuckIntent`` to
   set base power 4 and grant trample until end of turn.
2. ``DesperatePleaAdditionalCostChoiceHandler`` — Mandatory additional cost
   choice to sacrifice a creature you control.
3. ``DesperatePleaChoiceHandler`` — Modal choice (``reanimate``, ``destroy``,
   or ``both``) with target validation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_47_runtime import (
    DESPERATE_PLEA_ADDITIONAL_COST_CAPABILITY,
    DESPERATE_PLEA_ADDITIONAL_COST_HANDLER_ID,
    DESPERATE_PLEA_ADDITIONAL_COST_OP,
    DESPERATE_PLEA_CAPABILITY,
    DESPERATE_PLEA_HANDLER_ID,
    DESPERATE_PLEA_NAME,
    DESPERATE_PLEA_OP,
    DP_MODE_BOTH,
    DP_MODE_DESTROY,
    DP_MODE_REANIMATE,
    TURTLE_DUCK_BASE_POWER,
    TURTLE_DUCK_CAPABILITY,
    TURTLE_DUCK_HANDLER_ID,
    TURTLE_DUCK_KEYWORD,
    TURTLE_DUCK_NAME,
    TURTLE_DUCK_OP,
    DesperatePleaAdditionalCostIntent,
    DesperatePleaIntent,
    TurtleDuckIntent,
    _current_turn_sequence,
    desperate_plea_sacrifice_record,
    legal_battlefield_creatures,
    legal_controlled_creatures,
    legal_desperate_plea_modes,
    legal_graveyard_creature_refs,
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


# ---------------------------------------------------------------------------
# 1. Turtle-Duck (activated ability: base power 4 + trample EOT)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TurtleDuckChoiceHandler:
    operation: str = TURTLE_DUCK_OP
    handler_id: str = TURTLE_DUCK_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.set_base_power_gain_keyword_eot"
    rule_references: tuple[str, ...] = ("602.2", "613.1f", "613.4b", "702.19")
    capability_dependencies: tuple[str, ...] = (TURTLE_DUCK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_47_version",
        "_actor",
        "_source_ref",
        "base_power",
        "keyword",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield", "players.stats")
    replay_fixture: str = "turtle_duck_base_power_trample_eot"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_47_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_47_version for {TURTLE_DUCK_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        base_power = int(effect.get("base_power", TURTLE_DUCK_BASE_POWER))
        keyword = str(effect.get("keyword") or TURTLE_DUCK_KEYWORD)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        continuation = FrozenMap(
            {
                "op": TURTLE_DUCK_OP,
                "p2_b5_47_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "base_power": base_power,
                "keyword": keyword,
            }
        )
        intent = TurtleDuckIntent(
            source_ref=source_ref,
            controller=actor,
            base_power=base_power,
            keyword=keyword,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=continuation,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="no_choice_required",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        base_power = int(effect.get("base_power", TURTLE_DUCK_BASE_POWER))
        keyword = str(effect.get("keyword") or TURTLE_DUCK_KEYWORD)
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        intent = TurtleDuckIntent(
            source_ref=source_ref,
            controller=actor,
            base_power=base_power,
            keyword=keyword,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Desperate Plea additional cost (sacrifice a creature)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DesperatePleaAdditionalCostChoiceHandler:
    operation: str = DESPERATE_PLEA_ADDITIONAL_COST_OP
    handler_id: str = DESPERATE_PLEA_ADDITIONAL_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.additional_cost.sacrifice_creature"
    rule_references: tuple[str, ...] = ("118.8", "701.17")
    capability_dependencies: tuple[str, ...] = (DESPERATE_PLEA_ADDITIONAL_COST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_47_version",
        "_actor",
        "_source_ref",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield",)
    replay_fixture: str = "desperate_plea_additional_cost_sacrifice"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_47_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_47_version for {DESPERATE_PLEA_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_sac = effect.get("legal_sacrifice_refs")
        if raw_sac is not None:
            legal_sac = tuple(str(r) for r in raw_sac if r)
        else:
            legal_sac = legal_controlled_creatures(context, actor)

        continuation = FrozenMap(
            {
                "op": DESPERATE_PLEA_ADDITIONAL_COST_OP,
                "p2_b5_47_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
            }
        )

        if not legal_sac:
            intent = DesperatePleaAdditionalCostIntent(
                source_ref=source_ref,
                controller=actor,
                sacrificed_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_creature_to_sacrifice",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a creature you control to sacrifice for {DESPERATE_PLEA_NAME}.",
            choice=ObjectChoice(
                field_name="sacrificed_ref",
                legal_refs=legal_sac,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DESPERATE_PLEA_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_sacrifice_refs": legal_sac,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_47_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_47_version for {DESPERATE_PLEA_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        raw_sac = effect.get("legal_sacrifice_refs")
        if raw_sac is not None:
            legal_sac = {str(r) for r in raw_sac if r}
        else:
            legal_sac = set(legal_controlled_creatures(context, actor))

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{DESPERATE_PLEA_NAME}: expected mapping response, got {type(response).__name__}"
            )
        sac_ref = str(response.get("sacrificed_ref") or "")
        if not sac_ref or sac_ref not in legal_sac:
            raise SemanticChoiceError(
                f"{DESPERATE_PLEA_NAME}: illegal sacrifice creature {sac_ref!r}"
            )

        intent = DesperatePleaAdditionalCostIntent(
            source_ref=source_ref,
            controller=actor,
            sacrificed_ref=sac_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Desperate Plea (modal: reanimate / destroy / both)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DesperatePleaChoiceHandler:
    operation: str = DESPERATE_PLEA_OP
    handler_id: str = DESPERATE_PLEA_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_reanimate_or_destroy"
    rule_references: tuple[str, ...] = ("115.1", "118.8", "400.7", "608.2", "700.2", "701.7")
    capability_dependencies: tuple[str, ...] = (DESPERATE_PLEA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_47_version",
        "_actor",
        "_source_ref",
        "sacrifice_paid",
        "sacrificed_power",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.battlefield",
        "players.stats",
    )
    replay_fixture: str = "desperate_plea_modal_resolution"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_47_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_47_version for {DESPERATE_PLEA_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        rider = desperate_plea_sacrifice_record(context, actor, source_ref)
        sacrifice_paid = bool(effect.get("sacrifice_paid", rider.get("paid", False) if rider else False))
        sacrificed_power = int(
            effect.get("sacrificed_power", rider.get("sacrificed_power", 0) if rider else 0)
        )

        raw_gy = effect.get("legal_graveyard_refs")
        gy_refs = (
            tuple(str(r) for r in raw_gy if r)
            if raw_gy is not None
            else legal_graveyard_creature_refs(context, actor)
        )
        raw_bf = effect.get("legal_battlefield_refs")
        bf_refs = (
            tuple(str(r) for r in raw_bf if r)
            if raw_bf is not None
            else legal_battlefield_creatures(context)
        )
        raw_modes = effect.get("legal_modes")
        if raw_modes is not None:
            legal_modes = tuple(str(m) for m in raw_modes if m)
        else:
            legal_modes = legal_desperate_plea_modes(
                context,
                actor,
                graveyard_refs=gy_refs,
                battlefield_refs=bf_refs,
            )

        continuation = FrozenMap(
            {
                "op": DESPERATE_PLEA_OP,
                "p2_b5_47_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "sacrifice_paid": sacrifice_paid,
                "sacrificed_power": sacrificed_power,
            }
        )

        if not legal_modes:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="no_legal_modes",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose one or both modes for {DESPERATE_PLEA_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=legal_modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DESPERATE_PLEA_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "sacrifice_paid": sacrifice_paid,
                    "sacrificed_power": sacrificed_power,
                    "legal_modes": legal_modes,
                    "legal_graveyard_refs": gy_refs,
                    "legal_battlefield_refs": bf_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_47_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_47_version for {DESPERATE_PLEA_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        rider = desperate_plea_sacrifice_record(context, actor, source_ref)
        sacrifice_paid = bool(effect.get("sacrifice_paid", rider.get("paid", False) if rider else False))
        sacrificed_power = int(
            effect.get("sacrificed_power", rider.get("sacrificed_power", 0) if rider else 0)
        )

        raw_gy = effect.get("legal_graveyard_refs")
        gy_refs = (
            tuple(str(r) for r in raw_gy if r)
            if raw_gy is not None
            else legal_graveyard_creature_refs(context, actor)
        )
        raw_bf = effect.get("legal_battlefield_refs")
        bf_refs = (
            tuple(str(r) for r in raw_bf if r)
            if raw_bf is not None
            else legal_battlefield_creatures(context)
        )
        legal_modes = set(
            legal_desperate_plea_modes(
                context,
                actor,
                graveyard_refs=gy_refs,
                battlefield_refs=bf_refs,
            )
        )

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{DESPERATE_PLEA_NAME}: expected mapping response, got {type(response).__name__}"
            )

        mode = str(response.get("mode") or "")
        if mode not in legal_modes:
            raise SemanticChoiceError(
                f"{DESPERATE_PLEA_NAME}: illegal mode {mode!r}"
            )

        reanimate_target_ref = str(response.get("reanimate_target_ref") or "")
        if mode in (DP_MODE_REANIMATE, DP_MODE_BOTH):
            if not reanimate_target_ref or reanimate_target_ref not in set(gy_refs):
                raise SemanticChoiceError(
                    f"{DESPERATE_PLEA_NAME}: mode {mode!r} requires a legal graveyard creature target_ref"
                )
        else:
            reanimate_target_ref = ""

        destroy_target_ref = str(response.get("destroy_target_ref") or "")
        if mode in (DP_MODE_DESTROY, DP_MODE_BOTH):
            if not destroy_target_ref or destroy_target_ref not in set(bf_refs):
                raise SemanticChoiceError(
                    f"{DESPERATE_PLEA_NAME}: mode {mode!r} requires a legal battlefield creature target_ref"
                )
        else:
            destroy_target_ref = ""

        intent = DesperatePleaIntent(
            source_ref=source_ref,
            controller=actor,
            mode=mode,
            reanimate_target_ref=reanimate_target_ref,
            destroy_target_ref=destroy_target_ref,
            sacrifice_paid=sacrifice_paid,
            sacrificed_power=sacrificed_power,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_47_CHOICE_HANDLERS: tuple[Any, ...] = (
    TurtleDuckChoiceHandler(),
    DesperatePleaAdditionalCostChoiceHandler(),
    DesperatePleaChoiceHandler(),
)
