"""Stage B real runtime handlers, bindings, and intents for P2 Bundle ``p2-b2-31`` (``p2-sb-46``).

Covers 2 ``continuous.characteristics`` cards:
1. Etchings of the Chosen (``0114f97f-b196-4af1-90aa-eba164cb8f22``, ``{1}{W}{B}``)
   - Node 0 (``replacement_effect``): ``As this enchantment enters, choose a creature type.``
     Already exact+trusted via ``zone.entry.public_designation``.
   - Node 1 (``static_ability``): ``Creatures you control of the chosen type get +1/+1.``
     Already exact+trusted via ``continuous.characteristics.chosen_designation`` and
     ``continuous.power_toughness.fixed_anthem``.
   - Node 2 (``activated_ability``): ``{1}, Sacrifice a creature of the chosen type:
     Target creature you control gains indestructible until end of turn.``
     Wired via ``EtchingsSacrificeChoiceHandler`` (in ``p2_b2_31_choices``) and
     ``execute_etchings_sacrifice_and_grant_intent``. Uses ``ZoneTransitionKind.SACRIFICE``,
     CR 608.2b target revalidation (allows ANY creature you control per WotC ruling
     2019-06-14, fizzles if target left the battlefield including when the target itself
     was sacrificed), and Layer 6 ``temporary_keywords`` grant cleared at cleanup.
     Note: generic cost parsing for ``"Sacrifice a creature of the chosen type"`` in
     ``quorune/abilities.py`` / ``quorune/rules/activation/`` is outside Stage B hook
     scope; semantic program execution enforces the full sacrifice + target + keyword
     grant lifecycle cleanly.
2. Rose Tyler (``2f56de72-80d7-48c6-9b57-84fbd252c699``, ``{1}{W}``)
   - Node 0 (``static_ability``): ``Rose Tyler gets +1/+1 for each time counter on it.``
     Already exact+trusted via ``continuous.characteristics.query_count_modifier``.
   - Node 1 (``triggered_ability``): ``Bad Wolf — Whenever Rose Tyler attacks, put a
     time counter on it for each suspended card you own and each other permanent you
     control with a time counter on it.``
     Wired via ``RoseTylerBadWolfHandler`` and ``execute_rose_tyler_bad_wolf_intent``.
     Evaluates count once at resolution (CR 608.2h):
       * Suspended cards you own in exile (CR 702.62b via ``is_suspended_card`` —
         face-up, exiled, printed Suspend or ``grants_suspend``, >= 1 time counter).
       * Each *other* permanent you control on the battlefield (not phased out,
         excluding Rose Tyler itself) with >= 1 time counter.
     Places counters via ``place_counters`` so quantity replacement effects apply.
   - Node 2 (``keyword_ability``): ``Doctor's companion``
     Already exact+trusted via ``format.commander.pairing.doctors_companion``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..creature_subtypes import canonical_creature_subtype
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Constants & metadata
# ---------------------------------------------------------------------------

ETCHINGS_NAME = "Etchings of the Chosen"
ETCHINGS_ORACLE_ID = "0114f97f-b196-4af1-90aa-eba164cb8f22"
ETCHINGS_TEMPLATE_ID = "p2-b2-31-etchings-of-the-chosen-indestructible-v1"
ETCHINGS_CAPABILITY = "activation.etchings.sacrifice_chosen_type_grant_indestructible"
ETCHINGS_OP = "p2_b2_31_etchings_sacrifice_indestructible"
ETCHINGS_CHOICE_HANDLER_ID = "choice.p2-b2-31.etchings-sacrifice.v1"
ETCHINGS_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.entry.public_designation",
    "continuous.characteristics.chosen_designation",
    "continuous.power_toughness.fixed_anthem",
)

ROSE_TYLER_NAME = "Rose Tyler"
ROSE_TYLER_ORACLE_ID = "2f56de72-80d7-48c6-9b57-84fbd252c699"
ROSE_TYLER_TEMPLATE_ID = "p2-b2-31-rose-tyler-bad-wolf-v1"
ROSE_TYLER_CAPABILITY = "trigger.attack.rose_tyler_bad_wolf_time_counters"
ROSE_TYLER_OP = "p2_b2_31_rose_tyler_bad_wolf"
ROSE_TYLER_HANDLER_ID = "p2.b2_31.rose-tyler-bad-wolf.v1"
ROSE_TYLER_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
    "counter.placement.quantity_replacement",
)

P2_B2_31_CAPABILITIES: tuple[str, ...] = (
    ETCHINGS_CAPABILITY,
    ROSE_TYLER_CAPABILITY,
)

P2_B2_31_OPS: frozenset[str] = frozenset({
    ETCHINGS_OP,
    ROSE_TYLER_OP,
})


# ---------------------------------------------------------------------------
# Shared helpers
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


def _effective_type_parts_safe(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    if hasattr(host, "_effective_type_parts"):
        card_types, subtypes, supertypes = host._effective_type_parts(card)
        return (
            {str(t).casefold() for t in card_types},
            {str(s).casefold() for s in subtypes},
            {str(s).casefold() for s in supertypes},
        )
    from ..characteristic_evaluation import type_parts

    type_line = ""
    if hasattr(host, "_effective_card_data"):
        type_line = str(host._effective_card_data(card).get("type_line") or "")
    else:
        type_line = str(getattr(card, "type_line", "") or "")
    card_types, subtypes, supertypes = type_parts(type_line)
    return (
        {str(t).casefold() for t in card_types},
        {str(s).casefold() for s in subtypes},
        {str(s).casefold() for s in supertypes},
    )


def etchings_chosen_creature_type(source_card: Any) -> str | None:
    """Return canonical lowercase chosen creature type on ``source_card``, or ``None``."""
    if source_card is None:
        return None
    raw = source_card.annotations.get("chosen_creature_type")
    if not isinstance(raw, str) or not raw.strip():
        return None
    return canonical_creature_subtype(raw)


def etchings_eligible_sacrifice_cards(
    host: Any,
    actor: str,
    chosen_subtype: str | None,
) -> tuple[Any, ...]:
    """Return battlefield creatures controlled by ``actor`` of ``chosen_subtype``."""
    canonical = canonical_creature_subtype(chosen_subtype) if chosen_subtype else None
    if canonical is None:
        return ()
    target_subtype = canonical.casefold()
    eligible: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller != actor:
            continue
        card_types, subtypes, _supertypes = _effective_type_parts_safe(host, card)
        if "creature" in card_types and target_subtype in subtypes:
            eligible.append(card)
    eligible.sort(key=lambda c: c.ref)
    return tuple(eligible)


def rose_tyler_bad_wolf_breakdown(
    host: Any,
    controller: str,
    source_card: Any,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Return ``(suspended_card_refs, other_time_counter_permanent_refs)`` for Bad Wolf.

    - Suspended cards: owned by ``controller`` in exile, satisfying CR 702.62b via
      ``is_suspended_card(host, card)`` (face-up, exiled, printed Suspend or
      ``grants_suspend``, and ``time`` counters >= 1).
    - Other permanents: controlled by ``controller`` on the battlefield, not phased
      out, ``object_id != source_card.object_id``, and ``time`` counters >= 1.
    """
    from ..rules.suspend_external import is_suspended_card

    seen_suspended_ids: set[str] = set()
    suspended_refs: list[str] = []
    for seat in host.state.turn_order:
        player = host.state.players.get(seat)
        if player is None:
            continue
        for card_id in player.zones.get("exile", ()):
            if card_id in seen_suspended_ids:
                continue
            card = host.state.cards.get(card_id)
            if card is None or card.owner != controller:
                continue
            if is_suspended_card(host, card):
                seen_suspended_ids.add(card_id)
                suspended_refs.append(card.ref)

    seen_perm_ids: set[str] = set()
    other_perm_refs: list[str] = []
    source_object_id = source_card.object_id if source_card is not None else None
    for card in host.state.cards.values():
        if card.object_id in seen_perm_ids:
            continue
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller != controller:
            continue
        if source_object_id is not None and card.object_id == source_object_id:
            continue
        time_count = card.counters.get("time", 0)
        if type(time_count) is int and time_count > 0:
            seen_perm_ids.add(card.object_id)
            other_perm_refs.append(card.ref)

    suspended_refs.sort()
    other_perm_refs.sort()
    return tuple(suspended_refs), tuple(other_perm_refs)


