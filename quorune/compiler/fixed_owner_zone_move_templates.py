from __future__ import annotations

"""Closed single-object and selected owner-destination zone-move grammar."""

from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
import hashlib
from . import regex_working_set as re
from typing import Any, Mapping

from ..attachment_references import (
    AttachmentReferenceKind,
    AttachmentReferenceSpec,
)
from ..object_predicate import ObjectQuerySpec
from ..public_zone_moves import (
    FIXED_OWNER_ZONE_MOVE_MECHANIC, GRAVEYARD_LIBRARY_TARGET_FIELD,
    owned_permanent_library_bottom_target_schema,
)
from ..rules.source_references import (
    SourceReferenceSpec,
    source_self_permanent_type,
)
from ..targets import TargetGroup
from ..util import stable_json
from .fixed_entry_return_requirements import FixedEntryReturnRequirementSpec
from ..rules.opponent_spell_or_permanent_return import (
    ENTRY_SUBJECT, SUBJECT as OPPONENT_RETURN_SUBJECT, effect as opponent_return_effect,
    entry_effect, entry_target_schema, target_schema as opponent_return_target_schema,
    SPELL_SUBJECT, spell_return_effect, spell_return_target_schema,
    SPELL_OR_CREATURE, spell_or_creature_effect, spell_or_creature_schema,
    OPPOSING_SPELL_SUBJECT, spell_effect, spell_target_schema,
    MIXED_ORDINAL_SUBJECT, mixed_ordinal_effect, mixed_ordinal_target_schema,
)
from .direct_target import direct_permanent_target_spec
from .return_to_hand_templates import _own_graveyard_characteristic_target
from ..rules.graveyard_card_targets import (
    GraveyardCardTargetKind, OwnGraveyardCardTargetSpec,
    PublicGraveyardCardTargetKind, PublicGraveyardCardTargetSpec,
)
from .effect_template_result import EffectTemplate


class FixedOwnerZoneMoveReference(str, Enum):
    TARGET = "target"
    SOURCE = "source"
    SOURCE_ATTACHMENT = "source_attachment"
    PUBLIC_CHOICE = "public_choice"


