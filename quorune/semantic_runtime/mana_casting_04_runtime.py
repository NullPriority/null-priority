"""Consolidated P2 Stage B runtime module: mana_casting_04_runtime.

Bundles: p2_b2_45_runtime, p2_b5_34_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import re
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..kicker import KICKER_ANNOTATION
from ..replacement.immutable import FrozenMap
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .intents import RecordChoiceIntent, ShuffleLibraryIntent
from .zone_move_intent import ZoneMoveIntent
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_02 import shared_card_owner_2134a8d8 as _card_owner
from .semantic_runtime_helpers_01 import shared_effective_card_data_08a00de1 as _effective_card_data
from .semantic_runtime_helpers_02 import shared_card_has_type_5b589095 as _card_has_type
from .semantic_runtime_helpers_01 import shared_parse_optional_int_d6d574f3 as _parse_optional_int
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_ab9b1f3a as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event


# === p2_b2_45_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

PRISONERS_DILEMMA_ORACLE_ID = "fecbbc79-2f74-46b3-a049-45736f904f58"
PRISONERS_DILEMMA_NAME = "Prisoner's Dilemma"
PRISONERS_DILEMMA_CAPABILITY = "spell.prisoners_dilemma.secret_silence_or_snitch_damage"
PRISONERS_DILEMMA_TEMPLATE_ID = "p2-b2-45-prisoners-dilemma-resolve-v1"
PRISONERS_DILEMMA_OP = "p2_b2_45_prisoners_dilemma_secret_choice"
PRISONERS_DILEMMA_HANDLER_ID = "choice.p2_b2_45.prisoners_dilemma_secret_choice.v1"
PRISONERS_DILEMMA_REVEAL_EVENT = "p2.b2_45.prisoners_dilemma.choices_revealed"
PRISONERS_DILEMMA_CHOICES: tuple[str, ...] = ("silence", "snitch")
PRISONERS_DILEMMA_DEPS: tuple[str, ...] = (
    "casting.flashback.fixed_mana",
    "damage.batch.fixed_set",
)

THE_FIVE_DOCTORS_ORACLE_ID = "dbdd93d2-f2c6-43f9-93e6-2185c7df83bc"
THE_FIVE_DOCTORS_NAME = "The Five Doctors"
THE_FIVE_DOCTORS_CAPABILITY = "spell.the_five_doctors.kicker_search_doctor_hand_or_battlefield"
THE_FIVE_DOCTORS_TEMPLATE_ID = "p2-b2-46-the-five-doctors-resolve-v1"
THE_FIVE_DOCTORS_OP = "p2_b2_46_the_five_doctors_search"
THE_FIVE_DOCTORS_HANDLER_ID = "choice.p2_b2_46.the_five_doctors_search.v1"
THE_FIVE_DOCTORS_REVEAL_EVENT = "p2.b2_46.the_five_doctors.cards_revealed"
THE_FIVE_DOCTORS_DEPS: tuple[str, ...] = (
    "casting.kicker.fixed_mana",
)

P2_B2_45_ORACLE_IDS: dict[str, str] = {
    PRISONERS_DILEMMA_NAME: PRISONERS_DILEMMA_ORACLE_ID,
    THE_FIVE_DOCTORS_NAME: THE_FIVE_DOCTORS_ORACLE_ID,
}

P2_B2_45_OPS: frozenset[str] = frozenset(
    {
        PRISONERS_DILEMMA_OP,
        THE_FIVE_DOCTORS_OP,
    }
)


# ---------------------------------------------------------------------------
# Shared helper: Doctor subtype check (ruling 69546)
# ---------------------------------------------------------------------------

def is_doctor_card_row(row: Any) -> bool:
    """Return True iff ``row`` is a non-token card with the Doctor creature type.

    Per Scryfall ruling 69546: The Five Doctors finds any card with the Doctor
    creature type, NOT cards with the word "Doctor" in the name.
    """
    if row is None or getattr(row, "token", False):
        return False
    raw_subtypes = getattr(row, "subtypes", None)
    if raw_subtypes:
        if any(str(s).casefold() == "doctor" for s in raw_subtypes):
            return True
    type_line = getattr(row, "type_line", "") or ""
    if type_line:
        _, parsed_subtypes, _ = type_parts(str(type_line))
        return any(s.casefold() == "doctor" for s in parsed_subtypes)
    return False


def is_doctor_card_instance(sink: Any, card: Any) -> bool:
    """Return True iff ``card`` (a live ``CardInstance``) has the Doctor subtype."""
    if card is None or getattr(card, "token", False):
        return False
    data = sink._effective_card_data(card)
    type_line = str(data.get("type_line") or "")
    _, parsed_subtypes, _ = sink._type_parts(type_line)
    return any(s.casefold() == "doctor" for s in parsed_subtypes)


def _active_opponent_order(host: Any, caster: str) -> tuple[str, ...]:
    seats = tuple(host.state.turn_order)
    if caster not in seats:
        raise SemanticNodeError(f"Caster {caster!r} is not in turn order")
    ordered = apnap_order(seats, caster)
    active = set(host.active_seats)
    return tuple(seat for seat in ordered if seat != caster and seat in active)


def _item_is_kicked(item: Any) -> bool:
    context = getattr(item, "context", None) or {}
    if context.get(KICKER_ANNOTATION) is True or context.get("kicked") is True:
        return True
    cast_options = context.get("cast_options")
    if isinstance(cast_options, Mapping) and cast_options.get("kicked") is True:
        return True
    return False


# ---------------------------------------------------------------------------
# Intent: The Five Doctors — reveal, move to hand or battlefield, shuffle
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheFiveDoctorsMoveIntent:
    actor: str
    stack_ref: str
    selected_refs: tuple[str, ...]
    expected_logical_ids: FrozenMap
    kicked: bool
    searched_library: bool
    reason: str = "The Five Doctors"


P2_B2_45_INTENT_TYPES: tuple[type, ...] = (TheFiveDoctorsMoveIntent,)
P2_B2_45_HANDLERS: tuple[Any, ...] = ()


def execute_the_five_doctors_move_intent(sink: Any, intent: TheFiveDoctorsMoveIntent) -> tuple[str, tuple[str, ...]]:
    """Execute The Five Doctors resolution atomically.

    Validates each chosen ref is in controller's library or graveyard, matches
    its expected ``logical_object_id``, and has the Doctor subtype. Reveals
    chosen cards, moves them to battlefield (if kicked) or hand (otherwise),
    and shuffles controller's library if the library was searched.
    """
    actor = intent.actor
    if actor not in sink.active_seats:
        raise SemanticNodeError(f"Player {actor!r} is not active")
    if len(intent.selected_refs) > 5:
        raise SemanticNodeError("The Five Doctors may select at most five Doctor cards")
    if len(set(intent.selected_refs)) != len(intent.selected_refs):
        raise SemanticNodeError("The Five Doctors selection contains duplicate card refs")

    validated_cards: list[tuple[str, str, str]] = []  # (ref, name, origin_zone)
    for ref in intent.selected_refs:
        card = next((c for c in sink.state.cards.values() if c.ref == ref), None)
        if card is None:
            raise SemanticNodeError(f"Selected Doctor card {ref!r} no longer exists")
        if card.owner != actor or card.zone not in {"library", "graveyard"}:
            raise SemanticNodeError(
                f"Selected card {ref!r} is not in {actor}'s library or graveyard"
            )
        expected_logical = intent.expected_logical_ids.get(ref)
        if expected_logical and card.logical_object_id != expected_logical:
            raise SemanticNodeError(
                f"Selected card {ref!r} changed incarnation before resolution"
            )
        if not is_doctor_card_instance(sink, card):
            raise SemanticNodeError(
                f"Selected card {ref!r} does not have the Doctor creature type"
            )
        card_name = str(getattr(card, "printed_name", None) or getattr(card, "name", None) or ref)
        validated_cards.append((ref, card_name, card.zone))

    destination = "battlefield" if intent.kicked else "hand"
    moved_refs: list[str] = []

    with sink.transaction():
        if validated_cards:
            names = [name for _, name, _ in validated_cards]
            sink.record_choice_intent(
                RecordChoiceIntent(
                    actor=actor,
                    event_code=THE_FIVE_DOCTORS_REVEAL_EVENT,
                    message=(
                        f"{actor} reveals {', '.join(names)} with The Five Doctors "
                        f"and puts them {'onto the battlefield' if intent.kicked else 'into their hand'}."
                    ),
                    details=FrozenMap(
                        {
                            "player": actor,
                            "kicked": bool(intent.kicked),
                            "destination": destination,
                            "cards": tuple(names),
                            "refs": tuple(ref for ref, _, _ in validated_cards),
                        }
                    ),
                    changed_object_refs=tuple(ref for ref, _, _ in validated_cards),
                    changed_players=(actor,),
                )
            )

        for ref, _, origin_zone in validated_cards:
            sink.move_object_intent(
                ZoneMoveIntent(
                    actor=actor,
                    object_ref=ref,
                    expected_zones=(origin_zone,),
                    destination=destination,
                    reason=(
                        "The Five Doctors (kicked) — put Doctor card onto the battlefield"
                        if intent.kicked
                        else "The Five Doctors — put Doctor card into hand"
                    ),
                    owned_only=True,
                    new_controller=actor if destination == "battlefield" else None,
                    tapped_policy="untapped" if destination == "battlefield" else "preserve",
                    semantic_events=True,
                )
            )
            moved_refs.append(ref)

        if intent.searched_library:
            sink.shuffle_library_intent(
                ShuffleLibraryIntent(
                    actor=actor,
                    player=actor,
                    reason="The Five Doctors — shuffle after searching your library",
                )
            )

    return actor, tuple(moved_refs)


def execute_p2_b2_45_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, TheFiveDoctorsMoveIntent):
        return execute_the_five_doctors_move_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b2_45 intent type: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b2_45_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> Mapping[str, Any] | None:
    """Bind resolving stack item facts for Prisoner's Dilemma and The Five Doctors."""
    op = raw_effect.get("op")
    if op == PRISONERS_DILEMMA_OP:
        if raw_effect.get("p2_b2_45_version") != 1:
            raise SemanticNodeError("Prisoner's Dilemma effect version must be 1")
        if "_caster" in raw_effect and "_order" in raw_effect and "_choices" in raw_effect:
            return raw_effect
        caster = item.controller
        if caster not in host.active_seats:
            return None
        opponents = _active_opponent_order(host, caster)
        all_silence_dmg = raw_effect.get("all_silence_damage", 4)
        all_snitch_dmg = raw_effect.get("all_snitch_damage", 8)
        mixed_silence_dmg = raw_effect.get("mixed_silence_damage", 12)
        if any(
            type(v) is not int or v < 0
            for v in (all_silence_dmg, all_snitch_dmg, mixed_silence_dmg)
        ):
            raise SemanticNodeError("Prisoner's Dilemma damage amounts must be non-negative ints")
        if not opponents:
            return None
        return FrozenMap(
            {
                "op": PRISONERS_DILEMMA_OP,
                "p2_b2_45_version": 1,
                "player": opponents[0],
                "all_silence_damage": all_silence_dmg,
                "all_snitch_damage": all_snitch_dmg,
                "mixed_silence_damage": mixed_silence_dmg,
                "_caster": caster,
                "_order": opponents,
                "_choices": (),
            }
        )

    if op == THE_FIVE_DOCTORS_OP:
        if raw_effect.get("p2_b2_45_version") != 1:
            raise SemanticNodeError("The Five Doctors effect version must be 1")
        controller = item.controller
        if controller not in host.active_seats:
            return None
        max_cards = raw_effect.get("max_cards", 5)
        if type(max_cards) is not int or max_cards < 1:
            raise SemanticNodeError("The Five Doctors max_cards must be a positive int")
        kicked = _item_is_kicked(item)
        return FrozenMap(
            {
                "op": THE_FIVE_DOCTORS_OP,
                "p2_b2_45_version": 1,
                "player": controller,
                "max_cards": max_cards,
                "required_subtype": "doctor",
                "_kicked": kicked,
                "_stack_ref": item.ref,
            }
        )

    return None


