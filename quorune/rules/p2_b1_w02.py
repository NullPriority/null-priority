"""Ruling-faithful rule helpers for P2 Batch 1 Worker ``p2-w02`` (bundle ``p2-b1-08``).

Covers six Commander cards:
1. ``Havoc Eater`` (MKC) — ETB per-opponent up-to-one goad + total-power +1/+1 counters.
2. ``Tesak, Judith's Hellhound`` (MKC) — Other Dogs unleash grant, unleash rulings, attack mana.
3. ``Breeches, Brazen Plunderer`` (LCC) — Pirate damage-to-opponents impulse exile & cast permission.
4. ``Fathom Fleet Captain`` (LCC) — Attack intervening-if nontoken Pirate, pay {2} once for token.
5. ``Zara, Renegade Recruiter`` (LCC) — Defending-hand creature tapped & attacking + delayed return.
6. ``Davros, Dalek Creator`` (WHO) — End-step Dalek token + sequential villainous choices.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .p2_common import apnap_order, has_subtype, is_creature, non_empty_str, require_nonneg_int

CAP_HAVOC_EATER = "combat.goad.havoc_eater_etb_counters"
CAP_TESAK_DOG_UNLEASH = "static.keyword_grant.other_dogs_unleash"
CAP_BREECHES_PIRATE_IMPULSE = "trigger.damage.breeches_pirate_opponent_impulse_exile"
CAP_FATHOM_FLEET_CAPTAIN = "trigger.attack.fathom_fleet_captain_pay_pirate_token"
CAP_ZARA_RENEGADE_RECRUITER = "trigger.attack.zara_defending_hand_sneak_attack"
CAP_DAVROS_DALEK_CREATOR = "trigger.end_step.davros_dalek_villainous_choice"

__all__ = [
    "BREECHES_EXILE_PLAY_INCARNATION_FIELD",
    "BREECHES_IMPULSE_HANDLER_ID",
    "BREECHES_IMPULSE_OP",
    "BREECHES_RUNTIME_DEPS",
    "CAP_BREECHES_PIRATE_IMPULSE",
    "CAP_DAVROS_DALEK_CREATOR",
    "CAP_FATHOM_FLEET_CAPTAIN",
    "CAP_HAVOC_EATER",
    "CAP_TESAK_DOG_UNLEASH",
    "CAP_ZARA_RENEGADE_RECRUITER",
    "FATHOM_CAPTAIN_ATTACK_HANDLER_ID",
    "FATHOM_CAPTAIN_ATTACK_OP",
    "FATHOM_CAPTAIN_RUNTIME_DEPS",
    "FATHOM_CAPTAIN_TOKEN_HANDLER_ID",
    "FATHOM_CAPTAIN_TOKEN_OP",
    "HAVOC_EATER_ETB_HANDLER_ID",
    "HAVOC_EATER_ETB_OP",
    "HAVOC_EATER_RUNTIME_DEPS",
    "bind_breeches_pirate_impulse",
    "bind_fathom_fleet_captain_attack",
    "bind_havoc_eater_etb",
    "breeches_can_play_exiled",
    "breeches_damage_event_triggers",
    "controls_another_nontoken_pirate_on_engine",
    "davros_qualifying_opponents",
    "fathom_fleet_captain_intervening_if",
    "fathom_fleet_captain_should_trigger",
    "resolve_breeches_trigger",
    "resolve_davros_end_step",
    "resolve_fathom_fleet_captain_trigger",
    "resolve_havoc_eater_etb",
    "resolve_tesak_attack_mana",
    "resolve_zara_attack_trigger",
    "resolve_zara_delayed_return",
    "tesak_grants_unleash",
    "tesak_unleash_can_block",
    "tesak_unleash_entry_choice",
    "zara_defending_player",
]


def _normalize_id(obj: Mapping[str, Any]) -> str | None:
    raw = obj.get("id")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


def _is_on_battlefield(obj: Mapping[str, Any]) -> bool:
    zone = obj.get("zone", "battlefield")
    return isinstance(zone, str) and zone.strip().casefold() == "battlefield"


# ---------------------------------------------------------------------------
# 1. Havoc Eater (CR 701.38, CR 107.1b)
# ---------------------------------------------------------------------------


def resolve_havoc_eater_etb(
    controller: str,
    opponents: Sequence[str],
    target_by_opponent: Mapping[str, Any],
    creatures_by_id: Mapping[str, Mapping[str, Any]],
    *,
    source_on_battlefield: bool = True,
    source_id: str = "havoc_eater",
    current_turn: int = 1,
) -> dict[str, Any]:
    """Resolve Havoc Eater's ETB goad and +1/+1 counter placement.

    For each opponent, up to one target creature that opponent controls may be
    chosen. Targets that have left the battlefield, changed controller, stopped
    being creatures, or become untargetable before resolution are skipped and
    do not contribute power. Total negative power clamps to 0 counters (CR 107.1b).
    """
    ctrl = non_empty_str(controller, "controller")
    require_nonneg_int(current_turn, "current_turn")
    if not isinstance(target_by_opponent, Mapping):
        raise ValueError("target_by_opponent must be a mapping")
    if not isinstance(creatures_by_id, Mapping):
        raise ValueError("creatures_by_id must be a mapping")

    goaded: list[dict[str, Any]] = []
    ignored_illegal: list[str] = []
    total_power = 0

    for opp in opponents:
        if not isinstance(opp, str) or not opp.strip():
            raise ValueError("opponent seat must be a non-empty string")
        if opp == ctrl:
            continue
        raw_target = target_by_opponent.get(opp)
        if raw_target is None:
            continue
        if isinstance(raw_target, (list, tuple, set, frozenset)):
            if len(raw_target) == 0:
                continue
            if len(raw_target) > 1:
                raise ValueError(f"Havoc Eater allows at most one target creature for opponent {opp!r}")
            target_id = next(iter(raw_target))
        else:
            target_id = raw_target
        if not isinstance(target_id, str) or not target_id.strip():
            raise ValueError(f"target_id for opponent {opp!r} must be a non-empty string or None")

        obj = creatures_by_id.get(target_id)
        if (
            obj is None
            or not _is_on_battlefield(obj)
            or not is_creature(obj)
            or obj.get("controller") != opp
            or obj.get("can_be_targeted", True) is False
        ):
            ignored_illegal.append(target_id)
            continue

        power = obj.get("power", 0)
        if type(power) is not int:
            raise ValueError(f"creature {target_id!r} power must be an exact int")
        goaded.append(
            {
                "creature_id": target_id,
                "controller": opp,
                "goaded_by": ctrl,
                "goaded_turn": current_turn,
                "power": power,
            }
        )
        total_power += power

    counters_added = max(0, total_power) if source_on_battlefield else 0
    return {
        "source_id": source_id,
        "controller": ctrl,
        "goaded": tuple(goaded),
        "ignored_illegal": tuple(ignored_illegal),
        "total_power": total_power,
        "counters_added": counters_added,
        "counter_type": "+1/+1",
    }


# ---------------------------------------------------------------------------
# 2. Tesak, Judith's Hellhound (CR 702.98, Rulings 20742-20746)
# ---------------------------------------------------------------------------


def tesak_grants_unleash(
    source_controller: str,
    candidate: Mapping[str, Any],
    *,
    source_id: str = "tesak",
) -> bool:
    """Return True iff Tesak grants unleash to ``candidate`` ('Other Dogs you control')."""
    ctrl = non_empty_str(source_controller, "source_controller")
    if not _is_on_battlefield(candidate):
        return False
    if candidate.get("controller") != ctrl:
        return False
    if _normalize_id(candidate) == source_id:
        return False
    if not is_creature(candidate):
        return False
    return has_subtype(candidate, "dog")


def tesak_unleash_entry_choice(
    has_unleash: bool,
    choose_counter: bool,
    *,
    origin_zone: str = "stack",
) -> dict[str, Any]:
    """Evaluate unleash's replacement entry choice (Rulings 20742, 20746)."""
    zone = non_empty_str(origin_zone, "origin_zone")
    entered_with_counter = bool(has_unleash and choose_counter)
    return {
        "origin_zone": zone,
        "applied_as_replacement": bool(has_unleash),
        "can_respond_to_choice": False,
        "plus_one_counters_added": 1 if entered_with_counter else 0,
    }


