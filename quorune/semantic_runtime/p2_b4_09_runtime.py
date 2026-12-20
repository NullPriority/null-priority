"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-129`` (``p2-b4-09``).

Cards covered:
1. Ghouls' Night Out (``cc9f9f14-a11c-4e33-9e11-8bf6ef13cf2b``)
   - ``For each player, choose a creature card in that player's graveyard.
     Put those cards onto the battlefield under your control. They're black
     Zombies in addition to their other colors and types and they gain
     decayed.``
   - Does not target; caster chooses one creature card per player in APNAP
     order during resolution (skipping players whose graveyard has no
     creature cards).
   - All chosen cards enter the battlefield simultaneously under the caster's
     control via ``ZoneTransitionOwner.move_cards_simultaneously``.
   - Each entering permanent gets persistent ``ZONE_OBJECT`` layered effects:
     * Layer 4 (``TYPE``): ``add_types`` ``("Zombie",)`` (only while a creature)
     * Layer 5 (``COLOR``): ``add_colors`` ``("B",)``
     * Layer 6 (``ABILITY``): ``add_ability`` ``"decayed"`` plus a
       ``cant_block`` declaration restriction.

2. Hour of Eternity (``6fbaac3b-37ec-4815-a4ea-544c547e90b1``)
   - ``Exile X target creature cards from your graveyard. For each card exiled
     this way, create a token that's a copy of that card, except it's a 4/4
     black Zombie.``
   - Exiles each still-legal creature card in the controller's graveyard via
     ``ZoneTransitionOwner.move_card(..., exiling_controller=actor)``.
   - For each card actually exiled, creates a token copy via ``create_tokens``
     with copiable characteristics overridden to a 4/4 black Zombie (retaining
     printed mana cost/value, oracle text, keywords, and supertypes such as
     Legendary).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousOperation,
    Layer,
)
from ..continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
    create_resolution_declaration_rule_effect,
)
from ..rules.p2_common import apnap_order, mana_value_from_cost
from ..rules.temporary_declaration_restrictions import temporary_declaration_restriction
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GHOULS_NIGHT_OUT_ORACLE_ID = "cc9f9f14-a11c-4e33-9e11-8bf6ef13cf2b"
GHOULS_NIGHT_OUT_NAME = "Ghouls' Night Out"
GHOULS_NIGHT_OUT_CAPABILITY = "spell.ghouls_night_out.reanimate_each_player_decayed_zombie"
GHOULS_NIGHT_OUT_TEMPLATE_ID = "p2-b4-09-ghouls-night-out-resolve-v1"
GHOULS_NIGHT_OUT_OP = "p2_b4_09_ghouls_night_out"
GHOULS_NIGHT_OUT_HANDLER_ID = "choice.p2_b4_09.ghouls_night_out.v1"
GHOULS_NIGHT_OUT_EVENT = "p2.b4_09.ghouls_night_out.resolved"
GHOULS_NIGHT_OUT_DECAYED_ANNOTATION = "p2_b4_09_ghouls_night_out_decayed"

HOUR_OF_ETERNITY_ORACLE_ID = "6fbaac3b-37ec-4815-a4ea-544c547e90b1"
HOUR_OF_ETERNITY_NAME = "Hour of Eternity"
HOUR_OF_ETERNITY_CAPABILITY = "spell.hour_of_eternity.exile_graveyard_create_zombie_copies"
HOUR_OF_ETERNITY_TEMPLATE_ID = "p2-b4-09-hour-of-eternity-resolve-v1"
HOUR_OF_ETERNITY_OP = "p2_b4_09_hour_of_eternity"
HOUR_OF_ETERNITY_HANDLER_ID = "choice.p2_b4_09.hour_of_eternity.v1"
HOUR_OF_ETERNITY_EVENT = "p2.b4_09.hour_of_eternity.resolved"

P2_B4_09_ORACLE_IDS: dict[str, str] = {
    GHOULS_NIGHT_OUT_NAME: GHOULS_NIGHT_OUT_ORACLE_ID,
    HOUR_OF_ETERNITY_NAME: HOUR_OF_ETERNITY_ORACLE_ID,
}

