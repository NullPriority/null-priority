"""Consolidated P2 Stage B runtime module: mana_casting_01_runtime.

Bundles: p2_b3_08_runtime, p2_b3_39_runtime
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
import re

from .context import card_has_semantic_capability, SemanticNodeError
from ..characteristic_evaluation import type_parts
from ..entity_models import CardInstance
from .event_logging import build_and_append_event


def _emit_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_objects: list[str] | tuple[str, ...] = (),
    changed_players: list[str] | tuple[str, ...] = (),
    visibility: str = "public",
) -> Any:
    return build_and_append_event(
        sink,
        actor,
        code,
        summary,
        details,
        changed_objects=changed_objects,
        changed_players=changed_players,
        visibility=visibility,
        importance=1,
        update_yield_epochs=True,
    )
def _effective_type_line(card_db: Any, card: CardInstance) -> str:
    ann = card.annotations if isinstance(card.annotations, Mapping) else {}
    tl = ann.get("type_line")
    if isinstance(tl, str) and tl.strip():
        return tl
    if card_db is not None:
        try:
            rec = card_db.lookup(card.printed_name)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""
def _find_card_by_object_id(state: Any, object_id: str | None) -> CardInstance | None:
    if not object_id:
        return None
    return state.cards.get(object_id)
from ..rules.p2_host_helpers import lookup_card_by_ref


def _find_card_by_ref(state: Any, ref: str | None) -> CardInstance | None:
    return lookup_card_by_ref(state, ref, match_object_id=True)
from ..rules.p2_host_helpers import filtered_active_seats


# === p2_b3_08_runtime ===
# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

UMBRA_MYSTIC_NAME = "Umbra Mystic"
UMBRA_MYSTIC_ORACLE_ID = "c0a4f47c-c7f9-4b95-aa1b-30580e4cf030"
UMBRA_MYSTIC_OP = "p2_b3_08_umbra_mystic_grant"
UMBRA_MYSTIC_CAPABILITY = "static.continuous.umbra_mystic_grant_umbra_armor"
UMBRA_MYSTIC_TEMPLATE_ID = "p2-b3-08-umbra-mystic-grant-v1"
UMBRA_MYSTIC_DEPS: tuple[str, ...] = (
    "permanent.destroy.umbra_armor",
    "ability.umbra_armor.fragment",
)

DESECRATE_REALITY_NAME = "Desecrate Reality"
DESECRATE_REALITY_ORACLE_ID = "c9cd57f6-1f69-4ea1-9672-ca944759c7e8"

DESECRATE_EXILE_OP = "p2_b3_08_desecrate_reality_exile"
DESECRATE_EXILE_HANDLER_ID = "choice.p2-b3-08.desecrate-reality-exile.v1"
DESECRATE_EXILE_CAPABILITY = "spell.resolution.desecrate_reality_even_mv_exile"
DESECRATE_EXILE_TEMPLATE_ID = "p2-b3-08-desecrate-reality-exile-v1"
DESECRATE_EXILE_DEPS: tuple[str, ...] = (
    "target.cardinality.any_number",
    "target.set.one_per_player",
    "target.revalidate_resolution",
)

DESECRATE_ADAMANT_OP = "p2_b3_08_desecrate_reality_adamant"
DESECRATE_ADAMANT_HANDLER_ID = "choice.p2-b3-08.desecrate-reality-adamant.v1"
DESECRATE_ADAMANT_CAPABILITY = "spell.resolution.desecrate_reality_adamant_return"
DESECRATE_ADAMANT_TEMPLATE_ID = "p2-b3-08-desecrate-reality-adamant-v1"
DESECRATE_ADAMANT_DEPS: tuple[str, ...] = (
    "casting.payment.mana_unit_counts",
)

P2_B3_08_OPS = frozenset({
    UMBRA_MYSTIC_OP,
    DESECRATE_EXILE_OP,
    DESECRATE_ADAMANT_OP,
})

P2_B3_08_CAPABILITIES: tuple[str, ...] = (
    UMBRA_MYSTIC_CAPABILITY,
    DESECRATE_EXILE_CAPABILITY,
    DESECRATE_ADAMANT_CAPABILITY,
)

P2_B3_08_ORACLE_IDS: dict[str, str] = {
    UMBRA_MYSTIC_NAME: UMBRA_MYSTIC_ORACLE_ID,
    DESECRATE_REALITY_NAME: DESECRATE_REALITY_ORACLE_ID,
}

PERMANENT_TYPES = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
})


# ---------------------------------------------------------------------------
# Umbra Mystic static ability helper (called from quorune/umbra_armor.py)
# ---------------------------------------------------------------------------

def umbra_mystic_bonus_instances(host: Any, recipient_controller: str) -> int:
    """Return how many phased-in battlefield Umbra Mystics ``recipient_controller`` controls.

    Each such Umbra Mystic grants one instance of umbra armor to every Aura
    attached to a permanent that player controls (CR 702.89a, 613.1f).
    """
    bonus = 0
    for key, card in host.state.cards.items():
        if key != card.object_id:
            continue
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller != recipient_controller:
            continue
        if getattr(card, "face_down", False):
            continue
        data = host._effective_card_data(card)
        if not card_has_semantic_capability(card, UMBRA_MYSTIC_CAPABILITY):
            continue
        bonus += 1
    return bonus


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _current_resolving_item(
    sink: Any,
    stack_ref: str,
    actor: str,
    allowed_kinds: frozenset[str],
) -> Any:
    from ..stack_resolution import shared_find_resolving_item

    return shared_find_resolving_item(
        sink,
        stack_ref,
        actor,
        error_cls=SemanticNodeError,
        allowed_kinds=allowed_kinds,
        per_field_errors=True,
    )


def _card_mana_value(host: Any, card: Any) -> int | None:
    """Return exact integer mana value of ``card``, or ``None`` if unavailable."""
    eff = host._effective_card_data(card)
    raw = eff.get("mana_value")
    if raw is None:
        raw = eff.get("cmc")
    if raw is None:
        rec = host.card_record(card) if callable(getattr(host, "card_record", None)) else None
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
            if raw is None:
                raw = getattr(rec, "cmc", None)
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 0 else None
    if isinstance(raw, float) and raw.is_integer():
        val = int(raw)
        return val if val >= 0 else None
    return None


def _is_permanent_card(host: Any, card: Any) -> bool:
    from ..effect_runtime.state_and_permissions import is_permanent_card

    return is_permanent_card(
        host,
        card,
        PERMANENT_TYPES,
        type_parts_fn=lambda h, c: h._type_parts(str(h._effective_card_data(c).get("type_line") or "")),
        lowercase_types=True,
    )


def is_legal_desecrate_exile_target(host: Any, card: Any | None, actor: str, opponent: str) -> bool:
    """Return True if ``card`` is a legal Desecrate Reality exile target for ``opponent``."""
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    if card.controller != opponent or opponent == actor:
        return False
    if opponent not in host.active_seats:
        return False
    mv = _card_mana_value(host, card)
    if mv is None or mv % 2 != 0:
        return False
    eff = host._effective_card_data(card)
    keywords = {str(k).casefold() for k in (eff.get("keywords") or ())}
    if "shroud" in keywords or "hexproof" in keywords:
        return False
    return True


def is_legal_desecrate_adamant_card(host: Any, card: Any | None, actor: str) -> bool:
    """Return True if ``card`` is a permanent card with odd mana value in ``actor``'s graveyard."""
    if card is None or card.zone != "graveyard":
        return False
    if card.owner != actor:
        return False
    if not _is_permanent_card(host, card):
        return False
    mv = _card_mana_value(host, card)
    return mv is not None and mv % 2 == 1


