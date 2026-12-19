"""Shared-mechanic helpers for the ``p2-b30-tokens-go-wide`` family.

Cards covered:
- Decree of Justice ({X}{X}{2}{W}{W} sorcery, cycling {2}{W}, optional {X} Soldier trigger)
- Blinkmoth Urn (first main phase untapped intervening-if artifact-count {C} mana trigger)
- Folk Hero (Background granting once-per-turn shared-creature-type cast draw to owned commanders)
- Gahiji, Honored One (+2/+0 until EOT attack trigger for creatures attacking opponents/their PWs)
- Druid of Purification (non-target APNAP optional artifact/enchantment choice, simultaneous destroy)
- Druidic Satchel ({2},{T} top-card reveal: creature->Saproling, land->battlefield, else +2 life)

Reuses ``apnap_order`` / ``state_replay_hash`` from ``p2_b24_spell_util`` and
``NON_CREATURE_SUBTYPES_DENYLIST`` from ``p2_tokens_costmods``.
No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .p2_b24_spell_util import apnap_order, state_replay_hash
from .p2_tokens_costmods import NON_CREATURE_SUBTYPES_DENYLIST

FAMILY_ID = "p2-b30-tokens-go-wide"

FAMILY_CARDS = (
    "Decree of Justice",
    "Blinkmoth Urn",
    "Folk Hero",
    "Gahiji, Honored One",
    "Druid of Purification",
    "Druidic Satchel",
)

__all__ = [
    "FAMILY_ID",
    "FAMILY_CARDS",
    "apnap_order",
    "state_replay_hash",
    "DECREE_ANGEL_TOKEN_DEFINITION",
    "DECREE_SOLDIER_TOKEN_DEFINITION",
    "decree_of_justice_cast_cost",
    "resolve_decree_of_justice_cast",
    "cycle_decree_of_justice",
    "resolve_decree_of_justice_cycling_trigger",
    "should_trigger_blinkmoth_urn",
    "resolve_blinkmoth_urn_trigger",
    "eligible_folk_hero_commanders",
    "shares_creature_type",
    "trigger_folk_hero_on_cast",
    "gahiji_trigger_applies",
    "resolve_gahiji_attack_triggers",
    "is_legal_druid_of_purification_choice",
    "resolve_druid_of_purification",
    "DRUIDIC_SATCHEL_SAPROLING_TOKEN_DEFINITION",
    "resolve_druidic_satchel",
]


def _require_nonempty_str(value: str, name: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _require_nonneg_int(value: int, name: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


def _make_tokens(
    token_def: Mapping[str, Any],
    *,
    controller: str,
    quantity: int,
    id_prefix: str,
    start_index: int = 1,
) -> tuple[dict[str, Any], ...]:
    chars = token_def["characteristics"]
    tokens: list[dict[str, Any]] = []
    for offset in range(quantity):
        tokens.append(
            {
                "object_id": f"{id_prefix}-{start_index + offset}",
                "name": token_def["name"],
                "is_token": True,
                "controller": controller,
                "owner": controller,
                "zone": "battlefield",
                "type_line": chars["type_line"],
                "power": chars["power"],
                "toughness": chars["toughness"],
                "colors": tuple(chars["colors"]),
                "keywords": tuple(chars["keywords"]),
            }
        )
    return tuple(tokens)


# ---------------------------------------------------------------------------
# Decree of Justice ({X}{X}{2}{W}{W} Sorcery)
# ---------------------------------------------------------------------------

DECREE_ANGEL_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Angel",
    "characteristics": {
        "type_line": "Token Creature — Angel",
        "power": "4",
        "toughness": "4",
        "colors": ["W"],
        "keywords": ["flying"],
    },
}

DECREE_SOLDIER_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Soldier",
    "characteristics": {
        "type_line": "Token Creature — Soldier",
        "power": "1",
        "toughness": "1",
        "colors": ["W"],
        "keywords": [],
    },
}


def decree_of_justice_cast_cost(x: int) -> dict[str, int]:
    """Return total mana cost components for casting Decree of Justice with ``x``.

    Per ruling (2018-03-16), ``{X}{X}`` requires paying twice ``X``.
    For example, X=3 costs ``{8}{W}{W}`` (generic=8, W=2, total_mv=10).
    """
    _require_nonneg_int(x, "x")
    generic = (2 * x) + 2
    white = 2
    return {
        "x": x,
        "generic": generic,
        "W": white,
        "total_mana_value": generic + white,
    }


def resolve_decree_of_justice_cast(
    source_ref: str,
    caster_seat: str,
    x: int,
    *,
    id_prefix: str = "angel",
    start_index: int = 1,
) -> dict[str, Any]:
    """Resolve the cast spell creating X 4/4 white Angel tokens with flying."""
    _require_nonempty_str(source_ref, "source_ref")
    _require_nonempty_str(caster_seat, "caster_seat")
    _require_nonneg_int(x, "x")
    tokens = _make_tokens(
        DECREE_ANGEL_TOKEN_DEFINITION,
        controller=caster_seat,
        quantity=x,
        id_prefix=id_prefix,
        start_index=start_index,
    )
    return {
        "source_ref": source_ref,
        "controller": caster_seat,
        "x": x,
        "quantity": x,
        "token": dict(DECREE_ANGEL_TOKEN_DEFINITION),
        "tokens": tokens,
    }


def cycle_decree_of_justice(source_ref: str, caster_seat: str) -> dict[str, Any]:
    """Put cycling ability on the stack first, then the triggered ability on top.

    Per rulings (2022-12-08): the two abilities are separate; the triggered
    ability resolves before you draw a card from cycling, and countering the
    triggered ability still allows the cycling draw to resolve.
    """
    _require_nonempty_str(source_ref, "source_ref")
    _require_nonempty_str(caster_seat, "caster_seat")
    return {
        "source_ref": source_ref,
        "controller": caster_seat,
        "cycling_cost": {"generic": 2, "W": 1},
        "stack_bottom_to_top": (
            f"{source_ref}:cycling_draw",
            f"{source_ref}:cycling_trigger",
        ),
        "resolution_order": (
            f"{source_ref}:cycling_trigger",
            f"{source_ref}:cycling_draw",
        ),
        "draw_independent_of_trigger": True,
    }


def resolve_decree_of_justice_cycling_trigger(
    source_ref: str,
    caster_seat: str,
    *,
    pay_x: int | None,
    available_generic_mana: int | None = None,
    id_prefix: str = "soldier",
    start_index: int = 1,
) -> dict[str, Any]:
    """Resolve the cycling triggered ability with optional ``{X}`` payment."""
    _require_nonempty_str(source_ref, "source_ref")
    _require_nonempty_str(caster_seat, "caster_seat")
    if pay_x is None:
        return {
            "source_ref": source_ref,
            "controller": caster_seat,
            "paid": False,
            "mana_paid": 0,
            "quantity": 0,
            "token": dict(DECREE_SOLDIER_TOKEN_DEFINITION),
            "tokens": (),
        }
    _require_nonneg_int(pay_x, "pay_x")
    if available_generic_mana is not None:
        _require_nonneg_int(available_generic_mana, "available_generic_mana")
        if pay_x > available_generic_mana:
            raise ValueError(
                f"cannot pay X={pay_x} with only {available_generic_mana} generic mana"
            )
    tokens = _make_tokens(
        DECREE_SOLDIER_TOKEN_DEFINITION,
        controller=caster_seat,
        quantity=pay_x,
        id_prefix=id_prefix,
        start_index=start_index,
    )
    return {
        "source_ref": source_ref,
        "controller": caster_seat,
        "paid": True,
        "mana_paid": pay_x,
        "quantity": pay_x,
        "token": dict(DECREE_SOLDIER_TOKEN_DEFINITION),
        "tokens": tokens,
    }


# ---------------------------------------------------------------------------
# Blinkmoth Urn ({5} Artifact)
# ---------------------------------------------------------------------------


def should_trigger_blinkmoth_urn(
    phase: str,
    *,
    is_first_main_phase: bool,
    is_untapped: bool,
) -> bool:
    """Return True if Blinkmoth Urn triggers at the start of this phase.

    Per rulings (2004-10-04, 2004-12-01): only the first main phase of the turn
    (precombat main) counts. Intervening-if requires the Urn to be untapped.
    """
    normalized = str(phase).strip().casefold()
    is_main = normalized in {"main", "precombat_main", "first_main"}
    return is_main and bool(is_first_main_phase) and bool(is_untapped)


def resolve_blinkmoth_urn_trigger(
    source_ref: str,
    active_seat: str,
    permanents: Iterable[Mapping[str, Any]],
    *,
    urn_is_untapped: bool,
    is_first_main_phase: bool = True,
) -> dict[str, Any]:
    """Resolve Blinkmoth Urn's triggered ability for ``active_seat``.

    Re-checks the intervening-if condition (untapped) on resolution.
    """
    _require_nonempty_str(source_ref, "source_ref")
    _require_nonempty_str(active_seat, "active_seat")
    if not urn_is_untapped or not is_first_main_phase:
        return {
            "source_ref": source_ref,
            "recipient": active_seat,
            "colorless_mana": 0,
            "artifact_count": 0,
            "fizzled_intervening_if": True,
        }
    count = 0
    for perm in permanents:
        zone = str(perm.get("zone", "battlefield")).strip().casefold()
        if zone != "battlefield":
            continue
        if perm.get("controller") != active_seat:
            continue
        if perm.get("is_artifact", False):
            count += 1
    return {
        "source_ref": source_ref,
        "recipient": active_seat,
        "colorless_mana": count,
        "artifact_count": count,
        "fizzled_intervening_if": False,
    }


# ---------------------------------------------------------------------------
# Folk Hero ({1}{W} Legendary Enchantment — Background)
# ---------------------------------------------------------------------------


def _normalized_creature_subtypes(subtypes: Iterable[str]) -> frozenset[str]:
    result: set[str] = set()
    for subtype in subtypes:
        s = str(subtype).strip().casefold()
        if s and s not in NON_CREATURE_SUBTYPES_DENYLIST:
            result.add(s)
    return frozenset(result)


def shares_creature_type(
    spell_subtypes: Iterable[str],
    creature_subtypes: Iterable[str],
) -> bool:
    """Return True if ``spell_subtypes`` and ``creature_subtypes`` share a creature type."""
    left = _normalized_creature_subtypes(spell_subtypes)
    right = _normalized_creature_subtypes(creature_subtypes)
    return bool(left & right)


def eligible_folk_hero_commanders(
    permanents: Iterable[Mapping[str, Any]],
    folk_hero_controller: str,
) -> tuple[Mapping[str, Any], ...]:
    """Return battlefield commander creatures owned by ``folk_hero_controller``.

    Per ruling (2022-06-10): if you own more than one commander creature, each
    gets the ability. A non-creature Background does not qualify unless another
    effect makes it a creature.
    """
    _require_nonempty_str(folk_hero_controller, "folk_hero_controller")
    eligible: list[Mapping[str, Any]] = []
    for perm in permanents:
        zone = str(perm.get("zone", "battlefield")).strip().casefold()
        if zone != "battlefield":
            continue
        if not perm.get("is_commander", False):
            continue
        if not perm.get("is_creature", False):
            continue
        if perm.get("owner") != folk_hero_controller:
            continue
        eligible.append(perm)
    return tuple(eligible)


def trigger_folk_hero_on_cast(
    *,
    folk_hero_controller: str,
    caster_seat: str,
    spell_subtypes: Iterable[str],
    permanents: Iterable[Mapping[str, Any]],
    triggered_source_ids_this_turn: Iterable[str] = (),
) -> dict[str, Any]:
    """Evaluate Folk Hero's granted once-per-turn draw trigger when a spell is cast."""
    _require_nonempty_str(folk_hero_controller, "folk_hero_controller")
    _require_nonempty_str(caster_seat, "caster_seat")
    already_triggered = set(triggered_source_ids_this_turn)
    triggered: list[str] = []
    for commander in eligible_folk_hero_commanders(permanents, folk_hero_controller):
        cmd_id = str(commander.get("object_id") or commander.get("id") or "")
        if not cmd_id or cmd_id in already_triggered:
            continue
        # "Whenever you cast..." checks the controller of the commander creature.
        if commander.get("controller", folk_hero_controller) != caster_seat:
            continue
        if shares_creature_type(spell_subtypes, commander.get("subtypes", ())):
            triggered.append(cmd_id)
            already_triggered.add(cmd_id)
    return {
        "folk_hero_controller": folk_hero_controller,
        "caster_seat": caster_seat,
        "triggered_commanders": tuple(triggered),
        "draw_count": len(triggered),
        "updated_triggered_ids": tuple(sorted(already_triggered)),
    }


