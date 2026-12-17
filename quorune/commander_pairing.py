from __future__ import annotations
from .entry_copy import copiable_oracle_id

from collections import Counter
from dataclasses import dataclass
import re
from typing import TYPE_CHECKING, Protocol

from .commander_pairing_model import CommanderPairingKind
from .ability_fragments import (
    AbilityFragmentError,
    PARTNER_WITH_FRAGMENT_HANDLER_ID,
    PartnerWithSpec,
    ability_fragment_from_dict,
)
from .characteristic_evaluation import type_parts

if TYPE_CHECKING:
    from .carddb import CardDatabase, CardRecord
    from .deck import DeckDefinition
    from .semantics import SemanticProgram


COMMANDER_PAIRING_TEMPLATE_ID = "commander-pairing-eligibility-v1"
COMMANDER_PAIRING_EVENT = "game.setup"
COMMANDER_PAIRING_COVERAGE = "commander_pairing_eligibility"
PRINTED_COMMANDER_ELIGIBILITY_CAPABILITY = "format.commander.printed_eligibility"
PRINTED_COMMANDER_ELIGIBILITY_COVERAGE = "printed_commander_eligibility"
PRINTED_COMMANDER_ELIGIBILITY_TEMPLATE = "printed-commander-eligibility-v1"
PARTNER_WITH_SEARCH_CAPABILITY_ID = "library.search.partner_with_named_to_hand"
PARTNER_WITH_SEARCH_MECHANIC_ID = "partner-with-entry-search"
PARTNER_WITH_SEARCH_TEMPLATE_ID = "partner-with-entry-search-v1"


TAGGED_PARTNER_CAPABILITY = "format.commander.pairing.tagged"
TAGGED_PARTNER_KINDS = (
    CommanderPairingKind.PARTNER_CHARACTER_SELECT,
    CommanderPairingKind.PARTNER_FATHER_AND_SON,
    CommanderPairingKind.PARTNER_FRIENDS_FOREVER,
    CommanderPairingKind.PARTNER_SURVIVORS,
)


PAIRING_CAPABILITY_BY_KIND = {
    CommanderPairingKind.PARTNER: "format.commander.pairing.partner",
    CommanderPairingKind.PARTNER_WITH: (
        "format.commander.pairing.partner_with"
    ),
    CommanderPairingKind.CHOOSE_A_BACKGROUND: (
        "format.commander.pairing.choose_background"
    ),
    CommanderPairingKind.DOCTORS_COMPANION: (
        "format.commander.pairing.doctors_companion"
    ),
    **{kind: TAGGED_PARTNER_CAPABILITY for kind in TAGGED_PARTNER_KINDS},
}


class CommanderPairingError(ValueError):
    """A proposed two-commander designation is not compiler-certified."""


class PairingProgramRegistry(Protocol):
    def programs_for_oracle(
        self,
        oracle_id: str,
        *,
        active_zone: str | None = None,
        event: str | None = None,
    ) -> list["SemanticProgram"]: ...

    def card_program_for_oracle(self, oracle_id: str) -> object | None: ...


@dataclass(frozen=True, slots=True)
class CommanderPairingDeclaration:
    kind: CommanderPairingKind
    capability_id: str
    program_key: str
    partner_name: str | None = None


def partner_with_spec_for_material_line(
    material_line: str,
) -> PartnerWithSpec | None:
    """Parse one complete Partner with declaration without reminder prose."""

    match = re.fullmatch(
        (
            r"Partner with (?P<partner>[A-Za-z0-9]"
            r"[A-Za-z0-9 ,&'’-]*[A-Za-z0-9])\.?"
        ),
        material_line.strip(),
        re.IGNORECASE,
    )
    if match is None:
        return None
    partner_name = match.group("partner").strip()
    if partner_name.casefold() in {"itself", "knight"}:
        return None
    try:
        return PartnerWithSpec(partner_name)
    except AbilityFragmentError:
        return None


