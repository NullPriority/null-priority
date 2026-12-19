"""Shared-mechanic helpers for the ``p2-b28-reanim-gy`` reanimation & graveyard family.

Cards covered:
- Angel of Sanctions (Flying, ETB exile-until-leaves nonland permanent an opponent controls, Embalm {5}{W})
- Cauldron of Souls ({T}: any number of target creatures gain persist until end of turn)
- Diabolic Servitude (ETB reanimate, linked creature-dies exile+bounce-self, LTB exile creature)
- Dredge the Mire (APNAP sequential opponent graveyard choices -> simultaneous reanimate under your control)
- Epochrasite (+3/+1/+1 counters if not cast from hand; dies -> exile face up w/ 3 time counters & suspend)
- General Leo Cristophe (ETB return up to one MV<=3 creature card; fizzle cancels counters; X=0 in GY)
- Grave Sifter (APNAP independent per-player creature type choice; return any number from own GY to hand)
- Havengul Lich ({1}: cast target creature card in a GY this turn w/ normal timing; delayed trigger grants activated abilities until EOT)

Reused canonical owners (via lazy adapters so lightweight checks avoid requiring native build):
- ``quorune.death_return`` (`DeathReturnSpec.for_keyword("persist")`, `death_return_condition_holds`, `death_return_counter_snapshot`)
- ``quorune.semantic_runtime.graveyard_copy_keyword`` (`GRAVEYARD_COPY_KEYWORD_CAPABILITY`, `GRAVEYARD_COPY_KEYWORD_HANDLER`)
- ``quorune.token_copy_recipes`` (`TokenCopyExceptionSpec`, `TokenCopyRecipeSpec`)
- ``quorune.linked_exile_return_model`` (`CONDITIONAL_EXILE_CAPABILITY`)
- ``quorune.suspend`` (`SUSPEND_UPKEEP_SEMANTIC_KEY`, `SUSPEND_CAST_SEMANTIC_KEY`, `SUSPEND_EXILE_CAST_PRODUCER`)
- ``quorune.cast_lifecycles`` (`SUSPEND_HASTE_CONTEXT_FIELD`)
- ``quorune.rules.apnap_type_return`` (`TYPE_RETURN_CAPABILITY`)
- ``quorune.selection.apnap`` (`APNAP_OPERATION_ID`)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
import hashlib
import re
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b28-reanim-gy"

FAMILY_CARDS = (
    "Angel of Sanctions",
    "Cauldron of Souls",
    "Diabolic Servitude",
    "Dredge the Mire",
    "Epochrasite",
    "General Leo Cristophe",
    "Grave Sifter",
    "Havengul Lich",
)

REANIM_GY_CAPABILITY_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "Angel of Sanctions": (
        "zone.exile_until_source_departure.fixed",
        "activation.graveyard_copy_keyword.fixed_mana",
        "token.creation.fixed_copy",
    ),
    "Cauldron of Souls": (
        "counter.producer.persist",
        "trigger.placement.apnap",
    ),
    "Diabolic Servitude": (
        "zone.reanimate.fixed_target",
        "zone.change.destination_replacement",
    ),
    "Dredge the Mire": (
        "zone.reanimate.each_graveyard_choice",
        "trigger.placement.apnap",
    ),
    "Epochrasite": (
        "casting.lifecycle.fixed_zone_cast",
        "counter.placement.quantity_replacement",
        "stack.exile.resolving_spell_suspend",
    ),
    "General Leo Cristophe": (
        "zone.reanimate.fixed_target",
        "target.revalidate_resolution",
    ),
    "Grave Sifter": (
        "choice.creature_type.own_graveyard_creature_return",
        "trigger.placement.apnap",
    ),
    "Havengul Lich": (
        "casting.permission.source_once_per_turn",
        "casting.permission.resolved_one_owned_graveyard_creature",
    ),
}

REANIM_GY_REUSED_OWNERS: dict[str, tuple[str, ...]] = {
    "Angel of Sanctions": (
        "quorune.semantic_runtime.graveyard_copy_keyword",
        "quorune.token_copy_recipes",
        "quorune.linked_exile_return_model",
    ),
    "Cauldron of Souls": (
        "quorune.death_return",
    ),
    "Diabolic Servitude": (
        "quorune.rules.linked_graveyard_aura",
    ),
    "Dredge the Mire": (
        "quorune.selection.apnap",
    ),
    "Epochrasite": (
        "quorune.suspend",
        "quorune.cast_lifecycles",
        "quorune.rules.cast_spell_suspend",
    ),
    "General Leo Cristophe": (
        "quorune.rules.reanimation_entry_counters",
    ),
    "Grave Sifter": (
        "quorune.rules.apnap_type_return",
    ),
    "Havengul Lich": (
        "quorune.rules.turn_cast_grant_model",
        "quorune.rules.resolved_graveyard_creature_cast",
    ),
}

_MANA_SYMBOL_RE = re.compile(r"\{([^{}]+)\}")
_ACTIVATED_KEYWORD_PREFIXES = (
    "equip ",
    "cycling ",
    "typecycling ",
    "embalm ",
    "eternalize ",
    "unearth ",
    "transfigure ",
    "transmute ",
    "forecast ",
    "boast ",
    "crew ",
    "reinforce ",
    "scavenge ",
    "outlast ",
    "fortify ",
    "reconfigure ",
    "channel ",
    "adapt ",
    "monstrosity ",
)


class P2B28Error(ValueError):
    """Raised when a P2-b28 reanimation/graveyard rule invariant is violated."""


# ---------------------------------------------------------------------------
# Shared turn-order, replay, mana-value, subtype, and ability helpers
# ---------------------------------------------------------------------------


def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return player seats in APNAP order starting with ``active_seat``."""
    if not seats:
        raise P2B28Error("seats must be non-empty")
    if len(set(seats)) != len(seats):
        raise P2B28Error("seats must be unique")
    if active_seat not in seats:
        raise P2B28Error(f"active_seat {active_seat!r} is not in seats")
    idx = seats.index(active_seat)
    return tuple(seats[idx:]) + tuple(seats[:idx])


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _card_types_from_type_line(type_line: str) -> tuple[str, ...]:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return tuple(tok.strip().casefold() for tok in left.split() if tok.strip())


def _subtypes_from_type_line(type_line: str) -> tuple[str, ...]:
    if "—" in type_line:
        right = type_line.split("—", 1)[1]
    elif " - " in type_line:
        right = type_line.split(" - ", 1)[1]
    else:
        return ()
    return tuple(tok.strip() for tok in right.split() if tok.strip())


