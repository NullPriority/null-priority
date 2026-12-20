"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-270``
(``p2-b6-30``).

1. ``StormTheSeedcoreChoiceHandler`` — Distributes four +1/+1 counters among
   up to four target creatures you control, then grants all creatures you
   control vigilance and trample until end of turn.
2. ``ForayOfOrcsAmassChoiceHandler`` — Amass Orcs 2 (choosing an Army you
   control or creating a 0/0 black Orc Army creature token), then prepends the
   reflexive damage effect.
3. ``ForayOfOrcsDamageChoiceHandler`` — Reflexive triggered ability: deals X
   damage to target creature an opponent controls, where X is the amassed
   Army's power.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_30_runtime import (
    FORAY_CREATE_ARMY_OPTION,
    FORAY_OF_ORCS_CAPABILITY,
    FORAY_OF_ORCS_DAMAGE_HANDLER_ID,
    FORAY_OF_ORCS_DAMAGE_OP,
    FORAY_OF_ORCS_HANDLER_ID,
    FORAY_OF_ORCS_NAME,
    FORAY_OF_ORCS_OP,
    STORM_SEEDCORE_CAPABILITY,
    STORM_SEEDCORE_HANDLER_ID,
    STORM_SEEDCORE_MAX_TARGETS,
    STORM_SEEDCORE_NAME,
    STORM_SEEDCORE_OP,
    STORM_SEEDCORE_TOTAL_COUNTERS,
    ForayOfOrcsAmassIntent,
    ForayOfOrcsDamageIntent,
    StormTheSeedcoreIntent,
    _current_turn_sequence,
    latest_foray_amass_record,
    legal_controlled_armies,
    legal_controlled_creatures,
    legal_opponent_creatures,
    predict_amassed_army_power,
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


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "army_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _parse_counter_allocations(response: Any) -> tuple[tuple[str, int], ...]:
    """Parse counter distribution response into ``((ref, count), ...)``."""
    raw_map: Mapping[str, Any] | None = None
    raw_refs: list[str] | None = None

    if isinstance(response, Mapping):
        for key in ("allocations", "distribution", "counters"):
            if key in response and isinstance(response[key], Mapping):
                raw_map = response[key]
                break
        if raw_map is None:
            for key in ("target_refs", "selected_refs", "refs", "value", "choice"):
                if key in response:
                    val = response[key]
                    if isinstance(val, Mapping):
                        raw_map = val
                    elif isinstance(val, (list, tuple)):
                        raw_refs = [str(r) for r in val]
                    elif isinstance(val, str):
                        raw_refs = [val] if val else []
                    break
    elif isinstance(response, (list, tuple)):
        raw_refs = [str(r) for r in response]
    elif isinstance(response, str):
        raw_refs = [response] if response else []
    else:
        raise SemanticChoiceError(
            f"Unsupported Storm the Seedcore response: {type(response).__name__}"
        )

    if raw_map is not None:
        if not raw_map:
            return ()
        items: list[tuple[str, int]] = []
        total = 0
        for ref, count in raw_map.items():
            if not isinstance(count, int) or isinstance(count, bool) or count < 1:
                raise SemanticChoiceError(
                    f"Invalid counter count for {ref}: {count!r} (must be positive int)"
                )
            items.append((str(ref), count))
            total += count
        if len(items) > STORM_SEEDCORE_MAX_TARGETS:
            raise SemanticChoiceError(
                f"Storm the Seedcore allows at most {STORM_SEEDCORE_MAX_TARGETS} targets"
            )
        if total != STORM_SEEDCORE_TOTAL_COUNTERS:
            raise SemanticChoiceError(
                f"Storm the Seedcore must distribute exactly {STORM_SEEDCORE_TOTAL_COUNTERS} counters (got {total})"
            )
        return tuple(items)

    if raw_refs is None:
        raise SemanticChoiceError("Could not parse Storm the Seedcore targets")
    if not raw_refs:
        return ()

    # If the caller repeated refs (total == 4), treat repeats as explicit allocations.
    if len(raw_refs) == STORM_SEEDCORE_TOTAL_COUNTERS:
        counts: dict[str, int] = {}
        for r in raw_refs:
            counts[r] = counts.get(r, 0) + 1
        if len(counts) > STORM_SEEDCORE_MAX_TARGETS:
            raise SemanticChoiceError(
                f"Storm the Seedcore allows at most {STORM_SEEDCORE_MAX_TARGETS} targets"
            )
        return tuple(counts.items())

    # Otherwise deduplicate and distribute 4 counters evenly (round-robin).
    unique_refs = list(dict.fromkeys(raw_refs))
    if len(unique_refs) > STORM_SEEDCORE_MAX_TARGETS:
        raise SemanticChoiceError(
            f"Storm the Seedcore allows at most {STORM_SEEDCORE_MAX_TARGETS} targets"
        )
    base, rem = divmod(STORM_SEEDCORE_TOTAL_COUNTERS, len(unique_refs))
    return tuple(
        (ref, base + (1 if idx < rem else 0))
        for idx, ref in enumerate(unique_refs)
    )


