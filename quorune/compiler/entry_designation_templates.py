from __future__ import annotations

"""Source-spanned entry designations and fixed chosen-value characteristics."""

from . import regex_working_set as re
from collections import Counter
from dataclasses import replace
from typing import Mapping, Sequence

from ..characteristic_fragments import CHOSEN_COLOR_DEFINITION_TEMPLATE
from ..entry_designations import (
    LINKED_COLOR_PROTECTION_CAPABILITIES, LINKED_COLOR_PROTECTION_TEMPLATE,
    CHOSEN_CHARACTERISTICS_CAPABILITY,
    CHOSEN_COLOR_TARGET_PREDICATE, CHOSEN_CREATURE_TYPE_TARGET_PREDICATE,
    CHOSEN_CHARACTERISTICS_HANDLER_ID,
    COUNTED_CREATURE_TYPE_ENTRY_HANDLER_ID,
    COUNTED_ENTRY_OPPONENT_DEPENDENCIES,
    COUNTED_ENTRY_OPPONENT_HANDLER_ID,
    COUNTED_ENTRY_OPPONENT_TEMPLATE,
    COUNTED_ENTRY_COUNTER_NAME,
    ENTRY_DESIGNATION_CAPABILITY,
    ENTRY_DESIGNATION_HANDLER_ID,
    ENTRY_DESIGNATION_HANDLER_IDS,
    ENTRY_CARD_NAME_HANDLER_ID, ENTRY_CARD_NAME_TEMPLATE,
    ENTRY_OPPONENT_HANDLER_ID, ENTRY_PLAYER_HANDLER_ID,
    LINKED_ENTRY_OPPONENT_TEMPLATE, LINKED_ENTRY_PLAYER_TEMPLATE, LINKED_PLAYER_DAMAGE_TEMPLATE,
    LINKED_PLAYER_RECEIVED_DAMAGE_PROGRAM_TEMPLATE,
    LINKED_PLAYER_PROTECTION_TEMPLATE,
    LINKED_PLAYER_PROTECTION_CAPABILITIES,
    LINKED_PLAYER_CAST_MILL_PROGRAM_TEMPLATE,
    LINKED_PLAYER_GRAVEYARD_DEFINITION_TEMPLATE,
    LINKED_OPPONENT_MAXIMUM_TEMPLATE,
    LINKED_OPPONENT_HAND_MODIFIER_TEMPLATE,
    LINKED_OPPONENT_DEFINITION_TEMPLATE,
    LINKED_OPPONENT_UPKEEP_TEMPLATE,
    LIMITED_CREATURE_TYPE_ENTRY_CAPABILITY,
    LIMITED_CREATURE_TYPE_ENTRY_HANDLER_ID,
    SELF_CHOSEN_SUBTYPE_CONTINUOUS_HANDLER_ID,
    SELF_CHOSEN_SUBTYPE_ENTRY_HANDLER_ID,
)
from ..rules.source_references import SourceReferenceSpec
from .continuous_templates import (
    fixed_query_characteristic_grant_handler,
    fixed_query_keyword_grant_handler,
    fixed_power_toughness_anthem_handler,
)
from .chosen_basic_land_entry import basic_land_entry_choice_handler, scope_basic_land_entry_pair
from .descriptor_template_common import descriptor_envelope
from .ir_model import OracleFaceIR, append_residual


def _colliding_designations(kinds):
    """A shared annotation is one slot even when prompts have different labels."""
    from ..entry_designations import EntryDesignationKind

    writers = tuple(EntryDesignationKind(kind) for kind in kinds)
    counts = Counter(kind.annotation for kind in writers)
    return {kind.value for kind in writers if counts[kind.annotation] > 1}


