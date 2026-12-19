from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Protocol

from .card_programs.admission import program_has_complete_card_program_admission
from .kicker import (
    FixedManaKickerSpec, KICKER_MECHANIC_ID, KICKER_RUNTIME_EVENT,
    POSITIVE_GENERIC_KICKER_X, supports_positive_generic_kicker,
)
from .nonmana_kicker import FixedNonmanaKickerSpec
from .paired_kicker import (
    PAIRED_KICKER_PAID_FIELD, PAID_PAIRED_KICKER_LINKS, PAID_PAIRED_KICKER_PRICES,
    PairedKickerPaid, PairedManaKickerSpec, paired_kicker_spec,
)
from .compiler.oracle_source_text import without_parenthetical_reminder
from .semantic_runtime.kicker import default_fixed_mana_kicker_registry


class CompiledKickerHost(Protocol):
    semantics: Any

    def card_record(self, card: Any) -> Any: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...


def compiled_kicker_spec(
    host: CompiledKickerHost,
    card: Any,
) -> FixedManaKickerSpec | FixedNonmanaKickerSpec | PairedManaKickerSpec | None:
    """Return one complete-card-admitted source-pinned Kicker descriptor."""

    record = host.card_record(card)
    if (
        record is None
        or record.oracle_id != card.oracle_id
        or record.layout != "normal"
        or record.faces
        or KICKER_MECHANIC_ID
        not in {str(value).casefold() for value in record.keywords}
        or card.annotations.get("copy_overrides") is not None
    ):
        return None
    spec = printed_kicker_spec(host, record.oracle_id)
    if spec is None or not _matches_printed_kicker(record, spec):
        return None
    if (
        isinstance(spec, FixedManaKickerSpec) and spec.has_positive_generic_x
        and not supports_positive_generic_kicker(record, "front")
    ):
        return None
    return spec


_PAIRED_KICKER_PRICE = r"(?:\{(?:[1-9][0-9]*|[WUBRGC])\})+"
_PAIRED_KICKER_LINE = re.compile(
    rf"Kicker (?P<first>{_PAIRED_KICKER_PRICE}) and/or (?P<second>{_PAIRED_KICKER_PRICE})\.?$",
    re.I,
)


def _matches_paired_kicker_line(line: str, spec: PairedManaKickerSpec) -> bool:
    """Match a printed paired-kicker line strictly against the spec's version and order."""
    if spec.schema_version == 1:
        return paired_kicker_spec(line) == spec
    match = _PAIRED_KICKER_LINE.fullmatch(" ".join(line.split()))
    if match is None:
        return False
    try:
        parsed = PairedManaKickerSpec(
            (match["first"].upper(), match["second"].upper()),
            schema_version=spec.schema_version,
        )
    except ValueError:
        return False
    return parsed == spec


def _matches_printed_kicker(record, spec) -> bool:
    """Bind a cost to the printed line, including the order of paired prices."""
    # A sticker kicker also imposes a conditional cost. An ordinary payment
    # cannot discharge it even when the mana prices happen to match.
    if any(" ".join(str(word).casefold().split()) == "sticker kicker" for word in record.keywords):
        return False
    if not hasattr(record, "oracle_text"):
        # Legacy projections expose only the admitted program and keywords.
        return True
    if type(record.oracle_text) is not str:
        return False
    lines = tuple(line.strip() for line in record.oracle_text.splitlines())
    if re.search(r"\bsticker\s+kicker\b", " ".join(
            without_parenthetical_reminder(line) for line in lines), re.I):
        return False
    # A second printed line cannot be identified by the single admitted
    # descriptor. Never attach its results to the first line's receipt.
    if sum(len(re.findall(r"(?:^|[,;.]\s*)(?:multi)?kicker\b", without_parenthetical_reminder(line), re.I))
           for line in lines) != 1:
        return False
    if isinstance(spec, PairedManaKickerSpec):
        return sum(_matches_paired_kicker_line(without_parenthetical_reminder(line), spec)
                   for line in lines) == 1
    return (spec.line_index < len(lines)
            and lines[spec.line_index] == spec.oracle_line.strip()
            and spec.ability_id == f"ab{spec.line_index + 1}")


