"""P1-4 multi-residual card tests: Chandra, Awakened Inferno; Plunge into Darkness; Balor; Wand of Wonder."""

from __future__ import annotations
import scenario_protocol_fixture as scenario

import json
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.damage_death_exile_model import DAMAGE_DEATH_EXILE_FIELD, DamageDeathExileScope, ResolvedDamageDeathExile
from quorune.deck import DeckDefinition, DeckEntry
from quorune.emblem_program_model import (
    EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_CAPABILITY,
    EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.balor import (
    CAPABILITY as BALOR_CAP,
    MARKER_FIELD as BALOR_MARKER,
    MODE_2_OPERATION as BALOR_MODE2_OP,
    execute_balor_mode,
    execute_balor_mode_1,
    execute_balor_mode_2,
    execute_balor_mode_3,
    nontoken_artifacts_for,
    validate_mode_targets,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.rules.loyalty_damage import (
    LOYALTY_X_DEATH_EXILE_CAPABILITY,
    bind_loyalty_x_death_exile_damage,
    loyalty_x_death_exile_instruction,
)
from quorune.rules.plunge_into_darkness import (
    CAPABILITY as PLUNGE_CAP,
    PAY_LOOK_OPERATION,
    SAC_GAIN_OPERATION,
    entwine_cost,
    execute_plunge_pay_life_and_reveal,
    execute_plunge_pick_and_exile,
    execute_plunge_sacrifice,
    validate_life_payment_amount,
    validate_look_pick,
    validate_sacrifice_selection,
)
from quorune.rules.wand_of_wonder import (
    CAPABILITY as WOW_CAP,
    d20_cast_limit,
    effect_spec as wow_effect_spec,
    exile_until_instant_or_sorcery_per_opponent,
    execute_wand_of_wonder,
    validate_free_cast_selection,
)
from quorune.semantic_choices.balor import BalorArtifactSacrificeChoiceHandler
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_choices.plunge_into_darkness import (
    PlungePayLifeChoiceHandler,
    PlungeSacrificeChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.emblem_creation import CreateCompiledEmblemHandler
from quorune.semantic_runtime.stack_instruction_preparation import _prepare_source_bound_effect
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown
from capability_registry_support import registry_excluding_caps
from session_fixture_support import register_exact_card_programs
from engine_card_fixture_support import place_zone_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


PINNED_DB = resolve_pinned_card_db()
def _registry_without(*cap_ids: str) -> CapabilityRegistry:
    return registry_excluding_caps(*cap_ids, use_default_fingerprint=True)


def _cont(handler, eff):
    return SemanticChoiceContinuation(
        handler_id=handler.handler_id,
        handler_version=1,
        stack_ref="S:P14",
        effect=eff,
        remaining=(),
        destination=None,
        note="P1-4",
        semantic_frame=SemanticChoiceFrame(
            semantic_program_id="prog:p14",
            semantic_program_version=1,
            stack_object="S:P14",
            instruction_pointer=0,
            controller="A",
        ),
    )


def _ctx(actor: str, query, *, stack_controller: str = "A") -> SemanticChoiceContext:
    from runtime_assertion_support import make_semantic_choice_context

    return make_semantic_choice_context(
        actor, query, stack_ref="S:P14", stack_controller=stack_controller,
        stack_label="P1-4 Test", semantic_program_id="prog:p14",
    )


class PlungeNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Entwine", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_entwine_authority_and_exact_mode_price(self):
        from dataclasses import replace
        from quorune.preflight import semantic_preflight
        from quorune.rules.plunge_into_darkness import program_dependencies, target_schema
        from quorune.semantics import SemanticRegistry

        name = "Plunge into Darkness"
        reg = SemanticRegistry()
        row, = semantic_preflight(self.db, DeckDefinition(name, [DeckEntry(name)], []), registry=reg,
                                  collect_source_diagnostics=True, capability_profile="commander_review")["cards"]
        self.assertEqual(("fully_playable", []), (row["status"], row["unresolved"]), row)
        program, = reg.programs_for_oracle(self.db.lookup(name).oracle_id)
        self.assertIn(PLUNGE_CAP, program_dependencies(program))
        changed = target_schema()
        changed["modes"]["mode_1"]["effects"][0]["life_per_creature"] = 4
        for mutation in ({"cost_schema": None}, {"target_schema": changed}):
            with self.assertRaises(ValueError):
                program_dependencies(replace(program, **mutation))
        self.assert_shared_capability_required(self.db.lookup(name).oracle_id, "effect.pay_any_life_look_pick_exile_rest")

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + actor, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_modes_order_payment_private_look_and_replay(self):
        # Entwine selects modes during casting. All other decisions occur in printed order at resolution.
        for modes in (["mode_1"], ["mode_2"], ["mode_1", "mode_2"]):
            with self.subTest(modes=modes):
                game = self.session(6081201)
                spell = self.add(game.engine, "Plunge into Darkness", zone="hand")
                bodies = [self.add(game.engine, n) for n in ("Grizzly Bears", "Ornithopter")]
                foreign = self.add(game.engine, "Goblin Piker", seat="C")
                hidden = [self.add(game.engine, n, zone="library", ref=f"looked-{index}")
                          for index, n in enumerate(("Shivan Dragon", "Lightning Bolt", "Memnite"))]
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 1, "B": 2})
                self.priority(game, "A")
                action = self.action(game, "A", spell)
                life = game.state.players["A"].life
                command = {"action_id": action["id"], "modes": modes, "targets": [], "pay": "auto"}
                self.reject(game, "B", command)
                self.reject(game, "A", {**command, "modes": ["mode_2", "mode_2"]})
                if len(modes) == 2:
                    self.reject(game, "A", {**command, "pay": "manual", "payment": {"C": 1, "B": 1}})
                result = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(life, game.state.players["A"].life)
                self.assertEqual(2 - len(modes), game.state.players["A"].mana_pool["B"])
                game = self.replay(game, load=True)
                if "mode_1" in modes:
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    self.reject(game, "A", {"action_id": "choose", "sacrifice": [foreign.ref]})
                    result = game.act("pilot:A", {"action_id": "choose", "sacrifice": [c.ref for c in bodies]})
                    self.assertTrue(result.ok, result.summary)
                    life += 6
                pending = self.resolve(game)
                self.assertEqual(life, game.state.players["A"].life)
                for body in bodies:
                    self.assertEqual("graveyard" if "mode_1" in modes else "battlefield",
                                     game.state.cards[body.object_id].zone)
                if "mode_2" in modes:
                    self.assertEqual("semantic.choice", pending.kind)
                    self.reject(game, "A", {"action_id": "choose", "life_payment": life + 1})
                    result = game.act("pilot:A", {"action_id": "choose", "life_payment": 3})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    life -= 3
                    self.assertEqual(life, game.state.players["A"].life)
                    game = self.replay(game, load=True)
                    for principal in ("pilot:A", "pilot:B", "spectator"):
                        view = json.dumps(game.packet(principal, full=True))
                        for card in hidden:
                            self.assertEqual(principal == "pilot:A", card.ref in view)
                    self.reject(game, "A", {"action_id": "choose", "keep": foreign.ref})
                    choose = {"action_id": "choose", "keep": hidden[1].ref}
                    self.reject(game, "B", choose)
                    result = scenario.accepted_action(self, game.act, "pilot:A", choose)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(["exile", "hand", "exile"], [game.state.cards[c.object_id].zone for c in hidden])
                    self.assertNotIn(hidden[1].ref, json.dumps(game.packet("spectator", full=True)))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.replay(game, load=True)


class P1FourMultiResidualTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.pinned_db = cls.db
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.choice_registry = default_semantic_choice_registry()
        cls.deck = DeckDefinition("P14", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Plains", 59),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _register_card(self, engine, name: str):
        return register_exact_card_programs(self.pinned_db, engine.semantics, self.pinned_db.lookup(name, fuzzy=False), capability_registry=self.registry)

    def _place_card(self, engine, name: str, *, seat: str, zone: str, ref: str, is_token: bool = False) -> CardInstance:
        row = self.pinned_db.lookup(name, fuzzy=False)
        card = CardInstance(
            object_id="fixture:" + ref,
            ref=ref,
            oracle_id=row.oracle_id,
            printed_name=row.name,
            owner=seat,
            controller=seat,
            zone=zone,
            is_token=is_token,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
            revealed_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
        )
        return place_zone_card(engine.state, card, seat=seat, if_present=True)

    # ------------------------------------------------------------------
    # Compilation & fail-closed capability checks
    # ------------------------------------------------------------------

    def test_all_four_fail_closed_without_fragment_and_compile_exact_with_fragment(self):
        cases = (
            ("Chandra, Awakened Inferno", LOYALTY_X_DEATH_EXILE_CAPABILITY, True),
            ("Plunge into Darkness", PLUNGE_CAP, True),
            ("Balor", BALOR_CAP, True),
            ("Wand of Wonder", WOW_CAP, True),
        )
        for name, cap_id, check_blocker in cases:
            expected_blocker = "capability:missing:" + cap_id
            with self.subTest(card=name, blocker=expected_blocker):
                rec = self.pinned_db.lookup(name, fuzzy=False)
                denied = compile_oracle_card(
                    rec, capability_registry=_registry_without(cap_id), capability_profile="commander_review",
                )
                self.assertNotEqual("exact", denied.status)
                if check_blocker:
                    self.assertIn(
                        expected_blocker,
                        [b for r in denied.material_residuals for b in r.blockers],
                    )
                exact = compile_oracle_card(
                    rec, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", exact.status, exact.material_residuals)
                self.assertEqual((), exact.material_residuals)

        # Verify Chandra's +2 emblem specifically fails closed when its capability is absent.
        rec = self.pinned_db.lookup("Chandra, Awakened Inferno", fuzzy=False)
        denied_ch = compile_oracle_card(
            rec,
            capability_registry=_registry_without(EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_CAPABILITY),
            capability_profile="commander_review",
        )
        self.assertTrue(
            any("emblem" in r.text.casefold() for r in denied_ch.material_residuals),
            denied_ch.material_residuals,
        )

    def test_pure_logic_all_four_cards_without_session(self):
        # 1. Chandra +2 lowering & negative self-target rejection.
        rec = self.pinned_db.lookup("Chandra, Awakened Inferno", fuzzy=False)
        ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
        emblem_node = next(n for n in ir.faces[0].nodes if n.template_id == "loyalty-each-opponent-upkeep-damage-emblem-v1")
        raw_effect = dict(emblem_node.effects[0])
        self.assertIn(EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD, raw_effect)
        fake_host = SimpleNamespace(
            state=SimpleNamespace(team_groups=()),
            active_seats=["A", "B", "C", "D"],
        )
        item = StackItem(
            stack_id="ch-p", ref="S:CHP", kind="activated_ability",
            controller="A", label="Chandra +2",
            semantic_key=f"{rec.oracle_id}:activated:front:n2",
            context={"currently_resolving": True},
        )
        handled, bound = _prepare_source_bound_effect(fake_host, item, raw_effect, 0)
        self.assertTrue(handled)
        self.assertEqual(["B", "C", "D"], bound["recipients"])
        fake_query = SimpleNamespace(require_active_seat=lambda s: None if s in ("A", "B", "C", "D") else (_ for _ in ()).throw(ValueError(s)))
        fake_ctx = SimpleNamespace(actor="A", query=fake_query, default_reason="Chandra +2")
        plan = CreateCompiledEmblemHandler().lower(bound, fake_ctx)
        self.assertEqual(("B", "C", "D"), tuple(i.player for i in plan.intents))
        with self.assertRaises(SemanticNodeError):
            CreateCompiledEmblemHandler().lower({**bound, "recipients": ["A"]}, fake_ctx)

        # 2. Chandra -X binder positive, zero, and negative checks.
        instr = loyalty_x_death_exile_instruction()
        pos_item = StackItem(
            stack_id="ch-px", ref="S:CHPX", kind="activated_ability",
            controller="A", label="Chandra -X", targets=["C:BEAR"], x_value=5,
            context={"currently_resolving": True, "targets_revalidated": True},
        )
        bound_x = bind_loyalty_x_death_exile_damage(fake_host, instr, pos_item)
        self.assertEqual(5, bound_x["amount"])
        self.assertEqual(DamageDeathExileScope.DEALT_PERMANENTS.value, bound_x[DAMAGE_DEATH_EXILE_FIELD])
        with self.assertRaises(ValueError):
            bind_loyalty_x_death_exile_damage(
                fake_host, instr,
                StackItem(stack_id="x", ref="S:X", kind="activated_ability", controller="A", label="x",
                          targets=["C:BEAR"], x_value=-1, context={"currently_resolving": True, "targets_revalidated": True}),
            )

        # 3. Plunge into Darkness validators + handlers (sacrifice & pay-life/look/pick/exile).
        self.assertEqual((), validate_sacrifice_selection([], controlled_creatures=["C1"]))
        self.assertEqual(("C1",), validate_sacrifice_selection(["C1"], controlled_creatures=["C1"]))
        with self.assertRaises(ValueError):
            validate_sacrifice_selection(["OPP"], controlled_creatures=["C1"])
        with self.assertRaises(ValueError):
            validate_sacrifice_selection(["C1", "C1"], controlled_creatures=["C1"])
        self.assertEqual(0, validate_life_payment_amount(0, max_payable=10))
        self.assertEqual(7, validate_life_payment_amount(7, max_payable=10))
        with self.assertRaises(ValueError):
            validate_life_payment_amount(11, max_payable=10)
        with self.assertRaises(ValueError):
            validate_life_payment_amount(-1, max_payable=10)
        self.assertEqual("L2", validate_look_pick("L2", cohort_refs=("L1", "L2")))
        with self.assertRaises(ValueError):
            validate_look_pick("L3", cohort_refs=("L1", "L2"))

        pay_h = PlungePayLifeChoiceHandler()
        class _LibQ:
            def player_life_for_payment(self, seat):
                return 20
            def library_refs(self, owner, *, top_first=True):
                return ("TOP1", "TOP2", "TOP3", "TOP4") if top_first else ("TOP4", "TOP3", "TOP2", "TOP1")
        prep_pay = pay_h.prepare({"op": PAY_LOOK_OPERATION, "controller": "A", "stage": "pay_life"}, _ctx("A", _LibQ()))
        from quorune.choice_forms import build_action_form
        payload = prep_pay.request.payload()
        field, = build_action_form(payload["legal_actions"][0], decision_kind="semantic.choice", context=payload)["fields"]
        self.assertEqual(("integer", 0, 20), (field["control"], field["minimum"], field["maximum"]))
        self.assertNotIn("TOP1", str(field))
        comp_pay = pay_h.complete(_cont(pay_h, prep_pay.continuation_effect), {"life_payment": 3}, _LibQ())
        from quorune.semantic_runtime.intents import (
            MoveObjectsSimultaneouslyIntent, PayLifeIntent, RevealLibraryCardsIntent, ZoneMoveIntent,
        )
        payment, = comp_pay.intents
        self.assertIsInstance(payment, PayLifeIntent)
        self.assertEqual(("A", "A", 3), (payment.actor, payment.player, payment.amount))
        pick, = comp_pay.prepend_effects
        self.assertEqual(("pick", 3), (pick["stage"], pick["life_paid"]))
        top = ("TOP1", "TOP2", "TOP3")
        self.assertEqual(top, tuple(pick["cohort"]))
        prep_pick = pay_h.prepare(pick, _ctx("A", _LibQ()))
        look, = prep_pick.preparation_intents
        self.assertIsInstance(look, RevealLibraryCardsIntent)
        self.assertEqual(("A", "A", top, False), (look.player, look.viewer, look.refs_top_first, look.public))
        self.assertNotIn("cohort", dict(prep_pick.request.public_context))
        self.assertEqual(3, prep_pick.request.public_context["looked_count"])
        comp_pick = pay_h.complete(_cont(pay_h, prep_pick.continuation_effect), {"keep": "TOP2"}, _LibQ())
        keep, exile = comp_pick.intents
        self.assertIsInstance(keep, ZoneMoveIntent)
        self.assertEqual(("TOP2", "hand", True), (keep.object_ref, keep.destination, keep.owned_only))
        self.assertIsInstance(exile, MoveObjectsSimultaneouslyIntent)
        self.assertEqual((("TOP1", "TOP3"), "exile", True), (exile.object_refs, exile.destination, exile.owned_only))
        self.assertEqual((), comp_pick.prepend_effects)

        # 4. Balor distinct-opponent validation + mode 2 token exclusion.
        ordered = validate_mode_targets(fake_host, "A", ["mode_3", "mode_1"], {"mode_3": "C", "mode_1": "B"})
        self.assertEqual((("mode_1", "B"), ("mode_3", "C")), ordered)
        with self.assertRaises(ValueError):
            validate_mode_targets(fake_host, "A", ["mode_1", "mode_2"], {"mode_1": "B", "mode_2": "B"})
        bal_h = BalorArtifactSacrificeChoiceHandler()
        class _ArtQ:
            def objects(self, *, zones=(), controller=None):
                return [
                    SimpleNamespace(ref="TOK", controller="B", types=("artifact",), token=True, is_token=True),
                    SimpleNamespace(ref="SOL", controller="B", types=("artifact",), token=False, is_token=False),
                ]
            def object(self, ref, *, zones=()):
                return next((o for o in self.objects() if o.ref == ref), None)
        prep_b = bal_h.prepare({"op": BALOR_MODE2_OP, "player": "B", "stage": "choose"}, _ctx("B", _ArtQ()))
        self.assertEqual(("SOL",), prep_b.request.public_context["candidates"])
        with self.assertRaises(SemanticChoiceError):
            bal_h.complete(_cont(bal_h, prep_b.continuation_effect), {"artifact": "TOK"}, _ArtQ())
        comp_b = bal_h.complete(_cont(bal_h, prep_b.continuation_effect), {"artifact": "SOL"}, _ArtQ())
        self.assertEqual("sacrifice", comp_b.prepend_effects[0]["op"])
        self.assertEqual("SOL", comp_b.prepend_effects[0]["card"])

        # 5. Wand of Wonder table + selection validation.
        self.assertEqual([1] * 9 + [2] * 10 + [3], [d20_cast_limit(r) for r in range(1, 21)])
        with self.assertRaises(ValueError):
            validate_free_cast_selection(["X", "Y"], castable_refs=["X", "Y"], limit=1)

    # ------------------------------------------------------------------
    # Chandra, Awakened Inferno
    # ------------------------------------------------------------------

    def test_chandra_plus_two_gives_emblem_only_to_opponents(self):
        game = self.session(20261401)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            rec = self.pinned_db.lookup("Chandra, Awakened Inferno", fuzzy=False)
            ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
            emblem_node = next(n for n in ir.faces[0].nodes if n.template_id == "loyalty-each-opponent-upkeep-damage-emblem-v1")
            raw_effect = dict(emblem_node.effects[0])
            self.assertIn(EACH_OPPONENT_UPKEEP_DAMAGE_EMBLEM_FIELD, raw_effect)
            self.assertEqual("$each_opponent", raw_effect["controller"])

            item = StackItem(
                stack_id="ch-1", ref="S:CH1", kind="activated_ability",
                controller="A", label="Chandra +2",
                semantic_key=f"{rec.oracle_id}:activated:front:n2",
                context={"currently_resolving": True},
            )
            handled, bound = _prepare_source_bound_effect(engine, item, raw_effect, 0)
            self.assertTrue(handled)
            opponents = [s for s in engine.active_seats if s != "A"]
            self.assertEqual(opponents, bound["recipients"])
            self.assertNotIn("A", bound["recipients"])

            fake_query = SimpleNamespace(require_active_seat=lambda s: None if s in engine.active_seats else (_ for _ in ()).throw(ValueError(s)))
            fake_ctx = SimpleNamespace(actor="A", query=fake_query, default_reason="Chandra +2")
            plan = CreateCompiledEmblemHandler().lower(bound, fake_ctx)
            self.assertEqual(len(opponents), len(plan.intents))
            self.assertEqual(tuple(opponents), tuple(i.player for i in plan.intents))
            self.assertNotIn("A", [i.player for i in plan.intents])

            # Negative: forged controller="A" inside recipients is rejected.
            with self.assertRaises(SemanticNodeError):
                CreateCompiledEmblemHandler().lower({**bound, "recipients": ["A"]}, fake_ctx)
        finally:
            engine.card_db = orig_db

    def test_chandra_minus_x_binds_dealt_permanents_scope_and_rejects_invalid_x(self):
        game = self.session(20261402)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            bear = self._place_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="B_BEAR")
            instr = loyalty_x_death_exile_instruction()
            item = StackItem(
                stack_id="ch-x", ref="S:CHX", kind="activated_ability",
                controller="A", label="Chandra -X",
                targets=[bear.ref],
                x_value=4,
                context={"currently_resolving": True, "targets_revalidated": True},
            )
            bound = bind_loyalty_x_death_exile_damage(engine, instr, item)
            self.assertEqual(4, bound["amount"])
            self.assertEqual(bear.ref, bound["target"])
            self.assertEqual(DamageDeathExileScope.DEALT_PERMANENTS.value, bound[DAMAGE_DEATH_EXILE_FIELD])

            # X = 0 binds amount=0 with DEALT_PERMANENTS (no replacement committed when no damage dealt).
            zero_item = StackItem(
                stack_id="ch-0", ref="S:CH0", kind="activated_ability",
                controller="A", label="Chandra -0",
                targets=[bear.ref],
                x_value=0,
                context={"currently_resolving": True, "targets_revalidated": True},
            )
            zero_bound = bind_loyalty_x_death_exile_damage(engine, instr, zero_item)
            self.assertEqual(0, zero_bound["amount"])
            from quorune.effect_runtime.damage_life_and_turns import _apply_damage
            _apply_damage(engine, zero_bound, actor="A", operation="damage", reason="Chandra -0")
            self.assertFalse(any(isinstance(e, ResolvedDamageDeathExile) for e in (engine.state.continuous_effects or ())))

            # Negative: negative X and wrong target count fail closed.
            bad_x = StackItem(
                stack_id="ch-bad", ref="S:CHBAD", kind="activated_ability",
                controller="A", label="Chandra bad", targets=[bear.ref], x_value=-1,
                context={"currently_resolving": True, "targets_revalidated": True},
            )
            with self.assertRaises(ValueError):
                bind_loyalty_x_death_exile_damage(engine, instr, bad_x)
            bad_targets = StackItem(
                stack_id="ch-bad2", ref="S:CHBAD2", kind="activated_ability",
                controller="A", label="Chandra bad2", targets=[], x_value=2,
                context={"currently_resolving": True, "targets_revalidated": True},
            )
            with self.assertRaises(ValueError):
                bind_loyalty_x_death_exile_damage(engine, instr, bad_targets)
        finally:
            engine.card_db = orig_db

    # ------------------------------------------------------------------
    # Plunge into Darkness
    # ------------------------------------------------------------------

    def test_plunge_into_darkness_mode_1_sacrifice_and_gain_life(self):
        game = self.session(20261403)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            c1 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="A_B1")
            c2 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="A_B2")
            opp_c = self._place_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="B_B1")
            before_life = engine.state.players["A"].life

            # Negative validations: opponent creature & duplicates rejected.
            with self.assertRaises(ValueError):
                execute_plunge_sacrifice(engine, "A", [opp_c.ref])
            with self.assertRaises(ValueError):
                execute_plunge_sacrifice(engine, "A", [c1.ref, c1.ref])

            # Zero sacrifice edge case.
            res0 = execute_plunge_sacrifice(engine, "A", [])
            self.assertEqual((), res0["sacrificed"])
            self.assertEqual(0, res0["life_gained"])
            self.assertEqual(before_life, engine.state.players["A"].life)

            # Positive: sacrifice 2 creatures, gain 6 life.
            res = execute_plunge_sacrifice(engine, "A", [c1.ref, c2.ref])
            self.assertEqual((c1.ref, c2.ref), res["sacrificed"])
            self.assertEqual(6, res["life_gained"])
            self.assertEqual(before_life + 6, engine.state.players["A"].life)
            self.assertEqual("graveyard", c1.zone)
            self.assertEqual("graveyard", c2.zone)
            self.assertEqual("battlefield", opp_c.zone)
        finally:
            engine.card_db = orig_db

    def test_plunge_into_darkness_mode_2_pay_life_private_look_pick_exile(self):
        game = self.session(20261404)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            top1 = self._place_card(engine, "Lightning Bolt", seat="A", zone="library", ref="LIB_1")
            top2 = self._place_card(engine, "Grizzly Bears", seat="A", zone="library", ref="LIB_2")
            top3 = self._place_card(engine, "Plains", seat="A", zone="library", ref="LIB_3")
            # Library is bottom-first, so put top3 highest (top of library).
            engine.state.players["A"].zones["library"] = [
                oid for oid in engine.state.players["A"].zones["library"]
                if oid not in {top1.object_id, top2.object_id, top3.object_id}
            ] + [top1.object_id, top2.object_id, top3.object_id]
            start_life = engine.state.players["A"].life

            # Negative: cannot pay negative or more than life total.
            with self.assertRaises(ValueError):
                execute_plunge_pay_life_and_reveal(engine, "A", -1)
            with self.assertRaises(ValueError):
                execute_plunge_pay_life_and_reveal(engine, "A", start_life + 1)

            # Zero payment looks at 0 cards.
            self.assertEqual((), execute_plunge_pay_life_and_reveal(engine, "A", 0))
            self.assertEqual(start_life, engine.state.players["A"].life)

            # Positive: pay 3 life, look privately at top 3 (top3, top2, top1).
            cohort = execute_plunge_pay_life_and_reveal(engine, "A", 3)
            self.assertEqual((top3.ref, top2.ref, top1.ref), cohort)
            self.assertEqual(start_life - 3, engine.state.players["A"].life)
            self.assertIn("A", top3.known_to)
            self.assertNotIn("B", top3.known_to)

            # Negative: picking a card outside the cohort fails closed.
            with self.assertRaises(ValueError):
                execute_plunge_pick_and_exile(engine, "A", cohort, "OUTSIDE_REF")

            # Positive: pick top2 to hand (private to A), exile top3 and top1 (public).
            outcome = execute_plunge_pick_and_exile(engine, "A", cohort, top2.ref)
            self.assertEqual(top2.ref, outcome["hand"])
            self.assertEqual({top3.ref, top1.ref}, set(outcome["exiled"]))
            self.assertEqual("hand", top2.zone)
            self.assertEqual(["A"], top2.known_to)
            self.assertEqual("exile", top3.zone)
            self.assertEqual("exile", top1.zone)
        finally:
            engine.card_db = orig_db

    def test_plunge_entwine_cost_and_choice_handlers_registered(self):
        cost = entwine_cost()
        self.assertEqual(("mode_1", "mode_2"), cost.mode_ids)
        self.assertEqual(1, cost.additional_mana(("mode_1", "mode_2"))["B"])
        self.assertEqual(0, cost.additional_mana(("mode_1",))["B"])
        sac_h = PlungeSacrificeChoiceHandler()
        pay_h = PlungePayLifeChoiceHandler()
        self.assertIn(SAC_GAIN_OPERATION, self.choice_registry.operations)
        self.assertIn(PAY_LOOK_OPERATION, self.choice_registry.operations)
        self.assertIsNotNone(sac_h)
        self.assertIsNotNone(pay_h)

        # Handler award_life counts only sacrificed creatures (not those still on battlefield).
        class _Q:
            def objects(self, *, zones=(), controller=None):
                return [SimpleNamespace(ref="STILL_HERE", controller="A", types=("creature",))]
        choose = sac_h.prepare({"op": SAC_GAIN_OPERATION, "controller": "A"}, _ctx("A", _Q()))
        from quorune.choice_forms import build_action_form
        payload = choose.request.payload()
        field, = build_action_form(payload["legal_actions"][0], decision_kind="semantic.choice", context=payload)["fields"]
        self.assertEqual(("refs", 0, 1), (field["control"], field["minimum"], field["maximum"]))
        self.assertEqual(["STILL_HERE"], [row["value"] for row in field["options"]])
        done = sac_h.complete(_cont(sac_h, choose.continuation_effect), {field["name"]: []}, _Q())
        self.assertEqual(done.prepend_effects, ())
        prep = sac_h.prepare(
            {"op": SAC_GAIN_OPERATION, "controller": "A", "life_per_creature": 3, "stage": "award_life",
             "_chosen": ("GONE_1", "GONE_2", "STILL_HERE")},
            _ctx("A", _Q()),
        )
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(6, prep.auto_continue.prepend_effects[0]["delta"])

    # ------------------------------------------------------------------
    # Balor
    # ------------------------------------------------------------------

    def test_balor_distinct_opponent_validation_and_all_three_modes(self):
        game = self.session(20261405)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            opps = [s for s in engine.active_seats if s != "A"]
            self.assertGreaterEqual(len(opps), 2)
            opp1, opp2 = opps[0], opps[1]

            # Distinct opponent validation (CR 115.3).
            ordered = validate_mode_targets(
                engine, "A", ["mode_3", "mode_1"], {"mode_3": opp2, "mode_1": opp1},
            )
            # Printed mode order preserved (CR 608.2c).
            self.assertEqual((("mode_1", opp1), ("mode_3", opp2)), ordered)
            # Reject duplicate opponent, self-target, duplicate mode, empty modes.
            with self.assertRaises(ValueError):
                validate_mode_targets(engine, "A", ["mode_1", "mode_2"], {"mode_1": opp1, "mode_2": opp1})
            with self.assertRaises(ValueError):
                validate_mode_targets(engine, "A", ["mode_1"], {"mode_1": "A"})
            with self.assertRaises(ValueError):
                validate_mode_targets(engine, "A", ["mode_1", "mode_1"], {"mode_1": opp1})
            with self.assertRaises(ValueError):
                validate_mode_targets(engine, "A", [], {})

            # Mode 1: opponent draws 3 then discards 3 at random deterministically.
            for i in range(5):
                self._place_card(engine, "Plains", seat=opp1, zone="library", ref=f"O1_LIB_{i}")
            h_before = len(engine.state.players[opp1].zones["hand"])
            g_before = len(engine.state.players[opp1].zones["graveyard"])
            res1 = execute_balor_mode_1(engine, opp1, seed_tag="balor-test-1")
            self.assertEqual(3, len(res1["drawn"]))
            self.assertEqual(3, len(res1["discarded"]))
            self.assertEqual(h_before, len(engine.state.players[opp1].zones["hand"]))
            self.assertEqual(g_before + 3, len(engine.state.players[opp1].zones["graveyard"]))

            # Mode 2: nontoken artifact sacrifice only (token artifact excluded!).
            token_art = self._place_card(engine, "Sol Ring", seat=opp2, zone="battlefield", ref="O2_TOK", is_token=True)
            real_art = self._place_card(engine, "Sol Ring", seat=opp2, zone="battlefield", ref="O2_REAL", is_token=False)
            self.assertEqual((real_art.ref,), nontoken_artifacts_for(engine, opp2))
            with self.assertRaises(GameRuleError):
                execute_balor_mode_2(engine, opp2, token_art.ref)
            sac_ref = execute_balor_mode_2(engine, opp2, real_art.ref)
            self.assertEqual(real_art.ref, sac_ref)
            self.assertEqual("graveyard", real_art.zone)
            self.assertEqual("battlefield", token_art.zone)
            self.assertIn(BALOR_MODE2_OP, self.choice_registry.operations)

            # Mode 3: damage equal to target opponent's hand size at resolution.
            balor = self._place_card(engine, "Balor", seat="A", zone="battlefield", ref="BALOR_SRC")
            from quorune.zone_transitions import ZoneTransitionOwner

            for oid in list(engine.state.players[opp2].zones["hand"]):
                ZoneTransitionOwner(engine).move_card(oid, "library", reason="test setup")
            for i in range(4):
                self._place_card(engine, "Plains", seat=opp2, zone="hand", ref=f"O2_H_{i}")
            life_before = engine.state.players[opp2].life
            item = StackItem(
                stack_id="b-m3", ref="S:BM3", kind="triggered_ability",
                controller="A", label="Balor mode 3",
                card_object_id=balor.object_id,
                targets=[opp2],
                context={"currently_resolving": True},
            )
            execute_balor_mode(engine, item, {"op": "move_if_in_zone", BALOR_MARKER: 1, "mode": "mode_3"}, instruction_pointer=0)
            self.assertEqual(life_before - 4, engine.state.players[opp2].life)

            # Empty hand deals 0 damage.
            for oid in list(engine.state.players[opp2].zones["hand"]):
                ZoneTransitionOwner(engine).move_card(oid, "library", reason="test setup")
            life_empty = engine.state.players[opp2].life
            execute_balor_mode_3(engine, item, opp2)
            self.assertEqual(life_empty, engine.state.players[opp2].life)
        finally:
            engine.card_db = orig_db

    # ------------------------------------------------------------------
    # Wand of Wonder
    # ------------------------------------------------------------------

    def test_wand_of_wonder_d20_table_and_exile_shuffle_behavior(self):
        # Exact d20 threshold boundaries.
        for r in range(1, 10):
            self.assertEqual(1, d20_cast_limit(r))
        for r in range(10, 20):
            self.assertEqual(2, d20_cast_limit(r))
        self.assertEqual(3, d20_cast_limit(20))
        for bad in (0, 21, -5, "10", True):
            with self.assertRaises(ValueError):
                d20_cast_limit(bad)

        # Free cast selection bounds.
        self.assertEqual(("A", "B"), validate_free_cast_selection(["A", "B"], castable_refs=["A", "B", "C"], limit=2))
        with self.assertRaises(ValueError):
            validate_free_cast_selection(["A", "B"], castable_refs=["A", "B"], limit=1)
        with self.assertRaises(ValueError):
            validate_free_cast_selection(["A", "A"], castable_refs=["A", "B"], limit=2)
        with self.assertRaises(ValueError):
            validate_free_cast_selection(["NOPE"], castable_refs=["A", "B"], limit=2)

        game = self.session(20261406)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            opps = [s for s in engine.active_seats if s != "A"]
            opp1, opp2 = opps[0], opps[1]
            # opp1 has 2 non-spells on top above an instant.
            engine.state.players[opp1].zones["library"].clear()
            o1_hit = self._place_card(engine, "Lightning Bolt", seat=opp1, zone="library", ref="W_O1_HIT")
            o1_m1 = self._place_card(engine, "Plains", seat=opp1, zone="library", ref="W_O1_M1")
            o1_m2 = self._place_card(engine, "Grizzly Bears", seat=opp1, zone="library", ref="W_O1_M2")
            # opp2 has NO instants or sorceries at all.
            engine.state.players[opp2].zones["library"].clear()
            o2_m1 = self._place_card(engine, "Plains", seat=opp2, zone="library", ref="W_O2_M1")
            o2_m2 = self._place_card(engine, "Grizzly Bears", seat=opp2, zone="library", ref="W_O2_M2")
            # Other opponents have empty libraries.
            for other in opps[2:]:
                engine.state.players[other].zones["library"].clear()

            res = exile_until_instant_or_sorcery_per_opponent(engine, "A")
            self.assertEqual((o1_hit.ref,), res["castable"])
            self.assertEqual("exile", o1_hit.zone)
            self.assertFalse(o1_hit.face_down)
            # Missed cards shuffled back into their owners' libraries.
            self.assertEqual("library", o1_m1.zone)
            self.assertEqual("library", o1_m2.zone)
            self.assertEqual(2, len(engine.state.players[opp1].zones["library"]))
            self.assertEqual("library", o2_m1.zone)
            self.assertEqual("library", o2_m2.zone)
            self.assertIsNone(res["opponents"][opp2]["hit"])

            # Replay-safe roll receipt reuse via execute_wand_of_wonder.
            wow = self._place_card(engine, "Wand of Wonder", seat="A", zone="battlefield", ref="WOW_SRC")
            item = StackItem(
                stack_id="wow-1", ref="S:WOW1", kind="activated_ability",
                controller="A", label="Wand of Wonder",
                card_object_id=wow.object_id,
                context={
                    "currently_resolving": True,
                    "bound_wand_of_wonder_roll": {
                        "schema_version": 1, "stack_ref": "S:WOW1", "instruction_pointer": 0, "result": 20,
                    },
                },
            )
            self.assertIsNone(execute_wand_of_wonder(engine, item, wow_effect_spec(), instruction_pointer=0))
            self.assertEqual(20, item.context["wand_of_wonder_result"]["roll"])
            self.assertEqual(3, item.context["wand_of_wonder_result"]["limit"])
        finally:
            engine.card_db = orig_db

    def test_authoritative_state_hash_determinism(self):
        # Independent sessions allocate fresh random game_id/capability/object UUIDs,
        # so determinism is verified by replaying the same action from an identical snapshot.
        game = self.session(20261499)
        engine = game.engine
        orig_db = engine.card_db
        engine.card_db = self.pinned_db
        try:
            c1 = self._place_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="DET_B1")
            baseline = engine.state.transaction_snapshot()
            before_hash = authoritative_state_hash(baseline)
            hashes = []
            for _ in range(2):
                engine.state = baseline.transaction_snapshot()
                execute_plunge_sacrifice(engine, "A", [c1.ref])
                hashes.append(authoritative_state_hash(engine.state))
        finally:
            engine.card_db = orig_db
        self.assertNotEqual(before_hash, hashes[0])
        self.assertEqual(hashes[0], hashes[1])


