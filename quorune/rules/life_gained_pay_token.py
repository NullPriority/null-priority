"""Neutral runtime and capability helper for end-step intervening-if pay-X-life token creation.

CR 107.1b, 111.3, 119.4, 603.4, 608.2a, 608.2c:
"At the beginning of your end step, if you gained life this turn, you may pay X life,
where X is the amount of life you gained this turn. If you do, create an X/X black
Demon creature token with flying."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..continuous_conditions import FIXED_PUBLIC_STATE_INTERVENING_COVERAGE
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key
from .life_gained_target_reanimation import end_step_life_gained_condition


FIELD = "life_gained_pay_token_version"
VERSION = 1
SPEC_FIELD = "life_gained_pay_token"
OPERATION = "life_gained_pay_token"
CAPABILITY = "trigger.end_step.life_gained_pay_x_life_token"
MECHANIC = "life-gained-pay-x-life-token"
TEMPLATE = "end-step-life-gained-pay-x-life-token-v1"

DEPENDENCIES = (
    CAPABILITY,
    "trigger.condition.fixed_public_state",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "condition.history.fixed_public_query",
    "effect.choice.optional_fixed",
    "token.creation.fixed_definition",
    "token.creation.quantity_replacement",
)

WUBRG_ORDER: tuple[str, ...] = ("W", "U", "B", "R", "G")
COLOR_WORD_TO_CODE: dict[str, str] = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}
SUPPORTED_KEYWORDS: dict[str, str] = {
    "deathtouch": "Deathtouch",
    "first strike": "First Strike",
    "flying": "Flying",
    "haste": "Haste",
    "lifelink": "Lifelink",
    "menace": "Menace",
    "reach": "Reach",
    "trample": "Trample",
    "vigilance": "Vigilance",
}
_RESERVED_SUBTYPE_WORDS = frozenset({
    "and",
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "kindred",
    "land",
    "legendary",
    "or",
    "planeswalker",
    "snow",
    "tapped",
    "token",
    "tribal",
    "with",
})
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "colors", "subtypes", "keywords"})


def _normalize_colors(colors: Any) -> tuple[str, ...]:
    if not isinstance(colors, (list, tuple)) or not colors:
        raise ValueError("Token colors must be a nonempty sequence of WUBRG codes")
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in colors:
        if type(raw) is not str or raw not in WUBRG_ORDER:
            raise ValueError(f"Unsupported token color code: {raw!r}")
        if raw in seen:
            raise ValueError(f"Duplicate token color code: {raw!r}")
        seen.add(raw)
        normalized.append(raw)
    ordered = tuple(code for code in WUBRG_ORDER if code in seen)
    if tuple(normalized) != ordered:
        raise ValueError("Token colors must follow canonical WUBRG order")
    return ordered


def _normalize_subtypes(subtypes: Any) -> tuple[str, ...]:
    if not isinstance(subtypes, (list, tuple)) or not subtypes:
        raise ValueError("Token subtypes must be a nonempty sequence of strings")
    result: list[str] = []
    seen: set[str] = set()
    for raw in subtypes:
        if type(raw) is not str or not raw.isalpha() or not raw[0].isupper() or not raw[1:].islower():
            raise ValueError(f"Invalid creature subtype for token definition: {raw!r}")
        lowered = raw.casefold()
        if lowered in _RESERVED_SUBTYPE_WORDS:
            raise ValueError(f"Reserved word is not a valid creature subtype: {raw!r}")
        if lowered in seen:
            raise ValueError(f"Duplicate creature subtype in token definition: {raw!r}")
        seen.add(lowered)
        result.append(raw)
    return tuple(result)


def _normalize_keywords(keywords: Any) -> tuple[str, ...]:
    if not isinstance(keywords, (list, tuple)):
        raise ValueError("Token keywords must be a sequence of strings")
    allowed_canonical = frozenset(SUPPORTED_KEYWORDS.values())
    result: list[str] = []
    seen: set[str] = set()
    for raw in keywords:
        if type(raw) is not str or raw not in allowed_canonical:
            raise ValueError(f"Unsupported token keyword: {raw!r}")
        if raw in seen:
            raise ValueError(f"Duplicate token keyword: {raw!r}")
        seen.add(raw)
        result.append(raw)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class LifeGainedPayTokenSpec:
    """Closed specification for an optional pay-X-life X/X creature token definition."""

    controller: str = "$controller"
    colors: tuple[str, ...] = ("B",)
    subtypes: tuple[str, ...] = ("Demon",)
    keywords: tuple[str, ...] = ("Flying",)

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Life-gained pay-token controller must be a nonempty string")
        object.__setattr__(self, "colors", _normalize_colors(self.colors))
        object.__setattr__(self, "subtypes", _normalize_subtypes(self.subtypes))
        object.__setattr__(self, "keywords", _normalize_keywords(self.keywords))

    @property
    def token_name(self) -> str:
        return " ".join(self.subtypes)

    def token_characteristics(self, amount: int) -> dict[str, Any]:
        if type(amount) is not int or amount < 0:
            raise ValueError("Token power/toughness must be a nonnegative integer")
        return {
            "type_line": f"Creature \u2014 {self.token_name}",
            "colors": list(self.colors),
            "power": str(amount),
            "toughness": str(amount),
            "keywords": list(self.keywords),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "colors": list(self.colors),
            "subtypes": list(self.subtypes),
            "keywords": list(self.keywords),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> LifeGainedPayTokenSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Life-gained pay-token spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Life-gained pay-token spec has invalid keys")
        return cls(
            controller=data["controller"],
            colors=tuple(data["colors"]) if isinstance(data["colors"], (list, tuple)) else data["colors"],
            subtypes=tuple(data["subtypes"]) if isinstance(data["subtypes"], (list, tuple)) else data["subtypes"],
            keywords=tuple(data["keywords"]) if isinstance(data["keywords"], (list, tuple)) else data["keywords"],
        )


@dataclass(frozen=True, slots=True)
class LifeGainedPayTokenResult:
    """Committed outcome of resolving one end-step life-gained pay-X-life token instruction."""

    life_gained: int
    paid: bool
    life_paid: int
    life_lost: int
    declined: bool
    intervening_if_failed: bool
    cannot_pay: bool
    tokens_created: tuple[str, ...]
    token_power: int | None
    token_toughness: int | None


def life_gained_pay_token_event_condition() -> dict[str, Any]:
    """Return the canonical controller end-step intervening-if life-gained trigger condition."""
    return end_step_life_gained_condition(each=False)


def life_gained_pay_token_effect(
    *,
    controller: str = "$controller",
    colors: Sequence[str] = ("B",),
    subtypes: Sequence[str] = ("Demon",),
    keywords: Sequence[str] = ("Flying",),
) -> dict[str, Any]:
    """Build the closed effect dict for an end-step life-gained pay-X-life token instruction."""
    spec = LifeGainedPayTokenSpec(
        controller=controller,
        colors=tuple(colors),
        subtypes=tuple(subtypes),
        keywords=tuple(keywords),
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_life_gained_pay_token_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> LifeGainedPayTokenSpec:
    """Validate and decode one closed life-gained pay-X-life token effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Life-gained pay-token effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Life-gained pay-token effect has an invalid shape or version")
    spec = LifeGainedPayTokenSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Life-gained pay-token effect controller does not match expected controller")
    return spec


