"""Actual Aura spells preserve their controller's separate life triggers."""
import unittest
import attachment_damage_fixture as fixtures


class AttachmentDamageLifeNativeTests(fixtures.AttachmentDamageFixture, unittest.TestCase):
    def test_actual_spirit_vampiric_and_armadillo_links_gain_for_aura_controller_after_foreign_damage(self):
        for index, (name, mana, damage) in enumerate((('Spirit Link', {'W': 1}, 2),
                                                     ('Vampiric Link', {'B': 1}, 2),
                                                     ('Armadillo Cloak', {'C': 1, 'G': 1, 'W': 1}, 4))):
            with self.subTest(card=name):
                s = self.session(120659100 + index)
                aura = self.add(s.engine, name, zone='hand')
                body = self.add(s.engine, 'Grizzly Bears', seat='B')
                body.acquired_control_turn_count = -1
                self.assert_closed(s, aura)
                self.ready(s, mana)
                self.attach_cast(s, aura, body)
                self.step(s, 'B', 'combat', 'declare_attackers')
                before = {seat: s.state.players[seat].life for seat in 'AB'}
                self.attack_for(s, 'B', [(body, 'A')])
                self.damage_pending(s, aura)
                self.assertEqual(before['A'] - damage, s.state.players['A'].life)
                self.assertEqual(before['B'], s.state.players['B'].life)
                self.assertEqual('A', next(item.controller for item in s.state.stack if item.source_object_id == aura.object_id))
                s = self.replay(s, load=True)
                self.settle(s)
                self.assertEqual(before['A'], s.state.players['A'].life)
                self.assertEqual(before['B'], s.state.players['B'].life)
                self.private(s)
                self.replay(s, load=True)

    def test_actual_spirit_loop_noncombat_gain_survives_provider_destruction_and_returns_aura(self):
        s = self.session(120659110)
        aura = self.add(s.engine, 'Spirit Loop', zone='hand')
        body = self.add(s.engine, 'Prodigal Pyromancer')
        body.acquired_control_turn_count = -1
        destroy = self.add(s.engine, 'Disenchant', seat='B', zone='hand')
        self.add(s.engine, 'Plains', seat='B')
        self.add(s.engine, 'Island', seat='B')
        self.assert_closed(s, aura)
        self.ready(s, {'C': 1, 'W': 1})
        self.attach_cast(s, aura, body)
        before = s.state.players['A'].life
        self.ping(s, 'A', body, 'C')
        self.until(s, lambda s: self.trigger_count(s, aura) == 1)
        self.assertEqual(before, s.state.players['A'].life)
        self.cast(s, 'B', destroy, [aura.ref])
        s = self.replay(s, load=True)
        self.settle(s)
        self.assertEqual('hand', s.state.cards[aura.object_id].zone)
        self.assertEqual(before + 1, s.state.players['A'].life)
        self.private(s)
        self.replay(s, load=True)

    def test_actual_soul_link_self_damage_creates_distinct_dealt_and_received_occurrences(self):
        s = self.session(120659120)
        aura = self.add(s.engine, 'Soul Link', zone='hand')
        body = self.add(s.engine, 'Prodigal Pyromancer', seat='B')
        body.acquired_control_turn_count = -1
        self.assert_closed(s, aura)
        self.ready(s, {'C': 1, 'W': 1, 'B': 1})
        self.attach_cast(s, aura, body)
        before = {seat: s.state.players[seat].life for seat in 'AB'}
        self.ping(s, 'B', body, body.ref)
        self.until(s, lambda s: self.trigger_count(s, aura) == 2)
        self.assertEqual('graveyard', s.state.cards[body.object_id].zone)
        self.assertEqual('graveyard', s.state.cards[aura.object_id].zone)
        s = self.replay(s, load=True)
        self.settle(s)
        self.assertEqual(before['A'] + 2, s.state.players['A'].life)
        self.assertEqual(before['B'], s.state.players['B'].life)
        self.private(s)
        self.replay(s, load=True)


