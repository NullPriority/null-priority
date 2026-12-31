"""Canonical shared helpers for ``quorune.rules.p2_*`` modules.

Centralizes the highest-frequency normalization, syntactic type-line parsing,
input validation, replay hashing, and APNAP turn-order helpers so Phase 2
migrations and future Stage A batches share one tested implementation.

Core repository reuses:
- ``quorune.external_entry_state_model.PERMANENT_CARD_TYPES`` (re-exported as
  :data:`PERMANENT_TYPES`).
- ``quorune.util.stable_json_bytes`` (used by :func:`state_replay_hash`).

Note on type-line parsing:
    :func:`split_type_line` performs a pure syntactic split into lowercased
    ``(left_tokens, right_tokens)`` and therefore retains supertypes (such as
    ``"legendary"``, ``"basic"``, ``"snow"``) in ``left_tokens`` and accepts
    arbitrary subtype tokens without vocabulary validation. This matches the
    existing contract across ``p2_*.py``. For full CR 205 vocabulary-validated
    layer evaluation (separating supertypes from card types and validating
    planar/dungeon subtypes), use
    ``quorune.characteristic_evaluation.type_parts``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Literal

from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..util import pay_mana_from_pool, stable_json_bytes

PERMANENT_TYPES: frozenset[str] = PERMANENT_CARD_TYPES
STANDARD_CARD_TYPES: frozenset[str] = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
    }
)
WUBRG_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")
WUBRG_SET: frozenset[str] = frozenset(WUBRG_COLORS)
MANA_SYMBOL_RE: re.Pattern[str] = re.compile(r"\{([^}]+)\}")
VARIABLE_MANA_SYMBOLS: frozenset[str] = frozenset({"X", "Y", "Z"})

_TYPE_LINE_SEPARATORS: tuple[str, ...] = ("—", "–", "--", " - ", "-")
_EXPLICIT_SEQUENCE_TYPES = (list, tuple, set, frozenset)
_INSTANT_OR_SORCERY: frozenset[str] = frozenset({"instant", "sorcery"})
_ARTIFACT_OR_ENCHANTMENT: frozenset[str] = frozenset({"artifact", "enchantment"})

__all__ = [
    "MANA_SYMBOL_RE",
    "PERMANENT_TYPES",
    "STANDARD_CARD_TYPES",
    "VARIABLE_MANA_SYMBOLS",
    "WUBRG_COLORS",
    "WUBRG_SET",
    "apnap_order",
    "apnap_order_active",
    "can_pay_mana_spec",
    "card_subtypes",
    "card_types",
    "count_wubrg_colors",
    "extract_mana_symbols",
    "extract_standard_card_types",
    "has_subtype",
    "is_artifact_or_enchantment_type_line",
    "is_creature",
    "is_instant_or_sorcery",
    "is_land",
    "is_permanent_type_line",
    "mana_value_from_cost",
    "mana_value_from_symbols",
    "non_empty_str",
    "normalize_tokens",
    "normalize_tokens_ordered",
    "normalize_types",
    "primary_types",
    "require_bool",
    "require_closed_mapping",
    "require_nonneg_int",
    "require_schema_version",
    "split_type_line",
    "state_replay_hash",
    "token_characteristics",
    "token_spec",
]


def normalize_tokens(raw: Iterable[str] | None) -> frozenset[str]:
    """Return stripped, casefolded non-empty string tokens as a ``frozenset``.

    Non-string elements and whitespace-only strings are ignored. ``None``
    returns an empty ``frozenset``. Passing ``str``, ``bytes``, or
    ``bytearray`` directly raises ``TypeError`` to prevent character-level
    iteration bugs.
    """
    if raw is None:
        return frozenset()
    if isinstance(raw, (str, bytes, bytearray)):
        raise TypeError("normalize_tokens expects an iterable of strings, not a bare string/bytes")
    return frozenset(
        token.strip().casefold()
        for token in raw
        if isinstance(token, str) and token.strip()
    )


def normalize_tokens_ordered(raw: Iterable[str]) -> tuple[str, ...]:
    """Return stripped non-empty string tokens preserving original case and order.

    Deduplicates case-insensitively (via ``casefold()``), keeping the first
    seen casing. Non-string elements and whitespace-only strings are ignored.
    """
    seen: list[str] = []
    lower_seen: set[str] = set()
    for item in raw:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()
        if not cleaned:
            continue
        key = cleaned.casefold()
        if key not in lower_seen:
            lower_seen.add(key)
            seen.append(cleaned)
    return tuple(seen)


def split_type_line(type_line: str | None) -> tuple[frozenset[str], frozenset[str]]:
    """Split a Magic type line into ``(primary_tokens, subtype_tokens)``.

    Handles em-dash (``—``), en-dash (``–``), ASCII double-hyphen (``--``),
    spaced hyphen (`` - ``), and bare hyphen (``-``) separators, checked in
    that precedence order so hyphenated subtypes like ``Assembly-Worker`` stay
    intact when preceded by a stronger separator. Multi-face type lines joined
    with ``//`` are split per face and unioned so ``//`` never leaks as a token.

    ``primary_tokens`` contains all left-hand tokens (supertypes and card
    types) lowercased via ``casefold()``. Non-string and ``None`` inputs return
    ``(frozenset(), frozenset())``.
    """
    if not isinstance(type_line, str) or not type_line.strip():
        return frozenset(), frozenset()
    if "//" in type_line:
        left_all: set[str] = set()
        right_all: set[str] = set()
        for face in type_line.split("//"):
            face_left, face_right = split_type_line(face)
            left_all.update(face_left)
            right_all.update(face_right)
        return frozenset(left_all), frozenset(right_all)
    for sep in _TYPE_LINE_SEPARATORS:
        if sep in type_line:
            left, right = type_line.split(sep, 1)
            return normalize_tokens(left.split()), normalize_tokens(right.split())
    return normalize_tokens(type_line.split()), frozenset()


def normalize_types(raw: Iterable[str] | str | None) -> frozenset[str]:
    """Normalize a type collection or full type line into a ``frozenset``.

    When ``raw`` is a ``str``, only the left side of any type-line separator is
    tokenized so subtypes after a dash are not mistaken for card types.
    """
    if raw is None:
        return frozenset()
    if isinstance(raw, str):
        return split_type_line(raw)[0]
    if isinstance(raw, (bytes, bytearray)):
        raise TypeError("normalize_types expects a string or iterable of strings, not bytes")
    return normalize_tokens(raw)


def primary_types(obj: Any) -> frozenset[str]:
    """Extract normalized left-hand type-line tokens (supertypes + card types).

    Accepts a type-line ``str``, a ``Mapping`` (reading ``type_line``), an
    object exposing a ``type_line`` attribute, or ``None``.
    """
    if obj is None:
        return frozenset()
    if isinstance(obj, str):
        return split_type_line(obj)[0]
    if isinstance(obj, Mapping):
        return split_type_line(obj.get("type_line"))[0]
    return split_type_line(getattr(obj, "type_line", None))[0]


def card_types(obj: Any) -> frozenset[str]:
    """Extract normalized card types from a card/object/mapping/type line.

    Precedence for mappings and objects:
    1. Explicit ``card_types`` sequence/set (even when empty).
    2. Explicit ``types`` sequence/set (even when empty).
    3. Syntactic left-hand side of ``type_line``.

    If ``card_types`` or ``types`` is a ``str``, its left-hand type-line tokens
    are parsed instead of iterating characters.
    """
    if obj is None:
        return frozenset()
    if isinstance(obj, str):
        return split_type_line(obj)[0]
    if isinstance(obj, Mapping):
        for key in ("card_types", "types"):
            raw = obj.get(key)
            if isinstance(raw, _EXPLICIT_SEQUENCE_TYPES):
                return normalize_tokens(raw)
            if isinstance(raw, str):
                return split_type_line(raw)[0]
        return split_type_line(obj.get("type_line"))[0]
    for attr in ("card_types", "types"):
        raw = getattr(obj, attr, None)
        if isinstance(raw, _EXPLICIT_SEQUENCE_TYPES):
            return normalize_tokens(raw)
        if isinstance(raw, str):
            return split_type_line(raw)[0]
    return split_type_line(getattr(obj, "type_line", None))[0]


def card_subtypes(obj: Any) -> frozenset[str]:
    """Extract normalized subtypes from a card/object/mapping/type line.

    Explicit ``subtypes`` collections (including empty ones) take precedence
    over parsing ``type_line``.
    """
    if obj is None:
        return frozenset()
    if isinstance(obj, str):
        return split_type_line(obj)[1]
    if isinstance(obj, Mapping):
        raw = obj.get("subtypes")
        if isinstance(raw, _EXPLICIT_SEQUENCE_TYPES):
            return normalize_tokens(raw)
        if isinstance(raw, str):
            return normalize_tokens(raw.split())
        return split_type_line(obj.get("type_line"))[1]
    raw = getattr(obj, "subtypes", None)
    if isinstance(raw, _EXPLICIT_SEQUENCE_TYPES):
        return normalize_tokens(raw)
    if isinstance(raw, str):
        return normalize_tokens(raw.split())
    return split_type_line(getattr(obj, "type_line", None))[1]


def has_subtype(obj: Any, subtype: str) -> bool:
    """Return ``True`` if ``obj`` has the given subtype (case-insensitive)."""
    if not isinstance(subtype, str) or not subtype.strip():
        return False
    return subtype.strip().casefold() in card_subtypes(obj)


def is_creature(obj: Any) -> bool:
    """Return ``True`` if ``obj`` is a creature.

    For mappings, an explicit boolean ``is_creature`` flag takes precedence;
    otherwise exact token membership ``"creature" in card_types(obj)`` is used.
    """
    if isinstance(obj, Mapping):
        flag = obj.get("is_creature")
        if isinstance(flag, bool):
            return flag
    return "creature" in card_types(obj)


def is_land(obj: Any) -> bool:
    """Return ``True`` if ``obj`` is a land.

    For mappings, an explicit boolean ``is_land`` flag takes precedence;
    otherwise exact token membership ``"land" in card_types(obj)`` is used.
    """
    if isinstance(obj, Mapping):
        flag = obj.get("is_land")
        if isinstance(flag, bool):
            return flag
    return "land" in card_types(obj)


def is_instant_or_sorcery(obj: Any) -> bool:
    """Return ``True`` if ``obj`` has the ``instant`` or ``sorcery`` card type."""
    return bool(card_types(obj) & _INSTANT_OR_SORCERY)


def can_pay_mana_spec(host: Any, actor: str, spec: Any) -> bool:
    """Return ``True`` when ``actor``'s current mana pool can pay ``spec.mana_requirements``."""
    player = host.state.players.get(actor)
    if player is None:
        return False
    try:
        pay_mana_from_pool(player.mana_pool, spec.mana_requirements)
    except ValueError:
        return False
    return True


