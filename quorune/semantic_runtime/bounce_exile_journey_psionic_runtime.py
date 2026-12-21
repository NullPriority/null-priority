"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-101`` (``p2-b3-41``).

Cards covered:
1. Journey to the Lost City (``a5f5e662-b32c-44f1-848d-0228f0fe1eb6``)
   - ``At the beginning of your upkeep, exile the top four cards of your library,
     then roll a d20.``
   - ``1—9 | You may put a land card from among those cards onto the battlefield.``
   - ``10—19 | Create a 2/2 green Wolf creature token, then put a +1/+1 counter
     on it for each creature card among those cards.``
   - ``20 | Put all permanent cards exiled with this enchantment onto the
     battlefield, then sacrifice it.``

2. Psionic Ritual (``1c3e6980-97fe-4e15-93a0-368280da8608``)
   - ``Replicate—Tap an untapped Horror you control.``
   - ``Exile target instant or sorcery card from a graveyard and copy it. You
     may cast the copy without paying its mana cost.``
   - ``Exile Psionic Ritual.``
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from random import Random
from typing import Any

from ..characteristic_evaluation import type_parts
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

JOURNEY_ORACLE_ID = "a5f5e662-b32c-44f1-848d-0228f0fe1eb6"
JOURNEY_NAME = "Journey to the Lost City"
JOURNEY_CAPABILITY = "trigger.upkeep.journey_to_the_lost_city_d20_exile"
JOURNEY_UPKEEP_OP = "p2_b3_41_journey_to_the_lost_city_upkeep"
JOURNEY_HANDLER_ID = "choice.p2_b3_41.journey_to_the_lost_city.v1"
JOURNEY_EXILE_LINK_KEY = "journey_to_the_lost_city_exiled_by"
JOURNEY_ROLL_EVENT = "p2.b3_41.journey_to_the_lost_city.rolled"
JOURNEY_RESOLVED_EVENT = "p2.b3_41.journey_to_the_lost_city.resolved"

WOLF_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "name": "Wolf",
    "type_line": "Token Creature — Wolf",
    "types": ["Creature"],
    "subtypes": ["Wolf"],
    "supertypes": [],
    "colors": ["G"],
    "power": 2,
    "toughness": 2,
    "mana_cost": "",
    "mana_value": 0,
    "keywords": [],
}

PSIONIC_RITUAL_ORACLE_ID = "1c3e6980-97fe-4e15-93a0-368280da8608"
PSIONIC_RITUAL_NAME = "Psionic Ritual"
PSIONIC_RITUAL_REPLICATE_CAPABILITY = "casting.additional_cost.replicate_tap_untapped_horror"
PSIONIC_RITUAL_RESOLVE_CAPABILITY = "spell.psionic_ritual.exile_gy_copy_cast_free"
PSIONIC_RITUAL_EXILE_SELF_CAPABILITY = "spell.psionic_ritual.exile_self"

PSIONIC_RITUAL_REPLICATE_OP = "p2_b3_41_psionic_ritual_replicate"
PSIONIC_RITUAL_RESOLVE_OP = "p2_b3_41_psionic_ritual_resolve"
PSIONIC_RITUAL_EXILE_SELF_OP = "p2_b3_41_psionic_ritual_exile_self"

PSIONIC_RITUAL_REPLICATE_HANDLER_ID = "choice.p2_b3_41.psionic_ritual_replicate.v1"
PSIONIC_RITUAL_RESOLVE_HANDLER_ID = "choice.p2_b3_41.psionic_ritual_resolve.v1"
PSIONIC_RITUAL_EXILE_SELF_HANDLER_ID = "choice.p2_b3_41.psionic_ritual_exile_self.v1"

PSIONIC_RITUAL_REPLICATE_SEMANTIC_KEY = "p2_b3_41:psionic_ritual_replicate:v1"
PSIONIC_RITUAL_REPLICATE_FIELD = "p2_b3_41_psionic_ritual_replicate"
PSIONIC_RITUAL_COPY_CREATED_EVENT = "p2.b3_41.psionic_ritual.copy_created"
PSIONIC_RITUAL_RESOLVED_EVENT = "p2.b3_41.psionic_ritual.resolved"
PSIONIC_RITUAL_EXILE_SELF_EVENT = "p2.b3_41.psionic_ritual.exiled_self"

P2_B3_41_ORACLE_IDS: dict[str, str] = {
    JOURNEY_NAME: JOURNEY_ORACLE_ID,
    PSIONIC_RITUAL_NAME: PSIONIC_RITUAL_ORACLE_ID,
}

