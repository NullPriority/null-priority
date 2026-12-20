"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-140`` (``p2-b4-20``).

Cards covered:
1. Living Lore (``7c48c341-1d56-4210-9d86-181ebb206098``, DTK)
   - ``As this creature enters, exile an instant or sorcery card from your
     graveyard.``
   - ``Living Lore's power and toughness are each equal to the exiled card's
     mana value.``
   - ``Whenever this creature deals combat damage, you may sacrifice it. If you
     do, you may cast the exiled card without paying its mana cost.``

2. Muse Vortex (``0b65dc8d-a8bf-4fa1-a44e-6a3782d18c0f``, C21)
   - ``Exile the top X cards of your library. You may cast an instant or sorcery
     spell with mana value X or less from among them without paying its mana
     cost. Then put the exiled instant and sorcery cards that weren't cast this
     way into your hand and the rest on the bottom of your library in a random
     order.``
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

LIVING_LORE_ORACLE_ID = "7c48c341-1d56-4210-9d86-181ebb206098"
LIVING_LORE_NAME = "Living Lore"

LIVING_LORE_ETB_CAPABILITY = "replacement.living_lore.etb_exile_instant_or_sorcery"
LIVING_LORE_ETB_TEMPLATE_ID = "p2-b4-20-living-lore-etb-exile-v1"
LIVING_LORE_ETB_OP = "p2_b4_20_living_lore_etb_exile"
LIVING_LORE_ETB_HANDLER_ID = "choice.p2_b4_20.living_lore_etb_exile.v1"
LIVING_LORE_ETB_EVENT = "p2.b4_20.living_lore.etb_exiled"

LIVING_LORE_CDA_CAPABILITY = "static.cda.living_lore_pt_equal_exiled_mv"
LIVING_LORE_CDA_TEMPLATE_ID = "p2-b4-20-living-lore-cda-v1"
LIVING_LORE_CDA_OP = "p2_b4_20_living_lore_cda"
LIVING_LORE_CDA_HANDLER_ID = "choice.p2_b4_20.living_lore_cda.v1"
LIVING_LORE_CDA_EVENT = "p2.b4_20.living_lore.cda_evaluated"

LIVING_LORE_COMBAT_CAPABILITY = "trigger.living_lore.combat_damage_sac_cast_exiled"
LIVING_LORE_COMBAT_TEMPLATE_ID = "p2-b4-20-living-lore-combat-damage-v1"
LIVING_LORE_COMBAT_OP = "p2_b4_20_living_lore_combat_damage"
LIVING_LORE_COMBAT_HANDLER_ID = "choice.p2_b4_20.living_lore_combat_damage.v1"
LIVING_LORE_COMBAT_EVENT = "p2.b4_20.living_lore.combat_damage_resolved"

LIVING_LORE_STATS_KEY = "p2_b4_20_living_lore_exiled_links"

MUSE_VORTEX_ORACLE_ID = "0b65dc8d-a8bf-4fa1-a44e-6a3782d18c0f"
MUSE_VORTEX_NAME = "Muse Vortex"
MUSE_VORTEX_CAPABILITY = (
    "spell.muse_vortex.exile_x_cast_instant_sorcery_rest_hand_bottom"
)
MUSE_VORTEX_TEMPLATE_ID = "p2-b4-20-muse-vortex-v1"
MUSE_VORTEX_OP = "p2_b4_20_muse_vortex"
MUSE_VORTEX_HANDLER_ID = "choice.p2_b4_20.muse_vortex.v1"
MUSE_VORTEX_EVENT = "p2.b4_20.muse_vortex.resolved"

P2_B4_20_ORACLE_IDS: dict[str, str] = {
    LIVING_LORE_NAME: LIVING_LORE_ORACLE_ID,
    MUSE_VORTEX_NAME: MUSE_VORTEX_ORACLE_ID,
}

