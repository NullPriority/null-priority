from __future__ import annotations

"""Fixed resolution output through the existing mana choice and intent owners."""

from typing import Any, Callable, Mapping
from ..resolution_mana_model import RETAINED_CHOICE_VERSION, ResolutionManaChoiceSpec, RetainedColorChoice
from ..variable_resolution_mana_model import (
    OPTIONAL_TARGET_MANA_CHOICE_VERSION, VariableResolutionManaChoiceSpec, is_optional_target_mana_choice,
)
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import AddManaIntent
from .model import (
    ManaBundleChoice,
    ScalarChoice,
    SemanticChoiceError,
    SemanticChoiceCompletion,
)
from .model import automatic_preparation, requested_preparation


def _validated(effect,query,*,continuation=False):
    try:spec=(RetainedColorChoice.decode(effect, resolved=True, continuation=continuation)
        if effect.get("schema_version") == RETAINED_CHOICE_VERSION
        else VariableResolutionManaChoiceSpec.from_effect(effect,continuation=continuation,resolved=True)
        if effect.get('schema_version') in {3, OPTIONAL_TARGET_MANA_CHOICE_VERSION}
        else ResolutionManaChoiceSpec.from_effect(effect,continuation=continuation))
    except (TypeError,ValueError,KeyError) as exc:raise SemanticChoiceError(str(exc)) from exc
    actor=effect['_choice_actor'] if continuation else effect['player']
    if actor not in query.active_seats or effect['player']!=actor or continuation and effect['source']!=effect['_source_ref']:
        raise SemanticChoiceError('Resolution mana payer or source identity changed')
    return spec,actor


def prepare_resolution_mana(effect,context):
    spec,actor=_validated(effect,context.query)
    source_ref = context.source_ref
    if source_ref is None and isinstance(spec, (VariableResolutionManaChoiceSpec, RetainedColorChoice)):
        source_ref = context.stack_ref
    if actor!=context.actor or effect['source']!=source_ref:
        raise SemanticChoiceError('Resolution mana controller or source does not match its parent')
    colors = spec.colors
    if spec.amount==0:return automatic_preparation(continuation_effect=FrozenMap(effect), reason='Zero mana requires no color choice')
    optional = isinstance(spec, VariableResolutionManaChoiceSpec) and spec.optional
    scalar_values = (*colors, "decline") if optional else colors
    choice=(ScalarChoice(field_name='choice',legal_values=scalar_values) if spec.selection=='one_color'
        else ManaBundleChoice(field_name='mana',colors=colors,amount=spec.amount,schema_version=2 if isinstance(spec,(VariableResolutionManaChoiceSpec, RetainedColorChoice)) else 1))
    return requested_preparation(
        prompt=('Choose a color to add the mana or decline.' if optional else
            'Choose the color of the mana.' if spec.selection=='one_color' else 'Choose how to divide the mana among colors.'),
        choice=choice,
        public_context=FrozenMap({'stack':context.stack_ref,'operation':'choose_mana',
            'selection':spec.selection,'amount':spec.amount,'colors':colors}),
        continuation_effect=FrozenMap({**dict(effect),'_choice_actor':actor,'_source_ref':source_ref,
            **({"_retained_stack": context.stack_ref} if isinstance(spec, RetainedColorChoice) else {})}),
    )


def record_optional_target_mana_committed(host, item, actor, effect, intent, result):
    if not is_optional_target_mana_choice(effect):
        return
    if not isinstance(intent, AddManaIntent) or intent.player != actor or type(result) is not int or result < 0:
        raise SemanticChoiceError("Optional target mana requires its exact committed mana result")
    if result:
        from ..rules.trigger_limits import commit_optional_result_usage

        try:
            commit_optional_result_usage(host, item, actor)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc


def complete_resolution_mana(continuation,response,query):
    effect=continuation.effect;spec,actor=_validated(effect,query,continuation=True)
    field='choice' if spec.selection=='one_color' else 'mana'
    allowed={field,'action','action_id','a','cap','reason','plan','next','choice_schema'}
    if set(response)-allowed:raise SemanticChoiceError('Resolution mana response has unknown fields')
    value=response.get(field)
    colors = spec.colors
    if spec.selection=='one_color':
        if isinstance(spec, VariableResolutionManaChoiceSpec) and spec.optional and value == "decline":
            return SemanticChoiceCompletion()
        if type(value) is not str or value not in colors:raise SemanticChoiceError('Choose one of the represented mana colors')
        bundle={value:spec.amount}
    else:
        if (not isinstance(value,Mapping) or not value or not set(value)<=set(colors)
                or any(type(n) is not int or n<0 for n in value.values()) or sum(value.values())!=spec.amount):
            raise SemanticChoiceError('Mana allocation must contain exactly the printed amount in colors')
        bundle=value
    return SemanticChoiceCompletion(intents=tuple(AddManaIntent(player=actor,color=color,amount=bundle[color],
        actor=actor,reason='Fixed resolution mana choice',source_ref=effect['source'],
        retained_stack_ref=effect.get("_retained_stack"),
        spend_restriction=spec.spend_restriction if isinstance(spec, (ResolutionManaChoiceSpec, RetainedColorChoice)) else None)
        for color in colors if bundle.get(color,0)))


def shared_row_mana_value_with_cmc(
    row: Any,
    *,
    require_int_float: bool = False,
    require_nonnegative: bool = False,
    coerce_fallback: bool = False,
    default: int | None = None,
) -> int | None:
    if coerce_fallback:
        for attr in ("mana_value", "cmc"):
            val = getattr(row, attr, None)
            if val is not None:
                try:
                    return int(val)
                except (TypeError, ValueError):
                    pass
        return default
    raw = getattr(row, "mana_value", None)
    if raw is None:
        raw = getattr(row, "cmc", None)
    if isinstance(raw, bool):
        return default
    if isinstance(raw, int):
        return raw if (not require_nonnegative or raw >= 0) else default
    if isinstance(raw, float) and (not require_int_float or raw.is_integer()):
        val = int(raw)
        return val if (not require_nonnegative or val >= 0) else default
    return default


def shared_resolve_mana_spent(
    effect: Mapping[str, Any],
    context: Any,
    card_by_ref: Callable[[Any, str], Any],
    *,
    source_ref: str | None = None,
    effect_keys: tuple[str, ...] = ("mana_spent_to_cast", "mana_spent", "total_mana_spent"),
    annotation_keys: tuple[str, ...] = ("mana_spent_to_cast", "mana_spent", "total_mana_spent"),
    x_base: int | None = None,
) -> int:
    for key in effect_keys:
        raw = effect.get(key)
        if raw is not None:
            return max(0, int(raw))
    if x_base is not None and "x_value" in effect and effect["x_value"] is not None:
        return max(0, x_base + int(effect["x_value"]))
    ref = str(effect.get("_source_ref") or "") if source_ref is None else source_ref
    card = card_by_ref(context, ref)
    if card is not None:
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping):
            for key in annotation_keys:
                if key in anns and anns[key] is not None:
                    return max(0, int(anns[key]))
    return 0
