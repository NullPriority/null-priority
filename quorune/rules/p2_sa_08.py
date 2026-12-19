"""Typed runtime helpers for the ``sa-08`` TRC (2026-11-13) card family.

Cards covered:
- Queen's Diamond (already exact in baseline compiler; left untouched)
- Reg Barclay, Fidgety Fantasist (front:n1 Seek out second-draw copy token + end-step exile)
- Right of Vengeance (front:n1 delayed combat-damage destroy + Klingon Warrior token)
- Rite of Ascension (front:n1 Battlefront attack trigger creating tapped/attacking Klingon Warriors)
- S.S. Botany Bay (front:n1 linked graveyard exile + front:n4 combat-damage creature return;
  front:n2/n3/station-symbol-scope already exact and preserved)
- Shuttlecraft Galileo (front:n4 attack trigger up to 7 attacking creatures gain flying;
  front:n1/n2/n3/station-symbol-scope already exact and preserved)
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Queen's Diamond",
    "Reg Barclay, Fidgety Fantasist",
    "Right of Vengeance",
    "Rite of Ascension",
    "S.S. Botany Bay",
    "Shuttlecraft Galileo",
)

RESIDUAL_CARDS: tuple[str, ...] = (
    "Reg Barclay, Fidgety Fantasist",
    "Right of Vengeance",
    "Rite of Ascension",
    "S.S. Botany Bay",
    "Shuttlecraft Galileo",
)

MARKER_FIELD = "p2_sa_08_version"

# ---------------------------------------------------------------------------
# Shared token definition (Right of Vengeance & Rite of Ascension)
# ---------------------------------------------------------------------------

KLINGON_WARRIOR_TOKEN: dict[str, Any] = {
    "name": "Klingon Warrior",
    "power": 2,
    "toughness": 1,
    "colors": ("R",),
    "supertypes": (),
    "types": ("Creature",),
    "subtypes": ("Klingon", "Warrior"),
    "keywords": ("haste",),
    "is_token": True,
}


def _make_klingon_warrior_token(
    *,
    token_id: str,
    controller: str,
    tapped: bool = False,
    attacking_opponent: str | None = None,
) -> dict[str, Any]:
    token: dict[str, Any] = {
        "token_id": token_id,
        "controller": controller,
        "owner": controller,
        "name": KLINGON_WARRIOR_TOKEN["name"],
        "power": KLINGON_WARRIOR_TOKEN["power"],
        "toughness": KLINGON_WARRIOR_TOKEN["toughness"],
        "colors": list(KLINGON_WARRIOR_TOKEN["colors"]),
        "supertypes": list(KLINGON_WARRIOR_TOKEN["supertypes"]),
        "types": list(KLINGON_WARRIOR_TOKEN["types"]),
        "subtypes": list(KLINGON_WARRIOR_TOKEN["subtypes"]),
        "keywords": list(KLINGON_WARRIOR_TOKEN["keywords"]),
        "is_token": True,
        "tapped": bool(tapped),
    }
    if attacking_opponent is not None:
        token["attacking"] = attacking_opponent
    return token


def _primary_types(type_line: str) -> frozenset[str]:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


def _normalize_str_tuple(values: Iterable[str]) -> tuple[str, ...]:
    seen: list[str] = []
    for item in values:
        cleaned = item.strip()
        if cleaned and cleaned not in seen:
            seen.append(cleaned)
    return tuple(seen)


# ---------------------------------------------------------------------------
# 1. Reg Barclay, Fidgety Fantasist
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RegBarclayCopyToken:
    """Resulting token copy created by Reg Barclay's Seek out trigger."""

    token_id: str
    controller: str
    owner: str
    copied_from_id: str
    name: str
    mana_cost: str
    power: int | str
    toughness: int | str
    colors: tuple[str, ...]
    supertypes: tuple[str, ...]
    types: tuple[str, ...]
    subtypes: tuple[str, ...]
    keywords: tuple[str, ...]
    exile_at_next_end_step: bool = True
    is_token: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "token_id": self.token_id,
            "controller": self.controller,
            "owner": self.owner,
            "copied_from_id": self.copied_from_id,
            "name": self.name,
            "mana_cost": self.mana_cost,
            "power": self.power,
            "toughness": self.toughness,
            "colors": list(self.colors),
            "supertypes": list(self.supertypes),
            "types": list(self.types),
            "subtypes": list(self.subtypes),
            "keywords": list(self.keywords),
            "exile_at_next_end_step": self.exile_at_next_end_step,
            "is_token": self.is_token,
        }


