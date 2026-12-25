"""Shared rule helpers for the P2 ``p2-charge-ctr`` family.

Covers:
- Crucible of the Spirit Dragon
- Elementalist's Palette
- Elena, Turk Recruit
- Mage-Ring Network
- Ashad, the Lone Cyberman
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ..errors import GameRuleError
from .p2_common import require_nonneg_int

MANA_ORDER = "WUBRGC"
COLORS = "WUBRG"

RESTRICTION_UNRESTRICTED = ""
RESTRICTION_DRAGON_SPELL_OR_ABILITY = (
    "mana-restriction-v1|ability.subtypes_any=dragon|spell.subtypes_any=dragon"
)
RESTRICTION_X_COST_ONLY = "x_cost_only"

FAMILY_ID = "p2-charge-ctr"


@dataclass(frozen=True, slots=True)
class ChargeStorageCardSpec:
    name: str
    oracle_id: str
    mana_cost: str
    type_line: str
    role: str
    counter_kind: str
    power: int | None = None
    toughness: int | None = None
    produced_mana: tuple[str, ...] = ()
    restriction: str = RESTRICTION_UNRESTRICTED


P2_CHARGE_STORAGE_CARDS: dict[str, ChargeStorageCardSpec] = {
    "Crucible of the Spirit Dragon": ChargeStorageCardSpec(
        name="Crucible of the Spirit Dragon",
        oracle_id="ecfbebc9-7fc7-474e-8c59-8ede800e082e",
        mana_cost="",
        type_line="Land",
        role="storage_land_5color_dragon",
        counter_kind="storage",
        produced_mana=("B", "C", "G", "R", "U", "W"),
        restriction=RESTRICTION_DRAGON_SPELL_OR_ABILITY,
    ),
    "Elementalist's Palette": ChargeStorageCardSpec(
        name="Elementalist's Palette",
        oracle_id="6d588e25-7b4d-43c0-b45b-1b0ffb277a78",
        mana_cost="{3}",
        type_line="Artifact",
        role="charge_mana_rock_x_only",
        counter_kind="charge",
        produced_mana=("B", "C", "G", "R", "U", "W"),
        restriction=RESTRICTION_X_COST_ONLY,
    ),
    "Elena, Turk Recruit": ChargeStorageCardSpec(
        name="Elena, Turk Recruit",
        oracle_id="f5b6835b-7ebe-4855-8b3e-bffb74fd50ee",
        mana_cost="{2}{W}",
        type_line="Legendary Creature — Human Assassin",
        role="historic_etb_and_counter_trigger",
        counter_kind="+1/+1",
        power=1,
        toughness=4,
    ),
    "Mage-Ring Network": ChargeStorageCardSpec(
        name="Mage-Ring Network",
        oracle_id="136596a0-b179-40be-b42d-c0b992621c95",
        mana_cost="",
        type_line="Land",
        role="storage_land_colorless",
        counter_kind="storage",
        produced_mana=("C",),
        restriction=RESTRICTION_UNRESTRICTED,
    ),
    "Ashad, the Lone Cyberman": ChargeStorageCardSpec(
        name="Ashad, the Lone Cyberman",
        oracle_id="f3902dfd-6d09-425f-8446-a68cae2eea50",
        mana_cost="{1}{U}{B}{R}",
        type_line="Legendary Artifact Creature — Cyberman",
        role="casualty_grant_and_sacrifice_counter_trigger",
        counter_kind="+1/+1",
        power=3,
        toughness=3,
    ),
}


@dataclass(frozen=True, slots=True)
class StorageManaOutput:
    remaining_counters: int
    mana_pool: dict[str, int]
    restriction: str
    tapped: bool = True


def _require_nonneg_int(value: object, label: str) -> int:
    return require_nonneg_int(value, label, error_cls=GameRuleError, noun="a nonnegative integer")


def _empty_pool() -> dict[str, int]:
    return {symbol: 0 for symbol in MANA_ORDER}


def _lower_tokens(values: Iterable[str]) -> frozenset[str]:
    return frozenset(str(item).strip().lower() for item in values if str(item).strip())


def validate_color_split(allowed: str, x: int, output: Mapping[str, int]) -> dict[str, int]:
    """Validate a deterministic mana split against ``allowed`` symbols and total ``x``."""
    _require_nonneg_int(x, "Storage mana amount X")
    if not isinstance(allowed, str) or not allowed or set(allowed) - set(MANA_ORDER):
        raise GameRuleError("Allowed mana symbols must be a nonempty subset of WUBRGC")
    if not isinstance(output, Mapping):
        raise GameRuleError("Storage mana output must be a mapping")
    if set(output) - set(MANA_ORDER):
        raise GameRuleError("Storage mana output contains unknown mana symbol")
    pool = _empty_pool()
    total = 0
    for symbol, raw in output.items():
        amount = _require_nonneg_int(raw, f"Mana amount for {symbol}")
        if amount and symbol not in allowed:
            raise GameRuleError(f"Mana symbol {symbol} is not allowed for {allowed}")
        pool[symbol] = amount
        total += amount
    if total != x:
        raise GameRuleError(f"Storage mana split totals {total}, expected {x}")
    return pool


def charge_storage_land_step(
    current_counters: int,
    *,
    mana_available: int,
    tapped: bool,
) -> int:
    """Resolve ``{1}, {T}: Put a storage counter on this land.``."""
    _require_nonneg_int(current_counters, "Current storage counters")
    _require_nonneg_int(mana_available, "Available generic mana")
    if tapped:
        raise GameRuleError("Cannot activate tap ability on a tapped storage land")
    if mana_available < 1:
        raise GameRuleError("Charging a storage land requires {1}")
    return current_counters + 1


def remove_storage_counters_mana(
    current_counters: int,
    requested: int,
    *,
    tapped: bool,
    allowed: str = "C",
    allocation: Mapping[str, int] | None = None,
    restriction: str = RESTRICTION_UNRESTRICTED,
) -> StorageManaOutput:
    """Resolve ``{T}, Remove X/any number of storage counters from this land: Add ...``."""
    _require_nonneg_int(current_counters, "Current storage counters")
    _require_nonneg_int(requested, "Requested storage counters")
    if tapped:
        raise GameRuleError("Cannot activate tap ability on a tapped storage land")
    if requested > current_counters:
        raise GameRuleError("Insufficient storage counters on source")
    if allocation is None:
        if len(allowed) != 1:
            raise GameRuleError("Explicit color allocation is required for multicolored storage output")
        pool = validate_color_split(allowed, requested, {allowed: requested})
    else:
        pool = validate_color_split(allowed, requested, allocation)
    return StorageManaOutput(
        remaining_counters=current_counters - requested,
        mana_pool=pool,
        restriction=restriction,
        tapped=True,
    )


def elementalists_palette_trigger_counters(
    current_counters: int,
    *,
    has_x_in_mana_cost: bool,
    controller_is_caster: bool,
) -> int:
    """Put two charge counters on Elementalist's Palette when you cast an {X} spell."""
    _require_nonneg_int(current_counters, "Current charge counters")
    if controller_is_caster and has_x_in_mana_cost:
        return current_counters + 2
    return current_counters


