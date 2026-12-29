"""Neutral owner for enchanted-creature death putting a lesser-MV creature card from hand or command zone onto the battlefield and scheduling Aura reattachment.

CR 101.2, 202.3, 303.4, 303.4f, 400.7, 400.7f, 603.2, 603.6c, 603.7, 608.2b, 608.2h, 903.3:
"When enchanted creature dies, you may put a creature card you own with lesser mana value
from your hand or from the command zone onto the battlefield. If you do, return this card
to the battlefield attached to that creature at the beginning of the next end step."
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from math import isfinite
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attachment_source_return_model import AttachmentDepartureSource, SOURCE_FIELD
from ..characteristic_evaluation import type_parts
from ..continuous_effect_values import ContinuousObjectIdentity
from ..errors import GameRuleError, StateInvariantError
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import stable_json
from .effect_shape_walkers import contains_nested_key, nested_effects


FIELD = "enchanted_death_lesser_mv_hand"
VERSION = 1
OPERATION = "enchanted_death_lesser_mv_hand_put"
DELAYED_OPERATION = "enchanted_death_lesser_mv_reattach_aura"
CAPABILITY = "zone.put.enchanted_death_lesser_mv_hand_or_command_reattach"
MECHANIC = "enchanted-death-lesser-mv-hand-or-command-reattach"
TEMPLATE = "enchanted-death-lesser-mv-hand-or-command-reattach-v1"
EVENT = "creature.dies"
ACTIVE_ZONE = "battlefield"
VARIANT = "enchanted_creature_dies"
ENCHANT_RESTRICTION = "Enchant creature"
ENCHANT_HANDLER = "ability.static.enchant.v1"
DEATH_MV_CONTEXT_KEY = "enchanted_death_mana_value"
DELAYED_LABEL = "Return the original Aura attached to the entered creature"

ALLOWED_ORIGINS = frozenset({"command", "hand"})
DEFAULT_ORIGINS: tuple[str, ...] = ("command", "hand")

# All reused dependency IDs are verified trusted in quorune/rules/capability-registry-shards.
REUSED_DEPENDENCIES: tuple[str, ...] = (
    "attachment.aura.simple_object",
    "attachment.reference.current_or_lki",
    "trigger.delayed.fixed_object_action",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)
DEPENDENCIES: tuple[str, ...] = (CAPABILITY, *REUSED_DEPENDENCIES)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-202-mana-cost-and-color",
    "cr-303-enchantments",
    "cr-400-zones",
    "cr-603-handling-triggered-abilities",
    MECHANIC,
)

_ALLOWED_SPEC_KEYS = frozenset({
    "schema_version",
    "origins",
    "optional",
    "reattach_at_next_end_step",
})
_ALLOWED_EFFECT_KEYS = frozenset({"op", "player", FIELD})
_CONTINUATION_KEYS = frozenset({
    "op",
    "player",
    FIELD,
    "_choice_actor",
    "_death_mana_value",
    "_aura_source",
    "_options_fingerprint",
    "_legal_refs",
    "_legal_origins",
    "_legal_logical_ids",
    "_stack_label",
})
_ALLOWED_DOMAIN_KEYS = frozenset({
    "op",
    "schema_version",
    "stack_ref",
    "spec",
    "card_ref",
    "card_origin",
    "card_logical_object_id",
    "death_mana_value",
    "aura_source",
    "options_fingerprint",
})
_OPTIONAL_DOMAIN_KEYS = frozenset({"replacement_selections"})
_ALLOWED_DELAYED_KEYS = frozenset({
    "op",
    "schema_version",
    "aura",
    "entered",
})
_OPTIONAL_DELAYED_KEYS = frozenset({"_runtime_source", "_replacement_selections"})
_ALLOWED_RESPONSE_KEYS = frozenset({"card", "choice", "action", "action_id", "choice_schema"})
_DISALLOWED_COVERAGE = frozenset({"one_or_more_event_batch", "intervening_condition"})


def is_public_mana_value(amount: Any) -> bool:
    """True iff ``amount`` is a finite non-negative numeric mana value (rejects bool)."""
    return type(amount) in (int, float) and isfinite(amount) and amount >= 0


def _is_hex_sha256(value: Any) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _is_nonempty_literal_str(value: Any) -> bool:
    return type(value) is str and bool(value) and value == value.strip() and not value.startswith("$")


def enchanted_death_condition() -> dict[str, Any]:
    """Canonical trigger condition matching the dying creature's attached Aura."""
    return {"field": "attachments", "op": "contains_any", "value": ["$source.ref"]}


