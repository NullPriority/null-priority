"""Damage redirection rules for the simultaneous replacement batch."""

from dataclasses import replace
from hashlib import sha256
import json

from .immutable import thaw_value
from .model import ReplacementClass, ReplacementEffectError
from .operations import PreventAmount, PreventUsingShield, RedirectDamage


DAMAGE_SPLIT_ORIGIN = "damage_split_origin"
DAMAGE_RECIPIENT_TYPES_FIELD = "damage_recipient_types_v1"
_INFLUENCE = "damage_influence_v1"


def _source_key(ref):
    if type(ref) is not str or not ref:
        raise ReplacementEffectError("Missing damage modifier source")
    return sha256(ref.encode("utf-8")).hexdigest()


def _modifier_controller(facts, effect):
    controller = facts["shields"].get(effect.effect_id)
    if controller is None and not effect.effect_id.startswith("prevention.shield:"):
        controller = facts.get("modifier_sources", {}).get(_source_key(effect.source_id))
    if controller not in facts["seats"]:
        raise ReplacementEffectError("Missing damage modifier controller")
    return controller


def _planar_modifier(facts, effect):
    if effect.effect_id in facts["shields"]:
        return effect.effect_id in facts.get("planar_shields", ())
    return _source_key(effect.source_id) in facts.get("planar_modifiers", ())


def bind_nested_damage(parent, child, effect):
    """CR 614.16. The replacement creates the instruction, not the named damage source."""
    if _INFLUENCE in child.payload:
        raise ReplacementEffectError("Nested proposal cannot supply damage influence")
    if child.children:
        child = replace(child, children=tuple(
            bound for item in child.children
            if (bound := bind_nested_damage(parent, item, effect)) is not None
        ))
    if _INFLUENCE in parent.payload:
        facts = parent.payload[_INFLUENCE]
        controller = _modifier_controller(facts, effect)
        cause = {**facts, "origin": controller, "planar": _planar_modifier(facts, effect)}
        seat = child.chooser
        if child.kind == "damage":
            if child.payload.get("combat"):
                raise ReplacementEffectError("Nested effect damage cannot be combat damage")
            seat = _recipient_seat(child.payload)
            if seat != child.chooser:
                raise ReplacementEffectError("Inconsistent nested damage recipient")
        if not _reaches(cause, controller, seat, causing_effect=True):
            return None
        # A later replacement of an intermediate non-damage instruction
        # still needs the same frozen ring and modifier provenance.
        child = replace(child, payload={**child.payload, _INFLUENCE: cause})
    return child


