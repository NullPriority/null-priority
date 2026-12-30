"""Neutral owner for choosing to add or remove a counter on a permanent or suspended card.

CR 111.1, 115.1, 115.6, 122.1, 122.6, 608.2b, 608.2c, 614.1, 616.1, 702.62b:
- Spell form:
  "Choose a counter on target permanent or suspended card. Remove that counter
  from that permanent or card or put another of those counters on it."
- Activated form:
  "{T}: Choose target permanent you control or suspended card you own. If that
  permanent or card has a time counter on it, you may remove a time counter from
  it or put another time counter on it."

Semantic contract:
- Reuses existing trusted capabilities only (0 new capabilities):
  counter.placement.quantity_replacement
  counter.producer.fixed_effect
  counter.removal.fixed_effect
  target.revalidate_resolution
  trigger.placement.apnap
  zone.change.destination_replacement
  zone.move.fixed_public_set
- Targeting:
  * "permanent or suspended card" allows any unphased permanent on the
    battlefield (including tokens, CR 111.1) or any face-up exiled card with
    printed or granted Suspend and at least one time counter (CR 702.62b).
  * "permanent you control or suspended card you own" requires the controller
    to control a battlefield permanent (any owner) or own a suspended card in
    exile (CR 702.62b).
- Resolution:
  * Revalidates target legality at resolution (CR 608.2b).
  * Counter kind and add/remove action are chosen at resolution, never at
    targeting time (WotC ruling).
  * If the target has no matching counter at resolution, nothing happens.
  * Additions route through canonical ``prepare_counter_placements`` /
    ``commit_prepared_counter_placements`` (honoring replacement selections).
  * Removals route through canonical ``plan_counter_removal_effect`` /
    ``commit_counter_removal_effect`` (automatically dispatching Suspend
    last-time-counter cast triggers and exile time-counter-removed triggers).
  * Optional variants offer ``"add"``, ``"remove"``, or ``"decline"``;
    mandatory variants offer ``"add"`` or ``"remove"``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..counter_names import normalized_counter_name
from ..counter_placement import (
    CounterPlacementError,
    CounterPlacementRequest,
    commit_prepared_counter_placements,
    prepare_counter_placements,
)
from ..counter_removal import (
    CounterRemoval,
    CounterRemovalError,
    commit_counter_removal_effect,
    plan_counter_removal_effect,
)
from ..counter_snapshot import permanent_counter_snapshot
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.counter_permissions import removal_prohibited
from .suspend_external import is_suspended_card


OPERATION = "adjust_time_counter_choice"
MECHANIC = "adjust-time-counter-choice"
SPELL_TEMPLATE_ID = "adjust-time-counter-choice-spell-v1"
ACTIVATED_TEMPLATE_ID = "adjust-time-counter-choice-activated-v1"
FIELD = "adjust_time_counter_choice_version"
VERSION = 1

ACTIVE_ZONE_SPELL = "stack"
EVENT_SPELL = "resolve"
ACTIVE_ZONE_ACTIVATED = "battlefield"
EVENT_ACTIVATED = "activate"

TARGET_SCOPE_ANY = "any"
TARGET_SCOPE_OWN = "controlled_or_owned"
VALID_TARGET_SCOPES = frozenset({TARGET_SCOPE_ANY, TARGET_SCOPE_OWN})

PREDICATE_ANY = "permanent_or_suspended_card"
PREDICATE_OWN = "controlled_permanent_or_owned_suspended_card"
TARGET_PREDICATES = frozenset({PREDICATE_ANY, PREDICATE_OWN})

ACTION_ADD = "add"
ACTION_REMOVE = "remove"
ACTION_DECLINE = "decline"
ACTION_NOOP = "noop"
MANDATORY_ACTIONS: tuple[str, ...] = (ACTION_ADD, ACTION_REMOVE)
OPTIONAL_ACTIONS: tuple[str, ...] = (ACTION_ADD, ACTION_REMOVE, ACTION_DECLINE)

CHOICE_KIND_FIELD = "counter_kind"
CHOICE_ACTION_FIELD = "counter_action"
BOUND_KIND_FIELD = "counter_kind_choice"
BOUND_ACTION_FIELD = "counter_action"
REASON_FIELD = "reason"
REPLACEMENT_SELECTIONS_FIELD = "_replacement_selections"
EVENT_CODE = "counter.adjust_time_counter_choice"

DEPENDENCIES: tuple[str, ...] = (
    "counter.placement.quantity_replacement",
    "counter.producer.fixed_effect",
    "counter.removal.fixed_effect",
    "target.revalidate_resolution",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-115-targets",
    "cr-122-counters",
    "cr-702-62-suspend",
    MECHANIC,
)

_UNBOUND_KEYS = frozenset(
    {
        "op",
        "schema_version",
        "target",
        "source",
        "target_scope",
        "counter_kind",
        "optional",
    }
)
_BOUND_OPTIONAL_KEYS = frozenset(
    {
        BOUND_KIND_FIELD,
        BOUND_ACTION_FIELD,
        REASON_FIELD,
        REPLACEMENT_SELECTIONS_FIELD,
    }
)
_CONTINUATION_KEYS = frozenset(
    {
        "op",
        "schema_version",
        "target",
        "source",
        "target_scope",
        "counter_kind",
        "optional",
        "_choice_actor",
        "_reason",
        "_stage",
        "_counter_kinds",
        "_legal_actions",
        BOUND_KIND_FIELD,
        REPLACEMENT_SELECTIONS_FIELD,
    }
)


def _normalize_optional_counter_kind(value: Any) -> str | None:
    if value is None:
        return None
    if type(value) is not str or not value.strip():
        raise ValueError("Counter kind restriction must be None or a nonempty string")
    return normalized_counter_name(value)


def _validate_target_scope(target_scope: Any) -> str:
    if type(target_scope) is not str or target_scope not in VALID_TARGET_SCOPES:
        raise ValueError(f"Unsupported target scope: {target_scope!r}")
    return target_scope


def _predicate_for_scope(target_scope: str) -> str:
    scope = _validate_target_scope(target_scope)
    return PREDICATE_ANY if scope == TARGET_SCOPE_ANY else PREDICATE_OWN


@dataclass(frozen=True, slots=True)
class AdjustTimeCounterChoiceSpec:
    """Closed neutral specification for choosing to add or remove a counter."""

    target_scope: str
    counter_kind: str | None
    optional: bool

    def __post_init__(self) -> None:
        _validate_target_scope(self.target_scope)
        object.__setattr__(
            self,
            "counter_kind",
            _normalize_optional_counter_kind(self.counter_kind),
        )
        if type(self.optional) is not bool:
            raise ValueError("optional must be a boolean")

    @property
    def predicate(self) -> str:
        return _predicate_for_scope(self.target_scope)

    @property
    def target_schema(self) -> dict[str, Any]:
        return adjust_time_counter_choice_target_schema(self.target_scope)

    def effect(
        self,
        *,
        target: str = "$target.0",
        source: str = "$source",
    ) -> dict[str, Any]:
        return adjust_time_counter_choice_effect(
            target_scope=self.target_scope,
            counter_kind=self.counter_kind,
            optional=self.optional,
            target=target,
            source=source,
        )


def adjust_time_counter_choice_target_schema(
    target_scope: str = TARGET_SCOPE_ANY,
) -> dict[str, Any]:
    """Return the canonical cross-zone target schema for this rule owner."""
    return {
        "zones": ["battlefield", "exile"],
        "categories": ["permanent", "card"],
        "controller": "any",
        "owner": "any",
        "count": 1,
        "predicate": _predicate_for_scope(target_scope),
    }


def adjust_time_counter_choice_effect(
    *,
    target_scope: str,
    counter_kind: str | None,
    optional: bool,
    target: str = "$target.0",
    source: str = "$source",
) -> dict[str, Any]:
    """Construct the closed effect payload for adjust_time_counter_choice."""
    spec = AdjustTimeCounterChoiceSpec(
        target_scope=target_scope,
        counter_kind=counter_kind,
        optional=optional,
    )
    if type(target) is not str or not target:
        raise ValueError("Target reference must be a nonempty string")
    if type(source) is not str or not source:
        raise ValueError("Source reference must be a nonempty string")
    return {
        "op": OPERATION,
        "schema_version": VERSION,
        "target": target,
        "source": source,
        "target_scope": spec.target_scope,
        "counter_kind": spec.counter_kind,
        "optional": spec.optional,
    }


def decode_adjust_time_counter_choice(
    effect: Mapping[str, Any],
    *,
    bound: bool = False,
) -> dict[str, Any]:
    """Strictly decode an unbound or bound adjust_time_counter_choice effect."""
    if not isinstance(effect, Mapping):
        raise ValueError("Adjust time counter choice effect must be a mapping")
    allowed = _UNBOUND_KEYS | _BOUND_OPTIONAL_KEYS if bound else _UNBOUND_KEYS
    unknown = sorted(set(effect) - allowed)
    missing = sorted(_UNBOUND_KEYS - set(effect))
    if unknown or missing:
        raise ValueError("Adjust time counter choice effect fields are malformed")
    if (
        effect["op"] != OPERATION
        or type(effect["schema_version"]) is not int
        or effect["schema_version"] != VERSION
    ):
        raise ValueError("Adjust time counter choice requires its closed instruction")
    target_scope = _validate_target_scope(effect["target_scope"])
    counter_kind = _normalize_optional_counter_kind(effect["counter_kind"])
    optional = effect["optional"]
    if type(optional) is not bool:
        raise ValueError("Adjust time counter choice 'optional' must be boolean")
    target = effect["target"]
    source = effect["source"]
    if not bound:
        if target != "$target.0" or source != "$source":
            raise ValueError(
                "Unbound adjust time counter choice requires '$target.0' and '$source'"
            )
        return {
            "target": target,
            "source": source,
            "target_scope": target_scope,
            "counter_kind": counter_kind,
            "optional": optional,
            "counter_kind_choice": None,
            "counter_action": None,
        }
    if target is not None and (
        type(target) is not str or not target or target.startswith("$")
    ):
        raise ValueError(
            "Bound adjust time counter choice requires a resolved target reference"
        )
    if type(source) is not str or not source or source.startswith("$"):
        raise ValueError(
            "Bound adjust time counter choice requires a resolved source reference"
        )
    raw_kind_choice = effect.get(BOUND_KIND_FIELD)
    kind_choice = _normalize_optional_counter_kind(raw_kind_choice)
    raw_action = effect.get(BOUND_ACTION_FIELD)
    if raw_action is not None:
        valid_actions = (
            set(OPTIONAL_ACTIONS) | {ACTION_NOOP}
            if optional
            else set(MANDATORY_ACTIONS) | {ACTION_NOOP}
        )
        if type(raw_action) is not str or raw_action not in valid_actions:
            raise ValueError(f"Illegal adjust time counter action: {raw_action!r}")
    return {
        "target": target,
        "source": source,
        "target_scope": target_scope,
        "counter_kind": counter_kind,
        "optional": optional,
        "counter_kind_choice": kind_choice,
        "counter_action": raw_action,
    }


def _matches_target_schema(schema: Any, *, target_scope: str) -> bool:
    if not isinstance(schema, Mapping):
        return False
    raw = thaw_value(schema)
    return (
        isinstance(raw, Mapping)
        and type(raw.get("count")) is int
        and raw == adjust_time_counter_choice_target_schema(target_scope)
    )


def adjust_time_counter_choice_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape and mechanics match."""
    del cost_schema
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != OPERATION
    ):
        return ()
    mechanics = set(mechanic_ids)
    if MECHANIC not in mechanics or not set(CORE_MECHANICS).issubset(mechanics):
        return ()
    try:
        decoded = decode_adjust_time_counter_choice(effects[0], bound=False)
    except (TypeError, ValueError, KeyError):
        return ()
    if not _matches_target_schema(target_schema, target_scope=decoded["target_scope"]):
        return ()
    return DEPENDENCIES


