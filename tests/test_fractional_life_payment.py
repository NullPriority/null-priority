"""Pinned CR107.1/119.4b: current-payer half-life prices and distinct old formats."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
import json, unittest
from unittest.mock import patch
from quorune.fractional_quantity_model import HalfQuantitySpec
from quorune.fractional_life_payment_model import FractionalLifePaymentSpec as Spec, ResolvedFractionalLifePayment as Bound
from quorune.compiler.fractional_life_payment_templates import fractional_life_payment_from_text, recover_half_life_price_from_line

ORIGINAL = ('Recover—Pay half your life, rounded up. (When another creature is put into your graveyard '
    'from the battlefield, you may pay half your life, rounded up. If you do, return this card from '
    'your graveyard to your hand. Otherwise, exile this card.)')


class FractionalLifePaymentModelTests(unittest.TestCase):
    def test_closed_immutable_price_round_trips_with_existing_explicit_upward_half_quantity(self):
        spec = Spec(); self.assertEqual(spec, Spec.from_dict(json.loads(json.dumps(spec.to_dict()))))
        self.assertEqual(HalfQuantitySpec('up'), spec.quantity)
        with self.assertRaises(FrozenInstanceError):spec.schema_version = 2

    def test_odd_even_one_zero_and_negative_current_life_use_canonical_half_arithmetic(self):
        for current, amount in ((13, 7), (12, 6), (1, 1), (0, 0), (-1, 0), (-3, 0), (101, 51)):
            self.assertEqual(amount, Spec().amount(current))
            self.assertEqual(Bound(amount), Bound.from_dict(json.loads(json.dumps(Bound(amount).to_dict()))))
        for bad in (True, 13.0, '13', None):
            with self.assertRaises(ValueError):Spec().amount(bad)

    def test_unknown_origins_rounding_divisors_versions_and_context_selectors_reject(self):
        raw = Spec().to_dict()
        for change in ({'schema_version': True}, {'schema_version': 2}, {'kind': 'half_opponent_life'},
                {'actor': 'B'}, {'current_life': 13}, {'history': 'life_lost'}):
            with self.assertRaises(ValueError):Spec.from_dict(raw | change)
        for quantity in (HalfQuantitySpec('down'), None, 2):
            with self.assertRaises(ValueError):Spec(quantity)
        for amount in (True, -1, 1.5):
            with self.assertRaises(ValueError):Bound(amount)
        for version in (True, 2, 12, 14):
            with self.assertRaises(ValueError):Bound(0, version)

    def test_old_positive_fixed_life_and_fixed_mana_recover_codecs_keep_their_meanings(self):
        from quorune.fixed_effect_payment import FixedEffectPaymentSpec
        from quorune.recover_model import RecoverSpec
        from quorune.replacement.immutable import FrozenMap
        old = FixedEffectPaymentSpec('life', amount=7); self.assertEqual(old, FixedEffectPaymentSpec.from_dict(old.to_dict()))
        with self.assertRaises(ValueError):FixedEffectPaymentSpec('life', amount=0)
        with self.assertRaises(ValueError):FixedEffectPaymentSpec.from_dict(Bound(0).to_dict())
        with self.assertRaises(ValueError):RecoverSpec(Spec())
        mana = FixedEffectPaymentSpec('mana', requirements=FrozenMap({'GENERIC': 0, 'W': 0, 'U': 0, 'B': 1, 'R': 0, 'G': 0, 'C': 0}))
        self.assertEqual(RecoverSpec(mana), RecoverSpec.from_dict(RecoverSpec(mana).to_dict()))

    def test_fresh_downward_rounding_substitution_is_killed_after_positive_odd_price(self):
        self.assertEqual(7, Spec().amount(13))
        with patch.object(HalfQuantitySpec, 'amount', lambda spec, value: max(0, value) // 2):
            with self.assertRaises(AssertionError):self.assertEqual(7, Spec().amount(13))


class FractionalLifePaymentGrammarTests(unittest.TestCase):
    def test_complete_original_reminder_and_standalone_price_keep_exact_current_payer_role(self):
        self.assertEqual(Spec(), recover_half_life_price_from_line(ORIGINAL))
        self.assertEqual(Spec(), recover_half_life_price_from_line(ORIGINAL.split(' (')[0]))
        self.assertEqual(Spec(), fractional_life_payment_from_text('Pay half your life, rounded up'))

    def test_changed_lifecycle_rounding_owner_cost_and_material_siblings_remain_unrepresented(self):
        for text in (ORIGINAL.replace('rounded up', 'rounded down'), ORIGINAL.replace('another creature', 'a creature'),
                ORIGINAL.replace('your graveyard', 'an opponent\'s graveyard'), ORIGINAL + ' Draw a card.',
                ORIGINAL.replace('Otherwise, exile this card.', 'Otherwise, return this card to your hand.'),
                ORIGINAL.replace('half your life', 'half your starting life'), ORIGINAL.replace('Recover—', 'Recover ')):
            self.assertIsNone(recover_half_life_price_from_line(text), text)
        for text in ('Pay half that player\'s life, rounded up.', 'Pay 7 life.', 'Pay half your life, rounded up. Draw a card.'):
            self.assertIsNone(fractional_life_payment_from_text(text))


# --- Activated fractional life payment tests ---
from dataclasses import replace
import json
import unittest

import scenario_protocol_fixture as scenario
from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.abilities import ActivatedAbility
from quorune.activated_ability_descriptor import FRACTIONAL_LIFE_PAYMENT_FIELD
from quorune.card_programs.adapters import compile_card_program, compile_oracle_card
from quorune.card_programs.cost_runtime_requirements import _cost_metric_runtime_requirements
from quorune.carddb import CardDatabase
from quorune.compiler.activated_costs import (
    activated_ability_cost,
    activated_ability_cost_capabilities,
    parse_compiled_activated_abilities,
)
from quorune.continuous_effect_state import _characteristic_effect_timing
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fractional_life_payment_model import (
    FRACTIONAL_LIFE_PAYMENT_CAPABILITY,
    FractionalLifePaymentSpec,
)
from quorune.continuous_effect_values import ContinuousEffectDuration
from quorune.record import authoritative_state_hash
from quorune.rules.action_proposals import freeze_json, thaw_json
from quorune.rules.activation.availability import activation_availability
from quorune.rules.activation.commit import commit_activation
from quorune.rules.activation.fractional_life_cost import (
    ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD,
    activation_fractional_life_runtime_dependencies,
    activation_life_payment_from_proposal,
    fractional_life_amount,
    fractional_life_details,
)
from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
from quorune.rules.activation.proposal import build_activation_proposal
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.fractional_life_payment import fractional_life_payment_program_dependencies


MURDEROUS_BETRAYAL_ID = "a2fe1e2b-b621-4406-b5e0-f2eebd12c2ba"
LURKING_EVIL_ID = "81d6b42e-9c41-4d1e-bd28-4662e1fde572"
PROFILE = "commander_review"


class FractionalLifeActivationCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        path = resolve_pinned_card_db()
        if not path.exists():
            raise unittest.SkipTest(f"Pinned card DB not found: {path}")
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()

    def test_murderous_betrayal_and_lurking_evil_compile_exact_and_round_trip(self) -> None:
        expected = FractionalLifePaymentSpec()
        for name, oid, expected_template in (
            ("Murderous Betrayal", MURDEROUS_BETRAYAL_ID, "destroy-target-creature-non-b-regeneration-prohibited-v1"),
            ("Lurking Evil", LURKING_EVIL_ID, "indefinite-source-animation-v1"),
        ):
            with self.subTest(card=name):
                rec = self.db.lookup(name, fuzzy=False)
                self.assertEqual(oid, rec.oracle_id)
                abilities = parse_compiled_activated_abilities(
                    card_name=rec.name,
                    oracle_text=rec.oracle_text,
                    keywords=rec.keywords,
                )
                self.assertEqual(1, len(abilities))
                ability = abilities[0]
                self.assertTrue(ability.compiled_cost)
                self.assertEqual((), ability.uncompiled_costs)
                self.assertEqual(0, ability.life_payment)
                self.assertEqual(expected, ability.fractional_life_payment)
                self.assertEqual(ability, ActivatedAbility.from_dict(json.loads(json.dumps(ability.to_dict()))))
                self.assertEqual((FRACTIONAL_LIFE_PAYMENT_CAPABILITY,), activated_ability_cost_capabilities(ability))
                cost_schema = activated_ability_cost(ability)
                self.assertEqual(expected.to_dict(), cost_schema[FRACTIONAL_LIFE_PAYMENT_FIELD])
                compact = ability.compact(source_ref="card:1", zone="battlefield")
                self.assertEqual(expected.to_dict(), compact[FRACTIONAL_LIFE_PAYMENT_FIELD])

                ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(expected_template, node.template_id)
                self.assertTrue(node.exact)
                self.assertEqual(expected.to_dict(), node.cost[FRACTIONAL_LIFE_PAYMENT_FIELD])

                prog = compile_card_program(self.db, rec, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual((), prog.residuals)
                self.assertIn(FRACTIONAL_LIFE_PAYMENT_CAPABILITY, prog.capability_dependencies)
                self.assertEqual(["ability:ab1"], prog.trust_closure["capability_closed_ability_ids"])
                sp, = prog.abilities
                self.assertEqual((FRACTIONAL_LIFE_PAYMENT_CAPABILITY,), fractional_life_payment_program_dependencies(sp))
                self.assertEqual((FRACTIONAL_LIFE_PAYMENT_CAPABILITY,), activation_fractional_life_runtime_dependencies(sp))
                req, blockers = _cost_metric_runtime_requirements(sp)
                self.assertEqual(set(), blockers)
                self.assertIn(FRACTIONAL_LIFE_PAYMENT_CAPABILITY, req)

    def test_lurking_evil_animation_duration_is_zone_object_indefinite(self) -> None:
        rec = self.db.lookup("Lurking Evil", fuzzy=False)
        ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile=PROFILE)
        node, = ir.faces[0].nodes
        effect, = node.effects
        self.assertEqual("apply_source_characteristics_until_end_of_turn", effect["op"])
        self.assertEqual(17, effect["schema_version"])
        duration, expiry, active = _characteristic_effect_timing(None, effect, actor="A", source=None)
        self.assertEqual(ContinuousEffectDuration.ZONE_OBJECT, duration)
        self.assertIsNone(expiry)
        self.assertIsNone(active)

    def test_nearby_unsupported_wording_remains_uncompiled(self) -> None:
        bad_costs = (
            "Pay half your life, rounded down",
            "Pay half your life",
            "Pay a third of your life, rounded up",
            "Pay half your life, rounded up, Pay half your life, rounded up",
            "Pay half your life, rounded up, Pay 2 life",
            "{B} Pay half your life, rounded up",
        )
        for cost_text in bad_costs:
            with self.subTest(cost_text=cost_text):
                abilities = parse_compiled_activated_abilities(
                    card_name="Test Enchantment",
                    oracle_text=f"{cost_text}: This enchantment becomes a 4/4 Horror creature with flying.",
                    keywords=(),
                )
                self.assertEqual(1, len(abilities))
                self.assertFalse(abilities[0].compiled_cost)
                self.assertTrue(abilities[0].uncompiled_costs)

    def test_descriptor_and_runtime_dependency_validation_fail_closed(self) -> None:
        rec = self.db.lookup("Lurking Evil", fuzzy=False)
        ability, = parse_compiled_activated_abilities(
            card_name=rec.name, oracle_text=rec.oracle_text, keywords=rec.keywords,
        )
        wire = ability.to_dict()
        bad_rounding = dict(wire)
        bad_rounding[FRACTIONAL_LIFE_PAYMENT_FIELD] = {
            **wire[FRACTIONAL_LIFE_PAYMENT_FIELD],
            "quantity": {"kind": "half_quantity", "schema_version": 1, "divisor": 2, "rounding": "down"},
        }
        with self.assertRaises(ValueError):
            ActivatedAbility.from_dict(bad_rounding)
        with self.assertRaises(ValueError):
            ActivatedAbility.from_dict({**wire, "life_payment": 2})
        with self.assertRaises(ValueError):
            ActivatedAbility.from_dict({**wire, "mana_ability": True})
        with self.assertRaises(ValueError):
            ActivatedAbility.from_dict({**wire, "zones": ["graveyard"]})

        prog = compile_card_program(self.db, rec, capability_registry=self.registry, capability_profile=PROFILE)
        sp, = prog.abilities
        with self.assertRaises(ValueError):
            fractional_life_payment_program_dependencies(
                replace(sp, cost_schema={**dict(sp.cost_schema), "life_payment": 1})
            )
        with self.assertRaises(ValueError):
            fractional_life_payment_program_dependencies(
                replace(sp, effects=({"kind": "resolved_fractional_life", "schema_version": 13, "amount": 1},))
            )
        with self.assertRaises(ValueError):
            fractional_life_payment_program_dependencies(
                replace(
                    sp,
                    effects=(
                        {
                            "kind": "half_current_payer_life",
                            "schema_version": 1,
                            "quantity": {"kind": "half_quantity", "schema_version": 1, "divisor": 2, "rounding": "up"},
                        },
                    ),
                )
            )
        with self.assertRaises(ValueError):
            fractional_life_payment_program_dependencies(
                replace(sp, handlers=(*sp.handlers, sp.handlers[0]))
            )


class FractionalLifeActivationRuntimeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        path = resolve_pinned_card_db()
        if not path.exists():
            raise unittest.SkipTest(f"Pinned card DB not found: {path}")
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "m28 fractional life",
            [DeckEntry("Yasharn, Implacable Earth", 1, "commander"), DeckEntry("Swamp", 39)],
            ["Yasharn, Implacable Earth"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _actions(self, game, seat: str = "A"):
        return game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]

    def _ability_for(self, game, card):
        ability, = game.engine._activated_abilities(game.state.cards[card.object_id])
        return ability

    def test_odd_even_one_zero_and_negative_life_pricing_and_cr119_4b(self) -> None:
        game = self.session(20261230)
        evil = self.add(game.engine, "Lurking Evil", ref="evil-1")
        ability = self._ability_for(game, evil)
        for current, expected_pay in ((20, 10), (19, 10), (5, 3), (4, 2), (3, 2), (2, 1), (1, 1), (0, 0), (-5, 0)):
            with self.subTest(life=current):
                game.state.players["A"].life = current
                self.assertEqual(expected_pay, fractional_life_amount(game.engine, "A", ability))
                details = fractional_life_details(game.engine, "A", ability)
                self.assertEqual({ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD: expected_pay}, details)
                self.assertEqual(expected_pay, activation_life_payment_from_proposal(ability, details))
                self.assertEqual(("payable", None), activation_availability(game.engine, "A", evil, ability))

        # Prohibition blocks positive life payments, but CR 119.4b permits 0 life payment
        with patch("quorune.rules.cast_activation_life_prohibition.cast_activate_life_payment_prohibited", return_value=True):
            game.state.players["A"].life = 13
            self.assertEqual(("unpayable", "life_payment_prohibited"), activation_availability(game.engine, "A", evil, ability))
            game.state.players["A"].life = 0
            self.assertEqual(("payable", None), activation_availability(game.engine, "A", evil, ability))
            game.state.players["A"].life = -3
            self.assertEqual(("payable", None), activation_availability(game.engine, "A", evil, ability))

    def test_murderous_betrayal_e2e_multiplayer_wrong_actor_and_replay(self) -> None:
        game = self.session(20261231)
        betrayal = self.add(game.engine, "Murderous Betrayal", seat="A", ref="betrayal-1")
        bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="bear-1")
        knight = self.add(game.engine, "Black Knight", seat="C", ref="knight-1")
        hidden = self.add(game.engine, "Plains", seat="D", zone="hand", ref="private-d-card")
        game.state.players["A"].life = 19
        game.state.players["B"].life = 40
        game.state.players["C"].life = 40
        scenario.prepare_checkpoint(self, game, mana={"B": 2})

        ability = self._ability_for(game, betrayal)
        action_id = f"activate:{betrayal.ref}:{ability.ability_id}"
        offer, = [row for row in self._actions(game, "A") if row["id"] == action_id]
        self.assertEqual(10, offer["cost_summary"]["life"])

        # Wrong actor rejected without mutating authoritative hash
        before_hash = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:B", {"action_id": action_id, "targets": [bear.ref], "pay": "auto"})
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Black creature target rejected without mutating authoritative hash
        scenario.rejected_action(self, game.act, "pilot:A", {"action_id": action_id, "targets": [knight.ref], "pay": "auto"})
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Valid activation: pays {B}{B} and ceil(19/2)=10 life -> A at 9, B/C untouched
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action_id, "targets": [bear.ref], "pay": "auto"})
        self.assertEqual(9, game.state.players["A"].life)
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual(40, game.state.players["C"].life)
        self.assertEqual(0, game.state.players["A"].mana_pool["B"])

        # Privacy check across opponents
        for seat in ("A", "B", "C"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))

        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[knight.object_id].zone)
        self.replay(game, load=True)

    def test_lurking_evil_e2e_stale_price_loss_multiplier_and_indefinite_duration(self) -> None:
        game = self.session(20261232)
        evil = self.add(game.engine, "Lurking Evil", seat="A", ref="evil-e2e")
        ability = self._ability_for(game, evil)
        scenario.prepare_checkpoint(self, game, mana={})
        game.state.players["A"].life = 13

        # Build a genuine proposal then tamper the quoted price -> stale_fractional_life_price
        request = ActivationProposalRequest.from_submission(
            "A", {"source": evil.ref, "ability": ability.ability_id, "pay": "auto"},
        )
        proposal = build_activation_proposal(game.engine, request)
        details = thaw_json(proposal.details)
        self.assertEqual(7, details[ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD])
        stale_proposal = replace(
            proposal,
            details=freeze_json({**details, ACTIVATION_FRACTIONAL_LIFE_PROPOSAL_FIELD: 6}),
        )
        stale_hash = authoritative_state_hash(game.state)
        with self.assertRaises(ActivationProposalError) as ctx:
            commit_activation(game.engine, stale_proposal, {"pay": "auto"})
        self.assertEqual("stale_fractional_life_price", ctx.exception.reason)
        self.assertEqual(stale_hash, authoritative_state_hash(game.state))

        # Life change between proposal and commit also triggers stale_fractional_life_price
        game.state.players["A"].life = 12
        changed_hash = authoritative_state_hash(game.state)
        with self.assertRaises(ActivationProposalError) as ctx2:
            commit_activation(game.engine, proposal, {"pay": "auto"})
        self.assertEqual("stale_fractional_life_price", ctx2.exception.reason)
        self.assertEqual(changed_hash, authoritative_state_hash(game.state))

        # Life-loss multiplier doubles loss while preserving CR 119.4 cost = 7
        game.state.players["A"].life = 13
        game.engine.permissions.invalidate_current()
        game.engine._grant_priority("A")
        game.engine.pump()
        with patch(
            "quorune.semantic_runtime.life_replacements.loss_multiplier_payment",
            return_value=(14, (("double-1", "src:double"),)),
        ):
            scenario.accepted_action(
                self, game.act, "pilot:A",
                {"action_id": f"activate:{evil.ref}:{ability.ability_id}", "pay": "auto"},
            )
        self.assertEqual(-1, game.state.players["A"].life)

        # Fresh session: normal activation at odd life 13 -> pays 7 -> remaining 6, persists indefinitely
        game2 = self.session(20261233)
        evil2 = self.add(game2.engine, "Lurking Evil", seat="A", ref="evil-e2e-2")
        ability2 = self._ability_for(game2, evil2)
        scenario.prepare_checkpoint(self, game2, mana={})
        game2.state.players["A"].life = 13
        game2.engine.permissions.invalidate_current()
        game2.engine._grant_priority("A")
        game2.engine.pump()
        self.checkpoint(game2)
        action_id = f"activate:{evil2.ref}:{ability2.ability_id}"
        scenario.accepted_action(self, game2.act, "pilot:A", {"action_id": action_id, "pay": "auto"})
        self.assertEqual(6, game2.state.players["A"].life)
        self.assertIsNone(self.resolve(game2))

        data = game2.engine._effective_card_data(game2.state.cards[evil2.object_id])
        self.assertIn("Creature", data["type_line"])
        self.assertIn("Phyrexian", data["type_line"])
        self.assertIn("Horror", data["type_line"])
        self.assertEqual("4", str(data["power"]))
        self.assertEqual("4", str(data["toughness"]))
        self.assertIn("Flying", data.get("keywords", ()))

        # Advance to next turn and verify indefinite duration did NOT expire at EOT
        start_turn = game2.state.turn_sequence
        for _ in range(120):
            if game2.state.turn_sequence != start_turn:
                break
            decision = game2.state.pending_decision
            if decision is None or not decision.actors:
                break
            actor = decision.actors[0]
            if decision.kind == "combat.attackers":
                payload = {"action_id": "attack", "attacks": {}}
            elif decision.kind == "combat.blockers":
                payload = {"action_id": "block", "blocks": {}}
            elif decision.kind == "cleanup.discard":
                ctx = game2.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
                payload = {"a": "discard", "cards": [row["id"] for row in ctx["hand"][:ctx["count"]]]}
            else:
                payload = {"action_id": "pass"}
            result = game2.act(f"pilot:{actor}", payload)
            self.assertTrue(result.ok, f"{decision.kind}: {result.summary}")
        self.assertGreater(game2.state.turn_sequence, start_turn)
        after_data = game2.engine._effective_card_data(game2.state.cards[evil2.object_id])
        self.assertIn("Creature", after_data["type_line"])
        self.assertEqual("4", str(after_data["power"]))

        self.replay(game2, load=True)


if __name__ == "__main__":
    unittest.main()
