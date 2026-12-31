from __future__ import annotations

"""Principal-private selection and sequential Manifest entry continuation."""

from dataclasses import dataclass

from ..manifest import (
    MANIFEST_AURA_VERSION, MANIFEST_AURA_RESULT,
    MANIFEST_ATTACHMENT_RESULT, MANIFEST_ATTACHMENT_VERSION, MANIFEST_CAPABILITY, MANIFEST_COUNTERS_CAPABILITY,
    MANIFEST_COUNTERS_FIELD, MANIFEST_COUNTERS_OPERATION,
)
from ..replacement.immutable import FrozenMap
from ..rules.manifest_shapes import SHUFFLED_PILE, validate_manifest_instruction
from ..semantic_runtime.domain_intent import DomainEffectIntent
from ..semantic_runtime.intents import PlaceCountersIntent, RevealLibraryCardsIntent
from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent, ZoneMoveIntent
from .model import (
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
)
from .model import automatic_preparation, intent_completion, requested_preparation


def _order_scope(host, item, pointer, remaining, destination, note, batch, effects):
    from ..replacement.immutable import immutable_fingerprint

    return immutable_fingerprint({
        "turn": host.state.turn_sequence, "program": item.semantic_key, "pointer": pointer,
        "remaining": remaining, "destination": destination, "note": note,
        "batch": batch.to_dict(), "effects": [effect.to_dict() for effect in effects],
    })


def commit_shuffled_pile(host, effect, *, pointer, remaining, destination, note, restored=None, selection=None):
    """Suspend only the unresolved suffix. Never repeat exile or advance past a waiting member."""
    from ..errors import GameRuleError
    from ..manifest import ManifestExileBatch, ManifestOrderRequired, PILE_ORDER
    from ..replacement.immutable import immutable_fingerprint
    from ..replacement_decisions import issue_replacement_order_choice

    payload = dict(effect)
    stack = payload.pop("_pile_stack", None)
    source = payload.pop("_pile_source", None)
    pending = payload.pop(PILE_ORDER, None)
    batch = ManifestExileBatch(stack, payload.get("player"), source)
    validate_manifest_instruction(payload, batch.actor, resolved=True)
    item = batch.resolving_item(host)
    if restored is not None:
        if (not isinstance(pending, dict) or restored.stack_ref != stack
                or pending.get("scope") != _order_scope(
                    host, item, pointer, remaining, destination, note, restored.batch, restored.effects)):
            raise GameRuleError("Shuffled manifest replacement changed its event or parent")
    elif pending is not None:
        raise GameRuleError("Only the original replacement order can resume a shuffled pile")
    try:
        batch.resolve(host, pending=pending, selection=selection)
    except ManifestOrderRequired as paused:
        required = paused.required
        checkpoint = {
            **paused.checkpoint, "origin": [stack, batch.actor, source],
            "scope": _order_scope(host, item, pointer, remaining, destination, note, required.batch, required.effects),
        }
        item.context[PILE_ORDER] = immutable_fingerprint(checkpoint)
        issue_replacement_order_choice(
            host, item=item, effect={**effect, PILE_ORDER: checkpoint}, remaining=remaining,
            destination=destination, note=note, instruction_pointer=pointer, required=required,
        )
        return False
    return True


def resume_shuffled_pile(host, item, restored, effect, selection):
    from ..errors import GameRuleError
    from ..manifest import PILE_ORDER

    if PILE_ORDER not in effect and PILE_ORDER not in item.context:
        return False
    if (effect.get("op") != "manifest_card" or effect.get("mode") != SHUFFLED_PILE
            or effect.get("_pile_stack") != item.ref or effect.get("player") != item.controller):
        raise GameRuleError("Shuffled manifest replacement lost its resolving instruction")
    remaining = restored.thaw_remaining()
    if commit_shuffled_pile(host, effect, pointer=restored.instruction_pointer, remaining=remaining,
                            destination=restored.destination, note=restored.note, restored=restored, selection=selection):
        host._continue_resolution(
            stack_ref=item.ref, effects=remaining, destination=restored.destination, note=restored.note,
            instruction_pointer=restored.instruction_pointer + 1,
        )
    return True