def life_gained_pay_token_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_life_gained_pay_token_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    coverage = getattr(program, "coverage", ()) or ()
    condition = getattr(program, "event_condition", None)
    return (
        event == "step.begin"
        and active_zone == "battlefield"
        and FIXED_PUBLIC_STATE_INTERVENING_COVERAGE in coverage
        and FrozenMap(condition or {}) == FrozenMap(life_gained_pay_token_event_condition())
    )


def life_gained_pay_token_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = life_gained_pay_token_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Life-gained pay-token requires its exact untargeted battlefield end-step intervening-if trigger program"
        )
    return required


def life_gained_this_turn(state_or_host: Any, seat: str) -> int:
    """Return total life gained by ``seat`` this turn using the canonical turn-history reader."""
    from ..semantic_runtime.draw_library_08_runtime import player_life_gained_this_turn

    return player_life_gained_this_turn(state_or_host, seat)


def intervening_if_matches(state_or_host: Any, seat: str) -> bool:
    """CR 603.4: return True iff ``seat`` has gained a positive amount of life this turn."""
    return life_gained_this_turn(state_or_host, seat) > 0


def can_pay_life_amount(host: Any, player: str, amount: int) -> bool:
    """CR 119.4: check whether ``player`` may legally pay ``amount`` life without mutating state."""
    from ..life_state import LifeStateError, prepare_life_payment

    if type(amount) is not int or amount < 0:
        return False
    try:
        prepare_life_payment(host, player, amount)
    except LifeStateError:
        return False
    return True


