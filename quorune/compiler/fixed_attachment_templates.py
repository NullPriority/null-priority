from __future__ import annotations

"""Closed source attachment effects."""

from dataclasses import dataclass, replace
from . import regex_working_set as re
from typing import Any, Mapping

from ..rules.attachment_actions import (
    CREATE_AND_ATTACH, TARGETED_EQUIPMENT_RECIPIENT, targeted_equipment_attachment_effect,
    validate_created_token_attachment,
)
from ..attachment_references import AttachmentReferenceKind
from ..event_counter_reference import EVENT_ENTRY_OBJECT
from ..rules.source_references import SourceReferenceSpec
from ..creature_subtypes import canonical_creature_subtype
from .direct_target import DirectPermanentTargetSpec, direct_permanent_target_spec
from .token_templates import fixed_token_creation_effect_template


_CREATE_AND_ATTACH_TEXT = re.compile(
    r"(?P<creation>Create .+?)(?:, then | and )attach this Equipment to it\.?",
    re.IGNORECASE,
)


def created_token_attachment_effect(token_text: str) -> dict[str, Any] | None:
    """Build the same closed token and source binding for printed and keyword effects."""
    token = fixed_token_creation_effect_template(token_text)
    if token is None:
        return None
    effect = {
        "op": CREATE_AND_ATTACH,
        "schema_version": 1,
        "controller": "$controller",
        "source": "$source.zone_object",
        "token": dict(token.effect),
        "token_mechanics": list(token.mechanics),
    }
    try:
        validate_created_token_attachment(effect)
    except ValueError:
        return None
    return effect


def controlled_equipment_creation():
    from .fixed_control_templates import fixed_control_effect_template

    control = fixed_control_effect_template("Gain control of target Equipment.")
    creation = created_token_attachment_effect("Create a 0/0 black Phyrexian Germ creature token.")
    if control is None or creation is None:
        return None
    _, effects, schema, mechanics = control.compiled()
    creation.update(schema_version=3, source="$target.0")
    return (
        "control-equipment-then-create-and-attach-v1", (*effects, creation), schema,
        (*mechanics, "cr-701-3-attach", *creation["token_mechanics"]),
    )


def created_token_attachment_effect_template(
    text: str,
    *,
    source_attachment_relation: AttachmentReferenceKind | None,
) -> tuple[str, tuple[Mapping[str, Any], ...], None, tuple[str, ...]] | None:
    """Lower one printed creation followed by attachment of its source Equipment."""
    if source_attachment_relation is not AttachmentReferenceKind.EQUIPPED:
        return None
    match = _CREATE_AND_ATTACH_TEXT.fullmatch(text.strip())
    if match is None:
        return None
    effect = created_token_attachment_effect(match["creation"])
    if effect is None:
        return None
    return (
        "create-token-then-attach-source-v1",
        (effect,),
        None,
        ("cr-701-3-attach", *effect["token_mechanics"]),
    )


@dataclass(frozen=True, slots=True)
class FixedSourceAttachmentTemplate:
    template_id: str
    attachment_kind: str
    controller_only: bool
    exclude_current_attachment: bool = False
    target_spec: DirectPermanentTargetSpec | None = None

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any],
        tuple[str, ...],
    ]:
        schema: dict[str, Any] = {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "creature": True,
            "count": 1,
        }
        if self.controller_only:
            schema["controller"] = "you"
        if self.exclude_current_attachment:
            schema["predicate"] = "not_source_attachment"
        if self.target_spec is not None:
            schema = self.target_spec.to_target_schema()
        return (
            self.template_id,
            (
                {
                    "op": "attach",
                    "attachment_kind": self.attachment_kind,
                    "source": "$source.zone_object",
                    "target": "$target.0",
                },
            ),
            schema,
            ("cr-701-3-attach",),
        )


def optional_equipment_set_schema(body: str):
    """Only for the self entry/attack event pair where 'it' denotes the source."""
    from ..rules.attachment_reassignment import AttachmentReassignment
    from ..target_cardinality import AnnouncedTargetCardinality

    if not AttachmentReassignment.optional_equipment_set_to_self(body):
        return None
    spec = direct_permanent_target_spec("target Equipment")
    if spec is None:
        return None
    schema = dict(spec.to_target_schema())
    schema.pop("count")
    schema["count_parameter"] = AnnouncedTargetCardinality(
        selection="up_to", parameter="any_number", schema_version=2).to_dict()
    return schema


