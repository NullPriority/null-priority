"""Semantic runtime handlers for Nahiri, the Lithomancer (C14 Forged in Stone).

Implements the three loyalty abilities:
- ``+2``: Create a 1/1 white Kor Soldier creature token. You may attach an
  Equipment you control to it (non-targeting; CR 111.3, 301.5, 608.2c, 701.3).
- ``−2``: You may put an Equipment card from your hand or graveyard onto the
  battlefield (non-targeting, optional, enters unattached; CR 301.5b, 400.7,
  608.2c; hand candidates stay strictly private to the controller).
- ``−10``: Create a colorless Equipment artifact token named Stoneforged Blade.
  It has indestructible, "Equipped creature gets +5/+5 and has double strike,"
  and equip {0} (CR 111.3, 301.5, 702.4, 702.6a, 702.12).

The fourth printed ability ("Nahiri, the Lithomancer can be your commander.")
is already lowered by ``printed-commander-eligibility-v1`` under the trusted
``format.commander.printed_eligibility`` capability.

Uses ``quorune.entity_models.CardInstance`` exclusively (never ``quorune.model``).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance
from ..fixed_token_production import TOKEN_LITERAL_NAME_VERSION_FIELD
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import (
    shared_log_event_94dfe0c7 as _log_event,
    shared_resolve_state_87928090 as _resolve_state,
)
from .semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
    shared_card_type_line_e0a3a392 as _card_type_line,
)

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

NAHIRI_NAME = "Nahiri, the Lithomancer"

NAHIRI_PLUS_TWO_TEMPLATE_ID = "nahiri-lithomancer-kor-soldier-attach-v1"
NAHIRI_MINUS_TWO_TEMPLATE_ID = "nahiri-lithomancer-put-equipment-v1"
NAHIRI_MINUS_TEN_TEMPLATE_ID = "nahiri-lithomancer-stoneforged-blade-v1"

NAHIRI_PLUS_TWO_OP = "nahiri_create_kor_soldier_optional_attach"
NAHIRI_MINUS_TWO_OP = "nahiri_put_equipment_from_hand_or_graveyard"
NAHIRI_MINUS_TEN_OP = "nahiri_create_stoneforged_blade_token"

NAHIRI_PLUS_TWO_HANDLER_ID = "choice.loyalty.nahiri-kor-soldier-attach.v1"
NAHIRI_MINUS_TWO_HANDLER_ID = "choice.loyalty.nahiri-put-equipment.v1"
NAHIRI_MINUS_TEN_HANDLER_ID = "choice.loyalty.nahiri-stoneforged-blade.v1"

NAHIRI_PLUS_TWO_CAPABILITY = (
    "activation.loyalty.create_kor_soldier_optional_attach_equipment"
)
NAHIRI_MINUS_TWO_CAPABILITY = (
    "activation.loyalty.optional_put_equipment_from_hand_or_graveyard"
)
NAHIRI_MINUS_TEN_CAPABILITY = (
    "activation.loyalty.create_stoneforged_blade_equipment_token"
)

NAHIRI_PLUS_TWO_EVENT = "loyalty.nahiri.kor_soldier_resolved"
NAHIRI_MINUS_TWO_EVENT = "loyalty.nahiri.put_equipment_resolved"
NAHIRI_MINUS_TEN_EVENT = "loyalty.nahiri.stoneforged_blade_resolved"

KOR_SOLDIER_TOKEN_NAME = "Kor Soldier"
KOR_SOLDIER_TYPE_LINE = "Token Creature — Kor Soldier"
KOR_SOLDIER_COLORS: tuple[str, ...] = ("W",)
KOR_SOLDIER_POWER = 1
KOR_SOLDIER_TOUGHNESS = 1

STONEFORGED_BLADE_NAME = "Stoneforged Blade"
STONEFORGED_BLADE_TYPE_LINE = "Token Artifact — Equipment"
STONEFORGED_BLADE_ORACLE_TEXT = (
    "Indestructible\n"
    "Equipped creature gets +5/+5 and has double strike.\n"
    "Equip {0}"
)
STONEFORGED_BLADE_POWER_BONUS = 5
STONEFORGED_BLADE_TOUGHNESS_BONUS = 5
STONEFORGED_BLADE_EQUIPPED_KEYWORDS: tuple[str, ...] = ("double strike",)
STONEFORGED_BLADE_KEYWORDS: tuple[str, ...] = ("indestructible",)
STONEFORGED_BLADE_EQUIP_COST = "{0}"
STONEFORGED_BLADE_PROFILE_KEY = "stoneforged_blade_token"

NAHIRI_OPS: frozenset[str] = frozenset(
    {
        NAHIRI_PLUS_TWO_OP,
        NAHIRI_MINUS_TWO_OP,
        NAHIRI_MINUS_TEN_OP,
    }
)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NahiriCreateKorSoldierIntent:
    """Create a 1/1 white Kor Soldier creature token under ``controller``."""

    controller: str
    source_ref: str
    reason: str = NAHIRI_NAME


@dataclass(frozen=True)
class NahiriAttachEquipmentIntent:
    """Optionally attach one controlled Equipment to the created Kor Soldier."""

    controller: str
    source_ref: str
    token_ref: str
    equipment_ref: str | None = None
    reason: str = NAHIRI_NAME


@dataclass(frozen=True)
class NahiriPutEquipmentIntent:
    """Optionally put an Equipment card from hand or graveyard onto battlefield."""

    controller: str
    source_ref: str
    card_ref: str | None = None
    expected_from_zone: str | None = None
    reason: str = NAHIRI_NAME


@dataclass(frozen=True)
class NahiriCreateStoneforgedBladeIntent:
    """Create the colorless indestructible Stoneforged Blade Equipment token."""

    controller: str
    source_ref: str
    reason: str = NAHIRI_NAME


NAHIRI_INTENT_TYPES: tuple[type[Any], ...] = (
    NahiriCreateKorSoldierIntent,
    NahiriAttachEquipmentIntent,
    NahiriPutEquipmentIntent,
    NahiriCreateStoneforgedBladeIntent,
)


# ---------------------------------------------------------------------------
# Token characteristic builders
# ---------------------------------------------------------------------------


def kor_soldier_token_characteristics() -> dict[str, Any]:
    return {
        "type_line": KOR_SOLDIER_TYPE_LINE,
        "colors": list(KOR_SOLDIER_COLORS),
        "power": KOR_SOLDIER_POWER,
        "toughness": KOR_SOLDIER_TOUGHNESS,
        "keywords": [],
    }


def stoneforged_blade_token_characteristics() -> dict[str, Any]:
    return {
        "type_line": STONEFORGED_BLADE_TYPE_LINE,
        "colors": [],
        "keywords": list(STONEFORGED_BLADE_KEYWORDS),
        TOKEN_LITERAL_NAME_VERSION_FIELD: 1,
    }


def stoneforged_blade_annotation() -> dict[str, Any]:
    return {
        "profile": STONEFORGED_BLADE_PROFILE_KEY,
        "name": STONEFORGED_BLADE_NAME,
        "type_line": STONEFORGED_BLADE_TYPE_LINE,
        "colors": [],
        "keywords": list(STONEFORGED_BLADE_KEYWORDS),
        "equipped_power_bonus": STONEFORGED_BLADE_POWER_BONUS,
        "equipped_toughness_bonus": STONEFORGED_BLADE_TOUGHNESS_BONUS,
        "equipped_keywords": list(STONEFORGED_BLADE_EQUIPPED_KEYWORDS),
        "equip_cost": STONEFORGED_BLADE_EQUIP_COST,
        "rules_text": STONEFORGED_BLADE_ORACLE_TEXT,
    }


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _effective_types_and_subtypes(
    host_or_query: Any,
    card: Any,
) -> tuple[set[str], set[str], set[str]]:
    type_line = _card_type_line(host_or_query, card)
    if not type_line and hasattr(card, "annotations") and isinstance(card.annotations, Mapping):
        raw = card.annotations.get("type_line")
        if isinstance(raw, str):
            type_line = raw
    return type_parts(type_line)


def _card_keywords_lower(host_or_query: Any, card: Any) -> frozenset[str]:
    found: set[str] = set()
    eff_fn = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            data = eff_fn(card)
        except Exception:
            data = None
        if isinstance(data, Mapping):
            for kw in data.get("keywords") or ():
                if isinstance(kw, str) and kw.strip():
                    found.add(kw.strip().casefold())
    for kw in getattr(card, "temporary_keywords", ()) or ():
        if isinstance(kw, str) and kw.strip():
            found.add(kw.strip().casefold())
    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        for kw in anns.get("keywords") or ():
            if isinstance(kw, str) and kw.strip():
                found.add(kw.strip().casefold())
    return frozenset(found)


def _is_equipment_object(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    _, subtypes, _ = _effective_types_and_subtypes(host_or_query, card)
    return "equipment" in subtypes


def _is_creature_object(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    types, _, _ = _effective_types_and_subtypes(host_or_query, card)
    return "creature" in types


def _equipment_can_attach_to_creature(
    host_or_query: Any,
    equipment: Any,
    creature: Any,
    controller: str,
) -> bool:
    """Return True if ``equipment`` can legally attach to ``creature`` via Nahiri +2.

    Enforces CR 301.5c: an Equipment that is currently a creature cannot attach
    to another creature unless it has reconfigure.
    """
    if equipment is None or creature is None:
        return False
    if getattr(equipment, "zone", None) != "battlefield":
        return False
    if getattr(creature, "zone", None) != "battlefield":
        return False
    if getattr(equipment, "controller", None) != controller:
        return False
    if getattr(equipment, "phased_out", False) or getattr(creature, "phased_out", False):
        return False
    if not _is_equipment_object(host_or_query, equipment):
        return False
    eq_oid = getattr(equipment, "object_id", None)
    cr_oid = getattr(creature, "object_id", None)
    if eq_oid and cr_oid and eq_oid == cr_oid:
        return False
    if _is_creature_object(host_or_query, equipment):
        if "reconfigure" not in _card_keywords_lower(host_or_query, equipment):
            return False
    return True


def _next_timestamp(state: Any) -> int:
    current = int(getattr(state, "timestamp_sequence", 0) or 0) + 1
    if hasattr(state, "timestamp_sequence"):
        state.timestamp_sequence = current
    return current


def _next_token_id(state: Any, prefix: str) -> str:
    cards = getattr(state, "cards", None) or {}
    seq = len(cards) + 1
    candidate = f"{prefix}-{seq}"
    while candidate in cards:
        seq += 1
        candidate = f"{prefix}-{seq}"
    return candidate


def _detach_from_current_host(state: Any, equipment: Any) -> None:
    eq_oid = str(getattr(equipment, "object_id", "") or "")
    old_host_id = getattr(equipment, "attached_to", None)
    if not old_host_id:
        return
    cards = getattr(state, "cards", None) or {}
    old_host = cards.get(old_host_id)
    if old_host is not None:
        old_atts = getattr(old_host, "attachments", None)
        if isinstance(old_atts, list):
            old_atts[:] = [att for att in old_atts if att != eq_oid]
    equipment.attached_to = None


def _attach_equipment_to_permanent(state: Any, equipment: Any, recipient: Any) -> None:
    eq_oid = str(getattr(equipment, "object_id", "") or "")
    rc_oid = str(getattr(recipient, "object_id", "") or "")
    if not eq_oid or not rc_oid:
        raise SemanticNodeError("Equipment and recipient require stable object IDs")
    if getattr(equipment, "attached_to", None) != rc_oid:
        _detach_from_current_host(state, equipment)
    equipment.attached_to = rc_oid
    atts = getattr(recipient, "attachments", None)
    if not isinstance(atts, list):
        atts = []
        recipient.attachments = atts
    if eq_oid not in atts:
        atts.append(eq_oid)


def _supports_full_token_creation(sink: Any, state: Any) -> bool:
    return (
        state is not None
        and hasattr(state, "stack")
        and hasattr(sink, "semantics")
        and hasattr(sink, "card_db")
        and hasattr(sink, "_require_seat")
    )


def _spawn_token_entity(
    sink: Any,
    controller: str,
    *,
    name: str,
    characteristics: dict[str, Any],
    prefix: str,
    reason: str,
    extra_annotations: dict[str, Any] | None = None,
) -> CardInstance:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{reason}: missing GameState")
    if _supports_full_token_creation(sink, state):
        from ..token_creation import create_tokens

        refs = create_tokens(
            sink,
            controller,
            name=name,
            quantity=1,
            tapped=False,
            characteristics=characteristics,
            reason=reason,
        )
        if refs:
            created = _card_by_ref(sink, str(refs[0]))
            if created is not None:
                if extra_annotations:
                    anns = getattr(created, "annotations", None)
                    if not isinstance(anns, dict):
                        anns = {}
                        created.annotations = anns
                    anns.update(extra_annotations)
                return created

    players = getattr(state, "players", None) or {}
    if controller not in players:
        raise SemanticNodeError(f"{reason}: unknown controller {controller!r}")
    token_id = _next_token_id(state, prefix)
    ts = _next_timestamp(state)
    turn_seq = int(getattr(state, "turn_sequence", 1) or 1)
    annotations: dict[str, Any] = {
        "name": name,
        "type_line": characteristics["type_line"],
        "colors": list(characteristics.get("colors", ())),
        "keywords": list(characteristics.get("keywords", ())),
        "is_token": True,
    }
    if "power" in characteristics:
        annotations["power"] = characteristics["power"]
    if "toughness" in characteristics:
        annotations["toughness"] = characteristics["toughness"]
    if TOKEN_LITERAL_NAME_VERSION_FIELD in characteristics:
        annotations[TOKEN_LITERAL_NAME_VERSION_FIELD] = characteristics[
            TOKEN_LITERAL_NAME_VERSION_FIELD
        ]
    if extra_annotations:
        annotations.update(extra_annotations)
    token = CardInstance(
        object_id=token_id,
        ref=token_id,
        oracle_id=f"token:{prefix}",
        printed_name=name,
        owner=controller,
        controller=controller,
        zone="battlefield",
        is_token=True,
        object_kind="token",
        zone_timestamp=ts,
        entered_battlefield_turn_sequence=turn_seq,
        annotations=annotations,
    )
    state.cards[token_id] = token
    bf = players[controller].zones.setdefault("battlefield", [])
    if token_id not in bf:
        bf.append(token_id)
    return token


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------


def controlled_attachable_equipment_refs(
    host_or_query: Any,
    controller: str,
    recipient_ref: str,
) -> tuple[str, ...]:
    """Return sorted refs of Equipment controlled by ``controller`` attachable to ``recipient_ref``."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    recipient = _card_by_ref(host_or_query, recipient_ref)
    if recipient is None or getattr(recipient, "zone", None) != "battlefield":
        return ()
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in list(pstate.zones.get("battlefield", ())):
        card = cards.get(oid)
        if _equipment_can_attach_to_creature(host_or_query, card, recipient, controller):
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(sorted(dict.fromkeys(refs)))