@dataclass(frozen=True, slots=True)
class EnchantedDeathLesserMvSpec:
    """Closed specification for putting an owned lesser-MV creature card onto the battlefield."""

    origins: tuple[str, ...] = DEFAULT_ORIGINS
    optional: bool = True
    reattach_at_next_end_step: bool = True
    schema_version: int = VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != VERSION:
            raise ValueError("Enchanted death lesser-MV spec requires schema version 1")
        if type(self.optional) is not bool or self.optional is not True:
            raise ValueError("Enchanted death lesser-MV spec must be optional")
        if type(self.reattach_at_next_end_step) is not bool:
            raise ValueError("Enchanted death lesser-MV reattach flag must be a bool")
        origins = self.origins
        if (
            type(origins) is not tuple
            or not origins
            or any(type(z) is not str for z in origins)
            or origins != tuple(sorted(set(origins)))
            or not set(origins) <= ALLOWED_ORIGINS
            or "hand" not in origins
        ):
            raise ValueError("Enchanted death lesser-MV origins must be canonical subsets containing 'hand'")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "origins": list(self.origins),
            "optional": self.optional,
            "reattach_at_next_end_step": self.reattach_at_next_end_step,
        }

    @classmethod
    def from_dict(cls, value: Any) -> EnchantedDeathLesserMvSpec:
        if not isinstance(value, Mapping):
            raise ValueError("Enchanted death lesser-MV spec must be a mapping")
        raw = thaw_value(value)
        if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Enchanted death lesser-MV spec has missing or unknown fields")
        origins = raw["origins"]
        if not isinstance(origins, (list, tuple)):
            raise ValueError("Enchanted death lesser-MV origins must be a sequence")
        return cls(
            origins=tuple(origins),
            optional=raw["optional"],
            reattach_at_next_end_step=raw["reattach_at_next_end_step"],
            schema_version=raw["schema_version"],
        )

    def effect(self, *, player: str = "$controller") -> dict[str, Any]:
        if type(player) is not str or not player:
            raise ValueError("Enchanted death lesser-MV player must be a nonempty string")
        return {
            "op": "choose_objects",
            "player": player,
            FIELD: self.to_dict(),
        }

    @classmethod
    def from_effect(
        cls,
        effect: Any,
        *,
        actor: str = "$controller",
    ) -> EnchantedDeathLesserMvSpec:
        if not isinstance(effect, Mapping):
            raise ValueError("Enchanted death lesser-MV effect must be a mapping")
        raw = thaw_value(effect)
        if (
            not isinstance(raw, Mapping)
            or set(raw) != _ALLOWED_EFFECT_KEYS
            or raw.get("op") != "choose_objects"
            or raw.get("player") != actor
        ):
            raise ValueError("Enchanted death lesser-MV requires one complete controller instruction")
        return cls.from_dict(raw[FIELD])


@dataclass(frozen=True, slots=True)
class EligibleCreatureCandidate:
    """Private candidate record for one owned lesser-MV creature card in an eligible origin."""

    object_id: str
    logical_object_id: str
    ref: str
    origin: str
    mana_value: int | float
    printed_name: str

    def fingerprint_row(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "logical_object_id": self.logical_object_id,
            "origin": self.origin,
            "mana_value": self.mana_value,
        }


@dataclass(frozen=True, slots=True)
class EnchantedDeathLesserMvResolutionResult:
    """Public summary of one committed lesser-MV hand/command battlefield entry."""

    entered_ref: str
    entered_object_id: str
    entered_logical_object_id: str
    origin: str
    death_mana_value: int | float
    entered_mana_value: int | float
    entered_battlefield: bool
    delayed_trigger_ref: str | None


