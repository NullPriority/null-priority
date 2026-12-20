"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-139`` (``p2-b4-19``).

Cards covered:
1. Wild Endeavor (``2c4ee0df-e720-475b-aa04-e6394f3d708f``, AFC)
   - ``Roll two d4 and choose one result. Create a number of 3/3 green Beast
     creature tokens equal to that result. Then search your library for a
     number of basic land cards equal to the other result, put them onto the
     battlefield tapped, then shuffle.``

2. Geometric Nexus (``935bcf49-ec8b-4ad6-b12d-77dc7cccf1d4``, C21)
   - ``Whenever a player casts an instant or sorcery spell, put a number of
     charge counters on this artifact equal to that spell's mana value.``
   - ``{6}, {T}, Remove all charge counters from this artifact: Create a 0/0
     green and blue Fractal creature token. Put X +1/+1 counters on it, where
     X is the number of charge counters removed this way.``
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.die_roll_occurrence import plan_fixed_die_roll
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

WILD_ENDEAVOR_ORACLE_ID = "2c4ee0df-e720-475b-aa04-e6394f3d708f"
WILD_ENDEAVOR_NAME = "Wild Endeavor"
WILD_ENDEAVOR_CAPABILITY = "spell.wild_endeavor.roll_two_d4_beasts_and_basic_lands"
WILD_ENDEAVOR_TEMPLATE_ID = "p2-b4-19-wild-endeavor-v1"
WILD_ENDEAVOR_OP = "p2_b4_19_wild_endeavor"
WILD_ENDEAVOR_HANDLER_ID = "choice.p2_b4_19.wild_endeavor.v1"
WILD_ENDEAVOR_EVENT = "p2.b4_19.wild_endeavor.resolved"
WILD_ENDEAVOR_DIE_ROLLED_EVENT = "p2.b4_19.wild_endeavor.die_rolled"
WILD_ENDEAVOR_DIE_ROLL_ANNOTATION = "p2_b4_19_die_roll"

BEAST_TOKEN_NAME = "Beast"
BEAST_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature — Beast",
    "colors": ["G"],
    "power": 3,
    "toughness": 3,
    "oracle_text": "",
    "keywords": [],
}

GEOMETRIC_NEXUS_ORACLE_ID = "935bcf49-ec8b-4ad6-b12d-77dc7cccf1d4"
GEOMETRIC_NEXUS_NAME = "Geometric Nexus"

GEOMETRIC_NEXUS_CHARGE_CAPABILITY = (
    "trigger.geometric_nexus.cast_instant_sorcery_charge_counters"
)
GEOMETRIC_NEXUS_CHARGE_TEMPLATE_ID = "p2-b4-19-geometric-nexus-charge-trigger-v1"
GEOMETRIC_NEXUS_CHARGE_OP = "p2_b4_19_geometric_nexus_charge_trigger"
GEOMETRIC_NEXUS_CHARGE_HANDLER_ID = "choice.p2_b4_19.geometric_nexus_charge.v1"
GEOMETRIC_NEXUS_CHARGE_EVENT = "p2.b4_19.geometric_nexus.charge_counters_added"

GEOMETRIC_NEXUS_FRACTAL_CAPABILITY = (
    "activation.geometric_nexus.remove_all_charge_create_fractal"
)
GEOMETRIC_NEXUS_FRACTAL_TEMPLATE_ID = "p2-b4-19-geometric-nexus-fractal-activation-v1"
GEOMETRIC_NEXUS_FRACTAL_OP = "p2_b4_19_geometric_nexus_fractal"
GEOMETRIC_NEXUS_FRACTAL_HANDLER_ID = "choice.p2_b4_19.geometric_nexus_fractal.v1"
GEOMETRIC_NEXUS_FRACTAL_EVENT = "p2.b4_19.geometric_nexus.fractal_created"

FRACTAL_TOKEN_NAME = "Fractal"
FRACTAL_TOKEN_CHARACTERISTICS: dict[str, Any] = {
    "type_line": "Token Creature — Fractal",
    "colors": ["G", "U"],
    "power": 0,
    "toughness": 0,
    "oracle_text": "",
    "keywords": [],
}

