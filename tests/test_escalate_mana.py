"""Exact Escalate quotes bind modes, targets, printed order and replay."""

from copy import deepcopy
from dataclasses import replace
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from test_controller_creature_keyword_absence import register_card
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.cast_lifecycles import jump_start_discard_cost_descriptor
from quorune.deck import DeckDefinition, DeckEntry
from quorune.escalate_mana_model import ESCALATE_MANA_CAPABILITY, ESCALATE_MANA_FIELD
from quorune.escalate_tap_model import ESCALATE_MODE_IDS, ESCALATE_TAP_FIELD, escalate_extra_modes
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.additional_zone_costs import _fixed_zone_change_selection
from quorune.rules.casting.escalate_tap_costs import repeated_escalate_cost, with_escalate_mode_cost_options
from quorune.rules.casting_additional_costs import FixedZoneChangeAdditionalCost
from quorune.rules.tap_additional_cost import FixedTapAdditionalCost
from quorune.util import mana_cost_to_vector
from scripts.build_test_database import build_fixture_database


CARD = "Collective Resistance"
PROFILE = "commander_review"
PROTECTION = {"hexproof", "indestructible"}


class EscalateManaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "escalate-mana.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "ability-source-counter-cards.json",
            fixtures / "all-kind-counter-cards.json",
            fixtures / "activation-result-views-cards.json",
            fixtures / "escalate-mana-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Escalate mana", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def scene(self, seed, *, mana, b_mana=None, shared_creature=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, CARD, zone="hand")
        artifact = self.add(game.engine, "Sol Ring", seat="B")
        enchantment = self.add(game.engine, "Hardened Scales", seat="B")
        creature = self.add(game.engine, "Ornithopter" if shared_creature else "Grizzly Bears", seat="C")
        self.assert_closed(game, spell)
        self.prepare(game, mana=mana)
        game.state.players["B"].mana_pool.update(b_mana or {})
        return game, spell, artifact, enchantment, creature

    @staticmethod
    def quote_id(modes):
        return "normal+escalate:" + ",".join(modes)

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act(f"pilot:{seat}", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def accept(self, game, command):
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def keywords(self, game, card):
        return set(game.engine._combat_keywords(game.state.cards[card.object_id]))

    def test_affordable_options_retain_green_price_and_selected_target_groups(self):
        game, spell, artifact, enchantment, creature = self.scene(70212031, mana={"C": 2, "G": 2})
        game.state.players["A"].mana_pool["W"] = 0
        self.checkpoint(game)
        offered = self.action(game, "A", spell)
        expected = tuple(group for count in (1, 2) for group in combinations(ESCALATE_MODE_IDS, count))
        options = {option["id"]: option for option in offered["cost_options"]}
        self.assertEqual({self.quote_id(group) for group in expected}, set(options))
        for selected in expected:
            quoted = options[self.quote_id(selected)]
            self.assertEqual(len(selected), quoted["requirements"]["G"])
            self.assertEqual(1, quoted["requirements"]["GENERIC"])
            target_schema = quoted["target_schema"]
            self.assertEqual(selected, tuple(target_schema["legal_modes"]))
            self.assertEqual(selected, tuple(target_schema["mode_schemas"]))
        selected = ("mode_1", "mode_3")
        command = {"action_id": offered["id"], "cost_option": self.quote_id(selected), "pay": "auto",
                   "modes": list(reversed(selected)), "targets": [artifact.ref, creature.ref]}
        self.reject(game, "D", command)
        self.reject(game, "A", {**command, "cost_option": self.quote_id(("mode_1",))})
        self.reject(game, "A", {**command, "modes": ["mode_1", "mode_1"]})
        self.reject(game, "A", {**command, "targets": [enchantment.ref, creature.ref]})
        self.reject(game, "A", {**command, "cost_option": self.quote_id(ESCALATE_MODE_IDS),
                                "modes": list(ESCALATE_MODE_IDS),
                                "targets": [artifact.ref, enchantment.ref, creature.ref]})
        self.accept(game, command)
        self.assertEqual(list(selected), game.state.stack[-1].modes)
        self.assertEqual((1, 0), tuple(game.state.players["A"].mana_pool[symbol] for symbol in ("C", "G")))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("graveyard", "battlefield"), tuple(
            game.state.cards[card.object_id].zone for card in (artifact, enchantment)
        ))
        self.assertLessEqual(PROTECTION, self.keywords(game, creature))
        self.replay(game, load=True)

    def test_paid_three_modes_resolve_legal_targets_and_grant_keywords_through_turn_end(self):
        game, spell, artifact, enchantment, creature = self.scene(
            70212032, mana={"C": 1, "G": 3}, b_mana={"U": 2},
        )
        answer = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        self.checkpoint(game)
        offered = self.action(game, "A", spell)
        command = {"action_id": offered["id"], "cost_option": self.quote_id(ESCALATE_MODE_IDS), "pay": "auto",
                   "modes": list(ESCALATE_MODE_IDS), "targets": [artifact.ref, enchantment.ref, creature.ref]}
        self.accept(game, command)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.cast(game, "B", answer, [enchantment.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[enchantment.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
        self.assertLessEqual(PROTECTION, self.keywords(game, creature))
        self.until(game, lambda g: g.state.active_player == "B")
        self.assertTrue(PROTECTION.isdisjoint(self.keywords(game, creature)))
        self.replay(game, load=True)

    def test_shared_target_is_offered_and_the_later_grant_cannot_follow_it_across_zones(self):
        game, spell, _, _, both = self.scene(70212033, mana={"C": 1, "G": 2}, shared_creature=True)
        selected = ("mode_1", "mode_3")
        self.checkpoint(game)
        offered = self.action(game, "A", spell)
        self.accept(game, {"action_id": offered["id"], "cost_option": self.quote_id(selected), "pay": "auto",
                           "modes": list(selected), "targets": [both.ref, both.ref]})
        sequence = game.state.event_sequence
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[both.object_id].zone)
        skipped = [event for event in game.state.events if event.event_id > sequence
                   and event.code == "effect.target.skipped"]
        self.assertEqual(["grant_keyword_until_end_of_turn"] * 2,
                         [event.details["operation"] for event in skipped])
        self.replay(game, load=True)

    def test_short_second_payment_preserves_private_quotes_then_single_mode_replays(self):
        game, spell, artifact, enchantment, creature = self.scene(70212035, mana={"C": 1, "G": 2})
        game.state.players["A"].mana_pool["W"] = 0
        hidden = self.add(game.engine, "Boomerang", seat="B", zone="hand")
        self.checkpoint(game)
        offered = self.action(game, "A", spell)
        triple = self.quote_id(ESCALATE_MODE_IDS)
        self.assertNotIn(triple, [row["id"] for row in offered["cost_options"]])

        def check_views(session):
            for viewer in "ABCD":
                packet = json.dumps(session.packet("pilot:" + viewer, full=True))
                self.assertEqual(viewer == "B", hidden.ref in packet)
                self.assertEqual(viewer == "A", spell.ref in packet)
                self.assertEqual(viewer == "A", self.quote_id(("mode_3",)) in packet)

        check_views(game)
        denied = {"action_id": offered["id"], "pay": "auto", "cost_option": triple,
                  "modes": list(ESCALATE_MODE_IDS), "targets": [artifact.ref, enchantment.ref, creature.ref]}
        self.reject(game, "A", denied)
        check_views(game)
        self.assertEqual(offered["cost_options"], self.action(game, "A", spell)["cost_options"])
        self.accept(game, {"action_id": offered["id"], "pay": "auto", "modes": ["mode_3"],
                           "targets": [creature.ref], "cost_option": self.quote_id(("mode_3",))})
        # auto_plan_payment's unified solver spends colorless first (0 if c == "C" else 1),
        # so from {G: 2, C: 1} paying {1}{G} spends {C: 1, G: 1} and leaves {G: 1, C: 0}.
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        before = authoritative_state_hash(game.state)
        game = self.replay(game, load=True)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(["mode_3"], game.state.stack[-1].modes)
        self.assertIsNone(self.resolve(game))
        self.assertLessEqual(PROTECTION, self.keywords(game, creature))
        self.replay(game, load=True)

    def test_repeated_fixed_selections_share_cardinality_without_discard_admission(self):
        discard = FixedZoneChangeAdditionalCost.from_descriptor(jump_start_discard_cost_descriptor())
        tap = FixedTapAdditionalCost(1, ("creature",))
        for size, expected in ((1, 0), (2, 1), (3, 2)):
            for modes in combinations(ESCALATE_MODE_IDS, size):
                repeats = escalate_extra_modes(ESCALATE_MODE_IDS, modes)
                for unit in (tap, discard):
                    descriptor = repeated_escalate_cost(unit, repeats)
                    if expected == 0:
                        self.assertIsNone(descriptor)
                    else:
                        self.assertEqual({**unit.to_descriptor(), "count": expected}, descriptor)
                        self.assertEqual(expected, type(unit).from_descriptor(descriptor).count)
                    self.assertEqual(1, unit.count)
        for invalid in (True, -1, 1.5):
            with self.assertRaises(ValueError):
                repeated_escalate_cost(discard, invalid)
        for invalid in ((), {"mode_1": True}, ("mode_2", "mode_1"), ("mode_1", "mode_1")):
            with self.assertRaises(ValueError):
                escalate_extra_modes(ESCALATE_MODE_IDS, invalid)

    def test_two_discards_require_distinct_other_cards_of_the_caster(self):
        game, spell, *_ = self.scene(70212036, mana={"G": 3, "C": 1})
        first = self.add(game.engine, "Boomerang", zone="hand")
        second = self.add(game.engine, "Ornithopter", zone="hand")
        foreign = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand")
        unit = FixedZoneChangeAdditionalCost.from_descriptor(jump_start_discard_cost_descriptor())
        count = escalate_extra_modes(ESCALATE_MODE_IDS, ESCALATE_MODE_IDS)
        cost = FixedZoneChangeAdditionalCost.from_descriptor(repeated_escalate_cost(unit, count))

        def select(refs):
            schema = {}
            result = _fixed_zone_change_selection(
                game.engine, seat="A", source_object_id=spell.object_id, cost=cost,
                cost_position=0, response={"discard_cards": refs}, hint=False,
                choice_schema=schema, option={},
            )
            self.assertEqual(2, schema["discard_cards"]["count"])
            self.assertNotIn(foreign.ref, schema["discard_cards"]["legal_refs"])
            self.assertNotIn(spell.ref, schema["discard_cards"]["legal_refs"])
            return result

        before = authoritative_state_hash(game.state)
        for refs in ([first.ref], [first.ref, first.ref], [first.ref, spell.ref], [first.ref, foreign.ref]):
            self.assertEqual((False, None), select(refs))
        valid, selection = select([second.ref, first.ref])
        self.assertTrue(valid)
        self.assertEqual([second.ref, first.ref], selection["cards"])
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_free_quotes_reject_ambiguous_or_malformed_escalate_prices(self):
        _, semantics = register_card(self.db, self.registry, CARD)
        program, = semantics.programs_for_oracle(self.db.lookup(CARD, fuzzy=False).oracle_id)
        price = program.cost_schema[ESCALATE_MANA_FIELD]
        free = {"id": "free", "requirements": mana_cost_to_vector("")[0]}
        for selected, green in ((("mode_1",), 0), (("mode_3", "mode_1"), 1), (ESCALATE_MODE_IDS, 2)):
            quote, = with_escalate_mode_cost_options(
                program, program.cost_schema, [free], {"modes": list(selected)}, hint=False,
            )
            self.assertEqual(green, quote["requirements"]["G"])
            self.assertEqual(tuple(sorted(selected)), tuple(quote["target_schema"]["modes"]))
        for invalid in (
            {**program.cost_schema, ESCALATE_TAP_FIELD: {}},
            {"escalate_discard": jump_start_discard_cost_descriptor()},
            {ESCALATE_MANA_FIELD: {**price, "schema_version": True}},
        ):
            self.assertEqual([], with_escalate_mode_cost_options(program, invalid, [free], {}, hint=True))
        self.assertEqual([], with_escalate_mode_cost_options(
            program, program.cost_schema, [free], {"modes": {"mode_1": True}}, hint=False,
        ))
        self.assertEqual(mana_cost_to_vector("")[0], free["requirements"])

    def test_free_cast_pipeline_reprices_all_seven_mode_sets_at_each_affordability_boundary(self):
        from quorune.rules.casting.costs import build_cast_cost_options
        from quorune.rules.casting.proposal import _spell_semantic_key

        game, spell, *_ = self.scene(70212037, mana={"G": 2})
        program = game.engine.semantics.get(_spell_semantic_key(self.db.lookup(CARD), None))
        self.assertIsNotNone(program)
        expected = {
            "mode_1": 0, "mode_2": 0, "mode_3": 0,
            "mode_1,mode_2": 1, "mode_1,mode_3": 1, "mode_2,mode_3": 1,
            "mode_1,mode_2,mode_3": 2,
        }
        for available in (2, 1, 0, 2):
            game.state.players["A"].mana_pool["G"] = available
            before = authoritative_state_hash(game.state)
            offers = build_cast_cost_options(
                game.engine, "A", spell, program, hint=True, force_without_mana_cost=True,
            )
            priced = {
                "without_mana_cost+escalate:" + modes: mana_cost_to_vector("{G}" * fee)[0]
                for modes, fee in expected.items() if fee <= available
            }
            self.assertEqual(len(priced), len(offers))
            self.assertEqual(priced, {offer.option_id: offer.to_dict()["requirements"] for offer in offers})
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_price_rejects_cross_bound_authorities_and_nonsequence_modes_without_mutating_input(self):
        from quorune.escalate_tap_model import ESCALATE_TAP_CAPABILITY

        _, semantics = register_card(self.db, self.registry, CARD)
        program, = semantics.programs_for_oracle(self.db.lookup(CARD, fuzzy=False).oracle_id)
        free = {"id": "free", "requirements": mana_cost_to_vector("")[0]}
        original = deepcopy(free)
        deps = (*program.capability_dependencies, ESCALATE_TAP_CAPABILITY)
        mixed = replace(program, capability_dependencies=deps, trust_level="provisional",
                        capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        self.assertEqual([], with_escalate_mode_cost_options(mixed, program.cost_schema, [free], {}, hint=True))
        for invalid in (False, 0, "", {}, {"mode_1": True}, ["mode_1", "mode_1"], ["mode_4"]):
            with self.subTest(invalid=invalid):
                self.assertEqual([], with_escalate_mode_cost_options(
                    program, program.cost_schema, [free], {"modes": invalid}, hint=True,
                ))
        # Explicitly suppressed costs are a caller decision, even with a modal program.
        self.assertEqual([free], with_escalate_mode_cost_options(program, {}, [free], {}, hint=True))
        self.assertEqual(original, free)

    def provisional_discard_program(self):
        # Derive the unregistered fixture from compiler output, including its real blockers.
        card = self.db.lookup(CARD, fuzzy=False)
        altered = replace(card, oracle_text=card.oracle_text.replace("Escalate {G}", "Escalate—Discard a card."))
        ir = compile_oracle_card(altered, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertNotEqual("exact", ir.status)
        node, = ir.faces[0].nodes
        closure = self.registry.closure(node.capability_dependencies, profile=PROFILE)
        _, semantics = register_card(self.db, self.registry, CARD)
        original, = semantics.programs_for_oracle(card.oracle_id)
        candidate = replace(
            original, trust_level="provisional", cost_schema=node.cost, target_schema=node.target_schema,
            coverage=list(node.mechanics), capability_dependencies=node.capability_dependencies,
            capability_closure=closure.to_dict(),
        )
        return altered, node, candidate

    def test_discard_producer_tracks_both_dependencies_and_stays_out_of_strict_admission(self):
        from quorune.escalate_tap_model import (
            ESCALATE_DISCARD_CAPABILITY, ESCALATE_DISCARD_FIELD, ESCALATE_DISCARD_MECHANIC,
        )
        from quorune.rules.escalate_tap_capabilities import escalate_tap_runtime_dependencies

        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        altered, node, candidate = self.provisional_discard_program()
        self.assertFalse(node.exact)
        self.assertIn(ESCALATE_DISCARD_MECHANIC, node.mechanics)
        trusted_body = set(node.mechanics) - {ESCALATE_DISCARD_MECHANIC}
        self.assertNotEqual("exact", compile_oracle_card(altered, trusted_mechanics=trusted_body).status)
        self.assertEqual({ESCALATE_DISCARD_FIELD: {
            "schema_version": 1, "mode_ids": list(ESCALATE_MODE_IDS),
        }}, node.cost)
        leaf = "casting.additional_cost.zone_change.fixed_discard"
        self.assertIn(leaf, node.capability_dependencies)
        self.assertIn(ESCALATE_DISCARD_CAPABILITY, node.capability_dependencies)
        self.assertNotIn(ESCALATE_MANA_CAPABILITY, node.capability_dependencies)
        self.assertIn("missing:" + ESCALATE_DISCARD_CAPABILITY, candidate.capability_closure["blockers"])
        self.assertFalse(bind_semantic_program_runtime(
            candidate, capability_registry=self.registry, profile=PROFILE,
        )["strict"])
        self.assertEqual((leaf, ESCALATE_DISCARD_CAPABILITY), escalate_tap_runtime_dependencies(candidate))
        base = {"id": "free", "requirements": mana_cost_to_vector("")[0]}
        offers = with_escalate_mode_cost_options(candidate, node.cost, [base], {}, hint=True)
        self.assertEqual(7, len(offers))
        for offer, count in zip(offers, (0, 0, 0, 1, 1, 1, 2), strict=True):
            self.assertEqual(base["requirements"], offer["requirements"])
            expected = [{**jump_start_discard_cost_descriptor(), "count": count}] if count else []
            self.assertEqual(expected, offer.get("_additional_option_costs", []))
        no_marker = replace(candidate, coverage=sorted(trusted_body))
        with self.assertRaises(ValueError):
            escalate_tap_runtime_dependencies(no_marker)
        self.assertFalse(with_escalate_mode_cost_options(no_marker, node.cost, [base], {}, hint=True))
        for removed in (leaf, ESCALATE_DISCARD_CAPABILITY):
            deps = tuple(dep for dep in node.capability_dependencies if dep != removed)
            damaged = replace(candidate, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
            self.assertEqual([], with_escalate_mode_cost_options(damaged, node.cost, [base], {}, hint=True))
        for change in ("Discard two cards.", "Discard a creature card.", "Discard a card at random."):
            changed = replace(altered, oracle_text=altered.oracle_text.replace("Discard a card.", change))
            rejected = compile_oracle_card(changed, **options)
            self.assertNotEqual("exact", rejected.status)
            self.assertFalse(any(ESCALATE_DISCARD_FIELD in (part.cost or {}) for part in rejected.faces[0].nodes))

    def test_discard_choice_pipeline_refuses_reuse_foreign_cards_and_unpaid_second_cost(self):
        from quorune.rules.casting.costs import build_cast_cost_options

        game, spell, artifact, enchantment, creature = self.scene(70212038, mana={"G": 0})
        first = self.add(game.engine, "Boomerang", zone="hand")
        second = self.add(game.engine, "Ornithopter", zone="hand")
        foreign = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="foreign-hand")
        _, _, candidate = self.provisional_discard_program()
        self.checkpoint(game)

        def quote(response, *, hint=False):
            return build_cast_cost_options(
                game.engine, "A", spell, candidate, response=response, hint=hint, force_without_mana_cost=True,
            )

        before = authoritative_state_hash(game.state)
        request = {"modes": list(ESCALATE_MODE_IDS), "targets": [artifact.ref, enchantment.ref, creature.ref]}
        preview, = quote(request, hint=True)
        payment = preview.to_dict()["choice_schema"]["discard_cards"]
        self.assertEqual(2, payment["count"])
        self.assertTrue({first.ref, second.ref}.issubset(payment["legal_refs"]))
        self.assertTrue({spell.ref, foreign.ref}.isdisjoint(payment["legal_refs"]))
        for viewer in "ABCD":
            view = json.dumps(game.packet("pilot:" + viewer, full=True))
            self.assertEqual(viewer == "A", first.ref in view)
            self.assertEqual(viewer == "A", second.ref in view)
            self.assertEqual(viewer == "D", foreign.ref in view)
            self.assertNotIn(preview.option_id, view)
        for refs in ([], [first.ref], [first.ref, first.ref], [first.ref, foreign.ref], [first.ref, spell.ref]):
            self.assertFalse(quote({**request, "discard_cards": refs}))
            self.assertEqual(before, authoritative_state_hash(game.state))
        single = {"modes": ["mode_1"], "targets": [artifact.ref]}
        self.assertFalse(quote({**single, "discard_cards": [first.ref]}))
        free, = quote(single)
        self.assertNotIn("discard_cards", free.to_dict().get("choice_schema", {}))
        pair = {"modes": ["mode_3", "mode_1"], "targets": [artifact.ref, creature.ref]}
        self.assertFalse(quote(pair))
        self.assertFalse(quote({**pair, "discard_cards": [second.ref, first.ref]}))
        one, = quote({**pair, "discard_cards": [first.ref]})
        self.assertEqual("without_mana_cost+escalate:mode_1,mode_3", one.option_id)
        selected, = one.to_dict()["selected_additional_costs"]
        self.assertEqual(first.ref, selected["card"])
        valid = {**request, "discard_cards": [second.ref, first.ref]}
        priced, = quote(valid)
        self.assertEqual(preview.option_id, priced.option_id)
        paid, = priced.to_dict()["selected_additional_costs"]
        self.assertEqual([second.ref, first.ref], paid["cards"])
        self.assertEqual(priced.to_dict(), quote(valid)[0].to_dict())
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_copy_preserves_locked_modes_and_uses_no_new_payment(self):
        game, spell, artifact, _, creature = self.scene(70212034, mana={"C": 1, "G": 2})
        selected = ("mode_1", "mode_3")
        self.checkpoint(game)
        offered = self.action(game, "A", spell)
        self.accept(game, {"action_id": offered["id"], "cost_option": self.quote_id(selected), "pay": "auto",
                           "modes": list(selected), "targets": [artifact.ref, creature.ref]})
        original, = game.state.stack
        before = dict(game.state.players["B"].mana_pool)
        # Exercise the canonical copy owner without admitting an unrelated copier.
        copy = game.engine._copy_stack_item(
            controller="B", target=original, targets=original.targets,
            target_groups=original.context["target_groups"], reason="Escalate copied mode fixture",
        )
        self.assertEqual(list(selected), copy.modes)
        self.checkpoint(game)
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertEqual(before, game.state.players["B"].mana_pool)
        self.assertLessEqual(PROTECTION, self.keywords(game, creature))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_exact_source_requires_escale_authority_and_free_base_retains_extra_green(self):
        card = self.db.lookup(CARD, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((0, len(card.oracle_text)), (node.span.start, node.span.end))
        self.assertIn(ESCALATE_MANA_CAPABILITY, node.capability_dependencies)
        report, semantics = register_card(self.db, self.registry, CARD)
        self.assertTrue(report["strict_capability_ready"], report)
        program, = semantics.programs_for_oracle(card.oracle_id)
        price = program.cost_schema[ESCALATE_MANA_FIELD]
        self.assertEqual(mana_cost_to_vector("{G}")[0], price["mana"])
        deps = tuple(cap for cap in program.capability_dependencies if cap != ESCALATE_MANA_CAPABILITY)
        damaged = deepcopy(program.cost_schema)
        damaged[ESCALATE_MANA_FIELD]["mana"]["G"] = True
        for candidate in (
            replace(program, cost_schema=damaged),
            replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict()),
        ):
            result = bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"])
        for old, new in (("Escalate {G}", "Escalate {G/U}"), ("Choose one or more", "Choose two or more")):
            self.assertNotEqual("exact", compile_oracle_card(
                replace(card, oracle_text=card.oracle_text.replace(old, new)), **options,
            ).status)
        free = {"id": "free", "kind": "alternative", "requirements": mana_cost_to_vector("")[0]}
        response = {"modes": list(ESCALATE_MODE_IDS)}
        quote, = with_escalate_mode_cost_options(program, program.cost_schema, [free], response, hint=False)
        self.assertEqual(mana_cost_to_vector("{G}{G}")[0], quote["requirements"])
        self.assertEqual(mana_cost_to_vector("")[0], free["requirements"])
        with patch("quorune.escalate_mana_model.EscalateManaModeSpec.additional_mana", return_value={}):
            mutant, = with_escalate_mode_cost_options(
                program, program.cost_schema, [free], response, hint=False,
            )
        self.assertNotEqual(quote["requirements"], mutant["requirements"])
