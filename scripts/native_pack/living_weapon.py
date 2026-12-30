"""Source-checked Living Weapon declaration using the ordinary token producer."""

from .context import PackError
from .tokens import lower_fixed_creature_token


def lower(context, effect, targets):
    if effect.get("op") != "create_token_then_attach_source":
        return None
    ability = context.current_ability
    if (ability is None or targets or (ability.event, ability.active_zone) != ("permanent.enter.self", "battlefield")
            or set(effect) != {"op", "schema_version", "source", "controller", "token", "token_mechanics"}
            or effect["source"] != "$source.zone_object" or effect["controller"] != "$controller"
            or type(effect["schema_version"]) is not int or effect["schema_version"] != 1
            or effect["token_mechanics"] != ["cr-111-tokens"]
            or not {"attachment.action.fixed_source", "token.creation.fixed_definition", "trigger.keyword.living_weapon"}
                   <= set(ability.capability_dependencies)):
        raise PackError("Living Weapon needs its checked entry, fixed source and created recipient")
    token = effect["token"]
    if (not isinstance(token, dict) or type(token.get("quantity")) is not int or token["quantity"] != 1
            or token.get("controller") != "$controller"):
        raise PackError("Living Weapon requires exactly its actor's actual created Germ")
    lowered = lower_fixed_creature_token(context, token)
    if lowered is None:
        raise PackError("the attached token lacks its checked fixed definition")
    return {"op": "create_token_then_attach_source", "token": lowered["token"]}
