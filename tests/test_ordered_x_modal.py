"""Native modal X announcements, four-seat results and exact replay."""

import scenario_protocol_fixture as scenario
from copy import deepcopy
from dataclasses import replace
import json
from os import environ
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.announced_x_modal import bind_announced_x_modal_targets
from quorune.rules.announced_x_ordered_modes import ORDERED_X_MODAL_CAPABILITY
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


CARD = "Kozilek's Command"
PROFILE = "commander_review"
SPAWN, SCRY, CREATURE, GRAVEYARD = ("mode_1", "mode_2", "mode_3", "mode_4")


def targets(**modes):
    return {f"{mode}:target": list(refs) for mode, refs in modes.items()}


class OrderedXModalNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "ordered-x-modal.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        original = environ.get("QUORUNE_ORDERED_X_FIXTURE")
        build_fixture_database([
            Path(original) if original else fixtures / "modal-token-program-cards.json",
            *(fixtures / name for name in (
                "bound-effect-program-cards.json", "activation-result-views-cards.json",
                "reanimation-entry-counter-cards.json", "persistent-self-copy-cards.json",
                "fixed-stack-spell-copy-cards.json", "entry-copy-values-cards.json",
                "global-alternative-cost-cards.json",
            )),
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Ordered announced modes", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def world(self, seed):
        session = self.session(seed)
        source = self.add(session.engine, CARD, zone="hand")
        hidden = self.add(session.engine, "Memnite", seat="D", zone="hand", ref="ordered-modal-d-private")
        self.assertEqual("2f2c549d-0293-4b9d-b9a8-ff392800f3a5", source.oracle_id)
        self.assert_closed(session, source)
        return session, source, hidden

    def start(self, session, *, mana=None):
        self.prepare(session, mana={"C": 5} if mana is None else mana)
        self.checkpoint(session)

    def command(self, session, source, x, modes, groups):
        self.priority(session, "A")
        offer = self.action(session, "A", source)
        return {"action_id": offer["id"], "x": x, "modes": modes, "targets": groups, "pay": "auto"}

    def act_ok(self, session, actor, command):
        result = scenario.accepted_action(self, session.act, f"pilot:{actor}", command)

    def reject(self, session, actor, command):
        from quorune.projection import StateProjector

        before = authoritative_state_hash(session.state)
        views = {seat: StateProjector(self.db, session.state)._snapshot(f"pilot:{seat}") for seat in "ABCD"}
        result = scenario.rejected_action(self, session.act, f"pilot:{actor}", command)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertEqual(views, {seat: StateProjector(self.db, session.state)._snapshot(f"pilot:{seat}")
                                 for seat in "ABCD"})

    def private(self, session, private_ref, owner):
        for seat in "ABCD":
            contents = json.dumps(session.packet(f"pilot:{seat}", full=True))
            self.assertEqual(seat == owner, private_ref in contents, (seat, private_ref))

    def spawns(self, session):
        return [card for card in session.state.cards.values()
                if card.is_token and card.zone == "battlefield" and card.printed_name == "Eldrazi Spawn Token"]

    def choose_scry(self, session, player):
        decision = self.resolve(session)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", [player]), (decision.kind, decision.actors))
        self.assertEqual(2, len(self.spawns(session)))
        schema = decision.payload_by_actor[player]["legal_actions"][0]["choice_schema"]
        first, second = schema["legal_refs"]
        self.assertNotIn(second, [session.state.cards[oid].ref for oid in session.state.players[player].zones["hand"]])
        for ref in (first, second):
            self.private(session, ref, player)
        command = {"action_id": "choose", "cards": {"top": [second], "bottom": [first]}}
        wrong = "D" if player != "D" else "A"
        self.reject(session, wrong, command)
        self.reject(session, player, {"action_id": "choose", "cards": {"top": [first, first], "bottom": []}})
        resumed = self.replay(session, load=True)
        self.act_ok(resumed, player, command)
        self.assertIsNone(self.resolve(resumed))
        cards = resumed.state.cards
        self.assertEqual(first, cards[resumed.state.players[player].zones["library"][0]].ref)
        self.assertIn(second, [cards[oid].ref for oid in resumed.state.players[player].zones["hand"]])
        self.private(resumed, second, player)
        return resumed

    def test_closed_schema_requires_two_modes_and_one_locked_announced_x(self):
        record = self.db.lookup(CARD, fuzzy=False)
        result = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", result.status, result.material_residuals)
        node, = result.faces[0].nodes
        self.assertEqual(record.oracle_text, record.oracle_text[node.span.start:node.span.end])
        self.assertIn(ORDERED_X_MODAL_CAPABILITY, node.capability_dependencies)
        bound = bind_announced_x_modal_targets(node.target_schema, 3)
        self.assertEqual(3, bound["modes"][CREATURE]["groups"][0]["mana_value_max"])
        self.assertEqual(3, bound["modes"][GRAVEYARD]["groups"][0]["up_to"])
        broken = deepcopy(dict(node.target_schema))
        broken["modes"][GRAVEYARD]["groups"][0]["count_parameter"]["selection"] = "exact"
        with self.assertRaises(ValueError):
            bind_announced_x_modal_targets(broken, 3)
        for old, new in (("Choose two", "Choose one"), ("up to X", "X"),
                         ("then draws", "then discards"), ("mana value X or less", "mana value X")):
            with self.subTest(text=new):
                changed = replace(record, oracle_text=record.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    changed, capability_registry=self.registry, capability_profile=PROFILE).status)
        self.assertNotEqual("exact", compile_oracle_card(replace(record, mana_cost="{2}{C}{C}"),
            capability_registry=self.registry, capability_profile=PROFILE).status)
        session, source, _ = self.world(202406070)
        program, = session.engine.semantics.programs_for_oracle(source.oracle_id)
        deps = tuple(cap for cap in program.capability_dependencies if cap != ORDERED_X_MODAL_CAPABILITY)
        forged = replace(program, capability_dependencies=deps,
                         capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        self.assertFalse(bind_semantic_program_runtime(forged, capability_registry=self.registry, profile=PROFILE)["strict"])

    def test_real_command_creates_for_one_player_before_another_privately_scries_and_draws(self):
        session, source, hidden = self.world(202406071)
        high = self.add(session.engine, "Hill Giant", seat="B")
        self.start(session, mana={"C": 4})
        offer = self.action(session, "A", source)["cost_options"][0]
        self.assertEqual(2, offer["choice_schema"]["x"]["maximum"])
        self.assertNotIn(CREATURE, offer["target_schema"]["legal_modes"])
        self.assertEqual("x", offer["target_schema"]["mode_schemas"][GRAVEYARD]["groups"][0]["maximum_from"])
        self.assertEqual("battlefield", high.zone)
        groups = targets(mode_1=("B",), mode_2=("C",))
        command = self.command(session, source, 2, [SCRY, SPAWN], groups)
        for updates in ({"modes": [SPAWN]}, {"modes": [SPAWN, SPAWN]},
                        {"modes": [SPAWN, SCRY, GRAVEYARD]}, {"x": 3},
                        {"targets": targets(mode_1=("B",), mode_2=(high.ref,))}):
            self.reject(session, "A", {**command, **updates})
        self.reject(session, "D", command)
        self.act_ok(session, "A", command)
        self.assertEqual(([SPAWN, SCRY], 2), (session.state.stack[-1].modes, session.state.stack[-1].x_value))
        self.assertEqual(0, session.state.players["A"].mana_pool.get("C", 0))
        session = self.choose_scry(session, "C")
        tokens = self.spawns(session)
        self.assertEqual(2, len(tokens))
        for token in tokens:
            self.assertEqual(("B", "B", False), (token.owner, token.controller, token.tapped))
            self.assertEqual(({"creature"}, {"eldrazi", "spawn"}),
                             session.engine._effective_type_parts(token)[:2])
            self.assertEqual([], list(session.engine._effective_card_data(token)["colors"]))
            self.assertEqual((0, 1), tuple(session.engine._numeric_stat(token.object_id, key)
                                           for key in ("power", "toughness")))
        self.priority(session, "B")
        ability, = [row for row in session.engine._activated_abilities(tokens[0]) if row.mana_ability]
        self.act_ok(session, "B", {"action_id": f"activate:{tokens[0].ref}:{ability.ability_id}", "pay": "auto"})
        self.assertEqual(1, session.state.players["B"].mana_pool["C"])
        self.assertEqual(1, len(self.spawns(session)))
        self.private(session, hidden.ref, "D")
        self.replay(session, load=True)

    def test_zero_shared_x_keeps_both_player_targets_and_draws_without_a_scry(self):
        session, source, hidden = self.world(202406072)
        self.start(session, mana={"C": 2, "W": 3})
        library = session.state.players["D"].zones["library"]
        top = session.state.cards[library[-1]].ref
        command = self.command(session, source, 0, [SPAWN, SCRY], targets(mode_1=("D",), mode_2=("D",)))
        self.reject(session, "A", {**command, "targets": targets(mode_2=("D",))})
        self.act_ok(session, "A", command)
        self.assertEqual(["D", "D"], session.state.stack[-1].targets)
        self.assertIsNone(self.resolve(session))
        self.assertFalse(self.spawns(session))
        hand = session.state.players["D"].zones["hand"]
        self.assertIn(top, [session.state.cards[oid].ref for oid in hand])
        self.assertFalse(any(event.code == "library.scry" for event in session.state.events))
        self.assertEqual({"C": 0, "W": 3}, {color: session.state.players["A"].mana_pool.get(color, 0)
                                             for color in ("C", "W")})
        self.private(session, top, "D")
        self.private(session, hidden.ref, "D")
        self.replay(session, load=True)

    def test_exiles_recheck_each_card_and_keep_a_legal_graveyard_target(self):
        session, source, hidden = self.world(202406073)
        victim = self.add(session.engine, "Grizzly Bears", seat="C", ref="ordered-modal-target-creature")
        one = self.add(session.engine, "Generic Bound Plains", seat="C", zone="graveyard", ref="ordered-modal-g1")
        two = self.add(session.engine, "Grizzly Bears", seat="D", zone="graveyard", ref="ordered-modal-g2")
        three = self.add(session.engine, "Generic Bound Plains", seat="D", zone="graveyard", ref="ordered-modal-g3")
        four = self.add(session.engine, "Generic Bound Plains", seat="D", zone="graveyard", ref="ordered-modal-g4")
        crypt = self.add(session.engine, "Tormod's Crypt", seat="B")
        bounce = self.add(session.engine, "Unsummon", seat="B", zone="hand")
        session.state.players["B"].mana_pool["U"] = 1
        for support in (crypt, bounce):
            self.assert_closed(session, support)
        self.start(session)
        command = self.command(session, source, 3, [CREATURE, GRAVEYARD],
                               targets(mode_3=(victim.ref,), mode_4=(one.ref, two.ref)))
        for refs in ((one.ref, one.ref), (one.ref, two.ref, three.ref, four.ref), (victim.ref,)):
            self.reject(session, "A", {**command, "targets": targets(mode_3=(victim.ref,), mode_4=refs)})
        self.reject(session, "A", {**command, "x": 1, "targets": targets(mode_3=(victim.ref,), mode_4=())})
        self.act_ok(session, "A", command)
        self.cast_for(session, "B", bounce, [victim.ref])
        self.resolve_top(session)
        self.priority(session, "B")
        ability, = session.engine._activated_abilities(crypt)
        self.act_ok(session, "B", {"action_id": f"activate:{crypt.ref}:{ability.ability_id}", "targets": ["C"], "pay": "auto"})
        self.resolve_top(session)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        cards = session.state.cards
        self.assertEqual(("hand", "exile", "exile", "graveyard", "graveyard"),
                         tuple(cards[card.object_id].zone for card in (victim, one, two, three, four)))
        self.private(session, hidden.ref, "D")
        self.replay(session, load=True)

    def test_zero_optional_targets_do_not_save_an_illegal_creature_and_x_creature_value_is_zero(self):
        for response in (False, True):
            with self.subTest(response=response):
                session, source, hidden = self.world(202406074 + response)
                victim = self.add(session.engine, "Stonecoil Serpent", seat="C")
                victim.counters["+1/+1"] = 3
                goyf = self.add(session.engine, "Tarmogoyf", seat="D")
                bounce = self.add(session.engine, "Unsummon", seat="B", zone="hand") if response else None
                if bounce:
                    session.state.players["B"].mana_pool["U"] = 1
                self.start(session, mana={"C": 2})
                offer = self.action(session, "A", source)["cost_options"][0]["target_schema"]
                self.assertEqual({"minimum": 0, "maximum": 0}, offer["x_bounds_by_ref"][victim.ref])
                self.assertEqual(0, session.engine._target_snapshot(victim.ref)["mana_value"])
                self.act_ok(session, "A", self.command(session, source, 0, [CREATURE, GRAVEYARD],
                                                       targets(mode_3=(victim.ref,), mode_4=())))
                self.assertEqual(({"kindred", "instant"}, {"eldrazi"}),
                                 session.engine._type_parts(self.db.lookup(CARD).type_line)[:2])
                if bounce:
                    self.cast_for(session, "B", bounce, [victim.ref])
                    self.resolve_top(session)
                self.assertIsNone(self.resolve(session))
                found = session.state.cards[victim.object_id]
                self.assertEqual("hand" if response else "exile", found.zone)
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                self.assertEqual(2, session.engine._numeric_stat(goyf.object_id, "power"))
                self.private(session, hidden.ref, "D")
                self.replay(session, load=True)

    def test_spell_copy_keeps_two_modes_x_and_each_original_target_count(self):
        session, source, hidden = self.world(202406077)
        copier = self.add(session.engine, "Twincast", seat="B", zone="hand")
        first = self.add(session.engine, "Generic Bound Plains", seat="C", zone="graveyard", ref="ordered-copy-g1")
        second = self.add(session.engine, "Generic Bound Plains", seat="D", zone="graveyard", ref="ordered-copy-g2")
        other = self.add(session.engine, "Generic Bound Plains", seat="D", zone="graveyard", ref="ordered-copy-g3")
        session.state.players["B"].mana_pool["U"] = 2
        self.assert_closed(session, copier)
        self.start(session, mana={"C": 4})
        original_targets = targets(mode_1=("B",), mode_4=(first.ref,))
        self.act_ok(session, "A", self.command(session, source, 2, [SPAWN, GRAVEYARD], original_targets))
        original = session.state.stack[-1]
        self.cast_for(session, "B", copier, [original.ref])
        pending = self.resolve(session)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, pending.actors))
        session = self.replay(session, load=True)
        too_many = {"action_id": "choose", "targets": targets(mode_1=("D",), mode_4=(second.ref, other.ref))}
        self.reject(session, "B", too_many)
        self.act_ok(session, "B", {"action_id": "choose", "targets": targets(mode_1=("D",), mode_4=(second.ref,))})
        copy = session.state.stack[-1]
        self.assertEqual(("spell_copy", "B", [SPAWN, GRAVEYARD], 2, ["D", second.ref]),
                         (copy.kind, copy.controller, copy.modes, copy.x_value, copy.targets))
        self.assertIsNone(self.resolve(session))
        self.assertEqual(["B", "B", "D", "D"], sorted(card.controller for card in self.spawns(session)))
        self.assertEqual(["exile", "exile", "graveyard"],
                         [session.state.cards[card.object_id].zone for card in (first, second, other)])
        self.private(session, hidden.ref, "D")
        self.replay(session, load=True)

    def test_free_alternative_locks_x_at_zero_and_still_draws_for_the_target(self):
        session, source, hidden = self.world(202406078)
        giver = self.add(session.engine, "Omniscience")
        card = self.add(session.engine, "Generic Bound Plains", seat="C", zone="graveyard",
                        ref="ordered-free-declared-graveyard")
        self.assert_closed(session, giver)
        self.start(session, mana={})
        before_hand = len(session.state.players["D"].zones["hand"])
        offer = self.action(session, "A", source)
        option, = offer["cost_options"]
        self.assertTrue(option["id"].startswith("battlefield-alternative:"))
        self.assertNotIn("x", option.get("choice_schema", {}))
        groups = targets(mode_2=("D",), mode_4=())
        command = {**self.command(session, source, 0, [SCRY, GRAVEYARD], groups), "cost_option": option["id"]}
        self.reject(session, "A", {**command, "x": 1})
        self.reject(session, "A", {**command, "targets": targets(mode_2=("D",), mode_4=(card.ref,))})
        self.act_ok(session, "A", command)
        self.assertEqual(0, session.state.stack[-1].x_value)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(before_hand + 1, len(session.state.players["D"].zones["hand"]))
        self.assertEqual("graveyard", session.state.cards[card.object_id].zone)
        self.assertFalse(any(event.code == "library.scry" for event in session.state.events))
        self.private(session, hidden.ref, "D")
        self.replay(session, load=True)


class AnnouncedXModalCompatibilityTests(unittest.TestCase):
    def test_dynamic_target_overrides_do_not_require_a_program(self):
        from quorune.rules.announced_x_modal import ANNOUNCED_X_MODAL_MECHANIC, bind_announced_x_modal_stack_schema

        ordinary = {"zones": ["player"], "categories": ["player"], "count": 1}
        self.assertIs(ordinary, bind_announced_x_modal_stack_schema(None, None, ordinary))
        marked = {"modes": {"mode_1": {"mechanics": [ANNOUNCED_X_MODAL_MECHANIC]}}}
        with self.assertRaisesRegex(ValueError, "requires its original typed spell"):
            bind_announced_x_modal_stack_schema(None, None, marked)
