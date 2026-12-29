"""CR601.2a source placement and additive historical checkpoint provenance."""
import scenario_protocol_fixture as scenario
import unittest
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

    def test_convoke_x_search_reuses_discovery_without_reusing_payment_results(self):
        from unittest.mock import patch
        from quorune import cost_payments
        from quorune.engine import CommanderEngine
        from quorune.mana import ManaMode, ManaSource
        from quorune.rules.casting.affordable_x import _maximum_affordable_x_with_mechanics
        from quorune.rules.casting.source_placement import casting_affordability_host

        game = self.session(612651043)
        spell = self.add(game.engine, "Leatherback Baloth", zone="hand")
        dual = self.add(game.engine, "Viridian Joiner")
        reserved = self.add(game.engine, "Grizzly Bears", ref="reserved")
        helper = self.add(game.engine, "Grizzly Bears", ref="helper")
        self.prepare(game)
        host = casting_affordability_host(game.engine, spell)
        mode = ManaMode({"G": 1})
        sources = [
            ManaSource(dual.object_id, dual.ref, dual.printed_name, (mode,), snow=True),
            ManaSource(reserved.object_id, reserved.ref, reserved.printed_name, (mode,)),
            ManaSource("plain", "A:plain", "Plain", (mode,)),
        ]
        discoveries, probes = [], []
        original = cost_payments._cost_is_affordable

        def discover(view, seat, *, spend_context=None):
            self.assertEqual("stack", view.state.cards[spell.object_id].zone)
            self.assertNotIn(spell.object_id, view.state.players["A"].zones["hand"])
            discoveries.append((seat, spend_context))
            return sources

        def record(view, seat, requirements, **kwargs):
            paid = original(view, seat, requirements, **kwargs)
            probes.append((dict(requirements), frozenset(kwargs.get("exclude_sources") or ()),
                           kwargs.get("snow_required", 0), paid))
            return paid

        def uncached(cast_host, seat, context):
            return lambda requirements, **kwargs: cast_host._cost_is_affordable(
                seat, requirements, spend_context=context, **kwargs)

        def maximum(*, reserve=(), snow=0):
            # The first hybrid alternative is unpayable at every X. The
            # second must be evaluated at exactly that X with the same snow.
            def prices(engine, seat, card, *, x_value, hint):
                return tuple({"requirements": {color: 1, "GENERIC": x_value},
                              **({"snow": snow} if snow else {})} for color in ("U", "G")), True

            with patch.object(CommanderEngine, "_compiled_printed_cost_options", prices):
                return _maximum_affordable_x_with_mechanics(
                    host, "A", spell, None, ({"kind": "convoke"},), spend_context="creature_spell",
                    limit=4, reserved_cards=reserve)

        before = authoritative_state_hash(game.state)
        with patch.object(CommanderEngine, "available_mana_sources", discover), patch.object(
            cost_payments, "_cost_is_affordable", record,
        ):
            for reserve, snow, expected in (((), 0, 3), ((reserved,), 0, 2), ((reserved,), 1, 1)):
                with self.subTest(reserved=bool(reserve), snow=snow):
                    discoveries.clear()
                    probes.clear()
                    self.assertEqual(expected, maximum(reserve=reserve, snow=snow))
                    self.assertEqual([("A", "creature_spell")], discoveries)
                    self.assertTrue(any(helper.object_id in excluded for _, excluded, _, _ in probes))
                    if reserve:
                        self.assertTrue(all(reserved.object_id in excluded for _, excluded, _, _ in probes))
                    self.assertEqual({snow}, {amount for _, _, amount, _ in probes})
                    observed = probes.copy()
                    discoveries.clear()
                    probes.clear()
                    with patch("quorune.rules.casting.source_placement.quote_cast_affordability", uncached):
                        self.assertEqual(expected, maximum(reserve=reserve, snow=snow))
                    self.assertGreater(len(discoveries), 1)
                    self.assertEqual(observed, probes)
            # A separate quote on the same host must see the new supply.
            sources.pop()
            discoveries.clear()
            self.assertEqual(1, maximum(reserve=(reserved,)))
            self.assertEqual([("A", "creature_spell")], discoveries)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_convoke_x_search_preserves_custom_affordability_callbacks(self):
        from unittest.mock import patch
        from quorune.rules.casting.affordable_x import _maximum_affordable_x_with_mechanics

        game = self.session(612651044)
        spell = self.add(game.engine, "Leatherback Baloth", zone="hand")
        helper = self.add(game.engine, "Grizzly Bears")
        self.prepare(game)
        probes = []

        def can_pay(seat, requirements, *, spend_context, exclude_sources, snow_required=0):
            self.assertEqual(("A", "creature_spell", 0), (seat, spend_context, snow_required))
            probes.append(frozenset(exclude_sources))
            return sum(requirements.values()) == 0

        before = authoritative_state_hash(game.state)
        with patch.object(game.engine, "_cost_is_affordable", can_pay):
            maximum = _maximum_affordable_x_with_mechanics(
                game.engine, "A", spell, None, ({"kind": "convoke"},), spend_context="creature_spell",
                limit=2, quoted_price=({"requirements": {"GENERIC": 0}}, 1))
        self.assertEqual(1, maximum)
        self.assertIn(frozenset(), probes)
        self.assertIn(frozenset((helper.object_id,)), probes)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_convoke_capacity_counts_best_tap_once_and_declines_nonordinary_sources(self):
        from dataclasses import replace
        from quorune.convoke import ConvokeCandidate
        from quorune.mana import MANA_COLORS, ManaMode, ManaSource
        from quorune.rules.casting.affordable_x import _plain_convoke_capacity

        green = ManaMode({"G": 1})
        dual = ManaSource("body", "B", "Mana creature", (green, ManaMode({"C": 2})))
        land = ManaSource("land", "L", "Land", (green, ManaMode({"W": 1})))
        bodies = (ConvokeCandidate("B", "body", "body@1", ("G",)),
                  ConvokeCandidate("C", "other", "other@2", ()))
        pool = {key: int(key == "G") for key in MANA_COLORS}
        # The pool, a two-mana creature, another body and a land supply 1+2+1+1.
        self.assertEqual(5, _plain_convoke_capacity((dual, land), pool, bodies))
        self.assertEqual(3, _plain_convoke_capacity((), pool, bodies))
        self.assertIsNone(_plain_convoke_capacity((dual, dual), pool, bodies))
        self.assertIsNone(_plain_convoke_capacity((dual,), pool, bodies * 2))
        self.assertIsNone(_plain_convoke_capacity((dual,), {**pool, "G": True}, bodies))
        for source in (replace(dual, snow=True), replace(dual, treasure=True), replace(dual, modes=())):
            self.assertIsNone(_plain_convoke_capacity((source,), pool, bodies))
        for extra in (
            {"conditional": True}, {"tap_source": False}, {"requires_choice": True},
            {"restriction": "creature_spell_only"}, {"double_unspent": True}, {"devotion_color": "G"},
            {"land_mana_replacement_providers": ("provider",)}, {"tap_mana_multipliers": (("provider", 2),)},
            {"side_effects": ({"op": "pay_life", "amount": 1},)}, {"bundle": {"C": -1}},
        ):
            with self.subTest(extra=extra):
                source = replace(dual, modes=(green, replace(green, **extra)))
                self.assertIsNone(_plain_convoke_capacity((source,), pool, bodies))

    def test_convoke_x_twelve_bodies_with_eleven_five_color_sources_stop_after_nine(self):
        from unittest.mock import patch
        from quorune.characteristic_read_frames import characteristic_read_frame
        from quorune.engine import CommanderEngine
        from quorune.mana import ManaMode, ManaSource
        from quorune.rules.casting import affordable_x, costs
        from quorune.rules.casting.source_placement import casting_affordability_host

        game = self.session(612651045)
        spell = self.add(game.engine, "Shock", zone="hand")
        bodies = [self.add(game.engine, "Grizzly Bears", ref=f"body-{i}") for i in range(12)]
        self.prepare(game)
        host = casting_affordability_host(game.engine, spell)
        modes = tuple(ManaMode({color: 1}) for color in "WUBRG")
        sources = [ManaSource(c.object_id, c.ref, c.printed_name, modes) for c in bodies[:-1]]
        payments = costs._apply_payment_mechanics
        prices = []

        def observe(view, seat, option, *args, **kwargs):
            prices.append(sum(option["requirements"].values()))
            # Guard against entering the expensive impossible search even on regression.
            self.assertLessEqual(prices[-1], 12)
            result = payments(view, seat, option, *args, **kwargs)
            if prices[-1] == 12:
                self.assertEqual([bodies[-1].ref], option["recommended_payment_refs"]["convoke_cards"])
            return result

        before = authoritative_state_hash(game.state)
        with characteristic_read_frame(game.engine), patch.object(
            CommanderEngine, "available_mana_sources", return_value=sources,
        ) as discover, patch.object(costs, "_apply_payment_mechanics", observe):
            maximum = affordable_x._maximum_affordable_x_with_mechanics(
                host, "A", spell, None, ({"kind": "convoke"},), spend_context="noncreature_spell",
                limit=10, quoted_price=({"requirements": {"G": 1, "W": 2, "GENERIC": 0}}, 1))
        self.assertEqual(9, maximum)
        self.assertEqual(list(range(3, 13)), prices)
        discover.assert_called_once()
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_convoke_x_capacity_matches_full_search_across_adjusted_price_alternatives(self):
        from unittest.mock import patch
        from quorune.engine import CommanderEngine
        from quorune.mana import ManaMode, ManaSource
        from quorune.rules.casting import affordable_x, costs
        from quorune.rules.casting.source_placement import casting_affordability_host

        game = self.session(612651046)
        spell = self.add(game.engine, "Shock", zone="hand")
        bodies = [self.add(game.engine, "Grizzly Bears", ref=f"helper-{i}") for i in range(6)]
        self.prepare(game, mana={"G": 1})
        host = casting_affordability_host(game.engine, spell)
        dual = ManaSource(bodies[0].object_id, bodies[0].ref, "Dual", (ManaMode({"G": 2}),))
        land = ManaSource("land", "land", "Land", (ManaMode({"C": 2}),))

        def prices(engine, seat, card, *, x_value, hint):
            # A larger hybrid choice can fail the bound while the other still succeeds.
            return ({"requirements": {"GENERIC": x_value + 2}},
                    {"requirements": {"G": 1, "GENERIC": x_value}}), True

        def maximum():
            return affordable_x._maximum_affordable_x_with_mechanics(
                host, "A", spell, None, ({"kind": "convoke"},), spend_context="noncreature_spell", limit=11)

        before = authoritative_state_hash(game.state)
        with patch.object(CommanderEngine, "_compiled_printed_cost_options", prices), patch(
            "quorune.rules.casting.static_modifiers.fixed_generic_reduction", return_value=1,
        ):
            for sources, available in (([], 7), ([dual], 8), ([dual, land], 10)):
                with self.subTest(available=available), patch.object(
                    CommanderEngine, "available_mana_sources", return_value=sources,
                ) as discover:
                    with patch.object(costs, "find_convoke_plan", wraps=costs.find_convoke_plan) as fast:
                        self.assertEqual(available, maximum())
                    discover.assert_called_once()
                    self.assertEqual(available, max(sum(c.args[0].values()) for c in fast.call_args_list))
                    with patch.object(affordable_x, "_plain_convoke_capacity", return_value=None), patch.object(
                        costs, "find_convoke_plan", wraps=costs.find_convoke_plan,
                    ) as full:
                        self.assertEqual(available, maximum())
                    self.assertGreater(max(sum(c.args[0].values()) for c in full.call_args_list), available)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_convoke_x_pool_only_quote_does_not_discover_unused_sources(self):
        from unittest.mock import patch
        from quorune.engine import CommanderEngine
        from quorune.rules.casting import affordable_x, costs
        from quorune.rules.casting.source_placement import casting_affordability_host

        game = self.session(612651048)
        spell = self.add(game.engine, "Shock", zone="hand")
        for index in range(6):
            self.add(game.engine, "Grizzly Bears", ref=f"helper-{index}")
        self.prepare(game, mana={"G": 9})
        host = casting_affordability_host(game.engine, spell)

        def maximum(color, limit, *, minimum=6):
            return affordable_x._maximum_affordable_x_with_mechanics(
                host, "A", spell, None, ({"kind": "convoke"},), spend_context="noncreature_spell",
                minimum=minimum, limit=limit, quoted_price=({"requirements": {color: 1, "GENERIC": 0}}, 1))

        before = authoritative_state_hash(game.state)
        with patch.object(CommanderEngine, "available_mana_sources", side_effect=AssertionError("unused discovery")):
            self.assertEqual(8, maximum("G", 8))
        # Equal total mana cannot satisfy a missing blue symbol.
        with patch.object(CommanderEngine, "available_mana_sources", return_value=[]) as discover:
            self.assertEqual(-1, maximum("U", 8, minimum=8))
            discover.assert_called_once()
        # Once the price exceeds the pool, the bound must still prune the
        # first impossible price beyond nine mana plus the six creatures.
        with patch.object(CommanderEngine, "available_mana_sources", return_value=[]) as discover, patch.object(
            costs, "find_convoke_plan", wraps=costs.find_convoke_plan,
        ) as search:
            self.assertEqual(14, maximum("G", 15))
            self.assertEqual(15, max(sum(call.args[0].values()) for call in search.call_args_list))
            discover.assert_called_once()
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_convoke_x_bound_defers_special_payments_and_mana_permissions(self):
        from unittest.mock import patch
        from quorune import cost_payments
        from quorune.rules.casting import affordable_x, costs
        from quorune.rules.casting.source_placement import casting_affordability_host

        game = self.session(612651047)
        spell = self.add(game.engine, "Shock", zone="hand")
        bodies = tuple(self.add(game.engine, "Grizzly Bears", ref=f"body-{i}") for i in range(6))
        self.prepare(game)
        host = casting_affordability_host(game.engine, spell)
        before = authoritative_state_hash(game.state)
        for owner in ("current_mana_spending_policy", "mana_provenance_lots"):
            with self.subTest(owner=owner), patch.object(cost_payments, owner, return_value=object()):
                self.assertIsNone(affordable_x._convoke_capacity(host, "A", "noncreature_spell"))
        # Check that these prices reach their normal payment selector unchanged.
        with patch.object(affordable_x, "_convoke_capacity", side_effect=AssertionError("unsafe bound")):
            for extra, mechanics, charges in (
                ({}, ({"kind": "improvise"},), {}),
                ({"snow": 1}, (), {}),
                ({}, (), {"reserved_cards": bodies[:1]}),
                ({}, (), {"reserved_credit_sources": {bodies[0].object_id}}),
                ({}, (), {"generic_credit": 1}),
            ):
                with self.subTest(extra=extra, mechanics=mechanics, charges=charges), patch.object(
                    costs, "_apply_payment_mechanics", return_value=None,
                ) as selector:
                    maximum = affordable_x._maximum_affordable_x_with_mechanics(
                        host, "A", spell, None, ({"kind": "convoke"}, *mechanics), spend_context="noncreature_spell",
                        quoted_price=({"requirements": {"GENERIC": 9}, **extra}, 1), limit=0, **charges)
                    self.assertEqual(-1, maximum)
                    selector.assert_called_once()
        self.assertEqual(before, authoritative_state_hash(game.state))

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