def scope_entry_designation_faces(
    faces: Sequence[OracleFaceIR],
) -> tuple[OracleFaceIR, ...]:
    """Reject linked choices outside the plain retained-designation owner."""
    result = []
    for original in faces:
        face = _scope_entry_player_pair(_scope_entry_opponent_pair(_compose_self_chosen_subtype_entry(original)))
        face = _scope_restricted_name_writer(face)
        from .chosen_basic_land_type_aura_templates import scope_chosen_basic_land_type_aura_pair

        face = scope_chosen_basic_land_type_aura_pair(
            scope_basic_land_entry_pair(_scope_resolving_land_name(_scope_entry_card_name(face)))
        )
        from .entry_pay_life_counters import linked_life_face_nodes
        face = linked_life_face_nodes(face)
        face = _scope_chosen_entry_token_copy(_scope_entry_number_cast_pair(face))
        face = _scope_chosen_type_timing(_scope_anchor_choices(face))
        duplicates = _colliding_designations(
            descriptor["designation"]
            for node in face.nodes
            for descriptor in node.handlers
            if descriptor.get("handler_id") in ENTRY_DESIGNATION_HANDLER_IDS
        )
        type_addition_suffix = " is the chosen type in addition to its other types."
        type_addition_candidates = [
            node.text for node in face.nodes
            if "\u017f" in node.text[-51:] or "\u212a" in node.text[-51:]
            or node.text.lower().endswith(type_addition_suffix)
        ]
        if type_addition_candidates:
            source = (
                rf"(?:{SourceReferenceSpec(face.face_name).regex_pattern}|"
                r"this (?:artifact|card|creature|enchantment|land|permanent))"
            )
            linked_type_addition = any(
                re.fullmatch(
                    rf"{source} is the chosen type in addition to its other types\.",
                    text,
                    re.IGNORECASE,
                )
                for text in type_addition_candidates
            )
        else:
            linked_type_addition = False
        owns_self_type = any(descriptor.get("handler_id") == SELF_CHOSEN_SUBTYPE_ENTRY_HANDLER_ID
                             for node in face.nodes for descriptor in node.handlers)
        blocked = duplicates | (
            {"creature_type"} if linked_type_addition and not owns_self_type else set()
        )
        if not blocked:
            result.append(face)
            continue
        residuals = list(face.residuals)
        nodes = []
        for node in face.nodes:
            if any(
                descriptor.get("handler_id") in ENTRY_DESIGNATION_HANDLER_IDS
                and descriptor.get("designation") in blocked
                for descriptor in node.handlers
            ):
                residual_id = append_residual(
                    residuals,
                    kind="entry_designation",
                    text=node.text,
                    span=node.span,
                    reason=(
                        "A linked source-type addition requires its own choice "
                        "and characteristic owner"
                        if linked_type_addition and "creature_type" not in duplicates
                        else "Multiple intrinsic choices sharing a slot require independent "
                        "linked designation identities"
                    ),
                    blockers=("linked entry designation ownership",),
                )
                node = replace(
                    node,
                    exact=False,
                    lowerable=False,
                    event="unresolved",
                    handlers=(),
                    residual_ids=(*node.residual_ids, residual_id),
                )
            nodes.append(node)
        result.append(replace(face, nodes=tuple(nodes), residuals=tuple(residuals)))
    return tuple(_scope_linked_entry_targets(
        _scope_entry_color_characteristic(face), "creature_type", CHOSEN_CREATURE_TYPE_TARGET_PREDICATE,
    ) for face in result)


def _scope_entry_color_characteristic(face: OracleFaceIR) -> OracleFaceIR:
    from ..triggered_mana_model import SOURCE_CHOSEN_TRIGGERED_MANA_TEMPLATE

    characteristics = [node for node in face.nodes if node.template_id in {
        CHOSEN_COLOR_DEFINITION_TEMPLATE, LINKED_COLOR_PROTECTION_TEMPLATE, SOURCE_CHOSEN_TRIGGERED_MANA_TEMPLATE,
    }]
    # Validate all readers together so a failed target cannot strand an
    # executable characteristic after the shared writer has been stripped.
    return _scope_linked_entry_targets(
        face, "color", CHOSEN_COLOR_TARGET_PREDICATE, characteristics=characteristics,
    )


def _scope_entry_number_cast_pair(face: OracleFaceIR) -> OracleFaceIR:
    from ..entry_designations import ENTRY_NUMBER_TEMPLATE
    from ..rules.spell_cast_events import ENTRY_NUMBER_CAST_TEMPLATE

    choices = [node for node in face.nodes if node.template_id == ENTRY_NUMBER_TEMPLATE]
    consumers = [node for node in face.nodes if node.template_id == ENTRY_NUMBER_CAST_TEMPLATE]
    if not consumers:
        return face
    return _scope_linked_entry_pair(
        face, choices, consumers,
        reason="The chosen-number trigger requires one exact same-face entry choice",
        blocker="linked entry number ownership",
    )


def _scope_entry_opponent_pair(face: OracleFaceIR) -> OracleFaceIR:
    choices = [node for node in face.nodes if node.template_id == LINKED_ENTRY_OPPONENT_TEMPLATE]
    consumers = [node for node in face.nodes if node.template_id in {
        LINKED_OPPONENT_UPKEEP_TEMPLATE, LINKED_OPPONENT_MAXIMUM_TEMPLATE,
        LINKED_OPPONENT_HAND_MODIFIER_TEMPLATE, LINKED_OPPONENT_DEFINITION_TEMPLATE,
    }]
    return _scope_linked_entry_pair(
        face, choices, consumers,
        reason="Linked opponent hand rules require one exact entry choice and its protected same-face consumer",
        blocker="linked entry opponent ownership",
    )