def pairing_kind_for_material_line(
    material_line: str,
) -> CommanderPairingKind | None:
    """Recognize one exact supported Commander pairing declaration."""

    normalized = material_line.strip().rstrip(".").casefold()
    if partner_with_spec_for_material_line(material_line) is not None:
        return CommanderPairingKind.PARTNER_WITH
    try:
        return CommanderPairingKind(normalized)
    except ValueError:
        return None


def _program_pairing_kind(
    program: "SemanticProgram",
) -> CommanderPairingKind | None:
    matches = [
        kind
        for kind, capability_id in PAIRING_CAPABILITY_BY_KIND.items()
        if program.capability_dependencies == [capability_id]
        and kind.value in program.coverage
    ]
    if len(matches) != 1:
        return None
    kind = matches[0]
    closure = program.capability_closure
    if (
        program.trust_level != "trusted"
        or program.requires_arbiter
        or not program.ability_id.startswith("static:")
        or program.active_zone != "all"
        or program.event != COMMANDER_PAIRING_EVENT
        or program.provenance.get("template_id")
        != COMMANDER_PAIRING_TEMPLATE_ID
        or program.effects
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.event_condition is not None
        or COMMANDER_PAIRING_COVERAGE not in program.coverage
        or kind.value not in program.coverage
        or not isinstance(closure, dict)
        or closure.get("requested") != [PAIRING_CAPABILITY_BY_KIND[kind]]
        or closure.get("trusted") is not True
        or closure.get("blockers") != []
    ):
        return None
    if kind is CommanderPairingKind.PARTNER_WITH:
        if len(program.handlers) != 1:
            return None
        descriptor = program.handlers[0]
        if (
            not isinstance(descriptor, dict)
            or set(descriptor)
            != {"handler_id", "schema_version", "event", "fragment"}
            or descriptor.get("handler_id")
            != PARTNER_WITH_FRAGMENT_HANDLER_ID
            or descriptor.get("schema_version") != 1
            or descriptor.get("event") != COMMANDER_PAIRING_EVENT
        ):
            return None
        try:
            fragment = ability_fragment_from_dict(descriptor["fragment"])
        except (AbilityFragmentError, TypeError):
            return None
        if not isinstance(fragment, PartnerWithSpec):
            return None
    elif program.handlers:
        return None
    return kind


def _program_partner_name(
    program: "SemanticProgram",
    kind: CommanderPairingKind,
) -> str | None:
    if kind is not CommanderPairingKind.PARTNER_WITH:
        return None
    fragment = ability_fragment_from_dict(program.handlers[0]["fragment"])
    assert isinstance(fragment, PartnerWithSpec)
    return fragment.partner_name


def commander_pairing_declaration(
    card_db: "CardDatabase",
    registry: PairingProgramRegistry | None,
    card: "CardRecord",
) -> CommanderPairingDeclaration | None:
    """Read one current typed setup declaration without reparsing Oracle text."""

    options = _pairing_options(card_db, registry, card)
    return options[0] if options and len(options) == 1 else None


def _pairing_options(
    card_db: "CardDatabase",
    registry: PairingProgramRegistry | None,
    card: "CardRecord",
) -> tuple[CommanderPairingDeclaration, ...] | None:
    """An empty tuple means no permission. None means inconsistent authority."""
    if registry is None:
        return ()
    # Imported lazily because the compiler also imports the declaration
    # constants from this module while CardProgram adapters are initializing.
    from .card_programs.validation import (
        canonical_program_fingerprint,
        program_source_is_current,
    )

    oracle_id = copiable_oracle_id(card)
    source = registry.card_program_for_oracle(oracle_id)
    expected = Counter(
        program.key for program in source.abilities
        if program.provenance.get("template_id") == COMMANDER_PAIRING_TEMPLATE_ID
    ) if source is not None else Counter()
    indexed = [
        program for program in registry.programs_for_oracle(
            oracle_id, active_zone="all", event=COMMANDER_PAIRING_EVENT,
        )
        if program.provenance.get("template_id") == COMMANDER_PAIRING_TEMPLATE_ID
    ]
    if Counter(program.key for program in indexed) != expected:
        return None
    options = {}
    for program in indexed:
        kind = _program_pairing_kind(program)
        if (
            kind is None
            or program.oracle_id != card.oracle_id
            or canonical_program_fingerprint(registry, program) is None
            or not program_source_is_current(card_db, program)
        ):
            return None
        name = _program_partner_name(program, kind)
        identity = (kind, name.casefold() if name else None)
        if identity in options:
            return None
        options[identity] = CommanderPairingDeclaration(
            kind=kind,
            capability_id=PAIRING_CAPABILITY_BY_KIND[kind],
            program_key=program.key,
            partner_name=name,
        )
    return tuple(options.values())


