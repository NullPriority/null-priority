"""Neutral owner for equipped-creature attack power damage to a defending creature.

CR 113.7a, 120.1, 120.2a, 120.2b, 506.2, 508.3a, 508.5a, 603.3d, 608.2b, 608.2h, 613.1g:
"Whenever equipped creature attacks, it deals damage equal to its power to
target creature defending player controls."
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..attack_transition_model import AttackTransitionEvent
from ..attachment_references import SourceAttachmentSnapshot
from ..combat import resolve_defending_player
from ..creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_CAPABILITY,
    CREATURE_POWER_DAMAGE_MECHANIC,
    CREATURE_POWER_DAMAGE_OPERATION,
    OCCURRENCE_POWER_DAMAGE_CONTEXT,
    OCCURRENCE_POWER_DAMAGE_LKI,
    OCCURRENCE_POWER_DAMAGE_SOURCE,
    OCCURRENCE_POWER_DAMAGE_VERSION,
)
from ..event_counter_reference import event_object_identity
from ..replacement.immutable import FrozenMap, thaw_value


TEMPLATE = "equipped-attack-bite-defending-creature-v1"
EVENT = "creature.attacks"
ACTIVE_ZONE = "battlefield"
VARIANT = "equipped_creature_attacks"
DEFENDING_PLAYER_REF = "$context.defending_player"
EQUIPPED_ATTACK_CONDITION: dict[str, str] = {
    "field": "source_attachment_target_ref",
    "op": "eq",
    "value": "$context.card",
}

CORE_MECHANICS = (
    "cr-115-targets",
    "cr-120-damage",
    CREATURE_POWER_DAMAGE_MECHANIC,
)

# Reuses existing trusted capabilities (all supported on traditional,
# commander_duel, and commander_review). No new capability ID required.
DEPENDENCIES = (
    "attachment.reference.current_or_lki",
    "damage.amount.positive",
    CREATURE_POWER_DAMAGE_CAPABILITY,
    "damage.result.multitype_permanent",
    "damage.source.stack_current_or_lki",
    "resolution.event_object.fixed_result",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

_ALLOWED_SCHEMA_KEYS = frozenset(
    {"zones", "categories", "types_any", "controller_seat", "count"}
)
_DISALLOWED_COVERAGE = frozenset(
    {"one_or_more_event_batch", "intervening_condition"}
)


def equipped_attack_bite_effect() -> dict[str, Any]:
    """Return the canonical occurrence creature-power bite instruction."""
    return {
        "op": CREATURE_POWER_DAMAGE_OPERATION,
        "schema_version": OCCURRENCE_POWER_DAMAGE_VERSION,
        "kind": "bite",
        "source": OCCURRENCE_POWER_DAMAGE_SOURCE,
        "source_lki": OCCURRENCE_POWER_DAMAGE_LKI,
        "target": "$target.0",
        "target_must_be_creature": True,
    }


def equipped_attack_bite_target_schema(
    defending_player: str = DEFENDING_PLAYER_REF,
) -> dict[str, Any]:
    """Return the exact target schema for 'target creature defending player controls'."""
    if type(defending_player) is not str or not defending_player.strip():
        raise ValueError("Defending player seat must be a nonempty string")
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "controller_seat": defending_player,
        "count": 1,
    }


def _matches_exact_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    expected = equipped_attack_bite_effect()
    return (
        isinstance(raw, Mapping)
        and set(raw) == set(expected)
        and type(raw.get("schema_version")) is int
        and type(raw.get("target_must_be_creature")) is bool
        and raw == expected
    )


def _matches_exact_target_schema(
    target_schema: Any,
    *,
    defending_player: str = DEFENDING_PLAYER_REF,
) -> bool:
    if not isinstance(target_schema, Mapping):
        return False
    raw = thaw_value(target_schema)
    expected = equipped_attack_bite_target_schema(defending_player)
    return (
        isinstance(raw, Mapping)
        and set(raw) == _ALLOWED_SCHEMA_KEYS
        and type(raw.get("count")) is int
        and raw == expected
    )


def equipped_attack_bite_node_capabilities(
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return reused capability dependencies iff effect/schema/mechanics match exactly."""
    mechanics = {str(value).casefold() for value in mechanic_ids}
    if (
        not set(CORE_MECHANICS).issubset(mechanics)
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not _matches_exact_effect(effects[0])
        or not _matches_exact_target_schema(target_schema)
    ):
        return ()
    return DEPENDENCIES


