"""Shared manifest face-down permanent lifecycle helpers for ``quorune.rules.p2_*``.

Consolidates creation, privacy-safe viewer projection, turn-face-up checks and
transitions, DFC transform gating, departure reveal, and controller-leave exile
for ``p2_b45``, ``p2_b46``, and ``p2_combat_decl``.

Privacy invariant:
- ``p2_b45`` and ``p2_b46`` (Thieving Amalgam / Ugin's Mastery): only the
  controller may inspect a face-down permanent's identity (``allow_owner_peek=False``).
- ``p2_combat_decl`` (Jeskai Infiltrator rulings 18407 & 18411): owner may also
  inspect their own face-down permanent (``allow_owner_peek=True``).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
import hashlib
import random
from typing import Any

from ..manifest import MANIFEST_MARKER, library_face_down_annotations, manifest_characteristics
from .p2_common import is_creature, is_instant_or_sorcery

NON_PERMANENT_TYPES: frozenset[str] = frozenset({"Instant", "Sorcery"})
VALID_FACE_DOWN_ORIGINS: tuple[str, ...] = ("manifest", "morph", "disguise", "cloak")
_MANIFEST_TRANSIENT_ANNOTATIONS: tuple[str, ...] = (
    MANIFEST_MARKER,
    "manifest_characteristics",
    "manifest_pile_seed_hash",
)
_MANIFESTED_RECORD_FIELDS = frozenset({
    "schema_version", "object_ref", "card_name", "owner", "controller",
    "front_types", "mana_cost", "morph_cost", "is_double_faced",
    "face_down", "tapped", "origin", "manifest_order",
})


def face_down_public_characteristics() -> dict[str, Any]:
    """Return base face-down 2/2 colorless creature characteristics."""
    return {
        "name": "", "mana_cost": "", "mana_value": 0, "type_line": "Creature",
        "colors": [], "power": 2, "toughness": 2, "abilities": [],
    }


def viewer_sees_hidden_identity(
    *, face_down: bool, controller: str | None, viewer: str,
    owner: str | None = None, allow_owner_peek: bool = False,
    reveal_when_face_up: bool = True,
) -> bool:
    """Return whether ``viewer`` may inspect hidden identity fields."""
    if (reveal_when_face_up and not face_down) or viewer == controller:
        return True
    return bool(face_down and allow_owner_peek and owner is not None and viewer == owner)


def check_manifest_turn_up(
    *, face_down: bool, is_manifested: bool, is_creature_card: bool,
    payment_method: str = "mana_cost", morph_cost: Any = None,
    morph_require_non_none: bool = False, has_priority: bool = True,
    zone: str | None = None, controller: str | None = None, actor: str | None = None,
    mana_cost: str | None = None, require_mana_cost: bool = False,
    reason_not_face_down: str = "already_face_up",
    reason_not_creature: str = "not_a_creature_card",
    reason_no_morph: str = "no_morph_ability", ok_reason: str | None = None,
) -> tuple[bool, str | None]:
    """Canonical legality check for turning a face-down permanent face up."""
    if not has_priority:
        return False, "no_priority"
    if (zone is not None and zone != "battlefield") or not face_down:
        return False, reason_not_face_down
    if payment_method == "morph":
        has_morph = morph_cost is not None if morph_require_non_none else bool(morph_cost)
        return (True, ok_reason) if has_morph else (False, reason_no_morph)
    if payment_method != "mana_cost":
        return False, "unknown_payment_method"
    if not is_manifested:
        return False, "not_manifested"
    if actor is not None and controller != actor:
        return False, "not_controller"
    if not is_creature_card:
        return False, reason_not_creature
    if require_mana_cost and not mana_cost:
        return False, "no_mana_cost"
    return True, ok_reason


# ---------------------------------------------------------------------------
# Dict-based manifest lifecycle (p2_b45: Temur War Shaman)
# ---------------------------------------------------------------------------


def manifest_top_card_dict(
    controller_seat: str, top_card: Mapping[str, Any], *, entry_ordinal: int,
) -> dict[str, Any]:
    """Manifest ``top_card`` onto the battlefield face down as a 2/2 creature."""
    return {
        "id": top_card["id"], "controller": controller_seat,
        "owner": top_card.get("owner", controller_seat), "zone": "battlefield",
        "face_down": True, "manifested": True, "entry_ordinal": entry_ordinal,
        "tapped": False, "abilities_removed": False, "attached_ids": [],
        "actual_card": dict(top_card),
        "characteristics": face_down_public_characteristics(),
    }


def manifest_public_view(permanent: Mapping[str, Any], viewer_seat: str) -> dict[str, Any]:
    """Return a privacy-safe view of a face-down manifested permanent."""
    if viewer_sees_hidden_identity(
        face_down=bool(permanent.get("face_down", False)),
        controller=permanent.get("controller"), viewer=viewer_seat,
    ):
        return dict(permanent)
    return {
        "id": permanent["id"], "controller": permanent["controller"],
        "owner": permanent["owner"], "zone": permanent["zone"], "face_down": True,
        "manifested": permanent.get("manifested", False),
        "entry_ordinal": permanent.get("entry_ordinal"),
        "tapped": permanent.get("tapped", False),
        "attached_ids": list(permanent.get("attached_ids", ())),
        "characteristics": dict(permanent["characteristics"]),
    }


def can_turn_manifest_face_up(
    permanent: Mapping[str, Any], *, payment_method: str = "mana_cost", has_priority: bool = True,
) -> tuple[bool, str | None]:
    """Check whether a face-down manifested permanent can be turned face up."""
    actual = permanent.get("actual_card", {})
    return check_manifest_turn_up(
        face_down=bool(permanent.get("face_down", False)),
        is_manifested=bool(permanent.get("manifested", False)),
        is_creature_card=is_creature(actual),
        payment_method=payment_method, morph_cost=actual.get("morph_cost"),
        has_priority=has_priority,
    )


def turn_permanent_face_up(permanent: Mapping[str, Any], *, shaman_controller: str) -> dict[str, Any]:
    """Attempt to turn ``permanent`` face up and report Temur War Shaman trigger."""
    actual = permanent.get("actual_card", {})
    if is_instant_or_sorcery(actual):
        return {
            "permanent": dict(permanent), "turned_face_up": False, "revealed_to_all": True,
            "reason": "instant_or_sorcery_stays_face_down",
            "triggers_etb": False, "triggers_shaman": False,
        }
    creature_card = is_creature(actual)
    updated = dict(permanent)
    updated["face_down"] = False
    updated["tapped"] = bool(permanent.get("tapped", False))
    updated["attached_ids"] = list(permanent.get("attached_ids", ()))
    updated["characteristics"] = {
        "name": actual.get("name", ""), "mana_cost": actual.get("mana_cost", ""),
        "mana_value": int(actual.get("mana_value", 0)),
        "type_line": actual.get("type_line", ""), "colors": list(actual.get("colors", ())),
        "power": int(actual.get("power", 0)) if creature_card else None,
        "toughness": int(actual.get("toughness", 0)) if creature_card else None,
    }
    return {
        "permanent": updated, "turned_face_up": True, "revealed_to_all": True,
        "reason": None, "uses_stack": False, "triggers_etb": False,
        "triggers_shaman": creature_card and updated.get("controller") == shaman_controller,
    }


# ---------------------------------------------------------------------------
# Record-based manifest lifecycle (p2_b46: Thieving Amalgam & Ugin's Mastery)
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
        for field_name in ("object_ref", "card_name", "owner", "controller"):
            val = getattr(self, field_name)
            if type(val) is not str or not val:
                raise ValueError(f"ManifestedPermanent requires a non-empty {field_name}")
        if self.manifest_order < 0:
            raise ValueError("manifest_order must be non-negative")
        if self.origin not in VALID_FACE_DOWN_ORIGINS:
            raise ValueError(f"Unsupported face-down origin {self.origin!r}")

    def characteristics(self) -> dict[str, Any]:
        """Return public battlefield characteristics (2/2 colorless while face down)."""
        common = {
            "tapped": self.tapped, "face_down": self.face_down,
            "origin": self.origin, "manifest_order": self.manifest_order,
        }
        if self.face_down:
            return {
                "name": None, "power": 2, "toughness": 2, "colors": (),
                "types": ("Creature",), "subtypes": (), "mana_cost": "",
                "mana_value": 0, "abilities": (), **common,
            }
        return {"name": self.card_name, "types": self.front_types, "mana_cost": self.mana_cost, **common}

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["front_types"] = list(self.front_types)
        return data

    @classmethod
    def from_dict(cls, value: Any) -> ManifestedPermanent:
        if not isinstance(value, Mapping) or set(value) != _MANIFESTED_RECORD_FIELDS:
            raise ValueError("ManifestedPermanent fields are closed")
        return cls(
            schema_version=value["schema_version"], object_ref=value["object_ref"],
            card_name=value["card_name"], owner=value["owner"], controller=value["controller"],
            front_types=tuple(value["front_types"]), mana_cost=value["mana_cost"],
            morph_cost=value["morph_cost"], is_double_faced=bool(value["is_double_faced"]),
            face_down=bool(value["face_down"]), tapped=bool(value["tapped"]),
            origin=value["origin"], manifest_order=int(value["manifest_order"]),
        )


def manifest_top_card_record(
    library: Sequence[Mapping[str, Any]], *, owner: str, controller: str, manifest_order: int = 0,
) -> tuple[ManifestedPermanent | None, tuple[Mapping[str, Any], ...]]:
    """Manifest the top card of ``library`` under ``controller``'s control."""
    if not library:
        return None, ()
    top = library[0]
    perm = ManifestedPermanent(
        object_ref=str(top["object_ref"]), card_name=str(top["name"]),
        owner=owner, controller=controller, front_types=tuple(top.get("types", ())),
        mana_cost=str(top.get("mana_cost", "")), morph_cost=top.get("morph_cost"),
        is_double_faced=bool(top.get("is_double_faced", False)),
        manifest_order=manifest_order,
    )
    return perm, tuple(library[1:])