def colorless_mana_spent_for_item(host: Any, item: Any) -> int:
    """Return exact colorless mana spent to cast ``item`` (0 for copies / non-casts)."""
    counts = getattr(item, "mana_spent_counts", None)
    if counts is None or not getattr(item, "card_object_id", None):
        return 0
    card = host.state.cards.get(item.card_object_id)
    if card is None:
        return 0
    try:
        return int(counts.count_for(card, "C"))
    except ValueError:
        return 0


def _move_to_zone(
    sink: Any,
    card: Any,
    *,
    destination: str,
    controller: str | None = None,
    cause: str,
    actor: str,
) -> None:
    del actor
    from ..zone_transitions import ZoneTransitionOwner
    ZoneTransitionOwner(sink).move_card(
        card.object_id,
        destination,
        controller=controller,
        reason=cause,
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DesecrateRealityExileIntent:
    actor: str
    stack_ref: str
    targets: tuple[tuple[str, str, str], ...]
    reason: str = DESECRATE_REALITY_NAME


@dataclass(frozen=True, slots=True)
class DesecrateRealityAdamantReturnIntent:
    actor: str
    stack_ref: str
    card_ref: str
    expected_logical_object_id: str
    reason: str = DESECRATE_REALITY_NAME


P2_B3_08_INTENT_TYPES = (
    DesecrateRealityExileIntent,
    DesecrateRealityAdamantReturnIntent,
)


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b3_08_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == DESECRATE_EXILE_OP:
        # Short-circuit multi-step prepend_effects continuation dicts
        if "remaining_opponents" in raw_effect or "selected_targets" in raw_effect:
            return dict(raw_effect)
        return {
            "op": DESECRATE_EXILE_OP,
            "p2_b3_08_version": 1,
            "controller": item.controller,
            "stack_ref": item.ref,
        }
    if op == DESECRATE_ADAMANT_OP:
        return {
            "op": DESECRATE_ADAMANT_OP,
            "p2_b3_08_version": 1,
            "controller": item.controller,
            "stack_ref": item.ref,
            "colorless_spent": colorless_mana_spent_for_item(host, item),
        }
    return None


# ---------------------------------------------------------------------------
# Intent executors (invoked from creation_execution.py)
# ---------------------------------------------------------------------------

def execute_p2_b3_08_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, DesecrateRealityExileIntent):
        _current_resolving_item(sink, intent.stack_ref, intent.actor, frozenset({"spell"}))
        to_exile: list[Any] = []
        seen_opponents: set[str] = set()
        for opponent, target_ref, expected_logical in intent.targets:
            if opponent in seen_opponents:
                raise SemanticNodeError("Duplicate opponent in Desecrate Reality targets")
            seen_opponents.add(opponent)
            card = next(
                (c for c in sink.state.cards.values() if c.ref == target_ref),
                None,
            )
            if card is None or card.logical_object_id != expected_logical:
                continue
            if not is_legal_desecrate_exile_target(sink, card, intent.actor, opponent):
                continue
            to_exile.append(card)
        exiled_refs: list[str] = []
        if to_exile:
            from ..zone_transition_model import ZoneTransitionKind
            from ..zone_transitions import ZoneTransitionOwner
            ZoneTransitionOwner(sink).move_cards_simultaneously(
                [(card.object_id, "exile") for card in to_exile],
                reason=DESECRATE_REALITY_NAME,
                transition_kinds={card.object_id: ZoneTransitionKind.ORDINARY for card in to_exile},
                exiling_controllers={card.object_id: intent.actor for card in to_exile},
            )
            exiled_refs = [card.ref for card in to_exile]
        return intent.actor, tuple(exiled_refs)

    if isinstance(intent, DesecrateRealityAdamantReturnIntent):
        item = _current_resolving_item(sink, intent.stack_ref, intent.actor, frozenset({"spell"}))
        if colorless_mana_spent_for_item(sink, item) < 3:
            raise SemanticNodeError("Desecrate Reality Adamant requires at least 3 colorless mana spent")
        card = next(
            (c for c in sink.state.cards.values() if c.ref == intent.card_ref),
            None,
        )
        if card is None or card.logical_object_id != intent.expected_logical_object_id:
            return intent.actor, None
        if not is_legal_desecrate_adamant_card(sink, card, intent.actor):
            return intent.actor, None
        _move_to_zone(
            sink,
            card,
            destination="battlefield",
            controller=intent.actor,
            cause=DESECRATE_REALITY_NAME,
            actor=intent.actor,
        )
        return intent.actor, card.ref

    raise SemanticNodeError(f"Unsupported p2_b3_08 intent: {type(intent).__name__}")