@dataclass(frozen=True, slots=True)
class FixedOwnerZoneMoveTemplate(EffectTemplate[Mapping[str, Any] | None]):
    """One closed single-object or selected owner-destination zone move."""

    reference: FixedOwnerZoneMoveReference
    destination: str
    subject_id: str
    target_schema: Mapping[str, Any] | None = None
    library_position: str | int | None = None
    shuffle: bool = False
    attachment_reference: AttachmentReferenceSpec | None = None
    choice_query: ObjectQuerySpec | None = None
    choice_players: str | None = None
    graveyard_library_target: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.reference, FixedOwnerZoneMoveReference):
            raise ValueError("Owner-zone move reference is unsupported")
        if self.destination not in {"graveyard", "hand", "library"}:
            raise ValueError("Owner-zone move destination is unsupported")
        if type(self.subject_id) is not str or not self.subject_id:
            raise ValueError("Owner-zone move subject identity is required")
        if type(self.shuffle) is not bool:
            raise ValueError("Owner-zone move shuffle flag must be boolean")
        if self.destination == "library":
            if self.shuffle is not (self.library_position is None):
                raise ValueError(
                    "Owner-library moves require one position or shuffle"
                )
            if self.library_position not in {None, "top", "bottom", 2, 3, 4}:
                raise ValueError("Owner-library position is unsupported")
        elif self.library_position is not None or self.shuffle:
            raise ValueError(
                "Only owner-library moves accept position or shuffle"
            )

        targeted = self.reference is FixedOwnerZoneMoveReference.TARGET
        attached = self.reference is FixedOwnerZoneMoveReference.SOURCE_ATTACHMENT
        selected = self.reference is FixedOwnerZoneMoveReference.PUBLIC_CHOICE
        if type(self.graveyard_library_target) is not bool or (
            self.graveyard_library_target and (not targeted or self.destination != "library"
                or self.library_position not in {"top", "bottom"})
        ):
            raise ValueError("Graveyard library movement requires a targeted library edge")
        if targeted:
            if self.target_schema is None:
                raise ValueError("Targeted owner-zone moves require a target schema")
            schema = deepcopy(dict(self.target_schema))
            group = TargetGroup.from_mapping(schema)
            if self.graveyard_library_target and group.zones != ("graveyard",):
                raise ValueError("Graveyard library movement requires a graveyard target")
            minimum = {0, 1} if self.graveyard_library_target else {1}
            if group.min_targets not in minimum or group.max_targets != 1:
                raise ValueError("Owner-zone moves require exactly one target")
            object.__setattr__(self, "target_schema", schema)
        elif self.target_schema is not None:
            raise ValueError("Nontargeted owner-zone moves cannot carry targets")
        if attached is not isinstance(
            self.attachment_reference,
            AttachmentReferenceSpec,
        ):
            raise ValueError("Attachment owner-zone reference is inconsistent")
        if selected is not isinstance(self.choice_query, ObjectQuerySpec):
            raise ValueError("Selected owner-zone move query is inconsistent")
        if selected:
            if (
                self.destination != "hand"
                or self.choice_players not in {"controller", "all"}
            ):
                raise ValueError("Selected owner-zone move scope is unsupported")
        elif self.choice_query is not None or self.choice_players is not None:
            raise ValueError("Only selected owner-zone moves carry a query")

    @property
    def template_id(self) -> str:
        identity = {
            "reference": self.reference.value,
            "destination": self.destination,
            "subject": self.subject_id,
            "target_schema": dict(self.target_schema or {}),
            "library_position": self.library_position,
            "shuffle": self.shuffle,
            "attachment_reference": (
                self.attachment_reference.to_dict()
                if self.attachment_reference is not None
                else None
            ),
            "choice_query": (
                self.choice_query.to_dict()
                if self.choice_query is not None
                else None
            ),
            "choice_players": self.choice_players,
        }
        if self.graveyard_library_target:
            identity[GRAVEYARD_LIBRARY_TARGET_FIELD] = 1
        digest = hashlib.sha256(stable_json(identity).encode("utf-8")).hexdigest()
        return f"fixed-owner-zone-move-{digest[:16]}-v1"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        if self.subject_id == MIXED_ORDINAL_SUBJECT:
            return (mixed_ordinal_effect(),)
        if self.subject_id == ENTRY_SUBJECT:
            return (entry_effect(),)
        if self.subject_id == OPPOSING_SPELL_SUBJECT:
            return (spell_effect(),)
        if self.subject_id == OPPONENT_RETURN_SUBJECT:
            return (opponent_return_effect(),)
        if self.subject_id == SPELL_SUBJECT:
            return (spell_return_effect(),)
        if self.subject_id == SPELL_OR_CREATURE:
            return (spell_or_creature_effect(),)
        if self.reference is FixedOwnerZoneMoveReference.PUBLIC_CHOICE:
            assert self.choice_query is not None
            choice = deepcopy(
                FixedEntryReturnRequirementSpec(
                    count=1,
                    predicate=self.choice_query,
                    excludes_source=False,
                    sacrifice_source_unless_paid=False,
                ).effects[0]
            )
            if self.choice_players == "all":
                choice["players"] = "all"
            return (choice,)
        card: Any = {
            FixedOwnerZoneMoveReference.TARGET: "$target.0",
            FixedOwnerZoneMoveReference.SOURCE: "$source.zone_object",
            FixedOwnerZoneMoveReference.SOURCE_ATTACHMENT: (
                self.attachment_reference.to_dict()
                if self.attachment_reference is not None
                else None
            ),
        }[self.reference]
        if self.shuffle:
            return ({"op": "shuffle_into_library", "card": card},)
        effect: dict[str, Any] = {
            "op": "move",
            "card": card,
            "destination": self.destination,
        }
        if self.library_position is not None:
            effect["position"] = self.library_position
        if self.graveyard_library_target:
            effect[GRAVEYARD_LIBRARY_TARGET_FIELD] = 1
        return (effect,)

    @property
    def mechanics(self) -> tuple[str, ...]:
        return (
            FIXED_OWNER_ZONE_MOVE_MECHANIC,
            "fixed-public-zone-move",
            *(("return-to-owner-hand",) if self.destination == "hand" else ()),
            *(
                ("cr-115-targets",)
                if self.reference is FixedOwnerZoneMoveReference.TARGET
                else ()
            ),
        )


