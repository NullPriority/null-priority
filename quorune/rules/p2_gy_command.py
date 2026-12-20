"""Isolated P2 shared-mechanic helpers for graveyard reanimation, swaps, flips, and command-zone utility.

Covers six reusable Comprehensive Rules families without mutating core engine or registry files:
1. Shared-X modal spells (CR 700.2, 107.3a, 608.2b/c, 702.36) — e.g. Profane Command (#201).
2. Variable-sacrifice graveyard reanimation & graveyard-to-library-top self-return
   (CR 601.2c/h, 602.2b, 302.6, 400.7) — e.g. Champion of Stray Souls (#205).
3. Opponent-graveyard exile with conditional source flip & any-graveyard reanimation
   (CR 115, 608.2b, 710.1/4) — e.g. Nezumi Graverobber // Nighteyes the Desecrator (#225).
4. Targeted-player commander return to command zone without incrementing commander tax
   (CR 115.10a, 400.3, 903.3) — e.g. Leadership Vacuum (#210).
5. Counter-cost activated scry/draw & state-triggered threshold self-exile with life gain
   (CR 602.2b, 603.8, 400.7, 701.18) — e.g. Mazemind Tome (#211).
6. Sequential creature + attached Aura/Equipment graveyard reanimation
   (CR 608.2b/c, 701.3, 303.4f/g, 301.5c) — e.g. Unfinished Business (#219).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..attachments import attach_objects
from ..aura.runtime import compiled_enchant_specs, legal_aura_target_refs_for_specs
from ..continuous_effect_state import (
    ContinuousEffectStateError,
    create_resolution_continuous_effect,
    resolution_effect_source,
)
from ..continuous_effects import ContinuousOperation, Layer
from ..counter_state import CounterChange, CounterStateError, commit_counter_changes, plan_counter_changes
from ..errors import GameRuleError
from ..life_change import (
    LifeChangeError,
    LifeChangeRequest,
    commit_life_change_batch,
    prepare_life_change_batch,
)
from ..permanent_transform import commit_source_flip
from ..semantic_runtime.intents import FlipSourcePermanentIntent
from ..util import unique_preserving_order
from .attachment_actions import artifact_attachment_is_legal
from .copied_flip_faces import current_flipped_status
from .library_scry import ScryArrangement, ScryError, commit_scry_arrangement


# ---------------------------------------------------------------------------
# Internal helpers (no card-name / oracle-ID / collector-number branching)
# ---------------------------------------------------------------------------


def _require_seat(host: Any, seat: str, *, label: str = "player") -> str:
    if type(seat) is not str or not seat or seat not in host.state.players:
        raise GameRuleError(f"Unknown {label} seat: {seat!r}")
    return seat


def _active_seats(host: Any) -> tuple[str, ...]:
    active = getattr(host.state, "active_seats", None)
    if callable(active):
        return tuple(active())
    return tuple(
        seat for seat, player in host.state.players.items() if not getattr(player, "lost", False)
    )


def _require_active_seat(host: Any, seat: str, *, label: str = "actor") -> str:
    _require_seat(host, seat, label=label)
    if seat not in _active_seats(host):
        raise GameRuleError(f"{label.capitalize()} seat {seat!r} is no longer active")
    return seat


def _find_card_by_ref(host: Any, ref: str) -> Any | None:
    if type(ref) is not str or not ref:
        return None
    for card in host.state.cards.values():
        if card.ref == ref:
            return card
    return None


def _card_data(host: Any, card: Any) -> Mapping[str, Any]:
    return host._effective_card_data(card)


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    type_line = str(_card_data(host, card).get("type_line") or "")
    return host._type_parts(type_line)


def _card_is_type(host: Any, card: Any, card_type: str) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return card_type.casefold() in types


def _card_is_subtype(host: Any, card: Any, subtype: str) -> bool:
    _, subtypes, _ = _card_type_parts(host, card)
    return subtype.casefold() in subtypes


def _card_mana_value(host: Any, card: Any) -> int:
    data = _card_data(host, card)
    mv = data.get("mana_value", 0)
    if mv is None:
        return 0
    return int(mv)


def _card_has_keyword(host: Any, card: Any, keyword: str) -> bool:
    target = keyword.casefold()
    if any(str(k).casefold() == target for k in (card.temporary_keywords or ())):
        return True
    raw = _card_data(host, card).get("keywords") or ()
    return any(str(k).casefold() == target for k in raw)


def _is_summoning_sick(host: Any, card: Any) -> bool:
    if not _card_is_type(host, card, "creature"):
        return False
    if _card_has_keyword(host, card, "haste"):
        return False
    turn_seq = getattr(host.state, "turn_sequence", 0)
    return card.entered_battlefield_turn_sequence == turn_seq and card.acquired_control_turn_count == 0


def _ensure_distinct_refs(refs: Sequence[str], *, label: str) -> tuple[str, ...]:
    out = tuple(refs)
    if any(type(ref) is not str or not ref for ref in out):
        raise GameRuleError(f"{label} entries must be non-empty card refs")
    if len(set(out)) != len(out):
        raise GameRuleError(f"{label} entries must be distinct")
    return out


def _player_target_is_legal(
    host: Any,
    actor: str,
    target_player: str,
    *,
    source: Any | None = None,
    hexproof_seats: frozenset[str] = frozenset(),
    shroud_seats: frozenset[str] = frozenset(),
) -> bool:
    if target_player not in host.state.players:
        return False
    if target_player not in _active_seats(host):
        return False
    if target_player in shroud_seats:
        return False
    if target_player in hexproof_seats and target_player != actor:
        return False
    del source
    return True


def _apply_life_delta(
    host: Any,
    *,
    event_id: str,
    player: str,
    delta: int,
    source_ref: str | None,
    source_controller: str | None,
    cause: str,
) -> int:
    if delta == 0:
        return 0
    try:
        prepared = prepare_life_change_batch(
            host,
            (
                LifeChangeRequest(
                    event_id=event_id,
                    player=player,
                    amount=delta,
                    source=source_ref,
                    source_controller=source_controller,
                    cause=cause,
                ),
            ),
        )
        result = commit_life_change_batch(host, prepared)
    except LifeChangeError as exc:
        raise GameRuleError(str(exc)) from exc
    total = 0
    for row in getattr(result, "players", ()) or ():
        if row.player == player:
            total = int(row.applied_delta)
    if total == 0 and getattr(result, "players", None) is None:
        total = delta
    return total


def _apply_temporary_stats(
    host: Any,
    *,
    actor: str,
    card: Any,
    source_card: Any | None,
    power: int,
    toughness: int,
    reason: str,
) -> None:
    if power == 0 and toughness == 0:
        return
    if host.state.continuous_effects is not None:
        try:
            create_resolution_continuous_effect(
                host,
                source=resolution_effect_source(
                    host, {}, fallback_card=source_card or card
                ),
                targets=(card,),
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7c",
                operations=(ContinuousOperation("modify_power_toughness", [power, toughness]),),
            )
        except ContinuousEffectStateError as exc:
            raise GameRuleError(str(exc)) from exc
    else:
        until_end = card.annotations.setdefault("until_end_of_turn", {})
        until_end["power"] = int(until_end.get("power", 0)) + power
        until_end["toughness"] = int(until_end.get("toughness", 0)) + toughness
    host._log(
        actor,
        "permanent.stats",
        f"{card.ref} got {power:+d}/{toughness:+d} until end of turn.",
        {"object": card.ref, "power": power, "toughness": toughness, "reason": reason},
        importance=2,
        changed_objects=[card.object_id],
    )


def _apply_temporary_keyword(
    host: Any,
    *,
    actor: str,
    card: Any,
    source_card: Any | None,
    keyword: str,
    reason: str,
) -> None:
    if keyword.casefold() in _card_data(host, card).get("prohibited_keywords", ()):
        return
    if host.state.continuous_effects is not None:
        try:
            create_resolution_continuous_effect(
                host,
                source=resolution_effect_source(
                    host, {}, fallback_card=source_card or card
                ),
                targets=(card,),
                layer=Layer.ABILITY,
                sublayer="6",
                operations=(ContinuousOperation("add_ability", keyword),),
            )
        except ContinuousEffectStateError as exc:
            raise GameRuleError(str(exc)) from exc
    else:
        card.temporary_keywords = unique_preserving_order([*card.temporary_keywords, keyword])
    host._log(
        actor,
        "permanent.keyword",
        f"{card.ref} gained {keyword} until end of turn.",
        {"object": card.ref, "keyword": keyword, "reason": reason},
        importance=1,
        changed_objects=[card.object_id],
    )


def _aura_can_enchant_creature(host: Any, aura: Any, creature: Any) -> bool:
    if aura.object_id == creature.object_id or creature.zone != "battlefield" or creature.phased_out:
        return False
    if not _card_is_type(host, creature, "creature"):
        return False
    specs = compiled_enchant_specs(host, aura)
    if specs:
        return creature.ref in legal_aura_target_refs_for_specs(
            host,
            aura,
            specs,
            controller=aura.controller,
            as_target=False,
        )
    # Fallback when Aura descriptor lacks compiled enchant specs: check printed
    # protection against the Aura's colors/types via engine projection if available.
    if aura.annotations.get("cannot_enchant_refs") and creature.ref in aura.annotations["cannot_enchant_refs"]:
        return False
    enchant_constraint = aura.annotations.get("enchant_type")
    if enchant_constraint is not None:
        return _card_is_type(host, creature, str(enchant_constraint))
    return True


def _equipment_can_attach_to_creature(host: Any, equipment: Any, creature: Any) -> bool:
    if equipment.object_id == creature.object_id or creature.zone != "battlefield" or creature.phased_out:
        return False
    if not _card_is_type(host, creature, "creature"):
        return False
    if equipment.annotations.get("cannot_attach_refs") and creature.ref in equipment.annotations["cannot_attach_refs"]:
        return False
    return bool(
        artifact_attachment_is_legal(
            host,
            equipment,
            creature,
            kind="equipment",
            recipient_type="creature",
            retaining=False,
            allow_graveyard_source=True,
        )
    )


def _opponent_graveyard_owner(host: Any, actor: str, card: Any) -> bool:
    return card.zone == "graveyard" and card.owner != actor and card.owner in _active_seats(host)


# ---------------------------------------------------------------------------
# 1. Shared-X modal spell (e.g. Profane Command #201)
# ---------------------------------------------------------------------------

MODAL_MODE_LOSE_LIFE = "lose_life_target_player"
MODAL_MODE_REANIMATE_MV_LE_X = "reanimate_mv_le_x"
MODAL_MODE_SHRINK_EOT = "modify_stats_eot"
MODAL_MODE_GRANT_KEYWORD_EOT = "grant_keyword_eot"

_KNOWN_MODAL_KINDS = frozenset(
    {
        MODAL_MODE_LOSE_LIFE,
        MODAL_MODE_REANIMATE_MV_LE_X,
        MODAL_MODE_SHRINK_EOT,
        MODAL_MODE_GRANT_KEYWORD_EOT,
    }
)


@dataclass(frozen=True, slots=True)
class SharedXModalMode:
    """One closed mode of a shared-X modal spell."""

    mode_id: str
    kind: str
    keyword: str | None = None

    def __post_init__(self) -> None:
        if type(self.mode_id) is not str or not self.mode_id:
            raise ValueError("Modal mode_id must be a non-empty string")
        if self.kind not in _KNOWN_MODAL_KINDS:
            raise ValueError(f"Unsupported shared-X modal kind: {self.kind!r}")
        if self.kind == MODAL_MODE_GRANT_KEYWORD_EOT and (type(self.keyword) is not str or not self.keyword):
            raise ValueError("grant_keyword_eot mode requires a non-empty keyword")


@dataclass(frozen=True, slots=True)
class SharedXModalSpec:
    """Closed choose-K modal spell sharing a single announced integer X."""

    mode_count: int
    modes: tuple[SharedXModalMode, ...]

    def __post_init__(self) -> None:
        if type(self.mode_count) is not int or self.mode_count < 1:
            raise ValueError("mode_count must be a positive integer")
        if len(self.modes) < self.mode_count:
            raise ValueError("modes must contain at least mode_count entries")
        ids = [mode.mode_id for mode in self.modes]
        if len(set(ids)) != len(ids):
            raise ValueError("mode_id values must be unique")

    def mode_index(self, mode_id: str) -> int:
        for idx, mode in enumerate(self.modes):
            if mode.mode_id == mode_id:
                return idx
        raise GameRuleError(f"Unknown modal mode_id: {mode_id!r}")

    def mode_by_id(self, mode_id: str) -> SharedXModalMode:
        return self.modes[self.mode_index(mode_id)]


def profane_style_shared_x_modal_spec() -> SharedXModalSpec:
    """Standard choose-two shared-X modal profile: lose X life, reanimate MV<=X, -X/-X, up to X fear."""

    return SharedXModalSpec(
        mode_count=2,
        modes=(
            SharedXModalMode("lose_life", MODAL_MODE_LOSE_LIFE),
            SharedXModalMode("reanimate_mv_le_x", MODAL_MODE_REANIMATE_MV_LE_X),
            SharedXModalMode("shrink_eot", MODAL_MODE_SHRINK_EOT),
            SharedXModalMode("grant_fear_eot", MODAL_MODE_GRANT_KEYWORD_EOT, keyword="Fear"),
        ),
    )


@dataclass(frozen=True, slots=True)
class SharedXModalChoice:
    """Bound cast-time selection of modes, shared X, and per-mode targets."""

    actor: str
    declared_x: int
    chosen_modes: tuple[str, ...]
    mode_targets: tuple[tuple[str, tuple[str, ...]], ...]
    source_ref: str | None = None
    event_id: str = "shared_x_modal"

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise ValueError("actor must be a non-empty seat")
        if type(self.declared_x) is not int or self.declared_x < 0:
            raise ValueError("declared_x must be a non-negative integer")
        if len(set(self.chosen_modes)) != len(self.chosen_modes):
            raise ValueError("chosen_modes must be distinct (CR 700.2)")
        target_keys = tuple(mode_id for mode_id, _ in self.mode_targets)
        if len(set(target_keys)) != len(target_keys):
            raise ValueError("mode_targets must not repeat a mode_id")

    def targets_for(self, mode_id: str) -> tuple[str, ...]:
        for key, refs in self.mode_targets:
            if key == mode_id:
                return refs
        raise GameRuleError(f"Missing target declaration for chosen mode {mode_id!r}")


@dataclass(frozen=True, slots=True)
class SharedXModalResult:
    fizzled: bool
    executed_modes: tuple[str, ...]
    skipped_modes: tuple[str, ...]
    life_lost: int
    reanimated_refs: tuple[str, ...]
    shrunk_refs: tuple[str, ...]
    granted_keyword_refs: tuple[str, ...]


def _shared_x_target_is_legal(
    host: Any,
    actor: str,
    mode: SharedXModalMode,
    ref: str,
    declared_x: int,
    *,
    hexproof_seats: frozenset[str] = frozenset(),
    shroud_seats: frozenset[str] = frozenset(),
) -> bool:
    if mode.kind == MODAL_MODE_LOSE_LIFE:
        return _player_target_is_legal(
            host, actor, ref, hexproof_seats=hexproof_seats, shroud_seats=shroud_seats
        )
    card = _find_card_by_ref(host, ref)
    if card is None:
        return False
    if mode.kind == MODAL_MODE_REANIMATE_MV_LE_X:
        return (
            card.zone == "graveyard"
            and card.owner == actor
            and _card_is_type(host, card, "creature")
            and _card_mana_value(host, card) <= declared_x
        )
    if mode.kind in (MODAL_MODE_SHRINK_EOT, MODAL_MODE_GRANT_KEYWORD_EOT):
        return (
            card.zone == "battlefield"
            and not card.phased_out
            and _card_is_type(host, card, "creature")
        )
    return False


def validate_shared_x_modal_choice(
    host: Any,
    spec: SharedXModalSpec,
    choice: SharedXModalChoice,
    *,
    hexproof_seats: frozenset[str] = frozenset(),
    shroud_seats: frozenset[str] = frozenset(),
) -> tuple[str, ...]:
    """Validate cast-time legality and return chosen modes in printed order (CR 608.2c)."""

    _require_active_seat(host, choice.actor, label="actor")
    if len(choice.chosen_modes) != spec.mode_count:
        raise GameRuleError(
            f"Shared-X modal requires exactly {spec.mode_count} distinct modes; got {len(choice.chosen_modes)}"
        )
    target_map = dict(choice.mode_targets)
    if set(target_map) != set(choice.chosen_modes):
        raise GameRuleError("mode_targets must match chosen_modes exactly")
    ordered_modes = tuple(sorted(choice.chosen_modes, key=spec.mode_index))
    for mode_id in ordered_modes:
        mode = spec.mode_by_id(mode_id)
        refs = _ensure_distinct_refs(target_map[mode_id], label=f"targets for {mode_id}")
        if mode.kind == MODAL_MODE_GRANT_KEYWORD_EOT:
            if len(refs) > choice.declared_x:
                raise GameRuleError(
                    f"Mode {mode_id!r} allows at most X={choice.declared_x} targets; got {len(refs)}"
                )
        else:
            if len(refs) != 1:
                raise GameRuleError(f"Mode {mode_id!r} requires exactly 1 target; got {len(refs)}")
        for ref in refs:
            if not _shared_x_target_is_legal(
                host,
                choice.actor,
                mode,
                ref,
                choice.declared_x,
                hexproof_seats=hexproof_seats,
                shroud_seats=shroud_seats,
            ):
                raise GameRuleError(f"Illegal target {ref!r} for mode {mode_id!r} with X={choice.declared_x}")
    return ordered_modes


def resolve_shared_x_modal(
    host: Any,
    spec: SharedXModalSpec,
    choice: SharedXModalChoice,
    *,
    reason: str = "shared_x_modal",
    hexproof_seats: frozenset[str] = frozenset(),
    shroud_seats: frozenset[str] = frozenset(),
) -> SharedXModalResult:
    """Resolve chosen modes in printed order, applying CR 608.2b target revalidation."""

    _require_active_seat(host, choice.actor, label="actor")
    if len(choice.chosen_modes) != spec.mode_count:
        raise GameRuleError(f"Expected {spec.mode_count} chosen modes")
    ordered_modes = tuple(sorted(choice.chosen_modes, key=spec.mode_index))
    source_card = _find_card_by_ref(host, choice.source_ref) if choice.source_ref else None

    total_declared_targets = 0
    legal_by_mode: dict[str, tuple[str, ...]] = {}
    for mode_id in ordered_modes:
        mode = spec.mode_by_id(mode_id)
        refs = choice.targets_for(mode_id)
        total_declared_targets += len(refs)
        legal_by_mode[mode_id] = tuple(
            ref
            for ref in refs
            if _shared_x_target_is_legal(
                host,
                choice.actor,
                mode,
                ref,
                choice.declared_x,
                hexproof_seats=hexproof_seats,
                shroud_seats=shroud_seats,
            )
        )
    if total_declared_targets > 0 and all(not refs for refs in legal_by_mode.values()):
        host._log(
            choice.actor,
            "spell.fizzle",
            "Shared-X modal spell fizzled because all targets became illegal.",
            {"reason": reason},
            importance=2,
        )
        return SharedXModalResult(True, (), ordered_modes, 0, (), (), ())

    executed: list[str] = []
    skipped: list[str] = []
    life_lost = 0
    reanimated: list[str] = []
    shrunk: list[str] = []
    granted: list[str] = []
    for mode_id in ordered_modes:
        mode = spec.mode_by_id(mode_id)
        legal_refs = legal_by_mode[mode_id]
        if not legal_refs:
            if mode.kind == MODAL_MODE_GRANT_KEYWORD_EOT and not choice.targets_for(mode_id):
                executed.append(mode_id)
            else:
                skipped.append(mode_id)
            continue
        executed.append(mode_id)
        if mode.kind == MODAL_MODE_LOSE_LIFE:
            target_player = legal_refs[0]
            if choice.declared_x > 0:
                applied = _apply_life_delta(
                    host,
                    event_id=f"{choice.event_id}:{mode_id}:{target_player}",
                    player=target_player,
                    delta=-choice.declared_x,
                    source_ref=choice.source_ref,
                    source_controller=choice.actor,
                    cause="effect",
                )
                life_lost += max(0, -applied)
        elif mode.kind == MODAL_MODE_REANIMATE_MV_LE_X:
            card = _find_card_by_ref(host, legal_refs[0])
            if card is not None and card.zone == "graveyard":
                moved = host.move_card(
                    card.object_id,
                    "battlefield",
                    controller=choice.actor,
                    putting_player=choice.actor,
                    reason=reason,
                    semantic_events=True,
                )
                reanimated.append(moved.ref)
        elif mode.kind == MODAL_MODE_SHRINK_EOT:
            card = _find_card_by_ref(host, legal_refs[0])
            if card is not None and card.zone == "battlefield":
                _apply_temporary_stats(
                    host,
                    actor=choice.actor,
                    card=card,
                    source_card=source_card,
                    power=-choice.declared_x,
                    toughness=-choice.declared_x,
                    reason=reason,
                )
                shrunk.append(card.ref)
        elif mode.kind == MODAL_MODE_GRANT_KEYWORD_EOT:
            assert mode.keyword is not None
            for ref in legal_refs:
                card = _find_card_by_ref(host, ref)
                if card is not None and card.zone == "battlefield":
                    _apply_temporary_keyword(
                        host,
                        actor=choice.actor,
                        card=card,
                        source_card=source_card,
                        keyword=mode.keyword,
                        reason=reason,
                    )
                    granted.append(card.ref)
    return SharedXModalResult(
        False,
        tuple(executed),
        tuple(skipped),
        life_lost,
        tuple(reanimated),
        tuple(shrunk),
        tuple(granted),
    )


# ---------------------------------------------------------------------------
# 2. Variable-sacrifice reanimation & graveyard-to-library-top self-return
#    (e.g. Champion of Stray Souls #205)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SacrificeXReanimateRequest:
    """Activated ability: tap + sacrifice X other creatures to return X target creature cards from your graveyard."""

    actor: str
    source_ref: str
    target_graveyard_refs: tuple[str, ...]
    sacrifice_refs: tuple[str, ...]
    mana_cost: Mapping[str, int] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise ValueError("actor must be a non-empty seat")
        if type(self.source_ref) is not str or not self.source_ref:
            raise ValueError("source_ref must be a non-empty card ref")
        if self.mana_cost is None:
            object.__setattr__(self, "mana_cost", {})
        if len(self.target_graveyard_refs) != len(self.sacrifice_refs):
            raise ValueError("target_graveyard_refs and sacrifice_refs must have equal length X")


@dataclass(frozen=True, slots=True)
class SacrificeXReanimateResult:
    sacrificed_refs: tuple[str, ...]
    reanimated_refs: tuple[str, ...]
    fizzled: bool


def validate_sacrifice_x_reanimate(host: Any, request: SacrificeXReanimateRequest) -> tuple[Any, tuple[Any, ...], tuple[Any, ...]]:
    """Validate targets FIRST (CR 601.2c/h), then source state and other-creature sacrifice cost."""

    _require_active_seat(host, request.actor, label="actor")
    source = _find_card_by_ref(host, request.source_ref)
    if source is None or source.zone != "battlefield" or source.controller != request.actor:
        raise GameRuleError("Source permanent must be on the battlefield under activator's control")
    if source.tapped:
        raise GameRuleError("Source permanent is already tapped")
    if _is_summoning_sick(host, source):
        raise GameRuleError("Source permanent cannot activate a tap ability while summoning sick")

    target_refs = _ensure_distinct_refs(request.target_graveyard_refs, label="target_graveyard_refs")
    sac_refs = _ensure_distinct_refs(request.sacrifice_refs, label="sacrifice_refs")
    if set(target_refs) & set(sac_refs):
        raise GameRuleError("Cannot target a creature being sacrificed to pay this ability's cost")

    targets: list[Any] = []
    for ref in target_refs:
        card = _find_card_by_ref(host, ref)
        if (
            card is None
            or card.zone != "graveyard"
            or card.owner != request.actor
            or not _card_is_type(host, card, "creature")
        ):
            raise GameRuleError(f"Illegal graveyard creature target: {ref!r}")
        targets.append(card)

    sacrifices: list[Any] = []
    for ref in sac_refs:
        card = _find_card_by_ref(host, ref)
        if card is None or card.zone != "battlefield" or card.controller != request.actor:
            raise GameRuleError(f"Illegal sacrifice permanent: {ref!r}")
        if card.object_id == source.object_id:
            raise GameRuleError("Cannot sacrifice the source permanent for 'other creatures' cost")
        if not _card_is_type(host, card, "creature"):
            raise GameRuleError(f"Sacrifice permanent must be a creature: {ref!r}")
        sacrifices.append(card)

    return source, tuple(targets), tuple(sacrifices)


def commit_sacrifice_x_reanimate_activation(
    host: Any,
    request: SacrificeXReanimateRequest,
    *,
    reason: str = "sacrifice_x_reanimate_cost",
) -> tuple[str, ...]:
    """Pay tap + sacrifice-X-other-creatures cost after validating targets."""

    source, _, sacrifices = validate_sacrifice_x_reanimate(host, request)
    source.tapped = True
    sacrificed_refs: list[str] = []
    for card in sacrifices:
        moved = host.move_card(
            card.object_id,
            "graveyard",
            reason=reason,
            semantic_events=True,
        )
        sacrificed_refs.append(moved.ref)
    host._log(
        request.actor,
        "ability.activate",
        f"Activated sacrifice-X reanimation on {source.ref} (X={len(sacrificed_refs)}).",
        {"source": source.ref, "x": len(sacrificed_refs), "sacrificed": sacrificed_refs},
        importance=1,
        changed_objects=[source.object_id],
    )
    return tuple(sacrificed_refs)


def resolve_sacrifice_x_reanimate(
    host: Any,
    request: SacrificeXReanimateRequest,
    *,
    sacrificed_refs: tuple[str, ...] = (),
    reason: str = "sacrifice_x_reanimate",
) -> SacrificeXReanimateResult:
    """Revalidate declared graveyard creature targets and return legal ones to battlefield."""

    _require_active_seat(host, request.actor, label="actor")
    if not request.target_graveyard_refs:
        return SacrificeXReanimateResult(sacrificed_refs, (), False)
    legal_targets: list[Any] = []
    for ref in request.target_graveyard_refs:
        card = _find_card_by_ref(host, ref)
        if (
            card is not None
            and card.zone == "graveyard"
            and card.owner == request.actor
            and _card_is_type(host, card, "creature")
        ):
            legal_targets.append(card)
    if not legal_targets:
        host._log(
            request.actor,
            "ability.fizzle",
            "Sacrifice-X reanimation fizzled because all targets became illegal.",
            {"source": request.source_ref, "reason": reason},
            importance=2,
        )
        return SacrificeXReanimateResult(sacrificed_refs, (), True)
    reanimated: list[str] = []
    for card in legal_targets:
        moved = host.move_card(
            card.object_id,
            "battlefield",
            controller=request.actor,
            putting_player=request.actor,
            reason=reason,
            semantic_events=True,
        )
        reanimated.append(moved.ref)
    return SacrificeXReanimateResult(sacrificed_refs, tuple(reanimated), False)


@dataclass(frozen=True, slots=True)
class GraveyardSelfToLibraryTopRequest:
    """Activated graveyard ability returning the exact source card to top of owner's library."""

    actor: str
    source_ref: str
    expected_logical_object_id: str | None = None


