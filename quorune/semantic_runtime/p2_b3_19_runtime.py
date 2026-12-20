"""Stage B semantic runtime for P2 Bundle ``p2-b3-19`` (``p2-sb-79``).

Cards wired end-to-end:
1. Travel Through Caradhras (``2d47a98b-5700-4096-b080-32df4d79910c``)
   - ``{5}{G}`` Sorcery
   - ``Council's dilemma — Starting with you, each player votes for Redhorn Pass
      or Mines of Moria. For each Redhorn Pass vote, search your library for a
      basic land card and put it onto the battlefield tapped. If you search your
      library this way, shuffle. For each Mines of Moria vote, return a card
      from your graveyard to your hand.``
   - ``Exile Travel Through Caradhras.``
   - CR 701.38 / 701.19 / 701.20 / 608.2 / 406.

2. Azor's Gateway // Sanctum of the Sun (``c0cbb347-b060-43ce-a9c5-8c835be3cf1b``)
   - Front (Azor's Gateway, ``{2}``, Legendary Artifact):
     ``{1}, {T}: Draw a card, then exile a card from your hand. If cards with
       five or more different mana values are exiled with Azor's Gateway, you
       gain 5 life, untap Azor's Gateway, and transform it.``
   - Back (Sanctum of the Sun, Legendary Land):
     ``{T}: Add X mana of any one color, where X is your life total.``
   - CR 602 / 605.1a / 607.2a / 701.28 / 121 / 106.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..rules.p2_common import apnap_order, non_empty_str
from .context import ReadOnlyHandlerContext, SemanticNodeError

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

TRAVEL_THROUGH_CARADHRAS_NAME = "Travel Through Caradhras"
TRAVEL_THROUGH_CARADHRAS_ORACLE_ID = "2d47a98b-5700-4096-b080-32df4d79910c"
TRAVEL_THROUGH_CARADHRAS_VOTE_TEMPLATE_ID = "p2-b3-19-travel-through-caradhras-vote-v1"
TRAVEL_THROUGH_CARADHRAS_EXILE_TEMPLATE_ID = "p2-b3-19-travel-through-caradhras-exile-v1"
TRAVEL_THROUGH_CARADHRAS_VOTE_OP = "p2_b3_19_travel_through_caradhras_vote"
TRAVEL_THROUGH_CARADHRAS_EXILE_OP = "p2_b3_19_travel_through_caradhras_exile"
TRAVEL_THROUGH_CARADHRAS_VOTE_HANDLER_ID = "choice.p2-b3-19.travel-through-caradhras-vote.v1"
TRAVEL_THROUGH_CARADHRAS_VOTE_CAPABILITY = "spell.travel_through_caradhras.councils_dilemma_vote"
TRAVEL_THROUGH_CARADHRAS_EXILE_CAPABILITY = "spell.travel_through_caradhras.exile_self"
TRAVEL_THROUGH_CARADHRAS_VOTE_OPTIONS: tuple[str, str] = ("redhorn_pass", "mines_of_moria")
TRAVEL_THROUGH_CARADHRAS_VOTE_DEPS: tuple[str, ...] = (
    TRAVEL_THROUGH_CARADHRAS_VOTE_CAPABILITY,
    "trigger.placement.apnap",
)
TRAVEL_THROUGH_CARADHRAS_EXILE_DEPS: tuple[str, ...] = (
    TRAVEL_THROUGH_CARADHRAS_EXILE_CAPABILITY,
)

AZORS_GATEWAY_NAME = "Azor's Gateway"
AZORS_GATEWAY_FULL_NAME = "Azor's Gateway // Sanctum of the Sun"
AZORS_GATEWAY_ORACLE_ID = "c0cbb347-b060-43ce-a9c5-8c835be3cf1b"
AZORS_GATEWAY_TEMPLATE_ID = "p2-b3-19-azors-gateway-activate-v1"
AZORS_GATEWAY_OP = "p2_b3_19_azors_gateway_activate"
AZORS_GATEWAY_HANDLER_ID = "choice.p2-b3-19.azors-gateway-activate.v1"
AZORS_GATEWAY_CAPABILITY = "activated.azors_gateway.draw_exile_transform"
AZORS_GATEWAY_EXILE_LINK_KEY = "azors_gateway_exiled_by"
AZORS_GATEWAY_DEPS: tuple[str, ...] = (
    AZORS_GATEWAY_CAPABILITY,
    "zone.draw.library_to_hand",
    "life.change.effect",
    "permanent.untap.effect",
)

SANCTUM_OF_THE_SUN_NAME = "Sanctum of the Sun"
SANCTUM_OF_THE_SUN_TEMPLATE_ID = "p2-b3-19-sanctum-of-the-sun-mana-v1"
SANCTUM_OF_THE_SUN_OP = "p2_b3_19_sanctum_of_the_sun_mana"
SANCTUM_OF_THE_SUN_HANDLER_ID = "choice.p2-b3-19.sanctum-of-the-sun-mana.v1"
SANCTUM_OF_THE_SUN_CAPABILITY = "mana.activated.sanctum_of_the_sun_life_mana"
SANCTUM_OF_THE_SUN_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")
SANCTUM_OF_THE_SUN_DEPS: tuple[str, ...] = (
    SANCTUM_OF_THE_SUN_CAPABILITY,
    "mana.activated.fixed_output",
)

P2_B3_19_OPS: frozenset[str] = frozenset({
    TRAVEL_THROUGH_CARADHRAS_VOTE_OP,
    TRAVEL_THROUGH_CARADHRAS_EXILE_OP,
    AZORS_GATEWAY_OP,
    SANCTUM_OF_THE_SUN_OP,
})

P2_B3_19_CAPABILITIES: tuple[str, ...] = (
    TRAVEL_THROUGH_CARADHRAS_VOTE_CAPABILITY,
    TRAVEL_THROUGH_CARADHRAS_EXILE_CAPABILITY,
    AZORS_GATEWAY_CAPABILITY,
    SANCTUM_OF_THE_SUN_CAPABILITY,
)

# ---------------------------------------------------------------------------
# Pure rules helpers
# ---------------------------------------------------------------------------


def _card_record(card_db: Any, card: Any) -> Any | None:
    if card_db is None or getattr(card, "is_token", False):
        return None
    oid = getattr(card, "oracle_id", None)
    if oid and hasattr(card_db, "lookup_by_oracle_id"):
        try:
            rec = card_db.lookup_by_oracle_id(str(oid))
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name and hasattr(card_db, "lookup"):
        try:
            return card_db.lookup(str(name))
        except Exception:
            return None
    return None


def is_basic_land_card(card_db: Any, card: Any) -> bool:
    """Return True if ``card`` is a basic land card (CR 205.4c)."""
    chars = getattr(card, "characteristics", None) or {}
    if isinstance(chars, Mapping):
        tl = str(chars.get("type_line") or "")
        if tl:
            types, _subs, supertypes = type_parts(tl)
            return (
                any(str(s).casefold() == "basic" for s in supertypes)
                and any(str(t).casefold() == "land" for t in types)
            )
    rec = _card_record(card_db, card)
    if rec is not None:
        tl = str(getattr(rec, "type_line", "") or "")
        if tl:
            types, _subs, supertypes = type_parts(tl)
            return (
                any(str(s).casefold() == "basic" for s in supertypes)
                and any(str(t).casefold() == "land" for t in types)
            )
    return False


def card_mana_value(card_db: Any, card: Any) -> int:
    """Return the integer mana value of a card (CR 202.3; lands have MV 0)."""
    chars = getattr(card, "characteristics", None) or {}
    if isinstance(chars, Mapping) and "mana_value" in chars and chars["mana_value"] is not None:
        try:
            return max(0, int(float(chars["mana_value"])))
        except (TypeError, ValueError):
            pass
    rec = _card_record(card_db, card)
    if rec is not None:
        mv = getattr(rec, "mana_value", None)
        if mv is not None:
            try:
                return max(0, int(float(mv)))
            except (TypeError, ValueError):
                pass
    return 0


def tally_caradhras_votes(ballots: Sequence[tuple[str, str]]) -> dict[str, int]:
    """Count Redhorn Pass and Mines of Moria votes from ``(seat, choice)`` ballots."""
    counts = {"redhorn_pass": 0, "mines_of_moria": 0}
    for _seat, choice in ballots:
        key = str(choice).strip().casefold()
        if key in counts:
            counts[key] += 1
    return counts


def distinct_exiled_mana_values(state: Any, card_db: Any, source_logical_object_id: str) -> frozenset[int]:
    """Return distinct mana values of cards currently in exile linked to ``source_logical_object_id``."""
    if not source_logical_object_id:
        return frozenset()
    mvs: set[int] = set()
    for card in state.cards.values():
        if getattr(card, "zone", None) != "exile":
            continue
        annotations = getattr(card, "annotations", None) or {}
        if annotations.get(AZORS_GATEWAY_EXILE_LINK_KEY) == source_logical_object_id:
            mvs.add(card_mana_value(card_db, card))
    return frozenset(mvs)


def _find_card_by_ref(state: Any, ref: str) -> Any | None:
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def _emit_event(
    sink: Any,
    kind: str,
    message: str,
    data: dict[str, Any],
    *,
    importance: int = 1,
    changed_players: Sequence[str] = (),
) -> None:
    append_event = getattr(sink, "_append_event", None)
    if callable(append_event):
        append_event(kind, message, data, importance=importance, changed_players=list(changed_players))
        return
    record_event = getattr(sink, "record_event", None)
    if callable(record_event):
        record_event(kind, message, data, importance=importance, changed_players=list(changed_players))


def _shuffle_library(sink: Any, player_id: str, reason: str) -> bool:
    shuffle = getattr(sink, "shuffle_library", None)
    if callable(shuffle):
        shuffle(player_id, reason=reason)
        return True
    player = sink.state.players.get(player_id)
    if player is None:
        return False
    lib = list(player.zones.get("library", ()))
    rng = getattr(sink, "rng", None) or getattr(sink.state, "rng", None)
    if rng is not None and hasattr(rng, "shuffle"):
        rng.shuffle(lib)
    else:
        import random

        seed = getattr(getattr(sink.state, "config", None), "seed", 0)
        random.Random((seed, player_id, len(getattr(sink.state, "events", ())))).shuffle(lib)
    player.zones["library"] = lib
    _emit_event(
        sink,
        "zone.shuffle",
        f"{player_id} shuffled their library.",
        {"player": player_id, "reason": reason},
        importance=1,
        changed_players=[player_id],
    )
    return True


def _draw_one_card(sink: Any, player_id: str, reason: str) -> str | None:
    draw = getattr(sink, "draw_cards", None)
    if callable(draw):
        try:
            drawn = draw(player_id, 1, reason=reason)
            if drawn:
                return str(drawn[0])
            return None
        except TypeError:
            pass
    player = sink.state.players.get(player_id)
    if player is None:
        return None
    library = player.zones.get("library")
    if not library:
        return None
    top_oid = library[0]
    card = sink.state.cards.get(top_oid)
    if card is None:
        return None
    sink.move_card(card.object_id, "hand", reason=reason, log=False)
    _emit_event(
        sink,
        "card.draw",
        f"{player_id} drew a card.",
        {"player": player_id, "card": card.ref, "reason": reason},
        importance=1,
        changed_players=[player_id],
    )
    return card.ref


def _gain_life(sink: Any, player_id: str, amount: int, reason: str) -> int:
    if amount <= 0:
        return 0
    gain = getattr(sink, "gain_life", None)
    if callable(gain):
        try:
            gain(player_id, amount, reason=reason)
            return amount
        except TypeError:
            pass
    player = sink.state.players.get(player_id)
    if player is None:
        return 0
    player.life += amount
    _emit_event(
        sink,
        "life.gain",
        f"{player_id} gained {amount} life.",
        {"player": player_id, "amount": amount, "life": player.life, "reason": reason},
        importance=1,
        changed_players=[player_id],
    )
    return amount


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TravelThroughCaradhrasNoopIntent:
    actor: str
    stack_ref: str
    reason: str = TRAVEL_THROUGH_CARADHRAS_NAME


@dataclass(frozen=True, slots=True)
class TravelThroughCaradhrasSearchIntent:
    actor: str
    stack_ref: str
    selected_refs: tuple[str, ...]
    redhorn_votes: int
    mines_votes: int
    reason: str = TRAVEL_THROUGH_CARADHRAS_NAME


@dataclass(frozen=True, slots=True)
class TravelThroughCaradhrasReturnIntent:
    actor: str
    stack_ref: str
    selected_refs: tuple[str, ...]
    redhorn_votes: int
    mines_votes: int
    reason: str = TRAVEL_THROUGH_CARADHRAS_NAME


@dataclass(frozen=True, slots=True)
class TravelThroughCaradhrasExileIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    reason: str = TRAVEL_THROUGH_CARADHRAS_NAME


@dataclass(frozen=True, slots=True)
class AzorsGatewayDrawIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str = AZORS_GATEWAY_NAME


@dataclass(frozen=True, slots=True)
class AzorsGatewayExileResolveIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    exiled_ref: str | None
    reason: str = AZORS_GATEWAY_NAME


@dataclass(frozen=True, slots=True)
class SanctumOfTheSunManaIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    color: str
    reason: str = SANCTUM_OF_THE_SUN_NAME


P2_B3_19_INTENT_TYPES: tuple[type, ...] = (
    TravelThroughCaradhrasNoopIntent,
    TravelThroughCaradhrasSearchIntent,
    TravelThroughCaradhrasReturnIntent,
    TravelThroughCaradhrasExileIntent,
    AzorsGatewayDrawIntent,
    AzorsGatewayExileResolveIntent,
    SanctumOfTheSunManaIntent,
)

# ---------------------------------------------------------------------------
# Binding
# ---------------------------------------------------------------------------


def bind_p2_b3_19_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind raw wire-spec effects for ``p2-b3-19`` to resolved stack context."""
    op = str(raw_effect.get("op") or "")
    if op not in P2_B3_19_OPS:
        return None
    controller = non_empty_str(getattr(item, "controller", ""), field="controller")
    stack_ref = non_empty_str(getattr(item, "ref", ""), field="stack_ref")
    source_oid = str(getattr(item, "source_object_id", "") or "")
    source_lid = ""
    if source_oid:
        src_card = host.state.cards.get(source_oid)
        if src_card is not None:
            source_lid = str(getattr(src_card, "logical_object_id", "") or "")
    context = getattr(item, "context", None) or {}
    if not source_lid and isinstance(context, Mapping):
        source_lid = str(context.get("source_logical_object_id") or "")

    return {
        "op": op,
        "p2_b3_19_version": 1,
        "controller": controller,
        "stack_ref": stack_ref,
        "source_object_id": source_oid,
        "source_logical_object_id": source_lid,
    }


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_p2_b3_19_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, TravelThroughCaradhrasNoopIntent):
        return intent.actor, {"skipped": "noop", "stack_ref": intent.stack_ref}

    if isinstance(intent, TravelThroughCaradhrasSearchIntent):
        moved: list[str] = []
        player = sink.state.players.get(intent.actor)
        if player is not None and player.in_game:
            for ref in intent.selected_refs[: max(0, intent.redhorn_votes)]:
                card = _find_card_by_ref(sink.state, ref)
                if (
                    card is None
                    or card.zone != "library"
                    or card.owner != intent.actor
                    or not is_basic_land_card(sink.card_db, card)
                ):
                    continue
                sink.move_card(
                    card.object_id,
                    "battlefield",
                    controller=intent.actor,
                    tapped=True,
                    reason=intent.reason,
                    log=False,
                )
                moved.append(card.ref)
            if intent.redhorn_votes > 0:
                _shuffle_library(sink, intent.actor, reason=intent.reason)
        _emit_event(
            sink,
            "vote.caradhras.search",
            f"{intent.actor} put {len(moved)} basic land(s) onto the battlefield tapped and shuffled.",
            {
                "player": intent.actor,
                "moved": tuple(moved),
                "redhorn_votes": intent.redhorn_votes,
                "mines_votes": intent.mines_votes,
                "shuffled": intent.redhorn_votes > 0,
            },
            importance=1,
            changed_players=[intent.actor],
        )
        return intent.actor, {"moved": tuple(moved), "shuffled": intent.redhorn_votes > 0}

    if isinstance(intent, TravelThroughCaradhrasReturnIntent):
        returned: list[str] = []
        player = sink.state.players.get(intent.actor)
        if player is not None and player.in_game:
            for ref in intent.selected_refs[: max(0, intent.mines_votes)]:
                card = _find_card_by_ref(sink.state, ref)
                if card is None or card.zone != "graveyard" or card.owner != intent.actor:
                    continue
                sink.move_card(
                    card.object_id,
                    "hand",
                    reason=intent.reason,
                    log=False,
                )
                returned.append(card.ref)
        _emit_event(
            sink,
            "vote.caradhras.return",
            f"{intent.actor} returned {len(returned)} card(s) from graveyard to hand.",
            {
                "player": intent.actor,
                "returned": tuple(returned),
                "redhorn_votes": intent.redhorn_votes,
                "mines_votes": intent.mines_votes,
            },
            importance=1,
            changed_players=[intent.actor],
        )
        return intent.actor, {"returned": tuple(returned)}

    if isinstance(intent, TravelThroughCaradhrasExileIntent):
        card = sink.state.cards.get(intent.source_object_id)
        if card is not None and card.zone in ("stack", "graveyard"):
            sink.move_card(card.object_id, "exile", reason=intent.reason, log=False)
            _emit_event(
                sink,
                "spell.exile_self",
                f"{intent.reason} exiled itself.",
                {"card": card.ref, "player": intent.actor, "reason": intent.reason},
                importance=1,
                changed_players=[intent.actor],
            )
            return intent.actor, {"exiled": card.ref}
        return intent.actor, {"exiled": None}

    if isinstance(intent, AzorsGatewayDrawIntent):
        drawn_ref = _draw_one_card(sink, intent.actor, reason=intent.reason)
        return intent.actor, {"drawn": drawn_ref}

    if isinstance(intent, AzorsGatewayExileResolveIntent):
        exiled_ref: str | None = None
        if intent.exiled_ref:
            card = _find_card_by_ref(sink.state, intent.exiled_ref)
            if card is not None and card.zone == "hand" and card.owner == intent.actor:
                sink.move_card(card.object_id, "exile", reason=intent.reason, log=False)
                if card.annotations is None:
                    card.annotations = {}
                card.annotations[AZORS_GATEWAY_EXILE_LINK_KEY] = intent.source_logical_object_id
                exiled_ref = card.ref
                _emit_event(
                    sink,
                    "card.exile_from_hand",
                    f"{intent.actor} exiled a card from hand with {AZORS_GATEWAY_NAME}.",
                    {
                        "player": intent.actor,
                        "card": card.ref,
                        "source_logical_object_id": intent.source_logical_object_id,
                    },
                    importance=1,
                    changed_players=[intent.actor],
                )

        mvs = distinct_exiled_mana_values(sink.state, sink.card_db, intent.source_logical_object_id)
        transformed = False
        gained_life = 0
        untapped = False
        if len(mvs) >= 5:
            gained_life = _gain_life(sink, intent.actor, 5, reason=intent.reason)
            src_card = sink.state.cards.get(intent.source_object_id)
            if (
                src_card is not None
                and src_card.zone == "battlefield"
                and not getattr(src_card, "phased_out", False)
                and str(getattr(src_card, "logical_object_id", "") or "") == intent.source_logical_object_id
            ):
                from ..permanent_transform import transform_permanent
                from ..tap_state import set_permanent_tapped

                set_permanent_tapped(
                    sink,
                    src_card.ref,
                    actor=intent.actor,
                    tapped=False,
                    reason=intent.reason,
                    logical_object_id=src_card.logical_object_id,
                )
                untapped = True
                res = transform_permanent(
                    sink,
                    src_card,
                    expected_transform_count=src_card.transform_count,
                    day_night_instruction=False,
                )
                transformed = res is not None
                if transformed:
                    _emit_event(
                        sink,
                        "permanent.transform",
                        f"{AZORS_GATEWAY_NAME} transformed into {SANCTUM_OF_THE_SUN_NAME}.",
                        {
                            "card": src_card.ref,
                            "player": intent.actor,
                            "current_face": SANCTUM_OF_THE_SUN_NAME,
                            "distinct_mana_values": len(mvs),
                        },
                        importance=2,
                        changed_players=[intent.actor],
                    )
        return intent.actor, {
            "exiled": exiled_ref,
            "distinct_mana_values": len(mvs),
            "gained_life": gained_life,
            "untapped": untapped,
            "transformed": transformed,
        }

    if isinstance(intent, SanctumOfTheSunManaIntent):
        player = sink.state.players.get(intent.actor)
        color = intent.color.upper()
        if player is None or color not in SANCTUM_OF_THE_SUN_COLORS:
            return intent.actor, {"added": 0, "color": color}
        amount = max(0, int(getattr(player, "life", 0)))
        if amount > 0:
            from ..mana_provenance import add_mana

            src_card = sink.state.cards.get(intent.source_object_id)
            source_ref = src_card.ref if src_card is not None else None
            add_mana(player, {color: amount}, source_ref=source_ref)
            _emit_event(
                sink,
                "mana.add",
                f"{intent.actor} added {amount} {color} mana with {SANCTUM_OF_THE_SUN_NAME}.",
                {"player": intent.actor, "color": color, "amount": amount, "source": source_ref},
                importance=1,
                changed_players=[intent.actor],
            )
        return intent.actor, {"added": amount, "color": color}

    raise SemanticNodeError(f"Unsupported p2-b3-19 intent: {type(intent).__name__}")