_BATTLEFIELD_TARGET_TYPES = {
    "artifact": ("artifact",),
    "artifact or creature": ("artifact", "creature"),
    "artifact or enchantment": ("artifact", "enchantment"),
    "artifact, creature, or enchantment": (
        "artifact",
        "creature",
        "enchantment",
    ),
    "creature": ("creature",),
    "creature or land": ("creature", "land"),
    "enchantment": ("enchantment",),
    "land": ("land",),
    "permanent": (),
}
_ORDINAL_POSITIONS = {"second": 2, "third": 3, "fourth": 4}


def _battlefield_owner_zone_target_schema(
    subject: str,
) -> Mapping[str, Any] | None:
    normalized = " ".join(subject.casefold().split())
    schema: dict[str, Any] = {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "count": 1,
    }
    if normalized in _BATTLEFIELD_TARGET_TYPES:
        types = _BATTLEFIELD_TARGET_TYPES[normalized]
        if types:
            schema["types_any"] = list(types)
        return schema
    if normalized == "creature or vehicle":
        schema["characteristic_forms_any"] = [
            {
                "types_all": ["creature"],
                "subtypes_any": [],
                "supertypes_any": [],
            },
            {
                "types_all": [],
                "subtypes_any": ["vehicle"],
                "supertypes_any": [],
            },
        ]
        return schema
    if normalized == "nonland historic permanent":
        from ..target_forms import HISTORIC_TARGET_FORMS

        schema["types_none"] = ["land"]
        schema["characteristic_forms_any"] = [form.to_dict() for form in HISTORIC_TARGET_FORMS]
        return schema
    direct = direct_permanent_target_spec("target " + subject)
    return direct.to_target_schema() if direct is not None else None


def _targeted_owner_library_move(
    text: str,
) -> FixedOwnerZoneMoveTemplate | None:
    if re.fullmatch(r"Put target permanent you own on the bottom of your library\.",
                    " ".join(text.strip().split()), re.IGNORECASE):
        return FixedOwnerZoneMoveTemplate(
            reference=FixedOwnerZoneMoveReference.TARGET,
            destination="library",
            subject_id="battlefield-permanent-owned-by-controller",
            target_schema=owned_permanent_library_bottom_target_schema(),
            library_position="bottom",
        )
    match = re.fullmatch(
        r"Put target (?P<subject>.+?) "
        r"(?:(?P<edge>on top of|on the bottom of) its owner['’]s library|"
        r"into its owner['’]s library "
        r"(?P<ordinal>second|third|fourth) from the top)\.?",
        text.strip(),
        re.IGNORECASE,
    )
    if match is None:
        return None
    subject = match.group("subject")
    schema = _battlefield_owner_zone_target_schema(subject)
    if schema is None:
        return None
    edge = (match.group("edge") or "").casefold()
    position: str | int = (
        "top"
        if edge == "on top of"
        else "bottom"
        if edge == "on the bottom of"
        else _ORDINAL_POSITIONS[match.group("ordinal").casefold()]
    )
    return FixedOwnerZoneMoveTemplate(
        reference=FixedOwnerZoneMoveReference.TARGET,
        destination="library",
        subject_id="battlefield-" + "-".join(subject.casefold().split()),
        target_schema=schema,
        library_position=position,
    )


def _targeted_own_graveyard_library_move(text: str) -> FixedOwnerZoneMoveTemplate | None:
    match = re.fullmatch(
        r"Put target (?P<subject>.+?) from your graveyard "
        r"(?P<edge>on top of|on the bottom of) (?:your|its owner['’]s) library\.?",
        " ".join(text.strip().split()), re.IGNORECASE,
    )
    if match is None:
        return None
    subject = match["subject"].casefold()
    kind = next((kind for kind in GraveyardCardTargetKind if kind.value == subject), None)
    spec = OwnGraveyardCardTargetSpec(kind) if kind is not None else (
        _own_graveyard_characteristic_target(subject.removesuffix(" card")) if subject.endswith(" card") else None)
    if spec is None:
        return None
    return FixedOwnerZoneMoveTemplate(reference=FixedOwnerZoneMoveReference.TARGET, destination="library",
        subject_id="own-graveyard-" + subject.replace(" ", "-"), target_schema=spec.to_target_schema(),
        library_position="top" if match["edge"].casefold() == "on top of" else "bottom")