def elementalists_palette_mana_output(
    current_counters: int,
    *,
    mode: str,
    color: str | None = None,
    tapped: bool = False,
) -> StorageManaOutput:
    """Resolve either mana ability of Elementalist's Palette."""
    _require_nonneg_int(current_counters, "Current charge counters")
    if tapped:
        raise GameRuleError("Cannot activate tap ability on a tapped artifact")
    if mode == "any_color":
        if color not in COLORS or len(color) != 1:
            raise GameRuleError("Choose exactly one color from WUBRG")
        pool = _empty_pool()
        pool[color] = 1
        return StorageManaOutput(
            remaining_counters=current_counters,
            mana_pool=pool,
            restriction=RESTRICTION_UNRESTRICTED,
            tapped=True,
        )
    if mode == "charge_colorless":
        pool = _empty_pool()
        pool["C"] = current_counters
        return StorageManaOutput(
            remaining_counters=current_counters,
            mana_pool=pool,
            restriction=RESTRICTION_X_COST_ONLY,
            tapped=True,
        )
    raise GameRuleError(f"Unknown Elementalist's Palette mana mode: {mode!r}")


def mana_spend_allowed(
    restriction: str,
    *,
    is_spell: bool = False,
    is_ability: bool = False,
    subtypes: Iterable[str] = (),
    has_x_in_cost: bool = False,
    is_on_battlefield: bool = True,
) -> bool:
    """Evaluate storage/charge mana spending restrictions."""
    if not restriction:
        return True
    if restriction == RESTRICTION_DRAGON_SPELL_OR_ABILITY:
        if is_spell == is_ability:
            return False
        if is_ability and not is_on_battlefield:
            return False
        return "dragon" in _lower_tokens(subtypes)
    if restriction == RESTRICTION_X_COST_ONLY:
        if not (is_spell or is_ability):
            return False
        return bool(has_x_in_cost)
    return False


