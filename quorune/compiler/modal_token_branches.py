from __future__ import annotations

"""Compose existing typed token nodes into closed modal effect branches."""

from . import regex_working_set as re

from .modal_templates import _mode_body
from .typed_token_ability_nodes import empower_jace_children, typed_token_ability_nodes


def other_attacker_token_mode(header, body):
    from ..rules.other_attacker_token_modes import CREATURE_COUNT, MAXIMUM_POWER, MECHANIC, other_attacker_token_result
    from .token_templates import fixed_token_creation_effect_template

    if header.casefold() != "whenever you attack, choose one â€”":
        return None
    normalized = " ".join(body.casefold().split())
    if normalized == (
        "create a tapped and attacking x/x green dinosaur creature token with trample, "
        "where x is the greatest power among other attacking creatures."
    ):
        metric = MAXIMUM_POWER
        printed = "Create a 1/1 green Dinosaur creature token with trample that's tapped and attacking."
    elif normalized == (
        "create x 1/1 white vampire creature tokens with lifelink, where x is the number of other attacking creatures."
    ):
        metric = CREATURE_COUNT
        printed = "Create a 1/1 white Vampire creature token with lifelink."
    else:
        return None
    token = fixed_token_creation_effect_template(printed)
    if token is None or token.target_schema is not None:
        return None
    return f"other-attacker-{metric}-token-v1", (other_attacker_token_result(metric, token.effect),), None, (
        MECHANIC, *token.mechanics,
    )


class ModalTokenBranchCompiler:
    def __init__(self, *, record, face_id, source_name, material_rows, effect_template,
                 printed_card_types, keywords, trusted_mechanics, capability_registry,
                 capability_profile, compile_inner, trigger_node, grant_effect_templates):
        self.effect_template = effect_template
        self.source_name = source_name
        self.arguments = dict(record=record, face_id=face_id, source_name=source_name,
            effect_template=effect_template, keywords=keywords, printed_card_types=printed_card_types,
            source_attachment_relation=None, trusted_mechanics=trusted_mechanics,
            capability_registry=capability_registry, capability_profile=capability_profile,
            compile_inner=compile_inner, trigger_node=trigger_node, grant_effect_templates=grant_effect_templates)
        self.draw_empower = tuple(row[1] for row in material_rows) == (
            "Choose one —",
            "• Draw a card. Empower Jace 2.",
            "• Return target spell or creature to its owner's hand.",
            "• Creatures you control get +1/+2 until end of turn.",
        ) and set(printed_card_types) == {"instant"}
        self.rows = {}
        for row in material_rows[1:]:
            body = _mode_body(row[1])
            if body is None:
                priced = re.fullmatch(r'\+ (?:\{[^}]+\})+ \u2014 (?P<body>.+)', row[1])
                body = priced['body'] if priced is not None else None
            if body is not None:
                # Identical bodies may share the same immutable child definition.
                self.rows.setdefault(body, row)
        self.cache = {}
        self._children = {}

    @property
    def children(self):
        return tuple(sorted(self._children.values(), key=lambda node: (node.span.line, node.node_id)))

    def _draw_empower_branch(self, body):
        from ..rules.token_creation_reflexive import empower_jace_effect

        span = self.rows[body][2]
        args = self.arguments
        compiled = empower_jace_children(
            record=args["record"], face_id=args["face_id"], node_id=f"{args['face_id']}:modal:{span.line}",
            span=span, compile_inner=args["compile_inner"], trigger_node=args["trigger_node"],
            grant_effect_templates=args["grant_effect_templates"], trusted_mechanics=args["trusted_mechanics"],
            capability_registry=args["capability_registry"], capability_profile=args["capability_profile"],
        )
        draw, effects, target, mechanics = self.effect_template("Draw a card.", card_name=self.source_name)
        if compiled is None or not draw or len(effects) != 1 or target is not None:
            return None, (), None, ()
        fragments, children, _ = compiled
        if len(children) != 2 or any(not child.exact or child.residual_ids for child in children):
            return None, (), None, ()
        self._children.update((child.node_id, child) for child in children)
        return "draw-empower-jace-two-v1", (*effects, empower_jace_effect(fragments)), None, mechanics

    def __call__(self, body):
        if body in self.cache:
            return self.cache[body]
        if self.draw_empower and body == "Draw a card. Empower Jace 2.":
            self.cache[body] = self._draw_empower_branch(body)
            return self.cache[body]
        ordinary = self.effect_template(body, card_name=self.source_name)
        if '"' not in body or 'create' not in body.casefold() or body not in self.rows:
            return ordinary
        row = self.rows[body]
        nodes = typed_token_ability_nodes(node_id=self.arguments['face_id'] + ':modal:' + str(row[2].line),
            line=body, material_line=body, span=row[2], **self.arguments)
        if (nodes is None or nodes[0].kind != 'spell_ability' or nodes[0].event != 'resolve'
                or any(not node.exact or node.residual_ids for node in nodes)):
            self.cache[body] = ordinary
            return ordinary
        parent = nodes[0]
        for child in nodes[1:]:
            self._children[child.node_id] = child
        result = parent.template_id, parent.effects, parent.target_schema, parent.mechanics
        self.cache[body] = result
        return result
