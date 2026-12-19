"""Shared-mechanic family module for P2 planeswalker loyalty abilities (``p2-pw-loyalty``).

Covers eight planeswalkers without touching locked engine/compiler/registry files:

- ``Jace, Architect of Thought`` (``+1`` delayed attack shrink, ``-2`` opponent pile split,
  ``-8`` each-player library search + free cast)
- ``Ajani Unyielding`` (already compiles ``exact``; included in catalog + test contract)
- ``Gideon Jura`` (``+2`` forced attack against Gideon during target opponent's next turn;
  ``-2`` and ``0`` already compile ``exact``)
- ``Nahiri, the Harbinger`` (``-2`` disjunctive enchantment / tapped artifact / tapped creature
  exile, ``-8`` artifact/creature tutor + haste + delayed end-step bounce; ``+2`` already exact)
- ``Nissa, Steward of Elements`` (``0`` private top-card look & conditional entry using live or
  LKI loyalty, ``-6`` untap up to two lands + EOT 5/5 Elemental flyer/haste; ``+2`` already exact)
- ``Ral Zarek`` (``+1`` tap permanent, untap another permanent, ``-7`` five uncalled coin flips
  granting extra turns; ``-2`` already exact)
- ``Ugin, the Ineffable`` (``+1`` face-down exile linked to 2/2 Spirit token departure return;
  static reduction and ``-3`` already exact)
- ``Ajani, Strength of the Pride`` (``0`` resolution-time ``starting_life + 15`` board exile;
  ``+1`` and ``-2`` already exact)

Every mutation writes solely to canonical state fields (``card.zone``, ``card.tapped``,
``card.face_down``, ``card.counters``, ``card.annotations``, ``player.zones``,
``state.delayed_triggers``, ``state.extra_turns``, ``state.annotations``) so checkpoints and
``authoritative_state_hash`` stay strictly deterministic and replay-exact.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import random
from typing import Any

from ..loyalty_usage import (
    LOYALTY_TURN_MARKER_FIELD,
    LOYALTY_USAGE_FIELD,
    committed_loyalty_uses,
    loyalty_usage_after_payment,
)

FAMILY_ID = "p2-pw-loyalty"
SCHEMA_VERSION = 1

CARDS_COVERED: tuple[str, ...] = (
    "Jace, Architect of Thought",
    "Ajani Unyielding",
    "Gideon Jura",
    "Nahiri, the Harbinger",
    "Nissa, Steward of Elements",
    "Ral Zarek",
    "Ugin, the Ineffable",
    "Ajani, Strength of the Pride",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Ajani Unyielding",)

# Canonical annotation / state keys (closed namespace).
JACE_ATTACK_SHRINK_FIELD = "p2_jace_attack_shrink"
JACE_ATTACK_SHRINK_EVENT = "combat.attack"
JACE_FREE_CAST_FIELD = "p2_jace_free_cast_permission"
GIDEON_ATTACK_REQ_FIELD = "p2_gideon_attack_requirement"
NAHIRI_RETURN_FIELD = "p2_nahiri_delayed_return"
NAHIRI_HASTE_FIELD = "p2_nahiri_granted_haste"
NISSA_LAND_ANIMATION_FIELD = "p2_nissa_land_animation"
UGIN_EXILE_LINK_FIELD = "p2_ugin_exile_link"
UGIN_TOKEN_LINK_FIELD = "p2_ugin_token_link"
UGIN_LINK_LEDGER_FIELD = "p2_ugin_link_ledger"
EXTRA_TURN_COIN_FIELD = "p2_ral_uncalled_coin_flips"

# Capability IDs owned by this family fragment.
CAP_JACE_ATTACK_SHRINK = "trigger.delayed.until_next_turn_opponent_attack_shrink"
CAP_JACE_PILE_SPLIT = "library.select.reveal_top_three_opponent_two_piles"
CAP_JACE_EACH_PLAYER_SEARCH = "library.search.each_player_nonland_exile_free_cast"
CAP_GIDEON_ATTACK_REQ = "combat.requirement.target_opponent_attack_planeswalker_next_turn"
CAP_NAHIRI_DISJUNCTIVE_EXILE = "permanent.exile.enchantment_or_tapped_artifact_or_creature"
CAP_NAHIRI_TUTOR_BOUNCE = "library.search.artifact_or_creature_entry_haste_delayed_return"
CAP_NISSA_TOP_LOOK_LOYALTY = "library.look.top_land_or_loyalty_bounded_creature_entry"
CAP_NISSA_LAND_ANIMATION = "permanent.animate.up_to_two_lands_untap_5_5_flying_haste_eot"
CAP_RAL_TAP_UNTAP = "permanent.tap_then_untap_distinct_pair"
CAP_RAL_COIN_EXTRA_TURNS = "turn.extra.uncalled_five_coin_flips"
CAP_UGIN_FACE_DOWN_SPIRIT = "zone.exile.face_down_top_linked_spirit_departure_return"
CAP_AJANI_LIFE_BOARD_EXILE = "permanent.exile.life_threshold_self_and_opponent_artifacts_creatures"


class LoyaltyActivationError(ValueError):
    """Raised when a loyalty activation violates timing, usage, or counter legality."""


class LoyaltyResolutionError(ValueError):
    """Raised when a loyalty ability resolution violates targeting, zone, or privacy rules."""


@dataclass(frozen=True, slots=True)
class LoyaltyAbilitySpec:
    """Closed metadata describing one residual planeswalker loyalty ability."""

    card_name: str
    loyalty_delta: int
    oracle_text: str
    capability_id: str
    mechanic_kind: str
    target_mode: str
    official_rules: tuple[str, ...]
    schema_version: int = SCHEMA_VERSION


RESIDUAL_ABILITY_SPECS: tuple[LoyaltyAbilitySpec, ...] = (
    LoyaltyAbilitySpec(
        card_name="Jace, Architect of Thought",
        loyalty_delta=1,
        oracle_text=(
            "Until your next turn, whenever a creature an opponent controls attacks, "
            "it gets -1/-0 until end of turn."
        ),
        capability_id=CAP_JACE_ATTACK_SHRINK,
        mechanic_kind="delayed_attack_shrink",
        target_mode="none",
        official_rules=("603.7", "611.2a", "613.4c"),
    ),
    LoyaltyAbilitySpec(
        card_name="Jace, Architect of Thought",
        loyalty_delta=-2,
        oracle_text=(
            "Reveal the top three cards of your library. An opponent separates those cards "
            "into two piles. Put one pile into your hand and the other on the bottom of "
            "your library in any order."
        ),
        capability_id=CAP_JACE_PILE_SPLIT,
        mechanic_kind="opponent_pile_split",
        target_mode="untargeted_opponent_on_resolution",
        official_rules=("401.2", "608.2c", "608.2d", "700.3"),
    ),
    LoyaltyAbilitySpec(
        card_name="Jace, Architect of Thought",
        loyalty_delta=-8,
        oracle_text=(
            "For each player, search that player's library for a nonland card and exile it, "
            "then that player shuffles. You may cast those cards without paying their mana costs."
        ),
        capability_id=CAP_JACE_EACH_PLAYER_SEARCH,
        mechanic_kind="each_player_nonland_search_free_cast",
        target_mode="none",
        official_rules=("118.9", "118.9a", "118.9c", "118.9d", "608.2f", "701.19"),
    ),
    LoyaltyAbilitySpec(
        card_name="Gideon Jura",
        loyalty_delta=2,
        oracle_text=(
            "During target opponent's next turn, creatures that player controls attack "
            "Gideon Jura if able."
        ),
        capability_id=CAP_GIDEON_ATTACK_REQ,
        mechanic_kind="forced_attack_planeswalker",
        target_mode="target_opponent",
        official_rules=("115.1", "508.1d", "608.2b"),
    ),
    LoyaltyAbilitySpec(
        card_name="Nahiri, the Harbinger",
        loyalty_delta=-2,
        oracle_text="Exile target enchantment, tapped artifact, or tapped creature.",
        capability_id=CAP_NAHIRI_DISJUNCTIVE_EXILE,
        mechanic_kind="disjunctive_target_exile",
        target_mode="enchantment_or_tapped_artifact_or_tapped_creature",
        official_rules=("115.1", "608.2b", "701.10"),
    ),
    LoyaltyAbilitySpec(
        card_name="Nahiri, the Harbinger",
        loyalty_delta=-8,
        oracle_text=(
            "Search your library for an artifact or creature card, put it onto the battlefield, "
            "then shuffle. It gains haste. Return it to your hand at the beginning of the next end step."
        ),
        capability_id=CAP_NAHIRI_TUTOR_BOUNCE,
        mechanic_kind="tutor_entry_haste_delayed_return",
        target_mode="none",
        official_rules=("400.7", "603.7", "701.19", "702.10"),
    ),
    LoyaltyAbilitySpec(
        card_name="Nissa, Steward of Elements",
        loyalty_delta=0,
        oracle_text=(
            "Look at the top card of your library. If it's a land card or a creature card with "
            "mana value less than or equal to the number of loyalty counters on Nissa, you may "
            "put that card onto the battlefield."
        ),
        capability_id=CAP_NISSA_TOP_LOOK_LOYALTY,
        mechanic_kind="private_top_look_loyalty_entry",
        target_mode="none",
        official_rules=("401.2", "608.2h", "704.5i"),
    ),
    LoyaltyAbilitySpec(
        card_name="Nissa, Steward of Elements",
        loyalty_delta=-6,
        oracle_text=(
            "Untap up to two target lands you control. They become 5/5 Elemental creatures "
            "with flying and haste until end of turn. They're still lands."
        ),
        capability_id=CAP_NISSA_LAND_ANIMATION,
        mechanic_kind="multi_land_untap_eot_animate",
        target_mode="up_to_two_controlled_lands",
        official_rules=("115.1", "608.2b", "613.1d", "613.1f", "613.4b", "613.4c"),
    ),
    LoyaltyAbilitySpec(
        card_name="Ral Zarek",
        loyalty_delta=1,
        oracle_text="Tap target permanent, then untap another target permanent.",
        capability_id=CAP_RAL_TAP_UNTAP,
        mechanic_kind="distinct_tap_then_untap",
        target_mode="two_distinct_permanents",
        official_rules=("115.3", "608.2b", "701.21"),
    ),
    LoyaltyAbilitySpec(
        card_name="Ral Zarek",
        loyalty_delta=-7,
        oracle_text=(
            "Flip five coins. Take an extra turn after this one for each coin that comes up heads."
        ),
        capability_id=CAP_RAL_COIN_EXTRA_TURNS,
        mechanic_kind="uncalled_coin_flips_extra_turns",
        target_mode="none",
        official_rules=("500.7", "705.2"),
    ),
    LoyaltyAbilitySpec(
        card_name="Ugin, the Ineffable",
        loyalty_delta=1,
        oracle_text=(
            "Exile the top card of your library face down and look at it. Create a 2/2 colorless "
            "Spirit creature token. When that token leaves the battlefield, put the exiled card "
            "into your hand."
        ),
        capability_id=CAP_UGIN_FACE_DOWN_SPIRIT,
        mechanic_kind="linked_face_down_exile_token_return",
        target_mode="none",
        official_rules=("406.3", "603.6c", "607.2a", "111.6"),
    ),
    LoyaltyAbilitySpec(
        card_name="Ajani, Strength of the Pride",
        loyalty_delta=0,
        oracle_text=(
            "If you have at least 15 life more than your starting life total, exile Ajani and "
            "each artifact and creature your opponents control."
        ),
        capability_id=CAP_AJANI_LIFE_BOARD_EXILE,
        mechanic_kind="life_threshold_board_exile",
        target_mode="none",
        official_rules=("103.4", "608.2", "701.10"),
    ),
)


# ---------------------------------------------------------------------------
# Internal helpers (pure, deterministic, host-compatible)
# ---------------------------------------------------------------------------

def _normalize_types(values: Iterable[str] | None) -> frozenset[str]:
    if not values:
        return frozenset()
    return frozenset(
        item.strip().casefold()
        for item in values
        if isinstance(item, str) and item.strip()
    )


def _card_types(host: Any, card: Any) -> frozenset[str]:
    """Read effective card types from host/engine if available, otherwise from card attributes."""
    if host is not None:
        if hasattr(host, "_effective_type_parts"):
            try:
                parts = host._effective_type_parts(card)
                if parts:
                    return _normalize_types(parts[0])
            except Exception:
                pass
        if hasattr(host, "_effective_card_data"):
            try:
                data = host._effective_card_data(card)
                tl = str(data.get("type_line") or "")
                left = tl.split("—", 1)[0].split("-", 1)[0]
                if left.strip():
                    return _normalize_types(left.split())
            except Exception:
                pass
    raw_types = getattr(card, "card_types", None) or getattr(card, "types", None)
    if raw_types:
        return _normalize_types(raw_types)
    tl = str(getattr(card, "type_line", "") or "")
    left = tl.split("—", 1)[0].split("-", 1)[0]
    return _normalize_types(left.split())


def _card_mana_value(host: Any, card: Any) -> int:
    if host is not None and hasattr(host, "_effective_card_data"):
        try:
            mv = host._effective_card_data(card).get("mana_value")
            if type(mv) is int and mv >= 0:
                return mv
        except Exception:
            pass
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if type(val) is int and val >= 0:
            return val
    return 0


def _move_card_zone(host: Any, card: Any, destination: str, *, controller: str | None = None,
                    to_bottom: bool = False, face_down: bool = False) -> None:
    """Move a card cleanly between zones while keeping ``player.zones`` consistent."""
    state = host.state
    owner = card.owner
    old_zone = card.zone
    for player in state.players.values():
        zlist = player.zones.get(old_zone)
        if zlist is not None and card.object_id in zlist:
            zlist.remove(card.object_id)

    card.zone = destination
    card.face_down = bool(face_down)
    if controller is not None:
        card.controller = controller
    elif destination in ("hand", "library", "graveyard", "exile"):
        card.controller = owner

    # Increment deterministic zone timestamp on move.
    next_ts = getattr(state, "next_timestamp", None)
    if callable(next_ts):
        card.zone_timestamp = next_ts()
    elif hasattr(state, "timestamp_sequence") and type(state.timestamp_sequence) is int:
        state.timestamp_sequence += 1
        card.zone_timestamp = state.timestamp_sequence
    else:
        max_ts = max((c.zone_timestamp for c in state.cards.values()), default=0)
        card.zone_timestamp = max_ts + 1

    # Bump zone-change incarnation counter so LKI / 400.7 checks stay exact.
    if old_zone != destination:
        if old_zone == "battlefield" and hasattr(card, "has_left_battlefield"):
            card.has_left_battlefield = True
        zc = getattr(card, "zone_change_counter", None)
        if type(zc) is int:
            card.zone_change_counter = zc + 1

    dest_seat = card.controller if destination == "battlefield" else owner
    dest_player = state.players.get(dest_seat)
    if dest_player is not None and destination in dest_player.zones:
        zlist = dest_player.zones[destination]
        if card.object_id not in zlist:
            if to_bottom:
                zlist.insert(0, card.object_id)
            else:
                zlist.append(card.object_id)

    if destination != "battlefield":
        card.tapped = False


def _deterministic_shuffle(state: Any, seat: str, seed: int = 0) -> tuple[str, ...]:
    """Shuffle ``seat``'s library deterministically (top = end of list, bottom = index 0)."""
    player = state.players[seat]
    lib = player.zones["library"]
    digest = hashlib.sha256(
        f"p2-pw-loyalty|{seed}|{state.turn_sequence}|{seat}|{','.join(lib)}".encode("utf-8")
    ).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    rng.shuffle(lib)
    return tuple(lib)


