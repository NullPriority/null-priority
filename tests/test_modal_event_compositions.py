"""CR603.3c: typed modal event wrappers retain independent branch ownership."""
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

MODAL='choice.modal.fixed_nonrepeating'
TEXT='Whenever this creature attacks or blocks, choose one —\n• Create a 3/3 green Beast creature token.\n• You gain 3 life.\n• Draw a card.'


class NestedRuleCompositionTests(actions.InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "nested-cards.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/nested-rule-activation-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Nested rules", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def entry(self, game, name, mana, modes, targets):
        source = self.add(game.engine, name, zone="hand", ref="modal-creature")
        self.assert_closed(game, source)
        self.prepare(game, mana=mana)
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.assertEqual("semantic.target", self.resolve(game).kind)
        command = {"action_id": "choose", "modes": modes, "targets": targets}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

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
        accepted = game.act("pilot:C", {"action_id": "choose", "cards": refs})
        self.assertTrue(accepted.ok, accepted.summary)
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
        self.prepare(game, mana={"W": 1})
        self.checkpoint(game)
        command = {"action_id": "cast:" + source.ref, "modes": ["mode_1"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**command, "targets": [auras[1].ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {**command, "targets": [auras[0].ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["graveyard", "battlefield"], [game.state.cards[c.object_id].zone for c in auras])
        self.replay(game, load=True)

    def test_wolf_recounts_all_graveyards_after_the_creating_spell_resolves(self):
        game = self.session(603648015)
        spell = self.add(game.engine, "Sound the Call", zone="hand")
        self.add(game.engine, spell.printed_name, seat="B", zone="graveyard", ref="other-copy")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"G": 1, "C": 2})
        self.checkpoint(game)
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
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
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
                    self.assert_closed(game, spell)
                    self.prepare(game, mana={"C": x, symbol: 2})
                    self.checkpoint(game)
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
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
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
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 3, "B": 1, "U": 1})
                self.checkpoint(game)
                self.priority(game, "A")
                command = {"action_id": self.action(game, "A", spell)["id"], "pay": "auto"}
                if name == "Bond of Agony":
                    command["x"] = 3
                if name == "Vampire's Kiss":
                    command["targets"] = ["C"]
                if name == "Extended Absence":
                    command["targets"] = [creature.ref]
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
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
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 1, "G": 2, "U": 1})
                self.checkpoint(game)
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
                self.assert_closed(game, card)
                self.prepare(game, mana=mana)
                self.checkpoint(game)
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
        self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "G": 2})
        self.checkpoint(game)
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
        self.assert_closed(game, spell)
        self.prepare(game, mana={"C": 2, "U": 1})
        self.checkpoint(game)
        before = {s: set(game.state.players[s].zones["hand"]) for s in "BCD"}
        action = self.action(game, "A", spell)
        command = {"action_id": action["id"], "pay": "auto"}
        state = authoritative_state_hash(game.state)
        for group in (["B", "B"], ["C"]):
            result = game.act("pilot:A", {**command, "targets": {"target_0": group}})
            self.assertFalse(result.ok)
            self.assertEqual(state, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {**command, "targets": {"target_0": ["D", "B"]}})
        self.assertTrue(result.ok, result.summary)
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
                    self.prepare(game, mana={"W": 1})
                    self.checkpoint(game)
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
        self.assert_closed(game, source)
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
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
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index,discover_tests
        original=read_capability_registry_document(ROOT/'quorune/rules/capability-registry.json');decl=read_evidence_document(ROOT/'platform/capability-evidence-declarations.json');known=set(discover_tests(ROOT).values())
        for cap in (MODAL,'trigger.event.normalized_public_action','zone.draw.library_to_hand'):
            raw=deepcopy(original);next(r for r in raw['capabilities'] if r['id']==cap).update(status='blocked',blockers=['independent branch/event authority withdrawn'])
            registry=CapabilityRegistry(raw);index=build_index(registry_value=raw,declaration_source=decl,discovered_test_ids=known);registry.mark_evidence_verified(validate_capability_evidence_index(index,registry=registry))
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
                self.assert_closed(session, titan)
                self.prepare(session, mana={"C": 5, "G": 3, "U": 1})
                self.checkpoint(session)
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
                self.prepare(session)
                self.checkpoint(session)
                self._await_end_step_modal_choice(session)
                before = authoritative_state_hash(session.state)
                command = {"action_id": "choose", "modes": ["mode_2", "mode_3"], "targets": []}
                self.assertFalse(session.act("pilot:B", command).ok)
                rejected = session.act("pilot:A", {"action_id": "choose", "modes": ["mode_1"], "targets": [creature.ref]})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                selected = session.act("pilot:A", command)
                self.assertTrue(selected.ok, selected.summary)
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
                self.assert_closed(session, concord)
                self.prepare(session)
                self.checkpoint(session)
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
                self.assert_closed(session, scavenging)
                self.prepare(session)
                self.checkpoint(session)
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

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "glissa-combat-counter-modes.sqlite3"
        fixture = ROOT / "tests/fixtures/combat-damage-modal-counter-removal-cards.json"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Glissa combat choices", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def position(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Glissa Sunslayer")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.assertTrue({"first strike", "deathtouch"}.issubset(game.engine._combat_keywords(source)))
        return game, source

    def ready_attack(self, game, source):
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B")])

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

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
        applied = game.act("pilot:A", selection)
        self.assertTrue(applied.ok, applied.summary)
        self.assertEqual({"charge": 1, "oil": 1}, game.state.cards[target.object_id].counters)
        removal, = (row for row in game.state.events if row.code == "permanent.counters_removed")
        self.assertEqual({"charge": 1, "shield": 2}, removal.details["removed"])
        self.assertEqual(3, removal.details["total_removed"])
        zero = decline.act("pilot:A", {**selection, "counter_amounts": {}})
        self.assertTrue(zero.ok, zero.summary)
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
        self.prepare(game, mana={"C": 3, "R": 2})
        self.checkpoint(game)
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