def enchanted_death_lesser_mv_effect(
    *,
    origins: tuple[str, ...] = DEFAULT_ORIGINS,
    reattach_at_next_end_step: bool = True,
    player: str = "$controller",
) -> dict[str, Any]:
    """Build the canonical closed effect dict for this neutral mechanic owner."""
    return EnchantedDeathLesserMvSpec(
        origins=origins,
        optional=True,
        reattach_at_next_end_step=reattach_at_next_end_step,
    ).effect(player=player)


def is_enchanted_death_lesser_mv_effect(effect: Any) -> bool:
    """True iff ``effect`` carries this mechanic's marker key."""
    return isinstance(effect, Mapping) and FIELD in effect


def enchanted_death_lesser_mv_node_capabilities(
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return capability dependencies when effects and schema match this owner exactly."""
    del mechanic_ids
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        spec = EnchantedDeathLesserMvSpec.from_effect(effects[0], actor="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    if spec.origins != DEFAULT_ORIGINS or not spec.reattach_at_next_end_step:
        return ()
    return DEPENDENCIES


def enchanted_death_lesser_mv_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for a matching trigger program."""
    effects = tuple(getattr(program, "effects", ()) or ())
    handlers = tuple(getattr(program, "handlers", ()) or ())
    cost_schema = getattr(program, "cost_schema", None)
    if not contains_nested_key((effects, handlers, cost_schema), FIELD):
        return ()
    marked = tuple(
        effect
        for effect in nested_effects((*effects, *handlers))
        if is_enchanted_death_lesser_mv_effect(effect)
    )
    if (
        len(marked) != 1
        or effects != marked
        or handlers
        or getattr(program, "target_schema", None) is not None
        or cost_schema is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "destination", None) is not None
    ):
        raise ValueError(
            "Enchanted death lesser-MV entry requires one untargeted effect without costs or handlers"
        )
    required = enchanted_death_lesser_mv_node_capabilities(effects, None)
    coverage = set(getattr(program, "coverage", ()) or ())
    event_condition = FrozenMap(thaw_value(getattr(program, "event_condition", None)) or {})
    if (
        not required
        or (getattr(program, "event", None), getattr(program, "active_zone", None))
        != (EVENT, ACTIVE_ZONE)
        or event_condition != FrozenMap(enchanted_death_condition())
        or not {MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE} <= coverage
        or _DISALLOWED_COVERAGE.intersection(coverage)
    ):
        raise ValueError(
            "Enchanted death lesser-MV entry requires its exact enchanted creature death contract"
        )
    return required


def is_enchanted_death_lesser_mv_program(program: Any) -> bool:
    """True iff ``program`` is a closed enchanted-death lesser-MV hand/command program."""
    if program is None:
        return False
    try:
        return bool(enchanted_death_lesser_mv_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError):
        return False


