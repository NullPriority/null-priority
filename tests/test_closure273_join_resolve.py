import unittest
from tests.test_closure273_20_storage import stored_finish
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.semantic_runtime.stack_instruction_preparation import (
    SemanticNodeError, prepare_source_bound_resolution,
)
from quorune.stack_resolution import arbiter_resolution_effects, prepare_resolving_stack_effects


class ResolutionTests(unittest.TestCase):
    def fixture(self, base):
        class Fixture(base):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        return Fixture()

    def test_stolen_aura(self):
        from test_aura_targeting_entry import AuraTargetingEntryEngineTests
        fixture = self.fixture(AuraTargetingEntryEngineTests)
        game, aura, target, records = fixture.fixture()
        engine = game.engine
        with records:
            engine.state.players["A"].mana_pool["U"] = 1
            engine._cast("A", {"card": aura.ref, "targets": [target.ref],
                               "pay": "manual", "payment": {"U": 1}})
            engine.state.stack[-1].controller = "B"
            aura.controller = "B"
            engine.permissions.invalidate_current()
            engine.state.pending_decision = engine.state.priority_player = None
            engine._prepare_stack_resolution()
            self.assertEqual(("A", "B", "battlefield", target.object_id),
                             (aura.owner, aura.controller, aura.zone, aura.attached_to))

    def test_walker_entry_or_counter(self):
        from test_nicol_bolas_planeswalker_c9 import NicolBolasPlaneswalkerC9Tests
        fixture = self.fixture(NicolBolasPlaneswalkerC9Tests)
        for counter in (False, True):
            game = fixture.session(273092 + int(counter))
            engine = game.engine
            card = fixture.add(engine, "Nicol Bolas, Planeswalker", zone="hand")
            fixture.prepare(game, mana={"C": 4, "U": 1, "B": 2, "R": 1})
            fixture.checkpoint(game)
            fixture.cast(game, "A", card)
            item = game.state.stack[-1]
            card = game.state.cards[card.object_id]
            item.controller = card.controller = "C"
            engine.permissions.invalidate_current()
            game.state.pending_decision = game.state.priority_player = None
            if counter:
                engine._counter_stack_item(item.ref)
                self.assertEqual("graveyard", card.zone)
            else:
                engine._prepare_stack_resolution()
                self.assertEqual(("A", "C", "battlefield"), (card.owner, card.controller, card.zone))

    def test_instant_completion_after_replacement(self):
        from test_fixed_zone_cast_lifecycles import FixedZoneCastLifecycleRuntimeTests
        fixture = self.fixture(FixedZoneCastLifecycleRuntimeTests)
        for illegal in (False, True):
            game = fixture.session(273094 + int(illegal), players=4)
            engine = game.engine
            spell = fixture.add_card(game, name="Targeted Rebound Lifecycle Fixture", ref="REBOUND")
            target = fixture.add_card(game, name="Goblin Engineer", ref="TARGET", seat="B",
                                      zone="battlefield", register=False)
            engine.state.players["A"].mana_pool.update({"C": 1, "U": 1})
            fixture.prepare_main(game)
            engine.permissions.invalidate_current()
            engine._cast("A", {"card": spell.ref, "cost_option": "normal",
                               "targets": [target.ref], "pay": "auto"})
            ref = engine.state.stack[-1].ref
            if illegal:
                engine.move_card(target.object_id, "hand", reason="invalidate", log=False)
            engine.state.priority_player = None
            seen = []
            def capture(event, host):
                seen.append((event.stack_ref, spell.zone, target.tapped, len(host.state.stack)))
            with patch("quorune.stack_resolution.ResolutionCompleted.dispatch", capture):
                engine._prepare_stack_resolution()
            self.assertEqual([] if illegal else [(ref, "exile", True, 0)], seen)
            self.assertEqual("graveyard" if illegal else "exile", spell.zone)

    def test_completion_payload(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from quorune.stack_resolution import ResolutionCompleted
        host = SimpleNamespace(semantics=Mock(), _dispatch_semantic_event=Mock(),
                               _semantic_event_sources=Mock(return_value=("observer",)))
        event = ResolutionCompleted("S1", "activated_ability_copy", "B")
        host.semantics.programs_for_event.return_value = ()
        event.dispatch(host)
        host._dispatch_semantic_event.assert_not_called()
        host.semantics.programs_for_event.return_value = ("observer",)
        event.dispatch(host)
        host._dispatch_semantic_event.assert_called_once_with(
            "stack.resolved", {"stack_ref": "S1", "stack_kind": "activated_ability_copy", "player": "B"},
            sources=("observer",),
        )

    def test_linked_dice(self):
        from test_stored_dice import StoredDiceTests
        fixture = StoredDiceTests()
        fixture.setUp()
        fixture.command("S1")
        item = fixture.host.state.stack[-1]
        store = {"op": "store_dice", "ability_pair": "private-pair", "kinds": [6, 8, 6]}
        reroll = {"op": "reroll_stored_dice", "ability_pair": "private-pair"}
        for raw in (store, reroll):
            with self.assertRaises(GameRuleError):
                arbiter_resolution_effects([raw])
        prepare_source_bound_resolution(fixture.host, item, store, 2)
        command = fixture.command("S2")
        self.assertEqual(3, len(command.offer(fixture.host, viewer="B")))
        self.assertIsNone(command.offer(fixture.host, viewer="C"))
        self.assertFalse(fixture.read("other").slots)
        item = fixture.host.state.stack[-1]
        before = fixture.checkpoint()
        for actor, selected in (("A", [1]), ("B", [0, 0]), ("B", [])):
            if selected:
                item.context["stored_dice_answer"] = {
                    "instruction": command.to_dict(), "actor": actor, "selected": selected,
                }
                with self.assertRaises(SemanticNodeError):
                    prepare_source_bound_resolution(fixture.host, item, reroll, 2)
                item.context.pop("stored_dice_answer", None)
            else:
                finish = stored_finish(fixture.host, item, reroll, selected)
                prepare_source_bound_resolution(fixture.host, item, finish, 2)
                self.assertNotIn("stored_dice_answer", item.context)
                with self.assertRaises(SemanticNodeError):
                    prepare_source_bound_resolution(fixture.host, item, reroll, 2)
            self.assertEqual(before, fixture.checkpoint())

    def test_wrong_role_and_permanent_gift(self):
        from test_impl247_22 import GiftSpellBoundaryTests
        fixture = GiftSpellBoundaryTests()
        fixture.setUp()
        fixture.program.oracle_id = "fixture"
        fixture.item.default_destination = "battlefield"
        with self.assertRaisesRegex(GameRuleError, "entry trigger"):
            prepare_resolving_stack_effects(fixture.host, fixture.item, fixture.program.effects)
        fixture.item.default_destination = "graveyard"
        for event in ("activate", "permanent.enter", "static"):
            fixture.program.event = event
            with self.assertRaisesRegex(GameRuleError, "resolution program"):
                prepare_resolving_stack_effects(fixture.host, fixture.item, fixture.program.effects)
        fixture.host._dispatch_semantic_event.assert_not_called()

    def test_consumed_shield(self):
        import test_damage_prevention_shields as shields
        fixture = self.fixture(shields.DamagePreventionShieldTests)
        engine = fixture.session(273098).engine
        source = fixture.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="source")
        fixture.shield(engine, remaining=3)
        life = engine.state.players["B"].life
        for loss in (0, 3):
            proposal = fixture.proposal(engine, source=source, target="B", amount=3)
            batch = shields.prepare_damage_batch(engine, (proposal,))
            shields.commit_prepared_damage_batch(engine, batch)
            self.assertEqual(life - loss, engine.state.players["B"].life)
            self.assertFalse(engine.state.damage_prevention_shields)
