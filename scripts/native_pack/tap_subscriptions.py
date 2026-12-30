"""Lower only the named typed timing envelope, never an Oracle card name."""

from quorune.triggered_mana_model import (
    FIXED_TRIGGERED_MANA_EVENT,
    FIXED_TRIGGERED_MANA_FIELD,
    SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY,
    FixedTriggeredManaSpec,
)

from .context import PackError


def lower(context, ability):
    from .triggers import _SOURCE_OBJECT, _eligible_shell, _exact_clause, _subscription

    if (
        context.schema_version < 4
        or ability.event not in {"permanent.tap", "permanent.untap"}
        or not _eligible_shell(ability, allow_targets=True, allow_batch=False, require_fragment=True)
        or not _exact_clause(ability.event_condition, _SOURCE_OBJECT)
    ):
        return None
    return _subscription("battlefield", {
        "kind": "tap",
        "subject": "source",
        "predicate": {"zones": ["battlefield"]},
        "becomes_tapped": ability.event == "permanent.tap",
        "mana_scope": "any_tap",
    })


def lower_mana_tap_production(context, ability):
    """Fail-closed V6 helper for ``mana.tap.production`` chosen-color riders (e.g. Utopia Sprawl).

    Returns ``None`` when the ability is not a V6 ``mana.tap.production`` event;
    raises ``PackError`` on any malformed or unsupported output/scope shape.
    """
    from .triggers import _eligible_shell

    if context.schema_version < 6 or ability.event != FIXED_TRIGGERED_MANA_EVENT:
        return None
    if (
        not _eligible_shell(ability, allow_effects=False, require_fragment=True)
        or ability.requires_arbiter
        or ability.trust_level != "trusted"
    ):
        raise PackError("mana.tap.production requires one trusted battlefield ability fragment")
    condition = ability.event_condition
    if not isinstance(condition, dict) or set(condition) != {FIXED_TRIGGERED_MANA_FIELD}:
        raise PackError("mana.tap.production lacks its exact fixed_triggered_mana envelope")
    try:
        spec = FixedTriggeredManaSpec.from_dict(condition[FIXED_TRIGGERED_MANA_FIELD])
    except (TypeError, ValueError) as error:
        raise PackError(f"invalid mana.tap.production descriptor: {error}") from error
    if (
        spec.capability != SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY
        or SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY not in ability.capability_dependencies
        or spec.scope != "attached"
        or spec.subject != "forest"
        or spec.basic_only is not False
        or spec.produced_color is not None
        or spec.output.amount != 1
        or spec.output.fixed_alternative is not None
        or spec.output.restriction is not None
    ):
        raise PackError("mana.tap.production falls outside the closed enchanted-Forest chosen-color rider")
    return {
        "kind": "immediate_mana_rider",
        "rider": {"kind": "attached_land_chosen_color", "amount": 1},
    }


def lower_untap_on_spell_cast(context, ability):
    """Fail-closed V6 hook for untap-self-on-instant/sorcery-cast triggers (e.g. Thermo-Alchemist).

    Returns ``None`` when the ability is not a V6 ``spell.cast`` untap trigger;
    raises ``PackError`` until the exact untap-source instruction and spell-cast
    subscription are admitted by ``triggers.py`` / ``instructions.py`` / Rust.
    """
    from .triggers import _eligible_shell

    if context.schema_version < 6 or ability.event != "spell.cast":
        return None
    if (
        not _eligible_shell(ability)
        or len(ability.effects) != 1
        or ability.effects[0] not in (
            {"op": "untap", "card": "$source.zone_object"},
            {"op": "untap", "card": "$source"},
        )
    ):
        return None
    raise PackError("untap-on-instant-or-sorcery trigger requires V6 spell-cast untap wire lowering")
