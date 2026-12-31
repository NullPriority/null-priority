"""Focused tests for neutral upkeep sacrifice + LKI power life loss or tap+life penalty."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.sac_power_loss_or_penalty_templates import (
    sac_power_loss_or_penalty_body,
    sac_power_loss_or_penalty_template,
    sac_power_loss_or_penalty_trigger_template,
)
from quorune.continuous_effect_model import ContinuousOperation, Layer
from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import sac_power_loss_or_penalty as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.condition_schema_common import controller_step_condition
from quorune.sacrifice_prohibition_model import sacrifice_is_prohibited


EXACT_BODY_OTHER = (
    "sacrifice a creature other than this creature, then each opponent loses life "
    "equal to the sacrificed creature's power. If you can't sacrifice a creature, "
    "tap this creature and you lose 7 life."
)
EXACT_LINE_OTHER = f"At the beginning of your upkeep, {EXACT_BODY_OTHER}"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class SacPowerLossOrPenaltyUnitTests(unittest.TestCase):
    def test_template_compilation_and_negative_wordings_sac_power_loss_or_penalty(self) -> None:
        compiled = sac_power_loss_or_penalty_template(EXACT_LINE_OTHER, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (
                owner.sac_power_loss_or_penalty_effect(
                    penalty_life=7,
                    controller="$controller",
                    exclude_source=True,
                ),
            ),
        )
        self.assertEqual(
            owner.sac_power_loss_or_penalty_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Body helper matches exact body and parameterizes positive penalty values
        self.assertEqual(
            sac_power_loss_or_penalty_body(EXACT_BODY_OTHER, source_is_permanent=True),
            compiled,
        )
        curly = (
            "At the beginning of your upkeep, sacrifice a creature other than this creature, "
            "then each opponent loses life equal to the sacrificed creature\u2019s power. "
            "If you can\u2019t sacrifice a creature, tap this creature and you lose 7 life"
        )
        self.assertEqual(sac_power_loss_or_penalty_template(curly, source_is_permanent=True), compiled)

        # General non-excluding variant with a different positive penalty amount
        general_line = (
            "At the beginning of your upkeep, sacrifice a creature, then each opponent loses life "
            "equal to the sacrificed creature's power. If you can't sacrifice a creature, "
            "tap this creature and you lose 4 life."
        )
        general = sac_power_loss_or_penalty_template(general_line, source_is_permanent=True)
        self.assertIsNotNone(general)
        self.assertEqual(
            general[1],
            (
                owner.sac_power_loss_or_penalty_effect(
                    penalty_life=4,
                    controller="$controller",
                    exclude_source=False,
                ),
            ),
        )

        # Trigger wrapper enforces exact event, zone, and controller upkeep condition
        upkeep_cond = controller_step_condition("upkeep")
        upkeep_binding = SimpleNamespace(
            event=SimpleNamespace(value="step.begin"),
            active_zone="battlefield",
            event_condition=upkeep_cond,
        )
        self.assertEqual(
            sac_power_loss_or_penalty_trigger_template(upkeep_binding, EXACT_BODY_OTHER),
            compiled,
        )
        for bad_binding in (
            SimpleNamespace(
                event=SimpleNamespace(value="step.begin"),
                active_zone="battlefield",
                event_condition=controller_step_condition("end"),
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="step.begin"),
                active_zone="battlefield",
                event_condition=None,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="step.begin"),
                active_zone="graveyard",
                event_condition=upkeep_cond,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter"),
                active_zone="battlefield",
                event_condition=upkeep_cond,
            ),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(
                    sac_power_loss_or_penalty_trigger_template(bad_binding, EXACT_BODY_OTHER)
                )

        # Non-permanent or unknown source_is_permanent must fail closed
        self.assertIsNone(sac_power_loss_or_penalty_template(EXACT_LINE_OTHER, source_is_permanent=False))
        self.assertIsNone(sac_power_loss_or_penalty_template(EXACT_LINE_OTHER, source_is_permanent=None))
        self.assertIsNone(sac_power_loss_or_penalty_body(EXACT_BODY_OTHER, source_is_permanent=False))
        self.assertIsNone(sac_power_loss_or_penalty_body(EXACT_BODY_OTHER, source_is_permanent=None))

        # Negative nearby wordings must all fail closed
        bad_lines = (
            "",
            EXACT_LINE_OTHER.replace("your upkeep", "your end step"),
            EXACT_LINE_OTHER.replace("your upkeep", "each player's upkeep"),
            EXACT_LINE_OTHER.replace("your upkeep", "each upkeep"),
            EXACT_LINE_OTHER.replace("sacrifice a creature", "you may sacrifice a creature"),
            EXACT_LINE_OTHER.replace("sacrifice a creature", "sacrifice target creature"),
            EXACT_LINE_OTHER.replace("sacrifice a creature", "sacrifice a permanent"),
            EXACT_LINE_OTHER.replace("sacrifice a creature", "sacrifice a nontoken creature"),
            EXACT_LINE_OTHER.replace("sacrifice a creature", "sacrifice two creatures"),
            EXACT_LINE_OTHER.replace("creature's power", "creature's toughness"),
            EXACT_LINE_OTHER.replace("creature's power", "creature's mana value"),
            EXACT_LINE_OTHER.replace("each opponent", "target opponent"),
            EXACT_LINE_OTHER.replace("each opponent", "each player"),
            EXACT_LINE_OTHER.replace(", then each opponent", ". If you do, each opponent"),
            EXACT_LINE_OTHER.replace("lose 7 life", "lose 0 life"),
            EXACT_LINE_OTHER.replace("lose 7 life", "lose X life"),
            EXACT_LINE_OTHER.replace("lose 7 life", "lose -3 life"),
            EXACT_LINE_OTHER.replace("tap this creature", "sacrifice this creature"),
            EXACT_LINE_OTHER.replace(
                "tap this creature and you lose 7 life",
                "you lose 7 life and tap this creature",
            ),
            (
                "At the beginning of your upkeep, sacrifice a creature other than this creature, "
                "then each opponent loses life equal to the sacrificed creature's power."
            ),
            f"{EXACT_LINE_OTHER} Draw a card.",
        )
        for bad in bad_lines:
            with self.subTest(bad=bad):
                self.assertIsNone(sac_power_loss_or_penalty_template(bad, source_is_permanent=True))

    def test_program_and_spec_invariants_sac_power_loss_or_penalty(self) -> None:
        effect = owner.sac_power_loss_or_penalty_effect(penalty_life=7)
        base_program = {
            "event": "step.begin",
            "active_zone": "battlefield",
            "ability_id": "test:upkeep-sac-power-loss",
            "event_condition": controller_step_condition("upkeep"),
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.sac_power_loss_or_penalty_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"event_condition": controller_step_condition("end")},
            {"event_condition": None},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.sac_power_loss_or_penalty_effect(penalty_life=7, controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.sac_power_loss_or_penalty_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        for bad_penalty in (0, -2, True, "7"):
            with self.subTest(bad_penalty=bad_penalty):
                with self.assertRaises(ValueError):
                    owner.sac_power_loss_or_penalty_effect(penalty_life=bad_penalty)

        # CR 107.1b clamp
        self.assertEqual(owner.clamped_life_loss(-4), 0)
        self.assertEqual(owner.clamped_life_loss(0), 0)
        self.assertEqual(owner.clamped_life_loss(6), 6)

    def test_choice_prepare_and_complete_dispatch_both_branches(self) -> None:
        effect = owner.sac_power_loss_or_penalty_effect(penalty_life=7)
        source = SimpleNamespace(
            object_id="oid-src",
            logical_object_id="lid-src",
            zone_object_ref="src-ref",
        )

        # No other creature -> automatic_preparation emits fallback DomainEffectIntent with selected_ref=None
        empty_query = SimpleNamespace(
            active_seats=("A", "B"),
            objects=lambda **kwargs: (
                SimpleNamespace(ref="src-ref", logical_object_id="lid-src", types=("Creature",)),
            ),
        )
        empty_ctx = SimpleNamespace(
            actor="A",
            source=source,
            query=empty_query,
            stack_ref="stk-1",
            stack_label="upkeep trigger",
        )
        auto = owner.prepare_sac_power_loss_or_penalty(effect, empty_ctx)
        self.assertIsNone(auto.request)
        self.assertEqual(len(auto.preparation_intents), 1)
        self.assertEqual(auto.preparation_intents[0].operation, owner.OPERATION)
        self.assertIsNone(auto.preparation_intents[0].effect["selected_ref"])
        self.assertEqual(auto.preparation_intents[0].effect["source_object_id"], "oid-src")

        # Eligible other creature -> mandatory ObjectChoice excluding source
        ally_row = SimpleNamespace(ref="ally-ref", logical_object_id="lid-ally", types=("Creature",))
        pop_query = SimpleNamespace(
            active_seats=("A", "B"),
            objects=lambda **kwargs: (
                SimpleNamespace(ref="src-ref", logical_object_id="lid-src", types=("Creature",)),
                ally_row,
            ),
        )
        pop_ctx = SimpleNamespace(
            actor="A",
            source=source,
            query=pop_query,
            stack_ref="stk-2",
            stack_label="upkeep trigger",
        )
        prep = owner.prepare_sac_power_loss_or_penalty(effect, pop_ctx)
        self.assertIsNotNone(prep.request)
        self.assertFalse(prep.request.choice.optional)
        self.assertEqual(prep.request.choice.minimum, 1)
        self.assertEqual(prep.request.choice.legal_refs, ("ally-ref",))

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        completion = owner.complete_sac_power_loss_or_penalty(
            continuation, {"objects": ["ally-ref"]}, pop_query
        )
        self.assertEqual(len(completion.intents), 1)
        self.assertEqual(completion.intents[0].effect["selected_ref"], "ally-ref")

        with self.assertRaises(Exception):
            owner.complete_sac_power_loss_or_penalty(
                continuation, {"objects": []}, pop_query
            )


class SacPowerLossOrPenaltyEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Sac power loss or penalty",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _add_layer7c_pt_mod(self, engine, card, power_delta: int, toughness_delta: int) -> None:
        create_resolution_continuous_effect(
            engine,
            source=ResolutionEffectSource(f"l7c-{card.object_id}-{power_delta}-{toughness_delta}"),
            targets=(card,),
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            operations=(ContinuousOperation("modify_power_toughness", (power_delta, toughness_delta)),),
        )

    def test_multiplayer_sacrifice_uses_lki_layer7_power_and_negative_clamp(self) -> None:
        game = self.session(80506001)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-mp")
        buffed = self.add(game.engine, "Grizzly Bears", seat="A", ref="sac-buffed")
        debuffed = self.add(game.engine, "Grizzly Bears", seat="A", ref="sac-neg")
        zero_p = self.add(game.engine, "Grizzly Bears", seat="A", ref="sac-zero")
        self._add_layer7c_pt_mod(game.engine, buffed, 3, 3)    # 2/2 -> 5/5
        self._add_layer7c_pt_mod(game.engine, debuffed, -5, 0)  # 2/2 -> -3/2 (clamps to 0, CR 107.1b)
        self._add_layer7c_pt_mod(game.engine, zero_p, -2, 0)    # 2/2 -> 0/2
        self.checkpoint(game)

        opponents = [seat for seat in game.engine.active_seats if seat != "A"]
        self.assertGreaterEqual(len(opponents), 3)
        start_life = {seat: game.state.players[seat].life for seat in game.engine.active_seats}
        effect = owner.sac_power_loss_or_penalty_effect(penalty_life=7, exclude_source=True)

        # Buffed creature (5 power) -> sacrificed to graveyard, every opponent loses 5 life
        res_buff = owner.resolve_sac_power_loss_or_penalty(
            game.engine,
            effect,
            actor="A",
            selected_ref=buffed.ref,
            source_card=source,
        )
        self.assertFalse(res_buff.fallback_triggered)
        self.assertFalse(res_buff.source_tapped)
        self.assertFalse(source.tapped)
        self.assertEqual(res_buff.destination, "graveyard")
        self.assertEqual(buffed.zone, "graveyard")
        self.assertEqual(res_buff.lki_power, 5)
        self.assertEqual(res_buff.opponent_life_loss_requested, 5)
        self.assertEqual(res_buff.controller_penalty_life_lost, 0)
        self.assertEqual(game.state.players["A"].life, start_life["A"])
        for opp in opponents:
            self.assertEqual(game.state.players[opp].life, start_life[opp] - 5)

        # Negative power (-3) -> sacrificed, clamped to 0 life loss per CR 107.1b
        res_neg = owner.resolve_sac_power_loss_or_penalty(
            game.engine,
            effect,
            actor="A",
            selected_ref=debuffed.ref,
            source_card=source,
        )
        self.assertFalse(res_neg.fallback_triggered)
        self.assertEqual(res_neg.destination, "graveyard")
        self.assertEqual(res_neg.lki_power, -3)
        self.assertEqual(res_neg.opponent_life_loss_requested, 0)
        for opp in opponents:
            self.assertEqual(game.state.players[opp].life, start_life[opp] - 5)

        # Zero power (0) -> sacrificed, 0 life loss
        res_zero = owner.resolve_sac_power_loss_or_penalty(
            game.engine,
            effect,
            actor="A",
            selected_ref=zero_p.ref,
            source_card=source,
        )
        self.assertFalse(res_zero.fallback_triggered)
        self.assertEqual(res_zero.destination, "graveyard")
        self.assertEqual(res_zero.lki_power, 0)
        self.assertEqual(res_zero.opponent_life_loss_requested, 0)
        for opp in opponents:
            self.assertEqual(game.state.players[opp].life, start_life[opp] - 5)

    def test_borrowed_creature_sacrifices_to_owners_graveyard(self) -> None:
        game = self.session(80506002)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-borrow")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="B", ref="owned-by-b")
        borrowed.controller = "A"
        self._add_layer7c_pt_mod(game.engine, borrowed, 2, 0)  # 2/2 -> 4/2
        self.checkpoint(game)

        opponents = [seat for seat in game.engine.active_seats if seat != "A"]
        start_life = {seat: game.state.players[seat].life for seat in game.engine.active_seats}
        effect = owner.sac_power_loss_or_penalty_effect(penalty_life=7, exclude_source=True)

        result = owner.resolve_sac_power_loss_or_penalty(
            game.engine,
            effect,
            actor="A",
            selected_ref=borrowed.ref,
            source_card=source,
        )
        self.assertFalse(result.fallback_triggered)
        self.assertEqual(result.owner, "B")
        self.assertEqual(result.destination, "graveyard")
        self.assertIn(borrowed.object_id, game.state.players["B"].zones["graveyard"])
        self.assertNotIn(borrowed.object_id, game.state.players["A"].zones["graveyard"])
        self.assertEqual(result.lki_power, 4)
        for opp in opponents:
            self.assertEqual(game.state.players[opp].life, start_life[opp] - 4)

    def test_destination_replacement_exiles_and_still_causes_life_loss(self) -> None:
        game = self.session(80506003)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-rip")
        ally = self.add(game.engine, "Grizzly Bears", seat="A", ref="ally-rip")
        try:
            self.add(game.engine, "Rest in Peace", seat="B", ref="rip-enchant")
        except KeyError:
            self.skipTest(f"Rest in Peace not present in {self.db_path.name}")
        self.checkpoint(game)

        opponents = [seat for seat in game.engine.active_seats if seat != "A"]
        start_life = {seat: game.state.players[seat].life for seat in game.engine.active_seats}
        effect = owner.sac_power_loss_or_penalty_effect(penalty_life=7, exclude_source=True)

        result = owner.resolve_sac_power_loss_or_penalty(
            game.engine,
            effect,
            actor="A",
            selected_ref=ally.ref,
            source_card=source,
        )
        self.assertFalse(result.fallback_triggered)
        self.assertEqual(result.destination, "exile")
        self.assertEqual(ally.zone, "exile")
        self.assertEqual(result.lki_power, 2)
        for opp in opponents:
            self.assertEqual(game.state.players[opp].life, start_life[opp] - 2)

    def test_fallback_when_only_self_taps_source_and_loses_penalty_life(self) -> None:
        game = self.session(80506004)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-only")
        self.checkpoint(game)
        opponents = [seat for seat in game.engine.active_seats if seat != "A"]
        start_life = {seat: game.state.players[seat].life for seat in game.engine.active_seats}
        effect = owner.sac_power_loss_or_penalty_effect(penalty_life=7, exclude_source=True)

        # Cannot force self-sacrifice when no other creature exists
        before_hash = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            owner.resolve_sac_power_loss_or_penalty(
                game.engine,
                effect,
                actor="A",
                selected_ref=source.ref,
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Fallback: taps source and controller loses 7 life; opponents untouched
        result = owner.resolve_sac_power_loss_or_penalty(
            game.engine,
            effect,
            actor="A",
            selected_ref=None,
            source_card=source,
        )
        self.assertTrue(result.fallback_triggered)
        self.assertTrue(result.source_present)
        self.assertTrue(result.source_tapped)
        self.assertTrue(source.tapped)
        self.assertEqual(source.zone, "battlefield")
        self.assertEqual(result.controller_penalty_life_requested, 7)
        self.assertEqual(result.controller_penalty_life_lost, 7)
        self.assertEqual(game.state.players["A"].life, start_life["A"] - 7)
        for opp in opponents:
            self.assertEqual(game.state.players[opp].life, start_life[opp])

        # Already tapped source: skips redundant tap transition, still loses penalty life
        res_tapped = owner.resolve_sac_power_loss_or_penalty(
            game.engine,
            effect,
            actor="A",
            selected_ref=None,
            source_card=source,
        )
        self.assertTrue(res_tapped.fallback_triggered)
        self.assertTrue(res_tapped.source_present)
        self.assertFalse(res_tapped.source_tapped)
        self.assertTrue(source.tapped)
        self.assertEqual(game.state.players["A"].life, start_life["A"] - 14)

    def test_fallback_when_source_left_battlefield_skips_tap_and_still_loses_life(self) -> None:
        game = self.session(80506005)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-gone")
        src_oid = source.object_id
        src_lid = source.logical_object_id
        game.engine.move_card(source.object_id, "graveyard", reason="removed before resolution")
        self.checkpoint(game)
        start_a = game.state.players["A"].life
        effect = owner.sac_power_loss_or_penalty_effect(penalty_life=7, exclude_source=True)

        result = owner.resolve_sac_power_loss_or_penalty(
            game.engine,
            effect,
            actor="A",
            selected_ref=None,
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
        )
        self.assertTrue(result.fallback_triggered)
        self.assertFalse(result.source_present)
        self.assertFalse(result.source_tapped)
        self.assertFalse(source.tapped)
        self.assertEqual(result.controller_penalty_life_lost, 7)
        self.assertEqual(game.state.players["A"].life, start_a - 7)

    def test_sacrifice_prohibition_triggers_fallback_cleanly(self) -> None:
        game = self.session(80506006)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-prohib")
        rope = self.add(game.engine, "Hithlain Rope", seat="A", ref="rope-prohib")
        ensoul = self.add(game.engine, "Ensoul Artifact", seat="A", zone="hand", ref="ensoul-prohib")
        self.add(game.engine, "Island", seat="A", ref="island-prohib-1")
        self.add(game.engine, "Island", seat="A", ref="island-prohib-2")
        self.assert_closed(game, ensoul)
        self.prepare(game, mana={"U": 2})
        self.checkpoint(game)
        # Cast Ensoul Artifact legally on Hithlain Rope so it becomes a 5/5 creature that can't be sacrificed
        self.cast(game, "A", ensoul, targets=[rope.ref])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(sacrifice_is_prohibited(game.state, rope))
        self.assertIn(
            "creature",
            {t.casefold() for t in game.engine._type_parts(str(game.engine._effective_card_data(rope).get("type_line") or ""))[0]},
        )

        start_a = game.state.players["A"].life
        effect = owner.sac_power_loss_or_penalty_effect(penalty_life=7, exclude_source=True)
        # Only other creature is the animated Hithlain Rope, which can't be sacrificed -> fallback!
        result = owner.resolve_sac_power_loss_or_penalty(
            game.engine,
            effect,
            actor="A",
            selected_ref=None,
            source_card=source,
        )
        self.assertTrue(result.fallback_triggered)
        self.assertTrue(result.source_tapped)
        self.assertEqual(rope.zone, "battlefield")
        self.assertEqual(game.state.players["A"].life, start_a - 7)

    def test_wrong_actor_invalid_selection_rollback_privacy_and_replay_sac_power_loss_or_penalty(self) -> None:
        game = self.session(80506007)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-sec")
        ally = self.add(game.engine, "Grizzly Bears", seat="A", ref="ally-sec")
        noncreature = self.add(game.engine, "Plains", seat="A", ref="land-sec")
        opp_creature = self.add(game.engine, "Grizzly Bears", seat="B", ref="opp-sec")
        self.checkpoint(game)
        effect = owner.sac_power_loss_or_penalty_effect(penalty_life=7, exclude_source=True)
        before_hash = authoritative_state_hash(game.state)

        # Wrong actor fails closed without mutation
        with self.assertRaises(GameRuleError):
            owner.resolve_sac_power_loss_or_penalty(
                game.engine,
                effect,
                actor="B",
                selected_ref=ally.ref,
                source_card=source,
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Declining when an eligible creature exists fails closed
        with self.assertRaises(GameRuleError):
            owner.resolve_sac_power_loss_or_penalty(
                game.engine,
                effect,
                actor="A",
                selected_ref=None,
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Selecting self, noncreature, opponent's creature, or unknown ref all fail closed
        for bad_ref in (source.ref, noncreature.ref, opp_creature.ref, "no-such-object"):
            with self.subTest(bad_ref=bad_ref):
                with self.assertRaises(GameRuleError):
                    owner.resolve_sac_power_loss_or_penalty(
                        game.engine,
                        effect,
                        actor="A",
                        selected_ref=bad_ref,
                        source_card=source,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy: unrelated hand cards remain redacted from opponents and spectators
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        # Verify record replay(load=True) hash matches cleanly on the checkpointed game
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
