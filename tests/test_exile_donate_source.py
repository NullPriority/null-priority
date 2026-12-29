"""Focused tests for neutral upkeep optional target exile + source control donation."""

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
from quorune.compiler.exile_donate_source_templates import (
    exile_donate_source_body_template,
    exile_donate_source_template,
    exile_donate_source_trigger_template,
)
from quorune.continuous_effect_model import ContinuousEffectDuration, Layer
from quorune.continuous_effect_state import ResolutionEffectSource
from quorune.control_effects import gain_control_of_refs
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import exile_donate_source as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError

TARGET_ORACLE_ID = "c12b8e31-5702-4d3c-80c9-56c87e50679d"
EXACT_UPKEEP_LINE = (
    "At the beginning of your upkeep, you may exile target artifact or enchantment. "
    "If you do, its controller gains control of this enchantment."
)
EXACT_BODY = (
    "you may exile target artifact or enchantment. "
    "If you do, its controller gains control of this enchantment."
)
ARTIFACT_OR_ENCHANTMENT_SCHEMA = {
    "zones": ["battlefield"],
    "categories": ["permanent"],
    "types_any": ["artifact", "enchantment"],
    "count": 1,
}


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB") or os.environ.get("QUORUNE_PINNED_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _snapshot_for(card) -> dict[str, object]:
    return {
        "ref": card.ref,
        "object_id": card.object_id,
        "zone_change_counter": card.zone_change_counter,
        "zone": card.zone,
        "owner": card.owner,
        "controller": card.controller,
    }


def _make_stack_item(
    *,
    ref: str,
    controller: str,
    targets: tuple[str, ...],
    snapshots: dict[str, dict[str, object]],
):
    return SimpleNamespace(
        ref=ref,
        controller=controller,
        targets=targets,
        context={"target_snapshots": snapshots},
    )


class ExileDonateSourceUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_generalized_types_and_variants(self) -> None:
        compiled = exile_donate_source_template(EXACT_UPKEEP_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(target_schema, ARTIFACT_OR_ENCHANTMENT_SCHEMA)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (
                owner.exile_donate_source_effect(
                    controller="$controller",
                    target="$target.0",
                    source="$source.zone_object",
                    optional=True,
                    source_permanent_type="enchantment",
                ),
            ),
        )
        self.assertEqual(
            owner.exile_donate_source_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Body template matches exact phrasing without upkeep prefix
        self.assertEqual(
            exile_donate_source_body_template(EXACT_BODY, source_is_permanent=True),
            compiled,
        )

        # Curly apostrophe, 'that permanent's controller', and omitted trailing period
        variant = (
            "At the beginning of your upkeep, you may exile target artifact or enchantment. "
            "If you do, that permanent\u2019s controller gains control of this enchantment"
        )
        self.assertEqual(exile_donate_source_template(variant, source_is_permanent=True), compiled)

        # Generalized target permanent types and self descriptors
        cases = (
            ("artifact", "artifact", ["artifact"]),
            ("enchantment", "creature", ["enchantment"]),
            ("creature", "land", ["creature"]),
            ("artifact or creature", "permanent", ["artifact", "creature"]),
            ("planeswalker", "planeswalker", ["planeswalker"]),
            ("land", "battle", ["land"]),
        )
        for target_phrase, source_word, expected_types in cases:
            with self.subTest(target=target_phrase, source=source_word):
                text = (
                    f"At the beginning of your upkeep, you may exile target {target_phrase}. "
                    f"If you do, its controller gains control of this {source_word}."
                )
                result = exile_donate_source_template(text, source_is_permanent=True)
                self.assertIsNotNone(result)
                self.assertEqual(result[2]["types_any"], expected_types)
                self.assertEqual(
                    result[1][0][owner.SPEC_FIELD]["source_permanent_type"],
                    source_word,
                )

        # Unqualified permanent and nonland permanent
        perm = exile_donate_source_template(
            "At the beginning of your upkeep, you may exile target permanent. "
            "If you do, its controller gains control of this artifact.",
            source_is_permanent=True,
        )
        self.assertIsNotNone(perm)
        self.assertEqual(perm[2]["zones"], ["battlefield"])
        self.assertEqual(perm[2]["categories"], ["permanent"])

        nonland = exile_donate_source_template(
            "At the beginning of your upkeep, you may exile target nonland permanent. "
            "If you do, its controller gains control of this creature.",
            source_is_permanent=True,
        )
        self.assertIsNotNone(nonland)
        self.assertEqual(nonland[2]["types_none"], ["land"])

        # Trigger binding wrapper accepts battlefield 'your upkeep' only
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value="step.begin"),
            active_zone="battlefield",
            variant="your upkeep",
        )
        self.assertEqual(exile_donate_source_trigger_template(good_binding, EXACT_BODY), compiled)
        for bad_binding in (
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="battlefield", variant="your upkeep"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="graveyard", variant="your upkeep"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield", variant="each upkeep"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield", variant="your end step"),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(exile_donate_source_trigger_template(bad_binding, EXACT_BODY))

    def test_negative_nearby_wordings_and_non_permanent_sources_fail_closed(self) -> None:
        self.assertIsNone(exile_donate_source_template(EXACT_UPKEEP_LINE, source_is_permanent=False))
        self.assertIsNone(exile_donate_source_template(EXACT_UPKEEP_LINE, source_is_permanent=None))
        self.assertIsNone(exile_donate_source_body_template(EXACT_BODY, source_is_permanent=False))
        self.assertIsNone(exile_donate_source_body_template(EXACT_BODY, source_is_permanent=None))
        self.assertIsNone(exile_donate_source_template(None, source_is_permanent=True))  # type: ignore[arg-type]

        bad_lines = (
            "",
            # Missing 'you may' (mandatory)
            "At the beginning of your upkeep, exile target artifact or enchantment. If you do, its controller gains control of this enchantment.",
            # 'then' instead of 'If you do'
            "At the beginning of your upkeep, you may exile target artifact or enchantment, then its controller gains control of this enchantment.",
            # Owner instead of controller
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, its owner gains control of this enchantment.",
            # Different recipient
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, an opponent gains control of this enchantment.",
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, target opponent gains control of this enchantment.",
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, you gain control of this enchantment.",
            # Up-to or multi target
            "At the beginning of your upkeep, you may exile up to one target artifact or enchantment. If you do, its controller gains control of this enchantment.",
            "At the beginning of your upkeep, you may exile two target artifacts or enchantments. If you do, their controllers gain control of this enchantment.",
            # Different removal action
            "At the beginning of your upkeep, you may destroy target artifact or enchantment. If you do, its controller gains control of this enchantment.",
            # Non-battlefield zone
            "At the beginning of your upkeep, you may exile target creature card from a graveyard. If you do, its controller gains control of this enchantment.",
            # Wrong source subject
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, its controller gains control of target creature.",
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, its controller gains control of it.",
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, its controller gains control of this spell.",
            # Duration clause
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, its controller gains control of this enchantment until end of turn.",
            # Trailing extra clause
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, its controller gains control of this enchantment and you draw a card.",
            # Wrong trigger timing
            "At the beginning of each upkeep, you may exile target artifact or enchantment. If you do, its controller gains control of this enchantment.",
            "At the beginning of your end step, you may exile target artifact or enchantment. If you do, its controller gains control of this enchantment.",
            "When this enchantment enters, you may exile target artifact or enchantment. If you do, its controller gains control of this enchantment.",
            # Mismatched possessive noun
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, that land's controller gains control of this enchantment.",
            "At the beginning of your upkeep, you may exile target artifact or enchantment. If you do, that artifact's controller gains control of this enchantment.",
        )
        for bad in bad_lines:
            with self.subTest(bad=bad):
                self.assertIsNone(exile_donate_source_template(bad, source_is_permanent=True))

    def test_db_record_matches_exile_donate_source_template(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        compiled = exile_donate_source_template(lines[1], source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(compiled[2], ARTIFACT_OR_ENCHANTMENT_SCHEMA)
        self.assertEqual(
            owner.exile_donate_source_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_program_spec_and_capability_registry_invariants(self) -> None:
        # Every reused capability ID must be trusted across all three profiles
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                closure = self.registry.closure(owner.DEPENDENCIES, profile=profile)
                self.assertTrue(closure.trusted)
                self.assertFalse(closure.blockers)

        effect = owner.exile_donate_source_effect(source_permanent_type="enchantment")
        base_program = {
            "event": "step.begin",
            "active_zone": "battlefield",
            "ability_id": "test:upkeep-exile-donate",
            "event_condition": {"field": "step", "op": "eq", "value": "upkeep"},
            "cost_schema": None,
            "target_schema": ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.exile_donate_source_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"target_schema": None},
            {"target_schema": {**ARTIFACT_OR_ENCHANTMENT_SCHEMA, "count": 2}},
            {"target_schema": {**ARTIFACT_OR_ENCHANTMENT_SCHEMA, "up_to": True}},
            {"target_schema": {**ARTIFACT_OR_ENCHANTMENT_SCHEMA, "zones": ["graveyard"]}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.exile_donate_source_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.exile_donate_source_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        with self.assertRaises(ValueError):
            owner.exile_donate_source_effect(optional=False)
        with self.assertRaises(ValueError):
            owner.exile_donate_source_effect(source_permanent_type="instant")

        # Prepare / complete round-trip for decline and accept
        ctx = SimpleNamespace(
            actor="A",
            targets=("obj-t1",),
            target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            stack_ref="stack-1",
            stack_label="Upkeep exile donate",
            source=SimpleNamespace(object_id="oid-src", logical_object_id="oid-src@1"),
        )
        prep = owner.prepare_exile_donate_source(effect, ctx)
        self.assertIsNotNone(prep.request)
        cont = SimpleNamespace(effect=prep.continuation_effect)
        query = SimpleNamespace(active_seats=("A", "B"))
        declined = owner.complete_exile_donate_source(cont, {"accept": False}, query)
        self.assertEqual(declined.intents, ())
        accepted = owner.complete_exile_donate_source(cont, {"accept": True}, query)
        self.assertEqual(len(accepted.intents), 1)
        self.assertEqual(accepted.intents[0].operation, owner.OPERATION)
        self.assertEqual(accepted.intents[0].effect["target_ref"], "obj-t1")
        self.assertTrue(accepted.intents[0].effect["accept"])
        with self.assertRaises(SemanticChoiceError):
            owner.complete_exile_donate_source(cont, {"accept": "yes"}, query)
        with self.assertRaises(SemanticChoiceError):
            owner.complete_exile_donate_source(cont, {"accept": True}, SimpleNamespace(active_seats=("B",)))


class ExileDonateSourceEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Exile donate source",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _add_enchantment(self, engine, *, seat: str, ref: str):
        return self.add(engine, "Fervor", seat=seat, ref=ref)

    def test_decline_keeps_target_and_source_control_unchanged(self) -> None:
        game = self.session(80509001)
        source = self._add_enchantment(game.engine, seat="A", ref="src-decline")
        target = self._add_enchantment(game.engine, seat="B", ref="tgt-decline")
        self.checkpoint(game)
        effect = owner.exile_donate_source_effect(source_permanent_type="enchantment")
        before_hash = authoritative_state_hash(game.state)

        res = owner.resolve_exile_donate_source(
            game.engine,
            effect,
            actor="A",
            accept=False,
            target_ref=target.ref,
            target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            target_snapshot=_snapshot_for(target),
            source_card=source,
        )
        self.assertTrue(res.declined)
        self.assertFalse(res.fizzled)
        self.assertFalse(res.exiled)
        self.assertFalse(res.control_granted)
        self.assertFalse(res.control_changed)
        self.assertEqual(target.zone, "battlefield")
        self.assertEqual(source.controller, "A")
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

    def test_accept_exiles_target_and_donates_source_to_lki_controller_multiplayer(self) -> None:
        game = self.session(80509002)
        source = self._add_enchantment(game.engine, seat="A", ref="src-mp")
        # Owned by B, currently controlled by C via real Layer 2 control effect!
        target = self._add_enchantment(game.engine, seat="B", ref="tgt-owned-b-ctrl-c")
        gain_control_of_refs(
            game.engine,
            actor="C",
            object_refs=(target.ref,),
            controller="C",
            duration=ContinuousEffectDuration.ZONE_OBJECT,
            source=ResolutionEffectSource(stack_ref="setup:control-change"),
            reason="setup: C takes control of B's enchantment",
        )
        self.assertEqual(target.owner, "B")
        self.assertEqual(target.controller, "C")
        self.checkpoint(game)

        effect = owner.exile_donate_source_effect(source_permanent_type="enchantment")
        stack_item = _make_stack_item(
            ref="stack-donate-mp",
            controller="A",
            targets=(target.ref,),
            snapshots={target.ref: _snapshot_for(target)},
        )
        res = owner.resolve_exile_donate_source(
            game.engine,
            effect,
            actor="A",
            accept=True,
            target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            source_card=source,
            stack_item=stack_item,
        )
        self.assertTrue(res.exiled)
        self.assertFalse(res.declined)
        self.assertFalse(res.fizzled)
        self.assertEqual(res.destination, "exile")
        self.assertEqual(res.target_owner, "B")
        # Crucial multiplayer invariant: LKI controller (C), NOT owner (B), gains control!
        self.assertEqual(res.target_lki_controller, "C")
        self.assertTrue(res.control_granted)
        self.assertTrue(res.control_changed)
        self.assertEqual(res.previous_source_controller, "A")
        self.assertEqual(res.new_source_controller, "C")
        self.assertEqual(target.zone, "exile")
        self.assertIn(target.object_id, game.state.players["B"].zones["exile"])
        self.assertEqual(source.controller, "C")
        self.assertIn(source.object_id, game.state.players["C"].zones["battlefield"])
        self.assertNotIn(source.object_id, game.state.players["A"].zones["battlefield"])

        # Layer 2 continuous effect persisted with ZONE_OBJECT duration (permanent custody)
        l2_effects = [
            ce
            for ce in game.state.continuous_effects
            if ce.layer is Layer.CONTROL
            and ce.duration is ContinuousEffectDuration.ZONE_OBJECT
            and any(obj.logical_object_id == source.logical_object_id for obj in ce.locked_objects)
            and any(op.op == "set_controller" and op.value == "C" for op in ce.operations)
        ]
        self.assertTrue(l2_effects)

        # Verify record replay(load=True) hash matches cleanly on checkpointed game
        self.checkpoint(game)
        after_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), after_hash)

    def test_accept_targeting_own_permanent_exiles_and_keeps_controller(self) -> None:
        game = self.session(80509003)
        source = self._add_enchantment(game.engine, seat="A", ref="src-self-tgt")
        own_target = self._add_enchantment(game.engine, seat="A", ref="tgt-own-a")
        self.checkpoint(game)
        effect = owner.exile_donate_source_effect(source_permanent_type="enchantment")

        res = owner.resolve_exile_donate_source(
            game.engine,
            effect,
            actor="A",
            accept=True,
            target_ref=own_target.ref,
            target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            target_snapshot=_snapshot_for(own_target),
            source_card=source,
        )
        self.assertTrue(res.exiled)
        self.assertEqual(res.target_lki_controller, "A")
        self.assertTrue(res.control_granted)
        self.assertFalse(res.control_changed)
        self.assertEqual(own_target.zone, "exile")
        self.assertEqual(source.controller, "A")

    def test_target_leaves_blinks_or_wrong_type_fizzles_with_unchanged_control(self) -> None:
        game = self.session(80509004)
        source = self._add_enchantment(game.engine, seat="A", ref="src-fizzle")
        target_gone = self._add_enchantment(game.engine, seat="B", ref="tgt-gone")
        target_blink = self._add_enchantment(game.engine, seat="B", ref="tgt-blink")
        non_art_ench = self.add(game.engine, "Grizzly Bears", seat="B", ref="tgt-creature")
        effect = owner.exile_donate_source_effect(source_permanent_type="enchantment")

        # Subcase 1: target left battlefield before resolution
        gone_snap = _snapshot_for(target_gone)
        game.engine.move_card(target_gone.object_id, "graveyard", reason="removed before resolution")
        self.checkpoint(game)
        hash_before_1 = authoritative_state_hash(game.state)
        res_gone = owner.resolve_exile_donate_source(
            game.engine,
            effect,
            actor="A",
            accept=True,
            target_ref=target_gone.ref,
            target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            target_snapshot=gone_snap,
            source_card=source,
        )
        self.assertTrue(res_gone.fizzled)
        self.assertFalse(res_gone.exiled)
        self.assertFalse(res_gone.control_changed)
        self.assertEqual(source.controller, "A")
        self.assertEqual(target_gone.zone, "graveyard")
        self.assertEqual(authoritative_state_hash(game.state), hash_before_1)

        # Subcase 2: target blinked (new zone_change_counter / logical_object_id) before resolution
        blink_snap = _snapshot_for(target_blink)
        game.engine.move_card(target_blink.object_id, "exile", reason="blink out")
        game.engine.move_card(target_blink.object_id, "battlefield", reason="blink back")
        self.checkpoint(game)
        hash_before_2 = authoritative_state_hash(game.state)
        res_blink = owner.resolve_exile_donate_source(
            game.engine,
            effect,
            actor="A",
            accept=True,
            target_ref=target_blink.ref,
            target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            target_snapshot=blink_snap,
            source_card=source,
        )
        self.assertTrue(res_blink.fizzled)
        self.assertFalse(res_blink.exiled)
        self.assertFalse(res_blink.control_changed)
        self.assertEqual(target_blink.zone, "battlefield")
        self.assertEqual(source.controller, "A")
        self.assertEqual(authoritative_state_hash(game.state), hash_before_2)

        # Subcase 3: target no longer matches artifact/enchantment schema
        res_type = owner.resolve_exile_donate_source(
            game.engine,
            effect,
            actor="A",
            accept=True,
            target_ref=non_art_ench.ref,
            target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            target_snapshot=_snapshot_for(non_art_ench),
            source_card=source,
        )
        self.assertTrue(res_type.fizzled)
        self.assertFalse(res_type.exiled)
        self.assertFalse(res_type.control_changed)
        self.assertEqual(non_art_ench.zone, "battlefield")
        self.assertEqual(source.controller, "A")
        self.assertEqual(authoritative_state_hash(game.state), hash_before_2)

    def test_target_redirected_exiles_new_target_and_donates_to_new_controller(self) -> None:
        game = self.session(80509005)
        source = self._add_enchantment(game.engine, seat="A", ref="src-redir")
        orig_target = self._add_enchantment(game.engine, seat="B", ref="tgt-orig-b")
        new_target = self._add_enchantment(game.engine, seat="C", ref="tgt-redir-c")
        self.checkpoint(game)
        effect = owner.exile_donate_source_effect(source_permanent_type="enchantment")

        # Redirected stack item now points to C's permanent (not B's)
        stack_item = _make_stack_item(
            ref="stack-redir",
            controller="A",
            targets=(new_target.ref,),
            snapshots={
                orig_target.ref: _snapshot_for(orig_target),
                new_target.ref: _snapshot_for(new_target),
            },
        )
        res = owner.resolve_exile_donate_source(
            game.engine,
            effect,
            actor="A",
            accept=True,
            target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            source_card=source,
            stack_item=stack_item,
        )
        self.assertTrue(res.exiled)
        self.assertEqual(orig_target.zone, "battlefield")
        self.assertEqual(new_target.zone, "exile")
        self.assertEqual(res.target_lki_controller, "C")
        self.assertEqual(source.controller, "C")

    def test_source_already_left_or_blinked_still_exiles_target(self) -> None:
        game = self.session(80509006)
        source_gone = self._add_enchantment(game.engine, seat="A", ref="src-gone")
        target_1 = self._add_enchantment(game.engine, seat="B", ref="tgt-exile-only-1")
        src_oid_1 = source_gone.object_id
        src_lid_1 = source_gone.logical_object_id
        game.engine.move_card(source_gone.object_id, "graveyard", reason="destroyed before resolution")

        source_blink = self._add_enchantment(game.engine, seat="A", ref="src-blink")
        target_2 = self._add_enchantment(game.engine, seat="B", ref="tgt-exile-only-2")
        src_oid_2 = source_blink.object_id
        src_lid_2 = source_blink.logical_object_id
        game.engine.move_card(source_blink.object_id, "exile", reason="blink out")
        game.engine.move_card(source_blink.object_id, "battlefield", reason="blink back")
        self.checkpoint(game)
        effect = owner.exile_donate_source_effect(source_permanent_type="enchantment")

        res_1 = owner.resolve_exile_donate_source(
            game.engine,
            effect,
            actor="A",
            accept=True,
            target_ref=target_1.ref,
            target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            target_snapshot=_snapshot_for(target_1),
            source_object_id=src_oid_1,
            source_logical_object_id=src_lid_1,
        )
        self.assertTrue(res_1.exiled)
        self.assertEqual(target_1.zone, "exile")
        self.assertFalse(res_1.source_present)
        self.assertFalse(res_1.control_granted)
        self.assertFalse(res_1.control_changed)
        self.assertEqual(source_gone.zone, "graveyard")

        res_2 = owner.resolve_exile_donate_source(
            game.engine,
            effect,
            actor="A",
            accept=True,
            target_ref=target_2.ref,
            target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
            target_snapshot=_snapshot_for(target_2),
            source_object_id=src_oid_2,
            source_logical_object_id=src_lid_2,
        )
        self.assertTrue(res_2.exiled)
        self.assertEqual(target_2.zone, "exile")
        self.assertFalse(res_2.source_present)
        self.assertFalse(res_2.control_granted)
        self.assertFalse(res_2.control_changed)
        # New blinked incarnation remains controlled by A
        self.assertEqual(source_blink.controller, "A")

    def test_wrong_actor_invalid_inputs_rollback_privacy_and_replay(self) -> None:
        game = self.session(80509007)
        source = self._add_enchantment(game.engine, seat="A", ref="src-sec")
        target = self._add_enchantment(game.engine, seat="B", ref="tgt-sec")
        self.checkpoint(game)
        effect = owner.exile_donate_source_effect(source_permanent_type="enchantment")
        before_hash = authoritative_state_hash(game.state)
        stack_item = _make_stack_item(
            ref="stack-sec",
            controller="A",
            targets=(target.ref,),
            snapshots={target.ref: _snapshot_for(target)},
        )

        # Wrong actor fails closed with full state hash preserved
        with self.assertRaises(GameRuleError):
            owner.resolve_exile_donate_source(
                game.engine,
                effect,
                actor="B",
                accept=True,
                target_schema=ARTIFACT_OR_ENCHANTMENT_SCHEMA,
                source_card=source,
                stack_item=stack_item,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Non-boolean accept, bad effect payload, and invalid target schema fail closed
        for bad_call in (
            {"accept": "yes"},
            {"effect": {**effect, owner.FIELD: 99}},
            {"target_schema": {**ARTIFACT_OR_ENCHANTMENT_SCHEMA, "count": 2}},
            {"actor": "Z"},
        ):
            with self.subTest(bad_call=bad_call):
                kwargs = {
                    "actor": "A",
                    "accept": True,
                    "effect": effect,
                    "target_schema": ARTIFACT_OR_ENCHANTMENT_SCHEMA,
                    "source_card": source,
                    "stack_item": stack_item,
                }
                kwargs.update(bad_call)
                eff = kwargs.pop("effect")
                with self.assertRaises(GameRuleError):
                    owner.resolve_exile_donate_source(game.engine, eff, **kwargs)
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy: unrelated hand cards remain redacted from opponents and spectators
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        # Replay(load=True) matches authoritative state hash
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)


if __name__ == "__main__":
    unittest.main()
