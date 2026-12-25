from __future__ import annotations

"""Source-local fixed ordinary mana prices for a single pair of Kicker choices."""

from collections.abc import Mapping
from dataclasses import dataclass
import re

from .card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from .replacement.immutable import immutable_fingerprint
from .util import mana_cost_to_vector

PAIRED_KICKER_CAPABILITY = "casting.kicker.paired_fixed_mana"
PAIRED_KICKER_HANDLER = "casting.kicker.paired-fixed-mana.v1"
PAIRED_KICKER_PAID_FIELD = "paired_kicker_paid"
PAID_PAIRED_KICKER_PRICES = "paid_paired_kicker_prices"
PAID_PAIRED_KICKER_LINKS = "paid_paired_kicker_links"
_MANA_SYMBOLS = ("GENERIC", "W", "U", "B", "R", "G", "C")
_PRICE = r"(?:\{(?:[1-9][0-9]*|[WUBRGC])\})+"
_PAIRED_KICKER = re.compile(rf"Kicker (?P<first>{_PRICE}) and/or (?P<second>{_PRICE})\.?$", re.I)
_HASH = re.compile(r"[0-9a-f]{64}$")


def paired_link_id(fingerprint: str, ordinal: int) -> str:
    if (type(fingerprint) is not str or _HASH.fullmatch(fingerprint) is None
            or type(ordinal) is not int or ordinal not in (1, 2)):
        raise ValueError("A paired Kicker link needs its descriptor and printed position")
    return f"{fingerprint}:{ordinal}"


@dataclass(frozen=True, slots=True)
class PairedManaKickerSpec:
    prices: tuple[str, str]
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version not in (1, 2)
                or not isinstance(self.prices, tuple) or len(self.prices) != 2
                or any(type(price) is not str or re.fullmatch(_PRICE, price) is None for price in self.prices)):
            raise ValueError("Paired Kicker requires two fixed ordinary mana prices")
        first, second = self.mana_vectors
        if self.schema_version == 1 and first == second:
            raise ValueError("Price-only Kicker requires individually distinct prices")
        if any(left + right > (1 << 63) - 1 for left, right in zip(first, second, strict=True)):
            raise ValueError("Paired Kicker prices must be representable")

    def linked_ordinal(self, price: str, *, ordinal: int | None = None) -> int:
        """Resolve legacy unique prices or validate an explicit printed position."""
        if self.schema_version == 1 and ordinal is None and price in self.prices:
            return self.prices.index(price) + 1
        if (self.schema_version == 2 and type(ordinal) is int and ordinal in (1, 2)
                and self.prices[ordinal - 1] == price):
            return ordinal
        raise ValueError("Paired kicker requires one linked printed position")

    @property
    def mana_vectors(self):
        vectors = (mana_cost_to_vector(price)[0] for price in self.prices)
        return tuple(tuple(vector.get(symbol, 0) for symbol in _MANA_SYMBOLS) for vector in vectors)

    @property
    def fingerprint(self) -> str:
        return immutable_fingerprint(self.to_dict())

    def to_dict(self):
        return {"schema_version": self.schema_version, "prices": list(self.prices)}

    @classmethod
    def from_dict(cls, value):
        # This is the v1 semantic handler's admission boundary. Ordinal-aware
        # declarations need explicit compiler and capability review first.
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "prices"}
                or value["schema_version"] != 1
                or not isinstance(value["prices"], (tuple, list))):
            raise ValueError("Paired Kicker is a closed price descriptor")
        return cls(tuple(value["prices"]), value["schema_version"])

    def cast_cost_options(self):
        from .native_rules import native
        paired_kicker_extra_costs = native.paired_kicker_extra_costs

        if self.schema_version == 2:
            try:
                costs = paired_kicker_extra_costs(*self.mana_vectors, ordinal_links=True)
            except TypeError as exc:
                raise ValueError("Ordinal Kicker needs the updated native binding") from exc
            if costs is not None and tuple(mask for mask, _ in costs) != (1, 2, 3):
                raise ValueError("Ordinal Kicker needs all three independent choices")
        else:
            costs = paired_kicker_extra_costs(*self.mana_vectors)
        if costs is None:
            raise ValueError("Native paired Kicker costs were rejected")
        options = []
        for mask, amounts in costs:
            paid = PairedKickerPaid(self.fingerprint, self.prices, mask, self.schema_version)
            label = " and ".join(paid.selected_prices)
            if self.schema_version == 2:
                label = " and ".join(f"{idx}: {paid.prices[idx - 1]}" for idx in paid.selected_ordinals)
            options.append({
                "id": paid.option_id,
                "kind": "kicker",
                "label": "Kicker " + label,
                "requirements": {symbol: amount for symbol, amount in zip(_MANA_SYMBOLS, amounts, strict=True) if amount},
                "kicker_fingerprint": paid.fingerprint,
                PAIRED_KICKER_PAID_FIELD: paid.to_dict(),
            })
        return tuple(options)