P2_B4_20_OPS: frozenset[str] = frozenset(
    {
        LIVING_LORE_ETB_OP,
        LIVING_LORE_CDA_OP,
        LIVING_LORE_COMBAT_OP,
        MUSE_VORTEX_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    return next(
        (card for card in state.cards.values() if card.ref == ref),
        None,
    )


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        state = _resolve_state(host_or_query)
        card_db = getattr(state, "card_db", None)
    if card_db is not None:
        lookup = getattr(card_db, "by_oracle_id", None)
        if callable(lookup) and getattr(card, "oracle_id", None):
            row = lookup(card.oracle_id)
            if isinstance(row, Mapping):
                tl = row.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
            elif row is not None:
                tl = getattr(row, "type_line", None)
                if isinstance(tl, str) and tl.strip():
                    return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _card_mana_value(host_or_query: Any, card: Any) -> int:
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping) and data.get("mana_value") is not None:
            return max(0, int(data["mana_value"]))
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        state = _resolve_state(host_or_query)
        card_db = getattr(state, "card_db", None)
    if card_db is not None:
        lookup = getattr(card_db, "by_oracle_id", None)
        if callable(lookup) and getattr(card, "oracle_id", None):
            row = lookup(card.oracle_id)
            if isinstance(row, Mapping) and row.get("mana_value") is not None:
                return max(0, int(row["mana_value"]))
            elif row is not None:
                mv = getattr(row, "mana_value", None)
                if mv is not None:
                    return max(0, int(mv))
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("mana_value") is not None:
        return max(0, int(ann["mana_value"]))
    mv = getattr(card, "mana_value", None)
    if mv is not None:
        return max(0, int(mv))
    return 0


def _is_instant_or_sorcery(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "instant" in types or "sorcery" in types


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, details)


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    annotations = getattr(state, "annotations", None)
    if not isinstance(annotations, list):
        annotations = list(annotations or ())
        state.annotations = annotations
    return annotations


def _player_stats(state: Any, seat: str) -> dict[str, Any]:
    player_state = state.players.get(seat)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {seat}")
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, dict):
        stats = dict(stats or {})
        player_state.stats = stats
    return stats


