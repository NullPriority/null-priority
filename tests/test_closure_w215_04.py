import unittest
from unittest.mock import patch

import test_phasing
from quorune.attachments import attach_objects
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.phasing import phase_out_permanents, plan_untap_phasing


class PhasingOverlapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = test_phasing.PhasingRuntimeTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.witness = fixture()

    def test_direct_equipment_and_host_use_only_the_host_schedule_when_both_leave(self):
        for include_host in (False, True):
            with self.subTest(include_host=include_host):
                witness = self.witness
                game = witness.session(2150401)
                engine = game.engine
                host = witness.add(engine, "Breezekeeper")
                equipment = witness.add(engine, "Bonesplitter", seat="B")
                attach_objects(game.state.cards, equipment, host, source_timestamp=equipment.zone_timestamp,
                               players=game.state.players)
                witness.prepare(game, actor="C", active="C")
                roots = (equipment, host) if include_host else (equipment,)
                direct = tuple(ContinuousObjectIdentity(c.object_id, c.logical_object_id) for c in roots)
                refs = phase_out_permanents(engine, direct, actor="C", reason="direct phase-out overlap")
                self.assertCountEqual([c.ref for c in roots], refs)
                self.assertEqual(include_host, equipment.phasing_record.indirect)
                self.assertEqual(host.logical_object_id, equipment.phasing_record.attached_object.logical_object_id)
                witness._stage_end_step(game, "A")
                witness._pass_end_step(game, "B")
                self.assertEqual(include_host, game.state.cards[equipment.object_id].phased_out)
                if include_host:
                    witness._stage_end_step(game, "D")
                    witness._pass_end_step(game, "A")
                self.assertFalse(game.state.cards[equipment.object_id].phased_out)
                self.assertEqual(host.object_id, game.state.cards[equipment.object_id].attached_to)
                witness.replay(game, load=True)

    def test_duplicate_current_phasing_yields_the_same_single_transition(self):
        witness = self.witness
        game = witness.session(2150402)
        engine = game.engine
        host = witness.add(engine, "Breezekeeper")
        witness.prepare(game, actor="C", active="C")
        read = engine._effective_card_data
        for count in (0, 1, 2):
            def current(card, *args, **kwargs):
                data = read(card, *args, **kwargs)
                if card.object_id != host.object_id:
                    return data
                return {**data, "keywords": ["Phasing"] * count}

            with patch.object(engine, "_effective_card_data", side_effect=current):
                plan = plan_untap_phasing(engine, "A")
                self.assertIsNone(plan.unsupported)
                self.assertEqual([(host.object_id, True)] if count else [],
                                 [(t.object.object_id, t.out) for t in plan.transitions])
                self.assertEqual((), plan_untap_phasing(engine, "B").transitions)

    def test_indirect_group_uses_each_attachment_subtype_and_excludes_unrelated_cards(self):
        from quorune.phasing import _outgoing_phasing

        game = self.witness.session(2150403)
        engine = game.engine
        creature = self.witness.add(engine, "Breezekeeper")
        land = self.witness.add(engine, "Generic Bound Plains")
        attachment = self.witness.add(engine, "Bonesplitter", seat="B")
        battlefield = {c.object_id: c for c in (creature, land, attachment)}
        read = engine._effective_card_data
        for kind, host in (("Enchantment — Aura", creature), ("Artifact — Equipment", creature),
                           ("Artifact — Fortification", land)):
            with self.subTest(kind=kind):
                attach_objects(game.state.cards, attachment, host, source_timestamp=attachment.zone_timestamp,
                               players=game.state.players)
                def current(card, *args, **kwargs):
                    data = read(card, *args, **kwargs)
                    return {**data, "type_line": kind} if card is attachment else data

                with patch.object(engine, "_effective_card_data", side_effect=current):
                    outgoing = _outgoing_phasing(engine, battlefield, {host.object_id})
                    self.assertEqual({host.object_id, attachment.object_id}, set(outgoing))
                    record = outgoing[attachment.object_id].record
                    self.assertTrue(record.indirect)
                    self.assertEqual(host.logical_object_id, record.attached_object.logical_object_id)
                    other = land if host is creature else creature
                    self.assertEqual({other.object_id}, set(_outgoing_phasing(engine, battlefield, {other.object_id})))


    def test_fortification_returns_attached_only_with_its_land(self):
        from quorune.phasing import commit_untap_phasing

        game = self.witness.session(2230401)
        engine = game.engine
        land = self.witness.add(engine, "Generic Bound Plains")
        fort = self.witness.add(engine, "Bonesplitter", seat="B")
        self.witness.prepare(game, actor="A", active="A")
        attach_objects(game.state.cards, fort, land, source_timestamp=fort.zone_timestamp,
                       players=game.state.players)
        read = engine._effective_card_data

        def current(card, *args, **kwargs):
            data = read(card, *args, **kwargs)
            if card.object_id == fort.object_id:
                return {**data, "type_line": "Artifact — Fortification"}
            return data

        with patch.object(engine, "_effective_card_data", side_effect=current):
            root = ContinuousObjectIdentity(land.object_id, land.logical_object_id)
            phase_out_permanents(engine, (root,), actor="A", reason="phase out land")
            self.assertTrue(land.phased_out and fort.phased_out)
            self.assertTrue(fort.phasing_record.indirect)
            self.assertEqual(root, fort.phasing_record.attached_object)
            self.assertEqual((), plan_untap_phasing(engine, "B").transitions)
            incoming = plan_untap_phasing(engine, "A")
            self.assertCountEqual([(land.object_id, False), (fort.object_id, False)],
                                  [(t.object.object_id, t.out) for t in incoming.transitions])
            commit_untap_phasing(engine, incoming)
            self.assertFalse(land.phased_out)
            self.assertFalse(fort.phased_out)
            self.assertIsNone(fort.phasing_record)
            self.assertEqual(land.object_id, fort.attached_to)


