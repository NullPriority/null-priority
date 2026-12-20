from __future__ import annotations

import gzip
import json
import tempfile
import unittest
import copy
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

import jsonschema

from common import keep_all, load_assets, make_session
from quorune.record import (
    event_for_trace,
    inspect_game,
    migrate_v2_game,
    replay_record,
)
from quorune.semantic_runtime import (
    DRAW_INSTRUCTION_MULTIPLIER_HANDLER_ID,
    DRAW_MAXIMUM_HANDLER_ID,
    default_semantic_handler_registry,
    runtime_component_inventory,
)
from quorune.session import CommanderSession


class AuthoritativeCheckpointSerializationTests(unittest.TestCase):
    def test_record_hash_matches_python_encoding_on_native_and_fallback_values(self):
        from hashlib import sha256

        from quorune.native_rules import native
        from quorune.record_trust import _canonical_hash

        ordinary = {"β": ("a\n", -0.0, 1e-7), "a": {"value": True}}
        wide = {**ordinary, "wide_integer": 2**95}
        for fixture in (ordinary, wide):
            expected = json.dumps(fixture, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            self.assertEqual(_canonical_hash(fixture), sha256(expected.encode("utf-8")).hexdigest())
        if native is not None:
            with patch.object(native, "canonical_json_bytes", wraps=native.canonical_json_bytes) as encode:
                _canonical_hash(ordinary)
            encode.assert_called_once_with(ordinary)

    @staticmethod
    def state():
        from quorune.model import CardInstance, GameConfig, GameState

        card = CardInstance('checkpoint-card', 'P-checkpoint', 'custom-token:checkpoint', 'Checkpoint fixture', 'A', 'A', 'battlefield')
        card.annotations['nested'] = {'values': [1, 2]}
        return GameState(
            game_id='checkpoint-fixture', config=GameConfig(seed=1), players={},
            cards={card.object_id: card}, deck_names={}, commander_oracle_ids={},
            turn_order=['A'], current_turn=None, last_normal_turn_player=None,
            annotations={'nested': {'values': [3]}}, action_opportunities={'nested': [4]},
        )

    def test_stock_player_checkpoint_copies_nested_fields_once_and_preserves_wire(self):
        import sys

        from quorune import model
        from quorune.dungeon_catalog import DungeonId
        from quorune.dungeon_progress import DungeonJourney, DungeonRoomRef, DungeonVisit

        player = model.PlayerState("A", "Synthetic player", dungeon_journey=DungeonJourney(completed=1))
        shared = ["private"]
        player.stats = {"first": shared, "second": shared, "tuple": tuple(["value"])}
        player.zones["hand"].append("card-ref")
        player.yield_policy.note = "synthetic"
        with patch.object(model, "_NATIVE_PLAYER_CHECKPOINT", None):
            expected = player.to_dict()
            expected_policy = player.yield_policy.to_dict()

        calls = []

        def observe(frame, event, _):
            if event == "call" and frame.f_code is model.asdict.__code__:
                calls.append(True)

        previous = sys.getprofile()
        try:
            sys.setprofile(observe)
            actual = player.to_dict()
            policy = player.yield_policy.to_dict()
        finally:
            sys.setprofile(previous)
        self.assertEqual(json.dumps(expected), json.dumps(actual))
        self.assertEqual(json.dumps(expected_policy), json.dumps(policy))
        if model._NATIVE_PLAYER_CHECKPOINT is not None:
            self.assertEqual([], calls)
        self.assertNotIn("counters", actual)
        self.assertNotIn("last_upkeep_timestamp", actual)
        self.assertNotIn("attachments", actual)
        self.assertIsNot(actual["stats"]["tuple"], player.stats["tuple"])
        actual["stats"]["first"].append("output-only")
        actual["zones"]["hand"].clear()
        actual["yield_policy"]["note"] = "output-only"
        self.assertEqual(["private"], actual["stats"]["second"])
        self.assertEqual(expected, player.to_dict())

        dungeon = next(iter(DungeonId))
        player.dungeon_journey = DungeonJourney(DungeonVisit(DungeonRoomRef(dungeon, 0), 1))
        with patch.object(model, "_NATIVE_PLAYER_CHECKPOINT", None):
            active_wire = player.to_dict()
        self.assertEqual(json.dumps(active_wire), json.dumps(player.to_dict()))
        self.assertEqual(dungeon.value, active_wire["dungeon_journey"]["active"]["room"]["dungeon"])

    def test_player_checkpoint_keeps_custom_copy_and_serializer_order(self):
        from quorune.model import PlayerState, YieldPolicy

        calls = []
        player = PlayerState("A", "Synthetic player")

        class CopyHook:
            def __deepcopy__(self, memo):
                calls.append("copy")
                return len(calls)

        player.yield_policy.note = CopyHook()
        self.assertEqual(2, player.to_dict()["yield_policy"]["note"])
        self.assertEqual(["copy", "copy"], calls)

        def replaced_serializer(policy):
            calls.append("serialize")
            player.attachments.append("source")
            return {"note": "override"}

        with patch.object(YieldPolicy, "to_dict", replaced_serializer):
            payload = player.to_dict()
        self.assertEqual(["copy", "copy", "copy", "serialize"], calls)
        self.assertEqual(["source"], player.attachments)
        self.assertEqual([], payload["attachments"])
        self.assertEqual({"note": "override"}, payload["yield_policy"])

        with patch.object(PlayerState, "stats", property(lambda _: calls.append("getter") or {"observed": True})):
            self.assertEqual({"observed": True}, player.to_dict()["stats"])
        self.assertEqual(1, calls.count("getter"))

    def test_checkpoint_skips_discarded_event_and_capability_serializers(self):
        from quorune.record import checkpoint_state

        state = self.state()
        def discarded():
            raise AssertionError('discarded transport/log serialization')
        state.events = [SimpleNamespace(to_dict=discarded)]
        state.capabilities = {'raw-credential': SimpleNamespace(to_dict=discarded)}
        payload = checkpoint_state(state)
        self.assertEqual([], payload['events'])
        self.assertEqual({}, payload['capabilities'])

    def test_checkpoint_retains_canonical_payload_hash_and_deep_isolation(self):
        from quorune.model import CardInstance
        from quorune.record import authoritative_state_hash, checkpoint_state

        state = self.state()
        plain_card = CardInstance('plain-card', 'P-plain', 'plain-oracle', 'Plain card', 'A', 'A', 'hand')
        plain_card.counters['+1/+1'] = 1
        state.cards[plain_card.object_id] = plain_card
        state.events = [SimpleNamespace(to_dict=lambda: {'log': {'values': [1]}})]
        state.capabilities = {'raw-credential': SimpleNamespace(to_dict=lambda: {'token': 'raw-credential'})}
        expected = copy.deepcopy(state.to_dict())
        expected['events'] = []
        expected['capabilities'] = {}
        actual = checkpoint_state(state)
        self.assertEqual(expected, actual)
        self.assertEqual(authoritative_state_hash(expected), authoritative_state_hash(state))
        state.seal_journals()
        self.assertEqual(authoritative_state_hash(expected), authoritative_state_hash(state))
        full = state.to_dict()
        self.assertEqual([{'log': {'values': [1]}}], full['events'])
        self.assertEqual({'raw-credential': {'token': 'raw-credential'}}, full['capabilities'])
        actual['cards']['checkpoint-card']['annotations']['nested']['values'].append(5)
        actual['cards']['plain-card']['counters']['+1/+1'] = 2
        actual['annotations']['nested']['values'].append(6)
        actual['action_opportunities']['nested'].append(7)
        self.assertEqual([1, 2], state.cards['checkpoint-card'].annotations['nested']['values'])
        self.assertEqual({'+1/+1': 1}, plain_card.counters)
        self.assertEqual([3], state.annotations['nested']['values'])
        self.assertEqual([4], state.action_opportunities['nested'])
        self.assertEqual(1, len(state.events))
        self.assertIn('raw-credential', state.capabilities)

    def test_checkpoint_borrows_plain_card_fields_and_detaches_a_nested_fallback(self):
        from quorune.model import CardInstance
        from quorune.native_rules import native

        if native is None or not hasattr(native, "borrow_checkpoint_card_fields"):
            self.skipTest("Native checkpoint field borrowing is unavailable")
        card = CardInstance("fixture-card", "ref", "plain-oracle", "Fixture", "A", "A", "battlefield")
        card.counters["+1/+1"] = 1
        card.annotations["status"] = "fixture"
        expected = card.to_dict()
        with patch.object(native, "borrow_checkpoint_card_fields", wraps=native.borrow_checkpoint_card_fields) as borrow:
            borrowed = card.to_dict(copy_payload=False)
            self.assertEqual(expected, borrowed)
            self.assertIs(card.counters, borrowed["counters"])
            self.assertIs(card.annotations, borrowed["annotations"])

            card.annotations["nested"] = {"values": [1]}
            detached = card.to_dict(copy_payload=False)
            self.assertEqual(card.to_dict(), detached)
            self.assertIsNot(card.annotations, detached["annotations"])
            self.assertIsNot(card.counters, detached["counters"])
            detached["annotations"]["nested"]["values"].append(2)
            self.assertEqual([1], card.annotations["nested"]["values"])
            self.assertEqual(2, borrow.call_count)

    def test_checkpoint_card_batch_preserves_wire_order_and_public_isolation(self):
        from quorune.model import CardInstance
        from quorune.native_rules import native
        from quorune.record import checkpoint_state

        if native is None or not hasattr(native, "borrow_checkpoint_card_batch"):
            self.skipTest("Native checkpoint card batching is unavailable")
        state = self.state()
        first = CardInstance("one", "A01", "fixture-one", "First", "A", "A", "hand")
        second = CardInstance("two", "A02", "fixture-two", "Second", "A", "A", "hand")
        first.monstrous_value = 0
        first.renowned = True
        first.transform_count = 1
        first.counters["fixture"] = 2
        state.cards = {"two": second, "one": first}
        expected = {key: card.to_dict() for key, card in state.cards.items()}

        with patch.object(native, "borrow_checkpoint_card_batch", wraps=native.borrow_checkpoint_card_batch) as batch:
            detached = state.to_dict()["cards"]
            borrowed = state.to_dict(copy_journal_context=False)["cards"]
            checkpoint = checkpoint_state(state)["cards"]
        self.assertEqual(2, batch.call_count)
        self.assertEqual(json.dumps(expected), json.dumps(borrowed))
        self.assertEqual(0, borrowed["one"]["monstrous_value"])
        self.assertNotIn("monstrous_value", borrowed["two"])
        self.assertIs(first.counters, borrowed["one"]["counters"])
        for payload in detached, checkpoint:
            payload["one"]["counters"]["fixture"] += 1
            self.assertEqual(2, first.counters["fixture"])

    def test_checkpoint_card_batch_resumes_the_live_iterator_for_a_custom_row(self):
        from quorune.model import CardInstance
        from quorune.native_rules import native

        if native is None or not hasattr(native, "borrow_checkpoint_card_batch"):
            self.skipTest("Native checkpoint card batching is unavailable")
        state = self.state()
        first = CardInstance("first", "A01", "fixture-first", "First", "A", "A", "hand")
        last = CardInstance("last", "A02", "fixture-last", "Last", "A", "A", "hand")

        class CustomCard(CardInstance):
            def to_dict(self):
                first.counters["changed"] = 1
                last.counters = {"changed": 2}
                if self.tapped:
                    state.cards["added"] = last
                return {"custom": True}

        middle = CustomCard("middle", "A03", "fixture-middle", "Middle", "A", "A", "hand")
        state.cards = {"first": first, "middle": middle, "last": last}
        batch_results = []

        def observe_batch(*args, **kwargs):
            result = original(*args, **kwargs)
            rows, pending, _ = result
            batch_results.append((tuple(rows), pending[0]))
            return result

        original = native.borrow_checkpoint_card_batch
        with patch.object(native, "borrow_checkpoint_card_batch", side_effect=observe_batch):
            cards = state.to_dict(copy_journal_context=False)["cards"]
            self.assertEqual([(("first",), "middle")], batch_results)
            self.assertEqual(["first", "middle", "last"], list(cards))
            self.assertEqual({"changed": 1}, cards["first"]["counters"])
            self.assertEqual({"custom": True}, cards["middle"])
            self.assertEqual({"changed": 2}, cards["last"]["counters"])
            middle.tapped = True
            with self.assertRaisesRegex(RuntimeError, "dictionary changed size"):
                state.to_dict(copy_journal_context=False)

    def test_checkpoint_card_batch_leaves_explicit_serializer_and_descriptor_order_to_python(self):
        from quorune.model import CardInstance
        from quorune.native_rules import native

        if native is None or not hasattr(native, "borrow_checkpoint_card_batch"):
            self.skipTest("Native checkpoint card batching is unavailable")
        state = self.state()
        first = CardInstance("first", "A01", "fixture-first", "First", "A", "A", "hand")
        second = CardInstance("second", "A02", "fixture-second", "Second", "A", "A", "hand")
        state.cards = {"first": first, "second": second}
        calls = []

        def read_printing(card):
            calls.append(("get", card.object_id))
            return None if card is first else SimpleNamespace(to_dict=write_printing)

        def write_printing():
            calls.append(("serialize", second.object_id))
            second.transform_count = 1
            return {"fixture": True}

        second.printing = SimpleNamespace(to_dict=write_printing)
        payload = state.to_dict(copy_journal_context=False)["cards"]
        self.assertEqual([("serialize", "second")], calls)
        self.assertEqual({"fixture": True}, payload["second"]["printing"])
        # The callback controls whether the field is emitted. Its value was
        # already captured by the original per-card field read.
        self.assertEqual(0, payload["second"]["transform_count"])
        self.assertEqual(1, second.transform_count)
        calls.clear()
        second.transform_count = 0
        with patch.object(CardInstance, "printing", property(read_printing)):
            self.assertEqual(payload, state.to_dict(copy_journal_context=False)["cards"])
        self.assertEqual(
            [("get", "first"), ("get", "first"), ("get", "second"), ("get", "second"),
             ("get", "second"), ("serialize", "second")],
            calls,
        )

    def test_transaction_card_copies_preserve_cycles_aliases_and_custom_copiers(self):
        from quorune.model import CardInstance

        class ExtendedCard(CardInstance):
            def __deepcopy__(self, memo):
                result = object.__new__(type(self))
                memo[id(self)] = result
                result.object_id = "custom-copy"
                return result

        state = self.state()
        first = CardInstance("one", "A01", "fixture-one", "First", "A", "A", "hand")
        second = CardInstance("two", "A02", "fixture-two", "Second", "A", "A", "hand")
        unusual = object.__new__(ExtendedCard)
        unusual.object_id = "three"
        state.cards.update(one=first, two=second, three=unusual)
        shared = {"values": [], "root": state, "peer": second, "all_cards": state.cards}
        shared["cycle"] = shared
        first.annotations["shared"] = second.annotations["shared"] = state.annotations["shared"] = shared
        del first.marked_damage

        def verify(snapshot):
            a, b = snapshot.cards["one"], snapshot.cards["two"]
            copied = a.annotations["shared"]
            self.assertIs(copied, snapshot.annotations["shared"])
            self.assertIs(copied, b.annotations["shared"])
            self.assertIs(copied["cycle"], copied)
            self.assertIs(copied["root"], snapshot)
            self.assertIs(copied["peer"], b)
            self.assertIs(copied["all_cards"], snapshot.cards)
            self.assertEqual("custom-copy", snapshot.cards["three"].object_id)
            self.assertFalse(hasattr(a, "marked_damage"))
            copied["values"].append(1)
            self.assertEqual([], shared["values"])

        verify(state.transaction_snapshot())
        with state.rollback_snapshot() as rollback:
            verify(rollback)

    def test_empty_transaction_card_fields_share_the_detached_value_and_keep_original_alive(self):
        from quorune.model import CardInstance

        state = self.state()
        first = CardInstance("one", "A01", "fixture-one", "First", "A", "A", "hand")
        second = CardInstance("two", "A02", "fixture-two", "Second", "A", "A", "hand")
        shared = {}
        first.counters = second.counters = shared
        state.cards.update(one=first, two=second)
        memo = {}
        snapshot = state._copy_transaction_state(memo)
        detached = snapshot.cards["one"].counters
        self.assertIs(detached, snapshot.cards["two"].counters)
        self.assertIsNot(detached, shared)
        self.assertIs(detached, memo[id(shared)])
        self.assertTrue(any(original is shared for original in memo[id(memo)]))
        detached["+1/+1"] = 4
        self.assertEqual({}, shared)

    def test_transaction_snapshot_respects_custom_builtin_copy_dispatch(self):
        from copy import _deepcopy_dispatch

        state = self.state()
        card = state.cards["checkpoint-card"]
        source = {}
        card.counters = source
        original = _deepcopy_dispatch[dict]
        calls = []

        def tracked_dict(value, memo):
            if value is source:
                calls.append(value)
            return original(value, memo)

        class InstallCopyHook:
            def __deepcopy__(self, memo):
                _deepcopy_dispatch[dict] = tracked_dict
                return self

        card.source_continuity = InstallCopyHook()
        with patch.dict(_deepcopy_dispatch):
            snapshot = state.transaction_snapshot()
        self.assertEqual([source], calls)
        self.assertIsNot(source, snapshot.cards["checkpoint-card"].counters)

    def test_transaction_snapshot_honors_the_memo_inside_nonempty_card_fields(self):
        state = self.state()
        source = "fixture keyword"
        state.cards["checkpoint-card"].temporary_keywords = [source]

        snapshot = state._copy_transaction_state({id(source): "copied keyword"})

        self.assertEqual(["copied keyword"], snapshot.cards["checkpoint-card"].temporary_keywords)

        original = copy._deepcopy_dispatch[str]

        def custom(value, memo):
            return "custom keyword" if value is source else original(value, memo)

        with patch.dict(copy._deepcopy_dispatch, {str: custom}):
            snapshot = state.transaction_snapshot()
        self.assertEqual(["custom keyword"], snapshot.cards["checkpoint-card"].temporary_keywords)
        self.assertEqual([source], state.cards["checkpoint-card"].temporary_keywords)

    def test_transaction_snapshot_copies_mutable_history_and_shares_immutable_facts(self):
        from quorune.model import TurnHistoryEvent

        state = self.state()
        immutable = TurnHistoryEvent("player_damaged", target="A", amount=1)
        imported = TurnHistoryEvent("player_damaged", target="A", amount=1, types=["creature"])
        state.turn_history.events.extend((immutable, imported))
        expected_wire = state.turn_history.to_dict()
        self.assertIsNone(immutable._snapshot_shareable)
        self.assertIsNone(imported._snapshot_shareable)
        snapshot = state.transaction_snapshot()

        self.assertIsNot(state.turn_history.events, snapshot.turn_history.events)
        self.assertIs(immutable, snapshot.turn_history.events[0])
        self.assertIsNot(imported, snapshot.turn_history.events[1])
        self.assertIs(immutable._snapshot_shareable, True)
        self.assertIs(imported._snapshot_shareable, False)
        self.assertEqual(expected_wire, state.turn_history.to_dict())
        self.assertNotIn("_snapshot_shareable", immutable.to_dict())

        snapshot.turn_history.events[1].types.append("artifact")
        snapshot.turn_history.events.pop(0)
        self.assertEqual([immutable, imported], state.turn_history.events)
        self.assertEqual(["creature"], imported.types)

        warmed = state.transaction_snapshot()
        self.assertIs(immutable, warmed.turn_history.events[0])
        self.assertIsNot(imported, warmed.turn_history.events[1])
        self.assertEqual(["creature"], warmed.turn_history.events[1].types)
        self.assertEqual(expected_wire, warmed.turn_history.to_dict())

    def test_legacy_transaction_layout_can_copy_history_without_a_shareability_slot(self):
        from copy import deepcopy

        from quorune.model import CardInstance, GameState, TurnHistoryEvent, _TRANSACTION_JOURNAL_TYPES
        from quorune.native_rules import native

        if native is None:
            self.skipTest("Native rules extension is not installed")
        state = self.state()
        row = TurnHistoryEvent("player_damaged", target="A", amount=1)
        state.turn_history.events.append(row)
        copied = native.copy_transaction_snapshot(
            state, {}, GameState, CardInstance, deepcopy, object.__new__, _TRANSACTION_JOURNAL_TYPES[:8],
        )
        self.assertIsNone(row._snapshot_shareable)
        self.assertIsNot(state.turn_history.events, copied.turn_history.events)
        self.assertIs(row, copied.turn_history.events[0])

    def test_stock_turn_history_wire_preserves_key_order_and_owned_arrays(self):
        import sys

        from quorune import turn_history_model as owner

        rows = (
            owner.TurnHistoryEvent("player_damaged", target="B", amount=2),
            owner.TurnHistoryEvent(
                "permanent_died", actor="A", object_incarnation="departed",
                types=("creature",), creature_subtypes=("human",), token=False,
                rules_names=("Synthetic Source",),
            ),
            owner.TurnHistoryEvent(
                "spell_cast", actor="A", object_incarnation="cast",
                types=("creature",), origin="hand", amount=2, spell_colors=("U", "R"),
                treasure_mana_spent=1,
            ),
            owner.TurnHistoryEvent(
                "permanent_entered", actor="A", object_incarnation="arrived",
                types=("artifact",), token=False,
            ),
        )
        with patch.object(owner, "_NATIVE_HISTORY_FIELDS", None):
            expected = [row.to_dict() for row in rows]
        asdict_calls = []

        def observe(frame, event, _):
            if event == "call" and frame.f_code is owner.asdict.__code__:
                asdict_calls.append(True)

        previous = sys.getprofile()
        try:
            sys.setprofile(observe)
            actual = [row.to_dict() for row in rows]
        finally:
            sys.setprofile(previous)
        self.assertEqual(json.dumps(expected), json.dumps(actual))
        if owner._NATIVE_HISTORY_FIELDS is not None:
            self.assertEqual([], asdict_calls)

        self.assertEqual(
            ["kind", "actor", "object_incarnation", "target", "target_kind",
             "target_object_incarnation", "types", "amount"],
            list(actual[0]),
        )
        self.assertEqual(["creature_subtypes", "token", "rules_names"], list(actual[1])[-3:])
        self.assertEqual(["origin", "spell_colors", "treasure_mana_spent"], list(actual[2])[-3:])
        self.assertIs(actual[3]["token"], False)
        for row, payload in zip(rows, actual, strict=True):
            for value in payload.values():
                if type(value) is list:
                    value.append("wire-only mutation")
            self.assertNotIn("_snapshot_shareable", row.to_dict())
        self.assertEqual(expected, [row.to_dict() for row in rows])

    def test_turn_history_wire_keeps_copy_hooks_and_subclass_fields(self):
        from dataclasses import dataclass, field

        from quorune.turn_history_model import TurnHistoryEvent

        row = TurnHistoryEvent("player_damaged", target="B", types=("creature",), amount=2)
        calls = []

        class CopyHook:
            def __deepcopy__(self, memo):
                calls.append("copy")
                object.__setattr__(row, "types", ("artifact",))
                return "detached"

        object.__setattr__(row, "target", CopyHook())
        payload = row.to_dict()
        self.assertEqual(("detached", ["artifact"]), (payload["target"], payload["types"]))
        self.assertEqual(["copy"], calls)

        # A descriptor on the exact DTO still runs only in the compatibility path.
        stock = TurnHistoryEvent("player_damaged", target="B", amount=1)
        with patch.object(TurnHistoryEvent, "actor", property(lambda _: calls.append("getter") or "A")):
            self.assertEqual("A", stock.to_dict()["actor"])
        self.assertEqual(["copy", "getter"], calls)

        @dataclass(frozen=True, slots=True)
        class ExtendedFact(TurnHistoryEvent):
            diagnostic: list = field(default_factory=list)

        extended = ExtendedFact("player_damaged", target="B", diagnostic=[{"shape": ["extension"]}])
        extra = extended.to_dict()["diagnostic"]
        extra[0]["shape"].clear()
        self.assertEqual([{"shape": ["extension"]}], extended.diagnostic)

    def test_finalized_opportunity_shares_rollback_data_and_preserves_canonical_hash(self):
        from quorune.record import authoritative_state_hash, checkpoint_state
        from quorune.record_checkpoint import _encode_record_checkpoint
        from quorune.sealed_journal import seal_journal_row

        state = self.state()
        row = {"sequence": 1, "diagnostic": {"ids": ["spell", "Épée"]}}
        state.action_opportunities = [row]
        expected_hash = authoritative_state_hash(state)
        expected_wire = b"".join(_encode_record_checkpoint(state)[1])
        sealed = seal_journal_row(row)
        state.action_opportunities = [sealed]
        snapshot = state.transaction_snapshot()
        self.assertIs(sealed, snapshot.action_opportunities[0])
        self.assertIsNot(state.action_opportunities, snapshot.action_opportunities)
        with self.assertRaisesRegex(TypeError, "immutable"):
            sealed["diagnostic"]["ids"].append("another")
        detached = checkpoint_state(state)
        detached["action_opportunities"][0]["diagnostic"]["ids"].append("another")
        self.assertEqual(["spell", "Épée"], sealed["diagnostic"]["ids"])
        self.assertEqual(expected_hash, authoritative_state_hash(state))
        self.assertEqual(expected_wire, b"".join(_encode_record_checkpoint(state)[1]))

    def test_opportunity_hash_prefix_survives_snapshot_and_branches(self):
        from quorune.record import authoritative_state_hash, checkpoint_state
        from quorune.sealed_journal import OpportunityJournal

        state = self.state()
        state.action_opportunities = OpportunityJournal()
        for row in ({"sequence": 1}, {"sequence": 2, "nested": ["Épée"]}):
            state.action_opportunities.append(row)
            self.assertEqual(authoritative_state_hash(checkpoint_state(state)), authoritative_state_hash(state))
        snapshot = state.transaction_snapshot()
        state.action_opportunities.append({"sequence": 3, "branch": "original"})
        snapshot.action_opportunities.append({"sequence": 3, "branch": "restored"})
        for branch in (state, snapshot):
            self.assertEqual(authoritative_state_hash(checkpoint_state(branch)), authoritative_state_hash(branch))
        self.assertNotEqual(authoritative_state_hash(state), authoritative_state_hash(snapshot))

    def test_compact_checkpoint_rehydrates_the_exact_opportunity_history(self):
        from quorune.model import GameState
        from quorune.record import authoritative_state_hash, load_record_state
        from quorune.record_checkpoint import _atomic_jsonl, _encode_record_checkpoint
        from quorune.sealed_journal import OpportunityJournal

        state = GameState.from_dict(self.state().to_dict())
        state.action_opportunities = OpportunityJournal(
            {"sequence": index, "diagnostic": ["Épée"]} for index in range(128)
        )
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            digest, parts = _encode_record_checkpoint(state, externalize_opportunities=True)
            wire = b"".join(parts)
            document = json.loads(wire)
            schema = Path(__file__).resolve().parents[1] / "schemas" / "game-record-v3-checkpoint.schema.json"
            jsonschema.validate(document, json.loads(schema.read_bytes()))
            self.assertEqual(128, document["opportunity_journal_rows"])
            self.assertNotIn("action_opportunities", document["state"])
            self.assertEqual(authoritative_state_hash(state), digest)
            (directory / "checkpoint.json").write_bytes(wire)
            journal = directory / "opportunities.jsonl"
            _atomic_jsonl(journal, state.action_opportunities)
            restored = load_record_state(directory)
            self.assertEqual(state.action_opportunities, restored.action_opportunities)
            self.assertEqual(digest, authoritative_state_hash(restored))
            changed = copy.deepcopy(state.action_opportunities)
            changed[-1]["diagnostic"].append("changed")
            _atomic_jsonl(journal, changed)
            with self.assertRaisesRegex(ValueError, "hash does not match"):
                load_record_state(directory)
            _atomic_jsonl(journal, changed[:-1])
            with self.assertRaisesRegex(ValueError, "incomplete"):
                load_record_state(directory)

    def test_transaction_snapshot_detaches_public_event_and_preserves_aliases(self):
        from quorune.model import Event

        state = self.state()
        event = Event(1, 1, 1, "A", "beginning", "draw", "A", "draw", "Drew a card")
        event.details["seats"] = event.visibility
        event.visibility.append("A")
        state.events = [event, event]
        state.action_opportunities = [{"alias": event.visibility}, {"event": event}]
        state.annotations["public_event_alias"] = event

        snapshot = state.transaction_snapshot()
        first, second = snapshot.events
        self.assertEqual(event, first)
        self.assertIs(first, second)
        self.assertIs(first.details["seats"], first.visibility)
        self.assertIs(snapshot.action_opportunities[0]["alias"], first.visibility)
        self.assertIs(snapshot.action_opportunities[1]["event"], first)
        self.assertIs(snapshot.annotations["public_event_alias"], first)
        first.visibility.append("B")
        self.assertEqual(["A"], event.visibility)

    def test_native_transaction_preserves_finalized_rollback_tail_bookmarks(self):
        from quorune.model import Event
        from quorune.record import authoritative_state_hash

        state = self.state()
        event = Event(1, 1, 1, "A", "beginning", "draw", "A", "draw", "Synthetic draw")
        state.events = [event]
        state.action_opportunities = [{"sequence": 1}]
        state.seal_journals()
        digest = authoritative_state_hash(state)
        original_event, original_opportunity = state.events[0], state.action_opportunities[0]
        with self.assertRaisesRegex(RuntimeError, "rollback fixture"):
            with state.rollback_snapshot() as snapshot:
                self.assertIs(state.events, snapshot.events)
                self.assertIs(state.action_opportunities, snapshot.action_opportunities)
                state.events.append(event)
                state.action_opportunities.append({"sequence": 2})
                raise RuntimeError("rollback fixture")
        self.assertEqual(1, len(state.events))
        self.assertEqual(1, len(state.action_opportunities))
        self.assertIs(original_event, state.events[0])
        self.assertIs(original_opportunity, state.action_opportunities[0])
        self.assertEqual(digest, authoritative_state_hash(state))

    def test_checkpoint_envelope_hashes_the_single_isolated_export(self):
        from unittest.mock import patch
        from quorune.record import authoritative_state_hash, checkpoint_envelope

        state = self.state()
        state.monarch = "A"
        expected = authoritative_state_hash(state)
        with patch.object(type(state), "to_dict", autospec=True, side_effect=type(state).to_dict) as serialize:
            envelope = checkpoint_envelope(state)
        serialize.assert_called_once_with(state, include_ephemeral=False, copy_journal_context=False)
        self.assertEqual(expected, envelope["state_hash"])
        self.assertEqual(expected, authoritative_state_hash(envelope["state"]))
        envelope["state"]["annotations"]["nested"]["values"].append(9)
        self.assertEqual([3], state.annotations["nested"]["values"])

    def test_checkpoint_preserves_legacy_omissions_and_current_designation_hashes(self):
        from quorune.record import authoritative_state_hash, checkpoint_state

        state = self.state()
        for monarch, continuous in ((None, None), ('A', [])):
            with self.subTest(monarch=monarch):
                state.monarch = monarch
                state.continuous_effects = continuous
                expected = copy.deepcopy(state.to_dict())
                expected.update(events=[], capabilities={})
                self.assertEqual(expected, checkpoint_state(state))
                self.assertEqual(authoritative_state_hash(expected), authoritative_state_hash(state))

    def test_durable_checkpoint_encoding_matches_canonical_wire_and_hash(self):
        from quorune.record import _encode_record_checkpoint, checkpoint_envelope
        from quorune.util import stable_json

        state = self.state()
        state.pending_decision = SimpleNamespace(
            decision_id="d-1", to_dict=lambda: {"decision_id": "d-1"},
        )
        state.capabilities = {
            "raw-credential": SimpleNamespace(
                token="raw-credential", decision_id="d-1", principal="pilot:A",
                actor="A", consumed=False,
            ),
        }
        state.action_opportunities = [{"monarch": None, "label": "Épée\n☂"}]
        for monarch in (None, "A"):
            with self.subTest(monarch=monarch):
                state.monarch = monarch
                expected = checkpoint_envelope(state)
                state_hash, parts = _encode_record_checkpoint(state)
                encoded = b"".join(parts)
                self.assertEqual(expected["state_hash"], state_hash)
                self.assertEqual(stable_json(expected).encode("utf-8"), encoded)
                self.assertNotIn(b"raw-credential", encoded)

    def test_checkpoint_setup_encodings_are_reused_and_invalidated_by_value(self):
        from dataclasses import replace
        from quorune import record_checkpoint as owner

        state = self.state()
        encoding = owner.CheckpointEncoding()
        first_hash, first_parts = owner._encode_record_checkpoint(state, encoding=encoding)
        untouched = encoding._bytes["config"][1]
        repeated_hash, repeated_parts = owner._encode_record_checkpoint(state, encoding=encoding)
        self.assertEqual((first_hash, first_parts), (repeated_hash, repeated_parts))
        self.assertIs(untouched, encoding._bytes["config"][1])

        state.config = replace(state.config, seed=5)
        edited_hash, edited_parts = owner._encode_record_checkpoint(state, encoding=encoding)
        self.assertNotEqual(first_hash, edited_hash)
        expected_hash, expected_parts = owner._encode_record_checkpoint(state)
        self.assertEqual(expected_hash, edited_hash)
        self.assertEqual(b"".join(expected_parts), b"".join(edited_parts))

    def test_checkpoint_batches_common_members_around_the_opportunity_prefix(self):
        from hashlib import sha256
        from quorune import record_checkpoint as owner
        from quorune.sealed_journal import OpportunityJournal

        state = self.state()
        state.action_opportunities = OpportunityJournal([{"id": 1, "label": "Épée\n☂"}])
        state.annotations["large"] = 2**80
        normalized = state.to_dict(include_ephemeral=False, copy_journal_context=False)
        normalized.pop("monarch")
        expected = sha256(json.dumps(normalized, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()

        encoded_fields = []
        original_encode = owner.stable_json_bytes

        def encode(block):
            encoded_fields.append(tuple(block))
            return original_encode(block)

        with patch.object(owner, "stable_json_bytes", side_effect=encode):
            self.assertEqual(expected, owner.authoritative_state_hash(state))
        before, after = encoded_fields
        self.assertTrue(all(type(key) is str and key < "action_opportunities" for key in before))
        self.assertTrue(all(type(key) is str and key > "action_opportunities" for key in after))
        self.assertIn("ability_source_information_version", before)
        self.assertIn("annotations", after)

        digest, parts = owner._encode_record_checkpoint(state, externalize_opportunities=True)
        wire = json.loads(b"".join(parts))
        self.assertEqual(expected, digest)
        self.assertEqual(1, wire["opportunity_journal_rows"])
        self.assertIn("monarch", wire["state"])
        self.assertNotIn("action_opportunities", wire["state"])


    def test_checked_record_rule_cache_requires_exact_bytes_and_authority(self):
        from quorune.record import ENGINE_VERSION, RECORD_SCHEMA_VERSION
        from quorune.record_trust import (
            RecordRulesMismatch, VerifiedRecordRulesCache, semantics_fingerprint, verified_replay_inputs,
        )
        from quorune.semantics import SemanticRegistry

        cache = VerifiedRecordRulesCache()
        authority = {"schema_version": 2, "fingerprint": "original"}
        manifest = {"schema_version": RECORD_SCHEMA_VERSION, "engine_version": ENGINE_VERSION,
                    "runtime_trust": authority,
                    "semantics_fingerprint": semantics_fingerprint(SemanticRegistry(include_builtin_packs=False))}
        document = {"include_builtin_packs": False, "runtime_handler_compatibility_enabled": False, "programs": {}}
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            manifest_path = directory / "manifest.json"
            semantic_path = directory / "semantics.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            semantic_path.write_text(json.dumps(document), encoding="utf-8")

            def load():
                return verified_replay_inputs(
                    directory, semantics_path=None, record_schema=RECORD_SCHEMA_VERSION,
                    engine_version=ENGINE_VERSION, fingerprint_semantics=semantics_fingerprint, rules_cache=cache,
                )[1]

            with (
                patch("quorune.record_trust.runtime_trust_provenance", return_value=authority) as runtime,
                patch.object(SemanticRegistry, "from_record_snapshot", wraps=SemanticRegistry.from_record_snapshot) as decode,
            ):
                first = load()
                first._programs["unverified mutation"] = object()
                self.assertEqual([], load().keys())
                self.assertEqual(1, decode.call_count)

                document["different_bytes"] = True
                semantic_path.write_text(json.dumps(document), encoding="utf-8")
                self.assertEqual([], load().keys())
                self.assertEqual(2, decode.call_count)

                manifest["card_programs"] = {"fingerprints": {"unexpected": "invalid"}}
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "CardProgram fingerprint mismatch"):
                    load()

                runtime.return_value = {**authority, "fingerprint": "changed"}
                with self.assertRaises(RecordRulesMismatch):
                    load()


    def test_verified_replay_owns_a_catalog_snapshot_per_command(self):
        from quorune import record
        from quorune.carddb import CardDatabase, catalog_read_epoch
        from quorune.semantics import SemanticRegistry

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "catalog.sqlite3"
            path.touch()
            with CardDatabase(path) as database:
                engine = SimpleNamespace(
                    card_db=database, state=self.state(),
                    permissions=SimpleNamespace(capability_for=lambda _: SimpleNamespace(token="test")),
                )
                digest = record.authoritative_state_hash(engine.state)
                commands = [
                    {"sequence": step, "principal": "A", "action": "advance",
                     "before_state_hash": digest, "after_state_hash": digest}
                    for step in (1, 2)
                ]
                leases = []

                def submit(*_):
                    lease = catalog_read_epoch(database)
                    self.assertIsNotNone(lease)
                    leases.append(lease)
                    return SimpleNamespace(ok=True), None

                def observe(_):
                    self.assertIsNone(catalog_read_epoch(database))
                    self.assertFalse(database.connection.in_transaction)

                with patch.object(record, "submit_recorded_command", side_effect=submit):
                    self.assertEqual((2, digest), record._apply_replay_commands(
                        engine, commands, SemanticRegistry(include_builtin_packs=False),
                        verify=True, capability_profile="commander_review",
                        require_runtime_provenance=True, after_verified_command=observe,
                    ))
                self.assertIsNot(leases[0], leases[1])
                leases.clear()
                with patch.object(record, "submit_recorded_command", side_effect=submit):
                    self.assertEqual((2, digest), record._apply_replay_commands(
                        engine, commands, SemanticRegistry(include_builtin_packs=False),
                        verify=True, capability_profile="commander_review",
                        require_runtime_provenance=True,
                    ))
                self.assertIs(leases[0], leases[1])
                self.assertIsNone(catalog_read_epoch(database))
                self.assertFalse(database.connection.in_transaction)

    def test_replay_hashes_adjacent_boundaries_once_and_checks_each_recorded_value(self):
        from quorune import record
        from quorune.model import EventJournal
        from quorune.sealed_journal import OpportunityJournal
        from quorune.semantics import SemanticRegistry

        states = [self.state() for _ in range(3)]
        for step, state in enumerate(states):
            state.annotations["replay_step"] = step
            state.action_opportunities = [{"sequence": index} for index in range(1, step + 2)]
        hashes = [record.authoritative_state_hash(state) for state in states]
        commands = [
            {"sequence": step + 1, "principal": "A", "action": "advance",
             "before_state_hash": hashes[step], "after_state_hash": hashes[step + 1]}
            for step in range(2)
        ]
        engine = SimpleNamespace(
            state=states[0],
            permissions=SimpleNamespace(capability_for=lambda principal: SimpleNamespace(token="test")),
        )

        def replay(rows, *, verify=True, observer=None):
            engine.state = states[0]
            following = iter(states[1:])

            def apply(host, command, principal, token):
                if host.state is states[0]:
                    self.assertIsInstance(host.state.events, EventJournal)
                    self.assertIsInstance(host.state.action_opportunities, OpportunityJournal)
                host.state = next(following)
                return SimpleNamespace(ok=True), None

            with (
                patch.object(record, "submit_recorded_command", side_effect=apply),
                patch.object(record, "validate_resolution_provenance"),
                patch.object(record, "authoritative_state_hash", wraps=record.authoritative_state_hash) as digest,
            ):
                result = record._apply_replay_commands(
                    engine, rows, SemanticRegistry(), verify=verify,
                    capability_profile="commander_review", require_runtime_provenance=True,
                    after_verified_command=observer,
                )
            return result, digest.call_count

        seen = []
        self.assertEqual(((2, hashes[-1]), 3), replay(
            commands, observer=lambda step: seen.append((step, engine.state.annotations["replay_step"])),
        ))
        self.assertEqual([(1, 1), (2, 2)], seen)
        with self.assertRaisesRegex(ValueError, "observers require rules verification"):
            replay(commands, verify=False, observer=lambda _: None)
        self.assertEqual(((2, hashes[-1]), 1), replay(commands, verify=False))
        self.assertEqual(((0, hashes[0]), 1), replay([]))
        for index, field, error in (
            (0, "before_state_hash", "before command 1"),
            (0, "after_state_hash", "after command 1"),
            (1, "before_state_hash", "before command 2"),
            (1, "after_state_hash", "after command 2"),
        ):
            with self.subTest(field=field, index=index):
                tampered = copy.deepcopy(commands)
                tampered[index][field] = "0" * 64
                with self.assertRaisesRegex(ValueError, error):
                    replay(tampered)


    def test_continuous_dependency_order_marker_survives_record_round_trip(self):
        from quorune.model import GameState
        from quorune.record_state_provenance import format_state_versions, validate_state_versions

        marker = "continuous_dependency_order_version"
        state = self.state()
        payload = state.to_dict()
        manifest = {"format": format_state_versions(state)}
        self.assertEqual(1, payload[marker])
        self.assertEqual(1, manifest["format"][marker])
        validate_state_versions(manifest, GameState.from_dict(payload))

        legacy_payload = {key: value for key, value in payload.items() if key != marker}
        legacy_format = {key: value for key, value in manifest["format"].items() if key != marker}
        legacy_state = GameState.from_dict(legacy_payload)
        self.assertNotIn(marker, legacy_state.to_dict())
        validate_state_versions({"format": legacy_format}, legacy_state)
        with self.assertRaisesRegex(ValueError, "Continuous dependency order provenance"):
            validate_state_versions(manifest, legacy_state)
        for invalid in (None, True, 0, 2):
            with self.subTest(version=invalid), self.assertRaises(ValueError):
                GameState.from_dict({**payload, marker: invalid})


class RewindBoundaryPresentationTests(unittest.TestCase):
    def test_retained_checkpoints_use_only_the_durable_timeline_and_valid_state(self):
        from types import SimpleNamespace

        from quorune.record_checkpoint import RECORD_SCHEMA_VERSION, authoritative_state_hash
        from quorune.record_checkpoint import carry_rewind_checkpoints, newest_rewind_checkpoint, retain_rewind_checkpoint

        def append_record(path, commands, revision, opportunities, *, turn=1, previous_turn=1):
            state = {"revision": revision, "event_sequence": revision, "action_opportunities": opportunities}
            digest = authoritative_state_hash(state)
            commands.append({
                "before_state_hash": commands[-1]["after_state_hash"] if commands else "0" * 64,
                "after_state_hash": digest,
                "client_receipt": {"state_revision": revision},
            })
            checkpoint = {
                "schema_version": RECORD_SCHEMA_VERSION, "state_hash": digest,
                "state": {key: value for key, value in state.items() if key != "action_opportunities"},
                "opportunity_journal_rows": len(opportunities),
            }
            parts = [json.dumps(checkpoint).encode("utf-8")]
            path.mkdir(parents=True, exist_ok=True)
            current = path / "checkpoint.json"
            replacement = path / "checkpoint.tmp"
            replacement.write_bytes(parts[0])
            replacement.replace(current)
            retain_rewind_checkpoint(
                path, SimpleNamespace(revision=revision, turn_sequence=turn, phase="ending", step="end_step"),
                digest, parts, commands,
                [{"turn": previous_turn, "phase": "postcombat_main", "step": "main"}],
            )

        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "original"
            restored = Path(directory) / "restored"
            opportunities = [{"id": 1}, {"id": 2}]
            commands = []
            append_record(original, commands, 1, opportunities[:1])
            append_record(original, commands, 2, opportunities)
            commands.append({"before_state_hash": commands[-1]["after_state_hash"]})

            index, state = newest_rewind_checkpoint(original, commands, 2, lambda: opportunities)
            self.assertEqual((2, opportunities), (index, state["action_opportunities"]))
            carry_rewind_checkpoints(original, restored, commands[:1])
            index, state = newest_rewind_checkpoint(restored, commands, 2, lambda: opportunities)
            self.assertEqual((1, opportunities[:1]), (index, state["action_opportunities"]))

            cache = original / "rewind-checkpoints"
            newest = next(cache.glob("2-*.json.gz"))
            newest.write_bytes(b"corrupt snapshot")
            next((cache / "recent").glob("*/2-*.json")).write_bytes(b"corrupt snapshot")
            fallback, _ = newest_rewind_checkpoint(original, commands, 2, lambda: opportunities)
            self.assertEqual(1, fallback)

            commands.pop()
            append_record(original, commands, 3, opportunities, turn=4, previous_turn=3)
            self.assertFalse((cache / "recent" / "1").exists())
            self.assertEqual(1, newest_rewind_checkpoint(original, commands, 2, lambda: opportunities)[0])

    def test_shortcut_checkpoint_without_receipt_requires_both_adjacent_hashes(self):
        from quorune.record_checkpoint import (
            RECORD_SCHEMA_VERSION, approved_shortcut_checkpoint, authoritative_state_hash,
            newest_rewind_checkpoint, retain_rewind_checkpoint,
        )

        state = {"revision": 1323, "event_sequence": 1700, "action_opportunities": []}
        digest = authoritative_state_hash(state)
        checkpoint = {"schema_version": RECORD_SCHEMA_VERSION, "state_hash": digest, "state": state}
        parts = [json.dumps(checkpoint).encode()]
        anchor = {"after_state_hash": digest}
        next_command = {"before_state_hash": digest}
        live_state = SimpleNamespace(revision=1323, turn_sequence=5, phase="main", step="main")
        decisions = [{"turn": 5, "phase": "main", "step": "main"}]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "checkpoint.json").write_bytes(parts[0])
            retain_rewind_checkpoint(path, live_state, digest, parts, [anchor], decisions)
            self.assertIsNone(newest_rewind_checkpoint(path, [anchor, next_command], 1, list))

            with approved_shortcut_checkpoint():
                retain_rewind_checkpoint(path, live_state, digest, parts, [anchor], decisions)
            self.assertEqual((1, state), newest_rewind_checkpoint(path, [anchor, next_command], 1, list))
            self.assertTrue(list((path / "rewind-checkpoints").glob("shortcut-*.json.gz")))
            self.assertIsNone(newest_rewind_checkpoint(path, [anchor, {"before_state_hash": "0" * 64}], 1, list))
            self.assertIsNone(newest_rewind_checkpoint(path, [{"after_state_hash": "1" * 64}, next_command], 1, list))

            hot = next((path / "rewind-checkpoints" / "recent").glob("*/*.json"))
            checkpoint["state"] = {**state, "revision": 1322}
            hot.write_bytes(json.dumps(checkpoint).encode())
            self.assertIsNone(newest_rewind_checkpoint(path, [anchor, next_command], 1, list))

    def test_rewind_boundary_names_public_casts_only(self):
        from quorune.record_rewind import rewind_boundaries

        events = [
            {"id": 1, "code": "stack.cast", "actor": "B", "summary": "B cast S1 Tainted Pact.",
             "details": {"stack": "S1"}, "visibility": ["B", "spectator"]},
            {"id": 2, "code": "stack.cast", "actor": "B", "summary": "B cast S2 Concealed card.",
             "details": {"stack": "S2"}, "visibility": ["B"]},
        ]
        with tempfile.TemporaryDirectory() as directory:
            record = Path(directory)
            rows = {
                "events": events,
                "commands": [{"decision_id": f"D{i}", "after_state_hash": f"hash-{i}",
                              "client_receipt": {"state_revision": i, "event_ids": [i]}} for i in (1, 2)],
                "decisions": [{"decision_id": f"D{i}", "after_state_hash": f"hash-{i}", "accepted": True,
                               "seat": "B", "turn": 3, "kind": "priority", "action": "cast"} for i in (1, 2)],
            }
            for name, entries in rows.items():
                (record / (name + ".jsonl")).write_text("".join(json.dumps(row) + "\n" for row in entries), encoding="utf-8")
            newer, older = rewind_boundaries(record)
        self.assertEqual("Tainted Pact", older["public_cast"])
        self.assertNotIn("public_cast", newer)


class RuntimeTrustManifestSchemaTests(unittest.TestCase):
    def test_registry_fingerprint_preserves_canonical_bytes_and_live_values(self):
        from hashlib import sha256
        from quorune.record_trust import semantics_fingerprint
        from quorune import semantics

        if semantics._NATIVE_SEMANTIC_PROGRAM_MAP is None:
            self.skipTest("native semantic fingerprint encoding is unavailable")

        registry = semantics.SemanticRegistry(include_builtin_packs=False)
        first = registry.put(semantics.SemanticProgram(key="z", label="Départ"))
        second = registry.put(semantics.SemanticProgram(key="a", label="Arrival"))
        first.trigger_limit = {"second": 2, "first": 1}
        second.capability_dependencies = ["example"]
        second.capability_closure = {"value": {"z": 2, "a": 1}}

        def expected():
            return json.dumps(
                {"schema_version": 1, "programs": {"z": first.to_dict(), "a": second.to_dict()}},
                sort_keys=True, ensure_ascii=False, separators=(",", ":"),
            ).encode("utf-8")

        encoded = semantics.canonical_registry_program_bytes(registry, 1)
        self.assertEqual(expected(), encoded)
        with patch("quorune.record_trust.canonical_registry_program_bytes",
                   wraps=semantics.canonical_registry_program_bytes) as native_encode:
            self.assertEqual(sha256(encoded).hexdigest(), semantics_fingerprint(registry))
        native_encode.assert_called_once_with(registry, 1)
        second.capability_closure["value"]["a"] = 7
        self.assertEqual(expected(), semantics.canonical_registry_program_bytes(registry, 1))
        self.assertNotEqual(encoded, expected())
        self.assertEqual(sha256(expected()).hexdigest(), semantics_fingerprint(registry))

        with patch.object(registry, "get", wraps=registry.get) as read:
            self.assertIsNone(semantics.canonical_registry_program_bytes(registry, 1))
            self.assertEqual(sha256(expected()).hexdigest(), semantics_fingerprint(registry))
        self.assertEqual([("a",), ("a",), ("z",), ("z",)], [call.args for call in read.call_args_list])

        first.trigger_limit["large"] = 2**80
        self.assertIsNone(semantics.canonical_registry_program_bytes(registry, 1))
        self.assertEqual(sha256(expected()).hexdigest(), semantics_fingerprint(registry))

    def test_registry_fingerprint_preserves_live_serializer_overrides(self):
        from quorune import record_trust, semantics

        registry = semantics.SemanticRegistry(include_builtin_packs=False)
        first = registry.put(semantics.SemanticProgram(key="a", label="First"))
        second = registry.put(semantics.SemanticProgram(key="z", label="Second"))
        second.trigger_limit = {"count": 1}

        def expected(programs):
            return record_trust._canonical_hash({"schema_version": 1, "programs": programs})

        first_wire, second_wire = first.to_dict(), second.to_dict()
        with patch.object(semantics, "sorted", return_value=["z"], create=True) as ordered:
            self.assertEqual(expected({"z": second_wire}), record_trust.semantics_fingerprint(registry))
        ordered.assert_called_once()

        altered = {**second_wire, "trigger_limit": {"count": 1, "custom": True}}
        with patch.object(semantics, "dict", return_value=altered["trigger_limit"], create=True) as construct:
            self.assertEqual(
                expected({"a": first_wire, "z": altered}), record_trust.semantics_fingerprint(registry),
            )
        construct.assert_called_once_with(second.trigger_limit)

        untouched = expected({"a": first_wire, "z": second_wire})

        class OffSwitch:
            calls = 0

            def __bool__(self):
                self.calls += 1
                return False

        switch = OffSwitch()
        with patch.object(record_trust.util, "_native_canonical_enabled", switch):
            self.assertEqual(untouched, record_trust.semantics_fingerprint(registry))
        self.assertEqual(1, switch.calls)

        class InstanceReader:
            def __get__(self, instance, owner):
                if instance is None:
                    raise AssertionError("Stock proof must not execute a class descriptor")
                return lambda name: object.__getattribute__(instance, name)

        semantics.SemanticRegistry.__getattribute__ = InstanceReader()
        try:
            self.assertEqual(untouched, record_trust.semantics_fingerprint(registry))
        finally:
            del semantics.SemanticRegistry.__getattribute__

    def test_manifest_runtime_trust_copy_preserves_order_aliases_and_ownership(self):
        from quorune import record
        from quorune.model import PlayerState

        native = record._MANIFEST_BUILTIN_COPY
        if native is None:
            self.skipTest("native detached copy is unavailable")
        state = AuthoritativeCheckpointSerializationTests.state()
        state.players = {"A": PlayerState("A", "Fixture A"), "B": PlayerState("B", "Fixture B")}
        state.turn_order = ["A", "B"]
        shared = {"modes": {"z": [1], "a": [2]}, "unchanged_tuple": (1, "two")}
        trust = {"runtime_component_inventory": [shared], "semantic_handler_inventory": [shared]}
        inputs = dict(
            state=state, card_db=SimpleNamespace(metadata=lambda: {}), semantics=None,
            created_at="fixture", updated_at="fixture", replay_mode="command_replay",
            _state_hash="fixture", saved_semantics_provenance=("registry", {}),
            runtime_trust_snapshot=trust,
        )

        with patch.object(record, "_MANIFEST_BUILTIN_COPY", wraps=native) as native_copy:
            first = record.build_manifest(**inputs)
        native_copy.assert_called_once_with(trust, deepcopy_compatible=True)
        with patch.object(record, "_MANIFEST_BUILTIN_COPY", None):
            reference = record.build_manifest(**inputs)
        self.assertEqual(record.stable_json(reference), record.stable_json(first))
        detached = first["runtime_trust"]
        first_row = detached["runtime_component_inventory"][0]
        self.assertIs(first_row, detached["semantic_handler_inventory"][0])
        self.assertIs(first_row["unchanged_tuple"], shared["unchanged_tuple"])
        self.assertEqual(["z", "a"], list(first_row["modes"]))
        first_row["modes"]["z"].append(3)
        self.assertEqual([1], shared["modes"]["z"])
        shared["modes"]["z"].append(4)
        self.assertEqual([1, 3], first_row["modes"]["z"])
        self.assertEqual([1, 4], record.build_manifest(**inputs)["runtime_trust"]["runtime_component_inventory"][0]["modes"]["z"])

    def test_manifest_runtime_trust_respects_custom_deepcopy_dispatch(self):
        from quorune import record

        seen = []

        class ReadHook:
            def __deepcopy__(self, _memo):
                seen.append("value")
                return {"value": "custom"}

        value = ReadHook()
        trust = {"nested": [value, value]}
        copied = record._detach_manifest_runtime_trust(trust)
        self.assertEqual(["value"], seen)
        self.assertIs(copied["nested"][0], copied["nested"][1])

        deepcopy_list = copy._deepcopy_dispatch[list]

        def list_hook(items, memo):
            seen.append("list")
            return deepcopy_list(items, memo)

        with patch.dict(copy._deepcopy_dispatch, {list: list_hook}):
            self.assertEqual({"nested": [1]}, record._detach_manifest_runtime_trust({"nested": [1]}))
        self.assertEqual(["value", "list"], seen)

    def test_current_and_known_historical_schema_versions_keep_exact_replay_identity(self):
        from quorune.record_trust import runtime_trust_provenance, _validate_runtime_trust_provenance

        schema=json.loads((Path(__file__).resolve().parents[1]/'schemas/game-record-v3-manifest.schema.json').read_text(encoding='utf-8'))
        validator=jsonschema.Draft202012Validator(schema['properties']['runtime_trust'])
        current=runtime_trust_provenance()
        validator.validate(current)
        _validate_runtime_trust_provenance(current,context='current schema witness')
        historical={**copy.deepcopy(current),'schema_version':1}
        validator.validate(historical)
        with self.assertRaisesRegex(ValueError,'Runtime trust provenance mismatch'):
            _validate_runtime_trust_provenance(historical,context='historical declared version')
        _validate_runtime_trust_provenance(None,context='historical absent section')
        for bad in (True,False,0,3,'2',None):
            with self.subTest(version=bad),self.assertRaises(jsonschema.ValidationError):
                validator.validate({**current,'schema_version':bad})
        missing=copy.deepcopy(current);missing.pop('capability_evidence_fingerprint')
        for malformed in (missing,{**current,'skip_verification':True}):
            with self.subTest(malformed=tuple(malformed)),self.assertRaises(jsonschema.ValidationError):
                validator.validate(malformed)


class PriorManifestProjectionTests(unittest.TestCase):
    def snapshot(self, path):
        from quorune import record

        snapshot = record._PriorManifestSnapshot()
        value = {
            "game_id": "fixture", "schema_version": 3, "created_at": "prior", "final_state_hash": "state",
            "runtime_trust": {"semantic_handler_inventory": [{"operation": "fixture"}]},
            "replay": {"engine_version": "engine", "verification": "passed", "verified_commands": 2,
                       "mode": "command_replay", "card_program_fingerprints": {"example": "fingerprint"}},
        }
        record._atomic_json(path, value, _prior_manifest=snapshot)
        if snapshot._attested is None:
            self.skipTest("stock native manifest attestation is unavailable")
        return snapshot, value

    def test_prior_manifest_reuses_only_carried_fields_after_exact_file_revalidation(self):
        from quorune import record

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            snapshot, value = self.snapshot(path)
            control = path.with_name("control.json")
            record._atomic_json(control, value)
            self.assertEqual(control.read_bytes(), path.read_bytes())
            with patch.object(record, "_decode_prior_manifest", wraps=record._decode_prior_manifest) as decode:
                previous = snapshot.read(path, "fixture")
            decode.assert_not_called()
            self.assertEqual({
                "game_id": "fixture", "created_at": "prior", "final_state_hash": "state",
                "replay": {"engine_version": "engine", "verification": "passed", "verified_commands": 2},
            }, previous)

    def test_prior_manifest_decodes_external_edits_legacy_and_different_game(self):
        import os
        from quorune import record

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            snapshot, value = self.snapshot(path)
            before = path.read_bytes()
            metadata = path.stat()
            edit = before.replace(b'"created_at":"prior"', b'"created_at":"newer"')
            self.assertNotEqual(before, edit)
            self.assertEqual(len(before), len(edit))
            path.write_bytes(edit)
            os.utime(path, ns=(metadata.st_atime_ns, metadata.st_mtime_ns))
            with patch.object(record, "_decode_prior_manifest", wraps=record._decode_prior_manifest) as decode:
                current = snapshot.read(path, "fixture")
            decode.assert_called_once_with(path, edit)
            self.assertEqual("newer", current["created_at"])
            self.assertEqual(value["runtime_trust"], current["runtime_trust"])

            snapshot, value = self.snapshot(path)
            with patch.object(record, "_decode_prior_manifest", wraps=record._decode_prior_manifest) as decode:
                self.assertEqual(value, snapshot.read(path, "different-game"))
            decode.assert_called_once_with(path)

            snapshot, _ = self.snapshot(path)
            legacy = {"game_id": "fixture", "schema_version": 2, "created_at": "legacy"}
            path.write_bytes(json.dumps(legacy, indent=2).replace("\n", "\r\n").encode())
            self.assertEqual(legacy, snapshot.read(path, "fixture"))

    def test_prior_manifest_preserves_invalid_utf8_errors_and_custom_read_hooks(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "manifest.json"
            snapshot, _ = self.snapshot(path)
            path.write_bytes(b"\xff")
            with self.assertRaises(UnicodeDecodeError):
                snapshot.read(path, "fixture")

            snapshot, value = self.snapshot(path)
            original = Path.read_text
            reads = []

            def custom_read(file, *args, **kwargs):
                reads.append(file)
                return original(file, *args, **kwargs)

            with patch.object(Path, "read_text", custom_read):
                self.assertEqual(value, snapshot.read(path, "fixture"))
            self.assertEqual([path], reads)


class GameRecordV3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_format_provenance_rejects_field_drift_and_type_aliases(self):
        from quorune.model import GameConfig
        from quorune.record_state_provenance import validate_configuration

        config = GameConfig(seed=1)
        fields = dict(name="commander", review_profile="commander_review", profile="commander_duel",
                      opening_draw_step_version=1,
                      starting_life=40, free_mulligans=0, first_player_draws=False)
        manifest = dict(format=fields, trace_level="standard", player_count=2)
        validate_configuration(manifest, config, 2)
        validate_configuration(dict(manifest, seed=1), config, 2)
        for key, bad in (("name", "brawl"), ("review_profile", "traditional"),
                         ("profile", "commander_multiplayer"), ("starting_life", 40.0),
                         ("free_mulligans", False), ("first_player_draws", 0),
                         ("opening_draw_step_version", True)):
            with self.subTest(field=key):
                for edited in ({**fields, key: bad}, {k: v for k, v in fields.items() if k != key}):
                    with self.assertRaisesRegex(ValueError, f"format[.]{key}"):
                        validate_configuration(dict(manifest, format=edited), config, 2)
        for key, bad in (("player_count", 4), ("seed", True), ("trace_level", "minimal")):
            with self.subTest(field=key), self.assertRaisesRegex(ValueError, key):
                validate_configuration({**manifest, key: bad}, config, 2)

    def test_verified_load_and_replay_reject_conflicting_manifest_format(self):
        session = make_session(self.db, self.mishra, self.zimone, players=2, seed=90308)
        keep_all(session)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "format"
            session.save(path)
            manifest = path / "manifest.json"
            original = manifest.read_bytes()
            altered = json.loads(original)
            altered["format"]["name"] = "brawl"
            manifest.write_text(json.dumps(altered), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "format[.]name"):
                CommanderSession.load(self.db, path, verify_rules=True)
            with self.assertRaisesRegex(ValueError, "format[.]name"):
                replay_record(path, self.db, verify=True)
            manifest.write_bytes(original)
            self.assertTrue(replay_record(path, self.db, verify=True)["ok"])

    def test_replay_validates_capability_inputs_once_per_invocation_and_refreshes_next(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import CapabilityEvidenceError, _VALIDATION_REGISTRY

        session = make_session(self.db, self.mishra, self.zimone, players=2,
                               seed=31011, auto_pass_empty=False)
        keep_all(session)
        for _ in range(4):
            accepted = session.act(session.pending_principals()[0], {'action_id': 'pass'})
            self.assertTrue(accepted.ok, accepted.summary)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'replay-snapshot'
            session.save(path)
            with patch.object(CapabilityRegistry, 'from_path', wraps=CapabilityRegistry.from_path) as loader:
                first = replay_record(path, self.db, verify=True)
                self.assertTrue(first['ok'])
                self.assertEqual(1, loader.call_count, 'Replay repeats invariant registry validation')
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            from quorune.rules.capabilities import CapabilityRegistryError
            with patch('quorune.rules.capabilities.implementation_component_resolves', return_value=False):
                with self.assertRaisesRegex(CapabilityRegistryError, 'resolvable implementation'):
                    replay_record(path, self.db, verify=True)
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            second = replay_record(path, self.db, verify=True)
            self.assertEqual(first['final_state_hash'], second['final_state_hash'])
            with patch('quorune.rules.evidence.validate_capability_evidence_index',
                       side_effect=CapabilityEvidenceError('changed evidence between replays')):
                with self.assertRaisesRegex(CapabilityEvidenceError, 'changed evidence between replays'):
                    replay_record(path, self.db, verify=True)
            self.assertIsNone(_VALIDATION_REGISTRY.get())

    def test_session_create_validation_snapshot_ends_before_later_invocations(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import CapabilityEvidenceError, _VALIDATION_REGISTRY

        with patch.object(CapabilityRegistry, 'from_path', wraps=CapabilityRegistry.from_path) as loader:
            session = make_session(self.db, self.mishra, self.zimone, players=2,
                                   seed=31012, auto_pass_empty=False)
            self.assertEqual(1, loader.call_count)
        self.assertIsNone(_VALIDATION_REGISTRY.get())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'session-snapshot'
            session.save(path)
            with patch.object(CapabilityRegistry, 'from_path', wraps=CapabilityRegistry.from_path) as loader:
                loaded = CommanderSession.load(self.db, path)
                self.assertEqual(0, loader.call_count)
                from quorune.record import authoritative_state_hash
                self.assertEqual(authoritative_state_hash(session.state), authoritative_state_hash(loaded.state))
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            with patch('quorune.rules.evidence.validate_capability_evidence_index',
                       side_effect=CapabilityEvidenceError('changed invocation inputs')):
                with self.assertRaisesRegex(CapabilityEvidenceError, 'changed invocation inputs'):
                    make_session(self.db, self.mishra, self.zimone, players=2,
                                 seed=31013, auto_pass_empty=False)
                self.assertIsNone(_VALIDATION_REGISTRY.get())

    def test_save_validation_snapshot_covers_review_and_refreshes_after_return_or_failure(self):
        from quorune.record import authoritative_state_hash
        from quorune.rules.capabilities import CapabilityRegistry, CapabilityRegistryError
        from quorune.rules.evidence import CapabilityEvidenceError, _VALIDATION_REGISTRY
        from quorune.rules.capabilities import load_default_capability_registry
        import quorune.session as session_owner

        session = make_session(self.db, self.mishra, self.zimone, players=2,
                               seed=31014, auto_pass_empty=False)
        before = authoritative_state_hash(session.state)
        publish = session_owner.write_review_artifacts
        seen = []

        def validate_then_publish(*args, **kwargs):
            # Publication is still inside this one synchronous save. A second
            # loader must reuse its verified input, then leave no trust behind.
            seen.append(load_default_capability_registry().evidence_fingerprint)
            return publish(*args, **kwargs)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'save-snapshot'
            with patch.object(CapabilityRegistry, 'from_path', wraps=CapabilityRegistry.from_path) as loader, patch.object(
                session_owner, 'write_review_artifacts', side_effect=validate_then_publish
            ):
                session.save(path)
                self.assertEqual(1, loader.call_count, 'Save repeats invariant validation in review publication')
            self.assertEqual(1, len(seen))
            self.assertIsNotNone(seen[0])
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            self.assertEqual(before, authoritative_state_hash(session.state))
            self.assertTrue((path / 'review.json').is_file())
            with patch.object(CapabilityRegistry, 'from_path', wraps=CapabilityRegistry.from_path) as loader, patch.object(
                session_owner, 'write_review_artifacts', side_effect=AssertionError('review disabled')
            ):
                session.save(path, include_review=False)
                self.assertEqual(1, loader.call_count)
            self.assertFalse((path / 'review.json').exists())
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            with patch.object(session_owner, 'write_review_artifacts', side_effect=RuntimeError('publication failed')):
                with self.assertRaisesRegex(RuntimeError, 'publication failed'):
                    session.save(path)
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            with patch('quorune.rules.capabilities.implementation_component_resolves', return_value=False):
                with self.assertRaisesRegex(CapabilityRegistryError, 'resolvable implementation'):
                    session.save(path)
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            with patch('quorune.rules.evidence.validate_capability_evidence_index',
                       side_effect=CapabilityEvidenceError('changed inputs between saves')):
                with self.assertRaisesRegex(CapabilityEvidenceError, 'changed inputs between saves'):
                    session.save(path)
            self.assertIsNone(_VALIDATION_REGISTRY.get())
            session.save(path)
            self.assertEqual(before, authoritative_state_hash(session.state))
            self.assertTrue(replay_record(path, self.db, verify=True)['ok'])

    def test_nonsemantic_action_records_without_loading_unused_binding_registry(self):
        from quorune.record_trust import validate_command_card_programs_used

        session = make_session(self.db, self.mishra, self.zimone, players=2,
                               seed=31001, auto_pass_empty=False)
        principal = session.pending_principals()[0]
        session.packet(principal, full=True)
        registry = session.engine.semantics
        with (
            patch(
                "quorune.record_trust.load_default_capability_registry",
                side_effect=AssertionError("unused semantic provenance input"),
            ),
            patch.object(
                registry, "card_programs",
                side_effect=AssertionError("unused CardProgram catalog"),
            ),
        ):
            result = session.act(principal, {"action_id": "keep"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(1, len(session.commands))
            self.assertNotIn("programs_used", session.commands[0])
            recorded = session.commands[0]["semantics"]
            self.assertEqual([], recorded["programs_used"])
            self.assertEqual({}, recorded["card_programs_used"])
            validate_command_card_programs_used(recorded, registry, sequence=1)
            with self.assertRaisesRegex(ValueError, "CardProgram fingerprint mismatch at command 1"):
                validate_command_card_programs_used(
                    {**recorded, "card_programs_used": {"unused-program": "0" * 64}},
                    registry, sequence=1,
                )

    def test_archived_control_provenance_is_rejected_before_historical_commands(self):
        # The sanitized recipe is extracted from a genuine pre-repair record,
        # independently inspected for readable v1 payloads and hash preservation.
        # It records explicit incompatibility, not execution under the old engine.
        from quorune.record import ENGINE_VERSION, semantics_fingerprint
        from quorune.record_trust import runtime_trust_provenance
        from quorune.semantics import SemanticRegistry
        recipe = json.loads((Path(__file__).parent / 'fixtures/historical-control-provenance-recipe.json').read_text(encoding='utf-8'))
        self.assertEqual(1, recipe['control_history_version'])
        semantics = SemanticRegistry()
        historical = runtime_trust_provenance()
        historical.update(recipe['runtime_trust_fingerprints'])
        with tempfile.TemporaryDirectory() as directory:
            record_dir = Path(directory)
            manifest = {
                'schema_version': 3, 'engine_version': ENGINE_VERSION,
                'semantics_fingerprint': semantics_fingerprint(semantics),
                'runtime_trust': historical,
                'format': {'control_history_version': 1},
            }
            (record_dir / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            with patch('quorune.record.SemanticRegistry', return_value=semantics), \
                    patch('quorune.record.read_initial_checkpoint') as checkpoint:
                with self.assertRaisesRegex(ValueError, recipe['current_replay_disposition']):
                    replay_record(record_dir, self.db, verify=True)
                checkpoint.assert_not_called()

    def test_archived_cleanup_descriptor_is_readable_but_execution_provenance_is_rejected(self):
        from quorune.record import ENGINE_VERSION, semantics_fingerprint
        from quorune.record_trust import runtime_trust_provenance
        from quorune.semantics import SemanticRegistry, SemanticProgram
        from quorune.util import stable_json
        import hashlib
        recipe = json.loads((Path(__file__).parent / 'fixtures/historical-cleanup-provenance-recipe.json').read_text(encoding='utf-8'))
        self.assertTrue(recipe['base_execution_verified'])
        old = recipe['historical_descriptor']
        self.assertEqual(old, SemanticProgram.from_dict(old).to_dict())
        self.assertEqual(recipe['historical_descriptor_sha256'], hashlib.sha256(stable_json(old).encode()).hexdigest())
        semantics = SemanticRegistry()
        historical = runtime_trust_provenance()
        historical.update(recipe['runtime_trust_fingerprints'])
        with tempfile.TemporaryDirectory() as directory:
            record_dir = Path(directory)
            manifest = {'schema_version': 3, 'engine_version': ENGINE_VERSION,
                'semantics_fingerprint': semantics_fingerprint(semantics), 'runtime_trust': historical}
            (record_dir / 'manifest.json').write_text(json.dumps(manifest), encoding='utf-8')
            with patch('quorune.record.SemanticRegistry', return_value=semantics), \
                    patch('quorune.record.read_initial_checkpoint') as checkpoint:
                with self.assertRaisesRegex(ValueError, recipe['current_replay_disposition']):
                    replay_record(record_dir, self.db, verify=True)
                checkpoint.assert_not_called()

    def test_pre_rebrand_runtime_identity_namespace_remains_stable(self):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=30,
            auto_pass_empty=False,
        )
        session.engine.state.game_id = "legacy-game"
        self.assertEqual(
            "ca79a4cafc575ec88c6e032576fb5bfc",
            session.engine._stable_runtime_id("stack", "S1"),
        )

    def test_v3_save_omits_raw_capabilities_and_replays(self):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=31,
            auto_pass_empty=False,
        )
        principal = session.pending_principals()[0]
        packet = session.packet(principal, full=True)
        raw_token = packet["decision"]["cap"]
        result = session.act(
            principal,
            {
                "action_id": "keep",
                "reason": "Functional opening hand.",
                "plan": ["develop mana"],
                "confidence": 0.9,
                "model_id": "test-pilot",
            },
        )
        self.assertTrue(result.ok, result.summary)
        seat_log = session.decisions[0]
        self.assertTrue(
            all(
                item["id"].startswith("A")
                for item in seat_log["decision_context"]["hand"]
            )
        )
        self.assertIsNotNone(seat_log["projected_state_hash"])
        self.assertLessEqual(len(seat_log["reason"]), 160)
        pending_principal = session.pending_principals()[0]
        old_pending_token = session.engine.permissions.capability_for(pending_principal).token

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "game"
            session.save(record_dir)
            expected = {
                "manifest.json",
                "checkpoint.json",
                "commands.jsonl",
                "events.jsonl",
                "decisions.jsonl",
                "review.json",
                "review.md",
                "initial-checkpoint.json.gz",
            }
            self.assertTrue(expected.issubset({path.name for path in record_dir.iterdir()}))
            self.assertFalse((record_dir / "game.json").exists())
            for path in record_dir.iterdir():
                if path.suffix == ".gz" or not path.is_file():
                    continue
                self.assertNotIn(raw_token, path.read_text(encoding="utf-8"))
            with gzip.open(record_dir / "initial-checkpoint.json.gz", "rt", encoding="utf-8") as handle:
                self.assertNotIn(raw_token, handle.read())
            checkpoint = json.loads((record_dir / "checkpoint.json").read_text(encoding="utf-8"))
            self.assertEqual(checkpoint["state"]["capabilities"], {})
            self.assertTrue(
                all(not item["id"].startswith("c_") for item in checkpoint["active_capabilities"])
            )
            manifest_path = record_dir / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_schema = json.loads(
                (
                    Path(__file__).resolve().parents[1]
                    / "schemas"
                    / "game-record-v3-manifest.schema.json"
                ).read_text(encoding="utf-8")
            )
            jsonschema.Draft202012Validator(manifest_schema).validate(manifest)
            self.assertEqual(2, manifest["card_programs"]["schema_version"])
            self.assertEqual(
                session.engine.semantics.card_program_fingerprints(),
                manifest["card_programs"]["fingerprints"],
            )
            self.assertEqual(
                set(manifest["card_programs"]["fingerprints"]),
                set(manifest["card_programs"]["trust"]),
            )
            self.assertEqual(
                64,
                len(
                    manifest["runtime_trust"][
                        "capability_evidence_fingerprint"
                    ]
                ),
            )
            inventory = manifest["runtime_trust"]["runtime_component_inventory"]
            self.assertEqual(runtime_component_inventory(), inventory)
            inventory_ids = {item["handler_id"] for item in inventory}
            self.assertTrue(
                {
                    "continuous.basic_land_type.add_all_lands.v1",
                    DRAW_INSTRUCTION_MULTIPLIER_HANDLER_ID,
                    DRAW_MAXIMUM_HANDLER_ID,
                }.issubset(inventory_ids)
            )
            semantic_inventory = manifest["runtime_trust"][
                "semantic_handler_inventory"
            ]
            self.assertEqual(
                default_semantic_handler_registry().inventory(),
                semantic_inventory,
            )
            self.assertTrue(
                {
                    "effect.zone-attachment.reanimate_attached_creature_aura.v1",
                    "generic.fixed-counter-placement-set.v1",
                    "generic.fixed-player-counter-placement.v1",
                }.issubset(
                    {item["handler_id"] for item in semantic_inventory}
                ),
            )
            self.assertEqual(
                64,
                len(
                    manifest["runtime_trust"][
                        "semantic_handler_registry_fingerprint"
                    ]
                ),
            )
            command = json.loads(
                (record_dir / "commands.jsonl").read_text(encoding="utf-8")
            )
            self.assertEqual(
                2, command["semantics"]["card_program_schema_version"]
            )
            self.assertEqual({}, command["semantics"]["card_programs_used"])
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"])
            self.assertEqual(replay["commands"], 1)
            fingerprint_key = next(
                iter(manifest["card_programs"]["fingerprints"])
            )
            original_runtime_fingerprint = manifest["runtime_trust"][
                "runtime_component_registry_fingerprint"
            ]
            manifest["runtime_trust"][
                "runtime_component_registry_fingerprint"
            ] = "0" * 64
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "Runtime trust provenance mismatch"
            ):
                replay_record(record_dir, self.db, verify=True)
            manifest["runtime_trust"][
                "runtime_component_registry_fingerprint"
            ] = original_runtime_fingerprint
            original_basis = manifest["card_programs"]["trust"][
                fingerprint_key
            ]["trust_basis"]
            manifest["card_programs"]["trust"][fingerprint_key][
                "trust_basis"
            ] = "provisional"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "CardProgram trust provenance mismatch"
            ):
                replay_record(record_dir, self.db, verify=True)
            manifest["card_programs"]["trust"][fingerprint_key][
                "trust_basis"
            ] = original_basis
            manifest["card_programs"]["fingerprints"][fingerprint_key] = (
                "0" * 64
            )
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "CardProgram fingerprint mismatch"
            ):
                replay_record(record_dir, self.db, verify=True)
            manifest["card_programs"]["fingerprints"][fingerprint_key] = (
                session.engine.semantics.card_program_fingerprints()[
                    fingerprint_key
                ]
            )
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            manifest["card_programs"] = "malformed"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(
                ValueError, "CardProgram section is malformed"
            ):
                replay_record(record_dir, self.db, verify=True)
            manifest["card_programs"] = {
                "schema_version": 2,
                "fingerprints": (
                    session.engine.semantics.card_program_fingerprints()
                ),
            }
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            loaded = CommanderSession.load(
                self.db,
                record_dir,
                semantics_path=record_dir / "semantics.json",
            )
            next_principal = loaded.pending_principals()[0]
            refreshed = loaded.packet(next_principal, full=True)["decision"]["cap"]
            self.assertNotEqual(refreshed, old_pending_token)

    def test_trace_levels_remove_bookkeeping_but_debug_retains_it(self):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=2,
            auto_pass_empty=False,
        )
        event = next(event for event in session.state.events if event.code == "card.draw.private")
        self.assertIsNotNone(event_for_trace(event, "debug"))
        self.assertIsNotNone(event_for_trace(event, "standard"))
        self.assertIsNone(event_for_trace(event, "minimal"))
        session.engine._log("A", "priority.pass", "A passed priority.", importance=0)
        pass_event = session.state.events[-1]
        self.assertIsNotNone(event_for_trace(pass_event, "debug"))
        self.assertIsNone(event_for_trace(pass_event, "standard"))
        self.assertIsNone(event_for_trace(pass_event, "minimal"))

    def test_rejected_attempt_is_a_decision_but_not_a_replay_command(self):
        from quorune.sealed_journal import SealedJournal

        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=12,
            auto_pass_empty=False,
        )
        principal = session.pending_principals()[0]
        session.decisions = SealedJournal(session.decisions)
        session.packet(principal, full=True)
        result = session.act(
            principal,
            {
                "action_id": "cast:not-a-real-object",
                "reason": "Intentional invalid-action regression.",
            },
        )
        self.assertFalse(result.ok)
        self.assertEqual(len(session.commands), 0)
        self.assertEqual(len(session.decisions), 1)
        self.assertFalse(session.decisions[0]["accepted"])
        self.assertEqual(session.pending_principals()[0], principal)
        self.assertTrue(session.act(principal, {"action_id": "keep"}).ok)
        self.assertEqual(1, session.decisions[-1]["retry_count"])

    def test_inspect_and_migrate_synthetic_v2_fixture(self):
        with tempfile.TemporaryDirectory() as temporary:
            fixture = Path(temporary) / "synthetic-v2.json"
            source = make_session(
                self.db,
                self.mishra,
                self.zimone,
                players=2,
                seed=32,
                auto_pass_empty=False,
            )
            keep_all(source)
            source.state.game_over = True
            source.state.winner = "A"
            source.state.save(fixture)
            inspection = inspect_game(fixture)
            self.assertEqual(inspection["record_version"], 2)
            self.assertGreater(inspection["events"], 0)

            output = Path(temporary) / "migrated"
            manifest = migrate_v2_game(fixture, output, self.db)
            replay = replay_record(output, self.db, verify=True)
            self.assertTrue(replay["ok"])
            self.assertEqual(replay["mode"], "legacy_snapshot")
            self.assertEqual("complete", manifest["status"])
            manifest["format"]["profile"] = "commander_multiplayer"
            (output / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "format[.]profile"):
                replay_record(output, self.db, verify=True)


if __name__ == "__main__":
    unittest.main()