P2_B3_41_OPS: frozenset[str] = frozenset(
    {
        JOURNEY_UPKEEP_OP,
        PSIONIC_RITUAL_REPLICATE_OP,
        PSIONIC_RITUAL_RESOLVE_OP,
        PSIONIC_RITUAL_EXILE_SELF_OP,
    }
)

_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
_INSTANT_OR_SORCERY_TYPES: frozenset[str] = frozenset({"instant", "sorcery"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_card_by_ref_b9c5f501 as _card_by_ref


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    db = getattr(host, "card_db", None)
    if db is not None:
        try:
            rec = db.lookup(card.printed_name)
        except Exception:
            rec = None
        if rec is not None and isinstance(getattr(rec, "type_line", None), str):
            return rec.type_line
    return ""


def _card_type_parts(host: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host, card)
    if not tl:
        return frozenset(), frozenset(), frozenset()
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(s.lower() for s in supertypes),
    )


def is_land_card(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "land" in types


def is_creature_card(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "creature" in types


def is_permanent_card(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return bool(types & _PERMANENT_TYPES)


def is_instant_or_sorcery_card(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return bool(types & _INSTANT_OR_SORCERY_TYPES)


def is_horror_card(host: Any, card: Any) -> bool:
    _, subtypes, _ = _card_type_parts(host, card)
    return "horror" in subtypes


def is_land_row(row: Any) -> bool:
    tl = str(getattr(row, "type_line", "") or "")
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "land" in {t.lower() for t in types}


def is_instant_or_sorcery_row(row: Any) -> bool:
    tl = str(getattr(row, "type_line", "") or "")
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return bool({t.lower() for t in types} & _INSTANT_OR_SORCERY_TYPES)


def _library_top_cards(host: Any, seat: str, count: int) -> list[Any]:
    player = host.state.players.get(seat)
    if player is None or count <= 0:
        return []
    lib_ids = list(player.zones.get("library", ()))
    top_ids = list(reversed(lib_ids[-count:]))
    return [host.state.cards[oid] for oid in top_ids if oid in host.state.cards]


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_objects: list[str] | None = None,
    changed_players: list[str] | None = None,
    actor: str = "system",
    importance: int = 1,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            details,
            importance=importance,
            changed_objects=changed_objects or [],
            changed_players=changed_players or [],
        )


def _deterministic_d20_roll(
    host: Any,
    *,
    source_object_id: str,
    stack_ref: str,
) -> int:
    seed = getattr(host.state.config, "seed", 0)
    turn_seq = getattr(host.state, "turn_sequence", 0)
    roll_key = f"{seed}|p2_b3_41:journey_d20:v1|{source_object_id}|{turn_seq}|{stack_ref}"
    return Random(roll_key).randint(1, 20)


# ---------------------------------------------------------------------------
# Card 1: Journey to the Lost City
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JourneyToTheLostCityIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    d20_roll: int
    chosen_land_ref: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.source_object_id, self.reason)):
            raise SemanticNodeError(
                "Journey to the Lost City intent requires nonempty actor, stack_ref, source_object_id, and reason"
            )
        if type(self.d20_roll) is not int or not (1 <= self.d20_roll <= 20):
            raise SemanticNodeError("Journey to the Lost City d20_roll must be an integer between 1 and 20")
        if self.chosen_land_ref is not None and (type(self.chosen_land_ref) is not str or not self.chosen_land_ref):
            raise SemanticNodeError("Journey to the Lost City chosen_land_ref must be None or a nonempty string")


def _execute_journey_to_the_lost_city(
    sink: Any,
    intent: JourneyToTheLostCityIntent,
) -> dict[str, Any]:
    top_cards = _library_top_cards(sink, intent.actor, 4)
    exiled_this_time: list[Any] = []
    exiled_refs: list[str] = []
    for card in top_cards:
        sink.move_card(
            card.object_id,
            "exile",
            reason=intent.reason,
        )
        if not isinstance(card.annotations, dict):
            card.annotations = {}
        card.annotations[JOURNEY_EXILE_LINK_KEY] = intent.source_object_id
        exiled_this_time.append(card)
        exiled_refs.append(card.ref)

    roll = intent.d20_roll
    _emit_event(
        sink,
        JOURNEY_ROLL_EVENT,
        f"{JOURNEY_NAME} rolled a {roll} on a d20 after exiling {len(exiled_refs)} card(s).",
        {
            "controller": intent.actor,
            "source_object_id": intent.source_object_id,
            "roll": roll,
            "exiled_refs": tuple(exiled_refs),
        },
        changed_objects=[c.object_id for c in exiled_this_time],
        changed_players=[intent.actor],
        actor=intent.actor,
    )

    land_put_ref: str | None = None
    wolf_token_ref: str | None = None
    counters_added = 0
    returned_refs: list[str] = []
    sacrificed_source = False

    if 1 <= roll <= 9:
        outcome_band = "1-9"
        if intent.chosen_land_ref is not None:
            candidate = next(
                (c for c in exiled_this_time if c.ref == intent.chosen_land_ref),
                None,
            )
            if candidate is None:
                raise SemanticNodeError(
                    f"Chosen land {intent.chosen_land_ref!r} was not among the cards exiled by {JOURNEY_NAME}"
                )
            if not is_land_card(sink, candidate):
                raise SemanticNodeError(
                    f"Chosen card {intent.chosen_land_ref!r} is not a land card"
                )
            sink.move_card(
                candidate.object_id,
                "battlefield",
                reason=intent.reason,
            )
            candidate.controller = intent.actor
            land_put_ref = candidate.ref
    elif 10 <= roll <= 19:
        outcome_band = "10-19"
        from ..token_creation import create_tokens

        created_refs = create_tokens(
            sink,
            intent.actor,
            name="Wolf",
            quantity=1,
            tapped=False,
            characteristics=dict(WOLF_TOKEN_CHARACTERISTICS),
            reason=intent.reason,
        )
        creature_count = sum(1 for c in exiled_this_time if is_creature_card(sink, c))
        if created_refs:
            wolf_card = _card_by_ref(sink, created_refs[0])
            if wolf_card is not None:
                wolf_token_ref = wolf_card.ref
                if creature_count > 0:
                    wolf_card.counters["+1/+1"] = (
                        int(wolf_card.counters.get("+1/+1", 0)) + creature_count
                    )
                    counters_added = creature_count
    else:
        outcome_band = "20"
        # Put ALL permanent cards exiled with this enchantment onto the battlefield.
        linked_exiled = [
            c
            for c in sink.state.cards.values()
            if c.zone == "exile"
            and isinstance(c.annotations, Mapping)
            and c.annotations.get(JOURNEY_EXILE_LINK_KEY) == intent.source_object_id
            and is_permanent_card(sink, c)
        ]
        linked_exiled.sort(key=lambda c: str(c.ref))
        for card in linked_exiled:
            sink.move_card(
                card.object_id,
                "battlefield",
                reason=intent.reason,
            )
            card.controller = intent.actor
            returned_refs.append(card.ref)

        source_card = sink.state.cards.get(intent.source_object_id)
        if (
            source_card is not None
            and source_card.zone == "battlefield"
            and source_card.controller == intent.actor
        ):
            sink.move_card(
                source_card.object_id,
                "graveyard",
                reason="sacrifice",
            )
            sacrificed_source = True

    result = {
        "roll": roll,
        "outcome_band": outcome_band,
        "exiled_refs": tuple(exiled_refs),
        "land_put_ref": land_put_ref,
        "wolf_token_ref": wolf_token_ref,
        "counters_added": counters_added,
        "returned_refs": tuple(returned_refs),
        "sacrificed_source": sacrificed_source,
    }
    _emit_event(
        sink,
        JOURNEY_RESOLVED_EVENT,
        f"{JOURNEY_NAME} resolved roll {roll} ({outcome_band}).",
        {
            "controller": intent.actor,
            "source_object_id": intent.source_object_id,
            **result,
        },
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return result


# ---------------------------------------------------------------------------
# Card 2: Psionic Ritual
# ---------------------------------------------------------------------------

def eligible_psionic_ritual_horrors(host: Any, seat: str) -> tuple[Any, ...]:
    """Return untapped, phased-in Horrors controlled by ``seat`` on the battlefield.

    Summoning sickness does not prevent tapping a creature to pay Replicate
    (CR 702.56a, CR 302.6).
    """
    eligible: list[Any] = []
    for card in host.state.cards.values():
        if (
            card.zone == "battlefield"
            and card.controller == seat
            and not getattr(card, "tapped", False)
            and not getattr(card, "phased_out", False)
            and is_horror_card(host, card)
        ):
            eligible.append(card)
    eligible.sort(key=lambda c: (str(c.ref), str(c.object_id)))
    return tuple(eligible)


def pay_psionic_ritual_replicate_cost(
    host: Any,
    seat: str,
    horror_refs: Sequence[str],
) -> dict[str, Any]:
    """Validate and pay Psionic Ritual's Replicate cost by tapping distinct untapped Horrors."""
    if not isinstance(horror_refs, (list, tuple)):
        raise SemanticNodeError("Psionic Ritual replicate horror_refs must be a sequence")
    seen_refs: set[str] = set()
    eligible_by_ref = {c.ref: c for c in eligible_psionic_ritual_horrors(host, seat)}
    chosen: list[Any] = []
    for ref in horror_refs:
        if type(ref) is not str or not ref:
            raise SemanticNodeError("Psionic Ritual replicate Horror ref must be a nonempty string")
        if ref in seen_refs:
            raise SemanticNodeError(f"Duplicate Horror ref {ref!r} in Psionic Ritual replicate payment")
        seen_refs.add(ref)
        card = eligible_by_ref.get(ref)
        if card is None:
            raise SemanticNodeError(f"{ref!r} is not an eligible untapped Horror controlled by {seat}")
        chosen.append(card)

    tapped_oids: list[str] = []
    tapped_refs: list[str] = []
    tapped_logical_ids: list[str] = []
    for card in chosen:
        card.tapped = True
        tapped_oids.append(card.object_id)
        tapped_refs.append(card.ref)
        tapped_logical_ids.append(card.logical_object_id)
        _emit_event(
            host,
            "permanent.tap",
            f"{card.ref} tapped to pay {PSIONIC_RITUAL_NAME} replicate cost.",
            {
                "object": card.ref,
                "player": seat,
                "reason": "replicate_cost",
            },
            changed_objects=[card.object_id],
            actor=seat,
        )

    return {
        "schema_version": 1,
        "kind": "tap_untapped_horror",
        "count": len(chosen),
        "tapped_object_ids": tuple(tapped_oids),
        "tapped_refs": tuple(tapped_refs),
        "tapped_logical_ids": tuple(tapped_logical_ids),
    }


def validate_psionic_ritual_replicate_fact(fact: Any) -> dict[str, Any]:
    if not isinstance(fact, Mapping):
        raise ValueError("Psionic Ritual replicate fact must be a mapping")
    if fact.get("schema_version") != 1 or fact.get("kind") != "tap_untapped_horror":
        raise ValueError("Psionic Ritual replicate fact schema or kind mismatch")
    count = fact.get("count")
    if type(count) is not int or count < 0:
        raise ValueError("Psionic Ritual replicate count must be a non-negative integer")
    tapped_oids = tuple(fact.get("tapped_object_ids") or ())
    tapped_refs = tuple(fact.get("tapped_refs") or ())
    tapped_logical_ids = tuple(fact.get("tapped_logical_ids") or ())
    if (
        len(tapped_oids) != count
        or len(tapped_refs) != count
        or len(tapped_logical_ids) != count
        or len(set(tapped_oids)) != count
    ):
        raise ValueError("Psionic Ritual replicate tapped identities do not match count")
    return {
        "schema_version": 1,
        "kind": "tap_untapped_horror",
        "count": count,
        "tapped_object_ids": tapped_oids,
        "tapped_refs": tapped_refs,
        "tapped_logical_ids": tapped_logical_ids,
    }


def legal_psionic_ritual_targets(host: Any) -> tuple[str, ...]:
    """Return sorted refs of instant or sorcery cards in any graveyard."""
    refs: list[str] = []
    for card in host.state.cards.values():
        if card.zone == "graveyard" and is_instant_or_sorcery_card(host, card):
            refs.append(str(card.ref))
    refs.sort()
    return tuple(refs)


def psionic_ritual_replicate_trigger_items(
    host: Any,
    *,
    spell: Any,
    card: Any,
    program: Any,
    replicate_fact: Mapping[str, Any],
) -> tuple[Any, ...]:
    """Build the single Replicate cast trigger for Psionic Ritual when ``count >= 1``."""
    from ..entity_models import StackItem
    from ..storm import spell_copy_template

    fact = validate_psionic_ritual_replicate_fact(replicate_fact)
    count = fact["count"]
    if count == 0:
        return ()
    template = spell_copy_template(host, spell, program)
    template["original_card_oracle_id"] = card.oracle_id
    template["original_card_printed_name"] = card.printed_name
    ref = host._next_ref("S")
    item = StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=spell.controller,
        label=f"{spell.label} — Replicate",
        source_object_id=card.object_id,
        semantic_key=PSIONIC_RITUAL_REPLICATE_SEMANTIC_KEY,
        visibility=list(host.seats),
        context={
            "event": "spell.cast",
            "copy_count": count,
            "copy_template": template,
            PSIONIC_RITUAL_REPLICATE_FIELD: fact,
            "psionic_ritual_retarget": True,
        },
    )
    return (item,)


@dataclass(frozen=True, slots=True)
class PsionicRitualReplicateCopiesIntent:
    actor: str
    stack_ref: str
    copy_count: int
    chosen_targets: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "Psionic Ritual replicate intent requires nonempty actor, stack_ref, and reason"
            )
        if type(self.copy_count) is not int or self.copy_count < 1:
            raise SemanticNodeError("Psionic Ritual replicate copy_count must be a positive integer")
        if len(self.chosen_targets) != self.copy_count:
            raise SemanticNodeError("Psionic Ritual chosen_targets length must equal copy_count")
        for ref in self.chosen_targets:
            if type(ref) is not str or not ref:
                raise SemanticNodeError("Psionic Ritual copy target ref must be a nonempty string")


def _execute_psionic_ritual_replicate_copies(
    sink: Any,
    intent: PsionicRitualReplicateCopiesIntent,
) -> tuple[str, ...]:
    from ..entity_models import CardInstance, StackItem

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Psionic Ritual replicate requires its current resolving stack trigger")

    template = item.context.get("copy_template")
    if not isinstance(template, Mapping):
        raise SemanticNodeError("Psionic Ritual replicate trigger lost its copy_template")

    fact = validate_psionic_ritual_replicate_fact(item.context.get(PSIONIC_RITUAL_REPLICATE_FIELD))
    if fact["count"] != intent.copy_count:
        raise SemanticNodeError("Psionic Ritual replicate copy_count does not match payment fact")

    orig_targets = list(template.get("targets") or ())
    legal_refs = set(legal_psionic_ritual_targets(sink))
    for t_ref in intent.chosen_targets:
        if t_ref not in legal_refs and t_ref not in orig_targets:
            raise SemanticNodeError(f"Illegal target {t_ref!r} for Psionic Ritual replicate copy")

    orig_card = sink.state.cards.get(template.get("card_object_id"))
    oracle_id = (
        str(template.get("original_card_oracle_id") or "")
        or (orig_card.oracle_id if orig_card is not None else PSIONIC_RITUAL_ORACLE_ID)
    )
    printed_name = (
        str(template.get("original_card_printed_name") or "")
        or (orig_card.printed_name if orig_card is not None else PSIONIC_RITUAL_NAME)
    )

    created_stack_refs: list[str] = []
    for target_ref in intent.chosen_targets:
        copy_card_ref = sink._next_ref("C")
        copy_oid = sink._stable_runtime_id("card", copy_card_ref)
        copy_card = CardInstance(
            object_id=copy_oid,
            ref=copy_card_ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            owner=intent.actor,
            controller=intent.actor,
            zone="stack",
            object_kind="spell_copy",
        )
        sink.state.cards[copy_oid] = copy_card
        stack_ref = sink._next_ref("S")
        target_card = _card_by_ref(sink, target_ref)
        copy_item = StackItem(
            stack_id=sink._stable_runtime_id("stack", stack_ref),
            ref=stack_ref,
            kind="spell",
            controller=intent.actor,
            label=f"{printed_name} (copy)",
            source_object_id=copy_oid,
            card_object_id=copy_oid,
            targets=[target_ref],
            visibility=list(sink.seats),
            context={
                "is_copy": True,
                "target_refs": [target_ref],
                "target_logical_ids": (
                    [target_card.logical_object_id] if target_card is not None else []
                ),
                "replicated_from": item.source_object_id,
            },
        )
        sink.state.stack.append(copy_item)
        created_stack_refs.append(stack_ref)
        _emit_event(
            sink,
            PSIONIC_RITUAL_COPY_CREATED_EVENT,
            f"Created replicate copy {stack_ref} of {printed_name} targeting {target_ref}.",
            {
                "controller": intent.actor,
                "stack_ref": stack_ref,
                "target_ref": target_ref,
                "is_copy": True,
            },
            changed_objects=[copy_oid],
            changed_players=[intent.actor],
            actor=intent.actor,
        )
    return tuple(created_stack_refs)


@dataclass(frozen=True, slots=True)
class PsionicRitualResolveIntent:
    actor: str
    stack_ref: str
    target_ref: str | None
    expected_target_logical_id: str | None
    cast_copy: bool
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "Psionic Ritual resolve intent requires nonempty actor, stack_ref, and reason"
            )
        if self.target_ref is not None and (type(self.target_ref) is not str or not self.target_ref):
            raise SemanticNodeError("Psionic Ritual target_ref must be None or a nonempty string")
        if type(self.cast_copy) is not bool:
            raise SemanticNodeError("Psionic Ritual cast_copy must be a boolean")