def tesak_unleash_can_block(
    has_unleash: bool,
    plus_one_counters: int,
    *,
    already_blocking: bool = False,
) -> bool:
    """Check unleash blocking restriction (Rulings 20743, 20745)."""
    require_nonneg_int(plus_one_counters, "plus_one_counters")
    if already_blocking:
        # Ruling 20743: Adding a +1/+1 counter to an already-blocking creature
        # with unleash does not remove it from combat.
        return True
    if has_unleash and plus_one_counters > 0:
        # Ruling 20745: ANY +1/+1 counter prevents blocking.
        return False
    return True


def resolve_tesak_attack_mana(
    attacking_creatures: Sequence[Mapping[str, Any]],
    *,
    source_id: str = "tesak",
    source_on_battlefield: bool = True,
    source_attacking: bool = True,
) -> dict[str, Any]:
    """Count attacking creatures at resolution to determine {R} added (Ruling 20744)."""
    count = 0
    seen_source = False
    for obj in attacking_creatures:
        if not _is_on_battlefield(obj):
            continue
        if not is_creature(obj):
            continue
        if not obj.get("attacking", False):
            continue
        oid = _normalize_id(obj)
        if oid == source_id:
            seen_source = True
            if not source_on_battlefield or not source_attacking:
                continue
        count += 1
    if source_on_battlefield and source_attacking and not seen_source:
        # If the caller tracked Tesak separately from the sequence, do not double-count
        # when absent; callers pass the live battlefield attacking list.
        pass
    return {
        "source_id": source_id,
        "color": "R",
        "amount": count,
    }


