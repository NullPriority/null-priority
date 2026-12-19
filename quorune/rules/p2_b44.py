"""Shared-mechanic helpers for the ``p2-b44`` batch (Final Fantasy Summon Sagas & graveyard exile).

Cards covered:
- Suffer the Past ({X}{B} Instant: exile X target cards from target player's graveyard;
  single life-gain event based on actually exiled count; partial-fizzle ruling)
- Summon: Esper Valigarmanda ({3}{R} Saga Drake: I exile instant/sorcery from each graveyard;
  II-IV non-mana-ability add {R} per lore counter + cast linked exiled spell during resolution)
- Summon: Good King Mog XII ({4}{W} Saga Moogle: I two 1/2 white lifelink Moogles;
  II-III delayed trigger on noncreature cast this turn to copy non-Saga token; IV +2/+2 counters
  on each other Moogle you control)
- Summon: Kujata ({5}{R} Saga Ox: I 3 dmg up to two targets; II up to three can't block;
  III discard then draw 2, reflexive trigger deals discarded MV dmg to each opponent)
- Summon: Magus Sisters ({4}{G} Saga Faerie: I-III choose eligible mode at random before targets;
  Combine Powers!, Defense! shield counter + 3 life, Fight! up to one opponent creature)
- Summon: Valefor ({4}{U} Saga Drake: I turn-order opponent choice of greatest-MV creature,
  simultaneous return to owners' hands; II-IV tap + stun counter up to one target)
- Summoner's Sending ({1}{W} Enchantment: end-step optional exile target creature card from
  a graveyard; if exiled, create 1/1 white flying Spirit token + +1/+1 counter if MV >= 4)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "p2-b44"

FAMILY_CARDS = (
    "Suffer the Past",
    "Summon: Esper Valigarmanda",
    "Summon: Good King Mog XII",
    "Summon: Kujata",
    "Summon: Magus Sisters",
    "Summon: Valefor",
    "Summoner's Sending",
)

VALID_MANA_COLORS = ("W", "U", "B", "R", "G", "C")


# ---------------------------------------------------------------------------
# Shared validation, turn-order & replay helpers
# ---------------------------------------------------------------------------


def _require_non_empty_str(value: object, field: str) -> str:
    if type(value) is not str or not value:
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _require_non_negative_int(value: object, field: str) -> int:
    if type(value) is not int or isinstance(value, bool) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _normalize_types(card: Mapping[str, Any]) -> frozenset[str]:
    raw_types = card.get("card_types", ())
    if isinstance(raw_types, str):
        raw_types = (raw_types,)
    tokens = {str(t).strip().casefold() for t in raw_types if str(t).strip()}
    type_line = str(card.get("type_line", "")).casefold()
    if type_line:
        before_dash = type_line.split("—", 1)[0].split("-", 1)[0]
        tokens.update(part for part in before_dash.split() if part)
    return frozenset(tokens)


def _normalize_subtypes(card: Mapping[str, Any]) -> frozenset[str]:
    raw_subtypes = card.get("subtypes", ())
    if isinstance(raw_subtypes, str):
        raw_subtypes = (raw_subtypes,)
    tokens = {str(t).strip().casefold() for t in raw_subtypes if str(t).strip()}
    type_line = str(card.get("type_line", ""))
    if "—" in type_line:
        after_dash = type_line.split("—", 1)[1].casefold()
        tokens.update(part for part in after_dash.split() if part)
    return frozenset(tokens)


def card_mana_value(card: Mapping[str, Any]) -> int:
    """Return a card's mana value as a non-negative int (X counts as 0)."""
    if "mana_value" in card:
        mv = card["mana_value"]
        if isinstance(mv, bool) or not isinstance(mv, (int, float)) or mv < 0:
            raise ValueError("card mana_value must be a non-negative number")
        return int(mv)
    raise ValueError("card mapping is missing mana_value")