# === p2_b3_39_runtime ===
# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

MANA_CANNONS_NAME = "Mana Cannons"
MANA_CANNONS_ORACLE_ID = "26d28b68-e03b-4367-ae4b-5e54f42f8a88"
MANA_CANNONS_TRIGGER_OP = "p2_b3_39_mana_cannons_trigger"
MANA_CANNONS_TEMPLATE_ID = "p2-b3-39-mana-cannons-cast-damage-v1"
MANA_CANNONS_CAPABILITY = "trigger.spell_cast.mana_cannons_color_count_damage"
MANA_CANNONS_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)
MANA_CANNONS_TARGET_HANDLER_ID = "choice.p2-b3-39.mana-cannons-target.v1"

ARCHPRIEST_NAME = "Archpriest of Iona"
ARCHPRIEST_ORACLE_ID = "a8730922-3f47-4c07-bdd5-4a0f557a3d3d"
ARCHPRIEST_POWER_OP = "p2_b3_39_archpriest_party_power"
ARCHPRIEST_COMBAT_OP = "p2_b3_39_archpriest_combat_trigger"
ARCHPRIEST_POWER_TEMPLATE_ID = "p2-b3-39-archpriest-of-iona-party-power-cda-v1"
ARCHPRIEST_COMBAT_TEMPLATE_ID = "p2-b3-39-archpriest-of-iona-combat-buff-v1"
ARCHPRIEST_POWER_CAPABILITY = "static.cda.archpriest_of_iona_party_power"
ARCHPRIEST_COMBAT_CAPABILITY = "trigger.beginning_of_combat.archpriest_of_iona_full_party_buff"
ARCHPRIEST_COMBAT_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
)
ARCHPRIEST_COMBAT_HANDLER_ID = "choice.p2-b3-39.archpriest-of-iona-combat-target.v1"
ARCHPRIEST_BUFF_ANNOTATION = "archpriest_of_iona_eot_buffs"

P2_B3_39_OPS = frozenset({
    MANA_CANNONS_TRIGGER_OP,
    ARCHPRIEST_POWER_OP,
    ARCHPRIEST_COMBAT_OP,
})

P2_B3_39_CAPABILITIES: tuple[str, ...] = (
    MANA_CANNONS_CAPABILITY,
    ARCHPRIEST_POWER_CAPABILITY,
    ARCHPRIEST_COMBAT_CAPABILITY,
)

P2_B3_39_ORACLE_IDS: dict[str, str] = {
    MANA_CANNONS_NAME: MANA_CANNONS_ORACLE_ID,
    ARCHPRIEST_NAME: ARCHPRIEST_ORACLE_ID,
}

PARTY_ROLES: tuple[str, ...] = ("Cleric", "Rogue", "Warrior", "Wizard")
_MTG_COLOR_MAP: dict[str, str] = {
    "W": "W",
    "WHITE": "W",
    "U": "U",
    "BLUE": "U",
    "B": "B",
    "BLACK": "B",
    "R": "R",
    "RED": "R",
    "G": "G",
    "GREEN": "G",
}
_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")
_REMINDER_RE = re.compile(r"\([^)]*\)")


# ---------------------------------------------------------------------------
# Shared internal helpers
# ---------------------------------------------------------------------------

def _strip_reminder_text(text: str) -> str:
    return _REMINDER_RE.sub("", text or "").strip()










def _is_on_battlefield(state: Any, card: CardInstance | None) -> bool:
    if card is None or bool(getattr(card, "phased_out", False)) or getattr(card, "zone", None) != "battlefield":
        return False
    ctrl = getattr(card, "controller", None) or getattr(card, "owner", None)
    player = (getattr(state, "players", None) or {}).get(ctrl) if ctrl else None
    if player is None:
        return False
    return getattr(card, "object_id", None) in player.zones.get("battlefield", ())


def _active_seats(state: Any) -> tuple[str, ...]:
    return filtered_active_seats(state, check_direct=False, source="turn_order", filter_eliminated=True, stringify=False)


# ---------------------------------------------------------------------------
# Mana Cannons helpers (CR 105.2 / 202.2 / 115.4 / 120.3)
# ---------------------------------------------------------------------------

def _normalize_color_set(raw_colors: Any) -> tuple[str, ...]:
    found: set[str] = set()
    if isinstance(raw_colors, (list, tuple, set, frozenset)):
        for c in raw_colors:
            code = _MTG_COLOR_MAP.get(str(c).strip().upper())
            if code:
                found.add(code)
    order = ("W", "U", "B", "R", "G")
    return tuple(c for c in order if c in found)