# ---------------------------------------------------------------------------
# 3. Breeches, Brazen Plunderer (Rulings 74337-74341)
# ---------------------------------------------------------------------------


def breeches_damage_event_triggers(
    controller: str,
    damage_events: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Evaluate a single damage batch for Breeches's trigger.

    Triggers once whenever one or more Pirates you control deal damage (combat
    or noncombat) to your opponents, collecting the distinct damaged opponents
    in order (Ruling 74340).
    """
    ctrl = non_empty_str(controller, "controller")
    damaged_opponents: list[str] = []
    seen: set[str] = set()
    qualifying_sources: list[str] = []

    for ev in damage_events:
        amount = ev.get("amount", 0)
        if type(amount) is not int or amount <= 0:
            continue
        recipient = ev.get("recipient")
        if not isinstance(recipient, str) or not recipient.strip() or recipient == ctrl:
            continue
        source = ev.get("source")
        if not isinstance(source, Mapping):
            continue
        if source.get("controller") != ctrl:
            continue
        if not has_subtype(source, "pirate"):
            continue
        sid = _normalize_id(source)
        if sid:
            qualifying_sources.append(sid)
        if recipient not in seen:
            seen.add(recipient)
            damaged_opponents.append(recipient)

    return {
        "triggered": bool(damaged_opponents),
        "trigger_count": 1 if damaged_opponents else 0,
        "damaged_opponents": tuple(damaged_opponents),
        "qualifying_sources": tuple(qualifying_sources),
    }


def resolve_breeches_trigger(
    controller: str,
    damaged_opponents: Sequence[str],
    libraries: Mapping[str, Sequence[Mapping[str, Any]]],
    *,
    turn_number: int = 1,
) -> dict[str, Any]:
    """Exile the top card of each damaged opponent's library with impulse play permission."""
    ctrl = non_empty_str(controller, "controller")
    require_nonneg_int(turn_number, "turn_number")
    exiled: list[dict[str, Any]] = []
    updated_libraries: dict[str, tuple[Mapping[str, Any], ...]] = {
        k: tuple(v) for k, v in libraries.items()
    }

    seen: set[str] = set()
    for opp in damaged_opponents:
        if opp == ctrl or opp in seen:
            continue
        seen.add(opp)
        lib = list(updated_libraries.get(opp, ()))
        if not lib:
            continue
        top_card = lib.pop(0)
        updated_libraries[opp] = tuple(lib)
        exiled.append(
            {
                "owner": opp,
                "controller": ctrl,
                "card": top_card,
                "zone": "exile",
                "expires_end_of_turn": turn_number,
                "any_color_mana": True,
                "normal_timing": True,
                "requires_land_play": True,
                "pay_all_costs": True,
            }
        )

    return {
        "controller": ctrl,
        "exiled_permissions": tuple(exiled),
        "libraries": updated_libraries,
    }


def breeches_can_play_exiled(
    permission: Mapping[str, Any],
    *,
    current_turn: int,
    is_land_card: bool,
    land_plays_remaining: int = 0,
    is_main_phase_empty_stack: bool = True,
    has_flash_or_instant: bool = False,
    controller_left_game: bool = False,
    owner_left_game: bool = False,
) -> bool:
    """Enforce Rulings 74337, 74338, and 74341 on playing Breeches-exiled cards."""
    require_nonneg_int(current_turn, "current_turn")
    require_nonneg_int(land_plays_remaining, "land_plays_remaining")
    if controller_left_game or owner_left_game:
        return False
    if permission.get("zone") != "exile":
        return False
    if current_turn != permission.get("expires_end_of_turn"):
        return False
    if is_land_card:
        return is_main_phase_empty_stack and land_plays_remaining > 0
    return is_main_phase_empty_stack or has_flash_or_instant


# ---------------------------------------------------------------------------
# 4. Fathom Fleet Captain (CR 603.4, Rulings 39164-39165)
# ---------------------------------------------------------------------------


def fathom_fleet_captain_intervening_if(
    controller: str,
    permanents: Sequence[Mapping[str, Any]],
    *,
    source_id: str = "fathom_fleet_captain",
) -> bool:
    """Return True iff controller controls another nontoken Pirate on the battlefield."""
    ctrl = non_empty_str(controller, "controller")
    for obj in permanents:
        if not _is_on_battlefield(obj):
            continue
        if obj.get("controller") != ctrl:
            continue
        if _normalize_id(obj) == source_id:
            continue
        if obj.get("token", False):
            continue
        if has_subtype(obj, "pirate"):
            return True
    return False


def fathom_fleet_captain_should_trigger(
    controller: str,
    permanents: Sequence[Mapping[str, Any]],
    *,
    source_id: str = "fathom_fleet_captain",
) -> bool:
    """Intervening-if trigger check on attack (Ruling 39165)."""
    return fathom_fleet_captain_intervening_if(controller, permanents, source_id=source_id)


def resolve_fathom_fleet_captain_trigger(
    controller: str,
    permanents: Sequence[Mapping[str, Any]],
    *,
    mana_available: int = 0,
    choose_pay: bool = True,
    source_id: str = "fathom_fleet_captain",
) -> dict[str, Any]:
    """Resolve Fathom Fleet Captain's attack trigger (Rulings 39164, 39165)."""
    ctrl = non_empty_str(controller, "controller")
    require_nonneg_int(mana_available, "mana_available")
    if not fathom_fleet_captain_intervening_if(ctrl, permanents, source_id=source_id):
        return {
            "controller": ctrl,
            "condition_met": False,
            "mana_paid": 0,
            "tokens_created": (),
        }
    if not choose_pay or mana_available < 2:
        return {
            "controller": ctrl,
            "condition_met": True,
            "mana_paid": 0,
            "tokens_created": (),
        }
    # Ruling 39164: May pay {2} only once per trigger resolution.
    token = {
        "name": "Pirate",
        "controller": ctrl,
        "colors": ("B",),
        "types": ("creature",),
        "subtypes": ("pirate",),
        "power": 2,
        "toughness": 2,
        "keywords": ("menace",),
        "token": True,
    }
    return {
        "controller": ctrl,
        "condition_met": True,
        "mana_paid": 2,
        "tokens_created": (token,),
    }


# ---------------------------------------------------------------------------
# 5. Zara, Renegade Recruiter (Rulings 65045-65049)
# ---------------------------------------------------------------------------


def zara_defending_player(attacked_target: Mapping[str, Any]) -> str:
    """Resolve the defending player for an attacker target (Ruling 65045)."""
    kind = str(attacked_target.get("kind", "player")).casefold()
    if kind == "player":
        return non_empty_str(attacked_target.get("player"), "attacked_target.player")
    if kind == "planeswalker":
        return non_empty_str(attacked_target.get("controller"), "attacked_target.controller")
    raise ValueError(f"Unsupported attacked_target kind: {kind!r}")


def resolve_zara_attack_trigger(
    controller: str,
    defending_player: str,
    defending_hand: Sequence[Mapping[str, Any]],
    *,
    chosen_card_id: str | None = None,
    target_planeswalker_id: str | None = None,
    next_end_step_id: str = "next_end_step",
) -> dict[str, Any]:
    """Resolve Zara's attack trigger (Rulings 65045-65048)."""
    ctrl = non_empty_str(controller, "controller")
    defender = non_empty_str(defending_player, "defending_player")
    end_step = non_empty_str(next_end_step_id, "next_end_step_id")

    revealed_to_controller = tuple(defending_hand)
    if chosen_card_id is None:
        return {
            "controller": ctrl,
            "defending_player": defender,
            "revealed_to_controller": revealed_to_controller,
            "entered_permanent": None,
            "delayed_return": None,
        }

    chosen = next(
        (card for card in defending_hand if _normalize_id(card) == chosen_card_id),
        None,
    )
    if chosen is None:
        raise ValueError(f"Card {chosen_card_id!r} is not in defending player's hand")
    if not is_creature(chosen):
        raise ValueError(f"Card {chosen_card_id!r} is not a creature card")

    # Ruling 65047: Defender / "can't attack" restrictions do not prevent entering attacking.
    # Ruling 65046: Never declared as an attacker, so attack triggers do NOT fire.
    entered = {
        "id": chosen_card_id,
        "owner": chosen.get("owner", defender),
        "controller": ctrl,
        "zone": "battlefield",
        "tapped": True,
        "attacking": True,
        "attacking_target": target_planeswalker_id or defender,
        "triggers_attack_abilities": False,
        "ignores_cant_attack_restrictions": True,
        "card": chosen,
    }
    delayed_return = {
        "card_id": chosen_card_id,
        "owner": entered["owner"],
        "controller": ctrl,
        "trigger_at": end_step,
        "destination": "owner_hand",
    }
    return {
        "controller": ctrl,
        "defending_player": defender,
        "revealed_to_controller": revealed_to_controller,
        "entered_permanent": entered,
        "delayed_return": delayed_return,
    }


def resolve_zara_delayed_return(
    delayed_return: Mapping[str, Any],
    *,
    still_on_battlefield: bool = True,
    controller_left_game: bool = False,
    owner_left_game: bool = False,
) -> dict[str, Any]:
    """Resolve Zara's delayed return trigger (Rulings 65048, 65049)."""
    card_id = non_empty_str(delayed_return.get("card_id"), "card_id")
    owner = non_empty_str(delayed_return.get("owner"), "owner")
    if owner_left_game:
        return {"card_id": card_id, "owner": owner, "action": "leave_game_with_owner"}
    if controller_left_game:
        return {"card_id": card_id, "owner": owner, "action": "exile"}
    if not still_on_battlefield:
        # Ruling 65048: If it left the battlefield, it stays where it is.
        return {"card_id": card_id, "owner": owner, "action": "no_op_left_battlefield"}
    return {"card_id": card_id, "owner": owner, "action": "return_to_owner_hand"}


# ---------------------------------------------------------------------------
# 6. Davros, Dalek Creator (Rulings 12019-12021)
# ---------------------------------------------------------------------------


def davros_qualifying_opponents(
    controller: str,
    seats: Sequence[str],
    life_lost_this_turn: Mapping[str, int],
) -> tuple[str, ...]:
    """Return opponents who lost 3+ life this turn in turn order (Ruling 12019)."""
    ctrl = non_empty_str(controller, "controller")
    ordered = apnap_order(seats, ctrl)
    result: list[str] = []
    for seat in ordered:
        if seat == ctrl:
            continue
        lost = life_lost_this_turn.get(seat, 0)
        if type(lost) is not int:
            raise ValueError(f"life_lost_this_turn[{seat!r}] must be an exact int")
        if lost >= 3:
            result.append(seat)
    return tuple(result)


def resolve_davros_end_step(
    controller: str,
    seats: Sequence[str],
    life_lost_this_turn: Mapping[str, int],
    choices_by_opponent: Mapping[str, str],
    *,
    opponent_hand_sizes: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Resolve Davros's end-step token and sequential villainous choices (Rulings 12019-12021)."""
    ctrl = non_empty_str(controller, "controller")
    qualifying = davros_qualifying_opponents(ctrl, seats, life_lost_this_turn)
    hands = opponent_hand_sizes or {}

    tokens: list[dict[str, Any]] = []
    if qualifying:
        # At most one 3/3 black Dalek artifact creature token with menace regardless
        # of how many opponents lost 3 or more life.
        tokens.append(
            {
                "name": "Dalek",
                "controller": ctrl,
                "colors": ("B",),
                "types": ("artifact", "creature"),
                "subtypes": ("dalek",),
                "power": 3,
                "toughness": 3,
                "keywords": ("menace",),
                "token": True,
            }
        )

    controller_draws = 0
    opponent_discards: dict[str, int] = {}
    resolution_log: list[dict[str, Any]] = []

    for opp in qualifying:
        choice = choices_by_opponent.get(opp)
        if choice not in ("draw", "discard"):
            raise ValueError(
                f"Invalid villainous choice for opponent {opp!r}: {choice!r} (expected 'draw' or 'discard')"
            )
        # Ruling 12020: Either option is always legal, even if impossible (e.g. discard with empty hand).
        # Ruling 12021: Choice is made first, then its action is performed before the next opponent.
        if choice == "draw":
            controller_draws += 1
            performed = {"controller_drew": 1, "opponent_discarded": 0}
        else:
            hand_size = hands.get(opp, 0)
            require_nonneg_int(hand_size, f"opponent_hand_sizes[{opp!r}]")
            discarded = 1 if hand_size > 0 else 0
            opponent_discards[opp] = discarded
            performed = {"controller_drew": 0, "opponent_discarded": discarded}

        resolution_log.append(
            {
                "opponent": opp,
                "choice": choice,
                "performed": performed,
            }
        )

    return {
        "controller": ctrl,
        "qualifying_opponents": qualifying,
        "tokens_created": tuple(tokens),
        "controller_draws": controller_draws,
        "opponent_discards": opponent_discards,
        "resolution_log": tuple(resolution_log),
    }


# ---------------------------------------------------------------------------
# Stage B Real Runtime Wiring constants & occurrence binders (p2-sb-05)
# ---------------------------------------------------------------------------

HAVOC_EATER_ETB_OP = "p2_b1_w02_havoc_eater_etb"
HAVOC_EATER_ETB_HANDLER_ID = "choice.p2-b1-w02.havoc-eater-etb.v1"
HAVOC_EATER_RUNTIME_DEPS: tuple[str, ...] = (
    "combat.goad.fixed_instruction",
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

FATHOM_CAPTAIN_ATTACK_OP = "p2_b1_w02_fathom_fleet_captain_attack"
FATHOM_CAPTAIN_ATTACK_HANDLER_ID = "choice.p2-b1-w02.fathom-fleet-captain-attack.v1"
FATHOM_CAPTAIN_TOKEN_OP = "p2_b1_w02_fathom_fleet_captain_token"
FATHOM_CAPTAIN_TOKEN_HANDLER_ID = "token.p2-b1-w02.fathom-fleet-captain-token.v1"
FATHOM_CAPTAIN_RUNTIME_DEPS: tuple[str, ...] = (
    "combat.block.menace",
    "trigger.event.normalized_self_attack",
    "trigger.placement.apnap",
)

BREECHES_IMPULSE_OP = "p2_b1_w02_breeches_pirate_impulse"
BREECHES_IMPULSE_HANDLER_ID = "trigger.p2-b1-w02.breeches-pirate-impulse.v1"
BREECHES_EXILE_PLAY_INCARNATION_FIELD = "p2_b1_w02_breeches_exile_play_incarnation"
BREECHES_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)


def controls_another_nontoken_pirate_on_engine(host: Any, source: Any, controller: str | None = None) -> bool:
    """Check CR 603.4 intervening-if for Fathom Fleet Captain on a live engine."""
    ctrl = controller if isinstance(controller, str) and controller else getattr(source, "controller", None)
    if not isinstance(ctrl, str) or not ctrl:
        return False
    source_object_id = getattr(source, "object_id", None)
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller != ctrl:
            continue
        if source_object_id is not None and card.object_id == source_object_id:
            continue
        if getattr(card, "is_token", False):
            continue
        data = host._effective_card_data(card)
        _types, subtypes, _supertypes = host._type_parts(str(data.get("type_line") or ""))
        if "pirate" in {str(s).casefold() for s in subtypes}:
            return True
    return False


def bind_havoc_eater_etb(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Havoc Eater's ETB trigger to its controller, source identity, and opponents."""
    from ..team import TeamLedger

    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Havoc Eater ETB trigger requires a resolving triggered ability")
    ledger = TeamLedger.read(host.state)
    opponents = [
        seat for seat in host.apnap_order() if seat != item.controller and ledger.are_opponents(item.controller, seat)
    ]
    source_card = host.state.cards.get(item.source_object_id or "")
    source_ref = source_card.ref if source_card is not None else item.context.get("source")
    source_logical = (
        item.context.get("source_logical_object_id")
        or (source_card.logical_object_id if source_card is not None else None)
    )
    bound = dict(raw_effect)
    bound.update(
        {
            "op": HAVOC_EATER_ETB_OP,
            "p2_b1_w02_version": 1,
            "player": item.controller,
            "source_ref": source_ref,
            "source_object_id": item.source_object_id,
            "source_logical_object_id": source_logical,
            "opponents": opponents,
        }
    )
    return bound


def bind_fathom_fleet_captain_attack(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Fathom Fleet Captain's attack trigger to its source identity and {2} payment."""
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Fathom Fleet Captain attack trigger requires a resolving triggered ability")
    source_card = host.state.cards.get(item.source_object_id or "")
    source_ref = source_card.ref if source_card is not None else item.context.get("source")
    bound = dict(raw_effect)
    bound.update(
        {
            "op": FATHOM_CAPTAIN_ATTACK_OP,
            "p2_b1_w02_version": 1,
            "player": item.controller,
            "source_ref": source_ref,
            "source_object_id": item.source_object_id,
            "cost": {"GENERIC": 2},
        }
    )
    return bound


def bind_breeches_pirate_impulse(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind Breeches's Pirate damage-batch trigger to the distinct damaged opponents."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Breeches impulse trigger requires a resolving triggered ability")
    damaged = item.context.get("damaged_opponents")
    if not isinstance(damaged, (list, tuple)) or any(not isinstance(seat, str) or not seat for seat in damaged):
        raise ValueError("Breeches impulse trigger requires damaged_opponents list")
    bound = dict(raw_effect)
    bound.update(
        {
            "op": BREECHES_IMPULSE_OP,
            "p2_b1_w02_version": 1,
            "player": item.controller,
            "damaged_opponents": list(dict.fromkeys(damaged)),
        }
    )
    return bound