class EnchantedDamageControllerLifeTests(fixtures.AttachmentDamageFixture, unittest.TestCase):
    """Damage determines the creature and amount. Resolution determines its controller."""

    @classmethod
    def setUpClass(cls):
        import json
        import tempfile
        from pathlib import Path

        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        common = {
            "mana_cost": "{1}{B}", "cmc": 2.0, "type_line": "Enchantment — Aura",
            "power": None, "toughness": None, "loyalty": None, "defense": None,
            "layout": "normal", "color_identity": ["B"], "produced_mana": [], "faces": [],
        }
        formats = {
            "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
            "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
            "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
            "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
            "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
        }
        fixture = folder / "enchanted-damage-loss.json"
        fixture.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [
                {**common, "oracle_id": "c111703f-e37a-4eaf-b6e1-708a448e61aa", "name": "Ragged Veins",
                 "released_at": "2004-10-01", "colors": ["B"], "keywords": ["Enchant", "Flash"],
                 "legalities": {**formats, "pauper": "legal", "paupercommander": "legal", "penny": "legal",
                                "pioneer": "not_legal", "predh": "legal"},
                 "oracle_text": "Flash\nEnchant creature\nWhenever enchanted creature is dealt damage, "
                                "its controller loses that much life."},
            ],
            "rulings": [],
        }), encoding="utf-8")
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Commander", "Generic Bound Plains", "Unsummon"},
            "announced-x-public-damage-set-cards.json": {
                "Furnace of Rath", "Grizzly Bears", "Island", "Mending Hands", "Mountain", "Plains", "Swamp",
            },
            "attachment-damage-cards.json": {"Prodigal Pyromancer"},
            "devoid-characteristics-cards.json": {"Visions of Brutality"},
            "combat-damage-dealer-recipient-control-cards.json": {"Word of Seizing"},
            "distinct-creature-damage-alternative-price-cards.json": {"Triskelion"},
            "fixed-emblem-event-cards.json": {"Shock", "Samite Healer"},
            "ob-nixilis-reignited-cards.json": {"Divination"},
        }
        pieces = [write_fixture_card_subset(ROOT / "tests/fixtures", folder, filename, names)
                  for filename, names in support.items()]
        database = folder / "enchanted-damage-loss.sqlite3"
        build_fixture_database([fixture, *pieces], database)
        finish_bound_native_database(cls, database, deck_name="Enchanted damage loss")

    def test_closed_trigger_roles_amount_and_runtime_authority(self):
        from dataclasses import replace

        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card

        def bind(program):
            return bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")

        game = self.session(120659130)
        name, event = "Ragged Veins", "damage.received"
        kind, version = "occurrence_controller_information", 1
        aura = self.add(game.engine, name, zone="hand")
        self.assert_closed(game, aura)
        record = self.db.lookup(name, fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        node, = (n for n in ir.faces[0].nodes if n.event == event)
        self.assertIsNone(node.target_schema)
        effect, = node.effects
        self.assertEqual("lose_life", effect["op"])
        self.assertEqual({"kind": kind, "schema_version": version}, effect["player"])
        self.assertEqual("committed_event_amount", effect["amount"]["origin"])
        program, = (p for p in game.engine.semantics.programs_for_oracle(aura.oracle_id) if p.event == event)
        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        self.assertTrue(bind(program)["strict"])
        for owner in ("trigger.event.normalized_received_damage", "attachment.reference.current_or_lki",
                      "resolution.target_controller_information",
                      "quantity_expression.scalar_effect_amount", "resolution.event_player.fixed_result"):
            self.assertIn(owner, program.capability_dependencies)
            deps = [cap for cap in program.capability_dependencies if cap != owner]
            reduced = replace(program, capability_dependencies=deps,
                              capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
            self.assertFalse(bind(reduced)["strict"], owner)
        self.assertFalse(bind(replace(program, event_condition=None))["strict"])
        self.assertFalse(bind(replace(program, event="damage.dealt"))["strict"])
        condition = {"all": node.event_condition["all"][1:]}
        self.assertFalse(bind(replace(program, event_condition=condition))["strict"])
        self.assertFalse(bind(replace(program, effects=[{**effect, "amount": 1}]))["strict"])
        doubled = {**effect, "amount": {**effect["amount"], "coefficient": 2}}
        self.assertFalse(bind(replace(program, effects=[doubled]))["strict"])
        self.assertFalse(bind(replace(program, effects=[{**effect, "player": "$controller"}]))["strict"])
        for text in (record.oracle_text.replace("that much life", "twice that much life"),
                     record.oracle_text.replace("its controller", "its owner"),
                     record.oracle_text + " Draw a card."):
            neighbor = compile_oracle_card(replace(record, oracle_text=text), capability_registry=self.registry,
                                           capability_profile="commander_review")
            self.assertTrue(neighbor.material_residuals, text)

    def test_unqualified_damage_dealer_requires_one_trigger_per_source_across_recipients(self):
        from quorune.oracle_ir import compile_oracle_card

        record = self.db.lookup("Visions of Brutality", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertNotEqual("exact", ir.status)
        residual, = ir.material_residuals
        self.assertEqual(("trigger_effect", record.oracle_text.splitlines()[-1]), (residual.kind, residual.text))
        self.assertFalse(any(node.exact and node.event == "damage.dealt" for node in ir.faces[0].nodes))
        self.assertTrue(any("continuous.characteristics.devoid" in node.capability_dependencies
                            and node.exact for node in ir.faces[0].nodes))

    def _aura(self, game):
        aura = self.add(game.engine, "Ragged Veins", zone="hand")
        self.add(game.engine, "Swamp")
        self.add(game.engine, "Plains")
        self.assert_closed(game, aura)
        return aura

    def test_flash_direction_and_current_or_departure_controller_after_damage(self):
        for leaves in (False, True):
            with self.subTest(leaves=leaves):
                game = self.session(120659140 + leaves)
                aura = self._aura(game)
                body = self.add(game.engine, "Triskelion", seat="B")
                body.counters["+1/+1"] = 3
                shock = self.add(game.engine, "Shock", seat="D", zone="hand")
                control = self.add(game.engine, "Word of Seizing", seat="C", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="D", zone="hand")
                self.add(game.engine, "Island", seat="D")
                self.add(game.engine, "Mountain", seat="D")
                for i in range(5):
                    self.add(game.engine, "Mountain", seat="C", ref=f"control-mountain-{i}")
                self.ready(game, {})
                self.cast(game, "D", shock, [body.ref])
                self.cast(game, "A", aura, [body.ref])
                self.resolve_top(game)
                self.assertEqual(body.object_id, game.state.cards[aura.object_id].attached_to)
                self.ping(game, "B", body, "C")
                self.resolve_top(game)
                self.assertEqual(0, self.trigger_count(game, aura))
                self.damage_pending(game, aura)
                trigger, = game.state.stack
                self.assertEqual(("A", 2, body.logical_object_id),
                                 (trigger.controller, trigger.context["amount"], trigger.context["card_object_identity"]))
                self.assertEqual((40, 39), tuple(game.state.players[seat].life for seat in "BC"))
                self.cast(game, "C", control, [body.ref])
                self.resolve_top(game)
                self.assertEqual("C", game.state.cards[body.object_id].controller)
                if leaves:
                    self.cast(game, "D", bounce, [body.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[body.object_id].zone)
                    self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                game = self.replay(game, load=True)
                self.settle(game)
                self.assertEqual((40, 40, 37, 40), tuple(game.state.players[s].life for s in "ABCD"))
                self.private(game)
                self.replay(game, load=True)

    def test_prevented_damage_does_not_trigger_and_doubled_lethal_damage_uses_the_original_creature(self):
        for prevented in (False, True):
            with self.subTest(prevented=prevented):
                game = self.session(120659150 + prevented)
                aura = self._aura(game)
                body = self.add(game.engine, "Prodigal Pyromancer", seat="B")
                body.acquired_control_turn_count = -1
                if prevented:
                    shield = self.add(game.engine, "Mending Hands", seat="C", zone="hand")
                    self.add(game.engine, "Plains", seat="C", ref="shield-plains")
                else:
                    self.add(game.engine, "Furnace of Rath")
                self.ready(game, {})
                self.attach_cast(game, aura, body)
                if prevented:
                    self.cast(game, "C", shield, [body.ref])
                    self.resolve_top(game)
                self.ping(game, "B", body, body.ref)
                self.resolve_top(game)
                self.assertEqual(int(not prevented), self.trigger_count(game, aura))
                zone = "battlefield" if prevented else "graveyard"
                self.assertEqual((zone, zone), tuple(game.state.cards[c.object_id].zone for c in (body, aura)))
                self.assertEqual(40, game.state.players["B"].life)
                game = self.replay(game, load=True)
                self.settle(game)
                self.assertEqual(40 if prevented else 38, game.state.players["B"].life)
                self.assertEqual(40, game.state.players["A"].life)
                self.private(game)
                self.replay(game, load=True)

    def test_partially_prevented_combat_uses_the_amount_dealt_to_the_blocker(self):
        import scenario_protocol_fixture as scenario

        game = self.session(120659170)
        aura = self._aura(game)
        attacker = self.add(game.engine, "Grizzly Bears", ref="attacking-bear")
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="blocking-bear")
        healer = self.add(game.engine, "Samite Healer", seat="C")
        attacker.acquired_control_turn_count = healer.acquired_control_turn_count = -1
        self.ready(game, {})
        self.attach_cast(game, aura, blocker)
        self.activate(game, "C", healer, [blocker.ref])
        self.resolve_top(game)
        self.attack_for(game, "A", [(attacker, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "block", "blocks": {blocker.ref: attacker.ref},
        })
        self.damage_pending(game, aura)
        self.assertEqual("graveyard", game.state.cards[attacker.object_id].zone)
        self.assertEqual(1, game.state.cards[blocker.object_id].marked_damage)
        self.assertEqual(1, game.state.stack[-1].context["amount"])
        self.settle(game)
        self.assertEqual((40, 39), tuple(game.state.players[seat].life for seat in "AB"))
        self.private(game)
        self.replay(game, load=True)

    def test_two_blockers_create_one_combined_receipt_even_when_the_creature_dies(self):
        import scenario_protocol_fixture as scenario
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game = self.session(120659180)
        aura = self._aura(game)
        attacker = self.add(game.engine, "Triskelion")
        attacker.counters["+1/+1"] = 3
        attacker.acquired_control_turn_count = -1
        blockers = [self.add(game.engine, "Grizzly Bears", seat="B", ref=f"blocking-bear-{i}") for i in range(2)]
        self.ready(game, {})
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "cast:" + aura.ref, "targets": ["B"], "pay": "auto"},
        )
        self.attach_cast(game, aura, attacker)
        self.attack_for(game, "A", [(attacker, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "block", "blocks": {card.ref: attacker.ref for card in blockers},
        })
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.damage")
        scenario.accepted_action(self, game.act, "pilot:A", {"a": "dmg", "assignments": [
            {"source": attacker.ref, "target": card.ref, "amount": 2} for card in blockers
        ]})
        self.damage_pending(game, aura)
        trigger, = game.state.stack
        self.assertEqual(4, trigger.context["amount"])
        self.assertEqual("graveyard", game.state.cards[attacker.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertEqual(40, game.state.players["A"].life)
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual((36, 40), tuple(game.state.players[seat].life for seat in "AB"))
        self.private(game)
        self.replay(game, load=True)
