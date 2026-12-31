"""Neutral owner for optional free instant-or-sorcery hand casts on attack triggers.

CR 118.9, 118.9a, 118.9c, 118.9d, 508.3a, 601.2, 608.2g:
"Whenever this creature attacks, you may cast an instant or sorcery spell from
your hand without paying its mana cost."
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..characteristic_evaluation import type_parts
from ..discover_model import discover_options_fingerprint
from ..errors import GameRuleError, StateInvariantError
from ..replacement.immutable import FrozenMap, thaw_value
from .casting.characteristic_methods import characteristic_cast_view
from .casting.face_queries import prospective_cast_card
from .effect_shape_walkers import contains_nested_key, nested_effects
from .option_pairs_common import fingerprinted_cast_option_pairs
from .resolving_cast_payments import commit_resolving_cast


FIELD = "free_hand_spell_attack"
VERSION = 1
OPERATION = "free_hand_spell_attack"
MECHANIC = "free-hand-instant-or-sorcery-attack"
TEMPLATE = "attack-free-hand-instant-or-sorcery-cast-v1"
EVENT = "creature.attacks"
ACTIVE_ZONE = "battlefield"
VARIANT = "source_attacks"
SOURCE_ATTACK_CONDITION = FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})
ALLOWED_SPELL_TYPES = frozenset({"instant", "sorcery"})
DEFAULT_SPELL_TYPES: tuple[str, ...] = ("instant", "sorcery")
CORE_MECHANICS: tuple[str, ...] = (MECHANIC,)

# Reuses existing trusted capabilities (no new capability ID required).
DEPENDENCIES: tuple[str, ...] = (
    "casting.resolution.fixed_bounded_hand",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

_ALLOWED_SPEC_KEYS = frozenset({"schema_version", "spell_types", "origin", "optional"})
_ALLOWED_EFFECT_KEYS = frozenset({"op", "player", FIELD})
_CONTINUATION_KEYS = frozenset({"op", "player", FIELD, "_options_fingerprint"})
_DISALLOWED_RESPONSE_KEYS = frozenset({"free", "payment_id", "resolving_payment", "mana_cost"})
_ALLOWED_DOMAIN_KEYS = frozenset({
    "op",
    "schema_version",
    "stack_ref",
    "spec",
    "options_fingerprint",
    "cast",
})
_OPTIONAL_DOMAIN_KEYS = frozenset({"replacement_selections"})
_DISALLOWED_COVERAGE = frozenset({"one_or_more_event_batch", "intervening_condition"})


@dataclass(frozen=True, slots=True)
class FreeHandSpellAttackSpec:
    """Closed permission to cast one eligible spell from hand without paying its mana cost."""

    spell_types: tuple[str, ...] = DEFAULT_SPELL_TYPES
    origin: str = "hand"
    optional: bool = True
    schema_version: int = VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != VERSION:
            raise ValueError("Free hand spell attack requires schema version 1")
        if self.origin != "hand":
            raise ValueError("Free hand spell attack permits casting only from hand")
        if type(self.optional) is not bool or self.optional is not True:
            raise ValueError("Free hand spell attack requires an optional cast permission")
        types = self.spell_types
        if (
            type(types) is not tuple
            or not types
            or any(type(card_type) is not str for card_type in types)
            or types != tuple(sorted(set(types)))
            or not set(types) <= ALLOWED_SPELL_TYPES
        ):
            raise ValueError("Free hand spell attack requires canonical instant/sorcery spell types")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "spell_types": list(self.spell_types),
            "origin": self.origin,
            "optional": self.optional,
        }

    @classmethod
    def from_dict(cls, value: Any) -> FreeHandSpellAttackSpec:
        if not isinstance(value, Mapping):
            raise ValueError("Free hand spell attack spec must be a mapping")
        raw = thaw_value(value)
        if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Free hand spell attack spec has missing or unknown fields")
        spell_types = raw["spell_types"]
        if not isinstance(spell_types, (list, tuple)):
            raise ValueError("Free hand spell attack spell_types must be a sequence")
        return cls(
            spell_types=tuple(spell_types),
            origin=raw["origin"],
            optional=raw["optional"],
            schema_version=raw["schema_version"],
        )

    def effect(self, *, player: str = "$controller") -> dict[str, Any]:
        if type(player) is not str or not player:
            raise ValueError("Free hand spell attack player must be a nonempty string")
        return {
            "op": "choose_objects",
            "player": player,
            FIELD: self.to_dict(),
        }

    @classmethod
    def from_effect(cls, effect: Any, *, actor: str = "$controller") -> FreeHandSpellAttackSpec:
        if not isinstance(effect, Mapping):
            raise ValueError("Free hand spell attack effect must be a mapping")
        raw = thaw_value(effect)
        if (
            not isinstance(raw, Mapping)
            or set(raw) != _ALLOWED_EFFECT_KEYS
            or raw.get("op") != "choose_objects"
            or raw.get("player") != actor
        ):
            raise ValueError("Free hand spell attack requires one complete controller instruction")
        return cls.from_dict(raw[FIELD])


def free_hand_spell_attack_effect(
    *,
    spell_types: tuple[str, ...] = DEFAULT_SPELL_TYPES,
    player: str = "$controller",
) -> dict[str, Any]:
    """Build the canonical closed effect dict for an attack free hand spell cast."""
    return FreeHandSpellAttackSpec(spell_types=spell_types).effect(player=player)


def is_free_hand_spell_attack_effect(effect: Any) -> bool:
    """True iff ``effect`` carries the free-hand-spell-attack marker."""
    return isinstance(effect, Mapping) and FIELD in effect


def free_hand_spell_attack_node_capabilities(
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return reused capability dependencies iff effects/schema/mechanics match exactly."""
    del mechanic_ids
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        spec = FreeHandSpellAttackSpec.from_effect(effects[0], actor="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    if spec.spell_types != DEFAULT_SPELL_TYPES:
        return ()
    return DEPENDENCIES


def is_free_hand_spell_attack_program(program: Any) -> bool:
    """True iff ``program`` is a closed free-hand instant-or-sorcery attack trigger."""
    if program is None:
        return False
    try:
        return bool(free_hand_spell_attack_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError):
        return False


def free_hand_spell_attack_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for a matching attack trigger program."""
    effects = tuple(getattr(program, "effects", ()) or ())
    handlers = tuple(getattr(program, "handlers", ()) or ())
    if not contains_nested_key((effects, handlers), FIELD):
        return ()
    marked = tuple(
        effect
        for effect in nested_effects((*effects, *handlers))
        if is_free_hand_spell_attack_effect(effect)
    )
    if (
        len(marked) != 1
        or effects != marked
        or handlers
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "destination", None) is not None
    ):
        raise ValueError(
            "Free hand spell attack requires one untargeted effect without costs or handlers"
        )
    required = free_hand_spell_attack_node_capabilities(effects, None)
    coverage = set(getattr(program, "coverage", ()) or ())
    event_condition = FrozenMap(thaw_value(getattr(program, "event_condition", None)) or {})
    if (
        not required
        or (getattr(program, "event", None), getattr(program, "active_zone", None))
        != (EVENT, ACTIVE_ZONE)
        or event_condition != SOURCE_ATTACK_CONDITION
        or not {MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE} <= coverage
        or _DISALLOWED_COVERAGE.intersection(coverage)
    ):
        raise ValueError(
            "Free hand spell attack requires its exact source attack trigger contract"
        )
    return required


def _live_resolving_item(host: Any, actor: str, stack_ref: str, *, spec: FreeHandSpellAttackSpec) -> Any:
    item = next((row for row in host.state.stack if row.ref == stack_ref), None)
    if (
        item is None
        or item.controller != actor
        or actor not in host.active_seats
        or not item.context.get("currently_resolving")
    ):
        raise GameRuleError("The free hand spell cast lost its original resolution")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = free_hand_spell_attack_runtime_dependencies(program) if program is not None else ()
        if (
            not required
            or FreeHandSpellAttackSpec.from_effect(program.effects[0]) != spec
            or not set(required) <= set(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind != "triggered_ability"
            or item.targets
            or item.context.get("event") != EVENT
        ):
            raise ValueError("The free hand spell cast lost its original trusted attack trigger")
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return item


def _permits_proposed_spell(spec: FreeHandSpellAttackSpec, effective: Mapping[str, Any]) -> bool:
    types, _, _ = type_parts(effective["type_line"])
    return bool(types.intersection(spec.spell_types))


def _permission_from_effect(effect: Mapping[str, Any], *, actor: str) -> FreeHandSpellAttackSpec:
    instruction = {
        key: value
        for key, value in effect.items()
        if key != "_options_fingerprint"
    }
    return FreeHandSpellAttackSpec.from_effect(instruction, actor=actor)


def free_hand_spell_attack_option_pairs(
    host: Any,
    actor: str,
    spec: FreeHandSpellAttackSpec,
    *,
    item: Any,
) -> tuple[tuple[dict[str, Any], dict[str, Any], Any], ...]:
    """Enumerate canonical ``(public, option, card)`` tuples for legal free hand casts."""
    _live_resolving_item(host, actor, item.ref, spec=spec)
    player = host.state.players[actor]
    pairs: list[tuple[dict[str, Any], dict[str, Any], Any]] = []
    for object_id in player.zones["hand"]:
        card = host.state.cards[object_id]
        if card.zone != "hand" or card.owner != actor:
            raise GameRuleError("The free hand spell cast contains an invalid owned hand object")
        pairs.extend(
            fingerprinted_cast_option_pairs(
                host,
                actor,
                card,
                origin="hand",
                id_prefix="free-hand-attack",
                resolving_payment="free",
                method_filter=lambda method, _face: method is None or method == "fuse",
                offer_filter=lambda method, face, _card=card: _permits_proposed_spell(
                    spec,
                    host._effective_card_data(
                        prospective_cast_card(
                            host,
                            characteristic_cast_view(host, _card, host.card_record(_card), method)[0],
                            face,
                        )
                    ),
                ),
                include_card_ref_in_id=True,
                label_from_offer=False,
            )
        )
    return tuple(pairs)


def free_hand_spell_attack_options(
    host: Any,
    *,
    item: Any,
    actor: str,
    effect: Mapping[str, Any],
) -> tuple[dict[str, Any], ...]:
    """Return actor-private legal cast offers for the resolving attack trigger."""
    if item is None:
        raise GameRuleError("A free hand spell cast requires its resolving stack item")
    try:
        spec = _permission_from_effect(effect, actor=actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return tuple(
        public
        for public, _, _ in free_hand_spell_attack_option_pairs(host, actor, spec, item=item)
    )


def prepare_free_hand_spell_attack(effect: Mapping[str, Any], context: Any) -> Any:
    """Issue an actor-private cast-or-decline choice for eligible spells in hand."""
    from ..semantic_choices.model import (
        CastOrDeclineChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError(
            "The free hand spell cast requires its original resolving controller"
        )
    try:
        spec = FreeHandSpellAttackSpec.from_effect(effect, actor=context.actor)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    options = tuple(context.query.authorized_cast_options())
    if not options:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="The current hand offers no legal instant or sorcery spell to cast.",
        )
    return requested_preparation(
        prompt="Cast an instant or sorcery spell from your hand without paying its mana cost?",
        choice=CastOrDeclineChoice(options),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": effect["op"],
            "cast_options": options,
        }),
        continuation_effect=FrozenMap({
            **dict(effect),
            "_options_fingerprint": discover_options_fingerprint(options),
        }),
    )


def _extract_submitted_cast(response: Mapping[str, Any]) -> FrozenMap | None:
    choice = response.get("choice")
    nested = response.get("cast")
    flat = {
        key: value
        for key, value in response.items()
        if key not in {"action", "action_id", "cast", "choice", "choice_schema"}
    }
    if choice == "decline" and nested is None and not flat:
        return None
    if (
        choice != "cast"
        or (nested is not None and not isinstance(nested, Mapping))
        or (nested is not None and nested.keys() & flat.keys())
    ):
        raise ValueError("Choose one current free hand spell cast or decline")
    merged = {**(nested or {}), **flat}
    if any(type(key) is not str or key.startswith("_") for key in merged):
        raise ValueError("Internal free hand spell cast fields cannot be submitted")
    if any(field in merged for field in _DISALLOWED_RESPONSE_KEYS):
        raise ValueError("Select an issued free hand spell cast and price")
    return FrozenMap(merged)


def complete_free_hand_spell_attack(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the controller's selection and emit the atomic domain cast intent."""
    from ..semantic_choices.model import (
        SemanticChoiceCompletion,
        SemanticChoiceError,
        intent_completion,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    if set(effect) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Free hand spell attack continuation is malformed")
    try:
        actor = effect["player"]
        raw_effect = {key: value for key, value in effect.items() if key != "_options_fingerprint"}
        spec = FreeHandSpellAttackSpec.from_effect(raw_effect, actor=actor)
        fingerprint = effect["_options_fingerprint"]
        if (
            actor not in query.active_seats
            or actor != continuation.semantic_frame.controller
            or type(fingerprint) is not str
            or len(fingerprint) != 64
            or any(ch not in "0123456789abcdef" for ch in fingerprint)
        ):
            raise ValueError("The free hand spell attack actor or fingerprint is invalid")
        options = tuple(query.authorized_cast_options())
        if not options or discover_options_fingerprint(options) != fingerprint:
            raise ValueError("The free hand spell cast options changed before completion")
        submitted = _extract_submitted_cast(response)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if submitted is None:
        return SemanticChoiceCompletion()
    domain_effect = {
        "op": OPERATION,
        "schema_version": VERSION,
        "stack_ref": continuation.stack_ref,
        "spec": spec.to_dict(),
        "options_fingerprint": fingerprint,
        "cast": thaw_value(submitted),
    }
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect=domain_effect,
            reason=continuation.note or continuation.semantic_frame.semantic_program_id,
        ),
    )