def is_historic(
    *,
    supertypes: Iterable[str] = (),
    types: Iterable[str] = (),
    subtypes: Iterable[str] = (),
) -> bool:
    """Return True if an object is historic (CR 700.6: artifact, legendary, or Saga)."""
    return (
        "legendary" in _lower_tokens(supertypes)
        or "artifact" in _lower_tokens(types)
        or "saga" in _lower_tokens(subtypes)
    )


def elena_etb_target_valid(
    *,
    owner_is_controller: bool,
    in_graveyard: bool,
    supertypes: Iterable[str] = (),
    types: Iterable[str] = (),
    subtypes: Iterable[str] = (),
) -> bool:
    """Validate Elena's ETB target: non-Assassin historic card in your graveyard."""
    if not (owner_is_controller and in_graveyard):
        return False
    if "assassin" in _lower_tokens(subtypes):
        return False
    return is_historic(supertypes=supertypes, types=types, subtypes=subtypes)


def elena_cast_counter_gain(
    *,
    controller_is_caster: bool,
    supertypes: Iterable[str] = (),
    types: Iterable[str] = (),
    subtypes: Iterable[str] = (),
) -> int:
    """Return +1/+1 counters placed on Elena when a spell is cast."""
    if (
        controller_is_caster
        and "land" not in _lower_tokens(types)
        and is_historic(supertypes=supertypes, types=types, subtypes=subtypes)
    ):
        return 1
    return 0


def ashad_gains_casualty_2(
    *,
    controller_is_caster: bool,
    is_artifact_spell: bool,
    is_legendary: bool,
    nonlegendary_artifact_spells_cast_this_turn_before: int,
) -> bool:
    """Return True if Ashad grants casualty 2 to this spell."""
    _require_nonneg_int(
        nonlegendary_artifact_spells_cast_this_turn_before,
        "Prior nonlegendary artifact spells cast this turn",
    )
    return (
        bool(controller_is_caster)
        and bool(is_artifact_spell)
        and not bool(is_legendary)
        and nonlegendary_artifact_spells_cast_this_turn_before == 0
    )


def ashad_casualty_sacrifice_valid(
    *,
    controller_is_sacrificer: bool,
    is_creature: bool,
    power: int | None,
) -> bool:
    """Validate a creature sacrifice paying casualty 2."""
    return (
        bool(controller_is_sacrificer)
        and bool(is_creature)
        and type(power) is int
        and power >= 2
    )


def ashad_sacrifice_counter_gain(
    *,
    controller_is_sacrificer: bool,
    is_creature: bool,
    is_ashad_itself: bool,
) -> int:
    """Return +1/+1 counters placed on Ashad when a permanent is sacrificed."""
    if controller_is_sacrificer and is_creature and not is_ashad_itself:
        return 1
    return 0