def non_empty_str(
    value: Any,
    field: str = "value",
    *,
    strip: bool = True,
    error_type: type[Exception] = ValueError,
) -> str:
    """Validate that ``value`` is a non-empty ``str`` and return it unchanged.

    Uses ``type(value) is not str`` to reject ``str`` subclasses. When
    ``strip=True`` (default), whitespace-only strings are also rejected.
    """
    if type(value) is not str or not (value.strip() if strip else value):
        raise error_type(f"{field} must be a non-empty string")
    return value


def require_bool(
    value: Any,
    label: str = "value",
    *,
    error_cls: type[Exception] = ValueError,
) -> bool:
    """Validate that ``value`` is an exact ``bool``."""
    if type(value) is not bool:
        raise error_cls(f"{label} must be a bool")
    return value


def require_nonneg_int(
    value: Any,
    label: str = "value",
    *,
    error_cls: type[Exception] = ValueError,
    noun: str = "a non-negative integer",
) -> int:
    """Validate that ``value`` is a non-negative exact ``int`` (rejects ``bool``)."""
    if type(value) is not int or value < 0:
        raise error_cls(f"{label} must be {noun}")
    return value


def state_replay_hash(payload: Any, *, ensure_ascii: bool = False) -> str:
    """Return a deterministic SHA-256 hex digest using canonical JSON.

    By default (``ensure_ascii=False``), delegates to ``stable_json_bytes``.
    Pass ``ensure_ascii=True`` for callers whose replay digests match
    ``json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=True)``.
    """
    if ensure_ascii:
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def apnap_order(seats: Sequence[str], active_seat: str) -> tuple[str, ...]:
    """Return player seats in APNAP turn order starting with ``active_seat``."""
    if not seats:
        raise ValueError("seats must be non-empty")
    if active_seat not in seats:
        raise ValueError(f"active_seat {active_seat!r} is not in seats")
    idx = seats.index(active_seat)
    return tuple(seats[idx:]) + tuple(seats[:idx])


