"""Exact Oracle-IR, fail-closed, official Scryfall rulings, Meteor colon fix, and P2 registry tests."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan
from quorune.compiler.p2_face_registry import (
    P2FaceHandler,
    clear_manual_p2_face_handlers,
    discover_p2_face_handlers,
    dispatch_p2_face_handlers,
    register_p2_face_handler,
    reset_p2_face_registry_cache,
)
from quorune.mana import parsed_cost
from quorune.oracle_ir import (
    _first_colon_inside_card_name,
    compile_oracle_card,
    generated_programs,
)
from quorune.rules.bilbo_thief_in_the_night import (
    BILBO_TEMPLATE_ID,
    CAPABILITY as BILBO_CAP,
    DEPENDENCIES as BILBO_DEPS,
    NONHAND_COST_TEMPLATE,
    SOURCE_NAME as BILBO_NAME,
    bilbo_graveyard_exile_replacement,
    build_bilbo_cast_option_marker,
    effect_spec as bilbo_effect_spec,
    event_condition as bilbo_event_condition,
    mark_bilbo_graveyard_cast,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.kellan_the_kid import (
    CAPABILITY as KELLAN_CAP,
    DEPENDENCIES as KELLAN_DEPS,
    KELLAN_TEMPLATE_ID,
    PERMANENT_TYPES,
    SOURCE_NAME as KELLAN_NAME,
    KellanChoiceDecision,
    KellanTriggerBinding,
    collect_kellan_nonhand_cast_triggers,
    effect_spec as kellan_effect_spec,
    eligible_kellan_land_cards,
    eligible_kellan_permanent_cards,
    event_condition as kellan_event_condition,
    is_castable_permanent_type,
    resolve_kellan_choice,
)
from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture

PINNED_DB = resolve_pinned_card_db()
PROFILE = "commander_review"
METEOR_NAME = "Ultimate Magic: Meteor"


def _registry_without(base: CapabilityRegistry, *cap_ids: str) -> CapabilityRegistry:
    removed = set(cap_ids)
    raw = read_capability_registry_document(Path("quorune/rules/capability-registry.json"))
    caps = raw["capabilities"]
    if isinstance(caps, dict):
        for cap_id in removed:
            caps.pop(cap_id, None)
        entries = caps.values()
    else:
        raw["capabilities"] = [entry for entry in caps if entry.get("id") not in removed]
        entries = raw["capabilities"]
    for entry in entries:
        deps = entry.get("dependencies")
        if deps:
            entry["dependencies"] = [dep for dep in deps if dep not in removed]
    stripped = CapabilityRegistry(raw)
    stripped.mark_evidence_verified(base.evidence_fingerprint)
    return stripped


def _fetch_rulings(oracle_id: str) -> list[dict[str, object]]:
    conn = sqlite3.connect(PINNED_DB)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT id, published_at, source, comment FROM rulings WHERE oracle_id = ? ORDER BY id",
            (oracle_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def _make_card(
    object_id: str,
    ref: str,
    *,
    name: str,
    type_line: str,
    zone: str,
    owner: str = "A",
    controller: str = "A",
    mana_value: int = 0,
    mana_cost: str = "",
    logical_object_id: str | None = None,
    zone_timestamp: int = 1,
) -> SimpleNamespace:
    return SimpleNamespace(
        object_id=object_id,
        ref=ref,
        name=name,
        type_line=type_line,
        zone=zone,
        owner=owner,
        controller=controller,
        mana_value=mana_value,
        mana_cost=mana_cost,
        logical_object_id=logical_object_id or f"log:{object_id}",
        zone_timestamp=zone_timestamp,
        phased_out=False,
        face_down=False,
        annotations={},
    )


class _FakeHost:
    def __init__(self, cards: list[SimpleNamespace]) -> None:
        self.state = SimpleNamespace(cards={card.object_id: card for card in cards})
        self.zone_removals: list[str] = []
        self.zone_resets: list[tuple[str, str]] = []

    def _effective_card_data(self, card: SimpleNamespace) -> dict[str, object]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "mana_value": card.mana_value,
            "mana_cost": card.mana_cost,
        }

    def _remove_from_zone(self, card: SimpleNamespace) -> None:
        self.zone_removals.append(card.ref)

    def _reset_zone_change(self, card: SimpleNamespace, destination: str) -> None:
        self.zone_resets.append((card.ref, destination))


def _all_blockers(ir) -> set[str]:
    return {
        blocker
        for residual in ir.material_residuals
        for blocker in residual.blockers
    }


def _apply_generic_reduction(cost: dict[str, int], generic_reduction: int) -> dict[str, int]:
    updated = dict(cost)
    if "GENERIC" in updated:
        updated["GENERIC"] = max(0, updated["GENERIC"] - generic_reduction)
    return updated


class PaidAttackCastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Attack casts", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_bilbo_preflight(self):
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.preflight import semantic_preflight

        deck = DeckDefinition("Attack casts", [DeckEntry(BILBO_NAME)], [])
        row, = semantic_preflight(self.db, deck)["cards"]
        self.assertEqual("fully_playable", row["status"], row)
        self.assertTrue(row["card_program_strict_capability_ready"])

    def test_bilbo_attack_cast_pays_reduced_price_and_exiles_only_nonpermanents(self):
        from quorune.record import authoritative_state_hash

        for index, selection in enumerate(("Divination", "Sol Ring", None)):
            with self.subTest(selection=selection):
                game = self.session(70629010 + index)
                source = self.add(game.engine, BILBO_NAME)
                source.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                cards = {name: self.add(game.engine, name, zone="graveyard")
                         for name in ("Divination", "Sol Ring", "Grizzly Bears")}
                foreign = self.add(game.engine, "Sol Ring", seat="B", zone="graveyard", ref="foreign-ring")
                island = self.add(game.engine, "Island")
                plains = self.add(game.engine, "Plains")
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(source, "D")])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                for seat in "BCD":
                    self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
                self.assertEqual({cards[name].ref for name in ("Divination", "Sol Ring")},
                                 {row["card"] for row in options})
                invalid = {"action_id": "choose", "choice": "cast",
                           "cast": {"card": foreign.ref, "cost_option": options[0]["id"]}}
                before = authoritative_state_hash(game.state)
                for seat in "AB":
                    self.assertFalse(game.act("pilot:" + seat, invalid).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "choice": "decline"}
                if selection:
                    option, = (row for row in options if row["card"] == cards[selection].ref)
                    command.update(choice="cast", cast={"card": option["card"], "cost_option": option["id"]})
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                for land in (island, plains):
                    self.assertEqual(selection == "Divination", game.state.cards[land.object_id].tapped)
                for name, card in cards.items():
                    expected = ("exile" if name == "Divination" else "battlefield") if selection == name else "graveyard"
                    self.assertEqual(expected, game.state.cards[card.object_id].zone)
                self.replay(game, load=True)


    def test_bilbo_adventure_permission_only_after_successful_resolution(self):
        from quorune.adventure import adventure_cast_permission

        for counter in (False, True):
            with self.subTest(counter=counter):
                game = self.session(70629015 + int(counter))
                source = self.add(game.engine, BILBO_NAME)
                source.acquired_control_turn_count = -1
                card = self.add(game.engine, "Young Red Dragon // Bathe in Gold", zone="graveyard")
                mountain = self.add(game.engine, "Mountain")
                if counter:
                    answer = self.add(game.engine, "Counterspell", seat="B", zone="hand")
                    self.add(game.engine, "Island", seat="B", ref="response-island")
                    self.add(game.engine, "Island", seat="B")
                self.assert_closed(game, source)
                self.assert_closed(game, card)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(source, "D")])
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                options = game.packet("pilot:A", full=True)["decision"]["ctx"]["cast_options"]
                option, = (row for row in options if row["card"] == card.ref)
                self.assertEqual("Bathe in Gold", option["face"])
                result = game.act("pilot:A", {"action_id": "choose", "choice": "cast",
                    "cast": {"card": card.ref, "cost_option": option["id"]}})
                self.assertTrue(result.ok, result.summary)
                self.assertTrue(game.state.cards[mountain.object_id].tapped)
                if counter:
                    self.cast(game, "B", answer, [game.state.stack[-1].ref])
                self.assertIsNone(self.resolve(game))
                exiled = game.state.cards[card.object_id]
                self.assertEqual("exile", exiled.zone)
                self.assertEqual(not counter, bool(adventure_cast_permission(game.engine, "A", exiled)))
                self.assertFalse(adventure_cast_permission(game.engine, "B", exiled))
                self.replay(game, load=True)



class BilboKellanExactWireTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def tearDown(self) -> None:
        clear_manual_p2_face_handlers()
        reset_p2_face_registry_cache()

    def test_bilbo_compiles_exact_with_zero_residuals_and_fails_closed(self) -> None:
        rec = self.db.lookup(BILBO_NAME, fuzzy=False)
        self.assertIsNotNone(rec)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status, f"residuals={ir.material_residuals!r}")
        self.assertEqual((), ir.material_residuals)
        self.assertTrue(ir.faces[0].exact)
        self.assertEqual(2, len(ir.faces[0].nodes))
        n0, n1 = ir.faces[0].nodes
        self.assertTrue(n0.exact)
        self.assertEqual(NONHAND_COST_TEMPLATE, n0.template_id)
        self.assertTrue(n1.exact)
        self.assertEqual("triggered_ability", n1.kind)
        self.assertEqual("creature.attacks", n1.event)
        self.assertEqual(bilbo_event_condition(), dict(n1.event_condition))
        self.assertEqual(BILBO_TEMPLATE_ID, n1.template_id)
        self.assertEqual((bilbo_effect_spec(),), tuple(dict(e) for e in n1.effects))
        self.assertEqual(tuple(sorted(BILBO_DEPS)), n1.capability_dependencies)
        self.assertEqual(PROFILE, n1.capability_profile)
        self.assertTrue(n1.capability_closure)
        self.assertTrue(n1.lowerable)

        # Ensure exact IR does not emit invalid SemanticProgram ops.
        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        self.assertEqual(2, len(programs))

        # Fail closed when BILBO_CAP is withdrawn.
        stripped = _registry_without(self.registry, BILBO_CAP)
        ir_stripped = compile_oracle_card(
            rec,
            capability_registry=stripped,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_stripped.status)
        self.assertTrue(ir_stripped.material_residuals)
        self.assertIn(f"capability:missing:{BILBO_CAP}", _all_blockers(ir_stripped))

        # Fail closed when no registry is supplied.
        ir_no_reg = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_no_reg.status)
        self.assertTrue(ir_no_reg.material_residuals)

    def test_kellan_compiles_exact_with_zero_residuals_and_fails_closed(self) -> None:
        rec = self.db.lookup(KELLAN_NAME, fuzzy=False)
        self.assertIsNotNone(rec)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        self.assertEqual("exact", ir.status, f"residuals={ir.material_residuals!r}")
        self.assertEqual((), ir.material_residuals)
        self.assertTrue(ir.faces[0].exact)
        self.assertEqual(2, len(ir.faces[0].nodes))
        n0, n1 = ir.faces[0].nodes
        self.assertTrue(n0.exact)
        self.assertEqual("printed-keyword-list-v1", n0.template_id)
        self.assertTrue(n1.exact)
        self.assertEqual("triggered_ability", n1.kind)
        self.assertEqual("spell.cast", n1.event)
        self.assertEqual(kellan_event_condition(), dict(n1.event_condition))
        self.assertEqual(KELLAN_TEMPLATE_ID, n1.template_id)
        self.assertEqual((kellan_effect_spec(),), tuple(dict(e) for e in n1.effects))
        self.assertEqual(tuple(sorted(KELLAN_DEPS)), n1.capability_dependencies)
        self.assertEqual(PROFILE, n1.capability_profile)
        self.assertTrue(n1.capability_closure)
        self.assertFalse(n1.lowerable)

        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        self.assertEqual(1, len(programs))

        # Fail closed when KELLAN_CAP is withdrawn.
        stripped = _registry_without(self.registry, KELLAN_CAP)
        ir_stripped = compile_oracle_card(
            rec,
            capability_registry=stripped,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_stripped.status)
        self.assertTrue(ir_stripped.material_residuals)
        self.assertIn(f"capability:missing:{KELLAN_CAP}", _all_blockers(ir_stripped))

        # Fail closed when no registry is supplied.
        ir_no_reg = compile_oracle_card(
            rec,
            capability_registry=None,
            capability_profile=PROFILE,
        )
        self.assertNotEqual("exact", ir_no_reg.status)
        self.assertTrue(ir_no_reg.material_residuals)

    def test_bilbo_all_official_scryfall_rulings(self) -> None:
        rec = self.db.lookup(BILBO_NAME, fuzzy=False)
        self.assertIsNotNone(rec)
        rulings = _fetch_rulings(rec.oracle_id)
        self.assertEqual(
            sorted([
                ("2026-06-29", "wotc", "To determine the total cost of a spell, start with the mana cost or alternative cost you're paying, add any cost increases, then apply any cost reductions (such as that of Bilbo, Thief in the Night). The mana value of the spell is determined only by its mana cost, no matter what the total cost to cast the spell was."),
                ("2026-06-29", "wotc", "You can choose to cast an Adventure instant or sorcery spell from your graveyard as Bilbo's ability resolves. If that Adventure spell resolves, you can exile it using the replacement effect associated with the Adventure, and you can cast the permanent spell later from exile. If that Adventure spell fails to resolve (because it's countered or its targets become illegal), that card is exiled by the replacement effect created by Bilbo's ability; you can't cast the permanent spell later from exile."),
                ("2026-06-29", "wotc", "The cost reduction applies only to generic mana in the costs of spells you cast from anywhere other than your hand. It can't reduce requirements of a specific color of mana."),
            ]),
            sorted((r["published_at"], r["source"], r["comment"]) for r in rulings),
        )

        # Verify Bilbo's compiled static cost modifier node is exact and uses the
        # nonhand cost-reduction template.
        ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile=PROFILE)
        static_node = ir.faces[0].nodes[0]
        self.assertTrue(static_node.exact)
        self.assertEqual("cast.cost.modify", static_node.event)
        self.assertEqual(NONHAND_COST_TEMPLATE, static_node.template_id)

        # Ruling 36270: total cost = base/alternative + increases - reductions (Bilbo {1});
        # mana value is determined solely by printed mana cost.
        printed = parsed_cost("{2}{U}")
        printed_mv = sum(printed.values())
        increased = dict(printed)
        increased["GENERIC"] = increased.get("GENERIC", 0) + 1  # e.g. Thalia tax +{1}
        total = _apply_generic_reduction(increased, 1)  # Bilbo -{1}
        self.assertEqual(2, total["GENERIC"])
        self.assertEqual(1, total["U"])
        self.assertEqual(3, printed_mv)
        # Reducing a {2}{U} spell to {1}{U} keeps its mana value at 3.
        reduced = _apply_generic_reduction(printed, 1)
        self.assertEqual(1, reduced["GENERIC"])
        self.assertEqual(1, reduced["U"])
        self.assertEqual(3, sum(printed.values()))

        # Ruling 36271: Adventure instant/sorcery cast from graveyard via Bilbo:
        # - On normal resolution, Adventure's replacement exiles it to cast the permanent later.
        # - On failing to resolve (countered/illegal targets -> graveyard), Bilbo's rider exiles
        #   it with NO Adventure cast-from-exile permission.
        adventure = _make_card(
            "adv1",
            "ADV1",
            name="Petty Theft",
            type_line="Instant — Adventure",
            zone="stack",
            logical_object_id="log:adv1",
        )
        option = build_bilbo_cast_option_marker(
            controller="A",
            source_ref="BILBO1",
            logical_object_id=adventure.logical_object_id,
            card_ref=adventure.ref,
            card_types=("instant",),
        )
        binding = mark_bilbo_graveyard_cast(
            adventure,
            SimpleNamespace(seat="A", type_line="Instant — Adventure"),
            option,
        )
        self.assertIsNotNone(binding)
        assert binding is not None
        self.assertEqual("graveyard_exile", binding.rider)
        # If the Adventure fails to resolve and would go from stack -> graveyard,
        # Bilbo's replacement redirects it to exile.
        graveyard_subject = SimpleNamespace(
            object_id=adventure.object_id,
            object_ref=adventure.ref,
            logical_object_id=adventure.logical_object_id,
            origin="stack",
            destination="graveyard",
            owner="A",
        )
        repl = bilbo_graveyard_exile_replacement({adventure.object_id: adventure}, (graveyard_subject,))
        self.assertEqual(1, len(repl))
        self.assertEqual("exile", repl[0].operations[0].value)
        # If the Adventure resolves and chooses its own exile replacement (destination="exile"),
        # Bilbo's graveyard-only replacement does not intercept it.
        exile_subject = SimpleNamespace(**{**graveyard_subject.__dict__, "destination": "exile"})
        self.assertEqual((), bilbo_graveyard_exile_replacement({adventure.object_id: adventure}, (exile_subject,)))

        # Ruling 36272: Bilbo's {1} reduction reduces generic mana only, never colored pips.
        mono_blue = parsed_cost("{U}{U}")
        mono_blue_reduced = _apply_generic_reduction(mono_blue, 1)
        self.assertEqual(0, mono_blue_reduced["GENERIC"])
        self.assertEqual(2, mono_blue_reduced["U"])
        mixed = parsed_cost("{1}{U}")
        mixed_reduced = _apply_generic_reduction(mixed, 1)
        self.assertEqual(0, mixed_reduced["GENERIC"])
        self.assertEqual(1, mixed_reduced["U"])

    def test_kellan_all_official_scryfall_rulings(self) -> None:
        rec = self.db.lookup(KELLAN_NAME, fuzzy=False)
        self.assertIsNotNone(rec)
        rulings = _fetch_rulings(rec.oracle_id)
        self.assertEqual(
            sorted([
                ("2024-04-12", "wotc", "Putting a land card onto the battlefield with Kellan’s last ability doesn’t count as playing a land. It can put a land card onto the battlefield even if you’ve already played your land for the turn."),
                ("2024-04-12", "wotc", "If the permanent spell you cast has {X} in its mana cost, you must choose 0 as the value of X when casting it without paying its mana cost."),
                ("2024-04-12", "wotc", "A permanent spell is an artifact, battle, creature, enchantment, or planeswalker spell."),
                ("2024-04-12", "wotc", "If the spell you cast that caused Kellan, the Kid’s last ability to trigger is represented by a split card, the characteristics of the half you didn’t cast are ignored while that spell is on the stack. For example, if you cast the Cease half of Cease // Desist from the Murders at Karlov Manor release, that spell’s mana value is 2 because Cease’s mana cost is {1}{B/G}."),
                ("2024-04-12", "wotc", "If the spell you cast that caused Kellan, the Kid’s last ability to trigger has {X} in its mana cost, X is the value chosen as that spell was cast for the purpose of determining its mana value."),
                ("2024-04-12", "wotc", "If you cast a spell “without paying its mana cost,” you can’t choose to cast it for any alternative costs. You can, however, pay additional costs, such as kicker costs. If the spell has any mandatory additional costs, those must be paid to cast the spell."),
            ]),
            sorted((r["published_at"], r["source"], r["comment"]) for r in rulings),
        )

        kellan = _make_card(
            "k1", "K1", name=KELLAN_NAME, type_line="Legendary Creature — Human Faerie Rogue", zone="battlefield"
        )

        # Ruling 55544: Putting a land via Kellan does not count as playing a land.
        land = _make_card("l1", "L1", name="Forest", type_line="Basic Land — Forest", zone="hand", mana_value=0)
        land_host = _FakeHost([kellan, land])
        binding = KellanTriggerBinding(
            controller="A",
            source_ref="K1",
            triggering_stack_ref="S1",
            triggering_origin="exile",
            triggering_mana_value=2,
        )
        land_result = resolve_kellan_choice(land_host, binding, KellanChoiceDecision("put_land", "L1"))
        self.assertTrue(land_result["land_put"])
        self.assertFalse(land_result["counts_as_land_play"])
        self.assertEqual("battlefield", land.zone)

        # Ruling 55545: Casting a permanent with {X} in mana cost without paying its mana cost
        # forces X = 0 (CR 107.3b); verify free-cast descriptor sets without_paying_mana_cost=True.
        x_perm = _make_card(
            "x1",
            "X1",
            name="Walking Ballista",
            type_line="Artifact Creature — Construct",
            zone="hand",
            mana_value=0,
            mana_cost="{X}{X}",
        )
        x_host = _FakeHost([kellan, x_perm])
        x_res = resolve_kellan_choice(x_host, binding, KellanChoiceDecision("cast_permanent", "X1"))
        self.assertTrue(x_res["without_paying_mana_cost"])
        self.assertEqual("hand", x_res["origin"])
        self.assertFalse(x_res["land_put"])

        # Ruling 55546: Permanent spell types are exactly artifact, battle, creature,
        # enchantment, and planeswalker (excluding land / artifact land / instant / sorcery).
        self.assertEqual(
            frozenset({"artifact", "battle", "creature", "enchantment", "planeswalker"}),
            PERMANENT_TYPES,
        )
        perm_cards = [
            _make_card("t1", "T1", name="Sol Ring", type_line="Artifact", zone="hand", mana_value=1, zone_timestamp=1),
            _make_card("t2", "T2", name="Invasion of Ixalan", type_line="Battle — Siege", zone="hand", mana_value=2, zone_timestamp=2),
            _make_card("t3", "T3", name="Grizzly Bears", type_line="Creature — Bear", zone="hand", mana_value=2, zone_timestamp=3),
            _make_card("t4", "T4", name="Rancor", type_line="Enchantment — Aura", zone="hand", mana_value=1, zone_timestamp=4),
            _make_card("t5", "T5", name="Oko", type_line="Legendary Planeswalker — Oko", zone="hand", mana_value=2, zone_timestamp=5),
            _make_card("t6", "T6", name="Opt", type_line="Instant", zone="hand", mana_value=1, zone_timestamp=6),
            _make_card("t7", "T7", name="Ponder", type_line="Sorcery", zone="hand", mana_value=1, zone_timestamp=7),
            _make_card("t8", "T8", name="Plains", type_line="Basic Land — Plains", zone="hand", mana_value=0, zone_timestamp=8),
            _make_card("t9", "T9", name="Ancient Den", type_line="Artifact Land", zone="hand", mana_value=0, zone_timestamp=9),
        ]
        types_host = _FakeHost([kellan, *perm_cards])
        self.assertEqual(
            ["T1", "T2", "T3", "T4", "T5"],
            [c.ref for c in eligible_kellan_permanent_cards(types_host, "A", 2)],
        )
        self.assertEqual(
            ["T8", "T9"],
            [c.ref for c in eligible_kellan_land_cards(types_host, "A")],
        )
        self.assertFalse(is_castable_permanent_type(("artifact", "land")))

        # Ruling 55547: Split card triggering spell uses only the cast half's mana value.
        # Cease // Desist: Cease half is {1}{B/G} => MV 2 (not combined MV 6).
        split_ev = SimpleNamespace(controller="A", origin="exile", stack_ref="S-cease", mana_value=2)
        split_triggers = collect_kellan_nonhand_cast_triggers(types_host, split_ev)
        self.assertEqual(1, len(split_triggers))
        split_binding = KellanTriggerBinding.from_dict(split_triggers[0]["binding"])
        self.assertEqual(2, split_binding.triggering_mana_value)
        mv3_perm = _make_card("m3", "M3", name="Hill Giant", type_line="Creature — Giant", zone="hand", mana_value=3, zone_timestamp=10)
        split_host = _FakeHost([kellan, perm_cards[2], mv3_perm])
        self.assertEqual(["T3"], [c.ref for c in eligible_kellan_permanent_cards(split_host, "A", split_binding.triggering_mana_value)])

        # Ruling 55548: Triggering spell with {X} counts the chosen X in its mana value.
        x_ev = SimpleNamespace(controller="A", origin="graveyard", stack_ref="S-x", mana_value=4)  # e.g. {X}{G} with X=3
        x_triggers = collect_kellan_nonhand_cast_triggers(split_host, x_ev)
        x_binding = KellanTriggerBinding.from_dict(x_triggers[0]["binding"])
        self.assertEqual(4, x_binding.triggering_mana_value)
        self.assertEqual(["T3", "M3"], [c.ref for c in eligible_kellan_permanent_cards(split_host, "A", x_binding.triggering_mana_value)])

        # Ruling 55549: Free cast sets without_paying_mana_cost=True (CR 118.9: forbids other
        # alternative costs while allowing optional/requiring mandatory additional costs).
        free_res = resolve_kellan_choice(split_host, x_binding, KellanChoiceDecision("cast_permanent", "M3"))
        self.assertTrue(free_res["cast_performed"])
        self.assertTrue(free_res["without_paying_mana_cost"])
        self.assertIn("kellan_free_permanent_cast", free_res["option_marker"])

    def test_ultimate_magic_meteor_colon_in_name_fix(self) -> None:
        self.assertTrue(
            _first_colon_inside_card_name(
                "Ultimate Magic: Meteor deals 7 damage to each creature.",
                METEOR_NAME,
            )
        )
        self.assertTrue(
            _first_colon_inside_card_name(
                "Ultimate Magic: Meteor deals 7 damage. If you do: draw a card.",
                METEOR_NAME,
            )
        )
        self.assertFalse(
            _first_colon_inside_card_name(
                "{T}: Ultimate Magic: Meteor deals 1 damage.",
                METEOR_NAME,
            )
        )
        self.assertFalse(
            _first_colon_inside_card_name(
                "{1}, {T}: Draw a card.",
                "Archivist",
            )
        )

        rec = self.db.lookup(METEOR_NAME, fuzzy=False)
        self.assertIsNotNone(rec)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        nodes = ir.faces[0].nodes
        self.assertEqual(2, len(nodes))
        self.assertNotEqual("activated_ability", nodes[0].kind)
        self.assertEqual("spell_ability", nodes[0].kind)
        self.assertEqual("p2-ultimate-magic-meteor-v1", nodes[0].template_id)
        self.assertEqual("stack", nodes[0].active_zone)
        self.assertIsNone(nodes[0].event)
        self.assertFalse(nodes[0].lowerable)
        self.assertTrue(nodes[1].exact)
        self.assertEqual("fixed-public-cast-lifecycle-v1", nodes[1].template_id)
        for residual in ir.material_residuals:
            self.assertNotEqual("Ultimate Magic", residual.text)
            self.assertNotIn("complete alternate/additional-cost grammar", residual.blockers)

    def test_p2_face_registry_discovery_ordering_isolation_and_fail_closed(self) -> None:
        order: list[str] = []

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            (tmp_path / "p2_wire_alpha.py").write_text(
                "from quorune.compiler.p2_face_registry import P2FaceHandler\n"
                "CALLS = []\n"
                "def _compile(faces, *, material_line_for, capability_registry, capability_profile):\n"
                "    CALLS.append('alpha')\n"
                "    return faces\n"
                "P2_FACE_HANDLERS = (P2FaceHandler(frozenset({'Face Alpha'}), _compile, required_capabilities=('cap.alpha',)),)\n",
                encoding="utf-8",
            )
            (tmp_path / "p2_wire_beta.py").write_text(
                "from quorune.compiler.p2_face_registry import register_p2_face_handler\n"
                "@register_p2_face_handler('Face Beta')\n"
                "def _compile(faces, *, material_line_for, capability_registry, capability_profile):\n"
                "    return faces\n",
                encoding="utf-8",
            )
            (tmp_path / "ignored_other.py").write_text(
                "raise RuntimeError('must not be imported')\n",
                encoding="utf-8",
            )

            handlers = discover_p2_face_handlers(tmp_path, refresh=True, include_manual=False)
            self.assertEqual(["p2_wire_alpha", "p2_wire_beta"], [h.source for h in handlers])
            self.assertEqual(frozenset({"Face Alpha"}), handlers[0].face_names)
            self.assertEqual(("cap.alpha",), handlers[0].required_capabilities)
            self.assertEqual(frozenset({"Face Beta"}), handlers[1].face_names)

            # Duplicate face-name collision across distinct modules fails loudly.
            (tmp_path / "p2_wire_collision.py").write_text(
                "def _compile(faces, **kwargs):\n"
                "    return faces\n"
                "P2_FACE_HANDLERS = (('Face Alpha', _compile),)\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                discover_p2_face_handlers(tmp_path, refresh=True, include_manual=False)

        # Unrelated cards return the exact same tuple untouched.
        unrelated = (
            OracleFaceIR(
                face_id="front",
                face_name="Grizzly Bears",
                oracle_text="",
                nodes=(),
                residuals=(),
            ),
        )
        def _alpha_fn(faces, **kwargs):
            order.append("alpha")
            return faces

        def _beta_fn(faces, **kwargs):
            order.append("beta")
            return faces

        custom_handlers = (
            P2FaceHandler(frozenset({"Split Left"}), _alpha_fn, source="p2_wire_a"),
            P2FaceHandler(frozenset({"Split Right"}), _beta_fn, source="p2_wire_b"),
        )
        self.assertIs(
            unrelated,
            dispatch_p2_face_handlers(
                unrelated,
                material_line_for=lambda s: s,
                capability_registry=self.registry,
                capability_profile=PROFILE,
                handlers=custom_handlers,
            ),
        )
        self.assertEqual([], order)

        # Deterministic invocation order across multiple matching handlers.
        split_faces = (
            OracleFaceIR(face_id="left", face_name="Split Left", oracle_text="Draw.", nodes=(), residuals=()),
            OracleFaceIR(face_id="right", face_name="Split Right", oracle_text="Gain.", nodes=(), residuals=()),
        )
        dispatch_p2_face_handlers(
            split_faces,
            material_line_for=lambda s: s,
            capability_registry=self.registry,
            capability_profile=PROFILE,
            handlers=custom_handlers,
        )
        self.assertEqual(["alpha", "beta"], order)

        # Strict fail-closed enforcement: even if a buggy handler claims exact=True with a
        # missing required capability, dispatch attaches a dependency_contract residual.
        def _buggy_exact(faces, **kwargs):
            return tuple(
                OracleFaceIR(
                    face_id=f.face_id,
                    face_name=f.face_name,
                    oracle_text=f.oracle_text,
                    nodes=(
                        OracleNode(
                            node_id="front:n1",
                            kind="static_ability",
                            text=f.oracle_text,
                            span=SourceSpan(0, len(f.oracle_text), 1),
                            active_zone="battlefield",
                            event="continuous",
                            lowerable=False,
                            exact=True,
                        ),
                    ),
                    residuals=(),
                )
                for f in faces
            )

        guarded = (
            P2FaceHandler(
                frozenset({"Synthetic Guarded"}),
                _buggy_exact,
                source="p2_wire_guarded",
                required_capabilities=("nonexistent.capability.id",),
            ),
        )
        guarded_faces = (
            OracleFaceIR(face_id="front", face_name="Synthetic Guarded", oracle_text="Test.", nodes=(), residuals=()),
        )
        checked = dispatch_p2_face_handlers(
            guarded_faces,
            material_line_for=lambda s: s,
            capability_registry=self.registry,
            capability_profile=PROFILE,
            handlers=guarded,
        )
        self.assertFalse(checked[0].exact)
        self.assertTrue(checked[0].residuals)
        self.assertIn(
            "capability:missing:nonexistent.capability.id",
            checked[0].residuals[0].blockers,
        )

        # End-to-end hook inside compile_oracle_card via manual registration.
        seen_by_hook: list[str] = []

        @register_p2_face_handler("Grizzly Bears", source="test_hook")
        def _bears_hook(faces, *, material_line_for, capability_registry, capability_profile):
            seen_by_hook.append(faces[0].face_name)
            return faces

        bears_rec = self.db.lookup("Grizzly Bears", fuzzy=False)
        if bears_rec is not None:
            compile_oracle_card(
                bears_rec,
                capability_registry=self.registry,
                capability_profile=PROFILE,
            )
            self.assertEqual(["Grizzly Bears"], seen_by_hook)


if __name__ == "__main__":
    unittest.main()