def printed_kicker_spec(
    host: CompiledKickerHost, oracle_id: str,
) -> FixedManaKickerSpec | FixedNonmanaKickerSpec | PairedManaKickerSpec | None:
    """Read the single admitted printed descriptor, independent of current zone."""
    registry = default_fixed_mana_kicker_registry()
    result: list[FixedManaKickerSpec | FixedNonmanaKickerSpec | PairedManaKickerSpec] = []
    for program in host.semantics.runtime_handler_programs_for_oracle(
        oracle_id,
        active_zone="all",
        event=KICKER_RUNTIME_EVENT,
    ):
        if (
            getattr(program, "oracle_id", oracle_id) != oracle_id
            or not host.semantic_program_is_current_trusted(program)
            or not program_has_complete_card_program_admission(program)
        ):
            continue
        for descriptor in program.handlers:
            if registry.describe(str(descriptor.get("handler_id") or "")) is None:
                continue
            result.extend(registry.lower(descriptor, None))
    if len(result) != 1:
        return None
    # Recheck the physical printing for retained casts too. card_record()
    # may now describe an unrelated copy after a later zone change.
    database = getattr(host, "card_db", None)
    if database is not None:
        record = database.by_oracle_id(oracle_id)
        if (record is None or record.oracle_id != oracle_id or record.layout != "normal"
                or record.faces or not _matches_printed_kicker(record, result[0])):
            return None
    return result[0]


def compiled_fixed_mana_kicker_spec(host,card):
    """Compatibility entry point retaining the historical fixed-mana return type."""
    spec=compiled_kicker_spec(host,card)
    return spec if isinstance(spec, FixedManaKickerSpec) and not spec.has_positive_generic_x else None


@dataclass(frozen=True, slots=True)
class KickerSource:
    """Identity of the object at declaration or at the retained spell cast."""

    object_id: str
    logical_object_id: str
    oracle_id: str

    def __post_init__(self):
        if (any(type(value) is not str or not value.strip()
                for value in (self.object_id, self.logical_object_id, self.oracle_id))
                or re.fullmatch(re.escape(self.object_id) + r"@(?:0|[1-9][0-9]*)",
                                self.logical_object_id) is None):
            raise ValueError("Invalid Kicker object incarnation")

    @classmethod
    def current(cls, card) -> KickerSource:
        return cls(card.object_id, card.logical_object_id, card.oracle_id)

    @classmethod
    def from_cast(cls, host, program, context, *, controller, source_object_id) -> KickerSource:
        """Recover the original spell even if the physical card changed zones."""
        logical = context.get("logical_object_id")
        if (context.get("event") != "spell.cast" or not source_object_id
                or context.get("object_id") != source_object_id
                or type(controller) is not str or not controller or context.get("controller") != controller
                or context.get("source_logical_object_id", logical) != logical
                or type(context.get("stack")) is not str or not context["stack"]):
            raise ValueError("Kicker lost its original source cast")
        source = host.state.cards.get(source_object_id)
        if source is None or source.oracle_id != program.oracle_id or source.object_id != source_object_id:
            raise ValueError("Kicker lost its original printed source")
        version = context.get("schema_version")
        if "schema_version" in context and (type(version) is not int or version not in range(1, 11)):
            raise ValueError("Invalid Kicker cast schema")
        if version == 9 or PAIRED_KICKER_PAID_FIELD in context:
            if (version not in (None, 9) or context.get("kicked") is not True
                    or context.get(PAIRED_KICKER_PAID_FIELD) is None):
                raise ValueError("Paired Kicker requires its original cast receipt")
        if (context.get(PAIRED_KICKER_PAID_FIELD) is None
                and (PAID_PAIRED_KICKER_LINKS in context or PAID_PAIRED_KICKER_PRICES in context)):
            raise ValueError("Kicker projections lost their paired receipt")
        if ("kicker_fingerprint" in context or context.get("schema_version") == 10) and (
                type(context.get("schema_version")) is not int or context["schema_version"] != 10
                or type(context.get("kicker_fingerprint")) is not str
                or re.fullmatch(r"[0-9a-f]{64}", context["kicker_fingerprint"]) is None
                or context.get("kicked") is not True
                or PAIRED_KICKER_PAID_FIELD in context):
            raise ValueError("Mixed Kicker contracts on the same cast")
        return cls(source_object_id, logical, program.oracle_id)


