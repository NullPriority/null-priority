"""Complete library alternatives retain public predicates and sealed cast choices."""
import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
import test_recipient_control as recipients
import test_opponent_greater_metrics as searches
import test_fixed_creature_power_damage as compiler_controls
import bargain_fixture as bargain_controls
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from quorune.compiler.procedure_variants import literal_procedure_variant
from quorune.declared_cost_conditions import DeclaredCastCostCondition
from quorune.oracle_ir import compile_oracle_card, _reviewed_effect_template
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from fixture_db_support import attach_fixture_db_deck

PILGRIMAGE = 'Search your library for up to two basic Forest cards, reveal those cards, and put one onto the battlefield tapped and the rest into your hand. Then shuffle.\nSpell mastery — If there are two or more instant and/or sorcery cards in your graveyard, search your library for up to three basic Forest cards instead of two.'
FARSIGHT = 'Look at the top four cards of your library. If this spell was bargained, look at the top eight cards of your library instead. Put two of them into your hand and the rest on the bottom of your library in a random order.'
RECLAIM = 'Search your library for a basic land card, reveal it, put it into your hand, then shuffle. If this spell was kicked, search your library for two basic land cards instead of one.'


class ProcedureVariantCompilerTests(unittest.TestCase):
    def test_count_override_retains_allocation_reveal_shuffle_and_original_span(self):
        record = compiler_controls.card_record(PILGRIMAGE)
        ir = compile_oracle_card(record, capability_registry=load_default_capability_registry(), capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes;self.assertEqual((0, len(PILGRIMAGE)), (node.span.start, node.span.end))
        wrapper, = node.effects
        self.assertEqual((3, 2), (wrapper['effects'][0]['count']['maximum'], wrapper['otherwise_effects'][0]['count']['maximum']))
        for effect in (*wrapper['effects'], *wrapper['otherwise_effects']):
            self.assertTrue(effect['shuffle_after']);self.assertTrue(effect['reveal']);self.assertEqual(1, effect['allocation']['first_count'])
        variant = literal_procedure_variant(RECLAIM)
        self.assertIn('reveal them', variant.alternative);self.assertIn('put them into your hand, then shuffle.', variant.alternative)
        self.assertIsNone(literal_procedure_variant(RECLAIM.replace('instead of one', 'instead of two')))

    def test_bargain_shared_tail_retains_selected_count_and_unknown_siblings_fail_closed(self):
        registry = load_default_capability_registry()
        record = replace(compiler_controls.card_record('Bargain\n' + FARSIGHT, type_line='Instant'), keywords=('Bargain',))
        ir = compile_oracle_card(record, capability_registry=registry, capability_profile='commander_review')
        self.assertEqual('exact', ir.status, ir.material_residuals)
        node = next(n for n in ir.faces[0].nodes if n.kind == 'spell_ability');wrapper, = node.effects
        self.assertEqual(12, wrapper['schema_version'])
        self.assertEqual((8, 4), (wrapper['effects'][0]['look_count'], wrapper['otherwise_effects'][0]['look_count']))
        self.assertTrue(all(e['minimum'] == e['maximum'] == 2 for e in (*wrapper['effects'], *wrapper['otherwise_effects'])))
        for text in (FARSIGHT + ' Invent an unknown result.', FARSIGHT.replace('random order', 'unrepresented order'),
                FARSIGHT.replace('this spell was bargained', 'an unrepresented event happened')):
            changed = replace(record, oracle_text='Bargain\n' + text)
            self.assertNotEqual('exact', compile_oracle_card(changed, capability_registry=registry).status, text)

    def test_any_card_surface_is_single_unqualified_search_not_any_number(self):
        result = _reviewed_effect_template('Search your library for any card, put it into your hand, then shuffle.', card_name='Witness')
        self.assertIsNotNone(result[0]);effect, = result[1]
        self.assertEqual({}, effect['selector']);self.assertEqual({'minimum': 1, 'maximum': 1}, effect['count']);self.assertFalse(effect['reveal'])
        self.assertIsNone(_reviewed_effect_template('Search your library for any number of cards, put them into your hand, then shuffle.', card_name='Witness')[0])


class ProcedureVariantNativeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(recipients.RecipientControlNativeTests.setUpClass.__func__)
    scene = recipients.RecipientControlNativeTests.scene
    reject = recipients.RecipientControlNativeTests.reject
    finish = recipients.RecipientControlNativeTests.finish
    search = searches.OpponentGreaterMetricNativeTests.search
    cast_bargain = bargain_controls.BargainFixture.cast_bargain
    bargain_action = bargain_controls.BargainFixture.bargain_action

    def board(self, name, *, applies=True):
        extra = {}
        def before(s, source, gift):
            for key, record in (('forest1', 'Forest'), ('forest2', 'Forest'), ('forest3', 'Snow-Covered Forest'),
                    ('nonbasic', 'Temple Garden'), ('island', 'Island'), ('secret', 'Counterspell'), ('demon', 'Demon of Catastrophes')):
                extra[key] = self.add(s.engine, record, zone='library', ref='procedure-' + key)
            extra['price'] = next(c for c in s.state.cards.values() if c.printed_name == 'Fervor')
            extra['copy'] = self.add(s.engine, 'Reverberate', zone='hand', ref='procedure-copy')
            extra['bounce'] = self.add(s.engine, 'Boomerang', seat='B', zone='hand', ref='procedure-bounce')
            extra['cremate'] = self.add(s.engine, 'Cremate', seat='B', zone='hand', ref='procedure-cremate')
            extra['blink'] = self.add(s.engine, 'Cloudshift', zone='hand', ref='procedure-blink')
            extra['opponent'] = self.add(s.engine, 'Hill Giant', seat='B', ref='procedure-opponent')
            s.state.players['B'].mana_pool.update({'U': 10, 'B': 10})
            if name == "Nissa's Triumph":
                extra['nissa'] = self.add(s.engine, 'Nissa, Voice of Zendikar', seat='A' if applies else 'B')
                extra['nissa'].counters['loyalty'] = 3;extra['nissa'].annotations['loyalty_initialized'] = True
            if name == "Nissa's Pilgrimage":
                extra['grave'] = self.add(s.engine, 'Giant Growth', zone='graveyard', ref='procedure-grave-instant')
                if applies:self.add(s.engine, 'Cultivate', zone='graveyard', ref='procedure-grave-sorcery')
                self.add(s.engine, 'Counterspell', seat='B', zone='graveyard', ref='procedure-other-grave-one')
                self.add(s.engine, 'Cultivate', seat='B', zone='graveyard', ref='procedure-other-grave-two')
            if name == 'Demonic Counsel':
                self.add(s.engine, 'Universal Automaton', zone='graveyard', ref='delirium-two-types')
                self.add(s.engine, 'Island', zone='graveyard', ref='delirium-land')
                if applies:self.add(s.engine, 'Cultivate', zone='graveyard', ref='delirium-sorcery')
                self.add(s.engine, 'Cultivate', seat='B', zone='graveyard', ref='delirium-other-player')
        s, source, gift, private = self.scene(name, before=before)
        return s, source, private, extra

    def submit_search(self, s, refs):
        command = {'action_id': 'choose', 'search_cards': list(refs)};self.reject(s, 'B', command)
        s = self.replay(s, load=True);before = s.state.players['A'].stats.get('shuffle_count', 0)
        result = s.act('pilot:A', command);self.assertTrue(result.ok, result.summary);self.assertIsNone(self.resolve(s))
        self.assertEqual(before + 1, s.state.players['A'].stats.get('shuffle_count', 0));return s

    def test_original_pilgrimage_and_triumph_preserve_count_query_and_placement_variants(self):
        for name in ("Nissa's Pilgrimage", "Nissa's Triumph"):
            for applies in (False, True):
                with self.subTest(card=name, applies=applies):
                    s, source, private, extra = self.board(name, applies=applies)
                    self.cast(s, 'A', source);d = self.search(s)
                    action = next(a for a in d['legal_actions'] if a['id'] == 'choose')
                    self.assertEqual(3 if applies else 2, action['choice_schema']['maximum'])
                    refs = [extra[k].ref for k in ('forest1', 'forest2', 'forest3')[:3 if applies else 2]]
                    if name == "Nissa's Triumph" and applies:refs[0] = extra['nonbasic'].ref
                    else:self.reject(s, 'A', {'action_id': 'choose', 'search_cards': [extra['nonbasic'].ref]})
                    s = self.submit_search(s, refs)
                    cards = [next(c for c in s.state.cards.values() if c.ref == ref) for ref in refs]
                    self.assertEqual(['battlefield', *(['hand'] * (len(refs) - 1))] if name == "Nissa's Pilgrimage" else ['hand'] * len(refs), [c.zone for c in cards])
                    if name == "Nissa's Pilgrimage":self.assertTrue(cards[0].tapped)
                    self.assertIn(cards[-1].ref, json.dumps(s.packet('pilot:B', full=True)));self.finish(s, private)

    def test_responses_remove_nissa_or_spell_mastery_before_the_current_branch(self):
        for name in ("Nissa's Pilgrimage", "Nissa's Triumph"):
            s, source, private, extra = self.board(name)
            self.cast(s, 'A', source)
            self.cast(s, 'B', extra['cremate'] if name == "Nissa's Pilgrimage" else extra['bounce'], [extra['grave'].ref if name == "Nissa's Pilgrimage" else extra['nissa'].ref])
            self.resolve_top(s);d = self.search(s)
            action = next(a for a in d['legal_actions'] if a['id'] == 'choose');self.assertEqual(2, action['choice_schema']['maximum'])
            s = self.submit_search(s, [extra['forest1'].ref, extra['forest2'].ref]);self.finish(s, private)

    def test_original_reclaim_kicker_changes_the_complete_revealed_search_once(self):
        for kicked in (False, True):
            s, source, private, extra = self.board('Reclaim the Wastes')
            self.priority(s, 'A');row = self.action(s, 'A', source)
            command = {'action_id': row['id'], 'pay': 'auto', **({'cost_option': 'kicked'} if kicked else {})};self.reject(s, 'B', command)
            result = s.act('pilot:A', command);self.assertTrue(result.ok, result.summary);d = self.search(s)
            count = 2 if kicked else 1;self.assertEqual(count, next(a for a in d['legal_actions'] if a['id'] == 'choose')['choice_schema']['maximum'])
            refs = [extra['forest1'].ref, extra['island'].ref][:count];s = self.submit_search(s, refs)
            self.assertTrue(all(next(c for c in s.state.cards.values() if c.ref == ref).zone == 'hand' for ref in refs));self.finish(s, private)

    def farsight(self, chosen):
        s, source, private, extra = self.board('Farsight Ritual')
        self.cast_bargain(s, source, extra['price'], chosen=chosen)
        d = self.resolve(s);self.assertIsNotNone(d)
        packet = s.packet('pilot:A', full=True)['decision'];refs = [r['id'] for r in packet['ctx']['objects']]
        self.assertEqual(8 if chosen else 4, len(refs), 'bargain-procedure-look-count')
        action = next(a for a in packet['legal_actions'] if a['id'] == 'choose')
        self.assertEqual((2, 2), (action['choice_schema']['minimum'], action['choice_schema']['maximum']))
        for seat in 'BCD':
            for ref in refs:self.assertNotIn(ref, json.dumps(s.packet('pilot:' + seat, full=True)))
        command = {'action_id': 'choose', 'cards': refs[:2]};self.reject(s, 'B', command)
        self.reject(s, 'A', {**command, 'cards': refs[:3]});s = self.replay(s, load=True)
        result = s.act('pilot:A', command);self.assertTrue(result.ok, result.summary);self.assertIsNone(self.resolve(s))
        self.assertEqual('graveyard' if chosen else 'battlefield', s.state.cards[extra['price'].object_id].zone)
        for ref in refs[:2]:
            self.assertEqual('hand', next(c for c in s.state.cards.values() if c.ref == ref).zone)
            self.assertNotIn(ref, json.dumps(s.packet('pilot:B', full=True)))
        self.assertEqual(0, s.state.players['A'].stats.get('shuffle_count', 0));self.finish(s, private)

    def test_original_farsight_bargain_changes_only_private_look_count(self):
        for chosen in (False, True):
            with self.subTest(chosen=chosen):self.farsight(chosen)

    def test_original_demonic_counsel_counts_types_and_keeps_upgraded_hand_private(self):
        for applies in (False, True):
            s, source, private, extra = self.board('Demonic Counsel', applies=applies)
            self.cast(s, 'A', source);self.search(s)
            selected = extra['secret'] if applies else extra['demon']
            if applies:self.reject(s, 'A', {'action_id': 'choose', 'search_cards': []})
            else:self.reject(s, 'A', {'action_id': 'choose', 'search_cards': [extra['secret'].ref]})
            s = self.submit_search(s, [selected.ref])
            self.assertEqual('hand', s.state.cards[selected.object_id].zone)
            if applies:self.assertNotIn(selected.ref, json.dumps(s.packet('pilot:B', full=True)))
            else:self.assertIn(selected.ref, json.dumps(s.packet('pilot:B', full=True)))
            self.finish(s, private)

    def test_original_farsight_copy_retains_bargain_without_repaying_sacrifice(self):
        s, source, private, extra = self.board('Farsight Ritual')
        self.cast_bargain(s, source, extra['price'], chosen=True)
        original = next(item for item in s.state.stack if item.card_object_id == source.object_id)
        self.cast(s, 'A', extra['copy'], [original.ref])
        for _ in range(2):
            self.assertIsNotNone(self.resolve(s));packet = s.packet('pilot:A', full=True)['decision']
            refs = [r['id'] for r in packet['ctx']['objects']];self.assertEqual(8, len(refs))
            s = self.replay(s, load=True);command = {'action_id': 'choose', 'cards': refs[:2]};self.reject(s, 'B', command)
            result = s.act('pilot:A', command);self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(s));self.assertEqual('graveyard', s.state.cards[extra['price'].object_id].zone)
        self.assertEqual(0, s.state.players['A'].stats.get('shuffle_count', 0));self.finish(s, private)

    def test_original_agatha_bargain_entry_keeps_optional_target_and_source_incarnation(self):
        for chosen, target, blink in ((False, False, False), (True, False, False), (True, True, False), (True, True, True)):
            with self.subTest(chosen=chosen, target=target, blink=blink):
                s, source, private, extra = self.board("Agatha's Champion")
                self.cast_bargain(s, source, extra['price'], chosen=chosen)
                decision = self.resolve(s)
                if chosen:
                    self.assertEqual('semantic.target', decision.kind);self.target(s, 'A', [extra['opponent'].ref] if target else [])
                    if blink:
                        self.cast(s, 'A', extra['blink'], [source.ref]);self.resolve_top(s)
                    self.assertIsNone(self.resolve(s))
                else:self.assertIsNone(decision)
                self.assertEqual('graveyard' if chosen and target and not blink else 'battlefield', s.state.cards[extra['opponent'].object_id].zone)
                self.assertEqual(3 if chosen and target and not blink else 0, s.state.cards[source.object_id].marked_damage)
                self.finish(s, private)

    def test_procedure_owner_minima_remain_required_without_coverage(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        for name, missing in (('Farsight Ritual', 'library.select.fixed_controller'),
                ('Farsight Ritual', 'casting.additional_cost.declared_instance'),
                ("Nissa's Pilgrimage", 'library.search.ordered_destination_allocation'),
                ("Nissa's Pilgrimage", 'resolution.effect.fixed_public_self_replacement')):
            s, source, private, extra = self.board(name)
            p = next(p for p in s.engine.semantics.programs_for_oracle(source.oracle_id) if missing in p.capability_dependencies and p.event == 'resolve')
            positive = bind_semantic_program_runtime(replace(p, coverage=()), capability_registry=self.registry, profile='commander_review')
            self.assertTrue(positive['strict'], positive)
            deps = tuple(c for c in p.capability_dependencies if c != missing)
            changed = replace(p, coverage=(), capability_dependencies=deps, capability_closure=self.registry.closure(deps, profile='commander_review').to_dict())
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile='commander_review')
            self.assertFalse(result['strict']);self.assertIn('capability:undeclared_runtime_dependency:' + missing, result['blockers'])

    def test_fresh_farsight_witness_kills_ignoring_the_sealed_bargain_choice(self):
        self.farsight(True)
        with patch.object(DeclaredCastCostCondition, 'matches', return_value=False):
            with self.assertRaisesRegex(AssertionError, 'bargain-procedure-look-count'):self.farsight(True)


