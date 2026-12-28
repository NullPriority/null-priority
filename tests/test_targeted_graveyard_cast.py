from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup, finish_bound_native_database
import test_bound_effect_programs as bound
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.cast_grant_riders import CAST_GRANT_RIDER_FIELD, CastGrantRiderBinding
from quorune.rules.graveyard_card_targets import targeted_graveyard_cast_runtime_dependencies
from quorune.targeted_graveyard_cast_model import (
    EQUIPPED_PLAYER_COMBAT_DAMAGE, GRAVEYARD_CAST_CAPABILITY, GRAVEYARD_CAST_MAXIMUM,
    surveil_graveyard_cast_effects, validate_graveyard_cast_effect,
)
from scripts.build_test_database import build_fixture_database
from fixture_db_support import attach_fixture_db_deck, write_fixture_card_subset
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class TargetedGraveyardCastCompilerTests(unittest.TestCase):
    def test_targeted_graveyard_cast_requires_exact_scope_and_rider(self):
        from test_targeted_graveyard_return_effect_clauses import card_record
        from quorune.oracle_ir import compile_oracle_card

        registry = load_default_capability_registry()
        body = "You may cast target instant or sorcery card from an opponent's graveyard without paying its mana cost."
        rider = " If that spell would be put into their graveyard, exile it instead."

        def compile_body(text):
            return compile_oracle_card(card_record(text), capability_registry=registry, capability_profile="commander_review")

        for text, exile in ((body, False), (body + rider, True)):
            ir = compile_body(text)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            effect, = node.effects
            self.assertEqual("opponent", node.target_schema["owner_relation"])
            self.assertEqual(exile, effect["exile_on_graveyard"])
            program = SimpleNamespace(effects=node.effects, target_schema=node.target_schema, handlers=node.handlers,
                                      capability_dependencies=node.capability_dependencies)
            self.assertIn(GRAVEYARD_CAST_CAPABILITY, targeted_graveyard_cast_runtime_dependencies(program))
            with self.assertRaises(ValueError):
                targeted_graveyard_cast_runtime_dependencies(SimpleNamespace(
                    **{**vars(program), "target_schema": {**node.target_schema, "owner_relation": "any"}},
                ))
        self.assertNotEqual("exact", compile_body(body.replace("without paying its mana cost", "this turn")).status)
        self.assertNotEqual("exact", compile_body(body + rider + " Draw a card for it.").status)
        with patch("quorune.compiler.targeted_graveyard_cast_templates.targeted_graveyard_cast_template", return_value=None):
            self.assertNotEqual("exact", compile_body(body).status)
        old = CastGrantRiderBinding("graveyard_exile", "spell@1", "A", "provider")
        self.assertEqual(1, old.to_dict()["schema_version"])
        self.assertEqual(old, CastGrantRiderBinding.from_dict(old.to_dict()))
        borrowed = CastGrantRiderBinding("graveyard_exile", "spell@1", "A", "provider", owner="B")
        self.assertEqual(2, borrowed.to_dict()["schema_version"])
        self.assertEqual(borrowed, CastGrantRiderBinding.from_dict(borrowed.to_dict()))
        with self.assertRaises(ValueError):
            CastGrantRiderBinding.from_dict({**borrowed.to_dict(), "schema_version": 1})


class TargetedGraveyardCastRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    paid_attack_source = "Helmut Zemo, Mastermind"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "targeted-graveyard-cast.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        sources = [fixtures / name for name in (
            "bound-effect-program-cards.json", "targeted-graveyard-cast-cards.json", "discover-cards.json",
            "cascade-cards.json", "state-based-destination-cards.json", "quistis-paid-graveyard-cast-cards.json",
        )]
        sources.extend((
            write_fixture_card_subset(fixtures, cls.temporary.name, "pinned-ci-backfill-part-01-cards.json",
                                      {cls.paid_attack_source}),
            write_fixture_card_subset(fixtures, cls.temporary.name, "fixed-triggered-mana-cards.json",
                                      {"Mishra's Workshop"}),
            write_fixture_card_subset(fixtures, cls.temporary.name, "activation-restriction-material-cards.json",
                                      {"Cloudshift", "Swamp"}),
        ))
        build_fixture_database(sources, path)
        finish_bound_native_database(cls, path, deck_name="Resolving graveyard cast")

    def _announce(self, session, source, target, *, mana=None):
        offer = bound.BoundEffectProgramRuntimeTests.ready(self, session, source, mana or {"U": 4, "B": 4, "C": 4})
        self.checkpoint(session)
        command = {"action_id": offer["id"], "pay": "auto"}
        if offer.get("cost_options"):
            command["cost_option"] = offer["cost_options"][0]["id"]
        if target is not None:
            command["targets"] = [target.ref]
        accepted = scenario.accepted_action(self, session.act, "pilot:A", command)

    def _choice(self, session):
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual(("pilot:A",), tuple(session.pending_principals()))
        for seat in "BCD":
            self.assertIsNone(session.packet(f"pilot:{seat}", full=True)["decision"])
        return session.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]

    def _accept(self, session, **fields):
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", **fields})

    def test_paid_attack_cast_requires_relative_target_rider_and_success_counter(self):
        from fixture_db_support import assert_selected_card_matches_fixture

        assert_selected_card_matches_fixture(self, self.paid_attack_source)
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.relative_power_target import MANA_VALUE_LE_POWER, MANA_VALUE_POWER_CAPABILITY
        from quorune.targeted_graveyard_cast_model import PAID_RELATIVE_CAST, PAID_RELATIVE_CAST_CAPABILITY
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup(self.paid_attack_source, fuzzy=False)
        self.assertEqual(("657c5473-f153-4dd2-94a0-d477cbc2451d", "{2}{U}", "2", "2"),
                         (card.oracle_id, card.mana_cost, card.power, card.toughness))
        text = ("Whenever Helmut Zemo attacks, you may cast target instant or sorcery card with mana value "
                "less than or equal to his power from your graveyard. If that spell would be put into your "
                "graveyard, exile it instead. If you cast a spell this way, put a +1/+1 counter on Helmut Zemo.")
        self.assertEqual("Legendary Creature — Human Noble Villain", card.type_line)
        self.assertEqual(text, card.oracle_text)
        self.assertFalse(self.db.rulings(card))

        def compile_text(oracle):
            return compile_oracle_card(replace(card, oracle_text=oracle), capability_registry=self.registry,
                                       capability_profile="commander_review")

        ir = compile_text(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        self.assertEqual((0, len(text)), (trigger.span.start, trigger.span.end))
        self.assertEqual(("creature.attacks", "you", MANA_VALUE_LE_POWER),
                         (trigger.event, trigger.target_schema["owner_relation"], trigger.target_schema["predicate"]))
        self.assertEqual(1, trigger.effects[0][PAID_RELATIVE_CAST])
        for old, new in (("his power", "his toughness"), ("your graveyard.", "a graveyard."),
                         ("exile it instead", "return it to your hand instead"),
                         ("on Helmut Zemo.", "on another creature."), ("a +1/+1 counter", "two +1/+1 counters")):
            with self.subTest(old=old):
                self.assertNotEqual("exact", compile_text(text.replace(old, new)).status)
        with patch("quorune.compiler.targeted_graveyard_cast_templates.relative_graveyard_cast_template",
                   return_value=None) as withdrawn:
            self.assertNotEqual("exact", compile_text(text).status)
            withdrawn.assert_called()
        report, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        from quorune.semantic_choices.defaults import default_semantic_choice_registry
        from quorune.targeted_graveyard_cast_model import PAID_RELATIVE_CAST_OPERATION, GRAVEYARD_CAST_OPERATION

        self.assertNotIn(GRAVEYARD_CAST_CAPABILITY, program.capability_dependencies)
        self.assertEqual(PAID_RELATIVE_CAST_OPERATION, trigger.effects[0]["op"])
        from quorune.rules.capability_coverage import capability_covered_mechanics
        from quorune.rules.graveyard_card_targets import paid_relative_cast_capabilities
        from quorune.targeted_graveyard_cast_model import GRAVEYARD_CAST_MECHANIC

        minimum = set(paid_relative_cast_capabilities())
        self.assertEqual(minimum, set(trigger.capability_dependencies))
        self.assertNotIn(GRAVEYARD_CAST_CAPABILITY, minimum)
        self.assertIn(GRAVEYARD_CAST_MECHANIC, capability_covered_mechanics(minimum))
        for missing in sorted(minimum):
            self.assertNotIn(GRAVEYARD_CAST_MECHANIC, capability_covered_mechanics(minimum - {missing}))
        self.assertIn(GRAVEYARD_CAST_MECHANIC, capability_covered_mechanics((GRAVEYARD_CAST_CAPABILITY,)))
        choices = default_semantic_choice_registry()
        self.assertEqual((PAID_RELATIVE_CAST_CAPABILITY,),
                         choices.handler_for_operation(PAID_RELATIVE_CAST_OPERATION).capability_dependencies)
        self.assertEqual((GRAVEYARD_CAST_CAPABILITY,),
                         choices.handler_for_operation(GRAVEYARD_CAST_OPERATION).capability_dependencies)
        bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict"], bound)
        self.assertNotIn(PAID_RELATIVE_CAST_OPERATION, bound["unregistered_legacy_operations"])
        paid_descriptor, = [entry for entry in bound["semantic_handlers"]
                            if entry["operation"] == PAID_RELATIVE_CAST_OPERATION]
        self.assertEqual([PAID_RELATIVE_CAST_CAPABILITY], paid_descriptor["capability_dependencies"])
        from quorune.semantic_choices.registry import SemanticChoiceRegistry

        for replacement in (SemanticChoiceRegistry(), SemanticChoiceRegistry((
                replace(choices.handler_for_operation(GRAVEYARD_CAST_OPERATION),
                        operation=PAID_RELATIVE_CAST_OPERATION),))):
            with patch("quorune.semantic_choices.defaults.default_semantic_choice_registry", return_value=replacement):
                denied = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(denied["strict"], denied)
                self.assertTrue(any(b.startswith("runtime_paid_attack_cast:choice:") for b in denied["blockers"]))
        for cap in ("zone.change.destination_replacement", PAID_RELATIVE_CAST_CAPABILITY, MANA_VALUE_POWER_CAPABILITY,
                    "target.revalidate_resolution", "counter.producer.fixed_effect"):
            with self.subTest(cap=cap):
                self.assertIn(cap, program.capability_dependencies)
                deps = tuple(dep for dep in program.capability_dependencies if dep != cap)
                closure = self.registry.closure(deps, profile="commander_review").to_dict()
                changed = replace(program, capability_dependencies=deps, capability_closure=closure,
                                  provenance={**program.provenance, "capability_closure_fingerprint": closure["fingerprint"]})
                binding = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                        profile="commander_review")
                self.assertIn("capability:undeclared_runtime_dependency:" + cap, binding["blockers"])
        for changed in (replace(program, event="permanent.enter.self"), replace(program, event_condition=None),
                        replace(program, target_schema={**program.target_schema, "owner_relation": "any"}),
                        replace(program, effects=[{**program.effects[0], "op": GRAVEYARD_CAST_OPERATION}]),
                        replace(program, effects=[{**program.effects[0], PAID_RELATIVE_CAST: True}]),
                        replace(program, effects=[{**program.effects[0], "exile_on_graveyard": False}])):
            with self.assertRaises(ValueError):
                targeted_graveyard_cast_runtime_dependencies(changed)

    def _paid_attack(self, game, spell, *, other_legal=(), invalid=()):
        source = self.add(game.engine, self.paid_attack_source)
        source.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source, spell)
        self.attack(game, [(source, "D")])
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual("semantic.target", decision["kind"])
        self.assertEqual({spell.ref, *(card.ref for card in other_legal)},
                         set(decision["ctx"]["target_schema"]["legal_refs"]))
        for card in invalid:
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:A", {"action_id": "choose", "targets": [card.ref]},
            )
        self.target(game, "A", [spell.ref])
        return source

    def test_paid_attack_cast_equal_power_sorcery_counts_before_counterspell(self):
        game = self.session(508_850_001)
        spell = self.add(game.engine, "Sign in Blood", zone="graveyard")
        instant = self.add(game.engine, "Lightning Bolt", zone="graveyard")
        invalid = (self.add(game.engine, "Divination", zone="graveyard"),
                   self.add(game.engine, "Grizzly Bears", zone="graveyard"),
                   self.add(game.engine, "Lightning Bolt", zone="graveyard", seat="B", ref="opposing-bolt"))
        counter = self.add(game.engine, "Counterspell", zone="hand", seat="B")
        lands = [self.add(game.engine, "Swamp", ref=f"paid-swamp-{i}") for i in range(2)]
        for i in range(2):
            self.add(game.engine, "Island", seat="B", ref=f"reply-island-{i}")
        source = self._paid_attack(game, spell, other_legal=(instant,), invalid=invalid)
        option, = self._choice(game)
        self.assertEqual({"B": 2}, {k: v for k, v in option["requirements"].items() if v})
        self.assertEqual(0, source.counters.get("+1/+1", 0))
        game = self.replay(game, load=True)
        request = {"cost_option": option["id"], "targets": ["C"]}
        for actor, cast in (("pilot:B", request), ("pilot:A", {**request, "card": instant.ref}),
                            ("pilot:A", {**request, "targets": [source.ref]})):
            assert_rejected_action_preserves_state_hash(
                self, game, actor, {"action_id": "choose", "choice": "cast", "cast": cast},
            )
        self._accept(game, choice="cast", cast=request)
        pending, = game.state.stack
        self.assertEqual(spell.object_id, pending.card_object_id)
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))
        self.assertEqual("graveyard", game.state.cards[instant.object_id].zone)
        game = self.replay(game, load=True)
        self.cast_for(game, "B", counter, [pending.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        self.assertEqual(40, game.state.players["C"].life)
        self.replay(game, load=True)

    def test_paid_attack_cast_decline_unpayable_and_no_spell_target(self):
        for case in ("decline", "wrong_color", "no_target"):
            with self.subTest(case=case):
                game = self.session(508_850_002)
                spell = self.add(game.engine, "Counterspell" if case == "no_target" else "Lightning Bolt",
                                 zone="graveyard")
                self.add(game.engine, "Mountain" if case == "decline" else "Island")
                if case == "no_target":
                    self.add(game.engine, "Island", ref="other-island")
                source = self._paid_attack(game, spell)
                if case == "decline":
                    self._choice(game)
                    self._accept(game, choice="decline")
                else:
                    self.assertIsNone(self.resolve(game))
                self.assertFalse(game.state.stack)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertNotIn(CAST_GRANT_RIDER_FIELD, game.state.cards[spell.object_id].annotations)
                self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {"action_id": "cast:" + spell.ref, "from": "graveyard", "pay": "auto"},
                )
                self.replay(game, load=True)

    def test_paid_attack_cast_revalidates_power_and_target_incarnation(self):
        for case in ("power", "target", "blink"):
            with self.subTest(case=case):
                game = self.session(508_850_003)
                spell = self.add(game.engine, "Lightning Bolt", zone="graveyard")
                self.add(game.engine, "Mountain")
                if case == "target":
                    response = self.add(game.engine, "Tormod's Crypt", seat="B")
                elif case == "power":
                    response = self.add(game.engine, "Disfigure", seat="B", zone="hand")
                    self.add(game.engine, "Swamp", seat="B")
                else:
                    response = self.add(game.engine, "Cloudshift", zone="hand")
                    self.add(game.engine, "Plains")
                source = self._paid_attack(game, spell)
                original = source.logical_object_id
                if case == "target":
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    ability, = [row for row in actions if row["id"].startswith(f"activate:{response.ref}:")]
                    scenario.accepted_action(self, game.act, "pilot:B",
                                             {"action_id": ability["id"], "targets": ["A"], "pay": "auto"})
                else:
                    self.cast_for(game, response.owner, response, [source.ref])
                self.resolve_top(game)
                if case == "blink":
                    self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
                    option, = self._choice(game)
                    self._accept(game, choice="cast", cast={"cost_option": option["id"], "targets": ["C"]})
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if case == "power" else "exile", game.state.cards[spell.object_id].zone)
                self.assertEqual(37 if case == "blink" else 40, game.state.players["C"].life)
                self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_paid_attack_cast_retries_payment_and_exiles_the_resolved_spell(self):
        from quorune.targeted_graveyard_cast_model import PAID_RELATIVE_CAST_OPERATION

        game = self.session(508850011)
        spell = self.add(game.engine, "Tormenting Voice", zone="graveyard")
        cost = self.add(game.engine, "Lightning Bolt", zone="hand", ref="private-cost")
        lands = [self.add(game.engine, name) for name in ("Mountain", "Island")]
        game.state.config.semantic_policy = "trusted_only"
        source = self._paid_attack(game, spell)
        parent, = game.state.stack
        original = game.state.cards[spell.object_id].logical_object_id
        option, = self._choice(game)
        self.assertEqual({"R": 1, "GENERIC": 1}, {key: n for key, n in option["requirements"].items() if n})
        self.assertIn(cost.ref, option["choice_schema"]["discard_cards"]["legal_refs"])
        decision = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual((parent.ref, PAID_RELATIVE_CAST_OPERATION),
                         (decision["ctx"]["stack"], decision["ctx"]["operation"]))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            self.assertIsNone(packet.get("decision"))
            self.assertNotIn(cost.ref, json.dumps(packet))
            self.assertNotIn(option["id"], json.dumps(packet))
        count = len(game.state.players["A"].zones["hand"])
        cast = {"cost_option": option["id"], "discard_cards": [cost.ref]}
        for receipt in ({"cost_option": option["id"]}, {**cast, "cost_option": "stale"},
                        {**cast, "discard_cards": [source.ref]}):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
                "action_id": "choose", "choice": "cast", "cast": receipt,
            })
        self.assertTrue(all(not game.state.cards[c.object_id].tapped for c in lands))
        self.assertEqual("hand", game.state.cards[cost.object_id].zone)
        self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
        game = self.replay(game, load=True)
        self.assertEqual(decision["id"], game.packet("pilot:A", full=True)["decision"]["id"])
        self._accept(game, choice="cast", cast=cast)
        pending, = game.state.stack
        self.assertEqual(spell.object_id, pending.card_object_id)
        current = game.state.cards[spell.object_id]
        self.assertNotEqual(original, current.logical_object_id)
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in lands))
        self.assertEqual("graveyard", game.state.cards[cost.object_id].zone)
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        self.assertIn(CAST_GRANT_RIDER_FIELD, current.annotations)
        self.assertEqual(CastGrantRiderBinding("graveyard_exile", current.logical_object_id, "A", parent.ref, owner="A"),
                         CastGrantRiderBinding.from_dict(current.annotations[CAST_GRANT_RIDER_FIELD]))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "choose", "choice": "cast", "cast": cast,
        })
        self.assertIsNone(self.resolve(game))
        self.assertEqual(count + 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, game.state.cards[spell.object_id].annotations)
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_paid_attack_cast_restricted_mana_cannot_pay_the_generic_cost(self):
        game = self.session(508850012)
        spell = self.add(game.engine, "Tormenting Voice", zone="graveyard")
        mountain = self.add(game.engine, "Mountain")
        workshop = self.add(game.engine, "Mishra's Workshop")
        discard = self.add(game.engine, "Lightning Bolt", zone="hand", ref="workshop-discard")
        self.assert_closed(game, workshop)
        source = self._paid_attack(game, spell)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertFalse(any(game.state.cards[c.object_id].tapped for c in (workshop, mountain)))
        self.assertEqual("hand", game.state.cards[discard.object_id].zone)
        self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

        # Same spell, same discard, ordinary mana for the generic component.
        game = self.session(508850012)
        spell = self.add(game.engine, "Tormenting Voice", zone="graveyard")
        mountain = self.add(game.engine, "Mountain")
        island = self.add(game.engine, "Island")
        discard = self.add(game.engine, "Lightning Bolt", zone="hand", ref="workshop-discard")
        source = self._paid_attack(game, spell)
        option, = self._choice(game)
        self.assertIn(discard.ref, option["choice_schema"]["discard_cards"]["legal_refs"])
        self._accept(game, choice="cast", cast={"cost_option": option["id"], "discard_cards": [discard.ref]})
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in (island, mountain)))
        self.assertEqual("graveyard", game.state.cards[discard.object_id].zone)
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

        # An affordable cast is still optional. Declining does not install a rider or pay the reward.
        game = self.session(508850013)
        spell = self.add(game.engine, "Lightning Bolt", zone="graveyard")
        land = self.add(game.engine, "Mountain")
        source = self._paid_attack(game, spell)
        option, = self._choice(game)
        self.assertNotIn(option["id"], json.dumps(game.packet("spectator", full=True)))
        self._accept(game, choice="decline")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.assertFalse(game.state.cards[land.object_id].tapped)
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, game.state.cards[spell.object_id].annotations)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_paid_attack_cast_suspended_sacrifice_resumes_the_same_attack_once(self):
        game = self.session(508850014)
        spell = self.add(game.engine, "Cascade Trial", zone="graveyard")
        artifact = self.add(game.engine, "Generic Bound Mentor")
        lands = [self.add(game.engine, name) for name in ("Swamp", "Mountain")]
        victims = [self.add(game.engine, "Dauthi Voidwalker", seat="B", ref=f"void-{i}") for i in range(2)]
        source = self._paid_attack(game, spell)
        parent, = game.state.stack
        option, = self._choice(game)
        self.assertIn(artifact.ref, option["choice_schema"]["sacrifice_cards"]["legal_refs"])
        self.assertEqual({"B": 1, "GENERIC": 1}, {k: v for k, v in option["requirements"].items() if v})
        self._accept(game, choice="cast", cast={"cost_option": option["id"], "targets": [victims[0].ref],
                                                "sacrifice_cards": [artifact.ref]})
        # The two Voidwalkers compete for one sacrifice. Unlike Memory
        # Plunder, the resolving attack trigger has no card to move afterward.
        decision = game.state.pending_decision
        self.assertEqual("replacement.order", decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.assertEqual("semantic_intent_completion", decision.continuation["replacement_resume_kind"])
        self.assertEqual(parent.ref, decision.continuation["semantic_intent"]["stack_ref"])
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[artifact.object_id].zone)
        self.assertFalse(any(game.state.cards[c.object_id].tapped for c in lands))
        self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, game.state.cards[spell.object_id].annotations)
        game = self.replay(game, load=True)
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(choices))
        replacement = choices[0]["id"]
        for actor, selection in (("pilot:B", replacement), ("pilot:A", "unissued-replacement")):
            assert_rejected_action_preserves_state_hash(self, game, actor, {
                "action_id": "choose", "replacement": selection,
            })
        self._accept(game, replacement=replacement)
        self.assertEqual("priority", game.state.pending_decision.kind)
        pending, = game.state.stack
        self.assertEqual(spell.object_id, pending.card_object_id)
        self.assertEqual("exile", game.state.cards[artifact.object_id].zone)
        self.assertEqual(1, sum(e.code == "cost.sacrifice" and e.details.get("object") == artifact.ref
                                for e in game.state.events))
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in lands))
        current = game.state.cards[spell.object_id]
        rider = CastGrantRiderBinding.from_dict(current.annotations[CAST_GRANT_RIDER_FIELD])
        self.assertEqual((parent.ref, current.logical_object_id), (rider.source_ref, rider.logical_object_id))
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        game = self.replay(game, load=True)
        # The surviving Voidwalker and the grant both propose replacing the spell's departure.
        departure = self.resolve(game)
        self.assertEqual("replacement.order", departure.kind)
        self.assertEqual("resolving_entry", departure.continuation["replacement_resume_kind"])
        self.assertEqual(pending.ref, departure.continuation["stack_ref"])
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected, = [row["id"] for row in choices if row["id"].startswith("cast-grant:graveyard_exile:")]
        self._accept(game, replacement=selected)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[victims[0].object_id].zone)
        self.assertEqual("battlefield", game.state.cards[victims[1].object_id].zone)
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
        self.replay(game, load=True)

    def test_paid_attack_profile_guard_preserves_free_entry_cast(self):
        from fixture_db_support import assert_effect_profile_boundary
        from quorune.targeted_graveyard_cast_model import PAID_RELATIVE_CAST_CAPABILITY

        assert_effect_profile_boundary(
            self, name=self.paid_attack_source, owner=PAID_RELATIVE_CAST_CAPABILITY, marker="paid_relative_cast",
            prior_name="Torrential Gearhulk", prior_owner=GRAVEYARD_CAST_CAPABILITY,
        )

    def test_paid_attack_cast_owner_withdrawal_preserves_free_cast(self):
        from copy import deepcopy
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.targeted_graveyard_cast_model import PAID_RELATIVE_CAST_CAPABILITY, PAID_RELATIVE_CAST_OPERATION
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        paid, free = self.paid_attack_source, "Torrential Gearhulk"
        ready, semantics = register_card(self.db, self.registry, paid)
        self.assertTrue(ready["strict_capability_ready"], ready["blockers"])
        trigger, = semantics.programs_for_oracle(self.db.lookup(paid).oracle_id)
        self.assertEqual(PAID_RELATIVE_CAST_OPERATION, trigger.effects[0]["op"])
        self.assertNotIn(GRAVEYARD_CAST_CAPABILITY, trigger.capability_dependencies)
        self.assertIn(PAID_RELATIVE_CAST_CAPABILITY, trigger.capability_dependencies)
        for withdrawn, denied, retained in ((PAID_RELATIVE_CAST_CAPABILITY, paid, free),
                                            (GRAVEYARD_CAST_CAPABILITY, free, paid)):
            rows = deepcopy(raw)
            next(row for row in rows["capabilities"] if row["id"] == withdrawn).update(
                status="blocked", blockers=["Graveyard cast owner withdrawn"],
            )
            registry = build_verified_capability_registry(rows, declaration_source=declarations, discovered_test_ids=known)
            closure = registry.closure((withdrawn,), profile="commander_review")
            self.assertIn(f"status:{withdrawn}:blocked", closure.blockers)
            self.assertFalse(any("unverified" in reason for reason in closure.blockers))
            admitted = compile_oracle_card(self.db.lookup(retained), capability_registry=registry,
                                           capability_profile="commander_review")
            self.assertEqual("exact", admitted.status, admitted.material_residuals)
            blocked, _ = register_card(self.db, registry, denied)
            kept, _ = register_card(self.db, registry, retained)
            self.assertFalse(blocked["strict_capability_ready"], withdrawn)
            self.assertTrue(kept["strict_capability_ready"], kept["blockers"])

    def test_paid_attack_cast_decline_and_rider_mutations(self):
        from quorune import zone_object_state
        from quorune.semantic_choices import targeted_graveyard_cast as owner
        from quorune.targeted_graveyard_cast_model import PAID_RELATIVE_CAST_REWARD

        commit = owner.commit_resolving_cast
        complete = owner.PaidRelativeGraveyardCastChoiceHandler.complete

        def free_cast(host, **fields):
            return commit(host, **{**fields, "force_without_mana_cost": True})

        def pay_on_decline(handler, continuation, response, query):
            result = complete(handler, continuation, response, query)
            if response.get("choice") == "decline":
                return replace(result, prepend_effects=(PAID_RELATIVE_CAST_REWARD,))
            return result

        success = "test_paid_attack_cast_retries_payment_and_exiles_the_resolved_spell"
        decline = "test_paid_attack_cast_restricted_mana_cannot_pay_the_generic_cost"
        with patch.object(owner, "commit_resolving_cast", side_effect=free_cast) as mutant:
            self.assert_mutation_detected(type(self)(success))
            self.assertTrue(mutant.called)
        with patch.object(zone_object_state, "mark_cast_grant_rider", return_value=None) as mutant:
            self.assert_mutation_detected(type(self)(success))
            self.assertTrue(mutant.called)
        with patch.object(owner.PaidRelativeGraveyardCastChoiceHandler, "complete",
                          autospec=True, side_effect=pay_on_decline) as mutant:
            self.assert_mutation_detected(type(self)(decline))
            self.assertTrue(mutant.called)

    def _sword_scene(self, seed):
        session = self.session(seed)
        engine = session.engine
        equipment = self.add(engine, "Sword of Once and Future")
        creature = self.add(engine, "Grizzly Bears")
        creature.acquired_control_turn_count = -1
        old = self.add(engine, "Lightning Bolt", zone="graveyard", ref="sword-old")
        large = self.add(engine, "Divination", zone="graveyard", ref="sword-too-large")
        foreign = self.add(engine, "Lightning Bolt", seat="B", zone="graveyard", ref="sword-foreign")
        keep = self.add(engine, "Generic Bound Plains", zone="library", ref="sword-keep-private")
        top = self.add(engine, "Sign in Blood", zone="library", ref="sword-sorcery-top")
        for card in (equipment, top, old):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 2})
        equip, = [
            action for action in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if action["id"].startswith(f"activate:{equipment.ref}:")
        ]
        result = session.act("pilot:A", {"action_id": equip["id"], "targets": [creature.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        attached = session.state.cards[equipment.object_id]
        self.assertEqual(creature.object_id, attached.attached_to)
        self.assertEqual((4, 4), tuple(engine._numeric_stat(creature.object_id, stat)
                                      for stat in ("power", "toughness")))
        self.attack(session, [(creature, "B")])
        self.until(session, lambda current: any(item.source_object_id == equipment.object_id
                                                for item in current.state.stack))
        trigger, = session.state.stack
        self.assertEqual([], trigger.targets)
        self.assertEqual(36, session.state.players["B"].life)
        pending = self.resolve(session)
        self.assertEqual("semantic.choice", pending.kind)
        schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertEqual("ordered_partition", schema["shape"])
        for actor in "BCD":
            packet = json.dumps(session.packet(f"pilot:{actor}", full=True))
            self.assertNotIn(top.ref, packet)
            self.assertNotIn(keep.ref, packet)
        return session, top, keep, old, large, foreign

    def test_torrential_gearhulk_announces_only_its_own_instant_and_exiles_the_cast_incarnation(self):
        # 603.3d and 608.2b/g distinguish the announced instant in the
        # graveyard from that specific card's later resolving cast permission.
        s = self.session(702573017)
        source = self.add(s.engine, "Torrential Gearhulk", zone="hand")
        instant = self.add(s.engine, "Lightning Bolt", zone="graveyard", ref="gearhulk-owned-instant")
        own_sorcery = self.add(s.engine, "Divination", zone="graveyard", ref="gearhulk-owned-sorcery")
        foreign_instant = self.add(s.engine, "Lightning Bolt", seat="B", zone="graveyard", ref="gearhulk-foreign-instant")
        self.assert_closed(s, source)
        self._announce(s, source, None, mana={"C": 4, "U": 2})
        self.until(s, lambda game: game.state.pending_decision is not None
                   and game.state.pending_decision.kind == "semantic.target")
        before = authoritative_state_hash(s.state)
        for invalid in (own_sorcery, foreign_instant):
            selection = {"action_id": "choose", "targets": [invalid.ref]}
            self.assertFalse(s.act("pilot:A", selection).ok)
            self.assertEqual(before, authoritative_state_hash(s.state))
        self.target(s, "A", [instant.ref])
        free, = self._choice(s)
        s = self.replay(s, load=True)
        self._accept(s, choice="cast", cast={"cost_option": free["id"], "targets": ["B"]})
        self.assertIsNone(self.resolve(s))
        self.assertEqual(37, s.state.players["B"].life)
        self.assertEqual("exile", s.state.cards[instant.object_id].zone)
        self.assertEqual("graveyard", s.state.cards[own_sorcery.object_id].zone)
        self.assertEqual("graveyard", s.state.cards[foreign_instant.object_id].zone)
        self.replay(s, load=True)

    def test_free_graveyard_trigger_rejects_scope_changes_and_missing_exile_rider(self):
        from quorune.targeted_graveyard_cast_model import OWNED_TRIGGER_CAST_FIELD

        original = self.db.lookup("Goblin Dark-Dwellers")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(original, **options)
        trigger, = [n for n in ir.faces[0].nodes if n.event == "permanent.enter.self"]
        effect, = trigger.effects
        program = SimpleNamespace(effects=trigger.effects, event=trigger.event, active_zone=trigger.active_zone,
                                  event_condition=trigger.event_condition, handlers=(), cost_schema=None, trigger_limit=None,
                                  target_schema=trigger.target_schema, capability_dependencies=trigger.capability_dependencies)
        self.assertIn(GRAVEYARD_CAST_CAPABILITY, targeted_graveyard_cast_runtime_dependencies(program))
        for field, value in (("event", "step.begin"), ("target_schema", {**trigger.target_schema, "mana_value_max": 4}),
                             ("effects", ({**effect, "owner_relation": "any"},)),
                             ("effects", ({**effect, "exile_on_graveyard": False},)),
                             ("effects", ({**effect, OWNED_TRIGGER_CAST_FIELD: "unknown"},))):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                targeted_graveyard_cast_runtime_dependencies(SimpleNamespace(**{**vars(program), field: value}))
        for changed in (original.oracle_text.replace("3 or less", "5 or less"),
                        original.oracle_text.replace("3 or less", "3 or more"),
                        original.oracle_text.partition(" If that spell")[0]):
            self.assertNotEqual(original.oracle_text, changed)
            self.assertNotEqual("exact", compile_oracle_card(replace(original, oracle_text=changed), **options).status)

    def test_triggered_owned_cast_checks_type_value_and_controller_before_free_cast(self):
        cases = (
            ("Goblin Dark-Dwellers", {"C": 3, "R": 2}, "Divination", "Concentrate", 2),
            ("Daring Waverider", {"C": 4, "U": 2}, "Concentrate", "Tidings", 3),
            ("Victor Timely, Wily Tycoon", {"C": 4, "U": 1}, "Sol Ring", "Tidings", 0),
            ("The Dawning Archaic", None, "Divination", "Sol Ring", 2),
            ("Efreet Flamepainter", None, "Divination", "Sol Ring", 2),
            ("Seifer Almasy", None, "Divination", "Concentrate", 2),
        )
        for index, (name, mana, selected, excluded, cards) in enumerate(cases):
            with self.subTest(source=name):
                game = self.session(702573200 + index)
                source = self.add(game.engine, name, zone="hand" if mana else "battlefield")
                source.acquired_control_turn_count = -1
                target = self.add(game.engine, selected, zone="graveyard", ref="LEGAL")
                other = self.add(game.engine, excluded, zone="graveyard", ref="WRONG")
                foreign = self.add(game.engine, selected, seat="C", zone="graveyard", ref="FOREIGN")
                self.assert_closed(game, source)
                if mana:
                    self._announce(game, source, None, mana=mana)
                else:
                    scenario.prepare_checkpoint(self, game)
                    self.attack(game, [(source, "B")])
                self.until(game, lambda s: s.state.pending_decision is not None
                           and s.state.pending_decision.kind == "semantic.target")
                for wrong in (other, foreign):
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [wrong.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, "A", [target.ref])
                free, = self._choice(game)
                game = self.replay(game, load=True)
                before = len(game.state.players["A"].zones["hand"])
                self._accept(game, choice="cast", cast={"cost_option": free["id"]})
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield" if selected == "Sol Ring" else "exile",
                                 game.state.cards[target.object_id].zone)
                self.assertEqual(before + cards, len(game.state.players["A"].zones["hand"]))
                for untouched in (other, foreign):
                    self.assertEqual("graveyard", game.state.cards[untouched.object_id].zone)
                self.replay(game, load=True)

    def test_graveyard_trigger_destination_rider_uses_the_type_of_the_spell_cast(self):
        for index, (name, target_name, outcome) in enumerate((
                ("Scholar of the Lost Trove", "Sol Ring", "graveyard"),
                ("Scholar of the Lost Trove", "Divination", "exile"),
                ("Victor Timely, Wily Tycoon", "Sol Ring", "exile"))):
            with self.subTest(name=name, target=target_name):
                game = self.session(702573240 + index)
                source = self.add(game.engine, name, zone="hand")
                target = self.add(game.engine, target_name, zone="graveyard")
                creature = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
                game.state.players["B"].mana_pool["U"] = 2
                self.assert_closed(game, source)
                self._announce(game, source, None, mana={"C": 5, "U": 2})
                self.until(game, lambda s: s.state.pending_decision is not None
                           and s.state.pending_decision.kind == "semantic.target")
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [creature.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, "A", [target.ref])
                option, = self._choice(game)
                self._accept(game, choice="cast", cast={"cost_option": option["id"]})
                spell, = (item for item in game.state.stack if item.card_object_id == target.object_id)
                self.cast(game, "B", counter, [spell.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(outcome, game.state.cards[target.object_id].zone)
                self.replay(game, load=True)

    def test_sword_native_combat_surveil_then_untargeted_free_cast_and_exile_replay(self):
        session, top, keep, old, large, foreign = self._sword_scene(702573001)
        session = self.replay(session, load=True)
        self._accept(session, cards={"top": [keep.ref], "graveyard": [top.ref]})
        options = self._choice(session)
        chosen = session.state.cards[top.object_id]
        self.assertEqual({old.ref, chosen.ref}, {row["card"] for row in options})
        self.assertNotIn(keep.ref, json.dumps(options))
        selected, = [row for row in options if row["card"] == chosen.ref]
        for actor in "BCD":
            self.assertNotIn(keep.ref, json.dumps(session.packet(f"pilot:{actor}", full=True)))
        malicious = {"action_id": "choose", "choice": "cast", "cast": {
            "cost_option": selected["id"], "card": foreign.ref, "targets": ["B"],
        }}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", malicious).ok)
        self.assertFalse(session.act("pilot:B", malicious).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        self._accept(session, choice="cast", cast={
            "cost_option": selected["id"], "card": chosen.ref, "targets": ["B"],
        })
        spell, = session.state.stack
        self.assertEqual(chosen.object_id, spell.card_object_id)
        cast_card = session.state.cards[chosen.object_id]
        rider = CastGrantRiderBinding.from_dict(cast_card.annotations[CAST_GRANT_RIDER_FIELD])
        self.assertEqual(("A", "A", cast_card.logical_object_id), (rider.caster, rider.owner, rider.logical_object_id))
        self.assertIsNone(self.resolve(session))
        self.assertEqual(34, session.state.players["B"].life)
        self.assertEqual("exile", session.state.cards[chosen.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[large.object_id].zone)
        self.assertEqual("library", session.state.cards[keep.object_id].zone)
        self.replay(session, load=True)

    def test_sword_native_decline_preserves_surveil_and_graveyard(self):
        session, top, keep, old, _large, _foreign = self._sword_scene(702573002)
        self._accept(session, cards={"top": [top.ref, keep.ref], "graveyard": []})
        option, = self._choice(session)
        self.assertEqual(old.ref, option["card"])
        self._accept(session, choice="decline")
        self.assertEqual("library", session.state.cards[top.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[old.object_id].zone)
        self.assertFalse(session.state.stack)
        self.replay(session, load=True)

    def test_sword_requires_surveil_then_exact_equipped_combat_scope_and_cast_bound(self):
        record = self.db.lookup("Sword of Once and Future", fuzzy=False)

        def compile_current(text):
            return compile_oracle_card(replace(record, oracle_text=text),
                                       capability_registry=self.registry, capability_profile="commander_review")

        def assert_exact():
            ir = compile_current(record.oracle_text)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = [node for face in ir.faces for node in face.nodes if node.event == "damage.dealt"]
            self.assertEqual(surveil_graveyard_cast_effects(), tuple(node.effects))
            self.assertIsNone(node.target_schema)
            return node

        node = assert_exact()
        for original, substitute in (
            ("combat damage to a player", "combat damage to a planeswalker"),
            ("surveil 2", "surveil 1"),
            ("mana value 2", "mana value 3"),
            ("exile it instead", "return it to your hand instead"),
        ):
            with self.subTest(original=original):
                self.assertNotEqual("exact", compile_current(record.oracle_text.replace(original, substitute)).status)
        with patch("quorune.compiler.targeted_graveyard_cast_templates._SURVEIL_AND_CAST") as regex:
            regex.fullmatch.return_value = None
            with self.assertRaises(AssertionError):
                assert_exact()
        with self.assertRaises(ValueError):
            validate_graveyard_cast_effect({**node.effects[-1], GRAVEYARD_CAST_MAXIMUM: 2.0})
        altered = SimpleNamespace(
            effects=tuple(reversed(node.effects)), target_schema=None, event="damage.dealt", active_zone="battlefield",
            coverage=node.mechanics, cost_schema=None, handlers=(), event_condition=EQUIPPED_PLAYER_COMBAT_DAMAGE,
            capability_dependencies=node.capability_dependencies,
        )
        with self.assertRaises(ValueError):
            targeted_graveyard_cast_runtime_dependencies(altered)

    def test_original_memory_plunder_binds_the_borrowed_card_and_resumes_before_priority(self):
        for index, mode in enumerate(("cast", "decline", "unpayable")):
            with self.subTest(mode=mode):
                session = self.session(33886610 + index)
                engine = session.engine
                source = self.add(engine, "Memory Plunder", zone="hand")
                target = self.add(engine, "Tormenting Voice" if mode == "unpayable" else "Lightning Bolt",
                                  seat="B", zone="graveyard", ref="plunder-target")
                self.add(engine, "Lightning Bolt", zone="graveyard", ref="own-ineligible")
                self.assert_closed(session, source)
                self.assert_closed(session, target)
                if mode == "unpayable":
                    for object_id in tuple(session.state.players["A"].zones["hand"]):
                        if object_id != source.object_id:
                            engine.move_card(object_id, "exile", log=False)
                self._announce(session, source, target)
                if mode == "unpayable":
                    self.assertIsNone(self.resolve(session))
                else:
                    options = self._choice(session)
                    self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
                    command = {"action_id": "choose", "choice": "cast",
                               "cast": {"cost_option": options[0]["id"], "targets": ["C"]}}
                    before = authoritative_state_hash(session.state)
                    self.assertFalse(session.act("pilot:B", command).ok)
                    self.assertFalse(session.act("pilot:A", {**command, "cast": {**command["cast"], "card": "own-ineligible"}}).ok)
                    self.assertFalse(session.act("pilot:A", {**command, "cast": {**command["cast"], "x": 1}}).ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    session = self.replay(session, load=True)
                    if mode == "cast":
                        from quorune.semantic_choices.targeted_graveyard_cast import targeted_graveyard_cast_options

                        parent, = session.state.stack
                        snapshots = parent.context["target_snapshots"]
                        incomplete = {key: value for key, value in snapshots[target.ref].items()
                                      if key != "zone_change_counter"}
                        with patch.dict(snapshots, {target.ref: incomplete}), self.assertRaises(GameRuleError):
                            targeted_graveyard_cast_options(
                                session.engine, item=parent, actor="A",
                                effect=session.state.pending_decision.continuation["effect"],
                            )
                        life = session.state.players["C"].life
                        self._accept(session, choice="cast", cast=command["cast"])
                        spell, = session.state.stack
                        self.assertEqual(("A", target.object_id), (spell.controller, spell.card_object_id))
                        self.assertEqual("B", session.state.cards[target.object_id].owner)
                        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                        self.assertIsNone(self.resolve(session))
                        self.assertEqual(life - 3, session.state.players["C"].life)
                    else:
                        self._accept(session, choice="decline")
                self.assertIn(target.object_id, session.state.players["B"].zones["graveyard"])
                self.replay(session, load=True)

    def test_original_arcane_heist_encodes_before_priority_and_exiles_the_borrowed_spell(self):
        session = self.session(33886620)
        engine = session.engine
        source = self.add(engine, "Arcane Heist", zone="hand")
        target = self.add(engine, "Lightning Bolt", seat="B", zone="graveyard")
        next_target = self.add(engine, "Lightning Bolt", seat="B", zone="graveyard", ref="heist-copy-target")
        carrier = self.add(engine, "Generic Bound Body")
        carrier.acquired_control_turn_count = -1
        self.assert_closed(session, source)
        self._announce(session, source, target, mana={"U": 2, "C": 2})
        option, = self._choice(session)
        self._accept(session, choice="cast", cast={"cost_option": option["id"], "targets": ["C"]})
        self.assertEqual("semantic.choice", session.state.pending_decision.kind)
        self.assertEqual(target.object_id, session.state.stack[-1].card_object_id)
        borrowed = session.state.cards[target.object_id]
        rider = CastGrantRiderBinding.from_dict(borrowed.annotations[CAST_GRANT_RIDER_FIELD])
        self.assertEqual(("A", "B", borrowed.logical_object_id), (rider.caster, rider.owner, rider.logical_object_id))
        self.assertEqual("stack", session.state.cards[source.object_id].zone)
        session = self.replay(session, load=True)
        self._accept(session, cards=[carrier.ref])
        self.assertEqual("exile", session.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(session))
        self.assertIn(target.object_id, session.state.players["B"].zones["exile"])
        self.assertNotIn(CAST_GRANT_RIDER_FIELD, session.state.cards[target.object_id].annotations)
        self.attack(session, [(carrier, "B")])
        self.until(session, lambda current: any(str(item.semantic_key).startswith("builtin:cipher:")
                                                for item in current.state.stack))
        self.assertEqual("selection.exile_cast", self.resolve(session).kind)
        accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "cast", "choice": "cast",
                                           "cast": {"targets": [next_target.ref]}})
        option, = self._choice(session)
        self._accept(session, choice="cast", cast={"cost_option": option["id"], "targets": ["C"]})
        self.assertIsNone(self.resolve(session))
        self.assertIn(next_target.object_id, session.state.players["B"].zones["exile"])
        self.assertEqual("exile", session.state.cards[source.object_id].zone)
        self.replay(session, load=True)

    def test_original_graveyard_cast_entry_triggers_preserve_scope_and_destination(self):
        for index, (name, owner, color, destination) in enumerate((
            ("Impulsivity", "A", "R", "exile"), ("Chancellor of the Spires", "B", "U", "graveyard"),
        )):
            with self.subTest(source=name):
                session = self.session(33886630 + index)
                source = self.add(session.engine, name, zone="hand")
                target = self.add(session.engine, "Lightning Bolt", seat=owner, zone="graveyard")
                self.assert_closed(session, source)
                self._announce(session, source, None, mana={"C": 9, color: 4})
                self.assertEqual("semantic.target", self.resolve(session).kind)
                self._accept(session, targets=[target.ref])
                option, = self._choice(session)
                self._accept(session, choice="cast", cast={"cost_option": option["id"], "targets": ["C"]})
                self.assertIsNone(self.resolve(session))
                self.assertEqual(destination, session.state.cards[target.object_id].zone)
                self.replay(session, load=True)

    def test_borrowed_cast_cost_replacement_resumes_the_same_parent_and_pays_once(self):
        session = self.session(33886641)
        engine = session.engine
        source = self.add(engine, "Memory Plunder", zone="hand")
        target = self.add(engine, "Cascade Trial", seat="B", zone="graveyard")
        artifact = self.add(engine, "Generic Bound Mentor", ref="plunder-sacrifice")
        victim = self.add(engine, "Generic Bound Body", seat="C")
        for index in range(2):
            self.add(engine, "Dauthi Voidwalker", seat="B", ref=f"plunder-replace-{index}")
        self.assert_closed(session, source)
        self.assert_closed(session, target)
        self._announce(session, source, target)
        option, = self._choice(session)
        self.assertIn(artifact.ref, option["choice_schema"]["sacrifice_cards"]["legal_refs"])
        self._accept(session, choice="cast", cast={"cost_option": option["id"],
                     "targets": [victim.ref], "sacrifice_cards": [artifact.ref]})
        self.assertEqual("replacement.order", session.state.pending_decision.kind)
        self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[artifact.object_id].zone)
        session = self.replay(session, load=True)
        for _ in range(2):
            self.assertEqual("replacement.order", session.state.pending_decision.kind)
            option = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]
            self._accept(session, replacement=option)
        self.assertEqual("exile", session.state.cards[artifact.object_id].zone)
        self.assertEqual("stack", session.state.cards[target.object_id].zone)
        self.assertEqual(1, sum(event.code == "cost.sacrifice" and event.details.get("object") == artifact.ref
                                for event in session.state.events))
        self.assertEqual("replacement.order", self.resolve(session).kind)
        self.assertEqual(("pilot:C",), tuple(session.pending_principals()))
        option = session.packet("pilot:C", full=True)["decision"]["ctx"]["options"][0]["id"]
        selected = session.act("pilot:C", {"action_id": "choose", "replacement": option})
        self.assertTrue(selected.ok, selected.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[victim.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
        self.replay(session, load=True)


CONDUIT = "Conduit of Worlds"
CONDUIT_PROFILE = "commander_review"


class FirstPaidGraveyardCastTests(InheritedNativeFixture, unittest.TestCase):
    _choice = TargetedGraveyardCastRuntimeTests._choice
    _accept = TargetedGraveyardCastRuntimeTests._accept

    setUpClass = native_database_setup(
        filename="first-paid-graveyard-cast.sqlite3",
        sources=(
            "first-paid-graveyard-cast-cards.json",
            "opponent-spell-or-permanent-return-cards.json",
            "ability-source-counter-cards.json",
            "activation-restriction-material-cards.json",
        ),
        deck_name="First paid graveyard cast",
    )

    def offer(self, game, source, actor="A"):
        self.priority(game, actor)
        actions = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row["id"].startswith(f"activate:{source.ref}:")), None)

    def activate(self, game, source, target):
        offer = self.offer(game, source)
        self.assertIsNotNone(offer)
        command = {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"}
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        return game.state.stack[-1]

    def reject(self, game, actor, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + actor, command)

    def actions(self, game, actor="A"):
        self.priority(game, actor)
        return game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]

    def restrictions(self, game, actor="A"):
        from quorune.rules.temporary_cast_restrictions import active_temporary_cast_restrictions

        return active_temporary_cast_restrictions(game.engine, actor)

    def test_original_requires_its_exact_sorcery_timing_target_and_history_scope(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.public_history_query_model import PUBLIC_HISTORY_QUERY_CAPABILITY
        from quorune.targeted_graveyard_cast_model import (
            FIRST_PAID_GRAVEYARD_CAST_CAPABILITY, FIRST_PAID_GRAVEYARD_CAST_FIELD,
        )

        game = self.session(57300)
        source = self.add(game.engine, CONDUIT)
        self.assert_closed(game, source)
        record = self.db.lookup(CONDUIT, fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=CONDUIT_PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        activation, = (node for node in ir.faces[0].nodes if node.event == "activate")
        self.assertIn(FIRST_PAID_GRAVEYARD_CAST_CAPABILITY, activation.capability_dependencies)
        self.assertIn(PUBLIC_HISTORY_QUERY_CAPABILITY, activation.capability_dependencies)
        self.assertEqual(["land"], activation.target_schema["types_none"])
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if row.event == "activate")
        for changed in (
            replace(program, effects=[{**program.effects[0], FIRST_PAID_GRAVEYARD_CAST_FIELD: True}]),
            replace(program, target_schema={**program.target_schema, "owner": "opponent"}),
        ):
            self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                           profile=CONDUIT_PROFILE)["strict"])
        remaining = tuple(dep for dep in program.capability_dependencies if dep != PUBLIC_HISTORY_QUERY_CAPABILITY)
        closure = self.registry.closure(remaining, profile=CONDUIT_PROFILE).to_dict()
        invalid = replace(program, capability_dependencies=remaining, capability_closure=closure,
                          provenance={**program.provenance, "capability_closure_fingerprint": closure["fingerprint"]})
        self.assertIn("capability:undeclared_runtime_dependency:" + PUBLIC_HISTORY_QUERY_CAPABILITY,
                      bind_semantic_program_runtime(invalid, capability_registry=self.registry,
                                                    profile=CONDUIT_PROFILE)["blockers"])
        for text in (
            record.oracle_text.replace(" Activate only as a sorcery.", ""),
            record.oracle_text.replace("nonland permanent", "permanent"),
            record.oracle_text.replace("If you do, you can't cast additional spells this turn. ", ""),
        ):
            changed = compile_oracle_card(replace(record, oracle_text=text), capability_registry=self.registry,
                                          capability_profile=CONDUIT_PROFILE)
            self.assertNotEqual("exact", changed.status)
        with patch("quorune.compiler.loot_transform_graveyard_templates.first_paid_graveyard_source_ability_is_closed",
                   return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry,
                                                              capability_profile=CONDUIT_PROFILE).status)

    def test_actual_cast_pays_costs_locks_only_controller_and_leaves_land_play(self):
        game = self.session(57310)
        source = self.add(game.engine, CONDUIT)
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        foreign = self.add(game.engine, "Grizzly Bears", seat="D", zone="graveyard", ref="foreign-bear")
        land = self.add(game.engine, "Plains", zone="graveyard", ref="own-graveyard-land")
        other_land = self.add(game.engine, "Plains", zone="graveyard", ref="second-graveyard-land")
        instant = self.add(game.engine, "Unsummon", zone="graveyard", ref="invalid-instant-target")
        followup = self.add(game.engine, "Unsummon", zone="hand", ref="conduit-followup-spell")
        body = self.add(game.engine, "Grizzly Bears", seat="C", ref="native-bounce-target")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.add(game.engine, "Island")
        self.add(game.engine, "Island", seat="B", ref="counter-island-one")
        self.add(game.engine, "Island", seat="B", ref="counter-island-two")
        for object_id in tuple(game.state.players["A"].zones["hand"]):
            if object_id != followup.object_id:
                game.engine.move_card(object_id, "library", log=False)
        scenario.prepare_checkpoint(self, game, mana={"G": 1, "C": 1})
        offer = self.offer(game, source)
        self.assertEqual([target.ref], offer["target_schema"]["legal_refs"])
        for invalid in (foreign, land, instant):
            self.reject(game, "A", {"action_id": offer["id"], "targets": [invalid.ref], "pay": "auto"})
        ability = self.activate(game, source, target)
        options = self._choice(game)
        self.assertEqual(1, len(options))
        self.assertEqual(1, options[0]["requirements"]["G"])
        self.assertEqual(1, options[0]["requirements"]["GENERIC"])
        command = {"action_id": "choose", "choice": "cast", "cast": {"cost_option": options[0]["id"]}}
        self.reject(game, "B", command)
        self.reject(game, "A", {**command, "cast": {**command["cast"], "card": foreign.ref}})
        self.assertFalse(self.restrictions(game))
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        spell, = game.state.stack
        self.assertEqual(("spell", target.object_id, "A"), (spell.kind, spell.card_object_id, spell.controller))
        self.assertEqual(0, game.state.players["A"].mana_pool["G"])
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        restriction, = self.restrictions(game)
        self.assertEqual((ability.ref, "A"), (restriction.source_id, restriction.target_player))
        self.assertFalse(self.restrictions(game, "B"))
        self.cast(game, "B", counter, [spell.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertNotIn("cast:" + followup.ref, {row["id"] for row in self.actions(game)})
        self.reject(game, "A", {"action_id": "cast:" + followup.ref, "targets": [body.ref], "pay": "auto"})
        played = next(row for row in self.actions(game) if row.get("card") == land.ref and row["action"] == "play_land")
        self.assertTrue(game.act("pilot:A", {"action_id": played["id"]}).ok)
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.assertFalse(any(row.get("card") == other_land.ref and row["action"] == "play_land" for row in self.actions(game)))
        self.until(game, lambda current: current.state.active_player == "B")
        self.assertFalse(self.restrictions(game))
        self.cast(game, "A", followup, [body.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[body.object_id].zone)
        self.replay(game, load=True)

    def test_actual_decline_and_unpayable_cast_leave_no_permission_or_spell_lock(self):
        for payable in (False, True):
            with self.subTest(payable=payable):
                game = self.session(57320 + payable)
                source = self.add(game.engine, CONDUIT)
                target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                later = self.add(game.engine, "Grizzly Bears", zone="hand", ref="normal-hand-cast")
                self.prepare(game, mana={"G": 1, "C": 1} if payable else {})
                self.checkpoint(game)
                self.activate(game, source, target)
                if payable:
                    self._choice(game)
                    game = self.replay(game, load=True)
                    self._accept(game, choice="decline")
                else:
                    self.assertIsNone(self.resolve(game))
                self.assertFalse(self.restrictions(game))
                self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
                self.actions(game)
                self.reject(game, "A", {"action_id": "cast:" + target.ref, "from": "graveyard", "pay": "auto"})
                if payable:
                    self.cast(game, "A", later)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[later.object_id].zone)
                self.replay(game, load=True)

    def test_actual_cast_history_rechecks_after_a_prior_counter_or_a_response(self):
        for prior in (False, True):
            with self.subTest(prior=prior):
                game = self.session(57330 + prior)
                source = self.add(game.engine, CONDUIT)
                target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                body = self.add(game.engine, "Grizzly Bears", seat="C", ref="history-bounce-target")
                earlier = self.add(game.engine, "Unsummon", zone="hand")
                counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
                self.prepare(game, mana={"G": 1, "C": 1, "U": 1})
                game.state.players["B"].mana_pool["U"] = 2
                self.checkpoint(game)
                if not prior:
                    self.activate(game, source, target)
                self.cast(game, "A", earlier, [body.ref])
                spell = game.state.stack[-1]
                self.cast(game, "B", counter, [spell.ref])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[earlier.object_id].zone)
                if prior:
                    self.activate(game, source, target)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(self.restrictions(game))
                self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
                self.assertEqual(1, len([event for event in game.engine._current_turn_history("spell_cast") if event.actor == "A"]))
                self.replay(game, load=True)

    def test_actual_sorcery_timing_rejects_another_turn_or_nonempty_stack(self):
        for active in ("A", "B"):
            with self.subTest(active=active):
                game = self.session(57340 + (active == "B"))
                source = self.add(game.engine, CONDUIT)
                target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                body = self.add(game.engine, "Grizzly Bears", seat="C", ref="timing-bounce-target")
                response = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.prepare(game, active=active)
                game.state.players["B"].mana_pool["U"] = 1
                self.checkpoint(game)
                ability, = game.engine._activated_abilities(game.state.cards[source.object_id])
                if active == "A":
                    self.assertIsNotNone(self.offer(game, source))
                    self.cast(game, "B", response, [body.ref])
                self.assertIsNone(self.offer(game, source))
                self.reject(game, "A", {"action_id": f"activate:{source.ref}:{ability.ability_id}",
                                        "targets": [target.ref], "pay": "auto"})
                self.assertFalse(game.state.cards[source.object_id].tapped)
                self.replay(game, load=True)


class QuistisPaidGraveyardCastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "quistis-graveyard.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "quistis-paid-graveyard-cast-cards.json", "assist-payment-cards.json",
        )], path)
        finish_bound_native_database(cls, path, deck_name="Paid graveyard cast")

    _accept = TargetedGraveyardCastRuntimeTests._accept
    _choice = TargetedGraveyardCastRuntimeTests._choice

    def launch(self, game, source, target, *, reserve=None):
        self.assert_closed(game, source)
        self.checkpoint(game)
        self.cast_for(game, "A", source, reserve=reserve)
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self._accept(game, targets=[target.ref])

    def test_exact_quistis_entry_cast_shape_and_independent_runtime_authority(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.targeted_graveyard_cast_model import (
            ANY_TYPE_PAID_GRAVEYARD_CAST_CAPABILITY, ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD,
        )
        from test_controller_creature_keyword_absence import register_card

        record = self.db.lookup("Quistis Trepe", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(("permanent.enter.self", "any"), (node.event, node.target_schema["owner_relation"]))
        report, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = semantics.programs_for_oracle(record.oracle_id)
        remaining = tuple(dep for dep in program.capability_dependencies
                          if dep != ANY_TYPE_PAID_GRAVEYARD_CAST_CAPABILITY)
        closure = self.registry.closure(remaining, profile="commander_review").to_dict()
        without_permission = replace(
            program, capability_dependencies=remaining, capability_closure=closure,
            provenance={**program.provenance, "capability_closure_fingerprint": closure["fingerprint"]},
        )
        for changed in (replace(program, event="resolve"),
                        replace(program, effects=[{**program.effects[0], ANY_TYPE_PAID_GRAVEYARD_CAST_FIELD: True}]),
                        without_permission):
            self.assertFalse(bind_semantic_program_runtime(
                changed, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        with patch("quorune.compiler.targeted_graveyard_cast_templates.source_entry_paid_graveyard_cast_template",
                   return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                record, capability_registry=self.registry, capability_profile="commander_review",
            ).status)

    def test_actual_quistis_pays_colorless_with_colored_mana_and_counter_exiles_foreign_spell(self):
        game = self.session(1408221)
        source = self.add(game.engine, "Quistis Trepe", zone="hand")
        borrowed = self.add(game.engine, "Spatial Contortion", seat="B", zone="graveyard")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        body = self.add(game.engine, "Grizzly Bears", seat="C")
        self.assert_closed(game, borrowed)
        self.prepare(game, mana={"U":1,"C":2,"B":2})
        game.state.players["B"].mana_pool["U"] = 2
        self.launch(game, source, borrowed, reserve={"B":2})
        option, = self._choice(game)
        self.assertEqual({"C":1,"GENERIC":1}, {key:amount for key,amount in option["requirements"].items() if amount})
        before = authoritative_state_hash(game.state)
        invalid = {"action_id":"choose","choice":"cast","cast":{"cost_option":option["id"],"targets":["D"]}}
        self.assertFalse(game.act("pilot:A",invalid).ok)
        self.assertFalse(game.act("pilot:B",invalid).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self._accept(game, choice="cast", cast={"cost_option":option["id"],"targets":[body.ref]})
        spell, = game.state.stack
        current = game.state.cards[borrowed.object_id]
        self.assertEqual(("A","B","stack"), (spell.controller,current.owner,current.zone))
        rider = CastGrantRiderBinding.from_dict(current.annotations[CAST_GRANT_RIDER_FIELD])
        self.assertEqual(("A","B",current.logical_object_id),(rider.caster,rider.owner,rider.logical_object_id))
        self.assertEqual(0, game.state.players["A"].mana_pool.get("B",0))
        cast, = [event for event in game.state.events if event.code == "stack.cast" and event.details.get("object") == borrowed.ref]
        self.assertEqual(("graveyard",{"B":2}),(cast.details["from"],cast.details["payment"]))
        self.cast_for(game, "B", counter, [spell.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn(borrowed.object_id, game.state.players["B"].zones["exile"])
        self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
        self.assertNotIn(CAST_GRANT_RIDER_FIELD,game.state.cards[borrowed.object_id].annotations)
        self.replay(game, load=True)

    def test_actual_quistis_pays_mandatory_discard_and_resolves_after_source_leaves(self):
        game = self.session(1408222)
        source = self.add(game.engine, "Quistis Trepe", zone="hand")
        borrowed = self.add(game.engine, "Tormenting Voice", seat="D", zone="graveyard")
        cost = self.add(game.engine, "Shock", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, borrowed)
        self.prepare(game, mana={"U":1,"C":2,"G":2})
        game.state.players["B"].mana_pool["U"] = 1
        self.launch(game, source, borrowed, reserve={"G":2})
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand",game.state.cards[source.object_id].zone)
        option, = self._choice(game)
        self.assertIn(cost.ref, option["choice_schema"]["discard_cards"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id":"choose","choice":"cast","cast":{"cost_option":option["id"]}})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        count = len(game.state.players["A"].zones["hand"])
        self._accept(game, choice="cast", cast={"cost_option":option["id"],"discard_cards":[cost.ref]})
        self.assertEqual("graveyard",game.state.cards[cost.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(count+1,len(game.state.players["A"].zones["hand"]))
        self.assertIn(borrowed.object_id,game.state.players["D"].zones["exile"])
        self.replay(game, load=True)

    def test_actual_quistis_uses_announced_x_and_does_not_waive_a_later_cast(self):
        game = self.session(1408223)
        source = self.add(game.engine, "Quistis Trepe", zone="hand")
        borrowed = self.add(game.engine, "Blaze", zone="graveyard")
        outside = self.add(game.engine, "Shock", zone="hand")
        self.assert_closed(game, borrowed)
        self.prepare(game, mana={"U":1,"C":2,"G":4})
        self.launch(game, source, borrowed, reserve={"G":4})
        option, = self._choice(game)
        self._accept(game, choice="cast", cast={"cost_option":option["id"],"targets":["D"],"x":2})
        spell, = game.state.stack
        self.assertEqual(2,spell.x_value)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38,game.state.players["D"].life)
        self.assertEqual("exile",game.state.cards[borrowed.object_id].zone)
        self.assertEqual(1,game.state.players["A"].mana_pool.get("G",0))
        self.priority(game,"A")
        actions = game.packet("pilot:A",full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn(f"cast:{outside.ref}",{row["id"] for row in actions})
        self.replay(game, load=True)

    def test_actual_quistis_decline_and_stale_graveyard_target_leave_no_cast_permission(self):
        for stale in (False, True):
            with self.subTest(stale=stale):
                game = self.session(1408224+stale)
                source = self.add(game.engine,"Quistis Trepe",zone="hand")
                borrowed = self.add(game.engine,"Shock",seat="B",zone="graveyard")
                crypt = self.add(game.engine,"Tormod's Crypt",seat="C")
                self.prepare(game,mana={"U":1,"C":2,"G":1})
                self.launch(game,source,borrowed,reserve={"G":1})
                if stale:
                    self.priority(game,"C")
                    actions=game.packet("pilot:C",full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer,=[row for row in actions if row["id"].startswith(f"activate:{crypt.ref}:")]
                    accepted=game.act("pilot:C",{"action_id":offer["id"],"targets":["B"],"pay":"auto"})
                    self.assertTrue(accepted.ok,accepted.summary)
                    self.assertIsNone(self.resolve(game))
                else:
                    self._choice(game)
                    self._accept(game,choice="decline")
                current=game.state.cards[borrowed.object_id]
                self.assertEqual("exile" if stale else "graveyard",current.zone)
                self.assertNotIn(CAST_GRANT_RIDER_FIELD,current.annotations)
                self.assertFalse(game.state.stack)
                self.assertEqual(1,game.state.players["A"].mana_pool.get("G",0))
                self.replay(game,load=True)

    def _assist_scene(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Quistis Trepe", zone="hand")
        spell = self.add(game.engine, "Bring Down", seat="D", zone="graveyard")
        victim = self.add(game.engine, "Charging Binox", seat="C")
        helper_land = self.add(game.engine, "Generic Bound Plains", seat="B", ref="assist-helper-land")
        caster_land = self.add(game.engine, "Generic Bound Plains", seat="A", ref="assist-caster-land")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"U":1,"C":2,"G":1})
        game.state.players["B"].mana_pool["C"] = 2
        self.launch(game, source, spell, reserve={"G":1})
        option, = self._choice(game)
        helper = option["choice_schema"]["assist_helper"]
        self.assertTrue(helper["required"])
        self.assertIn("B", helper["legal_values"])
        return game, spell, victim, helper_land, caster_land, option

    def _assist_command(self, game, actor, action_id, **fields):
        result = scenario.accepted_action(self, game.act, f"pilot:{actor}", {"action_id":action_id, **fields})

    def _assist_plan(self, game, actor, land):
        context = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
        option, = [row for row in context["legal_actions"]
                   if row.get("assist_step", {}).get("source") == land.ref]
        self._assist_command(game, actor, option["id"])

    def _assist_frame(self, game, stage):
        from quorune.rules.casting.assist_frame import AssistCastFrame

        decision = game.state.pending_decision
        self.assertEqual("cast.assist", decision.kind)
        frame = AssistCastFrame.from_dict(decision.continuation)
        self.assertEqual((2, stage), (frame.schema_version, frame.stage))
        self.assertEqual([frame.actor], decision.actors)
        return frame

    def test_quistis_resolving_assist_replays_both_mana_windows_and_preserves_real_payers(self):
        from quorune.turn_history import current_turn_history_events

        game, spell, victim, helper_land, caster_land, option = self._assist_scene(1469001)
        cast = {"cost_option":option["id"], "targets":[victim.ref], "assist_helper":"B"}
        before = authoritative_state_hash(game.state)
        for changed in ({**cast, "assist_helper":"A"}, {**cast, "assist_helper":"B", "targets":["D"]}):
            refused = game.act("pilot:A", {"action_id":"choose","choice":"cast","cast":changed})
            self.assertFalse(refused.ok, refused.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self._accept(game, choice="cast", cast=cast)
        initial = self._assist_frame(game, "helper_mana")
        from quorune.rules.casting.assist_frame import AssistCastFrame

        stale = initial.to_dict()
        stale["priority_frame"]["stack_refs"][-1] = "different-parent"
        with self.assertRaisesRegex(GameRuleError, "exact original payment and parent"):
            AssistCastFrame.from_dict(stale)
        nested = initial.to_dict()
        nested["resolving_choice"]["intents"][0]["fields"]["assist_payment"] = initial.to_dict()
        with self.assertRaisesRegex(GameRuleError, "one unpaid original"):
            AssistCastFrame.from_dict(nested)
        game = self.replay(game, load=True)
        self.assertEqual(initial, self._assist_frame(game, "helper_mana"))
        self._assist_plan(game, "B", helper_land)
        self._assist_command(game, "B", "assist:finish-mana")
        second = self._assist_frame(game, "caster_mana")
        game = self.replay(game, load=True)
        self.assertEqual(second, self._assist_frame(game, "caster_mana"))
        self._assist_plan(game, "A", caster_land)
        self._assist_command(game, "A", "assist:finish-mana")
        self._assist_frame(game, "helper_payment")
        self.assertFalse(game.state.cards[helper_land.object_id].tapped)
        self.assertFalse(game.state.cards[caster_land.object_id].tapped)
        self._assist_command(game, "B", "assist:contribute", assist_amount=3, payment={"C":2,"W":1})
        self._assist_frame(game, "caster_payment")
        game = self.replay(game, load=True)
        self._assist_command(game, "A", "assist:pay", payment={"G":1})
        cast_spell, = game.state.stack
        self.assertEqual(("A",spell.object_id,[victim.ref]), (cast_spell.controller,cast_spell.card_object_id,cast_spell.targets))
        self.assertEqual("D", game.state.cards[spell.object_id].owner)
        self.assertTrue(game.state.cards[helper_land.object_id].tapped)
        self.assertTrue(game.state.cards[caster_land.object_id].tapped)
        payments = current_turn_history_events(game.state.turn_history,
            turn_sequence=game.state.turn_sequence, kind="spell_mana_spent")
        self.assertEqual([("A",3),("B",3),("A",1)], [(event.actor,event.amount) for event in payments])
        self.assertIsNone(self.resolve(game))
        self.assertIn(spell.object_id,game.state.players["D"].zones["exile"])
        self.assertIn(victim.object_id,game.state.players["C"].zones["graveyard"])
        self.replay(game, load=True)

    def test_quistis_insufficient_assist_returns_to_original_optional_choice(self):
        game, spell, victim, helper_land, caster_land, option = self._assist_scene(1469002)
        self._accept(game, choice="cast", cast={"cost_option":option["id"],"targets":[victim.ref],"assist_helper":"B"})
        self._assist_command(game, "B", "assist:finish-mana")
        self._assist_command(game, "A", "assist:finish-mana")
        self._assist_frame(game, "helper_payment")
        self._assist_command(game, "B", "assist:contribute", assist_amount=0)
        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self.assertEqual(["A"], game.state.pending_decision.actors)
        self.assertEqual("graveyard",game.state.cards[spell.object_id].zone)
        self.assertFalse(game.state.cards[helper_land.object_id].tapped)
        self.assertFalse(game.state.cards[caster_land.object_id].tapped)
        self._accept(game, choice="decline")
        self.assertFalse(game.state.stack)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertEqual(2, game.state.players["B"].mana_pool["C"])
        self.replay(game, load=True)

    def test_quistis_assist_quote_mutation_loses_only_the_nested_offer(self):
        game = self.session(1469003)
        source = self.add(game.engine, "Quistis Trepe", zone="hand")
        spell = self.add(game.engine, "Bring Down", seat="D", zone="graveyard")
        self.add(game.engine, "Charging Binox", seat="C")
        self.add(game.engine, "Generic Bound Plains", seat="B", ref="mutation-assist-helper")
        self.prepare(game, mana={"U":1,"C":2,"G":1})
        game.state.players["B"].mana_pool["C"] = 2
        self.launch(game, source, spell, reserve={"G":1})
        with patch("quorune.rules.casting.resolving_assist.current_resolving_assist", return_value=None):
            self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertEqual(2, game.state.players["B"].mana_pool["C"])


class OriginalOwnedSubtypeGraveyardPlayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        specs = [
            ("Nutshell Curator", "Creature — Squirrel Druid", "{2}{G}", 3, ["G"], "2", "4",
             "{G}: You may play target Squirrel card from your graveyard without paying its mana cost."),
            ("Run the Canopy", "Kindred Sorcery — Squirrel", "{8}{G}", 9, ["G"], None, None, "Draw a card."),
            ("Tall Nook", "Land Creature — Squirrel", "", 0, [], "1", "1", ""),
            ("Loose Granite", "Creature — Elemental", "{2}", 2, [], "2", "2", ""),
        ]
        data = {"schema_version": 1, "fixture_kind": "public_exact-list_card_data",
                "source": "Original targeted subtype spell and land play fixtures", "rulings": [],
                "cards": [
            {"oracle_id": f"00000000-0000-4000-8000-{124400 + index:012d}", "name": name, "mana_cost": mana,
             "cmc": value, "type_line": type_line, "oracle_text": oracle_text, "colors": colors,
             "color_identity": colors, "power": power, "toughness": toughness,
             "layout": "normal", "keywords": [], "legalities": {"commander": "legal"}}
            for index, (name, type_line, mana, value, colors, power, toughness, oracle_text) in enumerate(specs)]}
        fixture = folder / "targeted-subtype-play.json"
        fixture.write_text(json.dumps(data), encoding="utf-8")
        database = folder / "targeted-subtype-play.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        attach_fixture_db_deck(cls, database, 'Original subtype play')

    def _activate(self, *, kind, active="A"):
        from quorune.record import authoritative_state_hash

        game = self.session(124400)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Nutshell Curator")
        spell = self.add(game.engine, "Run the Canopy", zone="graveyard")
        land = self.add(game.engine, "Tall Nook", zone="graveyard")
        wrong = self.add(game.engine, "Loose Granite", zone="graveyard")
        foreign = self.add(game.engine, "Run the Canopy", seat="D", zone="graveyard", ref="run-the-canopy-foreign")
        chosen = spell if kind == "spell" else land
        for card in (source, spell, land):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, active=active, actor="A", mana={"G": 1})
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        command = {"action_id": offer["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        for target in (wrong, foreign):
            self.assertFalse(game.act("pilot:A", {**command, "targets": [target.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", {**command, "targets": [chosen.ref]})
        pending = self.resolve(game)
        return game, pending, chosen, source

    def test_kindred_sorcery_casts_off_turn_free_and_preserves_graveyard_destination(self):
        game, pending, chosen, _ = self._activate(kind="spell", active="B")
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        option, = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
        self.assertEqual(0, sum(option["requirements"].values()))
        game = self.replay(game, load=True)
        response = {"action_id": "choose", "choice": "cast", "cast": {"cost_option": option["id"], "card": chosen.ref}}
        self.assertFalse(game.act("pilot:B", response).ok)
        result = scenario.accepted_action(self, game.act, "pilot:A", response)
        self.assertEqual("stack", game.state.cards[chosen.object_id].zone)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[chosen.object_id].zone)
        self.replay(game, load=True)

    def test_land_option_obeys_current_turn_quota_and_commits_an_ordinary_play(self):
        game, pending, land, _ = self._activate(kind="land")
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        option, = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
        self.assertEqual("land", option["kind"])
        game = self.replay(game, load=True)
        before = game.state.players["A"].land_plays_remaining
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "cast",
                                     "cast": {"cost_option": option["id"], "card": land.ref}})
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.assertEqual(before - 1, game.state.players["A"].land_plays_remaining)
        self.assertFalse(any(item.card_object_id == land.object_id for item in game.state.stack))
        self.replay(game, load=True)
        foreign, pending, land, _ = self._activate(kind="land", active="B")
        self.assertIsNone(pending)
        self.assertEqual("graveyard", foreign.state.cards[land.object_id].zone)

    def test_graveyard_subtype_authority_and_ordinary_land_offer_mutation_are_observed(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.land_play_permissions import resolving_land_play_options
        from quorune.rules.subtype_graveyard_play import CAPABILITY

        game, pending, _, source = self._activate(kind="land")
        self.assertEqual("semantic.choice", pending.kind)
        original, = [program for program in game.engine.semantics.programs_for_oracle(source.oracle_id)
                     if CAPABILITY in program.capability_dependencies]
        kept = tuple(c for c in original.capability_dependencies if c != CAPABILITY)
        omitted = replace(original, capability_dependencies=kept,
            capability_closure=self.registry.closure(kept, profile="commander_review").to_dict())
        self.assertFalse(bind_semantic_program_runtime(
            omitted, capability_registry=self.registry, profile="commander_review")["strict"])
        def no_graveyard(host, actor, card, *, origin, **options):
            if origin == "graveyard":
                return ()
            return resolving_land_play_options(host, actor, card, origin=origin, **options)
        with patch("quorune.rules.land_play_permissions.resolving_land_play_options", side_effect=no_graveyard):
            with self.assertRaises(AssertionError):
                self.assertIsNotNone(self._activate(kind="land")[1])
