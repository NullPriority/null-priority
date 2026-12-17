"""Controller-first public votes on single-face sorceries without planar decks."""
from ..replacement.immutable import FrozenMap
from .effect_shape_walkers import nested_effects

CAP = "choice.public.planar_vote"
OP = "public_planar_vote"
MECHANIC = "public-planar-vote"
SUFFIX = ("Will of the Planeswalkers — Starting with you, each player votes for planeswalk or chaos. "
          "If planeswalk gets more votes, planeswalk. If chaos gets more votes or the vote is tied, chaos ensues.")
MILL = ("Each player mills two cards. Then you put a creature card from a graveyard onto the battlefield "
        "under your control. It's an artifact in addition to its other types.")
DRAW = "Target player draws four cards."
SEARCH = "Search your library for up to two basic land cards, put them onto the battlefield tapped, then shuffle."
TOKEN = "Create X 1/1 white Spirit creature tokens with flying."
DISCARD = ("Discard all the cards in your hand. Add {R} for each card discarded this way, "
           "then draw that many cards plus one.")


def _prefix(body):
    if body == MILL:
        from ..compiler.mill_templates import fixed_mill_effect_template
        _, effects, _, mechanics = fixed_mill_effect_template("Each player mills two cards.").compiled()
        return "mill-artifact-return", (*effects, {"op": "artifact_reanimate", "player": "$controller"}), None, mechanics
    if body == DRAW:
        from ..compiler.draw_templates import fixed_draw_effect_template
        return fixed_draw_effect_template(body)
    if body == SEARCH:
        from ..compiler.library_search_templates import fixed_library_search_effect_template
        search = fixed_library_search_effect_template(body)
        return search.compiled() if search else None
    if body == TOKEN:
        from ..compiler.declared_effect_amounts import declared_effect_amount_template
        from ..compiler.token_templates import fixed_token_creation_effect_template
        return declared_effect_amount_template(body, source_name="", cast_x_available=True,
            compile_fixed=lambda text: fixed_token_creation_effect_template(text).compiled())
    if body == DISCARD:
        from ..discard_result_model import DISCARD_RESULT_OPERATION, DISCARD_RESULT_MECHANIC
        return "discard-red", ({"op": DISCARD_RESULT_OPERATION, "schema_version": 9,
            "actor": "$controller", "players": ["$controller"], "reduction": "own", "offset": 1},), None, (DISCARD_RESULT_MECHANIC,)


def template(text, mana):
    text = " ".join(text.split())
    if not text.endswith(" " + SUFFIX):
        return None
    body = text[:-len(SUFFIX)-1]
    if mana.count("{X}") != int(body == TOKEN):
        return None
    first = _prefix(body)
    if first:
        name, effects, targets, mechanics = first
        vote = {"op": OP, "schema_version": 1, "player": "$controller"}
        return name + "-planar-vote-v1", (*effects, vote), targets, (*mechanics, MECHANIC)


def dependencies(effects, targets):
    from .capabilities import capability_dependencies_for_node
    from ..discard_result_model import DISCARD_RESULT_CAPABILITY
    if len(effects) not in (2, 3) or not all(isinstance(e, dict) or hasattr(e, "get") for e in effects):
        return ()
    if type(effects[-1].get("schema_version")) is not int:
        return ()
    for body in (DRAW, SEARCH, TOKEN, DISCARD, MILL):
        match = template(body + " " + SUFFIX, "{X}" if body == TOKEN else "")
        if not match:
            continue
        _, expected, schema, mechanics = match
        if FrozenMap({"e": effects, "t": targets}) != FrozenMap({"e": expected, "t": schema}):
            continue
        if body == DISCARD:
            return (CAP, DISCARD_RESULT_CAPABILITY, "zone.draw.library_to_hand")
        deps = capability_dependencies_for_node(effects=expected[:1], target_schema=schema, mechanic_ids=mechanics[:-1])
        return (CAP, *deps) if deps else ()
    return ()


def node_capabilities(*, effects, target_schema, mechanic_ids, **_):
    return dependencies(effects, target_schema) if MECHANIC in mechanic_ids else ()


def runtime(program):
    if CAP not in program.capability_dependencies and not any(e.get("op") in (OP, "committed_discard_red", "artifact_reanimate")
            or e.get("op") == "discard_hands_then_draw" and e.get("schema_version") == 9
            for e in nested_effects((program.effects, program.handlers, program.target_schema))):
        return ()
    deps = dependencies(program.effects, program.target_schema)
    if (not deps or program.handlers or program.cost_schema is not None or program.event_condition is not None
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:")):
        raise ValueError("Invalid public planar vote spell")
    return deps


def closed(program):
    try:
        deps = runtime(program)
    except (TypeError, ValueError):
        return False
    return bool(deps) and set(deps) <= set(program.capability_dependencies)


def join_rows(rows, mana):
    from ..compiler.ir_model import SourceSpan
    if len(rows) != 2 or not template(" ".join(row[0] for row in rows), mana):
        return rows
    first, second = rows
    return (("\n".join(row[0] for row in rows), " ".join(row[0] for row in rows),
             SourceSpan(first[2].start, second[2].end, first[2].line)),)