@dataclass(frozen=True, slots=True)
class GraveyardSelfToLibraryTopResult:
    moved: bool
    library_top_ref: str | None


def validate_graveyard_self_to_library_top(host: Any, request: GraveyardSelfToLibraryTopRequest) -> Any:
    _require_active_seat(host, request.actor, label="actor")
    card = _find_card_by_ref(host, request.source_ref)
    if card is None or card.zone != "graveyard":
        raise GameRuleError("Self-return ability can only be activated while the card is in a graveyard")
    if card.owner != request.actor:
        raise GameRuleError("Only the card's owner may activate its graveyard self-return ability")
    if request.expected_logical_object_id is not None and card.logical_object_id != request.expected_logical_object_id:
        raise GameRuleError("Graveyard card incarnation changed before activation")
    return card


def resolve_graveyard_self_to_library_top(
    host: Any,
    request: GraveyardSelfToLibraryTopRequest,
    *,
    reason: str = "graveyard_self_to_library_top",
) -> GraveyardSelfToLibraryTopResult:
    """Move the exact graveyard incarnation to the top of its owner's library (CR 400.7)."""

    _require_active_seat(host, request.actor, label="actor")
    card = _find_card_by_ref(host, request.source_ref)
    if (
        card is None
        or card.zone != "graveyard"
        or card.owner != request.actor
        or (
            request.expected_logical_object_id is not None
            and card.logical_object_id != request.expected_logical_object_id
        )
    ):
        return GraveyardSelfToLibraryTopResult(False, None)
    moved = host.move_card(
        card.object_id,
        "library",
        position="top",
        reason=reason,
        semantic_events=True,
    )
    host._log(
        request.actor,
        "library.top",
        f"{request.actor} put {moved.ref} from graveyard on top of their library.",
        {"object": moved.ref, "origin": "graveyard", "position": "top", "reason": reason},
        importance=1,
        changed_objects=[moved.object_id],
    )
    return GraveyardSelfToLibraryTopResult(True, moved.ref)


