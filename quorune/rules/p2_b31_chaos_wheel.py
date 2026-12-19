"""Shared-mechanic rules helpers for the ``p2-b31-chaos-wheel`` card batch.

Covers:
- Boompile ({4} Artifact — coin flip nonland permanent sweep)
- Dance with Calamity ({7}{R} Sorcery — shuffle, push-your-luck exile <= 13 MV, free cast batch)
- Extract Brain ({X}{U}{B} Sorcery — opponent chooses X from hand, private look, cast up to 1 free)
- Fight Rigging ({2}{G} Enchantment — Hideaway 5, combat +1/+1 counter, power >= 7 free play)
- Furious Rise ({2}{R} Enchantment — end-step intervening-if power >= 4 impulse exile)
- Gogo, Mysterious Mime ({3}{R} Legendary Creature — Wizard, combat copy w/ name exception, +2/+0, haste, forced attack)

Reuses existing repository owners without modifying locked engine/compiler/registry files.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
import hashlib
import random
from typing import Any

from ..affected_permanents import AffectedPermanentSetSpec
from ..haste import HASTE_KEYWORD
from ..hideaway_model import (
    HIDEAWAY_DESTINATION,
    HIDEAWAY_NONLAND_CAPABILITY,
    HIDEAWAY_NUMBERED_CAPABILITY,
    HIDEAWAY_PAIR,
    HIDEAWAY_PLAY_CAPABILITY,
    HideawaySelection,
)
from ..object_predicate import ObjectQuerySpec
from ..temporary_attack_requirement_model import (
    TEMPORARY_ATTACK_REQUIREMENT_CAPABILITY,
    TemporaryAttackRequirementSpec,
)
from ..token_copy_recipes import TokenCopyExceptionSpec
from ..util import stable_json_bytes
from .exile_piles import ExilePileKey, ExileProvenanceKind
from .random_selection import (
    CoinOccurrence,
    RandomMethodAgreement,
    flip_fixed_coin,
    resolve_coin,
)
from .temporary_self_copy import (
    TEMPORARY_SELF_COPY_CAPABILITY,
    TEMPORARY_SELF_COPY_OPERATION,
)

FAMILY_ID = "p2-b31-chaos-wheel"

FAMILY_CARDS = (
    "Boompile",
    "Dance with Calamity",
    "Extract Brain",
    "Fight Rigging",
    "Furious Rise",
    "Gogo, Mysterious Mime",
)

DANCE_MAX_TOTAL_MANA_VALUE = 13
FIGHT_RIGGING_REQUIRED_POWER = 7
FURIOUS_RISE_REQUIRED_POWER = 4
GOGO_NAME = "Gogo, Mysterious Mime"
GOGO_POWER_BONUS = 2
GOGO_TOUGHNESS_BONUS = 0

FIGHT_RIGGING_HIDEAWAY_SELECTION = HideawaySelection(look_count=5, nonland=True)
GOGO_COPY_EXCEPTION = TokenCopyExceptionSpec(schema_version=3, name=GOGO_NAME)
GOGO_ATTACK_REQUIREMENT_SPEC = TemporaryAttackRequirementSpec()

REUSED_OWNERS: dict[str, tuple[str, ...]] = {
    "Boompile": (
        "quorune.rules.random_selection.resolve_coin",
        "quorune.rules.random_selection.flip_fixed_coin",
        "quorune.affected_permanents.AffectedPermanentSetSpec",
        "quorune.object_predicate.ObjectQuerySpec",
    ),
    "Dance with Calamity": (
        "quorune.rules.exile_piles.ExilePileKey",
        "quorune.rules.exile_piles.ExileProvenanceKind",
        "quorune.util.stable_json_bytes",
    ),
    "Extract Brain": (
        "quorune.util.stable_json_bytes",
    ),
    "Fight Rigging": (
        "quorune.hideaway_model.HideawaySelection",
        "quorune.hideaway_model.HIDEAWAY_PAIR",
        "quorune.hideaway_model.HIDEAWAY_DESTINATION",
        "quorune.hideaway_model.HIDEAWAY_PLAY_CAPABILITY",
    ),
    "Furious Rise": (
        "quorune.util.stable_json_bytes",
    ),
    "Gogo, Mysterious Mime": (
        "quorune.token_copy_recipes.TokenCopyExceptionSpec",
        "quorune.rules.temporary_self_copy.TEMPORARY_SELF_COPY_OPERATION",
        "quorune.rules.temporary_self_copy.TEMPORARY_SELF_COPY_CAPABILITY",
        "quorune.temporary_attack_requirement_model.TemporaryAttackRequirementSpec",
        "quorune.temporary_attack_requirement_model.TEMPORARY_ATTACK_REQUIREMENT_CAPABILITY",
        "quorune.haste.HASTE_KEYWORD",
    ),
}

__all__ = [
    "FAMILY_ID",
    "FAMILY_CARDS",
    "REUSED_OWNERS",
    "DANCE_MAX_TOTAL_MANA_VALUE",
    "FIGHT_RIGGING_REQUIRED_POWER",
    "FURIOUS_RISE_REQUIRED_POWER",
    "GOGO_NAME",
    "GOGO_POWER_BONUS",
    "GOGO_TOUGHNESS_BONUS",
    "FIGHT_RIGGING_HIDEAWAY_SELECTION",
    "GOGO_COPY_EXCEPTION",
    "GOGO_ATTACK_REQUIREMENT_SPEC",
    "state_replay_hash",
    "boompile_nonland_destroy_effect",
    "can_activate_boompile",
    "BoompileResolution",
    "resolve_boompile",
    "dance_with_calamity_pile_key",
    "DanceWithCalamityResult",
    "DanceCastBatchResult",
    "resolve_dance_with_calamity",
    "cast_from_dance_pool",
    "is_legal_extract_brain_target",
    "ExtractBrainResult",
    "resolve_extract_brain",
    "extract_brain_view",
    "fight_rigging_hideaway_effect",
    "FightRiggingHideawayState",
    "FightRiggingCombatResult",
    "resolve_fight_rigging_hideaway_etb",
    "grant_fight_rigging_controller_view",
    "fight_rigging_exiled_view",
    "resolve_fight_rigging_combat_trigger",
    "should_trigger_furious_rise",
    "FuriousRiseState",
    "resolve_furious_rise_trigger",
    "can_play_furious_rise_card",
    "play_furious_rise_card",
    "gogo_copy_effect_descriptor",
    "is_legal_gogo_target",
    "GogoCombatResult",
    "resolve_gogo_combat_trigger",
    "cleanup_gogo_eot",
]


# ---------------------------------------------------------------------------
# Shared utilities
# ---------------------------------------------------------------------------


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _normalized_types(obj: Mapping[str, Any]) -> frozenset[str]:
    raw_types = obj.get("types", ())
    out: set[str] = {str(t).strip().casefold() for t in raw_types if str(t).strip()}
    type_line = obj.get("type_line")
    if isinstance(type_line, str) and type_line.strip():
        left = type_line.split("—", 1)[0].split("-", 1)[0]
        for token in left.split():
            out.add(token.strip().casefold())
    if obj.get("is_land", False):
        out.add("land")
    if obj.get("is_creature", False):
        out.add("creature")
    if obj.get("is_legendary", False):
        out.add("legendary")
    return frozenset(out)


def _is_land(obj: Mapping[str, Any]) -> bool:
    return "land" in _normalized_types(obj)


def _is_creature(obj: Mapping[str, Any]) -> bool:
    return "creature" in _normalized_types(obj)


def _is_legendary(obj: Mapping[str, Any]) -> bool:
    return "legendary" in _normalized_types(obj)


def _require_non_neg_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{label} must be a non-negative integer")
    return value


def _require_non_empty_str(value: Any, label: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _card_mana_value(card: Mapping[str, Any]) -> int:
    if _is_land(card):
        return 0
    mv = card.get("mana_value", 0)
    return _require_non_neg_int(mv, f"mana_value for {card.get('id', '?')}")


def _effective_power(creature: Mapping[str, Any]) -> int:
    base = creature.get("power", 0)
    if isinstance(base, bool) or not isinstance(base, int):
        raise ValueError(f"power for {creature.get('id', '?')} must be an int")
    counters = creature.get("counters", {})
    plus_one = 0
    minus_one = 0
    if isinstance(counters, Mapping):
        plus_one = int(counters.get("+1/+1", 0))
        minus_one = int(counters.get("-1/-1", 0))
    bonus = int(creature.get("power_bonus", 0))
    return base + plus_one - minus_one + bonus


def _card_has_x_cost(card: Mapping[str, Any]) -> bool:
    mana_cost = str(card.get("mana_cost", ""))
    return "{X}" in mana_cost.upper() or bool(card.get("has_x_cost", False))


# ---------------------------------------------------------------------------
# 1. Boompile ({4} Artifact)
# ---------------------------------------------------------------------------


def boompile_nonland_destroy_effect(source_ref: str = "$source") -> dict[str, Any]:
    """Build the canonical ``destroy_all`` descriptor for nonland permanents."""
    query = ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",))
    return {
        "op": "destroy_all",
        "source": source_ref,
        "set": AffectedPermanentSetSpec(query).to_dict(),
    }


def can_activate_boompile(
    *,
    is_tapped: bool,
    is_on_battlefield: bool = True,
    controller_matches: bool = True,
) -> tuple[bool, str | None]:
    """Check whether Boompile's ``{T}`` ability may be activated."""
    if not is_on_battlefield:
        return False, "not_on_battlefield"
    if not controller_matches:
        return False, "not_controller"
    if is_tapped:
        return False, "already_tapped"
    return True, None