def manifested_public_view(perm: ManifestedPermanent, viewer: str) -> dict[str, Any]:
    """Return a privacy-safe view of a manifested permanent for ``viewer``."""
    visible = viewer_sees_hidden_identity(
        face_down=perm.face_down, controller=perm.controller, viewer=viewer,
    )
    return {
        **perm.characteristics(),
        "object_ref": perm.object_ref, "owner": perm.owner, "controller": perm.controller,
        "hidden_identity": not visible,
        "true_name": perm.card_name if visible else None,
        "front_types": perm.front_types if visible else None,
        "mana_cost": perm.mana_cost if visible else "",
    }


def turn_face_up_manifested(
    perm: ManifestedPermanent, *, via_special_action: bool = True, use_morph_cost: bool = False,
) -> tuple[ManifestedPermanent, dict[str, Any]]:
    """Attempt to turn a face-down manifested permanent face up."""
    if via_special_action:
        ok, reason = check_manifest_turn_up(
            face_down=perm.face_down, is_manifested=True,
            is_creature_card="Creature" in perm.front_types,
            payment_method="morph" if use_morph_cost else "mana_cost",
            morph_cost=perm.morph_cost, morph_require_non_none=True,
            reason_not_creature="not_creature_card", reason_no_morph="no_morph_cost",
        )
        if not ok:
            return perm, {"status": reason, "revealed": False, "triggered_face_up": False}
        paid_cost = perm.morph_cost if use_morph_cost else perm.mana_cost
    else:
        if not perm.face_down:
            return perm, {"status": "already_face_up", "revealed": False, "triggered_face_up": False}
        paid_cost = None
        if NON_PERMANENT_TYPES.intersection(perm.front_types):
            return perm, {
                "status": "revealed_instant_or_sorcery", "revealed": True,
                "revealed_name": perm.card_name, "triggered_face_up": False,
                "remains_face_down": True,
            }
    turned = replace(perm, face_down=False)
    return turned, {
        "status": "turned_face_up", "revealed": True, "revealed_name": perm.card_name,
        "paid_cost": paid_cost, "uses_stack": False, "triggers_etb": False,
        "triggered_face_up": True, "preserves_tapped_state": turned.tapped == perm.tapped,
    }


