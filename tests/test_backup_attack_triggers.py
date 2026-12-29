"""Focused tests for neutral Backup-compatible self-attack triggers.

Covers:
1. Reanimate target nonland permanent card with mana value X or less from your
   graveyard to the battlefield, where X is this creature's power.
2. For each attacking modified creature you control, create a tapped and
   attacking token that's a copy of that creature. Exile those tokens at end
   of combat.
3. Look at the top X cards of your library, where X is its power. You may put
   a permanent card with mana value X or less from among them onto the
   battlefield. Put the rest on the bottom of your library in a random order.
"""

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
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.carddb import CardDatabase
from quorune.compiler.attached_granted_ability_nodes import attached_granted_ability_plan
from quorune.compiler.backup_attack_triggers_templates import (
    attack_copy_modified_body,
    attack_copy_modified_template,
    attack_look_top_power_body,
    attack_look_top_power_template,
    attack_reanimate_nonland_body,
    attack_reanimate_nonland_template,
    backup_attack_trigger_body,
    backup_attack_trigger_result,
    backup_attack_trigger_template,
)
from quorune.compiler.granted_program_bounds import granted_effect_values_are_closed
from quorune.continuous_effect_model import ContinuousOperation, Layer
from quorune.continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from quorune.created_token_cleanup_model import CreatedTokenCleanupSpec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import backup_attack_triggers as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.temporary_ability_grant import (
    backup_node_capabilities,
    decode_temporary_ability_grant,
)
from quorune.semantic_choices.model import SemanticChoiceError

EXACT_REANIMATE_BODY = (
    "return target nonland permanent card with mana value X or less "
    "from your graveyard to the battlefield, where X is this creature's power."
)
EXACT_REANIMATE_FULL = "Whenever this creature attacks, " + EXACT_REANIMATE_BODY

EXACT_COPY_MODIFIED_BODY = (
    "for each attacking modified creature you control, "
    "create a tapped and attacking token that's a copy of that creature. "
    "Exile those tokens at end of combat."
)
EXACT_COPY_MODIFIED_REMINDER_BODY = (
    EXACT_COPY_MODIFIED_BODY
    + " (Equipment, Auras you control, and counters are modifications.)"
)
EXACT_COPY_MODIFIED_FULL = "Whenever this creature attacks, " + EXACT_COPY_MODIFIED_BODY
EXACT_COPY_MODIFIED_REMINDER_FULL = (
    "Whenever this creature attacks, " + EXACT_COPY_MODIFIED_REMINDER_BODY
)

EXACT_LOOK_TOP_POWER_BODY = (
    "look at the top X cards of your library, where X is its power. "
    "You may put a permanent card with mana value X or less from among them onto the battlefield. "
    "Put the rest on the bottom of your library in a random order."
)
EXACT_LOOK_TOP_POWER_FULL = "Whenever this creature attacks, " + EXACT_LOOK_TOP_POWER_BODY


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _source_attack_binding(body: str) -> SimpleNamespace:
    return SimpleNamespace(
        event=SimpleNamespace(value=owner.EVENT),
        active_zone=owner.ACTIVE_ZONE,
        variant=owner.VARIANT,
        event_condition=dict(owner.SOURCE_ATTACK_CONDITION),
        body=body,
    )


def _base_program(
    *,
    template_id: str,
    effects: tuple[dict, ...],
    target_schema: dict | None,
    coverage: tuple[str, ...],
) -> SimpleNamespace:
    return SimpleNamespace(
        event=owner.EVENT,
        active_zone=owner.ACTIVE_ZONE,
        event_condition=dict(owner.SOURCE_ATTACK_CONDITION),
        cost_schema=None,
        target_schema=target_schema,
        trigger_limit=None,
        destination=None,
        handlers=(),
        effects=effects,
        coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, *coverage),
        provenance={"template_id": template_id},
    )


class BackupAttackTriggerTemplateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_attack_results_require_their_registered_runtime_owners(self) -> None:
        from quorune.effect_runtime.triggered_effects import RESOLUTION_HANDLERS
        from quorune.semantic_runtime import default_semantic_handler_registry
        from quorune.semantics import VALID_EFFECT_OPERATIONS

        registry = default_semantic_handler_registry()
        for operation, dependencies in (
            (owner.COPY_MODIFIED_OPERATION, owner.COPY_MODIFIED_DEPENDENCIES),
            (owner.LOOK_TOP_POWER_OPERATION, owner.LOOK_TOP_POWER_DEPENDENCIES),
        ):
            with self.subTest(operation=operation):
                self.assertNotIn(operation, VALID_EFFECT_OPERATIONS)
                self.assertIn(operation, RESOLUTION_HANDLERS)
                handler = registry.describe(operation)
                self.assertIsNotNone(handler)
                self.assertCountEqual(handler["capability_dependencies"], dependencies)

    def test_reanimate_template_positive_and_negative(self) -> None:
        compiled = attack_reanimate_nonland_body(EXACT_REANIMATE_BODY)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.REANIMATE_TEMPLATE)
        self.assertEqual(effects, (owner.attack_reanimate_nonland_effect(),))
        self.assertEqual(target_schema, owner.attack_reanimate_nonland_target_schema())
        self.assertEqual(
            owner.attack_reanimate_nonland_node_capabilities(effects, target_schema, mechanics),
            owner.REANIMATE_DEPENDENCIES,
        )
        self.assertEqual(attack_reanimate_nonland_template(EXACT_REANIMATE_FULL), compiled)
        self.assertEqual(backup_attack_trigger_template(EXACT_REANIMATE_FULL), compiled)
        self.assertEqual(
            backup_attack_trigger_result(_source_attack_binding(EXACT_REANIMATE_BODY), EXACT_REANIMATE_BODY),
            (compiled, True),
        )

        # Curly apostrophe and omitted period
        curly = EXACT_REANIMATE_FULL.replace("'", "\u2019").rstrip(".")
        self.assertEqual(attack_reanimate_nonland_template(curly), compiled)

        # Negative wordings must fail closed
        for bad in (
            "",
            EXACT_REANIMATE_BODY.replace("nonland permanent", "permanent"),
            EXACT_REANIMATE_BODY.replace("nonland permanent", "creature"),
            EXACT_REANIMATE_BODY.replace("your graveyard", "an opponent's graveyard"),
            EXACT_REANIMATE_BODY.replace("to the battlefield", "to the battlefield tapped"),
            EXACT_REANIMATE_BODY.replace("power", "toughness"),
            EXACT_REANIMATE_BODY.replace("target ", "up to one target "),
            EXACT_REANIMATE_BODY + " Draw a card.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(attack_reanimate_nonland_body(bad))
        self.assertIsNone(attack_reanimate_nonland_body(None))  # type: ignore[arg-type]

        # Wrong binding fails closed
        bad_binding = _source_attack_binding(EXACT_REANIMATE_BODY)
        bad_binding.event_condition = {"field": "attacker", "op": "eq", "value": "$source.ref"}
        self.assertIsNone(backup_attack_trigger_result(bad_binding, EXACT_REANIMATE_BODY))

    def test_copy_modified_template_positive_and_negative(self) -> None:
        compiled = attack_copy_modified_body(EXACT_COPY_MODIFIED_BODY)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.COPY_MODIFIED_TEMPLATE)
        self.assertEqual(effects, (owner.attack_copy_modified_effect(),))
        self.assertIsNone(target_schema)
        self.assertEqual(
            owner.attack_copy_modified_node_capabilities(effects, target_schema, mechanics),
            owner.COPY_MODIFIED_DEPENDENCIES,
        )
        self.assertEqual(attack_copy_modified_body(EXACT_COPY_MODIFIED_REMINDER_BODY), compiled)
        self.assertEqual(attack_copy_modified_template(EXACT_COPY_MODIFIED_FULL), compiled)
        self.assertEqual(attack_copy_modified_template(EXACT_COPY_MODIFIED_REMINDER_FULL), compiled)
        self.assertEqual(
            backup_attack_trigger_result(
                _source_attack_binding(EXACT_COPY_MODIFIED_REMINDER_BODY),
                EXACT_COPY_MODIFIED_REMINDER_BODY,
            ),
            (compiled, True),
        )

        # Negative wordings must fail closed
        for bad in (
            "",
            EXACT_COPY_MODIFIED_BODY.replace("modified ", ""),
            EXACT_COPY_MODIFIED_BODY.replace("for each attacking", "for each other attacking"),
            EXACT_COPY_MODIFIED_BODY.replace("Exile those tokens", "Sacrifice those tokens"),
            EXACT_COPY_MODIFIED_BODY.replace("at end of combat", "at the beginning of the next end step"),
            EXACT_COPY_MODIFIED_BODY.replace("Exile those tokens at end of combat.", ""),
            EXACT_COPY_MODIFIED_BODY + " Draw a card.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(attack_copy_modified_body(bad))
        self.assertIsNone(attack_copy_modified_template(None))  # type: ignore[arg-type]

    def test_look_top_power_template_positive_and_negative(self) -> None:
        compiled = attack_look_top_power_body(EXACT_LOOK_TOP_POWER_BODY)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.LOOK_TOP_POWER_TEMPLATE)
        self.assertEqual(effects, (owner.attack_look_top_power_effect(),))
        self.assertIsNone(target_schema)
        self.assertEqual(
            owner.attack_look_top_power_node_capabilities(effects, target_schema, mechanics),
            owner.LOOK_TOP_POWER_DEPENDENCIES,
        )
        self.assertEqual(attack_look_top_power_template(EXACT_LOOK_TOP_POWER_FULL), compiled)
        self.assertEqual(backup_attack_trigger_body(EXACT_LOOK_TOP_POWER_BODY), compiled)
        self.assertEqual(
            backup_attack_trigger_result(
                _source_attack_binding(EXACT_LOOK_TOP_POWER_BODY),
                EXACT_LOOK_TOP_POWER_BODY,
            ),
            (compiled, True),
        )

        # Negative wordings must fail closed
        for bad in (
            "",
            EXACT_LOOK_TOP_POWER_BODY.replace("look at", "reveal"),
            EXACT_LOOK_TOP_POWER_BODY.replace("its power", "its toughness"),
            EXACT_LOOK_TOP_POWER_BODY.replace("a permanent card", "a creature card"),
            EXACT_LOOK_TOP_POWER_BODY.replace("You may put", "Put"),
            EXACT_LOOK_TOP_POWER_BODY.replace("in a random order", "in any order"),
            EXACT_LOOK_TOP_POWER_BODY + " You gain 2 life.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(attack_look_top_power_body(bad))
        self.assertIsNone(attack_look_top_power_body(123))  # type: ignore[arg-type]

    def test_program_invariants_and_backup_grant_compatibility(self) -> None:
        cases = (
            (
                owner.REANIMATE_TEMPLATE,
                (owner.attack_reanimate_nonland_effect(),),
                owner.attack_reanimate_nonland_target_schema(),
                owner.REANIMATE_CORE_MECHANICS,
                owner.REANIMATE_DEPENDENCIES,
                owner.attack_reanimate_nonland_runtime_dependencies,
                EXACT_REANIMATE_FULL,
                ["Flying"],
                1,
            ),
            (
                owner.COPY_MODIFIED_TEMPLATE,
                (owner.attack_copy_modified_effect(),),
                None,
                owner.COPY_MODIFIED_CORE_MECHANICS,
                owner.COPY_MODIFIED_DEPENDENCIES,
                owner.attack_copy_modified_runtime_dependencies,
                EXACT_COPY_MODIFIED_REMINDER_FULL,
                [],
                1,
            ),
            (
                owner.LOOK_TOP_POWER_TEMPLATE,
                (owner.attack_look_top_power_effect(),),
                None,
                owner.LOOK_TOP_POWER_CORE_MECHANICS,
                owner.LOOK_TOP_POWER_DEPENDENCIES,
                owner.attack_look_top_power_runtime_dependencies,
                EXACT_LOOK_TOP_POWER_FULL,
                [],
                3,
            ),
        )
        for idx, (tmpl, effects, schema, mechanics, expected_deps, dep_fn, full_text, kw, amount) in enumerate(cases, 1):
            with self.subTest(template_id=tmpl):
                program = _base_program(
                    template_id=tmpl,
                    effects=effects,
                    target_schema=schema,
                    coverage=mechanics,
                )
                self.assertEqual(dep_fn(program), expected_deps)

                # Must contain zero unbound $x and pass attached_granted_ability_plan
                self.assertTrue(granted_effect_values_are_closed(effects))
                node = SimpleNamespace(
                    node_id=f"front:n{idx + 1}",
                    kind="triggered_ability",
                    event=owner.EVENT,
                    exact=True,
                    residual_ids=(),
                    effects=effects,
                )
                plan = attached_granted_ability_plan(
                    node=node,
                    quoted_text=full_text,
                    oracle_id=f"00000000-0000-0000-0000-00000000000{idx}",
                    face_id="front",
                    source_line=idx + 1,
                    card_name="Backup Creature",
                    keywords=("Backup", *kw),
                    node_id=node.node_id,
                )
                self.assertIsNotNone(plan)
                self.assertEqual(plan.fragment["kind"], "granted_triggered")
                self.assertEqual(plan.fragment["value"]["event"], owner.EVENT)

                # Verify Backup N grant bundle decodes cleanly and validates capabilities
                grant = {
                    "op": "apply_source_characteristics_until_end_of_turn",
                    "schema_version": 7,
                    "card": "$target.0",
                    "keywords": kw,
                    "ability_fragments": [dict(plan.fragment)],
                    "exclude_source": True,
                    "printed_only": True,
                }
                keywords_out, fragments_out = decode_temporary_ability_grant(grant)
                self.assertEqual(keywords_out, tuple(kw))
                self.assertEqual(len(fragments_out), 1)
                counter_effect = {
                    "op": "place_counters",
                    "card": "$target.0",
                    "counter": "+1/+1",
                    "amount": amount,
                    "source": "$source",
                }
                backup_schema = {
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 1,
                }
                caps = backup_node_capabilities(
                    effects=(counter_effect, grant),
                    target_schema=backup_schema,
                    mechanic_ids=("backup",),
                )
                self.assertIn("trigger.keyword.backup", caps)
                self.assertIn("counter.producer.fixed_effect", caps)
                self.assertIn("target.revalidate_resolution", caps)

                # Wrong event / zone / condition fails closed
                for bad in (
                    {"event": "permanent.enter"},
                    {"active_zone": "graveyard"},
                    {"event_condition": {"field": "attacker", "op": "eq", "value": "$source.ref"}},
                    {"cost_schema": {"tap": True}},
                    {"handlers": ("extra",)},
                ):
                    with self.assertRaises(ValueError):
                        dep_fn(SimpleNamespace(**{**vars(program), **bad}))

        # Reject altered cleanup action/timing
        bad_cleanup = {
            **owner.attack_copy_modified_effect(),
            "cleanup": CreatedTokenCleanupSpec("sacrifice", "end_of_combat").to_dict(),
        }
        with self.assertRaises(ValueError):
            owner.parse_attack_copy_modified_effect(bad_cleanup)

        # Reject public_reveal=True on top-X look
        with self.assertRaises(ValueError):
            owner.parse_attack_look_top_power_effect(
                {**owner.attack_look_top_power_effect(), "public_reveal": True}
            )

    def test_pinned_db_oracle_lines_match_templates(self) -> None:
        # Check exact printed trigger text from the pinned DB when present.
        oracle_expectations = (
            ("d6c7d7a6-2d38-4c06-ab83-bee9cc18de52", owner.REANIMATE_TEMPLATE, 1),
            ("6a871d70-a46d-4357-8c7d-876f7a004eb7", owner.COPY_MODIFIED_TEMPLATE, 1),
            ("a74e41b4-6284-453c-a586-d575735dca65", owner.LOOK_TOP_POWER_TEMPLATE, 3),
        )
        matched = 0
        for oracle_id, expected_template, expected_backup in oracle_expectations:
            try:
                rec = self.db.by_oracle_id(oracle_id)
            except KeyError:
                continue
            matched += 1
            lines = [line.strip() for line in rec.oracle_text.splitlines() if line.strip()]
            self.assertTrue(lines[0].startswith(f"Backup {expected_backup}"))
            attack_line = next(line for line in lines if line.startswith("Whenever this creature attacks,"))
            compiled = backup_attack_trigger_template(attack_line)
            self.assertIsNotNone(compiled, attack_line)
            self.assertEqual(compiled[0], expected_template)
        if matched == 0:
            self.skipTest(f"Backup cluster cards not present in {self.db_path.name}")


class BackupAttackTriggerEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Backup attack triggers",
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

    def _add_if_present(self, engine, name: str, *, seat: str, zone: str, ref: str):
        try:
            return self.add(engine, name, seat=seat, zone=zone, ref=ref)
        except KeyError:
            self.skipTest(f"Card {name!r} not present in {self.db_path.name}")

    def _set_library_top_first(self, engine, seat: str, cards_top_first: list) -> None:
        player = engine.state.players[seat]
        # Engine stores index 0 as bottom and index -1 as top.
        ids = [c.object_id for c in reversed(cards_top_first)]
        if isinstance(getattr(player, "zones", None), dict) and "library" in player.zones:
            player.zones["library"] = ids
        else:
            player.library = ids

    def _library_top_first_ids(self, engine, seat: str) -> list[str]:
        player = engine.state.players[seat]
        if isinstance(getattr(player, "zones", None), dict) and "library" in player.zones:
            return list(reversed(player.zones["library"]))
        return list(reversed(player.library))

    def test_reanimate_nonland_mv_le_power_layer7_lki_clamp_and_negatives(self) -> None:
        game = self.session(80409101)
        engine = game.engine
        attacker = self.add(engine, "Grizzly Bears", seat="A", ref="atk-reanim")  # 2/2
        gy_mv2 = self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="gy-mv2")
        gy_mv0 = self._add_if_present(engine, "Ornithopter", seat="A", zone="graveyard", ref="gy-mv0")
        gy_land = self.add(engine, "Plains", seat="A", zone="graveyard", ref="gy-land")
        gy_instant = self._add_if_present(engine, "Lightning Bolt", seat="A", zone="graveyard", ref="gy-inst")
        gy_opp = self.add(engine, "Grizzly Bears", seat="B", zone="graveyard", ref="gy-opp")
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)

        # Wrong actor rejected before any mutation
        with self.assertRaises(GameRuleError):
            owner.resolve_attack_reanimate_nonland(
                engine,
                actor="B",
                target_ref=gy_mv2.ref,
                source_card=attacker,
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Negative / illegal targets fizzle cleanly with zero state mutation
        for target_ref, expected_reason in (
            (gy_land.ref, "target_is_land"),
            (gy_instant.ref, "target_not_permanent_card"),
            (gy_opp.ref, "not_your_graveyard"),
            ("missing-card-ref", "missing_target"),
        ):
            with self.subTest(target_ref=target_ref):
                res = owner.resolve_attack_reanimate_nonland(
                    engine,
                    actor="A",
                    target_ref=target_ref,
                    source_card=attacker,
                )
                self.assertFalse(res.returned)
                self.assertEqual(res.fizzled_reason, expected_reason)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Negative power clamped to 0: MV 2 fizzles, MV 0 succeeds
        self._add_layer7c_pt_mod(engine, attacker, -4, 0)  # 2 -> -2, clamped to 0
        too_big = owner.resolve_attack_reanimate_nonland(
            engine,
            actor="A",
            target_ref=gy_mv2.ref,
            source_card=attacker,
        )
        self.assertFalse(too_big.returned)
        self.assertEqual(too_big.source_power, 0)
        self.assertEqual(too_big.fizzled_reason, "mana_value_exceeds_power")

        zero_ok = owner.resolve_attack_reanimate_nonland(
            engine,
            actor="A",
            target_ref=gy_mv0.ref,
            source_card=attacker,
        )
        self.assertTrue(zero_ok.returned)
        self.assertEqual(zero_ok.source_power, 0)
        self.assertEqual(gy_mv0.zone, "battlefield")
        self.assertEqual(gy_mv0.controller, "A")

        # Layer 7 buff lifts power above 2 and allows MV 2 reanimate
        self._add_layer7c_pt_mod(engine, attacker, 5, 0)  # -2 + 5 = 3
        eligible = owner.eligible_attack_reanimate_nonland_targets(engine, actor="A", source_power=3)
        self.assertIn(gy_mv2, eligible)
        self.assertNotIn(gy_land, eligible)
        self.assertNotIn(gy_instant, eligible)
        self.assertNotIn(gy_opp, eligible)

        # Snapshot LKI power (3), remove attacker, then resolve using LKI snapshot
        snap = owner.capture_source_power_snapshot(engine, attacker)
        engine.move_card(attacker.object_id, "graveyard", reason="removed before resolution")
        lki_res = owner.resolve_attack_reanimate_nonland(
            engine,
            actor="A",
            target_ref=gy_mv2.ref,
            source_snapshot=snap,
        )
        self.assertTrue(lki_res.returned)
        self.assertTrue(lki_res.used_lki)
        self.assertEqual(lki_res.source_power, 3)
        self.assertEqual(gy_mv2.zone, "battlefield")
        self.assertEqual(gy_mv2.controller, "A")

        # Moving an already-returned card cannot be reanimated again
        gone = owner.resolve_attack_reanimate_nonland(
            engine,
            actor="A",
            target_ref=gy_mv2.ref,
            source_snapshot=snap,
        )
        self.assertFalse(gone.returned)
        self.assertEqual(gone.fizzled_reason, "not_in_graveyard")

    def test_reanimate_replay_hash_and_mutation_kill_on_clamp(self) -> None:
        game = self.session(80409102)
        self.add(game.engine, "Grizzly Bears", seat="A", ref="src-rp1")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

        # Mutation kill: removing negative-power clamp breaks CR 107.1b bound.
        self.assertEqual(owner.effective_power_bound(-3), 0)
        with patch.object(owner, "effective_power_bound", lambda p: p):
            with self.assertRaises(AssertionError):
                self.assertEqual(owner.effective_power_bound(-3), 0)

    def test_copy_modified_attackers_cr700_9_multiplayer_and_end_of_combat_exile(self) -> None:
        game = self.session(80409201)
        engine = game.engine
        with_counter = self.add(engine, "Grizzly Bears", seat="A", ref="mod-counter")
        with_counter.counters["+1/+1"] = 1

        equipped = self.add(engine, "Grizzly Bears", seat="A", ref="mod-equipped")
        equipment = self._add_if_present(engine, "Short Sword", seat="B", zone="battlefield", ref="opp-equip")
        equipment.attached_to = equipped.object_id
        equipped.attachments.append(equipment.object_id)

        own_aura_creature = self.add(engine, "Grizzly Bears", seat="A", ref="mod-own-aura")
        own_aura = self._add_if_present(engine, "Pacifism", seat="A", zone="battlefield", ref="own-aura")
        own_aura.attached_to = own_aura_creature.object_id
        own_aura_creature.attachments.append(own_aura.object_id)

        opp_aura_creature = self.add(engine, "Grizzly Bears", seat="A", ref="unmod-opp-aura")
        opp_aura = self._add_if_present(engine, "Pacifism", seat="B", zone="battlefield", ref="opp-aura")
        opp_aura.attached_to = opp_aura_creature.object_id
        opp_aura_creature.attachments.append(opp_aura.object_id)

        plain_attacker = self.add(engine, "Grizzly Bears", seat="A", ref="unmod-plain")
        non_attacking_mod = self.add(engine, "Grizzly Bears", seat="A", ref="mod-not-atk")
        non_attacking_mod.counters["+1/+1"] = 1

        # Verify CR 700.9 modified classification
        self.assertTrue(owner.is_modified_creature_on_battlefield(engine, with_counter, controller="A"))
        self.assertTrue(owner.is_modified_creature_on_battlefield(engine, equipped, controller="A"))
        self.assertTrue(owner.is_modified_creature_on_battlefield(engine, own_aura_creature, controller="A"))
        self.assertFalse(owner.is_modified_creature_on_battlefield(engine, opp_aura_creature, controller="A"))
        self.assertFalse(owner.is_modified_creature_on_battlefield(engine, plain_attacker, controller="A"))

        # Stage declared attackers (non_attacking_mod deliberately excluded).
        game.state.combat.attackers = {
            with_counter.ref: "B",
            equipped.ref: "B",
            own_aura_creature.ref: "B",
            opp_aura_creature.ref: "B",
            plain_attacker.ref: "B",
        }
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        effect = owner.attack_copy_modified_effect()

        # Wrong actor rejected with state hash preserved
        with self.assertRaises(GameRuleError):
            owner.resolve_attack_copy_modified_creatures(
                engine,
                effect,
                actor="B",
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Positive resolution: copies ONLY the 3 attacking modified creatures
        result = owner.resolve_attack_copy_modified_creatures(engine, effect, actor="A")
        self.assertEqual(
            set(result.modified_attackers),
            {with_counter.ref, equipped.ref, own_aura_creature.ref},
        )
        self.assertEqual(len(result.created_refs), 3)
        self.assertIsNotNone(result.delayed_trigger_id)

        tokens = [c for c in game.state.cards.values() if c.ref in set(result.created_refs)]
        self.assertEqual(len(tokens), 3)
        for tok in tokens:
            self.assertEqual(tok.zone, "battlefield")
            self.assertTrue(tok.is_token)
            self.assertTrue(tok.tapped)
            self.assertEqual(tok.controller, "A")

        # Verify delayed trigger is scheduled specifically for combat/end_combat exile
        delayed = [
            t
            for t in game.state.delayed_triggers
            if t.trigger_id == result.delayed_trigger_id
        ]
        self.assertEqual(len(delayed), 1)
        self.assertEqual(delayed[0].event_kind, "step.begin")
        self.assertEqual(delayed[0].condition, {"phase": "combat", "step": "end_combat"})
        self.assertTrue(delayed[0].once)

        # One token leaves battlefield before end of combat; others stay on battlefield.
        early_gone = tokens[0]
        engine.move_card(early_gone.object_id, "graveyard", reason="destroyed before end of combat")

        # Fire matching end_combat delayed trigger and execute its canonical cleanup effect.
        from quorune.effect_runtime.linked_zone_movement import apply_move_if_in_zone
        from quorune.trigger_processing import TriggerProcessingOwner

        end_combat_ctx = {
            "phase": "combat",
            "step": "end_combat",
            "player": game.state.active_player,
        }
        tpo = TriggerProcessingOwner(engine)
        matched = tpo.matching_delayed_triggers("step.begin", end_combat_ctx)
        self.assertEqual([t.trigger_id for t in matched], [result.delayed_trigger_id])
        for trig in matched:
            item = tpo.materialize_delayed_trigger(trig, event_context=end_combat_ctx)
            for dyn in item.context.get("dynamic_effects", ()):
                apply_move_if_in_zone(
                    engine,
                    dyn,
                    actor=trig.controller,
                    operation=dyn["op"],
                    reason=trig.label,
                )

        for tok in tokens[1:]:
            self.assertEqual(tok.zone, "exile")
        # Originals remain untouched on battlefield!
        for orig in (with_counter, equipped, own_aura_creature):
            self.assertEqual(orig.zone, "battlefield")

    def test_copy_modified_noop_and_replay_hash(self) -> None:
        game = self.session(80409202)
        engine = game.engine
        plain = self.add(engine, "Grizzly Bears", seat="A", ref="plain-only")
        game.state.combat.attackers = {plain.ref: "B"}
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

        res = owner.resolve_attack_copy_modified_creatures(
            engine,
            owner.attack_copy_modified_effect(),
            actor="A",
        )
        self.assertEqual(res.modified_attackers, ())
        self.assertEqual(res.created_refs, ())
        self.assertIsNone(res.delayed_trigger_id)

        # Mutation kill: treating opponent Aura as modifying fails CR 700.9 assertion.
        opp_aura_target = self.add(engine, "Grizzly Bears", seat="A", ref="mut-target")
        opp_aura = self._add_if_present(engine, "Pacifism", seat="B", zone="battlefield", ref="mut-opp-aura")
        opp_aura.attached_to = opp_aura_target.object_id
        opp_aura_target.attachments.append(opp_aura.object_id)
        self.assertFalse(owner.is_modified_creature_on_battlefield(engine, opp_aura_target, controller="A"))
        with patch.object(owner, "is_modified_creature_on_battlefield", lambda *a, **k: True):
            with self.assertRaises(AssertionError):
                self.assertFalse(owner.is_modified_creature_on_battlefield(engine, opp_aura_target, controller="A"))

    def test_look_top_power_privacy_sentinel_lki_clamp_and_deterministic_random_bottom(self) -> None:
        game = self.session(80409301)
        engine = game.engine
        attacker = self.add(engine, "Grizzly Bears", seat="A", ref="atk-look")  # 2/2
        self._add_layer7c_pt_mod(engine, attacker, 1, 0)  # 2 -> 3

        pick = self.add(engine, "Grizzly Bears", seat="A", zone="library", ref="lib-pick-mv2")
        sentinel = self.add(engine, "Plains", seat="A", zone="library", ref="secret-sentinel-alpha-77")
        too_expensive = self._add_if_present(
            engine,
            "Baneslayer Angel",
            seat="A",
            zone="library",
            ref="lib-mv5-over",
        )
        untouched = self.add(engine, "Plains", seat="A", zone="library", ref="lib-untouched-below")
        self._set_library_top_first(engine, "A", [pick, sentinel, too_expensive, untouched])
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)
        effect = owner.attack_look_top_power_effect()

        # Wrong actor rejected before any mutation
        with self.assertRaises(GameRuleError):
            owner.resolve_attack_look_top_power(
                engine,
                effect,
                actor="B",
                chosen_ref=pick.ref,
                source_card=attacker,
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Choosing a card with MV > X or outside top X fails closed before mutation
        for bad_ref in (too_expensive.ref, untouched.ref, "nonexistent-card"):
            with self.subTest(bad_ref=bad_ref):
                with self.assertRaises(GameRuleError):
                    owner.resolve_attack_look_top_power(
                        engine,
                        effect,
                        actor="A",
                        chosen_ref=bad_ref,
                        source_card=attacker,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Check prepare_attack_look_top_power privacy: public_context has NO sentinel info
        rows = [
            SimpleNamespace(ref=c.ref, types=("creature" if c is pick else "land",), mana_value=(2 if c is pick else 0))
            for c in (pick, sentinel, too_expensive, untouched)
        ]
        rows[2] = SimpleNamespace(ref=too_expensive.ref, types=("creature",), mana_value=5)
        fake_query = SimpleNamespace(
            library_refs=lambda actor, top_first=True: (pick.ref, sentinel.ref, too_expensive.ref, untouched.ref),
            objects=lambda zones=(), owner=None: rows,
            active_seats=("A", "B"),
        )
        fake_ctx = SimpleNamespace(
            actor="A",
            stack_ref="stack:test:1",
            stack_label="Test look trigger",
            query=fake_query,
        )
        prep = owner.prepare_attack_look_top_power(effect, fake_ctx, source_power=3)
        public_ctx_text = json.dumps(dict(prep.request.public_context))
        self.assertNotIn("secret-sentinel-alpha-77", public_ctx_text)
        self.assertNotIn(sentinel.object_id, public_ctx_text)
        self.assertEqual(prep.request.public_context["look_count"], 3)
        self.assertEqual(prep.request.public_context["max_mana_value"], 3)

        # Completing with out-of-bounds choice fails closed
        cont = SimpleNamespace(effect=prep.continuation_effect)
        with self.assertRaises(SemanticChoiceError):
            owner.complete_attack_look_top_power(cont, {"objects": [too_expensive.ref]}, fake_query)

        # Resolve with deterministic seed: pick enters battlefield; sentinel + too_expensive go to bottom
        log_before = len(game.state.events)
        res = owner.resolve_attack_look_top_power(
            engine,
            effect,
            actor="A",
            chosen_ref=pick.ref,
            source_card=attacker,
            rng_seed="deterministic-seed-42",
        )
        self.assertEqual(res.look_count, 3)
        self.assertEqual(res.max_mana_value, 3)
        self.assertFalse(res.used_lki)
        self.assertEqual(res.looked_count, 3)
        self.assertEqual(res.put_onto_battlefield, pick.ref)
        self.assertEqual(res.bottomed_count, 2)
        self.assertIsNotNone(res.order_digest)
        self.assertFalse(res.declined)
        self.assertEqual(pick.zone, "battlefield")
        self.assertEqual(pick.controller, "A")

        # Top of library is still `untouched`; bottom 2 are sentinel & too_expensive.
        lib_top_first = self._library_top_first_ids(engine, "A")
        self.assertEqual(lib_top_first[0], untouched.object_id)
        self.assertEqual(set(lib_top_first[1:]), {sentinel.object_id, too_expensive.object_id})

        # Privacy check on public event log AND opponent/spectator packets
        new_log_text = json.dumps([e.details for e in game.state.events[log_before:]])
        self.assertNotIn("secret-sentinel-alpha-77", new_log_text)
        self.assertNotIn(sentinel.object_id, new_log_text)
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn("secret-sentinel-alpha-77", packet_text)

    def test_look_top_power_negative_clamp_short_library_lki_decline_and_replay(self) -> None:
        game = self.session(80409302)
        engine = game.engine
        attacker = self.add(engine, "Grizzly Bears", seat="A", ref="atk-look-2")  # 2/2
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

        effect = owner.attack_look_top_power_effect()

        # Negative power clamped to 0 -> clean no-op
        self._add_layer7c_pt_mod(engine, attacker, -5, 0)  # 2 -> -3 -> 0
        c1 = self.add(engine, "Grizzly Bears", seat="A", zone="library", ref="short-1")
        c2 = self.add(engine, "Plains", seat="A", zone="library", ref="short-2")
        self._set_library_top_first(engine, "A", [c1, c2])
        zero_res = owner.resolve_attack_look_top_power(
            engine,
            effect,
            actor="A",
            source_card=attacker,
        )
        self.assertEqual(zero_res.look_count, 0)
        self.assertEqual(zero_res.looked_count, 0)
        self.assertEqual(zero_res.skipped_reason, "zero_power")

        # Short library (2 cards) with LKI power 5: looks at 2 cards, max_mv stays 5, decline bottoms both
        self._add_layer7c_pt_mod(engine, attacker, 8, 0)  # -3 + 8 = 5
        snap = owner.capture_source_power_snapshot(engine, attacker)
        engine.move_card(attacker.object_id, "graveyard", reason="departed before resolution")
        declined_res = owner.resolve_attack_look_top_power(
            engine,
            effect,
            actor="A",
            chosen_ref=None,
            source_snapshot=snap,
            rng_seed="short-lib-seed-1",
        )
        self.assertTrue(declined_res.used_lki)
        self.assertEqual(declined_res.look_count, 5)
        self.assertEqual(declined_res.max_mana_value, 5)
        self.assertEqual(declined_res.looked_count, 2)
        self.assertEqual(declined_res.bottomed_count, 2)
        self.assertTrue(declined_res.declined)
        self.assertIsNone(declined_res.put_onto_battlefield)


if __name__ == "__main__":
    unittest.main()
