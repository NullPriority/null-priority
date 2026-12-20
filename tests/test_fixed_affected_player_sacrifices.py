from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT, keep_all, make_session, load_fixture_decks
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.affected_player_sacrifice_templates import (
    FIXED_AFFECTED_PLAYER_SACRIFICE_CAPABILITY,
    FIXED_AFFECTED_PLAYER_SACRIFICE_MECHANIC,
    fixed_affected_player_sacrifice_effect_template,
)
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
    replay_record,
)
from quorune.rules.capabilities import (
    CapabilityRegistry,
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from scripts.build_test_database import build_fixture_database


REGISTRY_PATH = ROOT / "quorune" / "rules" / "capability-registry.json"
FIXTURE = (
    ROOT
    / "tests"
    / "fixtures"
    / "fixed-affected-player-sacrifice-cards.json"
)


def focused_database(directory: str) -> CardDatabase:
    database = Path(directory) / "affected-player-sacrifice.sqlite3"
    build_fixture_database(
        [
            ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
            FIXTURE,
        ],
        database,
    )
    return CardDatabase(database)


def current_capabilities() -> CapabilityRegistry:
    value = read_capability_registry_document(REGISTRY_PATH)
    registry = CapabilityRegistry(value)
    registry.mark_evidence_verified("0" * 64)
    return registry


def synthetic_record(
    text: str,
    *,
    name: str,
    type_line: str,
    oracle_id_suffix: int,
) -> CardRecord:
    return CardRecord(
        oracle_id=f"00000000-0000-4000-8000-{oracle_id_suffix:012d}",
        name=name,
        mana_cost="{1}{B}",
        mana_value=2.0,
        oracle_text=text,
        type_line=type_line,
        power="2" if "Creature" in type_line else None,
        toughness="2" if "Creature" in type_line else None,
        loyalty=None,
        defense=None,
        colors=("B",),
        color_identity=("B",),
        keywords=(),
        produced_mana=(),
        layout="normal",
        released_at="2026-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


class FixedAffectedPlayerSacrificeCompilerTests(unittest.TestCase):
    def test_fixed_optional_payment_lowers_printed_room_bodies_and_rejects_open_prices(self):
        import re
        from unittest.mock import patch
        from quorune.apnap_object_payment import APNAP_OBJECT_PAYMENT_CAPABILITY
        from quorune.compiler import apnap_object_payment_templates

        cases = (
            ('Each player loses 2 life unless they discard a card.', 'discard', []),
            ('Each player loses 2 life unless they sacrifice a creature, artifact, or land of their choice.',
             'sacrifice', ['artifact', 'creature', 'land']),
        )
        for index, (text, operation, types) in enumerate(cases):
            source = synthetic_record(text, name='Optional payment witness', type_line='Sorcery',
                                      oracle_id_suffix=701_021_910 + index)
            ir = self.compile(source)
            self.assertEqual('exact', ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            effect, = node.effects
            self.assertEqual(('all', operation, 1, 2),
                             (effect['players'], effect['then'], effect['count'], effect['declined_life_loss']))
            self.assertEqual(types, effect['predicate']['types_any'])
            self.assertIn(APNAP_OBJECT_PAYMENT_CAPABILITY, node.capability_dependencies)
            for invalid in (True, 0, '2'):
                altered = {**effect, 'declined_life_loss': invalid}
                self.assertNotIn(APNAP_OBJECT_PAYMENT_CAPABILITY, capability_dependencies_for_node(
                    effects=(altered,), target_schema=None, mechanic_ids=node.mechanics))
            with patch.object(apnap_object_payment_templates, '_INSTRUCTION', re.compile(r'(?!)')):
                self.assertNotEqual('exact', self.compile(source).status)
        open_price = synthetic_record('Each player loses 2 life unless they discard a card or sacrifice a creature.',
                                      name='Unrepresented payment choice', type_line='Sorcery',
                                      oracle_id_suffix=701_021_912)
        self.assertNotEqual('exact', self.compile(open_price).status)
        value = read_capability_registry_document(REGISTRY_PATH)
        owner = next(row for row in value['capabilities'] if row['id'] == APNAP_OBJECT_PAYMENT_CAPABILITY)
        owner.update(status='blocked', blockers=['Withdrawn for focused mutation'])
        self.assertNotEqual('exact', self.compile(source, registry=CapabilityRegistry(value)).status)
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_database(cls.temporary.name)
        cls.capabilities = current_capabilities()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def compile(self, record: CardRecord, *, registry=None):
        return compile_oracle_card(
            record,
            capability_registry=registry or self.capabilities,
            capability_profile="commander_review",
        )

    def test_fixed_affected_player_sacrifices_compile_across_contexts_and_modes(
        self,
    ):
        records = (
            self.db.lookup("Diabolic Edict"),
            synthetic_record(
                "When this creature enters, each opponent sacrifices a "
                "creature of their choice.",
                name="Triggered Edict Fixture",
                type_line="Creature — Test",
                oracle_id_suffix=701_021_001,
            ),
            self.db.lookup("Blighted Fen"),
            self.db.lookup("Sheoldred's Edict"),
            self.db.lookup("Angrath's Rampage"),
        )
        for record in records:
            with self.subTest(card=record.name):
                ir = self.compile(record)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                sacrifice_nodes = [
                    node
                    for node in ir.faces[0].nodes
                    if FIXED_AFFECTED_PLAYER_SACRIFICE_CAPABILITY
                    in node.capability_dependencies
                ]
                self.assertTrue(sacrifice_nodes)
                for node in sacrifice_nodes:
                    self.assertTrue(node.exact)
                    self.assertIn(
                        FIXED_AFFECTED_PLAYER_SACRIFICE_MECHANIC,
                        node.mechanics,
                    )
                    self.assertIn(
                        "zone.change.destination_replacement",
                        node.capability_dependencies,
                    )
                    self.assertEqual(
                        record.oracle_text[node.span.start : node.span.end],
                        node.text,
                    )

        template = fixed_affected_player_sacrifice_effect_template(
            "Each player sacrifices two creatures."
        )
        self.assertIsNotNone(template)
        assert template is not None
        self.assertEqual(2, template.count)
        self.assertEqual("all", template.effects[0]["players"])

    def test_unsupported_sacrifice_choices_and_shape_mutations_fail_closed(
        self,
    ):
        unsupported = (
            "Each player sacrifices X lands of their choice.",
            "Each player sacrifices all permanents they control that are colored.",
            "Each opponent sacrifices a creature with the greatest power.",
            "Target player sacrifices an attacking creature of their choice with flying.",
            "Target player sacrifices half the permanents they control.",
            "You may have target player sacrifice a creature.",
        )
        for index, text in enumerate(unsupported, start=1):
            with self.subTest(text=text):
                self.assertIsNone(
                    fixed_affected_player_sacrifice_effect_template(text)
                )
                ir = self.compile(
                    synthetic_record(
                        text,
                        name=f"Unsupported Edict {index}",
                        type_line="Sorcery",
                        oracle_id_suffix=701_021_100 + index,
                    )
                )
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

        template = fixed_affected_player_sacrifice_effect_template(
            "Target opponent sacrifices a creature of their choice."
        )
        assert template is not None
        _template_id, effects, schema, mechanics = template.compiled()
        mutations = []
        for path, value in (
            (("count",), 0),
            (("then",), "destroy"),
            (("actor",), "$target.0"),
            (("predicate", "types_all"), ["battle"]),
            (("players",), "opponents"),
        ):
            changed = deepcopy(effects[0])
            if len(path) == 1:
                changed[path[0]] = value
            else:
                changed[path[0]][path[1]] = value
            mutations.append(changed)
        for effect in mutations:
            with self.subTest(effect=effect):
                dependencies = capability_dependencies_for_node(
                    effects=(effect,),
                    target_schema=schema,
                    mechanic_ids=mechanics,
                )
                self.assertNotIn(
                    FIXED_AFFECTED_PLAYER_SACRIFICE_CAPABILITY,
                    dependencies,
                )

    def test_affected_player_sacrifice_dependencies_fail_closed(self):
        record = self.db.lookup("Diabolic Edict")
        for dependency_id in (
            FIXED_AFFECTED_PLAYER_SACRIFICE_CAPABILITY,
            "zone.change.destination_replacement",
        ):
            with self.subTest(dependency=dependency_id):
                value = read_capability_registry_document(REGISTRY_PATH)
                row = next(
                    item
                    for item in value["capabilities"]
                    if item["id"] == dependency_id
                )
                row["status"] = "blocked"
                row["blockers"] = ["focused dependency mutation"]
                registry = CapabilityRegistry(value)
                registry.mark_evidence_verified("0" * 64)
                ir = self.compile(record, registry=registry)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_affected_player_sacrifice_compiler_mutant_is_killed(self):
        witnesses = (
            self.db.lookup("Diabolic Edict"),
            self.db.lookup("Sheoldred's Edict"),
            self.db.lookup("Blighted Fen"),
        )
        self.assertTrue(all(self.compile(record).status == "exact" for record in witnesses))
        with patch(
            "quorune.compiler.resolution_effect_templates."
            "fixed_affected_player_sacrifice_effect_template",
            return_value=None,
        ):
            self.assertTrue(
                all(self.compile(record).status != "exact" for record in witnesses)
            )


class FixedAffectedPlayerSacrificeRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.db = focused_database(cls.temporary.name)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=4,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def register(self, engine, *names: str) -> None:
        register_generated_programs(
            self.db,
            engine.semantics,
            tuple(self.db.lookup(name) for name in names),
            trust_level="provisional",
            capability_registry=load_default_capability_registry(),
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_capability_declarations=True,
            promote_exact_effect_programs=True,
        )

    def permanent(
        self,
        engine,
        *,
        seat: str,
        name: str,
        ref: str,
        type_line: str = "Creature — Test",
        token: bool = True,
    ) -> CardInstance:
        if token:
            created = engine.create_token(
                seat,
                name=name,
                characteristics={
                    "type_line": type_line,
                    "power": "2",
                    "toughness": "2",
                },
            )[0]
            card = next(
                value for value in engine.state.cards.values() if value.ref == created
            )
            card.ref = ref
            return card
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone="battlefield",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones["battlefield"].append(card.object_id)
        return card

    def stage(
        self,
        engine,
        text: str,
        *,
        targets: tuple[str, ...] = (),
    ) -> StackItem:
        template = fixed_affected_player_sacrifice_effect_template(text)
        self.assertIsNotNone(template)
        assert template is not None
        ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="triggered_ability",
            controller="A",
            label="Affected-player sacrifice fixture",
            targets=list(targets),
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        engine._begin_resolve_item(
            item,
            template.effects,
            None,
            note="Affected-player sacrifice fixture",
        )
        return item

    @staticmethod
    def choose(session, seat: str, ref: str):
        return session.act(
            f"pilot:{seat}",
            {"action_id": "choose", "cards": [ref]},
        )

    def choose_replacements(self, session) -> None:
        while (
            session.state.pending_decision is not None
            and session.state.pending_decision.kind == "replacement.order"
        ):
            principal = session.pending_principals()[0]
            projected = StateProjector(
                self.db, session.state
            )._decision(principal)
            self.assertIsNotNone(projected)
            assert projected is not None
            selected = projected["ctx"]["options"][0]["id"]
            result = session.act(
                principal,
                {
                    "action_id": "choose",
                    "replacement": selected,
                    "plan": "ORDER_REPLACEMENTS",
                    "reason": "Choose the zone replacement.",
                },
            )
            self.assertTrue(result.ok, result.summary)

    def assert_replays(self, session, label: str) -> None:
        expected_hash = authoritative_state_hash(session.state)
        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / label
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
        self.assertTrue(replay["ok"], replay)
        self.assertEqual(expected_hash, replay["final_state_hash"])

    def test_actual_bellowing_mauler_batches_payments_then_declined_life_loss(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from test_qualified_public_history import QualifiedPublicHistoryNativeTests as History
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.turn_step_owner import TURN_STEPS

        session = self.session(70102191)
        engine = session.engine
        engine.state.config.auto_pass_empty_priority = False
        engine.state.config.semantic_policy = 'trusted_only'
        mauler = self.permanent(engine, seat='A', name='Bellowing Mauler', ref='MAULER', token=False)
        b = self.permanent(engine, seat='B', name='Birds of Paradise', ref='B_PAYMENT', token=False)
        c = self.permanent(engine, seat='C', name='Birds of Paradise', ref='C_PAYMENT', token=False)
        d = self.permanent(engine, seat='D', name='Ineligible token', ref='D_TOKEN')
        registry = load_default_capability_registry()
        record = self.db.lookup('Bellowing Mauler')
        register_generated_programs(self.db, engine.semantics, (record,), trust_level='provisional',
                                    capability_registry=registry, capability_profile='commander_review',
                                    promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
                                    promote_exact_runtime_handlers=True, promote_exact_capability_declarations=True)
        program = compile_best_available_card_program(self.db, record, semantic_registry=engine.semantics,
                                                      capability_registry=registry, capability_profile='commander_review')
        binding = bind_card_program_runtime(program, capability_registry=registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
        engine.state.phase_index = TURN_STEPS.index(('postcombat_main', 'main'))
        engine._enter_step()
        engine.pump()
        self.assertEqual('priority', session.state.pending_decision.kind)
        H.checkpoint(self, session)
        History.until(self, session, lambda game: game.state.pending_decision.kind == 'choice.apnap')
        self.assertEqual(['pilot:A'], session.pending_principals())
        before = authoritative_state_hash(session.state)
        command = {'action_id': 'choose', 'cards': [mauler.ref]}
        self.assertFalse(session.act('pilot:B', command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act('pilot:A', command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual('battlefield', session.state.cards[mauler.object_id].zone)
        session = H.replay(self, session, load=True)

        self.assertEqual(['pilot:B'], session.pending_principals())
        packet = session.packet('pilot:B', full=True)['decision']['ctx']
        self.assertEqual({'A': True}, packet['prior_payment_choices'])
        self.assertEqual(4, packet['declined_life_loss'])
        result = session.act('pilot:B', {'action_id': 'choose', 'cards': []})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(['pilot:C'], session.pending_principals())
        self.assertEqual([40] * 4, [session.state.players[seat].life for seat in 'ABCD'])
        result = self.choose(session, 'C', c.ref)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(['graveyard', 'battlefield', 'graveyard', 'battlefield'],
                         [session.state.cards[card.object_id].zone for card in (mauler, b, c, d)])
        self.assertEqual([40, 36, 40, 36], [session.state.players[seat].life for seat in 'ABCD'])
        losses, = (event for event in session.state.events if event.code == 'effect.life'
                   and event.details.get('players') == ['B', 'D'])
        choices, = (event for event in session.state.events if event.code == 'choice.sacrifice')
        self.assertLess(choices.event_id, losses.event_id)
        self.assert_replays(session, 'bellowing-mauler-optional-payment')

    def test_optional_apnap_discard_projects_payment_decision_without_the_card(self):
        from quorune.compiler.apnap_object_payment_templates import apnap_object_payment_template

        session = self.session(70102192)
        engine = session.engine
        source = StackItem(stack_id='optional-discard-privacy', ref='S-OPTIONAL', kind='triggered_ability',
                           controller='A', label='Optional discard payment fixture', visibility=list(engine.seats))
        engine.state.stack.append(source)
        template = apnap_object_payment_template('Each player loses 2 life unless they discard a card.')
        engine._begin_resolve_item(source, template[1], None, note='Optional discard payment fixture')
        first = session.packet('pilot:A', full=True)['decision']['ctx']
        chosen = first['options'][0]
        result = self.choose(session, 'A', chosen)
        self.assertTrue(result.ok, result.summary)
        next_choice = session.packet('pilot:B', full=True)['decision']['ctx']
        self.assertEqual({'A': True}, next_choice['prior_payment_choices'])
        self.assertEqual({}, next_choice['prior_public_choices'])
        self.assertNotIn(chosen, json.dumps(next_choice))
        self.assertIn(chosen, [engine.state.cards[oid].ref for oid in engine.state.players['A'].zones['hand']])

    def test_each_player_sacrifices_in_apnap_order_and_commits_simultaneously(
        self,
    ):
        session = self.session(70102101)
        engine = session.engine
        engine.state.active_player = "C"
        permanents = {
            seat: self.permanent(
                engine,
                seat=seat,
                name="Birds of Paradise",
                ref=f"{seat}-sacrifice",
                token=False,
            )
            for seat in "ABCD"
        }
        self.stage(
            engine,
            "Each player sacrifices a creature of their choice.",
        )
        self.assertEqual("pilot:C", session.pending_principals()[0])
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()

        for index, seat in enumerate("CDAB"):
            projected = StateProjector(self.db, engine.state)._decision(
                f"pilot:{seat}"
            )
            self.assertIsNotNone(projected)
            assert projected is not None
            serialized = json.dumps(projected, sort_keys=True)
            self.assertIn(permanents[seat].ref, serialized)
            self.assertNotIn(permanents[seat].object_id, serialized)
            for other in set("ABCD") - {seat}:
                self.assertIsNone(
                    StateProjector(self.db, engine.state)._decision(
                        f"pilot:{other}"
                    )
                )
            result = self.choose(session, seat, permanents[seat].ref)
            self.assertTrue(result.ok, result.summary)
            if index < 3:
                self.assertTrue(
                    all(card.zone == "battlefield" for card in permanents.values())
                )

        self.assertTrue(
            all(card.zone == "graveyard" for card in permanents.values())
        )
        self.assert_replays(session, "fixed-each-player-sacrifice")

    def test_target_player_choice_revalidates_and_rolls_back_stale_submission(
        self,
    ):
        session = self.session(70102102)
        engine = session.engine
        creature = self.permanent(
            engine,
            seat="B",
            name="Targeted sacrifice creature",
            ref="targeted-sacrifice",
        )
        self.stage(
            engine,
            "Target player sacrifices a creature of their choice.",
            targets=("B",),
        )
        self.assertEqual("pilot:B", session.pending_principals()[0])
        engine.move_card(
            creature.object_id,
            "graveyard",
            reason="focused stale sacrifice choice",
        )
        before = authoritative_state_hash(engine.state)

        result = self.choose(session, "B", creature.ref)

        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))

        malformed = fixed_affected_player_sacrifice_effect_template(
            "Each opponent sacrifices a creature of their choice."
        )
        assert malformed is not None
        effect = deepcopy(malformed.effects[0])
        effect["predicate"]["types_all"] = ["artifact", "artifact"]
        before = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            engine._issue_apnap_choice(
                effect=effect,
                continuation={
                    "stack_ref": engine.state.stack[-1].ref,
                    "effects": [],
                    "destination": None,
                    "note": "malformed sacrifice",
                },
            )
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_fixed_count_sacrifices_available_objects_and_skips_empty_player(
        self,
    ):
        session = self.session(70102104)
        engine = session.engine
        permanents: dict[str, list[CardInstance]] = {
            seat: [
                self.permanent(
                    engine,
                    seat=seat,
                    name="Birds of Paradise",
                    ref=f"{seat}-fixed-count-{index}",
                    token=False,
                )
                for index in range(quantity)
            ]
            for seat, quantity in {"A": 2, "B": 1, "C": 0, "D": 2}.items()
        }
        self.stage(engine, "Each player sacrifices two creatures.")

        for seat in "ABD":
            self.assertEqual(f"pilot:{seat}", session.pending_principals()[0])
            result = session.act(
                f"pilot:{seat}",
                {
                    "action_id": "choose",
                    "cards": [card.ref for card in permanents[seat]],
                },
            )
            self.assertTrue(result.ok, result.summary)
            if seat != "D":
                self.assertTrue(
                    all(
                        card.zone == "battlefield"
                        for cards in permanents.values()
                        for card in cards
                    )
                )

        self.assertTrue(
            all(
                card.zone == "graveyard"
                for cards in permanents.values()
                for card in cards
            )
        )

    def test_affected_player_sacrifice_uses_zone_replacement_and_replays(self):
        session = self.session(70102103)
        engine = session.engine
        self.register(engine, "Dauthi Voidwalker")
        self.permanent(
            engine,
            seat="A",
            name="Dauthi Voidwalker",
            ref="voidwalker",
            token=False,
        )
        victims = {
            seat: self.permanent(
                engine,
                seat=seat,
                name="Birds of Paradise",
                ref=f"{seat}-replacement-victim",
                token=False,
            )
            for seat in "BCD"
        }
        self.stage(
            engine,
            "Each opponent sacrifices a creature of their choice.",
        )
        session.initial_checkpoint = checkpoint_envelope(engine.state)
        session.commands.clear()
        session.decisions.clear()
        for seat in "BCD":
            result = self.choose(session, seat, victims[seat].ref)
            self.assertTrue(result.ok, result.summary)
        self.choose_replacements(session)

        for victim in victims.values():
            self.assertEqual("exile", victim.zone)
            self.assertEqual(1, victim.counters["void"])
        self.assert_replays(session, "fixed-sacrifice-zone-replacement")



class RepeatedOpponentPaymentTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "repeated-apnap.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/bargain-cards.json",
            ROOT / "tests/fixtures/apnap-composed-departures-cards.json",
            FIXTURE,
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        from quorune.deck import DeckDefinition, DeckEntry

        cls.deck = DeckDefinition("Repeated payment", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def _spell(self, session):
        spell = self.add(session.engine, "Torment of Hailfire", zone="hand")
        self.assert_closed(session, spell)
        return spell

    def _cast_x(self, session, spell, x):
        self.prepare(session, mana={"B": 2, "C": x})
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id": "cast:" + spell.ref, "x": x, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        return self.resolve(session)

    def _select(self, session, seat, *cards):
        self.assertEqual([f"pilot:{seat}"], session.pending_principals())
        self.assertEqual("choice.apnap", session.state.pending_decision.kind)
        result = session.act(f"pilot:{seat}", {"action_id": "choose", "cards": list(cards)})
        self.assertTrue(result.ok, result.summary)

    def test_cabbage_merchant_sacrifices_one_controlled_food_token_after_combat_damage(self):
        # 603.2, 701.17a, and 111.1 require one combat trigger and a
        # controlled token of the proper type. A nontoken Food is ineligible.
        game = self.session(70102408)
        merchant = self.add(game.engine, "The Cabbage Merchant", seat="B")
        cookie = self.add(game.engine, "Tough Cookie", seat="B")
        attacker = self.add(game.engine, "Generic Bound Body")
        spells = [self.add(game.engine, "Generic Bound Counter Doubler", zone="hand", ref=f"cabbage-opposing-spell-{index}")
                  for index in range(2)]
        for permanent in (merchant, cookie):
            permanent.tapped = True
        attacker.acquired_control_turn_count = -1
        self.assert_closed(game, merchant)
        self.prepare(game, mana={"G": 2})
        self.checkpoint(game)
        for spell in spells:
            self.cast_for(game, "A", spell)
            self.assertIsNone(self.resolve(game))
        food = tuple(card for card in game.state.cards.values()
                     if card.is_token and card.zone == "battlefield" and card.controller == "B")
        self.assertEqual(2, len(food))
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda current: self.trigger_count(current, merchant) == 1)
        decision = self.resolve(game)
        self.assertEqual("choice.apnap", decision.kind)
        self.assertEqual(["pilot:B"], game.pending_principals())
        before = authoritative_state_hash(game.state)
        invalid = {"action_id": "choose", "cards": [cookie.ref]}
        self.assertFalse(game.act("pilot:B", invalid).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self._select(game, "B", food[0].ref)
        self.assertEqual("battlefield", game.state.cards[food[1].object_id].zone)
        self.assertEqual("battlefield", game.state.cards[cookie.object_id].zone)
        self.assertFalse(any(card.object_id == food[0].object_id and card.zone == "battlefield"
                             for card in game.state.cards.values()))
        self.replay(game, load=True)

    def test_paid_x_repeats_fresh_mixed_rounds_and_replays_privately(self):
        session = self.session(70102400)
        spell = self._spell(session)
        nonland = self.add(session.engine, "Generic Bound Body", seat="B", ref="test-public-sacrifice")
        land = self.add(session.engine, "Generic Bound Plains", seat="B", ref="test-land")
        discard = self.add(session.engine, "Divination", seat="C", zone="hand", ref="test-hidden-discard")
        self.assertEqual("choice.apnap", self._cast_x(session, spell, 2).kind)
        before = authoritative_state_hash(session.state)
        action = {"action_id": "choose", "cards": [land.ref]}
        self.assertFalse(session.act("pilot:B", action).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self._select(session, "B", nonland.ref)
        b_choice = session.packet("pilot:C", full=True)["decision"]["ctx"]
        self.assertEqual({"B": [nonland.ref]}, b_choice["prior_public_choices"])
        self.assertEqual({"B": "sacrifice"}, b_choice["prior_payment_modes"])
        self._select(session, "C", discard.ref)
        d_choice = session.packet("pilot:D", full=True)["decision"]["ctx"]
        self.assertEqual({"B": "sacrifice", "C": "discard"}, d_choice["prior_payment_modes"])
        self.assertNotIn(discard.ref, json.dumps(session.packet("pilot:D", full=True)))
        self.assertEqual("battlefield", session.state.cards[nonland.object_id].zone)
        self.assertEqual("hand", session.state.cards[discard.object_id].zone)
        self.assertEqual(40, session.state.players["D"].life)

        session = self.replay(session, load=True)
        self._select(session, "D")
        found_sacrifice = session.state.cards[nonland.object_id]
        found_discard = session.state.cards[discard.object_id]
        self.assertEqual(("graveyard", "graveyard"), (found_sacrifice.zone, found_discard.zone))
        self.assertEqual(found_sacrifice.zone_timestamp, found_discard.zone_timestamp)
        self.assertEqual(37, session.state.players["D"].life)
        next_b = session.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertEqual(2, next_b["round"])
        self.assertNotIn(nonland.ref, next_b["options"])
        self._select(session, "B")
        next_c = session.packet("pilot:C", full=True)["decision"]["ctx"]
        self.assertNotIn(discard.ref, next_c["options"])
        self._select(session, "C")
        self._select(session, "D")
        self.assertEqual([40, 37, 37, 34], [session.state.players[seat].life for seat in "ABCD"])
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        self.replay(session, load=True)

    def test_mixed_round_orders_composed_sacrifice_before_committing_and_replays(self):
        session = self.session(70102402)
        root = self.add(session.engine, "Grizzly Bears", ref="mixed-round-merged-root")
        part = self.add(session.engine, "Dreamtail Heron", zone="hand")
        spell = self.add(session.engine, "Torment of Hailfire", seat="B", zone="hand")
        discard = self.add(session.engine, "Divination", seat="C", zone="hand", ref="mixed-round-private-discard")
        self.prepare(session, mana={"U": 1, "C": 3})
        self.checkpoint(session)
        offer = next(row for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                     if row.get("card") == part.ref)
        option = next(row["id"] for row in offer["cost_options"] if row["id"].startswith("mutate"))
        result = session.act("pilot:A", {"action_id": offer["id"], "cost_option": option,
                                         "targets": [root.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        ordered = session.act("pilot:A", {"action_id": "choose", "choice": "bottom"})
        self.assertTrue(ordered.ok, ordered.summary)
        self.settle(session)
        self.assertIsNotNone(session.state.cards[root.object_id].permanent_composition)

        self.prepare(session, actor="B", active="B", mana={"B": 2, "C": 1})
        self.checkpoint(session)
        result = session.act("pilot:B", {"action_id": "cast:" + spell.ref, "x": 1, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("choice.apnap", self.resolve(session).kind)
        self._select(session, "C", discard.ref)
        self._select(session, "D")
        self._select(session, "A", root.ref)
        pending = session.state.pending_decision
        self.assertEqual(("permanent.composition_order", ["A"]), (pending.kind, pending.actors))
        self.assertEqual("hand", session.state.cards[discard.object_id].zone)
        self.assertEqual(40, session.state.players["D"].life)
        self.assertNotIn(discard.ref, json.dumps(session.packet("pilot:A", full=True)["decision"]))
        session = self.replay(session, load=True)
        order = session.act("pilot:A", {"action_id": "order", "cards": [part.ref, root.ref]})
        self.assertTrue(order.ok, order.summary)
        self.assertEqual(["graveyard"] * 3, [
            session.state.cards[card.object_id].zone for card in (root, part, discard)
        ])
        self.assertEqual(37, session.state.players["D"].life)
        self.replay(session, load=True)

    def test_zero_announced_x_issues_no_payment_round(self):
        session = self.session(70102401)
        spell = self._spell(session)
        self.assertIsNone(self._cast_x(session, spell, 0))
        self.assertEqual([40] * 4, [session.state.players[seat].life for seat in "ABCD"])
        self.assertEqual("graveyard", session.state.cards[spell.object_id].zone)
        self.assertFalse(any(event.code == "choice.apnap.payment_round" for event in session.state.events))
        self.replay(session, load=True)

    def test_repeated_payment_requires_its_exact_shape_and_paid_x(self):
        from dataclasses import replace

        card = self.db.lookup("Torment of Hailfire", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(card, **options).status)
        without_x = replace(card, mana_cost="{2}{B}{B}")
        self.assertNotEqual("exact", compile_oracle_card(without_x, **options).status)
        wrong_payment = replace(card, oracle_text=card.oracle_text.replace("nonland permanent", "creature"))
        self.assertNotEqual("exact", compile_oracle_card(wrong_payment, **options).status)
        with (
            patch("quorune.rules.special_node_shapes._LAZY_IMPORTS__EARLY_SOURCE_AND_CHOICE_CAPABILITIES", None),
            patch("quorune.rules.repeated_apnap_payment.payment_round_node_capabilities", return_value=()),
        ):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

    def _onyx_loyalty(self, session, onyx, cost):
        packet = session.packet("pilot:A", full=True)["decision"]["ctx"]
        action = next(row for row in packet["legal"]["actions"] if (
            row["id"].startswith(f"activate:{onyx.ref}:") and row.get("cost_summary", {}).get("loyalty") == cost
        ))
        played = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(played.ok, played.summary)
        return self.resolve(session)

    def test_onyx_fixed_loyalty_rounds_require_the_printed_count_and_discard_domain(self):
        from dataclasses import replace
        from quorune.rules.repeated_apnap_payment import FIXED_DISCARD_MECHANIC, fixed_discard_round_effect

        card = self.db.lookup("Professor Onyx", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if FIXED_DISCARD_MECHANIC in node.mechanics)
        self.assertEqual((fixed_discard_round_effect(3, 7),), tuple(node.effects))
        self.assertIsNone(node.target_schema)
        self.assertEqual(-8, node.cost["loyalty_delta"])
        for changed in (
            card.oracle_text.replace("−8:", "{8}:"),
            card.oracle_text.replace("six more times.", "X more times."),
            card.oracle_text.replace("may discard a card.", "may discard or sacrifice a permanent."),
        ):
            self.assertNotEqual("exact", compile_oracle_card(replace(card, oracle_text=changed), **options).status)
        with (
            patch("quorune.rules.special_node_shapes._LAZY_IMPORTS__EARLY_SOURCE_AND_CHOICE_CAPABILITIES", None),
            patch("quorune.rules.repeated_apnap_payment.payment_round_node_capabilities", return_value=()),
        ):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

    def test_onyx_ultimate_resolves_seven_private_rounds_without_a_sacrifice_window(self):
        session = self.session(70102404)
        onyx = self.add(session.engine, "Professor Onyx")
        discarded = [self.add(session.engine, "Divination", seat=seat, zone="hand", ref=f"onyx-discard-{seat}")
                     for seat in "BC"]
        keepers = [self.add(session.engine, "Divination", seat=seat, zone="hand", ref=f"onyx-keep-{seat}")
                   for seat in "BC"]
        nonland = self.add(session.engine, "Grizzly Bears", seat="B", ref="onyx-invalid-sacrifice")
        for object_id in list(session.state.players["D"].zones["hand"]):
            session.engine.move_card(object_id, "graveyard", reason="Arrange empty opponent hand")
        onyx.counters["loyalty"] = 8
        self.assert_closed(session, onyx)
        self.prepare(session, mana={})
        self.checkpoint(session)
        self.assertEqual("choice.apnap", self._onyx_loyalty(session, onyx, -8).kind)

        for index in range(1, 8):
            ctx = session.packet("pilot:B", full=True)["decision"]["ctx"]
            self.assertEqual((index, 7), (ctx["round"], ctx["rounds"]))
            self.assertEqual([], ctx["sacrifice_options"])
            self.assertNotIn(nonland.ref, ctx["options"])
            if index == 1:
                before = authoritative_state_hash(session.state)
                bad = {"action_id": "choose", "cards": [nonland.ref]}
                self.assertFalse(session.act("pilot:B", bad).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self._select(session, "B", discarded[0].ref)
                self.assertNotIn(discarded[0].ref, json.dumps(session.packet("pilot:C", full=True)))
                self.assertEqual("hand", session.state.cards[discarded[0].object_id].zone)
                self.assertEqual(40, session.state.players["D"].life)
                session = self.replay(session, load=True)
                self._select(session, "C", discarded[1].ref)
                self.assertEqual(["graveyard"] * 2, [session.state.cards[card.object_id].zone for card in discarded])
                self.assertEqual(session.state.cards[discarded[0].object_id].zone_timestamp,
                                 session.state.cards[discarded[1].object_id].zone_timestamp)
            else:
                self._select(session, "B")
                self._select(session, "C")
            self.assertEqual(40 - 3 * index, session.state.players["D"].life)

        self.assertEqual([40, 22, 22, 19], [session.state.players[seat].life for seat in "ABCD"])
        self.assertEqual("graveyard", session.state.cards[onyx.object_id].zone)
        self.assertEqual(["hand"] * 2, [session.state.cards[card.object_id].zone for card in keepers])
        self.assertEqual("battlefield", session.state.cards[nonland.object_id].zone)
        self.assertEqual(list(range(1, 8)), [event.details["round"] for event in session.state.events
                                            if event.code == "choice.apnap.payment_round"])
        self.replay(session, load=True)

    def test_onyx_greatest_power_loyalty_uses_the_existing_simultaneous_sacrifice(self):
        session = self.session(70102405)
        onyx = self.add(session.engine, "Professor Onyx")
        ties = [self.add(session.engine, "Grizzly Bears", seat="B", ref=f"onyx-tied-{index}") for index in (1, 2)]
        other = self.add(session.engine, "Grizzly Bears", seat="D", ref="onyx-other-sacrifice")
        onyx.counters["loyalty"] = 5
        self.assert_closed(session, onyx)
        self.prepare(session, mana={})
        self.checkpoint(session)
        self.assertEqual("choice.apnap", self._onyx_loyalty(session, onyx, -3).kind)
        self.assertEqual(2, session.state.cards[onyx.object_id].counters["loyalty"])
        self._select(session, "B", ties[1].ref)
        self.assertEqual("battlefield", session.state.cards[ties[1].object_id].zone)
        self._select(session, "D", other.ref)
        targets = [session.state.cards[card.object_id] for card in (ties[1], other)]
        self.assertEqual(["graveyard", "graveyard"], [card.zone for card in targets])
        self.assertEqual(targets[0].zone_timestamp, targets[1].zone_timestamp)
        self.assertEqual("battlefield", session.state.cards[ties[0].object_id].zone)
        self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()



class GroupedSacrificePermanentReturnNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tempfile import TemporaryDirectory

        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "rise-stock-sacrifices.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "grouped-sacrifice-permanent-return-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Group sacrifice and own return", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def setup_game(self, seed, *, caster_has_creature):
        session = self.session(seed)
        spell = self.add(session.engine, "Rise of the Witch-king", zone="hand", ref="actual-rise-spell")
        own = None
        if caster_has_creature:
            own = self.add(session.engine, "Generic Bound Body", ref="caster-sacrifice")
        borrowed = self.add(session.engine, "Generic Bound Body", ref="borrowed-from-caster")
        session.engine.change_control(borrowed.object_id, "B")
        enemy = self.add(session.engine, "Generic Bound Body", seat="C", ref="other-sacrifice")
        reserve = self.add(session.engine, "Generic Bound Plains", zone="graveyard", ref="existing-permanent")
        hidden = self.add(session.engine, "Generic Bound Body", zone="hand", seat="D", ref="private-rise-control")
        self.prepare(session, mana={"C": 2, "B": 1, "G": 1})
        self.assert_closed(session, spell)
        self.checkpoint(session)
        self.cast(session, "A", spell)
        return session, own, borrowed, enemy, reserve, hidden

    def choose_sacrifice(self, session, seat, card):
        self.assertEqual(["pilot:" + seat], list(session.pending_principals()))
        choice = {"action_id": "choose", "cards": [card.ref]}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:D", choice).ok)
        self.assertFalse(session.act("pilot:" + seat, {"action_id": "choose", "cards": []}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:" + seat, choice)
        self.assertTrue(accepted.ok, accepted.summary)

    def test_original_group_sacrifices_simultaneously_and_return_excludes_only_casters_creature(self):
        session, own, borrowed, enemy, reserve, hidden = self.setup_game(594111, caster_has_creature=True)
        self.resolve(session)
        self.choose_sacrifice(session, "A", own)
        self.assertEqual("battlefield", session.state.cards[own.object_id].zone)
        self.assertEqual({"A": [own.ref]}, session.packet("pilot:B", full=True)["decision"]["ctx"]["prior_public_choices"])
        session = self.replay(session, load=True)
        self.choose_sacrifice(session, "B", borrowed)
        self.assertEqual("battlefield", session.state.cards[borrowed.object_id].zone)
        self.assertEqual({"A": [own.ref], "B": [borrowed.ref]},
                         session.packet("pilot:C", full=True)["decision"]["ctx"]["prior_public_choices"])
        self.choose_sacrifice(session, "C", enemy)
        self.assertTrue(all(session.state.cards[card.object_id].zone == "graveyard"
                            for card in (own, borrowed, enemy)))
        self.assertEqual(["pilot:A"], list(session.pending_principals()))
        self.assertNotIn(hidden.ref, json.dumps(session.packet("pilot:A", full=True)))
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        for ref in (own.ref, enemy.ref):
            rejected = session.act("pilot:A", {"action_id": "choose", "card": ref})
            self.assertFalse(rejected.ok, rejected.summary)
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", {"action_id": "choose", "card": borrowed.ref})
        self.assertTrue(result.ok, result.summary)
        returned = session.state.cards[borrowed.object_id]
        self.assertEqual(("battlefield", "A"), (returned.zone, returned.controller))
        self.assertEqual("graveyard", session.state.cards[reserve.object_id].zone)
        self.replay(session, load=True)

    def test_other_players_actual_sacrifices_do_not_grant_a_return_to_caster_without_payment(self):
        session, _own, borrowed, enemy, reserve, _hidden = self.setup_game(594112, caster_has_creature=False)
        self.resolve(session)
        self.choose_sacrifice(session, "B", borrowed)
        self.choose_sacrifice(session, "C", enemy)
        self.assertEqual("priority", session.state.pending_decision.kind)
        self.assertEqual("graveyard", session.state.cards[reserve.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[borrowed.object_id].zone)
        self.replay(session, load=True)

    def test_permanent_return_accepts_a_land_or_can_be_declined(self):
        for return_land in (True, False):
            with self.subTest(return_land=return_land):
                session, own, borrowed, enemy, reserve, _hidden = self.setup_game(
                    594113 + return_land, caster_has_creature=True,
                )
                self.resolve(session)
                for seat, card in (("A", own), ("B", borrowed), ("C", enemy)):
                    self.choose_sacrifice(session, seat, card)
                choice = {"action_id": "choose", "card": reserve.ref if return_land else None}
                result = session.act("pilot:A", choice)
                self.assertTrue(result.ok, result.summary)
                expected_zone = "battlefield" if return_land else "graveyard"
                self.assertEqual(expected_zone, session.state.cards[reserve.object_id].zone)
                self.replay(session, load=True)

    def test_group_return_depends_on_the_complete_printed_group_sacrifice(self):
        card = self.db.lookup("Rise of the Witch-king", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(card, **options).status)
        with patch("quorune.compiler.resolution_effect_templates.any_number_sacrifice_template",
                   return_value=None):
            changed = compile_oracle_card(card, **options)
        self.assertNotEqual("exact", changed.status)
        self.assertTrue(changed.material_residuals)


class GroupedCreatureWalkerHandReturnTests(InheritedNativeFixture, unittest.TestCase):
    SOURCE = "Pay the River Toll"
    WALKER = "Vela of the River Road"
    CREATURE = "Brookside Yowler"
    MATERIAL = (
        "Each player sacrifices a creature or planeswalker of their choice. If you sacrificed a permanent this way, "
        "you may return another permanent card from your graveyard to your hand."
    )

    choose_sacrifice = GroupedSacrificePermanentReturnNativeTests.choose_sacrifice

    @classmethod
    def setUpClass(cls):
        from tempfile import TemporaryDirectory

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        commander = "Generic Bound Commander"
        basics = "Generic Bound Plains"
        records = [row for row in base["cards"] if row["name"] in {commander, basics}]

        def row(index, name, kind, text="", stats=(None, None), loyalty=None):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{929500 + index:012d}",
                    "name": name, "type_line": kind, "oracle_text": text, "mana_cost": "{W}", "cmc": 1,
                    "colors": ["W"], "color_identity": ["W"], "power": stats[0], "toughness": stats[1],
                    "loyalty": loyalty, "keywords": []}

        records.extend((
            row(0, cls.SOURCE, "Sorcery", cls.MATERIAL),
            row(1, cls.WALKER, "Legendary Planeswalker — Vela", loyalty="3"),
            row(2, cls.CREATURE, "Creature — Cat", stats=("1", "2")),
        ))
        document = folder / "original-sacrifice-hand-return.json"
        document.write_text(json.dumps({**base, "cards": records, "rulings": []}), encoding="utf-8")
        path = folder / "original-sacrifice-hand-return.sqlite3"
        build_fixture_database([document], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Independent grouped hand return", [
            DeckEntry(commander, 1, "commander"), DeckEntry(basics, 30),
        ], [commander])

    def test_hand_return_has_distinct_destination_and_commit_revision(self):
        from quorune.rules.any_number_sacrifice import ANY_NUMBER_SACRIFICE_FIELD, any_number_sacrifice_parts
        from quorune.rules.committed_sacrifice_permanent_return import (
            HAND_CAPABILITY, HAND_CHOICE_VERSION, HAND_COMMIT_VERSION, HAND_DOMAIN,
            sacrifice_then_permanent_return_effect,
        )

        card = self.db.lookup(self.SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        exact = compile_oracle_card(card, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        node, = exact.faces[0].nodes
        effect, = node.effects
        self.assertIsNone(node.target_schema)
        self.assertIn(HAND_CAPABILITY, node.capability_dependencies)
        domain, recipe = any_number_sacrifice_parts(effect)
        self.assertEqual(HAND_DOMAIN, domain)
        self.assertEqual(HAND_COMMIT_VERSION, effect[ANY_NUMBER_SACRIFICE_FIELD]["schema_version"])
        self.assertEqual(HAND_CHOICE_VERSION, recipe["selection"]["schema_version"])
        self.assertNotEqual(sacrifice_then_permanent_return_effect(), effect)
        bad = {**effect, ANY_NUMBER_SACRIFICE_FIELD: {**effect[ANY_NUMBER_SACRIFICE_FIELD], "schema_version": 6}}
        with self.assertRaises(ValueError):
            any_number_sacrifice_parts(bad)
        with patch("_quorune_rules_native.native_grouped_permanent_return_hand_text", return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)

    def test_group_sacrifices_actual_planeswalker_and_returns_different_owned_card_to_hand(self):
        for owns_payment in (False, True):
            with self.subTest(owns_payment=owns_payment):
                game = self.session(929500 + owns_payment)
                spell = self.add(game.engine, self.SOURCE, zone="hand", ref="independent-river-toll")
                walker = self.add(game.engine, self.WALKER, ref="resolving-controller-walker") if owns_payment else None
                borrowed = self.add(game.engine, self.CREATURE, ref="foreign-controlled-own-card")
                game.engine.change_control(borrowed.object_id, "B")
                foreign = self.add(game.engine, self.CREATURE, seat="C", ref="unrelated-foreign-creature")
                old = self.add(game.engine, "Generic Bound Plains", zone="graveyard", ref="previous-owned-permanent")
                if walker is not None:
                    walker.counters["loyalty"] = 3
                self.assert_closed(game, spell)
                self.prepare(game, mana={"W": 1})
                self.checkpoint(game)
                self.cast(game, "A", spell)
                self.assertEqual("choice.apnap", self.resolve(game).kind)
                if walker is not None:
                    self.choose_sacrifice(game, "A", walker)
                    self.assertEqual("battlefield", game.state.cards[walker.object_id].zone)
                self.choose_sacrifice(game, "B", borrowed)
                self.assertEqual("battlefield", game.state.cards[borrowed.object_id].zone)
                game = self.replay(game, load=True)
                self.choose_sacrifice(game, "C", foreign)
                if walker is None:
                    self.assertEqual("priority", game.state.pending_decision.kind)
                    self.assertEqual("graveyard", game.state.cards[borrowed.object_id].zone)
                else:
                    self.assertEqual("graveyard", game.state.cards[walker.object_id].zone)
                    self.assertEqual("graveyard", game.state.cards[borrowed.object_id].zone)
                    self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                    self.assertEqual(game.state.cards[walker.object_id].zone_timestamp,
                                     game.state.cards[foreign.object_id].zone_timestamp)
                    game = self.replay(game, load=True)
                    before = authoritative_state_hash(game.state)
                    for ref in (walker.ref, foreign.ref):
                        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "card": ref}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    returned = game.act("pilot:A", {"action_id": "choose", "card": borrowed.ref})
                    self.assertTrue(returned.ok, returned.summary)
                    self.assertEqual("hand", game.state.cards[borrowed.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[old.object_id].zone)
                self.replay(game, load=True)

    def test_sequential_opponent_nontoken_enchantment_then_creature_sacrifice_compiles_closed(self):
        from quorune.compiler.affected_player_sacrifice_templates import (
            fixed_affected_player_sacrifice_effect_template,
            fixed_affected_player_sacrifice_predicate_is_closed,
        )
        from quorune.compiler.fixed_effect_clause_sequences import fixed_effect_clause_sequence_template
        from quorune.object_predicate import ObjectQuerySpec

        enchantment = ObjectQuerySpec(zones=("battlefield",), types_all=("enchantment",), token=False)
        creature = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), token=False)
        land = ObjectQuerySpec(zones=("battlefield",), types_all=("land",), token=False)
        self.assertTrue(fixed_affected_player_sacrifice_predicate_is_closed(enchantment.to_dict()))
        self.assertFalse(fixed_affected_player_sacrifice_predicate_is_closed(land.to_dict()))

        def compile_clause(text):
            tmpl = fixed_affected_player_sacrifice_effect_template(text)
            return tmpl.compiled() if tmpl is not None else (None, (), None, ())

        seq = fixed_effect_clause_sequence_template(
            "Each opponent sacrifices a nontoken enchantment of their choice, "
            "then sacrifices a nontoken creature of their choice.",
            compile_clause=compile_clause,
        )
        self.assertIsNotNone(seq)
        first, second = seq.compiled()[1]
        self.assertEqual("choose_cards_apnap", first["op"])
        self.assertEqual("choose_cards_apnap", second["op"])
        self.assertEqual(enchantment.to_dict(), first["predicate"])
        self.assertEqual(creature.to_dict(), second["predicate"])
        self.assertIsNone(seq.compiled()[2])