def _colors_from_mana_cost(mana_cost: str | None) -> tuple[str, ...]:
    if not mana_cost:
        return ()
    found: set[str] = set()
    for match in _MANA_SYMBOL_RE.finditer(mana_cost):
        token = match.group(1).upper()
        for part in token.split("/"):
            code = _MTG_COLOR_MAP.get(part)
            if code:
                found.add(code)
    order = ("W", "U", "B", "R", "G")
    return tuple(c for c in order if c in found)


def spell_colors_p2_b3_39(card_db: Any, spell: Any) -> tuple[str, ...]:
    """Return the canonical color tuple (subset of WUBRG) for ``spell``.

    Respects explicit ``colors`` (including empty ``[]`` for devoid / colorless
    spells). Falls back to ``mana_cost`` parsing when explicit colors are absent.
    """
    if spell is None:
        return ()

    # 1. Explicit keywords check for Devoid (CR 702.114a)
    kws: Any = None
    if isinstance(spell, Mapping):
        kws = spell.get("keywords")
    else:
        kws = getattr(spell, "keywords", None)
        if kws is None:
            ann = getattr(spell, "annotations", None)
            if isinstance(ann, Mapping):
                kws = ann.get("keywords")
    if isinstance(kws, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower() == "devoid" for k in kws):
            return ()

    # 2. Explicit colors field / annotation
    has_explicit_colors = False
    raw_colors: Any = None
    if isinstance(spell, Mapping):
        if "colors" in spell and spell["colors"] is not None:
            has_explicit_colors = True
            raw_colors = spell["colors"]
    else:
        if hasattr(spell, "colors") and getattr(spell, "colors") is not None:
            has_explicit_colors = True
            raw_colors = getattr(spell, "colors")
        else:
            ann = getattr(spell, "annotations", None)
            if isinstance(ann, Mapping) and "colors" in ann and ann["colors"] is not None:
                has_explicit_colors = True
                raw_colors = ann["colors"]
    if has_explicit_colors:
        return _normalize_color_set(raw_colors)

    # 3. Direct mana_cost field / annotation
    mana_cost: str | None = None
    if isinstance(spell, Mapping):
        mc = spell.get("mana_cost")
        if isinstance(mc, str):
            mana_cost = mc
    else:
        mc = getattr(spell, "mana_cost", None)
        if isinstance(mc, str):
            mana_cost = mc
        else:
            ann = getattr(spell, "annotations", None)
            if isinstance(ann, Mapping) and isinstance(ann.get("mana_cost"), str):
                mana_cost = ann["mana_cost"]

    # 4. Card database fallback
    if card_db is not None and not mana_cost:
        name: str | None = None
        if isinstance(spell, Mapping):
            for k in ("printed_name", "name", "label"):
                v = spell.get(k)
                if isinstance(v, str) and v.strip():
                    name = v.strip()
                    break
        else:
            for attr in ("printed_name", "name", "label"):
                v = getattr(spell, attr, None)
                if isinstance(v, str) and v.strip():
                    name = v.strip()
                    break
        if name:
            try:
                rec = card_db.lookup(name)
            except Exception:
                rec = None
            if rec is not None:
                rec_kws = getattr(rec, "keywords", ()) or ()
                if any(str(k).strip().lower() == "devoid" for k in rec_kws):
                    return ()
                rec_colors = getattr(rec, "colors", None)
                if rec_colors is not None:
                    return _normalize_color_set(rec_colors)
                mana_cost = getattr(rec, "mana_cost", None)

    return _colors_from_mana_cost(mana_cost)


def spell_color_count_p2_b3_39(card_db: Any, spell: Any) -> int:
    return len(spell_colors_p2_b3_39(card_db, spell))


def is_multicolored_spell_p2_b3_39(card_db: Any, spell: Any) -> bool:
    return spell_color_count_p2_b3_39(card_db, spell) >= 2


def is_damageable_permanent_p2_b3_39(card_db: Any, card: CardInstance) -> bool:
    """Return True iff ``card`` is a creature, planeswalker, or battle (CR 115.4)."""
    tl = _effective_type_line(card_db, card)
    types, _subtypes, _supertypes = type_parts(tl)
    lower_types = {t.lower() for t in types}
    return bool(lower_types & {"creature", "planeswalker", "battle"})


def eligible_any_targets_p2_b3_39(host: Any) -> tuple[tuple[CardInstance, ...], tuple[str, ...]]:
    """Return ``(eligible_permanents, eligible_players)`` for 'any target' (CR 115.4)."""
    state = host.state
    card_db = getattr(host, "card_db", None)
    players = _active_seats(state)
    perms: list[CardInstance] = []
    for seat in players:
        player = state.players.get(seat)
        if player is None:
            continue
        for oid in player.zones.get("battlefield", ()):
            card = state.cards.get(oid)
            if card is None or getattr(card, "phased_out", False):
                continue
            if is_damageable_permanent_p2_b3_39(card_db, card):
                perms.append(card)
    return tuple(perms), players


# ---------------------------------------------------------------------------
# Archpriest of Iona helpers (CR 700.8 / 604.3 / 613.4a / 603.4)
# ---------------------------------------------------------------------------

