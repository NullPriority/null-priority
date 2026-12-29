"""Bind a closed literal continuation to actual destruction results."""
from __future__ import annotations

from . import regex_working_set as re

from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from ..rules.announced_destruction_controller_tokens import (
    AnnouncedDestructionControllerTokens, announced_destruction_controller_token_dependencies,
)
from ..rules.artifact_destruction_treasure import ArtifactDestructionTreasure, artifact_destruction_treasure_dependencies
from ..rules.destruction_result_model import (
    DESTRUCTION_RESULT_MECHANIC, NONARTIFACT_CREATURES_SCOPE, DestructionFollowup,
)
from ..rules.destruction_sized_token import DESTRUCTION_SIZED_TOKEN_SCOPE, DESTRUCTION_SIZED_TOKEN_VERSION
from ..object_predicate import ObjectQuerySpec
from ..rules.target_player_destruction_death_tokens import (
    TARGET_PLAYER_DEATH_TOKEN_SCOPE, TARGET_PLAYER_DEATH_TOKEN_VERSION,
)
from .closed_effect_programs import CLOSED_EFFECT_PROGRAM_MECHANIC

_SUBJECT = r"(?P<subject>(?:nontoken )?(?:permanent|creature|enchantment)(?: you controlled that was)?)"
_TERMINAL_COUNT = re.compile(
    r"(?P<effect>(?:Then )?(?:(?:You )?draw a card|create a [^.]+? token|"
    r"You (?:gain|lose) [12] life|put a \+1/\+1 counter on this creature))"
    rf" for each {_SUBJECT} destroyed this way\.$", re.I,
)
_CONTROLLED_LIFE = re.compile(
    r"You gain life equal to the number of (?P<subject>creatures you controlled that were) destroyed this way\.$", re.I,
)
_PREFIXED_TOKEN = re.compile(
    rf"For each {_SUBJECT} destroyed this way, you (?P<effect>create a [^.]+? token)\.$", re.I,
)
_COUNTED_TOKEN = re.compile(
    r"Create X (?P<token>\d+/\d+ colorless [A-Za-z][A-Za-z'-]* artifact creature) tokens, "
    r"where X is the number of (?P<subject>nonartifact creatures) destroyed this way\.$", re.I,
)


_CONTROLLER_TOKEN = re.compile(
    r"For each (?P<subject>permanent|creature) destroyed this way, its controller creates "
    r"(?P<token>a [^.]+? creature token(?: with [^.]+)?)\.$", re.I,
)


def _controller_token_followup(destruction, token, *, subject, target_schema):
    if target_schema is not None:
        raise ValueError("Controller token results require an untargeted mass destruction")
    scope = AffectedPermanentSetSpec.from_dict(destruction["set"])
    if (subject == "creature") != (scope.query.types_all == ("creature",)):
        raise ValueError("Controller tokens require the same destroyed object kind")
    return DestructionFollowup(scope, token, schema_version=2)


def _literal_followup(text):
    if match := _TERMINAL_COUNT.search(text):
        return match, match["effect"] + "."
    if match := _CONTROLLED_LIFE.search(text):
        return match, "You gain 1 life."
    if match := _PREFIXED_TOKEN.search(text):
        body = match["effect"]
        return match, body[0].upper() + body[1:] + "."
    if (match := _COUNTED_TOKEN.search(text)) and text[:match.start()].casefold() == "destroy all creatures. ":
        return match, "Create a " + match["token"] + " token."
    return None