def _live_players(state: Any) -> tuple[str, ...]:
    return tuple(
        seat for seat, player in state.players.items()
        if getattr(player, "in_game", True)
    )


def _opponents_of(state: Any, seat: str) -> tuple[str, ...]:
    return tuple(p for p in _live_players(state) if p != seat)


def _find_card_by_ref(state: Any, ref: str) -> Any | None:
    for card in state.cards.values():
        if card.ref == ref:
            return card
    return None


def _matches_snapshot(card: Any, snapshot: Mapping[str, Any] | None) -> bool:
    if snapshot is None:
        return True
    expected_logical = snapshot.get("logical_object_id")
    if expected_logical is not None and card.logical_object_id != expected_logical:
        return False
    expected_zone = snapshot.get("zone")
    if expected_zone is not None and card.zone != expected_zone:
        return False
    return True


def _next_state_seq(state: Any, prefix: str) -> str:
    counter = 0
    for row in state.annotations:
        if isinstance(row, Mapping) and row.get("kind") == "p2_pw_loyalty_seq":
            counter = max(counter, int(row.get("value", 0)))
    nxt = counter + 1
    for row in state.annotations:
        if isinstance(row, dict) and row.get("kind") == "p2_pw_loyalty_seq":
            row["value"] = nxt
            break
    else:
        state.annotations.append({"kind": "p2_pw_loyalty_seq", "value": nxt})
    return f"{prefix}:{state.turn_sequence}:{nxt}"


