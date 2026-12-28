from __future__ import annotations

"""Closed extensions for fixed token production across effect contexts."""

from . import regex_working_set as re
from typing import Callable

from ..ability_fragments import ability_fragment_to_dict
from ..declaration_restrictions import parse_declaration_restriction_line
from ..fixed_token_production import (
    FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
    FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID,
    FIXED_DISTRIBUTED_TOKEN_OPERATION,
    FixedTokenCreatorScope,
    FixedInvestigateSpec,
    FixedTokenCreationTemplate,
    fixed_token_player_target_schema,
    FixedTokenProductionError,
    INVESTIGATE_MECHANIC_ID,
    TYPED_TOKEN_ABILITY_MECHANIC_ID,
    TOKEN_LITERAL_NAME_VERSION_FIELD,
    fixed_ordinary_token_name,
    mana_life_token_name,
    named_mana_life_token,
    named_three_mana_token, named_three_mana_token_name,
)
from .direct_target import direct_permanent_target_spec
from .fixed_numbers import fixed_number


_COLOR_SYMBOLS = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}
_COLOR_ORDER = "WUBRG"
_FIXED_INVESTIGATE = re.compile(
    r"^Investigate(?: (?:(?P<twice>twice)|(?P<count>one|two|three|four|five|six|seven|eight|"
    r"nine|ten|\d+) times))?\.?$",
    re.IGNORECASE,
)
_FIXED_COPY_TOKEN = re.compile(
    r"^Create a token that's a copy of (?P<subject>target (?:creature|"
    r"artifact, creature, or land))\.?$",
    re.IGNORECASE,
)
_FIXED_DELAYED_TOKEN = re.compile(
    r"^(?P<body>Create .+) "
    r"at the beginning of the next end step\.?$",
    re.IGNORECASE,
)
_FIXED_TARGETED_CREATOR = re.compile(
    r"Target (?P<relation>opponent|player) creates (?P<body>.+)",
    re.IGNORECASE,
)
_FIXED_NAMED_TOKEN = re.compile(
    r"^(?P<body>Create .+?) named "
    r"(?P<name>[A-Za-z][A-Za-z' -]*)\.?$", re.IGNORECASE,
)
_FIXED_LEGENDARY_NAMED_TOKEN = re.compile(
    r"^Create (?P<name>[A-Za-z][A-Za-z' -]*), a legendary "
    r"(?P<body>\d+/\d+ .+? creature token(?: with [A-Za-z0-9 ,'-]+)?)\.?$",
    re.IGNORECASE,
)
_FIXED_POSTPOSED_COLOR_TOKEN = re.compile(
    r"^Create (?P<count>a|an|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"\d+) (?P<power>\d+)/(?P<toughness>\d+) "
    r"(?P<subtypes>[A-Za-z][A-Za-z' -]*?) creature tokens? "
    r"(?:that's|that are) (?P<colors>[A-Za-z, ]+)\.?$",
    re.IGNORECASE,
)
_FIXED_TOKEN_DECLARATION = re.compile(
    r'^(?P<body>Create .+? creature tokens?(?: with [A-Za-z0-9 ,\'-]+)?) (?:with|and) "(?P<ability>'
    r"This token can't (?:block|be blocked)\.)\"\.?$",
)
_DYING_POWER_TOKENS = re.compile(
    r'When this creature dies, create X 1/1 white (?P<subtype>[A-Z][a-z]+) creature tokens '
    r'with "This token can\'t block," where X is this creature\'s power\.'
)


def _positive_fixed_number(value: str) -> int | None:
    amount = fixed_number(value)
    return amount if amount > 0 else None


def _fixed_color_words(value: str) -> list[str] | None:
    words = tuple(
        part.strip().casefold()
        for part in re.sub(r",?\s+and\s+", ",", value).split(",")
        if part.strip()
    )
    if (
        not 1 <= len(words) <= 3
        or len(words) != len(set(words))
        or any(word not in _COLOR_SYMBOLS for word in words)
    ):
        return None
    return sorted(
        (_COLOR_SYMBOLS[word] for word in words),
        key=_COLOR_ORDER.index,
    )