def _execute_psionic_ritual_resolve(
    sink: Any,
    intent: PsionicRitualResolveIntent,
) -> dict[str, Any]:
    from ..entity_models import CardInstance, StackItem

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Psionic Ritual resolve requires its current resolving stack item")

    target_card = _card_by_ref(sink, intent.target_ref) if intent.target_ref else None
    target_legal = bool(
        target_card is not None
        and target_card.zone == "graveyard"
        and is_instant_or_sorcery_card(sink, target_card)
        and (
            intent.expected_target_logical_id is None
            or target_card.logical_object_id == intent.expected_target_logical_id
        )
    )

    if not target_legal or target_card is None:
        item.context["p2_b3_41_fizzled"] = True
        _emit_event(
            sink,
            PSIONIC_RITUAL_RESOLVED_EVENT,
            f"{PSIONIC_RITUAL_NAME} fizzled: target is no longer a legal instant or sorcery card in a graveyard.",
            {
                "controller": intent.actor,
                "fizzled": True,
                "target_ref": intent.target_ref,
                "exiled_ref": None,
                "copy_cast": False,
                "copy_stack_ref": None,
            },
            changed_players=[intent.actor],
            actor=intent.actor,
        )
        return {
            "fizzled": True,
            "exiled_ref": None,
            "copy_cast": False,
            "copy_stack_ref": None,
        }

    # Exile target instant or sorcery card from graveyard.
    sink.move_card(
        target_card.object_id,
        "exile",
        reason=intent.reason,
    )
    copy_stack_ref: str | None = None
    if intent.cast_copy:
        copy_card_ref = sink._next_ref("C")
        copy_oid = sink._stable_runtime_id("card", copy_card_ref)
        copy_card = CardInstance(
            object_id=copy_oid,
            ref=copy_card_ref,
            oracle_id=target_card.oracle_id,
            printed_name=target_card.printed_name,
            owner=intent.actor,
            controller=intent.actor,
            zone="stack",
            object_kind="card_copy",
        )
        sink.state.cards[copy_oid] = copy_card
        stack_ref = sink._next_ref("S")
        copy_item = StackItem(
            stack_id=sink._stable_runtime_id("stack", stack_ref),
            ref=stack_ref,
            kind="spell",
            controller=intent.actor,
            label=f"{target_card.printed_name} (copy)",
            source_object_id=copy_oid,
            card_object_id=copy_oid,
            targets=[],
            visibility=list(sink.seats),
            context={
                "is_copy": True,
                "cast_without_paying_mana_cost": True,
                "copied_from_exiled_ref": target_card.ref,
            },
        )
        sink.state.stack.append(copy_item)
        copy_stack_ref = stack_ref
        _emit_event(
            sink,
            PSIONIC_RITUAL_COPY_CREATED_EVENT,
            f"Cast copy {stack_ref} of {target_card.printed_name} without paying its mana cost.",
            {
                "controller": intent.actor,
                "exiled_ref": target_card.ref,
                "copy_stack_ref": stack_ref,
                "cast_without_paying_mana_cost": True,
            },
            changed_objects=[copy_oid, target_card.object_id],
            changed_players=[intent.actor],
            actor=intent.actor,
        )

    result = {
        "fizzled": False,
        "exiled_ref": target_card.ref,
        "copy_cast": intent.cast_copy,
        "copy_stack_ref": copy_stack_ref,
    }
    _emit_event(
        sink,
        PSIONIC_RITUAL_RESOLVED_EVENT,
        f"{PSIONIC_RITUAL_NAME} exiled {target_card.printed_name}"
        + (" and cast a copy without paying its mana cost." if intent.cast_copy else " (declined to cast copy)."),
        {
            "controller": intent.actor,
            "target_ref": intent.target_ref,
            **result,
        },
        changed_objects=[target_card.object_id],
        changed_players=[intent.actor],
        actor=intent.actor,
    )
    return result


