from __future__ import annotations

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from functools import partial
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import DB_PATH, assert_fixture_replays, load_assets
from common import minimal_card_record
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_card_program
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.closed_effect_programs import (
    CLOSED_EFFECT_PROGRAM_MECHANIC,
    CLOSED_EFFECT_PROGRAM_TEMPLATE_ID,
    closed_effect_program_template,
)
from quorune.compiler.bound_effect_programs import (
    BOUND_EFFECT_PROGRAM_CAPABILITY, BOUND_EFFECT_PROGRAM_TEMPLATE_ID,
)
from quorune.model import StackItem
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
from quorune.rules.closed_effect_program_shapes import (
    CLOSED_EFFECT_PROGRAM_CAPABILITY,
    closed_effect_program_node_capabilities,
)
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from stack_item_support import make_rules_fixture_session
from engine_advance_support import reset_session_checkpoint_and_logs, start_precombat_main


_COMPLETE_CARD_LOWER_BOUND = (
    "Agonizing Syphon",
    "Big Score",
    "Coming In Hot",
    "Courage in Crisis",
    "Covenant of Blood",
    "Cruel Truths",
    "Daring Escape",
    "Deadly Dispute",
    "Defibrillating Current",
    "Demon's Due",
    "Desperate Lunge",
    "Diresight",
    "Douse in Gloom",
    "Dreams of Laguna",
    "Essence Drain",
    "Essence Extraction",
    "Fanatical Offering",
    "Fuel for the Cause",
    "Furious Bellow",
    "Grim Affliction",
    "Hamato Guardian Stance",
    "Hire a Crew",
    "Infectious Inquiry",
    "Integrity // Intervention",
    "Kindled Heroism",
    "Last Kiss",
    "Lifecrafter's Gift",
    "Lightning Helix",
    "Oracle's Restoration",
    "Pharika's Cure",
    "Pirate's Pillage",
    "Quarrel's End",
    "Read the Bones",
    "Risky Research",
    "Sacred Fire",
    "Samut's Sprint",
    "Scale Blessing",
    "Seize the Spoils",
    "Shamble Back",
    "Shelob's Ambush",
    "Smiting Helix",
    "Sorin's Thirst",
    "Sorin's Vengeance",
    "Spread the Sickness",
    "Storm Strike",
    "Taste of Blood",
    "Unexpected Windfall",
    "Vampiric Feast",
    "Vampiric Touch",
    "Vicious Hunger",
    "Void Helix",
    "Wanderer's Strike",
    "Warleader's Helix",
)


def effect_program_record(
    text: str,
    *,
    type_line: str = "Instant",
    name: str = "Closed Effect Program",
) -> CardRecord:
    return minimal_card_record(
        oracle_id=f"fixture:{abs(hash((text, type_line, name)))}",
        name=name,
        mana_cost="{2}{U}",
        mana_value=3.0,
        type_line=type_line,
        oracle_text=text,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        colors=("U",),
        color_identity=("U",),
    )


