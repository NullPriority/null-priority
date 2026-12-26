"""Focused live verification for B7-w4: paired-kicker entry life fix and CR 702.174b permanent Gift wiring."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.gift_card_spells import (
    PERMANENT_GIFT_COST_FIELD,
    PERMANENT_GIFT_ETB_CONDITION,
    PERMANENT_GIFT_ETB_TEMPLATE,
    permanent_gift_etb_effect,
)
from quorune.errors import GameRuleError
from quorune.gift_card_model import (
    GIFT_CARD_CAPABILITY,
    GIFT_CARD_PROMISE_FIELD,
    GiftCardPromise,
    GiftKind,
)
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.gift_card_costs import (
    _gift_variant,
    expand_gift_card_costs,
    permanent_gift_etb_kind_for_oracle,
    permanent_gift_promise_for_stack_item,
    validate_gift_commit,
)
from quorune.paired_kicker import PAIRED_KICKER_PAID_FIELD
from quorune.rules.paired_kicker_entry_life import (
    PAIRED_KICKER_ENTRY_LIFE_FIELD,
    needs_paired_kicker_entry_fact,
    paired_kicker_entry_life_effect,
)
from quorune.stack_resolution import complete_stack_resolution, prepare_resolving_stack_effects
from common import resolve_pinned_card_db
from common import minimal_card_record


def _permanent_record(name: str, oracle_text: str, type_line: str = "Enchantment") -> CardRecord:
    is_creature = "Creature" in type_line
    return minimal_card_record(
        oracle_id=f"b7w4-{name.casefold().replace(' ', '-')}",
        name=name,
        mana_cost="{2}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power="2" if is_creature else None,
        toughness="2" if is_creature else None,
        colors=("W",),
        color_identity=("W",),
    )


def _permanent_gift_program(oracle_id: str, kind: GiftKind, *, trusted: bool = True, **overrides):
    data = {
        "key": f"{oracle_id}:gift_etb",
        "oracle_id": oracle_id,
        "active_zone": "battlefield",
        "event": "permanent.enter.self",
        "event_condition": dict(PERMANENT_GIFT_ETB_CONDITION),
        "target_schema": None,
        "handlers": (),
        "cost_schema": {PERMANENT_GIFT_COST_FIELD: {"schema_version": 1, "kind": kind.value}},
        "effects": (permanent_gift_etb_effect(kind),),
        "provenance": {"template_id": PERMANENT_GIFT_ETB_TEMPLATE},
        "capability_dependencies": (GIFT_CARD_CAPABILITY,),
        "trusted": trusted,
    }
    data.update(overrides)
    return SimpleNamespace(**data)


class _HostDouble:
    def __init__(self, programs=(), *, active_seats=("A", "B", "C"), players=("A", "B", "C"), cards=None, stack=None):
        self._programs = tuple(programs)
        self.active_seats = tuple(active_seats)
        self.state = SimpleNamespace(
            players={seat: SimpleNamespace(seat=seat) for seat in players},
            cards=dict(cards or {}),
            stack=list(stack or ()),
            turn_history=None,
            turn_sequence=1,
            stack_resolution_authority_version=None,
            spell_resolution_name_ledger=None,
            last_resolution_names=None,
            delayed_triggers=[],
            saga_progressions=[],
            pending_triggers=[],
        )
        self.semantics = self
        self.moved = []

    def get(self, key):
        for program in self._programs:
            if getattr(program, "key", None) == key:
                return program
        return None

    def programs_for_oracle(self, oracle_id, *, active_zone=None, event=None):
        return [
            p for p in self._programs
            if p.oracle_id == oracle_id
            and (active_zone is None or p.active_zone == active_zone)
            and (event is None or p.event == event)
        ]

    def runtime_handler_programs_for_oracle(self, oracle_id, *, active_zone, event):
        return [
            p for p in self._programs
            if p.oracle_id == oracle_id
            and p.active_zone == active_zone
            and p.event == event
            and getattr(p, "handlers", ())
        ]

    def semantic_program_is_current_trusted(self, program):
        return bool(getattr(program, "trusted", False))

    def programs_for_event(self, event):
        return [p for p in self._programs if p.event == event]

    def move_card(self, object_id, destination, **kwargs):
        card = self.state.cards[object_id]
        card.zone = destination
        self.moved.append((object_id, destination, dict(kwargs)))
        return card


class PairedKickerEntryFactTests(unittest.TestCase):
    def test_needs_paired_kicker_entry_fact_passes_required_scope_kwargs(self) -> None:
        card = SimpleNamespace(
            zone="stack",
            oracle_id="kicker-card",
            annotations={PAIRED_KICKER_PAID_FIELD: {"mask": 1}},
        )
        entry_program = SimpleNamespace(
            oracle_id="kicker-card",
            active_zone="battlefield",
            event="permanent.enter.self",
            effects=(paired_kicker_entry_life_effect(2),),
            handlers=(),
        )
        other_program = SimpleNamespace(
            oracle_id="kicker-card",
            active_zone="battlefield",
            event="permanent.enter.self",
            effects=({"op": "draw", "player": "$controller", "count": 1},),
            handlers=(),
        )

        # Positive case: found via scoped programs_for_oracle.
        calls_rt: list[tuple[str, str, str]] = []
        calls_all: list[tuple[str, str, str]] = []

        def rt(oracle_id, *, active_zone, event):
            calls_rt.append((oracle_id, active_zone, event))
            return []

        def all_progs(oracle_id, *, active_zone, event):
            calls_all.append((oracle_id, active_zone, event))
            return [entry_program]

        host = SimpleNamespace(
            semantics=SimpleNamespace(
                runtime_handler_programs_for_oracle=rt,
                programs_for_oracle=all_progs,
            )
        )
        self.assertTrue(needs_paired_kicker_entry_fact(host, card))
        self.assertEqual([("kicker-card", "battlefield", "permanent.enter.self")], calls_rt)
        self.assertEqual([("kicker-card", "battlefield", "permanent.enter.self")], calls_all)

        # Negative case: no matching effect.
        host_other = SimpleNamespace(
            semantics=SimpleNamespace(
                runtime_handler_programs_for_oracle=rt,
                programs_for_oracle=lambda oid, *, active_zone, event: [other_program],
            )
        )
        self.assertFalse(needs_paired_kicker_entry_fact(host_other, card))

        # Off-stack or unpaid cards short-circuit without touching semantics.
        boom = SimpleNamespace(
            runtime_handler_programs_for_oracle=Mock(side_effect=AssertionError("should not query")),
            programs_for_oracle=Mock(side_effect=AssertionError("should not query")),
        )
        self.assertFalse(needs_paired_kicker_entry_fact(
            SimpleNamespace(semantics=boom),
            SimpleNamespace(zone="battlefield", oracle_id="kicker-card", annotations={PAIRED_KICKER_PAID_FIELD: {}}),
        ))
        self.assertFalse(needs_paired_kicker_entry_fact(
            SimpleNamespace(semantics=boom),
            SimpleNamespace(zone="stack", oracle_id="kicker-card", annotations={}),
        ))
        self.assertEqual(PAIRED_KICKER_ENTRY_LIFE_FIELD in entry_program.effects[0], True)


class PermanentGiftWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_oracle_ir_wires_real_kitnap_and_all_six_permanent_gift_kinds(self) -> None:
        kitnap = self.db.lookup("Kitnap")
        ir = compile_oracle_card(
            kitnap,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        first = ir.faces[0].nodes[0]
        self.assertEqual("triggered_ability", first.kind)
        self.assertEqual("battlefield", first.active_zone)
        self.assertEqual("permanent.enter.self", first.event)
        self.assertEqual(PERMANENT_GIFT_ETB_TEMPLATE, first.template_id)
        self.assertEqual(PERMANENT_GIFT_ETB_CONDITION, first.event_condition)
        self.assertEqual(
            {PERMANENT_GIFT_COST_FIELD: {"schema_version": 1, "kind": GiftKind.CARD.value}},
            first.cost,
        )
        self.assertTrue(first.exact)
        self.assertIn(GIFT_CARD_CAPABILITY, first.capability_dependencies)

        for kind in GiftKind:
            with self.subTest(kind=kind):
                rec = _permanent_record(f"Gift {kind.name}", f"Gift {kind.value}", "Creature — Mouse")
                card_ir = compile_oracle_card(
                    rec,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                node, = card_ir.faces[0].nodes
                self.assertEqual(PERMANENT_GIFT_ETB_TEMPLATE, node.template_id)
                self.assertEqual("permanent.enter.self", node.event)
                self.assertEqual((permanent_gift_etb_effect(kind),), node.effects)
                self.assertTrue(node.exact)
                self.assertEqual([], list(card_ir.faces[0].residuals))

        # Unrecognized Gift lines stay unlowered / residual.
        unknown = _permanent_record("Gift Unknown", "Gift a goat", "Creature — Bear")
        unknown_ir = compile_oracle_card(
            unknown,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual(PERMANENT_GIFT_ETB_TEMPLATE, unknown_ir.faces[0].nodes[0].template_id)

        # Non-permanents are unaffected by the permanent ETB trigger wiring.
        spell = replace(
            _permanent_record("Spell Gift", "Gift a Food", "Instant"),
            oracle_id="b7w4-spell-gift",
        )
        spell_ir = compile_oracle_card(
            spell,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual(PERMANENT_GIFT_ETB_TEMPLATE, spell_ir.faces[0].nodes[0].template_id)

    def test_gift_card_costs_expands_and_validates_permanent_gift_and_blocks_inline(self) -> None:
        program = _permanent_gift_program("perm-food", GiftKind.FOOD)
        host = _HostDouble([program])
        base = [{"id": "normal", "label": "Cast", "requirements": {"G": 1}}]

        expanded = expand_gift_card_costs(host, "A", program, base, suppress_source_costs=False)
        self.assertEqual(3, len(expanded))
        self.assertEqual("normal", expanded[0]["id"])
        self.assertEqual(GiftCardPromise(None).to_dict(), expanded[0][GIFT_CARD_PROMISE_FIELD])
        self.assertEqual(["normal+gift:B", "normal+gift:C"], [opt["id"] for opt in expanded[1:]])
        self.assertIn("promise a Food to B", expanded[1]["label"])
        for opt in expanded:
            validate_gift_commit(host, "A", program, opt)

        # Reject mismatched option id, departed opponent, untrusted program, and malformed marker.
        with self.assertRaises(ValueError):
            validate_gift_commit(host, "A", program, {**expanded[1], "id": "normal+gift:C"})
        with self.assertRaises(ValueError):
            validate_gift_commit(host, "A", program, {
                "id": "normal+gift:Z",
                GIFT_CARD_PROMISE_FIELD: GiftCardPromise("Z").to_dict(),
            })
        untrusted = _permanent_gift_program("perm-food", GiftKind.FOOD, trusted=False)
        host_untrusted = _HostDouble([untrusted])
        self.assertEqual([], expand_gift_card_costs(host_untrusted, "A", untrusted, base, suppress_source_costs=False))
        with self.assertRaises(ValueError):
            validate_gift_commit(host_untrusted, "A", untrusted, expanded[1])
        with self.assertRaises(ValueError):
            permanent_gift_etb_kind_for_oracle(host_untrusted, "perm-food")

        # Permanent Gift trigger programs cannot masquerade as inline spell variants.
        with self.assertRaises(ValueError):
            _gift_variant(program)
        malformed = _permanent_gift_program("perm-food", GiftKind.FOOD, effects=({"op": "draw", "player": "$gift_recipient", "count": 1, "private": True},))
        host_malformed = _HostDouble([malformed])
        self.assertEqual([], expand_gift_card_costs(host_malformed, "A", malformed, base, suppress_source_costs=False))
        with self.assertRaises(ValueError):
            validate_gift_commit(host_malformed, "A", malformed, expanded[1])
        with self.assertRaises(ValueError):
            _gift_variant(malformed)

    def test_stack_resolution_allows_trusted_permanent_gift_and_propagates_promise_on_entry(self) -> None:
        program = _permanent_gift_program("perm-card", GiftKind.CARD)
        card = CardInstance("obj-1", "perm-ref", "perm-card", "Gift Enchantment", "A", "A", "stack")
        item = StackItem(
            "stack-1",
            "Gift Enchantment",
            "spell",
            "A",
            "Gift a card",
            card_object_id="obj-1",
            default_destination="battlefield",
            context={
                GIFT_CARD_PROMISE_FIELD: GiftCardPromise("B").to_dict(),
                "targets_revalidated": True,
            },
        )
        host = _HostDouble([program], cards={"obj-1": card}, stack=[item])

        # prepare_resolving_stack_effects succeeds with NO inline Gift delivery.
        prepared = prepare_resolving_stack_effects(host, item, [])
        self.assertEqual([], prepared)
        self.assertEqual(GiftCardPromise("B"), permanent_gift_promise_for_stack_item(host, item))

        # complete_stack_resolution moves to battlefield and keeps the public promise annotation.
        complete_stack_resolution(host, item=item, destination="battlefield", prepared_replacement=None)
        self.assertEqual("battlefield", card.zone)
        self.assertEqual(GiftCardPromise("B").to_dict(), card.annotations[GIFT_CARD_PROMISE_FIELD])

        # Unpromised permanent Gift resolves cleanly without annotating a promise.
        card_declined = CardInstance("obj-d", "perm-d", "perm-card", "Gift Enchantment", "A", "A", "stack")
        item_declined = StackItem(
            "stack-d", "Gift Enchantment", "spell", "A", "Gift a card",
            card_object_id="obj-d", default_destination="battlefield",
            context={GIFT_CARD_PROMISE_FIELD: GiftCardPromise(None).to_dict(), "targets_revalidated": True},
        )
        host_declined = _HostDouble([program], cards={"obj-d": card_declined}, stack=[item_declined])
        complete_stack_resolution(host_declined, item=item_declined, destination="battlefield", prepared_replacement=None)
        self.assertEqual("battlefield", card_declined.zone)
        self.assertNotIn(GIFT_CARD_PROMISE_FIELD, card_declined.annotations)

        # Redirected permanent Gift clears the temporary promise annotation when not on battlefield.
        card_redir = CardInstance("obj-r", "perm-r", "perm-card", "Gift Enchantment", "A", "A", "stack")
        item_redir = StackItem(
            "stack-r", "Gift Enchantment", "spell", "A", "Gift a card",
            card_object_id="obj-r", default_destination="battlefield",
            context={GIFT_CARD_PROMISE_FIELD: GiftCardPromise("B").to_dict(), "targets_revalidated": True},
        )
        host_redir = _HostDouble([program], cards={"obj-r": card_redir}, stack=[item_redir])
        host_redir.move_card = lambda oid, dest, **kw: setattr(host_redir.state.cards[oid], "zone", "exile") or host_redir.state.cards[oid]
        complete_stack_resolution(host_redir, item=item_redir, destination="battlefield", prepared_replacement=None)
        self.assertEqual("exile", card_redir.zone)
        self.assertNotIn(GIFT_CARD_PROMISE_FIELD, card_redir.annotations)

        # Permanent spell copy with Gift also propagates promise only when backed by a trusted ETB trigger.
        card_copy = CardInstance("obj-c", "perm-c", "perm-card", "Gift Enchantment", "A", "A", "stack", object_kind="spell_copy")
        item_copy = StackItem(
            "stack-c", "Gift Enchantment copy", "spell_copy", "A", "Gift a card",
            card_object_id="obj-c", default_destination="battlefield",
            context={
                GIFT_CARD_PROMISE_FIELD: GiftCardPromise("C").to_dict(),
                "copy_permanent_spell": True,
                "copy_permanent_characteristics": {},
                "targets_revalidated": True,
            },
        )
        host_copy = _HostDouble([program], cards={"obj-c": card_copy}, stack=[item_copy])
        self.assertEqual([], prepare_resolving_stack_effects(host_copy, item_copy, []))
        complete_stack_resolution(host_copy, item=item_copy, destination="battlefield", prepared_replacement=None)
        self.assertEqual("battlefield", card_copy.zone)
        self.assertEqual(GiftCardPromise("C").to_dict(), card_copy.annotations[GIFT_CARD_PROMISE_FIELD])

        # Untrusted or missing permanent Gift ETB trigger still fails closed!
        card_missing = CardInstance("obj-2", "plain-ref", "no-gift", "Plain Enchantment", "A", "A", "stack")
        item_missing = StackItem(
            "stack-2",
            "Plain Enchantment",
            "spell",
            "A",
            "",
            card_object_id="obj-2",
            default_destination="battlefield",
            context={
                GIFT_CARD_PROMISE_FIELD: GiftCardPromise("B").to_dict(),
                "targets_revalidated": True,
            },
        )
        host_missing = _HostDouble([], cards={"obj-2": card_missing}, stack=[item_missing])
        with self.assertRaisesRegex(GameRuleError, "Permanent Gift requires an entry trigger"):
            prepare_resolving_stack_effects(host_missing, item_missing, [])
        with self.assertRaisesRegex(GameRuleError, "Permanent Gift requires an entry trigger"):
            complete_stack_resolution(host_missing, item=item_missing, destination="battlefield", prepared_replacement=None)
        self.assertEqual("stack", card_missing.zone)
        self.assertNotIn(GIFT_CARD_PROMISE_FIELD, card_missing.annotations)


from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown


class PromisedEntryDestructionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Promised entry", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _octopus_cast(self, option="normal+gift:B"):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game = self.session(12760101)
        spell = self.add(game.engine, "Octomancer", zone="hand")
        counter = self.add(game.engine, "Counterspell", seat="C", zone="hand")
        game.state.players["C"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game, spell, mana={"C": 3, "U": 1, "G": 1})
        command = {"action_id": self.action(game, "A", spell)["id"], "pay": "auto", "cost_option": option}
        for forged in ("normal+gift:A", "normal+gift:B+gift:D"):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, "cost_option": forged})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        return game, spell, counter

    def _octopuses(self, game):
        return [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token
                and "Octopus" in game.engine._effective_card_data(c)["type_line"]]

    def test_octopus_gift_cast_recipient_and_entry_replay(self):
        game, spell, _ = self._octopus_cast()
        self.assertEqual([], self._octopuses(game))
        self.resolve_top(game)
        self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        self.assertEqual([], self._octopuses(game))
        item, = game.state.stack
        self.assertEqual(("A", "B"), (item.controller, item.context["gift_recipient"]))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        token, = self._octopuses(game)
        self.assertEqual(("B", "B", False), (token.owner, token.controller, token.tapped))
        self.assertEqual({"U"}, set(game.engine._effective_card_data(token)["colors"]))
        self.assertEqual([8, 8], [game.engine._numeric_stat(token.object_id, v) for v in ("power", "toughness")])
        self.replay(game, load=True)

    def test_octopus_gift_decline_counter_copy_and_recipient_departure(self):
        for mode in ("decline", "counter", "departure"):
            with self.subTest(mode=mode):
                game, _, counter = self._octopus_cast("normal" if mode == "decline" else "normal+gift:B")
                if mode == "counter":
                    self.cast(game, "C", counter, [game.state.stack[-1].ref])
                elif mode == "departure":
                    # Exercise the engine copy on an isolated branch so departure still replays the original cast.
                    branch = self.replay(game, load=True)
                    item = branch.state.stack[-1]
                    copied = branch.engine._copy_stack_item(
                        controller="D", target=item, targets=[], target_groups={}, reason="Octomancer Gift",
                    )
                    self.assertEqual(("spell_copy", "D"), (copied.kind, copied.controller))
                    self.assertNotEqual(item.card_object_id, copied.card_object_id)
                    self.assertIsNone(copied.mana_spent_counts)
                    self.assertEqual((), copied.mana_colors_spent)
                    self.assertIsNotNone(item.mana_spent_counts)
                    self.assertEqual(game.state.stack[-1].mana_spent_counts, item.mana_spent_counts)
                    self.assertEqual(game.state.stack[-1].mana_colors_spent, item.mana_colors_spent)
                    self.assertEqual("B", permanent_gift_promise_for_stack_item(branch.engine, copied).recipient)
                    self.resolve_top(game)
                    self.priority(game, "B")
                    scenario.accepted_action(self, game.act, "pilot:B",
                                             {"action_id": "concede", "choices": {"confirm_concede": True}})
                self.assertIsNone(self.resolve(game))
                self.assertFalse(self._octopuses(game))
                self.replay(game, load=True)

    def test_end_step_copy_requires_current_creature_token_that_entered_this_turn(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game, spell, _ = self._octopus_cast()
        self.assertIsNone(self.resolve(game))
        token, = self._octopuses(game)
        self.until(game, lambda g: g.state.pending_decision.kind == "semantic.target")
        self.assertEqual("end_step", game.state.step)
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:A", {"action_id": "choose", "targets": [spell.ref]},
        )
        self.target(game, "A", [token.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["A", "B"], sorted(c.controller for c in self._octopuses(game)))
        self.replay(game, load=True)

    def test_gift_token_owner_withdrawal_and_delivery_omission(self):
        from unittest.mock import patch
        from quorune.rules import gift_card_spells as delivery

        card = self.db.lookup("Octomancer")
        for cap in (GIFT_CARD_CAPABILITY, "token.creation.fixed_definition", "token.creation.fixed_copy"):
            self.assert_shared_capability_required(card.oracle_id, cap)

        def observe():
            game, _, _ = self._octopus_cast()
            self.assertIsNone(self.resolve(game))
            return [c.controller for c in self._octopuses(game)]

        original = delivery.deliver_gift
        self.assertEqual(["B"], observe())
        with patch.object(delivery, "deliver_gift", return_value=[]) as omitted:
            self.assertEqual([], observe())
            self.assertEqual(1, omitted.call_count)
        self.assertIs(delivery.deliver_gift, original)
        self.assertEqual(["B"], observe())

    def test_promised_entry_rejects_unpaid_or_broader_target_programs(self):
        from quorune.compiler.gift_card_spells import GIFT_ENTRY_DESTROY_CAPABILITY
        from quorune.rules.gift_card_spells import gift_card_runtime_dependencies

        game = self.session(12211301)
        card = self.add(game.engine, "Scrapshooter", zone="hand")
        self.assert_closed(game, card)
        programs = game.engine.semantics.programs_for_oracle(card.oracle_id, event="permanent.enter.self")
        self.assertEqual(2, len(programs))
        bonus, = [p for p in programs if p.target_schema]
        self.assertIn(GIFT_ENTRY_DESTROY_CAPABILITY, gift_card_runtime_dependencies(bonus))
        for changes in ({"event_condition": None}, {"target_schema": None},
                        {"effects": [{"op": "destroy", "card": "$source"}]}):
            with self.assertRaises(ValueError):
                gift_card_runtime_dependencies(replace(bonus, **changes))

    def test_promised_card_is_separate_from_the_entry_target(self):
        import json
        from quorune.record import authoritative_state_hash

        # WotC 2024-07-26. The gift may be promised even if there is no legal ETB target.
        for mode in ("decline", "artifact", "enchantment", "no-target"):
            with self.subTest(mode=mode):
                game = self.session(12211302)
                spell = self.add(game.engine, "Scrapshooter", zone="hand")
                own = self.add(game.engine, "Sol Ring")
                other = self.add(game.engine, "Grizzly Bears", seat="B")
                target = None if mode == "no-target" else self.add(
                    game.engine, "Propaganda" if mode == "enchantment" else "Mind Stone", seat="C",
                )
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 1, "G": 2})
                offer = self.action(game, "A", spell)
                before = authoritative_state_hash(game.state)
                invalid = game.act("pilot:A", {"action_id": offer["id"], "cost_option": "normal+gift:A", "pay": "auto"})
                self.assertFalse(invalid.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                option = "normal" if mode == "decline" else "normal+gift:B"
                hand = set(game.state.players["B"].zones["hand"])
                result = game.act("pilot:A", {"action_id": offer["id"], "cost_option": option, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(hand, set(game.state.players["B"].zones["hand"]))
                self.resolve_top(game)
                if game.state.pending_decision.kind == "trigger.order":
                    batch, = game.state.pending_trigger_batches
                    group, = batch.groups
                    result = game.act("pilot:A", {"action_id": "order", "triggers": [i.ref for i in group.items]})
                    self.assertTrue(result.ok, result.summary)
                if mode in ("artifact", "enchantment"):
                    self.assertEqual("semantic.target", game.state.pending_decision.kind)
                    for illegal in (own, other):
                        before = authoritative_state_hash(game.state)
                        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [illegal.ref]}).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    self.target(game, "A", [target.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
                if target:
                    self.assertEqual("battlefield" if mode == "decline" else "graveyard",
                                     game.state.cards[target.object_id].zone)
                draws = set(game.state.players["B"].zones["hand"]) - hand
                self.assertEqual(int(mode != "decline"), len(draws))
                for key in draws:
                    for seat in "ACD":
                        self.assertNotIn(game.state.cards[key].ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                self.replay(game)


if __name__ == "__main__":
    unittest.main()
