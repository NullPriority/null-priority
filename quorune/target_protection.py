from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Callable, Mapping
if TYPE_CHECKING:
    from .target_source import TargetingSource
from .qualified_hexproof import (
    HEXPROOF_COLORS,
    color_hexproof_keywords,
    qualified_hexproof_prohibits,
)

from .protection import ProtectionVerdict


class TargetProtectionError(ValueError):
    """The immutable target-protection snapshot is malformed."""


class TargetProtectionVerdict(str, Enum):
    ALLOWED = "allowed"
    SOURCE_PROHIBITION = "source_prohibition"
    PLAYER_PROTECTION = "player_protection"
    CONTROLLER_HEXPROOF_FROM_COLOR = "controller_hexproof_from_color"
    SHROUD = "shroud"
    HEXPROOF = "hexproof"
    PROTECTION = "protection"
    UNRESOLVED_PROTECTION = "unresolved_protection"


def _normalized_terms(
    values: frozenset[str],
    *,
    field_name: str,
    upper: bool,
) -> None:
    if not isinstance(values, frozenset):
        raise TargetProtectionError(f"{field_name} must be a frozenset")
    normalize = str.upper if upper else str.casefold
    if any(
        not isinstance(value, str)
        or not value.strip()
        or value != normalize(value.strip())
        for value in values
    ):
        raise TargetProtectionError(f"{field_name} must be canonical")


@dataclass(frozen=True, slots=True)
class TargetProtectionSnapshot:
    """Closed current facts used only for target-protection legality.

    The snapshot does not discover characteristics or mutate game state.  The
    engine adapter supplies current effective keywords and the existing typed
    protection verdict before this pure owner applies targeting restrictions.
    """

    acting_controller: str
    protected_controller: str
    target_is_player: bool = False
    target_keywords: frozenset[str] = frozenset()
    source_colors: frozenset[str] = frozenset()
    controller_hexproof_colors: frozenset[str] = frozenset()
    player_protection_from_everything: bool = False
    protection_verdict: ProtectionVerdict = ProtectionVerdict.ALLOWED
    source_qualities: TargetingSource | None = None
    # Existing free-for-all callers derive the relation from seat identity.
    # Team-aware callers supply the relation of this exact controller pair.
    acting_is_opponent: bool | None = None

    # Authoritative grants already scoped to this target and current instant.
    hexproof_bypass_controllers: frozenset[str] = frozenset()

    @property
    def opposed(self) -> bool:
        if self.acting_is_opponent is not None:
            return self.acting_is_opponent
        return self.acting_controller != self.protected_controller

    def __post_init__(self) -> None:
        if not isinstance(self.hexproof_bypass_controllers, frozenset) or any(
            type(seat) is not str or not seat or seat != seat.strip()
            for seat in self.hexproof_bypass_controllers
        ):
            raise TargetProtectionError("Hexproof bypass requires explicit controller identities")
        if self.acting_is_opponent is not None and type(self.acting_is_opponent) is not bool:
            raise TargetProtectionError("acting_is_opponent must be boolean when supplied")
        if self.acting_is_opponent and self.acting_controller == self.protected_controller:
            raise TargetProtectionError("A controller cannot be its own opponent")
        if self.source_qualities is not None:
            from .target_source import TargetingSource
            if not isinstance(self.source_qualities,TargetingSource):raise TargetProtectionError('Target source qualities must be typed')
        if (not isinstance(self.acting_controller, str) or not self.acting_controller
                or self.acting_controller != self.acting_controller.strip()):
            raise TargetProtectionError("acting_controller must be nonempty")
        if (
            not isinstance(self.protected_controller, str)
            or not self.protected_controller
            or self.protected_controller != self.protected_controller.strip()
        ):
            raise TargetProtectionError("protected_controller must be nonempty")
        if type(self.target_is_player) is not bool:
            raise TargetProtectionError("target_is_player must be boolean")
        if type(self.player_protection_from_everything) is not bool:
            raise TargetProtectionError(
                "player_protection_from_everything must be boolean"
            )
        _normalized_terms(
            self.target_keywords,
            field_name="target_keywords",
            upper=False,
        )
        _normalized_terms(
            self.source_colors,
            field_name="source_colors",
            upper=True,
        )
        _normalized_terms(
            self.controller_hexproof_colors,
            field_name="controller_hexproof_colors",
            upper=True,
        )
        # Validate even when a bypass or another prohibition short-circuits.
        from .qualified_hexproof import checked_hexproof_variants
        try:
            checked_hexproof_variants(self.target_keywords)
        except ValueError as exc:
            raise TargetProtectionError(str(exc)) from exc
        if not self.controller_hexproof_colors.issubset(HEXPROOF_COLORS.values()):
            raise TargetProtectionError("Controller hexproof requires Magic colors")
        if not isinstance(self.protection_verdict, ProtectionVerdict):
            raise TargetProtectionError(
                "protection_verdict must be a ProtectionVerdict"
            )