@dataclass(frozen=True, slots=True)
class KickerReceipt:
    """Transient declaration for one source and one printed kicker descriptor.

    A paired descriptor has a single fingerprint and two printed positions.
    Do not persist an announcement on the card before payment succeeds.
    """

    source: KickerSource
    ability_id: str
    fingerprint: str
    ordinals: tuple[int, ...]
    repetitions: int = 1

    def __post_init__(self):
        if (not isinstance(self.source, KickerSource)
                or type(self.ability_id) is not str or not self.ability_id.strip()
                or type(self.fingerprint) is not str
                or re.fullmatch(r"[0-9a-f]{64}", self.fingerprint) is None
                or type(self.ordinals) is not tuple
                or any(type(index) is not int for index in self.ordinals)
                or self.ordinals not in ((1,), (2,), (1, 2))
                or type(self.repetitions) is not int or self.repetitions < 1
                or self.repetitions > 1 and self.ordinals != (1,)):
            raise ValueError("Invalid Kicker source or printed positions")

    @classmethod
    def from_pair(cls, source: KickerSource, spec: PairedManaKickerSpec, paid: PairedKickerPaid) -> KickerReceipt:
        # Only one printed descriptor is admitted, so ordinal + descriptor
        # identity disambiguates the two abilities without a new wire field.
        if (not isinstance(spec, PairedManaKickerSpec) or not isinstance(paid, PairedKickerPaid)
                or paid.schema_version != spec.schema_version
                or paid.fingerprint != spec.fingerprint or paid.prices != spec.prices):
            raise ValueError("The original selected Kicker pieces are stale")
        return cls(source, "paired-kicker",
                   spec.fingerprint, paid.selected_ordinals)

    @property
    def count(self) -> int:
        # Repeating one multikicker instance never creates new ordinals.
        return len(self.ordinals) * self.repetitions

    def linked_to(self, source: KickerSource, *, ability_id: str, fingerprint: str, ordinal: int) -> bool:
        return (
            source == self.source
            and ability_id == self.ability_id and fingerprint == self.fingerprint
            and type(ordinal) is int and ordinal in self.ordinals
        )


ANNOUNCED_KICKER_COUNT = "_announced_kicker_count"


@dataclass(frozen=True, slots=True)
class KickerAnnouncement:
    """Counts on a quoted option, before any payment or object mutation."""

    ordinary: bool
    paired: PairedKickerPaid | None
    repetitions: int

    @property
    def count(self) -> int:
        positions = len(self.paired.selected_ordinals) if self.paired else int(self.ordinary)
        return positions + self.repetitions

    @classmethod
    def from_option(cls, option) -> KickerAnnouncement:
        from .rules.casting.multikicker_costs import multikicker_option_fact

        # Event projections are derived from the sealed mask after commit.
        # Never accept a second source of ordinal identity on a cast option.
        if PAID_PAIRED_KICKER_LINKS in option or PAID_PAIRED_KICKER_PRICES in option:
            raise ValueError("Kicker event projections are not payment declarations")
        ordinary = str(option.get("kind") or "").casefold() == KICKER_MECHANIC_ID
        paired = PairedKickerPaid.optional_from_option(option)
        repeated = multikicker_option_fact(option)
        result = cls(ordinary and paired is None, paired, repeated["count"] if repeated else 0)
        if ANNOUNCED_KICKER_COUNT in option:
            count = option[ANNOUNCED_KICKER_COUNT]
            if type(count) is not int or count != result.count:
                raise ValueError("Kicker announcement changed after cost determination")
        return result


def validate_kicker_commit(host, card, option, *, announced_x=None) -> KickerReceipt | None:
    paid_x = option.get(POSITIVE_GENERIC_KICKER_X)
    paired = KickerAnnouncement.from_option(option).paired
    if str(option.get("kind") or "").casefold() != KICKER_MECHANIC_ID:
        if paid_x is not None or paired is not None or option.get("kicker_fingerprint") is not None:
            raise ValueError("Only a Kicker cost may bind its announced X or printed contract")
        return None
    spec = compiled_kicker_spec(host, card)
    if spec is None or option.get("kicker_fingerprint") != spec.fingerprint:
        raise ValueError('The sealed Kicker contract changed before commit')
    if isinstance(spec, FixedManaKickerSpec) and spec.has_positive_generic_x:
        if type(paid_x) is not int or paid_x < 1 or type(announced_x) is not int or paid_x != announced_x:
            raise ValueError('The sealed Kicker X changed before commit')
    elif paid_x is not None:
        raise ValueError('The sealed fixed Kicker cost cannot bind X')
    if isinstance(spec, PairedManaKickerSpec):
        if paired is None:
            raise ValueError("Missing paired Kicker declaration")
        return KickerReceipt.from_pair(KickerSource.current(card), spec, paired)
    if paired is not None:
        raise ValueError("Only a represented paired Kicker can carry selected pieces")
    if isinstance(spec,FixedNonmanaKickerSpec):
        from .replacement.immutable import thaw_value
        expected=[thaw_value(v) for v in spec.additional_costs]
        current=option.get('additional_costs')
        if not isinstance(current,list) or current[-len(expected):]!=expected:
            raise ValueError('The sealed nonmana Kicker payment changed before commit')
    return KickerReceipt(KickerSource.current(card), spec.ability_id, spec.fingerprint, (1,))


__all__ = [
    "ANNOUNCED_KICKER_COUNT", "KickerAnnouncement",
    "CompiledKickerHost", "KickerReceipt", "KickerSource", "compiled_fixed_mana_kicker_spec",
    "compiled_kicker_spec", "validate_kicker_commit",
]