def _copy_template(
    template: FixedTokenCreationTemplate,
    *,
    template_id: str,
    effect: dict[str, object],
    mechanics: tuple[str, ...] = (),
) -> FixedTokenCreationTemplate:
    return FixedTokenCreationTemplate(
        template_id=template_id,
        effect=effect,
        mechanics=tuple(dict.fromkeys((*template.mechanics, *mechanics))),
        target_schema=template.target_schema,
    )


def _fixed_investigate_template(
    normalized: str,
) -> FixedTokenCreationTemplate | None:
    match = _FIXED_INVESTIGATE.fullmatch(normalized)
    if match is None:
        return None
    count_text = match.group("count")
    count = 2 if match.group('twice') else 1 if count_text is None else _positive_fixed_number(count_text)
    if count is None:
        return None
    try:
        spec = FixedInvestigateSpec(count)
    except FixedTokenProductionError:
        return None
    return FixedTokenCreationTemplate(
        template_id="investigate-fixed-v1",
        effect=spec.effect(),
        mechanics=(
            INVESTIGATE_MECHANIC_ID,
            FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
            "cr-111-tokens",
        ),
    )


def _fixed_copy_token_template(
    normalized: str,
) -> FixedTokenCreationTemplate | None:
    match = _FIXED_COPY_TOKEN.fullmatch(normalized)
    if match is None:
        return None
    spec = direct_permanent_target_spec(match.group("subject"))
    if spec is None:
        return None
    return FixedTokenCreationTemplate(
        template_id="create-fixed-target-copy-token-v1",
        effect={
            "op": "create_token",
            "controller": "$controller",
            "quantity": 1,
            "copy_of": "$target.0",
        },
        target_schema=spec.to_target_schema(),
        mechanics=(
            FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
            "fixed-token-copy",
            "cr-111-tokens",
            "cr-115-targets",
            "cr-707-copying-objects",
        ),
    )


def _fixed_delayed_token_template(
    normalized: str,
    *,
    compile_inner: Callable[[str], FixedTokenCreationTemplate | None],
) -> FixedTokenCreationTemplate | None:
    match = _FIXED_DELAYED_TOKEN.fullmatch(normalized)
    if match is None:
        return None
    inner = compile_inner(match.group("body") + ".")
    if (
        inner is None
        or inner.target_schema is not None
        or inner.effect.get("op") != "create_token"
    ):
        return None
    label = "Create fixed token at the beginning of the next end step"
    return FixedTokenCreationTemplate(
        template_id="create-fixed-token-next-end-step-v1",
        effect={
            "op": "delayed_trigger",
            "controller": "$controller",
            "label": label,
            "event": "step.begin",
            "condition": {"phase": "ending", "step": "end_step"},
            "stack": {
                "label": label,
                "context": {"dynamic_effects": [dict(inner.effect)]},
            },
            "once": True,
        },
        mechanics=tuple(
            dict.fromkeys(
                (
                    *inner.mechanics,
                    FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
                    "fixed-delayed-token-creation",
                    "cr-603-handling-triggered-abilities",
                )
            )
        ),
    )


def _fixed_declaration_token_template(
    normalized: str,
    *,
    compile_inner: Callable[[str], FixedTokenCreationTemplate | None],
) -> FixedTokenCreationTemplate | None:
    match = _FIXED_TOKEN_DECLARATION.fullmatch(normalized)
    if match is None:
        return None
    parsed = parse_declaration_restriction_line(
        match.group("ability").replace("This token", "This creature"),
        card_name="Token",
    )
    if (
        not parsed.exact
        or parsed.template is None
        or parsed.template.template_id
        not in {"intrinsic-block-prohibition-v1", "intrinsic-unblockable-v1"}
    ):
        return None
    inner = compile_inner(match.group("body") + ".")
    if inner is None or inner.target_schema is not None:
        return None
    characteristics = dict(inner.effect.get("characteristics") or {})
    characteristics["ability_fragments"] = [
        *characteristics.get("ability_fragments", []),
        ability_fragment_to_dict(parsed.template)
    ]
    return _copy_template(
        inner,
        template_id="create-fixed-declaration-creature-token-v1",
        effect={**dict(inner.effect), "characteristics": characteristics},
        mechanics=(
            FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
            "fixed-token-declaration-fragment",
            *parsed.template.mechanics,
        ),
    )


