"""Refresh optional result availability before offering a decision."""

from ..combat_removal import unavailable_optional_combat_removal
from .context import SemanticNodeError


def _prepare_available_optional_effect(host, item, raw_effect, effect):
    """Filter impossible choices using each represented result owner."""
    from ..combat_removal import prepare_optional_blocked_attacker_return
    from ..event_card_return import unavailable_optional_event_library_move
    from ..effect_runtime.linked_library_imprint import unavailable_optional_linked_artifact_return
    from ..permanent_transform import prepare_optional_counter_source_flip, prepare_optional_source_transform
    from ..rules.attachment_actions import unavailable_optional_attachment
    from ..rules.graveyard_aura_entry import prepare_optional_graveyard_aura_entry
    from ..rules.graveyard_threshold_transform import bind_optional_transform_gate
    from ..rules.noncombat_damage_impulse import bind_noncombat_impulse

    if unavailable_optional_combat_removal(host, raw_effect, effect):
        return None
    try:
        from ..rules.suspended_time_triggers import unavailable_option

        from ..rules.controller_top_exile_activation import CAST_LATEST_FIELD, require_latest_cast

        if CAST_LATEST_FIELD in raw_effect:
            require_latest_cast(host, item, item.controller)
            if not host.state.players[item.controller].zones["library"]:
                return None
        if unavailable_option(host, item, effect):
            return None
        from ..rules.self_death_exile_reflexive import unavailable_return_exile
        if unavailable_return_exile(host, item, effect):
            return None
        from ..rules.p2_b38 import unavailable_optional_combat_ending
        if unavailable_optional_combat_ending(host, item, raw_effect, effect):
            return None
        raw_effect, effect = bind_optional_transform_gate(host, item, raw_effect, effect)
        if effect is None:
            return None
        raw_effect, effect = bind_noncombat_impulse(host, item, raw_effect, effect)
        effect = prepare_optional_counter_source_flip(host, item, raw_effect, effect)
        if effect is not None:
            effect = prepare_optional_source_transform(host, item, raw_effect, effect)
        if effect is not None:
            effect = prepare_optional_blocked_attacker_return(host, item, raw_effect, effect)
        if effect is None:
            return None
        if (unavailable_optional_attachment(host, raw_effect, effect)
            or unavailable_optional_event_library_move(host, raw_effect, effect)
            or unavailable_optional_linked_artifact_return(host, item, effect)):
            return None
        return prepare_optional_graveyard_aura_entry(host, item, raw_effect, effect)
    except (TypeError, ValueError) as exc:
        raise SemanticNodeError(str(exc)) from exc
