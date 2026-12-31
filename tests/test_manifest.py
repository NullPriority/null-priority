from __future__ import annotations
from quorune.carddb import CardDatabase
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import unittest

from quorune.carddb import CardRecord
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from native_database_fixture import native_database_teardown
from fixture_db_support import attach_fixture_db_deck


def manifest_record(text: str) -> CardRecord:
    return CardRecord(oracle_id='00000000-0000-4000-8000-000000311100', name='Generic Manifest Instruction',
        mana_cost='{G}', mana_value=1, type_line='Sorcery', oracle_text=text,
        power=None, toughness=None, loyalty=None, defense=None, colors=('G',), color_identity=('G',),
        keywords=(), produced_mana=(), layout='normal', released_at='2026-01-01',
        legalities={'commander': 'legal'}, faces=(), raw={})


class ManifestCompilerTests(unittest.TestCase):
    def test_manifest_activation_and_face_pair_bind_only_complete_source_owned_shapes(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune.compiler.fixed_public_multi_event_bindings import fixed_public_multi_event_binding_spec
        from quorune.rules.event_subscriptions import FixedEventSubscriptionSet

        registry = load_default_capability_registry()
        line = "{3}{W}: Manifest the top card of your library."
        card = replace(manifest_record(line), mana_cost="{W}", type_line="Enchantment")
        ir = compile_oracle_card(card, capability_registry=registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(("activated_ability", "activate"), (node.kind, node.event))
        self.assertEqual(({"op": "manifest_card", "player": "$controller", "mode": "top"},), node.effects)
        self.assertIn("keyword_action.manifest.card", node.capability_dependencies)
        self.assertNotEqual("exact", compile_oracle_card(
            replace(card, oracle_text=line.replace("your library", "that player's library")),
            capability_registry=registry,
        ).status)

        paired = ("Whenever a face-down permanent you control enters and whenever this creature or another permanent "
                  "you control is turned face up, put a +1/+1 counter on this creature.")
        spec = fixed_public_multi_event_binding_spec(paired)
        subscriptions = FixedEventSubscriptionSet.from_condition(spec.condition).subscriptions
        self.assertEqual(("permanent.enter", "permanent.turned_face_up"), tuple(child.event for child in subscriptions))
        self.assertIn("trigger.event.face_down_entry", spec.capabilities)
        self.assertIsNone(fixed_public_multi_event_binding_spec(paired.replace("on this creature", "on it")))
        with patch("quorune.compiler.fixed_public_multi_event_bindings._face_transition_pair_spec", return_value=None):
            self.assertIsNone(fixed_public_multi_event_binding_spec(paired))

    def test_face_transition_subscriptions_bind_distinct_public_facts_and_runtime_authority(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.compiler.fixed_public_event_trigger_bindings import _face_transition_spec
        from quorune.face_up_effect_model import FACE_DOWN_ENTRY_CAPABILITY, TURN_FACE_UP_ACTOR_CAPABILITY
        from quorune.semantics import SemanticProgram

        registry = load_default_capability_registry()
        deps = ("trigger.effect.fixed_event",)
        for line, capability in (
            ("Whenever a face-down creature you control enters, draw a card.", FACE_DOWN_ENTRY_CAPABILITY),
            ("Whenever you turn a permanent face up, draw a card.", TURN_FACE_UP_ACTOR_CAPABILITY),
        ):
            spec = _face_transition_spec(line)
            self.assertIn(capability, spec.capabilities)
            program = SemanticProgram("fixture:face-transition", "Face transition", event=spec.event,
                event_condition=spec.condition, active_zone="battlefield", capability_dependencies=deps,
                capability_closure=registry.closure(deps, profile="commander_review").to_dict())
            binding = bind_semantic_program_runtime(program, capability_registry=registry, profile="commander_review")
            self.assertIn("capability:undeclared_runtime_dependency:" + capability, binding["blockers"])
            forged = replace(program, event="permanent.leave")
            binding = bind_semantic_program_runtime(forged, capability_registry=registry, profile="commander_review")
            self.assertTrue(any("closed battlefield subscription" in blocker for blocker in binding["blockers"]))
        self.assertIsNone(_face_transition_spec("Whenever a face-down creature an opponent controls enters, draw a card."))
        with patch("quorune.compiler.fixed_public_event_trigger_bindings.re.fullmatch", return_value=None):
            with self.assertRaises(AssertionError):
                self.assertIsNotNone(_face_transition_spec("Whenever you turn a permanent face up, draw a card."))

    def test_manifest_equipment_entry_requires_its_own_capability_and_closed_trigger(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune.card_programs import bind_semantic_program_runtime
        from quorune.manifest import MANIFEST_ATTACHMENT_CAPABILITY, MANIFEST_ATTACHMENT_RESULT, MANIFEST_ATTACHMENT_VERSION
        from quorune.rules.manifest_shapes import manifest_result_payload_dependencies
        from quorune.semantics import SemanticProgram

        body = "manifest dread, then attach this Equipment to that creature."
        text = f"When this Equipment enters, {body}"
        card = replace(manifest_record(text), type_line="Artifact — Equipment")
        registry = load_default_capability_registry()

        def compile_line(line):
            return compile_oracle_card(replace(card, oracle_text=line), capability_registry=registry)

        ir = compile_line(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(text, node.text)
        self.assertEqual("permanent.enter.self", node.event)
        self.assertEqual(1, node.effects[0][MANIFEST_ATTACHMENT_VERSION])
        self.assertNotEqual("exact", compile_line(text.replace("that creature", "target creature")).status)
        self.assertNotEqual("exact", compile_line(text.replace("enters", "leaves the battlefield")).status)
        with patch("quorune.compiler.manifest_templates.manifest_equipment_entry_template", return_value=None):
            self.assertNotEqual("exact", compile_line(text).status)
        deps = tuple(cap for cap in node.capability_dependencies if cap != MANIFEST_ATTACHMENT_CAPABILITY)
        forged = SemanticProgram("fixture:manifest-attachment", "Manifest attachment", effects=list(node.effects),
                                 active_zone="battlefield", event=node.event, capability_dependencies=deps,
                                 capability_closure=registry.closure(deps, profile="commander_review").to_dict())
        result = bind_semantic_program_runtime(forged, capability_registry=registry, profile="commander_review")
        self.assertIn("capability:undeclared_runtime_dependency:" + MANIFEST_ATTACHMENT_CAPABILITY, result["blockers"])
        wrapper = {"op": "offer_optional_effect", "player": "$controller", "effects": list(node.effects)}
        deps = (*node.capability_dependencies, "effect.choice.optional_fixed")
        bundled = replace(forged, effects=[wrapper], capability_dependencies=deps,
                          capability_closure=registry.closure(deps, profile="commander_review").to_dict())
        result = bind_semantic_program_runtime(bundled, capability_registry=registry, profile="commander_review")
        self.assertTrue(any("Manifest" in blocker for blocker in result["blockers"]))
        with self.assertRaises(ValueError):
            manifest_result_payload_dependencies({"op": "attach", MANIFEST_ATTACHMENT_RESULT: {}})

    def test_manifest_result_counter_and_top_two_productions_have_closed_shapes(self):
        from dataclasses import replace
        from unittest.mock import patch

        from quorune.manifest import MANIFEST_COUNTERS_CAPABILITY, MANIFEST_TOP_TWO_CAPABILITY
        from quorune.query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
        from quorune.rules.manifest_shapes import manifest_result_payload_dependencies

        registry = load_default_capability_registry()
        text = "Manifest the top card of your library, then put X +1/+1 counters on it."
        card = replace(manifest_record(text), mana_cost="{X}{G}{G}", mana_value=2)
        ir = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(MANIFEST_COUNTERS_CAPABILITY, node.capability_dependencies)
        self.assertIn(DECLARED_AMOUNT_CAPABILITY, node.capability_dependencies)
        targeted = compile_oracle_card(
            replace(card, oracle_text=text.replace("on it", "on target creature")),
            capability_registry=registry,
        )
        self.assertEqual("exact", targeted.status, targeted.material_residuals)
        targeted_node, = targeted.faces[0].nodes
        self.assertNotIn(MANIFEST_COUNTERS_CAPABILITY, targeted_node.capability_dependencies)
        manifest, counters = targeted_node.effects
        self.assertEqual("manifest_card", manifest["op"])
        self.assertEqual("place_counters", counters["op"])
        self.assertEqual("$target.0", counters["card"])
        for invalid in (text.replace("X", "five"), text.replace("X", "half X")):
            self.assertNotEqual("exact", compile_oracle_card(replace(card, oracle_text=invalid),
                                capability_registry=registry).status)
        with patch("quorune.compiler.manifest_templates._manifest_counter_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=registry).status)
        top_two = "Manifest the top two cards of your library."
        ir = compile_oracle_card(manifest_record(top_two), capability_registry=registry)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn(MANIFEST_TOP_TWO_CAPABILITY, ir.faces[0].nodes[0].capability_dependencies)
        with self.assertRaises(ValueError):
            manifest_result_payload_dependencies({"op": "place_manifest_result_counters"})

    def test_normal_and_dread_manifest_are_distinct_typed_instructions(self):
        registry = load_default_capability_registry()
        for text, mode in (('Manifest the top card of your library.', 'top'), ('Manifest dread.', 'dread')):
            with self.subTest(mode=mode):
                ir = compile_oracle_card(manifest_record(text), capability_registry=registry, capability_profile='commander_review')
                self.assertEqual('exact', ir.status, ir.material_residuals)
                effect = ir.faces[0].nodes[0].effects[0]
                self.assertEqual('manifest_card', effect['op'])
                self.assertEqual(mode, effect['mode'])
                self.assertEqual(text, ir.faces[0].nodes[0].text)


class ManifestChoiceModelTests(unittest.TestCase):
    def test_manifest_order_retains_original_positions_and_counters_require_the_result(self):
        from types import SimpleNamespace

        from quorune.manifest import MANIFEST_COUNTERS_FIELD
        from quorune.semantic_choices.manifest import ManifestChoiceHandler, ManifestCounterResultHandler

        rows = {ref: SimpleNamespace(ref=ref, logical_object_id=ref + "@1", phased_out=False)
                for ref in ("first", "second", "third")}
        library = ["first", "second", "third"]
        query = SimpleNamespace(library_refs=lambda *_a, **_kw: tuple(library),
                                object=lambda ref, **_kw: rows[ref])
        context = SimpleNamespace(query=query, actor="A", stack_label="Manifest", source_ref="source")
        handler = ManifestChoiceHandler()
        instruction = {"op": "manifest_card", "player": "A", "mode": "top_two"}
        preparation = handler.prepare(instruction, context)
        self.assertEqual(["first", "second"], [intent.object_ref for intent in preparation.preparation_intents])
        library.remove("first")
        resumed = handler.prepare(preparation.continuation_effect, context)
        self.assertEqual(preparation.preparation_intents, resumed.preparation_intents)
        top = {**instruction, "mode": "top", MANIFEST_COUNTERS_FIELD: {"schema_version": 1, "count": 2}}
        prepared = handler.prepare(top, context)
        effect, = prepared.auto_continue.prepend_effects
        followup = ManifestCounterResultHandler()
        self.assertEqual((), followup.prepare(effect, context).preparation_intents)
        rows["second"].logical_object_id = "second@2"
        intent, = followup.prepare(effect, context).preparation_intents
        self.assertEqual((("second",), "+1/+1", 2), (intent.object_refs, intent.counter_name, intent.amount))
        rows["second"].logical_object_id = "second@3"
        self.assertEqual((), followup.prepare(effect, context).preparation_intents)

    def test_manifest_attachment_matches_only_the_committed_incarnations(self):
        from types import SimpleNamespace

        from quorune.manifest import MANIFEST_ATTACHMENT_RESULT, MANIFEST_MARKER, manifest_characteristics
        from quorune.morph import MORPH_FACE_DOWN_ANNOTATION
        from quorune.rules.manifest_shapes import manifested_attachment_is_current

        source = SimpleNamespace(zone="battlefield", phased_out=False, logical_object_id="equipment@1")
        target = SimpleNamespace(zone="battlefield", phased_out=False, face_down=True, logical_object_id="selected@2",
                                 annotations={MANIFEST_MARKER: {"schema_version": 1},
                                              MORPH_FACE_DOWN_ANNOTATION: manifest_characteristics()})
        effect = {"op": "attach", "attachment_kind": "equipment", "source": "equipment", "target": "selected",
                  MANIFEST_ATTACHMENT_RESULT: {"source": "equipment@1", "target": "selected@2"}}
        cards = {"equipment": source, "selected": target}
        self.assertTrue(manifested_attachment_is_current(cards, effect))
        target.zone = "exile"
        self.assertFalse(manifested_attachment_is_current(cards, effect))
        target.zone = "battlefield"
        source.logical_object_id = "equipment@3"
        self.assertFalse(manifested_attachment_is_current(cards, effect))

    def test_manifest_empty_and_single_card_dread_keep_exact_cardinality(self):
        from types import SimpleNamespace
        from quorune.semantic_choices.manifest import ManifestChoiceHandler
        handler = ManifestChoiceHandler()
        query = SimpleNamespace(library_refs=lambda *_a, **_kw: (), object=lambda *_a, **_kw: None)
        context = SimpleNamespace(query=query, actor='A', stack_ref='S1', stack_label='Manifest')
        empty = handler.prepare({'op': 'manifest_card', 'player': 'A', 'mode': 'dread'}, context)
        self.assertIsNone(empty.request)
        self.assertEqual((), empty.preparation_intents)
        row = SimpleNamespace(ref='only', printed_name='Private', logical_object_id='only@0')
        query.library_refs = lambda *_a, **_kw: ('only',)
        query.object = lambda *_a, **_kw: row
        selected = handler.prepare({'op': 'manifest_card', 'player': 'A', 'mode': 'dread'}, context)
        completion = handler.complete(SimpleNamespace(effect=selected.continuation_effect, note='Manifest'), {'card': 'only'}, query)
        self.assertEqual(1, len(completion.intents))
        self.assertTrue(completion.intents[0].manifest_entry)

    def test_manifest_producer_withdrawal_and_malformed_fields_fail_closed(self):
        from unittest.mock import patch
        from quorune.rules.manifest_shapes import manifest_node_capabilities
        effects = ({'op': 'manifest_card', 'player': '$controller', 'mode': 'dread'},)
        self.assertIn('keyword_action.manifest_dread', manifest_node_capabilities(
            effects=effects, target_schema=None, mechanics={'manifest', 'manifest dread'}))
        for changed in ({**effects[0], 'mode': 'unknown'}, {**effects[0], 'player': '$opponent'},
            {**effects[0], 'unknown': True}):
            self.assertEqual((), manifest_node_capabilities(effects=(changed,), target_schema=None, mechanics={'manifest'}))
        with (
            patch('quorune.compiler.resolution_effect_templates._LAZY_IMPORTS__SOURCE_INDEPENDENT_RESOLUTION_TEMPLATE', None),
            patch('quorune.compiler.manifest_templates.manifest_effect_template', return_value=None),
        ):
            self.assertNotEqual('exact', compile_oracle_card(manifest_record('Manifest dread.'),
                capability_registry=load_default_capability_registry()).status)
        import json
        from common import ROOT
        from quorune.rules.capabilities import CapabilityRegistry
        raw = read_capability_registry_document(ROOT / 'quorune/rules/capability-registry.json')
        next(row for row in raw['capabilities'] if row['id'] == 'keyword_action.manifest.card').update(
            status='blocked', blockers=['Manifest authority withdrawn'])
        self.assertNotEqual('exact', compile_oracle_card(manifest_record('Manifest dread.'),
            capability_registry=CapabilityRegistry(raw)).status)

    def test_dread_choice_pins_private_top_cards_and_orders_entry_before_remainder(self):
        from types import SimpleNamespace
        from quorune.semantic_choices.manifest import ManifestChoiceHandler
        from quorune.semantic_choices.model import SemanticChoiceError
        rows = {ref: SimpleNamespace(ref=ref, printed_name='Private ' + ref, logical_object_id=ref + '@0')
            for ref in ('first', 'second')}
        query = SimpleNamespace(library_refs=lambda *_a, **_kw: ('first', 'second'),
            object=lambda ref, **_kw: rows[ref])
        context = SimpleNamespace(query=query, actor='A', stack_ref='S1', stack_label='Manifest dread')
        handler = ManifestChoiceHandler()
        preparation = handler.prepare({'op': 'manifest_card', 'player': 'A', 'mode': 'dread'}, context)
        self.assertEqual('actor_private', preparation.request.choice.visibility)
        continuation = SimpleNamespace(effect=preparation.continuation_effect, note='Manifest dread')
        completed = handler.complete(continuation, {'card': 'second'}, query)
        self.assertTrue(completed.intents[0].manifest_entry)
        self.assertEqual('second', completed.intents[0].object_ref)
        self.assertEqual('graveyard', completed.intents[1].destination)
        self.assertEqual('first', completed.intents[1].object_ref)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {'card': 'foreign'}, query)
        rows['second'].logical_object_id = 'second@1'
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, {'card': 'second'}, query)

    def test_manifest_intent_codec_preserves_legacy_and_rejects_unbound_entry(self):
        from quorune.semantic_runtime.zone_move_intent import ZoneMoveIntent
        from quorune.semantic_choices.intent_replacement import semantic_intent_identity, validate_semantic_intent_identity
        legacy = ZoneMoveIntent(actor='A', object_ref='body', expected_zones=('graveyard',), destination='hand', reason='return')
        kind, identity = semantic_intent_identity(legacy)
        self.assertNotIn('manifest_entry', identity)
        self.assertEqual(identity, validate_semantic_intent_identity(kind, identity))
        manifested = ZoneMoveIntent(actor='A', object_ref='body', expected_zones=('library',), destination='battlefield',
            new_controller='A', reason='manifest', expected_zone_change_counter=0, manifest_entry=True)
        kind, identity = semantic_intent_identity(manifested)
        self.assertTrue(validate_semantic_intent_identity(kind, identity)['manifest_entry'])
        with self.assertRaises(ValueError):
            ZoneMoveIntent(actor='A', object_ref='body', expected_zones=('hand',), destination='battlefield',
                new_controller='A', reason='manifest', expected_zone_change_counter=0, manifest_entry=True)


class ManifestEntryOwnerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        from pathlib import Path
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'manifest.sqlite3'
        import json

        variants = path.with_name("turn-up-variants.json")
        cards = []
        for index, keyword in enumerate(("Morph", "Disguise"), 1):
            cards.append({
                "oracle_id": f"cab17281-65b1-427c-8534-5c489833a44{index}",
                "name": f"Fixture {keyword} Heron",
                "layout": "normal", "type_line": "Creature — Bird",
                "mana_cost": "{G/U}", "cmc": 1, "colors": ["G", "U"],
                "color_identity": ["G", "U"], "power": "1", "toughness": "3",
                "oracle_text": f"{keyword} {{2}}", "keywords": [keyword],
                "legalities": {"commander": "legal"},
            })
        cards.append({
            "oracle_id": "cab17281-65b1-427c-8534-5c489833a443",
            "name": "Fixture Costless Heron", "layout": "normal",
            "type_line": "Creature — Bird", "mana_cost": "", "cmc": 0,
            "colors": [], "color_identity": [], "power": "1", "toughness": "3",
            "oracle_text": "", "keywords": [], "legalities": {"commander": "legal"},
        })
        variants.write_text(json.dumps({"schema_version": 1, "source": "Turn-up fixtures",
                                        "cards": cards, "rulings": []}), encoding="utf-8")
        from fixture_db_support import write_fixture_card_subset
        pile_cards = write_fixture_card_subset(
            ROOT / "tests/fixtures", path.parent, "pinned-ci-backfill-part-01-cards.json",
            {"Jeskai Infiltrator", "Containment Priest", "Invasion of Gobakhan // Lightshield Array"},
        )
        entry_cards = write_fixture_card_subset(
            ROOT / "tests/fixtures", path.parent, "external-entry-tapped-cards.json", {"Orb of Dreams"},
        )
        build_fixture_database([pile_cards, entry_cards, ROOT / 'tests/fixtures/bound-effect-program-cards.json',
            ROOT / 'tests/fixtures/manifest-cards.json', variants, ROOT / 'tests/fixtures/precons-wave2-cards.json'], path)
        cls.db = CardDatabase(path)
        attach_fixture_db_deck(cls, path, 'Manifest', db=cls.db)

    tearDownClass = native_database_teardown()

    from test_bound_effect_programs import BoundEffectProgramRuntimeTests as _Witness
    session = _Witness.session
    add = _Witness.add
    register_fixture_cards_on_add = True
    ready = _Witness.ready
    checkpoint = _Witness.checkpoint
    replay = _Witness.replay
    resolve = _Witness.resolve
    from inherited_composition_fixture import InheritedNativeFixture as _Native
    prepare = _Native.prepare
    priority = _Native.priority
    action = _Native.action
    cast_for = _Native.cast_for
    resolve_top = _Native.resolve_top
    assert_closed = _Native.assert_closed
    assert_requires_capability = _Native.assert_requires_capability

    forms = (("Cloudform", "2b9384a0-db2d-49e2-b121-6b81a0d77722", "hexproof"),
             ("Lightform", "f2df375c-3741-409f-91d1-21bf632b2e1d", "lifelink"))


    until = _Native.until
    attack = _Native.attack
    trigger_count = _Native.trigger_count
    infiltrator = "Jeskai Infiltrator"

    def _pile_game(self, seed=7014100, *, top="Lightning Bolt", helper=None, foreign=False,
                   blockers=False, strike=None, extra=None):
        game = self.session(seed)
        engine = game.engine
        source = self.add(engine, self.infiltrator, seat="C" if foreign else "A", ref="public-monk")
        if foreign:
            engine.change_control(source.object_id, "A", reason="Prior change of control")
        source.acquired_control_turn_count = -1
        if strike:
            source.temporary_keywords.append(strike)
        other = self.add(engine, "Grizzly Bears", seat="B", ref="defending-bear")
        if helper:
            self.add(engine, helper, ref="nonattacker")
        if extra:
            extra(game, source)
        self.add(engine, "Generic Bound Plains", zone="exile", ref="unrelated-exile")
        hidden = self.add(engine, top, zone="library", ref="private-library-top")
        hidden.known_to.clear()
        hidden.revealed_to.clear()
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        if blockers:
            self.until(game, lambda current: current.state.step == "declare_blockers" and (
                current.state.pending_decision.kind == "combat.blockers" or current.state.combat.blockers_declared
            ))
            return game, source, other
        self.until(game, lambda current: current.state.step == "combat_damage"
                   and current.state.pending_decision.kind == "priority")
        self.assertEqual(1, self.trigger_count(game, source))
        return game, source, hidden

    def _pile_resolved(self, *args, **kwargs):
        game, source, hidden = self._pile_game(*args, **kwargs)
        self.resolve_top(game)
        return game, game.state.cards[source.object_id], game.state.cards[hidden.object_id]

    def _pile_reject(self, game, actor, command):
        from quorune.record import authoritative_state_hash

        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:" + actor, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _assert_pile_block_skipped(self, game, source, blocker):
        self.assertTrue(game.state.combat.blockers_declared)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual("A", game.state.priority_player)
        self.assertNotIn(source.object_id, game.state.combat.blockers)
        problem, _, unresolved, _ = game.engine._block_declaration_components("B")
        self.assertFalse(unresolved)
        self.assertNotIn(source.ref, problem.domains.get(blocker.ref, ()))
        receipt = next(event for event in reversed(game.state.events) if event.code == "combat.block")
        self.assertEqual("B", receipt.actor)
        self.assertIs(receipt.details["automatic"], True)
        self.assertEqual({}, receipt.details["blocks"])
        self._pile_reject(game, "B", {"action_id": "block", "blocks": {blocker.ref: source.ref}})

    def test_manifestpile_blocker_offers_and_commands(self):
        for helper, legal in ((None, False), ("Generic Bound Plains", False), ("Grizzly Bears", True)):
            with self.subTest(helper=helper):
                game, source, blocker = self._pile_game(helper=helper, blockers=True)
                if legal:
                    self.assertEqual("combat.blockers", game.state.pending_decision.kind)
                    ctx = game.packet("pilot:B", full=True)["decision"]["ctx"]
                    self.assertIn(source.ref, ctx["legal_blocks"][blocker.ref])
                    command = {"action_id": "block", "blocks": {blocker.ref: source.ref}}
                    scenario.accepted_action(self, game.act, "pilot:B", command)
                    self.assertEqual([blocker.object_id], game.state.combat.blockers[source.object_id])
                else:
                    self._assert_pile_block_skipped(game, source, blocker)
                self.replay(game)

    def test_manifestpile_evasion_timing_and_control(self):
        for variant in ("token", "stolen", "phased"):
            def arrange(game, source):
                card = self.add(game.engine, "Grizzly Bears", seat="C" if variant == "stolen" else "A",
                                ref="other-creature")
                if variant == "stolen":
                    game.engine.change_control(card.object_id, "A", reason="Control another creature")
                elif variant == "token":
                    card.is_token, card.object_kind = True, "token"
                else:
                    card.phased_out = True

            game, source, blocker = self._pile_game(blockers=True, extra=arrange)
            command = {"action_id": "block", "blocks": {blocker.ref: source.ref}}
            if variant == "phased":
                self._assert_pile_block_skipped(game, source, blocker)
            else:
                scenario.accepted_action(self, game.act, "pilot:B", command)
                game.engine.move_card("fixture:other-creature", "graveyard", reason="After declaration")
                self.assertEqual([blocker.object_id], game.state.combat.blockers[source.object_id])

    def test_manifestpile_player_damage_and_apnap(self):
        for strike in (None, "first strike", "double strike"):
            game, source, _ = self._pile_game(strike=strike)
            trigger, = game.state.stack
            self.assertEqual(("A", "B", True, "player", 2, source.logical_object_id),
                             (trigger.controller, trigger.context["target"], trigger.context["combat"],
                              trigger.context["target_kind"], trigger.context["amount"],
                              trigger.context["source_logical_object_id"]))
            self.assertFalse(trigger.targets)
            self.assertEqual(bool(strike), game.state.combat.first_strike_step)
            self.assertEqual("A", game.state.priority_player)
            self.replay(game, load=True)

    def test_manifestpile_damage_controls(self):
        from quorune.errors import GameRuleError
        from quorune.manifest import ManifestExileBatch

        game, source, _ = self._pile_game()
        item, = game.state.stack
        batch = ManifestExileBatch(item.ref, "A", source.logical_object_id)
        item.context["currently_resolving"] = True
        self.assertEqual(2, len(batch.changes(game.engine)))
        for key, value in (("amount", 0), ("amount", True), ("combat", False), ("target_kind", "creature"),
                           ("target_kind", "battle"), ("target_kind", "planeswalker"),
                           ("source_object_id", "other"), ("source_logical_object_id", "other@0")):
            with self.subTest(key=key, value=value):
                before = item.context[key]
                item.context[key] = value
                with self.assertRaises(GameRuleError):
                    batch.changes(game.engine)
                item.context[key] = before

    def test_manifestpile_source_absent_empty_and_blinked(self):
        for case in ("left", "blink", "empty", "both", "phased", "changed"):
            with self.subTest(case=case):
                game, source, hidden = self._pile_game()
                engine = game.engine
                if case in {"left", "blink", "both"}:
                    engine.move_card(source.object_id, "hand", reason="Leave before resolution")
                    if case == "blink":
                        engine.move_card(source.object_id, "battlefield", controller="A", reason="New incarnation")
                if case == "phased":
                    source.phased_out = True
                if case in {"empty", "both"}:
                    for oid in tuple(game.state.players["A"].zones["library"]):
                        engine.move_card(oid, "graveyard", reason="Empty before resolution")
                if case == "changed":
                    new_top = self.add(engine, "Grizzly Bears", zone="library", ref="intervening-top")
                self.resolve_top(game)
                self.assertEqual(case in {"empty", "changed"}, game.state.cards[source.object_id].face_down)
                self.assertEqual(case in {"left", "blink", "phased"}, game.state.cards[hidden.object_id].face_down)
                if case == "changed":
                    self.assertTrue(game.state.cards[new_top.object_id].face_down)
                    self.assertEqual(hidden.object_id, game.state.players["A"].zones["library"][-1])
                else:
                    self.assertIsNone(engine.exile_pile_rng_state(stream_key="shuffled_manifest"))


    def test_manifestpile_copies_and_control(self):
        game, source, hidden = self._pile_game()
        engine = game.engine
        original, = game.state.stack
        engine.change_control(source.object_id, "D", reason="Control changed after damage")
        other = game.state.players["C"].zones["library"][-1]
        copied = engine._copy_stack_item(controller="C", target=original, targets=(), target_groups={},
                                         reason="Copy an untargeted trigger")
        self.assertEqual(original.context["source_logical_object_id"], copied.context["source_logical_object_id"])
        self.resolve_top(game)
        for oid in (source.object_id, other):
            card = game.state.cards[oid]
            self.assertEqual(("C", "battlefield", True), (card.controller, card.zone, card.face_down))
        incarnation = game.state.cards[source.object_id].logical_object_id
        self.resolve_top(game)
        self.assertEqual(incarnation, game.state.cards[source.object_id].logical_object_id)
        self.assertTrue(game.state.cards[hidden.object_id].face_down)
        self.assertEqual("A", game.state.cards[hidden.object_id].controller)

    def test_manifestpile_exile_replacements_and_token(self):
        game, source, hidden = self._pile_game()
        source.is_token, source.object_kind = True, "token"
        self.resolve_top(game)
        self.assertTrue(game.state.cards[hidden.object_id].face_down)
        self.assertNotIn(source.object_id, game.state.players["A"].zones["battlefield"])
        self.assertIsNone(game.engine.exile_pile_rng_state(stream_key="shuffled_manifest"))
        game, source, hidden = self._pile_resolved(helper="Containment Priest")
        for card in (source, hidden):
            self.assertEqual("exile", card.zone)
            self.assertNotIn(card.object_id, game.state.players["A"].zones["battlefield"])

    def test_manifestpile_competing_entry_orders(self):
        for replacement, foreign in (("Containment Priest", False), ("Orb of Dreams", True)):
            with self.subTest(foreign=foreign, replacement=replacement):
                self._competing_manifest_entries(replacement, foreign=foreign)

    def _competing_manifest_entries(self, replacement, *, foreign):
        from unittest.mock import patch
        from quorune.errors import GameRuleError
        from quorune.manifest import ManifestExileBatch, PILE_ORDER
        from quorune.record import authoritative_state_hash

        def arrange(game, source):
            for seat in "BC":
                card = self.add(game.engine, replacement, seat=seat, ref="entry-provider-" + seat)
                self.assert_closed(game, card)

        game, source, hidden = self._pile_game(7014151 + foreign, foreign=foreign, extra=arrange)
        members = {source.object_id, hidden.object_id}
        library = tuple(game.state.players["A"].zones["library"][:-1])
        item, = game.state.stack
        self.assertEqual("replacement.order", self.resolve(game).kind)
        original_rng = game.engine.exile_pile_rng_state(stream_key="shuffled_manifest")
        self.assertIsNotNone(original_rng)
        order = []
        old_token = None
        for index in (0, 1):
            self.assertEqual("replacement.order", game.state.pending_decision.kind)
            self.assertEqual(["pilot:A"], list(game.pending_principals()))
            self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
            self.assertEqual(original_rng, game.engine.exile_pile_rng_state(stream_key="shuffled_manifest"))
            pending = game.state.pending_decision.continuation
            self.assertEqual(item.ref, pending["stack_ref"])
            checkpoint = pending["effect"][PILE_ORDER]
            self.assertEqual([], checkpoint["selections"])
            if not index:
                order = [row["object"] for row in checkpoint["members"]]
                self.assertCountEqual(members, order)
            self.assertEqual(order[index:], [row["object"] for row in checkpoint["members"]])
            for row in checkpoint["members"]:
                live = game.state.cards[row["object"]]
                self.assertEqual(("exile", True, live.logical_object_id, live.ref),
                                 (live.zone, live.face_down, row["identity"], row["ref"]))
            for current in (game, self.replay(game, load=True)):
                options = current.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(2, len({row["id"] for row in options}))
                for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = current.packet(principal, full=True)
                    self.assertIsNone(packet["decision"])
                    for secret in ("private-library-top", PILE_ORDER, "shuffled_manifest", "replacement_batch"):
                        self.assertNotIn(secret, str(packet))
                    if not index or replacement == "Orb of Dreams":
                        self.assertNotIn(hidden.printed_name, str(packet))
            game = current
            chosen = options[index]["id"]
            command = {"action_id": "choose", "replacement": chosen}
            self._pile_reject(game, "B", command)
            self._pile_reject(game, "A", {**command, "replacement": "unknown-effect"})
            if old_token is not None:
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.engine.try_submit(token=old_token, principal="pilot:A",
                                                       action="choose", payload={"replacement": chosen}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            bad = self.replay(game, load=True)
            bad.state.pending_decision.continuation["effect"][PILE_ORDER]["members"].pop()
            self._pile_reject(bad, "A", command)
            stale = self.replay(game, load=True)
            stale.state.cards[order[index]].zone_change_counter += 1
            self._pile_reject(stale, "A", command)
            original_enter = ManifestExileBatch.enter

            def fail_after_entry(*args):
                original_enter(*args)
                raise GameRuleError("Interrupted after the selected manifest replacement")

            with patch.object(ManifestExileBatch, "enter", fail_after_entry):
                self._pile_reject(game, "A", command)
            old_token = game.engine.permissions.capability_for("pilot:A").token
            scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(original_rng, game.engine.exile_pile_rng_state(stream_key="shuffled_manifest"))
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        self.assertFalse(game.state.stack)
        for oid in members:
            card = game.state.cards[oid]
            if replacement == "Orb of Dreams":
                self.assertEqual(("battlefield", True, True, "A"), (card.zone, card.tapped, card.face_down, card.controller))
                self.assertEqual("C" if oid == source.object_id else "A", card.owner)
            else:
                self.assertEqual("exile", card.zone)
                self.assertNotIn(oid, game.state.players["A"].zones["battlefield"])
        self.replay(game, load=True)

    def test_manifestpile_private_permutations(self):
        from quorune.rules.exile_piles import ExilePileRngState

        seeds = {}
        for seed in range(7014120, 7014140):
            order = [0, 1]
            ExilePileRngState.from_seed(seed, instruction_key="exile_pile_rng:shuffled_manifest",
                                        seat="engine").to_random().shuffle(order)
            seeds.setdefault(tuple(order), seed)
        self.assertEqual(2, len(seeds))
        for order, seed in seeds.items():
            game, source, hidden = self._pile_game(seed)
            library = tuple(game.state.players["A"].zones["library"])
            exile = tuple(game.state.players["A"].zones["exile"])
            members = (source.object_id, hidden.object_id)
            self.resolve_top(game)
            self.assertEqual(tuple(members[i] for i in order), tuple(game.state.players["A"].zones["battlefield"][-2:]))
            self.assertEqual(library[:-1], tuple(game.state.players["A"].zones["library"]))
            self.assertEqual(exile, tuple(game.state.players["A"].zones["exile"]))
            self.assertIsNotNone(game.engine.exile_pile_rng_state(stream_key="shuffled_manifest"))
            self.replay(game, load=True)

    def test_manifestpile_foreign_ownership_and_reconnect(self):
        game, source, hidden = self._pile_resolved(foreign=True)
        self.assertEqual(("C", "A"), (source.owner, source.controller))
        self.assertEqual(("A", "A"), (hidden.owner, hidden.controller))
        public_pile = game.packet("spectator", full=True)["state"]["players"]["A"]["bf"]
        self.assertEqual({source.ref, hidden.ref}, {row["id"] for row in public_pile})
        for current in (game, self.replay(game, load=True)):
            spectator = current.packet("spectator", full=True)
            self.assertIsNone(spectator["decision"])
            self.assertEqual(public_pile, spectator["state"]["players"]["A"]["bf"])
            for card in (source, hidden):
                self.assertFalse(current.projector._card_visible(current.state.cards[card.object_id], "spectator"))
            for private in ("private-library-top", hidden.printed_name, "exile.pile_rng", "_pile_source",
                            "_pile_stack", "shuffled_manifest", "rng_state"):
                self.assertNotIn(private, str(spectator))
            for seat in "ABCD":
                viewer = "pilot:" + seat
                for card in (source, hidden):
                    live = current.state.cards[card.object_id]
                    self.assertEqual(seat == "A", current.projector._card_visible(live, viewer))
                self.assertEqual(seat == "A", hidden.printed_name in str(current.packet(viewer, full=True)))

    def test_manifestpile_exile_to_manifest_entry(self):
        from quorune.manifest import is_manifested

        game, source, hidden = self._pile_game()
        before = {card.object_id: card.zone_change_counter for card in (source, hidden)}
        source.counters["+1/+1"] = 1
        self.resolve_top(game)
        for oid, counter in before.items():
            card = game.state.cards[oid]
            self.assertEqual(("battlefield", "A", counter + 2), (card.zone, card.controller, card.zone_change_counter))
            self.assertTrue(is_manifested(card))
            self.assertFalse(card.tapped or card.counters or card.attachments or card.attached_to)
            self.assertNotIn(card.ref, {"public-monk", "private-library-top"})
        self.assertEqual(2, len({game.state.cards[oid].ref for oid in before}))

    def test_manifestpile_replacement_and_observer_order(self):
        for suppressed in (True, False):
            def arrange(game, source):
                if suppressed:
                    self.add(game.engine, "Hushbringer", seat="D")

            game, source, hidden = self._pile_game(helper="Cryptid Inspector", extra=arrange)
            decision = self.resolve(game)
            if not suppressed:
                self.assertEqual("trigger.order", decision.kind)
                refs = [row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]]
                self.assertEqual(2, len(refs))
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs})
                self.assertIsNone(self.resolve(game))
            inspector = game.state.cards["fixture:nonattacker"]
            self.assertEqual(0 if suppressed else 2, inspector.counters.get("+1/+1", 0))
            self.replay(game)

    def test_manifestpile_characteristics_and_copy(self):
        from quorune.face_down_copy import current_face_down_copy_values

        game, source, hidden = self._pile_resolved()
        for card in (source, hidden):
            data = game.engine._effective_card_data(card)
            self.assertFalse(data.get("mana_cost") or data.get("colors") or data.get("keywords"))
            self.assertEqual("creature", data["type_line"].lower())
            self.assertFalse(data.get("name"))
            copied = current_face_down_copy_values(game.engine, card)
            self.assertFalse(copied.get("name") or copied.get("abilities") or copied.get("mana_value"))
            self.assertEqual((2, 2), (int(copied["power"]), int(copied["toughness"])))
            card.counters["+1/+1"] = 1
            self.assertEqual(3, game.engine._numeric_stat(card.object_id, "power"))


    def _fund_pile(self, game):
        game.engine.permissions.invalidate_current()
        game.state.pending_decision = None
        game.state.players["A"].mana_pool.update({"C": 2, "U": 1})
        game.engine._grant_priority("A")
        game.engine.pump()
        self.checkpoint(game)
        return game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]

    def test_manifestpile_priority_and_printed_cost(self):
        game, source, hidden = self._pile_resolved()
        command = {"action_id": f"turn-face-up:{source.ref}:manifest", "pay": "auto"}
        self._pile_reject(game, "A", command)
        self.priority(game, "B")
        self._pile_reject(game, "A", command)
        actions = self._fund_pile(game)
        offer, = [a for a in actions if a["id"] == command["action_id"]]
        self.assertEqual("{2}{U}", offer["cost"])
        self._pile_reject(game, "B", command)
        self._pile_reject(game, "A", {**command, "action_id": f"turn-face-up:{hidden.ref}:manifest"})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertFalse(game.state.stack)
        self.assertFalse(game.state.cards[source.object_id].face_down)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)

    def test_manifestpile_morph_dfc_and_lost_abilities(self):
        from quorune.permanent_transform import transform_permanent
        from quorune.manifest import manifest_turn_up_spec

        game, source, morph = self._pile_resolved(top="Fixture Morph Heron")
        offers = self._fund_pile(game)
        self.assertEqual({"manifest", "morph"}, {offer["method"] for offer in offers
                         if offer["id"].startswith("turn-face-up:" + morph.ref)})
        source.annotations["copy_overrides"] = {"type_line": "Artifact", "mana_cost": "{8}", "abilities": []}
        self.assertEqual("{2}{U}", manifest_turn_up_spec(game.engine, "A", source).printed_cost)
        for name in ("Fixture Costless Heron", "Invasion of Gobakhan // Lightshield Array"):
            game, _, card = self._pile_resolved(top=name)
            self.assertIsNone(manifest_turn_up_spec(game.engine, "A", card))
            self.assertIsNone(transform_permanent(game.engine, card, expected_transform_count=0,
                                                   day_night_instruction=False))
            self.assertTrue(card.face_down)

    def test_manifestpile_forced_nonpermanent_reveal(self):
        from quorune.zone_transitions import ZoneTransitionOwner

        for name in ("Lightning Bolt", "Soul Summons"):
            game, _, card = self._pile_resolved(top=name)
            before = card.logical_object_id, card.zone_timestamp
            self.assertFalse(ZoneTransitionOwner(game.engine).turn_face_up(card, viewers=tuple(game.engine.seats)))
            self.assertTrue(card.face_down)
            self.assertEqual(before, (card.logical_object_id, card.zone_timestamp))
            self.assertEqual(set(game.engine.seats), set(card.known_to))
            self.assertFalse(game.state.stack)


    def test_manifestpile_same_object_and_attachment_lifetime(self):
        from quorune.attachments import attach_objects

        game, source, _ = self._pile_resolved()
        equipment = self.add(game.engine, "Conductive Machete", ref="attachment")
        attach_objects(game.state.cards, equipment, source, source_timestamp=equipment.zone_timestamp)
        source.tapped = True
        source.counters["+1/+1"] = 2
        before = source.logical_object_id
        self._fund_pile(game)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": f"turn-face-up:{source.ref}:manifest", "pay": "auto",
        })
        current = game.state.cards[source.object_id]
        self.assertEqual(before, current.logical_object_id)
        self.assertTrue(current.tapped)
        self.assertEqual({"+1/+1": 2}, current.counters)
        self.assertIn(equipment.object_id, current.attachments)
        self.assertFalse(game.state.stack)
        self.replay(game)

    def test_manifestpile_reveal_return_and_player_exit(self):
        for top in ("Lightning Bolt", "Soul Summons", "Grizzly Bears"):
            game, _, hidden = self._pile_resolved(top=top)
            game.engine.move_card(hidden.object_id, "exile", reason="Public departure")
            self.assertFalse(hidden.face_down)
            self.assertIn(top, str(game.packet("pilot:D", full=True)))
            game.engine.move_card(hidden.object_id, "battlefield", controller="A", reason="Return face up")
            self.assertEqual("battlefield" if top == "Grizzly Bears" else "exile", hidden.zone)
            self.assertFalse(hidden.face_down)
        game, source, _ = self._pile_resolved(foreign=True)
        game.engine._eliminate_players(("A",), reason="Controller departure")
        card = game.state.cards[source.object_id]
        self.assertEqual(("C", "exile", False), (card.owner, card.zone, card.face_down))


    def test_manifestpile_source_and_dependency_controls(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.oracle_ir import generated_programs
        from quorune.rules.manifest_shapes import (
            PILE_CAPABILITY, shuffled_pile_effect, validate_manifest_instruction, validate_manifest_result_envelope,
        )

        card = self.db.lookup(self.infiltrator, fuzzy=False)
        self.assertEqual(("{2}{U}", "2", "3"), (card.mana_cost, str(card.power), str(card.toughness)))
        self.assertEqual(30, len(self.db.rulings(card)))
        self.assert_requires_capability(card.oracle_id, PILE_CAPABILITY)
        programs = generated_programs(self.db, card, capability_registry=self.registry, capability_profile="commander_review")
        trigger, = [p for p in programs if p.event == "damage.dealt.self"]
        validate_manifest_result_envelope(trigger)
        for changes in ({"cost_schema": {"tap_source": True}}, {"target_schema": {"kind": "player"}},
                        {"event": "damage.dealt"}, {"event_condition": None}, {"effects": trigger.effects * 2}):
            with self.assertRaises(ValueError):
                validate_manifest_result_envelope(replace(trigger, **changes))
        with self.assertRaises(ValueError):
            validate_manifest_instruction({**shuffled_pile_effect(), "cards": ["forged"]}, "$controller")
        for old, new in (("combat damage", "damage"), ("a player", "an opponent"),
                         ("your library", "their library"), ("shuffle that pile", "reorder that pile")):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)
        with patch("quorune.compiler.manifest_templates.shuffled_pile_trigger_template", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry).status)

    def test_manifestpile_authority_and_privacy(self):
        from quorune.errors import GameRuleError
        from quorune.manifest import ManifestExileBatch, authorized_manifest_exile_entry
        from quorune.record import authoritative_state_hash

        game, source, hidden = self._pile_game()
        item, = game.state.stack
        other = game.state.cards["fixture:unrelated-exile"]
        before = authoritative_state_hash(game.state)
        batch = ManifestExileBatch(item.ref, "A", source.logical_object_id)
        self.assertFalse(authorized_manifest_exile_entry(other, "A"))
        with self.assertRaises(GameRuleError):
            batch.enter(game.engine, other, other.logical_object_id)
        with self.assertRaises(GameRuleError):
            batch.grant_committed(other)
        with self.assertRaises(GameRuleError):
            batch.resolve(game.engine)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.resolve_top(game)
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = str(game.packet(viewer, full=True))
            for private in ("private-library-top", hidden.printed_name, "exile.pile_rng", "_pile_source",
                            "_pile_stack", "shuffled_manifest", "rng_state"):
                self.assertNotIn(private, packet)
        self.assertFalse(authorized_manifest_exile_entry(game.state.cards[source.object_id], "A"))
        self.replay(game, load=True)


    def test_manifestpile_rollback_and_replay(self):
        from unittest.mock import patch
        from quorune import manifest
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash

        game, _, hidden = self._pile_game()
        pending = self.replay(game, load=True)
        live_view = game.packet("spectator", full=True)
        restored_view = pending.packet("spectator", full=True)
        self.assertTrue(live_view["state"]["stack"])
        self.assertEqual(live_view["state"]["stack"], restored_view["state"]["stack"])
        for view in (live_view, restored_view):
            self.assertIsNone(view["decision"])
            self.assertNotIn(hidden.ref, str(view))
            self.assertNotIn(hidden.printed_name, str(view))
        self.resolve_top(game)
        expected = authoritative_state_hash(game.state)
        for phase in ("exile", "shuffle", "entry"):
            with self.subTest(phase=phase):
                current = self.replay(pending, load=True)
                self.priority(current, "D")
                before = authoritative_state_hash(current.state)
                owner, name = ((manifest.ManifestExileBatch, "enter") if phase == "entry"
                               else (manifest, "_shuffle_exiled_members"))
                original = getattr(owner, name)

                def interrupt(*args):
                    if phase != "exile":
                        original(*args)
                    raise GameRuleError("Interrupted shuffled manifest")

                with patch.object(owner, name, interrupt):
                    self._pile_reject(current, "D", {"action_id": "pass"})
                self.assertEqual(before, authoritative_state_hash(current.state))
                self.assertIsNone(current.engine.exile_pile_rng_state(stream_key="shuffled_manifest"))
                self.resolve_top(current)
                self.assertEqual(expected, authoritative_state_hash(current.state))
                self.replay(current, load=True)

    def test_cloud_withdrawal(self):
        from quorune.manifest import MANIFEST_AURA_CAPABILITY
        for _, oid, _ in self.forms:
            self.assert_requires_capability(oid, MANIFEST_AURA_CAPABILITY)

    def test_cloud_mutation(self):
        from unittest.mock import patch
        for _, oid, _ in self.forms:
            record = self.db.by_oracle_id(oid)
            with patch("quorune.compiler.manifest_templates.manifest_aura_entry_template", return_value=None):
                self.assertNotEqual("exact", compile_oracle_card(record, capability_registry=self.registry).status)

    def test_cloud_native_parity(self):
        from quorune.compiler.manifest_templates import manifest_aura_entry_template
        from quorune.rules.manifest_shapes import validate_manifest_instruction
        for _, oid, _ in self.forms:
            body = self.db.by_oracle_id(oid).oracle_text.split(", ", 1)[1].split(" (")[0]
            _, (effect,), schema, _ = manifest_aura_entry_template(body)
            self.assertIsNone(schema)
            self.assertTrue(validate_manifest_instruction(effect, "$controller"))
            self.assertIsNone(manifest_aura_entry_template(body.replace("enchant creature", "enchant permanent")))
            with self.assertRaises(ValueError):
                validate_manifest_instruction({**effect, "mode": "dread"}, "$controller")

    def _resolve_form(self, name, *, removed=False, empty=False):
        session = self.session(311171 + removed + 2 * empty)
        form = self.add(session.engine, name, zone="hand")
        if removed:
            removal = self.add(session.engine, "Disenchant", seat="B", zone="hand")
            for i in range(2):
                self.add(session.engine, "Generic Bound Plains", seat="B", ref=f"form-removal-{i}")
        library = session.state.players["A"].zones["library"]
        if empty:
            for oid in tuple(library):
                library.remove(oid)
                session.state.players["A"].zones["graveyard"].append(oid)
                session.state.cards[oid].zone = "graveyard"
            hidden = None
        else:
            hidden = self.add(session.engine, "Viashino Firstblade", zone="library", ref="form-top")
            library.remove(hidden.object_id)
            library.append(hidden.object_id)
        scenario.prepare_checkpoint(self, session, form, mana={"U": 2, "W": 3, "R": 1, "C": 3})
        self.cast_for(session, "A", form)
        self.resolve_top(session)
        self.assertEqual(form.object_id, session.state.stack[-1].source_object_id)
        self.assertFalse(session.state.stack[-1].targets)
        if removed:
            self.cast_for(session, "B", removal, [form.ref])
            self.resolve_top(session)
        self.resolve_top(session)
        return session, session.state.cards[form.object_id], hidden and session.state.cards[hidden.object_id]

    def test_cloud_normal_action(self):
        for name, _, keyword in self.forms:
            with self.subTest(name=name):
                session, form, creature = self._resolve_form(name)
                self.assertTrue(creature.face_down)
                self.assertEqual(creature.object_id, form.attached_to)
                self.assertIn("Aura", session.engine._effective_card_data(form)["type_line"])
                keywords = {k.casefold() for k in session.engine._effective_card_data(creature)["keywords"]}
                self.assertTrue({"flying", keyword} <= keywords)
                self.assertEqual(2, session.engine._numeric_stat(creature.object_id, "power"))
                for seat in "BCD":
                    self.assertNotIn("Viashino Firstblade", str(session.packet("pilot:" + seat, full=True)))
                self.replay(session)

    def test_cloud_rejection(self):
        from types import SimpleNamespace
        from quorune.manifest import MANIFEST_AURA_RESULT, commit_manifest_aura, is_manifest_aura

        returned = SimpleNamespace(zone="battlefield", logical_object_id="form@3", annotations={}, phased_out=False)
        effect = {"op": "attach", "attachment_kind": "aura", "source": "form",
                  MANIFEST_AURA_RESULT: {"source": "form@1"}}
        commit_manifest_aura({"form": returned}, effect)
        self.assertFalse(is_manifest_aura(returned))
        with self.assertRaises(ValueError):
            commit_manifest_aura({"form": returned}, {**effect, "source": "other"})
        for name, _, _ in self.forms:
            for empty in (True, False):
                with self.subTest(name=name, empty=empty):
                    session, form, creature = self._resolve_form(name, removed=not empty, empty=empty)
                    self.assertEqual("graveyard", form.zone)
                    self.assertIsNone(form.attached_to)
                    if not empty:
                        self.assertTrue(creature.face_down)
                        self.assertFalse(creature.attachments)
                    self.replay(session)

    def test_cloud_rollback_replay(self):
        from quorune.record import authoritative_state_hash
        for name, _, _ in self.forms:
            session, form, creature = self._resolve_form(name)
            session = self.replay(session, load=True)
            command = {"action_id": "turn-face-up:" + creature.ref + ":manifest", "pay": "auto"}
            before = authoritative_state_hash(session.state)
            self.assertFalse(session.act("pilot:B", command).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
            accepted = scenario.accepted_action(self, session.act, "pilot:A", command)
            self.assertFalse(session.state.cards[creature.object_id].face_down)
            self.assertEqual(creature.object_id, session.state.cards[form.object_id].attached_to)
            self.replay(session)

    def test_original_activated_manifest_pays_costs_before_entry_and_resolves_after_source_leaves(self):
        from quorune.record import authoritative_state_hash

        for priest in (False, True):
            with self.subTest(priest=priest):
                session = self.session(602200 + priest)
                source = self.add(session.engine, "Qarsi High Priest" if priest else "Mastery of the Unseen")
                hidden = self.add(session.engine, "Lightning Bolt", zone="library", ref="activated-manifest-hidden")
                if priest:
                    source.acquired_control_turn_count = -1
                    fodder = self.add(session.engine, "Grizzly Bears", ref="activated-manifest-fodder")
                    bounce = self.add(session.engine, "Unsummon", seat="B", zone="hand")
                    self.add(session.engine, "Island", seat="B", ref="activated-manifest-response-mana")
                library = session.state.players["A"].zones["library"]
                library.remove(hidden.object_id)
                library.append(hidden.object_id)
                scenario.prepare_checkpoint(self, session, source, mana={"C": 3, "W": 1, "B": 1})
                rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offer = next(row for row in rows if row["id"].startswith(f"activate:{source.ref}:"))
                command = {"action_id": offer["id"], "pay": "auto"}
                if priest:
                    before = authoritative_state_hash(session.state)
                    denied = session.act("pilot:A", {**command, "cost_cards": [source.ref]})
                    self.assertFalse(denied.ok)
                    self.assertEqual(before, authoritative_state_hash(session.state))
                    command["cost_cards"] = [fodder.ref]
                result = scenario.accepted_action(self, session.act, "pilot:A", command)
                self.assertEqual("library", session.state.cards[hidden.object_id].zone)
                if priest:
                    self.assertTrue(session.state.cards[source.object_id].tapped)
                    self.assertEqual("graveyard", session.state.cards[fodder.object_id].zone)
                    self.cast_for(session, "B", bounce, [source.ref])
                    self.resolve_top(session)
                    self.assertEqual("hand", session.state.cards[source.object_id].zone)
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                current = session.state.cards[hidden.object_id]
                self.assertEqual(("battlefield", "A", True), (current.zone, current.controller, current.face_down))
                self.assertNotIn("Lightning Bolt", str(session.packet("pilot:B", full=True)))
                self.replay(session)

    def test_original_cryptid_inspector_counts_each_entry_and_distinct_turn_up(self):
        session = self.session(708303)
        source = self.add(session.engine, "Cryptid Inspector")
        ambush = self.add(session.engine, "Ethereal Ambush", zone="hand")
        first = self.add(session.engine, "Viashino Firstblade", zone="library", ref="paired-manifest-creature")
        second = self.add(session.engine, "Lightning Bolt", zone="library", ref="paired-manifest-instant")
        normal = self.add(session.engine, "Grizzly Bears", zone="hand")
        library = session.state.players["A"].zones["library"]
        for card in (first, second):
            library.remove(card.object_id)
        library.extend((second.object_id, first.object_id))
        for card in (source, ambush):
            self.assert_closed(session, card)
        scenario.prepare_checkpoint(self, session, mana={"C": 7, "G": 2, "U": 1, "W": 1, "R": 1})
        self.cast_for(session, "A", ambush)
        self.assertEqual("trigger.order", self.resolve(session).kind)
        packet = session.packet("pilot:A", full=True)["decision"]
        refs = [trigger["id"] for trigger in packet["ctx"]["triggers"]]
        self.assertEqual(2, len(refs))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "order", "triggers": refs})
        self.assertTrue(all(item.source_object_id == source.object_id for item in session.state.stack))
        self.assertIsNone(self.resolve(session))
        self.assertEqual({"+1/+1": 2}, session.state.cards[source.object_id].counters)
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"] == f"turn-face-up:{first.ref}:manifest")
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"]})
        trigger, = session.state.stack
        self.assertEqual(source.object_id, trigger.source_object_id)
        self.assertIsNone(self.resolve(session))
        self.assertEqual({"+1/+1": 3}, session.state.cards[source.object_id].counters)
        self.cast_for(session, "A", normal)
        self.assertIsNone(self.resolve(session))
        self.assertEqual({"+1/+1": 3}, session.state.cards[source.object_id].counters)
        self.replay(session, load=True)

    def test_original_face_down_entry_observers_read_effective_creature_and_respect_prohibition(self):
        for suppressed in (False, True):
            with self.subTest(suppressed=suppressed):
                session = self.session(708301 + suppressed)
                pipes = self.add(session.engine, "They Came from the Pipes")
                threats = self.add(session.engine, "Threats Around Every Corner")
                spell = self.add(session.engine, "Soul Summons", zone="hand")
                face_up = self.add(session.engine, "Viashino Firstblade", zone="hand")
                hidden = self.add(session.engine, "Lightning Bolt", zone="library", ref="face-down-entrant")
                if suppressed:
                    self.add(session.engine, "Hushbringer", seat="B")
                library = session.state.players["A"].zones["library"]
                library.remove(hidden.object_id)
                library.append(hidden.object_id)
                for source in (pipes, threats, spell):
                    self.assert_closed(session, source)
                scenario.prepare_checkpoint(self, session, mana={"C": 5, "R": 1, "W": 2})
                hand = len(session.state.players["A"].zones["hand"])
                self.cast_for(session, "A", spell)
                if not suppressed:
                    self.assertEqual("trigger.order", self.resolve(session).kind)
                    packet = session.packet("pilot:A", full=True)["decision"]
                    refs = [trigger["id"] for trigger in packet["ctx"]["triggers"]]
                    self.assertEqual(2, len(refs))
                    result = session.act("pilot:A", {"action_id": "order", "triggers": refs})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual({pipes.object_id, threats.object_id},
                                     {item.source_object_id for item in session.state.stack})
                    self.assertEqual("semantic.search", self.resolve(session).kind)
                    session = self.replay(session, load=True)
                    result = session.act("pilot:A", {"action_id": "choose", "cards": []})
                    self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(session))
                self.assertTrue(session.state.cards[hidden.object_id].face_down)
                expected_hand = hand - 1 + int(not suppressed)
                self.assertEqual(expected_hand, len(session.state.players["A"].zones["hand"]))
                self.assertNotIn("Lightning Bolt", str(session.packet("pilot:B", full=True)))
                self.cast_for(session, "A", face_up)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(expected_hand - 1, len(session.state.players["A"].zones["hand"]))
                self.replay(session)

    def test_original_turn_up_observers_distinguish_actor_controller_and_once_per_turn(self):
        session = self.session(708801)
        ours = self.add(session.engine, "Growing Dread", ref="turn-up-ours")
        theirs = self.add(session.engine, "Growing Dread", seat="B", ref="turn-up-theirs")
        identity = self.add(session.engine, "True Identity")
        ambush = self.add(session.engine, "Ethereal Ambush", zone="hand")
        other_effect = self.add(session.engine, "Break Open", seat="B", zone="hand")
        self.add(session.engine, "Mountain", seat="B", ref="turn-up-red")
        self.add(session.engine, "Generic Bound Plains", seat="B", ref="turn-up-generic")
        first = self.add(session.engine, "Viashino Firstblade", zone="library", ref="turn-up-own-choice")
        second = self.add(session.engine, "Grizzly Bears", zone="library", ref="turn-up-foreign-effect")
        library = session.state.players["A"].zones["library"]
        for card in (first, second):
            library.remove(card.object_id)
        library.extend((second.object_id, first.object_id))
        for source in (ours, theirs, identity, ambush, other_effect):
            self.assert_closed(session, source)
        scenario.prepare_checkpoint(self, session, mana={"C": 5, "G": 1, "U": 1, "W": 1, "R": 1})
        self.cast_for(session, "A", ambush)
        self.assertIsNone(self.resolve(session))
        self.assertTrue(all(session.state.cards[card.object_id].face_down for card in (first, second)))
        hand = len(session.state.players["A"].zones["hand"])
        self.cast_for(session, "B", other_effect, [second.ref])
        self.resolve_top(session)
        self.assertEqual({(theirs.object_id, "B"), (identity.object_id, "A")},
                         {(item.source_object_id, item.controller) for item in session.state.stack})
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        packet = session.packet("pilot:A", full=True)["decision"]
        visible = packet["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])
        result = session.act("pilot:A", {"action_id": "choose", "cards": {"top": visible, "bottom": []}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual({"+1/+1": 1}, session.state.cards[second.object_id].counters)
        self.assertEqual(hand + 1, len(session.state.players["A"].zones["hand"]))
        session = self.replay(session, load=True)
        self.priority(session, "A")
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row["id"] == f"turn-face-up:{first.ref}:manifest")
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"]})
        trigger, = session.state.stack
        self.assertEqual((ours.object_id, "A"), (trigger.source_object_id, trigger.controller))
        self.assertIsNone(self.resolve(session))
        self.assertEqual({"+1/+1": 1}, session.state.cards[first.object_id].counters)
        self.assertEqual(hand + 1, len(session.state.players["A"].zones["hand"]))
        self.replay(session)

    def test_original_wildcall_applies_announced_counters_after_entry_and_replays_replacement(self):
        session = self.session(311113)
        spell = self.add(session.engine, "Wildcall", zone="hand")
        body = self.add(session.engine, "Viashino Firstblade", zone="library", ref="wildcall-result")
        scales = self.add(session.engine, "Hardened Scales")
        self.add(session.engine, "Branching Evolution")
        library = session.state.players["A"].zones["library"]
        library.remove(body.object_id)
        library.append(body.object_id)
        scenario.prepare_checkpoint(self, session, spell, mana={"G": 2, "C": 2})
        action = self.action(session, "A", spell)
        result = session.act("pilot:A", {"action_id": action["id"], "x": 2, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        pending = self.resolve(session)
        self.assertEqual("replacement.order", pending.kind)
        current = session.state.cards[body.object_id]
        self.assertEqual(("battlefield", True, {}), (current.zone, current.face_down, current.counters))
        session = self.replay(session, load=True)
        packet = session.packet("pilot:A", full=True)["decision"]
        option = next(row for row in packet["ctx"]["options"] if row.get("source") == scales.ref)
        result = session.act("pilot:A", {"action_id": "choose", "replacement": option["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual({"+1/+1": 6}, session.state.cards[body.object_id].counters)
        self.assertNotIn("Viashino Firstblade", str(session.packet("pilot:B", full=True)))
        self.replay(session)

    def test_original_ambush_manifests_only_the_two_top_cards_in_order(self):
        session = self.session(311114)
        spell = self.add(session.engine, "Ethereal Ambush", zone="hand")
        cards = (self.add(session.engine, "Lightning Bolt", zone="library", ref="ambush-top"),
                 self.add(session.engine, "Viashino Firstblade", zone="library", ref="ambush-next"),
                 self.add(session.engine, "Generic Bound Body", zone="library", ref="ambush-third"))
        library = session.state.players["A"].zones["library"]
        for card in cards:
            library.remove(card.object_id)
        library.extend(card.object_id for card in reversed(cards))
        scenario.prepare_checkpoint(self, session, spell, mana={"G": 1, "U": 1, "C": 3})
        self.cast_for(session, "A", spell)
        self.assertIsNone(self.resolve(session))
        top, next_card, third = (session.state.cards[card.object_id] for card in cards)
        self.assertEqual(("battlefield", "battlefield", "library"), (top.zone, next_card.zone, third.zone))
        self.assertTrue(top.face_down and next_card.face_down)
        self.assertLess(top.zone_timestamp, next_card.zone_timestamp)
        self.assertNotIn("Lightning Bolt", str(session.packet("pilot:B", full=True)))
        self.replay(session, load=True)

    def test_original_weight_room_manifests_then_counts_only_the_chosen_creature(self):
        session = self.session(311115)
        room = self.add(session.engine, "Moldering Gym // Weight Room", zone="hand")
        other = self.add(session.engine, "Lightning Bolt", zone="library", ref="room-dread-other")
        chosen = self.add(session.engine, "Viashino Firstblade", zone="library", ref="room-dread-result")
        library = session.state.players["A"].zones["library"]
        for card in (other, chosen):
            library.remove(card.object_id)
        library.extend((chosen.object_id, other.object_id))
        scenario.prepare_checkpoint(self, session, room, mana={"G": 2, "C": 8})
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(row for row in actions if row.get("card") == room.ref and row.get("face") == "Weight Room")
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "card": chosen.ref})
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[other.object_id].zone)
        self.assertEqual({}, session.state.cards[other.object_id].counters)
        self.assertEqual({"+1/+1": 3}, session.state.cards[chosen.object_id].counters)
        self.assertTrue(session.state.cards[chosen.object_id].face_down)
        self.replay(session, load=True)

    def test_original_manifest_equipment_waits_for_remainder_replacement_and_uses_exact_source(self):
        from quorune.record import authoritative_state_hash

        for removed in (False, True):
            with self.subTest(removed=removed):
                session = self.session(311110 + removed)
                equipment = self.add(session.engine, "Conductive Machete", zone="hand")
                first = self.add(session.engine, "Lightning Bolt", zone="library", ref="equipment-dread-first")
                second = self.add(session.engine, "Viashino Firstblade", zone="library", ref="equipment-dread-second")
                if removed:
                    removal = self.add(session.engine, "Disenchant", seat="B", zone="hand")
                    for i in range(2):
                        self.add(session.engine, "Generic Bound Plains", seat="B", ref=f"equipment-removal-mana-{i}")
                else:
                    self.add(session.engine, "Dauthi Voidwalker", seat="B", ref="equipment-replacement-b")
                    self.add(session.engine, "Dauthi Voidwalker", seat="C", ref="equipment-replacement-c")
                library = session.state.players["A"].zones["library"]
                for card in (first, second):
                    library.remove(card.object_id)
                library.extend((second.object_id, first.object_id))
                scenario.prepare_checkpoint(self, session, equipment, mana={"C": 4})
                self.cast_for(session, "A", equipment)
                self.resolve_top(session)
                trigger = session.state.stack[-1]
                self.assertEqual(equipment.object_id, trigger.source_object_id)
                self.assertFalse(trigger.targets)
                self.assertTrue(session.engine.semantic_program_is_current_trusted(session.engine.semantics.get(trigger.semantic_key)))
                if removed:
                    self.cast_for(session, "B", removal, [equipment.ref])
                    self.resolve_top(session)
                    self.assertEqual("graveyard", session.state.cards[equipment.object_id].zone)
                self.assertEqual("semantic.choice", self.resolve(session).kind)
                before = authoritative_state_hash(session.state)
                for seat in "BCD":
                    projected = str(session.packet(f"pilot:{seat}", full=True))
                    self.assertNotIn(first.ref, projected)
                    self.assertNotIn(second.ref, projected)
                command = {"action_id": "choose", "card": second.ref}
                self.assertFalse(session.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                result = scenario.accepted_action(self, session.act, "pilot:A", command)
                if not removed:
                    self.assertEqual("replacement.order", session.state.pending_decision.kind)
                    self.assertTrue(session.state.cards[second.object_id].face_down)
                    self.assertIsNone(session.state.cards[equipment.object_id].attached_to)
                    session = self.replay(session, load=True)
                    decision = session.packet("pilot:A", full=True)["decision"]
                    result = session.act("pilot:A", {"action_id": "choose", "replacement": decision["ctx"]["options"][0]["id"]})
                    self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(session))
                self.assertEqual("graveyard" if removed else "exile", session.state.cards[first.object_id].zone)
                self.assertTrue(session.state.cards[second.object_id].face_down)
                self.assertEqual(None if removed else second.object_id, session.state.cards[equipment.object_id].attached_to)
                self.assertEqual(2 if removed else 4, session.engine._numeric_stat(second.object_id, "power"))
                self.assertNotIn("Viashino Firstblade", str(session.packet("pilot:B", full=True)))
                self.replay(session)

    def test_original_soul_summons_manifests_hidden_card_then_turns_up_without_entry_trigger(self):
        from quorune.record import authoritative_state_hash
        session = self.session(311102)
        engine = session.engine
        spell = self.add(engine, 'Soul Summons', zone='hand')
        card = self.add(engine, 'Viashino Firstblade', zone='library', ref='manifest-native-top')
        library = engine.state.players['A'].zones['library']
        library.remove(card.object_id)
        library.append(card.object_id)
        offered = self.ready(session, spell, {'W': 3, 'R': 1, 'C': 4})
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.resolve(session)
        self.assertTrue(engine.state.cards[card.object_id].face_down)
        self.assertEqual(2, engine._numeric_stat(card.object_id, 'power'))
        self.assertFalse(any(item.source_object_id == card.object_id for item in engine.state.stack))
        for seat in 'BCD':
            self.assertNotIn('Viashino Firstblade', str(session.packet('pilot:' + seat, full=True)))
        session = self.replay(session, load=True)
        before = authoritative_state_hash(session.state)
        denied = session.act('pilot:B', {'action_id': 'turn-face-up:' + card.ref + ':manifest'})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        offered = next(a for a in actions if a['id'] == 'turn-face-up:' + card.ref + ':manifest')
        before_timestamp=session.state.cards[card.object_id].zone_timestamp
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.assertFalse(session.state.cards[card.object_id].face_down)
        self.assertGreater(session.state.cards[card.object_id].zone_timestamp,before_timestamp)
        self.assertEqual(2, session.engine._numeric_stat(card.object_id, 'power'))
        self.assertEqual([], session.state.stack)
        self.replay(session)

    def test_original_manifest_dread_privately_selects_then_moves_remainder_and_replays(self):
        from quorune.record import authoritative_state_hash
        session = self.session(311103)
        engine = session.engine
        spell = self.add(engine, 'Manifest Dread', zone='hand')
        first = self.add(engine, 'Lightning Bolt', zone='library', ref='dread-first')
        second = self.add(engine, 'Viashino Firstblade', zone='library', ref='dread-second')
        library = engine.state.players['A'].zones['library']
        for card in (first, second):
            library.remove(card.object_id)
        library.extend([second.object_id, first.object_id])
        offered = self.ready(session, spell, {'G': 1, 'C': 1})
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        for seat in 'BCD':
            projected = str(session.packet('pilot:' + seat, full=True))
            for card in (first, second):
                self.assertNotIn(card.ref, projected)
        session = self.replay(session, load=True)
        for principal, selected in (('pilot:B', first.ref), ('pilot:A', 'foreign')):
            before = authoritative_state_hash(session.state)
            denied = session.act(principal, {'action_id': 'choose', 'card': selected})
            self.assertFalse(denied.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': 'choose', 'card': second.ref})
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[first.object_id].zone)
        self.assertEqual('battlefield', session.state.cards[second.object_id].zone)
        self.assertTrue(session.state.cards[second.object_id].face_down)
        self.replay(session)

    def test_printed_quote_preserves_zero_and_refuses_absent_or_unsupported_cost(self):
        from quorune.manifest import _printed_creature_price

        game = self.session(7014001)
        for method in ("manifest", "cloak"):
            def quote(cost, line="Creature"):
                return _printed_creature_price(line, cost, method=method, type_parts=game.engine._type_parts)

            for invalid in ("", "{Y}", "{G/G}", "{U}junk"):
                self.assertIsNone(quote(invalid))
            self.assertIsNone(quote("{G/U}", "Instant"))
            self.assertEqual(0, sum(quote("{0}").requirements_dict.values()))
            fixed = quote("{X}{2}{C}")
            self.assertEqual((method, "{0}{2}{C}", ()), (fixed.method, fixed.cost_text, fixed.mana_cost_options))
            self.assertEqual((2, 1), (fixed.requirements_dict["GENERIC"], fixed.requirements_dict["C"]))
            hybrid = quote("{X}{G/U}")
            self.assertEqual(method, hybrid.method)
            self.assertCountEqual([(1, 0), (0, 1)], [
                (dict(opt.requirements)["G"], dict(opt.requirements)["U"])
                for opt in hybrid.mana_cost_options
            ])

    def test_costless_manifest_has_no_paid_action_even_with_mana(self):
        from quorune.manifest import is_manifested
        from quorune.record import authoritative_state_hash
        from quorune.rules.morph_actions import build_turn_face_up_offers
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(7014003)
        card = self.add(game.engine, "Fixture Costless Heron", zone="library", ref="unpriced")
        self.assert_closed(game, card)
        ZoneTransitionOwner(game.engine).move_card(
            card.object_id, "battlefield", controller="A", manifest_entry=True,
        )
        scenario.prepare_checkpoint(self, game, mana={"G": 3, "C": 5})
        self.assertTrue(is_manifested(card))
        self.assertFalse(build_turn_face_up_offers(game.engine, "A", card))
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": f"turn-face-up:{card.ref}:manifest", "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(is_manifested(game.state.cards[card.object_id]))

    def test_manifest_quotes_physical_card_and_filters_unaffordable_routes(self):
        from copy import deepcopy
        from quorune.manifest import manifest_turn_up_spec
        from quorune.rules.morph_actions import build_turn_face_up_offers
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(7014004)
        engine = game.engine
        bird = self.add(engine, "Fixture Morph Heron", zone="library", ref="physical-bird")
        spell = self.add(engine, "Lightning Bolt", zone="library", ref="physical-bolt")
        for card in (bird, spell):
            ZoneTransitionOwner(engine).move_card(
                card.object_id, "battlefield", controller="A", manifest_entry=True,
            )
        # A different face-up characteristic view cannot change the card being shown.
        copied_spell = deepcopy(spell)
        copied_spell.annotations["copy_overrides"] = {
            "type_line": "Creature", "mana_cost": "{0}", "_copiable_oracle_id": bird.oracle_id,
        }
        copied_bird = deepcopy(bird)
        copied_bird.annotations["copy_overrides"] = {
            "type_line": "Instant", "mana_cost": "{R}", "_copiable_oracle_id": spell.oracle_id,
        }
        from unittest.mock import patch
        with patch.dict(engine.state.cards, {spell.object_id: copied_spell, bird.object_id: copied_bird}):
            self.assertIsNone(manifest_turn_up_spec(engine, "A", copied_spell))
            self.assertEqual("{G/U}", manifest_turn_up_spec(engine, "A", copied_bird).cost_text)
        self.assertIsNone(manifest_turn_up_spec(engine, "B", bird))
        self.assertFalse(build_turn_face_up_offers(engine, "A", bird))
        pool = game.state.players["A"].mana_pool
        pool.update({"G": 1})
        green, = build_turn_face_up_offers(engine, "A", bird)
        self.assertEqual("manifest", green.to_dict()["method"])
        self.assertEqual(1, green.to_dict()["requirements"]["G"])
        pool.update({"G": 0, "C": 2})
        morph, = build_turn_face_up_offers(engine, "A", bird)
        self.assertEqual("morph", morph.to_dict()["method"])
        self.assertEqual(2, morph.to_dict()["requirements"]["GENERIC"])

    def test_controller_cannot_use_manifest_during_another_players_priority(self):
        from quorune.manifest import is_manifested
        from quorune.record import authoritative_state_hash
        from quorune.rules.morph_actions import build_turn_face_up_offers
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(7014005)
        card = self.add(game.engine, "Fixture Disguise Heron", zone="library", ref="priority-bird")
        ZoneTransitionOwner(game.engine).move_card(
            card.object_id, "battlefield", controller="A", manifest_entry=True,
        )
        scenario.prepare_checkpoint(self, game, mana={"G": 1})
        offer, = build_turn_face_up_offers(game.engine, "A", card)
        self.assertEqual("manifest", offer.to_dict()["method"])
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "pass"})
        self.assertEqual("B", game.state.priority_player)
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": offer.action_id, "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(is_manifested(game.state.cards[card.object_id]))
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.replay(game, load=True)

    def test_manifest_hybrid_and_morph_choices_pay_once_and_replay(self):
        self._exercise_manifest_prices("morph")

    def test_manifest_hybrid_and_disguise_choices_pay_once_and_replay(self):
        self._exercise_manifest_prices("disguise")

    def _exercise_manifest_prices(self, keyword):
        import json
        from quorune.manifest import is_manifested
        from quorune.record import authoritative_state_hash
        from quorune.rules.morph_actions import build_turn_face_up_offers

        game = self.session(7014002)
        spell = self.add(game.engine, "Soul Summons", zone="hand")
        name = f"Fixture {keyword.title()} Heron"
        card = self.add(game.engine, name, zone="library", ref="hidden-heron")
        library = game.state.players["A"].zones["library"]
        library.remove(card.object_id)
        library.append(card.object_id)
        cast = self.ready(game, spell, {"W": 1, "C": 3, "G": 1, "U": 1})
        self.checkpoint(game)
        result = scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": cast["id"], "pay": "manual", "payment": {"W": 1, "C": 1},
        })
        self.resolve(game)
        original = game
        for route in ("G", "U", keyword):
            with self.subTest(keyword=keyword, route=route):
                game = self.replay(original, load=True)
                current = game.state.cards[card.object_id]
                self.assertTrue(is_manifested(current))
                self.assertEqual("A", game.state.priority_player)
                for seat in "BCD":
                    self.assertFalse(build_turn_face_up_offers(game.engine, seat, current))
                    self.assertNotIn(name, json.dumps(game.packet("pilot:" + seat, full=True)))
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                offers = [a for a in actions if a.get("action") == "turn_face_up"]
                self.assertCountEqual(["manifest", "manifest", keyword], [a["method"] for a in offers])
                self.assertEqual(3, len({a["id"] for a in offers}))
                self.assertEqual({"{G/U}", "{2}"}, {a["cost"] for a in offers})
                printed = [a for a in offers if a["method"] == "manifest"]
                self.assertCountEqual([(1, 0), (0, 1)], [
                    (a["requirements"]["G"], a["requirements"]["U"]) for a in printed
                ])
                if route == keyword:
                    chosen = next(a for a in offers if a["method"] == keyword)
                    self.assertEqual(2, chosen["requirements"]["GENERIC"])
                    payment = {"C": 2}
                else:
                    chosen = next(a for a in printed if a["requirements"][route])
                    payment = {route: 1}
                before = authoritative_state_hash(game.state)
                # A submitted alternative must be the exact advertised option.
                if route != keyword:
                    other = next(a for a in printed if a["id"] != chosen["id"])
                    for forged in (None, other["mana_cost_option"], "complex-999"):
                        rejected = scenario.rejected_action_without_message(self, game.act, "pilot:A", {
                            "action_id": chosen["id"], "mana_cost_option": forged, "pay": "auto",
                        })
                        self.assertEqual(before, authoritative_state_hash(game.state))
                for seat in "BCD":
                    self.assertNotIn(name, json.dumps(game.packet("pilot:" + seat, full=True)))
                for pilot, wrong in (("B", payment), ("A", {"R": 1})):
                    rejected = scenario.rejected_action_without_message(self, game.act, "pilot:" + pilot, {
                        "action_id": chosen["id"], "pay": "manual", "payment": wrong,
                    })
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertTrue(is_manifested(game.state.cards[card.object_id]))
                result = scenario.accepted_action(self, game.act, "pilot:A", {
                    "action_id": chosen["id"], "pay": "manual", "payment": payment,
                })
                self.assertFalse(game.state.stack)
                self.assertEqual("A", game.state.priority_player)
                self.assertEqual((1, 3), tuple(
                    game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness")
                ))
                self.assertFalse(game.state.cards[card.object_id].face_down)
                self.assertEqual(0, game.state.cards[card.object_id].counters.get("+1/+1", 0))
                pool = game.state.players["A"].mana_pool
                self.assertEqual([amount - payment.get(color, 0) for color, amount in
                                  (("C", 2), ("G", 1), ("U", 1))], [pool.get(k, 0) for k in "CGU"])
                after = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {"action_id": chosen["id"], "pay": "auto"}).ok)
                self.assertEqual(after, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                for seat in "BCD":
                    self.assertIn(name, json.dumps(game.packet("pilot:" + seat, full=True)["state"]))
                self.assertEqual(1, sum(e.code == "permanent.turn_face_up" for e in game.state.events))

    def test_original_manifested_megamorph_offers_both_costs_and_counter_only_for_megamorph(self):
        for method in ('manifest', 'megamorph'):
            with self.subTest(method=method):
                session = self.session(311104 + int(method == 'megamorph'))
                engine = session.engine
                spell = self.add(engine, 'Soul Summons', zone='hand')
                card = self.add(engine, 'Aerie Bowmasters', zone='library', ref='manifest-megamorph')
                library = engine.state.players['A'].zones['library']
                library.remove(card.object_id)
                library.append(card.object_id)
                offered = self.ready(session, spell, {'W': 1, 'G': 2, 'C': 8})
                self.checkpoint(session)
                accepted = session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
                self.assertTrue(accepted.ok, accepted.summary)
                self.resolve(session)
                session = self.replay(session, load=True)
                actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                methods = {a.get('method') for a in actions if a.get('action') == 'turn_face_up'}
                self.assertEqual({'manifest', 'megamorph'}, methods)
                offered = next(a for a in actions if a.get('method') == method)
                accepted = session.act('pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertFalse(session.state.cards[card.object_id].face_down)
                self.assertEqual(int(method == 'megamorph'), session.state.cards[card.object_id].counters.get('+1/+1', 0))
                self.replay(session)

    def test_original_sultai_emissary_dies_then_manifests_after_sacrifice_cost(self):
        session = self.session(311106)
        engine = session.engine
        source = self.add(engine, 'Sultai Emissary')
        feeder = self.add(engine, 'Carrion Feeder')
        top = self.add(engine, 'Lightning Bolt', zone='library', ref='manifest-death-top')
        library = engine.state.players['A'].zones['library']
        library.remove(top.object_id)
        library.append(top.object_id)
        offered = self.ready(session, feeder, {})
        self.checkpoint(session)
        accepted = session.act('pilot:A', {'action_id': offered['id'], 'cost_cards': [source.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        session = self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[source.object_id].zone)
        self.assertEqual(1, session.state.cards[feeder.object_id].counters.get('+1/+1', 0))
        self.assertTrue(session.state.cards[top.object_id].face_down)
        self.assertEqual('battlefield', session.state.cards[top.object_id].zone)
        self.replay(session)

    def test_manifested_instant_has_no_turn_up_offer_or_accepted_action(self):
        from quorune.record import authoritative_state_hash
        session = self.session(311107)
        engine = session.engine
        spell = self.add(engine, 'Soul Summons', zone='hand')
        card = self.add(engine, 'Lightning Bolt', zone='library', ref='manifest-instant')
        library = engine.state.players['A'].zones['library']
        library.remove(card.object_id)
        library.append(card.object_id)
        offered = self.ready(session, spell, {'W': 1, 'C': 2})
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, 'pilot:A', {'action_id': offered['id'], 'pay': 'auto'})
        self.resolve(session)
        actions = session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        self.assertFalse(any(a.get('card') == card.ref and a.get('action') == 'turn_face_up' for a in actions))
        before = authoritative_state_hash(session.state)
        denied = session.act('pilot:A', {'action': 'turn_face_up', 'card': card.ref, 'method': 'manifest', 'pay': 'auto'})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.replay(session)

    def test_typed_entry_manifests_noncreature_without_printed_characteristics(self):
        from quorune.zone_transitions import ZoneTransitionOwner
        for name in ('Lightning Bolt', 'Viashino Firstblade'):
            with self.subTest(name=name):
                session = self.session(311100)
                engine = session.engine
                card = self.add(engine, name, zone='library', ref='manifest-owner-card')
                ZoneTransitionOwner(engine).move_card(card.object_id, 'battlefield', controller='A',
                    manifest_entry=True, semantic_events=True, reason='Manifest owner diagnostic')
                self.assertTrue(card.face_down)
                self.assertEqual('battlefield', card.zone)
                self.assertEqual((2, 2), (engine._numeric_stat(card.object_id, 'power'), engine._numeric_stat(card.object_id, 'toughness')))
                self.assertEqual([], engine._effective_card_data(card)['keywords'])
                self.assertEqual([], engine.state.stack)
                for seat in 'BCD':
                    projected = str(session.packet('pilot:' + seat, full=True))
                    self.assertNotIn(name, projected)

    def test_manifested_creature_has_controller_mana_turn_up_action_and_noncreature_does_not(self):
        from quorune.zone_transitions import ZoneTransitionOwner
        from quorune.rules.morph_actions import build_turn_face_up_offer
        session = self.session(311101)
        engine = session.engine
        creature = self.add(engine, 'Viashino Firstblade', zone='library', ref='manifest-turn-up')
        instant = self.add(engine, 'Lightning Bolt', zone='library', ref='manifest-noncreature')
        for card in (creature, instant):
            ZoneTransitionOwner(engine).move_card(card.object_id, 'battlefield', controller='A',
                manifest_entry=True, semantic_events=True, reason='Manifest turn-up owner diagnostic')
        engine.state.players['A'].mana_pool.update({'W': 1, 'R': 1, 'C': 1})
        self.assertIsNotNone(build_turn_face_up_offer(engine, 'A', creature))
        self.assertIsNone(build_turn_face_up_offer(engine, 'B', creature))
        self.assertIsNone(build_turn_face_up_offer(engine, 'A', instant))


from inherited_composition_fixture import InheritedNativeFixture


class CreatureCardEntryAdmissionTests(InheritedNativeFixture, unittest.TestCase):
    cage = "Grafdigger's Cage"

    @classmethod
    def setUpClass(cls):
        import json
        import tempfile
        from pathlib import Path
        from common import ROOT
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        local = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        base = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
        base["cards"] = [row for row in base["cards"] if row["name"] in {"Generic Bound Commander", "Generic Bound Plains"}]
        base["rulings"] = []
        basic = local / "basic.json"
        basic.write_text(json.dumps(base), encoding="utf-8")
        database = local / "entry-admission.sqlite3"
        build_fixture_database([basic, fixtures / "creature-card-entry-admission-cards.json"], database)
        cls.db = CardDatabase(database)
        attach_fixture_db_deck(cls, database, 'Original card entry admission', db=cls.db)

    @staticmethod
    def actions(game):
        return game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]

    def test_actual_cage_removes_creature_land_offer_without_consuming_the_play(self):
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash
        from quorune.rules.land_play_permissions import land_play_accounting

        game = self.session(61417701)
        cage = self.add(game.engine, self.cage, zone="hand")
        crucible = self.add(game.engine, "Crucible of Worlds")
        arbor = self.add(game.engine, "Dryad Arbor", zone="graveyard")
        plains = self.add(game.engine, "Plains", zone="graveyard")
        flashback = self.add(game.engine, "Deep Analysis", zone="graveyard")
        for card in (cage, crucible, arbor, flashback):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 1})
        old_land, = [row for row in self.actions(game) if row.get("card") == arbor.ref]
        self.assertEqual("play_land", old_land["action"])
        self.assertTrue(any(row.get("card") == flashback.ref for row in self.actions(game)))
        self.cast_for(game, "A", cage)
        self.resolve_top(game)
        self.priority(game, "A")
        self.assertFalse(any(row.get("card") in {arbor.ref, flashback.ref} for row in self.actions(game)))
        self.assertEqual("graveyard", game.state.cards[arbor.object_id].zone)
        allowance = land_play_accounting(game.engine, "A")
        before = authoritative_state_hash(game.state)
        result = scenario.rejected_action(self, game.act, "pilot:A", {"action_id": old_land["id"]})
        self.assertEqual(before, authoritative_state_hash(game.state))
        with self.assertRaisesRegex(GameRuleError, "cannot enter the battlefield"):
            game.engine._play_land("A", {"card": arbor.ref, "from": "graveyard"})
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(allowance, land_play_accounting(game.engine, "A"))
        self.assertFalse(game.engine._current_turn_history("land_played"))
        legal, = [row for row in self.actions(game) if row.get("card") == plains.ref]
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": legal["id"]})
        self.assertEqual("battlefield", game.state.cards[plains.object_id].zone)
        self.assertEqual((allowance[0], allowance[1] + 1), land_play_accounting(game.engine, "A"))
        self.assertEqual(1, len(tuple(game.engine._current_turn_history("land_played"))))
        self.replay(game, load=True)

    def test_cloak_veto_preserves_face_library_position_and_characteristics(self):
        from copy import deepcopy
        from quorune.manifest import is_cloaked, face_down_entry_source_zone
        from quorune.record import authoritative_state_hash
        from quorune.zone_transitions import ZoneTransitionOwner

        self.assertTrue(face_down_entry_source_zone("library", cloaked=True))
        self.assertFalse(face_down_entry_source_zone("hand", cloaked=True))
        self.assertTrue(face_down_entry_source_zone("hand", cloaked=False))
        for denied in (False, True):
            with self.subTest(cage=denied):
                game = self.session(70158006)
                if denied:
                    self.assert_closed(game, self.add(game.engine, self.cage))
                card = self.add(game.engine, "Lightning Bolt", zone="library", ref="cloak-subject")
                self.add(game.engine, "Grizzly Bears", zone="library", ref="cloak-neighbor")
                library = game.state.players["A"].zones["library"]
                original = list(library)
                self.assertFalse(card.face_down)
                snapshot = deepcopy(card)
                before = authoritative_state_hash(game.state)
                ZoneTransitionOwner(game.engine).move_card(
                    card.object_id, "battlefield", controller="A", cloak_entry=True,
                )
                if denied:
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertEqual(original, game.state.players["A"].zones["library"])
                    self.assertEqual(snapshot, game.state.cards[card.object_id])
                    self.assertFalse(is_cloaked(card))
                else:
                    self.assertTrue(is_cloaked(card))
                    self.assertEqual([key for key in original if key != card.object_id],
                                     game.state.players["A"].zones["library"])
                    self.assertEqual(1 + snapshot.zone_change_counter, card.zone_change_counter)

    def test_actual_manifest_dread_moves_all_unmanifested_cards_and_cloak_is_denied(self):
        import json
        from quorune.record import authoritative_state_hash
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(70162701)
        cage = self.add(game.engine, self.cage)
        spell = self.add(game.engine, "Manifest Dread", zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", zone="library", ref="entry-admission-dread-first")
        noncreature = self.add(game.engine, "Lightning Bolt", zone="library", ref="entry-admission-dread-second")
        for card in (cage, spell):
            self.assert_closed(game, card)
        before = authoritative_state_hash(game.state)
        ZoneTransitionOwner(game.engine).move_card(noncreature.object_id, "battlefield", controller="A", cloak_entry=True)
        self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "G": 1})
        self.cast_for(game, "A", spell)
        for seat in "BCD":
            shown = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(creature.ref, shown)
            self.assertNotIn(noncreature.ref, shown)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        look, = [event for event in game.state.events if event.code == "library.look"]
        self.assertEqual({"A", "analyst"}, set(look.visibility))
        for source in (creature, noncreature):
            current = game.state.cards[source.object_id]
            self.assertEqual("graveyard", current.zone)
            self.assertFalse(current.face_down)
        self.replay(game, load=True)

    def test_actual_artifact_return_reads_original_creature_type_before_copy_choices(self):
        game = self.session(61417702)
        cage = self.add(game.engine, self.cage)
        first = self.add(game.engine, "Refurbish", zone="hand", ref="entry-refurbish-first")
        second = self.add(game.engine, "Refurbish", zone="hand", ref="entry-refurbish-second")
        blocked = self.add(game.engine, "Phyrexian Metamorph", zone="graveyard")
        admitted = self.add(game.engine, "Sculpting Steel", zone="graveyard")
        copy_target = self.add(game.engine, "Ornithopter", seat="B")
        self.add(game.engine, "Sol Ring", seat="C")
        for card in (cage, first, blocked, admitted):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 6, "W": 2})
        self.cast_for(game, "A", first, [blocked.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[blocked.object_id].zone)
        self.assertEqual(blocked.logical_object_id, game.state.cards[blocked.object_id].logical_object_id)
        self.cast_for(game, "A", second, [admitted.ref])
        pending = self.resolve(game)
        self.assertEqual("replacement.order", pending.kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        copy, = [row for row in options if copy_target.ref in row["id"] and not row["id"].startswith("decline:")]
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "replacement": copy["id"]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[admitted.object_id]
        self.assertEqual("battlefield", current.zone)
        self.assertEqual("Ornithopter", game.engine.display_name(current.object_id))
        self.replay(game, load=True)

    def test_actual_simultaneous_batch_uses_only_pre_event_cage_sources(self):
        from quorune.zone_transitions import ZoneTransitionOwner

        for active in (False, True):
            with self.subTest(active=active):
                game = self.session(61417703 + active)
                source = self.add(game.engine, self.cage, zone="battlefield" if active else "graveyard")
                creature = self.add(game.engine, "Ornithopter", zone="graveyard")
                artifact = self.add(game.engine, "Sol Ring", zone="graveyard")
                spell = self.add(game.engine, "Open the Vaults", zone="hand")
                for card in (source, spell):
                    self.assert_closed(game, card)
                scenario.prepare_checkpoint(self, game, mana={"C": 4, "W": 2})
                self.cast_for(game, "A", spell)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard" if active else "battlefield", game.state.cards[creature.object_id].zone)
                for card in (artifact, source):
                    self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
                game = self.replay(game, load=True)
                if active:
                    moved = ZoneTransitionOwner(game.engine).move_cards_simultaneously((
                        (source.object_id, "graveyard"), (creature.object_id, "battlefield"),
                    ), reason="Two original zone requests")
                    self.assertEqual([source.object_id], [card.object_id for card in moved])
                    self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
                    moved = game.engine.move_card(creature.object_id, "battlefield", reason="A later separate request")
                    self.assertEqual("battlefield", moved.zone)

    def test_actual_denied_devour_never_offers_or_consumes_an_entry_cost(self):
        game = self.session(61417705)
        cage = self.add(game.engine, self.cage)
        spell = self.add(game.engine, "Zombify", zone="hand")
        creature = self.add(game.engine, "Thunder-Thrash Elder", zone="graveyard")
        other = self.add(game.engine, "Grizzly Bears")
        for card in (cage, spell, creature):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "B": 1})
        self.cast_for(game, "A", spell, [creature.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
        self.assertFalse(game.engine._current_turn_history("permanent_sacrificed"))
        self.replay(game, load=True)


if __name__ == '__main__':
    unittest.main()
