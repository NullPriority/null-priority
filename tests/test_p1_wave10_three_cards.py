"""Wave 10 P1 card tests: Spreading Plague, Great Unclean One, Indulgent Tormentor."""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.effect_runtime.zones_and_attachments import _apply_destroy_selected
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.great_unclean_one import (
    CAPABILITY as GUO_CAPABILITY,
    DEPENDENCIES as GUO_DEPS,
    opponents_with_less_life,
)
from quorune.rules.indulgent_tormentor import (
    CAPABILITY as IT_CAPABILITY,
    DEPENDENCIES as IT_DEPS,
    bind as bind_indulgent_tormentor,
)
from quorune.rules.spreading_plague import (
    CAPABILITY as SP_CAPABILITY,
    DEPENDENCIES as SP_DEPS,
    bind as bind_spreading_plague,
    matching_other_creature_refs,
)
from quorune.semantic_choices.context import SemanticChoiceContext
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.great_unclean_one import GreatUncleanOneChoiceHandler
from quorune.semantic_choices.indulgent_tormentor import IndulgentTormentorChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceContinuation, SemanticChoiceError
from quorune.semantic_choices.spreading_plague import SpreadingPlagueChoiceHandler


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


def _extended_registry(entries: list[tuple[str, list[str], tuple[str, ...], str]]) -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    existing = {row["id"] for row in raw["capabilities"]}
    for cap_id, rules, deps, module in entries:
        if cap_id in existing:
            continue
        raw["capabilities"].append({
            "id": cap_id,
            "version": 1,
            "status": "trusted",
            "supported_profiles": ["traditional", "commander_duel", "commander_review"],
            "required_evidence": ["positive", "negative", "interaction", "multiplayer", "replay"],
            "dependencies": [d for d in deps if d != cap_id],
            "official_rules": rules,
            "blockers": [],
            "applicability": {
                "summary": f"Isolated Wave 10 verification capability for {cap_id}.",
                "inputs": ["compiled trigger event"],
                "outputs": ["closed effect sequence"],
                "exclusions": ["uncompiled variants"],
            },
            "implementation_components": [module],
            "dependency_fail_closed_status": "passed",
            "dependency_fail_closed_rationale": "Fails closed when absent from the active registry.",
            "implementation_mutation_status": "killed",
            "implementation_mutation_rationale": "Removing predicate or option validation alters observed outcomes.",
            "positive_tests": ["test_p1_wave10_three_cards"],
            "negative_tests": ["test_p1_wave10_three_cards"],
            "interaction_tests": ["test_p1_wave10_three_cards"],
            "multiplayer_tests": ["test_p1_wave10_three_cards"],
            "privacy_tests": ["test_p1_wave10_three_cards"],
            "replay_tests": ["test_p1_wave10_three_cards"],
        })
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        reg = CapabilityRegistry.from_path(path)
        reg.mark_evidence_verified("0" * 64)
        return reg


def _obj(ref: str, logical_id: str, controller: str, *, types=("creature",), colors=()):
    return SimpleNamespace(
        ref=ref,
        object_id=ref,
        logical_object_id=logical_id,
        controller=controller,
        types=types,
        colors=colors,
    )


def _ctx(actor: str, query, *, stack_controller: str = "A") -> SemanticChoiceContext:
    return SemanticChoiceContext(
        actor=actor,
        stack_ref="S:1",
        stack_controller=stack_controller,
        stack_label="Wave 10 Trigger",
        source_ref="C:src",
        card_ref=None,
        semantic_program_id="prog:w10",
        semantic_program_version=1,
        query=query,
    )