# ---------------------------------------------------------------------------
# 3. Opponent-graveyard exile + conditional flip & any-graveyard reanimation
#    (e.g. Nezumi Graverobber // Nighteyes the Desecrator #225)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class GraveyardExileConditionalFlipRequest:
    """Exile target card from an opponent's graveyard; if that graveyard is now empty, flip source."""

    actor: str
    source_ref: str
    target_card_ref: str
    expected_logical_object_id: str | None = None


@dataclass(frozen=True, slots=True)
class GraveyardExileConditionalFlipResult:
    exiled_ref: str | None
    opponent_seat: str | None
    flipped: bool
    fizzled: bool


def validate_graveyard_exile_conditional_flip(
    host: Any, request: GraveyardExileConditionalFlipRequest
) -> tuple[Any, Any]:
    _require_active_seat(host, request.actor, label="actor")
    source = _find_card_by_ref(host, request.source_ref)
    if source is None or source.zone != "battlefield" or source.controller != request.actor:
        raise GameRuleError("Source permanent must be on the battlefield under activator's control")
    if current_flipped_status(host, source):
        raise GameRuleError("Source permanent is already flipped")
    if request.expected_logical_object_id is not None and source.logical_object_id != request.expected_logical_object_id:
        raise GameRuleError("Source incarnation changed")
    target = _find_card_by_ref(host, request.target_card_ref)
    if target is None or not _opponent_graveyard_owner(host, request.actor, target):
        raise GameRuleError("Target must be a card in an opponent's graveyard")
    return source, target


