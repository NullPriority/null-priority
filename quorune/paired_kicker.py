from __future__ import annotations

"""Source-local fixed ordinary mana prices for a single pair of Kicker choices."""

from collections.abc import Mapping
from dataclasses import dataclass
import re
from typing import Any

from .card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from .replacement.immutable import immutable_fingerprint
from .util import mana_cost_to_vector
from .zone_object_keyword_model import normalized_zone_object_keyword

PAIRED_KICKER_CAPABILITY = "casting.kicker.paired_fixed_mana"
PAIRED_KICKER_HANDLER = "casting.kicker.paired-fixed-mana.v1"
PAIRED_KICKED_ENTRY_HANDLER = "replacement.zone.paired-kicked-entry.v1"
PAIRED_KICKED_ENTRY_TEMPLATE = "paired-kicked-counter-ability-entry-v1"
PAIRED_KICKER_PAID_FIELD = "paired_kicker_paid"
PAID_PAIRED_KICKER_PRICES = "paid_paired_kicker_prices"
PAID_PAIRED_KICKER_LINKS = "paid_paired_kicker_links"
PAIRED_KICKED_ENTRY_KEYWORDS = frozenset(("flying", "first strike", "haste", "trample"))
PAIRED_KICKED_ENTRY_QUOTED_ABILITIES: Mapping[str, str] = {
    "Pay 3 life: Regenerate this creature.": "pay_3_life_regenerate_self",
    "Whenever this creature deals damage, you gain that much life.": "damage_dealt_gain_that_much_life",
}
_QUOTED_ABILITY_IDS = frozenset(PAIRED_KICKED_ENTRY_QUOTED_ABILITIES.values())
_QUOTED_ABILITY_BY_CASEFOLD = {
    text.casefold(): ability_id
    for text, ability_id in PAIRED_KICKED_ENTRY_QUOTED_ABILITIES.items()
}
_NUMBER_WORDS = {
    "a": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
}
_MANA_SYMBOLS = ("GENERIC", "W", "U", "B", "R", "G", "C")
_PRICE = r"(?:\{(?:[1-9][0-9]*|[WUBRGC])\})+"
_PAIRED_KICKER = re.compile(rf"Kicker (?P<first>{_PRICE}) and/or (?P<second>{_PRICE})\.?$", re.I)
_PAIRED_KICKED_ENTRY_LINE = re.compile(
    rf"^If this (?:creature|permanent) was kicked with its (?P<price>{_PRICE}) kicker, "
    r"it enters with (?P<amount>a|one|two|three|four|five|[1-9][0-9]*) "
    r"\+1/\+1 counters? on it"
    r"(?:\.| and with (?P<keyword>flying|first strike|haste|trample)\."
    r'| and with "(?P<quoted>[^"]+)")$',
    re.I,
)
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


@dataclass(frozen=True, slots=True)
class PairedKickedEntrySpec:
    """Closed entry replacement conditioned on one specific paired Kicker price."""

    price: str
    counter_amount: int
    keyword: str | None = None
    granted_ability: str | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported paired kicked-entry schema version")
        if type(self.price) is not str or re.fullmatch(_PRICE, self.price) is None:
            raise ValueError("Paired kicked entry requires one fixed ordinary mana price")
        object.__setattr__(self, "price", self.price.upper())
        if type(self.counter_amount) is not int or self.counter_amount < 1:
            raise ValueError("Paired kicked entry requires positive +1/+1 counters")
        if self.keyword is not None and self.granted_ability is not None:
            raise ValueError("Paired kicked entry grants either a keyword or one quoted ability")
        if self.keyword is not None:
            keyword = normalized_zone_object_keyword(self.keyword)
            if keyword not in PAIRED_KICKED_ENTRY_KEYWORDS:
                raise ValueError("Paired kicked entry keyword is outside the closed family")
            object.__setattr__(self, "keyword", keyword)
        if self.granted_ability is not None:
            if type(self.granted_ability) is not str or self.granted_ability not in _QUOTED_ABILITY_IDS:
                raise ValueError("Paired kicked entry quoted ability is outside the closed family")

    @property
    def fingerprint(self) -> str:
        return immutable_fingerprint(self.to_dict())

    def matches_paid(
        self,
        paid: PairedKickerPaid,
        *,
        expected_fingerprint: str | None = None,
    ) -> bool:
        if not isinstance(paid, PairedKickerPaid):
            raise ValueError("Paired kicked entry matching requires a PairedKickerPaid receipt")
        if expected_fingerprint is not None and paid.fingerprint != expected_fingerprint:
            return False
        return self.price in paid.selected_prices

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "price": self.price,
            "counter_amount": self.counter_amount,
            "keyword": self.keyword,
            "granted_ability": self.granted_ability,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> PairedKickedEntrySpec:
        expected = {"schema_version", "price", "counter_amount", "keyword", "granted_ability"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("Paired kicked entry descriptor has unexpected fields")
        return cls(
            price=value["price"],
            counter_amount=value["counter_amount"],
            keyword=value["keyword"],
            granted_ability=value["granted_ability"],
            schema_version=value["schema_version"],
        )


def compile_paired_kicked_entry(material_line: str) -> PairedKickedEntrySpec | None:
    """Compile one closed paired-kicker counter+keyword/ability entry line."""
    match = _PAIRED_KICKED_ENTRY_LINE.fullmatch(" ".join(material_line.split()))
    if match is None:
        return None
    amount_text = match["amount"].casefold()
    amount = _NUMBER_WORDS.get(amount_text, int(amount_text) if amount_text.isdigit() else 0)
    quoted = match["quoted"]
    granted_ability = None
    if quoted is not None:
        granted_ability = _QUOTED_ABILITY_BY_CASEFOLD.get(quoted.casefold())
        if granted_ability is None:
            return None
    try:
        return PairedKickedEntrySpec(
            price=match["price"].upper(),
            counter_amount=amount,
            keyword=match["keyword"],
            granted_ability=granted_ability,
        )
    except ValueError:
        return None


def paired_kicked_entry_descriptor(spec: PairedKickedEntrySpec) -> dict[str, Any]:
    if not isinstance(spec, PairedKickedEntrySpec):
        raise ValueError("Paired kicked entry descriptor requires a PairedKickedEntrySpec")
    return {
        "handler_id": PAIRED_KICKED_ENTRY_HANDLER,
        "schema_version": 1,
        "event": "zone.change",
        "entry": spec.to_dict(),
    }