def hand_or_graveyard_equipment_refs(
    host_or_query: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted refs of Equipment cards in ``controller``'s hand or graveyard."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    if pstate is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for zone_name in ("hand", "graveyard"):
        for oid in list(pstate.zones.get(zone_name, ())):
            card = cards.get(oid)
            if card is None or getattr(card, "zone", None) != zone_name:
                continue
            if getattr(card, "is_token", False):
                continue
            if _is_equipment_object(host_or_query, card):
                refs.append(str(getattr(card, "ref", oid)))
    return tuple(sorted(dict.fromkeys(refs)))


def is_stoneforged_blade_token(card: Any) -> bool:
    """Return True if ``card`` is a Stoneforged Blade token created with its profile annotation."""
    if card is None or not getattr(card, "is_token", False):
        return False
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, Mapping):
        return False
    return anns.get("profile") == STONEFORGED_BLADE_PROFILE_KEY


def stoneforged_blade_bonus_for_creature(
    host_or_query: Any,
    creature: Any,
) -> tuple[int, int, tuple[str, ...]]:
    """Return ``(power_bonus, toughness_bonus, keywords)`` from attached Stoneforged Blades."""
    state = _resolve_state(host_or_query)
    if state is None or creature is None:
        return (0, 0, ())
    cards = getattr(state, "cards", None) or {}
    power = 0
    toughness = 0
    keywords: list[str] = []
    for att_oid in getattr(creature, "attachments", ()) or ():
        att = cards.get(att_oid)
        if att is None or getattr(att, "zone", None) != "battlefield":
            continue
        if is_stoneforged_blade_token(att):
            power += STONEFORGED_BLADE_POWER_BONUS
            toughness += STONEFORGED_BLADE_TOUGHNESS_BONUS
            for kw in STONEFORGED_BLADE_EQUIPPED_KEYWORDS:
                if kw not in keywords:
                    keywords.append(kw)
    return (power, toughness, tuple(keywords))


