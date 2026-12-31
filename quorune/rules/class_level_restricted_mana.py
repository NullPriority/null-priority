"""One mana restriction permits instant/sorcery casting or a genuine Class level."""
from ..native_rules import native
native_class_level_candidate = native.native_class_level_candidate
native_class_payment_profile = native.native_class_payment_profile
native_class_restricted_mana_program = native.native_class_restricted_mana_program
native_sorcerer_mana_allowed = native.native_sorcerer_mana_allowed
native_sorcerer_mana_restriction = native.native_sorcerer_mana_restriction
CAPABILITY='mana.spend.instant_sorcery_or_class_level'
CONTEXT='mana-class-level-v1'
RESTRICTION='mana-restriction-v1|class_level.any=*|spell.types_any=instant,sorcery'

def class_level_context(host,source,ability,ordinary):
    from collections.abc import Mapping
    from ..semantic_runtime.class_levels import class_level_specs_from_descriptors
    from .activation.equip_permissions import _is_equip
    from ..mana_restrictions import _read_acquired_ability_any_color, _bind_acquired_ability_any_color

    from ..activation_usage import ActivationLimit
    from ..power_up_model import PowerUpSpec

    suffix = None
    if (source.zone == "battlefield" and isinstance(getattr(ability, "power_up", None), PowerUpSpec)
            and ability.activation_limit is ActivationLimit.POWER_UP_ONCE):
        suffix = ";power-up=1"
    elif (source.zone == "battlefield" and getattr(ability, "target_schema", None)
          and hasattr(host, "_semantic_key_for_ability") and _is_equip(host, source, ability)):
        suffix = ";equip=1"
    if suffix:
        payer, context = _read_acquired_ability_any_color(ordinary)
        context += suffix
        return _bind_acquired_ability_any_color(context, payer) if payer else context

    if (source.zone != "battlefield" or source.phased_out
            or not native_class_level_candidate(ability.effect_text)):
        return ordinary
    semantics = getattr(host, "semantics", None)
    resolve_key = getattr(host, "_semantic_key_for_ability", None)
    if semantics is None or not callable(resolve_key):
        return ordinary
    key = resolve_key(source, ability)
    program = semantics.get(key) if key else None
    if program is None or not host.semantic_program_is_current_trusted(program):
        return ordinary
    # Lower exactly one bar with the same registry as the activation catalog.
    try:
        descriptors = tuple(program.handlers)
        if not all(isinstance(handler, Mapping) for handler in descriptors):
            return ordinary
        spec, = class_level_specs_from_descriptors(descriptors)
        expected = spec.to_activated_ability()
    except (TypeError, ValueError, KeyError):
        return ordinary
    return CONTEXT if native_class_payment_profile(ability, expected) else ordinary

def runtime_dependencies(program):
    return (CAPABILITY,) if native_class_restricted_mana_program(program, RESTRICTION) else ()