def _scope_entry_player_pair(face: OracleFaceIR) -> OracleFaceIR:
    from ..entry_designations import ENTRY_PAIR_HANDLER_ID
    from ..rules.paired_damage_loss import TEMPLATE as paired_loss
    choices = [node for node in face.nodes if node.template_id == LINKED_ENTRY_PLAYER_TEMPLATE]
    consumer_sets = {
        frozenset((LINKED_PLAYER_DAMAGE_TEMPLATE,)),
        frozenset((LINKED_PLAYER_RECEIVED_DAMAGE_PROGRAM_TEMPLATE,)),
        frozenset((LINKED_PLAYER_PROTECTION_TEMPLATE,)),
        frozenset((LINKED_PLAYER_GRAVEYARD_DEFINITION_TEMPLATE, LINKED_PLAYER_CAST_MILL_PROGRAM_TEMPLATE)),
    }
    known_consumers = frozenset().union(*consumer_sets, (paired_loss,))
    consumers = [node for node in face.nodes if node.template_id in known_consumers]
    templates = frozenset(node.template_id for node in consumers)
    pair = any(h.get("handler_id") == ENTRY_PAIR_HANDLER_ID for node in choices for h in node.handlers)
    complete = len(templates) == len(consumers) and (templates == {paired_loss} if pair else templates in consumer_sets)
    return _scope_linked_entry_pair(
        face, choices, consumers, complete=complete,
        reason="Linked player rules require the exact any-player entry choice and all same-face consumers",
        blocker="linked entry player ownership",
    )


def _scope_anchor_choices(face):
    """A faction writer and both exact branches must survive lowering together."""
    from ..entry_designations import EntryDesignationKind

    writers = [
        (node, EntryDesignationKind(handler["designation"]))
        for node in face.nodes for handler in node.handlers
        if handler.get("handler_id") == ENTRY_DESIGNATION_HANDLER_ID
        and handler.get("designation", "").endswith("faction")
    ]
    # Retain typed readers in the check even if dependency gating stripped
    # the writer or a reader's printed label no longer matches its template.
    labels = [word.casefold() for _, kind in writers for word in kind.values]
    # Shared labels read different annotations in these printed families.
    dedicated = {
        "entry-faction-jeskai-combat-draw-v1": EntryDesignationKind.JESKAI_TEMUR_FACTION,
        "entry-faction-temur-v1": EntryDesignationKind.JESKAI_TEMUR_FACTION,
        "faction-temur-cast-target-mill-v1": EntryDesignationKind.TEMUR_SULTAI_FACTION,
        "faction-sultai-graveyard-land-v1": EntryDesignationKind.TEMUR_SULTAI_FACTION,
        "mardu-attack-trigger-multiplier-v1": EntryDesignationKind.MARDU_JESKAI_FACTION,
    }
    branches = []
    seen = []
    valid = True
    for node in face.nodes:
        template = node.template_id or ""
        typed = template in dedicated or template.startswith(("entry-faction-", "faction-"))
        match = re.match(r"^\s*(?:\u2022\s*)?(\w+)\s+\u2014\s+", node.text)
        label = match[1].casefold() if match else None
        if not typed and label not in labels:
            continue
        branches.append(node)
        seen.append(label)
        if template in dedicated:
            if (len(writers) != 1 or writers[0][1] != dedicated[template]
                    or label not in labels or label != template.removeprefix("entry-faction-").removeprefix("faction-").split("-")[0]):
                valid = False
        elif typed and (label not in labels or template != f"entry-faction-{label}-v1"
                        or len(writers) != 1 or writers[0][1] in {
                            EntryDesignationKind.JESKAI_TEMUR_FACTION, EntryDesignationKind.TEMUR_SULTAI_FACTION,
                        }):
            valid = False
    if not writers and not branches:
        return face
    return _scope_linked_entry_pair(
        face, [node for node, _ in writers], branches,
        complete=(len(writers) == 1 and valid and Counter(seen) == Counter(labels)),
        reason="An anchor choice requires both exact branches of its printed pair",
        blocker="linked faction entry ownership",
    )


_NAME_RESTRICTIONS = {
    "static-cast-chosen-name-prohibition-v1": True,
    "chosen-name-all-activation-prohibition-v1": True,
    "chosen-name-nonmana-activation-prohibition-v1": False,
}


def _scope_restricted_name_writer(face):
    # Scalar completion writes chosen_name. Do not let a second prompt
    # overwrite it or accidentally feed another printed pair on this face.
    from ..rules.resolved_land_name import RESTRICTED_TEMPLATE
    from ..rules.effect_shape_walkers import nested_effects

    writers = [node for node in face.nodes if node.template_id == RESTRICTED_TEMPLATE]
    if not writers:
        return face
    others = [
        node for node in face.nodes if node.template_id != RESTRICTED_TEMPLATE and (
            node.template_id == ENTRY_CARD_NAME_TEMPLATE
            or any(effect["op"] == "choose_card_name" for effect in nested_effects(node.effects))
            or node.template_id in _NAME_RESTRICTIONS
        )
    ]
    return _scope_linked_entry_pair(
        face, writers, others, complete=not others and len(writers[0].effects) == 1,
        reason="A restricted resolving name requires its own unambiguous writer",
        blocker="restricted name writer collision",
    )


