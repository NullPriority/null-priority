"""Unit, compiler, choice-handler, and live E2E tests for Vastwood Hydra.

Covers CR 122.1, 122.6, 400.7, 603.2, 603.3a, 603.10a, 608.2c, 608.2d, 704.5q:
- Generic template compilation (self-reference, card-name, negative rejects)
- Fail-closed effect/program descriptor validation and zero new capabilities
- Non-targeted distribution (Ruling 40199, 40201: protection/shroud allowed)
- Pre-annihilation LKI counter capture with lethal -1/-1 counters (Ruling 40200)
- Optional decline via empty allocation mapping
- Negative rollback invariants (partial sum, over-budget, zero, bool, float,
  opponent creature, non-creature, stale logical_object_id)
- Privacy sentinel hidden from opponent packet
- Replay(load=True) authoritative state hash match
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import SelectedCatalogFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
import scenario_protocol_fixture as scenario
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.compiler.dies_distribute_source_counters_templates import (
    dies_distribute_source_counters_template,
)
from quorune.rules.dies_distribute_source_counters import (
    ACTIVE_ZONE,
    ALLOCATION_FIELD,
    CORE_MECHANICS,
    COUNT_FIELD,
    DEPENDENCIES,
    EVENT,
    FIELD,
    MECHANIC,
    OPERATION,
    SNAPSHOT_FIELD,
    SPEC_FIELD,
    TEMPLATE,
    VERSION,
    DiesDistributeSourceCountersChoiceHandler,
    capture_dies_distribute_source_counters_context,
    dies_distribute_source_counters_dependencies,
    dies_distribute_source_counters_effect,
    dies_distribute_source_counters_node_capabilities,
    validate_dies_distribute_source_counters_effect,
)
from quorune.semantic_choices.model import (
    DistributionChoice,
    SemanticChoiceContinuation,
    SemanticChoiceError,
)
from quorune.semantic_runtime.counter_and_stack_intents import (
    PlaceCountersOnTargetsIntent,
)
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE


_HYDRA_TEXT = (
    "When this creature dies, you may distribute a number of +1/+1 counters "
    "equal to the number of +1/+1 counters on this creature among any number "
    "of creatures you control."
)


def _make_program(effects=None, *, event=EVENT, active_zone=ACTIVE_ZONE,
                  target_schema=None, cost_schema=None, event_condition=None,
                  trigger_limit=None, handlers=(), coverage=None):
    return SimpleNamespace(
        effects=(dies_distribute_source_counters_effect(),) if effects is None else tuple(effects),
        event=event,
        active_zone=active_zone,
        target_schema=target_schema,
        cost_schema=cost_schema,
        event_condition=event_condition,
        trigger_limit=trigger_limit,
        handlers=handlers,
        coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, *CORE_MECHANICS) if coverage is None else coverage,
        capability_dependencies=DEPENDENCIES,
    )


def _make_obj(ref, lid, controller="p1", types=("creature",), phased_out=False):
    return SimpleNamespace(
        ref=ref,
        logical_object_id=lid,
        controller=controller,
        types=frozenset(types),
        phased_out=phased_out,
    )


def _make_query(objects, *, active_seats=("p1", "p2"), stack_controller="p1",
                stack_ref="stk1", disallowed=()):
    disallowed_set = set(disallowed)

    def _objects(zones=(), controller=None):
        if ACTIVE_ZONE not in zones:
            return ()
        return tuple(
            obj for obj in objects
            if controller is None or obj.controller == controller
        )

    def _counter_placement_allowed(ref, counter_name, amount):
        return (ref, counter_name) not in disallowed_set and ref not in disallowed_set

    def _stack_object(ref):
        if ref != stack_ref:
            return None
        return SimpleNamespace(ref=stack_ref, controller=stack_controller)

    return SimpleNamespace(
        active_seats=active_seats,
        objects=_objects,
        counter_placement_allowed=_counter_placement_allowed,
        stack_object=_stack_object,
    )


def _make_choice_context(query, *, actor="p1", stack_ref="stk1"):
    return SimpleNamespace(
        actor=actor,
        stack_ref=stack_ref,
        stack_controller=actor,
        query=query,
    )


def _make_continuation(prepared_effect, *, actor="p1", stack_ref="stk1"):
    return SimpleNamespace(
        effect=prepared_effect,
        stack_ref=stack_ref,
        semantic_frame=SimpleNamespace(controller=actor),
    )


class DiesDistributeSourceCountersTemplateTests(unittest.TestCase):
    def test_matches_printed_self_creature_wording(self):
        compiled = dies_distribute_source_counters_template(
            _HYDRA_TEXT,
            source_name="Example Hydra",
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertEqual(len(effects), 1)
        self.assertEqual(effects[0], dies_distribute_source_counters_effect())
        self.assertIn(MECHANIC, mechanics)

    def test_matches_card_name_and_it_pronoun(self):
        text = (
            "When Example Hydra dies, you may distribute a number of +1/+1 counters "
            "equal to the number of +1/+1 counters on it among any number of creatures you control."
        )
        compiled = dies_distribute_source_counters_template(
            text,
            source_name="Example Hydra",
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)

    def test_rejects_targeted_mismatched_and_non_permanent_variants(self):
        reject_cases = [
            _HYDRA_TEXT.replace("creatures you control", "target creatures you control"),
            _HYDRA_TEXT.replace("creatures you control", "creatures"),
            _HYDRA_TEXT.replace("a number of +1/+1 counters", "up to a number of +1/+1 counters"),
            _HYDRA_TEXT.replace("equal to the number of +1/+1 counters", "equal to the number of -1/-1 counters"),
            _HYDRA_TEXT.replace("When this creature dies", "When another creature dies"),
            _HYDRA_TEXT + " (Choose on resolution.)",
        ]
        for text in reject_cases:
            with self.subTest(text=text):
                self.assertIsNone(
                    dies_distribute_source_counters_template(
                        text,
                        source_name="Example Hydra",
                        source_is_permanent=True,
                    )
                )
        self.assertIsNone(
            dies_distribute_source_counters_template(
                _HYDRA_TEXT,
                source_name="Example Hydra",
                source_is_permanent=False,
            )
        )

    def test_all_dependencies_are_trusted_across_all_profiles(self):
        reg = load_default_capability_registry()
        for cid in DEPENDENCIES:
            entry = reg.capability(cid)
            self.assertIsNotNone(entry, f"Missing capability {cid}")
            self.assertEqual(entry.get("status"), "trusted", f"Untrusted capability {cid}")
            self.assertEqual(
                set(entry.get("supported_profiles", ())),
                {"traditional", "commander_duel", "commander_review"},
            )

    def test_validators_fail_closed_on_tampered_descriptors(self):
        self.assertEqual(
            dies_distribute_source_counters_dependencies(_make_program()),
            DEPENDENCIES,
        )
        self.assertEqual(
            dies_distribute_source_counters_node_capabilities(
                effects=(dies_distribute_source_counters_effect(),),
                target_schema=None,
                mechanics=CORE_MECHANICS,
            ),
            DEPENDENCIES,
        )
        self.assertEqual(
            dies_distribute_source_counters_node_capabilities(
                effects=(dies_distribute_source_counters_effect(),),
                target_schema={"count": 1},
                mechanics=CORE_MECHANICS,
            ),
            (),
        )
        bad_effect = dies_distribute_source_counters_effect()
        bad_effect[SPEC_FIELD]["optional"] = False
        with self.assertRaises(ValueError):
            validate_dies_distribute_source_counters_effect(bad_effect)
        with self.assertRaises(ValueError):
            dies_distribute_source_counters_dependencies(
                _make_program(target_schema={"count": 1})
            )
        with self.assertRaises(ValueError):
            dies_distribute_source_counters_dependencies(
                _make_program(event="permanent.leave")
            )


class DiesDistributeSourceCountersHandlerTests(unittest.TestCase):
    def _bound_effect(self, snapshot):
        base = dies_distribute_source_counters_effect()
        return {
            **base,
            "player": "p1",
            "amount": int(snapshot.get("+1/+1", 0)),
            "counter_snapshot": dict(snapshot),
            "source": "stk1",
        }

    def test_lki_capture_preserves_plus_counters_with_lethal_minus_counters(self):
        source = SimpleNamespace(
            ref="hydra-1",
            logical_object_id="obj-hydra@1",
            zone_change_counter=1,
            counters={"+1/+1": 2, "-1/-1": 3},
        )
        occurrence = {
            "card": "hydra-1",
            "from": "battlefield",
            "to": "graveyard",
            "card_object_identity": "obj-hydra@1",
            "card_zone_change_counter": 2,
        }
        captured = capture_dies_distribute_source_counters_context(
            source, _make_program(), "creature.dies", occurrence
        )
        self.assertEqual(captured[COUNT_FIELD], 2)
        self.assertEqual(captured[SNAPSHOT_FIELD], {"+1/+1": 2, "-1/-1": 3})

    def test_distribute_across_controlled_creatures_and_decline(self):
        handler = DiesDistributeSourceCountersChoiceHandler()
        c1 = _make_obj("c1", "lid-1", controller="p1")
        c2 = _make_obj("c2", "lid-2", controller="p1")
        opp = _make_obj("opp", "lid-opp", controller="p2")
        non_creature = _make_obj("art1", "lid-art", controller="p1", types=("artifact",))
        query = _make_query([c1, c2, opp, non_creature])
        effect = self._bound_effect({"+1/+1": 3})
        prep = handler.prepare(effect, _make_choice_context(query))
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, DistributionChoice)
        self.assertEqual(prep.request.choice.exact_total, 3)
        self.assertEqual(prep.request.choice.minimum_each, 1)
        self.assertEqual(tuple(prep.request.choice.legal_refs), ("c1", "c2"))

        cont = _make_continuation(prep.continuation_effect)
        done = handler.complete(cont, {ALLOCATION_FIELD: {"c1": 2, "c2": 1}}, query)
        self.assertEqual(len(done.intents), 1)
        intent = done.intents[0]
        self.assertIsInstance(intent, PlaceCountersOnTargetsIntent)
        self.assertEqual(intent.object_refs, ("c1", "c2"))
        self.assertEqual(intent.maximum_targets, 3)
        self.assertEqual(intent.counter_name, "+1/+1")
        self.assertEqual(intent.resolution_allocation_version, 3)
        self.assertEqual(dict(intent.target_shares), {"c1": 2, "c2": 1})

        # Optional decline via empty mapping produces zero intents.
        declined = handler.complete(cont, {ALLOCATION_FIELD: {}}, query)
        self.assertEqual(declined.intents, ())

    def test_negative_allocations_fail_closed(self):
        handler = DiesDistributeSourceCountersChoiceHandler()
        c1 = _make_obj("c1", "lid-1", controller="p1")
        c2 = _make_obj("c2", "lid-2", controller="p1")
        opp = _make_obj("opp", "lid-opp", controller="p2")
        query = _make_query([c1, c2, opp])
        prep = handler.prepare(
            self._bound_effect({"+1/+1": 3}),
            _make_choice_context(query),
        )
        cont = _make_continuation(prep.continuation_effect)
        for bad_alloc in (
            {"c1": 2},              # partial sum
            {"c1": 2, "c2": 2},     # over budget
            {"c1": 0, "c2": 3},     # zero share (CR 608.2d)
            {"c1": True, "c2": 2},  # bool share
            {"c1": 1.5, "c2": 1.5}, # float share
            {"opp": 3},             # opponent creature
            {"missing": 3},         # unknown ref
        ):
            with self.subTest(bad_alloc=bad_alloc):
                with self.assertRaises(SemanticChoiceError):
                    handler.complete(cont, {ALLOCATION_FIELD: bad_alloc}, query)

        # Stale logical_object_id fails closed.
        stale_query = _make_query([_make_obj("c1", "lid-NEW", controller="p1"), c2])
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {ALLOCATION_FIELD: {"c1": 2, "c2": 1}}, stale_query)

    def test_zero_counters_and_no_recipients_auto_continue(self):
        handler = DiesDistributeSourceCountersChoiceHandler()
        c1 = _make_obj("c1", "lid-1", controller="p1")
        query = _make_query([c1])
        zero_prep = handler.prepare(self._bound_effect({}), _make_choice_context(query))
        self.assertIsNone(zero_prep.request)

        blocked_query = _make_query([c1], disallowed=("c1",))
        blocked_prep = handler.prepare(
            self._bound_effect({"+1/+1": 2}),
            _make_choice_context(blocked_query),
        )
        self.assertIsNone(blocked_prep.request)


_SEATS = ("A", "B", "C", "D")
_HYDRA_NAME = "Vastwood Hydra"
_HYDRA_OID = "7f10540f-eaba-4e06-a79e-101f7409ac6c"


class VastwoodHydraCatalogE2ETests(SelectedCatalogFixture, unittest.TestCase):
    """Real unmodified e2e_catalog_action coverage for Vastwood Hydra."""

    def _ready_main_session(self, seed: int):
        self.use_selected_catalog()
        game = self.session(seed)
        engine = game.engine
        engine.state.active_player = "A"
        engine.state.started = True
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.pending_decision = None
        return game

    def _pass_until_decision(
        self,
        game,
        *,
        target_kinds: tuple[str, ...],
        max_steps: int = 32,
    ) -> tuple[str, dict, dict]:
        for _ in range(max_steps):
            acted = False
            for seat in _SEATS:
                pkt = game.packet(f"pilot:{seat}", full=True)
                dec = pkt.get("decision") or {}
                if not dec:
                    continue
                kind = dec.get("kind")
                if kind in target_kinds:
                    return seat, pkt, dec
                if kind == "priority":
                    pass_action = find_legal_action(pkt, action_id="pass")
                    self.assertIsNotNone(pass_action, f"Missing pass action for {seat}")
                    scenario.accepted_action(
                        self,
                        game.act,
                        f"pilot:{seat}",
                        {"action_id": pass_action["id"]},
                    )
                    acted = True
                    break
                self.fail(f"Unexpected decision kind={kind!r} for seat={seat}: {dec}")
            if not acted:
                self.fail(f"Reached no pending decision before {target_kinds} appeared")
        self.fail(f"Did not reach {target_kinds} within {max_steps} steps")

    def _pass_until_stack_empty(self, game, *, max_steps: int = 32) -> None:
        engine = game.engine
        for _ in range(max_steps):
            if not engine.state.stack:
                return
            acted = False
            for seat in _SEATS:
                pkt = game.packet(f"pilot:{seat}", full=True)
                dec = pkt.get("decision") or {}
                if not dec:
                    continue
                if dec.get("kind") == "priority":
                    pass_action = find_legal_action(pkt, action_id="pass")
                    self.assertIsNotNone(pass_action, f"Missing pass action for {seat}")
                    scenario.accepted_action(
                        self,
                        game.act,
                        f"pilot:{seat}",
                        {"action_id": pass_action["id"]},
                    )
                    acted = True
                    break
                self.fail(f"Unexpected decision while clearing stack: seat={seat} dec={dec}")
            if not acted:
                self.fail("No pending decision while clearing stack")
        self.fail("Stack did not empty")

    def _setup_hydra_game(self, seed: int):
        game = self._ready_main_session(seed)
        engine = game.engine
        hydra = require_catalog_card(self, self.db, _HYDRA_NAME)
        forest = require_catalog_card(self, self.db, "Forest")
        bear = require_catalog_card(self, self.db, "Grizzly Bears")
        sentinel = make_unique_sentinel("vastwood-hydra", "opp-hand")

        for idx in range(5):
            self.add(engine, forest.name, seat="A", zone="battlefield", ref=f"hydra-forest-{idx}")
        hydra_card = self.add(engine, hydra.name, seat="A", zone="hand", ref="hydra-src")
        bear_a = self.add(engine, bear.name, seat="A", zone="battlefield", ref="hydra-bear-a")
        bear_b = self.add(engine, bear.name, seat="A", zone="battlefield", ref="hydra-bear-b")
        opp_bear = self.add(engine, bear.name, seat="B", zone="battlefield", ref="hydra-opp-bear")
        self.add(engine, bear.name, seat="D", zone="hand", ref=sentinel)
        engine._grant_priority("A")
        engine.pump()
        return game, hydra_card, bear_a, bear_b, opp_bear, sentinel

    def _cast_hydra_for_x(self, game, x_value: int):
        pkt = game.packet("pilot:A", full=True)
        cast_action = find_legal_action(
            pkt,
            predicate=lambda entry: entry.get("kind") == "cast" and entry.get("card") == "hydra-src",
        )
        self.assertIsNotNone(cast_action, "Vastwood Hydra cast action must be legal")
        scenario.accepted_action(
            self,
            game.act,
            "pilot:A",
            {"action_id": cast_action["id"], "x": x_value},
        )
        self._pass_until_stack_empty(game)
        hydra_live = next(
            c for c in game.engine.state.cards.values() if c.ref == "hydra-src"
        )
        self.assertEqual(hydra_live.zone, "battlefield")
        self.assertEqual(hydra_live.counters.get("+1/+1", 0), x_value)
        return hydra_live

    def test_vastwood_hydra_e2e_compiles_exact_all_profiles(self) -> None:
        self.use_selected_catalog()
        registry = load_default_capability_registry()
        record = require_catalog_card(self, self.db, _HYDRA_NAME)
        self.assertEqual(record.oracle_id, _HYDRA_OID)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                ir = compile_oracle_card(
                    record,
                    capability_registry=registry,
                    capability_profile=profile,
                )
                self.assertEqual(ir.status, "exact", ir.material_residuals)
                nodes = ir.faces[0].nodes
                self.assertEqual(len(nodes), 2)
                self.assertEqual(nodes[1].event, EVENT)
                self.assertEqual(nodes[1].active_zone, ACTIVE_ZONE)
                self.assertIsNone(nodes[1].target_schema)

    def test_vastwood_hydra_e2e_cast_for_x_dies_distributes_rollback_privacy_replay(self) -> None:
        game, _hydra, bear_a, bear_b, opp_bear, sentinel = self._setup_hydra_game(61708001)
        hydra_live = self._cast_hydra_for_x(game, 3)

        # Lethal damage sends Vastwood Hydra to graveyard via SBA and queues death trigger.
        hydra_live.marked_damage = 3
        game.engine._stabilize()
        self.assertEqual(hydra_live.zone, "graveyard")

        seat, pkt, dec = self._pass_until_decision(
            game,
            target_kinds=("semantic.choice",),
        )
        self.assertEqual(seat, "A")
        ctx = dec.get("ctx") or {}
        legal_actions = dec.get("legal_actions") or []
        choose_action = legal_actions[0] if legal_actions else find_legal_action(pkt, action_id="choose")
        self.assertIsNotNone(choose_action, f"Missing semantic.choice legal action: {dec!r}")
        schema = choose_action.get("choice_schema") or ctx.get("choice_schema") or {}
        self.assertEqual(schema.get("shape"), "quantity_map")
        self.assertEqual(schema.get("exact_total"), 3)
        self.assertEqual(schema.get("minimum_each"), 1)
        self.assertIn(bear_a.ref, schema.get("legal_refs") or ())
        self.assertIn(bear_b.ref, schema.get("legal_refs") or ())
        self.assertNotIn(opp_bear.ref, schema.get("legal_refs") or ())
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

        action_id = choose_action["id"]

        # Negative rollback: wrong actor, partial allocation, opponent creature.
        for bad_seat, bad_alloc in (
            ("B", {bear_a.ref: 2, bear_b.ref: 1}),
            ("A", {bear_a.ref: 1}),
            ("A", {opp_bear.ref: 3}),
            ("A", {bear_a.ref: 0, bear_b.ref: 3}),
        ):
            assert_rollback_unchanged(
                self,
                game,
                lambda s=bad_seat, a=bad_alloc: game.act(
                    f"pilot:{s}",
                    {"action_id": action_id, ALLOCATION_FIELD: a},
                ),
            )

        # Legal distribution: 2 on bear A, 1 on bear B.
        scenario.accepted_action(
            self,
            game.act,
            "pilot:A",
            {
                "action_id": action_id,
                ALLOCATION_FIELD: {bear_a.ref: 2, bear_b.ref: 1},
            },
        )
        self._pass_until_stack_empty(game)

        bear_a_live = game.state.cards[bear_a.object_id]
        bear_b_live = game.state.cards[bear_b.object_id]
        opp_bear_live = game.state.cards[opp_bear.object_id]
        self.assertEqual(bear_a_live.counters.get("+1/+1", 0), 2)
        self.assertEqual(bear_b_live.counters.get("+1/+1", 0), 1)
        self.assertEqual(opp_bear_live.counters.get("+1/+1", 0), 0)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))
        assert_replay_hash_match(self, self, game)

    def test_vastwood_hydra_e2e_optional_decline_and_ruling_40200_minus_counters(self) -> None:
        game, _hydra, bear_a, bear_b, _opp_bear, sentinel = self._setup_hydra_game(61708002)
        hydra_live = self._cast_hydra_for_x(game, 2)

        # Ruling 40200: 2 +1/+1 counters and 3 -1/-1 counters -> dies with LKI +1/+1 = 2.
        hydra_live.counters["-1/-1"] = 3
        game.engine._stabilize()
        self.assertEqual(hydra_live.zone, "graveyard")

        seat, pkt, dec = self._pass_until_decision(
            game,
            target_kinds=("semantic.choice",),
        )
        self.assertEqual(seat, "A")
        legal_actions = dec.get("legal_actions") or []
        choose_action = legal_actions[0] if legal_actions else find_legal_action(pkt, action_id="choose")
        self.assertIsNotNone(choose_action, f"Missing semantic.choice legal action: {dec!r}")
        schema = choose_action.get("choice_schema") or ((dec.get("ctx") or {}).get("choice_schema") or {})
        self.assertEqual(schema.get("exact_total"), 2)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:B", "pilot:C"))

        action_id = choose_action["id"]
        scenario.accepted_action(
            self,
            game.act,
            "pilot:A",
            {"action_id": action_id, ALLOCATION_FIELD: {}},
        )
        self._pass_until_stack_empty(game)

        self.assertEqual(bear_a.counters.get("+1/+1", 0), 0)
        self.assertEqual(bear_b.counters.get("+1/+1", 0), 0)
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
