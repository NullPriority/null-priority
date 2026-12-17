"""CR 115 and 608.2b through native command, event and resolution owners."""

from unittest.mock import patch
import unittest

import test_graveyard_aura_entry as auras
import test_optional_stack_target_changes as changes
import test_power_damage_recipients as power
import test_source_self_optional_results as cycling
from quorune.record import authoritative_state_hash


class TargetBoundaries(unittest.TestCase):
    def fixture(self, case):
        class Isolated(case):
            pass

        Isolated.setUpClass()
        self.addCleanup(Isolated.tearDownClass)
        return Isolated()

    def denied(self, game, actor, command):
        before = authoritative_state_hash(game.state), len(game.commands)
        response = game.act("pilot:" + actor, command)
        self.assertFalse(response.ok, response.summary)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))

    def test_redirect_requires_an_actual_reselection_effect(self):
        f = self.fixture(changes.OptionalStackTargetChangeTests)
        game = f.session(2600301)
        growth = f.add(game.engine, "Giant Growth", zone="hand")
        first = f.add(game.engine, "Ashcoat Bear", seat="B", ref="initial-bear")
        other = f.add(game.engine, "Ashcoat Bear", seat="D", ref="alternate-bear")
        redirect = f.add(game.engine, "Redirect", seat="C", zone="hand")
        f._lands(game, "C", ("Island", "Island"))
        f.prepare(game, mana={"G": 1})
        f.checkpoint(game)
        f.cast(game, "A", growth, [first.ref])
        f.priority(game, "C")
        edit = {"targets": [{"ref": other.ref}]}
        command = {"action_id": "choose", **edit}
        self.denied(game, "C", command)
        original = f._spell(game, growth)
        self.assertEqual([first.ref], original.targets)
        f.cast(game, "C", redirect, [original.ref])
        schema = f._choice(game, "C")
        self.assertEqual([first.ref], schema["default"])
        self.assertIn(other.ref, schema["target_schema"]["legal_refs"])
        self.denied(game, "A", command)
        f._choose(game, "C", edit)
        game = f.replay(game, load=True)
        self.assertEqual([other.ref], f._spell(game, growth).targets)
        self.assertIsNone(f.resolve(game))
        self.assertEqual([2, 5], [game.engine._numeric_stat(c.object_id, "power")
                                   for c in (first, other)])
        f.replay(game, load=True)

    def test_deem_worthy_spell_cycle_and_trigger_have_separate_targets(self):
        f = self.fixture(cycling.SourceSelfOptionalRuntimeTests)
        for cycle in (False, True):
            with self.subTest(cycle=cycle):
                game = f.session(2600302 + cycle)
                source = f.add(game.engine, "Deem Worthy", zone="hand")
                target = f.add(game.engine, "Generic Optional Ground", seat="B")
                f.assert_closed(game, source)
                f.prepare(game, mana={"R": 5})
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                cast, = [a for a in actions if a["id"] == "cast:" + source.ref]
                activate, = [a for a in actions if a["id"].startswith("activate:" + source.ref + ":")]
                self.assertIn(target.ref, cast["target_schema"]["legal_refs"])
                self.assertFalse(activate.get("target_schema"))
                f.checkpoint(game)
                paid = {"action_id": (activate if cycle else cast)["id"], "pay": "auto"}
                selection = {"targets": [target.ref]}
                self.denied(game, "A", {**paid, **selection} if cycle else paid)
                result = game.act("pilot:A", paid if cycle else {**paid, **selection})
                self.assertTrue(result.ok, result.summary)
                if cycle:
                    self.assertEqual("semantic.target", f.resolve(game).kind)
                    f.choose(game, **selection)
                    parent, child = game.state.stack
                    self.assertFalse(parent.targets)
                    self.assertEqual("card.cycled", child.context["event"])
                    self.assertEqual([target.ref], child.targets)
                else:
                    spell, = game.state.stack
                    self.assertEqual(("spell", [target.ref]), (spell.kind, spell.targets))
                f.replay(game, load=True)

    def test_dragon_fangs_announcement_only_for_cast(self):
        f = self.fixture(auras.GraveyardAuraEntryTests)
        for direct in (False, True):
            with self.subTest(direct=direct):
                game = f.session(2600304 + direct)
                sky = f.add(game.engine, "Simic Sky Swallower", zone="hand" if direct else "battlefield")
                bear = f.add(game.engine, "Grizzly Bears", seat="D")
                aura = f.add(game.engine, "Dragon Fangs", zone="graveyard" if direct else "hand")
                f.ready(game, {"C": 5, "G": 1, "U": 1}, [sky, aura])
                if not direct:
                    offer = f.action(game, "A", aura)
                    self.assertIn(bear.ref, offer["target_schema"]["legal_refs"])
                    self.assertNotIn(sky.ref, offer["target_schema"]["legal_refs"])
                    for refs in ([], [sky.ref]):
                        self.denied(game, "A", {"action_id": offer["id"], "targets": refs, "pay": "auto"})
                engine = game.engine
                with patch.object(engine, "_dispatch_semantic_event", wraps=engine._dispatch_semantic_event) as events:
                    if direct:
                        f.cast_for(game, "A", sky)
                        f.resolve_top(game)
                        self.assertTrue(f.resolve(game))
                        result = game.act("pilot:A", {"action_id": "choose", "choice": "apply"})
                        self.assertTrue(result.ok, result.summary)
                    else:
                        f.cast(game, "A", aura, [bear.ref])
                        self.assertEqual([bear.ref], game.state.stack[-1].targets)
                    self.assertIsNone(f.resolve(game))
                announced = [c.args[1]["card_object_identity"] for c in events.call_args_list
                             if c.args[0] == "object.became_target"]
                self.assertEqual([] if direct else [bear.logical_object_id], announced)
                attached = game.state.cards[aura.object_id]
                self.assertEqual(("battlefield", (sky if direct else bear).object_id),
                                 (attached.zone, attached.attached_to))
                f.replay(game, load=True)

    def test_venom_blast_lost_groups_control_damage_counters_and_resolution(self):
        f = self.fixture(power.PowerDamageRecipientNativeTests)
        for lost in ((), (0,), (1,), (0, 1)):
            with self.subTest(lost=lost):
                replies = []

                def prepare(game, spell, source, recipient):
                    for i in lost:
                        bounce = f.add(game.engine, "Unsummon", seat="B", zone="hand", ref=f"bounce-{i}")
                        replies.append((bounce, (source, recipient)[i]))
                    game.state.players["B"].mana_pool["U"] = 2

                game, spell, bear, wall, private = f.scene("Venom Blast", before=prepare)
                item = f.cast_checked(game, spell, bear, [wall.ref])
                for bounce, target in replies:
                    f.cast(game, "B", bounce, [target.ref])
                    f.resolve_top(game)
                game = f.replay(game, load=True)
                self.assertIsNone(f.resolve(game))
                events = [e for e in game.state.events if e.details.get("stack") == item.ref]
                self.assertEqual(len(lost) < 2, any(e.code == "stack.resolve" for e in events))
                self.assertEqual(len(lost) == 2, any(
                    e.details.get("reason") == "all targets illegal on resolution" for e in events))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                for i, card in enumerate((bear, wall)):
                    self.assertEqual("hand" if i in lost else "battlefield", game.state.cards[card.object_id].zone)
                self.assertEqual(0 if 0 in lost else 2, game.state.cards[bear.object_id].counters.get("+1/+1", 0))
                self.assertEqual(0 if lost else 4, game.state.cards[wall.object_id].marked_damage)
                f.finish(game, private)
