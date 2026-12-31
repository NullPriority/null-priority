"""Pinned entry triggers, CR 607 links and live additive exile characteristics."""

from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
import scenario_protocol_fixture as scenario
import test_fixed_qualified_stack_copy as copies
import test_mutate_cast_native as mutations
from test_controller_creature_keyword_absence import register_card

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousEffectError, ContinuousObjectIdentity, ContinuousOperation, Layer
from quorune.deck import DeckDefinition, DeckEntry
from quorune.linked_ability_exile_state import current_linked_ability_exile, public_linked_exile_refs
from quorune.linked_exile_characteristic_model import (
    ENTRY_TEMPLATE, EQUIPPED_POWER, MODIFIER_CAPABILITY, MODIFIER_HANDLER, MODIFIER_OPERATION, SELF_STATS,
    STATIC_TEMPLATE,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import linked_exile_characteristics as linked
from quorune.rules.linked_exile_characteristics import modifier_link, modifier_pair
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry, read_capability_registry_document
from quorune.rules.evidence import (
    DEFAULT_CAPABILITY_EVIDENCE, _capability_validation_snapshot, capability_evidence_fingerprint,
    validate_capability_evidence_index,
)
from quorune.rules.evidence_storage import read_evidence_document
from quorune.semantic_runtime.continuous_components import ContinuousEffectSourceContext, default_continuous_effect_component_registry
from quorune.semantic_runtime.linked_exile_characteristics import LinkedExileModifierHandler

INGESTER = "Phyrexian Ingester"
SWORD = "Drach'Nyen"
PROFILE = "commander_review"
PRINTED = {
    INGESTER: ("ec9c35f2-6a68-45e7-a86e-9f5af9fe28fc", "{6}{U}", "Creature — Phyrexian Beast", SELF_STATS,
               "f6bdc0fbb59ec6c85939b9be01a81c4e073dd503490204feb8d085a6429dac5a"),
    SWORD: ("aaf4a72b-9606-4d8c-a286-fbce4aa08f97", "{4}{B}{R}", "Legendary Artifact — Equipment", EQUIPPED_POWER,
            "9c16049a9c73db37dfd3dd875c2f7f4f1d0e07d9215d3fca87fb5a7fd55ab04a"),
}


class LinkedExileModifierTests(InheritedNativeFixture, unittest.TestCase):
    mutate = mutations.MutateCastNativeTests.mutate
    choose_merge = mutations.MutateCastNativeTests.choose_merge
    activate_target = copies.QualifiedStackCopyNativeTests.activate_target
    choose_targets = copies.QualifiedStackCopyNativeTests.choose_targets

    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Linked exile adjustments", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def reject(self, game, seat, command):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def send(self, game, seat, **command):
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    @staticmethod
    def live(game, card):
        return game.state.cards[card.object_id]

    @staticmethod
    def _context(game, seat="A"):
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]

    def _offers(self, game):
        return {row["id"]: row for row in self._context(game)["legal"]["actions"]}

    def _game(self, seed, name):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, name, zone="hand", ref=f"modifier-source-{seed}")
        return game, source

    def _price(self, card):
        return {"C": 6, "U": 1} if card.printed_name == INGESTER else {"C": 4, "B": 1, "R": 1}

    def _ready(self, game, source, **extra):
        pool = self._price(source)
        for color, amount in extra.items():
            pool[color] = pool.get(color, 0) + amount
        scenario.prepare_checkpoint(self, game, source, mana=pool)

    def _cast(self, game, source):
        self.priority(game, "A")
        action = self._offers(game)["cast:" + self.live(game, source).ref]
        request = {"action_id": action["id"], "pay": "manual", "payment": self._price(source)}
        self.reject(game, "B", request)
        self.reject(game, "A", {**request, "payment": {"C": 1}})
        self.send(game, "A", **request)
        self.assertEqual(("spell", source.object_id), (game.state.stack[-1].kind, game.state.stack[-1].card_object_id))

    def _enter(self, game, source):
        self._cast(game, source)
        pending = self.resolve(game)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, list(pending.actors)))
        self.assertEqual("battlefield", self.live(game, source).zone)
        return self._context(game)["target_schema"]["legal_refs"]

    def _select(self, game, source, *cards):
        command = {"action_id": "choose", "targets": [card.ref for card in cards]}
        self.reject(game, "C", command)
        self.send(game, "A", **command)
        item = game.state.stack[-1]
        self.assertEqual(("triggered_ability", source.object_id, "A"), (item.kind, item.source_object_id, item.controller))
        self.assertEqual(self.live(game, source).logical_object_id, item.context["source_logical_object_id"])
        self.assertEqual(command["targets"], list(item.targets))
        self.assertEqual("priority", game.state.pending_decision.kind)
        return item

    def _answer(self, game, answer="apply"):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, list(pending.actors)))
        command = {"action_id": "choose", "choice": answer}
        self.reject(game, "B", command)
        self.reject(game, "A", {**command, "choice": "other"})
        self.send(game, "A", **command)

    def _settle(self, game, source, card):
        self._enter(game, source)
        self._select(game, source, card)
        if source.printed_name == INGESTER:
            self._answer(game)
        self.assertIsNone(self.resolve(game))

    def _stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, field) for field in ("power", "toughness"))

    def _menace(self, game, card):
        return "menace" in game.engine._combat_keywords(self.live(game, card))

    @staticmethod
    def _descriptor(game, source):
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        desc, = [row for program in programs for row in program.handlers if row["handler_id"] == MODIFIER_HANDLER]
        return desc

    def _links(self, game, source, identity=None, pair=None):
        current = self.live(game, source)
        key = ContinuousObjectIdentity(current.object_id, identity or current.logical_object_id)
        pair = pair or self._descriptor(game, source)["binding_id"]
        return {row.object_id: row.logical_object_id for row in current_linked_ability_exile(
            game.engine, source=key, ability_pair=pair,
        )}

    def _equip(self, game, source, target, *, pending=False):
        self.priority(game, "A")
        offer, = [row for key, row in self._offers(game).items() if key.startswith("activate:" + source.ref + ":")]
        command = {"action_id": offer["id"], "pay": "manual", "payment": {"C": 2}, "targets": [target.ref]}
        self.assertIn(target.ref, offer["target_schema"]["legal_refs"])
        self.reject(game, "C", command)
        self.reject(game, "A", {**command, "payment": {"C": 1}})
        self.send(game, "A", **command)
        self.assertEqual(("activated_ability", source.object_id),
                         (game.state.stack[-1].kind, game.state.stack[-1].source_object_id))
        if not pending:
            self.assertIsNone(self.resolve(game))
            self.assertEqual(target.object_id, self.live(game, source).attached_to)
        return command

    def _copy(self, game, source, resonator, original, second, *, reserve=None):
        self.activate_target(game, resonator, original.ref, reserve=reserve)
        self.choose_targets(game, [second.ref])
        self.assertEqual(2, len(game.state.stack))
        copy = game.state.stack[-1]
        self.assertEqual(original.ref, copy.context["copied_from_stack"])
        self.assertEqual(original.context["source_logical_object_id"], copy.context["source_logical_object_id"])
        self.assertEqual([second.ref], list(copy.targets))
        self.assertEqual(source.object_id, copy.source_object_id)

    def _registered(self, name):
        oid, cost, type_line, scope, digest = PRINTED[name]
        record = self.db.by_oracle_id(oid)
        self.assertEqual((name, cost, type_line), (record.name, record.mana_cost, record.type_line))
        rulings = sorted((r.published_at, r.source, r.comment) for r in self.db.rulings(record))
        self.assertEqual(3, len(rulings))
        material = json.dumps([record.oracle_text, rulings], ensure_ascii=False).encode()
        self.assertEqual(digest, sha256(material).hexdigest())
        report, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        group = tuple(semantics.programs_for_oracle(oid))
        linked.validate_modifier_pair(group)
        entry, = [p for p in group if p.provenance.get("template_id") == ENTRY_TEMPLATE]
        reader, = [p for p in group if p.provenance.get("template_id") == STATIC_TEMPLATE]
        self.assertEqual(2 if name == INGESTER else 4, len(group))
        self.assertEqual(("permanent.enter.self", "characteristics.evaluate"), (entry.event, reader.event))
        pair = modifier_pair(oid, entry.provenance["face_id"], scope)
        self.assertEqual((pair, scope), modifier_link(reader.handlers[0]))
        self.assertEqual([linked.modifier_entry_effect(pair, scope)], list(entry.effects))
        self.assertEqual(linked.modifier_target(scope), entry.target_schema)
        for program in (entry, reader):
            check = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
            self.assertTrue(check["strict"], check)
        return record, group, entry, reader

    def _withdraw(self, record, owner):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(r for r in raw["capabilities"] if r["id"] == owner)
        row.update(status="blocked", blockers=["withhold one linked modifier supplier"])
        blocked = CapabilityRegistry(raw)
        index = read_evidence_document(DEFAULT_CAPABILITY_EVIDENCE)
        index["registry_fingerprint"] = blocked.fingerprint
        index["fingerprint"] = capability_evidence_fingerprint(index)
        blocked.mark_evidence_verified(validate_capability_evidence_index(index, registry=blocked))
        self.assertFalse(blocked.closure((owner,), profile=PROFILE).trusted)
        result = compile_oracle_card(record, capability_registry=blocked, capability_profile=PROFILE)
        self.assertNotEqual("exact", result.status)
        if owner == MODIFIER_CAPABILITY:
            self.assertFalse(next(n for n in result.faces[0].nodes if n.span.line == 1).exact)
            sibling = self.db.lookup("Duplicant", fuzzy=False)
            self.assertEqual("exact", compile_oracle_card(sibling, capability_registry=blocked,
                                                       capability_profile=PROFILE).status)
        self.assertTrue(self.registry.closure((owner,), profile=PROFILE).trusted)

    def _witness(self, name, seed, omit=None):
        from contextlib import nullcontext
        from quorune import linked_ability_exile_state as state

        game, source = self._game(seed, name)
        target = self.add(game.engine, "Grizzly Bears", seat="C")
        carrier = self.add(game.engine, "Hill Giant") if name == SWORD else source
        self._ready(game, source, C=2 if name == SWORD else 0)
        omission = {
            "exile": patch.object(state, "exile_for_linked_ability", return_value=()),
            "record": patch.object(state, "record_linked_ability_exile", return_value=()),
            "reader": patch.object(linked, "face_up_characteristic_links", return_value=()),
            "handler": patch.object(LinkedExileModifierHandler, "lower", return_value=()),
            "amount": patch.object(linked, "linked_modifier_amount", return_value=(0, 0)),
        }.get(omit, nullcontext())
        with omission as missing:
            self._settle(game, source, target)
            if name == SWORD:
                self._equip(game, source, carrier)
            expected = (5, 3) if name == SWORD else (5, 5)
            self.assertEqual((3, 3) if omit else expected, self._stats(game, carrier))
            self.assertEqual("battlefield" if omit == "exile" else "exile", self.live(game, target).zone)
            self.assertEqual(omit not in {"exile", "record"}, bool(self._links(game, source)))
            if name == SWORD:
                self.assertEqual(omit != "handler", self._menace(game, carrier))
            if omit:
                self.assertTrue(missing.called, omit)
        if not omit:
            self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_exact_pairs_withdraw_and_restore_each_supplier(self):
        for name in PRINTED:
            record, _, entry, reader = self._registered(name)
            for owner in sorted(set(entry.capability_dependencies + reader.capability_dependencies)
                                | {"zone.change.destination_replacement"}):
                with self.subTest(name=name, withdrawn=owner):
                    self._withdraw(record, owner)
            producer = "quorune.compiler.linked_exile_characteristics.paired_linked_exile_characteristics"
            with patch(producer, side_effect=lambda nodes, *_args, **_kwargs: nodes) as missing:
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertTrue(missing.called)
                self.assertNotEqual("exact", ir.status)
                self.assertFalse(any(STATIC_TEMPLATE == n.template_id for n in ir.faces[0].nodes))
            self._registered(name)
            for omit in (None, "exile", "record", "reader", "handler", "amount", None):
                with self.subTest(source=name, omission=omit):
                    self._witness(name, 607_300, omit)

    @_capability_validation_snapshot()
    def test_drach_paid_cast_target_count_and_revalidation(self):
        for n, mode in enumerate(("none", "token", "lost")):
            game, sword = self._game(607_310 + n, SWORD)
            body = self.add(game.engine, "Grizzly Bears", seat="B")
            phased = self.add(game.engine, "Ornithopter", seat="C")
            phased.phased_out = True
            land = self.add(game.engine, "Forest")
            token, = game.engine.create_token("A", name="Transient Bear", copy_of=body.ref)
            bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
            game.state.players["B"].mana_pool["U"] = 1
            self._ready(game, sword)
            legal = self._enter(game, sword)
            self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
            self.assertIn(body.ref, legal)
            self.assertIn(token, legal)
            for refs in ([phased.ref], [body.ref, token], [land.ref]):
                self.reject(game, "A", {"action_id": "choose", "targets": refs})
            if mode == "token":
                self.send(game, "A", action_id="choose", targets=[token])
            elif mode == "lost":
                self._select(game, sword, body)
                self.cast_for(game, "B", bounce, [body.ref])
            else:
                self._select(game, sword)
            self.assertIsNone(self.resolve(game))
            self.assertFalse(self._links(game, sword))
            self.assertEqual("hand" if mode == "lost" else "battlefield", self.live(game, body).zone)
            if mode == "token":
                self.assertFalse(any(c.ref == token and c.zone == "exile" for c in game.state.cards.values()))
            self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_drach_equip_menace_attachment_and_replay(self):
        game, sword = self._game(607_320, SWORD)
        first = self.add(game.engine, "Hill Giant")
        second = self.add(game.engine, "Grizzly Bears")
        lost = self.add(game.engine, "Ornithopter")
        blockers = [self.add(game.engine, "Llanowar Elves", seat="B", ref=f"block-{n}") for n in range(2)]
        for card in (first, second):
            card.acquired_control_turn_count = -1
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        for idx in range(2):
            self.add(game.engine, "Wastes", ref=f"combat-equip-mana-{idx}")
        self._ready(game, sword, C=6)
        self._enter(game, sword)
        self._select(game, sword)
        self.assertIsNone(self.resolve(game))
        command = self._equip(game, sword, first)
        self.assertTrue(self._menace(game, first))
        self.assertEqual((3, 3), self._stats(game, first))
        self.reject(game, "A", {**command, "targets": [blockers[0].ref]})
        self._equip(game, sword, lost, pending=True)
        self.reject(game, "A", {**command, "targets": [second.ref]})
        self.cast_for(game, "B", bounce, [lost.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(first.object_id, self.live(game, sword).attached_to)
        self._equip(game, sword, second)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertFalse(self._menace(game, first))
        self.assertTrue(self._menace(game, second))
        self.attack(game, [(second, "B")])
        self.priority(game, "A")
        self.assertNotIn(command["action_id"], self._offers(game))
        self.reject(game, "A", {"action_id": command["action_id"], "pay": "auto", "targets": [first.ref]})
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        self.reject(game, "B", {"action_id": "block", "blocks": {blockers[0].ref: second.ref}})
        self.send(game, "B", action_id="block", blocks={c.ref: second.ref for c in blockers})
        self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_drach_copied_trigger_link_total_and_departure(self):
        game, sword = self._game(607_321, SWORD)
        carrier = self.add(game.engine, "Grizzly Bears")
        first = self.add(game.engine, "Serra Avatar", seat="B")
        second = self.add(game.engine, "Char-Rumbler", seat="D")
        copier = self.add(game.engine, "Strionic Resonator")
        bolt = self.add(game.engine, "Lightning Bolt", seat="C", zone="hand")
        transfer = self.add(game.engine, "Act of Treason", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        release = self.add(game.engine, "Pull from Eternity", seat="A", zone="hand")
        remove = self.add(game.engine, "Disenchant", seat="D", zone="hand")
        game.state.players["C"].mana_pool["R"] = 1
        game.state.players["D"].mana_pool.update({"C": 1, "W": 1})
        game.state.players["B"].mana_pool.update({"C": 2, "R": 1})
        self._ready(game, sword, C=4, W=1)
        self._enter(game, sword)
        original = self._select(game, sword, first)
        self._copy(game, sword, copier, original, second)
        self.resolve_top(game)
        self.assertEqual({second.object_id}, set(self._links(game, sword)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual({first.object_id, second.object_id}, set(self._links(game, sword)))
        self._equip(game, sword, carrier)
        self.assertEqual((41, 2), self._stats(game, carrier))
        self.cast_for(game, "C", bolt, ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((38, 2), self._stats(game, carrier))
        self.cast_for(game, "B", transfer, [carrier.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", self.live(game, carrier).controller)
        self.assertEqual((38, 2), self._stats(game, carrier))
        self.assertTrue(self._menace(game, carrier))
        self.cast_for(game, "A", release, [second.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((39, 2), self._stats(game, carrier))
        self.assertEqual({first.object_id}, set(self._links(game, sword)))
        self.cast_for(game, "D", remove, [sword.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._menace(game, carrier))
        self.assertEqual((2, 2), self._stats(game, carrier))
        self.assertEqual("exile", self.live(game, first).zone)
        self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_ingester_nontoken_target_and_decline_after_priority(self):
        for n, mode in enumerate(("decline", "apply", "lost", "self")):
            game, source = self._game(607_330 + n, INGESTER)
            body = self.add(game.engine, "Grizzly Bears", seat="B")
            token, = game.engine.create_token("B", name="Transient Bear", copy_of=body.ref)
            response = self.add(game.engine, "Unsummon", seat="C", zone="hand")
            game.state.players["C"].mana_pool["U"] = 1
            self._ready(game, source)
            legal = self._enter(game, source)
            self.assertIn(body.ref, legal)
            self.assertIn(source.ref, legal)
            self.assertNotIn(token, legal)
            for refs in ([], [token], [source.ref, body.ref]):
                self.reject(game, "A", {"action_id": "choose", "targets": refs})
            self._select(game, source, source if mode == "self" else body)
            self.assertEqual((3, 3), self._stats(game, source))
            self.reject(game, "A", {"action_id": "choose", "choice": "apply"})
            if mode == "lost":
                self.cast_for(game, "C", response, [body.ref])
            else:
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                game = self.replay(game, load=True)
                self._answer(game, "decline" if mode == "decline" else "apply")
            self.assertIsNone(self.resolve(game))
            if mode == "self":
                self.assertEqual("exile", self.live(game, source).zone)
            else:
                expected = {"lost": "hand", "decline": "battlefield", "apply": "exile"}[mode]
                self.assertEqual(expected, self.live(game, body).zone)
                self.assertEqual((5, 5) if mode == "apply" else (3, 3), self._stats(game, source))
            self.replay(game, load=True)

        game, source = self._game(607_334, INGESTER)
        resolve = self.add(game.engine, "Steely Resolve", zone="hand")
        self._ready(game, source, G=1, C=1)
        self.send(game, "A", action_id="cast:" + resolve.ref, pay="manual", payment={"G": 1, "C": 1})
        self.assertEqual("replacement.order", self.resolve(game).kind)
        beast = next(row["id"] for row in self._context(game)["options"] if row["id"].endswith(":beast"))
        self.send(game, "A", action_id="choose", replacement=beast)
        self.assertIsNone(self.resolve(game))
        self._cast(game, source)
        self.assertIsNone(self.resolve(game))
        self.assertIn("shroud", game.engine._combat_keywords(self.live(game, source)))
        self.assertEqual((3, 3), self._stats(game, source))
        self.assertFalse(self._links(game, source))
        self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_ingester_live_exile_stats_and_layer_order(self):
        from quorune.attachments import attach_objects

        game, source = self._game(607_340, INGESTER)
        target = self.add(game.engine, "Ornithopter", seat="B")
        target.counters["+1/+1"] = 2
        for name in ("Bonesplitter", "Holy Strength"):
            attachment = self.add(game.engine, name, seat="B")
            attach_objects(game.state.cards, attachment, target, source_timestamp=game.engine._next_zone_timestamp(),
                           players=game.state.players)
        diminish = self.add(game.engine, "Diminish", zone="hand")
        switch = self.add(game.engine, "Twisted Image", zone="hand")
        self._ready(game, source, U=2)
        self.assertEqual((5, 6), self._stats(game, target))
        self._settle(game, source, target)
        self.assertEqual((3, 5), self._stats(game, source))
        self.assertFalse(self.live(game, target).counters)
        self.assertFalse(self.live(game, target).attachments)
        _, subtypes, _ = game.engine._effective_type_parts(self.live(game, source))
        self.assertEqual({"phyrexian", "beast"}, set(subtypes))
        self.cast_for(game, "A", diminish, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((1, 3), self._stats(game, source))
        self.cast_for(game, "A", switch, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((3, 1), self._stats(game, source))
        self.replay(game, load=True)

        game, source = self._game(607_341, INGESTER)
        target = self.add(game.engine, "Serra Avatar", seat="C")
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        blank = self.add(game.engine, "Humble", zone="hand", seat="B")
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        self._ready(game, source, R=1)
        self._settle(game, source, target)
        self.assertEqual((43, 43), self._stats(game, source))
        self.cast_for(game, "A", bolt, ["C"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((40, 40), self._stats(game, source))
        self.cast_for(game, "B", blank, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((0, 1), self._stats(game, source))
        self.assertEqual({target.object_id}, set(self._links(game, source)))
        self.replay(game, load=True)

        for n, name in enumerate(PRINTED):
            game, source = self._game(607_342 + n, name)
            ring = self.add(game.engine, "Sol Ring", seat="B")
            aura = self.add(game.engine, "Ensoul Artifact", zone="hand", seat="B")
            self.add(game.engine, "Vedalken Orrery", seat="B")
            game.state.players["B"].mana_pool.update({"U": 1, "C": 1})
            carrier = self.add(game.engine, "Hill Giant") if name == SWORD else source
            self._ready(game, source, C=2)
            self.cast_for(game, "B", aura, [ring.ref])
            self.assertIsNone(self.resolve(game))
            self.assertEqual((5, 5), self._stats(game, ring))
            self._settle(game, source, ring)
            if name == SWORD:
                self._equip(game, source, carrier)
                self.assertTrue(self._menace(game, carrier))
            self.assertEqual("exile", self.live(game, ring).zone)
            self.assertEqual((3, 3), self._stats(game, carrier))
            self.replay(game, load=True)

    def _merged(self, seed, name):
        game, source = self._game(seed, name)
        root = self.add(game.engine, "Grizzly Bears", ref="merge-root")
        part = self.add(game.engine, "Dreamtail Heron", zone="hand", ref="merge-part")
        carrier = self.add(game.engine, "Hill Giant") if name == SWORD else source
        self._ready(game, source, C=5, U=1)
        self.mutate(game, part, root, payment={"C": 3, "U": 1})
        game = self.choose_merge(game, "bottom", load=True)
        self.assertIsNone(self.resolve(game))
        self.assertIsNotNone(self.live(game, root).permanent_composition)
        self._enter(game, source)
        self._select(game, source, root)
        if name == INGESTER:
            self._answer(game)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, list(pending.actors)))
        self.assertEqual("composition_departure_order", self._context(game)["operation"])
        self.assertEqual({root.ref, part.ref}, {row["id"] for row in self._context(game)["objects"]})
        return game, source, root, part, carrier

    @_capability_validation_snapshot()
    def test_ingester_copied_trigger_composition_and_departure(self):
        game, source = self._game(607_350, INGESTER)
        one = self.add(game.engine, "Grizzly Bears", seat="B")
        two = self.add(game.engine, "Char-Rumbler", seat="C")
        copier = self.add(game.engine, "Strionic Resonator")
        releases = [self.add(game.engine, "Pull from Eternity", ref=f"pull-{n}", zone="hand") for n in range(2)]
        cremate = self.add(game.engine, "Cremate", zone="hand", seat="D")
        game.state.players["D"].mana_pool["B"] = 1
        self._ready(game, source, C=2, W=2)
        self._enter(game, source)
        original = self._select(game, source, one)
        # Both releases need white mana. Pay the Resonator from the colorless surplus.
        self._copy(game, source, copier, original, two, reserve={"W": 2})
        self.assertEqual(2, game.state.players["A"].mana_pool["W"])
        self._answer(game)
        self.assertEqual((2, 6), self._stats(game, source))
        self.assertEqual(original.ref, game.state.stack[-1].ref)
        self._answer(game)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((4, 8), self._stats(game, source))
        old = self._links(game, source)[one.object_id]
        self.cast_for(game, "A", releases[0], [one.ref])
        self.assertEqual(1, game.state.players["A"].mana_pool["W"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 6), self._stats(game, source))
        self.cast_for(game, "D", cremate, [one.ref])
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(old, self.live(game, one).logical_object_id)
        self.assertEqual({two.object_id}, set(self._links(game, source)))
        self.cast_for(game, "A", releases[1], [two.ref])
        self.assertEqual(0, game.state.players["A"].mana_pool["W"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((3, 3), self._stats(game, source))
        self.replay(game, load=True)

        for n, name in enumerate(PRINTED):
            game, source, root, part, carrier = self._merged(607_351 + n, name)
            request = {"action_id": "choose", "cards": [part.ref, root.ref]}
            self.reject(game, "D", request)
            self.reject(game, "A", {**request, "cards": [root.ref, root.ref]})
            game = self.replay(game, load=True)
            self.send(game, "A", **request)
            self.assertIsNone(self.resolve(game))
            self.assertEqual({root.object_id, part.object_id}, set(self._links(game, source)))
            self.assertTrue(all(self.live(game, card).zone == "exile" for card in (root, part)))
            if name == SWORD:
                self._equip(game, source, carrier)
            self.assertEqual((8, 3) if name == SWORD else (8, 9), self._stats(game, carrier))
            self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_replaced_exile_source_blink_and_wrong_incarnation(self):
        from quorune.replacement import ReplacementClass, ReplacementEffect
        from quorune.replacement.operations import SetField
        from quorune.semantic_runtime import zone_replacements

        for n, name in enumerate(PRINTED):
            game, source = self._game(607_360 + n, name)
            target = self.add(game.engine, "Grizzly Bears", seat="B")
            self._ready(game, source)
            redirect = ReplacementEffect(
                effect_id="linked-exile-to-hand", source_id="destination-witness", optional=False,
                event_kind="zone.change", replacement_class=ReplacementClass.OTHER,
                conditions={"destination": {"eq": "exile"}}, operations=(SetField("destination", "hand"),),
            )
            original = zone_replacements.collect_zone_change_replacement_effects

            def additional(host, **kwargs):
                return (*original(host, **kwargs), redirect)

            with patch.object(zone_replacements, "collect_zone_change_replacement_effects", side_effect=additional):
                self._settle(game, source, target)
                self.assertEqual("hand", self.live(game, target).zone)
                self.assertFalse(self._links(game, source))
                self.replay(game, load=True)

        game, source = self._game(607_362, INGESTER)
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        self._ready(game, source, W=1)
        self._enter(game, source)
        original = self._select(game, source, target)
        identity = original.context["source_logical_object_id"]
        self.cast_for(game, "A", blink, [source.ref])
        self.assertEqual("semantic.target", self.resolve(game).kind)
        self._select(game, source, target)
        self._answer(game, "decline")
        self.assertEqual(original.ref, game.state.stack[-1].ref)
        self._answer(game)
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(identity, self.live(game, source).logical_object_id)
        self.assertEqual({target.object_id}, set(self._links(game, source, identity=identity)))
        self.assertFalse(self._links(game, source))
        self.assertEqual((3, 3), self._stats(game, source))
        self.replay(game, load=True)

        game, source = self._game(607_363, SWORD)
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        remove = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"W": 1, "C": 1})
        self._ready(game, source)
        self._enter(game, source)
        item = self._select(game, source, target)
        self.cast_for(game, "B", remove, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.live(game, source).zone)
        self.assertEqual(item.ref, game.state.stack[-1].ref)
        self.assertIsNone(self.resolve(game))
        identity = item.context["source_logical_object_id"]
        self.assertEqual({target.object_id}, set(self._links(game, source, identity=identity)))
        self.assertFalse(self._links(game, source))
        self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_public_link_privacy_and_replay(self):
        for n, name in enumerate(PRINTED):
            game, source = self._game(607_370 + n, name)
            target = self.add(game.engine, "Grizzly Bears", seat="B")
            private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="private-link-card")
            carrier = self.add(game.engine, "Hill Giant") if name == SWORD else source
            self._ready(game, source, C=2)
            self._enter(game, source)
            self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
            game = self.replay(game, load=True)
            self._select(game, source, target)
            if name == INGESTER:
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertIsNone(game.packet("pilot:D", full=True)["decision"])
                game = self.replay(game, load=True)
                self._answer(game)
            self.assertIsNone(self.resolve(game))
            if name == SWORD:
                self._equip(game, source, carrier)
            card = self.live(game, target)
            self.assertEqual("exile", card.zone)
            self.assertEqual([target.ref], list(public_linked_exile_refs(
                self.live(game, source), game.state.cards, lambda obj: not obj.face_down,
            )))
            for principal in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                packet = json.dumps(game.packet(principal, full=True))
                self.assertNotIn(private.ref, packet)
                self.assertIn(card.ref, packet)
            concealed = self.replay(game, load=True)
            hidden = self.live(concealed, target)
            hidden.face_down = True
            hidden.known_to.clear()
            hidden.revealed_to.clear()
            self.assertFalse(tuple(public_linked_exile_refs(self.live(concealed, source), concealed.state.cards,
                                                          lambda obj: True)))
            self.assertFalse(linked.face_up_characteristic_links(
                concealed.state, self.live(concealed, source), self._descriptor(concealed, source)["binding_id"],
            ))
            self.assertEqual((3, 3), self._stats(concealed, carrier))
            if name == SWORD:
                self.assertTrue(self._menace(concealed, carrier))
            self.assertEqual((5, 3) if name == SWORD else (5, 5), self._stats(game, carrier))
            self.replay(game, load=True)

        game, source = self._game(607_372, INGESTER)
        target = game.state.cards[game.state.players["B"].zones["command"][0]]
        game.engine.move_card(target.object_id, "battlefield", controller="B", log=False, semantic_events=False)
        self._ready(game, source)
        self._enter(game, source)
        self._select(game, source, target)
        self._answer(game)
        pending = self.resolve(game)
        self.assertEqual(("state.commander_zone", ["B"]), (pending.kind, list(pending.actors)))
        self.assertEqual({target.object_id}, set(self._links(game, source)))
        self.assertEqual((5, 5), self._stats(game, source))
        game = self.replay(game, load=True)
        request = {"action_id": "command", "choice": "command"}
        self.reject(game, "A", request)
        self.send(game, "B", **request)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("command", self.live(game, target).zone)
        self.assertFalse(self._links(game, source))
        self.assertEqual((3, 3), self._stats(game, source))
        self.replay(game, load=True)

    def _reject_descriptor(self, program):
        with self.assertRaises(ValueError):
            linked.modifier_requirements(program)
        result = bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(result["strict"], result)
        self.assertTrue(any("runtime_linked_modifier:invalid:" in blocker for blocker in result["blockers"]))

    def _malformed_pair(self, group, entry, reader, scope):
        from quorune.linked_exile_return_model import ExiledObjectIdentity

        handler = reader.handlers[0]
        pair = handler["binding_id"]
        other = SELF_STATS if scope == EQUIPPED_POWER else EQUIPPED_POWER
        wrong = modifier_pair("foreign", reader.provenance["face_id"], scope)
        self.assertNotEqual(pair, wrong)
        for missing in (entry, reader):
            with self.assertRaises(ValueError):
                linked.validate_modifier_pair(tuple(p for p in group if p is not missing))
        forged_entry = replace(entry, effects=[linked.modifier_entry_effect(wrong, scope)])
        forged_reader = deepcopy(reader)
        forged_reader.handlers[0]["binding_id"] = wrong
        with self.assertRaises(ValueError):
            linked.validate_modifier_pair(tuple(forged_entry if p is entry else forged_reader if p is reader else p
                                                for p in group))
        for change in ({"binding_id": wrong}, {"scope": other}, {"schema_version": True}, {"targets": []}):
            mutant = deepcopy(reader)
            mutant.handlers[0].update(change)
            self._reject_descriptor(mutant)
        for replacement in (forged_entry, replace(entry, effects=[]),
                            replace(entry, target_schema=linked.modifier_target(other))):
            self._reject_descriptor(replacement)
        for p in (reader, entry):
            mismatch = replace(p, provenance={**p.provenance, "face_id": "back"})
            self._reject_descriptor(mismatch)
            deps = sorted(set(p.capability_dependencies) - {MODIFIER_CAPABILITY})
            absent = replace(p, capability_dependencies=deps,
                             capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
            check = bind_semantic_program_runtime(absent, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(check["strict"])
            self.assertIn(f"capability:undeclared_runtime_dependency:{MODIFIER_CAPABILITY}", check["blockers"])
        from quorune.semantic_choices.defaults import default_semantic_choice_registry
        from quorune.semantic_runtime import default_semantic_handler_registry

        choices = default_semantic_choice_registry()
        needed = ["composition_departure_order"]
        if scope == SELF_STATS:
            needed.append("offer_optional_effect")
        for operation in needed:
            remaining = {key: value for key, value in choices._by_operation.items() if key != operation}
            self.assertEqual(len(choices._by_operation) - 1, len(remaining))
            with patch.object(choices, "_by_operation", remaining):
                self.assertFalse(bind_semantic_program_runtime(
                    entry, capability_registry=self.registry, profile=PROFILE,
                )["strict"])
        movement = default_semantic_handler_registry()
        describe_move = movement.describe
        with patch.object(movement, "describe", side_effect=lambda op: None if op == "linked_exile_return"
                          else describe_move(op)):
            with self.assertRaisesRegex(ValueError, "Missing linked exile movement owner"):
                linked.modifier_requirements(entry)
        self.assertTrue(bind_semantic_program_runtime(entry, capability_registry=self.registry, profile=PROFILE)["strict"])
        registry = default_continuous_effect_component_registry()
        self.assertEqual(MODIFIER_HANDLER, registry.describe(MODIFIER_HANDLER)["handler_id"])
        describe = registry.describe
        with patch.object(registry, "describe", side_effect=lambda key: None if key == MODIFIER_HANDLER else describe(key)):
            with self.assertRaisesRegex(ValueError, "Missing linked exile modifier owner"):
                linked.modifier_requirements(reader)
        self.assertIn(MODIFIER_CAPABILITY, linked.modifier_requirements(reader))
        context = ContinuousEffectSourceContext(
            source_object_id="source", source_ref="public-source", source_controller="A",
            source_timestamp=3, component_id=reader.key, source_logical_object_id="source@1",
            attached_object=ContinuousObjectIdentity("recipient", "recipient@1") if scope == EQUIPPED_POWER else None,
            linked_characteristic_cards=(ExiledObjectIdentity("other", "card", "other@1"),),
        )
        effects = LinkedExileModifierHandler().lower(handler, context)
        stat = effects[-1]
        self.assertEqual((Layer.POWER_TOUGHNESS, "7c", MODIFIER_OPERATION),
                         (stat.layer, stat.sublayer, stat.operations[0].op))
        with self.assertRaises(ContinuousEffectError):
            replace(stat, sublayer="7b")
        with self.assertRaises(ContinuousEffectError):
            ContinuousOperation(MODIFIER_OPERATION, {"scope": scope, "objects": []})
        if scope == EQUIPPED_POWER:
            self.assertEqual(("6", "Menace"), (effects[0].sublayer, effects[0].operations[0].value))
            carrier = next(p for p in group if p.event == "activate")
            wrong_price = deepcopy(carrier)
            wrong_price.handlers[0]["ability"]["cost_text"] = "{0}"
            with self.assertRaises(ValueError):
                linked.validate_modifier_pair(tuple(wrong_price if p is carrier else p for p in group))

    @_capability_validation_snapshot()
    def test_wrong_pair_or_scope_rejected_without_mutation(self):
        for name in PRINTED:
            record, group, entry, reader = self._registered(name)
            self._malformed_pair(group, entry, reader, PRINTED[name][3])
            for before, after in (("target nontoken creature", "target creature"),
                                  ("exile up to one", "exile up to two"), ("Equip {2}", "Equip {3}"),
                                  ("+X/+Y", "+X/+X"), ("+X/+0", "+X/+1")):
                if before not in record.oracle_text:
                    continue
                altered = replace(record, oracle_text=record.oracle_text.replace(before, after))
                result = compile_oracle_card(altered, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", result.status)
                self.assertFalse(any(n.template_id in (ENTRY_TEMPLATE, STATIC_TEMPLATE) for n in result.faces[0].nodes))

        game, source, root, part, _ = self._merged(607_380, INGESTER)
        decision = game.state.pending_decision
        saved = deepcopy(decision.continuation)
        command = {"action_id": "choose", "cards": [part.ref, root.ref]}
        for change in ({"pay": "auto"}, {"cost": {"text": "{1}"}}, {"phase": "return"},
                       {"binding_id": "ability-exile:" + "0" * 24}, {"cards": [source.ref]}):
            with self.subTest(changed_child=change):
                game.state.pending_decision.continuation["effect"]["original_effect"].update(change)
                self.reject(game, "A", command)
                self.assertFalse(self._links(game, source))
                self.assertIsNotNone(self.live(game, root).permanent_composition)
                game.state.pending_decision.continuation = deepcopy(saved)
        for field in ("actor", "source", "target", "frame"):
            with self.subTest(identity=field):
                branch = self.replay(game, load=True)
                item = branch.state.stack[-1]
                if field == "actor":
                    item.controller = "D"
                elif field == "source":
                    item.context["source_logical_object_id"] += "-new"
                elif field == "target":
                    item.context["target_snapshots"][root.ref]["zone_change_counter"] += 1
                else:
                    branch.state.pending_decision.continuation["semantic_frame"]["instruction_pointer"] = 0
                self.reject(branch, "A", command)
                self.assertFalse(self._links(branch, source))
                self.assertIsNotNone(self.live(branch, root).permanent_composition)
        self.send(game, "A", **command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({part.object_id, root.object_id}, set(self._links(game, source)))
        self.assertEqual((8, 9), self._stats(game, source))
        self.replay(game, load=True)