# ---------------------------------------------------------------------------
# Gahiji, Honored One ({2}{R}{G}{W} Legendary Creature — Beast, 4/4)
# ---------------------------------------------------------------------------


def gahiji_trigger_applies(
    gahiji_controller: str,
    *,
    defender_seat: str | None = None,
    defender_planeswalker_controller: str | None = None,
) -> bool:
    """Return True if an attack targets an opponent of ``gahiji_controller`` or their PW."""
    _require_nonempty_str(gahiji_controller, "gahiji_controller")
    if defender_planeswalker_controller is not None:
        return defender_planeswalker_controller != gahiji_controller
    if defender_seat is not None:
        return defender_seat != gahiji_controller
    return False


def resolve_gahiji_attack_triggers(
    source_ref: str,
    gahiji_controller: str,
    attacks: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Gahiji's +2/+0 attack trigger for all declared attacks."""
    _require_nonempty_str(source_ref, "source_ref")
    _require_nonempty_str(gahiji_controller, "gahiji_controller")
    triggers: list[dict[str, Any]] = []
    buffs: dict[str, tuple[int, int]] = {}
    for atk in attacks:
        attacker_id = _require_nonempty_str(str(atk.get("attacker_id", "")), "attacker_id")
        defender_seat = atk.get("defender_seat")
        pw_controller = atk.get("defender_planeswalker_controller")
        if not gahiji_trigger_applies(
            gahiji_controller,
            defender_seat=defender_seat,
            defender_planeswalker_controller=pw_controller,
        ):
            continue
        triggers.append(
            {
                "source_ref": source_ref,
                "attacker_id": attacker_id,
                "power_delta": 2,
                "toughness_delta": 0,
                "duration": "until_end_of_turn",
            }
        )
        prev_p, prev_t = buffs.get(attacker_id, (0, 0))
        buffs[attacker_id] = (prev_p + 2, prev_t)
    return {
        "source_ref": source_ref,
        "controller": gahiji_controller,
        "triggers": tuple(triggers),
        "power_buffs": buffs,
    }


# ---------------------------------------------------------------------------
# Druid of Purification ({3}{G} Creature — Human Druid, 2/3)
# ---------------------------------------------------------------------------


def is_legal_druid_of_purification_choice(
    permanent: Mapping[str, Any],
    druid_controller: str,
) -> bool:
    """Return True if ``permanent`` is an artifact or enchantment not controlled by you.

    Choices are non-targeting, so shroud/hexproof do not make a choice illegal.
    """
    _require_nonempty_str(druid_controller, "druid_controller")
    zone = str(permanent.get("zone", "battlefield")).strip().casefold()
    if zone != "battlefield":
        return False
    if permanent.get("controller") == druid_controller:
        return False
    return bool(permanent.get("is_artifact", False) or permanent.get("is_enchantment", False))


def resolve_druid_of_purification(
    source_ref: str,
    druid_controller: str,
    seats: Sequence[str],
    permanents: Iterable[Mapping[str, Any]],
    choices_by_seat: Mapping[str, str | None],
) -> dict[str, Any]:
    """Resolve Druid of Purification's ETB in turn order starting with ``druid_controller``.

    Per ruling (2021-07-23): choices are made sequentially and visibly in turn
    order; players may choose an already-chosen permanent; all chosen permanents
    are destroyed simultaneously.
    """
    _require_nonempty_str(source_ref, "source_ref")
    _require_nonempty_str(druid_controller, "druid_controller")
    order = apnap_order(seats, druid_controller)
    by_id: dict[str, Mapping[str, Any]] = {}
    for perm in permanents:
        pid = str(perm.get("object_id") or perm.get("id") or "")
        if pid:
            by_id[pid] = perm

    public_choices: list[dict[str, Any]] = []
    skipped_seats: list[str] = []
    unique_destroy_ids: list[str] = []
    seen_destroy: set[str] = set()

    for seat in order:
        chosen_id = choices_by_seat.get(seat)
        if chosen_id is None:
            skipped_seats.append(seat)
            public_choices.append({"seat": seat, "chosen_id": None})
            continue
        perm = by_id.get(chosen_id)
        if perm is None or not is_legal_druid_of_purification_choice(perm, druid_controller):
            raise ValueError(f"illegal Druid of Purification choice {chosen_id!r} by {seat!r}")
        public_choices.append({"seat": seat, "chosen_id": chosen_id})
        if chosen_id not in seen_destroy:
            seen_destroy.add(chosen_id)
            unique_destroy_ids.append(chosen_id)

    return {
        "source_ref": source_ref,
        "controller": druid_controller,
        "choice_order": order,
        "public_choices": tuple(public_choices),
        "skipped_seats": tuple(skipped_seats),
        "unique_destroy_ids": tuple(unique_destroy_ids),
        "destroy_simultaneously": True,
    }


# ---------------------------------------------------------------------------
# Druidic Satchel ({3} Artifact)
# ---------------------------------------------------------------------------

DRUIDIC_SATCHEL_SAPROLING_TOKEN_DEFINITION: dict[str, Any] = {
    "name": "Saproling",
    "characteristics": {
        "type_line": "Token Creature — Saproling",
        "power": "1",
        "toughness": "1",
        "colors": ["G"],
        "keywords": [],
    },
}


def resolve_druidic_satchel(
    source_ref: str,
    controller: str,
    library: Sequence[Mapping[str, Any]],
    *,
    id_prefix: str = "saproling",
    start_index: int = 1,
) -> dict[str, Any]:
    """Resolve Druidic Satchel's ``{2}, {T}`` reveal ability.

    Per rulings (2011-09-22):
    - Nonland cards remain on top of the library.
    - A card that is both a creature and a land (e.g. Dryad Arbor) creates a
      1/1 green Saproling token AND puts that land onto the battlefield.
    """
    _require_nonempty_str(source_ref, "source_ref")
    _require_nonempty_str(controller, "controller")
    if not library:
        return {
            "source_ref": source_ref,
            "controller": controller,
            "empty_library": True,
            "revealed_card": None,
            "tokens_created": (),
            "put_onto_battlefield": None,
            "life_gained": 0,
            "remaining_library": (),
        }

    top = library[0]
    is_creature = bool(top.get("is_creature", False))
    is_land = bool(top.get("is_land", False))

    tokens: tuple[dict[str, Any], ...] = ()
    if is_creature:
        tokens = _make_tokens(
            DRUIDIC_SATCHEL_SAPROLING_TOKEN_DEFINITION,
            controller=controller,
            quantity=1,
            id_prefix=id_prefix,
            start_index=start_index,
        )

    put_onto_battlefield: Mapping[str, Any] | None = None
    if is_land:
        put_onto_battlefield = top
        remaining_library: tuple[Mapping[str, Any], ...] = tuple(library[1:])
    else:
        remaining_library = tuple(library)

    life_gained = 2 if (not is_creature and not is_land) else 0

    return {
        "source_ref": source_ref,
        "controller": controller,
        "empty_library": False,
        "revealed_card": top,
        "tokens_created": tokens,
        "put_onto_battlefield": put_onto_battlefield,
        "life_gained": life_gained,
        "remaining_library": remaining_library,
    }