def adjust_time_counter_choice_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a matching program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    coverage = getattr(program, "coverage", ()) or ()
    has_op = any(
        isinstance(effect, Mapping) and effect.get("op") == OPERATION
        for effect in effects
    )
    if not has_op and MECHANIC not in coverage:
        return ()
    handlers = getattr(program, "handlers", ()) or ()
    non_catalog_handlers = [
        h for h in handlers
        if not (
            getattr(program, "event", None) == "activate"
            and isinstance(h, Mapping)
            and h.get("handler_id") == "activation.catalog.pinned.v1"
        )
    ]
    if non_catalog_handlers or getattr(program, "event_condition", None) is not None:
        raise ValueError(
            "Adjust time counter choice does not support attached handlers or event conditions"
        )
    mechanic_ids = tuple(dict.fromkeys((*CORE_MECHANICS, *coverage)))
    required = adjust_time_counter_choice_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=mechanic_ids,
    )
    if not required:
        raise ValueError(
            "Adjust time counter choice program has an invalid effect or target schema"
        )
    return required


def matches_adjust_time_counter_target(
    host: Any,
    predicate: str,
    row: Mapping[str, Any],
    *,
    controller: str | None = None,
) -> bool:
    """Validate one target row for permanent-or-suspended-card targeting.

    Allows battlefield tokens (CR 111.1) and requires CR 702.62b suspended
    status for exiled cards. For ``PREDICATE_OWN``, battlefield permanents check
    ``card.controller == controller`` (regardless of owner) while exiled
    suspended cards check ``card.owner == controller``.
    """
    if predicate not in TARGET_PREDICATES:
        return False
    card = row.get("card")
    if card is None:
        return False
    require_own = predicate == PREDICATE_OWN
    if require_own and (type(controller) is not str or not controller):
        return False
    zone = row.get("zone")
    category = row.get("category")
    if card.zone == "battlefield":
        if zone != "battlefield" or category != "permanent" or card.phased_out:
            return False
        if require_own and card.controller != controller:
            return False
        return True
    if card.zone == "exile":
        if zone != "exile" or category != "card":
            return False
        if require_own and card.owner != controller:
            return False
        return is_suspended_card(host, card)
    return False


