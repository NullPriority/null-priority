"""Focused conformance tests for B9-w4 rules (CR 113.x, CR 401.x, CR 406.3)."""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from quorune.abilities import ActivatedAbility, _ability_zones, activation_origin_allowed
from quorune.ability_fragment_primitives import AbilityFragmentError
from quorune.compiler.program_composition import (
    _resolution_destination,
    _validated_group_identity,
    generated_node_groups,
)
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.discard_effect_origin import (
    OPPONENT_SOURCE_DISCARD_EVENT,
    PUBLIC_DISCARD_DESTINATION_SCOPE,
    event_source_zone,
)
from quorune.granted_activation_model import (
    GRANTING_ATTACHMENT_PAYMENT_FIELD,
    GRANTOR_REDIRECTION_VERSION,
    GrantedActivatedAbilitySpec,
    GrantingAttachmentPayment,
    GrantingAttachmentPaymentKind,
)
from quorune.library_order_model import (
    BattlefieldBottomOrder,
    DepartedLibraryArrivalOrder,
    LibraryArrivalOrder,
)
from quorune.model import CardInstance
from quorune.semantic_runtime.action_permissions import (
    LibraryTopVisibility,
    finish_special_action_visibility,
    hold_library_tops,
    library_top_held,
    library_top_visibility,
)
from quorune.trigger_discovery import semantic_event_matches
from quorune.zone_arrival_order import commit_zone_arrival_order
from quorune.zone_object_state import (
    _LIBRARY_EXILE_STAY,
    face_down_exile_viewers,
    mark_library_card_exiled_face_down,
)
from quorune.zone_transitions import ZoneTransitionOwner


def _make_card(
    object_id: str,
    *,
    owner: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
    zone_change_counter: int = 0,
    zone_timestamp: int = 1,
    face_down: bool = False,
    known_to: list[str] | None = None,
    revealed_to: list[str] | None = None,
    annotations: dict | None = None,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=f"oracle-{object_id}",
        printed_name=f"Card {object_id}",
        owner=owner,
        controller=owner if controller is None else controller,
        zone=zone,
        object_kind="card",
        zone_change_counter=zone_change_counter,
        zone_timestamp=zone_timestamp,
        face_down=face_down,
        known_to=list(known_to or []),
        revealed_to=list(revealed_to or []),
        annotations=dict(annotations or {}),
    )


def _make_node(
    kind: str,
    *,
    ability_id: str | None = None,
    effects: tuple = ({"op": "draw", "count": 1},),
    lowerable: bool = True,
    handlers: tuple = (),
    target_schema=None,
    runtime_coverage: tuple[str, ...] = (),
    template_id: str = "test.template",
    active_zone: str = "stack",
    event: str = "resolve",
    cost=None,
    event_condition=None,
):
    return SimpleNamespace(
        kind=kind,
        ability_id=ability_id,
        effects=effects,
        lowerable=lowerable,
        handlers=handlers,
        target_schema=target_schema,
        runtime_coverage=runtime_coverage,
        template_id=template_id,
        active_zone=active_zone,
        event=event,
        cost=cost,
        event_condition=event_condition,
    )


def _make_trigger_program(event: str, *, active_zone: str, self_event: bool = False):
    sub = SimpleNamespace(event=event, self_event=self_event, condition=None)
    return SimpleNamespace(
        event=event,
        active_zone=active_zone,
        event_subscriptions=(sub,),
        event_condition=None,
        provenance={},
        coverage=(),
        capability_dependencies=(),
        target_schema=None,
        ability_id=f"trig:{event}:{active_zone}",
        conditions=(),
    )


