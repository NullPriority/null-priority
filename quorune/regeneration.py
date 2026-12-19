from __future__ import annotations

"""Typed finite and continuous regeneration replacements (CR 701.19)."""

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence

from . import damage_results, tap_state
from .continuous_effect_model import ContinuousObjectIdentity


CONTROLLED_CREATURE_REGENERATION_CAPABILITY = "permanent.regeneration.controlled_creature_set"
CONTROLLED_CREATURE_REGENERATION_VERSION = 2


class RegenerationError(ValueError):
    """A regeneration-shield request is malformed or unsupported."""


@dataclass(frozen=True, slots=True)
class RegenerationSource:
    """Effective, recipient-bound static ability or prohibition, never a shield."""

    source: ContinuousObjectIdentity
    recipient: ContinuousObjectIdentity
    prohibits: bool = False

    def __post_init__(self):
        if (not isinstance(self.source, ContinuousObjectIdentity)
                or not isinstance(self.recipient, ContinuousObjectIdentity)
                or type(self.prohibits) is not bool):
            raise RegenerationError("Invalid continuous regeneration relationship")


# Closed layer-six grants on an Aura. An activated "Regenerate" ability
# and ordinary Umbra armor do not imply either static relationship.
AURA_REGENERATES = "Static regeneration of enchanted permanent"
AURA_PROHIBITS_REGENERATION = "Enchanted permanent can't be regenerated"
PERMANENT_PROHIBITS_REGENERATION = "Can't be regenerated"


def _attached_regeneration_sources(host, card, recipient):
    from .attachments import attached_object_identity
    from .characteristic_evaluation import type_parts
    from .keyword_abilities import normalized_characteristic_keywords

    cards = host.state.cards
    for key in sorted(getattr(card, "attachments", ())):
        aura = cards.get(key)
        if aura is None or attached_object_identity(cards, aura) != recipient:
            continue
        effective = host._effective_card_data(aura, ignore_face_down=False)
        if "aura" not in type_parts(str(effective.get("type_line") or ""))[1]:
            continue
        keywords = normalized_characteristic_keywords(effective)
        source = ContinuousObjectIdentity(aura.object_id, aura.logical_object_id)
        if AURA_REGENERATES.casefold() in keywords:
            yield RegenerationSource(source, recipient)
        if AURA_PROHIBITS_REGENERATION.casefold() in keywords:
            yield RegenerationSource(source, recipient, prohibits=True)


def current_regeneration_sources(host, card, data) -> tuple[RegenerationSource, ...]:
    """Read only evaluated grants. Do not infer abilities from printed text."""
    from .keyword_abilities import normalized_characteristic_keywords

    supplied = data.get("regeneration_sources", ())
    if not isinstance(supplied, tuple) or any(
        not isinstance(item, RegenerationSource) for item in supplied
    ):
        raise RegenerationError("Regeneration requires typed effective sources")
    recipient = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    active = set(_attached_regeneration_sources(host, card, recipient))
    if PERMANENT_PROHIBITS_REGENERATION.casefold() in normalized_characteristic_keywords(data):
        active.add(RegenerationSource(recipient, recipient, prohibits=True))
    for item in supplied:
        if item.recipient != recipient:
            continue
        source = host.state.cards.get(item.source.object_id)
        if (source is not None and source.object_id == item.source.object_id
                and source.zone == "battlefield" and not source.phased_out
                and source.logical_object_id == item.source.logical_object_id):
            active.add(item)
    return tuple(sorted(active, key=lambda item: (
        item.source.object_id, item.source.logical_object_id, item.prohibits,
    )))


def is_controlled_creature_regeneration(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "regenerate"
            and (effect.get("schema_version") == CONTROLLED_CREATURE_REGENERATION_VERSION
                 or effect.get("scope") == "controller_creatures"))


def controlled_creature_regeneration_effect():
    return {
        "op": "regenerate", "schema_version": CONTROLLED_CREATURE_REGENERATION_VERSION,
        "player": "$controller", "scope": "controller_creatures",
    }


def controlled_creature_regeneration_dependencies(effect):
    if (not is_controlled_creature_regeneration(effect)
            or dict(effect) != controlled_creature_regeneration_effect()
            or type(effect["schema_version"]) is not int):
        raise RegenerationError("Controlled creature regeneration requires its exact current-controller scope")
    return "permanent.regeneration.self_activation", CONTROLLED_CREATURE_REGENERATION_CAPABILITY


def bind_controlled_creature_regeneration(host, item, effect):
    from .continuous_effect_state import matching_battlefield_objects
    from .object_predicate import ObjectQuerySpec

    controlled_creature_regeneration_dependencies(effect)
    if item.controller not in host.active_seats:
        raise RegenerationError("Regeneration requires the active resolving controller")
    cards = matching_battlefield_objects(host, ObjectQuerySpec(
        zones=("battlefield",), controller=item.controller, types_all=("creature",),
    ))
    if not cards:
        return None
    return {
        "op": "regenerate", "schema_version": CONTROLLED_CREATURE_REGENERATION_VERSION, "player": item.controller,
        "members": tuple(
            {"ref": card.ref, "identity": ContinuousObjectIdentity(card.object_id, card.logical_object_id).to_dict()}
            for card in cards
        ),
    }


