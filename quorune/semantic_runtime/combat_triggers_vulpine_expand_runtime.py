"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-84`` (``p2-b3-24``).

Cards covered:
1. Vulpine Harvester (``cc5e3a21-4911-49f8-8e3c-ab23812c4004``, MOC)
   - Node 0: ``Whenever one or more Phyrexians you control attack, return
     target artifact card from your graveyard to the battlefield if its mana
     value is less than or equal to their total power.``
   - Batch attack trigger preserves the compiler's ``event_condition``
     (``qualified_attack_match_count`` with ``subtypes_all: ["phyrexian"]``).
   - Mana value vs total power is checked on resolution (not intervening-if):
     uses current power for attacking Phyrexians still on the battlefield, and
     last known power from the attack declaration snapshot for any that left.
2. Expand the Sphere (``0fac3187-9b86-4854-854b-a4c203526a64``, ONE)
   - Node 0: ``Look at the top six cards of your library. Put up to two land
     cards from among them onto the battlefield tapped and the rest on the
     bottom of your library in a random order. If you put fewer than two lands
     onto the battlefield this way, proliferate a number of times equal to the
     difference.``
   - Remaining cards from the top six are placed on the bottom of the library
     in a random order using the game state's RNG (when present).
   - Proliferation chains ``2 - lands_put`` sequential choices backed by the
     engine's native ``ProliferateIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .zone_move_intent import ZoneMoveIntent

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

VULPINE_HARVESTER_ORACLE_ID = "cc5e3a21-4911-49f8-8e3c-ab23812c4004"
VULPINE_HARVESTER_NAME = "Vulpine Harvester"
VULPINE_HARVESTER_CAPABILITY = (
    "trigger.vulpine_harvester.phyrexians_attack_reanimate_artifact"
)
VULPINE_HARVESTER_TEMPLATE_ID = "p2-b3-24-vulpine-harvester-attack-reanimate-v1"
VULPINE_HARVESTER_OP = "p2_b3_24_vulpine_harvester_reanimate"
VULPINE_HARVESTER_HANDLER_ID = "choice.p2_b3_24.vulpine_harvester_reanimate.v1"

EXPAND_THE_SPHERE_ORACLE_ID = "0fac3187-9b86-4854-854b-a4c203526a64"
EXPAND_THE_SPHERE_NAME = "Expand the Sphere"
EXPAND_THE_SPHERE_CAPABILITY = (
    "spell.expand_the_sphere.look_six_two_lands_or_proliferate"
)
EXPAND_THE_SPHERE_TEMPLATE_ID = "p2-b3-24-expand-the-sphere-v1"
EXPAND_THE_SPHERE_OP = "p2_b3_24_expand_the_sphere"
EXPAND_THE_SPHERE_HANDLER_ID = "choice.p2_b3_24.expand_the_sphere.v1"
EXPAND_THE_SPHERE_PROLIFERATE_OP = "p2_b3_24_expand_the_sphere_proliferate"
EXPAND_THE_SPHERE_PROLIFERATE_HANDLER_ID = (
    "choice.p2_b3_24.expand_the_sphere_proliferate.v1"
)
EXPAND_THE_SPHERE_LOOK_COUNT = 6
EXPAND_THE_SPHERE_MAX_LANDS = 2

P2_B3_24_ORACLE_IDS: dict[str, str] = {
    VULPINE_HARVESTER_NAME: VULPINE_HARVESTER_ORACLE_ID,
    EXPAND_THE_SPHERE_NAME: EXPAND_THE_SPHERE_ORACLE_ID,
}

P2_B3_24_OPS: frozenset[str] = frozenset(
    {
        VULPINE_HARVESTER_OP,
        EXPAND_THE_SPHERE_OP,
        EXPAND_THE_SPHERE_PROLIFERATE_OP,
    }
)


# ---------------------------------------------------------------------------
# Card characteristic helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def _record_for(card_or_row: Any, card_db: Any = None) -> Any | None:
    if card_db is None or card_or_row is None:
        return None
    oracle_id = getattr(card_or_row, "oracle_id", None)
    if oracle_id and hasattr(card_db, "by_oracle_id"):
        try:
            rec = card_db.by_oracle_id(oracle_id)
            if rec is not None:
                return rec
        except (KeyError, LookupError, TypeError, ValueError):
            pass
    name = getattr(card_or_row, "printed_name", None) or getattr(
        card_or_row, "name", None
    )
    if name and hasattr(card_db, "lookup"):
        try:
            return card_db.lookup(name)
        except (KeyError, LookupError, TypeError, ValueError):
            pass
    return None


