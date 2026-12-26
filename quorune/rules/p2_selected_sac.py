"""Shared-mechanic helpers for P2 selected sacrifice & discard engines.

Covers the ``p2-sel-sac`` family:
- Audacious Reshapers
- Grimoire of the Dead
- Mercurial Chemister
- Titan Hunter
- Turntimber Sower
- Bag of Devouring
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import random
import re
from typing import Any

from ..errors import GameRuleError
from ..sacrifice_prohibition_model import sacrifice_is_prohibited
from ..zone_trigger_events import ZoneTransitionKind
from .exile_piles import EXILE_PILE_TAG_ANNOTATION, ExileProvenanceKind
from .p2_library_ops import move_to_bottom_in_place, peek_top_cards, sha256_seeded_rng
from .source_references import SourceReferenceSpec


FAMILY_ID = "p2-sel-sac"

GRIMOIRE_BLACK_ZOMBIE_ANNOTATION = "p2_grimoire_black_zombie_v1"
BAG_EXILE_PILE_PREFIX = "bag-of-devouring:"

TARGET_CARDS: tuple[str, ...] = (
    "Audacious Reshapers",
    "Grimoire of the Dead",
    "Mercurial Chemister",
    "Titan Hunter",
    "Turntimber Sower",
    "Bag of Devouring",
)

CAPABILITY_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "Audacious Reshapers": (
        "zone.change.destination_replacement",
        "library.select.reveal_until_controller",
        "library.select.battlefield_controller",
        "damage.amount.positive",
        "damage.result.player_life",
    ),
    "Grimoire of the Dead": (
        "zone.change.destination_replacement",
        "counter.lifecycle.fixed_placement",
    ),
    "Mercurial Chemister": (
        "zone.draw.library_to_hand",
        "damage.amount.positive",
        "damage.result.creature_mark",
    ),
    "Titan Hunter": (
        "zone.change.destination_replacement",
        "trigger.placement.apnap",
    ),
    "Turntimber Sower": (
        "trigger.event.normalized_zone_change",
        "token.creation.fixed_definition",
        "zone.change.destination_replacement",
    ),
    "Bag of Devouring": (
        "zone.change.destination_replacement",
        "zone.draw.library_to_hand",
        "permanent.exile.effect",
        "trigger.event.normalized_zone_change",
    ),
}


@dataclass(frozen=True)
class SelectedSacrificeCostSpec:
    """Reusable specification for activated sacrifice costs."""

    required_types: tuple[str, ...]
    count: int = 1
    exclude_source: bool = False
    allow_source: bool = True
    tap_source: bool = False
    mana_cost: str = ""
    remove_counter_kind: str | None = None
    remove_counter_count: int = 0

    def matches_card_types(self, card_types: set[str] | frozenset[str]) -> bool:
        return any(t in card_types for t in self.required_types)


@dataclass(frozen=True)
class SelectedDiscardCostSpec:
    """Reusable specification for activated discard costs."""

    mana_cost: str = ""
    tap_source: bool = False
    count: int = 1


@dataclass(frozen=True)
class ClauseMatch:
    """Structured result from matching an Oracle ability clause in this family."""

    card_name: str
    ability_kind: str  # "activated" | "triggered"
    mechanic_id: str
    params: dict[str, Any]


def _normalize_clause(text: str) -> str:
    cleaned = " ".join(text.replace("\u2019", "'").replace("’", "'").split())
    return re.sub(r"^[A-Z][A-Za-z' ]{0,40} [\u2014—-] ", "", cleaned)


def _source_matches(candidate: str, *, card_name: str, generic_nouns: tuple[str, ...]) -> bool:
    lowered = candidate.strip().casefold()
    if lowered in generic_nouns:
        return True
    return SourceReferenceSpec(card_name).matches(candidate.strip())


def _match_audacious_reshapers_clause(norm: str, *, card_name: str) -> ClauseMatch | None:
    # Audacious Reshapers: {T}, Sacrifice an artifact: Reveal until artifact...
    m = re.fullmatch(
        r"\{T\}, Sacrifice an artifact: Reveal cards from the top of your library until you reveal an "
        r"artifact card\. Put that card onto the battlefield and the rest on the bottom of your library "
        r"in a random order\. (?P<src>.+?) deals damage to you equal to the number of cards revealed this way\.",
        norm,
        re.IGNORECASE,
    )
    if m and _source_matches(m.group("src"), card_name=card_name, generic_nouns=("this creature",)):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="activated",
            mechanic_id="sel_sac.reveal_until_artifact_damage",
            params={
                "cost": SelectedSacrificeCostSpec(required_types=("artifact",), tap_source=True),
            },
        )
    return None


def _match_grimoire_of_the_dead_clause(norm: str, *, card_name: str) -> ClauseMatch | None:
    # Grimoire of the Dead (1): {1}, {T}, Discard a card: Put a study counter on <source>.
    m = re.fullmatch(
        r"\{1\}, \{T\}, Discard a card: Put a study counter on (?P<src>.+?)\.",
        norm,
        re.IGNORECASE,
    )
    if m and _source_matches(m.group("src"), card_name=card_name, generic_nouns=("this artifact",)):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="activated",
            mechanic_id="sel_discard.put_study_counter",
            params={
                "cost": SelectedDiscardCostSpec(mana_cost="{1}", tap_source=True, count=1),
                "counter_kind": "study",
                "counter_count": 1,
            },
        )

    # Grimoire of the Dead (2): {T}, Remove three study counters from <source> and sacrifice it: ...
    m = re.fullmatch(
        r"\{T\}, Remove three study counters from (?P<src>.+?) and sacrifice it: Put all creature "
        r"cards from all graveyards onto the battlefield under your control\. They're black Zombies "
        r"in addition to their other colors and types\.",
        norm,
        re.IGNORECASE,
    )
    if m and _source_matches(m.group("src"), card_name=card_name, generic_nouns=("this artifact",)):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="activated",
            mechanic_id="sel_sac.reanimate_all_creatures_black_zombies",
            params={
                "cost": SelectedSacrificeCostSpec(
                    required_types=("artifact",),
                    tap_source=True,
                    remove_counter_kind="study",
                    remove_counter_count=3,
                ),
            },
        )
    return None


def _match_mercurial_chemister_clause(norm: str, *, card_name: str) -> ClauseMatch | None:
    # Mercurial Chemister (1): {U}, {T}: Draw two cards.
    if re.fullmatch(r"\{U\}, \{T\}: Draw two cards\.", norm, re.IGNORECASE):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="activated",
            mechanic_id="sel_tap.draw_two_cards",
            params={"mana_cost": "{U}", "tap_source": True, "draw_count": 2},
        )

    # Mercurial Chemister (2): {R}, {T}, Discard a card: <source> deals damage to target creature equal to ...
    m = re.fullmatch(
        r"\{R\}, \{T\}, Discard a card: (?P<src>.+?) deals damage to target creature equal to the "
        r"discarded card's mana value\.",
        norm,
        re.IGNORECASE,
    )
    if m and _source_matches(m.group("src"), card_name=card_name, generic_nouns=("this creature",)):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="activated",
            mechanic_id="sel_discard.damage_target_creature_mv",
            params={
                "cost": SelectedDiscardCostSpec(mana_cost="{R}", tap_source=True, count=1),
            },
        )
    return None


def _match_titan_hunter_clause(norm: str, *, card_name: str) -> ClauseMatch | None:
    # Titan Hunter (1): At the beginning of each player's end step, if no creatures died this turn, ...
    m = re.fullmatch(
        r"At the beginning of each player's end step, if no creatures died this turn, "
        r"(?P<src>.+?) deals 4 damage to that player\.",
        norm,
        re.IGNORECASE,
    )
    if m and _source_matches(m.group("src"), card_name=card_name, generic_nouns=("this creature",)):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="triggered",
            mechanic_id="end_step.no_creatures_died_damage_4",
            params={"damage": 4},
        )

    # Titan Hunter (2): {1}{B}, Sacrifice a creature: You gain 4 life.
    if re.fullmatch(r"\{1\}\{B\}, Sacrifice a creature: You gain 4 life\.", norm, re.IGNORECASE):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="activated",
            mechanic_id="sel_sac.gain_life_4",
            params={
                "cost": SelectedSacrificeCostSpec(
                    required_types=("creature",),
                    mana_cost="{1}{B}",
                    allow_source=True,
                ),
                "life_gain": 4,
            },
        )
    return None


def _match_turntimber_sower_clause(norm: str, *, card_name: str) -> ClauseMatch | None:
    # Turntimber Sower (1): Whenever one or more land cards are put into your graveyard from anywhere, ...
    if re.fullmatch(
        r"Whenever one or more land cards are put into your graveyard from anywhere, "
        r"create a 0/1 green Plant creature token\.",
        norm,
        re.IGNORECASE,
    ):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="triggered",
            mechanic_id="gy_batch.land_cards_create_plant",
            params={"token_name": "Plant", "power": "0", "toughness": "1", "colors": ["G"]},
        )

    # Turntimber Sower (2): {G}, Sacrifice three creatures: Return target land card from your graveyard to your hand.
    if re.fullmatch(
        r"\{G\}, Sacrifice three creatures: Return target land card from your graveyard to your hand\.",
        norm,
        re.IGNORECASE,
    ):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="activated",
            mechanic_id="sel_sac.three_creatures_return_land",
            params={
                "cost": SelectedSacrificeCostSpec(
                    required_types=("creature",),
                    count=3,
                    mana_cost="{G}",
                ),
            },
        )
    return None


def _match_bag_of_devouring_clause(norm: str, *, card_name: str) -> ClauseMatch | None:
    # Bag of Devouring (1): Whenever you sacrifice another nontoken artifact or creature, exile it.
    if re.fullmatch(
        r"Whenever you sacrifice another nontoken artifact or creature, exile it\.",
        norm,
        re.IGNORECASE,
    ):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="triggered",
            mechanic_id="sel_sac.exile_another_nontoken_artifact_or_creature",
            params={"required_types": ("artifact", "creature"), "exclude_source": True, "nontoken": True},
        )

    # Bag of Devouring (2): {2}, {T}, Sacrifice another artifact or creature: Draw a card.
    if re.fullmatch(
        r"\{2\}, \{T\}, Sacrifice another artifact or creature: Draw a card\.",
        norm,
        re.IGNORECASE,
    ):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="activated",
            mechanic_id="sel_sac.another_artifact_or_creature_draw",
            params={
                "cost": SelectedSacrificeCostSpec(
                    required_types=("artifact", "creature"),
                    exclude_source=True,
                    tap_source=True,
                    mana_cost="{2}",
                ),
                "draw_count": 1,
            },
        )

    # Bag of Devouring (3): {3}, {T}, Sacrifice this artifact: Roll a d10. Return up to X cards ...
    if re.fullmatch(
        r"\{3\}, \{T\}, Sacrifice this artifact: Roll a d10\. Return up to X cards from among "
        r"cards exiled with this artifact to their owners' hands, where X is the result\.",
        norm,
        re.IGNORECASE,
    ):
        return ClauseMatch(
            card_name=card_name,
            ability_kind="activated",
            mechanic_id="sel_sac.d10_return_linked_exile",
            params={
                "cost": SelectedSacrificeCostSpec(
                    required_types=("artifact",),
                    tap_source=True,
                    mana_cost="{3}",
                ),
                "die_sides": 10,
            },
        )
    return None


def match_p2_selected_sac_clause(text: str, *, card_name: str) -> ClauseMatch | None:
    """Match any Oracle ability clause belonging to the ``p2-sel-sac`` family."""
    norm = _normalize_clause(text)
    for matcher in (
        _match_audacious_reshapers_clause,
        _match_grimoire_of_the_dead_clause,
        _match_mercurial_chemister_clause,
        _match_titan_hunter_clause,
        _match_turntimber_sower_clause,
        _match_bag_of_devouring_clause,
    ):
        matched = matcher(norm, card_name=card_name)
        if matched is not None:
            return matched
    return None


def analyze_card_clauses(oracle_text: str, *, card_name: str) -> tuple[ClauseMatch, ...]:
    """Parse all lines of ``oracle_text`` and return matched ``p2-sel-sac`` clauses."""
    matches: list[ClauseMatch] = []
    for line in oracle_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        match = match_p2_selected_sac_clause(stripped, card_name=card_name)
        if match is not None:
            matches.append(match)
    return tuple(matches)


def _card_types(host, card) -> set[str]:
    data = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(data.get("type_line") or ""))
    return {t.casefold() for t in types}


def _require_battlefield_source(host, source_object_id: str, actor: str, *, require_untapped: bool = False):
    source = host.state.cards.get(source_object_id)
    if source is None or source.zone != "battlefield" or source.phased_out:
        raise GameRuleError("Source permanent must be on the battlefield")
    if source.controller != actor:
        raise GameRuleError("Actor does not control the source permanent")
    if require_untapped and getattr(source, "tapped", False):
        raise GameRuleError("Source permanent is already tapped")
    return source


def _require_sacrifice_candidate(
    host,
    object_id: str,
    actor: str,
    *,
    required_types: tuple[str, ...],
    source_object_id: str | None = None,
    exclude_source: bool = False,
):
    card = host.state.cards.get(object_id)
    if card is None or card.zone != "battlefield" or card.phased_out:
        raise GameRuleError("Sacrifice target must be a permanent on the battlefield")
    if card.controller != actor:
        raise GameRuleError("Actor does not control the permanent to sacrifice")
    if exclude_source and source_object_id is not None and card.object_id == source_object_id:
        raise GameRuleError("Cannot sacrifice this permanent to pay this cost")
    types = _card_types(host, card)
    if not any(t in types for t in required_types):
        raise GameRuleError(f"Permanent must be one of types {required_types}")
    if sacrifice_is_prohibited(host.state, card):
        raise GameRuleError("Sacrificing this permanent is prohibited")
    return card


def _sacrifice_card(host, card, *, reason: str) -> bool:
    """Move a permanent to graveyard as a sacrifice. Returns True iff CR 701.17a succeeded."""
    from ..zone_transitions import ZoneTransitionOwner

    prior_identity = card.logical_object_id
    ZoneTransitionOwner(host).move_card(
        card.object_id,
        "graveyard",
        reason=reason,
        semantic_events=True,
        transition_kind=ZoneTransitionKind.SACRIFICE,
    )
    after = host.state.cards.get(card.object_id)
    return not (
        after is not None
        and after.zone == "battlefield"
        and after.logical_object_id == prior_identity
    )


def _discard_card(host, object_id: str, actor: str, *, reason: str):
    """Validate and discard a card from ``actor``'s hand."""
    from ..zone_transitions import ZoneTransitionOwner

    card = host.state.cards.get(object_id)
    if card is None or card.zone != "hand" or card.owner != actor:
        raise GameRuleError("Discarded card must be in actor's hand")
    ZoneTransitionOwner(host).move_card(
        card.object_id,
        "graveyard",
        reason=reason,
        semantic_events=True,
        transition_kind=ZoneTransitionKind.DISCARD,
    )
    return card