def equip_stoneforged_blade_zero(
    sink: Any,
    *,
    controller: str,
    equipment_ref: str,
    creature_ref: str,
) -> tuple[str, dict[str, Any]]:
    """Activate and resolve Stoneforged Blade's ``equip {0}`` ability (CR 702.6a)."""
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError("Stoneforged Blade equip {0}: missing GameState")
    equipment = _card_by_ref(sink, equipment_ref)
    creature = _card_by_ref(sink, creature_ref)
    if not is_stoneforged_blade_token(equipment):
        raise SemanticNodeError(
            f"Stoneforged Blade equip {{0}}: {equipment_ref!r} is not a Stoneforged Blade token"
        )
    if getattr(creature, "zone", None) != "battlefield" or getattr(creature, "controller", None) != controller:
        raise SemanticNodeError(
            f"Stoneforged Blade equip {{0}}: {creature_ref!r} is not a creature you control"
        )
    if not _is_creature_object(sink, creature):
        raise SemanticNodeError(
            f"Stoneforged Blade equip {{0}}: {creature_ref!r} is not a creature"
        )
    if not _equipment_can_attach_to_creature(sink, equipment, creature, controller):
        raise SemanticNodeError(
            f"Stoneforged Blade equip {{0}}: cannot attach {equipment_ref!r} to {creature_ref!r}"
        )
    _attach_equipment_to_permanent(state, equipment, creature)
    details = {
        "equipment_ref": str(getattr(equipment, "ref", equipment_ref)),
        "creature_ref": str(getattr(creature, "ref", creature_ref)),
        "equip_cost": STONEFORGED_BLADE_EQUIP_COST,
    }
    _log_event(
        sink,
        controller,
        "equipment.stoneforged_blade.equipped",
        f"Attached {STONEFORGED_BLADE_NAME} to {details['creature_ref']} via equip {{0}}",
        details,
    )
    return controller, details


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------


