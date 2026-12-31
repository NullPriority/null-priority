"""Focused unit and E2E tests for madness-paid self-entry graveyard return.

Covers:
- Grave Scrabbler (b1afaf1c-2311-4fdc-b78c-98bf1892d1de)
- CR 400.7, CR 603.3d, CR 603.4 (intervening-if), CR 608.2b, CR 702.35a/b
- WotC ruling (2021-03-19): madness cost counts as paid whenever cast via its
  madness ability, even if an effect changed the amount of mana actually paid.
- Normal cast does NOT trigger; madness cast DOES trigger targeting a creature
  card in ANY graveyard (including an opponent's graveyard) and optionally
  returning it to its OWNER's hand.
- Unique privacy sentinel hidden, negative rollback authoritative_state_hash,
  live card re-fetch after rollback, and replay(load=True) hash match.
"""

from __future__ import annotations

from dataclasses import replace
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
from quorune.cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD,
    FixedCastLifecycleSpec,
)
from quorune.compiler.etb_if_madness_paid_return_gy_templates import (
    etb_if_madness_paid_return_gy_body_template,
    etb_if_madness_paid_return_gy_node,
    etb_if_madness_paid_return_gy_template,
    parse_etb_if_madness_paid_return_gy,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.continuous_effect_values import ContinuousObjectIdentity
from quorune.madness import fixed_madness_spec
from quorune.record import authoritative_state_hash
from quorune.rules import etb_if_madness_paid_return_gy as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.zone_trigger_events import ZoneTransitionKind

CARD_NAME = "Grave Scrabbler"
CARD_ORACLE_ID = "b1afaf1c-2311-4fdc-b78c-98bf1892d1de"
MADNESS_LINE = (
    "Madness {1}{B} (If you discard this card, discard it into exile. "
    "When you do, cast it for its madness cost or put it into your graveyard.)"
)
PRINTED_ETB_LINE = (
    "When this creature enters, if its madness cost was paid, "
    "you may return target creature card from a graveyard to its owner's hand."
)
LEGACY_ETB_LINE = (
    "When Grave Scrabbler enters the battlefield, if its madness cost was paid, "
    "you may return target creature card from a graveyard to its owner's hand."
)
BODY_LINE = (
    "if its madness cost was paid, "
    "you may return target creature card from a graveyard to its owner's hand."
)


def _sample_madness_spec(cost_text: str = "{1}{B}") -> FixedCastLifecycleSpec:
    spec = fixed_madness_spec(
        material_line=MADNESS_LINE,
        oracle_line=MADNESS_LINE,
        line_index=0,
    )
    assert spec is not None
    if cost_text != spec.cost_text:
        return replace(spec, cost_text=cost_text)
    return spec


class EtbIfMadnessPaidReturnGyUnitTests(unittest.TestCase):
    def test_madness_return_template_accepts_only_the_paid_condition(self) -> None:
        compiled = etb_if_madness_paid_return_gy_template(
            PRINTED_ETB_LINE,
            source_is_permanent=True,
        )
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(
            effects,
            (
                owner.etb_if_madness_paid_return_gy_effect(
                    card_filter="creature",
                    owner_relation="any",
                    optional=True,
                ),
            ),
        )
        self.assertEqual(
            target_schema,
            {
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "any",
                "count": 1,
                "types_any": ["creature"],
            },
        )
        self.assertIn(owner.MECHANIC, mechanics)

        # Legacy card-name ETB wording and body template compile identically.
        self.assertEqual(
            etb_if_madness_paid_return_gy_template(
                LEGACY_ETB_LINE,
                card_name=CARD_NAME,
                source_is_permanent=True,
            ),
            compiled,
        )
        self.assertEqual(
            etb_if_madness_paid_return_gy_body_template(
                BODY_LINE,
                source_is_permanent=True,
            ),
            compiled,
        )

        # Closed generalizations: own graveyard, opponent graveyard, mandatory.
        own_spec = parse_etb_if_madness_paid_return_gy(
            "When this creature enters, if its madness cost was paid, "
            "return target creature card from your graveyard to your hand."
        )
        self.assertEqual(
            own_spec,
            owner.EtbIfMadnessPaidReturnGySpec(
                card_filter="creature",
                owner_relation="own",
                optional=False,
            ),
        )
        opp_spec = parse_etb_if_madness_paid_return_gy(
            "When this creature enters, if its madness cost was paid, "
            "you may return target card from an opponent's graveyard to their hand."
        )
        self.assertEqual(
            opp_spec,
            owner.EtbIfMadnessPaidReturnGySpec(
                card_filter="card",
                owner_relation="opponent",
                optional=True,
            ),
        )

        # Fail closed on non-permanent, mismatched name, and near-miss texts.
        self.assertIsNone(
            etb_if_madness_paid_return_gy_template(PRINTED_ETB_LINE, source_is_permanent=False)
        )
        self.assertIsNone(
            etb_if_madness_paid_return_gy_template(PRINTED_ETB_LINE, source_is_permanent=None)
        )
        self.assertIsNone(
            etb_if_madness_paid_return_gy_template(
                LEGACY_ETB_LINE,
                card_name="Other Creature",
                source_is_permanent=True,
            )
        )
        for bad_line in (
            # Different alternative cost keyword
            "When this creature enters, if its prowl cost was paid, you may return target creature card from a graveyard to its owner's hand.",
            "When this creature enters, if its evoke cost was paid, you may return target creature card from a graveyard to its owner's hand.",
            # Wrong destination
            "When this creature enters, if its madness cost was paid, you may return target creature card from a graveyard to the battlefield.",
            # Wrong hand owner for "a graveyard"
            "When this creature enters, if its madness cost was paid, you may return target creature card from a graveyard to your hand.",
            # Trailing rider
            PRINTED_ETB_LINE + " You lose 1 life.",
            # Plural / variable target
            "When this creature enters, if its madness cost was paid, you may return up to two target creature cards from a graveyard to their owner's hand.",
        ):
            self.assertIsNone(
                etb_if_madness_paid_return_gy_template(bad_line, source_is_permanent=True),
                f"Expected fail-closed rejection for: {bad_line!r}",
            )

    def test_madness_return_capabilities_are_trusted_in_each_profile(self) -> None:
        reg = load_default_capability_registry()
        for profile in ("traditional", "commander_duel", "commander_review"):
            missing = [
                cap
                for cap in owner.DEPENDENCIES
                if profile not in (reg.capability(cap).get("supported_profiles") or ())
            ]
            self.assertEqual(missing, [], f"Missing trusted capabilities for {profile}: {missing}")
            residuals = []
            node = etb_if_madness_paid_return_gy_node(
                node_id="front:n2",
                line=PRINTED_ETB_LINE,
                material_line=PRINTED_ETB_LINE,
                span=SourceSpan(start=0, end=len(PRINTED_ETB_LINE), line=2),
                card_name=CARD_NAME,
                source_is_permanent=True,
                capability_registry=reg,
                capability_profile=profile,
                residuals=residuals,
            )
            self.assertIsNotNone(node)
            self.assertTrue(node.lowerable)
            self.assertTrue(node.exact)
            self.assertEqual(residuals, [])
            self.assertEqual(node.event_condition, owner.madness_entry_condition())

    def test_madness_paid_fact_and_receipt_validation(self) -> None:
        spec = _sample_madness_spec()

        # Normal cast (no lifecycle) -> paid=False.
        normal_item = SimpleNamespace(kind="spell", context={"cast_origin": "hand"})
        self.assertEqual(
            owner.madness_paid_fact_from_stack_item(normal_item),
            owner.MadnessPaidFact(paid=False, cost_text=None),
        )

        # Madness cast from exile -> paid=True (even if mana spent was reduced/modified).
        madness_item = SimpleNamespace(
            kind="spell",
            context={
                FIXED_CAST_LIFECYCLE_CONTEXT_FIELD: spec.to_dict(),
                "cast_origin": "exile",
                "mana_spent_total": 0,  # e.g., cost reduction applied
            },
        )
        paid_fact = owner.madness_paid_fact_from_stack_item(madness_item)
        self.assertTrue(paid_fact.paid)
        self.assertEqual(paid_fact.cost_text, "{1}{B}")

        # Madness lifecycle with wrong origin fails closed.
        bad_origin_item = SimpleNamespace(
            kind="spell",
            context={
                FIXED_CAST_LIFECYCLE_CONTEXT_FIELD: spec.to_dict(),
                "cast_origin": "hand",
            },
        )
        with self.assertRaises(ValueError):
            owner.madness_paid_fact_from_stack_item(bad_origin_item)

        # Receipt roundtrip & incarnation invariants (CR 400.7).
        receipt = owner.MadnessEntryReceipt(
            source=ContinuousObjectIdentity("obj-1", "obj-1@3"),
            fact=paid_fact,
            stack_logical_object_id="obj-1@2",
        )
        self.assertEqual(owner.MadnessEntryReceipt.from_dict(receipt.to_dict()), receipt)
        with self.assertRaises(ValueError):
            # Paid entry without stack incarnation must fail closed.
            owner.MadnessEntryReceipt(
                source=ContinuousObjectIdentity("obj-1", "obj-1@3"),
                fact=paid_fact,
                stack_logical_object_id=None,
            )
        with self.assertRaises(ValueError):
            # Identical stack & battlefield incarnations must fail closed.
            owner.MadnessEntryReceipt(
                source=ContinuousObjectIdentity("obj-1", "obj-1@3"),
                fact=paid_fact,
                stack_logical_object_id="obj-1@3",
            )

        # Intervening-if condition checks.
        source = SimpleNamespace(object_id="obj-1", logical_object_id="obj-1@3")
        self.assertTrue(
            owner.madness_entry_condition_holds(
                owner.madness_entry_condition(),
                {"from": "stack", owner.ENTRY_FIELD: receipt.to_dict()},
                source=source,
            )
        )
        unpaid_receipt = owner.MadnessEntryReceipt(
            source=ContinuousObjectIdentity("obj-1", "obj-1@3"),
            fact=owner.MadnessPaidFact(paid=False, cost_text=None),
            stack_logical_object_id=None,
        )
        self.assertFalse(
            owner.madness_entry_condition_holds(
                owner.madness_entry_condition(),
                {"from": "graveyard", owner.ENTRY_FIELD: unpaid_receipt.to_dict()},
                source=source,
            )
        )
        with self.assertRaises(ValueError):
            # Forged paid receipt on non-stack entry must fail closed.
            owner.madness_entry_condition_holds(
                owner.madness_entry_condition(),
                {"from": "graveyard", owner.ENTRY_FIELD: receipt.to_dict()},
                source=source,
            )

        # Runtime dependency validator checks.
        eff = owner.etb_if_madness_paid_return_gy_effect()
        schema = owner.etb_if_madness_paid_return_gy_target_schema(
            owner.EtbIfMadnessPaidReturnGySpec()
        )
        self.assertEqual(
            owner.etb_if_madness_paid_return_gy_runtime_dependencies(
                SimpleNamespace(
                    event=owner.EVENT,
                    active_zone=owner.ACTIVE_ZONE,
                    event_condition=owner.madness_entry_condition(),
                    effects=(eff,),
                    target_schema=schema,
                    cost_schema=None,
                    trigger_limit=None,
                    destination=None,
                    handlers=(),
                )
            ),
            owner.DEPENDENCIES,
        )


class EtbIfMadnessPaidReturnGyE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "ETB if madness paid return GY E2E",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Swamp", 30)],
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

    def _pass_priority_until_choice_or_empty(self, game) -> str | None:
        for _ in range(40):
            pending = game.state.pending_decision
            if pending is None:
                return None
            if pending.kind == "semantic.choice":
                return pending.kind
            if pending.kind != "priority":
                return pending.kind
            if not game.state.stack and not game.state.pending_trigger_batches:
                return None
            principal = game.pending_principals()[0]
            pkt = game.packet(principal, full=True)
            pass_act = find_legal_action(pkt, action_id="pass")
            self.assertIsNotNone(pass_act, f"Missing pass action for {principal}")
            res = game.act(principal, {"action_id": pass_act["id"]})
            self.assertTrue(res.ok, res.summary)
        self.fail("Exceeded priority pass limit waiting for choice or stack resolution")

    def test_normal_cast_does_not_trigger_madness_etb(self) -> None:
        card_rec = require_catalog_card(self, self.db, CARD_NAME)
        self.assertEqual(card_rec.oracle_id, CARD_ORACLE_ID)
        card_text = (card_rec.raw or {}).get("printed_text") or card_rec.oracle_text
        etb_line = [ln.strip() for ln in card_text.splitlines() if ln.strip()][-1]
        self.assertIsNotNone(
            etb_if_madness_paid_return_gy_template(
                etb_line,
                card_name=card_rec.name,
                source_is_permanent=True,
            )
        )

        fixture = self._fixture()
        game = fixture.session(70235001)
        scrabbler = fixture.add(game.engine, card_rec.name, seat="A", zone="hand", ref="grave-scrabbler-normal")
        opp_gy_creature = fixture.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="opp-gy-bear-normal")
        hand_b_sentinel = make_unique_sentinel("grave-scrabbler-normal", "hand-b")
        fixture.add(game.engine, "Swamp", seat="B", zone="hand", ref=hand_b_sentinel)

        fixture.prepare(game, actor="A", active="A", mana={"B": 1, "C": 3})
        pkt = game.packet("pilot:A", full=True)
        cast_act = find_legal_action(pkt, action_id=f"cast:{scrabbler.ref}")
        self.assertIsNotNone(cast_act, f"Missing cast:{scrabbler.ref} in legal['actions']")
        res = game.act("pilot:A", {"action_id": cast_act["id"], "pay": "auto"})
        self.assertTrue(res.ok, res.summary)

        # Resolve normal cast; intervening-if MUST be false -> no semantic.choice prompted.
        outcome = self._pass_priority_until_choice_or_empty(game)
        self.assertNotEqual(outcome, "semantic.choice", "Normal cast must NOT trigger madness-paid ETB")
        live_scrabbler = game.state.cards[scrabbler.object_id]
        live_opp_bear = game.state.cards[opp_gy_creature.object_id]
        self.assertEqual(live_scrabbler.zone, "battlefield")
        self.assertEqual(live_opp_bear.zone, "graveyard")
        assert_sentinel_hidden(self, game, hand_b_sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_replay_hash_match(self, fixture, game)

    def test_madness_cast_returns_opponent_gy_creature_to_owner_hand_rollback_replay(self) -> None:
        card_rec = require_catalog_card(self, self.db, CARD_NAME)
        self.assertEqual(card_rec.oracle_id, CARD_ORACLE_ID)

        fixture = self._fixture()
        game = fixture.session(70235002)
        scrabbler = fixture.add(game.engine, card_rec.name, seat="A", zone="hand", ref="grave-scrabbler-madness")
        opp_gy_creature = fixture.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="opp-gy-bear-madness")
        hand_b_sentinel = make_unique_sentinel("grave-scrabbler-madness", "hand-b")
        fixture.add(game.engine, "Swamp", seat="B", zone="hand", ref=hand_b_sentinel)

        fixture.prepare(game, actor="A", active="A", mana={"B": 1, "C": 1})
        # Discard Scrabbler -> Madness replacement puts it into exile and triggers cast choice.
        game.engine.move_card(
            scrabbler.object_id,
            "graveyard",
            reason="discard",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.DISCARD,
        )
        game.engine._stabilize()
        game.engine.pump()
        live_scrabbler = game.state.cards[scrabbler.object_id]
        self.assertEqual(live_scrabbler.zone, "exile")

        outcome = self._pass_priority_until_choice_or_empty(game)
        self.assertEqual(outcome, "semantic.choice")
        pkt = game.packet("pilot:A", full=True)
        madness_act = find_legal_action(pkt, prefix="semantic.choice") or (
            dict((pkt.get("decision") or {}).get("legal_actions")[0])
        )
        res = game.act("pilot:A", {"action_id": madness_act["id"], "choice": "cast", "pay": "auto"})
        self.assertTrue(res.ok, res.summary)

        # Resolve madness-cast creature -> ETB intervening-if MUST trigger semantic.target -> optional return!
        outcome = self._pass_priority_until_choice_or_empty(game)
        if outcome == "semantic.target":
            tpkt = game.packet("pilot:A", full=True)
            tact = dict((tpkt.get("decision") or {}).get("legal_actions")[0])
            tres = game.act("pilot:A", {"action_id": tact["id"], "targets": {"g1": [opp_gy_creature.ref]}})
            if not tres.ok:
                tres = game.act("pilot:A", {"action_id": tact["id"], "targets": [opp_gy_creature.ref]})
            self.assertTrue(tres.ok, tres.summary)
            outcome = self._pass_priority_until_choice_or_empty(game)
        self.assertEqual(outcome, "semantic.choice")
        pkt = game.packet("pilot:A", full=True)
        choice_act = dict((pkt.get("decision") or {}).get("legal_actions")[0])

        # Negative rollback check: invalid decision leaves authoritative_state_hash unchanged.
        before_hash = authoritative_state_hash(game.state)
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act("pilot:A", {"action_id": choice_act["id"], "decision": "bogus"}),
        )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)
        # Re-fetch live card objects after rollback assertion.
        live_scrabbler = game.state.cards[scrabbler.object_id]
        live_opp_bear = game.state.cards[opp_gy_creature.object_id]
        self.assertEqual(live_scrabbler.zone, "battlefield")
        self.assertEqual(live_opp_bear.zone, "graveyard")

        # Accept optional return -> opponent's creature goes to OPPONENT'S hand (B), not A's!
        res = game.act("pilot:A", {"action_id": choice_act["id"], "decision": "return"})
        self.assertTrue(res.ok, res.summary)
        live_opp_bear = game.state.cards[opp_gy_creature.object_id]
        self.assertEqual(live_opp_bear.zone, "hand")
        self.assertEqual(live_opp_bear.owner, "B")
        self.assertIn(live_opp_bear.object_id, game.state.players["B"].zones["hand"])
        self.assertNotIn(live_opp_bear.object_id, game.state.players["A"].zones["hand"])

        assert_sentinel_hidden(self, game, hand_b_sentinel, ("pilot:A", "pilot:C", "pilot:D"))
        assert_replay_hash_match(self, fixture, game)


if __name__ == "__main__":
    unittest.main()