def can_manifest_dfc_transform(perm: ManifestedPermanent) -> bool:
    """A transforming double-faced card cannot transform while face down."""
    return not perm.face_down and perm.is_double_faced


def reveal_face_down_on_departure(perm: ManifestedPermanent) -> dict[str, Any]:
    """Leaving the battlefield reveals a face-down permanent to all players."""
    return {
        "object_ref": perm.object_ref, "revealed": perm.face_down,
        "revealed_name": perm.card_name, "owner": perm.owner,
    }


def exile_manifested_on_controller_leave(
    permanents: Sequence[ManifestedPermanent], leaving_player: str,
) -> tuple[tuple[ManifestedPermanent, ...], tuple[str, ...]]:
    """Exile manifested permanents controlled or owned by a leaving multiplayer player."""
    kept = tuple(p for p in permanents if p.controller != leaving_player and p.owner != leaving_player)
    exiled = tuple(p.object_ref for p in permanents if p.controller == leaving_player or p.owner == leaving_player)
    return kept, exiled


# ---------------------------------------------------------------------------
# Snapshot-based manifest lifecycle (p2_combat_decl: Jeskai Infiltrator)
# ---------------------------------------------------------------------------


def manifest_pile_to_battlefield(
    pile: list[Any], *, controller: str, next_entered_order: int, shuffle_seed: str,
    bump_incarnation: Callable[[str], str], exile: list[Any], battlefield: list[Any],
) -> tuple[str, ...]:
    """Deterministically shuffle ``pile`` and manifest each snapshot onto ``battlefield``."""
    random.Random(shuffle_seed).shuffle(pile)
    manifest_ann = library_face_down_annotations(cloaked=False)
    seed_hash = hashlib.sha256(shuffle_seed.encode("utf-8")).hexdigest()[:16]
    manifested_ids: list[str] = []
    for order, card in enumerate(pile, start=next_entered_order):
        exile.remove(card)
        card.zone = "battlefield"
        card.controller = controller
        card.face_down = True
        card.summoning_sick = True
        card.tapped = False
        card.entered_order = order
        card.logical_object_id = bump_incarnation(card.logical_object_id)
        card.annotations = {
            **manifest_ann,
            "manifest_characteristics": manifest_characteristics(),
            "manifest_pile_seed_hash": seed_hash,
        }
        battlefield.append(card)
        manifested_ids.append(card.object_id)
    return tuple(manifested_ids)