def dying_power_token_template(material: str) -> FixedTokenCreationTemplate | None:
    """Only the complete power definition licenses the comma inside the quotation."""
    match = _DYING_POWER_TOKENS.fullmatch(material)
    if match is None:
        return None
    from ..creature_subtypes import canonical_creature_subtype
    from .token_templates import fixed_token_creation_effect_template

    subtype = match["subtype"]
    if canonical_creature_subtype(subtype) is None:
        return None
    return fixed_token_creation_effect_template(
        f'Create a 1/1 white {subtype} creature token with "This token can\'t block."'
    )


def _fixed_color_protection_token_template(
    normalized: str,
    *,
    compile_inner: Callable[[str], FixedTokenCreationTemplate | None],
) -> FixedTokenCreationTemplate | None:
    from ..native_rules import native

    if " with protection from " not in normalized.casefold():
        return None
    parsed = native.ProtectionFragments.parse_fixed_token_color_protection(normalized)
    if parsed is None:
        return None
    creation, protection = parsed
    inner = compile_inner(creation + ".")
    if inner is None or inner.target_schema is not None or inner.effect.get("op") != "create_token":
        return None
    characteristics = dict(inner.effect["characteristics"])
    characteristics["ability_fragments"] = [
        *characteristics.get("ability_fragments", ()), ability_fragment_to_dict(protection),
    ]
    return _copy_template(
        inner,
        template_id="create-fixed-color-protected-creature-token-v1",
        effect={**inner.effect, "characteristics": characteristics},
        mechanics=("protection", TYPED_TOKEN_ABILITY_MECHANIC_ID),
    )


def _fixed_distributed_creator_template(
    normalized: str,
    *,
    compile_inner: Callable[[str], FixedTokenCreationTemplate | None],
) -> FixedTokenCreationTemplate | None:
    match = re.fullmatch(
        r"(?P<creators>Each player other than target player|Each player|Each opponent|You and target opponent each)"
        r" creates? (?P<body>.+)",
        normalized, re.IGNORECASE,
    )
    if match is None:
        return None
    scope = {
        "each player other than target player": FixedTokenCreatorScope.EACH_PLAYER_EXCEPT_TARGET,
        "each player": FixedTokenCreatorScope.EACH_PLAYER,
        "each opponent": FixedTokenCreatorScope.EACH_OPPONENT,
        "you and target opponent each": FixedTokenCreatorScope.CONTROLLER_AND_TARGET_OPPONENT,
    }[match["creators"].casefold()]
    token = compile_inner(f"Create {match['body']}")
    if (token is None or token.target_schema is not None or token.effect.get("op") != "create_token"
            or "copy_of" in token.effect or "copy_spec" in token.effect):
        return None
    targeted = scope.target_relation is not None
    return FixedTokenCreationTemplate(
        template_id=f"create-fixed-distributed-token-{scope.value}-v1",
        effect={
            "op": FIXED_DISTRIBUTED_TOKEN_OPERATION,
            "scope": scope.value,
            "controller": "$controller",
            "token": dict(token.effect),
            **({"target": "$target.0"} if targeted else {}),
        },
        target_schema=fixed_token_player_target_schema(scope.target_relation) if targeted else None,
        mechanics=tuple(dict.fromkeys((
            *token.mechanics, FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID,
            *(("cr-115-targets",) if targeted else ()),
        ))),
    )


def _fixed_targeted_creator_template(
    normalized: str,
    *,
    compile_inner: Callable[[str], FixedTokenCreationTemplate | None],
) -> FixedTokenCreationTemplate | None:
    match = _FIXED_TARGETED_CREATOR.fullmatch(normalized)
    if match is None:
        return None
    definition = compile_inner("Create " + match["body"])
    if (
        definition is None
        or definition.target_schema is not None
        or definition.effect.get("op") != "create_token"
        or definition.effect.get("controller") != "$controller"
        or {"copy_of", "copy_spec"} & definition.effect.keys()
    ):
        return None
    relation = "opponent" if match["relation"].casefold() == "opponent" else "any"
    effect = dict(definition.effect)
    del effect["controller"]
    effect["target"] = "$target.0"
    return FixedTokenCreationTemplate(
        template_id=f"create-fixed-token-for-target-{match['relation'].casefold()}-v1",
        effect=effect,
        mechanics=(*definition.mechanics, "cr-115-targets"),
        target_schema=fixed_token_player_target_schema(relation),
    )


