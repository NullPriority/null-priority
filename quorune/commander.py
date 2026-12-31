from __future__ import annotations

import random
import uuid
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from .carddb import CardDatabase
from .designated_construction import IdentitySnapshot, registered_identity_version
from .model import StackItem
from .commander_pairing import BrawlConstruction, DraftPoolPolicy, validated_commander_counts
from .rules.commander_companion_roles import validate_commander_companion_roles
from .deck import CommanderDeckInventory, DeckDefinition, is_conspiracy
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


def physical_registration(state: GameState, seat: str) -> list[IdentitySnapshot] | None:
    """Read original physical cards even while hidden, phased out or composed."""
    from .replacement.immutable import thaw_value

    snapshots = []
    frozen = registered_identity_version(getattr(state, "registered_identity_version", None)) is not None
    for key, card in state.cards.items():
        if card.owner != seat:
            continue
        if key != card.object_id:
            raise CommanderIdentityError("Stale commander registration object")
        frozen |= card.initial_identity is not None
        parts = _composed_commander_cards(card)
        if parts is None:
            if card.is_commander and card.is_card_object and not card.is_token:
                snapshots.append((card.oracle_id, card.initial_identity))
            continue
        frozen |= any("initial_identity" in part.card_state for part in card.permanent_composition.parts)
        for raw in parts:
            snapshot = (IdentitySnapshot.from_dict(thaw_value(raw["initial_identity"]))
                        if "initial_identity" in raw else None)
            snapshots.append((raw["oracle_id"], snapshot))
    if not frozen:
        return None
    for oracle_id, snapshot in snapshots:
        if (type(snapshot) is not IdentitySnapshot or snapshot.oracle_id != oracle_id
                or snapshot.chosen is not None):
            raise CommanderIdentityError("Incomplete physical commander registration")
    return [snapshot for _, snapshot in snapshots]


def current_commander_objects(
    state: Any, player: str | None, *, controller: str | None = None, zone: str | None = None,
):
    """Resolve physical ownership across zones or control of a present permanent.

    A controller alone may control another player's commander. Never expose
    hidden objects through such a query. Unscoped ownership is for effects
    reading current characteristics, including in hand and library.
    """
    zones = {"battlefield", "command", "exile", "graveyard", "hand", "library", "stack"}
    if player is None and controller is None:
        raise ValueError("Commander references require an owner or controller")
    if controller is not None:
        if zone not in (None, "battlefield"):
            raise ValueError("Commander control requires a permanent")
        zone = "battlefield"
    if zone is not None and zone not in zones:
        raise ValueError("Unknown commander zone")
    for card in state.cards.values():
        if (card.zone not in zones or zone is not None and card.zone != zone
                or getattr(card, "phased_out", False)
                or controller is not None and card.controller != controller):
            continue
        parts = _composed_commander_cards(card)
        if not card.is_commander:
            continue
        if parts is None:
            if getattr(card, "object_kind", "card") != "card":
                continue
            if player is None or card.owner == player:
                yield card
        elif any(player is None or part["owner"] == player for part in parts):
            yield card


def casting_commander(state: Any, spell: StackItem) -> CardInstance | None:
    """Only the committed spell can establish a casting reference."""
    if spell.kind != "spell" or not any(item is spell for item in state.stack):
        return None
    card = state.cards.get(spell.card_object_id)
    if card is None:
        return None
    return next((candidate for candidate in current_commander_objects(
        state, card.owner, zone="stack"
    ) if candidate is card), None)


def owned_commander_characteristics(host: Any, owner: str):
    """Internal rules read only. Never project hidden carriers into choice rows."""
    for card in current_commander_objects(host.state, owner):
        yield host._effective_card_data(card)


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


def commander_damage_threshold(config: GameConfig) -> int | None:
    """CR 903.12h disables the loss condition while preserving the ledger."""
    if getattr(config, "format_name", "commander").strip().casefold() == "brawl":
        return None
    return int(config.commander_damage_to_lose)


def commander_damage_losers(state: Any) -> tuple[str, ...]:
    """Return active players that lose under the represented CR 903.10a SBA."""

    threshold = commander_damage_threshold(state.config)
    if threshold is None:
        return ()
    return tuple(
        seat
        for seat in state.active_seats()
        if any(
            int(amount) >= threshold
            for amount in state.players[seat].commander_damage_received.values()
        )
    )


