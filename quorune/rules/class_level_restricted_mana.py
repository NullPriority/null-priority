"""One mana restriction permits instant/sorcery casting or a genuine Class level."""
from _quorune_rules_native import (
    native_class_level_candidate, native_class_payment_profile, native_class_restricted_mana_program,
    native_sorcerer_mana_allowed, native_sorcerer_mana_restriction,
)
CAPABILITY='mana.spend.instant_sorcery_or_class_level'
CONTEXT='mana-class-level-v1'
RESTRICTION='mana-restriction-v1|class_level.any=*|spell.types_any=instant,sorcery'

def class_level_context(host,source,ability,ordinary):
    from ..class_levels import CLASS_LEVEL_ACTIVATION_HANDLER_ID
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
    from ..semantic_runtime.class_levels import ClassLevelActivationHandler
    if not native_class_level_candidate(ability.effect_text) or source.zone!='battlefield' or source.phased_out:return ordinary
    semantics=getattr(host,'semantics',None);resolve_key=getattr(host,'_semantic_key_for_ability',None)
    if semantics is None or not callable(resolve_key):return ordinary
    key=resolve_key(source,ability);program=semantics.get(key) if key else None
    if program is None or not host.semantic_program_is_current_trusted(program):return ordinary
    handlers=[h for h in program.handlers if h.get('handler_id')==CLASS_LEVEL_ACTIVATION_HANDLER_ID]
    if len(handlers)!=1:return ordinary
    try:spec=ClassLevelActivationHandler().validate(handlers[0]);expected=spec.to_activated_ability()
    except (TypeError,ValueError,KeyError):return ordinary
    types,subtypes,_=host._type_parts(str(host._effective_card_data(source).get('type_line') or ''))
    return CONTEXT if native_class_payment_profile(ability, expected, sorted(types), sorted(subtypes)) else ordinary

def runtime_dependencies(program):
    return (CAPABILITY,) if native_class_restricted_mana_program(program, RESTRICTION) else ()