def capture_enchanted_death_context(
    source: Any,
    program: Any,
    event: str,
    context: Mapping[str, Any],
    *,
    departure_characteristics: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Capture LKI mana value of the dying enchanted creature and CR 400.7f Aura departure link.

    Never reads graveyard characteristics for the dying creature's mana value; uses only the
    committed death event context or the supplied pre-departure LKI snapshot.
    """
    if not enchanted_death_lesser_mv_runtime_dependencies(program):
        return {}
    if event != EVENT:
        raise ValueError("Enchanted death lesser-MV trigger requires a creature.dies event")
    if (
        source is None
        or getattr(source, "zone", None) != ACTIVE_ZONE
        or getattr(source, "phased_out", False)
        or getattr(source, "object_kind", None) not in {"card", "token"}
    ):
        raise ValueError("Enchanted death lesser-MV trigger requires its battlefield Aura occurrence")
    attachments = context.get("attachments", ())
    if not isinstance(attachments, (list, tuple)) or source.ref not in attachments:
        raise ValueError("Enchanted death lesser-MV trigger lost its attachment link to the dying creature")
    if (
        context.get("from") != "battlefield"
        or context.get("to") != "graveyard"
        or not _is_nonempty_literal_str(context.get("card_object_identity"))
    ):
        raise ValueError("Enchanted death lesser-MV trigger lost the committed death occurrence")
    death_mv = context.get("mana_value")
    if death_mv is None and isinstance(departure_characteristics, Mapping):
        death_mv = departure_characteristics.get("mana_value")
    if not is_public_mana_value(death_mv):
        raise ValueError("Enchanted death lesser-MV trigger requires the dying creature's LKI mana value")
    link = AttachmentDepartureSource(
        source.object_id,
        source.ref,
        source.logical_object_id,
        source.zone_change_counter,
        source.owner,
    )
    return {
        SOURCE_FIELD: link.to_dict(),
        DEATH_MV_CONTEXT_KEY: death_mv,
    }


def candidates_fingerprint(candidates: Sequence[EligibleCreatureCandidate]) -> str:
    """Compute a deterministic SHA-256 fingerprint over the eligible candidate identities."""
    payload = [row.fingerprint_row() for row in candidates]
    return sha256(stable_json(payload).encode("utf-8")).hexdigest()


def _effective_creature_and_mv(host: Any, card: Any) -> tuple[bool, int | float | None]:
    effective = host._effective_card_data(card)
    type_line = str(effective.get("type_line") or "")
    types, _, _ = type_parts(type_line)
    if "creature" not in types:
        return False, None
    amount = effective.get("mana_value")
    if not is_public_mana_value(amount):
        return False, None
    return True, amount


def eligible_candidates(
    host: Any,
    actor: str,
    spec: EnchantedDeathLesserMvSpec,
    *,
    death_mana_value: int | float,
) -> tuple[EligibleCreatureCandidate, ...]:
    """Enumerate owned creature cards strictly lesser in mana value than ``death_mana_value``."""
    if not is_public_mana_value(death_mana_value):
        raise GameRuleError("Enchanted death lesser-MV requires a valid LKI mana value")
    if actor not in host.state.players:
        raise GameRuleError("Enchanted death lesser-MV actor is not a valid player")
    player = host.state.players[actor]
    rows: list[EligibleCreatureCandidate] = []
    for origin in spec.origins:
        for object_id in player.zones.get(origin, ()):
            card = host.state.cards.get(object_id)
            if card is None or card.zone != origin or card.owner != actor:
                raise GameRuleError("Enchanted death lesser-MV zone contains an invalid owned object")
            if not card.is_card_object or card.is_token:
                continue
            is_creature, amount = _effective_creature_and_mv(host, card)
            if not is_creature or amount is None:
                continue
            # Strict less-than comparison (CR 202.3: equal or greater MV is ineligible).
            if not (amount < death_mana_value):
                continue
            effective = host._effective_card_data(card)
            printed_name = str(effective.get("name") or getattr(card.initial_identity, "name", "") or "")
            rows.append(
                EligibleCreatureCandidate(
                    object_id=card.object_id,
                    logical_object_id=card.logical_object_id,
                    ref=card.ref,
                    origin=origin,
                    mana_value=amount,
                    printed_name=printed_name,
                )
            )
    rows.sort(key=lambda row: (row.origin, row.ref, row.object_id))
    return tuple(rows)


def _live_resolving_item(
    host: Any,
    actor: str,
    stack_ref: str,
    *,
    spec: EnchantedDeathLesserMvSpec,
) -> tuple[Any, float | int, AttachmentDepartureSource]:
    item = next((row for row in host.state.stack if row.ref == stack_ref), None)
    if (
        item is None
        or item.controller != actor
        or actor not in host.active_seats
        or item.context.get("currently_resolving") is not True
    ):
        raise GameRuleError("Enchanted death lesser-MV choice lost its resolving ability")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = enchanted_death_lesser_mv_runtime_dependencies(program) if program is not None else ()
        if (
            not required
            or EnchantedDeathLesserMvSpec.from_effect(program.effects[0]) != spec
            or not set(required) <= set(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind != "triggered_ability"
            or item.targets
            or item.context.get("event") != EVENT
        ):
            raise ValueError("Enchanted death lesser-MV choice lost its trusted death trigger")
        death_mv = item.context.get(DEATH_MV_CONTEXT_KEY)
        if not is_public_mana_value(death_mv):
            raise ValueError("Enchanted death lesser-MV choice lost the sealed LKI mana value")
        aura = AttachmentDepartureSource.from_dict(item.context.get(SOURCE_FIELD))
        if (
            aura.object_id != item.source_object_id
            or aura.logical_object_id != item.context.get("source_logical_object_id")
        ):
            raise ValueError("Enchanted death lesser-MV choice changed its triggering Aura incarnation")
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return item, death_mv, aura


def _delayed_reattach_template(
    aura: AttachmentDepartureSource,
    entered: ContinuousObjectIdentity,
) -> dict[str, Any]:
    return {
        "label": DELAYED_LABEL,
        "context": {
            "dynamic_effects": [
                {
                    "op": DELAYED_OPERATION,
                    "schema_version": VERSION,
                    "aura": aura.to_dict(),
                    "entered": entered.to_dict(),
                }
            ]
        },
    }


def _schedule_aura_reattach(
    host: Any,
    aura: AttachmentDepartureSource,
    entered: ContinuousObjectIdentity,
    *,
    actor: str,
) -> str:
    from ..delayed_object_model import OBJECT_TIMINGS
    from ..trigger_processing import schedule_delayed_trigger

    delayed = schedule_delayed_trigger(
        host,
        controller=actor,
        label=DELAYED_LABEL,
        event_kind="step.begin",
        condition=OBJECT_TIMINGS["next_end_step"],
        stack_template=_delayed_reattach_template(aura, entered),
        source_object_id=aura.object_id,
        source_logical_object_id=aura.logical_object_id,
        referred_object_ids=(entered.object_id,),
        once=True,
    )
    return delayed.ref


def prepare_enchanted_death_lesser_mv_hand(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Issue an actor-private optional choice without leaking hidden hand card identities."""
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError(
            "Enchanted death lesser-MV choice requires its original resolving controller"
        )
    try:
        spec = EnchantedDeathLesserMvSpec.from_effect(effect, actor=context.actor)
        _, death_mv, aura = _live_resolving_item(host, context.actor, context.stack_ref, spec=spec)
        candidates = eligible_candidates(host, context.actor, spec, death_mana_value=death_mv)
    except (GameRuleError, TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if not candidates:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="No eligible creature card with lesser mana value is available.",
        )
    legal_refs = tuple(row.ref for row in candidates)
    legal_origins = FrozenMap({row.ref: row.origin for row in candidates})
    legal_logical_ids = FrozenMap({row.ref: row.logical_object_id for row in candidates})
    fingerprint = candidates_fingerprint(candidates)
    prompt_zones = "hand or command zone" if "command" in spec.origins else "hand"
    prompt = (
        f"Put a creature card you own with mana value less than {death_mv:g} "
        f"from your {prompt_zones} onto the battlefield?"
    )
    continuation_effect = FrozenMap({
        **dict(effect),
        "_choice_actor": context.actor,
        "_death_mana_value": death_mv,
        "_aura_source": FrozenMap(aura.to_dict()),
        "_options_fingerprint": fingerprint,
        "_legal_refs": legal_refs,
        "_legal_origins": legal_origins,
        "_legal_logical_ids": legal_logical_ids,
        "_stack_label": context.stack_label,
    })
    # Privacy invariant: public_context MUST NOT carry any hand card names, refs, or counts.
    return requested_preparation(
        prompt=prompt,
        choice=ObjectChoice(
            field_name="card",
            legal_refs=legal_refs,
            zones=spec.origins,
            minimum=0,
            maximum=1,
            optional=True,
            visibility="actor_private",
            owner_relation="actor",
            predicates=FrozenMap({
                "types": ["creature"],
                "mana_value_lt": death_mv,
            }),
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": OPERATION,
            "death_mana_value": death_mv,
            "origins": list(spec.origins),
        }),
        continuation_effect=continuation_effect,
    )