def _make_delayed_trigger(
    *,
    trigger_id: str,
    ref: str,
    controller: str,
    label: str,
    source_object_id: str | None,
    source_logical_object_id: str | None,
    event_kind: str,
    condition: dict[str, Any],
    stack_template: dict[str, Any],
    once: bool,
    created_turn_sequence: int,
    referred_object_ids: list[str] | None = None,
) -> Any:
    from ..model import DelayedTrigger

    return DelayedTrigger(
        trigger_id=trigger_id,
        ref=ref,
        controller=controller,
        label=label,
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
        event_kind=event_kind,
        condition=condition,
        stack_template=stack_template,
        once=once,
        created_turn_sequence=created_turn_sequence,
        referred_object_ids=list(referred_object_ids or ()),
    )


def _make_turn_entry(*, turn_id: str, player: str, source: str, created_sequence: int) -> Any:
    from ..model import TurnEntry

    return TurnEntry(
        turn_id=turn_id,
        player=player,
        extra=True,
        source=source,
        created_sequence=created_sequence,
    )


def _sort_deterministic(cards: Iterable[Any]) -> tuple[Any, ...]:
    return tuple(sorted(cards, key=lambda c: (c.zone_timestamp, c.object_id)))


def project_private_card_set(
    cards: Sequence[Any],
    *,
    viewer_seat: str,
    controller: str,
    revealed: bool = False,
) -> dict[str, Any]:
    """Privacy-safe projection helper for hidden/revealed card sets."""
    if revealed or viewer_seat == controller:
        return {
            "visible": True,
            "count": len(cards),
            "refs": tuple(card.ref for card in cards),
        }
    return {
        "visible": False,
        "count": len(cards),
        "refs": (),
    }


# ---------------------------------------------------------------------------
# Shared loyalty activation legality, commitment & LKI helpers (CR 606)
# ---------------------------------------------------------------------------

def validate_loyalty_activation(
    state: Any,
    seat: str,
    source_card: Any,
    delta: int,
    *,
    allow_instant: bool = False,
    max_uses_per_turn: int = 1,
) -> None:
    """Validate CR 606.2 / 606.3 / 606.4 loyalty activation legality without mutating state."""
    if type(delta) is not int:
        raise LoyaltyActivationError("Loyalty delta must be an integer")
    if source_card.zone != "battlefield":
        raise LoyaltyActivationError("Planeswalker must be on the battlefield to activate loyalty")
    if source_card.controller != seat:
        raise LoyaltyActivationError(f"Seat {seat!r} does not control {source_card.ref!r}")
    if not allow_instant:
        active = getattr(state, "active_player", None)
        if active != seat or state.phase != "main" or state.stack:
            raise LoyaltyActivationError(
                "Loyalty abilities can only be activated at sorcery speed on your main phase with an empty stack"
            )
    uses = committed_loyalty_uses(
        source_card.annotations,
        logical_object_id=source_card.logical_object_id,
        turn_sequence=state.turn_sequence,
    )
    if uses >= max_uses_per_turn:
        raise LoyaltyActivationError(
            f"Loyalty ability on {source_card.ref!r} has already been activated {uses} time(s) this turn"
        )
    available = source_card.counters.get("loyalty", 0)
    if type(available) is not int or available < 0:
        raise LoyaltyActivationError("Invalid loyalty counter state")
    if delta < 0 and available + delta < 0:
        raise LoyaltyActivationError(
            f"Insufficient loyalty counters: have {available}, cost {delta}"
        )


def commit_loyalty_activation(
    state: Any,
    seat: str,
    source_card: Any,
    delta: int,
    *,
    allow_instant: bool = False,
    max_uses_per_turn: int = 1,
) -> int:
    """Validate and pay a planeswalker loyalty cost, recording once-per-turn usage."""
    validate_loyalty_activation(
        state, seat, source_card, delta,
        allow_instant=allow_instant, max_uses_per_turn=max_uses_per_turn,
    )
    new_usage = loyalty_usage_after_payment(
        source_card.annotations,
        logical_object_id=source_card.logical_object_id,
        turn_sequence=state.turn_sequence,
    )
    source_card.annotations[LOYALTY_TURN_MARKER_FIELD] = state.turn_sequence
    if new_usage is not None:
        source_card.annotations[LOYALTY_USAGE_FIELD] = new_usage
    current = source_card.counters.get("loyalty", 0)
    updated = current + delta
    source_card.counters["loyalty"] = updated
    return updated


def snapshot_lki_loyalty(card: Any) -> dict[str, Any]:
    """Capture last-known loyalty information for resolution-time checks (CR 608.2h)."""
    raw = card.counters.get("loyalty", 0)
    loyalty = raw if type(raw) is int and raw >= 0 else 0
    return {
        "object_id": card.object_id,
        "logical_object_id": card.logical_object_id,
        "ref": card.ref,
        "controller": card.controller,
        "zone": card.zone,
        "loyalty": loyalty,
    }


# ---------------------------------------------------------------------------
# 1. Jace, Architect of Thought (+1): delayed until-next-turn attack shrink
# ---------------------------------------------------------------------------

def install_jace_attack_shrink(
    state: Any,
    source_card: Any,
    controller: str,
) -> Any:
    """Install Jace +1 delayed trigger expiring when ``controller``'s next turn begins."""
    if controller not in _live_players(state):
        raise LoyaltyResolutionError(f"Unknown or eliminated controller {controller!r}")
    trigger_id = _next_state_seq(state, "jace-shrink")
    trigger = _make_delayed_trigger(
        trigger_id=trigger_id,
        ref=f"DT-{trigger_id}",
        controller=controller,
        label="Whenever a creature an opponent controls attacks, it gets -1/-0 until end of turn",
        source_object_id=source_card.object_id,
        source_logical_object_id=source_card.logical_object_id,
        event_kind=JACE_ATTACK_SHRINK_EVENT,
        condition={
            JACE_ATTACK_SHRINK_FIELD: 1,
            "controller": controller,
            "created_turn_sequence": state.turn_sequence,
            "expires_on_controller_turn_after": state.turn_sequence,
        },
        stack_template={
            "op": JACE_ATTACK_SHRINK_FIELD,
            "power_delta": -1,
            "toughness_delta": 0,
            "duration": "end_of_turn",
        },
        once=False,
        created_turn_sequence=state.turn_sequence,
    )
    state.delayed_triggers.append(trigger)
    return trigger


def is_jace_attack_shrink_active(
    trigger: Any,
    *,
    active_seat: str,
    current_turn_sequence: int,
) -> bool:
    """Return True iff Jace's +1 delayed trigger has not expired (CR 611.2a)."""
    if not trigger.active:
        return False
    cond = trigger.condition
    if cond.get(JACE_ATTACK_SHRINK_FIELD) != 1:
        return False
    created_after = cond.get("expires_on_controller_turn_after")
    if active_seat == cond.get("controller") and current_turn_sequence > created_after:
        return False
    return True