def rose_tyler_bad_wolf_count(host: Any, controller: str, source_card: Any) -> int:
    """Return total Bad Wolf time counter count for ``Rose Tyler`` at resolution."""
    suspended_refs, other_perm_refs = rose_tyler_bad_wolf_breakdown(host, controller, source_card)
    return len(suspended_refs) + len(other_perm_refs)


# ---------------------------------------------------------------------------
# Card 1: Etchings of the Chosen — sacrifice chosen type, grant indestructible
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EtchingsSacrificeAndGrantIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    chosen_creature_type: str
    sacrifice_ref: str
    sacrifice_logical_object_id: str
    target_ref: str
    target_logical_object_id: str
    keyword: str = "Indestructible"
    reason: str = ""


def _bind_etchings_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    bound = dict(raw_effect)
    bound["actor"] = item.controller
    src_obj_id = str(getattr(item, "source_object_id", "") or "")
    bound["_source_object_id"] = src_obj_id
    ctx = getattr(item, "context", None)
    src_ref = str(ctx.get("source_ref") or "") if isinstance(ctx, Mapping) else ""
    chosen_type: str | None = None
    if src_obj_id:
        src_card = host.state.cards.get(src_obj_id)
        if src_card is not None:
            if not src_ref:
                src_ref = src_card.ref
            bound["_source_logical_object_id"] = src_card.logical_object_id
            chosen_type = etchings_chosen_creature_type(src_card)
    bound["_source_ref"] = src_ref or ETCHINGS_NAME
    if chosen_type is None and isinstance(getattr(item, "context", None), Mapping):
        raw_ctx_type = item.context.get("chosen_creature_type")
        if isinstance(raw_ctx_type, str) and raw_ctx_type.strip():
            chosen_type = canonical_creature_subtype(raw_ctx_type)
    if chosen_type is not None:
        bound["_chosen_creature_type"] = chosen_type

    targets = getattr(item, "targets", ()) or ()
    if targets:
        t0 = targets[0]
        target_ref = str(t0 if isinstance(t0, str) else getattr(t0, "ref", t0))
        bound["_target_ref"] = target_ref
        target_card = next((c for c in host.state.cards.values() if c.ref == target_ref), None)
        if target_card is not None:
            bound["_target_logical_object_id"] = target_card.logical_object_id
    return bound