def _extract_selected_ref(response: Mapping[str, Any]) -> str | None:
    if not isinstance(response, Mapping):
        raise ValueError("Response must be a mapping")
    if any(type(key) is not str or key.startswith("_") for key in response):
        raise ValueError("Internal fields cannot be submitted in choice responses")
    unknown = set(response) - _ALLOWED_RESPONSE_KEYS
    if unknown:
        raise ValueError("Choice response contains unexpected fields")
    choice = response.get("choice")
    raw_card = response.get("card")
    if choice == "decline":
        if raw_card not in (None, ""):
            raise ValueError("Declining cannot also select a card")
        return None
    if choice is not None and choice != "choose":
        raise ValueError("Unsupported choice response action")
    if raw_card in (None, ""):
        return None
    if not _is_nonempty_literal_str(raw_card):
        raise ValueError("Selected card reference must be a nonempty string")
    return raw_card


def complete_enchanted_death_lesser_mv_hand(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the controller's optional selection and emit an atomic domain intent."""
    from ..semantic_choices.model import (
        SemanticChoiceCompletion,
        SemanticChoiceError,
        intent_completion,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    if set(effect) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Enchanted death lesser-MV continuation is malformed")
    try:
        actor = effect["_choice_actor"]
        death_mv = effect["_death_mana_value"]
        fingerprint = effect["_options_fingerprint"]
        aura = AttachmentDepartureSource.from_dict(effect["_aura_source"])
        raw_effect = {
            "op": effect["op"],
            "player": effect["player"],
            FIELD: effect[FIELD],
        }
        spec = EnchantedDeathLesserMvSpec.from_effect(raw_effect, actor=actor)
        if (
            actor not in query.active_seats
            or actor != continuation.semantic_frame.controller
            or not is_public_mana_value(death_mv)
            or not _is_hex_sha256(fingerprint)
        ):
            raise ValueError("Enchanted death lesser-MV continuation identity is invalid")
        live_candidates = eligible_candidates(host, actor, spec, death_mana_value=death_mv)
        if not live_candidates or candidates_fingerprint(live_candidates) != fingerprint:
            raise ValueError("Available creature card options changed before completion")
        selected = _extract_selected_ref(response)
    except (GameRuleError, TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    if selected is None:
        # Optional decline: no move, no delayed trigger, no hand contents revealed.
        return SemanticChoiceCompletion()

    legal_refs = tuple(effect["_legal_refs"])
    if selected not in legal_refs:
        # Generic message avoids leaking any unchosen hand card identity.
        raise SemanticChoiceError("Selected card is not an eligible creature option")
    legal_origins = effect["_legal_origins"]
    legal_logical_ids = effect["_legal_logical_ids"]
    domain_effect = {
        "op": OPERATION,
        "schema_version": VERSION,
        "stack_ref": continuation.stack_ref,
        "spec": spec.to_dict(),
        "card_ref": selected,
        "card_origin": legal_origins[selected],
        "card_logical_object_id": legal_logical_ids[selected],
        "death_mana_value": death_mv,
        "aura_source": aura.to_dict(),
        "options_fingerprint": fingerprint,
    }
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect=domain_effect,
            reason=continuation.note or continuation.semantic_frame.semantic_program_id,
        ),
    )


def execute_enchanted_death_lesser_mv_hand(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> EnchantedDeathLesserMvResolutionResult:
    """Atomically put the chosen owned lesser-MV creature card onto the battlefield and schedule Aura reattachment if it enters."""
    from ..zone_transitions import ZoneTransitionOwner

    if operation != OPERATION or not isinstance(effect, Mapping):
        raise GameRuleError("Enchanted death lesser-MV operation is unsupported")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or not _ALLOWED_DOMAIN_KEYS.issubset(raw)
        or set(raw) - _ALLOWED_DOMAIN_KEYS - _OPTIONAL_DOMAIN_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get("schema_version")) is not int
        or raw.get("schema_version") != VERSION
    ):
        raise GameRuleError("Enchanted death lesser-MV command payload is malformed")

    stack_ref = raw["stack_ref"]
    card_ref = raw["card_ref"]
    card_origin = raw["card_origin"]
    card_logical_id = raw["card_logical_object_id"]
    claimed_mv = raw["death_mana_value"]
    fingerprint = raw["options_fingerprint"]
    replacement_selections = raw.get("replacement_selections", ())
    if (
        not _is_nonempty_literal_str(stack_ref)
        or not _is_nonempty_literal_str(card_ref)
        or card_origin not in ALLOWED_ORIGINS
        or not _is_nonempty_literal_str(card_logical_id)
        or not is_public_mana_value(claimed_mv)
        or not _is_hex_sha256(fingerprint)
        or not isinstance(replacement_selections, (list, tuple))
    ):
        raise GameRuleError("Enchanted death lesser-MV command fields are malformed")

    try:
        spec = EnchantedDeathLesserMvSpec.from_dict(raw["spec"])
        claimed_aura = AttachmentDepartureSource.from_dict(raw["aura_source"])
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    if card_origin not in spec.origins:
        raise GameRuleError("Selected card origin is not permitted by this ability")

    with host.transaction():
        _, death_mv, aura = _live_resolving_item(host, actor, stack_ref, spec=spec)
        if claimed_mv != death_mv or claimed_aura != aura:
            raise GameRuleError("Enchanted death lesser-MV command lost its sealed death facts")
        live_candidates = eligible_candidates(host, actor, spec, death_mana_value=death_mv)
        if not live_candidates or candidates_fingerprint(live_candidates) != fingerprint:
            raise GameRuleError("Eligible creature options changed before resolution")
        match = next(
            (
                row
                for row in live_candidates
                if row.ref == card_ref
                and row.origin == card_origin
                and row.logical_object_id == card_logical_id
            ),
            None,
        )
        if match is None:
            raise GameRuleError("Selected card is not an eligible creature option")
        card = host.state.cards.get(match.object_id)
        if (
            card is None
            or card.zone != card_origin
            or card.owner != actor
            or card.logical_object_id != card_logical_id
            or not card.is_card_object
            or card.is_token
        ):
            raise GameRuleError("Selected card is no longer available in its original zone")

        expected_counter = card.zone_change_counter + 1
        moved_cards = ZoneTransitionOwner(host).move_cards_simultaneously(
            ((card.object_id, "battlefield"),),
            reason=reason,
            destination_controllers={card.object_id: actor},
            putting_players={card.object_id: actor},
            replacement_selections=tuple(replacement_selections),
        )
        moved = next((row for row in moved_cards if row.object_id == card.object_id), None)
        entered_battlefield = (
            moved is not None
            and moved.zone == "battlefield"
            and moved.zone_change_counter == expected_counter
        )
        delayed_ref: str | None = None
        if entered_battlefield and spec.reattach_at_next_end_step:
            entered_identity = ContinuousObjectIdentity(moved.object_id, moved.logical_object_id)
            delayed_ref = _schedule_aura_reattach(host, aura, entered_identity, actor=actor)
        host._log(
            actor,
            "zone.enchanted_death_lesser_mv_put",
            f"Put {match.ref} onto the battlefield from {card_origin}."
            if entered_battlefield
            else f"Attempted to put {match.ref} onto the battlefield from {card_origin}, but it did not enter.",
            {
                "card": match.ref,
                "origin": card_origin,
                "death_mana_value": death_mv,
                "entered_mana_value": match.mana_value,
                "entered_battlefield": entered_battlefield,
                "delayed_trigger_ref": delayed_ref,
            },
            importance=1,
            changed_objects=[card.object_id],
        )
        return EnchantedDeathLesserMvResolutionResult(
            entered_ref=match.ref,
            entered_object_id=moved.object_id if moved is not None else card.object_id,
            entered_logical_object_id=(
                moved.logical_object_id if moved is not None else card.logical_object_id
            ),
            origin=card_origin,
            death_mana_value=death_mv,
            entered_mana_value=match.mana_value,
            entered_battlefield=entered_battlefield,
            delayed_trigger_ref=delayed_ref,
        )


