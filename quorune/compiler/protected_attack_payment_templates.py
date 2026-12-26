"""Compile a source-entry declaration payment using the ordinary cost vocabulary."""

from ..declaration_costs import parse_declaration_cost_line
from ..declaration_fragments import DeclarationCostTemplate
from ..protected_attack_payment_model import MECHANIC, OPERATION, closed_protected_cost


def next_turn_attack_payment_template(text, *, card_name):
    body = " ".join(text.strip().split())
    prefix = "until your next turn, "
    if not body.casefold().startswith(prefix):
        return None
    declaration = body[len(prefix):]
    cost = parse_declaration_cost_line(declaration, card_name=card_name).template
    if not closed_protected_cost(cost):
        from ..native_rules import native
        native_player_only_attack_tax_amount = native.native_player_only_attack_tax_amount

        amount = native_player_only_attack_tax_amount(declaration)
        if amount is None:
            return None
        cost = DeclarationCostTemplate(
            template_id="source-controller-fixed-mana-attack-tax-player-v1",
            declarations=("attack",), scope="source_controller",
            mana=(("GENERIC", amount),), printed_cost=f"{{{amount}}}",
        )
    effect = {"op": OPERATION, "schema_version": 1, "cost": cost.to_dict()}
    return ("next-turn-protected-attack-payment-v1", (effect,), None, (MECHANIC,))