def execute_etchings_sacrifice_and_grant_intent(
    sink: Any,
    intent: EtchingsSacrificeAndGrantIntent,
) -> dict[str, Any]:
    from ..zone_transitions import ZoneTransitionKind, ZoneTransitionOwner

    _require_resolving_item(sink, intent.stack_ref, intent.actor, ETCHINGS_NAME)

    if not intent.sacrifice_ref or not intent.chosen_creature_type:
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{ETCHINGS_NAME}: no eligible creature of the chosen type to sacrifice.",
            {
                "player": intent.actor,
                "source": intent.source_ref,
                "stack": intent.stack_ref,
                "chosen_creature_type": intent.chosen_creature_type,
            },
            importance=2,
        )
        return {
            "sacrificed": False,
            "fizzled": True,
            "indestructible_granted": False,
        }

    sac_card = next(
        (c for c in sink.state.cards.values() if c.ref == intent.sacrifice_ref),
        None,
    )
    canonical = canonical_creature_subtype(intent.chosen_creature_type)
    if canonical is None or sac_card is None or sac_card.zone != "battlefield" or sac_card.phased_out:
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{ETCHINGS_NAME}: chosen sacrifice is no longer on the battlefield.",
            {
                "player": intent.actor,
                "source": intent.source_ref,
                "sacrifice": intent.sacrifice_ref,
                "stack": intent.stack_ref,
            },
            importance=2,
        )
        return {"sacrificed": False, "fizzled": True, "indestructible_granted": False}

    sac_types, sac_subtypes, _sac_sup = _effective_type_parts_safe(sink, sac_card)
    if (
        sac_card.controller != intent.actor
        or (intent.sacrifice_logical_object_id and sac_card.logical_object_id != intent.sacrifice_logical_object_id)
        or "creature" not in sac_types
        or canonical.casefold() not in sac_subtypes
    ):
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{ETCHINGS_NAME}: chosen sacrifice is no longer a controlled creature of type {canonical}.",
            {
                "player": intent.actor,
                "source": intent.source_ref,
                "sacrifice": intent.sacrifice_ref,
                "chosen_creature_type": canonical,
                "stack": intent.stack_ref,
            },
            importance=2,
        )
        return {"sacrificed": False, "fizzled": True, "indestructible_granted": False}

    # Execute the sacrifice via the canonical zone-transition owner.
    owner = ZoneTransitionOwner(sink)
    owner.move_card(
        sac_card.object_id,
        "graveyard",
        reason=intent.reason or f"{ETCHINGS_NAME}: sacrifice a {canonical}",
        semantic_events=True,
        transition_kind=ZoneTransitionKind.SACRIFICE,
    )

    # CR 608.2b: revalidate target creature you control (ANY creature you control,
    # not restricted to the chosen type per WotC ruling 2019-06-14).
    # If the player sacrificed the targeted creature itself, it is no longer on the
    # battlefield here and the keyword grant fizzles cleanly.
    target = next(
        (c for c in sink.state.cards.values() if c.ref == intent.target_ref),
        None,
    )
    target_legal = (
        target is not None
        and target.zone == "battlefield"
        and not target.phased_out
        and target.controller == intent.actor
        and (not intent.target_logical_object_id or target.logical_object_id == intent.target_logical_object_id)
        and "creature" in _effective_type_parts_safe(sink, target)[0]
    )
    if not target_legal:
        sink._log(
            intent.actor,
            "ability.fizzle",
            f"{ETCHINGS_NAME}'s ability does not resolve; target creature is no longer legal.",
            {
                "player": intent.actor,
                "source": intent.source_ref,
                "target": intent.target_ref,
                "sacrificed": intent.sacrifice_ref,
                "stack": intent.stack_ref,
            },
            importance=2,
        )
        return {
            "sacrificed": True,
            "sacrificed_ref": intent.sacrifice_ref,
            "fizzled": True,
            "indestructible_granted": False,
        }

    keyword = intent.keyword or "Indestructible"
    existing_lower = {str(kw).casefold() for kw in target.temporary_keywords}
    granted = False
    if keyword.casefold() not in existing_lower:
        target.temporary_keywords.append(keyword)
        granted = True

    sink._log(
        intent.actor,
        "permanent.keyword.grant",
        f"{target.ref} gains {keyword} until end of turn.",
        {
            "object": target.ref,
            "player": intent.actor,
            "keyword": keyword,
            "sacrificed": intent.sacrifice_ref,
            "chosen_creature_type": canonical,
            "reason": intent.reason or ETCHINGS_NAME,
        },
        importance=2,
        changed_objects=[target.object_id],
    )
    return {
        "sacrificed": True,
        "sacrificed_ref": intent.sacrifice_ref,
        "fizzled": False,
        "target_ref": target.ref,
        "keyword": keyword,
        "indestructible_granted": granted,
    }