# === p2_b5_34_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THE_FANTASTIC_FOUR_ORACLE_ID = "a2281c99-3f45-441b-8e78-7f1f29bf1dcd"
THE_FANTASTIC_FOUR_NAME = "The Fantastic Four"
THE_FANTASTIC_FOUR_TEMPLATE_ID = "p2-b5-34-the-fantastic-four-v1"
THE_FANTASTIC_FOUR_OP = "p2_b5_34_the_fantastic_four"
THE_FANTASTIC_FOUR_HANDLER_ID = "choice.p2_b5_34.the_fantastic_four.v1"
THE_FANTASTIC_FOUR_CAPABILITY = "trigger.etb_or_cast_four.fantastic_four_modal_once_per_turn"
THE_FANTASTIC_FOUR_EVENT = "p2.b5_34.the_fantastic_four.resolved"
THE_FANTASTIC_FOUR_MODES_KEY = "p2_b5_34_fantastic_four_modes_chosen"
THE_FANTASTIC_FOUR_TRIGGER_NUMBER = 4
THE_FANTASTIC_FOUR_DAMAGE = 3
THE_FANTASTIC_FOUR_COUNTERS = 2

FF_MODE_WALL_TOKEN = "create_wall_token"
FF_MODE_DAMAGE_OPPONENTS = "damage_each_opponent"
FF_MODE_COUNTERS = "counters_on_creature"
FF_MODE_DRAW = "draw_card"
THE_FANTASTIC_FOUR_MODES: tuple[str, ...] = (
    FF_MODE_WALL_TOKEN,
    FF_MODE_DAMAGE_OPPONENTS,
    FF_MODE_COUNTERS,
    FF_MODE_DRAW,
)