def _deterministic_rng(host, *, namespace: str, salt: str = "", seed: int | None = None) -> random.Random:
    if seed is not None:
        return random.Random(seed)
    return sha256_seeded_rng(
        f"{namespace}|{getattr(host.state, 'seed', 0)}|{getattr(host.state, 'turn_number', 0)}|{salt}",
        digest_bytes=8,
    )


def _ensure_counters(card) -> dict[str, int]:
    counters = getattr(card, "counters", None)
    if counters is None:
        counters = {}
        card.counters = counters
    return counters


def _ensure_annotations(card) -> dict[str, Any]:
    annotations = getattr(card, "annotations", None)
    if annotations is None:
        annotations = {}
        card.annotations = annotations
    return annotations


def discarded_card_mana_value(host, card) -> int:
    """Compute a discarded card's mana value (lands/no-cost = 0; {X} = 0)."""
    data = host._effective_card_data(card)
    mana_cost = str(data.get("mana_cost") or "").strip()
    if not mana_cost:
        cmc = data.get("cmc")
        if isinstance(cmc, (int, float)) and cmc == int(cmc) and int(cmc) >= 0:
            return int(cmc)
        return 0
    total = 0
    for symbol in re.findall(r"\{([^}]+)\}", mana_cost):
        upper = symbol.upper()
        if upper == "X" or upper == "Y" or upper == "Z":
            continue
        if upper.isdigit():
            total += int(upper)
        elif "/" in upper:
            parts = upper.split("/")
            numeric = [int(p) for p in parts if p.isdigit()]
            total += max(numeric) if numeric else 1
        else:
            total += 1
    return total


