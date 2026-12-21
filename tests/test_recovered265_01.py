"""CR 702 interaction controls using isolated native fixtures."""

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from tests import test_cascade_rules as cascade
from tests import test_damage_result_events as damage
from tests import test_soulbond as soulbond
from quorune.cascade import CascadeAction, CascadeWindow, complete_cascade_action
from quorune.damage import prepare_damage_batch, commit_prepared_damage_batch
from quorune.errors import GameRuleError, StateInvariantError
from quorune.linked_exile_return_model import ExiledObjectIdentity


def isolated_fixture(case, cleanup):
    class LocalCase(case):
        pass

    LocalCase.setUpClass()
    cleanup(LocalCase.tearDownClass)
    return LocalCase()


class CascadeTimingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = isolated_fixture(cascade.CascadeRuntimeTests, cls.addClassCleanup)

    def arrange(self, names):
        engine = self.fixture.session(70285021, players=4).engine
        cards = self.fixture.arrange_library(engine, "A", names)
        keep = {card.object_id for card in cards}
        for oid in tuple(engine.state.players["A"].zones["library"]):
            if oid not in keep:
                engine.move_card(oid, "outside", log=False)
        self.fixture.cast_cascade_source(engine, "Maelstrom Colossus", ref="window-source")
        return engine, cards

    def test_no_action_grant_from_untrusted_context(self):
        engine, (land, candidate) = self.arrange(("Island", "Sol Ring"))
        trigger = engine.state.stack[-1]
        trigger.context["as_you_cascade"] = {"move_to_hand": land.ref}
        self.fixture.begin_top_resolution(engine)
        self.assertEqual(("exile", "exile"), (land.zone, candidate.zone))
        self.assertEqual("selection.exile_cast", engine.state.pending_decision.kind)

    def test_cascade_hook_removal_restores_default_cleanup(self):
        engine, (land,) = self.arrange(("Island",))
        observed = []
        with self.fixture.cascade_grant(engine, observations=observed):
            self.fixture.begin_top_resolution(engine)
            self.assertEqual("selection.cascade_action", engine.state.pending_decision.kind)
            self.assertEqual([(engine.state.stack[-1].ref, [land.ref], None)], observed)
        self.assertEqual("exile", land.zone)
        other, (second,) = self.arrange(("Island",))
        self.assertIs(type(engine), type(other))
        other.state.stack[-1].context["as_you_cascade"] = {"move_to_hand": second.ref}
        self.fixture.begin_top_resolution(other)
        self.assertIsNone(other.state.pending_decision)
        self.assertEqual("library", second.zone)
        self.assertEqual([second.object_id], other.state.players["A"].zones["library"])

    def test_invalid_cascade_hook_cannot_complete_resolution(self):
        engine, (hit,) = self.arrange(("Sol Ring",))
        with patch.object(type(engine), "_cascade_action_options", 1, create=True):
            with self.assertRaisesRegex(StateInvariantError, "Invalid Cascade grant provider"):
                self.fixture.begin_top_resolution(engine)
        self.assertIsNone(engine.state.pending_decision)
        self.assertEqual("exile", hit.zone)

    def test_only_class_hook_can_act_and_cannot_leave_a_choice(self):
        for continuation in ("return", "pending", "normal"):
            with self.subTest(continuation=continuation):
                engine, (hit,) = self.arrange(("Sol Ring",))
                visited = []

                def apply(host, selected):
                    visited.append(tuple(card.ref for card in selected))
                    if continuation == "pending":
                        host.state.pending_decision = decision
                    if continuation == "return":
                        return "suspend"

                def grant(host, window):
                    return (CascadeAction("fixture:sync", "Inspect", window.cards, apply),)

                with patch.object(type(engine), "_cascade_action_options", grant, create=True):
                    self.fixture.begin_top_resolution(engine)
                    decision = engine.state.pending_decision
                    decision.responses["A"] = {"action": "choose", "choice": "cascade:0"}
                    engine.state.pending_decision = None
                    # Mirror the response revision consumed by the dispatcher.
                    engine.state.revision = decision.created_revision + 1
                    if continuation == "normal":
                        complete_cascade_action(engine, decision)
                        self.assertEqual("selection.exile_cast", engine.state.pending_decision.kind)
                    else:
                        with self.assertRaisesRegex(StateInvariantError, "must finish before casting"):
                            complete_cascade_action(engine, decision)
                        self.assertFalse(any(e.code == "cascade.resolve" for e in engine.state.events))
                    self.assertEqual([(hit.ref,)], visited)
                    self.assertEqual("exile", hit.zone)


class DamageParityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = isolated_fixture(damage.DamageResultEventTests, cls.addClassCleanup)

    def check_batch(self, engine, source, *, poison, minus, after_prepare=None):
        f = self.fixture
        creature = f.token(engine, "C", "Counter target", toughness=8)
        player = engine.state.players["B"]
        before = (player.life, player.poison)
        other = engine.state.players["D"]
        untouched = (other.life, other.poison)
        prepared = prepare_damage_batch(engine, (
            f.proposal(engine, source, creature, 2, event_id="damage:creature"),
            f.proposal(engine, source, "B", 3, event_id="damage:player"),
        ))
        if after_prepare is not None:
            after_prepare()
        result = commit_prepared_damage_batch(engine, prepared)
        self.assertEqual(["A", "A"], [e.source_controller for e in result.events])
        self.assertEqual((before[0] - (0 if poison else 3), before[1] + poison),
                         (player.life, player.poison))
        self.assertEqual((minus, 2 - minus),
                         (creature.counters.get("-1/-1", 0), creature.marked_damage))
        self.assertEqual(untouched, (other.life, other.poison))

    def test_duplicate_and_mixed_keywords_do_not_multiply_damage(self):
        for keywords, poison, minus in (
            ((), 0, 0),
            (("Wither", "Wither"), 0, 2),
            (("Infect", "Infect"), 3, 2),
            (("Infect", "Wither"), 3, 2),
        ):
            with self.subTest(keywords=keywords):
                engine = self.fixture.session(70280901, players=4).engine
                source = self.fixture.token(engine, "A", "Mixed source", keywords=keywords)
                self.check_batch(engine, source, poison=poison, minus=minus)

    def test_prepared_source_cannot_gain_or_lose_keyword_retroactively(self):
        for keyword in ("Wither", "Infect"):
            for gain in (False, True):
                with self.subTest(keyword=keyword, gain=gain):
                    engine = self.fixture.session(70280902, players=4).engine
                    source = self.fixture.permanent(engine, "A", "Healer's Hawk", ref="moving")
                    if not gain:
                        source.temporary_keywords.append(keyword)

                    def leave():
                        engine.move_card(source.object_id, "graveyard", reason="Leave",
                                         log=False, semantic_events=False)
                        source.controller = "D"
                        source.temporary_keywords[:] = [keyword] if gain else []

                    self.check_batch(engine, source, poison=3 if not gain and keyword == "Infect" else 0,
                                     minus=0 if gain else 2, after_prepare=leave)

    def test_nonbattlefield_damage_uses_printed_keyword(self):
        for name, poison in (("Boggart Ram-Gang", 0), ("Phyrexian Crusader", 3)):
            for zone in ("exile", "graveyard"):
                with self.subTest(name=name, zone=zone):
                    engine = self.fixture.session(70280903, players=4).engine
                    source = self.fixture.permanent(engine, "A", name, ref="off-zone")
                    engine.move_card(source.object_id, zone, reason="Leave", log=False, semantic_events=False)
                    self.check_batch(engine, source, poison=poison, minus=2)


