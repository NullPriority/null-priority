"""Private catalog adapter for Planechase and sealed drafts.

The host supplies physical identities and the selected profile. The pinned
catalog supplies card characteristics. This preflight grants no play access.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ..carddb import CardDatabase, CardRecord
from ..draft import Booster, DraftSession, Instruction, Product
from ..variant_setup import Card, Kind, Profile, Seat, VariantSetup

if TYPE_CHECKING:
    from .variant_spec import VariantSpec


@dataclass(frozen=True, slots=True, repr=False)
class PhysicalCopy:
    uid: str
    oracle_id: str


# Preserve the original public import for physical plane references.
PlanarCopy = PhysicalCopy


@dataclass(frozen=True, slots=True)
class PlanarDeck:
    owner: str
    cards: tuple[PlanarCopy, ...] = field(repr=False)


def _record(database: CardDatabase, copy: PhysicalCopy) -> CardRecord:
    if not isinstance(copy, PhysicalCopy) or type(copy.oracle_id) is not str or not copy.oracle_id:
        raise ValueError("Invalid physical card reference")
    try:
        record = database.by_oracle_id(copy.oracle_id)
    except KeyError:
        raise ValueError("Unknown physical card") from None
    if record.oracle_id != copy.oracle_id:
        raise ValueError("Catalog identity mismatch")
    return record


def _resolve_copy(database: CardDatabase, copy: PlanarCopy) -> Card:
    record = _record(database, copy)
    if record.layout != "planar":
        raise ValueError("Expected a nontraditional planar card")

    # Match the complete printed type, never a substring such as the
    # beginning of Planeswalker or a word in the subtype or rules text.
    printed_type, separator, subtype = record.type_line.partition(" — ")
    if printed_type == "Phenomenon" and not separator:
        kind = Kind.PHENOMENON
    elif printed_type == "Plane" and subtype.strip() and " // " not in subtype:
        kind = Kind.PLANE
    else:
        raise ValueError("Invalid planar card type")
    return Card(copy.uid, record.name, kind, nontraditional=True)


def prepare_planar_decks(
    database: CardDatabase,
    profile: Profile,
    decks: tuple[PlanarDeck, ...],
    *,
    die: tuple[str, ...],
    seed: int,
    multiplayer: VariantSpec | None = None,
) -> VariantSetup:
    """Resolve ordered, private supplements before any library shuffle."""
    if profile is not Profile.PLANECHASE:
        raise ValueError("Planar supplements require Planechase")
    if type(decks) is not tuple or any(
        not isinstance(deck, PlanarDeck) or type(deck.cards) is not tuple for deck in decks
    ):
        raise ValueError("Expected immutable planar decks")
    with database.pinned_reads():
        seats = tuple(
            Seat(deck.owner, tuple(_resolve_copy(database, copy) for copy in deck.cards))
            for deck in decks
        )
    # VariantSetup owns physical uniqueness, profile validation, per-seat
    # deck constraints, the die, deterministic shuffle and private views.
    from .variant_spec import resolve_setup

    return resolve_setup(profile, seats, seed, die=die, multiplayer=multiplayer)


@dataclass(frozen=True, slots=True, repr=False)
class SealedPack:
    uid: str
    cards: tuple[PhysicalCopy, ...]
    product: Product | None = None


@dataclass(frozen=True, slots=True, repr=False)
class DraftProgram:
    """Trusted host binding to exact Oracle text, separate from seat input."""

    oracle_id: str
    text: str
    instruction: Instruction


def prepare_draft(
    database: CardDatabase, profile: Profile, seats: tuple[str, ...],
    rounds: tuple[tuple[SealedPack, ...], ...], *, seed: int,
    programs: tuple[DraftProgram, ...] = (),
) -> DraftSession:
    """Only sealed manifests may enter this private variant route.

    The catalog is Oracle-level. The trusted product producer, not a card's
    preferred printing, identifies the product and physical pack order.
    """
    if profile not in (Profile.COMMANDER, Profile.CONSPIRACY_DRAFT):
        raise ValueError("Expected a draft profile")
    default = Product.COMMANDER_LEGENDS if profile is Profile.COMMANDER else Product.CONSPIRACY
    if type(programs) is not tuple or type(rounds) is not tuple:
        raise ValueError("Expected sealed draft inputs")
    bindings = {}
    for program in programs:
        if (
            type(program) is not DraftProgram or type(program.oracle_id) is not str
            or not program.oracle_id or bindings.get(program.oracle_id) is not None
            or type(program.text) is not str or not isinstance(program.instruction, Instruction)
        ):
            raise ValueError("Invalid draft program")
        bindings[program.oracle_id] = program

    instructions = []
    products = []
    with database.pinned_reads():
        for row in rounds:
            if type(row) is not tuple:
                raise ValueError("Expected sealed round")
            packs = []
            for pack in row:
                if type(pack) is not SealedPack or type(pack.cards) is not tuple:
                    raise ValueError("Expected sealed pack")
                cards = []
                for copy in pack.cards:
                    record = _record(database, copy)
                    if record.layout not in ("normal", "split", "transform", "modal_dfc", "adventure"):
                        raise ValueError("Unsupported draft card layout")
                    kind = Kind.CONSPIRACY if record.type_line == "Conspiracy" else Kind.ORDINARY
                    hidden = any(
                        keyword.casefold() in {"hidden agenda", "double agenda"}
                        for keyword in record.keywords
                    )
                    cards.append(Card(copy.uid, record.name, kind, hidden_agenda=hidden))
                    binding = bindings.get(record.oracle_id)
                    # Never infer a draft effect from the card name or from
                    # battlefield text. Unbound draft text blocks this preflight.
                    if "draft" in record.oracle_text.casefold():
                        if binding is None or binding.text != record.oracle_text:
                            raise ValueError("Missing or stale draft instruction")
                        instructions.append((copy.uid, binding.instruction))
                    elif binding is not None:
                        raise ValueError("Unexpected draft instruction")
                product = default if pack.product is None else pack.product
                packs.append(Booster(pack.uid, product, tuple(cards)))
            products.append(tuple(packs))
    return DraftSession.open(
        profile, seats, tuple(products), seed=seed, instructions=tuple(instructions),
    )
