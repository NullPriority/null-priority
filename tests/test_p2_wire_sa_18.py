from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap, build_wired_capability_registry
from wire_assertion_support import assert_p2_handlers_discovered
AGE_OF_ULTRON_CAPABILITY = 'saga.age_of_ultron.robot_villain_tokens_and_artifact_buff'
AGE_OF_ULTRON_CAPS: tuple[str, ...] = ('combat.damage.assignment.deathtouch', 'counter.producer.saga_lore', 'damage.result.deathtouch', 'saga.age_of_ultron.robot_villain_tokens_and_artifact_buff', 'state_based.saga_final_chapter', 'token.creation.fixed_definition', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
ANCESTRAL_COMMUNION_CAPABILITY = 'trigger.cast.while_control_commander_copy_spell'
ANCESTRAL_COMMUNION_CAPS: tuple[str, ...] = ('stack.copy.additional_spell_copy', 'stack.copy.cast_event_spell', 'trigger.cast.while_control_commander_copy_spell', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
BARON_STRUCKER_CAPABILITY = 'trigger.etb.other_villain_optional_connive_once_each_turn'
BARON_STRUCKER_CAPS: tuple[str, ...] = ('casting.cost.modifier.fixed_query', 'hand.connive.fixed_count', 'trigger.etb.other_villain_optional_connive_once_each_turn', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
LATHIEL_CAPABILITY = 'trigger.end_step.intervening_if_life_gained_distribute_counters'
LATHIEL_CAPS: tuple[str, ...] = ('damage.result.lifelink', 'life.gain.fixed_public_scope', 'trigger.end_step.intervening_if_life_gained_distribute_counters', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
PHYREXIAN_PROCESSOR_CAPABILITY = 'artifact.etb_pay_any_life_linked_token_factory'
PHYREXIAN_PROCESSOR_CAPS: tuple[str, ...] = ('artifact.etb_pay_any_life_linked_token_factory', 'life.change.effect', 'token.creation.fixed_definition')
SONG_OF_FREYALISE_CAPABILITY = 'saga.song_of_freyalise.mana_grant_and_chapter_iii_buff'
SONG_OF_FREYALISE_CAPS: tuple[str, ...] = ('combat.attack.vigilance', 'combat.damage.assignment.trample', 'counter.producer.saga_lore', 'permanent.indestructible.ordinary', 'saga.song_of_freyalise.mana_grant_and_chapter_iii_buff', 'state_based.saga_final_chapter', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.p2_sa_18 import (
    FAMILY_CARDS,
    create_phyrexian_processor_token,
    record_phyrexian_processor_life_paid,
    resolve_age_of_ultron_chapter_ii,
    resolve_age_of_ultron_chapter_iii,
    resolve_ancestral_communion_cast_trigger,
    resolve_baron_strucker_etb_trigger,
    resolve_lathiel_end_step,
    resolve_song_of_freyalise_chapter,
    saga_chapters_triggered,
)
from p2_wire_compiler_assertions import assert_wire_card_exact
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_18_capabilities.json")

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Lathiel, the Bounteous Dawn",
        LATHIEL_CAPABILITY,
        tuple(c for c in LATHIEL_CAPS if c != LATHIEL_CAPABILITY),
    ),
    (
        "Phyrexian Processor",
        PHYREXIAN_PROCESSOR_CAPABILITY,
        tuple(c for c in PHYREXIAN_PROCESSOR_CAPS if c != PHYREXIAN_PROCESSOR_CAPABILITY),
    ),
    (
        "Song of Freyalise",
        SONG_OF_FREYALISE_CAPABILITY,
        tuple(c for c in SONG_OF_FREYALISE_CAPS if c != SONG_OF_FREYALISE_CAPABILITY),
    ),
    (
        "Age of Ultron",
        AGE_OF_ULTRON_CAPABILITY,
        tuple(c for c in AGE_OF_ULTRON_CAPS if c != AGE_OF_ULTRON_CAPABILITY),
    ),
    (
        "Ancestral Communion",
        ANCESTRAL_COMMUNION_CAPABILITY,
        tuple(c for c in ANCESTRAL_COMMUNION_CAPS if c != ANCESTRAL_COMMUNION_CAPABILITY),
    ),
    (
        "Baron Strucker, HYDRA Overlord",
        BARON_STRUCKER_CAPABILITY,
        tuple(c for c in BARON_STRUCKER_CAPS if c != BARON_STRUCKER_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        official_rules=['603.2', '608.2b', '714.2'],
        implementation_components=['quorune.compiler.p2_wire_sa_18', 'quorune.rules.p2_sa_18'],
        summary_template='Dedicated sa-18 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-18 clause'],
        positive_tests=['test_p2_wire_sa_18_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_18_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_18_preserves_exact_nodes_untouched'],
        multiplayer_tests=['test_p2_wire_sa_18_ruling_age_of_ultron_and_ancestral_communion'],
        privacy_tests=['test_p2_wire_sa_18_ruling_baron_strucker_connive'],
        replay_tests=['test_p2_wire_sa_18_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_18.',
    )


class P2WireSA18CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_18_handlers_discovered(self) -> None:
        assert_p2_handlers_discovered(
            self, discover_p2_face_handlers, "p2_wire_sa_18", set(FAMILY_CARDS) - {"Lathiel, the Bounteous Dawn", "Phyrexian Processor", "Song of Freyalise", "Age of Ultron"}
        )
        registered = {name for handler in discover_p2_face_handlers() for name in handler.face_names}
        self.assertFalse(registered.intersection({"Lathiel, the Bounteous Dawn", "Phyrexian Processor", "Song of Freyalise", "Age of Ultron"}))

    def test_p2_wire_sa_18_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                assert_wire_card_exact(
                    self, record, lambda: compile_oracle_card, lambda: generated_programs,
                )

    def test_p2_wire_sa_18_preserves_exact_nodes_untouched(self) -> None:
        lathiel_ir = compile_oracle_card(
            self.db.lookup("Lathiel, the Bounteous Dawn"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        lathiel_nodes = {n.node_id: n for n in lathiel_ir.faces[0].nodes}
        self.assertEqual(lathiel_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(lathiel_nodes["front:n1"].lowerable)
        distribution = lathiel_nodes["front:n2"]
        self.assertTrue(distribution.exact and distribution.lowerable)
        self.assertEqual(("triggered_ability", "battlefield", "step.begin", "fixed-counter-step-trigger-v1"),
                         (distribution.kind, distribution.active_zone, distribution.event, distribution.template_id))
        self.assertIn(LATHIEL_CAPABILITY, distribution.capability_dependencies)
        self.assertIsNotNone(distribution.target_schema)

        processor = self.db.lookup("Phyrexian Processor")
        options = dict(capability_registry=self.reg_with_caps, capability_profile="commander_review")
        entry, activation = compile_oracle_card(processor, **options).faces[0].nodes
        self.assertEqual(("entry-linked-life-payment-v1", "static_ability", "all", "zone.change"),
                         (entry.template_id, entry.kind, entry.active_zone, entry.event))
        self.assertEqual(("activated-linked-life-token-v1", "activated_ability", "battlefield", "activate"),
                         (activation.template_id, activation.kind, activation.active_zone, activation.event))
        for node in (entry, activation):
            self.assertTrue(node.exact and node.lowerable)
            self.assertTrue(set(PHYREXIAN_PROCESSOR_CAPS).issubset(node.capability_dependencies))
        self.assertEqual(({"handler_id": "replacement.zone.entry-linked-life.v1", "schema_version": 1,
                           "event": "zone.change"},), entry.handlers)
        self.assertEqual(({"op": "create_token", "controller": "$controller", "quantity": 1,
                           "linked_entry_life": 1},), activation.effects)
        self.assertCountEqual(["zone.change", "activate"],
                              [program.event for program in generated_programs(self.db, processor, **options)])

        ultron_ir = compile_oracle_card(
            self.db.lookup("Age of Ultron"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        ultron_nodes = {n.node_id: n for n in ultron_ir.faces[0].nodes}
        self.assertEqual(ultron_nodes["front:n1"].template_id, "ordinary-saga-chapter-1-v1")
        self.assertTrue(ultron_nodes["front:n1"].lowerable)
        self.assertEqual(ultron_nodes["front:n2"].template_id, "saga-opponent-count-artifact-creature-token-v1")
        self.assertEqual(ultron_nodes["front:n3"].template_id, "ordinary-saga-chapter-3-v1")
        for index in (2, 3):
            node = ultron_nodes[f"front:n{index}"]
            self.assertTrue(node.exact and node.lowerable)
            self.assertIn(AGE_OF_ULTRON_CAPABILITY, node.capability_dependencies)

        communion_ir = compile_oracle_card(
            self.db.lookup("Ancestral Communion"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        communion_nodes = {n.node_id: n for n in communion_ir.faces[0].nodes}
        self.assertEqual(
            communion_nodes["front:n2"].template_id,
            "return-target-permanent-card-from-own-graveyard-v1",
        )
        self.assertTrue(communion_nodes["front:n2"].lowerable)
        self.assertEqual(
            communion_nodes["front:n1"].template_id,
            "p2-sa-18-ancestral-communion-copy-v1",
        )
        self.assertFalse(communion_nodes["front:n1"].lowerable)

        strucker_ir = compile_oracle_card(
            self.db.lookup("Baron Strucker, HYDRA Overlord"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        strucker_nodes = {n.node_id: n for n in strucker_ir.faces[0].nodes}
        self.assertEqual(
            strucker_nodes["front:n1"].template_id,
            "public-fixed-spell-cost-modifier-v1",
        )
        self.assertTrue(strucker_nodes["front:n1"].lowerable)
        self.assertEqual(
            strucker_nodes["front:n2"].template_id,
            "p2-sa-18-baron-strucker-connive-v1",
        )
        self.assertFalse(strucker_nodes["front:n2"].lowerable)

    def test_p2_wire_sa_18_fail_closed_without_caps_or_none(self) -> None:
        from quorune.rules.saga_chapter_grants import COHORT_CAPABILITY

        for card_name, archived, _deps in _WIRED_CAP_SPECS:
            cap_id = COHORT_CAPABILITY if card_name == "Song of Freyalise" else archived
            record = self.db.lookup(card_name)
            with self.subTest(card=card_name, mode="missing_cap"):
                reg_missing = registry_without_cap(_DEFAULT_REGISTRY_PATH, cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers = {
                    b for res in ir_missing.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers)

            with self.subTest(card=card_name, mode="none_registry"):
                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers = {
                    b for res in ir_none.material_residuals for b in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers)

    def test_p2_wire_sa_18_fragment_schema_consistent(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("Outside-git capability fragment not present")
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["status"], "ready-to-wire")
        self.assertEqual(len(fragment["cards"]), 6)
        self.assertEqual(len(fragment["capabilities"]), 6)
        for cap in fragment["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])


class P2WireSA18RulesTests(unittest.TestCase):
    def test_p2_wire_sa_18_ruling_lathiel_end_step(self) -> None:
        # No life gained -> does not trigger at all.
        no_gain = resolve_lathiel_end_step(
            source_id="lathiel",
            life_gained_this_turn_at_trigger=0,
            distribution={},
            legal_creature_ids_at_resolution=("c1",),
        )
        self.assertFalse(no_gain.triggered)
        self.assertFalse(no_gain.resolved)

        # Zero targets chosen is legal.
        zero_targets = resolve_lathiel_end_step(
            source_id="lathiel",
            life_gained_this_turn_at_trigger=5,
            distribution={},
            legal_creature_ids_at_resolution=("c1",),
        )
        self.assertTrue(zero_targets.triggered)
        self.assertTrue(zero_targets.resolved)
        self.assertEqual(zero_targets.placed_counters, ())

        # Partial illegality keeps original distribution; illegal share is lost.
        partial = resolve_lathiel_end_step(
            source_id="lathiel",
            life_gained_this_turn_at_trigger=5,
            distribution={"c1": 3, "c2": 2},
            legal_creature_ids_at_resolution=("c1",),
        )
        self.assertTrue(partial.resolved)
        self.assertEqual(partial.placed_counters, (("c1", 3),))
        self.assertEqual(partial.lost_counters, 2)

        # All illegal targets -> fails to resolve.
        all_illegal = resolve_lathiel_end_step(
            source_id="lathiel",
            life_gained_this_turn_at_trigger=4,
            distribution={"c1": 4},
            legal_creature_ids_at_resolution=(),
        )
        self.assertTrue(all_illegal.triggered)
        self.assertFalse(all_illegal.resolved)
        self.assertEqual(all_illegal.lost_counters, 4)

        # Cannot target itself or assign 0 counters.
        with self.assertRaises(ValueError):
            resolve_lathiel_end_step(
                source_id="lathiel",
                life_gained_this_turn_at_trigger=2,
                distribution={"lathiel": 2},
                legal_creature_ids_at_resolution=("lathiel",),
            )
        with self.assertRaises(ValueError):
            resolve_lathiel_end_step(
                source_id="lathiel",
                life_gained_this_turn_at_trigger=2,
                distribution={"c1": 0},
                legal_creature_ids_at_resolution=("c1",),
            )

    def test_p2_wire_sa_18_ruling_phyrexian_processor(self) -> None:
        # Scryfall ruling: paying 0 life is legal.
        new_life, paid = record_phyrexian_processor_life_paid(
            current_life=40,
            life_to_pay=0,
        )
        self.assertEqual((new_life, paid), (40, 0))
        zero_token = create_phyrexian_processor_token(controller="p1", recorded_life_paid=paid)
        self.assertEqual((zero_token.power, zero_token.toughness), (0, 0))
        self.assertEqual(zero_token.colors, ("black",))
        self.assertEqual(zero_token.subtypes, ("phyrexian", "minion"))

        # Normal payment links X to token P/T.
        new_life2, paid2 = record_phyrexian_processor_life_paid(
            current_life=40,
            life_to_pay=12,
        )
        self.assertEqual((new_life2, paid2), (28, 12))
        big_token = create_phyrexian_processor_token(controller="p1", recorded_life_paid=paid2)
        self.assertEqual((big_token.power, big_token.toughness), (12, 12))

        with self.assertRaises(ValueError):
            record_phyrexian_processor_life_paid(current_life=10, life_to_pay=11)

    def test_p2_wire_sa_18_ruling_song_of_freyalise(self) -> None:
        # Chapter triggering rules (CR 714.2b).
        self.assertEqual(
            saga_chapters_triggered(previous_lore=0, new_lore=1, chapter_numbers=(1, 2, 3)),
            (1,),
        )
        self.assertEqual(
            saga_chapters_triggered(previous_lore=2, new_lore=3, chapter_numbers=(1, 2, 3)),
            (3,),
        )
        self.assertEqual(
            saga_chapters_triggered(previous_lore=2, new_lore=1, chapter_numbers=(1, 2, 3)),
            (),
        )
        self.assertEqual(
            saga_chapters_triggered(previous_lore=1, new_lore=3, chapter_numbers=(1, 2, 3)),
            (2, 3),
        )

        ch1 = resolve_song_of_freyalise_chapter(
            chapter=1,
            controlled_creatures_at_resolution=("a", "b"),
            lore_counters_after_resolution=1,
        )
        self.assertEqual(ch1.granted_mana_ability, "{T}: Add one mana of any color.")
        self.assertEqual(ch1.mana_duration, "until_your_next_turn")
        self.assertFalse(ch1.should_sacrifice_after_stack_clears)

        ch3 = resolve_song_of_freyalise_chapter(
            chapter=3,
            controlled_creatures_at_resolution=("a", "b", "c"),
            lore_counters_after_resolution=3,
        )
        self.assertEqual(ch3.plus_one_counters, 1)
        self.assertEqual(ch3.granted_keywords, ("vigilance", "trample", "indestructible"))
        self.assertTrue(ch3.should_sacrifice_after_stack_clears)

    def test_p2_wire_sa_18_ruling_age_of_ultron_and_ancestral_communion(self) -> None:
        tokens = resolve_age_of_ultron_chapter_ii(controller="p1", opponent_count=3)
        self.assertEqual(len(tokens), 3)
        self.assertEqual(tokens[0].power, 2)
        self.assertEqual(tokens[0].toughness, 2)
        self.assertEqual(tokens[0].colors, ())
        self.assertEqual(tokens[0].types, ("artifact", "creature"))
        self.assertEqual(tokens[0].subtypes, ("robot", "villain"))

        ch3 = resolve_age_of_ultron_chapter_iii(
            controlled_permanents=(
                {"object_id": "bot1", "type_line": "Artifact Creature — Robot Villain"},
                {"object_id": "elf1", "type_line": "Creature — Elf"},
                {"object_id": "sol1", "type_line": "Artifact"},
            )
        )
        self.assertEqual(ch3.affected_artifact_creature_ids, ("bot1",))
        self.assertEqual(ch3.granted_keywords, ("deathtouch",))
        self.assertEqual(ch3.plus_one_counters, 1)

        # Ancestral Communion intervening-if checks.
        no_cmd = resolve_ancestral_communion_cast_trigger(
            controls_commander_at_cast=False,
            controls_commander_at_resolution=True,
            original_target_id="gy1",
        )
        self.assertFalse(no_cmd.triggered)
        self.assertFalse(no_cmd.copied)

        lost_cmd = resolve_ancestral_communion_cast_trigger(
            controls_commander_at_cast=True,
            controls_commander_at_resolution=False,
            original_target_id="gy1",
        )
        self.assertTrue(lost_cmd.triggered)
        self.assertFalse(lost_cmd.copied)

        copied_retarget = resolve_ancestral_communion_cast_trigger(
            controls_commander_at_cast=True,
            controls_commander_at_resolution=True,
            original_target_id="gy1",
            chosen_new_target_id="gy2",
            legal_graveyard_permanent_ids=("gy1", "gy2"),
        )
        self.assertTrue(copied_retarget.copied)
        self.assertEqual(copied_retarget.copy_target_id, "gy2")

    def test_p2_wire_sa_18_ruling_baron_strucker_connive(self) -> None:
        # Self entering does not trigger ("another Villain").
        self_etb = resolve_baron_strucker_etb_trigger(
            source_id="baron",
            entering_permanent={"object_id": "baron", "controller": "p1", "type_line": "Legendary Creature — Human Villain"},
            controller="p1",
            already_connived_this_turn=False,
            choose_to_connive=True,
        )
        self.assertFalse(self_etb.triggered)

        # Declining does not consume once-each-turn limit.
        declined = resolve_baron_strucker_etb_trigger(
            source_id="baron",
            entering_permanent={"object_id": "v1", "controller": "p1", "type_line": "Creature — Villain"},
            controller="p1",
            already_connived_this_turn=False,
            choose_to_connive=False,
        )
        self.assertTrue(declined.triggered)
        self.assertFalse(declined.connived)
        self.assertFalse(declined.once_per_turn_used)

        # Accepting and discarding nonland adds a +1/+1 counter and consumes the limit.
        accepted = resolve_baron_strucker_etb_trigger(
            source_id="baron",
            entering_permanent={"object_id": "v2", "controller": "p1", "type_line": "Creature — Villain"},
            controller="p1",
            already_connived_this_turn=False,
            choose_to_connive=True,
            discarded_card={"type_line": "Instant"},
        )
        self.assertTrue(accepted.connived)
        self.assertTrue(accepted.added_plus_one_counter)
        self.assertTrue(accepted.once_per_turn_used)

        # Subsequent qualifying ETB in the same turn is blocked.
        second = resolve_baron_strucker_etb_trigger(
            source_id="baron",
            entering_permanent={"object_id": "v3", "controller": "p1", "type_line": "Creature — Villain"},
            controller="p1",
            already_connived_this_turn=True,
            choose_to_connive=True,
            discarded_card={"type_line": "Creature"},
        )
        self.assertFalse(second.triggered)
        self.assertFalse(second.connived)