def targeted_equipment_attachment_template(
    text: str, *, card_name: str, source_is_permanent: bool | None, entry_recipient: bool = False,
):
    match = re.fullmatch(
        r"Attach (?P<up_to>up to one )?(?P<attachment>target Equipment(?: you control| an opponent controls)?)"
        r" to (?P<recipient>.+)",
        " ".join(text.strip().removesuffix(".").split()), re.I,
    )
    if match is None:
        return None
    attachment = direct_permanent_target_spec(match["attachment"])
    if attachment is None:
        return None
    first = {"id": "target_0", **attachment.to_target_schema()}
    if match["up_to"]:
        first.pop("count")
        first["up_to"] = 1
    groups = [first]
    recipient = match["recipient"]
    if entry_recipient and recipient.casefold() in {"it", "that creature"}:
        target = EVENT_ENTRY_OBJECT
    elif source_is_permanent and (
        recipient.casefold() == "this creature" or SourceReferenceSpec(card_name).matches(recipient)
    ):
        target = "$source.zone_object"
    else:
        optional = re.fullmatch(r"up to one (target .+)", recipient, re.I)
        spec = direct_permanent_target_spec(optional[1] if optional else recipient)
        if spec is None:
            return None
        second = {"id": "target_1", **spec.to_target_schema()}
        if optional:
            second.pop("count")
            second["up_to"] = 1
        groups.append(second)
        target = TARGETED_EQUIPMENT_RECIPIENT
    effects = (targeted_equipment_attachment_effect(target),)
    schema = {"groups": groups}
    mechanics = ("cr-701-3-attach", "cr-115-targets")
    from ..rules.attachment_action_capability_shapes import targeted_equipment_attachment_node_capabilities

    if not targeted_equipment_attachment_node_capabilities(effects=effects, target_schema=schema, mechanic_ids=mechanics):
        return None
    return "fixed-targeted-equipment-attachment-v1", effects, schema, mechanics


def fixed_source_attachment_effect_template(
    text: str,
    *,
    source_attachment_relation: AttachmentReferenceKind | None,
) -> FixedSourceAttachmentTemplate | None:
    """Lower one source Equipment or Aura attachment instruction."""

    normalized = " ".join(text.strip().split())
    if (
        source_attachment_relation is AttachmentReferenceKind.EQUIPPED
        and re.fullmatch(
            r"Attach (?:it|this Equipment) to target creature you control\.?",
            normalized,
            re.IGNORECASE,
        )
    ):
        return FixedSourceAttachmentTemplate(
            template_id="fixed-source-equipment-attach-trigger-v1",
            attachment_kind="equipment",
            controller_only=True,
        )
    if (
        source_attachment_relation is AttachmentReferenceKind.EQUIPPED
        and re.fullmatch(r"Attach this Equipment to target creature an opponent controls\.?", normalized, re.I)
    ):
        return FixedSourceAttachmentTemplate(
            template_id="fixed-source-equipment-opponent-attach-v1",
            attachment_kind="equipment",
            controller_only=False,
            target_spec=DirectPermanentTargetSpec(types_any=("creature",), controller_relation="opponent"),
        )
    restricted = re.fullmatch(
        r"Attach it to (?P<target>target .+ you control)\.?", normalized, re.I
    )
    if source_attachment_relation is AttachmentReferenceKind.EQUIPPED and restricted is not None:
        spec = direct_permanent_target_spec(restricted["target"])
        if spec is not None and not (spec.types_any or spec.types_all) and spec.subtypes_any:
            if all(canonical_creature_subtype(subtype) is not None for subtype in spec.subtypes_any):
                spec = replace(spec, types_all=("creature",))
        from ..rules.attachment_action_capability_shapes import is_restricted_source_equipment_recipient

        if spec is not None and is_restricted_source_equipment_recipient(spec):
            return FixedSourceAttachmentTemplate(
                template_id="fixed-source-equipment-restricted-attach-trigger-v1",
                attachment_kind="equipment",
                controller_only=True,
                target_spec=spec,
            )
    aura = re.fullmatch(
        r"Attach this Aura to target creature"
        r"(?P<controlled> you control)?"
        r"(?P<other> other than enchanted creature)?\.?",
        normalized,
        re.IGNORECASE,
    )
    if (
        aura is not None
        and source_attachment_relation is AttachmentReferenceKind.ENCHANTED
    ):
        return FixedSourceAttachmentTemplate(
            template_id="fixed-source-aura-attach-v1",
            attachment_kind="aura",
            controller_only=aura.group("controlled") is not None,
            exclude_current_attachment=aura.group("other") is not None,
        )
    return None


__all__ = [
    "FixedSourceAttachmentTemplate",
    "created_token_attachment_effect",
    "created_token_attachment_effect_template",
    "fixed_source_attachment_effect_template",
]