PUBLIC_TAKE_NAME = "Revision Hours"
PUBLIC_TAKE_TEXT = (
    "Look at the top four cards of your library. Put one of them into your hand and the rest on the bottom "
    "of your library in any order. If there is an instant card and a sorcery card in your graveyard, instead "
    "put two of those cards into your hand and the rest on the bottom of your library in any order."
)


ACCUMULATE_WISDOM = (
    "Look at the top three cards of your library. Put one of those cards into your hand and the rest on the "
    "bottom of your library in any order. Put each of those cards into your hand instead if there are three "
    "or more Lesson cards in your graveyard."
)


class NonhandLibrarySelectionTests(SelectedCatalogFixture, unittest.TestCase):
    def setUp(self):
        self.use_selected_catalog()

    def test_private_procedures_require_original_cast_and_exact_branches(self):
        from types import SimpleNamespace
        from quorune.cast_origin_replacement import (
            NONHAND_CAST_SELECTION_VERSION, validate_cast_origin_replacement, was_cast_from_origin,
        )

        card = self.db.lookup("See the Truth", fuzzy=False)
        self.assertEqual("b23c1f40-291d-43b3-971d-97ded8b367cb", card.oracle_id)
        ir = self.assert_shared_capability_required(card.oracle_id, "library.select.fixed_controller")
        node, = ir.faces[0].nodes
        self.assertEqual((0, len(card.oracle_text)), (node.span.start, node.span.end))
        wrapper, = node.effects
        self.assertEqual(NONHAND_CAST_SELECTION_VERSION, wrapper["schema_version"])
        self.assertEqual("$context.cast_origin", wrapper["cast_fact"])
        for key, expected in (("otherwise_effects", ("fixed_any", 1, 1)),
                              ("effects", ("all_matching", 0, 3))):
            branch, = wrapper[key]
            self.assertEqual(expected, (branch["selection_policy"], branch["minimum"], branch["maximum"]))
            self.assertEqual((3, False, False, "library_bottom", "chosen"), (
                branch["look_count"], branch["public_reveal"], branch["selected_reveal"],
                branch["remainder_destination"], branch["remainder_order"],
            ))
            for mutation in ({"player": "$opponent"}, {"public_reveal": True}, {"look_count": 4},
                             {"remainder_order": "random"}, {"maximum": True}):
                with self.subTest(key=key, mutation=mutation), self.assertRaises(ValueError):
                    validate_cast_origin_replacement({**wrapper, key: [{**branch, **mutation}]})
        for bound in (False, True):
            player = "A" if bound else "$controller"
            normal, = wrapper["otherwise_effects"]
            alternate, = wrapper["effects"]
            query = alternate["predicate_groups"][0][0]
            self.assertIs(query["include_phased_out"], False)
            original = {
                **wrapper, "player": player, "cast_fact": True if bound else "$context.cast_origin",
                "otherwise_effects": [{**normal, "player": player}],
                "effects": [{**alternate, "player": player}],
            }
            with self.subTest(bound=bound, flag=False):
                _, results = validate_cast_origin_replacement(original, bound=bound)
                self.assertIs(results[0]["predicate_groups"][0][0]["include_phased_out"], False)
            for invalid in (0, 0.0):
                malformed = {**original["effects"][0], "predicate_groups": [[{**query, "include_phased_out": invalid}]]}
                with self.subTest(bound=bound, invalid=invalid), self.assertRaises(ValueError):
                    validate_cast_origin_replacement({**original, "effects": [malformed]}, bound=bound)
        for replacement in ("your hand", "a graveyard", "anywhere other than your library"):
            changed = replace(card, oracle_text=card.oracle_text.replace("anywhere other than your hand", replacement))
            denied = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", denied.status)
        for origin in ("graveyard", "library", "command", "exile", "hand"):
            item = SimpleNamespace(kind="spell", context={"cast_origin": origin})
            self.assertEqual(origin != "hand", was_cast_from_origin(item, NONHAND_CAST_SELECTION_VERSION))
            item.kind = "spell_copy"
            self.assertFalse(was_cast_from_origin(item, NONHAND_CAST_SELECTION_VERSION))
        for invalid in (None, True, "battlefield"):
            item = SimpleNamespace(kind="spell", context={"cast_origin": invalid})
            with self.assertRaises(ValueError):
                was_cast_from_origin(item, NONHAND_CAST_SELECTION_VERSION)

    def _window(self, game, seat):
        return [self.add(game.engine, "Plains", seat=seat, zone="library", ref=f"hidden-{seat}-{index}")
                for index in range(3)]

    def _private(self, game, seat, cards):
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            if viewer != "pilot:" + seat:
                packet = json.dumps(game.packet(viewer, full=True))
                for card in cards:
                    self.assertNotIn(card.ref, packet)
                    self.assertNotIn(card.object_id, packet)

    def _choose_one(self, game, seat, cards):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        actor = "pilot:" + seat
        refs = [row["id"] for row in game.packet(actor, full=True)["decision"]["ctx"]["objects"]]
        identities = {card.ref: card.object_id for card in cards}
        self.assertEqual(set(identities), set(refs))
        self._private(game, seat, cards)
        chosen = {"hand": [refs[1]], "bottom": [refs[2], refs[0]]}
        before = authoritative_state_hash(game.state)
        for pilot, invalid in (("pilot:C", chosen), (actor, {"hand": refs[:2], "bottom": refs[2:]}),
                               (actor, {"hand": refs[:1], "bottom": refs[:2]})):
            scenario.rejected_action(self, game.act, pilot, {"action_id": "choose", "cards": invalid})
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, actor, {"action_id": "choose", "cards": chosen})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[identities[refs[1]]].zone)
        self.assertEqual([identities[ref] for ref in chosen["bottom"]], game.state.players[seat].zones["library"][:2])
        self._private(game, seat, cards)
        return game

    def test_hand_cast_chooses_one_and_orders_the_other_two_privately(self):
        game = self.session(933241)
        spell = self.add(game.engine, "See the Truth", zone="hand")
        cards = self._window(game, "A")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, spell, mana={"C": 1, "U": 1})
        before = authoritative_state_hash(game.state)
        command = {"action_id": self.action(game, "A", spell)["id"], "pay": "auto"}
        scenario.rejected_action(self, game.act, "pilot:B", command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("hand", game.state.stack[-1].context["cast_origin"])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        game = self._choose_one(game, "A", cards)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def _cast_through_permission(self, game, spell):
        offer = self.action(game, "A", spell)
        price, = (option for option in offer["cost_options"] if option.get("permission_source"))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offer["id"], "from": "graveyard", "cost_option": price["id"], "pay": "auto",
        })
        self.assertEqual("graveyard", game.state.stack[-1].context["cast_origin"])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

    def test_nonhand_cast_takes_all_but_opponents_copy_only_takes_one(self):
        game = self.session(933242)
        grant = self.add(game.engine, "Kess, Dissident Mage")
        spell = self.add(game.engine, "See the Truth", zone="graveyard")
        copy = self.add(game.engine, "Twincast", seat="B", zone="hand")
        original_cards = self._window(game, "A")
        copy_cards = self._window(game, "B")
        game.state.config.semantic_policy = "trusted_only"
        game.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game, grant, spell, copy, mana={"C": 1, "U": 1})
        self._cast_through_permission(game, spell)
        self.cast_for(game, "B", copy, [game.state.stack[-1].ref])
        self.resolve_top(game)
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        game = self.replay(game, load=True)
        game = self._choose_one(game, "B", copy_cards)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "hand" for card in original_cards))
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self._private(game, "A", original_cards)
        self.replay(game, load=True)

    def test_nonhand_branch_moves_only_the_available_cards(self):
        game = self.session(933246)
        grant = self.add(game.engine, "Kess, Dissident Mage")
        spell = self.add(game.engine, "See the Truth", zone="graveyard")
        for oid in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(oid, "outside", log=False)
        cards = [self.add(game.engine, "Plains", zone="library", ref=f"short-{i}") for i in range(2)]
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, grant, spell, mana={"C": 1, "U": 1})
        self._cast_through_permission(game, spell)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], game.state.players["A"].zones["library"])
        self.assertTrue(all(game.state.cards[card.object_id].zone == "hand" for card in cards))
        self._private(game, "A", cards)
        self.replay(game, load=True)

    def test_no_graveyard_permission_or_sorcery_timing_exception(self):
        for index, (zone, active, mana) in enumerate((
            ("graveyard", "A", {"U": 2}), ("hand", "B", {"U": 2}), ("hand", "A", {"C": 2}),
        )):
            with self.subTest(zone=zone, active=active, mana=mana):
                game = self.session(933243 + index)
                spell = self.add(game.engine, "See the Truth", zone=zone)
                scenario.prepare_checkpoint(self, game, spell, active=active, mana=mana)
                before = authoritative_state_hash(game.state)
                scenario.rejected_action(self, game.act, "pilot:A", {
                    "action_id": "cast:" + spell.ref, "from": zone, "pay": "auto",
                })
                self.assertEqual(before, authoritative_state_hash(game.state))


