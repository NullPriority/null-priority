"""Isolated P2 shared-mechanic module for Deathtouch saboteurs & copy engines.

Family ``p2-deathtouch`` covers six cards without modifying forbidden core
files (``engine.py``, ``oracle_ir.py``, ``casting/commit.py``, capability
registries, or conformance reviews):

1. Damia, Sage of Stone (eb7ae3e8-0489-4f3a-8343-7e7ec2fe3f01)
   - Deathtouch (CR 702.2 via ``quorune.combat``)
   - Skip your draw step (CR 504 / 614.10a)
   - Intervening-if beginning-of-upkeep hand refill to 7 cards (CR 503.1a /
     603.4), aligned with ``quorune.rules.controller_step_hand_refill.UPKEEP_HAND_REFILL``
   - NOTE: already compiles ``exact`` under the default capability registry.
2. Liliana's Reaver (97332d4e-a55c-4e4f-9040-bf426a7c8e39)
   - Deathtouch (CR 702.2 via ``quorune.combat``)
   - Combat-damage-to-player trigger: damaged player discards a card and
     controller creates a tapped 2/2 black Zombie creature token (even if the
     damaged player's hand is empty; ruling 2013-07-01)
   - NOTE: already compiles ``exact`` under the default capability registry.
3. Shadow, Mysterious Assassin (13ca49a2-8a78-4be4-976a-b684086864bb)
   - Deathtouch (CR 702.2)
   - Throw — Combat-damage-to-player trigger: optionally sacrifice another
     nonland permanent; if you do, draw two cards and each opponent loses life
     equal to the sacrificed permanent's last-known mana value (``{X}`` = 0;
     ruling 2025-06-06).
4. Silas Renn, Seeker Adept (0dc78b1e-581e-4f28-bf35-e2082553d6a9)
   - Deathtouch (CR 702.2) and Partner (CR 702.124)
   - Combat-damage-to-player trigger: target an artifact card in your
     graveyard; you may cast that card this turn (normal timing, persists if
     Silas Renn leaves the battlefield, single-use per incarnation, cannot play
     lands; ruling 2020-11-10).
5. Anhelo, the Painter (d3c3f293-6790-4dce-900a-8af0464c2572)
   - Deathtouch (CR 702.2)
   - Static grant: the first instant or sorcery spell you cast each turn has
     casualty 2 (CR 702.153a via ``quorune.casualty_model.FixedCasualtySpec``).
     At most one creature (power >= 2) sacrificed, at most one copy placed on
     top of the stack (resolves before original, not cast; ruling 2022-04-29).
6. Ashnod the Uncaring (dcd5ab1b-adc5-486e-a1e0-636af6ee9470)
   - Deathtouch (CR 702.2)
   - Trigger: when you activate a non-mana ability of an artifact or creature
     and one or more permanents were sacrificed directly to pay its cost, you
     may copy that ability once and choose new targets. Sacrificing an artifact
     for mana does not count (ruling 2022-10-14).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
import hashlib
import json
from typing import Any

from ..casualty_model import FixedCasualtySpec
from ..combat import DEATHTOUCH, normalized_keywords
from ..errors import GameRuleError
from .controller_step_hand_refill import UPKEEP_HAND_REFILL

# ---------------------------------------------------------------------------
# Family / Card Metadata Constants
# ---------------------------------------------------------------------------

FAMILY_ID = "p2-deathtouch"

DAMIA_ORACLE_ID = "eb7ae3e8-0489-4f3a-8343-7e7ec2fe3f01"
LILIANAS_REAVER_ORACLE_ID = "97332d4e-a55c-4e4f-9040-bf426a7c8e39"
SHADOW_ORACLE_ID = "13ca49a2-8a78-4be4-976a-b684086864bb"
SILAS_RENN_ORACLE_ID = "0dc78b1e-581e-4f28-bf35-e2082553d6a9"
ANHELO_ORACLE_ID = "d3c3f293-6790-4dce-900a-8af0464c2572"
ASHNOD_ORACLE_ID = "dcd5ab1b-adc5-486e-a1e0-636af6ee9470"

CAPABILITY_DAMIA_UPKEEP_REFILL = UPKEEP_HAND_REFILL.capability
CAPABILITY_SHADOW_THROW = "combat.damage.player_optional_sacrifice_nonland_draw_mv_loss"
CAPABILITY_SILAS_GRAVEYARD_ARTIFACT_CAST = "combat.damage.player_target_graveyard_artifact_cast_turn"
CAPABILITY_ANHELO_FIRST_SPELL_CASUALTY = "casting.grant.first_instant_sorcery_casualty_fixed"
CAPABILITY_ASHNOD_SACRIFICE_ABILITY_COPY = "trigger.copy.activated_ability_with_permanent_sacrifice"

FAMILY_ORACLE_IDS: dict[str, str] = {
    "Damia, Sage of Stone": DAMIA_ORACLE_ID,
    "Liliana's Reaver": LILIANAS_REAVER_ORACLE_ID,
    "Shadow, Mysterious Assassin": SHADOW_ORACLE_ID,
    "Silas Renn, Seeker Adept": SILAS_RENN_ORACLE_ID,
    "Anhelo, the Painter": ANHELO_ORACLE_ID,
    "Ashnod the Uncaring": ASHNOD_ORACLE_ID,
}

DAMIA_HAND_REFILL_LIMIT = 7
SHADOW_DRAW_COUNT = 2
ANHELO_CASUALTY_POWER_MIN = 2
ANHELO_CASUALTY_SPEC = FixedCasualtySpec("front:anhelo:casualty:2", ANHELO_CASUALTY_POWER_MIN)

REAVER_ZOMBIE_TOKEN_PROFILE = "zombie_2_2_black_tapped_v1"

# ---------------------------------------------------------------------------
# Canonical Serialization, APNAP, and Deathtouch Saboteur Helpers
# ---------------------------------------------------------------------------


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def replay_digest(events: Sequence[Mapping[str, Any]], state_snapshot: Mapping[str, Any]) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    payload = _canonical_json({"events": list(events), "state": dict(state_snapshot)})
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def apnap_order(
    active_seats: Sequence[str],
    active_player: str,
    eliminated: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return active non-eliminated seats starting at ``active_player`` in turn order."""
    eliminated_set = set(eliminated)
    seats = [seat for seat in active_seats if seat not in eliminated_set]
    if not seats:
        return ()
    if active_player in seats:
        idx = seats.index(active_player)
        return tuple(seats[idx:] + seats[:idx])
    return tuple(seats)