class BalorNativeTests(InheritedNativeFixture, unittest.TestCase):
    """CR 603.3c, 608.2b–c and 700.2b–d. The original source has one modal ability."""

    setUpClass = classmethod(P1FourMultiResidualTests.setUpClass.__func__)
    tearDownClass = native_database_teardown(temporary_attribute=None)
    reject = assert_rejected_action_preserves_state_hash

    def _attacker(self, game):
        source = self.add(game.engine, "Balor")
        source.acquired_control_turn_count = -1
        return source

    def _declare(self, game, source, *others):
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(card, "B") for card in (source, *others)])
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        action, = ctx["legal_actions"]
        self.assertEqual("choose", action["id"])
        self.assertEqual(ctx["target_schema"], action["target_schema"])
        return ctx["target_schema"]

    def _choose(self, game, source, modes, seats):
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        command = {"action_id": "choose", "modes": list(modes), "targets": list(seats)}
        self.reject(game, "pilot:B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("priority", game.state.pending_decision.kind)
        item, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(tuple(sorted(modes)), tuple(item.modes))
        self.assertEqual(tuple(seats), tuple(item.targets))
        return item

    def test_program_covers_flying_attack_death_and_all_modes(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry

        record = self.db.lookup("Balor", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual(("exact", ()), (ir.status, ir.material_residuals))
        face, = ir.faces
        flying, modal = face.nodes
        self.assertEqual("Flying", flying.text)
        self.assertIn("combat.block.flying", flying.capability_dependencies)
        self.assertEqual((2, 7, len(record.oracle_text)), (modal.span.line, modal.span.start, modal.span.end))
        self.assertEqual(record.oracle_text[7:], modal.text)
        registry = SemanticRegistry()
        row, = semantic_preflight(
            self.db, DeckDefinition("Balor", [DeckEntry("Balor")], []), registry=registry,
            collect_source_diagnostics=True, capability_profile="commander_review",
        )["cards"]
        self.assertEqual(("fully_playable", []), (row["status"], row["unresolved"]), row)
        programs = tuple(registry.programs_for_oracle(record.oracle_id))
        self.assertCountEqual(["static:front:n1", "trigger:front:n2"], [p.ability_id for p in programs])
        for program in programs:
            bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
            self.assertTrue(bound["strict"], bound["blockers"])
        trigger, = [p for p in programs if p.event == "creature.attacks"]
        self.assertEqual("battlefield", trigger.active_zone)
        self.assertEqual([
            {"event": event, "condition": {"field": "card", "op": "eq", "value": "$source.ref"}}
            for event in ("creature.attacks", "creature.dies")
        ], list(trigger.event_condition["event_subscriptions"]))
        self.assertIn("fixed_multi_event_subscription", trigger.coverage)
        self.assertIn("current_ability_fragment_required", trigger.coverage)
        schema = trigger.target_schema
        self.assertEqual((1, 3, True), (schema["min_modes"], schema["max_modes"], schema["globally_distinct"]))
        self.assertEqual(("mode_1", "mode_2", "mode_3"), tuple(schema["modes"]))
        branches = tuple(schema["modes"].values())
        self.assertEqual(
            [["draw", "discard_random_cards"], [BALOR_MODE2_OP], ["damage"]],
            [[effect["op"] for effect in branch["effects"]] for branch in branches],
        )
        for index, branch in enumerate(branches, 1):
            group, = branch["groups"]
            self.assertEqual((f"mode_{index}_target_1", "opponent", 1),
                             (group["id"], group["player_relation"], group["count"]))
        draw, discard = branches[0]["effects"]
        self.assertEqual((3, 3, True), (draw["count"], discard["count"], draw["private"]))
        self.assertEqual("$source", branches[2]["effects"][0]["source"])
        self.assertIn(BALOR_MODE2_OP, self.choice_registry.operations)
        for old, new in (("or dies", "or blocks"), ("different player", "different creature"),
                         ("three cards at random", "two cards at random"), ("nontoken artifact", "artifact"),
                         ("in their hand", "in your hand")):
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            neighbor = compile_oracle_card(changed, capability_registry=self.registry,
                                           capability_profile="commander_review")
            self.assertNotEqual("exact", neighbor.status, new)

    def test_rejects_malformed_subscriptions_branches_and_dependencies(self):
        from copy import deepcopy

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.modal_node_capabilities import modal_schema_runtime_dependencies

        game = self.session(603310)
        source = self._attacker(game)
        self.assert_closed(game, source)
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == "creature.attacks"]
        original = deepcopy(program.to_dict())

        def denied(**changes):
            result = bind_semantic_program_runtime(
                replace(deepcopy(program), **changes), capability_registry=self.registry, profile="commander_review",
            )
            self.assertFalse(result["strict"], changes)
            self.assertTrue(result["blockers"])
            return result["blockers"]

        for key in (BALOR_CAP, "trigger.subscription.fixed_multi_event", "trigger.event.normalized_public_action",
                    "trigger.event.normalized_self_attack",
                    "trigger.event.normalized_zone_change", "trigger.effect.fixed_event", "trigger.placement.apnap",
                    "effect.target_opponent_draw_discard_random", "effect.target_opponent_sacrifice_nontoken_artifact",
                    "effect.source_damage_target_opponent_hand_size", "choice.modal.fixed_nonrepeating",
                    "zone.draw.library_to_hand", "zone.discard.fixed_random", "target.revalidate_resolution",
                    "damage.source.stack_current_or_lki", "damage.amount.positive", "damage.result.player_life"):
            with self.subTest(removed=key):
                self.assertIn(key, program.capability_dependencies)
                deps = tuple(c for c in program.capability_dependencies if c != key)
                blockers = denied(capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                self.assertIn("capability:undeclared_runtime_dependency:" + key, blockers)
        self.assert_shared_capability_required(source.oracle_id, "trigger.subscription.fixed_multi_event")
        # Blocking only the individual attack occurrence must deny this trigger
        # even with public actions and the multi-event subscription still trusted.
        exact = self.assert_shared_capability_required(source.oracle_id, "trigger.event.normalized_self_attack")
        flying, modal = exact.faces[0].nodes
        self.assertNotIn("trigger.event.normalized_self_attack", flying.capability_dependencies)
        self.assertIn("trigger.event.normalized_self_attack", modal.capability_dependencies)
        self.assertEqual(
            {"event": "creature.attacks", "condition": {"field": "card", "op": "eq", "value": "$source.ref"}},
            modal.event_condition["event_subscriptions"][0],
        )
        denied(active_zone="graveyard")
        with self.assertRaisesRegex(ValueError, "primary event must match"):
            replace(program, event="creature.dies")
        denied(coverage=tuple(c for c in program.coverage if c != "current_ability_fragment_required"))
        events = ("creature.attacks", "creature.dies")
        expected = [{"event": event, "condition": {"field": "card", "op": "eq", "value": "$source.ref"}}
                    for event in events]
        self.assertEqual({"event_subscriptions": expected}, original["event_condition"])
        for index, event in enumerate(events):
            with self.subTest(subscription=event, mutation="wrong source"):
                condition = deepcopy(original["event_condition"])
                condition["event_subscriptions"][index]["condition"]["op"] = "ne"
                blockers = denied(event_condition=condition)
                self.assertTrue(any(b.startswith("runtime_modal_event:invalid:") for b in blockers), blockers)
            with self.subTest(subscription=event, mutation="missing"):
                condition = deepcopy(original["event_condition"])
                self.assertEqual(expected[index], condition["event_subscriptions"].pop(index))
                with self.assertRaisesRegex(ValueError, "at least two subscriptions"):
                    replace(program, event_condition=condition)
        denied(event_condition={"field": "card", "op": "eq", "value": "$source.ref"})
        for path, value in (
            (("globally_distinct",), False), (("min_modes",), 0), (("max_modes",), 2),
            (("modes", "mode_1", "groups", 0, "player_relation"), "any"),
            (("modes", "mode_1", "effects", 0, "count"), 4),
            (("modes", "mode_1", "effects", 1, "players"), ["$controller"]),
            (("modes", "mode_2", "effects", 0, "player"), "$controller"),
            (("modes", "mode_2", "effects", 0, "schema_version"), True),
            (("modes", "mode_3", "effects", 0, "source"), "$controller"),
            (("modes", "mode_3", "effects", 0, "amount"), 3),
        ):
            with self.subTest(path=path):
                schema = deepcopy(original["target_schema"])
                parent = schema
                for part in path[:-1]:
                    parent = parent[part]
                parent[path[-1]] = value
                denied(target_schema=schema)
        schema = deepcopy(original["target_schema"])
        del schema["modes"]["mode_3"]
        denied(target_schema=schema)
        self.assertEqual(original, program.to_dict())
        # An unrelated modal shape gains no authority from adding the flag.
        from quorune.rules.target_announcements import attack_or_opponent_spell_target_modal_schema
        neighbor = attack_or_opponent_spell_target_modal_schema()
        self.assertTrue(modal_schema_runtime_dependencies(neighbor))
        with self.assertRaises(ValueError):
            modal_schema_runtime_dependencies({**neighbor, "globally_distinct": True})

    def test_flying_attack_and_distinct_opponent_mode_legality(self):
        from quorune.rules.variant_spec import Variant, VariantSpec

        game = self.session(7020901)
        source = self._attacker(game)
        other = self.add(game.engine, "Grizzly Bears", ref="other-attacker")
        other.acquired_control_turn_count = -1
        ground = self.add(game.engine, "Grizzly Bears", seat="B", ref="ground-blocker")
        flier = self.add(game.engine, "Ornithopter", seat="B")
        self.add(game.engine, "Leyline of Sanctity", seat="D")
        schema = self._declare(game, source, other)
        self.assertEqual((1, 2, True), (schema["min_modes"], schema["max_modes"], schema["globally_distinct"]))
        self.assertCountEqual(["B", "C"], schema["legal_refs"])
        for branch in schema["mode_schemas"].values():
            group, = branch["groups"]
            self.assertCountEqual(["B", "C"], group["legal_refs"])
        for modes, targets in (
            ([], []), (["mode_1"], []), (["mode_2"], ["D"]), (["mode_3"], ["A"]),
            (["mode_1", "mode_1"], ["B", "C"]), (["mode_1", "mode_3"], ["C", "C"]),
            (["mode_1", "mode_2", "mode_3"], ["B", "C", "D"]),
        ):
            self.reject(game, "pilot:A", {"action_id": "choose", "modes": modes, "targets": targets})
        self._choose(game, source, ["mode_3"], ["C"])
        self.resolve_top(game)
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertIn(other.ref, legal[ground.ref])
        self.assertNotIn(source.ref, legal[ground.ref])
        self.assertIn(source.ref, legal[flier.ref])
        self.reject(game, "pilot:B", {"action_id": "block", "blocks": {ground.ref: source.ref}})
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": "block", "blocks": {flier.ref: source.ref}})
        self.assertEqual([flier.object_id], game.state.combat.blockers[source.object_id])
        self.replay(game, load=True)

        game = self.session(7020902)
        source = self._attacker(game)
        other = self.add(game.engine, "Grizzly Bears")
        other.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(other, "B")])
        self.assertEqual(0, self.trigger_count(game, source))

        # CR 603.3c. An attack still occurs if every opponent has hexproof.
        # There is no legal mode to put on the stack, even the sacrifice mode.
        game = self.session(7020904)
        source = self._attacker(game)
        shields = [self.add(game.engine, "Leyline of Sanctity", seat=seat, ref=f"shield-{seat}")
                   for seat in "BCD"]
        scenario.prepare_checkpoint(self, game, source, *shields)
        self.attack(game, [(source, "B")])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual("priority", game.state.pending_decision.kind)
        removed, = [event for event in game.state.events if event.code == "stack.trigger.removed"]
        self.assertEqual(("A", "no_legal_targets"), (removed.actor, removed.details["reason"]))
        self.replay(game, load=True)

        # In a team game a teammate is a different player but never an opponent.
        game = self.session(7020903)
        source = self._attacker(game)
        order = tuple(game.state.turn_order)
        spec = VariantSpec.resolve(Variant.TEAM_VS_TEAM, order,
                                   teams=tuple("blue" if s == "B" else "red" for s in order))
        game.state.config.multiplayer = spec
        game.state.influence_snapshot = spec.turn_start(order).influence
        schema = self._declare(game, source)
        self.assertEqual((["B"], 1), (schema["legal_refs"], schema["max_modes"]))
        player = {"zones": ["player"], "categories": ["player"], "count": 1}
        for relation, seats in (("any", "ABCD"), ("you", "A"), ("opponent", "B")):
            ordinary = game.engine._public_target_schema(
                "A", {**player, "player_relation": relation}, source_ref=source.ref,
            )
            self.assertCountEqual(list(seats), ordinary["legal_refs"])
            self.assertNotIn("globally_distinct", ordinary)
        # CR 115.3. Different instances of "target" may ordinarily repeat.
        # Only an explicit restriction couples these otherwise separate groups.
        opponent = {**player, "player_relation": "opponent"}
        pair = {"mode_count": 1, "min_modes": 1, "max_modes": 2, "modes": {
            "first": {"groups": [{**opponent, "id": "one"}]},
            "second": {"groups": [{**opponent, "id": "two"}]},
        }}
        public = game.engine._public_target_schema("A", pair, source_ref=source.ref)
        self.assertEqual(2, public["max_modes"])
        self.assertNotIn("globally_distinct", public)
        repeated, _ = game.engine._validate_semantic_targets(
            "A", None, ["B", "B"], modes=["first", "second"], source_ref=source.ref,
            record_optimization=False, target_schema=pair,
        )
        self.assertEqual(["B", "B"], repeated)
        for second in ({**opponent, "up_to": 1}, {**player, "player_relation": "you"}):
            pair["modes"]["second"]["groups"] = [{**second, "id": "two"}]
            public = game.engine._public_target_schema(
                "A", {**pair, "globally_distinct": True}, source_ref=source.ref,
            )
            self.assertEqual(2, public["max_modes"])
            self.assertTrue(public["globally_distinct"])
        with self.assertRaisesRegex(GameRuleError, "Selected target is not legal"):
            game.engine._validate_semantic_targets(
                "A", None, ["C"], source_ref=source.ref, record_optimization=False,
                target_schema={**player, "player_relation": "opponent"},
            )
        self.reject(game, "pilot:A", {"action_id": "choose", "modes": ["mode_3"], "targets": ["C"]})
        self._choose(game, source, ["mode_3"], ["B"])
        before = game.state.players["B"].life
        count = len(game.state.players["B"].zones["hand"])
        self.resolve_top(game)
        self.assertEqual(before - count, game.state.players["B"].life)

    def test_three_modes_draw_random_discard_sacrifice_damage_and_replay(self):
        import random

        seed = 6080203
        game = self.session(seed)
        source = self._attacker(game)
        first = self.add(game.engine, "Sol Ring", seat="C")
        second = self.add(game.engine, "Ornithopter", seat="C")
        self.add(game.engine, "Mountain", seat="D", zone="hand", ref="third-hand")
        schema = self._declare(game, source)
        self.assertEqual((1, 3), (schema["min_modes"], schema["max_modes"]))
        self.assertCountEqual(["B", "C", "D"], schema["legal_refs"])
        item = self._choose(game, source, ["mode_3", "mode_1", "mode_2"], ["B", "C", "D"])
        zones = game.state.players["B"].zones
        old_hand = set(zones["hand"])
        library = set(zones["library"])
        before = game.state.players["D"].life
        amount = len(game.state.players["D"].zones["hand"])
        self.assertGreater(amount, 0)
        game = self.replay(game, load=True)
        with patch.object(game.engine, "_dispatch_semantic_event", wraps=game.engine._dispatch_semantic_event) as dispatch:
            choice = self.resolve(game)
        discards = [call.args[1] for call in dispatch.call_args_list if call.args[:1] == ("card.discarded",)]
        self.assertEqual(("semantic.choice", ["C"]), (choice.kind, choice.actors))
        self.assertEqual(before, game.state.players["D"].life)
        zones = game.state.players["B"].zones
        drawn = library.difference(zones["library"])
        self.assertEqual(3, len(drawn))
        # The second instruction samples from the whole post-draw hand.
        pool = old_hand | drawn
        expected = set(random.Random(f"{seed}|{item.ref}|1|random-discard|B").sample(sorted(pool), 3))
        self.assertEqual(expected, set(zones["graveyard"]))
        self.assertEqual(pool - expected, set(zones["hand"]))
        self.assertCountEqual([game.state.cards[oid].ref for oid in expected], [row["card"] for row in discards])
        origin = {"schema_version": 1, "stack_ref": item.ref, "controller": "A", "kind": "triggered_ability"}
        for row in discards:
            self.assertEqual(("hand", "graveyard", "B", origin),
                             (row["from"], row["to"], row["owner"], row["discard_effect_origin"]))
        self.assertCountEqual(
            [("B", row["card_object_identity"]) for row in discards],
            [(event.actor, event.object_incarnation) for event in game.state.turn_history.events
             if event.kind == "card_discarded"],
        )
        hand_refs = [game.state.cards[oid].ref for oid in zones["hand"]]
        self.assertTrue(hand_refs)
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(principal, full=True))
            for ref in hand_refs:
                self.assertEqual(principal == "pilot:B", json.dumps(ref) in packet)
        game = self.replay(game, load=True)
        ctx = game.packet("pilot:C", full=True)["decision"]["ctx"]
        self.assertCountEqual([first.ref, second.ref], ctx["candidates"])
        self.assertNotIn("_incarnations", json.dumps(ctx))
        artifact_identity = game.state.cards[second.object_id].logical_object_id
        command = {"action_id": "choose", "artifact": second.ref}
        self.reject(game, "pilot:A", command)
        with patch.object(game.engine, "_dispatch_semantic_event", wraps=game.engine._dispatch_semantic_event) as dispatch:
            scenario.accepted_action(self, game.act, "pilot:C", command)
        sacrifice, = [call.args[1] for call in dispatch.call_args_list if call.args[:1] == ("permanent.sacrificed",)]
        self.assertEqual(
            ("C", second.ref, artifact_identity, "battlefield", "graveyard"),
            tuple(sacrifice[key] for key in ("controller", "card", "card_object_identity", "from", "to")),
        )
        journal, = [event for event in game.state.turn_history.events if event.kind == "permanent_sacrificed"]
        self.assertEqual(("C", artifact_identity), (journal.actor, journal.object_incarnation))
        self.assertIn("artifact", journal.types)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[second.object_id].zone)
        self.assertEqual(before - amount, game.state.players["D"].life)
        self.assertEqual(expected, set(game.state.players["B"].zones["graveyard"]))
        self.replay(game, load=True)

    def test_death_trigger_uses_source_and_resolution_hand_size(self):
        game = self.session(6031001)
        source = self._attacker(game)
        other = self.add(game.engine, "Grizzly Bears")
        kill = [self.add(game.engine, "Murder", zone="hand", ref=f"kill-{i}") for i in range(2)]
        response = self.add(game.engine, "Lightning Bolt", zone="hand", seat="B")
        self.add(game.engine, "Mountain", seat="B")
        scenario.prepare_checkpoint(self, game, source, mana={"B": 6})
        self.cast(game, "A", kill[0], [other.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))
        original = game.state.cards[source.object_id].logical_object_id
        self.cast(game, "A", kill[1], [source.ref])
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
        self.assertEqual(1, self.trigger_count(game, source))
        self._choose(game, source, ["mode_3"], ["B"])
        before = game.state.players["B"].life
        original_count = len(game.state.players["B"].zones["hand"])
        self.cast(game, "B", response, ["A"])
        self.resolve_top(game)
        self.assertEqual(original_count - 1, len(game.state.players["B"].zones["hand"]))
        self.assertEqual(before, game.state.players["B"].life)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - (original_count - 1), game.state.players["B"].life)
        hit, = [event.details["damage_event"] for event in game.state.events
                if event.code == "effect.damage" and event.details["target"] == "B"]
        self.assertEqual((original, "battlefield", "A", original_count - 1),
                         (hit["source_logical_object_id"], hit["source_zone"], hit["source_controller"], hit["amount"]))
        self.replay(game, load=True)

        # The owner receives the dead card. Its last controller places the
        # trigger, may choose that owner, and remains the damage controller.
        game = self.session(6031002)
        source = self.add(game.engine, "Balor", seat="B")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        kill = self.add(game.engine, "Murder", zone="hand")
        scenario.prepare_checkpoint(self, game, source, theft, kill, mana={"C": 2, "R": 1, "B": 3})
        self.cast_for(game, "A", theft, [source.ref], reserve={"B": 3})
        self.resolve_top(game)
        borrowed = game.state.cards[source.object_id]
        self.assertEqual(("A", "B"), (borrowed.controller, borrowed.owner))
        original = borrowed.logical_object_id
        self.cast(game, "A", kill, [borrowed.ref])
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self.assertIn(source.object_id, game.state.players["B"].zones["graveyard"])
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.reject(game, "pilot:A", {"action_id": "choose", "modes": ["mode_3"], "targets": ["A"]})
        item = self._choose(game, source, ["mode_3"], ["B"])
        self.assertEqual("A", item.controller)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        hit, = [event.details["damage_event"] for event in game.state.events if event.code == "effect.damage"]
        self.assertEqual((original, "A", "B", "B"),
                         tuple(hit[key] for key in ("source_logical_object_id", "source_controller",
                                                   "source_owner", "target")))
        self.replay(game, load=True)

        # CR 113.7a. A returning permanent is not the source of the original
        # attack trigger. Exiling it and returning it do not trigger death.
        game = self.session(6031003)
        source = self._attacker(game)
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        grant = self.add(game.engine, "Lifelink", zone="hand")
        self.add(game.engine, "Plains", ref="blink-land")
        self.add(game.engine, "Plains", ref="aura-land")
        scenario.prepare_checkpoint(self, game, source, grant, blink)
        self.cast(game, "A", grant, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn("lifelink", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.attack(game, [(source, "B")])
        original = game.state.cards[source.object_id].logical_object_id
        self._choose(game, source, ["mode_3"], ["C"])
        self.cast_for(game, "A", blink, [source.ref])
        self.resolve_top(game)
        returned = game.state.cards[source.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertNotEqual(original, returned.logical_object_id)
        self.assertEqual("graveyard", game.state.cards[grant.object_id].zone)
        self.assertNotIn("lifelink", game.engine._combat_keywords(returned))
        self.assertEqual(1, self.trigger_count(game, source))
        before = game.state.players["C"].life
        controller_life = game.state.players["A"].life
        amount = len(game.state.players["C"].zones["hand"])
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(before - amount, game.state.players["C"].life)
        self.assertEqual(controller_life + amount, game.state.players["A"].life)
        hit, = [event.details["damage_event"] for event in game.state.events if event.code == "effect.damage"]
        self.assertEqual(original, hit["source_logical_object_id"])
        self.assertIn("lifelink", {keyword.casefold() for keyword in hit["source_keywords"]})
        self.assertNotEqual(returned.logical_object_id, hit["source_logical_object_id"])
        self.replay(game, load=True)

    def test_partial_and_all_illegal_mode_targets(self):
        for index, (modes, targets) in enumerate((
            (["mode_1", "mode_3"], ["B", "C"]),
            (["mode_1", "mode_3"], ["C", "B"]),
            (["mode_2", "mode_3"], ["B", "C"]),
            (["mode_3"], ["B"]),
        )):
            with self.subTest(modes=modes, targets=targets):
                game = self.session(6080200 + index)
                source = self._attacker(game)
                shield = self.add(game.engine, "Lazotep Plating", seat="B", zone="hand")
                artifact = self.add(game.engine, "Sol Ring", seat="B")
                for i in range(2):
                    self.add(game.engine, "Island", seat="B", ref=f"response-land-{i}")
                self._declare(game, source)
                item = self._choose(game, source, modes, targets)
                self.cast(game, "B", shield)
                self.resolve_top(game)
                game = self.replay(game, load=True)
                life = {s: game.state.players[s].life for s in "ABC"}
                libraries = {s: len(game.state.players[s].zones["library"]) for s in "ABC"}
                hand = len(game.state.players["C"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[artifact.object_id].zone)
                for seat in "ABC":
                    player = game.state.players[seat]
                    receives_damage = seat == "C" and targets[-1] == "C"
                    receives_draw = seat == "C" and targets[0] == "C"
                    self.assertEqual(life[seat] - (hand if receives_damage else 0), player.life)
                    self.assertEqual(libraries[seat] - (3 if receives_draw else 0), len(player.zones["library"]))
                self.assertEqual(3 if targets[0] == "C" else 0, len(game.state.players["C"].zones["graveyard"]))
                self.assertEqual(len(targets) == 1, any(
                    e.code == "stack.counter" and e.details.get("stack") == item.ref for e in game.state.events
                ))
                self.replay(game, load=True)

    def test_sacrifice_choice_authority_rollback_and_no_candidates(self):
        for available in (False, True):
            with self.subTest(available=available):
                game = self.session(7012100 + available)
                source = self._attacker(game)
                foreign = self.add(game.engine, "Sol Ring", seat="A", ref="wrong-controller")
                phased = self.add(game.engine, "Sol Ring", seat="B", ref="phased-artifact")
                phased.phased_out = True
                token, = game.engine.create_token("B", name="Treasure", characteristics={"type_line": "Token Artifact — Treasure"})
                body = self.add(game.engine, "Grizzly Bears", seat="B")
                if available:
                    legal = self.add(game.engine, "Ornithopter", seat="B")
                self._declare(game, source)
                self._choose(game, source, ["mode_2", "mode_3"], ["B", "D"])
                expected = game.state.players["D"].life - len(game.state.players["D"].zones["hand"])
                if available:
                    pending = self.resolve(game)
                    self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
                    self.assertIsNone(game.packet("pilot:A", full=True)["decision"])
                    ctx = game.packet("pilot:B", full=True)["decision"]["ctx"]
                    self.assertEqual([legal.ref], ctx["candidates"])
                    self._check_artifact_choice_record(game, legal)
                    for bad in (token, foreign.ref, phased.ref, body.ref, "absent"):
                        self.reject(game, "pilot:B", {"action_id": "choose", "artifact": bad})
                    command = {"action_id": "choose", "artifact": legal.ref}
                    self.reject(game, "pilot:A", command)
                    game = self.replay(game, load=True)
                    scenario.accepted_action(self, game.act, "pilot:B", command)
                    self.assertEqual("graveyard", game.state.cards[legal.object_id].zone)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(expected, game.state.players["D"].life)
                for card in (foreign, phased, body):
                    self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
                self.assertTrue(any(c.ref == token and c.zone == "battlefield" for c in game.state.cards.values()))
                self.replay(game, load=True)

        # Two destination replacements compete for the same sacrifice. The
        # second target chooses the replacement before mode three can begin.
        game = self.session(7012102)
        source = self._attacker(game)
        self.add(game.engine, "Rest in Peace", seat="D")
        self.add(game.engine, "Leyline of the Void", seat="A")
        legal = self.add(game.engine, "Ornithopter", seat="C")
        original = legal.logical_object_id
        self._declare(game, source)
        self._choose(game, source, ["mode_2", "mode_3"], ["C", "D"])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        before = game.state.players["D"].life
        amount = len(game.state.players["D"].zones["hand"])
        scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "choose", "artifact": legal.ref})
        pending = self.resolve(game)
        self.assertEqual(("replacement.order", ["C"]), (pending.kind, pending.actors))
        self.assertEqual(before, game.state.players["D"].life)
        self.assertEqual("battlefield", game.state.cards[legal.object_id].zone)
        self.assertFalse(any(e.kind == "permanent_sacrificed" for e in game.state.turn_history.events))
        game = self.replay(game, load=True)
        options = game.packet("pilot:C", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        command = {"action_id": "choose", "replacement": options[0]["id"]}
        self.reject(game, "pilot:A", command)
        scenario.accepted_action(self, game.act, "pilot:C", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[legal.object_id].zone)
        paid, = [e for e in game.state.turn_history.events if e.kind == "permanent_sacrificed"]
        self.assertEqual(("C", original), (paid.actor, paid.object_incarnation))
        self.assertFalse(any(e.kind == "creature_died" and e.object_incarnation == original
                             for e in game.state.turn_history.events))
        self.assertEqual(before - amount, game.state.players["D"].life)
        self.replay(game, load=True)

        # A reference reused by a new incarnation cannot pay an old choice.
        handler = BalorArtifactSacrificeChoiceHandler()
        row = SimpleNamespace(ref="ring", controller="B", types=("artifact",), logical_object_id="ring@1")
        query = SimpleNamespace(objects=lambda **kwargs: [row])
        stage = handler.prepare({"op": BALOR_MODE2_OP, "player": "B", "stage": "choose"}, _ctx("B", query))
        row.logical_object_id = "ring@2"
        with self.assertRaises(SemanticChoiceError):
            handler.complete(_cont(handler, stage.continuation_effect), {"artifact": row.ref}, query)

    def _check_artifact_choice_record(self, game, legal):
        """Record verification must detect removal of the pending identity map."""
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quorune.record import verify_record_integrity

        with TemporaryDirectory() as directory:
            record = Path(directory) / "pending-artifact"
            game.save(record)
            intact = verify_record_integrity(record, self.db, replay=False)
            self.assertTrue(intact["ok"], intact["errors"])
            checkpoint_path = record / "checkpoint.json"
            checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            effect = checkpoint["state"]["pending_decision"]["continuation"]["effect"]
            self.assertEqual({legal.ref: legal.logical_object_id}, effect.pop("_incarnations"))
            checkpoint_path.write_text(json.dumps(checkpoint), encoding="utf-8")
            if "opportunity_journal_rows" in checkpoint:
                with self.assertRaisesRegex(ValueError, "Checkpoint state hash"):
                    verify_record_integrity(record, self.db, replay=False)
            else:
                denied = verify_record_integrity(record, self.db, replay=False)
                self.assertFalse(denied["ok"])
                self.assertIn("checkpoint state_hash does not match checkpoint state", denied["errors"])


if __name__ == "__main__":
    unittest.main()
