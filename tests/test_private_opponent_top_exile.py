import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_mutate_cast_native as mutate_actions
from quorune.card_programs.binding import bind_semantic_program_runtime
from test_controller_creature_keyword_absence import register_card
from quorune.rules.controller_private_top_exile_model import CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY
from quorune.record import authoritative_state_hash
from quorune.errors import GameRuleError
from quorune.opponent_library_exile_model import PRIVATE_TOP_EXILE_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.private_opponent_top_exile import FIELD, current_private_top_exile_permission
from scripts.build_test_database import build_fixture_database, export_fixture
from scripts.compact_ci_dependencies import read_card_fixture
from native_database_fixture import finish_bound_native_database


PRIVATE_ADVENTURE = "Gandalf, Goblins' Bane // Flameshape"


class PrivateOpponentTopExileTests(InheritedNativeFixture, unittest.TestCase):
    mutate = mutate_actions.MutateCastNativeTests.mutate
    choose_merge = mutate_actions.MutateCastNativeTests.choose_merge

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        db = Path(cls.temporary.name) / "private-opponent-tops.sqlite3"
        fixtures = ("bound-effect-program-cards", "private-opponent-top-exile-cards",
                    "mutate-casting-cards", "attached-cast-restriction-cards", "activation-restriction-material-cards")
        spell_fixture = db.with_suffix(".json")
        if pinned := os.environ.get("QUORUNE_PINNED_CARD_DB"):
            export_fixture(Path(pinned), spell_fixture, [], ["Extract Power"])
        else:
            snapshot = read_card_fixture(ROOT / "tests/fixtures/pinned-ci-backfill-part-01-cards.json")
            record, = (row for row in snapshot["cards"] if row["name"] == "Extract Power")
            snapshot["cards"] = [record]
            snapshot["rulings"] = [r for r in snapshot["rulings"] if r["oracle_id"] == record["oracle_id"]]
            spell_fixture.write_text(json.dumps(snapshot), encoding="utf-8")
        paths = [ROOT / f"tests/fixtures/{name}.json" for name in fixtures]
        build_fixture_database([*paths, spell_fixture], db)
        finish_bound_native_database(cls, db, deck_name="Private opponent tops")

    def top(self, game, name, seat, reference):
        card = self.add(game.engine, name, seat=seat, zone="library", ref=reference)
        card.known_to = []
        card.revealed_to = []
        return card

    def assert_private_batch(self, game, cards):
        viewer = game.packet("pilot:A", full=True)
        observers = {principal:game.packet(principal, full=True)
                     for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator")}
        for card in cards:
            current = game.state.cards[card.object_id]
            self.assertEqual(("exile", True, ["A"], []), (current.zone, current.face_down, current.known_to, current.revealed_to))
            self.assertEqual(current.logical_object_id, current.annotations[FIELD]["identity"])
            visible, = (row for row in viewer["state"]["players"][current.owner]["ex"] if row["id"] == current.ref)
            self.assertEqual(current.printed_name, visible["n"])
            for principal, packet in observers.items():
                hidden, = (row for row in packet["state"]["players"][current.owner]["ex"] if row["id"] == current.ref)
                self.assertEqual({"id":current.ref, "n":"?", "fd":1}, hidden)
                self.assertNotIn(current.printed_name, json.dumps(packet))
                self.assertNotIn(current.ref, json.dumps(packet.get("events", ())))
                self.assertIsNone(current_private_top_exile_permission(game.state, principal.removeprefix("pilot:"), current))
        with self.assertRaises(GameRuleError):
            game.engine._resolve_object("B", cards[0].printed_name, zones={"exile"})

    def actions(self, game):
        self.priority(game, "A")
        return {row["id"]:row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}

    def each_library_scene(self, *, empty=False):
        game = self.session(40630182)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, "Extract Power", zone="hand")
        self.assert_closed(game, spell)
        top = [self.top(game, name, seat, "hidden-" + seat) for seat, name in
               (("A", "Grizzly Bears"), ("B", "Mountain"), ("C", "Shock"))]
        if empty:
            for oid in tuple(game.state.players["D"].zones["library"]):
                game.engine.move_card(oid, "graveyard", log=False)
        else:
            top.append(self.top(game, "Swamp", "D", "hidden-D"))
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "U": 1})
        self.cast(game, "A", spell)
        self.assertTrue(all(game.state.cards[c.object_id].zone == "library" for c in top))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.settle(game)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        return game, top

    def test_each_library_private_free_play(self):
        game, cards = self.each_library_scene()
        body, land, burn, other_land = cards
        self.assert_private_batch(game, cards)
        self.assertEqual(1, len({game.state.cards[c.object_id].zone_timestamp for c in cards}))
        for c in cards:
            permission = current_private_top_exile_permission(game.state, "A", game.state.cards[c.object_id])
            self.assertIs(permission["without_mana_cost"], True)
        game = self.replay(game, load=True)
        self.assert_private_batch(game, cards)
        offers = self.actions(game)
        self.assertIn("play-land:" + other_land.ref, offers)
        self.assertIn("cast:" + body.ref, offers)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": "cast:" + burn.ref, "targets": ["A"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assert_rejected_without_mutation(game, {
            "action_id": "cast:" + burn.ref, "targets": ["B"], "cost_option": "printed", "pay": "auto",
        })
        hp = game.state.players["B"].life
        self.cast(game, "A", burn, ["B"])
        self.assertNotIn("play-land:" + land.ref, self.actions(game))
        self.assertNotIn("cast:" + body.ref, self.actions(game))
        self.settle(game)
        self.assertEqual(hp - 2, game.state.players["B"].life)
        self.assertEqual("graveyard", game.state.cards[burn.object_id].zone)
        self.assertIsNone(current_private_top_exile_permission(game.state, "A", game.state.cards[burn.object_id]))
        self.cast(game, "A", body)
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[body.object_id].zone)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + land.ref})
        played = game.state.cards[land.object_id]
        self.assertEqual(("battlefield", "B", "A", False), (played.zone, played.owner, played.controller, played.face_down))
        self.assertNotIn("play-land:" + other_land.ref, self.actions(game))
        self.assert_rejected_without_mutation(game, {"action_id": "play-land:" + other_land.ref})
        self.replay(game, load=True)

    def test_each_library_access_persists_through_cleanup(self):
        game, cards = self.each_library_scene()
        body, land, burn, _ = cards
        self.until(game, lambda current: current.state.active_player == "B" and current.state.step == "upkeep")
        offers = self.actions(game)
        self.assertIn("cast:" + burn.ref, offers)
        self.assertNotIn("cast:" + body.ref, offers)
        self.assertNotIn("play-land:" + land.ref, offers)
        self.cast(game, "A", burn, ["B"])
        self.settle(game)
        self.assertEqual("graveyard", game.state.cards[burn.object_id].zone)
        self.replay(game, load=True)

    def test_each_library_empty_and_stale(self):
        game, cards = self.each_library_scene(empty=True)
        self.assert_private_batch(game, cards)
        self.assertFalse(game.state.players["D"].zones["exile"])
        self.assertIn("D", game.engine.active_seats)
        self.replay(game, load=True)
        # A former permission cannot be replayed against a later exile stay.
        top = game.state.cards[cards[-1].object_id]
        old = dict(top.annotations[FIELD])
        game.engine.move_card(top.object_id, "graveyard", log=False)
        game.engine.move_card(top.object_id, "exile", log=False)
        current = game.state.cards[top.object_id]
        self.assertNotEqual(old["identity"], current.logical_object_id)
        stale = replace(current, annotations={**current.annotations, FIELD: old})
        self.assertIsNone(current_private_top_exile_permission(game.state, "A", stale))
        self.assertIsNone(game.engine._temporary_play_permission("A", current))

    def test_each_library_closed_spell(self):
        record = self.db.lookup("Extract Power", fuzzy=False)
        self.assertEqual("5c30a92b-2e88-4e66-b0a5-fa05304136e7", record.oracle_id)
        self.assertFalse(self.db.rulings(record))
        expected = ("spell.exile_top_each_library_face_down_free_play", "zone.change.destination_replacement")
        withdraw = self.verified_dependency_withdrawal()
        for capability in expected:
            self.assert_shared_capability_required(record.oracle_id, capability, withdraw=withdraw)
        admission, semantics = register_card(self.db, self.registry, record.name)
        self.assertTrue(admission["strict_capability_ready"], admission["blockers"])
        program, = semantics.programs_for_oracle(record.oracle_id)
        self.assertEqual("resolve", program.event)
        effect, = program.effects
        self.assertEqual({"op": "exile_each_library_top_private_free_play", "schema_version": 1,
                          "player": "$controller"}, dict(effect))
        bound = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict"], bound["blockers"])
        self.assertCountEqual(program.capability_dependencies, expected)
        for capability in expected:
            kept = tuple(k for k in expected if k != capability)
            closure = self.registry.closure(kept, profile="commander_review").to_dict()
            self.assertTrue(closure["trusted"], closure)
            stripped = replace(
                program, capability_dependencies=kept, capability_closure=closure,
                provenance={**program.provenance, "capability_closure_fingerprint": closure["fingerprint"]},
            )
            self.assertEqual(closure["fingerprint"], stripped.provenance["capability_closure_fingerprint"])
            denied = bind_semantic_program_runtime(
                stripped, capability_registry=self.registry, profile="commander_review",
            )
            self.assertFalse(denied["strict"])
            self.assertIn("capability:undeclared_runtime_dependency:" + capability, denied["blockers"])
            self.assertNotIn("capability:closure_binding_mismatch", denied["blockers"])
            self.assertNotIn("capability:closure_untrusted", denied["blockers"])
        for malformed in ({"schema_version": True}, {"player": "$target.0"}, {"count": 2}):
            candidate = replace(program, effects=({**effect, **malformed},))
            # Descriptor validation rejects these shapes before a binding report exists.
            with self.assertRaisesRegex(
                ValueError, r"^Private free play requires one top card per library and the original controller$",
                msg=malformed,
            ):
                bind_semantic_program_runtime(candidate, capability_registry=self.registry, profile="commander_review")
        for old, new in (("face down", "face up"), ("may play", "may cast"),
                         ("each player's", "target player's"), ("for as long as they remain exiled", "this turn")):
            self.assertIn(old, record.oracle_text)
            changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
            compiled = compile_oracle_card(changed, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", compiled.status)

    def test_each_library_free_price_mutation(self):
        from quorune.rules.private_opponent_top_exile import PrivateTopExileBatch

        original = PrivateTopExileBatch.grant_committed

        def ordinary_price(batch, card):
            original(batch, card)
            if card.owner == "C":
                card.annotations[FIELD]["schema_version"] = 1

        def verify():
            game, cards = self.each_library_scene()
            self.assertIn("cast:" + cards[2].ref, self.actions(game), "missing free cast")

        verify()
        with patch.object(PrivateTopExileBatch, "grant_committed", ordinary_price):
            with self.assertRaisesRegex(AssertionError, "missing free cast"):
                verify()

    def test_two_native_mutations_keep_separate_private_batches_and_ordinary_play_cost_and_timing(self):
        game = self.session(70214032)
        carrier = self.add(game.engine, "Grizzly Bears")
        first = self.add(game.engine, "Mindleecher", zone="hand")
        second = self.add(game.engine, "Gemrazer", zone="hand")
        artifact = self.add(game.engine, "Sol Ring", seat="B")
        second_b = self.top(game, "Swamp", "B", "t-32-b2")
        second_c = self.top(game, "Control Magic", "C", "t-32-c2")
        second_d = self.top(game, "Watchwolf", "D", "t-32-d2")
        land = self.top(game, "Mountain", "B", "t-32-b1")
        red_spell = self.top(game, "Shock", "C", "t-32-c1")
        first_d = self.top(game, "Disenchant", "D", "t-32-d1")
        for card in (first, second, red_spell, land):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C":5,"B":1,"G":2})

        self.mutate(game, first, carrier, payment={"C":4,"B":1})
        game = self.choose_merge(game, "top", load=True)
        self.assertIsNone(self.resolve(game))
        self.assert_private_batch(game, (land, red_spell, first_d))
        self.assertEqual({"library"}, {game.state.cards[card.object_id].zone for card in (second_b, second_c, second_d)})
        old_exile = game.state.cards[land.object_id].logical_object_id
        first_times = {game.state.cards[card.object_id].zone_timestamp for card in (land, red_spell, first_d)}
        self.assertEqual(1, len(first_times))
        invalid_grant = replace(game.state.cards[land.object_id], annotations={
            FIELD: {"schema_version": 1, "viewer": "A", "identity": old_exile + "-stale"},
        })
        self.assertIsNone(current_private_top_exile_permission(game.state, "A", invalid_grant))
        offers = self.actions(game)
        self.assertIn("play-land:"+land.ref, offers)
        self.assertNotIn("cast:"+red_spell.ref, offers)

        self.mutate(game, second, carrier, payment={"C":1,"G":2})
        self.assertNotIn("play-land:"+land.ref, self.actions(game))
        game = self.choose_merge(game, "bottom", load=True)
        order = self.resolve(game)
        self.assertEqual("trigger.order", order.kind)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
        self.assertEqual(2, len(rows))
        refs = [row["id"] for row in rows]
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id":"order", "triggers":refs})
        self.target(game, "A", [artifact.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
        self.assert_private_batch(game, (land, red_spell, first_d, second_b, second_c, second_d))
        self.assertEqual(old_exile, game.state.cards[land.object_id].logical_object_id)
        second_times = {game.state.cards[card.object_id].zone_timestamp for card in (second_b, second_c, second_d)}
        self.assertEqual(1, len(second_times))
        self.assertTrue(first_times.isdisjoint(second_times))
        self.assertTrue(game.act("pilot:A", {"action_id":"play-land:"+land.ref}).ok)
        played = game.state.cards[land.object_id]
        self.assertEqual(("battlefield","A","B"), (played.zone, played.controller, played.owner))
        self.assertFalse(played.face_down)
        self.assertNotEqual(old_exile, played.logical_object_id)
        self.assertIsNone(current_private_top_exile_permission(game.state, "A", played))
        self.assertNotIn("play-land:"+second_b.ref, self.actions(game))
        self.cast(game,"A",red_spell,["B"])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[red_spell.object_id].zone)
        self.assertIsNone(current_private_top_exile_permission(game.state, "A", game.state.cards[red_spell.object_id]))
        self.replay(game, load=True)

    def test_original_requires_its_private_mutation_and_normal_play_clause(self):
        original = self.db.lookup("Mindleecher", fuzzy=False)
        result = compile_oracle_card(original,capability_registry=self.registry,capability_profile="commander_review")
        self.assertEqual("exact", result.status, result.material_residuals)
        self.assertTrue(any(PRIVATE_TOP_EXILE_CAPABILITY in node.capability_dependencies
                            for face in result.faces for node in face.nodes))
        for before, after in (("face down", "face up"), ("and play", "and cast"),
                              ("remain exiled", "are owned by opponents")):
            variant = replace(original, oracle_text=original.oracle_text.replace(before, after))
            self.assertNotEqual("exact", compile_oracle_card(variant,capability_registry=self.registry,
                                                            capability_profile="commander_review").status)

    def test_compiler_omitting_private_mutation_is_killed(self):
        with patch("quorune.compiler.opponent_library_exile_templates.each_opponent_library_top_exile_result",return_value=None):
            with self.assertRaises(AssertionError):
                self.test_original_requires_its_private_mutation_and_normal_play_clause()


    def cast_face(self, game, card, face):
        row, = (row for row in self.actions(game).values()
                if row.get("card") == card.ref and row.get("face") == face)
        command = {"action_id": row["id"], "face": face, "pay": "auto"}
        if row.get("cost_options"):
            command["cost_option"] = row["cost_options"][0]["id"]
        result = scenario.accepted_action(self, game.act, "pilot:A", command)

    def assert_rejected_without_mutation(self, game, command):
        before = authoritative_state_hash(game.state)
        result = scenario.rejected_action(self, game.act, "pilot:A", command)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_two_face_spell_preserves_private_top_play_and_source_trigger(self):
        game = self.session(40630013)
        adventure = self.add(game.engine, PRIVATE_ADVENTURE, zone="hand")
        spell = self.top(game, "Shock", "A", "private-own-top-spell")
        land = self.top(game, "Mountain", "A", "private-own-top-land")
        left = self.top(game, "Disenchant", "A", "private-own-next-card")
        library = game.state.players["A"].zones["library"]
        library[-3:] = [left.object_id, spell.object_id, land.object_id]
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.assert_closed(game, adventure)
        self.prepare(game, mana={"C": 7, "R": 4})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)

        self.cast_face(game, adventure, "Flameshape")
        game = self.replay(game, load=True)
        self.settle(game)
        self.assert_private_batch(game, (land, spell))
        self.assertEqual("library", game.state.cards[left.object_id].zone)
        self.assertEqual(game.state.cards[land.object_id].zone_timestamp,
                         game.state.cards[spell.object_id].zone_timestamp)
        self.assertNotIn("play-land:" + land.ref, self.actions(game))
        self.assertNotIn("cast:" + spell.ref, self.actions(game))
        self.assert_rejected_without_mutation(game, {"action_id": "play-land:" + land.ref})

        self.cast_face(game, adventure, "Gandalf, Goblins' Bane")
        self.settle(game)
        self.assertIn("play-land:" + land.ref, self.actions(game))
        self.assertIn("cast:" + spell.ref, self.actions(game))
        self.assert_rejected_without_mutation(game, {
            "action_id": "cast:" + spell.ref, "targets": ["B"], "pay": "manual", "payment": {"C": 1},
        })
        life = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.cast(game, "A", spell, ["B"])
        self.assertEqual(("spell", "triggered_ability"), tuple(item.kind for item in game.state.stack))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual((3, 4), tuple(game.engine._numeric_stat(adventure.object_id, stat)
                                      for stat in ("power", "toughness")))
        self.assertEqual(life["A"], game.state.players["A"].life)
        for seat in "BCD":
            self.assertEqual(life[seat] - 1, game.state.players[seat].life)

        self.cast(game, "B", bounce, [adventure.ref])
        self.settle(game)
        self.assertEqual("hand", game.state.cards[adventure.object_id].zone)
        self.assertEqual(life["B"] - 3, game.state.players["B"].life)
        self.assert_private_batch(game, (land,))
        self.assertNotIn("play-land:" + land.ref, self.actions(game))
        self.assert_rejected_without_mutation(game, {"action_id": "play-land:" + land.ref})
        game = self.replay(game, load=True)

        self.cast_face(game, adventure, "Gandalf, Goblins' Bane")
        self.settle(game)
        old_land_identity = game.state.cards[land.object_id].logical_object_id
        self.assertIn("play-land:" + land.ref, self.actions(game))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + land.ref})
        played = game.state.cards[land.object_id]
        self.assertEqual(("battlefield", False), (played.zone, played.face_down))
        self.assertNotEqual(old_land_identity, played.logical_object_id)
        self.replay(game, load=True)

    def test_private_top_spell_requires_the_exact_condition_and_capability(self):
        original = self.db.lookup(PRIVATE_ADVENTURE, fuzzy=False)

        def compile_source(record):
            return compile_oracle_card(record, capability_registry=self.registry,
                                       capability_profile="commander_review")

        compiled = compile_source(original)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        front, adventure = compiled.faces
        trigger, = front.nodes
        self.assertEqual(("apply_source_characteristics_until_end_of_turn", "damage_each_opponent"),
                         tuple(effect["op"] for effect in trigger.effects))
        self.assertEqual("$source.zone_object", trigger.effects[0]["card"])
        self.assertEqual("$source", trigger.effects[1]["source"])
        effect, = adventure.nodes
        self.assertIn(CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY, effect.capability_dependencies)
        admission, semantics = register_card(self.db, self.registry, PRIVATE_ADVENTURE)
        self.assertTrue(admission["strict_capability_ready"], admission["blockers"])
        program, = (row for row in semantics.programs_for_oracle(original.oracle_id) if row.event == "resolve")
        dependencies = tuple(value for value in program.capability_dependencies
                             if value != CONTROLLER_PRIVATE_TOP_EXILE_CAPABILITY)
        withdrawn = replace(program, capability_dependencies=dependencies,
                            capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        wrong_event = replace(program, event="spell.cast")
        for candidate in (withdrawn, wrong_event):
            fact = bind_semantic_program_runtime(candidate, capability_registry=self.registry,
                                                 profile="commander_review")
            self.assertFalse(fact["strict"])
        for before, after in (("face down", "face up"), ("may play", "may cast"),
                              ("a Wizard", "a Wizard or a Shaman"), ("top two", "top three")):
            faces = (original.faces[0], {**original.faces[1],
                    "oracle_text": original.faces[1]["oracle_text"].replace(before, after)})
            changed = replace(original, faces=faces, oracle_text=original.oracle_text.replace(before, after))
            self.assertNotEqual("exact", compile_source(changed).status)
        with patch("quorune.compiler.discover_templates.controller_private_top_play_template", return_value=None):
            self.assertNotEqual("exact", compile_source(original).status)



class EnduringLinkedEmblemPlayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        PrivateOpponentTopExileTests.setUpClass.__func__(cls)
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.addClassCleanup(cls.db.close)

    def test_original_emblem_holder_plays_exact_exile_arrivals_with_color_only(self):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.mana_restrictions import exile_play_mana_mode, spell_mana_spend_context
        from quorune.opponent_library_exile import opponent_library_exile_spend_context
        from quorune.rules.linked_loyalty_emblem_play import (
            EMBLEM_FIELD, EXILE_FIELD, LinkedLoyaltyExileReceipt,
            current_linked_emblem_play_source, emblem_source_fields,
        )
        game = self.session(70214042)
        source = self.add(game.engine, "Generic Bound Body", seat="D", zone="graveyard", ref="departed-source")
        old_source = ContinuousObjectIdentity(source.object_id, "original-incarnation-before-departure")
        later_source = ContinuousObjectIdentity(source.object_id, source.logical_object_id)
        foreign_land = self.add(game.engine, "Mountain", seat="B", zone="exile", ref="public-linked-land")
        foreign_spell = self.add(game.engine, "Shock", seat="C", zone="exile", ref="public-linked-spell")
        another = self.add(game.engine, "Shock", seat="D", zone="exile", ref="different-source-exile")
        stale = self.add(game.engine, "Shock", seat="D", zone="exile", ref="wrong-exile-incarnation")
        for card, link in ((foreign_land, old_source), (foreign_spell, old_source), (another, later_source)):
            card.annotations[EXILE_FIELD] = LinkedLoyaltyExileReceipt(
                link, ContinuousObjectIdentity(card.object_id, card.logical_object_id),
            ).to_dict()
        stale.annotations[EXILE_FIELD] = LinkedLoyaltyExileReceipt(
            old_source, ContinuousObjectIdentity(stale.object_id, "expired-exile-incarnation"),
        ).to_dict()
        game.engine.create_emblem("A", abilities=("Original linked play witness",))
        emblem = game.state.cards[game.state.players["A"].zones["command"][-1]]
        emblem.annotations[EMBLEM_FIELD] = emblem_source_fields(old_source, "A")
        scenario.prepare_checkpoint(self, game, mana={"U": 1})

        self.assertEqual(old_source, current_linked_emblem_play_source(game.state, "A", foreign_spell))
        self.assertIsNone(current_linked_emblem_play_source(game.state, "B", foreign_spell))
        self.assertIsNone(current_linked_emblem_play_source(game.state, "A", stale))
        self.assertIsNone(current_linked_emblem_play_source(game.state, "A", another))
        payment_context = opponent_library_exile_spend_context(
            game.state, "A", foreign_spell, spell_mana_spend_context("Instant"),
        )
        self.assertEqual("any_color", exile_play_mana_mode(payment_context, "A").value)
        offers = {row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]}
        self.assertIn("play-land:" + foreign_land.ref, offers)
        self.assertIn("cast:" + foreign_spell.ref, offers)
        self.assertNotIn("cast:" + stale.ref, offers)
        self.assertNotIn("cast:" + another.ref, offers)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "play-land:" + foreign_land.ref})
        self.assertEqual("A", game.state.cards[foreign_land.object_id].controller)
        self.assertEqual("B", game.state.cards[foreign_land.object_id].owner)
        result = game.act("pilot:A", {"action_id": "cast:" + foreign_spell.ref, "targets": ["D"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("U", 0))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["D"].life)
        self.assertEqual("C", game.state.cards[foreign_spell.object_id].owner)
        self.replay(game, load=True)