TOO_EVIL_TO_STAY_DEAD_ORACLE_ID = "e50fecff-8872-42f5-8882-41ad13d9d1ae"
TOO_EVIL_TO_STAY_DEAD_NAME = "Too Evil to Stay Dead"
TOO_EVIL_TO_STAY_DEAD_THRESHOLD = 4
TOO_EVIL_TO_STAY_DEAD_MAX_MV = 4

TOO_EVIL_TO_STAY_DEAD_KEYWORD_TEMPLATE_ID = "p2-b5-34-too-evil-to-stay-dead-keyword-v1"
TOO_EVIL_TO_STAY_DEAD_TEMPLATE_ID = "p2-b5-34-too-evil-to-stay-dead-v1"
TOO_EVIL_TO_STAY_DEAD_KEYWORD_OP = "p2_b5_34_too_evil_to_stay_dead_keyword"
TOO_EVIL_TO_STAY_DEAD_OP = "p2_b5_34_too_evil_to_stay_dead"
TOO_EVIL_TO_STAY_DEAD_KEYWORD_HANDLER_ID = "choice.p2_b5_34.too_evil_to_stay_dead_keyword.v1"
TOO_EVIL_TO_STAY_DEAD_HANDLER_ID = "choice.p2_b5_34.too_evil_to_stay_dead.v1"
TOO_EVIL_TO_STAY_DEAD_CAPABILITY = "spell.too_evil_to_stay_dead.reanimate_mv4_or_teamwork_any"
TOO_EVIL_TO_STAY_DEAD_EVENT = "p2.b5_34.too_evil_to_stay_dead.resolved"
TEAMWORK_KEYWORD_CAPABILITY = "keyword.teamwork.additional_tap_cost"