def creature_party_roles_p2_b3_39(card_db: Any, card: CardInstance) -> tuple[str, ...]:
    """Return the party roles (subset of Cleric, Rogue, Warrior, Wizard) ``card`` can fill."""
    tl = _effective_type_line(card_db, card)
    types, subtypes, _supertypes = type_parts(tl)
    if "creature" not in {t.lower() for t in types}:
        return ()

    ann = card.annotations if isinstance(card.annotations, Mapping) else {}
    if ann.get("all_creature_types") or ann.get("changeling"):
        return PARTY_ROLES

    raw_kws = ann.get("keywords")
    if isinstance(raw_kws, (list, tuple, set, frozenset)):
        if any(str(k).strip().lower() == "changeling" for k in raw_kws):
            return PARTY_ROLES

    if card_db is not None:
        try:
            rec = card_db.lookup(card.printed_name)
        except Exception:
            rec = None
        if rec is not None:
            rec_kws = getattr(rec, "keywords", ()) or ()
            if any(str(k).strip().lower() == "changeling" for k in rec_kws):
                return PARTY_ROLES
            rec_text = _strip_reminder_text(getattr(rec, "oracle_text", "") or "")
            if any(line.strip().lower() == "changeling" for line in rec_text.splitlines()):
                return PARTY_ROLES

    lower_subtypes = {s.lower() for s in subtypes}
    return tuple(role for role in PARTY_ROLES if role.lower() in lower_subtypes)


def archpriest_party_size_p2_b3_39(state: Any, card_db: Any, controller: str) -> int:
    """Return the exact number of creatures in ``controller``'s party (0..4, CR 700.8).

    Uses exact maximum bipartite matching over the 4 party roles so a single
    creature with multiple party subtypes (or changeling) only fills one role.
    """
    player = state.players.get(controller)
    if player is None:
        return 0

    role_lists: list[tuple[str, ...]] = []
    for oid in player.zones.get("battlefield", ()):
        card = state.cards.get(oid)
        if card is None or card.controller != controller or getattr(card, "phased_out", False):
            continue
        roles = creature_party_roles_p2_b3_39(card_db, card)
        if roles:
            role_lists.append(roles)

    if not role_lists:
        return 0

    # Fast exact augmenting-path matching into the 4 roles
    match_role: dict[str, int] = {}

    def _augment(idx: int, seen: set[str]) -> bool:
        for role in role_lists[idx]:
            if role in seen:
                continue
            seen.add(role)
            if role not in match_role or _augment(match_role[role], seen):
                match_role[role] = idx
                return True
        return False

    matched = 0
    for i in range(len(role_lists)):
        if _augment(i, set()):
            matched += 1
            if matched == len(PARTY_ROLES):
                break
    return matched


def has_full_party_p2_b3_39(state: Any, card_db: Any, controller: str) -> bool:
    return archpriest_party_size_p2_b3_39(state, card_db, controller) >= len(PARTY_ROLES)


def sync_archpriest_of_iona_power(state: Any, card_db: Any, card: CardInstance) -> int:
    """Update Archpriest of Iona's CDA base power annotation to its controller's party size."""
    controller = card.controller or card.owner
    party_size = archpriest_party_size_p2_b3_39(state, card_db, controller)
    ann = dict(card.annotations) if isinstance(card.annotations, Mapping) else {}
    ann["base_power"] = party_size
    ann["power"] = str(party_size)
    ann.setdefault("base_toughness", 2)
    ann.setdefault("toughness", "2")
    card.annotations = ann
    return party_size


def eligible_archpriest_creatures_p2_b3_39(host: Any) -> tuple[CardInstance, ...]:
    """Return all creatures currently on the battlefield (not phased out)."""
    state = host.state
    card_db = getattr(host, "card_db", None)
    result: list[CardInstance] = []
    for seat in _active_seats(state):
        player = state.players.get(seat)
        if player is None:
            continue
        for oid in player.zones.get("battlefield", ()):
            card = state.cards.get(oid)
            if card is None or getattr(card, "phased_out", False):
                continue
            tl = _effective_type_line(card_db, card)
            types, _subtypes, _supertypes = type_parts(tl)
            if "creature" in {t.lower() for t in types}:
                result.append(card)
    return tuple(result)


def apply_archpriest_eot_buff(card: CardInstance, turn_sequence: int) -> dict[str, Any]:
    """Apply +1/+1 and flying until end of ``turn_sequence`` on ``card``."""
    ann = dict(card.annotations) if isinstance(card.annotations, Mapping) else {}
    raw_buffs = ann.get(ARCHPRIEST_BUFF_ANNOTATION)
    buffs = list(raw_buffs) if isinstance(raw_buffs, list) else []
    buff_entry = {
        "turn_sequence": int(turn_sequence),
        "power_delta": 1,
        "toughness_delta": 1,
        "keyword": "flying",
    }
    buffs.append(buff_entry)
    ann[ARCHPRIEST_BUFF_ANNOTATION] = buffs

    ann["temp_power_bonus"] = int(ann.get("temp_power_bonus", 0)) + 1
    ann["temp_toughness_bonus"] = int(ann.get("temp_toughness_bonus", 0)) + 1

    raw_kws = ann.get("keywords")
    kws = list(raw_kws) if isinstance(raw_kws, (list, tuple)) else []
    if not any(str(k).strip().lower() == "flying" for k in kws):
        kws.append("flying")
        buff_entry["granted_flying"] = True
    else:
        buff_entry["granted_flying"] = False
    ann["keywords"] = kws

    raw_temp_kws = ann.get("temp_keywords")
    temp_kws = list(raw_temp_kws) if isinstance(raw_temp_kws, (list, tuple)) else []
    temp_kws.append({"keyword": "flying", "turn_sequence": int(turn_sequence)})
    ann["temp_keywords"] = temp_kws

    card.annotations = ann
    return buff_entry