def is_equipped_attack_bite_program(program: Any) -> bool:
    """True iff ``program`` is a closed equipped-attack defending-creature bite trigger."""
    if program is None:
        return False
    provenance = getattr(program, "provenance", None) or {}
    if provenance.get("template_id") not in {TEMPLATE, "fixed-typed-effect-public-attack-trigger-v1"}:
        return False
    return bool(equipped_attack_bite_program_dependencies(program, strict=False))


def equipped_attack_bite_program_dependencies(
    program: Any,
    *,
    strict: bool = True,
) -> tuple[str, ...]:
    """Validate and return capability dependencies for an equipped-attack bite trigger."""
    provenance = getattr(program, "provenance", None) or {}
    template_id = provenance.get("template_id")
    matches_shape = (
        getattr(program, "event", None) == EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and len(getattr(program, "effects", ())) == 1
        and _matches_exact_effect(program.effects[0])
        and _matches_exact_target_schema(getattr(program, "target_schema", None))
    )
    if template_id not in {TEMPLATE, "fixed-typed-effect-public-attack-trigger-v1"} and not matches_shape:
        return ()

    coverage = set(getattr(program, "coverage", ()))
    valid = (
        template_id in {TEMPLATE, "fixed-typed-effect-public-attack-trigger-v1"}
        and getattr(program, "event", None) == EVENT
        and getattr(program, "active_zone", None) == ACTIVE_ZONE
        and FrozenMap(thaw_value(getattr(program, "event_condition", None)) or {})
        == FrozenMap(EQUIPPED_ATTACK_CONDITION)
        and getattr(program, "cost_schema", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "trigger_limit", None) is None
        and getattr(program, "destination", None) is None
        and CURRENT_ABILITY_FRAGMENT_COVERAGE in coverage
        and not _DISALLOWED_COVERAGE.intersection(coverage)
        and len(getattr(program, "effects", ())) == 1
        and _matches_exact_effect(program.effects[0])
        and _matches_exact_target_schema(getattr(program, "target_schema", None))
    )
    if not valid:
        if strict:
            raise ValueError(
                "Equipped-attack bite requires the original equipped creature attack "
                "and one target creature controlled by the defending player"
            )
        return ()
    return DEPENDENCIES


def _sealed_attack_recipient(
    transition: AttackTransitionEvent,
    attacker_logical_id: str,
) -> Any:
    """Return the exact AttackRecipient for ``attacker_logical_id`` in ``transition``."""
    participant = next(
        (
            entry
            for entry in transition.participants
            if entry.logical_object_id == attacker_logical_id
        ),
        None,
    )
    if participant is None:
        raise ValueError(
            "Equipped-attack bite attacker is absent from the sealed attack transition"
        )
    assignment = next(
        (
            row
            for row in transition.assignments
            if row.attacker_object_id == participant.object_id
        ),
        None,
    )
    if assignment is None:
        raise ValueError(
            "Equipped-attack bite attacker assignment is absent from the sealed attack transition"
        )
    return assignment.recipient


def capture_equipped_attack_bite_context(
    host: Any,
    program: Any,
    event: str,
    context: Mapping[str, Any],
) -> dict[str, Any]:
    """Seal the attacking equipped creature's LKI snapshot and defending player.

    Reuses ``event_object_identity`` and ``occurrence_creature_power_snapshot``
    so canonical departure pinning and ``resolve_creature_power_damage`` handle
    Layer 7 power updates and CR 608.2h LKI automatically.
    """
    from ..creature_power_damage import occurrence_creature_power_snapshot

    if event != EVENT:
        raise ValueError("Equipped-attack bite cannot bind to a non-attack event")
    equipped_attack_bite_program_dependencies(program)
    if not isinstance(context, Mapping):
        raise ValueError("Equipped-attack bite requires a mapping event context")

    identity = event_object_identity(EVENT, context)
    attacker_logical_id = identity["logical_object_id"]
    attacker_object_id = attacker_logical_id.rpartition("@")[0]

    raw_transition = context.get("attack_transition")
    if not isinstance(raw_transition, Mapping):
        raise ValueError("Equipped-attack bite requires a sealed attack_transition")
    transition = AttackTransitionEvent.from_dict(thaw_value(raw_transition))
    recipient = _sealed_attack_recipient(transition, attacker_logical_id)

    defending_player = recipient.defending_player
    if (
        type(defending_player) is not str
        or not defending_player
        or defending_player not in host.active_seats
    ):
        raise ValueError("Equipped-attack bite defending player is not an active seat")
    context_defender = context.get("defending_player")
    if context_defender is not None and context_defender != defending_player:
        raise ValueError(
            "Equipped-attack bite context defending_player conflicts with attack_transition"
        )

    raw_attachment = context.get("source_attachment_snapshot")
    if raw_attachment is not None:
        attachment = SourceAttachmentSnapshot.from_dict(thaw_value(raw_attachment))
        if (
            attachment.attached_object is None
            or attachment.attached_object.logical_object_id != attacker_logical_id
        ):
            raise ValueError(
                "Equipped-attack bite attachment snapshot does not match attacking creature"
            )

    attacker = host.state.cards.get(attacker_object_id)
    if (
        attacker is None
        or attacker.zone != "battlefield"
        or attacker.phased_out
        or attacker.logical_object_id != attacker_logical_id
        or attacker.ref != identity["reference"]
    ):
        raise ValueError(
            "Equipped-attack bite requires the live attacking battlefield creature"
        )

    snapshot = occurrence_creature_power_snapshot(host, attacker)
    return {
        "card_object_identity": attacker_logical_id,
        "defending_player": defending_player,
        OCCURRENCE_POWER_DAMAGE_CONTEXT: snapshot,
    }