def _effective_source_ref(
    *,
    source_card: Any | None = None,
    source_ref: str | None = None,
) -> str | None:
    if source_ref is not None:
        return source_ref
    if source_card is not None:
        return getattr(source_card, "ref", None)
    return None


def resolve_life_gained_pay_token(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    pay: bool,
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    token_replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
    stack_item: Any | None = None,
) -> LifeGainedPayTokenResult:
    """Resolve one end-step intervening-if pay-X-life X/X token instruction.

    Guarantees:
    - Wrong actor, malformed effect, or non-bool ``pay`` fail closed with ``GameRuleError``
      BEFORE any state mutation.
    - Intervening-if rechecked at resolution (CR 603.4 / 608.2a): ``life_gained <= 0`` is a
      clean no-op (no life paid, no token created).
    - Decline (``pay=False``) is a clean no-op (no life paid, no token created).
    - Accept (``pay=True``) validates affordability and prohibitions via canonical
      ``prepare_life_payment`` before mutation (raises ``GameRuleError`` if life < X or
      payment is prohibited, leaving state hash unchanged), commits via
      ``commit_life_payment``, and creates the generalized X/X token via canonical
      ``host.create_token`` (preserving token replacement effects).
    """
    from ..errors import GameRuleError
    from ..life_state import LifeStateError, commit_life_payment, prepare_life_payment

    del source_object_id
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Life-gained pay-token requires an active acting player")
    if type(pay) is not bool:
        raise GameRuleError("Life-gained pay-token decision must be a boolean")

    try:
        spec = parse_life_gained_pay_token_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve life-gained pay-token")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    gained = life_gained_this_turn(host, actor)
    if gained <= 0:
        return LifeGainedPayTokenResult(
            life_gained=0,
            paid=False,
            life_paid=0,
            life_lost=0,
            declined=False,
            intervening_if_failed=True,
            cannot_pay=False,
            tokens_created=(),
            token_power=None,
            token_toughness=None,
        )

    if not pay:
        return LifeGainedPayTokenResult(
            life_gained=gained,
            paid=False,
            life_paid=0,
            life_lost=0,
            declined=True,
            intervening_if_failed=False,
            cannot_pay=False,
            tokens_created=(),
            token_power=None,
            token_toughness=None,
        )

    try:
        prepared = prepare_life_payment(host, actor, gained)
    except LifeStateError as exc:
        raise GameRuleError(str(exc)) from exc

    effective_ref = _effective_source_ref(source_card=source_card, source_ref=source_ref)
    if effective_ref is None and stack_item is not None:
        effective_ref = getattr(stack_item, "ref", None)
    transition = commit_life_payment(host, prepared, source_ref=effective_ref)
    created = tuple(
        host.create_token(
            actor,
            name=spec.token_name,
            quantity=1,
            characteristics=spec.token_characteristics(gained),
            reason=reason,
            replacement_selections=token_replacement_selections,
        )
    )
    return LifeGainedPayTokenResult(
        life_gained=gained,
        paid=True,
        life_paid=prepared.amount,
        life_lost=transition.before - transition.after,
        declined=False,
        intervening_if_failed=False,
        cannot_pay=False,
        tokens_created=created,
        token_power=gained,
        token_toughness=gained,
    )