def _scope_entry_card_name(face: OracleFaceIR) -> OracleFaceIR:
    from ..rules.resolved_land_name import TEMPLATE as land_choice

    choices = [node for node in face.nodes if node.template_id == ENTRY_CARD_NAME_TEMPLATE]
    if not choices:
        return face
    scopes = _NAME_RESTRICTIONS
    consumers = [node for node in face.nodes if node.template_id in scopes]
    complete = (
        len(choices) == len(consumers) == 1
        and len(choices[0].handlers) == 1
        # The same named-source prohibition cannot bind two distinct prompts.
        and not any(node.template_id == land_choice for node in face.nodes)
        and choices[0].handlers[0].get("handler_id") == ENTRY_CARD_NAME_HANDLER_ID
        and choices[0].handlers[0].get("nonland") is scopes[consumers[0].template_id]
    )
    return _scope_linked_entry_pair(
        face, choices, consumers, complete=complete,
        reason="The entry card name requires its exact same-face restriction",
        blocker="linked entry card name ownership",
    )


def _scope_resolving_land_name(face: OracleFaceIR) -> OracleFaceIR:
    from ..rules.resolved_land_name import GRANT_TEMPLATE, MECHANIC, TEMPLATE, matches_choice

    choices = [node for node in face.nodes if node.template_id == TEMPLATE]
    grants = [node for node in face.nodes if node.template_id == GRANT_TEMPLATE]
    if not choices and not grants:
        return face
    restrictions = [
        node for node in face.nodes if node.template_id == "chosen-name-nonmana-activation-prohibition-v1"
    ]
    complete = (
        len(choices) == len(grants) == len(restrictions) == 1
        and len(choices[0].effects) == 1
        and matches_choice(choices[0].effects[0])
        and not any(node.template_id == ENTRY_CARD_NAME_TEMPLATE for node in face.nodes)
    )
    scoped = _scope_linked_entry_pair(
        face, choices, grants + restrictions, complete=complete,
        reason="The resolving land name requires its exact same-face mana grant and nonmana prohibition",
        blocker="resolving land name ownership",
    )
    if not complete:
        return scoped
    return replace(scoped, nodes=tuple(
        replace(node, runtime_coverage=(*node.runtime_coverage, MECHANIC))
        if node in restrictions and node.exact else node for node in scoped.nodes
    ))


def _scope_chosen_type_timing(face):
    from ..rules.temporary_cast_timing import chosen_type_timing_instruction
    from .activated_costs import plain_tap_activation_price_is_closed

    instruction = chosen_type_timing_instruction()
    consumers = [node for node in face.nodes if instruction in node.effects]
    if not consumers:
        return face
    choices = [node for node in face.nodes for descriptor in node.handlers
               if descriptor.get("handler_id") == ENTRY_DESIGNATION_HANDLER_ID
               and descriptor.get("designation") == "creature_type"]
    return _scope_linked_entry_pair(
        face, choices, consumers,
        complete=(len(consumers) == 1 and consumers[0].kind == "activated_ability"
                  and consumers[0].active_zone == "battlefield" and consumers[0].event == "activate"
                  and len(consumers[0].effects) == 1 and consumers[0].target_schema is None
                  and plain_tap_activation_price_is_closed(consumers[0].cost)),
        reason="Next chosen-type spell timing requires a linked creature-type choice and a battlefield activation",
        blocker="linked entry creature type ownership",
    )


def _scope_chosen_entry_token_copy(face):
    from ..token_copy_recipes import uses_chosen_entry_token_copy

    consumers = [
        node for node in face.nodes if any(uses_chosen_entry_token_copy(effect) for effect in node.effects)
    ]
    if not consumers:
        return face
    choices = [
        node for node in face.nodes
        if any(descriptor.get("handler_id") == ENTRY_DESIGNATION_HANDLER_ID
               and descriptor.get("designation") == "creature_type" for descriptor in node.handlers)
    ]
    return _scope_linked_entry_pair(
        face, choices, consumers,
        reason="Chosen-type token copying requires its exact same-face creature-type entry choice",
        blocker="linked entry creature type ownership",
    )


