"""Focused tests for neutral combat-damage dynamic punisher sacrifice triggers."""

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
from quorune.carddb import CardDatabase
from quorune.compiler.dynamic_punisher_sacrifice_templates import (
    dynamic_punisher_sacrifice_body_template,
    dynamic_punisher_sacrifice_template,
    dynamic_punisher_sacrifice_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import dynamic_punisher_sacrifice as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError

TARGET_ORACLE_ID = "c857de66-f4e0-4e97-ad01-fac623af8225"
EXACT_TRIGGER_LINE = (
    "Whenever this creature deals combat damage to a player, that player loses life "
    "equal to the number of creatures they control unless they sacrifice a creature of their choice."
)
EXACT_BODY = (
    "that player loses life equal to the number of creatures they control "
    "unless they sacrifice a creature of their choice."
)
CANONICAL_EVENT_CONDITION = {
    "all": [
        {"field": "target_kind", "op": "eq", "value": "player"},
        {"field": "combat", "op": "truthy", "value": True},
        {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
    ]
}


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class DynamicPunisherSacrificeUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_generalization_and_negative_wordings_dynamic_punisher_sacrifice(self) -> None:
        compiled = dynamic_punisher_sacrifice_template(EXACT_TRIGGER_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertIn("fixed-affected-player-sacrifice", mechanics)
        self.assertIn("sacrifice", mechanics)
        self.assertEqual(
            effects,
            (
                owner.dynamic_punisher_sacrifice_effect(
                    controller="$controller",
                    affected_player="$context.target",
                    permanent_type="creature",
                ),
            ),
        )
        self.assertEqual(
            owner.dynamic_punisher_sacrifice_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Generalized wording without "of their choice" and across supported permanent types
        variants = (
            ("creatures", "a", "creature", False),
            ("artifacts", "an", "artifact", True),
            ("enchantments", "an", "enchantment", True),
            ("lands", "a", "land", True),
            ("permanents", "a", "permanent", True),
            ("planeswalkers", "a", "planeswalker", True),
        )
        for plural, article, singular, with_choice in variants:
            suffix = " of their choice" if with_choice else ""
            text = (
                f"Whenever this creature deals combat damage to a player, "
                f"that player loses life equal to the number of {plural} they control "
                f"unless they sacrifice {article} {singular}{suffix}."
            )
            with self.subTest(permanent_type=singular):
                result = dynamic_punisher_sacrifice_template(text, source_is_permanent=True)
                self.assertIsNotNone(result)
                self.assertEqual(
                    result[1],
                    (owner.dynamic_punisher_sacrifice_effect(permanent_type=singular),),
                )

        # Trigger binding wrapper accepts valid source combat damage binding
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value="damage.dealt.self"),
            variant="source_combat_damage_player",
            active_zone="battlefield",
            body=EXACT_BODY,
            event_condition=CANONICAL_EVENT_CONDITION,
        )
        self.assertEqual(dynamic_punisher_sacrifice_trigger_template(good_binding, EXACT_BODY), compiled)
        self.assertEqual(dynamic_punisher_sacrifice_body_template(EXACT_BODY, source_is_permanent=True), compiled)

        # Wrong event, variant, zone, body, or spoofed event_condition fail closed
        for bad_binding in (
            SimpleNamespace(
                event=SimpleNamespace(value="damage.dealt"),
                variant="source_combat_damage_player",
                active_zone="battlefield",
                body=EXACT_BODY,
                event_condition=CANONICAL_EVENT_CONDITION,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="damage.dealt.self"),
                variant="source_damage_player",
                active_zone="battlefield",
                body=EXACT_BODY,
                event_condition=CANONICAL_EVENT_CONDITION,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="damage.dealt.self"),
                variant="source_combat_damage_player",
                active_zone="graveyard",
                body=EXACT_BODY,
                event_condition=CANONICAL_EVENT_CONDITION,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="damage.dealt.self"),
                variant="source_combat_damage_player",
                active_zone="battlefield",
                body="other body",
                event_condition=CANONICAL_EVENT_CONDITION,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="damage.dealt.self"),
                variant="source_combat_damage_player",
                active_zone="battlefield",
                body=EXACT_BODY,
                event_condition={"all": [{"field": "target_kind", "op": "eq", "value": "player"}]},
            ),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(dynamic_punisher_sacrifice_trigger_template(bad_binding, EXACT_BODY))

        # Non-permanent or unknown source fails closed
        self.assertIsNone(dynamic_punisher_sacrifice_template(EXACT_TRIGGER_LINE, source_is_permanent=False))
        self.assertIsNone(dynamic_punisher_sacrifice_template(EXACT_TRIGGER_LINE, source_is_permanent=None))
        self.assertIsNone(dynamic_punisher_sacrifice_body_template(EXACT_BODY, source_is_permanent=False))

        # Negative nearby wordings must all fail closed
        bad_clauses = (
            "",
            "Whenever this creature deals damage to a player, that player loses life equal to the number of creatures they control unless they sacrifice a creature of their choice.",
            "Whenever this creature deals combat damage to a planeswalker, that player loses life equal to the number of creatures they control unless they sacrifice a creature of their choice.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of creatures they control unless they sacrifice an artifact of their choice.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of artifacts they control unless they sacrifice a artifact of their choice.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of creatures they control unless they sacrifice an creature of their choice.",
            "Whenever this creature deals combat damage to a player, that player loses 3 life unless they sacrifice a creature of their choice.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of creatures you control unless they sacrifice a creature of their choice.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of creatures they control unless they sacrifice another creature.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of creatures they control unless they sacrifice a nontoken creature.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of creatures they control unless they sacrifice a creature at random.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of creatures they control unless they sacrifice a creature of your choice.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of creatures they control instead of sacrificing a creature.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of creatures they control unless they sacrifice a creature of their choice. Draw a card.",
            "Whenever this creature deals combat damage to a player, that player loses life equal to the number of creatures they control unless they discard a card.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(dynamic_punisher_sacrifice_template(bad, source_is_permanent=True))

    def test_oracle_db_text_and_trigger_body_match_dynamic_punisher_sacrifice(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        self.assertEqual(record.type_line, "Artifact Creature \u2014 Necron")
        self.assertEqual(record.power, "5")
        self.assertEqual(record.toughness, "4")
        self.assertIn("Flying", record.keywords)
        self.assertIn("Unearth", record.keywords)
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertEqual(lines, ["Flying", EXACT_TRIGGER_LINE, "Unearth {6}{B}{B}"])
        compiled = dynamic_punisher_sacrifice_template(lines[1], source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.dynamic_punisher_sacrifice_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_program_and_spec_invariants_dynamic_punisher_sacrifice(self) -> None:
        effect = owner.dynamic_punisher_sacrifice_effect()
        base_program = {
            "event": "damage.dealt.self",
            "active_zone": "battlefield",
            "ability_id": "test:dynamic-punisher-sacrifice",
            "event_condition": CANONICAL_EVENT_CONDITION,
            "coverage": (owner.MECHANIC,),
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.dynamic_punisher_sacrifice_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "damage.dealt"},
            {"active_zone": "graveyard"},
            {"event_condition": {"all": [{"field": "target_kind", "op": "eq", "value": "player"}]}},
            {"event_condition": None},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.dynamic_punisher_sacrifice_effect(controller="A"),)},
            {"effects": (owner.dynamic_punisher_sacrifice_effect(affected_player="B"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.dynamic_punisher_sacrifice_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        for bad_kwargs in (
            {"controller": ""},
            {"affected_player": ""},
            {"permanent_type": "vehicle"},
            {"permanent_type": "battle"},
            {"permanent_type": "CREATURE"},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    owner.dynamic_punisher_sacrifice_effect(**bad_kwargs)


class DynamicPunisherSacrificeEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Dynamic punisher sacrifice",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _trigger_item(self, *, controller: str = "A", target: str = "B") -> SimpleNamespace:
        return SimpleNamespace(
            controller=controller,
            context={
                "event": "damage.dealt",
                "combat": True,
                "target_kind": "player",
                "target": target,
            },
        )

    def test_sacrifice_path_avoids_all_life_loss(self) -> None:
        game = self.session(80601001)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="attacker-sac")
        c1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-crit-1")
        c2 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-crit-2")
        c3 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-crit-3")
        self.checkpoint(game)
        effect = owner.dynamic_punisher_sacrifice_effect()
        before_life = game.state.players["B"].life

        result = owner.resolve_dynamic_punisher_sacrifice(
            game.engine,
            effect,
            actor="B",
            affected_player="B",
            selected_ref=c2.ref,
            source_card=source,
            stack_item=self._trigger_item(controller="A", target="B"),
        )
        self.assertTrue(result.sacrificed)
        self.assertFalse(result.declined)
        self.assertFalse(result.no_eligible)
        self.assertEqual(result.permanent_count_at_resolution, 3)
        self.assertEqual(result.eligible_count, 3)
        self.assertEqual(result.sacrificed_ref, c2.ref)
        self.assertEqual(result.life_loss_requested, 0)
        self.assertEqual(result.life_lost, 0)
        self.assertEqual(game.state.players["B"].life, before_life)
        self.assertEqual(c2.zone, "graveyard")
        self.assertIn(c2.object_id, game.state.players["B"].zones["graveyard"])
        self.assertEqual(c1.zone, "battlefield")
        self.assertEqual(c3.zone, "battlefield")

    def test_decline_path_loses_life_equal_to_creatures_at_resolution(self) -> None:
        game = self.session(80601002)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="attacker-dec")
        c1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-dec-1")
        c2 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-dec-2")
        c3 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-dec-3")
        self.add(game.engine, "Plains", seat="B", ref="b-land-ignored")
        self.checkpoint(game)
        effect = owner.dynamic_punisher_sacrifice_effect()
        before_life = game.state.players["B"].life

        # Decline with 3 creatures (land is NOT counted) -> loses exactly 3 life
        res1 = owner.resolve_dynamic_punisher_sacrifice(
            game.engine,
            effect,
            actor="B",
            affected_player="B",
            selected_ref=None,
            source_card=source,
            stack_item=self._trigger_item(controller="A", target="B"),
        )
        self.assertFalse(res1.sacrificed)
        self.assertTrue(res1.declined)
        self.assertFalse(res1.no_eligible)
        self.assertEqual(res1.permanent_count_at_resolution, 3)
        self.assertEqual(res1.eligible_count, 3)
        self.assertEqual(res1.life_loss_requested, 3)
        self.assertEqual(res1.life_lost, 3)
        self.assertEqual(game.state.players["B"].life, before_life - 3)
        self.assertEqual(c1.zone, "battlefield")
        self.assertEqual(c2.zone, "battlefield")
        self.assertEqual(c3.zone, "battlefield")

        # Count is evaluated dynamically at resolution: add a 4th creature -> loses 4 life
        self.add(game.engine, "Grizzly Bears", seat="B", ref="b-dec-4")
        res2 = owner.resolve_dynamic_punisher_sacrifice(
            game.engine,
            effect,
            actor="B",
            affected_player="B",
            selected_ref=None,
            source_card=source,
        )
        self.assertEqual(res2.permanent_count_at_resolution, 4)
        self.assertEqual(res2.life_lost, 4)
        self.assertEqual(game.state.players["B"].life, before_life - 7)

    def test_zero_creatures_path_is_clean_noop(self) -> None:
        game = self.session(80601003)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="attacker-zero")
        self.add(game.engine, "Plains", seat="B", ref="b-only-land")
        self.checkpoint(game)
        effect = owner.dynamic_punisher_sacrifice_effect()
        before_hash = authoritative_state_hash(game.state)
        before_life = game.state.players["B"].life

        result = owner.resolve_dynamic_punisher_sacrifice(
            game.engine,
            effect,
            actor="B",
            affected_player="B",
            selected_ref=None,
            source_card=source,
            stack_item=self._trigger_item(controller="A", target="B"),
        )
        self.assertFalse(result.sacrificed)
        self.assertFalse(result.declined)
        self.assertTrue(result.no_eligible)
        self.assertEqual(result.permanent_count_at_resolution, 0)
        self.assertEqual(result.eligible_count, 0)
        self.assertEqual(result.life_loss_requested, 0)
        self.assertEqual(result.life_lost, 0)
        self.assertEqual(game.state.players["B"].life, before_life)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

    def test_cant_sacrifice_still_counts_for_life_loss(self) -> None:
        game = self.session(80601004)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="attacker-proh")
        p1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-proh-1")
        p2 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-proh-2")
        self.checkpoint(game)
        effect = owner.dynamic_punisher_sacrifice_effect()
        before_hash = authoritative_state_hash(game.state)
        before_life = game.state.players["B"].life

        with patch(
            "quorune.sacrifice_prohibition_model.sacrifice_is_prohibited",
            side_effect=lambda _state, card: card.object_id in {p1.object_id, p2.object_id},
        ):
            # Cannot choose a prohibited creature; state hash is preserved
            with self.assertRaises(GameRuleError):
                owner.resolve_dynamic_punisher_sacrifice(
                    game.engine,
                    effect,
                    actor="B",
                    affected_player="B",
                    selected_ref=p1.ref,
                    source_card=source,
                )
            self.assertEqual(authoritative_state_hash(game.state), before_hash)

            # With 0 eligible sacrifices, both prohibited creatures STILL count for life loss (CR 118.12)
            result = owner.resolve_dynamic_punisher_sacrifice(
                game.engine,
                effect,
                actor="B",
                affected_player="B",
                selected_ref=None,
                source_card=source,
            )
            self.assertFalse(result.sacrificed)
            self.assertFalse(result.declined)
            self.assertTrue(result.no_eligible)
            self.assertEqual(result.permanent_count_at_resolution, 2)
            self.assertEqual(result.eligible_count, 0)
            self.assertEqual(result.life_loss_requested, 2)
            self.assertEqual(result.life_lost, 2)
            self.assertEqual(game.state.players["B"].life, before_life - 2)

        # Adding a legal creature allows sacrificing it to avoid losing life for all 3 creatures
        legal = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-legal")
        after_life = game.state.players["B"].life
        with patch(
            "quorune.sacrifice_prohibition_model.sacrifice_is_prohibited",
            side_effect=lambda _state, card: card.object_id in {p1.object_id, p2.object_id},
        ):
            res_paid = owner.resolve_dynamic_punisher_sacrifice(
                game.engine,
                effect,
                actor="B",
                affected_player="B",
                selected_ref=legal.ref,
                source_card=source,
            )
            self.assertTrue(res_paid.sacrificed)
            self.assertEqual(res_paid.permanent_count_at_resolution, 3)
            self.assertEqual(res_paid.eligible_count, 1)
            self.assertEqual(res_paid.life_lost, 0)
            self.assertEqual(game.state.players["B"].life, after_life)
            self.assertEqual(legal.zone, "graveyard")

    def test_destination_replacement_still_counts_as_sacrifice(self) -> None:
        game = self.session(80601005)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="attacker-rip")
        victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-rip-victim")
        self.add(game.engine, "Grizzly Bears", seat="B", ref="b-rip-other")
        try:
            self.add(game.engine, "Rest in Peace", seat="A", ref="rip-enchant")
        except KeyError:
            self.skipTest(f"Rest in Peace not present in {self.db_path.name}")
        self.checkpoint(game)
        effect = owner.dynamic_punisher_sacrifice_effect()
        before_life = game.state.players["B"].life

        result = owner.resolve_dynamic_punisher_sacrifice(
            game.engine,
            effect,
            actor="B",
            affected_player="B",
            selected_ref=victim.ref,
            source_card=source,
        )
        self.assertTrue(result.sacrificed)
        self.assertEqual(result.life_lost, 0)
        self.assertEqual(game.state.players["B"].life, before_life)
        self.assertEqual(victim.zone, "exile")

    def test_multiplayer_stolen_creature_and_uninvolved_seat_isolation(self) -> None:
        game = self.session(80601006)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="attacker-mp")
        third_seat = "C" if "C" in game.state.players else "A"
        borrowed = self.add(game.engine, "Grizzly Bears", seat=third_seat, ref="owned-by-third")
        borrowed.controller = "B"
        uninvolved = self.add(game.engine, "Grizzly Bears", seat=third_seat, ref="third-own")
        self.checkpoint(game)
        effect = owner.dynamic_punisher_sacrifice_effect()
        before_hash = authoritative_state_hash(game.state)
        before_life = game.state.players["B"].life

        # Seat B cannot sacrifice a creature controlled by another player
        with self.assertRaises(GameRuleError):
            owner.resolve_dynamic_punisher_sacrifice(
                game.engine,
                effect,
                actor="B",
                affected_player="B",
                selected_ref=uninvolved.ref,
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Only B's controlled creature (the borrowed one) is counted
        self.assertEqual(
            len(owner.controlled_matching_permanents(game.engine, player="B", permanent_type="creature")),
            1,
        )

        # Sacrificing the borrowed creature sends it to its owner's graveyard and avoids life loss
        result = owner.resolve_dynamic_punisher_sacrifice(
            game.engine,
            effect,
            actor="B",
            affected_player="B",
            selected_ref=borrowed.ref,
            source_card=source,
        )
        self.assertTrue(result.sacrificed)
        self.assertEqual(result.permanent_count_at_resolution, 1)
        self.assertEqual(result.life_lost, 0)
        self.assertEqual(game.state.players["B"].life, before_life)
        self.assertEqual(borrowed.zone, "graveyard")
        self.assertIn(borrowed.object_id, game.state.players[third_seat].zones["graveyard"])
        self.assertNotIn(borrowed.object_id, game.state.players["B"].zones["graveyard"])
        self.assertEqual(uninvolved.zone, "battlefield")

    def test_wrong_actor_invalid_selection_rollback_privacy_and_replay_dynamic_punisher_sacrifice(self) -> None:
        game = self.session(80601007)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="attacker-sec")
        victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-sec-crit")
        noncreature = self.add(game.engine, "Plains", seat="B", ref="b-sec-land")
        self.checkpoint(game)
        effect = owner.dynamic_punisher_sacrifice_effect()
        before_hash = authoritative_state_hash(game.state)

        # Wrong actor (attacker A trying to choose for damaged player B) fails closed preserving hash
        for wrong_actor in ("A", *(("C",) if "C" in game.state.players else ())):
            with self.subTest(wrong_actor=wrong_actor):
                with self.assertRaises(GameRuleError):
                    owner.resolve_dynamic_punisher_sacrifice(
                        game.engine,
                        effect,
                        actor=wrong_actor,
                        affected_player="B",
                        selected_ref=victim.ref,
                        source_card=source,
                        stack_item=self._trigger_item(controller="A", target="B"),
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Wrong stack_item target, non-creature, unknown ref, and malformed effect fail closed
        with self.assertRaises(GameRuleError):
            owner.resolve_dynamic_punisher_sacrifice(
                game.engine,
                effect,
                actor="B",
                affected_player="B",
                selected_ref=victim.ref,
                source_card=source,
                stack_item=self._trigger_item(controller="A", target="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        for bad_ref in (source.ref, noncreature.ref, "no-such-object"):
            with self.subTest(bad_ref=bad_ref):
                with self.assertRaises(GameRuleError):
                    owner.resolve_dynamic_punisher_sacrifice(
                        game.engine,
                        effect,
                        actor="B",
                        affected_player="B",
                        selected_ref=bad_ref,
                        source_card=source,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        for bad_effect in (
            {**effect, "extra": True},
            {**effect, owner.FIELD: 99},
        ):
            with self.subTest(bad_effect=bad_effect):
                with self.assertRaises(GameRuleError):
                    owner.resolve_dynamic_punisher_sacrifice(
                        game.engine,
                        bad_effect,
                        actor="B",
                        affected_player="B",
                        selected_ref=victim.ref,
                        source_card=source,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy: unrelated hand cards remain redacted from opponent and spectator packets
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        # Game record replay(load=True) preserves authoritative state hash
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

    def test_prepare_and_complete_choice_flow(self) -> None:
        effect = owner.dynamic_punisher_sacrifice_effect()
        rows = [
            SimpleNamespace(
                ref="obj:b-1",
                logical_object_id="lid:b-1",
                types=("creature",),
                phased_out=False,
                sacrifice_prohibited=False,
            ),
            SimpleNamespace(
                ref="obj:b-2",
                logical_object_id="lid:b-2",
                types=("creature",),
                phased_out=False,
                sacrifice_prohibited=True,
            ),
            SimpleNamespace(
                ref="obj:b-land",
                logical_object_id="lid:b-land",
                types=("land",),
                phased_out=False,
                sacrifice_prohibited=False,
            ),
        ]
        query = SimpleNamespace(
            active_seats=("A", "B"),
            objects=lambda **_kwargs: list(rows),
        )
        ctx = SimpleNamespace(
            query=query,
            actor="A",  # attacker controls trigger; chooser MUST be damaged player B
            affected_player="B",
            stack_ref="stack:1",
            stack_label="combat damage trigger",
        )
        prep = owner.prepare_dynamic_punisher_sacrifice(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj:b-1",))
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)
        self.assertEqual(prep.request.public_context["affected_player"], "B")
        self.assertEqual(prep.request.public_context["permanent_count"], 2)
        self.assertEqual(prep.continuation_effect["_choice_actor"], "B")

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        # Wrong actor rejected
        with self.assertRaises(SemanticChoiceError):
            owner.complete_dynamic_punisher_sacrifice(
                continuation,
                {"actor": "A", "objects": ("obj:b-1",)},
                query,
            )
        # Prohibited creature rejected
        with self.assertRaises(SemanticChoiceError):
            owner.complete_dynamic_punisher_sacrifice(
                continuation,
                {"actor": "B", "objects": ("obj:b-2",)},
                query,
            )
        # Sacrifice path emits DomainEffectIntent owned by B
        sac_done = owner.complete_dynamic_punisher_sacrifice(
            continuation,
            {"actor": "B", "objects": ("obj:b-1",)},
            query,
        )
        self.assertEqual(len(sac_done.intents), 1)
        self.assertEqual(sac_done.intents[0].actor, "B")
        self.assertEqual(sac_done.intents[0].effect["selected_ref"], "obj:b-1")
        self.assertEqual(sac_done.intents[0].effect["affected_player"], "B")
        # Decline path emits DomainEffectIntent owned by B with selected_ref=None (triggers life loss)
        dec_done = owner.complete_dynamic_punisher_sacrifice(
            continuation,
            {"actor": "B", "objects": ()},
            query,
        )
        self.assertEqual(len(dec_done.intents), 1)
        self.assertEqual(dec_done.intents[0].actor, "B")
        self.assertIsNone(dec_done.intents[0].effect["selected_ref"])
        self.assertEqual(dec_done.intents[0].effect["affected_player"], "B")


if __name__ == "__main__":
    unittest.main()
