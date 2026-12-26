from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from common import minimal_card_record
from quorune.ability_fragments import (
    PartnerWithSpec,
    ability_fragment_from_dict,
)
from quorune.carddb import CardDatabase
from quorune.commander import initial_commander_state
from quorune.commander_pairing import (
    COMMANDER_PAIRING_TEMPLATE_ID,
    PRINTED_COMMANDER_ELIGIBILITY_CAPABILITY,
    PRINTED_COMMANDER_ELIGIBILITY_TEMPLATE,
    PARTNER_WITH_SEARCH_CAPABILITY_ID,
    PARTNER_WITH_SEARCH_MECHANIC_ID,
    PARTNER_WITH_SEARCH_TEMPLATE_ID,
    CommanderPairingDeclaration,
    PAIRING_CAPABILITY_BY_KIND,
    PartnerReference,
    partner_effect_matches,
    printed_partner_effect_matches,
    CommanderPairingError,
    CommanderPairingKind,
    commander_pairing_declaration,
    validate_commander_pair,
)
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import GameConfig, GameState
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card, register_generated_programs
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.rules.library_search_capability_shapes import (
    partner_with_search_node_capabilities,
)
from quorune.rules.spell_cast_events import SpellCastEvent
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from engine_advance_support import (
    clear_engine_priority,
    reset_session_checkpoint_and_logs,
    set_phase_step,
    start_precombat_main,
)


PAIRING_FIXTURE = ROOT / "tests" / "fixtures" / "commander-pairing-cards.json"


def pairing_deck(first: str, second: str) -> DeckDefinition:
    return DeckDefinition(
        name=f"{first} and {second}",
        entries=[
            DeckEntry(first, board="commander"),
            DeckEntry(second, board="commander"),
        ],
        commanders=[first, second],
    )


class CommanderPairingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "commander-pairing.sqlite3"
        build_fixture_database([PAIRING_FIXTURE,ROOT/'tests/fixtures/batched-public-assurance-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown()

    def registry_for(self, *names: str) -> SemanticRegistry:
        registry = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db,
            registry,
            [self.db.lookup(name) for name in names],
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_capability_declarations=True,
        )
        return registry

    @staticmethod
    def _single_commander_deck(main_name: str) -> DeckDefinition:
        return DeckDefinition(
            name=f"Partner with search {main_name}",
            entries=[
                DeckEntry("Thrasios, Triton Hero", board="commander"),
                DeckEntry(main_name, quantity=8),
            ],
            commanders=["Thrasios, Triton Hero"],
        )

    def partner_search_session(self, seed: int) -> CommanderSession:
        session = CommanderSession.create(
            self.db,
            {
                "A": self._single_commander_deck("Named Partner Alpha"),
                "B": self._single_commander_deck("Named Partner Beta"),
                "C": self._single_commander_deck("Named Partner Alpha"),
                "D": self._single_commander_deck("Named Partner Beta"),
            },
            first_player="A",
            seed=seed,
            config=GameConfig(seed=seed, auto_pass_empty_priority=False),
        )
        while (
            session.state.pending_decision is not None
            and session.state.pending_decision.kind == "mulligan.declare"
        ):
            for principal in tuple(session.pending_principals()):
                result = scenario.accepted_action(self, session.act, principal, {"a": "keep"})
        clear_engine_priority(session.engine, clear_passes=True)
        return session

    def partner_draw_session(self, seed: int) -> CommanderSession:
        deck = DeckDefinition(
            name="Partner with draw interaction",
            entries=[
                DeckEntry("Named Partner Alpha", board="commander"),
                DeckEntry("Named Partner Beta", board="commander"),
                DeckEntry("Thrasios, Triton Hero", quantity=10),
            ],
            commanders=["Named Partner Alpha", "Named Partner Beta"],
        )
        session = CommanderSession.create(
            self.db,
            {seat: deck for seat in "ABCD"},
            first_player="A",
            seed=seed,
            config=GameConfig(seed=seed, auto_pass_empty_priority=False),
        )
        while (
            session.state.pending_decision is not None
            and session.state.pending_decision.kind == "mulligan.declare"
        ):
            for principal in tuple(session.pending_principals()):
                result = scenario.accepted_action(self, session.act, principal, {"a": "keep"})
        engine = session.engine
        clear_engine_priority(engine, clear_passes=True)
        source = self._owned_card(session, "A", "Named Partner Alpha")
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            tapped=False,
            log=False,
        )
        engine.state.players["A"].turns_begun = 1
        source.acquired_control_turn_count = 0
        engine.state.players["A"].mana_pool["C"] = 3
        start_precombat_main(engine)
        engine._grant_priority("A")
        engine.pump()
        return session

    @staticmethod
    def _owned_card(
        session: CommanderSession,
        seat: str,
        name: str,
        *,
        zone: str | None = None,
    ):
        return next(
            card
            for card in session.state.cards.values()
            if card.owner == seat
            and card.printed_name == name
            and (zone is None or card.zone == zone)
        )

    def _begin_partner_search(
        self,
        session: CommanderSession,
        *,
        target_seat: str = "B",
    ):
        engine = session.engine
        source = self._owned_card(session, "A", "Named Partner Alpha")
        partner = self._owned_card(
            session,
            target_seat,
            "Named Partner Beta",
            zone="library",
        )
        start_precombat_main(engine)
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
        )
        self.assertEqual(1, len(engine.state.pending_trigger_batches))
        batch = engine.state.pending_trigger_batches[0]
        self.assertEqual(("A", "B", "C", "D"), batch.apnap_order)
        self.assertEqual(
            [PARTNER_WITH_SEARCH_TEMPLATE_ID],
            [
                engine.semantics.get(item["semantic_key"]).provenance[
                    "template_id"
                ]
                for item in batch.items
            ],
        )
        engine._stabilize()
        self.assertEqual("semantic.target", engine.state.pending_decision.kind)
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        selected = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": "choose", "targets": [target_seat]},
        )
        for seat in "ABCD":
            passed = scenario.accepted_action(self, session.act,
                f"pilot:{seat}",
                {"action_id": "pass"},
            )
        self.assertEqual("semantic.search", engine.state.pending_decision.kind)
        return source, partner


    @staticmethod
    def printed_commander_deck(name: str) -> DeckDefinition:
        return DeckDefinition(
            name=f"Harbor setup with {name}",
            entries=[DeckEntry(name, board="commander"), DeckEntry("Harbor Reach", quantity=99)],
            commanders=[name],
        )

    def test_public_reservation_and_shuffle(self):
        names = ("Thrasios, Triton Hero", "Tymna the Weaver")
        registry = self.registry_for(*names)
        rest = ("Wilson, Refined Grizzly", "Flaming Fist", "Zellix, Sanity Flayer",
                "Toothy, Imaginary Friend", "Harbor Archivist", "Harbor Reach",
                "Harbor Curator, Tidekeeper", "Rose Tyler")

        def setup(seats, seed):
            deck = pairing_deck(*names)
            deck.entries[1].board = "mainboard"
            deck.entries.extend(DeckEntry(name) for name in rest)
            import quorune.commander as setup_owner
            register = setup_owner._register_commander_deck
            shuffle = setup_owner.random.Random.shuffle
            trace = []

            def registered(*args, **kwargs):
                result = register(*args, **kwargs)
                trace.append("registered")
                return result

            def shuffled(rng, cards):
                trace.append("shuffle")
                return shuffle(rng, cards)

            with patch.object(setup_owner, "_register_commander_deck", registered), patch.object(
                    setup_owner.random.Random, "shuffle", shuffled):
                state = initial_commander_state(
                    self.db, dict.fromkeys(seats, deck), semantics=registry,
                    config=GameConfig(seed=seed, semantic_policy="trusted_only"))
            self.assertEqual(["registered"] * len(seats) + ["shuffle"] * len(seats), trace)
            orders = {}
            occupied = []
            for seat in seats:
                zones = state.players[seat].zones
                command = zones["command"]
                library = zones["library"]
                occupied.extend(key for zone in zones.values() for key in zone)
                self.assertEqual(2, len(command))
                for i, key in enumerate(command, 1):
                    card = state.cards[key]
                    self.assertEqual((seat, "command", names[i - 1], f"{seat}{i:02d}"),
                                     (card.owner, card.zone, card.printed_name, card.ref))
                    self.assertTrue(card.is_commander)
                    self.assertEqual(f"commander:{seat}:{i}", card.commander_designation_id)
                    self.assertCountEqual(seats, card.known_to)
                    self.assertCountEqual(seats, card.revealed_to)
                cards = [state.cards[key] for key in library]
                self.assertCountEqual(rest, [card.printed_name for card in cards])
                for card in cards:
                    self.assertEqual((seat, "library"), (card.owner, card.zone))
                    self.assertFalse(card.is_commander)
                    self.assertIsNone(card.commander_designation_id)
                    self.assertEqual([], card.known_to)
                    self.assertEqual([], card.revealed_to)
                orders[seat] = tuple(card.printed_name for card in cards)
            self.assertEqual(len(seats) * (2 + len(rest)), len(state.cards))
            self.assertCountEqual(list(state.cards), occupied)
            return orders

        for seats in ("AB", "ABCD"):
            with self.subTest(players=len(seats)):
                first = setup(seats, 903061)
                self.assertEqual(first, setup(seats, 903061))
                other = setup(seats, 903062)
                for seat in seats:
                    self.assertNotEqual(first[seat], rest)
                    self.assertNotEqual(first[seat], other[seat])
                self.assertEqual(len(seats), len(set(first.values())))

    def test_printed_commander_permission_requires_exact_printed_source(self):
        from quorune.carddb import CardRecord

        source = minimal_card_record(
            oracle_id="ae7513fb-e5c1-4279-86dc-000000002311",
            name="Harbor Curator, Tidekeeper",
            mana_cost="{2}",
            mana_value=2,
            type_line="Legendary Planeswalker — Curator",
            oracle_text="",
            loyalty="3",
            released_at="2026-08-07",
        )

        def declarations(text: str):
            ir = compile_oracle_card(
                replace(source, oracle_text=text),
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
            return [
                node for face in ir.faces for node in face.nodes
                if node.template_id == PRINTED_COMMANDER_ELIGIBILITY_TEMPLATE
            ]

        for subject in (source.name, "Harbor Curator", "This card", "This planeswalker"):
            with self.subTest(subject=subject):
                text = f"{subject} can be your commander."
                nodes = declarations(text)
                self.assertEqual(len(nodes), 1)
                node = nodes[0]
                self.assertTrue(node.exact)
                self.assertEqual((node.kind, node.event, node.active_zone), ("static_ability", "game.setup", "all"))
                self.assertEqual(node.capability_dependencies, (PRINTED_COMMANDER_ELIGIBILITY_CAPABILITY,))
                self.assertEqual(text[node.span.start:node.span.end], node.text)

        for text in (
            "Harbor Archivist can be your commander.",
            "This creature can be your commander.",
            "Harbor Curator can be your commander if you are the starting player.",
            "Harbor Curator can be your commander. You gain 1 life.",
        ):
            with self.subTest(text=text):
                self.assertEqual(declarations(text), [])

    def test_printed_commander_permission_opens_trusted_multiplayer_and_replays(self):
        name = "Harbor Curator, Tidekeeper"
        deck = self.printed_commander_deck(name)
        session = CommanderSession.create(
            self.db,
            {seat: deck for seat in "ABCD"},
            first_player="A",
            seed=903_003_01,
            config=GameConfig(semantic_policy="trusted_only", auto_pass_empty_priority=False),
        )
        oracle_id = self.db.lookup(name).oracle_id
        self.assertEqual(session.state.commander_oracle_ids, {seat: [oracle_id] for seat in "ABCD"})
        public_ids = set()
        for seat, player in session.state.players.items():
            self.assertEqual(len(player.zones["command"]), 1)
            card = session.state.cards[player.zones["command"][0]]
            self.assertEqual((card.owner, card.zone), (seat, "command"))
            self.assertTrue(card.is_commander)
            self.assertCountEqual(card.revealed_to, "ABCD")
            public_ids.add(card.commander_designation_id)
        self.assertNotIn(None, public_ids)
        self.assertEqual(len(public_ids), 4)
        for principal in tuple(session.pending_principals()):
            action = scenario.accepted_action(self, session.act, principal, {"a": "keep"})
        expected_hash = authoritative_state_hash(session.state)
        replay = assert_saved_fixture_replay(self, session, "printed-commander-setup")
        self.assertEqual(replay["final_state_hash"], expected_hash)

    def test_trusted_solo_commander_preserves_ordinary_printed_types(self):
        names = ("Named Partner Alpha", "Harbor Carrier", "Harbor Relay")
        for name in names:
            with self.subTest(name=name):
                deck = self.printed_commander_deck(name)
                state = initial_commander_state(
                    self.db, {"A": deck, "B": deck},
                    config=GameConfig(semantic_policy="trusted_only"),
                )
                self.assertEqual(state.commander_oracle_ids["A"], [self.db.lookup(name).oracle_id])
        for name in ("Harbor Archivist", "Harbor Beacon", "Harbor Reach"):
            with self.subTest(ineligible=name):
                deck = self.printed_commander_deck(name)
                with self.assertRaisesRegex(ValueError, "lacks supported eligibility"):
                    initial_commander_state(
                        self.db, {"A": deck, "B": deck},
                        config=GameConfig(semantic_policy="trusted_only"),
                    )

    def test_printed_commander_program_missing_stale_or_paired_fails_closed(self):
        from quorune.carddb import Ruling

        name = "Harbor Curator, Tidekeeper"
        deck = self.printed_commander_deck(name)
        registry = self.registry_for(name)
        oracle_id = self.db.lookup(name).oracle_id
        program, = registry.programs_for_oracle(oracle_id, event="game.setup")

        def setup(semantics):
            return initial_commander_state(
                self.db, {"A": deck, "B": deck},
                config=GameConfig(semantic_policy="trusted_only"),
                semantics=semantics,
            )

        self.assertEqual(setup(registry).commander_oracle_ids["A"], [oracle_id])
        with patch.object(
            self.db, "rulings", return_value=[Ruling(oracle_id, "2026-08-08", "fixture", "Revised.")]
        ):
            with self.assertRaisesRegex(ValueError, "lacks supported eligibility"):
                setup(registry)
        with self.assertRaises(CommanderPairingError):
            validate_commander_pair(
                self.db, registry, (self.db.lookup(name), self.db.lookup("Named Partner Alpha"))
            )
        registry.remove(program.key)
        with self.assertRaisesRegex(ValueError, "lacks supported eligibility"):
            setup(registry)

        # Compatibility sessions can still construct fixtures without a canonical catalog.
        result = initial_commander_state(self.db, {"A": deck, "B": deck}, semantics=registry)
        self.assertEqual(result.commander_oracle_ids["A"], [oracle_id])

    def test_partner_effect_matrix_is_distinct_from_pair_permission(self):
        kind = CommanderPairingKind
        generic = (
            kind.PARTNER, kind.PARTNER_WITH, kind.PARTNER_CHARACTER_SELECT,
            kind.PARTNER_FATHER_AND_SON, kind.PARTNER_FRIENDS_FOREVER,
            kind.PARTNER_SURVIVORS,
        )
        for actual in kind:
            declaration = CommanderPairingDeclaration(
                actual, PAIRING_CAPABILITY_BY_KIND[actual], "fixture",
                "Named Partner Beta" if actual is kind.PARTNER_WITH else None,
            )
            with self.subTest(actual=actual):
                self.assertEqual(
                    actual in generic, partner_effect_matches(PartnerReference(), declaration)
                )
                for requested in kind:
                    self.assertEqual(
                        actual is requested,
                        partner_effect_matches(PartnerReference(requested), declaration),
                        requested,
                    )
        names = ("Thrasios, Triton Hero", "Bjorna, Nightfall Alchemist")
        registry = self.registry_for(*names)
        cards = tuple(self.db.lookup(name) for name in names)
        for card in cards:
            self.assertTrue(printed_partner_effect_matches(
                self.db, registry, card, PartnerReference()
            ))
        with self.assertRaises(CommanderPairingError):
            validate_commander_pair(self.db, registry, cards)
        for card in reversed(cards):
            self.assertTrue(printed_partner_effect_matches(
                self.db, registry, card, PartnerReference()
            ))

    def test_partner_effect_with_name_and_missing_authority(self):
        kind = CommanderPairingKind.PARTNER_WITH
        names = ("Named Partner Alpha", "Named Partner Beta")
        registry = self.registry_for(*names)
        card = self.db.lookup(names[0])
        reference = PartnerReference(kind, names[1].lower())
        self.assertTrue(printed_partner_effect_matches(self.db, registry, card, reference))
        self.assertFalse(printed_partner_effect_matches(self.db, None, card, reference))
        self.assertFalse(printed_partner_effect_matches(
            self.db, registry, card, PartnerReference(kind, names[0])
        ))
        self.assertFalse(partner_effect_matches(
            PartnerReference(), CommanderPairingDeclaration(
                kind, PAIRING_CAPABILITY_BY_KIND[kind], "fixture"
            )
        ))
        with self.assertRaises(ValueError):
            PartnerReference("partner")
        with self.assertRaises(ValueError):
            PartnerReference(CommanderPairingKind.PARTNER, names[0])

    def test_pairing_keywords_compile_as_exact_typed_setup_declarations(self):
        expected = {
            "Thrasios, Triton Hero": CommanderPairingKind.PARTNER,
            "Bjorna, Nightfall Alchemist": CommanderPairingKind.PARTNER_FRIENDS_FOREVER,
            "Wilson, Refined Grizzly": (
                CommanderPairingKind.CHOOSE_A_BACKGROUND
            ),
            "Rose Tyler": CommanderPairingKind.DOCTORS_COMPANION,
        }
        for name, kind in expected.items():
            with self.subTest(name=name):
                record = self.db.lookup(name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                nodes = [
                    node
                    for face in ir.faces
                    for node in face.nodes
                    if node.template_id == COMMANDER_PAIRING_TEMPLATE_ID
                ]
                self.assertEqual(1, len(nodes))
                self.assertTrue(nodes[0].exact)
                self.assertEqual("game.setup", nodes[0].event)
                self.assertEqual((kind.value,), nodes[0].mechanics)

    def test_partner_with_compiles_exact_pairing_and_entry_search(self):
        cases = (
            ("Named Partner Alpha", "Named Partner Beta"),
            ("Named Partner Beta", "Named Partner Alpha"),
            ("Toothy, Imaginary Friend", "Pir, Imaginative Rascal"),
        )
        for name, partner_name in cases:
            with self.subTest(name=name):
                record = self.db.lookup(name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                partner_nodes = [
                    node
                    for face in ir.faces
                    for node in face.nodes
                    if node.template_id
                    in {
                        COMMANDER_PAIRING_TEMPLATE_ID,
                        PARTNER_WITH_SEARCH_TEMPLATE_ID,
                    }
                ]
                self.assertEqual(2, len(partner_nodes), ir.material_residuals)
                pairing = next(
                    node
                    for node in partner_nodes
                    if node.template_id == COMMANDER_PAIRING_TEMPLATE_ID
                )
                search = next(
                    node
                    for node in partner_nodes
                    if node.template_id == PARTNER_WITH_SEARCH_TEMPLATE_ID
                )
                self.assertTrue(pairing.exact)
                self.assertEqual("game.setup", pairing.event)
                self.assertEqual(("partner with",), pairing.mechanics)
                self.assertEqual(1, len(pairing.handlers))
                fragment = ability_fragment_from_dict(
                    pairing.handlers[0]["fragment"]
                )
                self.assertEqual(PartnerWithSpec(partner_name), fragment)
                self.assertTrue(search.exact)
                self.assertEqual("permanent.enter.self", search.event)
                self.assertEqual("battlefield", search.active_zone)
                self.assertIn(
                    PARTNER_WITH_SEARCH_MECHANIC_ID,
                    search.mechanics,
                )
                self.assertIn(
                    PARTNER_WITH_SEARCH_CAPABILITY_ID,
                    search.capability_dependencies,
                )
                self.assertEqual(
                    {
                        "zones": ["player"],
                        "categories": ["player"],
                        "player_relation": "any",
                        "count": 1,
                    },
                    search.target_schema,
                )
                self.assertEqual(
                    ({
                        "op": "search",
                        "searching_player": "$target.0",
                        "zone": "library",
                        "selector": {"names": [partner_name]},
                        "count": {"minimum": 0, "maximum": 1},
                        "destination": "hand",
                        "optional": True,
                        "shuffle_after": True,
                    },),
                    search.effects,
                )
                self.assertEqual(pairing.span, search.span)
                self.assertGreater(search.span.end, search.span.start)

    def test_partner_with_shape_dependencies_and_variants_fail_closed(self):
        record = self.db.lookup("Named Partner Alpha")
        target_schema = {
            "zones": ["player"],
            "categories": ["player"],
            "player_relation": "any",
            "count": 1,
        }
        effect = {
            "op": "search",
            "searching_player": "$target.0",
            "zone": "library",
            "selector": {"names": ["Named Partner Beta"]},
            "count": {"minimum": 0, "maximum": 1},
            "destination": "hand",
            "optional": True,
            "shuffle_after": True,
        }
        self.assertEqual(
            (
                PARTNER_WITH_SEARCH_CAPABILITY_ID,
                "target.revalidate_resolution",
            ),
            partner_with_search_node_capabilities(
                effects=(effect,),
                target_schema=target_schema,
                mechanic_ids=(PARTNER_WITH_SEARCH_MECHANIC_ID,),
            ),
        )
        self.assertIn(
            PARTNER_WITH_SEARCH_CAPABILITY_ID,
            capability_dependencies_for_node(
                effects=(effect,),
                target_schema=target_schema,
                mechanic_ids=(PARTNER_WITH_SEARCH_MECHANIC_ID,),
            ),
        )
        mutations = (
            {**effect, "searching_player": "$controller"},
            {**effect, "zone": "graveyard"},
            {**effect, "selector": {"names": ["Alpha", "Beta"]}},
            {**effect, "count": {"minimum": 1, "maximum": 1}},
            {**effect, "destination": "battlefield"},
            {**effect, "optional": False},
            {**effect, "shuffle_after": False},
            {**effect, "unknown": True},
        )
        for mutated_effect in mutations:
            with self.subTest(mutated_effect=mutated_effect):
                self.assertEqual(
                    (),
                    partner_with_search_node_capabilities(
                        effects=(mutated_effect,),
                        target_schema=target_schema,
                        mechanic_ids=(PARTNER_WITH_SEARCH_MECHANIC_ID,),
                    ),
                )
                self.assertNotIn(
                    PARTNER_WITH_SEARCH_CAPABILITY_ID,
                    capability_dependencies_for_node(
                        effects=(mutated_effect,),
                        target_schema=target_schema,
                        mechanic_ids=(PARTNER_WITH_SEARCH_MECHANIC_ID,),
                    ),
                )
        registry_value = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        dependencies = (
            "library.search.partner_with_named_to_hand",
            "target.revalidate_resolution",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "variant.commander.zone_return",
            "zone.change.destination_replacement",
        )
        for dependency in dependencies:
            with self.subTest(blocked=dependency):
                value = json.loads(json.dumps(registry_value))
                row = next(
                    item
                    for item in value["capabilities"]
                    if item["id"] == dependency
                )
                row["status"] = "blocked"
                row["blockers"] = ["focused Partner with dependency mutation"]
                ir = compile_oracle_card(
                    record,
                    capability_registry=CapabilityRegistry(value),
                    capability_profile="commander_review",
                )
                search = next(
                    node
                    for node in ir.faces[0].nodes
                    if node.template_id == PARTNER_WITH_SEARCH_TEMPLATE_ID
                )
                self.assertFalse(search.exact)
                self.assertTrue(search.residual_ids)

        tagged=compile_oracle_card(replace(record,oracle_text='Partner—Friends forever'),
            capability_registry=self.capabilities,capability_profile='commander_review')
        self.assertEqual('exact',tagged.status)
        self.assertTrue(any(node.template_id==COMMANDER_PAIRING_TEMPLATE_ID
            and node.mechanics==('partner—friends forever',) for face in tagged.faces for node in face.nodes))
        self.assertFalse(any(node.template_id==PARTNER_WITH_SEARCH_TEMPLATE_ID
            for face in tagged.faces for node in face.nodes))
        variants = (
            "Partner—Unreviewed tag",
            "Partner with",
            "Partner with Named Partner Beta; draw a card.",
            "Partner with Named Partner Beta (Reminder.) Draw a card.",
            "Partner with Named Partner Beta (Unclosed reminder",
            "Partner with Named Partner Beta (Reminder.) Flying (Reminder.)",
            'Partner with "Named Partner Beta"',
            "Partner with itself",
            "Partner with Knight",
        )
        for oracle_text in variants:
            with self.subTest(oracle_text=oracle_text):
                mutated = replace(record, oracle_text=oracle_text)
                ir = compile_oracle_card(
                    mutated,
                    capability_registry=self.capabilities,
                    capability_profile="commander_review",
                )
                self.assertFalse(
                    any(
                        node.template_id
                        in {
                            COMMANDER_PAIRING_TEMPLATE_ID,
                            PARTNER_WITH_SEARCH_TEMPLATE_ID,
                        }
                        for node in ir.faces[0].nodes
                    )
                )
                self.assertFalse(
                    any(
                        node.template_id == COMMANDER_PAIRING_TEMPLATE_ID
                        for face in ir.faces
                        for node in face.nodes
                    )
                )

    def test_partial_board_pair_preserves_the_remaining_mainboard_designation(self):
        from quorune.commander_pairing import validated_commander_counts

        names = ("Thrasios, Triton Hero", "Tymna the Weaver")
        registry = self.registry_for(*names)
        for board_index in (0, 1):
            with self.subTest(board_index=board_index):
                deck = pairing_deck(*names)
                deck.entries[1 - board_index].board = "mainboard"
                self.assertEqual(dict.fromkeys(names, 1), validated_commander_counts(
                    self.db, registry, deck, strict_profile="commander_review"))
                self.assertEqual({names[1 - board_index]: 1}, validated_commander_counts(
                    self.db, registry, deck, strict_profile="commander_review", mainboard_only=True))
                state = initial_commander_state(
                    self.db, {seat: deck for seat in "ABCD"}, semantics=registry,
                    config=GameConfig(seed=903031, semantic_policy="trusted_only"),
                )
                for seat in "ABCD":
                    cards = [state.cards[key] for key in state.players[seat].zones["command"]]
                    self.assertEqual(list(names), [card.printed_name for card in cards])
                    self.assertEqual([f"commander:{seat}:1", f"commander:{seat}:2"],
                                     [card.commander_designation_id for card in cards])

    def _draft_copies(self, name):
        from quorune.commander_pairing import DraftPoolPolicy

        card = self.db.lookup(name, fuzzy=False)
        land = self.db.lookup("Harbor Reach", fuzzy=False)
        deck = pairing_deck(name, name)
        deck.entries.append(DeckEntry(land.name, 58))
        pool = DraftPoolPolicy(frozenset({"cmr"}), (card.oracle_id,) * 2 + (land.oracle_id,) * 58)
        return deck, pool

    def test_draft_duplicate_requires_two_current_plain_partner_copies(self):
        from quorune.commander import initial_review_state
        from quorune.commander_pairing import validated_commander_counts
        from quorune.deck import DeckLoader

        name = "Thrasios, Triton Hero"
        registry = self.registry_for(name)
        card = self.db.lookup(name)
        deck, pool = self._draft_copies(name)
        before = deck.to_dict()
        fingerprints = registry.card_program_fingerprints()
        self.assertEqual({name: 2}, validated_commander_counts(self.db, registry, deck, draft_pool=pool))
        self.assertEqual([], DeckLoader(self.db).validate_commander_deck(deck, draft_pool=pool, registry=registry))
        with self.assertRaises(CommanderPairingError):
            validate_commander_pair(self.db, registry, (card, card))
        with self.assertRaises(CommanderPairingError):
            validated_commander_counts(self.db, registry, deck)
        with self.assertRaisesRegex(ValueError, "restricted"):
            validated_commander_counts(self.db, registry, deck, strict_profile="commander_review", draft_pool=pool)
        short = replace(pool, picks=pool.picks[1:])
        with self.assertRaisesRegex(ValueError, "exceeds the drafted pool"):
            validated_commander_counts(self.db, registry, deck, draft_pool=short)
        with self.assertRaisesRegex(ValueError, "at least 60"):
            small = replace(deck, entries=[*deck.entries[:2], DeckEntry("Harbor Reach", 57)])
            validated_commander_counts(self.db, registry, small, draft_pool=pool)
        off_color = self.db.lookup("Flaming Fist")
        invalid = replace(deck, entries=[*deck.entries, DeckEntry(off_color.name)])
        with self.assertRaisesRegex(ValueError, "color identity"):
            validated_commander_counts(self.db, registry, invalid,
                                       draft_pool=replace(pool, picks=(*pool.picks, off_color.oracle_id)))
        mixed = replace(deck, entries=[deck.entries[0], DeckEntry(name), deck.entries[2]])
        self.assertEqual({name: 1}, validated_commander_counts(
            self.db, registry, mixed, draft_pool=pool, mainboard_only=True,
        ))
        decks = {seat: mixed for seat in "ABCD"}
        pools = {seat: pool for seat in decks}
        events = []
        with self.assertRaisesRegex(ValueError, "exceeds the drafted pool"):
            initial_review_state(self.db, decks, config=GameConfig(seed=9031306), first_player="A",
                                 semantics=registry, draft_pools={**pools, "D": short}, review_events=events)
        self.assertEqual([], events)
        state = initial_review_state(self.db, decks, config=GameConfig(seed=9031306), first_player="A",
                                     semantics=registry, draft_pools=pools)
        for seat, player in state.players.items():
            leaders = [state.cards[oid] for oid in player.zones["command"]]
            self.assertEqual([card.oracle_id, card.oracle_id], [c.oracle_id for c in leaders])
            self.assertEqual([f"commander:{seat}:1", f"commander:{seat}:2"],
                             [c.commander_designation_id for c in leaders])
            self.assertEqual(58, len(player.zones["library"]))
        self.assertEqual(before, deck.to_dict())
        self.assertEqual(fingerprints, registry.card_program_fingerprints())
        declaration = commander_pairing_declaration(self.db, registry, card)
        self.assertIsNotNone(declaration)
        registry.remove(declaration.program_key)
        with self.assertRaises(CommanderPairingError):
            validated_commander_counts(self.db, registry, deck, draft_pool=pool)
        self.assertEqual(before, deck.to_dict())

    def test_draft_duplicates_keep_each_pairing_family_separate(self):
        from quorune.commander_pairing import validated_commander_counts

        kind = CommanderPairingKind
        tagged = "Bjorna, Nightfall Alchemist"
        wrong = (
            ("Wilson, Refined Grizzly", kind.CHOOSE_A_BACKGROUND),
            ("Toothy, Imaginary Friend", kind.PARTNER_WITH),
            ("Rose Tyler", kind.DOCTORS_COMPANION),
            (tagged, kind.PARTNER),
            ("Thrasios, Triton Hero", kind.PARTNER_WITH),
        )
        registry = self.registry_for(*(name for name, _ in wrong))
        for name, choice in wrong:
            with self.subTest(card=name, choice=choice):
                deck, pool = self._draft_copies(name)
                deck.commander_pairing = choice
                before = deck.to_dict()
                with self.assertRaises(CommanderPairingError):
                    validated_commander_counts(self.db, registry, deck, draft_pool=pool)
                self.assertEqual(before, deck.to_dict())
        deck, pool = self._draft_copies(tagged)
        for choice in (None, kind.PARTNER_FRIENDS_FOREVER):
            selected = replace(deck, commander_pairing=choice)
            self.assertEqual({tagged: 2}, validated_commander_counts(self.db, registry, selected, draft_pool=pool))
            with self.assertRaises(CommanderPairingError):
                validated_commander_counts(self.db, registry, selected)

    def test_draft_duplicate_dual_permissions_require_a_current_choice(self):
        from quorune.commander_pairing import validated_commander_counts
        from scripts.compact_ci_dependencies import read_card_fixture

        # Compile two genuine, independently bound declarations on one fixture card.
        name = "Draft Route Fixture"
        fixture = read_card_fixture(PAIRING_FIXTURE)
        base = next(c for c in fixture["cards"] if c["name"] == "Thrasios, Triton Hero")
        source = dict(base, name=name, oracle_id="d7216ffc-bf70-4505-a0f4-f57b5feb03ab",
                      oracle_text="Partner\nPartner—Survivors", keywords=["Partner"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dual.json"
            path.write_text(json.dumps({"schema_version": 1, "cards": [source], "rulings": []}), encoding="utf8")
            dbpath = Path(tmp) / "dual.sqlite3"
            build_fixture_database([PAIRING_FIXTURE, path], dbpath)
            with CardDatabase(dbpath) as db, patch.object(self, "db", db):
                registry = self.registry_for(name)
                deck, pool = self._draft_copies(name)
                fingerprints = registry.card_program_fingerprints()
                with self.assertRaisesRegex(CommanderPairingError, "require a choice"):
                    validated_commander_counts(db, registry, deck, draft_pool=pool)
                for choice in (CommanderPairingKind.PARTNER, CommanderPairingKind.PARTNER_SURVIVORS):
                    selected = replace(deck, commander_pairing=choice)
                    self.assertEqual({name: 2}, validated_commander_counts(db, registry, selected, draft_pool=pool))
                unrelated = replace(deck, commander_pairing=CommanderPairingKind.DOCTORS_COMPANION)
                with self.assertRaises(CommanderPairingError):
                    validated_commander_counts(db, registry, unrelated, draft_pool=pool)
                self.assertIsNone(deck.commander_pairing)
                self.assertEqual(fingerprints, registry.card_program_fingerprints())

    def test_partner_pair_is_designated_in_four_player_public_state_and_round_trips(self):
        cases = (
            ("Thrasios, Triton Hero", "Tymna the Weaver"),
            ("Wilson, Refined Grizzly", "Flaming Fist"),
            ("Rose Tyler", "The Tenth Doctor"),
        )
        for index, names in enumerate(cases, start=1):
            with self.subTest(pair=names):
                registry = self.registry_for(*names)
                deck = pairing_deck(*names)
                state = initial_commander_state(
                    self.db,
                    {seat: deck for seat in "ABCD"},
                    first_player="A",
                    config=GameConfig(seed=702_124_000 + index),
                    semantics=registry,
                )

                for seat in state.turn_order:
                    command_cards = [
                        state.cards[object_id]
                        for object_id in state.players[seat].zones["command"]
                    ]
                    self.assertEqual(2, len(command_cards))
                    self.assertEqual(
                        2,
                        len(
                            {
                                card.commander_designation_id
                                for card in command_cards
                            }
                        ),
                    )
                    self.assertTrue(
                        all(card.is_commander for card in command_cards)
                    )
                self.assertEqual(
                    state.to_dict(),
                    GameState.from_dict(state.to_dict()).to_dict(),
                )

    def test_choose_a_background_and_doctors_companion_accept_exact_type_pairs(self):
        cases = (
            (
                "Wilson, Refined Grizzly",
                "Flaming Fist",
                CommanderPairingKind.CHOOSE_A_BACKGROUND,
            ),
            (
                "Rose Tyler",
                "The Tenth Doctor",
                CommanderPairingKind.DOCTORS_COMPANION,
            ),
        )
        for first_name, second_name, expected_kind in cases:
            with self.subTest(kind=expected_kind.value):
                registry = self.registry_for(first_name, second_name)
                first = self.db.lookup(first_name)
                second = self.db.lookup(second_name)
                forward = validate_commander_pair(
                    self.db,
                    registry,
                    (first, second),
                )
                reverse = validate_commander_pair(
                    self.db,
                    registry,
                    (second, first),
                )
                self.assertIn(
                    expected_kind,
                    {value.kind for value in forward if value is not None},
                )
                self.assertEqual(tuple(reversed(forward)), reverse)

    def test_partner_with_pair_is_designated_and_requires_reciprocal_names(self):
        names = ("Named Partner Alpha", "Named Partner Beta")
        registry = self.registry_for(*names)
        records = tuple(self.db.lookup(name) for name in names)
        forward = validate_commander_pair(self.db, registry, records)
        reverse = validate_commander_pair(
            self.db,
            registry,
            tuple(reversed(records)),
        )
        self.assertEqual(
            ["Named Partner Beta", "Named Partner Alpha"],
            [declaration.partner_name for declaration in forward],
        )
        self.assertTrue(
            all(
                declaration.kind is CommanderPairingKind.PARTNER_WITH
                for declaration in forward
            )
        )
        self.assertEqual(tuple(reversed(forward)), reverse)

        deck = pairing_deck(*names)
        state = initial_commander_state(
            self.db,
            {seat: deck for seat in "ABCD"},
            first_player="A",
            config=GameConfig(seed=702_124_101),
            semantics=registry,
        )
        self.assertTrue(
            all(
                len(state.players[seat].zones["command"]) == 2
                for seat in state.turn_order
            )
        )
        self.assertEqual(
            state.to_dict(),
            GameState.from_dict(state.to_dict()).to_dict(),
        )

        mismatches = (
            (records[0], self.db.lookup("Toothy, Imaginary Friend")),
            (records[0], self.db.lookup("Thrasios, Triton Hero")),
        )
        mismatch_registry = self.registry_for(
            *names,
            "Toothy, Imaginary Friend",
            "Thrasios, Triton Hero",
        )
        before = mismatch_registry.card_program_fingerprints()
        for first, second in mismatches:
            with self.subTest(first=first.name, second=second.name):
                with self.assertRaises(CommanderPairingError):
                    validate_commander_pair(
                        self.db,
                        mismatch_registry,
                        (first, second),
                    )
        self.assertEqual(
            before,
            mismatch_registry.card_program_fingerprints(),
        )

    def test_partner_with_target_search_is_private_revalidates_and_replays(self):
        session = self.partner_search_session(702_124_102)
        source, partner = self._begin_partner_search(session)
        packet = session.packet("pilot:B", full=True)
        candidates = packet["decision"]["ctx"]["search_cards"]
        self.assertEqual([partner.ref], [row["id"] for row in candidates])
        for seat in "ACD":
            projected = json.dumps(
                session.packet(f"pilot:{seat}", full=True),
                sort_keys=True,
            )
            self.assertNotIn(partner.ref, projected)

        before_shuffle = session.state.players["B"].stats.get(
            "shuffle_count", 0
        )
        chosen = scenario.accepted_action(self, session.act,
            "pilot:B",
            {
                "action_id": "choose",
                "search_cards": [partner.ref],
            },
        )
        self.assertEqual("hand", partner.zone)
        self.assertEqual(
            before_shuffle + 1,
            session.state.players["B"].stats["shuffle_count"],
        )
        self.assertEqual("battlefield", source.zone)

        expected_hash = authoritative_state_hash(session.state)
        replay = assert_saved_fixture_replay(self, session, "partner-with-private-search")
        self.assertEqual(expected_hash, replay["final_state_hash"])

        stale = self.partner_search_session(702_124_103)
        _stale_source, stale_partner = self._begin_partner_search(stale)
        stale.engine.move_card(stale_partner.object_id, "graveyard", log=False)
        before = authoritative_state_hash(stale.state)
        rejected = scenario.rejected_action_without_message(self, stale.act,
            "pilot:B",
            {
                "action_id": "choose",
                "search_cards": [stale_partner.ref],
            },
        )
        self.assertEqual(before, authoritative_state_hash(stale.state))
        self.assertEqual("graveyard", stale_partner.zone)

    def test_partner_with_entry_triggers_follow_current_ability_and_apnap(self):
        absent = self.partner_search_session(702_124_104)
        engine = absent.engine
        source = self._owned_card(absent, "A", "Named Partner Alpha")
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id="fixture:remove-partner-with",
                source_id="fixture:remove-partner-with-owner",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(
                    ContinuousObjectIdentity(
                        object_id=source.object_id,
                        logical_object_id=(
                            f"{source.object_id}@"
                            f"{source.zone_change_counter + 1}"
                        ),
                    ),
                ),
            ),
        )
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
        )
        engine._stabilize()
        self.assertFalse(engine.state.pending_trigger_batches)
        self.assertFalse(engine.state.stack)
        self.assertNotEqual(
            "semantic.target",
            getattr(engine.state.pending_decision, "kind", None),
        )

        persistent = self.partner_search_session(702_124_105)
        old_source, partner = self._begin_partner_search(persistent)
        old_logical_id = old_source.logical_object_id
        persistent.engine.move_card(old_source.object_id, "graveyard", log=False)
        persistent.engine.move_card(
            old_source.object_id,
            "battlefield",
            controller="C",
            log=False,
        )
        self.assertNotEqual(old_logical_id, old_source.logical_object_id)
        selected = scenario.accepted_action(self, persistent.act,
            "pilot:B",
            {
                "action_id": "choose",
                "search_cards": [partner.ref],
            },
        )
        self.assertEqual("hand", partner.zone)
        self.assertEqual("C", old_source.controller)

    def test_partner_with_pairing_composes_with_target_draw_and_replay(self):
        session = self.partner_draw_session(702_124_106)
        engine = session.engine
        source = self._owned_card(session, "A", "Named Partner Alpha")
        partner = self._owned_card(session, "A", "Named Partner Beta")
        self.assertTrue(source.is_commander)
        self.assertTrue(partner.is_commander)
        self.assertIsNotNone(source.commander_designation_id)
        self.assertIsNotNone(partner.commander_designation_id)
        self.assertNotEqual(
            source.commander_designation_id,
            partner.commander_designation_id,
        )
        packet = session.packet("pilot:A", full=True)
        actions = [
            action
            for action in packet["decision"]["ctx"]["legal"]["actions"]
            if action.get("action") == "activate"
            and action.get("source") == source.ref
        ]
        self.assertEqual(1, len(actions))
        self.assertEqual(
            {"A", "B", "C", "D"},
            set(actions[0]["target_schema"]["legal_refs"]),
        )
        drawn_ids = set(engine.state.players["B"].zones["library"][-2:])
        hand_before = len(engine.state.players["B"].zones["hand"])
        designation_id = source.commander_designation_id
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)

        activated = scenario.accepted_action(self, session.act,
            "pilot:A",
            {"action_id": actions[0]["id"], "targets": ["B"]},
        )
        for _ in range(12):
            if not engine.state.stack:
                break
            principals = session.pending_principals()
            self.assertTrue(principals)
            passed = scenario.accepted_action(self, session.act,
                principals[0],
                {"action_id": "pass"},
            )
        else:
            self.fail("Partner with draw interaction did not resolve")

        self.assertEqual(
            hand_before + 2,
            len(engine.state.players["B"].zones["hand"]),
        )
        self.assertTrue(
            drawn_ids <= set(engine.state.players["B"].zones["hand"])
        )
        self.assertTrue(source.is_commander)
        self.assertEqual(designation_id, source.commander_designation_id)
        self.assertEqual("battlefield", source.zone)
        self.assertEqual("command", partner.zone)
        self.assertNotIn(
            "hand",
            session.packet("pilot:A", full=True)["state"]["players"]["B"],
        )

        expected_hash = authoritative_state_hash(session.state)
        replay = assert_saved_fixture_replay(self, session, "partner-with-target-draw")
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_engine_create_shares_pairing_registry_with_setup(self):
        names = ("Thrasios, Triton Hero", "Tymna the Weaver")
        registry = self.registry_for(*names)
        deck = pairing_deck(*names)

        engine = CommanderEngine.create(
            self.db,
            {"A": deck, "B": deck},
            first_player="A",
            config=GameConfig(seed=702_124_001),
            semantics=registry,
        )

        self.assertIs(registry, engine.semantics)
        self.assertTrue(
            all(
                len(engine.state.players[seat].zones["command"]) == 2
                for seat in engine.state.turn_order
            )
        )

    def test_pairing_and_activated_mill_preserve_commander_identity(self):
        names = ("Zellix, Sanity Flayer", "Flaming Fist")
        registry = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db,
            registry,
            [self.db.lookup(name) for name in names],
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        deck = pairing_deck(*names)
        deck.entries.extend(
            DeckEntry(name)
            for name in (
                "Thrasios, Triton Hero",
                "Tymna the Weaver",
                "Wilson, Refined Grizzly",
                "Rose Tyler",
            )
        )
        state = initial_commander_state(
            self.db,
            {seat: deck for seat in "ABCD"},
            first_player="A",
            config=GameConfig(seed=702_124_006),
            semantics=registry,
        )
        engine = CommanderEngine(self.db, state, registry)
        source = next(
            card
            for card in state.cards.values()
            if card.owner == "A" and card.printed_name == names[0]
        )
        designation_id = source.commander_designation_id
        source = engine.move_card(source.object_id, "battlefield", log=False)
        top_cards = tuple(
            state.cards[object_id]
            for object_id in reversed(
                state.players["B"].zones["library"][-3:]
            )
        )
        set_phase_step(engine, 'A')
        engine.state.priority_player = "A"
        engine.state.players["A"].turns_begun = 1
        source.acquired_control_turn_count = 0
        engine.state.players["A"].mana_pool["C"] = 1
        ability = engine._activated_abilities(source)[0]

        engine._activate(
            "A",
            {
                "source": source.ref,
                "ability": ability.ability_id,
                "targets": ["B"],
            },
        )
        clear_engine_priority(engine)
        engine._prepare_stack_resolution()

        self.assertEqual(
            ["graveyard", "graveyard", "graveyard"],
            [card.zone for card in top_cards],
        )
        self.assertTrue(source.tapped)
        self.assertTrue(source.is_commander)
        self.assertEqual(designation_id, source.commander_designation_id)
        self.assertIn(source.oracle_id, state.commander_oracle_ids["A"])
        self.assertEqual(2, len(state.players["B"].zones["command"]))
        self.assertEqual(
            state.to_dict(),
            GameState.from_dict(state.to_dict()).to_dict(),
        )

    def test_partner_commander_second_opponent_cast_draws_without_losing_identity(
        self,
    ):
        names = ("Kraum, Ludevic's Opus", "Thrasios, Triton Hero")
        registry = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db,
            registry,
            [self.db.lookup(name) for name in names],
            trust_level="provisional",
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        deck = pairing_deck(*names)
        deck.entries.extend(
            DeckEntry(name)
            for name in (
                "Tymna the Weaver",
                "Wilson, Refined Grizzly",
                "Rose Tyler",
                "The Tenth Doctor",
            )
        )
        state = initial_commander_state(
            self.db,
            {seat: deck for seat in "ABCD"},
            first_player="B",
            config=GameConfig(seed=702_124_007),
            semantics=registry,
        )
        engine = CommanderEngine(self.db, state, registry)
        kraum = next(
            card
            for card in state.cards.values()
            if card.owner == "A" and card.printed_name == names[0]
        )
        designation_id = kraum.commander_designation_id
        kraum = engine.move_card(kraum.object_id, "battlefield", log=False)
        hand_before = len(state.players["A"].zones["hand"])
        library_top = state.players["A"].zones["library"][-1]

        engine.state.active_player = "B"
        engine._dispatch_semantic_event(
            "spell.cast",
            SpellCastEvent(
                schema_version=3,
                card_ref="fixture:B:second-spell",
                object_id="fixture:B:second-spell",
                logical_object_id="fixture:B:second-spell@1",
                controller="B",
                owner="B",
                active_player="B",
                origin="hand",
                stack_ref="fixture:stack:B:second-spell",
                types=("instant",),
                mana_value=1,
                caster_spell_number=2,
                kicked=False,
                has_x_cost=False,
                has_adventure=False,
                keywords=(),
            ).to_context(),
        )
        engine._stabilize()

        self.assertEqual(1, len(state.stack))
        self.assertEqual("A", state.stack[-1].controller)
        self.assertEqual(kraum.object_id, state.stack[-1].source_object_id)
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

        self.assertEqual(hand_before + 1, len(state.players["A"].zones["hand"]))
        self.assertIn(library_top, state.players["A"].zones["hand"])
        self.assertEqual("battlefield", kraum.zone)
        self.assertTrue(kraum.is_commander)
        self.assertEqual(designation_id, kraum.commander_designation_id)
        self.assertIn(kraum.oracle_id, state.commander_oracle_ids["A"])
        self.assertEqual(
            state.to_dict(),
            GameState.from_dict(state.to_dict()).to_dict(),
        )

    def test_unsupported_or_mismatched_pairings_fail_closed_without_mutation(self):
        all_names = (
            "Thrasios, Triton Hero",
            "Tymna the Weaver",
            "Wilson, Refined Grizzly",
            "Flaming Fist",
            "Rose Tyler",
            "The Tenth Doctor",
            "Toothy, Imaginary Friend",
            "Bjorna, Nightfall Alchemist",
        )
        registry = self.registry_for(*all_names)
        thrasios = self.db.lookup("Thrasios, Triton Hero")
        tymna = self.db.lookup("Tymna the Weaver")
        wilson = self.db.lookup("Wilson, Refined Grizzly")
        rose = self.db.lookup("Rose Tyler")
        doctor = self.db.lookup("The Tenth Doctor")
        cases = (
            (thrasios, wilson),
            (self.db.lookup("Toothy, Imaginary Friend"), thrasios),
            (self.db.lookup("Bjorna, Nightfall Alchemist"), thrasios),
            (
                replace(
                    thrasios,
                    type_line="Legendary Enchantment",
                ),
                tymna,
            ),
            (
                wilson,
                replace(
                    self.db.lookup("Flaming Fist"),
                    type_line="Enchantment — Background",
                ),
            ),
            (
                rose,
                replace(
                    doctor,
                    type_line=(
                        "Legendary Creature — Time Lord Doctor Shapeshifter"
                    ),
                ),
            ),
            (thrasios, thrasios),
        )
        before = registry.card_program_fingerprints()
        for first, second in cases:
            with self.subTest(first=first.name, second=second.name):
                with self.assertRaises(CommanderPairingError):
                    validate_commander_pair(
                        self.db,
                        registry,
                        (first, second),
                    )
        self.assertEqual(before, registry.card_program_fingerprints())

        arbitrary = pairing_deck(
            "Thrasios, Triton Hero",
            "Wilson, Refined Grizzly",
        )
        with self.assertRaises(CommanderPairingError):
            initial_commander_state(
                self.db,
                {"A": arbitrary, "B": arbitrary},
                first_player="A",
                config=GameConfig(seed=702_124_002),
                semantics=registry,
            )

        too_many = DeckDefinition(
            name="Three commanders",
            entries=[
                DeckEntry(name, board="commander")
                for name in (
                    "Thrasios, Triton Hero",
                    "Tymna the Weaver",
                    "Wilson, Refined Grizzly",
                )
            ],
            commanders=[
                "Thrasios, Triton Hero",
                "Tymna the Weaver",
                "Wilson, Refined Grizzly",
            ],
        )
        with self.assertRaisesRegex(ValueError, "at most two"):
            initial_commander_state(
                self.db,
                {"A": too_many, "B": too_many},
                first_player="A",
                config=GameConfig(seed=702_124_003),
                semantics=registry,
            )

        inconsistent_board = pairing_deck(
            "Thrasios, Triton Hero",
            "Tymna the Weaver",
        )
        inconsistent_board.entries.append(
            DeckEntry("Wilson, Refined Grizzly", board="commander")
        )
        with self.assertRaisesRegex(ValueError, "must match"):
            initial_commander_state(
                self.db,
                {"A": inconsistent_board, "B": inconsistent_board},
                first_player="A",
                config=GameConfig(seed=702_124_004),
                semantics=registry,
            )

        missing_designation = pairing_deck(
            "Thrasios, Triton Hero",
            "Tymna the Weaver",
        )
        missing_designation.entries.pop()
        with self.assertRaisesRegex(ValueError, "must exist"):
            initial_commander_state(
                self.db,
                {"A": missing_designation, "B": missing_designation},
                first_player="A",
                config=GameConfig(seed=702_124_005),
                semantics=registry,
            )

    def test_pairing_program_and_compiler_mutations_fail_closed(self):
        names = ("Thrasios, Triton Hero", "Tymna the Weaver")
        registry = self.registry_for(*names)
        records = tuple(self.db.lookup(name) for name in names)
        declaration = commander_pairing_declaration(
            self.db,
            registry,
            records[0],
        )
        self.assertIsNotNone(declaration)
        registry.remove(declaration.program_key)
        with self.assertRaises(CommanderPairingError):
            validate_commander_pair(self.db, registry, records)

        with patch(
            "quorune.compiler.keyword_nodes.commander_pairing_keyword_node",
            return_value=None,
        ):
            ir = compile_oracle_card(
                records[0],
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        self.assertFalse(
            any(
                node.template_id == COMMANDER_PAIRING_TEMPLATE_ID
                and node.exact
                for face in ir.faces
                for node in face.nodes
            )
        )

    def test_partner_with_pairing_and_compiler_mutations_fail_closed(self):
        names = ("Named Partner Alpha", "Named Partner Beta")
        registry = self.registry_for(*names)
        records = tuple(self.db.lookup(name) for name in names)
        declaration = commander_pairing_declaration(
            self.db,
            registry,
            records[0],
        )
        self.assertIsNotNone(declaration)
        registry.remove(declaration.program_key)
        with self.assertRaises(CommanderPairingError):
            validate_commander_pair(self.db, registry, records)

        with patch(
            "quorune.compiler.multi_keyword_nodes.partner_with_keyword_nodes",
            return_value=None,
        ):
            ir = compile_oracle_card(
                records[0],
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
        self.assertFalse(
            any(
                node.template_id
                in {
                    COMMANDER_PAIRING_TEMPLATE_ID,
                    PARTNER_WITH_SEARCH_TEMPLATE_ID,
                }
                and node.exact
                for face in ir.faces
                for node in face.nodes
            )
        )


    def test_doctors_companion_activated_draw_keeps_both_commander_designations_and_replays(self):
        name='Generic Doctor Companion Draw'
        names=(name,'The Tenth Doctor')
        registry=SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(self.db,registry,[self.db.lookup(n) for n in names],trust_level='provisional',
            capability_registry=self.capabilities,capability_profile='commander_review',promote_exact_capability_declarations=True,
            promote_exact_runtime_handlers=True,promote_exact_trigger_programs=True,promote_exact_effect_programs=True)
        deck=pairing_deck(*names);deck.entries.append(DeckEntry('Rose Tyler',quantity=20))
        session=CommanderSession.create(self.db,{s:deck for s in 'ABCD'},first_player='A',seed=311101,
            config=GameConfig(seed=311101,auto_pass_empty_priority=False))
        while session.state.pending_decision is not None and session.state.pending_decision.kind=='mulligan.declare':
            for principal in tuple(session.pending_principals()):
                result=session.act(principal,{'a':'keep'});self.assertTrue(result.ok,result.summary)
        engine=session.engine
        source=next(c for c in engine.state.cards.values() if c.owner=='A' and c.printed_name==name)
        designation=source.commander_designation_id
        engine.move_card(source.object_id,'battlefield',log=False)
        engine.state.phase='precombat_main';engine.state.step='main';engine.state.active_player='A'
        engine.permissions.invalidate_current();engine.state.pending_decision=None;engine._grant_priority('A');engine.pump()
        reset_session_checkpoint_and_logs(session, engine.state, checkpoint_envelope)
        hand=len(session.state.players['A'].zones['hand'])
        action=next(a for a in session.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('activate:'+source.ref+':'))
        accepted=session.act('pilot:A',{'action_id':action['id']});self.assertTrue(accepted.ok,accepted.summary)
        for _ in range(20):
            if not session.state.stack:break
            accepted=session.act(session.pending_principals()[0],{'action_id':'pass'});self.assertTrue(accepted.ok,accepted.summary)
        self.assertFalse(session.state.stack)
        self.assertEqual(hand+1,len(session.state.players['A'].zones['hand']))
        self.assertEqual(designation,session.state.cards[source.object_id].commander_designation_id)
        self.assertTrue(session.state.cards[source.object_id].is_commander)
        self.assertEqual(2,len(session.state.commander_oracle_ids['A']))
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'doctor-companion-draw';session.save(path)
            result=replay_record(path,self.db,verify=True)
            self.assertTrue(result['ok'],result)
            self.assertEqual(authoritative_state_hash(session.state),result['final_state_hash'])

    def test_original_doctors_companion_draw_with_unrepresented_control_sibling_rejects_runtime_admission(self):
        from high_risk_interaction_support import _observed_piece_ids
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.compiler.unlock_frontier import analyze_card_unlocks
        record=self.db.lookup('Vislor Turlough')
        ir=compile_oracle_card(record,capability_registry=self.capabilities,capability_profile='commander_review')
        program=compile_best_available_card_program(self.db,record,semantic_registry=SemanticRegistry(),capability_registry=self.capabilities,capability_profile='commander_review')
        row=analyze_card_unlocks(ir,program=program,program_error=None,capabilities=self.capabilities,profile='commander_review')
        self.assertLessEqual({'capability.format.commander.pairing.doctors_companion','capability.zone.draw.library_to_hand'},_observed_piece_ids(row))
        self.assertTrue(any(n.exact and any(e.get('op')=='draw' for e in n.effects) for f in ir.faces for n in f.nodes))
        self.assertEqual('residual',row['card_program_status']);self.assertIsNone(row['hard_construction_failure'])
        binding=bind_card_program_runtime(program,capability_registry=self.capabilities,profile='commander_review')
        self.assertFalse(binding['strict_capability_ready']);self.assertFalse(binding['compatible_ready'])
        self.assertIn('trust_basis:unresolved',binding['blockers'])


if __name__ == "__main__":
    unittest.main()