def _find_card_by_ref(host: Any, ref: str) -> Any | None:
    if type(ref) is not str or not ref:
        return None
    for card in host.state.cards.values():
        if card.ref == ref and card.zone in {"battlefield", "exile"}:
            return card
    return None


def _is_live_legal_target(
    host: Any,
    card: Any,
    *,
    actor: str,
    target_scope: str,
) -> bool:
    if card is None or card.zone not in {"battlefield", "exile"}:
        return False
    row = {
        "card": card,
        "zone": card.zone,
        "category": "permanent" if card.zone == "battlefield" else "card",
    }
    return matches_adjust_time_counter_target(
        host,
        _predicate_for_scope(target_scope),
        row,
        controller=actor,
    )


def eligible_counter_kinds(
    card: Any,
    *,
    counter_kind: str | None = None,
) -> tuple[str, ...]:
    """Return sorted counter kinds currently present and eligible on ``card``."""
    snapshot = permanent_counter_snapshot(card.counters)
    if counter_kind is not None:
        normalized = normalized_counter_name(counter_kind)
        return (normalized,) if snapshot.get(normalized, 0) > 0 else ()
    return tuple(sorted(snapshot.keys()))


def _legal_actions_for_spec(*, optional: bool) -> tuple[str, ...]:
    return OPTIONAL_ACTIONS if optional else MANDATORY_ACTIONS


