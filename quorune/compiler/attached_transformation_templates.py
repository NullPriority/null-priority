from __future__ import annotations

"""Fixed attached-object transformations and their original Aura restriction."""

from . import regex_working_set as re


def attached_transformation_modifier(body, *, modifier, apply_definition, grant_abilities):
    simple_base = re.fullmatch(
        r"has base power and toughness (?P<power>-?\d+)/(?P<toughness>-?\d+)"
        r"(?:,? (?:and )?has (?P<abilities>.+?))?"
        r"(?P<remove_all>,? and loses all other abilities)?",
        body,
        re.IGNORECASE,
    )
    loses_then_definition = re.fullmatch(
        r"loses all abilities and is (?P<definition>.+?) with base power and "
        r"toughness (?P<power>-?\d+)/(?P<toughness>-?\d+)"
        r"(?P<addition> in addition to its other types)?(?: named (?P<name>.+))?",
        body,
        re.IGNORECASE,
    )
    definition_then_loses = re.fullmatch(
        r"is (?P<definition>.+?) with base power and toughness "
        r"(?P<power>-?\d+)/(?P<toughness>-?\d+) and loses all abilities",
        body,
        re.IGNORECASE,
    )
    loses_then_base = re.fullmatch(
        r"loses all abilities and has base power and toughness "
        r"(?P<power>-?\d+)/(?P<toughness>-?\d+)",
        body,
        re.IGNORECASE,
    )
    modifier_then_loses = re.fullmatch(
        r"gets (?P<power>[+-]\d+)/(?P<toughness>[+-]\d+) and loses all "
        r"abilities",
        body,
        re.IGNORECASE,
    )
    darksteel = re.fullmatch(
        r"is (?P<definition>.+?) with base power and toughness "
        r"(?P<power>-?\d+)/(?P<toughness>-?\d+) and has "
        r"(?P<abilities>.+?), and it loses all other abilities, card types, "
        r"and creature types",
        body,
        re.IGNORECASE,
    )
    spider = re.fullmatch(
        r"is a (?P<definition>.+?) with base power and toughness "
        r"(?P<power>-?\d+)/(?P<toughness>-?\d+)\. It has "
        r"(?P<abilities>.+?) and loses all other abilities",
        body,
        re.IGNORECASE,
    )
    match = (
        darksteel
        or spider
        or loses_then_definition
        or definition_then_loses
        or loses_then_base
        or modifier_then_loses
        or simple_base
    )
    if match is None:
        return None
    values = match.groupdict()
    if match is modifier_then_loses:
        modifier["power"] = int(values["power"])
        modifier["toughness"] = int(values["toughness"])
    else:
        modifier["base_power"] = int(values["power"])
        modifier["base_toughness"] = int(values["toughness"])
    if match in {
        darksteel,
        spider,
        loses_then_definition,
        definition_then_loses,
    }:
        if not apply_definition(
            modifier,
            values["definition"],
            addition=bool(values.get("addition")),
        ):
            return None
    if name := values.get("name"):
        word = r"[A-Z][A-Za-z’'\-]*"
        if values.get("addition") or re.fullmatch(rf"{word}(?: (?:of |the |and )?{word})*", name) is None:
            return None
        modifier["set_name"] = name
    if match is not simple_base or values.get("remove_all"):
        modifier["remove_all_abilities"] = True
    abilities = values.get("abilities")
    if abilities and not grant_abilities(modifier, abilities):
        return None
    return modifier


def require_named_creature_aura_source(nodes, residuals):
    from dataclasses import replace

    from ..ability_fragments import ability_fragment_to_dict
    from ..aura import parse_enchant_line
    from .ir_model import append_residual

    named = {
        node.node_id for node in nodes
        if any("set_name" in handler.get("modifier", ()) for handler in node.handlers)
    }
    if not named:
        return nodes
    expected = ability_fragment_to_dict(parse_enchant_line("Enchant creature"))
    if any(node.exact and handler.get("handler_id") == "ability.static.enchant.v1"
           and handler.get("fragment") == expected for node in nodes for handler in node.handlers):
        return nodes
    result = []
    for node in nodes:
        if node.node_id in named:
            residual = append_residual(
                residuals, kind="trigger_source_restriction", text=node.text, span=node.span,
                reason="A named attached transformation requires its exact Enchant creature source",
                blockers=("enchant creature",),
            )
            node = replace(node, exact=False, lowerable=False, handlers=(),
                           residual_ids=(*node.residual_ids, residual))
        result.append(node)
    return result