def controlled_regeneration_members(effect, actor):
    if (not is_controlled_creature_regeneration(effect)
            or set(effect) != {"op", "schema_version", "player", "members"}
            or type(effect["schema_version"]) is not int or effect["player"] != actor
            or not isinstance(effect["members"], (list, tuple)) or not effect["members"]):
        raise RegenerationError("Controlled creature regeneration requires its bound members and controller")
    members = []
    identities = set()
    refs = set()
    for member in effect["members"]:
        if (not isinstance(member, Mapping) or set(member) != {"ref", "identity"}
                or type(member["ref"]) is not str or not member["ref"]):
            raise RegenerationError("A regeneration set member requires its public reference and incarnation")
        identity = ContinuousObjectIdentity.from_dict(member["identity"])
        if identity.object_id in identities or member["ref"] in refs:
            raise RegenerationError("A regeneration set cannot repeat an object")
        identities.add(identity.object_id)
        refs.add(member["ref"])
        members.append((member["ref"], identity.logical_object_id))
    return tuple(members)


class RegenerationHost(Protocol):
    state: Any

    def _resolve_object(
        self,
        actor: str,
        ref: str,
        *,
        zones: set[str] | None = None,
    ) -> Any: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        summary: str,
        details: Mapping[str, Any] | None = None,
        *,
        importance: int = 1,
        changed_objects: Sequence[str] = (),
        changed_players: Sequence[str] = (),
    ) -> None: ...

    def _remove_object_from_combat(
        self,
        card: Any,
        *,
        reason: str,
    ) -> bool: ...


def create_regeneration_shield(
    host: RegenerationHost,
    object_ref: str,
    *,
    actor: str,
    reason: str,
    logical_object_id: str | None,
) -> str:
    """Create one identity-pinned, until-cleanup regeneration shield."""

    if any(
        type(value) is not str or not value
        for value in (object_ref, actor, reason)
    ) or (
        logical_object_id is not None
        and (type(logical_object_id) is not str or not logical_object_id)
    ):
        raise RegenerationError(
            "Regeneration requires actor, object, optional incarnation, and reason"
        )
    card = next(
        (
            candidate
            for candidate in host.state.cards.values()
            if candidate.ref == object_ref
        ),
        None,
    )
    if card is None:
        card = host._resolve_object(
            actor,
            object_ref,
            zones={"battlefield"},
        )
    expected_logical_object_id = logical_object_id or card.logical_object_id
    if (
        card.zone != "battlefield"
        or bool(card.phased_out)
        or card.logical_object_id != expected_logical_object_id
    ):
        return card.ref
    shields = getattr(card, "regeneration_shields", None)
    if type(shields) is not int or shields < 0:
        raise RegenerationError(
            "Regeneration shield state must be a nonnegative integer"
        )
    card.regeneration_shields = shields + 1
    host._log(
        actor,
        "permanent.regeneration.created",
        f"A regeneration shield was created for {card.ref}.",
        {
            "object": card.ref,
            "shields": card.regeneration_shields,
            "reason": reason,
        },
        importance=1,
        changed_objects=[card.object_id],
        changed_players=[card.controller],
    )
    return card.ref


def validate_regeneration_replacement(
    host: RegenerationHost,
    object_id: str,
    *,
    actor: str | None,
    reason: str,
    logical_object_id: str,
    expected_shields: int,
    static_source: RegenerationSource | None = None,
):
    """Check all mutation prerequisites before any member of a batch moves."""

    if any(
        type(value) is not str or not value
        for value in (object_id, reason, logical_object_id)
    ):
        raise RegenerationError(
            "Regeneration replacement requires object, incarnation, and reason"
        )
    if actor is not None and (type(actor) is not str or not actor):
        raise RegenerationError("Regeneration replacement actor is malformed")
    if static_source is not None and (
        not isinstance(static_source, RegenerationSource)
        or static_source.prohibits
        or static_source.recipient != ContinuousObjectIdentity(object_id, logical_object_id)
    ):
        raise RegenerationError("Invalid static regeneration replacement")
    if type(expected_shields) is not int or expected_shields < 0:
        raise RegenerationError("Invalid regeneration shield snapshot")
    if static_source is None and not expected_shields:
        raise RegenerationError("Regeneration replacement requires a positive shield snapshot")
    card = host.state.cards.get(object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or bool(card.phased_out)
        or card.logical_object_id != logical_object_id
        or type(card.regeneration_shields) is not int
        or card.regeneration_shields != expected_shields
    ):
        raise RegenerationError("Regeneration replacement state is stale")
    if type(card.tapped) is not bool:
        raise RegenerationError("Regeneration tap state is malformed")
    if type(card.marked_damage) is not int or card.marked_damage < 0:
        raise RegenerationError("Regeneration damage state is malformed")
    if type(card.deathtouch_damage) is not bool:
        raise RegenerationError("Regeneration Deathtouch state is malformed")

    return card


def apply_regeneration_replacement(
    host: RegenerationHost,
    object_id: str,
    *,
    actor: str | None,
    reason: str,
    logical_object_id: str,
    expected_shields: int,
    static_source: RegenerationSource | None = None,
) -> str:
    """Use the validated pre-move source even if it left in this batch."""
    card = validate_regeneration_replacement(
        host, object_id, actor=actor, reason=reason, logical_object_id=logical_object_id,
        expected_shields=expected_shields, static_source=static_source,
    )
    if static_source is None:
        card.regeneration_shields -= 1
    owner_actor = card.controller
    tap_state.set_permanent_tapped(
        host,
        card.ref,
        actor=owner_actor,
        tapped=True,
        reason=reason,
        logical_object_id=logical_object_id,
        log=False,
    )
    damage_results.clear_permanent_damage(
        host,
        card.object_id,
        logical_object_id=logical_object_id,
    )
    host._remove_object_from_combat(
        card,
        reason="regeneration replacement",
    )
    return card.ref


__all__ = [
    "AURA_PROHIBITS_REGENERATION",
    "AURA_REGENERATES",
    "PERMANENT_PROHIBITS_REGENERATION",
    "apply_regeneration_replacement",
    "RegenerationError",
    "RegenerationHost",
    "RegenerationSource",
    "create_regeneration_shield",
    "current_regeneration_sources",
]