def _scope_linked_entry_pair(face, choices, consumers, *, complete=None, reason, blocker, residual_kind="entry_designation"):
    linked = choices + consumers
    if complete is None:
        complete = len(consumers) == 1
    if not linked or len(choices) == 1 and complete and all(node.exact and node.lowerable for node in linked):
        return face
    residuals = list(face.residuals)
    nodes = []
    for node in face.nodes:
        if node not in linked:
            nodes.append(node)
            continue
        residual = append_residual(
            residuals, kind=residual_kind, text=node.text, span=node.span,
            reason=reason,
            blockers=(blocker,),
        )
        nodes.append(replace(node, exact=False, lowerable=False, event="unresolved",
                             handlers=(), effects=(), target_schema=None, capability_dependencies=(), capability_closure=(),
                             capability_profile=None, capability_fingerprint=None,
                             residual_ids=(*node.residual_ids, residual)))
    return replace(face, nodes=tuple(nodes), residuals=tuple(residuals))


def _compose_self_chosen_subtype_entry(face: OracleFaceIR) -> OracleFaceIR:
    """Link one plain entry choice to its exact same-face self type addition."""
    if any(residual.material for residual in face.residuals):
        return face
    declarations = [
        node for node in face.nodes for descriptor in node.handlers
        if descriptor.get("handler_id") in ENTRY_DESIGNATION_HANDLER_IDS
        and descriptor.get("designation") == "creature_type"
    ]
    additions = [
        node for node in face.nodes for descriptor in node.handlers
        if descriptor.get("handler_id") == SELF_CHOSEN_SUBTYPE_CONTINUOUS_HANDLER_ID and node.exact
    ]
    if not additions:
        return face
    if len(declarations) != 1 or len(additions) != 1:
        return _unlinked_self_chosen_subtypes(face, additions)
    choice, = declarations
    addition, = additions
    if (not choice.exact or len(choice.handlers) != 1
            or choice.handlers[0].get("handler_id") != ENTRY_DESIGNATION_HANDLER_ID):
        return _unlinked_self_chosen_subtypes(face, additions)
    descriptor = {**dict(choice.handlers[0]), "handler_id": SELF_CHOSEN_SUBTYPE_ENTRY_HANDLER_ID,
                  "schema_version": 5, "requires_complete_card_program": True}
    combined = replace(
        choice, template_id="intrinsic-entry-self-chosen-subtype-v5", handlers=(descriptor,),
        capability_dependencies=addition.capability_dependencies,
        capability_closure=addition.capability_closure, capability_profile=addition.capability_profile,
        capability_fingerprint=addition.capability_fingerprint,
    )
    return replace(face, nodes=tuple(combined if node is choice else node for node in face.nodes))


def _unlinked_self_chosen_subtypes(face: OracleFaceIR, additions) -> OracleFaceIR:
    residuals = list(face.residuals)
    nodes = []
    for node in face.nodes:
        if node not in additions:
            nodes.append(node)
            continue
        residual = append_residual(
            residuals, kind="entry_designation", text=node.text, span=node.span,
            reason="Self chosen subtype requires its own single represented entry designation",
            blockers=("linked entry designation ownership",),
        )
        nodes.append(replace(node, exact=False, lowerable=False, event="unresolved",
                             handlers=(), residual_ids=(*node.residual_ids, residual)))
    return replace(face, nodes=tuple(nodes), residuals=tuple(residuals))


def _scope_linked_entry_targets(face: OracleFaceIR, designation, predicate, *, characteristics=()) -> OracleFaceIR:
    """Require an exact plain choice of the described kind on the same face."""
    linked = [node for node in face.nodes if isinstance(node.target_schema, Mapping)
              and node.target_schema.get("predicate") == predicate]
    if not linked and not characteristics:
        return face
    choices = [node for node in face.nodes for descriptor in node.handlers
               if descriptor.get("handler_id") == ENTRY_DESIGNATION_HANDLER_ID
               and descriptor.get("designation") == designation]
    if (
        not characteristics
        and len(choices) == 1
        and choices[0].exact
        and choices[0].lowerable
        and all(
            not node.exact
            and any(
                residual.kind == "dependency_contract"
                for residual in face.residuals
                if residual.residual_id in node.residual_ids
            )
            for node in linked
        )
    ):
        return face
    return _scope_linked_entry_pair(
        face, choices, [*linked, *characteristics], complete=len(characteristics) <= 1,
        residual_kind="target_predicate" if linked else "entry_designation",
        reason="This chosen-color ability requires one exact same-face entry choice" if not linked
        else f"A linked {designation.replace('_', '-')} target requires a represented source entry choice",
        blocker="linked entry designation ownership" if linked else "linked entry color ownership",
    )


