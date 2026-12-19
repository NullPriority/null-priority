"""Typed rules helpers for Stage A ``sa-40`` (6 newest Commander precon cards).

Residual cards wired:
- ``Shellshock`` (``front:n1``):
  For each opponent, choose up to one target creature that player controls. Deal X damage to
  each of those creatures. Create a Mutagen token for each creature dealt damage this way.
- ``Shredder, Shadow Master`` (``front:n1``; ``front:n2`` already exact & preserved):
  Whenever Shredder attacks a player, for each other opponent, create a token copy of Shredder
  tapped and attacking that player, except it isn't legendary. Sacrifice those tokens at end of
  combat.
- ``Special Move`` (``front:n1``..``front:n4``):
  Modal "Choose two —" instant with Jump Kick, Dash Attack, and Foot Toss.
- ``Swift Demise`` (``front:n1``):
  Deal 1 damage to target creature. Then destroy each creature you don't control that was dealt
  damage this turn.
- ``Burning Curiosity`` (``front:n1``):
  Optional additional cost "blight 1". Exile top 2 (or 3 if blighted) cards of library; until
  the end of your next turn, you may play those cards.
- ``Cavalier of Thorns`` (``front:n2``, ``front:n3``; ``front:n1`` Reach already exact & preserved):
  ETB reveal top 5, put a land card onto battlefield and rest into graveyard.
  Dies: may exile it; if you do, put another target card from graveyard on top of library.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Shellshock",
    "Shredder, Shadow Master",
    "Special Move",
    "Swift Demise",
    "Burning Curiosity",
    "Cavalier of Thorns",
)

ALREADY_EXACT_NODES: dict[str, tuple[str, ...]] = {
    "Shredder, Shadow Master": ("front:n2",),
    "Cavalier of Thorns": ("front:n1",),
}

SHELLSHOCK_CAPABILITY = "spell.x_damage_per_opponent_creature_mutagen_tokens"
SHREDDER_ATTACK_COPY_CAPABILITY = (
    "trigger.attack_player.myriad_nonlegendary_self_copy_end_combat_sac"
)
SPECIAL_MOVE_CAPABILITY = "spell.modal_two_jump_kick_dash_attack_foot_toss"
SWIFT_DEMISE_CAPABILITY = (
    "spell.damage_one_then_destroy_damaged_opponents_creatures"
)
BURNING_CURIOSITY_CAPABILITY = (
    "spell.optional_blight_impulse_exile_play_until_next_turn"
)
CAVALIER_ETB_CAPABILITY = (
    "trigger.etb.reveal_top_five_land_to_bf_rest_graveyard"
)
CAVALIER_DIES_CAPABILITY = (
    "trigger.dies.may_exile_self_other_graveyard_card_to_top"
)

MUTAGEN_TOKEN_SPEC: dict[str, Any] = {
    "name": "Mutagen",
    "colors": (),
    "types": ("Artifact",),
    "subtypes": ("Mutagen",),
    "ability": (
        "{1}, {T}, Sacrifice this token: Put a +1/+1 counter on target creature. "
        "Activate only as a sorcery."
    ),
}

SPECIAL_MOVE_MODES: tuple[str, ...] = ("jump_kick", "dash_attack", "foot_toss")


def _extract_primary_types(type_line: str) -> frozenset[str]:
    left = str(type_line or "").split("—", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


# ---------------------------------------------------------------------------
# Shellshock
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShellshockResult:
    resolved: bool
    fizzled: bool
    damage_dealt: tuple[tuple[str, int], ...]
    mutagen_tokens_created: int
    token_spec: dict[str, Any]


def resolve_shellshock_spell(
    *,
    x_value: int,
    controller: str,
    opponents: Sequence[str],
    chosen_targets: Mapping[str, str],
    legal_targets: Mapping[str, str],
    prevented_damage: Mapping[str, int] | None = None,
) -> ShellshockResult:
    """Resolve Shellshock (CR 107.3a, 111.10, 120.3, 608.2b).

    ``chosen_targets`` maps opponent -> creature_id (at most one per opponent).
    ``legal_targets`` maps creature_id -> current controller (for legality check on resolution).
    If at least one target was chosen and every chosen target is now illegal, the spell
    fizzles and no Mutagen tokens are created (2026-01-27 ruling).
    """
    if x_value < 0:
        raise ValueError("Shellshock X value cannot be negative")
    opp_set = set(opponents)
    for opp in chosen_targets:
        if opp == controller or opp not in opp_set:
            raise ValueError(f"Target opponent {opp!r} is not a legal opponent of {controller!r}")

    if chosen_targets:
        still_legal = [
            (opp, cid)
            for opp, cid in chosen_targets.items()
            if cid in legal_targets and legal_targets[cid] == opp
        ]
        if not still_legal:
            return ShellshockResult(
                resolved=False,
                fizzled=True,
                damage_dealt=(),
                mutagen_tokens_created=0,
                token_spec=dict(MUTAGEN_TOKEN_SPEC),
            )
    else:
        still_legal = []

    prevented = prevented_damage or {}
    dealt: list[tuple[str, int]] = []
    tokens = 0
    for _opp, cid in still_legal:
        dmg = max(0, x_value - max(0, int(prevented.get(cid, 0))))
        if dmg > 0:
            dealt.append((cid, dmg))
            tokens += 1
    return ShellshockResult(
        resolved=True,
        fizzled=False,
        damage_dealt=tuple(dealt),
        mutagen_tokens_created=tokens,
        token_spec=dict(MUTAGEN_TOKEN_SPEC),
    )


# ---------------------------------------------------------------------------
# Shredder, Shadow Master
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ShredderTokenCopy:
    defending_player: str
    copiable_name: str
    copiable_abilities: tuple[str, ...]
    copiable_supertypes: tuple[str, ...]
    tapped: bool
    attacking: bool
    declared_as_attacking: bool
    delayed_trigger: str


@dataclass(frozen=True, slots=True)
class ShredderAttackCopyResult:
    triggered: bool
    used_lki: bool
    tokens: tuple[ShredderTokenCopy, ...]


def resolve_shredder_attack_trigger(
    *,
    controller: str,
    defending_player: str | None,
    opponents: Sequence[str],
    source_on_battlefield: bool,
    current_copiable_values: Mapping[str, Any],
    lki_copiable_values: Mapping[str, Any] | None = None,
) -> ShredderAttackCopyResult:
    """Resolve Shredder's attack-a-player myriad-style copy trigger (CR 508.1, 508.4, 707.2, 707.9b).

    Honors all 2026-01-27 rulings:
    - Triggers only when attacking a player (not planeswalker/battle).
    - Uses current copiable values if on battlefield (including copy overrides),
      or LKI copiable values if Shredder left the battlefield before resolution.
    - Strips ``Legendary`` supertype and excludes non-copiable state (tapped, counters, Auras,
      non-copy type/color changes).
    - Tokens enter tapped and attacking and are never declared as attackers.
    - Each token is scheduled to be sacrificed at end of combat.
    """
    if defending_player is None or defending_player == controller or defending_player not in opponents:
        return ShredderAttackCopyResult(triggered=False, used_lki=False, tokens=())

    other_opponents = [opp for opp in opponents if opp != controller and opp != defending_player]
    if not other_opponents:
        return ShredderAttackCopyResult(triggered=False, used_lki=False, tokens=())

    used_lki = not source_on_battlefield
    source_vals = (lki_copiable_values or current_copiable_values) if used_lki else current_copiable_values
    supertypes = tuple(
        s for s in source_vals.get("supertypes", ()) if str(s).casefold() != "legendary"
    )
    abilities = tuple(str(a) for a in source_vals.get("abilities", ()))
    name = str(source_vals.get("name") or "Shredder, Shadow Master")

    tokens = tuple(
        ShredderTokenCopy(
            defending_player=opp,
            copiable_name=name,
            copiable_abilities=abilities,
            copiable_supertypes=supertypes,
            tapped=True,
            attacking=True,
            declared_as_attacking=False,
            delayed_trigger="end_of_combat_sacrifice",
        )
        for opp in other_opponents
    )
    return ShredderAttackCopyResult(triggered=True, used_lki=used_lki, tokens=tokens)


# ---------------------------------------------------------------------------
# Special Move
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SpecialMoveResult:
    modes_in_order: tuple[str, str]
    destroyed_artifact_id: str | None
    counters_target_id: str | None
    counters_added: int
    foot_toss_damage: tuple[str, str, int] | None
    sacrificed_creature_id: str | None


def resolve_special_move_spell(
    *,
    chosen_modes: Sequence[str],
    controller: str,
    jump_kick_target: Mapping[str, Any] | None = None,
    dash_attack_target: Mapping[str, Any] | None = None,
    foot_toss_source: Mapping[str, Any] | None = None,
    foot_toss_target_id: str | None = None,
) -> SpecialMoveResult:
    """Resolve Special Move modal spell (CR 700.2, 608.2c, 701.7a, 701.17a, 122.1a).

    Requires exactly two distinct modes from ``SPECIAL_MOVE_MODES`` and executes them
    in printed order regardless of input order.
    """
    normalized = [str(m).strip().casefold() for m in chosen_modes]
    if len(normalized) != 2 or len(set(normalized)) != 2:
        raise ValueError("Special Move requires exactly two distinct modes")
    if any(m not in SPECIAL_MOVE_MODES for m in normalized):
        raise ValueError(f"Invalid Special Move mode in {chosen_modes!r}")

    ordered = tuple(m for m in SPECIAL_MOVE_MODES if m in normalized)
    destroyed: str | None = None
    counter_target: str | None = None
    counters = 0
    bite: tuple[str, str, int] | None = None
    sacrificed: str | None = None

    for mode in ordered:
        if mode == "jump_kick":
            if jump_kick_target is not None:
                if "artifact" not in _extract_primary_types(str(jump_kick_target.get("type_line") or "")):
                    raise ValueError("Jump Kick target must be an artifact")
                destroyed = str(jump_kick_target["id"])
        elif mode == "dash_attack":
            if dash_attack_target is not None:
                if dash_attack_target.get("controller") != controller:
                    raise ValueError("Dash Attack target must be controlled by you")
                if not (
                    bool(dash_attack_target.get("attacking"))
                    or bool(dash_attack_target.get("blocking"))
                ):
                    raise ValueError("Dash Attack target must be attacking or blocking")
                counter_target = str(dash_attack_target["id"])
                counters = 2
        elif mode == "foot_toss":
            if foot_toss_source is not None:
                src_id = str(foot_toss_source["id"])
                if foot_toss_source.get("controller") != controller:
                    raise ValueError("Foot Toss source creature must be controlled by you")
                if foot_toss_target_id is None or foot_toss_target_id == src_id:
                    raise ValueError("Foot Toss requires another target distinct from source creature")
                power = max(0, int(foot_toss_source.get("power", 0)))
                bite = (src_id, str(foot_toss_target_id), power)
                sacrificed = src_id

    return SpecialMoveResult(
        modes_in_order=(ordered[0], ordered[1]),
        destroyed_artifact_id=destroyed,
        counters_target_id=counter_target,
        counters_added=counters,
        foot_toss_damage=bite,
        sacrificed_creature_id=sacrificed,
    )


# ---------------------------------------------------------------------------
# Swift Demise
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SwiftDemiseResult:
    resolved: bool
    fizzled: bool
    damage_dealt_to_target: int
    destroyed_creature_ids: tuple[str, ...]


def resolve_swift_demise_spell(
    *,
    controller: str,
    target_creature_id: str,
    legal_creatures: Mapping[str, Mapping[str, Any]],
    damaged_this_turn: Sequence[str],
    prevented_damage: int = 0,
) -> SwiftDemiseResult:
    """Resolve Swift Demise (CR 120.3, 608.2b, 701.7a).

    If target creature is no longer legal on resolution, the spell fizzles.
    Otherwise deals 1 damage (minus prevention), records it if > 0, and destroys
    each creature not controlled by ``controller`` that was dealt damage this turn.
    """
    if target_creature_id not in legal_creatures:
        return SwiftDemiseResult(
            resolved=False,
            fizzled=True,
            damage_dealt_to_target=0,
            destroyed_creature_ids=(),
        )
    dmg = max(0, 1 - max(0, prevented_damage))
    damaged = set(damaged_this_turn)
    if dmg > 0:
        damaged.add(target_creature_id)

    destroyed = tuple(
        cid
        for cid, info in legal_creatures.items()
        if cid in damaged and info.get("controller") != controller
    )
    return SwiftDemiseResult(
        resolved=True,
        fizzled=False,
        damage_dealt_to_target=dmg,
        destroyed_creature_ids=destroyed,
    )


# ---------------------------------------------------------------------------
# Burning Curiosity
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BurningCuriosityResult:
    blight_paid: bool
    blight_target_id: str | None
    minus_counters_added: int
    exiled_card_ids: tuple[str, ...]
    remaining_library_ids: tuple[str, ...]
    expiration: str
    land_timing_restricted: bool


def resolve_burning_curiosity_spell(
    *,
    pay_blight: bool,
    controller: str,
    controlled_creatures: Sequence[Mapping[str, Any]],
    blight_target_id: str | None,
    library_top_first: Sequence[str],
) -> BurningCuriosityResult:
    """Resolve Burning Curiosity (CR 118.8, 305.1, 406.1, 601.2h, 704.5q).

    Honors all 2025-11-17 rulings:
    - If you control no creatures, you cannot choose to blight.
    - All -1/-1 counters go on a single creature (here 1 counter).
    - Creature does not need to survive blight (e.g. a 1/1 is legal).
    - Exiles top 2 cards normally, or top 3 if blight additional cost was paid.
    - Cards may be played until end of controller's next turn obeying normal timing rules.
    """
    blight_paid = False
    target_used: str | None = None
    minus_added = 0
    if pay_blight:
        eligible = {
            str(c["id"])
            for c in controlled_creatures
            if c.get("controller") == controller
        }
        if not eligible:
            raise ValueError("Cannot pay blight 1 without controlling a creature")
        if blight_target_id is None or blight_target_id not in eligible:
            raise ValueError(f"Blight target {blight_target_id!r} must be a creature you control")
        blight_paid = True
        target_used = blight_target_id
        minus_added = 1

    count = 3 if blight_paid else 2
    exiled = tuple(library_top_first[:count])
    remaining = tuple(library_top_first[count:])
    return BurningCuriosityResult(
        blight_paid=blight_paid,
        blight_target_id=target_used,
        minus_counters_added=minus_added,
        exiled_card_ids=exiled,
        remaining_library_ids=remaining,
        expiration="end_of_controllers_next_turn",
        land_timing_restricted=True,
    )


def burning_curiosity_can_play_exiled_land(
    *,
    is_controllers_turn: bool,
    is_main_phase: bool,
    stack_empty: bool,
    land_plays_remaining: int,
) -> bool:
    """Enforce normal land timing rules for lands exiled by Burning Curiosity (CR 305.1)."""
    return bool(is_controllers_turn and is_main_phase and stack_empty and land_plays_remaining > 0)


# ---------------------------------------------------------------------------
# Cavalier of Thorns
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CavalierEtbResult:
    revealed_ids: tuple[str, ...]
    land_to_battlefield_id: str | None
    cards_to_graveyard_ids: tuple[str, ...]
    remaining_library_ids: tuple[str, ...]


def resolve_cavalier_etb_trigger(
    *,
    library_top_first: Sequence[Mapping[str, Any]],
    chosen_land_id: str | None = None,
) -> CavalierEtbResult:
    """Resolve Cavalier of Thorns' ETB trigger (CR 401.1, 401.3, 603.6a, 608.2c)."""
    revealed = tuple(library_top_first[:5])
    remaining = tuple(str(c["id"]) for c in library_top_first[5:])
    revealed_ids = tuple(str(c["id"]) for c in revealed)
    land_ids = {
        str(c["id"])
        for c in revealed
        if "land" in _extract_primary_types(str(c.get("type_line") or ""))
    }

    selected_land: str | None = None
    if chosen_land_id is not None:
        if chosen_land_id not in land_ids:
            raise ValueError(f"Chosen card {chosen_land_id!r} is not a revealed land card")
        selected_land = chosen_land_id

    graveyard_ids = tuple(cid for cid in revealed_ids if cid != selected_land)
    return CavalierEtbResult(
        revealed_ids=revealed_ids,
        land_to_battlefield_id=selected_land,
        cards_to_graveyard_ids=graveyard_ids,
        remaining_library_ids=remaining,
    )


