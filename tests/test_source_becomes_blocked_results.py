import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from copy import deepcopy
from dataclasses import replace
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database, export_fixture
from scripts.compact_ci_dependencies import read_card_fixture
from test_controller_creature_keyword_absence import register_card


PROFILE = "commander_review"
REGENERATION = "permanent.regeneration.self_activation"
RANDOM = "zone.discard.fixed_random"
FIXTURES = ROOT / "tests" / "fixtures"
ORIGINALS = ("Duskworker", "Corrupt Official")


# CR 509.3, 603.5, 608.2b, 510 and the 2004-10-04 rulings. Even a group
# block produces one trigger. Choose any creature now, then decide whether
# to use the attacker's power on resolution instead of assigning this turn.
BLOCKED_DAMAGE_CARDS = (
    ("Laccolith Rig", "0b583980-1508-4247-8a28-7127241d8ec0"),
    ("Laccolith Titan", "0d9ac5e0-2b4e-4e7b-937e-9e9bfce7e96b"),
    ("Laccolith Whelp", "b16b10ec-a6a3-4bda-a561-9b7bb8eee194"),
    ("Laccolith Warrior", "bf957e0b-3070-4a85-a63d-3dadd7364d53"),
    ("Laccolith Grunt", "f973daa7-241e-4eb7-9d98-9ea7557caa3a"),
)


BLOCKED_DAMAGE_RULINGS = (
    ("2004-10-04",
     "The ability allows you to deal damage during the declare blockers step of combat, which "
     "is well before even first strike creatures deal damage."),
    ("2004-10-04",
     "The ability is optional. You can decide to allow it to deal combat damage as normal."),
    ("2004-10-04",
     "The ability triggers even if a spell or ability makes it blocked, instead of being "
     "blocked by a creature."),
    ("2004-10-04",
     "It can target any creature on the battlefield, not just one of the ones blocking it."),
)

RIG_RULINGS = (
    ("2004-10-04",
     "If placed on a Laccolith creature, both this card’s ability and the Laccolith’s ability "
     "will trigger and have their effect."),
    ("2004-10-04",
     "If this is on an opponent’s creature, the controller of this card (not the creature’s "
     "controller) decides whether to use this card’s ability or not, and decides what the "
     "target will be."),
    ("2006-10-15",
     "Moving the enchantment after the ability triggers will not affect which creatures are "
     "affected."),
)


def blocked_damage_fixture(folder):
    part = folder / "blocked-damage.json"
    pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
    if pinned:
        names = [*ORIGINALS, *(name for name, _ in BLOCKED_DAMAGE_CARDS)]
        export_fixture(Path(pinned), part, deck_paths=[], extra_names=names)
        payload = read_card_fixture(part)
    else:
        payload = read_card_fixture(FIXTURES / "source-becomes-blocked-result-cards.json")
    # Same instant-speed reassignment witness as test_batch_b_attachment_reassignment.
    payload["cards"].append({
        "oracle_id": "00000000-0000-4000-8000-000000903191", "name": "Workshop Redistribution",
        "type_line": "Instant", "mana_cost": "{1}", "cmc": 1, "colors": [], "color_identity": [],
        "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
        "oracle_text": "Split second\nFor each Aura and Equipment you control, you may attach it to a creature you control.",
    })
    part.write_text(json.dumps(payload), encoding="utf-8")
    return part


class SourceBecomesBlockedResultTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
            "attached-destruction-set-cards.json": {"Grizzly Bears", "Unsummon", "Island", "Murder"},
            "activation-restriction-material-cards.json": {"Cloudshift"},
            "activation-public-state-cards.json": {"Forest", "Giant Growth"},
            "forced-block-status-cards.json": {"Curtain of Light"},
            "fixed-direct-phasing-cards.json": {"Reality Ripple"},
            "additional-continuous-carriers-cards.json": {"Ornithopter"},
        }
        parts = [blocked_damage_fixture(folder)]
        for filename, names in support.items():
            selected = read_card_fixture(FIXTURES / filename)
            selected["cards"] = [row for row in selected["cards"] if row["name"] in names]
            assert {row["name"] for row in selected["cards"]} == names
            ids = {row["oracle_id"] for row in selected["cards"]}
            selected["rulings"] = [row for row in selected.get("rulings", ()) if row["oracle_id"] in ids]
            part = folder / filename
            part.write_text(json.dumps(selected), encoding="utf-8")
            parts.append(part)
        db_path = folder / "blocked-attacker-results.sqlite3"
        build_fixture_database(parts, db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Blocked attacker results", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_complete_originals_bind_the_sealed_occurrence_and_keep_the_activated_siblings(self):
        for name in ORIGINALS:
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                bound, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                programs = semantics.programs_for_oracle(card.oracle_id)
                trigger, = (program for program in programs if program.event == "creature.becomes_blocked")
                activation, = (program for program in programs if program.event == "activate")
                self.assertEqual("battlefield", trigger.active_zone)
                self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, trigger.event_condition)
                self.assertIsNone(trigger.target_schema)
                if name == "Duskworker":
                    self.assertEqual([{"op": "regenerate", "card": "$source.zone_object"}], thaw_value(trigger.effects))
                    self.assertIn(REGENERATION, trigger.capability_dependencies)
                    self.assertEqual("{3}", activation.cost_schema["text"])
                    self.assertEqual(1, activation.effects[0]["power"])
                else:
                    self.assertEqual([{"op": "discard_random_cards", "actor": "$controller",
                        "players": ["$context.defending_player"], "count": 1}], thaw_value(trigger.effects))
                    self.assertIn(RANDOM, trigger.capability_dependencies)
                    self.assertEqual("{2}{B}", activation.cost_schema["text"])
                    self.assertEqual("regenerate", activation.effects[0]["op"])

    def test_random_discard_cannot_bind_a_different_event_scope_or_count(self):
        name = "Corrupt Official"
        card = self.db.lookup(name, fuzzy=False)
        bound, semantics = register_card(self.db, self.registry, name)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        trigger, = (program for program in semantics.programs_for_oracle(card.oracle_id)
                    if program.event == "creature.becomes_blocked")
        first, = thaw_value(trigger.effects)
        for changes in (
            {"event": "creature.becomes_blocked_by"},
            {"event": "creature.attacks"},
            {"event_condition": None},
            {"active_zone": "graveyard"},
            {"effects": [{**first, "count": 2}]},
            {"effects": [{**first, "players": ["$context.defending_player", "$controller"]}]},
        ):
            with self.subTest(changes=changes):
                changed = replace(trigger, **changes)
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(result["strict"], result)

    def test_blocked_damage_originals_bind_only_their_exact_attacker_and_result(self):
        for name, oid in BLOCKED_DAMAGE_CARDS:
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                self.assertEqual(oid, card.oracle_id)
                expected = BLOCKED_DAMAGE_RULINGS + (RIG_RULINGS if name == "Laccolith Rig" else ())
                self.assertCountEqual(
                    [(date, "wotc", comment) for date, comment in expected],
                    [(r.published_at, r.source, r.comment) for r in self.db.rulings(card)],
                )
                bound, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
                trigger, = (p for p in semantics.programs_for_oracle(oid) if p.event == "creature.becomes_blocked")
                self.assertIn("combat.damage.participation.strike_steps", trigger.capability_dependencies)
                self.assertEqual(["creature"], thaw_value(trigger.target_schema)["types_any"])
                self.assertEqual(1, trigger.target_schema["count"])
                self.assertEqual("source_attachment_target_ref" if name == "Laccolith Rig" else "card",
                                 trigger.event_condition["field"])
                for text in (
                    card.oracle_text.replace("this turn.", "this combat."),
                    card.oracle_text.replace("target creature.", "target blocking creature."),
                    card.oracle_text.replace("becomes blocked,", "becomes blocked by a creature,"),
                ):
                    ir = compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry,
                                             capability_profile=PROFILE)
                    self.assertNotEqual("exact", ir.status)
                effects = thaw_value(trigger.effects)
                effects[0]["effects"][0]["skip_combat_assignment_this_turn"] = 1
                for mutant in (replace(trigger, event_condition=None), replace(trigger, effects=effects),
                               replace(trigger, event="creature.becomes_blocked_by")):
                    result = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile=PROFILE)
                    self.assertFalse(result["strict"], result)

    def declare_power_block(self, game, source, blockers):
        self.attack(game, [(source, "B")])
        self.until(game, lambda s: s.state.pending_decision and s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "block", "blocks": {card.ref: source.ref for card in blockers},
        })

    def test_rig_cast_and_warrior_each_deal_power_before_combat_damage(self):
        # CR 303.4a, 601.2c, 608.2b and 509.3. The Aura targets a creature on
        # cast. Both versions then target an unrelated creature at trigger placement.
        for index, (attacker, power) in enumerate((("Grizzly Bears", 2), ("Laccolith Warrior", 3))):
            with self.subTest(source="Laccolith Rig" if index == 0 else attacker):
                game = self.session(76155507 + index)
                body = self.add(game.engine, attacker)
                body.acquired_control_turn_count = -1
                blocker = self.add(game.engine, "Laccolith Whelp", seat="B")
                bystander = self.add(game.engine, "Laccolith Titan", seat="C")
                if index == 0:
                    source = self.add(game.engine, "Laccolith Rig", zone="hand")
                    land = self.add(game.engine, "Forest")
                    scenario.prepare_checkpoint(self, game, source, mana={"R": 1})
                    offer = self.action(game, "A", source)
                    cast = {"action_id": offer["id"], "pay": "auto"}
                    before = authoritative_state_hash(game.state)
                    refused = scenario.rejected_action(self, game.act, "pilot:A", {**cast, "targets": [land.ref]})
                    self.assertIn("target", refused.summary.casefold())
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    scenario.accepted_action(self, game.act, "pilot:A", {**cast, "targets": [body.ref]})
                    self.assertIsNone(self.resolve(game))
                    attached = game.state.cards[source.object_id]
                    self.assertEqual(("battlefield", body.object_id), (attached.zone, attached.attached_to))
                    self.assertIn(source.object_id, game.state.cards[body.object_id].attachments)
                else:
                    source = body
                    scenario.prepare_checkpoint(self, game, source)
                self.declare_power_block(game, body, [blocker])
                self.target(game, "A", [bystander.ref])
                trigger, = game.state.stack
                self.assertEqual(source.object_id, trigger.source_object_id)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual("declare_blockers", game.state.step)
                self.assertEqual(0, game.state.cards[bystander.object_id].marked_damage)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
                self.assertEqual(power, game.state.cards[bystander.object_id].marked_damage)
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                self.assertEqual("battlefield", game.state.cards[blocker.object_id].zone)
                self.assertEqual(0, game.state.cards[blocker.object_id].marked_damage)
                self.assertEqual(1, game.state.cards[body.object_id].marked_damage)
                self.replay(game, load=True)

    def test_titan_and_whelp_each_deal_exact_power_and_skip_assignment(self):
        from quorune.rules.source_blocked_combat import assignment_suppressed

        for name, power in (("Laccolith Titan", 6), ("Laccolith Whelp", 1)):
            with self.subTest(attacker=name):
                game = self.session(76155510 + power)
                source = self.add(game.engine, name)
                source.acquired_control_turn_count = -1
                blocker = self.add(game.engine, "Ornithopter", seat="B")
                victim = self.add(game.engine, "Laccolith Titan", seat="C", ref="idle-titan")
                growth = self.add(game.engine, "Giant Growth", zone="hand")
                self.add(game.engine, "Forest")
                scenario.prepare_checkpoint(self, game, source, growth)
                self.declare_power_block(game, source, [blocker])
                self.target(game, "A", [victim.ref])
                trigger, = game.state.stack
                self.assertEqual(source.object_id, trigger.source_object_id)
                # Keep the recipient alive so even Titan's exact damage remains measurable.
                self.cast(game, "A", growth, [victim.ref])
                self.resolve_top(game)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                self.assertEqual(0, game.state.cards[victim.object_id].marked_damage)
                scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
                self.assertEqual("declare_blockers", game.state.step)
                self.assertEqual(power, game.state.cards[victim.object_id].marked_damage)
                self.assertTrue(assignment_suppressed(game.state.cards[source.object_id]))
                self.until(game, lambda s: s.state.phase == "postcombat_main")
                defender = game.state.cards[blocker.object_id]
                self.assertEqual(("battlefield", 0), (defender.zone, defender.marked_damage))
                self.replay(game, load=True)

    def test_blocked_damage_uses_power_just_before_phasing_but_rechecks_the_recipient(self):
        from quorune.creature_power_damage_model import OCCURRENCE_POWER_DAMAGE_CONTEXT
        from quorune.rules.source_blocked_combat import assignment_suppressed

        # CR 509.3c, 113.7a, 608.2b,h and 702.26b,d,g. Phasing changes no
        # incarnation. The absent dealer can still deal damage through its
        # pending trigger, whereas an absent sole target stops resolution.
        for index, phased in enumerate(("attacker", "enchanted attacker", "recipient")):
            with self.subTest(phased=phased):
                game = self.session(76155530 + index)
                enchanted = phased == "enchanted attacker"
                body = self.add(game.engine, "Grizzly Bears" if enchanted else "Laccolith Whelp")
                body.acquired_control_turn_count = -1
                original = body.logical_object_id
                source = body
                if enchanted:
                    source = self.add(game.engine, "Laccolith Rig", seat="C")
                    attach_objects(game.state.cards, source, body, source_timestamp=source.zone_timestamp,
                                   players=game.state.players)
                blocker = self.add(game.engine, "Ornithopter", seat="B")
                victim = self.add(game.engine, "Laccolith Titan", seat="D")
                growth = self.add(game.engine, "Giant Growth", zone="hand")
                phase = self.add(game.engine, "Reality Ripple", seat="B", zone="hand")
                self.add(game.engine, "Forest")
                for n in range(2):
                    self.add(game.engine, "Island", seat="B", ref=f"phase-island-{n}")
                scenario.prepare_checkpoint(self, game, source, growth, phase)
                self.declare_power_block(game, body, [blocker])
                chooser = "C" if enchanted else "A"
                self.target(game, chooser, [victim.ref])
                trigger, = game.state.stack
                self.assertEqual(source.object_id, trigger.source_object_id)
                start = 2 if enchanted else 1
                self.assertEqual(start, trigger.context[OCCURRENCE_POWER_DAMAGE_CONTEXT]["power"])
                self.cast(game, "A", growth, [body.ref])
                self.resolve_top(game)
                self.assertEqual(start + 3, game.engine._numeric_stat(body.object_id, "power"))
                subject = victim if phased == "recipient" else body
                self.cast(game, "B", phase, [subject.ref])
                self.resolve_top(game)
                self.assertTrue(game.state.cards[subject.object_id].phased_out)
                self.assertEqual(original, game.state.cards[body.object_id].logical_object_id)
                if phased == "recipient":
                    self.assertIsNone(self.resolve(game))
                    self.assertFalse(assignment_suppressed(game.state.cards[body.object_id]))
                    self.assertEqual(0, game.state.cards[victim.object_id].marked_damage)
                else:
                    self.assertNotIn(body.object_id, game.state.combat.attackers)
                    self.assertTrue(game.state.cards[source.object_id].phased_out)
                    trigger, = game.state.stack
                    snapshot = trigger.context[OCCURRENCE_POWER_DAMAGE_CONTEXT]
                    self.assertEqual(original, snapshot["source"]["logical_object_id"])
                    pending = self.resolve(game)
                    self.assertEqual(("semantic.choice", [chooser]), (pending.kind, pending.actors))
                    game = self.replay(game, load=True)
                    self.assertEqual(0, game.state.cards[victim.object_id].marked_damage)
                    scenario.accepted_action(self, game.act, "pilot:" + chooser,
                                             {"action_id": "choose", "choice": "apply"})
                    self.assertEqual("declare_blockers", game.state.step)
                    self.assertEqual(start + 3, game.state.cards[victim.object_id].marked_damage)
                    self.assertEqual(start + 3, snapshot["power"])
                self.replay(game, load=True)

    def test_returned_attacker_uses_last_public_power_without_disclosing_hand(self):
        game = self.session(76155512)
        source = self.add(game.engine, "Laccolith Whelp")
        source.acquired_control_turn_count = -1
        original = source.logical_object_id
        blocker = self.add(game.engine, "Grizzly Bears", seat="B")
        victim = self.add(game.engine, "Laccolith Titan", seat="C")
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        bounce = self.add(game.engine, "Unsummon", zone="hand")
        self.add(game.engine, "Forest")
        self.add(game.engine, "Island")
        scenario.prepare_checkpoint(self, game, source, growth, bounce)
        self.declare_power_block(game, source, [blocker])
        self.target(game, "A", [victim.ref])
        self.cast(game, "A", growth, [source.ref])
        self.resolve_top(game)
        self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
        self.cast(game, "A", bounce, [source.ref])
        self.resolve_top(game)

        def check_private_hand():
            returned = game.state.cards[source.object_id]
            self.assertEqual("hand", returned.zone)
            self.assertNotEqual(original, returned.logical_object_id)
            hand = game.packet("pilot:A", full=True)["state"]["players"]["A"]["hand"]
            self.assertIn(returned.ref, {card["id"] for card in hand})
            for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                packet = game.packet(viewer, full=True)
                player = packet["state"]["players"]["A"]
                self.assertEqual(len(hand), player["hand_n"])
                self.assertNotIn("hand", player)
                # Returning a public attacker preserves each player's knowledge
                # of that one card. The rest of the hand stays private.
                if viewer == "spectator":
                    self.assertNotIn("known_hand", player)
                else:
                    self.assertEqual(
                        [{"id": returned.ref, "cid": "b16b10ec", "n": "Laccolith Whelp"}],
                        player["known_hand"],
                    )
                # Players who know the card cannot inspect its new object.
                self.assertNotIn(returned.logical_object_id, json.dumps(packet))
                self.assertNotIn("occurrence_power_damage_lki", json.dumps(packet))

        check_private_hand()
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        check_private_hand()
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertEqual(4, game.state.cards[victim.object_id].marked_damage)
        check_private_hand()
        self.replay(game, load=True)

    def test_moved_rig_rebinding_damage_to_new_creature_is_detected(self):
        from quorune import creature_power_damage
        from quorune.rules.source_blocked_combat import assignment_suppressed

        source_value = creature_power_damage._source_value

        def accept(rebind):
            game, source, rig, new_body, _, victims = self.move_rig_after_block()
            self.assertEqual("semantic.choice", self.resolve(game).kind)

            def resolve_source(host, *, ref, lki, public_only=False):
                self.assertEqual(source.ref, ref)
                if rebind:
                    ref = host.state.cards[host.state.cards[rig.object_id].attached_to].ref
                    lki = None
                return source_value(host, ref=ref, lki=lki, public_only=public_only)

            with patch.object(creature_power_damage, "_source_value", autospec=True, side_effect=resolve_source) as lookup:
                scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "choose", "choice": "apply"})
                lookup.assert_called()
            # Inspect Rig alone, before the Whelp's own ability can hide a wrong assignment.
            return (game.state.cards[victims[1].object_id].marked_damage,
                    assignment_suppressed(game.state.cards[source.object_id]),
                    assignment_suppressed(game.state.cards[new_body.object_id]))

        self.assertEqual((4, True, False), accept(False))
        self.assertEqual((2, False, True), accept(True))

    def test_blocked_power_damage_replaces_both_assignments_only_if_accepted(self):
        for accept in (True, False):
            with self.subTest(accept=accept):
                game = self.session(76155500 + int(accept))
                source = self.add(game.engine, "Laccolith Grunt")
                source.acquired_control_turn_count = -1
                source.temporary_keywords.append("Double strike")
                blockers = [self.add(game.engine, "Laccolith Titan", seat="B", ref=f"titan-{i}") for i in range(2)]
                other = self.add(game.engine, "Laccolith Warrior", seat="C")
                scenario.prepare_checkpoint(self, game, source)
                self.declare_power_block(game, source, blockers)
                self.target(game, "A", [other.ref])
                self.assertEqual(1, len(game.state.stack))
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                game = self.replay(game, load=True)
                projector = StateProjector(self.db, game.state)
                self.assertIsNotNone(projector._decision("pilot:A"))
                for seat in "BCD":
                    self.assertIsNone(projector._decision("pilot:" + seat))
                before = authoritative_state_hash(game.state)
                command = {"action_id": "choose", "choice": "apply" if accept else "decline"}
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual(2 if accept else 0, game.state.cards[other.object_id].marked_damage)
                attacker = game.state.cards[source.object_id]
                if accept:
                    self.until(game, lambda s: s.state.phase == "postcombat_main")
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                    self.assertEqual([0, 0], [game.state.cards[c.object_id].marked_damage for c in blockers])
                else:
                    self.until(game, lambda s: s.state.pending_decision and s.state.pending_decision.kind == "combat.damage")
                    self.assertTrue(game.engine._assigns_combat_damage_this_step(attacker))
                self.replay(game, load=True)

    def test_spell_block_without_a_blocking_creature_still_offers_the_attackers_power(self):
        game = self.session(76155505)
        source = self.add(game.engine, "Laccolith Titan")
        source.acquired_control_turn_count = -1
        victim = self.add(game.engine, "Grizzly Bears", seat="D")
        curtain = self.add(game.engine, "Curtain of Light", seat="B", zone="hand")
        for i in range(2):
            self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"curtain-mana-{i}")
        scenario.prepare_checkpoint(self, game, source, curtain)
        self.attack(game, [(source, "B")])
        self.until(game, lambda s: s.state.step == "declare_blockers" and s.state.combat.blockers_declared)
        self.cast(game, "B", curtain, [source.ref])
        self.resolve_top(game)
        self.assertEqual([], game.state.combat.blockers[source.object_id])
        self.target(game, "A", [victim.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.replay(game, load=True)

    def move_rig_after_block(self):
        game = self.session(76155502)
        source = self.add(game.engine, "Laccolith Whelp")
        source.acquired_control_turn_count = -1
        rig = self.add(game.engine, "Laccolith Rig", seat="C")
        mover = self.add(game.engine, "Workshop Redistribution", seat="C", zone="hand")
        self.add(game.engine, "Generic Bound Plains", seat="C")
        new_body = self.add(game.engine, "Grizzly Bears", seat="C")
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="rig-blocker")
        victims = [self.add(game.engine, "Laccolith Titan", seat="D", ref=f"victim-{i}") for i in range(2)]
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        self.add(game.engine, "Forest")
        attach_objects(game.state.cards, rig, source, source_timestamp=rig.zone_timestamp, players=game.state.players)
        scenario.prepare_checkpoint(self, game, source, rig, mover, growth)
        self.declare_power_block(game, source, [blocker])
        self.target(game, "A", [victims[0].ref])
        self.target(game, "C", [victims[1].ref])
        self.assertEqual(["A", "C"], [item.controller for item in game.state.stack])
        self.cast(game, "A", growth, [source.ref])
        self.resolve_top(game)
        self.cast(game, "C", mover)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["C"]), (pending.kind, pending.actors))
        scenario.accepted_action(self, game.act, "pilot:C", {"action_id": "choose", "card": new_body.ref})
        self.assertEqual(new_body.object_id, game.state.cards[rig.object_id].attached_to)
        return game, source, rig, new_body, blocker, victims

    def test_rig_moves_but_both_controllers_keep_the_original_attacker_and_live_power(self):
        game, source, _, new_body, blocker, victims = self.move_rig_after_block()
        for seat, victim in zip(("C", "A"), reversed(victims)):
            pending = self.resolve(game)
            self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
            scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "choice": "apply"})
            self.assertEqual(4, game.state.cards[victim.object_id].marked_damage)
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(0, game.state.cards[blocker.object_id].marked_damage)
        self.assertEqual(2, game.state.cards[source.object_id].marked_damage)
        from quorune.rules.source_blocked_combat import assignment_suppressed
        self.assertTrue(assignment_suppressed(game.state.cards[source.object_id]))
        self.assertFalse(assignment_suppressed(game.state.cards[new_body.object_id]))
        self.until(game, lambda s: s.state.active_player == "B")
        self.assertFalse(assignment_suppressed(game.state.cards[source.object_id]))
        self.replay(game, load=True)

    def test_accepting_zero_power_damage_still_skips_assignment_after_growth(self):
        game = self.session(76155506)
        source = self.add(game.engine, "Ornithopter")
        source.acquired_control_turn_count = -1
        blocker = self.add(game.engine, "Ornithopter", seat="B", ref="blocking-thopter")
        rig = self.add(game.engine, "Laccolith Rig")
        growth = self.add(game.engine, "Giant Growth", zone="hand")
        self.add(game.engine, "Forest")
        attach_objects(game.state.cards, rig, source, source_timestamp=rig.zone_timestamp, players=game.state.players)
        scenario.prepare_checkpoint(self, game, source, rig, growth)
        self.declare_power_block(game, source, [blocker])
        self.target(game, "A", [blocker.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
        self.assertEqual(0, game.state.cards[blocker.object_id].marked_damage)
        self.cast(game, "A", growth, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.engine._numeric_stat(source.object_id, "power"))
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual("battlefield", game.state.cards[blocker.object_id].zone)
        self.assertEqual(0, game.state.cards[blocker.object_id].marked_damage)
        self.replay(game, load=True)

    def test_lost_target_leaves_normal_combat_and_blinked_attacker_uses_last_power(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game = self.session(76155503 + int(blink))
                source = self.add(game.engine, "Laccolith Whelp" if blink else "Laccolith Warrior")
                source.acquired_control_turn_count = -1
                blocker = self.add(game.engine, "Laccolith Titan", seat="B")
                other = self.add(game.engine, "Laccolith Titan", ref="idle-titan")
                response = self.add(game.engine, "Cloudshift", zone="hand")
                self.add(game.engine, "Generic Bound Plains")
                if blink:
                    growth = self.add(game.engine, "Giant Growth", zone="hand")
                    self.add(game.engine, "Forest")
                    self.assert_closed(game, growth)
                scenario.prepare_checkpoint(self, game, source, response)
                self.declare_power_block(game, source, [blocker])
                self.target(game, "A", [other.ref])
                if blink:
                    self.cast(game, "A", growth, [source.ref])
                    self.resolve_top(game)
                    self.assertEqual(4, game.engine._numeric_stat(source.object_id, "power"))
                self.cast(game, "A", response, [source.ref if blink else other.ref])
                self.resolve_top(game)
                if blink:
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
                    self.assertEqual(1, game.engine._numeric_stat(source.object_id, "power"))
                    self.assertEqual(4, game.state.cards[other.object_id].marked_damage)
                    self.assertTrue(game.engine._assigns_combat_damage_this_step(game.state.cards[source.object_id]))
                else:
                    self.assertIsNone(self.resolve(game))
                    self.until(game, lambda s: s.state.phase == "postcombat_main")
                    self.assertEqual(3, game.state.cards[blocker.object_id].marked_damage)
                    self.assertEqual(0, game.state.cards[other.object_id].marked_damage)
                self.replay(game, load=True)

    def test_blocked_power_owner_withdrawals_deny_compilation_and_stripped_bindings(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        keys = ("trigger.event.normalized_public_action", "effect.choice.optional_fixed",
                "resolution.event_object.fixed_result", "combat.damage.participation.strike_steps",
                "damage.source.event_object_current_or_lki", "damage.creature_power.fixed_interaction",
                "target.revalidate_resolution")
        aura = "attachment.reference.current_or_lki"
        originals = []
        for name, oid, *_ in BLOCKED_DAMAGE_CARDS:
            card = self.db.by_oracle_id(oid)
            compiled = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
            self.assertEqual("exact", compiled.status, compiled.material_residuals)
            bound, semantics = register_card(self.db, self.registry, name)
            self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
            trigger, = (p for p in semantics.programs_for_oracle(oid) if p.event == "creature.becomes_blocked")
            self.assertTrue(set(keys) <= set(trigger.capability_dependencies))
            self.assertEqual(name == "Laccolith Rig", aura in trigger.capability_dependencies)
            originals.append((card, trigger))

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for key in (*keys, aura):
            changed = deepcopy(raw)
            next(row for row in changed["capabilities"] if row["id"] == key).update(
                status="blocked", blockers=["Blocked power damage authority withdrawn"])
            withdrawn = build_verified_capability_registry(
                changed, declaration_source=declarations, discovered_test_ids=known)
            reason = "status:" + key + ":blocked"
            self.assertIn(reason, withdrawn.closure((key,), profile=PROFILE).blockers)
            control, _ = register_card(self.db, withdrawn, "Grizzly Bears")
            self.assertTrue(control["strict_capability_ready"], control["blockers"])
            for card, trigger in originals:
                with self.subTest(owner=key, card=card.name):
                    denied = compile_oracle_card(card, capability_registry=withdrawn, capability_profile=PROFILE)
                    if key == aura and card.name != "Laccolith Rig":
                        self.assertEqual("exact", denied.status, denied.material_residuals)
                        continue
                    self.assertNotEqual("exact", denied.status)
                    failures = {b for r in denied.material_residuals for b in r.blockers}
                    self.assertTrue({reason, "capability:" + reason} & failures, failures)
                    self.assertFalse(any("unverified" in b for b in failures), failures)
                    deps = tuple(k for k in trigger.capability_dependencies if k != key)
                    altered = replace(trigger, capability_dependencies=deps,
                                      capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                    result = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
                    self.assertFalse(result["strict"], result)
                    self.assertIn("capability:undeclared_runtime_dependency:" + key, result["blockers"])

    def test_blocked_power_damage_choice_live_attacker_and_assignment_mutants_are_killed(self):
        from quorune import creature_power_damage
        from quorune.rules import source_blocked_combat
        from quorune.semantic_choices.optional_effect import OptionalEffectHandler

        def accept():
            game = self.session(76155509)
            body = self.add(game.engine, "Laccolith Grunt")
            body.acquired_control_turn_count = -1
            blocker = self.add(game.engine, "Grizzly Bears", seat="B")
            victim = self.add(game.engine, "Laccolith Titan", seat="C")
            growth = self.add(game.engine, "Giant Growth", zone="hand")
            self.add(game.engine, "Forest")
            scenario.prepare_checkpoint(self, game, body, growth)
            self.declare_power_block(game, body, [blocker])
            self.target(game, "A", [victim.ref])
            self.cast(game, "A", growth, [body.ref])
            self.resolve_top(game)
            self.assertEqual(5, game.engine._numeric_stat(body.object_id, "power"))
            self.assertEqual("semantic.choice", self.resolve(game).kind)
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
            return (game.state.cards[victim.object_id].marked_damage,
                    game.engine._assigns_combat_damage_this_step(game.state.cards[body.object_id]))

        complete = OptionalEffectHandler.complete
        source_value = creature_power_damage._source_value

        def drop_choice(handler, continuation, response, query):
            result = complete(handler, continuation, response, query)
            return replace(result, prepend_effects=())

        def freeze_power(host, *, ref, lki, public_only=False):
            _, snapshot = source_value(host, ref=ref, lki=lki, public_only=public_only)
            return 2, snapshot  # Ignore the +3/+3 response after the occurrence.

        def verify(outcome):
            self.assertEqual((5, False), outcome, "blocked attacker outcome")

        verify(accept())
        for owner, symbol, mutant, outcome in (
            (OptionalEffectHandler, "complete", drop_choice, (0, True)),
            (creature_power_damage, "_source_value", freeze_power, (2, False)),
            (source_blocked_combat, "suppress_assignment", lambda state, snapshot: None, (5, True)),
        ):
            with self.subTest(mutant=symbol), patch.object(owner, symbol, autospec=True, side_effect=mutant) as changed:
                observed = accept()
                changed.assert_called()
                self.assertEqual(outcome, observed)
                with self.assertRaisesRegex(AssertionError, "blocked attacker outcome"):
                    verify(observed)

    def blocked(self, name, seed, *, reply=None, seat="B"):
        game = self.session(seed)
        source = self.add(game.engine, name)
        source.acquired_control_turn_count = -1
        blockers = [self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"blocked-witness-{i}") for i in range(2)]
        private = self.add(game.engine, "Murder", seat="D", zone="hand", ref="other-private-hand")
        response = None
        if reply is not None:
            response = self.add(game.engine, reply, seat="A" if reply == "Cloudshift" else seat, zone="hand")
            mana = "Generic Bound Plains" if reply == "Cloudshift" else "Island"
            self.add(game.engine, mana, seat=response.controller)
            self.assert_closed(game, response)
        scenario.prepare_checkpoint(self, game, source)
        self.attack(game, [(source, seat)])
        self.until(game, lambda s: s.state.pending_decision is not None and s.state.pending_decision.kind == "combat.blockers")
        command = {"action_id": "block", "blocks": {blocker.ref: source.ref for blocker in blockers}}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        items = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(1, len(items))
        self.assertEqual("creature.becomes_blocked", items[0].context["event"])
        self.assertEqual(seat, items[0].context["defending_player"])
        return game, source, response, private

    def test_blocked_assignment_survives_extra_combat_and_expires_at_cleanup(self):
        from quorune.rules.main_phase_combat_model import MainPhaseCombatInstruction
        from quorune.rules.source_blocked_combat import ASSIGNMENT_MARKER

        game = self.session(76155520)
        source = self.add(game.engine, "Laccolith Warrior")
        source.temporary_keywords.append("Vigilance")
        ally = self.add(game.engine, "Laccolith Whelp")
        blocker = self.add(game.engine, "Grizzly Bears", seat="B")
        target = self.add(game.engine, "Laccolith Titan", seat="C")
        source.acquired_control_turn_count = ally.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        # Insert one combat before the normal one. Vigilance keeps the same
        # attacker available for both declarations and the following turn's block.
        self.assertTrue(game.engine.turn_steps.schedule_fixed_combats_after_main(
            "A", source="extra", instruction=MainPhaseCombatInstruction.ENTRY_UNTAP_AND_OWN_MAIN_COMBAT,
        ))
        self.checkpoint(game)
        turn = game.state.current_turn.turn_id
        incarnation = source.logical_object_id
        self.declare_power_block(game, source, [blocker])
        first = game.state.combat.damage_sequence_id
        self.target(game, "A", [target.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choice": "apply"})
        self.until(game, lambda s: s.state.step == "end_combat")
        self.assertEqual(3, game.state.cards[target.object_id].marked_damage)
        self.assertEqual(0, game.state.cards[blocker.object_id].marked_damage)
        self.assertEqual(2, game.state.cards[source.object_id].marked_damage)
        game = self.replay(game, load=True)
        life = game.state.players["B"].life
        self.attack(game, [(source, "B"), (ally, "B")])
        self.assertEqual(turn, game.state.current_turn.turn_id)
        self.assertNotEqual(first, game.state.combat.damage_sequence_id)
        self.assertIn(source.object_id, game.state.combat.attackers)
        current = game.state.cards[source.object_id]
        self.assertEqual(incarnation, current.logical_object_id)
        self.assertEqual(incarnation, current.annotations["until_end_of_turn"][ASSIGNMENT_MARKER])
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual(life - 1, game.state.players["B"].life)
        game = self.replay(game, load=True)

        self.until(game, lambda s: s.state.pending_decision and s.state.pending_decision.kind == "combat.attackers")
        self.assertNotEqual(turn, game.state.current_turn.turn_id)
        self.assertEqual("B", game.state.active_player)
        current = game.state.cards[source.object_id]
        self.assertEqual(incarnation, current.logical_object_id)
        self.assertNotIn(ASSIGNMENT_MARKER, current.annotations.get("until_end_of_turn") or {})
        self.assertEqual(0, current.marked_damage)
        scenario.accepted_action(self, game.act, "pilot:B", {
            "action_id": "attack", "attackers": {blocker.ref: "A"},
        })
        self.until(game, lambda s: s.state.pending_decision and s.state.pending_decision.kind == "combat.blockers")
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "block", "blocks": {source.ref: blocker.ref},
        })
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)
        self.assertEqual(2, game.state.cards[source.object_id].marked_damage)
        self.replay(game, load=True)

    def test_prevented_blocked_damage_resumes_once_before_suppressing_assignment(self):
        from quorune.damage_prevention import (
            DamageModifierDuration, DamagePreventionShield, DamageSubject, PreventionMode,
        )
        from quorune.rules.source_blocked_combat import ASSIGNMENT_MARKER

        game = self.session(76155521)
        source = self.add(game.engine, "Laccolith Grunt")
        source.acquired_control_turn_count = -1
        blocker = self.add(game.engine, "Laccolith Whelp", seat="B")
        target = self.add(game.engine, "Laccolith Titan", seat="C")
        target.counters["shield"] = 1
        finite = DamagePreventionShield(
            shield_id="finite", source_id="effect:finite", controller="C",
            subject=DamageSubject(ref="*", kind="any", controller="C"),
            mode=PreventionMode.AMOUNT, remaining=2,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=game.state.turn_sequence,
        )
        game.state.damage_prevention_shields.append(finite)
        scenario.prepare_checkpoint(self, game, source)
        incarnation = source.logical_object_id
        self.declare_power_block(game, source, [blocker])
        self.target(game, "A", [target.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        apply = {"action_id": "choose", "choice": "apply"}
        scenario.accepted_action(self, game.act, "pilot:A", apply)
        game = self.replay(game, load=True)
        pending = game.state.pending_decision
        self.assertEqual(("replacement.order", ["C"]), (pending.kind, pending.actors))
        current = game.state.cards[source.object_id]
        self.assertNotIn(ASSIGNMENT_MARKER, current.annotations.get("until_end_of_turn") or {})
        self.assertEqual([finite], game.state.damage_prevention_shields)
        self.assertEqual(1, game.state.cards[target.object_id].counters["shield"])
        self.assertEqual(0, game.state.cards[target.object_id].marked_damage)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", apply).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        options = game.packet("pilot:C", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(2, len(options))
        self.assertIn(finite.effect_id, [option["id"] for option in options])
        scenario.accepted_action(self, game.act, "pilot:C", {
            "action_id": "choose", "choices": {"replacement": finite.effect_id},
        })
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], game.state.damage_prevention_shields)
        self.assertEqual(1, game.state.cards[target.object_id].counters["shield"])
        self.assertEqual(0, game.state.cards[target.object_id].marked_damage)
        current = game.state.cards[source.object_id]
        self.assertEqual(incarnation, current.logical_object_id)
        self.assertEqual(incarnation, current.annotations["until_end_of_turn"][ASSIGNMENT_MARKER])
        game = self.replay(game, load=True)
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        self.assertEqual("battlefield", game.state.cards[blocker.object_id].zone)
        self.assertEqual(0, game.state.cards[blocker.object_id].marked_damage)
        self.assertEqual(1, game.state.cards[source.object_id].marked_damage)
        self.replay(game, load=True)

    def test_actual_duskworker_group_block_creates_one_shield_and_lethal_damage_consumes_it(self):
        game, source, _, _ = self.blocked("Duskworker", 76155410)
        self.assertEqual(0, game.state.cards[source.object_id].regeneration_shields)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertIn(source.object_id, game.state.combat.attackers)
        self.assertEqual(1, current.regeneration_shields)
        self.assertEqual(0, current.marked_damage)

        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.damage")
        blocker_id = game.state.combat.blockers[source.object_id][0]
        result = scenario.accepted_action(self, game.act, "pilot:A", {"a": "dmg", "assignments": [
            {"source": source.ref, "target": game.state.cards[blocker_id].ref, "amount": 2},
        ]})
        self.until(game, lambda s: s.state.phase == "postcombat_main")
        current = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", True, 0, 0, None),
            (current.zone, current.tapped, current.marked_damage, current.regeneration_shields, current.attacking))
        self.assertEqual([40] * 4, [game.state.players[seat].life for seat in "ABCD"])
        self.replay(game, load=True)

    def test_actual_duskworker_cannot_regenerate_its_new_incarnation_after_blink(self):
        game, source, blink, _ = self.blocked("Duskworker", 76155411, reply="Cloudshift")
        original = source.logical_object_id
        self.cast(game, "A", blink, [source.ref])
        self.resolve_top(game)
        current = game.state.cards[source.object_id]
        self.assertNotEqual(original, current.logical_object_id)
        self.assertNotIn(source.object_id, game.state.combat.attackers)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, game.state.cards[source.object_id].regeneration_shields)
        self.replay(game, load=True)

    def test_actual_official_discards_one_from_the_defender_after_its_source_leaves(self):
        game, source, bounce, private = self.blocked("Corrupt Official", 76155412, reply="Unsummon")
        for object_id in game.state.players["B"].zones["hand"]:
            ref = game.state.cards[object_id].ref
            for viewer in "ACD":
                self.assertNotIn(ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
        self.cast(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        before = {seat: set(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
        grave_before = set(game.state.players["B"].zones["graveyard"])
        self.assertIsNone(self.resolve(game))
        discarded = before["B"].difference(game.state.players["B"].zones["hand"])
        self.assertEqual(1, len(discarded))
        self.assertEqual(discarded, set(game.state.players["B"].zones["graveyard"]) - grave_before)
        for viewer in "ACD":
            self.assertEqual(before[viewer], set(game.state.players[viewer].zones["hand"]))
        for viewer in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + viewer, full=True)))
        self.replay(game, load=True)

    def test_actual_departed_defender_leaves_the_random_discard_empty(self):
        game, _, _, _ = self.blocked("Corrupt Official", 76155413, seat="C")
        self.priority(game, "C")
        result = game.act("pilot:C", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        self.assertNotIn("C", game.engine.active_seats)
        before = {seat: set(game.state.players[seat].zones["hand"]) for seat in "ABD"}
        self.assertIsNone(self.resolve(game))
        self.assertFalse(game.state.game_over)
        self.assertFalse(game.state.stack)
        self.assertEqual(before, {seat: set(game.state.players[seat].zones["hand"]) for seat in "ABD"})
        self.replay(game, load=True)

    def test_excluding_the_random_owner_blocks_the_compound_original(self):
        with patch("quorune.random_discard.random_discard_node_capabilities", return_value=()):
            result, _ = register_card(self.db, self.registry, "Corrupt Official")
            other, _ = register_card(self.db, self.registry, "Duskworker")
        self.assertFalse(result["strict_capability_ready"], result)
        self.assertTrue(other["strict_capability_ready"], other["blockers"])

    def test_verified_result_owner_withdrawals_block_only_dependent_complete_originals(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document
        from scripts.update_capability_evidence import discover_tests

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())
        for cap, blocked in ((REGENERATION, ORIGINALS), (RANDOM, ("Corrupt Official",))):
            with self.subTest(cap=cap):
                changed = deepcopy(raw)
                next(row for row in changed["capabilities"] if row["id"] == cap).update(
                    status="blocked", blockers=["Blocked-attacker consequence withdrawn"])
                registry = build_verified_capability_registry(changed, declaration_source=declarations, discovered_test_ids=known)
                closure = registry.closure((cap,), profile=PROFILE)
                self.assertIn("status:" + cap + ":blocked", closure.blockers)
                self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
                for name in ORIGINALS:
                    ready, _ = register_card(self.db, registry, name)
                    self.assertEqual(name not in blocked, ready["strict_capability_ready"], (name, ready["blockers"]))
                other, _ = register_card(self.db, registry, "Grizzly Bears")
                self.assertTrue(other["strict_capability_ready"], other["blockers"])