def source_linked_designation_target_template(text: str):
    if re.fullmatch(r"Destroy target permanent of the chosen color\.", text, re.IGNORECASE):
        from ..rules.chosen_color_target_shapes import TARGET_SCHEMA
        from .destruction_templates import targeted_destruction_effect_template

        base = targeted_destruction_effect_template("Destroy target permanent.")
        if base is None:
            return None
        template, effects, target_schema, mechanics = base.compiled()
        target = {**target_schema, "predicate": CHOSEN_COLOR_TARGET_PREDICATE}
        if target != TARGET_SCHEMA:
            raise ValueError("Chosen-color destruction must retain one mandatory permanent target")
        return template + "-source-chosen-color-v1", effects, target, mechanics
    return source_chosen_creature_type_target_template(text)


def source_chosen_creature_type_target_template(text: str):
    if "of the chosen type" not in text.casefold():
        return None
    controlled_counter = re.fullmatch(
        r"(?P<body>Put a (?a:[a-z]+) counter on target creature you control) of the chosen type\.",
        text, re.IGNORECASE,
    )
    if controlled_counter is not None:
        from ..keyword_counters import keyword_counter_mechanic
        from .counter_placement_templates import fixed_counter_placement_effect_template

        base = fixed_counter_placement_effect_template(controlled_counter["body"] + ".", card_name="This source")
        if base is None or keyword_counter_mechanic(base.counter_name) is not None:
            return None
    elif re.fullmatch(
        r"Return target creature card of the chosen type from your graveyard to the battlefield "
        r"with a finality counter on it\.", text, re.IGNORECASE,
    ):
        from .reanimation_entry_counter_templates import fixed_reanimation_entry_counter_template

        base = fixed_reanimation_entry_counter_template(re.sub(r" of the chosen type", "", text, flags=re.IGNORECASE))
        if base is None:
            return None
    else:
        return None
    template, effects, target_schema, mechanics = base.compiled()
    return (template + "-source-chosen-creature-type-v1", effects,
            {**target_schema, "predicate": CHOSEN_CREATURE_TYPE_TARGET_PREDICATE}, mechanics)


def entry_designation_handler(text: str, *, source_name: str):
    from .chosen_basic_land_type_aura_templates import basic_land_type_aura_entry_handler
    from .entry_color_composition import composed_entry_color_designation_handler

    return (basic_land_entry_choice_handler(text)
            or basic_land_type_aura_entry_handler(text, source_name=source_name)
            or _entry_faction_handler(text)
            or composed_entry_color_designation_handler(text, source_name=source_name)
            or _counted_entry_opponent_handler(text)
            or _entry_control_opponent_handler(text)
            or _linked_entry_opponent_handler(text)
            or _entry_card_name_handler(text)
            or _counted_creature_type_entry_handler(text)
            or _plain_entry_designation_handler(text, source_name=source_name))


def _entry_faction_handler(text: str):
    from ..rules.jeskai_temur_faction import ENTRY_CAPABILITIES, entry_descriptor
    from .jeskai_temur_faction import ENTRY

    material = " ".join(text.casefold().split())
    from ..rules.temur_sultai_faction import entry as temur_sultai_entry,ENTRY_CAP as TEMUR_SULTAI_CAP,ENTRY_DEPS as TEMUR_SULTAI_DEPS
    if material == "as this enchantment enters, choose temur or sultai.":
        return "intrinsic-entry-temur-sultai-v1",temur_sultai_entry(),TEMUR_SULTAI_DEPS
    if material == ENTRY:
        return "intrinsic-entry-jeskai-temur-v1", entry_descriptor(), ENTRY_CAPABILITIES
    from ..entry_designations import ENTRY_FACTION_CAPABILITY, ENTRY_MARDU_JESKAI_CAPABILITY, EntryDesignationKind

    scopes = {
        "as this enchantment enters, choose brotherhood or enclave.":
            (EntryDesignationKind.FACTION, ENTRY_FACTION_CAPABILITY),
        "as this enchantment enters, choose mardu or jeskai.":
            (EntryDesignationKind.MARDU_JESKAI_FACTION, ENTRY_MARDU_JESKAI_CAPABILITY),
    }
    selected = scopes.get(material)
    if selected is None and material.startswith(("as this enchantment enters, choose khans ",
                                                  "as this creature enters, choose believe ",
                                                  "as this enchantment enters, choose mirran ")):
        from ..native_rules import native
        native_paired_faction_entry_kind = native.native_paired_faction_entry_kind

        kind = native_paired_faction_entry_kind(material)
        if kind is not None:
            selected = (EntryDesignationKind(kind), ENTRY_FACTION_CAPABILITY)
    if selected is None:
        return None
    kind, capability = selected

    return (
        "intrinsic-entry-faction-v1",
        descriptor_envelope(
            ENTRY_DESIGNATION_HANDLER_ID,
            "zone.change",
            designation=kind.value,
        ),
        (ENTRY_DESIGNATION_CAPABILITY, capability),
    )


