"""A current face-up exile target moves through its owner's canonical shuffle."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import finish_native_database
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from test_controller_creature_keyword_absence import register_card


class FaceUpExiledCardOwnerShuffleTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        support = {
            "p2-support-catalog.json": {"Runic Repetition"},
            "flashback-cards.json": {"Think Twice", "Deep Analysis", "Snapcaster Mage", "Purify the Grave"},
            "targeted-graveyard-exile-cards.json": {"Cremate", "Counterspell"},
            "temporary-graveyard-flashback-cards.json": {"Flashback"},
            "fuse-cards.json": {"Wear // Tear"},
            "enchanted-player-static-cards.json": {"Ghostly Prison"},
        }
        paths = [fixtures / "face-up-exiled-card-owner-shuffle-cards.json"]
        paths.extend(write_fixture_card_subset(fixtures, folder, name, wanted)
                     for name, wanted in support.items())
        db = folder / "face-up-exiled-card-owner-shuffle.sqlite3"
        build_fixture_database(paths, db)
        finish_native_database(cls, db, deck_name="Exiled card owner shuffle")

    def _repetition_game(self, seed, *, target_zone="exile"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Runic Repetition", zone="hand", ref="repetition-spell")
        target = self.add(game.engine, "Think Twice", zone=target_zone, ref="printed-flashback")
        target.known_to = list(game.engine.seats)
        target.revealed_to = list(game.engine.seats)
        self.assert_closed(game, source)
        self.assert_closed(game, target)
        return game, source, target

    def _repetition_offer(self, game, source, legal):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = [a for a in actions if a["id"] == "cast:" + source.ref]
        self.assertCountEqual(legal, offered["target_schema"]["legal_refs"])
        return {"action_id": offered["id"], "pay": "manual", "payment": {"U": 1, "C": 2}}

    def _deny_repetition(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        visible = {principal: game.packet(principal, full=True)["state"]
                   for principal in ("pilot:A", "pilot:B", "spectator")}
        before_events = tuple(event.event_id for event in game.state.events)
        scenario.rejected_action(self, game.act, "pilot:" + seat, command)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(before_events, tuple(event.event_id for event in game.state.events))
        for principal, snapshot in visible.items():
            self.assertEqual(snapshot, game.packet(principal, full=True)["state"])

    def _repetition_announce(self, game, source, target, *, legal=None):
        command = self._repetition_offer(game, source, legal if legal is not None else [target.ref])
        command["targets"] = [target.ref]
        scenario.accepted_action(self, game.act, "pilot:A", command)
        item, = game.state.stack
        self.assertEqual(("spell", source.object_id, "A", [target.ref]),
                         (item.kind, item.card_object_id, item.controller, item.targets))
        announced = item.context["target_snapshots"][target.ref]
        self.assertEqual((target.object_id, self.current(game, target).zone_change_counter, "exile", "A"),
                         (announced["object_id"], announced["zone_change_counter"], announced["zone"], announced["owner"]))
        self.assertEqual("priority", game.state.pending_decision.kind)
        return command, item.ref

    def test_repetition_owned_face_up_target(self):
        # Exile through an independent effect rather than payment of Flashback.
        game, source, target = self._repetition_game(70234101, target_zone="graveyard")
        exile = self.add(game.engine, "Cremate", zone="hand")
        foreign = self.add(game.engine, "Think Twice", zone="exile", seat="B", ref="foreign-flashback")
        # A stale controller field must never establish ownership of an exiled card.
        foreign.controller = "A"
        foreign.known_to = list(game.engine.seats)
        wrong_zone = self.add(game.engine, "Deep Analysis", zone="graveyard", ref="unexiled-flashback")
        vanilla = self.add(game.engine, "Shock", zone="exile", ref="ordinary-instant")
        vanilla.annotations["has_flashback"] = True  # Legacy metadata cannot supply an ability.
        mentions = self.add(game.engine, "Snapcaster Mage", zone="exile", ref="mentions-flashback")
        self.assertIn("flashback", game.engine.card_record(mentions).oracle_text.casefold())
        self.assertNotIn("flashback", {k.casefold() for k in game.engine.card_record(mentions).keywords})
        for card in (vanilla, mentions):
            card.known_to = list(game.engine.seats)
        scenario.prepare_checkpoint(self, game, exile, mana={"B": 1, "U": 1, "C": 2})
        self.cast_for(game, "A", exile, [target.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", self.current(game, target).zone)
        command = self._repetition_offer(game, source, [target.ref])
        rejected = ([], ["A"], [source.ref], [foreign.ref], [wrong_zone.ref], [vanilla.ref], [mentions.ref],
                    [target.ref, foreign.ref], [target.ref, target.ref], ["missing-exile-object"])
        for targets in rejected:
            with self.subTest(targets=targets):
                self._deny_repetition(game, "A", {**command, "targets": targets})
        self._deny_repetition(game, "A", {**command, "targets": [target.ref], "payment": {"U": 1, "C": 1}})
        before = self.current(game, target).logical_object_id
        self._repetition_announce(game, source, target)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        returned = self.current(game, target)
        self.assertEqual(("hand", "A"), (returned.zone, returned.owner))
        self.assertNotEqual(before, returned.logical_object_id)
        self.assertEqual("exile", self.current(game, foreign).zone)
        self.assertEqual("graveyard", self.current(game, wrong_zone).zone)
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.replay(game, load=True)

    def test_repetition_hidden_and_temporary(self):
        from quorune.flashback import FLASHBACK_CAST_ANNOTATION

        game, source, printed = self._repetition_game(70234102)
        hidden = self.add(game.engine, "Deep Analysis", zone="exile", ref="concealed-recursion")
        hidden.face_down = True
        hidden.known_to = ["A"]
        hidden.revealed_to = []
        split = self.add(game.engine, "Wear // Tear", zone="graveyard", ref="temporary-fuse")
        grant = self.add(game.engine, "Flashback", zone="hand", ref="temporary-permission")
        enchantment = self.add(game.engine, "Ghostly Prison", seat="B")
        scenario.prepare_checkpoint(self, game, grant, split, mana={"U": 1, "C": 2, "R": 1, "W": 1})
        self.cast_for(game, "A", grant, [split.ref])
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offered, = [row for row in offers if row.get("card") == split.ref and row.get("face") == "Tear"]
        option, = [row for row in offered["cost_options"] if row["id"].startswith("granted-flashback:")]
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": offered["id"], "face": "Tear", "cost_option": option["id"],
            "targets": [enchantment.ref], "pay": "auto",
        })
        self.assertTrue(self.current(game, split).annotations[FLASHBACK_CAST_ANNOTATION])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.current(game, enchantment).zone)
        exiled = self.current(game, split)
        self.assertEqual("exile", exiled.zone)
        self.assertNotIn(FLASHBACK_CAST_ANNOTATION, exiled.annotations)
        current = game.engine._effective_card_data(exiled)
        self.assertEqual("Wear // Tear", current["name"])
        self.assertNotIn("flashback", {k.casefold() for k in current["keywords"]})
        self.assertIn("flashback", {k.casefold() for k in game.engine._effective_card_data(
            self.current(game, printed))["keywords"]})
        command = self._repetition_offer(game, source, [printed.ref])
        for card in (hidden, split):
            self._deny_repetition(game, "A", {**command, "targets": [card.ref]})
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(hidden.printed_name, json.dumps(game.packet(principal, full=True)))
        self._repetition_announce(game, source, printed)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("exile", "exile", "hand"), tuple(
            self.current(game, card).zone for card in (hidden, split, printed)))
        self.replay(game, load=True)

    def test_repetition_return_and_revalidate(self):
        from unittest.mock import patch
        from quorune.replacement.model import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        observed = set()
        for index, case in enumerate(("depart", "reenter", "redirect", "conceal")):
            with self.subTest(case=case):
                game, source, target = self._repetition_game(70234110 + index)
                spare = self.add(game.engine, "Purify the Grave", zone="exile", ref="unselected-flashback")
                spare.known_to = list(game.engine.seats)
                pull = self.add(game.engine, "Pull from Eternity", zone="hand", seat="B")
                cremate = self.add(game.engine, "Cremate", zone="hand", seat="B")
                game.state.players["B"].mana_pool.update({"W": 1, "B": 1})
                scenario.prepare_checkpoint(self, game, pull, cremate, mana={"C": 2, "U": 1})
                original = target.logical_object_id
                _, stack = self._repetition_announce(game, source, target, legal=[target.ref, spare.ref])
                if case in {"depart", "reenter"}:
                    self.cast_for(game, "B", pull, [target.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", self.current(game, target).zone)
                    if case == "reenter":
                        self.cast_for(game, "B", cremate, [target.ref])
                        self.resolve_top(game)
                        self.assertEqual("exile", self.current(game, target).zone)
                        self.assertNotEqual(original, self.current(game, target).logical_object_id)
                    game = self.replay(game, load=True)
                if case == "redirect":
                    # Feed the ordinary replacement collector a destination change.
                    # The same effect is present when replaying the issued passes.
                    replacement = ReplacementEffect(
                        effect_id="fixture:redirect-return", source_id="fixture:redirect-return",
                        event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
                        conditions={"origin": {"eq": "exile"}, "destination": {"eq": "hand"},
                                    "logical_object_id": {"eq": original}},
                        operations=(SetField("destination", "graveyard"),),
                    )
                    collect = zone_replacements.collect_zone_change_replacement_effects

                    def redirect(host, **kwargs):
                        return (*collect(host, **kwargs), replacement)

                    with patch.object(zone_replacements, "collect_zone_change_replacement_effects", redirect):
                        self.assertIsNone(self.resolve(game))
                        self.assertEqual("graveyard", self.current(game, target).zone)
                        self.assertFalse(any(e.code == "stack.counter" and e.details.get("stack") == stack
                                             for e in game.state.events))
                        self.assertEqual(["graveyard"], [e.details.get("to") for e in game.state.events
                            if e.code == "zone.move" and e.details.get("object") == target.ref
                            and e.details.get("from") == "exile"])
                        self.replay(game, load=True)
                else:
                    if case == "conceal":
                        # Same public reference and incarnation, now without characteristics.
                        current = self.current(game, target)
                        current.face_down = True
                        current.revealed_to = []
                        current.known_to = ["A"]
                        self.assertEqual(original, current.logical_object_id)
                    self.assertIsNone(self.resolve(game))
                    illegal, = [e for e in game.state.events if e.code == "target.illegal"
                                and e.details.get("stack") == stack]
                    self.assertEqual(target.ref, illegal.details["target"])
                    self.assertEqual("object_identity_changed" if case == "reenter" else "candidate_no_longer_matches",
                                     illegal.details["reason"])
                    self.assertTrue(any(e.code == "stack.counter" and e.details.get("stack") == stack
                                        for e in game.state.events))
                    if case != "conceal":
                        self.replay(game, load=True)
                self.assertNotIn(target.object_id, game.state.players["A"].zones["hand"])
                self.assertEqual("exile", self.current(game, spare).zone)
                self.assertEqual("graveyard", self.current(game, source).zone)
                self.assertFalse(game.state.stack)
                observed.add(case)
        self.assertEqual({"depart", "reenter", "redirect", "conceal"}, observed)

    def test_repetition_source_binding(self):
        from hashlib import sha256
        from quorune.card_programs.validation import rulings_source_hash
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight
        from quorune.rules.public_zone_move_capability_shapes import EXILED_FLASHBACK_HAND_DEPENDENCIES

        card = self.db.lookup("Runic Repetition", fuzzy=False)
        self.assertEqual(("8ab99b5e-c9e0-45c2-8df2-864ab0ad1caf", "Sorcery", "{2}{U}", 3),
                         (card.oracle_id, card.type_line, card.mana_cost, card.mana_value))
        self.assertEqual("Return target exiled card with flashback you own to your hand.", card.oracle_text)
        rulings = sorted((r.published_at, r.source, r.comment) for r in self.db.rulings(card))
        self.assertEqual(3, len(rulings))
        self.assertEqual("2049962a5864a4149fc79d564dab8608af3f878acd379078c8e2cffb31120974",
                         sha256(json.dumps(rulings, separators=(",", ":")).encode()).hexdigest())
        args = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **args)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertTrue(node.exact and node.lowerable)
        self.assertTrue(node.template_id.startswith("fixed-owner-zone-move-"))
        self.assertEqual("spell_ability", node.kind)
        admitted, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        self.assertEqual("capability_closed", admitted["trust_basis"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        self.assertEqual(("spell:front", "resolve", "stack"),
                         (program.ability_id, program.event, program.active_zone))
        self.assertEqual(sha256(card.oracle_text.encode()).hexdigest(), program.provenance["source_oracle_hash"])
        self.assertEqual(rulings_source_hash(self.db, card), program.provenance["source_rulings_hash"])
        self.assertFalse(program.handlers)
        self.assertEqual({"zones": ["exile"], "categories": ["card"], "owner_relation": "you",
                          "face_down": False, "count": 1, "keywords_all": ["flashback"]}, program.target_schema)
        self.assertEqual([{"op": "move", "card": "$target.0", "destination": "hand"}], program.effects)
        required = {"zone.single_owner_move.exiled_flashback_to_hand", "zone.single_owner_move.fixed_destination",
                    "target.revalidate_resolution", "zone.change.destination_replacement"}
        self.assertEqual(required, set(EXILED_FLASHBACK_HAND_DEPENDENCIES))
        self.assertTrue(required <= set(program.capability_dependencies))
        self.assertNotIn("spell.runic_repetition.return_exiled_flashback_owned", program.capability_dependencies)
        preflight = semantic_preflight(self.db, DeckDefinition(card.name, [DeckEntry(card.name, 1)], []))
        self.assertTrue(preflight["card_rules_ready"], preflight["strict_binding_blockers"])
        row, = preflight["cards"]
        self.assertTrue(row["card_program_strict_capability_ready"])
        self.assertEqual(0, row["oracle_ir"]["material_residual_count"])
        for fragment, substitution in ((" with flashback", ""), (" you own", ""), ("flashback", "flying"),
                                       ("target exiled card", "two target exiled cards"),
                                       ("your hand", "an opponent's hand"), ("you own", "an opponent owns")):
            with self.subTest(substitution=substitution, fragment=fragment):
                changed = replace(card, oracle_text=card.oracle_text.replace(fragment, substitution))
                self.assertNotEqual("exact", compile_oracle_card(changed, **args).status)

    def test_repetition_authority_withdrawal(self):
        from unittest.mock import patch
        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.rules.public_zone_move_capability_shapes import (
            EXILED_FLASHBACK_HAND_CAPABILITY, EXILED_FLASHBACK_HAND_DEPENDENCIES,
            fixed_owner_zone_move_node_capabilities,
        )
        from scripts.update_capability_evidence import discover_tests

        card = self.db.lookup("Runic Repetition", fuzzy=False)
        admitted, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        checks = {"capability_registry": self.registry, "profile": "commander_review"}
        self.assertTrue(bind_semantic_program_runtime(program, **checks)["strict"])
        omitted = dict(program.target_schema)
        del omitted["keywords_all"]
        for change in (omitted, {**omitted, "keywords_all": ["flying"]},
                       {**program.target_schema, "owner_relation": "opponent"},
                       {**program.target_schema, "face_down": True}, {**program.target_schema, "face_down": 0},
                       {**program.target_schema, "count": True}, {**program.target_schema, "count": 2},
                       {"zones": ["exile"], "categories": ["card"], "face_down": False, "count": 1}):
            with self.subTest(schema=change):
                altered = replace(program, target_schema=change)
                self.assertEqual(program.effects, altered.effects)
                self.assertEqual(program.capability_dependencies, altered.capability_dependencies)
                self.assertFalse(fixed_owner_zone_move_node_capabilities(
                    effects=altered.effects, target_schema=change, mechanic_ids=program.coverage))
                self.assertFalse(bind_semantic_program_runtime(altered, **checks)["strict"])
        effect, = program.effects
        for extra in ({"event": "permanent.enter.self", "active_zone": "battlefield"},
                      {"effects": [effect, effect]}):
            altered = replace(program, **extra)
            self.assertFalse(bind_semantic_program_runtime(altered, **checks)["strict"])
        for override in ({"destination": "graveyard"}, {"card": "$target.1"}, {"controller": "$controller"}):
            altered = replace(program, effects=[{**effect, **override}])
            self.assertFalse(bind_semantic_program_runtime(altered, **checks)["strict"])
        for owner in EXILED_FLASHBACK_HAND_DEPENDENCIES:
            with self.subTest(owner=owner):
                deps = tuple(dep for dep in program.capability_dependencies if dep != owner)
                altered = replace(program, capability_dependencies=deps,
                    capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                report = bind_semantic_program_runtime(altered, **checks)
                self.assertFalse(report["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + owner, report["blockers"])

        document = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in document["capabilities"] if row["id"] == EXILED_FLASHBACK_HAND_CAPABILITY).update(
            status="blocked", blockers=["Withdraw the owned exile return"])
        registry = build_verified_capability_registry(document, declaration_source=read_evidence_document(
            ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()))
        denied = compile_oracle_card(card, capability_registry=registry, capability_profile="commander_review")
        self.assertNotEqual("exact", denied.status)
        self.assertFalse(register_card(self.db, registry, card.name)[0]["strict_capability_ready"])
        self.assertTrue(register_card(self.db, registry, "Riftsweeper")[0]["strict_capability_ready"])
        with patch("quorune.compiler.fixed_owner_zone_move_templates._targeted_public_card_owner_move",
                   return_value=None):
            missing = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", missing.status)

    def test_repetition_actions_replay_views(self):
        seen = set()
        for index, countered in enumerate((False, True)):
            with self.subTest(countered=countered):
                game, source, target = self._repetition_game(70234120 + index)
                hidden = self.add(game.engine, "Grizzly Bears", zone="hand", ref="unrelated-private-card")
                reply = self.add(game.engine, "Counterspell", seat="B", zone="hand", ref="private-counter")
                game.state.players["B"].mana_pool.update({"U": 2})
                scenario.prepare_checkpoint(self, game, reply, mana={"U": 1, "C": 2})
                old = self.current(game, target).logical_object_id
                command = self._repetition_offer(game, source, [target.ref])
                self._deny_repetition(game, "B", {**command, "targets": [target.ref]})
                self._deny_repetition(game, "A", {**command, "targets": [hidden.ref]})
                self._deny_repetition(game, "A", {**command, "targets": [target.ref],
                                                  "semantic_key": "forged:ability"})
                self.assertIn(target.ref, json.dumps(game.packet("spectator", full=True)["state"]))
                command, parent = self._repetition_announce(game, source, target)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.assertNotIn(reply.ref, json.dumps(game.packet("pilot:A", full=True)))
                game = self.replay(game, load=True)
                self.priority(game, "B")
                if countered:
                    self.cast_for(game, "B", reply, [parent])
                    game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertFalse(game.state.stack)
                self.assertEqual("graveyard", self.current(game, source).zone)
                current = self.current(game, target)
                moves = [e for e in game.state.events if e.code == "zone.move" and e.details.get("from") == "exile"
                         and e.details.get("object") == target.ref]
                self.assertEqual([] if countered else ["hand"], [e.details["to"] for e in moves])
                self.assertEqual("exile" if countered else "hand", current.zone)
                self.assertEqual(countered, current.logical_object_id == old)
                self.assertEqual(countered, any(e.code == "stack.counter" and e.details.get("stack") == parent
                                                for e in game.state.events))
                self.assertIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)["state"]))
                if not countered:
                    self.assertIn(target.object_id, game.state.players["A"].zones["hand"])
                    self.assertIn(target.ref, json.dumps(game.packet("pilot:A", full=True)["state"]))
                    self.assertFalse(current.revealed_to)
                for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))
                self._deny_repetition(game, "A", command)
                self.replay(game, load=True)
                seen.add(countered)
        self.assertEqual({False, True}, seen)

        # The spell remains a sorcery, including when an otherwise legal target exists.
        game, source, target = self._repetition_game(70234122)
        scenario.prepare_checkpoint(self, game, mana={"U": 1, "C": 2}, active="B")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn("cast:" + source.ref, [row["id"] for row in rows])
        self._deny_repetition(game, "A", {"action_id": "cast:" + source.ref, "targets": [target.ref], "pay": "auto"})
        self.assertEqual("hand", self.current(game, source).zone)
        self.assertEqual(3, sum(game.state.players["A"].mana_pool.values()))

        game, source, target = self._repetition_game(70234123, target_zone="graveyard")
        scenario.prepare_checkpoint(self, game, mana={"U": 1, "C": 2})
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertNotIn("cast:" + source.ref, [row["id"] for row in rows])
        self._deny_repetition(game, "A", {"action_id": "cast:" + source.ref, "targets": [target.ref], "pay": "auto"})
        self.assertEqual("graveyard", self.current(game, target).zone)

    def test_complete_original_has_one_face_up_exiled_card_and_one_owner_shuffle(self):
        admitted, semantics = register_card(self.db, self.registry, "Riftsweeper")
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        record = self.db.lookup("Riftsweeper", fuzzy=False)
        trigger, = semantics.programs_for_oracle(record.oracle_id)
        self.assertEqual("permanent.enter.self", trigger.event)
        self.assertEqual({"zones": ["exile"], "categories": ["card"], "count": 1, "face_down": False},
                         trigger.target_schema)
        self.assertEqual([{"op": "shuffle_into_library", "card": "$target.0"}], trigger.effects)
        for forged in (
            replace(trigger, target_schema={**trigger.target_schema, "face_down": True}),
            replace(trigger, event="step.begin"),
        ):
            self.assertFalse(bind_semantic_program_runtime(
                forged, capability_registry=self.registry, profile="commander_review",
            )["strict"])
        for altered in (
            record.oracle_text.replace("face-up exiled card", "card in exile"),
            record.oracle_text.replace("Its owner shuffles it into their library", "You shuffle it into your library"),
        ):
            self.assertNotEqual("exact", compile_oracle_card(
                replace(record, oracle_text=altered), capability_registry=self.registry,
                capability_profile="commander_review",
            ).status)

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def counts(self, game):
        return {seat: int(game.state.players[seat].stats.get("shuffle_count", 0)) for seat in "ABCD"}

    def begin_target(self, game, source):
        self.cast_for(game, "A", source)
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))

    def test_actual_owner_shuffles_once_after_source_leaves_and_face_down_card_is_illegal(self):
        game = self.session(70124001)
        source = self.add(game.engine, "Riftsweeper", zone="hand")
        target = self.add(game.engine, "Grizzly Bears", zone="exile", seat="B")
        hidden = self.add(game.engine, "Shock", zone="exile", seat="B", ref="hidden-from-riftsweeper")
        target.known_to = ["A", "B", "C", "D"]
        hidden.face_down = True
        hidden.known_to = ["B"]
        bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
        for card in (source, bounce):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 1, "G": 1})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        initial_counts = self.counts(game)
        initial_a = list(game.state.players["A"].zones["library"])
        initial_b = set(game.state.players["B"].zones["library"])
        self.begin_target(game, source)
        self.assertNotIn(hidden.printed_name, json.dumps(game.packet("pilot:A", full=True)))
        before = authoritative_state_hash(game.state)
        denied = scenario.rejected_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [hidden.ref]})
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.target(game, "A", [target.ref])
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", self.current(game, source).zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("library", "B"), (self.current(game, target).zone, self.current(game, target).owner))
        self.assertEqual("exile", self.current(game, hidden).zone)
        self.assertEqual(initial_a, game.state.players["A"].zones["library"])
        self.assertEqual(initial_b | {target.object_id}, set(game.state.players["B"].zones["library"]))
        self.assertEqual({**initial_counts, "B": initial_counts["B"] + 1}, self.counts(game))
        self.assertNotIn(target.ref, json.dumps(game.packet("pilot:A", full=True)["state"]))
        self.replay(game, load=True)

    def test_actual_target_leaving_exile_in_response_prevents_owner_shuffle(self):
        game = self.session(70124002)
        source = self.add(game.engine, "Riftsweeper", zone="hand")
        target = self.add(game.engine, "Grizzly Bears", zone="exile", seat="B")
        pull = self.add(game.engine, "Pull from Eternity", zone="hand", seat="B")
        for card in (source, pull):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 1, "G": 1})
        game.state.players["B"].mana_pool["W"] = 1
        self.checkpoint(game)
        initial_counts = self.counts(game)
        initial_b = list(game.state.players["B"].zones["library"])
        self.begin_target(game, source)
        self.target(game, "A", [target.ref])
        self.cast_for(game, "B", pull, [target.ref])
        self.resolve_top(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self.current(game, target).zone)
        self.assertEqual(initial_b, game.state.players["B"].zones["library"])
        self.assertEqual(initial_counts, self.counts(game))
        self.replay(game, load=True)

    def test_actual_suspended_card_loses_time_counters_when_its_owner_shuffles_it(self):
        game = self.session(70124003)
        source = self.add(game.engine, "Riftsweeper", zone="hand")
        suspended = self.add(game.engine, "Rift Bolt", zone="hand")
        for card in (source, suspended):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "G": 1, "R": 1})
        initial_counts = self.counts(game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (row for row in actions if row.get("action") == "suspend" and row.get("card") == suspended.ref)
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": offer["id"], "pay": "auto"})
        exiled = self.current(game, suspended)
        self.assertEqual(("exile", 1, False), (exiled.zone, exiled.counters.get("time"), exiled.face_down))
        original_identity = exiled.logical_object_id
        self.begin_target(game, source)
        self.target(game, "A", [suspended.ref])
        self.assertIsNone(self.resolve(game))
        moved = self.current(game, suspended)
        self.assertEqual("library", moved.zone)
        self.assertNotEqual(original_identity, moved.logical_object_id)
        self.assertNotIn("time", moved.counters)
        self.assertEqual({**initial_counts, "A": initial_counts["A"] + 1}, self.counts(game))
        self.replay(game, load=True)