class KeywordIdentityTests(unittest.TestCase):
    def test_conspire_affordability_and_commit_agree_on_instance_and_pair(self):
        from quorune.conspire_model import CONSPIRE_FIELD, FixedConspireSpec
        from quorune.rules.casting import conspire_costs as costs

        pair = tuple(SimpleNamespace(ref=ref, object_id=ref, logical_object_id=ref + "@1")
                     for ref in ("first", "second"))
        instance = FixedConspireSpec("spell:1")
        fact = instance.payment_fact([dict(ref=c.ref, logical_object_id=c.logical_object_id)
                                      for c in pair])
        option = {CONSPIRE_FIELD: fact}
        with patch.object(costs, "effective_conspire_specs", return_value=(instance,)) as compiled, \
                patch.object(costs, "conspire_candidates", return_value=pair) as eligible:
            args = (None, "A", SimpleNamespace(zone="hand"))
            self.assertEqual((), costs.conspire_tap_cards(*args, {}))
            self.assertEqual(list(pair), costs.conspire_payment_cards(*args, option, []))
            self.assertEqual(pair, costs.conspire_tap_cards(*args, option))
            self.assertIsNone(costs.conspire_payment_cards(*args, option, [pair[1]]))
            for spec, candidates in (
                (FixedConspireSpec("spell:2"), pair),
                (instance, pair[:1]),
                (instance, (pair[0], SimpleNamespace(ref="second", logical_object_id="second@2"))),
            ):
                with self.subTest(spec=spec, candidates=candidates):
                    compiled.return_value = (spec,)
                    eligible.return_value = candidates
                    self.assertIsNone(costs.conspire_payment_cards(*args, option, []))
                    with self.assertRaises(ValueError):
                        costs.conspire_tap_cards(*args, option)
            self.assertEqual("spell:1", fact["instance_id"])
            self.assertEqual("second@1", fact["objects"][1]["logical_object_id"])

    def test_devour_counter_amount_and_entry_count_have_distinct_units(self):
        from quorune.devour import (
            DEVOUR_ENTRY_RECEIPT_FIELD, DevourEntryAmount, DevourEntryReceipt, DevourObject,
            DevourProposal, DevourQuality, DevourSpec, devour_entry_context, resolve_devour_entry_amount,
        )

        objects = tuple(DevourObject(str(i), f"{i}@1", f"P{i}") for i in range(2))
        for quality in (DevourQuality.CREATURE, DevourQuality.ARTIFACT, DevourQuality.FOOD):
            proposal = DevourProposal("A", "devour", DevourSpec(quality, 3), objects)
            self.assertEqual(6, proposal.counter_amount)
            self.assertEqual(0, replace(proposal, objects=()).counter_amount)
            with self.assertRaises(ValueError):
                replace(proposal, objects=(objects[0], objects[0]))
        receipt = DevourEntryReceipt("entrant", "entrant@1", 2)
        card = SimpleNamespace(object_id="entrant", annotations={DEVOUR_ENTRY_RECEIPT_FIELD: receipt.to_dict()})
        self.assertEqual({}, devour_entry_context(card, "entrant@2"))
        item = SimpleNamespace(kind="triggered_ability", source_object_id="entrant", context={
            "event": "permanent.enter", "card_object_identity": "entrant@1",
            **devour_entry_context(card, "entrant@1"),
        })
        amount = DevourEntryAmount(2).to_dict()
        self.assertEqual(4, resolve_devour_entry_amount(amount, item))
        item.context["card_object_identity"] = "entrant@2"
        with self.assertRaises(ValueError):
            resolve_devour_entry_amount(amount, item)

    def test_unearth_delayed_exile_requires_same_unearthed_permanent(self):
        from quorune.unearth import UnearthIntent, resolve_unearth_intent

        intent = UnearthIntent("exile", "A", "S1", "card", "P1", "P1@1")
        for changes in ({}, {"zone": "graveyard"}, {"phased_out": True}, {"unearthed": False},
                        {"logical_object_id": "P1@3"}, {"ref": "P2"}):
            with self.subTest(changes=changes):
                card = SimpleNamespace(object_id="card", ref="P1", logical_object_id="P1@1",
                                       phased_out=False, unearthed=True, zone="battlefield")
                vars(card).update(changes)
                moves = []

                def move(oid, zone, **kwargs):
                    moves.append((oid, zone, kwargs["semantic_events"]))
                    card.zone = zone

                host = SimpleNamespace(state=SimpleNamespace(cards={"card": card}), move_card=move)
                before = vars(card).copy()
                self.assertEqual(None if changes else "P1", resolve_unearth_intent(host, intent))
                self.assertEqual([] if changes else [("card", "exile", True)], moves)
                if changes:
                    self.assertEqual(before, vars(card))
                self.assertIsNone(resolve_unearth_intent(host, intent))
                self.assertEqual(int(not changes), len(moves))

    def test_soulbond_resolution_and_pair_lifetime_share_both_endpoint_checks(self):
        from quorune.soulbond_model import SoulbondError, current_pairs, pairing_candidates, propose_pair

        objects = soulbond.SoulbondPairModelTests().objects()
        for entered in (None, "entrant"):
            kwargs = dict(controller="A", source_ref="source", entered_ref=entered)
            self.assertEqual(("entrant", "old-partner") if entered is None else ("entrant",),
                             pairing_candidates(objects=reversed(objects), **kwargs))
            pair = propose_pair(pair_id="pair", partner_ref="entrant", objects=objects, **kwargs)
            self.assertEqual(objects[2].identity, pair.partner_of(objects[0].identity))
            self.assertEqual(objects[0].identity, pair.partner_of(objects[2].identity))
            self.assertEqual((pair,), current_pairs((pair,), objects))
            self.assertEqual((), pairing_candidates(objects=objects, pairs=(pair,), **kwargs))
            with self.assertRaises(SoulbondError):
                propose_pair(pair_id="another", source_ref="old-partner", partner_ref="entrant",
                             controller="A", objects=objects, pairs=(pair,))
            for index in (0, 2):
                for changes in ({"controller": "B"}, {"is_creature": False}, {"on_battlefield": False}):
                    with self.subTest(entered=entered, index=index, changes=changes):
                        changed = list(objects)
                        changed[index] = replace(changed[index], **changes)
                        self.assertEqual((), current_pairs((pair,), changed))
                        self.assertNotIn("entrant", pairing_candidates(objects=changed, **kwargs))
                        with self.assertRaises(SoulbondError):
                            propose_pair(pair_id="new", partner_ref="entrant", objects=changed, **kwargs)

    def test_umbra_protection_tracks_current_aura_and_both_incarnations(self):
        from quorune.ability_fragments import ability_fragment_to_dict
        from quorune.umbra_armor import current_umbra_armor_protections
        from quorune.umbra_armor_model import UmbraArmorSpec

        recipient = SimpleNamespace(object_id="target", logical_object_id="target@1",
                                    controller="D", zone="battlefield", phased_out=False, attached_to=None)
        aura = SimpleNamespace(object_id="aura", logical_object_id="aura@1", ref="A1",
                               controller="B", zone="battlefield", phased_out=False, attached_to="target")
        data = dict(type_line="Enchantment — Aura", ability_fragments=[ability_fragment_to_dict(UmbraArmorSpec())])
        host = SimpleNamespace(state=SimpleNamespace(cards={"target": recipient, "aura": aura}),
                               _effective_card_data=lambda card: data)
        (protection,) = current_umbra_armor_protections(host)
        self.assertEqual(("B", "D", "aura@1", "target@1"),
                         (protection.aura_controller, protection.recipient_controller,
                          protection.aura_logical_object_id, protection.recipient_logical_object_id))
        for card, field, value in (
            (recipient, "phased_out", True), (aura, "phased_out", True),
            (recipient, "zone", "graveyard"), (aura, "zone", "graveyard"),
            (aura, "attached_to", None),
        ):
            with self.subTest(field=field, oid=card.object_id), patch.object(card, field, value):
                self.assertEqual((), current_umbra_armor_protections(host))
        with patch.dict(data, type_line="Artifact — Equipment"):
            self.assertEqual((), current_umbra_armor_protections(host))
        with patch.dict(data, ability_fragments=[], oracle_text="Totem armor"):
            self.assertEqual((), current_umbra_armor_protections(host))

    def test_annihilator_retains_original_defender_and_separate_counts(self):
        from quorune.rules.counter_scaled_annihilator import (
            bind_counter_scaled_annihilator, counter_scaled_annihilator_effect,
        )

        host = SimpleNamespace(state=SimpleNamespace(players={
            seat: SimpleNamespace(in_game=True) for seat in "ABCD"
        }))
        item = SimpleNamespace(kind="triggered_ability", controller="A",
                               context=dict(event="creature.attacks", defending_player="D"))
        effect = counter_scaled_annihilator_effect()
        with patch("quorune.scalar_effect_amounts.resolve_scalar_effect_amount",
                   side_effect=(1, 3, 0)) as count:
            first = bind_counter_scaled_annihilator(host, item, effect)
            second = bind_counter_scaled_annihilator(host, item, effect)
            self.assertEqual((1, 3), (first["count"], second["count"]))
            for bound in (first, second):
                self.assertEqual(["$context.defending_player"], bound["players"])
                self.assertEqual(("battlefield", "sacrifice"), (bound["zone"], bound["then"]))
            self.assertIsNone(bind_counter_scaled_annihilator(host, item, effect))
            host.state.players["D"].in_game = False
            self.assertIsNone(bind_counter_scaled_annihilator(host, item, effect))
            for defender in ("A", None, "X"):
                item.context["defending_player"] = defender
                with self.assertRaises(ValueError):
                    bind_counter_scaled_annihilator(host, item, effect)
            self.assertEqual(3, count.call_count)

    def test_leveler_bands_ignore_class_designation(self):
        from quorune.leveler_bands import LevelerBandSpec, LevelerBandsSpec
        from quorune.permanent_designations import current_class_level

        low = LevelerBandSpec(minimum_level=1, maximum_level=2, power=2, toughness=3,
                              semantic_keys=("fixture:lower",))
        high = LevelerBandSpec(minimum_level=3, maximum_level=None, power=2, toughness=4,
                               keywords=("Flying",), semantic_keys=("fixture:upper",))
        spec = LevelerBandsSpec((low, high))
        for designation in (None, 2, 3):
            for count, expected in ((0, None), (1, low), (2, low), (3, high), (9, high)):
                with self.subTest(designation=designation, count=count):
                    card = SimpleNamespace(class_level=designation, counters={"level": count})
                    self.assertEqual(designation or 1, current_class_level(card))
                    self.assertEqual(expected, spec.active_band(card.counters))
                    self.assertEqual({"level": count}, card.counters)

    @staticmethod
    def lifecycle(keyword):
        from quorune.cast_lifecycles import compile_fixed_cast_lifecycle
        return compile_fixed_cast_lifecycle(material_line=keyword, oracle_line=keyword, line_index=0)

    def test_retrace_decorates_only_normal_graveyard_cost_with_land_discard(self):
        from quorune.rules.casting import lifecycle_costs
        from quorune.rules.casting_additional_costs import FixedZoneChangeAdditionalCost

        spec = self.lifecycle("Retrace")
        self.assertIsNotNone(spec)
        printed = [{"id": "normal", "mana": {"R": 1}}, {"id": "alternative"}]
        flags = dict(cast_without_mana=False, force_without_mana_cost=False, suppress_source_costs=False)
        card = SimpleNamespace(zone="graveyard")

        def offers(**changes):
            return lifecycle_costs.retrace_base_options(None, card, printed, **{**flags, **changes})

        with patch.object(lifecycle_costs, "compiled_fixed_cast_lifecycle_spec", return_value=spec) as lookup:
            (option,) = offers()
            self.assertEqual(("normal", "graveyard", {"R": 1}),
                             (option["base_cost_option"], option["source_zone"], option["mana"]))
            (raw,) = option["_additional_option_costs"]
            cost = FixedZoneChangeAdditionalCost.from_descriptor(raw)
            self.assertEqual(("discard_cards", 1), (cost.choice_field, cost.count))
            self.assertEqual((("hand",), ("land",), "$actor", True),
                             (cost.predicate.zones, cost.predicate.types_all, cost.predicate.owner,
                              cost.predicate.known_to_actor))
            for flag in flags:
                self.assertEqual([], offers(**{flag: True}))
            for zone in ("hand", "exile", "library"):
                with patch.object(card, "zone", zone):
                    self.assertEqual([], offers())
            lookup.assert_called_once()
            lookup.return_value = None
            self.assertEqual([], offers())
            self.assertNotIn("_additional_option_costs", printed[0])

    def test_rebound_schedule_and_offer_share_exile_incarnation(self):
        import quorune.cast_lifecycles as lifecycle
        from quorune.rules.staged_cast_lifecycles import resolve_rebound_cast_trigger
        from unittest.mock import Mock

        spec = self.lifecycle("Rebound")
        self.assertIsNotNone(spec)
        card = SimpleNamespace(object_id="card", ref="R", logical_object_id="card@3",
                               printed_name="Witness", zone="exile", object_kind="card")
        spell = SimpleNamespace(controller="B", context={"rebound_from_hand": True})
        host = SimpleNamespace(state=SimpleNamespace(cards={"card": card}),
                               _one_shot_exile_cast_options=Mock(return_value=({"id": "cast"},)),
                               _finish_one_shot_exile_cast_resolution=Mock(),
                               _begin_one_shot_exile_cast_choice=Mock())
        applied = lifecycle.fixed_cast_lifecycle_replacement_effect_id(spec.kind, "card@2")

        def complete(identities):
            lifecycle._complete_rebound_resolution(
                host, item=spell, card=card, spec=spec, resolved_logical_object_id="card@2",
                applied_replacement_effect_ids=identities,
            )

        with patch.object(lifecycle, "schedule_delayed_trigger") as schedule:
            with patch.dict(spell.context, rebound_from_hand=False):
                complete([applied])
            with patch.object(card, "zone", "graveyard"):
                complete([applied])
            complete(["other-exile"])
            schedule.assert_not_called()
            # The replacement is tested by membership, never by multiplicity.
            complete([applied, applied])
            schedule.assert_called_once()
            kwargs = schedule.call_args.kwargs
        self.assertTrue(kwargs["once"])
        self.assertEqual({"phase": "beginning", "step": "upkeep", "player": "B"}, kwargs["condition"])
        trigger = SimpleNamespace(controller="B", source_object_id="card", context=kwargs["stack_template"]["context"])
        resolve_rebound_cast_trigger(host, trigger)
        host._one_shot_exile_cast_options.assert_called_once_with(actor="B", card=card, maximum_mana_value=None)
        host._begin_one_shot_exile_cast_choice.assert_called_once()
        host._finish_one_shot_exile_cast_resolution.assert_not_called()
        card.logical_object_id = "card@5"
        resolve_rebound_cast_trigger(host, trigger)
        self.assertEqual("source_unavailable",
                         host._finish_one_shot_exile_cast_resolution.call_args.kwargs["outcome"])
        host._begin_one_shot_exile_cast_choice.assert_called_once()
        host._one_shot_exile_cast_options.assert_called_once()

    def test_overload_changes_only_whole_target_words_before_compilation(self):
        from tests import test_fixed_overload as overload
        import quorune.compiler.spell_self_exile as terminal

        fixture = overload.FixedOverloadModelCompilerTests()
        fixture.registry = overload.load_default_capability_registry()
        ordinary = "Target creature you control gains protection from each color until end of turn."
        paid = "each creature you control gains protection from each color until end of turn."
        observed = []
        original = terminal.terminal_spell_move_effect_compiler

        def observe(*args, **kwargs):
            compiler = original(*args, **kwargs)

            def compile_body(text, *rest, **options):
                observed.append(text)
                return compiler(text, *rest, **options)

            return compile_body

        with patch.object(terminal, "terminal_spell_move_effect_compiler", observe):
            ir = fixture.compile(fixture.record(body=ordinary))
        self.assertEqual("exact", ir.status)
        self.assertIn(ordinary, observed)
        self.assertIn(paid, observed)
        normal, variant = ir.faces[0].nodes
        self.assertIsNotNone(normal.target_schema)
        self.assertIsNone(variant.target_schema)
        self.assertEqual(normal.cost, variant.cost)
        self.assertNotEqual(normal.effects, variant.effects)
        self.assertNotEqual("exact", fixture.compile(fixture.record(body=paid)).status)