P2_B5_34_ORACLE_IDS: dict[str, str] = {
    THE_FANTASTIC_FOUR_NAME: THE_FANTASTIC_FOUR_ORACLE_ID,
    TOO_EVIL_TO_STAY_DEAD_NAME: TOO_EVIL_TO_STAY_DEAD_ORACLE_ID,
}

P2_B5_34_OPS: frozenset[str] = frozenset(
    {
        THE_FANTASTIC_FOUR_OP,
        TOO_EVIL_TO_STAY_DEAD_KEYWORD_OP,
        TOO_EVIL_TO_STAY_DEAD_OP,
    }
)

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------















def _card_is_creature(host_or_query: Any, card: Any) -> bool:
    return _card_has_type(host_or_query, card, "creature")




def _numeric_stat(host_or_query: Any, card: Any, stat: str) -> int:
    stat_fn = getattr(host_or_query, "_numeric_stat", None)
    if callable(stat_fn):
        return int(stat_fn(card.object_id, stat))
    data = _effective_card_data(host_or_query, card)
    base = _parse_optional_int(data.get(stat)) or 0
    counters = getattr(card, "counters", None) or {}
    plus = int(counters.get("+1/+1", 0) or 0)
    minus = int(counters.get("-1/-1", 0) or 0)
    return base + plus - minus


def _numeric_power(host_or_query: Any, card: Any) -> int:
    return _numeric_stat(host_or_query, card, "power")


def _numeric_toughness(host_or_query: Any, card: Any) -> int:
    return _numeric_stat(host_or_query, card, "toughness")


def _parse_mana_value_from_cost(mana_cost: str) -> int:
    total = 0
    for token in _MANA_SYMBOL_RE.findall(mana_cost or ""):
        sym = token.strip().upper()
        if sym.isdigit():
            total += int(sym)
        elif sym in ("X", "Y", "Z"):
            total += 0
        elif "/" in sym:
            parts = sym.split("/")
            if parts[0].isdigit():
                total += int(parts[0])
            else:
                total += 1
        else:
            total += 1
    return total


def _mana_value(host_or_query: Any, card: Any) -> int:
    data = _effective_card_data(host_or_query, card)
    raw_mv = data.get("mana_value")
    if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
        return int(raw_mv)
    cost = str(data.get("mana_cost") or "")
    if cost:
        return _parse_mana_value_from_cost(cost)
    return 0






def _opponent_seats_apnap(state: Any, controller: str) -> tuple[str, ...]:
    turn_order = tuple(getattr(state, "turn_order", ()) or ())
    if not turn_order:
        turn_order = tuple(getattr(state, "players", {}).keys())
    active = str(getattr(state, "active_player", None) or controller)
    ordered = apnap_order(turn_order, active) if turn_order else ()
    players = getattr(state, "players", {}) or {}
    opponents: list[str] = []
    for seat in ordered:
        if seat == controller:
            continue
        p = players.get(seat)
        if p is not None and bool(getattr(p, "in_game", True)):
            opponents.append(seat)
    return tuple(opponents)


class _TeamworkReadHostAdapter:
    """Minimal read-view adapter so :meth:`TeamworkDeclaration.payment` works
    uniformly with both full engine hosts and lightweight test sinks."""

    def __init__(self, host_or_query: Any) -> None:
        self._inner = host_or_query
        self.state = _resolve_state(host_or_query)
        self.card_db = getattr(host_or_query, "card_db", None)

    def _effective_card_data(self, card: Any) -> dict[str, Any]:
        return _effective_card_data(self._inner, card)

    def _type_parts(self, type_line: str) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        types, subtypes, supertypes = type_parts(type_line)
        return tuple(types), tuple(subtypes), tuple(supertypes)

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = (getattr(self.state, "cards", None) or {}).get(object_id)
        if card is None:
            return 0
        if stat == "power":
            return _numeric_power(self._inner, card)
        if stat == "toughness":
            return _numeric_toughness(self._inner, card)
        return 0


