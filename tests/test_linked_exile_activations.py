"""Native witnesses for linked public exile and current Food activations."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.card_programs.adapters import compile_card_program
from quorune.card_programs.binding import bind_card_program_runtime, bind_semantic_program_runtime
from quorune.linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION
from quorune.linked_exile_activation_model import LINKED_ACTIVATION_BINDING, LINKED_EXILE_ACTIVATION_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import (
    DEFAULT_CAPABILITY_EVIDENCE, _capability_validation_snapshot, capability_evidence_fingerprint,
    validate_capability_evidence_index,
)
from quorune.rules.evidence_storage import read_evidence_document
from quorune.session import CommanderSession
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database
from fixture_db_support import attach_fixture_db_deck


class LinkedExileActivationTests(InheritedNativeFixture, unittest.TestCase):
    source = "Hazel's Brewmaster"
    sprite = "Argothian Sprite"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "linked-exile-activations.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        if frozen_db := os.environ.get("QUORUNE_LINKED_ACTIVATION_WITNESS_DB"):
            path = Path(frozen_db)
        else:
            build_fixture_database(
                [fixtures / name for name in (
                    "bound-effect-program-cards.json",
                    "linked-exile-activation-cards.json",
                    "source-attack-alone-cards.json",
                    "activated-self-transform-cards.json",
                    "activation-result-views-cards.json",
                    "devour-cards.json",
                    "attacking-card-entry-cards.json",
                    "static-mana-spending-cards.json",
                )],
                path,
            )
        attach_fixture_db_deck(
            cls,
            path,
            'Linked exile activation witness',
            commander='Isamaru, Hound of Konda',
            land='Plains',
        )

    def _board(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, self.source, zone="hand", ref="LINK-ACTIVATION-SOURCE")
        sprite = self.add(game.engine, self.sprite, seat="C", zone="graveyard", ref="LINK-COUNTER-DONOR")
        elf = self.add(game.engine, "Llanowar Elves", seat="D", zone="graveyard", ref="LINK-MANA-DONOR")
        foreign = self.add(game.engine, self.sprite, seat="D", zone="exile", ref="LINK-UNRELATED-EXILE")
        private = self.add(game.engine, "Fervor", seat="D", zone="hand", ref="LINK-HIDDEN-WITNESS")
        a_food = self.add(game.engine, "Gingerbrute", ref="LINK-FOOD-A")
        b_food = self.add(game.engine, "Gingerbrute", seat="B", ref="LINK-FOOD-B")
        nonfood = self.add(game.engine, "Grizzly Bears", ref="LINK-OTHER-A")
        a_food.acquired_control_turn_count = b_food.acquired_control_turn_count = -1
        self.add(game.engine, "Fervor")
        for seat, names in (
            ("A", ("Thran Dynamo", "Thran Dynamo", "Forest", "Swamp")),
            ("B", ("Mountain", "Mountain", "Island", "Swamp")),
            ("C", ("Island",)),
        ):
            for index, name in enumerate(names):
                self.add(game.engine, name, seat=seat, ref=f"LINK-LAND-{seat}-{index}")
        theft = self.add(game.engine, "Act of Treason", seat="B", zone="hand", ref="LINK-CONTROL")
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand", ref="LINK-BOUNCE")
        cremate = self.add(game.engine, "Cremate", seat="B", zone="hand", ref="LINK-EXILE-REPLY")
        for required in (source, sprite, elf, a_food, theft, bounce, cremate):
            self.assert_closed(game, required)
        moves = ZoneTransitionOwner(game.engine)
        for player in game.state.players.values():
            for object_id in player.zones["hand"][:-5]:
                moves.move_card(object_id, "library")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "B": 1})
        return game, source, sprite, elf, foreign, private, a_food, b_food, nonfood, theft, bounce, cremate

    def _begin(self, game, source):
        self.cast(game, "A", source)
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))

    def _food_tokens(self, game, seat):
        return [card for card in game.state.cards.values()
                if card.zone == "battlefield" and card.controller == seat and card.is_token
                and "food" in game.engine._effective_type_parts(card)[1]]

    def _grants(self, game, recipient):
        live = game.state.cards[recipient.object_id]
        return [ability for ability in game.engine._activated_abilities(live)
                if ability.ability_id.startswith("linked-exile:")]

    def _counter_grant(self, game, food):
        matches = [ability for ability in self._grants(game, food) if ability.cost_text == "{7}"]
        self.assertEqual(1, len(matches), matches)
        return matches[0]

    def _offer(self, game, seat, food, grant):
        self.priority(game, seat)
        action_id = f"activate:{food.ref}:{grant.ability_id}"
        actions = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(action for action in actions if action["id"] == action_id)

    def _activate(self, game, seat, food, grant, *, payment="auto"):
        action = self._offer(game, seat, food, grant)
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": action["id"], "pay": payment})
        return action

    def _record(self, game, label):
        folder = os.environ.get("QUORUNE_FOCUSED_RECORD_DIR")
        if not folder:
            self.replay(game, load=True)
            return
        path = Path(folder) / f"{label}-{game.state.game_id}"
        game.save(path, include_review=False)
        report = replay_record(path, self.db)
        self.assertTrue(report["ok"], report)
        self.assertEqual(len(game.commands), report["commands"])
        expected = authoritative_state_hash(game.state)
        self.assertEqual(expected, report["final_state_hash"])
        restored = CommanderSession.load(self.db, path)
        self.assertEqual(expected, authoritative_state_hash(restored.state))
        (path / "focused-replay.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    @_capability_validation_snapshot()
    def test_original_cast_attack_link_lifecycle_and_replay(self):
        (game, source, sprite, elf, foreign, private, a_food,
         b_food, nonfood, theft, bounce, _) = self._board(486_150_001)
        self._begin(game, source)
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [foreign.ref]}).ok)
        self.assertFalse(game.act("pilot:C", {"action_id": "choose", "targets": [sprite.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [sprite.ref])
        self.assertIsNone(self.resolve(game))
        original = game.state.cards[source.object_id].logical_object_id
        exiled = game.state.cards[sprite.object_id]
        self.assertEqual("exile", exiled.zone)
        link, = exiled.annotations[LINKED_ABILITY_EXILE_ANNOTATION]
        self.assertEqual(original, link["source"]["logical_object_id"])
        self.assertEqual(exiled.logical_object_id, link["exiled"]["logical_object_id"])
        token, = self._food_tokens(game, "A")
        counter_ability = self._counter_grant(game, a_food)
        self.assertEqual(counter_ability.ability_id, self._counter_grant(game, token).ability_id)
        self.assertFalse(self._grants(game, b_food))
        self.assertFalse(self._grants(game, nonfood))
        self.assertIn("menace", game.engine._combat_keywords(game.state.cards[source.object_id]))

        self.attack(game, [(source, "D")])
        self.target(game, "A", [elf.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, len(self._food_tokens(game, "A")))
        mana_ability, = [ability for ability in self._grants(game, token) if ability.mana_ability]
        self.assertTrue(mana_ability.tap_source)
        self._activate(game, "A", token, mana_ability)
        self.assertTrue(game.state.cards[token.object_id].tapped)
        self.assertEqual(1, game.state.players["A"].mana_pool["G"])

        self.until(game, lambda session: session.state.active_player == "B"
                   and session.state.phase == "precombat_main" and session.state.priority_player == "B")
        self.cast(game, "B", theft, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertFalse(self._grants(game, a_food))
        self._counter_grant(game, b_food)

        # Unstack the temporary control effect through the ordinary turn transition.
        self.until(game, lambda session: session.state.active_player == "C"
                   and session.state.phase == "precombat_main" and session.state.priority_player == "C")
        self.assertEqual("A", game.state.cards[source.object_id].controller)
        self.assertFalse(self._grants(game, b_food))
        action = self._offer(game, "A", a_food, counter_ability)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action["id"], "pay": {"G": 1}}).ok)
        self.assertFalse(game.act("pilot:B", {"action_id": action["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._activate(game, "A", a_food, counter_ability)
        self.cast(game, "C", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertFalse(self._grants(game, a_food))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[a_food.object_id].counters["+1/+1"])
        self.assertEqual("exile", game.state.cards[sprite.object_id].zone)
        self.assertEqual("exile", game.state.cards[elf.object_id].zone)
        self.assertNotIn(LINKED_ABILITY_EXILE_ANNOTATION, game.state.cards[foreign.object_id].annotations)
        self._record(game, "cast-attack-control-and-resolution")

    @_capability_validation_snapshot()
    def test_invalid_target_stops_the_food_and_zero_target_still_creates_it(self):
        for index, mode in enumerate(("zero", "stale", "noncreature")):
            with self.subTest(mode=mode):
                (game, source, sprite, _, _, _, a_food, _, _, _, _, cremate) = self._board(486_150_002 + index)
                donor = sprite
                if mode == "noncreature":
                    donor = self.add(game.engine, "Thran Dynamo", seat="C", zone="graveyard", ref="LINK-NONCREATURE")
                    self.checkpoint(game)
                self._begin(game, source)
                self.target(game, "A", [] if mode == "zero" else [donor.ref])
                if mode == "stale":
                    self.cast(game, "B", cremate, [donor.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(0 if mode == "stale" else 1, len(self._food_tokens(game, "A")))
                self.assertFalse(self._grants(game, a_food))
                current = game.state.cards[donor.object_id]
                self.assertEqual("graveyard" if mode == "zero" else "exile", current.zone)
                self.assertEqual(mode == "noncreature", LINKED_ABILITY_EXILE_ANNOTATION in current.annotations)
                self._record(game, {"zero": "zero-target", "stale": "selected-target-lost",
                                    "noncreature": "noncreature-link-without-grant"}[mode])


    @_capability_validation_snapshot()
    def test_donor_reexile_and_source_reentry_do_not_reuse_links(self):
        (game, source, sprite, _, _, _, a_food, _, _, _, bounce, cremate) = self._board(486_150_006)
        pull = self.add(game.engine, "Pull from Eternity", seat="C", zone="hand", ref="LINK-PULL")
        self.add(game.engine, "Plains", seat="C", ref="LINK-WHITE")
        self.assert_closed(game, pull)
        self.checkpoint(game)
        self._begin(game, source)
        self.target(game, "A", [sprite.ref])
        self.assertIsNone(self.resolve(game))
        grant = self._counter_grant(game, a_food)
        original_source = game.state.cards[source.object_id].logical_object_id
        original_exile = game.state.cards[sprite.object_id].logical_object_id
        stale_action = self._offer(game, "A", a_food, grant)["id"]

        self.cast(game, "C", pull, [sprite.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[sprite.object_id].zone)
        self.assertFalse(self._grants(game, a_food))
        self.cast(game, "B", cremate, [sprite.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[sprite.object_id].zone)
        self.assertNotEqual(original_exile, game.state.cards[sprite.object_id].logical_object_id)
        self.assertFalse(self._grants(game, a_food))
        self.priority(game, "A")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": stale_action, "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        self.cast(game, "C", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("A", "precombat_main"), (game.state.active_player, game.state.phase))
        self._begin(game, source)
        self.target(game, "A", [])
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(original_source, game.state.cards[source.object_id].logical_object_id)
        self.assertFalse(self._grants(game, a_food))
        self._record(game, "exile-incarnation-and-source-reentry")

    @_capability_validation_snapshot()
    def test_bound_donor_departure_keeps_paid_recipient_source_and_replays(self):
        (game, source, sprite, _, _, _, food, _, _, _, _, _) = self._board(486_150_008)
        pull = self.add(game.engine, "Pull from Eternity", seat="C", zone="hand", ref="ACTIVE-DONOR-PULL")
        self.add(game.engine, "Plains", seat="C", ref="ACTIVE-DONOR-PULL-PRICE")
        self.assert_closed(game, pull)
        self.checkpoint(game)
        self._begin(game, source)
        self.target(game, "A", [sprite.ref])
        self.assertIsNone(self.resolve(game))

        donor = game.state.cards[sprite.object_id]
        original, = [ability for ability in game.engine._activated_abilities(donor) if ability.cost_text == "{7}"]
        link, = donor.annotations[LINKED_ABILITY_EXILE_ANNOTATION]
        identity = ":".join((link["source"]["logical_object_id"], link["ability_pair"],
                             link["exiled"]["logical_object_id"], original.ability_id))
        historical_id = f"linked-exile:{sha256(identity.encode('utf-8')).hexdigest()[:24]}:{original.ability_id}"
        grant = self._counter_grant(game, food)
        self.assertEqual(historical_id, grant.ability_id)
        donor_key = game.engine._semantic_key_for_ability(donor, original)
        action = self._activate(game, "A", food, grant)
        pending = game.state.stack[-1]
        self.assertEqual((food.object_id, donor_key), (pending.source_object_id, pending.semantic_key))
        activation = next(event for event in reversed(game.state.events)
                          if event.code == "stack.activate" and event.details.get("stack") == pending.ref)
        self.assertEqual(food.ref, activation.details["source"])
        self.assertEqual(7, sum(activation.details["payment"].values()))

        self.cast(game, "C", pull, [sprite.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[sprite.object_id].zone)
        self.assertFalse(self._grants(game, food))
        self.assertEqual(pending.ref, game.state.stack[-1].ref)
        self.priority(game, "A")
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": action["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(2, game.state.cards[food.object_id].counters.get("+1/+1"))
        self.assertEqual(0, game.state.cards[sprite.object_id].counters.get("+1/+1", 0))
        self._record(game, "paid-recipient-after-donor-departure")

    @_capability_validation_snapshot()
    def test_departed_source_still_exiles_but_new_entry_cannot_read_its_link(self):
        (game, source, sprite, _, _, _, a_food, _, _, _, bounce, _) = self._board(486_150_007)
        self._begin(game, source)
        self.target(game, "A", [sprite.ref])
        old_source = game.state.cards[source.object_id].logical_object_id
        self.cast(game, "C", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual(1, len(self._food_tokens(game, "A")))
        self.assertFalse(self._grants(game, a_food))
        exiled = game.state.cards[sprite.object_id]
        self.assertEqual("exile", exiled.zone)
        link, = exiled.annotations[LINKED_ABILITY_EXILE_ANNOTATION]
        self.assertEqual(old_source, link["source"]["logical_object_id"])

        self.assertEqual(("A", "precombat_main"), (game.state.active_player, game.state.phase))
        self._begin(game, source)
        self.target(game, "A", [])
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(old_source, game.state.cards[source.object_id].logical_object_id)
        self.assertFalse(self._grants(game, a_food))
        self._record(game, "early-source-departure-and-reentry")

    @_capability_validation_snapshot()
    def test_missing_link_authority_and_wrong_pair_leave_original_unresolved(self):
        record = self.db.by_oracle_id("e8180024-1979-4677-9a0d-e08d4b7c825a")
        self.assertEqual(self.source, record.name)
        profile = "commander_review"
        program = compile_card_program(self.db, record, capability_registry=self.registry,
                                       capability_profile=profile, trust_level="trusted")
        bound = bind_card_program_runtime(program, capability_registry=self.registry, profile=profile)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == "zone.exile.linked_ability_pair").update(
            status="blocked", blockers=["test withdrawal"],
        )
        blocked = CapabilityRegistry(raw)
        index = read_evidence_document(DEFAULT_CAPABILITY_EVIDENCE)
        index["registry_fingerprint"] = blocked.fingerprint
        index["fingerprint"] = capability_evidence_fingerprint(index)
        blocked.mark_evidence_verified(validate_capability_evidence_index(index, registry=blocked))
        unrelated = self.db.lookup("Llanowar Elves", fuzzy=False)
        self.assertEqual("exact", compile_oracle_card(
            unrelated, capability_registry=blocked, capability_profile=profile,
        ).status)
        self.assertFalse(blocked.closure((LINKED_EXILE_ACTIVATION_CAPABILITY,), profile=profile).trusted)
        result = compile_oracle_card(record, capability_registry=blocked, capability_profile=profile)
        self.assertEqual(1, len(result.material_residuals))
        self.assertIn("Foods you control", result.material_residuals[0].text)
        trigger, = [ability for ability in program.abilities if ability.event == "permanent.enter"]
        wrong = replace(trigger, effects=({**trigger.effects[0], LINKED_ACTIVATION_BINDING: "malformed"},
                                          trigger.effects[1]))
        checks = bind_semantic_program_runtime(wrong, capability_registry=self.registry, profile=profile)
        self.assertFalse(checks["strict"], checks)

    @_capability_validation_snapshot()
    def test_actual_exile_link_omission_mutation_is_killed(self):
        for omit in (False, True):
            with self.subTest(omit_receipt=omit):
                game, source, sprite, _, _, _, food, *_ = self._board(486_150_004 + omit)
                self._begin(game, source)
                self.target(game, "A", [sprite.ref])

                def resolve_and_check_grant():
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("exile", game.state.cards[sprite.object_id].zone)
                    self.assertEqual(1, len(self._food_tokens(game, "A")))
                    self.assertTrue(self._grants(game, food), "linked activation was not offered on the recipient")

                if omit:
                    with patch("quorune.linked_ability_exile_state.record_linked_ability_exile", return_value=()):
                        with self.assertRaisesRegex(AssertionError, "linked activation was not offered"):
                            resolve_and_check_grant()
                else:
                    resolve_and_check_grant()


SELF_LINK_ARCHIVIST = "Cistern Archivist"
SELF_LINK_WARDEN = "Lantern Warden"
SELF_LINK_DONOR = "Sprocket Crawler"
SELF_LINK_BODY = "Tin Surveyor"
SELF_LINK_BOUNCE = "Fold the Diagram"
SELF_LINK_COPY = "Refinish the Pattern"


def _self_link_fixture_cards():
    def card(index, name, mana, body, *, creature=True):
        return {
            "oracle_id": f"00000000-0000-4000-8000-{0x700 + index:012x}",
            "name": name,
            "mana_cost": mana,
            "cmc": 1 if mana else 0,
            "type_line": "Creature \u2014 Construct" if creature else "Instant",
            "oracle_text": body,
            "power": "1" if creature else None,
            "toughness": "4" if creature else None,
            "colors": ["U"] if mana else [],
            "color_identity": ["U"] if mana else [],
            "layout": "normal",
            "released_at": "2026-01-01",
            "legalities": {"commander": "legal"},
        }

    return [
        card(0, SELF_LINK_ARCHIVIST, "{U}",
             "{1}{U}: Exile target creature card from your graveyard and put a +1/+1 counter on this creature.\n"
             "This creature has all activated abilities of all creature cards exiled with it."),
        card(1, SELF_LINK_WARDEN, "{U}",
             "{2}{U}: Exile target creature and put a +1/+1 counter on this creature.\n"
             "This creature has all activated abilities of all creature cards exiled with it."),
        card(2, SELF_LINK_DONOR, "", "{2}: Put a +1/+1 counter on this creature."),
        card(3, SELF_LINK_BODY, "", ""),
        card(4, SELF_LINK_BOUNCE, "{U}", "Return target creature to its owner's hand.", creature=False),
        card(5, SELF_LINK_COPY, "{U}",
             "Target artifact or creature becomes a copy of another target artifact or creature.", creature=False),
    ]


class LinkedSelfExileActivationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_text(encoding="utf-8"))
        fixture = folder / "original-linked-self-fixtures.json"
        fixture.write_text(json.dumps({**base, "cards": [*base["cards"][:2], *_self_link_fixture_cards()], "rulings": []}),
                           encoding="utf-8")
        path = folder / "original-linked-self.sqlite3"
        build_fixture_database([fixture], path)
        attach_fixture_db_deck(cls, path, 'Original linked source witnesses')

    def _grants(self, game, source):
        card = game.state.cards[source.object_id]
        return tuple(ability for ability in game.engine._activated_abilities(card)
                     if ability.ability_id.startswith("linked-exile:"))

    def _activate(self, game, source, target=None, *, grant=False):
        card = game.state.cards[source.object_id]
        actor = card.controller
        self.priority(game, actor)
        choices = game.packet(f"pilot:{actor}", full=True)["decision"]["ctx"]["legal"]["actions"]
        prefix = f"activate:{card.ref}:"
        offered, = [row for row in choices if row["id"].startswith(prefix)
                    and row["id"].removeprefix(prefix).startswith("linked-exile:") is grant]
        command = {"action_id": offered["id"], "pay": "auto"}
        if target is not None:
            command["targets"] = [game.state.cards[target.object_id].ref]
        result = scenario.accepted_action(self, game.act, f"pilot:{actor}", command)
        return game.state.stack[-1]

    def _board(self, seed, name, zone):
        game = self.session(seed)
        source = self.add(game.engine, name, ref="original-link-source")
        target = self.add(game.engine, SELF_LINK_DONOR, ref="actual-donor",
                          seat="A" if zone == "graveyard" else "C", zone=zone)
        other = self.add(game.engine, name, ref="other-link-source")
        unlinked = self.add(game.engine, SELF_LINK_DONOR, ref="unlinked-donor", seat="D", zone="exile")
        for chosen in (source, target, other):
            self.assert_closed(game, chosen)
        scenario.prepare_checkpoint(self, game, mana={"C": 20, "U": 15})
        return game, source, target, other, unlinked

    def test_self_linked_compiler_seals_the_two_activations_and_without_authority_stays_partial(self):
        from quorune.linked_exile_activation_model import (
            LINKED_SELF_ACTIVATION_CAPABILITY, LINKED_SELF_ACTIVATION_FIELD,
            LINKED_SELF_ACTIVATION_HANDLER, self_descriptor_binding,
        )
        from quorune.rules.linked_exile_activations import self_linked_activation_scope

        original = load_default_capability_registry()
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for row in raw["capabilities"]:
            if row["id"] == LINKED_SELF_ACTIVATION_CAPABILITY:
                row.update(status="blocked", blockers=["original self-link authority withdrawn"])
        withdrawn = CapabilityRegistry(raw)
        withdrawn.mark_evidence_verified(original.evidence_fingerprint)
        for name in (SELF_LINK_ARCHIVIST, SELF_LINK_WARDEN):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                complete = compile_oracle_card(record, capability_registry=original, capability_profile="commander_review")
                self.assertEqual("exact", complete.status, complete.material_residuals)
                activation, grant = complete.faces[0].nodes
                binding = activation.effects[0][LINKED_SELF_ACTIVATION_FIELD]
                self.assertEqual(LINKED_SELF_ACTIVATION_HANDLER, grant.handlers[0]["handler_id"])
                self.assertEqual(binding, self_descriptor_binding(grant.handlers[0]))
                self.assertTrue(self_linked_activation_scope(activation, marked=True))
                for changes in (
                    {"target_schema": {**activation.target_schema, "count": True}},
                    {"effects": (activation.effects[0], {**activation.effects[1], "amount": True})},
                    {"event": "permanent.enter"},
                    {"cost": {**activation.cost, "tap_source": True}},
                ):
                    self.assertIsNone(self_linked_activation_scope(replace(activation, **changes), marked=True))
                partial = compile_oracle_card(record, capability_registry=withdrawn, capability_profile="commander_review")
                self.assertEqual("partial", partial.status)
                self.assertEqual(1, len(partial.material_residuals))
                self.assertTrue(partial.faces[0].nodes[0].exact)

    def test_self_linked_activations_record_only_committed_exile_and_grant_only_to_source(self):
        from quorune.linked_exile_activation_model import LINKED_SELF_ACTIVATION_RECEIPT, read_self_activation_receipt

        cases = ((SELF_LINK_ARCHIVIST, "graveyard"), (SELF_LINK_WARDEN, "battlefield"))
        for seed, (name, zone) in enumerate(cases, 88210):
            with self.subTest(zone=zone):
                game, source, target, other, unlinked = self._board(seed, name, zone)
                item = self._activate(game, source, target)
                original, _binding, pair = read_self_activation_receipt(item.context[LINKED_SELF_ACTIVATION_RECEIPT])
                self.assertEqual(source.logical_object_id, original.logical_object_id)
                self.assertIsNotNone(pair)
                self.assertEqual(zone, game.state.cards[target.object_id].zone)
                self.assertFalse(self._grants(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                exiled = game.state.cards[target.object_id]
                self.assertEqual("exile", exiled.zone)
                link, = exiled.annotations[LINKED_ABILITY_EXILE_ANNOTATION]
                self.assertEqual(original.to_dict(), link["source"])
                self.assertEqual(pair, link["ability_pair"])
                self.assertEqual(exiled.logical_object_id, link["exiled"]["logical_object_id"])
                self.assertNotIn(LINKED_ABILITY_EXILE_ANNOTATION, game.state.cards[unlinked.object_id].annotations)
                self.assertFalse(self._grants(game, other))
                borrowed, = self._grants(game, source)
                self.assertEqual("{2}", borrowed.cost_text)
                self.assertEqual(1, game.state.cards[source.object_id].counters["+1/+1"])
                self._activate(game, source, grant=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, game.state.cards[source.object_id].counters["+1/+1"])
                self.assertEqual(0, exiled.counters.get("+1/+1", 0))
                self.replay(game, load=True)

    def test_borrowed_self_link_activation_resolves_without_linking_its_unpaired_exile(self):
        from quorune.linked_exile_activation_model import LINKED_SELF_ACTIVATION_RECEIPT, read_self_activation_receipt

        game = self.session(88221)
        source = self.add(game.engine, SELF_LINK_WARDEN, ref="borrower")
        paired_donor = self.add(game.engine, SELF_LINK_ARCHIVIST, seat="B", ref="borrowable-half")
        last = self.add(game.engine, SELF_LINK_DONOR, zone="graveyard", ref="unpaired-exile")
        for chosen in (source, paired_donor, last):
            self.assert_closed(game, chosen)
        scenario.prepare_checkpoint(self, game, mana={"C": 10, "U": 10})
        self._activate(game, source, paired_donor)
        self.assertIsNone(self.resolve(game))
        borrowed, = self._grants(game, source)
        self.assertEqual("{1}{U}", borrowed.cost_text)
        item = self._activate(game, source, last, grant=True)
        original, _binding, pair = read_self_activation_receipt(item.context[LINKED_SELF_ACTIVATION_RECEIPT])
        self.assertEqual(source.logical_object_id, original.logical_object_id)
        self.assertIsNone(pair)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[last.object_id].zone)
        self.assertNotIn(LINKED_ABILITY_EXILE_ANNOTATION, game.state.cards[last.object_id].annotations)
        self.assertEqual(2, game.state.cards[source.object_id].counters["+1/+1"])
        self.assertEqual(1, len(self._grants(game, source)))
        self.replay(game, load=True)

    def test_self_linked_exile_survives_source_departure_but_does_not_bind_reentry(self):
        game, source, donor, _, _ = self._board(88230, SELF_LINK_WARDEN, "battlefield")
        bounce = self.add(game.engine, SELF_LINK_BOUNCE, seat="B", zone="hand", ref="bounce-announced-source")
        game.state.players["B"].mana_pool["U"] = 2
        self.assert_closed(game, bounce)
        self.checkpoint(game)
        original = source.logical_object_id
        self._activate(game, source, donor)
        self.cast(game, "B", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        linked, = game.state.cards[donor.object_id].annotations[LINKED_ABILITY_EXILE_ANNOTATION]
        self.assertEqual(original, linked["source"]["logical_object_id"])
        self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.cast(game, "A", game.state.cards[source.object_id])
        self.assertIsNone(self.resolve(game))
        self.assertNotEqual(original, game.state.cards[source.object_id].logical_object_id)
        self.assertFalse(self._grants(game, source))
        self.replay(game, load=True)


    def test_self_linked_target_departure_stops_exile_and_its_source_counter(self):
        game, source, donor, _, _ = self._board(88231, SELF_LINK_WARDEN, "battlefield")
        bounce = self.add(game.engine, SELF_LINK_BOUNCE, seat="B", zone="hand", ref="bounce-announced-target")
        game.state.players["B"].mana_pool["U"] = 2
        self.assert_closed(game, bounce)
        self.checkpoint(game)
        self._activate(game, source, donor)
        self.cast(game, "B", bounce, [donor.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        departed = game.state.cards[donor.object_id]
        self.assertEqual("hand", departed.zone)
        self.assertNotIn(LINKED_ABILITY_EXILE_ANNOTATION, departed.annotations)
        self.assertFalse(self._grants(game, source))
        self.assertEqual(0, game.state.cards[source.object_id].counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def _copy_replacement_case(self, seed):
        from quorune.entry_results import record_persistent_copy
        from quorune.linked_exile_activation_model import LINKED_SELF_ACTIVATION_RECEIPT, read_self_activation_receipt
        from quorune.rules.linked_exile_activations import source_pair

        game = self.session(seed)
        template = self.add(game.engine, SELF_LINK_WARDEN, ref="native-pattern")
        copy = self.add(game.engine, SELF_LINK_BODY, ref="copied-linked-source")
        first = self.add(game.engine, SELF_LINK_DONOR, seat="C", ref="old-copy-donor")
        second = self.add(game.engine, SELF_LINK_DONOR, seat="C", ref="new-copy-donor")
        response = self.add(game.engine, SELF_LINK_COPY, seat="B", zone="hand", ref="repeat-copy")
        for chosen in (template, copy, first, second, response):
            self.assert_closed(game, chosen)
        record_persistent_copy(copy, dict(game.engine._copyable_characteristics(template)), host=game.engine)
        game.state.players["B"].mana_pool["U"] = 2
        scenario.prepare_checkpoint(self, game, mana={"C": 15, "U": 10})
        item = self._activate(game, copy, first)
        original, binding, old_pair = read_self_activation_receipt(item.context[LINKED_SELF_ACTIVATION_RECEIPT])
        self.assertEqual(copy.object_id, original.object_id)
        self.assertIsInstance(old_pair, str)
        self.assertTrue(old_pair.startswith(binding + ":"))

        self.cast(game, "B", response, [copy.ref, template.ref])
        self.resolve_top(game)
        current = game.state.cards[copy.object_id]
        self.assertEqual(original.logical_object_id, current.logical_object_id)
        self.assertNotEqual(old_pair, source_pair(current, binding), "a new copy origin needs a distinct pair")
        return game, copy, first, second, old_pair

    def test_self_linked_copy_origin_is_sealed_against_a_later_same_form_and_replays(self):
        game, copy, first, second, old_pair = self._copy_replacement_case(88240)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        old_link, = game.state.cards[first.object_id].annotations[LINKED_ABILITY_EXILE_ANNOTATION]
        self.assertEqual(old_pair, old_link["ability_pair"])
        self.assertFalse(self._grants(game, copy))
        self._activate(game, copy, second)
        self.assertIsNone(self.resolve(game))
        new_link, = game.state.cards[second.object_id].annotations[LINKED_ABILITY_EXILE_ANNOTATION]
        self.assertNotEqual(old_pair, new_link["ability_pair"])
        self.assertEqual(1, len(self._grants(game, copy)))
        self.replay(game, load=True)

    def test_skipping_announced_copy_retention_is_killed_by_a_same_form_copy_response(self):
        import quorune.rules.linked_exile_activations as owner

        with patch.object(owner, "retain_committed_self_activation_form", return_value=None):
            with self.assertRaisesRegex(AssertionError, "a new copy origin needs a distinct pair"):
                self._copy_replacement_case(88241)


class LinkedGraveyardStationTests(InheritedNativeFixture, unittest.TestCase):
    """Original four clauses and the two distinct prices, from the pinned catalog."""

    name = "S.S. Botany Bay"
    oracle_id = "8284c6ae-d86e-4f72-81da-7d3f9861fd12"
    profile = "commander_review"

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Station and public graveyards",
                                  [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)], [commander])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _ship(self, seed, *, charge=0, from_hand=False, seat="A"):
        game = self.session(seed)
        ship = self.add(game.engine, self.name, seat=seat, ref="linked-spacecraft",
                        zone="hand" if from_hand else "battlefield")
        if not from_hand:
            ship.acquired_control_turn_count = -1
            if charge:
                ship.counters["charge"] = charge
        game.state.config.semantic_policy = "trusted_only"
        return game, ship

    def _ready(self, game, ship, *, active="A", actor="A", mana=None):
        self.assert_closed(game, ship)
        if active != "A":
            game.state.current_turn = replace(game.state.current_turn, player=active)
            game.state.last_normal_turn_player = active
        self.prepare(game, active=active, actor=actor, mana=mana)
        self.checkpoint(game)

    @staticmethod
    def _live(game, card):
        return game.state.cards[card.object_id]

    @staticmethod
    def _ctx(game, seat):
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]

    def _issue(self, game, seat, action, **fields):
        return scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": action, **fields})

    def _reject(self, game, seat, action, **fields):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, {"action_id": action, **fields})

    def _offers(self, game, seat):
        return {action["id"]: action for action in self._ctx(game, seat)["legal"]["actions"]}

    def _activate(self, game, source, slot="ab1", seat="A", **fields):
        self.priority(game, seat)
        ref = self._live(game, source).ref
        offer = self._offers(game, seat)[f"activate:{ref}:{slot}"]
        self._issue(game, seat, offer["id"], pay="auto", **fields)
        top = game.state.stack[-1]
        self.assertEqual(("activated_ability", source.object_id, seat), (top.kind, top.source_object_id, top.controller))
        self.assertEqual(self._live(game, source).logical_object_id, top.context["source_logical_object_id"])
        return top

    def _station(self, game, source, worker, *, pending=False):
        self._activate(game, source, "ab2", cost_cards=[worker.ref])
        self.assertTrue(self._live(game, worker).tapped)
        if not pending:
            self.assertIsNone(self.resolve(game))

    def _choice(self, game, seat, *cards):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
        refs = self._ctx(game, seat)["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertTrue(all(card.ref in refs for card in cards))
        self._issue(game, seat, "choose", objects=[card.ref for card in cards])

    def _paired_trigger(self, game):
        from quorune.rules.linked_graveyard_combat import RETURN_TEMPLATE

        trigger, = (program for program in game.engine.semantics.programs_for_oracle(self.oracle_id)
                    if program.provenance.get("template_id") == RETURN_TEMPLATE)
        return trigger

    def _links(self, game, ship, *, identity=None, pair=None):
        from quorune.continuous_effect_model import ContinuousObjectIdentity
        from quorune.linked_ability_exile_state import current_linked_ability_exile
        from quorune.rules.linked_graveyard_combat import binding

        logical = identity or self._live(game, ship).logical_object_id
        return {value.object_id: value.logical_object_id for value in current_linked_ability_exile(
            game.engine, source=ContinuousObjectIdentity(ship.object_id, logical),
            ability_pair=pair or binding(self.oracle_id, face=self._paired_trigger(game).provenance["face_id"]),
        )}

    def _damage(self, game, ship, seat="A"):
        self.until(game, lambda s: self.trigger_count(s, ship) > 0)
        trigger = game.state.stack[-1]
        self.assertEqual(1, self.trigger_count(game, ship))
        self.assertEqual((seat, ship.object_id, "damage.dealt", True, "player"),
                         (trigger.controller, trigger.source_object_id, trigger.context["event"],
                          trigger.context["combat"], trigger.context["target_kind"]))
        self.assertEqual([], list(trigger.targets))
        return trigger

    def _program(self):
        record = self.db.by_oracle_id(self.oracle_id)
        self.assertEqual(self.name, record.name)
        program = compile_card_program(self.db, record, capability_registry=self.registry,
                                       capability_profile=self.profile, trust_level="trusted")
        result = bind_card_program_runtime(program, capability_registry=self.registry, profile=self.profile)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        self.assertEqual("capability_closed", result["trust_basis"])
        return record, program

    @_capability_validation_snapshot()
    def test_botany_paired_source_and_prices(self):
        from quorune.rules import linked_graveyard_combat as linked

        record, program = self._program()
        self.assertEqual(("{3}", "Legendary Artifact — Spacecraft", "3", "5"),
                         (record.mana_cost, record.type_line, record.power, record.toughness))
        self.assertEqual(record.oracle_text.splitlines(), [
            linked.LINE, "Station", "8+ | Flying",
            f"Whenever {self.name} deals combat damage to a player, return each creature card you own exiled with it "
            "to the battlefield.",
        ])
        rulings = sorted((r.published_at, r.source, r.comment) for r in self.db.rulings(record))
        self.assertEqual(13, len(rulings))
        self.assertEqual("5fd486174f138e368cf851ace920e0a32084eb5aa19fecc98bd18daa3d477fd1",
                         sha256(json.dumps(rulings, ensure_ascii=False, sort_keys=True).encode()).hexdigest())
        self.assertEqual(5, len(program.abilities))
        by_id = {p.ability_id: p for p in program.abilities}
        self.assertEqual(set(by_id), {"ability:ab1", "ability:ab2", "static:front:n3",
                                       "static:front:n3:station-symbol-scope", "trigger:front:n4"})
        self.assertEqual([1, 2, 3, 3, 4], sorted(p.provenance["source_span"]["line"] for p in program.abilities))
        activation, trigger = by_id["ability:ab1"], by_id["trigger:front:n4"]
        self.assertEqual(linked.ACTIVATION_DEPS, linked.dependencies(activation))
        self.assertEqual(linked.RETURN_DEPS, linked.dependencies(trigger))
        self.assertEqual(activation.effects[0]["binding_id"], trigger.effects[0]["binding_id"])
        face = trigger.provenance["face_id"]
        self.assertEqual(linked.binding(self.oracle_id, face=face), trigger.effects[0]["binding_id"])
        self.assertEqual([trigger.key, trigger.key], [effect[linked.COMPANION] for effect in activation.effects])
        self.assertEqual(trigger.effects[0]["binding_id"], linked.choice_binding(activation.key, trigger.key))
        self.assertFalse(linked.pair_blockers(program.abilities))
        self.assertTrue(activation.cost_schema["tap_source"])
        self.assertFalse(by_id["ability:ab2"].cost_schema["tap_source"])
        for price in ("empty", "counter", "creature"):
            with self.subTest(price=price):
                game, ship = self._ship(510_001, from_hand=True)
                if price == "creature":
                    workers = [self.add(game.engine, "Grizzly Bears", ref=f"station-cost-{n}") for n in range(4)]
                if price == "counter":
                    stifle = self.add(game.engine, "Stifle", seat="B", zone="hand")
                    body = self.add(game.engine, "Grizzly Bears", zone="graveyard")
                    game.state.players["B"].mana_pool["U"] = 1
                self._ready(game, ship, mana={"C": 3})
                self.cast_for(game, "A", ship)
                self.assertIsNone(self.resolve(game))
                self.priority(game, "A")
                arrived = self._live(game, ship)
                self.assertEqual("battlefield", arrived.zone)
                self.assertEqual(game.state.players["A"].turns_begun, arrived.acquired_control_turn_count)
                self.assertEqual(game.state.turn_sequence, arrived.entered_battlefield_turn_sequence)
                identity = arrived.logical_object_id
                identifier = "activate:" + arrived.ref + ":ab1"
                self._threshold(game, ship, creature=False)
                self.assertIn(identifier, self._offers(game, "A"))
                self._reject(game, "B", identifier)
                if price == "creature":
                    for worker in workers:
                        self._station(game, ship, worker)
                    self.priority(game, "A")
                    animated = self._live(game, ship)
                    self.assertEqual(identity, animated.logical_object_id)
                    self.assertEqual(8, animated.counters["charge"])
                    self.assertFalse(animated.tapped)
                    self._threshold(game, ship, creature=True)
                    self.assertNotIn(identifier, self._offers(game, "A"))
                    self._reject(game, "A", identifier)
                    self.replay(game, load=True)
                    continue
                activation = self._activate(game, ship)
                self.assertFalse(activation.targets)
                self.assertEqual([], activation.context["cost_objects"])
                self.assertTrue(self._live(game, ship).tapped)
                self._reject(game, "A", identifier)
                if price == "counter":
                    self.cast_for(game, "B", stifle, [activation.ref])
                    self.assertEqual(2, len(game.state.stack))
                self.assertIsNone(self.resolve(game))
                self.assertTrue(self._live(game, ship).tapped)
                self.assertFalse(self._links(game, ship))
                if price == "counter":
                    self.assertEqual("graveyard", self._live(game, body).zone)
                self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_botany_station_timing_and_power(self):
        game, ship = self._ship(510_002, charge=1)
        worker = self.add(game.engine, "Grizzly Bears")
        spare = self.add(game.engine, "Centaur Courser")
        other = self.add(game.engine, "Hill Giant", ref="station-reserve")
        opponent = self.add(game.engine, "Hill Giant", seat="B")
        tapped = self.add(game.engine, "Llanowar Elves")
        tapped.tapped = True
        land = self.add(game.engine, "Plains", ref="station-land")
        zero = self.add(game.engine, "Ornithopter")
        negative = self.add(game.engine, "Vine Trellis")
        negative.annotations["continuous_power"] = -2
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool["U"] = 1
        self._ready(game, ship, mana={"G": 1})
        identifier = "activate:" + ship.ref + ":ab2"
        legal = self._offers(game, "A")[identifier]["cost_summary"]["choose_cost"][0]["legal_refs"]
        self.assertIn(worker.ref, legal)
        for bad in (ship, tapped, opponent, land):
            self.assertNotIn(bad.ref, legal)
            self._reject(game, "A", identifier, cost_cards=[bad.ref])
        self._station(game, ship, worker, pending=True)
        self.assertFalse(self._live(game, ship).tapped)
        self.priority(game, "A")
        self._reject(game, "A", identifier, cost_cards=[spare.ref])
        self.cast_for(game, "A", growth, [worker.ref])
        self.resolve_top(game)
        self.assertEqual(5, game.engine._numeric_stat(worker.object_id, "power"))
        self.cast_for(game, "B", bounce, [worker.ref])
        self.resolve_top(game)
        self.assertEqual(5, game.state.stack[-1].context["station"]["last_known_power"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(-2, game.engine._numeric_stat(negative.object_id, "power"))
        for card in (zero, negative):
            self._station(game, ship, card)
            self.assertEqual(6, self._live(game, ship).counters["charge"])
        self._station(game, ship, spare)
        self.assertEqual(9, self._live(game, ship).counters["charge"])
        self.until(game, lambda g: g.state.phase == "combat" and g.state.priority_player == "A")
        self._reject(game, "A", identifier, cost_cards=[other.ref])
        self.replay(game, load=True)

        game, ship = self._ship(510_003, charge=8)
        worker = self.add(game.engine, "Grizzly Bears")
        self.add(game.engine, "Doubling Season")
        self._ready(game, ship)
        self._station(game, ship, worker)
        self.assertEqual(12, self._live(game, ship).counters["charge"])
        self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_botany_withdrawal_and_link_corruption(self):
        from copy import deepcopy
        from quorune.rules import linked_graveyard_combat as linked
        from quorune.semantic_choices.defaults import default_semantic_choice_registry

        record, program = self._program()
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        index = read_evidence_document(DEFAULT_CAPABILITY_EVIDENCE)
        for owner in sorted(set((*linked.ACTIVATION_DEPS, *linked.RETURN_DEPS,
                                 "counter.producer.station", "combat.block.flying"))):
            with self.subTest(withdrawn=owner):
                row = next(row for row in raw["capabilities"] if row["id"] == owner)
                saved = dict(row)
                row.update(status="blocked", blockers=["linked graveyard withdrawal"])
                blocked = CapabilityRegistry(raw)
                index["registry_fingerprint"] = blocked.fingerprint
                index["fingerprint"] = capability_evidence_fingerprint(index)
                blocked.mark_evidence_verified(validate_capability_evidence_index(index, registry=blocked))
                self.assertFalse(blocked.closure((owner,), profile=self.profile).trusted)
                self.assertNotEqual("exact", compile_oracle_card(
                    record, capability_registry=blocked, capability_profile=self.profile,
                ).status)
                bound = bind_card_program_runtime(program, capability_registry=blocked, profile=self.profile)
                self.assertFalse(bound["strict_capability_ready"])
                self.assertEqual("exact", compile_oracle_card(
                    self.db.lookup("Grizzly Bears"), capability_registry=blocked, capability_profile=self.profile,
                ).status)
                row.update(saved)
        for changed in (record.oracle_text.replace("8+", "7+"), record.oracle_text.replace("may ", ""),
                        record.oracle_text.replace("you own", "an opponent owns"),
                        record.oracle_text.replace("{T}", "{1}, {T}")):
            ir = compile_oracle_card(replace(record, oracle_text=changed), capability_registry=self.registry,
                                     capability_profile=self.profile)
            self.assertNotEqual("exact", ir.status)
            self.assertFalse(any(node.template_id in (linked.ACTIVATION_TEMPLATE, linked.RETURN_TEMPLATE)
                                 for node in ir.faces[0].nodes))
        activation = next(p for p in program.abilities if p.ability_id == "ability:ab1")
        trigger = next(p for p in program.abilities if p.ability_id == "trigger:front:n4")
        self.assertTrue(linked.pair_blockers([p for p in program.abilities if p is not trigger]))
        self.assertTrue(linked.pair_blockers([p for p in program.abilities if p is not activation]))
        face = trigger.provenance["face_id"]
        for supplier in (activation, trigger):
            for edits in ({"face_id": "back"}, {"face_id": "front:variant"}, {"face_id": ""},
                          {"source_span": {**supplier.provenance["source_span"], "line": True}}):
                with self.subTest(role=supplier.ability_id, changed=edits):
                    forged = replace(supplier, provenance={**supplier.provenance, **edits})
                    with self.assertRaises(ValueError):
                        linked.dependencies(forged)
                    self.assertTrue(linked.pair_blockers([forged if p is supplier else p for p in program.abilities]))
        for supplier in program.abilities:
            forged = replace(supplier, provenance={**supplier.provenance, "source_oracle_hash": "different"})
            self.assertTrue(linked.pair_blockers([forged if p is supplier else p for p in program.abilities]))
        with self.assertRaises(ValueError):
            linked.choice_binding(activation.key, trigger.key.replace(":n4", ":n3"))
        with self.assertRaises(ValueError):
            linked.choice_binding(activation.key, "foreign:" + trigger.ability_id)
        for original, changes in ((activation, {"binding_id": linked.binding("unrelated", face=face)}),
                                  (activation, {linked.COMPANION: trigger.key.replace(":n4", ":n3")}),
                                  (activation, {"schema_version": True}), (activation, {linked.FIELD: "self"}),
                                  (trigger, {linked.FIELD: "opponents"})):
            mutant = deepcopy(original)
            mutant.effects[0].update(changes)
            checked = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile=self.profile)
            self.assertFalse(checked["strict"])
            self.assertTrue(any("runtime_linked_graveyard_station:invalid:" in x for x in checked["blockers"]))
        parent = next(p for p in program.abilities if p.ability_id.endswith("station-symbol-scope"))
        changed = deepcopy(parent)
        changed.handlers[0]["symbols"][0]["minimum"] = 7
        self.assertTrue(linked.pair_blockers([changed if p is parent else p for p in program.abilities]))
        choices = default_semantic_choice_registry()
        with patch.object(choices, "handler_for_operation", return_value=None):
            checked = bind_semantic_program_runtime(activation, capability_registry=self.registry, profile=self.profile)
            self.assertFalse(checked["strict"])
        self.assertTrue(bind_semantic_program_runtime(
            activation, capability_registry=self.registry, profile=self.profile,
        )["strict"])
        for omit in (False, True, False):
            game, ship = self._ship(510_004)
            body = self.add(game.engine, "Grizzly Bears", zone="graveyard")
            self._ready(game, ship)
            self._activate(game, ship)
            if omit:
                with patch("quorune.linked_ability_exile_state.record_linked_ability_exile", return_value=()) as lost:
                    self._choice(game, "A", body)
                    lost.assert_called_once()
            else:
                self._choice(game, "A", body)
            self.assertIsNone(self.resolve(game))
            self.assertEqual("exile", self._live(game, body).zone)
            self.assertEqual(set() if omit else {body.object_id}, set(self._links(game, ship)))

    @_capability_validation_snapshot()
    def test_botany_opponents_apnap_and_own_option(self):
        from quorune.rules.variant_spec import Variant, VariantSpec

        for teams in (False, True):
            game, ship = self._ship(510_005 + teams)
            if teams:
                game.state.config.multiplayer = VariantSpec.resolve(
                    Variant.ALTERNATING_TEAMS, tuple("ABCD"), teams=tuple("xyxy"), radius=None,
                )
                game.state.influence_snapshot = game.state.config.multiplayer.turn_start(tuple("ABCD")).influence
            body = self.add(game.engine, "Grizzly Bears", zone="graveyard")
            earlier = self.add(game.engine, "Plains", ref="D-land", seat="D", zone="graveyard")
            extra = self.add(game.engine, "Disenchant", seat="D", zone="graveyard")
            later = self.add(game.engine, "Centaur Courser", seat="B", zone="graveyard")
            if teams:
                ally = self.add(game.engine, "Hill Giant", seat="C", zone="graveyard")
            secret = self.add(game.engine, "Unsummon", ref="D-private", seat="D", zone="hand")
            worker = self.add(game.engine, "Llanowar Elves")
            self._ready(game, ship, active="D")
            self._reject(game, "A", "activate:" + ship.ref + ":ab2", cost_cards=[worker.ref])
            stack = self._activate(game, ship)
            pending = self.resolve(game)
            self.assertEqual(["D"], pending.actors)
            self.assertEqual(stack.ref, pending.continuation["stack_ref"])
            self.assertCountEqual([earlier.ref, extra.ref],
                                  self._ctx(game, "D")["legal_actions"][0]["choice_schema"]["legal_refs"])
            for seat in "ABC":
                self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
            for bad in ([], [body.ref], [later.ref], [earlier.ref, extra.ref]):
                self._reject(game, "D", "choose", objects=bad)
            self._reject(game, "A", "choose", objects=[earlier.ref])
            self._choice(game, "D", earlier)
            self.assertEqual("graveyard", self._live(game, earlier).zone)
            self.assertEqual(["B"], game.state.pending_decision.actors)
            self.assertEqual([{"player": "D", "card": earlier.ref}], self._ctx(game, "B")["previous"])
            self.assertNotIn(secret.ref, json.dumps(game.packet("pilot:B", full=True)))
            self._reject(game, "D", "choose", objects=[later.ref])
            self._choice(game, "B", later)
            self.assertEqual(["A"], game.state.pending_decision.actors)
            self.assertEqual({earlier.object_id, later.object_id}, set(self._links(game, ship)))
            self.assertEqual("graveyard", self._live(game, extra).zone)
            self.assertEqual("graveyard", self._live(game, body).zone)
            if teams:
                self.assertEqual("graveyard", self._live(game, ally).zone)
            self._reject(game, "B", "choose", objects=[body.ref])
            self._choice(game, "A")
            self.assertIsNone(self.resolve(game))
            self.assertEqual("graveyard", self._live(game, body).zone)
            self.assertEqual({earlier.object_id, later.object_id}, set(self._links(game, ship)))
            self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_botany_choice_recovery_and_replacements(self):
        from copy import deepcopy

        game, ship = self._ship(510_007, charge=8)
        clone = self.add(game.engine, "Clone", zone="graveyard")
        model = self.add(game.engine, "Grizzly Bears")
        elf = self.add(game.engine, "Llanowar Elves", seat="B", zone="graveyard")
        land = self.add(game.engine, "Plains", seat="C", zone="graveyard", ref="C-public")
        hidden = self.add(game.engine, "Giant Growth", seat="D", zone="hand", ref="D-private")
        untap = self.add(game.engine, "Twiddle", zone="hand")
        self._ready(game, ship, mana={"U": 1})
        self._activate(game, ship)
        self._choice(game, "B", elf)
        before = deepcopy(game.state.pending_decision.continuation)
        game = self.replay(game, load=True)
        self.assertEqual(before, game.state.pending_decision.continuation)
        self.assertEqual("graveyard", self._live(game, elf).zone)
        for field in ("owner", "ref", "object_id", "logical_object_id", "order", "source", "stage", "companion"):
            with self.subTest(corrupt=field):
                checkpoint = game.state.pending_decision.continuation
                effect = checkpoint["effect"]
                if field == "companion":
                    effect["graveyard_return_key"] = "foreign:" + self._paired_trigger(game).ability_id
                elif field == "order":
                    effect["groups"].reverse()
                elif field == "source":
                    effect["source"] = "retargeted"
                elif field == "stage":
                    effect["linked_graveyard_combat"] = "self"
                else:
                    effect["prior"][0][field] = "other"
                self._reject(game, "C", "choose", objects=[land.ref])
                game.state.pending_decision.continuation = deepcopy(before)
        self._choice(game, "C", land)
        self.assertEqual({elf.object_id, land.object_id}, set(self._links(game, ship)))
        self.assertEqual(["A"], game.state.pending_decision.actors)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        game = self.replay(game, load=True)
        self._choice(game, "A", clone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({elf.object_id, land.object_id, clone.object_id}, set(self._links(game, ship)))
        self._untap(game, ship, untap)
        self.attack(game, [(ship, "C")])
        self._damage(game, ship)
        pending = self.resolve(game)
        self.assertEqual("replacement.order", pending.kind)
        self.assertEqual("exile", self._live(game, clone).zone)
        game = self.replay(game, load=True)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        option = next(row["id"] for row in self._ctx(game, "A")["options"]
                      if model.ref in row["id"] and not row["id"].startswith("decline:"))
        self._issue(game, "A", "choose", replacement=option)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "Grizzly Bears"),
                         (self._live(game, clone).zone, game.engine.display_name(clone.object_id)))
        self.assertEqual({elf.object_id, land.object_id}, set(self._links(game, ship)))
        self.replay(game, load=True)

    def _untap(self, game, ship, spell):
        self.cast_for(game, "A", spell, [self._live(game, ship).ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._issue(game, "A", "choose", choice="untap")
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._live(game, ship).tapped)

    @_capability_validation_snapshot()
    def test_botany_accumulated_links_and_blink(self):
        from quorune.rules.linked_graveyard_combat import binding

        game, ship = self._ship(510_008, charge=8)
        first = self.add(game.engine, "Llanowar Elves", zone="graveyard")
        second = self.add(game.engine, "Hill Giant", zone="graveyard")
        unrelated = self.add(game.engine, "Grizzly Bears", zone="exile")
        untap = self.add(game.engine, "Twiddle", zone="hand")
        blink = self.add(game.engine, "Cloudshift", zone="hand")
        self._ready(game, ship, mana={"W": 1, "U": 1})
        old = ship.logical_object_id
        self._activate(game, ship)
        self._choice(game, "A", first)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({first.object_id}, set(self._links(game, ship)))
        self._untap(game, ship, untap)
        self._activate(game, ship)
        self.cast_for(game, "A", blink, [ship.ref])
        self.resolve_top(game)
        self.assertNotEqual(old, self._live(game, ship).logical_object_id)
        self.assertFalse(self._live(game, ship).counters)
        self._choice(game, "A", second)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({first.object_id, second.object_id}, set(self._links(game, ship, identity=old)))
        self.assertFalse(self._links(game, ship))
        face = self._paired_trigger(game).provenance["face_id"]
        self.assertFalse(self._links(game, ship, identity=old, pair=binding("other", face=face)))
        self.assertEqual("exile", self._live(game, unrelated).zone)
        self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_botany_control_and_owner_filter(self):
        game, ship = self._ship(510_009, charge=8)
        a = self.add(game.engine, "Llanowar Elves", zone="graveyard")
        b = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="B")
        theft = self.add(game.engine, "Act of Treason", seat="B", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        for seat, lands in (("B", ("Mountain", "Mountain", "Mountain")), ("C", ("Island",))):
            for index, name in enumerate(lands):
                self.add(game.engine, name, seat=seat, ref=f"land-{seat}-{index}")
        self._ready(game, ship)
        self._activate(game, ship)
        self._choice(game, "B", b)
        self._choice(game, "A", a)
        self.assertIsNone(self.resolve(game))
        old = self._live(game, ship).logical_object_id
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main"
                   and s.state.priority_player == "B")
        self.cast_for(game, "B", theft, [ship.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", self._live(game, ship).controller)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.attackers")
        self._issue(game, "B", "attack", attackers={ship.ref: "D"})
        trigger = self._damage(game, ship, "B")
        self.assertEqual(old, trigger.context["source_logical_object_id"])
        self.cast_for(game, "C", bounce, [ship.ref])
        self.resolve_top(game)
        self.assertEqual("hand", self._live(game, ship).zone)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "B"), (self._live(game, b).zone, self._live(game, b).controller))
        self.assertEqual("exile", self._live(game, a).zone)
        self.assertEqual({a.object_id}, set(self._links(game, ship, identity=old)))
        self.replay(game, load=True)

        game, ship = self._ship(510_019, charge=8)
        first = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        pull = self.add(game.engine, "Pull from Eternity", zone="hand")
        cremate = self.add(game.engine, "Cremate", zone="hand", seat="B")
        game.state.players["B"].mana_pool["B"] = 1
        self._ready(game, ship, mana={"W": 1})
        self._activate(game, ship)
        self._choice(game, "A", first)
        self.assertIsNone(self.resolve(game))
        prior = self._links(game, ship)[first.object_id]
        self.cast_for(game, "A", pull, [self._live(game, first).ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", self._live(game, first).zone)
        self.cast_for(game, "B", cremate, [self._live(game, first).ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", self._live(game, first).zone)
        self.assertNotEqual(prior, self._live(game, first).logical_object_id)
        self.assertFalse(self._links(game, ship))
        self.replay(game, load=True)

    def _threshold(self, game, ship, *, creature):
        current = self._live(game, ship)
        data = game.engine._effective_card_data(current)
        types = str(data["type_line"]).casefold()
        self.assertIn("spacecraft", types)
        self.assertIn("artifact", types)
        self.assertEqual(creature, "creature" in types)
        self.assertEqual(creature, "flying" in game.engine._combat_keywords(current))
        if creature:
            self.assertEqual((3, 5), tuple(game.engine._numeric_stat(current.object_id, stat)
                                           for stat in ("power", "toughness")))
        else:
            self.assertIsNone(data["power"])

    @_capability_validation_snapshot()
    def test_botany_station_threshold_and_copy(self):
        game, ship = self._ship(510_010, charge=8, seat="B")
        body = self.add(game.engine, "Hill Giant", zone="graveyard", seat="B")
        clone = self.add(game.engine, "Clone", zone="hand")
        workers = [self.add(game.engine, "Grizzly Bears", ref=f"worker-{n}") for n in range(4)]
        alternate = self.add(game.engine, "Centaur Courser")
        alternate.acquired_control_turn_count = -1
        game.state.players["A"].mana_pool.update({"U": 1, "C": 3})
        self._ready(game, ship, actor="B")
        self._activate(game, ship, seat="B")
        self._choice(game, "B", body)
        self.assertIsNone(self.resolve(game))
        self._threshold(game, ship, creature=True)
        self.cast_for(game, "A", clone)
        self.assertEqual("replacement.order", self.resolve(game).kind)
        option = next(row["id"] for row in self._ctx(game, "A")["options"]
                      if ship.ref in row["id"] and not row["id"].startswith("decline:"))
        self._issue(game, "A", "choose", replacement=option)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(self.name, game.engine.display_name(clone.object_id))
        self.assertFalse(self._live(game, clone).counters)
        self._threshold(game, clone, creature=False)
        self.assertFalse(self._links(game, clone))
        self.assertEqual({body.object_id}, set(self._links(game, ship)))
        for index, worker in enumerate(workers):
            self._station(game, clone, worker)
            self._threshold(game, clone, creature=index == 3)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.attackers")
        self._reject(game, "A", "attack", attackers={clone.ref: "B"})
        self.attack(game, [(alternate, "C")])
        self.until(game, lambda s: s.state.players["C"].life == 37)
        self.assertEqual(0, self.trigger_count(game, clone))
        self.assertEqual(0, self.trigger_count(game, ship))
        self.replay(game, load=True)

        game, ship = self._ship(510_012, charge=7)
        aura = self.add(game.engine, "Ensoul Artifact", zone="hand")
        self._ready(game, ship, mana={"C": 1, "U": 1})
        self.cast_for(game, "A", aura, [ship.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual((5, 5), tuple(game.engine._numeric_stat(ship.object_id, k) for k in ("power", "toughness")))
        self.assertNotIn("flying", game.engine._combat_keywords(self._live(game, ship)))
        self.attack(game, [(ship, "D")])
        self.until(game, lambda s: s.state.players["D"].life == 35)
        self.assertEqual(0, self.trigger_count(game, ship))
        self.replay(game, load=True)

    @_capability_validation_snapshot()
    def test_botany_damage_trigger_and_batch_return(self):
        from quorune.trigger_discovery import semantic_event_condition_matches

        game, ship = self._ship(510_011, charge=7)
        self._threshold(game, ship, creature=False)
        worker = self.add(game.engine, "Llanowar Elves")
        first = self.add(game.engine, "Grizzly Bears", zone="graveyard")
        second = self.add(game.engine, "Centaur Courser", zone="graveyard")
        untap = self.add(game.engine, "Twiddle", zone="hand")
        extra_untap = self.add(game.engine, "Twiddle", zone="hand", ref="second-untap")
        follower = self.add(game.engine, "Kiora's Follower")
        follower.acquired_control_turn_count = -1
        land = self.add(game.engine, "Plains", zone="graveyard", ref="noncreature")
        warden = self.add(game.engine, "Soul Warden")
        hexmage = self.add(game.engine, "Vampire Hexmage", seat="C")
        self._ready(game, ship, mana={"U": 2})
        self._station(game, ship, worker)
        self._threshold(game, ship, creature=True)
        self._activate(game, ship)
        self._choice(game, "A", first)
        self.assertIsNone(self.resolve(game))
        self._untap(game, ship, untap)
        self._activate(game, ship)
        self._choice(game, "A", land)
        self.assertIsNone(self.resolve(game))
        self._untap(game, ship, extra_untap)
        self.attack(game, [(ship, "B")])
        self.assertEqual(0, self.trigger_count(game, ship))
        trigger = self._damage(game, ship)
        self.assertEqual(37, game.state.players["B"].life)
        condition = game.engine.semantics.get(trigger.semantic_key).event_condition
        for change in ({"combat": False}, {"target_kind": "planeswalker"}, {"target_kind": "battle"},
                       {"card": worker.ref}):
            self.assertFalse(semantic_event_condition_matches(
                game.engine, condition, source=self._live(game, ship), context={**trigger.context, **change},
            ))
        self._activate(game, follower, targets=[ship.ref])
        self.resolve_top(game)
        self.assertFalse(self._live(game, ship).tapped)
        self._activate(game, ship)
        self._choice(game, "A", second)
        self.assertEqual(trigger.ref, game.state.stack[-1].ref)
        self.assertEqual({first.object_id, second.object_id, land.object_id}, set(self._links(game, ship)))
        self.priority(game, "C")
        remove, = [key for key in self._offers(game, "C") if key.startswith("activate:" + hexmage.ref + ":")]
        self._issue(game, "C", remove, targets=[ship.ref], pay="auto")
        self.resolve_top(game)
        self._threshold(game, ship, creature=False)
        self.assertEqual(trigger.ref, game.state.stack[-1].ref)
        # Corrupt only the saved occurrence on a separate restored branch.
        # The public command is still the final ordinary priority pass.
        corrupted = self.replay(game, load=True)
        self.until(corrupted, lambda s: len(s.state.priority_passes) == len(s.engine.active_seats) - 1)
        principal, = corrupted.pending_principals()
        expected_links = self._links(corrupted, ship)
        self.assertEqual({first.object_id, second.object_id, land.object_id}, set(expected_links))
        with patch("quorune.linked_exile_return.return_linked_exiled_objects", return_value=[]) as move:
            for field, forged in (("card", worker.ref), ("source", worker.ref),
                                  ("source_object_id", worker.object_id),
                                  ("source_identity_key", worker.logical_object_id + "|battlefield")):
                pending = corrupted.state.stack[-1]
                self.assertEqual(trigger.ref, pending.ref)
                retained = pending.context[field]
                self.assertNotEqual(retained, forged)
                pending.context[field] = forged
                before = authoritative_state_hash(corrupted.state)
                rejected = corrupted.act(principal, {"action_id": "pass"})
                self.assertFalse(rejected.ok, field)
                self.assertIn("Linked return lost its original combat damage source", rejected.summary)
                self.assertEqual(before, authoritative_state_hash(corrupted.state), field)
                move.assert_not_called()
                self.assertEqual(expected_links, self._links(corrupted, ship))
                self.assertTrue(all(self._live(corrupted, card).zone == "exile" for card in (first, second, land)))
                corrupted.state.stack[-1].context[field] = retained


        omitted = self.replay(game, load=True)
        with patch("quorune.linked_exile_return.return_linked_exiled_objects", return_value=[]) as missing:
            self.assertIsNone(self.resolve(omitted))
            missing.assert_called_once()
            group = missing.call_args.args[1]["objects"]
            self.assertCountEqual([first.object_id, second.object_id], [row["object_id"] for row in group])
            self.assertTrue(all(self._live(omitted, card).zone == "exile" for card in (first, second)))
        game = self.replay(game, load=True)
        restored = game.state.stack[-1]
        self.assertEqual(trigger.ref, restored.ref)
        self.assertEqual(ship.ref, restored.context["card"])
        self.assertEqual(ship.ref, restored.context["source"])
        self.assertEqual(ship.object_id, restored.context["source_object_id"])
        self.assertEqual(trigger.context["source_logical_object_id"] + "|battlefield",
                         restored.context["source_identity_key"])
        self._threshold(game, ship, creature=False)
        life = game.state.players["A"].life
        self.until(game, lambda s: self.trigger_count(s, warden) == 2)
        self.assertEqual(2, self.trigger_count(game, warden))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life + 2, game.state.players["A"].life)
        for card in (first, second):
            live = self._live(game, card)
            self.assertEqual(("battlefield", "A", False), (live.zone, live.controller, live.tapped))
            self.assertFalse(live.counters)
        self.assertEqual("exile", self._live(game, land).zone)
        self.assertEqual({land.object_id}, set(self._links(game, ship)))
        self.assertEqual("battlefield", self._live(game, warden).zone)
        self.replay(game, load=True)

        game, ship = self._ship(510_013, charge=9)
        self.add(game.engine, "Rafiq of the Many")
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        self.add(game.engine, "Giant Spider", seat="B")
        self._ready(game, ship)
        self.attack(game, [(ship, "B")])
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.blockers")
        self._reject(game, "B", "block", blocks={ground.ref: ship.ref})
        self._issue(game, "B", "block", blocks={})
        first_trigger = self._damage(game, ship)
        self.assertEqual(36, game.state.players["B"].life)
        self.assertIsNone(self.resolve(game))
        second_trigger = self._damage(game, ship)
        self.assertNotEqual(first_trigger.ref, second_trigger.ref)
        self.assertEqual(32, game.state.players["B"].life)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._links(game, ship))
        self.replay(game, load=True)

        game, ship = self._ship(510_014, charge=8)
        fog = self.add(game.engine, "Fog", zone="hand", seat="B")
        self.add(game.engine, "Forest", seat="B")
        self._ready(game, ship)
        self.attack(game, [(ship, "B")])
        self.cast_for(game, "B", fog)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: self.trigger_count(s, ship) or s.state.phase_index >= 9)
        self.assertEqual(40, game.state.players["B"].life)
        self.assertEqual(0, self.trigger_count(game, ship))
        self.replay(game, load=True)
