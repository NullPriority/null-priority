"""Neutral rules owner for choosing one creature per distinct power and destroying the rest.

CR 613.4, 701.7:
- "For each different power among creatures on the battlefield, choose a creature
  with that power. Destroy each creature not chosen this way."
- Non-targeting: all choices are made during resolution with no priority window
  between choosing and destroying.
- Preserves negative, zero, and positive effective powers as distinct integers
  (including Layer 7 continuous effects and counters).
- Allows choosing any creature of a given power, even if another creature with
  that power would not be destroyed (for example, due to indestructible).
- Destroys all non-chosen creatures simultaneously so they see each other leave.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import effective_type_line, type_parts
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.context import SemanticNodeError, shared_require_version_flag
from ..semantic_runtime.event_logging import log_minimal_event
from ..semantic_runtime.state_access import resolve_state as _resolve_state


MECHANIC = "choose-per-power-destroy-rest"
TEMPLATE_ID = "spell-choose-per-power-destroy-rest-v1"
OPERATION = "choose_per_power_destroy_rest"
DESTROY_OPERATION = "choose_per_power_destroy_rest_apply"
HANDLER_ID = "choice.choose_per_power_destroy_rest.v1"
EVENT_CODE = "spell.choose_per_power_destroy_rest.resolved"
SCHEMA_VERSION = 1

DESTROY_EFFECT_CAPABILITY = "permanent.destroy.effect"
DEPENDENCIES: tuple[str, ...] = (DESTROY_EFFECT_CAPABILITY,)
CORE_MECHANICS: tuple[str, ...] = (
    "cr-613-4",
    "cr-701-7",
    MECHANIC,
)
OPS: frozenset[str] = frozenset({OPERATION, DESTROY_OPERATION})


def _resolve_db(host_or_query: Any) -> Any:
    return getattr(host_or_query, "db", None) or getattr(host_or_query, "card_db", None)


def is_creature_permanent(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` currently has the creature card type."""
    if card is None:
        return False
    pub_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(pub_fn):
        try:
            row = pub_fn(card, _maximum_layer=None)
            row_types = getattr(row, "types", None)
            if row_types is not None:
                return any(str(t).casefold() == "creature" for t in row_types)
        except Exception:
            pass
    tl = effective_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def effective_creature_power(host_or_query: Any, card: Any) -> int:
    """Return a creature's effective power including Layer 7 continuous effects."""
    pub_fn = getattr(host_or_query, "_public_object_query_result", None)
    if callable(pub_fn):
        try:
            row = pub_fn(card, _maximum_layer=None)
            ep = getattr(row, "effective_power", None)
            if isinstance(ep, int) and not isinstance(ep, bool):
                return ep
        except Exception:
            pass
    num_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(num_fn):
        try:
            raw = num_fn(card.object_id, "power")
            if isinstance(raw, int) and not isinstance(raw, bool):
                return raw
        except Exception:
            pass
    eff_fn = getattr(host_or_query, "_effective_card_data", None)
    raw_power: Any = None
    if callable(eff_fn):
        try:
            data = eff_fn(card)
            if isinstance(data, Mapping):
                raw_power = data.get("power")
        except Exception:
            pass
    if raw_power is None:
        raw_power = getattr(card, "power", None)
    if raw_power is None:
        db = _resolve_db(host_or_query)
        if db is not None and getattr(card, "oracle_id", None):
            try:
                rec = db.by_oracle_id(card.oracle_id)
                if rec is not None:
                    raw_power = getattr(rec, "power", None)
            except Exception:
                pass
    try:
        if isinstance(raw_power, int) and not isinstance(raw_power, bool):
            power = raw_power
        elif isinstance(raw_power, str):
            stripped = raw_power.strip()
            power = int(stripped) if stripped.lstrip("-").isdigit() else 0
        else:
            power = 0
    except (TypeError, ValueError):
        power = 0
    counters = getattr(card, "counters", None) or {}
    if isinstance(counters, Mapping):
        power += int(counters.get("+1/+1", 0))
        power -= int(counters.get("-1/-1", 0))
    return power


def creatures_grouped_by_power(host_or_query: Any) -> dict[int, tuple[str, ...]]:
    """Return ``{effective_power: sorted_refs}`` for all non-phased-out creatures on the battlefield."""
    query = getattr(host_or_query, "query", host_or_query)
    if hasattr(query, "objects") and not hasattr(query, "cards") and not hasattr(query, "state"):
        groups: dict[int, list[str]] = defaultdict(list)
        for row in query.objects(zones=("battlefield",)):
            if "creature" not in (row.types or ()):
                continue
            ep = getattr(row, "effective_power", None)
            if isinstance(ep, int) and not isinstance(ep, bool):
                groups[ep].append(row.ref)
        return {power: tuple(sorted(refs)) for power, refs in sorted(groups.items())}
    state = _resolve_state(host_or_query)
    groups: dict[int, list[str]] = defaultdict(list)
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if not is_creature_permanent(host_or_query, card):
            continue
        power = effective_creature_power(host_or_query, card)
        groups[power].append(card.ref)
    return {power: tuple(sorted(refs)) for power, refs in sorted(groups.items())}