class ClosedEffectProgramCompilerTests(unittest.TestCase):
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

    def test_optional_target_with_an_explicit_maximum_retains_the_closed_program(self):
        ir = self.compile(effect_program_record(
            "+1: Up to one target creature you control can't be blocked this turn. Draw a card, then discard a card.",
            type_line="Legendary Planeswalker — Infiltrator",
        ))
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("closed-effect-program-v1", node.template_id)
        self.assertEqual((1, 1), (node.target_schema["count"], node.target_schema["up_to"]))

    def test_closed_program_compiles_across_contexts_and_component_shapes(self):
        fixtures = (
            (
                effect_program_record(
                    "Draw two cards and create two Treasure tokens."
                ),
                "spell_ability",
                ("draw", "create_token"),
            ),
            (
                effect_program_record(
                    "When this creature enters, draw a card and create a "
                    "Treasure token.",
                    type_line="Creature — Wizard",
                ),
                "triggered_ability",
                ("draw", "create_token"),
            ),
            (
                effect_program_record(
                    "{2}, {T}: Draw a card and create a Treasure token.",
                    type_line="Artifact",
                ),
                "activated_ability",
                ("draw", "create_token"),
            ),
            (
                effect_program_record(
                    "Target creature gets +1/+0 and gains first strike "
                    "until end of turn. Scry 1."
                ),
                "spell_ability",
                (
                    "modify_stats_until_end_of_turn",
                    "grant_keyword_until_end_of_turn",
                    "scry",
                ),
            ),
            (
                effect_program_record(
                    "Exile target creature card from a graveyard. Create a "
                    "2/2 black Zombie creature token. You gain 2 life."
                ),
                "spell_ability",
                ("exile_public_graveyard_card", "create_token", "life"),
            ),
            (
                effect_program_record(
                    "Target player loses 2 life and you gain 2 life."
                ),
                "spell_ability",
                ("lose_life", "life"),
            ),
            (
                effect_program_record(
                    "Target opponent loses 2 life and you gain 3 life."
                ),
                "spell_ability",
                ("lose_life", "life"),
            ),
            (
                effect_program_record(
                    "Closed Effect Program deals 2 damage to each creature "
                    "and you gain 2 life."
                ),
                "spell_ability",
                ("damage_fixed_set", "life"),
            ),
            (
                effect_program_record(
                    "Remove all counters from target permanent, then draw a "
                    "card."
                ),
                "spell_ability",
                ("remove_all_counters", "draw"),
            ),
            (
                effect_program_record(
                    "Amass Orcs 1, then amass Zombies 1."
                ),
                "spell_ability",
                ("amass", "amass"),
            ),
            (
                effect_program_record(
                    "Closed Effect Program deals 3 damage to target creature "
                    "and you gain 3 life."
                ),
                "spell_ability",
                ("damage", "life"),
            ),
            (
                effect_program_record(
                    "Draw a card. Scry 1. You gain 1 life."
                ),
                "spell_ability",
                ("draw", "scry", "life"),
            ),
            (
                effect_program_record(
                    "Destroy target creature. Draw a card. Scry 1."
                ),
                "spell_ability",
                ("destroy", "draw", "scry"),
            ),
            (
                effect_program_record(
                    "Destroy target creature, then you gain 3 life."
                ),
                "spell_ability",
                ("destroy", "life"),
            ),
        )
        for record, kind, operations in fixtures:
            with self.subTest(text=record.oracle_text):
                ir = self.compile(record)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node = ir.faces[0].nodes[0]
                self.assertEqual(kind, node.kind)
                if record.oracle_text in {
                    "Target player loses 2 life and you gain 2 life.",
                    "Target opponent loses 2 life and you gain 3 life.",
                }:
                    # The integrated player-subject owner now keeps this
                    # target alongside an independently explicit controller
                    # instruction. The older leaf production is still valid.
                    leaf = closed_effect_program_template(
                        record.oracle_text,
                        compile_component=partial(_reviewed_atomic_effect_template, card_name=record.name),
                    )
                    self.assertIsNotNone(leaf)
                    self.assertEqual(CLOSED_EFFECT_PROGRAM_TEMPLATE_ID, leaf.template_id)
                    self.assertEqual(leaf.effects, node.effects)
                    self.assertEqual(leaf.target_schema, node.target_schema)
                    self.assertEqual(BOUND_EFFECT_PROGRAM_TEMPLATE_ID, node.template_id)
                    self.assertIn(BOUND_EFFECT_PROGRAM_CAPABILITY, node.capability_dependencies)
                else:
                    if node.template_id=='fixed-effect-clause-sequence-v1':
                        leaf=closed_effect_program_template(record.oracle_text,compile_component=partial(_reviewed_atomic_effect_template,card_name=record.name))
                        self.assertIsNotNone(leaf);self.assertEqual(leaf.effects,node.effects);self.assertEqual(leaf.target_schema,node.target_schema)
                        self.assertIn('resolution.effect_sequence.fixed_clauses',node.capability_dependencies)
                    else:self.assertEqual(CLOSED_EFFECT_PROGRAM_TEMPLATE_ID, node.template_id)
                self.assertEqual(
                    operations,
                    tuple(effect["op"] for effect in node.effects),
                )
                self.assertTrue({CLOSED_EFFECT_PROGRAM_CAPABILITY,'resolution.effect_sequence.fixed_clauses'}&set(node.capability_dependencies))

        legacy = self.compile(
            effect_program_record("Destroy target creature. You gain 3 life.")
        )
        self.assertEqual(
            "fixed-effect-clause-sequence-v1",
            legacy.faces[0].nodes[0].template_id,
        )

    def test_measured_corpus_lower_bound_is_capability_closed(self):
        self.assertEqual(53, len(_COMPLETE_CARD_LOWER_BOUND))
        for name in _COMPLETE_CARD_LOWER_BOUND:
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = self.compile(record)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                nodes = tuple(
                    node
                    for face in ir.faces
                    for node in face.nodes
                    if {CLOSED_EFFECT_PROGRAM_CAPABILITY,'resolution.effect_sequence.fixed_clauses'}
                    &set(node.capability_dependencies)
                )
                self.assertTrue(nodes)
                programs = generated_programs(
                    self.db,
                    record,
                    trust_level="trusted",
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                closed = tuple(
                    program
                    for program in programs
                    if {CLOSED_EFFECT_PROGRAM_CAPABILITY,'resolution.effect_sequence.fixed_clauses'}
                    &set(program.capability_dependencies)
                )
                self.assertTrue(closed)
                self.assertTrue(
                    all(not program.requires_arbiter for program in closed)
                )

    def test_parser_shape_and_compiler_fail_closed(self):
        compile_component = partial(
            _reviewed_atomic_effect_template,
            card_name="Closed Effect Program",
        )
        template = closed_effect_program_template(
            "Draw two cards and create two Treasure tokens.",
            compile_component=compile_component,
        )
        self.assertIsNotNone(template)
        assert template is not None
        self.assertEqual(
            ("draw-controller-v1", "create-fixed-treasure-token-v1"),
            template.component_template_ids,
        )
        self.assertEqual((1, 1), template.component_effect_counts)
        dependencies = closed_effect_program_node_capabilities(
            effects=template.effects,
            target_schema=template.target_schema,
            mechanic_ids=template.mechanic_ids,
        )
        self.assertIn(CLOSED_EFFECT_PROGRAM_CAPABILITY, dependencies)
        self.assertIn("zone.draw.library_to_hand", dependencies)
        self.assertIn("token.creation.fixed_definition", dependencies)

        malformed = (
            (
                template.effects,
                template.target_schema,
                tuple(
                    mechanic
                    for mechanic in template.mechanic_ids
                    if mechanic != CLOSED_EFFECT_PROGRAM_MECHANIC
                ),
            ),
            ((template.effects[0],), None, template.mechanic_ids),
            (
                (*template.effects, *template.effects, *template.effects,
                 *template.effects, template.effects[0]),
                None,
                template.mechanic_ids,
            ),
            (
                (template.effects[0], {"op": "unreviewed"}),
                None,
                template.mechanic_ids,
            ),
            (
                (
                    {"op": "life", "player": "$target.0", "delta": 3},
                    template.effects[1],
                ),
                None,
                template.mechanic_ids,
            ),
            (template.effects, {"zones": ["player"]}, template.mechanic_ids),
            (
                (
                    {"op": "life", "player": "$target.0", "delta": 3},
                    template.effects[1],
                ),
                {
                    "zones": ["player"],
                    "categories": ["player"],
                    "count": 2,
                },
                (
                    CLOSED_EFFECT_PROGRAM_MECHANIC,
                    "cr-115-targets",
                    "cr-119-life",
                    "cr-111-tokens",
                ),
            ),
        )
        for effects, target_schema, mechanics in malformed:
            with self.subTest(effects=effects):
                self.assertEqual(
                    (),
                    closed_effect_program_node_capabilities(
                        effects=effects,
                        target_schema=target_schema,
                        mechanic_ids=mechanics,
                    ),
                )

        unsupported = (
            "Draw a card and you may create a Treasure token.",
            "Draw a card and if you do, create a Treasure token.",
            "Draw a card and repeat this process.",
            "Draw a card for each creature and create a Treasure token.",
            "Draw a card and create that many Treasure tokens.",
            "Destroy target creature and exile another target creature.",
            "Draw a card and perform an unreviewed action.",
            "Draw a card and create a Treasure token and scry 1 and gain 1 "
            "life and surveil 1.",
            'Draw a card and create a token named "And Then".',
        )
        for text in unsupported:
            with self.subTest(text=text):
                self.assertIsNone(
                    closed_effect_program_template(
                        text,
                        compile_component=compile_component,
                    )
                )
                ir = self.compile(effect_program_record(text))
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

        self.assertIsNone(
            closed_effect_program_template(
                "Draw a card (and reveal it and create a Treasure token.",
                compile_component=compile_component,
            )
        )

        record = effect_program_record(
            "Draw two cards and create two Treasure tokens."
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
            "closed_effect_program_template",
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
        self.assertNotEqual("exact", mutated_ir.status)
        self.assertTrue(mutated_ir.material_residuals)
        self.assertEqual(ORACLE_COMPILER_VERSION, current.compiler_version)
        self.assertEqual(ORACLE_COMPILER_VERSION, mutated.compiler_version)
        self.assertNotEqual(current.semantic_hash, mutated.semantic_hash)
        self.assertNotEqual(current.fingerprint, mutated.fingerprint)


class TypedActivationResultTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='activated.sqlite3',
        sources=('bound-effect-program-cards.json', 'typed-activation-results.json'),
        deck_name='Activation results',
    )

    def activation(self, game, source):
        self.assert_closed(game, source)
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [a for a in rows if a["id"].startswith("activate:" + source.ref + ":")]
        return action

    def pay(self, game, source, **fields):
        action = self.activation(game, source)
        command = {"action_id": action["id"], "pay": "auto", **fields}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_incubation_follows_the_paid_zone_change(self):
        for index, name in enumerate(("Ichor Drinker", "Compleated Huntmaster")):
            with self.subTest(name=name):
                game = self.session(701710 + index)
                source = self.add(game.engine, name, zone="battlefield" if index else "graveyard")
                source.acquired_control_turn_count = -1
                other = self.add(game.engine, "Ornithopter")
                self.prepare(game, mana={"C": 1} if index else {"B": 1})
                self.checkpoint(game)
                self.pay(game, source, **({"cost_objects": [other.ref]} if index else {}))
                self.assertEqual("battlefield" if index else "exile", game.state.cards[source.object_id].zone)
                self.assertEqual("graveyard" if index else "battlefield", game.state.cards[other.object_id].zone)
                self.assertFalse(any(c.is_token for c in game.state.cards.values()))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                token, = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                self.assertEqual(("Incubator Token", {"+1/+1": 2 + index}), (token.active_face, token.counters))
                self.replay(game)

    def test_paid_counter_removal_draws_for_the_countered_spells_controller(self):
        game = self.session(701712)
        source = self.add(game.engine, "Glen Elendra Guardian")
        source.counters["-1/-1"] = 1
        spell = self.add(game.engine, "Sol Ring", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        game.state.players["B"].mana_pool.update({"C": 1})
        scenario.prepare_checkpoint(self, game, mana={"U": 1, "C": 1})
        self.cast_for(game, "B", spell)
        count = len(game.state.players["B"].zones["hand"])
        choice, = self.activation(game, source)["choice_schema"]["source_counter_payment"]["legal_values"]
        self.pay(game, source, source_counter_payment=choice, targets=[game.state.stack[-1].ref])
        self.assertFalse(game.state.cards[source.object_id].counters.get("-1/-1"))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertEqual(count + 1, len(game.state.players["B"].zones["hand"]))
        self.replay(game, load=True)

    def test_random_discard_commits_one_card_and_replays_the_same_selection(self):
        for index, name in enumerate(("Urborg Mindsucker", "Gwendlyn Di Corci")):
            with self.subTest(name=name):
                game = self.session(701714 + index)
                source = self.add(game.engine, name)
                source.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, game, mana={"B": 1})
                hand = set(game.state.players["B"].zones["hand"])
                self.pay(game, source, targets=["B"])
                self.assertEqual("battlefield" if index else "graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(hand, set(game.state.players["B"].zones["hand"]))
                self.assertIsNone(self.resolve(game))
                discarded, = hand - set(game.state.players["B"].zones["hand"])
                self.assertEqual("graveyard", game.state.cards[discarded].zone)
                self.replay(game, load=True)

    def test_tapped_merfolk_pay_before_source_untaps_and_gains_shroud(self):
        game = self.session(701716)
        source = self.add(game.engine, "Benthicore")
        source.tapped = True
        pair = [self.add(game.engine, "Merfolk of the Pearl Trident", ref=f"payer-{i}") for i in range(2)]
        scenario.prepare_checkpoint(self, game)
        self.pay(game, source, cost_cards=[c.ref for c in pair])
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in [source, *pair]))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.assertIn("shroud", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.replay(game, load=True)

    def test_exile_cost_precedes_bearer_selection(self):
        from quorune.ring_state import current_ring_state

        game = self.session(701717)
        source = self.add(game.engine, "Gollum's Bite", zone="graveyard")
        bearer = self.add(game.engine, "Grizzly Bears")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "B": 1})
        self.pay(game, source)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "objects": [bearer.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(bearer.object_id, current_ring_state(game.engine, "A").bearer.identity.object_id)
        self.replay(game, load=True)

class ActivatedSourceDamageTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='source-damage.sqlite3',
        sources=('bound-effect-program-cards.json', 'activated-source-damage-pairs.json'),
        deck_name='Source damage',
    )

    def test_stats_and_damage_have_separate_recipients_and_one_price(self):
        for index, (name, stats, life) in enumerate((
            ("Electric Eel", (3, 1), [39, 40, 40, 40]),
            ("Firedrinker Satyr", (3, 1), [39, 40, 40, 40]),
            ("Stormcloud Djinn", (5, 3), [39, 40, 40, 40]),
            ("Penregon Strongbull", (3, 4), [40, 39, 39, 39]),
        )):
            with self.subTest(name=name):
                game = self.session(608202010 + index)
                source = self.add(game.engine, name)
                self.assert_closed(game, source)
                payment = self.add(game.engine, "Sol Ring")
                scenario.prepare_checkpoint(self, game, mana={"R": 2})
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                ability, = [a for a in actions if a["id"].startswith("activate:" + source.ref + ":")]
                command = {"action_id": ability["id"], "pay": "auto"}
                if name == "Penregon Strongbull":
                    command["cost_objects"] = [payment.ref]
                accepted = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual("graveyard" if "cost_objects" in command else "battlefield",
                                 game.state.cards[payment.object_id].zone)
                self.assertEqual([40] * 4, [game.state.players[s].life for s in "ABCD"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(stats, tuple(game.engine._numeric_stat(source.object_id, key)
                                              for key in ("power", "toughness")))
                self.assertEqual(life, [game.state.players[s].life for s in "ABCD"])
                self.replay(game)

    def test_activated_damage_requires_a_current_ground_attacker(self):
        game = self.session(608202015)
        for number in range(2):
            self.add(game.engine, "Island", ref=f"island-{number}")
        source = self.add(game.engine, "Marjhan")
        bear = self.add(game.engine, "Grizzly Bears")
        flyer = self.add(game.engine, "Stormcloud Djinn")
        bear.acquired_control_turn_count = flyer.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(bear, "B"), (flyer, "B")])
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = [a for a in actions if a["id"].startswith("activate:" + source.ref + ":")]
        command = {"action_id": ability["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**command, "targets": [flyer.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", {**command, "targets": [bear.ref]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(7, game.engine._numeric_stat(source.object_id, "power"))
        self.assertEqual(1, game.state.cards[bear.object_id].marked_damage)
        self.replay(game, load=True)


class ActivatedLandwalkDamageTests(InheritedNativeFixture, unittest.TestCase):
    # CR 702.14c and 509.1h. Landwalk restricts declarations, never an existing block.
    # CR 113.7a and 400.7. A new incarnation cannot inherit the original ability's grant.
    CREATURES = (("Wormwood Dryad", 1, 3), ("Wormwood Treefolk", 2, 4))
    MODES = (("G", "Forest", "Forestwalk"), ("B", "Swamp", "Swampwalk"))
    CARDS = (
        {
            "oracle_id": "277bd0c7-2400-4c94-ba82-4c9472badb60",
            "name": "Wormwood Dryad",
            "mana_cost": "{2}{G}",
            "type_line": "Creature \u2014 Dryad",
            "oracle_text": (
                "{G}: This creature gains forestwalk until end of turn and deals 1 damage to you."
                " (It can't be blocked as long as defending player controls a Forest.)\n"
                "{B}: This creature gains swampwalk until end of turn and deals 1 damage to you."
                " (It can't be blocked as long as defending player controls a Swamp.)"
            ),
            "power": "3",
            "toughness": "1",
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "2006-10-06",
            "colors": ["G"],
            "color_identity": ["B", "G"],
            "keywords": [],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal", "modern": "legal",
                "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "legal",
                "paupercommander": "legal", "penny": "legal", "pioneer": "not_legal", "predh": "legal",
                "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
                "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
            },
            "faces": [],
            "cmc": 3.0,
        },
        {
            "oracle_id": "2a014ef1-0450-4485-8a8c-8210a985be4c",
            "name": "Wormwood Treefolk",
            "mana_cost": "{3}{G}{G}",
            "type_line": "Creature \u2014 Treefolk",
            "oracle_text": (
                "{G}{G}: This creature gains forestwalk until end of turn and deals 2 damage to you."
                " (It can't be blocked as long as defending player controls a Forest.)\n"
                "{B}{B}: This creature gains swampwalk until end of turn and deals 2 damage to you."
                " (It can't be blocked as long as defending player controls a Swamp.)"
            ),
            "power": "4",
            "toughness": "4",
            "loyalty": None,
            "defense": None,
            "layout": "normal",
            "released_at": "1994-08-01",
            "colors": ["G"],
            "color_identity": ["B", "G"],
            "keywords": [],
            "produced_mana": [],
            "legalities": {
                "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
                "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
                "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal", "modern": "not_legal",
                "oathbreaker": "legal", "oldschool": "legal", "pauper": "not_legal",
                "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "not_legal",
                "predh": "legal", "premodern": "not_legal", "standard": "not_legal",
                "standardbrawl": "not_legal", "timeless": "not_legal", "tlr": "not_legal",
                "vintage": "legal",
            },
            "faces": [],
            "cmc": 5.0,
        },
    )

    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        source = folder / "activated-landwalk.json"
        source.write_text(json.dumps({
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": cls.CARDS,
            "rulings": [{
                "oracle_id": "2a014ef1-0450-4485-8a8c-8210a985be4c",
                "published_at": "2009-10-01", "source": "wotc",
                "comment": (
                    "Causing Wormwood Treefolk to gain forestwalk or swampwalk is useful only during the "
                    "declare attackers step or earlier. Once it becomes blocked, giving it a landwalk "
                    "ability won't change that."
                ),
            }],
        }), encoding="utf-8")
        path = folder / "activated-landwalk.sqlite3"
        build_fixture_database([
            source,
            write_fixture_card_subset(fixtures, folder, "bound-effect-program-cards.json",
                                      {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body", "Forest"}),
            write_fixture_card_subset(fixtures, folder, "public-history-query-cards.json",
                                      {"Swamp", "Island", "Cloudshift", "Unsummon"}),
        ], path)
        native_fixture.finish_bound_native_database(cls, path, deck_name="Activated landwalk")

    def test_two_printed_prices_bind_one_source_grant_and_controller_damage(self):
        from dataclasses import replace

        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name, amount, _ in self.CREATURES:
            record = self.db.lookup(name, fuzzy=False)
            ir = compile_oracle_card(record, **options)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            self.assertFalse(ir.material_residuals)
            for node, line, (color, _, keyword) in zip(
                ir.faces[0].nodes, record.oracle_text.splitlines(), self.MODES, strict=True,
            ):
                with self.subTest(name=name, color=color):
                    self.assertEqual("activated_ability", node.kind)
                    self.assertEqual(CLOSED_EFFECT_PROGRAM_TEMPLATE_ID, node.template_id)
                    self.assertEqual(line, record.oracle_text[node.span.start:node.span.end])
                    self.assertEqual({color: amount}, {k: v for k, v in node.cost["mana"].items() if v})
                    self.assertFalse(node.cost["tap_source"])
                    self.assertIsNone(node.target_schema)
                    grant, damage = node.effects
                    self.assertEqual("apply_source_characteristics_until_end_of_turn", grant["op"])
                    self.assertEqual("$source.zone_object", grant["card"])
                    self.assertEqual([keyword], grant["keywords"])
                    self.assertEqual({"op": "damage", "source": "$source", "target": "$controller",
                                      "amount": amount}, damage)
                    self.assertLessEqual({
                        CLOSED_EFFECT_PROGRAM_CAPABILITY, "combat.block.landwalk.basic_type",
                        "damage.source.stack_current_or_lki", "damage.result.player_life",
                    }, set(node.capability_dependencies))
            for original, changed in (
                ("forestwalk", "legendary desertwalk"),
                ("and deals", "and may deal"),
                ("damage to you.", "damage to you for each Forest you control."),
            ):
                with self.subTest(name=name, changed=changed):
                    text = record.oracle_text.replace(original, changed, 1)
                    rejected = compile_oracle_card(replace(record, oracle_text=text), **options)
                    self.assertNotEqual("exact", rejected.status)
                    self.assertTrue(rejected.material_residuals)

    def test_shared_subject_requires_a_creature_and_two_independent_clauses(self):
        compile_component = partial(
            _reviewed_atomic_effect_template, card_name="Example",
            source_is_permanent=True, source_card_types=("creature",),
        )
        grant = "This creature gains islandwalk until end of turn"
        damage = "deals 3 damage to you."
        program = closed_effect_program_template(f"{grant} and {damage}", compile_component=compile_component)
        self.assertIsNotNone(program)
        self.assertEqual(["Islandwalk"], program.effects[0]["keywords"])
        self.assertEqual(3, program.effects[1]["amount"])
        for text in (
            f"{grant}. {damage}",
            f"{grant}, then {damage}",
            f"{grant} and deals 3 damage to target opponent.",
            f"Target creature gains islandwalk until end of turn and {damage}",
        ):
            with self.subTest(text=text):
                self.assertIsNone(closed_effect_program_template(text, compile_component=compile_component))

    def activate(self, game, source, color, lands):
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in rows if row["id"].startswith("activate:" + source.ref + ":")
                  and row["cost_summary"]["m"] == {color: len(lands)}]
        command = {"action_id": offer["id"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            **command, "pay": "manual", "payment": {color: len(lands) - 1},
        })
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))
        self.assertEqual(40, game.state.players["A"].life)
        self.assertEqual(1, len(game.state.stack))

    def assert_damage(self, game, incarnation, amount):
        damage, = (fact for fact in game.state.turn_history.events if fact.kind == "player_damaged")
        self.assertEqual((incarnation, "A", "A", amount),
                         (damage.object_incarnation, damage.actor, damage.target, damage.amount))
        self.assertNotIn("history:combat", damage.types)
        self.assertEqual([40 - amount, 40, 40, 40], [game.state.players[s].life for s in "ABCD"])

    def assert_private_replay(self, game):
        private = game.state.cards[game.state.players["D"].zones["hand"][0]].ref
        expected = authoritative_state_hash(game.state)
        resumed = self.replay(game, load=True)
        self.assertEqual(expected, authoritative_state_hash(resumed.state))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(private, json.dumps(resumed.packet(viewer, full=True)))

    def stage_source(self, game, name, land, amount):
        source = self.add(game.engine, name)
        source.acquired_control_turn_count = -1
        lands = [self.add(game.engine, land, ref=f"activation-land-{i}") for i in range(amount)]
        return source, lands

    def test_both_walks_restrict_only_matching_blocks_and_expire_at_cleanup(self):
        for index, (name, amount, power) in enumerate(self.CREATURES):
            for mode, (color, land, keyword) in enumerate(self.MODES):
                for matching in (False, True):
                    with self.subTest(name=name, land=land, matching=matching):
                        game = self.session(608203100 + index * 4 + mode * 2 + matching)
                        source, lands = self.stage_source(game, name, land, amount)
                        ordinary = self.add(game.engine, "Generic Bound Body", ref="ordinary")
                        ordinary.acquired_control_turn_count = -1
                        blocker = self.add(game.engine, "Generic Bound Body", seat="B", ref="blocker")
                        self.add(game.engine, land if matching else "Island", seat="B", ref="defending-land")
                        scenario.prepare_checkpoint(self, game, source)
                        self.attack(game, [(source, "B"), (ordinary, "B")])
                        self.activate(game, source, color, lands)
                        self.assertIsNone(self.resolve(game))
                        self.assert_damage(game, source.logical_object_id, amount)
                        current = game.state.cards[source.object_id]
                        self.assertIn(keyword.casefold(), game.engine._combat_keywords(current))
                        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                        blocks = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
                        self.assertIn(ordinary.ref, blocks[blocker.ref])
                        self.assertEqual(not matching, source.ref in blocks[blocker.ref])
                        command = {"action_id": "block", "blocks": {blocker.ref: source.ref}}
                        if matching:
                            assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                            command = {"action_id": "block", "blocks": {blocker.ref: ordinary.ref}}
                        scenario.accepted_action(self, game.act, "pilot:B", command)
                        self.until(game, lambda s: s.state.active_player == "B")
                        self.assertEqual(40 - (power if matching else 2), game.state.players["B"].life)
                        if matching:
                            current = game.state.cards[source.object_id]
                            self.assertEqual("battlefield", current.zone)
                            self.assertNotIn(keyword.casefold(), game.engine._combat_keywords(current))
                        self.assert_private_replay(game)

    def test_gaining_landwalk_after_blockers_does_not_undo_the_block(self):
        for index, (color, land, keyword) in enumerate(self.MODES):
            with self.subTest(land=land):
                game = self.session(608203120 + index)
                source, lands = self.stage_source(game, "Wormwood Treefolk", land, 2)
                self.add(game.engine, land, seat="B", ref="defending-land")
                blocker = self.add(game.engine, "Generic Bound Body", seat="B")
                scenario.prepare_checkpoint(self, game, source)
                self.attack(game, [(source, "B")])
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "block", "blocks": {blocker.ref: source.ref},
                })
                self.activate(game, source, color, lands)
                self.assertIsNone(self.resolve(game))
                self.assert_damage(game, source.logical_object_id, 2)
                self.assertIn(keyword.casefold(), game.engine._combat_keywords(game.state.cards[source.object_id]))
                self.assertEqual([blocker.object_id], game.state.combat.blockers[source.object_id])
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                self.assertEqual(40, game.state.players["B"].life)
                self.assertEqual(4, game.state.cards[blocker.object_id].marked_damage)
                self.assert_private_replay(game)

    def test_departure_and_blink_leave_damage_with_the_original_source(self):
        for index, (name, amount, _) in enumerate(self.CREATURES):
            for mode, (color, land, keyword) in enumerate(self.MODES):
                blink = mode == 1
                with self.subTest(name=name, blink=blink):
                    game = self.session(608203130 + index * 2 + mode)
                    source, lands = self.stage_source(game, name, land, amount)
                    original = source.logical_object_id
                    actor = "A" if blink else "B"
                    response = self.add(game.engine, "Cloudshift" if blink else "Unsummon", seat=actor, zone="hand")
                    self.add(game.engine, "Generic Bound Plains" if blink else "Island", seat=actor)
                    scenario.prepare_checkpoint(self, game, source, response)
                    self.activate(game, source, color, lands)
                    self.cast(game, actor, response, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual(1, len(game.state.stack))
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    current = game.state.cards[source.object_id]
                    self.assertEqual("battlefield" if blink else "hand", current.zone)
                    self.assertNotEqual(original, current.logical_object_id)
                    if blink:
                        self.assertNotIn(keyword.casefold(), game.engine._combat_keywords(current))
                    self.assert_damage(game, original, amount)
                    self.assert_private_replay(game)


class OrderedControllerDrawDiscardTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='ordered-draw-discard.sqlite3',
        sources=('bound-effect-program-cards.json', 'spell-draw-discard-life.json'),
        deck_name='Ordered draw and discard',
    )

    def test_closed_draw_discard_life_sequence_has_three_independent_scopes(self):
        text = "You draw two cards and each opponent discards two cards. Each player loses 2 life."
        program = closed_effect_program_template(text, compile_component=partial(
            _reviewed_atomic_effect_template, card_name="Witness"))
        self.assertEqual((1, 1, 1), program.component_effect_counts)
        draw, discard, life = program.effects
        self.assertEqual(("$controller", 2), (draw["player"], draw["count"]))
        self.assertEqual(("opponents", 2, True), (discard["players"], discard["count"], discard["hidden"]))
        self.assertEqual(("lose_life", "all_active_players", 2), (life["op"], life["scope"], life["amount"]))
        for changed in (text.replace("two cards.", "two cards at random."),
                        text.replace("Each player", "If you do, each player")):
            self.assertIsNone(closed_effect_program_template(changed, compile_component=partial(
                _reviewed_atomic_effect_template, card_name="Witness")))

    def test_actual_private_choices_follow_draw_and_precede_simultaneous_discard_then_life_loss(self):
        # Pinned Bad Deal rulings and CR 101.4, 608.2c. Earlier choices stay sealed.
        game = self.session(608201000)
        source = self.add(game.engine, "Bad Deal", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 4, "B": 2})
        self.cast_for(game, "A", source)
        hands = {seat: list(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        self.assertEqual("choice.apnap", self.resolve(game).kind)
        self.assertEqual(len(hands["A"]) + 2, len(game.state.players["A"].zones["hand"]))
        for seat in "BCD":
            pending = game.state.pending_decision
            self.assertEqual([seat], pending.actors)
            self.assertEqual(2, pending.payload_by_actor[seat]["count"])
            self.assertEqual([40] * 4, [game.state.players[p].life for p in "ABCD"])
            for opponent in "BCD":
                self.assertEqual(hands[opponent], game.state.players[opponent].zones["hand"])
            refs = [game.state.cards[oid].ref for oid in hands[seat][:2]]
            command = {"action_id": "choose", "cards": refs}
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            if seat == "C":
                packet = json.dumps(game.packet("pilot:C", full=True))
                for oid in hands["B"][:2]:
                    self.assertNotIn(game.state.cards[oid].ref, packet)
                game = self.replay(game, load=True)
            result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        self.assertIsNone(self.resolve(game))
        for seat in "BCD":
            self.assertCountEqual(hands[seat][2:], game.state.players[seat].zones["hand"])
            self.assertTrue(set(hands[seat][:2]) <= set(game.state.players[seat].zones["graveyard"]))
        self.assertEqual([38] * 4, [game.state.players[p].life for p in "ABCD"])
        self.replay(game, load=True)


class ClosedEffectProgramRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def session_with_card(self, card_name: str, *, players: int, seed: int):
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, players=players, seed=seed,
            reset_mode="base", card_override=card_name,
        )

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
            for program in engine.semantics.programs_for_oracle(source.oracle_id)
            if program.provenance.get("template_id")
            == CLOSED_EFFECT_PROGRAM_TEMPLATE_ID
        )

    @staticmethod
    def stage_spell(session, source, program, *, targets=()):
        engine = session.engine
        engine._remove_from_zone(source)
        engine._reset_zone_change(source, "stack")
        source.zone = "stack"
        source.controller = "A"
        engine.state.stack.append(
            StackItem(
                stack_id=f"stack:{source.ref}",
                ref=f"S-{source.ref}",
                kind="spell",
                controller="A",
                label=source.printed_name,
                card_object_id=source.object_id,
                source_object_id=source.object_id,
                semantic_key=program.key,
                targets=list(targets),
                default_destination="graveyard",
                visibility=list(engine.seats),
                context={"targets_chosen_at_creation": True},
            )
        )
        start_precombat_main(engine)
        engine.state.pending_decision = None
        engine.permissions.invalidate_current()
        engine._grant_priority("A")
        engine.state.pending_decision = None
        engine.permissions.invalidate_current()
        engine._issue_priority("A")
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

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

    def test_private_scry_suspends_draw_and_life_then_replays(self):
        session = self.session_with_card(
            "Demon's Due",
            players=4,
            seed=481201,
        )
        engine = session.engine
        source = self.card(engine, owner="A", name="Demon's Due")
        program = self.program(engine, source)
        self.assertEqual(
            ("scry", "draw", "lose_life"),
            tuple(effect["op"] for effect in program.effects),
        )
        engine.state.players["A"].life = 30
        self.stage_spell(session, source, program)
        hand_before = len(engine.state.players["A"].zones["hand"])
        expected = tuple(
            engine.state.cards[object_id].ref
            for object_id in reversed(
                engine.state.players["A"].zones["library"][-2:]
            )
        )

        self.pass_until_choice_or_empty(session)

        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        self.assertEqual(hand_before, len(engine.state.players["A"].zones["hand"]))
        self.assertEqual(30, engine.state.players["A"].life)
        own_packet = json.dumps(session.packet("pilot:A", full=True))
        self.assertTrue(all(reference in own_packet for reference in expected))
        for seat in "BCD":
            packet = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertTrue(all(reference not in packet for reference in expected))

        before_invalid = authoritative_state_hash(engine.state)
        rejected = scenario.rejected_action_without_message(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": [expected[0]], "bottom": []},
            },
        )
        self.assertEqual(before_invalid, authoritative_state_hash(engine.state))

        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": list(expected), "bottom": []},
            },
        )
        self.pass_until_choice_or_empty(session)
        self.assertEqual(
            hand_before + 2,
            len(engine.state.players["A"].zones["hand"]),
        )
        self.assertEqual(28, engine.state.players["A"].life)
        self.assertEqual(
            "graveyard",
            engine.state.cards[source.object_id].zone,
        )
        self.assert_replays(session, "closed-effect-private-scry")

    def test_target_characteristics_commit_before_private_scry(self):
        session = self.session_with_card(
            "Coming In Hot",
            players=2,
            seed=481202,
        )
        engine = session.engine
        source = self.card(engine, owner="A", name="Coming In Hot")
        target = self.creature(engine, owner="A")
        engine.move_card(target.object_id, "battlefield", controller="A", log=False)
        before_power = engine._numeric_stat(target.object_id, "power")
        program = self.program(engine, source)
        self.stage_spell(session, source, program, targets=(target.ref,))

        self.pass_until_choice_or_empty(session)

        self.assertEqual("semantic.choice", engine.state.pending_decision.kind)
        self.assertEqual(
            before_power + 1,
            engine._numeric_stat(target.object_id, "power"),
        )
        self.assertIn("first strike", engine._combat_keywords(target))
        self.assertEqual(2, len(engine.state.continuous_effects))
        expected = engine.state.cards[
            engine.state.players["A"].zones["library"][-1]
        ].ref
        accepted = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "choose",
                "cards": {"top": [expected], "bottom": []},
            },
        )
        self.pass_until_choice_or_empty(session)
        self.assertEqual("graveyard", source.zone)

    def test_stale_target_fizzles_every_three_component_effect(self):
        session = self.session_with_card(
            "Shamble Back",
            players=2,
            seed=481203,
        )
        engine = session.engine
        source = self.card(engine, owner="A", name="Shamble Back")
        target = self.creature(engine, owner="B")
        engine.move_card(target.object_id, "graveyard", log=False)
        program = self.program(engine, source)
        self.assertEqual(
            ("exile_public_graveyard_card", "create_token", "life"),
            tuple(effect["op"] for effect in program.effects),
        )
        stale_ref = target.ref
        engine._remove_from_zone(target)
        engine._reset_zone_change(target, "hand")
        target.zone = "hand"
        target.controller = target.owner
        engine.state.players[target.owner].zones["hand"].append(
            target.object_id
        )
        self.stage_spell(session, source, program, targets=(stale_ref,))
        engine.state.players["A"].life = 30
        token_count = sum(card.is_token for card in engine.state.cards.values())

        self.pass_until_choice_or_empty(session)

        self.assertEqual(30, engine.state.players["A"].life)
        self.assertEqual(
            token_count,
            sum(card.is_token for card in engine.state.cards.values()),
        )
        self.assertEqual("hand", target.zone)
        self.assertEqual("graveyard", source.zone)


if __name__ == "__main__":
    unittest.main()