__all__ = [
    "AZORS_GATEWAY_CAPABILITY",
    "AZORS_GATEWAY_DEPS",
    "AZORS_GATEWAY_EXILE_LINK_KEY",
    "AZORS_GATEWAY_FULL_NAME",
    "AZORS_GATEWAY_HANDLER_ID",
    "AZORS_GATEWAY_NAME",
    "AZORS_GATEWAY_OP",
    "AZORS_GATEWAY_ORACLE_ID",
    "AZORS_GATEWAY_TEMPLATE_ID",
    "AzorsGatewayDrawIntent",
    "AzorsGatewayExileResolveIntent",
    "P2_B3_19_CAPABILITIES",
    "P2_B3_19_INTENT_TYPES",
    "P2_B3_19_OPS",
    "SANCTUM_OF_THE_SUN_CAPABILITY",
    "SANCTUM_OF_THE_SUN_COLORS",
    "SANCTUM_OF_THE_SUN_DEPS",
    "SANCTUM_OF_THE_SUN_HANDLER_ID",
    "SANCTUM_OF_THE_SUN_NAME",
    "SANCTUM_OF_THE_SUN_OP",
    "SANCTUM_OF_THE_SUN_TEMPLATE_ID",
    "SanctumOfTheSunManaIntent",
    "TRAVEL_THROUGH_CARADHRAS_EXILE_CAPABILITY",
    "TRAVEL_THROUGH_CARADHRAS_EXILE_DEPS",
    "TRAVEL_THROUGH_CARADHRAS_EXILE_OP",
    "TRAVEL_THROUGH_CARADHRAS_EXILE_TEMPLATE_ID",
    "TRAVEL_THROUGH_CARADHRAS_NAME",
    "TRAVEL_THROUGH_CARADHRAS_ORACLE_ID",
    "TRAVEL_THROUGH_CARADHRAS_VOTE_CAPABILITY",
    "TRAVEL_THROUGH_CARADHRAS_VOTE_DEPS",
    "TRAVEL_THROUGH_CARADHRAS_VOTE_HANDLER_ID",
    "TRAVEL_THROUGH_CARADHRAS_VOTE_OP",
    "TRAVEL_THROUGH_CARADHRAS_VOTE_OPTIONS",
    "TRAVEL_THROUGH_CARADHRAS_VOTE_TEMPLATE_ID",
    "TravelThroughCaradhrasExileIntent",
    "TravelThroughCaradhrasNoopIntent",
    "TravelThroughCaradhrasReturnIntent",
    "TravelThroughCaradhrasSearchIntent",
    "apnap_order",
    "bind_p2_b3_19_effect",
    "card_mana_value",
    "distinct_exiled_mana_values",
    "execute_p2_b3_19_intent",
    "is_basic_land_card",
    "tally_caradhras_votes",
]