def clear_archpriest_of_iona_eot_buffs(state: Any, turn_sequence: int) -> int:
    """Expire Archpriest of Iona until-end-of-turn buffs created on ``turn_sequence``."""
    cleared = 0
    for card in state.cards.values():
        ann = card.annotations
        if not isinstance(ann, Mapping):
            continue
        raw_buffs = ann.get(ARCHPRIEST_BUFF_ANNOTATION)
        if not isinstance(raw_buffs, list) or not raw_buffs:
            continue
        keep: list[dict[str, Any]] = []
        expired: list[dict[str, Any]] = []
        for entry in raw_buffs:
            if isinstance(entry, Mapping) and int(entry.get("turn_sequence", -1)) == int(turn_sequence):
                expired.append(dict(entry))
            else:
                keep.append(entry)
        if not expired:
            continue
        updated = dict(ann)
        updated[ARCHPRIEST_BUFF_ANNOTATION] = keep
        updated["temp_power_bonus"] = max(0, int(updated.get("temp_power_bonus", 0)) - sum(int(e.get("power_delta", 0)) for e in expired))
        updated["temp_toughness_bonus"] = max(0, int(updated.get("temp_toughness_bonus", 0)) - sum(int(e.get("toughness_delta", 0)) for e in expired))

        if any(e.get("granted_flying") for e in expired):
            remaining_flying = any(
                isinstance(e, Mapping) and str(e.get("keyword", "")).lower() == "flying"
                for e in keep
            )
            if not remaining_flying:
                raw_kws = updated.get("keywords")
                if isinstance(raw_kws, list):
                    updated["keywords"] = [k for k in raw_kws if str(k).strip().lower() != "flying"]

        raw_temp_kws = updated.get("temp_keywords")
        if isinstance(raw_temp_kws, list):
            updated["temp_keywords"] = [
                tk for tk in raw_temp_kws
                if not (isinstance(tk, Mapping) and int(tk.get("turn_sequence", -1)) == int(turn_sequence) and str(tk.get("keyword", "")).lower() == "flying")
            ]

        card.annotations = updated
        cleared += len(expired)
    return cleared


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ManaCannonsDamageIntent:
    actor: str
    stack_ref: str
    damage_amount: int
    source_object_id: str | None = None
    source_ref: str | None = None
    spell_ref: str | None = None
    spell_name: str | None = None
    target_object_id: str | None = None
    target_ref: str | None = None
    target_player: str | None = None


@dataclass(frozen=True, slots=True)
class ArchpriestPartyPowerIntent:
    actor: str
    source_object_id: str | None = None
    source_ref: str | None = None


@dataclass(frozen=True, slots=True)
class ArchpriestCombatBuffIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None = None
    source_ref: str | None = None
    target_object_id: str | None = None
    target_ref: str | None = None