@dataclass(frozen=True, slots=True)
class BoompileResolution:
    """Immutable result of resolving Boompile's coin-flip ability."""

    source_id: str
    controller_seat: str
    coin_outcome: CoinOccurrence
    won: bool
    destroyed_ids: tuple[str, ...]
    survived_nonland_ids: tuple[str, ...]
    spared_land_ids: tuple[str, ...]
    regenerated_ids: tuple[str, ...]
    source_destroyed: bool
    effect_descriptor: dict[str, Any]
    replay_hash: str
    no_priority_window_between_flip_and_destroy: bool = True


def resolve_boompile(
    source_id: str,
    controller_seat: str,
    participants: Sequence[str],
    permanents: Sequence[Mapping[str, Any]],
    *,
    seed: Any,
    instruction_key: str,
    call: str | None = "heads",
    forced_face: str | None = None,
    forced_winner: str | None = None,
    agreement: RandomMethodAgreement | None = None,
    sampler: Callable[..., bool] = flip_fixed_coin,
) -> BoompileResolution:
    """Resolve Boompile: flip a coin; if won, destroy all nonland permanents simultaneously.

    Per rulings (2016-11-08):
    - If you win the flip, Boompile itself is destroyed along with all other
      nonland permanents (unless indestructible, regenerated, or already gone).
    - No player may take actions between seeing the flip result and destruction.
    """
    _require_non_empty_str(source_id, "source_id")
    _require_non_empty_str(controller_seat, "controller_seat")
    seat_tuple = tuple(participants)
    coin = resolve_coin(
        seed=seed,
        instruction_key=instruction_key,
        seat=controller_seat,
        participants=seat_tuple,
        call=call,
        caller=controller_seat if call is not None else None,
        forced_face=forced_face,
        forced_winner=forced_winner,
        agreement=agreement,
        sampler=sampler,
    )
    won = coin.flipper_won is True
    destroyed: list[str] = []
    survived_nonland: list[str] = []
    spared_lands: list[str] = []
    regenerated: list[str] = []

    if won:
        for perm in permanents:
            pid = _require_non_empty_str(perm.get("id"), "permanent.id")
            if str(perm.get("zone", "battlefield")).strip().casefold() != "battlefield":
                continue
            if _is_land(perm):
                spared_lands.append(pid)
                continue
            if perm.get("indestructible", False):
                survived_nonland.append(pid)
                continue
            if perm.get("regeneration_shield", False):
                regenerated.append(pid)
                survived_nonland.append(pid)
                continue
            destroyed.append(pid)

    descriptor = boompile_nonland_destroy_effect(source_id)
    digest = state_replay_hash({
        "card": "Boompile",
        "source_id": source_id,
        "controller": controller_seat,
        "face": coin.face,
        "winner": coin.winner,
        "won": won,
        "destroyed": destroyed,
        "regenerated": regenerated,
        "spared_lands": spared_lands,
    })
    return BoompileResolution(
        source_id=source_id,
        controller_seat=controller_seat,
        coin_outcome=coin,
        won=won,
        destroyed_ids=tuple(destroyed),
        survived_nonland_ids=tuple(survived_nonland),
        spared_land_ids=tuple(spared_lands),
        regenerated_ids=tuple(regenerated),
        source_destroyed=source_id in destroyed,
        effect_descriptor=descriptor,
        replay_hash=digest,
    )