def _query_host(query: Any) -> Any | None:
    host = getattr(query, "host", None)
    if host is not None and hasattr(host, "state"):
        return host
    if hasattr(query, "state") and hasattr(query.state, "players"):
        return query
    return None


def _query_can_pay(query: Any, actor: str, amount: int) -> bool:
    host = _query_host(query)
    if host is not None:
        return can_pay_life_amount(host, actor, amount)
    state = getattr(query, "state", None)
    player = getattr(state, "players", {}).get(actor) if state is not None else None
    if player is None:
        return False
    return player.life >= amount


def prepare_life_gained_pay_token(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the optional pay-X-life decision when intervening-if holds and life is payable."""
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        spec = parse_life_gained_pay_token_effect(effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    gained = life_gained_this_turn(context.query, context.actor)
    if gained <= 0:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="no life gained this turn",
        )
    if not _query_can_pay(context.query, context.actor, gained):
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="cannot pay X life",
        )
    source_ref = getattr(context.source, "zone_object_ref", None) if context.source is not None else None
    return requested_preparation(
        prompt=f"Pay {gained} life to create a {gained}/{gained} {spec.token_name} creature token?",
        choice=ScalarChoice(
            field_name="accept",
            legal_values=(False, True),
            value_type="boolean",
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": effect["op"],
            "life_gained": gained,
        }),
        continuation_effect=FrozenMap({
            **dict(effect),
            "_choice_actor": context.actor,
            "_stack_label": context.stack_label,
            "_source_ref": source_ref,
            "_life_gained": gained,
        }),
    )


def complete_life_gained_pay_token(continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
    """Validate the player's sealed accept/decline choice and emit the domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    expected_keys = {
        "op",
        FIELD,
        SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_ref",
        "_life_gained",
    }
    if set(effect) != expected_keys:
        raise SemanticChoiceError("Life-gained pay-token continuation is malformed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Life-gained pay-token actor is no longer active")
    parse_life_gained_pay_token_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
        expected_controller="$controller",
    )
    accept = response.get("accept")
    if type(accept) is not bool:
        raise SemanticChoiceError("Life-gained pay-token choice must be a boolean")
    gained = life_gained_this_turn(query, actor)
    if gained <= 0:
        return SemanticChoiceCompletion()
    if not accept:
        return SemanticChoiceCompletion()
    if not _query_can_pay(query, actor, gained):
        raise SemanticChoiceError("Cannot pay more life than currently available or payment is prohibited")
    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "pay": True,
        "source_ref": effect["_source_ref"],
    }
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect=domain_effect,
            reason=effect["_stack_label"],
        ),
    )


__all__ = [
    "CAPABILITY",
    "COLOR_WORD_TO_CODE",
    "DEPENDENCIES",
    "FIELD",
    "LifeGainedPayTokenResult",
    "LifeGainedPayTokenSpec",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "SUPPORTED_KEYWORDS",
    "TEMPLATE",
    "VERSION",
    "WUBRG_ORDER",
    "can_pay_life_amount",
    "complete_life_gained_pay_token",
    "intervening_if_matches",
    "life_gained_pay_token_effect",
    "life_gained_pay_token_event_condition",
    "life_gained_pay_token_node_capabilities",
    "life_gained_pay_token_runtime_dependencies",
    "life_gained_this_turn",
    "parse_life_gained_pay_token_effect",
    "prepare_life_gained_pay_token",
    "resolve_life_gained_pay_token",
]
