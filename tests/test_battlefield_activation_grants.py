import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.activation.battlefield_grants import BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticRegistry
from quorune.semantic_runtime.context import SemanticNodeError
from scripts.build_test_database import build_fixture_database


SOURCE = 'Marvin, Murderous Mimic'
PROFILE = 'commander_review'
GRANT_PREFIX = 'battlefield-creature:'


class BattlefieldActivationGrantTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / 'battlefield-creature-grants.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures' / name for name in (
            'battlefield-activation-grant-cards.json', 'bound-effect-program-cards.json',
            'activation-view-equivalence-cards.json', 'public-value-cost-cards.json',
            'activation-public-state-cards.json', 'bound-static-declaration-cards.json',
            'granted-death-return-cards.json', 'composite-quoted-grant-cards.json', 'activated-self-transform-cards.json',
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = 'Generic Bound Commander'
        cls.deck = DeckDefinition('Live battlefield ability grants', [
            DeckEntry(commander, 1, 'commander'), DeckEntry('Generic Bound Plains', 30),
        ], [commander])

    def grants(self, game, recipient):
        live = game.state.cards[recipient.object_id]
        return [ability for ability in game.engine._activated_abilities(live)
                if ability.ability_id.startswith(GRANT_PREFIX)]

    def options(self, game, seat, recipient):
        self.priority(game, seat)
        rows = game.packet(f'pilot:{seat}', full=True)['decision']['ctx']['legal']['actions']
        prefix = f'activate:{recipient.ref}:{GRANT_PREFIX}'
        return [row for row in rows if row['id'].startswith(prefix)]

    def accept(self, game, seat, action, **kwargs):
        result = game.act(f'pilot:{seat}', {'action_id':action,'pay':'auto',**kwargs})
        self.assertTrue(result.ok, result.summary)

    def test_exact_source_contract_and_malformed_handler_fail_closed(self):
        source = self.db.lookup(SOURCE, fuzzy=False)
        options = {'capability_registry':self.registry, 'capability_profile':PROFILE}
        exact = compile_oracle_card(source, **options)
        self.assertEqual('exact',exact.status,exact.material_residuals)
        node, = exact.faces[0].nodes
        self.assertEqual('characteristics.evaluate', node.event)
        self.assertEqual(source.oracle_text[node.span.start:node.span.end],node.text)
        whole = compile_best_available_card_program(self.db,source,semantic_registry=SemanticRegistry(),**options)
        result = bind_card_program_runtime(whole,capability_registry=self.registry,profile=PROFILE)
        self.assertTrue(result['strict_capability_ready'], result['blockers'])
        program, = whole.abilities
        with self.assertRaisesRegex(SemanticNodeError, 'closed static descriptor'):
            replace(program, handlers=[{**program.handlers[0], 'extra': True}])
        omitted = replace(program,capability_dependencies=(),capability_closure=None)
        report = bind_semantic_program_runtime(omitted,capability_registry=self.registry,profile=PROFILE)
        self.assertIn('capability:undeclared_runtime_dependency:'+BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY,report['blockers'])
        for text in (source.oracle_text.replace('you control', 'opponents control'),
                     source.oracle_text.replace("don't have the same name", 'have the same name')):
            opened=replace(source,oracle_text=text)
            self.assertNotEqual('exact',compile_oracle_card(opened,**options).status)
        with patch('quorune.compiler.battlefield_activation_grant_nodes.battlefield_activation_grant_node', return_value=None):
            self.assertFalse(compile_oracle_card(source,**options).faces[0].nodes[0].exact)

    def test_distinct_life_and_mana_costs_use_recipient_and_current_donor_names(self):
        game = self.session(6612601)
        engine = game.engine
        marvin = self.add(engine, SOURCE)
        first = self.add(engine, 'Llanowar Elves', ref='eligible-elf-one')
        second = self.add(engine, 'Llanowar Elves', ref='eligible-elf-two')
        same_name = self.add(engine, 'Llanowar Elves', ref='same-name-donor')
        opponent = self.add(engine, 'Llanowar Elves', seat='B', ref='opponent-elf')
        frog = self.add(engine, 'Spore Frog')
        self.assert_closed(game,marvin)
        first.tapped = second.tapped = True
        same_name.annotations['copy_overrides'] = {**engine._copyable_characteristics(same_name), 'name':SOURCE}
        marvin.acquired_control_turn_count = game.state.players['A'].turns_begun
        self.prepare(game)
        self.checkpoint(game)
        grants = self.grants(game,marvin)
        self.assertEqual(2,len([ability for ability in grants if ability.mana_ability]))
        self.assertEqual(3,len({ability.ability_id for ability in grants}))
        offered = self.options(game,'A',marvin)
        self.assertEqual([f'activate:{marvin.ref}:{next(a.ability_id for a in grants if a.sacrifice_source)}'],
                         [row['id'] for row in offered])
        before = authoritative_state_hash(game.state)
        illegal = f'activate:{marvin.ref}:{next(a.ability_id for a in grants if a.mana_ability)}'
        self.assertFalse(game.act('pilot:A',{'action_id':illegal}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state))
        self.accept(game,'A',offered[0]['id'])
        self.assertEqual('graveyard',game.state.cards[marvin.object_id].zone)
        self.assertEqual('battlefield',game.state.cards[frog.object_id].zone)
        game = self.replay(game,load=True)
        self.resolve_top(game)
        self.replay(game)

    def test_inherited_mana_taps_the_recipient_and_preserves_actor_permission(self):
        game = self.session(6612602)
        engine=game.engine
        marvin = self.add(engine, SOURCE)
        marvin.acquired_control_turn_count = -1
        elf = self.add(engine, 'Llanowar Elves')
        elf.tapped = True
        self.assert_closed(game,marvin)
        self.prepare(game)
        self.checkpoint(game)
        ability, = self.grants(game,marvin)
        self.assertTrue(ability.tap_source)
        opponent_offer = self.options(game,'B',marvin)
        self.assertEqual([],opponent_offer)
        offer, = self.options(game,'A',marvin)
        self.accept(game,'A',offer['id'])
        self.assertEqual(1,game.state.players['A'].mana_pool['G'])
        self.assertEqual(0,game.state.players['B'].mana_pool['G'])
        self.assertTrue(game.state.cards[marvin.object_id].tapped)
        self.assertTrue(game.state.cards[elf.object_id].tapped)
        event = next(item for item in reversed(game.state.events) if item.code == 'mana.ability')
        self.assertEqual(marvin.ref,event.details['source'])
        self.replay(game,load=True)

    def test_paid_grant_resolves_after_donor_leaves_without_a_stale_new_offer(self):
        game = self.session(6612603)
        engine = game.engine
        marvin = self.add(engine,SOURCE)
        hydra = self.add(engine,'Feral Hydra')
        hydra.counters['+1/+1'] = 1
        bounce = self.add(engine,'Unsummon',seat='C',zone='hand')
        self.assert_closed(game,marvin)
        self.prepare(game,actor='B',active='B',mana={'C':3})
        game.state.players['C'].mana_pool['U'] = 1
        self.checkpoint(game)
        donor_ability, = engine._activated_abilities(hydra)
        offer, = self.options(game,'B',marvin)
        self.accept(game,'B',offer['id'])
        pending, = game.state.stack
        self.assertEqual('B',pending.controller)
        self.assertEqual('A',game.state.cards[marvin.object_id].controller)
        self.assertEqual((marvin.object_id,engine._semantic_key_for_ability(hydra,donor_ability)),
                         (pending.source_object_id,pending.semantic_key))
        self.cast_for(game,'C',bounce,[hydra.ref])
        self.resolve_top(game)
        self.assertEqual('hand',game.state.cards[hydra.object_id].zone)
        self.assertEqual([],self.grants(game,marvin))
        self.priority(game,'B')
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act('pilot:B',{'action_id':offer['id'],'pay':'auto'}).ok)
        self.assertEqual(before,authoritative_state_hash(game.state))
        game = self.replay(game,load=True)
        self.resolve_top(game)
        self.assertEqual({'+1/+1':1},game.state.cards[marvin.object_id].counters)
        self.assertEqual({},game.state.cards[hydra.object_id].counters)
        self.replay(game)

    def test_control_and_ability_loss_remove_live_donors_and_recipient_grants(self):
        for effect in ('Act of Treason',"Kasmina's Transmutation"):
            with self.subTest(effect=effect):
                game = self.session(6612604 + int(effect.startswith('Kasmina')))
                engine = game.engine
                marvin = self.add(engine,SOURCE)
                hydra = self.add(engine,'Feral Hydra')
                hydra.counters['+1/+1']=1
                response = self.add(engine,effect,seat='B',zone='hand')
                self.assert_closed(game,marvin)
                self.assert_closed(game,response)
                self.prepare(game,actor='B',active='B',mana={'C':5,'R':1,'U':1})
                self.checkpoint(game)
                self.assertEqual(1,len(self.grants(game,marvin)))
                self.cast_for(game,'B',response,[hydra.ref])
                self.resolve_top(game)
                self.assertEqual([],self.grants(game,marvin))
                self.replay(game,load=True)

    def test_live_dependency_order_uses_donor_compatibility_and_terminates_cycles(self):
        for earlier_is_creature in (True,False):
            with self.subTest(earlier_is_creature=earlier_is_creature):
                game = self.session(6612606 + earlier_is_creature)
                engine = game.engine
                first = self.add(engine,SOURCE,ref='first-activation-grantee')
                second = self.add(engine,SOURCE,ref='second-activation-grantee')
                elf = self.add(engine,'Llanowar Elves')
                elf.tapped = True
                first.acquired_control_turn_count = second.acquired_control_turn_count = -1
                self.assert_closed(game,first)
                # Seed a named copy in the replay checkpoint. Its copiable static
                # component is identical; its current name and timestamp differ.
                copy = engine._copyable_characteristics(first)
                second.annotations['copy_overrides'] = {**copy,'name':'Other name fixture', 'type_line':'Artifact Creature — Toy'}
                if not earlier_is_creature:
                    aura = self.add(engine,'One with the Stars',zone='hand')
                self.prepare(game,mana={'C':3,'U':1})
                self.checkpoint(game)
                if not earlier_is_creature:
                    self.cast_for(game,'A',aura,[first.ref])
                    self.resolve_top(game)
                many, few = ((second,first) if earlier_is_creature else (first,second))
                self.assertEqual(1,len(self.grants(game,few)))
                grants = self.grants(game,many)
                self.assertEqual(2,len(grants))
                self.assertEqual(2,len({ability.ability_id for ability in grants}))
                self.assertTrue(all(ability.mana_ability for ability in grants))
                refreshed = self.grants(game,many)
                self.assertEqual([ability.ability_id for ability in grants],
                                 [ability.ability_id for ability in refreshed])
                offer = self.options(game,'A',many)[0]
                self.accept(game,'A',offer['id'])
                self.assertEqual(1,game.state.players['A'].mana_pool['G'])
                self.assertTrue(game.state.cards[many.object_id].tapped)
                self.assertFalse(game.state.cards[few.object_id].tapped)
                self.replay(game,load=True)

    def test_live_donor_reads_existing_layer_six_activated_grants(self):
        game = self.session(6612609)
        engine = game.engine
        marvin = self.add(engine,SOURCE)
        marvin.acquired_control_turn_count = -1
        donor = self.add(engine,'Memnite')
        equipment = self.add(engine,"Wolfhunter's Quiver")
        self.assert_closed(game,marvin)
        self.assert_closed(game,equipment)
        self.prepare(game,mana={'C':5})
        self.checkpoint(game)
        self.assertEqual([],self.grants(game,marvin))
        equips = [row for row in game.packet('pilot:A',full=True)['decision']['ctx']['legal']['actions']
                  if row['id'].startswith(f'activate:{equipment.ref}:')]
        equip, = [row for row in equips if donor.ref in row.get('target_schema',{}).get('legal_refs',())]
        self.accept(game,'A',equip['id'],targets=[donor.ref])
        self.resolve_top(game)
        grants = self.grants(game,marvin)
        self.assertEqual(2,len(grants))
        offer, = [row for row in self.options(game,'A',marvin)
                  if 'B' in row.get('target_schema',{}).get('legal_refs',())]
        self.accept(game,'A',offer['id'],targets=['B'])
        self.resolve_top(game)
        self.assertEqual(39,game.state.players['B'].life)
        self.assertTrue(game.state.cards[marvin.object_id].tapped)
        self.assertFalse(game.state.cards[donor.object_id].tapped)
        self.replay(game,load=True)