# ---------------------------------------------------------------------------
# 2. Dance with Calamity ({7}{R} Sorcery)
# ---------------------------------------------------------------------------


def dance_with_calamity_pile_key(
    source_object_id: str,
    source_logical_object_id: str,
    owner: str,
    instruction_id: str = "dance-with-calamity-exile",
) -> ExilePileKey:
    """Create a canonical ``ExilePileKey`` for Dance with Calamity's exile pool."""
    return ExilePileKey(
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
        pile_id="dance-with-calamity",
        provenance_kind=ExileProvenanceKind.QUALITY_CAST_POOL,
        owner=owner,
        instruction_id=instruction_id,
    )


@dataclass(frozen=True, slots=True)
class DanceWithCalamityResult:
    """Result of the shuffle and push-your-luck exile phase of Dance with Calamity."""

    source_ref: str
    controller_seat: str
    exiled_cards: tuple[dict[str, Any], ...]
    remaining_library: tuple[dict[str, Any], ...]
    total_mana_value: int
    may_cast_spells: bool
    castable_card_ids: frozenset[str]
    is_shuffle_event: bool = True
    replay_hash: str = ""


@dataclass(frozen=True, slots=True)
class DanceCastBatchResult:
    """Outcome of casting chosen spells from a Dance with Calamity exile pool."""

    ok: bool
    error: str | None
    cast_order: tuple[str, ...]
    spells_on_stack: tuple[str, ...]
    remaining_exile_ids: tuple[str, ...]
    x_values_used: dict[str, int]
    ignores_card_type_timing: bool = True
    permanent_spells_resolved_yet: bool = False
    remaining_cards_castable_later: bool = False


def resolve_dance_with_calamity(
    source_ref: str,
    controller_seat: str,
    library: Sequence[Mapping[str, Any]],
    should_exile_next: Callable[[tuple[Mapping[str, Any], ...], int], bool],
    *,
    rng: random.Random | None = None,
    seed: int = 0,
) -> DanceWithCalamityResult:
    """Shuffle library, then exile top card as many times as chosen.

    Per rulings (2023-04-14):
    - Player sees each exiled card before deciding whether to continue or stop.
    - If total mana value <= 13, player may cast any number of spells from
      among those exiled cards without paying their mana costs.
    - If total mana value > 13, all exiled cards stay in exile and none may be cast.
    """
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(controller_seat, "controller_seat")
    shuffler = rng if rng is not None else random.Random(seed)
    lib = [dict(c) for c in library]
    shuffler.shuffle(lib)

    exiled: list[dict[str, Any]] = []
    total_mv = 0

    while lib:
        if not should_exile_next(tuple(exiled), total_mv):
            break
        card = lib.pop(0)
        exiled.append(card)
        total_mv += _card_mana_value(card)

    may_cast = total_mv <= DANCE_MAX_TOTAL_MANA_VALUE
    castable = (
        frozenset(str(c["id"]) for c in exiled if not _is_land(c))
        if may_cast
        else frozenset()
    )
    digest = state_replay_hash({
        "card": "Dance with Calamity",
        "source_ref": source_ref,
        "controller": controller_seat,
        "exiled_ids": [str(c["id"]) for c in exiled],
        "total_mana_value": total_mv,
        "may_cast": may_cast,
    })
    return DanceWithCalamityResult(
        source_ref=source_ref,
        controller_seat=controller_seat,
        exiled_cards=tuple(exiled),
        remaining_library=tuple(lib),
        total_mana_value=total_mv,
        may_cast_spells=may_cast,
        castable_card_ids=castable,
        is_shuffle_event=True,
        replay_hash=digest,
    )


