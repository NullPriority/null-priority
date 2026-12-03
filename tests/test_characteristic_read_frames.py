"""Characteristic memoization is a pure read frame, never a state revision cache."""

import unittest
import gc
import weakref
from types import SimpleNamespace
from unittest.mock import patch

from quorune.characteristic_read_frames import characteristic_read_frame, memoized_characteristic_read


class CharacteristicReadFrameTests(unittest.TestCase):
    def test_fixed_mana_provider_scan_shares_board_reads_until_the_scan_returns(self):
        from quorune.triggered_mana import fixed_mana_providers

        cards = [
            SimpleNamespace(object_id=name, zone_timestamp=index, phased_out=False)
            for index, name in enumerate(("first", "second"))
        ]
        program = SimpleNamespace(key="fixture-provider")
        host = SimpleNamespace(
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

        host._effective_card_data = read_card
        with patch("quorune.triggered_mana.fixed_triggered_mana_spec", return_value=object()):
            self.assertEqual((), fixed_mana_providers(host))
            board[0] = "changed"
            self.assertEqual((), fixed_mana_providers(host))
        self.assertEqual(["initial", "changed"], builds)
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

        host = SimpleNamespace(state=SimpleNamespace())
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
            complete_mana_plan_activations(host, "A", [step, step])

        self.assertEqual(["Snow Land", "Land"], reads)
        self.assertEqual([True, False], committed_snow_flags)

    def test_priority_catalog_reuses_only_its_current_pure_read_and_ends_before_mutation(self):
        import quorune.rules.action_catalog as catalog
        host=SimpleNamespace(state=SimpleNamespace());value={'power':1};calls=[]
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

    def test_chosen_mana_scan_reads_one_board_and_rechecks_the_next_scan(self):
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
                    "UPDATE cards SET faces_json = ? WHERE oracle_id = ?",
                    ('[{"name":"Fixture face","keywords":["Flying"]}]', oracle_id),
                )
                database.connection.commit()

                queries = []
                def trace(sql):
                    if sql.startswith("SELECT * FROM cards WHERE oracle_id"):
                        queries.append(sql)

                database.connection.set_trace_callback(trace)
                host = SimpleNamespace(card_db=database)
                with characteristic_read_frame(host):
                    with patch.object(database, "_row_to_card", wraps=database._row_to_card) as decode:
                        database.require_oracle_id(oracle_id)
                        database.require_oracle_id(oracle_id)
                        decode.assert_not_called()
                    self.assertEqual(1, len(queries))

                    first = database.by_oracle_id(oracle_id)
                    first.raw["fixture_field"] = ["edited"]
                    first.legalities["fixture_format"] = "edited"
                    first.faces[0]["keywords"].append("Haste")
                    second = database.by_oracle_id(oracle_id)
                    self.assertEqual(["Flying"], second.faces[0]["keywords"])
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

    def test_only_reads_in_a_shared_frame_store_a_detached_result(self):
        host = object()
        value = {"keywords": ["flying"]}
        from quorune.characteristic_read_frames import _copy_read_value

        with patch("quorune.characteristic_read_frames._copy_read_value", wraps=_copy_read_value) as clone:
            self.assertIs(value, memoized_characteristic_read(host, "root", lambda: value))
            clone.assert_not_called()

            with characteristic_read_frame(host):
                self.assertIs(value, memoized_characteristic_read(host, "nested", lambda: value))
                value["keywords"].append("haste")
                result = memoized_characteristic_read(host, "nested", lambda: self.fail("cache lost"))
                self.assertEqual({"keywords": ["flying"]}, result)
            self.assertEqual(2, sum(isinstance(entry.args[0], dict)
                                   for entry in clone.call_args_list))

    def test_characteristic_snapshots_preserve_aliases_and_cycles(self):
        from quorune.characteristic_read_frames import _copy_read_value

        shared = []
        value = (shared, shared)
        shared.append(value)
        copied = _copy_read_value(value, {})
        self.assertIsNot(copied, value)
        self.assertIsNot(copied[0], shared)
        self.assertIs(copied[0], copied[1])
        self.assertIs(copied[0][0], copied)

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