def _normalized_types(card: Mapping[str, Any]) -> frozenset[str]:
    raw_types = card.get("card_types", card.get("types", ()))
    if isinstance(raw_types, str):
        return frozenset(part.strip().lower() for part in raw_types.split() if part.strip())
    return frozenset(str(part).strip().lower() for part in raw_types if str(part).strip())


def has_deathtouch(permanent: Mapping[str, Any]) -> bool:
    """Return whether ``permanent`` has Deathtouch via ``quorune.combat``."""
    return DEATHTOUCH in normalized_keywords(permanent.get("keywords", ()))


def is_combat_damage_to_player_hit(event: Mapping[str, Any]) -> bool:
    """Return whether ``event`` represents positive combat damage dealt to a player."""
    amount = int(event.get("damage_amount", 0))
    return (
        bool(event.get("is_combat_damage", False))
        and amount > 0
        and event.get("target_kind") == "player"
        and bool(event.get("target_player"))
    )


def is_deathtouch_saboteur_hit(permanent: Mapping[str, Any], event: Mapping[str, Any]) -> bool:
    """Return whether a Deathtouch creature dealt positive combat damage to a player."""
    return has_deathtouch(permanent) and is_combat_damage_to_player_hit(event)


# ---------------------------------------------------------------------------
# 1. Damia, Sage of Stone (exact in base; typed contract helpers)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DamiaUpkeepDecision:
    should_trigger: bool
    hand_size_at_check: int
    limit: int
    cards_to_draw: int = 0
    draw_multiplier: int = 1
    skip_draw_step: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "should_trigger": self.should_trigger,
            "hand_size_at_check": self.hand_size_at_check,
            "limit": self.limit,
            "cards_to_draw": self.cards_to_draw,
            "draw_multiplier": self.draw_multiplier,
            "skip_draw_step": self.skip_draw_step,
        }


def damia_skips_draw_step(permanent_on_battlefield: bool) -> bool:
    """Return whether Damia's static replacement skips her controller's draw step."""
    return bool(permanent_on_battlefield)