def _fixed_basic_land_token_template(normalized: str) -> FixedTokenCreationTemplate | None:
    match = re.fullmatch(
        r"Create a tapped colorless land token named (?P<name>[A-Za-z' -]+) that is every basic land type[.]?",
        normalized, re.IGNORECASE,
    )
    if match is None:
        return None
    from ..rules.fixed_basic_land_token import FIXED_BASIC_LAND_TOKEN_MECHANIC, fixed_basic_land_token_effect

    try:
        effect = fixed_basic_land_token_effect(match["name"])
    except ValueError:
        return None
    return FixedTokenCreationTemplate(
        template_id="create-fixed-named-all-basic-land-types-token-v1", effect=effect,
        mechanics=(FIXED_TOKEN_PRODUCTION_MECHANIC_ID, "cr-111-tokens", "fixed-named-token",
                   FIXED_BASIC_LAND_TOKEN_MECHANIC),
    )


def _fixed_named_token_template(
    normalized: str,
    *,
    compile_inner: Callable[[str], FixedTokenCreationTemplate | None],
) -> FixedTokenCreationTemplate | None:
    if normalized.casefold().startswith("create ") and (name := named_three_mana_token_name(normalized)):
        return FixedTokenCreationTemplate(
            template_id="create-fixed-named-three-mana-token-v1",
            effect=named_three_mana_token(name),
            mechanics=(FIXED_TOKEN_PRODUCTION_MECHANIC_ID, "cr-111-tokens", "fixed-named-token"),
        )
    if normalized.casefold().startswith("create ") and (mana_token_name := mana_life_token_name(normalized)):
        return FixedTokenCreationTemplate(
            template_id="create-fixed-named-mana-life-token-v1",
            effect=named_mana_life_token(mana_token_name),
            mechanics=(FIXED_TOKEN_PRODUCTION_MECHANIC_ID, "cr-111-tokens", "fixed-named-token"),
        )
    legendary = _FIXED_LEGENDARY_NAMED_TOKEN.fullmatch(normalized)
    if legendary is not None:
        inner = compile_inner("Create a " + legendary.group("body") + ".")
        if inner is None or inner.target_schema is not None:
            return None
        characteristics = dict(inner.effect.get("characteristics") or {})
        type_line = str(characteristics.get("type_line") or "")
        if re.fullmatch(r"Token (?:Artifact )?Creature(?: Enchantment)? — .+", type_line) is None:
            return None
        characteristics["type_line"] = "Token Legendary " + type_line.removeprefix("Token ")
        return _copy_template(
            inner,
            template_id="create-fixed-named-legendary-creature-token-v1",
            effect={
                **dict(inner.effect),
                "name": legendary.group("name").strip(),
                "characteristics": characteristics,
            },
            mechanics=(
                FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
                "fixed-named-token",
            ),
        )
    named = _FIXED_NAMED_TOKEN.fullmatch(normalized)
    if named is None:
        return None
    if re.search(r"\b(?:that's|that is|that are)\b", named.group('name'), re.IGNORECASE):
        return None
    inner = compile_inner(named.group("body") + ".")
    if inner is None or inner.target_schema is not None:
        return None
    return _copy_template(
        inner,
        template_id="create-fixed-named-creature-token-v1",
        effect={**dict(inner.effect), "name": named.group("name").strip()},
        mechanics=(
            FIXED_TOKEN_PRODUCTION_MECHANIC_ID,
            "fixed-named-token",
        ),
    )


def _fixed_postposed_color_token_template(
    normalized: str,
) -> FixedTokenCreationTemplate | None:
    match = _FIXED_POSTPOSED_COLOR_TOKEN.fullmatch(normalized)
    if match is None:
        return None
    quantity = _positive_fixed_number(match.group("count"))
    colors = _fixed_color_words(match.group("colors"))
    if quantity is None or colors is None:
        return None
    subtypes = " ".join(match.group("subtypes").split())
    return FixedTokenCreationTemplate(
        template_id="create-fixed-postposed-color-creature-token-v1",
        effect={
            "op": "create_token",
            "controller": "$controller",
            "name": fixed_ordinary_token_name(subtypes),
            "quantity": quantity,
            "characteristics": {
                "type_line": f"Token Creature — {subtypes}",
                TOKEN_LITERAL_NAME_VERSION_FIELD: 1,
                "colors": colors,
                "power": match.group("power"),
                "toughness": match.group("toughness"),
            },
        },
        mechanics=(FIXED_TOKEN_PRODUCTION_MECHANIC_ID, "cr-111-tokens"),
    )


