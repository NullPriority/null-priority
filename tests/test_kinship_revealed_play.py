"""Actual shared-type reveal followed by an optional spell or land play."""
import scenario_protocol_fixture as scenario
import native_database_fixture as native_fixture
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.rules.shared_type_library_model import SHARED_TYPE_PLAY_CAPABILITY
from quorune.semantic_runtime.action_permissions import LAND_PLAY_ACCOUNTING_STAT, LAND_PLAY_ACCOUNTING_VERSION
from scripts.update_capability_evidence import build_index, discover_tests
from test_shared_creature_type_quantities import SharedTypeLibraryNativeFixture


class KinshipRevealedPlayTests(SharedTypeLibraryNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.native_database_setup(
        filename='kinship-play.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'shared-type-library-cards.json',
            'controlled-chosen-subtype-addition-cards.json',
            'cast-after-attacking-cards.json',
            'optional-result-followup-cards.json',
            'external-entry-tapped-cards.json',
        ),
        deck_name='Kinship resolution',
        land='Generic Bound Plains',
    )

    def scene(self, seed, card_name, *, adaptation=False):
        game = self.private_library_session(seed, top_name=card_name)
        source = self.add(game.engine, "Leaf-Crowned Elder", zone="hand", ref="ORIGINAL-KINSHIP")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        enchantment = None
        if adaptation:
            enchantment = self.add(game.engine, "Arcane Adaptation", zone="hand", ref="SHARED-LIBRARY-TYPE")
            self.assert_closed(game, enchantment)
        self.prepare(game, mana={"C": 4, "G": 2, "U": 1} if enchantment is not None else {"C": 2, "G": 2})
        self.checkpoint(game)
        if enchantment is not None:
            self.cast_for(game, "A", enchantment)
            pending = self.resolve(game)
            self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
            rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            choice, = [row["id"] for row in rows if row["id"].endswith(":treefolk")]
            accepted = scenario.accepted_action(self, game.act, "pilot:A", {"action_id":"choose","replacement":choice})
            self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.advance_to_look(game, source)
        top = game.state.cards[game.state.players["A"].zones["library"][-1]]
        for seat in "ABCD":
            self.assertNotIn(top.ref, json.dumps(game.packet("pilot:"+seat, full=True)))
        return game, source, top

    def begin_reveal(self, game, top):
        self.choose(game, "look")
        self.assertIn(top.ref, json.dumps(game.packet("pilot:A", full=True)))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:"+seat, full=True)["decision"])
            self.assertNotIn(top.ref, json.dumps(game.packet("pilot:"+seat, full=True)))

    def play_options(self, game, top):
        pending = game.state.pending_decision
        self.assertEqual(("semantic.choice",["A"]),(pending.kind,pending.actors))
        schema = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(["play","decline"], schema["legal_values"])
        self.assertTrue(all(option["card"] == top.ref for option in schema["cast_options"]))
        for seat in "BCD":
            packet = game.packet("pilot:"+seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertIn(top.ref, json.dumps(packet))
        return schema["cast_options"]

    def submit_play(self, game, option):
        old = authoritative_state_hash(game.state)
        command = {"action_id":"choose","choice":"play","cast":{"cost_option":option["id"]}}
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertFalse(game.act("pilot:A", {
            **command, "cast":{**command["cast"],"card":"another-library-card"},
        }).ok)
        self.assertEqual(old, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def test_original_reveals_then_casts_the_one_library_spell_without_mana(self):
        game, _, top = self.scene(2072801, "Ironroot Treefolk")
        self.begin_reveal(game, top)
        game = self.replay(game, load=True)
        self.choose(game, "reveal")
        option, = self.play_options(game, top)
        self.assertNotEqual("land", option["kind"])
        self.assertEqual(0, sum(option["requirements"].values()))
        game = self.replay(game, load=True)
        self.submit_play(game, option)
        spell, = game.state.stack
        self.assertEqual(("spell", top.object_id, "A"),(spell.kind, spell.card_object_id, spell.controller))
        self.assertEqual(0, spell.context["mana_spent_total"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield",game.state.cards[top.object_id].zone)
        self.replay(game, load=True)

    def test_actual_matching_land_is_played_during_upkeep_and_spends_one_land_play(self):
        game, _, top = self.scene(2072802, "Dryad Arbor", adaptation=True)
        self.begin_reveal(game, top)
        self.choose(game, "reveal")
        option, = self.play_options(game, top)
        self.assertEqual("land", option["kind"])
        before = game.state.players["A"].land_plays_remaining
        game = self.replay(game, load=True)
        self.submit_play(game, option)
        self.assertEqual("battlefield", game.state.cards[top.object_id].zone)
        self.assertFalse(any(item.card_object_id == top.object_id for item in game.state.stack))
        self.assertEqual(before-1, game.state.players["A"].land_plays_remaining)
        self.replay(game, load=True)

    def test_declining_a_play_or_having_no_land_play_keeps_the_revealed_card_in_the_library(self):
        for full in (False, True):
            with self.subTest(land_quota_used=full):
                game, _, top = self.scene(2072810 + int(full), "Dryad Arbor", adaptation=True)
                if full:
                    player = game.state.players["A"]
                    player.land_plays_remaining = 0
                    player.stats[LAND_PLAY_ACCOUNTING_STAT] = {
                        "version":LAND_PLAY_ACCOUNTING_VERSION,"base_allowance":1,"played":1,
                    }
                    self.checkpoint(game)
                self.begin_reveal(game, top)
                self.choose(game, "reveal")
                if not full:
                    self.play_options(game, top)
                    self.choose(game, "decline")
                self.assertIsNone(self.resolve(game))
                self.assertEqual(top.object_id, game.state.players["A"].zones["library"][-1])
                self.replay(game, load=True)

    def test_revealed_land_keeps_its_placement_through_entry_replacement_replay(self):
        game, _, top = self.scene(2072825, "Dryad Arbor", adaptation=True)
        orb = self.add(game.engine, "Orb of Dreams", ref="KINSHIP-ORDER-TAPPED")
        untap = self.add(game.engine, "Generic Controlled Untapped Entry", ref="KINSHIP-ORDER-UNTAPPED")
        self.assert_closed(game, orb)
        self.assert_closed(game, untap)
        self.checkpoint(game)

        self.begin_reveal(game, top)
        self.choose(game, "reveal")
        option, = self.play_options(game, top)
        before = game.state.players["A"].land_plays_remaining
        self.submit_play(game, option)
        pending = game.state.pending_decision
        self.assertEqual(("replacement.order", ["A"]), (pending.kind, pending.actors))
        self.assertEqual("library", game.state.cards[top.object_id].zone)
        self.assertEqual(before, game.state.players["A"].land_plays_remaining)
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        apply_first = next(option["id"] for option in options if orb.ref in option["id"])
        accepted = game.act("pilot:A", {"action_id":"choose","replacement":apply_first})
        self.assertTrue(accepted.ok, accepted.summary)
        current = game.state.cards[top.object_id]
        self.assertEqual(("battlefield", False), (current.zone, current.tapped))
        self.assertEqual(before - 1, game.state.players["A"].land_plays_remaining)
        self.replay(game, load=True)

    def _revealed_top_scene(self, seed, name, *, via="entry", lands=(), extras=(), bounce=None):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        # These scenarios use the same selected database as the production source checks.
        # Only the existing Kinship scenarios rely on custom fixture records.
        if "db" not in vars(self):
            self.db = CardDatabase(resolve_pinned_card_db())
            self.addCleanup(self.db.close)
            self.deck = DeckDefinition("Revealed top", [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
            ], ["Isamaru, Hound of Konda"])
        game = self.session(seed)
        engine = game.engine
        source = self.add(engine, "Commander Spock", zone="battlefield" if via == "attack" else "hand",
                          ref="revealed-source")
        self.assert_closed(game, source)
        if via == "attack":
            source.acquired_control_turn_count = -1
        if via == "attacking-entry":
            attacker = self.add(engine, "Ilharg, the Raze-Boar", ref="declared-boar")
            attacker.acquired_control_turn_count = -1
        controlled = [self.add(engine, land, ref=f"controlled-land-{index}") for index, land in enumerate(lands)]
        other = [self.add(engine, card, seat=seat, zone=zone, ref=f"other-{n}")
                 for n, (card, seat, zone) in enumerate(extras)]
        if bounce is not None:
            target = source if bounce == "source" else controlled[-1]
            reply = self.add(engine, "Boomerang", seat="B", zone="hand", ref="source-reply")
            game.state.players["B"].mana_pool.update(U=2)
        if name is None:
            for oid in tuple(game.state.players["A"].zones["library"]):
                engine.move_card(oid, "exile", log=False, semantic_events=False)
            top = None
        else:
            top = self.add(engine, name, zone="library", ref="top-identity")
            top.known_to = []
            top.revealed_to = []
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 2, "G": 1, "W": 1, "U": 1} if via == "entry" else None)
        self.checkpoint(game)
        if via == "entry":
            self.cast_for(game, "A", source)
            self.resolve_top(game)
        elif via == "attack":
            self.attack(game, [(source, "B")])
        else:
            self.attack(game, [(attacker, "B")])
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "card": source.ref})
            self.choose(game, "C")
            self.assertEqual("C", game.state.combat.attackers[source.object_id])
        self.assertEqual(1, self.trigger_count(game, source))
        if bounce is not None:
            self.cast_for(game, "B", reply, [target.ref])
            self.resolve_top(game)
            self.assertEqual("hand", game.state.cards[target.object_id].zone)
            self.assertEqual(1, self.trigger_count(game, source))
        for principal in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn("top-identity", json.dumps(game.packet(principal, full=True)))
        return game, source, top, other

    def _revealed_options(self, game, top):
        choice = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
        schema = choice.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
        self.assertEqual(["cast", "decline"], schema["legal_values"])
        options = schema["cast_options"]
        self.assertTrue(options)
        self.assertEqual({top.ref}, {option["card"] for option in options})
        self.assertTrue(all(option.get("cast_method") is None for option in options))
        return options

    def _choose_revealed(self, game, option, **fields):
        before_draw = len(game.state.players["A"].draw_history)
        action = {"action_id": "choose", "choice": "cast", "cast": {"cost_option": option["id"], **fields}}
        scenario.accepted_action(self, game.act, "pilot:A", action)
        spell, = game.state.stack
        self.assertEqual(("spell", "A", option["card"]),
                         (spell.kind, spell.controller, game.state.cards[spell.card_object_id].ref))
        self.assertEqual(before_draw, len(game.state.players["A"].draw_history))
        return spell

    def _reject_revealed(self, game, command, *, seat="A"):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_revealed_top_on_entry_and_attack_replays(self):
        witnessed = set()
        for seed, via in enumerate(("entry", "attack", "attacking-entry"), 436910):
            with self.subTest(trigger=via):
                game, source, top, other = self._revealed_top_scene(
                    seed, "Grizzly Bears", via=via, lands=("Forest", "Plains"), bounce="source" if via == "entry" else None,
                    extras=(("Opt", "C", "hand"),),
                )
                game = self.replay(game, load=True)
                option, = self._revealed_options(game, top)
                self.assertEqual([top.printed_name], [
                    event.details["card"] for event in game.state.events if event.code == "library.top.reveal"
                ])
                for seat in "BCD":
                    packet = game.packet("pilot:" + seat, full=True)
                    self.assertIsNone(packet["decision"])
                    self.assertIn(top.ref, json.dumps(packet))
                public = game.packet("spectator", full=True)
                self.assertTrue(any(event.get("c") == "library.top.reveal" and "Grizzly Bears" in event["s"]
                                    for event in public["events"]))
                self.assertNotIn(other[0].ref, json.dumps(public))
                self.assertEqual("library", game.state.cards[top.object_id].zone)
                game = self.replay(game, load=True)
                spell = self._choose_revealed(game, option)
                self.assertEqual(0, spell.context["mana_spent_total"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[top.object_id].zone)
                self.assertFalse(self.trigger_count(game, source))
                self.replay(game, load=True)
                witnessed.add(via)
        self.assertEqual({"entry", "attack", "attacking-entry"}, witnessed)

    def test_revealed_spell_uses_distinct_lands_and_face_value(self):
        from quorune.rules.shared_type_library_play import controlled_land_name_count

        witnessed = set()
        for n, (lands, faces) in enumerate((
            (("Forest", "Forest"), {"Tear"}),
            (("Forest", "Island"), {"Wear", "Tear"}),
        )):
            with self.subTest(lands=lands):
                game, _, top, other = self._revealed_top_scene(
                    436920+n, "Wear // Tear", lands=lands,
                    extras=(("Sol Ring", "B", "battlefield"), ("Impact Tremors", "B", "battlefield"),
                            ("Swamp", "D", "battlefield")),
                )
                self.assertEqual(n+1, controlled_land_name_count(game.engine, "A"))
                options = self._revealed_options(game, top)
                self.assertEqual(faces, {o["face"] for o in options})
                face = "Wear" if n else "Tear"
                chosen = next(o for o in options if o["face"] == face)
                victim = other[0 if n else 1]
                spell = self._choose_revealed(game, chosen, targets=[victim.ref])
                self.assertEqual(0, spell.context["mana_spent_total"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[other[n].object_id].zone)
                self.replay(game, load=True)
                witnessed.add(face)
        game, _, top, _ = self._revealed_top_scene(
            436922, "Grizzly Bears", lands=("Forest", "Island"), bounce="land",
        )
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[top.object_id].zone)
        self.replay(game, load=True)
        self.assertEqual({"Wear", "Tear"}, witnessed)

    def test_revealed_free_cast_costs_targets_and_timing(self):
        witnessed = set()
        game, _, top, _ = self._revealed_top_scene(436930, "Stonecoil Serpent", via="attack")
        option, = self._revealed_options(game, top)
        self._reject_revealed(game, {"action_id": "choose", "choice": "cast",
                                     "cast": {"cost_option": option["id"], "x": 1}})
        spell = self._choose_revealed(game, option, x=0)
        self.assertEqual((0, 0), (spell.x_value, spell.context["mana_spent_total"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[top.object_id].zone)
        self.replay(game, load=True)
        witnessed.add("zero X during combat")

        game, _, top, other = self._revealed_top_scene(
            436931, "Into the Roil", lands=("Island", "Forest"), extras=(("Grizzly Bears", "B", "battlefield"),),
        )
        options = self._revealed_options(game, top)
        self.assertEqual({0, 2}, {sum(o["requirements"].values()) for o in options})
        kicked = next(o for o in options if o["kind"] == "kicker")
        self._reject_revealed(game, {"action_id": "choose", "choice": "cast",
                                     "cast": {"cost_option": kicked["id"], "targets": ["B"]}})
        game = self.replay(game, load=True)
        self._choose_revealed(game, kicked, targets=[other[0].ref])
        draws = len(game.state.players["A"].draw_history)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(draws+1, len(game.state.players["A"].draw_history))
        self.assertEqual("hand", game.state.cards[other[0].object_id].zone)
        self.replay(game, load=True)
        witnessed.add("target and kicker")

        for available in (False, True):
            with self.subTest(mandatory_exile=available):
                game, _, top, other = self._revealed_top_scene(
                    436932+available, "Makeshift Mauler", lands=("Plains", "Island", "Forest", "Swamp"),
                    extras=(("Grizzly Bears", "A", "graveyard"),) if available else (),
                )
                if available:
                    option, = self._revealed_options(game, top)
                    self._reject_revealed(game, {"action_id": "choose", "choice": "cast",
                                                 "cast": {"cost_option": option["id"], "exile_cards": []}})
                    self._choose_revealed(game, option, exile_cards=[other[0].ref])
                    self.assertEqual("exile", game.state.cards[other[0].object_id].zone)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("battlefield", game.state.cards[top.object_id].zone)
                    witnessed.add("mandatory paid")
                else:
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("hand", game.state.cards[top.object_id].zone)
                    witnessed.add("mandatory unavailable")
                self.replay(game, load=True)
        self.assertEqual({"zero X during combat", "target and kicker", "mandatory paid", "mandatory unavailable"}, witnessed)

    def test_revealed_land_is_put_tapped_without_a_land_play(self):
        witnessed = set()
        for n, replacement in enumerate((False, True)):
            with self.subTest(untapped_replacement=replacement):
                game, _, top, _ = self._revealed_top_scene(
                    436940+n, "Forest", via="attack",
                    extras=(("Spelunking", "A", "battlefield"),) if replacement else (),
                )
                actor = game.state.players["A"]
                actor.land_plays_remaining = 0
                actor.stats[LAND_PLAY_ACCOUNTING_STAT] = {
                    "version":LAND_PLAY_ACCOUNTING_VERSION, "base_allowance":1, "played":1,
                }
                self.checkpoint(game)
                before = len(actor.draw_history)
                choice = self.resolve(game)
                self.assertEqual("semantic.choice", choice.kind)
                schema = choice.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]
                self.assertEqual(["put", "decline"], schema["legal_values"])
                self._reject_revealed(game, {"action_id": "choose", "choice": "put", "card": "another"})
                game = self.replay(game, load=True)
                self.choose(game, "put")
                self.assertIsNone(self.resolve(game))
                land = game.state.cards[top.object_id]
                self.assertEqual(("battlefield", not replacement), (land.zone, land.tapped))
                self.assertFalse(game.state.stack)
                self.assertFalse(any(e.code == "spell.cast" for e in game.state.events))
                self.assertEqual(before, len(game.state.players["A"].draw_history))
                self.assertEqual(0, game.state.players["A"].land_plays_remaining)
                self.assertEqual(1, game.state.players["A"].stats[LAND_PLAY_ACCOUNTING_STAT]["played"])
                self.replay(game, load=True)
                witnessed.add(land.tapped)
        self.assertEqual({True, False}, witnessed)

    def test_revealed_top_conditional_draw_tracks_incarnation(self):
        witnessed = set()
        examples = (
            ("over limit", "Grizzly Bears", ("Forest", "Forest"), (), 1),
            ("declined cast", "Grizzly Bears", ("Forest", "Island"), (), 1),
            ("declined land", "Island", (), (), 1),
            ("no legal target", "Disenchant", ("Island", "Plains"), (), 1),
            ("prohibited cast", "Grizzly Bears", ("Island", "Plains"), (("Drannith Magistrate", "B", "battlefield"),), 1),
            ("replacement draw", "Forest", (), (("Thought Reflection", "A", "battlefield"),), 2),
            ("empty", None, (), (), 0),
        )
        for n, (why, name, lands, extras, count) in enumerate(examples):
            with self.subTest(branch=why):
                game, _, top, _ = self._revealed_top_scene(436950+n, name, lands=lands, extras=extras)
                actor = game.state.players["A"]
                draws, library = len(actor.draw_history), tuple(actor.zones["library"])
                original_id = top.logical_object_id if top else None
                choice = self.resolve(game)
                if why in {"declined cast", "declined land", "replacement draw"}:
                    self.assertEqual("semantic.choice", choice.kind)
                    self.choose(game, "decline")
                else:
                    self.assertIsNone(choice)
                self.assertIsNone(self.resolve(game))
                actor = game.state.players["A"]
                self.assertEqual(draws+count, len(actor.draw_history))
                self.assertEqual(library[:len(library)-count], tuple(actor.zones["library"]))
                if top is None:
                    self.assertFalse(any(e.code == "library.top.reveal" for e in game.state.events))
                else:
                    self.assertEqual("hand", game.state.cards[top.object_id].zone)
                    self.assertNotEqual(original_id, game.state.cards[top.object_id].logical_object_id)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)
                witnessed.add(why)
        self.assertEqual({"over limit", "declined cast", "declined land", "no legal target", "prohibited cast",
                          "replacement draw", "empty"}, witnessed)

    def test_revealed_top_rejects_stale_and_foreign_responses(self):
        game, _, top, other = self._revealed_top_scene(
            436960, "Cyclonic Rift", lands=("Forest", "Island"), extras=(("Grizzly Bears", "D", "battlefield"),),
        )
        revealed = self.db.lookup("Commander Spock", fuzzy=False)
        for dependency in ("library.top.revealed_distinct_land_cast_put_or_draw",
                           "quantity_expression.distinct_public_names", "zone.entry.tapped_state"):
            with self.subTest(withdrawn=dependency):
                self.assert_requires_capability(revealed.oracle_id, dependency)
        option, = self._revealed_options(game, top)
        self.assertNotEqual("overload", option["kind"])
        game = self.replay(game, load=True)
        cast = {"cost_option": option["id"], "targets": [other[0].ref]}
        command = {"action_id": "choose", "choice": "cast", "cast": cast}
        self._reject_revealed(game, command, seat="D")
        for change in ({"face": "Tear"}, {"card": "foreign"}, {"cost_option": "overload"},
                       {"from": "exile"}, {"cast_method": "fuse"}):
            with self.subTest(change=change):
                self._reject_revealed(game, {**command, "cast": {**cast, **change}})
        # Corrupt only the authoritative input under test. Each rejection must leave
        # the pending choice and the actual pre-command state untouched.
        original = authoritative_state_hash(game.state)
        library = game.state.players["A"].zones["library"]
        library[-1], library[-2] = library[-2], library[-1]
        try:
            self._reject_revealed(game, command)
        finally:
            library = game.state.players["A"].zones["library"]
            library[-1], library[-2] = library[-2], library[-1]
        current = game.state.cards[top.object_id]
        counter = current.zone_change_counter
        current.zone_change_counter += 1
        try:
            self._reject_revealed(game, command)
        finally:
            game.state.cards[top.object_id].zone_change_counter = counter
        self.assertEqual(original, authoritative_state_hash(game.state))
        self._choose_revealed(game, option, targets=[other[0].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[other[0].object_id].zone)
        self.replay(game, load=True)

        # Exercise the registered land counter through the issued two-face offer.
        # Keep both targets legal and vary only the controlled-land counting function.
        from quorune.rules import shared_type_library_play as play

        def offered_faces():
            match, _, revealed, _ = self._revealed_top_scene(
                436920, "Wear // Tear", lands=("Forest", "Forest"),
                extras=(("Sol Ring", "B", "battlefield"), ("Impact Tremors", "B", "battlefield"),
                        ("Swamp", "D", "battlefield")),
            )
            return {row["face"] for row in self._revealed_options(match, revealed)}

        def count_without_names(host, actor):
            return sum(card.zone == "battlefield" and card.controller == actor and not card.phased_out
                       and "land" in host._effective_type_parts(card)[0] for card in host.state.cards.values())

        self.assertEqual({"Tear"}, offered_faces())
        with patch.object(play, "controlled_land_name_count", side_effect=count_without_names) as omitted:
            self.assertEqual({"Tear", "Wear"}, offered_faces())
            self.assertGreater(omitted.call_count, 0)
        self.assertEqual({"Tear"}, offered_faces())
        self._assert_revealed_land_and_draw_omissions()

    def _assert_revealed_land_and_draw_omissions(self):
        from quorune.semantic_choices import shared_type_library as dispatch
        from quorune.semantic_choices.model import SemanticChoiceCompletion

        def observe(choice):
            match, _, land, _ = self._revealed_top_scene(436940, "Forest", via="attack")
            draws = len(match.state.players["A"].draw_history)
            self.assertEqual("semantic.choice", self.resolve(match).kind)
            self.choose(match, choice)
            self.assertIsNone(self.resolve(match))
            current = match.state.cards[land.object_id]
            return current.zone, current.tapped, len(match.state.players["A"].draw_history) - draws

        self.assertEqual(("battlefield", True, 0), observe("put"))
        with patch.object(dispatch, "complete_revealed_land", return_value=SemanticChoiceCompletion()) as omitted:
            self.assertEqual(("hand", False, 1), observe("put"))
            self.assertGreater(omitted.call_count, 0)
        self.assertEqual(("battlefield", True, 0), observe("put"))

        prepare = dispatch.prepare_revealed_top_followup

        def omit_draw(effect, context):
            result = prepare(effect, context)
            if effect["_shared_type_stage"] == "draw_if_still_top":
                return replace(result, preparation_intents=())
            return result

        self.assertEqual(("hand", False, 1), observe("decline"))
        with patch.object(dispatch, "prepare_revealed_top_followup", side_effect=omit_draw) as omitted:
            self.assertEqual(("library", False, 0), observe("decline"))
            self.assertGreater(omitted.call_count, 0)
        self.assertEqual(("hand", False, 1), observe("decline"))

    def test_original_requires_matching_result_and_play_authority(self):
        card = self.db.lookup("Leaf-Crowned Elder", fuzzy=False)
        active = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", active.status, active.material_residuals)
        self.assertIn(SHARED_TYPE_PLAY_CAPABILITY, active.faces[0].nodes[0].capability_dependencies)
        for mutated in ("you may play another card","you must play that card","you may put that card onto the battlefield"):
            altered = replace(card, oracle_text=card.oracle_text.replace("you may play that card", mutated))
            self.assertNotEqual("exact",compile_oracle_card(
                altered, capability_registry=self.registry, capability_profile="commander_review",
            ).status)
        raw = read_capability_registry_document(ROOT/"quorune/rules/capability-registry.json")
        selected = next(row for row in raw["capabilities"] if row["id"]==SHARED_TYPE_PLAY_CAPABILITY)
        selected.update(status="blocked",blockers=["Withdraw the reviewed offer authority."])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT/"platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        self.assertNotEqual("exact",compile_oracle_card(card, capability_registry=registry,
                                                       capability_profile="commander_review").status)
        with patch("quorune.compiler.shared_type_library_templates.shared_type_library_result_template", return_value=None):
            self.assertNotEqual("exact",compile_oracle_card(card, capability_registry=self.registry,
                                                           capability_profile="commander_review").status)
