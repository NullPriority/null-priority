"""Neutral opponent-poison token creation tests (Phyrexian Swarmlord)."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from fixture_db_support import setup_inline_cards_fixture_cls
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.characteristic_fragments import (
    CharacteristicQuantityScope as Scope,
    CharacteristicQuantitySpec,
)
from quorune.compiler.live_modifier_quantities import (
    opponent_poison_counter_quantity,
    source_modifier_quantity,
)
from quorune.compiler.public_query_effect_amounts import (
    PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC,
)
from quorune.compiler.token_templates import fixed_token_creation_effect_template
from quorune.oracle_ir import compile_oracle_card
import quorune.query_effect_amount_model as query_amount_model
from quorune.query_effect_amount_model import (
    PUBLIC_QUERY_AMOUNT_KIND,
    PublicQueryAmountSpec,
)
from quorune.record import authoritative_state_hash
from quorune.semantics import SemanticRegistry
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


PROFILE = "commander_review"
ORACLE_ID = "4fc2755c-ae7b-4147-a573-b33679a461e8"
CARD_NAME = "Phyrexian Swarmlord"
INFECT_LINE = (
    "Infect (This creature deals damage to creatures in the form of -1/-1 counters "
    "and to players in the form of poison counters.)"
)
TRIGGER_BODY = (
    "create a 1/1 green Phyrexian Insect creature token with infect "
    "for each poison counter your opponents have."
)
TRIGGER_LINE = f"At the beginning of your upkeep, {TRIGGER_BODY}"
CARD_TEXT = f"{INFECT_LINE}\n{TRIGGER_LINE}"

EXPECTED_CAPABILITIES = (
    "damage.result.infect",
    "quantity_expression.current_player_value",
    "quantity_expression.public_query_effect_amount",
    "token.creation.fixed_definition",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)

SWARMLORD_FIXTURE_CARD = {
    "oracle_id": ORACLE_ID,
    "name": CARD_NAME,
    "mana_cost": "{4}{G}{G}",
    "cmc": 6.0,
    "type_line": "Creature — Phyrexian Insect Horror",
    "oracle_text": CARD_TEXT,
    "power": "4",
    "toughness": "4",
    "loyalty": None,
    "defense": None,
    "colors": ["G"],
    "color_identity": ["G"],
    "keywords": ["Infect"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2011-05-13",
    "legalities": {"commander": "legal"},
    "faces": [],
}


@contextmanager
def _enable_opponent_poison_public_amount():
    """Live hub already permits OPPONENT_POISON_COUNTERS; kept as a no-op context."""
    yield


def _inline_record(name: str, oracle_text: str, *, oracle_id: str) -> CardRecord:
    return CardRecord(
        oracle_id=oracle_id,
        name=name,
        mana_cost=SWARMLORD_FIXTURE_CARD["mana_cost"],
        mana_value=SWARMLORD_FIXTURE_CARD["cmc"],
        type_line=SWARMLORD_FIXTURE_CARD["type_line"],
        oracle_text=oracle_text,
        power=SWARMLORD_FIXTURE_CARD["power"],
        toughness=SWARMLORD_FIXTURE_CARD["toughness"],
        loyalty=None,
        defense=None,
        colors=("G",),
        color_identity=("G",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2011-05-13",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _poison_tokens(game, controller: str):
    return [
        card
        for card in game.state.cards.values()
        if card.is_token
        and card.zone == "battlefield"
        and card.controller == controller
    ]


class OpponentPoisonTokensM28Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        setup_inline_cards_fixture_cls(
            cls,
            "opponent-poison-tokens-m28.sqlite3",
            "opponent-poison-tokens-m28.json",
            "opponent-poison-tokens-m28",
            [SWARMLORD_FIXTURE_CARD],
            extra_fixture_paths=("bound-effect-program-cards.json",),
            deck_name="Opponent Poison Tokens",
        )

    def _assert_hidden_absent(self, game, hidden_ref: str) -> None:
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden_ref, json.dumps(game.packet(principal, full=True)))

    def _advance_to_upkeep_trigger_and_resolve(self, game, seat: str = "A") -> None:
        # Advance cleanly through real turn/priority transitions to ``seat``'s next upkeep.
        start_turn = game.state.turn_sequence
        for _ in range(400):
            game.engine.pump()
            if (
                game.state.turn_sequence > start_turn
                and game.state.active_player == seat
                and game.state.step == "upkeep"
                and bool(game.state.stack)
            ):
                break
            decision = game.state.pending_decision
            self.assertIsNotNone(decision)
            principal = game.pending_principals()[0]
            if decision.kind == "priority":
                command = {"action_id": "pass"}
            elif decision.kind == "combat.attackers":
                command = {"action_id": "attack", "attacks": {}}
            elif decision.kind == "combat.blockers":
                command = {"action_id": "block", "blocks": {}}
            elif decision.kind == "trigger.order":
                command = {
                    "action_id": "order",
                    "triggers": [
                        item.ref for item in game.state.pending_trigger_batches[0].items
                    ],
                }
            elif decision.kind == "cleanup.discard":
                ctx = game.packet(principal, full=True)["decision"]["ctx"]
                command = {
                    "a": "discard",
                    "cards": [row["id"] for row in ctx["hand"][: ctx["count"]]],
                }
            else:
                self.fail(f"Unexpected decision while advancing to upkeep: {decision.kind}")
            result = game.act(principal, command)
            self.assertTrue(result.ok, result.summary)
        else:
            self.fail(f"Did not reach {seat}'s next upkeep trigger within 400 steps")
        self.assertTrue(game.state.stack)
        self.assertIsNone(self.resolve(game))

    def test_opponent_poison_quantity_helper_enforces_exact_wording(self) -> None:
        expected = CharacteristicQuantitySpec(
            Scope.OPPONENT_POISON_COUNTERS, schema_version=4
        )
        self.assertEqual(
            expected,
            opponent_poison_counter_quantity(
                "poison counter your opponents have", singular=True
            ),
        )
        self.assertIsNone(
            opponent_poison_counter_quantity(
                "poison counters your opponents have", singular=True
            )
        )
        self.assertEqual(
            expected,
            source_modifier_quantity("poison counters your opponents have"),
        )
        self.assertEqual(
            expected,
            source_modifier_quantity("poison counter your opponents have"),
        )
        for bad in (
            "poison counter you have",
            "poison counters you have",
            "poison counter an opponent has",
            "poison counter target opponent has",
            "poison counter each player has",
            "poison counter your opponent has",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(opponent_poison_counter_quantity(bad, singular=True))
                self.assertIsNone(opponent_poison_counter_quantity(bad, singular=False))

    def test_withdrawn_public_amount_gate_fails_closed_without_crashing(self) -> None:
        original = query_amount_model._quantity_is_public_amount_closed

        def _blocked(quantity):
            if getattr(quantity, "scope", None) is Scope.OPPONENT_POISON_COUNTERS:
                return False
            return original(quantity)

        with patch.object(query_amount_model, "_quantity_is_public_amount_closed", _blocked):
            self.assertIsNone(fixed_token_creation_effect_template(TRIGGER_BODY))
            record = self.db.by_oracle_id(ORACLE_ID)
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile=PROFILE,
            )
            self.assertEqual("partial", ir.status)
            self.assertTrue(ir.material_residuals)

    def test_active_card_db_record_matches_when_present(self) -> None:
        db_path = os.environ.get("MTG_CARD_DB")
        if not db_path or not Path(db_path).exists():
            self.skipTest("MTG_CARD_DB is not set")
        db = CardDatabase(db_path)
        try:
            record = db.by_oracle_id(ORACLE_ID)
        except KeyError:
            self.skipTest(f"{CARD_NAME} is not present in {Path(db_path).name}")
        self.assertEqual(CARD_NAME, record.name)
        self.assertEqual(CARD_TEXT, record.oracle_text)
        with _enable_opponent_poison_public_amount():
            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile=PROFILE,
            )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)

    def test_compiler_exact_capability_closed_with_zero_new_capabilities(self) -> None:
        record = self.db.by_oracle_id(ORACLE_ID)
        with _enable_opponent_poison_public_amount():
            # Direct template check for singular, multi-token, and predefined tokens.
            singular = fixed_token_creation_effect_template(TRIGGER_BODY)
            self.assertIsNotNone(singular)
            self.assertEqual("create-fixed-token-opponent-poison-v1", singular.template_id)
            self.assertEqual(
                (PUBLIC_QUERY_EFFECT_AMOUNT_MECHANIC, "cr-111-tokens", "infect"),
                singular.mechanics,
            )
            qty = singular.effect["quantity"]
            self.assertEqual(PUBLIC_QUERY_AMOUNT_KIND, qty["kind"])
            spec = PublicQueryAmountSpec.from_dict(qty)
            self.assertEqual(1, spec.coefficient)
            self.assertEqual(Scope.OPPONENT_POISON_COUNTERS, spec.quantity.scope)
            self.assertEqual(4, spec.quantity.schema_version)

            doubled = fixed_token_creation_effect_template(
                "Create two 1/1 green Phyrexian Insect creature tokens with infect "
                "for each poison counter your opponents have."
            )
            self.assertIsNotNone(doubled)
            self.assertEqual(
                2, PublicQueryAmountSpec.from_dict(doubled.effect["quantity"]).coefficient
            )

            treasure = fixed_token_creation_effect_template(
                "Create a Treasure token for each poison counter your opponents have."
            )
            self.assertIsNotNone(treasure)
            self.assertEqual("Treasure Token", treasure.effect["name"])
            self.assertEqual(
                1, PublicQueryAmountSpec.from_dict(treasure.effect["quantity"]).coefficient
            )

            ir = compile_oracle_card(
                record,
                capability_registry=self.registry,
                capability_profile=PROFILE,
            )
            program = compile_best_available_card_program(
                self.db,
                record,
                semantic_registry=SemanticRegistry(),
                capability_registry=self.registry,
                capability_profile=PROFILE,
            )
            bound = bind_card_program_runtime(
                program,
                capability_registry=self.registry,
                profile=PROFILE,
            )

        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        trigger_node = ir.faces[0].nodes[1]
        self.assertEqual("front:n2", trigger_node.node_id)
        self.assertTrue(trigger_node.exact)
        self.assertEqual("fixed-typed-effect-step-trigger-v1", trigger_node.template_id)
        self.assertEqual(EXPECTED_CAPABILITIES, trigger_node.capability_dependencies)
        self.assertTrue(trigger_node.capability_fingerprint)
        self.assertEqual((), program.residuals)
        self.assertEqual(EXPECTED_CAPABILITIES, program.capability_dependencies)
        self.assertEqual("capability_closed", program.trust_closure["trust_basis"])
        self.assertEqual([], program.trust_closure["blockers"])
        self.assertTrue(bound["strict_capability_ready"], bound.get("blockers"))
        self.assertEqual("capability_closed", bound["trust_basis"])
        self.assertEqual([], bound["blockers"])

    def test_negative_nearby_wordings_stay_residual(self) -> None:
        self.assertIsNone(
            fixed_token_creation_effect_template(
                "create a 1/1 green Phyrexian Insect creature token with infect "
                "for each poison counter your opponents have and draw a card."
            )
        )
        bad_bodies = (
            # Mismatched count / pluralization
            "create a 1/1 green Phyrexian Insect creature tokens with infect for each poison counter your opponents have.",
            "create two 1/1 green Phyrexian Insect creature token with infect for each poison counter your opponents have.",
            "create a Treasure tokens for each poison counter your opponents have.",
            "create two Treasure token for each poison counter your opponents have.",
            # Plural noun after "for each"
            "create a 1/1 green Phyrexian Insect creature token with infect for each poison counters your opponents have.",
            # Wrong player scope
            "create a 1/1 green Phyrexian Insect creature token with infect for each poison counter you have.",
            "create a 1/1 green Phyrexian Insect creature token with infect for each poison counter an opponent has.",
            "create a 1/1 green Phyrexian Insect creature token with infect for each poison counter target opponent has.",
            "create a 1/1 green Phyrexian Insect creature token with infect for each poison counter each player has.",
            # Trailing unsupported compound clause
            "create a 1/1 green Phyrexian Insect creature token with infect for each poison counter your opponents have and exile your graveyard.",
            # Unsupported wording family
            "create X 1/1 green Phyrexian Insect creature tokens with infect, where X is the number of poison counters your opponents have.",
        )
        with _enable_opponent_poison_public_amount():
            for idx, body in enumerate(bad_bodies):
                with self.subTest(body=body):
                    self.assertIsNone(fixed_token_creation_effect_template(body))
                    record = _inline_record(
                        f"Synthetic Neg {idx}",
                        f"At the beginning of your upkeep, {body}",
                        oracle_id=f"synthetic-opp-poison-neg-{idx}",
                    )
                    ir = compile_oracle_card(
                        record,
                        capability_registry=self.registry,
                        capability_profile=PROFILE,
                    )
                    self.assertNotEqual("exact", ir.status)
                    self.assertTrue(ir.material_residuals)

    def test_runtime_multiplayer_poison_scaling_elimination_replay_rollback_and_privacy(
        self,
    ) -> None:
        with _enable_opponent_poison_public_amount():
            game = self.session(941201)
            source = self.add(
                game.engine, CARD_NAME, seat="A", zone="battlefield", ref="swarmlord-src"
            )
            hidden = self.add(
                game.engine, "Grizzly Bears", seat="D", zone="hand", ref="swarmlord-d-secret"
            )
            self.assert_closed(game, source)
            self.checkpoint(game)

            # Case 1: Controller A has 5 poison, opponents B/C/D have 0 -> 0 tokens.
            game.state.players["A"].poison = 5
            game.state.players["B"].poison = 0
            game.state.players["C"].poison = 0
            game.state.players["D"].poison = 0
            self.checkpoint(game)

            self._advance_to_upkeep_trigger_and_resolve(game, seat="A")
            self.assertEqual([], _poison_tokens(game, "A"))
            self._assert_hidden_absent(game, hidden.ref)

            # Rollback: a rejected foreign pass action during A's priority preserves state hash.
            assert_rejected_action_preserves_state_hash(
                self,
                game,
                "pilot:B",
                {"action_id": "pass"},
            )

            # Case 2: Opponents B=1, C=2, D=3 (sum=6), controller A=5 (ignored) -> 6 tokens.
            game.state.players["A"].poison = 5
            game.state.players["B"].poison = 1
            game.state.players["C"].poison = 2
            game.state.players["D"].poison = 3
            self.checkpoint(game)

            self._advance_to_upkeep_trigger_and_resolve(game, seat="A")
            tokens = _poison_tokens(game, "A")
            self.assertEqual(6, len(tokens))
            for token in tokens:
                data = game.engine._effective_card_data(token)
                self.assertTrue(token.is_token)
                self.assertEqual("Phyrexian Insect Token", token.printed_name)
                self.assertEqual("Creature — Insect Phyrexian", data["type_line"])
                self.assertEqual(["G"], list(data["colors"]))
                self.assertEqual("1", str(data["power"]))
                self.assertEqual("1", str(data["toughness"]))
                self.assertIn("Infect", data["keywords"])
                self.assertEqual("A", token.controller)
            self._assert_hidden_absent(game, hidden.ref)

            before_replay = authoritative_state_hash(game.state)
            reloaded = self.replay(game, load=True)
            self.assertEqual(before_replay, authoritative_state_hash(reloaded.state))
            self.assertEqual(6, len(_poison_tokens(reloaded, "A")))
            self._assert_hidden_absent(reloaded, hidden.ref)

            # Case 3: Eliminate opponent D (poison=3); active opponents B=1, C=2 -> +3 tokens (total 9).
            reloaded.state.players["D"].in_game = False
            self.checkpoint(reloaded)

            self._advance_to_upkeep_trigger_and_resolve(reloaded, seat="A")
            self.assertEqual(9, len(_poison_tokens(reloaded, "A")))
            self._assert_hidden_absent(reloaded, hidden.ref)

            final_hash = authoritative_state_hash(reloaded.state)
            final_reloaded = self.replay(reloaded, load=True)
            self.assertEqual(final_hash, authoritative_state_hash(final_reloaded.state))
            self.assertEqual(9, len(_poison_tokens(final_reloaded, "A")))


if __name__ == "__main__":
    unittest.main()
