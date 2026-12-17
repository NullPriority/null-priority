from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from .carddb import CardDatabase
from .commander_pairing import validated_commander_counts
from .rules.commander_companion_roles import validate_commander_companion_roles
from .deck import DeckDefinition
from .commander_damage_identity_model import PhysicalCommanderDamageIdentity,PhysicalCommanderDamageIdentities
from .model import (
    CONTROL_HISTORY_VERSION,
    CardInstance,
    GameConfig,
    GameState,
    PlayerState,
    TurnHistory,
)
from .mandatory_loop_model import MandatoryLinkedLoopWatch
from .spell_resolution_name_model import SpellResolutionNameLedger
from .spell_cast_name_model import SpellCastNameHistory


COMMANDER_DAMAGE_IDENTITY_VERSION = 2
_LIBRARY_ZONE = "library"


class CommanderIdentityError(ValueError):
    """A Commander designation or historical identity mode is invalid."""


class CommanderCardView(Protocol):
    object_id: str
    oracle_id: str
    printed_name: str
    owner: str
    is_commander: bool
    commander_designation_id: str | None


class CommanderStateView(Protocol):
    cards: Mapping[str, CommanderCardView]
    commander_damage_identity_version: int | None


@dataclass(frozen=True, slots=True)
class CommanderDamageSource:
    """Public identity for one designated physical commander card."""

    damage_key: str
    designation_id: str | None
    oracle_id: str
    printed_name: str
    owner: str
    legacy_oracle_identity: bool = False


def commander_designation_id(seat: str, ordinal: int) -> str:
    """Return the deterministic game-local identity of a commander card."""

    normalized_seat = str(seat).strip()
    if not normalized_seat or type(ordinal) is not int or ordinal < 1:
        raise CommanderIdentityError(
            "Commander designations require a seat and positive ordinal"
        )
    return f"commander:{normalized_seat}:{ordinal}"


def commander_damage_key(
    *,
    source_is_commander: bool,
    designation_id: str | None,
    oracle_id: str | None,
    identity_version: int | None,
) -> str | None:
    """Select the CR 903.10a ledger key without consulting mutable state.

    New games use the physical card's designation. Historical Game Record v3
    checkpoints that predate the additive identity field retain their former
    Oracle-ID ledger semantics so replay hashes are not silently reinterpreted.
    """

    if not source_is_commander:
        return None
    if identity_version is None:
        legacy = str(oracle_id or "")
        if not legacy:
            raise CommanderIdentityError(
                "Legacy commander damage lost its Oracle identity"
            )
        return legacy
    if identity_version != COMMANDER_DAMAGE_IDENTITY_VERSION:
        raise CommanderIdentityError(
            "Unsupported commander damage identity version "
            f"{identity_version!r}"
        )
    designation = str(designation_id or "")
    if not designation:
        raise CommanderIdentityError(
            "Commander damage lost its physical designation identity"
        )
    return designation


def commander_damage_keys(*,source_is_commander,designation_id,oracle_id,identity_version,physical_identities=None):
    """Map one source to each physical ledger without multiplying damage."""
    if physical_identities is None:
        key=commander_damage_key(source_is_commander=source_is_commander,designation_id=designation_id,
            oracle_id=oracle_id,identity_version=identity_version)
        return () if key is None else (key,)
    if not isinstance(physical_identities,PhysicalCommanderDamageIdentities):
        raise CommanderIdentityError('Physical commander source identities must be typed')
    try:physical_identities.validate_source(is_commander=source_is_commander,
        designation_id=designation_id,oracle_id=oracle_id)
    except ValueError as exc:raise CommanderIdentityError(str(exc)) from exc
    return tuple(sorted({commander_damage_key(source_is_commander=True,designation_id=value.designation_id,
        oracle_id=value.oracle_id,identity_version=identity_version) for value in physical_identities.commanders}))


def _composed_commander_cards(card):
    storage=getattr(card,'permanent_composition',None)
    if storage is None:return None
    storage.validate_carrier(card)
    result=[]
    for component,part in zip(storage.topology.components,storage.parts):
        raw=part.card_state;designation=component.commander_designation_id
        if (raw.get('commander_designation_id')!=designation
                or raw['is_commander']!=(designation is not None)):
            raise CommanderIdentityError('Stored commander designation contradicts its physical card')
        if designation is not None:result.append(raw)
    return tuple(result)


def current_commander_objects(state, player):
    """Find current objects carrying this player\'s physical commanders."""
    for card in state.cards.values():
        if (not card.is_commander or getattr(card, "phased_out", False)
                or card.zone not in {"battlefield", "command", "exile", "graveyard", "hand", "library", "stack"}):
            continue
        parts = _composed_commander_cards(card)
        if (card.owner == player if parts is None else any(part["owner"] == player for part in parts)):
            yield card


