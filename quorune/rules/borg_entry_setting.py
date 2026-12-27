"""Source-scoped noncopiable Borg entry, without a global type-menu update."""
from contextvars import ContextVar
from dataclasses import dataclass,replace
from collections.abc import Mapping
from ..native_rules import native
native_borg_entry_line = native.native_borg_entry_line
from ..replacement.immutable import FrozenMap
from ..continuous_effect_model import ContinuousEffect,ContinuousEffectDuration,ContinuousEffectOrigin,ContinuousObjectIdentity,ContinuousOperation,Layer
from .entry_subtype_grants import commit_entry_effects, entry_clock
from .entry_enchantment_setting import entry_type_setting
from ..object_predicate import ObjectQuerySpec
from ..type_subtype_vocabulary import correlated_subtypes
FIELD='resolution_borg_assimilation'

@dataclass(frozen=True,slots=True)
class BorgEntrySetting:
    source_ref:str
    def __post_init__(self):
        if type(self.source_ref) is not str or not self.source_ref or self.source_ref.startswith('$'):raise ValueError('Assimilation needs its original resolving source')
    def to_dict(self):return {'schema_version':1,'source_ref':self.source_ref}
    @classmethod
    def from_dict(cls,raw):
        if not isinstance(raw,Mapping) or set(raw)!={'schema_version','source_ref'} or type(raw['schema_version']) is not int or raw['schema_version']!=1:raise ValueError('Assimilation entry setting is closed')
        return cls(raw['source_ref'])

def characteristics(characteristics):
    line=str(characteristics.get('type_line') or '').replace(' – ',' — ')
    from ..characteristic_evaluation import type_parts
    types, subtypes, _ = type_parts(line)
    retained = correlated_subtypes(subtypes, types - {"creature", "kindred"})
    return {**characteristics,'type_line':native_borg_entry_line(line,sorted(retained))}

def plan_entry(plan,setting):
    if not isinstance(setting,BorgEntrySetting) or plan.origin!='exile' or not plan.card.is_card_object:raise ValueError('Assimilation requires an exiled physical card')
    if plan.destination!='battlefield':return plan
    event=plan.prepared_replacement.event
    if entry_type_setting(event) is not None:raise ValueError('Assimilation entry is already bound')
    payload=FrozenMap({**event.payload,FIELD:setting.to_dict()})
    return replace(plan,prepared_replacement=replace(plan.prepared_replacement,event=replace(event,payload=payload)))

@dataclass(frozen=True, slots=True)
class LibraryBorgEntrySetting:
    """Type rider for just the selected incarnation of a revealed creature."""

    source_ref: str
    stack_id: str
    controller: str
    supplier: str
    object_id: str
    logical_object_id: str
    ref: str

    def __post_init__(self):
        from .borg_assimilation import incarnation_counter

        incarnation_counter(self.object_id, self.logical_object_id)
        if (self.supplier == self.controller or any(
            type(value) is not str or not value or value.startswith("$")
            for value in (self.source_ref, self.stack_id, self.controller, self.supplier, self.ref)
        )):
            raise ValueError("A library entry requires the resolving spell and its opposing supplier")

    def to_dict(self):
        return {
            "schema_version": 2, "source_ref": self.source_ref, "stack_id": self.stack_id,
            "controller": self.controller, "supplier": self.supplier, "object_id": self.object_id,
            "logical_object_id": self.logical_object_id, "ref": self.ref,
        }


# The serialized choice holds the receipt. This short-lived binding is only for
# synchronous planning and commitment of the validated move, never for resume.
_library_move = ContextVar("library_borg_move", default=None)


