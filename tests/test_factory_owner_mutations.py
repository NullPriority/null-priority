"""Explicit compiler and dispatch mutations, independent of registry trust."""
from dataclasses import replace
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch


def _attack(body):
    return NS(body=body, active_zone="battlefield", variant="source_attacks",
              event=NS(value="creature.attacks"),
              event_condition={"field": "card", "op": "eq", "value": "$source.ref"})


class FactoryOwnerMutationTests(unittest.TestCase):
    registry = None

    def _registry(self):
        if self.registry is not None:
            return self.registry
        from quorune.rules.capabilities import load_default_capability_registry
        return load_default_capability_registry()

    def _kill(self, owner, target, change, observe, expected, mutant, *, prop=False, transform_call=False):
        """A crash, an unreached patch or an unrelated difference is not a kill."""
        real = getattr(owner, target)
        hits = []

        def altered(*args, **kwargs):
            if transform_call:
                result = change(real, *args, **kwargs)
            else:
                value = (real.fget if prop else real)(*args, **kwargs)
                result = change(value)
            hits.append(True)
            return result

        def positive():
            observed = observe()
            if observed != expected:
                raise IncorrectOutcome(observed)
            return observed

        class IncorrectOutcome(AssertionError):
            pass

        baseline = positive()
        self.assertNotEqual(expected, mutant)
        with patch.object(owner, target, property(altered) if prop else altered):
            try:
                positive()
            except IncorrectOutcome as exc:
                observed, = exc.args
            else:
                self.assertTrue(hits, "unreached mutant")
                self.survived = True
                self.fail("mutant survived")
            self.assertTrue(hits, "unreached mutant")
            self.assertEqual(mutant, observed, "unexpected failure mode")
        restored = positive()
        self.kill = dict(target=owner.__name__ + "." + target, calls=len(hits),
                         baseline=baseline, mutated=observed, restored=restored)

    def test_empower_modal_reverses_real_loyalty_children(self):
        from quorune.compiler.modal_token_branches import ModalTokenBranchCompiler
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.token_creation_reflexive import empower_jace_instruction
        from test_fixed_choose_one_modal_spells import fatehold_record

        def observe():
            ir = compile_oracle_card(fatehold_record(), capability_registry=self._registry(),
                                     capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            face, = ir.faces
            parent, first, second = face.nodes
            draw, empower = parent.target_schema["modes"]["mode_1"]["effects"]
            self.assertEqual({"op": "draw", "count": 1, "player": "$controller", "private": True}, draw)
            self.assertEqual(2, empower_jace_instruction(empower).amount)
            for child in (first, second):
                self.assertTrue(child.exact)
                self.assertEqual("granted_activated_ability", child.kind)
                self.assertEqual(1, child.effects[0]["count"])
            return [[node.cost["loyalty_delta"], node.effects[0]["op"]] for node in (first, second)]

        correct = [[-1, "surveil"], [-3, "draw"]]
        self._kill(ModalTokenBranchCompiler, "children", lambda nodes: tuple(reversed(nodes)),
                   observe, correct, correct[::-1], prop=True)

    def test_opposing_spell_copy_loses_second_copy(self):
        from quorune import stack_spell_copy_model as model
        from quorune.compiler.fixed_stack_spell_copy import fixed_stack_spell_copy_template

        def observe():
            result = fixed_stack_spell_copy_template(
                "Copy target instant or sorcery spell an opponent controls twice. "
                "You may choose new targets for the copies.")
            self.assertEqual("opposing_controller", result[2]["controller_relation"])
            return [e["stack"] for e in result[1] if e["op"] == "copy_stack_item"]

        self._kill(model, "opposing_spell_pair", lambda v: (v[0][:1], *v[1:]), observe,
                   ["$target.0", "$target.0"], ["$target.0"])

    def test_opposing_token_pair_exiles_instead_of_sacrificing_at_end_step(self):
        from quorune import token_creation
        from test_announced_token_copy_sequence import AnnouncedTokenCopySequenceTests

        class PairScene(AnnouncedTokenCopySequenceTests):
            pass

        self.addCleanup(PairScene.doClassCleanups)
        PairScene.setUpClass()
        self.addCleanup(PairScene.tearDownClass)

        def observe():
            scene = PairScene(methodName="test_opposingcopy_next_end_step_and_source_gone")
            scene.registry = self._registry()
            self.addCleanup(scene.doCleanups)
            game, source, model = scene.pair_scene(825041)
            celebrant = scene.add(game.engine, "Cruel Celebrant")
            scene.assert_closed(game, celebrant)
            scene.pair_enter(game, source)
            scene.pair_target(game, model)
            self.assertIsNone(scene.resolve(game))
            tokens = scene.pair_tokens(game)
            self.assertEqual([40] * 4, [game.state.players[s].life for s in "ABCD"])
            cleanup = scene.pair_cleanup(game, source)
            self.assertEqual("end_step", game.state.step)
            movement, = cleanup.context["dynamic_effects"]
            self.assertEqual({t.ref for t in tokens}, {x["card"] for x in movement["cards"]})
            scene.settle(game)
            self.assertTrue(all(game.state.cards[t.object_id].zone == "outside" for t in tokens))
            self.assertFalse(any(delay.active for delay in game.state.delayed_triggers))
            return [movement.get("transition_kind"), movement["destination"],
                    [game.state.players[s].life for s in "ABCD"]]

        def exile(schedule, host, controller, cards, spec, **kwargs):
            self.assertEqual(("sacrifice", "next_end_step"), (spec.action, spec.timing))
            return schedule(host, controller, cards, replace(spec, action="exile"), **kwargs)

        self._kill(token_creation, "schedule_created_token_cleanup", exile, observe,
                   ["sacrifice", "graveyard", [42, 38, 38, 38]], [None, "exile", [40] * 4],
                   transform_call=True)

    def test_dies_exile_rejects_double_zombie_replacement(self):
        from quorune import graveyard_exile_model as model
        from quorune.compiler.graveyard_exile_templates import graveyard_exile_template

        def observe():
            result = graveyard_exile_template(
                "If a nontoken creature an opponent controls would die, instead exile that card "
                "and create a 2/2 black Zombie creature token.")
            return None if result is None else result[1]["creation"]["quantity"]

        self._kill(model, "direct_token_descriptor",
                   lambda d: dict(d, creation=dict(d["creation"], quantity=2)), observe, 1, None)

    def test_odd_reveal_loses_odd_cast_discriminator(self):
        from quorune.rules import revealed_library_cast as model
        from quorune.compiler.trigger_control_and_counter_results import _odd_library_cast_result

        text = ("Reveal the top card of your library. You may cast it without paying its mana cost "
                "if its mana value is odd. If you don't cast it, draw a card.")

        def observe():
            effect, = _odd_library_cast_result(_attack(text), text)[1]
            return model.uses_odd_library_cast(effect)

        self._kill(model, "odd_library_cast_instruction",
                   lambda d: dict(d, revealed_library_cast_by_mana_value=3), observe, True, False)

    def test_optional_player_pair_allows_one_mode(self):
        from quorune.rules import modal_selection as owner
        from quorune.compiler.modal_templates import combat_player_pair_template

        lines = ("At the beginning of combat on your turn, you may choose two. "
                 "Each mode must target a different player.",
                 "\u2022 Target player creates a 2/1 white and black Inkling creature token with flying.",
                 "\u2022 Target player draws a card and loses 1 life.",
                 "\u2022 Target player puts a +1/+1 counter on each creature they control.")
        self._kill(owner, "distinct_player_pair_schema", lambda d: dict(d, legal_mode_counts=[0, 1, 2]),
                   lambda: combat_player_pair_template(lines)["legal_mode_counts"], [0, 2], [0, 1, 2])

    def test_defender_clash_targets_controller(self):
        from quorune.rules import clash
        from quorune.compiler.clash import defender_clash_trigger_result

        text = "Clash with defending player."

        def observe():
            template, _ = defender_clash_trigger_result(_attack(text), text)
            return template[1][0]["defender"]

        self._kill(clash, "defender_clash_effect", lambda d: dict(d, defender="$controller"),
                   observe, "$context.defending_player", "$controller")

    def test_manifest_swaps_shuffled_exile_for_hand(self):
        from quorune.rules import manifest_shapes as owner
        from quorune.rules.die_roll_token_count import SOURCE_COMBAT_PLAYER_CONDITION
        from quorune.compiler.manifest_templates import shuffled_pile_trigger_template

        text = ("Exile it and the top card of your library in a face-down pile, "
                "shuffle that pile, then manifest those cards.")
        binding = NS(body=text, active_zone="battlefield", event=NS(value="damage.dealt.self"),
                     variant="source_combat_damage_player", event_condition=SOURCE_COMBAT_PLAYER_CONDITION)
        self._kill(owner, "shuffled_pile_effect", lambda d: dict(d, mode="hand"),
                   lambda: shuffled_pile_trigger_template(binding, text)[1][0]["mode"],
                   "shuffled_exile_pile", "hand")

    def test_private_order_replaces_announced_x_with_one(self):
        from quorune import library_order_model as model
        from quorune.compiler.fixed_top_order_templates import announced_top_order_template

        text = "Look at the top X cards of your library, then put them back in any order."
        ability = NS(cost_text="{X}", announced_x_symbols=1, announced_x_minimum=0,
                     zones=("battlefield",), sorcery_speed=False, activation_conditions=(),
                     activation_limit=None, effect_text=text)

        def observe():
            effect, = announced_top_order_template(ability, text)[1]
            self.assertEqual("order_library_top", effect["op"])
            return effect["count"]

        self._kill(model, "announced_top_order_effect", lambda d: dict(d, count=1),
                   observe,
                   {"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1}, 1)
