"""CR 603.6 and 603.10 at the committed zone-event boundary."""
import unittest
from unittest.mock import patch

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE, StaticComponentSpec, ability_fragment_to_dict
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.phasing import phase_out_permanents
from quorune.errors import GameRuleError
from quorune.semantics import SemanticProgram
from quorune.zone_trigger_events import ZoneTransitionKind, normalized_zone_trigger_events
from tests.test_zone_trigger_events import occurrence
from native_database_fixture import native_database_teardown


class CommittedZoneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def table(self):
        session = make_session(self.db, self.mishra, self.zimone, players=4, seed=6030610)
        keep_all(session)
        engine = session.engine
        return (session, find_fixture_card(engine, "A", "Arcum Dagsson"),
                find_fixture_card(engine, "A", "Brudiclad, Telchor Engineer"))

    def observe(self, engine, source, event, *, layered=False):
        key = f"{source.oracle_id}:watch:{event}"
        engine.semantics.put(SemanticProgram(
            key=key, label=key, oracle_id=source.oracle_id, ability_id=f"watch:{event}",
            active_zone="battlefield", event=event, effects=[],
            coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE] if layered else [],
        ))
        return key

    def observations(self, engine, keys):
        return [(item.label, item["context"]["card"], item["context"]["controller"])
                for batch in engine.state.pending_trigger_batches
                for item in batch.items if item.label in keys]

    def test_batch_checks_both_newcomers_against_final_components(self):
        def run(stripped):
            session, first, second = self.table()
            engine = session.engine
            cards = first, second
            keys = {c.object_id: self.observe(engine, c, "creature.enter", layered=True)
                    for c in cards}
            effective = engine._effective_card_data

            def final_view(card, *args, **kwargs):
                data = effective(card, *args, **kwargs)
                if isinstance(card, str) or card.object_id not in keys or card.zone != "battlefield":
                    return data
                fragments = () if stripped and card.object_id == first.object_id else (ability_fragment_to_dict(StaticComponentSpec(keys[card.object_id])),)
                return {**data, "ability_fragments": fragments}

            # Supply the layer solver's output, keeping discovery and admission real.
            with patch.object(engine, "_effective_card_data", side_effect=final_view):
                engine._move_cards_simultaneously(
                    tuple((c.object_id, "battlefield") for c in cards),
                    destination_controllers={first.object_id: "A", second.object_id: "C"},
                    reason="simultaneous newcomers",
                )
            actual = self.observations(engine, keys.values())
            self.assertCountEqual(actual, [
                (keys[source.object_id], subject.ref, subject.controller)
                for source in cards if not stripped or source is second
                for subject in cards
            ])
            return actual

        for stripped in (False, True):
            self.assertEqual(run(stripped), run(stripped))

    def test_animated_tapped_arrival_has_only_final_types(self):
        before = {"type_line": "Land", "mana_value": 0}
        after = {"type_line": "Land Creature — Forest Dryad", "power": 3, "toughness": 3}
        value = occurrence(previous_characteristics=before, current_characteristics=after, tapped=True)
        after["type_line"] = "Land"
        events = normalized_zone_trigger_events(value)
        self.assertEqual(["permanent.enter", "creature.enter", "land.enter"], [e.kind for e in events])
        for event in events:
            self.assertEqual("after", event.source_timing)
            self.assertTrue(event.context["tapped"])
            self.assertEqual({"creature", "land"}, set(event.context["types"]))
            self.assertEqual(value.current_logical_object_id, event.context["card_object_identity"])
        self.assertEqual("Land", value.previous_characteristics["type_line"])
        plain = occurrence(previous_characteristics=before, current_characteristics=before)
        self.assertEqual(["permanent.enter", "land.enter"],
                         [e.kind for e in normalized_zone_trigger_events(plain)])

    def test_simultaneous_sacrifice_uses_departing_observer_only_for_lookback(self):
        session, observer, other = self.table()
        engine = session.engine
        cards = observer, other
        for card in cards:
            engine.move_card(card.object_id, "battlefield", controller="C")
        sacrifice = self.observe(engine, observer, "permanent.sacrificed")
        anywhere = self.observe(engine, observer, "card.enter_graveyard")
        engine._move_cards_simultaneously(
            tuple((c.object_id, "graveyard") for c in cards),
            transition_kinds={c.object_id: ZoneTransitionKind.SACRIFICE for c in cards},
            reason="simultaneous sacrifice",
        )
        self.assertCountEqual([(sacrifice, c.ref, "C") for c in cards],
                              self.observations(engine, {sacrifice, anywhere}))
        self.assertTrue(all(c.zone == "graveyard" and c.controller == "A" for c in cards))

    def test_replaced_counter_retains_old_spell_and_controller(self):
        for physical in (True, False):
            value = occurrence(
                origin="stack", destination="exile", previous_controller="D",
                current_controller="A", card_object=physical,
                previous_characteristics={"type_line": "Instant"},
                current_characteristics={"type_line": "Creature"},
                transition_kind=ZoneTransitionKind.COUNTERED_SPELL,
            )
            event, = normalized_zone_trigger_events(value)
            self.assertEqual(("spell.countered", "before"), (event.kind, event.source_timing))
            self.assertEqual("D", event.context["controller"])
            self.assertEqual(value.previous_logical_object_id, event.context["card_object_identity"])
            self.assertEqual({"instant"}, set(event.context["types"]))
        ordinary = occurrence(origin="stack", destination="exile")
        self.assertEqual((), normalized_zone_trigger_events(ordinary))

    def test_private_transfer_is_silent_and_invalid_move_preserves_views(self):
        self.assertEqual((), normalized_zone_trigger_events(occurrence(origin="hand", destination="library")))
        session, first, _ = self.table()
        engine = session.engine

        def snapshot():
            return engine.state.to_dict(), [session.projector._snapshot(f"pilot:{seat}") for seat in "ABCD"]

        before = snapshot()
        for seat, view in zip("ABCD", before[1], strict=True):
            self.assertEqual({seat}, {s for s, player in view["players"].items() if "hand" in player})
        with self.assertRaisesRegex(GameRuleError, "battlefield permanent"):
            engine._move_cards_simultaneously(
                ((first.object_id, "battlefield"),), reason="invalid sacrifice",
                transition_kinds={first.object_id: ZoneTransitionKind.SACRIFICE},
            )
        self.assertEqual(before, snapshot())

    def test_phased_in_permanent_leaves_with_owner(self):
        session, departing, phased = self.table()
        engine = session.engine
        observer = find_fixture_card(engine, "C", "Arcane Signet")
        for card in (observer, departing, phased):
            engine.move_card(card.object_id, "battlefield", controller=card.owner)
        phase_out_permanents(
            engine, (ContinuousObjectIdentity(phased.object_id, phased.logical_object_id),),
            actor="A", reason="phase one owned permanent",
        )
        self.assertTrue(phased.phased_out)
        key = self.observe(engine, observer, "permanent.leave")
        old_ref = departing.ref
        engine._eliminate_players(("A",), reason="owner leaves")
        self.assertEqual(("outside", "outside"), (departing.zone, phased.zone))
        self.assertEqual([(key, old_ref, "A")], self.observations(engine, {key}))

    def test_static_tapped_entry_is_observed_without_tap_event(self):
        session, observer, _ = self.table()
        engine = session.engine
        bridge = find_fixture_card(engine, "A", "Mistvault Bridge")
        engine.move_card(observer.object_id, "battlefield", controller="A")
        tap = self.observe(engine, observer, "permanent.tap")
        enter = self.observe(engine, observer, "land.enter")
        engine.move_card(bridge.object_id, "battlefield", controller="A", tapped=False, semantic_events=True)
        self.assertTrue(bridge.tapped)
        self.assertEqual([(enter, bridge.ref, "A")], self.observations(engine, {tap, enter}))
        item, = [item for batch in engine.state.pending_trigger_batches
                 for item in batch.items if item.label == enter]
        self.assertTrue(item["context"]["tapped"])
        self.assertEqual(bridge.logical_object_id, item["context"]["card_object_identity"])

    def test_first_graveyard_incarnation_is_not_reacquired(self):
        from quorune.rules.reanimation_followup import current_linked_subject

        session, observer, target = self.table()
        engine = session.engine
        for card in (observer, target):
            engine.move_card(card.object_id, "battlefield", controller="A")
        key = self.observe(engine, observer, "permanent.leave")
        original = target.logical_object_id
        engine.move_card(target.object_id, "graveyard", semantic_events=True)
        item, = [item for batch in engine.state.pending_trigger_batches
                 for item in batch.items if item.label == key]
        context = item["context"]
        self.assertEqual(original, context["card_object_identity"])
        subject = {"object_id": target.object_id, "ref": context["card"],
                   "zone_change_counter": context["card_zone_change_counter"]}
        self.assertIs(target, current_linked_subject(engine, subject, zone="graveyard"))
        engine.move_card(target.object_id, "exile")
        self.assertIsNone(current_linked_subject(engine, subject, zone="graveyard"))
        engine.move_card(target.object_id, "graveyard")
        self.assertIsNone(current_linked_subject(engine, subject, zone="graveyard"))