def seal_damage_influence(state, event, *, host=None, effect_controller=None):
    """Freeze seat scopes, not card identities, in the replayable proposal."""
    from ..rules.influence_snapshot import EffectOrigin, influence_snapshot

    snapshot = influence_snapshot(state)
    if _INFLUENCE in event.payload:
        raise ReplacementEffectError("Damage requires a fresh typed influence snapshot")
    if snapshot is None:
        return event
    origin = event.payload.get("source_controller")
    if origin not in snapshot.seats:
        raise ReplacementEffectError("Unknown controller of damage source")
    controllers = {}
    planar_shields = []
    for shield in state.damage_prevention_shields:
        if shield.controller not in snapshot.seats or shield.effect_id in controllers:
            raise ReplacementEffectError("Invalid prevention shield controller or identity")
        controllers[shield.effect_id] = shield.controller
        if shield.planar_origin:
            planar_shields.append(shield.effect_id)
    kind = EffectOrigin.ORDINARY
    # Use the same public active zones and source refs as the static compiler.
    sources = {}
    planar_sources = []
    for card in getattr(state, "cards", {}).values():
        if card.zone not in {"battlefield", "command"} or card.phased_out:
            continue
        key = _source_key(card.ref)
        if (snapshot.planechase and card.zone == "command" and host is not None
                and not getattr(card, "face_down", False)):
            data = host._effective_card_data(card)
            types, _, _ = host._type_parts(str(data.get("type_line") or ""))
            if EffectOrigin.from_types(types) is EffectOrigin.PLANAR:
                planar_sources.append(key)
        if key in sources:
            raise ReplacementEffectError("Ambiguous damage modifier source")
        sources[key] = card.controller
    if event.payload.get("reason") == "damage_prevention_aftermath":
        # damage_prevention_aftermath prepares a child while the outer
        # resolving frame can still be live. Bind the shield, not that frame.
        prefix = "damage.prevention.aftermath:damage:"
        identity, _, index = event.event_id.removeprefix(prefix).rpartition(":")
        if (not event.event_id.startswith(prefix) or identity not in controllers
                or not index.isascii() or not index.isdecimal() or event.payload.get("combat")):
            raise ReplacementEffectError("Unbound prevention aftermath damage")
        origin = controllers[identity]
        if identity in planar_shields:
            kind = EffectOrigin.PLANAR
    elif not event.payload.get("combat"):
        from ..rules.influence_snapshot import DamageCause

        try:
            # A resolving frame remains authoritative. Otherwise an explicit
            # instruction actor may differ from the controller of the dealer.
            actor = origin if effect_controller is None else effect_controller
            zone = event.payload.get("source_zone") if actor == origin else None
            cause = DamageCause.read(state, actor, zone,
                                     tuple(event.payload.get("source_types", ())), event.payload.get("source_object_id"), host=host)
        except (ValueError, TypeError) as exc:
            raise ReplacementEffectError("Invalid damage ability origin") from exc
        origin, kind = cause.controller, cause.origin
        if origin not in snapshot.seats:
            raise ReplacementEffectError("Unknown controller of damage ability")
    facts = {
        "origin": origin, "shields": controllers, "planar": kind is EffectOrigin.PLANAR,
        "seats": snapshot.seats, "radii": snapshot.radii,
        "planechase": snapshot.planechase, "grand_melee": snapshot.grand_melee,
    }
    if planar_shields:
        facts["planar_shields"] = sorted(planar_shields)
    if planar_sources:
        facts["planar_modifiers"] = sorted(planar_sources)
    if sources:
        facts["modifier_sources"] = dict(sorted(sources.items()))
    return replace(event, payload={**event.payload, _INFLUENCE: facts})


def _reaches(facts, controller, seat, *, causing_effect=False):
    from ..rules.influence_snapshot import EffectOrigin, InfluenceSnapshot

    try:
        if (not isinstance(facts["seats"], (list, tuple))
                or not isinstance(facts["radii"], (list, tuple))):
            raise ValueError("Expected ordered damage influence data")
        snapshot = InfluenceSnapshot(
            tuple(facts["seats"]), tuple(facts["radii"]), facts["planechase"], facts["grand_melee"],
        )
        if type(facts["planar"]) is not bool or seat not in snapshot.seats:
            raise ValueError("Unknown damage endpoint or origin")
        planar = causing_effect and facts["planar"]
        origin = EffectOrigin.PLANAR if planar else EffectOrigin.ORDINARY
        return seat in snapshot.scope(controller, origin)
    except (KeyError, TypeError, ValueError) as exc:
        raise ReplacementEffectError("Invalid damage influence snapshot") from exc


def redirect_in_range(payload, operation):
    """CR 801.13a checks the causing spell/ability, not the redirector."""
    if _INFLUENCE not in payload or payload.get("combat"):
        return True
    facts = payload[_INFLUENCE]
    seat = operation.target if operation.target_kind == "player" else operation.target_controller
    return _reaches(facts, facts["origin"], seat, causing_effect=True)


def protection_identity(target, target_object_id, source):
    """Shared identity for generated protection, including redirected hits."""
    return (f"prevention.protection:{target}:{source}",
            f"rules:protection:{target_object_id or target}")


def _recipient_seat(payload):
    return (payload.get("target") if payload.get("target_kind") == "player"
            else payload.get("target_controller"))