class KeywordBoundaryTests(unittest.TestCase):
    def test_player_shroud_survives_until_last_grant_leaves(self):
        import test_player_target_protection
        from quorune.target_protection_engine_adapter import target_protection_verdict_for_row
        from quorune.target_protection import TargetProtectionVerdict

        fixture = test_player_target_protection.PlayerProtectionRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        witness = fixture()
        engine = witness.session(2230402).engine
        grants = [witness.add(engine, "True Believer", seat="B", ref=f"grant-{i}") for i in range(2)]
        for remaining in (2, 1, 0):
            for actor in "ABCD":
                for target in "BC":
                    row = {"category": "player", "zone": "player", "ref": target}
                    verdict = target_protection_verdict_for_row(
                        engine, acting_controller=actor, row=row, source_ref=None)
                    expected = (TargetProtectionVerdict.SHROUD if remaining and target == "B"
                                else TargetProtectionVerdict.ALLOWED)
                    self.assertEqual(expected, verdict, (remaining, actor, target))
            if remaining:
                engine.move_card(grants.pop().object_id, "hand")

    def test_band_keeps_individual_keywords_after_declaration_and_block(self):
        import test_banding

        fixture = test_banding.BandingRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        witness = fixture()
        game, hero, drake, blocker, private = witness.band_combat(2230403, partner="Wind Drake")
        for blocked in (False, True):
            if blocked:
                witness.block(game, {blocker.ref: hero.ref})
            for card, own, other in ((hero, "banding", "flying"), (drake, "flying", "banding")):
                current = game.state.cards[card.object_id]
                keywords = game.engine._combat_keywords(current)
                self.assertIn(own, keywords)
                self.assertNotIn(other, keywords)
                self.assertEqual(card.logical_object_id, current.logical_object_id)
        witness.private_replay(game, private)

    def test_trample_excess_over_loyalty_cannot_be_split_onto_defender(self):
        import test_trample_assignment_integration
        from quorune.record import authoritative_state_hash, checkpoint_envelope

        fixture = test_trample_assignment_integration.TrampleAssignmentIntegrationTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        witness = fixture()
        game = witness.session(2230404, players=3)
        engine = game.engine
        attacker = witness.creature(engine, "A", "Trampler", power=6, toughness=5, keywords=("Trample",))
        blocker = witness.creature(engine, "B", "Guard", power=1, toughness=2)
        walker = engine.create_token("B", name="Walker", characteristics={
            "type_line": "Token Planeswalker — Test", "loyalty": "1",
        })[0]
        attacker.attacking = walker
        blocker.blocking = attacker.object_id
        walker_card = next(card for card in engine.state.cards.values() if card.ref == walker)
        witness.combat(engine, {attacker.object_id: walker}, {attacker.object_id: [blocker.object_id]},
                       target_context={attacker.object_id: {
                           "target": walker, "kind": "planeswalker", "defending_player": "B",
                           "logical_object_id": walker_card.logical_object_id}})
        engine._begin_combat_damage()
        sources = witness.damage_sources(game.packet("pilot:A", full=True))
        self.assertEqual({blocker.ref, walker}, set(sources[attacker.ref]["targets"]))
        game.initial_checkpoint = checkpoint_envelope(game.state)

        def assign(*pairs):
            return game.act("pilot:A", {"a": "dmg", "assignments": [
                {"source": attacker.ref, "target": target, "amount": amount}
                for target, amount in pairs
            ]})

        before = authoritative_state_hash(game.state)
        self.assertFalse(assign((blocker.ref, 2), (walker, 1), ("B", 3)).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        accepted = assign((blocker.ref, 2), (walker, 4))
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(40, game.state.players["B"].life)
        self.assertFalse(any(card.ref == walker and card.zone == "battlefield"
                             for card in game.state.cards.values()))
        witness.assert_replay(game, "over-loyalty", 1)

    def test_typecycling_shuffles_only_after_an_authorized_search_choice(self):
        import test_typecycling
        from quorune.record import authoritative_state_hash

        fixture = test_typecycling.TypecyclingRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        witness = fixture()
        game = witness.session(7022912)
        before = game.state.players["A"].stats.get("shuffle_count", 0)
        source = witness.begin_search(game)
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["search_cards"]
        selected = choices[0]["id"]
        command = {"action_id": "choose", "search_card": selected}
        pending = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(pending, authoritative_state_hash(game.state))
        self.assertEqual(before, game.state.players["A"].stats.get("shuffle_count", 0))
        accepted = game.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(before + 1, game.state.players["A"].stats.get("shuffle_count", 0))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIn(selected, [game.state.cards[oid].ref for oid in game.state.players["A"].zones["hand"]])

    def test_disjoint_bands_keep_separate_blocking_relationships(self):
        import test_banding

        fixture = test_banding.BandingRuntimeTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        witness = fixture()
        game = witness.session(2230405)
        leaders = [witness.add(game.engine, "Benalish Hero", ref=f"leader-{i}") for i in range(2)]
        partners = [witness.add(game.engine, "Grizzly Bears", ref=f"partner-{i}") for i in range(2)]
        guard = witness.add(game.engine, "Generic Band Wall", seat="B")
        for card in leaders + partners:
            card.acquired_control_turn_count = -1
        witness.prepare(game)
        witness.checkpoint(game)
        groups = [[leader.ref, partner.ref] for leader, partner in zip(leaders, partners)]
        witness.attack(game, {c.ref: "B" for c in leaders + partners}, groups)
        self.assertEqual(2, len(game.state.combat.attack_bands))
        witness.blockers(game)
        witness.block(game, {guard.ref: partners[1].ref})
        for i in range(2):
            for card in (leaders[i], partners[i]):
                self.assertEqual([guard.object_id] if i else [],
                                 game.state.combat.blockers.get(card.object_id, []))
        witness.replay(game, load=True)
