"""Rules helpers for the six newest Commander precon cards in Stage A ``sa-79``.

Cards covered:
1. ED-E, Lonesome Eyebot — ``ED-E My Love`` intervening-if attack trigger puts a
   quest counter on ED-E when attacking creatures > quest counters; activated
   sacrifice ability draws 1 card plus 1 per quest counter.
2. Endurance Bobblehead — Sorcery-speed activated ability gives up to X target
   creatures you control +1/+0 and indestructible until end of turn, where X is
   the number of Bobbleheads you control as you activate the ability.
3. Expert-Level Safe — ETB exiles the top two cards of your library face down
   (hidden from all players, linked to this instance). Activated ability has you
   and target opponent secretly choose 1, 2, or 3; matching choices sacrifice the
   safe and return all linked exiled cards to their owners' hands, otherwise exile
   the top card of your library face down linked to this instance.
4. Gary Clone — Each attacking Gary Clone triggers separately, giving each
   creature you control named ``Gary Clone`` +1/+0 until end of turn.
5. Glowing One — Combat damage to a player gives them four rad counters; whenever
   a player mills a nonland card, you gain 1 life (once per nonland card milled).
6. Gunner Conscript — Two separate intervening-if dies triggers create a Junk
   token if it was enchanted and/or a Junk token if it was equipped.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

# Capability IDs (one cohesive capability per card covering its residual nodes)
CAP_EDE_LONESOME_EYEBOT = "trigger.attack_and_draw.ede_lonesome_eyebot_quest_counters"
CAP_ENDURANCE_BOBBLEHEAD = "activated.pump.endurance_bobblehead_up_to_x_indestructible"
CAP_EXPERT_LEVEL_SAFE = "linked_exile.secret_choice.expert_level_safe"
CAP_GARY_CLONE = "trigger.attack.gary_clone_name_pump"
CAP_GLOWING_ONE = "trigger.rad_and_mill.glowing_one"
CAP_GUNNER_CONSCRIPT = "trigger.dies.gunner_conscript_junk_tokens"

EDE_LONESOME_EYEBOT_DEPS = (
    CAP_EDE_LONESOME_EYEBOT,
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
ENDURANCE_BOBBLEHEAD_DEPS = (
    CAP_ENDURANCE_BOBBLEHEAD,
    "trigger.event.normalized_public_action",
)
EXPERT_LEVEL_SAFE_DEPS = (
    CAP_EXPERT_LEVEL_SAFE,
    "trigger.event.normalized_zone_change",
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
GARY_CLONE_DEPS = (
    CAP_GARY_CLONE,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)
GLOWING_ONE_DEPS = (
    CAP_GLOWING_ONE,
    "counter.producer.fixed_permanent_set_effect",
    "trigger.event.normalized_public_action",
    "trigger.event.committed_public_nonland_mill",
    "trigger.placement.apnap",
    "life.gain.fixed_public_scope",
)
GUNNER_CONSCRIPT_DEPS = (
    CAP_GUNNER_CONSCRIPT,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "token.creation.fixed_definition",
)

SECRET_CHOICES: frozenset[int] = frozenset({1, 2, 3})


def _make_junk_token() -> dict[str, Any]:
    return {
        "name": "Junk",
        "types": ("artifact",),
        "subtypes": ("Junk",),
        "is_token": True,
        "ability_text": (
            "{T}, Sacrifice this artifact: Exile the top card of your library. "
            "You may play that card this turn. Activate only as a sorcery."
        ),
    }


# ---------------------------------------------------------------------------
# 1. ED-E, Lonesome Eyebot
# ---------------------------------------------------------------------------


def ede_my_love_should_trigger(
    *,
    attacking_creature_count: int,
    quest_counters: int,
) -> bool:
    """Return True iff ED-E My Love triggers when you attack (CR 508.3a, 603.4).

    Intervening-if check: if the number of attacking creatures is not greater
    than the number of quest counters on ED-E, the ability does not trigger.
    """
    attackers = int(attacking_creature_count)
    counters = int(quest_counters)
    if attackers < 0 or counters < 0:
        raise ValueError("attacking_creature_count and quest_counters must be non-negative")
    return attackers > counters


def resolve_ede_my_love_trigger(
    *,
    attacking_creature_count: int,
    quest_counters: int,
) -> dict[str, Any]:
    """Resolve ED-E My Love with intervening-if re-check on resolution (CR 603.4)."""
    if not ede_my_love_should_trigger(
        attacking_creature_count=attacking_creature_count,
        quest_counters=quest_counters,
    ):
        return {
            "resolved": False,
            "quest_counters_added": 0,
            "quest_counters_after": int(quest_counters),
        }
    return {
        "resolved": True,
        "quest_counters_added": 1,
        "quest_counters_after": int(quest_counters) + 1,
    }


def resolve_ede_sacrifice_draw(
    *,
    quest_counters: int,
    library: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve ``{2}, Sacrifice ED-E: Draw a card, then draw an additional card for each quest counter``."""
    counters = int(quest_counters)
    if counters < 0:
        raise ValueError("quest_counters must be non-negative")
    draw_count = 1 + counters
    cards = [dict(c) for c in library]
    drawn = cards[:draw_count]
    remaining = cards[draw_count:]
    return {
        "requested_draws": draw_count,
        "drawn_cards": tuple(drawn),
        "remaining_library": tuple(remaining),
        "empty_library_draws": max(0, draw_count - len(drawn)),
    }


