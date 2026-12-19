from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest import mock

from common import keep_all, load_assets, make_session, find_fixture_card
from quorune.abilities import parse_activated_abilities
from quorune.carddb import CardRecord
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.casting_activation_metadata import (
    LOYALTY_COST_MODIFIER_EVENT,
)


class _NoRulingsDatabase:
    @staticmethod
    def rulings(record):
        del record
        return ()


class LoyaltyAbilityRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        session.engine.state.priority_player = "A"
        return session.engine

    @staticmethod
    def card(engine, owner: str, name: str):
        return find_fixture_card(engine, owner, name)

    @staticmethod
    def prepare_main(engine, seat: str = "A") -> None:
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        engine.state.priority_player = seat
        engine.state.priority_passes = []
        engine.state.pending_decision = None

    @staticmethod
    def add_test_permanent(
        engine,
        *,
        ref: str,
        name: str,
        oracle_text: str,
        type_line: str,
        controller: str = "A",
        loyalty: int = 0,
    ) -> CardInstance:
        card = CardInstance(
            object_id=f"test-loyalty-{ref}",
            ref=ref,
            oracle_id=f"custom-token:test-loyalty-oracle-{ref}",
            printed_name=name,
            owner=controller,
            controller=controller,
            zone="battlefield",
            is_token=True,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
            counters={"loyalty": loyalty},
            annotations={
                "loyalty_initialized": True,
                "token_characteristics": {
                    "name": name,
                    "type_line": type_line,
                    "oracle_text": oracle_text,
                    "activated_abilities": [
                        ability.to_dict()
                        for ability in parse_activated_abilities(
                            card_name=name,
                            oracle_text=oracle_text,
                        )
                    ],
                },
            },
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[controller].zones["battlefield"].append(
            card.object_id
        )
        return card

    def test_contract_traces_every_cr_606_rule(self):
        root = Path(__file__).resolve().parents[1]
        contract = json.loads(
            (
                root
                / "mechanics"
                / "contracts"
                / "loyalty-abilities.json"
            ).read_text(encoding="utf-8")
        )

        self.assertEqual(
            {
                "606",
                "606.1",
                "606.2",
                "606.3",
                "606.4",
                "606.5",
                "606.6",
            },
            {
                rule_id
                for rule_id in contract["rule_references"]
                if str(rule_id).startswith("606")
            },
        )

    def test_loyalty_symbol_defines_ability_on_any_permanent(self):
        engine = self.make_engine(60601)
        relic = self.add_test_permanent(
            engine,
            ref="A-loyalty-relic",
            name="Loyalty Relic",
            type_line="Artifact",
            oracle_text="+1: Scry 1.",
        )
        self.prepare_main(engine)

        ability = engine._activated_abilities(relic)[0]
        self.assertEqual(1, ability.loyalty_delta)
        self.assertEqual(
            ("payable", None),
            engine._ability_availability("A", relic, ability),
        )

        ordinary = parse_activated_abilities(
            card_name="Ordinary Relic",
            oracle_text="{T}: Add {C}.",
        )[0]
        self.assertIsNone(ordinary.loyalty_delta)

    def test_loyalty_timing_control_and_once_per_permanent(self):
        engine = self.make_engine(60602)
        daretti = self.card(engine, "A", "Daretti, Scrap Savant")
        engine.move_card(
            daretti.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        plus, minus, _ = engine._activated_abilities(daretti)

        self.prepare_main(engine, "A")
        self.assertEqual(
            ("payable", None),
            engine._ability_availability("A", daretti, plus),
        )
        self.assertFalse(
            any(
                hint.get("s") == daretti.ref
                for hint in engine._priority_action_hints("B")["abilities"]
            )
        )

        engine.state.phase = "beginning"
        engine.state.step = "upkeep"
        self.assertEqual(
            ("unavailable", "loyalty_timing"),
            engine._ability_availability("A", daretti, plus),
        )

        self.prepare_main(engine, "A")
        engine.state.stack.append(
            StackItem(
                stack_id="S-loyalty-window",
                ref="S-loyalty-window",
                kind="spell",
                controller="B",
                label="Stack is not empty",
            )
        )
        self.assertEqual(
            ("unavailable", "loyalty_timing"),
            engine._ability_availability("A", daretti, plus),
        )

        self.prepare_main(engine, "A")
        before = daretti.counters["loyalty"]
        engine._activate(
            "A",
            {"source": daretti.ref, "ability": plus.ability_id},
        )
        self.assertEqual(before + 2, daretti.counters["loyalty"])

        engine.state.stack.clear()
        self.assertEqual(
            ("unavailable", "loyalty_already_activated"),
            engine._ability_availability("A", daretti, minus),
        )

    def test_negative_loyalty_cost_requires_enough_counters(self):
        engine = self.make_engine(60603)
        daretti = self.card(engine, "A", "Daretti, Scrap Savant")
        engine.move_card(
            daretti.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        minus = engine._activated_abilities(daretti)[1]
        self.prepare_main(engine)

        daretti.counters["loyalty"] = 1
        self.assertEqual(
            ("unpayable", "insufficient_loyalty"),
            engine._ability_availability("A", daretti, minus),
        )
        daretti.counters["loyalty"] = 2
        self.assertEqual(
            ("payable", None),
            engine._ability_availability("A", daretti, minus),
        )

    def test_raw_loyalty_cost_words_without_typed_metadata_remain_payable(self):
        engine = self.make_engine(60604)
        daretti = self.card(engine, "A", "Daretti, Scrap Savant")
        engine.move_card(
            daretti.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        self.add_test_permanent(
            engine,
            ref="A-loyalty-modifier",
            name="Loyalty Cost Modifier",
            type_line="Enchantment",
            oracle_text=(
                "Loyalty abilities you activate cost an additional "
                "+1 to activate."
            ),
        )
        self.prepare_main(engine)

        ability = engine._activated_abilities(daretti)[0]
        self.assertEqual(
            ("payable", None),
            engine._ability_availability("A", daretti, ability),
        )

    def test_visible_typed_loyalty_cost_modifier_fails_closed(self):
        from runtime_card_fixture import RuntimeCardFixture

        self.db = RuntimeCardFixture.fork(self, self.db)
        engine = self.make_engine(60605)
        daretti = self.card(engine, "A", "Daretti, Scrap Savant")
        engine.move_card(
            daretti.object_id,
            "battlefield",
            controller="A",
            log=False,
        )
        record = CardRecord(
            oracle_id="00000000-0000-4000-8000-000000606005",
            name="Typed Loyalty Cost Modifier",
            mana_cost="{2}{B}{G}",
            mana_value=4.0,
            type_line="Legendary Creature — Human Warrior",
            oracle_text=(
                "Planeswalkers' loyalty abilities you activate cost an "
                "additional [+1] to activate."
            ),
            power="3",
            toughness="3",
            loyalty=None,
            defense=None,
            colors=("B", "G"),
            color_identity=("B", "G"),
            keywords=(),
            produced_mana=(),
            layout="normal",
            released_at="2026-01-01",
            legalities={"commander": "legal"},
            faces=(),
            raw={},
        )
        record = self.db.add_record(record)
        source = CardInstance(
            object_id="typed-loyalty-modifier",
            ref="A-typed-loyalty-modifier",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="battlefield",
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[source.object_id] = source
        engine.state.players["A"].zones["battlefield"].append(source.object_id)
        capabilities = load_default_capability_registry()
        program = next(
            program
            for program in generated_programs(
                _NoRulingsDatabase(),
                record,
                trust_level="trusted",
                capability_registry=capabilities,
                capability_profile=engine.state.config.review_profile,
            )
            if program.event == LOYALTY_COST_MODIFIER_EVENT
        )
        engine.semantics.put(program)
        original_card_record = engine.card_record
        original_trust = engine.semantic_program_is_current_trusted

        def card_record(value):
            card = (
                value
                if isinstance(value, CardInstance)
                else engine.state.cards[value]
            )
            if card.oracle_id == record.oracle_id:
                return record
            return original_card_record(value)

        def current_trusted(candidate):
            if candidate.oracle_id == record.oracle_id:
                return True
            return original_trust(candidate)

        self.prepare_main(engine)
        ability = engine._activated_abilities(daretti)[0]
        with mock.patch.object(engine, "card_record", side_effect=card_record), mock.patch.object(
            engine,
            "semantic_program_is_current_trusted",
            side_effect=current_trusted,
        ):
            self.assertEqual(
                ("payable", None),
                engine._ability_availability("A", daretti, ability),
            )
            source.phased_out = True
            self.assertEqual(
                ("payable", None),
                engine._ability_availability("A", daretti, ability),
            )
            source.phased_out = False
            self.assertEqual(
                ("payable", None),
                engine._ability_availability("A", daretti, ability),
            )
            from quorune.rules.activation.cost_modifiers import loyalty_quote
            with mock.patch("quorune.semantic_runtime.casting_activation_metadata.active_loyalty_cost_modifiers",
                            return_value=()):
                self.assertEqual(
                    ("unresolved", "unresolved_loyalty_cost_modification"),
                    engine._ability_availability("A", daretti, ability),
                )
            self.assertEqual(ability.loyalty_delta + 1, loyalty_quote(engine, "A", daretti, ability).delta)
            source.phased_out = True
            self.assertEqual(ability.loyalty_delta, loyalty_quote(engine, "A", daretti, ability).delta)
            source.phased_out = False
            hints = engine._priority_action_hints("A")
            self.assertTrue(any(hint.get("s") == daretti.ref for hint in hints["abilities"]))

    def test_multiple_loyalty_costs_combine_before_payment(self):
        ability = parse_activated_abilities(
            card_name="Combined Loyalty Relic",
            oracle_text="+1, −2: Draw a card.",
        )[0]
        self.assertEqual(-1, ability.loyalty_delta)
        self.assertTrue(ability.compiled_cost)

        zero_ability = parse_activated_abilities(
            card_name="Balanced Loyalty Relic",
            oracle_text="+1, −1: Draw a card.",
        )[0]
        self.assertEqual(0, zero_ability.loyalty_delta)
        self.assertTrue(zero_ability.compiled_cost)

    def _install_carth_modifier(self, engine, *, controller: str = "A", suffix: str = "1"):
        from runtime_card_fixture import RuntimeCardFixture

        if not isinstance(self.db, RuntimeCardFixture):
            self.db = RuntimeCardFixture.fork(self, self.db)
        record = CardRecord(
            oracle_id=f"00000000-0000-4000-8000-00000060650{suffix}",
            name=f"Typed Loyalty Cost Modifier {suffix}",
            mana_cost="{2}{B}{G}",
            mana_value=4.0,
            type_line="Legendary Creature — Human Warrior",
            oracle_text=(
                "Planeswalkers' loyalty abilities you activate cost an "
                "additional [+1] to activate."
            ),
            power="3",
            toughness="3",
            loyalty=None,
            defense=None,
            colors=("B", "G"),
            color_identity=("B", "G"),
            keywords=(),
            produced_mana=(),
            layout="normal",
            released_at="2026-01-01",
            legalities={"commander": "legal"},
            faces=(),
            raw={},
        )
        record = self.db.add_record(record)
        source = CardInstance(
            object_id=f"typed-loyalty-modifier-{suffix}",
            ref=f"{controller}-typed-loyalty-modifier-{suffix}",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=controller,
            controller=controller,
            zone="battlefield",
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[source.object_id] = source
        engine.state.players[controller].zones["battlefield"].append(source.object_id)
        capabilities = load_default_capability_registry()
        program = next(
            program
            for program in generated_programs(
                _NoRulingsDatabase(),
                record,
                trust_level="trusted",
                capability_registry=capabilities,
                capability_profile=engine.state.config.review_profile,
            )
            if program.event == LOYALTY_COST_MODIFIER_EVENT
        )
        engine.semantics.put(program)
        return record, source

    def test_combined_loyalty_costs_runtime_availability_and_carth_interaction(self):
        from runtime_card_fixture import RuntimeCardFixture
        from quorune.rules.activation.cost_modifiers import LoyaltyQuote, loyalty_quote
        from quorune.semantic_runtime.casting_activation_metadata import LoyaltyCostModifier

        self.db = RuntimeCardFixture.fork(self, self.db)
        engine = self.make_engine(60606)
        pw = self.add_test_permanent(
            engine,
            ref="A-combined-pw",
            name="Combined Test Planeswalker",
            type_line="Legendary Planeswalker — Test",
            oracle_text="+1, −2: Scry 1.\n+1, −1: Scry 1.",
            controller="A",
            loyalty=0,
        )
        artifact = self.add_test_permanent(
            engine,
            ref="A-combined-artifact",
            name="Combined Test Artifact",
            type_line="Artifact",
            oracle_text="+1, −2: Scry 1.",
            controller="A",
            loyalty=0,
        )
        self.prepare_main(engine, "A")
        minus_one, net_zero = engine._activated_abilities(pw)
        art_minus_one = engine._activated_abilities(artifact)[0]
        self.assertEqual(-1, minus_one.loyalty_delta)
        self.assertEqual(0, net_zero.loyalty_delta)

        # CR 606.5 + 606.6: net -1 is unpayable at 0, payable at 1; net 0 is payable at 0.
        self.assertEqual(("unpayable", "insufficient_loyalty"), engine._ability_availability("A", pw, minus_one))
        self.assertEqual(("payable", None), engine._ability_availability("A", pw, net_zero))
        pw.counters["loyalty"] = 1
        self.assertEqual(("payable", None), engine._ability_availability("A", pw, minus_one))

        # Pay combined -1 cost at runtime (1 -> 0, single combined debit; SBA sends 0-loyalty PW to graveyard and token ceases).
        engine._activate("A", {"source": pw.ref, "ability": minus_one.ability_id})
        self.assertEqual(0, pw.counters.get("loyalty", 0))
        self.assertEqual("outside", pw.zone)

        # Fresh planeswalker for net-zero payment (+1, -1 -> 0; at 1 loyalty it stays at 1 and survives).
        pw_zero = self.add_test_permanent(
            engine,
            ref="A-combined-pw-zero",
            name="Combined Test Planeswalker Zero",
            type_line="Legendary Planeswalker — Test",
            oracle_text="+1, −2: Scry 1.\n+1, −1: Scry 1.",
            controller="A",
            loyalty=1,
        )
        from quorune.turn_history import reset_turn_history

        def next_turn():
            self.prepare_main(engine, "A")
            engine.state.turn_sequence += 1
            engine.state.turn_history = reset_turn_history(engine.state.turn_history, engine.state.turn_sequence)

        zero_minus_one, zero_net_zero = engine._activated_abilities(pw_zero)
        next_turn()
        engine._activate("A", {"source": pw_zero.ref, "ability": zero_net_zero.ability_id})
        self.assertEqual(1, pw_zero.counters.get("loyalty", 0))
        self.assertEqual("battlefield", pw_zero.zone)

        # Carth-style modifier on A turns +1,-2 (net -1) into 0 (payable at 0 loyalty; at 1 it stays at 1 and survives),
        # and turns +1,-1 (net 0) into +1 (adds 1 counter on activation).
        mod_record, mod_source = self._install_carth_modifier(engine, controller="A", suffix="1")
        original_card_record = engine.card_record
        original_trust = engine.semantic_program_is_current_trusted

        def card_record(value):
            card = value if isinstance(value, CardInstance) else engine.state.cards[value]
            return mod_record if card.oracle_id == mod_record.oracle_id else original_card_record(value)

        def current_trusted(candidate):
            return True if candidate.oracle_id == mod_record.oracle_id else original_trust(candidate)

        pw_carth = self.add_test_permanent(
            engine,
            ref="A-combined-pw-carth",
            name="Combined Test Planeswalker Carth",
            type_line="Legendary Planeswalker — Test",
            oracle_text="+1, −2: Scry 1.\n+1, −1: Scry 1.",
            controller="A",
            loyalty=0,
        )
        carth_minus_one, carth_net_zero = engine._activated_abilities(pw_carth)
        next_turn()
        with mock.patch.object(engine, "card_record", side_effect=card_record), mock.patch.object(
            engine, "semantic_program_is_current_trusted", side_effect=current_trusted
        ):
            self.assertEqual(0, loyalty_quote(engine, "A", pw_carth, carth_minus_one).delta)
            self.assertEqual(("payable", None), engine._ability_availability("A", pw_carth, carth_minus_one))
            # Non-planeswalker permanent is unaffected by Carth-style modifier.
            self.assertEqual(-1, loyalty_quote(engine, "A", artifact, art_minus_one).delta)
            self.assertEqual(("unpayable", "insufficient_loyalty"), engine._ability_availability("A", artifact, art_minus_one))

            # Activating +1,-2 with Carth at 1 loyalty stays at 1 and survives on battlefield!
            pw_carth.counters["loyalty"] = 1
            engine._activate("A", {"source": pw_carth.ref, "ability": carth_minus_one.ability_id})
            self.assertEqual(1, pw_carth.counters.get("loyalty", 0))
            self.assertEqual("battlefield", pw_carth.zone)

            # Activating +1,-1 with Carth adds +1 counter (1 -> 2).
            next_turn()
            self.assertEqual(1, loyalty_quote(engine, "A", pw_carth, carth_net_zero).delta)
            engine._activate("A", {"source": pw_carth.ref, "ability": carth_net_zero.ability_id})
            self.assertEqual(2, pw_carth.counters.get("loyalty", 0))

            # Opponent controlling the Carth-style modifier does not affect A.
            mod_source.controller = "B"
            pw_carth.counters["loyalty"] = 0
            next_turn()
            self.assertEqual(-1, loyalty_quote(engine, "A", pw_carth, carth_minus_one).delta)
            self.assertEqual(("unpayable", "insufficient_loyalty"), engine._ability_availability("A", pw_carth, carth_minus_one))

        # CR 606.4/606.5/606.6 modifier ordering invariance & invalid modifier rejection.
        m1 = LoyaltyCostModifier(source_ref="m1", source_controller="A", adjustment_kind="loyalty_increase", affected_controller="source_controller", amount=1)
        m2 = LoyaltyCostModifier(source_ref="m2", source_controller="A", adjustment_kind="loyalty_increase", affected_controller="source_controller", amount=2)
        tax = LoyaltyCostModifier(source_ref="tax", source_controller="B", adjustment_kind="generic_mana_increase", affected_controller="opponent", amount=2)
        with mock.patch.object(engine, "_loyalty_cost_modifier_present", return_value=True):
            with mock.patch("quorune.semantic_runtime.casting_activation_metadata.active_loyalty_cost_modifiers", return_value=(m1, m2, tax)):
                q1 = loyalty_quote(engine, "A", pw_carth, carth_minus_one)
            with mock.patch("quorune.semantic_runtime.casting_activation_metadata.active_loyalty_cost_modifiers", return_value=(tax, m2, m1)):
                q2 = loyalty_quote(engine, "A", pw_carth, carth_minus_one)
            self.assertEqual(q1, q2)
            self.assertEqual(LoyaltyQuote(delta=2, generic=2), q1)

            bad = LoyaltyCostModifier(source_ref="bad", source_controller="A", adjustment_kind="loyalty_increase", affected_controller="opponent", amount=1)
            with mock.patch("quorune.semantic_runtime.casting_activation_metadata.active_loyalty_cost_modifiers", return_value=(bad,)):
                with self.assertRaises(ValueError):
                    loyalty_quote(engine, "A", pw_carth, carth_minus_one)
            x_ability = parse_activated_abilities(
                card_name="X Loyalty Relic",
                oracle_text="−X: Scry 1.",
            )[0]
            with self.assertRaises(ValueError):
                loyalty_quote(engine, "A", pw_carth, x_ability, announced_x=-1)


if __name__ == "__main__":
    unittest.main()