def committed_black_green_mana_template(text, *, compile_literal):
    match = re.fullmatch(
        r"(?P<destroy>Destroy each nonland permanent with mana value 2 or less\.) "
        r"Add \{B\} or \{G\} for each permanent destroyed this way\.",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    template, effects, target_schema, mechanics = compile_literal(match["destroy"])
    if template is None or target_schema is not None or len(effects) != 1 or effects[0].get("op") != "destroy_all":
        return None
    followup = DestructionFollowup.black_green_mana()
    try:
        followup.validate_destruction_set(AffectedPermanentSetSpec.from_dict(effects[0]["set"]))
    except (KeyError, TypeError, ValueError):
        return None
    return ("destroy-fixed-set-mana-allocation-v3", ({**effects[0], "followup": followup.to_dict()},),
            None, (*mechanics, DESTRUCTION_RESULT_MECHANIC))


_TARGET_PLAYER_DEATH_TOKENS = re.compile(
    r"(?P<destroy>Destroy all creatures target player controls\.) "
    r"For each creature that died this way, that player creates (?P<tokens>two [^.]+ creature tokens(?: with [^.]+)?)\.",
    re.I,
)


def target_player_death_token_template(text, *, compile_literal):
    match = _TARGET_PLAYER_DEATH_TOKENS.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    _, destroy, schema, destroy_mechanics = compile_literal(match["destroy"])
    _, create, create_schema, create_mechanics = compile_literal("Create " + match["tokens"] + ".")
    if (len(destroy) != 1 or destroy[0].get("op") != "destroy_all" or len(create) != 1
            or create_schema is not None or type(create[0].get("quantity")) is not int or create[0]["quantity"] != 2):
        return None
    try:
        followup = DestructionFollowup(TARGET_PLAYER_DEATH_TOKEN_SCOPE, {**create[0], "quantity": 1},
                                      schema_version=TARGET_PLAYER_DEATH_TOKEN_VERSION)
        followup.validate_destruction_set(AffectedPermanentSetSpec.from_dict(destroy[0]["set"]))
    except (KeyError, TypeError, ValueError):
        return None
    mechanics = (*destroy_mechanics, *create_mechanics, DESTRUCTION_RESULT_MECHANIC)
    return ("destroy-target-player-creature-death-tokens-v4", ({**destroy[0], "followup": followup.to_dict()},),
            schema, mechanics)


def announced_destruction_controller_token_template(text, match):
    destroy = text[:match.start()].strip()
    if destroy.casefold() != "destroy any number of target creatures." or match["subject"].casefold() != "creature":
        return None
    from .any_number_target_sets import any_number_target_set_template
    from .token_templates import fixed_token_creation_effect_template

    selection = any_number_target_set_template(destroy)
    token = fixed_token_creation_effect_template("Create " + match["token"] + ".")
    if selection is None or token is None:
        return None
    _, _, schema, mechanics = selection
    try:
        effect = AnnouncedDestructionControllerTokens(token.effect).effect()
        announced_destruction_controller_token_dependencies(effect, schema)
    except (TypeError, ValueError):
        return None
    return ("destroy-announced-creatures-controller-tokens-v1", (effect,), schema, (*mechanics, *token.mechanics))


def target_artifact_destruction_treasure_template(text, *, compile_literal):
    expected = "destroy target artifact or land. if an artifact is destroyed this way, create a treasure token."
    if " ".join(text.split()).casefold() != expected:
        return None
    from .token_templates import fixed_token_creation_effect_template

    _, destroy, schema, mechanics = compile_literal("Destroy target artifact or land.")
    if destroy != ({"op": "destroy", "card": "$target.0"},):
        return None
    token = fixed_token_creation_effect_template("Create a Treasure token.")
    if token is None:
        return None
    try:
        result = ArtifactDestructionTreasure(token.effect).effect()
        artifact_destruction_treasure_dependencies(result, schema)
    except (TypeError, ValueError):
        return None
    return ("destroy-target-artifact-treasure-v1", (result,), schema, (*mechanics, *token.mechanics))


_DESTRUCTION_SIZED_TOKEN = re.compile(
    r"Destroy all creatures, then create an X/X (?P<definition>colorless [^.,]+ artifact creature) token, "
    r"where X is the number of creatures destroyed this way\.",
    re.I,
)


def destruction_sized_token_template(text, *, compile_literal):
    match = _DESTRUCTION_SIZED_TOKEN.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    _, destroy, schema, destroy_mechanics = compile_literal("Destroy all creatures.")
    _, create, create_schema, create_mechanics = compile_literal("Create a 0/0 " + match["definition"] + " token.")
    if (schema is not None or create_schema is not None or len(destroy) != 1
            or destroy[0].get("op") != "destroy_all" or len(create) != 1):
        return None
    try:
        followup = DestructionFollowup(DESTRUCTION_SIZED_TOKEN_SCOPE, create[0], DESTRUCTION_SIZED_TOKEN_VERSION)
        followup.validate_destruction_set(AffectedPermanentSetSpec.from_dict(destroy[0]["set"]))
    except (KeyError, TypeError, ValueError):
        return None
    return ("destroy-fixed-set-result-v5", ({**destroy[0], "followup": followup.to_dict()},), None,
            (*destroy_mechanics, *create_mechanics, DESTRUCTION_RESULT_MECHANIC))


def _optional_graveyard_controller_tokens(text):
    match = re.fullmatch(
        r"You may destroy up to three target noncreature permanents\. "
        r"For each permanent put into a graveyard this way, its controller creates "
        r"(?P<token>a [^.]+ creature token(?: with [^.]+)?)\.",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    from ..rules.announced_destruction_controller_tokens import optional_graveyard_controller_token_dependencies
    from .fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, OPTIONAL_EFFECT_OPERATION
    from .token_templates import fixed_token_creation_effect_template

    selection = fixed_homogeneous_target_set_effect_template("Destroy up to three target noncreature permanents.")
    token = fixed_token_creation_effect_template("Create " + match["token"] + ".")
    if selection is None or token is None:
        return None
    _, _, schema, mechanics = selection.compiled()
    try:
        child = AnnouncedDestructionControllerTokens(token.effect, schema_version=2).effect()
        optional_graveyard_controller_token_dependencies(child, schema)
    except (TypeError, ValueError):
        return None
    wrapper = {"op": OPTIONAL_EFFECT_OPERATION, "player": "$controller", "effects": [child]}
    return ("optional-graveyard-controller-tokens-v1", (wrapper,), schema,
            (*mechanics, *token.mechanics, FIXED_OPTIONAL_EFFECT_MECHANIC))


def _optional_legendary_junk_token(text):
    expected = "destroy up to one target legendary permanent. that permanent's controller creates a junk token."
    if " ".join(text.split()).casefold().replace("’", "'") != expected:
        return None
    from ..rules.announced_destruction_controller_tokens import optional_legendary_junk_token_dependencies
    from .fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template
    from .token_templates import fixed_token_creation_effect_template

    selection = fixed_homogeneous_target_set_effect_template("Destroy up to one target legendary permanent.")
    token = fixed_token_creation_effect_template("Create a Junk token.")
    if selection is None or token is None:
        return None
    _, _, schema, mechanics = selection.compiled()
    try:
        effect = AnnouncedDestructionControllerTokens(token.effect, schema_version=3).effect()
        optional_legendary_junk_token_dependencies(effect, schema)
    except (TypeError, ValueError):
        return None
    return ("destroy-optional-legendary-controller-junk-v1", (effect,), schema,
            (*mechanics, *token.mechanics, DESTRUCTION_RESULT_MECHANIC))


def _nonbasic_target_untap(text, compile_literal):
    if " ".join(text.split()).casefold() != "destroy target land. if that land was nonbasic, untap this creature.":
        return None
    from ..rules.nonbasic_land_source_untap import NonbasicLandSourceUntap, nonbasic_land_source_untap_dependencies

    _, effects, schema, mechanics = compile_literal("Destroy target land.")
    if effects != ({"op": "destroy", "card": "$target.0"},):
        return None
    followup = NonbasicLandSourceUntap().effect()
    try:
        nonbasic_land_source_untap_dependencies(followup, schema)
    except (TypeError, ValueError):
        return None
    return ("destroy-nonbasic-target-source-untap-v1", (followup,), schema, mechanics)


def _destroyed_creature_half_copy_template(text, *, compile_literal):
    if re.fullmatch(
        r"Destroy target creature\. If that creature dies this way, its controller creates two tokens that are copies of "
        r"that creature, except their (?:base )?power is half that creature['’]s power and their (?:base )?toughness is "
        r"half that creature['’]s toughness\. Round up each time\.", " ".join(text.split()), re.I,
    ) is None:
        return None
    from ..rules.destroyed_creature_copy import DestroyedCreatureCopy, destroyed_creature_copy_dependencies

    _, effects, schema, mechanics = compile_literal("Destroy target creature.")
    if effects != ({"op": "destroy", "card": "$target.0"},):
        return None
    outcome = DestroyedCreatureCopy().effect()
    try:
        destroyed_creature_copy_dependencies(outcome, schema)
    except (TypeError, ValueError):
        return None
    return "destroy-target-creature-death-two-half-copies-v1", (outcome,), schema, mechanics


def target_controller_library_reveal_template(text):
    expected = (
        "destroy target permanent an opponent controls. its controller reveals cards from the top of their library "
        "until they reveal a permanent card that shares a card type with that permanent. "
        "they put that card onto the battlefield and the rest on the bottom of their library in a random order."
    )
    if " ".join(text.split()).casefold() != expected:
        return None
    from ..rules.target_controller_library_reveal import TargetControllerLibraryReveal, target_controller_library_target

    return ("destroy-target-controller-library-reveal-v1", (TargetControllerLibraryReveal().effect(),),
            target_controller_library_target(), ("destroy", "cr-115-targets"))


def affected_artifact_life_template(text):
    normalized = " ".join(text.split()).casefold().replace("’", "'")
    expected = ("destroy all artifacts. they can't be regenerated. "
                "the controller of each of those artifacts gains life equal to its mana value.")
    if normalized != expected:
        return None
    from .destruction_templates import mass_destruction_effect_template

    destruction = mass_destruction_effect_template("Destroy all artifacts. They can't be regenerated.")
    if destruction is None:
        return None
    _, effects, schema, mechanics = destruction.compiled()
    followup = DestructionFollowup.affected_artifact_life()
    return ("affected-artifact-controller-mana-value-life-v1",
            ({**effects[0], "followup": followup.to_dict()},), schema, (*mechanics, DESTRUCTION_RESULT_MECHANIC))


def _optional_destroyed_creature_toughness(text, *, compile_literal):
    expected = (
        "you may destroy another target creature. if a creature is destroyed this way, "
        "you gain life equal to its toughness."
    )
    if " ".join(text.split()).casefold() != expected:
        return None
    from ..rules.destroyed_creature_toughness_life import (
        DestroyedCreatureToughnessLife, destroyed_creature_toughness_dependencies,
    )
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

    _, destroy, schema, mechanics = compile_literal("Destroy another target creature.")
    if destroy != ({"op": "destroy", "card": "$target.0"},):
        return None
    if schema is None or schema.get("source_exclusion") is not True:
        return None
    schema = {key: value for key, value in schema.items() if key != "source_exclusion"}
    schema["exclude_source_incarnation"] = True
    effect = DestroyedCreatureToughnessLife().effect()
    try:
        destroyed_creature_toughness_dependencies(effect, schema)
    except (TypeError, ValueError):
        return None
    return FixedOptionalEffectTemplate(
        component_template_id="destroy-another-creature-toughness-life-v1",
        _component_effects=(effect,), _target_schema=schema,
        mechanic_ids=(FIXED_OPTIONAL_EFFECT_MECHANIC, *mechanics, DESTRUCTION_RESULT_MECHANIC),
    ).compiled()


def _destroy_nonbasic_land_damage(text, *, compile_literal, source_name=""):
    match = re.fullmatch(
        r"destroy target non-swamp land\. if that land was nonbasic, "
        r"(?P<source>.+?) deals (?P<amount>[1-9]\d*) damage to the land['’]s controller\.",
        " ".join(text.split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    from ..rules.source_references import SourceReferenceSpec
    if source_name and not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    from ..rules.destroy_nonbasic_land_damage import (
        DestroyNonbasicLandDamage, destroy_nonbasic_land_damage_dependencies,
    )

    _, destroy, schema, mechanics = compile_literal("Destroy target non-Swamp land.")
    if destroy != ({"op": "destroy", "card": "$target.0"},) or schema is None:
        return None
    try:
        followup = DestroyNonbasicLandDamage(amount=int(match["amount"]))
        effect = followup.effect()
        destroy_nonbasic_land_damage_dependencies(effect, schema)
    except (TypeError, ValueError):
        return None
    return (
        "destroy-nonbasic-land-damage-v1",
        (effect,),
        schema,
        (*mechanics, DESTRUCTION_RESULT_MECHANIC, "cr-120-damage"),
    )


def _destroy_other_died_draw(text, *, compile_literal):
    if " ".join(text.split()).casefold() != "destroy target creature. if another creature died this turn, draw a card.":
        return None
    from ..rules.destroy_other_died_draw import DestroyOtherDiedDraw, destroy_other_died_draw_dependencies

    _, destroy, schema, mechanics = compile_literal("Destroy target creature.")
    if destroy != ({"op": "destroy", "card": "$target.0"},) or schema is None:
        return None
    try:
        followup = DestroyOtherDiedDraw()
        effect = followup.effect()
        destroy_other_died_draw_dependencies(effect, schema)
    except (TypeError, ValueError):
        return None
    return (
        "destroy-other-died-draw-v1",
        (effect,),
        schema,
        (*mechanics, DESTRUCTION_RESULT_MECHANIC, "cr-121-drawing-a-card"),
    )


def _damage_target_creature_destroy_equipment(text, *, compile_literal, source_name=""):
    match = re.fullmatch(
        r"(?P<damage>(?P<source>.+?) deals [1-9]\d* damage to target creature(?: an opponent controls)?\.) "
        r"Destroy all Equipment attached to that creature\.",
        " ".join(text.split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    from ..attachment_destruction_model import AttachedDestructionScope, AttachmentDestructionSetSpec
    from ..rules.source_references import SourceReferenceSpec

    source_text = match["source"].strip()
    if source_name and source_text.casefold() != "it" and not SourceReferenceSpec(source_name).matches(source_text):
        return None
    _, damage_effects, schema, mechanics = compile_literal(match["damage"])
    if (len(damage_effects) != 1 or damage_effects[0].get("op") != "damage"
            or damage_effects[0].get("target") != "$target.0" or schema is None):
        return None
    spec = AttachmentDestructionSetSpec(AttachedDestructionScope.EQUIPMENT_ON_CREATURE, "$target.0")
    destroy_all = {"op": "destroy_all", "source": "$source", "set": spec.to_dict()}
    return (
        "damage-target-creature-destroy-equipment-v1",
        (damage_effects[0], destroy_all),
        schema,
        tuple(dict.fromkeys((*mechanics, "destroy", "destroy-fixed-set", "attached-destruction-set"))),
    )


def _destroy_subtype_toughness_life(text, *, compile_literal):
    match = re.fullmatch(
        r"destroy target creature\. if that creature was (?:a|an) (?P<subtype>[A-Za-z]+), "
        r"you gain life equal to its toughness\.",
        " ".join(text.split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    from ..rules.destroy_subtype_toughness_life import (
        DestroySubtypeToughnessLife, destroy_subtype_toughness_dependencies,
    )

    _, destroy, schema, mechanics = compile_literal("Destroy target creature.")
    if destroy != ({"op": "destroy", "card": "$target.0"},) or schema is None:
        return None
    try:
        followup = DestroySubtypeToughnessLife(subtype=match["subtype"])
        effect = followup.effect()
        destroy_subtype_toughness_dependencies(effect, schema)
    except (TypeError, ValueError):
        return None
    return (
        "destroy-subtype-toughness-life-v1",
        (effect,),
        schema,
        (*mechanics, DESTRUCTION_RESULT_MECHANIC, "cr-119-life"),
    )


_DESTROY_SUBTYPE_EXILE = re.compile(
    r"(?P<destroy>destroy target(?: attacking)? creature\.) "
    r"if that creature is (?:a|an) (?P<subtype>[A-Za-z][A-Za-z'-]*), exile it instead\.",
    re.IGNORECASE,
)


def _destroy_subtype_exile(text, *, compile_literal):
    match = _DESTROY_SUBTYPE_EXILE.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    from ..rules.destruction_result_model import (
        CONDITIONAL_SUBTYPE_EXILE_TEMPLATE,
        ConditionalSubtypeExile,
        conditional_subtype_exile_dependencies,
    )

    _, destroy, schema, mechanics = compile_literal(match["destroy"])
    if destroy != ({"op": "destroy", "card": "$target.0"},) or schema is None:
        return None
    try:
        followup = ConditionalSubtypeExile(subtype=match["subtype"])
        effect = followup.effect()
        conditional_subtype_exile_dependencies(effect, schema)
    except (TypeError, ValueError):
        return None
    return (
        CONDITIONAL_SUBTYPE_EXILE_TEMPLATE,
        (effect,),
        schema,
        tuple(dict.fromkeys((*mechanics, "exile"))),
    )


def destruction_followup_template(text, *, compile_literal, source_name=""):
    from ..native_rules import native

    normalized = text.strip()
    if source_name and native.DestructionCompiler.committed_zombie_text(normalized, source_name):
        _, destroy, target_schema, mechanics = compile_literal("Destroy all creatures.")
        if len(destroy) == 1 and destroy[0].get("op") == "destroy_all" and target_schema is None:
            followup = DestructionFollowup.zombie_return()
            return ("destroy-committed-zombie-exile-v1", ({**destroy[0], "followup": followup.to_dict()},),
                    None, (*mechanics, DESTRUCTION_RESULT_MECHANIC))
    if native.DestructionCompiler.creature_destruction_controller_life_loss_text(normalized):
        _, destroy, target_schema, mechanics = compile_literal("Destroy all creatures.")
        if len(destroy) == 1 and destroy[0].get("op") == "destroy_all" and target_schema is None:
            followup = DestructionFollowup.controller_life_loss()
            return (
                "destroy-creatures-committed-controller-life-loss-v1",
                ({**destroy[0], "followup": followup.to_dict()},),
                None, (*mechanics, DESTRUCTION_RESULT_MECHANIC, "cr-119-life"),
            )
    if toughness := _optional_destroyed_creature_toughness(normalized, compile_literal=compile_literal):
        return toughness
    if land_dmg := _destroy_nonbasic_land_damage(normalized, compile_literal=compile_literal, source_name=source_name):
        return land_dmg
    if other_died := _destroy_other_died_draw(normalized, compile_literal=compile_literal):
        return other_died
    if subtype_life := _destroy_subtype_toughness_life(normalized, compile_literal=compile_literal):
        return subtype_life
    if subtype_exile := _destroy_subtype_exile(normalized, compile_literal=compile_literal):
        return subtype_exile
    if life := affected_artifact_life_template(normalized):
        return life
    if copies := _destroyed_creature_half_copy_template(normalized, compile_literal=compile_literal):
        return copies
    if untap := _nonbasic_target_untap(normalized, compile_literal):
        return untap
    if optional := _optional_graveyard_controller_tokens(normalized):
        return optional
    if junk := _optional_legendary_junk_token(normalized):
        return junk
    if not normalized.casefold().startswith("destroy "):
        return None
    if "died this way" in normalized.casefold():
        return target_player_death_token_template(normalized, compile_literal=compile_literal)
    if "destroyed this way" not in normalized.casefold():
        return None
    if sized := destruction_sized_token_template(normalized, compile_literal=compile_literal):
        return sized
    if treasure := target_artifact_destruction_treasure_template(normalized, compile_literal=compile_literal):
        return treasure
    if allocation := committed_black_green_mana_template(normalized, compile_literal=compile_literal):
        return allocation
    distributed = _CONTROLLER_TOKEN.search(normalized)
    if distributed and (announced := announced_destruction_controller_token_template(normalized, distributed)):
        return announced
    literal = (distributed, "Create " + distributed["token"] + ".") if distributed else _literal_followup(normalized)
    if literal is None:
        return None
    match, replacement = literal
    _, effects, target_schema, mechanics = compile_literal(normalized[:match.start()] + replacement)
    if len(effects) != 2 or effects[0].get("op") != "destroy_all":
        return None
    subject = match["subject"].casefold()
    if subject == "creatures you controlled that were":
        subject = "creature you controlled that was"
    card_type = subject.removeprefix("nontoken ").removesuffix(" you controlled that was")
    controller = PermanentControllerRelation.ACTOR if "you controlled" in subject else PermanentControllerRelation.ANY
    try:
        if distributed:
            followup = _controller_token_followup(
                effects[0], effects[1], subject=subject, target_schema=target_schema,
            )
        elif subject == "nonartifact creatures":
            followup = DestructionFollowup(NONARTIFACT_CREATURES_SCOPE, effects[1])
            followup.validate_destruction_set(AffectedPermanentSetSpec.from_dict(effects[0]["set"]))
        else:
            followup = DestructionFollowup(
                AffectedPermanentSetSpec(
                    ObjectQuerySpec(
                        zones=("battlefield",), types_all=() if card_type == "permanent" else (card_type,),
                        token=False if subject.startswith("nontoken ") else None,
                    ),
                    controller_relation=controller,
                ),
                effects[1],
            )
    except (KeyError, TypeError, ValueError):
        return None
    markers = tuple(
        mechanic for mechanic in mechanics
        if mechanic not in {"fixed-effect-clause-sequence", CLOSED_EFFECT_PROGRAM_MECHANIC, "bound-effect-program"}
    )
    return (
        f"destroy-fixed-set-result-v{followup.schema_version}",
        ({**effects[0], "followup": followup.to_dict()},),
        target_schema,
        (*markers, DESTRUCTION_RESULT_MECHANIC),
    )