def expire_jace_attack_shrink_triggers(
    state: Any,
    *,
    active_seat: str,
    current_turn_sequence: int,
) -> int:
    """Deactivate Jace +1 triggers whose controller's next turn has begun."""
    expired = 0
    for trigger in state.delayed_triggers:
        if trigger.condition.get(JACE_ATTACK_SHRINK_FIELD) != 1 or not trigger.active:
            continue
        if not is_jace_attack_shrink_active(
            trigger, active_seat=active_seat, current_turn_sequence=current_turn_sequence
        ):
            trigger.active = False
            expired += 1
    return expired


def apply_jace_attack_shrink(
    state: Any,
    trigger: Any,
    attacker_card: Any,
    *,
    active_seat: str,
    current_turn_sequence: int,
) -> bool:
    """Trigger Jace +1 on an attacking creature controlled by an opponent.

    Applies regardless of which player or planeswalker is attacked (2012-10-01 ruling).
    Returns True if -1/-0 until end of turn was applied, False if trigger did not apply.
    """
    if not is_jace_attack_shrink_active(
        trigger, active_seat=active_seat, current_turn_sequence=current_turn_sequence
    ):
        return False
    if attacker_card.zone != "battlefield":
        return False
    if attacker_card.controller == trigger.controller:
        return False
    mods = attacker_card.annotations.setdefault(JACE_ATTACK_SHRINK_FIELD, [])
    mods.append({
        "trigger_id": trigger.trigger_id,
        "turn_sequence": current_turn_sequence,
        "power_delta": -1,
        "toughness_delta": 0,
    })
    return True


def jace_attack_shrink_power_delta(card: Any, *, current_turn_sequence: int) -> int:
    """Return total active power penalty on ``card`` from Jace +1 effects this turn."""
    mods = card.annotations.get(JACE_ATTACK_SHRINK_FIELD, ())
    return sum(
        int(m.get("power_delta", 0))
        for m in mods
        if isinstance(m, Mapping) and m.get("turn_sequence") == current_turn_sequence
    )


# ---------------------------------------------------------------------------
# 2. Jace, Architect of Thought (-2): opponent separates top 3 into two piles
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PileSplitSession:
    """Immutable state machine for Jace -2 (reveal top 3 -> opponent splits -> controller chooses)."""

    session_id: str
    controller: str
    opponent: str
    revealed_refs: tuple[str, ...]
    pile_a: tuple[str, ...] = ()
    pile_b: tuple[str, ...] = ()
    chosen_pile: str | None = None
    bottom_order: tuple[str, ...] = ()
    stage: str = "divide"


def start_jace_pile_split(
    host: Any,
    controller: str,
    opponent: str,
    *,
    count: int = 3,
) -> PileSplitSession:
    """Reveal up to top ``count`` cards of ``controller``'s library and choose an opponent.

    The opponent is chosen on resolution and is NOT targeted (hexproof/shroud do not block).
    """
    state = host.state
    if controller not in _live_players(state):
        raise LoyaltyResolutionError(f"Controller {controller!r} is not in game")
    if opponent == controller or opponent not in _live_players(state):
        raise LoyaltyResolutionError(f"Must choose a live opponent, got {opponent!r}")
    if type(count) is not int or count < 0:
        raise LoyaltyResolutionError("Reveal count must be a non-negative integer")
    lib = state.players[controller].zones["library"]
    top_ids = list(reversed(lib[-count:])) if count > 0 and lib else []
    revealed_refs = tuple(state.cards[oid].ref for oid in top_ids)
    session_id = _next_state_seq(state, "jace-piles")
    stage = "complete" if not revealed_refs else "divide"
    return PileSplitSession(
        session_id=session_id,
        controller=controller,
        opponent=opponent,
        revealed_refs=revealed_refs,
        stage=stage,
    )


def separate_into_piles(
    session: PileSplitSession,
    actor: str,
    pile_a: Sequence[str],
    pile_b: Sequence[str],
) -> PileSplitSession:
    """Opponent separates the revealed cards into two piles (empty piles allowed)."""
    if session.stage != "divide":
        raise LoyaltyResolutionError(f"Cannot divide in stage {session.stage!r}")
    if actor != session.opponent:
        raise LoyaltyResolutionError(f"Only chosen opponent {session.opponent!r} may divide piles")
    a = tuple(pile_a)
    b = tuple(pile_b)
    if len(set(a)) != len(a) or len(set(b)) != len(b):
        raise LoyaltyResolutionError("Duplicate card in pile separation")
    if set(a) & set(b):
        raise LoyaltyResolutionError("A card cannot be placed in both piles")
    if set(a) | set(b) != set(session.revealed_refs):
        raise LoyaltyResolutionError("Piles must form an exact partition of the revealed cards")
    return PileSplitSession(
        session_id=session.session_id,
        controller=session.controller,
        opponent=session.opponent,
        revealed_refs=session.revealed_refs,
        pile_a=a,
        pile_b=b,
        stage="choose_pile",
    )


def choose_pile_and_commit(
    host: Any,
    session: PileSplitSession,
    actor: str,
    chosen_pile: str,
    bottom_order: Sequence[str] = (),
) -> PileSplitSession:
    """Controller picks one pile for hand and orders the other on the bottom of library."""
    if session.stage != "choose_pile":
        raise LoyaltyResolutionError(f"Cannot choose pile in stage {session.stage!r}")
    if actor != session.controller:
        raise LoyaltyResolutionError(f"Only controller {session.controller!r} may choose a pile")
    if chosen_pile not in ("a", "b"):
        raise LoyaltyResolutionError("chosen_pile must be 'a' or 'b'")
    hand_refs = session.pile_a if chosen_pile == "a" else session.pile_b
    bottom_refs = session.pile_b if chosen_pile == "a" else session.pile_a
    ordered_bottom = tuple(bottom_order) if bottom_order else bottom_refs
    if len(ordered_bottom) != len(bottom_refs) or set(ordered_bottom) != set(bottom_refs):
        raise LoyaltyResolutionError("bottom_order must be an exact permutation of the unchosen pile")

    state = host.state
    for ref in hand_refs:
        card = _find_card_by_ref(state, ref)
        if card is None or card.zone != "library" or card.owner != session.controller:
            raise LoyaltyResolutionError(f"Revealed card {ref!r} is no longer in library")
        _move_card_zone(host, card, "hand")
    # Insert bottom cards so ordered_bottom[0] is deepest (index 0) and last is closest to top.
    for ref in reversed(ordered_bottom):
        card = _find_card_by_ref(state, ref)
        if card is None or card.zone != "library" or card.owner != session.controller:
            raise LoyaltyResolutionError(f"Revealed card {ref!r} is no longer in library")
        _move_card_zone(host, card, "library", to_bottom=True)

    return PileSplitSession(
        session_id=session.session_id,
        controller=session.controller,
        opponent=session.opponent,
        revealed_refs=session.revealed_refs,
        pile_a=session.pile_a,
        pile_b=session.pile_b,
        chosen_pile=chosen_pile,
        bottom_order=ordered_bottom,
        stage="complete",
    )


def project_pile_split(session: PileSplitSession, *, viewer_seat: str) -> dict[str, Any]:
    """All players may see revealed cards and piles (2012-10-01 ruling); never rest of library."""
    _ = viewer_seat
    return {
        "session_id": session.session_id,
        "controller": session.controller,
        "opponent": session.opponent,
        "stage": session.stage,
        "revealed_refs": session.revealed_refs,
        "pile_a": session.pile_a,
        "pile_b": session.pile_b,
        "chosen_pile": session.chosen_pile,
    }


# ---------------------------------------------------------------------------
# 3. Jace, Architect of Thought (-8): each-player nonland search + free cast
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JaceUltimateSession:
    """Captured exile/free-cast session for Jace -8."""

    session_id: str
    controller: str
    player_order: tuple[str, ...]
    exiled_refs: tuple[str, ...]
    exiled_owners: tuple[tuple[str, str], ...]
    shuffled_players: tuple[str, ...]


