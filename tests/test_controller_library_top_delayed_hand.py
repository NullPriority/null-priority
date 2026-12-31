"""Unviewed own-library exile and one incarnation-bound next-end-step trigger."""

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from fixture_db_support import attach_fixture_db_deck
from native_database_fixture import native_database_setup, native_database_teardown
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.linked_exile_return_model import CONTROLLER_LIBRARY_TOP_HAND_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.replacement_effects import ReplacementClass, ReplacementEffect
from quorune.semantic_runtime import zone_replacements
from quorune.zone_object_state import reveal_exiled_card
from test_controller_creature_keyword_absence import register_card


_SOURCE = "Generic Sealed Library Source"
_PROFILE = "commander_review"
_LABEL = "Return linked exiled objects"


class LatestLinkedExileTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import DB_PATH

        attach_fixture_db_deck(
            cls, DB_PATH, "Latest linked exile",
            commander="Isamaru, Hound of Konda", land="Plains", land_count=30,
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _scene(self, seed, *, zone="battlefield", energy=0):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Unstable Amulet", zone=zone, ref="observer")
        self.assert_closed(game, source)
        game.state.players["A"].energy = energy
        return game, source

    def _start(self, game, *, mana=None, **reserves):
        for seat, pool in reserves.items():
            game.state.players[seat].mana_pool.update(pool)
        self.prepare(game, mana=mana or {})
        self.checkpoint(game)

    def _reject(self, game, seat, command):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def _offers(self, game, seat="A"):
        self.priority(game, seat)
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return {row["id"]: row for row in actions}

    def _activate(self, game, source, seat="A"):
        from scenario_protocol_fixture import accepted_action

        live = game.state.cards[source.object_id]
        key = f"activate:{live.ref}:ab3"
        offer = self._offers(game, seat)[key]
        self.assertEqual(2, offer["cost_summary"]["energy"])
        self.assertFalse(offer.get("target_schema"))
        before = game.state.players[seat].energy
        library = list(game.state.players[seat].zones["library"])
        original = live.logical_object_id
        accepted_action(self, game.act, "pilot:" + seat, {"action_id": key, "pay": "auto"})
        item = game.state.stack[-1]
        self.assertEqual(("activated_ability", seat, source.object_id, original, []),
                         (item.kind, item.controller, item.source_object_id, item.context["source_logical_object_id"], item.targets))
        self.assertEqual("ability:ab3", game.engine.semantics.get(item.semantic_key).ability_id)
        self.assertEqual(library, game.state.players[seat].zones["library"])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(before - 2, game.state.players[seat].energy)
        return item

    def _grant(self, game, card, seat="A"):
        from quorune.impulse_access import LATEST_PLAY_FIELD, current_temporary_play_permission

        live = game.state.cards[card.object_id]
        grant = current_temporary_play_permission(game.state, seat, live)
        if grant is None or LATEST_PLAY_FIELD not in grant:
            return None
        self.assertEqual(("exile", False, seat, True, True, False, live.logical_object_id),
                         (live.zone, live.face_down, grant["player"], grant["allow_land"], grant["allow_spell"],
                          grant["without_mana_cost"], grant["linked_play_incarnation"]))
        return grant

    def _hits(self, game, source):
        return [item for item in game.state.stack if item.kind == "triggered_ability"
                and item.source_object_id == source.object_id and item.context["event"] == "spell.cast"]

    def test_amulet_replacement_aware_enter_and_charge(self):
        import scenario_protocol_fixture as scenario

        for i, (modifier, controller, energy) in enumerate((
            (None, "A", 2), ("Solemnity", "C", 0), ("Vorinclex, Monstrous Raider", "A", 4),
            ("Vorinclex, Monstrous Raider", "B", 1), ("Strionic Resonator", "A", 4),
        )):
            with self.subTest(replacement=modifier, seat=controller):
                game, source = self._scene(1071400 + i, zone="hand")
                gift = self.add(game.engine, "Donate", zone="hand")
                if modifier:
                    observer = self.add(game.engine, modifier, seat=controller)
                    self.assert_closed(game, observer)
                self._start(game, mana={"C": 5, "R": 1, "U": 1})
                self.cast_for(game, "A", source, reserve={"C": 4, "U": 1})
                self.resolve_top(game)
                trigger, = game.state.stack
                self.assertEqual(("permanent.enter", source.object_id, 0),
                                 (trigger.context["event"], trigger.source_object_id, game.state.players["A"].energy))
                if modifier == "Strionic Resonator":
                    key, = [key for key in self._offers(game) if key.startswith("activate:" + observer.ref + ":")]
                    scenario.accepted_action(self, game.act, "pilot:A", {
                        "action_id": key, "targets": [trigger.ref], "pay": "auto", "reserve": {"C": 2, "U": 1},
                    })
                    self.resolve_top(game)
                    self.assertEqual(2, len(game.state.stack))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(energy, game.state.players["A"].energy)
                self.cast_for(game, "A", gift, ["B", game.state.cards[source.object_id].ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("B", game.state.cards[source.object_id].controller)
                self.assertEqual([energy, 0, 0, 0], [game.state.players[s].energy for s in "ABCD"])
                self.replay(game, load=True)

    def test_amulet_tap_and_two_energy_revalidated_before_result(self):
        for amount in (0, 1, 2, 4):
            with self.subTest(available=amount):
                game, source = self._scene(1071410 + amount, energy=amount)
                top = self.add(game.engine, "Lightning Bolt", zone="library")
                answer = self.add(game.engine, "Stifle", seat="B", zone="hand")
                self._start(game, B={"U": 1})
                key = f"activate:{source.ref}:ab3"
                command = {"action_id": key, "pay": "auto"}
                self.assertEqual(amount >= 2, key in self._offers(game))
                self._reject(game, "B", command)
                if amount < 2:
                    self._reject(game, "A", command)
                    self.assertEqual(amount, game.state.players["A"].energy)
                    self.assertFalse(game.state.cards[source.object_id].tapped)
                    continue
                self._reject(game, "A", {**command, "targets": ["D"]})
                self._reject(game, "A", {**command, "x": 1})
                self._reject(game, "A", {**command, "x": 0})
                self._reject(game, "A", {**command, "choices": {"x": 1}})
                self.assertEqual(amount, game.state.players["A"].energy)
                self.assertFalse(game.state.cards[source.object_id].tapped)
                self.assertFalse(game.state.stack)
                if amount == 2:
                    from quorune.errors import GameRuleError
                    from quorune.rules.activation import commit

                    pay_resources = commit._commit_resource_costs
                    charged = []

                    def fail_after_charge(host, *args, **kwargs):
                        pay_resources(host, *args, **kwargs)
                        charged.append((host.state.players["A"].energy, host.state.cards[source.object_id].tapped))
                        raise GameRuleError("Injected failure after real tap and energy payment")

                    with patch.object(commit, "_commit_resource_costs", side_effect=fail_after_charge):
                        self._reject(game, "A", command)
                    self.assertEqual([(0, True)], charged)
                    self.assertEqual(2, game.state.players["A"].energy)
                    self.assertFalse(game.state.cards[source.object_id].tapped)
                    self.assertEqual("library", game.state.cards[top.object_id].zone)
                    self.assertIn(key, self._offers(game))
                activation = self._activate(game, source)
                self.assertNotIn(key, self._offers(game))
                self._reject(game, "A", command)
                self.cast_for(game, "B", answer, [activation.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(amount - 2, game.state.players["A"].energy)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertEqual("library", game.state.cards[top.object_id].zone)
                self.assertIsNone(self._grant(game, top))
                self.replay(game, load=True)

        game, source = self._scene(1071418, energy=2)
        draw = self.add(game.engine, "Reach Through Mists", zone="hand")
        second = self.add(game.engine, "Mountain", zone="library")
        first = self.add(game.engine, "Shock", zone="library")
        self._start(game, mana={"U": 1})
        self._activate(game, source)
        self.cast_for(game, "A", draw)
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[first.object_id].zone)
        self.assertEqual("library", game.state.cards[second.object_id].zone)
        self.resolve_top(game)
        self.assertIsNotNone(self._grant(game, second))
        self.assertIsNone(self._grant(game, first))
        self.replay(game, load=True)

    def _two_results(self, seed, *, second=True, initial="Shock", counter=False):
        game, source = self._scene(seed, energy=4)
        untap = self.add(game.engine, "Dramatic Reversal", zone="hand")
        if not second:
            for oid in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(oid, "outside", log=False)
        next_card = self.add(game.engine, "Lightning Bolt", zone="library") if second else None
        first = self.add(game.engine, initial, zone="library", ref="first-exile")
        if counter:
            stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self._start(game, mana={"C": 2, "U": 1, "R": 3}, B={"U": 1} if counter else {})
        self._activate(game, source)
        self.resolve_top(game)
        self.assertIsNotNone(self._grant(game, first))
        self.cast_for(game, "A", untap, reserve={"R": 3, "C": 1})
        self.assertIsNone(self.resolve(game))
        self._activate(game, source)
        self.assertIsNotNone(self._grant(game, first))
        if counter:
            self.cast_for(game, "B", stifle, [game.state.stack[-1].ref])
        return game, source, first, next_card

    def _replacement_result(self):
        game, _, first, later = self._two_results(1071419, counter=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("library", game.state.cards[later.object_id].zone)
        self.assertEqual(0, game.state.players["A"].energy)
        self.assertIsNotNone(self._grant(game, first))
        self.replay(game, load=True)

        game, _, first, later = self._two_results(1071420)
        original = zone_replacements.collect_zone_change_replacement_effects
        redirect = ReplacementEffect(
            "test:library-exile-redirect", "test:destination", "zone.change", ReplacementClass.OTHER,
            # Replay starts at the first activation. Only the later card is redirected.
            conditions={"origin": {"eq": "library"}, "destination": {"eq": "exile"},
                        "object_ref": {"eq": later.ref}},
            operations=({"op": "set", "field": "destination", "value": "graveyard"},),
        )

        def with_redirect(host, **kwargs):
            return (*original(host, **kwargs), redirect)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", with_redirect):
            self.resolve_top(game)
            self.assertEqual("graveyard", game.state.cards[later.object_id].zone)
            self.assertIsNone(self._grant(game, later))
            self.assertIsNotNone(self._grant(game, first))
            restored = self.replay(game, load=True)
            self.assertEqual("graveyard", restored.state.cards[later.object_id].zone)
            self.assertIsNone(self._grant(restored, later))
            self.assertIsNotNone(self._grant(restored, first))
        game, _, first, _ = self._two_results(1071421, second=False)
        self.assertFalse(game.state.players["A"].zones["library"])
        self.resolve_top(game)
        self.assertIsNotNone(self._grant(game, first))
        self.assertEqual(0, game.state.players["A"].energy)
        self.replay(game, load=True)

    def _copy_activation(self):
        import scenario_protocol_fixture as scenario

        game, source = self._scene(1071422, energy=2)
        own = self.add(game.engine, "Shock", zone="library")
        foreign = self.add(game.engine, "Island", zone="library", seat="B")
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        self._start(game, mana={"R": 1}, B={"R": 3})
        original = self._activate(game, source)
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": self.action(game, "B", favor)["id"], "modes": ["mode_1"],
            "targets": [original.ref], "pay": "auto",
        })
        self.resolve_top(game)
        copy = game.state.stack[-1]
        self.assertEqual(("B", original.ref, source.object_id, source.logical_object_id),
                         (copy.controller, copy.context["copied_from_stack"], copy.source_object_id,
                          copy.context["source_logical_object_id"]))
        self.assertEqual(0, game.state.players["B"].energy)
        self.resolve_top(game)
        self.assertEqual("library", game.state.cards[own.object_id].zone)
        self.assertIsNotNone(self._grant(game, foreign, "B"))
        self.assertIsNone(self._grant(game, foreign))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertIsNotNone(self._grant(game, foreign, "B"))
        self.assertIsNotNone(self._grant(game, own))
        self.assertIsNone(self._grant(game, own, "B"))
        self.replay(game, load=True)

    def _controller_and_blink(self, blink):
        game, source = self._scene(1071423 + blink, energy=4)
        original_id = source.logical_object_id
        later = self.add(game.engine, "Island", zone="library", seat="A" if blink else "B")
        first = self.add(game.engine, "Mountain", zone="library")
        if blink:
            other = self.add(game.engine, "Sol Ring")
            change = self.add(game.engine, "Ghostly Flicker", zone="hand")
        else:
            untap = self.add(game.engine, "Dramatic Reversal", zone="hand")
            change = self.add(game.engine, "Donate", zone="hand")
            game.state.players["B"].energy = 2
        self._start(game, mana={"C": 3, "U": 2})
        self._activate(game, source)
        self.resolve_top(game)
        if blink:
            self.cast_for(game, "A", change, [source.ref, other.ref])
        else:
            self.cast_for(game, "A", untap, reserve={"C": 2, "U": 1})
            self.assertIsNone(self.resolve(game))
            self.cast_for(game, "A", change, ["B", source.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(blink, current.logical_object_id != original_id)
        self.assertIsNotNone(self._grant(game, first))
        if not blink:
            self._reject(game, "A", {"action_id": f"activate:{current.ref}:ab3", "pay": "auto"})
            self.assertEqual(2, game.state.players["A"].energy)
        seat = "A" if blink else "B"
        self._activate(game, current, seat)
        self.resolve_top(game)
        self.assertIsNotNone(self._grant(game, later, seat))
        self.assertIsNotNone(self._grant(game, first))
        self.assertIsNone(self._grant(game, first, "B"))
        self.replay(game, load=True)

    def test_amulet_latest_actual_exile_and_actor_identity(self):
        self._replacement_result()
        self._copy_activation()
        for blink in (False, True):
            with self.subTest(blink=blink):
                self._controller_and_blink(blink)
        game, first = self._scene(1071425, energy=4)
        second = self.add(game.engine, "Unstable Amulet", ref="another-amulet")
        bottom = self.add(game.engine, "Mountain", zone="library")
        top = self.add(game.engine, "Island", zone="library")
        destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        self._start(game, B={"W": 2})
        self._activate(game, first)
        self._activate(game, second)
        self.resolve_top(game)
        self.assertIsNotNone(self._grant(game, top))
        self.cast_for(game, "B", destroy, [first.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[first.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertIsNotNone(self._grant(game, bottom))
        self.assertIsNotNone(self._grant(game, top))
        self.assertIn("play-land:" + bottom.ref, self._offers(game))
        turn = game.state.turn_sequence
        self.until(game, lambda g: g.state.turn_sequence > turn and g.state.phase == "precombat_main")
        self.assertIsNotNone(self._grant(game, bottom))
        self.assertNotIn("play-land:" + bottom.ref, self._offers(game))
        self._reject(game, "A", {"action_id": "play-land:" + bottom.ref})
        self.replay(game, load=True)

        # Supersession removes only the Amulet permission. Squee's own
        # ordinary cast from exile remains available after the next card.
        game, _, squee, later = self._two_results(1071426, initial="Squee, the Immortal")
        self.resolve_top(game)
        self.assertIsNone(self._grant(game, squee))
        self.assertIsNotNone(self._grant(game, later))
        self.cast_for(game, "A", squee)
        self.assertEqual(1, len([i for i in game.state.stack if i.kind == "triggered_ability"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[squee.object_id].zone)
        self.replay(game, load=True)

        game, source = self._scene(1071427, energy=2)
        prize = self.add(game.engine, "Lightning Bolt", zone="library")
        pull = self.add(game.engine, "Pull from Eternity", zone="hand")
        cremate = self.add(game.engine, "Cremate", zone="hand")
        self._start(game, mana={"W": 1, "B": 1, "R": 1})
        self._activate(game, source)
        self.resolve_top(game)
        exile = game.state.cards[prize.object_id]
        original = exile.logical_object_id
        action = self.action(game, "A", exile)
        self.cast_for(game, "A", pull, [exile.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[prize.object_id].zone)
        self.cast_for(game, "A", cremate, [game.state.cards[prize.object_id].ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[prize.object_id]
        self.assertEqual("exile", current.zone)
        self.assertNotEqual(original, current.logical_object_id)
        self.assertIsNone(self._grant(game, current))
        self.assertNotIn("cast:" + current.ref, self._offers(game))
        self._reject(game, "A", {"action_id": action["id"], "targets": ["B"], "pay": "auto"})
        self.replay(game, load=True)

    def test_amulet_normal_land_and_spell_rules_and_private_views(self):
        import scenario_protocol_fixture as scenario
        from quorune.impulse_access import LATEST_PLAY_FIELD

        game, source = self._scene(1071430, energy=4)
        other = self.add(game.engine, "Unstable Amulet", ref="separate-source")
        second = self.add(game.engine, "Forest", zone="library", ref="next-land")
        land = self.add(game.engine, "Island", zone="library", ref="current-land")
        # The generic fixture gives an added card to its owner as known information.
        # Begin with two genuinely unseen library cards, before either activation.
        for card in (land, second):
            card.known_to.clear()
            card.revealed_to.clear()
        self._start(game)
        self._activate(game, source)
        self._activate(game, other)
        viewers = ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator")
        for principal in viewers:
            packet = json.dumps(game.packet(principal, full=True))
            self.assertNotIn(land.ref, packet)
            self.assertNotIn(second.ref, packet)
        self.resolve_top(game)
        for principal in viewers:
            packet = json.dumps(game.packet(principal, full=True))
            self.assertIn(land.ref, packet)
            self.assertNotIn(second.ref, packet)
        play = {"action_id": "play-land:" + land.ref}
        self.assertNotIn(play["action_id"], self._offers(game))
        self._reject(game, "A", play)
        self.resolve_top(game)
        game = self.replay(game, load=True)
        for principal in viewers:
            packet = json.dumps(game.packet(principal, full=True))
            self.assertIn(land.ref, packet)
            self.assertIn(second.ref, packet)
        self.assertIn(play["action_id"], self._offers(game))
        self._reject(game, "B", play)
        scenario.accepted_action(self, game.act, "pilot:A", play)
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.assertNotIn(LATEST_PLAY_FIELD, game.state.cards[land.object_id].annotations)
        self.assertFalse(game.state.stack)
        self.assertEqual(0, game.state.players["A"].land_plays_remaining)
        self.assertNotIn("play-land:" + second.ref, self._offers(game))
        self._reject(game, "A", {"action_id": "play-land:" + second.ref})
        self.assertIsNotNone(self._grant(game, second))
        self.replay(game, load=True)

        game, source = self._scene(1071431, energy=2)
        creature = self.add(game.engine, "Grizzly Bears", zone="library")
        response = self.add(game.engine, "Shock", zone="hand")
        self._start(game, mana={"R": 1, "C": 1, "G": 1})
        self.cast_for(game, "A", response, ["D"])
        self._activate(game, source)
        self.resolve_top(game)
        cast_id = "cast:" + creature.ref
        self.assertNotIn(cast_id, self._offers(game))
        self._reject(game, "A", {"action_id": cast_id, "pay": "auto"})
        self.resolve_top(game)
        self.assertIn(cast_id, self._offers(game))
        self._reject(game, "A", {"action_id": cast_id, "pay": "manual", "payment": {}})
        self.cast_for(game, "A", creature)
        self.assertEqual(1, len(self._hits(game, source)))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[creature.object_id].zone)
        self.assertEqual([39, 39, 37], [game.state.players[s].life for s in "BCD"])
        self.replay(game, load=True)

        game, source = self._scene(1071432, energy=2)
        top = self.add(game.engine, "Lightning Bolt", zone="library")
        fist = self.add(game.engine, "Fist of Suns")
        self.assert_closed(game, fist)
        colors = dict.fromkeys("WUBRG", 1)
        self._start(game, mana=colors)
        self._activate(game, source)
        self.resolve_top(game)
        offer = self.action(game, "A", top)
        prices = offer["cost_options"]
        alternative, = [row["id"] for row in prices if row["id"].startswith("battlefield-alternative:")]
        self.assertTrue(any(row["id"] == "normal" for row in prices))
        command = {"action_id": offer["id"], "pay": "manual", "targets": ["D"], "payment": colors,
                   "cost_option": alternative}
        self._reject(game, "A", {**command, "cost_option": "without_mana_cost", "payment": {}})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual(1, len(self._hits(game, source)))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertNotIn(LATEST_PLAY_FIELD, game.state.cards[top.object_id].annotations)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([39, 39, 36], [game.state.players[s].life for s in "BCD"])
        self.replay(game, load=True)

    def _outside_cast(self):
        import scenario_protocol_fixture as scenario

        game, source = self._scene(1071440)
        maker = self.add(game.engine, "Garth One-Eye")
        maker.acquired_control_turn_count = -1
        self.assert_closed(game, maker)
        self._start(game)
        ability, = [key for key in self._offers(game) if key.startswith("activate:" + maker.ref + ":")]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": ability, "pay": "auto"})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card_name": "Black Lotus"})
        options = game.state.pending_decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        option, = options["cast_options"]
        original, = [c for c in game.state.cards.values() if c.ref == option["card"]]
        self.assertEqual(("outside", "card_copy"), (original.zone, original.object_kind))
        self.assertFalse(self._hits(game, source))
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "choose", "choice": "cast",
            "cast": {"card": original.ref, "cost_option": option["id"], "pay": "auto", "targets": []},
        })
        spell, = [item for item in game.state.stack if item.kind == "spell"]
        self.assertEqual("outside", spell.context["cast_origin"])
        self.assertEqual(1, len(self._hits(game, source)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([39, 39, 39], [game.state.players[s].life for s in "BCD"])
        self.replay(game, load=True)

    def test_amulet_nonhand_cast_all_opponents_and_copy_filter(self):
        import scenario_protocol_fixture as scenario
        from quorune.flashback import FLASHBACK_CAST_OPTION_ID

        self._outside_cast()
        game, source = self._scene(1071441)
        grave = self.add(game.engine, "Squee, the Immortal", zone="graveyard")
        hand = self.add(game.engine, "Grizzly Bears", zone="hand")
        commander = next(game.state.cards[oid] for oid in game.state.players["A"].zones["command"])
        self._start(game, mana={"W": 1, "C": 2, "G": 1, "R": 2})
        self.cast_for(game, "A", hand, reserve={"W": 1, "C": 1, "R": 2})
        self.assertFalse(self._hits(game, source))
        self.assertIsNone(self.resolve(game))
        for card, origin, life in ((commander, "command", 39), (grave, "graveyard", 38)):
            self.cast_for(game, "A", card)
            hit, = self._hits(game, source)
            self.assertEqual((origin, "A", []), (hit.context["from"], hit.controller, hit.targets))
            self.resolve_top(game)
            self.assertEqual("spell", game.state.stack[-1].kind)
            self.assertEqual([40, life, life, life], [game.state.players[s].life for s in "ABCD"])
            self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

        game, source = self._scene(1071442)
        gift = self.add(game.engine, "Donate", zone="hand")
        draw = self.add(game.engine, "Think Twice", seat="B", zone="graveyard")
        commander = next(game.state.cards[oid] for oid in game.state.players["A"].zones["command"])
        self._start(game, mana={"C": 2, "U": 1, "W": 1}, B={"C": 2, "U": 1})
        self.cast_for(game, "A", gift, ["B", source.ref], reserve={"W": 1})
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", commander)
        self.assertFalse(self._hits(game, source))
        self.assertIsNone(self.resolve(game))
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": self.action(game, "B", draw)["id"], "cost_option": FLASHBACK_CAST_OPTION_ID,
            "pay": "auto",
        })
        hit, = self._hits(game, source)
        self.assertEqual("B", hit.controller)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([39, 40, 39, 39], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

        game, source = self._scene(1071443, energy=2)
        bolt = self.add(game.engine, "Lightning Bolt", zone="library")
        echo = self.add(game.engine, "Twincast", zone="hand")
        shield = self.add(game.engine, "Mending Hands", seat="B", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="C", zone="hand")
        destroy = self.add(game.engine, "Disenchant", seat="D", zone="hand")
        self._start(game, mana={"U": 2, "R": 1}, B={"W": 1}, C={"U": 2}, D={"W": 2})
        self._activate(game, source)
        self.resolve_top(game)
        self.cast_for(game, "A", bolt, ["C"])
        original, hit = game.state.stack
        self.assertEqual("exile", hit.context["from"])
        self.cast_for(game, "A", echo, [original.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": ["D"]})
        self.assertEqual("spell_copy", game.state.stack[-1].kind)
        self.assertEqual([hit.ref], [i.ref for i in self._hits(game, source)])
        self.resolve_top(game)
        self.cast_for(game, "B", shield, ["B"])
        self.resolve_top(game)
        self.cast_for(game, "C", counter, [original.ref])
        self.resolve_top(game)
        self.cast_for(game, "D", destroy, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[bolt.object_id].zone)
        self.assertEqual([hit.ref], [i.ref for i in game.state.stack])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 40, 39, 36], [game.state.players[s].life for s in "ABCD"])
        self.replay(game, load=True)

    def _registered_price(self):
        from quorune.rules.controller_top_exile_activation import (
            LATEST_EXILE_FIELD, LATEST_EXILE_REQUIRED, LATEST_EXILE_TEMPLATE,
        )
        from quorune.replacement.immutable import thaw_value

        record = self.db.by_oracle_id("f3d4f5ab-0ff4-48e1-8cf0-163b290804a5")
        self.assertEqual(("Unstable Amulet", "{1}{R}", "Artifact"), (record.name, record.mana_cost, record.type_line))
        self.assertEqual(3, len(self.db.rulings(record)))
        params = {"capability_registry": self.registry, "capability_profile": _PROFILE}
        ir = compile_oracle_card(record, **params)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, casts, active = ir.faces[0].nodes
        self.assertEqual(record.oracle_text.splitlines(),
                         [record.oracle_text[n.span.start:n.span.end] for n in (entry, casts, active)])
        self.assertTrue(all(n.lowerable for n in (entry, casts, active)))
        self.assertEqual(("permanent.enter.self", "spell.cast", "activate"), (entry.event, casts.event, active.event))
        self.assertEqual(("energy", 2), (entry.effects[0]["counter"], entry.effects[0]["amount"]))
        self.assertEqual(("damage_each_opponent", 1), (casts.effects[0]["op"], casts.effects[0]["amount"]))
        self.assertIn({"field": "from", "op": "ne", "value": "hand"}, casts.event_condition["all"])
        self.assertEqual((LATEST_EXILE_TEMPLATE, "battlefield", None), (active.template_id, active.active_zone, active.target_schema))
        self.assertEqual(("{T}, Pay {E}{E}", True, 2), tuple(active.cost[k] for k in ("text", "tap_source", "energy_payment")))
        report, registry = register_card(self.db, self.registry, record.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual(3, len(report["ability_bindings"]))
        self.assertTrue(all(b["strict"] for b in report["ability_bindings"]))
        programs = {p.ability_id: p for p in registry.programs_for_oracle(record.oracle_id)}
        self.assertEqual({"trigger:front:n1", "trigger:front:n2", "ability:ab3"}, set(programs))
        program = programs["ability:ab3"]
        effect, = thaw_value(program.effects)
        self.assertEqual({"op": "exile_top_library_card", "player": "$controller", LATEST_EXILE_FIELD: 1}, effect)

        def bind(candidate):
            return bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile=_PROFILE)

        for dep in LATEST_EXILE_REQUIRED:
            with self.subTest(without=dep):
                self.assertIn(dep, program.capability_dependencies)
                rest = [d for d in program.capability_dependencies if d != dep]
                bad = replace(program, capability_dependencies=rest, capability_closure=self.registry.closure(
                    rest, profile=_PROFILE).to_dict())
                denied = bind(bad)
                self.assertFalse(denied["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + dep, denied["blockers"])
        for wrong in ({"player": "$target.0"}, {LATEST_EXILE_FIELD: True}, {"without_mana_cost": True}):
            self.assertFalse(bind(replace(program, effects=[{**effect, **wrong}]))["strict"])
        for field in ({"tap_source": False}, {"energy_payment": 1}, {"energy_payment": True}, {"life_payment": 1}):
            self.assertFalse(bind(replace(program, cost_schema={**program.cost_schema, **field}))["strict"])
        self.assertFalse(bind(replace(program, handlers=[]))["strict"])
        for before, after in (("Pay {E}{E}", "Pay {E}"), ("{T}, Pay", "Pay"), ("top card", "top two cards"),
                              ("your library", "an opponent's library"), ("play it", "cast it"),
                              ("until you exile another card with this artifact", "this turn")):
            self.assertIn(before, record.oracle_text)
            altered = replace(record, oracle_text=record.oracle_text.replace(before, after))
            changed = compile_oracle_card(altered, **params)
            self.assertNotIn(LATEST_EXILE_TEMPLATE, [n.template_id for n in changed.faces[0].nodes])
        self.assertTrue(bind(program)["strict"])
        return record

    def _verified_withdrawals(self, record, required=None):
        from copy import deepcopy
        from common import ROOT
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.controller_top_exile_activation import LATEST_EXILE_REQUIRED
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for dep in required or LATEST_EXILE_REQUIRED:
            with self.subTest(live_supplier=dep):
                doc = deepcopy(raw)
                row = next(r for r in doc["capabilities"] if r["id"] == dep)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Withheld latest-exile authority"])
                withheld = build_verified_capability_registry(doc, declaration_source=declarations, discovered_test_ids=known)
                ir = compile_oracle_card(record, capability_registry=withheld, capability_profile=_PROFILE)
                self.assertNotEqual("exact", ir.status)
                blockers = {b for r in ir.material_residuals for b in r.blockers}
                self.assertIn("capability:status:" + dep + ":blocked", blockers)
                self.assertFalse(any("unverified" in b for b in blockers))
                denied, _ = register_card(self.db, withheld, record.name)
                self.assertFalse(denied["strict_capability_ready"])
                sibling, _ = register_card(self.db, withheld, "Lightning Bolt")
                self.assertTrue(sibling["strict_capability_ready"], sibling["blockers"])
        live, _ = register_card(self.db, self.registry, record.name)
        self.assertTrue(live["strict_capability_ready"], live["blockers"])

    def test_amulet_permission_withdrawal_and_handoff_omission(self):
        from copy import deepcopy
        from quorune import impulse_access as access
        from quorune.effect_runtime.library_top_exile import apply_exile_top_library_card
        from quorune.errors import GameRuleError
        from quorune.rules.controller_top_exile_activation import latest_exile_effect

        record = self._registered_price()
        self._verified_withdrawals(record)
        game, source, first, next_card = self._two_results(1071450)
        historical = deepcopy(self._grant(game, first))
        before = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            apply_exile_top_library_card(game.engine, {**latest_exile_effect(), "player": "A"},
                                         actor="A", operation="exile_top_library_card", reason="unbound")
        self.assertEqual(before, authoritative_state_hash(game.state))
        for override in ({"without_mana_cost": True}, {"player": "B"}, {"linked_play_incarnation": ""}):
            self.assertFalse(access.temporary_play_permission_is_current(
                game.state, "A", game.state.cards[first.object_id], {**historical, **override},
            ))
        damaged = self.replay(game, load=True)
        edited = damaged.state.cards[first.object_id].annotations[access.LATEST_PLAY_FIELD]
        edited["without_mana_cost"] = True
        self.assertIsNone(self._grant(damaged, first))
        self.assertEqual(before, authoritative_state_hash(game.state))
        for omitted_name in ("grant_latest_linked_normal_play", "_supersede_latest_play"):
            with self.subTest(omitted=omitted_name):
                mutant = self.replay(game, load=True)
                original = getattr(access, omitted_name)
                with patch.object(access, omitted_name, return_value=None) as omitted:
                    self.resolve_top(mutant)
                self.assertTrue(omitted.called)
                self.assertIs(getattr(access, omitted_name), original)
                self.assertEqual("exile", mutant.state.cards[next_card.object_id].zone)
                self.assertIsNotNone(self._grant(mutant, first))
                self.assertEqual(omitted_name == "_supersede_latest_play", bool(self._grant(mutant, next_card)))
                self.assertIn("cast:" + first.ref, self._offers(mutant))
                self.assertEqual(before, authoritative_state_hash(game.state))

        self.resolve_top(game)
        self.assertIsNone(self._grant(game, first))
        self.assertFalse(access.temporary_play_permission_is_current(game.state, "A", game.state.cards[first.object_id], historical))
        self.assertIsNotNone(self._grant(game, next_card))
        self.assertNotIn("cast:" + first.ref, self._offers(game))
        self._reject(game, "A", {"action_id": "cast:" + first.ref, "pay": "auto", "targets": ["C"]})
        self.cast_for(game, "A", next_card, ["B"])
        self.assertEqual(1, len(self._hits(game, source)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([36, 39, 39], [game.state.players[s].life for s in "BCD"])
        self.replay(game, load=True)


class CastLatestExileTests(InheritedNativeFixture, unittest.TestCase):
    name = "Superior Foes of Spider-Man"
    oracle_id = "a6a7af21-e52c-4f7f-a57f-bd365d075966"
    _grant = LatestLinkedExileTests._grant
    _offers = LatestLinkedExileTests._offers
    _reject = LatestLinkedExileTests._reject
    _start = LatestLinkedExileTests._start
    _hits = LatestLinkedExileTests._hits
    _verified_withdrawals = LatestLinkedExileTests._verified_withdrawals

    @classmethod
    def setUpClass(cls):
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import DB_PATH, ROOT
        from scripts.build_test_database import build_fixture_database, export_fixture, read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        records = folder / "latest.json"
        names = ["Isamaru, Hound of Konda", "Plains", "Forest", "Island", "Grizzly Bears", "Lightning Bolt",
                 "Hill Giant", "Sliver Construct", "Stone Golem", "Unsummon", "Stifle", "Counterspell",
                 "Strionic Resonator"]
        if pinned := os.environ.get("QUORUNE_PINNED_CARD_DB"):
            export_fixture(Path(pinned), records, [], [cls.name, *names])
        else:
            export_fixture(DB_PATH, records, [], names)
            payload = read_card_fixture(records)
            compact = read_card_fixture(ROOT / "tests/fixtures/pinned-ci-backfill-part-02-cards.json")
            for key in ("cards", "rulings"):
                payload[key].extend(row for row in compact[key] if row["oracle_id"] == cls.oracle_id)
            records.write_text(json.dumps(payload), encoding="utf8")
        db = folder / "latest.sqlite3"
        build_fixture_database([records], db)
        attach_fixture_db_deck(cls, db, "Cast and play latest", commander="Isamaru, Hound of Konda", land="Plains")

    def _game(self, seed, *, cast=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.name, ref="observer", zone="hand" if cast else "battlefield")
        self.assert_closed(game, source)
        return game, source

    def _top(self, game, name, ref):
        card = self.add(game.engine, name, zone="library", ref=ref)
        card.known_to.clear()
        card.revealed_to.clear()
        return card

    def _answer(self, game, choice="apply"):
        from scenario_protocol_fixture import accepted_action

        self.assertEqual("semantic.choice", game.state.pending_decision.kind)
        self.assertEqual(["pilot:A"], game.pending_principals())
        accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": choice})

    def _offer(self, game, source):
        trigger, = self._hits(game, source)
        self.assertEqual(("A", source.logical_object_id), (trigger.controller, trigger.context["source_logical_object_id"]))
        self.assertFalse(trigger.targets)
        self.assertGreaterEqual(trigger.context["mana_value"], 4)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        return trigger

    def test_latest_cast_current_choice_owner(self):
        from quorune.card_programs.runtime_requirements import needs_live_choice_binding
        from quorune.rules.controller_top_exile_activation import CAST_LATEST_FIELD, cast_latest_offer
        from runtime_assertion_support import assert_current_choice_owner

        assert_current_choice_owner(
            self, self.name, "trigger:front:n2", "offer_optional_effect",
            "choice.effect.optional-fixed.v1", ("effect.choice.optional_fixed",),
        )
        unmarked = cast_latest_offer()
        del unmarked[CAST_LATEST_FIELD]
        self.assertFalse(needs_live_choice_binding(unmarked))

    def test_latest_cast_dispatch_and_restore(self):
        from runtime_assertion_support import assert_linked_choice_dispatch

        game, _, first, later, _ = self._second_trigger(866021)
        restored = assert_linked_choice_dispatch(
            self, game, "offer_optional_effect", {"choice": "apply"}, {"choice": "decline"},
        )
        self.assertIsNone(self._grant(restored, first))
        self.assertIsNotNone(self._grant(restored, later))
        self.replay(restored, load=True)

    def test_latest_cast_original_and_dependencies(self):
        from quorune.card_programs.validation import rulings_source_hash
        from quorune.replacement.immutable import thaw_value
        from quorune.rules.controller_top_exile_activation import CAST_LATEST_REQUIRED, LATEST_EXILE_FIELD

        card = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual((self.name, "{2}{R}", 3, "Creature \u2014 Human Rogue Villain", "3", "3", "normal"),
                         (card.name, card.mana_cost, card.mana_value, card.type_line, card.power, card.toughness, card.layout))
        self.assertFalse(card.faces)
        self.assertEqual(("Trample",), card.keywords)
        ruling, = self.db.rulings(card)
        self.assertEqual(("2025-09-19", "wotc", "You must follow all normal timing rules when playing a land "
                          "or casting a spell this way."), (ruling.published_at, ruling.source, ruling.comment))
        params = {"capability_registry": self.registry, "capability_profile": _PROFILE}
        ir = compile_oracle_card(card, **params)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(["Trample", "Whenever you cast a spell with mana value 4 or greater, you may exile the top "
                          "card of your library. If you do, you may play that card until you exile another card with "
                          "this creature."], [card.oracle_text[n.span.start:n.span.end] for n in ir.faces[0].nodes])
        self.assertTrue(all(n.lowerable for n in ir.faces[0].nodes))
        report, registry = register_card(self.db, self.registry, self.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        trigger, = registry.programs_for_oracle(card.oracle_id, event="spell.cast")
        self.assertEqual("trigger:front:n2", trigger.ability_id)
        self.assertEqual(rulings_source_hash(self.db, card), trigger.provenance["source_rulings_hash"])
        self.assertEqual({"all": [{"field": "controller", "op": "eq", "value": "$source.controller"},
                                  {"field": "mana_value", "op": "gte", "value": 4}]}, trigger.event_condition)
        self._verified_withdrawals(card, CAST_LATEST_REQUIRED)

        def binding(program):
            return bind_semantic_program_runtime(program, capability_registry=self.registry, profile=_PROFILE)

        for dep in CAST_LATEST_REQUIRED:
            remaining = tuple(d for d in trigger.capability_dependencies if d != dep)
            reduced = replace(trigger, capability_dependencies=remaining,
                              capability_closure=self.registry.closure(remaining, profile=_PROFILE).to_dict())
            self.assertIn("capability:undeclared_runtime_dependency:" + dep, binding(reduced)["blockers"])
        offer, = thaw_value(trigger.effects)
        child, = offer["effects"]
        for change in ({LATEST_EXILE_FIELD: 1}, {LATEST_EXILE_FIELD: 2.0}, {"player": "$target.0"},
                       {"without_mana_cost": True}):
            self.assertFalse(binding(replace(trigger, effects=[{**offer, "effects": [{**child, **change}]}]))["strict"])
        for changed in (replace(trigger, effects=[child]), replace(trigger, event_condition=None),
                        replace(trigger, event="spell.copy")):
            self.assertFalse(binding(changed)["strict"])
        for old, new in (("4 or greater", "3 or greater"), ("you cast", "an opponent casts"),
                         ("another card", "another spell"), ("play that card", "cast that card")):
            altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(altered, **params).status)

    def test_latest_cast_normal_timing_and_private_replay(self):
        from scenario_protocol_fixture import accepted_action

        for index, name in enumerate(("Forest", "Grizzly Bears")):
            with self.subTest(result=name):
                game, source = self._game(866001 + index, cast=True)
                spell = self.add(game.engine, "Hill Giant", zone="hand")
                hidden = self._top(game, "Island", "hidden-next")
                prize = self._top(game, name, "blind-prize")
                self._start(game, mana={"C": 6, "G": 1, "R": 2})
                self.cast_for(game, "A", source, reserve={"C": 4, "R": 1, "G": 1})
                self.resolve_top(game)
                self.assertIn("trample", game.engine._combat_keywords(game.state.cards[source.object_id]))
                self.cast_for(game, "A", spell, reserve={"C": 1, "G": 1})
                self._offer(game, source)
                game = self.replay(game, load=True)
                for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
                    public = json.dumps(game.packet(viewer, full=True))
                    self.assertNotIn(prize.ref, public)
                    self.assertNotIn(hidden.ref, public)
                command = {"action_id": "choose", "choice": "apply"}
                self._reject(game, "B", command)
                for bad in ({"choice": "cast"}, {"card": hidden.ref}, {"cards": [prize.ref]}, {"player": "C"}):
                    self._reject(game, "A", {**command, **bad})
                self._answer(game)
                self._reject(game, "A", command)
                self.assertIsNotNone(self._grant(game, prize))
                for viewer in ("pilot:A", "pilot:B", "spectator"):
                    public = json.dumps(game.packet(viewer, full=True))
                    self.assertIn(prize.ref, public)
                    self.assertNotIn(hidden.ref, public)
                key = ("cast:" if index else "play-land:") + prize.ref
                play = {"action_id": key, **({"pay": "auto"} if index else {})}
                self.assertNotIn(key, self._offers(game))
                self._reject(game, "A", play)
                self.resolve_top(game)
                self.assertIn(key, self._offers(game))
                self._reject(game, "B", play)
                if index:
                    self._reject(game, "A", {"action_id": key, "pay": "manual", "payment": {}})
                    self.cast_for(game, "A", prize)
                    self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                    self.resolve_top(game)
                else:
                    accepted_action(self, game.act, "pilot:A", play)
                    self.assertEqual(0, game.state.players["A"].land_plays_remaining)
                self.assertEqual("battlefield", game.state.cards[prize.object_id].zone)
                self.assertIsNone(self._grant(game, prize))
                self.replay(game, load=True)

    def _second_trigger(self, seed, *, second=True):
        game, source = self._game(seed)
        small = self.add(game.engine, "Sliver Construct", zone="hand")
        first = self.add(game.engine, "Hill Giant", zone="hand")
        later = self.add(game.engine, "Stone Golem", zone="hand")
        stifle = self.add(game.engine, "Stifle", zone="hand", seat="B")
        if not second:
            for oid in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(oid, "outside", log=False)
        next_card = self._top(game, "Forest", "later-prize") if second else None
        top = self._top(game, "Island", "earlier-prize")
        self._start(game, mana={"C": 11, "R": 1}, B={"U": 1})
        self.cast_for(game, "A", small, reserve={"C": 8, "R": 1})
        self.assertFalse(self._hits(game, source))
        self.resolve_top(game)
        self.cast_for(game, "A", first, reserve={"C": 5})
        self._offer(game, source)
        self._answer(game)
        self.resolve_top(game)
        self.assertIsNotNone(self._grant(game, top))
        self.cast_for(game, "A", later)
        trigger, = self._hits(game, source)
        self.assertEqual(5, trigger.context["mana_value"])
        return game, source, top, next_card, stifle

    def test_latest_cast_expiry_requires_successful_arrival(self):
        for i, mode in enumerate(("empty", "decline", "counter", "redirect", "apply")):
            with self.subTest(mode=mode):
                game, source, first, later, stifle = self._second_trigger(866010 + i, second=mode != "empty")
                if mode == "counter":
                    self.cast_for(game, "B", stifle, [game.state.stack[-1].ref])
                if mode not in {"empty", "counter"}:
                    self._offer(game, source)
                    if mode == "redirect":
                        original = zone_replacements.collect_zone_change_replacement_effects
                        replacement = ReplacementEffect(
                            "test:redirect-optional-top", "test:destination", "zone.change", ReplacementClass.OTHER,
                            conditions={"origin": {"eq": "library"}, "destination": {"eq": "exile"},
                                        "object_ref": {"eq": later.ref}},
                            operations=({"op": "set", "field": "destination", "value": "graveyard"},),
                        )
                        with patch.object(zone_replacements, "collect_zone_change_replacement_effects",
                                          side_effect=lambda host, **kw: (*original(host, **kw), replacement)):
                            self._answer(game)
                            self.assertEqual("graveyard", game.state.cards[later.object_id].zone)
                            self.assertIsNotNone(self._grant(game, first))
                            self.assertIsNone(self._grant(game, later))
                            self.replay(game, load=True)
                        continue
                    self._answer(game, "decline" if mode == "decline" else "apply")
                self.assertIsNone(self.resolve(game))
                self.assertEqual(mode != "apply", bool(self._grant(game, first)))
                self.assertEqual("exile", game.state.cards[first.object_id].zone)
                if later is not None:
                    self.assertEqual(mode == "apply", bool(self._grant(game, later)))
                    self.assertEqual("exile" if mode == "apply" else "library", game.state.cards[later.object_id].zone)
                if mode == "apply":
                    self._reject(game, "A", {"action_id": "play-land:" + first.ref})
                self.replay(game, load=True)

    def test_latest_cast_trample_lethal_assignment(self):
        from scenario_protocol_fixture import accepted_action

        game, source = self._game(866017)
        source.acquired_control_turn_count = -1
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        self._start(game)
        self.attack(game, [(source, "B")])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        accepted_action(self, game.act, "pilot:B", {"action_id": "block", "blocks": {bear.ref: source.ref}})
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.damage")

        def damage(lethal):
            return {"a": "dmg", "assignments": [
                {"source": source.ref, "target": bear.ref, "amount": lethal},
                {"source": source.ref, "target": "B", "amount": 3 - lethal},
            ]}

        self._reject(game, "A", damage(1))
        accepted_action(self, game.act, "pilot:A", damage(2))
        self.assertEqual(39, game.state.players["B"].life)
        self.assertEqual("graveyard", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_latest_cast_source_left_and_returned(self):
        game, source = self._game(866018)
        old = source.logical_object_id
        giant = self.add(game.engine, "Hill Giant", zone="hand")
        golem = self.add(game.engine, "Stone Golem", zone="hand")
        answer = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="C", zone="hand")
        next_card = self._top(game, "Forest", "new-result")
        first = self._top(game, "Island", "old-result")
        self._start(game, mana={"C": 10, "R": 2}, B={"U": 1}, C={"U": 2})
        self.cast_for(game, "A", giant, reserve={"C": 7, "R": 1})
        self.cast_for(game, "B", answer, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.cast_for(game, "C", counter, [game.state.stack[0].ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[giant.object_id].zone)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._answer(game)
        self.assertIsNotNone(self._grant(game, first))
        game = self.replay(game, load=True)
        self.cast_for(game, "A", source, reserve={"C": 5})
        self.resolve_top(game)
        live = game.state.cards[source.object_id]
        self.assertNotEqual(old, live.logical_object_id)
        self.cast_for(game, "A", golem)
        self._offer(game, live)
        self._answer(game)
        self.assertIsNone(self.resolve(game))
        for prize in (first, next_card):
            self.assertIsNotNone(self._grant(game, prize))
            self.assertIn("play-land:" + prize.ref, self._offers(game))
        self.replay(game, load=True)

    def test_latest_cast_distinct_sources_and_copied_trigger(self):
        from scenario_protocol_fixture import accepted_action

        for copied in (False, True):
            with self.subTest(copied=copied):
                game, source = self._game(866030 + copied)
                other = self.add(game.engine, "Strionic Resonator" if copied else self.name, ref="other")
                foreign = self.add(game.engine, self.name, seat="B", ref="foreign")
                giant = self.add(game.engine, "Hill Giant", zone="hand")
                later = self._top(game, "Island", "second-result")
                first = self._top(game, "Forest", "first-result")
                self._start(game, mana={"C": 5, "R": 1})
                self.cast_for(game, "A", giant, reserve={"C": 2})
                if copied:
                    hit, = self._hits(game, source)
                    key, = [k for k in self._offers(game) if k.startswith("activate:" + other.ref + ":")]
                    accepted_action(self, game.act, "pilot:A", {"action_id": key, "targets": [hit.ref], "pay": "auto"})
                    self.resolve_top(game)
                    self.assertEqual(hit.ref, game.state.stack[-1].context["copied_from_stack"])
                else:
                    self.assertEqual("trigger.order", game.state.pending_decision.kind)
                    ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    refs = [row["id"] for row in ctx["triggers"]]
                    self.assertEqual(2, len(refs))
                    order = {"action_id": "order", "triggers": refs[::-1]}
                    self._reject(game, "B", order)
                    accepted_action(self, game.act, "pilot:A", order)
                self.assertFalse(self._hits(game, foreign))
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self._answer(game)
                self.assertIsNotNone(self._grant(game, first))
                game = self.replay(game, load=True)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self._answer(game)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(not copied, bool(self._grant(game, first)))
                self.assertIsNotNone(self._grant(game, later))
                self.assertIsNone(self._grant(game, later, "B"))
                self.replay(game, load=True)

    def test_latest_cast_rollback_and_supersession_mutation(self):
        from quorune import impulse_access
        from quorune.errors import GameRuleError

        game, source, first, later, _ = self._second_trigger(866020)
        self._offer(game, source)
        before = authoritative_state_hash(game.state)
        grant = impulse_access.grant_latest_linked_normal_play

        def fault(host, **kwargs):
            grant(host, **kwargs)
            self.assertIsNone(self._grant(game, first))
            self.assertIsNotNone(self._grant(game, later))
            raise GameRuleError("Injected after the new linked exile")

        with patch.object(impulse_access, "grant_latest_linked_normal_play", side_effect=fault) as raised:
            self._reject(game, "A", {"action_id": "choose", "choice": "apply"})
            raised.assert_called_once()
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertIsNotNone(self._grant(game, first))
        self.assertEqual("library", game.state.cards[later.object_id].zone)
        mutant = self.replay(game, load=True)
        restored = self.replay(game, load=True)
        with patch.object(impulse_access, "_supersede_latest_play", return_value=None) as omitted:
            self._answer(mutant)
            omitted.assert_called_once()
        self.assertIsNotNone(self._grant(mutant, first))
        self.assertIsNotNone(self._grant(mutant, later))
        for trial in (game, restored):
            self._answer(trial)
            self.assertIsNone(self._grant(trial, first))
            self.assertIsNotNone(self._grant(trial, later))
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
        self.replay(game, load=True)


class ControllerLibraryTopDelayedHandTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="controller-library-top-hand.sqlite3",
        sources=(
            "linked-library-imprint-cards.json",
            "controller-library-top-delayed-hand-cards.json",
            "life-total-prohibition-cards.json",
        ),
        deck_name="Sealed library",
    )

    def activate(self, game, source, *, seat="A"):
        self.priority(game, seat)
        legal = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = (
            row for row in legal if row.get("source") == source.ref and row["id"].startswith("activate:")
        )
        before = game.state.players[seat].life
        result = game.act("pilot:" + seat, {"action_id": offered["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(before - 1, game.state.players[seat].life)
        return offered

    def active_delays(self, game):
        return [entry for entry in game.state.delayed_triggers if entry.label == _LABEL and entry.active]

    def ready(self, game, *, reserve_b=None):
        self.prepare(game, mana={})
        game.state.config.semantic_policy = "trusted_only"
        if reserve_b:
            game.state.players["B"].mana_pool.update(reserve_b)
        self.checkpoint(game)

    def assert_hidden(self, game, card, *, in_exile):
        current = game.state.cards[card.object_id]
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(principal, full=True)
            if in_exile:
                exile = packet["state"]["players"]["A"]["ex"]
                masked, = (row for row in exile if row["id"] == current.ref)
                self.assertEqual({"id": current.ref, "n": "?", "fd": 1}, masked)
            rendered = json.dumps(packet)
            if in_exile or principal != "pilot:A":
                self.assertNotIn(current.printed_name, rendered, principal)
                self.assertNotIn(current.oracle_id, rendered, principal)
                self.assertNotIn(current.object_id, rendered, principal)
            else:
                self.assertIn(current.printed_name, rendered)

    def test_compiler_binds_the_complete_life_price_and_paired_result(self):
        record = self.db.lookup(_SOURCE, fuzzy=False)
        admitted, semantics = register_card(self.db, self.registry, _SOURCE)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        program, = semantics.programs_for_oracle(record.oracle_id)
        self.assertEqual(1, program.cost_schema["life_payment"])
        self.assertIn(CONTROLLER_LIBRARY_TOP_HAND_CAPABILITY, program.capability_dependencies)
        self.assertIsNone(program.target_schema)
        start, finish = program.effects
        self.assertEqual(("$controller", "exile", "return"), (start["cards"], start["phase"], finish["phase"]))
        self.assertEqual(start["binding_id"], finish["binding_id"])
        self.assertEqual("controller_next_end_step", start["spec"]["timing"])
        reduced = tuple(cap for cap in program.capability_dependencies if cap != CONTROLLER_LIBRARY_TOP_HAND_CAPABILITY)
        for altered in (
            replace(program, effects=({**start, "cards": "$active"}, finish)),
            replace(program, effects=(start,)),
            replace(program, cost_schema={**program.cost_schema, "life_payment": 0}),
            replace(program, capability_dependencies=reduced,
                    capability_closure=self.registry.closure(reduced, profile=_PROFILE).to_dict()),
        ):
            with self.subTest(altered=altered):
                self.assertFalse(bind_semantic_program_runtime(
                    altered, capability_registry=self.registry, profile=_PROFILE,
                )["strict"])
        for needle, substitute in (
            ("your next end step", "the next end step"),
            ("face down", "face up"),
            ("Pay 1 life", "{1}"),
        ):
            changed = replace(record, oracle_text=record.oracle_text.replace(needle, substitute))
            self.assertNotEqual("exact", compile_oracle_card(
                changed, capability_registry=self.registry, capability_profile=_PROFILE,
            ).status)

    def test_repeated_activation_hides_both_objects_and_survives_source_departure(self):
        game = self.session(40660371)
        source = self.add(game.engine, _SOURCE)
        second = self.add(game.engine, "Grizzly Bears", zone="library")
        first = self.add(game.engine, "Sol Ring", zone="library")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand")
        original = source.logical_object_id
        self.assert_closed(game, source)
        self.ready(game, reserve_b={"C": 1, "B": 2})

        self.activate(game, source)
        self.activate(game, source)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[first.object_id].zone)
        self.assertEqual("library", game.state.cards[second.object_id].zone)
        self.cast_for(game, "B", murder, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.resolve_top(game)
        self.assertEqual(
            [[first.object_id], [second.object_id]],
            [entry.referred_object_ids for entry in self.active_delays(game)],
        )
        self.assertTrue(all(entry.source_logical_object_id == original for entry in self.active_delays(game)))
        for card in (first, second):
            current = game.state.cards[card.object_id]
            self.assertEqual(("exile", True, [], []), (current.zone, current.face_down, current.known_to, current.revealed_to))
            self.assert_hidden(game, card, in_exile=True)

        game = self.replay(game, load=True)
        self.until(game, lambda state: all(state.state.cards[c.object_id].zone == "hand" for c in (first, second)))
        self.assertEqual([], self.active_delays(game))
        for card in (first, second):
            current = game.state.cards[card.object_id]
            self.assertEqual(("hand", False, ["A"]), (current.zone, current.face_down, current.known_to))
            self.assert_hidden(game, card, in_exile=False)
        self.replay(game, load=True)

    def test_owner_visibility_mutation_exposes_the_unviewed_exile(self):
        game = self.session(40660376)
        source = self.add(game.engine, _SOURCE)
        card = self.add(game.engine, "Sol Ring", zone="library")
        self.ready(game)
        self.activate(game, source)
        self.resolve_top(game)
        self.assert_hidden(game, card, in_exile=True)

        visible = StateProjector._card_visible

        def formerly_visible(projector, candidate, principal):
            return (
                candidate.zone == "exile" and candidate.face_down
                and principal == "pilot:" + candidate.controller
            ) or visible(projector, candidate, principal)

        with patch.object(StateProjector, "_card_visible", formerly_visible):
            with self.assertRaises(AssertionError):
                self.assert_hidden(game, card, in_exile=True)

    def test_late_activation_waits_for_the_next_own_end_step(self):
        game = self.session(40660372)
        for player in game.state.players.values():
            for object_id in tuple(player.zones["hand"][3:]):
                game.engine.move_card(object_id, "library", log=False)
        source = self.add(game.engine, _SOURCE)
        card = self.add(game.engine, "Sol Ring", zone="library")
        self.ready(game)
        self.until(game, lambda state: state.state.active_player == "A" and state.state.step == "end_step")
        self.activate(game, source)
        self.resolve_top(game)
        delayed, = self.active_delays(game)
        self.assertEqual({"step": "end_step", "player": "A"}, delayed.condition)
        self.assertEqual("exile", game.state.cards[card.object_id].zone)
        game = self.replay(game, load=True)

        for seat in ("B", "C", "D"):
            self.until(game, lambda state: state.state.active_player == seat and state.state.step == "end_step")
            self.assertEqual("exile", game.state.cards[card.object_id].zone)
            self.assertEqual([delayed.ref], [entry.ref for entry in self.active_delays(game)])
        self.until(game, lambda state: state.state.active_player == "A" and state.state.step == "end_step")
        trigger, = (item for item in game.state.stack if item.label == _LABEL)
        self.assertEqual(("A", [card.object_id]), (trigger.controller, trigger.referred_object_ids))
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[card.object_id].zone)
        self.replay(game, load=True)

    def test_delay_never_substitutes_a_new_exile_incarnation(self):
        game = self.session(40660373)
        source = self.add(game.engine, _SOURCE)
        missing = self.add(game.engine, "Grizzly Bears", zone="library")
        face_up = self.add(game.engine, "Sol Ring", zone="library")
        self.ready(game)
        for _ in range(2):
            self.activate(game, source)
            self.resolve_top(game)
        detached = game.state.cards[missing.object_id]
        original = detached.logical_object_id
        game.engine.move_card(detached.object_id, "graveyard")
        game.engine.move_card(detached.object_id, "exile")
        self.assertNotEqual(original, detached.logical_object_id)
        reveal_exiled_card(game.state.cards[face_up.object_id], viewers=tuple("ABCD"))
        self.checkpoint(game)
        self.until(game, lambda state: state.state.cards[face_up.object_id].zone == "hand")
        self.settle(game)
        self.assertEqual("exile", game.state.cards[missing.object_id].zone)
        self.replay(game, load=True)

    def test_empty_library_creates_one_inert_delay(self):
        game = self.session(40660374)
        source = self.add(game.engine, _SOURCE)
        for object_id in tuple(game.state.players["A"].zones["library"]):
            game.engine.move_card(object_id, "graveyard", log=False)
        self.ready(game)
        self.activate(game, source)
        self.resolve_top(game)
        delayed, = self.active_delays(game)
        self.assertEqual([], delayed.referred_object_ids)
        self.until(game, lambda state: any(item.label == _LABEL for item in state.state.stack))
        self.resolve_top(game)
        self.assertEqual([], self.active_delays(game))
        self.assertEqual([], game.state.players["A"].zones["exile"])
        self.replay(game, load=True)

    def test_redirected_library_exile_creates_an_inert_delay(self):
        game = self.session(40660377)
        source = self.add(game.engine, _SOURCE)
        top = self.add(game.engine, "Sol Ring", zone="library")
        self.ready(game)
        collect = zone_replacements.collect_zone_change_replacement_effects
        redirect = ReplacementEffect(
            "synthetic:redirect-library-exile", "synthetic:test", "zone.change", ReplacementClass.OTHER,
            conditions={"origin": {"eq": "library"}, "destination": {"eq": "exile"}},
            operations=({"op": "set", "field": "destination", "value": "graveyard"},),
        )

        def collect_with_redirect(host, **kwargs):
            return (*collect(host, **kwargs), redirect)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", collect_with_redirect):
            self.activate(game, source)
            self.resolve_top(game)
        current = game.state.cards[top.object_id]
        self.assertEqual(("graveyard", False), (current.zone, current.face_down))
        redirected_incarnation = current.logical_object_id
        delay, = self.active_delays(game)
        self.assertEqual([], delay.referred_object_ids)
        self.until(game, lambda state: any(item.label == _LABEL for item in state.state.stack))
        self.resolve_top(game)
        self.assertEqual(("graveyard", redirected_incarnation), (current.zone, current.logical_object_id))
        self.assertEqual([], self.active_delays(game))

    def test_life_prohibition_removes_the_offer_and_failed_payment_rolls_back(self):
        game = self.session(40660378)
        source = self.add(game.engine, _SOURCE)
        self.add(game.engine, "Sol Ring", zone="library")
        self.ready(game)
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = (row for row in legal if row.get("source") == source.ref and row["id"].startswith("activate:"))

        prohibition = self.add(game.engine, "Platinum Emperion")
        self.assert_closed(game, prohibition)
        self.ready(game)
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn(offered["id"], [row["id"] for row in legal])
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": offered["id"], "pay": "auto"})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual([], self.active_delays(game))

    def test_wrong_principal_and_invalid_choices_roll_back(self):
        game = self.session(40660375)
        source = self.add(game.engine, _SOURCE)
        self.add(game.engine, "Sol Ring", zone="library")
        self.ready(game)
        self.priority(game, "A")
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = (row for row in legal if row.get("source") == source.ref and row["id"].startswith("activate:"))
        before = authoritative_state_hash(game.state)
        command = {"action_id": offered["id"], "pay": "auto"}
        for actor, response in (("B", command), ("A", {**command, "targets": ["forged-target"]})):
            with self.subTest(actor=actor):
                self.assertFalse(game.act("pilot:" + actor, response).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
        self.activate(game, source)
        self.resolve_top(game)
        self.replay(game, load=True)