def execute_nahiri_create_kor_soldier(
    sink: Any,
    intent: NahiriCreateKorSoldierIntent,
) -> tuple[str, dict[str, Any]]:
    token = _spawn_token_entity(
        sink,
        intent.controller,
        name=KOR_SOLDIER_TOKEN_NAME,
        characteristics=kor_soldier_token_characteristics(),
        prefix="token-kor-soldier",
        reason=intent.reason,
    )
    details = {
        "token_ref": token.ref,
        "token_name": KOR_SOLDIER_TOKEN_NAME,
        "type_line": KOR_SOLDIER_TYPE_LINE,
        "colors": list(KOR_SOLDIER_COLORS),
        "power": KOR_SOLDIER_POWER,
        "toughness": KOR_SOLDIER_TOUGHNESS,
    }
    _log_event(
        sink,
        intent.controller,
        NAHIRI_PLUS_TWO_EVENT,
        f"{NAHIRI_NAME}: created 1/1 white Kor Soldier token {token.ref}",
        details,
    )
    return intent.controller, details


def execute_nahiri_attach_equipment(
    sink: Any,
    intent: NahiriAttachEquipmentIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{NAHIRI_NAME} +2: missing GameState")
    if intent.equipment_ref is None:
        details = {
            "token_ref": intent.token_ref,
            "attached_equipment_ref": None,
            "declined": True,
        }
        _log_event(
            sink,
            intent.controller,
            NAHIRI_PLUS_TWO_EVENT,
            f"{NAHIRI_NAME}: declined attaching an Equipment to {intent.token_ref}",
            details,
        )
        return intent.controller, details

    token = _card_by_ref(sink, intent.token_ref)
    if token is None or getattr(token, "zone", None) != "battlefield":
        details = {
            "token_ref": intent.token_ref,
            "attached_equipment_ref": None,
            "recipient_left_battlefield": True,
        }
        _log_event(
            sink,
            intent.controller,
            NAHIRI_PLUS_TWO_EVENT,
            f"{NAHIRI_NAME}: Kor Soldier token {intent.token_ref} is no longer on the battlefield",
            details,
        )
        return intent.controller, details

    equipment = _card_by_ref(sink, intent.equipment_ref)
    if not _equipment_can_attach_to_creature(sink, equipment, token, intent.controller):
        raise SemanticNodeError(
            f"{NAHIRI_NAME} +2: Equipment {intent.equipment_ref!r} cannot be attached to {intent.token_ref!r}"
        )
    old_host_id = getattr(equipment, "attached_to", None)
    _attach_equipment_to_permanent(state, equipment, token)
    details = {
        "token_ref": str(getattr(token, "ref", intent.token_ref)),
        "attached_equipment_ref": str(getattr(equipment, "ref", intent.equipment_ref)),
        "previous_attached_to": old_host_id,
    }
    _log_event(
        sink,
        intent.controller,
        NAHIRI_PLUS_TWO_EVENT,
        f"{NAHIRI_NAME}: attached {details['attached_equipment_ref']} to {details['token_ref']}",
        details,
    )
    return intent.controller, details


def execute_nahiri_put_equipment(
    sink: Any,
    intent: NahiriPutEquipmentIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    if state is None:
        raise SemanticNodeError(f"{NAHIRI_NAME} -2: missing GameState")
    if intent.card_ref is None:
        details = {"equipment_ref": None, "declined": True}
        _log_event(
            sink,
            intent.controller,
            NAHIRI_MINUS_TWO_EVENT,
            f"{NAHIRI_NAME}: declined putting an Equipment onto the battlefield",
            details,
        )
        return intent.controller, details

    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"{NAHIRI_NAME} -2: unknown controller {intent.controller!r}")

    card = _card_by_ref(sink, intent.card_ref)
    if card is None:
        raise SemanticNodeError(f"{NAHIRI_NAME} -2: card {intent.card_ref!r} not found")
    from_zone = getattr(card, "zone", None)
    if from_zone not in ("hand", "graveyard"):
        raise SemanticNodeError(
            f"{NAHIRI_NAME} -2: card {intent.card_ref!r} is in {from_zone!r}, expected hand or graveyard"
        )
    if intent.expected_from_zone is not None and from_zone != intent.expected_from_zone:
        raise SemanticNodeError(
            f"{NAHIRI_NAME} -2: card {intent.card_ref!r} moved from {intent.expected_from_zone!r} to {from_zone!r}"
        )
    oid = str(getattr(card, "object_id", ""))
    src_list = pstate.zones.get(from_zone, [])
    if oid not in src_list:
        raise SemanticNodeError(
            f"{NAHIRI_NAME} -2: card {intent.card_ref!r} is not in {intent.controller}'s {from_zone}"
        )
    if getattr(card, "is_token", False) or not _is_equipment_object(sink, card):
        raise SemanticNodeError(
            f"{NAHIRI_NAME} -2: card {intent.card_ref!r} is not an Equipment card"
        )

    src_list.remove(oid)
    bf_list = pstate.zones.setdefault("battlefield", [])
    if oid not in bf_list:
        bf_list.append(oid)

    card.zone = "battlefield"
    card.controller = intent.controller
    card.tapped = False
    card.face_down = False
    card.has_left_battlefield = False
    card.attached_to = None
    card.attachments = []
    if hasattr(card, "zone_change_counter"):
        card.zone_change_counter = int(getattr(card, "zone_change_counter", 0) or 0) + 1
    if hasattr(card, "zone_timestamp"):
        card.zone_timestamp = _next_timestamp(state)
    if hasattr(card, "entered_battlefield_turn_sequence"):
        card.entered_battlefield_turn_sequence = int(getattr(state, "turn_sequence", 1) or 1)
    if hasattr(card, "revealed_to"):
        card.revealed_to = []
    if hasattr(card, "known_to"):
        card.known_to = []

    details = {
        "equipment_ref": str(getattr(card, "ref", intent.card_ref)),
        "from_zone": from_zone,
        "entered_unattached": True,
    }
    _log_event(
        sink,
        intent.controller,
        NAHIRI_MINUS_TWO_EVENT,
        f"{NAHIRI_NAME}: put Equipment {details['equipment_ref']} from {from_zone} onto the battlefield",
        details,
    )
    return intent.controller, details


def execute_nahiri_create_stoneforged_blade(
    sink: Any,
    intent: NahiriCreateStoneforgedBladeIntent,
) -> tuple[str, dict[str, Any]]:
    token = _spawn_token_entity(
        sink,
        intent.controller,
        name=STONEFORGED_BLADE_NAME,
        characteristics=stoneforged_blade_token_characteristics(),
        prefix="token-stoneforged-blade",
        reason=intent.reason,
        extra_annotations=stoneforged_blade_annotation(),
    )
    details = {
        "token_ref": token.ref,
        "token_name": STONEFORGED_BLADE_NAME,
        "type_line": STONEFORGED_BLADE_TYPE_LINE,
        "colors": [],
        "keywords": list(STONEFORGED_BLADE_KEYWORDS),
        "equipped_power_bonus": STONEFORGED_BLADE_POWER_BONUS,
        "equipped_toughness_bonus": STONEFORGED_BLADE_TOUGHNESS_BONUS,
        "equipped_keywords": list(STONEFORGED_BLADE_EQUIPPED_KEYWORDS),
        "equip_cost": STONEFORGED_BLADE_EQUIP_COST,
    }
    _log_event(
        sink,
        intent.controller,
        NAHIRI_MINUS_TEN_EVENT,
        f"{NAHIRI_NAME}: created {STONEFORGED_BLADE_NAME} Equipment token {token.ref}",
        details,
    )
    return intent.controller, details


def execute_nahiri_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, NahiriCreateKorSoldierIntent):
        return execute_nahiri_create_kor_soldier(sink, intent)
    if isinstance(intent, NahiriAttachEquipmentIntent):
        return execute_nahiri_attach_equipment(sink, intent)
    if isinstance(intent, NahiriPutEquipmentIntent):
        return execute_nahiri_put_equipment(sink, intent)
    if isinstance(intent, NahiriCreateStoneforgedBladeIntent):
        return execute_nahiri_create_stoneforged_blade(sink, intent)
    raise SemanticNodeError(f"Unsupported Nahiri intent: {type(intent).__name__}")