def resolve_graveyard_exile_conditional_flip(
    host: Any,
    request: GraveyardExileConditionalFlipRequest,
    *,
    reason: str = "graveyard_exile_conditional_flip",
) -> GraveyardExileConditionalFlipResult:
    """Exile the targeted opponent graveyard card; flip source iff that graveyard is now empty."""

    _require_active_seat(host, request.actor, label="actor")
    target = _find_card_by_ref(host, request.target_card_ref)
    if target is None or not _opponent_graveyard_owner(host, request.actor, target):
        # CR 608.2b: if the sole target is illegal on resolution, fizzle and do NOT flip.
        return GraveyardExileConditionalFlipResult(None, None, False, True)
    opponent_seat = target.owner
    moved = host.move_card(
        target.object_id,
        "exile",
        reason=reason,
        semantic_events=True,
    )
    remaining_in_that_gy = host.state.players[opponent_seat].zones["graveyard"]
    flipped = False
    if not remaining_in_that_gy:
        source = _find_card_by_ref(host, request.source_ref)
        incarnation = (
            request.expected_logical_object_id
            if request.expected_logical_object_id is not None
            else (source.logical_object_id if source is not None else "")
        )
        if source is not None and source.zone == "battlefield" and not current_flipped_status(host, source):
            intent = FlipSourcePermanentIntent(
                request.actor,
                source.object_id,
                incarnation,
                source.ref,
                reason,
            )
            flipped = commit_source_flip(host, intent) is not None
    return GraveyardExileConditionalFlipResult(moved.ref, opponent_seat, flipped, False)