def commit_manifest_dread(host, effect):
    """Emit the Dread event after its last movement."""
    if effect.get("op") == "manifest_card" and effect.get("mode") == "dread":
        host._dispatch_semantic_event("player.manifests_dread", {"player": effect["player"]})


def manifest_dread_entry_is_prohibited(host, actor, effect):
    if effect.get("op") != "manifest_card" or effect.get("mode") != "dread":
        return False
    from ..semantic_runtime.entry_admission import creature_card_entry_is_prohibited

    library = host.state.players[actor].zones["library"]
    return bool(library and creature_card_entry_is_prohibited(host, host.state.cards[library[-1]], face_down=True))


def _unmanifested_cards(actor, refs, reason):
    return MoveObjectsSimultaneouslyIntent(
        actor=actor, object_refs=refs, expected_zones=("library",), destination="graveyard",
        reason=reason or "Manifest dread", owned_only=True,
    )


def _manifest_intent(ref, incarnation, actor, reason, *, cloaked=False, origin='library'):
    return ZoneMoveIntent(actor=actor, object_ref=ref, expected_zones=(origin,),
        destination='battlefield', new_controller=actor, reason=reason, owned_only=origin == 'hand',
        expected_zone_change_counter=int(incarnation.rsplit('@', 1)[1]), manifest_entry=not cloaked, cloak_entry=cloaked)


def _manifest_result_incarnation(row, intent):
    object_id = row.logical_object_id.rpartition("@")[0]
    return f"{object_id}@{intent.expected_zone_change_counter + 1}"


def _manifest_counter_effects(effect, row, intent):
    if MANIFEST_COUNTERS_FIELD not in effect or effect[MANIFEST_COUNTERS_FIELD]["count"] == 0:
        return ()
    return (FrozenMap({
        "op": MANIFEST_COUNTERS_OPERATION, "player": intent.actor,
        "card": row.ref, "incarnation": _manifest_result_incarnation(row, intent),
        "count": effect[MANIFEST_COUNTERS_FIELD]["count"],
    }),)


def _manifest_aura_intents(context, rows):
    source = context.source_logical_object_id
    if source is not None:
        original, _, counter = source.rpartition("@") if type(source) is str else ("", "", "")
        if not original or not counter.isdecimal():
            raise SemanticChoiceError("Manifest Aura source incarnation is malformed")
        yield DomainEffectIntent(actor=context.actor, operation="attach", reason=context.stack_label,
            effect=FrozenMap({"op": "attach", "source": original, "attachment_kind": "aura",
                              MANIFEST_AURA_RESULT: {"source": source}}))
    if rows:
        row, = rows
        move = _manifest_intent(row.ref, row.logical_object_id, context.actor, context.stack_label)
        yield move
        if source is not None:
            yield DomainEffectIntent(actor=context.actor, operation="attach", reason=context.stack_label,
                effect=FrozenMap({"op": "attach", "source": original, "attachment_kind": "aura",
                                  "target": row.logical_object_id.rpartition("@")[0],
                                  MANIFEST_AURA_RESULT: {"source": source,
                                                         "target": _manifest_result_incarnation(row, move)}}))
def _manifest_prefix(query, actor, count, *, checkpoint=None):
    """Use the same ordered prefix check before disclosure and resumed moves."""
    refs = tuple(query.library_refs(actor, top_first=True)[:count])
    if (any(type(ref) is not str or not ref for ref in refs) or len(set(refs)) != len(refs)):
        raise SemanticChoiceError("Manifest library snapshot is unavailable or inconsistent")
    if checkpoint is not None and refs != checkpoint:
        raise SemanticChoiceError("Manifest looked-at library incarnations changed")
    rows = tuple(query.object(ref, zones=("library",)) for ref in refs)
    if (any(row is None or row.ref != ref or getattr(row, "owner", actor) != actor
                   or getattr(row, "zone", "library") != "library"
                   or type(row.logical_object_id) is not str
                   or not row.logical_object_id.rpartition("@")[0]
                   or not row.logical_object_id.rpartition("@")[2].isdecimal()
                   for ref, row in zip(refs, rows, strict=True))
            or len({row.logical_object_id for row in rows}) != len(rows)):
        raise SemanticChoiceError("Manifest library snapshot is unavailable or inconsistent")
    return refs, rows