def is_nonland_card(card_types: Iterable[str]) -> bool:
    return "land" not in _normalize_types(card_types)


def project_jace_ultimate_search_library(
    host: Any,
    target_player: str,
    *,
    viewer_seat: str,
    active_searcher: str,
) -> dict[str, Any]:
    """Only the searching controller sees library cards before exile (2012-10-01 ruling)."""
    lib_ids = host.state.players[target_player].zones["library"]
    cards = [host.state.cards[oid] for oid in lib_ids]
    return {
        "target_player": target_player,
        **project_private_card_set(cards, viewer_seat=viewer_seat, controller=active_searcher, revealed=False),
    }


def resolve_jace_ultimate_search(
    host: Any,
    controller: str,
    selections: Mapping[str, str | None],
    *,
    seed: int = 0,
) -> JaceUltimateSession:
    """Search each live player's library for a nonland card, exile all, then shuffle each."""
    state = host.state
    players = _live_players(state)
    if controller not in players:
        raise LoyaltyResolutionError(f"Controller {controller!r} is not in game")
    session_id = _next_state_seq(state, "jace-ult")

    # Validate ALL selections before mutating any library (atomic, 2012-10-01 ruling).
    chosen_cards: list[tuple[str, Any]] = []
    for seat in players:
        ref = selections.get(seat)
        if ref is None:
            continue
        card = _find_card_by_ref(state, ref)
        if card is None or card.zone != "library" or card.owner != seat:
            raise LoyaltyResolutionError(f"Card {ref!r} is not in {seat}'s library")
        if not is_nonland_card(_card_types(host, card)):
            raise LoyaltyResolutionError(f"Jace -8 may only exile nonland cards, got {ref!r}")
        chosen_cards.append((seat, card))

    # Exile all selected cards before casting any of them.
    exiled_refs: list[str] = []
    exiled_owners: list[tuple[str, str]] = []
    for owner_seat, card in chosen_cards:
        _move_card_zone(host, card, "exile", face_down=False)
        card.annotations[JACE_FREE_CAST_FIELD] = {
            "schema_version": SCHEMA_VERSION,
            "session_id": session_id,
            "controller": controller,
            "owner": owner_seat,
            "logical_object_id": card.logical_object_id,
            "consumed": False,
        }
        exiled_refs.append(card.ref)
        exiled_owners.append((card.ref, owner_seat))

    # Every searched library is shuffled deterministically.
    shuffled: list[str] = []
    for idx, seat in enumerate(players):
        _deterministic_shuffle(state, seat, seed=seed + idx)
        shuffled.append(seat)

    return JaceUltimateSession(
        session_id=session_id,
        controller=controller,
        player_order=players,
        exiled_refs=tuple(exiled_refs),
        exiled_owners=tuple(exiled_owners),
        shuffled_players=tuple(shuffled),
    )


def build_jace_free_cast_descriptor(
    card: Any,
    actor: str,
    *,
    session_id: str,
    x_value: int = 0,
    non_type_timing_ok: bool = True,
    alternative_cost: str | None = None,
    additional_costs: Sequence[str] = (),
) -> dict[str, Any]:
    """Validate and build one free-cast descriptor from Jace -8's exile pool (CR 118.9)."""
    perm = card.annotations.get(JACE_FREE_CAST_FIELD)
    if (
        not isinstance(perm, Mapping)
        or perm.get("session_id") != session_id
        or perm.get("controller") != actor
        or perm.get("logical_object_id") != card.logical_object_id
        or perm.get("consumed") is True
        or card.zone != "exile"
    ):
        raise LoyaltyResolutionError(f"No active Jace -8 free-cast permission for {card.ref!r}")
    if x_value != 0:
        raise LoyaltyResolutionError("Casting without paying mana cost requires X=0 (CR 107.3b)")
    if alternative_cost is not None:
        raise LoyaltyResolutionError("Cannot pay another alternative cost when casting for free (CR 118.9a)")
    if not non_type_timing_ok:
        raise LoyaltyResolutionError("Non-type timing restriction prevents casting this card now")
    return {
        "card_ref": card.ref,
        "actor": actor,
        "origin": "exile",
        "without_paying_mana_cost": True,
        "ignore_card_type_timing": True,
        "x_value": 0,
        "additional_costs": tuple(additional_costs),
        "session_id": session_id,
    }


def expire_jace_free_cast_permissions(state: Any, session_id: str) -> int:
    """Clear uncast permissions when Jace -8 finishes resolving; uncast cards remain in exile."""
    cleared = 0
    for card in state.cards.values():
        perm = card.annotations.get(JACE_FREE_CAST_FIELD)
        if isinstance(perm, dict) and perm.get("session_id") == session_id and not perm.get("consumed"):
            perm["consumed"] = True
            cleared += 1
    return cleared


# ---------------------------------------------------------------------------
# 4. Gideon Jura (+2): target opponent's creatures attack Gideon next turn
# ---------------------------------------------------------------------------