def evaluate_damia_upkeep_trigger(
    hand_size: int,
    *,
    limit: int = DAMIA_HAND_REFILL_LIMIT,
) -> DamiaUpkeepDecision:
    """Evaluate Damia's intervening-if trigger condition at beginning of upkeep."""
    if hand_size < 0:
        raise GameRuleError("Hand size cannot be negative")
    if limit < 1:
        raise GameRuleError("Hand refill limit must be positive")
    should_trigger = hand_size < limit
    return DamiaUpkeepDecision(
        should_trigger=should_trigger,
        hand_size_at_check=hand_size,
        limit=limit,
        cards_to_draw=0,
    )


def resolve_damia_upkeep_refill(
    hand_size_at_resolution: int,
    *,
    limit: int = DAMIA_HAND_REFILL_LIMIT,
    draw_multiplier: int = 1,
) -> DamiaUpkeepDecision:
    """Resolve Damia's upkeep trigger, re-checking hand size (CR 603.4 / 2011-09-22)."""
    if hand_size_at_resolution < 0:
        raise GameRuleError("Hand size cannot be negative")
    if draw_multiplier < 0:
        raise GameRuleError("Draw multiplier cannot be negative")
    base_draw = max(0, limit - hand_size_at_resolution)
    return DamiaUpkeepDecision(
        should_trigger=base_draw > 0,
        hand_size_at_check=hand_size_at_resolution,
        limit=limit,
        cards_to_draw=base_draw * draw_multiplier,
        draw_multiplier=draw_multiplier,
    )


# ---------------------------------------------------------------------------
# 2. Liliana's Reaver (exact in base; typed contract helpers)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ReaverTriggerResult:
    source_object_id: str
    controller: str
    damaged_player: str
    discarded_card_id: str | None
    created_token_profile: str
    token_tapped: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_object_id": self.source_object_id,
            "controller": self.controller,
            "damaged_player": self.damaged_player,
            "discarded_card_id": self.discarded_card_id,
            "created_token_profile": self.created_token_profile,
            "token_tapped": self.token_tapped,
        }


def resolve_reaver_combat_damage_trigger(
    *,
    source_object_id: str,
    controller: str,
    damaged_player: str,
    damaged_player_hand: Sequence[str],
    chosen_discard_id: str | None = None,
) -> ReaverTriggerResult:
    """Resolve Liliana's Reaver combat-damage-to-player trigger.

    If ``damaged_player_hand`` is empty, no card is discarded and the tapped
    2/2 black Zombie creature token is still created (ruling 2013-07-01).
    """
    discarded: str | None = None
    if damaged_player_hand:
        if chosen_discard_id is None:
            discarded = damaged_player_hand[0]
        elif chosen_discard_id not in damaged_player_hand:
            raise GameRuleError(
                f"Chosen discard {chosen_discard_id!r} is not in {damaged_player!r}'s hand"
            )
        else:
            discarded = chosen_discard_id
    elif chosen_discard_id is not None:
        raise GameRuleError(
            f"Cannot discard {chosen_discard_id!r} from empty hand for {damaged_player!r}"
        )

    return ReaverTriggerResult(
        source_object_id=source_object_id,
        controller=controller,
        damaged_player=damaged_player,
        discarded_card_id=discarded,
        created_token_profile=REAVER_ZOMBIE_TOKEN_PROFILE,
        token_tapped=True,
    )


# ---------------------------------------------------------------------------
# 3. Shadow, Mysterious Assassin — Throw
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShadowThrowResult:
    source_object_id: str
    controller: str
    did_sacrifice: bool
    sacrificed_object_id: str | None
    sacrificed_mana_value: int
    cards_drawn: int
    opponent_life_loss: tuple[tuple[str, int], ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_object_id": self.source_object_id,
            "controller": self.controller,
            "did_sacrifice": self.did_sacrifice,
            "sacrificed_object_id": self.sacrificed_object_id,
            "sacrificed_mana_value": self.sacrificed_mana_value,
            "cards_drawn": self.cards_drawn,
            "opponent_life_loss": [
                {"player": seat, "amount": amount} for seat, amount in self.opponent_life_loss
            ],
        }


def shadow_sacrifice_candidates(
    permanents: Sequence[Mapping[str, Any]],
    *,
    controller: str,
    source_object_id: str,
) -> tuple[str, ...]:
    """Return IDs of other nonland permanents controlled by ``controller``."""
    eligible: list[str] = []
    for perm in permanents:
        object_id = perm.get("object_id")
        if not object_id or object_id == source_object_id:
            continue
        if perm.get("controller") != controller:
            continue
        if perm.get("zone", "battlefield") != "battlefield":
            continue
        if "land" in _normalized_types(perm):
            continue
        eligible.append(str(object_id))
    return tuple(eligible)


