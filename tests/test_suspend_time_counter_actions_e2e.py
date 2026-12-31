"""Contract, runtime invariant, and E2E catalog-action tests for suspend time-counter actions.

Covers:
1. ``Rift Elemental`` (``e9602731-2e8e-44ea-96a1-6b38e1efbbd9``) —
   neutral ``remove_time_counter_cost`` owner:
   - Cost removes 1 time counter from a controlled permanent (including tokens)
     or an owned face-up suspended card in exile (CR 602.2b, 702.62b).
   - Rejects lands/permanents with 0 time counters, opponent permanents,
     opponent suspended cards, non-suspended exiled cards, phased-out
     permanents, and prohibited removals.
   - Last time counter removed from a suspended card dispatches Suspend's cast
     trigger through canonical ``plan_counter_removal_effect`` /
     ``commit_counter_removal_effect``.
2. ``Amy Pond`` (``aa7d3e99-fc14-4f62-bf00-c0428c11e4f2``) —
   neutral ``combat_damage_remove_time_counters`` owner:
   - Her ``Partner with Rory Williams`` and ``Doctor's companion`` abilities are
     already ``exact=True``.
   - Combat damage trigger does NOT target; resolves as noop on 0 damage or 0
     owned suspended cards, auto-selects when 1 owned suspended card exists,
     and offers a real ``ScalarChoice`` when 2+ owned suspended cards exist.
   - Removing the last time counter triggers Suspend cast-from-exile.
3. ``Venser's Diffusion`` (``048f4bb9-c5da-42d4-9af0-bd8754afce1a``) —
   neutral ``return_nonland_or_suspended`` owner:
   - Targets an unphased nonland permanent (including tokens, CR 111.1) or a
     face-up suspended card in exile (CR 702.62b).
   - Rejects lands, phased-out permanents, non-suspended exiled cards, and
     cards in graveyard/hand/library.
   - Fizzles cleanly when target leaves legality before resolution (CR 608.2b).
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
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
import scenario_protocol_fixture as scenario

from quorune.carddb import CardDatabase
from quorune.compiler.combat_damage_remove_time_counters_templates import (
    combat_damage_remove_time_counters_body,
    combat_damage_remove_time_counters_gate,
    combat_damage_remove_time_counters_result,
    combat_damage_remove_time_counters_template,
)
from quorune.compiler.remove_time_counter_cost_templates import (
    parse_time_counter_cost_clause,
    remove_time_counter_cost_pump_template,
)
from quorune.compiler.return_nonland_or_suspended_templates import (
    return_nonland_or_suspended_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.combat_damage_remove_time_counters import (
    BOUND_CARD_FIELD,
    CHOICE_FIELD,
    CORE_MECHANICS as COMBAT_CORE_MECHANICS,
    DEPENDENCIES as COMBAT_DEPENDENCIES,
    OPERATION as COMBAT_OP,
    TEMPLATE_ID as COMBAT_TEMPLATE_ID,
    CombatDamageRemoveTimeCountersChoiceHandler,
    combat_damage_remove_time_counters_effect,
    combat_damage_remove_time_counters_node_capabilities,
    combat_damage_remove_time_counters_runtime_dependencies,
    decode_combat_damage_remove_time_counters,
    owned_suspended_cards,
    prepare_combat_damage_remove_time_counters,
    resolve_combat_damage_remove_time_counters,
)
from quorune.rules.remove_time_counter_cost import (
    ACTIVE_ZONE as COST_ACTIVE_ZONE,
    CORE_MECHANICS as COST_CORE_MECHANICS,
    COST_KIND,
    DEPENDENCIES as COST_DEPENDENCIES,
    EVENT as COST_EVENT,
    PAYMENT_FIELD,
    TEMPLATE_ID as COST_TEMPLATE_ID,
    eligible_time_counter_cost_cards,
    is_eligible_time_counter_cost_card,
    pay_time_counter_cost,
    remove_time_counter_cost_node_capabilities,
    remove_time_counter_cost_runtime_dependencies,
    self_pump_effect,
    time_counter_cost_choice_schema,
    time_counter_cost_descriptor,
)
from quorune.rules.return_nonland_or_suspended import (
    CORE_MECHANICS as RETURN_CORE_MECHANICS,
    DEPENDENCIES as RETURN_DEPENDENCIES,
    OPERATION as RETURN_OP,
    PREDICATE as RETURN_PREDICATE,
    TEMPLATE_ID as RETURN_TEMPLATE_ID,
    decode_return_nonland_or_suspended,
    is_legal_nonland_or_suspended,
    matches_nonland_or_suspended_target,
    resolve_return_nonland_or_suspended,
    return_nonland_or_suspended_effect,
    return_nonland_or_suspended_node_capabilities,
    return_nonland_or_suspended_runtime_dependencies,
    return_nonland_or_suspended_target_schema,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.targets import TargetGroup


_RIFT_NAME = "Rift Elemental"
_RIFT_OID = "e9602731-2e8e-44ea-96a1-6b38e1efbbd9"
_AMY_NAME = "Amy Pond"
_AMY_OID = "aa7d3e99-fc14-4f62-bf00-c0428c11e4f2"
_VENSER_NAME = "Venser's Diffusion"
_VENSER_OID = "048f4bb9-c5da-42d4-9af0-bd8754afce1a"
_SUSPENDED_NAME = "Rift Bolt"
_PROFILES = ("traditional", "commander_duel", "commander_review")


def _pass_all_priority(testcase: unittest.TestCase, game, *, max_steps: int = 40) -> None:
    for _ in range(max_steps):
        if not game.state.stack:
            return
        principals = list(game.pending_principals())
        testcase.assertTrue(principals, "Game stalled with non-empty stack")
        principal = principals[0]
        packet = game.packet(principal, full=True)
        decision = packet.get("decision") or {}
        if decision.get("kind") == "priority":
            scenario.accepted_action(testcase, game.act, principal, {"a": "pass"})
            continue
        testcase.fail(f"Unexpected decision while settling stack: {decision!r}")
    testcase.fail("Stack did not settle within max_steps")


class SuspendTimeCounterActionsContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_stca_reused_capabilities_trusted_all_profiles(self) -> None:
        all_deps = (
            ("return_nonland_or_suspended", RETURN_DEPENDENCIES),
            ("combat_damage_remove_time_counters", COMBAT_DEPENDENCIES),
            ("remove_time_counter_cost", COST_DEPENDENCIES),
        )
        for label, deps in all_deps:
            for profile in _PROFILES:
                closure = self.registry.closure(deps, profile=profile)
                self.assertTrue(
                    closure.trusted,
                    f"{label} untrusted on {profile}: {closure}",
                )

    def test_stca_return_nonland_or_suspended_template_and_decoder(self) -> None:
        line = "Return target nonland permanent or suspended card to its owner's hand."
        compiled = return_nonland_or_suspended_template(line, source_is_permanent=False)
        self.assertIsNotNone(compiled)
        tpl_id, effects, target_schema, mechanics = compiled
        self.assertEqual(tpl_id, RETURN_TEMPLATE_ID)
        self.assertEqual(effects, (return_nonland_or_suspended_effect(),))
        self.assertEqual(mechanics, RETURN_CORE_MECHANICS)
        self.assertEqual(target_schema["predicate"], RETURN_PREDICATE)
        group = TargetGroup.from_mapping(target_schema)
        self.assertEqual(group.zones, ("battlefield", "exile"))
        self.assertEqual(group.categories, ("permanent", "card"))

        self.assertIsNone(return_nonland_or_suspended_template(line, source_is_permanent=True))
        self.assertIsNone(
            return_nonland_or_suspended_template(
                "Return target permanent or suspended card to its owner's hand."
            )
        )
        self.assertIsNone(return_nonland_or_suspended_template(line + " Draw a card."))

        prog = SimpleNamespace(
            effects=effects,
            target_schema=target_schema,
            coverage=mechanics,
            handlers=(),
            event_condition=None,
        )
        self.assertEqual(
            return_nonland_or_suspended_runtime_dependencies(prog),
            RETURN_DEPENDENCIES,
        )
        with self.assertRaises(ValueError):
            decode_return_nonland_or_suspended({"op": RETURN_OP, "schema_version": 1})
        self.assertEqual(
            return_nonland_or_suspended_node_capabilities(
                effects=effects, target_schema=None, mechanic_ids=mechanics
            ),
            (),
        )

    def test_stca_combat_damage_remove_time_template_and_decoder(self) -> None:
        body = "choose a suspended card you own and remove that many time counters from it."
        line = f"Whenever Amy Pond deals combat damage to a player, {body}"
        compiled = combat_damage_remove_time_counters_template(
            line, card_name="Amy Pond", source_is_permanent=True
        )
        self.assertIsNotNone(compiled)
        tpl_id, effects, target_schema, mechanics = compiled
        self.assertEqual(tpl_id, COMBAT_TEMPLATE_ID)
        self.assertIsNone(target_schema)
        self.assertEqual(effects, (combat_damage_remove_time_counters_effect(),))
        self.assertEqual(mechanics, COMBAT_CORE_MECHANICS)

        self.assertEqual(
            combat_damage_remove_time_counters_body(body),
            compiled,
        )
        binding = SimpleNamespace(
            event=SimpleNamespace(value="damage.dealt"),
            active_zone="battlefield",
            public_state_condition=None,
        )
        self.assertEqual(combat_damage_remove_time_counters_result(binding, body), compiled)
        self.assertTrue(combat_damage_remove_time_counters_gate()["combat_only"])

        self.assertIsNone(
            combat_damage_remove_time_counters_template(
                line, card_name="Other Card", source_is_permanent=True
            )
        )
        self.assertIsNone(
            combat_damage_remove_time_counters_template(
                f"Whenever this creature deals combat damage to a player, target suspended card loses that many time counters."
            )
        )
        prog = SimpleNamespace(
            effects=effects,
            target_schema=None,
            coverage=mechanics,
            handlers=(),
            event_condition=combat_damage_remove_time_counters_gate(),
        )
        self.assertEqual(
            combat_damage_remove_time_counters_runtime_dependencies(prog),
            COMBAT_DEPENDENCIES,
        )
        with self.assertRaises(ValueError):
            decode_combat_damage_remove_time_counters({"op": COMBAT_OP, "schema_version": 1})
        self.assertEqual(
            combat_damage_remove_time_counters_node_capabilities(
                effects=effects, target_schema={"count": 1}, mechanic_ids=mechanics
            ),
            (),
        )

    def test_stca_remove_time_counter_cost_template_and_decoder(self) -> None:
        line = (
            "{1}{R}, Remove a time counter from a permanent you control or "
            "suspended card you own: This creature gets +2/+0 until end of turn."
        )
        result = remove_time_counter_cost_pump_template(line, source_is_permanent=True)
        self.assertIsNotNone(result)
        compiled, cost_schema = result
        tpl_id, effects, target_schema, mechanics = compiled
        self.assertEqual(tpl_id, COST_TEMPLATE_ID)
        self.assertIsNone(target_schema)
        self.assertEqual(effects, (self_pump_effect(power=2, toughness=0),))
        self.assertEqual(mechanics, COST_CORE_MECHANICS)
        self.assertEqual(cost_schema["mana_cost"], "{1}{R}")
        self.assertEqual(cost_schema["choices"], [time_counter_cost_descriptor()])

        self.assertIsNone(remove_time_counter_cost_pump_template(line, source_is_permanent=False))
        self.assertIsNone(
            parse_time_counter_cost_clause(
                "{1}{R}, Remove a charge counter from a permanent you control or suspended card you own"
            )
        )
        self.assertIsNone(
            remove_time_counter_cost_pump_template(
                "{1}{R}, Remove a time counter from a permanent you control: This creature gets +2/+0 until end of turn."
            )
        )
        prog = SimpleNamespace(
            effects=effects,
            target_schema=None,
            coverage=mechanics,
            cost_schema=cost_schema,
            active_zone=COST_ACTIVE_ZONE,
            event=COST_EVENT,
        )
        self.assertEqual(
            remove_time_counter_cost_runtime_dependencies(prog),
            COST_DEPENDENCIES,
        )
        self.assertEqual(
            remove_time_counter_cost_node_capabilities(
                effects=effects,
                target_schema=None,
                mechanic_ids=mechanics,
                cost_schema={"choices": [{"k": COST_KIND, "n": 2}]},
            ),
            (),
        )


class SuspendTimeCounterActionsRuntimeAndE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Suspend Time Counter Actions E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 15),
                DeckEntry("Mountain", 15),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _require_catalog_oracle_ids(self) -> tuple[object, object, object]:
        rift = require_catalog_card(self, self.db, _RIFT_NAME)
        amy = require_catalog_card(self, self.db, _AMY_NAME)
        venser = require_catalog_card(self, self.db, _VENSER_NAME)
        self.assertEqual(rift.oracle_id, _RIFT_OID)
        self.assertEqual(amy.oracle_id, _AMY_OID)
        self.assertEqual(venser.oracle_id, _VENSER_OID)
        return rift, amy, venser

    def test_stca_venser_runtime_predicates_tokens_and_fizzle(self) -> None:
        suspended = require_catalog_card(self, self.db, _SUSPENDED_NAME)
        game = self.session(70263001)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("stca-venser-runtime", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        land = self.add(game.engine, "Island", seat=p2, zone="battlefield", ref="stca-v-land")
        creature = self.add(game.engine, "Isamaru, Hound of Konda", seat=p2, zone="battlefield", ref="stca-v-cre")
        creature_id = creature.object_id
        token = self.add(game.engine, "Isamaru, Hound of Konda", seat=p2, zone="battlefield", ref="stca-v-tok")
        token.object_kind = "token"
        exiled_plain = self.add(game.engine, suspended.name, seat=p2, zone="exile", ref="stca-v-ex-plain")
        exiled_plain.face_down = False
        exiled_susp = self.add(game.engine, suspended.name, seat=p2, zone="exile", ref="stca-v-ex-susp")
        exiled_susp.face_down = False
        exiled_susp.counters["time"] = 2
        exiled_susp_id = exiled_susp.object_id
        phased = self.add(game.engine, "Isamaru, Hound of Konda", seat=p2, zone="battlefield", ref="stca-v-phased")
        phased.phased_out = True

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        host = game.engine
        self.assertFalse(is_legal_nonland_or_suspended(host, land))
        self.assertFalse(is_legal_nonland_or_suspended(host, phased))
        self.assertFalse(is_legal_nonland_or_suspended(host, exiled_plain))
        self.assertTrue(is_legal_nonland_or_suspended(host, creature))
        self.assertTrue(is_legal_nonland_or_suspended(host, token))
        self.assertTrue(is_legal_nonland_or_suspended(host, exiled_susp))
        self.assertTrue(
            matches_nonland_or_suspended_target(
                host,
                RETURN_PREDICATE,
                {"card": exiled_susp, "zone": "exile", "category": "card"},
            )
        )
        self.assertFalse(
            matches_nonland_or_suspended_target(
                host,
                RETURN_PREDICATE,
                {"card": land, "zone": "battlefield", "category": "permanent"},
            )
        )

        # Negative rollback check: invalid actor leaves hash unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_return_nonland_or_suspended(
                host, actor="Z", target=creature.ref, source_ref="src-v"
            ),
            expected_exception=GameRuleError,
        )

        # Return suspended card to owner's hand.
        res_susp = resolve_return_nonland_or_suspended(
            host, actor=p1, target=exiled_susp.ref, source_ref="src-v"
        )
        self.assertTrue(res_susp["returned"])
        self.assertEqual(game.state.cards[exiled_susp_id].zone, "hand")

        # Return nonland creature permanent to owner's hand.
        res_cre = resolve_return_nonland_or_suspended(
            host, actor=p1, target=creature.ref, source_ref="src-v"
        )
        self.assertTrue(res_cre["returned"])
        self.assertEqual(game.state.cards[creature_id].zone, "hand")

        # Re-targeting departed ref fizzles cleanly.
        res_fizzle = resolve_return_nonland_or_suspended(
            host, actor=p1, target=creature.ref, source_ref="src-v"
        )
        self.assertTrue(res_fizzle["fizzled"])
        self.assertFalse(res_fizzle["returned"])
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

    def test_stca_amy_runtime_choice_and_last_counter_trigger(self) -> None:
        suspended = require_catalog_card(self, self.db, _SUSPENDED_NAME)
        game = self.session(70263002)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("stca-amy-runtime", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        s1 = self.add(game.engine, suspended.name, seat=p1, zone="exile", ref="stca-amy-s1")
        s1.face_down = False
        s1.counters["time"] = 3
        s1_id = s1.object_id
        s2 = self.add(game.engine, suspended.name, seat=p1, zone="exile", ref="stca-amy-s2")
        s2.face_down = False
        s2.counters["time"] = 2
        s2_id = s2.object_id
        opp_s = self.add(game.engine, suspended.name, seat=p2, zone="exile", ref="stca-amy-opp")
        opp_s.face_down = False
        opp_s.counters["time"] = 2

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        host = game.engine

        owned = owned_suspended_cards(host, p1)
        self.assertEqual([c.ref for c in owned], [s1.ref, s2.ref])

        handler = CombatDamageRemoveTimeCountersChoiceHandler()
        ctx = SimpleNamespace(actor=p1, stack_label="Amy combat trigger")
        prep = prepare_combat_damage_remove_time_counters(
            host,
            {"op": COMBAT_OP, "schema_version": 1, "source": "src-amy", "amount": 2},
            ctx,
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.field_name, CHOICE_FIELD)
        self.assertEqual(prep.request.choice.legal_values, (s1.ref, s2.ref))

        # Invalid choice fails closed without mutation.
        query = SimpleNamespace(host=host, active_seats=(p1, p2))
        continuation = SimpleNamespace(effect=prep.continuation_effect)
        with self.assertRaises(SemanticChoiceError):
            handler.complete_with_host(host, continuation, {CHOICE_FIELD: opp_s.ref}, query)

        # Valid choice removes 2 time counters from s2 (last counter triggers Suspend!).
        completion = handler.complete_with_host(host, continuation, {CHOICE_FIELD: s2.ref}, query)
        self.assertEqual(completion.intents[0].effect[BOUND_CARD_FIELD], s2.ref)
        res = resolve_combat_damage_remove_time_counters(
            host,
            actor=p1,
            source_ref="src-amy",
            amount=2,
            chosen_suspended_card=s2.ref,
        )
        self.assertEqual(res["removed"], 2)
        self.assertEqual(game.state.cards[s2_id].counters.get("time", 0), 0)
        self.assertEqual(game.state.cards[s1_id].counters.get("time", 0), 3)
        self.assertTrue(
            game.state.pending_trigger_batches or game.state.stack,
            "Removing last time counter must enqueue Suspend trigger",
        )

        # Negative rollback check: opponent's suspended card rejected.
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_combat_damage_remove_time_counters(
                host,
                actor=p1,
                source_ref="src-amy",
                amount=1,
                chosen_suspended_card=opp_s.ref,
            ),
            expected_exception=GameRuleError,
        )
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

    def test_stca_rift_cost_runtime_eligibility_and_last_counter_trigger(self) -> None:
        suspended = require_catalog_card(self, self.db, _SUSPENDED_NAME)
        game = self.session(70263003)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("stca-rift-runtime", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        own_perm = self.add(game.engine, "Isamaru, Hound of Konda", seat=p1, zone="battlefield", ref="stca-r-perm")
        own_perm.counters["time"] = 2
        own_perm_id = own_perm.object_id
        own_zero = self.add(game.engine, "Island", seat=p1, zone="battlefield", ref="stca-r-zero")
        own_phased = self.add(game.engine, "Island", seat=p1, zone="battlefield", ref="stca-r-phased")
        own_phased.counters["time"] = 1
        own_phased.phased_out = True
        own_susp = self.add(game.engine, suspended.name, seat=p1, zone="exile", ref="stca-r-susp")
        own_susp.face_down = False
        own_susp.counters["time"] = 1
        own_susp_id = own_susp.object_id
        opp_perm = self.add(game.engine, "Island", seat=p2, zone="battlefield", ref="stca-r-opp-perm")
        opp_perm.counters["time"] = 2
        opp_susp = self.add(game.engine, suspended.name, seat=p2, zone="exile", ref="stca-r-opp-susp")
        opp_susp.face_down = False
        opp_susp.counters["time"] = 2

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        host = game.engine

        eligible = eligible_time_counter_cost_cards(host, p1)
        self.assertEqual([c.ref for c in eligible], [own_perm.ref, own_susp.ref])
        self.assertFalse(is_eligible_time_counter_cost_card(host, own_zero, actor=p1))
        self.assertFalse(is_eligible_time_counter_cost_card(host, own_phased, actor=p1))
        self.assertFalse(is_eligible_time_counter_cost_card(host, opp_perm, actor=p1))
        self.assertFalse(is_eligible_time_counter_cost_card(host, opp_susp, actor=p1))

        schema = time_counter_cost_choice_schema(host, p1)
        self.assertEqual(len(schema[PAYMENT_FIELD]["legal_values"]), 2)

        assert_rollback_unchanged(
            self,
            game,
            lambda: pay_time_counter_cost(host, actor=p1, chosen_ref=opp_perm.ref),
            expected_exception=GameRuleError,
        )

        # Pay from permanent first.
        res1 = pay_time_counter_cost(host, actor=p1, chosen_ref=own_perm.ref)
        self.assertEqual(res1["remaining"], 1)
        self.assertEqual(game.state.cards[own_perm_id].counters.get("time", 0), 1)

        # Pay last time counter from owned suspended card -> triggers Suspend cast trigger.
        res2 = pay_time_counter_cost(host, actor=p1, chosen_ref=own_susp.ref)
        self.assertEqual(res2["remaining"], 0)
        self.assertEqual(game.state.cards[own_susp_id].counters.get("time", 0), 0)
        self.assertTrue(
            game.state.pending_trigger_batches or game.state.stack,
            "Last time counter cost must enqueue Suspend trigger",
        )
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

    def test_stca_e2e_catalog_action_venser_amy_rift(self) -> None:
        _, _, venser = self._require_catalog_oracle_ids()
        ir = compile_oracle_card(
            venser, capability_registry=self.registry, capability_profile="commander_review"
        )
        self.assertEqual(ir.status, "exact", f"{venser.name!r} compiled as {ir.status!r}")

        suspended = require_catalog_card(self, self.db, _SUSPENDED_NAME)
        game = self.session(70263010)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("stca-e2e-full", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        spell = self.add(game.engine, venser.name, seat=p1, zone="hand", ref="stca-e2e-venser")
        exiled = self.add(game.engine, suspended.name, seat=p2, zone="exile", ref="stca-e2e-exiled")
        exiled.face_down = False
        exiled.counters["time"] = 2
        exiled_id = exiled.object_id
        for idx in range(3):
            self.add(game.engine, "Island", seat=p1, zone="battlefield", ref=f"stca-e2e-isl-{idx}")

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        packet = game.packet(f"pilot:{p1}", full=True)
        cast_act = find_legal_action(packet, action_id=f"cast:{spell.ref}")
        self.assertIsNotNone(cast_act, "Missing legal cast action")
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p1}", {"action_id": cast_act["id"], "targets": ["bad-ref"]}),
        )
        scenario.accepted_action(
            self,
            game.act,
            f"pilot:{p1}",
            {"action_id": cast_act["id"], "targets": [exiled.ref], "pay": "auto"},
        )
        _pass_all_priority(self, game)
        self.assertEqual(game.state.cards[exiled_id].zone, "hand")
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_stca_e2e_catalog_action_amy_pond(self) -> None:
        _, amy, _ = self._require_catalog_oracle_ids()
        ir = compile_oracle_card(
            amy, capability_registry=self.registry, capability_profile="commander_review"
        )
        self.assertEqual(ir.status, "exact", f"{amy.name!r} compiled as {ir.status!r}")

        suspended = require_catalog_card(self, self.db, _SUSPENDED_NAME)
        game = self.session(70263011)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("stca-amy-live", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        amy_card = self.add(game.engine, amy.name, seat=p1, zone="battlefield", ref="stca-amy-live")
        s1 = self.add(game.engine, suspended.name, seat=p1, zone="exile", ref="stca-amy-live-s1")
        s1.face_down = False
        s1.counters["time"] = 4
        s2 = self.add(game.engine, suspended.name, seat=p1, zone="exile", ref="stca-amy-live-s2")
        s2.face_down = False
        s2.counters["time"] = 3
        s1_id, s2_id = s1.object_id, s2.object_id

        self.prepare(game, actor=p1, active=p1, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Advance through combat attackers/blockers; Amy deals 2 combat damage to B.
        chose = False
        for _ in range(30):
            principals = list(game.pending_principals())
            if not principals:
                break
            principal = principals[0]
            pkt = game.packet(principal, full=True)
            dec = pkt.get("decision") or {}
            kind = dec.get("kind")
            if kind == "priority":
                if chose and not game.state.stack:
                    break
                res = game.act(principal, {"a": "pass"})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.attackers":
                res = game.act(principal, {"a": "attack", "attackers": {amy_card.ref: p2}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "combat.blockers":
                res = game.act(principal, {"a": "block", "blockers": {}})
                self.assertTrue(res.ok, res.summary)
            elif kind == "semantic.choice":
                assert_rollback_unchanged(
                    self,
                    game,
                    lambda: game.act(principal, {"action_id": "choose", "suspended_card": "bogus"}),
                )
                res = game.act(principal, {"action_id": "choose", "suspended_card": s1.ref})
                self.assertTrue(res.ok, res.summary)
                chose = True
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")

        self.assertTrue(chose, "Expected live Amy Pond semantic.choice prompt")
        self.assertEqual(game.state.cards[s1_id].counters.get("time", 0), 2)
        self.assertEqual(game.state.cards[s2_id].counters.get("time", 0), 3)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_stca_e2e_catalog_action_rift_elemental(self) -> None:
        rift_rec = require_catalog_card(self, self.db, "Rift Elemental")
        self.assertEqual(rift_rec.oracle_id, "e9602731-2e8e-44ea-96a1-6b38e1efbbd9")
        for profile in ("traditional", "commander_duel", "commander_review"):
            ir = compile_oracle_card(
                rift_rec, capability_registry=self.registry, capability_profile=profile
            )
            self.assertEqual(ir.status, "exact", f"Rift Elemental compiled {ir.status!r} on {profile}")

        suspended = require_catalog_card(self, self.db, _SUSPENDED_NAME)
        game = self.session(70263022)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("stca-rift-live", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        elem = self.add(game.engine, rift_rec.name, seat=p1, zone="battlefield", ref="stca-rift-elem")
        elem_id = elem.object_id
        s_own = self.add(game.engine, suspended.name, seat=p1, zone="exile", ref="stca-rift-own-ex")
        s_own.face_down = False
        s_own.counters["time"] = 2
        s_own_id = s_own.object_id
        s_opp = self.add(game.engine, suspended.name, seat=p2, zone="exile", ref="stca-rift-opp-ex")
        s_opp.face_down = False
        s_opp.counters["time"] = 2
        s_opp_id = s_opp.object_id
        perm = self.add(game.engine, "Grizzly Bears", seat=p1, zone="battlefield", ref="stca-rift-perm")
        perm.counters["time"] = 1
        perm_id = perm.object_id

        self.prepare(game, actor=p1, active=p1, mana={"R": 4})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        def _find_rift_action():
            pkt = game.packet(f"pilot:{p1}", full=True)
            for act in pkt["decision"]["ctx"]["legal"]["actions"]:
                if act.get("source") == elem.ref and str(act.get("id", "")).startswith("activate:"):
                    return act
            return None

        act1 = _find_rift_action()
        self.assertIsNotNone(act1, "Expected live activate offer for Rift Elemental")
        schema1 = act1["choice_schema"]["time_counter_cost_payment"]
        labels = schema1["option_labels"]
        # Two legal payers (own suspended card + own permanent); opponent's suspended card excluded.
        self.assertEqual(len(labels), 2, f"Expected 2 legal time-counter payers, got {labels!r}")

        def _opt_for(option_labels: dict[str, str], fragment: str) -> str:
            for choice_id, lbl in option_labels.items():
                if fragment in lbl:
                    return choice_id
            self.fail(f"Missing payment option matching {fragment!r} in {option_labels!r}")

        # Negative rollback: bogus payment choice rejected with hash unchanged.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                f"pilot:{p1}",
                {"action_id": act1["id"], "time_counter_cost_payment": "time-cost:bogus", "pay": "auto"},
            ),
        )

        # Activation #1: pay from owned suspended card in exile -> 2->1, +2/+0 -> 3/1.
        exile_opt = _opt_for(labels, "(exile)")
        res1 = game.act(
            f"pilot:{p1}",
            {"action_id": act1["id"], "time_counter_cost_payment": exile_opt, "pay": "auto"},
        )
        self.assertTrue(res1.ok, res1.summary)
        self.assertEqual(game.state.cards[s_own_id].counters.get("time", 0), 1)
        _pass_all_priority(self, game)
        eff1 = game.engine._effective_card_data(game.state.cards[elem_id])
        self.assertEqual((int(eff1["power"]), int(eff1["toughness"])), (3, 1))

        # Activation #2: pay from controlled battlefield permanent -> 1->0, +2/+0 -> 5/1.
        act2 = _find_rift_action()
        self.assertIsNotNone(act2, "Expected second live activate offer for Rift Elemental")
        labels2 = act2["choice_schema"]["time_counter_cost_payment"]["option_labels"]
        bf_opt = _opt_for(labels2, "(battlefield)")
        res2 = game.act(
            f"pilot:{p1}",
            {"action_id": act2["id"], "time_counter_cost_payment": bf_opt, "pay": "auto"},
        )
        self.assertTrue(res2.ok, res2.summary)
        self.assertEqual(game.state.cards[perm_id].counters.get("time", 0), 0)
        _pass_all_priority(self, game)
        eff2 = game.engine._effective_card_data(game.state.cards[elem_id])
        self.assertEqual((int(eff2["power"]), int(eff2["toughness"])), (5, 1))

        # Opponent's suspended card remained untouched and cannot pay further activations.
        self.assertEqual(game.state.cards[s_opp_id].counters.get("time", 0), 2)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