def _draw_cards(host, actor: str, count: int, *, reason: str) -> None:
    if count <= 0:
        return
    host.apply_effect(
        {"op": "draw", "player": actor, "count": count, "reason": reason},
        actor=actor,
    )


# ---------------------------------------------------------------------------
# 1. Audacious Reshapers
# ---------------------------------------------------------------------------


def apply_audacious_reshapers_activation(
    host,
    *,
    source_object_id: str,
    sacrificed_object_id: str,
    actor: str,
    reason: str = "Audacious Reshapers",
    seed: int | None = None,
) -> dict[str, Any]:
    """Resolve Audacious Reshapers: sacrifice artifact, reveal until artifact, damage controller."""
    from ..zone_transitions import ZoneTransitionOwner

    source = _require_battlefield_source(host, source_object_id, actor, require_untapped=True)
    source_ref = source.ref
    sac_card = _require_sacrifice_candidate(
        host, sacrificed_object_id, actor, required_types=("artifact",)
    )
    source.tapped = True
    sacrificed = _sacrifice_card(host, sac_card, reason=f"{reason} sacrifice")
    if not sacrificed:
        return {"sacrificed": False, "revealed_count": 0, "found_ref": None, "damage_dealt": 0}

    library: list[str] = host.state.players[actor].zones["library"]
    revealed_ids: list[str] = []
    found = None
    for object_id in peek_top_cards(library, len(library), top_at_end=True):
        card = host.state.cards.get(object_id)
        if card is None:
            continue
        revealed_ids.append(object_id)
        if "artifact" in _card_types(host, card):
            found = card
            break

    revealed_count = len(revealed_ids)
    rest_ids = [oid for oid in revealed_ids if found is None or oid != found.object_id]

    if found is not None:
        ZoneTransitionOwner(host).move_card(
            found.object_id,
            "battlefield",
            controller=actor,
            putting_player=actor,
            reason=f"{reason} artifact entry",
            semantic_events=True,
        )

    if rest_ids:
        rng = _deterministic_rng(host, namespace="audacious-reshapers", salt=f"{source_ref}|{revealed_count}", seed=seed)
        rng.shuffle(rest_ids)
        # Index 0 is the bottom of the library in CommanderEngine.
        move_to_bottom_in_place(library, rest_ids, top_at_end=True)

    if revealed_count > 0:
        host.apply_effect(
            {
                "op": "damage",
                "source": source_ref,
                "target": actor,
                "amount": revealed_count,
                "reason": f"{reason} damage",
            },
            actor=actor,
        )

    return {
        "sacrificed": True,
        "revealed_count": revealed_count,
        "found_ref": found.ref if found is not None else None,
        "rest_count": len(rest_ids),
        "damage_dealt": revealed_count,
    }


