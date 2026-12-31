"""Locked-X public reveal, selectable permanents, and replacement-adjusted remainder."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from test_controller_creature_keyword_absence import register_card
from test_qualified_zone_event_queries import query_record
from quorune import zone_transitions
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.announced_permanent_reveal import CAPABILITY, DEPENDENCIES
from scripts.build_test_database import build_fixture_database
from fixture_db_support import attach_fixture_db_deck

CARD = "Genesis Wave"
PROFILE = "commander_review"
ORACLE = (
    "Reveal the top X cards of your library. You may put any number of permanent cards with mana value "
    "X or less from among them onto the battlefield. Then put all cards revealed this way that weren't "
    "put onto the battlefield into your graveyard."
)


class AnnouncedPermanentRevealTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "announced-permanent-reveal.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "announced-permanent-reveal-cards.json",
            "state-qualified-zone-cards.json", "ability-source-counter-cards.json", "banding-cards.json",
            "graveyard-exile-replacement-cards.json", "mixed-permanent-target-cards.json",
            "qualified-attack-batch-cards.json",
        )], database)
        attach_fixture_db_deck(cls, database, 'Announced permanent reveal')

    def test_compiler_binds_the_whole_public_prefix_and_both_results_to_announced_x(self):
        record = replace(query_record(ORACLE), type_line="Sorcery", mana_cost="{X}{G}{G}{G}")
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(ORACLE, ORACLE[node.span.start:node.span.end])
        self.assertTrue(set(DEPENDENCIES) <= set(node.capability_dependencies))
        self.assertEqual(1, node.effects[0]["amount"]["coefficient"])
        for old, new in (("Reveal", "Look at"), ("any number", "exactly one"),
                         ("X or less", "X or greater"), ("into your graveyard", "into your hand")):
            with self.subTest(new=new):
                other = replace(record, oracle_text=ORACLE.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    other, capability_registry=self.registry, capability_profile=PROFILE).status)
        no_x = replace(record, mana_cost="{3}{G}{G}{G}")
        self.assertNotEqual("exact", compile_oracle_card(no_x, capability_registry=self.registry,
                                                        capability_profile=PROFILE).status)
        admitted, semantics = register_card(self.db, self.registry, CARD)
        self.assertTrue(admitted["strict_capability_ready"], admitted["blockers"])
        program, = semantics.programs_for_oracle(self.db.lookup(CARD, fuzzy=False).oracle_id)
        dependencies = [key for key in program.capability_dependencies if key != CAPABILITY]
        changed = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        self.assertFalse(bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                       profile=PROFILE)["strict"])

    def library(self, game, names, *, exact=False):
        if exact:
            for object_id in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(object_id, "exile", log=False)
        top = []
        for index, name in reversed(tuple(enumerate(names))):
            card = self.add(game.engine, name, zone="library", ref=f"reveal-position-{index}")
            top.insert(0, card)
        return tuple(top)

    def cast(self, game, spell, x, *, mana=None):
        self.assert_closed(game, spell)
        self.prepare(game, mana=mana or {"C": x, "G": 3})
        self.checkpoint(game)
        offer = self.action(game, "A", spell)
        receipt = game.act("pilot:A", {"action_id": offer["id"], "x": x, "pay": "auto"})
        self.assertTrue(receipt.ok, receipt.summary)
        self.assertEqual(x, game.state.stack[-1].x_value)

    @staticmethod
    def card(game, card):
        return game.state.cards[card.object_id]

    def choose(self, game, cards):
        receipt = game.act("pilot:A", {"action_id": "choose", "cards": [card.ref for card in cards]})
        self.assertTrue(receipt.ok, receipt.summary)

    def decision(self, game):
        packet = game.packet("pilot:A", full=True)["decision"]
        self.assertEqual("semantic.choice", packet["kind"])
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        return packet

    def test_locked_prefix_only_offers_eligible_cards_and_commits_the_selected_set_together(self):
        game = self.session(10736101)
        spell = self.add(game.engine, CARD, zone="hand")
        body, land, optional, expensive, nonpermanent, outside = self.library(game, (
            "Grizzly Bears", "Generic Bound Plains", "Sol Ring", "Colossal Dreadmaw", "Murder", "Generic Bound Plains",
        ))
        self.cast(game, spell, 5)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        offer = self.decision(game)
        self.assertEqual([card.ref for card in (body, land, optional, expensive, nonpermanent)], offer["ctx"]["revealed"])
        self.assertEqual([body.ref, land.ref, optional.ref], offer["ctx"]["legal_actions"][0]["choice_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        for refs in ([outside.ref], [expensive.ref], [nonpermanent.ref], [body.ref, body.ref]):
            with self.subTest(refs=refs):
                rejected = game.act("pilot:A", {"action_id": "choose", "cards": refs})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "cards": [body.ref]}).ok)
        game = self.replay(game, load=True)
        self.choose(game, (body, land))
        self.assertEqual("earliest_first", self.decision(game)["ctx"]["legal_actions"][0]["choice_schema"]["order"])
        before = authoritative_state_hash(game.state)
        for pilot, refs in (("B", [body.ref, land.ref]), ("A", [body.ref]), ("A", [body.ref, body.ref]),
                            ("A", [body.ref, outside.ref])):
            self.assertFalse(game.act("pilot:" + pilot, {"action_id": "choose", "cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.choose(game, (land, body))
        self.assertEqual(["battlefield", "battlefield"], [self.card(game, card).zone for card in (body, land)])
        self.assertGreater(self.card(game, body).zone_timestamp, self.card(game, land).zone_timestamp)
        self.assertEqual("library", self.card(game, optional).zone)
        order = self.decision(game)["ctx"]["legal_actions"][0]["choice_schema"]
        self.assertEqual({optional.ref, expensive.ref, nonpermanent.ref}, set(order["legal_refs"]))
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": "choose", "cards": [optional.ref, expensive.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.choose(game, (nonpermanent, optional, expensive))
        self.assertEqual([nonpermanent.object_id, optional.object_id, expensive.object_id],
                         game.state.players["A"].zones["graveyard"][-4:-1])
        self.assertEqual("library", self.card(game, outside).zone)
        self.replay(game, load=True)

    def test_a_real_arriving_replacement_applies_to_the_later_graveyard_instruction(self):
        game = self.session(10736102)
        spell = self.add(game.engine, CARD, zone="hand")
        peace, land, rest = self.library(game, ("Rest in Peace", "Generic Bound Plains", "Murder"))
        self.assert_closed(game, peace)
        self.cast(game, spell, 3)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        self.choose(game, (peace, land))
        self.choose(game, (peace, land))
        self.assertEqual(("battlefield", "battlefield", "exile"),
                         tuple(self.card(game, card).zone for card in (peace, land, rest)))
        self.assertLess(self.card(game, peace).zone_timestamp, self.card(game, land).zone_timestamp)
        self.assertEqual("exile", self.card(game, spell).zone)
        self.assertFalse(self.card(game, rest).object_id in game.state.players["A"].zones["graveyard"])
        self.replay(game, load=True)

    def test_zero_does_not_reveal_and_short_library_allows_zero_selections(self):
        for x in (0, 5):
            with self.subTest(x=x):
                game = self.session(10736110 + x)
                spell = self.add(game.engine, CARD, zone="hand")
                body, land = self.library(game, ("Grizzly Bears", "Generic Bound Plains"), exact=True)
                self.cast(game, spell, x)
                result = self.resolve(game)
                if x:
                    self.assertEqual("semantic.choice", result.kind)
                    self.assertEqual([body.ref, land.ref], self.decision(game)["ctx"]["revealed"])
                    self.choose(game, ())
                    self.choose(game, (body, land))
                else:
                    self.assertIsNone(result)
                    self.assertFalse(any(event.code == "library.reveal" for event in game.state.events))
                expected = "graveyard" if x else "library"
                self.assertEqual([expected, expected], [self.card(game, card).zone for card in (body, land)])
                self.assertTrue(game.state.players["A"].in_game)
                self.replay(game, load=True)

    def test_revealed_aura_and_siege_use_native_entry_choices_for_the_same_batch(self):
        game = self.session(10736103)
        spell = self.add(game.engine, CARD, zone="hand")
        existing = self.add(game.engine, "Grizzly Bears", seat="B", ref="aura-existing-creature")
        aura, battle, body = self.library(game, ("Pacifism", "Invasion of Zendikar", "Grizzly Bears"))
        self.cast(game, spell, 4)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.choose(game, (aura, battle, body))
        pending = self.decision(game)["ctx"]
        self.assertEqual(aura.ref, pending["entering"])
        self.assertEqual([existing.ref], pending["legal_actions"][0]["choice_schema"]["legal_values"])
        self.assertEqual(["library"] * 3, [self.card(game, row).zone for row in (aura, battle, body)])
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        wrong = game.act("pilot:A", {"action_id": "choose", "attachment": body.ref})
        self.assertFalse(wrong.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "attachment": existing.ref})
        self.assertTrue(result.ok, result.summary)

        pending = self.decision(game)["ctx"]
        self.assertEqual(battle.ref, pending["entering"])
        self.assertEqual(["B", "C", "D"], pending["legal_actions"][0]["choice_schema"]["legal_values"])
        self.assertEqual(["library"] * 3, [self.card(game, row).zone for row in (aura, battle, body)])
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        wrong = game.act("pilot:A", {"action_id": "choose", "protector": "A"})
        self.assertFalse(wrong.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        history_start = len(game.state.turn_history.events)
        with patch.object(zone_transitions, "dispatch_committed_batch_zone_events",
                          wraps=zone_transitions.dispatch_committed_batch_zone_events) as dispatch:
            result = game.act("pilot:A", {"action_id": "choose", "protector": "C"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(["library"] * 3, [self.card(game, row).zone for row in (aura, battle, body)])
            self.choose(game, (body, battle, aura))
        self.assertTrue(result.ok, result.summary)
        grouped_entries = [tuple(occurrence.card_ref for occurrence in call.args[2]
                                 if occurrence.origin == "library" and occurrence.destination == "battlefield")
                           for call in dispatch.call_args_list]
        self.assertEqual([(aura.ref, battle.ref, body.ref)], [group for group in grouped_entries if group])
        actual = tuple(self.card(game, row) for row in (aura, battle, body))
        self.assertEqual(["battlefield"] * 3, [card.zone for card in actual])
        recorded = [row.object_incarnation for row in game.state.turn_history.events[history_start:]
                    if row.kind == "permanent_entered" and row.actor == "A"]
        self.assertEqual([card.logical_object_id for card in actual], recorded)
        self.assertGreater(actual[1].zone_timestamp, actual[2].zone_timestamp)
        self.assertGreaterEqual(actual[0].zone_timestamp, actual[1].zone_timestamp)
        self.assertEqual(existing.object_id, self.card(game, aura).attached_to)
        self.assertEqual("C", self.card(game, battle).battle_protector)
        self.assertGreater(self.card(game, battle).counters["defense"], 0)
        self.replay(game, load=True)

    def test_selected_aura_without_a_legal_attachment_joins_the_actual_graveyard_set(self):
        game = self.session(10736104)
        spell = self.add(game.engine, CARD, zone="hand")
        aura, body, rest = self.library(game, ("Pacifism", "Grizzly Bears", "Murder"))
        self.cast(game, spell, 3)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.choose(game, (aura, body))
        self.assertEqual(("library", "battlefield", "library"),
                         tuple(self.card(game, row).zone for row in (aura, body, rest)))
        order = self.decision(game)["ctx"]["legal_actions"][0]["choice_schema"]
        self.assertEqual({aura.ref, rest.ref}, set(order["legal_refs"]))
        game = self.replay(game, load=True)
        self.choose(game, (rest, aura))
        self.assertEqual(("graveyard", "battlefield", "graveyard"),
                         tuple(self.card(game, row).zone for row in (aura, body, rest)))
        self.replay(game, load=True)


    def test_historical_reveal_retains_shared_timestamp_and_no_extra_choice(self):
        game = self.session(2866137)
        game.state.entry_timestamp_version = None
        spell = self.add(game.engine, CARD, zone="hand")
        pair = self.library(game, ("Grizzly Bears", "Generic Bound Plains"))
        self.cast(game, spell, 2)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.choose(game, pair)
        cards = [self.card(game, card) for card in pair]
        self.assertEqual(["battlefield", "battlefield"], [card.zone for card in cards])
        self.assertEqual(cards[0].zone_timestamp, cards[1].zone_timestamp)

    def test_native_entry_components_follow_their_own_arrival(self):
        from quorune.continuous_effect_state import ResolutionEffectSource
        from quorune.entry_results import EntryCharacteristicAddition
        from quorune.zone_transitions import ZoneTransitionOwner

        game = self.session(2866138)
        card = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        addition = EntryCharacteristicAddition(ResolutionEffectSource("entry-source"), (), (), True, (4, 5))
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            [(card.object_id, "battlefield")], reason="animated entry",
            entry_characteristic_additions={card.object_id: addition},
        )
        card = self.card(game, card)
        effects = [row for row in game.state.continuous_effects if row.source_id == "entry-source"]
        self.assertEqual(2, len(effects))
        self.assertEqual({card.zone_timestamp + 1}, {row.timestamp for row in effects})
        self.assertEqual({card.logical_object_id}, {row.locked_objects[0].logical_object_id for row in effects})


class AnnouncedArtifactRevealTests(SelectedCatalogFixture, unittest.TestCase):
    name = "Saheeli's Directive"
    library = AnnouncedPermanentRevealTests.library
    choose = AnnouncedPermanentRevealTests.choose
    decision = AnnouncedPermanentRevealTests.decision
    cast = AnnouncedPermanentRevealTests.cast

    def setUp(self):
        self.use_selected_catalog()

    def test_artifact_scope_keeps_improvise_and_locked_x_independent(self):
        from quorune.rules.announced_permanent_reveal import validate_announced_permanent_reveal

        card = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual("1aee3a93-d064-4d10-9fe6-879a1f342c1f", card.oracle_id)
        self.assertEqual("{X}{R}{R}{R}", card.mana_cost)
        options = dict(capability_registry=self.registry, capability_profile=PROFILE)
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        payment, reveal = ir.faces[0].nodes
        self.assertIn("casting.payment.improvise", payment.capability_dependencies)
        self.assertEqual(card.oracle_text.splitlines()[1], card.oracle_text[reveal.span.start:reveal.span.end])
        self.assertTrue(set(DEPENDENCIES) <= set(reveal.capability_dependencies))
        effect, = reveal.effects
        self.assertEqual(2, effect["schema_version"])
        self.assertEqual(1, effect["amount"]["coefficient"])
        for change in ({"schema_version": True}, {"schema_version": 3}, {"amount": 2}, {"player": "B"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate_announced_permanent_reveal({**effect, **change})
        for old, new in (("artifact cards", "creature cards"), ("X or less", "X or more"),
                         ("your graveyard", "your hand"), ("any number", "one")):
            with self.subTest(new=new):
                other = replace(card, oracle_text=card.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(other, **options).status)
        admission, semantics = register_card(self.db, self.registry, self.name)
        self.assertTrue(admission["strict_capability_ready"], admission["blockers"])
        for capability in (CAPABILITY, "casting.payment.improvise"):
            program, = (p for p in semantics.programs_for_oracle(card.oracle_id)
                        if capability in p.capability_dependencies)
            remaining = tuple(key for key in program.capability_dependencies if key != capability)
            stripped = replace(program, capability_dependencies=remaining,
                               capability_closure=self.registry.closure(remaining, profile=PROFILE).to_dict() if remaining else None)
            self.assertFalse(bind_semantic_program_runtime(
                stripped, capability_registry=self.registry, profile=PROFILE,
            )["strict"])

    def test_paid_x_limits_each_artifact_and_preserves_public_reveal_and_private_remainder_order(self):
        game = self.session(10736131)
        spell = self.add(game.engine, self.name, zone="hand")
        first = self.add(game.engine, "Ornithopter")
        second = self.add(game.engine, "Memnite")
        foreign = self.add(game.engine, "Memnite", seat="B", ref="foreign-helper")
        tapped = self.add(game.engine, "Memnite", ref="tapped-helper")
        tapped.tapped = True
        wrong = self.add(game.engine, "Grizzly Bears")
        hidden = self.add(game.engine, "Counterspell", zone="hand", ref="private-reveal-hand")
        lotus, ingot, creature, expensive, ring, outside = self.library(game, (
            "Gilded Lotus", "Darksteel Ingot", "Grizzly Bears", "Myr Enforcer", "Sol Ring", "Mind Stone",
        ))
        self.assert_closed(game, spell)
        self.prepare(game, mana={"R": 3, "C": 3})
        self.checkpoint(game)
        action = self.action(game, "A", spell)
        command = {"action_id": action["id"], "pay": "auto", "x": 5}
        before = authoritative_state_hash(game.state)
        # At X=0 no generic symbol remains, even though three red are still due.
        self.assertFalse(game.act("pilot:A", {**command, "x": 0, "improvise_cards": [first.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        for refs in ([first.ref], [first.ref, first.ref], [first.ref, foreign.ref],
                     [first.ref, tapped.ref], [first.ref, wrong.ref]):
            self.assertFalse(game.act("pilot:A", {**command, "improvise_cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        command["improvise_cards"] = [first.ref, second.ref]
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(5, game.state.stack[-1].x_value)
        self.assertTrue(all(game.state.cards[p.object_id].tapped for p in (first, second)))
        self.assertFalse(game.state.cards[foreign.object_id].tapped)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertFalse(any(event.code == "library.reveal" for event in game.state.events))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        shown = (lotus, ingot, creature, expensive, ring)
        reveal, = [event for event in game.state.events if event.code == "library.reveal"]
        self.assertEqual([{"ref": c.ref, "name": c.printed_name} for c in shown], reveal.details["cards"])
        # Read each event tail before decision() advances B's cursor. Public previews
        # identify the printed cards without exposing their physical library refs.
        for seat in "BCD":
            packet = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            event, = [row for row in packet["events"] if row["c"] == "library.reveal"]
            self.assertTrue(event["pub"])
            self.assertEqual(reveal.event_id, event["id"])
            self.assertEqual([(c.printed_name, c.oracle_id[:8]) for c in shown],
                             [(row["n"], row["cid"]) for row in event["cards"]])
            public = json.dumps(packet)
            for card in shown:
                self.assertNotIn(card.ref, public)
            self.assertNotIn(outside.ref, public)
            self.assertNotIn(hidden.ref, public)
        offer = self.decision(game)["ctx"]
        self.assertEqual([c.ref for c in shown], offer["revealed"])
        self.assertEqual([lotus.ref, ingot.ref, ring.ref], offer["legal_actions"][0]["choice_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        for actor, refs in (("B", [ring.ref]), ("A", [creature.ref]), ("A", [expensive.ref]),
                            ("A", [outside.ref]), ("A", [lotus.ref, lotus.ref])):
            self.assertFalse(game.act("pilot:" + actor, {"action_id": "choose", "cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.choose(game, (lotus, ingot))
        self.assertEqual("earliest_first", self.decision(game)["ctx"]["legal_actions"][0]["choice_schema"]["order"])
        self.choose(game, (ingot, lotus))
        for card in (ingot, lotus):
            self.assertEqual("battlefield", game.state.cards[card.object_id].zone)
            self.assertEqual("A", game.state.cards[card.object_id].controller)
        self.assertLess(game.state.cards[ingot.object_id].zone_timestamp, game.state.cards[lotus.object_id].zone_timestamp)
        rest = (ring, expensive, creature)
        self.assertEqual({c.ref for c in rest}, set(self.decision(game)["ctx"]["legal_actions"][0]["choice_schema"]["legal_refs"]))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "cards": [c.ref for c in rest]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        self.choose(game, rest)
        self.assertEqual([c.object_id for c in (*rest, spell)], game.state.players["A"].zones["graveyard"][-4:])
        self.assertEqual(outside.object_id, game.state.players["A"].zones["library"][-1])
        self.replay(game, load=True)

    def test_zero_and_short_library_allow_no_entries_and_do_not_shuffle(self):
        for x in (0, 3):
            with self.subTest(x=x):
                game = self.session(10736140 + x)
                spell = self.add(game.engine, self.name, zone="hand")
                pair = self.library(game, ("Walking Ballista", "Grizzly Bears"), exact=True)
                self.cast(game, spell, x, mana={"R": 3, "C": x})
                result = self.resolve(game)
                if x:
                    self.assertEqual("semantic.choice", result.kind)
                    self.assertEqual([c.ref for c in pair], self.decision(game)["ctx"]["revealed"])
                    self.assertEqual([pair[0].ref], self.decision(game)["ctx"]["legal_actions"][0]["choice_schema"]["legal_refs"])
                    self.choose(game, ())
                    self.choose(game, pair)
                    self.assertEqual([c.object_id for c in (*pair, spell)], game.state.players["A"].zones["graveyard"])
                else:
                    self.assertIsNone(result)
                    self.assertFalse(any(event.code == "library.reveal" for event in game.state.events))
                    self.assertEqual([c.object_id for c in reversed(pair)], game.state.players["A"].zones["library"])
                self.replay(game, load=True)

    def test_artifact_land_enters_and_graveyard_replacement_applies_to_the_rest(self):
        game = self.session(10736151)
        spell = self.add(game.engine, self.name, zone="hand")
        replacement = self.add(game.engine, "Rest in Peace", seat="C")
        self.assert_closed(game, replacement)
        land, other = self.library(game, ("Ancient Den", "Grizzly Bears"))
        self.cast(game, spell, 2, mana={"R": 3, "C": 2})
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assertEqual([land.ref], self.decision(game)["ctx"]["legal_actions"][0]["choice_schema"]["legal_refs"])
        self.choose(game, (land,))
        self.assertEqual(["battlefield", "exile", "exile"],
                         [game.state.cards[c.object_id].zone for c in (land, other, spell)])
        self.replay(game, load=True)
