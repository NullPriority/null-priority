"""Focused Wave 5 tail conformance tests for worker B15-w6 (CR 100-123 slice).

Tests real executable engine / semantic-handler behavior for:
- CR 101.2a: Adding/removing abilities does not fall under the "can't beats can" golden rule.
- CR 101.3: Impossible parts of an instruction are ignored without error.
- CR 109.2a: "card" + zone name describes a card matching that description in that zone.
- CR 109.2b: "spell" describes a matching spell on the stack.
- CR 110.2b: Gaining control of a permanent spell preserves its default controller on entry and multiplayer unwind.
- CR 122.8: Triggered ability putting a departed permanent's counters on another object copies each kind/count from LKI rather than moving counters.
"""

from types import SimpleNamespace
import unittest

from common import load_assets, make_session
from quorune.compiler.counter_movement_templates import (
    departure_counter_transfer_binding,
    fixed_counter_movement_trigger_result,
    source_departure_counter_transfer_binding,
)
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effect_state import ResolutionEffectSource, commit_continuous_effect
from quorune.control_effects import (
    ControlEffectError,
    end_player_stack_control_effects,
    gain_control_of_stack_spell,
    resolving_spell_control,
)
from quorune.counter_removal import (
    CounterRemoval,
    commit_counter_removal_effect,
    plan_counter_removal_effect,
)
from quorune.model import StackItem
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.departure_counter_transfer import (
    DEPARTURE_COUNTER_SNAPSHOT_FIELD,
    DEPARTURE_COUNTER_TRANSFER_OPERATION,
    departure_counter_effect,
    departure_counter_snapshot,
    departure_transfer_kinds,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.counter_removal_handlers import (
    AllCounterRemovalHandler,
    FixedCounterRemovalHandler,
)
from quorune.semantic_runtime.cross_zone_type_additions import (
    CROSS_ZONE_TYPE_ADDITION_HANDLER,
    CrossZoneTypeAdditionHandler,
    CrossZoneTypeAdditionSpec,
)
from quorune.stack_target_change_model import StackSpellControlHistory
from native_database_fixture import native_database_teardown


class RulesB15w6Wave5TailTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _move_creature_to_battlefield(self, session, seat="A"):
        for oid in session.state.players[seat].zones["library"]:
            card = session.state.cards[oid]
            type_line = self.db.lookup(card.printed_name).type_line or ""
            if "Creature" in type_line:
                moved = session.engine.move_card(oid, "battlefield", controller=seat, log=False)
                self.assertEqual("battlefield", moved.zone)
                return moved
        raise AssertionError("No creature card found in library")

    def _move_permanent_to_battlefield(self, session, seat="A"):
        for oid in session.state.players[seat].zones["library"]:
            card = session.state.cards[oid]
            type_line = self.db.lookup(card.printed_name).type_line or ""
            if any(t in type_line for t in ("Artifact", "Creature", "Enchantment")):
                moved = session.engine.move_card(oid, "battlefield", controller=seat, log=False)
                self.assertEqual("battlefield", moved.zone)
                return moved
        raise AssertionError("No nonland permanent card found in library")

    def _removal_context(self, actor="A", source_ref="O1"):
        return SimpleNamespace(
            actor=actor,
            default_reason="CR 101.3 test",
            source=SimpleNamespace(card_ref=source_ref, stack_ref="S1"),
            query=SimpleNamespace(
                require_active_seat=lambda seat: None,
                require_object_ref=lambda ref: None,
            ),
            resolve_object_ref=lambda ref: ref,
            resolve_replacement_selections=lambda *a, **kw: {},
        )

    # ------------------------------------------------------------------
    # CR 101.2a: Adding/removing abilities uses layer 6 timestamps, not can't-beats-can
    # ------------------------------------------------------------------
    def test_b15w6_cr101_2a_remove_then_add_ability_follows_timestamp_order(self):
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=10121)
        creature = self._move_creature_to_battlefield(s, "A")
        ident = ContinuousObjectIdentity(creature.object_id, creature.logical_object_id)

        t1 = s.engine._next_zone_timestamp()
        t2 = s.engine._next_zone_timestamp()

        # Positive: remove_all_abilities at t1 does NOT act as a prohibition blocking add_ability at t2.
        remove_effect = ContinuousEffect(
            effect_id="b15w6-1012a-remove",
            source_id=creature.object_id,
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=t1,
            locked_objects=(ident,),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            operations=(ContinuousOperation("remove_all_abilities"),),
        )
        add_flying = ContinuousEffect(
            effect_id="b15w6-1012a-add",
            source_id=creature.object_id,
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=t2,
            locked_objects=(ident,),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            operations=(ContinuousOperation("add_ability", "Flying"),),
        )
        commit_continuous_effect(s.state, remove_effect)
        commit_continuous_effect(s.state, add_flying)

        eff_after_add = s.engine._effective_card_data(creature)
        keywords = {kw.casefold() for kw in eff_after_add.get("keywords", ())}
        self.assertIn("flying", keywords)

        # Negative: a later remove_all_abilities at t3 removes the earlier granted Flying.
        t3 = s.engine._next_zone_timestamp()
        remove_later = ContinuousEffect(
            effect_id="b15w6-1012a-remove-later",
            source_id=creature.object_id,
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=t3,
            locked_objects=(ident,),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            operations=(ContinuousOperation("remove_all_abilities"),),
        )
        commit_continuous_effect(s.state, remove_later)
        eff_after_later_remove = s.engine._effective_card_data(creature)
        keywords_later = {kw.casefold() for kw in eff_after_later_remove.get("keywords", ())}
        self.assertNotIn("flying", keywords_later)

        # Interaction: adding Trample at t4 still works after both removals and preserves printed card name.
        t4 = s.engine._next_zone_timestamp()
        add_trample = ContinuousEffect(
            effect_id="b15w6-1012a-add-trample",
            source_id=creature.object_id,
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=t4,
            locked_objects=(ident,),
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            operations=(ContinuousOperation("add_ability", "Trample"),),
        )
        commit_continuous_effect(s.state, add_trample)
        eff_final = s.engine._effective_card_data(creature)
        keywords_final = {kw.casefold() for kw in eff_final.get("keywords", ())}
        self.assertIn("trample", keywords_final)
        self.assertNotIn("flying", keywords_final)
        self.assertEqual(creature.printed_name, eff_final["name"])

    # ------------------------------------------------------------------
    # CR 101.3: Impossible part of an instruction is ignored
    # ------------------------------------------------------------------
    def test_b15w6_cr101_3_impossible_counter_removal_ignored_and_validates_shape(self):
        fixed_handler = FixedCounterRemovalHandler()
        all_handler = AllCounterRemovalHandler()
        self.assertIn("101.3", fixed_handler.rule_references)
        self.assertIn("101.3", all_handler.rule_references)

        ctx = self._removal_context()
        # Positive: unavailable target card lowers to an empty IntentPlan (ignored, not an error).
        plan = fixed_handler.lower(
            {"op": "remove_counters", "card": None, "counter": "+1/+1", "amount": 2, "source": "O1"},
            ctx,
        )
        self.assertEqual((), plan.intents)
        self.assertEqual("remove_counters", plan.operation)

        # Negative: malformed counter name / non-positive amount / missing source still fail closed.
        with self.assertRaises(SemanticNodeError):
            fixed_handler.lower(
                {"op": "remove_counters", "card": None, "counter": "   ", "amount": 2, "source": "O1"},
                ctx,
            )
        with self.assertRaises(SemanticNodeError):
            fixed_handler.lower(
                {"op": "remove_counters", "card": None, "counter": "+1/+1", "amount": 0, "source": "O1"},
                ctx,
            )
        with self.assertRaises(SemanticNodeError):
            fixed_handler.lower(
                {"op": "remove_counters", "card": None, "counter": "+1/+1", "amount": 1, "source": ""},
                ctx,
            )

        # Interaction: live engine removes only available counters when fewer than requested exist,
        # and removing from a counterless permanent is a clean no-op without negative counts.
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=10131)
        creature = self._move_creature_to_battlefield(s, "A")
        self.assertEqual({}, creature.counters)
        plan_zero = plan_counter_removal_effect(
            s.engine,
            CounterRemoval(
                object_id=creature.object_id,
                counter_name="+1/+1",
                amount=3,
                expected_zone="battlefield",
                expected_logical_object_id=creature.logical_object_id,
            ),
        )
        res_zero = commit_counter_removal_effect(s.engine, plan_zero)
        self.assertEqual(0, res_zero.removed)
        self.assertEqual({}, creature.counters)

        creature.counters["+1/+1"] = 1
        plan_partial = plan_counter_removal_effect(
            s.engine,
            CounterRemoval(
                object_id=creature.object_id,
                counter_name="+1/+1",
                amount=5,
                expected_zone="battlefield",
                expected_logical_object_id=creature.logical_object_id,
            ),
        )
        res_partial = commit_counter_removal_effect(s.engine, plan_partial)
        self.assertEqual(1, res_partial.removed)
        self.assertEqual(0, creature.counters.get("+1/+1", 0))

    # ------------------------------------------------------------------
    # CR 109.2a: "card" + zone name means matching card in that zone
    # ------------------------------------------------------------------
    def test_b15w6_cr109_2a_card_in_zone_predicates_exclude_tokens_and_respect_owner(self):
        handler = CrossZoneTypeAdditionHandler()
        self.assertIn("109.2a", handler.rule_references)

        spec = CrossZoneTypeAdditionSpec(added_type="artifact", receiver="creatures", includes_owned_cards=True)
        recipients = spec.recipients("A")
        # Positive: owned-card query targets non-battlefield card zones with token=False and owner="A".
        self.assertEqual(3, len(recipients))
        card_query = recipients[2]
        self.assertIsInstance(card_query, ObjectQuerySpec)
        self.assertFalse(card_query.token)
        self.assertEqual("A", card_query.owner)
        self.assertEqual(("command", "exile", "graveyard", "hand", "library", "stack"), card_query.zones)
        self.assertNotIn("battlefield", card_query.zones)

        # Negative: includes_owned_cards=False omits the card-zone query altogether.
        no_cards_spec = CrossZoneTypeAdditionSpec(
            added_type="artifact", receiver="creatures", includes_owned_cards=False
        )
        self.assertEqual(2, len(no_cards_spec.recipients("A")))
        for q in no_cards_spec.recipients("A"):
            self.assertNotIn("graveyard", q.zones)
            self.assertNotIn("hand", q.zones)

        # Interaction: handler lowers into continuous Layer.TYPE effects matching the exact predicates.
        ctx = SimpleNamespace(source_object_id="O1", component_id="C1", source_timestamp=7, source_controller="A")
        descriptor = {
            "handler_id": CROSS_ZONE_TYPE_ADDITION_HANDLER,
            "schema_version": 1,
            "event": "characteristics.evaluate",
            "requires_complete_card_program": True,
            "addition": spec.to_dict(),
        }
        effects = handler.lower(descriptor, ctx)
        self.assertEqual(3, len(effects))
        self.assertEqual(Layer.TYPE, effects[2].layer)
        self.assertEqual(card_query, effects[2].applies)

    # ------------------------------------------------------------------
    # CR 109.2b: "spell" means a matching spell on the stack
    # ------------------------------------------------------------------
    def test_b15w6_cr109_2b_spell_predicate_scopes_strictly_to_stack_and_controller(self):
        handler = CrossZoneTypeAdditionHandler()
        self.assertIn("109.2b", handler.rule_references)

        # Positive: spell recipient query targets strictly the stack zone and the controller.
        spec = CrossZoneTypeAdditionSpec(
            added_type="enchantment", receiver="nonland_permanents", includes_owned_cards=False
        )
        battlefield_q, stack_q = spec.recipients("B")
        self.assertEqual(("battlefield",), battlefield_q.zones)
        self.assertEqual(("stack",), stack_q.zones)
        self.assertEqual("B", stack_q.controller)
        self.assertNotIn("land", stack_q.types_any)

        # Negative: stack spell predicate excludes lands, instants, and sorceries via permanent spell types.
        self.assertNotIn("instant", stack_q.types_any)
        self.assertNotIn("sorcery", stack_q.types_any)
        self.assertEqual(
            ("artifact", "battle", "creature", "enchantment", "planeswalker"),
            tuple(sorted(stack_q.types_any)),
        )

        # Interaction: invalid receiver/added_type fails closed on spec construction.
        with self.assertRaises(ValueError):
            CrossZoneTypeAdditionSpec(added_type="instant", receiver="creatures", includes_owned_cards=False)
        with self.assertRaises(ValueError):
            CrossZoneTypeAdditionSpec(added_type="artifact", receiver="spells", includes_owned_cards=False)

    # ------------------------------------------------------------------
    # CR 110.2b: Gained control of permanent spell keeps default controller & unwinds
    # ------------------------------------------------------------------
    def test_b15w6_cr110_2b_stack_spell_control_preserves_default_controller_and_unwinds(self):
        # Positive: StackSpellControlHistory tracks default_controller separately from acquired controllers.
        h0 = StackSpellControlHistory("A")
        self.assertEqual("A", h0.controller)
        h1 = h0.acquire("B")
        self.assertEqual("B", h1.controller)
        self.assertEqual("A", h1.default_controller)
        h2 = h1.acquire("C")
        self.assertEqual("C", h2.controller)
        self.assertEqual("A", h2.default_controller)
        self.assertEqual(("B", "C"), h2.acquired_controllers)

        # Interaction: multiplayer departure unwinds in reverse acquisition order (C -> B -> A).
        self.assertEqual("B", h2.without({"C"}).controller)
        self.assertEqual("A", h2.without({"B", "C"}).controller)
        self.assertEqual("C", h2.without({"B"}).controller)

        # Negative: malformed / duplicate histories fail closed.
        with self.assertRaises(ValueError):
            StackSpellControlHistory("A", ("B", "B"))
        with self.assertRaises(ValueError):
            StackSpellControlHistory("", ())
        with self.assertRaises(ValueError):
            StackSpellControlHistory.from_dict({"schema_version": 2, "default_controller": "A", "acquired_controllers": []})

        # Full engine integration: A puts permanent card on stack, B then C gain control of the spell.
        s = make_session(self.db, self.mishra, self.zimone, players=4, seed=11021)
        perm = self._move_permanent_to_battlefield(s, "A")
        s.state.players["A"].zones["battlefield"].remove(perm.object_id)
        perm.zone = "stack"
        perm.controller = "A"
        spell_ref = s.engine._next_ref("S")
        spell = StackItem(
            stack_id=spell_ref,
            ref=spell_ref,
            kind="spell",
            controller="A",
            card_object_id=perm.object_id,
            label=perm.printed_name,
        )
        s.state.stack.append(spell)

        gain_control_of_stack_spell(
            s.engine, stack_ref=spell.ref, actor="B",
            source=ResolutionEffectSource(stack_ref="S-steal-B"), reason="CR 110.2b B steal",
        )
        self.assertEqual("B", spell.controller)
        self.assertEqual("B", s.state.cards[perm.object_id].controller)

        # Negative: spell cannot steal itself.
        with self.assertRaises(ControlEffectError):
            gain_control_of_stack_spell(
                s.engine, stack_ref=spell.ref, actor="C",
                source=ResolutionEffectSource(stack_ref=spell.ref), reason="invalid self steal",
            )

        gain_control_of_stack_spell(
            s.engine, stack_ref=spell.ref, actor="C",
            source=ResolutionEffectSource(stack_ref="S-steal-C"), reason="CR 110.2b C steal",
        )
        self.assertEqual("C", spell.controller)

        # Departing C unwinds stack spell control back to B (not default controller A).
        end_player_stack_control_effects(s.engine, ("C",))
        self.assertEqual("B", spell.controller)

        # Resolving B's stolen spell into a battlefield permanent automatically invokes commit_spell_control,
        # recording both default_controller A (origin) and acquired controller B.
        with resolving_spell_control(s.state, spell):
            s.state.stack.remove(spell)
            entered = s.engine.move_card(perm.object_id, "battlefield", controller=spell.controller, log=False)
        self.assertEqual("B", entered.controller)
        origin_effects = [
            e for e in s.state.continuous_effects
            if e.effect_id.startswith("control-origin:") and e.source_id == entered.object_id
        ]
        self.assertEqual(1, len(origin_effects))
        self.assertEqual("A", origin_effects[0].operations[0].value)

    # ------------------------------------------------------------------
    # CR 122.8: Departure trigger copies counters from LKI snapshot rather than moving them
    # ------------------------------------------------------------------
    def test_b15w6_cr122_8_departure_trigger_copies_counters_from_lki_not_move(self):
        # Positive: unqualified and kind-qualified departure transfer lines compile to place_departure_counters.
        unqualified = (
            "Whenever a permanent you control leaves the battlefield, if it had counters on it, "
            "put those counters on target permanent you control."
        )
        b_all = departure_counter_transfer_binding(unqualified)
        self.assertIsNotNone(b_all)
        self.assertEqual((), departure_transfer_kinds(unqualified))

        qualified = (
            "Whenever a permanent you control leaves the battlefield, if it had counters on it, "
            "put its +1/+1 and flying counters on target permanent you control."
        )
        b_kinds = departure_counter_transfer_binding(qualified)
        self.assertIsNotNone(b_kinds)
        self.assertEqual(("+1/+1", "flying"), departure_transfer_kinds(qualified))

        def _as_trigger_binding(spec):
            return SimpleNamespace(
                event=SimpleNamespace(value=spec.event),
                active_zone="battlefield",
                variant=spec.variant,
                body=spec.body,
                event_condition=spec.condition,
            )

        _tpl, effects_all, _schema, _mechs = fixed_counter_movement_trigger_result(
            _as_trigger_binding(b_all), b_all.body
        )
        self.assertEqual(1, len(effects_all))
        self.assertEqual(DEPARTURE_COUNTER_TRANSFER_OPERATION, effects_all[0]["op"])
        self.assertEqual(f"$context.{DEPARTURE_COUNTER_SNAPSHOT_FIELD}", effects_all[0]["counters"])
        self.assertNotIn("counter_kinds", effects_all[0])

        _tpl2, effects_kinds, _schema2, _mechs2 = fixed_counter_movement_trigger_result(
            _as_trigger_binding(b_kinds), b_kinds.body
        )
        self.assertEqual(["+1/+1", "flying"], effects_kinds[0]["counter_kinds"])

        # Snapshot preserves exact positive counts of each kind.
        snap = departure_counter_snapshot({"+1/+1": 3, "flying": 1, "shield": 2})
        self.assertEqual(3, snap["+1/+1"])
        self.assertEqual(1, snap["flying"])
        self.assertEqual(2, snap["shield"])

        # Negative: zero/negative counts, duplicate kinds, or unknown kinds fail closed.
        with self.assertRaises(ValueError):
            departure_counter_snapshot({"+1/+1": 0})
        with self.assertRaises(ValueError):
            departure_counter_effect(["flying", "flying"])
        self.assertIsNone(departure_transfer_kinds(qualified.replace("flying", "imaginary_counter")))

        # Interaction: source-self departure trigger binds only matching source references.
        self_line = "When Arcbound Worker leaves the battlefield, put its counters on target creature you control."
        b_self = source_departure_counter_transfer_binding(self_line, card_name="Arcbound Worker")
        self.assertIsNotNone(b_self)
        self.assertIsNone(source_departure_counter_transfer_binding(self_line, card_name="Other Creature"))
        _tpl3, effects_self, _schema3, _mechs3 = fixed_counter_movement_trigger_result(
            _as_trigger_binding(b_self), b_self.body
        )
        self.assertEqual(DEPARTURE_COUNTER_TRANSFER_OPERATION, effects_self[0]["op"])
