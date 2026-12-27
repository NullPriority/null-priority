"""Printed targeted control exchanges share one atomic layer-two transaction."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import Layer
from quorune.control_exchange_model import (
    PERMANENT_CONTROL_EXCHANGE_CAPABILITY as CAPABILITY, PermanentControlExchange,
    decode_permanent_control_exchange,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.control_capability_shapes import permanent_control_exchange_node_capabilities
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


GALE = "Inniaz, the Gale Force"
DRAKE = "Wind Drake"
SWITCH = "Switcheroo"
TRICK = "Political Trickery"
PLOTTER = "Vedalken Plotter"
BORDERS = "Shifting Borders"
TOTEM = "Avarice Totem"
GRIFT = "Shifting Grift"
REJECTED = "Cultural Exchange"
ORIGINALS = (SWITCH, TRICK, PLOTTER, BORDERS, TOTEM, GRIFT)
PROFILE = "commander_review"
FIXTURES = ROOT / "tests" / "fixtures"


class PermanentControlExchangeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Disenchant", "Generic Bound Plains", "Unsummon"},
            "attached-destruction-set-cards.json": {"Fervor", "Grizzly Bears", "Island", "Sol Ring"},
            "creature-subtype-addition-cards.json": {"Goblin Piker", "Isamaru, Hound of Konda"},
            "recipient-control-cards.json": {"Donate", "Universal Automaton", GALE, "Aminatou, the Fateshifter", "Cloudshift"},
            "announced-x-activation-cards.json": {DRAKE},
            "attacking-player-quantity-cards.json": {"Giant Spider"},
            "combat-untap-prevention-cards.json": {"Serra Angel"},
            "activation-paid-result-slot-cards.json": {"Stifle"},
            "activation-paid-creature-subtype-cards.json": {"Turn to Frog"},
            "all-blocker-requirement-cards.json": {"Jump"},
            "additional-combat-and-main-cards.json": {"Relentless Assault"},
            "copiable-entry-ability-grant-cards.json": {"Sakashima of a Thousand Faces"},
            "fixed-emerge-cards.json": {"Great Furnace"},
            "composed-spell-text-cards.json": {"Reach Through Mists"},
            "spree-mode-cost-cards.json": {GRIFT},
        }
        paths = [FIXTURES / "permanent-control-exchange-cards.json"]
        for source, names in support.items():
            doc = json.loads((FIXTURES / source).read_bytes())
            doc["cards"] = [row for row in doc["cards"] if row["name"] in names]
            assert {row["name"] for row in doc["cards"]} == names, source
            ids = {row["oracle_id"] for row in doc["cards"]}
            doc["rulings"] = [row for row in doc.get("rulings", ()) if row["oracle_id"] in ids]
            target = folder / source
            target.write_text(json.dumps(doc), encoding="utf-8")
            paths.append(target)
        database = folder / "permanent-control-exchange.sqlite3"
        build_fixture_database(paths, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Fixed permanent control exchange", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_complete_originals_bind_to_the_closed_control_exchange(self):
        for name in ORIGINALS:
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                report, programs = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                self.assertEqual("capability_closed", report["trust_basis"])
                self.assertTrue(any(CAPABILITY in p.capability_dependencies for p in programs.programs_for_oracle(card.oracle_id)))

        report, _ = register_card(self.db, self.registry, REJECTED)
        self.assertFalse(report["strict_capability_ready"])

        card = self.db.lookup(SWITCH, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        node, = ir.faces[0].nodes
        effect, = node.effects
        self.assertEqual((PermanentControlExchange.CREATURE, ("$target.0", "$target.1")),
                         decode_permanent_control_exchange(effect))
        for change in (
            {"schema_version": True}, {"left": "$target.1"}, {"scope": "same_type"},
            {"duration": "until_end_of_turn"},
        ):
            with self.subTest(change=change):
                self.assertFalse(permanent_control_exchange_node_capabilities(
                    effects=({**effect, **change},), target_schema=node.target_schema, mechanic_ids=node.mechanics,
                ))
        schema = deepcopy(node.target_schema)
        schema["distinct"] = False
        self.assertFalse(permanent_control_exchange_node_capabilities(
            effects=(effect,), target_schema=schema, mechanic_ids=node.mechanics,
        ))
        _, semantics = register_card(self.db, self.registry, SWITCH)
        program, = semantics.programs_for_oracle(card.oracle_id)
        without_owner = tuple(dep for dep in program.capability_dependencies if dep != CAPABILITY)
        unlabelled = replace(program, coverage=(), capability_dependencies=without_owner,
                             capability_closure=self.registry.closure(without_owner, profile=PROFILE).to_dict())
        bad = bind_semantic_program_runtime(unlabelled, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(bad["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, bad["blockers"])

    def _start(self, game, originals, mana):
        for card in originals:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana=mana)

    def _reject(self, game, command, *, actor="A"):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + actor, command)

    def _act(self, game, command, *, actor="A"):
        result = scenario.accepted_action(self, game.act, "pilot:" + actor, command)

    def _controllers(self, game, *cards):
        return tuple(game.state.cards[card.object_id].controller for card in cards)

    def test_actual_foreign_creatures_exchange_with_one_layer_timestamp(self):
        unavailable = self.session(70112009)
        single = self.add(unavailable.engine, SWITCH, zone="hand")
        one = self.add(unavailable.engine, "Grizzly Bears", seat="C")
        self._start(unavailable, (single,), {"C": 4, "U": 1})
        actions = unavailable.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(action["id"] == "cast:" + single.ref for action in actions))
        self._reject(unavailable, {"action_id": "cast:" + single.ref, "pay": "auto", "targets": [one.ref, one.ref]})

        game = self.session(70112010)
        spell = self.add(game.engine, SWITCH, zone="hand")
        left = self.add(game.engine, "Grizzly Bears", seat="B")
        right = self.add(game.engine, "Goblin Piker", seat="C")
        land = self.add(game.engine, "Island", seat="D")
        self._start(game, (spell,), {"C": 4, "U": 1})

        offered = self.action(game, "A", spell)
        command = {"action_id": offered["id"], "pay": "auto"}
        self._reject(game, {**command, "targets": [left.ref, left.ref]})
        self._reject(game, {**command, "targets": [left.ref, land.ref]})
        self._reject(game, {**command, "targets": [left.ref, right.ref]}, actor="D")
        self._act(game, {**command, "targets": [left.ref, right.ref]})
        self.assertEqual(("B", "C"), self._controllers(game, left, right))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("C", "B"), self._controllers(game, left, right))
        self.assertEqual(("B", "C"), tuple(game.state.cards[card.object_id].owner for card in (left, right)))
        grants = [row for row in game.state.continuous_effects if row.layer is Layer.CONTROL and row.timestamp > 0]
        self.assertEqual(2, len(grants))
        self.assertEqual(1, len({row.timestamp for row in grants}))
        self.assertEqual({left.logical_object_id, right.logical_object_id},
                         {item.logical_object_id for grant in grants for item in grant.locked_objects})
        self.replay(game, load=True)

    def test_same_controller_and_one_departed_target_are_legal_atomic_noops(self):
        for departed in (False, True):
            with self.subTest(departed=departed):
                game = self.session(70112011 + int(departed))
                spell = self.add(game.engine, SWITCH, zone="hand")
                left = self.add(game.engine, "Grizzly Bears", seat="B")
                right = self.add(game.engine, "Goblin Piker", seat="C" if departed else "B")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.add(game.engine, "Island", seat="B")
                self._start(game, (spell,), {"C": 4, "U": 1})
                self.cast(game, "A", spell, [left.ref, right.ref])
                before = tuple(game.state.continuous_effects)
                if departed:
                    self.cast(game, "B", bounce, [right.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[right.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("B", self._controllers(game, left)[0])
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual(before, tuple(game.state.continuous_effects))
                self.replay(game, load=True)

    def test_actual_spell_and_entry_trigger_keep_their_opposing_land_target_roles(self):
        for name in (TRICK, PLOTTER):
            with self.subTest(name=name):
                game = self.session(70112014 if name == TRICK else 70112015)
                source = self.add(game.engine, name, zone="hand")
                own_land = self.add(game.engine, "Island", ref="exchange-own-island")
                opposing = self.add(game.engine, "Island", seat="C", ref="exchange-opposing-island")
                self._start(game, (source,), {"C": 2, "U": 1})
                if name == TRICK:
                    command = {"action_id": self.action(game, "A", source)["id"], "pay": "auto"}
                else:
                    self.cast(game, "A", source)
                    pending = self.resolve(game)
                    self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
                    self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                    command = {"action_id": "choose"}
                self._reject(game, {**command, "targets": [opposing.ref, own_land.ref]})
                self._act(game, {**command, "targets": [own_land.ref, opposing.ref]})
                self.assertIsNone(self.resolve(game))
                self.assertEqual(("C", "A"), self._controllers(game, own_land, opposing))
                self.replay(game, load=True)

    def test_actual_totem_repeated_activation_uses_current_controllers_and_original_source(self):
        game = self.session(70112020)
        source = self.add(game.engine, TOTEM)
        own = self.add(game.engine, "Grizzly Bears")
        foreign = self.add(game.engine, "Sol Ring", seat="C")
        land = self.add(game.engine, "Island", seat="C")
        self._start(game, (source,), {"C": 10})
        for target in (own, foreign):
            self.priority(game, "A")
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action, = (a for a in actions if a["id"].startswith("activate:" + source.ref + ":"))
            command = {"action_id": action["id"], "pay": "auto"}
            self._reject(game, {**command, "targets": [land.ref]})
            self._act(game, {**command, "targets": [target.ref]})
        self.resolve_top(game)
        self.assertEqual(("C", "A", "A"), self._controllers(game, source, own, foreign))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("A", "C", "A"), self._controllers(game, source, own, foreign))
        self.replay(game, load=True)

    def test_actual_spree_uses_each_paid_mode_and_current_controllers_in_printed_order(self):
        game = self.session(70112025)
        spell = self.add(game.engine, GRIFT, zone="hand")
        automaton = self.add(game.engine, "Universal Automaton", seat="B")
        goblin = self.add(game.engine, "Goblin Piker", seat="C")
        ring = self.add(game.engine, "Sol Ring", seat="D")
        first = self.add(game.engine, "Fervor", seat="B", ref="grift-first-enchantment")
        second = self.add(game.engine, "Fervor", seat="C", ref="grift-second-enchantment")
        self._start(game, (spell,), {"C": 4, "U": 2})
        action = self.action(game, "A", spell)
        targets = [automaton.ref, goblin.ref, automaton.ref, ring.ref, first.ref, second.ref]
        command = {"action_id": action["id"], "pay": "auto", "targets": targets,
                   "modes": ["mode_3", "mode_2", "mode_1"]}
        self._reject(game, {**command, "targets": [*targets[:4], first.ref, first.ref]})
        self._act(game, command)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual(["mode_1", "mode_2", "mode_3"], game.state.stack[-1].modes)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("D", "B", "C", "C", "B"), self._controllers(game, automaton, goblin, ring, first, second))
        self.replay(game, load=True)

    def test_actual_splice_keeps_the_unselected_hand_private_and_exchanges_lands(self):
        game = self.session(70112026)
        spell = self.add(game.engine, "Reach Through Mists", zone="hand")
        borders = self.add(game.engine, BORDERS, zone="hand", ref="exchange-spliced-borders")
        private = self.add(game.engine, "Unsummon", zone="hand", ref="exchange-unselected-hand")
        left = self.add(game.engine, "Island", seat="B", ref="splice-left-island")
        right = self.add(game.engine, "Island", seat="C", ref="splice-right-island")
        self._start(game, (spell, borders), {"C": 3, "U": 2})

        offer = self.action(game, "A", spell)
        self.assertIn("prepare_splice", offer["choice_schema"])
        self._act(game, {"action_id": offer["id"], "prepare_splice": True})
        self.assertEqual("selection.splice_cast", game.state.pending_decision.kind)
        self._act(game, {"action_id": "add:" + borders.ref})
        for seat in "BCD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(borders.ref, json.dumps(packet))
        game = self.replay(game, load=True)
        self._reject(game, {"action_id": "cast", "targets": [left.ref, left.ref], "pay": "auto"})
        self._act(game, {"action_id": "cast", "targets": [left.ref, right.ref], "pay": "auto"})
        public = json.dumps(game.packet("pilot:D", full=True))
        self.assertIn(borders.ref, public)
        self.assertNotIn(private.ref, public)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("C", "B"), self._controllers(game, left, right))
        self.assertEqual("hand", game.state.cards[borders.object_id].zone)
        self.replay(game, load=True)

    def test_genuine_exchange_withdrawal_keeps_existing_control_acquisition(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document

        registry_doc = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        next(row for row in registry_doc["capabilities"] if row["id"] == CAPABILITY).update(
            status="blocked", blockers=["Scoped two-permanent exchange withdrawal"],
        )
        registry = build_verified_capability_registry(registry_doc, declaration_source=declarations)
        closure = registry.closure((CAPABILITY,), profile=PROFILE)
        self.assertIn("status:" + CAPABILITY + ":blocked", closure.blockers)
        self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
        for name in ORIGINALS:
            with self.subTest(name=name):
                report, _ = register_card(self.db, registry, name)
                self.assertFalse(report["strict_capability_ready"], report)
        report, _ = register_card(self.db, registry, "Donate")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])

    def test_omitting_only_the_exchange_lowering_kills_current_original_admission(self):
        with patch("quorune.compiler.resolution_effect_templates.permanent_control_exchange_template", return_value=None):
            card = self.db.lookup(SWITCH, fuzzy=False)
            ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertTrue(any("Exchange control" in row.text for row in ir.material_residuals))
            report, _ = register_card(self.db, self.registry, SWITCH)
            self.assertFalse(report["strict_capability_ready"])


    def _air_game(self, *, seats="ABCD", giant=False):
        if giant:
            game = self.session(50860304)
            game.state.config = replace(game.state.config, format_name="two_headed_giant",
                                        giant_teams=dict(zip(seats, "1122")), giant_order=(("A", "B"), ("C", "D")))
            return game
        if seats == "ABCD":
            return self.session(50860302)
        from common import keep_all
        from engine_advance_support import clear_engine_priority
        from quorune.model import GameConfig
        from quorune.session import CommanderSession

        config = GameConfig(seed=50860303, auto_pass_empty_priority=False)
        deck = self.deck
        game = CommanderSession.create(self.db, {s: deepcopy(deck) for s in seats},
                                       first_player="A", seed=config.seed, config=config)
        keep_all(game)
        clear_engine_priority(game.engine, clear_passes=True)
        return game

    def _flyers(self, game, count=3, *, last=DRAKE, owner="A"):
        cards = [self.add(game.engine, GALE, ref="gale", seat=owner)]
        for index in range(1, count):
            cards.append(self.add(game.engine, last if index == count - 1 else DRAKE, ref=f"wing-{index}"))
        for card in cards:
            card.acquired_control_turn_count = -1
        return cards

    def _declare(self, game, creatures, *, defender="B"):
        scenario.prepare_checkpoint(self, game)
        if game.state.config.giant_order:
            self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers")
            for seat in "AB":
                attackers = {c.ref: defender for c in creatures if c.controller == seat}
                self._act(game, {"action_id": "attack", "attackers": attackers}, actor=seat)
        else:
            self.attack(game, [(creature, defender) for creature in creatures])

    def _rotation(self, *, seats="ABCD", donors=None, last=DRAKE):
        game = self._air_game(seats=seats)
        flyers = self._flyers(game, last=last)
        gifts = {s: self.add(game.engine, "Grizzly Bears", ref="bear-" + s, seat=s)
                 for s in (seats[1:] if donors is None else donors)}
        self._declare(game, flyers)
        self.assertEqual(1, self.trigger_count(game, flyers[0]))
        return game, flyers, {"A": flyers[-1], **gifts}

    def _donor_options(self, game, actor="A"):
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", [actor]), (decision.kind, decision.actors))
        action, = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal_actions"]
        self.assertEqual("choose", action["id"])
        schema = action["choice_schema"]
        self.assertEqual(len(schema["legal_by_donor"]), schema["required"])
        return schema["legal_by_donor"]

    @staticmethod
    def _donation(gifts):
        return {"action_id": "choose", "decisions": {seat: card.ref for seat, card in gifts.items()}}

    def _rotate(self, game, gifts, actor="A"):
        options = self._donor_options(game, actor)
        self.assertEqual(set(gifts), set(options))
        for seat, card in gifts.items():
            self.assertIn(card.ref, options[seat])
        self._act(game, self._donation(gifts), actor=actor)

    def test_flightrotation_positive_resolution(self):
        game, flyers, gifts = self._rotation()
        self._rotate(game, gifts)
        self.assertEqual(tuple("BCDA"), self._controllers(game, *gifts.values()))
        self.assertEqual(("A", "A"), self._controllers(game, *flyers[:2]))
        self.assertFalse(game.state.stack)

    def test_flightrotation_duel_rotation(self):
        game, _, gifts = self._rotation(seats="AB")
        self._rotate(game, gifts)
        self.assertEqual(("B", "A"), self._controllers(game, *gifts.values()))

    def test_flightrotation_multiplayer_seat_oracle(self):
        game, _, gifts = self._rotation()
        game.state.turn_order[:] = list("ADCB")
        self._rotate(game, gifts)
        self.assertEqual(tuple("BCDA"), self._controllers(game, *gifts.values()))
        self.assertEqual(list("ADCB"), game.state.turn_order)

    def test_flightrotation_empty_donor_no_skip(self):
        game, _, gifts = self._rotation(donors="CD")
        self._rotate(game, gifts)
        self.assertEqual(("B", "D", "A"), self._controllers(game, *gifts.values()))

    def test_flightrotation_all_donors_empty(self):
        game, flyers, _ = self._rotation(donors="")
        for card in flyers:
            game.engine.move_card(card.object_id, "graveyard", reason="Remove every nonland")
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.stack)
        self.assertFalse(any(row.layer is Layer.CONTROL for row in game.state.continuous_effects))

    def test_flightrotation_three_or_more_once(self):
        for count in (2, 3, 5):
            with self.subTest(count=count):
                game = self._air_game()
                flyers = self._flyers(game, count)
                self._declare(game, flyers)
                self.assertEqual(int(count >= 3), self.trigger_count(game, flyers[0]))
                if count >= 3:
                    self._rotate(game, {"A": flyers[0]})
                    self.assertEqual(("B",), self._controllers(game, flyers[0]))

    def test_flightrotation_split_defenders(self):
        game = self._air_game()
        flyers = self._flyers(game)
        scenario.prepare_checkpoint(self, game)
        self.attack(game, list(zip(flyers, "BCD", strict=True)))
        self.assertEqual(1, self.trigger_count(game, flyers[0]))
        self._rotate(game, {"A": flyers[1]})
        self.assertEqual(("B",), self._controllers(game, flyers[1]))

    def _bird(self, game, seat="A", *, attacking=None):
        ref, = game.engine.create_token(
            seat, name="Bird", attacking=attacking, temporary_keywords=["Flying", "Haste", "Shroud"],
            characteristics={"type_line": "Token Creature — Bird", "power": "1", "toughness": "1"},
        )
        return game.engine._resolve_object(seat, ref, zones={"battlefield"})

    def test_flightrotation_excluded_attackers(self):
        game = self._air_game()
        creatures = self._flyers(game, last="Grizzly Bears")
        self._declare(game, creatures)
        late = self._bird(game, attacking="B")
        self.assertIn(late.object_id, game.state.combat.attackers)
        self.assertEqual(0, self.trigger_count(game, creatures[0]))

    def test_flightrotation_nonland_and_token_scope(self):
        game = self._air_game()
        flyers = self._flyers(game, 3)
        bird = self._bird(game)
        token = self._bird(game, "C")
        land = self.add(game.engine, "Great Furnace", seat="C")
        phased = self.add(game.engine, "Grizzly Bears", seat="D")
        phased.phased_out = True
        self._declare(game, [*flyers, bird])
        options = self._donor_options(game)
        self.assertEqual({"A", "C"}, set(options))
        self.assertEqual([token.ref], options["C"])
        self.assertIn("shroud", game.engine._combat_keywords(bird))
        self._rotate(game, {"A": bird, "C": token})
        self.assertEqual(("B", "D", "C", "D"), self._controllers(game, bird, token, land, phased))

    def test_flightrotation_two_headed_giant(self):
        game = self._air_game(giant=True)
        flyers = self._flyers(game)
        gifts = {s: self.add(game.engine, "Grizzly Bears", seat=s, ref=s + "-body") for s in "BCD"}
        self._declare(game, flyers, defender="C")
        self._rotate(game, {"A": flyers[0], **gifts})
        self.assertEqual(tuple("BCDA"), self._controllers(game, flyers[0], *gifts.values()))
        self.assertNotIn(flyers[0].object_id, game.state.combat.attackers)

    def test_flightrotation_seat_and_team_independence(self):
        game = self._air_game(giant=True)
        flyers = self._flyers(game, 2)
        ally = self.add(game.engine, DRAKE, seat="B", ref="ally")
        ally.acquired_control_turn_count = -1
        self._declare(game, [*flyers, ally], defender="D")
        self.assertIn(ally.object_id, game.state.combat.attackers)
        self.assertEqual(0, self.trigger_count(game, flyers[0]))

    def test_flightrotation_negative_boundary(self):
        game, _, gifts = self._rotation()
        self._donor_options(game)
        command = self._donation(gifts)
        self._reject(game, command, actor="C")
        assert_rejected_action_preserves_state_hash(self, game, "spectator", command)
        for bad in ({}, {"A": gifts["A"]}, {**gifts, "B": gifts["C"]},
                    {**gifts, "B": gifts["C"], "C": gifts["B"]}, {**gifts, "E": gifts["A"]}):
            self._reject(game, self._donation(bad))
        self._reject(game, {**command, "direction": "left"})
        self._rotate(game, gifts)
        self.assertEqual(tuple("BCDA"), self._controllers(game, *gifts.values()))

    def test_flightrotation_forged_or_stale_choice(self):
        game, _, gifts = self._rotation()
        self._donor_options(game)
        original = gifts["B"].logical_object_id
        game.engine.move_card(gifts["B"].object_id, "exile", reason="Stale choice fixture")
        game.engine.move_card(gifts["B"].object_id, "battlefield", controller="B", reason="New object")
        self.assertNotEqual(original, gifts["B"].logical_object_id)
        self._reject(game, self._donation(gifts))
        self.assertEqual(tuple("ABCD"), self._controllers(game, *gifts.values()))

    def test_flightrotation_copy_and_controller_change(self):
        game, flyers, gifts = self._rotation()
        original = game.state.stack[-1]
        copy = game.engine._copy_stack_item(controller="C", target=original, targets=(), target_groups={},
                                             reason="Copy the declared attack trigger")
        game.engine.change_control(flyers[0].object_id, "B", reason="New source controller")
        self.assertNotEqual(original.ref, copy.ref)
        self._donor_options(game, "C")
        self._reject(game, self._donation(gifts), actor="A")
        self._rotate(game, gifts, "C")
        self.assertEqual(tuple("BCDA"), self._controllers(game, *gifts.values()))
        self._donor_options(game)
        self._reject(game, self._donation(gifts))
        self._rotate(game, dict(zip("BCDA", gifts.values())))
        self.assertEqual(tuple("CDAB"), self._controllers(game, *gifts.values()))

    def test_flightrotation_selection_at_resolution(self):
        game, flyers, gifts = self._rotation(donors="B")
        self.assertFalse(game.state.stack[-1].targets)
        game.engine.change_control(gifts["B"].object_id, "D", reason="Control response")
        self._rotate(game, {"A": flyers[0], "D": gifts["B"]})
        self.assertEqual(("B", "A"), self._controllers(game, flyers[0], gifts["B"]))

    def test_flightrotation_controller_and_incarnation(self):
        game, flyers, gifts = self._rotation()
        source = flyers[0]
        game.engine.change_control(source.object_id, "C", reason="Control response")
        self._rotate(game, {**gifts, "C": source})
        self.assertEqual(("D", "C"), self._controllers(game, source, gifts["C"]))
        self.assertEqual("A", game.state.cards[source.object_id].owner)

    def test_flightrotation_single_timestamp_locked_targets(self):
        game, _, gifts = self._rotation()
        self._rotate(game, gifts)
        active = [g for g in game.state.continuous_effects if g.layer is Layer.CONTROL and g.timestamp > 0]
        self.assertEqual(4, len(active))
        self.assertEqual(1, len({g.timestamp for g in active}))
        self.assertEqual({card.logical_object_id for card in gifts.values()},
                         {subject.logical_object_id for g in active for subject in g.locked_objects})
        self.assertEqual(tuple(game.engine.apnap_order()), tuple(g.operations[0].value for g in active))

    def test_flightrotation_no_intermediate_action(self):
        game, _, gifts = self._rotation()
        self._donor_options(game)
        for actor in "ABCD":
            self._reject(game, {"action_id": "pass"}, actor=actor)
        self.assertEqual(tuple("ABCD"), self._controllers(game, *gifts.values()))
        self._rotate(game, gifts)
        self.assertEqual(("priority", 0), (game.state.pending_decision.kind, len(game.state.stack)))
        self.assertEqual(tuple("BCDA"), self._controllers(game, *gifts.values()))

    def test_flightrotation_donor_ownership_and_observers(self):
        from quorune import control_effects

        game, _, gifts = self._rotation()
        snapshots = []
        dispatch = control_effects._dispatch_control_changes

        def observe(host, before, events):
            snapshots.append(self._controllers(game, *gifts.values()))
            return dispatch(host, before, events)

        with patch.object(control_effects, "_dispatch_control_changes", observe):
            self._rotate(game, gifts)
        self.assertIn(tuple("BCDA"), snapshots)
        self.assertTrue(all(state in (tuple("ABCD"), tuple("BCDA")) for state in snapshots))
        self.assertEqual(tuple("ABCD"), tuple(game.state.cards[c.object_id].owner for c in gifts.values()))

    def test_flightrotation_injected_batch_fault(self):
        from quorune import control_effects

        game, _, gifts = self._rotation()
        self._donor_options(game)
        reached = []
        commit = control_effects.gain_control_of_assignments

        def fail_after_commit(host, **kwargs):
            result = commit(host, **kwargs)
            reached.append((len(result), self._controllers(game, *gifts.values())))
            raise control_effects.ControlEffectError("Injected failure after control synchronization")

        with patch.object(control_effects, "gain_control_of_assignments", fail_after_commit):
            self._reject(game, self._donation(gifts))
        self.assertEqual([(4, tuple("BCDA"))], reached)
        self.assertIn(gifts["A"].object_id, game.state.combat.attackers)
        self.assertEqual(tuple("ABCD"), self._controllers(game, *gifts.values()))
        self._rotate(game, gifts)
        self.assertEqual(tuple("BCDA"), self._controllers(game, *gifts.values()))
        self.replay(game, load=True)

    def test_flightrotation_private_views_and_reconnect(self):
        game = self._air_game()
        flyers = self._flyers(game)
        secret = self.add(game.engine, "Disenchant", seat="C", zone="hand", ref="secret-answer")
        self._declare(game, flyers)
        options = self._donor_options(game)
        for actor in "ABD":
            self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:" + actor, full=True)))
        self.assertNotIn("legal_by_donor", json.dumps(game.packet("pilot:B", full=True)))
        resumed = self.replay(game, load=True)
        self.assertEqual(options, self._donor_options(resumed))
        self._rotate(resumed, {"A": flyers[0]})
        self.assertEqual(("B",), self._controllers(resumed, flyers[0]))

    def test_flightrotation_privacy_rollback_replay(self):
        game, _, gifts = self._rotation()
        self._donor_options(game)
        resumed = self.replay(game, load=True)
        self._reject(resumed, self._donation(gifts), actor="B")
        self._reject(resumed, self._donation({"A": gifts["A"]}))
        self._rotate(resumed, gifts)
        loaded = self.replay(resumed, load=True)
        self.assertEqual(tuple("BCDA"), self._controllers(loaded, *gifts.values()))

    def test_flightrotation_attacker_removed_tapped(self):
        game, flyers, gifts = self._rotation()
        self._rotate(game, gifts)
        transferred = flyers[-1]
        self.assertTrue(game.state.cards[transferred.object_id].tapped)
        self.assertNotIn(transferred.object_id, game.state.combat.attackers)
        self.assertIn(flyers[0].object_id, game.state.combat.attackers)
        self.until(game, lambda g: g.state.phase_index >= 9)
        self.assertEqual(34, game.state.players["B"].life)

    def test_flightrotation_vigilance_and_blockers(self):
        game, flyers, gifts = self._rotation(last="Serra Angel")
        self._rotate(game, gifts)
        angel = flyers[-1]
        self.assertFalse(game.state.cards[angel.object_id].tapped)
        self.assertNotIn(angel.object_id, game.state.combat.attackers)
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        offer = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertIn(flyers[1].ref, offer[angel.ref])
        self._act(game, {"action_id": "block", "blocks": {angel.ref: flyers[1].ref}}, actor="B")
        self.until(game, lambda g: g.state.phase_index >= 9)
        self.assertEqual(36, game.state.players["B"].life)

    def test_flightrotation_intrinsic_flying_blockers(self):
        game = self._air_game()
        source, = self._flyers(game, 1)
        ground, reach, flyer = [self.add(game.engine, n, seat="B") for n in ("Grizzly Bears", "Giant Spider", DRAKE)]
        self._declare(game, [source])
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        blocks = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertNotIn(source.ref, blocks.get(ground.ref, ()))
        for card in (reach, flyer):
            self.assertIn(source.ref, blocks[card.ref])
        self._reject(game, {"action_id": "block", "blocks": {ground.ref: source.ref}}, actor="B")
        self._act(game, {"action_id": "block", "blocks": {reach.ref: source.ref}}, actor="B")

    def test_flightrotation_indefinite_through_cleanup(self):
        from optional_result_followup_fixture import OptionalResultFollowupFixture

        game, flyers, gifts = self._rotation()
        self._rotate(game, gifts)
        game.engine.move_card(flyers[0].object_id, "graveyard", reason="Remove source")
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual(tuple("BCDA"), self._controllers(game, *gifts.values()))

    def test_flightrotation_source_removal_and_blink(self):
        game, flyers, gifts = self._rotation()
        game.engine.move_card(flyers[0].object_id, "exile", reason="Remove source")
        self._rotate(game, gifts)
        card = gifts["B"]
        old = card.logical_object_id
        game.engine.move_card(card.object_id, "exile", reason="Blink")
        game.engine.move_card(card.object_id, "battlefield", controller="B", reason="Return")
        self.assertNotEqual(old, game.state.cards[card.object_id].logical_object_id)
        self.assertEqual(tuple("BBDA"), self._controllers(game, *gifts.values()))

    def test_flightrotation_multiplayer_departure(self):
        for before in (True, False):
            with self.subTest(before=before):
                game, _, gifts = self._rotation()
                if not before:
                    self._rotate(game, gifts)
                self.priority(game, "B")
                self._act(game, {"action_id": "concede", "choices": {"confirm_concede": True}}, actor="B")
                gone = gifts.pop("B")
                self.assertNotEqual("battlefield", game.state.cards[gone.object_id].zone)
                if before:
                    self._rotate(game, gifts)
                self.assertEqual(tuple("CDA" if before else "ADA"), self._controllers(game, *gifts.values()))

    def test_flightrotation_lost_flying_or_departed(self):
        game, flyers, gifts = self._rotation()
        for card in flyers:
            game.engine.move_card(card.object_id, "hand", reason="Return declared flyers")
        gifts.pop("A")
        self.assertFalse(game.state.combat.attackers)
        self._rotate(game, gifts)
        self.assertEqual(tuple("CDA"), self._controllers(game, *gifts.values()))

    def test_flightrotation_preblock_priority_and_counter(self):
        game = self._air_game()
        flyers = self._flyers(game)
        counter = self.add(game.engine, "Stifle", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self._declare(game, flyers)
        self.assertEqual(("declare_attackers", "priority"), (game.state.step, game.state.pending_decision.kind))
        self.cast(game, "B", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(tuple("AAA"), self._controllers(game, *flyers))
        self.assertEqual(3, len(game.state.combat.attackers))

    @staticmethod
    def _size(game, card):
        return tuple(game.engine._numeric_stat(card.object_id, key) for key in ("power", "toughness"))

    def _fund(self, game, actor, mana):
        from engine_advance_support import clear_engine_priority

        self.priority(game, actor)
        clear_engine_priority(game.engine, clear_passes=True)
        game.engine._add_mana_to_pool(actor, mana)
        game.engine._grant_priority(actor)
        game.engine.pump()

    def _pump_offer(self, game, source, actor="A"):
        self.priority(game, actor)
        actions = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["legal"]["actions"]
        return [a for a in actions if a["id"].startswith("activate:" + source.ref + ":")]

    def _pump(self, game, source, color="U", actor="A"):
        action, = self._pump_offer(game, source, actor)
        ability, = game.engine._activated_abilities(game.state.cards[source.object_id])
        option, = [o for o in ability.mana_cost_options if o.requirements.get(color)]
        command = {"action_id": action["id"], "pay": "auto", "cost_option": option.option_id}
        self._act(game, command, actor=actor)
        self.assertEqual("activated_ability", game.state.stack[-1].kind)
        self.assertFalse(game.state.stack[-1].targets)

    def test_flightrotation_hybrid_white_blue(self):
        for color in "WU":
            with self.subTest(color=color):
                game = self._air_game()
                source, wing = self._flyers(game, 2)
                self._declare(game, [source, wing])
                self._fund(game, "A", {"C": 2, color: 1})
                self._pump(game, source, color)
                self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
                self.resolve_top(game)
                self.assertEqual((5, 5), self._size(game, source))
                self.assertEqual((3, 3), self._size(game, wing))

    def test_flightrotation_denied_or_restricted_payment(self):
        from quorune.mana_provenance import add_mana

        for mana, restricted in (({"C": 3}, False), ({"U": 2}, False), ({"C": 2, "U": 1}, True)):
            with self.subTest(mana=mana):
                game = self._air_game()
                source, = self._flyers(game, 1)
                add_mana(game.state.players["A"], mana, restriction="artifact_spell_only" if restricted else None)
                scenario.prepare_checkpoint(self, game)
                ability, = game.engine._activated_abilities(source)
                command = {"action_id": f"activate:{source.ref}:{ability.ability_id}",
                           "cost_option": ability.mana_cost_options[0].option_id, "pay": "auto"}
                self._reject(game, command)
                self._reject(game, command, actor="B")
                self.assertFalse(game.state.stack)

    def test_flightrotation_repeated_activation(self):
        game = self._air_game()
        source, = self._flyers(game, 1)
        counter = self.add(game.engine, "Stifle", zone="hand", seat="B")
        self.add(game.engine, "Island", seat="B")
        self._declare(game, [source])
        self._fund(game, "A", {"C": 4, "U": 2})
        self._pump(game, source)
        self._pump(game, source)
        self.assertEqual(2, len(game.state.stack))
        self.cast(game, "B", counter, [game.state.stack[-1].ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((5, 5), self._size(game, source))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

    def test_flightrotation_attacking_set_both_sides(self):
        game = self._air_game()
        source, wing = self._flyers(game, 2, owner="B")
        self._declare(game, [wing])
        late = self._bird(game, attacking="B")
        self._fund(game, "B", {"C": 2, "W": 1})
        self._pump(game, source, "W", actor="B")
        self.resolve_top(game)
        self.assertEqual((3, 3), self._size(game, wing))
        self.assertEqual((2, 2), self._size(game, late))
        self.assertEqual((4, 4), self._size(game, source))

    def test_flightrotation_no_attack_and_expiry(self):
        game = self._air_game()
        source, = self._flyers(game, 1)
        scenario.prepare_checkpoint(self, game, mana={"C": 2, "U": 1})
        self._pump(game, source)
        self.resolve_top(game)
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self.attack(game, [(source, "B")])
        self.assertEqual((4, 4), self._size(game, source))
        self.until(game, lambda g: g.state.phase_index >= 9)
        self.assertEqual(36, game.state.players["B"].life)

    def test_flightrotation_pump_locked_cohort(self):
        game = self._air_game()
        source, wing = self._flyers(game, 2)
        self._declare(game, [source, wing])
        self._fund(game, "A", {"C": 2, "U": 1})
        self._pump(game, source)
        self.resolve_top(game)
        late = self._bird(game, attacking="B")
        game.engine.change_control(wing.object_id, "B", reason="Leave combat")
        self.assertNotIn(wing.object_id, game.state.combat.attackers)
        self.assertEqual((3, 3), self._size(game, wing))
        self.assertEqual((1, 1), self._size(game, late))

    def test_flightrotation_pump_blink_and_stacking(self):
        from optional_result_followup_fixture import OptionalResultFollowupFixture

        game = self._air_game()
        source, wing = self._flyers(game, 2)
        self._declare(game, [source, wing])
        self._fund(game, "A", {"C": 4, "U": 2})
        for _ in range(2):
            self._pump(game, source)
            self.resolve_top(game)
        self.assertEqual((6, 6), self._size(game, source))
        self.assertEqual((4, 4), self._size(game, wing))
        game.engine.move_card(wing.object_id, "exile", reason="Blink")
        game.engine.move_card(wing.object_id, "battlefield", controller="A", reason="Return")
        self.assertEqual((2, 2), self._size(game, wing))
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual((4, 4), self._size(game, source))
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))

    def test_flightrotation_activation_and_trigger_replay(self):
        game, flyers, gifts = self._rotation()
        self._fund(game, "A", {"C": 2, "U": 1})
        self.checkpoint(game)
        self._pump(game, flyers[0])
        self.resolve_top(game)
        self.assertEqual((3, 3), self._size(game, gifts["A"]))
        self._donor_options(game)
        game = self.replay(game, load=True)
        self._rotate(game, gifts)
        game = self.replay(game, load=True)
        self.assertEqual(tuple("BCDA"), self._controllers(game, *gifts.values()))
        self.assertEqual((3, 3), self._size(game, gifts["A"]))

    def test_flightrotation_original_binding(self):
        card = self.db.lookup(GALE, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        face, = ir.faces
        self.assertEqual(["keyword_ability", "activated_ability", "triggered_ability"], [n.kind for n in face.nodes])
        self.assertEqual(card.oracle_text.splitlines(), [card.oracle_text[n.span.start:n.span.end] for n in face.nodes])
        report, library = register_card(self.db, self.registry, GALE)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        self.assertEqual("capability_closed", report["trust_basis"])
        programs = library.programs_for_oracle(card.oracle_id)
        self.assertCountEqual(["continuous", "activate", "creature.attacks"], [p.event for p in programs])
        for program in programs:
            self.assertTrue(bind_semantic_program_runtime(program, capability_registry=self.registry, profile=PROFILE)["strict"])

    def test_flightrotation_cast_and_identity(self):
        card = self.db.lookup(GALE, fuzzy=False)
        self.assertEqual(("{3}{U}{U}", "4", "4"), (card.mana_cost, card.power, card.toughness))
        self.assertIn("Legendary Creature", card.type_line)
        self.assertIn("Djinn", card.type_line)
        self.assertEqual({"U", "W"}, set(card.color_identity))
        game = self._air_game()
        source = self.add(game.engine, GALE, zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "U": 2})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual((4, 4), self._size(game, source))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))

    def test_flightrotation_changed_text_and_sibling(self):
        card = self.db.lookup(GALE, fuzzy=False)
        for before, after in (("three or more", "two or more"), ("you control", "an opponent controls"),
                              ("their right", "their left"), ("until end of turn", "until your next turn"),
                              ("their right.", "their right. Draw three cards.")):
            with self.subTest(after=after):
                changed = replace(card, oracle_text=card.oracle_text.replace(before, after))
                ir = compile_oracle_card(changed, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertNotEqual("exact", ir.status)
        self.assertTrue(register_card(self.db, self.registry, SWITCH)[0]["strict_capability_ready"])

    def test_flightrotation_dependency_withdrawal(self):
        from quorune.rules.directional_control import DONATION_CAPABILITY

        card = self.db.lookup(GALE)
        for dependency in ("activation.mana_cost.fixed_complex", "state_query.permanent.public_state_predicate",
                           "continuous.resolution.fixed_characteristics_until_end_of_turn",
                           "trigger.event.qualified_attack_batch", DONATION_CAPABILITY, "continuous.control.fixed_resolution"):
            with self.subTest(dependency=dependency):
                self.assert_shared_capability_required(card.oracle_id, dependency)
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=None).status)

    def test_flightrotation_directional_owner_isolation(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.directional_control import DONATION_CAPABILITY

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == DONATION_CAPABILITY).update(
            status="blocked", blockers=["Withhold donations"])
        registry = build_verified_capability_registry(raw)
        self.assertFalse(register_card(self.db, registry, GALE)[0]["strict_capability_ready"])
        for sibling in (SWITCH, "Aminatou, the Fateshifter", DRAKE):
            self.assertTrue(register_card(self.db, registry, sibling)[0]["strict_capability_ready"], sibling)
        with patch("quorune.compiler.directional_control.flying_attack_rotation_result", return_value=None):
            ir = compile_oracle_card(self.db.lookup(GALE), capability_registry=self.registry, capability_profile=PROFILE)
            self.assertNotEqual("exact", ir.status)

    def test_flightrotation_malformed_activation_and_trigger(self):
        card = self.db.lookup(GALE)
        _, library = register_card(self.db, self.registry, GALE)
        programs = {p.event: p for p in library.programs_for_oracle(card.oracle_id)}
        trigger = programs["creature.attacks"]
        pump = programs["activate"]
        for damaged in (replace(trigger, event_condition=None),
                        replace(trigger, effects=[{**trigger.effects[0], "direction": "left"}]),
                        replace(pump, cost_schema={**pump.cost_schema, "tap_source": True}),
                        replace(pump, effects=[{**pump.effects[0], "power": 2}])):
            result = bind_semantic_program_runtime(damaged, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"], damaged.event)

    def test_flightrotation_multiple_sources_extra_combat(self):
        game = self._air_game()
        self.add(game.engine, "Sakashima of a Thousand Faces")
        flyers = self._flyers(game)
        other = self.add(game.engine, GALE, ref="second-source")
        extra = self.add(game.engine, "Relentless Assault", zone="hand")
        self._declare(game, flyers)
        self.assertEqual((1, 1), tuple(self.trigger_count(game, c) for c in (flyers[0], other)))
        self._rotate(game, {"A": other})
        self._rotate(game, {"A": flyers[2], "B": other})
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self._fund(game, "A", {"R": 2, "C": 2})
        self.cast(game, "A", extra)
        self.assertIsNone(self.resolve(game))
        bird = self._bird(game)
        self.attack(game, [(c, "B") for c in (*flyers[:2], bird)])
        self.assertEqual(1, self.trigger_count(game, flyers[0]))
        self.assertEqual(0, self.trigger_count(game, other))

    def test_flightrotation_resolves_after_response(self):
        game = self._air_game()
        source, ground = self._flyers(game, 2, last="Grizzly Bears")
        jump = self.add(game.engine, "Jump", zone="hand")
        self._declare(game, [source, ground])
        self._fund(game, "A", {"C": 2, "U": 2})
        self._pump(game, source)
        self.cast(game, "A", jump, [ground.ref])
        self.resolve_top(game)
        self.assertIn("flying", game.engine._combat_keywords(ground))
        self.resolve_top(game)
        self.assertEqual((3, 3), self._size(game, ground))

    def test_flightrotation_ability_loss_and_restore(self):
        from optional_result_followup_fixture import OptionalResultFollowupFixture

        game = self._air_game()
        source, drake, third = self._flyers(game)
        frog = self.add(game.engine, "Turn to Frog", zone="hand")
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "U": 1})
        self.cast(game, "A", frog, [third.ref])
        self.resolve_top(game)
        self.assertNotIn("flying", game.engine._combat_keywords(third))
        self.attack(game, [(c, "B") for c in (source, drake, third)])
        self.assertEqual(0, self.trigger_count(game, source))
        self._fund(game, "A", {"C": 2, "U": 1})
        self._pump(game, source)
        self.resolve_top(game)
        self.assertEqual((1, 1), self._size(game, third))
        self.assertEqual((3, 3), self._size(game, drake))
        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[third.object_id]))

if __name__ == "__main__":
    unittest.main()