def physical_commander_damage_identities(card):
    """Read merged physical cards without assigning a designation to the root."""
    cards=_composed_commander_cards(card)
    if not cards:return None
    return PhysicalCommanderDamageIdentities(tuple(PhysicalCommanderDamageIdentity(
        raw['commander_designation_id'],raw['oracle_id']) for raw in cards))


def commander_damage_source(
    state: CommanderStateView,
    damage_key: str,
) -> CommanderDamageSource | None:
    """Resolve one public ledger key without exposing a commander's zone."""

    key = str(damage_key)
    legacy = state.commander_damage_identity_version is None
    for card in state.cards.values():
        if not card.is_commander:
            continue
        physical=_composed_commander_cards(card)
        if physical is not None:
            for raw in physical:
                candidate=raw['oracle_id'] if legacy else raw['commander_designation_id']
                if candidate==key:
                    return CommanderDamageSource(key,raw['commander_designation_id'],raw['oracle_id'],
                        raw['printed_name'],raw['owner'],legacy)
            continue
        candidate = card.oracle_id if legacy else card.commander_designation_id
        if candidate != key:
            continue
        return CommanderDamageSource(
            damage_key=key,
            designation_id=card.commander_designation_id,
            oracle_id=card.oracle_id,
            printed_name=card.printed_name,
            owner=card.owner,
            legacy_oracle_identity=legacy,
        )
    return None


def commander_damage_losers(state: Any) -> tuple[str, ...]:
    """Return active players that lose under the represented CR 903.10a SBA."""

    threshold = int(state.config.commander_damage_to_lose)
    return tuple(
        seat
        for seat in state.active_seats()
        if any(
            int(amount) >= threshold
            for amount in state.players[seat].commander_damage_received.values()
        )
    )


def _register_commander_deck(
    card_db: CardDatabase,
    semantics: Any | None,
    deck: DeckDefinition,
    config: GameConfig,
    player: PlayerState,
    all_seats: list[str],
    cards: dict[str, CardInstance],
) -> list[str]:
    """Validate one deck and populate its physical command and library zones."""
    from .rules.name_stickers import ACCESS, registration

    seat = player.seat
    commander_ids: list[str] = []
    sheets = registration(card_db, deck, seed=config.seed, seat=seat)
    if sheets is not None:
        player.stats[ACCESS] = sheets
    validate_commander_companion_roles(card_db, deck)
    from .rules.activated_companion import register_companion
    register_companion(card_db,semantics,deck,player,all_seats,cards)
    mainboard_remaining = validated_commander_counts(
        card_db, semantics, deck,
        strict_profile=config.review_profile if config.semantic_policy == "trusted_only" else None,
        mainboard_only=True,
    )
    player.commander_pairing = deck.commander_pairing
    commander_ordinal = 0
    serial = 0
    for entry in deck.entries:
        if entry.board not in {"mainboard", "commander"}:
            continue
        for _ in range(entry.quantity):
            serial += 1
            record = card_db.lookup(entry.name)
            if record.type_line == "Stickers":
                from .errors import GameRuleError

                raise GameRuleError("Sticker sheets register separately from the starting cards")
            is_commander = entry.board == "commander"
            if not is_commander and mainboard_remaining.get(record.name, 0) > 0:
                is_commander = True
                mainboard_remaining[record.name] -= 1
            if is_commander:
                commander_ordinal += 1
            object_id = uuid.uuid4().hex
            ref = f"{seat}{serial:02d}"
            zone = "command" if is_commander else _LIBRARY_ZONE
            card = CardInstance(
                object_id=object_id,
                ref=ref,
                oracle_id=record.oracle_id,
                printed_name=record.name,
                owner=seat,
                controller=seat,
                zone=zone,
                printing=entry.printing,
                is_commander=is_commander,
                commander_designation_id=(
                    commander_designation_id(seat, commander_ordinal)
                    if is_commander
                    else None
                ),
                known_to=[] if zone == _LIBRARY_ZONE else list(all_seats),
                revealed_to=(
                    [] if zone == _LIBRARY_ZONE else list(all_seats)
                ),
            )
            cards[object_id] = card
            player.zones[zone].append(object_id)
            if is_commander:
                commander_ids.append(record.oracle_id)
    return commander_ids