def cast_from_dance_pool(
    result: DanceWithCalamityResult,
    cast_order: Sequence[str],
    *,
    alternative_cost_cards: Iterable[str] = (),
    x_choices: Mapping[str, int] | None = None,
    mandatory_additional_costs: Mapping[str, str] | None = None,
    additional_costs_paid: Iterable[str] = (),
    targets_by_card: Mapping[str, Iterable[str]] | None = None,
) -> DanceCastBatchResult:
    """Validate and execute free casts during Dance with Calamity resolution.

    Enforces rulings (2023-04-14):
    - Total MV > 13 forbids all casts.
    - Lands cannot be cast and remain in exile.
    - Alternative costs cannot be paid; mandatory additional costs must be paid.
    - ``{X}`` in mana cost must be 0.
    - Later spells cast this way can target earlier spells cast this way on the
      stack, but cannot target permanent spells as battlefield permanents.
    """
    exiled_by_id = {str(c["id"]): c for c in result.exiled_cards}
    all_exiled_ids = tuple(str(c["id"]) for c in result.exiled_cards)
    if not cast_order:
        return DanceCastBatchResult(
            ok=True,
            error=None,
            cast_order=(),
            spells_on_stack=(),
            remaining_exile_ids=all_exiled_ids,
            x_values_used={},
        )
    if not result.may_cast_spells:
        return DanceCastBatchResult(
            ok=False,
            error="total_mana_value_exceeds_13",
            cast_order=(),
            spells_on_stack=(),
            remaining_exile_ids=all_exiled_ids,
            x_values_used={},
        )

    alt_set = set(alternative_cost_cards)
    paid_additional = set(additional_costs_paid)
    mandatory_map = dict(mandatory_additional_costs or {})
    x_map = dict(x_choices or {})
    targets_map = dict(targets_by_card or {})
    seen: set[str] = set()
    on_stack: list[str] = []
    permanent_spells_on_stack: set[str] = set()
    x_used: dict[str, int] = {}

    for cid in cast_order:
        if cid in seen:
            return DanceCastBatchResult(False, "duplicate_cast", (), (), all_exiled_ids, {})
        if cid not in exiled_by_id:
            return DanceCastBatchResult(False, "card_not_in_exile_pool", (), (), all_exiled_ids, {})
        card = exiled_by_id[cid]
        if _is_land(card):
            return DanceCastBatchResult(False, "cannot_cast_land", (), (), all_exiled_ids, {})
        if cid in alt_set:
            return DanceCastBatchResult(False, "alternative_cost_forbidden", (), (), all_exiled_ids, {})
        if _card_has_x_cost(card):
            if x_map.get(cid, 0) != 0:
                return DanceCastBatchResult(False, "x_must_be_zero", (), (), all_exiled_ids, {})
            x_used[cid] = 0
        if cid in mandatory_map and cid not in paid_additional:
            return DanceCastBatchResult(False, "mandatory_additional_cost_unpaid", (), (), all_exiled_ids, {})

        types = _normalized_types(card)
        is_aura = "aura" in {str(s).strip().casefold() for s in card.get("subtypes", ())}
        for target_id in targets_map.get(cid, ()):
            if target_id in permanent_spells_on_stack:
                if is_aura or not card.get("can_target_spell", False):
                    return DanceCastBatchResult(
                        False,
                        "cannot_target_unresolved_permanent_spell",
                        (),
                        (),
                        all_exiled_ids,
                        {},
                    )

        seen.add(cid)
        on_stack.append(cid)
        if not ({"instant", "sorcery"} & types):
            permanent_spells_on_stack.add(cid)

    remaining = tuple(cid for cid in all_exiled_ids if cid not in seen)
    return DanceCastBatchResult(
        ok=True,
        error=None,
        cast_order=tuple(on_stack),
        spells_on_stack=tuple(on_stack),
        remaining_exile_ids=remaining,
        x_values_used=x_used,
    )


# ---------------------------------------------------------------------------
# 3. Extract Brain ({X}{U}{B} Sorcery)
# ---------------------------------------------------------------------------


def is_legal_extract_brain_target(
    opponent_state: Mapping[str, Any] | None,
    *,
    caster_seat: str,
) -> tuple[bool, str | None]:
    """Check whether ``opponent_state`` is a legal target opponent for Extract Brain."""
    if opponent_state is None:
        return False, "missing_target"
    seat = opponent_state.get("seat")
    if not seat:
        return False, "missing_target"
    if seat == caster_seat:
        return False, "target_must_be_opponent"
    if opponent_state.get("shroud", False):
        return False, "target_has_shroud"
    if opponent_state.get("hexproof", False):
        return False, "target_has_hexproof"
    if opponent_state.get("protection_from_source", False):
        return False, "target_has_protection"
    return True, None


@dataclass(frozen=True, slots=True)
class ExtractBrainResult:
    """Immutable result of resolving Extract Brain."""

    source_ref: str
    caster_seat: str
    target_opponent: str
    x_value: int
    status: str  # "resolved" or "fizzled:<reason>"
    looked_at_cards: tuple[dict[str, Any], ...]
    unchosen_hand_cards: tuple[dict[str, Any], ...]
    remaining_opponent_hand: tuple[dict[str, Any], ...]
    cast_card_id: str | None
    cast_error: str | None
    ignores_card_type_timing: bool = True
    x_forced_to_zero: bool = False


def resolve_extract_brain(
    source_ref: str,
    caster_seat: str,
    opponent_state: Mapping[str, Any] | None,
    opponent_hand: Sequence[Mapping[str, Any]],
    *,
    x_value: int,
    opponent_chooser: Callable[[str, tuple[Mapping[str, Any], ...], int], Sequence[str]],
    caster_cast_choice: str | None = None,
    using_alternative_cost: bool = False,
    chosen_x_for_spell: int = 0,
    mandatory_additional_cost_paid: bool = True,
) -> ExtractBrainResult:
    """Resolve Extract Brain: target opponent chooses X hand cards; caster casts up to 1 free."""
    _require_non_empty_str(source_ref, "source_ref")
    _require_non_empty_str(caster_seat, "caster_seat")
    _require_non_neg_int(x_value, "x_value")

    ok, reason = is_legal_extract_brain_target(opponent_state, caster_seat=caster_seat)
    hand_copy = [dict(c) for c in opponent_hand]
    target_seat = str(opponent_state.get("seat", "")) if opponent_state else ""
    if not ok:
        return ExtractBrainResult(
            source_ref=source_ref,
            caster_seat=caster_seat,
            target_opponent=target_seat,
            x_value=x_value,
            status=f"fizzled:{reason}",
            looked_at_cards=(),
            unchosen_hand_cards=tuple(hand_copy),
            remaining_opponent_hand=tuple(hand_copy),
            cast_card_id=None,
            cast_error=None,
        )

    hand_by_id = {str(c["id"]): c for c in hand_copy}
    required = min(x_value, len(hand_copy))
    if required == 0:
        chosen_ids: list[str] = []
    else:
        chosen_ids = list(opponent_chooser(target_seat, tuple(hand_copy), required))
        if len(chosen_ids) != required or len(set(chosen_ids)) != required:
            raise ValueError(f"Target opponent must choose exactly {required} distinct cards from hand")
        if not set(chosen_ids) <= set(hand_by_id):
            raise ValueError("Target opponent chose a card not in their hand")

    chosen_set = set(chosen_ids)
    looked_at = tuple(hand_by_id[cid] for cid in chosen_ids)
    unchosen = tuple(c for c in hand_copy if str(c["id"]) not in chosen_set)

    cast_id: str | None = None
    cast_error: str | None = None
    x_forced_zero = False

    if caster_cast_choice is not None:
        if caster_cast_choice not in chosen_set:
            cast_error = "card_not_in_chosen_set"
        else:
            card = hand_by_id[caster_cast_choice]
            if _is_land(card):
                cast_error = "cannot_cast_land"
            elif using_alternative_cost:
                cast_error = "alternative_cost_forbidden"
            elif _card_has_x_cost(card) and chosen_x_for_spell != 0:
                cast_error = "x_must_be_zero"
            elif not mandatory_additional_cost_paid:
                cast_error = "mandatory_additional_cost_unpaid"
            else:
                cast_id = caster_cast_choice
                x_forced_zero = _card_has_x_cost(card)

    remaining_hand = tuple(c for c in hand_copy if str(c["id"]) != cast_id)
    return ExtractBrainResult(
        source_ref=source_ref,
        caster_seat=caster_seat,
        target_opponent=target_seat,
        x_value=x_value,
        status="resolved",
        looked_at_cards=looked_at,
        unchosen_hand_cards=unchosen,
        remaining_opponent_hand=remaining_hand,
        cast_card_id=cast_id,
        cast_error=cast_error,
        x_forced_to_zero=x_forced_zero,
    )


