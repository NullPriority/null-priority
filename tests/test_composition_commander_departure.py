"""Physical commander identity survives composed public-zone departures."""
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.permanent_composition import MergePosition
from quorune.record import authoritative_state_hash
from quorune.rules.composition_merge import prepare_composition_merge
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown
from fixture_db_support import attach_fixture_db_deck


def build_commander_departure_db(cls, folder):
    from scripts.compact_ci_dependencies import read_card_fixture
    from test_fixed_public_zone_moves import command_set_fixture
    import json

    fixtures = ROOT / "tests/fixtures"
    path = folder / "composition-commanders.sqlite3"
    support = {"schema_version": 1, "cards": [], "rulings": []}
    for file, names in (
        ("departure-counter-mutagen-cards.json", {"The Ooze"}),
        ("attached-aura-destruction-cards.json", {"Holy Strength"}),
        ("player-target-protection-cards.json", {"Aegis of the Gods", "True Believer"}),
        ("hand-library-redraw-cards.json", {"Notion Thief", "Spirit of the Labyrinth"}),
        ("opponent-draw-cards.json", {"Life from the Loam"}),
        ("announced-x-source-discard-cards.json", {"Lightning Greaves"}),
    ):
        data = read_card_fixture(fixtures / file)
        rows = [card for card in data["cards"] if card["name"] in names]
        if {card["name"] for card in rows} != names:
            raise ValueError(f"Missing commander departure control in {file}")
        support["cards"].extend(rows)
        ids = {card["oracle_id"] for card in rows}
        support["rulings"].extend(row for row in data.get("rulings", ()) if row["oracle_id"] in ids)
    controls = folder / "departure-controls.json"
    controls.write_text(json.dumps(support), encoding="utf-8")
    build_fixture_database([fixtures / name for name in (
        "bound-effect-program-cards.json", "activation-view-equivalence-cards.json",
        "announced-x-activation-cards.json", "composition-commander-cards.json", "hanweir-meld-cards.json",
    )] + [controls, command_set_fixture(folder)], path)
    attach_fixture_db_deck(cls, path, "Physical commander departure", commander="Isamaru, Hound of Konda")