def _type_line_of(card_or_row: Any, card_db: Any = None) -> str:
    tl = getattr(card_or_row, "type_line", None)
    if tl:
        return str(tl)
    rec = _record_for(card_or_row, card_db)
    if rec is not None:
        return str(getattr(rec, "type_line", "") or "")
    return ""


def _parsed_type_sets(
    card_or_row: Any,
    card_db: Any = None,
) -> tuple[set[str], set[str], set[str]]:
    types = {str(t).casefold() for t in (getattr(card_or_row, "types", None) or ())}
    subtypes = {
        str(s).casefold() for s in (getattr(card_or_row, "subtypes", None) or ())
    }
    supertypes = {
        str(s).casefold() for s in (getattr(card_or_row, "supertypes", None) or ())
    }
    if not types and not subtypes:
        tl = _type_line_of(card_or_row, card_db)
        if tl:
            p_types, p_subtypes, p_supertypes = type_parts(tl)
            types = {t.casefold() for t in p_types}
            subtypes = {s.casefold() for s in p_subtypes}
            supertypes = {s.casefold() for s in p_supertypes}
    return types, subtypes, supertypes


def is_phyrexian_creature(card_or_row: Any, card_db: Any = None) -> bool:
    """Return True iff ``card_or_row`` has both Creature and Phyrexian types."""
    if card_or_row is None:
        return False
    types, subtypes, _ = _parsed_type_sets(card_or_row, card_db)
    return "creature" in types and "phyrexian" in subtypes


def is_artifact_card(card_or_row: Any, card_db: Any = None) -> bool:
    """Return True iff ``card_or_row`` is a non-token artifact card."""
    if card_or_row is None or getattr(card_or_row, "token", False):
        return False
    if getattr(card_or_row, "is_token", False):
        return False
    types, _, _ = _parsed_type_sets(card_or_row, card_db)
    return "artifact" in types


def is_land_card(card_or_row: Any, card_db: Any = None) -> bool:
    """Return True iff ``card_or_row`` is a land card."""
    if card_or_row is None:
        return False
    types, _, _ = _parsed_type_sets(card_or_row, card_db)
    return "land" in types


def card_mana_value(card_or_row: Any, card_db: Any = None) -> float:
    """Return the mana value of ``card_or_row`` (defaults to 0.0 if unknown)."""
    if card_or_row is None:
        return 0.0
    mv = getattr(card_or_row, "mana_value", None)
    if mv is not None:
        return float(mv)
    rec = _record_for(card_or_row, card_db)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            raw = getattr(rec, attr, None)
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return float(raw)
    return 0.0


def _parse_int_power(raw: Any) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if isinstance(raw, float):
        return int(raw)
    text = str(raw).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def card_effective_power(state: Any, card: Any, card_db: Any = None) -> int:
    """Compute a creature permanent's effective power."""
    if card is None:
        return 0
    for attr in ("effective_power", "current_power"):
        val = _parse_int_power(getattr(card, attr, None))
        if val is not None:
            return val
    base = _parse_int_power(getattr(card, "power", None))
    if base is None:
        rec = _record_for(card, card_db)
        if rec is not None:
            base = _parse_int_power(getattr(rec, "power", None))
    if base is None:
        base = 0
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        base += int(counters.get("+1/+1", 0))
        base -= int(counters.get("-1/-1", 0))
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        temp = _parse_int_power(annotations.get("power_mod"))
        if temp is not None:
            base += temp
    del state
    return base


def phyrexian_attackers_total_power(
    state: Any,
    attacker_snapshots: tuple[tuple[str, str, int], ...],
    card_db: Any = None,
) -> int:
    """Sum power of attacking Phyrexians (live power if still on battlefield,
    last known power snapshot if they left before resolution)."""
    total = 0
    cards = getattr(state, "cards", {}) or {}
    for object_id, logical_id, snapshot_power in attacker_snapshots:
        card = cards.get(object_id)
        if (
            card is not None
            and getattr(card, "zone", None) == "battlefield"
            and not getattr(card, "phased_out", False)
            and getattr(card, "logical_object_id", None) == logical_id
        ):
            types, _, _ = _parsed_type_sets(card, card_db)
            if "creature" in types:
                total += card_effective_power(state, card, card_db)
            # If it's no longer a creature on the battlefield, it contributes 0.
        else:
            total += int(snapshot_power)
    return total