@dataclass(frozen=True, slots=True)
class _LegacySourceColors:
    """Unbound sources provide only color facts for the legacy controller grant."""

    colors: frozenset[str]


def target_protection_verdict(
    snapshot: TargetProtectionSnapshot,
) -> TargetProtectionVerdict:
    """Apply current targeting prohibitions without interpreting Oracle text."""

    if not isinstance(snapshot, TargetProtectionSnapshot):
        raise TargetProtectionError(
            "target protection requires a TargetProtectionSnapshot"
        )
    if snapshot.target_is_player and snapshot.player_protection_from_everything:
        return TargetProtectionVerdict.PLAYER_PROTECTION
    opposed = (
        snapshot.opposed
        and snapshot.acting_controller not in snapshot.hexproof_bypass_controllers
    )
    if opposed and snapshot.controller_hexproof_colors:
        variants = color_hexproof_keywords(snapshot.controller_hexproof_colors)
        source = snapshot.source_qualities or _LegacySourceColors(snapshot.source_colors)
        if qualified_hexproof_prohibits(variants, source):
            return TargetProtectionVerdict.CONTROLLER_HEXPROOF_FROM_COLOR
    if "shroud" in snapshot.target_keywords:
        return TargetProtectionVerdict.SHROUD
    if opposed and (
        "hexproof" in snapshot.target_keywords
        or qualified_hexproof_prohibits(snapshot.target_keywords, snapshot.source_qualities)
    ):
        return TargetProtectionVerdict.HEXPROOF
    if snapshot.protection_verdict is ProtectionVerdict.BLOCKED:
        if snapshot.target_is_player:
            return TargetProtectionVerdict.PLAYER_PROTECTION
        return TargetProtectionVerdict.PROTECTION
    if snapshot.protection_verdict is ProtectionVerdict.UNRESOLVED:
        return TargetProtectionVerdict.UNRESOLVED_PROTECTION
    return TargetProtectionVerdict.ALLOWED


def has_targeting_block(card: Any, controller: str) -> bool:
    """Return True if shroud, illegal_target, or opponent-side hexproof blocks targeting."""
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    if ann.get("shroud") is True or ann.get("illegal_target") is True:
        return True
    if ann.get("hexproof") is True:
        card_ctrl = str(getattr(card, "controller", "") or "")
        if card_ctrl and controller and card_ctrl != controller:
            return True
    return False


def is_legal_creature_target(
    host_or_query: Any,
    card: Any,
    *,
    controller: str = "",
    source_ref: str = "",
    is_creature_card_fn: Callable[[Any, Any], bool],
) -> bool:
    """Return True if ``card`` is a targetable battlefield creature."""
    if card is None:
        return False
    ref = str(getattr(card, "ref", "") or "")
    if not ref or (source_ref and ref == source_ref):
        return False
    if str(getattr(card, "zone", "") or "") != "battlefield":
        return False
    if not is_creature_card_fn(host_or_query, card):
        return False
    if has_targeting_block(card, controller):
        return False
    return True


__all__ = [
    "TargetProtectionError",
    "TargetProtectionSnapshot",
    "TargetProtectionVerdict",
    "has_targeting_block",
    "is_legal_creature_target",
    "target_protection_verdict",
]
