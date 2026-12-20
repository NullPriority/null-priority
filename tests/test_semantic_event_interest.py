from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.rules.event_subscriptions import EVENT_SUBSCRIPTIONS_FIELD
from quorune.trigger_discovery import _source_may_observe_event, dispatch_semantic_event


class SemanticEventInterestTests(unittest.TestCase):
    def program(self, event='activate', condition=None, trust='trusted'):
        # The discovery owner pairs each program with an optional attachment payment.
        return SimpleNamespace(event=event, event_condition=condition, trust_level=trust), None

    def test_self_entry_prunes_other_entrants_without_hiding_shared_subscriptions(self):
        source = SimpleNamespace(annotations={}, ref="A1")
        own = self.program("permanent.enter.self")
        event = "permanent.enter"
        self.assertFalse(_source_may_observe_event(source, event, [own], entrant="A2"))
        self.assertTrue(_source_may_observe_event(source, event, [own], entrant="A1"))
        self.assertTrue(_source_may_observe_event(source, event, [own]))
        self.assertTrue(_source_may_observe_event(source, event, [own, self.program(event)], entrant="A2"))
        source.annotations["evoked"] = True
        self.assertTrue(_source_may_observe_event(source, event, [own], entrant="A2"))

    def test_draw_observer_invalidates_shared_reads_before_next_notification(self):
        from quorune.characteristic_read_frames import characteristic_read_frame, memoized_characteristic_read
        from quorune.trigger_discovery import _iter_event_observers

        host = SimpleNamespace()
        source = SimpleNamespace(annotations={})
        changes = []
        def read():
            return memoized_characteristic_read(host, "draw-state", lambda: len(changes))
        def programs(_):
            return "battlefield", {}, [self.program("card.drawn")]
        with characteristic_read_frame(host):
            self.assertEqual(0, read())
            for _ in _iter_event_observers(host, [source], "card.drawn", programs):
                changes.append("trigger")
                self.assertEqual(1, read())
            self.assertEqual(1, read())

    def test_only_unconditional_unrelated_subscriptions_are_rejected(self):
        source = SimpleNamespace(annotations={})
        self.assertFalse(_source_may_observe_event(source, 'card.drawn', ()))
        self.assertFalse(_source_may_observe_event(source, 'card.drawn', (
            self.program(), self.program('characteristics.evaluate'), self.program(condition={}),
        )))
        for program in (self.program('card.drawn'), self.program('card.drawn.self')):
            self.assertTrue(_source_may_observe_event(source, 'card.drawn', (program,)))

    def test_conditions_and_uncertain_metadata_keep_the_existing_path(self):
        source = SimpleNamespace(annotations={})
        for program in (
            self.program(event='card.drawn', condition={}),
            self.program(condition={EVENT_SUBSCRIPTIONS_FIELD: []}),
            self.program(trust='unresolved'),
            self.program(event=None),
        ):
            with self.subTest(program=program):
                self.assertTrue(_source_may_observe_event(source, 'card.drawn', (program,)))

    @staticmethod
    def source_tap_subscriber():
        from quorune.triggered_mana_model import (
            SOURCE_MANA_TAP_CAPABILITY, SOURCE_MANA_TAP_DAMAGE_MECHANIC, SOURCE_MANA_TAP_EVENT,
            source_mana_tap_condition,
        )

        return SimpleNamespace(
            event=SOURCE_MANA_TAP_EVENT, active_zone="battlefield", trust_level="trusted",
            coverage=(SOURCE_MANA_TAP_DAMAGE_MECHANIC,), capability_dependencies=(SOURCE_MANA_TAP_CAPABILITY,),
            event_condition=source_mana_tap_condition(),
        )

    def test_exact_source_mana_interest_keeps_matching_and_uncertain_occurrences(self):
        source = SimpleNamespace(annotations={}, zone="battlefield", logical_object_id="druid@2", controller="D")
        program = self.source_tap_subscriber()
        matching = {"card_object_identity": "druid@2", "player": "D"}
        nonmatching = {"card_object_identity": "one-of-four-lands@1", "player": "B"}

        def interested(context):
            return _source_may_observe_event(source, program.event, ((program, None),), context=context)

        self.assertTrue(interested(matching))
        self.assertFalse(interested(nonmatching))
        self.assertFalse(interested({**matching, "card_object_identity": "druid@1"}))
        self.assertFalse(interested({**matching, "player": "B"}))
        self.assertTrue(interested(None))
        self.assertTrue(interested({"player": "D"}))
        self.assertTrue(interested({**nonmatching, "intervening_condition_controller": "D"}))

        ordinary = self.program(program.event)
        self.assertTrue(_source_may_observe_event(
            source, program.event, ((program, None), ordinary), context=nonmatching,
        ))
        state_trigger = self.program("state.condition")
        self.assertTrue(_source_may_observe_event(
            source, program.event, ((program, None), state_trigger), context=nonmatching,
        ))
        program.trust_level = "unresolved"
        self.assertTrue(interested(nonmatching))

    def test_unrelated_exact_mana_tap_keeps_one_read_frame_through_observations(self):
        from quorune.characteristic_read_frames import memoized_characteristic_read
        from quorune.trigger_discovery import _iter_event_observers

        host = SimpleNamespace()
        druid = SimpleNamespace(annotations={}, zone="battlefield", logical_object_id="druid@2", controller="D")
        other = SimpleNamespace(annotations={})
        program = self.source_tap_subscriber()
        sources = (other, druid, other)
        builds = []

        def read_programs(source):
            memoized_characteristic_read(host, ("observer-probe",), lambda: builds.append("read"))
            return "battlefield", {}, ((program, None),) if source is druid else ()

        current = {"card_object_identity": "land@1", "player": "B"}
        self.assertEqual(
            [], list(_iter_event_observers(host, sources, program.event, read_programs, context=current)),
        )
        self.assertEqual(["read"], builds)
        builds.clear()
        self.assertEqual(
            [druid], [source for source, _ in _iter_event_observers(host, sources, program.event, read_programs)],
        )
        self.assertEqual(["read", "read"], builds)

    def test_spell_cast_shares_the_frame_through_empty_sources_and_refreshes_after_observers(self):
        from quorune.characteristic_read_frames import memoized_characteristic_read
        from quorune.trigger_discovery import _iter_event_observers

        host = SimpleNamespace()
        empty, printed, granted, later = (SimpleNamespace(annotations={}) for _ in range(4))
        board = {"generation": 1, "grant_present": True}
        reads = []

        def read_programs(source):
            generation = memoized_characteristic_read(
                host, ("trigger-characteristics",), lambda: reads.append(board["generation"]) or board["generation"],
            )
            fragments = ["present"] if source is granted and board["grant_present"] else []
            programs = (self.program("spell.cast"),) if source is printed else ()
            return "battlefield", {"ability_fragments": fragments, "generation": generation}, programs

        sources = _iter_event_observers(host, (empty, printed, empty, granted, later, granted), "spell.cast", read_programs)
        source, (_, characteristics, _) = next(sources)
        self.assertIs(source, printed)
        self.assertEqual(1, characteristics["generation"])

        board["generation"] = 2
        source, (_, characteristics, _) = next(sources)
        self.assertIs(source, granted)
        self.assertEqual(2, characteristics["generation"])

        board["generation"] = 3
        board["grant_present"] = False
        self.assertEqual([], list(sources))
        self.assertEqual([1, 2, 3], reads)
        self.assertTrue(_source_may_observe_event(empty, "spell.cast", (), characteristics={"ability_fragments": None}))
        self.assertFalse(_source_may_observe_event(empty, "spell.cast", (), characteristics={}))

    def test_cast_interest_keeps_effective_prowess_and_matching_subscriptions(self):
        from quorune.ability_fragments import (
            SpellCastKeywordTriggerKind, SpellCastKeywordTriggerSpec, ability_fragment_to_dict,
        )
        from quorune.rules.event_subscriptions import FixedEventSubscription, FixedEventSubscriptionSet
        from quorune.semantics import SemanticProgram

        source = SimpleNamespace(annotations={}, object_kind="card")
        program = SemanticProgram(
            key="fixture:observer", label="Fixture observer", event="activate", oracle_id="fixture",
            trust_level="trusted", tests=["fixture-observer"],
            provenance={"source_oracle_hash": "0"*64, "source_rulings_hash": "1"*64,
                        "authored_by": "fixture", "review_status": "reviewed"},
        )
        def observes(programs, fragments):
            return _source_may_observe_event(source, "spell.cast", programs,
                                             characteristics={"ability_fragments": fragments})

        cascade = SpellCastKeywordTriggerSpec(SpellCastKeywordTriggerKind.CASCADE)
        prowess = SpellCastKeywordTriggerSpec(SpellCastKeywordTriggerKind.PROWESS)
        self.assertFalse(observes((), (cascade,)))
        self.assertFalse(observes([(program, None)], [ability_fragment_to_dict(cascade)]))
        self.assertTrue(observes((), [ability_fragment_to_dict(prowess)]))
        self.assertTrue(observes((), ["unknown-fixture-fragment"]))
        program.event_condition = FixedEventSubscriptionSet((
            FixedEventSubscription("creature.enter"), FixedEventSubscription("spell.cast.self"),
        )).to_condition()
        self.assertTrue(observes([(program, None)], ()))
        program.event_condition = {EVENT_SUBSCRIPTIONS_FIELD: []}
        self.assertTrue(observes([(program, None)], ()))
        program.event_condition = None
        program.event = "state.condition"
        self.assertTrue(observes([(program, None)], ()))
        source.object_kind = "emblem"
        self.assertTrue(observes((), ()))

    def test_printed_observer_proof_honors_self_and_explicit_subscriptions(self):
        from quorune.native_observer_interest import _plain_tap_printed_programs
        from quorune.rules.event_subscriptions import FixedEventSubscription, FixedEventSubscriptionSet
        from quorune.semantics import SemanticProgram

        source = SimpleNamespace(oracle_id="fixture", zone="battlefield")
        program = SemanticProgram(key="fixture:observer", label="Observer", event="activate")
        program.trust_level = "trusted"
        reads = []

        def programs(oracle_id, *, active_zone):
            reads.append((oracle_id, active_zone))
            return (program,)

        registry = SimpleNamespace(programs_for_oracle=programs)
        program.event_condition = FixedEventSubscriptionSet((
            FixedEventSubscription("creature.enter.self"),
            FixedEventSubscription("permanent.sacrificed"),
        )).to_condition()
        self.assertFalse(_plain_tap_printed_programs(registry, source, "creature.enter"))
        self.assertFalse(_plain_tap_printed_programs(registry, source, "permanent.sacrificed"))
        self.assertTrue(_plain_tap_printed_programs(registry, source, "spell.mana_paid"))
        self.assertEqual([("fixture", "battlefield")] * 3, reads)
        program.trust_level = "unresolved"
        self.assertFalse(_plain_tap_printed_programs(registry, source, "spell.mana_paid"))

    def test_observer_proof_retains_only_matching_grants_and_unknown_effects(self):
        from quorune.ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_to_dict
        from quorune.continuous_effect_model import ContinuousEffect, ContinuousOperation, Layer
        from quorune.native_observer_interest import _can_supply_observer

        color_change = ContinuousEffect("color", "source", Layer.COLOR, "5", 1, (
            ContinuousOperation("remove_all_colors"),
        ))
        grant = GrantedTriggeredAbilitySpec("grant", "test:grant", "creature.enter.self", "A trigger")
        grant_effect = ContinuousEffect("grant", "source", Layer.ABILITY, "6", 2, (
            ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(grant)),
        ))
        self.assertFalse(_can_supply_observer(color_change, "creature.enter"))
        self.assertFalse(_can_supply_observer(grant_effect, "permanent.tap"))
        self.assertTrue(_can_supply_observer(grant_effect, "creature.enter"))
        self.assertTrue(_can_supply_observer(object(), "creature.enter"))

    def test_plain_tap_observer_proof_accepts_only_valid_activation_history(self):
        from quorune.native_observer_interest import _plain_tap_battlefield_source

        def source(annotations):
            return SimpleNamespace(
                zone="battlefield", object_kind="card", oracle_id="fixture", is_token=False,
                face_down=False, phased_out=False, active_face=None, shared_type_doors=None,
                permanent_composition=None, attached_to=None, suspected_at=None,
                annotations=annotations, counters={}, attachments=[], temporary_keywords=[],
            )

        self.assertTrue(_plain_tap_battlefield_source(source({})))
        self.assertTrue(_plain_tap_battlefield_source(source({"last_permanent_activation": ["inc-1", 0]})))
        self.assertTrue(_plain_tap_battlefield_source(source({"last_permanent_activation": ["inc-1", 3]})))
        for bad in (
            {"last_permanent_activation": ["", 0]},
            {"last_permanent_activation": ["inc-1", -1]},
            {"last_permanent_activation": ["inc-1", True]},
            {"last_permanent_activation": ("inc-1", 0)},
            {"last_permanent_activation": ["inc-1", 0], "extra": 1},
            {"granted_ability_fragments": []},
        ):
            self.assertFalse(_plain_tap_battlefield_source(source(bad)), bad)

    def test_shared_keyword_paths_remain_available_for_their_actual_events(self):
        self.assertTrue(_source_may_observe_event(SimpleNamespace(annotations={}), "spell.cast", ()))
        cases = (
            ({"evoked": True}, "permanent.enter"),
            ({"fixed_blitz_designation": {}}, "creature.dies"),
            ({"fixed_blitz_designation": {"schema_version": 2}}, "permanent.graveyard"),
        )
        for annotations, event in cases:
            with self.subTest(annotations=annotations, event=event):
                source = SimpleNamespace(annotations=annotations)
                self.assertTrue(_source_may_observe_event(source, event, ()))
                self.assertFalse(_source_may_observe_event(source, "state.condition", ()))
        malformed = SimpleNamespace(annotations={"fixed_blitz_designation": False})
        self.assertFalse(_source_may_observe_event(malformed, "permanent.graveyard", ()))

    def test_shared_observer_read_is_detached_while_an_observer_can_mutate(self):
        from quorune.characteristic_read_frames import characteristic_read_frame, memoized_characteristic_read
        from quorune.trigger_discovery import _iter_event_observers

        host = SimpleNamespace()
        version = [0]
        read = lambda: version[0]
        seen = []
        sources = (
            SimpleNamespace(annotations={"evoked": True}),
            SimpleNamespace(annotations={}),
        )

        def read_programs(source):
            value = memoized_characteristic_read(host, "board", read)
            seen.append(value)
            return "battlefield", {}, []

        with characteristic_read_frame(host):
            for _ in _iter_event_observers(host, sources, "permanent.enter", read_programs, shared_reads=True):
                version[0] += 1
                self.assertEqual(1, memoized_characteristic_read(host, "board", read))
            self.assertEqual(1, memoized_characteristic_read(host, "board", read))
        self.assertEqual([0, 1], seen)

    def test_shared_event_reads_refresh_when_public_state_synchronization_changes_it(self):
        from quorune.characteristic_read_frames import characteristic_read_frame, memoized_characteristic_read
        from quorune.engine import CommanderEngine

        host = SimpleNamespace()
        version = [0]

        def read():
            return memoized_characteristic_read(host, "observer-input", lambda: version[0])

        def synchronize(_host, *, reason):
            version[0] += 1
            return True

        def observe(*args, **kwargs):
            self.assertEqual(1, read())
            return []

        with (
            characteristic_read_frame(host),
            patch("quorune.rules.city_blessing.synchronize_citys_blessing", side_effect=synchronize),
            patch("quorune.rules.state_triggers.observe_public_state_triggers", return_value=[]),
            patch("quorune.engine.dispatch_semantic_event", side_effect=observe) as dispatch,
        ):
            self.assertEqual(0, read())
            CommanderEngine._dispatch_semantic_event(host, "damage.dealt", {})
            dispatch.assert_called_once()

    def test_unrelated_source_dispatch_allocates_nothing_and_skips_participation(self):
        source = SimpleNamespace(zone="battlefield", annotations={})
        batch = []
        with patch('quorune.trigger_discovery._ordered_event_sources', return_value=[source]), \
             patch('quorune.trigger_discovery._event_programs_for_source',
                   return_value=('battlefield', {}, [self.program()])), \
             patch('quorune.rules.trigger_participation_runtime.typed_trigger_participations',
                   side_effect=AssertionError('Unrelated source reached participation')):
            self.assertEqual([], dispatch_semantic_event(SimpleNamespace(), 'card.drawn', {}, trigger_batch=batch))
        self.assertEqual([], batch)
        self.assertEqual({}, source.annotations)