# ---------------------------------------------------------------------------
# 2. Grimoire of the Dead
# ---------------------------------------------------------------------------


def apply_grimoire_study_activation(
    host,
    *,
    source_object_id: str,
    discarded_object_id: str,
    actor: str,
    reason: str = "Grimoire of the Dead study counter",
) -> dict[str, Any]:
    """Resolve Grimoire's first ability: {1}, {T}, Discard a card -> +1 study counter."""
    source = _require_battlefield_source(host, source_object_id, actor, require_untapped=True)
    source.tapped = True
    discarded = _discard_card(host, discarded_object_id, actor, reason=reason)
    counters = _ensure_counters(source)
    counters["study"] = counters.get("study", 0) + 1
    return {"discarded_ref": discarded.ref, "study_counters": counters["study"]}


def apply_grimoire_reanimate_activation(
    host,
    *,
    source_object_id: str,
    actor: str,
    reason: str = "Grimoire of the Dead reanimate",
) -> dict[str, Any]:
    """Resolve Grimoire's second ability: remove 3 study counters & sacrifice -> reanimate all creatures."""
    from ..zone_transitions import ZoneTransitionOwner

    source = _require_battlefield_source(host, source_object_id, actor, require_untapped=True)
    counters = _ensure_counters(source)
    if counters.get("study", 0) < 3:
        raise GameRuleError("Grimoire of the Dead requires at least 3 study counters")
    if sacrifice_is_prohibited(host.state, source):
        raise GameRuleError("Sacrificing Grimoire of the Dead is prohibited")

    source.tapped = True
    counters["study"] = counters["study"] - 3
    if not _sacrifice_card(host, source, reason=f"{reason} sacrifice"):
        return {"sacrificed": False, "reanimated_refs": ()}

    # Collect all creature cards (including multitype e.g. Artifact Creature) from ALL graveyards.
    to_reanimate: list[str] = []
    for seat in host.state.players:
        gy = host.state.players[seat].zones.get("graveyard", ())
        for oid in list(gy):
            card = host.state.cards.get(oid)
            if card is None:
                continue
            if "creature" in _card_types(host, card):
                to_reanimate.append(oid)

    reanimated_refs: list[str] = []
    zto = ZoneTransitionOwner(host)
    for oid in to_reanimate:
        zto.move_card(
            oid,
            "battlefield",
            controller=actor,
            putting_player=actor,
            reason=reason,
            semantic_events=True,
        )
        card = host.state.cards.get(oid)
        if card is not None and card.zone == "battlefield":
            annotations = _ensure_annotations(card)
            annotations[GRIMOIRE_BLACK_ZOMBIE_ANNOTATION] = {
                "add_colors": ["B"],
                "add_subtypes": ["Zombie"],
                "source_logical_object_id": source.logical_object_id,
            }
            reanimated_refs.append(card.ref)

    return {"sacrificed": True, "reanimated_refs": tuple(reanimated_refs)}


