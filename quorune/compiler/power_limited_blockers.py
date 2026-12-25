"""Reuse the live public declaration-query owner for a fixed power limit."""
from ..native_rules import native
native_small_creatures_cannot_block = native.native_small_creatures_cannot_block
from ..affected_permanents import AffectedPermanentSetSpec
from ..object_predicate import ObjectQuerySpec
from ..target_numeric import TargetNumericCharacteristic,TargetNumericComparison,TargetNumericCharacteristicSpec
from .temporary_declaration_templates import GroupTemporaryDeclarationRestrictionTemplate

def template(text):
    if not native_small_creatures_cannot_block(' '.join(text.split())):return None
    query=ObjectQuerySpec(zones=('battlefield',),types_all=('creature',),numeric_characteristic=TargetNumericCharacteristicSpec(
        TargetNumericCharacteristic.POWER,TargetNumericComparison.AT_MOST,3))
    return GroupTemporaryDeclarationRestrictionTemplate('cant_block',affected_set=AffectedPermanentSetSpec(query=query))
