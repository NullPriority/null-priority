"""Focused tests for neutral optional up-to-N subtype sacrifice reflexive triggers."""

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
from quorune.compiler.subtype_sacrifice_reflexive_templates import (
    subtype_sacrifice_reflexive_body_template,
    subtype_sacrifice_reflexive_template,
    subtype_sacrifice_reflexive_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import subtype_sacrifice_reflexive as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError

TARGET_ORACLE_ID = "8f0738ce-1f07-422c-9895-8ac3c65f9054"
EXACT_ENTRY_LINE = (
    "When this creature enters, you may sacrifice up to three Zombies. "
    "When you sacrifice one or more Zombies this way, each opponent sacrifices "
    "that many creatures of their choice."
)
EXACT_BODY = (
    "you may sacrifice up to three Zombies. "
    "When you sacrifice one or more Zombies this way, each opponent sacrifices "
    "that many creatures of their choice."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _pending_reflexive_items(state) -> list:
    items = []
    for batch in state.pending_trigger_batches:
        for item in batch.items:
            if item["context"].get("event") == "trigger.reflexive":
                items.append(item)
    return items


class SubtypeSacrificeReflexiveUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_generalization_and_negative_wordings_subtype_sacrifice_reflexive(self) -> None:
        compiled = subtype_sacrifice_reflexive_template(EXACT_ENTRY_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertIn("fixed-action-reflexive-trigger", mechanics)
        self.assertIn("fixed-affected-player-sacrifice", mechanics)
        self.assertEqual(
            effects,
            (
                owner.subtype_sacrifice_reflexive_effect(
                    controller="$controller",
                    subtype="zombie",
                    max_count=3,
                    exclude_source=False,
                    opponent_types=("creature",),
                ),
            ),
        )
        self.assertEqual(
            owner.subtype_sacrifice_reflexive_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Generalized counts, irregular plurals, and optional "other"
        generalizations = (
            ("one", "Elf", "Elves", False, 1, "elf"),
            ("two", "Goblin", "Goblins", False, 2, "goblin"),
            ("4", "Wolf", "Wolves", False, 4, "wolf"),
            ("three", "Dwarf", "Dwarves", True, 3, "dwarf"),
            ("two", "Merfolk", "Merfolk", False, 2, "merfolk"),
            ("two", "Ally", "Allies", False, 2, "ally"),
        )
        for count_word, _sing, plural, exclude, expected_count, expected_subtype in generalizations:
            with self.subTest(count_word=count_word, plural=plural, exclude=exclude):
                other_kw = "other " if exclude else ""
                body = (
                    f"you may sacrifice up to {count_word} {other_kw}{plural}. "
                    f"When you sacrifice one or more {plural} this way, "
                    "each opponent sacrifices that many creatures of their choice"
                )
                res = subtype_sacrifice_reflexive_body_template(body, source_is_permanent=True)
                self.assertIsNotNone(res)
                self.assertEqual(
                    res[1],
                    (
                        owner.subtype_sacrifice_reflexive_effect(
                            controller="$controller",
                            subtype=expected_subtype,
                            max_count=expected_count,
                            exclude_source=exclude,
                            opponent_types=("creature",),
                        ),
                    ),
                )

        # Trigger binding wrapper enforces unconditional permanent.enter.self on battlefield
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="battlefield",
            event_condition=None,
        )
        self.assertEqual(subtype_sacrifice_reflexive_trigger_template(good_binding, EXACT_BODY), compiled)
        for bad_binding in (
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="battlefield", event_condition=None),
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter.self"), active_zone="graveyard", event_condition=None),
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter.self"), active_zone="battlefield", event_condition={"field": "x", "op": "eq", "value": 1}),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield", event_condition=None),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(subtype_sacrifice_reflexive_trigger_template(bad_binding, EXACT_BODY))

        # Non-permanent / unknown source_is_permanent fails closed
        self.assertIsNone(subtype_sacrifice_reflexive_template(EXACT_ENTRY_LINE, source_is_permanent=False))
        self.assertIsNone(subtype_sacrifice_reflexive_template(EXACT_ENTRY_LINE, source_is_permanent=None))
        self.assertIsNone(subtype_sacrifice_reflexive_body_template(EXACT_BODY, source_is_permanent=False))

        # Nearby unsupported wordings fail closed
        bad_clauses = (
            "",
            "you sacrifice up to three Zombies. When you sacrifice one or more Zombies this way, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice three Zombies. When you sacrifice one or more Zombies this way, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice up to zero Zombies. When you sacrifice one or more Zombies this way, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice up to X Zombies. When you sacrifice one or more Zombies this way, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice any number of Zombies. When you sacrifice one or more Zombies this way, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice up to three creatures. When you sacrifice one or more creatures this way, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice up to three permanents. When you sacrifice one or more permanents this way, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice up to three artifacts. When you sacrifice one or more artifacts this way, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice up to three Zombies. When you sacrifice one or more Goblins this way, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice up to three Zombies. If you do, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice up to three Zombies. When you sacrifice one or more Zombies, each opponent sacrifices that many creatures of their choice.",
            "you may sacrifice up to three Zombies. When you sacrifice one or more Zombies this way, each player sacrifices that many creatures of their choice.",
            "you may sacrifice up to three Zombies. When you sacrifice one or more Zombies this way, target opponent sacrifices that many creatures of their choice.",
            "you may sacrifice up to three Zombies. When you sacrifice one or more Zombies this way, each opponent sacrifices that many artifacts of their choice.",
            "you may sacrifice up to three Zombies. When you sacrifice one or more Zombies this way, each opponent sacrifices a creature of their choice.",
            "you may sacrifice up to three Zombies. When you sacrifice one or more Zombies this way, each opponent sacrifices that many creatures of their choice, then you draw a card.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(subtype_sacrifice_reflexive_body_template(bad, source_is_permanent=True))

    def test_oracle_db_text_matches_template_subtype_sacrifice_reflexive(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        self.assertEqual(record.type_line, "Creature \u2014 Zombie Horror")
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertEqual(lines, [EXACT_ENTRY_LINE])
        compiled = subtype_sacrifice_reflexive_template(lines[0], source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.subtype_sacrifice_reflexive_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_program_and_spec_invariants_and_mutations(self) -> None:
        effect = owner.subtype_sacrifice_reflexive_effect()
        base_program = {
            "event": "permanent.enter.self",
            "active_zone": "battlefield",
            "ability_id": "test:self-entry-subtype-sac-reflexive",
            "event_condition": None,
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.subtype_sacrifice_reflexive_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"event_condition": {"field": "x", "op": "eq", "value": 1}},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.subtype_sacrifice_reflexive_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.subtype_sacrifice_reflexive_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        # Spec validation rejects malformed subtypes, counts, booleans, and opponent types
        for bad_kwargs in (
            {"subtype": "not_a_subtype"},
            {"subtype": "creature"},
            {"max_count": 0},
            {"max_count": -2},
            {"max_count": True},
            {"exclude_source": "yes"},
            {"opponent_types": ("artifact",)},
            {"opponent_types": ()},
            {"controller": ""},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    owner.subtype_sacrifice_reflexive_effect(**bad_kwargs)


class SubtypeSacrificeReflexiveEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Subtype sacrifice reflexive",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_sacrifice_one_queues_reflexive_and_multiplayer_opponents_sacrifice_simultaneously(self) -> None:
        game = self.session(80501001)
        source = self.add(game.engine, "Walking Corpse", seat="A", ref="src-one")
        z1 = self.add(game.engine, "Walking Corpse", seat="A", ref="a-z1")
        z2 = self.add(game.engine, "Diregraf Ghoul", seat="A", ref="a-z2")
        b1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-c1")
        b2 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-c2")
        c1 = self.add(game.engine, "Grizzly Bears", seat="C", ref="c-c1")
        d1 = self.add(game.engine, "Grizzly Bears", seat="D", ref="d-c1")
        d2 = self.add(game.engine, "Grizzly Bears", seat="D", ref="d-c2")
        self.checkpoint(game)

        effect = owner.subtype_sacrifice_reflexive_effect(subtype="zombie", max_count=3)
        res = owner.resolve_subtype_sacrifice_reflexive(
            game.engine,
            effect,
            actor="A",
            selected_refs=[z1.ref],
            source_card=source,
        )
        self.assertEqual(res.sacrificed_refs, (z1.ref,))
        self.assertEqual(res.sacrificed_count, 1)
        self.assertFalse(res.declined)
        self.assertFalse(res.no_eligible)
        self.assertTrue(res.reflexive_triggered)
        self.assertIsNotNone(res.reflexive_stack_ref)
        self.assertEqual(z1.zone, "graveyard")
        self.assertEqual(z2.zone, "battlefield")
        self.assertEqual(source.zone, "battlefield")

        pending = _pending_reflexive_items(game.state)
        self.assertEqual(len(pending), 1)
        refl = pending[0]
        self.assertEqual(refl.ref, res.reflexive_stack_ref)
        self.assertEqual(refl.controller, "A")
        self.assertEqual(refl["context"]["sacrificed_count"], 1)
        self.assertEqual(refl["context"]["sacrificed_subtype"], "zombie")
        self.assertEqual(
            dict(refl["context"]["dynamic_effects"][0]),
            owner.build_reflexive_opponent_sacrifice_effect(actor="A", count=1),
        )

        # Resolve the reflexive trigger's simultaneous APNAP opponent sacrifices
        opp_res = owner.resolve_opponent_creature_sacrifices(
            game.engine,
            actor="A",
            count=res.sacrificed_count,
            choices_by_seat={"B": [b1.ref], "C": [c1.ref], "D": [d2.ref]},
        )
        self.assertEqual(opp_res.player_order, ("B", "C", "D"))
        self.assertEqual(opp_res.total_sacrificed, 3)
        self.assertEqual(dict(opp_res.sacrificed_by_seat), {"B": (b1.ref,), "C": (c1.ref,), "D": (d2.ref,)})
        self.assertEqual(b1.zone, "graveyard")
        self.assertEqual(b2.zone, "battlefield")
        self.assertEqual(c1.zone, "graveyard")
        self.assertEqual(d1.zone, "battlefield")
        self.assertEqual(d2.zone, "graveyard")

    def test_sacrifice_three_including_self_and_opponent_with_fewer_creatures(self) -> None:
        game = self.session(80501002)
        source = self.add(game.engine, "Walking Corpse", seat="A", ref="src-self-sac")
        z1 = self.add(game.engine, "Walking Corpse", seat="A", ref="a-z1")
        z2 = self.add(game.engine, "Diregraf Ghoul", seat="A", ref="a-z2")
        src_oid = source.object_id
        src_lid = source.logical_object_id
        # Opponent B has 1 creature (< 3), C has 0 creatures (< 3), D has 4 creatures (>= 3)
        b1 = self.add(game.engine, "Grizzly Bears", seat="B", ref="b-only")
        d_creatures = [self.add(game.engine, "Grizzly Bears", seat="D", ref=f"d-c{i}") for i in range(4)]
        d_land = self.add(game.engine, "Plains", seat="D", ref="d-land")
        self.checkpoint(game)

        # exclude_source=True must reject self
        excl_effect = owner.subtype_sacrifice_reflexive_effect(subtype="zombie", max_count=3, exclude_source=True)
        before_excl = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            owner.resolve_subtype_sacrifice_reflexive(
                game.engine,
                excl_effect,
                actor="A",
                selected_refs=[source.ref, z1.ref, z2.ref],
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_excl)

        # exclude_source=False allows self to count toward the 3 sacrificed Zombies
        effect = owner.subtype_sacrifice_reflexive_effect(subtype="zombie", max_count=3, exclude_source=False)
        res = owner.resolve_subtype_sacrifice_reflexive(
            game.engine,
            effect,
            actor="A",
            selected_refs=[source.ref, z1.ref, z2.ref],
            source_card=source,
        )
        self.assertEqual(res.sacrificed_count, 3)
        self.assertEqual(set(res.sacrificed_refs), {source.ref, z1.ref, z2.ref})
        self.assertTrue(res.reflexive_triggered)
        for card in (source, z1, z2):
            self.assertEqual(card.zone, "graveyard")

        pending = _pending_reflexive_items(game.state)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0].source_object_id, src_oid)
        self.assertEqual(pending[0]["context"]["source_logical_object_id"], src_lid)
        self.assertEqual(pending[0]["context"]["sacrificed_count"], 3)

        # Opponent D under-selecting (2 instead of 3) or choosing a land fails closed with rollback hash preserved
        before_opp = authoritative_state_hash(game.state)
        for bad_choices in (
            {"B": [b1.ref], "C": [], "D": [d_creatures[0].ref, d_creatures[1].ref]},
            {"B": [b1.ref], "C": [], "D": [d_creatures[0].ref, d_creatures[1].ref, d_land.ref]},
            {"B": [], "C": [], "D": [d_creatures[0].ref, d_creatures[1].ref, d_creatures[2].ref]},
            {"B": [b1.ref], "C": [d_creatures[3].ref], "D": [d_creatures[0].ref, d_creatures[1].ref, d_creatures[2].ref]},
            {"A": [], "B": [b1.ref], "C": [], "D": [d_creatures[0].ref, d_creatures[1].ref, d_creatures[2].ref]},
        ):
            with self.subTest(bad_choices=bad_choices):
                with self.assertRaises(GameRuleError):
                    owner.resolve_opponent_creature_sacrifices(
                        game.engine,
                        actor="A",
                        count=3,
                        choices_by_seat=bad_choices,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_opp)

        # Valid resolution: B sacrifices its only creature (1), C sacrifices 0, D sacrifices 3 chosen creatures
        chosen_d = [d_creatures[0].ref, d_creatures[2].ref, d_creatures[3].ref]
        opp_res = owner.resolve_opponent_creature_sacrifices(
            game.engine,
            actor="A",
            count=3,
            choices_by_seat={"B": [b1.ref], "C": [], "D": chosen_d},
        )
        self.assertEqual(opp_res.total_sacrificed, 4)
        self.assertEqual(b1.zone, "graveyard")
        self.assertEqual(d_creatures[0].zone, "graveyard")
        self.assertEqual(d_creatures[1].zone, "battlefield")
        self.assertEqual(d_creatures[2].zone, "graveyard")
        self.assertEqual(d_creatures[3].zone, "graveyard")
        self.assertEqual(d_land.zone, "battlefield")

    def test_decline_zero_and_no_eligible_do_not_queue_reflexive_trigger(self) -> None:
        game = self.session(80501003)
        bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="a-bear-only")
        self.checkpoint(game)
        effect = owner.subtype_sacrifice_reflexive_effect(subtype="zombie", max_count=3)
        hash_no_eligible = authoritative_state_hash(game.state)

        # No eligible Zombies -> clean no-op, no reflexive trigger
        res_none = owner.resolve_subtype_sacrifice_reflexive(
            game.engine,
            effect,
            actor="A",
            selected_refs=(),
        )
        self.assertTrue(res_none.no_eligible)
        self.assertFalse(res_none.declined)
        self.assertEqual(res_none.sacrificed_count, 0)
        self.assertFalse(res_none.reflexive_triggered)
        self.assertIsNone(res_none.reflexive_stack_ref)
        self.assertEqual(_pending_reflexive_items(game.state), [])
        self.assertEqual(game.state.stack, [])
        self.assertEqual(authoritative_state_hash(game.state), hash_no_eligible)

        # Add a Zombie, then decline (select 0) -> NO sacrifice and NO reflexive trigger on stack
        zombie = self.add(game.engine, "Walking Corpse", seat="A", ref="a-z-decline")
        hash_with_zombie = authoritative_state_hash(game.state)
        res_decline = owner.resolve_subtype_sacrifice_reflexive(
            game.engine,
            effect,
            actor="A",
            selected_refs=[],
            source_card=bear,
        )
        self.assertTrue(res_decline.declined)
        self.assertFalse(res_decline.no_eligible)
        self.assertEqual(res_decline.sacrificed_count, 0)
        self.assertFalse(res_decline.reflexive_triggered)
        self.assertIsNone(res_decline.reflexive_stack_ref)
        self.assertEqual(zombie.zone, "battlefield")
        self.assertEqual(_pending_reflexive_items(game.state), [])
        self.assertEqual(game.state.stack, [])
        self.assertEqual(authoritative_state_hash(game.state), hash_with_zombie)

    def test_destination_replacement_exile_still_counts_as_sacrificed(self) -> None:
        game = self.session(80501004)
        try:
            self.add(game.engine, "Rest in Peace", seat="B", ref="rip-b")
        except KeyError:
            self.skipTest(f"Rest in Peace not present in {self.db_path.name}")
        z1 = self.add(game.engine, "Walking Corpse", seat="A", ref="a-z-exiled-1")
        z2 = self.add(game.engine, "Diregraf Ghoul", seat="A", ref="a-z-exiled-2")
        self.checkpoint(game)

        effect = owner.subtype_sacrifice_reflexive_effect(subtype="zombie", max_count=3)
        res = owner.resolve_subtype_sacrifice_reflexive(
            game.engine,
            effect,
            actor="A",
            selected_refs=[z1.ref, z2.ref],
            source_card=z1,
        )
        self.assertEqual(z1.zone, "exile")
        self.assertEqual(z2.zone, "exile")
        self.assertEqual(res.sacrificed_count, 2)
        self.assertTrue(res.reflexive_triggered)
        pending = _pending_reflexive_items(game.state)
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["context"]["sacrificed_count"], 2)

    def test_validation_rollback_privacy_replay_and_mutation(self) -> None:
        game = self.session(80501005)
        source = self.add(game.engine, "Walking Corpse", seat="A", ref="a-src-sec")
        z1 = self.add(game.engine, "Walking Corpse", seat="A", ref="a-z1-sec")
        z2 = self.add(game.engine, "Diregraf Ghoul", seat="A", ref="a-z2-sec")
        z3 = self.add(game.engine, "Walking Corpse", seat="A", ref="a-z3-sec")
        bear = self.add(game.engine, "Grizzly Bears", seat="A", ref="a-bear-sec")
        land = self.add(game.engine, "Plains", seat="A", ref="a-land-sec")
        opp_zombie = self.add(game.engine, "Walking Corpse", seat="B", ref="b-zombie-sec")
        self.checkpoint(game)
        effect = owner.subtype_sacrifice_reflexive_effect(subtype="zombie", max_count=3)
        before_hash = authoritative_state_hash(game.state)

        # Wrong actor rejected with unchanged hash
        with self.assertRaises(GameRuleError):
            owner.resolve_subtype_sacrifice_reflexive(
                game.engine,
                effect,
                actor="B",
                selected_refs=[z1.ref],
                source_card=source,
                stack_item=SimpleNamespace(controller="A", ref="S1", label="entry"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Invalid selections: non-matching subtype, non-creature, opponent's Zombie, duplicates, > max_count, bare string
        for bad_refs in (
            [bear.ref],
            [land.ref],
            [opp_zombie.ref],
            [z1.ref, z1.ref],
            [source.ref, z1.ref, z2.ref, z3.ref],
            ["no-such-ref"],
            z1.ref,
        ):
            with self.subTest(bad_refs=bad_refs):
                with self.assertRaises(GameRuleError):
                    owner.resolve_subtype_sacrifice_reflexive(
                        game.engine,
                        effect,
                        actor="A",
                        selected_refs=bad_refs,
                        source_card=source,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy: unrelated hand cards remain redacted from all opponents and spectators
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        # Replay(load=True) hash matches cleanly
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

        # Semantic choice prepare/complete roundtrip & excess rejection
        rows = (
            SimpleNamespace(ref=z1.ref, logical_object_id="lid-1", subtypes=("zombie",)),
            SimpleNamespace(ref=z2.ref, logical_object_id="lid-2", subtypes=("zombie",)),
            SimpleNamespace(ref=bear.ref, logical_object_id="lid-3", subtypes=("bear",)),
        )
        fake_query = SimpleNamespace(
            active_seats=("A", "B", "C", "D"),
            objects=lambda **_kwargs: rows,
        )
        fake_context = SimpleNamespace(
            actor="A",
            stack_ref="S-test",
            stack_label="entry",
            source=SimpleNamespace(zone_object_ref=source.ref, object_id=source.object_id, logical_object_id=source.logical_object_id),
            query=fake_query,
        )
        prep = owner.prepare_subtype_sacrifice_reflexive(effect, fake_context)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertEqual(prep.request.choice.legal_refs, (z1.ref, z2.ref))

        fake_cont = SimpleNamespace(effect=prep.continuation_effect)
        # Declining via empty selection emits no intents (no reflexive trigger)
        declined_completion = owner.complete_subtype_sacrifice_reflexive(fake_cont, {"objects": []}, fake_query)
        self.assertEqual(declined_completion.intents, ())
        # Selecting a non-Zombie fails closed
        with self.assertRaises(SemanticChoiceError):
            owner.complete_subtype_sacrifice_reflexive(fake_cont, {"objects": [bear.ref]}, fake_query)
        # Selecting a valid Zombie emits the atomic DomainEffectIntent
        accepted_completion = owner.complete_subtype_sacrifice_reflexive(fake_cont, {"objects": [z1.ref]}, fake_query)
        self.assertEqual(len(accepted_completion.intents), 1)
        self.assertEqual(accepted_completion.intents[0].operation, owner.OPERATION)
        self.assertEqual(accepted_completion.intents[0].effect["selected_refs"], (z1.ref,))

        # Mutation check: bypassing reflexive trigger enqueue must fail the positive invariant
        def _witness_reflexive() -> None:
            res = owner.resolve_subtype_sacrifice_reflexive(
                game.engine,
                effect,
                actor="A",
                selected_refs=[z1.ref],
                source_card=source,
            )
            self.assertTrue(res.reflexive_triggered)
            self.assertIsNotNone(res.reflexive_stack_ref)

        with patch.object(owner, "_enqueue_reflexive_opponent_sacrifice", return_value=None):
            with self.assertRaises(AssertionError):
                _witness_reflexive()


if __name__ == "__main__":
    unittest.main()