# ---------------------------------------------------------------------------
# 3. Mercurial Chemister
# ---------------------------------------------------------------------------


def apply_mercurial_draw_activation(
    host,
    *,
    source_object_id: str,
    actor: str,
    reason: str = "Mercurial Chemister draw",
) -> dict[str, Any]:
    """Resolve Mercurial Chemister's first ability: {U}, {T}: Draw two cards."""
    source = _require_battlefield_source(host, source_object_id, actor, require_untapped=True)
    source.tapped = True
    _draw_cards(host, actor, 2, reason=reason)
    return {"drawn": 2}


def apply_mercurial_damage_activation(
    host,
    *,
    source_object_id: str,
    discarded_object_id: str,
    target_object_id: str,
    actor: str,
    reason: str = "Mercurial Chemister damage",
) -> dict[str, Any]:
    """Resolve Mercurial Chemister's second ability: discard card, deal MV damage to target creature."""
    source = _require_battlefield_source(host, source_object_id, actor, require_untapped=True)
    target = host.state.cards.get(target_object_id)
    if target is None or target.zone != "battlefield" or target.phased_out:
        raise GameRuleError("Target must be a creature on the battlefield")
    if "creature" not in _card_types(host, target):
        raise GameRuleError("Target must be a creature")

    source.tapped = True
    discarded = _discard_card(host, discarded_object_id, actor, reason=f"{reason} discard")
    damage = discarded_card_mana_value(host, discarded)
    if damage > 0:
        host.apply_effect(
            {
                "op": "damage",
                "source": source.ref,
                "target": target.ref,
                "amount": damage,
                "reason": reason,
            },
            actor=actor,
        )
    return {
        "discarded_ref": discarded.ref,
        "target_ref": target.ref,
        "damage_dealt": damage,
    }