def execute_delayed_reattach_aura(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = DELAYED_OPERATION,
    reason: str = DELAYED_OPERATION,
) -> str | None:
    """Resolve the delayed next-end-step trigger returning the original Aura attached to the entered creature."""
    from ..aura import legal_aura_target_refs
    from ..delayed_object_model import OBJECT_TIMINGS

    if operation != DELAYED_OPERATION or not isinstance(effect, Mapping):
        raise GameRuleError("Delayed Aura reattachment operation is unsupported")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or not _ALLOWED_DELAYED_KEYS.issubset(raw)
        or set(raw) - _ALLOWED_DELAYED_KEYS - _OPTIONAL_DELAYED_KEYS
        or raw.get("op") != DELAYED_OPERATION
        or type(raw.get("schema_version")) is not int
        or raw.get("schema_version") != VERSION
    ):
        raise GameRuleError("Delayed Aura reattachment payload is malformed")

    replacement_selections = raw.get("_replacement_selections", ())
    if not isinstance(replacement_selections, (list, tuple)):
        raise GameRuleError("Delayed Aura reattachment replacement selections must be a sequence")
    try:
        aura = AttachmentDepartureSource.from_dict(raw["aura"])
        entered = ContinuousObjectIdentity.from_dict(raw["entered"])
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    stack = host.state.stack
    item = stack[-1] if stack else None
    if (
        item is None
        or item.controller != actor
        or actor not in host.active_seats
        or item.context.get("currently_resolving") is not True
    ):
        raise GameRuleError("Delayed Aura reattachment lost its resolving stack item")

    delay_ref = item.context.get("delayed_trigger_ref")
    clock = next((row for row in host.state.delayed_triggers if row.ref == delay_ref), None)
    copied_from = item.context.get("copied_from_stack")
    copied = type(copied_from) is str and bool(copied_from) and copied_from != item.ref
    expected_template = _delayed_reattach_template(aura, entered)
    if (
        clock is None
        or clock.once is not True
        or clock.active
        or item.context.get("event") != "step.begin"
        or clock.event_kind != "step.begin"
        or clock.condition != OBJECT_TIMINGS["next_end_step"]
        or (clock.controller != item.controller and not copied)
        or clock.source_object_id != aura.object_id
        or clock.source_logical_object_id != aura.logical_object_id
        or tuple(clock.referred_object_ids) != (entered.object_id,)
        or clock.stack_template != expected_template
        or item.context.get("dynamic_effects") != expected_template["context"]["dynamic_effects"]
    ):
        raise GameRuleError("Delayed Aura reattachment requires its original next-end-step trigger")

    aura_card = host.state.cards.get(aura.object_id)
    if not aura.matches_first_graveyard(aura_card):
        return None
    creature_card = host.state.cards.get(entered.object_id)
    if (
        creature_card is None
        or creature_card.zone != "battlefield"
        or creature_card.phased_out
        or creature_card.logical_object_id != entered.logical_object_id
    ):
        return None
    spec = host._compiled_enchant_spec(aura_card)
    if spec is None:
        return None
    legal = set(
        legal_aura_target_refs(host, aura_card, spec, controller=actor, as_target=False)
    )
    if creature_card.ref not in legal:
        return None
    moved = host.move_card(
        aura_card.object_id,
        "battlefield",
        controller=actor,
        putting_player=actor,
        aura_target_ref=creature_card.ref,
        reason=reason,
        semantic_events=True,
        replacement_selections=tuple(replacement_selections),
    )
    if moved is not None and moved.zone == "battlefield" and moved.attached_to != creature_card.object_id:
        raise StateInvariantError("Returned Aura failed to attach to the entered creature")
    return moved.ref if moved is not None and moved.zone == "battlefield" else None


