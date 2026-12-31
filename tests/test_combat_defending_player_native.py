"""CR508.5: actual combat results reach the sealed defending player."""
import scenario_protocol_fixture as scenario
import json,tempfile,unittest
from dataclasses import replace
from pathlib import Path
from common import ROOT
from inherited_composition_fixture import SelectedCatalogFixture
from quorune.attachments import attach_objects
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition,DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CombatDefendingPlayerNativeTests(SelectedCatalogFixture,unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary=tempfile.TemporaryDirectory();path=Path(cls.temporary.name)/'combat-defending-player.sqlite3'
        fixture = ROOT / "tests/fixtures"
        from scripts.compact_ci_dependencies import read_card_fixture

        subset = read_card_fixture(fixture / "pinned-ci-backfill-part-01-cards.json")
        oracle = "aff21bd1-87b0-409c-bfad-08f3690ef220"
        cls.combat_fixture = {
            **subset,
            "cards": [row for row in subset["cards"] if row["oracle_id"] == oracle],
            "rulings": [row for row in subset["rulings"] if row["oracle_id"] == oracle],
        }
        combat = path.with_name("combat-artifact.json")
        import os
        from scripts.build_test_database import export_fixture

        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if pinned is None and "QUORUNE_PINNED_ORACLE_SHA256" not in os.environ:
            combat.write_text(json.dumps(cls.combat_fixture), encoding="utf-8")
        else:
            if not pinned or not Path(pinned).is_absolute() or not Path(pinned).is_file():
                raise ValueError("A pinned fixture requires an absolute catalog file")
            export_fixture(Path(pinned), combat, [], ["Killmonger, Ruthless Usurper"])
            original = read_card_fixture(combat)
            if any(original[key] != cls.combat_fixture[key] for key in ("cards", "rulings")):
                raise ValueError("Pinned Killmonger or rulings differ from the compact fixture")
        build_fixture_database([
            combat,
            fixture / "bound-effect-program-cards.json",
            fixture / "combat-defending-player-cards.json",
            fixture / "combat-damage-dealer-recipient-control-cards.json",
            fixture / "precons-finish-cards.json",
        ], path)
        cls.db=CardDatabase(path);cls.registry=load_default_capability_registry()
        cls.deck=DeckDefinition('Defending player results',[DeckEntry('Isamaru, Hound of Konda',1,'commander'),DeckEntry('Generic Bound Plains',14)],['Isamaru, Hound of Konda'])

    def attach(self, session, source, bearer):
        attach_objects(session.state.cards, source, bearer, source_timestamp=source.zone_timestamp,
                       players=session.state.players)

    def kazuul_ogres(self, game):
        return [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.is_token]

    def kazuul_payment_offer(self, game, actor="A"):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [actor]), (pending.kind, pending.actors))
        ctx = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
        self.assertEqual(3, ctx["cost"]["GENERIC"])
        return ctx["payable"]

    def test_kazuul_charges_each_declared_attacker_of_the_defending_player(self):
        game = self.session(1908001)
        source = self.add(game.engine, "Kazuul, Tyrant of the Cliffs", seat="B")
        walker = self.add(game.engine, "Ral, Caller of Storms", seat="B")
        walker.counters["loyalty"] = 5
        attackers = [self.add(game.engine, "Grizzly Bears", ref=f"kazuul-attacker-{n}") for n in range(3)]
        for attacker in attackers:
            attacker.acquired_control_turn_count = -1
        lands = [self.add(game.engine, "Plains", ref=f"kazuul-mana-{i}") for i in range(3)]
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, list(zip(attackers, ("B", walker.ref, "C"), strict=True)))
        self.assertEqual(2, self.trigger_count(game, source))
        self.assertTrue(self.kazuul_payment_offer(game))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "pay": True}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": True})
        self.assertFalse(self.kazuul_ogres(game))
        self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))
        self.assertFalse(self.kazuul_payment_offer(game))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "pay": True}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": False})
        ogre, = self.kazuul_ogres(game)
        self.assertEqual("B", ogre.controller)
        self.assertFalse(ogre.tapped)
        current = game.engine._effective_card_data(ogre)
        self.assertEqual(("Ogre Token", "3", "3"), (current["name"], str(current["power"]), str(current["toughness"])))
        self.assertEqual(["R"], current["colors"])
        self.assertEqual(("combat", "declare_attackers"), (game.state.phase, game.state.step))
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "combat.blockers"
                   and current.state.pending_decision.actors == ["B"])
        result = game.act("pilot:B", {"action_id": "block", "blocks": {ogre.ref: attackers[0].ref}})
        self.assertTrue(result.ok, result.summary)
        self.replay(game, load=True)

    def test_kazuul_allows_current_controller_of_original_attacker_to_pay(self):
        game = self.session(1908003)
        source = self.add(game.engine, "Kazuul, Tyrant of the Cliffs", seat="B")
        attacker = self.add(game.engine, "Grizzly Bears")
        seizure = self.add(game.engine, "Word of Seizing", seat="C", zone="hand")
        for index in range(5):
            self.add(game.engine, "Mountain", seat="C", ref=f"kazuul-seizure-mana-{index}")
        attacker.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source, seizure)
        identity = attacker.logical_object_id
        self.attack(game, [(attacker, "B")])
        self.cast(game, "C", seizure, [attacker.ref])
        self.resolve_top(game)
        stolen = game.state.cards[attacker.object_id]
        self.assertEqual((identity, "C"), (stolen.logical_object_id, stolen.controller))
        self.assertFalse(self.kazuul_payment_offer(game, "C"))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "pay": False}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "choose", "pay": False})
        self.assertEqual(["B"], [card.controller for card in self.kazuul_ogres(game)])
        self.replay(game, load=True)

    def test_kazuul_retains_departed_attacker_incarnation_and_original_payer(self):
        game = self.session(1908002)
        source = self.add(game.engine, "Kazuul, Tyrant of the Cliffs", seat="B")
        attacker = self.add(game.engine, "Grizzly Bears")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        self.add(game.engine, "Plains")
        attacker.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source)
        old_identity = attacker.logical_object_id
        self.attack(game, [(attacker, "B")])
        self.cast(game, "A", blink, [attacker.ref])
        self.resolve_top(game)
        self.assertNotEqual(old_identity, game.state.cards[attacker.object_id].logical_object_id)
        self.assertFalse(self.kazuul_payment_offer(game))
        game = self.replay(game, load=True)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "pay": False})
        self.assertEqual(["B"], [card.controller for card in self.kazuul_ogres(game)])
        self.replay(game, load=True)

    def test_actual_aqueous_form_scries_for_the_aura_controller(self):
        s = self.session(508509702)
        aura = self.add(s.engine, 'Aqueous Form', seat='B')
        bearer = self.add(s.engine, 'Grizzly Bears', ref='aqueous-bearer')
        other = self.add(s.engine, 'Grizzly Bears', ref='aqueous-other')
        for card in (bearer, other):
            card.acquired_control_turn_count = -1
        self.attach(s, aura, bearer)
        scenario.prepare_checkpoint(self, s, aura)
        libraries = {seat: list(s.state.players[seat].zones['library']) for seat in 'ABCD'}
        top = s.state.cards[libraries['B'][-1]]
        self.attack(s, [(bearer, 'D'), (other, 'C')])
        self.assertEqual(1, self.trigger_count(s, aura))
        pending = self.resolve(s)
        self.assertEqual(('semantic.choice', ['B']), (pending.kind, list(pending.actors)))
        for seat in 'ACD':
            self.assertNotIn(top.ref, json.dumps(s.packet(f'pilot:{seat}', full=True)))
        command = {'action_id': 'choose', 'cards': {'top': [], 'bottom': [top.ref]}}
        before = authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:A', command).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        s = self.replay(s, load=True)
        result = scenario.accepted_action(self, s.act, 'pilot:B', command)
        self.assertEqual(top.object_id, s.state.players['B'].zones['library'][0])
        for seat in 'ACD':
            self.assertEqual(libraries[seat], s.state.players[seat].zones['library'])
        self.replay(s, load=True)

    def test_actual_armory_and_seismic_count_the_original_attacker_at_resolution(self):
        s = self.session(508509703)
        armory = self.add(s.engine, 'Armory of Iroas')
        aura = self.add(s.engine, 'Seismic Tutelage', seat='B')
        bearer = self.add(s.engine, 'Grizzly Bears', ref='counter-bearer')
        other = self.add(s.engine, 'Grizzly Bears', ref='counter-other')
        veil = self.add(s.engine, 'Snakeskin Veil', zone='hand')
        self.add(s.engine, 'Forest')
        bearer.counters['+1/+1'] = 1
        for card in (bearer, other):
            card.acquired_control_turn_count = -1
        self.attach(s, aura, bearer)
        for card in (armory, aura):
            self.assert_closed(s, card)
        scenario.prepare_checkpoint(self, s, mana={'C': 2})
        actions = s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions']
        equip = next(a for a in actions if a['id'].startswith(f'activate:{armory.ref}:'))
        result = s.act('pilot:A', {'action_id': equip['id'], 'targets': [bearer.ref], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(bearer.object_id, s.state.cards[armory.object_id].attached_to)
        self.attack(s, [(bearer, 'D'), (other, 'C')])
        self.assertEqual([armory.object_id, aura.object_id], [item.source_object_id for item in s.state.stack])
        self.cast(s, 'A', veil, [bearer.ref])
        self.resolve_top(s)
        self.assertEqual(2, s.state.cards[bearer.object_id].counters['+1/+1'])
        s = self.replay(s, load=True)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(5, s.state.cards[bearer.object_id].counters['+1/+1'])
        self.assertEqual({}, s.state.cards[other.object_id].counters)
        self.replay(s, load=True)

    def test_actual_bone_sabres_cannot_put_counters_on_a_returned_attacker(self):
        s = self.session(508509704)
        sabres = self.add(s.engine, 'Bone Sabres')
        bearer = self.add(s.engine, 'Grizzly Bears')
        bearer.acquired_control_turn_count = -1
        blink = self.add(s.engine, 'Cloudshift', zone='hand')
        self.add(s.engine, 'Plains')
        self.attach(s, sabres, bearer)
        scenario.prepare_checkpoint(self, s, sabres)
        identity = bearer.logical_object_id
        self.attack(s, [(bearer, 'B')])
        self.assertEqual(1, self.trigger_count(s, sabres))
        self.cast(s, 'A', blink, [bearer.ref])
        s = self.replay(s, load=True)
        self.assertIsNone(self.resolve(s))
        self.assertNotEqual(identity, s.state.cards[bearer.object_id].logical_object_id)
        self.assertIsNone(s.state.cards[sabres.object_id].attached_to)
        self.assertEqual({}, s.state.cards[bearer.object_id].counters)
        self.replay(s, load=True)

    def test_actual_bow_targets_the_attacked_planeswalkers_controller(self):
        s = self.session(508509705)
        bow = self.add(s.engine, 'Heart-Piercer Bow', seat='B')
        bearer = self.add(s.engine, 'Shivan Dragon')
        bearer.acquired_control_turn_count = -1
        walker = self.add(s.engine, 'Ral, Caller of Storms', seat='D')
        walker.counters['loyalty'] = 5
        legal = self.add(s.engine, 'Kor Firewalker', seat='D')
        protected = self.add(s.engine, 'Tel-Jilad Chosen', seat='D')
        unrelated = self.add(s.engine, 'Grizzly Bears', seat='C')
        removal = self.add(s.engine, 'Disenchant', seat='D', zone='hand')
        self.add(s.engine, 'Plains', seat='D')
        self.add(s.engine, 'Sol Ring', seat='D')
        self.attach(s, bow, bearer)
        scenario.prepare_checkpoint(self, s, bow)
        self.attack(s, [(bearer, walker.ref)])
        pending = s.state.pending_decision
        self.assertEqual(('semantic.target', ['B']), (pending.kind, list(pending.actors)))
        schema = s.packet('pilot:B', full=True)['decision']['ctx']['target_schema']
        self.assertEqual([legal.ref], schema['legal_refs'])
        before = authoritative_state_hash(s.state)
        for seat, target in (('A', legal), ('B', protected), ('B', unrelated)):
            self.assertFalse(s.act(f'pilot:{seat}', {'action_id': 'choose', 'targets': [target.ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(s.state))
        result = scenario.accepted_action(self, s.act, 'pilot:B', {'action_id': 'choose', 'targets': [legal.ref]})
        self.cast(s, 'D', removal, [bow.ref])
        self.resolve_top(s)
        self.assertEqual('graveyard', s.state.cards[bow.object_id].zone)
        s = self.replay(s, load=True)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(1, s.state.cards[legal.object_id].marked_damage)
        self.assertEqual(0, s.state.cards[protected.object_id].marked_damage)
        self.replay(s, load=True)

    def test_actual_ring_and_talisman_use_the_single_declared_attacker(self):
        for alone in (False, True):
            with self.subTest(alone=alone):
                s = self.session(508509706 + alone)
                ring = self.add(s.engine, "Bilbo's Ring", seat='B')
                talisman = self.add(s.engine, "Reaper's Talisman", seat='B')
                bearer = self.add(s.engine, 'Grizzly Bears', ref='alone-bearer')
                other = self.add(s.engine, 'Grizzly Bears', ref='alone-other')
                for card in (bearer, other):
                    card.acquired_control_turn_count = -1
                for card in (ring, talisman):
                    self.attach(s, card, bearer)
                    self.assert_closed(s, card)
                scenario.prepare_checkpoint(self, s)
                top = s.state.cards[s.state.players['B'].zones['library'][-1]]
                self.attack(s, [(bearer, 'D')] if alone else [(bearer, 'D'), (other, 'C')])
                self.assertEqual(int(alone), self.trigger_count(s, ring))
                self.assertEqual(1 + int(alone), self.trigger_count(s, talisman))
                self.assertIsNone(self.resolve(s))
                self.assertIn('deathtouch', s.engine._combat_keywords(s.state.cards[bearer.object_id]))
                self.assertNotIn('deathtouch', s.engine._combat_keywords(s.state.cards[other.object_id]))
                self.assertEqual((40, 41, 40, 38) if alone else (40, 40, 40, 40),
                                 tuple(s.state.players[seat].life for seat in 'ABCD'))
                self.assertEqual('hand' if alone else 'library', s.state.cards[top.object_id].zone)
                for seat in 'ACD':
                    self.assertNotIn(top.ref, json.dumps(s.packet(f'pilot:{seat}', full=True)))
                self.replay(s, load=True)

    def test_actual_thunderous_might_reads_controller_devotion_after_aura_departure(self):
        s = self.session(508509708)
        aura = self.add(s.engine, 'Thunderous Might', seat='B')
        bearer = self.add(s.engine, 'Grizzly Bears')
        bearer.acquired_control_turn_count = -1
        other = self.add(s.engine, 'Shivan Dragon', seat='B')
        removal = self.add(s.engine, 'Disenchant', zone='hand')
        self.add(s.engine, 'Plains')
        self.add(s.engine, 'Sol Ring')
        self.attach(s, aura, bearer)
        scenario.prepare_checkpoint(self, s, aura)
        self.attack(s, [(bearer, 'D')])
        self.assertEqual(1, self.trigger_count(s, aura))
        self.cast(s, 'A', removal, [aura.ref])
        self.resolve_top(s)
        self.assertEqual('graveyard', s.state.cards[aura.object_id].zone)
        s = self.replay(s, load=True)
        self.assertIsNone(self.resolve(s))
        self.assertEqual(4, s.engine._numeric_stat(bearer.object_id, 'power'))
        self.assertEqual(5, s.engine._numeric_stat(other.object_id, 'power'))
        self.replay(s, load=True)

    def test_actual_throwing_knife_chooses_target_before_its_optional_source_payment(self):
        for pay in (False, True):
            with self.subTest(pay=pay):
                s = self.session(508509709 + pay)
                knife = self.add(s.engine, 'Throwing Knife', seat='B')
                bearer = self.add(s.engine, 'Grizzly Bears')
                bearer.acquired_control_turn_count = -1
                self.attach(s, knife, bearer)
                scenario.prepare_checkpoint(self, s, knife)
                self.attack(s, [(bearer, 'D')])
                self.target(s, 'B', ['C'])
                self.assertEqual('battlefield', s.state.cards[knife.object_id].zone)
                pending = self.resolve(s)
                self.assertEqual(('semantic.choice', ['B']), (pending.kind, list(pending.actors)))
                s = self.replay(s, load=True)
                command = {'action_id': 'choose', 'pay': pay}
                before = authoritative_state_hash(s.state)
                if pay:
                    self.assertFalse(s.act('pilot:B', {**command, 'cards': [bearer.ref]}).ok)
                    self.assertEqual(before, authoritative_state_hash(s.state))
                    command['cards'] = [knife.ref]
                self.assertFalse(s.act('pilot:A', command).ok)
                self.assertEqual(before, authoritative_state_hash(s.state))
                result = scenario.accepted_action(self, s.act, 'pilot:B', command)
                self.assertEqual('graveyard' if pay else 'battlefield', s.state.cards[knife.object_id].zone)
                self.assertEqual(38 if pay else 40, s.state.players['C'].life)
                self.replay(s, load=True)

    def test_actual_sword_damage_and_draw_require_the_same_legal_target(self):
        for blink_target in (False, True):
            with self.subTest(blink_target=blink_target):
                s = self.session(508509712 + blink_target)
                sword = self.add(s.engine, 'Sword of Fire and Ice', seat='B')
                bearer = self.add(s.engine, 'Grizzly Bears', ref='sword-bearer')
                bearer.acquired_control_turn_count = -1
                target = self.add(s.engine, 'Grizzly Bears', seat='D', ref='sword-target')
                blink = self.add(s.engine, 'Cloudshift', seat='D', zone='hand')
                self.add(s.engine, 'Plains', seat='D')
                self.attach(s, sword, bearer)
                scenario.prepare_checkpoint(self, s, sword)
                top = s.state.cards[s.state.players['B'].zones['library'][-1]]
                self.attack(s, [(bearer, 'D')])
                self.target(s, 'B', [target.ref if blink_target else 'C'])
                self.assertEqual(36, s.state.players['D'].life)
                if blink_target:
                    self.cast(s, 'D', blink, [target.ref])
                    self.resolve_top(s)
                s = self.replay(s, load=True)
                self.assertIsNone(self.resolve(s))
                self.assertEqual(40 if blink_target else 38, s.state.players['C'].life)
                self.assertEqual(0, s.state.cards[target.object_id].marked_damage)
                self.assertEqual('library' if blink_target else 'hand', s.state.cards[top.object_id].zone)
                for seat in 'ACD':
                    self.assertNotIn(top.ref, json.dumps(s.packet(f'pilot:{seat}', full=True)))
                self.replay(s, load=True)

    def test_attached_attack_keeps_unsupported_opponent_count_residual(self):
        card = self.db.lookup('Sigil of Valor')
        counterexample = replace(card, oracle_text=card.oracle_text.replace(
            'each other creature you control', 'each other creature an opponent controls'))
        ir = compile_oracle_card(counterexample, capability_registry=self.registry, capability_profile='commander_review')
        self.assertNotEqual('exact', ir.status)
        self.assertEqual(1, len(ir.material_residuals))
        self.assertIn('for each other creature an opponent controls', ir.material_residuals[0].text)

    def test_actual_blocked_results_keep_each_defender_private_choices_and_once_per_attacker(self):
        s=self.session(508509701)
        golem=self.add(s.engine,'Flint Golem',ref='actual-defender-mill')
        ghoul=self.add(s.engine,'Vedalken Ghoul',ref='actual-defender-life')
        grifters=self.add(s.engine,'Alley Grifters',ref='actual-defender-discard')
        beast=self.add(s.engine,'Thresher Beast',ref='actual-defender-sacrifice')
        b1=self.add(s.engine,'Phyrexian Walker',seat='B',ref='defender-b-first-blocker')
        b2=self.add(s.engine,'Phyrexian Walker',seat='B',ref='defender-b-second-blocker')
        c=self.add(s.engine,'Phyrexian Walker',seat='C',ref='defender-c-blocker')
        d1=self.add(s.engine,'Phyrexian Walker',seat='D',ref='defender-d-first-blocker')
        d2=self.add(s.engine,'Phyrexian Walker',seat='D',ref='defender-d-second-blocker')
        discard=self.add(s.engine,'Counterspell',seat='D',zone='hand',ref='actual-private-defender-discard')
        land=self.add(s.engine,'Plains',seat='D',ref='actual-defender-land-payment')
        for card in (golem,ghoul,grifters,beast):card.acquired_control_turn_count=-1;self.assert_closed(s,card)
        self.prepare(s);self.checkpoint(s)
        libraries={seat:len(s.state.players[seat].zones['library']) for seat in 'ABCD'}
        graves={seat:len(s.state.players[seat].zones['graveyard']) for seat in 'ABCD'}
        hands={seat:len(s.state.players[seat].zones['hand']) for seat in 'ABCD'}
        self.attack(s,[(golem,'B'),(ghoul,'C'),(grifters,'D'),(beast,'D')])
        self.until(s,lambda game:game.state.pending_decision is not None and game.state.pending_decision.kind=='combat.blockers')
        for seat,blocks in (('B',{b1.ref:golem.ref,b2.ref:golem.ref}),('C',{c.ref:ghoul.ref}),('D',{d1.ref:grifters.ref,d2.ref:beast.ref})):
            command={'action_id':'block','blocks':blocks};before=authoritative_state_hash(s.state)
            self.assertFalse(s.act('pilot:A',command).ok);self.assertEqual(before,authoritative_state_hash(s.state))
            result=s.act('pilot:'+seat,command);self.assertTrue(result.ok,result.summary)
        self.until(s,lambda game:len(game.state.stack)==4 and not game.state.pending_trigger_batches)
        seen=0
        while s.state.stack:
            decision=self.resolve(s)
            if decision is None:break
            self.assertEqual('choice.apnap',decision.kind);self.assertEqual(['D'],decision.actors)
            options=s.packet('pilot:D',full=True)['decision']['ctx']['options']
            before=authoritative_state_hash(s.state)
            command={'action_id':'choose','cards':[land.ref if land.ref in options else discard.ref]}
            self.assertFalse(s.act('pilot:A',command).ok);self.assertEqual(before,authoritative_state_hash(s.state))
            if s.state.cards[discard.object_id].zone=='hand':
                for viewer in 'ABC':self.assertNotIn(discard.ref,json.dumps(s.packet('pilot:'+viewer,full=True)))
            s=self.replay(s,load=True);result=s.act('pilot:D',command);self.assertTrue(result.ok,result.summary);seen+=1
        self.assertEqual(2,seen)
        self.assertEqual(libraries['B']-3,len(s.state.players['B'].zones['library']))
        for seat in 'ACD':self.assertEqual(libraries[seat],len(s.state.players[seat].zones['library']))
        self.assertEqual((40,40,36,40),tuple(s.state.players[seat].life for seat in 'ABCD'))
        self.assertEqual('graveyard',s.state.cards[discard.object_id].zone);self.assertEqual('graveyard',s.state.cards[land.object_id].zone)
        self.assertEqual(hands['D']-1,len(s.state.players['D'].zones['hand']))
        self.assertEqual(graves['B']+3,len(s.state.players['B'].zones['graveyard']))
        self.replay(s,load=True)


    def test_combat_artifact_profile_denials(self):
        self.use_selected_catalog()
        self.assert_review_trigger_scope("Killmonger, Ruthless Usurper", {
            "front:n2": "trigger.attack.self_power_per_defending_artifact.at_resolution",
            "front:n3": "trigger.combat_damage.player_sacrifice_artifact_treasure.ordered",
        })

    def test_combat_artifact_original_and_dependency_withdrawal(self):
        self.use_selected_catalog()
        import os
        from scripts.build_test_database import export_fixture
        from scripts.compact_ci_dependencies import read_card_fixture

        card = self.db.lookup("Killmonger, Ruthless Usurper")
        self.assertEqual("aff21bd1-87b0-409c-bfad-08f3690ef220", card.oracle_id)
        self.assertEqual([], list(self.db.rulings(card)))
        self.assertEqual(("3", "3", "{2}{R}"), (card.power, card.toughness, card.mana_cost))
        self.assertFalse(card.faces)
        if pinned := os.environ.get("QUORUNE_PINNED_CARD_DB"):
            path = Path(self.temporary.name) / "pinned-combat-artifact.json"
            export_fixture(Path(pinned), path, [], [card.name])
            source = read_card_fixture(path)
            for key in ("cards", "rulings"):
                self.assertEqual(source[key], self.combat_fixture[key])
        ir = self.assert_requires_capability(card.oracle_id, "trigger.attack.self_power_per_defending_artifact.at_resolution")
        self.assert_requires_capability(card.oracle_id, "trigger.combat_damage.player_sacrifice_artifact_treasure.ordered")
        self.assert_shared_capability_required(card.oracle_id, "resolution.event_player.fixed_sacrifice")
        self.assert_shared_capability_required(card.oracle_id, "token.creation.fixed_definition")
        self.assert_shared_capability_required(card.oracle_id, "continuous.resolution.fixed_characteristics_until_end_of_turn")
        self.assertNotEqual("exact", compile_oracle_card(
            card, capability_registry=None, capability_profile="commander_review").status)
        keyword, attack, damage = ir.faces[0].nodes
        self.assertEqual("printed-keyword-list-v1", keyword.template_id)
        self.assertIn("Trample", keyword.text)
        self.assertEqual(("creature.attacks", "damage.dealt.self"), (attack.event, damage.event))
        self.assertTrue(all(node.lowerable and node.exact for node in (keyword, attack, damage)))
        self.assertEqual(["choose_cards_apnap", "create_token"], [e["op"] for e in damage.effects])
        self.assertEqual(["$context.target"], list(damage.effects[0]["players"]))
        self.assertEqual("$controller", damage.effects[1]["controller"])
        self.assertIsNone(damage.target_schema)
        for old, new in (("Killmonger attacks", "Another creature attacks"),
                         ("artifact defending", "enchantment defending"),
                         ("combat damage to a player", "combat damage to a planeswalker"),
                         ("and you create", "and that player creates")):
            with self.subTest(new=new):
                modified = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual(card.oracle_text, modified.oracle_text)
                result = compile_oracle_card(
                    modified, capability_registry=self.registry, capability_profile="commander_review")
                self.assertFalse(any(n.exact and n.template_id == (
                    attack.template_id if old in {"Killmonger attacks", "artifact defending"} else damage.template_id
                ) for n in result.faces[0].nodes))

    def test_combat_artifact_verified_trigger_withdrawals(self):
        self.use_selected_catalog()
        from capability_evidence_support import build_verified_capability_registry
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests
        from test_controller_creature_keyword_absence import register_card

        profile = "commander_review"
        record = self.db.lookup("Killmonger, Ruthless Usurper", fuzzy=False)
        admission, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(admission["strict_capability_ready"], admission["blockers"])
        programs = {p.ability_id: p for p in semantics.programs_for_oracle(record.oracle_id)}
        common = {"trigger.effect.fixed_event", "trigger.placement.apnap"}
        attack = common | {
            "trigger.attack.self_power_per_defending_artifact.at_resolution", "trigger.event.normalized_self_attack",
            "continuous.resolution.fixed_characteristics_until_end_of_turn", "state_query.permanent.public_state_predicate",
        }
        damage = common | {
            "trigger.combat_damage.player_sacrifice_artifact_treasure.ordered", "trigger.event.normalized_damage",
            "choice.affected_player.fixed_sacrifice", "resolution.event_player.fixed_sacrifice",
            "zone.change.destination_replacement", "token.creation.fixed_definition", "mana.activated.fixed_output",
        }
        expected = {"trigger:front:n2": attack, "trigger:front:n3": damage}
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for owner in sorted(attack | damage):
            with self.subTest(owner=owner):
                raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                row = next(r for r in raw["capabilities"] if r["id"] == owner)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Combat trigger dependency withdrawn"])
                denied = build_verified_capability_registry(
                    raw, declaration_source=declarations, discovered_test_ids=known)
                ir = compile_oracle_card(record, capability_registry=denied, capability_profile=profile)
                nodes = {n.node_id: n for n in ir.faces[0].nodes}
                for ability, owners in expected.items():
                    program = programs[ability]
                    self.assertEqual(owners, set(program.capability_dependencies))
                    node = nodes[ability.removeprefix("trigger:")]
                    if owner not in owners:
                        if owner.startswith(("trigger.attack.self_power_", "trigger.combat_damage.player_sacrifice_")):
                            self.assertTrue(node.exact, ir.material_residuals)
                        continue
                    self.assertFalse(node.exact)
                    blockers = {b for r in ir.material_residuals if r.residual_id in node.residual_ids
                                for b in r.blockers}
                    self.assertIn("capability:status:" + owner + ":blocked", blockers)
                    self.assertFalse(any("unverified" in b for b in blockers))
                    deps = tuple(c for c in program.capability_dependencies if c != owner)
                    stripped = replace(program, capability_dependencies=deps,
                                       capability_closure=self.registry.closure(deps, profile=profile).to_dict())
                    bound = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile=profile)
                    self.assertFalse(bound["strict"])
                    self.assertIn("capability:undeclared_runtime_dependency:" + owner, bound["blockers"])

    def test_combat_artifact_unblocked_treasure_activation_is_single_use(self):
        game, source = self._combat_artifact_game(5088695)
        hidden = self.add(game.engine, "Sol Ring", seat="B", zone="hand", ref="hidden-defender-ring")
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        game = self.replay(game, load=True)
        for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(viewer, full=True)))
        self.resolve_top(game)
        self.assertEqual(3, game.engine._numeric_stat(source.object_id, "power"))
        self.until(game, lambda s: self.trigger_count(s, source) == 1)
        self.assertEqual(37, game.state.players["B"].life)
        self.assertIsNone(self.resolve(game))
        treasure, = self._treasures(game)
        self.assertEqual("A", treasure.controller)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = [r for r in actions if r["id"].startswith("activate:" + treasure.ref + ":")]
        command = {"action_id": offer["id"], "mana_output": {"G": 1}, "pay": "auto"}
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:B", command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertFalse(self._treasures(game))
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertFalse(game.state.stack)
        paid = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:A", command)
        self.assertEqual(paid, authoritative_state_hash(game.state))
        self.replay(game, load=True)

    def _combat_artifact_game(self, seed):
        self.use_selected_catalog()
        game = self.session(seed)
        source = self.add(game.engine, "Killmonger, Ruthless Usurper", ref="artifact-attacker")
        source.acquired_control_turn_count = -1
        return game, source

    def _treasures(self, game):
        return [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"
                and "Treasure" in game.engine._effective_card_data(c)["name"]]

    def test_combat_artifact_choice_order_privacy_and_expiry(self):
        game, source = self._combat_artifact_game(5088691)
        other = self.add(game.engine, "Grizzly Bears")
        other.acquired_control_turn_count = -1
        ring = self.add(game.engine, "Sol Ring", seat="B")
        spare = self.add(game.engine, "Phyrexian Walker", seat="B")
        offseat = self.add(game.engine, "Sol Ring", seat="C", ref="other-defender-ring")
        self.add(game.engine, "Sol Ring", seat="A", ref="attacker-ring")
        hidden = self.add(game.engine, "Sol Ring", seat="B", zone="hand", ref="private-ring")
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B"), (other, "C")])
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual(5, game.engine._numeric_stat(source.object_id, "power"), "defender count")
        self.assertEqual(3, game.engine._numeric_stat(source.object_id, "toughness"))
        self.until(game, lambda s: self.trigger_count(s, source) == 1)
        self.assertEqual((35, 38), tuple(game.state.players[seat].life for seat in "BC"))
        decision = self.resolve(game)
        self.assertIsNotNone(decision, "missing sacrifice choice")
        self.assertEqual(("choice.apnap", ["B"]), (decision.kind, decision.actors))
        self.assertFalse(self._treasures(game))
        options = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        self.assertEqual({ring.ref, spare.ref}, set(options))
        for seat in "ACD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(hidden.ref, json.dumps(packet))
        for seat, refs in (("C", [ring.ref]), ("B", []), ("B", [offseat.ref]),
                           ("B", [hidden.ref]), ("B", [spare.ref, spare.ref]), ("B", ["stale-ref"])):
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose", "cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "cards": [ring.ref]}
        from unittest.mock import patch
        from quorune.errors import GameRuleError

        before = authoritative_state_hash(game.state)
        observed = []

        def fail_before_treasure(engine, controller, *, name, **kwargs):
            observed.append((engine.state.cards[ring.object_id].zone, controller, name))
            raise GameRuleError("Injected failure after artifact sacrifice")

        with patch.object(type(game.engine), "create_token", new=fail_before_treasure):
            scenario.rejected_action(self, game.act, "pilot:B", command)
        self.assertEqual([("graveyard", "A", "Treasure Token")], observed)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual("battlefield", game.state.cards[ring.object_id].zone)
        self.assertFalse(self._treasures(game))
        self.assertEqual(["pilot:B"], game.pending_principals())
        retry = game.packet("pilot:B", full=True)["decision"]
        self.assertEqual(set(options), set(retry["ctx"]["options"]))
        for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            view = game.packet(viewer, full=True)
            self.assertIsNone(view["decision"])
            self.assertNotIn(hidden.ref, json.dumps(view))
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:B", command)
        self.assertEqual("graveyard", game.state.cards[ring.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[spare.object_id].zone)
        self.assertEqual(["A"], [card.controller for card in self._treasures(game)])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(5, game.engine._numeric_stat(source.object_id, "power"))
        turn = game.state.turn_sequence
        self.until(game, lambda s: s.state.turn_sequence > turn)
        self.assertEqual(3, game.engine._numeric_stat(source.object_id, "power"))
        self.replay(game, load=True)

    def test_combat_artifact_trample_and_empty_sacrifice(self):
        game, source = self._combat_artifact_game(5088692)
        blocker = self.add(game.engine, "Phyrexian Walker", seat="B")
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        self.resolve_top(game)
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": "block", "blocks": {blocker.ref: source.ref}})
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.damage")
        command = {"action_id": "assign_damage", "assignments": [
            {"source": source.ref, "target": blocker.ref, "amount": 3},
            {"source": source.ref, "target": "B", "amount": 1},
        ]}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.until(game, lambda s: self.trigger_count(s, source) == 1)
        self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)
        self.assertEqual(39, game.state.players["B"].life)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["A"], [card.controller for card in self._treasures(game)], "empty sacrifice")
        self.replay(game, load=True)

    def test_combat_artifact_planeswalker_is_not_a_damaged_player(self):
        game, source = self._combat_artifact_game(5088693)
        walker = self.add(game.engine, "Ral, Caller of Storms", seat="C")
        walker.counters["loyalty"] = 5
        self.add(game.engine, "Sol Ring", seat="D")
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, walker.ref)])
        self.resolve_top(game)
        self.assertEqual(3, game.engine._numeric_stat(source.object_id, "power"))
        self.until(game, lambda s: s.state.cards[walker.object_id].counters["loyalty"] == 2)
        self.assertEqual(40, game.state.players["C"].life)
        self.assertFalse(self.trigger_count(game, source))
        self.assertFalse(self._treasures(game))
        self.replay(game, load=True)

    def test_attacking_planeswalker_counts_only_its_controllers_artifacts(self):
        game, source = self._combat_artifact_game(5088699)
        walker = self.add(game.engine, "Ral, Caller of Storms", seat="C")
        walker.counters["loyalty"] = 5
        self.add(game.engine, "Sol Ring", seat="C", ref="defender-ring")
        self.add(game.engine, "Sol Ring", seat="B", ref="bystander-ring")
        self.add(game.engine, "Phyrexian Walker", seat="B", ref="bystander-artifact")
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, walker.ref)])
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.until(game, lambda s: s.state.cards[walker.object_id].counters["loyalty"] == 1)
        self.assertEqual(40, game.state.players["C"].life)
        self.assertFalse(self.trigger_count(game, source))
        self.assertFalse(self._treasures(game))
        self.replay(game, load=True)

    def test_combat_artifact_reselected_defender_survives_combat_removal(self):
        # CR 508.5 and 508.7. B has the Signpost, C has two artifacts, D has none.
        for removed in (False, True):
            with self.subTest(removed=removed):
                game, source = self._combat_artifact_game(5088700 + removed)
                signpost = self.add(game.engine, "Misleading Signpost", seat="B", zone="hand")
                theft = self.add(game.engine, "Word of Seizing", seat="D", zone="hand")
                self.add(game.engine, "Sol Ring", seat="C")
                self.add(game.engine, "Phyrexian Walker", seat="C")
                for n in range(3):
                    self.add(game.engine, "Island", seat="B", ref=f"signpost-land-{n}")
                for n in range(5):
                    self.add(game.engine, "Mountain", seat="D", ref=f"theft-land-{n}")
                scenario.prepare_checkpoint(self, game, source, signpost, theft)
                identity = source.logical_object_id
                self.attack(game, [(source, "B")])
                self.assertEqual(1, self.trigger_count(game, source))
                self.cast(game, "B", signpost)
                self.assertEqual("semantic.target", self.resolve(game).kind)
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "choose", "targets": [source.ref],
                })
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "choose", "choice": "C"})
                self.assertEqual("C", game.state.combat.attackers[source.object_id])
                if removed:
                    self.cast(game, "D", theft, [source.ref])
                    self.resolve_top(game)
                    self.assertNotIn(source.object_id, game.state.combat.attackers)
                    self.assertEqual("D", game.state.cards[source.object_id].controller)
                game = self.replay(game, load=True)
                self.assertEqual(identity, game.state.cards[source.object_id].logical_object_id)
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual(3, game.engine._numeric_stat(source.object_id, "power"))
                self.resolve_top(game)
                self.assertEqual(5, game.engine._numeric_stat(source.object_id, "power"))
                self.assertEqual(3, game.engine._numeric_stat(source.object_id, "toughness"))
                self.replay(game, load=True)

    def test_combat_artifact_wrong_count_mutant_is_detected(self):
        from unittest.mock import patch

        with patch("quorune.rules.defending_artifact_damage._artifact_count", return_value=1):
            with self.assertRaisesRegex(AssertionError, "defender count"):
                self.test_combat_artifact_choice_order_privacy_and_expiry()


    def test_combat_artifact_omitted_choice_mutant_is_detected(self):
        from unittest.mock import patch

        with patch("quorune.rules.defending_artifact_damage.bind_combat_sacrifice", return_value=None):
            with self.assertRaisesRegex(AssertionError, "missing sacrifice choice"):
                self.test_combat_artifact_choice_order_privacy_and_expiry()

    def test_combat_artifact_response_checks_live_count_and_attacker_incarnation(self):
        for response in ("Cloudshift", "Disenchant"):
            with self.subTest(response=response):
                game, source = self._combat_artifact_game(5088694)
                artifact = self.add(game.engine, "Sol Ring", seat="B")
                spell = self.add(game.engine, response, zone="hand")
                self.add(game.engine, "Plains", ref="first-white")
                self.add(game.engine, "Plains", ref="second-white")
                scenario.prepare_checkpoint(self, game, source)
                incarnation = source.logical_object_id
                self.attack(game, [(source, "B")])
                self.assertEqual(1, self.trigger_count(game, source))
                target = source if response == "Cloudshift" else artifact
                self.cast(game, "A", spell, [target.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                if response == "Cloudshift":
                    self.assertNotEqual(incarnation, game.state.cards[source.object_id].logical_object_id)
                else:
                    self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
                self.assertEqual(3, game.engine._numeric_stat(source.object_id, "power"))
                self.replay(game, load=True)

    def test_combat_sacrifice_cannot_fall_back_after_losing_its_owner(self):
        from types import SimpleNamespace
        from quorune.event_player_result_values import DamagedPlayerArtifactObservation
        from quorune.rules import defending_artifact_damage as owner

        (choice, token), required, _ = owner.sacrifice_and_treasure()
        stripped = SimpleNamespace(
            capability_dependencies=tuple(k for k in required if k != owner.SACRIFICE_CAPABILITY),
            provenance={"template_id": owner.SACRIFICE_TEMPLATE},
            effects=(choice, token),
        )
        sealed = DamagedPlayerArtifactObservation("B", "combat-1").to_dict()
        context = {"combat_sacrifice_observation": sealed, "event": "damage.dealt",
                   "player": "B", "target": "B", "target_kind": "player", "combat": True,
                   "amount": 3, "event_id": "combat-1", "currently_resolving": True}
        item = SimpleNamespace(kind="triggered_ability", semantic_key="damage", context=context)
        host = SimpleNamespace(semantics={})
        with self.assertRaisesRegex(ValueError, "lost its combat authority"):
            owner.bind_damage(host, item, choice)
        host.semantics["damage"] = stripped
        with self.assertRaisesRegex(ValueError, "lost its combat authority"):
            owner.bind_damage(host, item, choice)
        del context["combat_sacrifice_observation"]
        with self.assertRaisesRegex(ValueError, "lost its combat authority"):
            owner.bind_damage(host, item, choice)
        host.semantics["damage"] = SimpleNamespace(capability_dependencies=(), provenance={}, effects=(choice,))
        self.assertIs(choice, owner.bind_damage(host, item, choice))

    def test_combat_artifact_rejects_mutated_trigger_and_effect_order(self):
        self.use_selected_catalog()
        from quorune.oracle_ir import generated_programs
        from quorune.rules.defending_artifact_damage import combat_artifact_dependencies

        programs = generated_programs(self.db, self.db.lookup("Killmonger, Ruthless Usurper"),
                                      capability_registry=self.registry, capability_profile="commander_review")
        attack, = [p for p in programs if p.event == "creature.attacks"]
        damage, = [p for p in programs if p.event == "damage.dealt.self"]
        for original in (attack, damage):
            self.assertTrue(combat_artifact_dependencies(original))
            with self.assertRaises(ValueError):
                combat_artifact_dependencies(replace(original, event_condition=None))
        for effects in (damage.effects[::-1], damage.effects[:1],
                        ({**damage.effects[0], "players": ["$controller"]}, damage.effects[1]),
                        (damage.effects[0], {**damage.effects[1], "quantity": True})):
            with self.subTest(effects=effects), self.assertRaises(ValueError):
                combat_artifact_dependencies(replace(damage, effects=effects))
