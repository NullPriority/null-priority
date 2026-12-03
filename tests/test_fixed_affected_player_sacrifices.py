from __future__ import annotations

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
    value = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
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
        value = json.loads(REGISTRY_PATH.read_text(encoding='utf-8'))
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
            "Target player sacrifices an attacking creature of their choice.",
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
                value = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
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
        with patch("quorune.rules.repeated_apnap_payment.payment_round_node_capabilities", return_value=()):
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
        with patch("quorune.rules.repeated_apnap_payment.payment_round_node_capabilities", return_value=()):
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


class LifeHistoryEndStepSacrificeReturnTests(InheritedNativeFixture, unittest.TestCase):
    TEXT = (
        "At the beginning of your end step, if you gained one or more life this turn, "
        "each opponent sacrifices one creature of their choice and return up to one "
        "target creature card from your graveyard to your hand."
    )

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixture = root / "end-step-history-probe.json"
        rows = (
            ("Salt Basin", "Basic Land — Plains", ""),
            ("Lantern Warden", "Legendary Creature — Scout", ""),
            ("Silt Steward", "Creature — Advisor", cls.TEXT),
            ("Glaze Sentinel", "Creature — Scout", ""),
            ("Evening Draught", "Instant", "You gain 2 life."),
            ("A Bitter Tally", "Instant", "You lose 3 life."),
        )
        records = []
        for index, (name, type_line, text) in enumerate(rows, 1):
            card = {
                "oracle_id": f"00000000-0000-4000-8000-0000002062{index:02}",
                "name": name, "type_line": type_line, "oracle_text": text,
                "keywords": [], "mana_cost": "{0}", "cmc": 0, "legalities": {"commander": "legal"},
            }
            if "Creature" in type_line:
                card.update(power="2", toughness="3")
            records.append(card)
        fixture.write_text(json.dumps({"schema_version": 1, "cards": records}), encoding="utf-8")
        database = root / "end-step-history-probe.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Lantern delegates", [DeckEntry("Lantern Warden", 1, "commander"), DeckEntry("Salt Basin", 30)],
            ["Lantern Warden"],
        )

    def _scene(self, seed, *, source_zone="battlefield"):
        session = self.session(seed)
        source = self.add(session.engine, "Silt Steward", zone=source_zone)
        target = self.add(session.engine, "Glaze Sentinel", zone="graveyard", ref="graveyard-return")
        gain = self.add(session.engine, "Evening Draught", zone="hand")
        loss = self.add(session.engine, "A Bitter Tally", zone="hand")
        victims = {
            seat: self.add(session.engine, "Glaze Sentinel", seat=seat, ref=f"entrant-{seat}")
            for seat in "BCD"
        }
        self.assert_closed(session, source)
        self.prepare(session)
        for player in session.state.players.values():
            player.max_hand_size = 20
        self.checkpoint(session)
        return session, source, target, gain, loss, victims

    def _cast_and_resolve(self, session, card):
        self.cast(session, "A", card)
        self.assertIsNone(self.resolve(session))

    def _choose_sacrifices(self, session, victims, target, *, returned):
        decision = self.resolve(session)
        self.assertEqual("choice.apnap", decision.kind)
        for seat, victim in victims.items():
            self.assertEqual([f"pilot:{seat}"], list(session.pending_principals()))
            self.assertEqual({"battlefield"}, {session.state.cards[card.object_id].zone for card in victims.values()})
            self.assertEqual("graveyard", session.state.cards[target.object_id].zone)
            command = {"action_id": "choose", "cards": [victim.ref]}
            before = authoritative_state_hash(session.state)
            self.assertFalse(session.act("pilot:A", command).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            session = self.replay(session, load=True)
            result = session.act(f"pilot:{seat}", command)
            self.assertTrue(result.ok, result.summary)
        self.assertEqual({"graveyard"}, {session.state.cards[card.object_id].zone for card in victims.values()})
        self.assertEqual("hand" if returned else "graveyard", session.state.cards[target.object_id].zone)
        self.replay(session, load=True)

    def test_life_history_end_step_return_resumes_apnap_after_departed_source(self):
        session, source, target, gain, loss, victims = self._scene(206201)
        self._cast_and_resolve(session, gain)
        self._cast_and_resolve(session, loss)
        self.assertEqual(39, session.state.players["A"].life)
        self.target(session, "A", [target.ref])
        session = self.replay(session, load=True)
        session.engine.move_card(source.object_id, "hand", reason="Prepare departed source")
        self.checkpoint(session)
        self._choose_sacrifices(session, victims, target, returned=True)

    def test_life_history_end_step_return_keeps_optional_target_and_illegal_target_distinct(self):
        for selection in ("zero", "stale"):
            with self.subTest(selection=selection):
                session, source, target, gain, _, victims = self._scene(206203 + (selection == "stale"))
                self._cast_and_resolve(session, gain)
                self.target(session, "A", [target.ref] if selection == "stale" else [])
                if selection == "zero":
                    self._choose_sacrifices(session, victims, target, returned=False)
                    continue
                session.engine.move_card(target.object_id, "exile", reason="Prepare illegal target")
                self.checkpoint(session)
                self.assertIsNone(self.resolve(session))
                self.assertEqual({"battlefield"}, {session.state.cards[card.object_id].zone for card in victims.values()})
                self.assertEqual("exile", session.state.cards[target.object_id].zone)
                self.replay(session, load=True)

    def test_life_history_end_step_return_requires_this_turn_positive_life(self):
        session, source, _, gain, loss, victims = self._scene(206206, source_zone="hand")
        self._cast_and_resolve(session, gain)
        for _ in "BCDA":
            turn = session.state.turn_sequence
            self.until(session, lambda active: active.state.turn_sequence > turn)
        self.assertEqual("A", session.state.active_player)
        self.until(session, lambda active: active.state.step == "main"
                   and active.state.pending_decision.kind == "priority")
        self._cast_and_resolve(session, source)
        self._cast_and_resolve(session, loss)
        self.until(session, lambda active: active.state.step == "end_step")
        self.assertFalse(any(item.source_object_id == source.object_id for item in session.state.stack))
        self.assertEqual({"battlefield"}, {session.state.cards[card.object_id].zone for card in victims.values()})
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


class CountedDeclinedSacrificeTests(InheritedNativeFixture, unittest.TestCase):
    """CR 101.4, 118.11–12, 608.2c/e, and 701.21."""

    SOURCE = "Murk Ledger"
    ORACLE_ID = "c81a6281-0410-4409-bf91-6750776142c2"
    OPENING = "At the beginning of your end step, each opponent may sacrifice a nontoken creature of their choice."
    BODY = (f"{OPENING} Each opponent who did not sacrifice a creature loses 3 life "
            "for each instant or sorcery card in your graveyard.")
    FOLDS = ("Estuary Clearance // Brackish Sentry", "Floodplain Clearance // Saltmarsh Sentry")
    PROFILE = "commander_review"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        scratch = Path(cls.temporary.name)
        fixture = scratch / "murk-ledger-witnesses.json"
        defaults = {"layout": "normal", "legalities": {"commander": "legal"}, "mana_cost": "{0}", "cmc": 0}
        cards = [
            {"name": cls.SOURCE, "oracle_id": cls.ORACLE_ID, "type_line": "Creature",
             "mana_cost": "{2}{B}", "cmc": 3, "oracle_text": cls.BODY, "power": "2", "toughness": "4",
             "colors": ["B"], "color_identity": ["B"]},
            {"name": "Ledger Survey", "oracle_id": "eae1b534-ba18-48cd-935e-0997bbe8c3db",
             "type_line": "Sorcery", "oracle_text": "Draw three cards."},
            {"name": "Slate Otter", "oracle_id": "8bcbdf1c-e7ff-4735-83f0-76aa3ce6297c",
             "type_line": "Creature", "power": "2", "toughness": "3"},
        ]
        for name, identity, redirect in zip(cls.FOLDS, (
                "7ab40af3-1bd7-4c55-a845-2bb948a2d33c", "4dd5e89b-cc30-4265-bafd-65ec5d248156"),
                (False, True), strict=True):
            front, back = name.split(" // ")
            replacement = (f"If {back} would be put into a graveyard from anywhere, exile it instead.\n"
                           f"If {back} would be put into a graveyard from anywhere, reveal {back} and shuffle it "
                           "into its owner's library instead.")
            cards.append({"name": name, "oracle_id": identity, "layout": "modal_dfc",
                          "type_line": "Sorcery // Creature", "mana_cost": "", "cmc": 2,
                          "color_identity": ["U", "G"], "card_faces": [
                              {"name": front, "type_line": "Sorcery", "mana_cost": "{1}{U}",
                               "oracle_text": "Draw a card.", "colors": ["U"]},
                              {"name": back, "type_line": "Creature", "mana_cost": "{1}{G}",
                               "oracle_text": replacement if redirect else "", "colors": ["G"],
                               "power": "1", "toughness": "3"},
                          ]})
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [defaults | card for card in cards],
                                      "rulings": []}), encoding="utf-8")
        database = scratch / "murk-ledger.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Murk Ledger contract", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_counted_declines_require_the_full_end_step_trigger_and_preserve_fixed_payment_wire(self):
        from dataclasses import replace

        current = replace(synthetic_record(self.BODY, name=self.SOURCE, type_line="Creature",
                                           oracle_id_suffix=701_216_301), oracle_id=self.ORACLE_ID,
                          mana_cost="{2}{B}", mana_value=3, toughness="4")
        settings = {"capability_registry": self.registry, "capability_profile": self.PROFILE}
        result = compile_oracle_card(current, **settings)
        self.assertEqual("exact", result.status, result.material_residuals)
        trigger, = result.faces[0].nodes
        self.assertEqual(self.BODY, self.BODY[trigger.span.start:trigger.span.end])
        self.assertEqual("step.begin", trigger.event)
        self.assertIsNone(trigger.target_schema)
        self.assertIn("choice.apnap.nontoken_sacrifice_or_graveyard_life_loss", trigger.capability_dependencies)
        payment, = trigger.effects
        self.assertEqual(("choose_cards_apnap", "opponents", "battlefield", 1, "sacrifice"),
                         tuple(payment[key] for key in ("op", "players", "zone", "count", "then")))
        self.assertIs(payment["predicate"]["token"], False)
        legacy = compile_oracle_card(replace(current, oracle_text=(
            "At the beginning of your end step, each opponent loses 3 life unless they sacrifice a nontoken "
            "creature of their choice."
        )), **settings)
        self.assertEqual("exact", legacy.status, legacy.material_residuals)
        fixed, = legacy.faces[0].nodes[0].effects
        self.assertEqual(3, fixed["declined_life_loss"])
        self.assertNotEqual(fixed, payment)
        for body in (self.BODY.replace("your end step", "each end step"),
                     self.BODY.replace("instant or sorcery", "instant or creature"),
                     self.BODY + " Rewrite all payments."):
            with self.subTest(body=body):
                self.assertNotEqual("exact", compile_oracle_card(replace(current, oracle_text=body), **settings).status)

    def scene(self, seed, *, mode):
        from quorune.turn_step_owner import TURN_STEPS

        game = self.session(seed)
        source = self.add(game.engine, self.SOURCE)
        self.assert_closed(game, source)
        name = self.FOLDS[mode == "redirected"]
        borrowed = self.add(game.engine, name, ref="murk-borrowed")
        borrowed.active_face = name.split(" // ")[1]
        game.engine.change_control(borrowed.object_id, "B", reason="Fixture lends the permanent face")
        candidate = self.add(game.engine, "Slate Otter", seat="C", ref="murk-candidate")
        self.add(game.engine, "Slate Otter", seat="D", ref="murk-decliner")
        private = self.add(game.engine, "Slate Otter", seat="C", zone="hand", ref="murk-private")
        token, = game.engine.create_token("B", name="Murk decoy", characteristics={
            "type_line": "Token Creature", "power": "1", "toughness": "1",
        })
        self.add(game.engine, "Ledger Survey", seat="C", zone="graveyard", ref="murk-other-grave")
        self.add(game.engine, "Generic Bound Plains", zone="graveyard", ref="murk-own-nonspell")
        if mode != "zero":
            self.add(game.engine, "Ledger Survey", zone="graveyard", ref="murk-own-sorcery")
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        game.state.phase_index = TURN_STEPS.index(("postcombat_main", "main"))
        game.engine._enter_step()
        game.engine.pump()
        self.checkpoint(game)
        self.until(game, lambda current: current.state.pending_decision.kind == "choice.apnap")
        self.assertEqual(["pilot:B"], game.pending_principals())
        return game, borrowed, candidate, private, token

    def select(self, game, seat, *cards):
        self.assertEqual(["pilot:" + seat], game.pending_principals())
        result = game.act("pilot:" + seat, {"action_id": "choose", "cards": list(cards)})
        self.assertTrue(result.ok, result.summary)

    @staticmethod
    def losses(game):
        return [event for event in game.state.events if event.code == "effect.life"]

    def test_lawful_payment_and_concurrent_decliner_loss_depend_on_post_movement_graveyard(self):
        for mode, expected in (("ordinary", (40, 40, 34, 34)), ("redirected", (40, 40, 40, 37))):
            with self.subTest(mode=mode):
                game, borrowed, candidate, private, token = self.scene(701216440 + len(mode), mode=mode)
                scope = game.packet("pilot:B", full=True)["decision"]["ctx"]
                self.assertEqual([borrowed.ref], scope["options"])
                for viewer in "ABD":
                    self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
                initial = authoritative_state_hash(game.state)
                for seat, refs in (("C", [borrowed.ref]), ("B", [candidate.ref]),
                                   ("B", [private.ref]), ("B", [token]), ("B", [borrowed.ref, borrowed.ref])):
                    rejected = game.act("pilot:" + seat, {"action_id": "choose", "cards": refs})
                    self.assertFalse(rejected.ok, rejected.summary)
                    self.assertEqual(initial, authoritative_state_hash(game.state))
                self.select(game, "B", borrowed.ref)
                game = self.replay(game, load=True)
                self.select(game, "C", *([candidate.ref] if mode == "redirected" else []))
                self.assertEqual(["battlefield", "battlefield"], [game.state.cards[card.object_id].zone
                                                                        for card in (borrowed, candidate)])
                self.assertFalse(self.losses(game))
                self.select(game, "D")
                if mode == "redirected":
                    pending = game.state.pending_decision
                    self.assertEqual(("replacement.order", ["B"]), (pending.kind, pending.actors))
                    self.assertEqual(["battlefield", "battlefield"], [game.state.cards[card.object_id].zone
                                                                    for card in (borrowed, candidate)])
                    self.assertFalse(self.losses(game))
                    choice, = [row["id"] for row in game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
                               if "exile instead" in row["label"]]
                    command = {"action_id": "choose", "replacement": choice}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    accepted = game.act("pilot:B", command)
                    self.assertTrue(accepted.ok, accepted.summary)
                current = game.state.cards[borrowed.object_id]
                self.assertEqual("exile" if mode == "redirected" else "graveyard", current.zone)
                self.assertEqual("A", current.owner)
                self.assertEqual(expected, tuple(game.state.players[seat].life for seat in "ABCD"))
                sacrifice, = (event for event in game.state.events if event.code == "choice.sacrifice")
                self.assertEqual((borrowed.ref, candidate.ref) if mode == "redirected" else (borrowed.ref,),
                                 tuple(sacrifice.details["objects"]))
                if mode == "redirected":
                    paid_second = game.state.cards[candidate.object_id]
                    self.assertEqual("graveyard", paid_second.zone)
                    self.assertEqual(current.zone_timestamp, paid_second.zone_timestamp)
                loss, = self.losses(game)
                self.assertEqual(("D",) if mode == "redirected" else ("C", "D"), tuple(loss.details["players"]))
                self.assertLess(sacrifice.event_id, loss.event_id)
                self.replay(game, load=True)

    def test_zero_post_movement_count_collects_declines_without_a_life_event(self):
        game, borrowed, candidate, _, _ = self.scene(701216470, mode="zero")
        for seat in "BCD":
            self.select(game, seat)
        self.assertEqual(["battlefield", "battlefield"], [game.state.cards[card.object_id].zone
                                                                for card in (borrowed, candidate)])
        self.assertEqual((40, 40, 40, 40), tuple(game.state.players[seat].life for seat in "ABCD"))
        self.assertFalse(self.losses(game))
        self.replay(game, load=True)

    def test_zero_count_kills_an_omitted_life_batch_guard(self):
        import inspect
        from types import SimpleNamespace

        from quorune.apnap_object_payment import counted_decline_loss
        from quorune.semantic_choices import life_intent_commit as owner
        from quorune.semantic_runtime.life_batch_intent import LifeLossBatchIntent

        host = SimpleNamespace(active_seats=("A", "B", "C", "D"))
        intent = LifeLossBatchIntent("A", ("C", "D"), counted_decline_loss(3, stack_ref="S1"),
                                     "Synthetic counted decline", "murk-ledger")
        apply_loss = owner.apply_life_loss_batch_intent
        implementation = inspect.getsource(apply_loss)
        guard = "if amount == 0:"
        self.assertEqual(1, implementation.count(guard))
        with patch.object(owner, "resolve_counted_decline_amount", return_value=0), patch(
            "quorune.effect_runtime.life_effects._commit", side_effect=AssertionError("Zero reached life mutation"),
        ) as commit:
            self.assertEqual(0, apply_loss(host, intent))
            commit.assert_not_called()
            mutant_scope = dict(vars(owner))
            exec(compile(implementation.replace(guard, "if False:"), "<mutate-zero-life-batch>", "exec"), mutant_scope)
            with self.assertRaisesRegex(AssertionError, "Zero reached life mutation"):
                mutant_scope[apply_loss.__name__](host, intent)