def plan_library_entry(plan, setting):
    active = _library_move.get()
    card = plan.card
    prepared = plan.prepared_replacement
    if (active is None or setting is not active[0] or card is not active[1] or prepared is not active[2]
            or plan.origin != "library" or plan.requested_destination != "battlefield"
            or plan.library_face_down_entry or card.zone != "library" or not card.is_card_object or card.is_token
            or (card.object_id, card.logical_object_id, card.ref, card.owner) != (
                setting.object_id, setting.logical_object_id, setting.ref, setting.supplier)
            or prepared.destination_controller != setting.controller):
        raise ValueError("Library assimilation lost its prepared source or selected card")
    if plan.destination != "battlefield":
        return plan
    event = prepared.event
    if event is None or entry_type_setting(event) is not None or "resolution_entry_artifact" in event.payload:
        raise ValueError("Library assimilation cannot stack conflicting entry settings")
    payload = FrozenMap({**event.payload, FIELD: setting.to_dict()})
    return replace(plan, prepared_replacement=replace(prepared, event=replace(event, payload=payload)))


def library_entry_setting(event):
    from ..replacement.immutable import immutable_fingerprint

    active = _library_move.get()
    if active is None:
        raise ValueError("A library entry setting cannot authorize a movement")
    setting, _, prepared, _ = active
    if (event.event_id != prepared.event.event_id or event.kind != "zone.change"
            or event.payload.get("origin") != "library" or event.payload.get("destination") != "battlefield"
            or event.payload.get("logical_object_id") != setting.logical_object_id
            or event.payload.get("object_ref") != setting.ref or event.payload.get("owner") != setting.supplier
            or event.affected_object is None or event.affected_object.object_id != setting.object_id
            or event.affected_object.owner != setting.supplier or event.payload.get("object_kind") != "card"
            or immutable_fingerprint(event.payload[FIELD]) != immutable_fingerprint(setting.to_dict())):
        raise ValueError("Library entry event does not match the selected incarnation")
    return setting


def commit_library_assimilation(host, card, intent, replacement_selections):
    """Prepare both riders before replacements and let the ordinary move own the transaction."""
    from ..errors import GameRuleError
    from ..permanent_transform import physical_entry_plan
    from ..semantic_runtime.entry_admission import creature_card_entry_is_prohibited
    from ..semantic_runtime.zone_replacements import prepare_zone_change_replacement
    from ..stack_resolution import live_resolution_item
    from ..zone_transition_model import prepare_move_entry_characteristics
    from ..zone_transitions import ZoneTransitionOwner
    from .borg_assimilation import require_revealed_entry_card

    try:
        require_revealed_entry_card(host, card, intent)
        item = live_resolution_item(host, intent.receipt.stack_ref)
        if (item.kind not in {"spell", "spell_copy"} or item.controller != intent.actor or item.targets
                or item.context.get("currently_resolving") is not True):
            raise ValueError("Expected a resolving untargeted spell or copy")
        setting = LibraryBorgEntrySetting(
            item.ref, item.stack_id, item.controller, intent.supplier,
            card.object_id, card.logical_object_id, card.ref,
        )
    except (ValueError, TypeError, KeyError) as exc:
        raise GameRuleError("The revealed creature or its resolving authority changed") from exc
    if creature_card_entry_is_prohibited(host, card):
        if replacement_selections:
            raise GameRuleError("A prohibited entry cannot consume replacement choices")
        return ""
    arrival = physical_entry_plan(host, card, None)
    if arrival.destination != "battlefield":
        raise GameRuleError("The revealed card has no legal creature entry face")
    projected, _ = prepare_move_entry_characteristics(
        host, card, arrival.face, False, "battlefield", cloaked=False, meld_entry=None, type_setting=setting,
    )
    # Allow ReplacementChoiceRequired to suspend the original first intent.
    prepared = prepare_zone_change_replacement(
        host, card, "battlefield", destination_controller=intent.actor,
        entry_characteristics=projected, effect_entry_counters=intent.effect_entry_counters,
        transition_kind=intent.transition_kind, selections=replacement_selections, error_type=GameRuleError,
    )
    token = _library_move.set((setting, card, prepared, host))
    try:
        moved = ZoneTransitionOwner(host).move_card(
            card.object_id, "battlefield", controller=intent.actor, putting_player=intent.actor,
            reason=intent.reason, semantic_events=True, enter_face=arrival.face,
            transition_kind=intent.transition_kind, prepared_replacement=prepared,
            resolution_entry_enchantment=setting,
        )
    finally:
        _library_move.reset(token)
    return moved.ref if moved.zone == "battlefield" else ""