def _move_card_to_battlefield(sink: Any, card: Any, controller: str) -> bool:
    """Move ``card`` to the battlefield under ``controller`` (lazily using ``ZoneTransitionOwner``)."""
    state = _resolve_state(sink)
    object_id = str(getattr(card, "object_id", "") or "")
    if not object_id:
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        owner = ZoneTransitionOwner(sink)
        owner.move_card(object_id, "battlefield", controller=controller)
        return True
    except Exception:
        pass
    mover = getattr(sink, "move_card", None)
    if callable(mover):
        try:
            mover(object_id, "battlefield", controller=controller)
            return True
        except Exception:
            pass
    for player in getattr(state, "players", {}).values():
        for zone_cards in player.zones.values():
            if object_id in zone_cards:
                zone_cards.remove(object_id)
    dest_player = getattr(state, "players", {}).get(controller)
    if dest_player is not None:
        dest_player.zones.setdefault("battlefield", []).append(object_id)
    card.zone = "battlefield"
    card.controller = controller
    return True


# ---------------------------------------------------------------------------
# The Fantastic Four helpers
# ---------------------------------------------------------------------------

def spell_matches_fantastic_four(host_or_query: Any, spell_card: Any) -> bool:
    """Return True if ``spell_card`` has power, toughness, or mana value 4."""
    if spell_card is None:
        return False
    if _mana_value(host_or_query, spell_card) == THE_FANTASTIC_FOUR_TRIGGER_NUMBER:
        return True
    data = _effective_card_data(host_or_query, spell_card)
    power = _parse_optional_int(data.get("power"))
    if power is not None and power == THE_FANTASTIC_FOUR_TRIGGER_NUMBER:
        return True
    toughness = _parse_optional_int(data.get("toughness"))
    if toughness is not None and toughness == THE_FANTASTIC_FOUR_TRIGGER_NUMBER:
        return True
    return False


def chosen_modes_this_turn(
    host_or_query: Any,
    seat: str,
    source_ref: str,
    turn_sequence: int,
) -> tuple[str, ...]:
    """Return modes already chosen this turn for ``source_ref`` by ``seat``."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    stats = getattr(player, "stats", None) or {}
    entries = stats.get(THE_FANTASTIC_FOUR_MODES_KEY)
    if not isinstance(entries, list):
        return ()
    seen: list[str] = []
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if (
            entry.get("turn_sequence") == turn_sequence
            and (not source_ref or entry.get("source_ref") == source_ref)
        ):
            mode = str(entry.get("mode") or "")
            if mode in THE_FANTASTIC_FOUR_MODES and mode not in seen:
                seen.append(mode)
    return tuple(seen)


def legal_fantastic_four_modes(
    host_or_query: Any,
    seat: str,
    source_ref: str,
    turn_sequence: int,
) -> tuple[str, ...]:
    """Return modes that haven't been chosen this turn for ``source_ref``."""
    chosen = set(chosen_modes_this_turn(host_or_query, seat, source_ref, turn_sequence))
    return tuple(m for m in THE_FANTASTIC_FOUR_MODES if m not in chosen)


def record_fantastic_four_mode(
    state: Any,
    seat: str,
    source_ref: str,
    turn_sequence: int,
    mode: str,
) -> None:
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return
    entries = _ensure_stats_list(player, THE_FANTASTIC_FOUR_MODES_KEY)
    if not any(
        e.get("turn_sequence") == turn_sequence
        and e.get("source_ref") == source_ref
        and e.get("mode") == mode
        for e in entries
    ):
        entries.append(
            {
                "turn_sequence": turn_sequence,
                "source_ref": source_ref,
                "mode": mode,
            }
        )


def legal_battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and _card_is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def _create_wall_token(sink: Any, controller: str) -> str:
    """Create a 0/4 colorless Wall creature token with defender under ``controller``."""
    from ..entity_models import CardInstance

    state = _resolve_state(sink)
    cards = getattr(state, "cards", None)
    if not isinstance(cards, dict):
        return ""
    seq = len(cards) + 1
    while str(f"tok_wall_{seq}") in cards:
        seq += 1
    oid = f"tok_wall_{seq}"
    ref = f"wall_token_{seq}"
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id="",
        printed_name="Wall",
        marked_damage=0,
        annotations={
            "is_token": True,
            "type_line": "Token Creature — Wall",
            "power": "0",
            "toughness": "4",
            "colors": [],
            "keywords": ["Defender"],
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
    )
    if hasattr(token, "is_token"):
        try:
            token.is_token = True
        except Exception:
            pass
    cards[oid] = token
    player = getattr(state, "players", {}).get(controller)
    if player is not None:
        player.zones.setdefault("battlefield", []).append(oid)
    return ref