def apnap_order_active(
    active_seats: Sequence[str],
    active_player: str,
    eliminated: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return active non-eliminated seats starting at ``active_player`` in turn order.

    Filters out ``eliminated`` seats, returns ``()`` when no active seats
    remain, and returns the remaining seats in their original order when
    ``active_player`` is absent or eliminated.
    """
    eliminated_set = set(eliminated)
    seats = [seat for seat in active_seats if seat not in eliminated_set]
    if not seats:
        return ()
    if active_player not in seats:
        return tuple(seats)
    return apnap_order(seats, active_player)


def count_wubrg_colors(colors: Iterable[str]) -> int:
    """Count distinct WUBRG colors (0 to 5), ignoring non-string or unknown tokens."""
    return len(
        {
            c.strip().upper()
            for c in colors
            if isinstance(c, str) and c.strip().upper() in WUBRG_SET
        }
    )


def extract_mana_symbols(mana_cost: str | None) -> tuple[str, ...]:
    """Extract stripped, uppercased brace-delimited mana symbols from ``mana_cost``."""
    return tuple(token.strip().upper() for token in MANA_SYMBOL_RE.findall(str(mana_cost or "")))


def mana_value_from_symbols(
    symbols: Iterable[str],
    *,
    variable_symbols: frozenset[str] = VARIABLE_MANA_SYMBOLS,
    hybrid_max: bool = True,
    hybrid_mode: Literal["max", "first_numeric", "skip_phyrexian_and_vars", "one"] | None = None,
) -> int:
    """Compute mana value from bare mana symbols (CR 202.3 / 202.3e / 202.3f).

    When ``hybrid_mode`` is ``None``, it defaults to ``"max"`` if ``hybrid_max``
    is true and ``"one"`` otherwise. Explicit modes preserve legacy caller
    semantics without silently conflating them:

    - ``"max"``: take the maximum numeric component of a hybrid symbol (or ``1``).
    - ``"first_numeric"``: order-dependent first numeric component (or ``1``).
    - ``"skip_phyrexian_and_vars"``: ignore ``X``/``Y``/``Z``/``P`` parts inside
      hybrid symbols and take the maximum of remaining numeric parts or ``1``
      per non-variable colored part (``0`` if none remain).
    - ``"one"``: always count hybrid symbols as ``1``.
    """
    mode = hybrid_mode if hybrid_mode is not None else ("max" if hybrid_max else "one")
    if mode not in ("max", "first_numeric", "skip_phyrexian_and_vars", "one"):
        raise ValueError(f"Unsupported hybrid_mode: {mode!r}")
    total = 0
    for raw in symbols:
        token = raw.strip().upper()
        if not token or token in variable_symbols:
            continue
        if token.isdigit():
            total += int(token)
            continue
        if "/" in token:
            parts = [part.strip() for part in token.split("/") if part.strip()]
            if mode == "max":
                numeric = [int(p) for p in parts if p.isdigit()]
                total += max(numeric) if numeric else 1
                continue
            if mode == "first_numeric":
                first_num = next((int(p) for p in parts if p.isdigit()), None)
                total += first_num if first_num is not None else 1
                continue
            if mode == "skip_phyrexian_and_vars":
                best = 0
                for part in parts:
                    if part.isdigit():
                        best = max(best, int(part))
                    elif part not in ("X", "Y", "Z", "P"):
                        best = max(best, 1)
                total += best
                continue
        total += 1
    return total


def mana_value_from_cost(
    mana_cost: str | None,
    *,
    variable_symbols: frozenset[str] = VARIABLE_MANA_SYMBOLS,
    hybrid_max: bool = True,
    hybrid_mode: Literal["max", "first_numeric", "skip_phyrexian_and_vars", "one"] | None = None,
) -> int:
    """Compute mana value from a braced mana cost string, treating ``variable_symbols`` as 0."""
    if not mana_cost or not mana_cost.strip():
        return 0
    return mana_value_from_symbols(
        extract_mana_symbols(mana_cost),
        variable_symbols=variable_symbols,
        hybrid_max=hybrid_max,
        hybrid_mode=hybrid_mode,
    )


def extract_standard_card_types(type_line: str) -> frozenset[str]:
    """Return only official MTG card types present on ``type_line`` (ignores supertypes/subtypes)."""
    primary, _ = split_type_line(type_line)
    return primary & STANDARD_CARD_TYPES


def is_permanent_type_line(type_line: str) -> bool:
    """Return ``True`` if ``type_line`` includes at least one permanent card type."""
    return bool(primary_types(type_line) & PERMANENT_TYPES)


def is_artifact_or_enchantment_type_line(type_line: str) -> bool:
    """Return ``True`` iff ``type_line`` includes ``artifact`` or ``enchantment``."""
    return bool(primary_types(type_line) & _ARTIFACT_OR_ENCHANTMENT)


def token_characteristics(
    type_line: str,
    power: str,
    toughness: str,
    colors: Iterable[str] = (),
    keywords: Iterable[str] = (),
    **extra: Any,
) -> dict[str, Any]:
    """Build a mutable token ``characteristics`` dict preserving canonical key order."""
    chars: dict[str, Any] = {
        "type_line": type_line,
        "power": power,
        "toughness": toughness,
        "colors": list(colors),
        "keywords": list(keywords),
    }
    if extra:
        chars.update(extra)
    return chars


def token_spec(
    name: str,
    type_line: str,
    power: str,
    toughness: str,
    colors: Iterable[str] = (),
    keywords: Iterable[str] = (),
    *,
    extra_characteristics: Mapping[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Build a mutable token definition dict with exact ``('name', 'characteristics')`` key order."""
    chars = token_characteristics(
        type_line,
        power,
        toughness,
        colors,
        keywords,
        **(extra_characteristics or {}),
    )
    spec: dict[str, Any] = {"name": name, "characteristics": chars}
    if extra:
        spec.update(extra)
    return spec


def require_schema_version(
    value: Any,
    expected: int = 1,
    *,
    label: str = "schema_version",
    error_cls: type[Exception] = ValueError,
    message: str | None = None,
) -> int:
    """Validate that ``value`` is an exact ``int`` (rejecting ``bool``) equal to ``expected``."""
    if type(value) is not int or value != expected:
        raise error_cls(message if message is not None else f"Unsupported {label}: {value!r}")
    return value


def require_closed_mapping(
    value: Any,
    expected_keys: Iterable[str],
    *,
    error_msg: str | None = None,
    error_cls: type[Exception] = ValueError,
) -> Mapping[str, Any]:
    """Validate that ``value`` is a ``Mapping`` whose key set equals ``expected_keys``."""
    expected = frozenset(expected_keys)
    if not isinstance(value, Mapping) or set(value) != expected:
        raise error_cls(
            error_msg if error_msg is not None else f"Expected mapping with keys {sorted(expected)!r}"
        )
    return value
