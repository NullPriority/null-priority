import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune import day_night as day
from quorune import permanent_transform as transform
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.defined_token_faces import DEFINED_TOKEN_FACES_FIELD, incubator_definition
from quorune.errors import GameRuleError
from quorune.library_order_model import fixed_shuffle_effect
from quorune.library_search_model import repeat_plains_search_leaf
from quorune.rules.composition_faces import prepare_composition_transform
from quorune.rules.transform_capability_shapes import OPTIONAL_SOURCE_TRANSFORM_VERSION
from quorune.selection import searching, targeted_search_round as rounds


class TransformTests(unittest.TestCase):
    def test_incoming_before_publication(self):
        from contextlib import ExitStack
        card = NS(object_id="a", zone="graveyard", phased_out=False)
        host = NS(state=NS(cards={"a": card}, day_night=None),
                  semantics=NS(programs_for_event=lambda _: (NS(key="key", active_zone="graveyard", provenance={}),)),
                  _log=lambda *args, **kw: None, _semantic_event_sources=lambda **kw: ())
        events = []
        host._dispatch_semantic_event = lambda *args, **kw: events.append("event")
        result = transform.PermanentTransformResult("a", "ref", "a@1", "F", "B", 1, "A")
        with ExitStack() as stack:
            def stub(path, **kw):
                return stack.enter_context(patch("quorune." + path, **kw))

            stub("permanent_transform._prepared_transform_faces", return_value=("F", "B"))
            stub("permanent_transform._commit_transform_faces", return_value=result)
            stub("rules.transform_opponent_designation.opponent_subject", return_value="choice")
            stub("transform_timestamp_order.select_transform_timestamp_cards", return_value=())
            stub("transform_timestamp_order.selected_transform_opponents", return_value={"a": ("choice", "B")})
            stub("rules.transform_opponent_designation.commit_opponent_designation",
                 side_effect=lambda *args: events.append("commit"))
            stub("characteristic_read_frames.invalidate_characteristic_reads",
                 side_effect=lambda *args: events.append("invalidate"))
            stub("soulbond_state.reconcile_soulbond_pairs")
            transform.commit_transform_batch(host, (card,), reason="resolve", day_night_instruction=False,
                                             expected_transform_counts={"a": 0}, trigger_batch=[], conversion=True)
            self.assertEqual(events, ["commit", "invalidate", "event"])

    def test_bound_waves(self):
        for designation, mode in (("night", day.DayNightBoundMode.DAYBOUND),
                                  ("day", day.DayNightBoundMode.NIGHTBOUND)):
            host = NS(state=NS(day_night=designation))
            first, granted = NS(card_ref="first"), NS(card_ref="granted")
            waves = [(((first, mode),), {mode}), (((granted, mode),), {mode}), ((), set())]
            with patch.object(day, "_bound_permanents", side_effect=waves), patch.object(
                    day, "commit_transform_batch", side_effect=lambda _, cards, **kw: tuple(cards)):
                self.assertEqual(day.synchronize_day_night(host, reason="grant"),
                                 (designation, ("first", "granted")))
            with patch.object(day, "_bound_permanents", return_value=waves[0]), patch.object(
                    day, "commit_transform_batch", return_value=()) as batch:
                self.assertEqual(day.synchronize_day_night(host, reason="blocked"), (designation, ()))
                batch.assert_called_once()

    def test_copy_entry(self):
        definition = incubator_definition()
        card = NS(zone="stack", face_down=False, is_token=True,
                  annotations={"copy_overrides": {DEFINED_TOKEN_FACES_FIELD: definition.to_dict()}})
        self.assertEqual(transform.physical_entry_plan(None, card, definition.back.name).destination,
                         "battlefield")
        self.assertIsNone(transform.physical_entry_plan(None, card, "other").destination)
        for kind in ("Instant", "Sorcery"):
            with patch("quorune.defined_token_faces.DefinedTransformingToken.from_dict",
                       return_value=NS(front=definition.front, back=NS(name="Reverse", type_line=kind))):
                self.assertEqual(transform.physical_entry_plan(None, card, "Reverse").destination,
                                 "graveyard")
            self.assertEqual(card.zone, "stack")

    def test_repair277_transform_TransformTests_prohibition(self):
        root = NS(zone="battlefield", phased_out=False, face_down=False, object_id="a",
                  logical_object_id="a@1", annotations={}, permanent_composition=object(), transform_count=1)
        host = NS(state=NS(cards={"a": root}))
        for key in ("one", "two"):
            transform.set_transform_prohibition(root, effect_id=key, active=True)
        transform.set_transform_prohibition(root, effect_id="one", active=False)
        self.assertIsNone(prepare_composition_transform(
            host, ContinuousObjectIdentity("a", "a@1"), expected_transform_count=1))
        self.assertEqual(transform._transform_prohibitions(root), ("two",))
        root.logical_object_id = "a@2"
        self.assertEqual(transform._transform_prohibitions(root), ())

    def test_optional_incarnation(self):
        def wrapper(player, ref, count):
            return {"schema_version": OPTIONAL_SOURCE_TRANSFORM_VERSION,
                    "op": "offer_optional_effect", "player": player,
                    "effects": [{"op": "transform", "card": ref, "expected_transform_count": count}]}

        item = NS(controller="A", source_object_id="a", context={"source_logical_object_id": "a@1"})
        card = NS(ref="same", logical_object_id="a@2")
        host = NS(state=NS(cards={"a": card}))
        args = host, item, wrapper("$controller", "$source.zone_object", "$source.transform_count"), wrapper("A", "same", 0)
        with patch.object(transform, "_prepared_transform_faces", return_value=("Front", "Back")) as prepare:
            self.assertIsNone(transform.prepare_optional_source_transform(*args))
            prepare.assert_not_called()
            card.logical_object_id = "a@1"
            self.assertEqual(transform.prepare_optional_source_transform(*args)["player"], "A")

    def test_restricted_repeat(self):
        item = NS(context={}, controller="A")
        args = None, item, "A", repeat_plains_search_leaf(2), [fixed_shuffle_effect("A")]
        with patch.object(searching, "library_search_constraint", return_value=NS(top_count=3)):
            with self.assertRaises(GameRuleError):
                searching._repeat_inspection(*args)
            self.assertEqual(item.context, {})
            item.context["repeat_plains_inspection"] = {"committed": True, "identities": []}
            self.assertEqual(searching._repeat_inspection(*args)["identities"], [])

    def test_inspection_authority(self):
        data = {rounds._WINDOWS: {"B": [], "C": []}, rounds._AUTHORITY: {"B": {}, "C": {}}}
        decision = NS(continuation=dict(data))
        rounds.validate_inspection(decision, data)
        del decision.continuation[rounds._AUTHORITY]
        with self.assertRaises(GameRuleError):
            rounds.validate_inspection(decision, data)
        decision.continuation[rounds.ROUND_FIELD] = {}
        rounds.validate_inspection(decision, data)
