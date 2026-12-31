"""Focused unit and E2E tests for variable-mana Kicker costs and linked results.

Covers the 3 Tier 2 p2_wire_specs Packet A cards via one shared neutral owner:
- Kangee, Aerie Keeper (555f9e75-8892-4c8e-9c5e-8ab14a589118):
  Kicker {X}{2}, ETB if kicked put X feather counters on it, Bird anthem.
- Verdeloth the Ancient (8222321f-b74d-4f74-9ee7-79455433345a):
  Kicker {X}, ETB if kicked create X 1/1 green Saproling tokens, anthem.
- Emblazoned Golem (fbeafc81-1ddb-4b54-8f86-e6afd5f81db8):
  Kicker {X}, colored-unique X spending rule, enters with X +1/+1 counters.

Verifies:
- 0 new capabilities (all 13 reused capabilities trusted in all 3 profiles).
- Neutral printed-text parsing, fail-closed rejection, CR 400.7 incarnation
  invariants, CR 707.10 spell-copy propagation, non-cast exclusion.
- Real e2e_catalog_action casts via unmodified legal['actions'] with variable X
  and unkicked / X=0 negative controls.
- Exact counters, tokens, colored-mana spend count, unique privacy sentinel
  hidden, negative rollback authoritative_state_hash unchanged (re-fetching
  live card objects from game.state.cards[obj_id]), replay(load=True) hash match.
"""

from __future__ import annotations

import glob
import json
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
from quorune.carddb import CardDatabase
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.variable_kicker_effects_templates import (
    colored_unique_x_restriction_node,
    parse_variable_kicker_cost_lines,
    parse_variable_kicker_entry_counters,
    parse_variable_kicker_etb_counters,
    parse_variable_kicker_etb_tokens,
    printed_material_text,
    variable_kicker_effect_node,
    variable_kicker_effect_template,
    variable_kicker_keyword_node,
)
from quorune.continuous_effect_values import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import FrozenMap
from quorune.rules import variable_kicker_effects as owner
from quorune.rules.capabilities import load_default_capability_registry

KANGEE_NAME = "Kangee, Aerie Keeper"
KANGEE_ORACLE_ID = "555f9e75-8892-4c8e-9c5e-8ab14a589118"
KANGEE_KICKER = "Kicker {X}{2} (You may pay an additional {X}{2} as you cast this spell.)"
KANGEE_ETB = "When Kangee enters, if it was kicked, put X feather counters on it."

VERDELOTH_NAME = "Verdeloth the Ancient"
VERDELOTH_ORACLE_ID = "8222321f-b74d-4f74-9ee7-79455433345a"
VERDELOTH_KICKER = "Kicker {X} (You may pay an additional {X} as you cast this spell.)"
VERDELOTH_ETB = (
    "When Verdeloth enters, if it was kicked, create X 1/1 green Saproling creature tokens."
)

GOLEM_NAME = "Emblazoned Golem"
GOLEM_ORACLE_ID = "fbeafc81-1ddb-4b54-8f86-e6afd5f81db8"
GOLEM_KICKER = "Kicker {X} (You may pay an additional {X} as you cast this spell.)"
GOLEM_RESTRICTION = (
    "Spend only colored mana on X. No more than one mana of each color may be spent this way."
)
GOLEM_ENTRY = "If this creature was kicked, it enters with X +1/+1 counters on it."


def _material_line(line: str) -> str:
    return line.split(" (", 1)[0].strip()


