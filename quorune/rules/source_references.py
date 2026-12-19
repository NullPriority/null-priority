from __future__ import annotations

"""Closed CR 201.5/201.5c source-name references.

This model does not guess arbitrary nicknames.  It recognizes the full Oracle
name and one complete leading name separated by a comma, a represented title
delimiter, or an ordinary two-word name.  Those are the bounded shortened
forms used by the represented Oracle grammar.  Other abbreviations remain
residuals.
"""

from dataclasses import dataclass
from functools import lru_cache
import re

from ..util import normalize_card_name

_register_source_ref_pattern = None


def _get_register_source_ref_pattern():
    global _register_source_ref_pattern
    if _register_source_ref_pattern is None:
        from ..compiler.regex_working_set import register_source_reference_pattern
        _register_source_ref_pattern = register_source_reference_pattern
    return _register_source_ref_pattern


SOURCE_REFERENCE_SCHEMA_VERSION = 2
# New cycling-damage programs bind the post-discard object; old records retain
# their original source-frame interpretation when this marker is absent.
CYCLED_SOURCE_DAMAGE_COVERAGE = 'fixed-cycled-source-damage'


_SOURCE_SELF_PERMANENT_TYPES = {
    "this artifact": "artifact",
    "this aura": "enchantment",
    "this battle": "battle",
    "this class": "enchantment",
    "this creature": "creature",
    "this enchantment": "enchantment",
    "this equipment": "artifact",
    "this land": "land",
    "this permanent": "permanent",
    "this planeswalker": "planeswalker",
    "this saga": "enchantment",
    "this spacecraft": "artifact",
    "this vehicle": "artifact",
}


class SourceReferenceError(ValueError):
    """Raised when a source-reference vocabulary cannot be constructed."""


def source_self_permanent_type(candidate: object) -> str | None:
    """Return a compile-time self descriptor's canonical permanent type.

    Oracle's ``this Aura``-style wording identifies the source object; the
    descriptor is not a resolution-time characteristic predicate.  Returning
    the canonical card type lets compiler templates retain stable labels while
    their executable reference remains the physical ``$source`` identity.
    """

    if type(candidate) is not str:
        return None
    normalized = " ".join(candidate.casefold().split())
    return _SOURCE_SELF_PERMANENT_TYPES.get(normalized)


def source_self_permanent_pattern() -> str:
    """Return the compiler regex for the same closed self-label vocabulary."""
    return '(?:' + '|'.join(re.escape(value) for value in _SOURCE_SELF_PERMANENT_TYPES) + ')'


_TITLE_SOURCE_RE = re.compile(
    r"(?P<leading>.+?)\s+(?:the|of)\s+(?P<title>\S(?:.*\S)?)",
    re.IGNORECASE,
)
_TWO_WORD_SOURCE_RE = re.compile(r"(?P<leading>\S+)\s+(?P<title>\S+)")
_RANKED_SOURCE_RE = re.compile(
    r"(?P<rank>Admiral|Captain|Commander|Ensign|Lieutenant)\s+\S+\s+(?P<surname>\S+)",
)


@lru_cache(maxsize=1024)
def _parse_source_reference_fields(card_name: str) -> tuple[str, str | None, tuple[str, ...]]:
    full_name = " ".join(card_name.split())
    if not full_name:
        raise SourceReferenceError("Source name must be nonempty")
    normalized_full = normalize_card_name(full_name)
    if not normalized_full:
        raise SourceReferenceError("Source name must be nonempty")

    shortened_name: str | None = None
    normalized_names = [normalized_full]
    if "," in full_name:
        leading, suffix = full_name.split(",", 1)
        leading = leading.strip()
        if not leading or not suffix.strip():
            raise SourceReferenceError("Malformed comma-qualified source name")
        normalized_leading = normalize_card_name(leading)
        if normalized_leading and normalized_leading != normalized_full:
            shortened_name = leading
            normalized_names.append(normalized_leading)
    else:
        title = _TITLE_SOURCE_RE.fullmatch(full_name)
        two_word = _TWO_WORD_SOURCE_RE.fullmatch(full_name) if title is None else None
        bounded = title or two_word
        if bounded is not None:
            leading = bounded.group("leading").strip()
            normalized_leading = normalize_card_name(leading)
            if normalized_leading and normalized_leading != normalized_full:
                shortened_name = leading
                normalized_names.append(normalized_leading)
        else:
            ranked = _RANKED_SOURCE_RE.fullmatch(full_name)
            if ranked is not None:
                leading = f"{ranked.group('rank')} {ranked.group('surname')}"
                normalized_leading = normalize_card_name(leading)
                if normalized_leading and normalized_leading != normalized_full:
                    shortened_name = leading
                    normalized_names.append(normalized_leading)
    return full_name, shortened_name, tuple(normalized_names)


@dataclass(frozen=True, slots=True, init=False)
class SourceReferenceSpec:
    """Immutable full and bounded-shortened names for one source object."""

    schema_version: int
    full_name: str
    shortened_name: str | None
    normalized_names: tuple[str, ...]

    def __init__(self, card_name: str):
        if type(card_name) is not str:
            raise SourceReferenceError("Source name must be a string")
        full_name, shortened_name, normalized_names = _parse_source_reference_fields(card_name)
        object.__setattr__(self, "schema_version", SOURCE_REFERENCE_SCHEMA_VERSION)
        object.__setattr__(self, "full_name", full_name)
        object.__setattr__(self, "shortened_name", shortened_name)
        object.__setattr__(self, "normalized_names", normalized_names)

    @property
    def display_names(self) -> tuple[str, ...]:
        return (
            (self.full_name, self.shortened_name)
            if self.shortened_name is not None
            else (self.full_name,)
        )

    @property
    def regex_pattern(self) -> str:
        values = sorted(self.display_names, key=len, reverse=True)
        pattern = "(?:" + "|".join(re.escape(value) for value in values) + ")"
        _get_register_source_ref_pattern()(pattern, tuple(values))
        return pattern

    def matches(self, candidate: object) -> bool:
        if type(candidate) is not str:
            return False
        normalized = normalize_card_name(candidate)
        return bool(normalized) and normalized in self.normalized_names