def _is_legendary(card: "CardRecord") -> bool:
    _, _, supertypes = type_parts(card.type_line)
    return "legendary" in supertypes


def _is_background(card: "CardRecord") -> bool:
    card_types, subtypes, supertypes = type_parts(card.type_line)
    return bool(
        "legendary" in supertypes
        and "enchantment" in card_types
        and "background" in subtypes
    )


def _is_legendary_creature(card: "CardRecord") -> bool:
    card_types, _, supertypes = type_parts(card.type_line)
    return "legendary" in supertypes and "creature" in card_types


def _is_doctor(card: "CardRecord") -> bool:
    card_types, subtypes, supertypes = type_parts(card.type_line)
    return bool(
        "legendary" in supertypes
        and "creature" in card_types
        and subtypes == {"time lord", "doctor"}
    )


def tagged_partner_kinds_match(
    first: CommanderPairingKind | None,
    second: CommanderPairingKind | None,
) -> bool:
    """Compare the closed CR 702.124i ability variants without source text."""
    return first in TAGGED_PARTNER_KINDS and first is second


def validate_commander_pair(
    card_db: "CardDatabase",
    registry: PairingProgramRegistry | None,
    commanders: tuple["CardRecord", "CardRecord"],
    *,
    capability_profile: str = "commander_review",
    choice: CommanderPairingKind | None = None,
) -> tuple[CommanderPairingDeclaration | None, ...]:
    """Validate CR 702.124g/h/i/j/k/m through one shared typed setup owner."""

    first, second = commanders
    if first.oracle_id == second.oracle_id:
        raise CommanderPairingError(
            "Two commanders must designate distinct Commander-legal cards"
        )
    if not _is_legendary(first) or not _is_legendary(second):
        raise CommanderPairingError(
            "Both cards in a two-commander designation must be legendary"
        )

    left = _pairing_options(card_db, registry, first)
    right = _pairing_options(card_db, registry, second)
    matches = []
    if left is not None and right is not None:
        for card, mate, options, reverse in (
            (first, second, left, False), (second, first, right, True),
        ):
            for option in options:
                if option.kind is CommanderPairingKind.CHOOSE_A_BACKGROUND:
                    if not _is_background(mate):
                        raise CommanderPairingError("No matching typed Partner for Choose a Background")
                elif not (
                    option.kind is CommanderPairingKind.DOCTORS_COMPANION
                    and _is_legendary_creature(card) and _is_doctor(mate)
                ):
                    continue
                matches.append((None, option) if reverse else (option, None))
        for a in left:
            for b in right:
                if _mutual_permission(
                    card_db, registry, commanders, (a, b), capability_profile,
                ):
                    matches.append((a, b))
    if choice is not None:
        # A selection can narrow certified routes, never grant one. Unilateral
        # permissions have a passive counterpart with no declaration.
        matches = [
            route for route in matches
            if all(option is None or option.kind is choice for option in route)
        ]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise CommanderPairingError("Multiple matching typed Partner permissions require a choice")
    raise CommanderPairingError(
        "Two commanders require matching typed Partner, tagged Partner, Partner with, Choose "
        "a Background, or Doctor's companion setup declarations"
    )


