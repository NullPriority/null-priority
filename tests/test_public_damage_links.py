"""Current source abilities with public damage and resolution-time choices."""
import json
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
import unittest

from inherited_composition_fixture import SelectedCatalogFixture
from quorune.record import authoritative_state_hash


class PublicDamageLinksTests(SelectedCatalogFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='damage.sqlite3',
        sources=('bound-effect-program-cards.json', 'public-damage-links.json'),
        deck_name='Damage',
    )

    def combat_grant(self, seed, *, owner="A"):
        self.use_selected_catalog()
        game = self.session(seed)
        source = self.add(game.engine, "Silas Renn, Seeker Adept", seat=owner, ref="combat-grant")
        if owner != "A":
            game.engine.change_control(source.object_id, "A", reason="Borrow before combat")
        source.acquired_control_turn_count = -1
        return game, source

    def reject_unchanged(self, game, actor, **command):
        before = authoritative_state_hash(game.state)
        scenario.rejected_action(self, game.act, "pilot:" + actor, command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_combat_grant_uses_controllers_target_after_source_removal_and_normal_costs(self):
        game, source = self.combat_grant(821510, owner="C")
        ring = self.add(game.engine, "Sol Ring", zone="graveyard")
        crypt = self.add(game.engine, "Tormod's Crypt", zone="graveyard")
        enemy = self.add(game.engine, "Sol Ring", seat="C", zone="graveyard", ref="owners-ring")
        creature = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        private = self.add(game.engine, "Ornithopter", zone="hand", ref="unseen-artifact")
        reply = self.add(game.engine, "Murder", seat="B", zone="hand")
        for i in range(3):
            self.add(game.engine, "Swamp", seat="B", ref=f"response-{i}")
        land = self.add(game.engine, "Island", zone="hand", ref="ring-payment")
        scenario.prepare_checkpoint(self, game, source)
        life = game.state.players["B"].life
        self.attack(game, [(source, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "semantic.target")
        self.assertEqual(life - 2, game.state.players["B"].life)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual(["A"], game.state.pending_decision.actors)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:B", full=True)))
        for refs in ([], [enemy.ref], [creature.ref], [private.ref], [ring.ref, crypt.ref]):
            self.reject_unchanged(game, "A", action_id="choose", targets=refs)
        game = self.replay(game, load=True)
        self.target(game, "A", [ring.ref])
        self.assertNotIn("temporary_play_permission", game.state.cards[ring.object_id].annotations)
        self.cast(game, "B", reply, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.resolve_top(game)
        permission = game.state.cards[ring.object_id].annotations["temporary_play_permission"]
        self.assertEqual(("A", "graveyard", False, False, True, source.ref, game.state.turn_sequence),
                         tuple(permission[k] for k in ("player", "zone", "without_mana_cost", "allow_land",
                                                       "allow_spell", "source", "turn_sequence")))
        for card in (crypt, enemy, creature):
            self.assertNotIn("temporary_play_permission", game.state.cards[card.object_id].annotations)
        grant, = (e for e in game.state.events if e.code == "permission.cast" and e.details.get("object") == ring.ref)
        self.assertEqual({"A", "analyst"}, set(grant.visibility))
        game = self.replay(game, load=True)
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.priority(game, "A")
        self.reject_unchanged(game, "A", action_id=f"cast:{ring.ref}", pay="auto")
        self.reject_unchanged(game, "A", action_id=f"cast:{crypt.ref}", pay="auto")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        play = next(row for row in rows if row.get("action") == "play_land" and row.get("card") == land.ref)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": play["id"]})
        self.cast(game, "A", ring)
        self.assertTrue(game.state.cards[land.object_id].tapped)
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[ring.object_id].zone)
        self.assertNotIn("temporary_play_permission", game.state.cards[ring.object_id].annotations)
        self.replay(game, load=True)

    def test_combat_grant_revalidates_original_artifact_even_after_return(self):
        game, source = self.combat_grant(821511)
        artifact = self.add(game.engine, "Sol Ring", zone="graveyard")
        original = artifact.logical_object_id
        self.add(game.engine, "Tormod's Crypt", zone="graveyard")
        revival = self.add(game.engine, "Noxious Revival", zone="hand")
        scour = self.add(game.engine, "Thought Scour", zone="hand")
        self.add(game.engine, "Forest")
        self.add(game.engine, "Island")
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, "B")])
        self.target(game, "A", [artifact.ref])
        self.priority(game, "A")
        action = self.action(game, "A", revival)
        option = next(row for row in action["cost_options"] if row["requirements"]["G"] == 1)
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": action["id"], "targets": [artifact.ref], "cost_option": option["id"], "pay": "auto",
        })
        self.resolve_top(game)
        self.assertEqual("library", game.state.cards[artifact.object_id].zone)
        self.cast(game, "A", scour, ["A"])
        self.resolve_top(game)
        returned = game.state.cards[artifact.object_id]
        self.assertEqual("graveyard", returned.zone)
        self.assertNotEqual(original, returned.logical_object_id)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertNotIn("temporary_play_permission", game.state.cards[artifact.object_id].annotations)
        self.replay(game, load=True)

    def test_combat_grant_preserves_timing_and_expires_without_land_play(self):
        for i, name in enumerate(("Seat of the Synod", "Memnite", "Tormod's Crypt", "Sol Ring")):
            with self.subTest(name=name):
                game, source = self.combat_grant(821519 if name == "Sol Ring" else 821512 + i)
                card = self.add(game.engine, name, zone="graveyard")
                if name == "Sol Ring":
                    self.add(game.engine, "Tormod's Crypt", zone="graveyard")
                    fist = self.add(game.engine, "Fist of Suns")
                    self.assert_closed(game, fist)
                    lands = [self.add(game.engine, basic) for basic in ("Plains", "Island", "Swamp", "Mountain", "Forest")]
                else:
                    self.add(game.engine, "Sol Ring", zone="graveyard")
                scenario.prepare_checkpoint(self, game, source)
                turn = game.state.turn_sequence
                self.attack(game, [(source, "B")])
                self.target(game, "A", [card.ref])
                self.resolve_top(game)
                self.assertIn("temporary_play_permission", game.state.cards[card.object_id].annotations)
                self.assertEqual("combat", game.state.phase)
                self.priority(game, "A")
                self.reject_unchanged(game, "A", action_id="cast:" + card.ref, pay="auto")
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                self.priority(game, "A")
                if i == 0:
                    self.reject_unchanged(game, "A", action_id="play-land:" + card.ref)
                    self.reject_unchanged(game, "A", action_id="cast:" + card.ref, pay="auto")
                elif i == 1:
                    self.assertEqual("cast:" + card.ref, self.action(game, "A", card)["id"])
                elif name == "Sol Ring":
                    # CR 118.9. Permission changes the casting zone, leaving the price optional.
                    offer = self.action(game, "A", card)
                    prices = offer["cost_options"]
                    self.assertTrue(any(row["requirements"].get("GENERIC") == 1 for row in prices))
                    alternative, = [row for row in prices if row["id"].startswith("battlefield-alternative:")]
                    self.assertEqual({color: 1 for color in "WUBRG"},
                                     {k: v for k, v in alternative["requirements"].items() if v})
                    self.reject_unchanged(game, "A", action_id=offer["id"], pay="auto",
                                          cost_option=alternative["id"] + "-stale")
                    scenario.accepted_action(self, game.act, "pilot:A", {
                        "action_id": offer["id"], "cost_option": alternative["id"], "pay": "auto",
                    })
                    self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))
                    self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                    self.assertEqual("stack", game.state.cards[card.object_id].zone)
                    game = self.replay(game, load=True)
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
                    self.assertNotIn("temporary_play_permission", game.state.cards[card.object_id].annotations)
                    self.replay(game, load=True)
                    continue
                else:
                    self.cast(game, "A", card)
                    self.resolve_top(game)
                    self.priority(game, "A")
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    use = next(row for row in actions if row["id"].startswith("activate:" + card.ref + ":"))
                    scenario.accepted_action(self, game.act, "pilot:A", {
                        "action_id": use["id"], "targets": ["B"], "pay": "auto",
                    })
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                    self.assertNotIn("temporary_play_permission", game.state.cards[card.object_id].annotations)
                    self.reject_unchanged(game, "A", action_id="cast:" + card.ref, pay="auto")
                self.until(game, lambda s: s.state.turn_sequence > turn)
                self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self.assertNotIn("temporary_play_permission", game.state.cards[card.object_id].annotations)
                self.replay(game, load=True)

    def test_paid_source_cannot_attack_immediately_or_use_another_attackers_damage(self):
        self.use_selected_catalog()
        game = self.session(821515)
        source = self.add(game.engine, "Silas Renn, Seeker Adept", zone="hand")
        other = self.add(game.engine, "Grizzly Bears")
        other.acquired_control_turn_count = -1
        artifact = self.add(game.engine, "Memnite", zone="graveyard")
        scenario.prepare_checkpoint(self, game, source, mana={"B": 1, "U": 1, "C": 1})
        self.cast(game, "A", source)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.resolve_top(game)
        live = game.state.cards[source.object_id]
        self.assertEqual("battlefield", live.zone)
        self.assertIn("deathtouch", game.engine._combat_keywords(live))
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        self.reject_unchanged(game, "A", action_id="attack", attackers={live.ref: "B"})
        life = game.state.players["B"].life
        self.attack(game, [(other, "B")])
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(life - 2, game.state.players["B"].life)
        self.assertNotIn("temporary_play_permission", game.state.cards[artifact.object_id].annotations)
        self.replay(game, load=True)

    def test_deathtouch_requires_damage_and_another_attacker_cannot_grant_permission(self):
        for prevented in (False, True):
            with self.subTest(prevented=prevented):
                game, source = self.combat_grant(821516 + prevented)
                other = self.add(game.engine, "Grizzly Bears")
                other.acquired_control_turn_count = -1
                spider = self.add(game.engine, "Giant Spider", seat="B")
                ring = self.add(game.engine, "Sol Ring", zone="graveyard")
                fog = self.add(game.engine, "Fog", zone="hand")
                scenario.prepare_checkpoint(self, game, source, mana={"G": 1})
                life = game.state.players["B"].life
                if prevented:
                    self.cast(game, "A", fog)
                    self.resolve_top(game)
                self.attack(game, [(source, "B"), (other, "B")])
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                scenario.accepted_action(self, game.act, "pilot:B", {
                    "action_id": "block", "blocks": {spider.ref: source.ref},
                })
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                self.assertEqual(life if prevented else life - 2, game.state.players["B"].life)
                self.assertEqual("battlefield" if prevented else "graveyard", game.state.cards[spider.object_id].zone)
                self.assertNotIn("temporary_play_permission", game.state.cards[ring.object_id].annotations)
                self.assertFalse(any(e.code == "permission.cast" for e in game.state.events))
                self.replay(game, load=True)

    def test_partner_pair_combines_identity_and_keeps_independent_command_costs(self):
        from quorune.commander_pairing import CommanderPairingError, CommanderPairingKind, validate_commander_pair
        from quorune.deck import CommanderDeckConstraints, DeckDefinition, DeckEntry, DeckLoader

        self.use_selected_catalog()
        names = ["Silas Renn, Seeker Adept", "Rograkh, Son of Rohgahh"]
        records = tuple(self.db.lookup(name) for name in names)
        constraints = CommanderDeckConstraints.from_commanders(records)
        self.assertEqual({"U", "B", "R"}, set(constraints.colors))
        self.assertFalse(constraints.permits_identity(self.db.lookup("Forest")))
        self.deck = DeckDefinition("Partner combat", [
            *(DeckEntry(name, 1, "commander") for name in names),
            DeckEntry("Island", 33), DeckEntry("Swamp", 33), DeckEntry("Mountain", 32),
        ], names)
        self.assertEqual([], DeckLoader(self.db).validate_commander_deck(self.deck))
        game = self.session(821518)
        pair = validate_commander_pair(self.db, game.engine.semantics, records)
        self.assertIn(CommanderPairingKind.PARTNER, {entry.kind for entry in pair if entry})
        with self.assertRaises(CommanderPairingError):
            validate_commander_pair(self.db, game.engine.semantics, (records[0], self.db.lookup("Isamaru, Hound of Konda")))
        command = {game.state.cards[key].printed_name: game.state.cards[key]
                   for key in game.state.players["A"].zones["command"]}
        self.assertEqual(set(names), set(command))
        first, second = (command[name] for name in names)
        self.assertTrue(first.is_commander and second.is_commander)
        self.assertNotEqual(first.commander_designation_id, second.commander_designation_id)
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        self.assert_closed(game, first)
        self.prepare(game, mana={"C": 4, "B": 2, "U": 2})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        for index, (card, remaining) in enumerate(((first, 5), (second, 5), (first, 0))):
            self.priority(game, "A")
            live = game.state.cards[card.object_id]
            self.assertEqual("command", live.zone)
            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            offer = next(row for row in rows if row.get("card") == live.ref)
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
            self.assertEqual(remaining, sum(game.state.players["A"].mana_pool.values()))
            if index == 0:
                self.cast(game, "B", counter, [game.state.stack[-1].ref])
                self.resolve_top(game)
                self.assertEqual("state.commander_zone", game.state.pending_decision.kind)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "command"})
            else:
                self.resolve_top(game)
                self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
        player = game.state.players["A"]
        self.assertEqual((2, 1), (player.commander_casts[first.oracle_id], player.commander_casts[second.oracle_id]))
        self.replay(game, load=True)

    def test_combat_recruit(self):
        game = self.session(8213)
        source = self.add(game.engine, "Lord of the Void")
        source.acquired_control_turn_count = -1
        creature = self.add(game.engine, "Cemetery Gatekeeper", seat="B", zone="library")
        scenario.prepare_checkpoint(self, game, source, mana={})
        self.attack(game, [(source, "B")])
        self.until(game, lambda state: self.trigger_count(state, source) == 1)
        self.resolve(game)
        self.assertEqual("battlefield", creature.zone)
        self.assertEqual("A", creature.controller)
        self.assertEqual(6, len(game.state.players["B"].zones["exile"]))
        self.replay(game)

    def test_combat_recruit_mandatory_choice_and_no_creatures(self):
        for number in (0, 2):
            with self.subTest(number=number):
                game = self.session(8250 + number)
                source = self.add(game.engine, "Lord of the Void")
                source.acquired_control_turn_count = -1
                cards = [self.add(game.engine, "Generic Bound Body", seat="B", zone="library", ref=f"hit-{i}")
                         for i in range(number)]
                scenario.prepare_checkpoint(self, game, mana={})
                self.attack(game, [(source, "B")])
                self.until(game, lambda state: self.trigger_count(state, source) == 1)
                decision = self.resolve(game)
                if number:
                    self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                    options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                    self.assertEqual({c.ref for c in cards}, {row["id"] for row in options})
                    game = self.replay(game, load=True)
                    command = {"action_id": "choose", "choice": cards[1].ref}
                    self.assertFalse(game.act("pilot:B", command).ok)
                    result = scenario.accepted_action(self, game.act, "pilot:A", command)
                    self.resolve(game)
                    self.assertEqual("A", game.state.cards[cards[1].object_id].controller)
                self.assertEqual(6 if number else 7, len(game.state.players["B"].zones["exile"]))
                self.replay(game, load=True)

    def test_graveyard_retaliation(self):
        game = self.session(8214)
        source = self.add(game.engine, "Vengeful Pharaoh", seat="B", zone="graveyard")
        attacker = self.add(game.engine, "Vial Smasher the Fierce")
        attacker.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source, mana={})
        self.attack(game, [(attacker, "B")])
        self.target(game, "B", [attacker.ref])
        self.resolve(game)
        self.assertEqual("graveyard", attacker.zone)
        self.assertEqual(source.object_id, game.state.players["B"].zones["library"][-1])
        self.replay(game)

    def test_paired_player_damage(self):
        game = self.session(7712)
        source = self.add(game.engine, "Sower of Discord", zone="hand")
        self.assert_closed(game, source)
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"B": 8, "R": 1})
        self.cast(game, "A", source)
        choice = self.resolve(game)
        self.assertEqual("replacement.order", choice.kind)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(6, len(rows))
        key = next(row["id"] for row in rows if row["id"].endswith('["A","B"]'))
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "replacement": key}).ok)
        self.assertIsNone(self.resolve(game))
        before = [game.state.players[p].life for p in "ABCD"]
        self.cast(game, "A", bolt, ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([3, 3, 0, 0], [life - game.state.players[p].life for p, life in zip("ABCD", before)])
        self.replay(game, load=True)

    def test_damage_floor_and_return(self):
        game = self.session(7713)
        source = self.add(game.engine, "Ojer Axonil, Deepest Might // Temple of Power", ref="god")
        self.assert_closed(game, source)
        bolts = [self.add(game.engine, "Lightning Bolt", zone="hand", ref=f"bolt{i}") for i in range(3)]
        scenario.prepare_checkpoint(self, game, mana={"R": 8})
        life = game.state.players["B"].life
        self.cast(game, "A", bolts[0], ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 4, game.state.players["B"].life)
        self.cast(game, "A", bolts[1], [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.state.cards[source.object_id].marked_damage)
        self.cast(game, "A", bolts[2], [source.ref])
        self.assertIsNone(self.resolve(game))
        from quorune.damage_turn_history import red_noncombat_damage
        self.assertEqual(10, red_noncombat_damage(game.state, "A"))
        returned = game.state.cards[source.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertTrue(returned.tapped)
        self.assertEqual("Temple of Power", returned.active_face)
        self.replay(game, load=True)

    def test_temple_after_two_red_spells(self):
        game = self.session(7714)
        source = self.add(game.engine, "Ojer Axonil, Deepest Might // Temple of Power", ref="temple")
        source.active_face = "Temple of Power"
        source.acquired_control_turn_count = -1
        spells = [self.add(game.engine, "Lightning Bolt", zone="hand", ref=f"burn{i}") for i in range(2)]
        scenario.prepare_checkpoint(self, game, mana={"R": 8})

        def transforms():
            return [a for a in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    if a["id"].startswith("activate:temple:") and "Transform" in a["label"]]

        life = game.state.players["B"].life
        for spell in spells:
            self.assertFalse(transforms())
            self.cast(game, "A", spell, ["B"])
            self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 6, game.state.players["B"].life)
        offer, = transforms()
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual("Ojer Axonil, Deepest Might", game.state.cards[source.object_id].active_face)
        self.replay(game, load=True)

    def test_first_spell_walker_choice(self):
        game = self.session(7715)
        self.add(game.engine, "Vial Smasher the Fierce")
        walkers = [self.add(game.engine, "Jace Beleren", seat=p, ref="walker" + p) for p in "BCD"]
        for walker in walkers:
            walker.counters["loyalty"] = 3
        body = self.add(game.engine, "Generic Bound Body", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"W": 2})
        self.cast(game, "A", body)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        seats = {row["id"] for row in choices}
        selected, = seats.intersection("BCD")
        self.assertEqual({selected, "walker" + selected}, seats)
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "choice": "walker" + selected}
        self.assertFalse(game.act("pilot:" + selected, command).ok)
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertIsNone(self.resolve(game))
        for walker in walkers:
            self.assertEqual(2 if walker.controller == selected else 3,
                             game.state.cards[walker.object_id].counters["loyalty"])
        self.replay(game, load=True)

    def test_first_spell_random_opponent_only_once(self):
        game = self.session(7711)
        source = self.add(game.engine, "Vial Smasher the Fierce")
        self.assert_closed(game, source)
        spells = [self.add(game.engine, "Generic Bound Body", zone="hand", ref=str(i)) for i in range(2)]
        scenario.prepare_checkpoint(self, game, mana={"W": 10})
        before = [game.state.players[p].life for p in "ABCD"]
        for spell in spells:
            self.cast(game, "A", spell)
            self.assertIsNone(self.resolve(game))
        loss = [life - game.state.players[p].life for p, life in zip("ABCD", before)]
        self.assertEqual(0, loss[0])
        self.assertEqual([0, 0, self.db.lookup("Generic Bound Body").mana_value], sorted(loss[1:]))
        self.replay(game, load=True)
