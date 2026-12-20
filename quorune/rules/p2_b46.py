"""Shared-mechanic helpers for the ``p2-b46`` batch.

Cards covered:
- Thieving Amalgam (opponent upkeep manifest opponent's top card + non-owned creature death drain)
- Thundercloud Shaman (ETB damage equal to Giants controlled at resolution to each non-Giant creature)
- Thundermane Dragon (flying, private top-of-library look, power-4+ creature cast from top + EOT haste)
- Timothar, Baron of Bats (ward-discard, nontoken Vampire dies -> optional {1}+exile -> linked Bat token)
- Trenzalore Clocktower (tap for {U} + time counter; {1}{U}/T/12 time counters/exile wheel if Time Lord)
- Ugin's Mastery (colorless creature cast -> manifest top; attack total power 6+ -> optional turn face up)
- Ukkima, Stalking Shadow (partner with Cazur ETB search, unblockable, LTB power damage + life gain)

No locked engine/compiler/registry files are modified by this module.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import hashlib
import json
import random
from typing import Any

FAMILY_ID = "p2-b46"

FAMILY_CARDS = (
    "Thieving Amalgam",
    "Thundercloud Shaman",
    "Thundermane Dragon",
    "Timothar, Baron of Bats",
    "Trenzalore Clocktower",
    "Ugin's Mastery",
    "Ukkima, Stalking Shadow",
)

CAZUR_NAME = "Cazur, Ruthless Stalker"
NON_PERMANENT_TYPES = frozenset({"Instant", "Sorcery"})


def state_replay_hash(payload: Any) -> str:
    """Return a deterministic SHA-256 hex digest for replay verification."""
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


# ---------------------------------------------------------------------------
# Shared manifest / face-down helpers (Thieving Amalgam & Ugin's Mastery)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ManifestedPermanent:
    """State for a face-down manifested permanent on the battlefield."""

    object_ref: str
    card_name: str
    owner: str
    controller: str
    front_types: tuple[str, ...]
    mana_cost: str = ""
    morph_cost: str | None = None
    is_double_faced: bool = False
    face_down: bool = True
    tapped: bool = False
    origin: str = "manifest"
    manifest_order: int = 0
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("ManifestedPermanent requires schema_version=1")
        if type(self.object_ref) is not str or not self.object_ref:
            raise ValueError("ManifestedPermanent requires a non-empty object_ref")
        if type(self.card_name) is not str or not self.card_name:
            raise ValueError("ManifestedPermanent requires a non-empty card_name")
        if type(self.owner) is not str or not self.owner:
            raise ValueError("ManifestedPermanent requires a non-empty owner")
        if type(self.controller) is not str or not self.controller:
            raise ValueError("ManifestedPermanent requires a non-empty controller")
        if self.manifest_order < 0:
            raise ValueError("manifest_order must be non-negative")
        if self.origin not in ("manifest", "morph", "disguise", "cloak"):
            raise ValueError(f"Unsupported face-down origin {self.origin!r}")

    def characteristics(self) -> dict[str, Any]:
        """Return public battlefield characteristics (2/2 colorless while face down)."""
        if self.face_down:
            return {
                "name": None,
                "power": 2,
                "toughness": 2,
                "colors": (),
                "types": ("Creature",),
                "subtypes": (),
                "mana_cost": "",
                "mana_value": 0,
                "abilities": (),
                "tapped": self.tapped,
                "face_down": True,
                "origin": self.origin,
                "manifest_order": self.manifest_order,
            }
        return {
            "name": self.card_name,
            "types": self.front_types,
            "mana_cost": self.mana_cost,
            "tapped": self.tapped,
            "face_down": False,
            "origin": self.origin,
            "manifest_order": self.manifest_order,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "object_ref": self.object_ref,
            "card_name": self.card_name,
            "owner": self.owner,
            "controller": self.controller,
            "front_types": list(self.front_types),
            "mana_cost": self.mana_cost,
            "morph_cost": self.morph_cost,
            "is_double_faced": self.is_double_faced,
            "face_down": self.face_down,
            "tapped": self.tapped,
            "origin": self.origin,
            "manifest_order": self.manifest_order,
        }

    @classmethod
    def from_dict(cls, value: Any) -> ManifestedPermanent:
        expected = {
            "schema_version",
            "object_ref",
            "card_name",
            "owner",
            "controller",
            "front_types",
            "mana_cost",
            "morph_cost",
            "is_double_faced",
            "face_down",
            "tapped",
            "origin",
            "manifest_order",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("ManifestedPermanent fields are closed")
        return cls(
            schema_version=value["schema_version"],
            object_ref=value["object_ref"],
            card_name=value["card_name"],
            owner=value["owner"],
            controller=value["controller"],
            front_types=tuple(value["front_types"]),
            mana_cost=value["mana_cost"],
            morph_cost=value["morph_cost"],
            is_double_faced=bool(value["is_double_faced"]),
            face_down=bool(value["face_down"]),
            tapped=bool(value["tapped"]),
            origin=value["origin"],
            manifest_order=int(value["manifest_order"]),
        )


def manifest_top_card(
    library: Sequence[Mapping[str, Any]],
    *,
    owner: str,
    controller: str,
    manifest_order: int = 0,
) -> tuple[ManifestedPermanent | None, tuple[Mapping[str, Any], ...]]:
    """Manifest the top card of ``library`` under ``controller``'s control.

    Returns ``(permanent_or_none, remaining_library)``. Empty library returns ``(None, ())``.
    """
    if not library:
        return None, ()
    top = library[0]
    rest = tuple(library[1:])
    perm = ManifestedPermanent(
        object_ref=str(top["object_ref"]),
        card_name=str(top["name"]),
        owner=owner,
        controller=controller,
        front_types=tuple(top.get("types", ())),
        mana_cost=str(top.get("mana_cost", "")),
        morph_cost=top.get("morph_cost"),
        is_double_faced=bool(top.get("is_double_faced", False)),
        face_down=True,
        tapped=False,
        origin="manifest",
        manifest_order=manifest_order,
    )
    return perm, rest


def manifested_public_view(perm: ManifestedPermanent, viewer: str) -> dict[str, Any]:
    """Return a privacy-safe view of a manifested permanent for ``viewer``.

    Only the controller may inspect a face-down permanent; even its owner cannot
    (Thieving Amalgam 2019-08-23 & Ugin's Mastery 2023-07-28 rulings).
    """
    view = perm.characteristics()
    view["object_ref"] = perm.object_ref
    view["owner"] = perm.owner
    view["controller"] = perm.controller
    if perm.face_down and viewer != perm.controller:
        view["hidden_identity"] = True
        view["true_name"] = None
        view["front_types"] = None
        view["mana_cost"] = ""
    else:
        view["hidden_identity"] = False
        view["true_name"] = perm.card_name
        view["front_types"] = perm.front_types
        view["mana_cost"] = perm.mana_cost
    return view


def turn_face_up_manifested(
    perm: ManifestedPermanent,
    *,
    via_special_action: bool = True,
    use_morph_cost: bool = False,
) -> tuple[ManifestedPermanent, dict[str, Any]]:
    """Attempt to turn a face-down manifested permanent face up.

    Preserves ``object_ref`` and ``tapped`` state, and never fires ETB triggers.
    Instant/sorcery cards are revealed and remain face down without firing
    turn-face-up triggers.
    """
    if not perm.face_down:
        return perm, {"status": "already_face_up", "revealed": False, "triggered_face_up": False}

    is_creature = "Creature" in perm.front_types
    is_instant_or_sorcery = bool(NON_PERMANENT_TYPES.intersection(perm.front_types))

    if via_special_action:
        if use_morph_cost:
            if perm.morph_cost is None:
                return perm, {"status": "no_morph_cost", "revealed": False, "triggered_face_up": False}
        elif not is_creature:
            return perm, {"status": "not_creature_card", "revealed": False, "triggered_face_up": False}
        paid_cost = perm.morph_cost if use_morph_cost else perm.mana_cost
    else:
        paid_cost = None
        if is_instant_or_sorcery:
            return perm, {
                "status": "revealed_instant_or_sorcery",
                "revealed": True,
                "revealed_name": perm.card_name,
                "triggered_face_up": False,
                "remains_face_down": True,
            }

    turned = ManifestedPermanent(
        object_ref=perm.object_ref,
        card_name=perm.card_name,
        owner=perm.owner,
        controller=perm.controller,
        front_types=perm.front_types,
        mana_cost=perm.mana_cost,
        morph_cost=perm.morph_cost,
        is_double_faced=perm.is_double_faced,
        face_down=False,
        tapped=perm.tapped,
        origin=perm.origin,
        manifest_order=perm.manifest_order,
    )
    return turned, {
        "status": "turned_face_up",
        "revealed": True,
        "revealed_name": perm.card_name,
        "paid_cost": paid_cost,
        "uses_stack": False,
        "triggers_etb": False,
        "triggered_face_up": True,
        "preserves_tapped_state": turned.tapped == perm.tapped,
    }


def can_manifest_dfc_transform(perm: ManifestedPermanent) -> bool:
    """A transforming double-faced card cannot transform while face down."""
    return not perm.face_down and perm.is_double_faced


def reveal_face_down_on_departure(perm: ManifestedPermanent) -> dict[str, Any]:
    """Leaving the battlefield reveals a face-down permanent to all players."""
    return {
        "object_ref": perm.object_ref,
        "revealed": perm.face_down,
        "revealed_name": perm.card_name,
        "owner": perm.owner,
    }


# ---------------------------------------------------------------------------
# Thieving Amalgam
# ---------------------------------------------------------------------------


def resolve_thieving_amalgam_upkeep(
    *,
    amalgam_controller: str,
    active_player: str,
    active_player_library: Sequence[Mapping[str, Any]],
    manifest_order: int = 0,
) -> tuple[ManifestedPermanent | None, tuple[Mapping[str, Any], ...], dict[str, Any]]:
    """Resolve Thieving Amalgam's beginning-of-opponent's-upkeep manifest trigger."""
    if active_player == amalgam_controller:
        return None, tuple(active_player_library), {
            "triggered": False,
            "reason": "own_upkeep",
        }
    perm, remaining = manifest_top_card(
        active_player_library,
        owner=active_player,
        controller=amalgam_controller,
        manifest_order=manifest_order,
    )
    if perm is None:
        return None, remaining, {
            "triggered": True,
            "manifested": False,
            "reason": "empty_library",
        }
    return perm, remaining, {
        "triggered": True,
        "manifested": True,
        "owner": active_player,
        "controller": amalgam_controller,
        "object_ref": perm.object_ref,
    }


def resolve_thieving_amalgam_death_trigger(
    *,
    amalgam_controller: str,
    dying_permanent: Mapping[str, Any],
    active_players: Iterable[str],
    controller_lost_sba: bool = False,
) -> dict[str, Any]:
    """Resolve Thieving Amalgam's 'creature you control but don't own dies' trigger."""
    is_creature = bool(dying_permanent.get("is_creature", "Creature" in dying_permanent.get("types", ())))
    controller = dying_permanent.get("controller")
    owner = dying_permanent.get("owner")

    if not is_creature:
        return {"triggered": False, "reason": "not_creature"}
    if controller != amalgam_controller:
        return {"triggered": False, "reason": "not_controlled_by_amalgam_controller"}
    if owner == amalgam_controller:
        return {"triggered": False, "reason": "owned_by_controller"}
    if controller_lost_sba:
        return {
            "triggered": True,
            "resolved": False,
            "reason": "controller_lost_before_trigger_saved",
            "owner_life_loss": 0,
            "controller_life_gain": 0,
        }

    owner_still_in_game = owner in set(active_players)
    return {
        "triggered": True,
        "resolved": True,
        "owner": owner,
        "owner_in_game": owner_still_in_game,
        "owner_life_loss": 2 if owner_still_in_game else 0,
        "controller_life_gain": 2,
    }


def exile_manifested_on_controller_leave(
    permanents: Sequence[ManifestedPermanent],
    leaving_player: str,
) -> tuple[tuple[ManifestedPermanent, ...], tuple[str, ...]]:
    """Exile manifested permanents controlled by a player who leaves a multiplayer game."""
    kept: list[ManifestedPermanent] = []
    exiled_refs: list[str] = []
    for perm in permanents:
        if perm.controller == leaving_player or perm.owner == leaving_player:
            exiled_refs.append(perm.object_ref)
        else:
            kept.append(perm)
    return tuple(kept), tuple(exiled_refs)


# ---------------------------------------------------------------------------
# Thundercloud Shaman
# ---------------------------------------------------------------------------


def _is_giant(creature: Mapping[str, Any]) -> bool:
    subtypes = creature.get("subtypes", ())
    return "Giant" in subtypes or bool(creature.get("has_changeling", False))


def resolve_thundercloud_shaman_etb(
    *,
    source_ref: str,
    controller: str,
    battlefield_at_resolution: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Resolve Thundercloud Shaman's ETB trigger using battlefield state at resolution."""
    giant_count = sum(
        1
        for obj in battlefield_at_resolution
        if obj.get("controller") == controller and _is_giant(obj)
    )
    damage_events: list[dict[str, Any]] = []
    if giant_count > 0:
        for obj in battlefield_at_resolution:
            is_creature = bool(obj.get("is_creature", "Creature" in obj.get("types", ())))
            if is_creature and not _is_giant(obj):
                damage_events.append(
                    {
                        "source_ref": source_ref,
                        "target_ref": obj["object_ref"],
                        "amount": giant_count,
                    }
                )
    return {
        "source_ref": source_ref,
        "controller": controller,
        "giant_count_at_resolution": giant_count,
        "damage_events": damage_events,
    }


# ---------------------------------------------------------------------------
# Thundermane Dragon
# ---------------------------------------------------------------------------


def thundermane_top_library_view(
    *,
    controller: str,
    viewer: str,
    library: Sequence[Mapping[str, Any]],
    in_progress_action: bool = False,
) -> dict[str, Any]:
    """Return privacy-safe top-of-library view for Thundermane Dragon.

    Per 2025-04-04 ruling, the controller cannot peek at a new top card while
    casting a spell, playing a land, activating an ability, or taking a special action.
    """
    if viewer != controller:
        return {"can_look": False, "reason": "not_controller", "top_card": None}
    if in_progress_action:
        return {"can_look": False, "reason": "action_in_progress", "top_card": None}
    if not library:
        return {"can_look": True, "reason": "empty_library", "top_card": None}
    return {"can_look": True, "reason": "allowed", "top_card": dict(library[0])}


def can_cast_from_top_with_thundermane(
    top_card: Mapping[str, Any] | None,
    *,
    is_controller_main_phase: bool,
    stack_is_empty: bool,
) -> tuple[bool, str]:
    """Check whether ``top_card`` may be cast via Thundermane Dragon."""
    if top_card is None:
        return False, "empty_library"
    types = top_card.get("types", ())
    if "Creature" not in types:
        return False, "not_creature"
    power = top_card.get("power")
    if power is None or int(power) < 4:
        return False, "power_less_than_4"
    has_flash = bool(top_card.get("has_flash", False)) or ("Flash" in top_card.get("keywords", ()))
    if not has_flash and not (is_controller_main_phase and stack_is_empty):
        return False, "timing_restriction"
    return True, "ok"


def cast_from_top_with_thundermane(
    library: Sequence[Mapping[str, Any]],
    *,
    is_controller_main_phase: bool,
    stack_is_empty: bool,
) -> tuple[dict[str, Any] | None, tuple[Mapping[str, Any], ...], dict[str, Any]]:
    """Cast the top creature spell (power 4+) from library with EOT haste grant."""
    top_card = library[0] if library else None
    ok, reason = can_cast_from_top_with_thundermane(
        top_card,
        is_controller_main_phase=is_controller_main_phase,
        stack_is_empty=stack_is_empty,
    )
    if not ok or top_card is None:
        return None, tuple(library), {"cast": False, "reason": reason}
    cast_spell = {
        **dict(top_card),
        "cast_from_zone": "library_top",
        "granted_keywords_until_eot": ("Haste",),
        "haste_expires_at": "end_of_turn",
        "can_peek_next_top_during_cast": False,
    }
    return cast_spell, tuple(library[1:]), {
        "cast": True,
        "reason": "ok",
        "granted_haste_until_eot": True,
        "can_peek_next_top_during_cast": False,
    }


# ---------------------------------------------------------------------------
# Timothar, Baron of Bats
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TimotharBatToken:
    """A 1/1 black Bat token with flying and an optional linked return trigger."""

    token_ref: str
    controller: str
    linked_exiled_card_ref: str | None
    is_copy: bool = False
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("TimotharBatToken requires schema_version=1")
        if type(self.token_ref) is not str or not self.token_ref:
            raise ValueError("TimotharBatToken requires a non-empty token_ref")
        if type(self.controller) is not str or not self.controller:
            raise ValueError("TimotharBatToken requires a non-empty controller")
        if self.is_copy and self.linked_exiled_card_ref is not None:
            raise ValueError("Copied Bat tokens do not inherit Timothar's linked ability")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "token_ref": self.token_ref,
            "controller": self.controller,
            "linked_exiled_card_ref": self.linked_exiled_card_ref,
            "is_copy": self.is_copy,
        }

    @classmethod
    def from_dict(cls, value: Any) -> TimotharBatToken:
        expected = {
            "schema_version",
            "token_ref",
            "controller",
            "linked_exiled_card_ref",
            "is_copy",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("TimotharBatToken fields are closed")
        return cls(
            schema_version=value["schema_version"],
            token_ref=value["token_ref"],
            controller=value["controller"],
            linked_exiled_card_ref=value["linked_exiled_card_ref"],
            is_copy=bool(value["is_copy"]),
        )


def resolve_timothar_ward(
    *,
    opponent_has_card_to_discard: bool,
    opponent_discards: bool,
) -> dict[str, Any]:
    """Resolve Timothar's 'Ward—Discard a card' trigger."""
    paid = opponent_has_card_to_discard and opponent_discards
    return {"ward_cost": "discard_card", "paid": paid, "countered": not paid}


def resolve_timothar_vampire_dies(
    *,
    timothar_ref: str,
    timothar_controller: str,
    dying_permanent: Mapping[str, Any],
    card_still_in_graveyard: bool,
    pay_one_mana: bool,
    token_refs: Sequence[str] = ("bat-1",),
) -> tuple[tuple[TimotharBatToken, ...], dict[str, Any]]:
    """Resolve Timothar's dies trigger for another nontoken Vampire you control."""
    if dying_permanent.get("object_ref") == timothar_ref:
        return (), {"triggered": False, "reason": "self_died"}
    if bool(dying_permanent.get("is_token", False)):
        return (), {"triggered": False, "reason": "is_token"}
    if dying_permanent.get("controller") != timothar_controller:
        return (), {"triggered": False, "reason": "not_controlled_by_timothar_controller"}
    if "Vampire" not in dying_permanent.get("subtypes", ()):
        return (), {"triggered": False, "reason": "not_vampire"}

    if not card_still_in_graveyard:
        return (), {
            "triggered": True,
            "paid": False,
            "exiled": False,
            "reason": "card_not_in_graveyard",
        }
    if not pay_one_mana:
        return (), {
            "triggered": True,
            "paid": False,
            "exiled": False,
            "reason": "declined_or_unpaid",
        }
    if not token_refs:
        raise ValueError("At least one token_ref is required when creating Bat tokens")

    exiled_ref = str(dying_permanent["object_ref"])
    tokens = tuple(
        TimotharBatToken(
            token_ref=ref,
            controller=timothar_controller,
            linked_exiled_card_ref=exiled_ref,
            is_copy=False,
        )
        for ref in token_refs
    )
    return tokens, {
        "triggered": True,
        "paid": True,
        "exiled": True,
        "exiled_card_ref": exiled_ref,
        "exiled_from_owner": dying_permanent.get("owner"),
        "token_count": len(tokens),
        "token_characteristics": {
            "power": 1,
            "toughness": 1,
            "colors": ("B",),
            "types": ("Creature",),
            "subtypes": ("Bat",),
            "keywords": ("Flying",),
        },
    }


def copy_timothar_bat_token(source: TimotharBatToken, new_token_ref: str) -> TimotharBatToken:
    """Copy a Bat token; per ruling, copies do not have Timothar's granted ability."""
    return TimotharBatToken(
        token_ref=new_token_ref,
        controller=source.controller,
        linked_exiled_card_ref=None,
        is_copy=True,
    )


def resolve_timothar_bat_combat_damage(
    token: TimotharBatToken,
    *,
    is_combat_damage: bool,
    damaged_is_player: bool,
    exile_zone: Iterable[str],
) -> dict[str, Any]:
    """Resolve a Bat token's granted combat-damage-to-player trigger."""
    if token.is_copy or token.linked_exiled_card_ref is None:
        return {"triggered": False, "reason": "no_linked_ability"}
    if not is_combat_damage or not damaged_is_player:
        return {"triggered": False, "reason": "not_combat_damage_to_player"}

    card_ref = token.linked_exiled_card_ref
    in_exile = card_ref in set(exile_zone)
    # Per ruling, Bat is still sacrificed even if the exiled card is no longer in exile.
    return {
        "triggered": True,
        "sacrifice_token_ref": token.token_ref,
        "returned_card_ref": card_ref if in_exile else None,
        "returned_controller": token.controller if in_exile else None,
        "returned_tapped": True if in_exile else False,
        "exiled_card_missing": not in_exile,
    }


# ---------------------------------------------------------------------------
# Trenzalore Clocktower
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TrenzaloreClocktowerState:
    """Per-object state for Trenzalore Clocktower."""

    source_ref: str
    controller: str
    time_counters: int = 0
    tapped: bool = False
    exiled: bool = False
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("TrenzaloreClocktowerState requires schema_version=1")
        if type(self.source_ref) is not str or not self.source_ref:
            raise ValueError("TrenzaloreClocktowerState requires a non-empty source_ref")
        if type(self.controller) is not str or not self.controller:
            raise ValueError("TrenzaloreClocktowerState requires a non-empty controller")
        if self.time_counters < 0:
            raise ValueError("time_counters must be non-negative")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "source_ref": self.source_ref,
            "controller": self.controller,
            "time_counters": self.time_counters,
            "tapped": self.tapped,
            "exiled": self.exiled,
        }

    @classmethod
    def from_dict(cls, value: Any) -> TrenzaloreClocktowerState:
        expected = {
            "schema_version",
            "source_ref",
            "controller",
            "time_counters",
            "tapped",
            "exiled",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("TrenzaloreClocktowerState fields are closed")
        return cls(
            schema_version=value["schema_version"],
            source_ref=value["source_ref"],
            controller=value["controller"],
            time_counters=int(value["time_counters"]),
            tapped=bool(value["tapped"]),
            exiled=bool(value["exiled"]),
        )


def activate_clocktower_mana(
    state: TrenzaloreClocktowerState,
) -> tuple[TrenzaloreClocktowerState, dict[str, Any]]:
    """Activate '{T}: Add {U}. Put a time counter on Trenzalore Clocktower.'"""
    if state.exiled:
        return state, {"activated": False, "reason": "exiled"}
    if state.tapped:
        return state, {"activated": False, "reason": "already_tapped"}
    next_state = TrenzaloreClocktowerState(
        source_ref=state.source_ref,
        controller=state.controller,
        time_counters=state.time_counters + 1,
        tapped=True,
        exiled=False,
    )
    return next_state, {"activated": True, "mana_added": "U", "time_counters": next_state.time_counters}


def activate_clocktower_wheel(
    state: TrenzaloreClocktowerState,
    *,
    controls_time_lord: bool,
    can_pay_1u: bool,
    hand: Sequence[str],
    graveyard: Sequence[str],
    library: Sequence[str],
    seed: int = 0,
) -> tuple[TrenzaloreClocktowerState, dict[str, Any]]:
    """Activate Trenzalore Clocktower's twelve-counter exile wheel ability."""
    if state.exiled:
        return state, {"activated": False, "reason": "exiled"}
    if not controls_time_lord:
        return state, {"activated": False, "reason": "no_time_lord"}
    if state.tapped:
        return state, {"activated": False, "reason": "already_tapped"}
    if state.time_counters < 12:
        return state, {"activated": False, "reason": "insufficient_time_counters"}
    if not can_pay_1u:
        return state, {"activated": False, "reason": "cannot_pay_mana"}

    next_state = TrenzaloreClocktowerState(
        source_ref=state.source_ref,
        controller=state.controller,
        time_counters=state.time_counters - 12,
        tapped=True,
        exiled=True,
    )
    combined = list(library) + list(graveyard) + list(hand)
    rng = random.Random(seed)
    rng.shuffle(combined)
    drawn = tuple(combined[:7])
    remaining_library = tuple(combined[7:])
    return next_state, {
        "activated": True,
        "exiled_source": True,
        "drawn": drawn,
        "remaining_library": remaining_library,
        "attempted_empty_library_draw": len(combined) < 7,
    }


# ---------------------------------------------------------------------------
# Ugin's Mastery
# ---------------------------------------------------------------------------


def resolve_ugins_mastery_cast_trigger(
    *,
    mastery_controller: str,
    caster: str,
    spell: Mapping[str, Any],
    library: Sequence[Mapping[str, Any]],
    manifest_order: int = 0,
) -> tuple[ManifestedPermanent | None, tuple[Mapping[str, Any], ...], dict[str, Any]]:
    """Resolve 'Whenever you cast a colorless creature spell, manifest the top card.'"""
    if caster != mastery_controller:
        return None, tuple(library), {"triggered": False, "reason": "not_controller_spell"}
    is_creature = "Creature" in spell.get("types", ())
    colors = tuple(spell.get("colors", ()))
    if not is_creature:
        return None, tuple(library), {"triggered": False, "reason": "not_creature_spell"}
    if colors:
        return None, tuple(library), {"triggered": False, "reason": "not_colorless"}
    perm, remaining = manifest_top_card(
        library,
        owner=mastery_controller,
        controller=mastery_controller,
        manifest_order=manifest_order,
    )
    if perm is None:
        return None, remaining, {"triggered": True, "manifested": False, "reason": "empty_library"}
    return perm, remaining, {"triggered": True, "manifested": True, "object_ref": perm.object_ref}


def resolve_ugins_mastery_attack_trigger(
    *,
    mastery_controller: str,
    attackers: Sequence[Mapping[str, Any]],
    target_face_down: ManifestedPermanent | None = None,
) -> tuple[ManifestedPermanent | None, dict[str, Any]]:
    """Resolve 'attack with creatures with total power 6 or greater' trigger."""
    total_power = sum(
        int(c.get("power", 0))
        for c in attackers
        if c.get("controller") == mastery_controller
    )
    if total_power < 6:
        return target_face_down, {
            "triggered": False,
            "total_power": total_power,
            "reason": "total_power_less_than_6",
        }
    if target_face_down is None:
        return None, {
            "triggered": True,
            "total_power": total_power,
            "turned_face_up": False,
            "reason": "declined_or_no_target",
        }
    if target_face_down.controller != mastery_controller:
        return target_face_down, {
            "triggered": True,
            "total_power": total_power,
            "turned_face_up": False,
            "reason": "target_not_controlled",
        }
    turned, outcome = turn_face_up_manifested(target_face_down, via_special_action=False)
    return turned, {
        "triggered": True,
        "total_power": total_power,
        "turned_face_up": outcome["status"] == "turned_face_up",
        **outcome,
    }


# ---------------------------------------------------------------------------
# Ukkima, Stalking Shadow
# ---------------------------------------------------------------------------


def ukkima_can_be_blocked(blocker: Mapping[str, Any] | None = None) -> bool:
    """Ukkima can't be blocked."""
    return False


def resolve_ukkima_partner_with_etb(
    *,
    target_player_valid: bool,
    accept_search: bool,
    target_library: Sequence[str],
    seed: int = 0,
) -> dict[str, Any]:
    """Resolve 'Partner with Cazur, Ruthless Stalker' ETB trigger."""
    if not target_player_valid:
        return {"resolved": False, "reason": "illegal_target"}
    if not accept_search:
        return {"resolved": True, "found": False, "shuffled": False, "hand_added": None}
    lib = list(target_library)
    found = CAZUR_NAME in lib
    if found:
        lib.remove(CAZUR_NAME)
    rng = random.Random(seed)
    rng.shuffle(lib)
    return {
        "resolved": True,
        "found": found,
        "shuffled": True,
        "hand_added": CAZUR_NAME if found else None,
        "remaining_library": tuple(lib),
    }


def resolve_ukkima_ltb_trigger(
    *,
    last_known_power: int,
    target_player_legal: bool,
    controller_lost_sba: bool = False,
) -> dict[str, Any]:
    """Resolve Ukkima's leaves-the-battlefield damage + life gain trigger.

    Per 2020-04-17 rulings:
    - If target player is illegal at resolution, the ability fizzles and you gain no life.
    - Negative last-known power deals 0 damage and gains 0 life.
    - If controller's life hits 0 at the same time Ukkima dies, controller loses before
      the trigger goes on the stack.
    """
    if controller_lost_sba:
        return {
            "went_on_stack": False,
            "resolved": False,
            "reason": "controller_lost_sba",
            "damage": 0,
            "life_gain": 0,
        }
    if not target_player_legal:
        return {
            "went_on_stack": True,
            "resolved": False,
            "reason": "illegal_target_fizzled",
            "damage": 0,
            "life_gain": 0,
        }
    amount = max(0, int(last_known_power))
    return {
        "went_on_stack": True,
        "resolved": True,
        "reason": "ok",
        "damage": amount,
        "life_gain": amount,
    }