@dataclass(frozen=True, slots=True)
class AnyGraveyardReanimateRequest:
    """Reanimate target creature card from ANY graveyard onto the battlefield under activator's control."""

    actor: str
    source_ref: str
    target_card_ref: str
    requires_flipped: bool = True


@dataclass(frozen=True, slots=True)
class AnyGraveyardReanimateResult:
    reanimated_ref: str | None
    controller: str | None
    fizzled: bool


def validate_any_graveyard_reanimate(host: Any, request: AnyGraveyardReanimateRequest) -> tuple[Any, Any]:
    _require_active_seat(host, request.actor, label="actor")
    source = _find_card_by_ref(host, request.source_ref)
    if source is None or source.zone != "battlefield" or source.controller != request.actor:
        raise GameRuleError("Source permanent must be on the battlefield under activator's control")
    if request.requires_flipped and not current_flipped_status(host, source):
        raise GameRuleError("Source permanent must be flipped to activate this ability")
    target = _find_card_by_ref(host, request.target_card_ref)
    if target is None or target.zone != "graveyard" or not _card_is_type(host, target, "creature"):
        raise GameRuleError("Target must be a creature card in a graveyard")
    return source, target


def resolve_any_graveyard_reanimate(
    host: Any,
    request: AnyGraveyardReanimateRequest,
    *,
    reason: str = "any_graveyard_reanimate",
) -> AnyGraveyardReanimateResult:
    _require_active_seat(host, request.actor, label="actor")
    target = _find_card_by_ref(host, request.target_card_ref)
    if target is None or target.zone != "graveyard" or not _card_is_type(host, target, "creature"):
        return AnyGraveyardReanimateResult(None, None, True)
    moved = host.move_card(
        target.object_id,
        "battlefield",
        controller=request.actor,
        putting_player=request.actor,
        reason=reason,
        semantic_events=True,
    )
    return AnyGraveyardReanimateResult(moved.ref, moved.controller, False)


