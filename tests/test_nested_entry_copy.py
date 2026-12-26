from __future__ import annotations

import unittest,json,tempfile
from pathlib import Path
from common import ROOT
import test_conditional_copy_values as controls
from native_database_fixture import native_database_teardown
from fixture_db_support import attach_fixture_db_deck


class CopyReplacementOccurrenceTests(unittest.TestCase):
    def test_occurrence_is_optional_closed_and_consumes_all_candidate_alternatives(self):
        from quorune.replacement import ReplacementEffect,ReplacementClass,ReplaceableEvent
        from quorune.replacement.operations import SetField
        from quorune.replacement.applicability import replacement_choice
        from quorune.replacement.application import apply_replacement
        base=ReplacementEffect('first','source','zone.change',ReplacementClass.ENTERS_COPY,operations=(SetField('entry_copy_source','first'),),optional=True)
        self.assertNotIn('occurrence_id',base.to_dict())
        first=__import__('dataclasses').replace(base,occurrence_id='same-ability')
        second=__import__('dataclasses').replace(first,effect_id='second')
        self.assertEqual(first,ReplacementEffect.from_dict(json.loads(json.dumps(first.to_dict()))))
        event=ReplaceableEvent('event','zone.change','A',{'destination':'battlefield','entry_copy_source':None})
        choice=replacement_choice(event,(first,second));self.assertEqual(2,len(choice.options))
        applied=apply_replacement(choice,(first,second),'first')
        self.assertIsNone(replacement_choice(applied,(first,second)))
        declined=apply_replacement(choice,(first,second),'decline:first')
        self.assertIsNone(replacement_choice(declined,(first,second)))
        for value in ('',True,[]):
            with self.assertRaises(ValueError):__import__('dataclasses').replace(base,occurrence_id=value)
        with self.assertRaises(ValueError):
            __import__('dataclasses').replace(first,replacement_class=ReplacementClass.OTHER)

    def test_different_occurrence_can_apply_after_form_change_but_same_one_cannot(self):
        from quorune.replacement import ReplacementEffect,ReplacementClass,ReplaceableEvent
        from quorune.replacement.operations import SetField
        from quorune.replacement.applicability import replacement_choice
        from quorune.replacement.application import apply_replacement
        first=ReplacementEffect('a','source','zone.change',ReplacementClass.ENTERS_COPY,
            conditions={'entry_copy_form':{'eq':None}},operations=(SetField('entry_copy_form','copier'),),occurrence_id='ability-a')
        second=ReplacementEffect('b','source','zone.change',ReplacementClass.ENTERS_COPY,
            conditions={'entry_copy_form':{'eq':'copier'}},operations=(SetField('entry_copy_form','final'),),occurrence_id='ability-b')
        event=ReplaceableEvent('e','zone.change','A',{})
        event=apply_replacement(replacement_choice(event,(first,second)),(first,second),'a')
        self.assertEqual(('b',),replacement_choice(event,(first,second)).options)
        event=apply_replacement(replacement_choice(event,(first,second)),(first,second),'b')
        self.assertIsNone(replacement_choice(event,(first,second)))

    def test_shared_occurrence_omission_is_killed_by_alternative_consumption(self):
        from dataclasses import replace
        from unittest.mock import patch
        import quorune.replacement.applicability as owner
        original=owner.canonical_effects
        def omit(effects):
            return tuple(replace(effect,occurrence_id=None) for effect in original(effects))
        method='test_occurrence_is_optional_closed_and_consumes_all_candidate_alternatives'
        with patch.object(owner,'canonical_effects',side_effect=omit),self.assertRaises(AssertionError):
            getattr(type(self)(method),method)()


class NestedEntryCopyRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add=True
    session=controls.ConditionalCopyRuntimeTests.session
    add=controls.ConditionalCopyRuntimeTests.add
    prepare=controls.ConditionalCopyRuntimeTests.prepare
    cast=controls.ConditionalCopyRuntimeTests.cast
    resolve=controls.ConditionalCopyRuntimeTests.resolve
    replay=controls.ConditionalCopyRuntimeTests.replay
    checkpoint=controls.ConditionalCopyRuntimeTests.checkpoint
    choose_copy=controls.ConditionalCopyRuntimeTests.choose_copy
    assert_closed=controls.ConditionalCopyRuntimeTests.assert_closed
    @classmethod
    def setUpClass(cls):
        from scripts.build_test_database import build_fixture_database
        cls.temp=tempfile.TemporaryDirectory();path=Path(cls.temp.name)/'nested-copy.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/conditional-copy-value-cards.json',ROOT/'tests/fixtures/copied-self-entry-counter-cards.json'],path)
        attach_fixture_db_deck(cls, path, 'Nested copy')
    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def fixture(self,seed,*,token=False):
        s=self.session(seed);e=s.engine
        copier=self.add(e,'Vizier of Many Faces',ref='uncopied-candidate');copier.counters['+1/+1']=1
        target=self.add(e,'Elvish Visionary',ref='nested-final-source')
        source=self.add(e,'Cackling Counterpart' if token else 'Clone',zone='hand',ref='nested-entering-source')
        self.prepare(s,mana={'U':8,'C':8});self.checkpoint(s)
        return s,source,copier,target

    def choose_current(self,s,target):
        decision=s.state.pending_decision;self.assertIsNotNone(decision);self.assertEqual('replacement.order',decision.kind)
        options=s.packet('pilot:A',full=True)['decision']['ctx']['options']
        rows=[r for r in options if target.ref in r['id'] and not r['id'].startswith('decline:')]
        self.assertTrue(rows,[(r['id'],r.get('label')) for r in options])
        result=s.act('pilot:A',{'action_id':'choose','replacement':rows[0]['id']});self.assertTrue(result.ok,result.summary)
        return self.resolve(s)

    def _master_game(self, seed, lands=("Island", "Plains")):
        from common import DB_PATH
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        # Original source, ruling and cast data must come from the selected job's catalog.
        if "db" not in vars(self):
            self.db = self.enterContext(CardDatabase(DB_PATH))
            self.registry = load_default_capability_registry()
            commander = "Isamaru, Hound of Konda"
            self.deck = DeckDefinition("Copiable land definition", [
                DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
            ], [commander])
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Colossal Clone Master", zone="hand", ref="incoming-master")
        self.assertEqual("94fee2cf-7604-48fa-9d3c-03ca4af0edfd", source.oracle_id)
        self.assert_closed(game, source)
        for index, name in enumerate(lands):
            self.add(game.engine, name, ref=f"counted-land-{index}")
        return game, source

    def _master_ready(self, game):
        game.state.players["A"].land_plays_remaining = 1
        game.state.players["B"].mana_pool.update({"C": 4, "U": 2})
        self.prepare(game, mana={"C": 24, "W": 4, "U": 12, "G": 6, "B": 4})
        self.checkpoint(game)

    def _master_offer(self, game, source):
        self.cast(game, "A", source)
        self.assertFalse(game.state.stack[-1].targets)
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["A"]), (decision.kind, decision.actors))
        self.assertEqual("stack", game.state.cards[source.object_id].zone)
        self.assertEqual(1, len(game.state.stack))
        return game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]

    def _master_stats(self, game, source, power, toughness=None):
        live = game.state.cards[source.object_id]
        self.assertEqual("battlefield", live.zone)
        actual = tuple(game.engine._numeric_stat(live.object_id, stat) for stat in ("power", "toughness"))
        self.assertEqual((power, power if toughness is None else toughness), actual)
        return live

    def test_clone_master_entry_choice_is_optional_nontargeting_and_incarnation_scoped(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game, source = self._master_game(707950)
        model = self.add(game.engine, "Invisible Stalker", seat="B", ref="hexproof-model")
        own = self.add(game.engine, "Elvish Lookout", ref="shrouded-model")
        hidden = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="unseen-model")
        phased = self.add(game.engine, "Ornithopter", seat="C", ref="absent-model")
        phased.phased_out = True
        self._master_ready(game)
        options = self._master_offer(game, source)
        self.assertEqual({model.ref, own.ref}, {
            row["id"].rsplit(":", 1)[-1] for row in options if not row["id"].startswith("decline:")
        })
        self.assertTrue(any(row["id"].startswith("decline:") for row in options))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertIsNone(game.packet(principal, full=True)["decision"])
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        selected = next(row["id"] for row in options if row["id"].endswith(":" + model.ref)
                        and not row["id"].startswith("decline:"))
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "replacement": selected}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
        for forged in (source.ref, hidden.ref, phased.ref, "missing"):
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:A", {**command, "replacement": selected.removesuffix(model.ref) + forged},
            )
        self.assertIsNone(self.choose_current(game, model))
        self.assertEqual("Invisible Stalker", game.engine.display_name(source.object_id))
        self._master_stats(game, source, 2)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        self.replay(game)

    def test_clone_master_decline_without_a_model_or_under_a_toughness_bonus(self):
        import scenario_protocol_fixture as scenario

        for index, branch in enumerate(("empty", "decline", "boost", "zero-lands")):
            with self.subTest(branch=branch):
                game, source = self._master_game(707951 + index, () if branch == "zero-lands" else ("Island",))
                if branch != "empty":
                    model = self.add(game.engine, "Grizzly Bears", seat="B")
                if branch == "boost":
                    self.add(game.engine, "Glorious Anthem")
                self._master_ready(game)
                if branch == "empty":
                    self.cast(game, "A", source)
                else:
                    options = self._master_offer(game, source)
                    if branch == "zero-lands":
                        self.assertIsNone(self.choose_current(game, model))
                    else:
                        decline = next(row["id"] for row in options if row["id"].startswith("decline:"))
                        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": decline})
                self.assertIsNone(self.resolve(game))
                if branch == "boost":
                    card = self._master_stats(game, source, 1)
                    self.assertEqual("Colossal Clone Master", game.engine.display_name(card.object_id))
                    self.assertFalse(card.annotations.get("copy_overrides"))
                else:
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.replay(game)

    def test_clone_master_nonlegendary_and_definition_pass_to_a_later_copy(self):
        game, source = self._master_game(707956, ("Island", "Plains", "Swamp"))
        model = self.add(game.engine, "Isamaru, Hound of Konda", ref="legendary-model")
        echo = self.add(game.engine, "Clone", zone="hand", ref="later-clone")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        self._master_ready(game)
        self._master_offer(game, source)
        self.assertIsNone(self.choose_current(game, model))
        self.assertIn("legendary", game.engine._effective_type_parts(game.state.cards[model.object_id])[2])
        self._master_offer(game, echo)
        self.assertIsNone(self.choose_current(game, source))
        for copy in (source, echo):
            current = self._master_stats(game, copy, 3)
            self.assertEqual("Isamaru, Hound of Konda", game.engine.display_name(current.object_id))
            self.assertNotIn("legendary", game.engine._effective_type_parts(current)[2])
        self.cast(game, "A", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual("Colossal Clone Master", game.engine.display_name(source.object_id))
        self._master_stats(game, echo, 3)
        self.replay(game)

    def test_clone_master_distinct_current_land_names_track_controller_and_layers(self):
        import scenario_protocol_fixture as scenario

        game, source = self._master_game(707957, ("Plains", "Plains", "Snow-Covered Plains"))
        self.add(game.engine, "Island", seat="B")
        self.add(game.engine, "Mountain", seat="C")
        model = self.add(game.engine, "Grizzly Bears")
        land = self.add(game.engine, "Forest", zone="hand")
        donate = self.add(game.engine, "Donate", zone="hand")
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        humble = self.add(game.engine, "Humble", zone="hand")
        self._master_ready(game)
        self._master_offer(game, source)
        self.assertIsNone(self.choose_current(game, model))
        self._master_stats(game, source, 2)
        play, = [a for a in game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                 if a["id"] == f"play-land:{land.ref}"]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": play["id"]})
        self._master_stats(game, source, 3)
        self.cast(game, "A", donate, ["B", source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", self._master_stats(game, source, 1).controller)
        self.cast(game, "A", growth, [source.ref])
        self.assertIsNone(self.resolve(game))
        self._master_stats(game, source, 4)
        self.cast(game, "A", humble, [source.ref])
        self.assertIsNone(self.resolve(game))
        self._master_stats(game, source, 3, 4)
        self.replay(game, load=True)

        # The new land creature itself contributes its name to the live query.
        game, source = self._master_game(707958, ("Forest",))
        target = self.add(game.engine, "Dryad Arbor", seat="B")
        self._master_ready(game)
        self._master_offer(game, source)
        self.assertIsNone(self.choose_current(game, target))
        self.assertEqual({"creature", "land"}, set(game.engine._effective_type_parts(self._master_stats(game, source, 2))[0]))
        self.replay(game)

        # The added definition applies after the donor's original definition in layer 7a.
        game, source = self._master_game(707966, ())
        model = self.add(game.engine, "Maro", seat="B")
        echo = self.add(game.engine, "Clone", zone="hand", ref="second-definition-copy")
        stage = self.add(game.engine, "Thespian's Stage", ref="copying-land")
        forest = self.add(game.engine, "Forest", ref="original-forest")
        phased = self.add(game.engine, "Mountain", ref="phased-mountain")
        phased.phased_out = True
        self._master_ready(game)
        self._master_offer(game, source)
        self.assertIsNone(self.choose_current(game, model))
        self._master_stats(game, source, 2)
        self._master_offer(game, echo)
        self.assertIsNone(self.choose_current(game, source))
        self._master_stats(game, echo, 2)
        game = self.replay(game, load=True)
        self._master_stats(game, source, 2)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        change, = [a for a in actions if a["id"].startswith(f"activate:{stage.ref}:") and a.get("target_schema")]
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": change["id"], "targets": [forest.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("Forest", game.engine.display_name(stage.object_id))
        self._master_stats(game, source, 1)
        self._master_stats(game, echo, 1)
        self.replay(game)

    def test_clone_master_copies_current_token_and_nested_forms_without_transient_values(self):
        from quorune.attachments import attach_objects

        game, source = self._master_game(707959)
        alarm = self.add(game.engine, "Raise the Alarm", zone="hand")
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        self._master_ready(game)
        self.cast(game, "A", alarm)
        self.assertIsNone(self.resolve(game))
        token, spare = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.cast(game, "A", growth, [token.ref])
        self.assertIsNone(self.resolve(game))
        self._master_stats(game, token, 4)
        self._master_offer(game, source)
        self.assertIsNone(self.choose_current(game, token))
        copy = self._master_stats(game, source, 2)
        self.assertFalse(copy.is_token)
        self.assertEqual("Soldier Token", game.engine.display_name(copy.object_id))
        self.assertEqual(["W"], game.engine._effective_card_data(copy)["colors"])
        self.assertEqual({"soldier"}, set(game.engine._effective_type_parts(copy)[1]))
        self._master_stats(game, spare, 1)
        self.replay(game)

        game, source = self._master_game(707960, ("Island", "Island", "Forest", "Plains"))
        model = self.add(game.engine, "Runeclaw Bear", seat="B")
        clone = self.add(game.engine, "Clone", zone="hand")
        aura = self.add(game.engine, "Unholy Strength", seat="B")
        equipment = self.add(game.engine, "Bonesplitter", seat="B")
        for card in (aura, equipment):
            attach_objects(game.state.cards, card, model, source_timestamp=card.zone_timestamp, players=game.state.players)
        model.counters["+1/+1"] = 5
        model.tapped = True
        self._master_ready(game)
        self.cast(game, "A", clone)
        game = self.choose_copy(game, model)
        first = self._master_stats(game, clone, 2)
        self.assertFalse(first.tapped or first.counters)
        self._master_offer(game, source)
        self.assertIsNone(self.choose_current(game, first))
        result = self._master_stats(game, source, 3)
        self.assertEqual("Runeclaw Bear", game.engine.display_name(result.object_id))
        self.assertFalse(result.tapped or result.counters)
        for card in (aura, equipment):
            self.assertEqual(model.object_id, game.state.cards[card.object_id].attached_to)
        self.replay(game)

    def test_clone_master_copies_face_and_zero_x_cost_without_copying_animation(self):
        import scenario_protocol_fixture as scenario

        game, source = self._master_game(707961)
        model = self.add(game.engine, "Ulvenwald Captive // Ulvenwald Abomination")
        model.acquired_control_turn_count = -1
        self._master_ready(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        transform, = [a for a in actions if a["id"].startswith("activate:" + model.ref + ":")
                      and "Transform" in a["label"]]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": transform["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("Ulvenwald Abomination", game.state.cards[model.object_id].active_face)
        self._master_offer(game, source)
        self.assertIsNone(self.choose_current(game, model))
        self.assertEqual("Ulvenwald Abomination", game.engine.display_name(source.object_id))
        self._master_stats(game, source, 2)
        self.replay(game)

        game, source = self._master_game(707962)
        x_card = self.add(game.engine, "Stonecoil Serpent", seat="B")
        x_card.counters["+1/+1"] = 5
        self._master_ready(game)
        self._master_offer(game, source)
        self.assertIsNone(self.choose_current(game, x_card))
        result = self._master_stats(game, source, 2)
        data = game.engine._effective_card_data(result)
        self.assertEqual(("{X}", 0), (data["mana_cost"], data["mana_value"]))
        self.assertFalse(result.counters)
        self.assertEqual(5, game.state.cards[x_card.object_id].counters["+1/+1"])
        self.replay(game)

        game, source = self._master_game(707963, ())
        bomb = self.add(game.engine, "Lifespark Spellbomb")
        land = self.add(game.engine, "Snow-Covered Plains")
        self._master_ready(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        animate, = [row for row in actions if row["id"].startswith(f"activate:{bomb.ref}:") and row.get("target_schema")]
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": animate["id"], "targets": [land.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertIn("creature", game.engine._effective_type_parts(game.state.cards[land.object_id])[0])
        self._master_offer(game, source)
        self.assertIsNone(self.choose_current(game, land))
        types, subtypes, supertypes = game.engine._effective_type_parts(game.state.cards[source.object_id])
        self.assertEqual(({"land"}, {"plains"}, {"snow", "basic"}), (set(types), set(subtypes), set(supertypes)))
        self.replay(game)

    def test_clone_master_copied_entry_replacements_precede_one_final_trigger(self):
        import scenario_protocol_fixture as scenario

        game, source = self._master_game(707964)
        counter = self.add(game.engine, "Triskelion", seat="B")
        counter.counters["+1/+1"] = 9
        self._master_ready(game)
        self._master_offer(game, source)
        self.assertIsNone(self.choose_current(game, counter))
        result = self._master_stats(game, source, 5)
        self.assertEqual({"+1/+1": 3}, result.counters)
        self.assertEqual(9, game.state.cards[counter.object_id].counters["+1/+1"])
        self.replay(game)

        game, source = self._master_game(707965)
        copier = self.add(game.engine, "Vizier of Many Faces", ref="second-entry")
        copier.counters["+1/+1"] = 1
        donor = self.add(game.engine, "Elvish Visionary", seat="C", ref="final-entry")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self._master_ready(game)
        self._master_offer(game, source)
        self.assertEqual("replacement.order", self.choose_current(game, copier).kind)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected, = [row["id"] for row in options if row["id"].endswith(":" + donor.ref)
                     and not row["id"].startswith("decline:")]
        before = len(game.state.players["A"].draw_history)
        private = game.state.players["A"].zones["library"][-1]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "replacement": selected})
        trigger, = game.state.stack
        self.assertEqual(("triggered_ability", source.object_id, "A"),
                         (trigger.kind, trigger.source_object_id, trigger.controller))
        self.assertEqual("Elvish Visionary", game.engine.display_name(source.object_id))
        self.cast(game, "B", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual(before + 1, len(game.state.players["A"].draw_history))
        self.assertIn(private, game.state.players["A"].zones["hand"])
        for seat in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(private, json.dumps(game.packet(seat, full=True)))
        self.replay(game, load=True)

    def test_clone_master_whole_copy_contract_rejects_missing_definition_and_authority(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.entry_copy import DISTINCT_LAND_COPY_CAPABILITY, EntryCopySpec
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantic_runtime.context import SemanticNodeError
        from quorune.semantic_runtime.entry_copy import entry_copy_handler
        from test_controller_creature_keyword_absence import register_card

        self._master_game(707967)
        record = self.db.lookup("Colossal Clone Master", fuzzy=False)
        self.assertEqual(6, len(self.db.rulings(record)))

        def compile_record(row):
            return compile_oracle_card(row, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_record(record)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.lowerable)
        self.assertEqual((0, len(record.oracle_text), record.oracle_text), (node.span.start, node.span.end, node.text))
        report, registry = register_card(self.db, self.registry, record.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        program, = registry.programs_for_oracle(record.oracle_id)
        descriptor, = program.handlers
        handler = entry_copy_handler(descriptor["schema_version"])
        spec = handler.validated_entry_spec(descriptor, program)
        self.assertTrue(spec.distinct_land_definition)
        self.assertTrue(spec.exception.remove_legendary)
        self.assertIsNone(program.target_schema)
        expected = {
            DISTINCT_LAND_COPY_CAPABILITY, "zone.entry.fixed_copy", "zone.change.destination_replacement",
            "quantity_expression.distinct_public_names", "continuous.characteristics.composition_copiable_values",
            "continuous.characteristics.query_power_toughness_definition",
        }
        self.assertLessEqual(expected, set(handler.required_capabilities(descriptor)))
        for cap in sorted(expected):
            with self.subTest(withdrawn=cap):
                deps = [d for d in program.capability_dependencies if d != cap]
                stripped = replace(program, capability_dependencies=deps,
                                   capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                bound = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(bound["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + cap, bound["blockers"])
        for invalid in ({"selection": {}}, {"selection": {**spec.to_dict()["selection"], "controller": "$controller"}}):
            with self.assertRaises(ValueError):
                EntryCopySpec.from_dict({**spec.to_dict(), **invalid})
        bare = replace(spec, exception=replace(spec.exception, add_ability_fragments=()))
        with self.assertRaises(SemanticNodeError):
            handler.validated_entry_spec({**descriptor, "copy": bare.to_dict()}, program)
        with self.assertRaises(ValueError):
            replace(spec, exception=replace(spec.exception, remove_legendary=False))
        for before, after in (("any creature on the battlefield", "a creature you control"),
                              ("differently named lands", "basic land types among lands"),
                              ("power and toughness are each", "power is"),
                              ("you control.", "you control. Draw a card.")):
            with self.subTest(unsupported=after):
                self.assertNotEqual("exact", compile_record(replace(record, oracle_text=record.oracle_text.replace(before, after))).status)
        with patch("quorune.compiler.entry_copy_ability_nodes._distinct_land_definition_copy", return_value=None):
            self.assertNotEqual("exact", compile_record(record).status)
        self.assertEqual("exact", compile_record(self.db.lookup("Clone")).status)

    def test_unselected_copier_candidate_does_not_break_safe_clone_choice(self):
        s,source,copier,target=self.fixture(707270)
        self.cast(s,'A',source);self.assertIsNotNone(self.resolve(s))
        self.assertIsNone(self.choose_current(s,target))
        self.assertEqual('Elvish Visionary',s.engine.display_name(source.object_id))
        self.assertEqual('battlefield',s.state.cards[copier.object_id].zone);self.replay(s,load=True)

    def test_ordinary_token_copy_of_uncopied_vizier_acquires_entry_choice_without_embalm(self):
        s,source,copier,target=self.fixture(707271,token=True)
        self.cast(s,'A',source,[copier.ref]);self.assertIsNotNone(self.resolve(s))
        self.assertIsNone(self.choose_current(s,target))
        tokens=[c for c in s.state.cards.values() if c.is_token and c.zone=='battlefield'];self.assertEqual(1,len(tokens))
        data=s.engine._effective_card_data(tokens[0])
        self.assertEqual(('{1}{G}',2,['G']),(data['mana_cost'],data['mana_value'],data['colors']))
        self.assertNotIn('zombie',s.engine._type_parts(data['type_line'])[1]);self.replay(s,load=True)

    def test_chosen_vizier_copy_acquires_second_copy_before_only_final_entry_draw(self):
        from quorune.record import authoritative_state_hash
        s,source,copier,target=self.fixture(707272)
        private={seat:self.add(s.engine,'Generic Bound Body',seat=seat,zone='hand',ref='nested-private-hand-'+seat) for seat in 'ABCD'}
        self.assert_closed(s,source);self.assert_closed(s,copier);self.checkpoint(s)
        before=len(s.state.players['A'].zones['hand'])
        self.cast(s,'A',source);self.assertIsNotNone(self.resolve(s))
        self.assertIsNotNone(self.choose_current(s,copier))
        self.assertEqual('stack',s.state.cards[source.object_id].zone)
        s=self.replay(s,load=True)
        option=next(row['id'] for row in s.packet('pilot:A',full=True)['decision']['ctx']['options'] if target.ref in row['id'] and not row['id'].startswith('decline:'))
        unchanged=authoritative_state_hash(s.state)
        rejected=s.act('pilot:C',{'action_id':'choose','replacement':option})
        self.assertFalse(rejected.ok);self.assertEqual(unchanged,authoritative_state_hash(s.state))
        for viewer in 'ABCD':
            packet=json.dumps(s.packet('pilot:'+viewer,full=True))
            self.assertIn(private[viewer].ref,packet)
            for seat in 'ABCD':
                if seat!=viewer:self.assertNotIn(private[seat].ref,packet)
            self.assertNotIn('entry_copy_form',packet)
        self.assertIsNone(self.choose_current(s,target))
        self.assertEqual('Elvish Visionary',s.engine.display_name(source.object_id))
        self.assertEqual(before,len(s.state.players['A'].zones['hand']))
        self.replay(s,load=True)


    def test_declining_acquired_copy_occurrence_does_not_offer_another_alternative_again(self):
        s,source,copier,target=self.fixture(707273)
        self.cast(s,'A',source);self.assertIsNotNone(self.resolve(s))
        self.assertIsNotNone(self.choose_current(s,copier))
        options=s.packet('pilot:A',full=True)['decision']['ctx']['options']
        decline=next(row for row in options if row['id'].startswith('decline:'))
        result=s.act('pilot:A',{'action_id':'choose','replacement':decline['id']});self.assertTrue(result.ok,result.summary)
        self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        self.replay(s,load=True)

    def test_reacquired_same_copier_occurrence_terminates_without_repeating_forever(self):
        s,source,copier,target=self.fixture(707274)
        self.cast(s,'A',source);self.assertIsNotNone(self.resolve(s))
        self.assertIsNotNone(self.choose_current(s,copier))
        self.assertIsNone(self.choose_current(s,copier))
        self.assertEqual('graveyard',s.state.cards[source.object_id].zone)
        self.replay(s,load=True)

    def test_unchosen_counter_producer_does_not_leak_and_nested_final_counter_applies(self):
        s,source,copier,target=self.fixture(707275)
        counter=self.add(s.engine,'Generic Copied Counter Creature',seat='B',ref='nested-counter-source')
        counter.counters['+1/+1']=5;self.checkpoint(s)
        self.cast(s,'A',source);self.assertIsNotNone(self.resolve(s))
        self.assertIsNone(self.choose_current(s,target))
        self.assertFalse(s.state.cards[source.object_id].counters)
        self.replay(s,load=True)
        s,source,copier,target=self.fixture(707276)
        counter=self.add(s.engine,'Generic Copied Counter Creature',seat='B',ref='nested-final-counter-source')
        counter.counters['+1/+1']=5;self.checkpoint(s)
        self.cast(s,'A',source);self.assertIsNotNone(self.resolve(s))
        self.assertIsNotNone(self.choose_current(s,copier));self.assertIsNone(self.choose_current(s,counter))
        self.assertEqual(2,s.state.cards[source.object_id].counters.get('+1/+1',0))
        self.replay(s,load=True)

    def test_acquired_copy_and_final_counter_producer_omissions_fail_native_results(self):
        from unittest.mock import patch
        import quorune.semantic_runtime.entry_copy as owner
        original=owner._copy_programs
        def omit_acquired(host,source,*,controller):
            return () if source.annotations.get('copy_overrides') else original(host,source,controller=controller)
        method='test_chosen_vizier_copy_acquires_second_copy_before_only_final_entry_draw'
        with patch.object(owner,'_copy_programs',side_effect=omit_acquired),self.assertRaises(AssertionError):
            getattr(type(self)(method),method)()
        method='test_unchosen_counter_producer_does_not_leak_and_nested_final_counter_applies'
        with patch.object(owner,'_copied_entry_effects',return_value=()),self.assertRaises(AssertionError):
            getattr(type(self)(method),method)()