class B9w4RulesTests(unittest.TestCase):
    def test_b9w4_113_3a_spell_ability_vs_nonspell_classification_and_resolution(self):
        # CR 113.3a: Instant/sorcery text is a spell ability unless it is an
        # activated, triggered, or qualifying static ability.
        spell_1 = _make_node("spell_ability", ability_id="spell:bolt")
        spell_2 = _make_node("spell_ability", ability_id="spell:bolt")
        activated = _make_node("activated_ability", ability_id="act:cycle")
        triggered = _make_node("triggered_ability", ability_id="trig:cast")
        static = _make_node("static_ability", ability_id="stat:cost")
        face = SimpleNamespace(nodes=(spell_1, activated, spell_2, triggered, static))

        # Positive: spell_ability nodes with the same ability_id compose into
        # one physical spell ability, while activated/triggered/static stay separate.
        groups = generated_node_groups(face, ability_id_for=lambda n: n.ability_id)
        self.assertEqual(len(groups), 4)
        self.assertEqual(groups[0], (spell_1, spell_2))
        self.assertEqual(groups[1], (activated,))
        self.assertEqual(groups[2], (triggered,))
        self.assertEqual(groups[3], (static,))

        # Positive: spell_ability resolves to graveyard; non-spell abilities do not.
        self.assertEqual(_resolution_destination(spell_1, ()), "graveyard")
        self.assertIsNone(_resolution_destination(activated, ()))
        self.assertIsNone(_resolution_destination(triggered, ()))
        self.assertIsNone(_resolution_destination(static, ()))

        # Interaction: valid composed spell_ability group passes identity check.
        identity = _validated_group_identity(
            (spell_1, spell_2),
            trust_level="trusted",
            ability_id_for=lambda n: n.ability_id,
            is_static_declaration=lambda n: n.kind == "static_ability",
            is_independently_exact=lambda n: True,
        )
        self.assertIsNotNone(identity)
        self.assertTrue(identity[1])  # composed_spell flag is True

        # Negative: mixing a non-spell ability (activated/triggered/static) into a
        # composed spell group is rejected.
        for non_spell in (activated, triggered, static):
            self.assertIsNone(
                _validated_group_identity(
                    (spell_1, non_spell),
                    trust_level="trusted",
                    ability_id_for=lambda n: n.ability_id,
                    is_static_declaration=lambda n: n.kind == "static_ability",
                    is_independently_exact=lambda n: True,
                )
            )

    def test_b9w4_113_6c_negative_zone_exclusion_harness(self):
        # CR 113.6c: An ability that states which zones it doesn't function in
        # functions everywhere except those specified zones, including outside
        # the game and before the game begins.
        all_zones = (
            "battlefield",
            "hand",
            "graveyard",
            "library",
            "exile",
            "stack",
            "command",
            "ante",
            "outside_game",
            "pregame",
        )

        # Positive: single exclusion removes only that zone, keeping outside_game & pregame.
        zones = _ability_zones(
            line="This ability doesn't function in your graveyard.",
            cost_text="{0}",
            keyword_prefix=None,
            keywords=(),
            discard_source=False,
        )
        self.assertEqual(zones, tuple(z for z in all_zones if z != "graveyard"))
        self.assertIn("outside_game", zones)
        self.assertIn("pregame", zones)
        self.assertNotIn("graveyard", zones)

        # Positive: "functions everywhere except ..." normalizes identically.
        except_zones = _ability_zones(
            line="This ability functions everywhere except the battlefield and hand.",
            cost_text="{0}",
            keyword_prefix=None,
            keywords=(),
            discard_source=False,
        )
        self.assertNotIn("battlefield", except_zones)
        self.assertNotIn("hand", except_zones)
        self.assertIn("outside_game", except_zones)
        self.assertIn("pregame", except_zones)

        # Interaction: combining positive zone-only and negative exclusion intersects
        # cumulatively; quoted text does not leak onto the outer ability.
        combined = _ability_zones(
            line=(
                'This ability functions only in hand or graveyard. '
                'This ability doesn\'t function in graveyard. '
                'Other cards gain "This ability doesn\'t function in hand."'
            ),
            cost_text="{0}",
            keyword_prefix=None,
            keywords=(),
            discard_source=False,
        )
        self.assertEqual(combined, ("hand",))

        # Negative: excluding every allowed zone fails closed.
        with self.assertRaises(ValueError):
            _ability_zones(
                line=(
                    "This ability functions only in hand. "
                    "This ability doesn't function in hand."
                ),
                cost_text="{0}",
                keyword_prefix=None,
                keywords=(),
                discard_source=False,
            )

        # Negative: activation_origin_allowed rejects excluded zones and cannot
        # widen beyond printed ability.zones.
        restricted = ActivatedAbility(
            ability_id="a1",
            line_index=0,
            oracle_line="{0}: Draw a card. This ability doesn't function in your graveyard.",
            cost_text="{0}",
            effect_text="Draw a card.",
            zones=("battlefield", "hand", "graveyard"),
            mana={},
        )
        self.assertTrue(activation_origin_allowed(restricted, "hand"))
        self.assertFalse(activation_origin_allowed(restricted, "graveyard"))
        self.assertFalse(activation_origin_allowed(restricted, "exile"))

    def test_b9w4_113_6k_off_battlefield_trigger_condition_matrix(self):
        # CR 113.6k: A trigger condition that can't trigger from the battlefield
        # functions in all zones it can trigger from; other trigger conditions of
        # the same object may function in different zones.
        host = SimpleNamespace(
            state=SimpleNamespace(step="main1"),
            active_seats=("A", "B"),
            _source_controller=lambda card, zone=None: card.controller,
        )
        card_bf = _make_card("C1", zone="battlefield")
        card_exile = _make_card("C1", zone="exile")
        card_gy = _make_card("C1", zone="graveyard")

        etb_trig = _make_trigger_program("permanent.enter", active_zone="battlefield", self_event=True)
        exile_trig = _make_trigger_program("creature.died", active_zone="exile")
        discard_trig = _make_trigger_program(
            OPPONENT_SOURCE_DISCARD_EVENT,
            active_zone=PUBLIC_DISCARD_DESTINATION_SCOPE,
        )

        # Positive: off-battlefield exile trigger matches from exile.
        self.assertTrue(semantic_event_matches(host, exile_trig, card_exile, "creature.died", {}))
        # Negative: off-battlefield exile trigger does NOT match from battlefield or graveyard.
        self.assertFalse(semantic_event_matches(host, exile_trig, card_bf, "creature.died", {}))
        self.assertFalse(semantic_event_matches(host, exile_trig, card_gy, "creature.died", {}))

        # Interaction: sibling battlefield trigger condition functions on battlefield
        # and NOT from exile, matching CR 113.6k's Absolver Thrull split.
        self.assertTrue(semantic_event_matches(host, etb_trig, card_bf, "permanent.enter", {}))
        self.assertFalse(semantic_event_matches(host, etb_trig, card_exile, "permanent.enter", {}))

        # Positive + Interaction: opponent-source discard event routes through
        # PUBLIC_DISCARD_DESTINATION_SCOPE regardless of concrete destination zone.
        self.assertEqual(event_source_zone(OPPONENT_SOURCE_DISCARD_EVENT, "exile"), PUBLIC_DISCARD_DESTINATION_SCOPE)
        self.assertEqual(event_source_zone(OPPONENT_SOURCE_DISCARD_EVENT, "graveyard"), PUBLIC_DISCARD_DESTINATION_SCOPE)
        self.assertTrue(
            semantic_event_matches(host, discard_trig, card_gy, OPPONENT_SOURCE_DISCARD_EVENT, {})
        )
        self.assertTrue(
            semantic_event_matches(host, discard_trig, card_exile, OPPONENT_SOURCE_DISCARD_EVENT, {})
        )
        # Negative: a normal event keeps its concrete source zone.
        self.assertEqual(event_source_zone("creature.died", "battlefield"), "battlefield")
        self.assertFalse(
            semantic_event_matches(host, discard_trig, card_gy, "creature.died", {})
        )

    def test_b9w4_113_10a_granted_activation_instructions_are_part_of_ability(self):
        # CR 113.10a: An effect that adds an activated ability may include
        # activation instructions; these become part of the added ability.
        # Positive: sorcery_speed attaches and round-trips on the granted ability.
        spec_sorcery = GrantedActivatedAbilitySpec(
            schema_version=2,
            ability_id="grant:draw",
            semantic_key="sem:draw",
            cost_text="{1}, {T}",
            effect_text="Draw a card. Activate only as a sorcery.",
            mana=(("GENERIC", 1),),
            tap_source=True,
            sorcery_speed=True,
        )
        encoded = spec_sorcery.to_dict()
        self.assertTrue(encoded["sorcery_speed"])
        self.assertEqual(GrantedActivatedAbilitySpec.from_dict(encoded), spec_sorcery)

        # Positive: mana_spend_restriction attaches to a fixed mana output grant.
        spec_mana = GrantedActivatedAbilitySpec(
            schema_version=2,
            ability_id="grant:mana",
            semantic_key="sem:mana",
            cost_text="{T}",
            effect_text="Add {C}. Spend this mana only to cast artifact spells.",
            tap_source=True,
            mana_ability=True,
            fixed_mana_outputs=((("C", 1),),),
            mana_spend_restriction="nonartifact_spell_prohibited",
        )
        encoded_mana = spec_mana.to_dict()
        self.assertEqual(encoded_mana["mana_spend_restriction"], "nonartifact_spell_prohibited")
        self.assertEqual(GrantedActivatedAbilitySpec.from_dict(encoded_mana), spec_mana)

        # Interaction: grantor-only activation instruction (schema GRANTOR_REDIRECTION_VERSION)
        # binds the permitted activator onto the granted ability itself.
        grantor_spec = GrantedActivatedAbilitySpec(
            schema_version=GRANTOR_REDIRECTION_VERSION,
            ability_id="ability:granted:redir",
            semantic_key="sem:ability:granted:redir",
            cost_text="{0}",
            effect_text="Redirect damage.",
            activation_grantor="player:A",
        )
        self.assertEqual(
            GrantedActivatedAbilitySpec.from_dict(grantor_spec.to_dict()).activation_grantor,
            "player:A",
        )

        # Interaction: granting-attachment payment instruction (v5) binds the exact
        # attachment incarnation onto the granted ability.
        attach_payment = GrantingAttachmentPayment(
            GrantingAttachmentPaymentKind.SACRIFICE,
            ContinuousObjectIdentity("E1", "log-E1"),
        )
        v5 = GrantedActivatedAbilitySpec(
            schema_version=5,
            ability_id="grant:eq",
            semantic_key="sem:eq",
            cost_text="{T}, Sacrifice ~",
            effect_text="Deal 2 damage.",
            tap_source=True,
            granting_attachment_payment=attach_payment,
        )
        self.assertEqual(
            v5.to_dict()[GRANTING_ATTACHMENT_PAYMENT_FIELD]["granting_object"],
            {"object_id": "E1", "logical_object_id": "log-E1"},
        )

        # Negative: attaching v5 payment instruction to v1 or with sorcery_speed fails closed.
        with self.assertRaises(AbilityFragmentError):
            GrantedActivatedAbilitySpec(
                schema_version=1,
                ability_id="bad:1",
                semantic_key="sem:bad",
                cost_text="{T}",
                effect_text="Deal 1 damage.",
                tap_source=True,
                granting_attachment_payment=attach_payment,
            )
        with self.assertRaises(AbilityFragmentError):
            GrantedActivatedAbilitySpec(
                schema_version=5,
                ability_id="bad:2",
                semantic_key="sem:bad",
                cost_text="{T}",
                effect_text="Deal 1 damage.",
                tap_source=True,
                sorcery_speed=True,
                granting_attachment_payment=attach_payment,
            )

    def test_b9w4_401_4_simultaneous_library_insertion_owner_order(self):
        # CR 401.4: Two or more cards put in a specific position in a library
        # simultaneously are arranged by their owner without revealing the order.
        # Positive: single-owner LibraryArrivalOrder round-trips with distinct members.
        single = LibraryArrivalOrder(chooser="A", position="top", members=("C1", "C2"))
        self.assertEqual(LibraryArrivalOrder.from_dict(single.to_dict()), single)

        # Positive: DepartedLibraryArrivalOrder supports top, bottom, and Nth positions 2..5.
        nth = DepartedLibraryArrivalOrder(chooser="A", position=3, members=("C1", "C2"))
        self.assertEqual(DepartedLibraryArrivalOrder.from_dict(nth.to_dict()), nth)

        # Interaction: BattlefieldBottomOrder dispatches a separate private bottom order
        # per owner in a multiplayer simultaneous move.
        c_a1 = _make_card("A1", owner="A", zone="library")
        c_a2 = _make_card("A2", owner="A", zone="library")
        c_b1 = _make_card("B1", owner="B", zone="library")
        state = SimpleNamespace(
            players={
                "A": SimpleNamespace(zones={"library": ["A0", "A1", "A2"]}),
                "B": SimpleNamespace(zones={"library": ["B0", "B1"]}),
            }
        )
        recorded: list[tuple[str, tuple[str, ...], list[str]]] = []

        def fake_commit_library(lib, order, cards):
            recorded.append((order.chooser, order.members, [c.object_id for c in cards]))

        bb = BattlefieldBottomOrder(chooser="A", position="bottom", members=("A2", "A1", "B1"))
        commit_zone_arrival_order(
            state,
            [(c_a1, None), (c_a2, None), (c_b1, None)],
            bb,
            "A",
            None,
            commit_library=fake_commit_library,
        )
        self.assertEqual([r[0] for r in recorded], ["A", "B"])
        self.assertEqual([r[2] for r in recorded], [["A1", "A2"], ["B1"]])

        # Negative: duplicate members, empty members, or invalid position fail closed.
        with self.assertRaises(ValueError):
            LibraryArrivalOrder(chooser="A", position="top", members=("C1", "C1"))
        with self.assertRaises(ValueError):
            LibraryArrivalOrder(chooser="A", position="top", members=())
        with self.assertRaises(ValueError):
            BattlefieldBottomOrder(chooser="A", position="top", members=("C1", "C2"))
        with self.assertRaises(ValueError):
            DepartedLibraryArrivalOrder(chooser="A", position=6, members=("C1", "C2"))

    def test_b9w4_401_5_top_card_visibility_freeze_during_actions(self):
        # CR 401.5: A newly exposed top card is neither revealed nor lookable
        # while a spell is being cast, ability activated, or special action taken.
        c1 = _make_card("C1", owner="A", zone="library")
        c2 = _make_card("C2", owner="A", zone="library")
        state = SimpleNamespace(
            game_id="g-401-5",
            players={"A": SimpleNamespace(zones={"library": ["C1", "C2"]})},
            cards={"C1": c1, "C2": c2},
        )
        host = SimpleNamespace(state=state)

        # Positive: before any hold, library_top_held is False.
        self.assertFalse(library_top_held(state, "A"))

        with hold_library_tops(state):
            # Unchanged top card is NOT held.
            self.assertFalse(library_top_held(state, "A"))
            # Top changes mid-action (e.g. C2 leaves top, exposing C1).
            state.players["A"].zones["library"].pop()
            self.assertTrue(library_top_held(state, "A"))
            # Negative: library_top_visibility returns None while held.
            self.assertIsNone(library_top_visibility(host, "A", "A"))
            self.assertIsNone(library_top_visibility(host, "A", "B"))
            # Interaction: nested hold does not release the outer freeze early.
            with hold_library_tops(state):
                self.assertTrue(library_top_held(state, "A"))
            self.assertTrue(library_top_held(state, "A"))

        # After exiting the enclosing action, visibility resumes.
        self.assertFalse(library_top_held(state, "A"))

        # Interaction: finish_special_action_visibility releases an active hold.
        state.players["A"].zones["library"].append("C2")
        with hold_library_tops(state):
            state.players["A"].zones["library"].pop()
            self.assertTrue(library_top_held(state, "A"))
            finish_special_action_visibility(state)
            self.assertFalse(library_top_held(state, "A"))

    def test_b9w4_401_6_interrupted_revealed_top_card_becomes_new_object(self):
        # CR 401.6: If a continuously revealed top card stops being revealed for
        # any length of time before being revealed again, it becomes a new object.
        top = _make_card(
            "T1",
            owner="A",
            zone="library",
            zone_change_counter=1,
            known_to=["A", "B"],
            revealed_to=["B"],
        )
        other = _make_card("T2", owner="A", zone="library")
        state = SimpleNamespace(
            players={"A": SimpleNamespace(zones={"library": ["T2", "T1"]})},
            cards={"T1": top, "T2": other},
        )
        engine = ZoneTransitionOwner.__new__(ZoneTransitionOwner)
        engine.host = SimpleNamespace(state=state)
        engine._staged_library_ids = frozenset()
        reset_calls: list[tuple[str, str, bool]] = []

        def fake_reset(card, zone, *, revealed_library_reorder=False):
            reset_calls.append((card.object_id, zone, revealed_library_reorder))
            card.zone_change_counter += 1

        engine.reset_zone_change = fake_reset

        # Positive: interrupting a revealed top card allocates a new object and clears
        # prior known_to/revealed_to.
        engine._interrupted_top = lambda seat: top if state.players[seat].zones["library"][-1] == "T1" else other
        old_id = top.logical_object_id
        exposure = (("A", top, old_id),)
        state.players["A"].zones["library"] = ["T1", "T2"]  # T1 covered by T2
        engine._finish_departure_exposure(exposure)
        self.assertEqual(reset_calls, [("T1", "library", True)])
        self.assertNotEqual(top.logical_object_id, old_id)
        self.assertEqual(top.known_to, [])
        self.assertEqual(top.revealed_to, [])

        # Negative / Interaction: if the top card stayed continuously exposed (same
        # object at the endpoint), no new object is allocated.
        reset_calls.clear()
        current_id = top.logical_object_id
        state.players["A"].zones["library"] = ["T2", "T1"]
        engine._finish_departure_exposure((("A", top, current_id),))
        self.assertEqual(reset_calls, [])
        self.assertEqual(top.logical_object_id, current_id)

        # Interaction: randomized reorder clears known_to on unrevealed members
        # without resetting logical identity.
        other.known_to = ["A"]
        engine._finish_library_reorder(None, ("T2",), randomized=True)
        self.assertEqual(other.known_to, [])
        self.assertEqual(reset_calls, [])

    def test_b9w4_406_3_face_down_exile_viewers_and_stay_lifecycle(self):
        # CR 406.3: Exiled cards are face up by default; face-down exiled cards
        # may be examined only by authorized viewers while that exile stay persists.
        card = _make_card(
            "EX1",
            owner="A",
            zone="exile",
            zone_timestamp=7,
            face_down=True,
            known_to=["A"],
        )
        state = SimpleNamespace(
            players={
                "A": SimpleNamespace(in_game=True),
                "B": SimpleNamespace(in_game=True),
            },
            cards={"EX1": card},
        )

        # Positive: private stay grants look permission strictly to the owner.
        mark_library_card_exiled_face_down(card, viewer="A")
        self.assertEqual(face_down_exile_viewers(state, card), frozenset({"A"}))

        # Positive: unviewed face-down exile exposes no viewers.
        unviewed = _make_card(
            "EX2",
            owner="A",
            zone="exile",
            zone_timestamp=8,
            face_down=True,
            known_to=["A"],
        )
        state.cards["EX2"] = unviewed
        mark_library_card_exiled_face_down(unviewed, viewer=None)
        self.assertEqual(face_down_exile_viewers(state, unviewed), frozenset())

        # Negative: stale identity, stale timestamp, eliminated viewer, leaving exile,
        # or turning face up immediately revoke face-down exile look permission.
        original_id = card.logical_object_id
        card.annotations[_LIBRARY_EXILE_STAY]["identity"] = "EX1@999"
        self.assertEqual(face_down_exile_viewers(state, card), frozenset())

        card.annotations[_LIBRARY_EXILE_STAY]["identity"] = original_id
        card.annotations[_LIBRARY_EXILE_STAY]["timestamp"] = 999
        self.assertEqual(face_down_exile_viewers(state, card), frozenset())

        card.annotations[_LIBRARY_EXILE_STAY]["timestamp"] = 7
        state.players["A"].in_game = False
        self.assertEqual(face_down_exile_viewers(state, card), frozenset())
        state.players["A"].in_game = True

        # Interaction: moving out of exile revokes face-down stay access.
        card.zone = "graveyard"
        self.assertEqual(face_down_exile_viewers(state, card), frozenset())
        card.zone = "exile"

        # Interaction: face-up exiled card is not a face-down exile viewer set.
        card.face_down = False
        self.assertEqual(face_down_exile_viewers(state, card), frozenset())


if __name__ == "__main__":
    unittest.main()