def _log_outcome(
    host: Any,
    actor: str,
    message: str,
    *,
    target: str | None,
    source_ref: str | None,
    counter_kind: str | None,
    action: str,
    delta: int,
    fizzled: bool,
    skipped_prohibited: bool = False,
    changed_objects: Sequence[str] = (),
) -> None:
    host._log(
        actor,
        EVENT_CODE,
        message,
        {
            "target": target,
            "source_ref": source_ref,
            "counter_kind": counter_kind,
            "action": action,
            "delta": delta,
            "fizzled": fizzled,
            "skipped_prohibited": skipped_prohibited,
        },
        importance=2 if delta != 0 else 1,
        changed_objects=list(changed_objects),
    )


def _validate_resolution_inputs(
    actor: str,
    reason: str,
    replacement_selections: Sequence[Any],
) -> None:
    if type(actor) is not str or not actor:
        raise GameRuleError("Adjust time counter choice requires a valid actor seat")
    if type(reason) is not str or not reason:
        raise GameRuleError("Adjust time counter choice requires a nonempty reason")
    if not isinstance(replacement_selections, (list, tuple)):
        raise GameRuleError("Replacement selections must be a sequence")


def resolve_adjust_time_counter_choice(
    host: Any,
    *,
    actor: str,
    target: str | None,
    source_ref: str | None,
    target_scope: str,
    counter_kind: str | None,
    optional: bool,
    counter_kind_choice: str | None,
    counter_action: str | None,
    reason: str,
    replacement_selections: Sequence[Any] = (),
) -> dict[str, Any]:
    """Resolve one chosen counter addition or removal atomically.

    All validation executes before any state mutation so illegal inputs leave
    ``authoritative_state_hash`` unchanged.
    """
    _validate_resolution_inputs(actor, reason, replacement_selections)
    if actor not in host.active_seats:
        raise GameRuleError(f"Actor {actor!r} is not an active seat")
    spec = AdjustTimeCounterChoiceSpec(
        target_scope=target_scope,
        counter_kind=counter_kind,
        optional=optional,
    )
    allowed_actions = (
        set(OPTIONAL_ACTIONS) | {ACTION_NOOP}
        if spec.optional
        else set(MANDATORY_ACTIONS) | {ACTION_NOOP}
    )
    if counter_action not in allowed_actions:
        raise GameRuleError(f"Illegal counter adjustment action: {counter_action!r}")
    normalized_choice = _normalize_optional_counter_kind(counter_kind_choice)

    if target is None:
        if replacement_selections:
            raise GameRuleError(
                "Cannot supply placement replacement selections for a fizzled target"
            )
        if counter_action != ACTION_NOOP:
            raise GameRuleError("A fizzled target must resolve as noop")
        _log_outcome(
            host,
            actor,
            f"{actor}'s counter adjustment fizzled (no legal target).",
            target=None,
            source_ref=source_ref,
            counter_kind=None,
            action=ACTION_NOOP,
            delta=0,
            fizzled=True,
        )
        return {
            "fizzled": True,
            "target": None,
            "counter_kind": None,
            "action": ACTION_NOOP,
            "delta": 0,
            "skipped_prohibited": False,
        }

    card = _find_card_by_ref(host, target)
    if not _is_live_legal_target(host, card, actor=actor, target_scope=spec.target_scope):
        if replacement_selections:
            raise GameRuleError(
                "Cannot supply placement replacement selections for an illegal target"
            )
        if counter_action not in {ACTION_NOOP, ACTION_DECLINE}:
            raise GameRuleError(
                f"Target {target!r} is no longer a legal permanent or suspended card"
            )
        _log_outcome(
            host,
            actor,
            f"{actor}'s counter adjustment fizzled ({target} is no longer legal).",
            target=target,
            source_ref=source_ref,
            counter_kind=None,
            action=ACTION_NOOP,
            delta=0,
            fizzled=True,
        )
        return {
            "fizzled": True,
            "target": target,
            "counter_kind": None,
            "action": ACTION_NOOP,
            "delta": 0,
            "skipped_prohibited": False,
        }

    kinds = eligible_counter_kinds(card, counter_kind=spec.counter_kind)
    if counter_action == ACTION_NOOP:
        if kinds:
            raise GameRuleError(
                f"Target {target!r} has eligible counter(s); noop is not permitted"
            )
        _log_outcome(
            host,
            actor,
            f"{actor} resolved counter adjustment on {card.ref} (no eligible counters).",
            target=card.ref,
            source_ref=source_ref,
            counter_kind=spec.counter_kind,
            action=ACTION_NOOP,
            delta=0,
            fizzled=False,
        )
        return {
            "fizzled": False,
            "target": card.ref,
            "counter_kind": spec.counter_kind,
            "action": ACTION_NOOP,
            "delta": 0,
            "skipped_prohibited": False,
        }

    if counter_action == ACTION_DECLINE:
        if replacement_selections:
            raise GameRuleError(
                "Cannot supply placement replacement selections when declining"
            )
        _log_outcome(
            host,
            actor,
            f"{actor} declined to adjust counters on {card.ref}.",
            target=card.ref,
            source_ref=source_ref,
            counter_kind=normalized_choice or spec.counter_kind,
            action=ACTION_DECLINE,
            delta=0,
            fizzled=False,
        )
        return {
            "fizzled": False,
            "target": card.ref,
            "counter_kind": normalized_choice or spec.counter_kind,
            "action": ACTION_DECLINE,
            "delta": 0,
            "skipped_prohibited": False,
        }

    chosen_kind = _chosen_adjustment_kind(card, counter_action, kinds, normalized_choice)

    if counter_action == ACTION_ADD:
        return _add_selected_counter(host, actor, card, chosen_kind, source_ref, reason, replacement_selections)

    return _remove_selected_counter(host, actor, card, chosen_kind, source_ref, replacement_selections)