def _prepare_top_cards(effect, context):
    payload = dict(effect)
    entries = payload.pop("_manifest_top_entries", None)
    try:
        validate_manifest_instruction(payload, context.actor, resolved=True)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    count = payload.get("count", 2)
    if "_manifest_top_entries" not in effect:
        _, rows = _manifest_prefix(context.query, context.actor, count)
        entries = tuple((row.ref, row.logical_object_id) for row in rows)
    if (not isinstance(entries, (list, tuple)) or len(entries) > count
            or any(not isinstance(entry, (list, tuple)) or len(entry) != 2
                   or any(type(value) is not str or not value for value in entry)
                   or not entry[1].rpartition("@")[0] or not entry[1].rpartition("@")[2].isdecimal()
                   for entry in entries)
            or len(entries) != len({entry[0] for entry in entries})):
        raise SemanticChoiceError("Manifest needs the original ordered top library cards")
    moves = tuple(_manifest_intent(ref, identity, context.actor, context.stack_label) for ref, identity in entries)
    return automatic_preparation(
        continuation_effect=FrozenMap({**payload, "_manifest_top_entries": entries}),
        intents=moves,
        reason="Manifest the original top library cards in order.",
    )


def _prepare_hand_manifest(effect, context):
    if context.actor != context.stack_controller:
        raise SemanticChoiceError("Manifest from hand requires its resolving controller")
    rows = tuple(sorted(context.query.objects(zones=("hand",), owner=context.actor), key=lambda row: row.ref))
    if not rows:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="An empty hand has no card to manifest.",
        )
    refs = tuple(row.ref for row in rows)
    return requested_preparation(
        prompt="Choose a card from your hand to manifest.",
        choice=ObjectChoice(
            field_name="card",
            legal_refs=refs,
            zones=("hand",),
            visibility="actor_private",
        ),
        public_context=FrozenMap({"stack": context.stack_ref, "objects": [
            {"id": row.ref, "name": row.printed_name} for row in rows
        ]}),
        continuation_effect=FrozenMap({
            **effect, "_choice_actor": context.actor, "_looked_refs": refs,
            "_looked_incarnations": tuple(row.logical_object_id for row in rows),
        }),
    )


def _complete_hand_manifest(continuation, response, query):
    effect = continuation.effect
    if "_manifest_top_entries" in effect:
        raise SemanticChoiceError("Hand manifest continuation cannot carry library entries")
    actor = effect["_choice_actor"]
    refs = tuple(effect["_looked_refs"])
    submitted = response.get("card")
    if isinstance(submitted, (list, tuple)) and len(submitted) == 1:
        submitted = submitted[0]
    if actor != effect["player"] or submitted not in refs:
        raise SemanticChoiceError("Manifest selection requires one original card from your hand")
    selected = query.object(submitted, zones=("hand",))
    incarnations = tuple(effect["_looked_incarnations"])
    index = refs.index(submitted)
    if (selected is None or selected.owner != actor or index >= len(incarnations)
            or selected.logical_object_id != incarnations[index]):
        raise SemanticChoiceError("The selected hand incarnation changed")
    try:
        entered = _manifest_intent(selected.ref, selected.logical_object_id, actor,
                                   continuation.note or "Manifest from hand", origin="hand")
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    return intent_completion(intent=entered)