def validate_commander_configuration(
    config: GameConfig, decks: Mapping[str, DeckDefinition],
) -> str:
    """Resolve the supported profile without mutating an unvalidated request."""
    player_count = len(decks)
    if not 2 <= player_count <= config.max_players:
        raise ValueError(
            f"CommanderEngine supports 2-{config.max_players} players"
        )
    if not isinstance(config.format_name, str) or config.format_name.strip().casefold() != "commander":
        raise ValueError("Unsupported Commander format name")
    profile = config.effective_profile(player_count)
    if config.review_profile != "commander_review":
        raise ValueError(
            f"Unsupported review profile {config.review_profile!r}"
        )
    if profile not in {"commander_duel", "commander_multiplayer"}:
        raise ValueError(
            f"Unsupported Commander format profile {profile!r}"
        )
    if config.trace_level not in {"minimal", "standard", "debug"}:
        raise ValueError(f"Unsupported trace level {config.trace_level!r}")
    if config.semantic_policy not in {
        "arbitrate_or_pause",
        "trusted_only",
    }:
        raise ValueError(
            f"Unsupported semantic policy {config.semantic_policy!r}"
        )
    # Check every seat before changing caller-owned configuration or loading rules.
    for deck in decks.values():
        if issue := deck.commander_format_issue():
            raise ValueError(issue)
    return profile


def initial_commander_state(
    card_db: CardDatabase,
    decks: Mapping[str, DeckDefinition],
    *,
    first_player: str | None = None,
    player_names: Mapping[str, str] | None = None,
    config: GameConfig | None = None,
    semantics: Any | None = None,
) -> GameState:
    """Build the authoritative setup state for one Commander game.

    This owns format validation, physical commander designation, initial zone
    population, and deterministic library randomization.  Opening draws and
    mulligan task issuance remain engine commands because they create events.
    """

    config = config or GameConfig()
    config.profile = validate_commander_configuration(config, decks)

    turn_order = list(decks)
    starting_seat = first_player or turn_order[0]
    if starting_seat not in decks:
        raise ValueError("first_player must name one of the supplied seats")
    while turn_order[0] != starting_seat:
        turn_order.append(turn_order.pop(0))

    names = dict(player_names or {})
    all_seats = list(turn_order)
    players = {
        seat: PlayerState(
            seat=seat,
            name=names.get(seat, seat),
            life=config.starting_life,
        )
        for seat in all_seats
    }
    cards: dict[str, CardInstance] = {}
    deck_names = {seat: decks[seat].name for seat in all_seats}

    commander_ids = {
        seat: _register_commander_deck(card_db, semantics, decks[seat], config, players[seat], all_seats, cards)
        for seat in all_seats
    }

    # Every designation is public and reserved before the first library shuffle.
    for seat in all_seats:
        randomizer = random.Random(f"{config.seed}|{seat}|initial")
        randomizer.shuffle(players[seat].zones[_LIBRARY_ZONE])

    return GameState(
        game_id=uuid.uuid4().hex,
        config=config,
        players=players,
        cards=cards,
        deck_names=deck_names,
        commander_oracle_ids=commander_ids,
        turn_order=turn_order,
        current_turn=None,
        last_normal_turn_player=None,
        departed_turn_boundary_version=1,
        mandatory_linked_loop=MandatoryLinkedLoopWatch(schema_version=2),
        spell_resolution_name_ledger=SpellResolutionNameLedger(schema_version=2, cast_history=SpellCastNameHistory()),
        commander_damage_identity_version=(
            COMMANDER_DAMAGE_IDENTITY_VERSION
        ),
        control_history_version=CONTROL_HISTORY_VERSION,
        tap_state_event_version=1,
        target_announcement_timing_version=1,
        turn_history=TurnHistory(departure_history_version=1,arrival_history_version=1,mill_history_version=1,
            spell_origin_history_version=1, spell_color_history_version=1, spell_cast_value_history_version=1,
            treasure_cast_history_version=1,
            creature_spell_counter_history_version=1,
            graveyard_type_history_version=1,spell_mana_history_version=1,crime_history_version=1,
            committed_occurrence_history_version=1, damage_life_history_version=1,
            permanent_death_history_version=1, death_name_history_version=1, public_movement_history_version=1,
            first_life_gain_history_version=1, venture_history_version=1,
            plus_one_counter_placement_history_version=1, land_play_history_version=1,
            controlled_creature_counter_history_version=1, creature_counter_placement_history_version=1,
            permanent_counter_receipt_history_version=1, draw_identity_history_version=1,
            exert_occurrence_history_version=1,
            equip_activation_history_version=1, loyalty_permission_history_version=1, crew_history_version=1,
            permanent_entry_token_history_version=1, entry_creature_subtype_history_version=1,
            combat_phase_history_version=1, combat_phases_begun=0),
        active_player=None,
        phase="setup",
        step="mulligan",
        ref_counters={},
    )
