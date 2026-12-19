"""Rules B8-w3 live verification tests for CR 610.4b, 605.1b, and 602.4."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import StackItem
from quorune.next_spell_cost_model import ResolvedNextSpellCostReduction
from quorune.oracle_ir import compile_oracle_card
from quorune.phasing_model import (
    ACTIVATED_BATTLEFIELD_PHASE_OUT_SUBJECT,
    validate_activated_battlefield_phase_out,
)
from quorune.rules.battlefield_phase_hold import (
    ACTIVATED_BATTLEFIELD_PHASE_HOLD_SCHEMA,
    BATTLEFIELD_PHASE_HOLD_CAPABILITY,
    activated_battlefield_phase_hold_runtime_dependencies,
    admitted_phase_hold_source,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.commit import _StackPayment
from quorune.rules.casting.model import CastProposalError
from quorune.rules.phase_occurrence_model import PHASE_IN_EVENT
from quorune.replacement.immutable import FrozenMap
from quorune.triggered_mana import (
    classify_triggered_mana_ability,
    is_triggered_mana_ability,
    land_ability_origin,
    queue_resolution_mana,
)
from quorune.triggered_mana_model import (
    FIXED_TRIGGERED_MANA_EVENT,
    SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY,
)
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


MOMENT = "The Moment"
KING = "King of the Oathbreakers"
PROFILE = "commander_review"


class RulesB8W3Tests(InheritedNativeFixture, unittest.TestCase):
    finish_turn = OptionalResultFollowupFixture.finish_turn

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        support = {
            "mana-value-destruction-cards.json": {MOMENT},
            "spell-target-and-phase-in-cards.json": {KING},
            "ability-kind-cost-modifier-cards.json": {"Bonesplitter"},
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda", "Disenchant"},
            "controlled-attacker-delayed-phase-out-cards.json": {"Time Warp"},
            "source-chosen-tap-mana-cards.json": {"Utopia Sprawl"},
            "artifact-mana-or-basic-land-search-cards.json": {"Gauntlet of Power"},
            "precons-finish-cards.json": {"Caged Sun"},
            "event-player-fixed-damage-cards.json": {"Manabarbs"},
            "ability-label-composition-cards.json": {"Island", "Forest"},
            "activated-self-transform-cards.json": {"Mountain"},
            "next-spell-cost-reduction-cards.json": {"Kaza, Roil Chaser", "Concentrate"},
            "archmage-of-echoes-cards.json": {"Prodigal Sorcerer"},
            "aven-interrupter-cards.json": {"Think Twice"},
        }
        pieces = []
        for filename, names in support.items():
            document = json.loads((fixtures / filename).read_bytes())
            document["cards"] = [row for row in document["cards"] if row.get("name") in names]
            assert {row["name"] for row in document["cards"]} == names, filename
            oracle_ids = {row["oracle_id"] for row in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in oracle_ids]
            piece = folder / filename
            piece.write_text(json.dumps(document), encoding="utf-8")
            pieces.append(piece)
        path = folder / "rules-b8w3.sqlite3"
        build_fixture_database(pieces, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Rules B8-w3", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    @classmethod
    def tearDownClass(cls):
        close = getattr(cls.db, "close", None)
        if close is not None:
            close()
        cls.temporary.cleanup()

    def _activate_moment(self, game, source, target_ref):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer = next(
            row for row in actions
            if row.get("source") == source.ref and row["id"].startswith("activate:")
            and row.get("ability") == "ab2"
        )
        result = game.act("pilot:A", {"action_id": offer["id"], "targets": [target_ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        return result

    def _moment_world(self, seed, *, time_warp=False):
        game = self.session(seed)
        king = self.add(game.engine, KING)
        king.tapped = True
        source = self.add(game.engine, MOMENT)
        response = self.add(game.engine, "Disenchant", zone="hand", seat="B")
        equipment = self.add(game.engine, "Bonesplitter")
        attach_objects(game.state.cards, equipment, king, source_timestamp=equipment.zone_timestamp, players=game.state.players)
        king.counters["+1/+1"] = 1
        self.add(game.engine, "Generic Bound Plains", seat="B", ref="b8w3-plains-one")
        self.add(game.engine, "Generic Bound Plains", seat="B", ref="b8w3-plains-two")
        warp = self.add(game.engine, "Time Warp", zone="hand") if time_warp else None
        for card in (king, source, response, *([warp] if warp is not None else [])):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 6, "U": 4, "B": 3})
        self.checkpoint(game)
        self._activate_moment(game, source, king.ref)
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual("activated_ability", game.state.stack[-1].kind)
        self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
        return game, source, king, equipment, response, warp

    # --- CR 610.4b ---

    def test_b8w3_610_4b_activated_phase_hold_positive_and_untapped_return_with_replay(self):
        game, source, king, equipment, disenchant, warp = self._moment_world(610421, time_warp=True)
        original = king.logical_object_id
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[king.object_id]
        self.assertTrue(live.phased_out)
        self.assertFalse(live.tapped)
        self.assertTrue(game.state.cards[equipment.object_id].phasing_record.indirect)
        self.assertEqual(
            ContinuousObjectIdentity(source.object_id, game.state.cards[source.object_id].logical_object_id),
            live.phasing_record.battlefield_departure_hold,
        )
        self.assertFalse(live.phasing_record.linked_phase_in_tapped)
        self.cast(game, "A", warp, ["A"])
        self.assertIsNone(self.resolve(game))
        self.finish_turn(game)
        self.assertTrue(game.state.cards[king.object_id].phased_out)
        # Resolve The Moment's upkeep trigger (places a time counter on it).
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(source.object_id, game.state.stack[0].source_object_id)
        self.resolve_top(game)
        self.assertEqual(1, game.state.cards[source.object_id].counters.get("time"))
        self.assertFalse(game.state.stack)
        game = self.replay(game, load=True)
        self.cast(game, "B", disenchant, [source.ref])
        with patch.object(game.engine, "_dispatch_semantic_event", wraps=game.engine._dispatch_semantic_event) as emitted:
            self.resolve_top(game)
        events = [call.args[0] for call in emitted.call_args_list]
        self.assertIn(PHASE_IN_EVENT, events)
        self.assertNotIn("permanent.tap", events)
        live = game.state.cards[king.object_id]
        self.assertEqual(
            ("battlefield", False, False, original, 1),
            (live.zone, live.phased_out, live.tapped, live.logical_object_id, live.counters["+1/+1"]),
        )
        self.assertIsNone(live.phasing_record)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertFalse(game.state.cards[equipment.object_id].phased_out)
        self.assertEqual(king.object_id, game.state.cards[equipment.object_id].attached_to)
        trigger, = game.state.stack
        self.assertEqual((king.object_id, PHASE_IN_EVENT), (trigger.source_object_id, trigger.context["event"]))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        token, = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertTrue(token.tapped)
        self.assertEqual("A", token.controller)
        self.replay(game, load=True)

    def test_b8w3_610_4b_pre_resolution_departure_cancels_phase_out_after_untap(self):
        game, source, king, equipment, disenchant, _ = self._moment_world(610422)
        initial = king.logical_object_id
        self.assertTrue(game.state.cards[king.object_id].tapped)
        self.cast(game, "B", disenchant, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[king.object_id]
        self.assertEqual((initial, False, False), (live.logical_object_id, live.tapped, live.phased_out))
        self.assertIsNone(live.phasing_record)
        self.assertEqual(king.object_id, game.state.cards[equipment.object_id].attached_to)
        self.assertFalse(any(c.is_token for c in game.state.cards.values()))
        self.replay(game, load=True)

    def test_b8w3_610_4b_activated_phase_hold_rejects_forged_shapes_and_wrong_stack_kind(self):
        card = self.db.lookup(MOMENT, fuzzy=False)
        report, semantics = register_card(self.db, self.registry, MOMENT)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        program = next(
            p for p in semantics.programs_for_oracle(card.oracle_id)
            if p.ability_id == "ability:ab2"
        )
        self.assertEqual(("activate", "battlefield"), (program.event, program.active_zone))
        self.assertEqual(ACTIVATED_BATTLEFIELD_PHASE_HOLD_SCHEMA, FrozenMap(program.target_schema))
        self.assertEqual(ACTIVATED_BATTLEFIELD_PHASE_OUT_SUBJECT, program.effects[1]["subject"])
        for change in ({"schema_version": True}, {"card": "$target.1"}, {"extra": 1}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_activated_battlefield_phase_out({**program.effects[1], **change})
        self.assertIn(BATTLEFIELD_PHASE_HOLD_CAPABILITY, activated_battlefield_phase_hold_runtime_dependencies(program))
        deps = tuple(value for value in program.capability_dependencies if value != BATTLEFIELD_PHASE_HOLD_CAPABILITY)
        forged = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        self.assertFalse(bind_semantic_program_runtime(forged, capability_registry=self.registry, profile=PROFILE)["strict"])
        for old, new in (
            ("target creature you control", "target permanent you control"),
            ("leaves the battlefield", "changes controller"),
        ):
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, capability_registry=self.registry).status)

        game = self.session(610423)
        source = self.add(game.engine, MOMENT)
        self.assert_closed(game, source)
        item = StackItem(
            "s-wrong-kind", "S901", "triggered_ability", "A", "Wrong",
            source_object_id=source.object_id, semantic_key=program.key,
            context={
                "currently_resolving": True, "targets_revalidated": True,
                "source_logical_object_id": source.logical_object_id,
            },
        )
        game.state.stack.append(item)
        eff = {
            **program.effects[1],
            "card": "c-1",
            "_runtime_source": {
                "stack_ref": item.ref, "object_id": source.object_id,
                "logical_object_id": source.logical_object_id, "card_ref": source.ref,
            },
        }
        with self.assertRaises(ValueError):
            admitted_phase_hold_source(game.engine, eff, actor="A", allowed_kinds=("activated_ability",))
        item.kind = "activated_ability"
        with self.assertRaises(ValueError):
            admitted_phase_hold_source(game.engine, eff, actor="A")
        admitted, _, _ = admitted_phase_hold_source(game.engine, eff, actor="A", allowed_kinds=("activated_ability",))
        self.assertIs(item, admitted)

    # --- CR 605.1b ---

    def test_b8w3_605_1b_triggered_mana_classifier_positive_negative_and_live_replay(self):
        for name in ("Caged Sun", "Gauntlet of Power", "Utopia Sprawl"):
            card = self.db.lookup(name, fuzzy=False)
            report, semantics = register_card(self.db, self.registry, name)
            self.assertTrue(report["strict_capability_ready"], report["blockers"])
            program = next(
                p for p in semantics.programs_for_oracle(card.oracle_id)
                if p.event == FIXED_TRIGGERED_MANA_EVENT
            )
            result = classify_triggered_mana_ability(program)
            self.assertTrue(result.is_mana_ability, (name, result))
            self.assertEqual("cr_605_1b_triggered_mana", result.reason)
            self.assertEqual("source_chosen_color", result.output_kind)
            self.assertTrue(is_triggered_mana_ability(program))
            self.assertIn(SOURCE_CHOSEN_TRIGGERED_MANA_CAPABILITY, program.capability_dependencies)

        barbs_card = self.db.lookup("Manabarbs", fuzzy=False)
        barbs_report, barbs_sem = register_card(self.db, self.registry, "Manabarbs")
        self.assertTrue(barbs_report["strict_capability_ready"], barbs_report["blockers"])
        barbs_prog, = barbs_sem.programs_for_oracle(barbs_card.oracle_id)
        barbs_cls = classify_triggered_mana_ability(barbs_prog)
        self.assertFalse(barbs_cls.is_mana_ability)
        self.assertEqual("does_not_add_mana", barbs_cls.reason)
        self.assertFalse(is_triggered_mana_ability(barbs_prog))

        targeted = SimpleNamespace(
            event=FIXED_TRIGGERED_MANA_EVENT, target_schema={"count": 1},
            effects=[{"op": "mana", "amount": 1}],
        )
        t_cls = classify_triggered_mana_ability(targeted)
        self.assertFalse(t_cls.is_mana_ability)
        self.assertEqual("requires_target", t_cls.reason)

        etb_mana = SimpleNamespace(
            event="permanent.enter.self", target_schema=None,
            effects=[{"op": "mana", "amount": 1}],
        )
        e_cls = classify_triggered_mana_ability(etb_mana)
        self.assertFalse(e_cls.is_mana_ability)
        self.assertEqual("non_mana_trigger_event", e_cls.reason)

        # Live replay: Caged Sun resolves immediately without stack while Manabarbs queues.
        game = self.session(605121)
        sun = self.add(game.engine, "Caged Sun", zone="hand")
        barbs = self.add(game.engine, "Manabarbs")
        mountain = self.add(game.engine, "Mountain")
        for c in (sun, barbs):
            self.assert_closed(game, c)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 6})
        self.checkpoint(game)
        self.cast(game, "A", sun)
        decision = self.resolve(game)
        choice, = (
            row["id"] for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            if row["id"].endswith(":R")
        )
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "choices": {"replacement": choice}}).ok)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        tap_action = next(row for row in actions if row.get("source") == mountain.ref)
        outcome = game.act("pilot:A", {"action_id": tap_action["id"], "mana_output": {"R": 1}})
        self.assertTrue(outcome.ok, outcome.summary)
        # Caged Sun's mana added immediately (2 red total) without entering the stack.
        self.assertEqual(2, game.state.players["A"].mana_pool["R"])
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(barbs.object_id, game.state.stack[0].source_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(39, game.state.players["A"].life)
        self.assertEqual(2, game.state.players["A"].mana_pool["R"])
        self.replay(game, load=True)

        # Non-mana resolving land ability still queues Caged Sun onto the stack (CR 605.1b distinction).
        source = game.state.cards[mountain.object_id]
        item = StackItem(
            "s-land-nonmana", "S998", "activated_ability", "A", "Land non-mana",
            source_object_id=source.object_id,
            context={"currently_resolving": True, **land_ability_origin(game.engine, source)},
        )
        game.state.stack.append(item)
        with patch("quorune.trigger_processing.enqueue_trigger_batch") as queue:
            queue_resolution_mana(game.engine, "A", {"R": 1})
            queue.assert_called_once()
            queued, = queue.call_args.args[1]
            self.assertEqual(sun.object_id, queued.source_object_id)
        game.state.stack.pop()

    # --- CR 602.4 ---

    def test_b8w3_602_4_activating_cost_modifier_leaves_existing_stack_items_untouched(self):
        game = self.session(602401)
        kaza = self.add(game.engine, "Kaza, Roil Chaser")
        self.add(game.engine, "Prodigal Sorcerer")
        self.add(game.engine, "Island", ref="b8w3-kaza-i1")
        self.add(game.engine, "Island", ref="b8w3-kaza-i2")
        self.add(game.engine, "Island", ref="b8w3-kaza-i3")
        self.add(game.engine, "Island", ref="b8w3-kaza-i4")
        think_twice = self.add(game.engine, "Think Twice", zone="hand")
        concentrate = self.add(game.engine, "Concentrate", zone="hand")
        self.assert_closed(game, kaza)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game)
        self.checkpoint(game)

        # Put Think Twice onto the stack paying its full cost ({1}{U} = 2).
        self.cast(game, "A", think_twice)
        self.assertEqual(1, len(game.state.stack))
        spell_item = game.state.stack[0]
        before_receipt = _StackPayment.key(spell_item)
        self.assertEqual(2, spell_item.context.get("mana_spent_total"))

        # Activate Kaza while Think Twice is already on the stack.
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        kaza_offer = next(
            row for row in actions
            if row.get("source") == kaza.ref and row["id"].startswith("activate:")
        )
        self.assertTrue(game.act("pilot:A", {"action_id": kaza_offer["id"], "pay": "auto"}).ok)
        self.assertEqual(2, len(game.state.stack))
        # Resolve Kaza's ability, creating the prospective ResolvedNextSpellCostReduction.
        self.resolve_top(game)
        pending = [
            e for e in game.state.continuous_effects or ()
            if isinstance(e, ResolvedNextSpellCostReduction)
        ]
        self.assertEqual([2], [e.amount for e in pending])
        # The spell already on the stack is completely unaffected.
        self.assertEqual(before_receipt, _StackPayment.key(game.state.stack[0]))
        self.assertEqual(2, game.state.stack[0].context.get("mana_spent_total"))

        # Negative audit: _StackPayment.validate_stack fails closed on any mutation to existing stack item.
        prior = _StackPayment.history([spell_item])
        mutated = replace(spell_item, x_value=5)
        with self.assertRaises(CastProposalError) as ctx:
            _StackPayment.validate_stack([mutated], prior, prior[0])
        self.assertEqual("stale_cast_declaration", ctx.exception.reason)

        game = self.replay(game, load=True)
        # Resolve Think Twice; it still does NOT consume the pending reduction.
        self.assertIsNone(self.resolve(game))
        pending = [
            e for e in game.state.continuous_effects or ()
            if isinstance(e, ResolvedNextSpellCostReduction)
        ]
        self.assertEqual([2], [e.amount for e in pending])

        # The next matching instant/sorcery (Concentrate, {2}{U}{U}) pays only {U}{U} and consumes it.
        self.cast(game, "A", concentrate)
        self.assertEqual(2, game.state.stack[-1].context.get("mana_spent_total"))
        self.assertFalse(any(
            isinstance(e, ResolvedNextSpellCostReduction)
            for e in game.state.continuous_effects or ()
        ))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
