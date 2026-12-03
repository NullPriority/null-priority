"""Native target-controller information for ordinary destruction and fixed tokens."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.controlled_artifact_token_result import (
    DESTROY_CONTROLLED_ARTIFACT_DRAW_CAPABILITY, DESTROY_CONTROLLED_ARTIFACT_TOKEN_CAPABILITY,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


PROFILE = "commander_review"
ARTIFACT_DRAW_ADVENTURE = "Kellan, Inquisitive Prodigy // Tail the Suspect"


class DestroyOriginalControllerTokenTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "destroy-original-controller-tokens.sqlite3"
        fixture = ROOT / "tests/fixtures/destroy-original-controller-tokens-cards.json"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Original artifact controller", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def ready(self, game, *cards, mana=None):
        game.state.config.semantic_policy = "trusted_only"
        for card in cards:
            self.assert_closed(game, card)
        game.state.players["B"].mana_pool["U"] = 2
        self.prepare(game, mana=mana or {"R": 1})
        self.checkpoint(game)

    def assert_tokens(self, game, count):
        tokens = [card for card in game.state.cards.values()
                  if card.zone == "battlefield" and card.is_token and card.printed_name == "Phyrexian Goblin Token"]
        self.assertEqual(count, len(tokens))
        for card in tokens:
            self.assertEqual(("A", "A"), (card.owner, card.controller))
            self.assertEqual((1, 1), tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness")))
        if tokens:
            self.assertEqual(1, len({card.zone_timestamp for card in tokens}))

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_actual_control_change_after_cast_gives_the_resolver_tokens_for_the_foreign_owned_target(self):
        game = self.session(76351001)
        spell = self.add(game.engine, "Gleeful Demolition", zone="hand")
        target = self.add(game.engine, "Leaden Myr", seat="B")
        flash = self.add(game.engine, "Vedalken Orrery")
        steal = self.add(game.engine, "Act of Treason", zone="hand")
        self.ready(game, spell, target, flash, steal, mana={"C": 2, "R": 2})
        self.cast(game, "A", spell, [target.ref])
        self.assertEqual("B", game.state.cards[target.object_id].controller)
        self.cast(game, "A", steal, [target.ref])
        self.resolve_top(game)
        self.assertEqual(("B", "A"), (game.state.cards[target.object_id].owner, game.state.cards[target.object_id].controller))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertIn(target.object_id, game.state.players["B"].zones["graveyard"])
        self.assert_tokens(game, 3)
        self.replay(game, load=True)

    def test_actual_surviving_owned_and_destroyed_opposing_targets_use_their_own_controller(self):
        cases = (("Darksteel Ingot", "A", "battlefield", 3), ("Sol Ring", "B", "graveyard", 0))
        for index, (name, seat, destination, tokens) in enumerate(cases):
            with self.subTest(target=name):
                game = self.session(76351010 + index)
                spell = self.add(game.engine, "Gleeful Demolition", zone="hand")
                target = self.add(game.engine, name, seat=seat)
                invalid = self.add(game.engine, "Grizzly Bears", seat="C")
                self.ready(game, spell, target)
                self.priority(game, "A")
                offer = self.action(game, "A", spell)
                self.assertIn(target.ref, offer["target_schema"]["groups"][0]["legal_refs"])
                self.assertNotIn(invalid.ref, offer["target_schema"]["groups"][0]["legal_refs"])
                self.reject(game, "A", {"action_id": offer["id"], "targets": [invalid.ref], "pay": "auto"})
                self.cast(game, "A", spell, [target.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(destination, game.state.cards[target.object_id].zone)
                self.assert_tokens(game, tokens)
                self.replay(game, load=True)

    def test_actual_destination_choice_keeps_last_known_control_and_does_not_retarget_after_departure(self):
        for displaced in (False, True):
            with self.subTest(displaced=displaced):
                game = self.session(76351020 + displaced)
                spell = self.add(game.engine, "Gleeful Demolition", zone="hand")
                target = self.add(game.engine, "Sol Ring", ref="demolition-original")
                other = self.add(game.engine, "Sol Ring", seat="C", ref="demolition-unrelated-artifact")
                private = self.add(game.engine, "Boomerang", seat="D", zone="hand", ref="demolition-unrelated-hand")
                support = (
                    (self.add(game.engine, "Boomerang", seat="B", zone="hand"),) if displaced
                    else (self.add(game.engine, "Rest in Peace", seat="C"),
                          self.add(game.engine, "Leyline of the Void", seat="B"))
                )
                self.ready(game, spell, *support)
                self.cast(game, "A", spell, [target.ref])
                if displaced:
                    self.cast(game, "B", support[0], [target.ref])
                    self.resolve_top(game)
                else:
                    pending = self.resolve(game)
                    self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
                    self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
                    self.assert_tokens(game, 0)
                    for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
                        self.assertNotIn(private.ref, json.dumps(game.packet(principal, full=True)))
                    game = self.replay(game, load=True)
                    options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                    self.assertEqual(2, len(options))
                    command = {"action_id": "choose", "replacement": options[0]["id"]}
                    self.reject(game, "B", command)
                    self.reject(game, "A", {**command, "replacement": "unoffered"})
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                pending = self.resolve(game)
                if pending is not None:
                    self.assertEqual("replacement.order", pending.kind)
                    principal = game.pending_principals()[0]
                    options = game.packet(principal, full=True)["decision"]["ctx"]["options"]
                    result = game.act(principal, {"action_id": "choose", "replacement": options[0]["id"]})
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if displaced else "exile", game.state.cards[target.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
                self.assert_tokens(game, 0 if displaced else 3)
                self.replay(game, load=True)

    def test_complete_original_binds_the_exact_controller_condition_and_rejects_wider_siblings(self):
        cap = DESTROY_CONTROLLED_ARTIFACT_TOKEN_CAPABILITY
        report, programs = register_card(self.db, self.registry, "Gleeful Demolition")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        program, = (row for row in programs.programs_for_oracle(report["oracle_id"])
                    if cap in row.capability_dependencies)
        first, branch = program.effects
        self.assertEqual({"op": "destroy", "card": "$target.0"}, dict(first))
        self.assertEqual("target_controller_information", branch["condition"]["reference"]["kind"])
        self.assertEqual(3, branch["effects"][0]["quantity"])
        deps = tuple(key for key in program.capability_dependencies if key != cap)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(bound["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{cap}", bound["blockers"])
        original = self.db.lookup("Gleeful Demolition", fuzzy=False)
        for before, after in (("If you controlled", "If an opponent controlled"), ("create three", "create two"),
                              ("Destroy target artifact.", "Destroy target creature."),
                              ("creature tokens.", "creature tokens. Rewrite history.")):
            with self.subTest(unsupported=after):
                candidate = replace(original, oracle_text=original.oracle_text.replace(before, after))
                lowered = compile_oracle_card(candidate, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", lowered.status)


    def test_optional_artifact_draw_uses_resolving_control_and_exact_targets(self):
        cases = (
            ("zero", "Sol Ring", "B", None, None, "battlefield", 0),
            ("indestructible", "Darksteel Ingot", "A", None, None, "battlefield", 1),
            ("foreign-controller", "Sol Ring", "B", None, None, "graveyard", 0),
            ("borrowed", "Leaden Myr", "B", "Act of Treason", "A", "graveyard", 1),
            ("given-away", "Leaden Myr", "A", "Act of Treason", "B", "graveyard", 0),
            ("illegal", "Sol Ring", "A", "Boomerang", "B", "hand", 0),
        )
        for index, (case, name, owner, reply, responder, destination, draws) in enumerate(cases):
            with self.subTest(case=case):
                game = self.session(76351080 + index)
                source = self.add(game.engine, ARTIFACT_DRAW_ADVENTURE)
                artifact = self.add(game.engine, name, seat=owner)
                invalid = self.add(game.engine, "Grizzly Bears", seat="C")
                response = self.add(game.engine, reply, seat=responder, zone="hand") if reply else None
                support = self.add(game.engine, "Vedalken Orrery", seat=responder) if reply == "Act of Treason" else None
                if reply == "Act of Treason":
                    self.add(game.engine, "Mountain", seat=responder, ref="attack-response-red")
                    self.add(game.engine, "Sol Ring", seat=responder, ref="attack-response-generic")
                if reply == "Boomerang":
                    for index in range(2):
                        self.add(game.engine, "Island", seat=responder, ref=f"attack-response-blue-{index}")
                self.ready(game, *(card for card in (source, artifact, response, support) if card is not None))

                self.attack(game, [(source, "B")])
                if case == "zero":
                    self.reject(game, "A", {"action_id": "choose", "targets": [invalid.ref]})
                self.target(game, "A", [] if case == "zero" else [artifact.ref])
                if response is not None:
                    self.cast(game, responder, response, [artifact.ref])
                    self.resolve_top(game)
                    if reply == "Act of Treason":
                        current = game.state.cards[artifact.object_id]
                        self.assertEqual((owner, responder), (current.owner, current.controller))
                before_hand = set(game.state.players["A"].zones["hand"])
                top_id = game.state.players["A"].zones["library"][-1]
                private_ref = game.state.cards[top_id].ref
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                new_hand = set(game.state.players["A"].zones["hand"]) - before_hand
                self.assertEqual({top_id} if draws else set(), new_hand)
                self.assertEqual(destination, game.state.cards[artifact.object_id].zone)
                if destination == "graveyard":
                    self.assertIn(artifact.object_id, game.state.players[owner].zones["graveyard"])
                for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(private_ref, json.dumps(game.packet(principal, full=True)))
                self.replay(game, load=True)

    def cast_adventure_face(self, game, card, face):
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in rows if row.get("card") == card.ref and row.get("face") == face)
        command = {"action_id": offer["id"], "face": face, "pay": "auto"}
        if offer.get("cost_options"):
            command["cost_option"] = offer["cost_options"][0]["id"]
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def test_retained_investigate_and_extra_land_adventure_uses_normal_exile_and_replay(self):
        game = self.session(76351090)
        source = self.add(game.engine, ARTIFACT_DRAW_ADVENTURE, zone="hand")
        lands = [self.add(game.engine, "Plains", zone="hand", ref=f"tail-suspect-land-{index}")
                 for index in range(3)]
        self.ready(game, source, mana={"C": 2, "G": 2, "U": 2})
        before = set(game.state.cards)
        self.cast_adventure_face(game, source, "Tail the Suspect")
        self.settle(game)
        clues = [card for oid, card in game.state.cards.items()
                 if oid not in before and card.zone == "battlefield" and card.is_token]
        clue, = clues
        self.assertEqual("A", clue.controller)
        self.assertIn("Clue", game.engine._effective_card_data(clue)["type_line"])
        current = game.state.cards[source.object_id]
        self.assertEqual("exile", current.zone)
        self.assertEqual("A", current.annotations["adventure_cast_permission"]["player"])
        game = self.replay(game, load=True)
        for land in lands[:2]:
            self.priority(game, "A")
            result = game.act("pilot:A", {"action_id": "play-land:" + land.ref})
            self.assertTrue(result.ok, result.summary)
        self.priority(game, "A")
        self.reject(game, "A", {"action_id": "play-land:" + lands[2].ref})
        self.cast_adventure_face(game, source, "Kellan, Inquisitive Prodigy")
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)

    def test_optional_artifact_draw_binds_only_the_closed_attack_and_current_target_controller(self):
        cap = DESTROY_CONTROLLED_ARTIFACT_DRAW_CAPABILITY
        report, semantics = register_card(self.db, self.registry, ARTIFACT_DRAW_ADVENTURE)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (row for row in semantics.programs_for_oracle(report["oracle_id"]) if cap in row.capability_dependencies)
        self.assertEqual(("creature.attacks", "battlefield", 1),
                         (program.event, program.active_zone, program.target_schema["up_to"]))
        before, branch = program.effects
        self.assertEqual({"op": "destroy_targets", "cards": "$targets", "maximum_targets": 1}, dict(before))
        self.assertEqual("target_controller_information", branch["condition"]["reference"]["kind"])
        self.assertEqual([{"op": "draw", "player": "$controller", "count": 1, "private": True}], list(branch["effects"]))
        dependencies = tuple(dep for dep in program.capability_dependencies if dep != cap)
        changed = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(bound["strict"])
        self.assertIn(f"capability:undeclared_runtime_dependency:{cap}", bound["blockers"])
        original = self.db.lookup(ARTIFACT_DRAW_ADVENTURE, fuzzy=False)
        for old, new in (("controlled that permanent", "owned that permanent"),
                         ("destroy up to one", "destroy up to two"),
                         ("draw a card", "draw two cards"), ("target artifact", "target creature")):
            faces = ({**original.faces[0], "oracle_text": original.faces[0]["oracle_text"].replace(old, new)},
                     original.faces[1])
            candidate = replace(original, faces=faces, oracle_text=original.oracle_text.replace(old, new))
            lowered = compile_oracle_card(candidate, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertNotEqual("exact", lowered.status)


class CommittedCreatureControllerLossTests(unittest.TestCase):
    def test_compiles_only_the_complete_ordinary_destruction(self):
        from dataclasses import replace

        from quorune.card_programs import bind_card_program_runtime, compile_card_program
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.rules.destruction_result_model import DestructionFollowup
        from test_fixed_query_keyword_grants import _NoRulingsDatabase
        from test_granted_skulk import record

        text = ('Destroy all creatures. Each player loses life equal to the number of creatures '
                'destroyed this way that they controlled.')
        card = replace(record(text, 'Sorcery'), name='Ashen Reckoning')
        registry = load_default_capability_registry()
        options = {'capability_registry': registry, 'capability_profile': 'commander_review'}
        ir = compile_oracle_card(card, **options)
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIsNone(node.target_schema)
        effect, = node.effects
        followup = DestructionFollowup.from_destruction_effect(effect)
        self.assertEqual(8, followup.schema_version)
        self.assertEqual(('creature',), followup.scope.query.types_all)
        binding = bind_card_program_runtime(compile_card_program(_NoRulingsDatabase(), card, trust_level='trusted', **options),
                                            capability_registry=registry, profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'], binding['blockers'])
        with self.assertRaises(ValueError):
            DestructionFollowup.from_destruction_effect({**effect, 'regeneration_prohibited': True})

    def test_committed_controller_counts_form_one_batch_and_old_versions_roundtrip(self):
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.destruction_result_model import DESTROYED_CREATURE_CONTROLLER_LOSS_FIELD, DestructionFollowup

        followup = DestructionFollowup.destroyed_creature_controller_loss()
        effect, = followup.from_committed_controllers(iter(('A', 'C', 'A')), actor='A', source_ref='source').effects
        self.assertEqual(1, effect[DESTROYED_CREATURE_CONTROLLER_LOSS_FIELD])
        self.assertEqual([{'player': 'A', 'amount': 2}, {'player': 'C', 'amount': 1}], thaw_value(effect['shares']))
        self.assertEqual((), followup.from_committed_controllers((), actor='A').effects)
        for prior in (DestructionFollowup.affected_artifact_life(), DestructionFollowup.owned_creature_return()):
            with self.subTest(version=prior.schema_version):
                self.assertEqual(prior.to_dict(), DestructionFollowup.from_dict(prior.to_dict()).to_dict())

    def test_native_exile_counts_prior_controllers_in_one_replayed_batch(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from quorune.carddb import CardDatabase
        from quorune.engine import CommanderEngine, TURN_STEPS
        from quorune.model import CardInstance, GameConfig, GameState, PlayerState, TurnEntry
        from quorune.oracle_ir import register_generated_programs
        from quorune.projection import StateProjector
        from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.semantics import SemanticRegistry
        from quorune.session import CommanderSession
        from quorune.turn_history_model import TurnHistory
        from scripts.build_test_database import build_fixture_database

        seats = ['A', 'B', 'C']
        definitions = (
            ('Ashen Reckoning', 'Sorcery', 'Destroy all creatures. Each player loses life equal to the number of '
             'creatures destroyed this way that they controlled.', {}),
            ('Grove Traveler', 'Creature — Scout', '', {'power': '1', 'toughness': '2'}),
            ('Stone Courier', 'Creature — Soldier', 'Indestructible',
             {'power': '1', 'toughness': '3', 'keywords': ['Indestructible']}),
            ('Stillness Vault', 'Enchantment',
             'If a card or token would be put into a graveyard from anywhere, exile it instead.', {}),
        )
        cards = [dict(oracle_id=f'00000000-aaaa-4000-8000-{10000 + index:012d}', name=name,
                      type_line=kind, oracle_text=body, mana_cost='{0}', cmc=0, layout='normal',
                      released_at='2026-01-01', legalities={'commander': 'legal'}, **extra)
                 for index, (name, kind, body, extra) in enumerate(definitions)]
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            fixture = root / 'controller-loss.json'
            fixture.write_text(json.dumps({'schema_version': 1, 'fixture_kind': 'public_exact-list_card_data',
                                           'source': 'Original prior-controller destruction witness',
                                           'cards': cards, 'rulings': []}), encoding='utf-8')
            database = root / 'controller-loss.sqlite3'
            build_fixture_database(fixture, database)
            with CardDatabase(database) as db:
                semantics = SemanticRegistry(include_builtin_packs=False)
                registry = load_default_capability_registry()
                register_generated_programs(db, semantics, tuple(db.iter_cards()), trust_level='provisional',
                    promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                    promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
                    capability_registry=registry, capability_profile='commander_review')
                state = GameState(game_id='synthetic-destruction-loss-exile',
                    config=GameConfig(auto_draw=False, auto_pass_empty_priority=False),
                    players={seat: PlayerState(seat, seat) for seat in seats}, cards={}, deck_names={},
                    commander_oracle_ids={}, turn_order=seats, current_turn=TurnEntry('sweep-turn', 'A', False),
                    last_normal_turn_player='A', turn_sequence=1, turn_history=TurnHistory(turn_sequence=1),
                    started=True, active_player='A', phase='precombat_main', step='main',
                    phase_index=TURN_STEPS.index(('precombat_main', 'main')))
                host = CommanderEngine(db, state, semantics)

                fixture_cards = {record.name: record for record in db.iter_cards()}

                def add(name, ref, seat, zone='battlefield'):
                    row = fixture_cards[name]
                    card = CardInstance(object_id=ref + '-physical', ref=ref, oracle_id=row.oracle_id,
                        printed_name=row.name, owner=seat, controller=seat, zone=zone,
                        zone_timestamp=host._next_zone_timestamp(),
                        known_to=seats[:] if zone == 'battlefield' else [seat])
                    state.cards[card.object_id] = card
                    state.players[seat].zones[zone].append(card.object_id)
                    return card

                source = add('Ashen Reckoning', 'sweep', 'A', 'hand')
                shield = add('Grove Traveler', 'shield', 'B')
                shield.counters['shield'] = 1
                survivor = add('Stone Courier', 'unbreakable', 'B')
                doomed = [add('Grove Traveler', f'doomed-{seat}', seat) for seat in seats]
                host.change_control(doomed[1].object_id, 'A', reason='Original earlier change of controller')
                self.assertEqual(('B', 'A'), (doomed[1].owner, doomed[1].controller))
                add('Stillness Vault', 'vault', 'C')
                host._grant_priority('A')
                host.pump()
                game = CommanderSession(db, host, StateProjector(db, state), initial_checkpoint=checkpoint_envelope(state))
                life = {seat: game.state.players[seat].life for seat in seats}
                cast = game.act('pilot:A', {'action_id': 'cast:' + source.ref, 'pay': 'auto'})
                self.assertTrue(cast.ok, cast.summary)
                for _ in range(3):
                    pending = game.state.pending_decision
                    self.assertEqual('priority', pending.kind)
                    passed = game.act('pilot:' + pending.actors[0], {'action_id': 'pass'})
                    self.assertTrue(passed.ok, passed.summary)
                self.assertFalse(game.state.stack)
                self.assertEqual({'A': -2, 'B': 0, 'C': -1},
                                 {seat: game.state.players[seat].life - life[seat] for seat in seats})
                self.assertEqual(['exile'] * 3, [game.state.cards[card.object_id].zone for card in doomed])
                self.assertEqual(['battlefield'] * 2, [game.state.cards[card.object_id].zone for card in (shield, survivor)])
                self.assertFalse(game.state.cards[shield.object_id].counters.get('shield'))
                batch, = (entry.details['requested_deltas'] for entry in game.state.events
                          if entry.code == 'effect.life' and 'requested_deltas' in entry.details)
                self.assertEqual({'A': -2, 'C': -1}, batch)
                result_path = root / 'exile-replay'
                game.save(result_path)
                replay = replay_record(result_path, db, verify=True)
                self.assertTrue(replay['ok'], replay)
                self.assertEqual(authoritative_state_hash(game.state), replay['final_state_hash'])
