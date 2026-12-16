"""One targeted return followed by two nontargeted choices."""

CAPABILITY = "zone.return.chosen_opponent_graveyard_hand"
FIELD = "opponent_hand_return"
DEPENDENCIES = (CAPABILITY, "zone.return.own_graveyard_choice",
                "card.return.own_graveyard_to_owner_hand", "target.revalidate_resolution")


def compiled_return_sequence():
    from ..compiler.return_to_hand_templates import TargetedOwnGraveyardReturnToHandEffectTemplate
    from .graveyard_card_targets import GraveyardCardTargetKind
    from .graveyard_return_choices import MECHANIC, OPERATION

    template = TargetedOwnGraveyardReturnToHandEffectTemplate(GraveyardCardTargetKind("card"))
    _, effects, schema, mechanics = template.compiled()
    choice = {"op": OPERATION, "player": "$controller", FIELD: "opponent"}
    return ("own-target-then-opponent-graveyard-return-v1", (*effects, choice),
            schema, (*mechanics, MECHANIC))