P2_B4_09_OPS: frozenset[str] = frozenset(
    {
        GHOULS_NIGHT_OUT_OP,
        HOUR_OF_ETERNITY_OP,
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


def _card_record(host_or_query: Any, card: Any) -> Any | None:
    getter = getattr(host_or_query, "card_record", None)
    if callable(getter):
        rec = getter(card)
        if rec is not None:
            return rec
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        card_db = getattr(host_or_query, "db", None)
    if card_db is not None:
        lookup = getattr(card_db, "lookup", None)
        if callable(lookup):
            try:
                return lookup(card.printed_name)
            except Exception:
                return None
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    eff = getattr(host_or_query, "_effective_card_data", None)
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
    rec = _card_record(host_or_query, card)
    if rec is not None:
        tl = getattr(rec, "type_line", None)
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def graveyard_creature_refs(host_or_query: Any, seat: str) -> tuple[str, ...]:
    """Return refs of all creature cards currently in ``seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    player = state.players.get(seat)
    if player is None:
        return ()
    gy = player.zones.get("graveyard")
    if gy is None:
        return ()
    result: list[str] = []
    for oid in gy:
        card = state.cards.get(oid)
        if card is None or card.zone != "graveyard":
            continue
        if is_creature_card(host_or_query, card):
            result.append(card.ref)
    return tuple(result)


def active_players_apnap(host_or_query: Any, caster: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    seats = tuple(getattr(state, "turn_order", ()))
    active_turn = getattr(state, "active_player", caster) or caster
    if active_turn in seats:
        ordered = apnap_order(seats, active_turn)
    elif caster in seats:
        ordered = apnap_order(seats, caster)
    else:
        ordered = tuple(state.players.keys())
    return tuple(
        seat
        for seat in ordered
        if seat in state.players and getattr(state.players[seat], "in_game", True)
    )


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    logger = getattr(sink, "_log", None)
    if callable(logger):
        logger(actor, code, summary, dict(details))


def _hour_of_eternity_copy_characteristics(sink: Any, card: Any) -> dict[str, Any]:
    """Build copiable characteristics for a 4/4 black Zombie token copy."""
    rec = _card_record(sink, card)
    printed_name = getattr(card, "printed_name", None) or (
        getattr(rec, "name", None) if rec is not None else "Zombie"
    )
    orig_tl = _card_type_line(sink, card)
    _, _, supertypes = type_parts(orig_tl) if orig_tl else (frozenset(), frozenset(), frozenset())
    super_prefix = ""
    if supertypes:
        super_prefix = " ".join(s.capitalize() for s in sorted(supertypes)) + " "
    type_line = f"{super_prefix}Creature — Zombie"

    mana_cost = getattr(rec, "mana_cost", None) if rec is not None else None
    mana_value = getattr(rec, "mana_value", None) if rec is not None else None
    if mana_value is None and isinstance(mana_cost, str) and mana_cost.strip():
        mana_value = mana_value_from_cost(mana_cost)
    if mana_value is None:
        mana_value = 0

    oracle_text = getattr(rec, "oracle_text", "") if rec is not None else ""
    keywords = tuple(getattr(rec, "keywords", ()) or ()) if rec is not None else ()

    chars: dict[str, Any] = {
        "name": printed_name,
        "type_line": type_line,
        "colors": ("B",),
        "color_identity": ("B",),
        "power": "4",
        "toughness": "4",
        "mana_cost": mana_cost or "",
        "mana_value": mana_value,
        "oracle_text": oracle_text,
        "keywords": keywords,
    }
    return chars


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GhoulsNightOutIntent:
    """Simultaneous reanimation of chosen graveyard creature cards as black Zombies with decayed."""

    actor: str
    source_ref: str
    chosen_refs: tuple[str, ...]

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("GhoulsNightOutIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("GhoulsNightOutIntent requires a valid source_ref")
        if not isinstance(self.chosen_refs, tuple) or any(
            type(ref) is not str or not ref for ref in self.chosen_refs
        ):
            raise SemanticNodeError("GhoulsNightOutIntent requires a tuple of valid card refs")


@dataclass(frozen=True, slots=True)
class HourOfEternityIntent:
    """Exile target creature cards from controller's graveyard and create 4/4 black Zombie copies."""

    actor: str
    source_ref: str
    target_refs: tuple[str, ...]
    x_value: int

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise SemanticNodeError("HourOfEternityIntent requires a valid actor")
        if type(self.source_ref) is not str or not self.source_ref:
            raise SemanticNodeError("HourOfEternityIntent requires a valid source_ref")
        if not isinstance(self.target_refs, tuple) or any(
            type(ref) is not str or not ref for ref in self.target_refs
        ):
            raise SemanticNodeError("HourOfEternityIntent requires a tuple of valid card refs")
        if type(self.x_value) is not int or self.x_value < 0:
            raise SemanticNodeError("HourOfEternityIntent requires a non-negative integer x_value")


P2_B4_09_INTENT_TYPES = (
    GhoulsNightOutIntent,
    HourOfEternityIntent,
)


# ---------------------------------------------------------------------------
# Stack binders
# ---------------------------------------------------------------------------

def bind_p2_b4_09_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_09_OPS:
        return None
    if raw_effect.get("p2_b4_09_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_09_version for op={op!r}")
    controller = getattr(item, "controller", None) or raw_effect.get("_actor")
    if type(controller) is not str or not controller:
        raise SemanticNodeError(f"Missing controller when binding op={op!r}")
    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    bound = dict(raw_effect)
    bound["_actor"] = controller
    bound["player"] = controller
    if source_ref:
        bound.setdefault("_source_ref", source_ref)
    stack_ref = getattr(item, "ref", None)
    if stack_ref:
        bound.setdefault("_stack_ref", stack_ref)

    if op == HOUR_OF_ETERNITY_OP:
        ctx = getattr(item, "context", None)
        x_val = raw_effect.get("_x_value")
        if x_val is None and isinstance(ctx, Mapping):
            for key in ("chosen_x", "x_value", "x"):
                candidate = ctx.get(key)
                if type(candidate) is int and candidate >= 0:
                    x_val = candidate
                    break
        if x_val is None:
            item_x = getattr(item, "chosen_x", None)
            if type(item_x) is int and item_x >= 0:
                x_val = item_x
        if type(x_val) is int and x_val >= 0:
            bound["_x_value"] = x_val

        pre_targets = raw_effect.get("_target_refs")
        if pre_targets is None:
            item_targets = getattr(item, "targets", None)
            if isinstance(item_targets, (list, tuple)) and item_targets:
                refs: list[str] = []
                for tgt in item_targets:
                    if type(tgt) is str and tgt:
                        refs.append(tgt)
                    elif hasattr(tgt, "ref") and type(tgt.ref) is str and tgt.ref:
                        refs.append(tgt.ref)
                if refs:
                    bound["_target_refs"] = tuple(refs)
    return bound


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_ghouls_night_out(
    sink: Any,
    intent: GhoulsNightOutIntent,
) -> tuple[str, dict[str, Any]]:
    from ..zone_transition_model import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    state = sink.state
    to_move: list[Any] = []
    seen_oids: set[str] = set()
    for ref in intent.chosen_refs:
        card = _card_by_ref(sink, ref)
        if card is None or card.zone != "graveyard":
            continue
        if card.object_id in seen_oids:
            continue
        if not is_creature_card(sink, card):
            continue
        seen_oids.add(card.object_id)
        to_move.append(card)

    if not to_move:
        details = {
            "outcome": "none_moved",
            "source_ref": intent.source_ref,
            "reanimated_refs": (),
        }
        _log_event(
            sink,
            intent.actor,
            GHOULS_NIGHT_OUT_EVENT,
            f"{GHOULS_NIGHT_OUT_NAME}: no creature cards put onto the battlefield",
            details,
        )
        return intent.actor, details

    # Move all chosen cards simultaneously so they see each other enter.
    moves = [(card.object_id, "battlefield") for card in to_move]
    transition_kinds = {card.object_id: ZoneTransitionKind.ORDINARY for card in to_move}
    controllers = {card.object_id: intent.actor for card in to_move}

    ZoneTransitionOwner(sink).move_cards_simultaneously(
        moves,
        reason=GHOULS_NIGHT_OUT_NAME,
        transition_kinds=transition_kinds,
        destination_controllers=controllers,
    )

    reanimated_cards: list[Any] = []
    reanimated_refs: list[str] = []
    for old_card in to_move:
        live = _card_by_ref(sink, old_card.ref)
        if live is None:
            # Some transitions assign a new object_id with the same logical_object_id.
            live = next(
                (
                    c
                    for c in state.cards.values()
                    if c.zone == "battlefield"
                    and getattr(c, "logical_object_id", None) == getattr(old_card, "logical_object_id", None)
                ),
                None,
            )
        if live is not None and live.zone == "battlefield":
            reanimated_cards.append(live)
            reanimated_refs.append(live.ref)

    if reanimated_cards:
        effect_source = ResolutionEffectSource(stack_ref=intent.source_ref)

        # Layer 4: Zombie in addition to other types (only while a creature).
        create_resolution_continuous_effect(
            sink,
            source=effect_source,
            targets=reanimated_cards,
            layer=Layer.TYPE,
            sublayer="4",
            operations=(ContinuousOperation(op="add_types", value=("Zombie",)),),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            required_types=("creature",),
        )
        # Layer 5: black in addition to other colors.
        create_resolution_continuous_effect(
            sink,
            source=effect_source,
            targets=reanimated_cards,
            layer=Layer.COLOR,
            sublayer="5",
            operations=(ContinuousOperation(op="add_colors", value=("B",)),),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
        # Layer 6: gain decayed (plus can't block declaration restriction).
        create_resolution_continuous_effect(
            sink,
            source=effect_source,
            targets=reanimated_cards,
            layer=Layer.ABILITY,
            sublayer="6",
            operations=(ContinuousOperation(op="add_ability", value="decayed"),),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
        )
        create_resolution_declaration_rule_effect(
            sink,
            source=effect_source,
            targets=reanimated_cards,
            restriction=temporary_declaration_restriction("cant_block"),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
        )

        if not isinstance(getattr(state, "annotations", None), list):
            state.annotations = list(getattr(state, "annotations", ()))
        for card in reanimated_cards:
            state.annotations.append(
                {
                    "kind": GHOULS_NIGHT_OUT_DECAYED_ANNOTATION,
                    "source_ref": intent.source_ref,
                    "card_ref": card.ref,
                    "object_id": card.object_id,
                    "controller": intent.actor,
                }
            )

    details = {
        "outcome": "reanimated",
        "source_ref": intent.source_ref,
        "reanimated_refs": tuple(reanimated_refs),
        "count": len(reanimated_refs),
    }
    _log_event(
        sink,
        intent.actor,
        GHOULS_NIGHT_OUT_EVENT,
        f"{GHOULS_NIGHT_OUT_NAME}: put {len(reanimated_refs)} creature card(s) onto the battlefield under {intent.actor}'s control as black Zombies with decayed",
        details,
    )
    return intent.actor, details


def _execute_hour_of_eternity(
    sink: Any,
    intent: HourOfEternityIntent,
) -> tuple[str, dict[str, Any]]:
    from ..token_creation import create_tokens
    from ..zone_transition_model import ZoneTransitionKind
    from ..zone_transitions import ZoneTransitionOwner

    exiled_refs: list[str] = []
    token_specs: list[tuple[str, dict[str, Any]]] = []
    seen_oids: set[str] = set()
    tx_owner = ZoneTransitionOwner(sink)

    for ref in intent.target_refs:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if card.zone != "graveyard" or card.owner != intent.actor:
            continue
        if card.object_id in seen_oids:
            continue
        if not is_creature_card(sink, card):
            continue
        seen_oids.add(card.object_id)
        chars = _hour_of_eternity_copy_characteristics(sink, card)
        tx_owner.move_card(
            card.object_id,
            "exile",
            reason=HOUR_OF_ETERNITY_NAME,
            transition_kind=ZoneTransitionKind.ORDINARY,
            exiling_controller=intent.actor,
        )
        exiled_refs.append(card.ref)
        token_specs.append((chars["name"], chars))

    created_token_refs: list[str] = []
    for name, chars in token_specs:
        refs = create_tokens(
            sink,
            intent.actor,
            name=name,
            quantity=1,
            characteristics=chars,
            reason=HOUR_OF_ETERNITY_NAME,
        )
        created_token_refs.extend(refs)

    details = {
        "outcome": "resolved",
        "source_ref": intent.source_ref,
        "x_value": intent.x_value,
        "exiled_refs": tuple(exiled_refs),
        "created_token_refs": tuple(created_token_refs),
    }
    _log_event(
        sink,
        intent.actor,
        HOUR_OF_ETERNITY_EVENT,
        f"{HOUR_OF_ETERNITY_NAME}: exiled {len(exiled_refs)} creature card(s) and created {len(created_token_refs)} 4/4 black Zombie token copy(ies)",
        details,
    )
    return intent.actor, details


def execute_p2_b4_09_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, GhoulsNightOutIntent):
        return _execute_ghouls_night_out(sink, intent)
    if isinstance(intent, HourOfEternityIntent):
        return _execute_hour_of_eternity(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_09 intent: {type(intent).__name__}")