def reg_barclay_should_trigger(
    *,
    drawing_player: str,
    controller: str,
    draws_this_turn: int,
    source_on_battlefield: bool,
) -> bool:
    """Return True iff Seek out triggers on this draw.

    Per official ruling: Reg Barclay does not need to have been controlled when
    the first card of the turn was drawn — only on the battlefield under its
    controller's control when the second card is drawn.
    """
    return (
        source_on_battlefield
        and drawing_player == controller
        and draws_this_turn == 2
    )


def _normalize_mana_cost_x_to_zero(mana_cost: str) -> str:
    """Per official ruling: if the copied creature has {X} in its mana cost, X is 0."""
    return mana_cost.replace("{X}", "{0}").replace("{x}", "{0}")


def resolve_reg_barclay_copy_token(
    *,
    controller: str,
    source_id: str,
    target: Mapping[str, Any],
    token_id: str,
) -> RegBarclayCopyToken:
    """Create the nonlegendary Illusion artifact haste token copy for Reg Barclay.

    Enforces official rulings:
    - Target must be another creature controlled by ``controller``.
    - Uses ``target["copiable_values"]`` when present (copy-of-a-copy or token's
      original characteristics) and ignores counters, tapped state, attachments,
      and non-copy modifications.
    - Replaces ``{X}`` in mana cost with ``{0}``.
    - Removes ``Legendary``, adds ``Artifact`` type and ``Illusion`` subtype,
      adds ``haste``, and schedules exile at the beginning of the next end step.
    """
    target_id = str(target.get("object_id") or "")
    if not target_id:
        raise ValueError("Reg Barclay target must have a non-empty object_id")
    if target_id == source_id:
        raise ValueError("Reg Barclay must target another creature you control")
    if target.get("controller") != controller:
        raise ValueError("Reg Barclay must target a creature you control")
    if target.get("zone", "battlefield") != "battlefield":
        raise ValueError("Reg Barclay target must be on the battlefield")

    base = target.get("copiable_values")
    if not isinstance(base, Mapping):
        base = target

    types_raw = _normalize_str_tuple(base.get("types") or ())
    if "Creature" not in types_raw and "creature" not in {t.casefold() for t in types_raw}:
        raise ValueError("Reg Barclay target must be a creature")

    supertypes = tuple(
        s for s in _normalize_str_tuple(base.get("supertypes") or ())
        if s.casefold() != "legendary"
    )
    types = _normalize_str_tuple((*types_raw, "Artifact"))
    subtypes = _normalize_str_tuple((*_normalize_str_tuple(base.get("subtypes") or ()), "Illusion"))
    keywords = _normalize_str_tuple((*_normalize_str_tuple(base.get("keywords") or ()), "haste"))
    colors = _normalize_str_tuple(base.get("colors") or ())
    mana_cost = _normalize_mana_cost_x_to_zero(str(base.get("mana_cost") or ""))

    return RegBarclayCopyToken(
        token_id=token_id,
        controller=controller,
        owner=controller,
        copied_from_id=target_id,
        name=str(base.get("name") or ""),
        mana_cost=mana_cost,
        power=base.get("power", 0),
        toughness=base.get("toughness", 0),
        colors=colors,
        supertypes=supertypes,
        types=types,
        subtypes=subtypes,
        keywords=keywords,
        exile_at_next_end_step=True,
        is_token=True,
    )