def _targeted_bounded_graveyard_library_move(text: str) -> FixedOwnerZoneMoveTemplate | None:
    match = re.fullmatch(
        r"Put (?:(?P<optional>up to one )(?P<other>other )?|(?P<another>another )?)target (?P<subject>.+?) "
        r"from (?P<origin>your|a|an opponent['’]s) graveyard (?P<edge>on top of|on the bottom of) "
        r"(?P<library>your|its owner['’]s|their) library\.?",
        " ".join(text.strip().replace("’", "'").split()), re.IGNORECASE,
    )
    if match is None:
        return None
    origin, library, subject = (match[name].casefold() for name in ("origin", "library", "subject"))
    optional = match["optional"] is not None
    other = bool(match["other"] or match["another"])
    if not optional and not other and (origin == "your" or (
            origin == "a" and subject == "card" and match["edge"].casefold() == "on the bottom of")):
        return None
    if origin == "your" and library in {"your", "its owner's"}:
        kind = next((kind for kind in GraveyardCardTargetKind if kind.value == subject), None)
        spec = OwnGraveyardCardTargetSpec(kind) if kind is not None else (
            _own_graveyard_characteristic_target(subject.removesuffix(" card")) if subject.endswith(" card") else None)
    elif (origin, library) in {("a", "its owner's"), ("an opponent's", "their"), ("an opponent's", "its owner's")}:
        kind = next((kind for kind in PublicGraveyardCardTargetKind if kind.value == subject), None)
        spec = PublicGraveyardCardTargetSpec(kind, "opponent" if origin == "an opponent's" else "any") if kind else None
    else:
        return None
    if spec is None:
        return None
    schema = spec.to_target_schema()
    if optional:
        schema.pop("count")
        schema["up_to"] = 1
    if other:
        schema["source_exclusion"] = True
    return FixedOwnerZoneMoveTemplate(reference=FixedOwnerZoneMoveReference.TARGET, destination="library",
        subject_id="graveyard-card-" + subject.replace(" ", "-"), target_schema=schema,
        library_position="top" if match["edge"].casefold() == "on top of" else "bottom",
        graveyard_library_target=True)


def _targeted_public_card_owner_move(
    text: str,
    *,
    source_is_permanent: bool | None = None,
) -> FixedOwnerZoneMoveTemplate | None:
    normalized = " ".join(text.strip().split())
    if (source_is_permanent is False
            and normalized.casefold() == "return target exiled card with flashback you own to your hand."):
        from ..rules.public_zone_move_capability_shapes import owned_exiled_flashback_target

        return FixedOwnerZoneMoveTemplate(
            reference=FixedOwnerZoneMoveReference.TARGET,
            destination="hand",
            subject_id="owned-face-up-exiled-flashback-card",
            target_schema=owned_exiled_flashback_target(),
        )
    owned = _targeted_own_graveyard_library_move(normalized)
    if owned is not None:return owned
    graveyard = re.fullmatch(
        r"Put target (?P<subject>card|artifact, instant, or sorcery card) "
        r"from a graveyard on the bottom of its owner['’]s library\.?",
        normalized,
        re.IGNORECASE,
    )
    if graveyard is not None:
        subject = graveyard.group("subject").casefold()
        schema: dict[str, Any] = {
            "zones": ["graveyard"],
            "categories": ["card"],
            "count": 1,
        }
        if subject != "card":
            schema["types_any"] = ["artifact", "instant", "sorcery"]
        return FixedOwnerZoneMoveTemplate(
            reference=FixedOwnerZoneMoveReference.TARGET,
            destination="library",
            subject_id="graveyard-" + subject.replace(" ", "-"),
            target_schema=schema,
            library_position="bottom",
        )
    shuffle_exiled_card = re.fullmatch(
        r"Choose target face-up exiled card\. Its owner shuffles it into their library\.",
        normalized, re.IGNORECASE,
    ) is not None
    if shuffle_exiled_card or re.fullmatch(
        r"Put target face-up exiled card into its owner['’]s graveyard\.?",
        normalized,
        re.IGNORECASE,
    ):
        return FixedOwnerZoneMoveTemplate(
            reference=FixedOwnerZoneMoveReference.TARGET,
            destination="library" if shuffle_exiled_card else "graveyard",
            subject_id="face-up-exiled-card",
            shuffle=shuffle_exiled_card,
            target_schema={
                "zones": ["exile"],
                "categories": ["card"],
                "face_down": False,
                "count": 1,
            },
        )
    return None


