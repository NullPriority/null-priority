"""Typed rules helpers for Stage A ``sa-21`` (6 newest Commander precon cards).

Cards covered with residual baseline IR (wired via ``quorune.compiler.p2_wire_sa_21``):
- Fight for the Throne (front:n1: +1/+1 counter on target creature you control, fight target
  creature an opponent controls, delayed dies-this-turn trigger with intervening-if commander
  check to become the monarch)
- First Family (front:n1: draw X cards and gain X life, X = colors among permanents you control
  and spells you've cast this turn)
- Flame On! (front:n1: X +1/+1 counters on target creature where X = noncreature, nonland cards
  in your graveyard, gains flying until end of turn; front:n2 Rebound already exact and preserved)
- Galactus, Devourer of Worlds (front:n3: Insatiable Hunger attack-most-life-opponent requirement
  unless you control a creature named Silver Surfer, Galactus's Herald; front:n1 keywords and
  front:n2 ETB exile already exact and preserved)
- Genesis Ultimatum (front:n1: look at top 5, put any number of permanent cards onto the
  battlefield respecting Aura CR 303.4f & simultaneous entry, rest into hand privately, exile
  self, defer ETB triggers until after resolution and exile)

Note: ``Falcon and Redwing`` is already ``exact`` in the baseline compiler and is left untouched.
No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
from typing import Any

from ..util import stable_json_bytes

FAMILY_ID = "sa-21"

RESIDUAL_CARDS: tuple[str, ...] = (
    "Fight for the Throne",
    "First Family",
    "Flame On!",
    "Galactus, Devourer of Worlds",
    "Genesis Ultimatum",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = (
    "Falcon and Redwing",
)

FAMILY_CARDS: tuple[str, ...] = tuple(sorted((*RESIDUAL_CARDS, *ALREADY_EXACT_CARDS)))

WUBRG_COLORS: tuple[str, ...] = ("W", "U", "B", "R", "G")
_WUBRG_SET: frozenset[str] = frozenset(WUBRG_COLORS)
_COLOR_ALIASES: dict[str, str] = {
    "W": "W",
    "WHITE": "W",
    "U": "U",
    "BLUE": "U",
    "B": "B",
    "BLACK": "B",
    "R": "R",
    "RED": "R",
    "G": "G",
    "GREEN": "G",
}

PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)

SILVER_SURFER_HERALD_NAME = "Silver Surfer, Galactus's Herald"


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    return hashlib.sha256(stable_json_bytes(payload)).hexdigest()


def _non_empty_str(value: Any, field: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value


def _non_negative_int(value: Any, field: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{field} must be a non-negative integer")
    return value


def _extract_primary_types(type_line: str) -> frozenset[str]:
    if not isinstance(type_line, str):
        return frozenset()
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


def _extract_subtypes(type_line: str) -> frozenset[str]:
    if not isinstance(type_line, str):
        return frozenset()
    if "—" in type_line:
        right = type_line.split("—", 1)[1]
    elif " - " in type_line:
        right = type_line.split(" - ", 1)[1]
    else:
        return frozenset()
    return frozenset(tok.strip().casefold() for tok in right.split() if tok.strip())


def _card_types_from_mapping(card: Mapping[str, Any]) -> frozenset[str]:
    if "card_types" in card and card["card_types"] is not None:
        raw = card["card_types"]
        if isinstance(raw, str):
            return _extract_primary_types(raw)
        if isinstance(raw, Iterable):
            return frozenset(
                tok.strip().casefold()
                for tok in raw
                if isinstance(tok, str) and tok.strip()
            )
    return _extract_primary_types(str(card.get("type_line") or ""))


def _normalize_color_token(token: str) -> str:
    cleaned = token.strip().upper()
    if cleaned in _COLOR_ALIASES:
        return _COLOR_ALIASES[cleaned]
    raise ValueError(f"Unknown MTG color token: {token!r}")


# ---------------------------------------------------------------------------
# 1. Fight for the Throne ({1}{G})
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FightForTheThroneDelayedTrigger:
    """Delayed trigger created by Fight for the Throne for the current turn."""

    controller: str
    watched_object_id: str
    watched_zone_timestamp: int
    expires_at_end_of_turn: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "watched_object_id": self.watched_object_id,
            "watched_zone_timestamp": self.watched_zone_timestamp,
            "expires_at_end_of_turn": self.expires_at_end_of_turn,
        }


@dataclass(frozen=True, slots=True)
class FightForTheThroneResult:
    counter_added_to: str | None
    fought: bool
    damage_to_opponent_creature: int
    damage_to_own_creature: int
    delayed_trigger: FightForTheThroneDelayedTrigger | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "counter_added_to": self.counter_added_to,
            "fought": self.fought,
            "damage_to_opponent_creature": self.damage_to_opponent_creature,
            "damage_to_own_creature": self.damage_to_own_creature,
            "delayed_trigger": self.delayed_trigger.to_dict() if self.delayed_trigger else None,
        }


def resolve_fight_for_the_throne(
    *,
    controller: str,
    own_creature: Mapping[str, Any] | None,
    own_creature_legal: bool,
    opponent_creature: Mapping[str, Any] | None,
    opponent_creature_legal: bool,
) -> FightForTheThroneResult:
    """Resolve Fight for the Throne under CR 608.2b and CR 701.12.

    - If neither target is legal on resolution, the spell fizzles (caller should skip).
    - If ``own_creature_legal``, put one +1/+1 counter on it (boosting power by +1 before fight).
    - If both targets are legal and on the battlefield as creatures, they fight: each deals
      noncombat damage equal to its power (including the new +1/+1 counter) to the other.
    - If ``opponent_creature_legal`` and present, register the delayed trigger watching that
      specific incarnation for dying this turn.
    """
    _non_empty_str(controller, "controller")
    counter_added_to: str | None = None
    own_power_after = 0
    if own_creature_legal and own_creature is not None:
        own_id = _non_empty_str(own_creature.get("object_id"), "own_creature.object_id")
        own_base_power = int(own_creature.get("power", 0))
        counter_added_to = own_id
        own_power_after = own_base_power + 1

    fought = False
    dmg_to_opp = 0
    dmg_to_own = 0
    if (
        own_creature_legal
        and opponent_creature_legal
        and own_creature is not None
        and opponent_creature is not None
        and own_creature.get("zone", "battlefield") == "battlefield"
        and opponent_creature.get("zone", "battlefield") == "battlefield"
        and "creature" in _card_types_from_mapping(own_creature)
        and "creature" in _card_types_from_mapping(opponent_creature)
    ):
        opp_power = int(opponent_creature.get("power", 0))
        fought = True
        dmg_to_opp = max(0, own_power_after)
        dmg_to_own = max(0, opp_power)

    delayed: FightForTheThroneDelayedTrigger | None = None
    if opponent_creature_legal and opponent_creature is not None:
        opp_id = _non_empty_str(opponent_creature.get("object_id"), "opponent_creature.object_id")
        opp_ts = _non_negative_int(
            opponent_creature.get("zone_timestamp", 0),
            "opponent_creature.zone_timestamp",
        )
        delayed = FightForTheThroneDelayedTrigger(
            controller=controller,
            watched_object_id=opp_id,
            watched_zone_timestamp=opp_ts,
        )

    return FightForTheThroneResult(
        counter_added_to=counter_added_to,
        fought=fought,
        damage_to_opponent_creature=dmg_to_opp,
        damage_to_own_creature=dmg_to_own,
        delayed_trigger=delayed,
    )


def evaluate_fight_for_the_throne_delayed_trigger(
    trigger: FightForTheThroneDelayedTrigger,
    *,
    died_object_id: str,
    died_zone_timestamp: int,
    same_turn: bool,
    controls_commander_on_trigger: bool,
    controls_commander_on_resolution: bool,
    current_monarch: str | None,
) -> tuple[bool, str | None]:
    """Evaluate the delayed trigger and intervening-if commander check (CR 603.4, 724).

    Returns ``(triggered_and_resolved, new_monarch)``.
    """
    if (
        not same_turn
        or died_object_id != trigger.watched_object_id
        or died_zone_timestamp != trigger.watched_zone_timestamp
        or not controls_commander_on_trigger
    ):
        return (False, current_monarch)
    if not controls_commander_on_resolution:
        return (False, current_monarch)
    return (True, trigger.controller)


# ---------------------------------------------------------------------------
# 2. First Family ({2}{G}{U})
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class FirstFamilyResult:
    controller: str
    colors_present: tuple[str, ...]
    color_count: int
    cards_drawn: int
    life_gained: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "colors_present": list(self.colors_present),
            "color_count": self.color_count,
            "cards_drawn": self.cards_drawn,
            "life_gained": self.life_gained,
        }


def collect_wubrg_colors(
    objects: Iterable[Mapping[str, Any]],
    *,
    controller: str | None = None,
) -> frozenset[str]:
    """Collect the normalized WUBRG color set across the given permanents or cast spells."""
    found: set[str] = set()
    for obj in objects:
        if controller is not None and obj.get("controller") != controller:
            continue
        raw_colors = obj.get("colors", ())
        if isinstance(raw_colors, str):
            raw_iter: Iterable[str] = [ch for ch in raw_colors if ch.strip()]
        elif isinstance(raw_colors, Iterable):
            raw_iter = raw_colors
        else:
            raise ValueError(f"colors must be an iterable of color tokens, got {type(raw_colors).__name__}")
        for tok in raw_iter:
            if not isinstance(tok, str):
                raise ValueError(f"color token must be a string, got {tok!r}")
            found.add(_normalize_color_token(tok))
    return frozenset(found)


def resolve_first_family(
    *,
    controller: str,
    permanents_you_control: Sequence[Mapping[str, Any]],
    spells_cast_this_turn: Sequence[Mapping[str, Any]],
) -> FirstFamilyResult:
    """Resolve First Family: draw X cards and gain X life (CR 105.1–105.4, 119.1, 121.1)."""
    _non_empty_str(controller, "controller")
    perm_colors = collect_wubrg_colors(permanents_you_control, controller=controller)
    spell_colors = collect_wubrg_colors(spells_cast_this_turn, controller=controller)
    union = perm_colors | spell_colors
    ordered = tuple(c for c in WUBRG_COLORS if c in union)
    x = len(ordered)
    return FirstFamilyResult(
        controller=controller,
        colors_present=ordered,
        color_count=x,
        cards_drawn=x,
        life_gained=x,
    )


# ---------------------------------------------------------------------------
# 3. Flame On! ({4}{R})
# ---------------------------------------------------------------------------


def is_noncreature_nonland_card(card: Mapping[str, Any]) -> bool:
    """Return True if a graveyard card has neither the creature nor land card type."""
    types = _card_types_from_mapping(card)
    if not types:
        return False
    return "creature" not in types and "land" not in types


@dataclass(frozen=True, slots=True)
class FlameOnResult:
    target_object_id: str
    counters_added: int
    granted_keyword: str
    duration: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_object_id": self.target_object_id,
            "counters_added": self.counters_added,
            "granted_keyword": self.granted_keyword,
            "duration": self.duration,
        }


def resolve_flame_on(
    *,
    controller: str,
    target_object_id: str,
    graveyard_cards: Sequence[Mapping[str, Any]],
) -> FlameOnResult:
    """Resolve Flame On!'s spell effect (front:n1); Rebound (front:n2) is already exact."""
    _non_empty_str(controller, "controller")
    _non_empty_str(target_object_id, "target_object_id")
    count = sum(
        1
        for card in graveyard_cards
        if card.get("owner", controller) == controller and is_noncreature_nonland_card(card)
    )
    return FlameOnResult(
        target_object_id=target_object_id,
        counters_added=count,
        granted_keyword="flying",
        duration="until_end_of_turn",
    )