def _auto_noop_intent(
    *,
    actor: str,
    target: str | None,
    source_ref: str,
    target_scope: str,
    counter_kind: str | None,
    optional: bool,
    reason: str,
    auto_reason: str,
) -> Any:
    from ..semantic_choices.model import automatic_preparation
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    return automatic_preparation(
        reason=auto_reason,
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect={
                "op": OPERATION,
                "schema_version": VERSION,
                "target": target,
                "source": source_ref,
                "target_scope": target_scope,
                "counter_kind": counter_kind,
                "optional": optional,
                BOUND_KIND_FIELD: None,
                BOUND_ACTION_FIELD: ACTION_NOOP,
            },
            reason=reason,
        ),
    )


def prepare_adjust_time_counter_choice(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Offer counter-kind (when ambiguous) and add/remove(/decline) semantic choices."""
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        requested_preparation,
    )

    decoded, reason, frozen_selections = _decode_adjustment_request(effect, context)

    target = decoded["target"]
    source_ref = decoded["source"]
    target_scope = decoded["target_scope"]
    counter_kind = decoded["counter_kind"]
    optional = decoded["optional"]
    preselected_kind = decoded["counter_kind_choice"]

    if target is None:
        if frozen_selections:
            raise SemanticChoiceError(
                "A fizzled counter adjustment cannot carry placement replacements"
            )
        return _auto_noop_intent(
            actor=context.actor,
            target=None,
            source_ref=source_ref,
            target_scope=target_scope,
            counter_kind=counter_kind,
            optional=optional,
            reason=reason,
            auto_reason="no legal target for counter adjustment",
        )

    card = _find_card_by_ref(host, target)
    if not _is_live_legal_target(host, card, actor=context.actor, target_scope=target_scope):
        return _auto_noop_intent(
            actor=context.actor,
            target=target,
            source_ref=source_ref,
            target_scope=target_scope,
            counter_kind=counter_kind,
            optional=optional,
            reason=reason,
            auto_reason="target is no longer a legal permanent or suspended card",
        )

    kinds = eligible_counter_kinds(card, counter_kind=counter_kind)
    if not kinds:
        return _auto_noop_intent(
            actor=context.actor,
            target=card.ref,
            source_ref=source_ref,
            target_scope=target_scope,
            counter_kind=counter_kind,
            optional=optional,
            reason=reason,
            auto_reason="target has no eligible counters to adjust",
        )

    legal_actions = _legal_actions_for_spec(optional=optional)

    if preselected_kind is not None:
        if preselected_kind not in kinds:
            raise SemanticChoiceError(
                f"Preselected counter kind {preselected_kind!r} is not on {card.ref!r}"
            )
        chosen_kind: str | None = preselected_kind
    elif len(kinds) == 1:
        chosen_kind = kinds[0]
    else:
        chosen_kind = None

    if chosen_kind is None:
        continuation = FrozenMap(
            {
                "op": OPERATION,
                "schema_version": VERSION,
                "target": card.ref,
                "source": source_ref,
                "target_scope": target_scope,
                "counter_kind": counter_kind,
                "optional": optional,
                "_choice_actor": context.actor,
                "_reason": reason,
                "_stage": "choose_kind",
                "_counter_kinds": kinds,
                "_legal_actions": legal_actions,
                BOUND_KIND_FIELD: None,
                REPLACEMENT_SELECTIONS_FIELD: frozen_selections,
            }
        )
        return requested_preparation(
            prompt=f"Choose a counter kind on {card.ref} to add or remove.",
            choice=ScalarChoice(
                field_name=CHOICE_KIND_FIELD,
                legal_values=kinds,
            ),
            public_context=FrozenMap(
                {
                    "operation": OPERATION,
                    "stage": "choose_kind",
                    "target": card.ref,
                    "counter_kinds": list(kinds),
                }
            ),
            continuation_effect=continuation,
        )

    continuation = FrozenMap(
        {
            "op": OPERATION,
            "schema_version": VERSION,
            "target": card.ref,
            "source": source_ref,
            "target_scope": target_scope,
            "counter_kind": counter_kind,
            "optional": optional,
            "_choice_actor": context.actor,
            "_reason": reason,
            "_stage": "choose_action",
            "_counter_kinds": kinds,
            "_legal_actions": legal_actions,
            BOUND_KIND_FIELD: chosen_kind,
            REPLACEMENT_SELECTIONS_FIELD: frozen_selections,
        }
    )
    prompt = (
        f"You may choose 'add' to put another {chosen_kind} counter on {card.ref}, "
        f"'remove' to remove a {chosen_kind} counter from it, or 'decline'."
        if optional
        else f"Choose 'add' to put another {chosen_kind} counter on {card.ref} "
        f"or 'remove' to remove a {chosen_kind} counter from it."
    )
    return requested_preparation(
        prompt=prompt,
        choice=ScalarChoice(
            field_name=CHOICE_ACTION_FIELD,
            legal_values=legal_actions,
        ),
        public_context=FrozenMap(
            {
                "operation": OPERATION,
                "stage": "choose_action",
                "target": card.ref,
                "counter_kind": chosen_kind,
                "optional": optional,
                "legal_actions": list(legal_actions),
            }
        ),
        continuation_effect=continuation,
    )


def complete_adjust_time_counter_choice(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the player's counter-kind or add/remove(/decline) choice."""
    from ..semantic_choices.model import (
        SemanticChoiceCompletion,
        SemanticChoiceError,
        intent_completion,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    del host
    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Adjust time counter choice response must be a mapping")
    eff = continuation.effect
    if set(eff) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Adjust time counter choice continuation is malformed")
    actor = eff["_choice_actor"]
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("Adjust time counter choice actor is no longer active")
    stage = eff["_stage"]
    kinds = tuple(eff["_counter_kinds"])
    legal_actions = tuple(eff["_legal_actions"])
    selections = tuple(thaw_value(v) for v in eff[REPLACEMENT_SELECTIONS_FIELD])

    if stage == "choose_kind":
        if set(response) - {"action_id", "action", "choice_schema"} != {CHOICE_KIND_FIELD}:
            raise SemanticChoiceError(
                f"Response must contain only {CHOICE_KIND_FIELD!r}"
            )
        raw_kind = response[CHOICE_KIND_FIELD]
        if type(raw_kind) is not str or not raw_kind.strip():
            raise SemanticChoiceError("Chosen counter kind must be a nonempty string")
        chosen_kind = normalized_counter_name(raw_kind)
        if chosen_kind not in kinds:
            raise SemanticChoiceError(
                f"Counter kind {chosen_kind!r} is not among the snapshotted kinds"
            )
        next_effect: dict[str, Any] = {
            "op": OPERATION,
            "schema_version": VERSION,
            "target": eff["target"],
            "source": eff["source"],
            "target_scope": eff["target_scope"],
            "counter_kind": eff["counter_kind"],
            "optional": eff["optional"],
            BOUND_KIND_FIELD: chosen_kind,
            REASON_FIELD: eff["_reason"],
        }
        if selections:
            next_effect[REPLACEMENT_SELECTIONS_FIELD] = selections
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(next_effect),))

    if stage == "choose_action":
        if set(response) - {"action_id", "action", "choice_schema"} != {CHOICE_ACTION_FIELD}:
            raise SemanticChoiceError(
                f"Response must contain only {CHOICE_ACTION_FIELD!r}"
            )
        chosen_action = response[CHOICE_ACTION_FIELD]
        if type(chosen_action) is not str or chosen_action not in legal_actions:
            raise SemanticChoiceError(
                f"Counter adjustment action must be one of {legal_actions!r}"
            )
        domain_effect: dict[str, Any] = {
            "op": OPERATION,
            "schema_version": VERSION,
            "target": eff["target"],
            "source": eff["source"],
            "target_scope": eff["target_scope"],
            "counter_kind": eff["counter_kind"],
            "optional": eff["optional"],
            BOUND_KIND_FIELD: eff[BOUND_KIND_FIELD],
            BOUND_ACTION_FIELD: chosen_action,
        }
        if selections:
            domain_effect[REPLACEMENT_SELECTIONS_FIELD] = selections
        return intent_completion(
            intent=DomainEffectIntent(
                actor=actor,
                operation=OPERATION,
                effect=domain_effect,
                reason=eff["_reason"],
            )
        )

    raise SemanticChoiceError(f"Unknown adjust time counter choice stage: {stage!r}")


