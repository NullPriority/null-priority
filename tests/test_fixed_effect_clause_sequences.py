from __future__ import annotations

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
import copy
from dataclasses import replace
from functools import partial
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import reset_rules_fixture_session
from common import DB_PATH, assert_fixture_replays, keep_all, load_assets, make_session
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from native_database_fixture import native_database_setup, native_database_teardown
from quorune.card_programs.adapters import compile_card_program
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.closed_effect_programs import (
    CLOSED_EFFECT_PROGRAM_TEMPLATE_ID,
)
from quorune.compiler.fixed_effect_clause_sequences import (
    FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC,
    fixed_effect_clause_sequence_template,
)
from stack_item_support import stage_spell as _stage_spell
from quorune.oracle_ir import (
    ORACLE_COMPILER_VERSION,
    _reviewed_atomic_effect_template,
    compile_oracle_card,
    generated_programs,
)
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.fixed_effect_clause_shapes import (
    FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY,
    fixed_effect_clause_sequence_node_capabilities,
)
from scripts.build_test_database import build_fixture_database


def sequence_record(
    text: str,
    *,
    type_line: str = "Instant",
    name: str = "Fixed Clause Sequence",
) -> CardRecord:
    return minimal_card_record(
        oracle_id=f"fixture:{abs(hash((text, type_line, name)))}",
        name=name,
        mana_cost="{2}{B}",
        mana_value=3.0,
        type_line=type_line,
        oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        loyalty="5" if "Planeswalker" in type_line else None,
        colors=("B",),
        color_identity=("B",),
    )


class FixedEffectClauseSequenceCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(DB_PATH)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def compile(self, record: CardRecord):
        return compile_oracle_card(
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_joined_sacrifice_and_optional_graveyard_return_match_the_owned_ordered_sequence(self):
        text = ("At the beginning of your end step, if you gained life this turn, each opponent sacrifices a creature "
                "of their choice and you return up to one target creature card from your graveyard to your hand.")
        card = sequence_record(text, type_line="Creature — Human Warlock")
        exact = self.compile(card)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        node, = exact.faces[0].nodes
        comparison = self.compile(replace(card, oracle_text=text.replace(" and you return", ". Return")))
        other, = comparison.faces[0].nodes
        self.assertEqual((other.event_condition, other.effects, other.target_schema),
                         (node.event_condition, node.effects, node.target_schema))
        self.assertEqual((text, 0, len(text)), (node.text, node.span.start, node.span.end))
        for changed in (text.replace("each opponent", "each player"), text.replace("up to one", "up to two")):
            self.assertTrue(self.compile(replace(card, oracle_text=changed)).material_residuals)

    def test_two_closed_sentences_compile_across_spell_trigger_and_activation(
        self,
    ):
        fixtures = (
            (
                sequence_record(
                    "Destroy target creature. You gain 3 life."
                ),
                "spell_ability",
                ("destroy", "life"),
            ),
            (
                sequence_record(
                    "When this creature enters, create a 0/0 green and blue "
                    "Fractal creature token. Put a +1/+1 counter on each "
                    "Fractal you control.",
                    type_line="Creature — Human Wizard",
                ),
                "triggered_ability",
                ("create_token", "place_counters_on_set"),
            ),
            (
                sequence_record(
                    "{2}{B}, {T}: Destroy target creature. Draw a card.",
                    type_line="Artifact",
                ),
                "activated_ability",
                ("destroy", "draw"),
            ),
            (
                sequence_record(
                    "Draw a card. Target opponent loses 1 life."
                ),
                "spell_ability",
                ("draw", "lose_life"),
            ),
            (
                sequence_record(
                    "Fixed Clause Sequence deals 2 damage to each creature. "
                    "Scry 1."
                ),
                "spell_ability",
                ("damage_fixed_set", "scry"),
            ),
            (
                sequence_record(
                    "Return target card from your graveyard to your hand. "
                    "Draw a card."
                ),
                "spell_ability",
                ("return_graveyard_card_to_owner_hand", "draw"),
            ),
            (
                sequence_record("Tap target creature. Scry 1."),
                "spell_ability",
                ("tap", "scry"),
            ),
            (
                sequence_record(
                    "Return target creature to its owner's hand. Draw a card."
                ),
                "spell_ability",
                ("bounce", "draw"),
            ),
            (
                sequence_record(
                    "Return target tapped creature an opponent controls to "
                    "its owner's hand. Draw a card."
                ),
                "spell_ability",
                ("bounce", "draw"),
            ),
            (
                sequence_record(
                    "Return target Goblin card from your graveyard to your "
                    "hand. Draw a card."
                ),
                "spell_ability",
                ("return_graveyard_card_to_owner_hand", "draw"),
            ),
        )
        for record, kind, operations in fixtures:
            with self.subTest(kind=kind):
                ir = self.compile(record)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(kind, node.kind)
                self.assertEqual(
                    "fixed-effect-clause-sequence-v1",
                    node.template_id,
                )
                self.assertEqual(
                    operations,
                    tuple(effect["op"] for effect in node.effects),
                )
                self.assertIn(
                    FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY,
                    node.capability_dependencies,
                )
                self.assertEqual(
                    record.oracle_text,
                    record.oracle_text[node.span.start : node.span.end],
                )

    def test_actual_corpus_family_is_capability_closed(self):
        fixtures = (
            (self.db.lookup("Lich's Caress"), ("destroy", "life")),
            (self.db.lookup("Imperial Oath"), ("create_token", "scry")),
            (
                self.db.lookup("Garruk, Cursed Huntsman"),
                ("destroy", "draw"),
            ),
            (
                self.db.lookup("Biomathematician"),
                ("create_token", "place_counters_on_set"),
            ),
            (
                sequence_record(
                    "{1}{B}{R}: Creatures you control get +2/+0 until end "
                    "of turn. Each opponent loses 2 life.",
                    type_line="Creature — Test",
                    name="Sauron Sequence Fixture",
                ),
                (
                    "modify_all_matching_permanents_until_end_of_turn",
                    "lose_life_each_opponent",
                ),
            ),
            (
                sequence_record(
                    "Exile target card from a graveyard. Create a 1/1 white "
                    "and black Spirit creature token with flying."
                ),
                ("exile_public_graveyard_card", "create_token"),
            ),
            (
                sequence_record(
                    "Exile target card from a graveyard. You gain 3 life."
                ),
                ("exile_public_graveyard_card", "life"),
            ),
            (
                sequence_record(
                    "+2: You gain 2 life. Put two +1/+1 counters on up to "
                    "one target creature.",
                    type_line="Legendary Planeswalker — Ajani",
                ),
                ("life", "place_counters_on_targets"),
            ),
            (
                sequence_record(
                    "+1: Draw a card. Target player mills a card.",
                    type_line="Legendary Planeswalker — Jace",
                ),
                ("draw", "mill"),
            ),
            (
                sequence_record(
                    "Search your library for up to three basic land cards, "
                    "put them onto the battlefield tapped, then shuffle. "
                    "You gain 7 life."
                ),
                ("search", "life"),
            ),
            (
                sequence_record(
                    "{2}, {T}, Sacrifice Stone of Erech: Exile target "
                    "player's graveyard. Draw a card.",
                    type_line="Legendary Artifact",
                    name="Stone of Erech",
                ),
                ("move_public_zone_set", "draw"),
            ),
            (
                sequence_record(
                    "Each player sacrifices a creature of their choice. "
                    "Each opponent loses 1 life and you gain 1 life."
                ),
                ("choose_cards_apnap", "drain_each_opponent"),
            ),
            (
                sequence_record(
                    "Zombies you control get +2/+1 until end of turn. Other "
                    "creatures you control get +1/+1 until end of turn."
                ),
                (
                    "modify_all_matching_permanents_until_end_of_turn",
                    "modify_all_matching_permanents_until_end_of_turn",
                ),
            ),
            (
                sequence_record(
                    "Create two 2/2 blue Bird enchantment creature tokens "
                    "with flying. Scry 1."
                ),
                ("create_token", "scry"),
            ),
        )
        for record, operations in fixtures:
            with self.subTest(name=record.name):
                ir = self.compile(record)
                node = next(
                    node
                    for face in ir.faces
                    for node in face.nodes
                    if node.template_id
                    == "fixed-effect-clause-sequence-v1"
                )
                self.assertTrue(node.exact, ir.material_residuals)
                self.assertEqual(
                    operations,
                    tuple(effect["op"] for effect in node.effects),
                )
                programs = generated_programs(
                    self.db,
                    record,
                    trust_level="trusted",
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                program = next(
                    program
                    for program in programs
                    if program.provenance.get("template_id")
                    == "fixed-effect-clause-sequence-v1"
                )
                self.assertFalse(program.requires_arbiter)
                self.assertIn(
                    FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY,
                    program.capability_dependencies,
                )

    def test_sequence_parser_and_shape_fail_closed(self):
        compile_clause = partial(
            _reviewed_atomic_effect_template,
            card_name="Fixed Clause Sequence",
        )
        template = fixed_effect_clause_sequence_template(
            "Destroy target creature. You gain 3 life.",
            compile_clause=compile_clause,
        )
        self.assertIsNotNone(template)
        assert template is not None
        self.assertEqual(
            ("destroy-target-creature-v2", "gain-life-controller-v1"),
            template.component_template_ids,
        )
        dependencies = fixed_effect_clause_sequence_node_capabilities(
            effects=template.effects,
            target_schema=template.target_schema,
            mechanic_ids=template.mechanic_ids,
        )
        self.assertEqual(
            {
                "life.change.effect",
                "permanent.destroy.effect",
                FIXED_EFFECT_CLAUSE_SEQUENCE_CAPABILITY,
                "target.revalidate_resolution",
            },
            set(dependencies),
        )

        malformed = (
            (
                template.effects,
                template.target_schema,
                tuple(
                    mechanic
                    for mechanic in template.mechanic_ids
                    if mechanic != FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC
                ),
            ),
            (
                (*template.effects, template.effects[1]),
                template.target_schema,
                template.mechanic_ids,
            ),
            (
                (template.effects[0], {"op": "unreviewed"}),
                template.target_schema,
                template.mechanic_ids,
            ),
            (template.effects, None, template.mechanic_ids),
            (
                (
                    template.effects[0],
                    {"op": "life", "player": "$target.0", "delta": 3},
                ),
                template.target_schema,
                template.mechanic_ids,
            ),
            (
                (
                    template.effects[0],
                    {"op": "life", "player": "$controller", "delta": 0},
                ),
                template.target_schema,
                template.mechanic_ids,
            ),
        )
        for effects, target_schema, mechanics in malformed:
            with self.subTest(effects=effects):
                self.assertEqual(
                    (),
                    fixed_effect_clause_sequence_node_capabilities(
                        effects=effects,
                        target_schema=target_schema,
                        mechanic_ids=mechanics,
                    ),
                )

        ordered = fixed_effect_clause_sequence_template(
            "Destroy target creature, then you gain 3 life.", compile_clause=compile_clause,
        )
        self.assertIsNotNone(ordered)
        self.assertEqual(template.effects, ordered.effects)
        self.assertEqual(template.target_schema, ordered.target_schema)
        composed = (
            "Destroy target creature. Draw a card. Scry 1.",
            "Destroy target creature, then its controller gains 3 life.",
        )
        for text in composed:
            with self.subTest(leaf_text=text):
                self.assertIsNone(
                    fixed_effect_clause_sequence_template(
                        text,
                        compile_clause=compile_clause,
                    )
                )

        for text in (
            "Destroy target creature. If it died this way, draw a card.",
            "Destroy target creature. Exile target creature.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(
                    fixed_effect_clause_sequence_template(
                        text,
                        compile_clause=compile_clause,
                    )
                )
                ir = self.compile(sequence_record(text))
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_sequence_compiler_mutation_is_killed(self):
        record = sequence_record(
            "Destroy target creature. You gain 3 life."
        )

        current_ir = self.compile(record)
        current = compile_card_program(
            self.db,
            record,
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="provisional",
        )
        with patch(
            "quorune.compiler.effect_template_composition."
            "fixed_effect_clause_sequence_template",
            return_value=None,
        ):
            mutated_ir = self.compile(record)
            mutated = compile_card_program(
                self.db,
                record,
                capability_registry=self.capabilities,
                capability_profile="commander_review",
                trust_level="provisional",
            )

        self.assertEqual("exact", current_ir.status)
        self.assertEqual("exact", mutated_ir.status, mutated_ir.material_residuals)
        self.assertEqual(
            "fixed-effect-clause-sequence-v1",
            current_ir.faces[0].nodes[0].template_id,
        )
        self.assertEqual(
            CLOSED_EFFECT_PROGRAM_TEMPLATE_ID,
            mutated_ir.faces[0].nodes[0].template_id,
        )
        self.assertEqual(ORACLE_COMPILER_VERSION, current.compiler_version)
        self.assertEqual(ORACLE_COMPILER_VERSION, mutated.compiler_version)
        self.assertNotEqual(current.semantic_hash, mutated.semantic_hash)
        self.assertNotEqual(current.fingerprint, mutated.fingerprint)


class FixedEffectClauseSequenceRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def session_with_card(self, card_name: str, *, players: int, seed: int):
        deck = copy.deepcopy(self.mishra)
        next(
            entry for entry in deck.entries if entry.board == "mainboard"
        ).name = card_name
        session = make_session(
            self.db,
            deck,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return reset_rules_fixture_session(session)

    @staticmethod
    def card(engine, *, owner: str, name: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == owner and card.printed_name == name
        )

    @staticmethod
    def creature(engine, *, owner: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == owner
            and (record := engine.card_record(card)) is not None
            and "creature" in record.type_line.casefold()
        )

    @staticmethod
    def program(engine, source):
        return next(
            program
            for program in engine.semantics.programs_for_oracle(
                source.oracle_id
            )
            if program.provenance.get("template_id")
            == "fixed-effect-clause-sequence-v1"
        )

    @staticmethod
    def stage_spell(session, source, program, *, targets=()):
        _stage_spell(
            session,
            source,
            program,
            targets=targets,
            checkpoint_fn=checkpoint_envelope,
        )

    @staticmethod
    def pass_until_choice_or_empty(session):
        while session.state.stack:
            decision = session.state.pending_decision
            if decision is not None and decision.kind == "semantic.choice":
                return
            principals = session.pending_principals()
            if not principals:
                raise AssertionError("Resolution stopped without priority")
            result = session.act(principals[0], {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)

    def assert_replays(self, session, name: str):
        assert_fixture_replays(self, session, self.db, name)

    def test_life_follows_shielded_destruction_and_replays(self):
        session = self.session_with_card(
            "Lich's Caress",
            players=2,
            seed=481101,
        )
        engine = session.engine
        source = self.card(engine, owner="A", name="Lich's Caress")
        target = self.creature(engine, owner="B")
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        target.counters["shield"] = 1
        engine.state.players["A"].life = 30
        program = self.program(engine, source)
        self.assertEqual(
            ("destroy", "life"),
            tuple(effect["op"] for effect in program.effects),
        )
        self.assertEqual("trusted", program.trust_level)
        event_start = len(engine.state.events)

        self.stage_spell(session, source, program, targets=(target.ref,))
        self.pass_until_choice_or_empty(session)

        self.assertEqual("battlefield", target.zone)
        self.assertNotIn("shield", target.counters)
        self.assertEqual(33, engine.state.players["A"].life)
        events = [event.code for event in engine.state.events[event_start:]]
        self.assertLess(
            events.index("permanent.destroy.replaced"),
            events.index("effect.life"),
        )
        self.assertEqual("graveyard", source.zone)
        self.assert_replays(session, "fixed-clause-destroy-life")

    def test_private_scry_follows_token_creation_in_four_players(self):
        session = self.session_with_card(
            "Imperial Oath",
            players=4,
            seed=481102,
        )
        engine = session.engine
        source = self.card(engine, owner="A", name="Imperial Oath")
        program = self.program(engine, source)
        expected = tuple(
            engine.state.cards[object_id].ref
            for object_id in reversed(
                engine.state.players["A"].zones["library"][-3:]
            )
        )
        before_tokens = sum(card.is_token for card in engine.state.cards.values())

        self.stage_spell(session, source, program)
        self.pass_until_choice_or_empty(session)

        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        self.assertEqual(
            before_tokens + 3,
            sum(card.is_token for card in engine.state.cards.values()),
        )
        own_packet = json.dumps(session.packet("pilot:A", full=True))
        self.assertTrue(all(reference in own_packet for reference in expected))
        for seat in "BCD":
            packet = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertTrue(
                all(reference not in packet for reference in expected)
            )

        before_invalid = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": [expected[0]], "bottom": []},
            },
        )
        self.assertEqual(before_invalid, authoritative_state_hash(engine.state))
        self.assertEqual(
            before_tokens + 3,
            sum(card.is_token for card in engine.state.cards.values()),
        )

        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": list(expected), "bottom": []},
            },
        )
        self.pass_until_choice_or_empty(session)
        self.assertEqual(
            "graveyard",
            engine.state.cards[source.object_id].zone,
        )
        self.assert_replays(session, "fixed-clause-token-scry")

    def test_stale_target_fizzles_entire_sequence_without_life_change(self):
        session = self.session_with_card(
            "Lich's Caress",
            players=2,
            seed=481103,
        )
        engine = session.engine
        source = self.card(engine, owner="A", name="Lich's Caress")
        target = self.creature(engine, owner="B")
        engine.move_card(
            target.object_id,
            "battlefield",
            controller="B",
            log=False,
        )
        engine.state.players["A"].life = 30
        program = self.program(engine, source)
        self.stage_spell(session, source, program, targets=(target.ref,))
        engine.move_card(target.object_id, "graveyard", log=False)
        event_start = len(engine.state.events)

        self.pass_until_choice_or_empty(session)

        self.assertEqual(30, engine.state.players["A"].life)
        self.assertEqual("graveyard", source.zone)
        self.assertNotIn(
            "effect.life",
            [event.code for event in engine.state.events[event_start:]],
        )


