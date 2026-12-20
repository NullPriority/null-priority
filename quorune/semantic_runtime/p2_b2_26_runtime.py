"""Stage B real runtime handlers, bindings, and intents for P2 Batch 2 ``p2-sb-43``
(``p2-b2-26``).

Cards covered (``activation.tap_untap_cost`` bundle):
1. The Beast, Deathless Prince (``ca187570-3634-4296-92b2-1fcd99d150e3``, WHO)
   - Node 2: Whenever a creature deals combat damage to its owner, untap The Beast
     and draw a card. (Nodes 0 and 1 are already exact and trusted.)
2. The Dalek Emperor (``07799012-7051-400e-adde-b54b41b80c70``, WHO)
   - Node 2: At the beginning of combat on your turn, each opponent faces a
     villainous choice — That player sacrifices a creature of their choice, or
     you create a 3/3 black Dalek artifact creature token with menace.
     (Nodes 0 and 1 are already exact and trusted.)

Choice handlers live in ``quorune.semantic_choices.p2_b2_26_choices``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Constants & metadata
# ---------------------------------------------------------------------------

BEAST_NAME = "The Beast, Deathless Prince"
BEAST_ORACLE_ID = "ca187570-3634-4296-92b2-1fcd99d150e3"
BEAST_TEMPLATE_ID = "p2-b2-26-the-beast-combat-damage-owner-v1"
BEAST_CAPABILITY = "trigger.combat_damage_to_owner.untap_source_and_draw"
BEAST_UNTAP_OP = "p2_b2_26_beast_untap_source"
BEAST_UNTAP_HANDLER_ID = "p2.b2_26.beast_untap_source.v1"
BEAST_RUNTIME_DEPS: tuple[str, ...] = (
    "permanent.untap.effect",
    "zone.draw.library_to_hand",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
)

DALEK_NAME = "The Dalek Emperor"
DALEK_ORACLE_ID = "07799012-7051-400e-adde-b54b41b80c70"
DALEK_TEMPLATE_ID = "p2-b2-26-the-dalek-emperor-combat-villainous-choice-v1"
DALEK_CAPABILITY = "trigger.beginning_combat.villainous_choice_sacrifice_or_dalek_token"
DALEK_CHOICE_OP = "p2_b2_26_dalek_emperor_choice"
DALEK_SACRIFICE_OP = "p2_b2_26_dalek_emperor_sacrifice"
DALEK_CHOICE_HANDLER_ID = "choice.p2_b2_26.dalek_emperor_villainous.v1"
DALEK_SACRIFICE_HANDLER_ID = "choice.p2_b2_26.dalek_emperor_sacrifice.v1"
DALEK_TOKEN_NAME = "Dalek"
DALEK_RUNTIME_DEPS: tuple[str, ...] = (
    "choice.affected_player.fixed_sacrifice",
    "token.creation.fixed_definition",
    "zone.change.destination_replacement",
    "trigger.placement.apnap",
)

_DALEK_TOKEN_CHARACTERISTICS = FrozenMap({
    "type_line": "Token Artifact Creature — Dalek",
    "colors": ("B",),
    "power": "3",
    "toughness": "3",
    "keywords": ("Menace",),
})

P2_B2_26_CAPABILITIES: tuple[str, ...] = (
    BEAST_CAPABILITY,
    DALEK_CAPABILITY,
)

P2_B2_26_ORACLE_IDS: dict[str, str] = {
    BEAST_NAME: BEAST_ORACLE_ID,
    DALEK_NAME: DALEK_ORACLE_ID,
}

P2_B2_26_OPS: frozenset[str] = frozenset({
    BEAST_UNTAP_OP,
    DALEK_CHOICE_OP,
    DALEK_SACRIFICE_OP,
})


# ---------------------------------------------------------------------------
# Shared helper
# ---------------------------------------------------------------------------


def _require_resolving_item(sink: Any, stack_ref: str, actor: str, label: str) -> Any:
    item = next(
        (
            entry
            for entry in reversed(sink.state.stack)
            if entry.ref == stack_ref
            and entry.controller == actor
            and entry.context.get("currently_resolving") is True
        ),
        None,
    )
    if item is None:
        raise SemanticNodeError(f"{label} requires its current resolving stack item")
    return item


# ---------------------------------------------------------------------------
# 1. The Beast, Deathless Prince — untap self (honoring stun counters / LKI)
# ---------------------------------------------------------------------------


def bind_beast_untap_source(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind The Beast's untap step to the original resolving trigger incarnation."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("The Beast untap step requires its resolving triggered ability")
    if item.context.get("event") != "damage.dealt" or item.context.get("combat") is not True:
        raise ValueError("The Beast untap step requires a combat damage.dealt occurrence")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    bound["_source_object_id"] = str(getattr(item, "source_object_id", None) or "")
    bound["_source_logical_object_id"] = str(
        item.context.get("source_logical_object_id") or ""
    )
    bound["_source_ref"] = str(getattr(item, "source_ref", None) or item.context.get("source") or "")
    bound["_stack_ref"] = item.ref
    return bound


@dataclass(frozen=True, slots=True)
class BeastUntapSourceIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("BeastUntapSourceIntent requires nonempty actor, stack_ref, and reason")


@dataclass(frozen=True, slots=True)
class BeastUntapSourceHandler:
    operation: str = BEAST_UNTAP_OP
    handler_id: str = BEAST_UNTAP_HANDLER_ID
    schema_version: int = 1
    family: str = "permanent.tap_state"
    rule_references: tuple[str, ...] = ("122.1d", "603.2", "701.26", "701.26b")
    capability_dependencies: tuple[str, ...] = BEAST_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("The Beast untap step requires a resolving stack trigger")
        actor = context.query.require_active_seat(context.actor)
        source_object_id = str(effect.get("_source_object_id") or getattr(context.source, "object_id", None) or "")
        logical_id = str(
            effect.get("_source_logical_object_id")
            or getattr(context.source, "logical_object_id", None)
            or ""
        )
        return IntentPlan(
            self.operation,
            self.handler_id,
            (
                BeastUntapSourceIntent(
                    actor=actor,
                    stack_ref=context.source.stack_ref,
                    source_object_id=source_object_id,
                    expected_logical_object_id=logical_id,
                    reason=context.default_reason,
                ),
            ),
        )


def execute_beast_untap_source_intent(sink: Any, intent: BeastUntapSourceIntent) -> dict[str, Any]:
    """Untap the original battlefield incarnation of The Beast, honoring stun counters.

    If The Beast left the battlefield, phased out, or changed incarnation (e.g., blinked)
    before resolution, this step is a clean no-op so the subsequent ``draw`` still executes
    (CR 608.2c / 609.3).
    """
    from ..tap_state import set_permanent_tapped

    _require_resolving_item(sink, intent.stack_ref, intent.actor, BEAST_NAME)
    if not intent.source_object_id or not intent.expected_logical_object_id:
        return {"untapped": False, "reason": "missing_source_identity"}
    card = sink.state.cards.get(intent.source_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return {"untapped": False, "reason": "source_departed_or_phased_out"}
    before_tapped = bool(card.tapped)
    before_stun = int(card.counters.get("stun", 0))
    set_permanent_tapped(
        sink,
        card.ref,
        actor=intent.actor,
        tapped=False,
        reason=intent.reason,
        logical_object_id=intent.expected_logical_object_id,
        card=card,
    )
    after_tapped = bool(card.tapped)
    after_stun = int(card.counters.get("stun", 0))
    return {
        "card_ref": card.ref,
        "untapped": before_tapped and not after_tapped,
        "stun_removed": before_stun > after_stun,
    }


# ---------------------------------------------------------------------------
# 2. The Dalek Emperor — APNAP villainous choice (sacrifice or 3/3 Dalek)
# ---------------------------------------------------------------------------


def bind_dalek_emperor_choice(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind The Dalek Emperor's villainous choice step to its resolving combat trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("The Dalek Emperor villainous choice requires its resolving triggered ability")
    if (
        raw_effect.get("op") == DALEK_CHOICE_OP
        and "order" not in raw_effect
        and (
            item.context.get("event") != "step.begin"
            or item.context.get("step") != "beginning_combat"
        )
    ):
        raise ValueError("The Dalek Emperor villainous choice requires a beginning_combat trigger")
    bound = dict(raw_effect)
    bound["_controller"] = item.controller
    bound["_stack_ref"] = item.ref
    if "order" in raw_effect and "current_player" in raw_effect:
        bound["player"] = raw_effect["current_player"]
    elif raw_effect.get("op") == DALEK_SACRIFICE_OP and raw_effect.get("opponent"):
        bound["player"] = raw_effect["opponent"]
    else:
        bound["player"] = item.controller
    return bound


@dataclass(frozen=True, slots=True)
class DalekEmperorSacrificeIntent:
    actor: str
    opponent: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (
                self.actor,
                self.opponent,
                self.stack_ref,
                self.card_ref,
                self.expected_logical_object_id,
                self.reason,
            )
        ):
            raise SemanticNodeError("DalekEmperorSacrificeIntent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class DalekEmperorCreateTokenIntent:
    actor: str
    stack_ref: str
    opponent: str
    name: str
    characteristics: FrozenMap
    reason: str

    def __post_init__(self) -> None:
        if any(
            type(v) is not str or not v
            for v in (self.actor, self.stack_ref, self.opponent, self.name, self.reason)
        ):
            raise SemanticNodeError("DalekEmperorCreateTokenIntent requires nonempty identities")


def dalek_token_characteristics() -> FrozenMap:
    return _DALEK_TOKEN_CHARACTERISTICS


def execute_dalek_emperor_sacrifice_intent(
    sink: Any,
    intent: DalekEmperorSacrificeIntent,
) -> dict[str, Any]:
    """Sacrifice one chosen creature controlled by ``intent.opponent`` (CR 701.21)."""
    from ..zone_transition_model import sacrifice_transition_is_prohibited
    from ..zone_trigger_events import ZoneTransitionKind
    from .intents import ZoneMoveIntent

    _require_resolving_item(sink, intent.stack_ref, intent.actor, DALEK_NAME)
    if intent.opponent not in sink.active_seats:
        return {"sacrificed": False, "reason": "opponent_departed"}
    card = next(
        (candidate for candidate in sink.state.cards.values() if candidate.ref == intent.card_ref),
        None,
    )
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.controller != intent.opponent
        or card.logical_object_id != intent.expected_logical_object_id
    ):
        return {"sacrificed": False, "reason": "creature_unavailable"}
    if sacrifice_transition_is_prohibited(sink.state, card, ZoneTransitionKind.SACRIFICE):
        return {"sacrificed": False, "reason": "sacrifice_prohibited"}
    sink.move_object_intent(
        ZoneMoveIntent(
            actor=intent.opponent,
            object_ref=card.ref,
            expected_zones=("battlefield",),
            destination="graveyard",
            reason=intent.reason,
            controlled_only=True,
            optional_if_missing=True,
            expected_zone_change_counter=card.zone_change_counter,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
    )
    return {"sacrificed": True, "card_ref": card.ref, "opponent": intent.opponent}


def execute_dalek_emperor_create_token_intent(
    sink: Any,
    intent: DalekEmperorCreateTokenIntent,
) -> tuple[str, ...]:
    """Create a 3/3 black Dalek artifact creature token with menace under ``intent.actor``."""
    from ..token_creation import create_tokens

    _require_resolving_item(sink, intent.stack_ref, intent.actor, DALEK_NAME)
    created = create_tokens(
        sink,
        intent.actor,
        name=intent.name,
        quantity=1,
        tapped=False,
        characteristics=thaw_value(intent.characteristics),
        reason=intent.reason,
    )
    return tuple(created)


# ---------------------------------------------------------------------------
# Registries & dispatchers
# ---------------------------------------------------------------------------

P2_B2_26_HANDLERS: tuple[Any, ...] = (
    BeastUntapSourceHandler(),
)

P2_B2_26_INTENT_TYPES = (
    BeastUntapSourceIntent,
    DalekEmperorSacrificeIntent,
    DalekEmperorCreateTokenIntent,
)


def bind_p2_b2_26_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == BEAST_UNTAP_OP:
        return bind_beast_untap_source(host, item, raw_effect)
    if op in (DALEK_CHOICE_OP, DALEK_SACRIFICE_OP):
        return bind_dalek_emperor_choice(host, item, raw_effect)
    return None


def execute_p2_b2_26_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, BeastUntapSourceIntent):
        return intent.actor, execute_beast_untap_source_intent(sink, intent)
    if isinstance(intent, DalekEmperorSacrificeIntent):
        return intent.actor, execute_dalek_emperor_sacrifice_intent(sink, intent)
    if isinstance(intent, DalekEmperorCreateTokenIntent):
        return intent.actor, execute_dalek_emperor_create_token_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_26 intent {type(intent).__name__}")


__all__ = [
    "BEAST_CAPABILITY",
    "BEAST_NAME",
    "BEAST_ORACLE_ID",
    "BEAST_RUNTIME_DEPS",
    "BEAST_TEMPLATE_ID",
    "BEAST_UNTAP_HANDLER_ID",
    "BEAST_UNTAP_OP",
    "BeastUntapSourceHandler",
    "BeastUntapSourceIntent",
    "DALEK_CAPABILITY",
    "DALEK_CHOICE_HANDLER_ID",
    "DALEK_CHOICE_OP",
    "DALEK_NAME",
    "DALEK_ORACLE_ID",
    "DALEK_RUNTIME_DEPS",
    "DALEK_SACRIFICE_HANDLER_ID",
    "DALEK_SACRIFICE_OP",
    "DALEK_TEMPLATE_ID",
    "DALEK_TOKEN_NAME",
    "DalekEmperorCreateTokenIntent",
    "DalekEmperorSacrificeIntent",
    "P2_B2_26_CAPABILITIES",
    "P2_B2_26_HANDLERS",
    "P2_B2_26_INTENT_TYPES",
    "P2_B2_26_OPS",
    "P2_B2_26_ORACLE_IDS",
    "bind_beast_untap_source",
    "bind_dalek_emperor_choice",
    "bind_p2_b2_26_effect",
    "dalek_token_characteristics",
    "execute_beast_untap_source_intent",
    "execute_dalek_emperor_create_token_intent",
    "execute_dalek_emperor_sacrifice_intent",
    "execute_p2_b2_26_intent",
]