def graveyard_entry_inputs(source, actor, cards):
    """Attach both CR 701.72b riders to the same simultaneous graveyard entry proposal."""
    from ..entry_results import EntryCharacteristicAddition
    from ..semantic_runtime.borg_return_intent import assimilation_counter

    addition = EntryCharacteristicAddition(source, (), (), prospective=True, assimilate=True)
    counters = (assimilation_counter(actor, source.stack_ref),)
    return {
        "entry_characteristic_additions": {card.object_id: addition for card in cards},
        "effect_entry_counters": {card.object_id: counters for card in cards},
    }


def borg_type_operations():
    return (
        ContinuousOperation('add_types', ('Artifact', 'Creature'), field='card_types'),
        ContinuousOperation('set_creature_subtypes', ('borg',)),
    )


def _borg_type_effect(card, *, effect_id, source_ref, timestamp):
    return ContinuousEffect(
        effect_id=effect_id,
        source_id=source_ref,
        layer=Layer.TYPE,
        sublayer='4',
        timestamp=timestamp,
        operations=borg_type_operations(),
        origin=ContinuousEffectOrigin.RESOLUTION,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        applies=ObjectQuerySpec(zones=('battlefield',)),
        locked_objects=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
    )


def commit_graveyard_entries(host, source, cards):
    """Use the reserved batch timestamp with one zone-object lock per surviving entrant."""
    from ..continuous_effect_state import _component_timestamp, commit_continuous_effect

    effects = tuple(
        _borg_type_effect(
            card,
            effect_id=f"assimilation:{source.stack_ref}:{card.logical_object_id}",
            source_ref=source.stack_ref,
            timestamp=entry_clock(host, card),
        )
        for card in cards
    )
    journal = host.state.continuous_effects
    ids = {effect.effect_id for effect in effects}
    if (not effects or len(ids) != len(effects) or journal is None
            or any(effect.effect_id in ids for effect in journal)):
        raise ValueError("Assimilation requires distinct battlefield entry identities")
    stamp = _component_timestamp(host, source, cards, ContinuousEffectDuration.ZONE_OBJECT)
    for effect in effects:
        commit_continuous_effect(host.state, replace(effect, timestamp=stamp))


def _commit_borg_type_effect(host, card, *, effect_id, source_ref):
    effect = _borg_type_effect(
        card, effect_id=effect_id, source_ref=source_ref, timestamp=entry_clock(host, card) + 1,
    )
    commit_entry_effects(host, (effect,))
    return effect


def commit_entry(host,card,event):
    setting = entry_type_setting(event)
    if isinstance(setting, LibraryBorgEntrySetting):
        from .borg_assimilation import incarnation_counter

        _, chosen, _, owner = _library_move.get()
        if (host is not owner or card is not chosen or card.zone != "battlefield"
                or card.object_id != setting.object_id or card.owner != setting.supplier
                or card.zone_change_counter != incarnation_counter(setting.object_id, setting.logical_object_id) + 1):
            raise ValueError("Library rider requires the resulting battlefield incarnation")
    elif not isinstance(setting, BorgEntrySetting):
        return
    _commit_borg_type_effect(
        host,
        card,
        effect_id=f'assimilation:{setting.source_ref}:{card.logical_object_id}',
        source_ref=setting.source_ref,
    )


def commit_permanent_type_change(host, card, source_ref):
    """Apply CR 701.72a Layer 4 Borg artifact creature type change in place."""
    setting = BorgEntrySetting(source_ref)
    clock = entry_clock(host, card)
    return _commit_borg_type_effect(
        host,
        card,
        effect_id=f'assimilation:permanent:{setting.source_ref}:{card.logical_object_id}:{clock + 1}',
        source_ref=setting.source_ref,
    )