def is_creature(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` currently has the Creature card type."""
    if "is_creature" in card:
        return bool(card["is_creature"])
    card_types = card.get("card_types")
    if card_types is not None:
        return any(str(t).casefold() == "creature" for t in card_types)
    type_line = str(card.get("type_line") or "")
    return "creature" in _card_types_from_type_line(type_line)


def is_land(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` currently has the Land card type."""
    if "is_land" in card:
        return bool(card["is_land"])
    card_types = card.get("card_types")
    if card_types is not None:
        return any(str(t).casefold() == "land" for t in card_types)
    type_line = str(card.get("type_line") or "")
    return "land" in _card_types_from_type_line(type_line)


def card_mana_value(card: Mapping[str, Any]) -> int:
    """Compute mana value in non-stack zones (CR 202.3e: ``{X}`` counts as 0).

    Cards with no mana cost (e.g. Embalm tokens) have mana value 0.
    """
    mana_cost = card.get("mana_cost")
    if mana_cost is None:
        if "mana_value" in card and card["mana_value"] is not None:
            return max(0, int(card["mana_value"]))
        return 0
    mana_cost_str = str(mana_cost).strip()
    if not mana_cost_str:
        return 0
    total = 0
    for sym in _MANA_SYMBOL_RE.findall(mana_cost_str):
        token = sym.strip().upper()
        if token in {"X", "Y", "Z"}:
            continue
        if token.isdigit():
            total += int(token)
        elif "/" in token:
            parts = token.split("/")
            if parts[0].isdigit():
                total += int(parts[0])
            else:
                total += 1
        else:
            total += 1
    return total


def has_creature_type(card: Mapping[str, Any], creature_type: str) -> bool:
    """Return True if ``card`` has ``creature_type`` (including kindred cards & changeling)."""
    target = str(creature_type).strip().casefold()
    if not target:
        return False
    if card.get("has_all_creature_types") is True:
        return True
    keywords = {str(k).casefold() for k in card.get("keywords", ())}
    if "changeling" in keywords:
        return True
    subtypes: set[str] = {str(s).strip().casefold() for s in card.get("subtypes", ())}
    if not subtypes:
        subtypes = {s.casefold() for s in _subtypes_from_type_line(str(card.get("type_line") or ""))}
    return target in subtypes


def extract_activated_abilities(card: Mapping[str, Any]) -> tuple[str, ...]:
    """Extract activated ability texts from a card as it exists in a graveyard.

    Ruling (Havengul Lich 2016-06-08): activated abilities contain a colon
    (``[Cost]: [Effect].``); certain keyword abilities are activated abilities
    with colons in their reminder text.
    """
    explicit = card.get("activated_abilities")
    if explicit is not None:
        return tuple(str(a).strip() for a in explicit if str(a).strip())
    oracle_text = str(card.get("oracle_text") or "")
    result: list[str] = []
    for raw_line in oracle_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        # Strip outer reminder text only when checking for non-keyword colons.
        without_reminder = re.sub(r"\([^)]*\)", "", line).strip()
        if ":" in without_reminder:
            result.append(line)
            continue
        lower = without_reminder.casefold()
        if any(lower.startswith(prefix) for prefix in _ACTIVATED_KEYWORD_PREFIXES):
            result.append(line)
    return tuple(result)


def build_p2_b28_manifest() -> dict[str, Any]:
    """Return a deterministic manifest of the ``p2-b28-reanim-gy`` family."""
    return {
        "family_id": FAMILY_ID,
        "cards": list(FAMILY_CARDS),
        "capability_dependencies": {
            card: list(REANIM_GY_CAPABILITY_DEPENDENCIES[card]) for card in FAMILY_CARDS
        },
        "reused_owners": {
            card: list(REANIM_GY_REUSED_OWNERS[card]) for card in FAMILY_CARDS
        },
    }


# ---------------------------------------------------------------------------
# 1. Angel of Sanctions ({3}{W}{W}, 3/4 Angel, Flying, exile-until-LTB, Embalm {5}{W})
# ---------------------------------------------------------------------------

ANGEL_OF_SANCTIONS_NAME = "Angel of Sanctions"
ANGEL_OF_SANCTIONS_EMBALM_COST = "{5}{W}"
ANGEL_OF_SANCTIONS_BASE_PROFILE: dict[str, Any] = {
    "name": ANGEL_OF_SANCTIONS_NAME,
    "mana_cost": "{3}{W}{W}",
    "mana_value": 5,
    "type_line": "Creature — Angel",
    "subtypes": ("Angel",),
    "colors": ("W",),
    "power": 3,
    "toughness": 4,
    "keywords": ("Flying", "Embalm"),
    "oracle_text": (
        "Flying\n"
        "When this creature enters, you may exile target nonland permanent an opponent "
        "controls until this creature leaves the battlefield.\n"
        "Embalm {5}{W}"
    ),
}


def angel_of_sanctions_embalm_copy_recipe() -> dict[str, Any]:
    """Return the canonical Embalm token copy recipe reusing ``TokenCopyRecipeSpec``."""
    from ..token_copy_recipes import TokenCopyExceptionSpec, TokenCopyRecipeSpec

    exception = TokenCopyExceptionSpec(
        add_subtypes=("zombie",),
        colors=("W",),
        remove_mana_cost=True,
        schema_version=2,
    )
    recipe = TokenCopyRecipeSpec(
        origin="source",
        exception=exception,
        schema_version=2,
        creation_origin="embalm",
    )
    return recipe.to_dict()


def angel_of_sanctions_embalm_descriptor() -> dict[str, Any]:
    """Return the canonical graveyard-copy marker reusing ``graveyard_copy_keyword``."""
    from ..semantic_runtime.graveyard_copy_keyword import (
        GRAVEYARD_COPY_KEYWORD_CAPABILITY,
        GRAVEYARD_COPY_KEYWORD_HANDLER,
    )

    return {
        "handler_id": GRAVEYARD_COPY_KEYWORD_HANDLER,
        "schema_version": 1,
        "event": "activate",
        "keyword": "embalm",
        "capability_id": GRAVEYARD_COPY_KEYWORD_CAPABILITY,
        "requires_complete_card_program": True,
    }


def is_legal_angel_of_sanctions_target(
    target: Mapping[str, Any],
    *,
    controller_seat: str,
) -> tuple[bool, str | None]:
    """Validate Angel of Sanctions' ETB target (nonland permanent an opponent controls)."""
    if target.get("zone") != "battlefield":
        return False, "not_on_battlefield"
    if is_land(target):
        return False, "target_is_land"
    if target.get("controller") == controller_seat:
        return False, "target_not_opponent_controlled"
    if target.get("controller") is None:
        return False, "missing_controller"
    return True, None


def resolve_angel_of_sanctions_etb(
    source: Mapping[str, Any],
    target: Mapping[str, Any] | None,
    *,
    controller_seat: str,
    expected_source_zcc: int | None = None,
    decline: bool = False,
) -> dict[str, Any]:
    """Resolve Angel of Sanctions' optional ETB exile-until-leaves trigger.

    Rulings (2017-04-18):
    - If Angel of Sanctions left the battlefield before resolution, target isn't exiled.
    - Attached Auras go to owners' graveyards; Equipment becomes unattached and remains.
    - Counters on the exiled permanent cease to exist.
    """
    if decline or target is None:
        return {"exiled": False, "reason": "declined", "exile_link": None}
    source_zcc = int(source.get("zone_change_counter", 0))
    if source.get("zone") != "battlefield" or (
        expected_source_zcc is not None and source_zcc != expected_source_zcc
    ):
        return {"exiled": False, "reason": "source_left_battlefield", "exile_link": None}
    ok, reason = is_legal_angel_of_sanctions_target(target, controller_seat=controller_seat)
    if not ok:
        return {"exiled": False, "reason": reason, "exile_link": None}

    is_token = bool(target.get("is_token", False))
    target_zcc = int(target.get("zone_change_counter", 0))
    attached_auras = tuple(str(x) for x in target.get("attached_auras", ()))
    attached_equipment = tuple(str(x) for x in target.get("attached_equipment", ()))
    exile_link = {
        "source_object_id": str(source["object_id"]),
        "source_zcc": source_zcc,
        "source_owner": str(source.get("owner", controller_seat)),
        "target_object_id": str(target["object_id"]),
        "target_owner": str(target.get("owner", target["controller"])),
        "exile_zcc": target_zcc + 1,
        "is_token": is_token,
        "ceased_to_exist": is_token,
    }
    return {
        "exiled": True,
        "reason": None,
        "exile_link": exile_link,
        "attached_auras_to_graveyard": attached_auras,
        "attached_equipment_unattached": attached_equipment,
        "counters_cleared": True,
    }


def return_angel_of_sanctions_exiled_on_ltb(
    exile_links: Sequence[Mapping[str, Any]],
    *,
    departing_object_id: str,
    departing_zcc: int,
    owner_left_game: bool = False,
) -> dict[str, Any]:
    """One-shot return when Angel of Sanctions leaves the battlefield (or its owner leaves).

    Rulings (2017-04-18):
    - One-shot effect: does NOT use the stack and no SBAs happen between departure & return.
    - Tokens exiled cease to exist and do not return.
    - Returns to the battlefield under its owner's control.
    """
    returned: list[dict[str, Any]] = []
    ceased: list[str] = []
    remaining: list[dict[str, Any]] = []
    for link in exile_links:
        if (
            str(link.get("source_object_id")) == str(departing_object_id)
            and int(link.get("source_zcc", -1)) == int(departing_zcc)
        ):
            if link.get("is_token") or link.get("ceased_to_exist"):
                ceased.append(str(link["target_object_id"]))
            else:
                returned.append(
                    {
                        "object_id": str(link["target_object_id"]),
                        "controller": str(link["target_owner"]),
                        "owner": str(link["target_owner"]),
                        "new_zcc": int(link.get("exile_zcc", 0)) + 1,
                    }
                )
        else:
            remaining.append(dict(link))
    return {
        "uses_stack": False,
        "sbas_between": False,
        "owner_left_game": bool(owner_left_game),
        "returned": tuple(returned),
        "ceased_to_exist": tuple(ceased),
        "remaining_links": tuple(remaining),
    }


def activate_angel_of_sanctions_embalm(
    card: Mapping[str, Any],
    *,
    actor_seat: str,
    active_seat: str,
    phase: str,
    stack_empty: bool,
    has_priority: bool,
    can_pay_cost: bool = True,
) -> dict[str, Any]:
    """Validate and pay Embalm {5}{W} cost, exiling the card immediately as part of cost.

    Ruling (2017-07-14): once activated, the card is immediately exiled; opponents
    cannot respond by exiling it from the graveyard.
    """
    if card.get("zone") != "graveyard":
        return {"activated": False, "reason": "not_in_graveyard"}
    if card.get("owner") != actor_seat:
        return {"activated": False, "reason": "not_owner"}
    if card.get("is_token"):
        return {"activated": False, "reason": "tokens_cannot_embalm"}
    if not has_priority:
        return {"activated": False, "reason": "no_priority"}
    if active_seat != actor_seat or phase not in {"main1", "main2"} or not stack_empty:
        return {"activated": False, "reason": "sorcery_speed_required"}
    if not can_pay_cost:
        return {"activated": False, "reason": "cannot_pay_mana_cost"}

    new_zcc = int(card.get("zone_change_counter", 0)) + 1
    return {
        "activated": True,
        "reason": None,
        "cost": ANGEL_OF_SANCTIONS_EMBALM_COST,
        "source_object_id": str(card["object_id"]),
        "exiled_as_cost": True,
        "new_zone": "exile",
        "new_zcc": new_zcc,
        "immune_to_graveyard_hate_response": True,
        "controller": actor_seat,
    }


def resolve_angel_of_sanctions_embalm(
    *,
    token_object_id: str,
    controller_seat: str,
    source_printed: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Create the Embalm token copy of Angel of Sanctions.

    Rulings (2017-04-18):
    - Copies printed values only (not prior counters/modifiers).
    - White instead of other colors; Zombie in addition to printed subtypes.
    - No mana cost (mana value 0).
    - Retains ETB ability and triggers it on entry.
    """
    printed = source_printed if source_printed is not None else ANGEL_OF_SANCTIONS_BASE_PROFILE
    base_subtypes = list(printed.get("subtypes") or _subtypes_from_type_line(str(printed.get("type_line", ""))))
    if not any(s.casefold() == "zombie" for s in base_subtypes):
        base_subtypes.append("Zombie")
    type_line = "Token Creature — " + " ".join(base_subtypes)
    token = {
        "object_id": str(token_object_id),
        "name": str(printed.get("name", ANGEL_OF_SANCTIONS_NAME)),
        "is_token": True,
        "zone": "battlefield",
        "owner": controller_seat,
        "controller": controller_seat,
        "mana_cost": "",
        "mana_value": 0,
        "colors": ("W",),
        "subtypes": tuple(base_subtypes),
        "type_line": type_line,
        "power": int(printed.get("power", 3)),
        "toughness": int(printed.get("toughness", 4)),
        "keywords": tuple(printed.get("keywords", ("Flying", "Embalm"))),
        "counters": {},
        "zone_change_counter": 1,
        "triggers_etb": True,
        "creation_origin": "embalm",
    }
    return token


# ---------------------------------------------------------------------------
# 2. Cauldron of Souls ({5} Artifact, {T}: any number target creatures gain persist EOT)
# ---------------------------------------------------------------------------

CAULDRON_OF_SOULS_NAME = "Cauldron of Souls"


def persist_owner_spec() -> Any:
    """Return the canonical ``DeathReturnSpec`` for Persist from ``quorune.death_return``."""
    from ..death_return import DeathReturnSpec

    return DeathReturnSpec.for_keyword("persist")


def _persist_condition_holds(counters: Mapping[str, Any]) -> bool:
    from ..death_return import death_return_condition_holds

    return death_return_condition_holds(counters, "-1/-1")


def activate_cauldron_of_souls(
    source: Mapping[str, Any],
    targets: Sequence[Mapping[str, Any]],
    *,
    actor_seat: str,
) -> dict[str, Any]:
    """Activate Cauldron of Souls targeting any number (0+) of distinct creatures."""
    if source.get("zone") != "battlefield":
        return {"activated": False, "reason": "source_not_on_battlefield"}
    if source.get("controller") != actor_seat:
        return {"activated": False, "reason": "not_controller"}
    if source.get("tapped"):
        return {"activated": False, "reason": "already_tapped"}
    if is_creature(source) and source.get("summoning_sick") and "haste" not in {
        str(k).casefold() for k in source.get("keywords", ())
    }:
        return {"activated": False, "reason": "summoning_sick"}

    seen_ids: set[str] = set()
    target_refs: list[dict[str, Any]] = []
    for t in targets:
        oid = str(t["object_id"])
        if oid in seen_ids:
            return {"activated": False, "reason": f"duplicate_target:{oid}"}
        if t.get("zone") != "battlefield":
            return {"activated": False, "reason": f"target_not_on_battlefield:{oid}"}
        if not is_creature(t):
            return {"activated": False, "reason": f"target_not_creature:{oid}"}
        seen_ids.add(oid)
        target_refs.append(
            {
                "object_id": oid,
                "zone_change_counter": int(t.get("zone_change_counter", 0)),
            }
        )

    return {
        "activated": True,
        "reason": None,
        "source_object_id": str(source["object_id"]),
        "source_tapped": True,
        "controller": actor_seat,
        "target_refs": tuple(target_refs),
        "capability_id": "counter.producer.persist",
        "rule_id": "702.79a",
    }


def resolve_cauldron_of_souls(
    target_refs: Sequence[Mapping[str, Any]],
    permanents_by_id: Mapping[str, Mapping[str, Any]],
    *,
    grant_id: str,
) -> dict[str, Any]:
    """Grant persist until end of turn to all still-legal targets."""
    if not target_refs:
        # 0 targets chosen: resolves legally with no effect.
        return {"resolved": True, "fizzled": False, "granted_object_ids": (), "grant_id": grant_id}

    legal: list[str] = []
    for ref in target_refs:
        oid = str(ref["object_id"])
        perm = permanents_by_id.get(oid)
        if perm is None:
            continue
        if perm.get("zone") != "battlefield":
            continue
        if int(perm.get("zone_change_counter", 0)) != int(ref.get("zone_change_counter", 0)):
            continue
        if not is_creature(perm):
            continue
        legal.append(oid)

    if not legal:
        return {"resolved": False, "fizzled": True, "granted_object_ids": (), "grant_id": grant_id}

    return {
        "resolved": True,
        "fizzled": False,
        "granted_object_ids": tuple(legal),
        "grant_id": grant_id,
        "duration": "until_end_of_turn",
    }


def count_persist_triggers_on_death(
    permanent_lki: Mapping[str, Any],
    *,
    persist_instances: int,
) -> int:
    """Return number of persist triggers fired when a permanent dies.

    Rulings (2013-06-07):
    - Uses LKI counters just before leaving the battlefield; if both +1/+1 and -1/-1
      counters were present simultaneously when it died, persist does NOT trigger.
    - Works even if the permanent stopped being a creature before dying.
    - Multiple instances of persist trigger separately.
    """
    if persist_instances <= 0:
        return 0
    counters = permanent_lki.get("counters") or {}
    if not _persist_condition_holds(counters):
        return 0
    return int(persist_instances)


def order_persist_triggers_apnap(
    triggers: Sequence[Mapping[str, Any]],
    *,
    seats: Sequence[str],
    active_seat: str,
) -> dict[str, Any]:
    """Order simultaneous persist triggers in APNAP stack order (LIFO resolution).

    Ruling (2013-06-07): active player puts theirs on stack first, then each other
    player in turn order. Nonactive player's creatures therefore return first.
    """
    order = apnap_order(seats, active_seat)
    by_seat: dict[str, list[dict[str, Any]]] = {seat: [] for seat in order}
    for trig in triggers:
        ctrl = str(trig["controller"])
        if ctrl not in by_seat:
            raise P2B28Error(f"Unknown trigger controller {ctrl!r}")
        by_seat[ctrl].append(dict(trig))
    stack_order: list[dict[str, Any]] = []
    for seat in order:
        stack_order.extend(by_seat[seat])
    resolution_order = list(reversed(stack_order))
    return {
        "apnap_order": order,
        "stack_order": tuple(stack_order),
        "resolution_order": tuple(resolution_order),
    }


def resolve_persist_trigger(
    trigger: Mapping[str, Any],
    *,
    graveyard_cards_by_id: Mapping[str, Mapping[str, Any]],
    already_returned_keys: set[tuple[str, int]],
) -> dict[str, Any]:
    """Resolve one persist trigger returning the card under its owner's control w/ -1/-1.

    Rulings:
    - Token triggers persist, then ceases to exist and cannot return.
    - Redundant persist instances do nothing after the first instance returns the card.
    - Returned creature is a new object with no memory of previous persist grants.
    """
    oid = str(trigger["object_id"])
    expected_zcc = int(trigger["graveyard_zcc"])
    if trigger.get("is_token"):
        return {"returned": False, "reason": "token_ceased_to_exist", "object_id": oid}
    key = (oid, expected_zcc)
    if key in already_returned_keys:
        return {"returned": False, "reason": "already_returned_by_prior_persist", "object_id": oid}
    card = graveyard_cards_by_id.get(oid)
    if (
        card is None
        or card.get("zone") != "graveyard"
        or int(card.get("zone_change_counter", -1)) != expected_zcc
    ):
        return {"returned": False, "reason": "not_in_graveyard", "object_id": oid}

    already_returned_keys.add(key)
    owner = str(card.get("owner", trigger["controller"]))
    return {
        "returned": True,
        "reason": None,
        "object_id": oid,
        "controller": owner,
        "owner": owner,
        "entry_counters": {"-1/-1": 1},
        "new_zcc": expected_zcc + 1,
        "persist_retained": False,
    }


def expire_cauldron_persist_grants(permanents: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Strip temporary until-end-of-turn persist grants during cleanup."""
    updated: list[dict[str, Any]] = []
    for perm in permanents:
        copy_perm = dict(perm)
        copy_perm["temporary_persist_grants"] = ()
        updated.append(copy_perm)
    return updated


# ---------------------------------------------------------------------------
# 3. Diabolic Servitude ({3}{B} Enchantment, linked reanimate / exile / return)
# ---------------------------------------------------------------------------

DIABOLIC_SERVITUDE_NAME = "Diabolic Servitude"


def resolve_diabolic_servitude_etb(
    enchantment: Mapping[str, Any],
    target_card: Mapping[str, Any] | None,
    *,
    controller_seat: str,
    enchantment_on_battlefield: bool = True,
) -> dict[str, Any]:
    """Resolve Diabolic Servitude's ETB reanimation and establish its incarnation link."""
    if target_card is None:
        return {"returned": False, "reason": "no_target", "link": None}
    if target_card.get("zone") != "graveyard":
        return {"returned": False, "reason": "target_not_in_graveyard", "link": None}
    if target_card.get("owner") != controller_seat:
        return {"returned": False, "reason": "target_not_in_your_graveyard", "link": None}
    if not is_creature(target_card):
        return {"returned": False, "reason": "target_not_creature", "link": None}

    creature_zcc = int(target_card.get("zone_change_counter", 0)) + 1
    returned_creature = {
        "object_id": str(target_card["object_id"]),
        "owner": controller_seat,
        "controller": controller_seat,
        "zone": "battlefield",
        "zone_change_counter": creature_zcc,
    }
    if not enchantment_on_battlefield or enchantment.get("zone") != "battlefield":
        # LTB trigger already fired before anything was linked, so creature stays.
        return {
            "returned": True,
            "reason": "enchantment_already_left_before_link",
            "returned_creature": returned_creature,
            "link": None,
        }
    link = {
        "source_object_id": str(enchantment["object_id"]),
        "source_zcc": int(enchantment.get("zone_change_counter", 0)),
        "source_owner": str(enchantment.get("owner", controller_seat)),
        "creature_object_id": str(target_card["object_id"]),
        "creature_zcc": creature_zcc,
        "active": True,
    }
    return {
        "returned": True,
        "reason": None,
        "returned_creature": returned_creature,
        "link": link,
    }


def detach_diabolic_servitude_link_on_zone_change(
    link: Mapping[str, Any] | None,
    *,
    object_id: str,
    zcc: int,
    from_zone: str,
    to_zone: str,
) -> dict[str, Any]:
    """Lose track of the creature if it leaves the battlefield for any non-graveyard zone.

    Ruling (2004-10-04): if the creature is bounced to hand or exiled while on the
    battlefield, Diabolic Servitude loses track and has no further effects on it.
    """
    if link is None or not link.get("active"):
        return {"lost_track": False, "link": dict(link) if link else None}
    if (
        str(link.get("creature_object_id")) == str(object_id)
        and int(link.get("creature_zcc", -1)) == int(zcc)
        and from_zone == "battlefield"
        and to_zone != "graveyard"
    ):
        updated = dict(link)
        updated["active"] = False
        updated["lost_track_reason"] = f"moved_to_{to_zone}"
        return {"lost_track": True, "link": updated}
    return {"lost_track": False, "link": dict(link)}


def resolve_diabolic_servitude_creature_dies(
    link: Mapping[str, Any] | None,
    *,
    enchantment: Mapping[str, Any] | None,
    dying_creature_object_id: str,
    dying_creature_zcc: int,
    creature_graveyard_zcc: int | None,
) -> dict[str, Any]:
    """When the linked creature dies, exile it and return Diabolic Servitude to owner's hand."""
    if link is None or not link.get("active"):
        return {"triggered": False, "creature_exiled": False, "enchantment_returned_to_hand": False, "link": dict(link) if link else None}
    if (
        str(link.get("creature_object_id")) != str(dying_creature_object_id)
        or int(link.get("creature_zcc", -1)) != int(dying_creature_zcc)
    ):
        return {"triggered": False, "creature_exiled": False, "enchantment_returned_to_hand": False, "link": dict(link)}

    creature_exiled = creature_graveyard_zcc is not None
    enchantment_returned = (
        enchantment is not None
        and enchantment.get("zone") == "battlefield"
        and str(enchantment.get("object_id")) == str(link.get("source_object_id"))
        and int(enchantment.get("zone_change_counter", -1)) == int(link.get("source_zcc", -2))
    )
    updated_link = dict(link)
    updated_link["active"] = False
    return {
        "triggered": True,
        "creature_exiled": creature_exiled,
        "exiled_creature_object_id": str(dying_creature_object_id) if creature_exiled else None,
        "enchantment_returned_to_hand": enchantment_returned,
        "returned_to_owner": str(link["source_owner"]) if enchantment_returned else None,
        "link": updated_link,
    }


def resolve_diabolic_servitude_ltb(
    link: Mapping[str, Any] | None,
    *,
    departing_object_id: str,
    departing_zcc: int,
    creature_on_battlefield: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """When Diabolic Servitude leaves the battlefield, exile the still-linked creature."""
    if link is None or not link.get("active"):
        return {"triggered": False, "creature_exiled": False, "link": dict(link) if link else None}
    if (
        str(link.get("source_object_id")) != str(departing_object_id)
        or int(link.get("source_zcc", -1)) != int(departing_zcc)
    ):
        return {"triggered": False, "creature_exiled": False, "link": dict(link)}

    creature_exiled = (
        creature_on_battlefield is not None
        and creature_on_battlefield.get("zone") == "battlefield"
        and str(creature_on_battlefield.get("object_id")) == str(link.get("creature_object_id"))
        and int(creature_on_battlefield.get("zone_change_counter", -1)) == int(link.get("creature_zcc", -2))
    )
    updated_link = dict(link)
    updated_link["active"] = False
    return {
        "triggered": True,
        "creature_exiled": creature_exiled,
        "exiled_creature_object_id": str(link["creature_object_id"]) if creature_exiled else None,
        "link": updated_link,
    }


# ---------------------------------------------------------------------------
# 4. Dredge the Mire ({3}{B} Sorcery, APNAP opponent choices -> simultaneous reanimate)
# ---------------------------------------------------------------------------

DREDGE_THE_MIRE_NAME = "Dredge the Mire"


def dredge_the_mire_choice_order(
    seats: Sequence[str],
    *,
    caster_seat: str,
    active_seat: str,
) -> tuple[str, ...]:
    """Return opponent choice order for Dredge the Mire.

    Ruling (2020-04-17): start with the next opponent in turn order (or, if it's an
    opponent's turn, the opponent whose turn it is), then each other opponent in turn order.
    """
    if caster_seat not in seats:
        raise P2B28Error(f"Unknown caster_seat {caster_seat!r}")
    if active_seat not in seats:
        raise P2B28Error(f"Unknown active_seat {active_seat!r}")
    if active_seat != caster_seat:
        return tuple(s for s in apnap_order(seats, active_seat) if s != caster_seat)
    return tuple(s for s in apnap_order(seats, caster_seat) if s != caster_seat)


def resolve_dredge_the_mire(
    spell_ref: str,
    *,
    seats: Sequence[str],
    caster_seat: str,
    active_seat: str,
    graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
    chooser: Callable[[str, tuple[Mapping[str, Any], ...], tuple[Mapping[str, Any], ...]], str | None],
) -> dict[str, Any]:
    """Resolve Dredge the Mire with sequential visible choices then simultaneous entry."""
    order = dredge_the_mire_choice_order(seats, caster_seat=caster_seat, active_seat=active_seat)
    prior_choices: list[dict[str, Any]] = []
    chosen_entries: list[dict[str, Any]] = []

    for opp in order:
        candidates = tuple(
            dict(c)
            for c in graveyards.get(opp, ())
            if c.get("zone", "graveyard") == "graveyard"
            and c.get("owner", opp) == opp
            and is_creature(c)
        )
        picked_id = chooser(opp, candidates, tuple(prior_choices))
        if not candidates:
            if picked_id is not None:
                raise P2B28Error(f"Opponent {opp!r} has no legal creature cards to choose")
            prior_choices.append({"opponent": opp, "object_id": None})
            continue
        if picked_id is None:
            raise P2B28Error(f"Opponent {opp!r} must choose a creature card from their graveyard")
        match = next((c for c in candidates if str(c["object_id"]) == str(picked_id)), None)
        if match is None:
            raise P2B28Error(f"Invalid Dredge the Mire choice {picked_id!r} for opponent {opp!r}")
        prior_choices.append({"opponent": opp, "object_id": str(match["object_id"])})
        chosen_entries.append(
            {
                "object_id": str(match["object_id"]),
                "owner": opp,
                "controller": caster_seat,
                "new_zcc": int(match.get("zone_change_counter", 0)) + 1,
                "source_spell_ref": spell_ref,
            }
        )

    return {
        "spell_ref": spell_ref,
        "choice_order": order,
        "choices": tuple(prior_choices),
        "simultaneous_entries": tuple(chosen_entries),
        "enters_simultaneously": True,
        "controller": caster_seat,
    }


def cleanup_dredge_the_mire_on_player_leave(
    permanents: Sequence[Mapping[str, Any]],
    *,
    leaving_seat: str,
    caster_seat: str,
) -> dict[str, Any]:
    """Handle multiplayer player-leaves cleanup for Dredge the Mire (ruling 2020-04-17)."""
    left_game: list[str] = []
    exiled: list[str] = []
    remaining: list[dict[str, Any]] = []
    for perm in permanents:
        oid = str(perm["object_id"])
        owner = str(perm["owner"])
        ctrl = str(perm["controller"])
        if owner == leaving_seat:
            left_game.append(oid)
        elif leaving_seat == caster_seat and ctrl == caster_seat:
            exiled.append(oid)
        else:
            remaining.append(dict(perm))
    return {
        "leaving_seat": leaving_seat,
        "left_game": tuple(left_game),
        "exiled": tuple(exiled),
        "remaining": tuple(remaining),
    }


# ---------------------------------------------------------------------------
# 5. Epochrasite ({2} 1/1 Artifact Creature, +3/+1/+1 if not hand-cast, dies -> suspend 3)
# ---------------------------------------------------------------------------

EPOCHRASITE_NAME = "Epochrasite"
EPOCHRASITE_ENTRY_COUNTERS = 3
EPOCHRASITE_TIME_COUNTERS = 3


def epochrasite_entry_plus_one_counters(*, cast_origin: str | None) -> int:
    """Return +1/+1 counters Epochrasite enters with.

    Ruling (2007-05-01): enters with three +1/+1 counters if cast from a zone other
    than hand OR put directly onto the battlefield (``cast_origin is None``).
    """
    if cast_origin == "hand":
        return 0
    return EPOCHRASITE_ENTRY_COUNTERS


def epochrasite_suspend_contract() -> dict[str, Any]:
    """Expose the reused canonical suspend identifiers from ``quorune.suspend``."""
    from ..cast_lifecycles import SUSPEND_HASTE_CONTEXT_FIELD
    from ..suspend import (
        SUSPEND_CAST_SEMANTIC_KEY,
        SUSPEND_EXILE_CAST_PRODUCER,
        SUSPEND_UPKEEP_SEMANTIC_KEY,
    )

    return {
        "upkeep_semantic_key": SUSPEND_UPKEEP_SEMANTIC_KEY,
        "cast_semantic_key": SUSPEND_CAST_SEMANTIC_KEY,
        "exile_cast_producer": SUSPEND_EXILE_CAST_PRODUCER,
        "haste_context_field": SUSPEND_HASTE_CONTEXT_FIELD,
        "time_counters": EPOCHRASITE_TIME_COUNTERS,
        "face_up": True,
    }


def is_card_suspended(card: Mapping[str, Any]) -> bool:
    """Ruling (2024-02-02): suspended iff in exile, has suspend, and >= 1 time counter."""
    return (
        card.get("zone") == "exile"
        and bool(card.get("has_suspend"))
        and int(card.get("time_counters", 0)) >= 1
    )


def resolve_epochrasite_death(
    card: Mapping[str, Any],
    *,
    still_in_graveyard: bool = True,
) -> dict[str, Any]:
    """Exile Epochrasite face up with 3 time counters and suspend when it dies."""
    if card.get("is_token"):
        return {"exiled_with_suspend": False, "reason": "token_ceased_to_exist"}
    if not still_in_graveyard:
        return {"exiled_with_suspend": False, "reason": "no_longer_in_graveyard"}
    return {
        "exiled_with_suspend": True,
        "reason": None,
        "object_id": str(card["object_id"]),
        "owner": str(card["owner"]),
        "zone": "exile",
        "face_down": False,
        "time_counters": EPOCHRASITE_TIME_COUNTERS,
        "has_suspend": True,
        "grants_suspend": True,
        "new_zcc": int(card.get("zone_change_counter", 0)) + 1,
    }


def remove_epochrasite_time_counters(
    card: Mapping[str, Any],
    count: int = 1,
) -> dict[str, Any]:
    """Remove time counters from suspended Epochrasite; last removed fires cast trigger."""
    if count < 0:
        raise P2B28Error("count must be non-negative")
    if not is_card_suspended(card):
        return {"removed": 0, "time_counters": int(card.get("time_counters", 0)), "trigger_cast": False}
    before = int(card["time_counters"])
    removed = min(before, count)
    after = before - removed
    return {
        "removed": removed,
        "time_counters": after,
        "trigger_cast": before > 0 and after == 0,
    }


def resolve_epochrasite_upkeep_trigger(
    card: Mapping[str, Any],
    *,
    countered: bool = False,
) -> dict[str, Any]:
    """Resolve suspend upkeep trigger (ruling 2024-02-02: countered removes no counter)."""
    if countered:
        return {
            "countered": True,
            "removed": 0,
            "time_counters": int(card.get("time_counters", 0)),
            "trigger_cast": False,
        }
    step = remove_epochrasite_time_counters(card, 1)
    return {"countered": False, **step}


def resolve_epochrasite_suspend_cast_trigger(
    card: Mapping[str, Any],
    *,
    accept_cast: bool = True,
    countered: bool = False,
    controller_at_entry: str | None = None,
    mandatory_additional_cost_paid: bool = True,
    chose_alternative_cost: bool = False,
) -> dict[str, Any]:
    """Resolve Epochrasite's last-time-counter suspend cast trigger (rulings 2024-02-02).

    - Optional ("may cast"); declining or countering leaves it exiled, not suspended.
    - Ignores card-type timing restrictions.
    - Cannot choose alternative costs; must pay mandatory additional costs.
    - Entering via suspend gives three +1/+1 counters and haste until another player controls it.
    """
    owner = str(card["owner"])
    if countered:
        return {
            "cast": False,
            "reason": "trigger_countered",
            "zone": "exile",
            "time_counters": 0,
            "has_suspend": False,
        }
    if not accept_cast:
        return {
            "cast": False,
            "reason": "declined",
            "zone": "exile",
            "time_counters": 0,
            "has_suspend": False,
        }
    if chose_alternative_cost:
        raise P2B28Error("Cannot choose an alternative cost when casting via suspend")
    if not mandatory_additional_cost_paid:
        return {
            "cast": False,
            "reason": "mandatory_additional_cost_unpaid",
            "zone": "exile",
            "time_counters": 0,
            "has_suspend": False,
        }
    final_controller = owner if controller_at_entry is None else str(controller_at_entry)
    return {
        "cast": True,
        "reason": None,
        "cast_origin": "exile",
        "paid_mana_cost": False,
        "ignores_type_timing": True,
        "entry_plus_one_counters": epochrasite_entry_plus_one_counters(cast_origin="exile"),
        "entered_via_suspend": True,
        "suspend_owner": owner,
        "controller": final_controller,
        "has_haste": final_controller == owner,
    }


def epochrasite_haste_active(permanent: Mapping[str, Any]) -> bool:
    """Ruling (2024-02-02): suspend haste lasts until another player gains control of it."""
    if not permanent.get("entered_via_suspend"):
        return False
    return permanent.get("controller") == permanent.get("suspend_owner")


# ---------------------------------------------------------------------------
# 6. General Leo Cristophe ({4}{W} 2/2, up to one MV<=3 GY creature + counters)
# ---------------------------------------------------------------------------

GENERAL_LEO_NAME = "General Leo Cristophe"
GENERAL_LEO_MAX_MANA_VALUE = 3


def is_legal_general_leo_target(
    target: Mapping[str, Any] | None,
    *,
    controller_seat: str,
) -> tuple[bool, str | None]:
    """Validate General Leo Cristophe's 'up to one' target (X counts as 0 in GY)."""
    if target is None:
        return True, None
    if target.get("zone") != "graveyard":
        return False, "not_in_graveyard"
    if target.get("owner") != controller_seat:
        return False, "not_in_your_graveyard"
    if not is_creature(target):
        return False, "not_a_creature_card"
    if card_mana_value(target) > GENERAL_LEO_MAX_MANA_VALUE:
        return False, "mana_value_exceeds_3"
    return True, None


def resolve_general_leo_etb(
    source: Mapping[str, Any],
    target: Mapping[str, Any] | None,
    *,
    controller_seat: str,
    controlled_creatures_before: int,
    target_still_legal: bool = True,
) -> dict[str, Any]:
    """Resolve General Leo Cristophe's ETB trigger.

    Ruling (2025-06-06): if a target was chosen and becomes illegal on resolution,
    the entire ability fails to resolve and NO +1/+1 counters are placed.
    """
    if controlled_creatures_before < 0:
        raise P2B28Error("controlled_creatures_before must be non-negative")
    source_on_bf = source.get("zone") == "battlefield"

    if target is not None:
        legal_now = target_still_legal and is_legal_general_leo_target(
            target, controller_seat=controller_seat
        )[0]
        if not legal_now:
            return {
                "resolved": False,
                "fizzled": True,
                "returned_object_id": None,
                "creatures_counted": 0,
                "counters_added": 0,
            }
        creatures_after = controlled_creatures_before + 1
        counters_added = creatures_after if source_on_bf else 0
        return {
            "resolved": True,
            "fizzled": False,
            "returned_object_id": str(target["object_id"]),
            "returned_controller": controller_seat,
            "creatures_counted": creatures_after,
            "counters_added": counters_added,
        }

    counters_added = controlled_creatures_before if source_on_bf else 0
    return {
        "resolved": True,
        "fizzled": False,
        "returned_object_id": None,
        "creatures_counted": controlled_creatures_before,
        "counters_added": counters_added,
    }


# ---------------------------------------------------------------------------
# 7. Grave Sifter ({5}{G} 5/7, each player chooses creature type & returns any #)
# ---------------------------------------------------------------------------

GRAVE_SIFTER_NAME = "Grave Sifter"


def resolve_grave_sifter_etb(
    seats: Sequence[str],
    *,
    active_seat: str,
    graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
    chooser: Callable[[str, tuple[Mapping[str, Any], ...]], tuple[str, Sequence[str]]],
) -> dict[str, Any]:
    """Resolve Grave Sifter's ETB with independent per-player creature type choices.

    Ruling (2014-11-07): each player's chosen creature type applies ONLY to that player.
    Players may return any number (including 0) of cards of their chosen type (including
    kindred/tribal non-creature cards with that creature type) from their graveyard to hand.
    """
    order = apnap_order(seats, active_seat)
    chosen_types: dict[str, str] = {}
    returned_by_seat: dict[str, tuple[str, ...]] = {}

    for seat in order:
        own_gy = tuple(
            dict(c)
            for c in graveyards.get(seat, ())
            if c.get("zone", "graveyard") == "graveyard" and c.get("owner", seat) == seat
        )
        ctype, selected_ids = chooser(seat, own_gy)
        ctype_clean = str(ctype).strip()
        if not ctype_clean:
            raise P2B28Error(f"Player {seat!r} must choose a non-empty creature type")
        chosen_types[seat] = ctype_clean

        by_id = {str(c["object_id"]): c for c in own_gy}
        seen: set[str] = set()
        returned: list[str] = []
        for raw_id in selected_ids:
            oid = str(raw_id)
            if oid in seen:
                raise P2B28Error(f"Duplicate Grave Sifter return selection {oid!r} for {seat!r}")
            card = by_id.get(oid)
            if card is None:
                raise P2B28Error(f"Card {oid!r} is not in {seat!r}'s graveyard")
            if not has_creature_type(card, ctype_clean):
                raise P2B28Error(
                    f"Card {oid!r} does not have chosen creature type {ctype_clean!r}"
                )
            seen.add(oid)
            returned.append(oid)
        returned_by_seat[seat] = tuple(returned)

    return {
        "apnap_order": order,
        "chosen_types": chosen_types,
        "returned_to_hand": returned_by_seat,
        "choice_scope": "per_player_independent",
    }


# ---------------------------------------------------------------------------
# 8. Havengul Lich ({3}{U}{B} 4/4, {1}: cast target GY creature; delayed copy activated abilities)
# ---------------------------------------------------------------------------

HAVENGUL_LICH_NAME = "Havengul Lich"
HAVENGUL_LICH_ACTIVATION_COST = "{1}"


def activate_havengul_lich(
    lich: Mapping[str, Any],
    target_card: Mapping[str, Any],
    *,
    actor_seat: str,
    current_turn: int,
    can_pay_cost: bool = True,
) -> dict[str, Any]:
    """Activate Havengul Lich targeting a creature card in any player's graveyard."""
    if lich.get("zone") != "battlefield":
        return {"activated": False, "reason": "lich_not_on_battlefield"}
    if lich.get("controller") != actor_seat:
        return {"activated": False, "reason": "not_controller"}
    if not can_pay_cost:
        return {"activated": False, "reason": "cannot_pay_mana_cost"}
    if target_card.get("zone") != "graveyard":
        return {"activated": False, "reason": "target_not_in_graveyard"}
    if not is_creature(target_card):
        return {"activated": False, "reason": "target_not_creature"}

    permission = {
        "controller": actor_seat,
        "source_object_id": str(lich["object_id"]),
        "source_zcc": int(lich.get("zone_change_counter", 0)),
        "target_object_id": str(target_card["object_id"]),
        "target_owner": str(target_card.get("owner", "")),
        "target_zcc": int(target_card.get("zone_change_counter", 0)),
        "granted_turn": int(current_turn),
        "captured_activated_abilities": extract_activated_abilities(target_card),
        "consumed": False,
        "expired": False,
    }
    return {
        "activated": True,
        "reason": None,
        "cost": HAVENGUL_LICH_ACTIVATION_COST,
        "permission": permission,
    }


def can_cast_via_havengul_lich(
    permission: Mapping[str, Any],
    target_card: Mapping[str, Any],
    *,
    actor_seat: str,
    current_turn: int,
    is_own_main_phase: bool,
    stack_empty: bool,
    has_priority: bool,
    has_flash: bool = False,
) -> tuple[bool, str | None]:
    """Check whether casting ``target_card`` via Havengul Lich permission is legal.

    Ruling (2013-04-15): Havengul Lich changes the permitted zone, NOT the timing.
    Without flash, it can only be cast during your main phase with empty stack & priority.
    """
    if permission.get("expired") or int(permission.get("granted_turn", -1)) != int(current_turn):
        return False, "permission_expired"
    if permission.get("consumed"):
        return False, "permission_already_used"
    if permission.get("controller") != actor_seat:
        return False, "wrong_controller"
    if (
        target_card.get("zone") != "graveyard"
        or str(target_card.get("object_id")) != str(permission.get("target_object_id"))
        or int(target_card.get("zone_change_counter", -1)) != int(permission.get("target_zcc", -2))
    ):
        return False, "target_changed_zone"
    if not has_priority:
        return False, "no_priority"
    if not has_flash and (not is_own_main_phase or not stack_empty):
        return False, "sorcery_timing_required"
    return True, None


def cast_via_havengul_lich(
    permission: Mapping[str, Any],
    target_card: Mapping[str, Any],
    *,
    actor_seat: str,
    current_turn: int,
    is_own_main_phase: bool,
    stack_empty: bool,
    has_priority: bool,
    has_flash: bool = False,
) -> dict[str, Any]:
    """Cast the permitted graveyard creature card and queue the delayed triggered ability.

    Rulings:
    - 2011-01-22: delayed trigger goes on stack ON TOP of the creature spell (resolves first).
    - 2019-10-04: gains activated abilities of the card as it existed in the graveyard.
    """
    ok, reason = can_cast_via_havengul_lich(
        permission,
        target_card,
        actor_seat=actor_seat,
        current_turn=current_turn,
        is_own_main_phase=is_own_main_phase,
        stack_empty=stack_empty,
        has_priority=has_priority,
        has_flash=has_flash,
    )
    if not ok:
        return {"cast": False, "reason": reason, "permission": dict(permission), "delayed_trigger": None}

    updated_perm = dict(permission)
    updated_perm["consumed"] = True
    delayed_trigger = {
        "source_object_id": str(permission["source_object_id"]),
        "source_zcc": int(permission["source_zcc"]),
        "controller": actor_seat,
        "granted_turn": int(current_turn),
        "target_object_id": str(permission["target_object_id"]),
        "captured_activated_abilities": tuple(permission["captured_activated_abilities"]),
        "stack_position": "above_creature_spell",
        "resolves_before_spell": True,
    }
    return {
        "cast": True,
        "reason": None,
        "cast_origin": "graveyard",
        "permission": updated_perm,
        "delayed_trigger": delayed_trigger,
    }


def resolve_havengul_lich_delayed_trigger(
    delayed_trigger: Mapping[str, Any],
    lich: Mapping[str, Any] | None,
    *,
    current_turn: int,
) -> dict[str, Any]:
    """Resolve the delayed trigger granting captured activated abilities until end of turn."""
    if int(delayed_trigger.get("granted_turn", -1)) != int(current_turn):
        return {"granted": False, "reason": "turn_expired", "granted_abilities": ()}
    if (
        lich is None
        or lich.get("zone") != "battlefield"
        or str(lich.get("object_id")) != str(delayed_trigger.get("source_object_id"))
        or int(lich.get("zone_change_counter", -1)) != int(delayed_trigger.get("source_zcc", -2))
    ):
        return {"granted": False, "reason": "lich_left_battlefield", "granted_abilities": ()}
    abilities = tuple(delayed_trigger.get("captured_activated_abilities", ()))
    return {
        "granted": True,
        "reason": None,
        "lich_object_id": str(lich["object_id"]),
        "granted_abilities": abilities,
        "duration": "until_end_of_turn",
    }


def cleanup_havengul_lich_eot(
    permissions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Expire unused Havengul Lich permissions & EOT granted abilities during cleanup.

    Ruling (2011-01-22): if the creature card wasn't cast this turn, Havengul Lich
    gains none of its abilities.
    """
    expired_perms: list[dict[str, Any]] = []
    for perm in permissions:
        p = dict(perm)
        p["expired"] = True
        expired_perms.append(p)
    return {
        "permissions": tuple(expired_perms),
        "granted_abilities_remaining": (),
    }


__all__ = [
    "FAMILY_ID",
    "FAMILY_CARDS",
    "REANIM_GY_CAPABILITY_DEPENDENCIES",
    "REANIM_GY_REUSED_OWNERS",
    "P2B28Error",
    "apnap_order",
    "state_replay_hash",
    "is_creature",
    "is_land",
    "card_mana_value",
    "has_creature_type",
    "extract_activated_abilities",
    "build_p2_b28_manifest",
    # Angel of Sanctions
    "ANGEL_OF_SANCTIONS_NAME",
    "ANGEL_OF_SANCTIONS_EMBALM_COST",
    "ANGEL_OF_SANCTIONS_BASE_PROFILE",
    "angel_of_sanctions_embalm_copy_recipe",
    "angel_of_sanctions_embalm_descriptor",
    "is_legal_angel_of_sanctions_target",
    "resolve_angel_of_sanctions_etb",
    "return_angel_of_sanctions_exiled_on_ltb",
    "activate_angel_of_sanctions_embalm",
    "resolve_angel_of_sanctions_embalm",
    # Cauldron of Souls
    "CAULDRON_OF_SOULS_NAME",
    "persist_owner_spec",
    "activate_cauldron_of_souls",
    "resolve_cauldron_of_souls",
    "count_persist_triggers_on_death",
    "order_persist_triggers_apnap",
    "resolve_persist_trigger",
    "expire_cauldron_persist_grants",
    # Diabolic Servitude
    "DIABOLIC_SERVITUDE_NAME",
    "resolve_diabolic_servitude_etb",
    "detach_diabolic_servitude_link_on_zone_change",
    "resolve_diabolic_servitude_creature_dies",
    "resolve_diabolic_servitude_ltb",
    # Dredge the Mire
    "DREDGE_THE_MIRE_NAME",
    "dredge_the_mire_choice_order",
    "resolve_dredge_the_mire",
    "cleanup_dredge_the_mire_on_player_leave",
    # Epochrasite
    "EPOCHRASITE_NAME",
    "EPOCHRASITE_ENTRY_COUNTERS",
    "EPOCHRASITE_TIME_COUNTERS",
    "epochrasite_entry_plus_one_counters",
    "epochrasite_suspend_contract",
    "is_card_suspended",
    "resolve_epochrasite_death",
    "remove_epochrasite_time_counters",
    "resolve_epochrasite_upkeep_trigger",
    "resolve_epochrasite_suspend_cast_trigger",
    "epochrasite_haste_active",
    # General Leo Cristophe
    "GENERAL_LEO_NAME",
    "GENERAL_LEO_MAX_MANA_VALUE",
    "is_legal_general_leo_target",
    "resolve_general_leo_etb",
    # Grave Sifter
    "GRAVE_SIFTER_NAME",
    "resolve_grave_sifter_etb",
    # Havengul Lich
    "HAVENGUL_LICH_NAME",
    "HAVENGUL_LICH_ACTIVATION_COST",
    "activate_havengul_lich",
    "can_cast_via_havengul_lich",
    "cast_via_havengul_lich",
    "resolve_havengul_lich_delayed_trigger",
    "cleanup_havengul_lich_eot",
]
