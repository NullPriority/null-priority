"""Single-card graveyard exile and Zombie token copies through activated abilities."""
import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.graveyard_exile_token_model import GRAVEYARD_EXILE_COPY_TOKEN_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import CapabilityRegistry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from scripts.update_capability_evidence import build_index, discover_tests
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


NAME = "The Scarab God"
FIXTURE = ROOT / "tests/fixtures/graveyard-exile-copy-zombie-cards.json"


class GraveyardExileCopyZombieTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from fixture_db_support import write_fixture_card_subset
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        directory = Path(cls.temporary.name)
        database = directory / "graveyard-exile-copy.sqlite3"
        build_fixture_database([
            FIXTURE.parent / "bound-effect-program-cards.json", FIXTURE,
            write_fixture_card_subset(FIXTURE.parent, directory, "pinned-ci-backfill-part-01-cards.json",
                                      {"Lazotep Quarry"}),
            write_fixture_card_subset(FIXTURE.parent, directory, "conditional-copy-value-cards.json",
                                      {"Cackling Counterpart"}),
        ], database)
        native_fixture.finish_native_database(cls, database, deck_name="Graveyard exile copy",
                                              land="Generic Bound Plains")

    def _quarry_activation(self, seed, name, amount, *, recursive=False):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Lazotep Quarry")
        target = self.add(game.engine, name, zone="graveyard")
        spell = self.add(game.engine, "Cackling Counterpart", zone="hand") if recursive else None
        mana = {"U": amount + 5} if recursive else {"C": amount + 2}
        scenario.prepare_checkpoint(self, game, source, target, mana=mana)
        rows = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        offer, = [row for row in rows if row["id"].startswith(f"activate:{source.ref}:")
                  and row.get("choice_schema", {}).get("x")]
        command = {"action_id": offer["id"], "cost_cards": [source.ref], "targets": [target.ref],
                   "pay": "auto", "x": amount}
        self.reject(game, "D", command)
        self.act(game, "A", command)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        return game, target, spell

    def test_desertcopy_revalidate_and_exile(self):
        from quorune.zone_transitions import ZoneTransitionOwner

        game, target, _ = self._quarry_activation(707570, "Grizzly Bears", 2)
        previous = target.logical_object_id
        owner = ZoneTransitionOwner(game.engine)
        owner.move_card(target.object_id, "exile", reason="Remove the target in response")
        current = owner.move_card(target.object_id, "graveyard", reason="Return the same physical card")
        self.assertEqual(target.ref, current.ref)
        self.assertNotEqual(previous, current.logical_object_id)
        self.checkpoint(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[target.object_id].zone)
        self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)

    def test_desertcopy_replaced_destination(self):
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        game, target, _ = self._quarry_activation(707571, "Grizzly Bears", 2)
        redirect = ReplacementEffect(
            effect_id="fixture:redirect-exile", source_id="fixture:destination",
            event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
            conditions={"origin": {"eq": "graveyard"}, "destination": {"eq": "exile"},
                        "object_ref": {"eq": target.ref}}, operations=(SetField("destination", "hand"),),
        )
        collect = zone_replacements.collect_zone_change_replacement_effects

        def redirected(host, **kwargs):
            return (*collect(host, **kwargs), redirect)

        with patch.object(zone_replacements, "collect_zone_change_replacement_effects", side_effect=redirected):
            self.assertIsNone(self.resolve(game))
            self.assertEqual("hand", game.state.cards[target.object_id].zone)
            token = self.only_token(game)
            self.assertEqual(target.oracle_id, token.oracle_id)
            self.assertNotEqual(target.object_id, token.object_id)
            self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
            self.assert_zombie_copy(game, token, "Grizzly Bears")
            self.replay(game, load=True)

    def test_desertcopy_copied_entry(self):
        game, target, _ = self._quarry_activation(707572, "Mulldrifter", 5)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        token = self.only_token(game)
        self.assert_zombie_copy(game, token, "Mulldrifter")
        self.assertIn("flying", game.engine._combat_keywords(token))
        trigger, = game.state.stack
        self.assertEqual(token.object_id, trigger.source_object_id)
        hand = len(game.state.players["A"].zones["hand"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

        game, _, _ = self._quarry_activation(707573, "Diregraf Ghoul", 1)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(self.only_token(game).tapped)
        self.replay(game, load=True)

    def test_desertcopy_copy_exceptions_and_recursion(self):
        game, target, spell = self._quarry_activation(707574, "Grizzly Bears", 2, recursive=True)
        self.assertIsNone(self.resolve(game))
        first = self.only_token(game)
        self.assert_zombie_copy(game, first, "Grizzly Bears")
        first.counters["+1/+1"] = 3
        self.checkpoint(game)
        self.cast_for(game, "A", spell, [first.ref])
        self.assertIsNone(self.resolve(game))
        tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        for token in tokens:
            data = self.assert_zombie_copy(game, token, "Grizzly Bears")
            self.assertEqual(("{1}{G}", target.oracle_id), (data["mana_cost"], token.oracle_id))
            if token.object_id != first.object_id:
                self.assertEqual({}, token.counters)
        self.replay(game, load=True)

    def world(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, NAME, ref="scarab")
        self.assert_closed(game, source)
        return game, source

    def act(self, game, seat, command):
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def activate_copy(self, game, source, target, *, invalid=None):
        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        offer, = (row for row in rows if row["id"].startswith(f"activate:{source.ref}:"))
        self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
        command = {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"}
        if invalid is not None:
            self.assertNotIn(invalid.ref, offer["target_schema"]["legal_refs"])
            self.reject(game, "A", {**command, "targets": [invalid.ref]})
        self.reject(game, "D", command)
        self.act(game, "A", command)

    def only_token(self, game):
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        return token

    def assert_zombie_copy(self, game, token, expected_name):
        data = game.engine._effective_card_data(token)
        self.assertEqual(expected_name, data["name"])
        self.assertEqual(["B"], data["colors"])
        self.assertEqual((4, 4), (int(data["power"]), int(data["toughness"])))
        self.assertEqual({"zombie"}, game.engine._type_parts(data["type_line"])[1])
        self.assertEqual(("A", "A"), (token.owner, token.controller))
        return data

    def until_own_upkeep_trigger(self, game):
        def ready(current):
            return current.state.step == "upkeep" and current.state.active_player == "A" and bool(current.state.stack)

        for _ in range(4):
            self.until(game, lambda current: ready(current) or current.state.pending_decision.kind == "cleanup.discard")
            if ready(game):
                return
            principal, = game.pending_principals()
            context = game.packet(principal, full=True)["decision"]["ctx"]
            self.act(game, principal.removeprefix("pilot:"), {"action_id": "discard",
                     "cards": [row["id"] for row in context["hand"][:context["count"]]]})
        self.fail("The next own upkeep trigger did not appear")

    def test_copy_response_uses_printed_values_and_updates_upkeep_count(self):
        game, source = self.world(7070901)
        target = self.add(game.engine, "Mulldrifter", seat="B", zone="graveyard")
        foreign_zombie = self.add(game.engine, "Diregraf Ghoul", seat="B")
        invalid = self.add(game.engine, "Autumnal Gloom // Ancient of the Equinox", seat="C", zone="graveyard")
        hidden = self.add(game.engine, "Forest", zone="library", ref="scarab-scry-private")
        self.add(game.engine, "Island", zone="library", ref="scarab-copy-draw-1")
        self.add(game.engine, "Wastes", zone="library", ref="scarab-copy-draw-2")
        for index, land in enumerate(("Island", "Swamp", "Wastes", "Wastes")):
            self.add(game.engine, land, ref=f"scarab-upkeep-mana-{index}")
        for card in (target, foreign_zombie, invalid):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, actor="D", active="D", mana={})
        self.until_own_upkeep_trigger(game)
        upkeep, = game.state.stack
        self.assertEqual(source.object_id, upkeep.source_object_id)
        self.activate_copy(game, source, target, invalid=invalid)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        token = self.only_token(game)
        data = self.assert_zombie_copy(game, token, "Mulldrifter")
        self.assertEqual("{4}{U}", data["mana_cost"])
        self.assertIn("flying", game.engine._combat_keywords(token))
        hand = len(game.state.players["A"].zones["hand"])
        self.resolve_top(game)
        self.assertEqual(hand + 2, len(game.state.players["A"].zones["hand"]))
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.assertEqual([40, 39, 39, 39], [game.state.players[s].life for s in "ABCD"])
        options, = pending.payload_by_actor["A"]["legal_actions"]
        self.assertEqual([hidden.ref], options["choice_schema"]["legal_refs"])
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))
        command = {"action_id": "choose", "cards": {"top": [], "bottom": [hidden.ref]}}
        self.reject(game, "B", command)
        game = self.replay(game, load=True)
        self.act(game, "A", command)
        self.assertEqual(hidden.object_id, game.state.players["A"].zones["library"][0])
        self.replay(game, load=True)

    def test_copy_of_physical_double_face_transforms_with_its_copiable_exception(self):
        game, source = self.world(7070902)
        target = self.add(game.engine, "Thraben Sentry // Thraben Militia", seat="B", zone="graveyard")
        cda = self.add(game.engine, "Scion of the Wild", seat="C", zone="graveyard", ref="scarab-copied-cda")
        old = self.add(game.engine, "Grizzly Bears")
        murder = self.add(game.engine, "Murder", seat="B", zone="hand")
        for card in (target, cda, murder):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 4, "U": 2, "B": 2})
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(game)
        self.activate_copy(game, source, target)
        self.assertIsNone(self.resolve(game))
        token = self.only_token(game)
        self.assert_zombie_copy(game, token, "Thraben Sentry")
        self.cast_for(game, "B", murder, [old.ref])
        self.resolve_top(game)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        self.act(game, "A", {"action_id": "choose", "choice": "apply"})
        self.assertIsNone(self.resolve(game))
        transformed = game.state.cards[token.object_id]
        self.assertEqual(1, transformed.transform_count)
        self.assert_zombie_copy(game, transformed, "Thraben Militia")
        self.assertIn("trample", game.engine._combat_keywords(transformed))
        self.activate_copy(game, source, cda)
        self.assertIsNone(self.resolve(game))
        copied_cda, = (card for card in game.state.cards.values()
                       if card.is_token and card.zone == "battlefield" and card.object_id != transformed.object_id)
        self.assert_zombie_copy(game, copied_cda, "Scion of the Wild")
        self.replay(game, load=True)

    def test_illegal_graveyard_target_never_creates_a_token(self):
        game, source = self.world(7070903)
        model = self.add(game.engine, "Scion of the Wild", seat="C", zone="graveyard")
        remove = self.add(game.engine, "Cremate", seat="B", zone="hand")
        self.assert_closed(game, model)
        self.assert_closed(game, remove)
        self.prepare(game, mana={"C": 2, "U": 1, "B": 1})
        game.state.players["B"].mana_pool["B"] = 1
        self.checkpoint(game)
        self.activate_copy(game, source, model)
        self.cast_for(game, "B", remove, [model.ref])
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))
        self.assertEqual("exile", game.state.cards[model.object_id].zone)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)

    def test_death_returns_to_owner_this_turn_or_respects_graveyard_departure(self):
        for stale in (False, True):
            with self.subTest(stale=stale):
                game, source = self.world(6030701 + stale)
                steal = self.add(game.engine, "Control Magic", seat="B", zone="hand")
                destroy = self.add(game.engine, "Murder", seat="C", zone="hand")
                remove = self.add(game.engine, "Cremate", seat="C", zone="hand")
                for card in (steal, destroy, remove):
                    self.assert_closed(game, card)
                self.prepare(game, actor="B", active="B", mana={"C": 2, "U": 2})
                game.state.players["C"].mana_pool.update({"C": 1, "B": 3})
                self.checkpoint(game)
                turn = game.state.turn_sequence
                self.cast_for(game, "B", steal, [source.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(("A", "B"), (game.state.cards[source.object_id].owner,
                                               game.state.cards[source.object_id].controller))
                self.cast_for(game, "C", destroy, [source.ref])
                self.resolve_top(game)
                death, = game.state.stack
                self.assertEqual((source.object_id, "B"), (death.source_object_id, death.controller))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                if stale:
                    self.cast_for(game, "C", remove, [source.ref])
                    self.assertIsNone(self.resolve(game))
                game = self.replay(game, load=True)
                self.until(game, lambda current: current.state.step == "end_step")
                self.assertIsNone(self.resolve(game))
                self.assertEqual(turn, game.state.turn_sequence)
                self.assertEqual("exile" if stale else "hand", game.state.cards[source.object_id].zone)
                self.assertEqual(not stale, source.object_id in game.state.players["A"].zones["hand"])
                self.assertNotIn(source.object_id, game.state.players["B"].zones["hand"])
                self.replay(game, load=True)

    def test_withdrawn_exile_copy_authority_preserves_upkeep_and_death(self):
        card = self.db.lookup(NAME)
        original = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual([True, True, True], [node.exact for node in original.faces[0].nodes])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for row in raw["capabilities"]:
            if row["id"] == GRAVEYARD_EXILE_COPY_TOKEN_CAPABILITY:
                row.update(status="blocked", blockers=["withheld copied zombie authority"])
        registry = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
        partial = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertEqual([True, False, True], [node.exact for node in partial.faces[0].nodes])

    def test_inheriting_the_printed_color_is_killed_by_the_native_copy(self):
        from quorune import token_copy_runtime
        original = token_copy_runtime.apply_copy_exception

        def printed_color(values, exception):
            return original(values, replace(exception, colors=None))

        with patch.object(token_copy_runtime, "apply_copy_exception", side_effect=printed_color):
            with self.assertRaisesRegex(AssertionError, r"\['B'\] != \['U'\]"):
                self.test_copy_response_uses_printed_values_and_updates_upkeep_count()