@dataclass(frozen=True, slots=True)
class AdjustTimeCounterChoiceChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.counter.adjust-time-counter-choice.v1"
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 115.1",
        "CR 115.6",
        "CR 122.1",
        "CR 122.6",
        "CR 608.2b",
        "CR 608.2c",
        "CR 614.1",
        "CR 616.1",
        "CR 702.62b",
    )
    capability_dependencies: tuple[str, ...] = (
        "counter.placement.quantity_replacement",
        "counter.producer.fixed_effect",
        "counter.removal.fixed_effect",
        "target.revalidate_resolution",
        "trigger.placement.apnap",
        "zone.change.destination_replacement",
        "zone.move.fixed_public_set",
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "schema_version",
        "target",
        "source",
        "target_scope",
        "counter_kind",
        "optional",
        "_choice_actor",
        "_reason",
        "_stage",
        "_counter_kinds",
        "_legal_actions",
        BOUND_KIND_FIELD,
        REPLACEMENT_SELECTIONS_FIELD,
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "target",
        "stage",
        "counter_kind",
        "counter_kinds",
        "optional",
        "legal_actions",
    )
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "resolve_adjust_time_counter_choice",
    )
    replay_fixture: str = "adjust-time-counter-choice"
    test_modules: tuple[str, ...] = ("tests.test_adjust_time_counter_choice_e2e",)

    def prepare_with_host(
        self, host: Any, effect: Mapping[str, Any], context: Any
    ) -> Any:
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_adjust_time_counter_choice(host, clean, context)

    def complete_with_host(
        self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        return complete_adjust_time_counter_choice(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError(
                "Adjust time counter choice requires a live host context"
            )
        return self.prepare_with_host(host, effect, context)

    def complete(
        self, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError(
                "Adjust time counter choice requires a live host context"
            )
        return self.complete_with_host(host, continuation, response, query)


__all__ = [
    "ACTION_ADD",
    "ACTION_DECLINE",
    "ACTION_NOOP",
    "ACTION_REMOVE",
    "ACTIVATED_TEMPLATE_ID",
    "ACTIVE_ZONE_ACTIVATED",
    "ACTIVE_ZONE_SPELL",
    "BOUND_ACTION_FIELD",
    "BOUND_KIND_FIELD",
    "CHOICE_ACTION_FIELD",
    "CHOICE_KIND_FIELD",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT_ACTIVATED",
    "EVENT_CODE",
    "EVENT_SPELL",
    "FIELD",
    "MANDATORY_ACTIONS",
    "MECHANIC",
    "OPERATION",
    "OPTIONAL_ACTIONS",
    "PREDICATE_ANY",
    "PREDICATE_OWN",
    "REASON_FIELD",
    "REPLACEMENT_SELECTIONS_FIELD",
    "SPELL_TEMPLATE_ID",
    "TARGET_PREDICATES",
    "TARGET_SCOPE_ANY",
    "TARGET_SCOPE_OWN",
    "VALID_TARGET_SCOPES",
    "VERSION",
    "AdjustTimeCounterChoiceChoiceHandler",
    "AdjustTimeCounterChoiceSpec",
    "adjust_time_counter_choice_effect",
    "adjust_time_counter_choice_node_capabilities",
    "adjust_time_counter_choice_runtime_dependencies",
    "adjust_time_counter_choice_target_schema",
    "complete_adjust_time_counter_choice",
    "decode_adjust_time_counter_choice",
    "eligible_counter_kinds",
    "matches_adjust_time_counter_target",
    "prepare_adjust_time_counter_choice",
    "resolve_adjust_time_counter_choice",
]


def _chosen_adjustment_kind(card, counter_action, kinds, normalized_choice):
    if not kinds:
        raise GameRuleError(
            f"Target {card.ref!r} has no eligible counters for {counter_action!r}"
        )
    if normalized_choice is None:
        if len(kinds) != 1:
            raise GameRuleError(
                "A counter kind must be chosen when target has multiple eligible counter kinds"
            )
        chosen_kind = kinds[0]
    else:
        if normalized_choice not in kinds:
            raise GameRuleError(
                f"Chosen counter kind {normalized_choice!r} is not eligible on {card.ref!r}"
            )
        chosen_kind = normalized_choice
    return chosen_kind


def _add_selected_counter(host, actor, card, chosen_kind, source_ref, reason, replacement_selections):
    try:
        prepared = prepare_counter_placements(
            host,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=card.object_id,
                    counter_name=chosen_kind,
                    amount=1,
                    placing_player=actor,
                    source_ref=source_ref,
                    effect_generated=True,
                ),
            ),
            selections=tuple(thaw_value(v) for v in replacement_selections),
        )
        results = commit_prepared_counter_placements(
            host,
            prepared,
            reason=reason,
        )
    except CounterPlacementError as exc:
        raise GameRuleError(str(exc)) from exc
    delta = sum(result.placed for result in results)
    changed = (card.object_id,) if delta != 0 else ()
    _log_outcome(
        host,
        actor,
        f"{actor} put a {chosen_kind} counter on {card.ref}.",
        target=card.ref,
        source_ref=source_ref,
        counter_kind=chosen_kind,
        action=ACTION_ADD,
        delta=delta,
        fizzled=False,
        changed_objects=changed,
    )
    return {
        "fizzled": False,
        "target": card.ref,
        "counter_kind": chosen_kind,
        "action": ACTION_ADD,
        "delta": delta,
        "skipped_prohibited": False,
    }


def _remove_selected_counter(host, actor, card, chosen_kind, source_ref, replacement_selections):
    if replacement_selections:
        raise GameRuleError(
            "Cannot supply placement replacement selections when removing a counter"
        )
    if removal_prohibited(host, card, chosen_kind):
        _log_outcome(
            host,
            actor,
            f"{actor} could not remove a {chosen_kind} counter from {card.ref} (prohibited).",
            target=card.ref,
            source_ref=source_ref,
            counter_kind=chosen_kind,
            action=ACTION_REMOVE,
            delta=0,
            fizzled=False,
            skipped_prohibited=True,
        )
        return {
            "fizzled": False,
            "target": card.ref,
            "counter_kind": chosen_kind,
            "action": ACTION_REMOVE,
            "delta": 0,
            "skipped_prohibited": True,
        }
    try:
        removal_plan = plan_counter_removal_effect(
            host,
            CounterRemoval(
                object_id=card.object_id,
                counter_name=chosen_kind,
                amount=1,
                expected_zone=card.zone,
                expected_logical_object_id=card.logical_object_id,
            ),
        )
        removal_result = commit_counter_removal_effect(host, removal_plan, actor=actor)
    except CounterRemovalError as exc:
        raise GameRuleError(str(exc)) from exc
    delta = -int(removal_result.removed)
    changed = (card.object_id,) if delta != 0 else ()
    _log_outcome(
        host,
        actor,
        f"{actor} removed a {chosen_kind} counter from {card.ref}.",
        target=card.ref,
        source_ref=source_ref,
        counter_kind=chosen_kind,
        action=ACTION_REMOVE,
        delta=delta,
        fizzled=False,
        changed_objects=changed,
    )
    return {
        "fizzled": False,
        "target": card.ref,
        "counter_kind": chosen_kind,
        "action": ACTION_REMOVE,
        "delta": delta,
        "skipped_prohibited": False,
    }


def _decode_adjustment_request(effect, context):
    from ..semantic_choices.model import SemanticChoiceError
    try:
        decoded = decode_adjust_time_counter_choice(effect, bound=True)
    except (TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    reason = effect.get(REASON_FIELD) or getattr(context, "stack_label", None) or OPERATION
    if type(reason) is not str or not reason:
        raise SemanticChoiceError("Adjust time counter choice reason must be nonempty")
    raw_selections = effect.get(REPLACEMENT_SELECTIONS_FIELD, ())
    if raw_selections is None:
        raw_selections = ()
    if not isinstance(raw_selections, (list, tuple)):
        raise SemanticChoiceError("Replacement selections must be an array")
    frozen_selections = tuple(thaw_value(v) for v in raw_selections)
    return decoded, reason, frozen_selections
