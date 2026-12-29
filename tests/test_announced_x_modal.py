"""Announcement, payment, targeting and resolution of modal X spells."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from test_qualified_zone_event_queries import query_record
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY
from quorune.record import authoritative_state_hash
from quorune.rules.announced_x_modal import (
    ANNOUNCED_X_MODAL_CAPABILITY, DEPENDENCIES, DESTROY_MODE, LIFE_MODE, bind_announced_x_modal_targets,
)

CARD = "Heliod's Intervention"
PROFILE = "commander_review"
ORACLE = ("Choose one —\n"
          "• Destroy X target artifacts and/or enchantments.\n"
          "• Target player gains twice X life.")


_SORCERY = {
    "type_line": "Sorcery", "layout": "normal", "faces": [], "produced_mana": [],
    "power": None, "toughness": None, "loyalty": None, "defense": None,
}
_LEGALITIES = {
    "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
    "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
    "legacy": "legal", "oathbreaker": "legal", "oldschool": "not_legal", "pauper": "not_legal",
    "paupercommander": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
    "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
}
_AMOUNT_MODES = {
    "schema_version": 1,
    "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
    "cards": [
        {
            **_SORCERY,
            "name": "Invoke the Firemind", "oracle_id": "2037659f-2efe-4321-afaf-961bbec35e9e",
            "mana_cost": "{X}{U}{U}{R}", "cmc": 3.0, "released_at": "2006-02-03",
            "colors": ["R", "U"], "color_identity": ["R", "U"], "keywords": [],
            "oracle_text": "Choose one —\n• Draw X cards.\n• Invoke the Firemind deals X damage to any target.",
            "legalities": {**_LEGALITIES, "modern": "legal", "penny": "legal", "pioneer": "not_legal",
                           "predh": "legal", "premodern": "not_legal"},
        },
        {
            **_SORCERY,
            "name": "Energy Bolt", "oracle_id": "5c19db44-0eae-4d22-9bf4-7e6cdc6b9d8f",
            "mana_cost": "{X}{R}{W}", "cmc": 2.0, "released_at": "1996-10-08",
            "colors": ["R", "W"], "color_identity": ["R", "W"], "keywords": [],
            "oracle_text": ("Choose one —\n• Energy Bolt deals X damage to target player or planeswalker.\n"
                            "• Target player gains X life."),
            "legalities": {**_LEGALITIES, "modern": "not_legal", "penny": "not_legal", "pioneer": "not_legal",
                           "predh": "legal", "premodern": "legal"},
        },
        {
            **_SORCERY,
            "name": "Fascination", "oracle_id": "28f0765a-de09-4be3-b952-aee75b9ede03",
            "mana_cost": "{X}{U}{U}", "cmc": 2.0, "released_at": "2015-01-23",
            "colors": ["U"], "color_identity": ["U"], "keywords": ["Mill"],
            "oracle_text": "Choose one —\n• Each player draws X cards.\n• Each player mills X cards.",
            "legalities": {**_LEGALITIES, "modern": "legal", "penny": "not_legal", "pioneer": "legal",
                           "predh": "not_legal", "premodern": "not_legal"},
        },
    ],
    "rulings": [{
        "oracle_id": "2037659f-2efe-4321-afaf-961bbec35e9e", "published_at": "2006-02-01", "source": "wotc",
        "comment": ("As you cast Invoke the Firemind, first you choose the mode (draw cards or deal damage), "
                    "then you choose the value of X. You then choose a target, but only if you chose the second mode."),
    }],
}


class AnnouncedXModalTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_fixture.bound_native_database_setup(
        filename='announced-x-modal.sqlite3',
        sources=(
            'bound-effect-program-cards.json',
            'announced-x-modal-cards.json',
            'cast-target-copy-cards.json',
            'state-qualified-zone-cards.json',
            'ability-source-counter-cards.json',
            'counter-prohibition-cards.json',
        ),
        deck_name='Announced X modal',
    )

    def test_compiler_and_binding_require_closed_modes_and_original_x_ownership(self):
        record = replace(query_record(ORACLE), type_line="Instant", mana_cost="{X}{W}{W}")
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(ORACLE, ORACLE[node.span.start:node.span.end])
        self.assertTrue(set(DEPENDENCIES).issubset(node.capability_dependencies))
        schema = node.target_schema
        zero = bind_announced_x_modal_targets(schema, 0)["modes"]
        concrete = bind_announced_x_modal_targets(schema, 3)["modes"]
        self.assertEqual(0, zero[DESTROY_MODE]["count"])
        self.assertIn("count_parameter", schema["modes"][DESTROY_MODE])
        self.assertNotIn("count", schema["modes"][DESTROY_MODE])
        self.assertEqual((3, 1), (concrete[DESTROY_MODE]["count"], concrete[LIFE_MODE]["count"]))
        self.assertEqual(("artifact", "enchantment"), tuple(concrete[DESTROY_MODE]["types_any"]))
        self.assertEqual(2, concrete[LIFE_MODE]["effects"][0]["delta"]["coefficient"])
        for old, new in (("Choose one", "Choose both"), ("Destroy X", "Destroy up to X"),
                         ("twice X", "three times X"), ("artifacts and/or enchantments", "creatures")):
            with self.subTest(new=new):
                changed = replace(record, oracle_text=ORACLE.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile=PROFILE).status)
        self.assertNotEqual("exact", compile_oracle_card(
            replace(record, mana_cost="{2}{W}{W}"), capability_registry=self.registry,
            capability_profile=PROFILE).status)
        admitted, semantics = register_card(self.db, self.registry, CARD)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        program, = semantics.programs_for_oracle(self.db.lookup(CARD, fuzzy=False).oracle_id)
        deps = [key for key in program.capability_dependencies if key != ANNOUNCED_X_MODAL_CAPABILITY]
        unbound = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        self.assertFalse(bind_semantic_program_runtime(unbound, capability_registry=self.registry,
                                                       profile=PROFILE)["strict"])

    def start(self, game, spell, x, *support):
        for card in (spell, *support):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": x, "W": 2})

    def command(self, game, spell, mode, x, targets):
        self.priority(game, "A")
        action = self.action(game, "A", spell)
        return {"action_id": action["id"], "modes": [mode], "x": x, "targets": targets, "pay": "auto"}

    def accepted(self, game, command):
        receipt = scenario.accepted_action(self, game.act, "pilot:A", command)
        item = game.state.stack[-1]
        self.assertEqual(command["modes"], item.modes)
        self.assertEqual(command["x"], item.x_value)
        return item

    def test_destroy_requires_distinct_exact_x_and_rechecks_each_named_incarnation(self):
        game = self.session(107311520)
        spell = self.add(game.engine, CARD, zone="hand")
        dual = self.add(game.engine, "Bident of Thassa", seat="B")
        enchantment = self.add(game.engine, "Solemnity", seat="B")
        invalid = self.add(game.engine, "Grizzly Bears", seat="C")
        blink = self.add(game.engine, "Flicker of Fate", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        original = enchantment.logical_object_id
        self.start(game, spell, 2, blink)
        command = self.command(game, spell, DESTROY_MODE, 2, [dual.ref, enchantment.ref])
        before = authoritative_state_hash(game.state)
        for refs in ([dual.ref], [dual.ref, dual.ref], [dual.ref, invalid.ref]):
            with self.subTest(refs=refs):
                result = game.act("pilot:A", {**command, "targets": refs})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
        item = self.accepted(game, command)
        bound = item.context["target_schema_override"]["modes"][DESTROY_MODE]
        self.assertEqual(2, bound["count"])
        self.cast_for(game, "B", blink, [enchantment.ref])
        self.resolve_top(game)
        self.assertNotEqual(original, game.state.cards[enchantment.object_id].logical_object_id)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[dual.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[enchantment.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[invalid.object_id].zone)
        self.replay(game, load=True)

    def test_x_zero_does_not_erase_the_life_mode_player_target(self):
        for mode, targets in ((DESTROY_MODE, []), (LIFE_MODE, ["C"])):
            with self.subTest(mode=mode):
                game = self.session(107311530 + (mode == LIFE_MODE))
                spell = self.add(game.engine, CARD, zone="hand")
                artifact = self.add(game.engine, "Sol Ring", seat="B")
                self.start(game, spell, 0)
                offer = self.action(game, "A", spell)
                public = offer["cost_options"][0]["target_schema"]["mode_schemas"]
                self.assertEqual("x", public[DESTROY_MODE]["groups"][0]["count_from"])
                self.assertNotIn("count_from", public[LIFE_MODE]["groups"][0])
                command = self.command(game, spell, mode, 0, targets)
                before = authoritative_state_hash(game.state)
                wrong = game.act("pilot:A", {**command, "targets": [artifact.ref] if mode == DESTROY_MODE else []})
                self.assertFalse(wrong.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                start = len(game.state.turn_history.events)
                self.accepted(game, command)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[artifact.object_id].zone)
                self.assertEqual(40, game.state.players["C"].life)
                self.assertFalse(any(row.kind == "player_gained_life" for row in game.state.turn_history.events[start:]))
                self.replay(game, load=True)

    def test_copy_keeps_mode_and_x_and_each_player_receives_one_twice_x_event(self):
        game = self.session(707101526)
        spell = self.add(game.engine, CARD, zone="hand")
        copier = self.add(game.engine, "Twincast", seat="D", zone="hand")
        game.state.players["D"].mana_pool.update({"U": 2})
        self.start(game, spell, 3, copier)
        original = self.accepted(game, self.command(game, spell, LIFE_MODE, 3, ["B"]))
        self.cast_for(game, "D", copier, [original.ref])
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["D"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        acknowledge = scenario.accepted_action(self, game.act, "pilot:D", {"action_id": "choose", "targets": ["C"]})
        copy = game.state.stack[-1]
        self.assertEqual(("spell_copy", "D", [LIFE_MODE], 3, ["C"]),
                         (copy.kind, copy.controller, copy.modes, copy.x_value, copy.targets))
        game = self.replay(game, load=True)
        start = len(game.state.turn_history.events)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([40, 46, 46, 40], [game.state.players[seat].life for seat in "ABCD"])
        entries = [row for row in game.state.turn_history.events[start:] if row.kind == "player_gained_life"]
        self.assertEqual([("C", 6), ("B", 6)], [(row.target, row.amount) for row in entries])
        self.replay(game, load=True)


class ModalXResultTests(InheritedNativeFixture, unittest.TestCase):
    """CR 601.2b–c and 707.10. X sets a result amount, never a target count."""

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        source = folder / "amounts.json"
        source.write_text(json.dumps(_AMOUNT_MODES), encoding="utf-8")
        database = folder / "amounts.sqlite3"
        build_fixture_database([
            source, *(ROOT / "tests/fixtures" / name for name in (
                "bound-effect-program-cards.json", "state-qualified-zone-cards.json",
                "ability-source-counter-cards.json", "counter-prohibition-cards.json",
            )),
        ], database)
        native_fixture.finish_bound_native_database(cls, database, deck_name="Modal X results")

    def test_whole_modes_require_ordinary_x_and_both_result_owners(self):
        expected = {
            "Invoke the Firemind": (("draw", "count"), ("damage", "amount")),
            "Energy Bolt": (("damage", "amount"), ("life", "delta")),
            "Fascination": (("draw_each_player", "count"), ("mill", "count")),
        }
        owners = {"draw": "zone.draw.library_to_hand", "draw_each_player": "zone.draw.library_to_hand",
                  "damage": "damage.amount.positive", "life": "life.change.effect", "mill": "zone.mill.fixed"}
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        for original in _AMOUNT_MODES["cards"]:
            name = original["name"]
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                self.assertEqual(original["oracle_id"], card.oracle_id)
                self.assertEqual(original["oracle_text"], card.oracle_text)
                ir = compile_oracle_card(card, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertEqual((0, len(card.oracle_text)), (node.span.start, node.span.end))
                self.assertEqual(1, node.target_schema["mode_count"])
                self.assertEqual(["mode_1", "mode_2"], list(node.target_schema["modes"]))
                self.assertNotIn(ANNOUNCED_X_MODAL_CAPABILITY, node.capability_dependencies)
                required = {"choice.modal.fixed_one", DECLARED_AMOUNT_CAPABILITY}
                for index, (op, field) in enumerate(expected[name], 1):
                    branch = node.target_schema["modes"][f"mode_{index}"]
                    effect, = branch["effects"]
                    self.assertEqual(op, effect["op"])
                    self.assertEqual({"kind": "cast_x_effect_amount", "schema_version": 1, "coefficient": 1},
                                     effect[field])
                    self.assertNotIn("count_parameter", branch)
                    required.add(owners[op])
                self.assertTrue(required.issubset(node.capability_dependencies), node.capability_dependencies)
                binding, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                program, = semantics.programs_for_oracle(card.oracle_id)
                for owner in sorted(required):
                    deps = [key for key in program.capability_dependencies if key != owner]
                    denied = replace(program, capability_dependencies=deps,
                                     capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                    self.assertFalse(bind_semantic_program_runtime(
                        denied, capability_registry=self.registry, profile=PROFILE)["strict"], owner)
                for near in (replace(card, mana_cost=card.mana_cost.replace("{X}", "{2}")),
                             replace(card, mana_cost=card.mana_cost + "{X}"),
                             replace(card, oracle_text=card.oracle_text.replace(" X ", " twice X ", 1)),
                             replace(card, oracle_text=card.oracle_text + " Then choose another mode.")):
                    self.assertTrue(compile_oracle_card(near, **options).material_residuals, near)

    def test_renamed_source_and_recombined_leaves_still_require_one_unscaled_spell_result(self):
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        name = "Archive Flare"
        text = f"Choose one —\n• Draw X cards.\n• {name} deals X damage to any target."
        card = replace(query_record(text), name=name, type_line="Sorcery", mana_cost="{X}{U}{R}",
                       mana_value=2, power=None, toughness=None, colors=("R", "U"), color_identity=("R", "U"))
        for surface, ops in (
            (text, ["draw", "damage"]),
            (text.replace("Draw X cards", "Each player mills X cards"), ["mill", "damage"]),
            (text.replace(name, "This spell").replace("Draw X cards", "Target player gains X life"),
             ["life", "damage"]),
        ):
            with self.subTest(surface=surface):
                ir = compile_oracle_card(replace(card, oracle_text=surface), **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                self.assertIn("choice.modal.fixed_one", node.capability_dependencies)
                self.assertNotIn(ANNOUNCED_X_MODAL_CAPABILITY, node.capability_dependencies)
                modes = node.target_schema["modes"]
                self.assertEqual(ops, [mode["effects"][0]["op"] for mode in modes.values()])
                self.assertEqual("$source", modes["mode_2"]["effects"][0]["source"])
        for near in (
            text.replace(name, "Another Spell"), text.replace(name, "This creature"),
            text.replace("Draw X cards.", "Draw X cards. Scry 1."),
            text.replace("Draw X cards.", "Draw X cards, where X is the number of cards in your hand."),
            text.replace("X damage", "twice X damage"), text.replace("any target", "each opponent"),
        ):
            self.assertTrue(compile_oracle_card(replace(card, oracle_text=near), **options).material_residuals, near)

    def _announce(self, game, name, colored_lands, mode, x, targets, *, invalid, support=()):
        spell = self.add(game.engine, name, zone="hand")
        lands = [self.add(game.engine, land, ref=f"caster-land-{i}")
                 for i, land in enumerate(colored_lands + ("Plains",) * x)]
        scenario.prepare_checkpoint(self, game, spell, *support)
        offer = self.action(game, "A", spell)
        schema = offer["target_schema"]
        self.assertEqual(["mode_1", "mode_2"], schema["legal_modes"])
        self.assertNotIn(spell.ref, json.dumps(game.packet("pilot:B", full=True)))
        command = {"action_id": offer["id"], "modes": [mode], "x": x, "targets": targets, "pay": "auto"}
        for bad in ({"x": x + 1}, {"modes": ["mode_1", "mode_2"]}, {"targets": invalid}):
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {**command, **bad})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        item = game.state.stack[-1]
        self.assertEqual(([mode], x, targets), (item.modes, item.x_value, item.targets))
        self.assertEqual(len(lands), item.context["mana_spent_total"])
        self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))
        loaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))
        return loaded, spell.object_id, schema["mode_schemas"]

    def _finish(self, game, spell_id):
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[spell_id].zone)
        loaded = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(loaded.state))
        return loaded

    def _assert_private_draw(self, game, seat, drawn):
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            for oid in drawn:
                self.assertIn(oid, game.state.players[seat].zones["hand"])
                self.assertEqual(viewer == f"pilot:{seat}", json.dumps(game.state.cards[oid].ref) in packet)

    def test_draw_mode_has_no_target_and_damage_mode_locks_x_even_at_zero(self):
        for mode, x in (("mode_1", 2), ("mode_2", 0), ("mode_2", 2)):
            with self.subTest(mode=mode, x=x):
                game = self.session(707202000 + x + (mode == "mode_2"))
                creature = self.add(game.engine, "Grizzly Bears", seat="B")
                damage = mode == "mode_2"
                game, spell, modes = self._announce(
                    game, "Invoke the Firemind", ("Island", "Island", "Mountain"), mode, x,
                    [creature.ref] if damage else [], invalid=[] if damage else ["B"],
                )
                self.assertEqual([], modes["mode_1"]["groups"])
                group, = modes["mode_2"]["groups"]
                self.assertIn(creature.ref, group["legal_refs"])
                self.assertIn("B", group["legal_refs"])
                library = game.state.players["A"].zones["library"][:]
                game = self._finish(game, spell)
                self.assertEqual("graveyard" if damage and x else "battlefield",
                                 game.state.cards[creature.object_id].zone)
                self.assertEqual(library if damage else library[:-x], game.state.players["A"].zones["library"])
                if not damage:
                    self._assert_private_draw(game, "A", library[-x:])

    def test_damage_copy_retargets_without_changing_the_mode_or_amount(self):
        game = self.session(707202010)
        copier = self.add(game.engine, "Twincast", seat="D", zone="hand")
        for i in range(2):
            self.add(game.engine, "Island", seat="D", ref=f"copy-island-{i}")
        game, spell, _ = self._announce(
            game, "Invoke the Firemind", ("Island", "Island", "Mountain"), "mode_2", 3,
            ["B"], invalid=[], support=(copier,),
        )
        self.cast_for(game, "D", copier, [game.state.stack[-1].ref])
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["D"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        scenario.accepted_action(self, game.act, "pilot:D", {"action_id": "choose", "targets": ["C"]})
        copy = game.state.stack[-1]
        self.assertEqual(("spell_copy", "D", ["mode_2"], 3, ["C"]),
                         (copy.kind, copy.controller, copy.modes, copy.x_value, copy.targets))
        game = self._finish(self.replay(game, load=True), spell)
        self.assertEqual([40, 37, 37, 40], [game.state.players[s].life for s in "ABCD"])

    def test_lost_damage_target_does_not_refund_mana_or_switch_to_draw(self):
        game = self.session(707202011)
        creature = self.add(game.engine, "Grizzly Bears", seat="B")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B", ref="bounce-island")
        game, spell, _ = self._announce(
            game, "Invoke the Firemind", ("Island", "Island", "Mountain"), "mode_2", 2,
            [creature.ref], invalid=[], support=(bounce,),
        )
        library = tuple(game.state.players["A"].zones["library"])
        self.cast_for(game, "B", bounce, [creature.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[creature.object_id].zone)
        game = self._finish(self.replay(game, load=True), spell)
        self.assertEqual(library, tuple(game.state.players["A"].zones["library"]))
        self.assertEqual(5, sum(game.state.cards[oid].tapped for oid in game.state.players["A"].zones["battlefield"]))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

    def test_damage_and_life_modes_keep_separate_legal_recipients(self):
        for ordinal, (mode, recipient, life, loyalty) in enumerate((
            ("mode_1", "B", 38, 3), ("mode_1", "walker", 40, 1), ("mode_2", "B", 42, 3),
        )):
            with self.subTest(mode=mode, recipient=recipient):
                game = self.session(707202020 + ordinal)
                creature = self.add(game.engine, "Grizzly Bears", seat="B")
                walker = self.add(game.engine, "Jace Beleren", seat="C", ref="walker")
                walker.counters["loyalty"] = 3
                game, spell, modes = self._announce(
                    game, "Energy Bolt", ("Mountain", "Plains"), mode, 2, [recipient],
                    invalid=[creature.ref if mode == "mode_1" else walker.ref],
                )
                self.assertEqual(set("ABCD") | {walker.ref}, set(modes["mode_1"]["groups"][0]["legal_refs"]))
                self.assertEqual(set("ABCD"), set(modes["mode_2"]["groups"][0]["legal_refs"]))
                game = self._finish(game, spell)
                self.assertEqual([40, life, 40, 40], [game.state.players[s].life for s in "ABCD"])
                self.assertEqual(loyalty, game.state.cards[walker.object_id].counters["loyalty"])
                self.assertEqual(0, game.state.cards[creature.object_id].marked_damage)

    def test_all_players_draw_privately_or_mill_their_own_top_cards(self):
        for mode, x in (("mode_1", 2), ("mode_2", 2), ("mode_2", 0)):
            with self.subTest(mode=mode, x=x):
                game = self.session(707202030 + x + (mode == "mode_2"))
                game, spell, modes = self._announce(
                    game, "Fascination", ("Island", "Island"), mode, x, [], invalid=["B"],
                )
                self.assertTrue(all(not branch["groups"] for branch in modes.values()))
                before = {s: {zone: tuple(game.state.players[s].zones[zone])
                              for zone in ("library", "hand", "graveyard")} for s in "ABCD"}
                game = self._finish(game, spell)
                for seat, original in before.items():
                    zones = game.state.players[seat].zones
                    top = set(original["library"][-x:]) if x else set()
                    self.assertEqual(original["library"][:len(original["library"]) - x], tuple(zones["library"]))
                    drawn = top if mode == "mode_1" else set()
                    milled = top if mode == "mode_2" else set()
                    self.assertEqual(set(original["hand"]) | drawn, set(zones["hand"]))
                    self.assertEqual(set(original["graveyard"]) | milled | ({spell} if seat == "A" else set()),
                                     set(zones["graveyard"]))
                    if drawn:
                        self._assert_private_draw(game, seat, drawn)
                    if milled:
                        public = json.dumps(game.packet("spectator", full=True))
                        for oid in milled:
                            self.assertIn(json.dumps(game.state.cards[oid].ref), public)