def install_gideon_attack_requirement(
    host: Any,
    source_card: Any,
    controller: str,
    target_opponent: str,
    *,
    target_snapshot: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Install Gideon Jura's +2 forced-attack requirement for target opponent's next turn."""
    state = host.state
    if source_card.zone != "battlefield" or not _matches_snapshot(source_card, target_snapshot):
        raise LoyaltyResolutionError("Gideon Jura must still be on the battlefield as its original incarnation")
    if target_opponent == controller or target_opponent not in _live_players(state):
        raise LoyaltyResolutionError(f"Illegal target opponent {target_opponent!r}")
    req_id = _next_state_seq(state, "gideon-req")
    req = {
        "kind": GIDEON_ATTACK_REQ_FIELD,
        "req_id": req_id,
        "source_ref": source_card.ref,
        "source_logical_object_id": source_card.logical_object_id,
        "controller": controller,
        "target_opponent": target_opponent,
        "created_turn_sequence": state.turn_sequence,
        "active_turn_sequence": None,
        "expired": False,
    }
    state.annotations.append(req)
    return req


def gideon_required_defender(
    host: Any,
    req: Mapping[str, Any],
    *,
    active_seat: str,
    current_turn_sequence: int,
    attacker_card: Any,
    can_attack_gideon: bool = True,
) -> str | None:
    """Return Gideon's ref if ``attacker_card`` must attack Gideon Jura right now, else None.

    Applies dynamically to all creatures ``target_opponent`` controls during every combat phase
    of their next turn (2010-06-15 rulings). Returns None if Gideon left or changed incarnation.
    """
    if req.get("expired"):
        return None
    if active_seat != req.get("target_opponent"):
        return None
    if current_turn_sequence <= int(req.get("created_turn_sequence", 0)):
        return None
    active_ts = req.get("active_turn_sequence")
    if active_ts is not None and current_turn_sequence != active_ts:
        return None
    if attacker_card.zone != "battlefield" or attacker_card.controller != req.get("target_opponent"):
        return None
    if not can_attack_gideon:
        return None
    gideon = _find_card_by_ref(host.state, req["source_ref"])
    if (
        gideon is None
        or gideon.zone != "battlefield"
        or gideon.logical_object_id != req.get("source_logical_object_id")
    ):
        return None
    return gideon.ref


def advance_gideon_requirements_on_turn_start(
    state: Any,
    *,
    active_seat: str,
    current_turn_sequence: int,
) -> None:
    """Bind a waiting Gideon +2 requirement to the opponent's next turn, then expire after."""
    for row in state.annotations:
        if not isinstance(row, dict) or row.get("kind") != GIDEON_ATTACK_REQ_FIELD:
            continue
        if row.get("expired"):
            continue
        if row.get("active_turn_sequence") is not None and current_turn_sequence > row["active_turn_sequence"]:
            row["expired"] = True
        elif (
            row.get("active_turn_sequence") is None
            and active_seat == row.get("target_opponent")
            and current_turn_sequence > int(row.get("created_turn_sequence", 0))
        ):
            row["active_turn_sequence"] = current_turn_sequence


# ---------------------------------------------------------------------------
# 5. Nahiri, the Harbinger (-2): exile enchantment / tapped artifact / tapped creature
# ---------------------------------------------------------------------------

def nahiri_minus_two_target_legal(host: Any, card: Any) -> bool:
    """CR 115 / 608.2b disjunctive predicate: enchantment OR tapped artifact OR tapped creature."""
    if card is None or card.zone != "battlefield":
        return False
    types = _card_types(host, card)
    if "enchantment" in types:
        return True
    if card.tapped and ("artifact" in types or "creature" in types):
        return True
    return False


def resolve_nahiri_exile(
    host: Any,
    controller: str,
    target_ref: str,
    *,
    target_snapshot: Mapping[str, Any] | None = None,
) -> str:
    """Revalidate target legality at resolution and exile it."""
    _ = controller
    card = _find_card_by_ref(host.state, target_ref)
    if card is None or not _matches_snapshot(card, target_snapshot) or not nahiri_minus_two_target_legal(host, card):
        raise LoyaltyResolutionError(
            f"Target {target_ref!r} is not a legal enchantment, tapped artifact, or tapped creature"
        )
    _move_card_zone(host, card, "exile")
    return card.ref


# ---------------------------------------------------------------------------
# 6. Nahiri, the Harbinger (-8): tutor artifact/creature + haste + end-step return
# ---------------------------------------------------------------------------

def nahiri_tutor_eligible(card_types: Iterable[str]) -> bool:
    types = _normalize_types(card_types)
    return "artifact" in types or "creature" in types


def resolve_nahiri_ultimate(
    host: Any,
    controller: str,
    source_card: Any,
    chosen_ref: str | None = None,
    *,
    seed: int = 0,
) -> tuple[str | None, Any | None]:
    """Search library for artifact/creature, put onto battlefield with haste, schedule return."""
    state = host.state
    if controller not in _live_players(state):
        raise LoyaltyResolutionError(f"Controller {controller!r} is not in game")

    if chosen_ref is None:
        _deterministic_shuffle(state, controller, seed=seed)
        return None, None

    card = _find_card_by_ref(state, chosen_ref)
    if card is None or card.zone != "library" or card.owner != controller:
        raise LoyaltyResolutionError(f"Card {chosen_ref!r} is not in {controller}'s library")
    if not nahiri_tutor_eligible(_card_types(host, card)):
        raise LoyaltyResolutionError(f"Card {chosen_ref!r} must be an artifact or creature")

    _move_card_zone(host, card, "battlefield", controller=controller)
    # Haste granted even to noncreature artifacts (Nahiri ruling).
    card.annotations[NAHIRI_HASTE_FIELD] = {
        "schema_version": SCHEMA_VERSION,
        "granted_by": source_card.ref,
        "logical_object_id": card.logical_object_id,
    }
    _deterministic_shuffle(state, controller, seed=seed)

    trigger_id = _next_state_seq(state, "nahiri-return")
    trigger = _make_delayed_trigger(
        trigger_id=trigger_id,
        ref=f"DT-{trigger_id}",
        controller=controller,
        label="Return it to your hand at the beginning of the next end step",
        source_object_id=source_card.object_id,
        source_logical_object_id=source_card.logical_object_id,
        event_kind="step.begin",
        condition={
            "phase": "ending",
            "step": "end",
            NAHIRI_RETURN_FIELD: 1,
            "target_ref": card.ref,
            "target_logical_object_id": card.logical_object_id,
        },
        stack_template={
            "op": NAHIRI_RETURN_FIELD,
            "target_ref": card.ref,
            "target_logical_object_id": card.logical_object_id,
        },
        once=True,
        created_turn_sequence=state.turn_sequence,
        referred_object_ids=[card.object_id],
    )
    state.delayed_triggers.append(trigger)
    return card.ref, trigger


def resolve_nahiri_delayed_return(host: Any, trigger: Any) -> bool:
    """Return the exact entered incarnation to owner's hand at end step (CR 400.7)."""
    if not trigger.active or trigger.condition.get(NAHIRI_RETURN_FIELD) != 1:
        return False
    trigger.active = False
    target_ref = trigger.condition.get("target_ref")
    expected_logical = trigger.condition.get("target_logical_object_id")
    card = _find_card_by_ref(host.state, target_ref)
    if (
        card is None
        or card.zone != "battlefield"
        or card.logical_object_id != expected_logical
    ):
        return False
    _move_card_zone(host, card, "hand")
    return True


# ---------------------------------------------------------------------------
# 7. Nissa, Steward of Elements (0): private look + loyalty-bounded entry
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NissaLookSession:
    """Private top-of-library look result for Nissa 0."""

    controller: str
    top_ref: str | None
    loyalty_used: int
    eligible: bool


def nissa_zero_eligible(card_types: Iterable[str], mana_value: int, loyalty_counters: int) -> bool:
    types = _normalize_types(card_types)
    if "land" in types:
        return True
    if "creature" in types and mana_value <= max(0, loyalty_counters):
        return True
    return False


def inspect_nissa_top_card(
    host: Any,
    controller: str,
    source_card: Any,
    *,
    lki_loyalty: int | None = None,
) -> NissaLookSession:
    """Look privately at top card of library using live loyalty or LKI loyalty (CR 608.2h)."""
    state = host.state
    if source_card is not None and source_card.zone == "battlefield":
        raw = source_card.counters.get("loyalty", 0)
        loyalty_used = raw if type(raw) is int and raw >= 0 else 0
    else:
        loyalty_used = lki_loyalty if type(lki_loyalty) is int and lki_loyalty >= 0 else 0

    lib = state.players[controller].zones["library"]
    if not lib:
        return NissaLookSession(controller=controller, top_ref=None, loyalty_used=loyalty_used, eligible=False)
    top_card = state.cards[lib[-1]]
    eligible = nissa_zero_eligible(_card_types(host, top_card), _card_mana_value(host, top_card), loyalty_used)
    return NissaLookSession(
        controller=controller,
        top_ref=top_card.ref,
        loyalty_used=loyalty_used,
        eligible=eligible,
    )


def project_nissa_look(session: NissaLookSession, *, viewer_seat: str) -> dict[str, Any]:
    """Only controller sees the looked-at card and whether it is eligible."""
    if viewer_seat == session.controller:
        return {
            "visible": True,
            "top_ref": session.top_ref,
            "loyalty_used": session.loyalty_used,
            "eligible": session.eligible,
        }
    return {
        "visible": False,
        "top_ref": None,
        "loyalty_used": session.loyalty_used,
        "eligible": None,
    }


def resolve_nissa_zero(
    host: Any,
    session: NissaLookSession,
    actor: str,
    *,
    put_onto_battlefield: bool = False,
) -> bool:
    """Optionally put the looked-at eligible card onto the battlefield; else keep on top."""
    if actor != session.controller:
        raise LoyaltyResolutionError(f"Only controller {session.controller!r} may decide Nissa 0")
    if not put_onto_battlefield:
        return False
    if session.top_ref is None or not session.eligible:
        raise LoyaltyResolutionError("Top card is not eligible to be put onto the battlefield")
    lib = host.state.players[session.controller].zones["library"]
    if not lib or host.state.cards[lib[-1]].ref != session.top_ref:
        raise LoyaltyResolutionError("Looked-at card is no longer on top of library")
    top_card = host.state.cards[lib[-1]]
    _move_card_zone(host, top_card, "battlefield", controller=session.controller)
    return True


# ---------------------------------------------------------------------------
# 8. Nissa, Steward of Elements (-6): untap up to 2 lands -> 5/5 Elemental flying haste
# ---------------------------------------------------------------------------

def validate_nissa_ultimate_targets(
    host: Any,
    controller: str,
    target_refs: Sequence[str],
) -> tuple[str, ...]:
    refs = tuple(target_refs)
    if len(refs) > 2:
        raise LoyaltyResolutionError("Nissa -6 targets at most two lands")
    if len(set(refs)) != len(refs):
        raise LoyaltyResolutionError("Nissa -6 targets must be distinct")
    for ref in refs:
        card = _find_card_by_ref(host.state, ref)
        if (
            card is None
            or card.zone != "battlefield"
            or card.controller != controller
            or "land" not in _card_types(host, card)
        ):
            raise LoyaltyResolutionError(f"Illegal land target {ref!r} for Nissa -6")
    return refs


def resolve_nissa_ultimate(
    host: Any,
    controller: str,
    target_refs: Sequence[str],
    *,
    target_snapshots: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[str, ...]:
    """Revalidate each target individually (CR 608.2b), untap, animate as 5/5 flying/haste EOT."""
    refs = tuple(target_refs)
    if len(refs) > 2 or len(set(refs)) != len(refs):
        raise LoyaltyResolutionError("Nissa -6 requires up to two distinct targets")
    state = host.state
    animated: list[str] = []
    for ref in refs:
        card = _find_card_by_ref(state, ref)
        snap = target_snapshots.get(ref) if target_snapshots else None
        if (
            card is None
            or not _matches_snapshot(card, snap)
            or card.zone != "battlefield"
            or card.controller != controller
            or "land" not in _card_types(host, card)
        ):
            continue
        card.tapped = False
        card.annotations[NISSA_LAND_ANIMATION_FIELD] = {
            "schema_version": SCHEMA_VERSION,
            "turn_sequence": state.turn_sequence,
            "add_types": ["creature"],
            "add_subtypes": ["elemental"],
            "retain_types": ["land"],
            "base_power": 5,
            "base_toughness": 5,
            "add_keywords": ["flying", "haste"],
        }
        animated.append(card.ref)
    return tuple(animated)


def cleanup_nissa_land_animations(state: Any, *, current_turn_sequence: int) -> int:
    """Remove EOT Nissa land animation effects during cleanup (untap remains)."""
    cleared = 0
    for card in state.cards.values():
        anim = card.annotations.get(NISSA_LAND_ANIMATION_FIELD)
        if isinstance(anim, Mapping) and anim.get("turn_sequence") == current_turn_sequence:
            del card.annotations[NISSA_LAND_ANIMATION_FIELD]
            cleared += 1
    return cleared


# ---------------------------------------------------------------------------
# 9. Ral Zarek (+1): tap target permanent, then untap another target permanent
# ---------------------------------------------------------------------------

def validate_ral_plus_one_targets(host: Any, tap_ref: str, untap_ref: str) -> tuple[str, str]:
    """Two distinct battlefield permanents; tap/untap state does not restrict legality."""
    if tap_ref == untap_ref:
        raise LoyaltyResolutionError("Ral Zarek +1 requires two distinct target permanents")
    tap_card = _find_card_by_ref(host.state, tap_ref)
    untap_card = _find_card_by_ref(host.state, untap_ref)
    if tap_card is None or tap_card.zone != "battlefield":
        raise LoyaltyResolutionError(f"Illegal tap target {tap_ref!r}")
    if untap_card is None or untap_card.zone != "battlefield":
        raise LoyaltyResolutionError(f"Illegal untap target {untap_ref!r}")
    return (tap_ref, untap_ref)


def resolve_ral_plus_one(
    host: Any,
    tap_ref: str,
    untap_ref: str,
    *,
    tap_snapshot: Mapping[str, Any] | None = None,
    untap_snapshot: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Tap target 0 then untap target 1; revalidate each independently (CR 608.2b)."""
    if tap_ref == untap_ref:
        raise LoyaltyResolutionError("Ral Zarek +1 requires two distinct target permanents")
    tap_card = _find_card_by_ref(host.state, tap_ref)
    untap_card = _find_card_by_ref(host.state, untap_ref)
    tap_ok = tap_card is not None and tap_card.zone == "battlefield" and _matches_snapshot(tap_card, tap_snapshot)
    untap_ok = untap_card is not None and untap_card.zone == "battlefield" and _matches_snapshot(untap_card, untap_snapshot)
    if not tap_ok and not untap_ok:
        return {"tapped": None, "untapped": None, "fizzled": True}
    if tap_ok:
        tap_card.tapped = True
    if untap_ok:
        untap_card.tapped = False
    return {
        "tapped": tap_card.ref if tap_ok else None,
        "untapped": untap_card.ref if untap_ok else None,
        "fizzled": False,
    }


# ---------------------------------------------------------------------------
# 10. Ral Zarek (-7): five uncalled coin flips -> extra turns per heads
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class UncalledCoinFlipBatch:
    """CR 705.2 uncalled flips: no player wins or loses these flips (2024-01-12 ruling)."""

    seed: int
    results: tuple[bool, ...]
    heads: int
    called: bool = False
    winner: None = None
    loser: None = None


def flip_uncalled_coins(seed: int, *, count: int = 5) -> UncalledCoinFlipBatch:
    if type(count) is not int or count < 0:
        raise LoyaltyResolutionError("Coin flip count must be a non-negative integer")
    digest = hashlib.sha256(f"p2-ral-coins|{seed}|{count}".encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    results = tuple(bool(rng.getrandbits(1)) for _ in range(count))
    return UncalledCoinFlipBatch(seed=seed, results=results, heads=sum(results))


def resolve_ral_ultimate(
    state: Any,
    controller: str,
    source_ref: str,
    *,
    seed: int,
    count: int = 5,
) -> tuple[UncalledCoinFlipBatch, tuple[Any, ...]]:
    """Flip five uncalled coins and schedule one extra turn for each heads."""
    if controller not in _live_players(state):
        raise LoyaltyResolutionError(f"Controller {controller!r} is not in game")
    batch = flip_uncalled_coins(seed, count=count)
    created: list[Any] = []
    for idx in range(batch.heads):
        turn_id = _next_state_seq(state, f"ral-turn-{idx}")
        entry = _make_turn_entry(
            turn_id=turn_id,
            player=controller,
            source=source_ref,
            created_sequence=state.turn_sequence,
        )
        state.extra_turns.append(entry)
        created.append(entry)
    state.annotations.append({
        "kind": EXTRA_TURN_COIN_FIELD,
        "controller": controller,
        "source_ref": source_ref,
        "seed": seed,
        "results": list(batch.results),
        "heads": batch.heads,
        "called": False,
        "winner": None,
        "loser": None,
    })
    return batch, tuple(created)


# ---------------------------------------------------------------------------
# 11. Ugin, the Ineffable (+1): face-down exile linked to Spirit token(s)
# ---------------------------------------------------------------------------

def resolve_ugin_plus_one(
    host: Any,
    controller: str,
    source_card: Any,
    *,
    token_count: int = 1,
    token_factory: Any = None,
) -> dict[str, Any]:
    """Exile top card face down, create Spirit token(s), link single exiled card to batch."""
    state = host.state
    if controller not in _live_players(state):
        raise LoyaltyResolutionError(f"Controller {controller!r} is not in game")
    if type(token_count) is not int or token_count < 0:
        raise LoyaltyResolutionError("token_count must be a non-negative integer")
    link_id = _next_state_seq(state, "ugin-link")
    lib = state.players[controller].zones["library"]
    exiled_ref: str | None = None
    exiled_logical: str | None = None
    if lib:
        top_card = state.cards[lib[-1]]
        _move_card_zone(host, top_card, "exile", face_down=True)
        top_card.annotations[UGIN_EXILE_LINK_FIELD] = {
            "schema_version": SCHEMA_VERSION,
            "link_id": link_id,
            "owner": controller,
            "source_ref": source_card.ref,
            "logical_object_id": top_card.logical_object_id,
        }
        exiled_ref = top_card.ref
        exiled_logical = top_card.logical_object_id

    state.annotations.append({
        "kind": UGIN_LINK_LEDGER_FIELD,
        "link_id": link_id,
        "owner": controller,
        "exiled_ref": exiled_ref,
        "exiled_logical_object_id": exiled_logical,
        "returned": False,
    })

    token_refs: list[str] = []
    if token_factory is not None:
        for _ in range(token_count):
            tok = token_factory(controller, source_card, link_id)
            tok.annotations[UGIN_TOKEN_LINK_FIELD] = {
                "schema_version": SCHEMA_VERSION,
                "link_id": link_id,
            }
            token_refs.append(tok.ref)

    return {
        "link_id": link_id,
        "exiled_ref": exiled_ref,
        "token_refs": tuple(token_refs),
    }


def project_ugin_exiled_card(card: Any, *, viewer_seat: str) -> dict[str, Any]:
    """Only the original exiling owner may view the face-down card (2019-05-03 ruling)."""
    link = card.annotations.get(UGIN_EXILE_LINK_FIELD)
    owner = link.get("owner") if isinstance(link, Mapping) else card.owner
    if viewer_seat == owner:
        return {
            "visible": True,
            "ref": card.ref,
            "printed_name": card.printed_name,
            "face_down": card.face_down,
        }
    return {
        "visible": False,
        "ref": None,
        "printed_name": None,
        "face_down": True,
    }


def handle_ugin_token_departure(host: Any, departed_token: Any) -> str | None:
    """Return the linked exiled card to owner's hand the FIRST time a linked token leaves."""
    tok_link = departed_token.annotations.get(UGIN_TOKEN_LINK_FIELD)
    if not isinstance(tok_link, Mapping):
        return None
    link_id = tok_link.get("link_id")
    state = host.state
    ledger = next(
        (
            row for row in state.annotations
            if isinstance(row, dict)
            and row.get("kind") == UGIN_LINK_LEDGER_FIELD
            and row.get("link_id") == link_id
        ),
        None,
    )
    if ledger is None or ledger.get("returned") is True:
        return None
    ledger["returned"] = True
    exiled_ref = ledger.get("exiled_ref")
    if exiled_ref is None:
        return None
    card = _find_card_by_ref(state, exiled_ref)
    if (
        card is None
        or card.zone != "exile"
        or card.logical_object_id != ledger.get("exiled_logical_object_id")
    ):
        return None
    _move_card_zone(host, card, "hand", face_down=False)
    card.annotations.pop(UGIN_EXILE_LINK_FIELD, None)
    return card.ref


# ---------------------------------------------------------------------------
# 12. Ajani, Strength of the Pride (0): life-threshold board exile
# ---------------------------------------------------------------------------

def ajani_zero_condition_met(life_total: int, starting_life: int, *, threshold: int = 15) -> bool:
    """Return True iff player (or 2HG team) has at least ``threshold`` more than starting life."""
    return life_total >= starting_life + threshold


def resolve_ajani_zero(
    host: Any,
    controller: str,
    source_card: Any,
    *,
    source_snapshot: Mapping[str, Any] | None = None,
    team_life_override: int | None = None,
    starting_life_override: int | None = None,
) -> dict[str, Any]:
    """Check condition at resolution; if met, exile Ajani and opponents' artifacts/creatures."""
    state = host.state
    if starting_life_override is not None:
        starting_life = starting_life_override
    elif hasattr(state, "config") and hasattr(state.config, "starting_life"):
        starting_life = int(state.config.starting_life)
    else:
        starting_life = int(getattr(state, "starting_life", 40))
    current_life = (
        team_life_override
        if team_life_override is not None
        else int(state.players[controller].life)
    )
    if not ajani_zero_condition_met(current_life, starting_life):
        return {"triggered": False, "exiled_refs": ()}

    to_exile: list[Any] = []
    if (
        source_card is not None
        and source_card.zone == "battlefield"
        and _matches_snapshot(source_card, source_snapshot)
    ):
        to_exile.append(source_card)

    for card in _sort_deterministic(state.cards.values()):
        if card.zone != "battlefield" or card.controller == controller:
            continue
        types = _card_types(host, card)
        if "artifact" in types or "creature" in types:
            to_exile.append(card)

    exiled_refs: list[str] = []
    seen: set[str] = set()
    for card in to_exile:
        if card.object_id in seen:
            continue
        seen.add(card.object_id)
        _move_card_zone(host, card, "exile")
        exiled_refs.append(card.ref)

    return {"triggered": True, "exiled_refs": tuple(exiled_refs)}


# ---------------------------------------------------------------------------
# Family registry summary helper
# ---------------------------------------------------------------------------

def family_capability_summary() -> dict[str, Any]:
    """Return closed summary of cards, specs, and capability IDs for this family."""
    return {
        "family": FAMILY_ID,
        "schema_version": SCHEMA_VERSION,
        "cards_covered": CARDS_COVERED,
        "already_exact_cards": ALREADY_EXACT_CARDS,
        "capability_ids": tuple(spec.capability_id for spec in RESIDUAL_ABILITY_SPECS),
        "spec_count": len(RESIDUAL_ABILITY_SPECS),
    }


__all__ = [
    "ALREADY_EXACT_CARDS",
    "CAP_AJANI_LIFE_BOARD_EXILE",
    "CAP_GIDEON_ATTACK_REQ",
    "CAP_JACE_ATTACK_SHRINK",
    "CAP_JACE_EACH_PLAYER_SEARCH",
    "CAP_JACE_PILE_SPLIT",
    "CAP_NAHIRI_DISJUNCTIVE_EXILE",
    "CAP_NAHIRI_TUTOR_BOUNCE",
    "CAP_NISSA_LAND_ANIMATION",
    "CAP_NISSA_TOP_LOOK_LOYALTY",
    "CAP_RAL_COIN_EXTRA_TURNS",
    "CAP_RAL_TAP_UNTAP",
    "CAP_UGIN_FACE_DOWN_SPIRIT",
    "CARDS_COVERED",
    "FAMILY_ID",
    "GIDEON_ATTACK_REQ_FIELD",
    "JACE_ATTACK_SHRINK_EVENT",
    "JACE_ATTACK_SHRINK_FIELD",
    "JACE_FREE_CAST_FIELD",
    "NAHIRI_HASTE_FIELD",
    "NAHIRI_RETURN_FIELD",
    "NISSA_LAND_ANIMATION_FIELD",
    "RESIDUAL_ABILITY_SPECS",
    "SCHEMA_VERSION",
    "UGIN_EXILE_LINK_FIELD",
    "UGIN_LINK_LEDGER_FIELD",
    "UGIN_TOKEN_LINK_FIELD",
    "JaceUltimateSession",
    "LoyaltyActivationError",
    "LoyaltyAbilitySpec",
    "LoyaltyResolutionError",
    "NissaLookSession",
    "PileSplitSession",
    "UncalledCoinFlipBatch",
    "advance_gideon_requirements_on_turn_start",
    "ajani_zero_condition_met",
    "apply_jace_attack_shrink",
    "build_jace_free_cast_descriptor",
    "choose_pile_and_commit",
    "cleanup_nissa_land_animations",
    "commit_loyalty_activation",
    "expire_jace_attack_shrink_triggers",
    "expire_jace_free_cast_permissions",
    "family_capability_summary",
    "flip_uncalled_coins",
    "gideon_required_defender",
    "handle_ugin_token_departure",
    "inspect_nissa_top_card",
    "install_gideon_attack_requirement",
    "install_jace_attack_shrink",
    "is_jace_attack_shrink_active",
    "is_nonland_card",
    "jace_attack_shrink_power_delta",
    "nahiri_minus_two_target_legal",
    "nahiri_tutor_eligible",
    "nissa_zero_eligible",
    "project_jace_ultimate_search_library",
    "project_nissa_look",
    "project_pile_split",
    "project_private_card_set",
    "project_ugin_exiled_card",
    "resolve_ajani_zero",
    "resolve_jace_ultimate_search",
    "resolve_nahiri_delayed_return",
    "resolve_nahiri_exile",
    "resolve_nahiri_ultimate",
    "resolve_nissa_ultimate",
    "resolve_nissa_zero",
    "resolve_ral_plus_one",
    "resolve_ral_ultimate",
    "resolve_ugin_plus_one",
    "separate_into_piles",
    "snapshot_lki_loyalty",
    "start_jace_pile_split",
    "validate_loyalty_activation",
    "validate_nissa_ultimate_targets",
    "validate_ral_plus_one_targets",
]