@dataclass(frozen=True, slots=True)
class ManifestChoiceHandler:
    operation: str = 'manifest_card'
    handler_id: str = 'choice.manifest.controller.v1'
    schema_version: int = 1
    rule_references: tuple[str, ...] = ('CR 701.40', 'CR 701.62a', 'CR 708.2', 'CR 708.5')
    capability_dependencies: tuple[str, ...] = (MANIFEST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        'player', 'mode', '_choice_actor', '_looked_refs', '_looked_incarnations',
        MANIFEST_ATTACHMENT_VERSION, '_equipment_incarnation', MANIFEST_COUNTERS_FIELD, '_manifest_top_entries',
        MANIFEST_AURA_VERSION, '_pile_stack', '_pile_source',
    )
    private_data: tuple[str, ...] = ('actor top library and selected hand identities', 'shuffled pile origins')
    projected_fields: tuple[str, ...] = ('prompt', 'objects', 'legal_actions.choice_schema.legal_refs')
    mutation_path: tuple[str, ...] = (
        'RevealLibraryCardsIntent', 'ZoneMoveIntent manifested entry then remainder graveyard',
        'ManifestExileBatch simultaneous exile and ordered entries',
    )
    replay_fixture: str = 'manifest-controller-private-choice'
    test_modules: tuple[str, ...] = ('tests.test_manifest',)

    def prepare(self, effect, context):
        from ..rules.manifest_shapes import DEATH_COUNT

        if effect.get("mode") in {"top_two", DEATH_COUNT}:
            return _prepare_top_cards(effect, context)
        try:
            attaches = validate_manifest_instruction(effect, context.actor, resolved=True)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if effect["mode"] == SHUFFLED_PILE:
            if context.stack_controller != context.actor or not context.source_logical_object_id:
                raise SemanticChoiceError("Shuffled manifest requires the resolving source and controller")
            return automatic_preparation(
                continuation_effect=FrozenMap({**effect, "_pile_stack": context.stack_ref,
                                               "_pile_source": context.source_logical_object_id}),
                reason="Exile, shuffle and manifest the committed pile.",
            )
        if effect["mode"] == "hand":
            return _prepare_hand_manifest(effect, context)
        refs, rows = _manifest_prefix(context.query, context.actor, 2 if effect['mode'] == 'dread' else 1)
        if MANIFEST_AURA_VERSION in effect:
            rows = tuple(context.query.object(ref, zones=("library",)) for ref in refs)
            if any(row is None for row in rows):
                raise SemanticChoiceError("Manifest Aura library snapshot is unavailable")
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intents=tuple(_manifest_aura_intents(context, rows)),
                reason="Manifest the top card and attach the original Aura.",
            )
        if not refs:
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                reason='empty library manifests no card',
            )
        if effect['mode'] == 'top':
            row, = rows
            move = _manifest_intent(row.ref, row.logical_object_id, context.actor, context.stack_label)
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intent=move,
                reason='manifest the original top library card',
                prepend_effects=_manifest_counter_effects(effect, row, move),
            )
        look = RevealLibraryCardsIntent(actor=context.actor, player=context.actor,
            viewer=context.actor, refs_top_first=refs, reason=context.stack_label)
        if getattr(context.query, "manifest_dread_entry_prohibited", False):
            return automatic_preparation(
                continuation_effect=FrozenMap(effect),
                intents=(look, _unmanifested_cards(context.actor, refs, context.stack_label)),
                reason="Put the original unmanifested cards into the graveyard.",
            )
        choice = ObjectChoice(
            field_name='card',
            legal_refs=refs,
            zones=('library',),
            visibility='actor_private',
        )
        return requested_preparation(
            prompt='Choose a card to manifest.',
            choice=choice,
            public_context=FrozenMap({'stack': context.stack_ref, 'objects': [
                {'id': row.ref, 'name': row.printed_name} for row in rows]}),
            continuation_effect=FrozenMap({**dict(effect), '_choice_actor': context.actor,
                '_looked_refs': refs, '_looked_incarnations': [row.logical_object_id for row in rows],
                **({'_equipment_incarnation': context.source_logical_object_id} if attaches else {})}),
            preparation_intents=(look,),
        )

    def complete(self, continuation, response, query):
        effect = continuation.effect
        if effect.get("mode") == "hand":
            return _complete_hand_manifest(continuation, response, query)
        actor = effect.get('_choice_actor')
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Manifest dread lost its player")
        fields = {'_choice_actor', '_looked_refs', '_looked_incarnations', '_equipment_incarnation'}
        try:
            validate_manifest_instruction(
                {key: value for key, value in effect.items() if key not in fields}, actor, resolved=True,
            )
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        if not all(isinstance(effect.get(key), (tuple, list))
                   for key in ('_looked_refs', '_looked_incarnations')):
            raise SemanticChoiceError("Manifest dread lost its original private choice")
        refs = tuple(effect['_looked_refs'])
        if (effect.get("mode") != "dread" or not 1 <= len(refs) <= 2
                or ('_equipment_incarnation' in effect) != (MANIFEST_ATTACHMENT_VERSION in effect)):
            raise SemanticChoiceError("Manifest dread lost its original private choice")
        submitted = response.get('card')
        if isinstance(submitted, (list, tuple)) and len(submitted) == 1:
            submitted = submitted[0]
        if submitted not in refs:
            raise SemanticChoiceError('Manifest selection must be one original looked-at card')
        _, rows = _manifest_prefix(query, actor, 2, checkpoint=refs)
        if tuple(row.logical_object_id for row in rows) != tuple(effect['_looked_incarnations']):
            raise SemanticChoiceError('Manifest looked-at library incarnations changed')
        chosen = next(row for row in rows if row.ref == submitted)
        remainder = tuple(row for row in rows if row.ref != submitted)
        attaches = MANIFEST_ATTACHMENT_VERSION in effect
        counters = MANIFEST_COUNTERS_FIELD in effect
        reason = continuation.note or ("Manifest dread" if attaches or counters else "")
        if getattr(query, "manifest_dread_entry_prohibited", False):
            return intent_completion(intent=_unmanifested_cards(actor, refs, reason))
        entered = _manifest_intent(chosen.ref, chosen.logical_object_id, actor, reason)
        moves = (entered,
            *(ZoneMoveIntent(actor=actor, object_ref=row.ref, expected_zones=('library',), destination='graveyard',
                reason=reason, expected_zone_change_counter=int(row.logical_object_id.rsplit('@', 1)[1]))
                for row in remainder))
        if not attaches and not counters:
            return SemanticChoiceCompletion(intents=moves)
        if counters:
            return SemanticChoiceCompletion(intents=moves, prepend_effects=_manifest_counter_effects(effect, chosen, entered))
        if '_equipment_incarnation' not in effect:
            raise SemanticChoiceError("Manifest attachment lost its source binding")
        source = effect['_equipment_incarnation']
        if source is None:
            return SemanticChoiceCompletion(intents=moves)
        source_id, _, counter = source.rpartition("@") if type(source) is str else ("", "", "")
        if not source_id or not counter.isdecimal():
            raise SemanticChoiceError("Manifest attachment source incarnation is malformed")
        target_id = chosen.logical_object_id.rpartition("@")[0]
        return SemanticChoiceCompletion(intents=(*moves, DomainEffectIntent(
            actor=actor, operation="attach", reason=reason, effect=FrozenMap({
                "op": "attach", "attachment_kind": "equipment", "source": source_id,
                "target": target_id, MANIFEST_ATTACHMENT_RESULT: {
                    "source": source, "target": _manifest_result_incarnation(chosen, entered),
                },
            }),
        )))