def prevention_in_range(event, effect):
    """CR 801.13b. Re-evaluate the current recipient before every allocation."""
    if event.kind != "damage" or _INFLUENCE not in event.payload:
        return True
    facts = event.payload[_INFLUENCE]
    if not any(isinstance(op, (PreventAmount, PreventUsingShield))
               for op in (*effect.operations, *effect.decline_operations)):
        return True
    from .applicability import DAMAGE_SOURCE_RED_OR_ARTIFACT_FIELD

    payload = event.payload
    victim = _recipient_seat(payload)
    planar = False
    if effect.source_id.startswith("rules:protection:"):
        expected = protection_identity(payload.get("target"), payload.get("target_object_id"),
                                       payload.get("source"))
        if expected != (effect.effect_id, effect.source_id):
            raise ReplacementEffectError("Unbound protection prevention")
        # The protected player or permanent bears the static ability.
        controller = victim
    else:
        controller = _modifier_controller(facts, effect)
        planar = _planar_modifier(facts, effect)
    cause = {**facts, "planar": planar}
    # Use the compiler's endpoint predicates. A combat-only condition by
    # itself specifies neither endpoint. Pair predicates specify both.
    source = any(key in {"source", DAMAGE_SOURCE_RED_OR_ARTIFACT_FIELD}
                 or key.startswith("source_") for key in effect.conditions)
    target = any(key in {"target", DAMAGE_RECIPIENT_TYPES_FIELD}
                 or key.startswith(("target_", "source_and_target_"))
                 for key in effect.conditions)
    if source or not target:
        if not _reaches(cause, controller, payload.get("source_controller"), causing_effect=True):
            return False
    return (source and not target) or _reaches(cause, controller, victim, causing_effect=True)


def controller_redirection_conditions(controller, creatures_only, *, include_player: bool = True):
    conditions = {
        "amount": {"gt": 0},
        "target_controller": {"eq": controller},
        "target_kind": {"in": ["permanent", "player"] if include_player else ["permanent"]},
    }
    if creatures_only:
        conditions[DAMAGE_RECIPIENT_TYPES_FIELD] = (
            {"contains_any": ["creature", "player"]} if include_player else {"contains_any": ["creature"]}
        )
    return conditions


def finite_damage_redirection(effect):
    for operation in effect.operations:
        if isinstance(operation, RedirectDamage) and operation.maximum_damage is not None:
            return operation
    return None


def validate_finite_damage_redirection(effect, operations, declines):
    if any(isinstance(op, RedirectDamage) and op.maximum_damage is not None for op in (*operations, *declines)) and (
        effect.event_kind != "damage" or effect.replacement_class is not ReplacementClass.OTHER
        or effect.optional or len(operations) != 1 or declines
    ):
        raise ReplacementEffectError("Finite damage redirection is one mandatory damage replacement")


def validate_exclusive_damage_scope(effect, operations, declines):
    scope = effect.exclusive_damage_scope
    if scope is None:
        return
    if (
        type(scope) is not str or not scope or effect.event_kind != "damage"
        or effect.replacement_class is not ReplacementClass.OTHER or effect.optional or declines
        or len(operations) != 1 or not isinstance(operations[0], RedirectDamage)
        or operations[0].maximum_damage is not None or operations[0].target_kind != "permanent"
        or thaw_value(effect.conditions) not in (
            controller_redirection_conditions(scope, False),
            controller_redirection_conditions(scope, True),
            controller_redirection_conditions(scope, True, include_player=False),
        )
    ):
        raise ReplacementEffectError("An exclusive damage scope requires one mandatory controller-wide redirection")


def exclusive_damage_scope_effects(journal, effects):
    """Reuse the selected destination across the remaining rows of this occurrence."""
    scopes = {
        effect.effect_id: (
            effect.exclusive_damage_scope,
            DAMAGE_RECIPIENT_TYPES_FIELD in effect.conditions,
            "player" in effect.conditions.get("target_kind", {}).get("in", ()),
        )
        for effect in effects if effect.exclusive_damage_scope is not None
    }
    if not scopes:
        return effects
    chosen = {}
    for row in journal:
        scope = scopes.get(row.effect_id)
        if scope is not None and chosen.setdefault(scope, row.effect_id) != row.effect_id:
            raise ReplacementEffectError("One damage occurrence has conflicting redirection destinations")
    return tuple(effect for effect in effects if chosen.get(scopes.get(effect.effect_id), effect.effect_id) == effect.effect_id)