def extract_brain_view(result: ExtractBrainResult, viewer_seat: str) -> dict[str, Any]:
    """Return a privacy-preserving view of Extract Brain's resolution for ``viewer_seat``."""
    base: dict[str, Any] = {
        "source_ref": result.source_ref,
        "status": result.status,
        "chosen_count": len(result.looked_at_cards),
        "cast_card_id": result.cast_card_id,
    }
    if viewer_seat == result.target_opponent:
        base["looked_at_card_ids"] = [str(c["id"]) for c in result.looked_at_cards]
        base["unchosen_hand_card_ids"] = [str(c["id"]) for c in result.unchosen_hand_cards]
    elif viewer_seat == result.caster_seat:
        base["looked_at_card_ids"] = [str(c["id"]) for c in result.looked_at_cards]
    return base


# ---------------------------------------------------------------------------
# 4. Fight Rigging ({2}{G} Enchantment — Hideaway 5)
# ---------------------------------------------------------------------------


def fight_rigging_hideaway_effect(player: str = "$controller") -> dict[str, Any]:
    """Return the canonical Hideaway 5 nonland effect descriptor from ``hideaway_model``."""
    return FIGHT_RIGGING_HIDEAWAY_SELECTION.effect(player)


@dataclass(frozen=True, slots=True)
class FightRiggingHideawayState:
    """State tracking the face-down card exiled with one Fight Rigging incarnation."""

    source_logical_object_id: str
    controller_seat: str
    exiled_card: dict[str, Any] | None
    known_to: frozenset[str]
    ability_pair: str = HIDEAWAY_PAIR
    destination: str = HIDEAWAY_DESTINATION
    required_capabilities: tuple[str, ...] = (
        HIDEAWAY_NONLAND_CAPABILITY,
        HIDEAWAY_NUMBERED_CAPABILITY,
        HIDEAWAY_PLAY_CAPABILITY,
    )


@dataclass(frozen=True, slots=True)
class FightRiggingCombatResult:
    """Outcome of resolving Fight Rigging's beginning-of-combat trigger."""

    status: str  # "resolved" or "fizzled:<reason>"
    target_creature_id: str | None
    counter_added: bool
    updated_creatures: tuple[dict[str, Any], ...]
    controls_power_7_or_greater: bool
    played_card_id: str | None
    played_as: str | None  # "spell", "land", or None
    play_error: str | None
    remaining_land_plays: int
    hideaway_state: FightRiggingHideawayState
    ignores_card_type_timing_for_spell: bool = True


def resolve_fight_rigging_hideaway_etb(
    source_logical_object_id: str,
    controller_seat: str,
    library: Sequence[Mapping[str, Any]],
    *,
    chooser: Callable[[tuple[Mapping[str, Any], ...]], str],
    rng: random.Random | None = None,
) -> tuple[tuple[dict[str, Any], ...], FightRiggingHideawayState, bool]:
    """Resolve Hideaway 5: look at top 5, exile 1 face down, bottom rest randomly.

    Returns ``(new_library, hideaway_state, is_shuffle_event)`` where
    ``is_shuffle_event`` is always ``False``.
    """
    _require_non_empty_str(source_logical_object_id, "source_logical_object_id")
    _require_non_empty_str(controller_seat, "controller_seat")

    lib = [dict(c) for c in library]
    take = min(FIGHT_RIGGING_HIDEAWAY_SELECTION.look_count, len(lib))
    if take == 0:
        state = FightRiggingHideawayState(
            source_logical_object_id=source_logical_object_id,
            controller_seat=controller_seat,
            exiled_card=None,
            known_to=frozenset({controller_seat}),
        )
        return tuple(lib), state, False

    looked = tuple(lib[:take])
    rest_of_lib = lib[take:]
    looked_by_id = {str(c["id"]): c for c in looked}
    chosen_id = chooser(looked)
    if chosen_id not in looked_by_id:
        raise ValueError("Hideaway choice must be one of the top N looked cards")

    exiled = dict(looked_by_id[chosen_id])
    exiled["face_down"] = True
    remainder = [dict(c) for c in looked if str(c["id"]) != chosen_id]
    shuffler = rng if rng is not None else random.Random(0)
    shuffler.shuffle(remainder)

    state = FightRiggingHideawayState(
        source_logical_object_id=source_logical_object_id,
        controller_seat=controller_seat,
        exiled_card=exiled,
        known_to=frozenset({controller_seat}),
    )
    return tuple(rest_of_lib + remainder), state, False


def grant_fight_rigging_controller_view(
    state: FightRiggingHideawayState,
    new_controller: str,
) -> FightRiggingHideawayState:
    """Grant look permission to a new controller (ruling 2022-04-29)."""
    _require_non_empty_str(new_controller, "new_controller")
    if state.exiled_card is None:
        return state
    return FightRiggingHideawayState(
        source_logical_object_id=state.source_logical_object_id,
        controller_seat=new_controller,
        exiled_card=dict(state.exiled_card),
        known_to=state.known_to | {new_controller},
        ability_pair=state.ability_pair,
        destination=state.destination,
        required_capabilities=state.required_capabilities,
    )