def _entry_card_name_handler(text: str):
    match = re.fullmatch(r"As this (?:artifact|creature|enchantment) enters, choose a (?P<scope>nonland )?card name\.",
                         text, re.IGNORECASE)
    if match is None:
        return None
    return (
        ENTRY_CARD_NAME_TEMPLATE,
        descriptor_envelope(
            ENTRY_CARD_NAME_HANDLER_ID,
            "zone.change",
            nonland=match["scope"] is not None,
        ),
        (ENTRY_DESIGNATION_CAPABILITY,),
    )


def _counted_entry_opponent_handler(text: str):
    line = " ".join(text.casefold().split())
    printed = ("as this creature enters, choose an opponent. this creature enters with a -1/-1 "
               "counter on it for each creature that player controls.")
    if line != printed:
        return None
    return (
        COUNTED_ENTRY_OPPONENT_TEMPLATE,
        descriptor_envelope(COUNTED_ENTRY_OPPONENT_HANDLER_ID, "zone.change"),
        COUNTED_ENTRY_OPPONENT_DEPENDENCIES,
    )


def _entry_control_opponent_handler(text: str):
    from ..entry_designations import (
        ENTRY_CONTROL_OPPONENT_CAPABILITY, ENTRY_CONTROL_OPPONENT_HANDLER_ID, ENTRY_CONTROL_OPPONENT_TEMPLATE,
    )

    if " ".join(text.casefold().split()) != "this artifact enters under the control of an opponent of your choice.":
        return None
    return (
        ENTRY_CONTROL_OPPONENT_TEMPLATE,
        {"handler_id": ENTRY_CONTROL_OPPONENT_HANDLER_ID, "schema_version": 3, "event": "zone.change"},
        (ENTRY_CONTROL_OPPONENT_CAPABILITY,),
    )


def _linked_entry_opponent_handler(text: str):
    if text.casefold() == "as this creature enters, choose two players.":
        from ..entry_designations import ENTRY_PAIR_HANDLER_ID
        return (LINKED_ENTRY_PLAYER_TEMPLATE,
                {"handler_id": ENTRY_PAIR_HANDLER_ID, "schema_version": 4, "event": "zone.change"},
                (ENTRY_DESIGNATION_CAPABILITY,))
    if text.casefold() == "as this creature enters, choose a player.":
        return (
            LINKED_ENTRY_PLAYER_TEMPLATE,
            {"handler_id": ENTRY_PLAYER_HANDLER_ID, "schema_version": 2, "event": "zone.change"},
            (ENTRY_DESIGNATION_CAPABILITY,),
        )
    if text.casefold() not in {"as this artifact enters, choose an opponent.", "as this creature enters, choose an opponent."}:
        return None
    return (
        LINKED_ENTRY_OPPONENT_TEMPLATE,
        descriptor_envelope(ENTRY_OPPONENT_HANDLER_ID, "zone.change"),
        (ENTRY_DESIGNATION_CAPABILITY,),
    )


def _counted_creature_type_entry_handler(text: str):
    match = re.fullmatch(
        rf"As this artifact enters, choose a creature type\.\s+This artifact enters with a "
        rf"(?P<counter>(?a:{COUNTED_ENTRY_COUNTER_NAME})) counter on it for each creature you control "
        r"of the chosen type\.",
        text, re.IGNORECASE,
    )
    if match is None:
        return None
    from ..semantic_runtime.entry_designations import CountedCreatureTypeEntryDesignationHandler

    descriptor = {
        "handler_id": COUNTED_CREATURE_TYPE_ENTRY_HANDLER_ID,
        "schema_version": 4,
        "event": "zone.change",
        "designation": "creature_type",
        "counter_name": match["counter"].casefold(),
    }
    handler = CountedCreatureTypeEntryDesignationHandler()
    try:
        handler.validate(descriptor)
    except ValueError:
        return None
    return "intrinsic-entry-creature-type-counter-v4", descriptor, handler.capability_dependencies


def _plain_entry_designation_handler(text: str, *, source_name: str):
    source = (
        rf"(?:{SourceReferenceSpec(source_name).regex_pattern}|"
        r"this (?:artifact|Aura|card|creature|enchantment|Equipment|land|permanent))"
    )
    match = re.fullmatch(
        rf"As {source} enters, choose a (?P<kind>color|creature type)\.",
        text,
        re.IGNORECASE,
    )
    if match is None:
        if re.fullmatch(rf"As {source} enters, choose a number between 1 and 10\.", text, re.IGNORECASE):
            from ..entry_designations import ENTRY_NUMBER_CAPABILITY, ENTRY_NUMBER_HANDLER_ID, ENTRY_NUMBER_TEMPLATE

            return ENTRY_NUMBER_TEMPLATE, descriptor_envelope(
                ENTRY_NUMBER_HANDLER_ID,
                "zone.change",
                designation="number_one_to_ten",
            ), (ENTRY_DESIGNATION_CAPABILITY, ENTRY_NUMBER_CAPABILITY)
        return _listed_creature_type_entry_handler(text, source=source)
    return (
        "intrinsic-entry-designation-v1",
        descriptor_envelope(
            ENTRY_DESIGNATION_HANDLER_ID,
            "zone.change",
            designation=match["kind"].casefold().replace(" ", "_"),
        ),
        (ENTRY_DESIGNATION_CAPABILITY,),
    )


