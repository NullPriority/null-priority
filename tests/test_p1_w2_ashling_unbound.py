"""Unit tests for P1-15 isolated typed helpers: Ashling, the Limitless and Unbound Flourishing."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from quorune.compiler.ashling_the_limitless import compile_ashling_the_limitless_faces
from quorune.compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan
from quorune.compiler.unbound_flourishing import compile_unbound_flourishing_faces
from quorune.errors import GameRuleError
from quorune.evoke import EVOKE_PAYMENT_FIELD, validate_evoke_payment_marker
from quorune.rules.ashling_the_limitless import (
    ASHLING_GRANT_LINE_WITH_REMINDER,
    ASHLING_NAME,
    ASHLING_TRIGGER_LINE,
    CAPABILITY_GRANT,
    CAPABILITY_TRIGGER,
    END_STEP_PAYMENT_COST_TEXT,
    GRANTED_EVOKE_OPTION_ID,
    GRANTED_EVOKE_REQUIREMENTS,
    GRANTED_EVOKE_SOURCE_FIELD,
    apply_ashling_end_step_sacrifice_or_pay,
    ashling_evoke_offer_options,
    build_ashling_token_copy_plan,
    is_ashling_granted_evoke_option,
    is_elemental_permanent_type,
    should_trigger_ashling_sacrifice,
    validate_ashling_granted_evoke_option,
)
from quorune.rules.unbound_flourishing import (
    CAPABILITY_COPY_X,
    CAPABILITY_DOUBLE_X,
    UNBOUND_COPY_LINE,
    UNBOUND_DOUBLE_LINE,
    UNBOUND_NAME,
    activation_cost_contains_x,
    apply_unbound_flourishing_copy_plan,
    apply_unbound_flourishing_double_x,
    doubled_x_value,
    mana_cost_contains_x,
    unbound_flourishing_activation_trigger_descriptors,
    unbound_flourishing_cast_trigger_descriptors,
    unbound_flourishing_spell_event_kind,
)
from quorune.semantic_choices.ashling_the_limitless import AshlingEndStepPaymentChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.unbound_flourishing import UnboundFlourishingRetargetChoiceHandler
from tests.engine_card_fixture_support import make_namespace_card


def _make_card(
    object_id: str,
    name: str,
    type_line: str,
    *,
    zone: str = "battlefield",
    controller: str = "p1",
    is_token: bool = False,
    phased_out: bool = False,
    mana_cost: str = "",
):
    return make_namespace_card(
        object_id,
        name=name,
        type_line=type_line,
        zone=zone,
        controller=controller,
        is_token=is_token,
        phased_out=phased_out,
        mana_cost=mana_cost,
    )


def _make_host(cards):
    card_map = {c.object_id: c for c in cards}

    def _effective_card_data(card):
        return {
            "name": card.name,
            "type_line": card.type_line,
            "mana_cost": card.mana_cost,
        }

    return SimpleNamespace(
        state=SimpleNamespace(cards=card_map),
        _effective_card_data=_effective_card_data,
    )


def _make_face(face_name: str, line0: str, line1: str) -> OracleFaceIR:
    oracle = f"{line0}\n{line1}"
    span0 = SourceSpan(0, len(line0), 0)
    span1 = SourceSpan(len(line0) + 1, len(oracle), 1)
    n0 = OracleNode(node_id="f1:n1", kind="raw", text=line0, span=span0, active_zone="battlefield", event=None, lowerable=False, exact=False)
    n1 = OracleNode(node_id="f1:n2", kind="raw", text=line1, span=span1, active_zone="battlefield", event=None, lowerable=False, exact=False)
    return OracleFaceIR(face_id="f1", face_name=face_name, oracle_text=oracle, nodes=(n0, n1), residuals=())


def _fake_registry(cap_ids):
    known = frozenset(cap_ids)

    def _closure(required, *, profile):
        missing = tuple(sorted(cid for cid in required if cid not in known))
        return SimpleNamespace(
            reachable=tuple(sorted(cid for cid in required if cid in known)),
            blockers=missing,
            profile=profile,
            fingerprint="fp:p1-15-test",
        )

    return SimpleNamespace(closure=_closure)


def _fake_continuation(effect):
    return SimpleNamespace(effect=effect)


class TestP1W2AshlingAndUnbound(unittest.TestCase):
    # --- Ashling, the Limitless ---

    def test_p1_w2_ashling_elemental_permanent_filter(self):
        host = _make_host([])
        self.assertTrue(is_elemental_permanent_type(host, "Creature — Elemental"))
        self.assertTrue(is_elemental_permanent_type(host, "Kindred Enchantment — Elemental"))
        self.assertTrue(is_elemental_permanent_type(host, "Artifact Creature — Elemental Construct"))
        self.assertFalse(is_elemental_permanent_type(host, "Kindred Instant — Elemental"))
        self.assertFalse(is_elemental_permanent_type(host, "Kindred Sorcery — Elemental"))
        self.assertFalse(is_elemental_permanent_type(host, "Creature — Goblin"))

    def test_p1_w2_ashling_evoke_offer_and_revalidation(self):
        from test_p1_w2_ashling_unbound_e2e import PINNED_DB, _make_session, _place_card
        from quorune.carddb import CardDatabase

        database = CardDatabase(PINNED_DB)
        self.addCleanup(database.close)
        host = _make_session(database, 15622).engine
        ashling = _place_card(host, database, ASHLING_NAME, seat="A", zone="battlefield", ref="ash1")

        opts = ashling_evoke_offer_options(
            host,
            "A",
            origin="hand",
            type_line="Creature — Elemental",
        )
        self.assertEqual(len(opts), 1)
        opt = opts[0]
        self.assertEqual(opt["id"], GRANTED_EVOKE_OPTION_ID)
        self.assertEqual(opt["requirements"], GRANTED_EVOKE_REQUIREMENTS)
        self.assertTrue(validate_evoke_payment_marker(opt[EVOKE_PAYMENT_FIELD]))
        self.assertTrue(is_ashling_granted_evoke_option(opt))
        self.assertTrue(
            validate_ashling_granted_evoke_option(
                host,
                "A",
                opt,
                origin="hand",
                type_line="Creature — Elemental",
            )
        )

        for mutation in ({"requirements": {"GENERIC": 4.0}},
                         {EVOKE_PAYMENT_FIELD: {**opt[EVOKE_PAYMENT_FIELD], "schema_version": 1}}):
            with self.subTest(mutation=mutation), self.assertRaises(GameRuleError):
                validate_ashling_granted_evoke_option(
                    host, "A", {**opt, **mutation}, origin="hand", type_line="Creature — Elemental",
                )

        # Casting from graveyard or non-elemental offers nothing.
        self.assertEqual(
            ashling_evoke_offer_options(host, "A", origin="graveyard", type_line="Creature — Elemental"),
            (),
        )
        self.assertEqual(
            ashling_evoke_offer_options(host, "A", origin="hand", type_line="Creature — Human"),
            (),
        )
        # Opponent does not receive Ashling's grant.
        self.assertEqual(
            ashling_evoke_offer_options(host, "B", origin="hand", type_line="Creature — Elemental"),
            (),
        )

        # Removing Ashling invalidates the stale granted evoke option.
        host.move_card(ashling.object_id, "graveyard")
        with self.assertRaises(GameRuleError):
            validate_ashling_granted_evoke_option(
                host,
                "A",
                opt,
                origin="hand",
                type_line="Creature — Elemental",
            )

    def test_p1_w2_ashling_sacrifice_trigger_and_delayed_payment(self):
        ashling = _make_card("ash1", ASHLING_NAME, "Legendary Creature — Elemental Sorcerer")
        elem = _make_card("el1", "Mulldrifter", "Creature — Elemental", zone="graveyard")
        token_elem = _make_card("el2", "Flamekin Token", "Creature — Elemental", is_token=True)
        goblin = _make_card("g1", "Goblin Guide", "Creature — Goblin")
        host = _make_host([ashling, elem, token_elem, goblin])

        self.assertTrue(
            should_trigger_ashling_sacrifice(
                host,
                source_card=ashling,
                sacrificed_card=elem,
                sacrificed_controller="p1",
                cause="sacrifice",
            )
        )
        self.assertFalse(
            should_trigger_ashling_sacrifice(
                host,
                source_card=ashling,
                sacrificed_card=token_elem,
                sacrificed_controller="p1",
                cause="sacrifice",
            )
        )
        self.assertFalse(
            should_trigger_ashling_sacrifice(
                host,
                source_card=ashling,
                sacrificed_card=goblin,
                sacrificed_controller="p1",
                cause="sacrifice",
            )
        )
        self.assertFalse(
            should_trigger_ashling_sacrifice(
                host,
                source_card=ashling,
                sacrificed_card=elem,
                sacrificed_controller="p2",
                cause="sacrifice",
            )
        )
        self.assertFalse(
            should_trigger_ashling_sacrifice(
                host,
                source_card=ashling,
                sacrificed_card=elem,
                sacrificed_controller="p1",
                cause="destroy",
            )
        )

        plan = build_ashling_token_copy_plan(host, source_card=ashling, sacrificed_card=elem)
        self.assertTrue(plan.gains_haste_until_eot)
        self.assertEqual(plan.delayed_end_step_sacrifice_unless_cost, END_STEP_PAYMENT_COST_TEXT)
        self.assertEqual(plan.copied_name, "Mulldrifter")

        # Paying WUBRG keeps the token; insufficient mana fails closed.
        self.assertEqual(
            apply_ashling_end_step_sacrifice_or_pay(
                token_card=token_elem,
                accept_pay=True,
                mana_paid={"W": 1, "U": 1, "B": 1, "R": 1, "G": 1},
            ),
            "kept",
        )
        with self.assertRaises(GameRuleError):
            apply_ashling_end_step_sacrifice_or_pay(
                token_card=token_elem,
                accept_pay=True,
                mana_paid={"W": 1, "U": 1, "B": 1, "R": 1},
            )

        sacrificed = []
        self.assertEqual(
            apply_ashling_end_step_sacrifice_or_pay(
                token_card=token_elem,
                accept_pay=False,
                sacrifice_fn=sacrificed.append,
            ),
            "sacrificed",
        )
        self.assertEqual(sacrificed, [token_elem])

    def test_p1_w2_ashling_end_step_choice_handler(self):
        handler = AshlingEndStepPaymentChoiceHandler()
        ctx = SimpleNamespace(actor="p1")
        prep = handler.prepare({"player": "p1", "token_ref": "ref:tok1", "token_name": "Mulldrifter"}, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsNone(prep.auto_continue)

        done_pay = handler.complete(_fake_continuation(prep.continuation_effect), {"decision": "pay"}, None)
        self.assertTrue(done_pay.prepend_effects[0]["accept_pay"])
        done_sac = handler.complete(_fake_continuation(prep.continuation_effect), {"decision": "sacrifice"}, None)
        self.assertFalse(done_sac.prepend_effects[0]["accept_pay"])

        with self.assertRaises(SemanticChoiceError):
            handler.complete(_fake_continuation(prep.continuation_effect), {"decision": "invalid"}, None)

    def test_ashling_grant_needs_a_current_source_ability(self):
        from test_p1_w2_ashling_unbound_e2e import PINNED_DB, _make_session, _place_card
        from quorune.carddb import CardDatabase

        with CardDatabase(PINNED_DB) as db:
            engine = _make_session(db, 15623, extra_cards=("Dress Down",)).engine
            _place_card(engine, db, ASHLING_NAME, seat="A", zone="battlefield", ref="phased", phased_out=True)
            query = {"origin": "hand", "type_line": "Creature — Elemental"}
            self.assertFalse(ashling_evoke_offer_options(engine, "A", **query))
            _place_card(engine, db, ASHLING_NAME, seat="A", zone="battlefield", ref="active")
            option, = ashling_evoke_offer_options(engine, "A", **query)
            self.assertEqual("active", option[GRANTED_EVOKE_SOURCE_FIELD])
            _place_card(engine, db, "Dress Down", seat="B", zone="battlefield", ref="loss")
            self.assertFalse(ashling_evoke_offer_options(engine, "A", **query))
            with self.assertRaises(GameRuleError):
                validate_ashling_granted_evoke_option(engine, "A", option, **query)

    def test_granted_evoke_pays_modified_cost_without_changing_mana_value(self):
        from test_p1_w2_ashling_unbound_e2e import PINNED_DB, _make_session, _place_card
        from quorune.carddb import CardDatabase

        with CardDatabase(PINNED_DB) as db:
            session = _make_session(db, 166221, seats="ABCD", extra_cards=("Lodestone Golem",))
            engine = session.engine
            _place_card(engine, db, ASHLING_NAME, seat="A", zone="battlefield", ref="ASH-GRANT")
            _place_card(engine, db, "Lodestone Golem", seat="B", zone="battlefield", ref="TAX")
            card = _place_card(engine, db, "Flamekin Harbinger", seat="A", zone="hand", ref="FIRE")
            engine.state.players["A"].mana_pool.update({"C": 5})
            engine.state.priority_player = None
            engine.state.priority_passes = []
            engine._grant_priority("A")
            engine.pump()
            result = session.act("pilot:A", {
                "a": "cast", "card": card.ref, "cost_option": GRANTED_EVOKE_OPTION_ID, "pay": "auto",
            })
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("stack", card.zone)
            self.assertEqual(5, engine.state.stack[-1].context["mana_spent_total"])
            self.assertEqual(1, engine._effective_card_data(card)["mana_value"])

    def test_grant_descriptor_rejects_malformed_payment_and_withdrawn_capability(self):
        from quorune.semantic_runtime.battlefield_evoke_grants import BattlefieldEvokeGrantHandler
        from quorune.semantic_runtime.context import SemanticNodeError

        handler = BattlefieldEvokeGrantHandler()
        descriptor = handler.descriptor()
        self.assertEqual(4, handler.validate(descriptor).generic_mana)
        for changes in ({"origin": "graveyard"}, {"permanent_only": 1}, {"schema_version": True},
                        {"requirements": {"GENERIC": 4.0}}, {"subtype_filter": "elf"}):
            with self.subTest(changes=changes), self.assertRaises(SemanticNodeError):
                handler.validate({**descriptor, "grant": {**descriptor["grant"], **changes}})
        with self.assertRaises(SemanticNodeError):
            handler.validate({**descriptor, "requires_complete_card_program": False})
        for dependency in handler.capability_dependencies:
            registry = _fake_registry(set(handler.capability_dependencies) - {dependency})
            face = _make_face(ASHLING_NAME, ASHLING_GRANT_LINE_WITH_REMINDER, ASHLING_TRIGGER_LINE)
            denied, = compile_ashling_the_limitless_faces(
                (face,), material_line_for=lambda s: s, capability_registry=registry,
                capability_profile="commander_review",
            )
            self.assertFalse(denied.nodes[0].exact)
            self.assertTrue(denied.nodes[0].residual_ids)

    def test_p1_w2_ashling_compiler_face_lowering(self):
        face = _make_face(ASHLING_NAME, ASHLING_GRANT_LINE_WITH_REMINDER, ASHLING_TRIGGER_LINE)
        reg = _fake_registry([
            CAPABILITY_GRANT,
            CAPABILITY_TRIGGER,
            "casting.evoke.fixed_mana",
            "token.creation.fixed_copy",
            "trigger.event.normalized_zone_change",
            "trigger.placement.apnap",
            "effect.choice.optional_fixed",
        ])
        out = compile_ashling_the_limitless_faces(
            (face,),
            material_line_for=lambda s: s,
            capability_registry=reg,
            capability_profile="traditional",
        )
        self.assertEqual(len(out), 1)
        compiled = out[0]
        self.assertEqual(compiled.nodes[0].template_id, "ashling-the-limitless-evoke-grant-v1")
        self.assertEqual(compiled.nodes[1].template_id, "ashling-the-limitless-sacrifice-copy-v1")
        self.assertTrue(all(n.lowerable for n in compiled.nodes))

    # --- Unbound Flourishing ---

    def test_p1_w2_unbound_x_cost_classification(self):
        host = _make_host([])
        self.assertTrue(mana_cost_contains_x("{X}{G}{G}"))
        self.assertTrue(mana_cost_contains_x("{x}{r}"))
        self.assertFalse(mana_cost_contains_x("{2}{G}"))

        self.assertEqual(
            unbound_flourishing_spell_event_kind(host, type_line="Creature — Hydra", mana_cost="{X}{G}"),
            "double_x",
        )
        self.assertEqual(
            unbound_flourishing_spell_event_kind(host, type_line="Artifact", mana_cost="{X}{X}"),
            "double_x",
        )
        self.assertEqual(
            unbound_flourishing_spell_event_kind(host, type_line="Sorcery", mana_cost="{X}{R}"),
            "copy_spell",
        )
        self.assertEqual(
            unbound_flourishing_spell_event_kind(host, type_line="Instant", mana_cost="{X}{U}"),
            "copy_spell",
        )
        self.assertIsNone(
            unbound_flourishing_spell_event_kind(host, type_line="Creature — Bear", mana_cost="{1}{G}")
        )
        self.assertTrue(activation_cost_contains_x({"cost_text": "{X}{G}, {T}"}))
        self.assertTrue(activation_cost_contains_x(SimpleNamespace(cost_text="{X}, Sacrifice this artifact")))
        self.assertFalse(activation_cost_contains_x({"cost_text": "{2}, {T}"}))

    def test_p1_w2_unbound_double_x_and_stacking(self):
        self.assertEqual(doubled_x_value(3, copies=1), 6)
        self.assertEqual(doubled_x_value(3, copies=2), 12)
        self.assertEqual(doubled_x_value(0, copies=2), 0)
        spell = SimpleNamespace(x_value=4)
        self.assertEqual(apply_unbound_flourishing_double_x(spell, copies=1), 8)
        self.assertEqual(spell.x_value, 8)
        with self.assertRaises(GameRuleError):
            doubled_x_value(-1)

    def test_p1_w2_unbound_cast_and_activation_descriptors(self):
        uf = _make_card("uf1", UNBOUND_NAME, "Enchantment")
        hydra = _make_card("h1", "Hydroid Krasis", "Creature — Jellyfish Hydra Beast", zone="stack", mana_cost="{X}{G}{U}")
        blaze = _make_card("b1", "Blaze", "Sorcery", zone="stack", mana_cost="{X}{R}")
        host = _make_host([uf, hydra, blaze])

        hydra_item = SimpleNamespace(item_id="si1", controller="p1", x_value=3, targets=())
        descs = unbound_flourishing_cast_trigger_descriptors(host, spell=hydra_item, card=hydra)
        self.assertEqual(len(descs), 1)
        self.assertEqual(descs[0]["factor"], 2)
        self.assertEqual(descs[0]["x_value"], 3)

        blaze_item = SimpleNamespace(item_id="si2", controller="p1", x_value=5, targets=("ref:p2",))
        copy_descs = unbound_flourishing_cast_trigger_descriptors(host, spell=blaze_item, card=blaze)
        self.assertEqual(len(copy_descs), 1)
        self.assertEqual(copy_descs[0]["copied_kind"], "spell")
        self.assertEqual(copy_descs[0]["existing_targets"], ["ref:p2"])

        resolved_copy = apply_unbound_flourishing_copy_plan(copy_descs[0], new_targets=("ref:c1",))
        self.assertTrue(resolved_copy["is_copy"])
        self.assertTrue(resolved_copy["retargeted"])
        self.assertEqual(resolved_copy["targets"], ["ref:c1"])

        act_item = SimpleNamespace(item_id="ai1", controller="p1", x_value=2, targets=("ref:c2",))
        act_descs = unbound_flourishing_activation_trigger_descriptors(
            host,
            item=act_item,
            ability={"cost_text": "{X}{R}, {T}"},
        )
        self.assertEqual(len(act_descs), 1)
        self.assertEqual(act_descs[0]["copied_kind"], "activated_ability")
        self.assertEqual(
            unbound_flourishing_activation_trigger_descriptors(
                host,
                item=act_item,
                ability={"cost_text": "{2}, {T}"},
            ),
            [],
        )

    def test_p1_w2_unbound_retarget_choice_handler(self):
        handler = UnboundFlourishingRetargetChoiceHandler()
        ctx = SimpleNamespace(actor="p1")
        prep = handler.prepare(
            {
                "player": "p1",
                "copied_item_id": "si2",
                "copied_kind": "spell",
                "x_value": 5,
                "existing_targets": ("ref:p2",),
            },
            ctx,
        )
        self.assertIsNotNone(prep.request)
        kept = handler.complete(_fake_continuation(prep.continuation_effect), {"decision": "keep_targets"}, None)
        self.assertFalse(kept.prepend_effects[0]["retarget"])
        retargeted = handler.complete(_fake_continuation(prep.continuation_effect), {"decision": "choose_new_targets"}, None)
        self.assertTrue(retargeted.prepend_effects[0]["retarget"])
        with self.assertRaises(SemanticChoiceError):
            handler.complete(_fake_continuation(prep.continuation_effect), {"decision": "bad"}, None)

    def test_p1_w2_unbound_compiler_face_lowering(self):
        face = _make_face(UNBOUND_NAME, UNBOUND_DOUBLE_LINE, UNBOUND_COPY_LINE)
        reg = _fake_registry([
            CAPABILITY_DOUBLE_X,
            CAPABILITY_COPY_X,
            "trigger.placement.apnap",
            "effect.choice.optional_fixed",
            "stack.copy_spell_or_ability",
        ])
        out = compile_unbound_flourishing_faces(
            (face,),
            material_line_for=lambda s: s,
            capability_registry=reg,
            capability_profile="traditional",
        )
        self.assertEqual(len(out), 1)
        compiled = out[0]
        self.assertEqual(compiled.nodes[0].template_id, "unbound-flourishing-double-x-v1")
        self.assertEqual(compiled.nodes[1].template_id, "unbound-flourishing-copy-x-v1")
        self.assertTrue(all(n.lowerable for n in compiled.nodes))


if __name__ == "__main__":
    unittest.main()