# ---------------------------------------------------------------------------
# 2. Endurance Bobblehead
# ---------------------------------------------------------------------------


def resolve_endurance_bobblehead_activation(
    *,
    controller: str,
    bobbleheads_on_activation: int,
    target_ids: Sequence[str],
    creatures: Sequence[Mapping[str, Any]],
    is_main_phase_empty_stack: bool = True,
) -> dict[str, Any]:
    """Resolve Endurance Bobblehead's sorcery-speed activation (CR 602.5d, 613.4c, 702.12a).

    Target count (0..X) is locked at activation using ``bobbleheads_on_activation``
    (Scryfall ruling 2024-03-08). Changes to the Bobblehead count afterwards do not
    affect resolution.
    """
    if not controller:
        raise ValueError("controller must be non-empty")
    if not is_main_phase_empty_stack:
        raise ValueError("Endurance Bobblehead's second ability can be activated only as a sorcery")
    x = int(bobbleheads_on_activation)
    if x < 0:
        raise ValueError("bobbleheads_on_activation must be non-negative")
    ids = [str(t) for t in target_ids]
    if len(ids) > x:
        raise ValueError(f"May target at most {x} creature(s), got {len(ids)}")
    if len(set(ids)) != len(ids):
        raise ValueError("Targets must be distinct creatures")

    by_id = {str(c["id"]): dict(c) for c in creatures}
    affected: list[dict[str, Any]] = []
    for tid in ids:
        perm = by_id.get(tid)
        if perm is None:
            raise ValueError(f"Target {tid!r} not found")
        if str(perm.get("controller")) != controller:
            raise ValueError(f"Target {tid!r} is not controlled by {controller!r}")
        types = {str(t).casefold() for t in perm.get("types", ("creature",))}
        if "creature" not in types:
            raise ValueError(f"Target {tid!r} is not a creature")
        affected.append(
            {
                "id": tid,
                "power_bonus": 1,
                "toughness_bonus": 0,
                "granted_keywords": ("indestructible",),
                "duration": "until_end_of_turn",
            }
        )
    return {
        "x_locked_at_activation": x,
        "affected_ids": tuple(ids),
        "modifications": tuple(affected),
    }


# ---------------------------------------------------------------------------
# 3. Expert-Level Safe
# ---------------------------------------------------------------------------