def fight_rigging_exiled_view(
    state: FightRiggingHideawayState,
    viewer_seat: str,
) -> dict[str, Any] | None:
    """Return privacy-safe view of Fight Rigging's exiled card for ``viewer_seat``."""
    if state.exiled_card is None:
        return None
    if viewer_seat in state.known_to:
        return dict(state.exiled_card)
    return {
        "face_down": True,
        "linked_to": state.source_logical_object_id,
    }


def resolve_fight_rigging_combat_trigger(
    current_source_logical_object_id: str,
    controller_seat: str,
    target_creature_id: str,
    creatures: Sequence[Mapping[str, Any]],
    hideaway_state: FightRiggingHideawayState,
    *,
    play_exiled: bool = False,
    land_plays_available: int = 0,
    using_alternative_cost: bool = False,
    chosen_x_for_spell: int = 0,
    mandatory_additional_cost_paid: bool = True,
) -> FightRiggingCombatResult:
    """Resolve Fight Rigging's combat trigger: +1/+1 counter, then check power >= 7."""
    updated = [dict(c) for c in creatures]
    target = next((c for c in updated if str(c.get("id")) == target_creature_id), None)
    if target is None:
        return FightRiggingCombatResult(
            "fizzled:missing_target",
            target_creature_id,
            False,
            tuple(updated),
            False,
            None,
            None,
            None,
            land_plays_available,
            hideaway_state,
        )
    if not _is_creature(target):
        return FightRiggingCombatResult(
            "fizzled:target_not_creature",
            target_creature_id,
            False,
            tuple(updated),
            False,
            None,
            None,
            None,
            land_plays_available,
            hideaway_state,
        )
    if target.get("controller") != controller_seat:
        return FightRiggingCombatResult(
            "fizzled:target_not_controlled",
            target_creature_id,
            False,
            tuple(updated),
            False,
            None,
            None,
            None,
            land_plays_available,
            hideaway_state,
        )
    if target.get("shroud", False):
        return FightRiggingCombatResult(
            "fizzled:target_has_shroud",
            target_creature_id,
            False,
            tuple(updated),
            False,
            None,
            None,
            None,
            land_plays_available,
            hideaway_state,
        )

    counters = dict(target.get("counters", {}))
    counters["+1/+1"] = int(counters.get("+1/+1", 0)) + 1
    target["counters"] = counters

    has_power_7 = any(
        c.get("controller") == controller_seat
        and _is_creature(c)
        and _effective_power(c) >= FIGHT_RIGGING_REQUIRED_POWER
        for c in updated
    )

    played_id: str | None = None
    played_as: str | None = None
    play_error: str | None = None
    remaining_lands = land_plays_available
    next_state = hideaway_state

    if has_power_7 and play_exiled:
        if hideaway_state.source_logical_object_id != current_source_logical_object_id:
            play_error = "stale_hideaway_link"
        elif hideaway_state.exiled_card is None:
            play_error = "no_exiled_card"
        else:
            card = hideaway_state.exiled_card
            if _is_land(card):
                if remaining_lands <= 0:
                    play_error = "no_land_plays_available"
                else:
                    played_id = str(card["id"])
                    played_as = "land"
                    remaining_lands -= 1
            else:
                if using_alternative_cost:
                    play_error = "alternative_cost_forbidden"
                elif _card_has_x_cost(card) and chosen_x_for_spell != 0:
                    play_error = "x_must_be_zero"
                elif not mandatory_additional_cost_paid:
                    play_error = "mandatory_additional_cost_unpaid"
                else:
                    played_id = str(card["id"])
                    played_as = "spell"
            if played_id is not None:
                next_state = FightRiggingHideawayState(
                    source_logical_object_id=hideaway_state.source_logical_object_id,
                    controller_seat=hideaway_state.controller_seat,
                    exiled_card=None,
                    known_to=hideaway_state.known_to,
                    ability_pair=hideaway_state.ability_pair,
                    destination=hideaway_state.destination,
                    required_capabilities=hideaway_state.required_capabilities,
                )

    return FightRiggingCombatResult(
        status="resolved",
        target_creature_id=target_creature_id,
        counter_added=True,
        updated_creatures=tuple(updated),
        controls_power_7_or_greater=has_power_7,
        played_card_id=played_id,
        played_as=played_as,
        play_error=play_error,
        remaining_land_plays=remaining_lands,
        hideaway_state=next_state,
    )


# ---------------------------------------------------------------------------
# 5. Furious Rise ({2}{R} Enchantment)
# ---------------------------------------------------------------------------


def _controls_power_at_least(
    creatures: Iterable[Mapping[str, Any]],
    controller_seat: str,
    threshold: int,
) -> bool:
    return any(
        c.get("controller") == controller_seat
        and _is_creature(c)
        and _effective_power(c) >= threshold
        for c in creatures
    )


def should_trigger_furious_rise(
    *,
    step: str,
    active_seat: str,
    controller_seat: str,
    controlled_creatures: Iterable[Mapping[str, Any]],
) -> tuple[bool, str | None]:
    """Check Furious Rise's intervening-if trigger condition."""
    if step.strip().casefold() != "end_step":
        return False, "not_end_step"
    if active_seat != controller_seat:
        return False, "not_controllers_turn"
    if not _controls_power_at_least(controlled_creatures, controller_seat, FURIOUS_RISE_REQUIRED_POWER):
        return False, "no_creature_power_4_or_greater"
    return True, None


@dataclass(frozen=True, slots=True)
class FuriousRiseState:
    """State tracking the most recently exiled card from one Furious Rise incarnation."""

    source_logical_object_id: str
    controller_seat: str
    current_playable_card: dict[str, Any] | None = None
    exiled_history_ids: tuple[str, ...] = ()
    last_revoked_card_id: str | None = None