# ---------------------------------------------------------------------------
# 4. Galactus, Devourer of Worlds ({10})
# ---------------------------------------------------------------------------


def controls_silver_surfer_herald(
    permanents_you_control: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> bool:
    """Return True if ``controller`` controls a creature named Silver Surfer, Galactus's Herald."""
    for perm in permanents_you_control:
        if perm.get("controller") != controller:
            continue
        if perm.get("zone", "battlefield") != "battlefield":
            continue
        name = perm.get("name") or perm.get("printed_name")
        if name != SILVER_SURFER_HERALD_NAME:
            continue
        if "creature" in _card_types_from_mapping(perm):
            return True
    return False


@dataclass(frozen=True, slots=True)
class GalactusAttackRequirement:
    active: bool
    required_opponents: tuple[str, ...]
    suppressed_by_silver_surfer: bool
    max_opponent_life: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "active": self.active,
            "required_opponents": list(self.required_opponents),
            "suppressed_by_silver_surfer": self.suppressed_by_silver_surfer,
            "max_opponent_life": self.max_opponent_life,
        }


def compute_galactus_attack_requirement(
    *,
    controller: str,
    opponents_life: Mapping[str, int],
    permanents_you_control: Sequence[Mapping[str, Any]],
    can_attack: bool = True,
) -> GalactusAttackRequirement:
    """Compute Galactus's Insatiable Hunger attack requirement (CR 508.1d, 508.1e)."""
    _non_empty_str(controller, "controller")
    if controls_silver_surfer_herald(permanents_you_control, controller=controller):
        return GalactusAttackRequirement(
            active=False,
            required_opponents=(),
            suppressed_by_silver_surfer=True,
            max_opponent_life=None,
        )
    if not opponents_life or not can_attack:
        return GalactusAttackRequirement(
            active=False,
            required_opponents=(),
            suppressed_by_silver_surfer=False,
            max_opponent_life=None,
        )
    for seat, life in opponents_life.items():
        if seat == controller:
            raise ValueError("opponents_life must not include controller")
        if not isinstance(life, int) or isinstance(life, bool):
            raise ValueError(f"opponent life for {seat!r} must be an integer")
    max_life = max(opponents_life.values())
    tied = tuple(sorted(seat for seat, life in opponents_life.items() if life == max_life))
    return GalactusAttackRequirement(
        active=True,
        required_opponents=tied,
        suppressed_by_silver_surfer=False,
        max_opponent_life=max_life,
    )