class PrivateTakeAllOverrideCompilerTests(unittest.TestCase):
    def test_lesson_take_all_preserves_source_span_and_rejects_foreign_scope(self):
        source = compiler_controls.card_record(ACCUMULATE_WISDOM, type_line="Instant")
        options = {"capability_registry": load_default_capability_registry(), "capability_profile": "commander_review"}
        ir = compile_oracle_card(source, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual((0, len(ACCUMULATE_WISDOM)), (node.span.start, node.span.end))
        wrapper, = node.effects
        normal, = wrapper["otherwise_effects"]
        upgraded, = wrapper["effects"]
        self.assertEqual(("fixed_any", 1, 1), (normal["selection_policy"], normal["minimum"], normal["maximum"]))
        self.assertEqual(("all_matching", 0, 3),
                         (upgraded["selection_policy"], upgraded["minimum"], upgraded["maximum"]))
        for branch in (normal, upgraded):
            self.assertEqual(3, branch["look_count"])
            self.assertFalse(branch["public_reveal"])
            self.assertFalse(branch["selected_reveal"])
        self.assertIn("library.select.fixed_controller", node.capability_dependencies)
        for variant in (
            ACCUMULATE_WISDOM.replace("your graveyard", "an opponent's graveyard"),
            ACCUMULATE_WISDOM.replace("each of those cards", "each nonland card among them"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(replace(source, oracle_text=variant), **options).status)


class PublicTakeOverrideCompilerTests(unittest.TestCase):
    def test_private_take_override_retains_look_and_order_in_both_branches(self):
        registry = load_default_capability_registry()
        source = replace(compiler_controls.card_record(PUBLIC_TAKE_TEXT), name=PUBLIC_TAKE_NAME)
        options = {"capability_registry": registry, "capability_profile": "commander_review"}
        compiled = compile_oracle_card(source, **options)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        node, = compiled.faces[0].nodes
        self.assertEqual((0, len(PUBLIC_TAKE_TEXT)), (node.span.start, node.span.end))
        wrapper, = node.effects
        self.assertEqual("apply_if_public_condition", wrapper["op"])
        self.assertEqual((2, 1), (wrapper["effects"][0]["maximum"], wrapper["otherwise_effects"][0]["maximum"]))
        for effect in (*wrapper["effects"], *wrapper["otherwise_effects"]):
            self.assertEqual((4, "library_bottom", "chosen", False),
                             tuple(effect[key] for key in ("look_count", "remainder_destination", "remainder_order", "public_reveal")))
        self.assertIn("resolution.effect.fixed_public_self_replacement", node.capability_dependencies)
        for text in (
            PUBLIC_TAKE_TEXT.replace("an instant card and a sorcery card", "an instant card or a sorcery card"),
            PUBLIC_TAKE_TEXT.replace("two of those cards", "one of those cards"),
            PUBLIC_TAKE_TEXT.removesuffix("any order.") + "a random order.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", compile_oracle_card(replace(source, oracle_text=text), **options).status)


class PublicTakeOverrideNativeTests(InheritedNativeFixture, unittest.TestCase):
    INSTANT = "Evidence Ping"
    SORCERY = "Evidence Survey"

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())

        def spell(number, name, type_line, text):
            return {**base["cards"][0], "oracle_id": f"00000000-0000-4000-8000-{number:012d}",
                    "name": name, "type_line": type_line, "oracle_text": text, "mana_cost": "{U}", "cmc": 1,
                    "colors": ["U"], "color_identity": ["U"], "power": None, "toughness": None, "keywords": []}

        additions = [spell(99191, PUBLIC_TAKE_NAME, "Sorcery", PUBLIC_TAKE_TEXT),
                     spell(99192, cls.INSTANT, "Instant", "Draw a card."),
                     spell(99193, cls.SORCERY, "Sorcery", "Draw a card.")]
        fixture = directory / "procedure-take-override.json"
        fixture.write_text(json.dumps({**base, "cards": [*base["cards"][:2], *additions], "rulings": []}), encoding="utf-8")
        database = directory / "procedure-take-override.sqlite3"
        build_fixture_database([fixture, ROOT / "tests/fixtures/accumulate-wisdom-cards.json"], database)
        attach_fixture_db_deck(cls, database, 'Original public take override')

    def test_controller_graveyard_selects_one_private_partition_with_replay(self):
        for upgraded in (False, True):
            with self.subTest(upgraded=upgraded):
                game = self.session(933221 + int(upgraded))
                spell = self.add(game.engine, PUBLIC_TAKE_NAME, zone="hand")
                self.add(game.engine, self.INSTANT, zone="graveyard")
                self.add(game.engine, self.SORCERY, seat="B", zone="graveyard", ref="foreign-sorcery")
                if upgraded:
                    self.add(game.engine, self.SORCERY, zone="graveyard", ref="own-sorcery")
                top = [self.add(game.engine, "Generic Bound Plains", zone="library", ref=f"procedure-private-{i}")
                       for i in range(4)]
                objects = {card.ref: card.object_id for card in top}
                self.prepare(game, mana={"U": 1})
                self.assert_closed(game, spell)
                self.checkpoint(game)
                self.cast(game, "A", spell)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                packet = game.packet("pilot:A", full=True)["decision"]
                refs = [row["id"] for row in packet["ctx"]["objects"]]
                self.assertEqual(set(objects), set(refs))
                for actor in "BCD":
                    view = json.dumps(game.packet(f"pilot:{actor}", full=True))
                    self.assertTrue(all(ref not in view for ref in refs))
                hand_count = 2 if upgraded else 1
                selected = refs[:hand_count]
                lower = list(reversed(refs[hand_count:]))
                command = {"action_id": "choose", "cards": {"hand": selected, "bottom": lower}}
                wrong_count = {"action_id": "choose", "cards": {"hand": selected[:-1], "bottom": lower + selected[-1:]}}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertFalse(game.act("pilot:A", wrong_count).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                result = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertIsNone(self.resolve(game))
                self.assertTrue(all(game.state.cards[objects[ref]].zone == "hand" for ref in selected))
                self.assertEqual([objects[ref] for ref in lower], game.state.players["A"].zones["library"][:len(lower)])
                self.assertTrue(all(ref not in json.dumps(game.packet("pilot:B", full=True)) for ref in refs))
                self.replay(game, load=True)


    def test_actual_accumulate_wisdom_uses_private_take_all_or_ordered_partition(self):
        for lessons in (2, 3):
            with self.subTest(lessons=lessons):
                game = self.session(933231 + lessons)
                spell = self.add(game.engine, "Accumulate Wisdom", zone="hand")
                for index in range(lessons):
                    self.add(game.engine, "Accumulate Wisdom", zone="graveyard", ref=f"lesson-{index}")
                self.add(game.engine, self.INSTANT, zone="graveyard", ref="nonlesson-instant")
                self.add(game.engine, "Accumulate Wisdom", seat="B", zone="graveyard", ref="foreign-lesson")
                top = [self.add(game.engine, "Generic Bound Plains", zone="library", ref=f"wisdom-private-{index}")
                       for index in range(3)]
                self.prepare(game, mana={"U": 1, "C": 1})
                self.assert_closed(game, spell)
                self.checkpoint(game)
                self.cast(game, "A", spell)
                decision = self.resolve(game)
                if lessons == 2:
                    self.assertEqual("semantic.choice", decision.kind)
                    packet = game.packet("pilot:A", full=True)["decision"]
                    refs = [row["id"] for row in packet["ctx"]["objects"]]
                    self.assertEqual({card.ref for card in top}, set(refs))
                    command = {"action_id": "choose", "cards": {"hand": refs[:1], "bottom": refs[1:][::-1]}}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:B", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    result = scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.assertIsNone(self.resolve(game))
                    by_reference = {card.ref: card.object_id for card in top}
                    self.assertEqual([by_reference[ref] for ref in refs[1:][::-1]],
                                     game.state.players["A"].zones["library"][:2])
                    self.assertEqual("hand", game.state.cards[by_reference[refs[0]]].zone)
                else:
                    self.assertIsNone(decision)
                    self.assertTrue(all(game.state.cards[card.object_id].zone == "hand" for card in top))
                for opponent in "BCD":
                    view = json.dumps(game.packet(f"pilot:{opponent}", full=True))
                    self.assertTrue(all(card.ref not in view for card in top))
                self.replay(game, load=True)