def _turn_seed(state: Any) -> Any:
    config = getattr(state, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    return getattr(state, "seed", 0)


def _deterministic_shuffle_key(seed: Any, salt: str, value: str) -> str:
    payload = f"{seed}:{salt}:{value}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _deterministic_shuffle(items: list[str], *, seed: Any, salt: str) -> list[str]:
    if len(items) <= 1:
        return list(items)
    rng_seed = int(_deterministic_shuffle_key(seed, salt, "order")[:16], 16)
    rng = random.Random(rng_seed)
    out = list(items)
    rng.shuffle(out)
    return out


# ---------------------------------------------------------------------------
# Living Lore query helpers (CR 400.7 rider on PlayerState.stats)
# ---------------------------------------------------------------------------

def living_lore_graveyard_candidates(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return sorted refs of instant or sorcery cards in ``actor``'s graveyard."""
    state = _resolve_state(host_or_query)
    player_state = state.players.get(actor)
    if player_state is None:
        return ()
    refs: list[str] = []
    for oid in player_state.zones.get("graveyard", ()):
        card = state.cards.get(oid)
        if card is not None and _is_instant_or_sorcery(host_or_query, card):
            refs.append(card.ref)
    return tuple(sorted(refs))


def living_lore_exiled_links(
    state_or_host: Any,
    actor: str,
) -> tuple[dict[str, Any], ...]:
    """Return all recorded Living Lore exiled-card links for ``actor``."""
    state = _resolve_state(state_or_host)
    player_state = state.players.get(actor)
    if player_state is None:
        return ()
    stats = getattr(player_state, "stats", None)
    if not isinstance(stats, Mapping):
        return ()
    entries = stats.get(LIVING_LORE_STATS_KEY, ())
    if not isinstance(entries, (list, tuple)):
        return ()
    return tuple(dict(entry) for entry in entries if isinstance(entry, Mapping))


def living_lore_link_for_source(
    state_or_host: Any,
    actor: str,
    source_ref: str,
) -> dict[str, Any] | None:
    """Return the active Living Lore exiled-card link for ``source_ref``, if any."""
    entries = living_lore_exiled_links(state_or_host, actor)
    for entry in reversed(entries):
        if entry.get("source_ref") == source_ref and entry.get("active", True):
            return entry
    return None


def living_lore_cda_pt(
    state_or_host: Any,
    actor: str,
    source_ref: str,
) -> tuple[int, int]:
    """Return ``(power, toughness)`` for Living Lore's CDA (CR 604.3 / Layer 7a).

    If there is no exiled card linked to ``source_ref``, or the exiled card is
    no longer in exile, returns ``(0, 0)``.
    """
    state = _resolve_state(state_or_host)
    link = living_lore_link_for_source(state, actor, source_ref)
    if link is None:
        return (0, 0)
    exiled_oid = link.get("exiled_object_id")
    exiled_ref = link.get("exiled_card_ref")
    exiled_card = (
        state.cards.get(exiled_oid)
        if isinstance(exiled_oid, str)
        else None
    )
    if exiled_card is None and isinstance(exiled_ref, str):
        exiled_card = _card_by_ref(state, exiled_ref)
    if exiled_card is None or exiled_card.zone != "exile":
        return (0, 0)
    mv = _card_mana_value(state_or_host, exiled_card)
    if mv == 0 and isinstance(link.get("mana_value"), int):
        mv = max(0, int(link["mana_value"]))
    return (mv, mv)


def top_x_library_cards(
    host_or_query: Any,
    player: str,
    x_value: int,
) -> tuple[Any, ...]:
    """Return up to ``x_value`` cards from the top of ``player``'s library, top-first."""
    if x_value <= 0:
        return ()
    state = _resolve_state(host_or_query)
    player_state = state.players.get(player)
    if player_state is None:
        return ()
    library = tuple(player_state.zones.get("library", ()))
    if not library:
        return ()
    top_oids = list(reversed(library[-x_value:]))
    return tuple(card for oid in top_oids if (card := state.cards.get(oid)) is not None)


def muse_vortex_castable_refs(
    host_or_query: Any,
    card_refs: tuple[str, ...],
    x_value: int,
) -> tuple[str, ...]:
    """Return refs from ``card_refs`` that are instant/sorcery with MV <= ``x_value``."""
    out: list[str] = []
    for ref in card_refs:
        card = _card_by_ref(host_or_query, ref)
        if card is None:
            continue
        if not _is_instant_or_sorcery(host_or_query, card):
            continue
        if _card_mana_value(host_or_query, card) <= x_value:
            out.append(ref)
    return tuple(out)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LivingLoreEtbExileIntent:
    """As Living Lore enters, exile an instant or sorcery card from your graveyard."""

    actor: str
    source_ref: str
    exiled_card_ref: str | None

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("LivingLoreEtbExileIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError(
                "LivingLoreEtbExileIntent requires a valid source_ref"
            )
        if self.exiled_card_ref is not None and (
            type(self.exiled_card_ref) is not str or not self.exiled_card_ref
        ):
            raise SemanticNodeError(
                "LivingLoreEtbExileIntent exiled_card_ref must be str or None"
            )


@dataclass(frozen=True, slots=True)
class LivingLoreCdaIntent:
    """Evaluate Living Lore's CDA (power and toughness equal to exiled card's MV)."""

    actor: str
    source_ref: str

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("LivingLoreCdaIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("LivingLoreCdaIntent requires a valid source_ref")


@dataclass(frozen=True, slots=True)
class LivingLoreCombatDamageIntent:
    """When Living Lore deals combat damage, optionally sacrifice it and cast exiled card."""

    actor: str
    source_ref: str
    sacrifice: bool
    cast_exiled: bool

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError(
                "LivingLoreCombatDamageIntent requires a valid actor"
            )
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError(
                "LivingLoreCombatDamageIntent requires a valid source_ref"
            )
        if type(self.sacrifice) is not bool:
            raise SemanticNodeError(
                "LivingLoreCombatDamageIntent sacrifice must be a bool"
            )
        if type(self.cast_exiled) is not bool:
            raise SemanticNodeError(
                "LivingLoreCombatDamageIntent cast_exiled must be a bool"
            )


@dataclass(frozen=True, slots=True)
class MuseVortexIntent:
    """Exile top X cards; optionally cast instant/sorcery with MV <= X free;
    put uncast instants/sorceries into hand and the rest on bottom randomly."""

    actor: str
    source_ref: str
    x_value: int
    exiled_refs: tuple[str, ...]
    cast_ref: str | None

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("MuseVortexIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("MuseVortexIntent requires a valid source_ref")
        if type(self.x_value) is not int or self.x_value < 0:
            raise SemanticNodeError("MuseVortexIntent x_value must be an int >= 0")
        if not isinstance(self.exiled_refs, tuple) or not all(
            type(r) is str and r for r in self.exiled_refs
        ):
            raise SemanticNodeError(
                "MuseVortexIntent exiled_refs must be tuple[str, ...]"
            )
        if self.cast_ref is not None and (
            type(self.cast_ref) is not str or not self.cast_ref
        ):
            raise SemanticNodeError("MuseVortexIntent cast_ref must be str or None")


P2_B4_20_INTENT_TYPES: tuple[type, ...] = (
    LivingLoreEtbExileIntent,
    LivingLoreCdaIntent,
    LivingLoreCombatDamageIntent,
    MuseVortexIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_20_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_20_OPS:
        return None
    if raw_effect.get("p2_b4_20_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_20_version for {op}")

    actor = str(item.controller)
    source_ref = ""
    card_oid = getattr(item, "card_object_id", None)
    if card_oid:
        source_card = host.state.cards.get(card_oid)
        if source_card is not None:
            source_ref = source_card.ref
    if not source_ref:
        source_ref = str(
            getattr(item, "source_ref", None) or getattr(item, "ref", "") or ""
        )

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    if op == MUSE_VORTEX_OP and "x_value" not in bound:
        item_ctx = getattr(item, "context", None)
        if isinstance(item_ctx, Mapping):
            x_val = item_ctx.get("x_value", item_ctx.get("x"))
            if isinstance(x_val, int) and x_val >= 0:
                bound["x_value"] = x_val
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_living_lore_etb_exile(
    sink: Any,
    intent: LivingLoreEtbExileIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    if intent.exiled_card_ref is None:
        details = {
            "outcome": "no_card_exiled",
            "source_ref": intent.source_ref,
            "exiled_card_ref": None,
            "mana_value": 0,
        }
        _log_event(
            sink,
            intent.actor,
            LIVING_LORE_ETB_EVENT,
            f"{LIVING_LORE_NAME}: entered with no instant or sorcery exiled",
            details,
        )
        return intent.actor, details

    target = _card_by_ref(sink, intent.exiled_card_ref)
    if target is None or target.zone != "graveyard" or target.owner != intent.actor:
        details = {
            "outcome": "skipped",
            "reason": "card_not_in_graveyard",
            "source_ref": intent.source_ref,
            "exiled_card_ref": intent.exiled_card_ref,
        }
        _log_event(
            sink,
            intent.actor,
            LIVING_LORE_ETB_EVENT,
            f"{LIVING_LORE_NAME}: skipped ETB exile (card not in graveyard)",
            details,
        )
        return intent.actor, details

    if not _is_instant_or_sorcery(sink, target):
        details = {
            "outcome": "skipped",
            "reason": "not_instant_or_sorcery",
            "source_ref": intent.source_ref,
            "exiled_card_ref": intent.exiled_card_ref,
        }
        _log_event(
            sink,
            intent.actor,
            LIVING_LORE_ETB_EVENT,
            f"{LIVING_LORE_NAME}: skipped ETB exile (not instant or sorcery)",
            details,
        )
        return intent.actor, details

    mv = _card_mana_value(sink, target)
    original_oid = target.object_id
    original_ref = target.ref
    card_name = target.printed_name

    from ..zone_transitions import ZoneTransitionOwner

    moved = ZoneTransitionOwner(sink).move_card(
        target.object_id,
        "exile",
        controller=target.owner,
        exiling_controller=intent.actor,
        reason=LIVING_LORE_NAME,
    )
    exiled_card = (
        moved
        if moved is not None and hasattr(moved, "object_id")
        else (state.cards.get(original_oid) or _card_by_ref(sink, original_ref))
    )
    exiled_oid = getattr(exiled_card, "object_id", original_oid)
    exiled_ref = getattr(exiled_card, "ref", original_ref)

    link_entry: dict[str, Any] = {
        "kind": LIVING_LORE_STATS_KEY,
        "source_ref": intent.source_ref,
        "actor": intent.actor,
        "exiled_object_id": exiled_oid,
        "exiled_card_ref": exiled_ref,
        "card_name": card_name,
        "mana_value": mv,
        "active": True,
    }
    stats = _player_stats(state, intent.actor)
    existing = list(stats.get(LIVING_LORE_STATS_KEY, ()))
    existing.append(link_entry)
    stats[LIVING_LORE_STATS_KEY] = existing
    _ensure_annotations_list(state).append(dict(link_entry))

    source_card = _card_by_ref(sink, intent.source_ref)
    if source_card is not None and isinstance(
        getattr(source_card, "annotations", None), dict
    ):
        source_card.annotations["living_lore_exiled_object_id"] = exiled_oid
        source_card.annotations["living_lore_exiled_card_ref"] = exiled_ref
        source_card.annotations["living_lore_exiled_mv"] = mv

    details = {
        "outcome": "exiled",
        "source_ref": intent.source_ref,
        "exiled_object_id": exiled_oid,
        "exiled_card_ref": exiled_ref,
        "card_name": card_name,
        "mana_value": mv,
    }
    _log_event(
        sink,
        intent.actor,
        LIVING_LORE_ETB_EVENT,
        f"{LIVING_LORE_NAME}: exiled {card_name} (MV {mv}) from graveyard",
        details,
    )
    return intent.actor, details


def _execute_living_lore_cda(
    sink: Any,
    intent: LivingLoreCdaIntent,
) -> tuple[str, dict[str, Any]]:
    power, toughness = living_lore_cda_pt(sink, intent.actor, intent.source_ref)
    details = {
        "outcome": "evaluated",
        "source_ref": intent.source_ref,
        "power": power,
        "toughness": toughness,
    }
    _log_event(
        sink,
        intent.actor,
        LIVING_LORE_CDA_EVENT,
        f"{LIVING_LORE_NAME}: CDA evaluated to {power}/{toughness}",
        details,
    )
    return intent.actor, details


def _move_exiled_card_to_stack(state: Any, card: Any, actor: str) -> None:
    """Move a card from exile onto the stack when cast without paying its mana cost."""
    oid = card.object_id
    for pstate in state.players.values():
        exile = pstate.zones.get("exile")
        if isinstance(exile, list) and oid in exile:
            exile.remove(oid)
    card.zone = "stack"
    card.controller = actor


def _execute_living_lore_combat_damage(
    sink: Any,
    intent: LivingLoreCombatDamageIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    if not intent.sacrifice:
        details = {
            "outcome": "declined_sacrifice",
            "source_ref": intent.source_ref,
            "sacrificed": False,
            "cast_exiled": False,
        }
        _log_event(
            sink,
            intent.actor,
            LIVING_LORE_COMBAT_EVENT,
            f"{LIVING_LORE_NAME}: controller declined to sacrifice",
            details,
        )
        return intent.actor, details

    source_card = _card_by_ref(sink, intent.source_ref)
    if source_card is None or source_card.zone != "battlefield":
        details = {
            "outcome": "source_not_on_battlefield",
            "source_ref": intent.source_ref,
            "sacrificed": False,
            "cast_exiled": False,
        }
        _log_event(
            sink,
            intent.actor,
            LIVING_LORE_COMBAT_EVENT,
            f"{LIVING_LORE_NAME}: cannot sacrifice (not on battlefield)",
            details,
        )
        return intent.actor, details

    # Capture exiled link before CR 400.7 zone change from sacrificing Living Lore.
    link = living_lore_link_for_source(state, intent.actor, intent.source_ref)

    from ..zone_transitions import ZoneTransitionOwner

    ZoneTransitionOwner(sink).move_card(
        source_card.object_id,
        "graveyard",
        controller=source_card.owner,
        reason=f"{LIVING_LORE_NAME} combat damage sacrifice",
    )

    cast_stack_id: str | None = None
    cast_card_ref: str | None = None
    cast_card_name: str | None = None
    if intent.cast_exiled and link is not None:
        exiled_oid = link.get("exiled_object_id")
        exiled_ref = link.get("exiled_card_ref")
        exiled_card = (
            state.cards.get(exiled_oid) if isinstance(exiled_oid, str) else None
        )
        if exiled_card is None and isinstance(exiled_ref, str):
            exiled_card = _card_by_ref(sink, exiled_ref)
        if exiled_card is not None and exiled_card.zone == "exile":
            cast_card_ref = exiled_card.ref
            cast_card_name = exiled_card.printed_name
            link_oid = exiled_card.object_id
            _move_exiled_card_to_stack(state, exiled_card, intent.actor)
            cast_stack_id = f"stack:{intent.source_ref}:{cast_card_ref}"
            from ..model import StackItem

            stack = getattr(state, "stack", None)
            if isinstance(stack, list):
                stack.append(
                    StackItem(
                        ref=cast_card_ref,
                        stack_id=cast_stack_id,
                        label=cast_card_name,
                        kind="spell",
                        controller=intent.actor,
                        source_object_id=link_oid,
                        card_object_id=link_oid,
                        context={
                            "without_paying_mana_cost": True,
                            "cast_from_zone": "exile",
                            "source_ref": intent.source_ref,
                            "effects": [],
                        },
                    )
                )
            # Mark link inactive once cast from exile.
            stats = _player_stats(state, intent.actor)
            for entry in stats.get(LIVING_LORE_STATS_KEY, ()):
                if (
                    isinstance(entry, dict)
                    and entry.get("source_ref") == intent.source_ref
                    and entry.get("exiled_card_ref") == exiled_ref
                ):
                    entry["active"] = False

    details = {
        "outcome": "sacrificed_and_cast" if cast_card_ref else "sacrificed_no_cast",
        "source_ref": intent.source_ref,
        "sacrificed": True,
        "cast_exiled": cast_card_ref is not None,
        "cast_card_ref": cast_card_ref,
        "cast_card_name": cast_card_name,
        "cast_stack_id": cast_stack_id,
    }
    _log_event(
        sink,
        intent.actor,
        LIVING_LORE_COMBAT_EVENT,
        f"{LIVING_LORE_NAME}: sacrificed"
        + (
            f" and cast {cast_card_name} without paying its mana cost"
            if cast_card_name
            else ""
        ),
        details,
    )
    return intent.actor, details


def _execute_muse_vortex(
    sink: Any,
    intent: MuseVortexIntent,
) -> tuple[str, dict[str, Any]]:
    state = sink.state
    player_state = state.players.get(intent.actor)
    if player_state is None:
        raise SemanticNodeError(f"Unknown player seat: {intent.actor}")

    if intent.x_value <= 0 or not intent.exiled_refs:
        details = {
            "outcome": "resolved_empty",
            "source_ref": intent.source_ref,
            "x_value": intent.x_value,
            "exiled_refs": [],
            "cast_ref": None,
            "hand_refs": [],
            "bottom_refs": [],
        }
        _log_event(
            sink,
            intent.actor,
            MUSE_VORTEX_EVENT,
            f"{MUSE_VORTEX_NAME}: resolved with X={intent.x_value} (no cards exiled)",
            details,
        )
        return intent.actor, details

    from ..zone_transitions import ZoneTransitionOwner

    zto = ZoneTransitionOwner(sink)
    exiled_oid_by_ref: dict[str, str] = {}
    for ref in intent.exiled_refs:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if card.zone == "library":
            moved = zto.move_card(
                card.object_id,
                "exile",
                controller=card.owner,
                exiling_controller=intent.actor,
                reason=MUSE_VORTEX_NAME,
            )
            moved_card = (
                moved if moved is not None and hasattr(moved, "object_id") else card
            )
            exiled_oid_by_ref[ref] = moved_card.object_id
        elif card.zone == "exile":
            exiled_oid_by_ref[ref] = card.object_id

    cast_ref: str | None = None
    cast_name: str | None = None
    if intent.cast_ref is not None and intent.cast_ref in exiled_oid_by_ref:
        candidate = state.cards.get(exiled_oid_by_ref[intent.cast_ref])
        if (
            candidate is not None
            and candidate.zone == "exile"
            and _is_instant_or_sorcery(sink, candidate)
            and _card_mana_value(sink, candidate) <= intent.x_value
        ):
            cast_ref = intent.cast_ref
            cast_name = candidate.printed_name
            cast_oid = candidate.object_id
            _move_exiled_card_to_stack(state, candidate, intent.actor)
            from ..model import StackItem

            stack = getattr(state, "stack", None)
            if isinstance(stack, list):
                stack.append(
                    StackItem(
                        ref=cast_ref,
                        stack_id=f"stack:{intent.source_ref}:{cast_ref}",
                        label=cast_name,
                        kind="spell",
                        controller=intent.actor,
                        source_object_id=cast_oid,
                        card_object_id=cast_oid,
                        context={
                            "without_paying_mana_cost": True,
                            "cast_from_zone": "exile",
                            "source_ref": intent.source_ref,
                            "effects": [],
                        },
                    )
                )

    hand_refs: list[str] = []
    bottom_pool_refs: list[str] = []
    for ref in intent.exiled_refs:
        if ref == cast_ref:
            continue
        oid = exiled_oid_by_ref.get(ref)
        if not oid:
            continue
        card = state.cards.get(oid)
        if card is None or card.zone != "exile":
            continue
        if _is_instant_or_sorcery(sink, card):
            zto.move_card(
                oid,
                "hand",
                controller=intent.actor,
                reason=f"{MUSE_VORTEX_NAME} to hand",
            )
            hand_refs.append(ref)
        else:
            bottom_pool_refs.append(ref)

    shuffled_bottom_refs = _deterministic_shuffle(
        bottom_pool_refs,
        seed=_turn_seed(state),
        salt=f"p2_b4_20:muse_vortex:{intent.source_ref}:x{intent.x_value}",
    )
    bottom_oids: list[str] = []
    for ref in shuffled_bottom_refs:
        oid = exiled_oid_by_ref.get(ref)
        if not oid:
            continue
        card = state.cards.get(oid)
        if card is None or card.zone != "exile":
            continue
        zto.move_card(
            oid,
            "library",
            controller=intent.actor,
            reason=f"{MUSE_VORTEX_NAME} bottom of library",
        )
        bottom_oids.append(oid)

    # Ensure bottom_oids are actually placed at index 0 (bottom of library).
    if bottom_oids:
        lib = list(player_state.zones.get("library", ()))
        bottom_set = set(bottom_oids)
        remaining = [oid for oid in lib if oid not in bottom_set]
        player_state.zones["library"] = list(bottom_oids) + remaining

    details = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "x_value": intent.x_value,
        "exiled_refs": list(intent.exiled_refs),
        "cast_ref": cast_ref,
        "cast_name": cast_name,
        "hand_refs": hand_refs,
        "bottom_refs": shuffled_bottom_refs,
    }
    _log_event(
        sink,
        intent.actor,
        MUSE_VORTEX_EVENT,
        f"{MUSE_VORTEX_NAME}: X={intent.x_value}, exiled={len(intent.exiled_refs)}, "
        f"cast={cast_name or 'none'}, hand={len(hand_refs)}, bottom={len(shuffled_bottom_refs)}",
        details,
    )
    return intent.actor, details


def execute_p2_b4_20_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, LivingLoreEtbExileIntent):
        return _execute_living_lore_etb_exile(sink, intent)
    if isinstance(intent, LivingLoreCdaIntent):
        return _execute_living_lore_cda(sink, intent)
    if isinstance(intent, LivingLoreCombatDamageIntent):
        return _execute_living_lore_combat_damage(sink, intent)
    if isinstance(intent, MuseVortexIntent):
        return _execute_muse_vortex(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_20 intent: {type(intent).__name__}")