class CompositionCommanderDepartureTests(unittest.TestCase):
    register_fixture_cards_on_add=True

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        build_commander_departure_db(cls, Path(cls.temporary.name))

    tearDownClass = native_database_teardown()

    def assert_closed(self,session,card):
        program=compile_best_available_card_program(self.db,self.db.by_oracle_id(card.oracle_id),
            semantic_registry=session.engine.semantics,capability_registry=self.registry,capability_profile='commander_review')
        binding=bind_card_program_runtime(program,capability_registry=self.registry,profile='commander_review')
        self.assertTrue(binding['strict_capability_ready'],binding['blockers'])
        self.assertEqual('capability_closed',binding['trust_basis'])

    def priority(self,session,seat,mana):
        engine=session.engine
        engine.permissions.invalidate_current();engine.state.pending_decision=None
        engine.state.active_player=seat;engine.state.started=True
        engine.state.phase='precombat_main';engine.state.step='main'
        engine.state.players[seat].mana_pool.update({key:0 for key in engine.state.players[seat].mana_pool})
        engine.state.players[seat].mana_pool.update(mana)
        engine._grant_priority(seat);engine.pump()

    def cast(self,session,seat,card,*,targets=()):
        actions=session.packet('pilot:'+seat,full=True)['decision']['ctx']['legal']['actions']
        offer=next(row for row in actions if row.get('card')==card.ref)
        command={'action_id':offer['id'],'pay':'auto'}
        if targets:command['targets']=list(targets)
        result=session.act('pilot:'+seat,command)
        self.assertTrue(result.ok,result.summary)

    def fixture(self,position,seed,*,token=False):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        session=H.session(self,seed);engine=session.engine
        commander=next(card for card in engine.state.cards.values() if card.owner=='A' and card.is_commander)
        self.assert_closed(session,commander)
        root=H.add(self,engine,'Ornithopter',ref='COMMANDER_CARRIER')
        self.assert_closed(session,root)
        if token:
            ref, = engine.create_token("A", name="", copy_of=root.ref)
            root = next(card for card in engine.state.cards.values() if card.ref == ref)
        self.priority(session,'A',{'W':1});self.cast(session,'A',commander)
        self.assertEqual(1,engine.state.players['A'].commander_casts[commander.oracle_id])
        reference=next(item.ref for item in engine.state.stack if item.card_object_id==commander.object_id)
        designation=commander.commander_designation_id
        ZoneTransitionOwner(engine).commit_composition_merge(prepare_composition_merge(engine,
            target=ContinuousObjectIdentity(root.object_id,root.logical_object_id),
            source=ContinuousObjectIdentity(commander.object_id,commander.logical_object_id),
            stack_ref=reference,position=position))
        self.assertTrue(root.is_commander);self.assertIsNone(root.commander_designation_id)
        self.assertNotIn(commander.object_id,engine.state.cards)
        control=H.add(self,engine,'Control Magic',seat='B',zone='hand',ref='COMMANDER_CONTROL')
        self.assert_closed(session,control)
        self.priority(session,'B',{'C':2,'U':2});self.cast(session,'B',control,targets=[root.ref])
        self.assertIsNone(H.resolve(self,session))
        self.assertEqual(('A','B'),(root.owner,root.controller))
        shock=H.add(self,engine,'Shock',seat='C',zone='hand',ref='COMMANDER_SHOCK')
        exile=H.add(self,engine,'Scour from Existence',seat='C',zone='hand',ref='COMMANDER_EXILE')
        for card in (shock,exile):self.assert_closed(session,card)
        self.priority(session,'C',{'R':1,'C':7})
        engine.state.turn_history.departure_history_version=1
        engine.state.turn_history.arrival_history_version=1
        H.checkpoint(self,session)
        return session,root,commander,designation,control,shock,exile

    def order_and_commander_choice(self,session,root,commander,decision,*,zone,ordering_actor,action):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        self.assertEqual('permanent.composition_order' if action=='order' else 'semantic.choice',decision.kind)
        self.assertEqual(['pilot:'+ordering_actor],list(session.pending_principals()))
        self.assertEqual('battlefield',session.engine.state.cards[root.object_id].zone)
        self.assertNotIn(commander.object_id,session.engine.state.cards)
        session=H.replay(self,session,load=True);engine=session.engine
        accepted=session.act('pilot:'+ordering_actor,{'action_id':action,'cards':[root.ref,commander.ref]})
        self.assertTrue(accepted.ok,accepted.summary)
        decision=H.resolve(self,session)
        self.assertEqual('state.commander_zone',decision.kind)
        self.assertEqual(['pilot:A'],list(session.pending_principals()))
        self.assertEqual(zone,engine.state.cards[root.object_id].zone)
        self.assertEqual(zone,engine.state.cards[commander.object_id].zone)
        self.assertFalse(engine.state.cards[root.object_id].is_commander)
        self.assertTrue(engine.state.cards[commander.object_id].is_commander)
        session=H.replay(self,session,load=True);engine=session.engine
        before=authoritative_state_hash(engine.state)
        for principal in ('pilot:B','pilot:C'):
            self.assertFalse(session.act(principal,{'action_id':'command','choice':'command'}).ok)
            self.assertEqual(before,authoritative_state_hash(engine.state))
        return session

    def _return_composition(self, game, root, commander, *, target="B", mixed=False):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        from test_fixed_public_zone_moves import COMMAND_NAME

        engine = game.engine
        spell = H.add(self, engine, COMMAND_NAME, seat="C", zone="hand")
        self.assert_closed(game, spell)
        group = [root, commander]
        if mixed:
            other = next(card for card in game.state.cards.values() if card.is_commander and card.owner == "D")
            engine.move_card(other.object_id, "battlefield", controller=target, log=False)
            group.append(other)
        old = {card.object_id: card.logical_object_id for card in group}
        game.state.turn_history.departure_history_version = 1
        self.priority(game, "C", {"C": 2, "U": 1})
        H.checkpoint(self, game)
        self.cast(game, "C", spell, targets=[target])
        before = len(game.state.players["C"].zones["hand"])
        self.assertIsNone(H.resolve(self, game))
        self.assertEqual(before + 1, len(game.state.players["C"].zones["hand"]))
        for part in group:
            if part.is_token:
                token = game.state.cards[part.object_id]
                self.assertEqual(("outside", True, False), (token.zone, token.is_token, token.is_commander))
                self.assertNotEqual(old[part.object_id], token.logical_object_id)
                for zone in ("battlefield", "command"):
                    self.assertNotIn(part.object_id, game.state.players[part.owner].zones[zone])
                continue
            current = game.state.cards[part.object_id]
            self.assertEqual(("command", part.owner, part.owner), (current.zone, current.owner, current.controller))
            self.assertNotEqual(old[part.object_id], current.logical_object_id)
            self.assertEqual(1, game.state.players[part.owner].zones["command"].count(part.object_id))
            self.assertIsNone(current.permanent_composition)
            self.assertEqual(part is not root, current.is_commander)
        departures = [event.object_incarnation for event in game.state.turn_history.events
                      if event.kind == "permanent_left" and event.object_incarnation in old.values()]
        self.assertCountEqual([old[c.object_id] for c in group if c is not commander], departures)
        H.replay(self, game, load=True)

    def test_commandset_merged_commander_top_and_bottom(self):
        for position in (MergePosition.TOP, MergePosition.BOTTOM):
            with self.subTest(position=position):
                game, root, commander, designation, control, *_ = self.fixture(position, 959331)
                self._return_composition(game, root, commander)
                self.assertEqual(designation, game.state.cards[commander.object_id].commander_designation_id)
                self.assertEqual("graveyard", game.state.cards[control.object_id].zone)
                self.assertEqual(1, game.state.players["A"].commander_casts[commander.oracle_id])

    def test_commandset_token_carrier_and_mixed_batch(self):
        game, root, commander, designation, *_ = self.fixture(MergePosition.BOTTOM, 959332, token=True)
        self.assertTrue(root.is_token)
        self._return_composition(game, root, commander, mixed=True)
        self.assertEqual(designation, game.state.cards[commander.object_id].commander_designation_id)

    def test_commandset_meld_and_legacy_redirects(self):
        from quorune.commander import commander_designation_id
        from quorune.meld_entry import prepare_meld_entry, commit_meld_entry
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H

        game = H.session(self, 959333)
        root = H.add(self, game.engine, "Hanweir Battlements", zone="exile")
        part = H.add(self, game.engine, "Hanweir Garrison", zone="exile")
        part.is_commander = True
        part.commander_designation_id = commander_designation_id("A", 2)
        game.state.commander_oracle_ids["A"] = [*game.state.commander_oracle_ids["A"], part.oracle_id]
        entry = prepare_meld_entry(game.engine, root, part, self.db.lookup("Hanweir, the Writhing Township"), actor="A")
        commit_meld_entry(ZoneTransitionOwner(game.engine), entry, reason="Direct command destination")
        self.assertTrue(root.is_commander)
        self._return_composition(game, root, part, target="A", mixed=True)
        self.assertEqual(part.commander_designation_id, game.state.cards[part.object_id].commander_designation_id)
        self._assert_redirects_before_departure()

    def test_actual_buried_commander_death_returns_only_its_card_and_preserves_real_tax(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        session,root,commander,designation,_control,shock,_exile=self.fixture(MergePosition.BOTTOM,959320)
        self.cast(session,'C',shock,targets=[root.ref]);decision=H.resolve(self,session)
        session=self.order_and_commander_choice(session,root,commander,decision,zone='graveyard',ordering_actor='A',action='order')
        accepted=session.act('pilot:A',{'action_id':'command','choice':'command'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNone(H.resolve(self,session));engine=session.engine
        self.assertEqual('command',engine.state.cards[commander.object_id].zone)
        self.assertEqual('graveyard',engine.state.cards[root.object_id].zone)
        self.assertEqual(designation,engine.state.cards[commander.object_id].commander_designation_id)
        self.assertEqual(1,engine.state.players['A'].commander_casts[commander.oracle_id])
        session=H.replay(self,session,load=True);engine=session.engine
        self.priority(session,'A',{'W':1,'C':2});H.checkpoint(self,session)
        self.cast(session,'A',engine.state.cards[commander.object_id])
        self.assertEqual(0,sum(engine.state.players['A'].mana_pool.values()))
        self.assertEqual(2,engine.state.players['A'].commander_casts[commander.oracle_id])
        self.assertIsNone(H.resolve(self,session))
        self.assertEqual('battlefield',engine.state.cards[commander.object_id].zone)
        self.assertEqual('graveyard',engine.state.cards[root.object_id].zone)
        H.replay(self,session,load=True)

    def test_actual_top_commander_exile_uses_exiler_order_then_owner_may_decline(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests as H
        session,root,commander,designation,_control,_shock,exile=self.fixture(MergePosition.TOP,959321)
        self.cast(session,'C',exile,targets=[root.ref]);decision=H.resolve(self,session)
        session=self.order_and_commander_choice(session,root,commander,decision,zone='exile',ordering_actor='C',action='choose')
        accepted=session.act('pilot:A',{'action_id':'remain','choice':'remain'})
        self.assertTrue(accepted.ok,accepted.summary);self.assertIsNone(H.resolve(self,session));engine=session.engine
        physical=engine.state.cards[commander.object_id]
        self.assertEqual('exile',physical.zone);self.assertEqual(designation,physical.commander_designation_id)
        self.assertEqual(physical.logical_object_id,physical.commander_zone_choice_logical_id)
        self.assertEqual('exile',engine.state.cards[root.object_id].zone)
        self.assertFalse(engine._stabilize());self.assertEqual('priority',engine.state.pending_decision.kind)
        H.replay(self,session,load=True)

    def test_hand_library_commander_kernel_requires_selection_before_physical_movement(self):
        self._assert_redirects_before_departure()

    def _assert_redirects_before_departure(self):
        from quorune.replacement_effects import ReplacementChoiceRequired
        session,root,commander,_designation,_control,_shock,_exile=self.fixture(MergePosition.BOTTOM,959322)
        engine=session.engine;before=authoritative_state_hash(engine.state)
        for zone in ('hand','library'):
            with self.subTest(zone=zone),self.assertRaises(ReplacementChoiceRequired) as required:
                ZoneTransitionOwner(engine).depart_composition(root.object_id,zone,
                    physical_order=[root.object_id,commander.object_id],chooser='A',actor='C',
                    reason='Unrepresented per-component commander replacement boundary')
            self.assertEqual('A',required.exception.pending.choice.chooser)
            self.assertEqual(before,authoritative_state_hash(engine.state))