def _listed_creature_type_entry_handler(text, *, source):
    from ..creature_subtypes import canonical_creature_subtype

    match = re.fullmatch(rf"As {source} enters, choose (?P<leading>[^.]+?)(?:,)? or (?P<last>[^,.]+)\.",
        text, re.IGNORECASE)
    if match is None:
        return None
    types = tuple(canonical_creature_subtype(value) for value in (*match["leading"].split(", "), match["last"]))
    if any(value is None for value in types) or len(set(types)) != len(types):
        return None
    return "intrinsic-limited-creature-type-entry-v3", {
        "handler_id": LIMITED_CREATURE_TYPE_ENTRY_HANDLER_ID, "schema_version": 3, "event": "zone.change",
        "designation": "creature_type", "options": sorted(types),
    }, (ENTRY_DESIGNATION_CAPABILITY, LIMITED_CREATURE_TYPE_ENTRY_CAPABILITY)


def chosen_characteristics_handler(text: str, *, source_name: str = 'source'):
    from .conditional_chosen_templates import conditional_chosen_characteristics_handler

    if text.casefold() == "this creature has protection from the chosen player.":
        from ..semantic_runtime.chosen_characteristics import linked_player_protection_descriptor

        return (
            LINKED_PLAYER_PROTECTION_TEMPLATE, linked_player_protection_descriptor(),
            LINKED_PLAYER_PROTECTION_CAPABILITIES,
        )
    source = SourceReferenceSpec(source_name).regex_pattern
    if re.fullmatch(rf"(?:this creature|{source}) has protection from the chosen color\.", text, re.I):
        from ..semantic_runtime.chosen_characteristics import linked_color_protection_descriptor

        return (LINKED_COLOR_PROTECTION_TEMPLATE, linked_color_protection_descriptor(),
                LINKED_COLOR_PROTECTION_CAPABILITIES)
    return (conditional_chosen_characteristics_handler(text, source_name=source_name)
            or _fixed_chosen_characteristics_handler(text))


def _fixed_chosen_characteristics_handler(text: str):
    match = re.fullmatch(
        r"(?P<other>Other )?(?P<all>All )?creatures"
        r"(?P<controlled> you control)? of the chosen (?P<kind>color|type)"
        r"(?P<opponents> your opponents control)? (?P<body>get .+|have .+)",
        text,
        re.IGNORECASE,
    )
    if match is None or (match["controlled"] and match["opponents"]):
        return None
    if match["opponents"]:
        subject = "Creatures your opponents control"
    else:
        subject = (
            ("Other " if match["other"] else "")
            + "Creatures"
            + (" you control" if match["controlled"] else "")
        )
    body = subject + " " + match["body"]
    compiled = None
    compilers = (
        fixed_query_characteristic_grant_handler,
        fixed_power_toughness_anthem_handler,
        fixed_query_keyword_grant_handler,
    )
    for compiler in compilers:
        compiled = compiler(body)
        if compiled is not None:
            break
    if compiled is None:
        return None
    _, descriptor, capabilities = compiled
    if not isinstance(descriptor, Mapping):
        return None
    body_capabilities = (
        (capabilities,) if isinstance(capabilities, str) else capabilities
    )
    result = (
        "fixed-chosen-designation-characteristics-v1",
        descriptor_envelope(
            CHOSEN_CHARACTERISTICS_HANDLER_ID,
            "characteristics.evaluate",
            designation="color" if match["kind"].casefold() == "color" else "creature_type",
            body=dict(descriptor),
        ),
        tuple(dict.fromkeys((CHOSEN_CHARACTERISTICS_CAPABILITY, *body_capabilities))),
    )
    from ..semantic_runtime.chosen_characteristics import (
        CHOSEN_SOURCE_COUNTER_ANTHEM_CAPABILITY, SOURCE_COUNTER_ANTHEM_HANDLER, ChosenCharacteristicsHandler,
    )
    try:
        ChosenCharacteristicsHandler().validate(result[1])
    except (TypeError, ValueError):
        return None
    if descriptor["handler_id"] == SOURCE_COUNTER_ANTHEM_HANDLER:
        return result[0] + "-source-counter", result[1], (*result[2], CHOSEN_SOURCE_COUNTER_ANTHEM_CAPABILITY)
    return result
