"""Rulings 52412–52416 and CR 701.12h through a generated battlefield trigger."""

from dataclasses import replace
import hashlib
import json
import unittest
from unittest.mock import patch

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
import scenario_protocol_fixture as scenario

from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import (
    ContinuousEffect, ContinuousEffectDuration, ContinuousEffectError,
    ContinuousObjectIdentity, Layer, TextTransfer,
)
from quorune.continuous_effect_state import active_resolution_effects
from quorune.continuous_effects import CharacteristicState, project_text_transfer
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import text_box_exchange as exchange
from quorune.rules.capabilities import load_default_capability_registry
from quorune.text_box_exchange_model import (
    CapturedTextBox, DEPENDENCIES, SET_TEXT, apply_captured_text_box,
    exchange_instruction, target_schema, validate_instruction,
)


SOURCE = "Exchange of Words"
OID = "a55ef412-257b-4ecd-9440-4545521be938"
TEXT = ("When this enchantment enters, choose two target creatures. For as long as this enchantment "
        "remains on the battlefield, exchange the text boxes of those creatures.")
RULINGS = {
    52412: "7ec1cb8053f1ccbda7347a4809aaab22f9ef89f2aa49e65d13b97559f3727a19",
    52413: "d248fe1ddcf5362db37fc0061ecefb8c00bd81428c11f98205a398a89ebd870f",
    52414: "20c089b3d0fcd39afc74da98f607a8011c309057f81c158a9a431257077bd85e",
    52415: "f0950e102daa99a0893240042f20039dbddd20889e424a377cdc95b4927e0c00",
    52416: "f69e8dc3fdd1398931e39bf2d496f4ba7ba7d9ac16697255a94efeaf75130220",
}
BEAR, FLYER = "Grizzly Bears", "Wind Drake"
SPIDER_TEXT = "Reach (This creature can block creatures with flying.)"


def identity(card):
    return ContinuousObjectIdentity(card.object_id, card.logical_object_id)


def current(game, card):
    return game.state.cards[card.object_id]


def data(game, card):
    return game.engine._effective_card_data(current(game, card))


def boxes(game):
    return tuple(e for e in game.state.continuous_effects if isinstance(e, ContinuousEffect)
                 and any(op.op == SET_TEXT for op in e.operations))


class ExchangeOfWordsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.record = cls.db.by_oracle_id(OID)
        name = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Text exchange", [
            DeckEntry(name, 1, "commander"), DeckEntry("Plains", 30),
        ], [name])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def scene(self, left=BEAR, right=FLYER, *, seats=("A", "B"), zone="hand", seed=70112080):
        game = self.session(seed)
        source = self.add(game.engine, SOURCE, zone=zone)
        first = self.add(game.engine, left, ref="first", seat=seats[0]) if left else None
        second = self.add(game.engine, right, ref="second", seat=seats[1]) if right else None
        for creature in (first, second):
            if creature is not None:
                creature.acquired_control_turn_count = -1
        return game, source, first, second

    def hand(self, game, name, ref=None):
        return self.add(game.engine, name, ref=ref, zone="hand")

    def start(self, game, source):
        scenario.prepare_checkpoint(self, game, source, mana={"C": 12, "U": 10, "W": 8, "R": 4, "G": 4})

    def enter(self, game, source):
        self.cast(game, "A", source)
        self.assertEqual("spell", game.state.stack[-1].kind)
        self.resolve_top(game)
        self.assertEqual("battlefield", current(game, source).zone)

    def announce(self, game, source, a, b):
        self.start(game, source)
        self.enter(game, source)
        self.target(game, "A", [a.ref, b.ref])

    def exchange(self, game, source, a, b):
        self.announce(game, source, a, b)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(boxes(game)))

    def respond(self, game, spell, *targets):
        self.cast(game, "A", spell, [card.ref for card in targets])
        self.resolve_top(game)

    def check_text(self, game, card, expected):
        self.assertEqual(expected, data(game, card)["oracle_text"])

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def actions(self, game, seat, card):
        self.priority(game, seat)
        rows = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return [r["id"] for r in rows if r["id"].startswith("activate:" + card.ref + ":")]

    def activate(self, game, card, target, seat="A"):
        action, = self.actions(game, seat, card)
        command = {"action_id": action, "targets": [target], "pay": "auto"}
        self.reject(game, "D", command)
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        self.assertTrue(current(game, card).tapped)
        return game.state.stack[-1]

    def copy_trigger(self, game, copier, a, b):
        original = game.state.stack[-1]
        self.assertEqual("triggered_ability", original.kind)
        announced = tuple(original.targets)
        self.activate(game, copier, original.ref)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [a.ref, b.ref]})
        clone = game.state.stack[-1]
        # Only spells change kind on copying. Ability copies keep the
        # source trigger kind and point back to the copied stack reference.
        self.assertEqual(original.kind, clone.kind)
        self.assertEqual(original.ref, clone.context["copied_from_stack"])
        self.assertNotEqual(original.ref, clone.ref)
        self.assertNotEqual(original.stack_id, clone.stack_id)
        self.assertEqual((original.source_object_id, original.semantic_key, "A"),
                         (clone.source_object_id, clone.semantic_key, clone.controller))
        self.assertEqual((a.ref, b.ref), tuple(clone.targets))
        self.assertEqual({a.ref, b.ref}, set(clone.context["target_snapshots"]))
        for card in (a, b):
            snapshot = clone.context["target_snapshots"][card.ref]
            self.assertEqual((card.object_id, card.zone_change_counter),
                             (snapshot["object_id"], snapshot["zone_change_counter"]))
        retained, = (item for item in game.state.stack if item.ref == original.ref)
        self.assertEqual((original.stack_id, announced), (retained.stack_id, tuple(retained.targets)))
        self.assertNotIn("copied_from_stack", retained.context)
        self.assertEqual(original.context["source_logical_object_id"], clone.context["source_logical_object_id"])
        return original, clone

    def test_textbox_printed_face_and_rulings(self):
        r = self.record
        self.assertEqual((SOURCE, "{1}{U}{U}", "Enchantment", ("U",), "normal", (), TEXT),
                         (r.name, r.mana_cost, r.type_line, tuple(r.colors), r.layout, tuple(r.faces), r.oracle_text))
        self.assertEqual(sorted(RULINGS.values()), sorted(
            hashlib.sha256(row.comment.encode()).hexdigest() for row in self.db.rulings(r)
            if row.source == "wotc" and row.published_at == "2022-10-07" and row.oracle_id == OID
        ))

    def test_textbox_closed_lowering_and_binding(self):
        result = compile_oracle_card(self.record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = result.faces[0].nodes
        self.assertEqual(("front:n1", 0, len(TEXT), TEXT, "permanent.enter.self", "battlefield"),
                         (node.node_id, node.span.start, node.span.end, node.text, node.event, node.active_zone))
        self.assertEqual((exchange_instruction(),), node.effects)
        self.assertEqual(target_schema(), node.target_schema)
        self.assertTrue(set(DEPENDENCIES) <= set(node.capability_closure))
        game, source, *_ = self.scene()
        self.assert_closed(game, source)
        program, = game.engine.semantics.programs_for_oracle(OID, active_zone="battlefield")
        self.assertTrue(exchange.is_closed(program))
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))

    def test_textbox_neighboring_grammar_refused(self):
        for record in (replace(self.record, type_line="Artifact"), *(
            replace(self.record, oracle_text=line) for line in (
                TEXT.replace("two", "three"), TEXT.replace("creatures", "permanents"),
                TEXT.replace("enters", "leaves"), TEXT + " Draw a card.",
                TEXT.replace("remains on the battlefield", "remains tapped"),
            )
        )):
            with self.subTest(record=record.oracle_text):
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)

    def test_textbox_withdrawal_and_missing_registry(self):
        bare = compile_oracle_card(self.record, capability_registry=None, capability_profile="commander_review")
        self.assertNotEqual("exact", bare.status)
        for dependency in DEPENDENCIES:
            with self.subTest(dependency=dependency):
                # Removing shared graph nodes also leaves unrelated aggregate
                # declarations dangling. Block one prerequisite in place.
                self.assert_shared_capability_required(OID, dependency)

    def test_textbox_malformed_mask_version_and_owner(self):
        a, b, c = [ContinuousObjectIdentity(k, k + "@1") for k in "abc"]
        box = CapturedTextBox(a, b, c, "", "", True, (), (), ())
        for delta in ({"schema_version": True}, {"mode": "full_text"}, {"recipient": c.to_dict()},
                      {"owner": "A"}, {"text": 1}, {"abilities": "Haste"}):
            with self.subTest(delta=delta), self.assertRaises(ContinuousEffectError):
                CapturedTextBox.from_dict({**box.to_dict(), **delta})
        for delta in ({"left": "$target.1"}, {"mode": "full_text"}, {"schema_version": True},
                      {"duration": "until_end_of_turn"}, {"controller": "B"}):
            with self.assertRaises(ValueError):
                validate_instruction({**exchange_instruction(), **delta})

        from quorune.semantic_choices.context import ChoiceStackView, SemanticChoiceContext, SnapshotSemanticChoiceQuery
        from quorune.semantic_choices.text_box_exchange import HANDLERS
        from quorune.semantic_choices.model import SemanticChoiceError

        snapshots = {name: {"object_id": name, "zone_change_counter": index}
                     for index, name in enumerate(("one", "two"))}
        item = ChoiceStackView("stack", "A", "exchange", "ability", ("one", "two"), (),
                               target_snapshots=snapshots, kind="triggered_ability")
        query = SnapshotSemanticChoiceQuery(seat_order=("A", "B"), active_order=("A", "B"), stack_rows=(item,))
        context = SemanticChoiceContext("A", "stack", "A", "exchange", "source", None, "ability", 1,
                                        query, "source@2", "source")
        resolved = {**exchange_instruction(), "left": "one", "right": "two"}
        handler, = HANDLERS
        from quorune.replacement.immutable import thaw_value
        from quorune.semantic_runtime.domain_intent import DomainEffectIntent
        from quorune.text_box_exchange_model import OPERATION, TextBoxExchangeIntent

        commit, = handler.prepare(resolved, context).preparation_intents
        self.assertIs(type(commit), DomainEffectIntent)
        self.assertEqual(("A", OPERATION), (commit.actor, commit.operation))
        payload = thaw_value(commit.effect)
        bound = TextBoxExchangeIntent.from_commit(payload, actor=commit.actor, operation=commit.operation)
        self.assertEqual(payload, bound.commit_payload())
        self.assertEqual(("one@0", "two@1"), tuple(key.logical_object_id for key in bound.recipients))
        self.assertEqual("source@2", bound.source.logical_object_id)
        for changed in ({"left": "two"}, {"right": "elsewhere"}, {"left": "two", "right": "one"}):
            with self.assertRaises(SemanticChoiceError):
                handler.prepare({**resolved, **changed}, context)
        with self.assertRaises(SemanticChoiceError):
            handler.prepare(resolved, replace(context, actor="B"))

    def test_textbox_domain_commit_requires_bound_resolving_pair(self):
        from quorune.effect_runtime import dispatch_effect
        from quorune.errors import GameRuleError
        from quorune.semantic_runtime.effect_handlers import DOMAIN_EFFECT_HANDLERS
        from quorune.text_box_exchange_model import OPERATION, TextBoxExchangeIntent

        self.assertNotIn(OPERATION, {handler.operation for handler in DOMAIN_EFFECT_HANDLERS})
        game, source, a, b = self.scene()
        self.announce(game, source, a, b)
        stack = game.state.stack[-1]
        bound = TextBoxExchangeIntent(
            "A", stack.ref, stack.semantic_key, identity(current(game, source)),
            (identity(a), identity(b)), (a.ref, b.ref),
        )
        payload = bound.commit_payload()
        before = authoritative_state_hash(game.state)
        for invalid in (
            exchange_instruction(), {**payload, "schema_version": True},
            {**payload, "timestamp": 1}, {**payload, "duration": "until_end_of_turn"},
            {**payload, "binding": {**payload["binding"], "actor": "B"}},
            {**payload, "binding": {**payload["binding"], "recipients": []}},
        ):
            with self.assertRaises(ValueError):
                TextBoxExchangeIntent.from_commit(invalid, actor="A", operation=OPERATION)
            with self.assertRaises(GameRuleError):
                dispatch_effect(game.engine, invalid, actor="A", operation=OPERATION, reason="invalid binding")
        with self.assertRaises(GameRuleError):
            dispatch_effect(game.engine, payload, actor="A", operation=OPERATION, reason="not resolving")
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertIsNone(self.resolve(game))
        first, second = boxes(game)
        self.assertEqual(first.timestamp, second.timestamp)
        self.check_text(game, a, "Flying")
        self.check_text(game, b, "")

    def test_textbox_ordinary_exchange_versus_full_text(self):
        a, b = [ContinuousObjectIdentity(k, k + "@1") for k in "ab"]
        views = {a: CharacteristicState("First", text="Flying", power=1),
                 b: CharacteristicState("Second", text="", power=2)}
        swapped = exchange.apply_text_box_exchange(views, a, b)
        copied = project_text_transfer(views, a, b, TextTransfer.FULL_TEXT)
        self.assertEqual(("First", 1, "", "Flying"), (swapped[a].name, swapped[a].power, swapped[a].text, swapped[b].text))
        self.assertEqual(("Second", 2, ""), (copied[a].name, copied[a].power, copied[a].text))
        self.assertNotIn(b, copied)
        self.assertFalse(exchange.apply_text_box_exchange({a: views[a]}, a, b))

    def test_textbox_nontext_sticker_boundary(self):
        keys = [ContinuousObjectIdentity(k, k + "@1") for k in "abc"]
        raw = CapturedTextBox(*keys, "Flying", "Flying", False, ("Flying",), (), ()).to_dict()
        for field in ("ability_stickers", "granted_ability_fragments", "temporary_keywords", "watermark", "flavor_text"):
            with self.assertRaises(ContinuousEffectError):
                CapturedTextBox.from_dict({**raw, field: ["Vigilance"]})
        receiver = CharacteristicState("Recipient", copiable_values={"text": "Haste"}, power=4)
        apply_captured_text_box(receiver, raw)
        self.assertEqual((["Flying"], 4, "Haste"), (receiver.abilities, receiver.power, receiver.copiable_values["text"]))

    def test_textbox_cast_pay_counter_and_entry(self):
        game, source, a, b = self.scene()
        counter = self.hand(game, "Counterspell")
        self.start(game, source)
        self.cast(game, "A", source)
        self.assertEqual(["spell"], [item.kind for item in game.state.stack])
        self.assertLessEqual(game.state.players["A"].mana_pool["U"], 8)
        self.respond(game, counter, game.state.stack[-1])
        self.assertEqual("graveyard", current(game, source).zone)
        self.assertFalse(game.state.stack)
        self.assertFalse(boxes(game))
        self.replay(game)

    def test_textbox_zero_one_and_two_legal_targets(self):
        for count in range(3):
            with self.subTest(count=count):
                game, source, a, b = self.scene(BEAR if count else None, FLYER if count == 2 else None)
                self.start(game, source)
                self.enter(game, source)
                if count < 2:
                    self.assertIsNone(self.resolve(game))
                    self.assertFalse(game.state.stack)
                    self.assertFalse(boxes(game))
                    continue
                self.assertEqual("semantic.target", game.state.pending_decision.kind)
                for refs in ([], [a.ref], [a.ref, a.ref], [a.ref, source.ref], [a.ref, b.ref, source.ref]):
                    self.reject(game, "A", {"action_id": "choose", "targets": refs})
                self.target(game, "A", [a.ref, b.ref])
                self.assertEqual([a.ref, b.ref], list(game.state.stack[-1].targets))

    def test_textbox_current_creature_type_and_count(self):
        game, source, a, b = self.scene()
        land = self.add(game.engine, "Island")
        hidden = self.hand(game, "Memnite")
        self.start(game, source)
        self.enter(game, source)
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual(2, schema["count"])
        self.assertEqual({a.ref, b.ref}, set(schema["legal_refs"]))
        for invalid in (land.ref, hidden.ref, "absent", "A"):
            self.reject(game, "A", {"action_id": "choose", "targets": [a.ref, invalid]})

    def test_textbox_mixed_controllers_tokens_and_names(self):
        game, source, a, b = self.scene(FLYER, FLYER, seats=("B", "C"))
        token_spell = self.hand(game, "Raise the Alarm")
        self.start(game, source)
        self.respond(game, token_spell)
        tokens = [row for row in game.state.cards.values() if row.zone == "battlefield" and row.is_token]
        self.assertEqual(2, len(tokens))
        self.enter(game, source)
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual({a.ref, b.ref, *(t.ref for t in tokens)}, set(schema["legal_refs"]))
        self.target(game, "A", [tokens[0].ref, b.ref])
        self.assertIsNone(self.resolve(game))
        self.check_text(game, tokens[0], "Flying")
        self.check_text(game, b, "")
        self.check_text(game, a, "Flying")

    def test_textbox_protection_hexproof_and_phasing(self):
        game, source, a, b = self.scene("Slippery Bogle", "Invisible Stalker")
        protected = self.add(game.engine, "Scryb Ranger", seat="B")
        other = self.add(game.engine, BEAR)
        phased = self.add(game.engine, "Memnite")
        phased.phased_out = True
        self.start(game, source)
        self.enter(game, source)
        schema = game.packet("pilot:A", full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual({a.ref, other.ref}, set(schema["legal_refs"]))
        for invalid in (protected, phased, b):
            self.reject(game, "A", {"action_id": "choose", "targets": [a.ref, invalid.ref]})

    def test_textbox_pending_choice_save_load_and_replay(self):
        game, source, a, b = self.scene()
        self.start(game, source)
        self.enter(game, source)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        self.target(game, "A", [a.ref, b.ref])
        self.assertEqual("priority", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.check_text(game, a, "Flying")
        self.replay(game)

    def test_textbox_one_illegal_versus_both_illegal(self):
        for both in (False, True):
            game, source, a, b = self.scene()
            bounce = [self.hand(game, "Unsummon", f"bounce-{n}") for n in range(1 + both)]
            self.announce(game, source, a, b)
            for card, target in zip(bounce, (a, b)):
                self.respond(game, card, target)
            self.assertIsNone(self.resolve(game))
            self.assertFalse(boxes(game))
            self.assertEqual(1 + both, sum(e.code == "target.illegal" for e in game.state.events))
            if not both:
                self.check_text(game, b, "Flying")
            self.replay(game)

    def test_textbox_blink_type_loss_and_protection(self):
        game, source, a, b = self.scene()
        blink = self.hand(game, "Cloudshift")
        old = identity(a)
        self.announce(game, source, a, b)
        self.respond(game, blink, a)
        self.assertNotEqual(old, identity(current(game, a)))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(boxes(game))
        self.check_text(game, b, "Flying")
        self.replay(game)

    def test_textbox_source_absent_or_blinked_before_resolution(self):
        game, source, a, b = self.scene()
        remove = self.hand(game, "Disenchant")
        self.announce(game, source, a, b)
        old = identity(current(game, source))
        self.respond(game, remove, source)
        self.assertNotEqual(old, identity(current(game, source)))
        self.assertIsNone(self.resolve(game))
        self.assertFalse(boxes(game))
        self.check_text(game, a, "")
        self.replay(game)

    def test_textbox_retarget_or_counter_and_control_change(self):
        game, source, a, b = self.scene()
        counter = self.hand(game, "Stifle")
        self.announce(game, source, a, b)
        self.respond(game, counter, game.state.stack[-1])
        self.assertFalse(game.state.stack)
        self.assertFalse(boxes(game))
        self.assertEqual("battlefield", current(game, source).zone)
        self.replay(game)

    def test_textbox_symmetric_boxes_and_empty_text(self):
        for left, right, first, second in ((BEAR, FLYER, "Flying", ""), (FLYER, BEAR, "", "Flying"),
                                            (BEAR, BEAR, "", ""), (FLYER, FLYER, "Flying", "Flying")):
            with self.subTest(left=left, right=right):
                game, source, a, b = self.scene(left, right)
                self.exchange(game, source, a, b)
                self.check_text(game, a, first)
                self.check_text(game, b, second)
                self.assertEqual({"Flying"} if first else set(), set(data(game, a)["keywords"]))

    def test_textbox_preserve_nontext_identity_and_state(self):
        game, source, a, b = self.scene(BEAR, "Serra Angel")
        a.marked_damage = 1
        a.counters["+1/+1"] = 1
        b.tapped = True
        fields = ("name", "mana_cost", "colors", "type_line", "power", "toughness")
        def snapshot(card):
            values = data(game, card)
            obj = current(game, card)
            return (identity(obj), obj.owner, obj.controller, obj.tapped, obj.marked_damage,
                    dict(obj.counters), tuple(values[k] for k in fields))
        before = [snapshot(a), snapshot(b)]
        self.exchange(game, source, a, b)
        self.assertEqual(before, [snapshot(a), snapshot(b)])
        self.assertEqual({"Flying", "Vigilance"}, set(data(game, a)["keywords"]))

    def test_textbox_survivor_after_either_partner_leaves(self):
        for left in (True, False):
            game, source, a, b = self.scene("Giant Spider", FLYER)
            bounce = self.hand(game, "Unsummon")
            self.exchange(game, source, a, b)
            departed, remaining, expected = (a, b, SPIDER_TEXT) if left else (b, a, "Flying")
            self.respond(game, bounce, departed)
            self.assertEqual("hand", current(game, departed).zone)
            self.check_text(game, remaining, expected)
            effect, = boxes(game)
            self.assertEqual((identity(remaining),), effect.locked_objects)
            self.assertEqual(identity(current(game, source)), effect.duration_source)
            self.replay(game, load=True)

        game, source, a, b = self.scene("Giant Spider", FLYER, seats=("A", "A"))
        blink = self.hand(game, "Cloudshift")
        self.exchange(game, source, a, b)
        original = identity(current(game, b))
        self.respond(game, blink, b)
        self.assertNotEqual(original, identity(current(game, b)))
        self.check_text(game, b, "Flying")
        self.check_text(game, a, "Flying")
        self.assertEqual(1, len(boxes(game)))
        self.replay(game)

    def test_textbox_active_survivor_and_expiry_replay(self):
        game, source, a, b = self.scene()
        bounce = self.hand(game, "Unsummon")
        destroy = self.hand(game, "Disenchant")
        self.exchange(game, source, a, b)
        game = self.replay(game, load=True)
        self.respond(game, bounce, b)
        game = self.replay(game, load=True)
        self.check_text(game, a, "Flying")
        self.respond(game, destroy, source)
        game = self.replay(game, load=True)
        self.assertFalse(boxes(game))
        self.check_text(game, a, "")

    def test_textbox_source_departure_and_new_incarnation(self):
        game, source, a, b = self.scene()
        bounce = self.hand(game, "Boomerang")
        self.exchange(game, source, a, b)
        old = identity(current(game, source))
        self.respond(game, bounce, source)
        self.assertFalse(boxes(game))
        self.enter(game, current(game, source))
        self.assertNotEqual(old, identity(current(game, source)))
        self.check_text(game, a, "")
        self.target(game, "A", [a.ref, b.ref])
        self.resolve(game)
        self.assertTrue(boxes(game))
        self.assertNotIn(old, {e.duration_source for e in boxes(game)})
        self.replay(game)

    def test_textbox_source_loses_text_and_changes_control(self):
        game, source, a, b = self.scene()
        self.exchange(game, source, a, b)
        obj = current(game, source)
        obj.controller = "C"
        obj.annotations["copy_overrides"] = dict(game.engine._copyable_characteristics(current(game, a)))
        self.assertEqual("", data(game, obj)["oracle_text"])
        self.check_text(game, a, "Flying")
        self.assertEqual(2, len(boxes(game)))

    def test_textbox_turn_boundary_and_phasing(self):
        game, source, a, b = self.scene()
        self.exchange(game, source, a, b)
        self.until(game, lambda g: g.state.active_player == "B")
        self.check_text(game, a, "Flying")
        current(game, source).phased_out = True
        self.check_text(game, a, "Flying")
        current(game, source).phased_out = False
        self.check_text(game, b, "")
        self.assertEqual(2, len(boxes(game)))

    def test_textbox_independent_sources_and_timestamps(self):
        game, source, a, b = self.scene()
        c = self.add(game.engine, "Giant Spider")
        d = self.add(game.engine, "Memnite")
        other = self.hand(game, SOURCE, "second-source")
        destroy = self.hand(game, "Disenchant")
        self.exchange(game, source, a, b)
        self.enter(game, other)
        self.target(game, "A", [c.ref, d.ref])
        self.assertIsNone(self.resolve(game))
        x, y, z, w = boxes(game)
        self.assertEqual(4, len({effect.effect_id for effect in boxes(game)}))
        self.assertEqual((x.timestamp, z.timestamp), (y.timestamp, w.timestamp))
        self.assertLess(x.timestamp, z.timestamp)
        self.respond(game, destroy, source)
        self.assertEqual((z, w), boxes(game))
        self.check_text(game, a, "")
        self.check_text(game, d, SPIDER_TEXT)
        self.replay(game)

    def test_textbox_chained_exchanges_and_expiry_order(self):
        for earlier in (False, True):
            game, source, a, b = self.scene("Giant Spider", FLYER)
            c = self.add(game.engine, BEAR)
            other = self.hand(game, SOURCE, "second-source")
            destroy = self.hand(game, "Disenchant")
            self.exchange(game, source, a, b)
            self.enter(game, other)
            self.target(game, "A", [b.ref, c.ref])
            self.assertIsNone(self.resolve(game))
            self.check_text(game, a, "Flying")
            self.check_text(game, b, "")
            self.check_text(game, c, SPIDER_TEXT)
            self.respond(game, destroy, source if earlier else other)
            self.check_text(game, a, SPIDER_TEXT if earlier else "Flying")
            self.check_text(game, b, "" if earlier else SPIDER_TEXT)
            self.check_text(game, c, SPIDER_TEXT if earlier else "")
            self.replay(game)

    def test_textbox_trigger_stack_and_copy_identity(self):
        game, source, a, b = self.scene()
        copier = self.add(game.engine, "Strionic Resonator")
        counter = self.hand(game, "Stifle")
        self.announce(game, source, a, b)
        original, clone = self.copy_trigger(game, copier, a, b)
        self.respond(game, counter, clone)
        self.assertEqual(original.ref, game.state.stack[-1].ref)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(boxes(game)))
        self.check_text(game, a, "Flying")
        self.replay(game)

    def test_textbox_copied_trigger_retained_and_changed_targets(self):
        for changed in (False, True):
            game, source, a, b = self.scene()
            c = self.add(game.engine, "Giant Spider")
            copier = self.add(game.engine, "Strionic Resonator")
            self.announce(game, source, a, b)
            original, clone = self.copy_trigger(game, copier, a, c if changed else b)
            self.resolve_top(game)
            self.assertEqual(original.ref, game.state.stack[-1].ref)
            self.check_text(game, a, SPIDER_TEXT if changed else "Flying")
            self.assertIsNone(self.resolve(game))
            self.check_text(game, a, "Flying" if changed else "")
            self.check_text(game, b, SPIDER_TEXT if changed else "Flying")
            self.assertEqual(4, len({e.effect_id for e in boxes(game)}))
            self.replay(game)

    def test_textbox_copied_trigger_intervening_source_exit(self):
        game, source, a, b = self.scene()
        copier = self.add(game.engine, "Strionic Resonator")
        destroy = self.hand(game, "Disenchant")
        self.announce(game, source, a, b)
        self.copy_trigger(game, copier, a, b)
        self.resolve_top(game)
        self.check_text(game, a, "Flying")
        self.respond(game, destroy, source)
        self.check_text(game, a, "")
        self.assertIsNone(self.resolve(game))
        self.assertFalse(boxes(game))
        self.replay(game)

    def test_textbox_grant_before_and_after_exchange(self):
        for before in (True, False):
            game, source, a, b = self.scene(BEAR, "Giant Spider")
            grant = self.hand(game, "Jump")
            self.start(game, source)
            if before:
                self.respond(game, grant, a)
            self.enter(game, source)
            self.target(game, "A", [a.ref, b.ref])
            self.assertIsNone(self.resolve(game))
            if not before:
                self.respond(game, grant, a)
            self.assertEqual({"Flying", "Reach"}, set(data(game, a)["keywords"]))
            self.assertFalse(data(game, b)["keywords"])
            self.replay(game)

    def test_textbox_loss_and_keyword_counter_layer_six(self):
        game, source, a, b = self.scene()
        a.counters["vigilance"] = 1
        a.keyword_counter_timestamps["vigilance"] = game.engine._next_zone_timestamp()
        loss = self.hand(game, "Humble")
        self.exchange(game, source, a, b)
        self.assertEqual({"Flying", "Vigilance"}, set(data(game, a)["keywords"]))
        self.assertFalse(data(game, b)["keywords"])
        self.respond(game, loss, a)
        self.assertFalse(data(game, a)["keywords"])
        self.until(game, lambda g: g.state.active_player == "B")
        self.assertEqual({"Flying", "Vigilance"}, set(data(game, a)["keywords"]))

    def test_textbox_activation_rebind_cost_and_priority(self):
        game, source, a, b = self.scene(BEAR, "Prodigal Sorcerer")
        self.exchange(game, source, a, b)
        stack = self.activate(game, a, "C")
        self.assertEqual((a.object_id, "A"), (stack.source_object_id, stack.controller))
        self.assertFalse(current(game, b).tapped)
        self.assertFalse(self.actions(game, "B", b))
        before = game.state.players["C"].life
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - 1, game.state.players["C"].life)
        self.replay(game)

    def test_textbox_summoning_sickness_and_stale_activation(self):
        game, source, a, b = self.scene(BEAR, "Prodigal Sorcerer", seats=("A", "A"))
        a.acquired_control_turn_count = game.state.players["A"].turns_begun
        self.start(game, source)
        previous, = self.actions(game, "A", b)
        self.enter(game, source)
        self.target(game, "A", [a.ref, b.ref])
        self.assertIsNone(self.resolve(game))
        self.reject(game, "A", {"action_id": previous, "targets": ["D"], "pay": "auto"})
        self.assertFalse(self.actions(game, "A", a))
        self.assertFalse(self.actions(game, "A", b))

    def test_textbox_stacked_activation_independent_of_expiry(self):
        game, source, a, b = self.scene(BEAR, "Prodigal Sorcerer")
        remove = self.hand(game, "Disenchant")
        self.exchange(game, source, a, b)
        item = self.activate(game, a, "B")
        self.respond(game, remove, source)
        self.assertEqual(item.ref, game.state.stack[-1].ref)
        self.assertFalse(boxes(game))
        before = game.state.players["B"].life
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before - 1, game.state.players["B"].life)
        self.replay(game)

    def test_textbox_future_event_and_no_retroactive_entry(self):
        game, source, a, b = self.scene(BEAR, "Soul Warden")
        entrant = self.hand(game, "Memnite")
        life = {s: game.state.players[s].life for s in "AB"}
        self.exchange(game, source, a, b)
        self.assertEqual(life, {s: game.state.players[s].life for s in "AB"})
        self.respond(game, entrant)
        item, = game.state.stack
        self.assertEqual((a.object_id, "A"), (item.source_object_id, item.controller))
        self.assertIsNone(self.resolve(game))
        self.assertEqual((life["A"] + 1, life["B"]), tuple(game.state.players[s].life for s in "AB"))
        self.replay(game)

    def test_textbox_subscription_controller_and_source_lki(self):
        game, source, a, b = self.scene(BEAR, "Soul Warden", seats=("B", "C"))
        steal = self.hand(game, "Act of Treason")
        entrant = self.hand(game, "Memnite")
        remove = self.hand(game, "Unsummon")
        self.exchange(game, source, a, b)
        self.respond(game, steal, a)
        self.respond(game, entrant)
        trigger, = game.state.stack
        self.assertEqual((a.object_id, "A"), (trigger.source_object_id, trigger.controller))
        self.respond(game, remove, a)
        life = game.state.players["A"].life
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life + 1, game.state.players["A"].life)
        self.replay(game)

    def test_textbox_simultaneous_apnap_and_state_actions(self):
        game, source, a, b = self.scene(BEAR, "Soul Warden")
        observer = self.add(game.engine, "Soul Warden", seat="C", ref="other-warden")
        entrant = self.hand(game, "Memnite")
        self.exchange(game, source, a, b)
        self.respond(game, entrant)
        self.assertEqual([("A", a.object_id), ("C", observer.object_id)],
                         [(i.controller, i.source_object_id) for i in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.replay(game)

    def test_textbox_continuous_anthem_and_combat_eligibility(self):
        game, source, a, b = self.scene(BEAR, "Benalish Marshal")
        ally = self.add(game.engine, "Memnite", seat="A")
        foe = self.add(game.engine, "Silvercoat Lion", seat="B")
        self.exchange(game, source, a, b)
        self.assertEqual((2, 2, 2), tuple(int(data(game, x)["power"]) for x in (ally, foe, a)))
        self.assertFalse(current(game, ally).tapped)
        self.attack(game, [(a, "C")])
        self.assertTrue(current(game, a).tapped)
        self.replay(game)

    def test_textbox_static_self_reference_and_controller(self):
        game, source, a, b = self.scene(BEAR, "Benalish Marshal", seats=("B", "A"))
        ally = self.add(game.engine, "Memnite", seat="B")
        enemy = self.add(game.engine, "Savannah Lions", seat="A")
        steal = self.hand(game, "Act of Treason")
        self.exchange(game, source, a, b)
        self.assertEqual(2, int(data(game, a)["power"]))
        self.assertEqual(2, int(data(game, ally)["power"]))
        self.assertEqual("B", current(game, a).controller)
        self.assertEqual(2, int(data(game, enemy)["power"]))
        self.respond(game, steal, a)
        self.assertEqual("A", current(game, a).controller)
        self.assertEqual(1, int(data(game, ally)["power"]))
        self.assertEqual(3, int(data(game, enemy)["power"]))
        self.assertEqual(2, int(data(game, a)["power"]))
        self.replay(game)

    def test_textbox_later_layers_and_cda(self):
        game, source, a, b = self.scene(BEAR, "Serra Avatar")
        b.counters["+1/+1"] = 1
        boost = self.hand(game, "Giant Growth")
        self.exchange(game, source, a, b)
        self.assertEqual(game.state.players["A"].life, int(data(game, a)["power"]))
        # The layered base excludes the deferred counter and turn modifiers.
        self.assertEqual(0, int(data(game, b)["power"]))
        self.assertEqual(1, game.engine._numeric_stat(b.object_id, "power"))
        self.respond(game, boost, a)
        self.assertEqual(game.state.players["A"].life + 3, game.engine._numeric_stat(a.object_id, "toughness"))

    def test_textbox_state_based_actions_after_text_change(self):
        game, source, a, b = self.scene(BEAR, "Benalish Marshal")
        victim = self.add(game.engine, "Memnite", seat="B")
        victim.marked_damage = 1
        self.assertEqual(2, int(data(game, victim)["toughness"]))
        self.exchange(game, source, a, b)
        self.assertEqual("graveyard", current(game, victim).zone)
        self.replay(game)


    def test_textbox_noncast_prevented_and_phased_entry(self):
        game, source, a, b = self.scene(zone="graveyard")
        restore = self.hand(game, "Replenish")
        self.start(game, source)
        self.respond(game, restore)
        self.assertEqual("battlefield", current(game, source).zone)
        self.assertEqual(1, len(game.state.stack))
        self.target(game, "A", [a.ref, b.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(boxes(game)))
        self.replay(game)
        current(game, source).phased_out = True
        current(game, source).phased_out = False
        game.engine.pump()
        self.assertFalse(game.state.stack)

    def test_textbox_earlier_copy_and_later_clone(self):
        game, source, a, b = self.scene()
        donor = self.add(game.engine, "Giant Spider")
        a.annotations["copy_overrides"] = dict(game.engine._copyable_characteristics(donor))
        self.check_text(game, a, SPIDER_TEXT)
        self.exchange(game, source, a, b)
        self.check_text(game, a, "Flying")
        self.check_text(game, b, SPIDER_TEXT)
        copied = game.engine._copyable_characteristics(current(game, a))
        self.assertEqual(SPIDER_TEXT, copied["oracle_text"])
        self.assertNotIn("has_captured_text_box", copied)

    def edit(self, game, card, old, new):
        from quorune.continuous_effect_model import ContinuousOperation
        from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect

        return create_resolution_continuous_effect(
            game.engine, source=ResolutionEffectSource("text-edit"), targets=[current(game, card)],
            layer=Layer.TEXT, sublayer="3",
            operations=(ContinuousOperation("replace_text", {"from": old, "to": new}),),
        )

    def test_textbox_prior_text_and_dependency_order(self):
        game, source, a, b = self.scene(BEAR, "White Knight")
        first = self.edit(game, b, "black", "green")
        self.assertIn("green", data(game, b)["oracle_text"])
        self.exchange(game, source, a, b)
        self.assertLess(first.timestamp, boxes(game)[0].timestamp)
        self.assertIn("green", data(game, a)["oracle_text"])
        self.check_text(game, b, "")

    def test_textbox_later_text_edit_and_type_change(self):
        from quorune.continuous_effect_model import ContinuousOperation
        from quorune.continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect

        game, source, a, b = self.scene(BEAR, "White Knight")
        self.exchange(game, source, a, b)
        self.edit(game, a, "black", "red")
        self.assertIn("red", data(game, a)["oracle_text"])
        self.check_text(game, b, "")
        create_resolution_continuous_effect(
            game.engine, source=ResolutionEffectSource("change"), targets=[current(game, a)],
            layer=Layer.TYPE, sublayer="4", operations=(ContinuousOperation("set_types", ["Artifact"], field="card_types"),),
        )
        self.assertNotIn("Creature", data(game, a)["type_line"])
        self.assertIn("red", data(game, a)["oracle_text"])

    def test_textbox_end_one_exchange_preserve_other_edits(self):
        game, source, a, b = self.scene("White Knight", "Black Knight")
        destroy = self.hand(game, "Disenchant")
        edit = self.edit(game, a, "black", "blue")
        self.exchange(game, source, a, b)
        self.assertIn("white", data(game, a)["oracle_text"])
        self.respond(game, destroy, source)
        self.assertIn(edit, game.state.continuous_effects)
        self.assertIn("blue", data(game, a)["oracle_text"])
        self.assertFalse(boxes(game))

    def test_textbox_face_down_visibility_and_spectator_reconnect(self):
        from quorune.manifest import is_manifested, library_face_down_annotations

        game, source, a, b = self.scene("Prodigal Sorcerer", FLYER)
        a.face_down = True
        a.known_to = ["A"]
        a.revealed_to = []
        a.annotations.update(library_face_down_annotations(cloaked=False))
        self.assertTrue(is_manifested(a))
        self.check_text(game, a, "")
        self.assertFalse(data(game, a)["activated_abilities"])
        self.exchange(game, source, a, b)
        self.check_text(game, b, "")
        self.check_text(game, a, "Flying")
        game = self.replay(game, load=True)
        for principal in ("pilot:B", "pilot:C", "spectator"):
            wire = json.dumps(game.packet(principal, full=True))
            for secret in (a.printed_name, a.oracle_id, a.object_id, "Prodigal Sorcerer deals"):
                self.assertNotIn(secret, wire)
        self.assertNotIn(a.oracle_id, json.dumps([e.to_dict() for e in boxes(game)]))

    def test_textbox_wrong_controller_and_departure(self):
        game, source, a, b = self.scene()
        self.start(game, source)
        self.enter(game, source)
        command = {"action_id": "choose", "targets": [a.ref, b.ref]}
        self.reject(game, "B", command)
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.reject(game, "A", command)
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B",
                                 {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertIsNone(self.resolve(game))
        self.assertFalse(boxes(game))
        self.check_text(game, a, "")
        self.replay(game)

    def test_textbox_forged_descriptor_and_stale_offer(self):
        game, source, a, b = self.scene()
        self.announce(game, source, a, b)
        item = game.state.stack[-1]
        program = game.engine.semantics.get(item.semantic_key)
        self.assertTrue(exchange.is_closed(program))
        for change in ({"left": "$target.1"}, {"duration": "until_end_of_turn"}, {"mode": "full_text"}):
            bad = replace(program, effects=({**exchange_instruction(), **change},))
            self.assertFalse(exchange.is_closed(bad))
        self.reject(game, "A", {"action_id": "choose", "targets": [a.ref, b.ref]})
        self.assertFalse(boxes(game))

    def test_textbox_native_and_python_parity(self):
        game, source, a, b = self.scene()
        self.exchange(game, source, a, b)
        for card in (a, b):
            obj = current(game, card)
            indexed = active_resolution_effects(game.state, obj)
            self.assertEqual(1, len(indexed))
            native = data(game, obj)
            with patch("quorune.continuous_effect_state._native_locked_effects", return_value=None) as fallback:
                self.assertEqual(indexed, active_resolution_effects(game.state, obj))
                self.assertEqual(native, data(game, obj))
                fallback.assert_called()

    def test_textbox_wire_and_neighbor_regression(self):
        game, source, a, b = self.scene()
        self.exchange(game, source, a, b)
        for e in boxes(game):
            row = e.to_dict()
            self.assertEqual(row, ContinuousEffect.from_dict(row).to_dict())
            self.assertEqual(ContinuousEffectDuration.UNTIL_SOURCE_BATTLEFIELD_EXIT, e.duration)
            with self.assertRaises(ContinuousEffectError):
                ContinuousEffect.from_dict({**row, "source_id": "wrong"})
            with self.assertRaises(ContinuousEffectError):
                ContinuousEffect.from_dict({**row, "locked_objects": [identity(source).to_dict()]})
        prior = exchange.build_text_box_exchange_effect(
            effect_id="static", source_id="source", timestamp=1, first=identity(a), second=identity(b),
        )
        self.assertEqual(prior, ContinuousEffect.from_dict(prior.to_dict()))

    def test_textbox_rollback_at_capture_and_commit(self):
        from quorune.errors import GameRuleError

        for point in ("capture", "first", "event"):
            with self.subTest(point=point):
                game, source, a, b = self.scene()
                self.announce(game, source, a, b)
                self.priority(game, "D")
                before = authoritative_state_hash(game.state)
                principals = ("pilot:A", "pilot:D", "spectator")
                # Independent cursors compare complete packets at the same delivery position.
                def views(stage):
                    return [game.packet(p, full=True, cursor_key=f"rollback-{stage}:{p}") for p in principals]

                packets = views("before")
                hit = []
                owner, method = {
                    "capture": (exchange, "_capture_text_box"), "first": (exchange, "_commit_assignment"),
                    "event": (game.engine, "_log"),
                }[point]
                original = getattr(owner, method)

                def fault(*args, **kwargs):
                    result = original(*args, **kwargs)
                    if point != "event" or args[1] == "permanent.characteristics":
                        hit.append(len(boxes(game)))
                        raise GameRuleError("Injected exchange failure")
                    return result

                with patch.object(owner, method, side_effect=fault):
                    rejected = game.act("pilot:D", {"action_id": "pass"})
                self.assertEqual([{"capture": 0, "first": 1, "event": 2}[point]], hit)
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual(packets, views("after"))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, len(boxes(game)))
                self.replay(game)

    def test_textbox_behavioral_mutation_controls(self):
        # Mutation witnesses must fail at the observed behavior, after the
        # altered path has actually been reached.
        original = exchange._commit_assignment
        calls = []

        def skip_second(journal, assignment):
            calls.append(assignment.effect_id)
            if len(calls) == 1:
                original(journal, assignment)

        game, source, a, b = self.scene()
        self.announce(game, source, a, b)
        with patch.object(exchange, "_commit_assignment", side_effect=skip_second):
            self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(calls))
        with self.assertRaises(AssertionError):
            self.check_text(game, b, "")