def execute_free_hand_spell_attack(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> None:
    """Atomically commit the selected free hand instant or sorcery cast."""
    del reason
    if operation != OPERATION or not isinstance(effect, Mapping):
        raise GameRuleError("Free hand spell attack operation is unsupported")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or not _ALLOWED_DOMAIN_KEYS.issubset(raw)
        or set(raw) - _ALLOWED_DOMAIN_KEYS - _OPTIONAL_DOMAIN_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get("schema_version")) is not int
        or raw.get("schema_version") != VERSION
    ):
        raise GameRuleError("Free hand spell attack command payload is malformed")
    stack_ref = raw["stack_ref"]
    fingerprint = raw["options_fingerprint"]
    submitted = raw["cast"]
    if (
        type(stack_ref) is not str
        or not stack_ref
        or type(fingerprint) is not str
        or len(fingerprint) != 64
        or any(ch not in "0123456789abcdef" for ch in fingerprint)
        or not isinstance(submitted, Mapping)
        or any(type(key) is not str or key.startswith("_") for key in submitted)
        or any(field in submitted for field in _DISALLOWED_RESPONSE_KEYS)
    ):
        raise GameRuleError("Free hand spell attack command fields are malformed")
    replacement_selections = raw.get("replacement_selections", ())
    if not isinstance(replacement_selections, (list, tuple)):
        raise GameRuleError("Free hand spell attack replacement selections must be a sequence")
    try:
        spec = FreeHandSpellAttackSpec.from_dict(raw["spec"])
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    with host.transaction():
        item = _live_resolving_item(host, actor, stack_ref, spec=spec)
        pairs = free_hand_spell_attack_option_pairs(host, actor, spec, item=item)
        if discover_options_fingerprint(tuple(public for public, _, _ in pairs)) != fingerprint:
            raise GameRuleError("The free hand spell cast choices changed before completion")
        option_id = submitted.get("cost_option")
        matches = [
            (option, card)
            for public, option, card in pairs
            if option_id in (None, public["id"])
            and submitted.get("card", card.ref) == card.ref
            and submitted.get("face") in (None, option["face"])
            and submitted.get("cast_method") in (None, option["cast_method"])
        ]
        if len(matches) != 1 or submitted.get("from", "hand") != "hand":
            raise GameRuleError("Select one currently issued free hand spell cast option")
        option, card = matches[0]
        original = card.logical_object_id
        response = dict(submitted)
        response.update(card=card.ref, cost_option=option["id"], auto_pay=True)
        response["from"] = "hand"
        for field in ("face", "cast_method"):
            if option[field] is not None:
                response[field] = option[field]
        commit_resolving_cast(
            host,
            actor=actor,
            response=response,
            origin="hand",
            payment_id=f"{item.ref}:{OPERATION}:{original}",
            replacement_selections=tuple(replacement_selections),
        )
        current = host.state.cards[card.object_id]
        if (
            current.zone != "stack"
            or current.controller != actor
            or current.logical_object_id == original
            or not any(
                row.kind == "spell" and row.card_object_id == current.object_id
                for row in host.state.stack
            )
        ):
            raise StateInvariantError("The selected hand card created no spell")


__all__ = [
    "ACTIVE_ZONE",
    "ALLOWED_SPELL_TYPES",
    "CORE_MECHANICS",
    "DEFAULT_SPELL_TYPES",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "FreeHandSpellAttackSpec",
    "MECHANIC",
    "OPERATION",
    "SOURCE_ATTACK_CONDITION",
    "TEMPLATE",
    "VARIANT",
    "VERSION",
    "complete_free_hand_spell_attack",
    "execute_free_hand_spell_attack",
    "free_hand_spell_attack_effect",
    "free_hand_spell_attack_node_capabilities",
    "free_hand_spell_attack_option_pairs",
    "free_hand_spell_attack_options",
    "free_hand_spell_attack_runtime_dependencies",
    "is_free_hand_spell_attack_effect",
    "is_free_hand_spell_attack_program",
    "prepare_free_hand_spell_attack",
]