def _mutual_permission(
    card_db: "CardDatabase",
    registry: PairingProgramRegistry | None,
    commanders: tuple["CardRecord", "CardRecord"],
    declarations: tuple[CommanderPairingDeclaration, CommanderPairingDeclaration],
    capability_profile: str,
) -> bool:
    first, second = commanders
    kinds = tuple(declaration.kind for declaration in declarations)
    if tagged_partner_kinds_match(*kinds):
        return True
    if kinds == (
        CommanderPairingKind.PARTNER,
        CommanderPairingKind.PARTNER,
    ) and all(
        _is_legendary_creature(card) or _has_printed_commander_permission(card_db, registry, card, capability_profile)
        for card in commanders
    ):
        return True
    if kinds == (
        CommanderPairingKind.PARTNER_WITH,
        CommanderPairingKind.PARTNER_WITH,
    ) and all(_is_legendary_creature(card) for card in commanders):
        try:
            named = tuple(
                card_db.lookup(declaration.partner_name, fuzzy=False)
                for declaration in declarations
                if declaration is not None
                and declaration.partner_name is not None
            )
        except KeyError:
            named = ()
        if (
            len(named) == 2
            and named[0].oracle_id == second.oracle_id
            and named[1].oracle_id == first.oracle_id
        ):
            return True
    return False


def _has_printed_commander_permission(
    card_db: "CardDatabase",
    registry: PairingProgramRegistry | None,
    card: "CardRecord",
    capability_profile: str,
) -> bool:
    """Accept one current, unconditional setup declaration for the front face."""
    if registry is None:
        return False

    from .card_program_faces import program_matches_face
    from .card_programs.validation import (
        canonical_program_fingerprint,
        program_source_is_current,
    )
    from .rules.capabilities import load_default_capability_registry

    declarations = [
        program for program in registry.programs_for_oracle(
            card.oracle_id, active_zone="all", event=COMMANDER_PAIRING_EVENT
        )
        if program.provenance.get("template_id") == PRINTED_COMMANDER_ELIGIBILITY_TEMPLATE
        and program_matches_face(card, program)
    ]
    if len(declarations) != 1:
        return False
    program = declarations[0]
    required = [PRINTED_COMMANDER_ELIGIBILITY_CAPABILITY]
    if (
        program.oracle_id != card.oracle_id
        or program.trust_level != "trusted"
        or program.requires_arbiter
        or not program.ability_id.startswith("static:")
        or program.capability_dependencies != required
        or PRINTED_COMMANDER_ELIGIBILITY_COVERAGE not in program.coverage
        or program.handlers
        or program.effects
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.event_condition is not None
    ):
        return False
    closure = load_default_capability_registry().closure(required, profile=capability_profile)
    return (
        closure.trusted
        and program.capability_closure == closure.to_dict()
        and canonical_program_fingerprint(registry, program) is not None
        and program_source_is_current(card_db, program)
    )



def _has_off_battlefield_creature_eligibility(
    card_db: "CardDatabase",
    registry: PairingProgramRegistry | None,
    card: "CardRecord",
    capability_profile: str,
) -> bool:
    """Use a compiled front-face characteristic change during deck setup."""
    if registry is None:
        return False
    from .card_program_faces import program_matches_face
    from .card_programs.admission import program_has_complete_card_program_admission
    from .card_programs.validation import canonical_program_fingerprint, program_source_is_current
    from .off_battlefield_creatures import (
        OFF_BATTLEFIELD_SELF_CREATURE_CAPABILITY, OFF_BATTLEFIELD_SELF_CREATURE_HANDLER,
    )
    from .rules.capabilities import load_default_capability_registry
    from .semantic_runtime.off_battlefield_creatures import OffBattlefieldSelfCreatureHandler

    matches = [
        program for program in registry.programs_for_oracle(card.oracle_id, active_zone="all", event="continuous")
        if len(program.handlers) == 1
        and program.handlers[0].get("handler_id") == OFF_BATTLEFIELD_SELF_CREATURE_HANDLER
        and program_matches_face(card, program)
    ]
    if len(matches) != 1:
        return False
    program = matches[0]
    required = [OFF_BATTLEFIELD_SELF_CREATURE_CAPABILITY]
    if (program.oracle_id != card.oracle_id or program.trust_level != "trusted"
            or program.requires_arbiter or program.provenance.get("granted_only")
            or not program.ability_id.startswith("static:")
            or program.capability_dependencies != required or program.effects
            or program.target_schema is not None or program.cost_schema is not None
            or program.event_condition is not None
            or not program_has_complete_card_program_admission(program)
            or canonical_program_fingerprint(registry, program) is None
            or not program_source_is_current(card_db, program)):
        return False
    closure = load_default_capability_registry().closure(required, profile=capability_profile)
    if not closure.trusted or program.capability_closure != closure.to_dict():
        return False
    try:
        OffBattlefieldSelfCreatureHandler().validate(program.handlers[0])
    except ValueError:
        return False
    return True


