from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


PROFILE = "commander_review"
REGENERATION = "permanent.regeneration.self_activation"
RANDOM = "zone.discard.fixed_random"
FIXTURES = ROOT / "tests" / "fixtures"
ORIGINALS = ("Duskworker", "Corrupt Official")


class AttachedBlockPairOptionalDrawTests(InheritedNativeFixture, unittest.TestCase):
    equipment = "Glimmer Tallywheel"
    creature = "Pineway Sentry"
    text = "When equipped creature becomes blocked by a creature, you may draw three cards."

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)

        def card(number, name, type_line, *, text="", creature=False, land=False):
            return {
                "oracle_id": f"51d074f8-a372-4dc2-baea-{number:012d}",
                "name": name, "type_line": type_line, "oracle_text": text,
                "mana_cost": "" if land else "{3}", "cmc": 0 if land else 3,
                "power": "1" if creature else None, "toughness": "6" if creature else None,
                "colors": [], "color_identity": ["W"] if land else [], "keywords": [],
                "produced_mana": ["W"] if land else [], "layout": "normal", "released_at": "2026-01-01",
                "legalities": {"commander": "legal"},
            }

        commander, land = "Ledgerhall Keeper", "Suncrest Plain"
        cards = [
            card(1, commander, "Legendary Creature — Advisor", creature=True),
            card(2, land, "Basic Land — Plains", text="({T}: Add {W}.)", land=True),
            card(3, cls.equipment, "Artifact — Equipment", text=cls.text + "\nEquip {3}"),
            card(4, cls.creature, "Creature — Scout", creature=True),
        ]
        fixture = folder / "block-ledger-cards.json"
        fixture.write_text(json.dumps({"schema_version": 1, "source": "Original block ledger witnesses",
            "fixture_kind": "public_exact-list_card_data", "cards": cards, "rulings": []}), encoding="utf-8")
        db_path = folder / "block-ledger.sqlite3"
        build_fixture_database([fixture], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Block ledger witnesses",
            [DeckEntry(commander, 1, "commander"), DeckEntry(land, 30)], [commander])

    def stage_attack(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        equipment = self.add(game.engine, self.equipment, seat="C", ref="tallywheel")
        bystander = self.add(game.engine, self.equipment, seat="D", ref="bystander-wheel")
        attacker, other, idle = (self.add(game.engine, self.creature, seat="A", ref=ref)
                                 for ref in ("tracked-sentry", "other-sentry", "idle-sentry"))
        for card in (attacker, other):
            card.acquired_control_turn_count = -1
        for source, receiver in ((equipment, attacker), (bystander, idle)):
            attach_objects(game.state.cards, source, receiver, source_timestamp=game.engine._next_zone_timestamp(),
                           players=game.state.players)
            self.assert_closed(game, source)
        blockers = tuple(self.add(game.engine, self.creature, seat="B", ref=f"pair-blocker-{index}")
                         for index in range(3))
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(attacker, "B"), (other, "B")])
        self.until(game, lambda current: current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "combat.blockers")
        return game, equipment, attacker, other, blockers

    def act_ok(self, game, seat, command):
        response = game.act(f"pilot:{seat}", command)
        self.assertTrue(response.ok, response.summary)

    def test_independent_pair_draw_choices_belong_to_equipment_controller_and_replay(self):
        game, equipment, attacker, other, blockers = self.stage_attack(36750533)
        self.act_ok(game, "B", {"action_id": "block", "blocks": {
            blockers[0].ref: attacker.ref, blockers[1].ref: attacker.ref, blockers[2].ref: other.ref,
        }})
        decision = game.state.pending_decision
        self.assertEqual(("trigger.order", ["C"]), (decision.kind, decision.actors))
        refs = [row["id"] for row in decision.payload_by_actor["C"]["triggers"]]
        self.assertEqual(2, len(refs))
        self.act_ok(game, "C", {"action_id": "order", "triggers": refs})
        self.assertEqual({(equipment.object_id, "C", "creature.becomes_blocked_by", blocker.logical_object_id)
                          for blocker in blockers[:2]},
                         {(item.source_object_id, item.controller, item.context["event"],
                           item.context["blocking_creature_logical_object_id"]) for item in game.state.stack})

        hand_counts = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        for choice, count in (("decline", 0), ("apply", 3)):
            pending = self.resolve(game)
            self.assertEqual(("semantic.choice", ["C"]), (pending.kind, pending.actors))
            if choice == "decline":
                game = self.replay(game, load=True)
            command = {"action_id": "choose", "choice": choice}
            checkpoint = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", command).ok)
            self.assertEqual(checkpoint, authoritative_state_hash(game.state))
            self.act_ok(game, "C", command)
            self.assertEqual({seat: size + (count if seat == "C" else 0) for seat, size in hand_counts.items()},
                             {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"})
        self.replay(game, load=True)

    def test_true_put_blocking_pairs_are_distinct_from_plain_blocked_status(self):
        from quorune.block_transition_engine_adapter import commit_engine_blocked_status, commit_engine_put_blocking
        from quorune.combat_relationship_state import BlockDeclarationAssignment
        from quorune.model import StackItem

        game, equipment, attacker, _, blockers = self.stage_attack(36750534)
        self.act_ok(game, "B", {"action_id": "block", "blocks": {}})
        self.assertTrue(commit_engine_blocked_status(game.engine, attacker))
        self.assertFalse(game.state.pending_trigger_batches)

        assignment = BlockDeclarationAssignment(blockers[0].object_id, attacker.object_id)
        self.assertEqual((assignment,), commit_engine_put_blocking(game.engine, controller="B", assignments=(assignment,)))
        self.assertEqual((), commit_engine_put_blocking(game.engine, controller="B", assignments=(assignment,)))
        item, = (StackItem.from_dict(occurrence.to_dict()) for batch in game.state.pending_trigger_batches
                 for group in batch.groups for occurrence in group.items)
        self.assertEqual((equipment.object_id, "C", "creature.becomes_blocked_by", blockers[0].logical_object_id),
                         (item.source_object_id, item.controller, item.context["event"],
                          item.context["blocking_creature_logical_object_id"]))


class SourceBecomesBlockedResultTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
            "attached-destruction-set-cards.json": {"Grizzly Bears", "Unsummon", "Island", "Murder"},
            "activation-restriction-material-cards.json": {"Cloudshift"},
        }
        parts = [FIXTURES / "source-becomes-blocked-result-cards.json"]
        for filename, names in support.items():
            selected = json.loads((FIXTURES / filename).read_bytes())
            selected["cards"] = [row for row in selected["cards"] if row["name"] in names]
            assert {row["name"] for row in selected["cards"]} == names
            ids = {row["oracle_id"] for row in selected["cards"]}
            selected["rulings"] = [row for row in selected.get("rulings", ()) if row["oracle_id"] in ids]
            part = folder / filename
            part.write_text(json.dumps(selected), encoding="utf-8")
            parts.append(part)
        db_path = folder / "blocked-attacker-results.sqlite3"
        build_fixture_database(parts, db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Blocked attacker results", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_complete_originals_bind_the_sealed_occurrence_and_keep_the_activated_siblings(self):
        for name in ORIGINALS:
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                bound, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                programs = semantics.programs_for_oracle(card.oracle_id)
                trigger, = (program for program in programs if program.event == "creature.becomes_blocked")
                activation, = (program for program in programs if program.event == "activate")
                self.assertEqual("battlefield", trigger.active_zone)
                self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, trigger.event_condition)
                self.assertIsNone(trigger.target_schema)
                if name == "Duskworker":
                    self.assertEqual([{"op": "regenerate", "card": "$source.zone_object"}], thaw_value(trigger.effects))
                    self.assertIn(REGENERATION, trigger.capability_dependencies)
                    self.assertEqual("{3}", activation.cost_schema["text"])
                    self.assertEqual(1, activation.effects[0]["power"])
                else:
                    self.assertEqual([{"op": "discard_random_cards", "actor": "$controller",
                        "players": ["$context.defending_player"], "count": 1}], thaw_value(trigger.effects))
                    self.assertIn(RANDOM, trigger.capability_dependencies)
                    self.assertEqual("{2}{B}", activation.cost_schema["text"])
                    self.assertEqual("regenerate", activation.effects[0]["op"])

    def test_random_discard_cannot_bind_a_different_event_scope_or_count(self):
        name = "Corrupt Official"
        card = self.db.lookup(name, fuzzy=False)
        bound, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        trigger, = (program for program in semantics.programs_for_oracle(card.oracle_id)
                    if program.event == "creature.becomes_blocked")
        first, = thaw_value(trigger.effects)
        for changes in (
            {"event": "creature.becomes_blocked_by"},
            {"event": "creature.attacks"},
            {"event_condition": None},
            {"active_zone": "graveyard"},
            {"effects": [{**first, "count": 2}]},
            {"effects": [{**first, "players": ["$context.defending_player", "$controller"]}]},
        ):
            with self.subTest(changes=changes):
                changed = replace(trigger, **changes)
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(result["strict"], result)

    def blocked(self, name, seed, *, reply=None, seat="B"):
        game = self.session(seed)
        source = self.add(game.engine, name)
        source.acquired_control_turn_count = -1
        blockers = [self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"blocked-witness-{i}") for i in range(2)]
        private = self.add(game.engine, "Murder", seat="D", zone="hand", ref="other-private-hand")
        response = None
        if reply is not None:
            response = self.add(game.engine, reply, seat="A" if reply == "Cloudshift" else seat, zone="hand")
            mana = "Generic Bound Plains" if reply == "Cloudshift" else "Island"
            self.add(game.engine, mana, seat=response.controller)
            self.assert_closed(game, response)
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, seat)])
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.blockers")
        command = {"action_id": "block", "blocks": {blocker.ref: source.ref for blocker in blockers}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:" + seat, command)
        self.assertTrue(result.ok, result.summary)
        items = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(1, len(items))
        self.assertEqual("creature.becomes_blocked", items[0].context["event"])
        self.assertEqual(seat, items[0].context["defending_player"])
        return game, source, response, private

    def test_actual_duskworker_group_block_creates_one_shield_and_lethal_damage_consumes_it(self):
        game, source, _, _ = self.blocked("Duskworker", 76155410)
        self.assertEqual(0, game.state.cards[source.object_id].regeneration_shields)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertIn(source.object_id, game.state.combat.attackers)
        self.assertEqual(1, current.regeneration_shields)
        self.assertEqual(0, current.marked_damage)

        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.damage")
        blocker_id = game.state.combat.blockers[source.object_id][0]
        result = game.act("pilot:A", {"a": "dmg", "assignments": [
            {"source": source.ref, "target": game.state.cards[blocker_id].ref, "amount": 2},
        ]})
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        current = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", True, 0, 0, None),
            (current.zone, current.tapped, current.marked_damage, current.regeneration_shields, current.attacking))
        self.assertEqual([40] * 4, [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_actual_duskworker_cannot_regenerate_its_new_incarnation_after_blink(self):
        game, source, blink, _ = self.blocked("Duskworker", 76155411, reply="Cloudshift")
        original = source.logical_object_id
        self.cast(game, "A", blink, [source.ref])
        self.resolve_top(game)
        current = game.state.cards[source.object_id]
        self.assertNotEqual(original, current.logical_object_id)
        self.assertNotIn(source.object_id, game.state.combat.attackers)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, game.state.cards[source.object_id].regeneration_shields)
        self.replay(game, load=True)

    def test_actual_official_discards_one_from_the_defender_after_its_source_leaves(self):
        game, source, bounce, private = self.blocked("Corrupt Official", 76155412, reply="Unsummon")
        for object_id in game.state.players["B"].zones["hand"]:
            ref = game.state.cards[object_id].ref
            for viewer in "ACD":
                self.assertNotIn(ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
        self.cast(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        before = {seat: set(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        grave_before = set(game.state.players["B"].zones["graveyard"])
        self.assertIsNone(self.resolve(game))
        discarded = before["B"].difference(game.state.players["B"].zones["hand"])
        self.assertEqual(1, len(discarded))
        self.assertEqual(discarded, set(game.state.players["B"].zones["graveyard"]) - grave_before)
        for viewer in "ACD":
            self.assertEqual(before[viewer], set(game.state.players[viewer].zones["hand"]))
        for viewer in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
        self.replay(game, load=True)

    def test_actual_departed_defender_leaves_the_random_discard_empty(self):
        game, _, _, _ = self.blocked("Corrupt Official", 76155413, seat="C")
        self.priority(game, "C")
        result = game.act("pilot:C", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        self.assertNotIn("C", game.engine.active_seats)
        before = {seat: set(game.state.players[seat].zones["hand"]) for seat in "ABD"}
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.game_over)
        self.assertFalse(game.state.stack)
        self.assertEqual(before, {seat: set(game.state.players[seat].zones["hand"]) for seat in "ABD"})
        self.replay(game, load=True)

    def test_excluding_the_random_owner_blocks_the_compound_original(self):
        with patch("quorune.random_discard.random_discard_node_capabilities", return_value=()):
            result, _ = register_card(self.db, self.registry, "Corrupt Official")
            other, _ = register_card(self.db, self.registry, "Duskworker")
        self.assertFalse(result["strict_capability_ready"], result)
        self.assertTrue(other["strict_capability_ready"], other["blockers"])

    def test_verified_result_owner_withdrawals_block_only_dependent_complete_originals(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests

        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for cap, blocked in ((REGENERATION, ORIGINALS), (RANDOM, ("Corrupt Official",))):
            with self.subTest(cap=cap):
                changed = deepcopy(raw)
                next(row for row in changed["capabilities"] if row["id"] == cap).update(
                    status="blocked", blockers=["Blocked-attacker consequence withdrawn"])
                registry = CapabilityRegistry(changed)
                index = build_index(registry_value=changed, declaration_source=declarations, discovered_test_ids=known)
                registry.mark_evidence_verified(validate_capability_evidence_index(index, registry=registry))
                closure = registry.closure((cap,), profile=PROFILE)
                self.assertIn("status:" + cap + ":blocked", closure.blockers)
                self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
                for name in ORIGINALS:
                    ready, _ = register_card(self.db, registry, name)
                    self.assertEqual(name not in blocked, ready["strict_capability_ready"], (name, ready["blockers"]))
                other, _ = register_card(self.db, registry, "Grizzly Bears")
                self.assertTrue(other["strict_capability_ready"], other["blockers"])