def turn_order_opponents(seats: Sequence[str], controller: str) -> tuple[str, ...]:
    """Return opponents of ``controller`` in turn order starting after ``controller``."""
    if not seats:
        raise ValueError("seats must be non-empty")
    if controller not in seats:
        raise ValueError(f"controller {controller!r} is not in seats")
    idx = seats.index(controller)
    ordered = tuple(seats[idx + 1 :]) + tuple(seats[:idx])
    return tuple(seat for seat in ordered if seat != controller)


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


# ---------------------------------------------------------------------------
# 1. Suffer the Past ({X}{B} Instant)
# ---------------------------------------------------------------------------


def resolve_suffer_the_past(
    source_ref: str,
    controller: str,
    target_player: str,
    x_value: int,
    target_card_ids: Sequence[str],
    *,
    target_player_legal: bool,
    graveyard_card_ids: Iterable[str],
    legal_card_ids: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Resolve Suffer the Past faithfully to WotC 2010-06-15 rulings.

    - Life lost and life gained equal the number of cards *actually* exiled, not X.
    - If ``target_player`` becomes illegal on resolution while some targeted cards
      remain legal targets, those cards are still exiled and ``controller`` still
      gains life, but ``target_player`` loses 0 life.
    - Life gain is emitted as a single event (matters for Cradle of Vitality, etc.).
    """
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(controller, "controller")
    _require_non_empty_str(target_player, "target_player")
    x = _require_non_negative_int(x_value, "x_value")

    if len(target_card_ids) != x:
        raise ValueError(f"Suffer the Past requires exactly {x} target card(s), got {len(target_card_ids)}")
    if len(set(target_card_ids)) != len(target_card_ids):
        raise ValueError("Suffer the Past target cards must be distinct")

    graveyard_set = set(graveyard_card_ids)
    legal_set = graveyard_set if legal_card_ids is None else set(legal_card_ids)

    exiled = [
        cid for cid in target_card_ids
        if cid in graveyard_set and cid in legal_set
    ]
    exiled_count = len(exiled)

    # All targets illegal (player + every targeted card) -> spell fizzles.
    if not target_player_legal and exiled_count == 0:
        return {
            "source_ref": source_ref,
            "controller": controller,
            "target_player": target_player,
            "x_value": x,
            "fizzled": True,
            "exiled_cards": [],
            "exiled_count": 0,
            "target_player_life_loss": 0,
            "controller_life_gain": 0,
            "life_gain_event_count": 0,
            "events": [],
        }

    life_loss = exiled_count if target_player_legal else 0
    life_gain = exiled_count
    events: list[dict[str, Any]] = []
    for cid in exiled:
        events.append({
            "kind": "exile_from_graveyard",
            "source_ref": source_ref,
            "owner": target_player,
            "card_id": cid,
        })
    if life_loss > 0:
        events.append({
            "kind": "life_loss",
            "source_ref": source_ref,
            "player": target_player,
            "amount": life_loss,
        })
    life_gain_event_count = 0
    if life_gain > 0:
        life_gain_event_count = 1
        events.append({
            "kind": "life_gain",
            "source_ref": source_ref,
            "player": controller,
            "amount": life_gain,
        })

    return {
        "source_ref": source_ref,
        "controller": controller,
        "target_player": target_player,
        "x_value": x,
        "fizzled": False,
        "exiled_cards": exiled,
        "exiled_count": exiled_count,
        "target_player_life_loss": life_loss,
        "controller_life_gain": life_gain,
        "life_gain_event_count": life_gain_event_count,
        "events": events,
    }


# ---------------------------------------------------------------------------
# 2. Summon: Esper Valigarmanda ({3}{R} Saga Drake, 3/3, Flying, Haste)
# ---------------------------------------------------------------------------


def _is_instant_or_sorcery(card: Mapping[str, Any]) -> bool:
    types = _normalize_types(card)
    return "instant" in types or "sorcery" in types


@dataclass(frozen=True, slots=True)
class ValigarmandaState:
    """Linked exile state for a single Summon: Esper Valigarmanda object (CR 607.2a)."""

    source_ref: str
    controller: str
    lore_counters: int = 1
    exiled_card_ids: tuple[str, ...] = ()
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("ValigarmandaState requires schema_version=1")
        _require_non_empty_str(self.source_ref, "source_ref")
        _require_non_empty_str(self.controller, "controller")
        _require_non_negative_int(self.lore_counters, "lore_counters")
        if len(set(self.exiled_card_ids)) != len(self.exiled_card_ids):
            raise ValueError("exiled_card_ids must be distinct")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_ref": self.source_ref,
            "controller": self.controller,
            "lore_counters": self.lore_counters,
            "exiled_card_ids": list(self.exiled_card_ids),
        }

    @classmethod
    def from_dict(cls, value: Any) -> ValigarmandaState:
        expected = {
            "schema_version",
            "source_ref",
            "controller",
            "lore_counters",
            "exiled_card_ids",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("ValigarmandaState fields are closed")
        return cls(
            schema_version=value["schema_version"],
            source_ref=value["source_ref"],
            controller=value["controller"],
            lore_counters=value["lore_counters"],
            exiled_card_ids=tuple(value["exiled_card_ids"]),
        )


def resolve_valigarmanda_chapter_1(
    state: ValigarmandaState,
    graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
    chosen_by_player: Mapping[str, str],
) -> tuple[ValigarmandaState, dict[str, Any]]:
    """Resolve Chapter I: exile an instant or sorcery card from each graveyard."""
    exiled: list[str] = []
    events: list[dict[str, Any]] = []
    for owner, cards in graveyards.items():
        legal_by_id = {
            str(c["card_id"]): c for c in cards if _is_instant_or_sorcery(c)
        }
        if not legal_by_id:
            continue
        if owner not in chosen_by_player:
            raise ValueError(f"Missing instant/sorcery exile choice for graveyard of {owner!r}")
        cid = chosen_by_player[owner]
        if cid not in legal_by_id:
            raise ValueError(
                f"Chosen card {cid!r} is not an instant or sorcery in {owner!r}'s graveyard"
            )
        exiled.append(cid)
        events.append({
            "kind": "exile_linked",
            "source_ref": state.source_ref,
            "owner": owner,
            "card_id": cid,
        })

    new_exiled = state.exiled_card_ids + tuple(cid for cid in exiled if cid not in state.exiled_card_ids)
    new_state = ValigarmandaState(
        source_ref=state.source_ref,
        controller=state.controller,
        lore_counters=state.lore_counters,
        exiled_card_ids=new_exiled,
    )
    return new_state, {
        "source_ref": state.source_ref,
        "controller": state.controller,
        "exiled_cards": exiled,
        "events": events,
    }


def resolve_valigarmanda_chapter_234(
    state: ValigarmandaState,
    *,
    cast_card_id: str | None = None,
) -> tuple[ValigarmandaState, dict[str, Any]]:
    """Resolve Chapters II, III, IV.

    Per 2025-06-06 rulings:
    - This ability is NOT a mana ability; it uses the stack and can be responded to.
    - Adds {R} for each lore counter on this Saga.
    - You may cast an instant or sorcery card exiled with this Saga *while resolving*,
      and mana of any type can be spent to cast that spell.
    """
    mana_r = state.lore_counters
    events: list[dict[str, Any]] = []
    if mana_r > 0:
        events.append({
            "kind": "add_mana",
            "source_ref": state.source_ref,
            "player": state.controller,
            "mana": {"R": mana_r},
            "is_mana_ability": False,
        })

    cast_event: dict[str, Any] | None = None
    remaining = state.exiled_card_ids
    if cast_card_id is not None:
        if cast_card_id not in state.exiled_card_ids:
            raise ValueError(
                f"Card {cast_card_id!r} is not linked-exiled with {state.source_ref!r}"
            )
        remaining = tuple(cid for cid in state.exiled_card_ids if cid != cast_card_id)
        cast_event = {
            "kind": "cast_linked_exile",
            "source_ref": state.source_ref,
            "player": state.controller,
            "card_id": cast_card_id,
            "cast_window": "during_resolution",
            "spend_any_mana_type": True,
        }
        events.append(cast_event)

    new_state = ValigarmandaState(
        source_ref=state.source_ref,
        controller=state.controller,
        lore_counters=state.lore_counters,
        exiled_card_ids=remaining,
    )
    return new_state, {
        "source_ref": state.source_ref,
        "controller": state.controller,
        "uses_stack": True,
        "is_mana_ability": False,
        "mana_added": {"R": mana_r},
        "cast_window": "during_resolution",
        "spend_any_mana_type": True,
        "cast_card_id": cast_card_id,
        "events": events,
    }


# ---------------------------------------------------------------------------
# 3. Summon: Good King Mog XII ({4}{W} Saga Moogle, 4/4, Flying, Lifelink)
# ---------------------------------------------------------------------------

MOOGLE_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Moogle",
    "characteristics": {
        "type_line": "Token Creature — Moogle",
        "power": "1",
        "toughness": "2",
        "colors": ["W"],
        "keywords": ["Lifelink"],
    },
}


@dataclass(frozen=True, slots=True)
class MogXIIState:
    """Turn-scoped delayed-trigger state for Summon: Good King Mog XII."""

    source_ref: str
    controller: str
    turn_number: int
    active_delayed_triggers: int = 0
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("MogXIIState requires schema_version=1")
        _require_non_empty_str(self.source_ref, "source_ref")
        _require_non_empty_str(self.controller, "controller")
        _require_non_negative_int(self.turn_number, "turn_number")
        _require_non_negative_int(self.active_delayed_triggers, "active_delayed_triggers")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_ref": self.source_ref,
            "controller": self.controller,
            "turn_number": self.turn_number,
            "active_delayed_triggers": self.active_delayed_triggers,
        }

    @classmethod
    def from_dict(cls, value: Any) -> MogXIIState:
        expected = {
            "schema_version",
            "source_ref",
            "controller",
            "turn_number",
            "active_delayed_triggers",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("MogXIIState fields are closed")
        return cls(
            schema_version=value["schema_version"],
            source_ref=value["source_ref"],
            controller=value["controller"],
            turn_number=value["turn_number"],
            active_delayed_triggers=value["active_delayed_triggers"],
        )


def resolve_mog_xii_chapter_1(source_ref: str, controller: str) -> dict[str, Any]:
    """Resolve Chapter I: create two 1/2 white Moogle creature tokens with lifelink."""
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(controller, "controller")
    return {
        "source_ref": source_ref,
        "controller": controller,
        "quantity": 2,
        "token": dict(MOOGLE_TOKEN_DEFINITION),
    }


def resolve_mog_xii_chapter_23(state: MogXIIState) -> MogXIIState:
    """Resolve Chapter II or III: register a turn-scoped delayed copy trigger."""
    return MogXIIState(
        source_ref=state.source_ref,
        controller=state.controller,
        turn_number=state.turn_number,
        active_delayed_triggers=state.active_delayed_triggers + 1,
    )


def trigger_mog_xii_on_spell_cast(
    state: MogXIIState,
    *,
    caster: str,
    spell: Mapping[str, Any],
    current_turn: int,
) -> list[dict[str, Any]]:
    """Return delayed triggers fired by casting a noncreature spell this turn.

    Per 2025-06-06 rulings: the delayed trigger resolves before the spell that caused it,
    and resolves even if that spell is countered or otherwise leaves the stack.
    """
    _require_non_negative_int(current_turn, "current_turn")
    if current_turn != state.turn_number or state.active_delayed_triggers == 0:
        return []
    if caster != state.controller:
        return []
    if "creature" in _normalize_types(spell):
        return []
    return [
        {
            "kind": "mog_xii_delayed_token_copy",
            "source_ref": state.source_ref,
            "controller": state.controller,
            "resolves_before_spell": True,
            "resolves_if_spell_countered": True,
            "trigger_index": idx,
        }
        for idx in range(state.active_delayed_triggers)
    ]


def copy_non_saga_token(
    source_ref: str,
    controller: str,
    token: Mapping[str, Any],
) -> dict[str, Any]:
    """Copy a non-Saga token's original copiable characteristics only.

    Per 2025-06-06 rulings: does NOT copy tapped/untapped state, counters,
    Auras/Equipment attached, or non-copy effects changing P/T/color/etc.
    """
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(controller, "controller")
    if not token.get("is_token", False):
        raise ValueError("Summon: Good King Mog XII can only copy a token")
    if token.get("controller") != controller:
        raise ValueError("Summon: Good King Mog XII can only copy a token you control")
    if "saga" in _normalize_subtypes(token):
        raise ValueError("Summon: Good King Mog XII cannot copy a Saga token")

    raw_chars = token.get("copiable_characteristics", {})
    if not isinstance(raw_chars, Mapping):
        raise ValueError("token copiable_characteristics must be a mapping")
    copied_chars = {
        k: (list(v) if isinstance(v, (list, tuple)) else v)
        for k, v in raw_chars.items()
    }
    return {
        "kind": "create_token_copy",
        "source_ref": source_ref,
        "controller": controller,
        "copied_from": token.get("object_id"),
        "characteristics": copied_chars,
        "tapped": False,
        "counters": {},
        "attachments": [],
        "copies_non_copy_effects": False,
    }


def resolve_mog_xii_chapter_4(
    source_ref: str,
    controller: str,
    permanents: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Chapter IV: put two +1/+1 counters on each other Moogle you control."""
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(controller, "controller")
    affected: list[str] = []
    events: list[dict[str, Any]] = []
    for perm in permanents:
        oid = perm.get("object_id")
        if oid == source_ref:
            continue
        if perm.get("controller") != controller:
            continue
        if "moogle" not in _normalize_subtypes(perm):
            continue
        affected.append(str(oid))
        events.append({
            "kind": "add_counters",
            "source_ref": source_ref,
            "target": str(oid),
            "counter_type": "+1/+1",
            "amount": 2,
        })
    return {
        "source_ref": source_ref,
        "controller": controller,
        "affected_moogles": affected,
        "counters_per_moogle": 2,
        "events": events,
    }


# ---------------------------------------------------------------------------
# 4. Summon: Kujata ({5}{R} Saga Ox, 7/5, Trample, Haste)
# ---------------------------------------------------------------------------


def resolve_kujata_chapter_1(
    source_ref: str,
    target_creature_ids: Sequence[str],
) -> dict[str, Any]:
    """Chapter I — Lightning: 3 damage to each of up to two target creatures."""
    _require_non_empty_str(source_ref, "source_ref")
    if len(target_creature_ids) > 2:
        raise ValueError("Summon: Kujata Chapter I allows at most 2 target creatures")
    if len(set(target_creature_ids)) != len(target_creature_ids):
        raise ValueError("Summon: Kujata Chapter I targets must be distinct")
    events = [
        {
            "kind": "damage_permanent",
            "source_ref": source_ref,
            "target": tid,
            "amount": 3,
        }
        for tid in target_creature_ids
    ]
    return {
        "source_ref": source_ref,
        "mode": "Lightning",
        "targets": list(target_creature_ids),
        "events": events,
    }


def resolve_kujata_chapter_2(
    source_ref: str,
    target_creature_ids: Sequence[str],
) -> dict[str, Any]:
    """Chapter II — Ice: up to three target creatures can't block this turn."""
    _require_non_empty_str(source_ref, "source_ref")
    if len(target_creature_ids) > 3:
        raise ValueError("Summon: Kujata Chapter II allows at most 3 target creatures")
    if len(set(target_creature_ids)) != len(target_creature_ids):
        raise ValueError("Summon: Kujata Chapter II targets must be distinct")
    events = [
        {
            "kind": "cant_block_this_turn",
            "source_ref": source_ref,
            "target": tid,
        }
        for tid in target_creature_ids
    ]
    return {
        "source_ref": source_ref,
        "mode": "Ice",
        "targets": list(target_creature_ids),
        "events": events,
    }


def resolve_kujata_chapter_3(
    source_ref: str,
    controller: str,
    opponents: Sequence[str],
    discarded_card: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Chapter III — Fire: discard a card, draw 2; reflexive trigger deals MV dmg to each opponent.

    Per 2025-06-06 ruling: if the discarded card has {X} in its mana cost, X is 0.
    If ``discarded_card`` is None (empty hand), controller still draws 2 and no reflexive trigger fires.
    """
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(controller, "controller")
    events: list[dict[str, Any]] = []
    reflexive_trigger: dict[str, Any] | None = None
    discarded_mv = 0

    if discarded_card is not None:
        discarded_mv = card_mana_value(discarded_card)
        events.append({
            "kind": "discard",
            "source_ref": source_ref,
            "player": controller,
            "card_id": discarded_card.get("card_id"),
            "mana_value": discarded_mv,
        })

    events.append({
        "kind": "draw",
        "source_ref": source_ref,
        "player": controller,
        "amount": 2,
    })

    if discarded_card is not None:
        reflexive_trigger = {
            "kind": "reflexive_damage_opponents",
            "source_ref": source_ref,
            "controller": controller,
            "amount": discarded_mv,
            "opponents": list(opponents),
            "events": [
                {
                    "kind": "damage_player",
                    "source_ref": source_ref,
                    "player": opp,
                    "amount": discarded_mv,
                }
                for opp in opponents
                if opp != controller
            ],
        }

    return {
        "source_ref": source_ref,
        "controller": controller,
        "mode": "Fire",
        "discarded_card_id": None if discarded_card is None else discarded_card.get("card_id"),
        "discarded_mana_value": discarded_mv,
        "cards_drawn": 2,
        "reflexive_trigger": reflexive_trigger,
        "events": events,
    }


# ---------------------------------------------------------------------------
# 5. Summon: Magus Sisters ({4}{G} Saga Faerie, 5/5, Haste)
# ---------------------------------------------------------------------------

MAGUS_MODES = ("combine_powers", "defense", "fight")


def eligible_magus_modes(has_legal_creature_target: bool) -> tuple[str, ...]:
    """Return modes eligible to be chosen at random (before targets are chosen).

    Per 2025-06-06 ruling: if no legal target creature exists, Combine Powers! and
    Defense! cannot be chosen at random; Fight! uses "up to one" so it is always eligible.
    """
    if has_legal_creature_target:
        return MAGUS_MODES
    return ("fight",)


def choose_magus_sisters_mode(
    has_legal_creature_target: bool,
    *,
    rng: random.Random | None = None,
    seed: int | str | None = None,
) -> str:
    """Randomly choose an eligible Magus Sisters mode as the trigger goes on the stack."""
    eligible = eligible_magus_modes(has_legal_creature_target)
    chooser = rng if rng is not None else random.Random(seed)
    return chooser.choice(eligible)


def resolve_magus_sisters_mode(
    source_ref: str,
    controller: str,
    mode: str,
    *,
    target_creature_id: str | None = None,
    source_power: int = 5,
    target_power: int = 0,
    source_on_battlefield: bool = True,
    target_on_battlefield: bool = True,
) -> dict[str, Any]:
    """Resolve one chosen mode of Summon: Magus Sisters."""
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(controller, "controller")
    if mode not in MAGUS_MODES:
        raise ValueError(f"Unknown Magus Sisters mode {mode!r}")

    if mode == "combine_powers":
        events = []
        if target_creature_id is not None and target_on_battlefield:
            events.append({
                "kind": "add_counters",
                "source_ref": source_ref,
                "target": target_creature_id,
                "counter_type": "+1/+1",
                "amount": 3,
            })
        return {
            "source_ref": source_ref,
            "mode": mode,
            "target": target_creature_id,
            "events": events,
        }

    if mode == "defense":
        events: list[dict[str, Any]] = []
        if target_creature_id is not None and target_on_battlefield:
            events.append({
                "kind": "add_counters",
                "source_ref": source_ref,
                "target": target_creature_id,
                "counter_type": "shield",
                "amount": 1,
            })
            events.append({
                "kind": "life_gain",
                "source_ref": source_ref,
                "player": controller,
                "amount": 3,
            })
        return {
            "source_ref": source_ref,
            "mode": mode,
            "target": target_creature_id,
            "events": events,
        }

    # Fight! — up to one target creature an opponent controls.
    if target_creature_id is None or not source_on_battlefield or not target_on_battlefield:
        return {
            "source_ref": source_ref,
            "mode": mode,
            "target": target_creature_id,
            "fought": False,
            "events": [],
        }
    return {
        "source_ref": source_ref,
        "mode": mode,
        "target": target_creature_id,
        "fought": True,
        "events": [
            {
                "kind": "fight_damage",
                "source_ref": source_ref,
                "target": target_creature_id,
                "amount": _require_non_negative_int(source_power, "source_power"),
            },
            {
                "kind": "fight_damage",
                "source_ref": target_creature_id,
                "target": source_ref,
                "amount": _require_non_negative_int(target_power, "target_power"),
            },
        ],
    }


def apply_shield_counter_damage(
    shield_counters: int,
    incoming_damage: int,
    *,
    preventable: bool = True,
) -> dict[str, Any]:
    """Apply shield counter replacement to incoming damage (CR 122.1c).

    Per 2025-06-06 rulings:
    - If a permanent has multiple shield counters, only ONE is removed.
    - If damage is unpreventable, damage is still dealt AND a shield counter is still removed.
    """
    shields = _require_non_negative_int(shield_counters, "shield_counters")
    dmg = _require_non_negative_int(incoming_damage, "incoming_damage")
    if shields == 0 or dmg == 0:
        return {
            "damage_dealt": dmg,
            "shield_counters_removed": 0,
            "shield_counters_remaining": shields,
            "prevented": False,
        }
    if preventable:
        return {
            "damage_dealt": 0,
            "shield_counters_removed": 1,
            "shield_counters_remaining": shields - 1,
            "prevented": True,
        }
    return {
        "damage_dealt": dmg,
        "shield_counters_removed": 1,
        "shield_counters_remaining": shields - 1,
        "prevented": False,
    }


def apply_shield_counter_destroy(
    shield_counters: int,
    *,
    reason: str = "destroy",
) -> dict[str, Any]:
    """Apply shield counter replacement to a destroy event (CR 122.1c).

    Shield counters do NOT prevent sacrifices.
    """
    shields = _require_non_negative_int(shield_counters, "shield_counters")
    if reason == "sacrifice" or shields == 0:
        return {
            "destroyed": True,
            "shield_counters_removed": 0,
            "shield_counters_remaining": shields,
        }
    return {
        "destroyed": False,
        "shield_counters_removed": 1,
        "shield_counters_remaining": shields - 1,
    }


# ---------------------------------------------------------------------------
# 6. Summon: Valefor ({4}{U} Saga Drake, 5/4, Flying)
# ---------------------------------------------------------------------------


def resolve_valefor_chapter_1(
    source_ref: str,
    controller: str,
    seats: Sequence[str],
    creatures_by_controller: Mapping[str, Sequence[Mapping[str, Any]]],
    chosen_by_opponent: Mapping[str, str],
) -> dict[str, Any]:
    """Chapter I — Sonic Wings: turn-order opponent choice, simultaneous bounce to owner's hand."""
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(controller, "controller")
    opponents = turn_order_opponents(seats, controller)

    choices: list[dict[str, Any]] = []
    for opp in opponents:
        creatures = list(creatures_by_controller.get(opp, ()))
        if not creatures:
            continue
        max_mv = max(card_mana_value(c) for c in creatures)
        tied = {str(c["object_id"]): c for c in creatures if card_mana_value(c) == max_mv}
        if opp not in chosen_by_opponent:
            raise ValueError(f"Opponent {opp!r} must choose a greatest-MV creature")
        cid = chosen_by_opponent[opp]
        if cid not in tied:
            raise ValueError(
                f"Opponent {opp!r}'s choice {cid!r} is not among greatest-MV creatures ({max_mv})"
            )
        chosen_obj = tied[cid]
        choices.append({
            "opponent": opp,
            "object_id": cid,
            "owner": chosen_obj.get("owner", opp),
            "mana_value": max_mv,
        })

    # Returned to owners' hands simultaneously.
    return {
        "source_ref": source_ref,
        "mode": "Sonic Wings",
        "choice_order": list(opponents),
        "chosen_creatures": choices,
        "simultaneous_return": True,
        "events": [
            {
                "kind": "return_to_hand",
                "source_ref": source_ref,
                "object_id": ch["object_id"],
                "owner": ch["owner"],
                "simultaneous_batch": "valefor_sonic_wings",
            }
            for ch in choices
        ],
    }


def resolve_valefor_chapter_234(
    source_ref: str,
    target_creature_id: str | None,
) -> dict[str, Any]:
    """Chapters II, III, IV: tap up to one target creature and put a stun counter on it."""
    _require_non_empty_str(source_ref, "source_ref")
    if target_creature_id is None:
        return {
            "source_ref": source_ref,
            "target": None,
            "events": [],
        }
    _require_non_empty_str(target_creature_id, "target_creature_id")
    return {
        "source_ref": source_ref,
        "target": target_creature_id,
        "events": [
            {
                "kind": "tap_permanent",
                "source_ref": source_ref,
                "target": target_creature_id,
            },
            {
                "kind": "add_counters",
                "source_ref": source_ref,
                "target": target_creature_id,
                "counter_type": "stun",
                "amount": 1,
            },
        ],
    }


# ---------------------------------------------------------------------------
# 7. Summoner's Sending ({1}{W} Enchantment)
# ---------------------------------------------------------------------------

SPIRIT_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Spirit",
    "characteristics": {
        "type_line": "Token Creature — Spirit",
        "power": "1",
        "toughness": "1",
        "colors": ["W"],
        "keywords": ["Flying"],
    },
}


def resolve_summoners_sending_trigger(
    source_ref: str,
    controller: str,
    active_player: str,
    *,
    choose_to_exile: bool,
    target_card: Mapping[str, Any] | None,
    target_in_graveyard: bool = True,
) -> dict[str, Any]:
    """Resolve Summoner's Sending end-step trigger.

    Per 2025-06-06 ruling: if the exiled card has {X} in its mana cost, X is 0
    for determining whether its mana value is 4 or greater.
    """
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(controller, "controller")
    if active_player != controller:
        raise ValueError("Summoner's Sending triggers only at its controller's end step")

    if not choose_to_exile or target_card is None or not target_in_graveyard:
        return {
            "source_ref": source_ref,
            "controller": controller,
            "exiled_card_id": None,
            "token_created": False,
            "plus_one_counters": 0,
            "events": [],
        }

    if "creature" not in _normalize_types(target_card):
        return {
            "source_ref": source_ref,
            "controller": controller,
            "exiled_card_id": None,
            "token_created": False,
            "plus_one_counters": 0,
            "events": [],
        }

    mv = card_mana_value(target_card)
    counters = 1 if mv >= 4 else 0
    cid = target_card.get("card_id")
    events: list[dict[str, Any]] = [
        {
            "kind": "exile_from_graveyard",
            "source_ref": source_ref,
            "card_id": cid,
            "mana_value": mv,
        },
        {
            "kind": "create_token",
            "source_ref": source_ref,
            "controller": controller,
            "quantity": 1,
            "token": dict(SPIRIT_TOKEN_DEFINITION),
            "plus_one_counters": counters,
        },
    ]
    return {
        "source_ref": source_ref,
        "controller": controller,
        "exiled_card_id": cid,
        "exiled_mana_value": mv,
        "token_created": True,
        "token": dict(SPIRIT_TOKEN_DEFINITION),
        "plus_one_counters": counters,
        "events": events,
    }