def resolve_reg_barclay_end_step_exile(
    *,
    scheduled_token_id: str,
    battlefield_token_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return the token IDs exiled by Reg Barclay's delayed end-step trigger."""
    if scheduled_token_id in set(battlefield_token_ids):
        return (scheduled_token_id,)
    return ()


# ---------------------------------------------------------------------------
# 2. Right of Vengeance
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RightOfVengeanceResult:
    """Outcome of one Right of Vengeance delayed combat-damage trigger."""

    triggered: bool
    destroyed_creature_id: str | None
    destruction_prevented: bool
    token_controller: str | None
    created_tokens: tuple[dict[str, Any], ...]


def resolve_right_of_vengeance_trigger(
    *,
    spell_controller: str,
    damaged_player: str,
    is_combat_damage: bool,
    damage_amount: int,
    creature: Mapping[str, Any] | None,
    token_id: str,
    active_this_turn: bool = True,
) -> RightOfVengeanceResult:
    """Resolve Right of Vengeance's delayed combat-damage trigger.

    Per official rulings:
    - Creates the 2/1 red Klingon Warrior token with haste even if the creature
      isn't destroyed (e.g., indestructible or already left the battlefield).
    - The controller of Right of Vengeance's delayed trigger (``spell_controller``)
      creates the token, not the creature's controller.
    """
    if (
        not active_this_turn
        or not is_combat_damage
        or damage_amount <= 0
        or damaged_player != spell_controller
        or creature is None
    ):
        return RightOfVengeanceResult(
            triggered=False,
            destroyed_creature_id=None,
            destruction_prevented=False,
            token_controller=None,
            created_tokens=(),
        )

    creature_id = str(creature.get("object_id") or "")
    on_battlefield = creature.get("zone", "battlefield") == "battlefield"
    keywords = {k.casefold() for k in creature.get("keywords") or ()}
    indestructible = "indestructible" in keywords or bool(creature.get("indestructible", False))

    if on_battlefield and not indestructible and creature_id:
        destroyed_id: str | None = creature_id
        prevented = False
    else:
        destroyed_id = None
        prevented = bool(on_battlefield and indestructible)

    token = _make_klingon_warrior_token(
        token_id=token_id,
        controller=spell_controller,
        tapped=False,
    )
    return RightOfVengeanceResult(
        triggered=True,
        destroyed_creature_id=destroyed_id,
        destruction_prevented=prevented,
        token_controller=spell_controller,
        created_tokens=(token,),
    )


# ---------------------------------------------------------------------------
# 3. Rite of Ascension (Battlefront)
# ---------------------------------------------------------------------------

def count_battlefront_attacked_opponents(
    attack_records: Sequence[Mapping[str, Any]],
    *,
    attacker: str,
    opponents_at_start_of_turn: Iterable[str],
) -> tuple[str, ...]:
    """Count distinct opponents attacked directly as players this turn.

    Per official rulings:
    - Does NOT count an opponent if only planeswalkers they controlled and/or
      battles they protected were attacked.
    - STILL counts opponents attacked this turn who subsequently left the game.
    """
    valid_opponents = set(opponents_at_start_of_turn)
    attacked: list[str] = []
    for record in attack_records:
        if record.get("attacker") != attacker:
            continue
        defender_kind = str(record.get("defender_kind") or "").casefold()
        if defender_kind != "player":
            continue
        opponent_id = str(record.get("defender_id") or "")
        if opponent_id in valid_opponents and opponent_id not in attacked:
            attacked.append(opponent_id)
    return tuple(attacked)


def resolve_rite_of_ascension_trigger(
    *,
    controller: str,
    attack_records: Sequence[Mapping[str, Any]],
    opponents_at_start_of_turn: Iterable[str],
    token_id_prefix: str = "klingon",
    default_attacking_opponent: str | None = None,
) -> tuple[dict[str, Any], ...]:
    """Create one tapped and attacking 2/1 red Klingon Warrior with haste per attacked opponent."""
    attacked_opponents = count_battlefront_attacked_opponents(
        attack_records,
        attacker=controller,
        opponents_at_start_of_turn=opponents_at_start_of_turn,
    )
    target_opponent = (
        default_attacking_opponent
        if default_attacking_opponent is not None
        else (attacked_opponents[0] if attacked_opponents else None)
    )
    tokens: list[dict[str, Any]] = []
    for idx in range(len(attacked_opponents)):
        tokens.append(
            _make_klingon_warrior_token(
                token_id=f"{token_id_prefix}:{idx + 1}",
                controller=controller,
                tapped=True,
                attacking_opponent=target_opponent,
            )
        )
    return tuple(tokens)


# ---------------------------------------------------------------------------
# 4. S.S. Botany Bay (linked abilities: CR 607.2a & CR 400.7)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BotanyBayExiledCard:
    """One graveyard card exiled and linked to a specific S.S. Botany Bay incarnation."""

    card_id: str
    owner: str
    type_line: str
    source_incarnation_id: str

    @property
    def is_creature(self) -> bool:
        return "creature" in _primary_types(self.type_line)


def resolve_botany_bay_activate(
    *,
    controller: str,
    opponents: Sequence[str],
    source_incarnation_id: str,
    graveyards: Mapping[str, Sequence[Mapping[str, Any]]],
    opponent_choices: Mapping[str, str],
    controller_choice: str | None = None,
) -> tuple[BotanyBayExiledCard, ...]:
    """Resolve S.S. Botany Bay's ``{T}`` linked graveyard exile ability.

    - Each opponent with a non-empty graveyard must exile a card from their graveyard.
    - The controller may optionally exile a card from their graveyard.
    - Every exiled card is linked to ``source_incarnation_id``.
    """
    exiled: list[BotanyBayExiledCard] = []

    for opp in opponents:
        gy = graveyards.get(opp) or ()
        if not gy:
            continue
        chosen_id = opponent_choices.get(opp)
        if chosen_id is None:
            raise ValueError(f"Opponent {opp!r} must choose a card to exile from their graveyard")
        match = next((c for c in gy if str(c.get("card_id")) == chosen_id), None)
        if match is None:
            raise ValueError(f"Chosen card {chosen_id!r} is not in {opp!r}'s graveyard")
        exiled.append(
            BotanyBayExiledCard(
                card_id=str(match["card_id"]),
                owner=opp,
                type_line=str(match.get("type_line") or ""),
                source_incarnation_id=source_incarnation_id,
            )
        )

    if controller_choice is not None:
        ctrl_gy = graveyards.get(controller) or ()
        match = next((c for c in ctrl_gy if str(c.get("card_id")) == controller_choice), None)
        if match is None:
            raise ValueError(
                f"Controller's chosen card {controller_choice!r} is not in graveyard"
            )
        exiled.append(
            BotanyBayExiledCard(
                card_id=str(match["card_id"]),
                owner=controller,
                type_line=str(match.get("type_line") or ""),
                source_incarnation_id=source_incarnation_id,
            )
        )

    return tuple(exiled)


def resolve_botany_bay_combat_damage(
    *,
    controller: str,
    source_incarnation_id: str,
    is_combat_damage: bool,
    damaged_kind: str,
    damage_amount: int,
    linked_exiled_cards: Sequence[BotanyBayExiledCard],
    still_in_exile_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return creature card IDs owned by ``controller`` exiled with this incarnation.

    Enforces CR 607.2a (linked abilities) and CR 400.7 (new object incarnation):
    - Only triggers on combat damage dealt to a player.
    - Only returns creature cards still in exile, owned by ``controller``, and
      linked to ``source_incarnation_id``.
    """
    if (
        not is_combat_damage
        or damaged_kind.casefold() != "player"
        or damage_amount <= 0
    ):
        return ()
    exile_set = set(still_in_exile_ids)
    return tuple(
        entry.card_id
        for entry in linked_exiled_cards
        if entry.source_incarnation_id == source_incarnation_id
        and entry.owner == controller
        and entry.is_creature
        and entry.card_id in exile_set
    )


# ---------------------------------------------------------------------------
# 5. Shuttlecraft Galileo
# ---------------------------------------------------------------------------

SHUTTLECRAFT_GALILEO_MAX_TARGETS = 7


def validate_shuttlecraft_galileo_targets(
    targets: Sequence[str],
    *,
    attacking_creature_ids: Iterable[str],
) -> tuple[str, ...]:
    """Validate 0..7 distinct attacking creature targets for Shuttlecraft Galileo."""
    if len(targets) > SHUTTLECRAFT_GALILEO_MAX_TARGETS:
        raise ValueError(
            f"Shuttlecraft Galileo allows at most {SHUTTLECRAFT_GALILEO_MAX_TARGETS} targets, "
            f"got {len(targets)}"
        )
    if len(set(targets)) != len(targets):
        raise ValueError("Shuttlecraft Galileo targets must be distinct")
    attacking = set(attacking_creature_ids)
    for tid in targets:
        if tid not in attacking:
            raise ValueError(f"Target {tid!r} is not an attacking creature")
    return tuple(targets)


def resolve_shuttlecraft_galileo_attack(
    *,
    chosen_targets: Sequence[str],
    still_legal_attacking_creatures: Iterable[str],
) -> tuple[str, ...]:
    """Return the legal attacking creatures that gain flying until end of turn.

    Enforces CR 608.2b: targets that are no longer attacking creatures at
    resolution do not receive flying, while remaining legal targets do.
    """
    if len(chosen_targets) > SHUTTLECRAFT_GALILEO_MAX_TARGETS:
        raise ValueError(
            f"Shuttlecraft Galileo allows at most {SHUTTLECRAFT_GALILEO_MAX_TARGETS} targets"
        )
    legal = set(still_legal_attacking_creatures)
    return tuple(tid for tid in chosen_targets if tid in legal)


__all__ = [
    "BotanyBayExiledCard",
    "FAMILY_CARDS",
    "KLINGON_WARRIOR_TOKEN",
    "MARKER_FIELD",
    "RESIDUAL_CARDS",
    "RegBarclayCopyToken",
    "RightOfVengeanceResult",
    "SHUTTLECRAFT_GALILEO_MAX_TARGETS",
    "count_battlefront_attacked_opponents",
    "reg_barclay_should_trigger",
    "resolve_botany_bay_activate",
    "resolve_botany_bay_combat_damage",
    "resolve_reg_barclay_copy_token",
    "resolve_reg_barclay_end_step_exile",
    "resolve_right_of_vengeance_trigger",
    "resolve_rite_of_ascension_trigger",
    "resolve_shuttlecraft_galileo_attack",
    "validate_shuttlecraft_galileo_targets",
]
