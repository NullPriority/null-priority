"""Unit tests for mass non-Eldrazi sacrifice token generation (Emrakul's Evangel)
and dual-type spell regrowth with discard and self-exile (Shreds of Sanity).
"""
from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.mass_sacrifice_and_spell_regrowth import (
    EmrakulsEvangelChoiceHandler,
    ShredsOfSanityChoiceHandler,
    register_mass_sacrifice_and_spell_regrowth_choices,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.mass_sacrifice_and_spell_regrowth import (
    EMRAKULS_EVANGEL_CAPABILITY,
    EMRAKULS_EVANGEL_EVENT,
    EMRAKULS_EVANGEL_OP,
    EMRAKULS_EVANGEL_ORACLE_ID,
    EMRAKULS_EVANGEL_STATS_KEY,
    EmrakulsEvangelSacrificeTokensIntent,
    SHREDS_OF_SANITY_CAPABILITY,
    SHREDS_OF_SANITY_EVENT,
    SHREDS_OF_SANITY_OP,
    SHREDS_OF_SANITY_ORACLE_ID,
    SHREDS_OF_SANITY_STATS_KEY,
    ShredsOfSanityIntent,
    bind_mass_sacrifice_and_spell_regrowth_effect,
    execute_mass_sacrifice_and_spell_regrowth_intent,
    legal_other_non_eldrazi_creature_refs,
)
from tests.common import resolve_pinned_card_db

FRAGMENT_PATH = (
    Path(__file__).resolve().parents[1]
    / "local"
    / "cap-fragments"
    / "mass_sacrifice_and_spell_regrowth.json"
)


class _FakeSink:
    def __init__(self, state: GameState, card_db: CardDatabase | None = None) -> None:
        self.state = state
        self.card_db = card_db

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=int(getattr(self.state, "revision", 0) or 0),
                turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
                active_player=str(getattr(self.state, "active_player", actor) or actor),
                phase="main1",
                step="main1",
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _make_state(
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    seed: int = 7,
) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-mass-sac-regrow",
        config=GameConfig(seed=seed),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = active_player
    state.turn_sequence = 1
    return state


def _add_card(
    state: GameState,
    *,
    object_id: str,
    ref: str,
    printed_name: str,
    type_line: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    oracle_id: str = "",
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id or f"oid-{object_id}",
        printed_name=printed_name,
        marked_damage=0,
        annotations={"type_line": type_line},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    state.cards[object_id] = card
    return card


def _make_stack_item(
    *,
    item_id: str,
    controller: str,
    ref: str,
    context: dict | None = None,
) -> StackItem:
    return StackItem(
        stack_id=item_id,
        ref=ref,
        kind="ability",
        controller=controller,
        label=ref,
        context=dict(context or {}),
    )


def _clone_registry_with_fragment():
    from quorune.rules.capabilities import CapabilityRegistry

    base = load_default_capability_registry()
    reg_meta = json.loads(
        (
            Path(__file__).resolve().parents[1]
            / "quorune"
            / "rules"
            / "capability-registry.json"
        ).read_text(encoding="utf-8")
    )
    raw = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = list(base.capabilities())
    existing = {c["id"] for c in caps}
    for c in raw["capabilities"]:
        if c["id"] not in existing:
            caps.append(c)
            existing.add(c["id"])
    return CapabilityRegistry(
        {
            "schema_version": reg_meta["schema_version"],
            "registry_version": reg_meta["registry_version"],
            "effective_date": reg_meta["effective_date"],
            "source_sha256": reg_meta["source_sha256"],
            "profiles": reg_meta["profiles"],
            "aggregates": reg_meta["aggregates"],
            "capabilities": caps,
        }
    )


class MassSacrificeAndSpellRegrowthTests(unittest.TestCase):
    def test_wire_spec_compiles_both_cards_with_pinned_db(self) -> None:
        if not FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {FRAGMENT_PATH}")
        db = CardDatabase(resolve_pinned_card_db())
        load_p2_wire_spec_handlers()
        reg = _clone_registry_with_fragment()
        expected = (
            (
                EMRAKULS_EVANGEL_ORACLE_ID,
                "Emrakul's Evangel",
                "activated_ability",
                "emrakuls-evangel-mass-sacrifice-tokens-v1",
            ),
            (
                SHREDS_OF_SANITY_ORACLE_ID,
                "Shreds of Sanity",
                "spell_effect",
                "shreds-of-sanity-regrow-discard-exile-v1",
            ),
        )
        for oid, expected_name, expected_kind, expected_template in expected:
            rec = db.by_oracle_id(oid)
            self.assertEqual(expected_name, rec.name)
            compiled = compile_oracle_card(rec, capability_registry=reg)
            self.assertEqual(1, len(compiled.faces), f"Expected 1 face for {expected_name}")
            face_dict = compiled.faces[0].to_dict()
            nodes = face_dict.get("nodes", [])
            self.assertEqual(1, len(nodes), f"Expected 1 node for {expected_name}")
            self.assertEqual(expected_kind, nodes[0].get("kind"))
            self.assertEqual(expected_template, nodes[0].get("template_id"))
            for res in compiled.material_residuals:
                self.assertEqual(
                    ("capability:evidence_index:unverified",),
                    res.blockers,
                    f"Unexpected blockers for {expected_name}: {res.blockers}",
                )

    def test_registry_registration_exposes_both_ops(self) -> None:
        reg = SemanticChoiceRegistry()
        register_mass_sacrifice_and_spell_regrowth_choices(reg)
        self.assertIsNotNone(reg.handler_for_operation(EMRAKULS_EVANGEL_OP))
        self.assertIsNotNone(reg.handler_for_operation(SHREDS_OF_SANITY_OP))

    def test_emrakuls_evangel_zero_other_creatures_counts_self(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        evangel = _add_card(
            state,
            object_id="ev-1",
            ref="ev-1",
            printed_name="Emrakul's Evangel",
            type_line="Creature — Human Horror",
            zone="battlefield",
            owner="p1",
            oracle_id=EMRAKULS_EVANGEL_ORACLE_ID,
        )
        # Eldrazi creature should NOT be a legal additional sacrifice.
        _add_card(
            state,
            object_id="eld-1",
            ref="eld-1",
            printed_name="Eldrazi Scion",
            type_line="Creature — Eldrazi Scion",
            zone="battlefield",
            owner="p1",
        )
        self.assertEqual((), legal_other_non_eldrazi_creature_refs(sink, "p1", "ev-1"))

        handler = EmrakulsEvangelChoiceHandler()
        item = _make_stack_item(item_id="st-1", controller="p1", ref="ev-1")
        bound = bind_mass_sacrifice_and_spell_regrowth_effect(
            sink, item, {"op": EMRAKULS_EVANGEL_OP, "player": "$controller"}
        )
        assert bound is not None
        prep = handler.prepare(sink, item, bound)
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(1, len(prep.preparation_intents))

        actor, details = execute_mass_sacrifice_and_spell_regrowth_intent(
            sink, prep.preparation_intents[0]
        )
        self.assertEqual("p1", actor)
        self.assertEqual("graveyard", evangel.zone)
        self.assertTrue(evangel.tapped)
        self.assertEqual(1, details["sacrificed_count"])
        self.assertEqual(1, details["created_token_count"])
        tok = state.cards[details["created_token_refs"][0]]
        self.assertEqual("battlefield", tok.zone)
        self.assertEqual("Creature — Eldrazi Horror", tok.annotations["type_line"])
        self.assertEqual(3, tok.annotations["power"])
        self.assertEqual(2, tok.annotations["toughness"])
        self.assertEqual([], tok.annotations["colors"])
        self.assertEqual(EMRAKULS_EVANGEL_EVENT, state.events[-1].code)
        self.assertEqual(1, len(state.players["p1"].stats[EMRAKULS_EVANGEL_STATS_KEY]))

    def test_emrakuls_evangel_self_and_other_non_eldrazi_creates_exact_tokens(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        evangel = _add_card(
            state,
            object_id="ev-1",
            ref="ev-1",
            printed_name="Emrakul's Evangel",
            type_line="Creature — Human Horror",
            zone="battlefield",
            owner="p1",
        )
        c1 = _add_card(
            state,
            object_id="c-1",
            ref="c-1",
            printed_name="Bear",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p1",
        )
        c2 = _add_card(
            state,
            object_id="c-2",
            ref="c-2",
            printed_name="Elf",
            type_line="Creature — Elf",
            zone="battlefield",
            owner="p1",
        )
        handler = EmrakulsEvangelChoiceHandler()
        item = _make_stack_item(item_id="st-2", controller="p1", ref="ev-1")
        prep = handler.prepare(
            sink, item, {"op": EMRAKULS_EVANGEL_OP, "controller": "p1", "source_ref": "ev-1"}
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(("c-1", "c-2"), prep.request.choice.legal_refs)

        comp = handler.complete(
            sink,
            prep.request,
            prep.continuation_effect,
            {"additional_sacrifice_refs": ["c-1", "c-2"]},
        )
        actor, details = execute_mass_sacrifice_and_spell_regrowth_intent(sink, comp.intents[0])
        self.assertEqual("p1", actor)
        self.assertEqual("graveyard", evangel.zone)
        self.assertEqual("graveyard", c1.zone)
        self.assertEqual("graveyard", c2.zone)
        self.assertEqual(3, details["sacrificed_count"])
        self.assertEqual(3, details["created_token_count"])

    def test_emrakuls_evangel_rejects_opponent_and_eldrazi_creatures(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        _add_card(
            state,
            object_id="ev-1",
            ref="ev-1",
            printed_name="Emrakul's Evangel",
            type_line="Creature — Human Horror",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="bear-p1",
            ref="bear-p1",
            printed_name="Bear",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="eld-p1",
            ref="eld-p1",
            printed_name="Eldrazi",
            type_line="Creature — Eldrazi",
            zone="battlefield",
            owner="p1",
        )
        _add_card(
            state,
            object_id="bear-p2",
            ref="bear-p2",
            printed_name="Opp Bear",
            type_line="Creature — Bear",
            zone="battlefield",
            owner="p2",
        )
        handler = EmrakulsEvangelChoiceHandler()
        item = _make_stack_item(item_id="st-3", controller="p1", ref="ev-1")
        prep = handler.prepare(
            sink, item, {"op": EMRAKULS_EVANGEL_OP, "controller": "p1", "source_ref": "ev-1"}
        )
        self.assertEqual(("bear-p1",), prep.request.choice.legal_refs)
        for bad_ref in ("eld-p1", "bear-p2", "ev-1"):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(
                    sink,
                    prep.request,
                    prep.continuation_effect,
                    {"additional_sacrifice_refs": [bad_ref]},
                )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                sink,
                prep.request,
                prep.continuation_effect,
                {"additional_sacrifice_refs": ["bear-p1", "bear-p1"]},
            )

    def test_shreds_returns_both_discards_returned_card_when_hand_empty_and_exiles(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        shreds = _add_card(
            state,
            object_id="shreds-1",
            ref="shreds-1",
            printed_name="Shreds of Sanity",
            type_line="Sorcery",
            zone="stack",
            owner="p1",
            oracle_id=SHREDS_OF_SANITY_ORACLE_ID,
        )
        inst = _add_card(
            state,
            object_id="inst-1",
            ref="inst-1",
            printed_name="Bolt",
            type_line="Instant",
            zone="graveyard",
            owner="p1",
        )
        sorc = _add_card(
            state,
            object_id="sorc-1",
            ref="sorc-1",
            printed_name="Divination",
            type_line="Sorcery",
            zone="graveyard",
            owner="p1",
        )
        handler = ShredsOfSanityChoiceHandler()
        item = _make_stack_item(item_id="st-4", controller="p1", ref="shreds-1")

        # Step 1: instant target
        p1 = handler.prepare(
            sink, item, {"op": SHREDS_OF_SANITY_OP, "controller": "p1", "source_ref": "shreds-1"}
        )
        self.assertIsNotNone(p1.request)
        self.assertEqual(("inst-1",), p1.request.choice.legal_refs)

        # Step 2: sorcery target via prepend_effects continuation
        c1 = handler.complete(
            sink, p1.request, p1.continuation_effect, {"instant_target_ref": "inst-1"}
        )
        self.assertEqual(1, len(c1.prepend_effects))
        p2 = handler.prepare(sink, item, c1.prepend_effects[0])
        self.assertIsNotNone(p2.request)
        self.assertEqual(("sorc-1",), p2.request.choice.legal_refs)

        # Step 3: discard (hand was empty, so must discard one of the returned cards)
        c2 = handler.complete(
            sink,
            p2.request,
            p2.continuation_effect,
            {"sorcery_target_ref": "sorc-1"},
        )
        self.assertEqual(1, len(c2.prepend_effects))
        p3 = handler.prepare(sink, item, c2.prepend_effects[0])
        self.assertIsNotNone(p3.request)
        self.assertEqual(("inst-1", "sorc-1"), p3.request.choice.legal_refs)

        c3 = handler.complete(
            sink,
            p3.request,
            p3.continuation_effect,
            {"discard_ref": "inst-1"},
        )
        self.assertEqual(1, len(c3.intents))
        actor, details = execute_mass_sacrifice_and_spell_regrowth_intent(sink, c3.intents[0])
        self.assertEqual("p1", actor)
        self.assertFalse(details["fizzled"])
        self.assertEqual(["inst-1", "sorc-1"], details["returned_refs"])
        self.assertEqual("inst-1", details["discarded_ref"])
        self.assertTrue(details["exiled_self"])
        self.assertEqual("graveyard", inst.zone)
        self.assertEqual("hand", sorc.zone)
        self.assertEqual("exile", shreds.zone)
        self.assertEqual(SHREDS_OF_SANITY_EVENT, state.events[-1].code)
        self.assertEqual(1, len(state.players["p1"].stats[SHREDS_OF_SANITY_STATS_KEY]))

    def test_shreds_partial_illegal_target_still_returns_other_discards_and_exiles(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        shreds = _add_card(
            state,
            object_id="shreds-1",
            ref="shreds-1",
            printed_name="Shreds of Sanity",
            type_line="Sorcery",
            zone="stack",
            owner="p1",
        )
        # inst-1 moved to exile before resolution (illegal); sorc-1 still in graveyard (legal).
        _add_card(
            state,
            object_id="inst-1",
            ref="inst-1",
            printed_name="Bolt",
            type_line="Instant",
            zone="exile",
            owner="p1",
        )
        sorc = _add_card(
            state,
            object_id="sorc-1",
            ref="sorc-1",
            printed_name="Divination",
            type_line="Sorcery",
            zone="graveyard",
            owner="p1",
        )
        extra = _add_card(
            state,
            object_id="hand-1",
            ref="hand-1",
            printed_name="Mountain",
            type_line="Basic Land — Mountain",
            zone="hand",
            owner="p1",
        )
        intent = ShredsOfSanityIntent(
            controller="p1",
            source_ref="shreds-1",
            instant_target_ref="inst-1",
            sorcery_target_ref="sorc-1",
            discard_ref="hand-1",
            had_targets=True,
            fizzled=False,
        )
        _actor, details = execute_mass_sacrifice_and_spell_regrowth_intent(sink, intent)
        self.assertFalse(details["fizzled"])
        self.assertEqual(["sorc-1"], details["returned_refs"])
        self.assertEqual("hand-1", details["discarded_ref"])
        self.assertTrue(details["exiled_self"])
        self.assertEqual("hand", sorc.zone)
        self.assertEqual("graveyard", extra.zone)
        self.assertEqual("exile", shreds.zone)

    def test_shreds_all_targets_illegal_fizzles_without_discard_or_exile(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        shreds = _add_card(
            state,
            object_id="shreds-1",
            ref="shreds-1",
            printed_name="Shreds of Sanity",
            type_line="Sorcery",
            zone="stack",
            owner="p1",
        )
        _add_card(
            state,
            object_id="inst-1",
            ref="inst-1",
            printed_name="Bolt",
            type_line="Instant",
            zone="exile",
            owner="p1",
        )
        hand_card = _add_card(
            state,
            object_id="hand-1",
            ref="hand-1",
            printed_name="Mountain",
            type_line="Basic Land — Mountain",
            zone="hand",
            owner="p1",
        )
        intent = ShredsOfSanityIntent(
            controller="p1",
            source_ref="shreds-1",
            instant_target_ref="inst-1",
            sorcery_target_ref="",
            discard_ref="hand-1",
            had_targets=True,
            fizzled=False,
        )
        _actor, details = execute_mass_sacrifice_and_spell_regrowth_intent(sink, intent)
        self.assertTrue(details["fizzled"])
        self.assertEqual([], details["returned_refs"])
        self.assertEqual("", details["discarded_ref"])
        self.assertFalse(details["exiled_self"])
        self.assertEqual("hand", hand_card.zone)
        self.assertNotEqual("exile", shreds.zone)

    def test_shreds_zero_targets_still_discards_and_exiles(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        shreds = _add_card(
            state,
            object_id="shreds-1",
            ref="shreds-1",
            printed_name="Shreds of Sanity",
            type_line="Sorcery",
            zone="stack",
            owner="p1",
        )
        hand_card = _add_card(
            state,
            object_id="hand-1",
            ref="hand-1",
            printed_name="Mountain",
            type_line="Basic Land — Mountain",
            zone="hand",
            owner="p1",
        )
        handler = ShredsOfSanityChoiceHandler()
        item = _make_stack_item(item_id="st-5", controller="p1", ref="shreds-1")
        prep = handler.prepare(
            sink,
            item,
            {
                "op": SHREDS_OF_SANITY_OP,
                "controller": "p1",
                "source_ref": "shreds-1",
                "targets_explicit": True,
            },
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(("hand-1",), prep.request.choice.legal_refs)
        comp = handler.complete(
            sink, prep.request, prep.continuation_effect, {"discard_ref": "hand-1"}
        )
        _actor, details = execute_mass_sacrifice_and_spell_regrowth_intent(sink, comp.intents[0])
        self.assertFalse(details["fizzled"])
        self.assertEqual([], details["returned_refs"])
        self.assertEqual("hand-1", details["discarded_ref"])
        self.assertTrue(details["exiled_self"])
        self.assertEqual("graveyard", hand_card.zone)
        self.assertEqual("exile", shreds.zone)

    def test_shreds_ignores_opponents_graveyard_cards(self) -> None:
        state = _make_state()
        sink = _FakeSink(state)
        _add_card(
            state,
            object_id="opp-inst",
            ref="opp-inst",
            printed_name="Opp Bolt",
            type_line="Instant",
            zone="graveyard",
            owner="p2",
        )
        _add_card(
            state,
            object_id="opp-sorc",
            ref="opp-sorc",
            printed_name="Opp Sorcery",
            type_line="Sorcery",
            zone="graveyard",
            owner="p2",
        )
        handler = ShredsOfSanityChoiceHandler()
        item = _make_stack_item(item_id="st-6", controller="p1", ref="shreds-1")
        prep = handler.prepare(
            sink, item, {"op": SHREDS_OF_SANITY_OP, "controller": "p1", "source_ref": "shreds-1"}
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)


if __name__ == "__main__":
    unittest.main()