def resolve_equipped_attack_defending_player(host: Any, item: Any) -> str | None:
    """Resolve the sealed defending player for an equipped-attack bite stack item.

    Reuses ``quorune.combat.resolve_defending_player`` and cross-checks the
    sealed ``attack_transition`` when present so resolution never drifts to an
    unrelated opponent.
    """
    defender = resolve_defending_player(
        host,
        item,
        controller=getattr(item, "controller", None),
        exclude_controller=False,
    )
    if defender is None or defender not in host.active_seats:
        return None
    context = getattr(item, "context", None)
    if isinstance(context, Mapping) and isinstance(
        context.get("attack_transition"), Mapping
    ):
        identity = context.get("card_object_identity")
        if type(identity) is not str or not identity:
            return None
        transition = AttackTransitionEvent.from_dict(
            thaw_value(context["attack_transition"])
        )
        recipient = _sealed_attack_recipient(transition, identity)
        if defender != recipient.defending_player:
            raise ValueError(
                "Equipped-attack bite defending player conflicts with sealed attack_transition"
            )
    return defender


def bind_equipped_attack_bite_target_schema(
    host: Any,
    item: Any,
    schema: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Bind or verify the target schema against the sealed defending player."""
    if not isinstance(schema, Mapping):
        raise ValueError("Equipped-attack bite requires a target schema")
    defender = resolve_equipped_attack_defending_player(host, item)
    if defender is None:
        raise ValueError("Equipped-attack bite has no active sealed defending player")
    if _matches_exact_target_schema(schema, defending_player=DEFENDING_PLAYER_REF):
        return equipped_attack_bite_target_schema(defender)
    if _matches_exact_target_schema(schema, defending_player=defender):
        return equipped_attack_bite_target_schema(defender)
    raise ValueError(
        "Equipped-attack bite target schema does not match the sealed defending player"
    )


def validate_equipped_attack_bite_target(
    host: Any,
    target_ref: str,
    *,
    defending_player: str,
) -> bool:
    """True iff ``target_ref`` is a live battlefield creature controlled by ``defending_player``."""
    if (
        type(target_ref) is not str
        or not target_ref
        or defending_player not in host.active_seats
    ):
        return False
    card = next(
        (
            entry
            for entry in host.state.cards.values()
            if entry.ref == target_ref
            and entry.zone == "battlefield"
            and not entry.phased_out
        ),
        None,
    )
    if card is None or card.controller != defending_player:
        return False
    data = host._effective_card_data(card)
    card_types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    return "creature" in card_types


__all__ = [
    "ACTIVE_ZONE",
    "CORE_MECHANICS",
    "DEFENDING_PLAYER_REF",
    "DEPENDENCIES",
    "EQUIPPED_ATTACK_CONDITION",
    "EVENT",
    "TEMPLATE",
    "VARIANT",
    "bind_equipped_attack_bite_target_schema",
    "capture_equipped_attack_bite_context",
    "equipped_attack_bite_effect",
    "equipped_attack_bite_node_capabilities",
    "equipped_attack_bite_program_dependencies",
    "equipped_attack_bite_target_schema",
    "is_equipped_attack_bite_program",
    "resolve_equipped_attack_defending_player",
    "validate_equipped_attack_bite_target",
]