@dataclass(frozen=True)
class StormTheSeedcoreChoiceHandler:
    handler_id: str = STORM_SEEDCORE_HANDLER_ID
    operation: str = STORM_SEEDCORE_OP
    capability: str = STORM_SEEDCORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 601.2d", "CR 608.2b", "CR 613.6")
    capability_dependencies: tuple[str, ...] = (STORM_SEEDCORE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_refs = legal_controlled_creatures(host_or_query, controller)
        if not own_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_controlled_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{STORM_SEEDCORE_NAME}: Distribute {STORM_SEEDCORE_TOTAL_COUNTERS} +1/+1 counters "
                f"among up to {STORM_SEEDCORE_MAX_TARGETS} target creatures you control."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=min(STORM_SEEDCORE_MAX_TARGETS, len(own_refs)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": STORM_SEEDCORE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "total_counters": STORM_SEEDCORE_TOTAL_COUNTERS,
                    "max_targets": STORM_SEEDCORE_MAX_TARGETS,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        allocations = _parse_counter_allocations(response)
        legal = set(legal_controlled_creatures(host_or_query, controller))
        for ref, _ in allocations:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal Storm the Seedcore target: {ref}"
                )
        intent = StormTheSeedcoreIntent(
            controller=controller,
            source_ref=source_ref,
            allocations=allocations,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class ForayOfOrcsAmassChoiceHandler:
    handler_id: str = FORAY_OF_ORCS_HANDLER_ID
    operation: str = FORAY_OF_ORCS_OP
    capability: str = FORAY_OF_ORCS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 603.12", "CR 701.44")
    capability_dependencies: tuple[str, ...] = (FORAY_OF_ORCS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        armies = legal_controlled_armies(host_or_query, controller)
        if not armies:
            request = SemanticChoiceRequest(
                prompt=f"{FORAY_OF_ORCS_NAME}: Amass Orcs 2 (create a 0/0 black Orc Army token).",
                choice=ScalarChoice(
                    field_name="army_ref",
                    legal_values=(FORAY_CREATE_ARMY_OPTION,),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": FORAY_OF_ORCS_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "will_create_token": True,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FORAY_OF_ORCS_NAME}: Choose an Army you control to amass Orcs 2.",
            choice=ObjectChoice(
                field_name="army_ref",
                legal_refs=armies,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": FORAY_OF_ORCS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "will_create_token": False,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        raw_choice = _extract_single_ref(response, "army_ref")
        armies = set(legal_controlled_armies(host_or_query, controller))
        if raw_choice == FORAY_CREATE_ARMY_OPTION:
            if armies:
                raise SemanticChoiceError(
                    "Cannot create a new Orc Army token when you already control an Army"
                )
            chosen_army_ref = ""
        else:
            if raw_choice not in armies:
                raise SemanticChoiceError(
                    f"Illegal Army choice for Foray of Orcs: {raw_choice}"
                )
            chosen_army_ref = raw_choice

        turn_seq = _current_turn_sequence(host_or_query)
        predicted_power = predict_amassed_army_power(host_or_query, controller, chosen_army_ref)
        intent = ForayOfOrcsAmassIntent(
            controller=controller,
            source_ref=source_ref,
            army_ref=chosen_army_ref,
            turn_sequence=turn_seq,
        )
        reflexive_effect = FrozenMap(
            {
                "op": FORAY_OF_ORCS_DAMAGE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "army_ref": chosen_army_ref,
                "amassed_power": predicted_power,
            }
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(reflexive_effect,),
        )


@dataclass(frozen=True)
class ForayOfOrcsDamageChoiceHandler:
    handler_id: str = FORAY_OF_ORCS_DAMAGE_HANDLER_ID
    operation: str = FORAY_OF_ORCS_DAMAGE_OP
    capability: str = FORAY_OF_ORCS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.12", "CR 608.2h", "CR 701.44")
    capability_dependencies: tuple[str, ...] = (FORAY_OF_ORCS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent_creatures"),
                continuation_effect=FrozenMap({}),
            )
        rec = latest_foray_amass_record(host_or_query, controller, source_ref)
        army_ref = str(effect.get("army_ref") or (rec.get("army_ref", "") if rec else ""))
        amassed_power = int(
            rec.get("amassed_power") if (rec and isinstance(rec.get("amassed_power"), int))
            else (effect.get("amassed_power", 0) or 0)
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{FORAY_OF_ORCS_NAME}: Choose target creature an opponent controls "
                f"to deal {amassed_power} damage to."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=opp_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "card_name": FORAY_OF_ORCS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "army_ref": army_ref,
                    "amassed_power": amassed_power,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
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
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_opponent_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal opponent creature target for Foray of Orcs: {target_ref}"
            )
        rec = latest_foray_amass_record(host_or_query, controller, source_ref)
        army_ref = str(effect.get("army_ref") or (rec.get("army_ref", "") if rec else ""))
        damage = int(
            rec.get("amassed_power") if (rec and isinstance(rec.get("amassed_power"), int))
            else (effect.get("amassed_power", 0) or 0)
        )
        intent = ForayOfOrcsDamageIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            army_ref=army_ref,
            damage=damage,
            turn_sequence=_current_turn_sequence(host_or_query),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_30_CHOICE_HANDLERS: tuple[Any, ...] = (
    StormTheSeedcoreChoiceHandler(),
    ForayOfOrcsAmassChoiceHandler(),
    ForayOfOrcsDamageChoiceHandler(),
)