def _source_or_attachment_owner_move(
    text: str,
    *,
    card_name: str,
    source_is_permanent: bool | None,
    source_attachment_relation: AttachmentReferenceKind | None,
) -> FixedOwnerZoneMoveTemplate | None:
    normalized = " ".join(text.strip().split())
    attachment = re.fullmatch(
        r"(?:(?P<verb>Return|Put|Shuffle) enchanted creature "
        r"(?:(?:to|on) (?:the )?top of its owner['’]s library|"
        r"to its owner['’]s hand|into its owner['’]s library "
        r"(?P<ordinal>third) from the top|into its owner['’]s library)|"
        r"Enchanted creature['’]s owner (?P<owner_verb>shuffles) it into their library)\.?",
        normalized,
        re.IGNORECASE,
    )
    if attachment is not None:
        if source_attachment_relation is not AttachmentReferenceKind.ENCHANTED:
            return None
        verb = (attachment.group("verb") or "shuffle").casefold()
        destination = "hand" if verb == "return" else "library"
        shuffle = verb == "shuffle"
        position: str | int | None = (
            None
            if shuffle or destination == "hand"
            else _ORDINAL_POSITIONS[attachment.group("ordinal").casefold()]
            if attachment.group("ordinal")
            else "top"
        )
        return FixedOwnerZoneMoveTemplate(
            reference=FixedOwnerZoneMoveReference.SOURCE_ATTACHMENT,
            destination=destination,
            subject_id=f"enchanted-creature-{verb}",
            library_position=position,
            shuffle=shuffle,
            attachment_reference=AttachmentReferenceSpec(
                AttachmentReferenceKind.ENCHANTED,
                "creature",
            ),
        )
    if source_is_permanent is not True:
        return None
    references = SourceReferenceSpec(card_name)
    source = re.fullmatch(
        rf"(?P<verb>Return|Put) (?P<subject>this (?:Aura|creature|Equipment)|"
        rf"{references.regex_pattern}) (?:(?:to its owner['’]s hand)|"
        r"(?:on top of its owner['’]s library))\.?",
        normalized,
        re.IGNORECASE,
    )
    if source is None:
        return None
    subject = source.group("subject")
    if subject.casefold().startswith("this "):
        if source_self_permanent_type(subject) is None:
            return None
    elif not references.matches(subject):
        return None
    destination = "hand" if "hand" in normalized.casefold() else "library"
    return FixedOwnerZoneMoveTemplate(
        reference=FixedOwnerZoneMoveReference.SOURCE,
        destination=destination,
        subject_id="source-" + "-".join(subject.casefold().split()),
        library_position="top" if destination == "library" else None,
    )


def _public_choice_owner_hand_move(
    text: str,
) -> FixedOwnerZoneMoveTemplate | None:
    normalized = " ".join(text.strip().split())
    controller = re.fullmatch(
        r"Return a tapped land you control to its owner['’]s hand\.?",
        normalized,
        re.IGNORECASE,
    )
    each_player = re.fullmatch(
        r"Each player returns a creature they control to its owner['’]s hand\.?",
        normalized,
        re.IGNORECASE,
    )
    if controller is None and each_player is None:
        return None
    all_players = each_player is not None
    return FixedOwnerZoneMoveTemplate(
        reference=FixedOwnerZoneMoveReference.PUBLIC_CHOICE,
        destination="hand",
        subject_id=(
            "each-player-creature" if all_players else "controller-tapped-land"
        ),
        choice_query=ObjectQuerySpec(
            zones=("battlefield",),
            types_all=(("creature",) if all_players else ("land",)),
            tapped=(None if all_players else True),
            controller="$actor",
            known_to_actor=True,
        ),
        choice_players="all" if all_players else "controller",
    )