def _attacking_phyrexian_snapshots(
    host: Any,
    actor: str,
    item: Any,
) -> tuple[tuple[str, str, int], ...]:
    """Snapshot all attacking Phyrexians controlled by ``actor`` for this attack."""
    state = getattr(host, "state", None)
    if state is None:
        return ()
    card_db = getattr(host, "card_db", None)
    cards = getattr(state, "cards", {}) or {}
    ctx = getattr(item, "context", None) or {}
    snapshots: list[tuple[str, str, int]] = []
    seen_ids: set[str] = set()

    def _consider_card(card: Any) -> None:
        if card is None:
            return
        oid = getattr(card, "object_id", None)
        if not oid or oid in seen_ids:
            return
        if getattr(card, "controller", None) != actor:
            return
        if getattr(card, "zone", None) != "battlefield" or getattr(
            card, "phased_out", False
        ):
            return
        if not is_phyrexian_creature(card, card_db):
            return
        seen_ids.add(oid)
        snapshots.append(
            (
                str(oid),
                str(getattr(card, "logical_object_id", "")),
                card_effective_power(state, card, card_db),
            )
        )

    # 1. Prefer sealed event payload / attack batch rows if provided on context.
    event_rows = (
        ctx.get("attack_batch_rows")
        or ctx.get("declared_attackers")
        or ()
    )
    for row in event_rows:
        if isinstance(row, Mapping):
            ref = row.get("reference") or row.get("ref")
            oid = row.get("object_id")
            if oid and oid in cards:
                _consider_card(cards[oid])
            elif ref:
                _consider_card(_card_by_ref(host, str(ref)))
        elif isinstance(row, str):
            if row in cards:
                _consider_card(cards[row])
            else:
                _consider_card(_card_by_ref(host, row))

    # 2. Check current combat attackers when no explicit batch rows were supplied.
    if not snapshots:
        combat = getattr(state, "combat", None)
        attackers = getattr(combat, "attackers", None) or ()
        if isinstance(attackers, Mapping):
            attacker_keys = list(attackers.keys())
        else:
            attacker_keys = list(attackers)
        for key in attacker_keys:
            if isinstance(key, str) and key in cards:
                _consider_card(cards[key])
            elif isinstance(key, str):
                _consider_card(_card_by_ref(host, key))

    return tuple(snapshots)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VulpineHarvesterReanimateIntent:
    actor: str
    target_ref: str
    expected_target_logical_id: str
    attacker_snapshots: tuple[tuple[str, str, int], ...]
    reason: str

    def __post_init__(self) -> None:
        for label, value in (
            ("actor", self.actor),
            ("target_ref", self.target_ref),
            ("expected_target_logical_id", self.expected_target_logical_id),
            ("reason", self.reason),
        ):
            if type(value) is not str or not value:
                raise SemanticNodeError(
                    f"Vulpine Harvester intent requires nonempty {label}"
                )
        if not isinstance(self.attacker_snapshots, tuple):
            raise SemanticNodeError(
                "Vulpine Harvester intent requires tuple attacker_snapshots"
            )


@dataclass(frozen=True, slots=True)
class ExpandTheSphereIntent:
    actor: str
    looked_refs: tuple[str, ...]
    selected_land_refs: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        for label, value in (("actor", self.actor), ("reason", self.reason)):
            if type(value) is not str or not value:
                raise SemanticNodeError(
                    f"Expand the Sphere intent requires nonempty {label}"
                )
        if len(self.selected_land_refs) > EXPAND_THE_SPHERE_MAX_LANDS:
            raise SemanticNodeError(
                "Expand the Sphere allows putting at most two land cards onto the battlefield"
            )
        if len(set(self.selected_land_refs)) != len(self.selected_land_refs):
            raise SemanticNodeError(
                "Expand the Sphere selected land refs must be distinct"
            )
        if not set(self.selected_land_refs).issubset(set(self.looked_refs)):
            raise SemanticNodeError(
                "Expand the Sphere selected land refs must be among looked cards"
            )


