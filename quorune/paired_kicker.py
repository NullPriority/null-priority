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
_MANA_SYMBOLS = ("GENERIC", "W", "U", "B", "R", "G", "C")
_PRICE = r"(?:\{(?:[1-9][0-9]*|[WUBRGC])\})+"
_PAIRED_KICKER = re.compile(rf"Kicker (?P<first>{_PRICE}) and/or (?P<second>{_PRICE})\.?$", re.I)
_HASH = re.compile(r"[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class PairedManaKickerSpec:
    prices: tuple[str, str]
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version != 1
                or not isinstance(self.prices, tuple) or len(self.prices) != 2
                or any(type(price) is not str or re.fullmatch(_PRICE, price) is None for price in self.prices)):
            raise ValueError("Paired Kicker requires two fixed ordinary mana prices")
        first, second = self.mana_vectors
        if first == second or any(left + right > (1 << 63) - 1 for left, right in zip(first, second, strict=True)):
            raise ValueError("Paired Kicker prices must be individually distinct and representable")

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
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "prices"}
                or not isinstance(value["prices"], (tuple, list))):
            raise ValueError("Paired Kicker is a closed price descriptor")
        return cls(tuple(value["prices"]), value["schema_version"])

    def cast_cost_options(self):
        from _quorune_rules_native import paired_kicker_extra_costs

        costs = paired_kicker_extra_costs(*self.mana_vectors)
        if costs is None:
            raise ValueError("Native paired Kicker costs were rejected")
        return tuple(
            {
                "id": f"paired-kicker:{mask}",
                "kind": "kicker",
                "label": "Kicker " + " and ".join(PairedKickerPaid(self.fingerprint, self.prices, mask).selected_prices),
                "requirements": {symbol: amount for symbol, amount in zip(_MANA_SYMBOLS, amounts, strict=True) if amount},
                "kicker_fingerprint": self.fingerprint,
                PAIRED_KICKER_PAID_FIELD: PairedKickerPaid(self.fingerprint, self.prices, mask).to_dict(),
            }
            for mask, amounts in costs
        )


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
    def selected_prices(self):
        return tuple(price for index, price in enumerate(self.prices) if self.mask & (1 << index))

    def to_dict(self):
        return {"schema_version": self.schema_version, "fingerprint": self.fingerprint,
                "prices": list(self.prices), "mask": self.mask}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "fingerprint", "prices", "mask"}
                or not isinstance(value["prices"], (tuple, list))):
            raise ValueError("Paired Kicker payment requires an exact versioned receipt")
        return cls(value["fingerprint"], tuple(value["prices"]), value["mask"], value["schema_version"])


def paired_kicker_paid_prices(receipt):
    return PairedKickerPaid.from_dict(receipt).selected_prices


def paired_kicker_spec(text):
    match = _PAIRED_KICKER.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    try:
        return PairedManaKickerSpec((match["first"].upper(), match["second"].upper()))
    except ValueError:
        return None


def paired_kicker_descriptor(spec):
    return {"handler_id": PAIRED_KICKER_HANDLER, "schema_version": 1, "event": "cast.cost",
            REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True, "kicker": spec.to_dict()}


def paired_kicker_stack_context(option):
    receipt = option.get(PAIRED_KICKER_PAID_FIELD)
    if receipt is None:
        return {}
    return {PAIRED_KICKER_PAID_FIELD: PairedKickerPaid.from_dict(receipt).to_dict()}
