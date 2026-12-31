"""Source-bound first-main optional mixed-zone copy ingress."""
from ..native_rules import native
native_first_main_named_copy_body = native.native_first_main_named_copy_body
from ..replacement.immutable import FrozenMap
from ..rules.source_references import SourceReferenceSpec
from ..rules.first_main_named_copy import MECHANIC,TEMPLATE,condition,effect,target_schema


def first_main_named_copy_result(binding,body,*,card_name):
    parsed=native_first_main_named_copy_body(' '.join(body.split()).replace('’', "'"))
    if (parsed is None or body!=binding.body or (binding.event.value,binding.active_zone)!=('step.begin','battlefield')
            or FrozenMap(binding.event_condition or {})!=FrozenMap(condition())):return None
    subject,name=parsed
    if not SourceReferenceSpec(card_name).matches(subject) or name!=card_name.casefold():return None
    return ((TEMPLATE,(effect(card_name),),target_schema(),('cr-115-targets',MECHANIC)),True)