# ---------------------------------------------------------------------------
# Too Evil to Stay Dead & Teamwork helpers
# ---------------------------------------------------------------------------

def legal_reanimate_targets(
    host_or_query: Any,
    seat: str,
    *,
    used_teamwork: bool = False,
) -> tuple[str, ...]:
    """Return sorted refs of creature cards in ``seat``'s graveyard matching MV constraint."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("graveyard", ()):
        card = cards.get(oid)
        if card is None:
            continue
        if not _card_is_creature(host_or_query, card):
            continue
        if not used_teamwork and _mana_value(host_or_query, card) > TOO_EVIL_TO_STAY_DEAD_MAX_MV:
            continue
        refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def legal_teamwork_tap_candidates(
    host_or_query: Any,
    seat: str,
    source_ref: str = "",
) -> tuple[str, ...]:
    """Return sorted refs of untapped creatures controlled by ``seat`` excluding source."""
    state = _resolve_state(host_or_query)
    player = getattr(state, "players", {}).get(seat)
    if player is None:
        return ()
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if card is None:
            continue
        if source_ref and str(getattr(card, "ref", "")) == source_ref:
            continue
        if bool(getattr(card, "tapped", False)):
            continue
        if getattr(card, "controller", None) != seat:
            continue
        if _card_is_creature(host_or_query, card):
            refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def build_teamwork_declaration(
    host_or_query: Any,
    seat: str,
    threshold: int,
    selected_refs: Sequence[str] = (),
) -> Any:
    """Construct a :class:`TeamworkDeclaration` from chosen creature refs."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    cleaned = tuple(str(r) for r in selected_refs if r)
    if not cleaned:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    for ref in cleaned:
        card = _card_by_object_id_or_ref(host_or_query, ref)
        if card is None:
            raise ValueError(f"Unknown teamwork creature: {ref}")
        identities.append(
            FixedTapCostCandidate(
                object_id=str(card.object_id),
                object_ref=str(card.ref),
                logical_object_id=str(getattr(card, "logical_object_id", None) or card.object_id),
            )
        )
    return TeamworkDeclaration(threshold=threshold, declared=True, identities=tuple(identities))


def validate_teamwork_payment(
    host_or_query: Any,
    seat: str,
    source: Any,
    declaration: Any,
) -> tuple[Any, ...]:
    """Validate teamwork payment through :meth:`TeamworkDeclaration.payment`."""
    if not declaration.declared:
        return ()
    adapter = (
        host_or_query
        if callable(getattr(host_or_query, "_effective_card_data", None))
        and callable(getattr(host_or_query, "_type_parts", None))
        and callable(getattr(host_or_query, "_numeric_stat", None))
        else _TeamworkReadHostAdapter(host_or_query)
    )
    return declaration.payment(adapter, seat, source)


def _extract_teamwork_context(
    item: Any,
    raw_effect: Mapping[str, Any],
    threshold: int,
) -> tuple[bool, tuple[str, ...], bool]:
    """Read (used_teamwork, teamwork_refs_or_ids, teamwork_already_paid) from stack item/effect."""
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    ctx = getattr(item, "context", None) if item is not None else None
    sources: list[Mapping[str, Any]] = [raw_effect]
    if isinstance(ctx, Mapping):
        sources.append(ctx)

    used_teamwork = False
    teamwork_refs: tuple[str, ...] = ()
    already_paid = False
    for src in sources:
        decl = src.get("teamwork_declaration")
        if isinstance(decl, TeamworkDeclaration):
            if decl.threshold != threshold:
                raise SemanticNodeError(
                    f"TeamworkDeclaration threshold mismatch: expected {threshold}, got {decl.threshold}"
                )
            used_teamwork = decl.declared
            teamwork_refs = tuple(row.object_id for row in decl.identities)
            already_paid = bool(src.get("teamwork_already_paid", False))
            return used_teamwork, teamwork_refs, already_paid
        if "used_teamwork" in src:
            used_teamwork = bool(src["used_teamwork"])
        if "teamwork_refs" in src and src["teamwork_refs"]:
            teamwork_refs = tuple(str(r) for r in src["teamwork_refs"] if r)
        if "teamwork_already_paid" in src:
            already_paid = bool(src["teamwork_already_paid"])
    return used_teamwork, teamwork_refs, already_paid


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TheFantasticFourIntent:
    source_ref: str
    controller: str
    mode: str
    target_ref: str = ""
    trigger_kind: str = "etb"
    trigger_spell_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class TooEvilToStayDeadIntent:
    source_ref: str
    controller: str
    target_ref: str = ""
    teamwork_threshold: int = TOO_EVIL_TO_STAY_DEAD_THRESHOLD
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    teamwork_already_paid: bool = False
    turn_sequence: int = 0