@dataclass(frozen=True, slots=True)
class PairedKickerPaid:
    fingerprint: str
    prices: tuple[str, str]
    mask: int
    schema_version: int = 1

    def __post_init__(self):
        spec = PairedManaKickerSpec(self.prices, self.schema_version)
        if (type(self.fingerprint) is not str or _HASH.fullmatch(self.fingerprint) is None
                or self.fingerprint != spec.fingerprint or type(self.mask) is not int or not 1 <= self.mask <= 3):
            raise ValueError("Paired Kicker payment does not match its exact price descriptor")

    @property
    def option_id(self) -> str:
        return f"paired-kicker:{self.mask}"

    @property
    def selected_ordinals(self) -> tuple[int, ...]:
        """One-based printed order, independent of the resulting mana total."""
        return tuple(index for index in (1, 2) if self.mask & (1 << (index - 1)))

    @property
    def selected_prices(self):
        return tuple(self.prices[index - 1] for index in self.selected_ordinals)

    @property
    def selected_links(self) -> tuple[str, ...]:
        return tuple(paired_link_id(self.fingerprint, ordinal) for ordinal in self.selected_ordinals)

    @classmethod
    def optional_from_option(cls, option) -> PairedKickerPaid | None:
        if PAIRED_KICKER_PAID_FIELD in option:
            return cls.from_option(option)
        if cls._selections(option):
            raise ValueError("Paired Kicker declaration lost its selected pieces")
        return None

    @staticmethod
    def _selections(option):
        option_id = option.get("id")
        pieces = option_id.split("+") if type(option_id) is str else ()
        return [piece for piece in pieces if piece.startswith("paired-kicker:")]

    @classmethod
    def from_option(cls, option):
        paid = cls.from_dict(option[PAIRED_KICKER_PAID_FIELD])
        # An explicit alternative can prefix the choice and repeated costs
        # can follow it. Exactly one paired choice must agree with the mask.
        if (cls._selections(option) != [paid.option_id]
                or option.get("kind") != "kicker"
                or option.get("kicker_fingerprint") != paid.fingerprint):
            raise ValueError("Paired Kicker declaration changed its selected pieces")
        return paid

    def to_dict(self):
        return {"schema_version": self.schema_version, "fingerprint": self.fingerprint,
                "prices": list(self.prices), "mask": self.mask}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "fingerprint", "prices", "mask"}
                or not isinstance(value["prices"], (tuple, list))):
            raise ValueError("Paired Kicker payment requires an exact versioned receipt")
        return cls(value["fingerprint"], tuple(value["prices"]), value["mask"], value["schema_version"])


def paired_kicker_spec(text):
    match = _PAIRED_KICKER.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    try:
        return PairedManaKickerSpec((match["first"].upper(), match["second"].upper()))
    except ValueError:
        return None


def paired_kicker_descriptor(spec):
    if spec.schema_version != 1:
        raise ValueError("Ordinal Kicker is outside the price-only handler")
    return {"handler_id": PAIRED_KICKER_HANDLER, "schema_version": 1, "event": "cast.cost",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True, "kicker": spec.to_dict()}


def paired_kicker_stack_context(option):
    receipt = PairedKickerPaid.optional_from_option(option)
    return {PAIRED_KICKER_PAID_FIELD: receipt.to_dict()} if receipt is not None else {}