P2_B4_19_ORACLE_IDS: dict[str, str] = {
    WILD_ENDEAVOR_NAME: WILD_ENDEAVOR_ORACLE_ID,
    GEOMETRIC_NEXUS_NAME: GEOMETRIC_NEXUS_ORACLE_ID,
}

P2_B4_19_OPS: frozenset[str] = frozenset(
    {
        WILD_ENDEAVOR_OP,
        GEOMETRIC_NEXUS_CHARGE_OP,
        GEOMETRIC_NEXUS_FRACTAL_OP,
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
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    db = getattr(host_or_query, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_basic_land(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, supertypes = type_parts(tl)
    return "basic" in supertypes and "land" in types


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


def _turn_seed(state: Any) -> Any:
    config = getattr(state, "config", None)
    if config is not None and getattr(config, "seed", None) is not None:
        return config.seed
    return getattr(state, "seed", 0)


def _current_turn_sequence(state: Any) -> int:
    return int(getattr(state, "turn_sequence", 0))


def _ensure_counters_dict(card: Any) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        counters = dict(counters or {})
        card.counters = counters
    return counters


def roll_wild_endeavor_two_d4(
    host_or_query: Any,
    *,
    seat: str,
    source_ref: str,
    ordinal: int = 1,
) -> tuple[int, int]:
    """Return two deterministic d4 rolls using ``plan_fixed_die_roll``."""
    state = _resolve_state(host_or_query)
    turn_seq = _current_turn_sequence(state)
    instruction_key = f"p2_b4_19:wild_endeavor:{source_ref}:t{turn_seq}:r{ordinal}"
    occurrence = plan_fixed_die_roll(
        4,
        seed=_turn_seed(state),
        instruction_key=instruction_key,
        seat=seat,
        rolls=2,
    )
    results = occurrence.results
    return (int(results[0]), int(results[1]))


def legal_basic_land_library_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of basic land cards in ``controller``'s library."""
    state = _resolve_state(host_or_query)
    player = state.players.get(controller)
    if player is None:
        return ()
    lib_ids = set(player.zones.get("library", ()))
    refs: list[str] = []
    for oid in lib_ids:
        card = state.cards.get(oid)
        if card is None or getattr(card, "zone", None) != "library":
            continue
        if getattr(card, "owner", None) != controller:
            continue
        if _is_basic_land(host_or_query, card):
            refs.append(card.ref)
    refs.sort()
    return tuple(refs)


def _shuffle_library(sink: Any, player_id: str, reason: str) -> bool:
    shuffle = getattr(sink, "shuffle_library", None)
    if callable(shuffle):
        shuffle(player_id, reason=reason)
        return True
    state = _resolve_state(sink)
    player = state.players.get(player_id)
    if player is None:
        return False
    lib = list(player.zones.get("library", ()))
    if len(lib) <= 1:
        return True
    rng = getattr(sink, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        seed = _turn_seed(state)
        random.Random(f"{seed}:{player_id}:{reason}:{len(lib)}").shuffle(lib)
    player.zones["library"] = lib
    return True


def _spell_mana_value(host_or_query: Any, spell_card: Any, raw_mv: Any = None) -> int:
    if isinstance(raw_mv, int) and not isinstance(raw_mv, bool) and raw_mv >= 0:
        return raw_mv
    if spell_card is None:
        return 0
    mv = getattr(spell_card, "mana_value", None)
    if isinstance(mv, (int, float)) and not isinstance(mv, bool) and mv >= 0:
        return int(mv)
    eff = getattr(host_or_query, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(spell_card)
            if isinstance(data, Mapping):
                dmv = data.get("mana_value")
                if isinstance(dmv, (int, float)) and not isinstance(dmv, bool) and dmv >= 0:
                    return int(dmv)
        except Exception:
            pass
    db = getattr(host_or_query, "db", None)
    if db is not None and getattr(spell_card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(spell_card.oracle_id)
            if rec is not None and getattr(rec, "mana_value", None) is not None:
                return max(0, int(rec.mana_value))
        except Exception:
            pass
    return 0


def remove_all_charge_counters_for_cost(sink: Any, source_ref: str) -> int:
    """Pay Geometric Nexus's 'Remove all charge counters from this artifact' cost.

    Removes all ``charge`` counters from the source permanent and returns the
    number removed (X).
    """
    source = _card_by_ref(sink, source_ref)
    if source is None:
        return 0
    counters = _ensure_counters_dict(source)
    removed = max(0, int(counters.get("charge", 0)))
    if "charge" in counters:
        counters["charge"] = 0
    return removed


def activate_geometric_nexus_cost(
    sink: Any,
    actor: str,
    source_ref: str,
) -> dict[str, Any]:
    """Tap Geometric Nexus and remove all charge counters from it as a cost.

    Returns a summary dict containing ``removed_charge_counters`` (X).
    Mana payment of ``{6}`` is performed by the caller/activation layer or
    checked before invoking this helper.
    """
    source = _card_by_ref(sink, source_ref)
    if source is None or source.zone != "battlefield":
        raise SemanticNodeError("Geometric Nexus must be on the battlefield to activate")
    if source.controller != actor:
        raise SemanticNodeError("Only Geometric Nexus's controller may activate it")
    if getattr(source, "tapped", False):
        raise SemanticNodeError("Geometric Nexus is already tapped")
    source.tapped = True
    removed = remove_all_charge_counters_for_cost(sink, source_ref)
    return {
        "source_ref": source_ref,
        "actor": actor,
        "tapped": True,
        "removed_charge_counters": removed,
    }


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WildEndeavorIntent:
    """Roll two d4, create Beast tokens equal to the chosen result, then search
    for up to the other result basic lands tapped and shuffle."""

    actor: str
    source_ref: str
    die_results: tuple[int, int]
    chosen_index: int
    selected_land_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("WildEndeavorIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("WildEndeavorIntent requires a valid source_ref")
        if (
            not isinstance(self.die_results, tuple)
            or len(self.die_results) != 2
            or any(type(v) is not int or not (1 <= v <= 4) for v in self.die_results)
        ):
            raise SemanticNodeError("WildEndeavorIntent die_results must be two ints in 1..4")
        if type(self.chosen_index) is not int or self.chosen_index not in (0, 1):
            raise SemanticNodeError("WildEndeavorIntent chosen_index must be 0 or 1")
        if not isinstance(self.selected_land_refs, tuple) or not all(
            type(r) is str and r for r in self.selected_land_refs
        ):
            raise SemanticNodeError(
                "WildEndeavorIntent selected_land_refs must be tuple[str, ...]"
            )
        other_result = self.die_results[1 - self.chosen_index]
        if len(self.selected_land_refs) > other_result:
            raise SemanticNodeError(
                f"WildEndeavorIntent cannot select {len(self.selected_land_refs)} lands "
                f"when the other result is {other_result}"
            )
        if len(set(self.selected_land_refs)) != len(self.selected_land_refs):
            raise SemanticNodeError(
                "WildEndeavorIntent selected_land_refs must be unique"
            )

    @property
    def beast_count(self) -> int:
        return self.die_results[self.chosen_index]

    @property
    def land_count_limit(self) -> int:
        return self.die_results[1 - self.chosen_index]


@dataclass(frozen=True, slots=True)
class GeometricNexusChargeTriggerIntent:
    """Put charge counters on Geometric Nexus equal to the cast spell's mana value."""

    actor: str
    source_ref: str
    mana_value: int
    spell_ref: str = ""

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError(
                "GeometricNexusChargeTriggerIntent requires a valid actor"
            )
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError(
                "GeometricNexusChargeTriggerIntent requires a valid source_ref"
            )
        if type(self.mana_value) is not int or self.mana_value < 0:
            raise SemanticNodeError(
                "GeometricNexusChargeTriggerIntent mana_value must be an int >= 0"
            )
        if type(self.spell_ref) is not str:
            raise SemanticNodeError(
                "GeometricNexusChargeTriggerIntent spell_ref must be a str"
            )


@dataclass(frozen=True, slots=True)
class GeometricNexusFractalIntent:
    """Create a 0/0 green and blue Fractal creature token and put X +1/+1 counters on it."""

    actor: str
    source_ref: str
    removed_charge_counters: int

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError(
                "GeometricNexusFractalIntent requires a valid actor"
            )
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError(
                "GeometricNexusFractalIntent requires a valid source_ref"
            )
        if (
            type(self.removed_charge_counters) is not int
            or self.removed_charge_counters < 0
        ):
            raise SemanticNodeError(
                "GeometricNexusFractalIntent removed_charge_counters must be an int >= 0"
            )


P2_B4_19_INTENT_TYPES = (
    WildEndeavorIntent,
    GeometricNexusChargeTriggerIntent,
    GeometricNexusFractalIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_19_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind stack item context into a ``p2_b4_19`` effect dict."""
    op = raw_effect.get("op")
    if op not in P2_B4_19_OPS:
        return None
    actor = str(getattr(item, "controller", "") or raw_effect.get("_actor") or "")
    source_ref = str(
        raw_effect.get("_source_ref")
        or (item.context.get("source_ref") if isinstance(getattr(item, "context", None), Mapping) else "")
        or ""
    )
    if not source_ref:
        src_fn = getattr(host, "_stack_source_ref", None)
        if callable(src_fn):
            source_ref = str(src_fn(item) or "")
    if not source_ref:
        src_oid = getattr(item, "source_object_id", None)
        if src_oid:
            src_card = host.state.cards.get(src_oid)
            if src_card is not None:
                source_ref = str(src_card.ref)

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}

    if op == WILD_ENDEAVOR_OP:
        die_results = raw_effect.get("_die_results") or ctx.get("die_results")
        if isinstance(die_results, (list, tuple)) and len(die_results) == 2:
            bound["_die_results"] = [int(die_results[0]), int(die_results[1])]
        return bound

    if op == GEOMETRIC_NEXUS_CHARGE_OP:
        spell_ref = str(
            raw_effect.get("_spell_ref")
            or ctx.get("spell_ref")
            or ctx.get("event_card_ref")
            or ""
        )
        spell_card = _card_by_ref(host, spell_ref) if spell_ref else None
        raw_mv = raw_effect.get("_mana_value")
        if raw_mv is None:
            raw_mv = ctx.get("mana_value")
        if raw_mv is None:
            raw_mv = ctx.get("spell_mana_value")
        mv = _spell_mana_value(host, spell_card, raw_mv)
        bound["_spell_ref"] = spell_ref
        bound["_mana_value"] = mv
        return bound

    if op == GEOMETRIC_NEXUS_FRACTAL_OP:
        removed = raw_effect.get("_removed_charge_counters")
        if removed is None:
            removed = ctx.get("removed_charge_counters")
        if removed is None:
            removed = ctx.get("x_value", 0)
        bound["_removed_charge_counters"] = max(0, int(removed or 0))
        return bound

    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_wild_endeavor(
    sink: Any,
    intent: WildEndeavorIntent,
) -> tuple[str, dict[str, Any]]:
    from ..token_creation import create_tokens

    state = sink.state
    actor = intent.actor
    if actor not in state.players:
        raise SemanticNodeError(f"Unknown actor seat: {actor}")

    r0, r1 = intent.die_results
    beast_count = intent.beast_count
    land_limit = intent.land_count_limit
    turn_seq = _current_turn_sequence(state)

    # Record die roll annotations and emit die_rolled events for each d4.
    annotations = _ensure_annotations_list(state)
    for idx, val in enumerate((r0, r1), start=1):
        is_highest = val == 4
        annotations.append(
            {
                "kind": WILD_ENDEAVOR_DIE_ROLL_ANNOTATION,
                "source_ref": intent.source_ref,
                "player": actor,
                "sides": 4,
                "die_index": idx,
                "natural_result": val,
                "is_highest_natural": is_highest,
                "turn_sequence": turn_seq,
            }
        )
        _log_event(
            sink,
            actor,
            WILD_ENDEAVOR_DIE_ROLLED_EVENT,
            f"{actor} rolled a {val} on a d4 ({idx}/2) for {WILD_ENDEAVOR_NAME}.",
            {
                "source_ref": intent.source_ref,
                "player": actor,
                "sides": 4,
                "die_index": idx,
                "natural_result": val,
                "is_highest_natural": is_highest,
            },
        )

    # Step 1: Create Beast creature tokens equal to the chosen result.
    created_refs = tuple(
        create_tokens(
            sink,
            actor,
            name=BEAST_TOKEN_NAME,
            quantity=beast_count,
            tapped=False,
            characteristics=dict(BEAST_TOKEN_CHARACTERISTICS),
            reason=WILD_ENDEAVOR_NAME,
        )
    ) if beast_count > 0 else ()

    # Step 2: Search library for up to `land_limit` basic land cards, put them
    # onto the battlefield tapped, then shuffle.
    legal_set = set(legal_basic_land_library_refs(sink, actor))
    moved_refs: list[str] = []
    for land_ref in intent.selected_land_refs[:land_limit]:
        if land_ref not in legal_set:
            continue
        card = _card_by_ref(sink, land_ref)
        if card is None or card.zone != "library":
            continue
        sink.move_card(
            card.object_id,
            "battlefield",
            controller=actor,
            tapped=True,
            reason=WILD_ENDEAVOR_NAME,
        )
        moved_card = state.cards.get(card.object_id)
        if moved_card is not None and moved_card.zone == "battlefield":
            moved_card.tapped = True
            moved_refs.append(str(moved_card.ref))

    shuffled = _shuffle_library(sink, actor, reason=WILD_ENDEAVOR_NAME)

    details = {
        "source_ref": intent.source_ref,
        "player": actor,
        "die_results": list(intent.die_results),
        "chosen_index": intent.chosen_index,
        "beast_count": beast_count,
        "created_token_refs": list(created_refs),
        "land_limit": land_limit,
        "moved_land_refs": moved_refs,
        "shuffled": shuffled,
    }
    _log_event(
        sink,
        actor,
        WILD_ENDEAVOR_EVENT,
        f"{WILD_ENDEAVOR_NAME}: created {len(created_refs)} 3/3 Beast token(s) "
        f"and put {len(moved_refs)} basic land(s) onto the battlefield tapped.",
        details,
    )
    return actor, details


def _execute_geometric_nexus_charge(
    sink: Any,
    intent: GeometricNexusChargeTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    source = _card_by_ref(sink, intent.source_ref)
    if source is None or source.zone != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "spell_ref": intent.spell_ref,
            "counters_added": 0,
            "total_charge_counters": 0,
            "reason": "source_left_battlefield",
        }
        return intent.actor, details

    counters = _ensure_counters_dict(source)
    before = max(0, int(counters.get("charge", 0)))
    added = max(0, int(intent.mana_value))
    if added > 0:
        counters["charge"] = before + added
    after = max(0, int(counters.get("charge", 0)))

    details = {
        "source_ref": intent.source_ref,
        "spell_ref": intent.spell_ref,
        "mana_value": added,
        "counters_added": added,
        "charge_before": before,
        "total_charge_counters": after,
    }
    _log_event(
        sink,
        intent.actor,
        GEOMETRIC_NEXUS_CHARGE_EVENT,
        f"{GEOMETRIC_NEXUS_NAME}: put {added} charge counter(s) on "
        f"{intent.source_ref} (total {after}).",
        details,
    )
    return intent.actor, details


def _execute_geometric_nexus_fractal(
    sink: Any,
    intent: GeometricNexusFractalIntent,
) -> tuple[str, dict[str, Any]]:
    from ..token_creation import create_tokens

    state = sink.state
    actor = intent.actor
    if actor not in state.players:
        raise SemanticNodeError(f"Unknown actor seat: {actor}")

    removed = max(0, int(intent.removed_charge_counters))
    created_refs = tuple(
        create_tokens(
            sink,
            actor,
            name=FRACTAL_TOKEN_NAME,
            quantity=1,
            tapped=False,
            characteristics=dict(FRACTAL_TOKEN_CHARACTERISTICS),
            reason=GEOMETRIC_NEXUS_NAME,
        )
    )
    token_ref = created_refs[0] if created_refs else ""
    plus_counters = 0
    if token_ref and removed > 0:
        token_card = _card_by_ref(sink, token_ref)
        if token_card is not None:
            counters = _ensure_counters_dict(token_card)
            counters["+1/+1"] = max(0, int(counters.get("+1/+1", 0))) + removed
            plus_counters = int(counters["+1/+1"])

    details = {
        "source_ref": intent.source_ref,
        "player": actor,
        "removed_charge_counters": removed,
        "created_token_refs": list(created_refs),
        "token_ref": token_ref,
        "plus_one_counters": plus_counters,
    }
    _log_event(
        sink,
        actor,
        GEOMETRIC_NEXUS_FRACTAL_EVENT,
        f"{GEOMETRIC_NEXUS_NAME}: created a 0/0 Fractal token with "
        f"{removed} +1/+1 counter(s).",
        details,
    )
    return actor, details


def execute_p2_b4_19_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WildEndeavorIntent):
        return _execute_wild_endeavor(sink, intent)
    if isinstance(intent, GeometricNexusChargeTriggerIntent):
        return _execute_geometric_nexus_charge(sink, intent)
    if isinstance(intent, GeometricNexusFractalIntent):
        return _execute_geometric_nexus_fractal(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_19 intent: {type(intent).__name__}")


__all__ = [
    "BEAST_TOKEN_CHARACTERISTICS",
    "BEAST_TOKEN_NAME",
    "FRACTAL_TOKEN_CHARACTERISTICS",
    "FRACTAL_TOKEN_NAME",
    "GEOMETRIC_NEXUS_CHARGE_CAPABILITY",
    "GEOMETRIC_NEXUS_CHARGE_EVENT",
    "GEOMETRIC_NEXUS_CHARGE_HANDLER_ID",
    "GEOMETRIC_NEXUS_CHARGE_OP",
    "GEOMETRIC_NEXUS_CHARGE_TEMPLATE_ID",
    "GEOMETRIC_NEXUS_FRACTAL_CAPABILITY",
    "GEOMETRIC_NEXUS_FRACTAL_EVENT",
    "GEOMETRIC_NEXUS_FRACTAL_HANDLER_ID",
    "GEOMETRIC_NEXUS_FRACTAL_OP",
    "GEOMETRIC_NEXUS_FRACTAL_TEMPLATE_ID",
    "GEOMETRIC_NEXUS_NAME",
    "GEOMETRIC_NEXUS_ORACLE_ID",
    "P2_B4_19_INTENT_TYPES",
    "P2_B4_19_OPS",
    "P2_B4_19_ORACLE_IDS",
    "WILD_ENDEAVOR_CAPABILITY",
    "WILD_ENDEAVOR_DIE_ROLLED_EVENT",
    "WILD_ENDEAVOR_DIE_ROLL_ANNOTATION",
    "WILD_ENDEAVOR_EVENT",
    "WILD_ENDEAVOR_HANDLER_ID",
    "WILD_ENDEAVOR_NAME",
    "WILD_ENDEAVOR_OP",
    "WILD_ENDEAVOR_ORACLE_ID",
    "WILD_ENDEAVOR_TEMPLATE_ID",
    "GeometricNexusChargeTriggerIntent",
    "GeometricNexusFractalIntent",
    "WildEndeavorIntent",
    "activate_geometric_nexus_cost",
    "bind_p2_b4_19_effect",
    "execute_p2_b4_19_intent",
    "legal_basic_land_library_refs",
    "remove_all_charge_counters_for_cost",
    "roll_wild_endeavor_two_d4",
]