# ---------------------------------------------------------------------------
# 4. Targeted-player commander return to command zone (e.g. Leadership Vacuum #210)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PlayerCommanderReturnRequest:
    """Target player returns each commander they control to its owner's command zone, then caster draws."""

    actor: str
    target_player: str
    draw_count: int = 1


@dataclass(frozen=True, slots=True)
class PlayerCommanderReturnResult:
    fizzled: bool
    returned_refs: tuple[str, ...]
    drawn_refs: tuple[str, ...]


def validate_player_commander_return(
    host: Any,
    request: PlayerCommanderReturnRequest,
    *,
    hexproof_seats: frozenset[str] = frozenset(),
    shroud_seats: frozenset[str] = frozenset(),
) -> str:
    _require_active_seat(host, request.actor, label="actor")
    if type(request.draw_count) is not int or request.draw_count < 0:
        raise GameRuleError("draw_count must be a non-negative integer")
    if not _player_target_is_legal(
        host,
        request.actor,
        request.target_player,
        hexproof_seats=hexproof_seats,
        shroud_seats=shroud_seats,
    ):
        raise GameRuleError(f"Illegal player target: {request.target_player!r}")
    return request.target_player


def resolve_player_commander_return(
    host: Any,
    request: PlayerCommanderReturnRequest,
    *,
    reason: str = "player_commander_return",
    hexproof_seats: frozenset[str] = frozenset(),
    shroud_seats: frozenset[str] = frozenset(),
) -> PlayerCommanderReturnResult:
    """Return every commander controlled by target player to its owner's command zone without raising tax.

    Per rulings: targets the player (so commander hexproof/protection does not protect it), and the
    caster still draws even if the target player controls zero commanders.
    """

    _require_active_seat(host, request.actor, label="actor")
    if not _player_target_is_legal(
        host,
        request.actor,
        request.target_player,
        hexproof_seats=hexproof_seats,
        shroud_seats=shroud_seats,
    ):
        return PlayerCommanderReturnResult(True, (), ())

    commanders = sorted(
        (
            card
            for card in host.state.cards.values()
            if card.zone == "battlefield"
            and card.controller == request.target_player
            and card.is_commander
            and not card.phased_out
        ),
        key=lambda c: c.ref,
    )
    returned: list[str] = []
    for card in commanders:
        # CR 400.3: returning to command zone always returns to owner's command zone.
        # Commander cast ledger / tax is NOT incremented here because this is not a cast.
        moved = host.move_card(
            card.object_id,
            "command",
            reason=reason,
            semantic_events=True,
        )
        returned.append(moved.ref)

    drawn: tuple[str, ...] = ()
    if request.draw_count > 0:
        drawn = tuple(
            host.draw(request.actor, request.draw_count, reason=reason, private=True)
        )
    host._log(
        request.actor,
        "commander.return_command_zone",
        f"{request.target_player} returned {len(returned)} commander(s) to the command zone.",
        {
            "target_player": request.target_player,
            "returned": returned,
            "draw_count": request.draw_count,
            "reason": reason,
        },
        importance=2,
    )
    return PlayerCommanderReturnResult(False, tuple(returned), drawn)


# ---------------------------------------------------------------------------
# 5. Counter-cost activated utility & state-triggered threshold exile
#    (e.g. Mazemind Tome #211)
# ---------------------------------------------------------------------------

DEFAULT_PAGE_COUNTER = "page"


