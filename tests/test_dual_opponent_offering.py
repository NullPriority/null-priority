"""Focused tests for neutral two-step untargeted dual-opponent resolution spells."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
import scenario_protocol_fixture as scenario
from quorune.carddb import CardDatabase
from quorune.compiler.dual_opponent_offering_templates import (
    dual_opponent_offering_spell_compiler,
    dual_opponent_offering_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import dual_opponent_offering as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError

DRAW_UNTAP_ORACLE_ID = "73ec7a0b-274a-4a10-a173-ff1625d62fce"
TOKEN_LIFE_ORACLE_ID = "3db8466c-864f-48ba-b617-f2c863dfdcbd"
SACRIFICE_RETURN_ORACLE_ID = "348201c4-79de-4278-9896-d8b1567cc5cc"
SYLVAN_OFFERING_ORACLE_ID = "732aaa4b-22ea-49e2-b09f-e6169f726537"

DRAW_UNTAP_TEXT = (
    "Choose an opponent. You and that player each draw three cards.\n"
    "Choose an opponent. Untap all nonland permanents you control and "
    "all nonland permanents that player controls."
)
TOKEN_LIFE_TEXT = (
    "Choose an opponent. You and that player each create three 1/1 white "
    "Spirit creature tokens with flying.\n"
    "Choose an opponent. You gain 2 life for each creature you control and "
    "that player gains 2 life for each creature they control."
)
SACRIFICE_RETURN_TEXT = (
    "Choose an opponent. You and that player each sacrifice a creature. "
    "Each player who sacrificed a creature this way draws two cards.\n"
    "Choose an opponent. Return a creature card from your graveyard to the "
    "battlefield, then that player returns a creature card from their graveyard "
    "to the battlefield."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class DualOpponentOfferingUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_all_variants_and_negative_wordings(self) -> None:
        for text, expected_kinds in (
            (DRAW_UNTAP_TEXT, (owner.KIND_MUTUAL_DRAW, owner.KIND_MUTUAL_UNTAP_NONLANDS)),
            (TOKEN_LIFE_TEXT, (owner.KIND_MUTUAL_CREATE_TOKENS, owner.KIND_MUTUAL_LIFE_PER_CREATURE)),
            (SACRIFICE_RETURN_TEXT, (owner.KIND_MUTUAL_SACRIFICE_CREATURE_DRAW, owner.KIND_SEQUENTIAL_GRAVEYARD_RETURN)),
        ):
            with self.subTest(expected_kinds=expected_kinds):
                compiled = dual_opponent_offering_template(text)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(template_id, owner.TEMPLATE)
                self.assertIsNone(target_schema)
                self.assertEqual(len(effects), 2)
                self.assertEqual((effects[0]["kind"], effects[1]["kind"]), expected_kinds)
                self.assertEqual((effects[0]["step_index"], effects[1]["step_index"]), (1, 2))
                self.assertIn(owner.MECHANIC, mechanics)
                self.assertIn("cr-115-no-targets", mechanics)
                self.assertIn("cr-704-3-sba-timing", mechanics)
                caps = owner.dual_opponent_node_capabilities(effects, None, None)
                self.assertIn(owner.CAPABILITY, caps)

        # Wrapper delegates non-matching text to the wrapped compiler.
        sentinel = ("fallback-template", (), None, ())
        wrapped = dual_opponent_offering_spell_compiler(lambda text, **ctx: sentinel)
        self.assertEqual(wrapped("Draw a card."), sentinel)
        self.assertEqual(wrapped(DRAW_UNTAP_TEXT)[0], owner.TEMPLATE)

        # Generalized numeric values and creature tokens compile cleanly.
        gen_draw_untap = (
            "Choose an opponent. You and that player each draw two cards.\n"
            "Choose an opponent. Untap all nonland permanents you control and "
            "all nonland permanents that player controls."
        )
        compiled_gen = dual_opponent_offering_template(gen_draw_untap)
        self.assertIsNotNone(compiled_gen)
        self.assertEqual(compiled_gen[1][0]["params"], {"count": 2})

        gen_token_life = (
            "Choose an opponent. You and that player each create two 2/2 green "
            "Bear creature tokens.\n"
            "Choose an opponent. You gain 3 life for each creature you control and "
            "that player gains 3 life for each creature they control."
        )
        compiled_tok = dual_opponent_offering_template(gen_token_life)
        self.assertIsNotNone(compiled_tok)
        self.assertEqual(compiled_tok[1][0]["params"]["token"]["quantity"], 2)
        self.assertEqual(compiled_tok[1][1]["params"], {"life_per_creature": 3})

        # Negative and nearby wording must all fail closed.
        bad_texts = (
            "",
            "Choose an opponent. You and that player each draw three cards.",
            DRAW_UNTAP_TEXT.replace("Choose an opponent.", "Target opponent draws"),
            DRAW_UNTAP_TEXT.replace("nonland permanents", "permanents"),
            DRAW_UNTAP_TEXT + " Draw a card.",
            TOKEN_LIFE_TEXT.replace("gains 2 life", "gains 3 life"),
            TOKEN_LIFE_TEXT.replace("flying.", "flying and haste and unknown."),
            SACRIFICE_RETURN_TEXT.replace("Return a creature card", "Return target creature card"),
            SACRIFICE_RETURN_TEXT.replace("Choose an opponent. You and that player", "You may choose an opponent. You and that player"),
            # Reversed paragraph order must fail closed.
            "\n".join(reversed(DRAW_UNTAP_TEXT.splitlines())),
            "\n".join(reversed(TOKEN_LIFE_TEXT.splitlines())),
            "\n".join(reversed(SACRIFICE_RETURN_TEXT.splitlines())),
            # Cross-variant pairing must fail closed.
            DRAW_UNTAP_TEXT.splitlines()[0] + "\n" + TOKEN_LIFE_TEXT.splitlines()[1],
        )
        for bad in bad_texts:
            with self.subTest(bad=bad):
                self.assertIsNone(dual_opponent_offering_template(bad))

    def test_oracle_db_records_match_template(self) -> None:
        cases = (
            (DRAW_UNTAP_ORACLE_ID, "{4}{U}", "Instant", DRAW_UNTAP_TEXT),
            (TOKEN_LIFE_ORACLE_ID, "{3}{W}", "Instant", TOKEN_LIFE_TEXT),
            (SACRIFICE_RETURN_ORACLE_ID, "{4}{B}", "Sorcery", SACRIFICE_RETURN_TEXT),
        )
        for oracle_id, mana_cost, type_line, expected_text in cases:
            with self.subTest(oracle_id=oracle_id):
                try:
                    record = self.db.by_oracle_id(oracle_id)
                except KeyError:
                    self.skipTest(f"Card {oracle_id} not present in {self.db_path.name}")
                self.assertEqual(record.mana_cost, mana_cost)
                self.assertEqual(record.type_line, type_line)
                self.assertEqual(record.oracle_text, expected_text)
                compiled = dual_opponent_offering_template(record.oracle_text)
                self.assertIsNotNone(compiled)
                self.assertEqual(compiled[0], owner.TEMPLATE)
                self.assertIsNone(compiled[2])
                deps = owner.dual_opponent_node_capabilities(compiled[1], None, None)
                self.assertTrue(deps)
                self.assertIn(owner.CAPABILITY, deps)

    def test_program_and_step_invariants_reject_mutations(self) -> None:
        _, effects, _, _ = dual_opponent_offering_template(DRAW_UNTAP_TEXT)
        deps = owner.dual_opponent_node_capabilities(effects, None, None)
        base_program = {
            "event": "resolve",
            "active_zone": "stack",
            "ability_id": "spell:front:n1",
            "event_condition": None,
            "cost_schema": None,
            "target_schema": None,
            "handlers": (),
            "effects": effects,
            "capability_dependencies": deps,
        }
        self.assertEqual(owner.dual_opponent_program_dependencies(SimpleNamespace(**base_program)), deps)
        self.assertTrue(owner.is_closed_dual_opponent_program(SimpleNamespace(**base_program)))

        for mutation in (
            {"event": "step.begin"},
            {"active_zone": "battlefield"},
            {"ability_id": "trigger:n1"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"event_condition": {"op": "eq"}},
            {"handlers": ({"event": "x"},)},
            {"effects": (effects[0],)},
            {"effects": (effects[1], effects[0])},
            {"effects": ({**effects[0], "extra": True}, effects[1])},
            {"effects": ({**effects[0], owner.FIELD: 99}, effects[1])},
            {"effects": ({**effects[0], "params": {"count": 0}}, effects[1])},
            {"effects": ({**effects[0], "player": "A"}, effects[1])},
        ):
            with self.subTest(mutation=mutation):
                self.assertFalse(
                    owner.is_closed_dual_opponent_program(SimpleNamespace(**{**base_program, **mutation}))
                )

    def test_semantic_choice_prepare_complete_and_empty_opponents(self) -> None:
        _, effects, _, _ = dual_opponent_offering_template(DRAW_UNTAP_TEXT)
        step1 = effects[0]
        query = SimpleNamespace(active_seats=("A", "B", "C"), team_groups=())
        context = SimpleNamespace(
            actor="A",
            stack_controller="A",
            stack_ref="stack:1",
            stack_label="Dual Spell",
            query=query,
        )
        prep = owner.prepare_dual_opponent_choice(step1, context)
        self.assertEqual(prep.request.choice.legal_values, ("B", "C"))
        continuation = SimpleNamespace(
            effect=prep.continuation_effect,
            semantic_frame=SimpleNamespace(controller="A"),
            stack_ref="stack:1",
        )
        completion = owner.complete_dual_opponent_choice(continuation, {"choice": "C"}, query)
        self.assertEqual(len(completion.intents), 1)
        self.assertEqual(completion.intents[0].actor, "A")
        self.assertEqual(completion.intents[0].operation, owner.OPERATION)
        self.assertEqual(completion.intents[0].effect["opponent"], "C")

        # Wrong actor rejected during prepare.
        bad_context = SimpleNamespace(
            actor="B", stack_controller="A", stack_ref="stack:1", stack_label="Dual Spell", query=query
        )
        with self.assertRaises(SemanticChoiceError):
            owner.prepare_dual_opponent_choice(step1, bad_context)

        # Invalid choice, self choice, or unexpected response key rejected during complete.
        for bad_response in ({"choice": "A"}, {"choice": "D"}, {"choice": "B", "extra": 1}, {}):
            with self.subTest(bad_response=bad_response):
                with self.assertRaises(SemanticChoiceError):
                    owner.complete_dual_opponent_choice(continuation, bad_response, query)

        # Stale active seats rejected.
        stale_query = SimpleNamespace(active_seats=("A", "B"), team_groups=())
        with self.assertRaises(SemanticChoiceError):
            owner.complete_dual_opponent_choice(continuation, {"choice": "B"}, stale_query)

        # Solo seat with no remaining opponents prepares automatically and binds opponent=None.
        solo_query = SimpleNamespace(active_seats=("A",), team_groups=())
        solo_ctx = SimpleNamespace(
            actor="A", stack_controller="A", stack_ref="stack:1", stack_label="Dual Spell", query=solo_query
        )
        solo_prep = owner.prepare_dual_opponent_choice(step1, solo_ctx)
        self.assertIsNone(solo_prep.request)
        solo_cont = SimpleNamespace(
            effect=solo_prep.continuation_effect,
            semantic_frame=SimpleNamespace(controller="A"),
            stack_ref="stack:1",
        )
        solo_done = owner.complete_dual_opponent_choice(solo_cont, {}, solo_query)
        self.assertEqual(len(solo_done.intents), 1)
        self.assertIsNone(solo_done.intents[0].effect["opponent"])
        with self.assertRaises(SemanticChoiceError):
            owner.complete_dual_opponent_choice(solo_cont, {"choice": "B"}, solo_query)


class DualOpponentOfferingEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Dual opponent offering",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _clear_battlefield_creatures(self, game, seat: str) -> None:
        for card in tuple(game.state.cards.values()):
            if card.zone == "battlefield" and card.controller == seat:
                game.engine.move_card(card.object_id, "exile", log=False, semantic_events=False)

    def _stage_library_cards(self, game, seat: str, count: int, prefix: str) -> list[str]:
        refs = []
        for idx in range(count):
            card = self.add(game.engine, "Plains", seat=seat, zone="library", ref=f"{prefix}-{idx}")
            refs.append(card.ref)
        return refs

    def _give_player_hexproof(self, game, seat: str, ref: str) -> None:
        self.add(game.engine, "Leyline of Sanctity", seat=seat, ref=ref)

    def test_sylvan_offering_pays_x_and_chooses_each_token_recipient_during_resolution(self) -> None:
        """CR 107.3a, 111.2–3, 115.1a, 601.2, 608.2c–d, 704.4 and 704.5f."""
        record = self.db.by_oracle_id(SYLVAN_OFFERING_ORACLE_ID)
        self.assertEqual((record.name, record.mana_cost, record.type_line), ("Sylvan Offering", "{X}{G}", "Sorcery"))

        def tokens(game):
            found = []
            for card in game.state.cards.values():
                if not card.is_token or card.zone != "battlefield":
                    continue
                data = game.engine._effective_card_data(card)
                self.assertEqual(card.owner, card.controller)
                self.assertEqual(data["colors"], ["G"])
                found.append((card.controller, data["type_line"], data["power"], data["toughness"]))
            return found

        def choose(game, seat):
            decision = game.packet("pilot:A", full=True)["decision"]
            self.assertEqual((decision["kind"], decision["actor"]), ("semantic.choice", "A"))
            action, = decision["legal_actions"]
            self.assertEqual(action["choice_schema"]["field"], "choice")
            self.assertCountEqual(action["choice_schema"]["legal_values"], ["B", "C", "D"])
            command = {"action_id": action["id"], "choice": seat}
            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "choice": "A"})
            scenario.accepted_action(self, game.act, "pilot:A", command)

        for x, second in ((3, "C"), (0, "B")):
            with self.subTest(x=x, second=second):
                game = self.session(80620008 + x)
                game.state.config.semantic_policy = "trusted_only"
                spell = self.add(game.engine, record.name, zone="hand")
                self.assertEqual(spell.oracle_id, record.oracle_id)
                self._give_player_hexproof(game, "B", "hex-b-offering")
                mana = {"G": 1, **({"C": x} if x else {})}
                scenario.prepare_checkpoint(self, game, spell, mana=mana)
                offer = self.action(game, "A", spell)
                price, = offer["cost_options"]
                self.assertEqual(price["choice_schema"]["x"]["maximum"], x)
                self.assertIsNone(price.get("target_schema"))
                cast = {"action_id": offer["id"], "cost_option": price["id"], "x": x,
                        "pay": "manual", "payment": mana}
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**cast, "x": x + 1})
                scenario.accepted_action(self, game.act, "pilot:A", cast)
                self.assertEqual(game.state.cards[spell.object_id].zone, "stack")
                self.assertEqual(game.state.stack[-1].x_value, x)
                self.assertFalse(game.state.stack[-1].targets)
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                self.assertEqual(self.resolve(game).kind, "semantic.choice")
                self.assertEqual(tokens(game), [])

                # Both choices are untargeted. Even a 0/0 survives until the whole spell resolves.
                choose(game, "B")
                trees = [(seat, "Creature — Treefolk", str(x), str(x)) for seat in "AB"]
                self.assertCountEqual(tokens(game), trees)
                self.assertEqual(game.state.cards[spell.object_id].zone, "stack")
                game = self.replay(game, load=True)
                choose(game, second)
                self.assertFalse(game.state.stack)
                self.assertEqual(game.state.cards[spell.object_id].zone, "graveyard")
                elves = [(seat, "Creature — Elf Warrior", "1", "1") for seat in ("A", second) for _ in range(x)]
                self.assertCountEqual(tokens(game), trees + elves if x else [])
                self.replay(game, load=True)

    def test_draw_and_untap_different_opponents_hexproof_and_lands_stay_tapped(self) -> None:
        game = self.session(80620001)
        self._give_player_hexproof(game, "B", "hex-b")
        a_land = self.add(game.engine, "Island", seat="A", ref="a-land")
        a_ring = self.add(game.engine, "Sol Ring", seat="A", ref="a-ring")
        a_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="a-bear")
        c_land = self.add(game.engine, "Plains", seat="C", ref="c-land")
        c_bear = self.add(game.engine, "Savannah Lions", seat="C", ref="c-bear")
        b_bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-bear")
        d_bear = self.add(game.engine, "Grizzly Bears", seat="D", ref="d-bear")
        for perm in (a_land, a_ring, a_bear, c_land, c_bear, b_bear, d_bear):
            perm.tapped = True
        self._stage_library_cards(game, "A", 4, "lib-a")
        self._stage_library_cards(game, "B", 4, "lib-b")
        self._stage_library_cards(game, "C", 4, "lib-c")
        self._stage_library_cards(game, "D", 4, "lib-d")
        hands_before = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        self.checkpoint(game)

        _, effects, _, _ = dual_opponent_offering_template(DRAW_UNTAP_TEXT)
        result = owner.resolve_dual_opponent_spell(
            game.engine,
            effects,
            actor="A",
            first_opponent="B",  # hexproof opponent is legal (untargeted!)
            second_opponent="C",  # different opponent for paragraph 2
            stack_ref="stack:draw-untap",
        )
        self.assertEqual(result.opponents, ("B", "C"))
        self.assertEqual(result.first.draws, {"A": 3, "B": 3})
        self.assertEqual(len(game.state.players["A"].zones["hand"]), hands_before["A"] + 3)
        self.assertEqual(len(game.state.players["B"].zones["hand"]), hands_before["B"] + 3)
        self.assertEqual(len(game.state.players["C"].zones["hand"]), hands_before["C"])
        self.assertEqual(len(game.state.players["D"].zones["hand"]), hands_before["D"])

        # Nonlands untap for A and C; lands stay tapped; unchosen B and D stay tapped.
        self.assertFalse(a_ring.tapped)
        self.assertFalse(a_bear.tapped)
        self.assertFalse(c_bear.tapped)
        self.assertTrue(a_land.tapped)
        self.assertTrue(c_land.tapped)
        self.assertTrue(b_bear.tapped)
        self.assertTrue(d_bear.tapped)
        self.assertEqual(set(result.second.untapped_refs), {"a-ring", "a-bear", "c-bear"})
        self.assertEqual(set(result.second.skipped_land_refs), {"a-land", "c-land"})

        # Verify mutation check: wrong opponent count or skipping land filter fails witness.
        with patch.object(owner, "_card_effective_types", return_value={"artifact"}):
            game_mut = self.session(80620002)
            land_mut = self.add(game_mut.engine, "Island", seat="A", ref="mut-land")
            land_mut.tapped = True
            self.checkpoint(game_mut)
            with self.assertRaises(AssertionError):
                owner.resolve_dual_opponent_step(
                    game_mut.engine, effects[1], actor="A", opponent="B", stack_ref="stack:mut"
                )
                self.assertTrue(land_mut.tapped)

    def test_tokens_and_life_counts_newly_created_tokens_with_no_sbas_between(self) -> None:
        # Case 1: Same hexproof opponent B for both paragraphs — newly created 3 Spirit tokens
        # MUST be counted in paragraph 2 for both A and B (no SBAs between paragraphs).
        game = self.session(80620003)
        self._give_player_hexproof(game, "B", "hex-b-tok")
        self.add(game.engine, "Grizzly Bears", seat="A", ref="a-existing")
        # B has 0 existing creatures; A has 1 existing creature.
        life_before = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.checkpoint(game)

        _, effects, _, _ = dual_opponent_offering_template(TOKEN_LIFE_TEXT)
        result = owner.resolve_dual_opponent_spell(
            game.engine,
            effects,
            actor="A",
            first_opponent="B",
            second_opponent="B",
            stack_ref="stack:tok-life-same",
        )
        self.assertEqual(result.opponents, ("B", "B"))
        self.assertEqual(len(result.first.created_token_refs), 6)

        # Verify created Spirit token characteristics.
        by_ref = {card.ref: card for card in game.state.cards.values()}
        created_tokens = [by_ref[ref] for ref in result.first.created_token_refs]
        for token in created_tokens:
            self.assertTrue(token.is_token)
            data = game.engine._effective_card_data(token)
            self.assertEqual(data["type_line"], "Creature — Spirit")
            self.assertEqual(data["power"], "1")
            self.assertEqual(data["toughness"], "1")
            self.assertEqual(data["colors"], ["W"])
            self.assertIn("Flying", data["keywords"])
        self.assertEqual(sum(1 for t in created_tokens if t.controller == "A"), 3)
        self.assertEqual(sum(1 for t in created_tokens if t.controller == "B"), 3)

        # A: 1 existing + 3 new = 4 creatures -> +8 life; B: 0 + 3 = 3 creatures -> +6 life!
        self.assertEqual(result.second.creature_counts, {"A": 4, "B": 3})
        self.assertEqual(result.second.life_gained, {"A": 8, "B": 6})
        self.assertEqual(game.state.players["A"].life, life_before["A"] + 8)
        self.assertEqual(game.state.players["B"].life, life_before["B"] + 6)
        self.assertEqual(game.state.players["C"].life, life_before["C"])

        # Case 2: Different opponents (B gets tokens, C gets life gain).
        game2 = self.session(80620004)
        self.add(game2.engine, "Savannah Lions", seat="C", ref="c-lion")
        life2_before = {seat: game2.state.players[seat].life for seat in "ABCD"}
        self.checkpoint(game2)
        result2 = owner.resolve_dual_opponent_spell(
            game2.engine,
            effects,
            actor="A",
            first_opponent="B",
            second_opponent="C",
            stack_ref="stack:tok-life-diff",
        )
        self.assertEqual(result2.opponents, ("B", "C"))
        self.assertEqual(result2.second.creature_counts, {"A": 3, "C": 1})
        self.assertEqual(result2.second.life_gained, {"A": 6, "C": 2})
        self.assertEqual(game2.state.players["A"].life, life2_before["A"] + 6)
        self.assertEqual(game2.state.players["B"].life, life2_before["B"])
        self.assertEqual(game2.state.players["C"].life, life2_before["C"] + 2)

    def test_sacrifice_draw_zero_creatures_and_sequential_graveyard_return(self) -> None:
        # Case 1: Different opponents — B has 0 creatures (draws 0 cards!), A sacrifices and draws 2.
        # C is chosen for sequential graveyard return (A returns first, then C returns second).
        game = self.session(80620005)
        self._give_player_hexproof(game, "B", "hex-b-sac")
        a_sac = self.add(game.engine, "Grizzly Bears", seat="A", ref="a-sac-creature")
        a_gy = self.add(game.engine, "Savannah Lions", seat="A", zone="graveyard", ref="a-gy-creature")
        c_gy = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="c-gy-creature")
        self._stage_library_cards(game, "A", 4, "sac-lib-a")
        self._stage_library_cards(game, "B", 4, "sac-lib-b")
        hands_before = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        self.checkpoint(game)

        _, effects, _, _ = dual_opponent_offering_template(SACRIFICE_RETURN_TEXT)
        result = owner.resolve_dual_opponent_spell(
            game.engine,
            effects,
            actor="A",
            first_opponent="B",  # 0 creatures, hexproof legal
            second_opponent="C",  # different opponent for return
            stack_ref="stack:sac-ret-diff",
            sacrifice_choices={"A": a_sac.ref, "B": None},
            return_choices={"A": a_gy.ref, "C": c_gy.ref},
        )
        self.assertEqual(result.opponents, ("B", "C"))
        self.assertEqual(result.first.sacrificed_refs, {"A": "a-sac-creature", "B": None})
        self.assertEqual(result.first.draws, {"A": 2, "B": 0})
        self.assertEqual(a_sac.zone, "graveyard")
        self.assertEqual(len(game.state.players["A"].zones["hand"]), hands_before["A"] + 2)
        self.assertEqual(len(game.state.players["B"].zones["hand"]), hands_before["B"])

        # Sequential order: controller A returns FIRST, chosen opponent C returns SECOND.
        self.assertEqual(result.second.returned_refs, (("A", "a-gy-creature"), ("C", "c-gy-creature")))
        self.assertEqual(a_gy.zone, "battlefield")
        self.assertEqual(a_gy.controller, "A")
        self.assertEqual(c_gy.zone, "battlefield")
        self.assertEqual(c_gy.controller, "C")

        # Case 2: Same opponent B, where A's sacrificed creature from paragraph 1 is immediately
        # eligible to return in paragraph 2 (no SBAs between paragraphs!), and B's empty GY is a no-op.
        game2 = self.session(80620006)
        a_sac2 = self.add(game2.engine, "Grizzly Bears", seat="A", ref="a-sac-return-same")
        b_sac2 = self.add(game2.engine, "Savannah Lions", seat="B", ref="b-sac-return-same")
        self._stage_library_cards(game2, "A", 3, "sac2-lib-a")
        self._stage_library_cards(game2, "B", 3, "sac2-lib-b")
        self.checkpoint(game2)

        result2 = owner.resolve_dual_opponent_spell(
            game2.engine,
            effects,
            actor="A",
            first_opponent="B",
            second_opponent="B",
            stack_ref="stack:sac-ret-same",
            sacrifice_choices={"A": a_sac2.ref, "B": b_sac2.ref},
            return_choices={"A": a_sac2.ref, "B": b_sac2.ref},
        )
        self.assertEqual(result2.first.draws, {"A": 2, "B": 2})
        self.assertEqual(result2.second.returned_refs, (("A", "a-sac-return-same"), ("B", "b-sac-return-same")))
        self.assertEqual(a_sac2.zone, "battlefield")
        self.assertEqual(b_sac2.zone, "battlefield")

    def test_wrong_actor_invalid_choices_rollback_privacy_and_replay(self) -> None:
        game = self.session(80620007)
        a_bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="sec-a-bear")
        a_land = self.add(game.engine, "Plains", seat="A", ref="sec-a-land")
        b_bear = self.add(game.engine, "Grizzly Bears", seat="B", ref="sec-b-bear")
        a_gy = self.add(game.engine, "Savannah Lions", seat="A", zone="graveyard", ref="sec-a-gy")
        self.add(game.engine, "Island", seat="A", zone="hand", ref="secret-hand-sentinel-a")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)

        _, draw_effects, _, _ = dual_opponent_offering_template(DRAW_UNTAP_TEXT)
        _, sac_effects, _, _ = dual_opponent_offering_template(SACRIFICE_RETURN_TEXT)

        # Wrong actor rejected with zero state mutation.
        with self.assertRaises(GameRuleError):
            owner.resolve_dual_opponent_spell(
                game.engine,
                draw_effects,
                actor="B",
                first_opponent="C",
                second_opponent="D",
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Invalid opponents (self, unknown) rejected atomically BEFORE paragraph 1 runs.
        for first_opp, second_opp in (("A", "B"), ("B", "A"), ("B", "Z")):
            with self.subTest(first_opp=first_opp, second_opp=second_opp):
                with self.assertRaises(GameRuleError):
                    owner.resolve_dual_opponent_spell(
                        game.engine,
                        draw_effects,
                        actor="A",
                        first_opponent=first_opp,
                        second_opponent=second_opp,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Invalid sacrifice choices (missing mandatory, non-creature, wrong controller) roll back cleanly.
        for bad_sac in (
            {"A": None, "B": b_bear.ref},
            {"A": a_land.ref, "B": b_bear.ref},
            {"A": b_bear.ref, "B": a_bear.ref},
            {"A": a_bear.ref, "B": b_bear.ref, "C": "extra"},
        ):
            with self.subTest(bad_sac=bad_sac):
                with self.assertRaises(GameRuleError):
                    owner.resolve_dual_opponent_step(
                        game.engine,
                        sac_effects[0],
                        actor="A",
                        opponent="B",
                        sacrifice_choices=bad_sac,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Invalid graveyard return choices (missing mandatory, wrong owner, empty graveyard given ref) roll back cleanly.
        for bad_ret in (
            {"A": None, "B": None},
            {"A": a_bear.ref, "B": None},
            {"A": a_gy.ref, "B": a_gy.ref},
        ):
            with self.subTest(bad_ret=bad_ret):
                with self.assertRaises(GameRuleError):
                    owner.resolve_dual_opponent_step(
                        game.engine,
                        sac_effects[1],
                        actor="A",
                        opponent="B",
                        return_choices=bad_ret,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy: hidden hand sentinel in seat A stays redacted from opponents and spectators.
        for principal in ("pilot:B", "pilot:C", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn("secret-hand-sentinel-a", packet_text)

        # Replay(load=True) reproduces exact authoritative state hash.
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