# ---------------------------------------------------------------------------
# 4. Titan Hunter
# ---------------------------------------------------------------------------


def apply_titan_hunter_gain_life_activation(
    host,
    *,
    source_object_id: str,
    sacrificed_object_id: str,
    actor: str,
    reason: str = "Titan Hunter gain life",
) -> dict[str, Any]:
    """Resolve Titan Hunter's activated ability: {1}{B}, Sacrifice a creature: You gain 4 life.

    Per ruling (2020-04-17), Titan Hunter may sacrifice itself to pay this cost.
    """
    _require_battlefield_source(host, source_object_id, actor, require_untapped=False)
    sac_card = _require_sacrifice_candidate(
        host,
        sacrificed_object_id,
        actor,
        required_types=("creature",),
        source_object_id=source_object_id,
        exclude_source=False,
    )
    if not _sacrifice_card(host, sac_card, reason=f"{reason} sacrifice"):
        return {"sacrificed": False, "life_gained": 0}
    host.apply_effect(
        {"op": "life", "player": actor, "delta": 4, "reason": reason},
        actor=actor,
    )
    return {"sacrificed": True, "life_gained": 4}


# ---------------------------------------------------------------------------
# 5. Turntimber Sower
# ---------------------------------------------------------------------------


def should_trigger_turntimber_sower_batch(
    host,
    moved_events: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> bool:
    """Return True iff one or more land cards entered ``controller``'s graveyard in this batch.

    Per ruling (2018-07-13), multiple simultaneous land entries trigger only once.
    """
    for event in moved_events:
        if event.get("destination") != "graveyard":
            continue
        owner = event.get("owner")
        if owner is None:
            card = host.state.cards.get(event.get("object_id", ""))
            owner = card.owner if card is not None else None
        if owner != controller:
            continue
        types = event.get("types")
        if types is None:
            card = host.state.cards.get(event.get("object_id", ""))
            if card is None:
                continue
            types = _card_types(host, card)
        if "land" in {str(t).casefold() for t in types}:
            return True
    return False


def apply_turntimber_plant_token(
    host,
    *,
    source_object_id: str,
    actor: str,
    reason: str = "Turntimber Sower Plant token",
):
    """Create a 0/1 green Plant creature token for ``actor``."""
    _require_battlefield_source(host, source_object_id, actor, require_untapped=False)
    return host.create_token(
        actor,
        name="Plant",
        quantity=1,
        characteristics={
            "type_line": "Token Creature — Plant",
            "colors": ["G"],
            "power": "0",
            "toughness": "1",
        },
        reason=reason,
    )


def apply_turntimber_return_land_activation(
    host,
    *,
    source_object_id: str,
    sacrificed_object_ids: Sequence[str],
    target_land_object_id: str,
    actor: str,
    reason: str = "Turntimber Sower return land",
) -> dict[str, Any]:
    """Resolve Turntimber Sower: {G}, Sacrifice three creatures: Return target land from GY to hand."""
    from ..zone_transitions import ZoneTransitionOwner

    _require_battlefield_source(host, source_object_id, actor, require_untapped=False)
    if len(sacrificed_object_ids) != 3 or len(set(sacrificed_object_ids)) != 3:
        raise GameRuleError("Must sacrifice exactly three distinct creatures")

    sac_cards = [
        _require_sacrifice_candidate(host, oid, actor, required_types=("creature",))
        for oid in sacrificed_object_ids
    ]

    target = host.state.cards.get(target_land_object_id)
    if target is None or target.zone != "graveyard" or target.owner != actor:
        raise GameRuleError("Target must be a land card in actor's graveyard")
    if "land" not in _card_types(host, target):
        raise GameRuleError("Target card must be a land")

    succeeded = sum(1 for card in sac_cards if _sacrifice_card(host, card, reason=f"{reason} sacrifice"))
    if succeeded != 3:
        return {"sacrificed_count": succeeded, "returned_ref": None}

    ZoneTransitionOwner(host).move_card(
        target.object_id,
        "hand",
        reason=reason,
        semantic_events=True,
    )
    return {"sacrificed_count": 3, "returned_ref": target.ref}


# ---------------------------------------------------------------------------
# 6. Bag of Devouring
# ---------------------------------------------------------------------------


def bag_of_devouring_exile_pile_id(source_logical_object_id: str) -> str:
    """Return the deterministic linked-exile pile ID for a Bag of Devouring instance."""
    return f"{BAG_EXILE_PILE_PREFIX}{source_logical_object_id}"


def _is_token_card(card) -> bool:
    return bool(getattr(card, "is_token", False))


def apply_bag_of_devouring_exile_trigger(
    host,
    *,
    source_object_id: str,
    sacrificed_object_id: str,
    actor: str,
    reason: str = "Bag of Devouring exile",
) -> dict[str, Any]:
    """Resolve Bag's trigger: whenever you sacrifice another nontoken artifact or creature, exile it.

    Per ruling (2021-07-23), if the sacrificed card is not still in the graveyard as this
    ability resolves, it is NOT exiled and is NOT linked to Bag of Devouring.
    """
    source = _require_battlefield_source(host, source_object_id, actor, require_untapped=False)
    card = host.state.cards.get(sacrificed_object_id)
    if card is None:
        return {"exiled": False, "reason": "missing"}
    if card.object_id == source.object_id:
        return {"exiled": False, "reason": "self"}
    if _is_token_card(card):
        return {"exiled": False, "reason": "token"}
    types = _card_types(host, card)
    if not ("artifact" in types or "creature" in types):
        return {"exiled": False, "reason": "type"}
    if card.zone != "graveyard":
        # 2021-07-23 ruling: must still be in the graveyard on resolution.
        return {"exiled": False, "reason": "left_graveyard"}

    pile_id = bag_of_devouring_exile_pile_id(source.logical_object_id)
    host.exile_cards_with_provenance(
        [card.object_id],
        source_object_id=source.object_id,
        pile_id=pile_id,
        provenance_kind=ExileProvenanceKind.LINKED_EXILE,
        source_logical_object_id=source.logical_object_id,
        owner=actor,
        instruction_id="bag-of-devouring-exile-v1",
        face_down=False,
        viewers=tuple(host.state.players.keys()),
        reason=reason,
    )
    return {"exiled": True, "exiled_ref": card.ref, "pile_id": pile_id}


def apply_bag_of_devouring_draw_activation(
    host,
    *,
    source_object_id: str,
    sacrificed_object_id: str,
    actor: str,
    reason: str = "Bag of Devouring draw",
) -> dict[str, Any]:
    """Resolve Bag's second ability: {2}, {T}, Sacrifice another artifact or creature: Draw a card."""
    source = _require_battlefield_source(host, source_object_id, actor, require_untapped=True)
    sac_card = _require_sacrifice_candidate(
        host,
        sacrificed_object_id,
        actor,
        required_types=("artifact", "creature"),
        source_object_id=source.object_id,
        exclude_source=True,
    )
    source.tapped = True
    if not _sacrifice_card(host, sac_card, reason=f"{reason} sacrifice"):
        return {"sacrificed": False, "drawn": 0}
    _draw_cards(host, actor, 1, reason=reason)
    return {"sacrificed": True, "drawn": 1}


def _linked_exile_cards(host, source_logical_object_id: str) -> list[Any]:
    pile_id = bag_of_devouring_exile_pile_id(source_logical_object_id)
    found: list[Any] = []
    for card in host.state.cards.values():
        if getattr(card, "zone", None) != "exile":
            continue
        annotations = getattr(card, "annotations", None)
        if not isinstance(annotations, Mapping):
            continue
        raw_tags = annotations.get(EXILE_PILE_TAG_ANNOTATION)
        if not isinstance(raw_tags, list):
            continue
        matched = False
        for entry in raw_tags:
            if not isinstance(entry, Mapping):
                continue
            pile = entry.get("pile")
            if not isinstance(pile, Mapping):
                continue
            if (
                pile.get("pile_id") == pile_id
                and pile.get("source_logical_object_id") == source_logical_object_id
                and entry.get("zone_timestamp") == card.zone_timestamp
            ):
                matched = True
                break
        if matched:
            found.append(card)
    found.sort(key=lambda c: c.object_id)
    return found


def apply_bag_of_devouring_d10_return_activation(
    host,
    *,
    source_object_id: str,
    actor: str,
    roll_result: int | None = None,
    selected_object_ids: Sequence[str] | None = None,
    seed: int | None = None,
    reason: str = "Bag of Devouring d10 return",
) -> dict[str, Any]:
    """Resolve Bag's third ability: {3}, {T}, Sacrifice: roll d10, return up to X linked exiled cards."""
    from ..zone_transitions import ZoneTransitionOwner

    source = _require_battlefield_source(host, source_object_id, actor, require_untapped=True)
    if sacrifice_is_prohibited(host.state, source):
        raise GameRuleError("Sacrificing Bag of Devouring is prohibited")

    source_logical_id = source.logical_object_id
    source.tapped = True
    if not _sacrifice_card(host, source, reason=f"{reason} sacrifice"):
        return {"sacrificed": False, "roll_result": 0, "returned_refs": ()}

    if roll_result is None:
        rng = _deterministic_rng(host, namespace="bag-of-devouring-d10", salt=source_logical_id, seed=seed)
        result = rng.randint(1, 10)
    else:
        if type(roll_result) is not int or not (1 <= roll_result <= 10):
            raise GameRuleError("d10 roll result must be an integer between 1 and 10")
        result = roll_result

    linked = _linked_exile_cards(host, source_logical_id)
    linked_by_id = {c.object_id: c for c in linked}

    if selected_object_ids is None:
        chosen = linked[:result]
    else:
        if len(selected_object_ids) > result:
            raise GameRuleError(f"Cannot return more than {result} exiled cards")
        if len(set(selected_object_ids)) != len(selected_object_ids):
            raise GameRuleError("Selected exiled cards must be distinct")
        chosen = []
        for oid in selected_object_ids:
            card = linked_by_id.get(oid)
            if card is None:
                raise GameRuleError("Selected card is not exiled with this Bag of Devouring")
            chosen.append(card)

    returned_refs: list[str] = []
    zto = ZoneTransitionOwner(host)
    for card in chosen:
        zto.move_card(
            card.object_id,
            "hand",
            reason=reason,
            semantic_events=True,
        )
        returned_refs.append(card.ref)

    return {
        "sacrificed": True,
        "roll_result": result,
        "returned_refs": tuple(returned_refs),
    }


__all__ = [
    "BAG_EXILE_PILE_PREFIX",
    "CAPABILITY_DEPENDENCIES",
    "ClauseMatch",
    "FAMILY_ID",
    "GRIMOIRE_BLACK_ZOMBIE_ANNOTATION",
    "SelectedDiscardCostSpec",
    "SelectedSacrificeCostSpec",
    "TARGET_CARDS",
    "analyze_card_clauses",
    "apply_audacious_reshapers_activation",
    "apply_bag_of_devouring_d10_return_activation",
    "apply_bag_of_devouring_draw_activation",
    "apply_bag_of_devouring_exile_trigger",
    "apply_grimoire_reanimate_activation",
    "apply_grimoire_study_activation",
    "apply_mercurial_damage_activation",
    "apply_mercurial_draw_activation",
    "apply_titan_hunter_gain_life_activation",
    "apply_turntimber_plant_token",
    "apply_turntimber_return_land_activation",
    "bag_of_devouring_exile_pile_id",
    "discarded_card_mana_value",
    "match_p2_selected_sac_clause",
    "should_trigger_turntimber_sower_batch",
]
