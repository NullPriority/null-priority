"""Typed, rulings-faithful helpers for Stage A ``sa-49`` (6 Commander precon cards).

Cards covered (oracle texts and Scryfall rulings verified against ``candidate287``):
- **Necropolis Fiend** (``{7}{B}{B}``, 4/5 Creature — Demon):
  ``Delve`` (already compiled ``exact=True`` by baseline).
  ``Flying`` (already compiled ``exact=True`` by baseline).
  ``{X}, {T}, Exile X cards from your graveyard: Target creature gets -X/-X until end of turn.``
- **Neriv, Crackling Vanguard** (``{2}{R}{W}{B}``, 4/4 Legendary Creature — Spirit Dragon):
  ``Flying, deathtouch`` (already compiled ``exact=True`` by baseline).
  ``When Neriv enters, create two 1/1 red Goblin creature tokens.`` (already compiled ``exact=True``).
  ``Whenever Neriv attacks, exile a number of cards from the top of your library equal to the
  number of differently named tokens you control. During any turn you attacked with a commander,
  you may play those cards.``
- **Protector of the Wastes** (``{4}{W}{W}``, 5/5 Creature — Dragon):
  ``Flying`` (already compiled ``exact=True`` by baseline).
  ``When this creature enters or becomes monstrous, exile up to two target artifacts and/or
  enchantments controlled by different players.``
  ``{4}{W}: Monstrosity 3.`` (already compiled ``exact=True`` by baseline).
- **Reunion of the House** (``{5}{W}{W}``, Sorcery):
  ``Return any number of target creature cards with total power 10 or less from your graveyard
  to the battlefield. Exile Reunion of the House.``
- **Selvala's Stampede** (``{4}{G}{G}``, Sorcery):
  ``Council's dilemma — Starting with you, each player votes for wild or free. Reveal cards from
  the top of your library until you reveal a creature card for each wild vote. Put those creature
  cards onto the battlefield, then shuffle the rest into your library. You may put a permanent
  card from your hand onto the battlefield for each free vote.``
- **Shiko and Narset, Unified** (``{1}{U}{R}{W}``, 4/4 Legendary Creature — Human Spirit Dragon):
  ``Flying, vigilance`` (already compiled ``exact=True`` by baseline).
  ``Flurry — Whenever you cast your second spell each turn, copy that spell if it targets a
  permanent or player, and you may choose new targets for the copy. If you don't copy a spell
  this way, draw a card.``

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

FAMILY_ID = "p2-sa-49"
SCHEMA_VERSION = 1

FAMILY_CARDS: tuple[str, ...] = (
    "Necropolis Fiend",
    "Neriv, Crackling Vanguard",
    "Protector of the Wastes",
    "Reunion of the House",
    "Selvala's Stampede",
    "Shiko and Narset, Unified",
)

# Fragment capability IDs (one per residual node wired in p2_wire_sa_49.py).
CAPABILITY_NECROPOLIS_FIEND_ACTIVATED = "activated.exile_x_graveyard_target_minus_x_eot"
CAPABILITY_NERIV_ATTACK_EXILE = "trigger.attack.exile_top_distinct_tokens_play_if_commander_attacked"
CAPABILITY_PROTECTOR_EXILE_TRIGGER = (
    "trigger.etb_or_monstrous.exile_up_to_two_artifacts_enchantments_different_players"
)
CAPABILITY_REUNION_REANIMATE = "spell.reanimate_any_number_total_power_ten_or_less_exile_self"
CAPABILITY_SELVALAS_STAMPEDE = "spell.councils_dilemma_wild_reveal_creatures_free_hand_permanents"
CAPABILITY_SHIKO_NARSET_FLURRY = "trigger.flurry_copy_targeting_spell_or_draw_card"

REUNION_MAX_TOTAL_POWER = 10
PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


def _normalize_tokens(raw: Iterable[str]) -> frozenset[str]:
    return frozenset(
        item.strip().casefold()
        for item in raw
        if isinstance(item, str) and item.strip()
    )


def _split_type_line(type_line: str) -> tuple[frozenset[str], frozenset[str]]:
    """Split a Magic type line into ``(primary_types, subtypes)`` lowercased sets."""
    text = str(type_line or "")
    if "—" in text:
        left, right = text.split("—", 1)
    elif " - " in text:
        left, right = text.split(" - ", 1)
    else:
        left, right = text, ""
    return _normalize_tokens(left.split()), _normalize_tokens(right.split())


def _is_permanent_type_line(type_line: str) -> bool:
    primary, _ = _split_type_line(type_line)
    return bool(primary & PERMANENT_TYPES)


# ---------------------------------------------------------------------------
# 1. Necropolis Fiend
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NecropolisFiendResult:
    fizzled: bool
    x_value: int
    exiled_graveyard_ids: tuple[str, ...]
    target_ref: str | None
    power_delta: int
    toughness_delta: int
    duration: str


def resolve_necropolis_fiend_ability(
    *,
    announced_x: int,
    graveyard_card_ids: Sequence[str],
    target_ref: str | None,
    target_is_legal: bool = True,
) -> NecropolisFiendResult:
    """Resolve ``{X}, {T}, Exile X cards from your graveyard: Target creature gets -X/-X until end of turn.``

    - ``X`` must be a non-negative integer.
    - Exactly ``X`` distinct graveyard cards must be exiled as part of the activation cost.
    - If the target becomes illegal on resolution, the cost remains paid (cards stay exiled)
      and the effect does not apply.
    """
    if isinstance(announced_x, bool) or not isinstance(announced_x, int) or announced_x < 0:
        raise GameRuleError("Necropolis Fiend requires a non-negative integer X")
    exiled = tuple(str(cid) for cid in graveyard_card_ids)
    if len(exiled) != announced_x:
        raise GameRuleError(
            f"Necropolis Fiend cost requires exiling exactly X={announced_x} graveyard cards, got {len(exiled)}"
        )
    if len(set(exiled)) != len(exiled):
        raise GameRuleError("Necropolis Fiend cannot exile the same graveyard card twice")
    if not target_is_legal or not target_ref:
        return NecropolisFiendResult(
            fizzled=True,
            x_value=announced_x,
            exiled_graveyard_ids=exiled,
            target_ref=None,
            power_delta=0,
            toughness_delta=0,
            duration="none",
        )
    return NecropolisFiendResult(
        fizzled=False,
        x_value=announced_x,
        exiled_graveyard_ids=exiled,
        target_ref=target_ref,
        power_delta=-announced_x,
        toughness_delta=-announced_x,
        duration="until_end_of_turn",
    )


# ---------------------------------------------------------------------------
# 2. Neriv, Crackling Vanguard
# ---------------------------------------------------------------------------

def effective_token_english_name(token: Mapping[str, Any]) -> str:
    """Return a token's English name per Neriv's 2025-04-04 rulings.

    - Explicit ``name`` or ``is_copy`` uses that name directly.
    - Otherwise, subtypes joined by spaces plus ``" Token"`` (e.g., ``"Elf Token"``,
      ``"Goblin Token"``).
    """
    explicit = str(token.get("name") or "").strip()
    if explicit:
        return explicit
    type_line = str(token.get("type_line") or "")
    _, subtypes = _split_type_line(type_line)
    if subtypes:
        # Preserve deterministic ordering using the original subtype casing when available.
        right = type_line.split("—", 1)[1] if "—" in type_line else type_line.split(" - ", 1)[1]
        words = [w.strip() for w in right.split() if w.strip()]
        return " ".join(words) + " Token"
    return "Token"


def count_differently_named_tokens(tokens: Sequence[Mapping[str, Any]], *, controller: str) -> int:
    """Count distinct English names among tokens controlled by ``controller`` (ruling 2025-04-04)."""
    seen_names: set[str] = set()
    for token in tokens:
        if not bool(token.get("is_token", True)):
            continue
        if str(token.get("controller") or "") != controller:
            continue
        seen_names.add(effective_token_english_name(token))
    return len(seen_names)


@dataclass(frozen=True, slots=True)
class NerivAttackTriggerResult:
    distinct_token_count: int
    exiled_card_ids: tuple[str, ...]
    playable_card_ids: tuple[str, ...]


def resolve_neriv_attack_trigger(
    *,
    controller: str,
    controlled_tokens: Sequence[Mapping[str, Any]],
    library_top_card_ids: Sequence[str],
    attacked_with_commander_this_turn: bool,
) -> NerivAttackTriggerResult:
    """Resolve Neriv's attack trigger (rulings 2025-04-04).

    Exiles ``N`` cards from the top of the library where ``N`` is the number of
    differently named tokens controlled by ``controller``. During any turn in which
    ``controller`` attacked with a commander, those exiled cards may be played.
    """
    count = count_differently_named_tokens(controlled_tokens, controller=controller)
    exiled = tuple(str(cid) for cid in library_top_card_ids[:count])
    playable = exiled if attacked_with_commander_this_turn else ()
    return NerivAttackTriggerResult(
        distinct_token_count=count,
        exiled_card_ids=exiled,
        playable_card_ids=playable,
    )


# ---------------------------------------------------------------------------
# 3. Protector of the Wastes
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ProtectorExileResult:
    exiled_target_ids: tuple[str, ...]
    controllers: tuple[str, ...]


def _is_artifact_or_enchantment(type_line: str) -> bool:
    primary, _ = _split_type_line(type_line)
    return "artifact" in primary or "enchantment" in primary


def resolve_protector_exile_trigger(
    targets: Sequence[Mapping[str, Any]],
) -> ProtectorExileResult:
    """Resolve Protector of the Wastes' ETB or becomes-monstrous trigger.

    Exiles up to two target artifacts and/or enchantments controlled by different players.
    """
    if len(targets) > 2:
        raise GameRuleError(
            f"Protector of the Wastes can target at most two permanents, got {len(targets)}"
        )
    exiled_ids: list[str] = []
    seen_ids: set[str] = set()
    seen_controllers: list[str] = []
    for target in targets:
        tid = str(target.get("object_id") or target.get("card_id") or "")
        controller = str(target.get("controller") or "")
        type_line = str(target.get("type_line") or "")
        if not tid or not controller:
            raise GameRuleError("Protector of the Wastes target requires object_id and controller")
        if tid in seen_ids:
            raise GameRuleError(f"Protector of the Wastes duplicate target {tid!r}")
        if not _is_artifact_or_enchantment(type_line):
            raise GameRuleError(
                f"Protector of the Wastes target {tid!r} must be an artifact or enchantment"
            )
        if controller in seen_controllers:
            raise GameRuleError(
                f"Protector of the Wastes targets must be controlled by different players (duplicate {controller!r})"
            )
        seen_ids.add(tid)
        seen_controllers.append(controller)
        exiled_ids.append(tid)
    return ProtectorExileResult(
        exiled_target_ids=tuple(exiled_ids),
        controllers=tuple(seen_controllers),
    )


def apply_monstrosity_designation(
    *,
    is_monstrous: bool,
    plus_one_counters: int,
    monstrosity_n: int,
) -> tuple[bool, int, bool]:
    """Track monstrous designation (rulings 2025-04-04).

    Returns ``(new_is_monstrous, new_plus_one_counters, became_monstrous_now)``.
    Once a creature is monstrous, it cannot become monstrous again and receives no counters.
    """
    if is_monstrous:
        return True, plus_one_counters, False
    return True, plus_one_counters + monstrosity_n, True


# ---------------------------------------------------------------------------
# 4. Reunion of the House
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ReunionResolution:
    fizzled: bool
    returned_card_ids: tuple[str, ...]
    total_power: int
    self_destination: str


def resolve_reunion_of_the_house(
    targets: Sequence[Mapping[str, Any]],
) -> ReunionResolution:
    """Resolve Reunion of the House (rulings 2025-04-04).

    - Uses each creature card's power as it exists in the graveyard (including 0-power
      cards that will enter with counters or as copies).
    - If the total power of the targets exceeds 10 on resolution (for example because
      a ``*`` power CDA grew in the graveyard), the entire target selection is illegal:
      the spell fails to resolve, nothing is returned, and Reunion goes to its owner's
      graveyard instead of being exiled.
    """
    seen: set[str] = set()
    returned: list[str] = []
    total_power = 0
    for target in targets:
        cid = str(target.get("object_id") or target.get("card_id") or "")
        type_line = str(target.get("type_line") or "")
        primary, _ = _split_type_line(type_line)
        if not cid:
            raise GameRuleError("Reunion of the House target requires object_id")
        if cid in seen:
            raise GameRuleError(f"Reunion of the House duplicate target {cid!r}")
        if "creature" not in primary:
            raise GameRuleError(f"Reunion of the House target {cid!r} must be a creature card")
        power = target.get("power")
        if isinstance(power, bool) or not isinstance(power, int):
            raise GameRuleError(f"Reunion of the House target {cid!r} requires integer graveyard power")
        seen.add(cid)
        returned.append(cid)
        total_power += power

    if total_power > REUNION_MAX_TOTAL_POWER:
        return ReunionResolution(
            fizzled=True,
            returned_card_ids=(),
            total_power=total_power,
            self_destination="graveyard",
        )
    return ReunionResolution(
        fizzled=False,
        returned_card_ids=tuple(returned),
        total_power=total_power,
        self_destination="exile",
    )


# ---------------------------------------------------------------------------
# 5. Selvala's Stampede
# ---------------------------------------------------------------------------

VALID_STAMPEDE_VOTES: frozenset[str] = frozenset({"wild", "free"})


@dataclass(frozen=True, slots=True)
class SelvalasStampedeResult:
    wild_votes: int
    free_votes: int
    creatures_put_onto_battlefield: tuple[str, ...]
    shuffled_back_ids: tuple[str, ...]
    permanents_from_hand: tuple[str, ...]
    order: tuple[str, ...]


def resolve_selvalas_stampede(
    *,
    vote_order: Sequence[tuple[str, str]],
    library_cards: Sequence[Mapping[str, Any]],
    hand_permanent_choices: Sequence[Mapping[str, Any]] = (),
) -> SelvalasStampedeResult:
    """Resolve Selvala's Stampede (rulings 2016-08-23).

    - Starting with the controller, each player must vote for ``"wild"`` or ``"free"``
      (no abstaining). Each vote adds to the effect.
    - First, reveal cards from the top of the library until ``wild_votes`` creature cards
      are revealed (or the library runs out). Put those creatures onto the battlefield at
      the same time, then shuffle the remaining revealed cards back into the library.
    - Second, you may put up to ``free_votes`` permanent cards from your hand onto the
      battlefield.
    """
    wild_votes = 0
    free_votes = 0
    for player, vote in vote_order:
        if not player:
            raise GameRuleError("Selvala's Stampede vote requires a player identifier")
        normalized_vote = str(vote or "").strip().casefold()
        if normalized_vote not in VALID_STAMPEDE_VOTES:
            raise GameRuleError(
                f"Selvala's Stampede player {player!r} must vote 'wild' or 'free' (cannot abstain), got {vote!r}"
            )
        if normalized_vote == "wild":
            wild_votes += 1
        else:
            free_votes += 1

    creatures_found: list[str] = []
    other_revealed: list[str] = []
    if wild_votes > 0:
        for card in library_cards:
            cid = str(card.get("object_id") or card.get("card_id") or "")
            primary, _ = _split_type_line(str(card.get("type_line") or ""))
            if "creature" in primary:
                creatures_found.append(cid)
                if len(creatures_found) >= wild_votes:
                    break
            else:
                other_revealed.append(cid)

    if len(hand_permanent_choices) > free_votes:
        raise GameRuleError(
            f"Selvala's Stampede allows at most {free_votes} permanent cards from hand, got {len(hand_permanent_choices)}"
        )
    hand_puts: list[str] = []
    for card in hand_permanent_choices:
        cid = str(card.get("object_id") or card.get("card_id") or "")
        type_line = str(card.get("type_line") or "")
        if not _is_permanent_type_line(type_line):
            raise GameRuleError(
                f"Selvala's Stampede hand choice {cid!r} must be a permanent card, got {type_line!r}"
            )
        hand_puts.append(cid)

    return SelvalasStampedeResult(
        wild_votes=wild_votes,
        free_votes=free_votes,
        creatures_put_onto_battlefield=tuple(creatures_found),
        shuffled_back_ids=tuple(other_revealed),
        permanents_from_hand=tuple(hand_puts),
        order=("vote", "wild_creatures_enter", "shuffle_rest", "free_hand_permanents_enter"),
    )


# ---------------------------------------------------------------------------
# 6. Shiko and Narset, Unified
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FlurryResolution:
    triggered: bool
    copied_spell: bool
    drew_card: bool
    becomes_token_on_resolution: bool
    counts_as_created_token: bool
    counts_as_cast: bool
    preserves_x_and_modes: bool


def resolve_shiko_narset_flurry(
    *,
    spells_cast_this_turn_including_this: int,
    targets_permanent_or_player: bool,
    spell_type_line: str = "",
) -> FlurryResolution:
    """Resolve Shiko and Narset, Unified's flurry trigger (rulings 2025-04-04).

    - Triggers only on the second spell cast this turn (spells cast before Shiko and
      Narset entered count).
    - If that spell targets a permanent or player, you MUST copy it (even if no legal
      new targets exist); you cannot decline the copy to draw a card.
    - If the spell does not target a permanent or player, you draw a card.
    - The copy is created on the stack (not cast), preserves X/modes/additional costs,
      and if it is a permanent spell it resolves into a token that is not "created".
    """
    if spells_cast_this_turn_including_this != 2:
        return FlurryResolution(
            triggered=False,
            copied_spell=False,
            drew_card=False,
            becomes_token_on_resolution=False,
            counts_as_created_token=False,
            counts_as_cast=False,
            preserves_x_and_modes=False,
        )
    if targets_permanent_or_player:
        is_permanent = _is_permanent_type_line(spell_type_line)
        return FlurryResolution(
            triggered=True,
            copied_spell=True,
            drew_card=False,
            becomes_token_on_resolution=is_permanent,
            counts_as_created_token=False,
            counts_as_cast=False,
            preserves_x_and_modes=True,
        )
    return FlurryResolution(
        triggered=True,
        copied_spell=False,
        drew_card=True,
        becomes_token_on_resolution=False,
        counts_as_created_token=False,
        counts_as_cast=False,
        preserves_x_and_modes=False,
    )


__all__ = [
    "CAPABILITY_NECROPOLIS_FIEND_ACTIVATED",
    "CAPABILITY_NERIV_ATTACK_EXILE",
    "CAPABILITY_PROTECTOR_EXILE_TRIGGER",
    "CAPABILITY_REUNION_REANIMATE",
    "CAPABILITY_SELVALAS_STAMPEDE",
    "CAPABILITY_SHIKO_NARSET_FLURRY",
    "FAMILY_CARDS",
    "FAMILY_ID",
    "FlurryResolution",
    "NecropolisFiendResult",
    "NerivAttackTriggerResult",
    "PERMANENT_TYPES",
    "ProtectorExileResult",
    "REUNION_MAX_TOTAL_POWER",
    "ReunionResolution",
    "SCHEMA_VERSION",
    "SelvalasStampedeResult",
    "VALID_STAMPEDE_VOTES",
    "apply_monstrosity_designation",
    "count_differently_named_tokens",
    "effective_token_english_name",
    "resolve_necropolis_fiend_ability",
    "resolve_neriv_attack_trigger",
    "resolve_protector_exile_trigger",
    "resolve_reunion_of_the_house",
    "resolve_selvalas_stampede",
    "resolve_shiko_narset_flurry",
]