@dataclass(frozen=True, slots=True)
class ManifestCounterResultHandler:
    operation: str = MANIFEST_COUNTERS_OPERATION
    handler_id: str = "choice.manifest.result-counters.v1"
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.6", "608.2c", "701.40a", "701.62a")
    capability_dependencies: tuple[str, ...] = (MANIFEST_COUNTERS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("player", "card", "incarnation", "count")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("PlaceCountersIntent",)
    replay_fixture: str = "manifest-result-counters"
    test_modules: tuple[str, ...] = ("tests.test_manifest",)

    def prepare(self, effect, context):
        if (set(effect) != {"op", "player", "card", "incarnation", "count"}
                or effect["op"] != self.operation or effect["player"] != context.actor
                or any(type(effect[key]) is not str or not effect[key] for key in ("card", "incarnation"))
                or not effect["incarnation"].rpartition("@")[0]
                or not effect["incarnation"].rpartition("@")[2].isdecimal()
                or type(effect["count"]) is not int or effect["count"] <= 0):
            raise SemanticChoiceError("Manifest counter result requires its committed subject and count")
        row = context.query.object(effect["card"], zones=("battlefield",))
        intent = () if row is None or row.logical_object_id != effect["incarnation"] or row.phased_out else (
            PlaceCountersIntent(actor=context.actor, object_refs=(row.ref,), counter_name="+1/+1",
                                amount=effect["count"], reason=context.stack_label, source_ref=context.source_ref),
        )
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=intent,
            reason="Apply counters to the committed Manifest result.",
        )

    def complete(self, continuation, response, query):
        raise SemanticChoiceError("The Manifest counter result requires no player choice")


MANIFEST_CHOICE_HANDLERS = (ManifestChoiceHandler(), ManifestCounterResultHandler())
