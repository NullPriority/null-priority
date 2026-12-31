"""Characteristic memoization is a pure read frame, never a state revision cache."""

import unittest
import gc
import weakref
from types import SimpleNamespace
from unittest.mock import Mock, patch

from quorune.characteristic_read_frames import characteristic_read_frame, memoized_characteristic_read


class CharacteristicReadFrameTests(unittest.TestCase):
    def test_cold_library_facts_keep_complete_detached_cache(self):
        from quorune import characteristic_read_frames as frames
        from quorune.characteristic_evaluation import evaluate_card_characteristics
        from quorune.model import CardInstance

        card = CardInstance("card", "incarnation", "fixture-library", "Synthetic", "A", "A", "library")
        base = {"name": "Synthetic", "type_line": "Creature", "keywords": ["Flying", "Flying"],
                "colors": ["U"], "mana_value": 2, "power": "2", "toughness": "3", "oracle_text": "Fixture",
                "ability_fragments": [], "activated_abilities": []}
        fields = ("type_line", "keywords", "colors", "mana_value", "power", "toughness")
        previous = evaluate_card_characteristics(card, base)
        host = object()
        key = ("card", id(card))
        read = lambda: evaluate_card_characteristics(card, base, _retain_unlayered_library=True)
        with characteristic_read_frame(host):
            selected, temporary_pt = memoized_characteristic_read(host, key, read, library_fields=fields)
            self.assertEqual({name: previous[name] for name in fields}, selected)
            self.assertIsNone(temporary_pt)
            selected["keywords"].append("Haste")
            base["colors"].append("G")
            complete, _ = memoized_characteristic_read(host, key, lambda: self.fail("complete cache entry lost"))
            self.assertEqual(previous, complete)
            self.assertEqual("Fixture", complete["oracle_text"])
            self.assertIsInstance(read(), frames.DetachedLibraryEvaluation)

    def test_library_facts_preserve_layered_descriptor_and_custom_copy_fallbacks(self):
        from quorune.ability_fragments import AbilityFragmentError
        from quorune.characteristic_evaluation import evaluate_card_characteristics
        from quorune.continuous_effects import ContinuousEffect, ContinuousOperation, Layer
        from quorune.model import CardInstance

        card = CardInstance("card", "incarnation", "fixture-library", "Synthetic", "A", "A", "library")
        base = {"name": "Synthetic", "type_line": "Creature", "keywords": [], "colors": ["U"],
                "mana_value": 2, "power": "2", "toughness": "3", "ability_fragments": [], "activated_abilities": []}
        colorless = ContinuousEffect(
            effect_id="synthetic-color", source_id="other", layer=Layer.COLOR, sublayer="5", timestamp=1,
            operations=(ContinuousOperation("remove_all_colors"),),
        )
        layered = evaluate_card_characteristics(card, base, runtime_effects=(colorless,), _retain_unlayered_library=True)
        self.assertEqual([], layered["colors"])
        self.assertEqual(evaluate_card_characteristics(card, base, runtime_effects=(colorless,)), layered)

        for request in (False, True):
            malformed = {**base, "ability_fragments": [{"kind": "synthetic-invalid"}]}
            with self.assertRaisesRegex(AbilityFragmentError, "exactly kind and value"):
                evaluate_card_characteristics(card, malformed, _retain_unlayered_library=request)

        calls = []

        class CopyAware:
            def __deepcopy__(self, memo):
                calls.append(memo)
                return "copied extension"

        fallback = evaluate_card_characteristics(card, {**base, "extension": CopyAware()}, _retain_unlayered_library=True)
        self.assertEqual("copied extension", fallback["extension"])
        self.assertEqual(1, len(calls))

    def test_ordered_membership_preserves_identity_and_custom_sequence_hooks(self):
        from quorune import native_rules

        class Row:
            def __eq__(self, other):
                raise AssertionError("membership must use object identity")

        first, second = Row(), Row()
        snapshot = (first, second)
        calls = []

        class CustomRows(list):
            def __len__(self):
                calls.append("length")
                return super().__len__()

            def __iter__(self):
                calls.append("iterate")
                return super().__iter__()

        current = CustomRows(snapshot)
        native = native_rules._native_same_ordered_objects
        if native is not None:
            self.assertIsNone(native(current, snapshot))
            self.assertEqual(calls, [])
            self.assertTrue(native([first, second], snapshot))
            self.assertTrue(native(snapshot, snapshot))
            self.assertFalse(native((second, first), snapshot))
            self.assertFalse(native([first, Row()], snapshot))
            self.assertFalse(native([first], snapshot))
        self.assertTrue(native_rules.same_ordered_objects(current, snapshot))
        self.assertEqual(calls, ["length", "iterate"])
        self.assertFalse(native_rules.same_ordered_objects([second, first], snapshot))
        with patch.object(native_rules, "_native_same_ordered_objects", None), self.assertRaises(TypeError):
            native_rules.same_ordered_objects([second, first], snapshot)

    def test_prepared_object_table_is_refreshed_when_the_same_list_changes_order(self):
        from quorune.characteristic_read_frames import read_native_object_table

        first, second = object(), object()
        rows = [first, second]

        def read():
            return read_native_object_table(rows, False, False, False, lambda *_: tuple(rows))

        with characteristic_read_frame(SimpleNamespace()):
            for _ in range(2):
                self.assertIsNone(read())
            original = read()
            self.assertEqual(original, (first, second))
            self.assertIs(read(), original)
            rows.reverse()
            for _ in range(2):
                self.assertIsNone(read())
            self.assertEqual(read(), (second, first))

    def test_type_line_cache_returns_detached_sets_and_respects_custom_strings(self):
        from quorune.characteristic_evaluation import type_parts

        line = "Legendary Creature — Time Lord Urza’s"
        expected = ({"creature"}, {"time lord", "urza's"}, {"legendary"})
        types, subtypes, supertypes = type_parts(line)
        self.assertEqual(expected, (types, subtypes, supertypes))
        types.clear()
        subtypes.add("wizard")
        supertypes.add("snow")
        self.assertEqual(expected, type_parts(line))

        class CustomLine(str):
            def replace(self, old, new, count=-1):
                return "Snow Artifact"

        self.assertEqual(({"artifact"}, set(), {"snow"}), type_parts(CustomLine(line)))

    def test_registered_observer_does_not_prepare_an_unneeded_battlefield_scan(self):
        from unittest.mock import Mock

        from quorune import native_observer_interest as owner
        from quorune.model import CardInstance
        from quorune.semantics import SemanticProgram, SemanticRegistry
        from quorune.state_trigger_model import STATE_TRIGGER_EVENT

        if owner.native is None:
            self.skipTest("Native rules extension is not installed")
        registry = SemanticRegistry(include_builtin_packs=False)
        source = CardInstance(object_id="object", ref="public", oracle_id="registered-source",
                              printed_name="Synthetic", owner="A", controller="A", zone="battlefield")
        registry.put(SemanticProgram(key="registered", label="Synthetic", oracle_id=source.oracle_id,
                                     ability_id="trigger:state", active_zone="battlefield", event=STATE_TRIGGER_EVENT))
        host = SimpleNamespace(semantics=registry, _read_compiled_base=Mock(),
                               _battlefield_program_characteristic_effects=Mock())
        with characteristic_read_frame(host):
            self.assertFalse(owner.can_skip_state_observer(host, source))
            self.assertFalse(owner.can_skip_state_observer(host, source))
        host._read_compiled_base.assert_not_called()
        host._battlefield_program_characteristic_effects.assert_not_called()

    def test_state_observer_keeps_annotations_that_can_change_ability_presence(self):
        from quorune import native_observer_interest as owner
        from quorune.loyalty_usage import LOYALTY_TURN_MARKER_FIELD
        from quorune.model import CardInstance
        from quorune.semantics import SemanticRegistry

        source = CardInstance(object_id="object", ref="public", oracle_id="plain-source",
                              printed_name="Synthetic", owner="A", controller="A", zone="battlefield")
        source.annotations.update({"loyalty_initialized": True, LOYALTY_TURN_MARKER_FIELD: 2})
        host = SimpleNamespace(
            semantics=SemanticRegistry(include_builtin_packs=False),
            state=SimpleNamespace(continuous_effects=()),
            _read_compiled_base=lambda _source: {},
            _battlefield_program_characteristic_effects=lambda **_options: (),
            _effective_static_component_key_map=lambda: {},
        )
        with characteristic_read_frame(host):
            self.assertTrue(owner.can_skip_state_observer(host, source))
            source.annotations["granted_ability_fragments"] = []
            self.assertFalse(owner.can_skip_state_observer(host, source))

    def test_live_tap_discovery_keeps_positive_observers_and_custom_readers(self):
        import sys

        from common import DB_PATH
        from quorune.carddb import CardDatabase
        from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin
        from quorune.engine import CommanderEngine
        from quorune.model import CardInstance, GameConfig, GameState, PlayerState
        from quorune.native_rules import native
        from quorune.semantics import SemanticProgram, SemanticRegistry
        from quorune.trigger_discovery import _event_programs_for_source, dispatch_semantic_event

        if native is None:
            self.skipTest("Native rules extension is not installed")
        source = CardInstance("probe", "P-probe", "custom-token:probe", "Synthetic Observer", "A", "A", "battlefield")
        player = PlayerState("A", "Pilot")
        player.zones["battlefield"].append(source.object_id)
        state = GameState(
            game_id="tap-observer-fixture", config=GameConfig(seed=1),
            players={"A": player, "B": PlayerState("B", "Opponent")},
            cards={source.object_id: source}, deck_names={}, commander_oracle_ids={},
            turn_order=["A", "B"], current_turn=None, last_normal_turn_player=None,
        )
        registry = SemanticRegistry(include_builtin_packs=False)
        catalog = CardDatabase(DB_PATH)
        self.addCleanup(catalog.close)
        engine = CommanderEngine(catalog, state, registry)
        read_code = CharacteristicEvaluationHostMixin._effective_card_data.__code__

        def discover(event):
            reads = []

            def observe(frame, call, _):
                if (call == "call" and frame.f_code is read_code
                        and frame.f_back.f_code is _event_programs_for_source.__code__):
                    reads.append(frame.f_locals["value"].object_id)

            previous = sys.getprofile()
            batch = []
            try:
                sys.setprofile(observe)
                dispatch_semantic_event(
                    engine, event, {"card": source.ref}, sources=(source,), trigger_batch=batch,
                )
            finally:
                sys.setprofile(previous)
            return reads, [item.semantic_key for item in batch]

        for event in ("permanent.tap", "permanent.untap"):
            with self.subTest(event=event):
                self.assertEqual(([], []), discover(event))
                program = registry.put(SemanticProgram(
                    key=event, label="Synthetic Trigger", oracle_id=source.oracle_id,
                    ability_id="trigger:tap-observer", active_zone="battlefield", event=f"{event}.self",
                ))
                self.assertEqual(([source.object_id], [program.key]), discover(event))
                registry.remove(program.key)

        with patch.object(engine, "_effective_card_data", wraps=engine._effective_card_data) as read:
            self.assertEqual(([], []), discover("permanent.tap"))
        read.assert_called_once_with(source)
        with patch.object(catalog, "by_oracle_id", wraps=catalog.by_oracle_id):
            self.assertEqual(([source.object_id], []), discover("permanent.untap"))

    def test_native_snapshot_reuses_stock_enum_leaves_and_honors_instance_copy_hooks(self):
        from enum import IntEnum
        from quorune.native_rules import native
        from quorune.transaction_snapshot import _FROZEN_COPY_PROTOCOL

        class PrintedLayer(IntEnum):
            TYPE = 1
            ABILITY = 2

        def unexpected_copy(*args):
            self.fail("Stock enum leaves should stay inside the native snapshot")

        def copy_rows(copier):
            return native.copy_characteristic_snapshot(
                [PrintedLayer.TYPE, PrintedLayer.ABILITY], copier, frozen_slots=_FROZEN_COPY_PROTOCOL,
            )

        self.assertIs(PrintedLayer.TYPE, copy_rows(unexpected_copy)[0])
        from copy import deepcopy
        with patch.object(PrintedLayer.TYPE, "__deepcopy__", lambda _: PrintedLayer.ABILITY, create=True):
            self.assertIs(PrintedLayer.ABILITY, copy_rows(deepcopy)[0])

    def test_frozen_slot_snapshot_copies_cycles_and_honors_replaced_copy_hooks(self):
        from copy import deepcopy
        from dataclasses import dataclass
        from quorune.characteristic_read_frames import _copy_root_read
        from quorune.transaction_snapshot import frozen_snapshot_protocol

        @dataclass(frozen=True, slots=True)
        class Snapshot:
            first: object
            second: object

        self.assertIsNotNone(frozen_snapshot_protocol(deepcopy))
        shared = []
        stock = Snapshot(shared, shared)
        shared.append(stock)
        copied = _copy_root_read(stock)
        self.assertIsNot(copied, stock)
        self.assertIs(copied.first, copied.second)
        self.assertIs(copied.first[0], copied)
        self.assertIsNot(copied.first, shared)

        class InstallsHook:
            def __deepcopy__(self, memo):
                Snapshot.__setstate__ = lambda target, fields: (
                    object.__setattr__(target, 'first', fields[0]),
                    object.__setattr__(target, 'second', 'late hook'),
                )
                return self

        original = Snapshot.__setstate__
        try:
            copied = _copy_root_read(Snapshot(InstallsHook(), []))
            self.assertEqual('late hook', copied.second)
        finally:
            Snapshot.__setstate__ = original

        with patch.object(Snapshot, '__deepcopy__', lambda *_: 'custom', create=True):
            self.assertEqual('custom', _copy_root_read(stock))

    def test_optional_native_read_copy_preserves_aliases_and_detaches_mutation(self):
        from quorune import characteristic_read_frames as owner

        native = owner._quorune_rules_native
        if native is None:
            self.skipTest("Native rules extension is not installed")
        host = SimpleNamespace()
        shared = []
        original = {"one": shared, "two": shared}
        with patch.object(native, "copy_characteristic_snapshot", wraps=native.copy_characteristic_snapshot) as clone:
            with characteristic_read_frame(host):
                returned = memoized_characteristic_read(host, ("model",), lambda: original)
                returned["one"].append("external mutation")
                copied = memoized_characteristic_read(host, ("model",), lambda: None)
        self.assertEqual(clone.call_count, 2)
        self.assertIs(copied["one"], copied["two"])
        self.assertIsNot(shared, copied["one"])
        self.assertEqual(copied["one"], [])

    def test_fixed_mana_provider_scan_shares_board_reads_until_the_scan_returns(self):
        from quorune.triggered_mana import fixed_mana_providers

        cards = [
            SimpleNamespace(object_id=name, zone_timestamp=index, phased_out=False)
            for index, name in enumerate(("first", "second"))
        ]
        program = SimpleNamespace(key="fixture-provider")
        class ProviderProbe(SimpleNamespace):
            def _effective_card_selection(self, card, selection):
                self.selection = selection
                return read_card(card)

        host = ProviderProbe(
            state=SimpleNamespace(continuous_effects=[]),
            semantics=SimpleNamespace(programs_for_event=lambda event: (program,)),
            semantic_program_is_current_trusted=lambda entry: True,
            _semantic_event_sources=lambda **kwargs: cards,
        )
        board = ["initial"]
        builds = []
        seen = []

        def read_board():
            builds.append(board[0])
            return board[0]

        def read_card(card):
            seen.append((card.object_id, memoized_characteristic_read(host, ("board",), read_board)))
            return {"ability_fragments": ()}

        host._effective_card_data = Mock(side_effect=read_card)
        with patch("quorune.triggered_mana.fixed_triggered_mana_spec", return_value=object()):
            self.assertEqual((), fixed_mana_providers(host))
            board[0] = "changed"
            self.assertEqual((), fixed_mana_providers(host))
        self.assertEqual(["initial", "changed"], builds)
        self.assertEqual(("ability_fragments",), host.selection)
        host._effective_card_data.assert_not_called()
        self.assertEqual(
            [("first", "initial"), ("second", "initial"), ("first", "changed"), ("second", "changed")],
            seen,
        )

    def test_zone_replacement_subject_reads_current_data_only_without_a_supplied_snapshot(self):
        from quorune.characteristic_evaluation import type_parts
        from quorune.semantic_runtime.zone_replacement_inputs import zone_change_subject_characteristics

        live = {"type_line": "Artifact", "colors": []}
        supplied = {"type_line": "Creature", "colors": ["B"]}
        card = SimpleNamespace(object_id="entrant", zone="hand", owner="A")
        host = SimpleNamespace(_effective_card_data=lambda card: live, _type_parts=type_parts)
        with patch.object(host, "_effective_card_data", wraps=host._effective_card_data) as read:
            snapshot, _, card_types, _, _ = zone_change_subject_characteristics(
                host, card, "graveyard", {card.object_id: supplied}, {},
            )
            self.assertEqual({"creature"}, card_types)
            self.assertEqual(supplied, snapshot)
            self.assertIsNot(supplied, snapshot)
            empty, *_ = zone_change_subject_characteristics(
                host, card, "graveyard", {card.object_id: {}}, {},
            )
            self.assertEqual({}, empty)
            read.assert_not_called()

            current, _, card_types, _, _ = zone_change_subject_characteristics(host, card, "graveyard", {}, {})
            self.assertEqual({"artifact"}, card_types)
            self.assertEqual(live, current)
            read.assert_called_once_with(card)

    def test_each_mana_step_shares_validation_reads_before_its_own_mutation(self):
        from quorune.characteristic_evaluation import type_parts
        from quorune.mana import ManaMode
        from quorune.mana_activation import complete_mana_plan_activations

        host = SimpleNamespace(state=SimpleNamespace(players={"A": SimpleNamespace(stats={}, mana_pool={})}))
        card = SimpleNamespace(zone="battlefield", ref="source", object_id="source", tapped=False)
        host._resolve_object = lambda *args, **kwargs: card
        host._type_parts = type_parts
        source_types = ["Snow Land"]
        reads = []
        committed_snow_flags = []

        def compute():
            reads.append(source_types[0])
            return {"type_line": source_types[0]}

        def read_card(_card):
            return memoized_characteristic_read(host, ("fixture-mana-source", card.object_id), compute)

        def modes(*args):
            self.assertEqual(source_types[0], read_card(card)["type_line"])
            return ()

        def commit(_host, _seat, _card, _mode, _bundle, _restriction, snow_source, **_kwargs):
            committed_snow_flags.append(snow_source)
            source_types[0] = "Land"

        host._effective_card_data = read_card
        mode = ManaMode(bundle={"C": 1})
        with (
            patch("quorune.mana_activation._mana_plan_modes", side_effect=modes),
            patch("quorune.mana_activation._selected_plan_mode", return_value=(mode, None)),
            patch("quorune.mana_activation._commit_plan_mode", side_effect=commit),
        ):
            step = {"source": card.ref, "bundle": {"C": 1}}
            from quorune.cost_payments import _requested_cost_plan

            with _requested_cost_plan(host, "A", None, [step, step]):
                complete_mana_plan_activations(host, "A", [step, step])

        self.assertEqual(["Snow Land", "Land"], reads)
        self.assertEqual([True, False], committed_snow_flags)

    def test_priority_catalog_reuses_only_its_current_pure_read_and_ends_before_mutation(self):
        import quorune.rules.action_catalog as catalog
        host=SimpleNamespace(state=SimpleNamespace(players={}),active_seats=(),_check_priority=lambda _seat:None);value={'power':1};calls=[]
        def read():calls.append(value['power']);return dict(value)
        def offers(*_args):
            first=memoized_characteristic_read(host,'current-characteristic',read)
            second=memoized_characteristic_read(host,'current-characteristic',read)
            self.assertEqual(first,second);return [],[],[]
        def abilities(*_args):offers();return [],[],[],[]
        with patch.object(catalog,'_cast_offers',side_effect=offers),patch.object(catalog,'_land_offers',return_value=([],[])),\
                patch.object(catalog,'_ability_offers',side_effect=abilities),patch.object(catalog,'_turn_face_up_offers',return_value=([],[])),\
                patch.object(catalog,'_suspend_offers',return_value=([],[])),patch.object(catalog,'_staged_cast_offers',return_value=([],[])),\
                patch.object(catalog,'priority_actions_with_mana_undo',return_value=[]),patch.object(catalog,'_concede_offer',return_value={'id':'concede'}):
            expected=catalog.build_priority_action_catalog.__wrapped__(host,'A');self.assertEqual([1,1,1,1],calls)
            calls.clear();self.assertEqual(expected,catalog.build_priority_action_catalog(host,'A'));self.assertEqual([1],calls)
            value['power']=4;catalog.build_priority_action_catalog(host,'A');self.assertEqual([1,4],calls)

    def test_battlefield_mana_reuses_current_read_without_crossing_spend_or_hand_windows(self):
        from quorune.mana import ManaMode, ManaSource
        from quorune import mana_source_discovery as owner

        hidden = SimpleNamespace(object_id="hand", logical_object_id="hand-incarnation")
        state = SimpleNamespace(
            revision=1, players={"A": SimpleNamespace(zones={"hand": ["hand"]})},
            cards={"hand": hidden, "land": SimpleNamespace()},
        )
        host = SimpleNamespace(
            state=state, _mana_restriction_allows=lambda restriction, context: restriction == f"{context}_spell_only",
        )
        land = ManaSource("land", "land", "Land", (ManaMode({"G": 1}, restriction="creature_spell_only"),))
        hand = ManaSource("hand", "hand", "Hand", (ManaMode({"U": 1}),))

        def hand_candidates(*_args):
            window = owner._hand_mana_window.get()
            return [] if window is not None and not window[1] else [hand]

        with (
            patch.object(owner, "_discover_battlefield_mana_sources", side_effect=lambda *_: ([land], set())) as discover,
            patch.object(owner, "_discover_hand_mana_sources", side_effect=hand_candidates),
            patch.object(owner, "fixed_mana_providers", return_value=()) as providers,
            patch.object(
                owner, "modes_with_triggered_mana",
                side_effect=lambda host, seat, source, modes, providers, **kwargs: modes,
            ),
        ):
            with characteristic_read_frame(host):
                allowed = owner.available_mana_sources(host, "A", spend_context="creature")
                denied = owner.available_mana_sources(host, "A", spend_context="artifact")
                unspendable = owner.available_mana_sources(
                    host, "A", spend_context="artifact", include_unspendable=True,
                )
                self.assertEqual(["land", "hand"], [source.ref for source in allowed])
                self.assertEqual(["hand"], [source.ref for source in denied])
                self.assertFalse(unspendable[0].modes[0].base_fundable)
                allowed[0].modes[0].bundle["G"] = 9
                fresh = owner.available_mana_sources(host, "A", spend_context="creature")
                self.assertEqual({"G": 1}, fresh[0].modes[0].bundle)

                with owner.capture_hand_mana_window(host, "A", reserved_source=hidden):
                    restricted = owner.available_mana_sources(host, "A", spend_context="creature")
                self.assertEqual(["land"], [source.ref for source in restricted])
                self.assertEqual(1, discover.call_count)
                self.assertEqual(1, providers.call_count)

                state.revision += 1
                owner.available_mana_sources(host, "A", spend_context="creature")
                self.assertEqual(2, discover.call_count)

            owner.available_mana_sources(host, "A", spend_context="creature")
            self.assertEqual(3, discover.call_count)

    def test_target_candidate_protection_reuses_board_reads_only_within_one_scan(self):
        from quorune.selection.targeting import TargetSelectionOwnerMixin
        from quorune import target_restrictions

        reads = []
        protected = False

        def calculate_protection():
            reads.append(protected)
            return protected

        class Host(TargetSelectionOwnerMixin):
            def _target_candidate_rows(self, controller, group):
                return [{"ref": "first"}, {"ref": "second"}]

            def _target_row_matches(self, controller, group, row, **kwargs):
                return not memoized_characteristic_read(self, "fixture-target-protection", calculate_protection)

        host = Host()
        with patch.object(target_restrictions, "current_target_prohibitions", return_value=()):
            self.assertEqual(["first", "second"], host._target_candidates("A", None, record_optimization=False))
            protected = True
            self.assertEqual([], host._target_candidates("A", None, record_optimization=False))
        self.assertEqual([False, True], reads)

    def test_object_name_fallback_shares_a_current_battlefield_read(self):
        from quorune.selection.target_query import resolve_object
        from quorune.errors import GameRuleError

        cards = {
            ref: SimpleNamespace(object_id=ref, ref=ref, printed_name="Printed card", face_down=False,
                                 zone="battlefield", controller="A", owner="A")
            for ref in ("O1", "O2")
        }
        host = SimpleNamespace(state=SimpleNamespace(cards=cards), _require_seat=lambda seat: None)
        names = {"O1": "First", "O2": "Second"}
        reads = []

        def current_names():
            reads.append(dict(names))
            return names

        host.display_name = lambda ref: memoized_characteristic_read(host, "fixture-names", current_names)[ref]
        self.assertIs(cards["O2"], resolve_object(host, "A", "Second", zones={"battlefield"}))
        self.assertEqual(1, len(reads))
        names["O2"] = "Changed"
        with self.assertRaises(GameRuleError):
            resolve_object(host, "A", "Second", zones={"battlefield"})
        self.assertEqual(2, len(reads))
        self.assertIs(cards["O2"], resolve_object(host, "A", "O2", zones={"battlefield"}))
        self.assertEqual(2, len(reads))

    def test_counter_removal_source_discovery_shares_one_post_commit_read(self):
        from quorune.counter_removal_events import capture_counter_removal_events
        from quorune import trigger_discovery

        sources = (object(), object())
        host = SimpleNamespace(_semantic_event_sources=lambda **kwargs: sources)
        transition = SimpleNamespace(subject_kind="permanent", applied_delta=-1, expected_zone="battlefield")
        counters = [1]
        reads = []

        def current_board():
            reads.append(counters[0])
            return counters[0]

        def programs(*args, **kwargs):
            memoized_characteristic_read(host, "fixture-counter-board", current_board)
            return "battlefield", {}, []

        with patch.object(trigger_discovery, "_event_programs_for_source", side_effect=programs):
            self.assertIsNone(capture_counter_removal_events(host, (transition,)))
            counters[0] = 0
            self.assertIsNone(capture_counter_removal_events(host, (transition,)))
        self.assertEqual([1, 0], reads)

    def test_spec_capabilities_pin_only_default_discovery_and_follow_refresh(self):
        from pathlib import Path
        from quorune.characteristic_read_frames import pinned_oracle_program_reads
        from quorune.compiler import p2_face_registry as registry

        engine_programs = object()
        calls = []

        def discover(search_dir=None, *, refresh=False):
            calls.append(search_dir)
            index = {"Face": frozenset({str(len(calls))})}
            if search_dir is None:
                registry._DISCOVERED_CACHE[registry._COMPILER_DIR] = (None, (), {}, index)
            return (), {}, index

        read = registry.lookup_spec_capabilities
        with patch.object(registry, "_DISCOVERED_CACHE", {}), patch.object(
            registry, "_discover_with_index", discover,
        ):
            with pinned_oracle_program_reads(engine_programs):
                self.assertEqual({"1"}, read("Face"))
                with pinned_oracle_program_reads(engine_programs):
                    self.assertEqual({"1"}, read("Front // Face"))
                    self.assertEqual(set(), read("Missing"))
                self.assertEqual({"2"}, read("Face", search_dir=Path("custom")))
                self.assertEqual({"3"}, read("Face", search_dir=Path("custom")))
                self.assertEqual({"1"}, read("Face"))
                registry.discover_face_handlers(refresh=True)
                self.assertEqual({"5"}, read("Face"))
                registry.reset_face_registry_cache()
                self.assertEqual({"6"}, read("Face"))
                with pinned_oracle_program_reads(object()):
                    self.assertEqual({"7"}, read("Face"))
                self.assertEqual({"8"}, read("Face"))
            with pinned_oracle_program_reads(engine_programs):
                self.assertEqual({"9"}, read("Face"))
            self.assertEqual({"10"}, read("Face"))
            self.assertEqual({"11"}, read("Face"))

    def test_unverifiable_spec_index_and_failed_discovery_never_hit_a_pinned_value(self):
        from quorune.characteristic_read_frames import pinned_oracle_program_reads
        from quorune.compiler import p2_face_registry as registry

        index = {"Face": frozenset({"first"})}
        with pinned_oracle_program_reads(object()), patch.object(registry, "_DISCOVERED_CACHE", {}), patch.object(
            registry, "_discover_with_index", side_effect=[((), {}, index), OSError("unreadable"), ((), {}, {})],
        ):
            self.assertEqual({"first"}, registry.lookup_spec_capabilities("Face"))
            with self.assertRaisesRegex(OSError, "unreadable"):
                registry.lookup_spec_capabilities("Face")
            self.assertFalse(registry.lookup_spec_capabilities("Face"))

    def test_oracle_program_reads_keep_order_and_observe_registry_changes(self):
        import json
        import tempfile
        from pathlib import Path
        from quorune.semantics import SemanticProgram, SemanticRegistry

        registry = SemanticRegistry(include_builtin_packs=False)
        host = SimpleNamespace(semantics=registry)
        oracle = "fixture-oracle"
        first = registry.put(SemanticProgram(key="z", label="First", oracle_id=oracle, ability_id="fixture:oracle-read-first"))
        second = registry.put(SemanticProgram(key="a", label="Second", oracle_id=oracle, ability_id="fixture:oracle-read-second"))

        class CountedPrograms(dict):
            scans = 0

            def values(self):
                self.scans += 1
                return super().values()

        programs = CountedPrograms(registry._programs)
        registry._programs = programs
        with characteristic_read_frame(host):
            result = registry.programs_for_oracle(oracle)
            self.assertEqual([first, second], result)
            result.clear()
            self.assertEqual([first, second], registry.programs_for_oracle(oracle, active_zone="stack"))
            self.assertEqual(1, programs.scans)
            first.event = "fixture_event"
            self.assertEqual([first], registry.programs_for_oracle(oracle, event="fixture_event"))
            self.assertEqual([], registry.programs_for_oracle([]))
            with characteristic_read_frame(object()):
                registry.remove(first.key)
            self.assertEqual([second], registry.programs_for_oracle(oracle))
            replacement = registry.put(SemanticProgram(key="a", label="Replacement", oracle_id=oracle, ability_id="fixture:oracle-read-second"))
            self.assertIs(replacement, registry.programs_for_oracle(oracle)[0])
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "programs.json"
                path.write_text(json.dumps({"schema_version": 3, "programs": [first.to_dict()]}), encoding="utf-8")
                registry.load_packs([path])
                self.assertEqual([replacement, first], registry.programs_for_oracle(oracle))
                registry.path = path
                path.write_text(json.dumps({"include_builtin_packs": False, "programs": {"z": first.to_dict()}}), encoding="utf-8")
                registry.load()
                self.assertEqual([first], registry.programs_for_oracle(oracle))
        from quorune.characteristic_read_frames import pinned_oracle_program_reads

        before_scans = programs.scans
        with pinned_oracle_program_reads(registry):
            for frame_host in (host, SimpleNamespace(semantics=registry)):
                with characteristic_read_frame(frame_host):
                    self.assertEqual([first], registry.programs_for_oracle(oracle))
            self.assertEqual(before_scans + 1, programs.scans)
        loaded = registry.get("z")
        self.assertIsNotNone(loaded)
        loaded.oracle_id = "other-oracle"
        self.assertEqual([], registry.programs_for_oracle(oracle))
        self.assertEqual([loaded], registry.programs_for_oracle("other-oracle"))

    def test_runtime_oracle_reads_keep_handler_order_and_dispatch_overrides(self):
        from quorune.semantics import SemanticProgram, SemanticRegistry

        registry = SemanticRegistry(include_builtin_packs=False)
        first = registry.put(SemanticProgram(key="z", label="First", oracle_id="source"))
        second = registry.put(SemanticProgram(key="a", label="Second", oracle_id="source"))
        historical = SemanticProgram(key="old", label="Historical", oracle_id="legacy")
        first.handlers.append({"fixture": True})
        second.handlers.append({"fixture": True})
        historical.handlers.append({"fixture": True})
        registry._runtime_handler_compatibility_enabled = True
        registry._runtime_handler_compatibility[("legacy", "stack", "resolve")] = (historical,)

        with characteristic_read_frame(SimpleNamespace(semantics=registry)):
            self.assertEqual([first, second], registry.programs_for_oracle("source"))
            self.assertEqual(
                [second, first],
                registry.runtime_handler_programs_for_oracle("source", active_zone="stack", event="resolve"),
            )
            first.event = "fixture_event"
            self.assertEqual(
                [second],
                registry.runtime_handler_programs_for_oracle("source", active_zone="stack", event="resolve"),
            )
        self.assertEqual(
            [historical],
            registry.runtime_handler_programs_for_oracle("legacy", active_zone="stack", event="resolve"),
        )
        from quorune import semantics as owner

        with characteristic_read_frame(SimpleNamespace(semantics=registry)):
            with patch.object(owner._native, "select_oracle_programs", side_effect=AssertionError("empty native scan")):
                self.assertEqual(
                    [historical],
                    registry.runtime_handler_programs_for_oracle("legacy", active_zone="stack", event="resolve"),
                )
                self.assertEqual(
                    [],
                    registry.runtime_handler_programs_for_oracle("absent", active_zone="stack", event="resolve"),
                )

        with patch.object(registry, "programs_for_oracle", return_value=[historical]) as override:
            self.assertEqual(
                [historical],
                registry.runtime_handler_programs_for_oracle("source", active_zone="stack", event="resolve"),
            )
            override.assert_called_once_with("source", active_zone="stack", event="resolve")

    def test_prepared_oracle_index_tracks_registry_revisions(self):
        from quorune.characteristic_read_frames import pinned_oracle_program_reads
        from quorune.native_rules import native
        from quorune.semantics import SemanticProgram, SemanticRegistry

        registry = SemanticRegistry(include_builtin_packs=False)
        global_program = registry.put(SemanticProgram(key="global", label="Global"))
        first = registry.put(SemanticProgram(key="z", label="First", oracle_id="source"))
        with pinned_oracle_program_reads(registry), patch.object(
            native, "prepare_oracle_program_groups", wraps=native.prepare_oracle_program_groups,
        ) as prepare:
            for position in range(7):
                registry.programs_for_oracle(f"other-{position}")
            prepare.assert_not_called()
            self.assertEqual([first], registry.programs_for_oracle("source"))
            self.assertEqual([], registry.programs_for_oracle("absent"))
            self.assertEqual([global_program], registry.programs_for_oracle(None))
            prepare.assert_called_once()
            first.handlers.append({"fixture": True})
            self.assertEqual([first], registry.runtime_handler_programs_for_oracle(
                "source", active_zone="stack", event="resolve",
            ))
            first.event = "fixture_event"
            self.assertEqual([], registry.runtime_handler_programs_for_oracle(
                "source", active_zone="stack", event="resolve",
            ))
            first.handlers.clear()
            self.assertEqual([], registry.runtime_handler_programs_for_oracle(
                "source", active_zone="stack", event="fixture_event",
            ))
            second = registry.put(SemanticProgram(key="a", label="Second", oracle_id="source"))
            for position in range(7):
                registry.programs_for_oracle(f"other-{position}")
            self.assertEqual([first, second], registry.programs_for_oracle("source"))
            self.assertEqual(2, prepare.call_count)
            registry.remove(first.key)
            self.assertEqual([second], registry.programs_for_oracle("source"))

    def test_warm_oracle_scope_keeps_live_fields_and_reader_overrides(self):
        import sys

        from quorune import semantics
        from quorune.characteristic_read_frames import pinned_oracle_program_reads

        registry = semantics.SemanticRegistry(include_builtin_packs=False)
        first = registry.put(semantics.SemanticProgram(key="z", label="First", oracle_id="source"))
        second = registry.put(semantics.SemanticProgram(key="a", label="Second", oracle_id="source"))
        for program in (first, second):
            program.handlers.append({"fixture": True})
        observed = []
        reader_code = semantics.read_oracle_program_candidates.__code__

        def profile(frame, event, _):
            if event == "call" and frame.f_code is reader_code:
                observed.append(frame.f_code.co_name)

        with pinned_oracle_program_reads(registry):
            for position in range(8):
                registry.programs_for_oracle(f"fixture:absent:{position}")
            previous = sys.getprofile()
            sys.setprofile(profile)
            try:
                self.assertEqual([first, second], registry.programs_for_oracle("source"))
                self.assertEqual([second, first], registry.runtime_handler_programs_for_oracle(
                    "source", active_zone="stack", event="resolve",
                ))
                second.active_zone = "battlefield"
                first.handlers.clear()
                self.assertEqual([], registry.runtime_handler_programs_for_oracle(
                    "source", active_zone="stack", event="resolve",
                ))
                self.assertEqual([second], registry.runtime_handler_programs_for_oracle(
                    "source", active_zone="battlefield", event="resolve",
                ))
            finally:
                sys.setprofile(previous)
            self.assertIs(semantics.read_oracle_program_candidates, semantics.SemanticRegistry._oracle_candidates)
            expected_calls = 0 if semantics._SELECT_SCOPED_ORACLE_PROGRAMS is not None else 4
            self.assertEqual(["read_oracle_program_candidates"] * expected_calls, observed)
            with patch.object(registry, "_oracle_candidates", return_value=(first,)) as custom:
                self.assertEqual([first], registry.programs_for_oracle("source"))
                custom.assert_called_once_with("source")

            with patch.object(semantics._native, "select_oracle_programs", return_value=[second]) as custom:
                self.assertEqual([second], registry.programs_for_oracle("source"))
                custom.assert_called_once_with((first, second), "source", None, None)

            first.oracle_id = "moved"
            self.assertEqual([second], registry.programs_for_oracle("source"))
            registry.put(first)
            for position in range(8):
                registry.programs_for_oracle(f"fixture:revised:{position}")
            self.assertEqual([first], registry.programs_for_oracle("moved"))
            registry.remove(first.key)
            self.assertEqual([], registry.programs_for_oracle("moved"))

    def test_native_oracle_context_preserves_absent_and_custom_getters(self):
        from contextvars import ContextVar
        from unittest.mock import Mock

        from quorune.native_rules import native
        from quorune.semantics import SemanticRegistry

        registry = SemanticRegistry(include_builtin_packs=False)
        frame = ContextVar("fixture_oracle_frame", default=None)
        batch = ContextVar("fixture_oracle_batch")

        def select_programs(reader):
            return native.select_scoped_oracle_programs(
                registry, "fixture", None, None, None, (frame, reader),
            )

        with self.assertRaises(LookupError):
            select_programs(batch)
        token = batch.set(None)
        try:
            self.assertEqual([], select_programs(batch))
        finally:
            batch.reset(token)
        custom = Mock()
        custom.get.return_value = None
        self.assertEqual([], select_programs(custom))
        custom.get.assert_called_once_with()

    def test_runtime_oracle_selection_preserves_host_lookup_and_borrowed_reader(self):
        from quorune.semantics import SemanticProgram, SemanticRegistry

        registry = SemanticRegistry(include_builtin_packs=False)
        other = SemanticRegistry(include_builtin_packs=False)
        current = registry.put(SemanticProgram(key="current", label="Current", oracle_id="source"))
        borrowed = other.put(SemanticProgram(key="borrowed", label="Borrowed", oracle_id="source"))
        for program in (current, borrowed):
            program.handlers.append({"fixture": True})
        reads = []

        class Host:
            @property
            def semantics(self):
                reads.append("semantics")
                return registry

        with characteristic_read_frame(Host()):
            first = registry.runtime_handler_programs_for_oracle("source", active_zone="stack", event="resolve")
            first.clear()
            self.assertEqual([current], registry.runtime_handler_programs_for_oracle(
                "source", active_zone="stack", event="resolve",
            ))
            self.assertEqual(["semantics", "semantics"], reads)
            with patch.object(registry, "programs_for_oracle", other.programs_for_oracle):
                self.assertEqual([borrowed], registry.runtime_handler_programs_for_oracle(
                    "source", active_zone="stack", event="resolve",
                ))

    def test_cold_oracle_preparation_preserves_live_selector_and_revision(self):
        from quorune.characteristic_read_frames import pinned_oracle_program_reads
        from quorune.native_rules import native
        from quorune.semantics import SemanticProgram, SemanticRegistry

        registry = SemanticRegistry(include_builtin_packs=False)
        first = registry.put(SemanticProgram(key="z", label="First", oracle_id="source"))
        first.handlers.append({"fixture": True})
        later = SemanticProgram(key="a", label="Later", oracle_id="source")
        selector = native.select_oracle_programs
        prepare_groups = native.prepare_oracle_program_groups
        selected = []

        def observe(candidates, oracle_id, zone, event, key):
            rows = tuple(candidates)
            selected.append(rows)
            return selector(rows, oracle_id, zone, event, key)

        def prepare(programs):
            groups = prepare_groups(programs)
            registry.put(later)
            later.handlers.append({"fixture": True})
            native.select_oracle_programs = observe
            return groups

        with pinned_oracle_program_reads(registry), patch.object(native, "select_oracle_programs", selector):
            for position in range(7):
                registry.programs_for_oracle(f"absent:{position}")
            with patch.object(native, "prepare_oracle_program_groups", side_effect=prepare):
                self.assertEqual([later, first], registry.runtime_handler_programs_for_oracle(
                    "source", active_zone="stack", event="resolve",
                ))
            self.assertEqual([(first, later)], selected)

    def test_chosen_mana_scan_reads_one_board_and_rechecks_the_next_scan(self):
        from quorune.characteristic_read_frames import release_characteristic_reads
        from quorune.mana_spend_rules import CHOSEN_MONOCOLORED_RESTRICTION
        from quorune.rules.casting.source_placement import _CastAffordabilityHost
        from quorune.rules.casting.spell_mana_payments import _chosen_monocolored_mana_relevant

        cards = {name: SimpleNamespace(object_id=name, phased_out=False, controller="A") for name in ("a", "b")}
        player = SimpleNamespace(stats={}, mana_pool={}, zones={"battlefield": list(cards)})
        host = SimpleNamespace(state=SimpleNamespace(players={"A": player}, cards=cards))
        builds = []
        restriction = None

        def board():
            builds.append(restriction)
            return restriction

        def abilities(card):
            current = memoized_characteristic_read(host, ("fixture-mana-restriction",), board)
            return (SimpleNamespace(mana_spend_restriction=current if card.object_id == "b" else None),)

        host._activated_abilities = abilities
        for reader in (host, _CastAffordabilityHost(host, cards["a"])):
            builds.clear()
            restriction = None
            self.assertFalse(_chosen_monocolored_mana_relevant(reader, "A"))
            restriction = CHOSEN_MONOCOLORED_RESTRICTION
            self.assertTrue(_chosen_monocolored_mana_relevant(reader, "A"))
            cards["b"].phased_out = True
            self.assertFalse(_chosen_monocolored_mana_relevant(reader, "A"))
            cards["b"].phased_out = False
            self.assertEqual([None, restriction, restriction], builds)

        restriction = None
        builds.clear()
        with characteristic_read_frame(host):
            self.assertFalse(_chosen_monocolored_mana_relevant(host, "A"))
            self.assertFalse(_chosen_monocolored_mana_relevant(_CastAffordabilityHost(host, cards["a"]), "A"))
            self.assertEqual([None], builds)
            with release_characteristic_reads(host):
                restriction = CHOSEN_MONOCOLORED_RESTRICTION
            self.assertTrue(_chosen_monocolored_mana_relevant(host, "A"))
        self.assertEqual([None, restriction], builds)

    def test_compiled_activation_reuses_closed_descriptors_only_in_its_read_scope(self):
        from copy import deepcopy
        from quorune.abilities import ActivatedAbility, read_compiled_activated_ability
        from quorune.native_rules import native

        if native is None:
            self.skipTest("native rules extension required")
        source = ActivatedAbility(
            "synthetic", 0, "{T}: Training effect.", "{T}", "Training effect.",
            ("battlefield",), {}, tap_source=True,
        )
        original = source.to_dict()
        host = SimpleNamespace()
        with characteristic_read_frame(host):
            cached = read_compiled_activated_ability(original)
            self.assertIs(cached, read_compiled_activated_ability(deepcopy(original)))
            changed = {**original, "effect_text": "Another training effect."}
            self.assertEqual(changed["effect_text"], read_compiled_activated_ability(changed).effect_text)
            reordered = dict(reversed(tuple(original.items())))
            self.assertIsNot(cached, read_compiled_activated_ability(reordered))
            invalid = {**original, "zones": tuple(original["zones"])}
            self.assertIsNone(native.activation_descriptor_key(invalid))
            with self.assertRaises(ValueError):
                read_compiled_activated_ability(invalid)
        with characteristic_read_frame(host):
            self.assertIsNot(cached, read_compiled_activated_ability(original))
        self.assertEqual(source.to_dict(), cached.to_dict())

    def test_compiled_fragment_reads_preserve_wire_order_and_frame_lifetime(self):
        from copy import deepcopy

        from quorune.ability_fragments import (
            StaticComponentSpec, ability_fragment_from_dict, ability_fragment_to_dict,
            canonical_ability_fragments,
        )
        from quorune.granted_activation_model import GrantedActivatedAbilitySpec

        host = object()
        static = ability_fragment_to_dict(StaticComponentSpec("fixture:static"))
        grant = ability_fragment_to_dict(GrantedActivatedAbilitySpec(
            ability_id="fixture", semantic_key="fixture:grant", cost_text="{W}", effect_text="Fixture",
        ))
        grant["value"]["mana"] = {"w": 1, "W": 2}
        reversed_grant = deepcopy(grant)
        reversed_grant["value"]["mana"] = {"W": 2, "w": 1}

        with characteristic_read_frame(host):
            first = ability_fragment_from_dict(static)
            duplicate = canonical_ability_fragments([static, deepcopy(static)])
            self.assertEqual((first, first), duplicate)
            self.assertIs(first, duplicate[0])
            self.assertIs(first, duplicate[1])
            first_wire = ability_fragment_to_dict(first)
            first_wire["value"]["semantic_key"] = "changed"
            self.assertEqual("fixture:static", ability_fragment_from_dict(static).semantic_key)
            self.assertEqual("changed", ability_fragment_from_dict(first_wire).semantic_key)

            first_grant = ability_fragment_from_dict(grant)
            self.assertIs(first_grant, ability_fragment_from_dict(deepcopy(grant)))
            self.assertEqual((("W", 2),), first_grant.mana)
            self.assertEqual((("W", 1),), ability_fragment_from_dict(reversed_grant).mana)

        with characteristic_read_frame(host):
            self.assertIsNot(first, ability_fragment_from_dict(static))
            self.assertIsNot(first_grant, ability_fragment_from_dict(grant))

    def test_source_rulings_refresh_after_external_catalog_commit(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.card_programs.validation import _source_rulings_hash
        from quorune.carddb import CardDatabase
        from scripts.build_test_database import build_fixture_database

        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "catalog.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/per-player-trigger-composition-cards.json"], file)
            with CardDatabase(file) as database:
                oracle_id = database.connection.execute("SELECT oracle_id FROM cards LIMIT 1").fetchone()[0]
                record = database.by_oracle_id(oracle_id)
                host = SimpleNamespace(card_db=database)
                with characteristic_read_frame(host):
                    original = _source_rulings_hash(database, record)
                    self.assertEqual(original, _source_rulings_hash(database, record))
                    writer = sqlite3.connect(file)
                    try:
                        with writer:
                            writer.execute(
                                "INSERT INTO rulings (oracle_id, published_at, source, comment) VALUES (?, ?, ?, ?)",
                                (oracle_id, "2000-01-01", "fixture", "Added catalog evidence"),
                            )
                    finally:
                        writer.close()
                    revised = _source_rulings_hash(database, record)
                    self.assertNotEqual(original, revised)
                self.assertEqual(revised, _source_rulings_hash(database, record))

    def test_pinned_catalog_reads_share_rows_and_rulings_across_frames(self):
        import sqlite3
        import tempfile
        from contextlib import closing
        from pathlib import Path

        from common import ROOT
        from quorune.card_programs.validation import _source_rulings_hash
        from quorune.carddb import CardDatabase, pinned_catalog_reads
        from quorune.native_rules import native
        from scripts.build_test_database import build_fixture_database

        if native is None:
            self.skipTest("Native rules extension is not installed")
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "catalog.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/per-player-trigger-composition-cards.json"], file)
            with CardDatabase(file) as database:
                connection = database.connection
                self.assertEqual("wal", connection.execute("PRAGMA journal_mode=WAL").fetchone()[0])
                oracle_id = connection.execute("SELECT oracle_id FROM cards LIMIT 1").fetchone()[0]
                host = SimpleNamespace(card_db=database)
                statements = []
                connection.set_trace_callback(statements.append)
                with pinned_catalog_reads(database):
                    with characteristic_read_frame(host):
                        original = database.by_oracle_id(oracle_id)
                        expected_name = original.name
                        original.raw["local_edit"] = "fixture"
                        digest = _source_rulings_hash(database, original)

                    with closing(sqlite3.connect(file)) as writer, writer:
                        writer.execute("UPDATE cards SET name = ? WHERE oracle_id = ?", ("Revised", oracle_id))
                        writer.execute(
                            "INSERT INTO rulings (oracle_id, published_at, source, comment) VALUES (?, ?, ?, ?)",
                            (oracle_id, "2000-01-01", "fixture", "New evidence"),
                        )

                    with pinned_catalog_reads(database), characteristic_read_frame(host):
                        repeated = database.by_oracle_id(oracle_id)
                        self.assertEqual(expected_name, repeated.name)
                        self.assertNotIn("local_edit", repeated.raw)
                        self.assertEqual(digest, _source_rulings_hash(database, repeated))

                self.assertEqual(1, sum(sql.startswith("SELECT * FROM cards WHERE oracle_id") for sql in statements))
                self.assertFalse(any(sql.strip().lower().startswith("pragma data_version") for sql in statements))
                self.assertFalse(connection.in_transaction)

                with pinned_catalog_reads(database):
                    revised = database.by_oracle_id(oracle_id)
                    self.assertEqual("Revised", revised.name)
                    self.assertNotEqual(digest, _source_rulings_hash(database, revised))

    def test_catalog_snapshot_reuses_sql_not_mutable_records_and_invalidates_on_writes(self):
        import sqlite3
        import tempfile
        from contextlib import closing
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase, pinned_catalog_reads
        from quorune.native_rules import native
        from scripts.build_test_database import build_fixture_database

        if native is None:
            self.skipTest("Native rules extension is not installed")
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "catalog.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/per-player-trigger-composition-cards.json"], file)
            with CardDatabase(file) as db:
                connection = db.connection
                connection.execute("PRAGMA journal_mode=WAL")
                oid = connection.execute("SELECT oracle_id FROM cards LIMIT 1").fetchone()[0]
                queries = []
                connection.set_trace_callback(queries.append)
                with pinned_catalog_reads(db):
                    self.assertIsNotNone(db.trust_cache_version())
                    card = db.by_oracle_id(oid)
                    card.raw["test"] = "changed"
                    rulings = db.rulings(oid)
                queries.clear()
                with pinned_catalog_reads(db):
                    self.assertIsNotNone(db.trust_cache_version())
                    self.assertNotIn("test", db.by_oracle_id(oid).raw)
                    self.assertEqual(rulings, db.rulings(oid))
                self.assertFalse(any("FROM cards" in sql or "FROM rulings" in sql for sql in queries))
                with connection:
                    connection.execute("UPDATE cards SET name='Local' WHERE oracle_id=?", (oid,))
                with pinned_catalog_reads(db):
                    self.assertIsNotNone(db.trust_cache_version())
                    self.assertEqual("Local", db.by_oracle_id(oid).name)
                    with closing(sqlite3.connect(file)) as writer, writer:
                        writer.execute("UPDATE cards SET name='Remote' WHERE oracle_id=?", (oid,))
                    self.assertEqual("Local", db.by_oracle_id(oid).name)
                with pinned_catalog_reads(db):
                    self.assertIsNotNone(db.trust_cache_version())
                    self.assertEqual("Remote", db.by_oracle_id(oid).name)
                db.close()
                with pinned_catalog_reads(db):
                    self.assertIsNotNone(db.trust_cache_version())
                    self.assertEqual("Remote", db.by_oracle_id(oid).name)

    def test_native_battlefield_preload_is_batched_and_expires_with_the_catalog_pin(self):
        import sqlite3
        import tempfile
        from contextlib import closing
        from pathlib import Path

        from common import ROOT
        from quorune.carddb import CardDatabase, pinned_catalog_reads
        from quorune.model import CardInstance
        from scripts.build_test_database import build_fixture_database

        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "catalog.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/per-player-trigger-composition-cards.json"], file)
            with CardDatabase(file) as database:
                connection = database.connection
                self.assertEqual("wal", connection.execute("PRAGMA journal_mode=WAL").fetchone()[0])
                oracle_id = connection.execute("SELECT oracle_id FROM cards LIMIT 1").fetchone()[0]
                original = database.by_oracle_id(oracle_id).name
                cards = {
                    str(i): CardInstance(
                        object_id=str(i), ref=f"P{i}", owner="A", controller="A",
                        zone="battlefield", oracle_id=printing, printed_name=original,
                    )
                    for i, printing in enumerate((oracle_id, "missing-1", "missing-2", "missing-3"))
                }
                statements = []
                connection.set_trace_callback(statements.append)
                with pinned_catalog_reads(database):
                    database.prepare_battlefield_rows(cards, CardInstance)
                    database.prepare_battlefield_rows(cards, CardInstance)
                    with closing(sqlite3.connect(file)) as writer, writer:
                        writer.execute("UPDATE cards SET name = ? WHERE oracle_id = ?", ("Revised", oracle_id))
                    self.assertEqual(original, database.by_oracle_id(oracle_id).name)
                self.assertEqual(1, sum(sql.startswith("SELECT * FROM cards WHERE oracle_id IN") for sql in statements))
                self.assertFalse(any(sql.startswith("SELECT * FROM cards WHERE oracle_id =") for sql in statements))
                with pinned_catalog_reads(database):
                    self.assertEqual("Revised", database.by_oracle_id(oracle_id).name)

    def test_pinned_catalog_reads_restore_connection_and_leave_existing_transaction_with_owner(self):
        import sqlite3
        import tempfile
        from pathlib import Path

        from common import ROOT
        from quorune.carddb import CardDatabase, catalog_read_epoch, pinned_catalog_reads
        from quorune.native_rules import native
        from scripts.build_test_database import build_fixture_database

        if native is None:
            self.skipTest("Native rules extension is not installed")
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "catalog.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/per-player-trigger-composition-cards.json"], file)
            with CardDatabase(file) as database:
                connection = database.connection
                with self.assertRaisesRegex(RuntimeError, "fixture"):
                    with pinned_catalog_reads(database):
                        self.assertIsNotNone(catalog_read_epoch(database))
                        self.assertEqual(1, connection.execute("PRAGMA query_only").fetchone()[0])
                        with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
                            connection.execute("UPDATE cards SET name = 'uncommitted'")
                        raise RuntimeError("fixture")
                self.assertIsNone(catalog_read_epoch(database))
                self.assertFalse(connection.in_transaction)
                self.assertEqual(0, connection.execute("PRAGMA query_only").fetchone()[0])

                connection.execute("PRAGMA query_only = ON")
                with pinned_catalog_reads(database):
                    self.assertTrue(connection.in_transaction)
                self.assertEqual(1, connection.execute("PRAGMA query_only").fetchone()[0])
                connection.execute("PRAGMA query_only = OFF")

                connection.execute("BEGIN")
                with pinned_catalog_reads(database):
                    self.assertIsNone(catalog_read_epoch(database))
                    connection.execute("UPDATE cards SET name = 'caller-owned'")
                self.assertTrue(connection.in_transaction)
                connection.rollback()

    def test_card_rows_do_not_share_metadata_or_survive_connection_changes(self):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from quorune.carddb import CardDatabase
        from scripts.build_test_database import build_fixture_database

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cards.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/per-player-trigger-composition-cards.json"], path)
            with CardDatabase(path) as database:
                oracle_id = "00000000-0000-4000-8000-000000005414"
                database.connection.execute(
                    "UPDATE cards SET faces_json = ?, colors_json = ? WHERE oracle_id = ?",
                    ('[{"name":"Fixture face","keywords":["Flying"]}]', '[{"nested":["U"]}]', oracle_id),
                )
                database.connection.commit()

                queries = []
                def trace(sql):
                    if sql.startswith("SELECT * FROM cards WHERE oracle_id"):
                        queries.append(sql)

                database.connection.set_trace_callback(trace)
                host = SimpleNamespace(card_db=database)
                with characteristic_read_frame(host):
                    import json

                    with patch.object(json, "loads", wraps=json.loads) as parse:
                        database.require_oracle_id(oracle_id)
                        database.require_oracle_id(oracle_id)
                        parse.assert_not_called()
                        self.assertEqual(1, len(queries))

                        first = database.by_oracle_id(oracle_id)
                        first.raw["fixture_field"] = ["edited"]
                        first.legalities["fixture_format"] = "edited"
                        first.faces[0]["keywords"].append("Haste")
                        first.colors[0]["nested"].append("G")
                        second = database.by_oracle_id(oracle_id)
                        third = database.by_oracle_id(oracle_id)
                        self.assertIsNot(second, third)
                        self.assertEqual(second, third)
                        self.assertEqual(7, parse.call_count)
                    with patch.object(database, "_row_to_card", return_value=first) as override:
                        self.assertIs(first, database.by_oracle_id(oracle_id))
                        override.assert_called_once()
                    self.assertEqual(["Flying"], second.faces[0]["keywords"])
                    self.assertEqual(["U"], second.colors[0]["nested"])
                    self.assertEqual(1, len(queries))
                    self.assertIsNot(first, second)
                    self.assertNotIn("fixture_field", second.raw)
                    self.assertNotIn("fixture_format", second.legalities)
                    database.connection.execute(
                        "UPDATE cards SET name = ? WHERE oracle_id = ?",
                        ("Temporary name", second.oracle_id),
                    )
                    self.assertEqual("Temporary name", database.by_oracle_id(oracle_id).name)
                    database.connection.rollback()
                    self.assertEqual(second.name, database.by_oracle_id(oracle_id).name)

                    database.connection.execute("DELETE FROM cards WHERE oracle_id = ?", (oracle_id,))
                    with self.assertRaisesRegex(KeyError, f"Unknown oracle_id: {oracle_id}"):
                        database.require_oracle_id(oracle_id)
                    database.connection.rollback()
                    database.require_oracle_id(oracle_id)

                    database.connection.execute(
                        "UPDATE cards SET name = ? WHERE oracle_id = ?",
                        ("Current name", second.oracle_id),
                    )
                    database.connection.commit()
                    self.assertEqual("Current name", database.by_oracle_id(oracle_id).name)
                    database.close()
                    database.connection.set_trace_callback(trace)
                    reads_before = len(queries)
                    self.assertEqual("Current name", database.by_oracle_id(oracle_id).name)
                    self.assertEqual(reads_before + 1, len(queries))
                reads_before = len(queries)
                database.by_oracle_id(oracle_id)
                database.by_oracle_id(oracle_id)
                self.assertEqual(reads_before + 2, len(queries))

    def test_observed_catalog_lease_end_cannot_reuse_the_row_in_a_replacement_transaction(self):
        import sqlite3
        from contextlib import closing
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from common import ROOT
        from quorune.carddb import CardDatabase, catalog_read_epoch, pinned_catalog_reads
        from quorune.native_rules import native
        from scripts.build_test_database import build_fixture_database

        if native is None:
            self.skipTest("Native rules extension is not installed")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "catalog.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/per-player-trigger-composition-cards.json"], path)
            with CardDatabase(path) as database:
                connection = database.connection
                connection.execute("PRAGMA journal_mode=WAL")
                oracle_id = connection.execute("SELECT oracle_id FROM cards LIMIT 1").fetchone()[0]
                with pinned_catalog_reads(database):
                    original = database.by_oracle_id(oracle_id)
                    connection.rollback()
                    self.assertIsNone(catalog_read_epoch(database))
                    with closing(sqlite3.connect(path)) as writer, writer:
                        writer.execute("UPDATE cards SET name = ? WHERE oracle_id = ?", ("Revised", oracle_id))
                    connection.execute("BEGIN")
                    self.assertIsNone(catalog_read_epoch(database))
                    self.assertNotEqual(original.name, database.by_oracle_id(oracle_id).name)
                    self.assertEqual("Revised", database.by_oracle_id(oracle_id).name)
                self.assertTrue(connection.in_transaction)
                connection.rollback()
                with pinned_catalog_reads(database):
                    self.assertIsNotNone(catalog_read_epoch(database))
                    connection.row_factory = None
                    self.assertIsNone(catalog_read_epoch(database))
                    connection.row_factory = sqlite3.Row
                    self.assertIsNone(catalog_read_epoch(database))

    def test_stock_catalog_source_skips_record_copy_but_checks_complete_row_and_overrides(self):
        from hashlib import sha256
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from common import ROOT
        from quorune.card_programs.validation import _source_rulings_hash, program_source_is_current
        from quorune.carddb import CardDatabase, CardRecord, pinned_catalog_reads
        from quorune.native_rules import native
        from scripts.build_test_database import build_fixture_database

        if native is None:
            self.skipTest("Native rules extension is not installed")
        with TemporaryDirectory() as folder:
            path = Path(folder) / "catalog.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/per-player-trigger-composition-cards.json"], path)
            with CardDatabase(path) as database:
                connection = database.connection
                oracle_id = connection.execute("SELECT oracle_id FROM cards LIMIT 1").fetchone()[0]
                record = database.by_oracle_id(oracle_id)
                program = SimpleNamespace(oracle_id=oracle_id, provenance={
                    "source_oracle_hash": sha256(record.oracle_text.encode("utf-8")).hexdigest(),
                    "source_rulings_hash": _source_rulings_hash(database, record),
                })
                with pinned_catalog_reads(database):
                    with (patch.object(native, "materialize_catalog_record", side_effect=AssertionError("full record")),
                          patch.object(native, "prepare_catalog_record", side_effect=AssertionError("full record"), create=True)):
                        self.assertTrue(program_source_is_current(database, program))
                    with patch.object(database, "rulings", wraps=database.rulings) as custom_rulings:
                        self.assertTrue(program_source_is_current(database, program))
                        self.assertIsInstance(custom_rulings.call_args.args[0], CardRecord)
                connection.execute("UPDATE cards SET raw_json = ? WHERE oracle_id = ?", ("malformed", oracle_id))
                connection.commit()
                with pinned_catalog_reads(database), self.assertRaises(json.JSONDecodeError):
                    program_source_is_current(database, program)

    def test_catalog_cache_peek_does_not_call_dynamic_host_getters_or_keys(self):
        from quorune.characteristic_read_frames import characteristic_card_row_cache

        database = object()
        calls = []

        class PropertyHost:
            @property
            def card_db(self):
                calls.append("property")
                return database

        class AttributeHost:
            def __init__(self):
                self.card_db = database

            def __getattribute__(self, name):
                if name == "card_db":
                    calls.append("getattribute")
                return super().__getattribute__(name)

        class Key(str):
            __hash__ = str.__hash__

            def __eq__(self, other):
                calls.append("key")
                return super().__eq__(other)

        custom_keys = SimpleNamespace()
        custom_keys.__dict__[Key("card_db")] = database
        for host in (PropertyHost(), AttributeHost(), custom_keys):
            with characteristic_read_frame(host):
                self.assertIsNotNone(characteristic_card_row_cache(database))
                calls.clear()
                self.assertIsNone(characteristic_card_row_cache(database, create=False))
                self.assertEqual([], calls)
                self.assertIsNotNone(characteristic_card_row_cache(database))
                self.assertEqual(1, len(calls))

    def test_request_catalog_source_reuses_decoded_row_but_rechecks_live_trust(self):
        from hashlib import sha256
        import json
        from pathlib import Path
        import sys
        from tempfile import TemporaryDirectory

        from common import ROOT
        from quorune.card_programs.validation import _source_rulings_hash, program_source_is_current
        from quorune.carddb import CardDatabase, CardRecord
        from scripts.build_test_database import build_fixture_database

        with TemporaryDirectory() as folder:
            path = Path(folder) / "catalog.sqlite3"
            build_fixture_database([ROOT / "tests/fixtures/per-player-trigger-composition-cards.json"], path)
            with CardDatabase(path) as database:
                connection = database.connection
                oracle_id = connection.execute("SELECT oracle_id FROM cards LIMIT 1").fetchone()[0]
                record = database.by_oracle_id(oracle_id)
                program = SimpleNamespace(oracle_id=oracle_id, event="activate", active_zone="battlefield", provenance={
                    "source_oracle_hash": sha256(record.oracle_text.encode("utf-8")).hexdigest(),
                    "source_rulings_hash": _source_rulings_hash(database, record),
                })
                materializations = []

                def trace(frame, event, function):
                    if (event == "c_call" and frame.f_code is CardDatabase.by_oracle_id.__code__
                            and getattr(function, "__name__", None) == "materialize"):
                        materializations.append(function)

                host = SimpleNamespace(card_db=database)
                with characteristic_read_frame(host):
                    database.require_oracle_id(oracle_id)
                    self.assertIsNone(database._catalog_program_source(oracle_id))
                    database.by_oracle_id(oracle_id)
                    previous = sys.getprofile()
                    sys.setprofile(trace)
                    try:
                        self.assertTrue(program_source_is_current(database, program))
                        program.provenance["source_oracle_hash"] = "0" * 64
                        self.assertFalse(program_source_is_current(database, program))
                    finally:
                        sys.setprofile(previous)
                    self.assertEqual([], materializations)
                    with patch.object(database, "rulings", wraps=database.rulings) as custom_rulings:
                        self.assertFalse(program_source_is_current(database, program))
                        self.assertIsInstance(custom_rulings.call_args.args[0], CardRecord)

                    connection.execute("UPDATE cards SET oracle_text = ? WHERE oracle_id = ?", ("Revised", oracle_id))
                    connection.commit()
                    self.assertIsNone(database._catalog_program_source(oracle_id))
                    program.provenance["source_oracle_hash"] = sha256(b"Revised").hexdigest()
                    self.assertTrue(program_source_is_current(database, program))
                    connection.execute("UPDATE cards SET raw_json = ? WHERE oracle_id = ?", ("malformed", oracle_id))
                    connection.commit()
                    with self.assertRaises(json.JSONDecodeError):
                        program_source_is_current(database, program)
                self.assertIsNone(database._catalog_program_source(oracle_id))

    def test_card_record_observes_copied_identity_once_and_keeps_the_database_override(self):
        from unittest.mock import Mock

        from quorune.engine import CommanderEngine, copiable_oracle_id
        from quorune.model import CardInstance

        card = CardInstance(object_id="fixture", ref="F", oracle_id="physical", printed_name="Fixture",
                            controller="A", owner="A", zone="battlefield")
        card.annotations["copy_overrides"] = {"_copiable_oracle_id": "visible-copy"}
        database = SimpleNamespace(by_oracle_id=Mock(return_value=object()))
        engine = SimpleNamespace(state=SimpleNamespace(cards={card.object_id: card}), card_db=database)
        with patch("quorune.engine.copiable_oracle_id", wraps=copiable_oracle_id) as resolve:
            self.assertIs(database.by_oracle_id.return_value, CommanderEngine.card_record(engine, card.object_id))
            resolve.assert_called_once_with(card)
        database.by_oracle_id.assert_called_once_with("visible-copy")
        self.assertEqual("physical", card.oracle_id)
        card.annotations["copy_overrides"]["_copiable_oracle_id"] = "custom-token:fixture"
        self.assertIsNone(CommanderEngine.card_record(engine, card))
        database.by_oracle_id.assert_called_once()

    def test_prospective_identity_cannot_be_reused_inside_a_frame_and_is_released_afterward(self):
        class Prospective:
            pass
        host=object()
        with characteristic_read_frame(host):
            prospective=Prospective();reference=weakref.ref(prospective)
            key=('card',id(prospective))
            memoized_characteristic_read(host,key,lambda:{'controller':'A'},identity=prospective)
            del prospective;gc.collect()
            self.assertIsNotNone(reference())
            other=Prospective()
            self.assertNotEqual(key,('card',id(other)))
        gc.collect();self.assertIsNone(reference())

    def test_only_completed_nested_reads_share_results_and_return_independent_values(self):
        host=object();calls=[]
        def read():
            calls.append('read');return {'keywords':['flying']}
        with characteristic_read_frame(host):
            first=memoized_characteristic_read(host,('card',1),read)
            first['keywords'].append('haste')
            second=memoized_characteristic_read(host,('card',1),read)
            self.assertEqual(['flying'],second['keywords'])
            second['keywords'].clear()
            self.assertEqual(['flying'],memoized_characteristic_read(host,('card',1),read)['keywords'])
        self.assertEqual(['read'],calls)

    def test_characteristic_field_peeks_detach_only_the_requested_cached_value(self):
        from quorune import characteristic_read_frames as frames
        from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin

        copies = []

        class CopyAware:
            def __deepcopy__(self, memo):
                copies.append(memo)
                return CopyAware()

        class Host(CharacteristicEvaluationHostMixin):
            def __init__(self):
                self.state = SimpleNamespace(cards={"card": object()})

            def _read_effective_card_data(self, card, **options):
                return {"type_line": "Creature", "keywords": ["Flying"], "custom": CopyAware()}, None

        host = Host()
        with (
            characteristic_read_frame(host),
            patch.object(frames, "_copy_root_read", wraps=frames._copy_root_read) as copy_snapshot,
        ):
            self.assertEqual("Creature", frames.read_characteristic_field(host, "card", "type_line"))
            self.assertEqual("Creature", frames.read_characteristic_field(host, "card", "type_line"))
            self.assertEqual("missing", frames.read_characteristic_field(host, "card", "unknown", "missing"))
            copy_snapshot.assert_called_once()

            keywords = frames.read_characteristic_field(host, "card", "keywords")
            keywords.append("Haste")
            self.assertEqual(["Flying"], frames.read_characteristic_field(host, "card", "keywords"))
            copy_snapshot.assert_called_once()
            self.assertEqual(1, len(copies))

            self.assertIsInstance(frames.read_characteristic_field(host, "card", "custom"), CopyAware)
            self.assertEqual(2, copy_snapshot.call_count)
            self.assertEqual(2, len(copies))

        with (
            characteristic_read_frame(host),
            patch.object(host, "_effective_card_data", return_value={"type_line": "Artifact"}) as override,
        ):
            self.assertEqual("Artifact", frames.read_characteristic_field(host, "card", "type_line"))
            override.assert_called_once_with("card")

    def test_compiled_base_selection_reuses_only_requested_fields_from_a_shared_frame(self):
        from quorune import characteristic_read_frames as frames
        from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin

        class Host(CharacteristicEvaluationHostMixin):
            def card_record(self, card):
                return None

            def _compiled_base_characteristics(self, card, record, **options):
                return {"ability_fragments": [{"kind": "fixture"}], "other": ["unrequested"]}

        host = Host()
        card = object()
        with (
            characteristic_read_frame(host),
            patch.object(frames, "_copy_root_read", wraps=frames._copy_root_read) as copy_snapshot,
        ):
            host._read_compiled_base(card)
            projected = frames.read_compiled_characteristics(host, card, ("ability_fragments", "absent"))
            self.assertEqual(["ability_fragments"], list(projected))
            projected["ability_fragments"][0]["kind"] = "edited"
            self.assertEqual(
                [{"kind": "fixture"}],
                frames.read_compiled_characteristics(host, card, "ability_fragments"),
            )
            copy_snapshot.assert_called_once()

        with (
            characteristic_read_frame(host),
            patch.object(host, "_read_compiled_base", return_value={"ability_fragments": ["override"]}) as override,
        ):
            self.assertEqual(["override"], frames.read_compiled_characteristics(host, card, "ability_fragments"))
            override.assert_called_once_with(card)

    def test_cold_stock_fragment_read_skips_unrequested_base_characteristics(self):
        from quorune.ability_fragment_host import AbilityFragmentHostMixin
        from quorune.characteristic_read_frames import read_compiled_characteristics
        from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin
        from quorune.model import CardInstance

        class Host(AbilityFragmentHostMixin, CharacteristicEvaluationHostMixin):
            pass

        host = Host()
        card = CardInstance(object_id="fixture", ref="C1", oracle_id="fixture", printed_name="Fixture",
                            controller="A", owner="A", zone="battlefield")
        with (
            characteristic_read_frame(host),
            patch.object(host, "card_record", return_value=None, create=True) as record,
            patch.object(host, "_compiled_fragment_fields", return_value=([{"kind": "witness"}], False)) as fragments,
        ):
            first = read_compiled_characteristics(host, card, "ability_fragments")
            first[0]["kind"] = "changed"
            self.assertEqual([{"kind": "witness"}], read_compiled_characteristics(host, card, "ability_fragments"))
            record.assert_called_once_with(card)
            fragments.assert_called_once()

    def test_typed_activation_within_compiled_base_keeps_wire_outputs_detached(self):
        from quorune.abilities import ActivatedAbility
        from quorune.characteristic_evaluation import _base_characteristic_state, evaluate_card_characteristics
        from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin
        from quorune.abilities import compiled_activation_models
        from quorune.model import CardInstance
        from quorune.native_rules import native

        ability = ActivatedAbility("fixture", 0, "{T}: Activate", "{T}", "Activate", ("battlefield",), {}, tap_source=True)
        catalog = native.CompiledActivationModels((ability,))
        card = CardInstance("card", "incarnation", "fixture", "Synthetic", "A", "A", "battlefield")
        base = {"name": "Synthetic", "type_line": "Creature", "activated_abilities": catalog}

        class Host(CharacteristicEvaluationHostMixin):
            semantics = SimpleNamespace(programs_for_oracle=lambda _: ())
            state = SimpleNamespace(cards={}, players={})

            def card_record(self, card):
                return None

            def _compiled_base_characteristics(self, card, record, **options):
                return base.copy()

        host = Host()
        expected = [ability.to_dict()]
        with characteristic_read_frame(host):
            internal = host._read_compiled_base(card, _retain_activated_models=True)
            self.assertIs(catalog, internal["activated_abilities"])
            self.assertIs(ability, _base_characteristic_state(card, internal).activated_abilities[0])
            scalar = host._read_compiled_base_selection(card, "activated_abilities", None)
            self.assertEqual(expected, scalar)
            scalar[0]["zones"].append("graveyard")
            projected = host._read_compiled_base_selection(card, ("activated_abilities", "name"), None)
            self.assertEqual(expected, projected["activated_abilities"])
            self.assertEqual(expected, host._read_compiled_base(card)["activated_abilities"])
            self.assertEqual(expected, evaluate_card_characteristics(card, internal)["activated_abilities"])
            self.assertIs(ability, compiled_activation_models(internal["activated_abilities"])[0])
            layered = evaluate_card_characteristics(card, internal, _retain_activated_models=True)
            self.assertEqual((ability,), compiled_activation_models(layered["activated_abilities"]))
            from quorune.rules.activation.query import current_activation_catalog

            self.assertEqual((ability,), current_activation_catalog(host, card, layered))

    def test_battlefield_discovery_is_lazy_and_preserves_copy_provenance(self):
        from quorune.copiable_program_source import COPIABLE_ORACLE_FIELD
        from quorune.semantic_runtime.current_ability_components import battlefield_program_sources

        def source(oracle_id, *, copied=None, phased=False, controller="A", zone="battlefield"):
            annotations = {} if copied is None else {"copy_overrides": {COPIABLE_ORACLE_FIELD: copied}}
            return SimpleNamespace(
                oracle_id=oracle_id, phased_out=phased, controller=controller,
                zone=zone, annotations=annotations,
            )

        first = source("printed", copied="copied")
        custom = source("custom-token:fixture")
        first.attached_to = custom.attached_to = "receiver"
        receiver = SimpleNamespace(zone="battlefield", object_id="receiver")
        other = source("unrelated")
        missing = source("missing")
        ordered = [
            source("phased", phased=True), source("outside", zone="graveyard"),
            source("inactive", controller="B"), first, custom, other, missing,
        ]
        log = []
        programs = ("first-program", "second-program")
        record = object()

        def select(oracle_id, *, active_zone, event):
            log.append(("select", oracle_id, active_zone, event))
            return programs if oracle_id == "copied" else ()

        def require(oracle_id):
            log.append(("require", oracle_id))
            if oracle_id == "missing":
                raise KeyError(oracle_id)

        def card_record(card):
            log.append(("record", card.oracle_id))
            return record

        host = SimpleNamespace(
            active_seats=("A",), semantics=SimpleNamespace(runtime_handler_programs_for_oracle=select),
            card_db=SimpleNamespace(require_oracle_id=require), card_record=card_record,
            _semantic_event_sources=lambda *, zones: ordered,
        )
        discovered = battlefield_program_sources(host, "fixture.event", active_controllers_only=True)
        self.assertEqual([], log)
        self.assertEqual((first, record, programs, False), next(discovered))
        self.assertEqual([("select", "copied", "battlefield", "fixture.event"), ("record", "printed")], log)
        with self.assertRaisesRegex(KeyError, "missing"):
            next(discovered)
        self.assertEqual(("require", "missing"), log[-1])

        log.clear()
        attachment_sources = battlefield_program_sources(
            host, "fixture.restriction", active_controllers_only=True,
            printed_oracle=True, attachment_subject=receiver,
        )
        self.assertEqual((first, None, (), True), next(attachment_sources))
        self.assertEqual((custom, None, (), True), next(attachment_sources))
        self.assertEqual([("select", "printed", "battlefield", "fixture.restriction"), ("require", "copied")], log)
        with self.assertRaisesRegex(KeyError, "missing"):
            next(attachment_sources)
        self.assertIn(("require", "unrelated"), log)

    def test_object_query_peeks_detach_only_the_selected_cached_fields(self):
        from quorune import characteristic_read_frames as frames
        from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin

        class Host(CharacteristicEvaluationHostMixin):
            state = SimpleNamespace(cards={"card": object()})

        host = Host()
        shared = ["flying"]
        effective = {
            "type_line": "Creature",
            "colors": shared,
            "keywords": shared,
            "mana_cost": "{U}",
            "unrelated": [1, 2, 3],
        }
        with patch.object(host, "_read_effective_card_data", return_value=(effective, None)) as read:
            with characteristic_read_frame(host), patch.object(
                frames, "_copy_root_read", wraps=frames._copy_root_read,
            ) as clone:
                frames.read_object_query_characteristics(host, "card")
                projected = frames.read_object_query_characteristics(host, "card")
                self.assertEqual("{U}", projected["mana_cost"])
                self.assertNotIn("unrelated", projected)
                self.assertIs(projected["keywords"], projected["colors"])
                projected["keywords"].append("haste")
                reread = frames.read_object_query_characteristics(host, "card")
                self.assertEqual(["flying"], reread["keywords"])
                clone.assert_called_once()
                read.assert_called_once()

        class CustomText(str):
            pass

        effective["keywords"] = [CustomText("flying")]
        with patch.object(host, "_read_effective_card_data", return_value=(effective, None)):
            with characteristic_read_frame(host), patch.object(
                frames, "_copy_root_read", wraps=frames._copy_root_read,
            ) as clone:
                frames.read_object_query_characteristics(host, "card")
                fallback = frames.read_object_query_characteristics(host, "card")
                self.assertIs(type(fallback["keywords"][0]), CustomText)
                self.assertEqual(2, clone.call_count)

        with patch.object(host, "_effective_card_data", return_value=effective) as override:
            with characteristic_read_frame(host):
                self.assertIs(frames.read_object_query_characteristics(host, "card"), effective)
                override.assert_called_once_with("card")

    def test_only_reads_in_a_shared_frame_store_a_detached_result(self):
        host = object()
        value = {"keywords": ["flying"]}
        from quorune.characteristic_read_frames import _copy_root_read

        with patch("quorune.characteristic_read_frames._copy_root_read", wraps=_copy_root_read) as clone:
            self.assertIs(value, memoized_characteristic_read(host, "root", lambda: value))
            clone.assert_not_called()

            with characteristic_read_frame(host):
                self.assertIs(value, memoized_characteristic_read(host, "nested", lambda: value))
                value["keywords"].append("haste")
                result = memoized_characteristic_read(host, "nested", lambda: self.fail("cache lost"))
                self.assertEqual({"keywords": ["flying"]}, result)
            self.assertEqual(2, clone.call_count)

    def test_immutable_cache_reads_skip_copy_and_reuse_the_active_frame(self):
        from quorune import characteristic_read_frames as frames

        if frames._quorune_rules_native is None:
            self.skipTest("Native rules extension is not installed")
        host = object()
        reads = []

        def read(value):
            reads.append(value)
            return value

        with characteristic_read_frame(host):
            with (
                patch.object(frames, "characteristic_read_frame", wraps=frames.characteristic_read_frame) as scope,
                patch.object(frames._quorune_rules_native, "copy_characteristic_snapshot") as clone,
            ):
                for index, value in enumerate((None, False, True, ())):
                    self.assertIs(value, memoized_characteristic_read(host, index, lambda: read(value)))
                    self.assertIs(value, memoized_characteristic_read(host, index, lambda: self.fail("cache lost")))
                self.assertEqual([None, False, True, ()], reads)
                scope.assert_not_called()
                clone.assert_not_called()

        class CustomTuple(tuple):
            def __deepcopy__(self, memo):
                return ("copied through the custom hook",)

        with characteristic_read_frame(host):
            original = CustomTuple()
            self.assertIs(original, memoized_characteristic_read(host, "custom", lambda: original))
            self.assertEqual(
                ("copied through the custom hook",),
                memoized_characteristic_read(host, "custom", lambda: self.fail("cache lost")),
            )

    def test_characteristic_snapshots_preserve_aliases_and_cycles(self):
        from quorune.characteristic_read_frames import _copy_root_read

        shared = []
        value = (shared, shared)
        shared.append(value)
        copied = _copy_root_read(value)
        self.assertIsNot(copied, value)
        self.assertIsNot(copied[0], shared)
        self.assertIs(copied[0], copied[1])
        self.assertIs(copied[0][0], copied)

    def test_compatible_tuple_copy_keeps_immutable_prefix_and_detaches_later_aliases(self):
        from quorune.characteristic_read_frames import _copy_root_read

        nested_atomic = (99, b"fixed")
        immutable = ("prefix", 27, nested_atomic, True)
        self.assertIs(immutable, _copy_root_read(immutable, deepcopy_compatible=True))
        self.assertIsNot(immutable, _copy_root_read(immutable))

        shared = []
        original = (*immutable, shared, {"repeat": shared})
        copied = _copy_root_read(original, deepcopy_compatible=True)
        self.assertEqual(original, copied)
        self.assertIsNot(original, copied)
        self.assertIs(nested_atomic, copied[2])
        self.assertIsNot(shared, copied[4])
        self.assertIs(copied[4], copied[5]["repeat"])
        copied[4].append("private to this read")
        self.assertEqual([], shared)

    def test_copied_static_sources_outside_battlefield_do_not_enter_the_frame(self):
        from quorune import characteristic_evaluation_host as owner

        host = owner.CharacteristicEvaluationHostMixin()
        with patch.object(owner, "memoized_characteristic_read") as read:
            for zone in ("graveyard", "exile", "command"):
                with self.subTest(zone=zone):
                    self.assertIsNone(host._copied_static_source_fragments(SimpleNamespace(zone=zone)))
        read.assert_not_called()

    def test_compatible_snapshot_copy_detaches_mixed_dictionaries(self):
        from quorune.characteristic_read_frames import _copy_root_read

        shared = []
        original = {"label": "fixture", "one": shared, "two": shared}
        shared.append(original)
        copied = _copy_root_read(original, deepcopy_compatible=True)
        self.assertIsNot(original, copied)
        self.assertIsNot(shared, copied["one"])
        self.assertIs(copied["one"], copied["two"])
        self.assertIs(copied, copied["one"][0])
        copied["two"].append("edit")
        self.assertEqual([original], shared)

        events = []

        class CustomKey(str):
            def __deepcopy__(self, memo):
                events.append("key copied")
                return str(self)

        fallback = _copy_root_read({CustomKey("extension"): ["source"]}, deepcopy_compatible=True)
        self.assertIs(type(next(iter(fallback))), str)
        self.assertEqual({"extension": ["source"]}, fallback)
        self.assertEqual(["key copied"], events)

    def test_snapshot_copy_hook_shares_memo_and_preserves_iterator_errors(self):
        from copy import deepcopy
        from quorune.characteristic_read_frames import _copy_root_read

        class ReadValue:
            def __init__(self, source, *, edit=False):
                self.source = source
                self.edit = edit

            def __deepcopy__(self, memo):
                if self.edit:
                    self.source["changed"] = 1
                result = ReadValue(None)
                memo[id(self)] = result
                result.source = deepcopy(self.source, memo)
                return result

        shared = []
        typed = ReadValue(shared)
        graph = {"plain": shared, "typed": typed, "alias": typed}
        shared.append(graph)
        copied = _copy_root_read(graph)
        self.assertIs(copied["plain"], copied["typed"].source)
        self.assertIs(copied["typed"], copied["alias"])
        self.assertIs(copied, copied["plain"][0])

        edited = {}
        edited["hook"] = ReadValue(edited, edit=True)
        with self.assertRaisesRegex(RuntimeError, "dictionary changed size"):
            _copy_root_read(edited)

    def test_characteristic_mapping_copy_distinguishes_shallow_root_and_source_cycles(self):
        from quorune import characteristic_read_frames as frames

        if frames._COPY_MAPPING_ROOT is None:
            self.skipTest("Native characteristic mapping copy is unavailable")
        shared = []
        source = {"first": shared, "again": shared}
        source["source"] = source
        shared.append(source)
        with patch.object(frames, "_COPY_MAPPING_ROOT", wraps=frames._COPY_MAPPING_ROOT) as fuse:
            detached = frames.copy_characteristic_base(source, frames._copy_root_read, dict)
        fuse.assert_called_once()
        self.assertEqual(list(source), list(detached))
        self.assertIsNot(source, detached["source"])
        self.assertIsNot(detached, detached["source"])
        self.assertIs(detached["source"], detached["source"]["source"])
        self.assertIs(detached["source"], detached["first"][0])
        self.assertIs(detached["first"], detached["again"])
        self.assertIs(detached["first"], detached["source"]["first"])
        self.assertIsNot(shared, detached["first"])
        detached["first"].append("isolated")
        self.assertEqual(1, len(shared))

    def test_characteristic_mapping_copy_falls_back_on_the_unmodified_shallow_root(self):
        from quorune import characteristic_read_frames as frames

        if frames._COPY_MAPPING_ROOT is None:
            self.skipTest("Native characteristic mapping copy is unavailable")
        shared = []
        calls = []

        class ObserveCopy:
            def __deepcopy__(self, memo):
                calls.append(True)
                source["new"] = 1
                copied = memo[id(shared)]
                copied.append("through hook")
                return copied

        source = {"first": shared, "extension": ObserveCopy(), "again": shared}
        detached = frames.copy_characteristic_base(source, frames._copy_root_read, dict)
        self.assertEqual([True], calls)
        self.assertNotIn("new", detached)
        self.assertEqual(1, source["new"])
        self.assertIs(detached["first"], detached["extension"])
        self.assertIs(detached["first"], detached["again"])
        self.assertEqual(["through hook"], detached["first"])
        self.assertEqual([], shared)

    def test_characteristic_mapping_copy_preserves_the_compatible_depth_cutoff(self):
        from quorune import characteristic_read_frames as frames

        if frames._COPY_MAPPING_ROOT is None:
            self.skipTest("Native characteristic mapping copy is unavailable")

        def nested(depth):
            value = None
            for _ in range(depth):
                value = [value]
            return {"nested": value}

        with patch.object(frames, "deepcopy", return_value={"fallback": True}) as fallback:
            plain = nested(99)
            self.assertEqual(plain, frames.copy_characteristic_base(plain, frames._copy_root_read, dict))
            fallback.assert_not_called()
            deep = nested(100)
            self.assertEqual({"fallback": True}, frames.copy_characteristic_base(deep, frames._copy_root_read, dict))
            fallback.assert_called_once()
            self.assertIsNot(deep, fallback.call_args.args[0])
            self.assertIs(deep["nested"], fallback.call_args.args[0]["nested"])

    def test_characteristic_mapping_copy_keeps_replaced_evaluator_and_native_copiers(self):
        from quorune import characteristic_evaluation as evaluator
        from quorune import characteristic_read_frames as frames
        from quorune.model import CardInstance

        if frames._COPY_MAPPING_ROOT is None:
            self.skipTest("Native characteristic mapping copy is unavailable")
        card = CardInstance("card", "logical", "fixture", "Synthetic", "A", "A", "library")
        base = {"name": "Synthetic", "type_line": "Creature", "keywords": ["Flying"]}
        native = frames._quorune_rules_native
        with patch.object(frames, "_COPY_MAPPING_ROOT", wraps=frames._COPY_MAPPING_ROOT) as fuse:
            with patch.object(evaluator, "_copy_root_read", wraps=frames._copy_root_read) as replaced:
                expected = evaluator.evaluate_card_characteristics(card, base)
                replaced.assert_called_once()
                self.assertIsNot(base, replaced.call_args.args[0])
                self.assertIs(base["keywords"], replaced.call_args.args[0]["keywords"])
                self.assertEqual({"deepcopy_compatible": True}, replaced.call_args.kwargs)
            with patch.object(native, "copy_characteristic_snapshot", wraps=native.copy_characteristic_snapshot) as replaced:
                self.assertEqual(expected, evaluator.evaluate_card_characteristics(card, base))
                replaced.assert_called_once()
            fuse.assert_not_called()

    def test_characteristic_mapping_copy_keeps_the_evaluators_live_mapping_constructor(self):
        from quorune import characteristic_evaluation as evaluator
        from quorune import characteristic_read_frames as frames
        from quorune.model import CardInstance

        card = CardInstance("card", "logical", "fixture", "Synthetic", "A", "A", "library")
        base = {"name": "Synthetic", "type_line": "Creature", "keywords": ["Flying"]}
        seen = []

        def replaced_copy(*args, **kwargs):
            self.fail("The existing copier must be captured before the constructor runs")

        def construct(value):
            result = dict(value)
            if value is base:
                seen.append(value)
                result["name"] = "Constructor output"
                evaluator._copy_root_read = replaced_copy
            return result

        with (
            patch.object(evaluator, "dict", construct, create=True),
            patch.object(evaluator, "_copy_root_read", frames._copy_root_read),
            patch.object(frames, "_COPY_MAPPING_ROOT") as fuse,
        ):
            result = evaluator.evaluate_card_characteristics(card, base)
        fuse.assert_not_called()
        self.assertEqual([base], seen)
        self.assertEqual("Constructor output", result["name"])

    def test_snapshot_fallback_visits_live_source_after_a_nested_hook(self):
        from copy import deepcopy
        from quorune.characteristic_read_frames import _copy_root_read

        seen = []

        class ExtendList:
            def __init__(self, source):
                self.source = source

            def __deepcopy__(self, memo):
                seen.append(("hook", id(self.source) in memo))
                self.source.append("added by the hook")
                return {"source": deepcopy(self.source, memo)}

        for container in (list, tuple):
            with self.subTest(container=container):
                seen.clear()
                earlier = ["before"]
                later = ["after"]
                hook = ExtendList(later)
                graph = {
                    "earlier": earlier, "hook": container(("prefix", hook)),
                    "later": later, "alias": earlier,
                }
                copied = _copy_root_read(graph)
                self.assertEqual([("hook", False)], seen)
                self.assertEqual(["after", "added by the hook"], copied["later"])
                self.assertIs(copied["later"], copied["hook"][1]["source"])
                self.assertIs(copied["earlier"], copied["alias"])
                self.assertIsNot(copied["earlier"], earlier)
                self.assertIsNot(copied["later"], later)

    def test_snapshot_detects_custom_keys_before_replacing_builtin_values(self):
        from quorune.characteristic_read_frames import _copy_root_read

        events = []

        class CollidingKey:
            def __hash__(self):
                return hash("data")

            def __eq__(self, other):
                events.append("compared")
                return self is other

            def __deepcopy__(self, memo):
                events.append("copied")
                return "key"

        filler, custom = CollidingKey(), CollidingKey()
        value = {filler: None, "data": [], "label": None}
        del value[filler]
        value[custom] = True
        events.clear()

        self.assertEqual({"data": [], "key": True, "label": None}, _copy_root_read(value))
        self.assertEqual(["copied"], events)

    def test_top_level_reads_recompute_after_mutation_and_hosts_never_share_frames(self):
        first=object();second=object();state={'power':1};calls=[]
        def read():calls.append(state['power']);return dict(state)
        self.assertEqual(1,memoized_characteristic_read(first,'same',read)['power'])
        state['power']=4
        self.assertEqual(4,memoized_characteristic_read(first,'same',read)['power'])
        with characteristic_read_frame(first):
            self.assertEqual(4,memoized_characteristic_read(first,'same',read)['power'])
            with characteristic_read_frame(second):
                self.assertEqual(9,memoized_characteristic_read(second,'same',lambda:{'power':9})['power'])
            self.assertEqual(4,memoized_characteristic_read(first,'same',lambda:self.fail('Outer host frame lost'))['power'])
        self.assertEqual([1,4,4],calls)

    def test_failed_and_reentrant_reads_do_not_publish_provisional_values(self):
        host=object();calls=[]
        def outer():
            calls.append('outer')
            inner=memoized_characteristic_read(host,'recursive',lambda:{'value':'inner'})
            self.assertEqual('inner',inner['value']);return {'value':'complete'}
        with characteristic_read_frame(host):
            self.assertEqual('complete',memoized_characteristic_read(host,'recursive',outer)['value'])
            self.assertEqual('complete',memoized_characteristic_read(host,'recursive',lambda:self.fail('Completed value lost'))['value'])
            with self.assertRaisesRegex(ValueError,'failed'):
                memoized_characteristic_read(host,'failure',lambda:(_ for _ in ()).throw(ValueError('failed')))
            self.assertEqual({'value':'recovered'},memoized_characteristic_read(host,'failure',lambda:{'value':'recovered'}))
        self.assertEqual(['outer'],calls)
        self.assertEqual({'value':'new-root'},memoized_characteristic_read(host,'recursive',lambda:{'value':'new-root'}))

    def test_layer_flags_and_prospective_object_identities_are_independent_keys(self):
        host=object();live=object();prospective=object()
        with characteristic_read_frame(host):
            keys=(('card',id(live),False,False,5,True),('card',id(live),False,False,None,True),
                  ('card',id(live),True,False,5,True),('card',id(live),False,True,5,True),
                  ('card',id(live),False,False,5,False),('card',id(prospective),False,False,5,True))
            for index,key in enumerate(keys):self.assertEqual(index,memoized_characteristic_read(host,key,lambda value=index:value))
            for index,key in enumerate(keys):self.assertEqual(index,memoized_characteristic_read(host,key,lambda:self.fail('Distinct read key lost')))


if __name__=='__main__':unittest.main()