def intrinsic_commander_eligibility(card_types, subtypes, supertypes, power, toughness) -> bool:
    return "legendary" in supertypes and (
        "creature" in card_types
        or "vehicle" in subtypes
        or ("spacecraft" in subtypes and bool(power and toughness))
    )


def _validate_single_commander(
    card_db: "CardDatabase",
    registry: PairingProgramRegistry | None,
    card: "CardRecord",
    capability_profile: str,
) -> None:
    front = card.faces[0] if card.faces else None
    type_line = str(front.get("type_line") or "") if front is not None else card.type_line
    card_types, subtypes, supertypes = type_parts(type_line)
    power = front.get("power") if front is not None else card.power
    toughness = front.get("toughness") if front is not None else card.toughness
    if intrinsic_commander_eligibility(card_types, subtypes, supertypes, power, toughness):
        return
    if "legendary" in supertypes and _has_off_battlefield_creature_eligibility(
        card_db, registry, card, capability_profile,
    ):
        return
    if "planeswalker" in card_types and _has_printed_commander_permission(
        card_db, registry, card, capability_profile
    ):
        return
    raise ValueError(f"{card.name} lacks supported eligibility as a single commander")


def validated_commander_counts(
    card_db: "CardDatabase",
    registry: PairingProgramRegistry | None,
    deck: "DeckDefinition",
    *,
    strict_profile: str | None = None,
    mainboard_only: bool = False,
) -> dict[str, int]:
    """Validate all designations, optionally returning only unallocated mainboard counts."""

    from .deck import CommanderDeckInventory

    if issue := deck.commander_format_issue():
        raise ValueError(issue)
    inventory = CommanderDeckInventory.resolve(card_db, deck)
    commander_records = inventory.commanders(required=strict_profile is not None)
    commander_counts = Counter(record.name for record in commander_records)
    if len(commander_records) == 2:
        validate_commander_pair(
            card_db, registry, commander_records, capability_profile=strict_profile or "commander_review",
            choice=deck.commander_pairing,
        )
    if len(commander_records) == 1 and strict_profile is not None:
        _validate_single_commander(card_db, registry, commander_records[0], strict_profile)
    if mainboard_only:
        # Inventory validation already proved that every board copy is designated.
        # Reserve those exact copies before walking the submitted entry order.
        commander_counts -= inventory.board
    return dict(commander_counts)


__all__ = [
    "COMMANDER_PAIRING_COVERAGE",
    "COMMANDER_PAIRING_EVENT",
    "COMMANDER_PAIRING_TEMPLATE_ID",
    "CommanderPairingDeclaration",
    "CommanderPairingError",
    "CommanderPairingKind",
    "PAIRING_CAPABILITY_BY_KIND",
    "TAGGED_PARTNER_CAPABILITY",
    "TAGGED_PARTNER_KINDS",
    "PARTNER_WITH_SEARCH_CAPABILITY_ID",
    "PARTNER_WITH_SEARCH_MECHANIC_ID",
    "PARTNER_WITH_SEARCH_TEMPLATE_ID",
    "commander_pairing_declaration",
    "pairing_kind_for_material_line",
    "partner_with_spec_for_material_line",
    "validate_commander_pair",
    "validated_commander_counts",
]
