"""Apply a persistent land self-copy through the existing layer-one owner."""

from ..ability_fragments import ability_fragment_to_dict
from ..entry_results import record_persistent_copy
from ..errors import GameRuleError
from ..granted_activation_model import GrantedActivatedAbilitySpec
from ..rules.land_self_copy import (
    LAND_SELF_COPY_COST_TEXT, LAND_SELF_COPY_MANA, is_closed_land_self_copy_program, validate_land_self_copy_effect,
)
from ..rules.persistent_public_copy import persistent_public_copy_values
from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors
from ..token_copy_recipes import TokenCopyExceptionSpec
from .persistent_copy import resolving_persistent_copy_source
from .persistent_public_copy import original_copy_permanent


def apply_land_self_copy(host, effect, *, actor, reason):
    try:
        validate_land_self_copy_effect(effect, resolved=True)
        resolved = resolving_persistent_copy_source(host, effect, actor=actor, kind="activated_ability")
        if resolved is None:
            return None
        item, source = resolved
        program = host.semantics.get(item.semantic_key)
        if (item.context.get("currently_resolving") is not True or program is None
                or not host.semantic_program_is_current_trusted(program)
                or not is_closed_land_self_copy_program(program)
                or item.context.get("targets_revalidated") is not True or tuple(item.targets) != (effect["target"],)):
            raise GameRuleError("A land copy requires its trusted resolving activation and original revalidated target")
        abilities = activated_abilities_from_descriptors(program.handlers)
        if len(abilities) != 1:
            raise GameRuleError("A land copy requires exactly one retained activation")
        ability, = abilities
        if (ability.cost_text != LAND_SELF_COPY_COST_TEXT or not ability.tap_source
                or {key: amount for key, amount in ability.mana.items() if amount} != dict(LAND_SELF_COPY_MANA)):
            raise GameRuleError("The retained land copy requires its ordinary two-mana and tap cost")
        model = original_copy_permanent(host, item, effect["target"])
        grant = GrantedActivatedAbilitySpec(
            f"{ability.ability_id}:land-self-copy", program.key, ability.cost_text, ability.effect_text,
            mana=LAND_SELF_COPY_MANA, tap_source=True,
        )
        exception = TokenCopyExceptionSpec(add_ability_fragments=(ability_fragment_to_dict(grant),))
        values = persistent_public_copy_values(host, model, recipient=source, exception=exception)
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc

    record_persistent_copy(source, values, host=host)
    host._log(actor, "permanent.copy", f"{source.ref} became a copy of {model.ref}.",
              {"source": source.ref, "target": model.ref, "reason": reason},
              importance=2, changed_objects=[source.object_id])
    return source.ref