P2_B3_39_INTENT_TYPES: tuple[type, ...] = (
    ManaCannonsDamageIntent,
    ArchpriestPartyPowerIntent,
    ArchpriestCombatBuffIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b3_39_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_39_OPS:
        return None

    state = host.state
    card_db = getattr(host, "card_db", None)
    controller = str(raw_effect.get("player") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")

    source_object_id = raw_effect.get("source_object_id") or getattr(item, "source_object_id", None)
    source_ref = raw_effect.get("source_ref") or getattr(item, "source_ref", None)
    stack_ref = str(getattr(item, "ref", "") or getattr(item, "stack_id", "") or "")

    if op == MANA_CANNONS_TRIGGER_OP:
        damage_amount = raw_effect.get("damage_amount")
        spell_ref = raw_effect.get("spell_ref")
        spell_name = raw_effect.get("spell_name")
        if damage_amount is None:
            spell_obj = raw_effect.get("spell") or _find_card_by_ref(state, spell_ref)
            damage_amount = spell_color_count_p2_b3_39(card_db, spell_obj) if spell_obj is not None else 0
        damage_amount = int(damage_amount)

        perms, players = eligible_any_targets_p2_b3_39(host)
        return {
            "op": MANA_CANNONS_TRIGGER_OP,
            "p2_b3_39_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": stack_ref,
            "source_object_id": source_object_id,
            "source_ref": source_ref,
            "spell_ref": spell_ref,
            "spell_name": spell_name,
            "damage_amount": damage_amount,
            "target_object_id": raw_effect.get("target_object_id"),
            "target_ref": raw_effect.get("target_ref"),
            "target_player": raw_effect.get("target_player"),
            "eligible_refs": tuple(c.ref for c in perms),
            "eligible_object_ids": tuple(c.object_id for c in perms),
            "eligible_players": players,
        }

    if op == ARCHPRIEST_POWER_OP:
        return {
            "op": ARCHPRIEST_POWER_OP,
            "p2_b3_39_version": 1,
            "controller": controller,
            "player": controller,
            "source_object_id": source_object_id,
            "source_ref": source_ref,
        }

    if op == ARCHPRIEST_COMBAT_OP:
        creatures = eligible_archpriest_creatures_p2_b3_39(host)
        active_player = str(getattr(state, "active_player", "") or "")
        is_own_turn = active_player == controller
        party_size = archpriest_party_size_p2_b3_39(state, card_db, controller)
        full_party = party_size >= len(PARTY_ROLES)
        return {
            "op": ARCHPRIEST_COMBAT_OP,
            "p2_b3_39_version": 1,
            "controller": controller,
            "player": controller,
            "stack_ref": stack_ref,
            "source_object_id": source_object_id,
            "source_ref": source_ref,
            "is_own_turn": is_own_turn,
            "party_size": party_size,
            "has_full_party": full_party,
            "target_object_id": raw_effect.get("target_object_id"),
            "target_ref": raw_effect.get("target_ref"),
            "eligible_refs": tuple(c.ref for c in creatures),
            "eligible_object_ids": tuple(c.object_id for c in creatures),
        }

    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_mana_cannons_damage(sink: Any, intent: ManaCannonsDamageIntent) -> tuple[str, dict[str, Any]]:
    state = sink.state
    card_db = getattr(sink, "card_db", None)
    amount = max(0, int(intent.damage_amount))

    if amount <= 0:
        _emit_event(
            sink,
            intent.actor,
            "trigger.mana_cannons.no_damage",
            "Mana Cannons trigger resolved with 0 damage.",
            {
                "source": MANA_CANNONS_NAME,
                "stack_ref": intent.stack_ref,
                "damage_amount": 0,
                "reason": "zero_damage",
            },
        )
        return intent.actor, {"damage_dealt": 0, "target_kind": None, "reason": "zero_damage"}

    # Player target
    if intent.target_player:
        player = state.players.get(intent.target_player)
        if player is None or intent.target_player not in _active_seats(state):
            _emit_event(
                sink,
                intent.actor,
                "trigger.mana_cannons.no_damage",
                "Mana Cannons target player is no longer legal.",
                {
                    "source": MANA_CANNONS_NAME,
                    "stack_ref": intent.stack_ref,
                    "target_player": intent.target_player,
                    "reason": "illegal_target_player",
                },
            )
            return intent.actor, {"damage_dealt": 0, "target_kind": "player", "reason": "illegal_target_player"}
        prev_life = int(player.life)
        player.life = prev_life - amount
        _emit_event(
            sink,
            intent.actor,
            "damage.dealt",
            f"Mana Cannons dealt {amount} damage to {intent.target_player}.",
            {
                "source": MANA_CANNONS_NAME,
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "stack_ref": intent.stack_ref,
                "spell_ref": intent.spell_ref,
                "spell_name": intent.spell_name,
                "target_kind": "player",
                "target_player": intent.target_player,
                "damage_amount": amount,
                "previous_life": prev_life,
                "new_life": int(player.life),
            },
            changed_players=(intent.target_player,),
        )
        return intent.actor, {
            "damage_dealt": amount,
            "target_kind": "player",
            "target_player": intent.target_player,
            "new_life": int(player.life),
        }

    # Permanent target (creature, planeswalker, or battle)
    target = _find_card_by_object_id(state, intent.target_object_id) or _find_card_by_ref(state, intent.target_ref)
    if target is None or not _is_on_battlefield(state, target) or not is_damageable_permanent_p2_b3_39(card_db, target):
        _emit_event(
            sink,
            intent.actor,
            "trigger.mana_cannons.no_damage",
            "Mana Cannons target permanent is no longer legal.",
            {
                "source": MANA_CANNONS_NAME,
                "stack_ref": intent.stack_ref,
                "target_object_id": intent.target_object_id,
                "target_ref": intent.target_ref,
                "reason": "illegal_target_permanent",
            },
        )
        return intent.actor, {"damage_dealt": 0, "target_kind": "permanent", "reason": "illegal_target_permanent"}

    tl = _effective_type_line(card_db, target)
    types, _subtypes, _supertypes = type_parts(tl)
    lower_types = {t.lower() for t in types}

    details: dict[str, Any] = {
        "source": MANA_CANNONS_NAME,
        "source_object_id": intent.source_object_id,
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "spell_ref": intent.spell_ref,
        "spell_name": intent.spell_name,
        "target_object_id": target.object_id,
        "target_ref": target.ref,
        "damage_amount": amount,
    }
    if "creature" in lower_types:
        prev_dmg = int(getattr(target, "marked_damage", 0))
        target.marked_damage = prev_dmg + amount
        details["target_kind"] = "creature"
        details["previous_marked_damage"] = prev_dmg
        details["new_marked_damage"] = int(target.marked_damage)
    elif "planeswalker" in lower_types:
        prev_loyalty = int(target.counters.get("loyalty", 0))
        new_loyalty = max(0, prev_loyalty - amount)
        target.counters["loyalty"] = new_loyalty
        details["target_kind"] = "planeswalker"
        details["previous_loyalty"] = prev_loyalty
        details["new_loyalty"] = new_loyalty
    else:
        prev_defense = int(target.counters.get("defense", 0))
        new_defense = max(0, prev_defense - amount)
        target.counters["defense"] = new_defense
        details["target_kind"] = "battle"
        details["previous_defense"] = prev_defense
        details["new_defense"] = new_defense

    _emit_event(
        sink,
        intent.actor,
        "damage.dealt",
        f"Mana Cannons dealt {amount} damage to {target.printed_name}.",
        details,
        changed_objects=(target.object_id,),
    )
    return intent.actor, {"damage_dealt": amount, **details}


def _execute_archpriest_party_power(sink: Any, intent: ArchpriestPartyPowerIntent) -> tuple[str, dict[str, Any]]:
    state = sink.state
    card_db = getattr(sink, "card_db", None)
    source = _find_card_by_object_id(state, intent.source_object_id) or _find_card_by_ref(state, intent.source_ref)
    if source is None:
        return intent.actor, {"party_size": 0, "reason": "source_not_found"}
    party_size = sync_archpriest_of_iona_power(state, card_db, source)
    return intent.actor, {
        "party_size": party_size,
        "source_object_id": source.object_id,
        "source_ref": source.ref,
        "base_power": party_size,
        "base_toughness": 2,
    }


def _execute_archpriest_combat_buff(sink: Any, intent: ArchpriestCombatBuffIntent) -> tuple[str, dict[str, Any]]:
    state = sink.state
    card_db = getattr(sink, "card_db", None)
    turn_seq = int(getattr(state, "turn_sequence", 0))

    # Intervening-if recheck on resolution (CR 603.4)
    party_size = archpriest_party_size_p2_b3_39(state, card_db, intent.actor)
    if party_size < len(PARTY_ROLES):
        _emit_event(
            sink,
            intent.actor,
            "trigger.archpriest_of_iona.intervening_if_failed",
            "Archpriest of Iona combat trigger did nothing because controller no longer has a full party.",
            {
                "source": ARCHPRIEST_NAME,
                "source_object_id": intent.source_object_id,
                "source_ref": intent.source_ref,
                "stack_ref": intent.stack_ref,
                "party_size": party_size,
            },
        )
        return intent.actor, {"buffed": False, "party_size": party_size, "reason": "no_full_party"}

    target = _find_card_by_object_id(state, intent.target_object_id) or _find_card_by_ref(state, intent.target_ref)
    if target is None or not _is_on_battlefield(state, target):
        _emit_event(
            sink,
            intent.actor,
            "trigger.archpriest_of_iona.no_target",
            "Archpriest of Iona combat trigger target is no longer on the battlefield.",
            {
                "source": ARCHPRIEST_NAME,
                "stack_ref": intent.stack_ref,
                "target_object_id": intent.target_object_id,
                "target_ref": intent.target_ref,
                "reason": "illegal_target",
            },
        )
        return intent.actor, {"buffed": False, "party_size": party_size, "reason": "illegal_target"}

    tl = _effective_type_line(card_db, target)
    types, _subtypes, _supertypes = type_parts(tl)
    if "creature" not in {t.lower() for t in types}:
        _emit_event(
            sink,
            intent.actor,
            "trigger.archpriest_of_iona.no_target",
            "Archpriest of Iona combat trigger target is no longer a creature.",
            {
                "source": ARCHPRIEST_NAME,
                "stack_ref": intent.stack_ref,
                "target_object_id": target.object_id,
                "target_ref": target.ref,
                "reason": "target_not_creature",
            },
        )
        return intent.actor, {"buffed": False, "party_size": party_size, "reason": "target_not_creature"}

    buff_entry = apply_archpriest_eot_buff(target, turn_seq)
    _emit_event(
        sink,
        intent.actor,
        "continuous.eot_buff",
        f"{target.printed_name} got +1/+1 and gained flying until end of turn.",
        {
            "source": ARCHPRIEST_NAME,
            "source_object_id": intent.source_object_id,
            "source_ref": intent.source_ref,
            "stack_ref": intent.stack_ref,
            "target_object_id": target.object_id,
            "target_ref": target.ref,
            "party_size": party_size,
            "power_delta": 1,
            "toughness_delta": 1,
            "keyword": "flying",
            "turn_sequence": turn_seq,
        },
        changed_objects=(target.object_id,),
    )
    return intent.actor, {
        "buffed": True,
        "party_size": party_size,
        "target_object_id": target.object_id,
        "target_ref": target.ref,
        "buff": buff_entry,
    }


def execute_p2_b3_39_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, ManaCannonsDamageIntent):
        return _execute_mana_cannons_damage(sink, intent)
    if isinstance(intent, ArchpriestPartyPowerIntent):
        return _execute_archpriest_party_power(sink, intent)
    if isinstance(intent, ArchpriestCombatBuffIntent):
        return _execute_archpriest_combat_buff(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_39 intent: {type(intent).__name__}")


__all__ = [
    "ARCHPRIEST_BUFF_ANNOTATION",
    "ARCHPRIEST_COMBAT_CAPABILITY",
    "ARCHPRIEST_COMBAT_DEPS",
    "ARCHPRIEST_COMBAT_HANDLER_ID",
    "ARCHPRIEST_COMBAT_OP",
    "ARCHPRIEST_COMBAT_TEMPLATE_ID",
    "ARCHPRIEST_NAME",
    "ARCHPRIEST_ORACLE_ID",
    "ARCHPRIEST_POWER_CAPABILITY",
    "ARCHPRIEST_POWER_OP",
    "ARCHPRIEST_POWER_TEMPLATE_ID",
    "ArchpriestCombatBuffIntent",
    "ArchpriestPartyPowerIntent",
    "MANA_CANNONS_CAPABILITY",
    "MANA_CANNONS_DEPS",
    "MANA_CANNONS_NAME",
    "MANA_CANNONS_ORACLE_ID",
    "MANA_CANNONS_TARGET_HANDLER_ID",
    "MANA_CANNONS_TEMPLATE_ID",
    "MANA_CANNONS_TRIGGER_OP",
    "ManaCannonsDamageIntent",
    "P2_B3_39_CAPABILITIES",
    "P2_B3_39_INTENT_TYPES",
    "P2_B3_39_OPS",
    "P2_B3_39_ORACLE_IDS",
    "PARTY_ROLES",
    "apply_archpriest_eot_buff",
    "archpriest_party_size_p2_b3_39",
    "bind_p2_b3_39_effect",
    "clear_archpriest_of_iona_eot_buffs",
    "creature_party_roles_p2_b3_39",
    "eligible_any_targets_p2_b3_39",
    "eligible_archpriest_creatures_p2_b3_39",
    "execute_p2_b3_39_intent",
    "has_full_party_p2_b3_39",
    "is_damageable_permanent_p2_b3_39",
    "is_multicolored_spell_p2_b3_39",
    "spell_color_count_p2_b3_39",
    "spell_colors_p2_b3_39",
    "sync_archpriest_of_iona_power",
]
