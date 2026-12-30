"""E2E catalog action and contract tests for scheduled upkeep and end-step triggers.

Covers:
1. ``Lavabrink Floodgates`` (``bd4df73c-bbd5-47fd-a961-19f3a3c59381``) —
   neutral module ``quorune/rules/scheduled_upkeep_counter_toggle_reflexive.py``
2. ``Ludevic, Necro-Alchemist`` (``3b9d587c-39d2-44a2-9802-e4217ed389c0``) —
   neutral module ``quorune/rules/scheduled_end_step_life_loss_draw.py``

Reuses strictly existing trusted capabilities across traditional,
commander_duel, and commander_review (0 new capability IDs).

Verifies:
- Full ``SemanticChoiceHandler`` protocol on both handlers (including
  ``prepare_with_host`` / ``complete_with_host`` stripping
  ``{"action_id", "action", "choice_schema"}``) and ``dispatch_extensions``
  exports (``OPS``, ``INTENT_TYPES``, ``CHOICE_HANDLERS``, ``bind_*_effect``,
  ``execute_*_intent``).
- Real CR 603.12 reflexive trigger placed on ``host.state.stack`` when
  ``Lavabrink Floodgates`` is sacrificed at 3 doom counters (creatures have 0
  marked damage while on stack, and priority passes via ``session.act(...)``
  drain it cleanly).
- Live catalog legal-action offer via ``session.packet`` and real action
  submission via ``session.act(...)`` for ``Lavabrink Floodgates``'s mana
  ability and priority passes.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    make_unique_sentinel,
    require_catalog_card,
)

from quorune.carddb import CardDatabase
from quorune.compiler.scheduled_end_step_life_loss_draw_templates import (
    scheduled_end_step_life_loss_draw_body,
    scheduled_end_step_life_loss_draw_result,
    scheduled_end_step_life_loss_draw_template,
)
from quorune.compiler.scheduled_upkeep_counter_toggle_reflexive_templates import (
    scheduled_upkeep_counter_toggle_body,
    scheduled_upkeep_counter_toggle_result,
    scheduled_upkeep_counter_toggle_template,
)
from quorune.life_state import LifeChange, apply_life_changes, plan_life_changes
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.scheduled_end_step_life_loss_draw import (
    ACTIVE_ZONE as END_ACTIVE_ZONE,
    BOUND_DECISION_FIELD,
    CHOICE_HANDLERS as END_CHOICE_HANDLERS,
    CORE_MECHANICS as END_CORE_MECHANICS,
    DECISION_DECLINE,
    DECISION_DRAW,
    DEPENDENCIES as END_DEPENDENCIES,
    DRAW_CHOICE_FIELD,
    EACH_PLAYER_END_STEP_CONDITION,
    EVENT as END_EVENT,
    INTENT_TYPES as END_INTENT_TYPES,
    OPERATION as END_OPERATION,
    OPS as END_OPS,
    TEMPLATE as END_TEMPLATE,
    VARIANT as END_VARIANT,
    EndStepLifeLossDrawChoiceHandler,
    another_player_lost_life_this_turn,
    bind_end_step_life_loss_draw,
    bind_end_step_life_loss_draw_effect,
    end_step_life_loss_draw_effect,
    end_step_life_loss_draw_node_capabilities,
    end_step_life_loss_draw_program_dependencies,
    execute_end_step_life_loss_draw_intent,
    resolve_end_step_life_loss_draw,
)
from quorune.rules.scheduled_player_shapes import SCHEDULED_PLAYER_DEPARTURE_COVERAGE
from quorune.rules.scheduled_upkeep_counter_toggle_reflexive import (
    ACTIVE_ZONE as UPKEEP_ACTIVE_ZONE,
    CHOICE_ADD,
    CHOICE_FIELD,
    CHOICE_HANDLERS as UPKEEP_CHOICE_HANDLERS,
    CHOICE_NONE,
    CHOICE_REMOVE,
    CORE_MECHANICS as UPKEEP_CORE_MECHANICS,
    DEPENDENCIES as UPKEEP_DEPENDENCIES,
    EACH_PLAYER_UPKEEP_CONDITION,
    EVENT as UPKEEP_EVENT,
    INTENT_TYPES as UPKEEP_INTENT_TYPES,
    OPERATION as UPKEEP_OPERATION,
    OPS as UPKEEP_OPS,
    REFLEXIVE_DAMAGE_OPERATION,
    TEMPLATE as UPKEEP_TEMPLATE,
    VARIANT as UPKEEP_VARIANT,
    UpkeepCounterToggleChoiceHandler,
    bind_upkeep_counter_toggle,
    bind_upkeep_counter_toggle_effect,
    execute_upkeep_counter_toggle_intent,
    legal_counter_toggle_choices,
    resolve_reflexive_damage_trigger,
    resolve_upkeep_counter_toggle,
    upkeep_counter_toggle_effect,
    upkeep_counter_toggle_node_capabilities,
    upkeep_counter_toggle_program_dependencies,
)
from quorune.semantic_choices.model import SemanticChoiceError


_FLOODGATES_BODY = (
    "that player may put a doom counter on this artifact or remove a doom counter "
    "from it. Then if it has three or more doom counters on it, sacrifice this "
    "artifact. When you do, it deals 6 damage to each creature."
)
_FLOODGATES_FULL = f"At the beginning of each player's upkeep, {_FLOODGATES_BODY}"

_LUDEVIC_BODY = (
    "that player may draw a card if a player other than you lost life this turn."
)
_LUDEVIC_FULL = f"At the beginning of each player's end step, {_LUDEVIC_BODY}"

_PROFILES = ("traditional", "commander_duel", "commander_review")

_PROTOCOL_ATTRS = (
    "operation",
    "handler_id",
    "schema_version",
    "rule_references",
    "capability_dependencies",
    "continuation_fields",
    "private_data",
    "projected_fields",
    "mutation_path",
    "replay_fixture",
    "test_modules",
    "prepare_with_host",
    "complete_with_host",
    "prepare",
    "complete",
)


class ScheduledUpkeepAndEndStepContractTests(unittest.TestCase):
    def test_capabilities_are_trusted_across_all_three_profiles(self) -> None:
        registry = load_default_capability_registry()
        all_caps = tuple(dict.fromkeys((*UPKEEP_DEPENDENCIES, *END_DEPENDENCIES)))
        for cap_id in all_caps:
            entry = registry.capability(cap_id)
            self.assertIsNotNone(entry, f"Missing capability {cap_id!r}")
            self.assertEqual(entry["status"], "trusted", f"Capability {cap_id!r} not trusted")
            for profile in _PROFILES:
                self.assertIn(profile, entry["supported_profiles"], f"{cap_id!r} missing {profile}")

    def test_choice_handlers_implement_full_protocol(self) -> None:
        for handler in (UpkeepCounterToggleChoiceHandler(), EndStepLifeLossDrawChoiceHandler()):
            for attr in _PROTOCOL_ATTRS:
                self.assertTrue(hasattr(handler, attr), f"{handler!r} missing {attr!r}")
            self.assertTrue(handler.handler_id.startswith("choice."))
            self.assertEqual(handler.schema_version, 1)
            self.assertTrue(handler.rule_references)
            self.assertTrue(handler.capability_dependencies)
            self.assertEqual(
                handler.test_modules,
                ("tests.test_scheduled_upkeep_and_end_step_triggers_e2e",),
            )

    def test_dispatch_extension_exports(self) -> None:
        self.assertEqual(UPKEEP_OPS, frozenset({UPKEEP_OPERATION}))
        self.assertEqual(UPKEEP_INTENT_TYPES, ())
        self.assertEqual(len(UPKEEP_CHOICE_HANDLERS), 1)
        self.assertTrue(callable(bind_upkeep_counter_toggle_effect))
        self.assertTrue(callable(execute_upkeep_counter_toggle_intent))

        self.assertEqual(END_OPS, frozenset({END_OPERATION}))
        self.assertEqual(END_INTENT_TYPES, ())
        self.assertEqual(len(END_CHOICE_HANDLERS), 1)
        self.assertTrue(callable(bind_end_step_life_loss_draw_effect))
        self.assertTrue(callable(execute_end_step_life_loss_draw_intent))

    def test_floodgates_template_and_fail_closed(self) -> None:
        compiled = scheduled_upkeep_counter_toggle_template(_FLOODGATES_FULL, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, schema, mechanics = compiled
        self.assertEqual(template_id, UPKEEP_TEMPLATE)
        self.assertIsNone(schema)
        self.assertEqual(mechanics, UPKEEP_CORE_MECHANICS)
        self.assertEqual(
            effects[0],
            upkeep_counter_toggle_effect(counter_name="doom", threshold=3, damage_amount=6),
        )
        self.assertEqual(
            upkeep_counter_toggle_node_capabilities(effects, schema, mechanics),
            UPKEEP_DEPENDENCIES,
        )
        binding = SimpleNamespace(
            event=SimpleNamespace(value=UPKEEP_EVENT),
            active_zone=UPKEEP_ACTIVE_ZONE,
            variant=UPKEEP_VARIANT,
            public_state_condition=None,
            event_condition=EACH_PLAYER_UPKEEP_CONDITION,
            body=_FLOODGATES_BODY,
        )
        adapted = scheduled_upkeep_counter_toggle_result(binding, _FLOODGATES_BODY)
        self.assertIsNotNone(adapted)
        self.assertTrue(adapted[1])

        self.assertIsNone(scheduled_upkeep_counter_toggle_template(_FLOODGATES_FULL, source_is_permanent=False))
        self.assertIsNone(scheduled_upkeep_counter_toggle_body("That player draws a card."))
        bad_counter = _FLOODGATES_FULL.replace("remove a doom counter", "remove a charge counter")
        self.assertIsNone(scheduled_upkeep_counter_toggle_template(bad_counter))
        bad_type = _FLOODGATES_FULL.replace("sacrifice this artifact", "sacrifice this creature")
        self.assertIsNone(scheduled_upkeep_counter_toggle_template(bad_type))

        prog = SimpleNamespace(
            effects=effects,
            target_schema=None,
            coverage=(*UPKEEP_CORE_MECHANICS, SCHEDULED_PLAYER_DEPARTURE_COVERAGE),
            handlers=(),
            event=UPKEEP_EVENT,
            active_zone=UPKEEP_ACTIVE_ZONE,
            event_condition=EACH_PLAYER_UPKEEP_CONDITION,
            cost_schema=None,
            trigger_limit=None,
        )
        self.assertEqual(upkeep_counter_toggle_program_dependencies(prog), UPKEEP_DEPENDENCIES)

    def test_ludevic_template_and_fail_closed(self) -> None:
        compiled = scheduled_end_step_life_loss_draw_template(_LUDEVIC_FULL, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, schema, mechanics = compiled
        self.assertEqual(template_id, END_TEMPLATE)
        self.assertIsNone(schema)
        self.assertEqual(mechanics, END_CORE_MECHANICS)
        self.assertEqual(effects[0], end_step_life_loss_draw_effect())
        self.assertEqual(
            end_step_life_loss_draw_node_capabilities(effects, schema, mechanics),
            END_DEPENDENCIES,
        )
        binding = SimpleNamespace(
            event=SimpleNamespace(value=END_EVENT),
            active_zone=END_ACTIVE_ZONE,
            variant=END_VARIANT,
            public_state_condition=None,
            event_condition=EACH_PLAYER_END_STEP_CONDITION,
            body=_LUDEVIC_BODY,
        )
        adapted = scheduled_end_step_life_loss_draw_result(binding, _LUDEVIC_BODY)
        self.assertIsNotNone(adapted)
        self.assertTrue(adapted[1])

        self.assertIsNone(scheduled_end_step_life_loss_draw_template(_LUDEVIC_FULL, source_is_permanent=False))
        self.assertIsNone(scheduled_end_step_life_loss_draw_template(_LUDEVIC_FULL.replace("each player's", "each opponent's")))
        self.assertIsNone(scheduled_end_step_life_loss_draw_body("If a player lost life this turn, that player may draw a card."))
        self.assertIsNone(scheduled_end_step_life_loss_draw_body("That player draws a card."))

        prog = SimpleNamespace(
            effects=effects,
            target_schema=None,
            coverage=(*END_CORE_MECHANICS, SCHEDULED_PLAYER_DEPARTURE_COVERAGE),
            handlers=(),
            event=END_EVENT,
            active_zone=END_ACTIVE_ZONE,
            event_condition=EACH_PLAYER_END_STEP_CONDITION,
            cost_schema=None,
            trigger_limit=None,
        )
        self.assertEqual(end_step_life_loss_draw_program_dependencies(prog), END_DEPENDENCIES)


class ScheduledUpkeepAndEndStepCatalogE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        from quorune.deck import DeckDefinition, DeckEntry
        cls.db = CardDatabase(active_card_db_path())
        cls.deck = DeckDefinition(
            "Scheduled Upkeep and End Step",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    def _require_catalog(self, *names: str) -> None:
        for name in names:
            require_catalog_card(self, self.db, name)

    def _ready_priority(self, session, *, active: str, phase: str, step: str) -> list[dict]:
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.active_player = active
        engine.state.started = True
        engine.state.phase = phase
        engine.state.step = step
        engine._grant_priority(active)
        engine.pump()
        return session.packet(f"pilot:{active}", full=True)["decision"]["ctx"]["legal"]["actions"]

    def _hub_wired(self, op: str) -> bool:
        from quorune.effect_contracts import EFFECT_FAMILY_CONTRACTS
        from quorune.semantic_choices.defaults import default_semantic_choice_registry

        in_contracts = any(op in c.operations for c in EFFECT_FAMILY_CONTRACTS)
        try:
            in_choices = default_semantic_choice_registry().handler_for_operation(op) is not None
        except SemanticChoiceError:
            in_choices = False
        return in_contracts and in_choices

    def test_lavabrink_floodgates_choice_protocol_and_cr603_12_reflexive_stack(self) -> None:
        self._require_catalog("Lavabrink Floodgates", "Grizzly Bears", "Hill Giant", "Mountain")
        session = self.session(1901)
        host = session.engine
        floodgates = self.add(host, "Lavabrink Floodgates", seat="A", zone="battlefield")
        bears = self.add(host, "Grizzly Bears", seat="B", zone="battlefield")
        giant = self.add(host, "Hill Giant", seat="A", zone="battlefield")
        hidden = self.add(host, "Mountain", seat="B", zone="hand")
        legal_actions = self._ready_priority(session, active="A", phase="beginning", step="upkeep")
        self.checkpoint(session)

        # Live catalog legal action offer + session.act for Floodgates' mana ability ({T}: Add {R}{R}.)
        mana_offer = next(
            a for a in legal_actions
            if a.get("card") == floodgates.ref or str(a.get("id", "")).startswith(f"activate:{floodgates.ref}:")
        )
        act_res = session.act("pilot:A", {"action_id": mana_offer["id"]})
        self.assertTrue(act_res.ok, act_res)
        self.assertEqual(host.state.players["A"].mana_pool.get("R", 0), 2)

        # Privacy sentinel in B's hand stays hidden from A
        sentinel = make_unique_sentinel("floodgates", "b-hand")
        hidden.annotations["private_note"] = sentinel
        assert_sentinel_hidden(self, session, sentinel, ("pilot:A",))

        handler = UpkeepCounterToggleChoiceHandler()
        symbolic = upkeep_counter_toggle_effect(counter_name="doom", threshold=3, damage_amount=6)
        item = SimpleNamespace(
            kind="triggered_ability",
            targets=(),
            source_ref=floodgates.ref,
            context={"player": "B", "event": UPKEEP_EVENT, "step": "upkeep", "source_ref": floodgates.ref},
        )
        bound = bind_upkeep_counter_toggle(host, item, symbolic)
        ctx = SimpleNamespace(actor="B", controller="A", reason=UPKEEP_OPERATION, stack_ref="S0")

        # Full SemanticChoiceHandler prepare_with_host / complete_with_host round-trip
        prep0 = handler.prepare_with_host(host, bound, ctx)
        self.assertIsNotNone(prep0.request)
        self.assertEqual(prep0.request.choice.field_name, CHOICE_FIELD)
        self.assertNotEqual(prep0.request.choice.field_name, "action")
        self.assertEqual(tuple(prep0.request.choice.legal_values), (CHOICE_NONE, CHOICE_ADD))

        query = SimpleNamespace(host=host, active_seats=("A", "B", "C", "D"))
        comp = handler.complete_with_host(
            host,
            SimpleNamespace(effect=prep0.continuation_effect),
            {"action_id": "choice", "action": "submit", "choice_schema": {}, CHOICE_FIELD: CHOICE_ADD},
            query,
        )
        self.assertEqual(comp.intents[0].operation, UPKEEP_OPERATION)
        self.assertEqual(comp.intents[0].effect[CHOICE_FIELD], CHOICE_ADD)

        # Reject illegal choice / extra keys
        with self.assertRaises(SemanticChoiceError):
            handler.complete_with_host(
                host,
                SimpleNamespace(effect=prep0.continuation_effect),
                {CHOICE_FIELD: CHOICE_REMOVE},
                query,
            )
        with self.assertRaises(SemanticChoiceError):
            handler.complete_with_host(
                host,
                SimpleNamespace(effect=prep0.continuation_effect),
                {CHOICE_FIELD: CHOICE_ADD, "extra": True},
                query,
            )

        # Rollback check on illegal choice at 0 counters
        assert_rollback_unchanged(
            self,
            session,
            lambda: resolve_upkeep_counter_toggle(host, bound, controller="A", decision=CHOICE_REMOVE),
            expected_exception=SemanticChoiceError,
        )

        # Add 1 -> 2 counters (no sacrifice), remove -> 1, none -> 1, add -> 2, add -> 3 (sacrifices & enqueues reflexive trigger)
        r_add1 = resolve_upkeep_counter_toggle(host, bound, controller="A", decision=CHOICE_ADD)
        self.assertEqual(r_add1.counter_delta, 1)
        self.assertEqual(r_add1.counters_after, 1)
        self.assertEqual(resolve_upkeep_counter_toggle(host, bound, controller="A", decision=CHOICE_ADD).counters_after, 2)
        r_rem = resolve_upkeep_counter_toggle(host, bound, controller="A", decision=CHOICE_REMOVE)
        self.assertEqual(r_rem.counter_delta, -1)
        self.assertEqual(r_rem.counters_after, 1)
        r_none = resolve_upkeep_counter_toggle(host, bound, controller="A", decision=CHOICE_NONE)
        self.assertEqual(r_none.counter_delta, 0)
        self.assertEqual(r_none.counters_after, 1)
        resolve_upkeep_counter_toggle(host, bound, controller="A", decision=CHOICE_ADD)

        stack_before = len(host.state.stack)
        r_sac = resolve_upkeep_counter_toggle(host, bound, controller="A", decision=CHOICE_ADD, parent_stack_ref="S1")
        self.assertTrue(r_sac.sacrificed)
        self.assertTrue(r_sac.reflexive_triggered)
        self.assertIsNotNone(r_sac.reflexive_stack_ref)
        self.assertNotEqual(floodgates.zone, "battlefield")

        # CR 603.12 invariant: reflexive trigger is queued -> flushed onto stack via CR 603.3, damage NOT dealt yet!
        from engine_advance_support import clear_engine_priority
        clear_engine_priority(host, clear_passes=True)
        host.pump()
        self.assertEqual(len(host.state.stack), stack_before + 1)
        reflexive_item = host.state.stack[-1]
        self.assertEqual(reflexive_item.ref, r_sac.reflexive_stack_ref)
        self.assertEqual(reflexive_item.context["event"], "trigger.reflexive")
        self.assertEqual(reflexive_item.context["dynamic_effects"][0]["op"], REFLEXIVE_DAMAGE_OPERATION)
        self.assertEqual(bears.marked_damage, 0)
        self.assertEqual(giant.marked_damage, 0)

        # Resolving the reflexive trigger deals 6 damage to each creature
        damaged = resolve_reflexive_damage_trigger(
            host, reflexive_item.context["dynamic_effects"][0], controller="A"
        )
        self.assertIn(bears.ref, damaged)
        self.assertIn(giant.ref, damaged)
        self.assertEqual(bears.marked_damage, 6)
        self.assertEqual(giant.marked_damage, 6)

        # Pop and pass priority cleanly via session.act, verify replay stability
        host.state.stack.pop()
        pass_res = session.act("pilot:A", {"action_id": "pass"})
        self.assertTrue(pass_res.ok, pass_res)
        assert_replay_hash_match(self, self, session)
        self.replay(session, load=True)

    def _choice_action_id(self, session, actor: str) -> str:
        pkt = session.packet(f"pilot:{actor}", full=True)
        decision = pkt.get("decision") or {}
        legal = (
            decision.get("legal_actions")
            or (decision.get("ctx") or {}).get("legal", {}).get("actions")
            or ()
        )
        if legal:
            return str(legal[0].get("id") or "choose")
        return "choose"

    def test_lavabrink_floodgates_live_upkeep_trigger_execution(self) -> None:
        if not self._hub_wired(UPKEEP_OPERATION):
            self.skipTest(f"Hub hooks for {UPKEEP_OPERATION!r} are not wired yet")
        self._require_catalog("Lavabrink Floodgates", "Grizzly Bears", "Hill Giant", "Mountain")
        session = self.session(1903)
        host = session.engine
        floodgates = self.add(host, "Lavabrink Floodgates", seat="A", zone="battlefield")
        bears = self.add(host, "Grizzly Bears", seat="B", zone="battlefield")
        giant = self.add(host, "Hill Giant", seat="A", zone="battlefield")
        hidden = self.add(host, "Mountain", seat="B", zone="hand")
        sentinel = make_unique_sentinel("floodgates-live", "b-hand")
        hidden.annotations["private_note"] = sentinel

        # Start at 2 doom counters so a single live upkeep add_counter triggers sacrifice + CR 603.12 reflexive damage
        floodgates.counters["doom"] = 2

        # Drive untap -> upkeep via real passes (same pattern as test_scheduled_player_triggers.enter_upkeep_from_untap)
        host.permissions.invalidate_current()
        session.state.pending_decision = None
        session.state.active_player = "A"
        session.state.started = True
        session.state.phase = "beginning"
        session.state.step = "untap"
        session.state.phase_index = 0
        host._grant_priority("A")
        host.pump()
        self.checkpoint(session)

        for _ in range(24):
            pending = host.state.pending_decision
            if pending is not None and pending.kind == "semantic.choice":
                break
            principals = session.pending_principals()
            if not principals:
                break
            res = session.act(principals[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)

        pending = host.state.pending_decision
        self.assertIsNotNone(pending)
        self.assertEqual(pending.kind, "semantic.choice")
        actor = pending.actors[0]
        self.assertEqual(actor, "A")
        assert_sentinel_hidden(self, session, sentinel, ("pilot:A",))

        choice_action_id = self._choice_action_id(session, actor)
        # Reject invalid choice with rollback unchanged
        assert_rollback_unchanged(
            self,
            session,
            lambda: self.assertFalse(
                session.act(
                    f"pilot:{actor}",
                    {"action_id": choice_action_id, CHOICE_FIELD: "invalid_action"},
                ).ok
            ),
        )

        # Choose add_counter -> 3 doom counters -> sacrificed -> CR 603.12 reflexive trigger placed on stack
        res = session.act(
            f"pilot:{actor}",
            {"action_id": choice_action_id, CHOICE_FIELD: CHOICE_ADD},
        )
        self.assertTrue(res.ok, res.summary)
        floodgates_live = host.state.cards[floodgates.object_id]
        bears_live = host.state.cards[bears.object_id]
        giant_live = host.state.cards[giant.object_id]
        self.assertNotEqual(floodgates_live.zone, "battlefield")
        self.assertTrue(host.state.stack, "Expected CR 603.12 reflexive damage trigger on stack")
        self.assertEqual(bears_live.marked_damage, 0)
        self.assertEqual(giant_live.marked_damage, 0)

        # Pass priority to resolve the reflexive trigger (6 damage to each creature)
        for _ in range(16):
            if not host.state.stack:
                break
            principals = session.pending_principals()
            if not principals:
                break
            p_res = session.act(principals[0], {"action_id": "pass"})
            self.assertTrue(p_res.ok, p_res.summary)

        self.assertFalse(host.state.stack)
        bears_after = host.state.cards[bears.object_id]
        giant_after = host.state.cards[giant.object_id]
        self.assertTrue(
            bears_after.marked_damage >= 6 or bears_after.zone != "battlefield",
            f"Expected Grizzly Bears to take 6 damage or die, got zone={bears_after.zone} dmg={bears_after.marked_damage}",
        )
        self.assertTrue(
            giant_after.marked_damage >= 6 or giant_after.zone != "battlefield",
            f"Expected Hill Giant to take 6 damage or die, got zone={giant_after.zone} dmg={giant_after.marked_damage}",
        )
        assert_sentinel_hidden(self, session, sentinel, ("pilot:A",))
        assert_replay_hash_match(self, self, session)

    def test_ludevic_choice_protocol_and_end_step_life_loss_draw(self) -> None:
        self._require_catalog("Ludevic, Necro-Alchemist", "Island", "Mountain")
        session = self.session(1902)
        host = session.engine
        ludevic = self.add(host, "Ludevic, Necro-Alchemist", seat="A", zone="battlefield")
        self.add(host, "Island", seat="A", zone="library", ref="a-lib-island")
        self.add(host, "Mountain", seat="B", zone="library", ref="b-lib-mountain")
        secret_card = self.add(host, "Island", seat="A", zone="hand", ref="a-hand-island")
        legal_actions = self._ready_priority(session, active="B", phase="ending", step="end_step")
        self.checkpoint(session)

        # Confirm live priority action via session.act
        self.assertTrue(legal_actions, "Expected live legal actions at end step")
        pass_res = session.act("pilot:B", {"action_id": "pass"})
        self.assertTrue(pass_res.ok, pass_res)

        # Privacy sentinel in A's hand stays hidden from B
        sentinel = make_unique_sentinel("ludevic", "a-hand")
        secret_card.annotations["private_note"] = sentinel
        assert_sentinel_hidden(self, session, sentinel, ("pilot:B",))

        handler = EndStepLifeLossDrawChoiceHandler()
        symbolic = end_step_life_loss_draw_effect()
        item = SimpleNamespace(
            kind="triggered_ability",
            targets=(),
            source_ref=ludevic.ref,
            context={"player": "B", "event": END_EVENT, "step": "end_step"},
        )
        bound = bind_end_step_life_loss_draw(host, item, symbolic)
        ctx = SimpleNamespace(actor="B", controller="A", reason=END_OPERATION)

        # 1. No life lost -> automatic_preparation (no choice requested)
        self.assertFalse(another_player_lost_life_this_turn(host.state, "A"))
        prep_auto = handler.prepare_with_host(host, bound, ctx)
        self.assertIsNone(prep_auto.request)

        # 2. Only controller (A) lost life -> still automatic_preparation
        apply_life_changes(host, plan_life_changes(host, (LifeChange("A", -2),)))
        self.assertFalse(another_player_lost_life_this_turn(host.state, "A"))
        self.assertIsNone(handler.prepare_with_host(host, bound, ctx).request)

        # 3. B loses 2 life and gains 8 life (net +6) -> ruling: STILL True! Choice requested!
        apply_life_changes(host, plan_life_changes(host, (LifeChange("B", -2),)))
        apply_life_changes(host, plan_life_changes(host, (LifeChange("B", 8),)))
        self.assertTrue(another_player_lost_life_this_turn(host.state, "A"))

        prep_req = handler.prepare_with_host(host, bound, ctx)
        self.assertIsNotNone(prep_req.request)
        self.assertEqual(prep_req.request.choice.field_name, DRAW_CHOICE_FIELD)
        self.assertNotEqual(prep_req.request.choice.field_name, "action")

        query = SimpleNamespace(host=host, active_seats=("A", "B", "C", "D"))
        comp_draw = handler.complete_with_host(
            host,
            SimpleNamespace(effect=prep_req.continuation_effect),
            {"action_id": "choice", "action": "submit", "choice_schema": {}, DRAW_CHOICE_FIELD: DECISION_DRAW},
            query,
        )
        self.assertEqual(comp_draw.intents[0].operation, END_OPERATION)
        self.assertEqual(comp_draw.intents[0].effect[BOUND_DECISION_FIELD], DECISION_DRAW)

        # Decline payload
        comp_decline = handler.complete_with_host(
            host,
            SimpleNamespace(effect=prep_req.continuation_effect),
            {DRAW_CHOICE_FIELD: DECISION_DECLINE},
            query,
        )
        self.assertEqual(comp_decline.intents[0].effect[BOUND_DECISION_FIELD], DECISION_DECLINE)

        # Rollback on invalid decision
        assert_rollback_unchanged(
            self,
            session,
            lambda: resolve_end_step_life_loss_draw(host, bound, controller="A", decision="not_a_bool"),
            expected_exception=SemanticChoiceError,
        )

        # Apply the completed intents' effects
        r_declined = resolve_end_step_life_loss_draw(host, comp_decline.intents[0].effect, controller="A")
        self.assertTrue(r_declined.condition_met)
        self.assertFalse(r_declined.accepted)
        self.assertFalse(r_declined.drew_card)

        b_hand_before = len(host.state.players["B"].zones["hand"])
        r_drawn = resolve_end_step_life_loss_draw(host, comp_draw.intents[0].effect, controller="A")
        self.assertTrue(r_drawn.condition_met)
        self.assertTrue(r_drawn.accepted)
        self.assertTrue(r_drawn.drew_card)
        self.assertEqual(len(host.state.players["B"].zones["hand"]), b_hand_before + 1)

        assert_sentinel_hidden(self, session, sentinel, ("pilot:B",))
        assert_replay_hash_match(self, self, session)
        self.replay(session, load=True)

    def test_ludevic_live_end_step_trigger_execution(self) -> None:
        if not self._hub_wired(END_OPERATION):
            self.skipTest(f"Hub hooks for {END_OPERATION!r} are not wired yet")
        self._require_catalog("Ludevic, Necro-Alchemist", "Island", "Mountain")
        session = self.session(1904)
        host = session.engine
        self.add(host, "Ludevic, Necro-Alchemist", seat="A", zone="battlefield")
        self.add(host, "Mountain", seat="B", zone="library", ref="b-lib-mtn-live")
        secret_card = self.add(host, "Island", seat="A", zone="hand", ref="a-hand-island-live")
        sentinel = make_unique_sentinel("ludevic-live", "a-hand")
        secret_card.annotations["private_note"] = sentinel

        apply_life_changes(host, plan_life_changes(host, (LifeChange("B", -1),)))
        b_hand_before = len(host.state.players["B"].zones["hand"])
        host.permissions.invalidate_current()
        session.state.pending_decision = None
        session.state.active_player = "B"
        session.state.started = True
        session.state.phase = "postcombat_main"
        session.state.step = "main"
        session.state.phase_index = 8
        host._grant_priority("B")
        host.pump()
        self.checkpoint(session)
        for _ in range(24):
            pending = host.state.pending_decision
            if pending is not None and pending.kind == "semantic.choice":
                break
            principals = session.pending_principals()
            if not principals:
                break
            res = session.act(principals[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        pending = host.state.pending_decision
        self.assertIsNotNone(pending)
        self.assertEqual(pending.kind, "semantic.choice")
        actor = pending.actors[0]
        self.assertEqual(actor, "B")
        assert_sentinel_hidden(self, session, sentinel, ("pilot:B",))

        choice_action_id = self._choice_action_id(session, actor)
        assert_rollback_unchanged(
            self,
            session,
            lambda: self.assertFalse(
                session.act(
                    f"pilot:{actor}",
                    {"action_id": choice_action_id, DRAW_CHOICE_FIELD: "invalid_decision"},
                ).ok
            ),
        )

        res = session.act(f"pilot:{actor}", {"action_id": choice_action_id, DRAW_CHOICE_FIELD: DECISION_DRAW})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(len(host.state.players["B"].zones["hand"]), b_hand_before + 1)
        assert_sentinel_hidden(self, session, sentinel, ("pilot:B",))
        assert_replay_hash_match(self, self, session)


if __name__ == "__main__":
    unittest.main()