def _pay_tap_and_put_counter(
    host: Any,
    *,
    actor: str,
    source_ref: str,
    counter_name: str,
) -> tuple[Any, int]:
    _require_active_seat(host, actor, label="actor")
    source = _find_card_by_ref(host, source_ref)
    if source is None or source.zone != "battlefield" or source.controller != actor:
        raise GameRuleError("Source artifact must be on the battlefield under activator's control")
    if source.tapped:
        raise GameRuleError("Source artifact is already tapped")
    source.tapped = True
    try:
        plan = plan_counter_changes(
            host,
            (
                CounterChange(
                    subject_kind="permanent",
                    subject_id=source.object_id,
                    counter_name=counter_name,
                    amount=1,
                    expected_zone="battlefield",
                    expected_logical_object_id=source.logical_object_id,
                ),
            ),
        )
        transitions = commit_counter_changes(host, plan)
    except CounterStateError as exc:
        raise GameRuleError(str(exc)) from exc
    after = transitions[0].after if transitions else source.counters.get(counter_name, 0)
    return source, after


def activate_counter_cost_scry(
    host: Any,
    *,
    actor: str,
    source_ref: str,
    put_on_bottom: bool,
    counter_name: str = DEFAULT_PAGE_COUNTER,
    reason: str = "counter_cost_scry",
) -> tuple[int, tuple[str, ...]]:
    """Pay {T}, put a counter on source, then Scry 1 privately for activator."""

    _, count = _pay_tap_and_put_counter(host, actor=actor, source_ref=source_ref, counter_name=counter_name)
    library = host.state.players[actor].zones["library"]
    if not library:
        arrangement = ScryArrangement((), (), ())
    else:
        top_card = host.state.cards[library[-1]]
        if put_on_bottom:
            arrangement = ScryArrangement((top_card.ref,), (), (top_card.ref,))
        else:
            arrangement = ScryArrangement((top_card.ref,), (top_card.ref,), ())
    try:
        looked = commit_scry_arrangement(
            host,
            actor=actor,
            player=actor,
            arrangement=arrangement,
            reason=reason,
            requested_count=1,
        )
    except ScryError as exc:
        raise GameRuleError(str(exc)) from exc
    return count, looked


def activate_counter_cost_draw(
    host: Any,
    *,
    actor: str,
    source_ref: str,
    counter_name: str = DEFAULT_PAGE_COUNTER,
    draw_count: int = 1,
    reason: str = "counter_cost_draw",
) -> tuple[int, tuple[str, ...]]:
    """Pay {T}, put a counter on source, then draw card(s) privately for activator."""

    _, count = _pay_tap_and_put_counter(host, actor=actor, source_ref=source_ref, counter_name=counter_name)
    drawn = tuple(host.draw(actor, draw_count, reason=reason, private=True))
    return count, drawn


@dataclass(frozen=True, slots=True)
class StateCounterThresholdExileTrigger:
    """CR 603.8 state trigger: when source has >= threshold counters, exile it; if you do, gain life."""

    actor: str
    source_ref: str
    expected_logical_object_id: str
    counter_name: str = DEFAULT_PAGE_COUNTER
    threshold: int = 4
    life_gain: int = 4
    event_id: str = "counter_threshold_exile"


@dataclass(frozen=True, slots=True)
class StateCounterThresholdExileResult:
    exiled: bool
    life_gained: int


def should_trigger_counter_threshold(
    host: Any,
    *,
    source_ref: str,
    counter_name: str = DEFAULT_PAGE_COUNTER,
    threshold: int = 4,
    active_trigger_incarnations: frozenset[tuple[str, str]] = frozenset(),
) -> bool:
    """CR 603.8: trigger iff on battlefield, counters >= threshold, and no live instance is already stacked."""

    card = _find_card_by_ref(host, source_ref)
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    if (card.object_id, card.logical_object_id) in active_trigger_incarnations:
        return False
    return int(card.counters.get(counter_name, 0)) >= threshold


def resolve_counter_threshold_exile_and_gain_life(
    host: Any,
    trigger: StateCounterThresholdExileTrigger,
    *,
    reason: str = "counter_threshold_exile",
) -> StateCounterThresholdExileResult:
    """Exile the original battlefield incarnation; gain life ONLY if it was actually exiled."""

    _require_active_seat(host, trigger.actor, label="actor")
    card = _find_card_by_ref(host, trigger.source_ref)
    if (
        card is None
        or card.zone != "battlefield"
        or card.logical_object_id != trigger.expected_logical_object_id
    ):
        # Ruling: if the artifact left the battlefield while on the stack, do not exile and do not gain life.
        return StateCounterThresholdExileResult(False, 0)
    moved = host.move_card(
        card.object_id,
        "exile",
        reason=reason,
        semantic_events=True,
    )
    if moved.zone != "exile":
        return StateCounterThresholdExileResult(False, 0)
    gained = _apply_life_delta(
        host,
        event_id=f"{trigger.event_id}:{card.object_id}",
        player=trigger.actor,
        delta=trigger.life_gain,
        source_ref=trigger.source_ref,
        source_controller=trigger.actor,
        cause="effect",
    )
    return StateCounterThresholdExileResult(True, max(0, gained))


