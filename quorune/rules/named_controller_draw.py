"""Snapshot controllers of live public objects with a fixed rules name."""

from ..replacement.immutable import FrozenMap
from ..card_printing import normalized_printing_name

FIELD = "controls_permanent_named"
TEMPLATE = "draw-named-permanent-controllers-v1"


def valid(effect):
    name = effect.get(FIELD)
    return (set(effect) == {"op", "count", FIELD}
            and effect["op"] == "draw_each_player"
            and type(effect["count"]) is int and effect["count"] == 1
            and isinstance(name, str) and bool(name.strip()) and name == name.strip())


def bind(host, item, effect):
    from ..native_rules import native
    chosen_name_lands = native.chosen_name_lands

    program = host.semantics.get(item.semantic_key)
    if (not valid(effect) or program is None
            or program.provenance.get("template_id") != TEMPLATE
            or tuple(program.effects) != (FrozenMap(effect),)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"activated_ability", "activated_ability_copy"}
            or item.context.get("currently_resolving") is not True):
        raise ValueError("Named draw requires its original trusted activation")
    # Native matcher takes a precomputed eligibility bit and public rules names.
    rows = [row for row in host.affected_permanent_object_rows(item.controller)
            if row.zone == "battlefield" and not row.phased_out]
    matches = chosen_name_lands(normalized_printing_name(effect[FIELD]), [
        (row.object_id, row.ref, True,
         [normalized_printing_name(name) for name in host.public_zone_move_rules_names(row)])
        for row in rows
    ])
    if matches is None:
        raise ValueError("Invalid public permanent identities")
    controllers = {(row.object_id, row.ref): row.controller for row in rows}
    eligible = {controllers[identity] for identity in matches}
    players = [seat for seat in host.apnap_order() if seat in eligible]
    if not players:
        return None
    return {"op": "draw_each_player", "count": 1, "private": True, "players": players}
