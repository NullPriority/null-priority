import scenario_protocol_fixture as scenario
import unittest

import test_phasing
import test_player_target_protection
import test_banding
import test_grouped_trample_damage
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.continuous_effect_state import (
    ContinuousObjectIdentity, ContinuousOperation, Layer, ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from quorune.phasing import phase_out_permanents, plan_untap_phasing
from quorune.record import authoritative_state_hash


class AttachmentScheduleTests(unittest.TestCase):
    fixture = test_phasing.PhasingRuntimeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    register_fixture_cards_on_add = True
    session = fixture.session
    add = fixture.add
    prepare = fixture.prepare
    checkpoint = fixture.checkpoint
    replay = fixture.replay
    assert_normal_admission = fixture.assert_normal_admission
    _stage_end_step = fixture._stage_end_step
    _pass_end_step = fixture._pass_end_step

    def pair(self, seed):
        game = self.session(seed)
        host = self.add(game.engine, "Generic Bound Body")
        gear = self.add(game.engine, "Bonesplitter", seat="B")
        attach_objects(game.state.cards, gear, host, source_timestamp=gear.zone_timestamp,
                       players=game.state.players)
        self.prepare(game, actor="C", active="C")
        return game, host, gear

    def phase(self, game, *cards):
        ids = tuple(ContinuousObjectIdentity(c.object_id, c.logical_object_id) for c in cards)
        affected = phase_out_permanents(game.engine, ids, actor="C", reason="attachment schedule")
        self.assertCountEqual([c.ref for c in cards], affected)

    def test_joint_direct_targets_follow_host_in_both_orders(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                game, host, gear = self.pair(268201)
                pair = (gear, host) if reverse else (host, gear)
                self.phase(game, *pair)
                self.assertTrue(gear.phasing_record.indirect)
                self.assertFalse(host.phasing_record.indirect)
                self._stage_end_step(game, "A")
                self._pass_end_step(game, "B")
                self.assertTrue(game.state.cards[gear.object_id].phased_out)
                game = self.replay(game, load=True)
                self._stage_end_step(game, "D")
                self._pass_end_step(game, "A")
                for card in pair:
                    self.assertFalse(game.state.cards[card.object_id].phased_out)
                self.assertEqual(host.object_id, game.state.cards[gear.object_id].attached_to)
                self.assertEqual(1, game.state.cards[host.object_id].attachments.count(gear.object_id))
                self.replay(game, load=True)

    def test_direct_equipment_return_distinguishes_blinked_host(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game, host, gear = self.pair(268202)
                original = host.logical_object_id
                self.phase(game, gear)
                self.assertFalse(gear.phasing_record.indirect)
                self.assertFalse(host.phased_out)
                if blink:
                    game.engine.move_card(host.object_id, "exile")
                    game.engine.move_card(host.object_id, "battlefield")
                    self.assertNotEqual(original, game.state.cards[host.object_id].logical_object_id)
                self._stage_end_step(game, "A")
                self._pass_end_step(game, "B")
                returned = game.state.cards[gear.object_id]
                self.assertFalse(returned.phased_out)
                self.assertEqual("battlefield", returned.zone)
                self.assertEqual(None if blink else host.object_id, returned.attached_to)
                self.assertEqual(int(not blink), game.state.cards[host.object_id].attachments.count(gear.object_id))
                self.replay(game, load=True)

    def test_direct_aura_losing_host_goes_to_graveyard_only_after_return(self):
        game = self.session(268207)
        host = self.add(game.engine, "Generic Bound Body")
        aura = self.add(game.engine, "Mind Control", seat="B", zone="hand")
        game.engine.move_card(aura.object_id, "battlefield", aura_target_ref=host.ref)
        self.assertEqual("B", game.state.cards[host.object_id].controller)
        self.prepare(game, actor="C", active="C")
        self.phase(game, game.state.cards[aura.object_id])
        self.assertEqual("A", game.state.cards[host.object_id].controller)
        game.engine.move_card(host.object_id, "graveyard")
        self._stage_end_step(game, "A")
        self.assertEqual("battlefield", game.state.cards[aura.object_id].zone)
        self.assertTrue(game.state.cards[aura.object_id].phased_out)
        self._pass_end_step(game, "B")
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.replay(game, load=True)

    def test_printed_and_granted_phasing_schedule_one_transition(self):
        game = self.session(268203)
        keeper = self.add(game.engine, "Breezekeeper")
        source = self.add(game.engine, "Generic Bound Body")
        self.prepare(game, actor="D", active="D")
        original = plan_untap_phasing(game.engine, "A")
        self.assertIsNone(original.unsupported)
        self.assertEqual([keeper.object_id], [t.object.object_id for t in original.transitions])
        self.assertIsNotNone(create_resolution_continuous_effect(
            game.engine,
            source=ResolutionEffectSource("fixture:duplicate", source.object_id,
                                          source.logical_object_id, source.ref),
            targets=(keeper,), layer=Layer.ABILITY, sublayer="6",
            operations=(ContinuousOperation("add_ability", "Phasing"),),
            expires_on_next_turn_of="B",
        ))
        self.assertEqual(original, plan_untap_phasing(game.engine, "A"))
        self._stage_end_step(game, "D")
        start = len(game.state.events)
        self._pass_end_step(game, "A")
        events = [e.details["out"] for e in game.state.events[start:] if e.code == "untap.phasing"]
        self.assertEqual([[keeper.ref]], events)
        self.assertTrue(game.state.cards[keeper.object_id].phased_out)
        self.assertFalse(game.state.cards[source.object_id].phased_out)
        self.replay(game, load=True)


class PlayerGrantTests(unittest.TestCase):
    fixture = test_player_target_protection.PlayerProtectionRuntimeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add = fixture.add
    ready = fixture.ready
    checkpoint = fixture.checkpoint
    resolve = fixture.resolve
    replay = fixture.replay

    def test_only_last_believer_departure_reopens_player_target(self):
        game = self.session(268204)
        pair = [self.add(game.engine, "True Believer", seat="B", ref=f"believer-{i}") for i in range(2)]
        spells = [self.add(game.engine, "Unsummon", zone="hand", ref=f"bounce-{i}") for i in range(2)]
        shock = self.add(game.engine, "Shock", zone="hand")
        self.ready(game, spells[0], {"U": 2, "R": 1})
        self.checkpoint(game)

        def offer(card):
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            return next(row for row in actions if row.get("card") == card.ref)

        for spell, believer in zip(spells, pair):
            row = offer(shock)
            self.assertNotIn("B", row["target_schema"]["legal_refs"])
            self.assertIn("C", row["target_schema"]["legal_refs"])
            before = authoritative_state_hash(game.state)
            denied = game.act("pilot:A", {"action_id": row["id"], "targets": ["B"], "pay": "auto"})
            self.assertFalse(denied.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            play = game.act("pilot:A", {"action_id": offer(spell)["id"],
                                        "targets": [believer.ref], "pay": "auto"})
            self.assertTrue(play.ok, play.summary)
            self.resolve(game)
            self.assertEqual("hand", game.state.cards[believer.object_id].zone)
        row = offer(shock)
        self.assertIn("B", row["target_schema"]["legal_refs"])
        play = game.act("pilot:A", {"action_id": row["id"], "targets": ["B"], "pay": "auto"})
        self.assertTrue(play.ok, play.summary)
        self.resolve(game)
        self.assertEqual(38, game.state.players["B"].life)
        self.replay(game)


class BandGrantTests(unittest.TestCase):
    fixture = test_banding.BandingRuntimeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    register_fixture_cards_on_add = True
    session = fixture.session
    add = fixture.add
    prepare = fixture.prepare
    checkpoint = fixture.checkpoint
    replay = fixture.replay
    advance = fixture.advance
    attack = fixture.attack
    reject = fixture.reject
    block = fixture.block
    blockers = fixture.blockers
    damage = fixture.damage

    def test_printed_and_anthem_banding_create_one_relationship(self):
        for anthem in (False, True):
            with self.subTest(anthem=anthem):
                game = self.session(268205)
                hero = self.add(game.engine, "Benalish Hero")
                partner = self.add(game.engine, "Grizzly Bears")
                blocker = self.add(game.engine, "Generic Bound Body", seat="B")
                if anthem:
                    self.add(game.engine, "Generic Band Anthem")
                for attacker in (hero, partner):
                    attacker.acquired_control_turn_count = -1
                scenario.prepare_checkpoint(self, game)
                self.advance(game, lambda current: current.state.pending_decision is not None
                             and current.state.pending_decision.kind == "combat.attackers")
                context = game.packet("pilot:A", full=True)["decision"]["ctx"]
                offered = context["banding"]["banding_attackers"]
                self.assertEqual(1, list(offered).count(hero.ref))
                self.assertEqual(anthem, partner.ref in offered)
                self.attack(game, {hero.ref: "B", partner.ref: "B"}, [[hero.ref, partner.ref]])
                self.assertEqual(1, len(game.state.combat.attack_bands))
                self.blockers(game)
                self.block(game, {blocker.ref: hero.ref})
                for attacker in (hero, partner):
                    self.assertEqual([blocker.object_id], game.state.combat.blockers[attacker.object_id])
                actor, context = self.damage(game)
                self.assertEqual("pilot:A", actor)
                self.assertEqual("B", context["damage_sources"][blocker.ref]["source_controller"])
                self.replay(game, load=True)


class DamageScopeTests(InheritedNativeFixture, unittest.TestCase):
    fixture = test_grouped_trample_damage.TrampleDamageBatchTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    world = fixture.world
    add_attacker = fixture.add_attacker

    def test_noncombat_overkill_from_trampler_never_spills(self):
        game, source = self.world(268206)
        target = self.add(game.engine, "Generic Bound Body", seat="B")
        damage = self.add(game.engine, "Soul's Fire", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "R": 1})
        self.cast_for(game, "A", damage, [source.ref, target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.replay(game, load=True)