P2_B5_34_INTENT_TYPES = (
    TheFantasticFourIntent,
    TooEvilToStayDeadIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b5_34_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_34_OPS:
        return None
    controller = str(getattr(item, "controller", "") or raw_effect.get("player") or "")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    state = _resolve_state(host)
    source_card = (getattr(state, "cards", None) or {}).get(source_oid)
    source_ref = str(getattr(source_card, "ref", "") or raw_effect.get("source_ref") or source_oid)
    turn_seq = _current_turn_sequence(host)

    if op == THE_FANTASTIC_FOUR_OP:
        ctx = getattr(item, "context", None) if item is not None else None
        trigger_kind = str(
            raw_effect.get("trigger_kind")
            or (ctx.get("trigger_kind") if isinstance(ctx, Mapping) else "")
            or "etb"
        )
        trigger_spell_ref = str(
            raw_effect.get("trigger_spell_ref")
            or (ctx.get("trigger_spell_ref") if isinstance(ctx, Mapping) else "")
            or ""
        )
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "trigger_kind": trigger_kind,
            "trigger_spell_ref": trigger_spell_ref,
            "legal_modes": list(legal_fantastic_four_modes(host, controller, source_ref, turn_seq)),
            "legal_creature_refs": list(legal_battlefield_creature_refs(host)),
            "turn_sequence": turn_seq,
        }

    if op == TOO_EVIL_TO_STAY_DEAD_KEYWORD_OP:
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "threshold": int(raw_effect.get("threshold", TOO_EVIL_TO_STAY_DEAD_THRESHOLD)),
            "turn_sequence": turn_seq,
        }

    if op == TOO_EVIL_TO_STAY_DEAD_OP:
        used_teamwork, teamwork_refs, already_paid = _extract_teamwork_context(
            item, raw_effect, TOO_EVIL_TO_STAY_DEAD_THRESHOLD
        )
        return {
            **dict(raw_effect),
            "op": op,
            "source_ref": source_ref,
            "controller": controller,
            "threshold": TOO_EVIL_TO_STAY_DEAD_THRESHOLD,
            "used_teamwork": used_teamwork,
            "teamwork_refs": list(teamwork_refs),
            "teamwork_already_paid": already_paid,
            "legal_target_refs": list(
                legal_reanimate_targets(host, controller, used_teamwork=used_teamwork)
            ),
            "legal_teamwork_refs": list(legal_teamwork_tap_candidates(host, controller, source_ref)),
            "turn_sequence": turn_seq,
        }

    return None


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_the_fantastic_four(
    sink: Any,
    intent: TheFantasticFourIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller

    if intent.trigger_kind == "cast" and intent.trigger_spell_ref:
        spell_card = _card_by_object_id_or_ref(sink, intent.trigger_spell_ref)
        if spell_card is not None and not spell_matches_fantastic_four(sink, spell_card):
            details = {
                "source_ref": intent.source_ref,
                "controller": actor,
                "mode": intent.mode,
                "triggered": False,
                "reason": "spell_did_not_match_four",
                "trigger_kind": intent.trigger_kind,
                "trigger_spell_ref": intent.trigger_spell_ref,
                "turn_sequence": intent.turn_sequence,
            }
            _log_event(
                sink,
                actor,
                THE_FANTASTIC_FOUR_EVENT,
                f"{THE_FANTASTIC_FOUR_NAME}: spell {intent.trigger_spell_ref} did not match 4",
                details,
            )
            return actor, details

    already_chosen = set(
        chosen_modes_this_turn(sink, actor, intent.source_ref, intent.turn_sequence)
    )
    if intent.mode not in THE_FANTASTIC_FOUR_MODES or intent.mode in already_chosen:
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "mode": intent.mode,
            "triggered": False,
            "reason": "mode_unavailable_this_turn",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            THE_FANTASTIC_FOUR_EVENT,
            f"{THE_FANTASTIC_FOUR_NAME}: mode {intent.mode} already chosen this turn",
            details,
        )
        return actor, details

    record_fantastic_four_mode(state, actor, intent.source_ref, intent.turn_sequence, intent.mode)

    token_ref = ""
    damaged_opponents: list[str] = []
    counter_target_ref = ""
    drew_card_ref = ""

    if intent.mode == FF_MODE_WALL_TOKEN:
        token_ref = _create_wall_token(sink, actor)

    elif intent.mode == FF_MODE_DAMAGE_OPPONENTS:
        players = getattr(state, "players", {}) or {}
        for opp_seat in _opponent_seats_apnap(state, actor):
            opp = players.get(opp_seat)
            if opp is not None:
                opp.life = int(getattr(opp, "life", 40)) - THE_FANTASTIC_FOUR_DAMAGE
                damaged_opponents.append(opp_seat)

    elif intent.mode == FF_MODE_COUNTERS:
        target = _card_by_object_id_or_ref(sink, intent.target_ref)
        if (
            target is not None
            and getattr(target, "zone", None) == "battlefield"
            and _card_is_creature(sink, target)
        ):
            counters = getattr(target, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                target.counters = counters
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + THE_FANTASTIC_FOUR_COUNTERS
            counter_target_ref = str(target.ref)

    elif intent.mode == FF_MODE_DRAW:
        player = getattr(state, "players", {}).get(actor)
        if player is not None:
            library = player.zones.get("library", [])
            if library:
                top_oid = library.pop(0)
                top_card = (getattr(state, "cards", None) or {}).get(top_oid)
                if top_card is not None:
                    top_card.zone = "hand"
                    top_card.controller = actor
                    player.zones.setdefault("hand", []).append(top_oid)
                    drew_card_ref = str(top_card.ref)

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "mode": intent.mode,
        "triggered": True,
        "trigger_kind": intent.trigger_kind,
        "trigger_spell_ref": intent.trigger_spell_ref,
        "token_ref": token_ref,
        "damaged_opponents": damaged_opponents,
        "counter_target_ref": counter_target_ref,
        "drew_card_ref": drew_card_ref,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        THE_FANTASTIC_FOUR_EVENT,
        f"{THE_FANTASTIC_FOUR_NAME}: resolved mode {intent.mode}",
        details,
    )
    return actor, details


