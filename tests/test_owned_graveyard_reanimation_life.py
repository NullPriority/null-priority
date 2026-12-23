"""Native proof for the mandatory own-graveyard return and mana-value life loss."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_granted_skulk import record


_BODY = "Return target creature card from your graveyard to the battlefield. You lose life equal to that card's mana value."
_HEAD = "When this creature enters, "
JUNJI = "Junji, the Midnight Sky"


class OwnedGraveyardReanimationCompilerTests(unittest.TestCase):
    def test_delver_body_keeps_the_owned_creature_target_and_the_complete_life_result(self):
        registry = load_default_capability_registry()

        def compile_body(text):
            return compile_oracle_card(record(text, "Creature — Zombie"), capability_registry=registry,
                                       capability_profile="commander_review")

        ir = compile_body(_HEAD + _BODY)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = ir.faces[0].nodes
        self.assertEqual("permanent.enter.self", trigger.event)
        self.assertEqual("you", trigger.target_schema["owner_relation"])
        self.assertEqual(["creature"], trigger.target_schema["types_any"])
        self.assertEqual(["reanimate", "lose_life"], [effect["op"] for effect in trigger.effects])
        self.assertIn("quantity_expression.graveyard_target_mana_value", trigger.capability_dependencies)
        for changed in (
            _BODY.replace("your graveyard", "their graveyard"),
            _BODY.replace("target creature card", "up to two target creature cards"),
            _BODY.replace("that card's mana value", "its controller's life total"),
        ):
            with self.subTest(changed=changed):
                self.assertNotEqual("exact", compile_body(_HEAD + changed).status)

        existing = compile_body(
            _HEAD + "Put target creature card from a graveyard onto the battlefield under your control. "
                    "You lose life equal to that card's mana value."
        )
        self.assertEqual("exact", existing.status, existing.material_residuals)
        self.assertEqual("any", existing.faces[0].nodes[0].target_schema["owner_relation"])


class OwnedGraveyardReanimationLifeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "owned-graveyard-reanimation.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/owned-graveyard-reanimation-life-cards.json"], path)
        cls.use_database(path)

    @classmethod
    def use_database(cls, path):
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Owned graveyard witness",
            [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)], [commander])

    def cast_delver(self, game, delver):
        scenario.prepare_checkpoint(self, game, delver, mana={"B": 2, "C": 3})
        self.cast(game, "A", delver)
        self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
        self.assertEqual("battlefield", game.state.cards[delver.object_id].zone)

    def test_native_delver_uses_the_original_graveyard_mana_value_through_entry_copy_and_reload(self):
        game = self.session(608020801)
        delver = self.add(game.engine, "Phyrexian Delver", zone="hand")
        clone = self.add(game.engine, "Clone", zone="graveyard")
        zero = self.add(game.engine, "Ornithopter", ref="zero-mana-copy-choice")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="other-graveyard")
        private = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="private-delver-choice-witness")
        self.assert_closed(game, clone)
        self.cast_delver(game, delver)
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": "choose", "targets": [foreign.ref]})
        self.assertFalse(rejected.ok, rejected.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.target(game, "A", [clone.ref])
        self.until(game, lambda current: current.state.pending_decision.kind == "replacement.order")
        self.assertEqual(40, game.state.players["A"].life)
        game = self.replay(game, load=True)
        option = next(row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                      if zero.ref in row["id"])
        accepted = game.act("pilot:A", {"action_id": "choose", "choices": {"replacement": option["id"]}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.settle(game)
        copied = game.state.cards[clone.object_id]
        self.assertEqual("battlefield", copied.zone)
        self.assertEqual("A", copied.controller)
        self.assertEqual("Ornithopter", game.engine.display_name(copied.object_id))
        self.assertEqual(36, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_native_delver_returns_the_owned_creature_and_loses_its_mana_value(self):
        game = self.session(608020802)
        delver = self.add(game.engine, "Phyrexian Delver", zone="hand")
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        self.cast_delver(game, delver)
        self.target(game, "A", [target.ref])
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[target.object_id].zone)
        self.assertEqual("A", game.state.cards[target.object_id].controller)
        self.assertEqual(38, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_native_delver_with_an_illegal_original_target_does_not_lose_life(self):
        game = self.session(608020803)
        delver = self.add(game.engine, "Phyrexian Delver", zone="hand")
        target = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        purge = self.add(game.engine, "Coffin Purge", seat="B", zone="hand")
        game.state.players["B"].mana_pool["B"] = 1
        self.assert_closed(game, purge)
        self.cast_delver(game, delver)
        self.target(game, "A", [target.ref])
        self.cast(game, "B", purge, (target.ref,))
        self.settle(game)
        self.assertEqual("exile", game.state.cards[target.object_id].zone)
        self.assertEqual(40, game.state.players["A"].life)
        self.replay(game, load=True)

    def test_junji_compiles_the_complete_modal_death_and_non_dragon_target(self):
        from copy import deepcopy
        from dataclasses import replace
        from unittest.mock import patch
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.reanimation_templates import FIXED_NON_DRAGON_REANIMATION_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import build_index, discover_tests
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup(JUNJI, fuzzy=False)
        profile = "commander_review"
        compiled = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        self.assertEqual(2, len(compiled.faces[0].nodes))
        passive, death = compiled.faces[0].nodes
        self.assertEqual(card.oracle_text.splitlines()[0], passive.text)
        self.assertEqual("\n".join(card.oracle_text.splitlines()[1:]), death.text)
        self.assertEqual("creature.dies.self", death.event)
        self.assertEqual("battlefield", death.active_zone)
        modes = death.target_schema["modes"]
        self.assertEqual([], modes["mode_1"]["groups"])
        group, = modes["mode_2"]["groups"]
        self.assertEqual(["dragon"], group["subtypes_none"])
        self.assertEqual(["creature"], group["types_any"])
        self.assertEqual(["graveyard"], group["zones"])
        self.assertEqual("any", group["owner_relation"])
        self.assertEqual(["reanimate", "lose_life"], [leaf["op"] for leaf in modes["mode_2"]["effects"]])
        self.assertIn(FIXED_NON_DRAGON_REANIMATION_CAPABILITY, death.capability_dependencies)
        self.assertIn("choice.affected_player.fixed_discard", death.capability_dependencies)
        self.assertIn("life.change.effect", death.capability_dependencies)

        binding, semantics = register_card(self.db, self.registry, JUNJI)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        program, = [member for member in semantics.programs_for_oracle(card.oracle_id)
                    if member.event == "creature.dies.self"]
        deps = tuple(dep for dep in program.capability_dependencies if dep != FIXED_NON_DRAGON_REANIMATION_CAPABILITY)
        missing = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=profile).to_dict())
        failed = bind_semantic_program_runtime(missing, capability_registry=self.registry, profile=profile)
        self.assertFalse(failed["strict"], failed)

        for text in (card.oracle_text.replace("non-Dragon", "non-unknownsubtype"),
                     card.oracle_text.replace("You lose 2 life.", "That card loses 2 life."),
                     card.oracle_text.replace("from a graveyard", "from an opponent's library")):
            with self.subTest(text=text):
                changed = compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry,
                                              capability_profile=profile)
                self.assertNotEqual("exact", changed.status)
        raw = deepcopy(read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json"))
        authority = next(row for row in raw["capabilities"] if row["id"] == FIXED_NON_DRAGON_REANIMATION_CAPABILITY)
        authority.update(status="blocked", blockers=["Withhold non-Dragon graveyard selection"])
        registry = CapabilityRegistry(raw)
        evidence = build_index(registry_value=raw,
            declaration_source=read_evidence_document(ROOT / "platform/capability-evidence-declarations.json"),
            discovered_test_ids=set(discover_tests(ROOT).values()))
        registry.mark_evidence_verified(validate_capability_evidence_index(evidence, registry=registry))
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=registry, capability_profile=profile).status)
        from quorune.compiler import reanimation_templates
        original = reanimation_templates._quality_fields
        with patch.object(reanimation_templates, "_quality_fields",
                          side_effect=lambda value: None if value.casefold() == "non-dragon creature" else original(value)):
            self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile).status)

    def junji_act(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertIs(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def junji_death(self, game, junji, spell):
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, junji)
        self.assert_closed(game, spell)
        self.prepare(game)
        game.state.players["C"].mana_pool.update({"B": 2, "C": 1})
        game.state.players["D"].mana_pool["B"] = 1
        self.checkpoint(game)
        self.cast_for(game, "C", spell, [junji.ref])
        self.resolve_top(game)

    def junji_modes(self, game, seat, source):
        self.assertEqual(("semantic.target", [seat]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        schema = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["target_schema"]
        self.assertEqual(["mode_1", "mode_2"], schema["legal_modes"])
        return schema

    def test_junji_untargeted_discard_mode_uses_apnap_and_short_hands_and_replays(self):
        game = self.session(880100)
        junji = self.add(game.engine, JUNJI)
        for seat in "BCD":
            for oid in tuple(game.state.players[seat].zones["hand"]):
                game.engine.move_card(oid, "library", position="bottom", log=False, semantic_events=False)
        b_cards = [self.add(game.engine, "Plains", seat="B", zone="hand", ref=f"junji-private-B-{index}")
                   for index in range(3)]
        c_card = self.add(game.engine, "Plains", seat="C", zone="hand", ref="junji-private-C")
        eligible = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        murder = self.add(game.engine, "Murder", seat="C", zone="hand")
        self.junji_death(game, junji, murder)
        self.junji_modes(game, "A", junji)
        self.junji_act(game, "A", {"action_id": "choose", "modes": ["mode_1"], "targets": [eligible.ref]}, valid=False)
        game = self.replay(game, load=True)
        self.junji_act(game, "A", {"action_id": "choose", "modes": ["mode_1"]})
        stack = game.state.stack[-1]
        self.assertEqual(["mode_1"], stack.modes)
        self.assertEqual([], stack.targets)

        pending = self.resolve(game)
        self.assertEqual(("choice.apnap", ["B"]), (pending.kind, pending.actors))
        ctx = game.packet("pilot:B", full=True)["decision"]["ctx"]
        self.assertEqual(2, ctx["count"])
        self.assertEqual({card.ref for card in b_cards}, set(ctx["options"]))
        self.assertNotIn(c_card.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.junji_act(game, "B", {"action_id": "choose", "cards": [b_cards[0].ref, c_card.ref]}, valid=False)
        self.junji_act(game, "B", {"action_id": "choose", "cards": [card.ref for card in b_cards[:2]]})

        self.assertEqual(("choice.apnap", ["C"]), (game.state.pending_decision.kind, game.state.pending_decision.actors))
        ctx = game.packet("pilot:C", full=True)["decision"]["ctx"]
        self.assertEqual(1, ctx["count"])
        self.assertEqual({c_card.ref}, set(ctx["options"]))
        self.assertNotIn(b_cards[0].ref, json.dumps(game.packet("pilot:C", full=True)))
        self.assertEqual(("hand", "hand"), tuple(game.state.cards[card.object_id].zone for card in b_cards[:2]))
        self.assertEqual((40, 40, 40, 40), tuple(game.state.players[seat].life for seat in "ABCD"))
        game = self.replay(game, load=True)
        self.junji_act(game, "C", {"action_id": "choose", "cards": [c_card.ref]})
        self.settle(game)
        self.assertEqual((40, 38, 38, 38), tuple(game.state.players[seat].life for seat in "ABCD"))
        self.assertEqual(("graveyard", "graveyard", "hand"),
                         tuple(game.state.cards[card.object_id].zone for card in b_cards))
        self.assertEqual("graveyard", game.state.cards[c_card.object_id].zone)
        self.assertFalse(game.state.players["D"].zones["hand"])
        self.assertEqual("graveyard", game.state.cards[eligible.object_id].zone)
        self.replay(game, load=True)

    def test_junji_reanimation_excludes_dragons_and_rechecks_the_original_target(self):
        for remove_target in (False, True):
            with self.subTest(remove_target=remove_target):
                game = self.session(880110 + remove_target)
                junji = self.add(game.engine, JUNJI)
                game.engine.change_control(junji.object_id, "B", reason="Prepare former controller")
                target = self.add(game.engine, "Grizzly Bears", seat="C", zone="graveyard", ref="junji-foreign-graveyard")
                changeling = self.add(game.engine, "Changeling Outcast", zone="graveyard")
                murder = self.add(game.engine, "Murder", seat="C", zone="hand")
                purge = self.add(game.engine, "Coffin Purge", seat="D", zone="hand")
                self.junji_death(game, junji, murder)
                schema = self.junji_modes(game, "B", junji)
                self.assertIn(target.ref, schema["legal_refs"])
                self.assertNotIn(changeling.ref, schema["legal_refs"])
                self.assertNotIn(junji.ref, schema["legal_refs"])
                self.junji_act(game, "B", {"action_id": "choose", "modes": ["mode_2"], "targets": [changeling.ref]}, valid=False)
                game = self.replay(game, load=True)
                self.junji_act(game, "B", {"action_id": "choose", "modes": ["mode_2"], "targets": [target.ref]})
                stack = game.state.stack[-1]
                self.assertEqual(("B", ["mode_2"], [target.ref]), (stack.controller, stack.modes, stack.targets))
                victim = target if remove_target else junji
                self.cast_for(game, "D", purge, [victim.ref])
                self.resolve_top(game)
                self.assertEqual("exile", game.state.cards[victim.object_id].zone)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                live = game.state.cards[target.object_id]
                if remove_target:
                    self.assertEqual(("exile", 40), (live.zone, game.state.players["B"].life))
                else:
                    self.assertEqual(("battlefield", "B", "C", 38),
                                     (live.zone, live.controller, live.owner, game.state.players["B"].life))
                self.replay(game, load=True)

    def test_junji_replaced_graveyard_destination_produces_no_death_mode(self):
        game = self.session(880120)
        junji = self.add(game.engine, JUNJI)
        murder = self.add(game.engine, "Murder", seat="C", zone="hand")
        rest = self.add(game.engine, "Rest in Peace", seat="D")
        self.assert_closed(game, rest)
        self.junji_death(game, junji, murder)
        self.assertEqual("exile", game.state.cards[junji.object_id].zone)
        self.assertFalse(game.state.stack)
        self.assertEqual("priority", game.state.pending_decision.kind)
        self.replay(game, load=True)