class CounterPlacementSequenceTests(SelectedCatalogFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename="counter-placement-sequence.sqlite3",
        sources=("bound-effect-program-cards.json", "fixed-effect-clause-sequence-cards.json"),
        original=("fixed-effect-clause-sequence-cards.json", "The Doctor, EMH", "3b04f5b9-40d9-49aa-a38d-0f946401263c"),
        deck_name="Counter placement sequence",
    )

    def test_countered_set_uses_its_own_predicate_after_a_single_target(self):
        from fixture_db_support import assert_selected_card_matches_fixture
        from quorune.affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
        from quorune.compiler.counter_placement_templates import fixed_counter_set_spec_is_closed
        from quorune.object_predicate import PermanentStatePredicateSpec

        assert_selected_card_matches_fixture(self, "The Doctor, EMH")
        self.use_selected_catalog()
        card = self.db.lookup("The Doctor, EMH", fuzzy=False)
        self.assertEqual(("{3}{G/W}{G/W}", "3", "3"), (card.mana_cost, card.power, card.toughness))
        self.assertEqual("Legendary Artifact Creature — Illusion Doctor", card.type_line)
        self.assertEqual(1, len(tuple(self.db.rulings(card))))
        for profile in ("commander_review", "traditional"):
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertEqual(card.oracle_text, card.oracle_text[node.span.start:node.span.end])
            self.assertEqual(1, node.target_schema["count"])
            first, second = node.effects
            self.assertEqual(("place_counters", "$target.0"), (first["op"], first["card"]))
            self.assertEqual("place_counters_on_set", second["op"])
            for effect in (first, second):
                self.assertEqual(("+1/+1", 1), (effect["counter"], effect["amount"]))
            self.assertIn("state_query.permanent.any_counter", node.capability_dependencies)
            self.assertIn("target.revalidate_resolution", node.capability_dependencies)
            spec = AffectedPermanentSetSpec.from_dict(second["set"])
            self.assertEqual(PermanentControllerRelation.ACTOR, spec.controller_relation)
            self.assertEqual(("creature",), spec.query.types_all)
            self.assertEqual(PermanentStatePredicateSpec(minimum_total_counter_count=1), spec.query.state_predicate)
            self.assertFalse(fixed_counter_set_spec_is_closed(replace(spec, controller_relation=PermanentControllerRelation.ANY)))
            self.assertFalse(fixed_counter_set_spec_is_closed(replace(spec, exclude_source=True)))

        from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
        from common import ROOT

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        counter_query = next(row for row in raw["capabilities"] if row["id"] == "state_query.permanent.any_counter")
        counter_query.update(status="blocked", blockers=["any-counter predicate withdrawn"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        self.assertNotEqual("exact", compile_oracle_card(
            card, capability_registry=withdrawn, capability_profile="commander_review").status)
        self.assertEqual("exact", compile_oracle_card(
            sequence_record("Put a +1/+1 counter on target creature."),
            capability_registry=withdrawn, capability_profile="commander_review").status)

        for old, new in (("with a counter on it", "with a counter on that creature"),
                         ("with a counter on it", "with a counter on it and another on that creature"),
                         ("The Doctor enters", "Another source enters")):
            with self.subTest(change=new):
                changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile="commander_review").status)

    def test_entry_rechecks_the_target_then_counts_current_controlled_creatures_once(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        self.use_selected_catalog()
        for index, case in enumerate(("own", "opponent", "self", "lost_target", "lost_source")):
            with self.subTest(case=case):
                game = self.session(60877740 + index)
                source = self.add(game.engine, "The Doctor, EMH", zone="hand")
                own = self.add(game.engine, "Grizzly Bears", ref="unmarked-bear")
                marked = self.add(game.engine, "Grizzly Bears", ref="marked-bear")
                marked.counters["charge"] = 2
                marked.counters["lore"] = 1
                land = self.add(game.engine, "Plains", ref="marked-land")
                land.tapped = True
                land.counters["charge"] = 1
                enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="opposing-bear")
                enemy.counters["charge"] = 1
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                secret = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="unrelated-private-spell")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 3, "G": 1, "W": 1})
                game.state.players["B"].mana_pool["U"] = 1
                self.checkpoint(game)
                offer = self.action(game, "A", source)
                price, = (option for option in offer["cost_options"]
                          if {key: n for key, n in option["requirements"].items() if n}
                          == {"GENERIC": 3, "G": 1, "W": 1})
                command = {"action_id": offer["id"], "cost_option": price["id"], "targets": [],
                           "pay": "manual", "payment": {"C": 3, "G": 1, "W": 1}}
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {**command, "payment": {"C": 2, "G": 1, "W": 1}})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                self.assertFalse(game.state.stack[-1].targets)
                self.resolve_top(game)
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                current = game.state.cards[source.object_id]
                decision = game.packet("pilot:A", full=True)["decision"]
                self.assertEqual({current.ref, own.ref, marked.ref, enemy.ref},
                                 set(decision["ctx"]["target_schema"]["legal_refs"]))
                for seat in "BCD":
                    self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
                for refs in ([], [land.ref], [own.ref, enemy.ref]):
                    assert_rejected_action_preserves_state_hash(
                        self, game, "pilot:A", {"action_id": "choose", "targets": refs})
                target = {"self": current, "opponent": enemy}.get(case, own)
                self.target(game, "A", [target.ref])
                trigger, = game.state.stack
                self.assertEqual(source.object_id, trigger.source_object_id)
                self.assertEqual([target.ref], list(trigger.targets))
                for card in (source, own, marked, enemy, land):
                    self.assertNotIn("+1/+1", game.state.cards[card.object_id].counters)
                if case in ("lost_target", "lost_source"):
                    leaving = own if case == "lost_target" else current
                    self.cast_for(game, "B", bounce, [leaving.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[leaving.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                # The first counter qualifies its own recipient for the subsequent
                # set only when the resolving controller controls that creature.
                expected = {
                    "own": (0, 2, 1, 0), "opponent": (0, 0, 1, 1), "self": (2, 0, 1, 0),
                    "lost_target": (0, 0, 0, 0), "lost_source": (0, 2, 1, 0),
                }[case]
                actual = tuple(game.state.cards[c.object_id].counters.get("+1/+1", 0)
                               for c in (source, own, marked, enemy, land))
                self.assertEqual((*expected, 0), actual)
                self.assertEqual(2, game.state.cards[marked.object_id].counters["charge"])
                for seat in "ABD":
                    self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                self.replay(game, load=True)


class WitchOfTheMoorsOrderedChoiceTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='witch-end-step-sequence.sqlite3',
        sources=('bound-effect-program-cards.json', 'fixed-effect-clause-sequence-cards.json'),
        deck_name='End-step sequence',
    )

    def test_witch_life_gain_gates_apnap_sacrifices_before_the_announced_return(self):
        for gained_life in (False, True):
            with self.subTest(gained_life=gained_life):
                game = self.session(60877710 + gained_life)
                witch = self.add(game.engine, "Witch of the Moors")
                returned = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="witch-return-card")
                own_victim = self.add(game.engine, "Grizzly Bears", ref="witch-caress-victim")
                opponent_choices = {
                    seat: tuple(self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"witch-choice-{seat}-{index}")
                                for index in range(2)) for seat in "BC"
                }
                caress = self.add(game.engine, "Lich's Caress", zone="hand")
                scenario.prepare_checkpoint(self, game, witch, mana={"C": 3, "B": 2})
                if gained_life:
                    self.cast_for(game, "A", caress, [own_victim.ref])
                    self.resolve_top(game)

                self.until(game, lambda current: current.state.active_player == "A" and current.state.step == "end_step")
                if not gained_life:
                    self.assertFalse(game.state.stack)
                    self.assertEqual("graveyard", game.state.cards[returned.object_id].zone)
                    self.replay(game, load=True)
                    continue
                self.target(game, "A", [returned.ref])
                before = self.resolve(game)
                self.assertEqual(("choice.apnap", ["B"]), (before.kind, before.actors))
                picked = {}
                for seat in "BC":
                    self.assertEqual(("choice.apnap", [seat]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
                    picked[seat] = opponent_choices[seat][0]
                    command = {"action_id": "choose", "cards": [picked[seat].ref]}
                    state_hash = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", command).ok)
                    self.assertEqual(state_hash, authoritative_state_hash(game.state))
                    accepted = scenario.accepted_action(self, game.act, "pilot:" + seat, command)
                    if seat == "B":
                        self.assertEqual("graveyard", game.state.cards[returned.object_id].zone)
                        self.assertEqual("battlefield", game.state.cards[picked[seat].object_id].zone)
                        game = self.replay(game, load=True)

                self.assertIsNone(self.resolve(game))
                for choice in picked.values():
                    self.assertEqual("graveyard", game.state.cards[choice.object_id].zone)
                for choices in opponent_choices.values():
                    self.assertEqual("battlefield", game.state.cards[choices[1].object_id].zone)
                self.assertEqual("hand", game.state.cards[returned.object_id].zone)
                self.replay(game, load=True)


class OrderedTokenAbilityNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="ordered-token-abilities.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "typed-token-ability-program-cards.json",
        ),
        deck_name="Ordered token abilities",
        land="Generic Bound Plains",
    )

    def battlefield_tokens(self, session):
        return [card for card in session.state.cards.values() if card.is_token and card.zone == 'battlefield']

    def test_growth_spasm_creates_a_native_mana_token_after_the_private_search(self):
        session = self.session(60877701)
        spell = self.add(session.engine, 'Growth Spasm', zone='hand')
        scenario.prepare_checkpoint(self, session, spell, mana={'C': 2, 'G': 1})
        self.cast_for(session, 'A', spell)
        self.assertEqual('semantic.search', self.resolve(session).kind)
        self.assertEqual([], self.battlefield_tokens(session))
        self.assertIsNone(session.packet('pilot:B', full=True)['decision'])
        session = self.replay(session, load=True)
        decision = session.packet('pilot:A', full=True)['decision']
        land_ref = decision['ctx']['search_cards'][0]['id']
        command = {'action_id': 'choose', 'search_cards': [land_ref]}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B', command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        selected = scenario.accepted_action(self, session.act, 'pilot:A', command)
        self.settle(session)
        land = next(card for card in session.state.cards.values() if card.ref == land_ref)
        self.assertEqual(('battlefield', True), (land.zone, land.tapped))
        token, = self.battlefield_tokens(session)
        self.priority(session, 'A')
        actions = session.packet('pilot:A', full=True)['decision']['legal_actions']
        offered, = [action for action in actions if action['id'].startswith(f'activate:{token.ref}:')]
        colorless = session.state.players['A'].mana_pool.get('C', 0)
        command = {'action_id': offered['id'], 'pay': 'auto'}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:C', command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        paid = scenario.accepted_action(self, session.act, 'pilot:A', command)
        self.assertEqual(colorless + 1, session.state.players['A'].mana_pool.get('C', 0))
        self.assertEqual([], self.battlefield_tokens(session))
        self.assertFalse(session.state.stack)
        self.replay(session, load=True)

    def test_spawning_breath_creates_no_token_if_its_only_target_is_illegal(self):
        session = self.session(60877702)
        spell = self.add(session.engine, 'Spawning Breath', zone='hand')
        blocker = self.add(session.engine, 'Grizzly Bears', seat='B')
        bounce = self.add(session.engine, 'Unsummon', seat='B', zone='hand')
        self.add(session.engine, 'Island', seat='B')
        scenario.prepare_checkpoint(self, session, spell, mana={'C': 1, 'R': 1})
        self.cast_for(session, 'A', spell, [blocker.ref])
        self.cast_for(session, 'B', bounce, [blocker.ref])
        self.resolve_top(session)
        self.assertEqual('hand', session.state.cards[blocker.object_id].zone)
        session = self.replay(session, load=True)
        self.resolve_top(session)
        self.assertEqual('graveyard', session.state.cards[spell.object_id].zone)
        self.assertEqual([], self.battlefield_tokens(session))
        self.replay(session, load=True)

    def test_make_mischief_creates_a_token_with_its_own_targeted_death_trigger(self):
        session = self.session(60877703)
        spell = self.add(session.engine, 'Make Mischief', zone='hand')
        removal = self.add(session.engine, 'Murder', seat='B', zone='hand')
        self.assert_closed(session, spell)
        self.prepare(session, mana={'C': 2, 'R': 1})
        session.state.players['B'].mana_pool.update({'C': 1, 'B': 2})
        self.checkpoint(session)
        life = {seat: player.life for seat, player in session.state.players.items()}
        self.cast_for(session, 'A', spell, ['B'])
        self.resolve_top(session)
        self.assertEqual(life['B'] - 1, session.state.players['B'].life)
        token, = self.battlefield_tokens(session)
        self.cast_for(session, 'B', removal, [token.ref])
        self.resolve_top(session)
        self.assertEqual([], self.battlefield_tokens(session))
        self.assertEqual('semantic.target', session.state.pending_decision.kind)
        self.assertIsNone(session.packet('pilot:B', full=True)['decision'])
        session = self.replay(session, load=True)
        self.target(session, 'A', ['D'])
        trigger, = session.state.stack
        self.assertEqual(token.object_id, trigger.source_object_id)
        self.resolve_top(session)
        self.assertEqual({**life, 'B': life['B'] - 1, 'D': life['D'] - 1},
                         {seat: player.life for seat, player in session.state.players.items()})
        self.replay(session, load=True)

    def test_ordered_token_component_requires_its_typed_ability_mechanic(self):
        from quorune.fixed_token_production import TYPED_TOKEN_ABILITY_CAPABILITY_ID, TYPED_TOKEN_ABILITY_MECHANIC_ID

        card = self.db.lookup('Corpsehatch', fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = [node for face in ir.faces for node in face.nodes if node.kind == 'spell_ability']
        self.assertIn(TYPED_TOKEN_ABILITY_CAPABILITY_ID, node.capability_dependencies)
        self.assertEqual(('destroy', 'create_token'), tuple(effect['op'] for effect in node.effects))
        self.assertEqual((), fixed_effect_clause_sequence_node_capabilities(
            effects=node.effects, target_schema=node.target_schema,
            mechanic_ids=set(node.mechanics) - {TYPED_TOKEN_ABILITY_MECHANIC_ID},
        ))


class PublicCountPreventionCompositionTests(InheritedNativeFixture, unittest.TestCase):
    originals = ('Respite', 'Riot Control', 'Blunt the Assault')

    setUpClass = native_fixture.bound_native_database_setup(
        filename="public-count-prevention.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "prevention-composition-cards.json",
        ),
        deck_name="Public-count prevention",
    )

    def bound_original(self, name):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import register_generated_programs
        from quorune.semantics import SemanticRegistry
        card = self.db.lookup(name, fuzzy=False)
        semantics = SemanticRegistry()
        register_generated_programs(self.db, semantics, (card,), trust_level='provisional',
            capability_registry=self.registry, capability_profile='commander_review',
            promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True, promote_exact_capability_declarations=True)
        program = compile_best_available_card_program(self.db, card, semantic_registry=semantics,
            capability_registry=self.registry, capability_profile='commander_review')
        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile='commander_review')
        self.assertTrue(bound['strict_capability_ready'], bound['blockers'])
        self.assertEqual('capability_closed', bound['trust_basis'])
        return card, program

    def test_originals_keep_their_typed_life_query_and_independent_parent(self):
        for name in self.originals:
            with self.subTest(name=name):
                card, program = self.bound_original(name)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual(card.oracle_text[node.span.start:node.span.end], node.text)
                self.assertIn('resolution.effect_program.closed_components', node.capability_dependencies)
                self.assertIn('damage.prevention.persistent_amount', node.capability_dependencies)
                self.assertIn('quantity_expression.public_query_effect_amount', node.capability_dependencies)
                life, = [effect for effect in node.effects if effect['op'] == 'life']
                self.assertEqual('public_query_effect_amount', life['delta']['kind'])
                self.assertEqual(1, len(program.abilities))

    def test_unscoped_shields_reject_unowned_fields_and_target_bindings(self):
        from quorune.rules.prevention_component_shapes import fixed_prevention_component_capabilities
        base = {'op': 'create_damage_prevention_shield', 'source': '$source',
            'subject': '*', 'mode': 'all', 'duration': 'until_end_of_turn', 'damage_kind': 'combat'}
        def owned(effect, schema=None):
            return fixed_prevention_component_capabilities(effects=(effect,), target_schema=schema,
                mechanic_ids=('cr-615-prevention-effects',))
        self.assertEqual(('damage.prevention.persistent_amount',), owned(base))
        self.assertEqual(('damage.prevention.persistent_amount',), owned({
            key: value for key, value in {**base, 'subject': '$controller'}.items() if key != 'damage_kind'}))
        for key, value in (('source', '$controller'), ('subject', '$target.0'), ('mode', 'next_instance'),
                ('duration', 'forever'), ('damage_kind', True), ('amount', 1), ('future', True),
                ('scope', {'unknown': True})):
            with self.subTest(key=key):
                self.assertEqual((), owned({**base, key: value}))
        self.assertEqual((), owned(base, {'zones': ['battlefield'], 'categories': ['creature'], 'count': 1}))

    def test_removed_parent_prevention_or_quantity_authority_blocks_original(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        _, program = self.bound_original('Respite')
        ability, = program.abilities
        for missing in ('resolution.effect_program.closed_components', 'damage.prevention.persistent_amount', 'life.change.effect',
                        'quantity_expression.public_query_effect_amount'):
            with self.subTest(missing=missing):
                dependencies = tuple(value for value in ability.capability_dependencies if value != missing)
                changed = replace(ability, capability_dependencies=dependencies,
                    capability_closure=self.registry.closure(dependencies, profile='commander_review').to_dict())
                bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile='commander_review')
                self.assertFalse(bound['strict'], bound)
                self.assertIn('capability:undeclared_runtime_dependency:' + missing, bound['blockers'])
        dependencies = tuple(value for value in ability.capability_dependencies
            if value != 'damage.prevention.persistent_amount')
        changed = replace(ability, coverage=(), capability_dependencies=dependencies,
            capability_closure=self.registry.closure(dependencies, profile='commander_review').to_dict())
        self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry,
            profile='commander_review')['strict'])

    def reject_command(self, session, seat, command):
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:' + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def check_private_and_replay(self, session, private):
        for seat in 'ABC':
            self.assertNotIn(private.ref, str(session.packet('pilot:' + seat, full=True)))
        self.replay(session, load=True)

    def global_combat_scene(self, name):
        from quorune.effect_runtime import damage_modifiers
        session = self.session(615810 if name == 'Respite' else 615811)
        spell = self.add(session.engine, name, zone='hand')
        attackers = [self.add(session.engine, 'Grizzly Bears', ref='combat-a-' + str(i)) for i in range(3)]
        blocker = self.add(session.engine, 'Grizzly Bears', seat='B', ref='combat-blocker')
        self.add(session.engine, 'Grizzly Bears', seat='C', ref='combat-other')
        phased = self.add(session.engine, 'Grizzly Bears', seat='D', ref='combat-phased')
        phased.phased_out = True
        for card in attackers:
            card.acquired_control_turn_count = -1
        for i in range(4):
            self.add(session.engine, 'Forest', ref='combat-forest-' + str(i))
        self.add(session.engine, 'Mountain', seat='B', ref='combat-mountain')
        shock = self.add(session.engine, 'Shock', seat='B', zone='hand', ref='combat-shock')
        expiry = self.add(session.engine, 'Shock', seat='B', zone='hand', ref='combat-expiry')
        private = self.add(session.engine, 'Shock', seat='D', zone='hand', ref='combat-private')
        scenario.prepare_checkpoint(self, session, spell)
        self.attack(session, [(attackers[0], 'B'), (attackers[1], 'C')])
        initial_life = session.state.players['A'].life
        expected_gain = 2 if name == 'Respite' else 5
        seen_life = []
        commit = damage_modifiers.commit_prevention_shield_creation
        def observe(host, plan):
            seen_life.append(host.state.players['A'].life)
            return commit(host, plan)
        self.reject_command(session, 'C', {'action_id': 'cast:' + spell.ref, 'pay': 'auto'})
        with patch.object(damage_modifiers, 'commit_prevention_shield_creation', side_effect=observe):
            self.cast_for(session, 'A', spell)
            self.assertIsNone(self.resolve(session))
        self.assertEqual([initial_life if name == 'Respite' else initial_life + expected_gain], seen_life)
        self.assertEqual(initial_life + expected_gain, session.state.players['A'].life)
        self.assertEqual(1, len(session.state.damage_prevention_shields))
        self.cast_for(session, 'B', shock, ['A'])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(initial_life + expected_gain - 2, session.state.players['A'].life)
        session = self.replay(session, load=True)
        self.until(session, lambda current: current.state.pending_decision is not None
            and current.state.pending_decision.kind == 'combat.blockers'
            and current.state.pending_decision.actors == ['B'])
        command = {'action_id': 'block', 'blocks': {blocker.ref: attackers[0].ref}}
        self.reject_command(session, 'C', command)
        self.assertTrue(session.act('pilot:B', command).ok)
        life = {seat: player.life for seat, player in session.state.players.items()}
        self.until(session, lambda current: current.state.phase == 'postcombat_main')
        self.assertEqual(life, {seat: player.life for seat, player in session.state.players.items()})
        for card in (attackers[0], attackers[1], blocker):
            current = session.state.cards[card.object_id]
            self.assertEqual('battlefield', current.zone)
            self.assertEqual(0, current.marked_damage)
        self.until(session, lambda current: current.state.active_player == 'B')
        self.assertEqual([], session.state.damage_prevention_shields)
        self.cast_for(session, 'B', expiry, ['A'])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(initial_life + expected_gain - 4, session.state.players['A'].life)
        self.check_private_and_replay(session, private)

    def test_global_combat_shields_keep_printed_order_counts_and_cleanup(self):
        for name in ('Respite', 'Blunt the Assault'):
            with self.subTest(name=name):
                self.global_combat_scene(name)

    def test_controller_shield_counts_current_opponents_and_leaves_other_recipients_unprotected(self):
        session = self.session(615812)
        spell = self.add(session.engine, 'Riot Control', zone='hand')
        own = self.add(session.engine, 'Grizzly Bears', ref='riot-own')
        borrowed = self.add(session.engine, 'Grizzly Bears', ref='riot-borrowed'); borrowed.owner = 'B'
        foreign = self.add(session.engine, 'Grizzly Bears', seat='B', ref='riot-foreign'); foreign.owner = 'A'
        removed = self.add(session.engine, 'Grizzly Bears', seat='C', ref='riot-removed')
        phased = self.add(session.engine, 'Grizzly Bears', seat='D', ref='riot-phased'); phased.phased_out = True
        for i in range(3):
            self.add(session.engine, 'Generic Bound Plains', ref='riot-plains-' + str(i))
        for i in range(4):
            self.add(session.engine, 'Mountain', seat='B', ref='riot-mountain-' + str(i))
        shocks = [self.add(session.engine, 'Shock', seat='B', zone='hand', ref='riot-shock-' + str(i)) for i in range(5)]
        private = self.add(session.engine, 'Shock', seat='D', zone='hand', ref='riot-private')
        scenario.prepare_checkpoint(self, session, spell)
        initial_life = {seat: player.life for seat, player in session.state.players.items()}
        self.cast_for(session, 'A', spell)
        self.cast_for(session, 'B', shocks[0], [removed.ref])
        self.resolve_top(session)
        self.assertEqual('graveyard', session.state.cards[removed.object_id].zone)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(initial_life['A'] + 1, session.state.players['A'].life)
        self.assertEqual(1, len(session.state.damage_prevention_shields))
        for shock, target in zip(shocks[1:4], ('A', own.ref, 'C')):
            self.cast_for(session, 'B', shock, [target])
            self.assertIsNone(self.resolve(session))
        self.assertEqual(initial_life['A'] + 1, session.state.players['A'].life)
        self.assertEqual('graveyard', session.state.cards[own.object_id].zone)
        self.assertEqual(initial_life['C'] - 2, session.state.players['C'].life)
        self.assertEqual('battlefield', session.state.cards[borrowed.object_id].zone)
        self.until(session, lambda current: current.state.active_player == 'B')
        self.assertEqual([], session.state.damage_prevention_shields)
        self.cast_for(session, 'B', shocks[4], ['A'])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(initial_life['A'] - 1, session.state.players['A'].life)
        self.check_private_and_replay(session, private)

    def test_missing_shield_commit_is_killed_by_actual_original_spell(self):
        with patch('quorune.effect_runtime.damage_modifiers.commit_prevention_shield_creation', return_value=()):
            with self.assertRaises(AssertionError):
                self.global_combat_scene('Respite')


class SharedUntilEndOfTurnSequenceTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "shared-eot.json"
        fixture.write_text(json.dumps({
            "schema_version": 1,
            "source": "Shared until-end-of-turn sequence witness rows",
            "cards": [
                {
                    "oracle_id": "test-zealous-persecution-oracle",
                    "name": "Zealous Persecution",
                    "mana_cost": "{W}{B}",
                    "cmc": 2.0,
                    "type_line": "Instant",
                    "oracle_text": (
                        "Until end of turn, creatures you control get +1/+1 "
                        "and creatures your opponents control get -1/-1."
                    ),
                    "colors": ["B", "W"],
                    "color_identity": ["B", "W"],
                    "keywords": [],
                    "produced_mana": [],
                    "layout": "normal",
                    "released_at": "2009-04-30",
                    "legalities": {"commander": "legal"},
                },
                {
                    "oracle_id": "test-sigil-blessing-oracle",
                    "name": "Sigil Blessing",
                    "mana_cost": "{G}{W}",
                    "cmc": 2.0,
                    "type_line": "Instant",
                    "oracle_text": (
                        "Until end of turn, target creature you control gets +3/+3 "
                        "and other creatures you control get +1/+1."
                    ),
                    "colors": ["G", "W"],
                    "color_identity": ["G", "W"],
                    "keywords": [],
                    "produced_mana": [],
                    "layout": "normal",
                    "released_at": "2008-10-03",
                    "legalities": {"commander": "legal"},
                },
                {
                    "oracle_id": "test-eot-bear-oracle",
                    "name": "Test Bear",
                    "mana_cost": "{1}{G}",
                    "cmc": 2.0,
                    "type_line": "Creature — Bear",
                    "oracle_text": "",
                    "power": "2",
                    "toughness": "2",
                    "colors": ["G"],
                    "color_identity": ["G"],
                    "keywords": [],
                    "produced_mana": [],
                    "layout": "normal",
                    "released_at": "2020-01-01",
                    "legalities": {"commander": "legal"},
                },
                {
                    "oracle_id": "test-eot-token-1-1-oracle",
                    "name": "Test Soldier",
                    "mana_cost": "{W}",
                    "cmc": 1.0,
                    "type_line": "Creature — Soldier",
                    "oracle_text": "",
                    "power": "1",
                    "toughness": "1",
                    "colors": ["W"],
                    "color_identity": ["W"],
                    "keywords": [],
                    "produced_mana": [],
                    "layout": "normal",
                    "released_at": "2020-01-01",
                    "legalities": {"commander": "legal"},
                },
                {
                    "oracle_id": "test-eot-commander-oracle",
                    "name": "Test Commander",
                    "mana_cost": "{1}{W}{B}{G}",
                    "cmc": 4.0,
                    "type_line": "Legendary Creature — Human",
                    "oracle_text": "",
                    "power": "2",
                    "toughness": "2",
                    "colors": ["B", "G", "W"],
                    "color_identity": ["B", "G", "W"],
                    "keywords": [],
                    "produced_mana": [],
                    "layout": "normal",
                    "released_at": "2020-01-01",
                    "legalities": {"commander": "legal"},
                },
                {
                    "oracle_id": "test-eot-plains-oracle",
                    "name": "Plains",
                    "mana_cost": "",
                    "cmc": 0.0,
                    "type_line": "Basic Land — Plains",
                    "oracle_text": "({T}: Add {W}.)",
                    "colors": [],
                    "color_identity": ["W"],
                    "keywords": [],
                    "produced_mana": ["W"],
                    "layout": "normal",
                    "released_at": "2020-01-01",
                    "legalities": {"commander": "legal"},
                },
            ],
            "rulings": [],
        }), encoding="utf-8")
        db_path = folder / "shared-eot.sqlite3"
        build_fixture_database([fixture], db_path)
        native_fixture.finish_native_database(cls, db_path, deck_name='Shared EOT', commander='Test Commander')

    def test_shared_until_end_of_turn_compiles_positive_and_rejects_bad_pairs(self):
        for name in ("Zealous Persecution", "Sigil Blessing"):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    card, capability_registry=self.registry, capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                nodes = [n for f in ir.faces for n in f.nodes]
                self.assertEqual(1, len(nodes))
                self.assertEqual(2, len(nodes[0].effects))
                self.assertIn(
                    "resolution.effect_sequence.fixed_clauses", nodes[0].capability_dependencies,
                )
                self.assertIn(
                    "continuous.resolution.fixed_characteristics_until_end_of_turn",
                    nodes[0].capability_dependencies,
                )
        for bad in (
            "Until end of turn, target creature gets +1/+1 and target creature gets -1/-1.",
            "Until end of turn, creatures you control get +1/+1. Creatures your opponents control get -1/-1.",
            "Until end of turn, creatures you control get +1/+1 and foo bar baz.",
        ):
            with self.subTest(bad=bad):
                ir = compile_oracle_card(
                    sequence_record(bad),
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
        # Guard: shared_eot rejects non-duration clause even if independently compilable.
        self.assertIsNone(fixed_effect_clause_sequence_template(
            "Until end of turn, creatures you control get +1/+1 and draw a card.",
            compile_clause=lambda clause: (
                ("draw-controller-v1", ({"op": "draw", "player": "$controller", "count": 1},), None, ("cr-121-drawing-a-card",))
                if clause.lower().startswith("draw a card")
                else ("mass-pump", ({"op": "modify_all_matching_permanents_until_end_of_turn"},), None, ("continuous",))
            ),
        ))

    def test_zealous_persecution_runtime_sba_cleanup_and_replay(self):
        session = self.session(615901)
        spell = self.add(session.engine, "Zealous Persecution", zone="hand")
        own_bear = self.add(session.engine, "Test Bear", seat="A", ref="zp-own-bear")
        opp_bear = self.add(session.engine, "Test Bear", seat="B", ref="zp-opp-bear")
        opp_soldier = self.add(session.engine, "Test Soldier", seat="C", ref="zp-opp-soldier")
        scenario.prepare_checkpoint(self, session, spell, mana={"W": 1, "B": 1})
        self.cast_for(session, "A", spell)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[own_bear.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[opp_bear.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[opp_soldier.object_id].zone)
        own_stats = session.engine._effective_card_data(session.state.cards[own_bear.object_id])
        opp_stats = session.engine._effective_card_data(session.state.cards[opp_bear.object_id])
        self.assertEqual((3, 3), (int(own_stats["power"]), int(own_stats["toughness"])))
        self.assertEqual((1, 1), (int(opp_stats["power"]), int(opp_stats["toughness"])))
        session = self.replay(session, load=True)
        self.until(session, lambda current: current.state.active_player == "B")
        own_after = session.engine._effective_card_data(session.state.cards[own_bear.object_id])
        opp_after = session.engine._effective_card_data(session.state.cards[opp_bear.object_id])
        self.assertEqual((2, 2), (int(own_after["power"]), int(own_after["toughness"])))
        self.assertEqual((2, 2), (int(opp_after["power"]), int(opp_after["toughness"])))
        self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()
