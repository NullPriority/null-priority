"""Keyword boundaries exercised through existing multiplayer fixtures."""

from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import test_awaken_casting as awaken
import test_cipher_native as cipher
import test_command_zone_rules as command_zone
import test_extort_rules as extort
import test_fixed_casting_surface as casting
import test_fixed_counter_keyword_activations as counters
import test_fixed_keyword_event_effects as events
import test_fuse_rules as fuse
import test_myriad_keyword_composition as myriad
import test_tribute_entry as tribute
from common import ROOT
from quorune.carddb import CardDatabase
from quorune.compiler.generated_program_identity import generated_ability_id
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from quorune.cipher_model import CipherEncoding
from quorune.rules.cipher import current_cipher_encoding, reconcile_cipher_links
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.record import authoritative_state_hash


@contextmanager
def witness(case):
    # Compose existing fixture APIs without rediscovering inherited tests.
    case.setUpClass()
    try:
        yield case()
    finally:
        try:
            case.tearDownClass()
        finally:
            case.doClassCleanups()


class KeywordBoundaryTests(unittest.TestCase):
    def reject_unchanged(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_fuse_partial_payment_cannot_silently_choose_a_half(self):
        # 702.102a-d. Both one-half prices would be affordable individually.
        with witness(fuse.FuseTests) as scene:
            game = scene.session(70210201)
            source = scene.add(game.engine, "Alive // Well", zone="hand")
            scene.prepare(game, mana={"C": 3, "G": 1, "W": 1})
            scene.checkpoint(game)
            row = scene.cast_row(game, source)
            self.assertEqual("fuse", row["cast_method"])
            self.assertEqual("{3}{G}{W}", row["cost"])
            action = row["id"]
            for payment in ({"W": 1}, {"C": 3, "G": 1}):
                self.reject_unchanged(game, "A", {
                    "action_id": action, "pay": "manual", "payment": payment, "targets": []
                })
            scene.cast(game, source, {"C": 3, "G": 1, "W": 1})
            game = scene.replay(game, load=True)
            self.assertEqual(1, len(game.state.stack))
            data = game.engine._effective_card_data(game.state.cards[source.object_id])
            self.assertEqual(("Alive // Well", 5, {"W", "G"}),
                             (data["name"], data["mana_value"], set(data["colors"])))
            before = game.state.players["A"].life
            self.assertIsNone(scene.resolve(game))
            self.assertEqual(before + 2, game.state.players["A"].life)
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
            scene.replay(game, load=True)

    def test_extort_rejects_unavailable_hybrid_branch_then_resolves_once(self):
        # 702.101a. A valid hybrid color alone does not confer payment authority.
        with witness(extort.ExtortRuntimeTests) as scene:
            for available, missing in (("W", "B"), ("B", "W")):
                with self.subTest(available=available):
                    game, _ = scene.begin(70210101, {available: 1})
                    self.reject_unchanged(game, "A", {"action_id": "choose", "pay": missing})
                    self.assertEqual(1, game.state.players["A"].mana_pool[available])
                    self.assertEqual([40] * 4, [game.state.players[p].life for p in "ABCD"])
                    result = game.act("pilot:A", {"action_id": "choose", "pay": available})
                    self.assertTrue(result.ok, result.summary)
                    scene.resolve(game)
                    self.assertEqual([43, 39, 39, 39], [game.state.players[p].life for p in "ABCD"])
                    self.assertEqual(0, game.state.players["A"].mana_pool[available])
                    scene.replay(game, load=True)

    def test_awaken_target_cannot_cross_between_price_choices(self):
        # 702.113a-b. Keep mana, priority and land availability identical.
        with witness(awaken.AwakenNativeTests) as scene:
            for paid in (True, False):
                with self.subTest(paid=paid):
                    game, source, land, foreign, private = scene.coastal({"C": 5, "U": 1})
                    scene.priority(game, "A")
                    row = scene.action(game, "A", source)
                    ordinary = next(o["id"] for o in row["cost_options"] if o["id"] != "awaken")
                    command = {"action_id": row["id"], "pay": "auto"}
                    self.reject_unchanged(game, "A", dict(command, cost_option="awaken", targets=[]))
                    self.reject_unchanged(game, "A", dict(command, cost_option="awaken", targets=[foreign.ref]))
                    self.reject_unchanged(game, "A", dict(command, cost_option=ordinary, targets=[land.ref]))
                    item = scene.cast_awaken(game, source, [land.ref] if paid else [], paid=paid)
                    self.assertEqual(6 if paid else 4, item.context["mana_spent_total"])
                    self.assertIsNone(scene.resolve(game))
                    for target, animated in ((land, paid), (foreign, False)):
                        card = game.state.cards[target.object_id]
                        data = game.engine._effective_card_data(card)
                        types, subtypes, _ = game.engine._type_parts(data["type_line"])
                        self.assertIn("land", types)
                        self.assertEqual(animated, "creature" in types)
                        self.assertEqual(4 if animated else 0, card.counters.get("+1/+1", 0))
                        if animated:
                            self.assertIn("elemental", subtypes)
                            self.assertIn("haste", {key.casefold() for key in data["keywords"]})
                    scene.finish(game, private)

    def test_counter_activation_costs_precede_resolution_only_at_sorcery_speed(self):
        # 702.97a and 702.107a. Distinguish paying the cost from receiving counters.
        with witness(counters.FixedCounterKeywordRuntimeTests) as scene:
            for name, zone, amount in (("Abzan Battle Priest", "battlefield", 1),
                                       ("Deadbridge Goliath", "graveyard", 5)):
                with self.subTest(name=name):
                    game = scene.session(70209701)
                    source, target, ability = scene.stage_keyword(
                        game, name=name, source_zone=zone, ref="keyword-source"
                    )
                    command = {"action_id": f"activate:{source.ref}:{ability.ability_id}"}
                    if ability.target_schema is not None:
                        command["targets"] = [target.ref]
                    scene.prepare_priority(game, stack_items=(scene.ordinary_stack_item(visibility=["A", "B"]),))
                    self.assertNotIn(command["action_id"], scene.action_ids(game))
                    self.reject_unchanged(game, "A", command)
                    scene.prepare_priority(game)
                    self.assertIn(command["action_id"], scene.action_ids(game))
                    self.reject_unchanged(game, "B", command)
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                    current = game.state.cards[source.object_id]
                    if zone == "graveyard":
                        self.assertEqual("exile", current.zone)
                    else:
                        self.assertTrue(current.tapped)
                    self.assertEqual(0, game.state.cards[target.object_id].counters.get("+1/+1", 0))
                    self.assertEqual(1, len(game.state.stack))
                    scene.pass_until(game, lambda: not game.state.stack)
                    self.assertEqual(amount, game.state.cards[target.object_id].counters.get("+1/+1", 0))

    def test_tribute_resumes_with_selected_last_opponent_only(self):
        # 702.104a-b. A reload between choices must preserve the selected payer.
        with witness(tribute.TributeEntryNativeTests) as scene:
            for paid in (False, True):
                with self.subTest(paid=paid):
                    game, source, private = scene.scene("Pharagax Giant")
                    scene.begin_entry(game, source, opponent="D")
                    game = scene.replay(game, load=True)
                    choice = scene.option(game, "D", decline=not paid)
                    self.reject_unchanged(game, "B", {"action_id": "choose", "replacement": choice["id"]})
                    scene.choose(game, "D", choice)
                    self.assertIsNone(scene.resolve(game))
                    giant = game.state.cards[source.object_id]
                    self.assertEqual("battlefield", giant.zone)
                    self.assertEqual(2 if paid else 0, giant.counters.get("+1/+1", 0))
                    self.assertEqual([40] + [40 if paid else 35] * 3,
                                     [game.state.players[p].life for p in "ABCD"])
                    scene.finish(game, private)

    def test_exploit_cannot_sacrifice_foreign_body_or_commit_two_victims(self):
        # 702.110a-b. Only the resolving controller's one sacrifice earns the result.
        with witness(events.ExploitRuntimeTests) as scene:
            for accept in (False, True):
                with self.subTest(accept=accept):
                    game = scene.session(70211001)
                    source = scene.add(game.engine, "Fell Stinger", zone="hand")
                    own = scene.add(game.engine, "Generic Bound Body", ref="exploit-own")
                    other = scene.add(game.engine, "Generic Bound Body", seat="D", ref="exploit-other")
                    action = scene.ready(game, source, {"B": 1, "C": 2})
                    scene.checkpoint(game)
                    result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("semantic.choice", scene.resolve(game).kind)
                    for refs in ([other.ref], [own.ref, source.ref]):
                        self.reject_unchanged(game, "A", {"action_id": "choose", "cards": refs})
                    result = game.act("pilot:A", {"action_id": "choose", "cards": [own.ref] if accept else []})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                    self.assertEqual("graveyard" if accept else "battlefield", game.state.cards[own.object_id].zone)
                    self.assertEqual("battlefield", game.state.cards[other.object_id].zone)
                    if accept:
                        self.assertEqual("semantic.target", game.state.pending_decision.kind)
                        result = game.act("pilot:A", {"action_id": "choose", "targets": ["D"]})
                        self.assertTrue(result.ok, result.summary)
                    scene.resolve(game)
                    self.assertEqual(38 if accept else 40, game.state.players["D"].life)
                    for viewer in "ABC":
                        self.assertNotIn("hand", game.packet("pilot:" + viewer, full=True)["state"]["players"]["D"])
                    scene.replay(game, load=True)

    def test_ingest_damage_quantity_does_not_multiply_exile(self):
        # 702.115a. Check the precise top card at resolution, not a cached damage-time card.
        with witness(events.FixedKeywordEventEffectRuntimeTests) as scene:
            for combat in (False, True):
                with self.subTest(combat=combat):
                    game = scene.session(70211501, players=4)
                    engine = game.engine
                    source = scene.add_card(engine, seat="A", name="Ingest Event Fixture",
                                            ref="ingest-combat", zone="battlefield")
                    program = scene.register(engine, source)
                    original = {seat: list(game.state.players[seat].zones["library"]) for seat in "ABCD"}
                    events.resolve_damage_batch(engine, (events.damage_proposal(
                        engine, proposal_id="ingest-three", actor="A", source_ref=source.ref,
                        target="D", amount=3, combat=combat, reason="ingest quantity"
                    ),))
                    engine._stabilize()
                    matching = [item for item in game.state.stack if item.semantic_key == program.key]
                    self.assertEqual(int(combat), len(matching))
                    self.assertEqual(original["D"], game.state.players["D"].zones["library"])
                    if combat:
                        engine.move_card(original["D"][-1], "graveyard")
                        scene.resolve_top(engine)
                        self.assertEqual("exile", game.state.cards[original["D"][-2]].zone)
                        self.assertEqual(original["D"][:-2], game.state.players["D"].zones["library"])
                    for seat in "ABC":
                        self.assertEqual(original[seat], game.state.players[seat].zones["library"])

    def choose_scurry_damage_targets(self, scene, game, source, expected):
        # The original and each unblocked copy trigger once on combat damage.
        # Let the native fixture handle blockers, ordering and priority as usual.
        for _ in range(expected):
            scene.until(game, lambda current: getattr(
                current.state.pending_decision, "kind", None
            ) == "semantic.target" or current.state.step == "end_combat")
            self.assertEqual("semantic.target", game.state.pending_decision.kind)
            result = game.act("pilot:A", {"action_id": "choose", "targets": [source.ref]})
            self.assertTrue(result.ok, result.summary)

    def test_myriad_declining_one_instance_creates_no_delayed_cleanup_for_it(self):
        # 702.116a-b. One resolution creates nothing, its sibling creates two.
        with witness(myriad.MyriadKeywordCompositionNativeTests) as scene:
            game = scene.session(70211603)
            source = scene.add(game.engine, "Scurry of Squirrels")
            scene.prepare(game)
            scene.checkpoint(game)
            scene.attack(game, [(source, "B")])
            refs = {item.ref for item in game.state.stack if item.source_object_id == source.object_id}
            self.assertEqual(2, len(refs))
            for option in ("decline", "create"):
                self.assertEqual("semantic.choice", scene.resolve(game).kind)
                command = {"action_id": "choose", "attacking": {"myriad:C": option, "myriad:D": option}}
                self.reject_unchanged(game, "B", command)
                accepted = game.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                if option == "decline":
                    self.assertFalse(game.state.delayed_triggers)
                    self.assertFalse(any(c.is_token for c in game.state.cards.values()))
                    game = scene.replay(game, load=True)
            self.assertEqual("semantic.choice", game.state.pending_decision.kind)
            self.assertFalse(game.state.delayed_triggers)
            self.reject_unchanged(game, "A", {
                "action_id": "choose", "attacking": {"myriad:C:0": "D", "myriad:D:0": "C"},
            })
            targets = {"myriad:C:0": "C", "myriad:D:0": "D"}
            result = game.act("pilot:A", {"action_id": "choose", "attacking": targets})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(scene.resolve(game))
            copies = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
            self.assertEqual(["C", "D"], sorted(c.attacking for c in copies))
            self.assertTrue(all(c.tapped and c.oracle_id == source.oracle_id for c in copies))
            self.assertEqual(1, len(game.state.delayed_triggers))
            cleanup, = game.state.delayed_triggers
            self.assertTrue(cleanup.active and cleanup.once)
            self.assertEqual("A", cleanup.controller)
            self.assertEqual(source.object_id, cleanup.source_object_id)
            self.assertEqual(source.logical_object_id, cleanup.source_logical_object_id)
            self.assertCountEqual([c.object_id for c in copies], cleanup.referred_object_ids)
            self.assertEqual({"phase": "combat", "step": "end_combat"}, cleanup.condition)
            movement, = cleanup.stack_template["context"]["dynamic_effects"]
            self.assertEqual("exile", movement["destination"])
            self.assertCountEqual(
                [(c.ref, c.logical_object_id, c.zone_change_counter) for c in copies],
                [(row["card"], row["expected_object_identity"], row["expected_zone_change_counter"])
                 for row in movement["cards"]],
            )
            game = scene.replay(game, load=True)
            self.assertEqual(cleanup.to_dict(), game.state.delayed_triggers[0].to_dict())
            self.choose_scurry_damage_targets(scene, game, source, 3)
            scene.until(game, lambda current: any(
                item.context.get("delayed_trigger_ref") == cleanup.ref for item in current.state.stack
            ))
            self.assertEqual(3, game.state.cards[source.object_id].counters.get("+1/+1", 0))
            self.assertFalse(game.state.delayed_triggers[0].active)
            item, = [item for item in game.state.stack if item.context.get("delayed_trigger_ref") == cleanup.ref]
            self.assertEqual(source.object_id, item.source_object_id)
            self.assertEqual(source.logical_object_id, item.context["source_logical_object_id"])
            self.assertCountEqual(cleanup.referred_object_ids, item.referred_object_ids)
            self.assertTrue(all(game.state.cards[c.object_id].zone == "battlefield" for c in copies))
            scene.until(game, lambda current: current.state.phase == "postcombat_main")
            self.assertTrue(all(game.state.cards[c.object_id].zone == "outside" for c in copies))
            self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
            scene.replay(game, load=True)

    def test_myriad_both_instances_keep_disjoint_batches_through_stack_resolution(self):
        # CR 702.116a-b, 603.7e. Two independent decisions produce two
        # simultaneous cleanup obligations, not one per token or per combat.
        with witness(myriad.MyriadKeywordCompositionNativeTests) as scene:
            game = scene.session(70211604)
            source = scene.add(game.engine, "Scurry of Squirrels")
            private = scene.add(game.engine, "Counterspell", seat="C", zone="hand")
            scene.prepare(game)
            scene.checkpoint(game)
            scene.attack(game, [(source, "B")])
            batches = {}
            seen = set()
            for index in range(2):
                self.assertEqual("semantic.choice", scene.resolve(game).kind)
                for choices in (
                    {"myriad:C": "create", "myriad:D": "create"},
                    {"myriad:C:0": "C", "myriad:D:0": "D"},
                ):
                    command = {"action_id": "choose", "attacking": choices}
                    self.reject_unchanged(game, "D", command)
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                self.assertEqual(index + 1, len(game.state.delayed_triggers))
                cleanup = game.state.delayed_triggers[-1]
                self.assertNotIn(cleanup.ref, batches)
                self.assertEqual(source.object_id, cleanup.source_object_id)
                ids = {card.object_id for card in game.state.cards.values()
                       if card.is_token and card.zone == "battlefield"} - seen
                self.assertEqual(2, len(ids))
                self.assertCountEqual(ids, cleanup.referred_object_ids)
                self.assertEqual({"C", "D"}, {game.state.cards[oid].attacking for oid in ids})
                seen.update(ids)
                batches[cleanup.ref] = ids
                game = scene.replay(game, load=True)
            self.assertIsNone(scene.resolve(game))
            self.assertEqual(4, len(seen))
            self.choose_scurry_damage_targets(scene, game, source, 5)
            scene.until(game, lambda current: sum(
                item.context.get("delayed_trigger_ref") in batches for item in current.state.stack
            ) == 2)
            self.assertEqual(5, game.state.cards[source.object_id].counters.get("+1/+1", 0))
            self.assertFalse(any(w.active for w in game.state.delayed_triggers))
            self.assertCountEqual(batches.keys(), [
                item.context["delayed_trigger_ref"] for item in game.state.stack
                if item.context.get("delayed_trigger_ref") in batches
            ])
            for seat in "ABD":
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
            # Keep a clean replay path. On the original branch, countering
            # one cleanup must save its complete batch and leave its sibling.
            restored = scene.replay(game, load=True)
            top = game.state.stack[-1]
            saved = batches[top.context["delayed_trigger_ref"]]
            game.engine._counter_stack_item(top.ref, reason="Counter one Myriad exile ability")
            self.assertNotIn(top.ref, {item.ref for item in game.state.stack})
            self.assertEqual(1, sum(
                item.context.get("delayed_trigger_ref") in batches for item in game.state.stack
            ))
            self.assertFalse(game.engine._matching_delayed_triggers(
                "step.begin", {"phase": "combat", "step": "end_combat", "player": "A"},
            ))
            self.assertTrue(all(game.state.cards[oid].zone == "battlefield" for oid in saved))

            game = restored
            first = game.state.stack[-1].context["delayed_trigger_ref"]
            scene.resolve_top(game)
            self.assertEqual(batches[first], {oid for oid in seen if game.state.cards[oid].zone == "outside"})
            self.assertEqual(seen - batches[first], {
                oid for oid in seen if game.state.cards[oid].zone == "battlefield"
            })
            scene.until(game, lambda current: current.state.phase == "postcombat_main")
            self.assertTrue(all(game.state.cards[oid].zone == "outside" for oid in seen))
            self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
            scene.replay(game, load=True)

    def test_cipher_resolution_links_only_selected_body_through_reload(self):
        # 702.99a-c. Declining after a rejected selection must leave no grant.
        with witness(cipher.CipherNativeTests) as scene:
            for encode in (False, True):
                with self.subTest(encode=encode):
                    game = scene.session(70209901)
                    spell = scene.add(game.engine, "Last Thoughts", zone="hand")
                    first = scene.add(game.engine, "Grizzly Bears", ref="first-cipher-body")
                    second = scene.add(game.engine, "Grizzly Bears", ref="second-cipher-body")
                    scene.ready(game, {"C": 3, "U": 1})
                    scene.cast(game, "A", spell)
                    self.assertEqual("semantic.choice", scene.resolve(game).kind)
                    self.reject_unchanged(game, "A", {"action_id": "choose", "cards": [first.ref, second.ref]})
                    scene.choose_as(game, "A", cards=[second.ref] if encode else [])
                    scene.settle(game)
                    game = scene.replay(game, load=True)
                    card = game.state.cards[spell.object_id]
                    link = current_cipher_encoding(game.state, card)
                    if not encode:
                        self.assertIsNone(link)
                        self.assertEqual("graveyard", card.zone)
                        continue
                    self.assertEqual("exile", card.zone)
                    self.assertEqual(CipherEncoding(
                        ContinuousObjectIdentity(card.object_id, card.logical_object_id),
                        ContinuousObjectIdentity(second.object_id, second.logical_object_id),
                        card.ref, second.ref,
                    ), link)
                    game.engine.move_card(first.object_id, "graveyard")
                    reconcile_cipher_links(game.engine)
                    self.assertEqual(link, current_cipher_encoding(game.state, card))
                    game.engine.move_card(second.object_id, "graveyard")
                    reconcile_cipher_links(game.engine)
                    self.assertIsNone(current_cipher_encoding(game.state, card))
                    self.assertEqual(link, CipherEncoding.from_dict(card.annotations["cipher_encoding"]))

    def test_dash_haste_and_return_are_conditional_on_payment(self):
        # 702.109a. Give both casts enough mana for either price.
        from quorune.haste import has_effective_haste

        with witness(casting.FixedCastingSurfaceRuntimeTests) as scene:
            for paid in (False, True):
                with self.subTest(paid=paid):
                    game = scene.session(70210901)
                    engine = game.engine
                    card = scene.add_card(game, name="Dash Creature Fixture", ref="dash-option")
                    game.state.players["B"].mana_pool.update({"C": 3, "R": 1})
                    scene.prepare_main(game)
                    row = scene.cast_action(engine, card)
                    ordinary = next(option["id"] for option in row["cost_options"] if option["id"] != "dash")
                    engine.permissions.invalidate_current()
                    engine._cast("B", {"card": card.ref, "cost_option": "dash" if paid else ordinary,
                                       "pay": "auto"})
                    scene.resolve_top(engine)
                    self.assertEqual("battlefield", card.zone)
                    self.assertEqual(paid, has_effective_haste(engine, card))
                    self.assertEqual(2 if paid else 0, sum(game.state.players["B"].mana_pool.values()))
                    if paid:
                        scene.resolve_delayed_end_step(engine)
                        self.assertEqual("hand", card.zone)
                    else:
                        pending = engine._matching_delayed_triggers(
                            "step.begin", {"phase": "ending", "step": "end_step", "player": "B"}
                        )
                        self.assertFalse(pending)
                        self.assertEqual("battlefield", card.zone)

    def test_hidden_agenda_setup_is_held_before_private_choices(self):
        # 702.106a-f. Commander admission control only. No conspiracy runtime credit.
        from unittest.mock import patch

        with witness(command_zone.CommandZoneRuleTests) as scene:
            decks = {"A": scene.mishra, "B": scene.zimone}
            for field in ("profile", "format_name"):
                with self.subTest(field=field):
                    config = command_zone.GameConfig(seed=70210601, **{field: "conspiracy_draft"})
                    initial = replace(config)
                    with patch("quorune.session.load_default_capability_registry") as registry:
                        with self.assertRaises(ValueError):
                            command_zone.CommanderSession.create(
                                scene.db, decks, first_player="A", config=config, seed=70210601
                            )
                        registry.assert_not_called()
                    self.assertEqual(initial, config)
            ordinary = scene.make_session(70210601, players=2)
            self.assertTrue(ordinary.state.players["A"].zones["command"])


class RepeatedTriggerTests(unittest.TestCase):
    """Separate printed lines only. Same-line registration remains unresolved."""

    session = extort.ExtortRuntimeTests.session
    add = extort.ExtortRuntimeTests.add
    ready = extort.ExtortRuntimeTests.ready
    resolve = extort.ExtortRuntimeTests.resolve
    order_triggers = extort.ExtortRuntimeTests.order_triggers
    checkpoint = extort.ExtortRuntimeTests.checkpoint
    replay = extort.ExtortRuntimeTests.replay

    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        folder = Path(temp.name)
        fixtures = ROOT / "tests" / "fixtures"
        data = json.loads((fixtures / "extort-cards.json").read_text(encoding="utf-8"))
        template = next(row for row in data["cards"] if "oracle_id" in row and "Creature" in row["type_line"])
        rows = []
        for index, keyword in enumerate(("Extort", "Ingest")):
            rows.append({
                **template,
                "oracle_id": f"00000000-0000-4000-8000-00070211510{index}",
                "name": f"Twin {keyword} Fixture",
                "type_line": "Creature — Human",
                "oracle_text": f"{keyword}\n{keyword}",
                "mana_cost": "{W}",
                "cmc": 1,
                "power": "1",
                "toughness": "2",
                "keywords": [keyword],
                "colors": ["W"],
                "color_identity": ["W"],
            })
        local = folder / "twins.json"
        local.write_text(json.dumps({**data, "cards": rows, "rulings": []}), encoding="utf-8")
        path = folder / "twins.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixtures / "extort-cards.json", local], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Independent triggers", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30)
        ], [commander])

    def test_separate_line_trigger_identity_survives_lowering_and_registration(self):
        # 702.101b, 702.115b. Compare the public compiler to downstream executable keys.
        for keyword, event in (("Extort", "spell.cast"), ("Ingest", "damage.dealt.self")):
            base = self.db.lookup(f"Twin {keyword} Fixture")
            options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
            for count in (1, 2, 3):
                with self.subTest(keyword=keyword, count=count):
                    text = "\n".join([keyword] * count)
                    record = replace(base, oracle_text=text)
                    ir = compile_oracle_card(record, **options)
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                    nodes = ir.faces[0].nodes
                    self.assertEqual(count, len(nodes))
                    self.assertEqual(count, len({(n.span.start, n.span.end) for n in nodes}))
                    identities = set()
                    for node in nodes:
                        self.assertEqual(keyword.lower(), text[node.span.start:node.span.end].casefold())
                        self.assertEqual(event, node.event)
                        identities.add(generated_ability_id(
                            kind=node.kind, face_id=ir.faces[0].face_id, line=node.span.line,
                            static_declaration=False, node_id=node.node_id
                        ))
                    self.assertNotIn(None, identities)
                    self.assertEqual(count, len(identities))
                    if count == 1:
                        self.assertEqual({f"trigger:{ir.faces[0].face_id}:n{nodes[0].span.line}"}, identities)
                    programs = generated_programs(self.db, record, **options)
                    matching = [p for p in programs if p.event == event]
                    self.assertEqual(identities, {p.ability_id for p in matching})
                    self.assertEqual(count, len({p.key for p in matching}))
                    self.assertEqual([p.key for p in programs],
                                     [p.key for p in generated_programs(self.db, record, **options)])
            for bad in (f"{keyword}, {keyword.lower()} 2", f"{keyword}, unknown sibling"):
                with self.subTest(bad=bad):
                    self.assertNotEqual("exact", compile_oracle_card(replace(base, oracle_text=bad), **options).status)

    def test_separate_line_triggers_do_not_share_context_or_owners(self):
        # 702.101b and 702.115b. Preserve distinct multiline traces,
        # including unlike triggers on the same physical source.
        base = self.db.lookup("Twin Extort Fixture")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        layouts = ("Ingest\nExtort\nIngest\nExtort", "Extort\nExtort\nIngest\nIngest")
        for text in layouts:
            with self.subTest(text=text):
                record = replace(base, oracle_text=text, keywords=("Extort", "Ingest"))
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                programs = generated_programs(self.db, record, **options)
                self.assertEqual(4, len({p.key for p in programs}))
                for event, operation, capability in (
                    ("spell.cast", "pay", "trigger.keyword.extort"),
                    ("damage.dealt.self", "exile_top_library_card", "trigger.keyword.ingest.fixed"),
                ):
                    matching = [n for n in ir.faces[0].nodes if n.event == event]
                    self.assertEqual(2, len(matching))
                    for node in matching:
                        self.assertIn(capability, node.capability_dependencies)
                        self.assertEqual("battlefield", node.active_zone)
                        if event == "spell.cast":
                            self.assertEqual(operation, node.effects[0]["stage"])
                            self.assertEqual("$source.controller", node.event_condition["value"])
                        else:
                            self.assertEqual(operation, node.effects[0]["op"])
                            self.assertEqual("$context.target", node.effects[0]["player"])
                            self.assertEqual({"target_kind", "combat"},
                                             {part["field"] for part in node.event_condition["all"]})

    def test_multiline_extort_reloads_between_different_payment_decisions(self):
        # 702.101a-b. A single source gets two choices, spending mana independently.
        for second in ("decline", "B"):
            with self.subTest(second=second):
                game = self.session(70210102)
                source = self.add(game.engine, "Twin Extort Fixture")
                target = self.add(game.engine, "Generic Bound Body", seat="B")
                spell = self.add(game.engine, "Unsummon", zone="hand")
                action = self.ready(game, spell, {"U": 1, "W": 1, "B": 1})
                self.checkpoint(game)
                result = game.act("pilot:A", {"action_id": action["id"], "targets": [target.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.order_triggers(game)
                items = [item for item in game.state.stack if item.source_object_id == source.object_id]
                self.assertEqual(2, len(items))
                self.assertEqual(2, len({item.semantic_key for item in items}))
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                result = game.act("pilot:A", {"action_id": "choose", "pay": "W"})
                self.assertTrue(result.ok, result.summary)
                if not game.state.pending_decision or game.state.pending_decision.kind != "semantic.choice":
                    self.resolve(game)
                self.assertEqual("semantic.choice", game.state.pending_decision.kind)
                game = self.replay(game, load=True)
                self.assertEqual(43, game.state.players["A"].life)
                self.assertEqual(0, game.state.players["A"].mana_pool["W"])
                self.assertEqual(1, game.state.players["A"].mana_pool["B"])
                result = game.act("pilot:A", {"action_id": "choose", "pay": second})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                transfers = 1 if second == "decline" else 2
                self.assertEqual([40 + transfers * 3] + [40 - transfers] * 3,
                                 [game.state.players[p].life for p in "ABCD"])
                self.assertEqual(2 - transfers, game.state.players["A"].mana_pool["B"])
                self.replay(game, load=True)

    def test_multiline_ingest_resolves_two_distinct_top_cards(self):
        # 702.115a-b. Instance count controls trigger count independently of damage amount.
        for combat in (False, True):
            with self.subTest(combat=combat):
                game = self.session(70211502)
                engine = game.engine
                source = self.add(engine, "Twin Ingest Fixture")
                before = list(game.state.players["C"].zones["library"])
                events.resolve_damage_batch(engine, (events.damage_proposal(
                    engine, proposal_id="two-ingest", actor="A", source_ref=source.ref,
                    target="C", amount=1, combat=combat, reason="two independent Ingest instances"
                ),))
                engine._stabilize()
                self.order_triggers(game)
                items = [item for item in game.state.stack if item.source_object_id == source.object_id]
                self.assertEqual(2 if combat else 0, len(items))
                self.assertEqual(len(items), len({item.semantic_key for item in items}))
                self.assertEqual(before, game.state.players["C"].zones["library"])
                if combat:
                    for index in (1, 2):
                        events.FixedKeywordEventEffectRuntimeTests.resolve_top(engine)
                        self.assertEqual(2 - index, len(game.state.stack))
                        self.assertEqual(before[:-index], game.state.players["C"].zones["library"])
                        self.assertEqual("exile", game.state.cards[before[-index]].zone)


class KeywordHeadingTests(unittest.TestCase):
    """Static traceability only. No dependency or behavior is approved by this test."""

    def test_pinned_headings_have_distinct_children_and_exact_parentage(self):
        # Pin the independent November text and its complete numbered subclauses.
        headings = {
            "702.97": ("Scavenge", "a"),
            "702.99": ("Cipher", "abc"),
            "702.101": ("Extort", "ab"),
            "702.102": ("Fuse", "abcd"),
            "702.103": ("Bestow", "abcdefg"),
            "702.104": ("Tribute", "ab"),
            "702.106": ("Hidden Agenda", "abcdef"),
            "702.107": ("Outlast", "a"),
            "702.109": ("Dash", "a"),
            "702.110": ("Exploit", "ab"),
            "702.113": ("Awaken", "ab"),
            "702.115": ("Ingest", "ab"),
            "702.116": ("Myriad", "ab"),
        }
        pin = "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829"
        inventory = json.loads((ROOT / "rules" / "rule-index.json").read_text(encoding="utf-8"))
        for rule, (heading, suffixes) in headings.items():
            with self.subTest(rule=rule):
                parent, = [r for r in inventory["rules"] if r["rule_id"] == rule]
                self.assertEqual(("702", heading, pin),
                                 (parent["parent_rule_id"], parent["heading"], parent["source_sha256"]))
                self.assertEqual(sha256(heading.encode("utf-8")).hexdigest(), parent["text_sha256"])
                children = [r for r in inventory["rules"] if r["parent_rule_id"] == rule]
                self.assertCountEqual([rule + suffix for suffix in suffixes],
                                      [child["rule_id"] for child in children])
                for child in children:
                    self.assertEqual(pin, child["source_sha256"])
                    self.assertNotEqual(parent["text_sha256"], child["text_sha256"])
                    self.assertGreater(child["source_span"]["start_line"], parent["source_span"]["start_line"])
