import unittest
from types import SimpleNamespace
from unittest.mock import patch

from tests import test_fixed_zone_cast_lifecycles as zone
from tests import test_fixed_combat_entry_keyword_lifecycles as combat
from tests import test_ability_label_composition as labels
from quorune.cast_timing import ActionWindow
from quorune.rules.casting.proposal import build_cast_offer
from quorune.rules.staged_cast_lifecycles import PlotOrigin
from quorune.zone_object_state import mark_foretold_by_effect


class CastingTests(unittest.TestCase):
    def fixture(self, cls):
        cls.setUpClass()
        self.addCleanup(cls.tearDownClass)
        return cls()

    def test_repair286_sneak_CastingTests_window(self):
        state = SimpleNamespace(priority_player="A", active_player="A",
                                stack=[], phase="precombat_main")
        for resolving in (False, True):
            window = ActionWindow.capture(state, "A", during_resolution=resolving)
            self.assertEqual(not resolving, ActionWindow.from_dict(window.to_dict()).as_sorcery)

    def test_repair286_sneak_CastingTests_flash(self):
        fx = self.fixture(labels.AbilityLabelCompositionTests)
        game = fx.session(286810)
        ghost = fx.add(game.engine, labels.NAMES[0], zone="graveyard")
        fx.prepare(game, active="D", mana={"C": 2, "U": 1})
        self.assertEqual("zone_permission", build_cast_offer(game.engine, "A", ghost).reason)
        ghost.annotations["cast_from"] = ["graveyard"]
        fx.prepare(game, active="D", mana={"C": 2, "U": 1})
        fx.normal(game, ghost, {"C": 2, "U": 1})
        self.assertEqual("stack", ghost.zone)

    def test_repair286_sneak_CastingTests_sneak(self):
        fx = self.fixture(combat.FixedCombatEntryKeywordLifecycleRuntimeTests)
        session = fx.session(286190)
        engine = session.engine
        spell = fx.add_card(engine, name="Generic Sneak Adept", ref="adept", zone="graveyard")
        payer = fx.add_card(engine, name="Generic Returning Attacker", ref="payer", zone="battlefield")
        payer.attacking = "B"
        state = engine.state
        state.started = True
        state.active_player, state.phase, state.step = "A", "combat", "declare_blockers"
        state.combat = combat.CombatState(
            attackers_declared=True, blockers_declared=True, had_attacking_creature=True,
            attackers={payer.object_id: "B"}, defending_players=["B"],
            attack_target_context={payer.object_id: {
                "target": "B", "kind": "player", "defending_player": "B"}},
        )
        state.players["A"].mana_pool.update({"C": 10, "B": 5})
        from quorune.rules.casting.base_cost_options import declared_alternative_base_options
        from quorune.compiled_cast_lifecycles import compiled_fixed_cast_lifecycle_spec
        from quorune.cast_lifecycles import FixedCastLifecycleKind

        spec = compiled_fixed_cast_lifecycle_spec(engine, spell, FixedCastLifecycleKind.SNEAK)
        schema = {"alternate_costs": [spec.fixed_cost_option()]}
        self.assertEqual([], declared_alternative_base_options(
            engine, "A", spell, schema, commander_tax=0))
        spell.annotations["cast_from"] = ["graveyard"]
        engine.permissions.invalidate_current()
        state.priority_player = None
        engine._grant_priority("A")
        engine.pump()
        action = fx.cast_action(engine, spell)
        self.assertEqual(["sneak"], [opt["id"] for opt in action["cost_options"]])
        result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto",
                                         "cost_option": "sneak", "return_cards": [payer.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("hand", payer.zone)
        fx.resolve_stack_with_passes(session)
        self.assertEqual(("battlefield", "B"), (spell.zone, spell.attacking))

    def test_repair286_sneak_CastingTests_foretold(self):
        fx = self.fixture(zone.FixedZoneCastLifecycleRuntimeTests)
        session = fx.session(286143, players=3)
        engine = session.engine
        card = fx.add_card(session, name="Foretell Lifecycle Fixture", ref="FT", zone="exile")
        engine.state.players["A"].mana_pool.update({"C": 4, "U": 1})
        fx.prepare_main(session)
        mark_foretold_by_effect(card, turn_sequence=engine.state.turn_sequence, viewers=engine.seats)
        self.assertIsNone(build_cast_offer(engine, "A", card).offer)
        zone.advance_fixture_turn(engine)
        fx.prepare_main(session)
        self.assertIsNone(build_cast_offer(engine, "B", card).offer)
        action = fx.action(engine, card=card, action="cast")
        self.assertEqual(["foretell"], [opt["id"] for opt in action["cost_options"]])
        result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto",
                                         "cost_option": "foretell"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(engine.state.stack[-1].context["was_foretold"])
        self.assertFalse(any(event.code == "card.foretell" for event in engine.state.events))

    def test_repair286_sneak_CastingTests_plot(self):
        fx = self.fixture(zone.FixedZoneCastLifecycleRuntimeTests)
        session = fx.session(286170, players=3)
        engine = session.engine
        card = fx.add_card(session, name="Plot Lifecycle Fixture", ref="PL", zone="graveyard")
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        fx.prepare_main(session)
        with self.assertRaises(StopIteration):
            fx.action(engine, card=card, action="stage_cast_lifecycle")
        grant = PlotOrigin("A", card.logical_object_id, "graveyard", engine.state.turn_sequence, "fixture")
        with patch.object(type(engine.turn_priority), "plot_origins", create=True, return_value=(grant,)):
            fx.prepare_main(session)
            action = fx.action(engine, card=card, action="stage_cast_lifecycle")
            result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("exile", card.zone)
