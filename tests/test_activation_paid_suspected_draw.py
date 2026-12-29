"""CR 701.60: paid designation, rather than a keyword, selects one draw result."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.activation_paid_characteristic_model import (
    ACTIVATION_PAID_SUBTYPE_CONTEXT, ActivationPaidCreatureCharacteristics,
)
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.paid_sacrifice_conditions import ACTIVATION_PAID_SUSPECTED_DRAW_CAPABILITY as CAPABILITY
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


NAME = "Agency Coroner"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests/fixtures"


class ActivationPaidSuspectedDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((FIXTURES / "bound-effect-program-cards.json").read_bytes())
        base["cards"] = [row for row in base["cards"] if row["name"] == "Generic Bound Plains"]
        base["rulings"] = []
        basic = folder / "base.json"
        basic.write_text(json.dumps(base), encoding="utf-8")
        path = folder / "activation-paid-suspected.sqlite3"
        build_fixture_database([basic, FIXTURES / "activation-paid-suspected-draw-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Paid suspected creature", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def program(self):
        card = self.db.lookup(NAME, fuzzy=False)
        result, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        program, = semantics.programs_for_oracle(card.oracle_id)
        return card, program

    def test_complete_original_uses_another_creature_and_exactly_one_draw_branch(self):
        card, program = self.program()
        self.assertIsNone(program.target_schema)
        self.assertIn(CAPABILITY, program.capability_dependencies)
        self.assertEqual({"B": 1, "GENERIC": 2}, {k: v for k, v in program.cost_schema["mana"].items() if v})
        self.assertEqual(1, program.cost_schema["choices"][0]["other"])
        effect, = program.effects
        self.assertEqual((3, "suspected"), (effect["cast_fact"]["schema_version"], effect["condition"]["trait"]))
        self.assertEqual(({"op": "draw", "player": "$controller", "count": 2, "private": True},), tuple(effect["effects"]))
        self.assertEqual(({"op": "draw", "player": "$controller", "count": 1, "private": True},), tuple(effect["otherwise_effects"]))
        for text in (
            card.oracle_text.replace("Sacrifice another", "Sacrifice a"),
            card.oracle_text.replace("was suspected", "was a Human"),
            card.oracle_text.replace("cards instead", "cards"),
            card.oracle_text.replace("draw two", "draw three"),
        ):
            with self.subTest(text=text):
                value = compile_oracle_card(replace(card, oracle_text=text), capability_registry=self.registry,
                                            capability_profile=PROFILE)
                self.assertFalse(any(CAPABILITY in n.capability_dependencies for f in value.faces for n in f.nodes))

    def test_raw_result_rejects_legacy_reference_wrong_amount_or_changed_price(self):
        _, program = self.program()
        effect, = program.effects
        child, = effect["effects"]
        for changed in (
            replace(program, handlers=()),
            replace(program, cost_schema={**program.cost_schema, "mana": {**program.cost_schema["mana"], "GENERIC": 1}}),
            replace(program, effects=({**effect, "cast_fact": {**effect["cast_fact"], "schema_version": 2}},)),
            replace(program, effects=({**effect, "effects": [{**child, "count": 3}]},)),
            replace(program, effects=({**effect, "cast_fact": True},)),
        ):
            with self.subTest(changed=changed.to_dict()):
                result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(result["strict"], result)
        dependencies = [cap for cap in program.capability_dependencies if cap != CAPABILITY]
        changed = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile=PROFILE).to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(result["strict"], result)
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, result["blockers"])

    def pay(self, game, source, paid, suspected):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        command = {"action_id": action["id"], "cost_objects": [paid.ref], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertFalse(game.act("pilot:A", {**command, "cost_objects": [source.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual("graveyard", game.state.cards[paid.object_id].zone)
        self.assertIsNone(game.state.cards[paid.object_id].suspected_at)
        fact = game.state.stack[-1].context[ACTIVATION_PAID_SUBTYPE_CONTEXT]
        self.assertEqual((2, suspected), (fact["schema_version"], fact["suspected"]))
        with self.assertRaises(ValueError):
            ActivationPaidCreatureCharacteristics.from_dict({**fact, "suspected": int(suspected)})
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))

    def test_actual_suspected_creature_still_draws_two_after_ability_loss_and_source_bounce(self):
        game = self.session(701600311)
        source = self.add(game.engine, NAME)
        person = self.add(game.engine, "Person of Interest", zone="hand")
        frog = self.add(game.engine, "Turn to Frog", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        private = self.add(game.engine, "Counterspell", seat="C", zone="hand", ref="coroner-private")
        for card in (source, person, frog):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 6, "R": 1, "U": 1, "B": 1})
        self.cast_for(game, "A", person, reserve={"C": 2, "U": 1, "B": 1})
        self.assertIsNone(self.resolve(game))
        body = game.state.cards[person.object_id]
        self.assertIsInstance(body.suspected_at, int)
        self.assertIn("menace", game.engine._combat_keywords(body))
        self.cast_for(game, "A", frog, [body.ref], reserve={"C": 2, "B": 1})
        self.assertIsNone(self.resolve(game))
        body = game.state.cards[person.object_id]
        self.assertIsInstance(body.suspected_at, int)
        self.assertIn("Frog", game.engine._effective_card_data(body)["type_line"])
        self.assertNotIn("menace", game.engine._combat_keywords(body))
        remaining_mana = game.state.players["A"].mana_pool
        self.assertEqual({"C": 2, "B": 1}, {color: amount for color, amount in remaining_mana.items() if amount})
        self.pay(game, source, body, True)
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        before = set(game.state.players["A"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        draws = set(game.state.players["A"].zones["hand"]) - before
        self.assertEqual(2, len(draws))
        for viewer in ("pilot:B", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            self.assertNotIn(private.ref, packet)
            for oid in draws:
                self.assertNotIn(game.state.cards[oid].ref, packet)
        self.replay(game, load=True)

    def test_actual_ordinary_menace_payment_selects_the_one_card_result(self):
        game = self.session(701600312)
        source = self.add(game.engine, NAME)
        menace = self.add(game.engine, "Alley Strangler")
        scenario.prepare_checkpoint(self, game, source, menace, mana={"C": 2, "B": 1})
        self.assertIsNone(menace.suspected_at)
        self.assertIn("menace", game.engine._combat_keywords(menace))
        self.pay(game, source, menace, False)
        before = len(game.state.players["A"].zones["hand"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game)

    def test_native_suspected_witness_kills_default_false_mutation(self):
        from quorune import activation_paid_characteristic_model

        with patch.object(activation_paid_characteristic_model, "resolve_activation_paid_creature_suspected",
                          return_value=False):
            with self.assertRaisesRegex(AssertionError, "2 != 1"):
                self.test_actual_suspected_creature_still_draws_two_after_ability_loss_and_source_bounce()

    def test_verified_withdrawal_keeps_other_paid_characteristic_programs(self):
        from capability_evidence_support import build_verified_capability_registry

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        next(row for row in raw["capabilities"] if row["id"] == CAPABILITY).update(
            status="blocked", blockers=["Paid suspected branch authority withdrawn"])
        registry = build_verified_capability_registry(raw)
        for name in (NAME, "Falkenrath Torturer", "Gr\u00edma Wormtongue", "Person of Interest"):
            result, _ = register_card(self.db, registry, name)
            self.assertEqual(name != NAME, result["strict_capability_ready"], result["blockers"])


IT_DOESNT_ADD_UP = "It Doesn't Add Up"
IT_DOESNT_ADD_UP_RECORD = {
    "oracle_id": "dcfc8c59-d032-414d-9da6-125ebcb1366c",
    "name": "It Doesn't Add Up",
    "mana_cost": "{3}{B}{B}",
    "mana_value": 5.0,
    "cmc": 5.0,
    "type_line": "Instant",
    "oracle_text": "Return target creature card from your graveyard to the battlefield. Suspect it. (It has menace and can't block.)",
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["B"],
    "color_identity": ["B"],
    "keywords": ["Suspect"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2024-02-09",
    "legalities": {
        "alchemy": "not_legal",
        "brawl": "legal",
        "commander": "legal",
        "competitivebrawl": "legal",
        "duel": "legal",
        "future": "not_legal",
        "gladiator": "legal",
        "historic": "legal",
        "legacy": "legal",
        "modern": "legal",
        "oathbreaker": "legal",
        "oldschool": "not_legal",
        "pauper": "not_legal",
        "paupercommander": "not_legal",
        "penny": "not_legal",
        "pioneer": "legal",
        "predh": "not_legal",
        "premodern": "not_legal",
        "standard": "legal",
        "standardbrawl": "legal",
        "timeless": "legal",
        "tlr": "not_legal",
        "vintage": "legal",
    },
    "faces": [],
}
IT_DOESNT_ADD_UP_RULINGS = [
    {
        "oracle_id": "dcfc8c59-d032-414d-9da6-125ebcb1366c",
        "published_at": "2024-02-02",
        "source": "wotc",
        "comment": "Being suspected isn't a copiable value. If a permanent becomes a copy of a suspected creature, it won't be suspected.",
    },
    {
        "oracle_id": "dcfc8c59-d032-414d-9da6-125ebcb1366c",
        "published_at": "2024-02-02",
        "source": "wotc",
        "comment": "If a creature is already suspected, suspecting it again won't have any effect.",
    },
    {
        "oracle_id": "dcfc8c59-d032-414d-9da6-125ebcb1366c",
        "published_at": "2024-02-02",
        "source": "wotc",
        "comment": "There's no limit to the number of creatures that can be suspected simultaneously. Suspecting a new creature doesn't cause other creatures to stop being suspected.",
    },
    {
        "oracle_id": "dcfc8c59-d032-414d-9da6-125ebcb1366c",
        "published_at": "2024-02-02",
        "source": "wotc",
        "comment": "When an effect suspects a creature, it becomes suspected. It gains menace and \"This creature can't block\" for as long as it's suspected. It stays suspected until it leaves the battlefield or another effect causes it to no longer be suspected.",
    },
    {
        "oracle_id": "dcfc8c59-d032-414d-9da6-125ebcb1366c",
        "published_at": "2024-02-02",
        "source": "wotc",
        "comment": "If a suspected creature loses all abilities, it will lose menace and \"This creature can't block\", but it won't stop being suspected.",
    },
]


class ReanimateAndSuspectTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((FIXTURES / "bound-effect-program-cards.json").read_bytes())
        base["cards"] = [row for row in base["cards"] if row["name"] == "Generic Bound Plains"]
        base["rulings"] = []
        basic = folder / "base.json"
        basic.write_text(json.dumps(base), encoding="utf-8")
        extra = folder / "it-doesnt-add-up.json"
        extra.write_text(
            json.dumps({
                "schema_version": 1,
                "source": "Pinned It Doesn't Add Up",
                "cards": [IT_DOESNT_ADD_UP_RECORD],
                "rulings": IT_DOESNT_ADD_UP_RULINGS,
            }),
            encoding="utf-8",
        )
        path = folder / "reanimate-and-suspect.sqlite3"
        build_fixture_database([basic, FIXTURES / "activation-paid-suspected-draw-cards.json", extra], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Reanimate and suspect", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_compiler_and_capability_closure_for_reanimate_and_suspect(self):
        from quorune.compiler.suspect_templates import suspect_effect_template
        from quorune.rules.suspect_shapes import suspect_node_capabilities
        from quorune.suspect_model import SUSPECT_CAPABILITY, SUSPECT_MECHANIC

        card = self.db.lookup(IT_DOESNT_ADD_UP, fuzzy=False)
        result, semantics = register_card(self.db, self.registry, IT_DOESNT_ADD_UP)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        program, = semantics.programs_for_oracle(card.oracle_id)
        self.assertIn("zone.reanimate.fixed_target", program.capability_dependencies)
        self.assertIn(SUSPECT_CAPABILITY, program.capability_dependencies)
        self.assertIn("target.revalidate_resolution", program.capability_dependencies)
        self.assertEqual(2, len(program.effects))
        self.assertEqual("reanimate", program.effects[0]["op"])
        self.assertEqual({"op": "suspect_permanent", "card": "$target.0"}, dict(program.effects[1]))
        # Negative grammar boundaries
        for bad in (
            "Return target creature card from your graveyard to the battlefield. Suspect it. Draw a card.",
            "Return target artifact card from your graveyard to the battlefield. Suspect it.",
            "Return up to one target creature card from your graveyard to the battlefield. Suspect it.",
            "Return target creature card from your graveyard to the battlefield. Suspect another creature.",
        ):
            with self.subTest(bad=bad):
                self.assertIsNone(suspect_effect_template(bad, source_is_permanent=False, source_attachment_relation=None))
        # Capability shape rejects mutated second effect / missing mechanic / non-creature schema
        reanimate_fx, suspect_fx = program.effects
        self.assertEqual((), suspect_node_capabilities(
            effects=(reanimate_fx, {**suspect_fx, "card": "$source.zone_object"}),
            target_schema=program.target_schema,
            mechanic_ids=("fixed-target-reanimation", SUSPECT_MECHANIC, "cr-115-targets"),
        ))
        self.assertEqual((), suspect_node_capabilities(
            effects=(reanimate_fx, suspect_fx),
            target_schema=program.target_schema,
            mechanic_ids=("fixed-target-reanimation", "cr-115-targets"),
        ))
        self.assertEqual((), suspect_node_capabilities(
            effects=(reanimate_fx, suspect_fx),
            target_schema={**program.target_schema, "types_any": ["artifact"]},
            mechanic_ids=("fixed-target-reanimation", SUSPECT_MECHANIC, "cr-115-targets"),
        ))

    def test_reanimate_and_suspect_runtime_positive_ability_loss_and_replay(self):
        game = self.session(701600401)
        spell = self.add(game.engine, IT_DOESNT_ADD_UP, zone="hand")
        corpse = self.add(game.engine, "Agency Coroner", zone="graveyard")
        frog = self.add(game.engine, "Turn to Frog", zone="hand")
        other = self.add(game.engine, "Person of Interest", zone="battlefield")
        self.assert_closed(game, spell)
        other.suspected_at = game.engine._next_zone_timestamp()
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "B": 2, "U": 1})
        before_reject = authoritative_state_hash(game.state)
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_action, = [row for row in actions if row["id"] == f"cast:{spell.ref}"]
        # Wrong seat and wrong target (battlefield object) must roll back identically.
        self.assertFalse(game.act("pilot:B", {"action_id": cast_action["id"], "targets": [corpse.ref], "pay": "auto"}).ok)
        self.assertFalse(game.act("pilot:A", {"action_id": cast_action["id"], "targets": [other.ref], "pay": "auto"}).ok)
        self.assertEqual(before_reject, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": cast_action["id"], "targets": [corpse.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[corpse.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertEqual("A", returned.controller)
        self.assertIsInstance(returned.suspected_at, int)
        self.assertIn("menace", game.engine._combat_keywords(returned))
        # Ruling: existing suspected creature remains suspected.
        self.assertIsInstance(game.state.cards[other.object_id].suspected_at, int)
        # Ruling: losing all abilities removes menace but keeps suspected designation.
        self.cast_for(game, "A", frog, [returned.ref], reserve={})
        self.assertIsNone(self.resolve(game))
        returned = game.state.cards[corpse.object_id]
        self.assertIsInstance(returned.suspected_at, int)
        self.assertNotIn("menace", game.engine._combat_keywords(returned))
        final_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(final_hash, authoritative_state_hash(replayed.state))

    def test_reanimate_and_suspect_fizzles_when_target_leaves_graveyard(self):
        game = self.session(701600402)
        spell = self.add(game.engine, IT_DOESNT_ADD_UP, zone="hand")
        corpse = self.add(game.engine, "Agency Coroner", zone="graveyard")
        self.assert_closed(game, spell)
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "B": 2})
        self.cast_for(game, "A", spell, [corpse.ref])
        # Simulate target leaving graveyard before resolution (e.g. exiled in response).
        game.engine.move_card(corpse.object_id, "exile", reason="test_exile")
        self.assertIsNone(self.resolve(game))
        after = game.state.cards[corpse.object_id]
        self.assertEqual("exile", after.zone)
        self.assertIsNone(after.suspected_at)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