def _registration_card(record, seat, ref, object_id, all_seats, commander_ordinal, printing):
    is_commander = commander_ordinal is not None
    zone = "command" if is_commander else _LIBRARY_ZONE
    return CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        printing=printing,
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


def _register_commander_deck(
    card_db: CardDatabase,
    semantics: Any | None,
    deck: DeckDefinition,
    config: GameConfig,
    player: PlayerState,
    all_seats: list[str],
    cards: dict[str, CardInstance],
    mainboard_remaining: dict[str, int],
) -> list[str]:
    """Populate physical zones from the prevalidated, seat-specific counts."""
    from .rules.name_stickers import reject_game_insert
    from .characteristic_evaluation import type_parts

    seat = player.seat
    commander_ids: list[str] = []
    player.commander_pairing = deck.commander_pairing
    commander_ordinal = 0
    serial = 0
    for entry in deck.entries:
        if entry.board not in {"mainboard", "commander"}:
            continue
        for _ in range(entry.quantity):
            serial += 1
            record = entry.printed_record(card_db) if entry.circled else card_db.lookup(entry.name)
            reject_game_insert(record)
            if "attraction" in type_parts(record.type_line)[1]:
                raise ValueError("Attractions require a separate deck")
            is_commander = CommanderDeckInventory.take_commander(
                entry.board, record.name, mainboard_remaining,
            )
            if is_commander:
                commander_ordinal += 1
            object_id = uuid.uuid4().hex
            ref = f"{seat}{serial:02d}"
            card = _registration_card(record, seat, ref, object_id, all_seats,
                                      commander_ordinal if is_commander else None, entry.printing)
            zone = card.zone
            cards[object_id] = card
            player.zones[zone].append(object_id)
            if is_commander:
                commander_ids.append(record.oracle_id)
    return commander_ids


@dataclass(frozen=True, slots=True)
class StartingLife:
    """Seat projections of one initial value per owner, independent of admission."""

    owners: tuple[tuple[str, str], ...]
    totals: tuple[tuple[str, int], ...]

    def for_player(self, seat: str) -> int:
        return dict(self.totals)[dict(self.owners)[seat]]

    @classmethod
    def resolve(cls, config: GameConfig, seats) -> StartingLife:
        from .team import TeamLedger

        seats = tuple(seats)
        if (len(seats) < 2 or any(type(s) is not str or not s.strip() for s in seats)
                or len(set(seats)) != len(seats)):
            raise ValueError("Expected distinct starting seats")
        variant = config.format_name.strip().casefold()
        ledger = TeamLedger.from_config(config, dict.fromkeys(seats))
        modifiers = config.vanguard_modifiers
        role = config.archenemy_seat
        if variant == "vanguard":
            if (not isinstance(modifiers, dict) or set(modifiers) != set(seats)
                    or any(type(n) is not int for n in modifiers.values())):
                raise ValueError("Every Vanguard seat requires a signed life modifier")
        elif modifiers is not None:
            raise ValueError("Unexpected Vanguard modifiers")
        if variant in {"archenemy", "archenemy_commander"}:
            if role not in seats:
                raise ValueError("Expected a participating archenemy")
        elif role is not None:
            raise ValueError("Unexpected archenemy")
        owners = tuple((seat, ledger.owner(seat)) for seat in sorted(seats))
        if variant == "archenemy_commander":
            # CR 904.13b. TeamLedger supplies the same coalition owner used
            # for later life changes. Never fall back to per-seat totals.
            coalition = {owner for seat, owner in owners if seat != role}
            if ledger.owner(role) != role or role in coalition or len(coalition) != 1:
                raise ValueError("Expected one opposing shared life total")
            return cls(owners, tuple((owner, 60) for owner in sorted(coalition | {role})))
        if variant == "commander":
            # Preserve configured Commander fixtures and historical replays.
            base = config.starting_life
            if type(base) is not int or base <= 0:
                raise ValueError("Expected a positive Commander starting life total")
        elif variant == "brawl":
            base = 25 if len(seats) == 2 else 30
        elif variant == "two_headed_giant" and ledger.pairs:
            from .team import GiantLimits
            base = GiantLimits.for_sides(ledger.pairs).starting_life
        elif variant == "supervillain_rumble":
            base = 40
        elif variant in {"ordinary", "planechase", "vanguard", "archenemy"}:
            base = 20
        else:
            raise ValueError("Unknown starting-life variant")
        totals = tuple((owner, 40 if owner == role else base + (modifiers or {}).get(owner, 0))
                       for owner in sorted({key for _, key in owners}))
        return cls(owners, totals)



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
    if any(value is not None for value in
           (config.giant_teams, config.vanguard_modifiers, config.archenemy_seat)):
        raise ValueError("Variant setup unavailable in Commander")
    profile = config.effective_profile(player_count)
    if config.review_profile != "commander_review":
        raise ValueError(
            f"Unsupported review profile {config.review_profile!r}"
        )
    if profile not in {"commander_duel", "commander_multiplayer"}:
        raise ValueError(
            f"Unsupported Commander format profile {profile!r}"
        )
    # CR 800.1 classifies the game by starting seats, before any eliminations.
    if profile != config.commander_profile_for_count(player_count):
        raise ValueError("Commander profile does not match starting player count")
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
        if not isinstance(deck, DeckDefinition) or not deck.entries:
            raise ValueError("Every seat requires a deck")
        if issue := deck.commander_format_issue():
            raise ValueError(issue)
        if any(entry.board == "sideboard" for entry in deck.entries):
            raise ValueError("Commander decks cannot use a sideboard")
    return profile