def _last_known_mana_value(permanent: Mapping[str, Any]) -> int:
    """Compute battlefield LKI mana value where ``{X}`` counts as 0 (ruling 2025-06-06)."""
    if "lki_mana_value" in permanent and permanent["lki_mana_value"] is not None:
        return max(0, int(permanent["lki_mana_value"]))
    if "mana_value" in permanent and permanent["mana_value"] is not None:
        return max(0, int(permanent["mana_value"]))
    return 0


def resolve_shadow_throw_trigger(
    *,
    source_object_id: str,
    controller: str,
    active_seats: Sequence[str],
    active_player: str,
    sacrificed_permanent: Mapping[str, Any] | None = None,
    eliminated: Iterable[str] = (),
) -> ShadowThrowResult:
    """Resolve Shadow, Mysterious Assassin's Throw trigger."""
    if sacrificed_permanent is None:
        return ShadowThrowResult(
            source_object_id=source_object_id,
            controller=controller,
            did_sacrifice=False,
            sacrificed_object_id=None,
            sacrificed_mana_value=0,
            cards_drawn=0,
            opponent_life_loss=(),
        )

    object_id = sacrificed_permanent.get("object_id")
    if not object_id or object_id == source_object_id:
        raise GameRuleError("Shadow Throw must sacrifice another nonland permanent")
    if sacrificed_permanent.get("controller") != controller:
        raise GameRuleError("Shadow Throw can only sacrifice a permanent you control")
    if sacrificed_permanent.get("zone", "battlefield") != "battlefield":
        raise GameRuleError("Shadow Throw must sacrifice a permanent on the battlefield")
    if "land" in _normalized_types(sacrificed_permanent):
        raise GameRuleError("Shadow Throw cannot sacrifice a land permanent")

    mana_value = _last_known_mana_value(sacrificed_permanent)
    ordered_opponents = tuple(
        seat for seat in apnap_order(active_seats, active_player, eliminated) if seat != controller
    )
    losses = tuple((seat, mana_value) for seat in ordered_opponents) if mana_value > 0 else ()
    return ShadowThrowResult(
        source_object_id=source_object_id,
        controller=controller,
        did_sacrifice=True,
        sacrificed_object_id=str(object_id),
        sacrificed_mana_value=mana_value,
        cards_drawn=SHADOW_DRAW_COUNT,
        opponent_life_loss=losses,
    )


# ---------------------------------------------------------------------------
# 4. Silas Renn, Seeker Adept — Graveyard Artifact Cast Permission
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SilasCastPermission:
    source_object_id: str
    controller: str
    target_object_id: str
    target_incarnation_id: str
    expires_turn: int
    consumed: bool = False
    persists_after_source_leaves: bool = True
    changes_timing: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_object_id": self.source_object_id,
            "controller": self.controller,
            "target_object_id": self.target_object_id,
            "target_incarnation_id": self.target_incarnation_id,
            "expires_turn": self.expires_turn,
            "consumed": self.consumed,
            "persists_after_source_leaves": self.persists_after_source_leaves,
            "changes_timing": self.changes_timing,
        }


def silas_target_candidates(
    graveyard_cards: Sequence[Mapping[str, Any]],
    *,
    owner: str,
) -> tuple[str, ...]:
    """Return object IDs of artifact cards in ``owner``'s graveyard."""
    eligible: list[str] = []
    for card in graveyard_cards:
        object_id = card.get("object_id")
        if not object_id:
            continue
        if card.get("owner", owner) != owner:
            continue
        if card.get("zone", "graveyard") != "graveyard":
            continue
        if "artifact" not in _normalized_types(card):
            continue
        eligible.append(str(object_id))
    return tuple(eligible)


