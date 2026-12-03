from __future__ import annotations

"""Pinned CR 400.7/603.6a/608.2c-d: one private choice, one entry batch."""

from dataclasses import replace
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import _card_payload, build_fixture_database
import test_bound_effect_programs as witnesses


COMMITTED_ENTRY_NAME = "Prepare the Orchard"
COMMITTED_ENTRY_BODY = (
    "You sacrifice a creature. If you do, draw a card, then you may put a "
    "land card and/or a creature card from your hand onto the battlefield."
)
COMMITTED_ENTRY_MODAL = (
    "Choose one —\n"
    "• Tend the Beds — " + COMMITTED_ENTRY_BODY + "\n"
    "• Retrieve the Tools — Return one or two target permanent cards from your graveyard to your hand."
)
DUAL_ENTRY_NAME = "Orchard Rootling"
GRAVEYARD_RESPONSE_NAME = "Clear the Ledger"

_ANNOUNCED_ENTRY_TEST_SPELL = "Furrow the Fault"
_ANNOUNCED_ENTRY_TEST_TEXT = (
    "Furrow the Fault deals X damage to target creature. Then you may put up to X land cards from your "
    "graveyard and/or hand onto the battlefield tapped."
)
_ANNOUNCED_ENTRY_TEST_SHIELD = "Pumice Guard"
_ANNOUNCED_ENTRY_TEST_BOUNCE = "Unmoor the Sentry"
_ANNOUNCED_ENTRY_TEST_BACK_LAND = "Glider Survey"
_ANNOUNCED_ENTRY_TEST_FRONT_LAND = "Kettle Basin"


def _announced_land_entry_record(text=_ANNOUNCED_ENTRY_TEST_TEXT):
    return replace(witnesses.record(text, "Sorcery"), name=_ANNOUNCED_ENTRY_TEST_SPELL,
                   oracle_id="00000000-0000-4000-8000-000000663440", mana_cost="{X}{R}", mana_value=1)


class AnnouncedLandEntryCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, record):
        return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

    def test_mixed_land_entry_requires_its_original_announced_damage_and_owned_scope(self):
        from quorune.object_query import ObjectQueryResult
        from quorune.private_hand_entry_model import (
            ANNOUNCED_LAND_ENTRY_CAPABILITY, AnnouncedLandEntryCollection, entry_collection_matches,
        )
        from quorune.query_effect_amount_model import CastXAmountSpec
        from quorune.rules.announced_land_entry import TEMPLATE, announced_land_entry_node_capabilities
        from quorune.rules.capabilities import CapabilityRegistry

        card = _announced_land_entry_record()
        ir = self.compile(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(TEMPLATE, node.template_id)
        self.assertIn(ANNOUNCED_LAND_ENTRY_CAPABILITY, node.capability_dependencies)
        damage, entry = node.effects
        self.assertEqual(CastXAmountSpec().to_dict(), damage["amount"])
        self.assertEqual(damage["amount"], entry["selection"]["maximum"])
        self.assertEqual(["graveyard", "hand"], entry["selection"]["query"]["zones"])
        self.assertEqual(["land"], entry["selection"]["query"]["types_all"])
        self.assertEqual(("$controller", True), (entry["player"], entry["selection"]["tapped"]))
        self.assertEqual((), announced_land_entry_node_capabilities((entry, damage), node.target_schema, None))
        for wrong in ({"player": "$target.0"}, {"selection": {**entry["selection"], "maximum": 2}},
                      {"selection": {**entry["selection"], "tapped": 1}}):
            with self.subTest(wrong=wrong):
                self.assertEqual((), announced_land_entry_node_capabilities(
                    (damage, {**entry, **wrong}), node.target_schema, None))
        for maximum in (True, -1, damage["amount"]):
            with self.subTest(maximum=maximum), self.assertRaises(ValueError):
                AnnouncedLandEntryCollection.from_dict({**entry["selection"], "maximum": maximum})
        selected = AnnouncedLandEntryCollection(2)
        bound = selected.to_dict()
        for malformed in ({key: value for key, value in bound.items() if key != "maximum"},
                          {**bound, "query": {**bound["query"], "include_phased_out": 0}}):
            with self.subTest(malformed=malformed), self.assertRaises(ValueError):
                AnnouncedLandEntryCollection.from_dict(malformed)
        physical = ObjectQueryResult("land", "land", "Pumice Shelf", "A", "A", "graveyard",
                                     types=("land",), logical_object_id="land@1")
        self.assertTrue(entry_collection_matches(physical, selected))
        self.assertFalse(entry_collection_matches(replace(physical, physical_card=False), selected))
        for old, new in (
            ("graveyard and/or hand", "graveyard or hand"),
            ("from your", "from another player's"),
            ("land cards", "permanent cards"),
            ("up to X", "up to twice X"),
            ("tapped.", "untapped."),
        ):
            with self.subTest(new=new):
                self.assertNotEqual("exact", self.compile(replace(card, oracle_text=card.oracle_text.replace(old, new))).status)
        self.assertNotEqual("exact", self.compile(replace(card, mana_cost="{2}{R}")).status)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        row = next(row for row in raw["capabilities"] if row["id"] == ANNOUNCED_LAND_ENTRY_CAPABILITY)
        row.update(status="blocked", blockers=["withdrawn for the synthetic dependency witness"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(self.registry.evidence_fingerprint)
        rejected = compile_oracle_card(card, capability_registry=withdrawn, capability_profile="commander_review")
        self.assertNotEqual("exact", rejected.status)

    def test_mixed_land_entry_compiler_omission_is_killed(self):
        record = _announced_land_entry_record()
        self.assertEqual("exact", self.compile(record).status)
        with patch("quorune.compiler.announced_land_entry_templates._DAMAGE_AND_ENTRY") as omitted:
            omitted.fullmatch.return_value = None
            self.assertNotEqual("exact", self.compile(record).status)


class AnnouncedLandEntryNativeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = witnesses.BoundEffectProgramRuntimeTests.session
    add = witnesses.BoundEffectProgramRuntimeTests.add
    ready = witnesses.BoundEffectProgramRuntimeTests.ready
    checkpoint = witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve = witnesses.BoundEffectProgramRuntimeTests.resolve
    replay = witnesses.BoundEffectProgramRuntimeTests.replay

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "announced-land-entry.json"
        printed = (
            (_ANNOUNCED_ENTRY_TEST_SHIELD, "Prevent the next 5 damage that would be dealt to target creature this turn.", "Instant"),
            (_ANNOUNCED_ENTRY_TEST_BOUNCE, "Return target creature to its owner's hand.", "Instant"),
        )
        records = [
            _announced_land_entry_record(),
            *(replace(witnesses.record(text, type_line), name=name,
                       oracle_id=f"00000000-0000-4000-8000-{663441 + offset:012}",
                       mana_cost="{0}", mana_value=0)
              for offset, (name, text, type_line) in enumerate(printed)),
        ]
        for number, front, front_type, back, back_type in (
            (663443, _ANNOUNCED_ENTRY_TEST_BACK_LAND, "Sorcery", "Mooring Islet", "Land"),
            (663444, _ANNOUNCED_ENTRY_TEST_FRONT_LAND, "Land", "Under the Silt", "Sorcery"),
        ):
            faces = tuple({"name": name, "type_line": kind, "mana_cost": "" if kind == "Land" else "{1}",
                           "oracle_text": "" if kind == "Land" else "Draw a card.", "colors": []}
                          for name, kind in ((front, front_type), (back, back_type)))
            records.append(replace(witnesses.record(faces[0]["oracle_text"], front_type), name=front,
                                   oracle_id=f"00000000-0000-4000-8000-{number:012}",
                                   layout="modal_dfc", faces=faces, mana_cost=faces[0]["mana_cost"],
                                   mana_value=0 if front_type == "Land" else 1))
        substrate = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_text(encoding="utf-8"))
        substrate_names = {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body"}
        rows = [row for row in substrate["cards"] if row["name"] in substrate_names]
        rows.extend(_card_payload(card) for card in records)
        fixture.write_text(json.dumps({"schema_version": 1, "cards": rows}), encoding="utf-8")
        path = folder / "announced-land-entry.sqlite3"
        build_fixture_database([fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Mixed land entry", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def cast(self, session, card, target, *, x=None, offer=None):
        if offer is None:
            actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            offer = next(row for row in actions if row.get("card") == card.ref and row["action"] == "cast")
        response = {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"}
        if x is not None:
            response["x"] = x
        result = session.act("pilot:A", response)
        self.assertTrue(result.ok, result.summary)

    def test_one_private_mixed_selection_uses_locked_x_and_commits_together_after_prevented_damage(self):
        game = self.session(66344001)
        source = self.add(game.engine, _ANNOUNCED_ENTRY_TEST_SPELL, zone="hand")
        shield = self.add(game.engine, _ANNOUNCED_ENTRY_TEST_SHIELD, zone="hand")
        target = self.add(game.engine, "Generic Bound Body", seat="B")
        hand = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="hidden-land")
        grave = self.add(game.engine, _ANNOUNCED_ENTRY_TEST_FRONT_LAND, zone="graveyard")
        extra = self.add(game.engine, "Generic Bound Plains", zone="graveyard", ref="unselected-grave-land")
        hidden = self.add(game.engine, _ANNOUNCED_ENTRY_TEST_BACK_LAND, zone="hand", ref="back-only-land")
        foreign = self.add(game.engine, "Generic Bound Plains", seat="B", zone="hand", ref="foreign-hidden-land")
        other_grave = self.add(game.engine, "Generic Bound Plains", seat="B", zone="graveyard", ref="foreign-grave-land")
        offer = self.ready(game, shield, {"C": 2, "R": 1})
        self.checkpoint(game)
        self.cast(game, shield, target, offer=offer)
        self.assertIsNone(self.resolve(game))
        self.cast(game, source, target, x=2)
        self.assertEqual(2, game.state.stack[-1].x_value)
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(0, game.state.cards[target.object_id].marked_damage)
        self.assertEqual((0, 0), tuple(game.state.players["A"].mana_pool[color] for color in ("C", "R")))
        own = json.dumps(game.packet("pilot:A", full=True)["decision"])
        enemy = json.dumps(game.packet("pilot:B", full=True))
        self.assertIn(hand.ref, own)
        self.assertIn(grave.ref, own)
        self.assertIn(extra.ref, own)
        for excluded in (hidden.ref, other_grave.ref, foreign.ref):
            self.assertNotIn(excluded, own)
        self.assertNotIn(json.dumps(hand.ref), enemy)
        self.assertNotIn(json.dumps(hidden.ref), enemy)
        self.assertIn("effect.damage.prevented", enemy)
        before = authoritative_state_hash(game.state)
        for principal, selected in (("pilot:B", [hand.ref]), ("pilot:A", [hand.ref, grave.ref, extra.ref]),
                                    ("pilot:A", [hand.ref, hand.ref]), ("pilot:A", [other_grave.ref]),
                                    ("pilot:A", [hidden.ref])):
            self.assertFalse(game.act(principal, {"action_id": "choose", "cards": selected}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "cards": [grave.ref, hand.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        arrivals = [game.state.cards[card.object_id] for card in (hand, grave)]
        self.assertTrue(all(card.zone == "battlefield" and card.controller == "A" and card.tapped for card in arrivals))
        self.assertEqual(arrivals[0].zone_timestamp, arrivals[1].zone_timestamp)
        self.assertEqual("graveyard", game.state.cards[extra.object_id].zone)
        self.assertEqual("hand", game.state.cards[hidden.object_id].zone)
        self.replay(game, load=True)

    def test_no_followup_when_sole_target_is_lost_or_locked_x_is_zero(self):
        for x in (0, 2):
            with self.subTest(x=x):
                game = self.session(66344020 + x)
                source = self.add(game.engine, _ANNOUNCED_ENTRY_TEST_SPELL, zone="hand")
                land = self.add(game.engine, "Generic Bound Plains", zone="graveyard", ref="idle-land")
                target = self.add(game.engine, "Generic Bound Body", seat="B")
                bounce = self.add(game.engine, _ANNOUNCED_ENTRY_TEST_BOUNCE, zone="hand")
                offer = self.ready(game, source, {"C": x, "R": 1})
                self.checkpoint(game)
                self.cast(game, source, target, x=x, offer=offer)
                if x:
                    self.cast(game, bounce, target)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)



class PrivateHandCollectionCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, type_line="Sorcery"):
        card = replace(witnesses.record(text, type_line), name="Private Collection Witness")
        return compile_oracle_card(card, capability_registry=self.registry,
                                   capability_profile="commander_review")

    def test_private_collection_grammar_preserves_bounds_and_entry_policy(self):
        for text, maximum, tapped in (
            ("Put up to two creature cards from your hand onto the battlefield.", 2, False),
            ("You may put any number of land cards from your hand onto the battlefield tapped.", None, True),
            ("Put any number of permanent cards from your hand onto the battlefield.", None, False),
            ("Put up to two non-Saga permanent cards from your hand onto the battlefield.", 2, False),
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                effect, = node.effects
                self.assertEqual("put_cards_from_hand", effect["op"])
                self.assertEqual(maximum, effect["selection"]["maximum"])
                self.assertEqual(tapped, effect["selection"]["tapped"])
                self.assertEqual(text[node.span.start:node.span.end], node.text)

    def test_private_collection_unsupported_neighbors_remain_material(self):
        for text in (
            "Put two creature cards from your hand onto the battlefield.",
            "Put up to X creature cards from your hand onto the battlefield.",
            "Each player puts any number of creature cards from their hand onto the battlefield.",
            "Put any number of creature cards from your graveyard onto the battlefield.",
            "Put any number of creature cards from your hand onto the battlefield face down.",
            "Put up to two creature cards from your hand onto the battlefield attacking.",
            "Put any number of creature cards with total mana value 6 or less from your hand onto the battlefield.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", self.compile(text).status)

    def test_collection_codec_and_compiler_omission_fail_closed(self):
        from quorune.private_hand_entry_model import PrivateHandCollectionSpec, private_hand_collection_query
        source = PrivateHandCollectionSpec(private_hand_collection_query("creature"), maximum=2).to_dict()
        for change in ({"schema_version": True}, {"maximum": True}, {"maximum": 3},
                       {"tapped": 1}, {"extra": 0}, {"query": {}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                PrivateHandCollectionSpec.from_dict({**source, **change})
        text = "Put up to two creature cards from your hand onto the battlefield."
        self.assertEqual("exact", self.compile(text).status)
        with patch("quorune.compiler.hand_entry_collection_templates.private_hand_collection_template", return_value=None):
            self.assertNotEqual("exact", self.compile(text).status)

    def test_collection_dependencies_are_required(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.private_hand_entry_model import PRIVATE_HAND_COLLECTION_CAPABILITY
        text = "Put up to two creature cards from your hand onto the battlefield."
        self.assertEqual("exact", self.compile(text).status)
        for dependency in (PRIVATE_HAND_COLLECTION_CAPABILITY, "zone.change.destination_replacement",
                           "attachment.aura.typed_restriction"):
            raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
            row = next(row for row in raw["capabilities"] if row["id"] == dependency)
            row.update(status="blocked", blockers=["private collection dependency withdrawn"])
            registry = CapabilityRegistry(raw)
            # This negative fixture isolates dependency withdrawal from an unrelated unverified-index blocker.
            registry.mark_evidence_verified(self.registry.evidence_fingerprint)
            ir = compile_oracle_card(witnesses.record(text, "Sorcery"), capability_registry=registry,
                                     capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)

    def test_private_collection_contexts_keep_complete_bodies_and_nonmana_activation(self):
        body = "Put any number of creature cards from your hand onto the battlefield."
        for text, kind in (
            ("{3}, {T}: " + body, "Artifact"),
            ("Remove a divinity counter from this creature: " + body, "Creature — Spirit"),
            ("Exhaust — {10}{R}{G}: " + body + " (Activate each exhaust ability only once.)", "Creature — Pilot"),
            ("When this creature enters, " + body, "Creature — Dinosaur"),
            ("Choose one —\n• " + body + "\n• Draw a card.", "Sorcery"),
            ("Draw a card, then put any number of creature cards from your hand onto the battlefield.", "Sorcery"),
        ):
            with self.subTest(text=text):
                ir = self.compile(text, kind)
                self.assertEqual("exact", ir.status, ir.material_residuals)


    def test_committed_sacrifice_hand_entry_compiles_only_with_its_closed_roles_and_outcomes(self):
        from quorune.private_hand_entry_model import PrivateHandCollectionSpec
        from quorune.rules.any_number_sacrifice import (
            ANY_NUMBER_SACRIFICE_FIELD, COMMITTED_SACRIFICE_HAND_ENTRY_CAPABILITY,
        )

        ir = self.compile(COMMITTED_ENTRY_MODAL)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(COMMITTED_SACRIFICE_HAND_ENTRY_CAPABILITY, node.capability_dependencies)
        first, second = node.target_schema["modes"].values()
        self.assertEqual([], first["groups"])
        effect, = first["effects"]
        self.assertEqual((["$controller"], "sacrifice", 1),
                         (effect["players"], effect["then"], effect["count"]))
        self.assertEqual(["creature"], effect["predicate"]["types_all"])
        followup = effect[ANY_NUMBER_SACRIFICE_FIELD]["followup"]
        self.assertEqual("$controller", followup["player"])
        spec = PrivateHandCollectionSpec.from_dict(followup["selection"])
        self.assertTrue(spec.one_of_each)
        self.assertEqual([1, 2], [second["min"], second["max"]])
        self.assertEqual("you", second["owner_relation"])
        self.assertIn("planeswalker", second["types_any"])

        for changed in (
            COMMITTED_ENTRY_MODAL.replace("You sacrifice", "Target player sacrifices"),
            COMMITTED_ENTRY_MODAL.replace("If you do, draw a card, then", "Unless you do, draw a card, then"),
            COMMITTED_ENTRY_MODAL.replace("land card and/or a creature card", "land card and/or a land card"),
            COMMITTED_ENTRY_MODAL.replace("from your hand", "from another player's hand"),
            COMMITTED_ENTRY_MODAL + " Rewrite history.",
        ):
            with self.subTest(changed=changed):
                self.assertNotEqual("exact", self.compile(changed).status)
        with patch("quorune.compiler.resolution_effect_templates.committed_sacrifice_hand_entry_template",
                   return_value=None):
            self.assertNotEqual("exact", self.compile(COMMITTED_ENTRY_MODAL).status)



    def test_committed_sacrifice_hand_entry_withdrawal_fails_closed(self):
        from quorune.private_hand_entry_model import PRIVATE_HAND_TYPE_SLOTS_CAPABILITY
        from quorune.rules.any_number_sacrifice import COMMITTED_SACRIFICE_HAND_ENTRY_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry

        self.assertEqual("exact", self.compile(COMMITTED_ENTRY_MODAL).status)
        for dependency in (COMMITTED_SACRIFICE_HAND_ENTRY_CAPABILITY, PRIVATE_HAND_TYPE_SLOTS_CAPABILITY,
                           "choice.affected_player.fixed_sacrifice", "zone.draw.library_to_hand"):
            with self.subTest(dependency=dependency):
                raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
                row = next(row for row in raw["capabilities"] if row["id"] == dependency)
                row.update(status="blocked", blockers=["withdrawn for the private entry dependency witness"])
                registry = CapabilityRegistry(raw)
                registry.mark_evidence_verified(self.registry.evidence_fingerprint)
                ir = compile_oracle_card(witnesses.record(COMMITTED_ENTRY_MODAL, "Sorcery"),
                    capability_registry=registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)


class PrivateHandCollectionRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = witnesses.BoundEffectProgramRuntimeTests.session
    add = witnesses.BoundEffectProgramRuntimeTests.add
    ready = witnesses.BoundEffectProgramRuntimeTests.ready
    checkpoint = witnesses.BoundEffectProgramRuntimeTests.checkpoint
    resolve = witnesses.BoundEffectProgramRuntimeTests.resolve
    replay = witnesses.BoundEffectProgramRuntimeTests.replay

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        path = directory / "private-hand.sqlite3"
        synthetic = directory / "committed-entry-cards.json"
        records = (
            replace(witnesses.record(COMMITTED_ENTRY_MODAL, "Sorcery"),
                    name=COMMITTED_ENTRY_NAME, oracle_id="00000000-0000-4000-8000-000000663001"),
            replace(witnesses.record("", "Land Creature — Forest Plant"),
                    name=DUAL_ENTRY_NAME, oracle_id="00000000-0000-4000-8000-000000663002",
                    mana_cost="", mana_value=0, produced_mana=("G",), power="1", toughness="1"),
            replace(witnesses.record("Exile target card from a graveyard."),
                    name=GRAVEYARD_RESPONSE_NAME, oracle_id="00000000-0000-4000-8000-000000663003"),
        )
        synthetic.write_text(json.dumps({"schema_version": 1, "cards": [_card_payload(card) for card in records]}),
                             encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/private-hand-collection-cards.json", synthetic], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Private collection witness", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def cast(self, session, source, mana):
        action = self.ready(session, source, mana)
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        return self.resolve(session)

    def choose(self, session, refs):
        result = session.act("pilot:A", {"action_id": "choose", "cards": refs})
        self.assertTrue(result.ok, result.summary)
        return self.resolve(session)

    def settle(self, session):
        for _ in range(12):
            decision = self.resolve(session)
            if decision is None:
                return
            self.assertEqual("trigger.order", decision.kind)
            refs = [item.ref for batch in session.state.pending_trigger_batches for item in batch.items]
            principal, = session.pending_principals()
            result = session.act(principal, {"action_id": "order", "triggers": refs})
            self.assertTrue(result.ok, result.summary)
        self.fail("Collection consequences did not settle")

    def ghalta_batch(self, seed):
        session = self.session(seed)
        source = self.add(session.engine, "Ghalta, Stampede Tyrant", zone="hand")
        first = self.add(session.engine, "Generic Collection Watcher", zone="hand", ref="first-watcher")
        second = self.add(session.engine, "Generic Collection Watcher", zone="hand", ref="second-watcher")
        private = self.add(session.engine, "Generic Bound Body", seat="B", zone="hand", ref="opponent-private")
        nonmatching = self.add(session.engine, "Generic Bound Growth", zone="hand")
        initial_life = session.state.players["A"].life
        self.assertEqual("semantic.choice", self.cast(session, source, {"G": 8}).kind)
        own = str(session.packet("pilot:A", full=True)["decision"])
        self.assertIn(first.ref, own)
        self.assertNotIn(private.ref, own)
        self.assertNotIn(nonmatching.ref, own)
        self.assertNotIn(first.ref, str(session.packet("pilot:B", full=True)))
        before = authoritative_state_hash(session.state)
        for principal, refs in (("pilot:B", [first.ref]), ("pilot:A", [private.ref]),
                                ("pilot:A", [nonmatching.ref]), ("pilot:A", [first.ref, first.ref])):
            result = session.act(principal, {"action_id": "choose", "cards": refs})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        self.choose(session, [second.ref, first.ref])
        self.settle(session)
        for card in (first, second):
            self.assertEqual("battlefield", session.state.cards[card.object_id].zone)
            self.assertEqual("A", session.state.cards[card.object_id].controller)
        self.assertEqual(session.state.cards[first.object_id].zone_timestamp,
                         session.state.cards[second.object_id].zone_timestamp)
        self.assertEqual(initial_life + 2, session.state.players["A"].life)
        self.replay(session, load=True)
        return session

    def test_actual_ghalta_private_choice_enters_one_group_and_newcomers_see_each_other(self):
        self.ghalta_batch(291001)

    def test_atomic_entry_omission_mutant_is_killed_by_original_ghalta_actions(self):
        with patch("quorune.semantic_choices.simultaneous_movement.commit_simultaneous_movement", return_value=()):
            with self.assertRaises(AssertionError):
                self.ghalta_batch(291002)

    def test_bounded_selection_rejects_three_and_accepts_zero_without_leaking_hand(self):
        session = self.session(291003)
        source = self.add(session.engine, "Generic Collection Two", zone="hand")
        cards = [self.add(session.engine, "Generic Bound Body", zone="hand", ref=f"candidate-{i}") for i in range(3)]
        self.assertEqual("semantic.choice", self.cast(session, source, {"G": 1}).kind)
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:A", {"action_id": "choose", "cards": [card.ref for card in cards]})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.choose(session, [])
        self.assertTrue(all(session.state.cards[card.object_id].zone == "hand" for card in cards))
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.replay(session, load=True)

    def test_any_number_lands_enter_tapped_and_empty_matching_hand_auto_continues(self):
        for count in (0, 3):
            with self.subTest(count=count):
                session = self.session(291010 + count)
                # Remove the incidental opening lands so the count is the independent premise.
                for oid in tuple(session.state.players["A"].zones["hand"]):
                    session.engine.move_card(oid, "library", log=False)
                source = self.add(session.engine, "Generic Collection Lands", zone="hand")
                cards = [self.add(session.engine, "Generic Bound Plains", zone="hand", ref=f"land-{i}") for i in range(count)]
                decision = self.cast(session, source, {"G": 1})
                if count:
                    self.assertEqual("semantic.choice", decision.kind)
                    self.choose(session, [card.ref for card in cards])
                    self.assertTrue(all(session.state.cards[card.object_id].tapped for card in cards))
                    self.assertEqual(1, len({session.state.cards[card.object_id].zone_timestamp for card in cards}))
                else:
                    self.assertIsNone(decision)
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                self.replay(session, load=True)

    def test_permanent_batch_collects_aura_choices_before_any_member_moves(self):
        session = self.session(291020)
        source = self.add(session.engine, "Generic Collection All", zone="hand")
        body = self.add(session.engine, "Generic Bound Body", seat="B", ref="existing-body")
        entrant = self.add(session.engine, "Generic Bound Body", zone="hand", ref="entering-body")
        auras = [self.add(session.engine, "Generic Collection Aura", zone="hand", ref=f"entering-aura-{i}") for i in range(2)]
        self.assertEqual("semantic.choice", self.cast(session, source, {"G": 1}).kind)
        self.assertEqual("aura.entry", self.choose(session, [entrant.ref, *(aura.ref for aura in auras)]).kind)
        for index in range(2):
            self.assertEqual("hand", session.state.cards[entrant.object_id].zone)
            self.assertTrue(all(session.state.cards[aura.object_id].zone == "hand" for aura in auras))
            packet = str(session.packet("pilot:A", full=True)["decision"])
            self.assertNotIn(entrant.ref, packet)
            session = self.replay(session, load=True)
            result = session.act("pilot:A", {"action_id": "choose", "target": body.ref})
            self.assertTrue(result.ok, result.summary)
            self.resolve(session)
        self.assertEqual("battlefield", session.state.cards[entrant.object_id].zone)
        self.assertTrue(all(session.state.cards[aura.object_id].attached_to == body.object_id for aura in auras))
        self.assertEqual(4, session.engine._numeric_stat(body.object_id, "power"))
        self.replay(session, load=True)

    def test_simultaneously_entering_scales_does_not_replace_other_entrants_counters(self):
        for existing, expected in ((False, 1), (True, 2)):
            with self.subTest(existing=existing):
                session = self.session(291030 + existing)
                source = self.add(session.engine, "Generic Collection All", zone="hand")
                scales = self.add(session.engine, "Hardened Scales", zone="battlefield" if existing else "hand")
                entrant = self.add(session.engine, "Generic Collection Counter", zone="hand")
                self.cast(session, source, {"G": 1})
                self.choose(session, [entrant.ref] if existing else [scales.ref, entrant.ref])
                self.assertEqual(expected, session.state.cards[entrant.object_id].counters.get("+1/+1", 0))
                self.replay(session, load=True)

    def test_actual_myojin_cast_from_hand_pays_divinity_counter_for_one_collection(self):
        session = self.session(291040)
        source = self.add(session.engine, "Myojin of Life's Web", zone="hand")
        entrant = self.add(session.engine, "Generic Bound Body", zone="hand")
        self.cast(session, source, {"G": 9})
        self.assertEqual(1, session.state.cards[source.object_id].counters.get("divinity", 0))
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
        result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, session.state.cards[source.object_id].counters.get("divinity", 0))
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, [entrant.ref])
        self.assertEqual("battlefield", session.state.cards[entrant.object_id].zone)
        self.replay(session, load=True)

    def test_actual_redshift_exhaust_is_nonmana_and_keeps_once_per_incarnation_limit(self):
        session = self.session(291041)
        source = self.add(session.engine, "Redshift, Rocketeer Chief")
        entrant = self.add(session.engine, "Generic Bound Body", zone="hand")
        self.ready(session, source, {"C": 10, "R": 1, "G": 1})
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"] == "activate:" + source.ref + ":ab3")
        self.checkpoint(session)
        result = session.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("hand", session.state.cards[entrant.object_id].zone)
        self.assertTrue(session.state.stack)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, [entrant.ref])
        self.assertEqual("battlefield", session.state.cards[entrant.object_id].zone)
        self.replay(session, load=True)
        session.engine.state.players["A"].mana_pool.update({"C": 10, "R": 1, "G": 1})
        session.engine.pump()
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"] == action["id"] for row in actions))
        # The availability check uses an unrecorded mana setup; checkpoint before its own save/load.
        self.checkpoint(session)
        self.replay(session, load=True)

    def test_private_entry_group_waits_for_copy_replacement_and_replays_before_commit(self):
        session = self.session(291050)
        source = self.add(session.engine, "Generic Collection All", zone="hand")
        existing = self.add(session.engine, "Generic Bound Body", seat="B", ref="existing-copy-body")
        clone = self.add(session.engine, "Clone", zone="hand")
        entrant = self.add(session.engine, "Generic Collection Counter", zone="hand")
        self.cast(session, source, {"G": 1})
        self.assertEqual("replacement.order", self.choose(session, [clone.ref, entrant.ref]).kind)
        self.assertTrue(all(session.state.cards[card.object_id].zone == "hand" for card in (clone, entrant)))
        session = self.replay(session, load=True)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertFalse(any(entrant.ref in option["id"] for option in options))
        selected = next(option["id"] for option in options
                        if existing.ref in option["id"] and not option["id"].startswith("decline:"))
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", {"action_id": "choose", "replacement": selected}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", {"action_id": "choose", "replacement": selected})
        self.assertTrue(result.ok, result.summary)
        self.resolve(session)
        self.assertTrue(all(session.state.cards[card.object_id].zone == "battlefield" for card in (clone, entrant)))
        self.assertEqual(1, session.state.cards[entrant.object_id].counters.get("+1/+1", 0))
        self.assertEqual(session.engine._numeric_stat(existing.object_id, "power"),
                         session.engine._numeric_stat(clone.object_id, "power"))
        self.replay(session, load=True)

    def test_aura_without_existing_enchantable_object_stays_in_hand_while_group_enters(self):
        session = self.session(291051)
        source = self.add(session.engine, "Generic Collection All", zone="hand")
        aura = self.add(session.engine, "Generic Collection Aura", zone="hand")
        entrant = self.add(session.engine, "Generic Bound Body", zone="hand")
        self.cast(session, source, {"G": 1})
        self.assertIsNone(self.choose(session, [aura.ref, entrant.ref]))
        self.assertEqual("hand", session.state.cards[aura.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[entrant.object_id].zone)
        self.replay(session, load=True)

    def modal_command(self, session, source, mode, targets=()):
        action = self.ready(session, source, {"G": 1})
        return {"action_id": action["id"], "modes": [mode], "targets": list(targets), "pay": "auto"}

    def test_committed_sacrifice_mode_draws_before_distinct_private_slots_and_replays(self):
        session = self.session(663001)
        engine = session.engine
        source = self.add(engine, COMMITTED_ENTRY_NAME, zone="hand", ref="closed-modal-entry")
        victim = self.add(engine, "Generic Bound Body", ref="eligible-committed-sacrifice")
        foreign = self.add(engine, "Generic Bound Body", seat="B", ref="foreign-committed-sacrifice")
        first = self.add(engine, "Generic Bound Body", zone="hand", ref="private-creature-one")
        extra = self.add(engine, "Generic Bound Body", zone="hand", ref="private-creature-two")
        land = self.add(engine, "Generic Bound Plains", zone="hand", ref="private-ordinary-land")
        other_hand = self.add(engine, "Generic Bound Body", seat="B", zone="hand", ref="foreign-private-creature")
        nonpermanent = self.add(engine, "Generic Bound Growth", zone="hand", ref="private-nonpermanent")
        drawn = self.add(engine, DUAL_ENTRY_NAME, zone="library", ref="private-drawn-dual-card")
        player = session.state.players["A"]
        self.assertEqual(drawn.object_id, player.zones["library"][-1])
        player.land_plays_remaining = 0
        command = self.modal_command(session, source, "mode_1")
        self.checkpoint(session)

        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {**command, "targets": [foreign.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertTrue(session.act("pilot:A", command).ok)
        self.assertEqual("choice.apnap", self.resolve(session).kind)
        self.assertEqual("library", session.state.cards[drawn.object_id].zone)
        before = authoritative_state_hash(session.state)
        for actor, refs in (("A", []), ("A", [foreign.ref]), ("B", [victim.ref])):
            self.assertFalse(session.act(f"pilot:{actor}", {"action_id": "choose", "cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))

        session = self.replay(session, load=True)
        accepted = session.act("pilot:A", {"action_id": "choose", "cards": [victim.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual("graveyard", session.state.cards[victim.object_id].zone)
        self.assertEqual("hand", session.state.cards[drawn.object_id].zone)
        projected = session.packet("pilot:A", full=True)["decision"]["ctx"]
        candidates = {row["id"] for row in projected["objects"]}
        self.assertTrue({first.ref, extra.ref, land.ref, drawn.ref} <= candidates)
        self.assertFalse({other_hand.ref, nonpermanent.ref} & candidates)
        self.assertIn("subset_maxima", json.dumps(projected))
        opponent_packet = json.dumps(session.packet("pilot:B", full=True))
        for private in (first, extra, land, drawn):
            self.assertNotIn(private.ref, opponent_packet)

        before = authoritative_state_hash(session.state)
        for actor, refs in (
            ("A", [first.ref, extra.ref]),
            ("A", [drawn.ref, drawn.ref]),
            ("A", [first.ref, drawn.ref, land.ref]),
            ("A", [other_hand.ref]),
            ("A", [nonpermanent.ref]),
            ("B", [first.ref]),
        ):
            self.assertFalse(session.act(f"pilot:{actor}", {"action_id": "choose", "cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))

        declined = self.replay(session, load=True)
        self.assertIsNone(self.choose(declined, []))
        self.assertTrue(all(declined.state.cards[card.object_id].zone == "hand" for card in (drawn, first)))
        self.assertEqual("graveyard", declined.state.cards[victim.object_id].zone)
        self.replay(declined, load=True)

        self.assertIsNone(self.choose(session, [drawn.ref, first.ref]))
        entries = [session.state.cards[card.object_id] for card in (drawn, first)]
        self.assertTrue(all((card.zone, card.controller) == ("battlefield", "A") for card in entries))
        self.assertEqual(entries[0].zone_timestamp, entries[1].zone_timestamp)
        self.assertEqual("battlefield", session.state.cards[foreign.object_id].zone)
        self.assertEqual("hand", session.state.cards[land.object_id].zone)
        self.assertEqual(0, session.state.players["A"].land_plays_remaining)
        self.replay(session, load=True)

    def test_missing_sacrifice_skips_private_draw_and_entry(self):
        session = self.session(663002)
        source = self.add(session.engine, COMMITTED_ENTRY_NAME, zone="hand", ref="empty-commit-mode")
        opponent = self.add(session.engine, "Generic Bound Body", seat="B", ref="only-creature")
        card_to_enter = self.add(session.engine, "Generic Bound Body", zone="hand", ref="untouched-private-card")
        command = self.modal_command(session, source, "mode_1")
        hand_count = len(session.state.players["A"].zones["hand"])
        library = tuple(session.state.players["A"].zones["library"])
        self.checkpoint(session)
        accepted = session.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[opponent.object_id].zone)
        self.assertEqual("hand", session.state.cards[card_to_enter.object_id].zone)
        self.assertEqual(hand_count - 1, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(library, tuple(session.state.players["A"].zones["library"]))
        self.replay(session, load=True)

    def test_return_mode_keeps_owned_permanent_bounds_and_each_legal_survivor(self):
        session = self.session(663003)
        source = self.add(session.engine, COMMITTED_ENTRY_NAME, zone="hand", ref="closed-modal-return")
        first = self.add(session.engine, "Generic Bound Body", zone="graveyard", ref="return-survivor")
        lost = self.add(session.engine, "Generic Bound Plains", zone="graveyard", ref="lost-return-target")
        nonpermanent = self.add(session.engine, "Generic Bound Growth", zone="graveyard", ref="not-permanent")
        foreign = self.add(session.engine, "Generic Bound Body", seat="B", zone="graveyard", ref="foreign-grave-card")
        own_creature = self.add(session.engine, "Generic Bound Body", ref="no-branch-sacrifice")
        response = self.add(session.engine, GRAVEYARD_RESPONSE_NAME, seat="B", zone="hand", ref="remove-one-return-target")
        session.state.players["B"].mana_pool["G"] = 1
        command = self.modal_command(session, source, "mode_2", (first.ref, lost.ref))
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        for invalid_modes in ([], ["mode_3"], ["mode_1", "mode_2"]):
            self.assertFalse(session.act("pilot:A", {**command, "modes": invalid_modes}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        for invalid_targets in ([], [first.ref, first.ref], [foreign.ref], [nonpermanent.ref],
                                [first.ref, lost.ref, foreign.ref]):
            self.assertFalse(session.act("pilot:A", {**command, "targets": invalid_targets}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)

        for _ in range(4):
            if session.state.priority_player == "B":
                break
            passed = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(passed.ok, passed.summary)
        self.assertEqual("B", session.state.priority_player)
        accepted = session.act("pilot:B", {
            "action_id": f"cast:{response.ref}", "targets": [lost.ref], "pay": "auto",
        })
        self.assertTrue(accepted.ok, accepted.summary)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[first.object_id].zone)
        self.assertEqual("exile", session.state.cards[lost.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[foreign.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[own_creature.object_id].zone)
        self.replay(session, load=True)

if __name__ == "__main__":
    unittest.main()