P2_B3_24_INTENT_TYPES: tuple[type, ...] = (
    VulpineHarvesterReanimateIntent,
    ExpandTheSphereIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_24_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, VulpineHarvesterReanimateIntent):
        return intent.actor, _execute_vulpine_harvester(sink, intent)
    if isinstance(intent, ExpandTheSphereIntent):
        return intent.actor, _execute_expand_the_sphere(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-24 intent: {intent!r}")


def _execute_vulpine_harvester(
    sink: Any,
    intent: VulpineHarvesterReanimateIntent,
) -> dict[str, Any]:
    card_db = getattr(sink, "card_db", None)
    card = _card_by_ref(sink, intent.target_ref)
    if (
        card is None
        or getattr(card, "zone", None) != "graveyard"
        or getattr(card, "owner", None) != intent.actor
        or getattr(card, "logical_object_id", None) != intent.expected_target_logical_id
        or not is_artifact_card(card, card_db)
    ):
        return {"returned": False, "reason": "target_unavailable"}

    total_power = phyrexian_attackers_total_power(
        sink.state,
        intent.attacker_snapshots,
        card_db,
    )
    mv = card_mana_value(card, card_db)
    if mv > total_power:
        return {
            "returned": False,
            "reason": "mana_value_exceeds_total_power",
            "total_power": total_power,
            "mana_value": mv,
        }

    object_id = card.object_id
    sink.move_object_intent(
        ZoneMoveIntent(
            actor=intent.actor,
            object_ref=card.ref,
            expected_zones=("graveyard",),
            destination="battlefield",
            reason=intent.reason,
            owned_only=True,
            optional_if_missing=True,
            expected_zone_change_counter=card.zone_change_counter,
        )
    )
    moved = sink.state.cards.get(object_id)
    if moved is None or getattr(moved, "zone", None) != "battlefield":
        return {
            "returned": False,
            "reason": "entry_prevented",
            "total_power": total_power,
            "mana_value": mv,
        }
    if moved.controller != intent.actor:
        sink.change_control(moved.object_id, intent.actor, reason=intent.reason)

    return {
        "returned": True,
        "object_id": moved.object_id,
        "target_ref": moved.ref,
        "total_power": total_power,
        "mana_value": mv,
    }


def _execute_expand_the_sphere(
    sink: Any,
    intent: ExpandTheSphereIntent,
) -> dict[str, Any]:
    card_db = getattr(sink, "card_db", None)
    lands_put_refs: list[str] = []
    selected_set = set(intent.selected_land_refs)

    for ref in intent.selected_land_refs:
        card = _card_by_ref(sink, ref)
        if (
            card is None
            or getattr(card, "zone", None) != "library"
            or getattr(card, "owner", None) != intent.actor
            or not is_land_card(card, card_db)
        ):
            continue
        object_id = card.object_id
        sink.move_object_intent(
            ZoneMoveIntent(
                actor=intent.actor,
                object_ref=card.ref,
                expected_zones=("library",),
                destination="battlefield",
                reason=intent.reason,
                owned_only=True,
                optional_if_missing=True,
                expected_zone_change_counter=card.zone_change_counter,
            )
        )
        moved = sink.state.cards.get(object_id)
        if moved is not None and getattr(moved, "zone", None) == "battlefield":
            moved.tapped = True
            if moved.controller != intent.actor:
                sink.change_control(moved.object_id, intent.actor, reason=intent.reason)
            lands_put_refs.append(moved.ref)

    # Put the rest of the looked cards on the bottom of the library in random order.
    rest_ids: list[str] = []
    for ref in intent.looked_refs:
        if ref in selected_set:
            continue
        card = _card_by_ref(sink, ref)
        if (
            card is not None
            and getattr(card, "zone", None) == "library"
            and getattr(card, "owner", None) == intent.actor
        ):
            rest_ids.append(card.object_id)

    if rest_ids:
        rng = getattr(sink.state, "rng", None)
        if rng is not None and hasattr(rng, "shuffle"):
            rng.shuffle(rest_ids)
        else:
            seed = getattr(sink.state, "seed", 0)
            random.Random(f"{seed}:p2_b3_24:{intent.actor}:{','.join(rest_ids)}").shuffle(
                rest_ids
            )

        player = sink.state.players.get(intent.actor)
        lib = (
            player.zones.get("library")
            if player is not None and isinstance(getattr(player, "zones", None), Mapping)
            else getattr(player, "library", None)
        )
        if isinstance(lib, list):
            rest_set = set(rest_ids)
            remaining_top = [oid for oid in lib if oid not in rest_set]
            # In Null Priority, library[-1] is the top card and library[0] is the bottom card.
            lib[:] = rest_ids + remaining_top

    proliferate_count = max(0, EXPAND_THE_SPHERE_MAX_LANDS - len(lands_put_refs))
    annotations = getattr(sink.state, "annotations", None)
    if isinstance(annotations, list):
        annotations.append(
            {
                "kind": "p2_b3_24_expand_proliferate_remaining",
                "actor": intent.actor,
                "remaining": proliferate_count,
            }
        )
    elif isinstance(annotations, dict):
        pending = annotations.get("p2_b3_24_expand_proliferate_remaining")
        if not isinstance(pending, dict):
            pending = {}
            annotations["p2_b3_24_expand_proliferate_remaining"] = pending
        pending[intent.actor] = proliferate_count
    return {
        "lands_put_refs": tuple(lands_put_refs),
        "lands_put_count": len(lands_put_refs),
        "bottomed_count": len(rest_ids),
        "proliferate_count": proliferate_count,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_24_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == VULPINE_HARVESTER_OP:
        targets = list(getattr(item, "targets", ()) or ())
        target_ref = str(targets[0]) if targets else ""
        target_card = _card_by_ref(host, target_ref) if target_ref else None
        actor = item.controller
        snapshots = _attacking_phyrexian_snapshots(host, actor, item)
        return {
            **dict(raw_effect),
            "_actor": actor,
            "_target_ref": target_ref,
            "_target_logical_id": (
                target_card.logical_object_id if target_card is not None else ""
            ),
            "_attacker_snapshots": [list(s) for s in snapshots],
            "_source_object_id": getattr(item, "source_object_id", None),
        }
    if op == EXPAND_THE_SPHERE_OP:
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_source_object_id": getattr(item, "source_object_id", None),
        }
    if op == EXPAND_THE_SPHERE_PROLIFERATE_OP:
        out = dict(raw_effect)
        actor = out.get("_actor") or item.controller
        out["_actor"] = actor
        if "_remaining" not in out:
            remaining = 0
            annotations = getattr(getattr(host, "state", None), "annotations", None)
            if isinstance(annotations, list):
                for idx in range(len(annotations) - 1, -1, -1):
                    entry = annotations[idx]
                    if (
                        isinstance(entry, Mapping)
                        and entry.get("kind") == "p2_b3_24_expand_proliferate_remaining"
                        and entry.get("actor") == actor
                    ):
                        remaining = int(entry.get("remaining", 0))
                        del annotations[idx]
                        break
            elif isinstance(annotations, dict):
                pending = annotations.get("p2_b3_24_expand_proliferate_remaining")
                if isinstance(pending, dict) and actor in pending:
                    remaining = int(pending.pop(actor, 0))
            out["_remaining"] = remaining
        return out
    return None


__all__ = [
    "EXPAND_THE_SPHERE_CAPABILITY",
    "EXPAND_THE_SPHERE_HANDLER_ID",
    "EXPAND_THE_SPHERE_LOOK_COUNT",
    "EXPAND_THE_SPHERE_MAX_LANDS",
    "EXPAND_THE_SPHERE_NAME",
    "EXPAND_THE_SPHERE_OP",
    "EXPAND_THE_SPHERE_ORACLE_ID",
    "EXPAND_THE_SPHERE_PROLIFERATE_HANDLER_ID",
    "EXPAND_THE_SPHERE_PROLIFERATE_OP",
    "EXPAND_THE_SPHERE_TEMPLATE_ID",
    "ExpandTheSphereIntent",
    "P2_B3_24_INTENT_TYPES",
    "P2_B3_24_OPS",
    "P2_B3_24_ORACLE_IDS",
    "VULPINE_HARVESTER_CAPABILITY",
    "VULPINE_HARVESTER_HANDLER_ID",
    "VULPINE_HARVESTER_NAME",
    "VULPINE_HARVESTER_OP",
    "VULPINE_HARVESTER_ORACLE_ID",
    "VULPINE_HARVESTER_TEMPLATE_ID",
    "VulpineHarvesterReanimateIntent",
    "bind_p2_b3_24_effect",
    "card_effective_power",
    "card_mana_value",
    "execute_p2_b3_24_intent",
    "is_artifact_card",
    "is_land_card",
    "is_phyrexian_creature",
    "phyrexian_attackers_total_power",
]