__all__ = [
    "ACTIVE_ZONE",
    "ALLOWED_ORIGINS",
    "CAPABILITY",
    "CORE_MECHANICS",
    "DEATH_MV_CONTEXT_KEY",
    "DEFAULT_ORIGINS",
    "DELAYED_LABEL",
    "DELAYED_OPERATION",
    "DEPENDENCIES",
    "ENCHANT_HANDLER",
    "ENCHANT_RESTRICTION",
    "EVENT",
    "EligibleCreatureCandidate",
    "EnchantedDeathLesserMvResolutionResult",
    "EnchantedDeathLesserMvSpec",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "REUSED_DEPENDENCIES",
    "TEMPLATE",
    "VARIANT",
    "VERSION",
    "candidates_fingerprint",
    "capture_enchanted_death_context",
    "complete_enchanted_death_lesser_mv_hand",
    "eligible_candidates",
    "enchanted_death_condition",
    "enchanted_death_lesser_mv_effect",
    "enchanted_death_lesser_mv_node_capabilities",
    "enchanted_death_lesser_mv_runtime_dependencies",
    "execute_delayed_reattach_aura",
    "execute_enchanted_death_lesser_mv_hand",
    "is_enchanted_death_lesser_mv_effect",
    "is_enchanted_death_lesser_mv_program",
    "is_public_mana_value",
    "prepare_enchanted_death_lesser_mv_hand",
]