def is_galactus_attack_declaration_legal(
    requirement: GalactusAttackRequirement,
    *,
    declared_defender: str | None,
    legal_attack_targets: Iterable[str],
) -> bool:
    """Verify whether declaring Galactus's attack satisfies Insatiable Hunger (CR 508.1d)."""
    legal = set(legal_attack_targets)
    if not requirement.active:
        return declared_defender is None or declared_defender in legal
    eligible_required = [opp for opp in requirement.required_opponents if opp in legal]
    if not eligible_required:
        # Cannot attack any required opponent (e.g. propaganda/ghostly prison/sphere restriction).
        return declared_defender is None or declared_defender in legal
    return declared_defender in eligible_required


# ---------------------------------------------------------------------------
# 5. Genesis Ultimatum ({G}{G}{U}{U}{U}{R}{R})
# ---------------------------------------------------------------------------


def is_permanent_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` has at least one permanent card type."""
    return bool(_card_types_from_mapping(card) & PERMANENT_TYPES)


def is_aura_card(card: Mapping[str, Any]) -> bool:
    """Return True if ``card`` is an Aura enchantment."""
    return "aura" in _extract_subtypes(str(card.get("type_line") or "")) or bool(card.get("is_aura"))


def _can_aura_legally_enchant(aura: Mapping[str, Any], candidate: Mapping[str, Any]) -> bool:
    """Check whether an Aura can legally attach to an existing battlefield permanent (CR 303.4f).

    Does NOT apply hexproof/shroud checks because entering without being cast does not target.
    """
    if candidate.get("zone", "battlefield") != "battlefield":
        return False
    enchant_types = aura.get("enchant_types")
    if enchant_types is None:
        return False
    allowed = {str(t).strip().casefold() for t in enchant_types if str(t).strip()}
    if not allowed:
        return False
    cand_types = _card_types_from_mapping(candidate)
    if not (cand_types & allowed):
        return False
    if aura.get("enchant_opponent_only") and candidate.get("controller") == aura.get("controller"):
        return False
    if aura.get("enchant_controller_only") and candidate.get("controller") != aura.get("controller"):
        return False
    return True


@dataclass(frozen=True, slots=True)
class GenesisUltimatumResult:
    controller: str
    looked_card_ids: tuple[str, ...]
    entered_battlefield_ids: tuple[str, ...]
    aura_attachments: dict[str, str]
    put_into_hand_ids: tuple[str, ...]
    revealed_hand_cards: bool
    exiled_self: bool
    deferred_etb_trigger_sources: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "looked_card_ids": list(self.looked_card_ids),
            "entered_battlefield_ids": list(self.entered_battlefield_ids),
            "aura_attachments": dict(self.aura_attachments),
            "put_into_hand_ids": list(self.put_into_hand_ids),
            "revealed_hand_cards": self.revealed_hand_cards,
            "exiled_self": self.exiled_self,
            "deferred_etb_trigger_sources": list(self.deferred_etb_trigger_sources),
        }


def resolve_genesis_ultimatum(
    *,
    controller: str,
    library_top_five: Sequence[Mapping[str, Any]],
    chosen_battlefield_ids: Sequence[str],
    existing_battlefield: Sequence[Mapping[str, Any]],
    aura_attach_choices: Mapping[str, str] | None = None,
) -> GenesisUltimatumResult:
    """Resolve Genesis Ultimatum honoring all 2020-04-17 and 2025-04-04 Scryfall rulings.

    Rulings enforced:
    1. Look at up to the top five cards of your library privately.
    2. Player may choose any number of permanent cards (including 0) to put onto the battlefield.
    3. Non-chosen cards go into hand without revealing them and without stating whether any were
       permanent cards (``revealed_hand_cards=False``).
    4. An Aura entering this way does not target (ignores hexproof), must legally match its
       ``enchant`` restriction on an *already existing* battlefield permanent (CR 303.4f), and
       CANNOT enchant anything else entering simultaneously via Genesis Ultimatum. If no legal
       attachment exists, the Aura goes to hand instead.
    5. Genesis Ultimatum is exiled as part of resolution before any ETB triggers are placed on
       the stack (``exiled_self=True``, ``deferred_etb_trigger_sources`` emitted after exile).
    """
    _non_empty_str(controller, "controller")
    looked = tuple(library_top_five[:5])
    by_id: dict[str, Mapping[str, Any]] = {}
    looked_ids: list[str] = []
    for card in looked:
        cid = _non_empty_str(card.get("object_id"), "library_top_five.object_id")
        if cid in by_id:
            raise ValueError(f"Duplicate card object_id in Genesis Ultimatum look: {cid!r}")
        by_id[cid] = card
        looked_ids.append(cid)

    existing_by_id = {
        _non_empty_str(p.get("object_id"), "existing_battlefield.object_id"): p
        for p in existing_battlefield
        if p.get("zone", "battlefield") == "battlefield"
    }
    attach_map = dict(aura_attach_choices or {})
    chosen_set = list(dict.fromkeys(chosen_battlefield_ids))

    entered_ids: list[str] = []
    aura_attachments: dict[str, str] = {}
    for cid in chosen_set:
        if cid not in by_id:
            raise ValueError(f"Chosen card {cid!r} is not among the looked-at top five cards")
        card = by_id[cid]
        if not is_permanent_card(card):
            raise ValueError(f"Chosen card {cid!r} is not a permanent card")
        if is_aura_card(card):
            target_id = attach_map.get(cid)
            if target_id is None:
                # No chosen attachment -> cannot legally enter, goes to hand instead.
                continue
            if target_id in by_id:
                raise ValueError(
                    f"Aura {cid!r} cannot enchant {target_id!r}, which is entering simultaneously"
                )
            candidate = existing_by_id.get(target_id)
            if candidate is None:
                continue
            aura_with_ctrl = dict(card)
            aura_with_ctrl.setdefault("controller", controller)
            if not _can_aura_legally_enchant(aura_with_ctrl, candidate):
                raise ValueError(
                    f"Aura {cid!r} cannot legally enchant {target_id!r} (CR 303.4f)"
                )
            aura_attachments[cid] = target_id
        entered_ids.append(cid)

    entered_set = set(entered_ids)
    hand_ids = tuple(cid for cid in looked_ids if cid not in entered_set)
    deferred_etb = tuple(
        cid for cid in entered_ids if by_id[cid].get("has_etb_trigger", False)
    )
    return GenesisUltimatumResult(
        controller=controller,
        looked_card_ids=tuple(looked_ids),
        entered_battlefield_ids=tuple(entered_ids),
        aura_attachments=aura_attachments,
        put_into_hand_ids=hand_ids,
        revealed_hand_cards=False,
        exiled_self=True,
        deferred_etb_trigger_sources=deferred_etb,
    )


__all__ = [
    "ALREADY_EXACT_CARDS",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "PERMANENT_TYPES",
    "RESIDUAL_CARDS",
    "SILVER_SURFER_HERALD_NAME",
    "WUBRG_COLORS",
    "FightForTheThroneDelayedTrigger",
    "FightForTheThroneResult",
    "FirstFamilyResult",
    "FlameOnResult",
    "GalactusAttackRequirement",
    "GenesisUltimatumResult",
    "collect_wubrg_colors",
    "compute_galactus_attack_requirement",
    "controls_silver_surfer_herald",
    "evaluate_fight_for_the_throne_delayed_trigger",
    "is_aura_card",
    "is_galactus_attack_declaration_legal",
    "is_noncreature_nonland_card",
    "is_permanent_card",
    "resolve_fight_for_the_throne",
    "resolve_first_family",
    "resolve_flame_on",
    "resolve_genesis_ultimatum",
    "state_replay_hash",
]