@dataclass(frozen=True, slots=True)
class PsionicRitualExileSelfIntent:
    actor: str
    stack_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError(
                "Psionic Ritual exile-self intent requires nonempty actor, stack_ref, and reason"
            )


def _execute_psionic_ritual_exile_self(
    sink: Any,
    intent: PsionicRitualExileSelfIntent,
) -> dict[str, Any]:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Psionic Ritual exile-self requires its current resolving stack item")

    if item.context.get("p2_b3_41_fizzled") is True:
        return {"exiled_self": False, "reason": "fizzled"}

    card = sink.state.cards.get(item.card_object_id) if item.card_object_id else None
    if (
        item.context.get("is_copy") is True
        or (card is not None and getattr(card, "object_kind", "card") in ("spell_copy", "card_copy"))
    ):
        return {"exiled_self": False, "reason": "copy"}

    if card is not None and card.zone == "stack":
        sink.move_card(
            card.object_id,
            "exile",
            reason=intent.reason,
        )
        item.context["p2_b3_41_exiled_self"] = True
        item.context["destination_override"] = "exile"
        _emit_event(
            sink,
            PSIONIC_RITUAL_EXILE_SELF_EVENT,
            f"Exiled {PSIONIC_RITUAL_NAME}.",
            {
                "controller": intent.actor,
                "card_ref": card.ref,
            },
            changed_objects=[card.object_id],
            changed_players=[intent.actor],
            actor=intent.actor,
        )
        return {"exiled_self": True, "card_ref": card.ref}

    return {"exiled_self": False, "reason": "missing_card"}


