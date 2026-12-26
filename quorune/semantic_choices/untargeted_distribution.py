"""CR 608.2d generic untargeted division/distribution helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from ..replacement.immutable import FrozenMap
from .model import DistributionChoice, SemanticChoiceError


@dataclass(frozen=True, slots=True)
class UntargetedDistributionSpec:
    """CR 608.2d generic untargeted division/distribution specification.

    Each chosen player or object must receive at least ``minimum_each`` (default 1,
    never less than 1 for CR 608.2d divisions/distributions).
    """

    total: int
    legal_recipients: tuple[str, ...]
    exact_total: bool = True
    minimum_each: int = 1
    min_recipients: int = 0
    max_recipients: int | None = None
    allow_empty: bool = False
    recipient_limits: FrozenMap | None = None

    def __post_init__(self) -> None:
        if type(self.total) is not int or self.total < 0:
            raise SemanticChoiceError("Untargeted distribution total must be a nonnegative integer")
        if type(self.exact_total) is not bool:
            raise SemanticChoiceError("Untargeted distribution exact_total must be a boolean")
        if type(self.allow_empty) is not bool:
            raise SemanticChoiceError("Untargeted distribution allow_empty must be a boolean")
        if type(self.minimum_each) is not int or self.minimum_each < 1:
            raise SemanticChoiceError(
                "CR 608.2d untargeted distribution requires minimum_each of at least 1"
            )
        if type(self.min_recipients) is not int or self.min_recipients < 0:
            raise SemanticChoiceError("Untargeted distribution min_recipients must be a nonnegative integer")
        if self.max_recipients is not None and (
            type(self.max_recipients) is not int or self.max_recipients < self.min_recipients
        ):
            raise SemanticChoiceError("Untargeted distribution max_recipients must be >= min_recipients")
        recipients = tuple(self.legal_recipients)
        if (
            any(type(ref) is not str or not ref for ref in recipients)
            or len(set(recipients)) != len(recipients)
        ):
            raise SemanticChoiceError("Untargeted distribution recipients must be distinct nonempty references")
        object.__setattr__(self, "legal_recipients", recipients)
        if self.recipient_limits is not None:
            if not isinstance(self.recipient_limits, Mapping):
                raise SemanticChoiceError("Untargeted distribution recipient_limits must be a mapping")
            legal_set = frozenset(recipients)
            limits: dict[str, int] = {}
            for ref, cap in self.recipient_limits.items():
                if type(ref) is not str or ref not in legal_set:
                    raise SemanticChoiceError(
                        f"Untargeted distribution limit references unknown recipient {ref!r}"
                    )
                if type(cap) is not int or cap < 0:
                    raise SemanticChoiceError(
                        f"Untargeted distribution limit for {ref!r} must be a nonnegative integer"
                    )
                limits[ref] = cap
            object.__setattr__(self, "recipient_limits", FrozenMap(limits))

    def eligible_recipients(self) -> tuple[str, ...]:
        if self.recipient_limits is None:
            return self.legal_recipients
        return tuple(
            ref for ref in self.legal_recipients
            if self.recipient_limits.get(ref, self.total) >= self.minimum_each
        )

    def max_achievable_total(self) -> int:
        eligible = self.eligible_recipients()
        if self.total < self.minimum_each or not eligible:
            return 0
        if self.recipient_limits is None:
            if self.max_recipients is not None and self.max_recipients == 0:
                return 0
            return self.total
        caps = sorted(
            (self.recipient_limits.get(ref, self.total) for ref in eligible),
            reverse=True,
        )
        if self.max_recipients is not None:
            caps = caps[: self.max_recipients]
        return min(self.total, sum(caps))


def build_untargeted_distribution_choice(
    field_name: str,
    *,
    total: int,
    legal_recipients: Sequence[str],
    exact_total: bool = True,
    minimum_each: int = 1,
    recipient_limits: Mapping[str, int] | None = None,
) -> DistributionChoice | None:
    """Build a CR 608.2d ``DistributionChoice`` with minimum-one allocation.

    Returns ``None`` when no eligible recipient can receive ``minimum_each`` or
    when ``total < minimum_each``.
    """
    spec = UntargetedDistributionSpec(
        total=total,
        legal_recipients=tuple(legal_recipients),
        exact_total=exact_total,
        minimum_each=minimum_each,
        recipient_limits=FrozenMap(recipient_limits) if recipient_limits is not None else None,
    )
    eligible = spec.eligible_recipients()
    if spec.total < spec.minimum_each or not eligible:
        return None
    uniform_max: int | None = None
    if spec.recipient_limits is not None:
        caps = {spec.recipient_limits.get(ref, spec.total) for ref in eligible}
        if len(caps) == 1:
            uniform_max = next(iter(caps))
    achievable = spec.max_achievable_total()
    if achievable < spec.minimum_each:
        return None
    return DistributionChoice(
        field_name=field_name,
        legal_refs=tuple(sorted(eligible)),
        exact_total=achievable if spec.exact_total else None,
        maximum_total=None if spec.exact_total else achievable,
        minimum_each=spec.minimum_each,
        maximum_each=uniform_max,
    )


def validate_untargeted_distribution(
    allocation: Mapping[str, Any],
    *,
    total: int,
    legal_recipients: Sequence[str],
    exact_total: bool = True,
    minimum_each: int = 1,
    min_recipients: int = 0,
    max_recipients: int | None = None,
    allow_empty: bool = False,
    recipient_limits: Mapping[str, int] | None = None,
) -> dict[str, int]:
    """Validate a CR 608.2d untargeted division or distribution allocation.

    Enforces:
    - every chosen recipient is a legal, live recipient in ``legal_recipients``;
    - every chosen recipient receives an integer amount of at least ``minimum_each``
      (default 1, rejecting 0, booleans, floats, and negative values);
    - per-recipient caps in ``recipient_limits`` are honored when supplied;
    - the total equals ``max_achievable_total()`` when ``exact_total=True``
      (or is at most ``total`` when ``exact_total=False``);
    - returns a deterministic sorted-key ``dict[str, int]``.
    """
    spec = UntargetedDistributionSpec(
        total=total,
        legal_recipients=tuple(legal_recipients),
        exact_total=exact_total,
        minimum_each=minimum_each,
        min_recipients=min_recipients,
        max_recipients=max_recipients,
        allow_empty=allow_empty,
        recipient_limits=FrozenMap(recipient_limits) if recipient_limits is not None else None,
    )
    if not isinstance(allocation, Mapping):
        raise SemanticChoiceError("Untargeted distribution allocation must be a mapping")
    eligible = spec.eligible_recipients()
    eligible_set = frozenset(eligible)
    achievable = spec.max_achievable_total()
    if achievable < spec.minimum_each:
        if allocation:
            raise SemanticChoiceError(
                "No legal recipient can receive the minimum allocation for this distribution"
            )
        return {}
    if not allocation:
        if spec.allow_empty or (not spec.exact_total and spec.min_recipients == 0):
            return {}
        raise SemanticChoiceError(
            "Untargeted distribution must allocate at least one recipient with minimum-one share"
        )
    normalized: dict[str, int] = {}
    for ref, amount in allocation.items():
        if type(ref) is not str or ref not in eligible_set:
            raise SemanticChoiceError(
                f"Untargeted distribution recipient {ref!r} is not legal or eligible"
            )
        if type(amount) is not int or amount < spec.minimum_each:
            raise SemanticChoiceError(
                f"CR 608.2d requires each chosen recipient to receive at least {spec.minimum_each}; got {amount!r} for {ref!r}"
            )
        if spec.recipient_limits is not None and ref in spec.recipient_limits:
            cap = spec.recipient_limits[ref]
            if amount > cap:
                raise SemanticChoiceError(
                    f"Allocation {amount} exceeds limit {cap} for recipient {ref!r}"
                )
        normalized[ref] = amount
    effective_min_recipients = min(spec.min_recipients, len(eligible), spec.total // spec.minimum_each)
    if len(normalized) < effective_min_recipients:
        raise SemanticChoiceError(
            f"Untargeted distribution requires at least {effective_min_recipients} recipient(s)"
        )
    if spec.max_recipients is not None and len(normalized) > spec.max_recipients:
        raise SemanticChoiceError(
            f"Untargeted distribution allows at most {spec.max_recipients} recipient(s)"
        )
    allocated = sum(normalized.values())
    if spec.exact_total:
        if allocated != achievable:
            raise SemanticChoiceError(
                f"Untargeted distribution must allocate exactly {achievable}; got {allocated}"
            )
    elif allocated > achievable:
        raise SemanticChoiceError(
            f"Untargeted distribution may allocate at most {achievable}; got {allocated}"
        )
    return {ref: normalized[ref] for ref in sorted(normalized)}