@dataclass(frozen=True, slots=True)
class CavalierDiesResult:
    exiled_self: bool
    returned_to_top_id: str | None


def resolve_cavalier_dies_trigger(
    *,
    self_card_id: str,
    choose_exile_self: bool,
    target_graveyard_card_id: str | None,
    graveyard_card_ids: Sequence[str],
) -> CavalierDiesResult:
    """Resolve Cavalier of Thorns' dies trigger (CR 401.2, 404.1, 406.1, 603.6c, 700.4).

    Target must be *another* card in the controller's graveyard (cannot be ``self_card_id``).
    Only moves the target to top of library if ``choose_exile_self`` is True and self is in graveyard.
    """
    gy_set = set(graveyard_card_ids)
    if target_graveyard_card_id is not None:
        if target_graveyard_card_id == self_card_id:
            raise ValueError("Cavalier of Thorns cannot target itself in the graveyard")
        if target_graveyard_card_id not in gy_set:
            raise ValueError(f"Target {target_graveyard_card_id!r} is not in your graveyard")

    if not choose_exile_self or self_card_id not in gy_set:
        return CavalierDiesResult(exiled_self=False, returned_to_top_id=None)

    return CavalierDiesResult(
        exiled_self=True,
        returned_to_top_id=target_graveyard_card_id,
    )