class Wave10ThreeP1CardsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.default_registry = load_default_capability_registry()
        cls.extended_registry = _extended_registry([
            (SP_CAPABILITY, ["105.4", "603.6a", "701.8a", "701.19c"], SP_DEPS, "quorune.rules.spreading_plague"),
            (GUO_CAPABILITY, ["111.6", "119.3", "603.2", "608.2c"], GUO_DEPS, "quorune.rules.great_unclean_one"),
            (IT_CAPABILITY, ["119.4", "121.1", "603.2", "701.14a"], IT_DEPS, "quorune.rules.indulgent_tormentor"),
        ])
        cls.choice_registry = default_semantic_choice_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_default_registry_fails_closed_for_all_three_cards(self):
        raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
        excluded = {SP_CAPABILITY, GUO_CAPABILITY, IT_CAPABILITY}
        raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "caps.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            stripped_registry = CapabilityRegistry.from_path(path)
            stripped_registry.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        for name, expected_cap in (
            ("Spreading Plague", SP_CAPABILITY),
            ("Great Unclean One", GUO_CAPABILITY),
            ("Indulgent Tormentor", IT_CAPABILITY),
        ):
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                default_ir = compile_oracle_card(
                    record,
                    capability_registry=self.default_registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", default_ir.status, default_ir.material_residuals)
                ir = compile_oracle_card(
                    record,
                    capability_registry=stripped_registry,
                    capability_profile="commander_review",
                )
                self.assertNotEqual("exact", ir.status)
                all_blockers = [b for r in ir.material_residuals for b in r.blockers]
                self.assertIn(f"capability:missing:{expected_cap}", all_blockers)

    def test_extended_registry_compiles_all_three_cards_exact(self):
        for name in ("Spreading Plague", "Great Unclean One", "Indulgent Tormentor"):
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.extended_registry,
                    capability_profile="commander_review",
                )
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)

    def test_semantic_choice_registry_registers_all_three_handlers(self):
        for handler_cls in (
            SpreadingPlagueChoiceHandler,
            GreatUncleanOneChoiceHandler,
            IndulgentTormentorChoiceHandler,
        ):
            h = handler_cls()
            self.assertIs(type(self.choice_registry.handler_for_operation(h.operation)), handler_cls)

    def test_spreading_plague_binding_color_matching_and_no_regen(self):
        item = SimpleNamespace(
            kind="triggered_ability",
            context={
                "event": "creature.enter",
                "currently_resolving": True,
                "card": "C:entrant",
                "card_object_identity": "entrant@2",
                "colors": ["B", "R"],
            },
        )
        bound = bind_spreading_plague(None, item, {
            "op": "destroy_sharing_color_with_event_object",
            "regeneration_prohibited": True,
        })
        self.assertEqual(["B", "R"], bound["event_colors"])
        self.assertTrue(bound["regeneration_prohibited"])

        objects = (
            _obj("C:entrant", "entrant@2", "A", colors=("B", "R")),
            _obj("C:black", "black@1", "B", colors=("B",)),
            _obj("C:red", "red@1", "C", colors=("R",)),
            _obj("C:blue", "blue@1", "D", colors=("U",)),
            _obj("C:colorless", "cl@1", "D", colors=()),
            _obj("C:enchant", "enc@1", "A", types=("enchantment",), colors=("B",)),
            _obj("C:entrant", "entrant@3", "A", colors=("B",)),  # blinked incarnation IS another creature
        )
        query = SimpleNamespace(objects=lambda zones=(): objects)
        prep = SpreadingPlagueChoiceHandler().prepare(bound, _ctx("A", query))
        self.assertIsNone(prep.request)
        destroy_eff, = prep.auto_continue.prepend_effects
        self.assertEqual("destroy_selected", destroy_eff["op"])
        self.assertTrue(destroy_eff["regeneration_prohibited"])
        self.assertEqual(("C:black", "C:red", "C:entrant"), tuple(destroy_eff["cards"]))

        # Colorless entering creature destroys nothing (CR 105.4).
        self.assertEqual([], matching_other_creature_refs(
            objects, event_card="C:colorless", event_identity="cl@1", event_colors=(),
        ))

        # Verify _apply_destroy_selected forwards regeneration_prohibited=True.
        captured = {}
        fake_host = SimpleNamespace(
            _resolve_object=lambda actor, ref, zones=None: SimpleNamespace(ref=ref),
            state=SimpleNamespace(cards={}),
        )
        from unittest.mock import patch
        with patch("quorune.effect_runtime.zones_and_attachments.destroy_permanent_refs") as mock_destroy:
            mock_destroy.return_value = SimpleNamespace(destroyed_object_ids=())
            _apply_destroy_selected(
                fake_host,
                {"cards": ["C:black"], "regeneration_prohibited": True},
                actor="A", operation="destroy_selected", reason="Spreading Plague",
            )
            captured["regen"] = mock_destroy.call_args.kwargs["regeneration_prohibited"]
        self.assertTrue(captured["regen"])

        # Missing snapshot fails closed.
        bad_item = SimpleNamespace(kind="triggered_ability", context={"event": "creature.enter", "currently_resolving": True})
        with self.assertRaises(ValueError):
            bind_spreading_plague(None, bad_item, {"op": "destroy_sharing_color_with_event_object"})

    def test_p1_28_spreading_plague_uses_live_colors_with_snapshot_fallback(self):
        item = SimpleNamespace(
            kind="triggered_ability",
            context={
                "event": "creature.enter",
                "currently_resolving": True,
                "card": "C:entrant",
                "card_object_identity": "entrant@2",
                "colors": ["B"],
            },
        )
        raw_effect = {"op": "destroy_sharing_color_with_event_object", "regeneration_prohibited": True}

        def _fake_host(card, live_colors):
            return SimpleNamespace(
                state=SimpleNamespace(cards={"oid:entrant": card}),
                _public_object_query_result=lambda obj: SimpleNamespace(colors=tuple(live_colors)),
            )

        # 10/4/2004 ruling: entering creature became blue before resolution -> destroys blue, not black.
        live_card = SimpleNamespace(ref="C:entrant", logical_object_id="entrant@2", zone="battlefield", phased_out=False)
        bound_blue = bind_spreading_plague(_fake_host(live_card, ("u",)), item, raw_effect)
        self.assertEqual(["U"], bound_blue["event_colors"])

        # Colorless shift before resolution -> empty list (do NOT fall back to snapshot ["B"]).
        bound_colorless = bind_spreading_plague(_fake_host(live_card, ()), item, raw_effect)
        self.assertEqual([], bound_colorless["event_colors"])

        # Blinked (new logical_object_id), left battlefield, or phased out -> fall back to sealed snapshot ["B"].
        for fallback_card in (
            SimpleNamespace(ref="C:entrant", logical_object_id="entrant@3", zone="battlefield", phased_out=False),
            SimpleNamespace(ref="C:entrant", logical_object_id="entrant@2", zone="graveyard", phased_out=False),
            SimpleNamespace(ref="C:entrant", logical_object_id="entrant@2", zone="battlefield", phased_out=True),
        ):
            bound_fb = bind_spreading_plague(_fake_host(fallback_card, ("G",)), item, raw_effect)
            self.assertEqual(["B"], bound_fb["event_colors"])

    def test_great_unclean_one_counts_post_loss_opponents_and_respects_teams(self):
        # After each opponent loses 2 life: A=40, B=41->39 (<40), C=42->40 (tied), D=35->33 (<40) => 2 tokens.
        life = {"A": 40, "B": 39, "C": 40, "D": 33}
        query = SimpleNamespace(
            active_seats=("A", "B", "C", "D"),
            player_life=lambda seat: life[seat],
            team_groups=None,
        )
        self.assertEqual(2, opponents_with_less_life(query, "A"))
        effect = {
            "op": "create_tokens_per_opponent_less_life",
            "schema_version": 1,
            "player": "$controller",
            "name": "Plaguebearer of Nurgle",
            "power": "1",
            "toughness": "3",
            "color": "B",
            "subtype": "Demon",
        }
        prep = GreatUncleanOneChoiceHandler().prepare(effect, _ctx("A", query))
        tok, = prep.auto_continue.prepend_effects
        self.assertEqual("create_token", tok["op"])
        self.assertEqual(2, tok["quantity"])
        self.assertEqual("Plaguebearer of Nurgle", tok["name"])
        self.assertEqual({"type_line": "Token Creature — Demon", "colors": ("B",), "power": "1", "toughness": "3"},
                         dict(tok["characteristics"]))

        # Team play excludes teammate B.
        query_teams = SimpleNamespace(
            active_seats=("A", "B", "C", "D"),
            player_life=lambda seat: life[seat],
            team_groups=(("A", "B"), ("C", "D")),
        )
        self.assertEqual(1, opponents_with_less_life(query_teams, "A"))

        # Zero qualifying opponents -> no create_token effect.
        life_high = {"A": 20, "B": 30, "C": 20, "D": 25}
        query_high = SimpleNamespace(
            active_seats=("A", "B", "C", "D"),
            player_life=lambda seat: life_high[seat],
            team_groups=None,
        )
        prep_zero = GreatUncleanOneChoiceHandler().prepare(effect, _ctx("A", query_high))
        self.assertEqual((), prep_zero.auto_continue.prepend_effects)

    def test_indulgent_tormentor_all_branches_and_unpayable_auto_draw(self):
        handler = IndulgentTormentorChoiceHandler()
        item = SimpleNamespace(
            kind="triggered_ability",
            controller="A",
            targets=("B",),
            context={"currently_resolving": True},
        )
        host = SimpleNamespace(state=SimpleNamespace(players={"A": object(), "B": object()}))
        bound = bind_indulgent_tormentor(host, item, {
            "op": "draw_unless_opponent_sacrifice_or_pay_life",
            "life_amount": 3,
            "draw_count": 1,
        })
        self.assertEqual("B", bound["player"])
        self.assertEqual("A", bound["drawer"])

        creatures = (_obj("C:bear", "bear@1", "B"), _obj("C:elf", "elf@1", "B"))
        query = SimpleNamespace(
            active_seats=("A", "B", "C", "D"),
            objects=lambda zones=(), controller=None: creatures if controller == "B" else (),
            object=lambda ref, zones=(): next((o for o in creatures if o.ref == ref), None),
            player_life_for_payment=lambda seat: 10,
        )
        prep = handler.prepare(bound, _ctx("B", query, stack_controller="A"))
        self.assertIsNotNone(prep.request)
        self.assertEqual(
            ("decline", "pay_life", "sacrifice:C:bear", "sacrifice:C:elf"),
            tuple(prep.request.choice.legal_values),
        )
        from quorune.semantic_choices.model import SemanticChoiceFrame
        cont = SemanticChoiceContinuation(
            handler_id=handler.handler_id,
            handler_version=1,
            stack_ref="S:1",
            effect=prep.continuation_effect,
            remaining=(),
            destination=None,
            note="Indulgent Tormentor",
            semantic_frame=SemanticChoiceFrame(
                semantic_program_id="prog:it",
                semantic_program_version=1,
                stack_object="S:1",
                instruction_pointer=0,
                controller="A",
            ),
        )

        # Decline -> controller A draws.
        c_draw = handler.complete(cont, {"choice": "decline"}, query)
        self.assertEqual(({"op": "draw", "player": "A", "count": 1},), tuple(dict(e) for e in c_draw.prepend_effects))

        # Pay 3 life -> opponent B pays 3 life.
        c_life = handler.complete(cont, {"choice": "pay_life"}, query)
        self.assertEqual(({"op": "life", "player": "B", "delta": -3},), tuple(dict(e) for e in c_life.prepend_effects))

        # Sacrifice creature -> opponent B sacrifices chosen creature.
        c_sac = handler.complete(cont, {"choice": "sacrifice:C:elf"}, query)
        self.assertEqual(({"op": "sacrifice", "player": "B", "card": "C:elf"},), tuple(dict(e) for e in c_sac.prepend_effects))

        # Invalid option fails closed.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"choice": "sacrifice:C:other"}, query)

        # Neither creatures nor enough life -> auto-continues immediately with controller draw.
        query_empty = SimpleNamespace(
            active_seats=("A", "B", "C", "D"),
            objects=lambda zones=(), controller=None: (),
            player_life_for_payment=lambda seat: 2,
        )
        prep_empty = handler.prepare(bound, _ctx("B", query_empty, stack_controller="A"))
        self.assertIsNone(prep_empty.request)
        self.assertEqual(({"op": "draw", "player": "A", "count": 1},),
                         tuple(dict(e) for e in prep_empty.auto_continue.prepend_effects))


if __name__ == "__main__":
    unittest.main()