# ---------------------------------------------------------------------------
# 6. Sequential creature + attached Aura/Equipment graveyard reanimation
#    (e.g. Unfinished Business #219)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AttachedGraveyardReanimateRequest:
    """Return target creature card from your graveyard, then up to max_attachments Auras/Equipment attached to it."""

    actor: str
    creature_ref: str
    attachment_refs: tuple[str, ...] = ()
    max_attachments: int = 2

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise ValueError("actor must be a non-empty seat")
        if type(self.creature_ref) is not str or not self.creature_ref:
            raise ValueError("creature_ref must be a non-empty card ref")
        if type(self.max_attachments) is not int or self.max_attachments < 0:
            raise ValueError("max_attachments must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class AttachedGraveyardReanimateResult:
    fizzled: bool
    reanimated_creature_ref: str | None
    attached_refs: tuple[str, ...]
    unattached_equipment_refs: tuple[str, ...]
    remaining_aura_refs: tuple[str, ...]


def _is_aura_or_equipment(host: Any, card: Any) -> tuple[bool, bool]:
    return _card_is_subtype(host, card, "aura"), _card_is_subtype(host, card, "equipment")


def validate_attached_graveyard_reanimate(
    host: Any, request: AttachedGraveyardReanimateRequest
) -> tuple[Any, tuple[Any, ...]]:
    """Validate declared targets in caster's graveyard before resolving."""

    _require_active_seat(host, request.actor, label="actor")
    att_refs = _ensure_distinct_refs(request.attachment_refs, label="attachment_refs")
    if len(att_refs) > request.max_attachments:
        raise GameRuleError(
            f"At most {request.max_attachments} Aura/Equipment targets allowed; got {len(att_refs)}"
        )
    if request.creature_ref in att_refs:
        raise GameRuleError("Creature target and attachment targets must be distinct cards")

    creature = _find_card_by_ref(host, request.creature_ref)
    if (
        creature is None
        or creature.zone != "graveyard"
        or creature.owner != request.actor
        or not _card_is_type(host, creature, "creature")
    ):
        raise GameRuleError(f"Illegal creature target in graveyard: {request.creature_ref!r}")

    attachments: list[Any] = []
    for ref in att_refs:
        card = _find_card_by_ref(host, ref)
        if card is None or card.zone != "graveyard" or card.owner != request.actor:
            raise GameRuleError(f"Attachment target must be in caster's graveyard: {ref!r}")
        is_aura, is_equipment = _is_aura_or_equipment(host, card)
        if not (is_aura or is_equipment):
            raise GameRuleError(f"Target must be an Aura or Equipment card: {ref!r}")
        attachments.append(card)
    return creature, tuple(attachments)


def resolve_attached_graveyard_reanimate(
    host: Any,
    request: AttachedGraveyardReanimateRequest,
    *,
    reason: str = "attached_graveyard_reanimate",
) -> AttachedGraveyardReanimateResult:
    """Resolve sequential reanimation: creature first, then Auras (stay if illegal) & Equipment (unattached if illegal)."""

    _require_active_seat(host, request.actor, label="actor")
    creature = _find_card_by_ref(host, request.creature_ref)
    creature_legal = (
        creature is not None
        and creature.zone == "graveyard"
        and creature.owner == request.actor
        and _card_is_type(host, creature, "creature")
    )
    legal_attachments: list[Any] = []
    for ref in request.attachment_refs:
        card = _find_card_by_ref(host, ref)
        if card is not None and card.zone == "graveyard" and card.owner == request.actor:
            is_aura, is_equipment = _is_aura_or_equipment(host, card)
            if is_aura or is_equipment:
                legal_attachments.append(card)

    if not creature_legal and not legal_attachments:
        return AttachedGraveyardReanimateResult(True, None, (), (), ())

    returned_creature = None
    if creature_legal and creature is not None:
        returned_creature = host.move_card(
            creature.object_id,
            "battlefield",
            controller=request.actor,
            putting_player=request.actor,
            reason=reason,
            semantic_events=True,
        )
        if returned_creature.zone != "battlefield":
            returned_creature = None

    attached_refs: list[str] = []
    unattached_equipment_refs: list[str] = []
    remaining_aura_refs: list[str] = []

    for att in legal_attachments:
        is_aura, is_equipment = _is_aura_or_equipment(host, att)
        if is_aura:
            if returned_creature is not None and _aura_can_enchant_creature(host, att, returned_creature):
                move_kwargs: dict[str, Any] = {
                    "controller": request.actor,
                    "putting_player": request.actor,
                    "reason": reason,
                    "semantic_events": True,
                }
                if compiled_enchant_specs(host, att):
                    move_kwargs["aura_target_ref"] = returned_creature.ref
                moved = host.move_card(att.object_id, "battlefield", **move_kwargs)
                if moved.zone == "battlefield" and moved.attached_to != returned_creature.object_id:
                    attach_objects(
                        host.state.cards,
                        moved,
                        returned_creature,
                        source_timestamp=host._next_zone_timestamp(),
                        players=host.state.players,
                    )
                attached_refs.append(moved.ref)
            else:
                # Per oracle reminder: Auras that can't enchant that creature remain in graveyard.
                remaining_aura_refs.append(att.ref)
        elif is_equipment:
            can_attach = returned_creature is not None and _equipment_can_attach_to_creature(
                host, att, returned_creature
            )
            moved = host.move_card(
                att.object_id,
                "battlefield",
                controller=request.actor,
                putting_player=request.actor,
                reason=reason,
                semantic_events=True,
            )
            if moved.zone == "battlefield" and can_attach and returned_creature is not None:
                attach_objects(
                    host.state.cards,
                    moved,
                    returned_creature,
                    source_timestamp=host._next_zone_timestamp(),
                    players=host.state.players,
                )
                attached_refs.append(moved.ref)
            else:
                # Per ruling: Equipment that can't legally attach enters the battlefield unattached.
                unattached_equipment_refs.append(moved.ref)

    return AttachedGraveyardReanimateResult(
        False,
        returned_creature.ref if returned_creature is not None else None,
        tuple(attached_refs),
        tuple(unattached_equipment_refs),
        tuple(remaining_aura_refs),
    )


__all__ = [
    "AnyGraveyardReanimateRequest",
    "AnyGraveyardReanimateResult",
    "AttachedGraveyardReanimateRequest",
    "AttachedGraveyardReanimateResult",
    "DEFAULT_PAGE_COUNTER",
    "GraveyardExileConditionalFlipRequest",
    "GraveyardExileConditionalFlipResult",
    "GraveyardSelfToLibraryTopRequest",
    "GraveyardSelfToLibraryTopResult",
    "MODAL_MODE_GRANT_KEYWORD_EOT",
    "MODAL_MODE_LOSE_LIFE",
    "MODAL_MODE_REANIMATE_MV_LE_X",
    "MODAL_MODE_SHRINK_EOT",
    "PlayerCommanderReturnRequest",
    "PlayerCommanderReturnResult",
    "SacrificeXReanimateRequest",
    "SacrificeXReanimateResult",
    "SharedXModalChoice",
    "SharedXModalMode",
    "SharedXModalResult",
    "SharedXModalSpec",
    "StateCounterThresholdExileResult",
    "StateCounterThresholdExileTrigger",
    "activate_counter_cost_draw",
    "activate_counter_cost_scry",
    "commit_sacrifice_x_reanimate_activation",
    "profane_style_shared_x_modal_spec",
    "resolve_any_graveyard_reanimate",
    "resolve_attached_graveyard_reanimate",
    "resolve_counter_threshold_exile_and_gain_life",
    "resolve_graveyard_exile_conditional_flip",
    "resolve_graveyard_self_to_library_top",
    "resolve_player_commander_return",
    "resolve_sacrifice_x_reanimate",
    "resolve_shared_x_modal",
    "should_trigger_counter_threshold",
    "validate_any_graveyard_reanimate",
    "validate_attached_graveyard_reanimate",
    "validate_graveyard_exile_conditional_flip",
    "validate_graveyard_self_to_library_top",
    "validate_player_commander_return",
    "validate_sacrifice_x_reanimate",
    "validate_shared_x_modal_choice",
]