def resolve_furious_rise_trigger(
    state: FuriousRiseState,
    library: Sequence[Mapping[str, Any]],
    creatures: Iterable[Mapping[str, Any]],
) -> tuple[tuple[dict[str, Any], ...], FuriousRiseState, str]:
    """Resolve Furious Rise's end-step trigger with intervening-if recheck.

    Per rulings (2020-06-23):
    - If no creature with power 4+ is controlled on resolution, has no effect
      (does NOT revoke permission for a previously exiled card).
    - Exiles only one card per resolution regardless of how many 4+ creatures exist.
    - When a new card is exiled, permission for the previous card ends.
    """
    lib = [dict(c) for c in library]
    if not _controls_power_at_least(creatures, state.controller_seat, FURIOUS_RISE_REQUIRED_POWER):
        return tuple(lib), state, "no_effect_condition_unmet"
    if not lib:
        return (), state, "no_effect_empty_library"

    exiled = lib.pop(0)
    exiled_id = str(exiled["id"])
    revoked = str(state.current_playable_card["id"]) if state.current_playable_card is not None else None
    new_state = FuriousRiseState(
        source_logical_object_id=state.source_logical_object_id,
        controller_seat=state.controller_seat,
        current_playable_card=exiled,
        exiled_history_ids=state.exiled_history_ids + (exiled_id,),
        last_revoked_card_id=revoked,
    )
    return tuple(lib), new_state, "exiled"


def can_play_furious_rise_card(
    state: FuriousRiseState,
    *,
    card_id: str,
    is_instant_speed: bool = False,
    is_main_phase: bool = False,
    stack_is_empty: bool = False,
    is_active_player: bool = False,
    land_plays_available: int = 0,
    source_on_battlefield: bool = True,
) -> tuple[bool, str | None]:
    """Check whether ``card_id`` can currently be played via Furious Rise permission.

    Per rulings (2020-06-23):
    - Leaving the battlefield does NOT revoke permission for the most recent card.
    - Normal timing restrictions and land-play limits still apply.
    """
    del source_on_battlefield  # Explicitly permitted even if Furious Rise left battlefield.
    if state.current_playable_card is None or str(state.current_playable_card.get("id")) != card_id:
        return False, "not_current_playable_card"
    if _is_land(state.current_playable_card):
        if not (is_active_player and is_main_phase and stack_is_empty):
            return False, "illegal_land_timing"
        if land_plays_available <= 0:
            return False, "no_land_plays_available"
        return True, None
    if not is_instant_speed and not (is_active_player and is_main_phase and stack_is_empty):
        return False, "illegal_sorcery_timing"
    return True, None


def play_furious_rise_card(
    state: FuriousRiseState,
    card_id: str,
    *,
    is_instant_speed: bool = False,
    is_main_phase: bool = False,
    stack_is_empty: bool = False,
    is_active_player: bool = False,
    land_plays_available: int = 0,
    source_on_battlefield: bool = True,
) -> tuple[FuriousRiseState, bool, str | None, int]:
    """Consume Furious Rise permission by playing ``card_id`` from exile."""
    ok, reason = can_play_furious_rise_card(
        state,
        card_id=card_id,
        is_instant_speed=is_instant_speed,
        is_main_phase=is_main_phase,
        stack_is_empty=stack_is_empty,
        is_active_player=is_active_player,
        land_plays_available=land_plays_available,
        source_on_battlefield=source_on_battlefield,
    )
    if not ok:
        return state, False, reason, land_plays_available
    next_lands = land_plays_available - (1 if state.current_playable_card and _is_land(state.current_playable_card) else 0)
    next_state = FuriousRiseState(
        source_logical_object_id=state.source_logical_object_id,
        controller_seat=state.controller_seat,
        current_playable_card=None,
        exiled_history_ids=state.exiled_history_ids,
        last_revoked_card_id=state.last_revoked_card_id,
    )
    return next_state, True, None, next_lands


# ---------------------------------------------------------------------------
# 6. Gogo, Mysterious Mime ({3}{R} Legendary Creature — Wizard, 2/2)
# ---------------------------------------------------------------------------


def gogo_copy_effect_descriptor() -> dict[str, Any]:
    """Build the canonical descriptor reusing ``temporary_self_copy`` and ``TokenCopyExceptionSpec``."""
    return {
        "op": TEMPORARY_SELF_COPY_OPERATION,
        "capability": TEMPORARY_SELF_COPY_CAPABILITY,
        "copy_exception": GOGO_COPY_EXCEPTION.to_dict(),
        "power_bonus_eot": GOGO_POWER_BONUS,
        "toughness_bonus_eot": GOGO_TOUGHNESS_BONUS,
        "granted_keyword_eot": HASTE_KEYWORD,
        "attack_requirement_capability": TEMPORARY_ATTACK_REQUIREMENT_CAPABILITY,
        "attack_requirement": GOGO_ATTACK_REQUIREMENT_SPEC.to_dict(),
    }


def is_legal_gogo_target(
    gogo: Mapping[str, Any],
    candidate: Mapping[str, Any] | None,
    *,
    controller_seat: str,
) -> tuple[bool, str | None]:
    """Check whether ``candidate`` is another target creature controlled by ``controller_seat``."""
    if candidate is None:
        return False, "missing_target"
    if str(candidate.get("id")) == str(gogo.get("id")):
        return False, "cannot_target_self"
    if not _is_creature(candidate):
        return False, "target_not_creature"
    if str(candidate.get("zone", "battlefield")).strip().casefold() != "battlefield":
        return False, "target_not_on_battlefield"
    if candidate.get("controller") != controller_seat:
        return False, "target_not_controlled"
    if candidate.get("shroud", False):
        return False, "target_has_shroud"
    return True, None


def _copiable_characteristics(creature: Mapping[str, Any]) -> dict[str, Any]:
    """Extract only copiable values (CR 707.2) per Gogo rulings (2025-06-06)."""
    if isinstance(creature.get("copy_of_values"), Mapping):
        base = dict(creature["copy_of_values"])
    elif isinstance(creature.get("printed_characteristics"), Mapping):
        base = dict(creature["printed_characteristics"])
    else:
        base = {
            "name": creature.get("name"),
            "mana_cost": creature.get("mana_cost", ""),
            "mana_value": creature.get("mana_value", 0),
            "type_line": creature.get("type_line", ""),
            "types": tuple(creature.get("types", ())),
            "subtypes": tuple(creature.get("subtypes", ())),
            "colors": tuple(creature.get("colors", ())),
            "power": creature.get("power", 0),
            "toughness": creature.get("toughness", 0),
            "keywords": tuple(creature.get("keywords", ())),
            "is_legendary": _is_legendary(creature),
        }
    if _card_has_x_cost(base):
        base["x_value_as_zero"] = True
    return base