class KeywordEngineBoundaryTests(unittest.TestCase):
    def runtime_fixture(self, case):
        return isolated_fixture(case, self.addCleanup)

    def test_devour_intersecting_qualities_use_one_sacrifice_per_incarnation(self):
        from tests import test_devour as devour
        from quorune.record import authoritative_state_hash

        f = self.runtime_fixture(devour.DevourRuntimeTests)
        for index, (name, legal, amount) in enumerate((
            # Caprichrome is an artifact creature. Gingerbrute is also Food.
            ("Gluttonous Slime", {"ginger", "body", "relic"}, 1),
            ("Caprichrome", {"ginger", "relic", "food"}, 1),
            ("Feasting Hobbit", {"ginger", "food"}, 3),
        )):
            with self.subTest(name=name):
                game = f.session(782100 + index)
                engine = game.engine
                source = f.add(engine, name, zone="hand", ref="entrant")
                chosen = f.add(engine, "Gingerbrute", ref="ginger")
                chosen.owner = "B"
                for ref, card in (("body", "Generic Bound Body"), ("relic", "Caprichrome"),
                                  ("food", "Generic Devour Food")):
                    f.add(engine, card, ref=ref)
                f.add(engine, "Gingerbrute", seat="D", ref="enemy")
                f.cast_to_devour(game, source)
                offered = f.devour_legal_refs(game)
                self.assertCountEqual(legal, offered)
                ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                option = next(row["id"] for row in ctx["options"]
                              if "replacement.zone.devour-entry.v1:" in row["id"] and not row["decline"])
                invalid = {"body", "relic", "food", "enemy", "entrant"} - legal
                for ref in sorted(invalid | {"ginger"}):
                    refs = ["ginger", ref]
                    before = authoritative_state_hash(game.state)
                    f.reject(game, action_id="choose", replacement=option, replacement_objects=refs)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertCountEqual(legal, f.devour_legal_refs(game))
                    self.assertEqual("battlefield", game.state.cards[chosen.object_id].zone)
                f.choose_devour(game, ["ginger"])
                self.assertIsNone(f.resolve(game))
                self.assertEqual(amount, game.state.cards[source.object_id].counters["+1/+1"])
                self.assertIn(chosen.object_id, game.state.players["B"].zones["graveyard"])
                f.replay(game, load=True)

    def test_retrace_private_rejection_then_retry_with_a_different_land(self):
        import json
        from tests import test_fixed_casting_surface as casting
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash

        f = self.runtime_fixture(casting.FixedCastingSurfaceRuntimeTests)
        game = f.session(781009, players=4)
        engine = game.engine
        spell = f.add_card(game, name="Retrace Spell Fixture", ref="grave-spell", zone="graveyard")
        first = f.add_card(game, name="Forest", ref="private-one")
        second = f.add_card(game, name="Forest", ref="private-two")
        nonland = f.add_card(game, name="Generic Artifact Spell Fixture", ref="private-three")
        engine.state.players["B"].mana_pool.update({"C": 2, "U": 1})
        f.prepare_main(game)
        (option,) = f.cast_action(engine, spell)["cost_options"]
        legal = option["choice_schema"]["discard_cards"]["legal_refs"]
        self.assertTrue({first.ref, second.ref}.issubset(legal))
        self.assertNotIn(nonland.ref, legal)
        for seat in "ACD":
            packet = json.dumps(game.packet("pilot:" + seat, full=True))
            for card in (first, second, nonland):
                self.assertNotIn(card.ref, packet)
        command = {"card": spell.ref, "from": "graveyard", "cost_option": "retrace", "pay": "auto"}
        for refs in ([nonland.ref], [first.ref, second.ref]):
            before = authoritative_state_hash(engine.state)
            with self.assertRaises(GameRuleError):
                engine._cast("B", dict(command, discard_cards=refs))
            self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.permissions.invalidate_current()
        engine._cast("B", dict(command, discard_cards=[second.ref]))
        self.assertEqual("stack", engine.state.cards[spell.object_id].zone)
        self.assertEqual("graveyard", engine.state.cards[second.object_id].zone)
        self.assertEqual("hand", engine.state.cards[first.object_id].zone)
        f.resolve_top(engine)
        self.assertEqual("graveyard", engine.state.cards[spell.object_id].zone)

    def test_umbra_only_substitutes_for_destroy_and_never_untaps(self):
        from tests import test_umbra_armor as armor

        f = self.runtime_fixture(armor.UmbraArmorRepresentationReplayTests)
        for destroy in (False, True):
            with self.subTest(destroy=destroy):
                engine = f.session(789001).engine
                body = f.add(engine, "Generic Bound Body")
                aura = f.add(engine, "Hyena Umbra", seat="B")
                armor.attach_objects(engine.state.cards, aura, body, source_timestamp=engine._next_zone_timestamp())
                body.marked_damage = 1
                body.tapped = True
                if destroy:
                    plan = armor.prepare_destructions(
                        engine, (armor.request_for_card(body),), cause=armor.DestructionCause.EFFECT,
                        actor="A", reason="Destroy", regeneration_prohibited=True,
                    )
                    self.assertEqual((aura.object_id,), plan.destroyed_object_ids)
                    armor.commit_destruction_plan(engine, plan)
                    self.assertEqual("graveyard", aura.zone)
                    self.assertEqual(("battlefield", True, 0), (body.zone, body.tapped, body.marked_damage))
                else:
                    engine.move_card(body.object_id, "exile", reason="Exile", log=False)
                    self.assertEqual("exile", body.zone)

    def test_leveler_two_printed_ranges_and_live_class_independence(self):
        from tests import test_leveler_bands as leveler

        f = self.runtime_fixture(leveler.LevelerBandRuntimeTests)
        game = f.session(787001)
        engine = game.engine
        beast = f.add_card(game, name="Beastbreaker of Bala Ged", ref="beast")
        for counters, level, power, trample in (
            (0, 3, 2, False), (1, None, 4, False), (3, 2, 4, False), (4, None, 6, True),
        ):
            with self.subTest(counters=counters, level=level):
                beast.counters["level"] = counters
                beast.class_level = level
                self.assertEqual(power, engine._numeric_stat(beast.object_id, "power"))
                self.assertEqual(trample, "Trample" in engine._effective_card_data(beast)["keywords"])
                abilities = [ability for ability in engine._activated_abilities(beast)
                             if "level counter" in ability.effect_text]
                self.assertEqual(1, len(abilities))

        beast.counters.clear()
        beast.class_level = None
        f.prepare_priority(game)
        ability_id = next(ability.ability_id for ability in engine._activated_abilities(beast)
                          if "level counter" in ability.effect_text)
        command = {"action_id": f"activate:{beast.ref}:{ability_id}"}
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(0, game.state.cards[beast.object_id].counters.get("level", 0))
        # Even with enough mana for another activation, a nonempty stack
        # precludes this sorcery-speed ability.
        from quorune.record import authoritative_state_hash
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        f.pass_until(game, lambda: not game.state.stack)
        current = game.state.cards[beast.object_id]
        self.assertEqual(1, current.counters["level"])
        self.assertIsNone(current.class_level)

    def test_conspire_optional_payment_creates_only_the_paid_copy(self):
        from tests import test_fixed_conspire as conspire

        f = self.runtime_fixture(conspire.FixedConspireRuntimeTests)
        for paid in (False, True):
            with self.subTest(paid=paid):
                game = f.session(778031)
                spell = f.add(game.engine, "Memory Sluice", zone="hand", ref="memory")
                blue = f.add(game.engine, "Merfolk of the Pearl Trident", ref="blue")
                black = f.add(game.engine, "Walking Corpse", ref="black")
                wrong = f.add(game.engine, "Llanowar Elves", ref="green")
                enemy = f.add(game.engine, "Walking Corpse", seat="C", ref="enemy")
                f.assert_closed(game, spell)
                f.prepare(game, mana={"U": 1})
                before = {seat: len(game.state.players[seat].zones["library"]) for seat in "BCD"}
                f.checkpoint(game)
                action, conspired = f.conspire_option(game, spell)
                result = game.act("pilot:A", {"action_id": action, "targets": ["B"], "pay": "auto",
                                              "cost_option": conspired if paid else conspired.split("+conspire:", 1)[0]})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual([paid, paid, False, False], [
                    game.state.cards[c.object_id].tapped for c in (blue, black, wrong, enemy)
                ])
                decision = f.resolve(game)
                if paid:
                    self.assertEqual("semantic.storm", decision.kind)
                    game = f.replay(game, load=True)
                    f.choose_copy(game, ["D"])
                    self.assertIsNone(f.resolve(game))
                else:
                    self.assertIsNone(decision)
                self.assertEqual({"B": 4, "C": 0, "D": 4 if paid else 0}, {
                    seat: before[seat] - len(game.state.players[seat].zones["library"]) for seat in "BCD"
                })
                f.replay(game)

    def test_overload_same_board_changes_payment_targets_and_hexproof_result(self):
        from tests import test_fixed_overload as overload
        from quorune.record import authoritative_state_hash

        f = self.runtime_fixture(overload.FixedOverloadRuntimeTests)
        for paid in (False, True):
            with self.subTest(paid=paid):
                game = f.session(796031)
                spell = f.add(game.engine, "Electrickery", zone="hand", ref="spell")
                protected = f.add(game.engine, "Gladecover Scout", seat="B", ref="protected")
                victim = f.add(game.engine, "Generic Bound Body", seat="C", ref="target")
                other = f.add(game.engine, "Generic Bound Body", seat="D", ref="bystander")
                own = f.add(game.engine, "Llanowar Elves", ref="own")
                f.assert_closed(game, spell)
                f.prepare(game, mana={"C": 1, "R": 1})
                f.checkpoint(game)
                action = "cast:" + spell.ref
                option = "overload" if paid else "normal"
                before = authoritative_state_hash(game.state)
                f.reject(game, action, cost_option=option, targets=[protected.ref], pay="auto")
                self.assertEqual(before, authoritative_state_hash(game.state))
                targets = [] if paid else [victim.ref]
                result = game.act("pilot:A", {"action_id": action, "cost_option": option,
                                              "targets": targets, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(len(targets), len(game.state.stack[-1].targets))
                self.assertEqual(0 if paid else 1, sum(game.state.players["A"].mana_pool.values()))
                game = f.replay(game, load=True)
                self.assertIsNone(f.resolve(game))
                self.assertEqual("graveyard" if paid else "battlefield", game.state.cards[protected.object_id].zone)
                self.assertEqual([1, int(paid), 0], [
                    game.state.cards[c.object_id].marked_damage for c in (victim, other, own)
                ])
                f.replay(game)

    def test_two_annihilator_grants_make_distinct_defender_decisions(self):
        from tests import test_granted_keyword_events as grants
        from quorune.record import authoritative_state_hash

        f = self.runtime_fixture(grants.GrantedKeywordEventNativeTests)
        game = f.session(786031)
        source = f.add(game.engine, "Generic Bound Body", seat="B", ref="attacker")
        auras = [f.add(game.engine, "Eldrazi Conscription", zone="hand", ref=f"aura-{i}") for i in range(2)]
        lands = [f.add(game.engine, "Generic Bound Plains", seat="D", ref=f"land-{i}") for i in range(5)]
        f.assert_closed("Eldrazi Conscription")
        f.prepare(game, mana={"C": 20})
        f.checkpoint(game)
        for aura in auras:
            f.cast(game, "A", aura, [source.ref])
            self.assertIsNone(f.resolve(game))
        f.attack(game, source, "D", actor="B")
        f.until(game, lambda current: len([item for item in current.state.stack
                                          if item.source_object_id == source.object_id]) == 2)
        triggers = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(2, len({item.ref for item in triggers}))
        self.assertEqual(["B", "B"], [item.controller for item in triggers])
        for index in (0, 2):
            self.assertEqual("choice.apnap", f.resolve(game).kind)
            self.assertEqual(["D"], game.state.pending_decision.actors)
            game = f.replay(game, load=True)
            chosen = [c.ref for c in lands[index:index + 2]]
            command = {"action_id": "choose", "cards": chosen}
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:B", command).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:D", command)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(index + 2, sum(game.state.cards[c.object_id].zone == "graveyard" for c in lands))
        self.assertEqual("battlefield", game.state.cards[lands[-1].object_id].zone)
        f.replay(game)

    def test_miracle_public_scope_survives_reload_but_never_includes_second_draw(self):
        from tests import test_miracle_rules as miracle
        from quorune.drawing.miracle_triggers import miracle_reveal_active
        from quorune.record import authoritative_state_hash

        f = self.runtime_fixture(miracle.MiracleRuntimeTests)
        for reveal in (True, False):
            with self.subTest(reveal=reveal):
                game, first_id, second_id, _, _ = f.begin_original_draw(794032)
                decision = {"action_id": "reveal" if reveal else "decline"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", decision).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                result = game.act("pilot:A", decision)
                self.assertTrue(result.ok, result.summary)
                game = f.replay(game, load=True)
                first, second = (game.state.cards[key] for key in (first_id, second_id))
                self.assertEqual(("hand", "hand"), (first.zone, second.zone))
                self.assertEqual(reveal, miracle_reveal_active(game.state, first))
                self.assertFalse(miracle_reveal_active(game.state, second))
                self.assertEqual(int(reveal), len(game.state.stack))
                for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    projected = game.packet(principal, full=True)["state"]["players"]["A"]
                    known = {c["id"] for c in projected.get("known_hand", [])}
                    self.assertEqual(reveal, first.ref in known)
                    self.assertNotIn(second.ref, known)
                if reveal:
                    self.assertEqual("semantic.choice", f.resolve(game).kind)
                    before = dict(game.state.players["A"].mana_pool)
                    self.assertTrue(game.act("pilot:A", {"action_id": "choose", "choice": "decline"}).ok)
                    self.assertEqual(before, game.state.players["A"].mana_pool)
                    self.assertFalse(miracle_reveal_active(game.state, game.state.cards[first_id]))
                    self.assertFalse(game.state.stack)
                    f.replay(game)

    def test_soulbond_departure_of_either_endpoint_retires_both_grants(self):
        f = self.runtime_fixture(soulbond.SoulbondRuntimeTests)
        for leave_source in (True, False):
            with self.subTest(leave_source=leave_source):
                game, source, partner = f.paired_fixture(795032)
                engine = game.engine
                self.assertEqual(1, len(game.state.soulbond_pairs))
                for endpoint in (source, partner):
                    self.assertIn("flying", engine._combat_keywords(game.state.cards[endpoint.object_id]))
                leaving, survivor = (source, partner) if leave_source else (partner, source)
                engine.move_card(leaving.object_id, "graveyard", reason="Pair ends", semantic_events=True)
                self.assertEqual((), game.state.soulbond_pairs)
                self.assertNotIn("flying", engine._combat_keywords(game.state.cards[survivor.object_id]))

    def test_rebound_next_upkeep_only_and_cast_uses_no_mana(self):
        from tests import test_fixed_zone_cast_lifecycles as lifecycle

        f = self.runtime_fixture(lifecycle.FixedZoneCastLifecycleRuntimeTests)
        game = f.session(788032, players=4)
        engine = game.engine
        source = f.add_card(game, name="Rebound Lifecycle Fixture", ref="recur")
        engine.state.players["A"].mana_pool.update({"C": 2, "U": 1})
        f.prepare_main(game)
        engine.permissions.invalidate_current()
        engine._cast("A", {"card": source.ref, "cost_option": "normal", "pay": "auto"})
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("exile", source.zone)
        self.assertEqual(1, len(game.state.delayed_triggers))

        def upkeep(seat):
            return [item for item in lifecycle.collect_trigger_items(
                engine, "step.begin", {"phase": "beginning", "step": "upkeep", "player": seat},
            ) if item.semantic_key == lifecycle.REBOUND_CAST_SEMANTIC_KEY]

        for seat in "BCD":
            self.assertEqual([], upkeep(seat))
        (trigger,) = upkeep("A")
        lifecycle.enqueue_trigger_batch(engine, (trigger,))
        self.assertFalse(lifecycle.begin_pending_trigger_batch(engine))
        engine.state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual("selection.exile_cast", game.state.pending_decision.kind)
        before = dict(game.state.players["A"].mana_pool)
        game.initial_checkpoint = lifecycle.checkpoint_envelope(engine.state)
        game.commands.clear()
        game.decisions.clear()
        result = game.act("pilot:A", {"action": "choose", "choice": "cast"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(before, game.state.players["A"].mana_pool)
        self.assertNotIn("rebound_from_hand", game.state.stack[-1].context)
        f.resolve_stack(game)
        self.assertEqual("graveyard", source.zone)
        self.assertEqual([], upkeep("A"))


class SharedOwnerParityTests(unittest.TestCase):
    def test_exile_payload_and_cascade_use_same_incarnation_and_owner(self):
        from quorune.selection.exile_cast import OneShotExileCastChoiceOwnerMixin, _identity

        card = SimpleNamespace(object_id="object", ref="S1", owner="D", logical_object_id="object@3",
                               zone="exile", is_card_object=True, is_token=False, is_spell_copy=False)
        state = SimpleNamespace(cards={"object": card}, pending_decision=None)
        host = SimpleNamespace(state=state)
        expected = {"object_id": "object", "logical_object_id": "object@3", "ref": "S1", "owner": "D"}
        self.assertEqual(expected, _identity(card))
        identity = ExiledObjectIdentity("object", "S1", "object@3")
        window = CascadeWindow("D", "trigger", (identity,), identity)
        demand = OneShotExileCastChoiceOwnerMixin._current_exiled_identity
        self.assertIs(card, demand(host, expected))
        self.assertEqual(([card], card), window.current(host, strict=True))
        for field, changed in (("ref", "S2"), ("owner", "B"), ("logical_object_id", "object@5"),
                               ("zone", "hand")):
            with self.subTest(field=field), patch.object(card, field, changed):
                with self.assertRaises(GameRuleError):
                    window.current(host, strict=True)
                with self.assertRaises(GameRuleError):
                    demand(host, expected)
                if field != "owner":
                    self.assertEqual(([], None), window.current(host, strict=False))
        with patch.dict(state.cards, clear=True):
            self.assertEqual(([], None), window.current(host, strict=False))
            with self.assertRaises(GameRuleError):
                demand(host, expected)
        self.assertEqual(([card], card), window.current(host, strict=False))

    def test_cascade_cannot_promote_an_earlier_or_unrelated_exile(self):
        first = ExiledObjectIdentity("first", "P1", "first@1")
        last = ExiledObjectIdentity("last", "P2", "last@1")
        for cards, candidate in (
            ((first, last), first), ((first,), last), ((), last), ((first, first), first),
        ):
            with self.subTest(cards=cards, candidate=candidate), self.assertRaises(GameRuleError):
                CascadeWindow("A", "trigger", cards, candidate)
        # Physical object/ref aliasing is rejected even with a new logical incarnation
        # (matching test_repair274_resolution.ResolutionTests.test_exile_alias).
        fresh = replace(first, logical_object_id="first@3")
        with self.assertRaises(GameRuleError):
            CascadeWindow("A", "trigger", (first, fresh), fresh)
        window = CascadeWindow("A", "trigger", (first, last), last)
        self.assertEqual(last, window.candidate)

    def test_conspire_trigger_creation_and_resolution_require_identical_payment(self):
        import quorune.conspire as copy
        from quorune.conspire_model import CONSPIRE_FIELD, CONSPIRE_SEMANTIC_KEY, FixedConspireSpec
        from unittest.mock import Mock

        spec = FixedConspireSpec("conspire:1")
        pair = [{"ref": f"C{i}", "logical_object_id": f"body:{i}@1"} for i in range(2)]
        payment = spec.payment_fact(pair)
        source = SimpleNamespace(object_id="spell")
        host = Mock(seats=["A", "B", "C", "D"])
        host._next_ref.return_value = "S1"
        host._stable_runtime_id.return_value = "stack-1"
        spell = SimpleNamespace(context={}, controller="D", label="Conspire")
        template = {"targets": ["B"]}
        with patch.object(copy, "effective_conspire_specs", return_value=(spec,)), \
                patch.object(copy, "spell_copy_template", return_value=template):
            self.assertEqual((), copy.conspire_trigger_items(host, spell=spell, card=source, program=None))
            for bad in (
                {**payment, "instance_id": "conspire:2"},
                {**payment, "objects": [pair[0], pair[0]]},
                {**payment, "objects": pair[:1]},
                {**payment, "schema_version": True},
            ):
                with self.subTest(bad=bad):
                    spell.context = {CONSPIRE_FIELD: bad}
                    with self.assertRaises(StateInvariantError):
                        copy.conspire_trigger_items(host, spell=spell, card=source, program=None)
                    stale = SimpleNamespace(semantic_key=CONSPIRE_SEMANTIC_KEY, context={
                        **spell.context, "conspire_spec": spec.to_dict(),
                        "copy_count": 1, "copy_template": template,
                    })
                    with self.assertRaises(StateInvariantError):
                        copy.validated_conspire_trigger(stale)
            host._next_ref.assert_not_called()
            spell.context = {CONSPIRE_FIELD: payment}
            (trigger,) = copy.conspire_trigger_items(host, spell=spell, card=source, program=None)
            self.assertEqual(("D", "S1"), (trigger.controller, trigger.ref))
            payment["objects"][0]["ref"] = "changed"
            self.assertEqual("C0", trigger.context[CONSPIRE_FIELD]["objects"][0]["ref"])
            count, snapshot = copy.validated_conspire_trigger(trigger)
            self.assertEqual((1, template), (count, snapshot))
            snapshot["targets"].append("C")
            self.assertEqual((1, {"targets": ["B"]}), copy.validated_conspire_trigger(trigger))
            host._next_ref.assert_called_once_with("S")