def _execute_too_evil_to_stay_dead(
    sink: Any,
    intent: TooEvilToStayDeadIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.controller
    source_card = _card_by_object_id_or_ref(sink, intent.source_ref)

    tapped_refs: list[str] = []
    if intent.used_teamwork and not intent.teamwork_already_paid and intent.teamwork_refs:
        decl = build_teamwork_declaration(sink, actor, intent.teamwork_threshold, intent.teamwork_refs)
        selected = validate_teamwork_payment(sink, actor, source_card, decl)
        for creature in selected:
            creature.tapped = True
            tapped_refs.append(str(creature.ref))

    reanimated_ref = ""
    fizzled = False
    if intent.target_ref:
        target = _card_by_object_id_or_ref(sink, intent.target_ref)
        in_own_gy = (
            target is not None
            and getattr(target, "zone", None) == "graveyard"
            and _card_owner(target) == actor
        )
        is_creature = in_own_gy and _card_is_creature(sink, target)
        mv_ok = is_creature and (
            intent.used_teamwork or _mana_value(sink, target) <= TOO_EVIL_TO_STAY_DEAD_MAX_MV
        )
        if mv_ok and _move_card_to_battlefield(sink, target, actor):
            reanimated_ref = str(target.ref)
        else:
            fizzled = True
    else:
        fizzled = True

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_ref": intent.target_ref,
        "reanimated_ref": reanimated_ref,
        "used_teamwork": intent.used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "fizzled": fizzled,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TOO_EVIL_TO_STAY_DEAD_EVENT,
        f"{TOO_EVIL_TO_STAY_DEAD_NAME}: returned {reanimated_ref or 'nothing'} to battlefield",
        details,
    )
    return actor, details


def execute_p2_b5_34_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TheFantasticFourIntent):
        return _execute_the_fantastic_four(sink, intent)
    if isinstance(intent, TooEvilToStayDeadIntent):
        return _execute_too_evil_to_stay_dead(sink, intent)
    raise TypeError(f"Unsupported p2_b5_34 intent: {type(intent).__name__}")


__all__ = [
    "P2_B2_45_HANDLERS",
    "P2_B2_45_INTENT_TYPES",
    "P2_B2_45_OPS",
    "P2_B2_45_ORACLE_IDS",
    "PRISONERS_DILEMMA_CAPABILITY",
    "PRISONERS_DILEMMA_CHOICES",
    "PRISONERS_DILEMMA_DEPS",
    "PRISONERS_DILEMMA_HANDLER_ID",
    "PRISONERS_DILEMMA_NAME",
    "PRISONERS_DILEMMA_OP",
    "PRISONERS_DILEMMA_ORACLE_ID",
    "PRISONERS_DILEMMA_REVEAL_EVENT",
    "PRISONERS_DILEMMA_TEMPLATE_ID",
    "THE_FIVE_DOCTORS_CAPABILITY",
    "THE_FIVE_DOCTORS_DEPS",
    "THE_FIVE_DOCTORS_HANDLER_ID",
    "THE_FIVE_DOCTORS_NAME",
    "THE_FIVE_DOCTORS_OP",
    "THE_FIVE_DOCTORS_ORACLE_ID",
    "THE_FIVE_DOCTORS_REVEAL_EVENT",
    "THE_FIVE_DOCTORS_TEMPLATE_ID",
    "TheFiveDoctorsMoveIntent",
    "bind_p2_b2_45_effect",
    "execute_p2_b2_45_intent",
    "execute_the_five_doctors_move_intent",
    "is_doctor_card_instance",
    "is_doctor_card_row",
]
