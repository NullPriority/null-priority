"""Chainer's committed one-use casts and original-entry haste through exact replay."""
from quorune.rules.capabilities import read_capability_registry_document
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.nonhand_cast_entry_haste import TEMPLATE as HASTE_TEMPLATE, entry_haste_program_dependencies
from quorune.rules.resolved_graveyard_creature_cast import (
    STATS_FIELD, TEMPLATE as CAST_TEMPLATE, current_creature_cast_receipts, graveyard_creature_grant_dependencies,
)
from quorune.source_entry_cast_information import SOURCE_ENTRY_CAST_INFORMATION_FIELD
from scripts.build_test_database import build_fixture_database


CHAINER = "Chainer, Nightmare Adept"


class ChainerGraveyardHasteTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        local = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        base = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
        wanted = {"Generic Bound Commander", "Generic Bound Plains"}
        base["cards"] = [row for row in base["cards"] if row["name"] in wanted]
        base["cards"].append({
            "oracle_id": "5d451958-25f3-4e70-8be2-c832f60f39e9", "name": "Serpent's Soul-Jar",
            "mana_cost": "{2}{B}", "cmc": 3.0, "type_line": "Artifact", "layout": "normal",
            "colors": ["B"], "color_identity": ["B"], "keywords": [], "legalities": {"commander": "legal"},
            "oracle_text": (
                "Whenever an Elf you control dies, exile it.\n"
                "{T}, Pay 2 life: Until end of turn, you may cast a creature spell from among cards "
                "exiled with this artifact."
            ),
        })
        base["rulings"] = []
        basics = local / "basic.json"
        basics.write_text(json.dumps(base), encoding="utf-8")
        db_path = local / "chainer.sqlite3"
        build_fixture_database([basics, fixtures / "chainer-graveyard-haste-cards.json",
                                fixtures / "hofri-ghostforge-cards.json"], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Chainer native scope", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @staticmethod
    def current(game, card):
        return game.state.cards[card.object_id]

    def accept(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def begin(self, game, *, active="A", opposing_mana=None):
        self.prepare(game, actor="A", active=active, mana={"C": 18, "B": 5, "R": 5, "U": 6, "G": 6})
        if opposing_mana:
            game.state.players["B"].mana_pool.update(opposing_mana)
        self.checkpoint(game)

    def activate(self, game, source, discard):
        self.priority(game, "A")
        source = self.current(game, source)
        ability, = [ability for ability in game.engine._activated_abilities(source)
                    if ability.cost_text.casefold() == "discard a card"]
        command = {"action_id": f"activate:{source.ref}:{ability.ability_id}", "cost_cards": [discard.ref]}
        self.accept(game, "A", command)
        self.assertEqual("graveyard", self.current(game, discard).zone)
        item, = game.state.stack
        self.assertEqual(("activated_ability", [], source.object_id), (item.kind, item.targets, item.source_object_id))
        return command

    def choices(self, game, card, actor="A"):
        self.priority(game, actor)
        decision = game.packet("pilot:" + actor, full=True)["decision"]
        actions = decision["ctx"]["legal"]["actions"]
        return next((row["cost_options"] for row in actions if row["id"] == f"cast:{card.ref}"), [])

    def cast_with(self, game, card, option):
        self.priority(game, "A")
        self.accept(game, "A", {"action_id": f"cast:{card.ref}", "cost_option": option["id"], "pay": "auto"})

    def finish(self, game):
        while (decision := self.resolve(game)) is not None:
            self.assertEqual("trigger.order", decision.kind)
            seat, = decision.actors
            rows = game.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["triggers"]
            self.accept(game, seat, {"action_id": "order", "triggers": [row["id"] for row in rows]})

    def haste(self, game, card):
        return "haste" in game.engine._combat_keywords(self.current(game, card))

    def activate_linked_cast(self, game, source):
        self.priority(game, "A")
        ability, = game.engine._activated_abilities(self.current(game, source))
        life = game.state.players["A"].life
        command = {"action_id": f"activate:{source.ref}:{ability.ability_id}"}
        self.reject(game, "C", command)
        self.accept(game, "A", command)
        self.assertTrue(self.current(game, source).tapped)
        self.assertEqual(life - 2, game.state.players["A"].life)
        self.finish(game)

    def test_linked_death_cast_trigger_callback_and_whole_pair(self):
        from unittest.mock import Mock
        from quorune.compiler.ir_model import SourceSpan
        from quorune.compiler.linked_death_upkeep import linked_death_upkeep_compiler
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules import linked_death_cast as cast

        record = self.db.lookup("Serpent's Soul-Jar", fuzzy=False)
        first, second = record.oracle_text.splitlines()
        start = len(first) + 1
        rows = [(first, first, SourceSpan(0, len(first), 1)),
                (second, second, SourceSpan(start, start + len(second), 2))]
        fallback = Mock(return_value=None)
        callback = linked_death_upkeep_compiler(
            fallback, material_rows=rows, card_name=record.name, permanent=True,
        )
        args = dict(node_id="front:n1", line=first, span=rows[0][2], card_name=record.name,
                    capability_registry=self.registry, capability_profile="commander_review",
                    trusted_mechanics=frozenset(), residuals=[])
        for extra in ({}, {"material_line": first}, {"material_line": None}):
            node = callback(**args, **extra)
            self.assertTrue(node.exact)
            self.assertEqual((cast.instruction("exile"),), node.effects)
        fallback.assert_not_called()
        altered = {**args, "material_line": first.replace("Elf", "Goblin")}
        self.assertIsNone(callback(**altered))
        fallback.assert_called_once_with(**altered)
        self.assertIs(fallback, linked_death_upkeep_compiler(
            fallback, material_rows=rows[:1], card_name=record.name, permanent=True))
        report = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", report.status, report.material_residuals)
        self.assertEqual(["exile", "grant"], [
            effect[cast.FIELD] for node in report.faces[0].nodes for effect in node.effects if cast.FIELD in effect
        ])

    def test_linked_death_cast_pair_and_price_fail_closed(self):
        from quorune.rules.linked_death_cast import dependencies, pair_blockers
        from quorune.rules.turn_cast_grant_model import TurnCastGrantSpec, resolved_graveyard_creature_grant

        game = self.session(164011)
        source = self.add(game.engine, "Serpent's Soul-Jar")
        self.assert_closed(game, source)
        programs = tuple(game.engine.semantics.programs_for_oracle(source.oracle_id))
        trigger, = [row for row in programs if row.event == "creature.dies"]
        grant, = [row for row in programs if row.event == "activate"]
        self.assertFalse(pair_blockers(programs))
        self.assertTrue(pair_blockers((grant,)))
        self.assertTrue(pair_blockers((trigger,)))
        with self.assertRaises(ValueError):
            dependencies(replace(grant, cost_schema={**grant.cost_schema, "life_payment": 1}))
        with self.assertRaises(ValueError):
            dependencies(replace(trigger, event_condition={"all": trigger.event_condition["all"][:1]}))
        spec = resolved_graveyard_creature_grant(linked=True)
        self.assertEqual(spec, TurnCastGrantSpec.from_dict(spec.to_dict()))
        with self.assertRaises(ValueError):
            TurnCastGrantSpec.from_dict({**spec.to_dict(), "origins": ["graveyard"]})

    def test_linked_death_cast_ordinary_payment_rollback_one_use_and_replay(self):
        game = self.session(164012)
        source = self.add(game.engine, "Serpent's Soul-Jar")
        first = self.add(game.engine, "Elvish Visionary", seat="B", ref="BORROWED-ELF")
        second = self.add(game.engine, "Elvish Visionary", ref="OTHER-ELF")
        alien = self.add(game.engine, "Elvish Visionary", seat="C", ref="OPPONENT-ELF")
        unrelated = self.add(game.engine, "Elvish Visionary", zone="exile", ref="UNRELATED-ELF")
        bear = self.add(game.engine, "Grizzly Bears")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        game.engine.change_control(first.object_id, "A", reason="Borrow an Elf before its death")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 8, "W": 2, "G": 2})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.cast_for(game, "A", wrath)
        self.finish(game)
        self.assertEqual(["exile", "exile", "graveyard", "graveyard"],
                         [self.current(game, card).zone for card in (first, second, alien, bear)])
        self.assertFalse(self.choices(game, first))
        self.activate_linked_cast(game, source)
        self.assertFalse(self.choices(game, unrelated))
        self.reject(game, "B", {"action_id": f"cast:{first.ref}", "pay": "auto"})
        game = self.replay(game, load=True)
        option, = self.choices(game, first)
        self.assertEqual(source.ref, option["permission_source"])
        self.assertTrue(self.choices(game, second))
        self.reject(game, "A", {"action_id": f"cast:{first.ref}", "cost_option": option["id"],
                                "pay": "manual", "payment": {"C": 99}})
        self.assertEqual([option], self.choices(game, first))
        self.cast_with(game, first, option)
        self.finish(game)
        self.assertEqual(("battlefield", "A", "B"), (self.current(game, first).zone,
                         self.current(game, first).controller, self.current(game, first).owner))
        self.assertFalse(self.choices(game, second))
        self.replay(game, load=True)

    def test_linked_death_cast_removed_card_never_joins_source_link(self):
        game = self.session(164013)
        source = self.add(game.engine, "Serpent's Soul-Jar")
        elf = self.add(game.engine, "Elvish Visionary")
        kill = self.add(game.engine, "Murder", zone="hand")
        cremate = self.add(game.engine, "Cremate", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.begin(game, opposing_mana={"B": 1})
        self.cast_for(game, "A", kill, [elf.ref])
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "B", cremate, [elf.ref])
        self.finish(game)
        self.assertEqual("exile", self.current(game, elf).zone)
        self.activate_linked_cast(game, source)
        self.assertFalse(self.choices(game, elf))
        self.replay(game, load=True)

    def test_linked_death_cast_verified_withdrawal(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.rules.evidence import validate_capability_evidence_index
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.rules.linked_death_cast import CAPABILITY
        from scripts.update_capability_evidence import build_index, discover_tests
        from test_controller_creature_keyword_absence import register_card

        original, _ = register_card(self.db, self.registry, "Serpent's Soul-Jar")
        self.assertTrue(original["strict_capability_ready"], original["blockers"])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == CAPABILITY).update(
            status="blocked", blockers=["Linked death cast authority withdrawn"])
        withdrawn = CapabilityRegistry(raw)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=raw, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        withdrawn.mark_evidence_verified(validate_capability_evidence_index(index, registry=withdrawn))
        for name, expected in (("Serpent's Soul-Jar", False), (CHAINER, True)):
            report, _ = register_card(self.db, withdrawn, name)
            self.assertEqual(expected, report["strict_capability_ready"], report["blockers"])

    def _linked_death_cast_witness(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Serpent's Soul-Jar")
        elf = self.add(game.engine, "Elvish Visionary")
        kill = self.add(game.engine, "Murder", zone="hand")
        land = self.add(game.engine, "Plains", ref="jar-flicker-land")
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.begin(game)
        self.cast_for(game, "A", kill, [elf.ref])
        self.finish(game)
        self.assertEqual("exile", self.current(game, elf).zone)
        self.assertFalse(self.choices(game, elf))
        self.activate_linked_cast(game, source)
        self.assertEqual(1, len(self.choices(game, elf)), "The committed death link must offer one cast")
        return game, source, elf, land, flicker

    def test_linked_death_cast_missing_link_mutation(self):
        from unittest.mock import patch
        from quorune import linked_ability_exile_state

        self._linked_death_cast_witness(164014)
        with patch.object(linked_ability_exile_state, "record_linked_ability_exile", return_value=()):
            with self.assertRaisesRegex(AssertionError, "The committed death link must offer one cast"):
                self._linked_death_cast_witness(164015)

    def test_linked_death_cast_blink_separates_allowances(self):
        game, source, elf, land, flicker = self._linked_death_cast_witness(164016)
        old = self.current(game, source).logical_object_id
        old_option, = self.choices(game, elf)
        self.cast_for(game, "A", flicker, [source.ref, land.ref])
        self.finish(game)
        self.assertNotEqual(old, self.current(game, source).logical_object_id)
        self.activate_linked_cast(game, self.current(game, source))
        game = self.replay(game, load=True)
        surviving, = self.choices(game, elf)
        self.assertEqual(old_option["id"], surviving["id"])
        self.cast_with(game, elf, surviving)
        self.finish(game)
        self.assertEqual("battlefield", self.current(game, elf).zone)
        remaining, = current_creature_cast_receipts(game.engine, "A", linked=True)
        self.assertEqual(self.current(game, source).logical_object_id, remaining[0].source.logical_object_id)
        self.replay(game, load=True)

    def test_linked_death_cast_off_turn_timing_and_cleanup(self):
        from quorune.rules.linked_death_cast import STATS_FIELD as LINKED_RECEIPTS

        game = self.session(164017)
        source = self.add(game.engine, "Serpent's Soul-Jar")
        elf = self.add(game.engine, "Elvish Visionary")
        kill = self.add(game.engine, "Murder", zone="hand")
        self.assert_closed(game, source)
        previous_seat = game.state.turn_order[game.state.turn_order.index("A") - 1]
        self.prepare(game, actor="A", active=previous_seat, mana={"C": 6, "B": 2, "G": 1})
        game.state.current_turn = replace(game.state.current_turn, player=previous_seat)
        game.state.last_normal_turn_player = previous_seat
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)
        self.cast_for(game, "A", kill, [elf.ref])
        self.finish(game)
        self.activate_linked_cast(game, source)
        self.assertEqual("exile", self.current(game, elf).zone)
        self.assertEqual(1, len(current_creature_cast_receipts(game.engine, "A", linked=True)))
        self.assertFalse(self.choices(game, elf))
        self.reject(game, "A", {"action_id": f"cast:{elf.ref}", "pay": "auto"})
        previous = game.state.turn_sequence
        for _ in range(100):
            if game.state.active_player == "A" and game.state.turn_sequence > previous:
                break
            pending = game.state.pending_decision
            actor, = pending.actors
            if pending.kind == "priority":
                command = {"action_id": "pass"}
            elif pending.kind == "cleanup.discard":
                context = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
                command = {"action_id": "discard", "cards": [
                    row["id"] for row in context["hand"][:context["count"]]
                ]}
            else:
                self.assertEqual("combat.attackers", pending.kind)
                command = {"action_id": "attack", "attackers": {}}
            self.accept(game, actor, command)
        else:
            self.fail("The next turn of the activation controller did not begin")
        self.assertNotIn(LINKED_RECEIPTS, game.state.players["A"].stats)
        self.assertFalse(current_creature_cast_receipts(game.engine, "A", linked=True))
        self.replay(game, load=True)

    def grants(self, game):
        return current_creature_cast_receipts(game.engine, "A")

    def test_source_departure_and_failed_cast_preserve_distinct_normal_permission(self):
        game = self.session(164001)
        source = self.add(game.engine, CHAINER)
        discard = self.add(game.engine, "Plains", zone="hand")
        self_cast = self.add(game.engine, "Squee, the Immortal", zone="graveyard")
        bear = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        spare = self.add(game.engine, "Ambush Viper", zone="graveyard")
        foreign = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="opponent-grave")
        removal = self.add(game.engine, "Murder", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.begin(game, opposing_mana={"C": 1, "B": 2})
        self.activate(game, source, discard)
        self.assertFalse(self.grants(game))
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.finish(game)
        self.assertEqual(1, len(self.grants(game)))
        self.assertFalse(self.choices(game, foreign))
        game = self.replay(game, load=True)
        choices = self.choices(game, self_cast)
        separate, = [row for row in choices if not row.get("permission_source")]
        granted, = [row for row in choices if row.get("permission_source") == source.ref]
        self.reject(game, "A", {"action_id": f"cast:{self_cast.ref}", "cost_option": granted["id"],
                                "pay": "manual", "payment": {"C": 99}})
        self.assertEqual(1, len(self.grants(game)))
        self.cast_with(game, self_cast, separate)
        self.finish(game)
        self.assertEqual(1, len(self.grants(game)))
        choice, = self.choices(game, bear)
        self.assertEqual(source.ref, choice["permission_source"])
        self.cast_with(game, bear, choice)
        self.finish(game)
        self.assertFalse(self.grants(game))
        self.assertFalse(self.choices(game, spare))
        self.replay(game, load=True)

    def test_actual_discard_once_per_incarnation_and_separate_resolved_uses(self):
        game = self.session(164002)
        source = self.add(game.engine, CHAINER)
        land = self.add(game.engine, "Plains", ref="flicker-land")
        first = self.add(game.engine, "Grizzly Bears", zone="hand", ref="first-graveyard-creature")
        second = self.add(game.engine, "Grizzly Bears", zone="hand", ref="second-graveyard-creature")
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        self.assert_closed(game, source)
        self.begin(game)
        command = self.activate(game, source, first)
        self.finish(game)
        identity = self.current(game, source).logical_object_id
        self.priority(game, "A")
        self.reject(game, "A", {**command, "cost_cards": [second.ref]})
        self.cast_for(game, "A", flicker, [source.ref, land.ref])
        self.finish(game)
        self.assertNotEqual(identity, self.current(game, source).logical_object_id)
        self.assertTrue(self.haste(game, source))
        self.activate(game, source, second)
        self.finish(game)
        self.assertEqual(2, len(self.grants(game)))
        game = self.replay(game, load=True)
        options = self.choices(game, first)
        self.assertEqual(2, len({row["id"] for row in options}))
        self.cast_with(game, first, options[0])
        self.finish(game)
        self.assertTrue(self.haste(game, first))
        self.assertEqual(1, len(self.grants(game)))
        option, = self.choices(game, second)
        self.cast_with(game, second, option)
        self.finish(game)
        self.assertTrue(self.haste(game, second))
        self.assertFalse(self.grants(game))
        self.replay(game, load=True)

    def test_entry_distinguishes_own_hand_opponent_spell_reanimation_and_token(self):
        game = self.session(164003)
        source = self.add(game.engine, CHAINER)
        own = self.add(game.engine, "Grizzly Bears", zone="hand", ref="own-hand-creature")
        foreign = self.add(game.engine, "Ambush Viper", seat="B", zone="hand")
        reanimated = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="uncast-creature")
        takeover = self.add(game.engine, "Aethersnatch", zone="hand")
        reanimate = self.add(game.engine, "Reanimate", zone="hand")
        fodder = self.add(game.engine, "Dragon Fodder", zone="hand")
        self.assert_closed(game, source)
        self.begin(game, opposing_mana={"C": 1, "G": 1})
        self.cast_for(game, "A", own)
        self.finish(game)
        self.assertFalse(self.haste(game, own))
        self.cast_for(game, "B", foreign)
        spell, = game.state.stack
        self.cast_for(game, "A", takeover, [spell.ref])
        self.resolve_top(game)
        self.resolve_top(game)
        trigger, = game.state.stack
        cast = trigger.context[SOURCE_ENTRY_CAST_INFORMATION_FIELD]["cast"]
        self.assertEqual("A", trigger.context["intervening_condition_controller"])
        self.assertEqual(("B", "B", "hand", "A"), (cast["caster"], cast["origin_owner"], cast["origin"], trigger.controller))
        game = self.replay(game, load=True)
        self.finish(game)
        self.assertTrue(self.haste(game, foreign))
        self.cast_for(game, "A", reanimate, [reanimated.ref])
        self.resolve_top(game)
        trigger, = game.state.stack
        self.assertIsNone(trigger.context[SOURCE_ENTRY_CAST_INFORMATION_FIELD]["cast"])
        self.finish(game)
        self.assertTrue(self.haste(game, reanimated))
        self.cast_for(game, "A", fodder)
        self.finish(game)
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        self.assertTrue(all(not self.haste(game, card) for card in tokens))
        self.replay(game, load=True)

    def test_entry_haste_keeps_the_original_creature_incarnation_after_source_leaves(self):
        game = self.session(164006)
        source = self.add(game.engine, CHAINER)
        land = self.add(game.engine, "Plains", ref="original-entry-flicker-land")
        original = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        reanimate = self.add(game.engine, "Reanimate", zone="hand")
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        removal = self.add(game.engine, "Murder", seat="B", zone="hand")
        self.assert_closed(game, source)
        self.begin(game, opposing_mana={"C": 1, "B": 2})
        self.cast_for(game, "A", reanimate, [original.ref])
        self.resolve_top(game)
        old = self.current(game, original).logical_object_id
        trigger, = game.state.stack
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        game = self.replay(game, load=True)
        self.cast_for(game, "A", flicker, [original.ref, land.ref])
        self.finish(game)
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.assertNotEqual(old, self.current(game, original).logical_object_id)
        self.assertFalse(self.haste(game, original))
        self.replay(game, load=True)

    def test_off_turn_flash_uses_normal_timing_and_haste_expires_at_controllers_turn(self):
        game = self.session(164004)
        source = self.add(game.engine, CHAINER)
        discard = self.add(game.engine, "Plains", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        flash = self.add(game.engine, "Ambush Viper", zone="graveyard")
        self.assert_closed(game, source)
        turn_order = game.state.turn_order
        previous_seat = turn_order[turn_order.index("A") - 1]
        self.begin(game, active=previous_seat)
        game.state.current_turn = replace(game.state.current_turn, player=previous_seat)
        game.state.last_normal_turn_player = previous_seat
        self.checkpoint(game)
        self.activate(game, source, discard)
        self.finish(game)
        self.assertFalse(self.choices(game, bear))
        option, = self.choices(game, flash)
        self.cast_with(game, flash, option)
        self.finish(game)
        self.assertTrue(self.haste(game, flash))
        previous = game.state.turn_sequence
        for _ in range(100):
            if game.state.active_player == "A" and game.state.turn_sequence > previous:
                break
            pending = game.state.pending_decision
            actor, = pending.actors
            if pending.kind == "priority":
                command = {"action_id": "pass"}
            elif pending.kind == "cleanup.discard":
                context = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]
                command = {"action_id": "discard", "cards": [
                    row["id"] for row in context["hand"][:context["count"]]
                ]}
            else:
                self.assertEqual("combat.attackers", pending.kind)
                command = {"action_id": "attack", "attackers": {}}
            self.accept(game, actor, command)
        else:
            self.fail("The next turn of the trigger controller did not begin")
        self.assertFalse(self.haste(game, flash))
        self.assertNotIn(STATS_FIELD, game.state.players["A"].stats)
        self.replay(game, load=True)


    def test_binding_rejects_unbounded_activation_and_token_entry_mutations(self):
        game = self.session(164007)
        source = self.add(game.engine, CHAINER)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        grant, = [entry for entry in programs if entry.provenance.get("template_id") == CAST_TEMPLATE]
        haste, = [entry for entry in programs if entry.provenance.get("template_id") == HASTE_TEMPLATE]
        self.assertTrue(graveyard_creature_grant_dependencies(grant))
        self.assertTrue(entry_haste_program_dependencies(haste))
        with self.assertRaises(ValueError):
            graveyard_creature_grant_dependencies(replace(grant, cost_schema={
                key: value for key, value in grant.cost_schema.items() if key != "activation_limit"
            }))
        conditions = [{**dict(term), "value": True} if term["field"] == "token" else dict(term)
                      for term in haste.event_condition["all"]]
        with self.assertRaises(ValueError):
            entry_haste_program_dependencies(replace(haste, event_condition={"all": conditions}))