# ---------------------------------------------------------------------------
# Card 2: Rose Tyler — Bad Wolf attack trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RoseTylerBadWolfIntent:
    actor: str
    stack_ref: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str = ""


@dataclass(frozen=True, slots=True)
class RoseTylerBadWolfHandler:
    operation: str = ROSE_TYLER_OP
    handler_id: str = ROSE_TYLER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.rose_tyler_bad_wolf"
    rule_references: tuple[str, ...] = ("122.1", "508.1m", "603.2", "608.2h", "702.62b")
    capability_dependencies: tuple[str, ...] = ROSE_TYLER_RUNTIME_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Rose Tyler Bad Wolf trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        source_ref = context.source.card_ref or ROSE_TYLER_NAME
        intent = RoseTylerBadWolfIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_ref=source_ref,
            source_object_id=str(context.source.object_id or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def _bind_rose_tyler_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    bound = dict(raw_effect)
    src_obj_id = str(getattr(item, "source_object_id", "") or "")
    if src_obj_id:
        src_card = host.state.cards.get(src_obj_id)
        if src_card is not None:
            bound["_source_logical_object_id"] = src_card.logical_object_id
    return bound


def execute_rose_tyler_bad_wolf_intent(
    sink: Any,
    intent: RoseTylerBadWolfIntent,
) -> dict[str, Any]:
    from ..counter_placement import CounterPlacementRequest, place_counters

    _require_resolving_item(sink, intent.stack_ref, intent.actor, ROSE_TYLER_NAME)

    src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if (
        src_card is None
        or src_card.zone != "battlefield"
        or src_card.phased_out
        or (
            intent.source_logical_object_id
            and src_card.logical_object_id != intent.source_logical_object_id
        )
    ):
        sink._log(
            intent.actor,
            "trigger.noop",
            f"{ROSE_TYLER_NAME}'s Bad Wolf trigger resolved after it left the battlefield.",
            {"player": intent.actor, "source": intent.source_ref, "stack": intent.stack_ref},
            importance=1,
        )
        return {
            "source_on_battlefield": False,
            "suspended_count": 0,
            "other_permanent_count": 0,
            "total_count": 0,
            "counters_added": 0,
        }

    # CR 608.2h: count once when the trigger resolves.
    suspended_refs, other_perm_refs = rose_tyler_bad_wolf_breakdown(sink, intent.actor, src_card)
    total = len(suspended_refs) + len(other_perm_refs)
    counters_added = 0
    if total > 0:
        results = place_counters(
            sink,
            (
                CounterPlacementRequest(
                    subject_kind="permanent",
                    subject_id=src_card.object_id,
                    counter_name="time",
                    amount=total,
                    placing_player=intent.actor,
                    source_ref=intent.source_ref,
                ),
            ),
            reason=intent.reason or f"{ROSE_TYLER_NAME} — Bad Wolf",
        )
        if results:
            counters_added = max(0, results[0].after - results[0].before)

    sink._log(
        intent.actor,
        "permanent.counter.bad_wolf",
        f"{ROSE_TYLER_NAME} gains {counters_added} time counter(s) from Bad Wolf.",
        {
            "object": src_card.ref,
            "player": intent.actor,
            "suspended_refs": list(suspended_refs),
            "other_permanent_refs": list(other_perm_refs),
            "total_count": total,
            "counters_added": counters_added,
        },
        importance=2,
        changed_objects=[src_card.object_id] if counters_added > 0 else [],
    )
    return {
        "source_on_battlefield": True,
        "suspended_refs": suspended_refs,
        "other_permanent_refs": other_perm_refs,
        "suspended_count": len(suspended_refs),
        "other_permanent_count": len(other_perm_refs),
        "total_count": total,
        "counters_added": counters_added,
    }


# ---------------------------------------------------------------------------
# Binder & Dispatcher
# ---------------------------------------------------------------------------

def bind_p2_b2_31_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == ETCHINGS_OP:
        return _bind_etchings_effect(host, item, raw_effect)
    if op == ROSE_TYLER_OP:
        return _bind_rose_tyler_effect(host, item, raw_effect)
    return None


P2_B2_31_HANDLERS = (
    RoseTylerBadWolfHandler(),
)

P2_B2_31_INTENT_TYPES = (
    EtchingsSacrificeAndGrantIntent,
    RoseTylerBadWolfIntent,
)


def execute_p2_b2_31_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, EtchingsSacrificeAndGrantIntent):
        return intent.actor, execute_etchings_sacrifice_and_grant_intent(sink, intent)
    if isinstance(intent, RoseTylerBadWolfIntent):
        return intent.actor, execute_rose_tyler_bad_wolf_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b2_31 intent {type(intent).__name__}")


