"""CR603.3c: typed modal event wrappers retain independent branch ownership."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from copy import deepcopy
from dataclasses import replace
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from common import ROOT
from test_qualified_zone_event_queries import query_record
import inherited_composition_fixture as actions
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.oracle_ir import compile_oracle_card
from scripts.build_test_database import build_fixture_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

MODAL='choice.modal.fixed_nonrepeating'
TEXT='Whenever this creature attacks or blocks, choose one —\n• Create a 3/3 green Beast creature token.\n• You gain 3 life.\n• Draw a card.'


class NestedRuleCompositionTests(actions.InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='nested-cards.sqlite3',
        sources=('bound-effect-program-cards.json', 'nested-rule-activation-cards.json'),
        deck_name='Nested rules',
    )

    def entry(self, game, name, mana, modes, targets):
        source = self.add(game.engine, name, zone="hand", ref="modal-creature")
        scenario.prepare_checkpoint(self, game, source, mana=mana)
        self.cast_for(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        command = {"action_id": "choose", "modes": modes, "targets": targets}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_counter_check_draws_only_if_a_controlled_permanent_has_a_counter(self):
        for index, seat in enumerate(("A", "B")):
            with self.subTest(seat=seat):
                game = self.session(603648010 + index)
                permanent = self.add(game.engine, "Forest", seat=seat)
                permanent.counters["charge"] = 1
                self.entry(game, "Federation Field Medic", {"C": 3, "W": 1}, ["mode_2"], [])
                hand = len(game.state.players["A"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(hand + int(seat == "A"), len(game.state.players["A"].zones["hand"]))
                self.replay(game, load=True)

    def test_inset_x_cannot_be_borrowed_from_the_other_spell(self):
        from quorune.compiler.declared_effect_amounts import _printed_inset_x

        original = self.db.lookup("Horn of Valhalla")
        first, inset = original.faces
        self.assertTrue(_printed_inset_x(original, inset["name"], inset["oracle_text"]))
        self.assertFalse(_printed_inset_x(original, first["name"], inset["oracle_text"]))
        wrong = replace(original, faces=({**first, "mana_cost": "{X}{W}"}, {**inset, "mana_cost": "{W}"}))
        self.assertFalse(_printed_inset_x(wrong, inset["name"], inset["oracle_text"]))
        self.assertFalse(_printed_inset_x(original, inset["name"], inset["oracle_text"] + " Draw a card."))

    def test_modal_tap_and_stun_share_the_chosen_artifact(self):
        game = self.session(603648012)
        creature = self.add(game.engine, "Ornithopter", seat="B")
        self.entry(game, "Subcommander T'Pol", {"C": 2, "U": 1}, ["mode_2"], [creature.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[creature.object_id]
        self.assertTrue(current.tapped)
        self.assertEqual(1, current.counters["stun"])
        self.replay(game)

    def test_player_draw_discard_mode_keeps_its_own_recipient_after_a_creature_bounces(self):
        game = self.session(603648013)
        creature = self.add(game.engine, "Grizzly Bears", seat="B")
        self.entry(game, "Wesley Crusher, Starfleet Cadet", {"C": 2, "U": 2},
                   ["mode_2", "mode_4"], {"mode_2_target_1": [creature.ref], "mode_4_target_1": ["C"]})
        before = set(game.state.players["C"].zones["hand"])
        self.assertIsNotNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[creature.object_id].zone)
        self.assertEqual(["pilot:C"], game.pending_principals())
        drawn = set(game.state.players["C"].zones["hand"]) - before
        self.assertEqual(2, len(drawn))
        refs = [game.state.cards[oid].ref for oid in sorted(drawn)]
        for ref in refs:
            self.assertNotIn(ref, json.dumps(game.packet("pilot:B", full=True)))
        accepted = scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "choose", "cards": refs})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before, set(game.state.players["C"].zones["hand"]))
        self.replay(game, load=True)

    def test_aura_destruction_mode_keeps_the_attachment_type(self):
        from quorune.attachments import attach_objects

        game = self.session(603648014)
        source = self.add(game.engine, "Piety Charm", zone="hand")
        self.assert_closed(game, source)
        auras = []
        for aura, recipient in (("Pacifism", "Grizzly Bears"), ("Wild Growth", "Forest")):
            attached = self.add(game.engine, aura, seat="B")
            host = self.add(game.engine, recipient, seat="B")
            attach_objects(game.state.cards, attached, host, source_timestamp=game.engine._next_zone_timestamp())
            auras.append(attached)
        scenario.prepare_checkpoint(self, game, mana={"W": 1})
        command = {"action_id": "cast:" + source.ref, "modes": ["mode_1"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**command, "targets": [auras[1].ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", {**command, "targets": [auras[0].ref]})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["graveyard", "battlefield"], [game.state.cards[c.object_id].zone for c in auras])
        self.replay(game, load=True)

    def test_wolf_recounts_all_graveyards_after_the_creating_spell_resolves(self):
        game = self.session(603648015)
        spell = self.add(game.engine, "Sound the Call", zone="hand")
        self.add(game.engine, spell.printed_name, seat="B", zone="graveyard", ref="other-copy")
        scenario.prepare_checkpoint(self, game, spell, mana={"G": 1, "C": 2})
        self.cast_for(game, "A", spell)
        self.assertIsNone(self.resolve(game))
        wolf, = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
        self.assertEqual((3, 3), tuple(game.engine._numeric_stat(wolf.object_id, key)
                                       for key in ("power", "toughness")))
        self.replay(game, load=True)

    def cast_variable_face(self, game, card, name, x):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [row for row in actions if row.get("card") == card.ref and row.get("face") == name]
        command = {"action_id": offer["id"], "pay": "auto", "x": x, "face": name}
        if offer.get("cost_options"):
            command["cost_option"] = offer["cost_options"][0]["id"]
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**command, "x": x + 1}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(name, game.state.stack[-1].chosen_face)
        self.assertIsNone(self.resolve(game))

    def test_adventure_investigation_and_omen_shrink_keep_the_paid_face_and_destination(self):
        for index, (name, face, symbol, destination) in enumerate((
                ("James, Wandering Dad", "Follow Him", "U", "exile"),
                ("Scavenger Regent", "Exude Toxin", "B", "library"))):
            for x in (0, 2):
                with self.subTest(face=face, x=x):
                    game = self.session(603648040 + 3 * index + x)
                    spell = self.add(game.engine, name, zone="hand")
                    creature = self.add(game.engine, "Grizzly Bears", seat="B")
                    dragon = self.add(game.engine, "Scavenger Regent", seat="C", ref="DRAGON")
                    scenario.prepare_checkpoint(self, game, spell, mana={"C": x, symbol: 2})
                    self.cast_variable_face(game, spell, face, x)
                    self.assertEqual(destination, game.state.cards[spell.object_id].zone)
                    self.assertEqual("battlefield", game.state.cards[dragon.object_id].zone)
                    self.assertEqual(4, game.engine._numeric_stat(dragon.object_id, "toughness"))
                    self.assertEqual("graveyard" if index and x else "battlefield", game.state.cards[creature.object_id].zone)
                    clues = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                    self.assertEqual(0 if index else x, len(clues))
                    for clue in clues:
                        self.assertIn("Clue", game.engine._effective_card_data(clue)["type_line"])
                    self.replay(game, load=True)

    def test_paid_mill_life_scaled_damage_and_phyrexian_flying_damage(self):
        for index, (name, cost, targets) in enumerate((
                ("Psychic Drain", {"B": 1, "U": 1}, ["B"]),
                ("Khaaaaaaaaaaaannn!", {"R": 1}, ["BEARS"]),
                ("Corrosive Gale", {}, []), ("Corrosive Gale", {"G": 1}, []))):
            for x in (0, 2):
                with self.subTest(spell=name, x=x, cost=cost):
                    game = self.session(603648050 + 3 * index + x)
                    spell = self.add(game.engine, name, zone="hand")
                    bears = self.add(game.engine, "Grizzly Bears", seat="B", ref="BEARS")
                    flying = self.add(game.engine, "Ornithopter", seat="B")
                    self.assert_closed(game, spell)
                    self.prepare(game, mana={"C": x, **cost})
                    self.checkpoint(game)
                    self.priority(game, "A")
                    offer = self.action(game, "A", spell)
                    command = {"action_id": offer["id"], "x": x, "pay": "auto", "targets": targets}
                    if index >= 2:
                        option, = [row for row in offer["cost_options"]
                                   if row.get("additional_life", 0) == (2 if index == 2 else 0)]
                        command["cost_option"] = option["id"]
                    result = scenario.accepted_action(self, game.act, "pilot:A", command)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(40 + (x if index == 0 else -2 if index == 2 else 0), game.state.players["A"].life)
                    expected = x if index == 0 else int(index >= 2 and x > 0)
                    self.assertEqual(expected, len(game.state.players["B"].zones["graveyard"]))
                    self.assertEqual("exile" if index == 1 and x else "battlefield", game.state.cards[bears.object_id].zone)
                    self.assertEqual("graveyard" if index >= 2 and x else "battlefield", game.state.cards[flying.object_id].zone)
                    self.replay(game, load=True)

    def test_independent_clauses_finish_in_order_with_their_own_player_sets(self):
        cases = (
            ("Bond of Agony", [37, 37, 37, 37], [0, 0, 0, 0]),
            ("Words of Wisdom", [40, 40, 40, 40], [2, 1, 1, 1]),
            ("Notion Rain", [38, 40, 40, 40], [2, 0, 0, 0]),
            ("Vampire's Kiss", [42, 40, 38, 40], [0, 0, 0, 0]),
            ("Extended Absence", [41, 39, 39, 39], [0, 0, 0, 0]),
        )
        for index, (name, lives, draws) in enumerate(cases):
            with self.subTest(spell=name):
                game = self.session(603648070 + index)
                spell = self.add(game.engine, name, zone="hand")
                creature = self.add(game.engine, "Grizzly Bears", seat="B")
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 3, "B": 1, "U": 1})
                self.priority(game, "A")
                command = {"action_id": self.action(game, "A", spell)["id"], "pay": "auto"}
                if name == "Bond of Agony":
                    command["x"] = 3
                if name == "Vampire's Kiss":
                    command["targets"] = ["C"]
                if name == "Extended Absence":
                    command["targets"] = [creature.ref]
                result = scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(37 if name == "Bond of Agony" else 40, game.state.players["A"].life)
                self.assertEqual(40, game.state.players["B"].life)
                before = [len(game.state.players[s].zones["hand"]) for s in "ABCD"]
                if name == "Notion Rain":
                    self.assertEqual(["A"], self.resolve(game).actors)
                    ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    top = ctx["legal_actions"][0]["choice_schema"]["legal_refs"]
                    self.assertEqual(2, len(top))
                    self.assertEqual(before[0], len(game.state.players["A"].zones["hand"]))
                    game = self.replay(game, load=True)
                    answer = game.act("pilot:A", {"action_id": "choose", "cards": {"top": top, "graveyard": []}})
                    self.assertTrue(answer.ok, answer.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(lives, [game.state.players[s].life for s in "ABCD"])
                self.assertEqual(draws, [len(game.state.players[s].zones["hand"]) - n for s, n in zip("ABCD", before)])
                if name == "Vampire's Kiss":
                    tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                    self.assertEqual([("A", "Blood Token")] * 2, [(c.controller, c.printed_name) for c in tokens])
                if name == "Extended Absence":
                    self.assertEqual("exile", game.state.cards[creature.object_id].zone)
                self.replay(game, load=True)

    def test_owned_bounce_and_basic_land_untap_keep_ownership_separate_from_control(self):
        for index, name in enumerate(("Early Harvest", "Saving Grasp")):
            with self.subTest(card=name):
                game = self.session(603648078 + index)
                spell = self.add(game.engine, name, zone="hand")
                land = self.add(game.engine, "Forest", ref="BASIC")
                other = self.add(game.engine, "Forest", ref="OTHER")
                tower = self.add(game.engine, "Command Tower", ref="NONBASIC", seat="B")
                owned = self.add(game.engine, "Grizzly Bears", ref="OWNED")
                borrowed = self.add(game.engine, "Grizzly Bears", seat="C", ref="BORROWED")
                game.engine.change_control(owned.object_id, "B")
                game.engine.change_control(borrowed.object_id, "A")
                game.engine.change_control(land.object_id, "B")
                land.tapped = other.tapped = tower.tapped = True
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 1, "G": 2, "U": 1})
                if name == "Saving Grasp":
                    self.priority(game, "A")
                    action = self.action(game, "A", spell)
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", {"action_id": action["id"], "pay": "auto",
                                                           "targets": [borrowed.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast_for(game, "A", spell, [owned.ref if index else "B"])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                current = game.state.cards
                self.assertEqual(bool(index), current[land.object_id].tapped)
                self.assertTrue(current[other.object_id].tapped and current[tower.object_id].tapped)
                self.assertEqual("battlefield", current[borrowed.object_id].zone)
                self.assertEqual("hand" if index else "battlefield", current[owned.object_id].zone)
                if index:
                    self.assertIn(owned.object_id, game.state.players["A"].zones["hand"])
                self.replay(game, load=True)

    def test_adventure_and_aftermath_use_the_selected_spell_price_for_x(self):
        for index, (name, face, mana, expected) in enumerate((
            ("An Unexpected Party", "At the Door", {"C": 4, "W": 1}, (2, "Dwarf")),
            ("Horn of Valhalla", "Ysgard's Call", {"C": 2, "W": 2}, (1, "Soldier")),
            ("Cut", "Ribbons", {"C": 2, "B": 2}, None),
        )):
            with self.subTest(face=face):
                game = self.session(603648020 + index)
                card = self.add(game.engine, name, zone="hand" if expected else "graveyard")
                scenario.prepare_checkpoint(self, game, card, mana=mana)
                self.cast_variable_face(game, card, face, 2)
                self.assertEqual("exile", game.state.cards[card.object_id].zone)
                if expected:
                    tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
                    self.assertEqual(2, len(tokens))
                    for token in tokens:
                        self.assertIn(expected[1], game.engine._effective_card_data(token)["type_line"])
                        self.assertEqual(expected[0], game.engine._numeric_stat(token.object_id, "power"))
                else:
                    self.assertEqual([40, 38, 38, 38], [game.state.players[s].life for s in "ABCD"])
                self.replay(game, load=True)

    def test_prepared_copy_pays_its_own_x_cost_before_life_gain(self):
        from quorune.preparation_model import PREPARED_FIELD, PreparedDesignation

        game = self.session(603648025)
        card = self.add(game.engine, "Infirmary Healer", zone="hand")
        scenario.prepare_checkpoint(self, game, card, mana={"C": 3, "G": 2})
        self.cast_for(game, "A", card)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[card.object_id]
        copy = game.state.cards[PreparedDesignation.from_dict(current.annotations[PREPARED_FIELD]).copy_id]
        self.priority(game, "A")
        row = next(r for r in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                   if r.get("card") == copy.ref)
        result = game.act("pilot:A", {"action_id": row["id"], "x": 2, "targets": ["B"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(42, game.state.players["B"].life)
        self.assertNotIn(PREPARED_FIELD, game.state.cards[card.object_id].annotations)
        self.replay(game, load=True)

    def test_fixed_pair_draw_spell_requires_two_distinct_players_and_private_draws(self):
        game = self.session(603648017)
        spell = self.add(game.engine, "Huddle Up", zone="hand")
        scenario.prepare_checkpoint(self, game, spell, mana={"C": 2, "U": 1})
        before = {s: set(game.state.players[s].zones["hand"]) for s in "BCD"}
        action = self.action(game, "A", spell)
        command = {"action_id": action["id"], "pay": "auto"}
        state = authoritative_state_hash(game.state)
        for group in (["B", "B"], ["C"]):
            result = game.act("pilot:A", {**command, "targets": {"target_0": group}})
            self.assertFalse(result.ok)
            self.assertEqual(state, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", {**command, "targets": {"target_0": ["D", "B"]}})
        self.assertIsNone(self.resolve(game))
        for seat in "BD":
            drawn, = set(game.state.players[seat].zones["hand"]) - before[seat]
            self.assertNotIn(game.state.cards[drawn].ref, json.dumps(game.packet("pilot:C", full=True)))
        self.assertEqual(before["C"], set(game.state.players["C"].zones["hand"]))
        self.replay(game, load=True)

    def test_multicolored_mana_requires_two_spell_colors_in_manual_and_planned_payment(self):
        for index, name in enumerate(("Pillar of the Paruns", "Obsidian Obelisk")):
            for direct in (False, True):
                with self.subTest(name=name, direct=direct):
                    game = self.session(603648030 + 2 * index + direct)
                    producer = self.add(game.engine, name)
                    self.assert_closed(game, producer)
                    multi = self.add(game.engine, "Watchwolf", zone="hand")
                    mono = self.add(game.engine, "Llanowar Elves", zone="hand")
                    scenario.prepare_checkpoint(self, game, mana={"W": 1})
                    if direct:
                        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                        choice = next(r for r in rows if r["id"].startswith("activate:" + producer.ref + ":")
                                      and "mana_output" in r.get("choice_schema", {}))
                        result = game.act("pilot:A", {"action_id": choice["id"], "mana_output": {"G": 1}})
                        self.assertTrue(result.ok, result.summary)
                        game = self.replay(game, load=True)
                    before = authoritative_state_hash(game.state)
                    denied = game.act("pilot:A", {"action_id": "cast:" + mono.ref, "pay": "auto"})
                    self.assertFalse(denied.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.cast_for(game, "A", multi)
                    self.assertTrue(game.state.cards[producer.object_id].tapped)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("battlefield", game.state.cards[multi.object_id].zone)
                    self.replay(game, load=True)

    def test_damage_to_the_source_gains_the_committed_amount_for_each_opponent(self):
        game = self.session(603648016)
        source = self.add(game.engine, "Grollub")
        spell = self.add(game.engine, "Shock", zone="hand")
        scenario.prepare_checkpoint(self, game, source, mana={"R": 1})
        self.cast_for(game, "A", spell, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 42, 42, 42], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

class ModalEventCompilerTests(unittest.TestCase):
    def test_untargeted_shield_counter_is_a_closed_two_mode_entry_result(self):
        from quorune.counter_placement_targets import controlled_creature_shield_counter_choice_effect
        from quorune.rules.modal_capability_shapes import fixed_nonrepeating_modal_branches

        text = ("When this creature enters, choose two —\n"
                "• Create a 4/4 green Rhino Warrior creature token.\n"
                "• Put a shield counter on a creature you control.")
        registry = load_default_capability_registry()
        ir = compile_oracle_card(query_record(text), capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        branches = fixed_nonrepeating_modal_branches(effects=node.effects, target_schema=node.target_schema,
                                                      mechanic_ids=node.mechanics)
        self.assertIsNone(branches[1].target_schema)
        self.assertEqual((controlled_creature_shield_counter_choice_effect(),), branches[1].effects)
        broken = deepcopy(node.target_schema)
        broken["modes"]["mode_2"]["effects"][0]["then"][0]["amount"] = 2
        from quorune.rules.modal_node_capabilities import fixed_modal_capability_dependencies

        self.assertEqual((), fixed_modal_capability_dependencies(effects=node.effects, target_schema=broken,
                                                                  mechanics=node.mechanics))

    def test_known_outer_event_wrappers_preserve_every_closed_branch(self):
        from quorune.rules.modal_node_capabilities import fixed_modal_capability_dependencies
        ir=compile_oracle_card(query_record(TEXT),capability_registry=load_default_capability_registry());self.assertEqual('exact',ir.status,ir.material_residuals)
        node,=ir.faces[0].nodes;self.assertEqual([],list(node.effects));self.assertEqual((TEXT,0,len(TEXT)),(node.text,node.span.start,node.span.end));self.assertEqual(['mode_1','mode_2','mode_3'],list(node.target_schema['modes']))
        self.assertTrue({MODAL,'trigger.event.normalized_public_action','trigger.subscription.fixed_multi_event'}<=set(node.capability_dependencies))
        self.assertIn(MODAL,fixed_modal_capability_dependencies(effects=node.effects,target_schema=node.target_schema,mechanics=node.mechanics))
        self.assertEqual((),fixed_modal_capability_dependencies(effects=node.effects,target_schema=node.target_schema,mechanics=(*node.mechanics,'unknown-wrapper')))
        broken=deepcopy(node.target_schema);broken['modes']['mode_3']['effects']=[{'op':'unknown'}]
        self.assertEqual((),fixed_modal_capability_dependencies(effects=node.effects,target_schema=broken,mechanics=node.mechanics))

    def test_verified_child_or_event_owner_withdrawal_rejects_the_complete_modal_trigger(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        original=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');decl=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json');known=set(discover_tests(ROOT).values())
        for cap in (MODAL,'trigger.event.normalized_public_action','zone.draw.library_to_hand'):
            raw=deepcopy(original);next(r for r in raw['capabilities'] if r['id']==cap).update(status='blocked',blockers=['independent branch/event authority withdrawn'])
            registry = build_verified_capability_registry(raw, declaration_source=decl, discovered_test_ids=known)
            self.assertNotEqual('exact',compile_oracle_card(query_record(TEXT),capability_registry=registry).status)
            self.assertEqual('exact',compile_oracle_card(replace(query_record('You gain 1 life.'),type_line='Sorcery'),capability_registry=registry).status)

    def test_missing_event_wrapper_mutant_is_killed(self):
        import quorune.rules.modal_capability_shapes as owner
        def witness():self.assertEqual('exact',compile_oracle_card(query_record(TEXT),capability_registry=load_default_capability_registry()).status)
        witness()
        with patch.object(owner,'FIXED_MODAL_WRAPPER_MECHANICS',owner.FIXED_MODAL_WRAPPER_MECHANICS-{'trigger-event-normalized-public-action'}),self.assertRaises(AssertionError):witness()


class ModalEventNativeTests(actions.InheritedNativeFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'modal-events.sqlite3'
        build_fixture_database([ROOT/'tests/fixtures/bound-effect-program-cards.json',ROOT/'tests/fixtures/modal-event-composition-cards.json'],path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry();cls.deck=DeckDefinition('Modal event composition',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',30)],['Isamaru, Hound of Konda'])

    def test_runtime_event_mode_and_child_requirements_survive_removed_coverage(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        session=self.session(603647090);checked=0
        for name,event_owner in (('Elder Gargaroth','trigger.event.normalized_public_action'),('Relic Bind','trigger.event.normalized_public_action'),('Radagast, Wizard of Wilds','trigger.event.normalized_spell_cast'),('Cosmogrand Zenith','trigger.event.normalized_spell_cast'),('Scaretiller','trigger.event.normalized_public_action')):
            source=self.add(session.engine,name)
            for program in session.engine.semantics.programs_for_oracle(source.oracle_id):
                if MODAL not in program.capability_dependencies:continue
                owners=[MODAL,event_owner]
                if name=='Elder Gargaroth':owners.append('zone.draw.library_to_hand')
                for cap in owners:
                    deps=tuple(c for c in program.capability_dependencies if c!=cap);changed=replace(program,coverage=[],capability_dependencies=deps,capability_closure=self.registry.closure(deps,profile='commander_review').to_dict())
                    result=bind_semantic_program_runtime(changed,capability_registry=self.registry,profile='commander_review');self.assertFalse(result['strict']);self.assertIn('capability:undeclared_runtime_dependency:'+cap,result['blockers']);checked+=1
        self.assertEqual(11,checked)

    def test_missing_runtime_event_inference_mutant_is_killed(self):
        with patch('quorune.rules.modal_node_capabilities.modal_event_runtime_dependencies',return_value=()),self.assertRaises(AssertionError):
            self.test_runtime_event_mode_and_child_requirements_survive_removed_coverage()

    def choose_mode(self,session,seat,mode,targets=()):
        self.until(session,lambda s:s.state.pending_decision is not None and s.state.pending_decision.kind=='semantic.target')
        command={'action_id':'choose','modes':[mode],'targets':list(targets)};before=authoritative_state_hash(session.state);foreign='D' if seat!='D' else 'C'
        self.assertFalse(session.act('pilot:'+foreign,command).ok);self.assertEqual(before,authoritative_state_hash(session.state));result=session.act('pilot:'+seat,command);self.assertTrue(result.ok,result.summary)
        self.assertEqual('priority',session.state.pending_decision.kind)

    def test_titan_shield_selects_current_creatures_without_targeting_and_replays(self):
        for choose_rhino in (False, True):
            with self.subTest(choose_rhino=choose_rhino):
                session = self.session(603647095 + choose_rhino)
                titan = self.add(session.engine, "Titan of Industry", zone="hand")
                shrouded = self.add(session.engine, "Grizzly Bears", ref="titan-shrouded-creature")
                foreign = self.add(session.engine, "Grizzly Bears", seat="B", ref="titan-foreign-creature")
                cloak = self.add(session.engine, "Alexi's Cloak", zone="hand")
                scenario.prepare_checkpoint(self, session, titan, mana={"C": 5, "G": 3, "U": 1})
                self.cast_for(session, "A", cloak, [shrouded.ref], reserve={"C": 4, "G": 3})
                self.resolve_top(session)

                self.cast_for(session, "A", titan)
                self.until(session, lambda current: current.state.pending_decision is not None
                           and current.state.pending_decision.kind == "semantic.target")
                before = authoritative_state_hash(session.state)
                only_shield = {"action_id": "choose", "modes": ["mode_4"], "targets": []}
                self.assertFalse(session.act("pilot:A", only_shield).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                result = session.act("pilot:A", {"action_id": "choose", "modes": ["mode_3", "mode_4"], "targets": []})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual([], session.state.stack[-1].targets)
                self.assertEqual("semantic.choice", self.resolve(session).kind)
                rhino, = (card for card in session.state.cards.values() if card.is_token and card.zone == "battlefield")
                ctx = session.packet("pilot:A", full=True)["decision"]["ctx"]
                self.assertEqual({titan.ref, shrouded.ref, rhino.ref}, {row["id"] for row in ctx["objects"]})
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", {"action_id": "choose", "objects": [foreign.ref]}).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                selected = rhino if choose_rhino else shrouded
                result = session.act("pilot:A", {"action_id": "choose", "objects": [selected.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(session))
                self.assertEqual(1, session.state.cards[selected.object_id].counters["shield"])
                self.replay(session, load=True)

    def test_actual_elder_modes_are_chosen_before_priority_and_survive_source_departure(self):
        for mode in ('mode_1','mode_3'):
            with self.subTest(mode=mode):
                session=self.session(603647001+len(mode));source=self.add(session.engine,'Elder Gargaroth',zone='hand');self.add(session.engine,'Fervor');bounce=self.add(session.engine,'Unsummon',seat='B',zone='hand');self.add(session.engine,'Island',seat='B')
                self.assert_closed(session,source);self.prepare(session,mana={'C':3,'G':2});self.checkpoint(session);self.cast(session,'A',source);self.settle(session);self.attack(session,[(source,'B')]);self.assertFalse(session.state.cards[source.object_id].tapped)
                hand=len(session.state.players['A'].zones['hand']);life=session.state.players['A'].life;self.choose_mode(session,'A',mode)
                item=next(i for i in session.state.stack if i.source_object_id==source.object_id);self.assertEqual([mode],list(item.modes))
                self.cast(session,'B',bounce,[source.ref]);self.resolve_top(session);session=self.replay(session,load=True);self.settle(session)
                tokens=[c for c in session.state.cards.values() if c.is_token and c.zone=='battlefield'];self.assertEqual(1 if mode=='mode_1' else 0,len(tokens));self.assertEqual(hand+1+(1 if mode=='mode_3' else 0),len(session.state.players['A'].zones['hand']));self.assertEqual(life,session.state.players['A'].life)
                if tokens:
                    token=tokens[0];self.assertEqual((3,3),tuple(session.engine._numeric_stat(token.object_id,k) for k in ('power','toughness')));self.assertNotIn(token.object_id,session.state.combat.attackers);self.assertFalse(any(token.object_id in ids for ids in session.state.combat.blockers.values()))
                self.replay(session,load=True)

    def test_actual_relic_bind_uses_aura_controller_and_only_the_selected_mode_target(self):
        for mode in ('mode_1','mode_2'):
            with self.subTest(mode=mode):
                session=self.session(603647010+len(mode));source=self.add(session.engine,'Relic Bind',zone='hand');artifact=self.add(session.engine,'Sol Ring',seat='B');creature=self.add(session.engine,'Grizzly Bears',seat='B');remove=self.add(session.engine,'Disenchant',seat='B',zone='hand');self.add(session.engine,'Plains',seat='B')
                self.assert_closed(session,source);self.prepare(session,mana={'C':2,'U':1});self.checkpoint(session);self.cast(session,'A',source,[artifact.ref]);self.settle(session);self.priority(session,'B')
                mana=next(a for a in session.packet('pilot:B',full=True)['decision']['ctx']['legal']['actions'] if a['id'].startswith('activate:'+artifact.ref+':'));result=session.act('pilot:B',{'action_id':mana['id'],'pay':'auto'});self.assertTrue(result.ok,result.summary)
                self.assertEqual('semantic.target',session.state.pending_decision.kind);before=authoritative_state_hash(session.state);self.assertFalse(session.act('pilot:A',{'action_id':'choose','modes':[mode],'targets':[creature.ref]}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
                self.choose_mode(session,'A',mode,['C']);life=session.state.players['C'].life
                if mode=='mode_1':self.cast(session,'B',remove,[source.ref]);self.resolve_top(session)
                session=self.replay(session,load=True);self.settle(session);self.assertEqual(life+(-1 if mode=='mode_1' else 1),session.state.players['C'].life);self.replay(session,load=True)

    def test_actual_radagast_uses_cast_mana_value_and_keeps_queued_bird_mode(self):
        session=self.session(603647020);source=self.add(session.engine,'Radagast, Wizard of Wilds');spell=self.add(session.engine,'Blaze',zone='hand');bounce=self.add(session.engine,'Unsummon',zone='hand');self.add(session.engine,'Island')
        self.assert_closed(session,source);self.prepare(session,mana={'C':4,'R':1});self.checkpoint(session);offered=self.action(session,'A',spell)
        result=session.act('pilot:A',{'action_id':offered['id'],'x':4,'targets':['B'],'pay':'auto'});self.assertTrue(result.ok,result.summary);self.choose_mode(session,'A','mode_2')
        self.cast(session,'A',bounce,[source.ref]);self.resolve_top(session);self.assertEqual('hand',session.state.cards[source.object_id].zone)
        session=self.replay(session,load=True);self.settle(session);tokens=[c for c in session.state.cards.values() if c.is_token and c.zone=='battlefield'];self.assertEqual(1,len(tokens));token=tokens[0]
        self.assertEqual((2,2),tuple(session.engine._numeric_stat(token.object_id,k) for k in ('power','toughness')));self.assertIn('flying',session.engine._combat_keywords(token));self.assertEqual(['U'],session.engine._effective_card_data(token)['colors']);self.assertEqual(36,session.state.players['B'].life);self.replay(session,load=True)

    def test_actual_zenith_counter_mode_resolves_before_the_second_creature_spell(self):
        session=self.session(603647030);source=self.add(session.engine,'Cosmogrand Zenith',zone='hand');body=self.add(session.engine,'Grizzly Bears',zone='hand');self.assert_closed(session,source)
        self.prepare(session,mana={'C':3,'W':1,'G':1});self.checkpoint(session);self.cast_for(session,'A',source,reserve={'C':1,'G':1});self.settle(session);self.assertEqual({},session.state.cards[source.object_id].counters)
        self.cast(session,'A',body);self.choose_mode(session,'A','mode_2');self.resolve_top(session)
        self.assertEqual('stack',session.state.cards[body.object_id].zone);self.assertEqual(1,session.state.cards[source.object_id].counters.get('+1/+1'));session=self.replay(session,load=True);self.settle(session)
        self.assertEqual({},session.state.cards[body.object_id].counters);self.assertFalse([c for c in session.state.cards.values() if c.is_token and c.zone=='battlefield']);self.replay(session,load=True)

    def test_actual_scaretiller_keeps_hand_entry_private_and_graveyard_mode_targeted(self):
        for mode in ('mode_1','mode_2'):
            with self.subTest(mode=mode):
                session=self.session(603647040+len(mode));source=self.add(session.engine,'Scaretiller');land=self.add(session.engine,'Mountain',zone='hand' if mode=='mode_1' else 'graveyard');wrong=self.add(session.engine,'Mountain',seat='B',zone='graveyard',ref='scare-foreign-land');tap=self.add(session.engine,'Twiddle',zone='hand');self.add(session.engine,'Island');self.assert_closed(session,source)
                self.prepare(session);self.checkpoint(session);self.cast(session,'A',tap,[source.ref]);self.assertEqual('semantic.choice',self.resolve(session).kind);result=session.act('pilot:A',{'action_id':'choose','choice':'tap'});self.assertTrue(result.ok,result.summary)
                if mode=='mode_2':
                    before=authoritative_state_hash(session.state);self.assertFalse(session.act('pilot:A',{'action_id':'choose','modes':[mode],'targets':[wrong.ref]}).ok);self.assertEqual(before,authoritative_state_hash(session.state))
                self.choose_mode(session,'A',mode,[land.ref] if mode=='mode_2' else []);plays=session.state.players['A'].land_plays_remaining;decision=self.resolve(session)
                if mode=='mode_1':
                    self.assertIsNotNone(decision);self.assertIsNone(session.packet('pilot:B',full=True)['decision']);result=session.act('pilot:A',{'action_id':'choose','card':land.ref});self.assertTrue(result.ok,result.summary)
                session=self.replay(session,load=True);self.settle(session);self.assertEqual('battlefield',session.state.cards[land.object_id].zone);self.assertTrue(session.state.cards[land.object_id].tapped);self.assertEqual(plays,session.state.players['A'].land_plays_remaining);self.assertEqual('graveyard',session.state.cards[wrong.object_id].zone);self.replay(session,load=True)

    def test_concord_modes_use_closed_branch_authority(self):
        from quorune.rules import capabilities
        from quorune.rules.special_node_shapes import special_node_capabilities

        original = self.db.lookup("Concord with the Kami", fuzzy=False)
        registry = self.registry
        ir = compile_oracle_card(original, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(("step.begin", "battlefield"), (node.event, node.active_zone))
        self.assertLessEqual(
            {
                MODAL, "trigger.effect.fixed_event", "trigger.placement.apnap",
                "counter.producer.fixed_effect", "state_query.permanent.any_counter",
                "resolution.effect.public_condition", "zone.draw.library_to_hand",
                "token.creation.fixed_definition",
            },
            set(node.capability_dependencies),
        )
        broken = deepcopy(node.target_schema)
        broken["modes"]["mode_2"]["effects"] = [{"op": "unknown"}]
        for effects, schema in ((node.effects, broken), (({"op": "draw", "count": 1},), node.target_schema)):
            with self.subTest(effects=effects, schema=schema is broken):
                self.assertEqual((), capabilities.capability_dependencies_for_node(
                    effects=effects, target_schema=schema, mechanic_ids=node.mechanics,
                ))

        resolve = capabilities.capability_dependencies_for_node
        def condition_first(*, effects, target_schema, mechanic_ids, cost_schema=None):
            owned = special_node_capabilities(
                effects=effects, target_schema=target_schema, mechanics=set(mechanic_ids), cost_schema=cost_schema,
            )
            if owned is not None:
                return owned
            return resolve(effects=effects, target_schema=target_schema, mechanic_ids=mechanic_ids, cost_schema=cost_schema)

        with patch("quorune.compiler.dependency_gate.capability_dependencies_for_node", side_effect=condition_first):
            mutated = compile_oracle_card(original, capability_registry=registry, capability_profile="commander_review")
        self.assertNotEqual("exact", mutated.status)

    def _concord_tokens(self, session):
        return [card for card in session.state.cards.values()
                if card.is_token and card.printed_name == "Spirit Token" and card.zone == "battlefield"]

    def _await_end_step_modal_choice(self, session):
        self.until(session, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "semantic.target")
        self.assertEqual("end_step", session.state.step)
        self.assertEqual(["pilot:A"], session.pending_principals())
        self.assertIsNone(session.packet("pilot:B", full=True)["decision"])

    def test_actual_concord_checks_attachment_conditions_only_when_resolving(self):
        cases = (("Alexi's Cloak", ("Island", "Generic Bound Plains"), 1, 0),
                 ("Magnetic Theft", ("Mountain",), 0, 1))
        for i, (response, lands, draws, tokens) in enumerate(cases):
            with self.subTest(response=response):
                session = self.session(9360110 + i)
                concord = self.add(session.engine, "Concord with the Kami")
                creature = self.add(session.engine, "Grizzly Bears")
                equipment = self.add(session.engine, "Bonesplitter")
                spell = self.add(session.engine, response, zone="hand")
                private = self.add(session.engine, "Generic Bound Growth", seat="D", zone="hand", ref="concord-secret")
                for index, name in enumerate(lands):
                    self.add(session.engine, name, ref=f"concord-response-land-{index}")
                for original in (concord, spell):
                    self.assert_closed(session, original)
                scenario.prepare_checkpoint(self, session)
                self._await_end_step_modal_choice(session)
                before = authoritative_state_hash(session.state)
                command = {"action_id": "choose", "modes": ["mode_2", "mode_3"], "targets": []}
                self.assertFalse(session.act("pilot:B", command).ok)
                rejected = session.act("pilot:A", {"action_id": "choose", "modes": ["mode_1"], "targets": [creature.ref]})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                selected = scenario.accepted_action(self, session.act, "pilot:A", command)
                if response == "Alexi's Cloak":
                    self.cast(session, "A", spell, [creature.ref])
                else:
                    offered = self.action(session, "A", spell)
                    sent = session.act("pilot:A", {"action_id": offered["id"], "pay": "auto",
                        "targets": {"target_0": [equipment.ref], "target_1": [creature.ref]}})
                    self.assertTrue(sent.ok, sent.summary)
                self.resolve_top(session)
                hand = len(session.state.players["A"].zones["hand"])
                self.assertIsNone(self.resolve(session))
                self.assertEqual(hand + draws, len(session.state.players["A"].zones["hand"]))
                created = self._concord_tokens(session)
                self.assertEqual(tokens, len(created))
                self.assertTrue(all(card.controller == "A" for card in created))
                for viewer in "ABC":
                    self.assertNotIn(private.ref, json.dumps(session.packet("pilot:" + viewer, full=True)))
                self.replay(session, load=True)

    def test_actual_concord_uses_the_single_selected_target_for_the_whole_trigger(self):
        from quorune.attachments import attach_objects

        for stale in (False, True):
            with self.subTest(stale=stale):
                session = self.session(9360120 + stale)
                concord = self.add(session.engine, "Concord with the Kami")
                target = self.add(session.engine, "Grizzly Bears", seat="C", ref="concord-counters")
                target.counters["charge"] = 1
                bearer = self.add(session.engine, "Grizzly Bears", ref="concord-bearer")
                equipment = self.add(session.engine, "Bonesplitter")
                cloak = self.add(session.engine, "Alexi's Cloak")
                bounce = self.add(session.engine, "Unsummon", seat="B", zone="hand")
                self.add(session.engine, "Island", seat="B")
                for attachment in (equipment, cloak):
                    attach_objects(session.state.cards, attachment, bearer,
                                   source_timestamp=attachment.zone_timestamp, players=session.state.players)
                scenario.prepare_checkpoint(self, session, concord)
                self._await_end_step_modal_choice(session)
                result = session.act("pilot:A", {"action_id": "choose", "modes": ["mode_1", "mode_2", "mode_3"],
                                                "targets": [target.ref]})
                self.assertTrue(result.ok, result.summary)
                if stale:
                    self.cast(session, "B", bounce, [target.ref])
                    self.resolve_top(session)
                    self.assertEqual("hand", session.state.cards[target.object_id].zone)
                session = self.replay(session, load=True)
                hand = len(session.state.players["A"].zones["hand"])
                self.assertIsNone(self.resolve(session))
                self.assertEqual(hand + (0 if stale else 1), len(session.state.players["A"].zones["hand"]))
                self.assertEqual(0 if stale else 1, len(self._concord_tokens(session)))
                self.assertEqual(0 if stale else 1, session.state.cards[target.object_id].counters.get("+1/+1", 0))
                self.replay(session, load=True)

    def test_actual_sylvan_scavenging_uses_power_at_resolution(self):
        for response in (False, True):
            with self.subTest(response=response):
                session = self.session(9360130 + response)
                scavenging = self.add(session.engine, "Sylvan Scavenging")
                bear = self.add(session.engine, "Grizzly Bears")
                growth = self.add(session.engine, "Giant Growth", zone="hand")
                self.add(session.engine, "Forest")
                scenario.prepare_checkpoint(self, session, scavenging)
                self._await_end_step_modal_choice(session)
                self.assertEqual(2, session.engine._numeric_stat(bear.object_id, "power"))
                before = authoritative_state_hash(session.state)
                rejected = session.act("pilot:A", {"action_id": "choose",
                    "modes": ["mode_1", "mode_2"], "targets": [bear.ref]})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = session.act("pilot:A", {"action_id": "choose", "modes": ["mode_2"], "targets": []})
                self.assertTrue(accepted.ok, accepted.summary)
                if response:
                    self.cast(session, "A", growth, [bear.ref])
                    self.resolve_top(session)
                    self.assertEqual(5, session.engine._numeric_stat(bear.object_id, "power"))
                session = self.replay(session, load=True)
                self.assertIsNone(self.resolve(session))
                tokens = [card for card in session.state.cards.values()
                    if card.zone == "battlefield" and card.is_token and card.printed_name == "Raccoon Token"]
                self.assertEqual(int(response), len(tokens))
                for token in tokens:
                    self.assertEqual("A", token.controller)
                    self.assertEqual((3, 3), tuple(session.engine._numeric_stat(token.object_id, field)
                                                  for field in ("power", "toughness")))
                self.replay(session, load=True)

class GlissaCombatModesTests(actions.InheritedNativeFixture, unittest.TestCase):
    choose_mode = ModalEventNativeTests.choose_mode

    setUpClass = native_fixture.native_database_setup(
        filename='glissa-combat-counter-modes.sqlite3',
        sources=('combat-damage-modal-counter-removal-cards.json',),
        deck_name='Glissa combat choices',
    )

    def position(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Glissa Sunslayer")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.assertTrue({"first strike", "deathtouch"}.issubset(game.engine._combat_keywords(source)))
        return game, source

    def ready_attack(self, game, source):
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(source, "B")])

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def test_glissa_counter_mode_chooses_mixed_existing_amounts_then_commits_one_batch_or_zero(self):
        game, source = self.position(103007001)
        target = self.add(game.engine, "Sol Ring", seat="B")
        target.counters.update({"charge": 2, "oil": 1, "shield": 2})
        original = dict(target.counters)
        hidden = self.add(game.engine, "Fog", seat="D", zone="hand", ref="glissa-private-fog")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self.assert_closed(game, bounce)
        self.ready_attack(game, source)
        self.choose_mode(game, "A", "mode_3", [target.ref])
        self.assertEqual(37, game.state.players["B"].life)
        ability, = (item for item in game.state.stack if item.source_object_id == source.object_id)
        self.assertEqual((["mode_3"], [target.ref]), (ability.modes, ability.targets))
        self.assertEqual(("damage.dealt", True, 3),
                         (ability.context["event"], ability.context["combat"], ability.context["amount"]))
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, list(pending.actors)))
        context = game.packet("pilot:A", full=True)["decision"]["ctx"]
        action, = context["legal_actions"]
        schema = action["choice_schema"]
        self.assertEqual(("counter_amounts", "quantity_map", 3),
                         (schema["field"], schema["shape"], schema["maximum_total"]))
        self.assertEqual(set(original), set(schema["legal_refs"]))
        rendered = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["form"]
        amounts, = rendered["fields"]
        self.assertEqual(original, {entry["value"]: entry["maximum"] for entry in amounts["options"]})
        self.assertNotIn(hidden.ref, json.dumps(context))
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.assertEqual(original, game.state.cards[target.object_id].counters)
        selection = {"action_id": "choose", "counter_amounts": {"charge": 1, "shield": 2}}
        self.reject(game, "B", selection)
        for invalid in ({"charge": 3}, {"charge": 2, "shield": 2}, {"loyalty": 1}, {"charge": True}):
            self.reject(game, "A", {**selection, "counter_amounts": invalid})
        decline = self.replay(game, load=True)
        applied = scenario.accepted_action(self, game.act, "pilot:A", selection)
        self.assertEqual({"charge": 1, "oil": 1}, game.state.cards[target.object_id].counters)
        removal, = (row for row in game.state.events if row.code == "permanent.counters_removed")
        self.assertEqual({"charge": 1, "shield": 2}, removal.details["removed"])
        self.assertEqual(3, removal.details["total_removed"])
        zero = scenario.accepted_action(self, decline.act, "pilot:A", {**selection, "counter_amounts": {}})
        self.assertEqual(original, decline.state.cards[target.object_id].counters)
        self.assertFalse(any(row.code == "permanent.counters_removed" for row in decline.state.events))
        self.replay(game, load=True)
        self.replay(decline, load=True)

    def test_glissa_draw_and_destroy_modes_keep_their_independent_results_and_targets(self):
        for index, mode in enumerate(("mode_1", "mode_2")):
            with self.subTest(mode=mode):
                game, source = self.position(103007010 + index)
                enchantment = self.add(game.engine, "Fervor", seat="B")
                artifact = self.add(game.engine, "Sol Ring", seat="B")
                self.ready_attack(game, source)
                self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
                self.reject(game, "A", {"action_id": "choose", "modes": [mode], "targets": [artifact.ref]})
                hand = len(game.state.players["A"].zones["hand"])
                self.choose_mode(game, "A", mode, [enchantment.ref] if index else [])
                self.assertIsNone(self.resolve(game))
                self.assertEqual((40 if index else 39, hand if index else hand + 1),
                                 (game.state.players["A"].life, len(game.state.players["A"].zones["hand"])))
                self.assertEqual("graveyard" if index else "battlefield", game.state.cards[enchantment.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[artifact.object_id].zone)
                self.replay(game, load=True)

    def test_glissa_an_illegal_counter_mode_permanent_yields_no_quantity_choice(self):
        game, source = self.position(103007020)
        target = self.add(game.engine, "Sol Ring", seat="B")
        target.counters["charge"] = 2
        remove = self.add(game.engine, "Disperse", seat="B", zone="hand")
        for i in range(2):
            self.add(game.engine, "Island", seat="B", ref=f"glissa-removal-island-{i}")
        self.assert_closed(game, remove)
        self.ready_attack(game, source)
        self.choose_mode(game, "A", "mode_3", [target.ref])
        self.cast_for(game, "B", remove, [target.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(row.code == "permanent.counters_removed" for row in game.state.events))
        self.replay(game, load=True)

    def test_glissa_noncombat_and_fully_prevented_combat_do_not_offer_modes(self):
        game, source = self.position(103007030)
        ignition = self.add(game.engine, "Chandra's Ignition", zone="hand")
        fog = self.add(game.engine, "Fog", seat="B", zone="hand")
        self.add(game.engine, "Forest", seat="B")
        for card in (ignition, fog):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "R": 2})
        self.cast_for(game, "A", ignition, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 37, 37, 37], [game.state.players[p].life for p in "ABCD"])
        self.assertEqual(0, self.trigger_count(game, source))
        self.attack(game, [(source, "B")])
        self.cast_for(game, "B", fog)
        self.resolve_top(game)
        self.until(game, lambda current: current.state.step == "combat_damage"
                   and current.state.pending_decision.kind == "priority")
        self.assertEqual(37, game.state.players["B"].life)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_glissa_requires_its_exact_capped_branch_and_positive_combat_context(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.chosen_counter_removal_model import CHOSEN_COUNTER_QUANTITIES_CAPABILITY

        game, source = self.position(103007040)
        program, = (row for row in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if CHOSEN_COUNTER_QUANTITIES_CAPABILITY in row.capability_dependencies)
        broken = deepcopy(program.target_schema)
        broken["modes"]["mode_3"]["effects"][0]["maximum"] = 4
        deps = [cap for cap in program.capability_dependencies if cap != CHOSEN_COUNTER_QUANTITIES_CAPABILITY]
        for mutation in (
            replace(program, target_schema=broken),
            replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile="commander_review").to_dict()),
            replace(program, event_condition={"field": "combat", "op": "truthy", "value": True}),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                mutation, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        original = self.db.lookup(source.printed_name)
        altered = replace(original, oracle_text=original.oracle_text.replace("up to three counters", "up to four counters"))
        self.assertTrue(compile_oracle_card(altered, capability_registry=self.registry).material_residuals)


class PlayerAttackModeTests(actions.InheritedNativeFixture, unittest.TestCase):
    """CR 508.3a, 603.3c and 603.4. The player and attacker are fixed, the other attackers can change."""

    oracle_id = "76c43ac8-a878-4239-b0e3-f0254ef63e50"
    setUpClass = native_fixture.native_database_setup(
        filename="player-attack-modes.sqlite3", deck_name="Untargeted player attack modes",
        land="Generic Bound Plains",
        sources=("bound-effect-program-cards.json", "modal-event-composition-cards.json",
                 "qualified-attack-batch-cards.json", "attacking-token-result-cards.json",
                 "activation-restriction-material-cards.json", "combat-removal-cards.json",
                 "combat-damage-modal-counter-removal-cards.json"),
    )

    def position(self, seed, *, controller="A"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        # Leave room for two draws without forcing a cleanup discard before the expiry checks.
        for oid in list(game.state.players["A"].zones["hand"])[5:]:
            game.engine.move_card(oid, "library", log=False)
        jin = self.add(game.engine, "Jin Sakai, Ghost of Tsushima", ref="jin", seat=controller)
        jin.acquired_control_turn_count = -1
        self.assertEqual(self.oracle_id, jin.oracle_id)
        self.assert_closed(game, jin)
        return game, jin

    def ready_creature(self, game, ref, name="Grizzly Bears"):
        creature = self.add(game.engine, name, ref=ref)
        creature.acquired_control_turn_count = -1
        return creature

    def announce(self, game, mode):
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        view = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(["mode_1", "mode_2"], view["target_schema"]["legal_modes"])
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "modes": [mode], "targets": []})

    def unblockable(self, game):
        from quorune.rules.temporary_declaration_restrictions import current_declaration_restrictions

        return {rule.source.ref for rule in current_declaration_restrictions(game.engine)
                if rule.template.template_id == "intrinsic-unblockable-v1"}

    def has_double_strike(self, game, card):
        return "double strike" in game.engine._combat_keywords(game.state.cards[card.object_id])

    def test_exact_source_binds_damage_draw_and_both_untargeted_attack_modes(self):
        from quorune.compiler.modal_program_closure import is_closed_fixed_modal_program

        game, jin = self.position(508603401)
        card = self.db.by_oracle_id(self.oracle_id)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        draw, attack = ir.faces[0].nodes
        first, second = card.oracle_text.split("\n", 1)
        self.assertEqual((first, second), (draw.text, attack.text))
        self.assertEqual((len(first) + 1, len(card.oracle_text)), (attack.span.start, attack.span.end))
        # The source-scoped subscription receives the normalized damage.dealt occurrence.
        self.assertEqual(("damage.dealt.self", "creature.attacks"), (draw.event, attack.event))
        self.assertEqual({"all": [
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
            {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
        ]}, draw.event_condition)
        self.assertEqual([{"op": "draw", "count": 1, "player": "$controller", "private": True}], list(draw.effects))
        programs = {p.event: p for p in game.engine.semantics.programs_for_oracle(jin.oracle_id)}
        self.assertEqual({"damage.dealt.self", "creature.attacks"}, set(programs))
        self.assertEqual(draw.event_condition, programs["damage.dealt.self"].event_condition)
        trigger = programs["creature.attacks"]
        self.assertTrue(is_closed_fixed_modal_program(trigger))
        self.assertIn("intervening_condition", trigger.coverage)
        self.assertNotIn("one_or_more_event_batch", trigger.coverage)
        self.assertTrue({MODAL, "resolution.event_object.fixed_result", "resolution.event_object.attack_characteristics",
                         "trigger.condition.fixed_public_state", "trigger.event.qualified_attack_singular",
                         "combat.damage.participation.strike_steps", "combat.declaration.typed_components",
                         "continuous.resolution.declaration_rules_until_end_of_turn"} <= set(trigger.capability_dependencies))
        schema = trigger.target_schema
        self.assertEqual((1, 1, 1), (schema["mode_count"], schema["min_modes"], schema["max_modes"]))
        self.assertEqual(["mode_1", "mode_2"], list(schema["modes"]))
        strike, ghost = schema["modes"].values()
        self.assertFalse(strike["groups"] or ghost["groups"])
        self.assertEqual(["Double Strike"], strike["effects"][0]["keywords"])
        self.assertEqual("unblockable", ghost["effects"][0]["restriction"])
        for branch in (strike, ghost):
            effect, = branch["effects"]
            self.assertEqual("$event.permanent_object", effect["card"])

    def test_changed_attack_condition_or_branch_fails_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.modal_program_closure import is_closed_fixed_modal_program

        game, jin = self.position(508603402)
        card = self.db.by_oracle_id(jin.oracle_id)
        neighbors = (("attacks a player", "attacks a planeswalker"),
                     ("no other creatures", "no other creatures you control"),
                     ("It gains double strike", "Target creature gains double strike"),
                     ("can't be blocked this turn", "can't be blocked this combat"))
        exercised = set()
        for text, replacement in neighbors:
            variant = replace(card, oracle_text=card.oracle_text.replace(text, replacement))
            self.assertNotEqual(card.oracle_text, variant.oracle_text)
            self.assertTrue(compile_oracle_card(variant, capability_registry=self.registry).material_residuals)
            exercised.add(text)
        program, = (p for p in game.engine.semantics.programs_for_oracle(jin.oracle_id) if p.event == "creature.attacks")
        broken = deepcopy(program.target_schema)
        broken["modes"]["mode_2"]["effects"][0]["card"] = "$source.zone_object"
        strike = deepcopy(program.target_schema)
        strike["modes"]["mode_1"]["effects"][0]["keywords"] = ["First Strike"]
        variants = {
            "ghost": replace(program, target_schema=broken),
            "standoff": replace(program, target_schema=strike),
            "scope": replace(program, event_condition={"field": "attacking_alone", "op": "truthy", "value": True}),
            "recheck": replace(program, coverage=[c for c in program.coverage if c != "intervening_condition"]),
            "batch": replace(program, coverage=[*program.coverage, "one_or_more_event_batch"]),
        }
        for owner in (MODAL, "trigger.condition.fixed_public_state", "combat.damage.participation.strike_steps",
                      "continuous.resolution.declaration_rules_until_end_of_turn"):
            deps = [cap for cap in program.capability_dependencies if cap != owner]
            variants[owner] = replace(program, capability_dependencies=deps,
                                      capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        for case, mutation in variants.items():
            self.assertFalse(is_closed_fixed_modal_program(mutation), case)
            binding = bind_semantic_program_runtime(mutation, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], case)
            exercised.add(case)
        self.assertEqual({
            "attacks a player", "no other creatures", "It gains double strike", "can't be blocked this turn",
            "ghost", "standoff", "scope", "recheck", "batch", MODAL, "trigger.condition.fixed_public_state",
            "combat.damage.participation.strike_steps", "continuous.resolution.declaration_rules_until_end_of_turn",
        }, exercised)

    def test_split_defenders_choose_independently_before_priority_and_replay(self):
        from quorune.event_counter_reference import EVENT_COUNTER_CONTEXT

        game, jin = self.position(508603403)
        bear = self.ready_creature(game, "other-attacker")
        cloak = self.add(game.engine, "Alexi's Cloak", zone="hand")
        scenario.prepare_checkpoint(self, game, cloak, mana={"U": 1, "C": 1})
        self.cast_for(game, "A", cloak, [bear.ref])
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(jin, "B"), (bear, "C")])
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        attempts = {
            "foreign": ("B", ["mode_1"], []), "empty": ("A", [], []),
            "duplicate": ("A", ["mode_1", "mode_1"], []), "multiple": ("A", ["mode_1", "mode_2"], []),
            "unknown": ("A", ["mode_3"], []), "target": ("A", ["mode_2"], [jin.ref]),
        }
        rejected = set()
        for case, (principal, modes, targets) in attempts.items():
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:" + principal, {"action_id": "choose", "modes": modes, "targets": targets},
            )
            rejected.add(case)
        self.assertEqual({"foreign", "empty", "duplicate", "multiple", "unknown", "target"}, rejected)
        announced = {}
        for _ in range(2):
            self.assertEqual("semantic.target", game.state.pending_decision.kind)
            ref = game.state.pending_decision.payload_by_actor["A"]["stack"]
            trigger, = (item for item in game.state.stack if item.ref == ref)
            attacker = trigger.context["card"]
            announced[attacker] = "mode_1" if attacker == jin.ref else "mode_2"
            self.announce(game, announced[attacker])
        self.assertEqual({jin.ref: "mode_1", bear.ref: "mode_2"}, announced)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.assertEqual(2, self.trigger_count(game, jin))
        self.assertFalse(self.has_double_strike(game, jin))
        self.assertFalse(self.unblockable(game))
        game = self.replay(game, load=True)
        for item in game.state.stack:
            card, defender = (jin, "B") if item.context["card"] == jin.ref else (bear, "C")
            self.assertEqual((defender, [announced[card.ref]], []), (item.context["defender"], item.modes, item.targets))
            self.assertEqual({"reference": card.ref, "logical_object_id": card.logical_object_id},
                             item.context[EVENT_COUNTER_CONTEXT])
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self.has_double_strike(game, jin))
        self.assertFalse(self.has_double_strike(game, bear))
        self.assertEqual({bear.ref}, self.unblockable(game))
        self.replay(game, load=True)

    def test_same_player_other_controller_and_permanent_attacks_do_not_qualify(self):
        from quorune.attack_recipient_model import AttackRecipient, AttackRecipientKind
        from quorune.attack_transition_model import (
            AttackTransitionAssignment, AttackTransitionEvent, AttackTransitionParticipant,
        )
        from quorune.rules.team_combat import TeamCombat
        from quorune.trigger_discovery import semantic_event_condition_matches

        game, jin = self.position(508603404)
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        battle = self.add(game.engine, "Invasion of Zendikar")
        battle.battle_protector = "B"
        battle.counters["defense"] = 3
        bodies = [self.ready_creature(game, f"attacker-{number}") for number in range(5)]
        scenario.prepare_checkpoint(self, game)
        self.attack(game, list(zip(bodies, ("B", "B", walker.ref, battle.ref, "C"))))
        self.announce(game, "mode_1")
        self.assertEqual("priority", game.state.pending_decision.kind)
        item, = game.state.stack
        self.assertEqual(("C", bodies[4].ref), (item.context["defender"], item.context["card"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([False, False, False, False, True], [self.has_double_strike(game, card) for card in bodies])
        self.replay(game, load=True)

        # In shared combat a teammate's creature counts as another attacker of B.
        program, = (p for p in game.engine.semantics.programs_for_oracle(jin.oracle_id) if p.event == "creature.attacks")
        match = {}
        for teammate_defender in ("B", "D"):
            transition = AttackTransitionEvent.create(
                turn_sequence=game.state.turn_sequence, priority_epoch=1, active_player="A",
                shared_combat=TeamCombat(("A", "C"), ("B", "D"), True),
                participants=(AttackTransitionParticipant("first", "first@1", "first", "A", True),
                              AttackTransitionParticipant("second", "second@1", "second", "C", True)),
                assignments=(AttackTransitionAssignment("first", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
                             AttackTransitionAssignment("second", AttackRecipient(
                                 AttackRecipientKind.PLAYER, teammate_defender, teammate_defender))),
            )
            context = {"card": "first", "controller": "A", "defender": "B", "defending_player": "B",
                       "attack_transition": transition.to_dict(), "event_id": transition.transition_id}
            match[teammate_defender] = semantic_event_condition_matches(
                game.engine, program.event_condition, source=game.state.cards[jin.object_id], context=context,
            )
        self.assertEqual({"B": False, "D": True}, match)

        enemy, observer = self.position(508603405, controller="B")
        attacker = self.ready_creature(enemy, "opposing-creature")
        scenario.prepare_checkpoint(self, enemy)
        self.attack(enemy, [(attacker, "C")])
        self.assertEqual("priority", enemy.state.pending_decision.kind)
        self.assertEqual(0, self.trigger_count(enemy, observer))
        self.replay(enemy, load=True)

    def test_added_attacker_rechecks_only_the_original_player(self):
        exercised = set()
        for index, defender in enumerate(("B", "C")):
            game, jin = self.position(508603406 + index)
            attacker = self.ready_creature(game, "soldier-maker", "Skyknight Vanguard")
            scenario.prepare_checkpoint(self, game, attacker)
            self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "attack", "attackers": {attacker.ref: "B"}})
            self.assertEqual("trigger.order", game.state.pending_decision.kind)
            refs = {item.get("source_object_id"): item.ref
                    for batch in game.state.pending_trigger_batches for item in batch.items}
            self.assertEqual({jin.object_id, attacker.object_id}, set(refs))
            scenario.accepted_action(self, game.act, "pilot:A",
                                     {"action_id": "order", "triggers": [refs[jin.object_id], refs[attacker.object_id]]})
            self.announce(game, "mode_1")
            self.assertEqual(attacker.object_id, game.state.stack[-1].source_object_id)
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            action, = game.state.pending_decision.payload_by_actor["A"]["legal_actions"]
            token_ref, = action["choice_schema"]["legal_refs"]
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "attacking": {token_ref: defender}})
            token, = (c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield")
            self.assertEqual(defender, token.attacking)
            self.assertEqual(1, self.trigger_count(game, jin))
            game = self.replay(game, load=True)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(defender != "B", self.has_double_strike(game, attacker))
            self.assertFalse(self.has_double_strike(game, token))
            removed = [event.details["stack"] for event in game.state.events
                       if event.code == "stack.trigger.removed" and event.details.get("reason") == "intervening_condition_false"]
            self.assertEqual([refs[jin.object_id]] if defender == "B" else [], removed)
            self.replay(game, load=True)
            exercised.add(defender)
        self.assertEqual({"B", "C"}, exercised)

    def test_source_departure_and_blink_preserve_the_declared_incarnation(self):
        from quorune.event_counter_reference import EVENT_COUNTER_CONTEXT
        from quorune.rules.attack_batches import sole_player_attack_recheck

        exercised = set()
        for index, (response, mode) in enumerate((("Unsummon", "mode_1"), ("Unsummon", "mode_2"),
                                                  ("Cloudshift", "mode_1"), ("Cloudshift", "mode_2"))):
            game, jin = self.position(508603408 + index)
            bear = self.ready_creature(game, "declared-attacker")
            blink = response == "Cloudshift"
            seat = "A" if blink else "B"
            spell = self.add(game.engine, response, seat=seat, zone="hand")
            self.add(game.engine, "Generic Bound Plains" if blink else "Island", seat=seat)
            scenario.prepare_checkpoint(self, game, spell)
            self.attack(game, [(bear, "B")])
            self.announce(game, mode)
            item, = game.state.stack
            original = bear.logical_object_id
            self.assertEqual({"reference": bear.ref, "logical_object_id": original}, item.context[EVENT_COUNTER_CONTEXT])
            self.assertTrue(sole_player_attack_recheck(game.engine, item.context))
            for changed in ({"defender": "D"}, {"card": jin.ref}, {"event_id": "stale"},
                            {EVENT_COUNTER_CONTEXT: {"reference": bear.ref, "logical_object_id": jin.logical_object_id}}):
                with self.assertRaises(ValueError):
                    sole_player_attack_recheck(game.engine, {**item.context, **changed})
            self.cast(game, seat, spell, [bear.ref if blink else jin.ref])
            self.resolve_top(game)
            game = self.replay(game, load=True)
            self.assertEqual(blink, original != game.state.cards[bear.object_id].logical_object_id)
            self.assertEqual("battlefield" if blink else "hand", game.state.cards[jin.object_id].zone)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(not blink and mode == "mode_1", self.has_double_strike(game, bear))
            self.assertEqual({bear.ref} if not blink and mode == "mode_2" else set(), self.unblockable(game))
            self.replay(game, load=True)
            exercised.add((response, mode))
        self.assertEqual({("Cloudshift", "mode_1"), ("Cloudshift", "mode_2"),
                          ("Unsummon", "mode_1"), ("Unsummon", "mode_2")}, exercised)

    def test_leaving_combat_does_not_change_the_untargeted_recipient(self):
        game, jin = self.position(508603412)
        attacker = self.ready_creature(game, "withdrawn")
        remove = self.add(game.engine, "Reconnaissance")
        scenario.prepare_checkpoint(self, game, remove)
        self.attack(game, [(attacker, "B")])
        self.announce(game, "mode_1")
        self.priority(game, "A")
        offer, = (action for action in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                  if action["id"].startswith(f"activate:{remove.ref}:") and action.get("target_schema"))
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": offer["id"], "targets": [attacker.ref], "pay": "auto"})
        self.resolve_top(game)
        self.assertIsNone(game.state.cards[attacker.object_id].attacking)
        self.assertFalse(self.has_double_strike(game, attacker))
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self.has_double_strike(game, attacker))
        self.assertFalse(self.has_double_strike(game, jin))
        self.replay(game, load=True)

    def test_double_strike_draws_privately_per_combat_hit_and_expires(self):
        game, jin = self.position(508603413)
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(jin, "B")])
        self.announce(game, "mode_1")
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self.has_double_strike(game, jin))
        old_hand = set(game.state.players["A"].zones["hand"])
        hits = []
        for remaining in (38, 36):
            self.until(game, lambda current: bool(current.state.stack))
            draw, = game.state.stack
            self.assertEqual((jin.object_id, "damage.dealt", True, "player"),
                             (draw.source_object_id, draw.context["event"], draw.context["combat"], draw.context["target_kind"]))
            self.assertEqual(remaining, game.state.players["B"].life)
            self.assertEqual(old_hand, set(game.state.players["A"].zones["hand"]))
            self.assertIsNone(self.resolve(game))
            current_hand = set(game.state.players["A"].zones["hand"])
            drawn, = current_hand - old_hand
            self.assertEqual(old_hand | {drawn}, current_hand)
            ref = json.dumps(game.state.cards[drawn].ref)
            self.assertIn(ref, json.dumps(game.packet("pilot:A", full=True)))
            for seat in "BCD":
                self.assertNotIn(ref, json.dumps(game.packet("pilot:" + seat, full=True)))
            hits.append((remaining, draw.ref))
            old_hand = current_hand
            game = self.replay(game, load=True)
        self.assertEqual([38, 36], [life for life, _ in hits])
        self.assertNotEqual(hits[0][1], hits[1][1])
        self.until(game, lambda current: current.state.step == "end_step")
        self.assertTrue(self.has_double_strike(game, jin))
        self.until(game, lambda current: current.state.active_player == "B")
        self.assertFalse(self.has_double_strike(game, jin))
        self.replay(game, load=True)

    def test_ghost_forbids_blocking_only_that_attacker_until_cleanup(self):
        game, jin = self.position(508603414)
        bear = self.ready_creature(game, "ghost")
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="guard")
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(bear, "B"), (jin, walker.ref)])
        self.announce(game, "mode_2")
        self.assertIsNone(self.resolve(game))
        self.assertEqual({bear.ref}, self.unblockable(game))
        self.assertFalse(self.has_double_strike(game, bear))
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.blockers")
        blocks = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertIn(jin.ref, blocks[blocker.ref])
        self.assertNotIn(bear.ref, blocks[blocker.ref])
        assert_rejected_action_preserves_state_hash(self, game, "pilot:B",
                                                    {"action_id": "block", "blocks": {blocker.ref: bear.ref}})
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {blocker.ref: jin.ref}})
        self.until(game, lambda current: current.state.step == "end_step")
        self.assertEqual(38, game.state.players["B"].life)
        self.assertEqual({bear.ref}, self.unblockable(game))
        self.until(game, lambda current: current.state.active_player == "B")
        self.assertFalse(self.unblockable(game))
        self.replay(game, load=True)

    def test_noncombat_and_other_creature_damage_do_not_draw(self):
        game, jin = self.position(508603415)
        ignition = self.add(game.engine, "Chandra's Ignition", zone="hand")
        fog = self.add(game.engine, "Fog", seat="B", zone="hand")
        self.add(game.engine, "Forest", seat="B")
        scenario.prepare_checkpoint(self, game, ignition, fog, mana={"C": 3, "R": 2})
        before = len(game.state.players["A"].zones["hand"])
        self.cast_for(game, "A", ignition, [jin.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([38, 38, 38], [game.state.players[s].life for s in "BCD"])
        self.assertEqual(before - 1, len(game.state.players["A"].zones["hand"]))
        self.attack(game, [(jin, "B")])
        self.announce(game, "mode_1")
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "B", fog)
        self.resolve_top(game)
        self.until(game, lambda current: current.state.step == "end_combat")
        self.assertEqual(38, game.state.players["B"].life)
        self.assertEqual(before - 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

        other, jin = self.position(508603416)
        bear = self.ready_creature(other, "other-dealer")
        walker = self.add(other.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        scenario.prepare_checkpoint(self, other)
        hand = list(other.state.players["A"].zones["hand"])
        self.attack(other, [(bear, "B"), (jin, walker.ref)])
        self.announce(other, "mode_2")
        self.until(other, lambda current: current.state.step == "end_combat")
        self.assertEqual(38, other.state.players["B"].life)
        self.assertEqual(1, other.state.cards[walker.object_id].counters["loyalty"])
        self.assertEqual(hand, other.state.players["A"].zones["hand"])
        self.replay(other, load=True)