@dataclass(frozen=True, slots=True)
class ChoosePerPowerDestroyIntent:
    """Intent to simultaneously destroy all battlefield creatures not in ``chosen_refs``."""

    actor: str
    source_ref: str
    stack_ref: str
    chosen_refs: tuple[str, ...] = ()
    all_creature_refs: tuple[str, ...] = ()
    distinct_powers: tuple[int, ...] = ()
    reason: str = MECHANIC

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise GameRuleError("ChoosePerPowerDestroyIntent requires a valid actor")


INTENT_TYPES: tuple[type, ...] = (ChoosePerPowerDestroyIntent,)


def bind_choose_per_power_destroy_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> ChoosePerPowerDestroyIntent | None:
    """Bind the apply step of choose-per-power destroy into an executable intent."""
    op = raw_effect.get("op")
    if op not in OPS:
        return None
    shared_require_version_flag(
        raw_effect,
        "version",
        op,
        repr_op=True,
        version_label="choose_per_power_destroy_rest version",
    )
    if op != DESTROY_OPERATION:
        return None

    actor = str(raw_effect.get("_actor") or getattr(item, "controller", None) or "")
    source_ref = str(raw_effect.get("_source_ref") or getattr(item, "ref", None) or "")
    stack_ref = str(
        raw_effect.get("_stack_ref")
        or getattr(item, "stack_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    if not actor:
        raise SemanticNodeError(f"{op} requires a valid actor/controller")
    return ChoosePerPowerDestroyIntent(
        actor=actor,
        source_ref=source_ref,
        stack_ref=stack_ref,
        chosen_refs=tuple(str(r) for r in (raw_effect.get("_chosen_refs") or ())),
        all_creature_refs=tuple(str(r) for r in (raw_effect.get("_all_creature_refs") or ())),
        distinct_powers=tuple(int(p) for p in (raw_effect.get("_distinct_powers") or ())),
    )


def execute_choose_per_power_destroy_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    """Destroy all battlefield creatures not in ``intent.chosen_refs`` simultaneously."""
    if not isinstance(intent, ChoosePerPowerDestroyIntent):
        raise SemanticNodeError(f"Unsupported choose-per-power intent: {type(intent).__name__}")
    from .. import destruction

    state = _resolve_state(sink)
    chosen_set = set(intent.chosen_refs)
    to_destroy: list[str] = []
    for card in state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if not is_creature_permanent(sink, card):
            continue
        if card.ref in chosen_set:
            continue
        to_destroy.append(card.ref)

    to_destroy.sort()
    destroyed: Any = ()
    if to_destroy:
        destroyed = destruction.destroy_permanent_refs(
            sink,
            tuple(to_destroy),
            actor=intent.actor,
            reason=intent.reason,
        )

    details = {
        "player": intent.actor,
        "source_ref": intent.source_ref,
        "distinct_powers": list(intent.distinct_powers),
        "chosen_refs": sorted(chosen_set),
        "destroyed_refs": to_destroy,
    }
    log_minimal_event(
        sink,
        intent.actor,
        EVENT_CODE,
        (
            f"Chose {len(chosen_set)} creature(s) across {len(intent.distinct_powers)} "
            f"power(s) and destroyed {len(to_destroy)} creature(s)."
        ),
        details,
        cast_turn_sequence=True,
    )
    return intent.actor, {**details, "result": destroyed}


@dataclass(frozen=True, slots=True)
class ChoosePerPowerDestroyChoiceHandler:
    """Semantic choice handler selecting one creature per distinct battlefield power."""

    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = SCHEMA_VERSION
    family: str = "spell.choose_one_per_power_destroy_rest"
    rule_references: tuple[str, ...] = ("613.4", "701.7")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "op",
        "version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_current_power",
        "_legal_refs",
        "_chosen_refs",
        "_remaining_groups",
        "_all_creature_refs",
        "_distinct_powers",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "source_ref",
        "controller",
        "power",
        "chosen_refs",
        "remaining_powers",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield", "zones.graveyard")
    replay_fixture: str = "choose-per-power-destroy-rest"
    test_modules: tuple[str, ...] = ("tests.test_choose_and_reanimate_spells_e2e",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        from ..semantic_choices.model import (
            AutoContinue,
            ObjectChoice,
            requested_preparation,
            shared_validate_version_and_actor,
        )
        actor = shared_validate_version_and_actor(
            effect,
            context,
            "version",
            "choose_per_power_destroy_rest version is invalid",
            "choose_per_power_destroy_rest requires a valid actor",
        )
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or source_ref)

        if "_remaining_groups" in effect and effect.get("_remaining_groups") is not None:
            chosen_refs = [str(r) for r in (effect.get("_chosen_refs") or ())]
            remaining_groups = [
                (int(item[0]), tuple(str(r) for r in item[1]))
                for item in effect["_remaining_groups"]
            ]
            all_creature_refs = tuple(str(r) for r in (effect.get("_all_creature_refs") or ()))
            distinct_powers = tuple(int(p) for p in (effect.get("_distinct_powers") or ()))
        else:
            groups = creatures_grouped_by_power(context)
            distinct_powers = tuple(sorted(groups.keys()))
            all_refs_list: list[str] = []
            chosen_refs = []
            remaining_groups = []
            for power in distinct_powers:
                refs = groups[power]
                all_refs_list.extend(refs)
                if len(refs) == 1:
                    chosen_refs.append(refs[0])
                elif len(refs) >= 2:
                    remaining_groups.append((power, refs))
            all_creature_refs = tuple(sorted(all_refs_list))

        if not remaining_groups:
            return AutoContinue(
                reason=(
                    f"No ambiguous power groups; auto-chosen {len(chosen_refs)} creature(s)."
                ),
                prepend_effects=(
                    {
                        "op": DESTROY_OPERATION,
                        "version": SCHEMA_VERSION,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_stack_ref": stack_ref,
                        "_chosen_refs": chosen_refs,
                        "_all_creature_refs": list(all_creature_refs),
                        "_distinct_powers": list(distinct_powers),
                    },
                ),
            )

        current_power, legal_refs = remaining_groups[0]
        tail_groups = remaining_groups[1:]
        continuation = FrozenMap(
            {
                "op": OPERATION,
                "version": SCHEMA_VERSION,
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_current_power": current_power,
                "_legal_refs": legal_refs,
                "_chosen_refs": tuple(chosen_refs),
                "_remaining_groups": tuple((p, refs) for p, refs in tail_groups),
                "_all_creature_refs": all_creature_refs,
                "_distinct_powers": distinct_powers,
            }
        )
        return requested_preparation(
            prompt=f"Choose a creature with power {current_power} to spare.",
            choice=ObjectChoice(
                field_name="chosen_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
            ),
            public_context=FrozenMap(
                {
                    "source_ref": source_ref,
                    "controller": actor,
                    "power": current_power,
                    "chosen_refs": tuple(chosen_refs),
                    "remaining_powers": tuple(p for p, _ in tail_groups),
                }
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        from ..semantic_choices.model import (
            SemanticChoiceCompletion,
            SemanticChoiceError,
            intent_completion,
        )
        if not isinstance(response, Mapping) or "chosen_ref" not in response:
            raise SemanticChoiceError("choose_per_power_destroy_rest requires a 'chosen_ref' response")
        continuation = continuation.effect if hasattr(continuation, "effect") else continuation
        raw = response["chosen_ref"]
        if isinstance(raw, str):
            chosen_ref = raw
        elif isinstance(raw, (list, tuple)) and len(raw) == 1 and isinstance(raw[0], str):
            chosen_ref = raw[0]
        else:
            raise SemanticChoiceError(
                f"choose_per_power_destroy_rest 'chosen_ref' must be a single creature ref, got {raw!r}"
            )

        legal_refs = tuple(continuation.get("_legal_refs") or ())
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Choice {chosen_ref!r} is not among legal power candidates {legal_refs!r}"
            )

        actor = str(continuation["_actor"])
        source_ref = str(continuation.get("_source_ref") or "")
        stack_ref = str(continuation.get("_stack_ref") or source_ref)
        chosen_refs = [str(r) for r in (continuation.get("_chosen_refs") or ())]
        chosen_refs.append(chosen_ref)
        remaining_groups = tuple(continuation.get("_remaining_groups") or ())
        all_creature_refs = tuple(str(r) for r in (continuation.get("_all_creature_refs") or ()))
        distinct_powers = tuple(int(p) for p in (continuation.get("_distinct_powers") or ()))

        if remaining_groups:
            return SemanticChoiceCompletion(
                prepend_effects=(
                    {
                        "op": OPERATION,
                        "version": SCHEMA_VERSION,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_stack_ref": stack_ref,
                        "_chosen_refs": chosen_refs,
                        "_remaining_groups": [
                            [int(p), list(refs)] for p, refs in remaining_groups
                        ],
                        "_all_creature_refs": list(all_creature_refs),
                        "_distinct_powers": list(distinct_powers),
                    },
                ),
            )

        return intent_completion(
            intent=ChoosePerPowerDestroyIntent(
                actor=actor,
                source_ref=source_ref,
                stack_ref=stack_ref,
                chosen_refs=tuple(chosen_refs),
                all_creature_refs=all_creature_refs,
                distinct_powers=distinct_powers,
            )
        )


CHOICE_HANDLERS: tuple[Any, ...] = (ChoosePerPowerDestroyChoiceHandler(),)

__all__ = [
    "CHOICE_HANDLERS",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "DESTROY_EFFECT_CAPABILITY",
    "DESTROY_OPERATION",
    "EVENT_CODE",
    "HANDLER_ID",
    "INTENT_TYPES",
    "MECHANIC",
    "OPERATION",
    "OPS",
    "SCHEMA_VERSION",
    "TEMPLATE_ID",
    "ChoosePerPowerDestroyChoiceHandler",
    "ChoosePerPowerDestroyIntent",
    "bind_choose_per_power_destroy_effect",
    "creatures_grouped_by_power",
    "effective_creature_power",
    "execute_choose_per_power_destroy_intent",
    "is_creature_permanent",
]