def grant_silas_artifact_cast_permission(
    *,
    source_object_id: str,
    controller: str,
    target_card: Mapping[str, Any],
    turn_number: int,
) -> SilasCastPermission:
    """Grant this-turn graveyard cast permission for one targeted artifact card."""
    object_id = target_card.get("object_id")
    if not object_id:
        raise GameRuleError("Silas Renn target artifact must have an object_id")
    if target_card.get("owner", controller) != controller:
        raise GameRuleError("Silas Renn must target an artifact card in your graveyard")
    if target_card.get("zone", "graveyard") != "graveyard":
        raise GameRuleError("Silas Renn target artifact must be in the graveyard")
    if "artifact" not in _normalized_types(target_card):
        raise GameRuleError("Silas Renn target must be an artifact card")

    incarnation_id = str(target_card.get("incarnation_id", f"{object_id}:gy:{turn_number}"))
    return SilasCastPermission(
        source_object_id=source_object_id,
        controller=controller,
        target_object_id=str(object_id),
        target_incarnation_id=incarnation_id,
        expires_turn=int(turn_number),
        consumed=False,
        persists_after_source_leaves=True,
        changes_timing=False,
    )


def consume_silas_cast_permission(
    permission: SilasCastPermission,
    *,
    current_turn: int,
    current_zone: str,
    current_incarnation_id: str,
    card_types: Iterable[str],
    is_main_phase_empty_stack: bool,
    has_flash: bool = False,
) -> SilasCastPermission:
    """Validate and consume a Silas Renn cast permission (ruling 2020-11-10)."""
    types = frozenset(str(t).strip().lower() for t in card_types if str(t).strip())
    if permission.consumed:
        raise GameRuleError("Silas Renn cast permission has already been used")
    if current_turn != permission.expires_turn:
        raise GameRuleError("Silas Renn cast permission expired at end of turn")
    if current_zone != "graveyard" or current_incarnation_id != permission.target_incarnation_id:
        raise GameRuleError("Target artifact card is no longer the same object in the graveyard")
    if "land" in types:
        raise GameRuleError("Silas Renn instructs you to cast the card and cannot play lands")
    if not has_flash and not is_main_phase_empty_stack:
        raise GameRuleError("Silas Renn does not change when you can cast the artifact card")

    return SilasCastPermission(
        source_object_id=permission.source_object_id,
        controller=permission.controller,
        target_object_id=permission.target_object_id,
        target_incarnation_id=permission.target_incarnation_id,
        expires_turn=permission.expires_turn,
        consumed=True,
        persists_after_source_leaves=permission.persists_after_source_leaves,
        changes_timing=permission.changes_timing,
    )


# ---------------------------------------------------------------------------
# 5. Anhelo, the Painter — First Instant/Sorcery Casualty 2
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AnheloCasualtyResult:
    qualifies: bool
    casualty_spec: FixedCasualtySpec
    paid_casualty: bool
    sacrificed_object_id: str | None
    copy_count: int
    resolves_before_original: bool
    copy_is_cast: bool
    new_targets: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "qualifies": self.qualifies,
            "casualty_spec": self.casualty_spec.to_dict(),
            "paid_casualty": self.paid_casualty,
            "sacrificed_object_id": self.sacrificed_object_id,
            "copy_count": self.copy_count,
            "resolves_before_original": self.resolves_before_original,
            "copy_is_cast": self.copy_is_cast,
            "new_targets": list(self.new_targets),
        }


def anhelo_spell_qualifies_for_casualty(
    *,
    spell_types: Iterable[str],
    spell_controller: str,
    anhelo_controller: str,
    prior_instant_or_sorcery_casts_this_turn: int,
) -> bool:
    """Return True only for the controller's first instant/sorcery spell this turn."""
    if spell_controller != anhelo_controller:
        return False
    if prior_instant_or_sorcery_casts_this_turn != 0:
        return False
    types = frozenset(str(t).strip().lower() for t in spell_types if str(t).strip())
    return bool(types & {"instant", "sorcery"})