def matches_source_power_reference(candidate: str, card_name: str) -> bool:
    return source_self_permanent_type(candidate) is not None or SourceReferenceSpec(card_name).matches(candidate)


PUBLIC_ZONES = frozenset({"battlefield", "graveyard", "exile", "command", "stack"})


def _require_nonempty_str(value: object, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise SourceReferenceError(f"{label} must be a nonempty string")
    return value


@dataclass(frozen=True, slots=True)
class GrantedSourceReference:
    """CR 201.5a physical-object binding for an ability granted by another object.

    The granting ability's source name refers only to the specific object that
    granted the ability, never to another object sharing the same name.  Copying
    the granted ability onto a new object preserves this binding.  If the
    granted ability itself moves the granting source to a different public zone,
    ``rebind_after_public_zone_move`` updates ``current_object_id`` to the new
    zone object created under CR 400.7.
    """

    granting_source_object_id: str
    printed_name: str
    current_object_id: str
    granted_to_object_id: str | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        _require_nonempty_str(self.granting_source_object_id, "granting_source_object_id")
        _require_nonempty_str(self.printed_name, "printed_name")
        _require_nonempty_str(self.current_object_id, "current_object_id")
        if self.granted_to_object_id is not None:
            _require_nonempty_str(self.granted_to_object_id, "granted_to_object_id")
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise SourceReferenceError("Unsupported GrantedSourceReference schema_version")

    def matches_object(self, object_id: object, *, printed_name: object = None) -> bool:
        """Match strictly by bound physical object identity, ignoring same-name impostors."""
        del printed_name  # Name changes or duplicate names never redirect CR 201.5a identity.
        return type(object_id) is str and object_id == self.current_object_id

    def copy_to_new_object(self, new_holder_object_id: str) -> GrantedSourceReference:
        """Copy the granted ability onto a new object while preserving its source binding."""
        holder = _require_nonempty_str(new_holder_object_id, "new_holder_object_id")
        return GrantedSourceReference(
            granting_source_object_id=self.granting_source_object_id,
            printed_name=self.printed_name,
            current_object_id=self.current_object_id,
            granted_to_object_id=holder,
            schema_version=self.schema_version,
        )

    def rebind_after_public_zone_move(
        self,
        new_object_id: str,
        *,
        to_zone: str,
        moved_by_granted_ability: bool,
    ) -> GrantedSourceReference:
        """Rebind only when the granted ability itself moved the source to a public zone."""
        target = _require_nonempty_str(new_object_id, "new_object_id")
        zone = _require_nonempty_str(to_zone, "to_zone").casefold()
        if not moved_by_granted_ability:
            return self
        if zone not in PUBLIC_ZONES:
            raise SourceReferenceError(
                f"CR 201.5a rebinding applies only to public zones, got {to_zone!r}"
            )
        return GrantedSourceReference(
            granting_source_object_id=self.granting_source_object_id,
            printed_name=self.printed_name,
            current_object_id=target,
            granted_to_object_id=self.granted_to_object_id,
            schema_version=self.schema_version,
        )


def bind_granted_ability_source_reference(
    *,
    granting_source_object_id: str,
    printed_name: str,
    granted_to_object_id: str | None = None,
) -> GrantedSourceReference:
    """Create a CR 201.5a source binding for a newly granted ability."""
    return GrantedSourceReference(
        granting_source_object_id=granting_source_object_id,
        printed_name=printed_name,
        current_object_id=granting_source_object_id,
        granted_to_object_id=granted_to_object_id,
    )


def _apostrophe_flexible_escape(name: str) -> str:
    return "".join(
        r"['’]" if ch in ("'", "’") else re.escape(ch)
        for ch in name
    )


def substitute_gained_ability_self_name(
    ability_text: str,
    *,
    original_name: str,
    recipient_name: str,
) -> str:
    """Rewrite CR 201.5b self-name references when a different-named object gains an ability.

    Uses ``SourceReferenceSpec(original_name)`` so full and bounded CR 201.5c
    shortened forms match longest-first without substring or partial-word guesses.
    Literal name predicates such as ``named <name>`` are left untouched.
    """
    if type(ability_text) is not str:
        raise SourceReferenceError("ability_text must be a string")
    recipient = _require_nonempty_str(recipient_name, "recipient_name")
    spec = SourceReferenceSpec(original_name)
    if normalize_card_name(recipient) == normalize_card_name(spec.full_name):
        return ability_text
    alternatives = "|".join(
        _apostrophe_flexible_escape(name)
        for name in sorted(spec.display_names, key=len, reverse=True)
    )
    pattern = re.compile(
        rf"(?P<prefix>\bnamed\s+)?(?<![\w-])(?P<self>{alternatives})(?![\w-])",
        re.IGNORECASE,
    )
    return pattern.sub(
        lambda match: match.group(0) if match.group("prefix") else recipient,
        ability_text,
    )


__all__ = [
    "SOURCE_REFERENCE_SCHEMA_VERSION",
    "CYCLED_SOURCE_DAMAGE_COVERAGE",
    "PUBLIC_ZONES",
    "SourceReferenceError",
    "SourceReferenceSpec",
    "GrantedSourceReference",
    "bind_granted_ability_source_reference",
    "substitute_gained_ability_self_name",
    "source_self_permanent_type",
    "source_self_permanent_pattern",
]