def resolve_expert_level_safe_etb(
    *,
    source_instance_id: str,
    library: Sequence[Mapping[str, Any]],
    exiled_by_instance: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Exile the top two cards of your library face down linked to this instance (CR 406.3, 607.2a).

    Players cannot look at the face-down exiled cards (Scryfall ruling 2024-03-08).
    """
    if not source_instance_id:
        raise ValueError("source_instance_id must be non-empty")
    cards = [dict(c) for c in library]
    to_exile = cards[:2]
    remaining = cards[2:]
    prior = [dict(c) for c in (exiled_by_instance or {}).get(source_instance_id, ())]
    newly_linked = [
        {**c, "face_down": True, "hidden_from_all": True, "linked_to": source_instance_id}
        for c in to_exile
    ]
    linked = [*prior, *newly_linked]
    return {
        "source_instance_id": source_instance_id,
        "newly_exiled_count": len(newly_linked),
        "linked_exiled": tuple(linked),
        "remaining_library": tuple(remaining),
    }


def resolve_expert_level_safe_activation(
    *,
    source_instance_id: str,
    controller_choice: int,
    opponent_choice: int,
    library: Sequence[Mapping[str, Any]],
    exiled_by_instance: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, Any]:
    """Resolve Expert-Level Safe's secret-choice unlock ability (CR 406.3a, 607.2a).

    Choices must each be 1, 2, or 3 and are revealed simultaneously.
    If they match, sacrifice this artifact and return all linked exiled cards to
    their owners' hands; otherwise exile the top card of your library face down.
    """
    if not source_instance_id:
        raise ValueError("source_instance_id must be non-empty")
    c_choice = int(controller_choice)
    o_choice = int(opponent_choice)
    if c_choice not in SECRET_CHOICES or o_choice not in SECRET_CHOICES:
        raise ValueError("Secret choices must each be 1, 2, or 3")

    linked = [dict(c) for c in exiled_by_instance.get(source_instance_id, ())]
    cards = [dict(c) for c in library]
    if c_choice == o_choice:
        returned_by_owner: dict[str, list[str]] = {}
        for card in linked:
            owner = str(card.get("owner", "controller"))
            returned_by_owner.setdefault(owner, []).append(str(card["id"]))
        return {
            "source_instance_id": source_instance_id,
            "matched": True,
            "sacrificed": True,
            "returned_to_owners_hands": {k: tuple(v) for k, v in returned_by_owner.items()},
            "linked_exiled": (),
            "remaining_library": tuple(cards),
        }

    exiled_one = cards[:1]
    remaining = cards[1:]
    newly_linked = [
        {**c, "face_down": True, "hidden_from_all": True, "linked_to": source_instance_id}
        for c in exiled_one
    ]
    return {
        "source_instance_id": source_instance_id,
        "matched": False,
        "sacrificed": False,
        "returned_to_owners_hands": {},
        "linked_exiled": tuple([*linked, *newly_linked]),
        "remaining_library": tuple(remaining),
    }


# ---------------------------------------------------------------------------
# 4. Gary Clone
# ---------------------------------------------------------------------------


def resolve_gary_clone_attack_triggers(
    *,
    controller: str,
    attacking_gary_clone_count: int,
    permanents: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve all Gary Clone attack triggers (CR 508.3a, 603.2, 613.4c).

    Each attacking Gary Clone creates a separate trigger, so ``k`` attackers grant
    ``+k/+0`` until end of turn to every creature you control named ``Gary Clone``.
    """
    if not controller:
        raise ValueError("controller must be non-empty")
    count = int(attacking_gary_clone_count)
    if count < 0:
        raise ValueError("attacking_gary_clone_count must be non-negative")

    boosted_ids: list[str] = []
    for perm in permanents:
        if str(perm.get("controller")) != controller:
            continue
        types = {str(t).casefold() for t in perm.get("types", ("creature",))}
        if "creature" not in types:
            continue
        if str(perm.get("name", "")) == "Gary Clone":
            boosted_ids.append(str(perm["id"]))

    return {
        "trigger_count": count,
        "power_bonus_each": count,
        "toughness_bonus_each": 0,
        "boosted_ids": tuple(boosted_ids),
        "duration": "until_end_of_turn",
    }


# ---------------------------------------------------------------------------
# 5. Glowing One
# ---------------------------------------------------------------------------


def resolve_glowing_one_combat_damage(
    *,
    damaged_player: str,
    rad_counters_by_player: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Give the damaged player four rad counters (CR 510.3a, 729.1)."""
    if not damaged_player:
        raise ValueError("damaged_player must be non-empty")
    updated = {str(k): int(v) for k, v in (rad_counters_by_player or {}).items()}
    updated[damaged_player] = updated.get(damaged_player, 0) + 4
    return {
        "damaged_player": damaged_player,
        "rad_counters_added": 4,
        "rad_counters_by_player": updated,
    }


def resolve_glowing_one_mill_triggers(
    *,
    milled_cards: Sequence[Mapping[str, Any]],
    controller_life: int,
) -> dict[str, Any]:
    """Trigger once for each nonland card milled, gaining 1 life per trigger (CR 701.17a).

    Scryfall ruling 2024-03-08: milling multiple cards triggers once per nonland
    card milled during that instruction.
    """
    nonland_count = 0
    for card in milled_cards:
        types = {str(t).casefold() for t in card.get("types", ())}
        if "land" not in types:
            nonland_count += 1
    return {
        "trigger_count": nonland_count,
        "life_gained": nonland_count,
        "controller_life_after": int(controller_life) + nonland_count,
    }


# ---------------------------------------------------------------------------
# 6. Gunner Conscript
# ---------------------------------------------------------------------------


def resolve_gunner_conscript_dies_enchanted(*, was_enchanted: bool) -> dict[str, Any]:
    """Create a Junk token on death iff Gunner Conscript was enchanted (CR 111.10a, 603.4, 603.10a)."""
    if not was_enchanted:
        return {"resolved": False, "tokens_created": ()}
    return {"resolved": True, "tokens_created": (_make_junk_token(),)}


def resolve_gunner_conscript_dies_equipped(*, was_equipped: bool) -> dict[str, Any]:
    """Create a Junk token on death iff Gunner Conscript was equipped (CR 111.10a, 603.4, 603.10a)."""
    if not was_equipped:
        return {"resolved": False, "tokens_created": ()}
    return {"resolved": True, "tokens_created": (_make_junk_token(),)}


__all__ = [
    "CAP_EDE_LONESOME_EYEBOT",
    "CAP_ENDURANCE_BOBBLEHEAD",
    "CAP_EXPERT_LEVEL_SAFE",
    "CAP_GARY_CLONE",
    "CAP_GLOWING_ONE",
    "CAP_GUNNER_CONSCRIPT",
    "EDE_LONESOME_EYEBOT_DEPS",
    "ENDURANCE_BOBBLEHEAD_DEPS",
    "EXPERT_LEVEL_SAFE_DEPS",
    "GARY_CLONE_DEPS",
    "GLOWING_ONE_DEPS",
    "GUNNER_CONSCRIPT_DEPS",
    "SECRET_CHOICES",
    "ede_my_love_should_trigger",
    "resolve_ede_my_love_trigger",
    "resolve_ede_sacrifice_draw",
    "resolve_endurance_bobblehead_activation",
    "resolve_expert_level_safe_activation",
    "resolve_expert_level_safe_etb",
    "resolve_gary_clone_attack_triggers",
    "resolve_glowing_one_combat_damage",
    "resolve_glowing_one_mill_triggers",
    "resolve_gunner_conscript_dies_enchanted",
    "resolve_gunner_conscript_dies_equipped",
]
