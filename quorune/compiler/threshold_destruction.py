"""Bind regeneration prohibition to both arms before any creature dies."""
from .public_state_queries import fixed_public_state_condition
from ..resolution_conditions import RESOLUTION_CONDITION_OPERATION, RESOLUTION_CONDITION_MECHANIC


def threshold_destruction(text, source_name, compile_component):
    base = "Destroy all creatures. They can't be regenerated."
    condition = "there are seven or more cards in your graveyard"
    reward = "create two 1/1 white Spirit creature tokens with flying"
    expected = f"{base} If {condition}, instead destroy all creatures, then {reward}. Creatures destroyed this way can't be regenerated."
    if " ".join(text.split()).replace(". Threshold — If ", ". If ") != expected:
        return None
    query = fixed_public_state_condition(condition, source_name=source_name)
    _, destroy, targets, ids = compile_component(base)
    _, tokens, token_targets, token_ids = compile_component("C" + reward[1:] + ".")
    if (query is None or targets is not None or token_targets is not None
            or len(destroy) != 1 or destroy[0].get("op") != "destroy_all"
            or destroy[0].get("regeneration_prohibited") is not True
            or len(tokens) != 1 or tokens[0].get("op") != "create_token"):
        return None
    wrapper = {
        "op": RESOLUTION_CONDITION_OPERATION, "schema_version": 9,
        "player": "$controller", "source_binding": "$source", "condition": query.to_dict(),
        "effects": [*destroy, *tokens], "mechanic_ids": [*ids, *token_ids],
        "otherwise_effects": list(destroy), "otherwise_mechanic_ids": list(ids),
        "prefix_mechanic_ids": [],
    }
    return ("public-source-self-replacement-v1", (wrapper,), None,
            (RESOLUTION_CONDITION_MECHANIC, *ids, *token_ids))
