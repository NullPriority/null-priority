"""CR 702 keyword boundaries at the November 2026 pin.

Residual tests document admission holds. They do not certify gameplay support.
"""
from quorune.rules.capabilities import read_capability_registry_document
from contextlib import contextmanager
from dataclasses import replace
from itertools import combinations
import json
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.conditional_copy_model import EMBALMED_DESIGNATION
from quorune.oracle_ir import compile_oracle_card
from quorune.record_checkpoint import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.mixed_tap_payment import apply_tap_payments
from quorune.util import mana_cost_to_vector


@contextmanager
def fixture(case):
    """Reuse a native scene without collecting the donor's test methods."""
    class LocalFixture(case):
        pass

    LocalFixture.setUpClass()
    try:
        yield LocalFixture()
    finally:
        try:
            LocalFixture.tearDownClass()
        finally:
            LocalFixture.doClassCleanups()


class KeywordBoundaries(unittest.TestCase):
    def test_crew_prohibition_and_mentor_resolution_are_not_the_base_keywords(self):
        # 702.122d and 702.134c need a prohibition producer and a resolved
        # source-target event respectively. Never promote the adjacent line.
        from test_mentor_rules import _mentor_card

        registry = load_default_capability_registry()
        for ordinary, unsupported, keywords, kind in (
            ("Mentor", "Whenever this creature mentors another creature, draw a card.",
             ("Mentor",), "Creature — Human Soldier"),
        ):
            with self.subTest(unsupported=unsupported):
                base = replace(_mentor_card(), oracle_text=ordinary, keywords=keywords, type_line=kind)
                for text, expected in ((ordinary, True), (ordinary + "\n" + unsupported, False)):
                    ir = compile_oracle_card(replace(base, oracle_text=text), capability_registry=registry,
                                             capability_profile="commander_review")
                    self.assertEqual(expected, ir.status == "exact", ir.material_residuals)
                    self.assertEqual(not expected, bool(ir.material_residuals))

        # CR 702.122d: activation.crew.prohibition is now promoted to trusted in
        # the shipped registry; verify it compiles exact when trusted and still
        # prevents the whole card from being exact when blocked.
        import json
        from quorune.rules.capabilities import CapabilityRegistry, DEFAULT_CAPABILITY_REGISTRY

        crew_text = "Crew 3\nThis creature can't crew Vehicles."
        crew_card = replace(_mentor_card(), oracle_text=crew_text, keywords=("Crew",),
                            type_line="Artifact Creature — Vehicle")
        exact_ir = compile_oracle_card(crew_card, capability_registry=registry,
                                       capability_profile="commander_review")
        self.assertEqual("exact", exact_ir.status, exact_ir.material_residuals)
        raw_registry = read_capability_registry_document(DEFAULT_CAPABILITY_REGISTRY)
        for row in raw_registry["capabilities"]:
            if row["id"] == "activation.crew.prohibition":
                row["status"] = "blocked"
                row["blockers"] = ["Fixture blocked capability"]
        blocked_ir = compile_oracle_card(crew_card, capability_registry=CapabilityRegistry(raw_registry),
                                         capability_profile="commander_review")
        self.assertNotEqual("exact", blocked_ir.status)
        self.assertTrue(blocked_ir.material_residuals)

    def test_surge_and_spectacle_do_not_share_a_history_predicate(self):
        # 702.117a, 702.137a. Free-for-all only. Another player's spell
        # never supplies the controller's cast in this configuration.
        import test_fixed_public_alternative_costs as history

        event = history.TurnHistoryEvent
        kinds = history.FixedPublicAlternativeConditionKind
        fixture_case = history.FixedPublicAlternativeCostConditionTests()
        for seat in "ABCD":
            cast = event("spell_cast", actor=seat)
            loss = event("player_lost_life", target=seat, amount=1)
            for events, surge, spectacle in (
                ((), False, False), ((cast,), seat == "A", False),
                ((loss,), False, seat != "A"), ((loss, cast), seat == "A", seat != "A"),
            ):
                with self.subTest(seat=seat, events=events):
                    fixture_case.assert_condition(kinds.CONTROLLER_CAST_ANOTHER_SPELL, events, expected=surge)
                    fixture_case.assert_condition(kinds.OPPONENT_LOST_LIFE, events, expected=spectacle)

    def test_emerge_sacrifice_must_fund_the_chosen_price(self):
        # 702.119a,c. The expensive creature enables the offer but choosing
        # the zero-value creature cannot borrow its reduction.
        import test_fixed_emerge as emerge

        with fixture(emerge.FixedEmergeRuntimeTests) as f:
            game = f.session(180119)
            spell = f.add(game.engine, "Wretched Gryff", zone="hand")
            large = f.add(game.engine, "Autochthon Wurm", ref="large")
            small = f.add(game.engine, "Memnite", ref="small")
            f.prepare(game, mana={"U": 1})
            f.checkpoint(game)
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action = next(row for row in actions if row["id"] == "cast:" + spell.ref)
            option = next(row["id"] for row in action["cost_options"] if row["id"].startswith("emerge:"))
            self.assertEqual("battlefield", game.state.cards[large.object_id].zone)
            f.reject(game, action["id"], cost_option=option, sacrifice_cards=[small.ref], pay="auto")
            result = game.act("pilot:A", {"action_id": action["id"], "cost_option": option,
                                          "sacrifice_cards": [large.ref], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(("graveyard", "battlefield", "stack"), tuple(
                game.state.cards[obj.object_id].zone for obj in (large, small, spell)))
            self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
            f.replay(game, load=True)

    def test_emerge_from_quality_is_not_ordinary_emerge(self):
        # 702.119b. Plural forms must not fall back to ordinary creature selection.
        import test_fixed_emerge as emerge

        with fixture(emerge.FixedEmergeCompilerTests) as f:
            self.assertEqual("exact", f.compile().status)
            for quality in ("artifacts", "lands", "land"):
                with self.subTest(quality=quality):
                    ir = f.compile(f"Emerge from {quality} {{5}}{{U}}\nFlying")
                    self.assertNotEqual("exact", ir.status)
                    self.assertTrue(ir.material_residuals)

    def test_escalate_counts_selected_modes_not_available_mana(self):
        # 702.120a. Excess generic cannot replace the extra green per mode.
        import test_escalate_mana as escalate

        with fixture(escalate.EscalateManaTests) as f:
            for green in (1, 2, 3):
                with self.subTest(green=green):
                    game, spell, *_ = f.scene(180120 + green, mana={"G": green, "C": 8})
                    game.state.players["A"].mana_pool["W"] = 0
                    f.checkpoint(game)
                    expected = {f.quote_id(group): count for count in range(1, green + 1)
                                for group in combinations(escalate.ESCALATE_MODE_IDS, count)}
                    for _ in range(2):
                        rows = f.action(game, "A", spell)["cost_options"]
                        self.assertEqual(len(expected), len(rows))
                        self.assertEqual(expected, {row["id"]: row["requirements"]["G"] for row in rows})
                        self.assertTrue(all(row["requirements"]["GENERIC"] == 1 for row in rows))

    def test_undaunted_each_compiled_term_counts_only_remaining_opponents(self):
        # 702.125a-c. Feed actual lowered terms through the current seat metric.
        from types import SimpleNamespace
        import test_undaunted as undaunted

        compiler = undaunted.UndauntedCompilerTests()
        players = {seat: SimpleNamespace(in_game=True) for seat in "ABCD"}
        host = SimpleNamespace(state=SimpleNamespace(players=players))
        for count, text in ((1, "Undaunted"), (2, "Undaunted, undaunted")):
            ir = compiler.compile(text)
            self.assertEqual("exact", ir.status)
            terms = [term for face in ir.faces for node in face.nodes for descriptor in node.handlers
                     for term in undaunted.SelfSpellCostReductionHandler().validate(descriptor).terms]
            self.assertEqual(count, len(terms))
            for remaining in ("ABCD", "ACD", "AD", "A"):
                for seat, player in players.items():
                    player.in_game = seat in remaining
                with self.subTest(text=text, remaining=remaining):
                    amounts = [dict(term.reduction)["GENERIC"] *
                               undaunted.cast_reduction_multiplier(host, "A", term.metric) for term in terms]
                    self.assertEqual([len(remaining) - 1] * count, amounts)

    def test_improvise_allocations_are_closed_in_both_payment_paths(self):
        # 702.126a. Reuse the dispatcher used by both a single keyword and
        # a granted mixed payment. Convoke must never repair a malformed list.
        import test_casting_payment_keywords as payments

        with fixture(payments.CastingPaymentKeywordRuntimeTests) as f:
            game = f.session(180126)
            engine = game.engine
            one, two, tapped, phased = f.artifacts(engine, 4)
            engine._resolve_object("B", tapped).tapped = True
            engine._resolve_object("B", phased).phased_out = True
            foreign = engine.create_token(
                "C", name="Foreign artifact", characteristics={"type_line": "Token Artifact"},
                reason="Improvise controller control",
            )[0]
            game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
            before = authoritative_state_hash(game.state)
            single = ({"kind": "improvise"},)
            for mechanics in (single, (*single, {"kind": "convoke"})):
                for submission, expected in (
                    ({}, ()), ({"improvise_cards": []}, ()), ({"improvise_cards": [one]}, (one,)),
                    *(({"improvise_cards": raw}, None) for raw in (
                        None, False, 0, "", b"", {}, [False], [one, one], [one, two],
                        [foreign], [phased], [tapped], ["absent"],
                    )),
                ):
                    with self.subTest(mechanics=mechanics, submission=submission):
                        option = {"requirements": mana_cost_to_vector("{1}{U}")[0]}
                        selected = []
                        schema = {}
                        accepted = apply_tap_payments(
                            engine, "B", option, mechanics, submission, hint=False,
                            spend_context=None, selected_cards=selected, choice_schema=schema,
                        )
                        self.assertEqual(expected is not None, accepted)
                        self.assertEqual([one, two], schema["improvise_cards"]["legal_refs"])
                        self.assertEqual(1, schema["improvise_cards"]["maximum"])
                        self.assertEqual(expected or (), tuple(card.ref for card in selected))
                        self.assertEqual(1 - len(expected or ()), option["requirements"]["GENERIC"])
                        self.assertEqual(1, option["requirements"]["U"])
                        self.assertEqual(before, authoritative_state_hash(game.state))

            # A legal Improvise prefix followed by an illegal Convoke
            # selection must leave the same price available for a retry.
            mixed = (*single, {"kind": "convoke"})
            reserved = engine._resolve_object("B", two)
            selected = [reserved]
            requirements = mana_cost_to_vector("{1}{U}")[0]
            original = dict(requirements)
            option = {"requirements": requirements}
            schema = {}

            def submit(convoke):
                return apply_tap_payments(
                    engine, "B", option, mixed,
                    {"improvise_cards": [one], "convoke_cards": convoke},
                    hint=False, spend_context=None, selected_cards=selected, choice_schema=schema,
                )

            for invalid in ([one], [two], [foreign], ["absent"]):
                with self.subTest(convoke=invalid):
                    self.assertFalse(submit(invalid))
                    self.assertEqual({"requirements": original}, option)
                    self.assertEqual(original, requirements)
                    self.assertEqual([reserved], selected)
                    self.assertEqual([one], schema["improvise_cards"]["legal_refs"])
                    self.assertNotIn(one, schema["convoke_cards"]["legal_refs"])
                    self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertTrue(submit([]))
            self.assertEqual([two, one], [card.ref for card in selected])
            self.assertEqual(0, option["requirements"]["GENERIC"])
            self.assertEqual(1, option["requirements"]["U"])
            self.assertEqual([one], option["mixed_tap_payment"]["improvise_cards"])
            self.assertEqual(original, requirements)
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_improvise_reserves_exact_artifacts_and_replays(self):
        import test_casting_payment_keywords as payments

        with fixture(payments.CastingPaymentKeywordRuntimeTests) as f:
            game = f.session(180127)
            spell, _ = f.add_real_card(game, "Arc Reactor")
            refs = f.artifacts(game.engine, 6)
            game.state.players["B"].mana_pool["C"] = 1
            selected = refs[::2] + refs[-1:]
            self.assertNotIn(spell.printed_name, json.dumps(game.packet("pilot:D", full=True)["state"]))
            f._record_replay(game, {"card": spell.ref, "improvise_cards": list(selected)}, "partial-taps")
            self.assertEqual("stack", game.state.cards[spell.object_id].zone)
            self.assertEqual(0, game.state.players["B"].mana_pool.get("C", 0))
            self.assertEqual(set(selected), {card.ref for card in game.state.cards.values()
                                              if card.ref in refs and card.tapped})

    def test_aftermath_departure_depends_on_face_and_zone(self):
        # 702.127a. Both halves are affordable, only the correct face can
        # be selected, and only Fame receives the stack exit replacement.
        import test_aftermath_rules as aftermath

        with fixture(aftermath.AftermathRuntimeTests) as f:
            for origin, face, other, destination in (
                ("hand", "Claim", "Fame", "graveyard"),
                ("graveyard", "Fame", "Claim", "exile"),
            ):
                with self.subTest(origin=origin):
                    game = f.session(180128)
                    source = f.add(game.engine, "Claim // Fame", zone=origin)
                    body = f.add(game.engine, "Generic Bound Body",
                                 zone="battlefield" if origin == "graveyard" else "graveyard")
                    action = f.ready(game, source, {"B": 1, "C": 1, "R": 1})
                    f.checkpoint(game)
                    self.assertEqual(face, action["face"])
                    command = {"action_id": action["id"], "targets": [body.ref], "pay": "auto"}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:A", {**command, "face": other}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                    replacement = aftermath.fixed_cast_lifecycle_stack_replacement(game.state.cards[source.object_id])
                    self.assertEqual(face == "Fame", replacement is not None)
                    f.resolve(game)
                    self.assertEqual(destination, game.state.cards[source.object_id].zone)
                    f.replay(game, load=True)

    def test_embalmed_designation_depends_on_origin_not_zombie_type(self):
        # 702.128a-b, 702.129a. Both are Zombie copies without mana costs,
        # but only the token made by Embalm carries its creation designation.
        import test_graveyard_copy_keywords as copies

        with fixture(copies.GraveyardCopyRuntimeTests) as f:
            for name, mana, color, size, embalmed in (
                ("Sacred Cat", {"W": 1}, "W", 1, True),
                ("Adorned Pouncer", {"W": 2, "C": 3}, "B", 4, False),
            ):
                with self.subTest(name=name):
                    game = f.session(180129)
                    source = f.add(game.engine, name, zone="graveyard")
                    action = f.ready(game, source, mana)
                    f.checkpoint(game)
                    accepted = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertEqual("exile", game.state.cards[source.object_id].zone)
                    self.assertFalse(any(card.is_token for card in game.state.cards.values()))
                    f.resolve(game)
                    token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
                    data = game.engine._effective_card_data(token)
                    self.assertEqual([color], data["colors"])
                    self.assertEqual("", data["mana_cost"])
                    for subtype in ("Zombie", "Cat"):
                        self.assertIn(subtype, data["type_line"])
                    self.assertEqual((size, size), tuple(game.engine._numeric_stat(token.object_id, key)
                                                        for key in ("power", "toughness")))
                    self.assertIs(embalmed, token.annotations.get(EMBALMED_DESIGNATION, False))
                    self.assertNotIn(EMBALMED_DESIGNATION, game.state.cards[source.object_id].annotations)
                    f.replay(game, load=True)

    def test_afflict_once_for_two_blockers_and_only_the_defender(self):
        # 702.130a. The second blocker isn't another becomes-blocked event.
        import test_fixed_keyword_event_effects as events

        with fixture(events.FixedKeywordEventEffectRuntimeTests) as f:
            for count in (0, 1, 2):
                with self.subTest(count=count):
                    game = f.session(180130 + count)
                    engine = game.engine
                    source = f.add_card(engine, seat="A", name="Afflict Event Fixture",
                                        ref="blocked", zone="battlefield")
                    program = f.register(engine, source)
                    blockers = [engine.create_token("B", name=f"Guard {index}", characteristics={
                        "type_line": "Token Creature — Soldier", "power": "2", "toughness": "2",
                    })[0] for index in range(2)]
                    source.attacking = "B"
                    state = game.state
                    state.active_player = "A"
                    state.phase_index = 6
                    state.phase = "combat"
                    state.step = "declare_blockers"
                    state.combat = events.CombatState(
                        attackers_declared=True, had_attacking_creature=True,
                        attackers={source.object_id: "B"}, defending_players=["B"],
                        attack_target_context={source.object_id: {
                            "target": "B", "kind": "player", "defending_player": "B",
                        }},
                    )
                    life = {seat: player.life for seat, player in state.players.items()}
                    engine._begin_blocker_decisions()
                    result = game.act("pilot:B", {"a": "block", "blk": {
                        ref: source.ref for ref in blockers[:count]
                    }})
                    self.assertTrue(result.ok, result.summary)
                    triggers = [item for item in game.state.stack if item.semantic_key == program.key]
                    self.assertEqual(int(count > 0), len(triggers))
                    if count:
                        self.assertEqual("B", triggers[0].context["defending_player"])
                        self.assertEqual(life["B"], game.state.players["B"].life)
                        f.resolve_top(engine)
                        self.assertEqual(life["B"] - 2, game.state.players["B"].life)
                        self.assertEqual(
                        {seat: total - (2 if count and seat == "B" else 0) for seat, total in life.items()},
                        {seat: player.life for seat, player in game.state.players.items()},
                    )

    def test_afflict_instances_keep_their_own_amounts(self):
        # 702.130b. Runtime multiplicity is exercised separately with a grant.
        import test_fixed_keyword_event_effects as events

        with fixture(events.FixedKeywordEventEffectCompilerTests) as f:
            base = f.db.lookup("Afflict Event Fixture")
            for text, amounts in (("Afflict 2", [2]), ("Afflict 2, afflict 3", [2, 3]),
                                  ("Afflict 2, afflict 2", [2, 2])):
                with self.subTest(text=text):
                    ir = compile_oracle_card(replace(base, oracle_text=text),
                                             capability_registry=f.capabilities,
                                             capability_profile="commander_review")
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                    nodes = ir.faces[0].nodes
                    self.assertEqual(len(amounts), len({node.node_id for node in nodes}))
                    self.assertEqual(["creature.becomes_blocked"] * len(amounts), [node.event for node in nodes])
                    self.assertEqual(
                        [{"op": "lose_life", "player": "$context.defending_player", "amount": value}
                         for value in amounts],
                        [dict(node.effects[0]) for node in nodes],
                    )

    def test_ascend_reapplies_before_entry_observation_without_sharing_the_marker(self):
        # 702.131b-d: only a player with an active Ascend source receives the marker.
        import test_ascend_city_blessing as ascend
        import quorune.zone_transitions as zones

        with fixture(ascend.AscendRuntimeTests) as f:
            for lands in (8, 9):
                with self.subTest(lands=lands):
                    game = f.session(180135 + lands)
                    f.lands(game.engine, lands)
                    f.lands(game.engine, 10, seat="C")
                    source = f.add(game.engine, "Skymarcher Aspirant", zone="hand", ref="arriving")
                    f.prepare(game, mana={"W": 1})
                    f.checkpoint(game)
                    observed = []
                    dispatch = zones.dispatch_zone_change_occurrence

                    def observe(host, occurrence, card, **kwargs):
                        if card.object_id == source.object_id and occurrence.destination == "battlefield":
                            keywords = occurrence.current_characteristics.get("keywords", ())
                            observed.append((f.blessed(game), "flying" in {word.casefold() for word in keywords}))
                        return dispatch(host, occurrence, card, **kwargs)

                    with patch.object(zones, "dispatch_zone_change_occurrence", side_effect=observe):
                        f.cast(game, "A", source)
                        f.resolve(game)
                    self.assertEqual([(lands == 9, lands == 9)], observed)
                    self.assertFalse(f.blessed(game, "C"))
                    self.assertNotIn("citys_blessing", game.state.players["A"].counters)
                    f.replay(game, load=True)

    def test_ascend_spell_checks_its_controller_on_resolution(self):
        import test_ascend_city_blessing as ascend

        with fixture(ascend.AscendRuntimeTests) as f:
            for lands in (9, 10):
                with self.subTest(lands=lands):
                    game = f.session(180141 + lands)
                    f.lands(game.engine, lands)
                    f.lands(game.engine, 10, seat="B")
                    spell = f.add(game.engine, "Generic Ascend Sorcery", zone="hand")
                    f.prepare(game)
                    f.checkpoint(game)
                    f.cast(game, "A", spell)
                    self.assertFalse(f.blessed(game))
                    f.resolve(game)
                    self.assertEqual(lands == 10, f.blessed(game))
                    self.assertFalse(f.blessed(game, "B"))
                    drawn = game.state.cards[game.state.players["A"].zones["hand"][-1]].ref
                    for seat in "BCD":
                        self.assertNotIn(drawn, json.dumps(game.packet("pilot:" + seat, full=True)))
                    f.replay(game, load=True)

    def test_assist_cannot_replace_colored_mana_even_if_helper_has_white(self):
        # 702.132a. With four mana available the helper can pay at most
        # three. Both mana windows must finish before contributing.
        import test_assist_payment as assist

        with fixture(assist.AssistRuntimeTests) as f:
            game = f.session(180132)
            spell = f.add(game.engine, "Bring Down", zone="hand")
            target = f.add(game.engine, "Ancient Brontodon", seat="C")
            game.state.players["B"].mana_pool.update({"W": 4})
            f.prepare(game, mana={"W": 1})
            f.checkpoint(game)
            action = f._cast_offer(game, spell)
            f._act(game, "A", action["id"], targets=[target.ref], pay="auto", assist_helper="B")
            for actor, stage in (("B", "helper_mana"), ("A", "caster_mana")):
                f._frame(game, stage)
                f._act(game, actor, "assist:finish-mana")
            f._frame(game, "helper_payment")
            before = authoritative_state_hash(game.state)
            for seat, amount in (("B", 4), ("C", 3), ("A", 3)):
                rejected = game.act("pilot:" + seat, {"action_id": "assist:contribute", "assist_amount": amount})
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            f._act(game, "B", "assist:contribute", assist_amount=3)
            f._frame(game, "caster_payment")
            f._act(game, "A", "assist:pay")
            self.assertEqual([0, 1], [game.state.players[seat].mana_pool.get("W", 0) for seat in "AB"])
            self.assertEqual("stack", game.state.cards[spell.object_id].zone)
            f.replay(game, load=True)

    def test_jump_start_and_escape_have_different_stack_exit_rules(self):
        # 702.133a vs 702.138a-b: same origin and cancellation, distinct payments.
        import test_fixed_zone_cast_lifecycles as lifecycle

        with fixture(lifecycle.FixedZoneCastLifecycleRuntimeTests) as f:
            for method, name, color, field, destination in (
                ("jump-start", "Jump-start Lifecycle Fixture", "U", "discard_cards", "exile"),
                ("escape", "Escape Lifecycle Fixture", "B", "exile_cards", "graveyard"),
            ):
                with self.subTest(method=method):
                    game = f.session(180133)
                    engine = game.engine
                    source = f.add_card(game, name=name, ref="spell", zone="graveyard")
                    discard = f.add_card(game, name="Sol Ring", ref="discard", register=False)
                    others = [f.add_card(game, name="Sol Ring", ref=f"exile-{i}", zone="graveyard",
                                         register=False) for i in range(2)]
                    game.state.players["A"].mana_pool.update({"C": 2, color: 1})
                    f.prepare_main(game)
                    offer = f.action(engine, card=source, action="cast")
                    option = next(row for row in offer["cost_options"] if row["id"] == method)
                    legal = option["choice_schema"][field]["legal_refs"]
                    self.assertNotIn(source.ref, legal)
                    self.assertEqual(method == "jump-start", discard.ref in legal)
                    for other in others:
                        self.assertEqual(method == "escape", other.ref in legal)
                    refs = [discard.ref] if method == "jump-start" else [card.ref for card in others]
                    engine.permissions.invalidate_current()
                    engine._cast("A", {"card": source.ref, "from": "graveyard", "cost_option": method,
                                       field: refs, "pay": "auto"})
                    self.assertEqual("stack", source.zone)
                    self.assertEqual("graveyard" if method == "jump-start" else "hand", discard.zone)
                    self.assertEqual(["exile" if method == "escape" else "graveyard"] * 2,
                                     [card.zone for card in others])
                    engine._counter_stack_item(game.state.stack[-1].ref, reason="fixture", countered_by="B")
                    self.assertEqual(destination, game.state.cards[source.object_id].zone)

    def test_same_graveyard_card_only_escapes_via_paid_escape(self):
        # 702.138a-c. Hold zone, card, mana, fodder and initial state constant.
        import test_escaped_entry_counters as escape

        with fixture(escape.EscapedEntryCounterRuntimeTests) as f:
            for escaped in (False, True):
                with self.subTest(escaped=escaped):
                    game = f.session(180138)
                    source = f.add(game.engine, "Generic Escape Method Control", zone="graveyard")
                    fodder = [f.add(game.engine, "Generic Bound Plains", zone="graveyard",
                                    ref=f"payment-{i}") for i in range(4)]
                    f.prepare(game, mana={"C": 5, "G": 2})
                    f.checkpoint(game)
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    offer = next(row for row in actions if row.get("card") == source.ref)
                    self.assertEqual({"normal", "escape"}, {opt["id"] for opt in offer["cost_options"]})
                    command = {"action_id": offer["id"], "pay": "auto", "cost_option": "escape"}
                    refs = [card.ref for card in fodder]
                    before = authoritative_state_hash(game.state)
                    for wrong in (refs[:-1], refs[:-1] + [source.ref], refs[:-1] + [refs[0]]):
                        self.assertFalse(game.act("pilot:A", {**command, "exile_cards": wrong}).ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    if escaped:
                        command["exile_cards"] = refs
                    else:
                        command["cost_option"] = "normal"
                    accepted = game.act("pilot:A", command)
                    self.assertTrue(accepted.ok, accepted.summary)
                    context = game.state.stack[-1].context
                    self.assertEqual("graveyard", context["cast_origin"])
                    self.assertEqual("escape" if escaped else None,
                                     (context.get("fixed_cast_lifecycle") or {}).get("kind"))
                    self.assertEqual(["exile" if escaped else "graveyard"] * 4,
                                     [game.state.cards[card.object_id].zone for card in fodder])
                    game = f.replay(game, load=True)
                    f.resolve(game)
                    permanent = game.state.cards[source.object_id]
                    self.assertEqual("battlefield", permanent.zone)
                    self.assertEqual({"+1/+1": 3} if escaped else {}, permanent.counters)
                    f.replay(game, load=True)

    def test_escape_with_ability_is_not_a_counter_or_unconditional_grant(self):
        # 702.138d remains unsupported. The ability must depend on the
        # actual method and cannot be lowered to a static printed keyword.
        import test_escaped_entry_counters as escape

        registry = load_default_capability_registry()
        for text, exact in (
            ("Flying", True),
            ("This creature escapes with three +1/+1 counters on it.", True),
            ("This creature escapes with flying.", False),
            ("This creature escapes with haste.", False),
        ):
            with self.subTest(text=text):
                source = escape.record(text, "Creature")
                if text == "Flying":
                    source = replace(source, keywords=("Flying",))
                ir = compile_oracle_card(source, capability_registry=registry)
                self.assertEqual(exact, ir.status == "exact", ir.material_residuals)
                if not exact:
                    self.assertTrue(ir.material_residuals)

    def test_granted_afflict_adds_a_trigger_without_changing_the_defender(self):
        # 702.130a-b. Keep the blocker under B's control but owned by C.
        # The printed and equipment instances each contribute one loss.
        import test_granted_keyword_events as granted

        with fixture(granted.GrantedKeywordEventNativeTests) as f:
            for equip in (False, True):
                with self.subTest(equip=equip):
                    game, source, blocker, _, private = f.afflict_fixture(180139)
                    dagger = f.add(game.engine, "Dagger of the Worthy", ref="optional-afflict")
                    f.prepare(game, mana={"U": 4, "C": 20})
                    f.checkpoint(game)
                    if equip:
                        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                        action = next(row for row in actions if row.get("source") == dagger.ref
                                      and row["id"].startswith("activate:"))
                        accepted = game.act("pilot:A", {"action_id": action["id"], "targets": [source.ref],
                                                        "pay": "auto"})
                        self.assertTrue(accepted.ok, accepted.summary)
                        self.assertIsNone(f.resolve(game))
                    f.attack(game, source)
                    f.block(game, source, blocker)
                    expected = 1 + int(equip)
                    f.until(game, lambda current: len(current.state.stack) >= expected)
                    self.assertEqual([source.object_id] * expected,
                                     [item.source_object_id for item in game.state.stack])
                    self.assertEqual(40, game.state.players["B"].life)
                    game = f.replay(game, load=True)
                    self.assertIsNone(f.resolve(game))
                    self.assertEqual([40, 40 - expected, 40, 40],
                                     [game.state.players[seat].life for seat in "ABCD"])
                    self.assertNotIn(private["C"].ref, json.dumps(game.packet("pilot:B", full=True)))
                    f.replay(game, load=True)

    def test_improvise_advice_and_submission_exclude_reserved_object_identity(self):
        # The reservation may be a separate snapshot of the same card.
        # A differing transient field must not make it a second resource.
        from copy import deepcopy
        import test_casting_payment_keywords as payments

        with fixture(payments.CastingPaymentKeywordRuntimeTests) as f:
            game = f.session(180140)
            engine = game.engine
            reserved, open_ref = f.artifacts(engine, 2)
            snapshot = deepcopy(engine._resolve_object("B", reserved))
            snapshot.tapped = True
            before = authoritative_state_hash(game.state)
            for hint, refs, accepted in ((True, [], True), (False, [reserved], False),
                                         (False, [open_ref], True)):
                with self.subTest(hint=hint, refs=refs):
                    selected = [snapshot]
                    option = {"requirements": mana_cost_to_vector("{1}")[0]}
                    schema = {}
                    result = apply_tap_payments(
                        engine, "B", option, ({"kind": "improvise"},), {"improvise_cards": refs},
                        hint=hint, spend_context=None, selected_cards=selected, choice_schema=schema,
                    )
                    self.assertEqual(accepted, result)
                    self.assertEqual([open_ref], schema["improvise_cards"]["legal_refs"])
                    self.assertEqual([reserved, open_ref] if accepted else [reserved],
                                     [card.ref for card in selected])
                    self.assertEqual(0 if accepted else 1, option["requirements"]["GENERIC"])
                    if hint:
                        self.assertEqual([open_ref], option["recommended_payment_refs"]["improvise_cards"])
                    self.assertEqual(before, authoritative_state_hash(game.state))

    def _issued_history_cast(self, game, card):
        # Read the actual priority decision. Rebuilding an offer between a
        # checkpoint and submission would exercise a second catalog query.
        from quorune.permissions import decision_context_for_capability

        decision = game.state.pending_decision
        self.assertEqual("priority", decision.kind)
        capability = game.engine.permissions.capability_for("pilot:A")
        self.assertEqual("A", capability.actor)
        catalog = decision_context_for_capability(decision, capability)["legal"]["actions"]
        current = game.state.cards[card.object_id]
        self.assertEqual("hand", current.zone)
        action, = [row for row in catalog
                   if row["action"] == "cast" and row.get("card") == current.ref]
        return action

    def _deny_history_price(self, game, card, price, *, payment=None):
        action = self._issued_history_cast(game, card)
        command = {"action_id": action["id"], "cost_option": price, "pay": "auto"}
        if payment is not None:
            command.update(pay="manual", payment=payment)
        before = authoritative_state_hash(game.state)
        decision_id = game.state.pending_decision.decision_id
        command_count = len(game.commands)
        attempt_count = len(game.decisions)
        mana = dict(game.state.players["A"].mana_pool)
        history = tuple(game.state.turn_history.events)
        result = game.act("pilot:A", command)
        self.assertFalse(result.ok, result.summary)
        self.assertFalse(result.state_changed)
        self.assertEqual(attempt_count + 1, len(game.decisions))
        attempt = game.decisions[-1]
        self.assertEqual(decision_id, attempt["decision_id"])
        self.assertFalse(attempt["accepted"])
        self.assertEqual("cast", attempt["action"])
        self.assertEqual(price, attempt["payload"]["cost_option"])
        self.assertEqual(before, attempt["before_state_hash"])
        if payment is not None:
            self.assertEqual(payment, attempt["payload"]["payment"])
        self.assertEqual(before, attempt["after_state_hash"], (price, result.summary))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(command_count, len(game.commands))
        self.assertEqual(mana, game.state.players["A"].mana_pool)
        self.assertEqual(history, tuple(game.state.turn_history.events))
        self.assertEqual(decision_id, game.state.pending_decision.decision_id)
        self.assertEqual(action, self._issued_history_cast(game, card))

    def _accept_history_price(self, game, card, price, amount):
        action = self._issued_history_cast(game, card)
        self.assertIn(price, [option["id"] for option in action["cost_options"]])
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", {"action_id": action["id"], "cost_option": price, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(before, game.commands[-1]["before_state_hash"])
        self.assertEqual(price, game.commands[-1]["payload"]["cost_option"])
        self.assertEqual(authoritative_state_hash(game.state), game.commands[-1]["after_state_hash"])
        item, = [spell for spell in game.state.stack if spell.card_object_id == card.object_id]
        self.assertEqual(("A", "hand", amount),
                         (item.controller, item.context["cast_origin"], item.context["mana_spent_total"]))
        self.assertEqual(5, game.engine.card_record(game.state.cards[card.object_id]).mana_value)

    def test_surge_and_spectacle_reject_ineligible_prices_then_cast_and_replay(self):
        # CR 702.117a and 702.137a. Each scene starts with one issued
        # priority decision, after all out-of-band setup has finished.
        import test_fixed_public_alternative_costs as public

        spectacle = "spectacle-alternative-ab1"
        surge = "surge-alternative-ab1"
        with fixture(public.FixedPublicAlternativeCostRuntimeTests) as f:
            def window(*, opponent_loss):
                game = f.session(180117, players=4)
                first = f.add_card(game, name="Spectacle Rogue", ref="discount-rogue")
                second = f.add_card(game, name="Surge Wizard", ref="discount-wizard")
                game.state.players["A"].mana_pool.update({"B": 4, "U": 4})
                if opponent_loss:
                    life = game.state.players["D"].life
                    public.pay_life_cost(game.engine, "D", 1)
                    self.assertEqual(life - 1, game.state.players["D"].life)
                f.prepare_main(game)
                game.initial_checkpoint = public.checkpoint_envelope(game.state)
                game.commands.clear()
                game.decisions.clear()
                return game, first, second

            clean, rogue, wizard = window(opponent_loss=False)
            for card, discount in ((rogue, spectacle), (wizard, surge)):
                self.assertEqual({"normal"}, set(f.options(self._issued_history_cast(clean, card))))
                self._deny_history_price(clean, card, discount)
            self.assertFalse(clean.state.stack)
            self._accept_history_price(clean, rogue, "normal", 5)
            self.assertEqual(3, sum(clean.state.players["A"].mana_pool.values()))

            game, first, second = window(opponent_loss=True)
            self.assertEqual({"normal", spectacle}, set(f.options(self._issued_history_cast(game, first))))
            self.assertEqual({"normal"}, set(f.options(self._issued_history_cast(game, second))))
            self._deny_history_price(game, second, surge)
            self.assertEqual(game.initial_checkpoint["state_hash"], authoritative_state_hash(game.state))
            # The price is legal now, but one blue mana cannot pay {B}.
            self._deny_history_price(game, first, spectacle, payment={"U": 1})
            self._accept_history_price(game, first, spectacle, 1)
            self.assertEqual(3, game.state.players["A"].mana_pool["B"])
            self.assertEqual(4, game.state.players["A"].mana_pool["U"])
            self.assertEqual(["A"], [event.actor for event in game.engine._current_turn_history("spell_cast")])
            for seat in "BCD":
                visible = json.dumps(game.packet("pilot:" + seat, full=True))
                self.assertNotIn(second.ref, visible)
                self.assertNotIn(second.object_id, visible)
            for _ in range(16):
                if not game.state.stack:
                    break
                actor, = game.state.pending_decision.actors
                passed = game.act("pilot:" + actor, {"action_id": "pass"})
                self.assertTrue(passed.ok, passed.summary)
            self.assertFalse(game.state.stack)
            self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
            self.assertEqual({"normal", surge}, set(f.options(self._issued_history_cast(game, second))))
            self._deny_history_price(game, second, spectacle)
            self._deny_history_price(game, second, surge, payment={"B": 1})
            self._accept_history_price(game, second, surge, 1)
            self.assertEqual(3, game.state.players["A"].mana_pool["U"])
            self.assertEqual(3, game.state.players["A"].mana_pool["B"])
            self.assertEqual(["A", "A"], [event.actor for event in game.engine._current_turn_history("spell_cast")])
            expected = authoritative_state_hash(game.state)
            with public.tempfile.TemporaryDirectory() as temporary:
                path = public.Path(temporary) / "alternative-history"
                game.save(path)
                replay = public.replay_record(path, f.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(expected, replay["final_state_hash"])

    def test_lost_improvise_grant_undoes_mana_and_preserves_unrelated_artifact(self):
        # Losing the provider during mana payment invalidates the grant
        # even when the selected artifact itself is still legal to tap.
        import test_casting_payment_keywords as payments

        with fixture(payments.BattlefieldSpellPaymentGrantTests) as f:
            game = f.session(180142)
            engine = game.engine
            grant = f.add(engine, "Inspiring Statuary")
            artifact = f.add(engine, "Ichor Wellspring")
            spell = f.add(engine, "Lone Missionary", zone="hand")
            for card in (grant, artifact, spell):
                f.assert_closed(game, card)
            f.prepare(game, mana={"W": 1})
            f.checkpoint(game)
            offer = payments.build_cast_offer(engine, "A", spell)
            self.assertEqual("payable", offer.status)
            schema = offer.cost_options[0].to_dict()["choice_schema"]["improvise_cards"]
            self.assertCountEqual([grant.ref, artifact.ref], schema["legal_refs"])
            self.assertEqual(1, schema["maximum"])
            command = {"action_id": "cast:" + spell.ref, "improvise_cards": [artifact.ref], "pay": "auto"}
            before = authoritative_state_hash(game.state)
            pay = engine._pay_for_cost

            def pay_then_lose_grant(*args, **kwargs):
                paid = pay(*args, **kwargs)
                engine.move_card(grant.object_id, "graveyard", log=False)
                return paid

            with patch.object(engine, "_pay_for_cost", side_effect=pay_then_lose_grant) as payment:
                denied = game.act("pilot:A", command)
                payment.assert_called_once()
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
            accepted = game.act("pilot:A", command)
            self.assertTrue(accepted.ok, accepted.summary)
            self.assertTrue(game.state.cards[artifact.object_id].tapped)
            self.assertFalse(game.state.cards[grant.object_id].tapped)
            self.assertEqual("stack", game.state.cards[spell.object_id].zone)
            self.assertEqual(0, game.state.players["A"].mana_pool.get("W", 0))
            f.replay(game, load=True)

    def test_repeated_undaunted_loses_two_discounts_when_one_opponent_leaves(self):
        # 702.125a-c. Changing a single seat must change each live instance.
        import test_undaunted as undaunted

        with fixture(undaunted.UndauntedRuntimeTests) as f:
            for concede, generic in ((False, 1), (True, 3)):
                with self.subTest(concede=concede):
                    game = f.session(180143)
                    spell = f.add(game.engine, "Generic Repeated Undaunted", zone="hand")
                    game.state.players["A"].mana_pool.update({"C": 3, "U": 1})
                    f.prepare(game, actor="D" if concede else "A")
                    f.checkpoint(game)
                    if concede:
                        result = game.act("pilot:D", {"action_id": "concede", "confirm_concede": True})
                        self.assertTrue(result.ok, result.summary)
                    self.assertEqual(not concede, game.state.players["D"].in_game)
                    cost = f.cost(game, spell)
                    self.assertEqual((generic, 1), (cost["GENERIC"], cost["U"]))
                    command = {"action_id": "cast:" + spell.ref, "cost_option": "normal", "pay": "manual"}
                    before = authoritative_state_hash(game.state)
                    rejected = game.act("pilot:A", {**command, "payment": {"C": generic - 1, "U": 1}})
                    self.assertFalse(rejected.ok, rejected.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    accepted = game.act("pilot:A", {**command, "payment": {"C": generic, "U": 1}})
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertEqual(3 - generic, sum(game.state.players["A"].mana_pool.values()))
                    game = f.replay(game, load=True)
                    before_hand = set(game.state.players["A"].zones["hand"])
                    f.resolve(game)
                    drawn, = set(game.state.players["A"].zones["hand"]) - before_hand
                    for seat in "BC":
                        self.assertNotIn(game.state.cards[drawn].ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                    f.replay(game, load=True)

    def test_two_ascend_holders_keep_the_public_marker_after_source_loss(self):
        # 702.131b-c. Simultaneous holders are independent and neither
        # consumes the other's designation when its last source leaves.
        import test_ascend_city_blessing as ascend

        with fixture(ascend.AscendRuntimeTests) as f:
            game = f.session(180144)
            for seat in "AD":
                f.lands(game.engine, 9, seat=seat)
            original = f.add(game.engine, "Skymarcher Aspirant", zone="hand", ref="first-aspirant")
            replacement = f.add(game.engine, "Skymarcher Aspirant", zone="hand", ref="next-aspirant")
            steal = f.add(game.engine, "Generic Event Subject Control", seat="D", zone="hand")
            bounce = f.add(game.engine, "Generic Damage Source Bounce", zone="hand")
            f.prepare(game, mana={"W": 3, "U": 1})
            game.state.players["D"].mana_pool["W"] = 1
            f.checkpoint(game)
            f.cast(game, "A", original)
            f.resolve(game)
            self.assertEqual([True, False], [f.blessed(game, seat) for seat in "AD"])
            f.cast(game, "D", steal, [game.state.cards[original.object_id].ref])
            f.resolve(game)
            self.assertEqual(9, len(game.state.players["A"].zones["battlefield"]))
            self.assertEqual([True, True], [f.blessed(game, seat) for seat in "AD"])
            f.cast(game, "A", bounce, [game.state.cards[original.object_id].ref])
            f.resolve(game)
            self.assertEqual(9, len(game.state.players["D"].zones["battlefield"]))
            players = game.packet("pilot:B", full=True)["state"]["players"]
            for seat in "AD":
                self.assertTrue(players[seat]["citys_blessing"])
            f.cast(game, "A", replacement)
            f.resolve(game)
            self.assertEqual([True, False, False, True], [f.blessed(game, seat) for seat in "ABCD"])
            f.replay(game, load=True)

    def test_printed_improvise_rechecks_current_type_after_mana_payment(self):
        # 702.126a. Neither control nor tapped status changes. Only the
        # artifact type disappears after the plan and before committing taps.
        import test_casting_payment_keywords as payments

        with fixture(payments.CastingPaymentKeywordRuntimeTests) as f:
            game = f.session(180145)
            engine = game.engine
            spell, _ = f.add_real_card(game, "Arc Reactor")
            refs = f.artifacts(engine, 4)
            artifact = engine._resolve_object("B", refs[0])
            game.state.players["B"].mana_pool["C"] = 1
            engine.permissions.invalidate_current()
            engine._grant_priority("B")
            engine.pump()
            command = {"a": "cast", "card": spell.ref, "improvise_cards": list(refs)}
            before = authoritative_state_hash(game.state)
            pay = engine._pay_for_cost
            original_data = engine._effective_card_data
            changed = False
            observed = []

            def pay_then_change_type(*args, **kwargs):
                nonlocal changed
                paid = pay(*args, **kwargs)
                changed = True
                return paid

            def current_data(card, *args, **kwargs):
                data = original_data(card, *args, **kwargs)
                if changed and getattr(card, "object_id", None) == artifact.object_id:
                    observed.append(card.ref)
                    return {**data, "type_line": "Token Enchantment"}
                return data

            with patch.object(engine, "_pay_for_cost", side_effect=pay_then_change_type), \
                    patch.object(engine, "_effective_card_data", side_effect=current_data):
                result = game.act("pilot:B", command)
            self.assertFalse(result.ok, result.summary)
            self.assertTrue(changed)
            self.assertIn(refs[0], observed)
            self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:B", command)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("stack", game.state.cards[spell.object_id].zone)
            self.assertTrue(all(engine._resolve_object("B", ref).tapped for ref in refs))

    def test_improvise_revalidation_preserves_independent_tap_roles(self):
        from types import SimpleNamespace
        from quorune.rules.casting.mixed_tap_payment import MIXED_TAP_PAYMENT_FIELD, revalidate_mixed_tap_payment
        from quorune.rules.casting.post_mana_checks import revalidate_resources_after_mana
        from quorune.rules.casting.model import CastProposalError
        import test_casting_payment_keywords as payments

        with fixture(payments.CastingPaymentKeywordRuntimeTests) as f:
            game = f.session(180146)
            engine = game.engine
            spell, _ = f.add_real_card(game, "Arc Reactor")
            artifact_ref, spare_ref = f.artifacts(engine, 2)
            artifact = engine._resolve_object("B", artifact_ref)
            creature_ref = engine.create_token("B", name="Independent payer", characteristics={
                "type_line": "Token Creature — Spirit", "power": "1", "toughness": "1",
            }, reason="Other tap price")[0]
            creature = engine._resolve_object("B", creature_ref)
            proposal = SimpleNamespace(seat="B", tap_cost_refs=(creature_ref, artifact_ref))
            mixed = {MIXED_TAP_PAYMENT_FIELD: {"schema_version": 1, "improvise_cards": [artifact_ref]}}
            plain = {"choice_schema": {"improvise_cards": {"legal_refs": [artifact_ref, spare_ref]}}}

            def recheck_plain():
                with patch("quorune.rules.casting.additional_tap_costs.validate_fixed_tap_payment",
                           return_value=(creature,)):
                    revalidate_resources_after_mana(engine, proposal, spell, plain, {})

            def recheck_mixed():
                with patch("quorune.rules.casting.costs.revalidate_convoke_payment",
                           return_value=SimpleNamespace(selected_refs=(creature_ref,))):
                    revalidate_mixed_tap_payment(engine, proposal, mixed)

            for invalid in ([spare_ref], [artifact_ref] * 2, [creature_ref], [None], "", {}, False):
                with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                    # Validate via the live mixed snapshot owner. The other tap
                    # role remains fixed even when the Improvise list is malformed.
                    with patch("quorune.rules.casting.costs.revalidate_convoke_payment",
                               return_value=SimpleNamespace(selected_refs=(creature_ref,))):
                        revalidate_mixed_tap_payment(engine, proposal, {
                            MIXED_TAP_PAYMENT_FIELD: {"schema_version": 1, "improvise_cards": invalid},
                        })
            for attr in ("phased_out", "tapped"):
                for unavailable in (False, True):
                    with self.subTest(attr=attr, unavailable=unavailable):
                        setattr(artifact, attr, unavailable)
                        before = authoritative_state_hash(game.state)
                        if unavailable:
                            with self.assertRaises(ValueError):
                                recheck_mixed()
                            with self.assertRaises(CastProposalError) as failure:
                                recheck_plain()
                            self.assertEqual("stale_improvise_payment", failure.exception.reason)
                        else:
                            recheck_mixed()
                            recheck_plain()
                        self.assertEqual(before, authoritative_state_hash(game.state))
                        setattr(artifact, attr, False)
            with patch("quorune.rules.casting.costs.revalidate_convoke_payment",
                       return_value=SimpleNamespace(selected_refs=(artifact_ref,))):
                with self.assertRaisesRegex(ValueError, "mixed payment resource"):
                    revalidate_mixed_tap_payment(engine, proposal, mixed)

    def test_mandatory_creature_taps_are_separate_from_optional_improvise(self):
        # The selected tap list includes two creatures without artifact
        # type. Only the third object contributes toward generic mana.
        import test_fixed_tap_additional_costs as taps

        with fixture(taps.FixedTapCostRuntimeTests) as f:
            for use_artifact in (False, True):
                with self.subTest(use_artifact=use_artifact):
                    game = f.session(180147)
                    spell = f.add(game.engine, "Generic Fixed Tap Improvise", zone="hand")
                    mandatory = [f.add(game.engine, "Generic Bound Body", ref=f"mandatory-{i}") for i in range(2)]
                    artifact = f.add(game.engine, "Generic Bound Mentor", ref="optional-artifact")
                    f.fund(game, {"C": 2, "U": 1})
                    offer = f.offered(game, spell)
                    option, = offer["cost_options"]
                    command = {"action_id": offer["id"], "cost_option": option["id"], "pay": "auto",
                               "tap_cost_cards": [card.ref for card in mandatory]}
                    before = authoritative_state_hash(game.state)
                    for invalid in ([mandatory[0].ref], [artifact.ref, artifact.ref]):
                        result = game.act("pilot:A", {**command, "improvise_cards": invalid})
                        self.assertFalse(result.ok)
                        self.assertEqual(before, authoritative_state_hash(game.state))
                    if use_artifact:
                        command["improvise_cards"] = [artifact.ref]
                    accepted = game.act("pilot:A", command)
                    self.assertTrue(accepted.ok, accepted.summary)
                    self.assertTrue(all(game.state.cards[card.object_id].tapped for card in mandatory))
                    self.assertEqual(use_artifact, game.state.cards[artifact.object_id].tapped)
                    self.assertEqual(int(use_artifact), sum(game.state.players["A"].mana_pool.values()))
                    hand = set(game.state.players["A"].zones["hand"])
                    self.assertIsNone(f.resolve(game))
                    drawn = set(game.state.players["A"].zones["hand"]) - hand
                    self.assertEqual(3, len(drawn))
                    projection = json.dumps(game.packet("pilot:B", full=True))
                    for object_id in drawn:
                        self.assertNotIn(game.state.cards[object_id].ref, projection)
                    f.replay(game, load=True)

    def test_external_improvise_validation_uses_the_same_selected_set(self):
        # A battlefield grant must validate its own selection after mana
        # abilities. An unselected artifact may disappear harmlessly.
        from types import SimpleNamespace
        from quorune.rules.casting.model import CastProposalError
        from quorune.rules.casting.post_mana_checks import revalidate_resources_after_mana
        from quorune.semantic_runtime.spell_payment_grants import SPELL_PAYMENT_GRANT_FIELD
        import test_casting_payment_keywords as payments

        with fixture(payments.CastingPaymentKeywordRuntimeTests) as f:
            game = f.session(180148)
            engine = game.engine
            spell, _ = f.add_real_card(game, "Arc Reactor")
            selected, other = f.artifacts(engine, 2)
            proposal = SimpleNamespace(seat="B", origin="hand", type_line="Artifact", tap_cost_refs=(selected,))
            option = {SPELL_PAYMENT_GRANT_FIELD: {"improvise": [selected]}}
            with patch("quorune.rules.casting.post_mana_checks.revalidate_spell_payment_grant") as grant:
                for unavailable in (other, selected):
                    with self.subTest(unavailable=unavailable):
                        artifact = engine._resolve_object("B", unavailable)
                        artifact.tapped = True
                        before = authoritative_state_hash(game.state)
                        if unavailable == selected:
                            with self.assertRaises(CastProposalError) as failure:
                                revalidate_resources_after_mana(engine, proposal, spell, option, {})
                            self.assertEqual("stale_spell_payment_grant", failure.exception.reason)
                        else:
                            revalidate_resources_after_mana(engine, proposal, spell, option, {})
                        self.assertEqual(before, authoritative_state_hash(game.state))
                        artifact.tapped = False
                self.assertEqual(2, grant.call_count)

    def test_printed_improvise_rejects_falsey_submission_when_full_mana_is_available(self):
        # Insufficient funds cannot explain rejection: the same state must
        # cast without tapping anything once the malformed field is omitted.
        import test_casting_payment_keywords as payments

        with fixture(payments.CastingPaymentKeywordRuntimeTests) as f:
            game = f.session(180149)
            spell, _ = f.add_real_card(game, "Arc Reactor")
            refs = f.artifacts(game.engine, 1)
            game.state.players["B"].mana_pool["C"] = 5
            game.engine.permissions.invalidate_current()
            game.engine._grant_priority("B")
            game.engine.pump()
            command = {"a": "cast", "card": spell.ref}
            before = authoritative_state_hash(game.state)
            for bad in (False, 0, "", {}):
                with self.subTest(bad=bad):
                    denied = game.act("pilot:B", {**command, "improvise_cards": bad})
                    self.assertFalse(denied.ok, denied.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
            accepted = game.act("pilot:B", command)
            self.assertTrue(accepted.ok, accepted.summary)
            self.assertEqual(0, sum(game.state.players["B"].mana_pool.values()))
            self.assertFalse(game.engine._resolve_object("B", refs[0]).tapped)
            self.assertEqual("stack", game.state.cards[spell.object_id].zone)

    def test_phasing_invalidates_mixed_grants_and_restores_both_payers(self):
        from quorune.rules.next_spell_payment import NEXT_SPELL_PAYMENT_FIELD
        import test_casting_payment_keywords as payments

        with fixture(payments.BattlefieldSpellPaymentGrantTests) as f:
            game = f.session(180150)
            engine = game.engine
            wand = f.add(engine, "Wand of the Worldsoul")
            archway = f.add(engine, "Archway of Innovation")
            creature = f.add(engine, "Generic Bound Body")
            artifact = f.add(engine, "Ichor Wellspring")
            spell = f.add(engine, "Lone Missionary", zone="hand")
            f.prepare(game, mana={"U": 1})
            f.checkpoint(game)
            f.activate_next_spell_payment(game, wand)
            f.activate_next_spell_payment(game, archway)
            f.priority(game, "A")
            command = {"action_id": "cast:" + spell.ref, "pay": "auto",
                       "convoke_cards": [creature.ref], "improvise_cards": [artifact.ref]}
            before = authoritative_state_hash(game.state)
            pay = engine._pay_for_cost

            def pay_then_phase(*args, **kwargs):
                paid = pay(*args, **kwargs)
                engine.state.cards[artifact.object_id].phased_out = True
                return paid

            with patch.object(engine, "_pay_for_cost", side_effect=pay_then_phase) as payment:
                rejected = game.act("pilot:A", command)
                payment.assert_called_once()
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertEqual(["convoke", "improvise"],
                             game.state.players["A"].stats[NEXT_SPELL_PAYMENT_FIELD]["kinds"])
            accepted = game.act("pilot:A", command)
            self.assertTrue(accepted.ok, accepted.summary)
            self.assertNotIn(NEXT_SPELL_PAYMENT_FIELD, game.state.players["A"].stats)
            self.assertTrue(all(game.state.cards[card.object_id].tapped for card in (artifact, creature)))
            f.replay(game, load=True)

    def test_escaped_entry_linked_trigger_requires_distinct_support(self):
        # 702.138c. Counter placement alone does not imply support for
        # "when it enters this way" when no counters were actually placed.
        import test_escaped_entry_counters as escape

        registry = load_default_capability_registry()
        counters = "This creature escapes with three +1/+1 counters on it."
        base = escape.record(counters, "Creature")
        exact = compile_oracle_card(base, capability_registry=registry)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        for separator in (" ", "\n"):
            with self.subTest(separator=separator):
                text = counters + separator + "When it enters this way, draw a card."
                linked = compile_oracle_card(replace(base, oracle_text=text), capability_registry=registry)
                self.assertNotEqual("exact", linked.status)
                self.assertTrue(linked.material_residuals)

    def test_mentor_resolution_witness_needs_successful_target_revalidation(self):
        # 702.134a and the prerequisite for 702.134c only. No downstream "mentors" event
        # consumer is asserted until its compiler and event owner exist.
        import test_mentor_rules as mentor

        with fixture(mentor.MentorRuntimeTests) as f:
            for invalid in (False, True):
                with self.subTest(invalid=invalid):
                    game = f.session(180151)
                    source = f.permanent(game.engine, "Mentor", power=3, mentor_instances=1)
                    target = f.permanent(game.engine, "Learner", power=2)
                    self.assertTrue(f.declare(game, source, target).ok)
                    self.assertTrue(f.choose_target(game, target.ref).ok)
                    self.assertEqual(1, len(game.state.stack))
                    self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
                    self.assertTrue(target.attacking)
                    self.assertEqual(0, target.counters.get("+1/+1", 0))
                    if invalid:
                        target.counters["+1/+1"] = 1
                    before = target.counters.get("+1/+1", 0)
                    f.resolve_one(game)
                    self.assertFalse(game.state.stack)
                    self.assertEqual(0 if invalid else 1, target.counters.get("+1/+1", 0) - before)
                    self.assertEqual(invalid, any(event.code == "target.illegal" for event in game.state.events))

    def test_pinned_keyword_witnesses_have_distinct_heading_and_clause_bindings(self):
        index = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf-8"))
        rows = [row for row in index["rules"] if row["rule_id"] in KEYWORD_WITNESSES]
        self.assertEqual(len(rows), len({row["rule_id"] for row in rows}))
        self.assertCountEqual(KEYWORD_WITNESSES.keys(), [row["rule_id"] for row in rows])
        methods = {method for method in vars(type(self)) if method.startswith("test_")}
        registered = set()
        for row in rows:
            rule = row["rule_id"]
            digest, prerequisite, methods_for_rule = KEYWORD_WITNESSES[rule]
            with self.subTest(rule=rule):
                self.assertEqual(PIN, row["source_sha256"])
                self.assertEqual(digest, row["text_sha256"])
                self.assertIn(prerequisite, row["dependency_ids"])
                if rule in KEYWORD_HEADINGS:
                    self.assertEqual(KEYWORD_HEADINGS[rule], row["heading"])
                    self.assertFalse(methods_for_rule)
                    self.assertEqual("702", prerequisite)
                else:
                    self.assertTrue(methods_for_rule)
                    self.assertNotEqual("702", prerequisite)
                    for method in methods_for_rule:
                        self.assertIn(method, methods)
                        registered.add(method)
        self.assertEqual(methods - {self._testMethodName}, registered)
        self.assertEqual(set(KEYWORD_WITNESSES) - set(KEYWORD_HEADINGS), set(CONTEXT_EXAMPLES))
        for rule, (trigger, contrary) in CONTEXT_EXAMPLES.items():
            with self.subTest(rule=rule):
                self.assertTrue(trigger.strip() and contrary.strip())
                self.assertNotEqual(trigger, contrary)


# Review candidates only. Headings identify text, never behavior. The
# conformance ledger remains authoritative for review and admission.
PIN = "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829"
KEYWORD_HEADINGS = {
    "702.117": "Surge",
    "702.119": "Emerge",
    "702.120": "Escalate",
    "702.125": "Undaunted",
    "702.127": "Aftermath",
    "702.128": "Embalm",
    "702.129": "Eternalize",
    "702.130": "Afflict",
    "702.131": "Ascend",
    "702.132": "Assist",
    "702.133": "Jump-Start",
    "702.137": "Spectacle",
    "702.138": "Escape",
}

# Proposed Commander contexts for independent review. Each pair describes
# a trigger and a contrary control, not a scope exclusion. None of these
# examples changes the profile or turns a residual into verified behavior.
CONTEXT_EXAMPLES = {
    "702.117a": ("Controller or teammate cast an earlier spell", "Only an opponent cast a spell"),
    "702.119a": ("Sacrifice a creature for Emerge", "Normal price with no sacrifice"),
    "702.119b": ("Emerge from artifact using an artifact", "Sacrifice a nonartifact creature"),
    "702.119c": ("Pay with the announced creature", "The announced incarnation left before payment"),
    "702.120a": ("A second mode is selected", "Exactly one mode is selected"),
    "702.122d": ("A prohibited creature would crew a Vehicle", "The creature pays a Saddle cost"),
    "702.125a": ("One active opponent", "The caster is the only player counted"),
    "702.125b": ("An opponent remains in the game", "An opponent conceded earlier"),
    "702.125c": ("Two instances of Undaunted", "One instance of Undaunted"),
    "702.126a": ("Tap a controlled untapped artifact for generic mana", "Only colored mana remains"),
    "702.127a": ("Cast the Aftermath half from the graveyard", "Select that half from hand"),
    "702.128a": ("Activate Embalm at sorcery speed", "Try to activate it from hand"),
    "702.128b": ("Embalm creates a Zombie copy", "Eternalize creates a Zombie copy"),
    "702.129a": ("Eternalize resolves", "Embalm resolves instead"),
    "702.130a": ("The attacker becomes blocked", "The attacker remains unblocked"),
    "702.130b": ("Two Afflict instances trigger", "A single instance meets two blockers"),
    "702.131a": ("An Ascend spell resolves at ten permanents", "The spell is countered"),
    "702.131b": ("An Ascend source is present at ten permanents", "The only source is phased out"),
    "702.131c": ("Two players independently gained the blessing", "Another player alone gained it"),
    "702.131d": ("A tenth permanent gains flying before trigger discovery", "The entrant is the ninth"),
    "702.132a": ("Another player pays generic mana", "The helper tries to pay the colored portion"),
    "702.133a": ("A Jump-start cast discards a card", "A normal cast from hand"),
    "702.134c": ("Mentor resolves for this source and target", "The target became illegal"),
    "702.137a": ("An opponent pays life", "Only the caster loses life"),
    "702.138a": ("Pay Escape from the graveyard", "Cast the same card normally"),
    "702.138b": ("A spell cast using Escape resolves", "A different graveyard permission was used"),
    "702.138c": ("An Escape entry replacement applies", "A normal entry does not apply it"),
    "702.138d": ("A permanent escaped with an ability", "The same permanent entered without escaping"),
}

# Text digest, parent dependency and local behavioral candidate methods.
KEYWORD_WITNESSES = {
    "702.117": (
        "4082237fd31a87c89b6215904b4e7304a46e421d4ea6f4b8b7ebaff6bddf68d6", "702",
        (),
    ),
    "702.117a": (
        "8ea317b1b4e9acc4fc06eda6f7f9e80fca39ce7d1da4e28db46a8091248a6025", "702.117",
        (
            "test_surge_and_spectacle_do_not_share_a_history_predicate",
            "test_surge_and_spectacle_reject_ineligible_prices_then_cast_and_replay",
        ),
    ),
    "702.119": (
        "be3d9c6e60345179c023520a397bde91309769eb6ca76814fe7e1e5a48646255", "702",
        (),
    ),
    "702.119a": (
        "8830a8ee9b3950f2e18c8938f79c448f63b6e0c70ee3eed5ae72e5ca83bf370a", "702.119",
        (
            "test_emerge_sacrifice_must_fund_the_chosen_price",
        ),
    ),
    "702.119b": (
        "910b4cddca3117eaa263784d7ac89f7a715962652fd7e359279d8749930a4a3c", "702.119",
        (
            "test_emerge_from_quality_is_not_ordinary_emerge",
        ),
    ),
    "702.119c": (
        "1d86aeb6852b4b1ce66356ba35d6758fb9f6c42af0fbd6691072ef839744472f", "702.119",
        (
            "test_emerge_sacrifice_must_fund_the_chosen_price",
        ),
    ),
    "702.120": (
        "d563aaf7079b2715de3523f5e76183b41851a9a2b1ee7883fd798b6d82c8ad4f", "702",
        (),
    ),
    "702.120a": (
        "25f213389b4a00e63682ec7f1b6e08fc10c5207b25ccf607f6116c4856d9b9ca", "702.120",
        (
            "test_escalate_counts_selected_modes_not_available_mana",
        ),
    ),
    "702.122d": (
        "06adce96d9db5911e6ec780b1a242409b1d2a825f274dcd79cc2e9dc203a7824", "702.122",
        (
            "test_crew_prohibition_and_mentor_resolution_are_not_the_base_keywords",
        ),
    ),
    "702.125": (
        "05449b2ba3fbb8bf0bf6848f1e58420ab38513a8b9773fc1755bbfde33e2ba9e", "702",
        (),
    ),
    "702.125a": (
        "a64e21052dbb157ec20bd13b145f98e4e7067c43cffec24b38d37f93c478f1c0", "702.125",
        (
            "test_undaunted_each_compiled_term_counts_only_remaining_opponents",
            "test_repeated_undaunted_loses_two_discounts_when_one_opponent_leaves",
        ),
    ),
    "702.125b": (
        "edc130053f18a80e3e1e218d632b507c9fa2d88f79d06f71197c6233a48729f3", "702.125",
        (
            "test_undaunted_each_compiled_term_counts_only_remaining_opponents",
            "test_repeated_undaunted_loses_two_discounts_when_one_opponent_leaves",
        ),
    ),
    "702.125c": (
        "d839f2cbe62c666abc789ee971dec1e3b2d76103bb86a4c989df8dbdc84c1f0d", "702.125",
        (
            "test_undaunted_each_compiled_term_counts_only_remaining_opponents",
            "test_repeated_undaunted_loses_two_discounts_when_one_opponent_leaves",
        ),
    ),
    "702.126a": (
        "f9d2728f8024765bb2b4cd0e8639860f5f67634a0c2f884e539fbcba0370b992", "702.126",
        (
            "test_improvise_allocations_are_closed_in_both_payment_paths",
            "test_improvise_reserves_exact_artifacts_and_replays",
            "test_improvise_advice_and_submission_exclude_reserved_object_identity",
            "test_lost_improvise_grant_undoes_mana_and_preserves_unrelated_artifact",
            "test_printed_improvise_rechecks_current_type_after_mana_payment",
            "test_improvise_revalidation_preserves_independent_tap_roles",
            "test_mandatory_creature_taps_are_separate_from_optional_improvise",
            "test_external_improvise_validation_uses_the_same_selected_set",
            "test_printed_improvise_rejects_falsey_submission_when_full_mana_is_available",
            "test_phasing_invalidates_mixed_grants_and_restores_both_payers",
        ),
    ),
    "702.127": (
        "07ac3909faa38bd20d8897cecc13ee8ee68f88669d3b059a4a466d6882725200", "702",
        (),
    ),
    "702.127a": (
        "e3c83773e991e6c1763aed38b428a6e45c8d5ffdb33fff775f364775f3aa1c41", "702.127",
        (
            "test_aftermath_departure_depends_on_face_and_zone",
        ),
    ),
    "702.128": (
        "d899fdf302a8c400c63c68f8fc597c17dd8d6d95a2ad66e11110b5d0c8a9a595", "702",
        (),
    ),
    "702.128a": (
        "2d85a4d784e694e3ebcc6de339f4dd4a8216ef5679f4f4cf01a32e7875afabcd", "702.128",
        (
            "test_embalmed_designation_depends_on_origin_not_zombie_type",
        ),
    ),
    "702.128b": (
        "6d5f28f9ba515bc9bdcf284ef1384cc990c87b5f5e8bee6c35c71f180aea6de8", "702.128",
        (
            "test_embalmed_designation_depends_on_origin_not_zombie_type",
        ),
    ),
    "702.129": (
        "76c19b4a80555d0e4f369303e040deb476ebf1970393c1d8e4edf746e94beec5", "702",
        (),
    ),
    "702.129a": (
        "c43d7c932eea7d83fd708b19ccd109e0e28cff423f85ff01a7a89d4e98644c34", "702.129",
        (
            "test_embalmed_designation_depends_on_origin_not_zombie_type",
        ),
    ),
    "702.130": (
        "7fa37f7917dc17d62532c12bf6821af1d9be830f0db5e6ce2d5e72c4ed8eaecd", "702",
        (),
    ),
    "702.130a": (
        "42270301acdfc1256066440757e7c88ca27e01c8a8451d1922eda47d135f4a60", "702.130",
        (
            "test_afflict_once_for_two_blockers_and_only_the_defender",
            "test_granted_afflict_adds_a_trigger_without_changing_the_defender",
        ),
    ),
    "702.130b": (
        "15c6c4caa7d15afc2880f1172d65d38450a0b1733c34f4768ad925cb67db642d", "702.130",
        (
            "test_afflict_instances_keep_their_own_amounts",
            "test_granted_afflict_adds_a_trigger_without_changing_the_defender",
        ),
    ),
    "702.131": (
        "6a19d16c5d8b543833282a7a750a04981e21ec906a5388c03356630dbad24187", "702",
        (),
    ),
    "702.131a": (
        "900a4f1cb2cdc9ad9abdaf49b69ec70bc8368016d7868f23d3f3e62f15f83d46", "702.131",
        (
            "test_ascend_spell_checks_its_controller_on_resolution",
        ),
    ),
    "702.131b": (
        "f062e822843804f4d7ff58e3711486dbb32fc84042e72b8782c1215e780da8a8", "702.131",
        (
            "test_ascend_reapplies_before_entry_observation_without_sharing_the_marker",
            "test_two_ascend_holders_keep_the_public_marker_after_source_loss",
        ),
    ),
    "702.131c": (
        "975e9931e065db12b5c745bae224d6ac71ff60f23183e723140e76f1cdf94c8e", "702.131",
        (
            "test_ascend_reapplies_before_entry_observation_without_sharing_the_marker",
            "test_ascend_spell_checks_its_controller_on_resolution",
            "test_two_ascend_holders_keep_the_public_marker_after_source_loss",
        ),
    ),
    "702.131d": (
        "9836f88670a968c1788f9faa259f3dd993747a8ef3252e4b69cd1fa084009f77", "702.131",
        (
            "test_ascend_reapplies_before_entry_observation_without_sharing_the_marker",
        ),
    ),
    "702.132": (
        "ac9e2cacfba09524c9ce8f3c7ed4a567ddf99881b99e412423ed7d38a2dfc181", "702",
        (),
    ),
    "702.132a": (
        "ae9b26aaf35c1a0054ed149680b823425ad01403ae75e2a0fbef56c2368e6434", "702.132",
        (
            "test_assist_cannot_replace_colored_mana_even_if_helper_has_white",
        ),
    ),
    "702.133": (
        "1a36576de72d123f6793e12e0dcf77ddf81b252b8f8f651e0f33ab861a0876b2", "702",
        (),
    ),
    "702.133a": (
        "eabb2544a608576232abd99c8bfb74399f79f321ce740aebc0be751eca94e27a", "702.133",
        (
            "test_jump_start_and_escape_have_different_stack_exit_rules",
        ),
    ),
    "702.134c": (
        "5662a756ec3cea1eb93dd5b9dabdb1078409b4dc054f14cb6a730060916e608a", "702.134",
        (
            "test_crew_prohibition_and_mentor_resolution_are_not_the_base_keywords",
            "test_mentor_resolution_witness_needs_successful_target_revalidation",
        ),
    ),
    "702.137": (
        "052cc708c349936230cda3b1df104fb304c66040f07b92a2efc492d10b8a2c0a", "702",
        (),
    ),
    "702.137a": (
        "b75df8927d01c149ff3475e133eea2255e66da07e9c08381911dcdb832ac7684", "702.137",
        (
            "test_surge_and_spectacle_do_not_share_a_history_predicate",
            "test_surge_and_spectacle_reject_ineligible_prices_then_cast_and_replay",
        ),
    ),
    "702.138": (
        "037c968467aa3fd7c059c7d0b57e3460aa332f30db816efcd98943724a1d8db0", "702",
        (),
    ),
    "702.138a": (
        "5db2b67f05d9951d411dd9313fe3b4f9b83a6e837afc0470d386f66511d67a99", "702.138",
        (
            "test_jump_start_and_escape_have_different_stack_exit_rules",
            "test_same_graveyard_card_only_escapes_via_paid_escape",
        ),
    ),
    "702.138b": (
        "d0fc2f8901c1dd9ccfdcdba7dc3e670679a3a67e77a6a200e2db7be5061574b9", "702.138",
        (
            "test_same_graveyard_card_only_escapes_via_paid_escape",
        ),
    ),
    "702.138c": (
        "8316ebcc59197c940548719fa8a3cda56624baae2e4e59c40806415b3d440bea", "702.138",
        (
            "test_same_graveyard_card_only_escapes_via_paid_escape",
            "test_escaped_entry_linked_trigger_requires_distinct_support",
        ),
    ),
    "702.138d": (
        "5c652295834e2d1bd1bb90c3ef689728d9a6decc3a9c977260424aa5d637230a", "702.138",
        (
            "test_escape_with_ability_is_not_a_counter_or_unconditional_grant",
        ),
    ),
}
