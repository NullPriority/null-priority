"""CR601.2a source placement and additive historical checkpoint provenance."""
import scenario_protocol_fixture as scenario
import tempfile,unittest
from pathlib import Path
import state_trigger_fixture as fixtures
from quorune.cast_source_placement_model import (
    CAST_SOURCE_PLACEMENT_VERSION_FIELD, TARGET_ANNOUNCEMENT_TIMING_VERSION_FIELD,
    cast_source_placement_version,
)
from quorune.model import GameState
from quorune.record import authoritative_state_hash
from quorune.record_state_provenance import format_state_versions,validate_state_versions

class CastSourcePlacementTests(fixtures.StateTriggerFixture,unittest.TestCase):
    @staticmethod
    def use_legacy_placement(state):
        state.cast_source_placement_version = None
        state.target_announcement_timing_version = None

    def test_omitted_prospective_characteristic_binding_mutant_is_killed(self):
        from unittest.mock import patch
        self.test_public_cost_predicate_uses_layered_characteristics_after_source_leaves_hand()
        with patch('quorune.rules.casting.source_placement.prospective_characteristic_read_host',side_effect=lambda host,*_args:host),self.assertRaises(AssertionError):
            self.test_public_cost_predicate_uses_layered_characteristics_after_source_leaves_hand()

    def test_new_state_subscriptions_fail_closed_on_a_legacy_placement_checkpoint(self):
        from quorune.rules.state_triggers import observe_public_state_triggers
        from quorune.errors import GameRuleError
        session = self.session(612651003)
        self.add(session.engine, 'Emperor Crocodile', zone='hand')
        self.use_legacy_placement(session.state)
        before = authoritative_state_hash(session.state)
        with self.assertRaises(GameRuleError):observe_public_state_triggers(session.engine)
        self.assertEqual(before,authoritative_state_hash(session.state))
    def test_public_cost_predicate_uses_layered_characteristics_after_source_leaves_hand(self):
        from quorune.compiler.public_state_queries import fixed_public_state_condition
        from quorune.rules.casting.public_conditions import self_public_condition_multiplier
        session=self.session(612651040)
        for oid in tuple(session.state.players['A'].zones['hand']):session.engine.move_card(oid,'library',reason='Prepared public cost condition hand',semantic_events=False)
        spell=self.add(session.engine,'Leatherback Baloth',zone='hand');self.add(session.engine,'Shock',zone='hand');body=self.add(session.engine,'Maro');self.prepare(session);condition=fixed_public_state_condition('you control a creature with toughness 2 or greater',source_name=spell.printed_name);self.assertIsNotNone(condition);self.assertEqual(2,session.engine._numeric_stat(body.object_id,'toughness'));before=authoritative_state_hash(session.state)
        self.assertEqual(0, self_public_condition_multiplier(session.engine, 'A', spell, condition))
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.use_legacy_placement(session.state)
        self.assertEqual(1, self_public_condition_multiplier(session.engine, 'A', spell, condition))
    def test_advertised_dynamic_mana_accounts_for_the_spell_leaving_hand(self):
        from quorune.attachments import attach_objects
        for hand_count in (2,3):
            with self.subTest(hand_count=hand_count):
                session=self.session(612651030+hand_count)
                for oid in tuple(session.state.players['A'].zones['hand']):session.engine.move_card(oid,'library',reason='Prepared bounded hand before mana source exists',semantic_events=False)
                spell=self.add(session.engine,'Leatherback Baloth',zone='hand');source=self.add(session.engine,'Viridian Joiner');source.acquired_control_turn_count=-1;armor=self.add(session.engine,'Empyrial Armor')
                for i in range(hand_count-1):self.add(session.engine,'Shock',zone='hand',ref='mana-hand-'+str(i))
                attach_objects(session.state.cards,armor,source,source_timestamp=session.engine._next_zone_timestamp(),players=session.state.players);self.assert_closed(session,source);self.assert_closed(session,armor);self.assert_closed(session,spell);self.prepare(session);self.checkpoint(session)
                self.assertEqual(1+hand_count,session.engine._numeric_stat(source.object_id,'power'));before_offer=authoritative_state_hash(session.state);actions=session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'];offered=next((a for a in actions if a['id']=='cast:'+spell.ref),None);self.assertEqual(before_offer,authoritative_state_hash(session.state))
                if hand_count==2:
                    self.assertIsNone(offered);before=authoritative_state_hash(session.state);self.assertFalse(session.act('pilot:A',{'action_id':'cast:'+spell.ref,'pay':'auto'}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
                else:
                    self.assertIsNotNone(offered);result=session.act('pilot:A',{'action_id':offered['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary);self.assertTrue(session.state.cards[source.object_id].tapped);self.assertEqual(0,sum(session.state.players['A'].mana_pool.values()));self.settle(session);self.assertEqual('battlefield',session.state.cards[spell.object_id].zone);self.replay(session,load=True)

    def test_x_quote_reuses_only_one_prospective_caster_and_spend_context(self):
        from unittest.mock import patch
        from quorune.engine import CommanderEngine
        from quorune.mana import ManaMode, ManaSource
        from quorune.rules.casting import affordable_x, costs
        from quorune.rules.casting.source_placement import casting_affordability_host, quote_cast_affordability

        session = self.session(612651041)
        spell = self.add(session.engine, "Leatherback Baloth", zone="hand")
        self.prepare(session)
        host = casting_affordability_host(session.engine, spell)
        first = ManaSource("plain", "A:plain", "Plain", (ManaMode({"G": 1}),))
        snow = ManaSource("snow", "A:snow", "Snow", (ManaMode({"G": 1}),), snow=True)
        reserve_snow = type("Reserved", (), {"object_id": snow.object_id})()
        discoveries = []

        def discover(read_host, seat, *, spend_context=None):
            prospective = read_host.state.cards[spell.object_id]
            self.assertEqual((prospective.zone, prospective.controller), ("stack", seat))
            self.assertNotIn(spell.object_id, read_host.state.players[spell.owner].zones["hand"])
            discoveries.append((seat, spend_context))
            return [first, snow] if spend_context == "creature_spell" else [first]

        def select_at_x(_host, _seat, option, *_args, **_kwargs):
            selected = (reserve_snow,) if option["requirements"]["GENERIC"] >= 2 else ()
            return {}, selected

        def maximum():
            return affordable_x._maximum_affordable_x_with_mechanics(
                host, "A", spell, None, (), spend_context="creature_spell", limit=3,
                quoted_price=({"requirements": {"GENERIC": 0}}, 1),
            )

        def uncached(cast_host, seat, spend_context):
            return lambda requirements, **kwargs: cast_host._cost_is_affordable(
                seat, requirements, spend_context=spend_context, **kwargs,
            )

        before = authoritative_state_hash(session.state)
        with patch.object(CommanderEngine, "available_mana_sources", discover), patch.object(
            costs, "_apply_payment_mechanics", select_at_x,
        ):
            self.assertEqual(maximum(), 1)
            self.assertEqual(discoveries, [("A", "creature_spell")])
            discoveries.clear()
            with patch("quorune.rules.casting.source_placement.quote_cast_affordability", uncached):
                self.assertEqual(maximum(), 1)
            # The zero-price probe can be paid directly from the mana pool.
            self.assertEqual(discoveries, [("A", "creature_spell")] * 2)

            discoveries.clear()
            spell_quote = quote_cast_affordability(host, "A", "creature_spell")
            other_quote = quote_cast_affordability(host, "B", "noncreature_spell")
            self.assertTrue(spell_quote({}, snow_required=1))
            self.assertFalse(spell_quote({}, snow_required=1, exclude_sources={"snow"}))
            self.assertFalse(other_quote({}, snow_required=1))
            self.assertEqual(discoveries, [("A", "creature_spell"), ("B", "noncreature_spell")])
        self.assertEqual(authoritative_state_hash(session.state), before)

    def test_payment_options_share_only_the_exact_cast_quote_in_one_read_frame(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.characteristic_read_frames import characteristic_read_frame
        from quorune.engine import CommanderEngine
        from quorune.mana import ManaMode, ManaSource
        from quorune.rules.casting.source_placement import casting_affordability_host

        session = self.session(612651042)
        first = self.add(session.engine, "Leatherback Baloth", zone="hand")
        second = self.add(session.engine, "Shock", zone="hand")
        self.prepare(session)
        front = replace(first, active_face='Quote front')
        back = replace(first, active_face='Quote back')
        front_quote = casting_affordability_host(session.engine, front)
        back_quote = casting_affordability_host(session.engine, back)
        second_quote = casting_affordability_host(session.engine, second)
        snow = ManaSource("snow", "A:snow", "Snow", (ManaMode({"G": 1}),), snow=True)
        discoveries = []

        def discover(read_host, payer, *, spend_context=None):
            items = tuple(card for card in (first, second) if read_host.state.cards[card.object_id].zone == "stack")
            self.assertEqual(1, len(items))
            source, = items
            selected = read_host.state.cards[source.object_id]
            self.assertEqual(payer, selected.controller)
            self.assertNotIn(source.object_id, read_host.state.players[source.owner].zones["hand"])
            discoveries.append((source.object_id, selected.active_face, payer, spend_context))
            can_use_snow = (source is first and selected.active_face == front.active_face
                            and payer == "A" and spend_context == "creature_spell")
            return [snow] if can_use_snow else []

        anchor = authoritative_state_hash(session.state)
        with patch.object(CommanderEngine, "available_mana_sources", discover):
            with characteristic_read_frame(session.engine):
                self.assertTrue(front_quote._cost_is_affordable("A", {}, spend_context="creature_spell"))
                self.assertEqual([], discoveries)
                self.assertTrue(front_quote._cost_is_affordable("A", {}, spend_context="creature_spell", snow_required=1))
                self.assertFalse(front_quote._cost_is_affordable(
                    "A", {}, spend_context="creature_spell", snow_required=1, exclude_sources={snow.object_id},
                ))
                # A detached face still has the same physical ID, payer, and spend context.
                self.assertFalse(back_quote._cost_is_affordable(
                    "A", {}, spend_context="creature_spell", snow_required=1,
                ))
                self.assertFalse(back_quote._cost_is_affordable(
                    "A", {}, spend_context="creature_spell", snow_required=1,
                ))
                self.assertTrue(front_quote._cost_is_affordable(
                    "A", {}, spend_context="creature_spell", snow_required=1,
                ))
                self.assertFalse(second_quote._cost_is_affordable(
                    "A", {}, spend_context="creature_spell", snow_required=1,
                ))
                self.assertFalse(front_quote._cost_is_affordable("B", {}, spend_context="creature_spell", snow_required=1))
                self.assertFalse(front_quote._cost_is_affordable("A", {}, spend_context="noncreature_spell", snow_required=1))
            self.assertTrue(front_quote._cost_is_affordable("A", {}, spend_context="creature_spell", snow_required=1))
        self.assertEqual([
            (first.object_id, front.active_face, "A", "creature_spell"),
            (first.object_id, back.active_face, "A", "creature_spell"),
            (second.object_id, second.active_face, "A", "creature_spell"),
            (first.object_id, front.active_face, "B", "creature_spell"),
            (first.object_id, front.active_face, "A", "noncreature_spell"),
            (first.object_id, front.active_face, "A", "creature_spell"),
        ], discoveries)
        self.assertEqual(anchor, authoritative_state_hash(session.state))

    def test_marker_roundtrip_rejects_boolean_and_legacy_absence_keeps_old_payload(self):
        session = self.session(612651001)
        raw = session.state.to_dict()
        self.assertEqual(1, raw[CAST_SOURCE_PLACEMENT_VERSION_FIELD])
        self.assertEqual(1, raw[TARGET_ANNOUNCEMENT_TIMING_VERSION_FIELD])
        self.assertEqual(raw, GameState.from_dict(raw).to_dict())

        placement_only = dict(raw)
        placement_only.pop(TARGET_ANNOUNCEMENT_TIMING_VERSION_FIELD)
        self.assertEqual(placement_only, GameState.from_dict(placement_only).to_dict())
        raw = dict(placement_only)
        raw.pop(CAST_SOURCE_PLACEMENT_VERSION_FIELD)
        old = GameState.from_dict(raw)
        self.assertIsNone(old.cast_source_placement_version)
        self.assertEqual(raw, old.to_dict())
        self.assertEqual(1, cast_source_placement_version(1))
        self.assertIsNone(cast_source_placement_version(None))
        with self.assertRaisesRegex(ValueError, 'requires version 1 and initial stack placement'):
            GameState.from_dict({**raw, TARGET_ANNOUNCEMENT_TIMING_VERSION_FIELD: 1})
        for value in (True,False,0,2,'1'):
            with self.assertRaises(ValueError):GameState.from_dict({**raw,'cast_source_placement_version':value})

    def test_manifest_binds_initial_source_placement_marker_and_legacy_absence(self):
        session=self.session(612651002);state=session.state;manifest={'format':format_state_versions(state)};validate_state_versions(manifest,state)
        for value in (None,0,True,2):
            changed={'format':dict(manifest['format'])}
            if value is None:changed['format'].pop('cast_source_placement_version')
            else:changed['format']['cast_source_placement_version']=value
            with self.assertRaises(ValueError):validate_state_versions(changed,state)
        self.use_legacy_placement(state)
        legacy = {'format': format_state_versions(state)}
        self.assertNotIn(CAST_SOURCE_PLACEMENT_VERSION_FIELD, legacy['format'])
        self.assertNotIn(TARGET_ANNOUNCEMENT_TIMING_VERSION_FIELD, legacy['format'])
        validate_state_versions(legacy, state)

    def test_real_additional_sacrifice_cast_preserves_versioned_timestamp_order_and_replay(self):
        for current in (False,True):
            with self.subTest(current=current):
                session = self.session(612651010 + current)
                if not current:
                    self.use_legacy_placement(session.state)
                spell = self.add(session.engine, "Altar's Reap", zone='hand')
                body = self.add(session.engine, 'Grizzly Bears')
                scenario.prepare_checkpoint(self, session, mana={'C': 1, 'B': 1})
                offered = self.action(session, 'A', spell)
                before=authoritative_state_hash(session.state)
                denied=session.act('pilot:A',{'action_id':offered['id'],'pay':'auto','sacrifice_cards':[]});self.assertFalse(denied.ok);self.assertEqual(before,authoritative_state_hash(session.state))
                accepted=session.act('pilot:A',{'action_id':offered['id'],'pay':'auto','sacrifice_cards':[body.ref]});self.assertTrue(accepted.ok,accepted.summary);self.assertEqual('stack',session.state.cards[spell.object_id].zone);self.assertEqual('graveyard',session.state.cards[body.object_id].zone)
                a=session.state.cards[spell.object_id].zone_timestamp;b=session.state.cards[body.object_id].zone_timestamp;self.assertEqual(current,a<b)
                session=self.replay(session,load=True);self.settle(session);self.replay(session,load=True)