def project_manifested_for_viewer(card: Any, *, viewer: str) -> dict[str, Any]:
    """Project a manifested ``CardSnapshot`` for ``viewer`` (owner may peek while face down)."""
    public = card.public_summary()
    if viewer_sees_hidden_identity(
        face_down=card.face_down, controller=card.controller, viewer=viewer,
        owner=card.owner, allow_owner_peek=True, reveal_when_face_up=False,
    ):
        return {
            **public,
            "visible_identity": {
                "name": card.name, "oracle_id": card.oracle_id,
                "mana_cost": card.mana_cost, "type_line": card.type_line,
                "can_turn_face_up_as_creature": card.is_creature() or "creature" in card.type_line.casefold(),
            },
        }
    return public


def can_turn_up_manifested(card: Any, *, actor: str) -> tuple[bool, str]:
    """Special-action check to turn a manifested ``CardSnapshot`` face up (CR 701.40b)."""
    front_types = card.type_line.casefold().split("—")[0].split()
    ok, reason = check_manifest_turn_up(
        face_down=card.face_down, is_manifested=MANIFEST_MARKER in card.annotations,
        is_creature_card="creature" in front_types, zone=card.zone,
        controller=card.controller, actor=actor, mana_cost=card.mana_cost,
        require_mana_cost=True, reason_not_face_down="not_face_down_on_battlefield",
        ok_reason="ok_special_action",
    )
    return ok, reason or "ok_special_action"


def turn_up_manifested(card: Any, *, actor: str) -> tuple[bool, str]:
    """Turn a manifested creature snapshot face up (preserves tapped state, no ETB)."""
    ok, reason = can_turn_up_manifested(card, actor=actor)
    if not ok:
        return False, reason
    card.face_down = False
    for key in _MANIFEST_TRANSIENT_ANNOTATIONS:
        card.annotations.pop(key, None)
    return True, "turned_face_up"


__all__ = [
    "ManifestedPermanent", "NON_PERMANENT_TYPES", "VALID_FACE_DOWN_ORIGINS",
    "can_manifest_dfc_transform", "can_turn_manifest_face_up", "can_turn_up_manifested",
    "check_manifest_turn_up", "exile_manifested_on_controller_leave",
    "face_down_public_characteristics", "manifest_pile_to_battlefield",
    "manifest_public_view", "manifest_top_card_dict", "manifest_top_card_record",
    "manifested_public_view", "project_manifested_for_viewer",
    "reveal_face_down_on_departure", "turn_face_up_manifested",
    "turn_permanent_face_up", "turn_up_manifested", "viewer_sees_hidden_identity",
]