def _match_start(decks, config, first_player, decision):
    from .variant_setup import FirstChoice

    spec = config.multiplayer
    if spec is not None:
        from .rules.variant_spec import VariantSpec

        if type(spec) is not VariantSpec or tuple(decks) != spec.seats:
            raise ValueError("Expected confirmed multiplayer seating")
        starter = spec.first_by_lot(config.seed)
        if starter is not None:
            if first_player is not None or decision is not None or config.archenemy_seat is not None:
                raise ValueError("Team lottery determines the starting seat")
            return starter
    if decision is not None:
        if type(decision) is not FirstChoice or first_player is not None or config.archenemy_seat is not None:
            raise ValueError("Expected a single applicable first-turn determination")
        decision.validate(tuple(decks))
        first_player = decision.selected
    return first_player


def _record_choice(state, decision):
    if decision is not None:
        from dataclasses import asdict
        state.players[decision.chooser].stats["first_turn_choice"] = asdict(decision)


def initial_commander_state(
    card_db: CardDatabase,
    decks: Mapping[str, DeckDefinition],
    *,
    decision=None, operations: tuple[OpponentShuffle, ...] = (),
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
    profile = validate_commander_configuration(config, decks)
    first_player = _match_start(decks, config, first_player, decision)
    state = _assemble_start(card_db, decks, first_player, player_names, config, semantics,
                            operations=operations)
    _record_choice(state, decision)
    config.profile = profile
    return state


@dataclass(frozen=True, slots=True)
class OpponentShuffle:
    actor: str
    owner: str
    cut: int | None = None


def shuffle_opening(piles, names, seed, stream, operations, teams):
    """Validate the entire replay transcript before moving any card."""
    if stream not in ("initial", "supplement") or type(operations) is not tuple:
        raise ValueError("Expected an opening pile and ordered operations")
    seen = set()
    for op in operations:
        if (type(op) is not OpponentShuffle or type(op.actor) is not str or type(op.owner) is not str
                or op.actor not in names or op.owner not in piles or not piles[op.owner]
                or op.actor == op.owner or any(op.actor in team and op.owner in team for team in teams)
                or (op.actor, op.owner) in seen
                or op.cut is not None and (type(op.cut) is not int or not 0 < op.cut < len(piles[op.owner]))):
            raise ValueError("Expected one legal shuffle or cut per opposing pile")
        seen.add((op.actor, op.owner))
    for owner, pile in piles.items():
        random.Random(f"{seed}|{owner}|{stream}").shuffle(pile)
    for op in operations:
        pile = piles[op.owner]
        if op.cut is None:
            random.Random(repr((seed, op.owner, stream, op.actor))).shuffle(pile)
        else:
            pile[:] = pile[op.cut:] + pile[:op.cut]


@dataclass(frozen=True, slots=True)
class LimitedSheets:
    opened: tuple[str, ...]
    chosen: tuple[str, ...]


def _draft_placements(card_db, deck, seat, selected):
    """Resolve zero-based physical sideboard slots before publishing any setup."""
    from .variant_setup import Card, Kind, Seat, _placements

    if type(selected) is not tuple or any(type(i) is not int or i < 0 for i in selected):
        raise ValueError("Expected physical sideboard slots")
    slots = []
    identities = []
    for entry in deck.entries:
        if entry.board not in {"sideboard", "mainboard", "companion"}:
            continue
        if type(entry.quantity) is not int or entry.quantity < 1:
            raise ValueError("Invalid draft quantity")
        record = entry.printed_record(card_db)
        # Do not relabel supplementary records as ordinary reserve cards.
        from .deck import _construction_issue
        if entry.board == "sideboard":
            if issue := _construction_issue(record, draft_reserve=True, circled=bool(entry.circled)):
                raise ValueError(issue)
        conspiracy = is_conspiracy(record)
        if conspiracy and entry.board == "companion":
            raise ValueError("Conspiracies may only occupy draft sideboard slots")
        if entry.board == "mainboard":
            if conspiracy:
                raise ValueError("Conspiracies belong in the sideboard")
            continue
        hidden = conspiracy and (
            "agenda" in (record.oracle_text or "").casefold()
            or any("agenda" in keyword.casefold() for keyword in record.keywords)
            or any("agenda" in (face.get("oracle_text") or "").casefold()
                   or any("agenda" in keyword.casefold() for keyword in face.get("keywords", ()))
                   for face in record.faces)
        )
        for _ in range(entry.quantity):
            identities.append(Card(str(len(slots)), record.name,
                                   Kind.CONSPIRACY if conspiracy else Kind.ORDINARY,
                                   hidden_agenda=hidden))
            slots.append((entry, record))
    chosen, _ = _placements(Seat(seat, sideboard=tuple(identities),
                                 selected=tuple(map(str, selected))), True)
    if any(card.hidden_agenda for card in chosen):
        raise ValueError("Hidden agendas require private naming before placement")
    return tuple(slots[int(card.uid)] for card in chosen), chosen


@dataclass(frozen=True, slots=True)
class SetupEvent:
    """Private review receipt. Never put original slots into public game logs."""
    rule: str
    seat: str
    references: tuple[str, ...]


def initial_review_state(
    card_db: CardDatabase, decks: Mapping[str, DeckDefinition], *, config: GameConfig,
    first_player: str | None = None, player_names: Mapping[str, str] | None = None,
    semantics: Any | None = None, draft_pools: Mapping[str, DraftPoolPolicy] | None = None,
    operations: tuple[OpponentShuffle, ...] = (), limited_sheets: Mapping[str, LimitedSheets] | None = None,
    decision=None, vanguard_cards=None, brawl: BrawlConstruction | None = None,
    represented: Mapping[str, tuple[int, ...]] | None = None,
    review_events: list[SetupEvent] | None = None,
    _draft_reviews=(),
    random_seating=None,
    conspiracy_draft: Mapping[str, tuple[int, ...]] | None = None,
) -> GameState:
    """Private construction and initial zones only. Never grants trusted admission."""
    if config.semantic_policy != "arbitrate_or_pause" or config.profile != "auto":
        raise ValueError("Expected private construction review")
    if not 2 <= len(decks) <= config.max_players:
        raise ValueError("Invalid starting table size")
    variant = config.format_name.strip().casefold()
    if brawl is not None and (variant != "brawl" or type(brawl) is not BrawlConstruction):
        raise ValueError("Unexpected Brawl construction policy")
    if variant == "brawl" and brawl is None:
        brawl = BrawlConstruction()
    if _draft_reviews:
        from .deck import ReviewedCommanderColor
        if (draft_pools is None or type(_draft_reviews) is not tuple
                or any(type(r) is not ReviewedCommanderColor or r.seat not in decks for r in _draft_reviews)):
            raise ValueError("Expected private draft registration")
    if draft_pools is not None:
        validate_commander_configuration(config, decks)
        if set(draft_pools) != set(decks) or any(
            type(pool) is not DraftPoolPolicy for pool in draft_pools.values()
        ):
            raise ValueError("Every seat needs its own Draft policy")
    elif variant not in {"ordinary", "planechase", "vanguard", "two_headed_giant", "archenemy",
                         "archenemy_commander", "supervillain_rumble", "brawl"}:
        raise ValueError("Unknown review variant")
    from .variant_setup import FirstChoice, Profile, Seat, VariantSetup

    if random_seating is not None:
        from dataclasses import replace
        from .rules.variant_spec import Variant, VariantSpec

        if (variant != "ordinary" or config.multiplayer is not None
                or random_seating not in (Variant.FREE_FOR_ALL, Variant.GRAND_MELEE)
                or type(random_seating) is not Variant):
            raise ValueError("Expected one individual seating request")
        if random_seating is Variant.GRAND_MELEE and len(decks) < 4:
            raise ValueError("Expected at least one marker")
        spec = VariantSpec.randomized(random_seating, tuple(decks),
                                      starter=next(iter(decks)), seed=config.seed)
        decks = {seat: decks[seat] for seat in spec.seats}
        config = replace(config, multiplayer=spec)
    first_player = _match_start(decks, config, first_player, decision)
    sizes = {}
    if vanguard_cards is not None:
        if variant != "vanguard" or set(vanguard_cards) != set(decks):
            raise ValueError("Expected one vanguard per participant")
        seats = tuple(Seat(name, (vanguard_cards[name],)) for name in decks)
        plan = VariantSetup.resolve(Profile.VANGUARD, seats, config.seed,
                                    decision=decision or FirstChoice(first_player or next(iter(decks)),
                                                                     first_player or next(iter(decks))))
        if {name: card.life_modifier for name, card in vanguard_cards.items()} != config.vanguard_modifiers:
            raise ValueError("Vanguard life modifiers disagree")
        sizes = dict(plan.hand_sizes)
        if min(sizes.values()) < 0:
            raise ValueError("Negative starting hand size")
    # Keep validation and the physical registration lookups on one catalog epoch.
    from contextlib import nullcontext

    pin = getattr(card_db, "pinned_reads", nullcontext)
    if review_events is not None and type(review_events) is not list:
        raise ValueError("Expected a private event sink")
    if represented is not None and (draft_pools is not None or set(represented) != set(decks)):
        raise ValueError("Supply starting slots per seat or use Draft pool slots")
    events = []
    with pin():
        state = _assemble_start(card_db, decks, first_player, player_names, config, semantics,
                                draft_pools, operations, limited_sheets, brawl=brawl,
                                conspiracy_draft=conspiracy_draft, represented=represented, events=events, draft_reviews=_draft_reviews)
    for seat, size in sizes.items():
        state.players[seat].stats["vanguard_starting_size"] = size
    _record_choice(state, decision)
    if review_events is not None:
        review_events.extend(events)
    return state


def _opening_colors(card_db, cards, draft_reviews):
    command = {(card.owner, card.ref): card for card in cards.values()
               if card.is_commander} if draft_reviews else {}
    colors = []
    for review in draft_reviews:
        card = command.get((review.seat, review.ref))
        if card is None:
            raise ValueError("Missing commander for sealed declaration")
        record = card_db.lookup(card.printed_name, fuzzy=False)
        reveal = review.reveal(card, record)
        reveal.linked_color(card, record, review.declaration.binding.paragraph)
        colors.append(reveal)
    return tuple(colors)


def _install_draft_colors(state, colors):
    state._draft_colors = tuple(colors)
    # Bind the opening declarations independently of the current public reveals.
    state._registered_reveals = tuple((r.object_id, r.review, r.color) for r in colors)


def _assemble_start(card_db, decks, first_player, player_names, config, semantics, draft_pools=None,
                    operations=(), limited_sheets=None, *, brawl=None, conspiracy_draft=None,
                    represented=None, events=None, draft_reviews=()):
    from .rules.activated_companion import register_companion
    from .rules.name_stickers import ACCESS

    # Capture all mutable submissions before catalog and predicate callbacks.
    # Qualification and physical installation must consume the same entries.
    from copy import deepcopy

    # Reusing a deck template for two seats must not alias their registrations.
    decks = {seat: deepcopy(deck) for seat, deck in decks.items()}
    if represented is not None:
        represented = dict(represented)
        if any(type(slots) is not tuple for slots in represented.values()):
            raise ValueError("Expected explicit starting slots for each seat")
    if conspiracy_draft is not None:
        conspiracy_draft = dict(conspiracy_draft)
    turn_order = list(decks)
    starting_seat = turn_order[0] if first_player is None else first_player
    if starting_seat not in decks:
        raise ValueError("first_player must name one of the supplied seats")
    placements = {}
    if conspiracy_draft is not None:
        from .variant_setup import CommandZone, power_play_controller

        if config.format_name.strip().casefold() != "ordinary" or set(conspiracy_draft) != set(decks):
            raise ValueError("Expected a Conspiracy Draft choice per seat")
        staged = []
        for seat in turn_order:
            placements[seat], chosen = _draft_placements(card_db, decks[seat], seat, conspiracy_draft[seat])
            staged.append(CommandZone(seat, (), chosen, ()))
        starting_seat = power_play_controller(staged) or starting_seat
    if config.archenemy_seat is not None:
        if config.archenemy_seat not in decks:
            raise ValueError("Expected a participating archenemy")
        starting_seat = config.archenemy_seat
    from .model import SeatingPlan
    from .team import TeamLedger
    ledger = TeamLedger.from_config(config, decks)
    turn_order = list(SeatingPlan.rotate(tuple(turn_order), starting_seat))
    if ledger.pairs and config.giant_order is not None:
        # The decision names a starting side. Pool ownership order cannot
        # displace the confirmed rightmost partner or split a physical pair.
        turn_order = [member for group in ledger.opposition_groups(tuple(turn_order))
                      for member in ledger.members(group[0])]

    names = dict(player_names or {})
    all_seats = list(decks) if config.archenemy_seat is not None else list(turn_order)
    starting_life = StartingLife.resolve(config, all_seats)
    # Scalar consumers (including starting-life effects) must see the
    # resolved total too. Leave asymmetric tables to the per-seat resolver.
    totals = {life for _, life in starting_life.totals}
    if len(totals) == 1 and config.format_name.strip().casefold() != "commander":
        from dataclasses import replace
        config = replace(config, starting_life=next(iter(totals)))
    players = {
        seat: PlayerState(
            seat=seat,
            name=names.get(seat, seat),
            life=starting_life.for_player(seat),
        )
        for seat in all_seats
    }
    cards: dict[str, CardInstance] = {}
    deck_names = {seat: decks[seat].name for seat in all_seats}

    # CR 103.2. Complete each applicable stage around the table before
    # advancing. No registration is published until the whole setup succeeds.
    remaining = {}
    variant = config.format_name.strip().casefold()
    for seat in turn_order:
        deck = decks[seat]
        if not isinstance(deck, DeckDefinition) or not deck.total_cards():
            raise ValueError("Every seat requires its own playable deck")
        designated = variant in {"commander", "archenemy_commander", "brawl"}
        if not designated and (deck.commanders or any(e.board == "commander" for e in deck.entries)):
            raise ValueError("Unexpected commander designation")
        if variant == "archenemy_commander" and not (
            deck.commanders or any(e.board == "commander" for e in deck.entries)
        ):
            raise ValueError("Missing commander designation")
        if conspiracy_draft is not None and any(e.board == "stickers" for e in deck.entries):
            raise ValueError("Conspiracy Draft requires Limited sticker registration")
        if not designated and variant != "ordinary" and any(e.board == "companion" for e in deck.entries):
            raise ValueError("Non-Commander companion review unavailable")
        if draft_pools is not None and deck.represented_slots:
            raise ValueError("Use Draft pool slots")
        slots = deck.starting_originals(card_db, None if represented is None else represented[seat])
        deck.represented_slots = slots
        if events is not None:
            originals = tuple(f"{seat}{i+1:02d}" for i in slots)
            events.append(SetupEvent("103.2a", seat, originals))
    for seat in turn_order:
        deck = decks[seat]
        if designated:
            validate_commander_companion_roles(card_db, deck)
        if not designated:
            inventory = CommanderDeckInventory.resolve(card_db, deck)
            inventory.commanders(required=False, seat=seat)
            remaining[seat] = {}
            continue
        reviews = tuple(r for r in draft_reviews if r.seat == seat)
        if reviews:
            from .commander_pairing import validated_draft_registration
            remaining[seat] = validated_draft_registration(
                card_db, semantics, deck, seat, draft_pools[seat], reviews,
            )
            continue
        remaining[seat] = validated_commander_counts(
            card_db, semantics, deck, registration_seat=seat, mainboard_only=True,
            strict_profile=config.review_profile if config.semantic_policy == "trusted_only" else None,
            draft_pool=None if draft_pools is None else draft_pools[seat],
            brawl=brawl,
        )
    for seat in turn_order:
        companion = register_companion(
            card_db, semantics, decks[seat], players[seat], all_seats, cards,
            ordinary_review=(variant == "ordinary" and config.semantic_policy == "arbitrate_or_pause"
                             and config.profile == "auto"),
        )
        if companion is not None and events is not None:
            events.append(SetupEvent("103.2b", seat, (companion.ref,)))
    commander_ids = {
        seat: _register_commander_deck(card_db, semantics, decks[seat], config, players[seat],
                                       all_seats, cards, remaining[seat])
        for seat in turn_order
    }
    # Reveal from installed objects before shuffling. Never expose preview object IDs.
    colors = _opening_colors(card_db, cards, draft_reviews)
    if events is not None:
        for seat in turn_order:
            if commander_ids[seat]:
                refs = tuple(cards[i].ref for i in players[seat].zones["command"])
                events.append(SetupEvent("103.2c", seat, refs))
    if limited_sheets is not None and set(limited_sheets) != set(decks):
        raise ValueError("Incomplete Limited registration")
    for seat in turn_order:
        sheets = _registered_sticker_sheets(card_db, decks[seat], config.seed, seat, limited_sheets)
        if sheets is not None:
            players[seat].stats[ACCESS] = sheets
            if events is not None:
                events.append(SetupEvent("103.2d", seat, tuple(sheets["chosen"])))

    for seat in turn_order if placements else ():
        chosen = placements[seat]
        for ordinal, (entry, record) in enumerate(chosen, 1):
            object_id = uuid.uuid4().hex
            cards[object_id] = CardInstance(
                initial_identity=IdentitySnapshot.capture(record), object_id=object_id,
                ref=f"{seat}-conspiracy-{ordinal}", oracle_id=record.oracle_id,
                printed_name=record.name, owner=CardInstance.outside_owner(sideboard_starter=seat),
                controller=seat, zone="command",
                printing=entry.printing, known_to=list(all_seats), revealed_to=list(all_seats),
            )
            players[seat].zones["command"].append(object_id)
        if events is not None:
            refs = tuple(cards[i].ref for i in players[seat].zones["command"])
            events.append(SetupEvent("103.2e", seat, refs))

    # Every designation is public and reserved before the first library shuffle.
    groups = config.multiplayer.groups if config.multiplayer is not None else ledger.pairs
    if ledger.archenemy:
        groups = (tuple(s for s in all_seats if s != ledger.archenemy),)
    shuffle_opening({s: players[s].zones[_LIBRARY_ZONE] for s in all_seats},
                    all_seats, config.seed, "initial", operations, groups)

    state = GameState(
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
            cycling_history_version=1,
            permanent_entry_token_history_version=1, entry_creature_subtype_history_version=1,
            combat_phase_history_version=1, combat_phases_begun=0,
            first_combat_progress="pending"),
        active_player=None,
        phase="setup",
        step="mulligan",
        ref_counters={},
    )
    _install_draft_colors(state, colors)
    return state


def _registered_sticker_sheets(card_db, deck, seed, seat, limited_sheets):
    from .rules.name_stickers import limited_registration, registration

    if limited_sheets is None:
        return registration(card_db, deck, seed=seed, seat=seat)
    inserts = limited_sheets[seat]
    if type(inserts) is not LimitedSheets or any(e.board == "stickers" for e in deck.entries):
        raise ValueError("Do not combine Limited and Constructed registrations")
    return limited_registration(opened=inserts.opened, chosen=inserts.chosen)