def same_damage_recipient(event, operation):
    return (
        event.payload.get("target_kind") == operation.target_kind == "permanent"
        and event.payload.get("target_object_id") == operation.target_object_id
        and event.payload.get("target_logical_object_id") == operation.target_logical_object_id
    )


def finite_damage_original_recipient_is_supported(effect, event):
    kind = event.payload.get("target_kind")
    if kind == "permanent":
        return True
    return (
        kind == "player" and event.affected_player is not None
        and effect.conditions.get("target_kind") == {"eq": "player"}
        and effect.conditions.get("target") == {"eq": event.affected_player}
    )


def split_finite_redirection(pending, effect, operation, effects):
    """Split only the bounded portion, preserving the original assignment."""
    from .applicability import canonical_effects, replacement_choice
    from .application import _apply_effect_operations

    event = pending.choice.event
    available = canonical_effects(effects)
    if (effect not in available or effect.effect_id not in pending.choice.options
            or finite_damage_redirection(effect) != operation
            or replacement_choice(event, available) != pending.choice):
        raise ReplacementEffectError("Finite redirection requires the current original offer")
    if pending.path or event.kind != "damage" or not finite_damage_original_recipient_is_supported(effect, event):
        raise ReplacementEffectError("Finite redirection requires its bound original damage recipient")
    amount = event.payload.get("amount")
    if type(amount) is not int or amount <= 0:
        raise ReplacementEffectError("Finite redirection requires positive damage")
    if amount <= operation.maximum_damage or same_damage_recipient(event, operation):
        return None

    payload = thaw_value(event.payload)
    history = dict(payload.get("replacement_choosers") or {})
    history[effect.effect_id] = event.chooser
    remainder = replace(
        event,
        payload={**payload, "amount": amount - operation.maximum_damage, "replacement_choosers": history},
        applied_effects=(*event.applied_effects, effect.effect_id),
    )
    if not redirect_in_range(payload, operation):
        return (remainder,)
    # Prior prevention and its result children belong to the original branch.
    from .operations import UNPREVENTABLE_DAMAGE_ATTEMPTS

    payload.pop("prevention_applied", None)
    payload.pop(UNPREVENTABLE_DAMAGE_ATTEMPTS, None)
    payload.update(amount=operation.maximum_damage, proposed_amount=0, prevented=0)
    payload[DAMAGE_SPLIT_ORIGIN] = payload.get(DAMAGE_SPLIT_ORIGIN, event.event_id)
    branch_key = json.dumps([event.event_id, effect.effect_id], separators=(",", ":"))
    branch = replace(event, event_id="damage.redirect:" + sha256(branch_key.encode("utf-8")).hexdigest(),
                     payload=payload, children=())
    # Conditions refer to the full assignment, before reducing its amount.
    redirected = _apply_effect_operations(branch, effect, effect.operations)
    return remainder, redirected


def coalesce_redirected_damage(events):
    """Damage from one original occurrence can reconverge before it is dealt."""
    if not any(DAMAGE_SPLIT_ORIGIN in event.payload for event in events):
        return events
    grouped = {}
    for event in events:
        payload = event.payload
        key = (payload.get(DAMAGE_SPLIT_ORIGIN, event.event_id), payload.get("target_kind"),
               payload.get("target_logical_object_id") or payload.get("target"))
        original = grouped.get(key)
        if original is None:
            grouped[key] = event
            continue
        combined = thaw_value(original.payload)
        for amount in ("proposed_amount", "amount", "prevented"):
            combined[amount] += payload[amount]
        grouped[key] = replace(original, payload=combined,
                               children=(*original.children, *event.children),
                               applied_effects=tuple(dict.fromkeys((*original.applied_effects, *event.applied_effects))))
    return tuple(grouped.values())