def evaluate_anhelo_casualty_payment(
    *,
    spell_types: Iterable[str],
    spell_controller: str,
    anhelo_controller: str,
    prior_instant_or_sorcery_casts_this_turn: int,
    sacrificed_creature: Mapping[str, Any] | None = None,
    new_targets: Sequence[str] | None = None,
) -> AnheloCasualtyResult:
    """Evaluate and validate Casualty 2 payment granted by Anhelo, the Painter."""
    qualifies = anhelo_spell_qualifies_for_casualty(
        spell_types=spell_types,
        spell_controller=spell_controller,
        anhelo_controller=anhelo_controller,
        prior_instant_or_sorcery_casts_this_turn=prior_instant_or_sorcery_casts_this_turn,
    )
    if not qualifies:
        if sacrificed_creature is not None:
            raise GameRuleError("Spell does not have Casualty 2 from Anhelo, the Painter")
        return AnheloCasualtyResult(
            qualifies=False,
            casualty_spec=ANHELO_CASUALTY_SPEC,
            paid_casualty=False,
            sacrificed_object_id=None,
            copy_count=0,
            resolves_before_original=False,
            copy_is_cast=False,
            new_targets=(),
        )

    if sacrificed_creature is None:
        return AnheloCasualtyResult(
            qualifies=True,
            casualty_spec=ANHELO_CASUALTY_SPEC,
            paid_casualty=False,
            sacrificed_object_id=None,
            copy_count=0,
            resolves_before_original=False,
            copy_is_cast=False,
            new_targets=(),
        )

    if sacrificed_creature.get("controller") != anhelo_controller:
        raise GameRuleError("Casualty 2 sacrifice must be a creature you control")
    if "creature" not in _normalized_types(sacrificed_creature):
        raise GameRuleError("Casualty 2 sacrifice must be a creature")
    power = int(sacrificed_creature.get("power", 0))
    if power < ANHELO_CASUALTY_SPEC.minimum_power:
        raise GameRuleError(
            f"Casualty 2 requires power >= {ANHELO_CASUALTY_SPEC.minimum_power}, got {power}"
        )
    object_id = sacrificed_creature.get("object_id")
    if not object_id:
        raise GameRuleError("Casualty 2 sacrificed creature must have an object_id")

    return AnheloCasualtyResult(
        qualifies=True,
        casualty_spec=ANHELO_CASUALTY_SPEC,
        paid_casualty=True,
        sacrificed_object_id=str(object_id),
        copy_count=1,
        resolves_before_original=True,
        copy_is_cast=False,
        new_targets=tuple(new_targets) if new_targets is not None else (),
    )


# ---------------------------------------------------------------------------
# 6. Ashnod the Uncaring — Activated Ability Copy on Direct Permanent Sacrifice
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AshnodCopyResult:
    triggered: bool
    accepted_copy: bool
    copy_count: int
    resolves_before_original: bool
    original_ability_id: str
    new_targets: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return {
            "triggered": self.triggered,
            "accepted_copy": self.accepted_copy,
            "copy_count": self.copy_count,
            "resolves_before_original": self.resolves_before_original,
            "original_ability_id": self.original_ability_id,
            "new_targets": list(self.new_targets),
        }


def ashnod_trigger_qualifies(
    activation_event: Mapping[str, Any],
    *,
    ashnod_controller: str,
) -> bool:
    """Return True if ``activation_event`` triggers Ashnod the Uncaring.

    Requires:
    - Activated by ``ashnod_controller``
    - Source permanent is an artifact or creature
    - Ability is NOT a mana ability
    - One or more permanents were sacrificed directly to pay activation costs
      (sacrifices used only to activate mana abilities do not count; 2022-10-14).
    """
    if activation_event.get("activator") != ashnod_controller:
        return False
    if bool(activation_event.get("is_mana_ability", False)):
        return False
    source_types = _normalized_types(
        {"card_types": activation_event.get("source_types", ())}
    )
    if not (source_types & {"artifact", "creature"}):
        return False
    direct_sacrifices = tuple(activation_event.get("direct_permanent_sacrifices", ()))
    return len(direct_sacrifices) >= 1


def resolve_ashnod_ability_copy(
    activation_event: Mapping[str, Any],
    *,
    ashnod_controller: str,
    accept_copy: bool = True,
    new_targets: Sequence[str] | None = None,
) -> AshnodCopyResult:
    """Resolve Ashnod the Uncaring's optional single-copy trigger."""
    ability_id = str(activation_event.get("ability_id", ""))
    triggered = ashnod_trigger_qualifies(
        activation_event,
        ashnod_controller=ashnod_controller,
    )
    if not triggered or not accept_copy:
        return AshnodCopyResult(
            triggered=triggered,
            accepted_copy=False,
            copy_count=0,
            resolves_before_original=False,
            original_ability_id=ability_id,
            new_targets=(),
        )
    return AshnodCopyResult(
        triggered=True,
        accepted_copy=True,
        copy_count=1,
        resolves_before_original=True,
        original_ability_id=ability_id,
        new_targets=tuple(new_targets) if new_targets is not None else (),
    )