def scope_monarch_token_source(record, faces):
    """The controller-upkeep reference requires its complete designation and cost siblings."""
    from dataclasses import replace
    from .ir_model import append_residual
    from ..fixed_token_production import is_oracle_reference_token

    def scope(face):
        marked = tuple(n for n in face.nodes if any(is_oracle_reference_token(e) for e in n.effects))
        if not marked:
            return face
        subject = record.name.partition(",")[0]
        if (record.layout == "normal" and not record.faces and len(faces) == 1
                and len(face.nodes) == 3 and marked == (face.nodes[-1],)
                and face.oracle_text.splitlines() == [
                    f"When {subject} enters, you become the monarch.",
                    f"{{2}}, {{T}}, Sacrifice {subject}: You gain 6 life.",
                    'At the beginning of each upkeep, if you\'re the monarch, create a Gingerbrute token. (It\'s a {1} 1/1 Food Golem artifact creature with haste, "{1}: This token can\'t be blocked this turn except by creatures with haste," and "{2}, {T}, Sacrifice this token: You gain 3 life.")',
                ]):
            return face
        residuals = list(face.residuals)
        nodes = []
        for node in face.nodes:
            if node in marked:
                rid = append_residual(
                    residuals, kind=node.kind, text=node.text, span=node.span,
                    reason="Named token trigger requires exact self-designation, activation and upkeep text",
                    blockers=("monarch upkeep token source",),
                )
                node = replace(node, exact=False, lowerable=False, effects=(),
                               residual_ids=(*node.residual_ids, rid))
            nodes.append(node)
        return replace(face, nodes=tuple(nodes), residuals=tuple(residuals))

    return tuple(scope(face) for face in faces)


def oracle_reference_token_template(text: str) -> FixedTokenCreationTemplate | None:
    from ..fixed_token_production import oracle_reference_token_effect

    # The reminder is nonfunctional. Accept the unstripped source or its exact material clause.
    sentence = " ".join(text.split())
    normalized = sentence[:1].lower() + sentence[1:]
    if normalized not in ('create a Gingerbrute token.', 'create a Gingerbrute token. (It\'s a {1} 1/1 Food Golem artifact creature with haste, "{1}: This token can\'t be blocked this turn except by creatures with haste," and "{2}, {T}, Sacrifice this token: You gain 3 life.")'):
        return None
    effect = oracle_reference_token_effect()
    if normalized.partition(" token.")[0] != f"create a {effect['name']}":
        return None
    return FixedTokenCreationTemplate(
        template_id="create-closed-oracle-reference-token-v1",
        effect=effect,
        mechanics=(FIXED_TOKEN_PRODUCTION_MECHANIC_ID, "cr-111-tokens"),
    )


def extended_fixed_token_creation_effect_template(
    normalized: str,
    *,
    compile_inner: Callable[[str], FixedTokenCreationTemplate | None],
) -> FixedTokenCreationTemplate | None:
    """Lower one extended form or return ``None`` to the base grammar."""
    from .named_equipment_token_templates import fixed_named_equipment_token_template
    equipment = fixed_named_equipment_token_template(normalized)
    if equipment is not None:
        return equipment

    for compiler in (
        oracle_reference_token_template,
        _fixed_investigate_template,
        _fixed_copy_token_template,
        _fixed_postposed_color_token_template,
        _fixed_basic_land_token_template,
    ):
        compiled = compiler(normalized)
        if compiled is not None:
            return compiled
    for compiler in (
        _fixed_delayed_token_template,
        _fixed_color_protection_token_template,
        _fixed_declaration_token_template,
        _fixed_named_token_template,
        _fixed_distributed_creator_template,
        _fixed_targeted_creator_template,
    ):
        compiled = compiler(normalized, compile_inner=compile_inner)
        if compiled is not None:
            return compiled
    return None


__all__ = ["extended_fixed_token_creation_effect_template"]
