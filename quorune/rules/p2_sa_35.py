"""Runtime rule helpers for Stage A ``sa-35`` (6 newest Commander precon cards).

Residual cards wired (5 cards, 6 faces, 6 nodes):
- Lorehold Archivist // Restore Relic:
  - Lorehold Archivist:n2 (upkeep intervening-if >=3 artifact/creature cards in GY -> becomes prepared)
  - Restore Relic:n1 (exile target artifact/creature card from GY, create token copy of printed card)
- Muddle, the Ever-Changing:
  - front:n1 (cast instant/sorcery -> becomes copy of up to one target nonlegendary creature you control until EOT, except it has myriad)
- Nev, the Practical Dean:
  - front:n2 (first spell with {X} in mana cost each turn -> put X +1/+1 counters on Nev)
- Prismari Pianist:
  - front:n1 (cast instant/sorcery -> create 1/1 blue and red Elemental token, or 3 if MV >= 5)
- Quintorius, Loremaster:
  - front:n2 (end step -> exile target noncreature, nonland card from GY, create 3/2 red and white Spirit token)
  - front:n3 (activated linked exile free cast this turn + spell-to-GY -> bottom of owner's library replacement)

Already exact (NO handler registered, NO helpers):
- Mana Bloom (all 3 nodes exact in oracle_ir)
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FAMILY_CARDS: tuple[str, ...] = (
    "Lorehold Archivist",
    "Restore Relic",
    "Muddle, the Ever-Changing",
    "Nev, the Practical Dean",
    "Prismari Pianist",
    "Quintorius, Loremaster",
)

ALREADY_EXACT_CARDS: tuple[str, ...] = ("Mana Bloom",)

CARD_ORACLE_IDS: dict[str, str] = {
    "Lorehold Archivist // Restore Relic": "a371d035-488e-4b3d-81de-ee7859452c0e",
    "Mana Bloom": "7c699180-d18e-4599-acd1-27b951d82136",
    "Muddle, the Ever-Changing": "9a8f6e5e-6cde-49df-861c-a26cb09c9b12",
    "Nev, the Practical Dean": "42750e30-d022-4623-a290-d91fa80721c9",
    "Prismari Pianist": "f58117e4-ba85-41b8-8fd5-4245716a84dc",
    "Quintorius, Loremaster": "c3d38129-b955-4fb5-8486-095f918935b9",
}


def _primary_types(type_line: str) -> frozenset[str]:
    left = str(type_line).split("—", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


def _is_artifact_or_creature(type_line: str) -> bool:
    types = _primary_types(type_line)
    return "artifact" in types or "creature" in types


def _is_noncreature_nonland(type_line: str) -> bool:
    types = _primary_types(type_line)
    return bool(types) and "creature" not in types and "land" not in types


# ---------------------------------------------------------------------------
# Lorehold Archivist // Restore Relic
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PreparedSpellCopyState:
    """Tracks the prepared status and linked exile copy of a preparation permanent."""

    permanent_id: str
    controller: str
    prepare_spell_name: str
    prepare_spell_base_characteristics: dict[str, Any]
    is_prepared: bool = False
    exiled_copy_id: str | None = None


def check_lorehold_archivist_upkeep_condition(graveyard_type_lines: Sequence[str]) -> bool:
    """Intervening-if check: at least 3 artifact and/or creature cards in your graveyard."""
    count = sum(1 for tl in graveyard_type_lines if _is_artifact_or_creature(tl))
    return count >= 3


def resolve_lorehold_archivist_upkeep_trigger(
    state: PreparedSpellCopyState,
    *,
    graveyard_type_lines_at_trigger: Sequence[str],
    graveyard_type_lines_at_resolution: Sequence[str],
    has_prepare_spell: bool = True,
    copy_id: str | None = None,
) -> dict[str, Any]:
    """Resolve Lorehold Archivist's upkeep intervening-if trigger.

    Enforces WotC rulings:
    - Intervening-if checked at trigger time and again at resolution.
    - A creature without a prepare spell can't become prepared.
    - A creature that is already prepared can't become prepared a second time.
    - Becoming prepared creates a copy of the prepare spell's base characteristics in exile
      (ignoring copy exceptions applied to the creature).
    - Copy remains in exile while the permanent is on the battlefield and prepared; it does
      not cease to exist as a state-based action.
    """
    if not check_lorehold_archivist_upkeep_condition(graveyard_type_lines_at_trigger):
        return {"triggered": False, "resolved": False, "state": state, "created_exile_copy": False}
    if not check_lorehold_archivist_upkeep_condition(graveyard_type_lines_at_resolution):
        return {"triggered": True, "resolved": False, "state": state, "created_exile_copy": False}
    if not has_prepare_spell or state.is_prepared:
        return {"triggered": True, "resolved": True, "state": state, "created_exile_copy": False}
    new_copy_id = copy_id or f"prepare-copy:{state.permanent_id}"
    next_state = PreparedSpellCopyState(
        permanent_id=state.permanent_id,
        controller=state.controller,
        prepare_spell_name=state.prepare_spell_name,
        prepare_spell_base_characteristics=dict(state.prepare_spell_base_characteristics),
        is_prepared=True,
        exiled_copy_id=new_copy_id,
    )
    return {
        "triggered": True,
        "resolved": True,
        "state": next_state,
        "created_exile_copy": True,
        "exile_copy_characteristics": dict(state.prepare_spell_base_characteristics),
        "is_copiable_prepared_status": False,
        "sba_clears_exile_copy": False,
    }


def cast_prepared_spell_copy(
    state: PreparedSpellCopyState,
    *,
    casting_player: str,
    on_battlefield: bool = True,
) -> dict[str, Any]:
    """Cast a prepared creature's exiled spell copy (only by current controller).

    Casting the copy unprepares the permanent immediately on cast, even if the spell
    later fizzles due to illegal targets. Casting this way is not an alternative cost.
    """
    if not on_battlefield or not state.is_prepared or state.exiled_copy_id is None:
        return {"cast": False, "reason": "not_prepared", "state": state}
    if casting_player != state.controller:
        return {"cast": False, "reason": "not_current_controller", "state": state}
    next_state = PreparedSpellCopyState(
        permanent_id=state.permanent_id,
        controller=state.controller,
        prepare_spell_name=state.prepare_spell_name,
        prepare_spell_base_characteristics=dict(state.prepare_spell_base_characteristics),
        is_prepared=False,
        exiled_copy_id=None,
    )
    return {
        "cast": True,
        "cast_copy_id": state.exiled_copy_id,
        "is_alternative_cost": False,
        "state": next_state,
    }


def resolve_restore_relic_spell(
    *,
    target_card: Mapping[str, Any] | None,
    target_in_controller_graveyard: bool,
    target_legal: bool = True,
) -> dict[str, Any]:
    """Resolve Restore Relic: exile target artifact/creature card from your graveyard and create a token copy.

    Enforces WotC rulings:
    - Token copies printed characteristics only (ignores prior permanent state).
    - If copied card has {X} in its mana cost, X is 0.
    - Token retains ETB / as-enters / enters-with abilities of the printed card.
    - If target is missing/illegal or not an artifact/creature card in your graveyard, nothing happens.
    """
    if target_card is None or not target_legal or not target_in_controller_graveyard:
        return {"resolved": False, "exiled": False, "token_created": False, "token": None}
    type_line = str(target_card.get("type_line") or "")
    if not _is_artifact_or_creature(type_line):
        return {"resolved": False, "exiled": False, "token_created": False, "token": None}
    printed = dict(target_card.get("printed_characteristics") or target_card)
    mana_cost = str(printed.get("mana_cost") or "")
    token = {
        "name": printed.get("name"),
        "type_line": printed.get("type_line"),
        "mana_cost": mana_cost,
        "power": printed.get("power"),
        "toughness": printed.get("toughness"),
        "oracle_text": printed.get("oracle_text", ""),
        "is_token": True,
        "copied_from_printed_only": True,
        "x_value": 0 if "{X}" in mana_cost else None,
        "copies_prior_object_state": False,
    }
    return {
        "resolved": True,
        "exiled": True,
        "token_created": True,
        "token": token,
    }


# ---------------------------------------------------------------------------
# Muddle, the Ever-Changing
# ---------------------------------------------------------------------------


def resolve_muddle_cast_trigger(
    *,
    target_creature: Mapping[str, Any] | None,
    target_controlled_by_you: bool,
    target_legal: bool = True,
) -> dict[str, Any]:
    """Resolve Muddle, the Ever-Changing's instant/sorcery cast trigger.

    Enforces WotC rulings:
    - Up to one target nonlegendary creature you control; illegal target fizzles with no myriad.
    - Copies printed characteristics (or underlying copiable values if target is copying something
      else / is a token), ignoring tapped status, counters, Auras/Equipment, and non-copy effects.
    - Grants myriad until end of turn; Muddle does not have its own triggered ability while copying.
    - Neither enters nor leaves the battlefield (no ETB/LTB triggers on Muddle).
    """
    if target_creature is None:
        return {"resolved": True, "became_copy": False, "has_myriad": False, "reason": "no_target_chosen"}
    if not target_legal or not target_controlled_by_you:
        return {"resolved": False, "became_copy": False, "has_myriad": False, "reason": "illegal_target"}
    type_line = str(target_creature.get("type_line") or "")
    types = _primary_types(type_line)
    if "legendary" in types or "creature" not in types:
        return {"resolved": False, "became_copy": False, "has_myriad": False, "reason": "must_be_nonlegendary_creature"}
    # Use underlying copiable values if the target is itself copying something or is a token
    source_chars = dict(target_creature.get("copiable_values") or target_creature)
    return {
        "resolved": True,
        "became_copy": True,
        "has_myriad": True,
        "duration": "end_of_turn",
        "retains_own_trigger": False,
        "triggers_etb_or_ltb": False,
        "copies_non_copy_state": False,
        "copiable_characteristics": {
            "name": source_chars.get("name"),
            "type_line": source_chars.get("type_line"),
            "mana_cost": source_chars.get("mana_cost"),
            "power": source_chars.get("power"),
            "toughness": source_chars.get("toughness"),
            "oracle_text": source_chars.get("oracle_text", ""),
        },
        "keywords": ("myriad",),
    }


def resolve_muddle_myriad_tokens(
    *,
    defending_player: str,
    opponents: Sequence[str],
    attack_choices: Mapping[str, str] | None = None,
    token_multiplier: int = 1,
) -> dict[str, Any]:
    """Compute myriad token creation for each opponent other than defending player.

    - If defending player is the only opponent, zero tokens are created.
    - Each token may attack the opponent or a planeswalker they control (never a battle).
    - Tokens enter tapped and attacking without being declared as attackers (no attack triggers).
    - Tokens are exiled at end of combat.
    """
    other_opponents = [opp for opp in opponents if opp != defending_player]
    if not other_opponents or token_multiplier <= 0:
        return {"tokens": (), "triggers_attack_abilities": False, "exile_at": "end_of_combat"}
    tokens: list[dict[str, Any]] = []
    for opp in other_opponents:
        for idx in range(token_multiplier):
            target = (attack_choices or {}).get(opp, opp)
            if target.startswith("battle:"):
                raise ValueError("Myriad tokens cannot attack a battle")
            tokens.append(
                {
                    "opponent": opp,
                    "attacking": target,
                    "tapped": True,
                    "declared_as_attacker": False,
                    "copy_index": idx,
                }
            )
    return {
        "tokens": tuple(tokens),
        "all_enter_simultaneously": True,
        "triggers_attack_abilities": False,
        "exile_at": "end_of_combat",
    }


# ---------------------------------------------------------------------------
# Nev, the Practical Dean
# ---------------------------------------------------------------------------


def resolve_nev_first_x_spell_trigger(
    *,
    nev_on_battlefield: bool,
    spell_mana_cost: str,
    chosen_x: int,
    x_spells_cast_this_turn_including_this: int,
) -> dict[str, Any]:
    """Resolve Nev, the Practical Dean's triggered ability on casting a spell with {X}.

    Enforces WotC ruling:
    - Counts the controller's first spell with {X} in its mana cost each turn, even if that
      first spell was cast before Nev entered the battlefield.
    - If it is the first such spell this turn and Nev is on the battlefield, put X +1/+1
      counters on Nev.
    """
    has_x = "{X}" in str(spell_mana_cost)
    if not has_x:
        return {"triggered": False, "counters_added": 0, "reason": "no_x_in_mana_cost"}
    if x_spells_cast_this_turn_including_this != 1:
        return {"triggered": False, "counters_added": 0, "reason": "not_first_x_spell_this_turn"}
    if not nev_on_battlefield:
        return {"triggered": False, "counters_added": 0, "reason": "nev_not_on_battlefield"}
    amount = max(0, int(chosen_x))
    return {"triggered": True, "counters_added": amount, "counter_type": "+1/+1"}


# ---------------------------------------------------------------------------
# Prismari Pianist
# ---------------------------------------------------------------------------


def resolve_prismari_pianist_trigger(
    *,
    spell_type_line: str,
    base_mana_value: int,
    chosen_x: int = 0,
    x_count_in_mana_cost: int = 0,
) -> dict[str, Any]:
    """Resolve Prismari Pianist's instant/sorcery cast trigger.

    Enforces WotC rulings:
    - Triggers on instant or sorcery spells.
    - Mana value uses only mana cost (ignoring alternative/additional costs, increases, reductions).
    - For spells on the stack with {X} in their mana costs, use chosen X to compute mana value.
    - Creates 1 1/1 blue and red Elemental token, or 3 if mana value >= 5.
    """
    types = _primary_types(spell_type_line)
    if "instant" not in types and "sorcery" not in types:
        return {"triggered": False, "token_count": 0, "token": None}
    effective_mv = int(base_mana_value) + (max(0, int(chosen_x)) * max(0, int(x_count_in_mana_cost)))
    count = 3 if effective_mv >= 5 else 1
    return {
        "triggered": True,
        "effective_mana_value": effective_mv,
        "token_count": count,
        "resolves_even_if_spell_countered": True,
        "token": {
            "power": 1,
            "toughness": 1,
            "colors": ("U", "R"),
            "subtypes": ("Elemental",),
            "types": ("Creature",),
        },
    }


# ---------------------------------------------------------------------------
# Quintorius, Loremaster
# ---------------------------------------------------------------------------


def resolve_quintorius_end_step_trigger(
    *,
    target_card: Mapping[str, Any] | None,
    target_in_controller_graveyard: bool,
    target_legal: bool = True,
    source_id: str = "quintorius",
) -> dict[str, Any]:
    """Resolve Quintorius, Loremaster's end-step trigger.

    Enforces WotC rulings:
    - Target must be a noncreature, nonland card in your graveyard.
    - If target is illegal at resolution, the ability fizzles and NO Spirit token is created.
    - On resolution, exile the card linked to Quintorius and create a 3/2 red and white Spirit token.
    """
    if target_card is None or not target_legal or not target_in_controller_graveyard:
        return {"resolved": False, "exiled_linked": False, "spirit_token_created": False, "token": None}
    type_line = str(target_card.get("type_line") or "")
    if not _is_noncreature_nonland(type_line):
        return {"resolved": False, "exiled_linked": False, "spirit_token_created": False, "token": None}
    return {
        "resolved": True,
        "exiled_linked": True,
        "linked_source_id": source_id,
        "exiled_card_id": target_card.get("id") or target_card.get("name"),
        "spirit_token_created": True,
        "token": {
            "power": 3,
            "toughness": 2,
            "colors": ("R", "W"),
            "subtypes": ("Spirit",),
            "types": ("Creature",),
        },
    }


def resolve_quintorius_activated_ability(
    *,
    target_card: Mapping[str, Any] | None,
    exiled_by_quintorius_trigger: bool,
    target_legal: bool = True,
    has_x_in_mana_cost: bool = False,
) -> dict[str, Any]:
    """Resolve Quintorius, Loremaster's linked activated ability.

    Enforces WotC rulings:
    - Linked strictly to Quintorius's triggered ability (cannot target a Spirit exiled by
      a replacement effect when sacrificed to pay this activation cost).
    - Grants permission to cast the card this turn without paying its mana cost.
    - If the card has {X} in its mana cost, X must be 0.
    - Alternative costs cannot be used; optional/mandatory additional costs may/must be paid.
    - Normal timing rules apply.
    - Replacement effect: if that spell would be put into a graveyard, put it on the bottom
      of its owner's library instead.
    """
    if target_card is None or not target_legal or not exiled_by_quintorius_trigger:
        return {"resolved": False, "cast_permission_granted": False, "reason": "not_linked_exile"}
    return {
        "resolved": True,
        "cast_permission_granted": True,
        "without_paying_mana_cost": True,
        "duration": "this_turn",
        "forced_x_value": 0 if has_x_in_mana_cost else None,
        "allows_alternative_cost": False,
        "allows_additional_costs": True,
        "respects_timing_rules": True,
        "graveyard_replacement_destination": "owner_library_bottom",
    }