@dataclass(frozen=True, slots=True)
class GogoCombatResult:
    """Result of resolving Gogo, Mysterious Mime's beginning-of-combat trigger."""

    status: str  # "copied", "declined", or "fizzled:<reason>"
    gogo_state: dict[str, Any]
    target_state: dict[str, Any] | None
    legend_rule_applies: bool
    effect_descriptor: dict[str, Any]
    attack_requirement: dict[str, Any] = field(default_factory=GOGO_ATTACK_REQUIREMENT_SPEC.to_dict)


def resolve_gogo_combat_trigger(
    gogo: Mapping[str, Any],
    target: Mapping[str, Any] | None,
    *,
    controller_seat: str,
    accept: bool = True,
) -> GogoCombatResult:
    """Resolve Gogo, Mysterious Mime's optional copy + pump + haste + forced attack trigger."""
    descriptor = gogo_copy_effect_descriptor()
    gogo_copy = dict(gogo)
    target_copy = dict(target) if target is not None else None

    ok, reason = is_legal_gogo_target(gogo, target, controller_seat=controller_seat)
    if not ok:
        return GogoCombatResult(
            status=f"fizzled:{reason}",
            gogo_state=gogo_copy,
            target_state=target_copy,
            legend_rule_applies=False,
            effect_descriptor=descriptor,
        )
    if not accept or target_copy is None:
        return GogoCombatResult(
            status="declined",
            gogo_state=gogo_copy,
            target_state=target_copy,
            legend_rule_applies=False,
            effect_descriptor=descriptor,
        )

    copiable = _copiable_characteristics(target_copy)
    original_gogo_snapshot = dict(gogo_copy)

    # Layer 1: copy target's copiable values with name exception; retain non-copy state.
    gogo_copy["original_before_copy_eot"] = original_gogo_snapshot
    gogo_copy["copy_of_values"] = dict(copiable)
    gogo_copy["name"] = GOGO_NAME
    gogo_copy["mana_cost"] = copiable.get("mana_cost", "")
    gogo_copy["mana_value"] = copiable.get("mana_value", 0)
    gogo_copy["type_line"] = copiable.get("type_line", "")
    gogo_copy["types"] = tuple(copiable.get("types", ()))
    gogo_copy["subtypes"] = tuple(copiable.get("subtypes", ()))
    gogo_copy["colors"] = tuple(copiable.get("colors", ()))
    gogo_copy["power"] = copiable.get("power", 0)
    gogo_copy["toughness"] = copiable.get("toughness", 0)
    gogo_copy["keywords"] = tuple(copiable.get("keywords", ()))
    gogo_copy["is_legendary"] = _is_legendary(copiable)
    if copiable.get("x_value_as_zero"):
        gogo_copy["x_value_as_zero"] = True

    # Layer 6 & 7c + attack requirement on BOTH Gogo and target until end of turn.
    req = GOGO_ATTACK_REQUIREMENT_SPEC.to_dict()
    for perm in (gogo_copy, target_copy):
        perm["power_bonus"] = int(perm.get("power_bonus", 0)) + GOGO_POWER_BONUS
        perm["toughness_bonus"] = int(perm.get("toughness_bonus", 0)) + GOGO_TOUGHNESS_BONUS
        perm["gogo_eot_bonus_applied"] = True
        temp_kw = list(perm.get("temp_keywords_eot", ()))
        if HASTE_KEYWORD not in temp_kw:
            temp_kw.append(HASTE_KEYWORD)
        perm["temp_keywords_eot"] = temp_kw
        reqs = list(perm.get("attack_requirements_eot", ()))
        if req not in reqs:
            reqs.append(req)
        perm["attack_requirements_eot"] = reqs

    # Legend rule applies only if BOTH are legendary AND share the exact same name.
    legend_rule_applies = (
        _is_legendary(gogo_copy)
        and _is_legendary(target_copy)
        and gogo_copy.get("name") == target_copy.get("name")
    )

    return GogoCombatResult(
        status="copied",
        gogo_state=gogo_copy,
        target_state=target_copy,
        legend_rule_applies=legend_rule_applies,
        effect_descriptor=descriptor,
    )


def cleanup_gogo_eot(
    gogo_state: Mapping[str, Any],
    target_state: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """End-of-turn cleanup restoring Gogo's original characteristics and removing EOT grants."""
    req = GOGO_ATTACK_REQUIREMENT_SPEC.to_dict()
    original = gogo_state.get("original_before_copy_eot")
    if isinstance(original, Mapping):
        restored_gogo = dict(original)
        # Preserve non-copy state mutated after copying (e.g., tapped during combat, counters).
        for keep_key in ("tapped", "counters", "attachments"):
            if keep_key in gogo_state:
                restored_gogo[keep_key] = gogo_state[keep_key]
    else:
        restored_gogo = dict(gogo_state)

    restored_target: dict[str, Any] | None = None
    if target_state is not None:
        restored_target = dict(target_state)
        if restored_target.pop("gogo_eot_bonus_applied", False):
            restored_target["power_bonus"] = int(restored_target.get("power_bonus", 0)) - GOGO_POWER_BONUS
            restored_target["toughness_bonus"] = int(restored_target.get("toughness_bonus", 0)) - GOGO_TOUGHNESS_BONUS
        restored_target["temp_keywords_eot"] = [
            kw for kw in restored_target.get("temp_keywords_eot", ()) if kw != HASTE_KEYWORD
        ]
        restored_target["attack_requirements_eot"] = [
            r for r in restored_target.get("attack_requirements_eot", ()) if r != req
        ]

    return restored_gogo, restored_target
