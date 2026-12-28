"""Original linked Bargain entry bodies and same-target spell results."""
import unittest
import bargain_fixture as fixtures
from quorune.record import authoritative_state_hash


class StonesplitterBoltTests(fixtures.BargainFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Bargain damage", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_bargain_preserves_one_target_and_sealed_x_branches(self):
        from dataclasses import replace
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.declared_cost_conditions import validate_declared_cost_instruction
        from quorune.oracle_ir import compile_oracle_card
        from quorune.query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
        from quorune.replacement.immutable import thaw_value
        from test_controller_creature_keyword_absence import register_card_record

        card = self.db.lookup("Stonesplitter Bolt", fuzzy=False)
        self.assertEqual("1322734c-3c3e-4885-a6d2-d6460a16fca2", card.oracle_id)
        self.assertEqual("{X}{R}", card.mana_cost)
        self.assertEqual(5, len(self.db.rulings(card)))
        profile = "commander_review"
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        for altered in (replace(card, mana_cost="{1}{R}"),
                        replace(card, oracle_text=card.oracle_text.replace("Stonesplitter Bolt deals", "Another spell deals")),
                        replace(card, oracle_text=card.oracle_text.replace("that permanent", "that player")),
                        replace(card, oracle_text=card.oracle_text.replace("twice X", "three times X"))):
            other = compile_oracle_card(altered, capability_registry=self.registry, capability_profile=profile)
            self.assertNotEqual("exact", other.status)
            self.assertTrue(any(residual.kind == "replacement_effect" and
                                residual.text == altered.oracle_text.splitlines()[1]
                                for residual in other.material_residuals))
        binding, semantics = register_card_record(self.db, self.registry, card)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        program, = [p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "resolve"]
        self.assertEqual(["creature", "planeswalker"], list(program.target_schema["types_any"]))
        self.assertEqual(1, program.target_schema["count"])
        wrapper = thaw_value(program.effects[0])
        self.assertEqual([1, 2], [wrapper[k][0]["amount"]["coefficient"] for k in ("otherwise_effects", "effects")])
        for field, value in (("target", "$target.1"), ("source", "$target.0"), ("amount", 7),
                             ("amount", wrapper["otherwise_effects"][0]["amount"])):
            changed = {**wrapper, "effects": [{**wrapper["effects"][0], field: value}]}
            with self.assertRaises(ValueError):
                validate_declared_cost_instruction(changed)
        self.assertIn(DECLARED_AMOUNT_CAPABILITY, program.capability_dependencies)
        kept = tuple(k for k in program.capability_dependencies if k != DECLARED_AMOUNT_CAPABILITY)
        with self.subTest(denial="two targets"):
            wrong_count = replace(program, target_schema={**program.target_schema, "count": 2})
            report = bind_semantic_program_runtime(wrong_count, capability_registry=self.registry, profile=profile)
            self.assertFalse(report["strict"])
            self.assertTrue(any(b.startswith("runtime_same_target_replacement:invalid:")
                                for b in report["blockers"]), report["blockers"])
        with self.subTest(denial="missing announced amount authority"):
            stripped = replace(program, capability_dependencies=kept,
                               capability_closure=self.registry.closure(kept, profile=profile).to_dict())
            report = bind_semantic_program_runtime(stripped, capability_registry=self.registry, profile=profile)
            self.assertFalse(report["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + DECLARED_AMOUNT_CAPABILITY, report["blockers"])

    def scene(self, seed):
        from common import resolve_pinned_card_db

        game = self.session(seed)
        self.assertIs(game.engine.card_db, self.db)
        self.assertTrue(self.db.path.samefile(resolve_pinned_card_db()))
        game.state.config.semantic_policy = "trusted_only"
        bolt = self.add(game.engine, "Stonesplitter Bolt", zone="hand")
        self.assertEqual("1322734c-3c3e-4885-a6d2-d6460a16fca2", bolt.oracle_id)
        self.assert_closed(game, bolt)
        body = self.add(game.engine, "Gigantosaurus", seat="B", ref="bolt-target")
        return game, bolt, body

    def test_x_and_double_x_include_zero_and_sacrifice_is_a_cast_cost(self):
        for index, (x, paid) in enumerate(((0, False), (0, True), (3, False), (3, True))):
            with self.subTest(x=x, paid=paid):
                game, bolt, body = self.scene(702166400 + index)
                price = self.add(game.engine, "Darksteel Relic")
                ordinary = self.add(game.engine, "Grizzly Bears")
                foreign = self.add(game.engine, "Fervor", seat="C")
                self.ready(game, {"R": 1, "C": x})
                action, option = self.bargain_action(game, bolt, paid)
                command = {"action_id": action["id"], "cost_option": option["id"], "pay": "auto",
                           "x": x, "targets": [body.ref]}
                if paid:
                    command["sacrifice_cards"] = [price.ref]
                invalid = [{"targets": ["B"]}, {"targets": [body.ref, ordinary.ref]}, {"x": x + 1}]
                if paid:
                    invalid.extend({"sacrifice_cards": refs} for refs in
                                   ([], [ordinary.ref], [foreign.ref], [price.ref, price.ref]))
                for changes in invalid:
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", {**command, **changes}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                self.cast_bargain(game, bolt, price, [body.ref], chosen=paid, x=x)
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                self.assertEqual("graveyard" if paid else "battlefield", game.state.cards[price.object_id].zone)
                self.assertEqual(0, game.state.cards[body.object_id].marked_damage)
                game = self.replay(game, load=True)
                self.assertIs(self.db, game.engine.card_db)
                self.settle(game)
                self.assertEqual(2 * x if paid else x, game.state.cards[body.object_id].marked_damage)
                self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
                self.private(game)
                self.replay(game, load=True)

    def test_bargained_copy_retains_x_and_can_target_a_planeswalker(self):
        game, bolt, body = self.scene(702166406)
        walker = self.add(game.engine, "Jace Beleren", seat="C")
        walker.counters["loyalty"] = 3
        walker.annotations["loyalty_initialized"] = True
        price = self.add(game.engine, "Fervor")
        copy = self.add(game.engine, "Twincast", zone="hand")
        self.ready(game, {"R": 1, "C": 1, "U": 2})
        self.cast_bargain(game, bolt, price, [body.ref], x=1, reserve={"U": 2})
        self.cast(game, "A", copy, [game.state.stack[-1].ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.choose_as(game, "A", targets=[walker.ref])
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual(1, game.state.cards[walker.object_id].counters["loyalty"])
        self.assertEqual(2, game.state.cards[body.object_id].marked_damage)
        self.assertEqual("graveyard", game.state.cards[price.object_id].zone)
        self.assertEqual(2, len(game.engine._current_turn_history("spell_cast")))
        self.replay(game, load=True)

    def test_token_paid_and_target_removed_before_resolution(self):
        game, bolt, body = self.scene(702166407)
        ref, = game.engine.create_token("A", name="Soldier Token", characteristics={
            "type_line": "Token Creature — Soldier", "power": "1", "toughness": "1",
        }, reason="Bargain payment")
        token = game.engine._resolve_object("A", ref)
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
        self.add(game.engine, "Island", seat="B")
        self.ready(game, {"R": 1, "C": 2})
        self.cast_bargain(game, bolt, token, [body.ref], x=2)
        self.cast(game, "B", bounce, [body.ref])
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual("hand", game.state.cards[body.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
        self.assertNotIn(token.object_id, game.state.players["A"].zones["battlefield"])
        self.assertEqual(40, game.state.players["B"].life)
        self.replay(game, load=True)


class BargainResultTests(fixtures.BargainFixture, unittest.TestCase):
    def test_actual_ordinary_clone_does_not_inherit_another_permanents_bargain_declaration(self):
        s = self.session(702166130)
        source = self.add(s.engine, 'High Fae Negotiator', zone='hand')
        clone = self.add(s.engine, 'Clone', zone='hand')
        price = self.add(s.engine, 'Fervor')
        self.assert_closed(s, source);self.ready(s, {'C': 6, 'B': 2, 'U': 1})
        self.cast_bargain(s, source, price, reserve={'C': 3, 'U': 1});self.settle(s)
        self.assertEqual([43, 37, 37, 37], [s.state.players[p].life for p in 'ABCD'])
        self.cast(s, 'A', clone)
        self.assertEqual('replacement.order', self.resolve(s).kind)
        options = s.packet('pilot:A', full=True)['decision']['ctx']['options']
        option = next(row['id'] for row in options if source.ref in row['id'])
        self.choose_as(s, 'A', replacement=option);self.settle(s)
        self.assertEqual('High Fae Negotiator', s.engine._effective_card_data(s.state.cards[clone.object_id])['name'])
        self.assertEqual([43, 37, 37, 37], [s.state.players[p].life for p in 'ABCD'])
        self.assertNotIn('declared_cast_costs', s.state.cards[clone.object_id].annotations)
        self.private(s);self.replay(s, load=True)

    def test_actual_troublemaker_ouphe_exiles_opponent_object_after_enchantment_sacrifice(self):
        s = self.session(702166101)
        source = self.add(s.engine, 'Troublemaker Ouphe', zone='hand')
        price = self.add(s.engine, 'Fervor')
        own = self.add(s.engine, 'Sol Ring')
        target = self.add(s.engine, 'Ornithopter', seat='B')
        self.assert_closed(s, source);self.ready(s, {'C': 1, 'G': 1})
        self.cast_bargain(s, source, price)
        self.resolve(s)
        self.assertEqual('semantic.target', s.state.pending_decision.kind)
        before = authoritative_state_hash(s.state)
        self.assertFalse(s.act('pilot:A', {'action_id': 'choose', 'targets': [own.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(s.state))
        self.target(s, 'A', [target.ref]);self.settle(s)
        self.assertEqual('exile', s.state.cards[target.object_id].zone)
        self.assertEqual('graveyard', s.state.cards[price.object_id].zone)
        self.private(s);self.replay(s, load=True)

    def test_actual_tomeseeker_sacrifices_fresh_creature_token_and_old_trigger_survives_unpaid_reentry(self):
        s = self.session(702166102)
        source = self.add(s.engine, 'Tenacious Tomeseeker', zone='hand')
        raise_alarm = self.add(s.engine, 'Raise the Alarm', zone='hand')
        bounce = self.add(s.engine, 'Unsummon', zone='hand')
        self.add(s.engine, 'Vedalken Orrery')
        returned = self.add(s.engine, 'Divination', zone='graveyard', ref='bargain-returned-sorcery')
        self.assert_closed(s, source);self.ready(s, {'C': 5, 'U': 3, 'W': 1})
        self.cast_for(s, 'A', raise_alarm, reserve={'C': 4, 'U': 3});self.settle(s)
        token = next(c for c in s.state.cards.values() if c.is_token and c.zone == 'battlefield' and c.controller == 'A')
        self.cast_bargain(s, source, token)
        self.resolve(s);self.target(s, 'A', [returned.ref])
        original = s.state.cards[source.object_id].logical_object_id
        self.cast_for(s, 'A', bounce, [source.ref], reserve={'C': 2, 'U': 1});self.resolve_top(s)
        self.assertEqual('hand', s.state.cards[source.object_id].zone)
        self.cast_bargain(s, s.state.cards[source.object_id], chosen=False)
        self.settle(s)
        self.assertNotEqual(original, s.state.cards[source.object_id].logical_object_id)
        self.assertEqual('hand', s.state.cards[returned.object_id].zone)
        self.assertEqual('battlefield', s.state.cards[source.object_id].zone)
        self.assertFalse(s.state.cards[source.object_id].annotations['declared_cast_costs']['choices'][0]['chosen'])
        self.private(s);self.replay(s, load=True)

    def test_actual_hellkite_bargain_mana_funds_real_activation_and_immediate_haste_attack(self):
        s = self.session(702166103)
        source = self.add(s.engine, 'Realm-Scorcher Hellkite', zone='hand')
        price = self.add(s.engine, 'Sol Ring')
        self.assert_closed(s, source);self.ready(s, {'C': 4, 'R': 2})
        self.cast_bargain(s, source, price)
        self.assertEqual('semantic.choice', self.resolve(s).kind)
        s = self.replay(s, load=True)
        self.choose_as(s, 'A', mana={'R': 4});self.settle(s)
        self.assertEqual(4, s.state.players['A'].mana_pool['R'])
        self.assertEqual(4, s.engine._numeric_stat(source.object_id, 'power'))
        action = next(row for row in s.packet('pilot:A', full=True)['decision']['ctx']['legal']['actions'] if row['id'].startswith('activate:' + source.ref + ':'))
        result = s.act('pilot:A', {'action_id': action['id'], 'targets': ['B'], 'pay': 'auto'})
        self.assertTrue(result.ok, result.summary);self.settle(s)
        self.assertEqual(39, s.state.players['B'].life)
        self.assertEqual(2, s.state.players['A'].mana_pool['R'])
        self.attack(s, [(s.state.cards[source.object_id], 'C')]);self.until(s, lambda s:s.state.players['C'].life == 36)
        self.private(s);self.replay(s, load=True)

    def test_actual_diminisher_witch_creates_controlled_cursed_role_on_opponent_creature(self):
        s = self.session(702166104)
        source = self.add(s.engine, 'Diminisher Witch', zone='hand')
        price = self.add(s.engine, 'Ornithopter')
        target = self.add(s.engine, 'Grizzly Bears', seat='B')
        self.assert_closed(s, source);self.ready(s, {'C': 2, 'U': 1})
        self.cast_bargain(s, source, price)
        self.resolve(s);self.target(s, 'A', [target.ref]);self.settle(s)
        roles = [c for c in s.state.cards.values() if c.is_token and c.zone == 'battlefield' and c.attached_to == target.object_id]
        self.assertEqual(1, len(roles));self.assertEqual('A', roles[0].controller)
        self.assertEqual(1, s.engine._numeric_stat(s.state.cards[target.object_id].object_id, 'power'))
        self.assertEqual(1, s.engine._numeric_stat(s.state.cards[target.object_id].object_id, 'toughness'))
        self.assertEqual('graveyard', s.state.cards[price.object_id].zone)
        self.private(s);self.replay(s, load=True)

    def test_actual_candy_grapple_bargained_copy_retains_choice_and_unpaid_spell_uses_normal_branch(self):
        for chosen in (True, False):
            with self.subTest(chosen=chosen):
                s = self.session(702166110 + chosen)
                source = self.add(s.engine, 'Candy Grapple', zone='hand')
                price = self.add(s.engine, 'Fervor')
                copy = self.add(s.engine, 'Twincast', zone='hand') if chosen else None
                targets = [self.add(s.engine, 'Gigantosaurus', seat=p, ref='candy-target-' + p) for p in 'BC']
                self.assert_closed(s, source);self.ready(s, {'C': 1, 'B': 1, **({'U': 2} if chosen else {})})
                self.cast_bargain(s, source, price, [targets[0].ref], chosen=chosen, **({'reserve': {'U': 2}} if chosen else {}))
                if copy is not None:
                    original = next(item.ref for item in s.state.stack if item.card_object_id == source.object_id)
                    self.cast(s, 'A', copy, [original]);self.assertEqual('semantic.choice', self.resolve(s).kind)
                    self.choose_as(s, 'A', targets=[targets[1].ref])
                self.settle(s)
                self.assertEqual(5 if chosen else 7, s.engine._numeric_stat(targets[0].object_id, 'power'))
                self.assertEqual(5 if chosen else 10, s.engine._numeric_stat(targets[1].object_id, 'toughness'))
                self.assertEqual(2 if chosen else 1, len(s.engine._current_turn_history('spell_cast')))
                self.finish_turn(s)
                self.assertTrue(all(s.engine._numeric_stat(c.object_id, 'power') == 10 for c in targets))
                self.private(s);self.replay(s, load=True)

    def test_actual_archons_glory_paid_keywords_add_to_buff_and_unpaid_result_still_buffs(self):
        for chosen in (True, False):
            with self.subTest(chosen=chosen):
                s = self.session(702166120 + chosen)
                source = self.add(s.engine, "Archon's Glory", zone='hand')
                price = self.add(s.engine, 'Sol Ring')
                creature = self.add(s.engine, 'Grizzly Bears');creature.acquired_control_turn_count = -1
                self.assert_closed(s, source);self.ready(s, {'W': 1})
                self.cast_bargain(s, source, price, [creature.ref], chosen=chosen);self.settle(s)
                self.assertEqual(4, s.engine._numeric_stat(creature.object_id, 'power'))
                self.attack(s, [(creature, 'B')]);self.until(s, lambda s:s.state.players['B'].life == 36)
                self.assertEqual(44 if chosen else 40, s.state.players['A'].life)
                self.finish_turn(s)
                self.assertEqual(2, s.engine._numeric_stat(creature.object_id, 'power'))
                self.private(s);self.replay(s, load=True)
