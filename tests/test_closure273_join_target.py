"""Target announcement, fresh legality and paid mode contracts."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import test_aura_targeting_entry as aura
import test_impl247_11 as prior
import test_self_cycling_and_dies_optional_results as cycling
import test_targeting_v070 as exact
from quorune.abilities import parse_activated_abilities
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.pawprint_modes import PAWPRINT_CAPABILITY, PAWPRINT_FIELD, PawprintModeBudget
from quorune.rules.activation.graveyard_copy import activation_public_targets
from quorune.rules.casting.pawprint_costs import with_pawprint_mode_cost_options
from quorune.selection.copy_targets import materialize_single_stack_target_change
from quorune.targets import target_plan


class AnnouncementTests(unittest.TestCase):
    def test_forged_reselection_and_wrong_actor(self):
        schema = {"groups": [{"id": "seat", "selector": "opponent"}]}
        host = prior.Host(schema, ["A"], {"seat": ["A"]})
        before = deepcopy(host.item)
        decision = SimpleNamespace(actors=["B"], responses={"B": {"targets": ["C"]}},
                                   created_revision=1, continuation={"stack_ref": host.item.ref})
        with self.assertRaisesRegex(GameRuleError, "already been announced"):
            host._complete_semantic_target(decision)
        _, changed = materialize_single_stack_target_change(
            host, {"stack": host.item.ref}, {"targets": ["C"]})
        self.assertEqual(["C"], changed["B:stack-one"]["targets"])
        self.assertEqual(before, host.item)
        host.item.targets = []
        host.item.context = {}
        host.item.controller = "C"
        before = deepcopy(host.item)
        with self.assertRaisesRegex(GameRuleError, "controller changed"):
            host._complete_semantic_target(decision)
        self.assertEqual(before, host.item)

    def test_printed_budget_offer_and_commit(self):
        for budget in (PawprintModeBudget(), PawprintModeBudget(schema_version=2, printed_limit=3)):
            cost = {PAWPRINT_FIELD: budget.to_dict()}
            schema = {"mode_count": 1, "min_modes": 1, "max_modes": 3, "modes": {
                mode: {"groups": [{"id": mode + "_target_1", "count": 1, "selector": "opponent"}],
                       "effects": [], "mechanics": []} for mode in budget.mode_ids}}
            program = SimpleNamespace(cost_schema=cost, target_schema=schema,
                                      capability_dependencies=(PAWPRINT_CAPABILITY,))
            def options(response, hint=False):
                return with_pawprint_mode_cost_options(program, cost, [{"id": "base"}], response, hint=hint)

            offers = options({}, hint=True)
            for modes in ([], ["mode_1"] * budget.printed_limit, ["mode_3"], ["mode_1", "mode_2"]):
                chosen, = options({"modes": modes})
                self.assertIn(chosen, offers)
                paid = chosen["target_schema"]
                self.assertEqual(len(modes), len(target_plan(paid, tuple(paid["modes"])).groups))
            for overspend in (["mode_1"] * (budget.printed_limit + 1), ["mode_3", "mode_3"]):
                self.assertFalse(options({"modes": overspend, "printed_limit": 99}))
        for limit in (0, 6, True, "3"):
            with self.assertRaises(ValueError):
                PawprintModeBudget(schema_version=2, printed_limit=limit)
        with self.assertRaises(ValueError):
            PawprintModeBudget.from_dict({**PawprintModeBudget().to_dict(), "printed_limit": 3})


class CyclingTests(cycling.InheritedNativeFixture, unittest.TestCase):
    fixture = cycling.SelfCyclingAndDiesOptionalResultsTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    cycle = fixture.cycle

    def test_child_and_spell_bind_independently(self):
        game = self.session(273111)
        source = self.add(game.engine, "Grixis Sojourners", zone="hand")
        spell = self.add(game.engine, "Cremate", seat="B", zone="hand")
        self.prepare(game, mana={"C": 2, "B": 1})
        game.state.players["B"].mana_pool["B"] = 1
        self.checkpoint(game)
        self.cycle(game, "A", source)
        self.target(game, "A", [source.ref])
        self.cast_for(game, "B", spell, [source.ref])
        self.assertEqual([("activated_ability", []), ("triggered_ability", [source.ref]),
                          ("spell", [source.ref])],
                         [(item.kind, item.targets) for item in game.state.stack])
        self.resolve_top(game)
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)


class TargetTests(unittest.TestCase):
    fixture = exact.ExactTargetingTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    make_session = fixture.make_session
    card = staticmethod(fixture.card)
    put_spell_on_stack = fixture.put_spell_on_stack

    def test_stack_x_and_off_stack_reset(self):
        engine = self.make_session().engine
        item = self.put_spell_on_stack(engine, "B", "Sol Ring", ref="S-X")
        source = engine.state.cards[item.card_object_id]
        original = engine._effective_card_data

        def data(card, **options):
            values = original(card, **options)
            if card is source:
                return {**values, "mana_cost": "{X}{X}{R}", "mana_value": 15, "oracle_text": "X is seven."}
            return values

        def value(zone):
            group, = target_plan({"zones": [zone], "count": 1}).groups
            return next(row["mana_value"] for row in engine._target_candidate_rows("A", group)
                        if row["card"] is source)

        with patch.object(engine, "_effective_card_data", side_effect=data):
            item.x_value = 2
            self.assertEqual(5, value("stack"))
            for bad in (True, "2", -1):
                item.x_value = bad
                with self.assertRaises(GameRuleError):
                    value("stack")
            item.x_value = 2
            engine.state.stack.remove(item)
            for zone in ("graveyard", "exile"):
                engine.move_card(source.object_id, zone, log=False)
                self.assertEqual(1, value(zone))

    def test_modal_activation_filters_mandatory_equip(self):
        engine = self.make_session().engine
        source = self.card(engine, "A", "Force of Vigor")
        ability = parse_activated_abilities(card_name="Review Equipment", oracle_text="Equip {2}",
                                            keywords=("Equip",))[0]
        schema = {"mode_count": 1, "modes": {
            "equip": {"groups": [dict(ability.target_schema)]},
            "free": {"groups": []}}}
        program = SimpleNamespace(target_schema=schema, effects=[])
        public = activation_public_targets(engine, "A", source, ability, program, schema)
        self.assertEqual(["free"], public["legal_modes"])
        with self.assertRaises(GameRuleError):
            engine._validate_semantic_targets("A", program, [], modes=["equip"])
        self.assertEqual(([], {}), engine._validate_semantic_targets("A", program, [], modes=["free"]))

    def test_changed_target_schema_masks_only_changed_group(self):
        engine = self.make_session().engine
        objects = [self.card(engine, "B", name) for name in ("Sol Ring", "Panharmonicon")]
        for card in objects:
            engine.move_card(card.object_id, "battlefield", controller="B")
        item = self.put_spell_on_stack(engine, "A", "Force of Vigor", ref="S-edit")
        schema = {"groups": [{"id": key, "count": 1, "artifact": True} for key in ("one", "two")]}
        item.targets, groups = engine._validate_semantic_targets(
            "A", None, [card.ref for card in objects], target_schema=schema)
        item.context.update(target_groups=groups, target_schema_override=schema,
                            target_snapshots={ref: engine._target_snapshot(ref) for ref in item.targets})
        schema["groups"][0] = {"id": "one", "count": 1, "creature": True}
        self.assertTrue(engine._revalidate_resolution_targets(item))
        self.assertEqual([None, objects[1].ref], item.targets)
        self.assertEqual({"one": [None], "two": [objects[1].ref]}, item.context["target_groups_current"])


class AuraTests(unittest.TestCase):
    support = aura.AuraTargetingEntryEngineTests
    setUpClass = classmethod(support.setUpClass.__func__)
    tearDownClass = classmethod(support.tearDownClass.__func__)
    make_session = support.make_session
    card = staticmethod(support.card)
    fixture = support.fixture

    def test_shroud_blocks_cast_but_not_attachment(self):
        session, spell, target, records = self.fixture()
        engine = session.engine
        engine.state.players["A"].mana_pool["U"] = 1
        original = engine._effective_card_data

        def data(card, **options):
            values = original(card, **options)
            return {**values, "keywords": ["Shroud"]} if card is target else values

        with records, patch.object(engine, "_effective_card_data", side_effect=data):
            self.assertFalse(any(action.get("card") == spell.ref
                                 for action in engine._priority_action_hints("A")["actions"]))
            engine.move_card(spell.object_id, "graveyard", log=False)
            item = StackItem("return", "S-return", "spell", "A", "Return", semantic_key="test:aura-entry",
                             visibility=["A", "B"])
            engine.state.stack.append(item)
            engine._continue_resolution(stack_ref=item.ref, effects=[
                {"op": "move", "card": spell.ref, "destination": "battlefield", "controller": "A"}],
                destination=None, note="Aura entry")
            self.assertEqual("aura.entry", engine.state.pending_decision.kind)
            capability = engine.permissions.capability_for("pilot:A")
            result = engine.submit(token=capability.token, principal="pilot:A",
                                   action="choose", payload={"aura_target": target.ref})
            self.assertTrue(result.ok)
            self.assertEqual(target.object_id, spell.attached_to)
            self.assertEqual([], item.targets)
