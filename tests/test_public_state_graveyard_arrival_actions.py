from __future__ import annotations

import unittest


from public_state_action_support import PublicStateActionFixture
from inherited_composition_fixture import InheritedNativeFixture


class AdditionalConditionalModifierRuntimeTests(PublicStateActionFixture, unittest.TestCase):
    def test_colossal_grave_reaver_chooses_one_creature_from_the_real_mill_group(self):
        from quorune.record import authoritative_state_hash

        for has_choice in (False, True):
            with self.subTest(has_choice=has_choice):
                s = self.session(3640307 + int(has_choice))
                e = s.engine
                source = self.add(e,"Colossal Grave-Reaver",zone="hand")
                first = self.add(e,"Generic Bound Body",zone="library",ref="mill-creature-first")
                second = self.add(e,"Generic Bound Body" if has_choice else "Generic Bound Plains",
                                  zone="library",ref="mill-second-card")
                land = self.add(e,"Generic Bound Plains",zone="library",ref="mill-third-land")
                self.assert_whole_admission(source.printed_name)
                action = self.ready(s,source,{"C":6,"B":1,"G":1})
                self.checkpoint(s)
                cast = s.act("pilot:A", {"action_id":action["id"],"pay":"auto"})
                self.assertTrue(cast.ok, cast.summary)
                pending = self.resolve(s)
                if has_choice:
                    self.assertEqual(("semantic.choice",["A"]), (pending.kind,pending.actors))
                    options = s.packet("pilot:A",full=True)["decision"]["ctx"]["objects"]
                    self.assertEqual([first.ref,second.ref],sorted(row["id"] for row in options))
                    before = authoritative_state_hash(s.state)
                    self.assertFalse(s.act("pilot:B",{"action_id":"choose","card":first.ref}).ok)
                    self.assertFalse(s.act("pilot:A",{"action_id":"choose","card":land.ref}).ok)
                    self.assertEqual(before, authoritative_state_hash(s.state))
                    s = self.replay(s,load=True)
                    chosen = s.act("pilot:A",{"action_id":"choose","card":first.ref})
                    self.assertTrue(chosen.ok,chosen.summary)
                    self.assertIsNone(self.resolve(s))
                else:
                    self.assertIsNone(pending)
                self.assertEqual(["battlefield","graveyard","graveyard"],[
                    s.state.cards[card.object_id].zone for card in (first,second,land)
                ])
                self.replay(s,load=True)

    def test_colossal_grave_reaver_requires_the_complete_original_group_and_result(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.library_creature_arrival import CAPABILITY

        card = self.db.lookup("Colossal Grave-Reaver",fuzzy=False)
        arguments={"capability_registry":self.registry,"capability_profile":"commander_review"}
        ir=compile_oracle_card(card,**arguments)
        self.assertEqual("exact",ir.status,ir.material_residuals)
        self.assertTrue(any(CAPABILITY in node.capability_dependencies for face in ir.faces for node in face.nodes))
        for oracle in (card.oracle_text.replace("creature cards","cards"),
                       card.oracle_text.replace("put one of them","put them")):
            self.assertTrue(compile_oracle_card(replace(card,oracle_text=oracle),**arguments).material_residuals)
        with patch("quorune.rules.library_creature_arrival.arrival_node_capabilities",return_value=()):
            self.assertTrue(compile_oracle_card(card,**arguments).material_residuals)

    def test_original_anywhere_graveyard_land_mill_uses_destination_owner_and_replays(self):
        session = self.session(3640301)
        engine = session.engine
        observer = self.add(engine, 'Skola Grovedancer', zone='hand', ref='anywhere-graveyard-observer')
        foreign = self.add(engine, 'Skola Grovedancer', seat='B', ref='anywhere-graveyard-foreign-observer')
        self.assert_whole_admission(observer.printed_name)
        action = self.ready(session, observer, {'G': 4, 'C': 6})
        session.state.players['B'].mana_pool.update({'G': 1, 'C': 2})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'}).ok)
        self.resolve(session)
        while session.state.priority_player != 'A':
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        action = next(a for a in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                      if a['id'].startswith('activate:'+observer.ref+':'))
        before = session.state.to_dict()
        self.assertFalse(session.act('pilot:B', {'action_id': action['id'], 'pay': 'auto'}).ok)
        self.assertEqual(before, session.state.to_dict())
        life = {seat: session.state.players[seat].life for seat in 'AB'}
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'}).ok)
        for _ in range(16):
            if session.state.players['A'].zones['graveyard']: break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        self.assertTrue(session.state.stack)
        self.assertEqual(life['A'], session.state.players['A'].life)
        self.replay(session, load=True)
        self.resolve(session)
        self.assertEqual(life['A']+1, session.state.players['A'].life)
        self.assertEqual(life['B'], session.state.players['B'].life)
        while session.state.priority_player != 'B':
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        action = next(a for a in session.packet('pilot:B', full=True)['decision']['ctx']['legal']['actions']
                      if a['id'].startswith('activate:'+foreign.ref+':'))
        self.assertTrue(session.act('pilot:B', {'action_id': action['id'], 'pay': 'auto'}).ok)
        self.resolve(session)
        self.assertEqual(life['A']+1, session.state.players['A'].life)
        self.assertEqual(life['B']+1, session.state.players['B'].life)
        for seat in 'BCD':
            self.assertNotIn('hand', session.packet('pilot:'+seat, full=True)['state']['players']['A'])
        self.replay(session, load=True)

    def test_original_anywhere_graveyard_land_discard_and_battlefield_origins_replay(self):
        session = self.session(3640302)
        engine = session.engine
        observer = self.add(engine, 'Skola Grovedancer', ref='anywhere-graveyard-hand-observer')
        spell = self.add(engine, 'Mind Rot', zone='hand', ref='anywhere-graveyard-discard-spell')
        destruction = self.add(engine, 'Stone Rain', zone='hand', ref='anywhere-graveyard-land-destruction')
        land = self.add(engine, 'Generic Bound Plains', ref='anywhere-graveyard-battlefield-land')
        discard_cards = [self.add(engine, 'Generic Bound Plains', zone='hand', ref=f'anywhere-graveyard-discard-{index}')
                         for index in range(2)]
        self.assert_whole_admission(observer.printed_name)
        action = self.ready(session, spell, {'B': 3, 'C': 6, 'R': 3})
        self.checkpoint(session)
        life = session.state.players['A'].life
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'targets': ['A'], 'pay': 'auto'}).ok)
        decision = self.resolve(session)
        self.assertIsNotNone(decision)
        self.assertTrue(session.act('pilot:A', {'action_id': 'choose', 'cards': [c.ref for c in discard_cards]}).ok)
        for _ in range(12):
            if session.state.pending_decision and session.state.pending_decision.kind == 'trigger.order':
                pending = [item for batch in session.state.pending_trigger_batches for item in batch.items]
                self.assertEqual(2, len(pending))
                self.replay(session, load=True)
                self.assertTrue(session.act('pilot:A', {'action_id': 'order', 'triggers': [item.ref for item in pending]}).ok)
            self.resolve(session)
            if not session.state.stack and not session.state.pending_trigger_batches:break
        self.assertEqual(life+2, session.state.players['A'].life)
        for card in discard_cards:self.assertEqual('graveyard', session.state.cards[card.object_id].zone)
        while session.state.priority_player != 'A':
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        action = next(a for a in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                      if a.get('card') == destruction.ref)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'targets': [land.ref], 'pay': 'auto'}).ok)
        self.resolve(session)
        self.assertEqual('graveyard', session.state.cards[land.object_id].zone)
        self.assertEqual(life+3, session.state.players['A'].life)
        for seat in 'BCD':
            self.assertNotIn('hand', session.packet('pilot:'+seat, full=True)['state']['players']['A'])
        self.replay(session, load=True)

    def test_original_anywhere_graveyard_simultaneous_death_checks_surviving_observers(self):
        session = self.session(3640303)
        engine = session.engine
        leaving = self.add(engine, 'Skola Grovedancer', ref='anywhere-graveyard-departing-observer')
        land_creature = self.add(engine, 'Dryad Arbor', ref='anywhere-graveyard-land-creature')
        surviving = self.add(engine, 'Profane Memento', seat='B', ref='anywhere-graveyard-surviving-observer')
        spell = self.add(engine, 'Wrath of God', zone='hand', ref='anywhere-graveyard-simultaneous-destruction')
        self.assert_whole_admission(leaving.printed_name)
        self.assert_whole_admission(surviving.printed_name)
        life = {seat: session.state.players[seat].life for seat in 'AB'}
        action = self.ready(session, spell, {'W': 4, 'C': 2})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'}).ok)
        for _ in range(16):
            if session.state.pending_decision and session.state.pending_decision.kind == 'trigger.order':break
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        self.assertEqual('graveyard', session.state.cards[leaving.object_id].zone)
        self.assertEqual('graveyard', session.state.cards[land_creature.object_id].zone)
        self.assertEqual('trigger.order', session.state.pending_decision.kind)
        pending = [item for batch in session.state.pending_trigger_batches for item in batch.items]
        self.assertEqual(2, len(pending))
        self.assertEqual({surviving.object_id}, {item.source_object_id for item in pending})
        self.assertEqual({'B'}, {item.controller for item in pending})
        self.replay(session, load=True)
        self.assertTrue(session.act('pilot:B', {'action_id': 'order', 'triggers': [item.ref for item in pending]}).ok)
        self.resolve(session)
        self.assertEqual(life['A'], session.state.players['A'].life)
        self.assertEqual(life['B']+2, session.state.players['B'].life)
        self.replay(session, load=True)

    def test_original_anywhere_graveyard_color_optional_draw_discard_consequence_replays(self):
        session = self.session(3640304)
        engine = session.engine
        observer = self.add(engine, 'Compost', zone='hand', ref='anywhere-graveyard-color-observer')
        discard = self.add(engine, 'Mind Rot', zone='hand', ref='anywhere-graveyard-opponent-discard')
        black = self.add(engine, 'Murder', seat='B', zone='hand', ref='anywhere-graveyard-black-card')
        land = self.add(engine, 'Generic Bound Plains', seat='B', zone='hand', ref='anywhere-graveyard-colorless-card')
        self.assert_whole_admission(observer.printed_name)
        action = self.ready(session, observer, {'G': 3, 'B': 3, 'C': 5})
        self.checkpoint(session)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'pay': 'auto'}).ok)
        self.resolve(session)
        while session.state.priority_player != 'A':
            self.assertTrue(session.act(session.pending_principals()[0], {'action_id': 'pass'}).ok)
        action = next(a for a in session.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
                      if a.get('card') == discard.ref)
        self.assertTrue(session.act('pilot:A', {'action_id': action['id'], 'targets': ['B'], 'pay': 'auto'}).ok)
        self.assertIsNotNone(self.resolve(session))
        self.assertTrue(session.act('pilot:B', {'action_id': 'choose', 'cards': [black.ref, land.ref]}).ok)
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        hand = len(session.state.players['A'].zones['hand'])
        before = session.state.to_dict()
        self.assertFalse(session.act('pilot:B', {'action_id': 'choose', 'choice': 'apply'}).ok)
        self.assertEqual(before, session.state.to_dict())
        self.replay(session, load=True)
        accepted = session.act('pilot:A', {'action_id': 'choose', 'choice': 'apply'})
        self.assertTrue(accepted.ok, accepted.summary)
        self.resolve(session)
        self.assertEqual(hand+1, len(session.state.players['A'].zones['hand']))
        self.assertEqual('graveyard', session.state.cards[black.object_id].zone)
        self.assertEqual('graveyard', session.state.cards[land.object_id].zone)
        for seat in 'BCD':
            self.assertNotIn('hand', session.packet('pilot:'+seat, full=True)['state']['players']['A'])
        self.replay(session, load=True)


class GroupedOwnedGraveyardArrivalTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "grouped-graveyard.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/additional-conditional-modifier-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Grouped graveyard arrivals", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def discard_pair(self, game, actor, spell, cards):
        from quorune.record import authoritative_state_hash

        self.cast_for(game, actor, spell, ("A",))
        decision = self.resolve(game)
        self.assertEqual(("choice.apnap", ["A"]), (decision.kind, decision.actors))
        choice = {"action_id": "choose", "cards": [card.ref for card in cards]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", choice).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = game.act("pilot:A", choice)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in cards))

    def test_gitrog_groups_same_event_and_draws_for_separate_owner_arrivals(self):
        game = self.session(603_020_301)
        source = self.add(game.engine, "The Gitrog Monster", ref="grouped-gitrog")
        foreign = self.add(game.engine, "The Gitrog Monster", seat="B", ref="foreign-gitrog")
        spell = self.add(game.engine, "Mind Rot", zone="hand")
        destroy = self.add(game.engine, "Stone Rain", zone="hand")
        land = self.add(game.engine, "Generic Bound Plains", ref="grouped-field-land")
        discarded = [self.add(game.engine, "Generic Bound Plains", zone="hand", ref=f"grouped-land-{index}")
                     for index in range(2)]
        private = self.add(game.engine, "Generic Bound Body", zone="library", ref="private-graveyard-draw")
        for card in (source, foreign, spell, destroy):
            self.assert_closed(game, card)
        self.prepare(game, mana={"B": 1, "C": 4, "R": 1})
        self.checkpoint(game)
        self.discard_pair(game, "A", spell, discarded)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(0, self.trigger_count(game, foreign))
        before = len(game.state.players["A"].zones["hand"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        self.assertIn(private.object_id, game.state.players["A"].zones["hand"])

        self.cast_for(game, "A", destroy, (land.ref,))
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(0, self.trigger_count(game, foreign))
        before = len(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        for seat in "BCD":
            self.assertNotIn("hand", game.packet(f"pilot:{seat}", full=True)["state"]["players"]["A"])
        self.replay(game, load=True)

    def test_infestation_counts_one_qualifying_group_only_on_its_controllers_turn(self):
        for active, expected in (("A", 1), ("B", 0)):
            with self.subTest(active=active):
                game = self.session(603_020_312 + expected)
                source = self.add(game.engine, "Crawling Infestation")
                spells = [self.add(game.engine, "Mind Rot", seat=active, zone="hand",
                                   ref=f"grouped-infestation-spell-{index}") for index in range(2)]
                creatures = [self.add(game.engine, "Generic Bound Body", zone="hand",
                                      ref=f"grouped-infestation-creature-{index}") for index in range(4)]
                self.assert_closed(game, source)
                self.prepare(game, actor=active, active=active, mana={"B": 2, "C": 4})
                self.checkpoint(game)
                for index, spell in enumerate(spells):
                    self.discard_pair(game, active, spell, creatures[2 * index:2 * index + 2])
                    self.assertEqual(expected if index == 0 else 0, self.trigger_count(game, source))
                    self.assertIsNone(self.resolve(game))
                tokens = [card for card in game.state.cards.values() if card.is_token
                          and card.controller == "A" and card.zone == "battlefield"]
                self.assertEqual(expected, len(tokens))
                for token in tokens:
                    self.assertIn("Insect", game.engine._effective_card_data(token)["type_line"])
                self.replay(game, load=True)

    def test_grouped_arrival_parser_and_reconstructed_dependency_fail_closed(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.grouped_graveyard_arrivals import GROUPED_ARRIVAL_CAPABILITY, GROUPED_ARRIVAL_EVENT

        game = self.session(603_020_322)
        source = self.add(game.engine, "The Gitrog Monster")
        record = self.db.by_oracle_id(source.oracle_id)
        program, = [p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == GROUPED_ARRIVAL_EVENT]
        self.assertIn(GROUPED_ARRIVAL_CAPABILITY, program.capability_dependencies)
        self.assertIn("one_or_more_event_batch", program.coverage)
        deps = tuple(dep for dep in program.capability_dependencies if dep != GROUPED_ARRIVAL_CAPABILITY)
        stripped = replace(program, capability_dependencies=deps,
                           capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        for modified in (stripped, replace(program, event_condition={"all": []}),
                         replace(program, coverage=tuple(tag for tag in program.coverage
                                                         if tag != "one_or_more_event_batch"))):
            bound = bind_semantic_program_runtime(modified, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(bound["strict"], bound)

        def status(card):
            return compile_oracle_card(card, capability_registry=self.registry,
                                      capability_profile="commander_review").status

        self.assertEqual("exact", status(record))
        with patch("quorune.compiler.aggregated_zone_event_bindings.grouped_owned_graveyard_arrival_binding_spec",
                   return_value=None):
            self.assertNotEqual("exact", status(record))
        for wording in (record.oracle_text.replace("land cards", "permanent cards"),
                        record.oracle_text.replace("draw a card.", "draw that many cards.")):
            self.assertNotEqual("exact", status(replace(record, oracle_text=wording)))



class LibraryOriginGroupedTokenTests(InheritedNativeFixture, unittest.TestCase):
    library_head = "Whenever one or more creature cards are put into your graveyard from "
    maker = "Parchment Ferry"
    investigator = "Notebook Diver"
    body = "Saltmarsh Courier"
    mill = "Archive Sifting"
    commander = "Chartroom Captain"

    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        rows = []
        for i, (name, type_line, text) in enumerate((
            (cls.commander, "Legendary Creature — Scout", ""),
            (cls.maker, "Creature — Scout", cls.library_head + "your library, "
             "create a 3/4 blue Otter creature token."),
            (cls.investigator, "Creature — Scout", cls.library_head + "your library, Investigate."),
            (cls.body, "Creature — Scout", ""),
            (cls.mill, "Sorcery", "Mill two cards."),
            ("Pebble Yard", "Basic Land", ""),
        ), 1):
            creature = "Creature" in type_line
            land = type_line == "Basic Land"
            rows.append({
                "oracle_id": f"00000000-0000-4000-8000-04000000031{i}",
                "name": name, "type_line": type_line, "oracle_text": text,
                "mana_cost": "" if land else "{0}", "cmc": 0,
                "power": "1" if creature else None, "toughness": "4" if creature else None,
                "layout": "normal", "legalities": {"commander": "legal"},
            })
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "fixture.json"
        fixture.write_text(json.dumps({
            "schema_version": 1, "fixture_kind": "public_exact-list_card_data", "cards": rows, "rulings": [],
        }), encoding="utf-8")
        database = folder / "fixture.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Library origin witness", [
            DeckEntry(cls.commander, 1, "commander"), DeckEntry("Pebble Yard", 30),
        ], [cls.commander])

    def test_library_token_subscriber_requires_trigger_identity_origin_and_independent_result(self):
        from dataclasses import replace
        from quorune.card_programs.adapters import compile_card_program
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.grouped_graveyard_arrivals import GROUPED_ARRIVAL_EVENT, grouped_graveyard_arrival_dependencies
        from quorune.rules.library_creature_arrival import RETURNS, arrival_program_dependencies

        profile = "commander_review"
        base = self.db.lookup(self.maker, fuzzy=False)

        def compile_record(record):
            return compile_card_program(self.db, record, capability_registry=self.registry,
                                        capability_profile=profile, trust_level="trusted")

        def bind(program):
            return bind_semantic_program_runtime(program, capability_registry=self.registry, profile=profile)

        for card_name, leaf in (
            (self.maker, "token.creation.fixed_definition"),
            (self.investigator, "keyword_action.investigate.fixed"),
        ):
            with self.subTest(card=card_name):
                compiled = compile_record(self.db.lookup(card_name, fuzzy=False))
                self.assertTrue(compiled.trust_closure["strict_capability_ready"], compiled.trust_closure)
                program, = compiled.abilities
                self.assertEqual(GROUPED_ARRIVAL_EVENT, program.event)
                self.assertTrue(bind(program)["strict"])
                self.assertIn(leaf, grouped_graveyard_arrival_dependencies(program))
                self.assertIn({"field": "from", "op": "eq", "value": "library"}, program.event_condition["all"])
                remaining = tuple(dep for dep in program.capability_dependencies if dep != leaf)
                stripped = replace(program, capability_dependencies=remaining,
                                   capability_closure=self.registry.closure(remaining, profile=profile).to_dict())
                self.assertFalse(bind(stripped)["strict"])
                wrong_origin = {"all": [*program.event_condition["all"][:-1],
                                        {"field": "from", "op": "eq", "value": "hand"}]}
                for invalid in (
                    replace(program, ability_id="ability:foreign"),
                    replace(program, event_condition=wrong_origin),
                    replace(program, effects=[program.effects[0] | {"quantity": True}]),
                ):
                    self.assertFalse(bind(invalid)["strict"])

        anywhere = replace(base, oracle_text=self.library_head + "anywhere, draw two cards.")
        ordinary, = compile_record(anywhere).abilities
        self.assertTrue(bind(ordinary)["strict"])
        self.assertNotIn("from", {predicate["field"] for predicate in ordinary.event_condition["all"]})
        for family in RETURNS:
            clause = self.library_head.replace("creature", family.card_type).upper()
            compatible = replace(base, oracle_text=clause + "YOUR LIBRARY, " + family.printed_result.upper())
            returned, = compile_record(compatible).abilities
            self.assertEqual(family.event, returned.event)
            self.assertEqual(family.dependencies, arrival_program_dependencies(returned))
            self.assertTrue(bind(returned)["strict"])
        for body in ("draw two cards.", "you gain 4 life.", "create that many Otter tokens."):
            unsupported = replace(base, oracle_text=self.library_head + "your library, " + body)
            program = compile_card_program(self.db, unsupported, capability_registry=self.registry,
                                           capability_profile=profile)
            self.assertFalse(program.trust_closure["strict_capability_ready"], program.trust_closure)

    def test_library_token_subscriber_filters_committed_members_before_coalescing(self):
        from quorune.zone_transitions import ZoneTransitionOwner

        for own_library_count in (0, 2):
            with self.subTest(own_library_count=own_library_count):
                game = self.session(71329 + own_library_count)
                source = self.add(game.engine, self.maker, ref="origin-observer")
                excluded = [
                    self.add(game.engine, self.body, zone="hand", ref="own-hand"),
                    self.add(game.engine, self.body, seat="B", zone="library", ref="foreign-library"),
                ]
                accepted = [self.add(game.engine, self.body, zone="library", ref=f"own-library-{i}")
                            for i in range(own_library_count)]
                self.assert_closed(game, source)
                self.prepare(game)
                with game.engine.transaction():
                    ZoneTransitionOwner(game.engine).move_cards_simultaneously(
                        [(card.object_id, "graveyard") for card in (*excluded, *accepted)],
                        reason="Synthetic mixed-origin arrival",
                    )
                    items = [item for batch in game.state.pending_trigger_batches for item in batch.items
                             if item.source_object_id == source.object_id]
                    self.assertEqual(int(bool(accepted)), len(items))
                    if accepted:
                        item, = items
                        context = item.to_dict()["context"]
                        self.assertEqual(("A", "library", accepted[0].ref), (
                            context["owner"], context["from"], context["card"],
                        ))

    def test_library_token_subscriber_and_investigate_resolve_through_native_mill_and_replay(self):
        for source_name, token_type in ((self.maker, "Otter"), (self.investigator, "Clue")):
            with self.subTest(source=source_name):
                game = self.session(71335)
                source = self.add(game.engine, source_name, ref="result-observer")
                spell = self.add(game.engine, self.mill, zone="hand", ref="library-source")
                cards = [self.add(game.engine, self.body, zone="library", ref=f"milled-{i}") for i in range(2)]
                self.assertEqual([card.object_id for card in cards], game.state.players["A"].zones["library"][-2:])
                for card in (source, spell):
                    self.assert_closed(game, card)
                self.prepare(game)
                self.checkpoint(game)
                self.cast_for(game, "A", spell)
                self.resolve_top(game)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in cards))
                self.assertIsNone(self.resolve(game))
                token, = [card for card in game.state.cards.values() if card.is_token]
                self.assertEqual(("A", "battlefield"), (token.controller, token.zone))
                self.assertIn(token_type, game.engine._effective_card_data(token)["type_line"])
                result_events = [event.code for event in game.state.events
                                 if event.code in {"card.mill", "token.create"}]
                self.assertEqual(["card.mill", "token.create"], result_events)
                self.replay(game)


class GroupedLibraryLandReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains"},
            "vehicle-self-attack-cards.json": {"Hedge Shredder", "Fervor", "Grizzly Bears"},
            "additional-conditional-modifier-cards.json": {"Disenchant", "Dryad Arbor"},
            "controller-graveyard-arrival-optional-quest-counter-cards.json": {"Rest in Peace"},
            "recorded-history-condition-cards.json": {"Mind Sculpt"},
            "each-player-mill-cards.json": {"Ghoulcaller's Bell"},
            "spree-mode-cost-cards.json": {"Return the Favor"},
            "emry-graveyard-cast-cards.json": {"Noxious Revival", "Thought Scour", "Forest"},
        }
        for filename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / filename).read_bytes())
            cards = [card for card in data["cards"] if card["name"] in names]
            assert {card["name"] for card in cards} == names, filename
            identities = {card["oracle_id"] for card in cards}
            selected = {**data, "cards": cards, "rulings": [ruling for ruling in data.get("rulings", ())
                                                           if ruling["oracle_id"] in identities]}
            (folder / filename).write_text(json.dumps(selected), encoding="utf-8")
        db = folder / "grouped-library-land-return.sqlite3"
        build_fixture_database([folder / name for name in support], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Grouped library land returns", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def land_groups(self, game):
        from quorune.rules.library_creature_arrival import LAND_EVENT

        return [item for item in game.state.stack if item.context.get("event") == LAND_EVENT]

    def current_group_refs(self, item):
        from quorune.rules.library_creature_arrival import LAND_RETURN

        return [row["ref"] for row in item.context[LAND_RETURN.event_field]]

    def returned_tapped(self, game, card, player):
        live = game.state.cards[card.object_id]
        self.assertEqual(("battlefield", player, True), (live.zone, live.controller, live.tapped))

    def test_grouped_land_return_shape_rejects_swapped_results_and_missing_authority(self):
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.library_creature_arrival import LAND_CAPABILITY, LAND_RETURN, arrival_condition

        card = self.db.lookup("Hedge Shredder", fuzzy=False)
        rules = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **rules)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        attack, group, crew = ir.faces[0].nodes
        self.assertEqual((1, 2, 3), tuple(node.span.line for node in (attack, group, crew)))
        self.assertEqual("creature.attacks", attack.event)
        self.assertEqual(LAND_RETURN.event, group.event)
        self.assertEqual(arrival_condition(), group.event_condition)
        self.assertEqual((LAND_RETURN.effect(),), group.effects)
        self.assertIsNone(group.target_schema)
        self.assertIn(LAND_CAPABILITY, group.capability_dependencies)
        self.assertIn("Crew 1", crew.text)
        for original, unsupported in (("land cards", "creature cards"), ("your library", "an opponent's library"),
                                      ("put them", "put one of them"), ("battlefield tapped", "battlefield")):
            with self.subTest(unsupported=unsupported):
                changed = replace(card, oracle_text=card.oracle_text.replace(original, unsupported))
                self.assertTrue(compile_oracle_card(changed, **rules).material_residuals)
        with patch("quorune.rules.library_creature_arrival.arrival_node_capabilities", return_value=()):
            self.assertTrue(compile_oracle_card(card, **rules).material_residuals)

    def test_actual_mixed_mill_group_recovers_only_live_original_lands_after_departure_and_replay(self):
        import json

        game = self.session(5411)
        source = self.add(game.engine, "Hedge Shredder", seat="B", ref="mixed-shredder")
        old = self.add(game.engine, "Forest", seat="B", zone="graveyard", ref="preexisting-land")
        stale = self.add(game.engine, "Forest", seat="B", zone="library", ref="stale-land")
        land = self.add(game.engine, "Dryad Arbor", seat="B", zone="library", ref="same-batch-land")
        nonlands = [self.add(game.engine, "Grizzly Bears", seat="B", zone="library", ref=f"nonland-{index}")
                    for index in range(5)]
        mill = self.add(game.engine, "Mind Sculpt", zone="hand", ref="mixed-mill")
        removal = self.add(game.engine, "Disenchant", zone="hand", ref="shredder-removal")
        revival = self.add(game.engine, "Noxious Revival", zone="hand", ref="land-revival")
        second = self.add(game.engine, "Thought Scour", zone="hand", ref="second-mill")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 3, "U": 2, "W": 1, "G": 1})
        self.checkpoint(game)
        self.assertNotIn(stale.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.cast_for(game, "A", mill, ["B"])
        self.resolve_top(game)
        group, = self.land_groups(game)
        self.assertEqual(("B", [], {stale.ref, land.ref}), (group.controller, group.targets, set(self.current_group_refs(group))))
        self.assertTrue(all(game.state.cards[row.object_id].zone == "graveyard" for row in nonlands))
        old_incarnation = game.state.cards[stale.object_id].logical_object_id
        game = self.replay(game, load=True)
        self.cast_for(game, "A", removal, [source.ref])
        self.resolve_top(game)
        self.priority(game, "A")
        offer = self.action(game, "A", revival)
        mana, = (option for option in offer["cost_options"] if option["requirements"]["G"] == 1)
        revived = game.act("pilot:A", {"action_id": offer["id"], "cost_option": mana["id"],
                                      "targets": [stale.ref], "pay": "auto"})
        self.assertTrue(revived.ok, revived.summary)
        self.resolve_top(game)
        self.assertEqual("library", game.state.cards[stale.object_id].zone)
        self.cast_for(game, "A", second, ["B"])
        self.resolve_top(game)
        self.assertEqual([group.ref], [item.ref for item in self.land_groups(game)])
        self.assertNotEqual(old_incarnation, game.state.cards[stale.object_id].logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[stale.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[old.object_id].zone)
        self.returned_tapped(game, land, "B")
        self.replay(game, load=True)

    def test_actual_each_player_mill_separates_groups_and_excludes_replaced_arrivals(self):
        for replaced in (False, True):
            with self.subTest(replaced=replaced):
                game = self.session(5420 + replaced)
                source = self.add(game.engine, "Hedge Shredder", ref="seat-a-shredder")
                other = self.add(game.engine, "Hedge Shredder", seat="B", ref="seat-b-shredder")
                bell = self.add(game.engine, "Ghoulcaller's Bell", ref="all-player-mill")
                land_a = self.add(game.engine, "Forest", zone="library", ref="seat-a-land")
                land_b = self.add(game.engine, "Forest", seat="B", zone="library", ref="seat-b-land")
                land_c = self.add(game.engine, "Forest", seat="C", zone="library", ref="seat-c-land-without-shredder")
                if replaced:
                    self.add(game.engine, "Rest in Peace", seat="D", ref="redirect-graveyards")
                for card in (source, other, bell):
                    self.assert_closed(game, card)
                self.prepare(game)
                self.checkpoint(game)
                offer, = (row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                          if row["id"].startswith(f"activate:{bell.ref}:"))
                result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.resolve_top(game)
                groups = self.land_groups(game)
                if replaced:
                    self.assertFalse(groups)
                    self.assertTrue(all(game.state.cards[card.object_id].zone == "exile" for card in (land_a, land_b, land_c)))
                else:
                    self.assertEqual([("A", [land_a.ref]), ("B", [land_b.ref])],
                                     [(item.controller, self.current_group_refs(item)) for item in groups])
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    self.returned_tapped(game, land_b, "B")
                    self.assertEqual("graveyard", game.state.cards[land_a.object_id].zone)
                    self.resolve_top(game)
                    self.returned_tapped(game, land_a, "A")
                    self.assertEqual("graveyard", game.state.cards[land_c.object_id].zone)
                self.replay(game, load=True)

    def test_actual_crew_and_attack_mill_respect_short_declined_and_accepted_choices(self):
        from quorune.record import authoritative_state_hash

        for size, choice in ((0, None), (1, None), (2, "decline"), (2, "apply")):
            with self.subTest(size=size, choice=choice):
                game = self.session(5430 + size + (choice == "apply"))
                for object_id in tuple(game.state.players["A"].zones["library"]):
                    game.engine.move_card(object_id, "graveyard", log=False)
                source = self.add(game.engine, "Hedge Shredder", ref="crewed-shredder")
                pilot = self.add(game.engine, "Grizzly Bears", ref="crew-pilot")
                self.add(game.engine, "Fervor", ref="crew-haste")
                cards = [self.add(game.engine, "Forest", zone="library", ref=f"attack-land-{index}") for index in range(size)]
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                offer, = (row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                          if row["id"].startswith(f"activate:{source.ref}:"))
                crew = game.act("pilot:A", {"action_id": offer["id"], "cost_cards": [pilot.ref]})
                self.assertTrue(crew.ok, crew.summary)
                self.resolve_top(game)
                self.assertTrue(game.state.cards[pilot.object_id].tapped)
                self.attack(game, [(source, "B")])
                self.assertEqual(1, self.trigger_count(game, source))
                pending = self.resolve(game)
                if choice is None:
                    self.assertIsNone(pending)
                else:
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    command = {"action_id": "choose", "choice": choice}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:B", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    accepted = game.act("pilot:A", command)
                    self.assertTrue(accepted.ok, accepted.summary)
                    if choice == "apply":
                        group, = self.land_groups(game)
                        self.assertEqual({card.ref for card in cards}, set(self.current_group_refs(group)))
                    self.assertIsNone(self.resolve(game))
                if choice == "apply":
                    for card in cards:
                        self.returned_tapped(game, card, "A")
                    self.assertEqual(1, len({game.state.cards[card.object_id].zone_timestamp for card in cards}))
                else:
                    self.assertTrue(all(game.state.cards[card.object_id].zone == "library" for card in cards))
                self.replay(game, load=True)


    def test_actual_opponent_copy_keeps_original_graveyard_and_receives_tapped_lands(self):
        game = self.session(5440)
        source = self.add(game.engine, "Hedge Shredder", ref="copied-shredder")
        mill = self.add(game.engine, "Thought Scour", zone="hand", ref="copy-witness-mill")
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand", ref="copy-witness-favor")
        first = self.add(game.engine, "Forest", zone="library", ref="copied-group-first")
        second = self.add(game.engine, "Dryad Arbor", zone="library", ref="copied-group-second")
        unrelated = self.add(game.engine, "Forest", zone="graveyard", ref="unrelated-original-owner-land")
        foreign = self.add(game.engine, "Forest", seat="B", zone="graveyard", ref="unrelated-recipient-land")
        for card in (source, mill, favor):
            self.assert_closed(game, card)
        self.prepare(game, mana={"U": 1})
        game.state.players["B"].mana_pool.update({"R": 2, "C": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", mill, ["A"])
        self.resolve_top(game)
        original, = self.land_groups(game)
        self.assertEqual(("A", "A", []), (original.controller, original.context["owner"], original.targets))
        self.assertEqual({first.ref, second.ref}, set(self.current_group_refs(original)))
        self.priority(game, "B")
        copy = game.act("pilot:B", {"action_id": "cast:" + favor.ref, "modes": ["mode_1"],
                                    "targets": [original.ref], "pay": "auto"})
        self.assertTrue(copy.ok, copy.summary)
        self.resolve_top(game)
        original, copied = self.land_groups(game)
        self.assertEqual(("B", "A", original.ref),
                         (copied.controller, copied.context["owner"], copied.context["copied_from_stack"]))
        self.assertEqual(self.current_group_refs(original), self.current_group_refs(copied))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual([original.ref], [item.ref for item in self.land_groups(game)])
        for card in (first, second):
            self.assertEqual("A", game.state.cards[card.object_id].owner)
            self.returned_tapped(game, card, "B")
        self.assertEqual(1, len({game.state.cards[card.object_id].zone_timestamp for card in (first, second)}))
        self.resolve_top(game)
        for card in (first, second):
            self.returned_tapped(game, card, "B")
        for card in (foreign, unrelated):
            self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
        self.replay(game, load=True)