def _targeted_owner_hand_move(
    text: str,
    *,
    source_is_permanent: bool | None,
) -> FixedOwnerZoneMoveTemplate | None:
    if source_is_permanent is False and re.fullmatch(
        r"Return target spell or creature to its owner['’]s hand\.", text.strip(), re.I,
    ):
        return FixedOwnerZoneMoveTemplate(reference=FixedOwnerZoneMoveReference.TARGET,
            destination="hand", subject_id=SPELL_OR_CREATURE, target_schema=spell_or_creature_schema())
    if source_is_permanent is False and re.fullmatch(
        r"Return target spell to its owner['’]s hand\.?", text.strip(), re.I,
    ):
        return FixedOwnerZoneMoveTemplate(reference=FixedOwnerZoneMoveReference.TARGET,
            destination="hand", subject_id=SPELL_SUBJECT, target_schema=spell_return_target_schema())
    if source_is_permanent is True and re.fullmatch(
        r"Return target spell or permanent to its owner['’]s hand\.?", text.strip(), re.I,
    ):
        return FixedOwnerZoneMoveTemplate(reference=FixedOwnerZoneMoveReference.TARGET,
            destination="hand", subject_id=ENTRY_SUBJECT, target_schema=entry_target_schema())
    if source_is_permanent is False and re.fullmatch(
        r"Return target spell or nonland permanent an opponent controls to its owner['’]s hand\.?",
        text.strip(), re.IGNORECASE,
    ):
        return FixedOwnerZoneMoveTemplate(
            reference=FixedOwnerZoneMoveReference.TARGET, destination="hand",
            subject_id=OPPONENT_RETURN_SUBJECT, target_schema=opponent_return_target_schema(),
        )
    if source_is_permanent is not False and re.fullmatch(
        r"Return target spell you don['’]t control to its owner['’]s hand\.?", text.strip(), re.I,
    ):
        return FixedOwnerZoneMoveTemplate(reference=FixedOwnerZoneMoveReference.TARGET,
            destination="hand", subject_id=OPPOSING_SPELL_SUBJECT, target_schema=spell_target_schema())
    match = re.fullmatch(
        r"Return target (?P<subject>creature or Vehicle) "
        r"to its owner['’]s hand\.?",
        text.strip(),
        re.IGNORECASE,
    )
    if match is None:
        return None
    schema = _battlefield_owner_zone_target_schema(match.group("subject"))
    assert schema is not None
    return FixedOwnerZoneMoveTemplate(
        reference=FixedOwnerZoneMoveReference.TARGET,
        destination="hand",
        subject_id="battlefield-creature-or-vehicle",
        target_schema=schema,
    )


_MIXED_ORDINAL_MOVE = re.compile(
    r"(?:Put|Place) target spell or nonland permanent "
    r"(?:into its owner['’]s library second from the top|second from the top of its owner['’]s library)\.?",
    re.IGNORECASE,
)


def _mixed_ordinal_library_move(text: str, *, source_is_permanent: bool | None) -> FixedOwnerZoneMoveTemplate | None:
    if source_is_permanent is not False or _MIXED_ORDINAL_MOVE.fullmatch(" ".join(text.split())) is None:
        return None
    return FixedOwnerZoneMoveTemplate(
        reference=FixedOwnerZoneMoveReference.TARGET, destination="library",
        subject_id=MIXED_ORDINAL_SUBJECT, target_schema=mixed_ordinal_target_schema(), library_position=2,
    )


def fixed_owner_zone_move_effect_template(
    text: str,
    *,
    card_name: str,
    source_is_permanent: bool | None,
    source_attachment_relation: AttachmentReferenceKind | None,
) -> FixedOwnerZoneMoveTemplate | None:
    shuffle_subject = None
    if source_is_permanent is True:
        shuffle_subject = "creature or planeswalker an opponent controls"
    elif source_is_permanent is False:
        shuffle_subject = "artifact or enchantment"
    if shuffle_subject and " ".join(text.casefold().split()) == (
        f"choose target {shuffle_subject}. its owner shuffles it into their library."
    ):
        schema = _battlefield_owner_zone_target_schema(shuffle_subject)
        if schema is None:
            return None
        return FixedOwnerZoneMoveTemplate(
            reference=FixedOwnerZoneMoveReference.TARGET, destination="library", shuffle=True,
            subject_id="battlefield-" + shuffle_subject.replace(" ", "-"), target_schema=schema,
        )
    return (
        _mixed_ordinal_library_move(text, source_is_permanent=source_is_permanent)
        or _targeted_owner_library_move(text)
        or _targeted_public_card_owner_move(text, source_is_permanent=source_is_permanent)
        or _targeted_bounded_graveyard_library_move(text)
        or _targeted_owner_hand_move(text, source_is_permanent=source_is_permanent)
        or _public_choice_owner_hand_move(text)
        or _source_or_attachment_owner_move(
            text,
            card_name=card_name,
            source_is_permanent=source_is_permanent,
            source_attachment_relation=source_attachment_relation,
        )
    )


__all__ = [
    "fixed_owner_zone_move_effect_template",
    "FixedOwnerZoneMoveReference",
    "FixedOwnerZoneMoveTemplate",
]
