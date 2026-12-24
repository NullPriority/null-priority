"""Independent trigger, incarnation, and printed box checks."""
from dataclasses import replace
from hashlib import sha256
from types import SimpleNamespace as Row
import unittest

from quorune.semantic_choices.attacking_tokens import MyriadTokenDestinationChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.rules.mutate_resolution import _redirect_spell_effects
from quorune import continuous_effect_state as journal


class CopyRepairs(unittest.TestCase):
    def test_myriad_trigger_isolation(self):
        handler = MyriadTokenDestinationChoiceHandler()
        query = Row(active_seats=tuple("ABCD"), objects=lambda **kwargs: (),
                    token_creation_preview=lambda: ({"_attacking_group": "C", "quantity": 2},))
        effect = dict(op=handler.operation, player="A", copy_of="attacker",
                      defending_player="B", copy_snapshot={})
        def prepare(ref):
            ctx = Row(actor="A", stack_ref=ref, stack_label="Myriad", query=query)
            return Row(stack_ref=ref, effect=handler.prepare(effect, ctx).continuation_effect)

        first, second = prepare("printed"), prepare("granted")
        decline = {"attacking": {"myriad:C": "decline", "myriad:D": "decline"}}
        create = {"attacking": {"myriad:C": "create", "myriad:D": "decline"}}
        self.assertFalse(handler.complete(first, decline, query).prepend_effects)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(Row(stack_ref="printed", effect=second.effect), create, query)
        stage, = handler.complete(second, create, query).prepend_effects
        ctx = Row(actor="A", stack_ref="printed", stack_label="Myriad", query=query)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(stage, ctx)
        ctx.stack_ref = "granted"
        pending = handler.prepare(stage, ctx).continuation_effect
        self.assertEqual(("myriad:C:0", "myriad:C:1"), tuple(pending["_token_ids"]))
        response = {"attacking": dict.fromkeys(pending["_token_ids"], "C")}
        with self.assertRaises(SemanticChoiceError):
            handler.complete(Row(stack_ref="granted", effect={**pending,
                "_token_ids": tuple(reversed(pending["_token_ids"]))}), response, query)

    def test_merge_redirects_only_current_spell(self):
        source = Row(object_id="spell", logical_object_id="cast")
        root = Row(object_id="root", logical_object_id="present")
        identity = journal.ContinuousObjectIdentity
        effect = journal.ContinuousEffect(
            effect_id="paid", source_id="spell", layer=journal.Layer.ABILITY,
            sublayer="6", timestamp=1, operations=journal._PAID_HASTE_OPERATIONS,
            origin=journal.ContinuousEffectOrigin.RESOLUTION,
            duration=journal.ContinuousEffectDuration.UNTIL_END_OF_TURN,
            applies=journal.ObjectQuerySpec(zones=("battlefield", "stack")),
            locked_objects=(identity("spell", "cast"),))
        stale = replace(effect, effect_id="past", locked_objects=(identity("spell", "old"),))
        state = Row(continuous_effects=[effect, stale])
        _redirect_spell_effects(state, source, root)
        journal.expire_zone_departure_effects(state, source)
        expected = replace(effect, locked_objects=(identity("root", "present"),))
        self.assertEqual([expected, stale], state.continuous_effects)
        self.assertEqual((expected,), journal.active_resolution_effects(state, root))
        root.logical_object_id = "blink"
        self.assertFalse(journal.active_resolution_effects(state, root))

    def test_saga_boxes(self):
        from quorune.carddb import PrintingReference, FrameDescription
        from test_qualified_zone_event_queries import query_record
        source = b"synthetic creature saga"
        base = query_record("")
        record = replace(base, type_line="Enchantment Creature — Saga Beast",
                         power="3", toughness="4", oracle_text="I — Draw a card.\nFlying",
                         raw={"id": "A", "oracle_id": base.oracle_id})
        ref = PrintingReference("A", base.oracle_id, sha256(source).hexdigest())
        frame = FrameDescription(ref, "Saga", printed_stats=("3", "4"), lower_text=("Flying",))
        frame.verify(record, source)
        for change in (dict(printed_stats=("4", "3")), dict(lower_text=()),
                       dict(lower_text=("I — Draw a card.",))):
            with self.assertRaises(ValueError):
                replace(frame, **change).verify(record, source)