class GraveyardCreatureActivationGrantTests(InheritedNativeFixture, unittest.TestCase):
    source = "Necrotic Ooze"
    grant_prefix = "graveyard-creature:"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "all-graveyards-creature-grants.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "battlefield-activation-grant-cards.json", "bound-effect-program-cards.json",
            "static-incarnation-prevention-cards.json", "rakdos-charm-cards.json",
            "different-name-creature-search-cards.json", "self-zone-move-cards.json",
            "targeted-same-turn-graveyard-return-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Graveyard creature ability grants", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    accept = BattlefieldActivationGrantTests.accept

    def options(self, game, seat, recipient):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        prefix = f"activate:{recipient.ref}:{self.grant_prefix}"
        return [row for row in actions if row["id"].startswith(prefix)]

    def test_original_graveyard_static_binds_and_malformed_domain_fails_closed(self):
        from quorune.rules.activation.battlefield_grants import GRAVEYARD_CREATURE_ACTIVATION_GRANT_CAPABILITY

        record = self.db.lookup(self.source, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual("characteristics.evaluate", node.event)
        self.assertEqual(record.oracle_text, node.text)
        card = compile_best_available_card_program(self.db, record, semantic_registry=SemanticRegistry(), **options)
        report = bind_card_program_runtime(card, capability_registry=self.registry, profile=PROFILE)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = card.abilities
        with self.assertRaisesRegex(SemanticNodeError, "closed static descriptor"):
            replace(program, handlers=[{**program.handlers[0], "zones": ["exile"]}])
        omitted = replace(program, capability_dependencies=(), capability_closure=None)
        receipt = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile=PROFILE)
        self.assertIn("capability:undeclared_runtime_dependency:" + GRAVEYARD_CREATURE_ACTIVATION_GRANT_CAPABILITY,
                      receipt["blockers"])
        for suspect in ("all graveyards", "all creature cards", "all activated abilities"):
            bad = {"all graveyards": "your graveyard", "all creature cards": "all cards",
                   "all activated abilities": "all abilities"}[suspect]
            with self.subTest(bad=bad):
                changed = replace(record, oracle_text=record.oracle_text.replace(suspect, bad))
                self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
        with patch("quorune.compiler.battlefield_activation_grant_nodes.battlefield_activation_grant_node", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_ooze_uses_all_graveyards_without_inheriting_state_triggers(self):
        import json

        game = self.session(613161001)
        host = game.engine
        ooze = self.add(host, self.source)
        ooze.acquired_control_turn_count = -1
        inactive_ooze = self.add(host, self.source, zone="graveyard", ref="inactive-ooze")
        elf = self.add(host, "Llanowar Elves", seat="C", zone="graveyard")
        donor = self.add(host, "Phyrexian Devourer", seat="B", zone="graveyard")
        self.add(host, "Sol Ring", seat="D", zone="graveyard")
        self.add(host, "Reassembling Skeleton", zone="graveyard")
        self.add(host, "Phyrexian Devourer", seat="D", zone="exile", ref="exile-not-donor")
        top = self.add(host, "Phyrexian Devourer", zone="library", ref="ooze-top-six")
        for card in (ooze, donor, elf):
            self.assert_closed(game, card)
        self.prepare(game, mana={})
        self.checkpoint(game)

        self.assertEqual((), host._activated_abilities(inactive_ooze))
        options = self.options(game, "A", ooze)
        self.assertEqual(2, len(options))
        self.assertNotIn(top.ref, json.dumps(options))
        abilities = {ability.ability_id: ability for ability in host._activated_abilities(ooze)}
        offered = {abilities[row["id"].removeprefix("activate:" + ooze.ref + ":")].mana_ability: row for row in options}
        self.accept(game, "A", offered[True]["id"])
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertTrue(game.state.cards[ooze.object_id].tapped)
        self.assertFalse(game.state.cards[elf.object_id].tapped)
        price, = self.options(game, "A", ooze)
        self.assertEqual(offered[False]["id"], price["id"])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": price["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.accept(game, "A", price["id"])
        self.assertEqual("exile", game.state.cards[top.object_id].zone)
        self.assertEqual(4, game.engine._numeric_stat(ooze.object_id, "power"))
        self.assertEqual("graveyard", game.state.cards[donor.object_id].zone)
        pending, = game.state.stack
        self.assertEqual(ooze.object_id, pending.source_object_id)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(10, game.engine._numeric_stat(ooze.object_id, "power"))
        self.assertEqual("battlefield", game.state.cards[ooze.object_id].zone)
        self.assertEqual([], game.state.stack)
        self.replay(game, load=True)

    def test_actual_ooze_stale_offer_disappears_and_paid_occurrence_survives_donor_exile(self):
        game = self.session(613161002)
        host = game.engine
        ooze = self.add(host, self.source)
        donor = self.add(host, "Phyrexian Devourer", seat="B", zone="graveyard")
        next_card = self.add(host, "Generic Bound Plains", zone="library", ref="ooze-later-card")
        top = self.add(host, "Phyrexian Devourer", zone="library", ref="ooze-paid-card")
        cremate = self.add(host, "Cremate", seat="B", zone="hand")
        for card in (ooze, donor, cremate):
            self.assert_closed(game, card)
        self.prepare(game, mana={})
        game.state.players["B"].mana_pool["B"] = 1
        self.checkpoint(game)

        offer, = self.options(game, "A", ooze)
        self.accept(game, "A", offer["id"])
        self.assertEqual("exile", game.state.cards[top.object_id].zone)
        self.cast_for(game, "B", cremate, [donor.ref])
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[donor.object_id].zone)
        self.assertEqual([], self.options(game, "A", ooze))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual("library", game.state.cards[next_card.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual({"+1/+1": 6}, game.state.cards[ooze.object_id].counters)
        self.assertEqual("battlefield", game.state.cards[ooze.object_id].zone)
        self.assertEqual([], game.state.stack)
        self.replay(game, load=True)


DRANA = "Drana and Linvala"
DRANA_PREFIX = "opponent-creature:"


class OpponentCreatureActivationGrantTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "drana-linvala.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/drana-linvala-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Opposing creature activations", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def send(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def start(self, game, source, *, mana=None, other_mana=None):
        self.assert_closed(game, source)
        source.acquired_control_turn_count = -1
        self.prepare(game, active="A", actor="A", mana=mana or {})
        game.state.config.semantic_policy = "trusted_only"
        for seat, amount in (other_mana or {}).items():
            game.state.players[seat].mana_pool.update(amount)
        self.checkpoint(game)

    def grants(self, game, recipient):
        return tuple(ability for ability in game.engine._activated_abilities(game.state.cards[recipient.object_id])
                     if ability.ability_id.startswith(DRANA_PREFIX))

    def rows(self, game, seat):
        packet = game.packet(f"pilot:{seat}", full=True)
        return packet["decision"]["ctx"]["legal"]["actions"]

    @staticmethod
    def command(source, ability, **args):
        return {"action_id": f"activate:{source.ref}:{ability.ability_id}", **args}

    def test_actual_payer_rebinds_named_and_colored_cost_and_keeps_announced_source_after_removal(self):
        from quorune.mana_restrictions import ability_mana_spend_context, mana_restriction_allows
        from quorune.semantic_runtime.mana_spending import current_mana_spending_policy

        game = self.session(1564001)
        source = self.add(game.engine, DRANA)
        shivan = self.add(game.engine, "Shivan Dragon", seat="B")
        own = self.add(game.engine, "Shivan Dragon", ref="drana-own-dragon")
        marvin = self.add(game.engine, SOURCE)
        kamahl = self.add(game.engine, "Kamahl, Pit Fighter", seat="C")
        grave = self.add(game.engine, "Kamahl, Pit Fighter", seat="D", zone="graveyard", ref="drana-graveyard")
        hidden = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="drana-hidden-fourth")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        seize = self.add(game.engine, "Word of Seizing", seat="B", zone="hand")
        for card in (shivan, own, kamahl, bounce, marvin, seize):
            self.assert_closed(game, card)
        self.start(game, source, mana={"C": 1}, other_mana={"B": {"C": 3, "R": 2, "U": 1}})
        self.assertTrue({"flying", "vigilance"} <= game.engine._combat_keywords(source))
        self.assertNotIn("haste", game.engine._combat_keywords(source))
        (pump,) = [ability for ability in self.grants(game, source) if ability.mana.get("R") == 1]
        (ping,) = [ability for ability in self.grants(game, source) if "3 damage" in ability.oracle_line]
        self.assertEqual(2, len(self.grants(game, source)))
        self.assertEqual("graveyard", game.state.cards[grave.object_id].zone)
        context = ability_mana_spend_context("Legendary Creature — Vampire Angel", source_zone="battlefield",
                                            activation_id=pump.ability_id, payer="A")
        policy = current_mana_spending_policy(game.engine, "A", context)
        self.assertTrue(policy.permits("C", "R"))
        self.assertFalse(policy.permits("W", "C"))
        self.assertIsNone(current_mana_spending_policy(game.engine, "B", context))
        self.assertFalse(mana_restriction_allows("artifact_spell_or_ability", context))

        ordinary, = game.engine._activated_abilities(own)
        bought = self.command(source, pump, pay="manual", payment={"C": 1})
        self.assertIn(bought["action_id"], {row["id"] for row in self.rows(game, "A")})
        self.send(game, "A", self.command(own, ordinary, pay="manual", payment={"C": 1}), valid=False)
        indirectly_granted, = [ability for ability in game.engine._activated_abilities(marvin)
                               if ":opponent-creature:" in ability.ability_id and ability.mana.get("R") == 1]
        self.send(game, "A", self.command(marvin, indirectly_granted, pay="manual", payment={"C": 1}), valid=False)
        self.send(game, "B", bought, valid=False)
        self.send(game, "A", bought)
        self.assertEqual(0, game.state.players["A"].mana_pool["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 5, 5), tuple(game.engine._numeric_stat(card.object_id, "power") for card in (source, shivan, own)))
        self.send(game, "A", self.command(source, ping, targets=["D"]))
        pending, = game.state.stack
        self.assertEqual(("A", source.object_id), (pending.controller, pending.source_object_id))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.cards[kamahl.object_id].tapped)
        self.cast_for(game, "B", seize, [source.ref], reserve={"U": 1})
        self.resolve_top(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertEqual("A", game.state.stack[-1].controller)
        self.cast_for(game, "B", bounce, [kamahl.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[kamahl.object_id].zone)
        self.assertNotIn(ping.ability_id, {ability.ability_id for ability in self.grants(game, source)})
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(37, game.state.players["D"].life)
        self.assertEqual([40, 40, 40], [game.state.players[seat].life for seat in "ABC"])
        for seat in "ABC":
            self.assertNotIn(hidden.ref, json.dumps(game.packet(f"pilot:{seat}", full=True)))
        self.replay(game, load=True)

    def test_inspection_prioritizes_shared_loyalty_use_over_timing_and_cost(self):
        game = self.session(1564012)
        walker = self.add(game.engine, "Jace Beleren")
        walker.counters["loyalty"] = 3
        self.start(game, walker)

        def inspect():
            card = game.state.cards[walker.object_id]
            rows = game.projector._obj(card, "pilot:A")["activation_rows"]
            self.assertEqual(3, len(rows))
            return {row["ref"]: row for row in rows}

        catalog = game.engine._activated_abilities(walker)
        plus, = (ability for ability in catalog if ability.loyalty_delta == 2)
        ultimate, = (ability for ability in catalog if ability.loyalty_delta == -10)
        before = inspect()
        self.assertTrue(before[plus.ability_id]["queueable"])
        self.assertEqual("Not enough loyalty counters", before[ultimate.ability_id]["reason"])
        self.send(game, "A", self.command(walker, plus))
        for row in inspect().values():
            self.assertEqual("Loyalty ability already used this turn", row["reason"])
            self.assertFalse(row["queueable"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"Loyalty ability already used this turn"}, {row["reason"] for row in inspect().values()})

    def test_actual_copied_and_granted_mana_and_loyalty_follow_current_creature_and_controller(self):
        from quorune.attachments import attach_objects

        game = self.session(1564002)
        source = self.add(game.engine, DRANA)
        elf = self.add(game.engine, "Llanowar Elves", seat="B")
        recipient = self.add(game.engine, "Grizzly Bears", seat="C")
        rite = self.add(game.engine, "Cryptolith Rite", seat="C")
        loot = self.add(game.engine, "Loot, the Pathfinder", seat="D")
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        luxior = self.add(game.engine, "Luxior, Giada's Gift", seat="B")
        attach_objects(game.state.cards, luxior, walker, source_timestamp=luxior.zone_timestamp, players=game.state.players)
        copy_spell = self.add(game.engine, "Cackling Counterpart", seat="B", zone="hand")
        steal = self.add(game.engine, "Word of Seizing", zone="hand")
        for card in (elf, rite, walker, luxior, copy_spell, steal, loot):
            self.assert_closed(game, card)
        self.start(game, source, mana={"C": 3, "R": 2, "W": 1}, other_mana={"B": {"C": 1, "U": 2}})
        self.assertIn("creature", game.engine._type_parts(game.engine._effective_card_data(walker)["type_line"])[0])
        inherited = self.grants(game, source)
        plus, = [ability for ability in inherited if ability.loyalty_delta == 2]
        expensive, = [ability for ability in inherited if ability.loyalty_delta == -10]
        local_elf, = [ability for ability in inherited if ability.mana_ability and "{G}" in ability.effect_text]
        self.send(game, "A", self.command(source, expensive, targets=["B"]), valid=False)
        hands = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        self.send(game, "A", self.command(source, plus))
        self.assertEqual(2, game.state.cards[source.object_id].counters["loyalty"])
        self.assertEqual(3, game.state.cards[walker.object_id].counters["loyalty"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual({seat: size + 1 for seat, size in hands.items()},
                         {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"})
        self.send(game, "A", self.command(source, plus), valid=False)

        self.cast_for(game, "B", copy_spell, [elf.ref])
        donor_ability, = game.engine._activated_abilities(elf)
        self.send(game, "B", self.command(elf, donor_ability, mana_output={"G": 1}), valid=False)
        self.resolve_top(game)
        new_elf, = [card for card in game.state.cards.values() if card.is_token and card.controller == "B"]
        self.assertIn("Llanowar Elves", game.engine.display_name(new_elf.object_id))
        self.assertEqual(2, len([ability for ability in self.grants(game, source)
                                if ability.mana_ability and "{G}" in ability.effect_text]))
        self.cast_for(game, "A", steal, [elf.ref], reserve={"W": 1})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[elf.object_id].controller)
        self.assertNotIn(local_elf.ability_id, {ability.ability_id for ability in self.grants(game, source)})
        game = self.replay(game, load=True)
        any_color, = [ability for ability in self.grants(game, source)
                      if ability.mana_ability and "any color" in ability.oracle_line]
        rite_branch = self.replay(game, load=True)
        self.send(rite_branch, "A", self.command(source, any_color, mana_output={"U": 1}))
        self.assertEqual(1, rite_branch.state.players["A"].mana_pool["U"])
        self.assertTrue(rite_branch.state.cards[source.object_id].tapped)
        self.assertFalse(rite_branch.state.cards[recipient.object_id].tapped)
        self.assertFalse(rite_branch.state.stack)
        self.replay(rite_branch, load=True)

        paid_mana, = [ability for ability in self.grants(game, source)
                      if ability.mana_ability and ability.mana.get("G") == 1]
        command = self.command(source, paid_mana, mana_output={"U": 3}, pay="manual", payment={"W": 1})
        self.send(game, "A", command)
        self.assertEqual((0, 3), tuple(game.state.players["A"].mana_pool[color] for color in ("W", "U")))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertFalse(game.state.cards[loot.object_id].tapped)
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_actual_two_recipients_apply_the_prohibition_and_ordinary_colorless_is_required(self):
        game = self.session(1564003)
        source = self.add(game.engine, DRANA)
        other_source = self.add(game.engine, DRANA, seat="B", ref="drana-opposing-recipient")
        dragon = self.add(game.engine, "Shivan Dragon", seat="C")
        displacer = self.add(game.engine, "Eldrazi Displacer", seat="D")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        for card in (other_source, dragon, displacer, bounce):
            self.assert_closed(game, card)
        self.start(game, source, mana={"U": 1, "W": 3})
        self.assertTrue(self.grants(game, source))
        self.assertTrue(self.grants(game, other_source))
        old_commands = {row["id"] for row in self.rows(game, "A")}
        self.assertFalse(any(action.startswith(f"activate:{source.ref}:") for action in old_commands))
        first = self.grants(game, source)[0]
        self.send(game, "A", self.command(source, first), valid=False)
        self.cast_for(game, "A", bounce, [other_source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[other_source.object_id].zone)
        acquired = self.grants(game, source)
        colorless, = [ability for ability in acquired if ability.mana.get("C") == 1]
        pump, = [ability for ability in acquired if ability.mana.get("R") == 1]
        self.send(game, "A", self.command(source, colorless, targets=[dragon.ref], pay="manual", payment={"W": 3}),
                  valid=False)
        self.send(game, "A", self.command(source, pump, pay="auto"))
        self.assertEqual(2, game.state.players["A"].mana_pool["W"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.replay(game, load=True)

    def test_full_printed_scope_and_spending_dependency_fail_closed(self):
        from quorune.rules.activation.battlefield_grants import OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY

        source = self.db.lookup(DRANA, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        exact = compile_oracle_card(source, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertEqual(3, len(exact.faces[0].nodes))
        keyword, prohibit, grant = exact.faces[0].nodes
        self.assertEqual("keyword_ability", keyword.kind)
        self.assertNotEqual(prohibit.handlers, grant.handlers)
        self.assertIn(OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY, grant.capability_dependencies)
        self.assertIn("mana.spending.as_though", grant.capability_dependencies)
        whole = compile_best_available_card_program(self.db, source, semantic_registry=SemanticRegistry(), **options)
        readiness = bind_card_program_runtime(whole, capability_registry=self.registry, profile=PROFILE)
        self.assertTrue(readiness["strict_capability_ready"], readiness["blockers"])
        program, = [part for part in whole.abilities if OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY in part.capability_dependencies]
        for cap in (OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY, "mana.spending.as_though"):
            kept = tuple(dependency for dependency in program.capability_dependencies if dependency != cap)
            candidate = replace(program, capability_dependencies=kept,
                                capability_closure=self.registry.closure(kept, profile=PROFILE).to_dict())
            self.assertFalse(bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile=PROFILE)["strict"])
        for original, changed in (("all activated abilities", "all abilities"), ("all creatures your opponents control",
                                  "all creatures you control"), ("mana of any color", "blue mana of any color")):
            self.assertNotEqual("exact", compile_oracle_card(
                replace(source, oracle_text=source.oracle_text.replace(original, changed)), **options).status)
        with patch("quorune.compiler.battlefield_activation_grant_nodes.battlefield_activation_grant_node", return_value=None):
            self.assertEqual(1, len(compile_oracle_card(source, **options).material_residuals))