class VariableKickerEffectsUnitTests(unittest.TestCase):
    def test_vkfx_reused_capabilities_trusted_across_all_three_profiles(self) -> None:
        wanted = set(
            owner.COST_DEPENDENCIES
            + owner.ETB_COUNTER_DEPENDENCIES
            + owner.ETB_TOKEN_DEPENDENCIES
            + owner.ENTRY_COUNTER_DEPENDENCIES
        )
        found: dict[str, tuple[str | None, tuple[str, ...]]] = {}
        from pathlib import Path
        repo_root = Path(__file__).resolve().parents[1]
        for path in sorted((repo_root / "quorune/rules/capability-registry-shards").glob("shard-*.json")):
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            for entry in data.get("capabilities", []):
                cid = entry.get("id")
                if cid in wanted:
                    found[cid] = (
                        entry.get("status"),
                        tuple(entry.get("supported_profiles") or ()),
                    )
        self.assertEqual(set(found), wanted)
        expected_profiles = {"traditional", "commander_duel", "commander_review"}
        for cid, (status, profiles) in found.items():
            self.assertEqual(status, "trusted", cid)
            self.assertEqual(set(profiles), expected_profiles, cid)

    def test_vkfx_printed_text_templates_parse_and_fail_closed(self) -> None:
        # Strict printed_text helper ignores oracle_text.
        self.assertEqual(
            printed_material_text(SimpleNamespace(oracle_text=KANGEE_KICKER, printed_text=None)),
            "",
        )
        self.assertEqual(
            printed_material_text(SimpleNamespace(oracle_text="ignored", printed_text=KANGEE_KICKER)),
            KANGEE_KICKER,
        )

        # Kangee ETB feather counters.
        kangee_spec = parse_variable_kicker_etb_counters(KANGEE_ETB, card_name=KANGEE_NAME)
        self.assertEqual(kangee_spec, owner.VariableKickerCounterSpec(counter_name="feather"))
        kangee_tpl = variable_kicker_effect_template(KANGEE_ETB, card_name=KANGEE_NAME)
        self.assertIsNotNone(kangee_tpl)
        self.assertEqual(kangee_tpl[0], owner.TEMPLATE_ETB_COUNTERS)

        # Verdeloth ETB Saproling tokens.
        verdeloth_spec = parse_variable_kicker_etb_tokens(VERDELOTH_ETB, card_name=VERDELOTH_NAME)
        self.assertEqual(
            verdeloth_spec,
            owner.VariableKickerTokenSpec(
                power=1,
                toughness=1,
                colors=("G",),
                subtypes=("Saproling",),
            ),
        )
        verdeloth_tpl = variable_kicker_effect_template(VERDELOTH_ETB, card_name=VERDELOTH_NAME)
        self.assertIsNotNone(verdeloth_tpl)
        self.assertEqual(verdeloth_tpl[0], owner.TEMPLATE_ETB_TOKENS)

        # Emblazoned Golem self-entry +1/+1 counters.
        golem_spec = parse_variable_kicker_entry_counters(GOLEM_ENTRY)
        self.assertEqual(golem_spec, owner.VariableKickerCounterSpec(counter_name="+1/+1"))
        golem_tpl = variable_kicker_effect_template(GOLEM_ENTRY)
        self.assertIsNotNone(golem_tpl)
        self.assertEqual(golem_tpl[0], owner.TEMPLATE_ENTRY_COUNTERS)

        # Sibling restriction line toggles colored_unique_x_only purely from text.
        golem_cost = parse_variable_kicker_cost_lines(
            lines=(GOLEM_KICKER, GOLEM_RESTRICTION, GOLEM_ENTRY),
            material_line=_material_line(GOLEM_KICKER),
            oracle_line=GOLEM_KICKER,
            line_index=0,
        )
        self.assertIsNotNone(golem_cost)
        self.assertTrue(golem_cost.colored_unique_x_only)

        verdeloth_cost = parse_variable_kicker_cost_lines(
            lines=(VERDELOTH_KICKER, VERDELOTH_ETB),
            material_line=_material_line(VERDELOTH_KICKER),
            oracle_line=VERDELOTH_KICKER,
            line_index=0,
        )
        self.assertIsNotNone(verdeloth_cost)
        self.assertFalse(verdeloth_cost.colored_unique_x_only)

        # Fail closed on non-permanent, mismatched name, and malformed clauses.
        self.assertIsNone(
            parse_variable_kicker_etb_counters(KANGEE_ETB, card_name=KANGEE_NAME, source_is_permanent=False)
        )
        self.assertIsNone(
            parse_variable_kicker_etb_counters(KANGEE_ETB, card_name=VERDELOTH_NAME)
        )
        self.assertIsNone(
            parse_variable_kicker_etb_tokens(
                "When Verdeloth enters, if it was kicked, create X 1/1 chartreuse Saproling creature tokens.",
                card_name=VERDELOTH_NAME,
            )
        )
        self.assertIsNone(
            parse_variable_kicker_entry_counters(GOLEM_ENTRY, source_is_permanent=False)
        )

    def test_vkfx_payment_math_receipt_invariants_and_copy_propagation(self) -> None:
        kangee_cost = parse_variable_kicker_cost_lines(
            lines=(KANGEE_KICKER, KANGEE_ETB),
            material_line=_material_line(KANGEE_KICKER),
            oracle_line=KANGEE_KICKER,
            line_index=0,
        )
        assert kangee_cost is not None
        opt_x0 = owner.build_variable_kicker_cast_option(kangee_cost, chosen_x=0)
        self.assertEqual(opt_x0["requirements"]["GENERIC"], 2)
        opt_x3 = owner.build_variable_kicker_cast_option(kangee_cost, chosen_x=3)
        self.assertEqual(opt_x3["requirements"]["GENERIC"], 5)
        committed = owner.validate_variable_kicker_option_commit(kangee_cost, opt_x3, announced_x=3)
        self.assertEqual(committed["chosen_x"], 3)
        with self.assertRaises(GameRuleError):
            owner.validate_variable_kicker_option_commit(kangee_cost, opt_x3, announced_x=2)

        # Colored-unique X payment rules for Emblazoned Golem.
        golem_cost = parse_variable_kicker_cost_lines(
            lines=(GOLEM_KICKER, GOLEM_RESTRICTION, GOLEM_ENTRY),
            material_line=_material_line(GOLEM_KICKER),
            oracle_line=GOLEM_KICKER,
            line_index=0,
        )
        assert golem_cost is not None
        opt_golem = owner.build_variable_kicker_cast_option(
            golem_cost,
            chosen_x=3,
            mana_spent_on_x={"W": 1, "U": 1, "G": 1},
        )
        self.assertEqual(opt_golem["requirements"]["W"], 1)
        self.assertEqual(opt_golem["requirements"]["U"], 1)
        self.assertEqual(opt_golem["requirements"]["G"], 1)
        self.assertEqual(opt_golem["requirements"]["GENERIC"], 0)
        self.assertEqual(sum(opt_golem[owner.COLORED_UNIQUE_X_SPENT_FIELD].values()), 3)
        with self.assertRaises(GameRuleError):
            owner.build_variable_kicker_cast_option(
                golem_cost, chosen_x=2, mana_spent_on_x={"W": 2}
            )
        with self.assertRaises(GameRuleError):
            owner.build_variable_kicker_cast_option(
                golem_cost, chosen_x=1, mana_spent_on_x={"C": 1}
            )
        with self.assertRaises(GameRuleError):
            owner.build_variable_kicker_cast_option(
                golem_cost,
                chosen_x=6,
                mana_spent_on_x={"W": 1, "U": 1, "B": 1, "R": 1, "G": 1},
            )

        # Stack copy preserves variable-kicker cast fact (CR 707.10).
        stack_ctx = owner.variable_kicker_stack_context(opt_golem)
        copy_item = SimpleNamespace(kind="spell_copy", context=stack_ctx)
        copy_fact = owner.variable_kicker_fact_from_stack_item(copy_item)
        self.assertIsNotNone(copy_fact)
        self.assertEqual(copy_fact["chosen_x"], 3)
        self.assertEqual(copy_fact["mana_spent_on_x"], {"W": 1, "U": 1, "G": 1})

        # Receipt roundtrip & CR 400.7 incarnation guards.
        receipt = owner.VariableKickerEntryReceipt(
            source=ContinuousObjectIdentity("obj-1", "obj-1@3"),
            kicked=True,
            chosen_x=3,
            kicker_fingerprint=golem_cost.fingerprint,
            ability_id=golem_cost.ability_id,
            mana_spent_on_x=FrozenMap({"W": 1, "U": 1, "G": 1}),
            stack_logical_object_id="obj-1@2",
        )
        self.assertEqual(owner.VariableKickerEntryReceipt.from_dict(receipt.to_dict()), receipt)
        with self.assertRaises(ValueError):
            owner.VariableKickerEntryReceipt(
                source=ContinuousObjectIdentity("obj-1", "obj-1@3"),
                kicked=True,
                chosen_x=3,
                kicker_fingerprint=golem_cost.fingerprint,
                ability_id=golem_cost.ability_id,
                stack_logical_object_id="obj-1@3",
            )
        with self.assertRaises(ValueError):
            owner.VariableKickerEntryReceipt(
                source=ContinuousObjectIdentity("obj-1", "obj-1@3"),
                kicked=False,
                chosen_x=2,
            )

        # Self-replacement effect matches CR 614.1c shape.
        repl = owner.variable_kicker_subject_replacement_effect(
            subject_ref="obj-1",
            destination_controller="A",
            component_id="entry-0",
            counter_name="+1/+1",
            receipt=receipt,
        )
        self.assertIsNotNone(repl)
        self.assertEqual(repl.operations[0].amount, 3)

        # Non-cast entry (unpaid receipt) yields no replacement & fails intervening-if.
        unpaid = owner.VariableKickerEntryReceipt(
            source=ContinuousObjectIdentity("obj-1", "obj-1@3"),
            kicked=False,
            chosen_x=0,
        )
        self.assertIsNone(
            owner.variable_kicker_subject_replacement_effect(
                subject_ref="obj-1",
                destination_controller="A",
                component_id="entry-0",
                counter_name="+1/+1",
                receipt=unpaid,
            )
        )
        src = SimpleNamespace(object_id="obj-1", logical_object_id="obj-1@3")
        self.assertFalse(
            owner.variable_kicker_entry_condition_holds(
                owner.variable_kicker_entry_condition(),
                {"from": "graveyard", owner.VARIABLE_KICKER_ENTRY_FIELD: unpaid.to_dict()},
                source=src,
            )
        )

    def test_vkfx_node_builders_produce_exact_nodes_with_trusted_closure(self) -> None:
        registry = load_default_capability_registry()
        residuals: list = []
        span = SourceSpan(line=1, start=0, end=len(GOLEM_KICKER))
        record = SimpleNamespace(
            printed_text="\n".join((GOLEM_KICKER, GOLEM_RESTRICTION, GOLEM_ENTRY))
        )
        kw_node = variable_kicker_keyword_node(
            node_id="front:n1",
            line=GOLEM_KICKER,
            material_line=_material_line(GOLEM_KICKER),
            span=span,
            record=record,
            capability_registry=registry,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(kw_node)
        self.assertTrue(kw_node.exact)
        self.assertEqual(kw_node.template_id, owner.COST_TEMPLATE_ID)

        rest_node = colored_unique_x_restriction_node(
            node_id="front:n2",
            line=GOLEM_RESTRICTION,
            material_line=GOLEM_RESTRICTION,
            span=SourceSpan(line=2, start=0, end=len(GOLEM_RESTRICTION)),
            capability_registry=registry,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(rest_node)
        self.assertTrue(rest_node.exact)
        self.assertEqual(rest_node.template_id, owner.RESTRICTION_TEMPLATE_ID)

        entry_node = variable_kicker_effect_node(
            node_id="front:n3",
            line=GOLEM_ENTRY,
            material_line=GOLEM_ENTRY,
            span=SourceSpan(line=3, start=0, end=len(GOLEM_ENTRY)),
            capability_registry=registry,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(entry_node)
        self.assertTrue(entry_node.exact)
        self.assertEqual(entry_node.template_id, owner.TEMPLATE_ENTRY_COUNTERS)
        self.assertEqual(residuals, [])


class VariableKickerEffectsE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Variable Kicker Effects E2E",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _fixture(self) -> InheritedNativeFixture:
        fixture = InheritedNativeFixture()
        fixture.db = self.db
        fixture.registry = self.registry
        fixture.deck = self.deck
        fixture.assertTrue = self.assertTrue
        fixture.assertEqual = self.assertEqual
        return fixture

    def _pass_priority_until_empty(self, game) -> None:
        for _ in range(40):
            pending = game.state.pending_decision
            if pending is None or pending.kind != "priority":
                return
            if not game.state.stack:
                return
            principal = game.pending_principals()[0]
            pkt = game.packet(principal, full=True)
            pass_act = find_legal_action(pkt, action_id="pass")
            self.assertIsNotNone(pass_act, f"Missing pass action for {principal}")
            res = game.act(principal, {"action_id": pass_act["id"]})
            self.assertTrue(res.ok, res.summary)
        self.fail("Exceeded priority pass limit waiting for stack resolution")

    def test_vkfx_e2e_kangee_aerie_keeper_kicked_and_unkicked(self) -> None:
        card_rec = require_catalog_card(self, self.db, KANGEE_NAME)
        self.assertEqual(card_rec.oracle_id, KANGEE_ORACLE_ID)

        fixture = self._fixture()
        game = fixture.session(70233001)
        kangee = fixture.add(game.engine, card_rec.name, seat="A", zone="hand", ref="kangee-kicked")
        other_bird = fixture.add(game.engine, "Storm Crow", seat="A", zone="battlefield", ref="other-bird")
        sentinel = make_unique_sentinel("kangee-aerie-keeper", "hand-b")
        fixture.add(game.engine, "Island", seat="B", zone="hand", ref=sentinel)

        # Base {2}{W}{U} + Kicker {X}{2} with X=2 => total {6}{W}{U}.
        fixture.prepare(game, actor="A", active="A", mana={"W": 1, "U": 1, "C": 6})
        pkt = game.packet("pilot:A", full=True)
        cast_act = find_legal_action(pkt, action_id=f"cast:{kangee.ref}")
        self.assertIsNotNone(cast_act, f"Missing cast:{kangee.ref} in legal['actions']")

        # Negative rollback check: invalid X rolls back with authoritative_state_hash unchanged.
        before_hash = authoritative_state_hash(game.state)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {"action_id": cast_act["id"], "cost_option": "kicked", "x": 99, "pay": "auto"},
            ),
        )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        live_kangee = game.state.cards[kangee.object_id]
        self.assertEqual(live_kangee.zone, "hand")

        # Cast Kangee kicked with X=2.
        res = game.act(
            "pilot:A",
            {"action_id": cast_act["id"], "cost_option": "kicked", "x": 2, "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)
        self._pass_priority_until_empty(game)

        live_kangee = game.state.cards[kangee.object_id]
        live_bird = game.state.cards[other_bird.object_id]
        self.assertEqual(live_kangee.zone, "battlefield")
        self.assertEqual(live_kangee.counters.get("feather", 0), 2)
        bird_stats = game.engine._effective_card_data(live_bird)
        self.assertEqual(int(bird_stats["power"]), 3)
        self.assertEqual(int(bird_stats["toughness"]), 4)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_replay_hash_match(self, fixture, game)

        # Unkicked negative control: 0 feather counters.
        ctrl = fixture.session(70233002)
        kangee_u = fixture.add(ctrl.engine, card_rec.name, seat="A", zone="hand", ref="kangee-unkicked")
        fixture.prepare(ctrl, actor="A", active="A", mana={"W": 1, "U": 1, "C": 2})
        ctrl_pkt = ctrl.packet("pilot:A", full=True)
        ctrl_cast = find_legal_action(ctrl_pkt, action_id=f"cast:{kangee_u.ref}")
        self.assertIsNotNone(ctrl_cast)
        res_u = ctrl.act("pilot:A", {"action_id": ctrl_cast["id"], "pay": "auto"})
        self.assertTrue(res_u.ok, res_u.summary)
        self._pass_priority_until_empty(ctrl)
        self.assertEqual(ctrl.state.cards[kangee_u.object_id].counters.get("feather", 0), 0)

    def test_vkfx_e2e_verdeloth_the_ancient_kicked_and_unkicked(self) -> None:
        card_rec = require_catalog_card(self, self.db, VERDELOTH_NAME)
        self.assertEqual(card_rec.oracle_id, VERDELOTH_ORACLE_ID)

        fixture = self._fixture()
        game = fixture.session(70233003)
        verdeloth = fixture.add(game.engine, card_rec.name, seat="A", zone="hand", ref="verdeloth-kicked")
        sentinel = make_unique_sentinel("verdeloth-the-ancient", "hand-b")
        fixture.add(game.engine, "Forest", seat="B", zone="hand", ref=sentinel)

        # Base {4}{G}{G} + Kicker {X} with X=3 => total {7}{G}{G}.
        fixture.prepare(game, actor="A", active="A", mana={"G": 2, "C": 7})
        pkt = game.packet("pilot:A", full=True)
        cast_act = find_legal_action(pkt, action_id=f"cast:{verdeloth.ref}")
        self.assertIsNotNone(cast_act, f"Missing cast:{verdeloth.ref} in legal['actions']")

        # Negative rollback check: invalid X rolls back cleanly.
        before_hash = authoritative_state_hash(game.state)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {"action_id": cast_act["id"], "cost_option": "kicked", "x": -1, "pay": "auto"},
            ),
        )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(game.state.cards[verdeloth.object_id].zone, "hand")

        # Cast Verdeloth kicked with X=3.
        res = game.act(
            "pilot:A",
            {"action_id": cast_act["id"], "cost_option": "kicked", "x": 3, "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)
        self._pass_priority_until_empty(game)

        live_verdeloth = game.state.cards[verdeloth.object_id]
        self.assertEqual(live_verdeloth.zone, "battlefield")
        saprolings = [
            game.state.cards[oid]
            for oid in game.state.players["A"].zones["battlefield"]
            if game.state.cards[oid].is_token and "Saproling" in game.engine._effective_card_data(game.state.cards[oid]).get("name", "")
        ]
        self.assertEqual(len(saprolings), 3)
        for token in saprolings:
            eff = game.engine._effective_card_data(token)
            self.assertEqual(int(eff["power"]), 2)
            self.assertEqual(int(eff["toughness"]), 2)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_replay_hash_match(self, fixture, game)

        # Unkicked negative control: 0 Saproling tokens created.
        ctrl = fixture.session(70233004)
        verdeloth_u = fixture.add(ctrl.engine, card_rec.name, seat="A", zone="hand", ref="verdeloth-unkicked")
        fixture.prepare(ctrl, actor="A", active="A", mana={"G": 2, "C": 4})
        ctrl_pkt = ctrl.packet("pilot:A", full=True)
        ctrl_cast = find_legal_action(ctrl_pkt, action_id=f"cast:{verdeloth_u.ref}")
        self.assertIsNotNone(ctrl_cast)
        res_u = ctrl.act("pilot:A", {"action_id": ctrl_cast["id"], "pay": "auto"})
        self.assertTrue(res_u.ok, res_u.summary)
        self._pass_priority_until_empty(ctrl)
        tokens_u = [
            ctrl.state.cards[oid]
            for oid in ctrl.state.players["A"].zones["battlefield"]
            if ctrl.state.cards[oid].is_token
        ]
        self.assertEqual(len(tokens_u), 0)

    def test_vkfx_e2e_emblazoned_golem_colored_unique_x_kicked_and_unkicked(self) -> None:
        card_rec = require_catalog_card(self, self.db, GOLEM_NAME)
        self.assertEqual(card_rec.oracle_id, GOLEM_ORACLE_ID)

        fixture = self._fixture()
        game = fixture.session(70233005)
        golem = fixture.add(game.engine, card_rec.name, seat="A", zone="hand", ref="golem-kicked")
        sentinel = make_unique_sentinel("emblazoned-golem", "hand-b")
        fixture.add(game.engine, "Mountain", seat="B", zone="hand", ref=sentinel)

        # Base {2} (paid with {C}{C}) + Kicker {X} with X=3 paid with {W}{U}{G}.
        fixture.prepare(game, actor="A", active="A", mana={"W": 1, "U": 1, "G": 1, "C": 2})
        pkt = game.packet("pilot:A", full=True)
        cast_act = find_legal_action(pkt, action_id=f"cast:{golem.ref}")
        self.assertIsNotNone(cast_act, f"Missing cast:{golem.ref} in legal['actions']")

        # Negative rollback checks: duplicate color and colorless X spend rejected.
        before_hash = authoritative_state_hash(game.state)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": cast_act["id"],
                    "cost_option": "kicked",
                    "x": 2,
                    owner.COLORED_UNIQUE_X_SPENT_FIELD: {"W": 2},
                    "pay": "auto",
                },
            ),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(
                "pilot:A",
                {
                    "action_id": cast_act["id"],
                    "cost_option": "kicked",
                    "x": 1,
                    owner.COLORED_UNIQUE_X_SPENT_FIELD: {"C": 1},
                    "pay": "auto",
                },
            ),
        )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        self.assertEqual(game.state.cards[golem.object_id].zone, "hand")

        # Valid cast: X=3 spending one each of W, U, G.
        res = game.act(
            "pilot:A",
            {
                "action_id": cast_act["id"],
                "cost_option": "kicked",
                "x": 3,
                owner.COLORED_UNIQUE_X_SPENT_FIELD: {"W": 1, "U": 1, "G": 1},
                "pay": "auto",
            },
        )
        self.assertTrue(res.ok, res.summary)
        self._pass_priority_until_empty(game)

        live_golem = game.state.cards[golem.object_id]
        self.assertEqual(live_golem.zone, "battlefield")
        self.assertEqual(live_golem.counters.get("+1/+1", 0), 3)
        row_g = game.engine._public_object_query_result(live_golem)
        self.assertEqual(row_g.effective_power, 4)
        self.assertEqual(row_g.effective_toughness, 5)
        assert_sentinel_hidden(self, game, sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_replay_hash_match(self, fixture, game)

        # Unkicked / X=0 negative control: 0 +1/+1 counters (remains 1/2).
        ctrl = fixture.session(70233006)
        golem_u = fixture.add(ctrl.engine, card_rec.name, seat="A", zone="hand", ref="golem-unkicked")
        fixture.prepare(ctrl, actor="A", active="A", mana={"C": 2})
        ctrl_pkt = ctrl.packet("pilot:A", full=True)
        ctrl_cast = find_legal_action(ctrl_pkt, action_id=f"cast:{golem_u.ref}")
        self.assertIsNotNone(ctrl_cast)
        res_u = ctrl.act("pilot:A", {"action_id": ctrl_cast["id"], "pay": "auto"})
        self.assertTrue(res_u.ok, res_u.summary)
        self._pass_priority_until_empty(ctrl)
        live_u = ctrl.state.cards[golem_u.object_id]
        self.assertEqual(live_u.counters.get("+1/+1", 0), 0)
        row_u = ctrl.engine._public_object_query_result(live_u)
        self.assertEqual(row_u.effective_power, 1)
        self.assertEqual(row_u.effective_toughness, 2)


if __name__ == "__main__":
    unittest.main()