# ---------------------------------------------------------------------------
# Intent registry & dispatcher
# ---------------------------------------------------------------------------

P2_B3_41_INTENT_TYPES: tuple[type[Any], ...] = (
    JourneyToTheLostCityIntent,
    PsionicRitualReplicateCopiesIntent,
    PsionicRitualResolveIntent,
    PsionicRitualExileSelfIntent,
)


def execute_p2_b3_41_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, JourneyToTheLostCityIntent):
        return intent.actor, _execute_journey_to_the_lost_city(sink, intent)
    if isinstance(intent, PsionicRitualReplicateCopiesIntent):
        return intent.actor, _execute_psionic_ritual_replicate_copies(sink, intent)
    if isinstance(intent, PsionicRitualResolveIntent):
        return intent.actor, _execute_psionic_ritual_resolve(sink, intent)
    if isinstance(intent, PsionicRitualExileSelfIntent):
        return intent.actor, _execute_psionic_ritual_exile_self(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-41 intent: {intent!r}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_41_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == JOURNEY_UPKEEP_OP:
        if raw_effect.get("p2_b3_41_version") != 1:
            raise ValueError("Journey to the Lost City effect requires p2_b3_41_version == 1")
        source_oid = str(item.source_object_id or item.context.get("source_object_id") or "")
        if not source_oid:
            raise ValueError("Journey to the Lost City trigger requires source_object_id")
        override = item.context.get("d20_roll_override")
        if type(override) is int and 1 <= override <= 20:
            roll = override
        else:
            roll = _deterministic_d20_roll(
                host,
                source_object_id=source_oid,
                stack_ref=str(item.ref),
            )
        top_cards = _library_top_cards(host, item.controller, 4)
        preview_land_refs = tuple(
            str(c.ref) for c in top_cards if is_land_card(host, c)
        )
        return {
            "op": JOURNEY_UPKEEP_OP,
            "p2_b3_41_version": 1,
            "_actor": item.controller,
            "_stack_ref": item.ref,
            "_source_object_id": source_oid,
            "_d20_roll": roll,
            "_preview_land_refs": preview_land_refs,
        }

    if op == PSIONIC_RITUAL_REPLICATE_OP:
        if raw_effect.get("p2_b3_41_version") != 1:
            raise ValueError("Psionic Ritual replicate effect requires p2_b3_41_version == 1")
        if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
            raise ValueError("Psionic Ritual replicate requires a resolving triggered ability")
        fact = validate_psionic_ritual_replicate_fact(item.context.get(PSIONIC_RITUAL_REPLICATE_FIELD))
        count = fact["count"]
        template = item.context.get("copy_template")
        if count < 1 or not isinstance(template, Mapping):
            raise ValueError("Psionic Ritual replicate trigger lost its copy template")
        return {
            "op": PSIONIC_RITUAL_REPLICATE_OP,
            "p2_b3_41_version": 1,
            "_actor": item.controller,
            "_stack_ref": item.ref,
            "copy_count": count,
            "original_targets": list(template.get("targets") or ()),
            "subtype": str(raw_effect.get("subtype") or "horror"),
        }

    if op == PSIONIC_RITUAL_RESOLVE_OP:
        if raw_effect.get("p2_b3_41_version") != 1:
            raise ValueError("Psionic Ritual resolve effect requires p2_b3_41_version == 1")
        targets = list(getattr(item, "targets", ()) or ())
        target_ref = str(targets[0]) if targets else None
        target_logical_ids = list(item.context.get("target_logical_ids") or ())
        expected_logical_id = (
            str(target_logical_ids[0])
            if target_logical_ids
            else None
        )
        return {
            "op": PSIONIC_RITUAL_RESOLVE_OP,
            "p2_b3_41_version": 1,
            "_actor": item.controller,
            "_stack_ref": item.ref,
            "_target_ref": target_ref,
            "_expected_target_logical_id": expected_logical_id,
        }

    if op == PSIONIC_RITUAL_EXILE_SELF_OP:
        if raw_effect.get("p2_b3_41_version") != 1:
            raise ValueError("Psionic Ritual exile-self effect requires p2_b3_41_version == 1")
        return {
            "op": PSIONIC_RITUAL_EXILE_SELF_OP,
            "p2_b3_41_version": 1,
            "_actor": item.controller,
            "_stack_ref": item.ref,
        }

    return None


@dataclass(frozen=True, slots=True)
class PsionicRitualReplicateHandler:
    operation: str = PSIONIC_RITUAL_REPLICATE_OP
    handler_id: str = PSIONIC_RITUAL_REPLICATE_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.additional_cost"
    event: str = "cast.cost"
    rule_references: tuple[str, ...] = ("702.56a", "707.10", "115.7d")
    capability_dependencies: tuple[str, ...] = (PSIONIC_RITUAL_REPLICATE_CAPABILITY,)

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        del effect, context
        return IntentPlan(self.operation, self.handler_id, ())


@dataclass(frozen=True, slots=True)
class PsionicRitualResolveHandler:
    operation: str = PSIONIC_RITUAL_RESOLVE_OP
    handler_id: str = PSIONIC_RITUAL_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.effect"
    event: str = "resolve"
    rule_references: tuple[str, ...] = ("406.3", "608.2b", "707.12")
    capability_dependencies: tuple[str, ...] = (PSIONIC_RITUAL_RESOLVE_CAPABILITY,)

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        del effect, context
        return IntentPlan(self.operation, self.handler_id, ())


@dataclass(frozen=True, slots=True)
class PsionicRitualExileSelfHandler:
    operation: str = PSIONIC_RITUAL_EXILE_SELF_OP
    handler_id: str = PSIONIC_RITUAL_EXILE_SELF_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.effect"
    event: str = "resolve"
    rule_references: tuple[str, ...] = ("406.3", "608.2n")
    capability_dependencies: tuple[str, ...] = (PSIONIC_RITUAL_EXILE_SELF_CAPABILITY,)

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        del effect, context
        return IntentPlan(self.operation, self.handler_id, ())


P2_B3_41_HANDLERS: tuple[Any, ...] = (
    PsionicRitualReplicateHandler(),
    PsionicRitualResolveHandler(),
    PsionicRitualExileSelfHandler(),
)


__all__ = [
    "P2_B3_41_HANDLERS",
    "JOURNEY_CAPABILITY",
    "JOURNEY_EXILE_LINK_KEY",
    "JOURNEY_HANDLER_ID",
    "JOURNEY_NAME",
    "JOURNEY_ORACLE_ID",
    "JOURNEY_RESOLVED_EVENT",
    "JOURNEY_ROLL_EVENT",
    "JOURNEY_UPKEEP_OP",
    "JourneyToTheLostCityIntent",
    "P2_B3_41_INTENT_TYPES",
    "P2_B3_41_OPS",
    "P2_B3_41_ORACLE_IDS",
    "PSIONIC_RITUAL_COPY_CREATED_EVENT",
    "PSIONIC_RITUAL_EXILE_SELF_CAPABILITY",
    "PSIONIC_RITUAL_EXILE_SELF_EVENT",
    "PSIONIC_RITUAL_EXILE_SELF_HANDLER_ID",
    "PSIONIC_RITUAL_EXILE_SELF_OP",
    "PSIONIC_RITUAL_NAME",
    "PSIONIC_RITUAL_ORACLE_ID",
    "PSIONIC_RITUAL_REPLICATE_CAPABILITY",
    "PSIONIC_RITUAL_REPLICATE_FIELD",
    "PSIONIC_RITUAL_REPLICATE_HANDLER_ID",
    "PSIONIC_RITUAL_REPLICATE_OP",
    "PSIONIC_RITUAL_REPLICATE_SEMANTIC_KEY",
    "PSIONIC_RITUAL_RESOLVE_CAPABILITY",
    "PSIONIC_RITUAL_RESOLVE_HANDLER_ID",
    "PSIONIC_RITUAL_RESOLVE_OP",
    "PSIONIC_RITUAL_RESOLVED_EVENT",
    "PsionicRitualExileSelfIntent",
    "PsionicRitualReplicateCopiesIntent",
    "PsionicRitualResolveIntent",
    "WOLF_TOKEN_CHARACTERISTICS",
    "bind_p2_b3_41_effect",
    "eligible_psionic_ritual_horrors",
    "execute_p2_b3_41_intent",
    "is_creature_card",
    "is_horror_card",
    "is_instant_or_sorcery_card",
    "is_instant_or_sorcery_row",
    "is_land_card",
    "is_land_row",
    "is_permanent_card",
    "legal_psionic_ritual_targets",
    "pay_psionic_ritual_replicate_cost",
    "psionic_ritual_replicate_trigger_items",
    "validate_psionic_ritual_replicate_fact",
]