__all__ = [
    "ETCHINGS_CAPABILITY",
    "ETCHINGS_CHOICE_HANDLER_ID",
    "ETCHINGS_NAME",
    "ETCHINGS_OP",
    "ETCHINGS_ORACLE_ID",
    "ETCHINGS_RUNTIME_DEPS",
    "ETCHINGS_TEMPLATE_ID",
    "EtchingsSacrificeAndGrantIntent",
    "P2_B2_31_CAPABILITIES",
    "P2_B2_31_HANDLERS",
    "P2_B2_31_INTENT_TYPES",
    "P2_B2_31_OPS",
    "ROSE_TYLER_CAPABILITY",
    "ROSE_TYLER_HANDLER_ID",
    "ROSE_TYLER_NAME",
    "ROSE_TYLER_OP",
    "ROSE_TYLER_ORACLE_ID",
    "ROSE_TYLER_RUNTIME_DEPS",
    "ROSE_TYLER_TEMPLATE_ID",
    "RoseTylerBadWolfHandler",
    "RoseTylerBadWolfIntent",
    "bind_p2_b2_31_effect",
    "etchings_chosen_creature_type",
    "etchings_eligible_sacrifice_cards",
    "execute_etchings_sacrifice_and_grant_intent",
    "execute_p2_b2_31_intent",
    "execute_rose_tyler_bad_wolf_intent",
    "rose_tyler_bad_wolf_breakdown",
    "rose_tyler_bad_wolf_count",
]
