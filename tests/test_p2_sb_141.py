"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-141`` (``p2-b4-21``).

Covers 2 cards:
1. Pyromancer's Goggles (``f76bcbfe-483f-4e63-8425-76feca1abf3e``)
   - ``{T}: Add {R}. When that mana is spent to cast a red instant or sorcery
     spell, copy that spell and you may choose new targets for the copy.``
2. Reconstruct History (``97fad58a-8ee4-4f01-a47a-5ddc9ed845af``)
   - ``Return up to one target artifact card, up to one target enchantment
     card, up to one target instant card, up to one target sorcery card, and
     up to one target planeswalker card from your graveyard to your hand.
     Exile Reconstruct History.``
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, SemanticChoiceError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_reanimate_graveyard_02_runtime import (
    PYROMANCERS_GOGGLES_CAPABILITY,
    PYROMANCERS_GOGGLES_COPY_EVENT,
    PYROMANCERS_GOGGLES_COPY_OP,
    PYROMANCERS_GOGGLES_MANA_ADDED_EVENT,
    PYROMANCERS_GOGGLES_MANA_OP,
    PYROMANCERS_GOGGLES_MANA_SPENT_EVENT,
    PYROMANCERS_GOGGLES_NAME,
    PYROMANCERS_GOGGLES_ORACLE_ID,
    RECONSTRUCT_HISTORY_CAPABILITY,
    RECONSTRUCT_HISTORY_EVENT,
    RECONSTRUCT_HISTORY_NAME,
    RECONSTRUCT_HISTORY_OP,
    RECONSTRUCT_HISTORY_ORACLE_ID,
    P2_B4_21_INTENT_TYPES,
    P2_B4_21_OPS,
    PyromancersGogglesCopyIntent,
    PyromancersGogglesManaIntent,
    ReconstructHistoryIntent,
    bind_p2_b4_21_effect,
    clear_pyromancers_goggles_mana,
    is_red_instant_or_sorcery,
    legal_reconstruct_history_candidates,
    pyromancers_goggles_mana_riders,
    spend_pyromancers_goggles_mana,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_21.json"
FRAGMENT_PATH = REPO_ROOT / "local" / "cap-fragments" / "p2_sb_141.json"


def _make_engine(seed: int = 141) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    p1_deck = DeckDefinition(
        name="p1",
        entries=[
            DeckEntry("Mountain", 12, "mainboard"),
            DeckEntry("Plains", 12, "mainboard"),
            DeckEntry("Pyromancer's Goggles", 1, "mainboard"),
            DeckEntry("Reconstruct History", 1, "mainboard"),
            DeckEntry("Lightning Bolt", 4, "mainboard"),
            DeckEntry("Sol Ring", 1, "mainboard"),
        ],
        commanders=[],
    )
    p2_deck = DeckDefinition(
        name="p2",
        entries=[
            DeckEntry("Forest", 24, "mainboard"),
            DeckEntry("Grizzly Bears", 4, "mainboard"),
        ],
        commanders=[],
    )
    return CommanderEngine.create(
        db,
        {"p1": p1_deck, "p2": p2_deck},
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    owner: str,
    controller: str,
    zone: str,
    name: str,
    oracle_id: str,
    type_line: str,
    tapped: bool = False,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=name,
        owner=owner,
        controller=controller,
        zone=zone,
        tapped=tapped,
        annotations={"type_line": type_line},
    )
    engine.state.cards[object_id] = card
    engine.state.players[owner].zones.setdefault(zone, []).append(object_id)
    return card


class P2Sb141RegistrationTests(unittest.TestCase):
    def test_wire_spec_and_registry_wiring_p2_sb_141(self) -> None:
        raw = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        handlers = load_p2_wire_spec_handlers()
        names = {name for h in handlers for name in h.face_names}
        self.assertIn(PYROMANCERS_GOGGLES_NAME, names)
        self.assertIn(RECONSTRUCT_HISTORY_NAME, names)

        choice_reg = default_semantic_choice_registry()
        ops = set(choice_reg.operations)
        for op in P2_B4_21_OPS:
            self.assertIn(op, ops)

        for intent_cls in P2_B4_21_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_cap_fragment_has_real_oracle_ids_p2_sb_141(self) -> None:
        if not FRAGMENT_PATH.exists():
            self.skipTest("local cap fragment not present")
        doc = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        caps = {c["id"]: c for c in doc["capabilities"]}
        self.assertIn(PYROMANCERS_GOGGLES_CAPABILITY, caps)
        self.assertIn(RECONSTRUCT_HISTORY_CAPABILITY, caps)
        self.assertNotIn("test_modules", caps[PYROMANCERS_GOGGLES_CAPABILITY])
        self.assertNotIn("test_modules", caps[RECONSTRUCT_HISTORY_CAPABILITY])
        self.assertIn(
            PYROMANCERS_GOGGLES_ORACLE_ID,
            caps[PYROMANCERS_GOGGLES_CAPABILITY]["oracle_ids"],
        )
        self.assertIn(
            RECONSTRUCT_HISTORY_ORACLE_ID,
            caps[RECONSTRUCT_HISTORY_CAPABILITY]["oracle_ids"],
        )


class P2Sb141PyromancersGogglesTests(unittest.TestCase):
    def test_is_red_instant_or_sorcery_classifier_p2_sb_141(self) -> None:
        self.assertTrue(is_red_instant_or_sorcery(["R"], "Instant"))
        self.assertTrue(is_red_instant_or_sorcery(["R", "W"], "Sorcery"))
        self.assertTrue(is_red_instant_or_sorcery("red", "Tribal Instant — Goblin"))
        self.assertFalse(is_red_instant_or_sorcery(["R"], "Creature — Human"))
        self.assertFalse(is_red_instant_or_sorcery(["U"], "Instant"))
        self.assertFalse(is_red_instant_or_sorcery([], "Sorcery"))

    def test_tap_adds_r_and_copies_red_instant_with_new_targets_p2_sb_141(self) -> None:
        engine = _make_engine(seed=1411)
        goggles = _add_card(
            engine,
            object_id="oid-goggles-1",
            ref="ref-goggles-1",
            owner="p1",
            controller="p1",
            zone="battlefield",
            name=PYROMANCERS_GOGGLES_NAME,
            oracle_id=PYROMANCERS_GOGGLES_ORACLE_ID,
            type_line="Legendary Artifact",
        )
        choice_reg = default_semantic_choice_registry()
        mana_handler = choice_reg.handler_for_operation(PYROMANCERS_GOGGLES_MANA_OP)
        raw_effect = {
            "op": PYROMANCERS_GOGGLES_MANA_OP,
            "p2_b4_21_version": 1,
            "player": "$controller",
        }
        item = StackItem(
            ref="stack-goggles-act-1",
            stack_id="stack:101",
            label="Pyromancer's Goggles mana ability",
            kind="activated_ability",
            controller="p1",
            source_object_id=goggles.object_id,
            card_object_id=goggles.object_id,
            context={"effects": [raw_effect]},
        )
        bound = bind_p2_b4_21_effect(engine, item, raw_effect)
        self.assertIsNotNone(bound)

        prep = mana_handler.prepare(bound, SimpleNamespace(state=engine.state, actor="p1"))
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        actor, mana_details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(mana_details["outcome"], "mana_added")
        self.assertTrue(goggles.tapped)
        self.assertEqual(len(pyromancers_goggles_mana_riders(engine, "p1", only_unconsumed=True)), 1)

        # Activating again while already tapped fizzles fail-closed.
        _, tapped_details = execute_creation_intent(
            engine,
            PyromancersGogglesManaIntent(actor="p1", source_ref=goggles.ref),
        )
        self.assertEqual(tapped_details["outcome"], "fizzled")
        self.assertEqual(tapped_details["reason"], "source_already_tapped")

        # Put a red instant spell on the stack and spend the Goggles mana on it.
        bolt = StackItem(
            ref="stack-bolt-1",
            stack_id="stack:102",
            label="Lightning Bolt",
            kind="spell",
            controller="p1",
            source_object_id="oid-bolt-1",
            card_object_id="oid-bolt-1",
            context={"targets": ["p2"], "effects": []},
        )
        engine.state.stack.append(bolt)

        spend_details = spend_pyromancers_goggles_mana(
            engine,
            "p1",
            spell_ref=bolt.ref,
            spell_colors=["R"],
            spell_type_line="Instant",
            original_targets=("p2",),
        )
        self.assertTrue(spend_details["trigger_copy"])
        self.assertEqual(spend_details["outcome"], "copy_trigger_queued")
        self.assertEqual(len(pyromancers_goggles_mana_riders(engine, "p1", only_unconsumed=True)), 0)

        # Resolve delayed copy trigger with a new target.
        trigger_item = engine.state.stack[-1]
        self.assertEqual(trigger_item.kind, "triggered_ability")
        copy_handler = choice_reg.handler_for_operation(PYROMANCERS_GOGGLES_COPY_OP)
        copy_effect = trigger_item.context["effects"][0]
        copy_prep = copy_handler.prepare(copy_effect, SimpleNamespace(state=engine.state, actor="p1"))
        self.assertIsNotNone(copy_prep.request)
        completion = copy_handler.complete(
            copy_prep.continuation_effect,
            SimpleNamespace(state=engine.state, actor="p1"),
            {"new_targets": ["p1"]},
        )
        self.assertEqual(len(completion.intents), 1)
        _, copy_details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(copy_details["outcome"], "copied")
        self.assertTrue(copy_details["chose_new_targets"])
        self.assertEqual(copy_details["chosen_targets"], ["p1"])
        self.assertEqual(engine.state.stack[-1].kind, "spell_copy")
        self.assertTrue(engine.state.stack[-1].context["is_copy"])

        codes = {ev.code for ev in engine.state.events}
        self.assertIn(PYROMANCERS_GOGGLES_MANA_ADDED_EVENT, codes)
        self.assertIn(PYROMANCERS_GOGGLES_MANA_SPENT_EVENT, codes)
        self.assertIn(PYROMANCERS_GOGGLES_COPY_EVENT, codes)

    def test_non_red_or_non_instant_spell_does_not_copy_p2_sb_141(self) -> None:
        engine = _make_engine(seed=1412)
        goggles = _add_card(
            engine,
            object_id="oid-goggles-2",
            ref="ref-goggles-2",
            owner="p1",
            controller="p1",
            zone="battlefield",
            name=PYROMANCERS_GOGGLES_NAME,
            oracle_id=PYROMANCERS_GOGGLES_ORACLE_ID,
            type_line="Legendary Artifact",
        )
        execute_creation_intent(
            engine,
            PyromancersGogglesManaIntent(actor="p1", source_ref=goggles.ref),
        )
        details = spend_pyromancers_goggles_mana(
            engine,
            "p1",
            spell_ref="stack-creature-1",
            spell_colors=["R"],
            spell_type_line="Creature — Goblin",
        )
        self.assertFalse(details["trigger_copy"])
        self.assertEqual(details["outcome"], "spent_no_copy")
        self.assertEqual(len(engine.state.stack), 0)

        # Clear helper removes unspent mana cleanly.
        goggles.tapped = False
        execute_creation_intent(
            engine,
            PyromancersGogglesManaIntent(actor="p1", source_ref=goggles.ref),
        )
        self.assertEqual(clear_pyromancers_goggles_mana(engine, "p1"), 1)
        self.assertEqual(len(pyromancers_goggles_mana_riders(engine, "p1", only_unconsumed=True)), 0)

        # Fizzles if original spell left the stack before copy resolved.
        _, fizzle = execute_creation_intent(
            engine,
            PyromancersGogglesCopyIntent(
                actor="p1",
                source_ref=goggles.ref,
                spell_ref="missing-spell-ref",
            ),
        )
        self.assertEqual(fizzle["outcome"], "fizzled")
        self.assertEqual(fizzle["reason"], "spell_no_longer_on_stack")


class P2Sb141ReconstructHistoryTests(unittest.TestCase):
    def test_returns_up_to_one_of_each_type_and_exiles_self_p2_sb_141(self) -> None:
        engine = _make_engine(seed=1413)
        rh = _add_card(
            engine,
            object_id="oid-rh-1",
            ref="ref-rh-1",
            owner="p1",
            controller="p1",
            zone="stack",
            name=RECONSTRUCT_HISTORY_NAME,
            oracle_id=RECONSTRUCT_HISTORY_ORACLE_ID,
            type_line="Sorcery",
        )
        art = _add_card(
            engine,
            object_id="oid-art-1",
            ref="ref-art-1",
            owner="p1",
            controller="p1",
            zone="graveyard",
            name="Static Orb",
            oracle_id="0004ebd0-dfd6-4276-b4a6-de0003e94237",
            type_line="Artifact",
        )
        ench = _add_card(
            engine,
            object_id="oid-ench-1",
            ref="ref-ench-1",
            owner="p1",
            controller="p1",
            zone="graveyard",
            name="Food Fight",
            oracle_id="00571e7f-4e40-4a07-a529-34580e942338",
            type_line="Enchantment",
        )
        inst = _add_card(
            engine,
            object_id="oid-inst-1",
            ref="ref-inst-1",
            owner="p1",
            controller="p1",
            zone="graveyard",
            name="Veil of Summer",
            oracle_id="002965be-a36f-4a09-9ce0-c6535bca1703",
            type_line="Instant",
        )
        sorc = _add_card(
            engine,
            object_id="oid-sorc-1",
            ref="ref-sorc-1",
            owner="p1",
            controller="p1",
            zone="graveyard",
            name="Road of Return",
            oracle_id="0007c283-5b7a-4c00-9ca1-b455c8dff8c3",
            type_line="Sorcery",
        )
        pw = _add_card(
            engine,
            object_id="oid-pw-1",
            ref="ref-pw-1",
            owner="p1",
            controller="p1",
            zone="graveyard",
            name="Tamiyo, Compleated Sage",
            oracle_id="021b4745-4a15-462c-a6b0-2dee1dc9d196",
            type_line="Legendary Planeswalker — Tamiyo",
        )
        opp_art = _add_card(
            engine,
            object_id="oid-opp-art-1",
            ref="ref-opp-art-1",
            owner="p2",
            controller="p2",
            zone="graveyard",
            name="Weakstone",
            oracle_id="004584f8-fd89-4a3e-9782-c117dbe1532b",
            type_line="Artifact",
        )

        candidates = legal_reconstruct_history_candidates(engine, "p1")
        self.assertEqual(candidates["artifact"], (art.ref,))
        self.assertEqual(candidates["enchantment"], (ench.ref,))
        self.assertEqual(candidates["instant"], (inst.ref,))
        self.assertEqual(candidates["sorcery"], (sorc.ref,))
        self.assertEqual(candidates["planeswalker"], (pw.ref,))
        self.assertNotIn(opp_art.ref, candidates["artifact"])

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(RECONSTRUCT_HISTORY_OP)
        raw_effect = {
            "op": RECONSTRUCT_HISTORY_OP,
            "p2_b4_21_version": 1,
            "_actor": "p1",
            "_source_ref": rh.ref,
        }
        prep = handler.prepare(raw_effect, SimpleNamespace(state=engine.state, actor="p1"))
        self.assertIsNotNone(prep.request)

        # Reject duplicate selection.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                SimpleNamespace(state=engine.state, actor="p1"),
                {"selected_refs": [art.ref, art.ref]},
            )

        completion = handler.complete(
            prep.continuation_effect,
            SimpleNamespace(state=engine.state, actor="p1"),
            {"selected_refs": [art.ref, ench.ref, inst.ref, sorc.ref, pw.ref]},
        )
        self.assertEqual(len(completion.intents), 1)
        actor, details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(actor, "p1")
        self.assertEqual(details["outcome"], "resolved")
        self.assertEqual(len(details["returned_refs"]), 5)
        self.assertTrue(details["exiled_self"])

        for card in (art, ench, inst, sorc, pw):
            self.assertEqual(engine.state.cards[card.object_id].zone, "hand")
        self.assertEqual(engine.state.cards[rh.object_id].zone, "exile")
        self.assertEqual(engine.state.cards[opp_art.object_id].zone, "graveyard")
        self.assertIn(RECONSTRUCT_HISTORY_EVENT, {ev.code for ev in engine.state.events})

    def test_empty_graveyard_auto_continues_and_exiles_self_p2_sb_141(self) -> None:
        engine = _make_engine(seed=1414)
        rh = _add_card(
            engine,
            object_id="oid-rh-2",
            ref="ref-rh-2",
            owner="p1",
            controller="p1",
            zone="stack",
            name=RECONSTRUCT_HISTORY_NAME,
            oracle_id=RECONSTRUCT_HISTORY_ORACLE_ID,
            type_line="Sorcery",
        )
        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(RECONSTRUCT_HISTORY_OP)
        raw_effect = {
            "op": RECONSTRUCT_HISTORY_OP,
            "p2_b4_21_version": 1,
            "_actor": "p1",
            "_source_ref": rh.ref,
        }
        prep = handler.prepare(raw_effect, SimpleNamespace(state=engine.state, actor="p1"))
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        _, details = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(details["returned_refs"], [])
        self.assertTrue(details["exiled_self"])
        self.assertEqual(engine.state.cards[rh.object_id].zone, "exile")


if __name__ == "__main__":
    unittest.main()
