"""Test-only native scene setup. Browser operations still use the unmodified game routes."""

import asyncio
from importlib import import_module

from fastapi import Body, Depends, HTTPException, Request

from server.request_auth import _bearer, _csrf, _guest, _runtime
from server.store import RoomStartSpec


MANIFEST_CARDS = {
    "manifest-zero": (),
    "manifest-creature": ("Viashino Firstblade",),
    "manifest-noncreature": ("Lightning Bolt",),
    "manifest-two": ("Lightning Bolt", "Viashino Firstblade"),
}


# Fixed test-only allowlist. Only import the selected fixture, which may
# initialize an isolated database or load its own rules test dependencies.
SCENE_BUILDERS = {
    "assist": ("assist_scene", "build_assist_scene"),
    "attachment": ("attachment_scene", "build_attachment_scene"),
    "stonehewer": ("attachment_scene", "build_stonehewer_scene"),
    "balor": ("mode_scene", "build_balor_scene"),
    "battle": ("battle_scene", "build_battle_scene"),
    "cleanup": ("cleanup_scene", "build_cleanup_scene"),
    "combat": ("combat_scene", "build_combat_scene"),
    "commander": ("commander_scene", "build_commander_scene"),
    "companion": ("companion_scene", "build_companion_scene"),
    "contract": ("test_ui_apnap", "build_contract_scene"),
    "copy": ("copy_scene", "build_copy_scene"),
    "cost": ("cost_scene", "build_cost_scene"),
    "distribution": ("distribution_scene", "build_distribution_scene"),
    "siege": ("entry_name_scene", "build_siege_scene"),
    "entry-name": ("entry_name_scene", "build_entry_name_scene"),
    "faces": ("faces_scene", "build_faces_scene"),
    "fights": ("test_ui_fights", "build_fights_scene"),
    "grave-order": ("graveyard_order_scene", "build_graveyard_order_scene"),
    "grave-pair": ("graveyard_pair_scene", "build_graveyard_pair_scene"),
    "ignored": ("test_ui_ignored_rolls", "build_ignored_scene"),
    "library-order": ("library_order_scene", "build_library_order_scene"),
    "map": ("map_scene", "build_map_scene"),
    "method": ("method_scene", "build_method_scene"),
    "modes": ("mode_scene", "build_mode_scene"),
    "mulligan": ("mulligan_scene", "build_mulligan_scene"),
    "myriad": ("myriad_scene", "build_myriad_scene"),
    "nomination": ("nomination_scene", "build_nomination_scene"),
    "payment": ("payment_scene", "build_payment_scene"),
    "artifact-tap": ("payment_scene", "build_artifact_tap_scene"),
    "artifact-return": ("payment_scene", "build_artifact_return_scene"),
    "permission": ("permission_scene", "build_permission_scene"),
    "pile": ("pile_scene", "build_pile_scene"),
    "prevention": ("test_ui_prevention", "build_prevention_scene"),
    "public-piles": ("test_ui_public_piles", "build_public_piles_scene"),
    "repeat": ("test_ui_repeat_roll", "build_repeat_scene"),
    "replacement": ("replacement_scene", "build_replacement_scene"),
    "resolution": ("resolution_scene", "build_resolution_scene"),
    "search-election": ("search_election_scene", "build_search_election_scene"),
    "special": ("special_scene", "build_special_scene"),
    "state": ("state_scene", "build_state_scene"),
    "transform": ("test_ui_transform_opponent", "build_transform_opponent_scene"),
    "trigger": ("trigger_scene", "build_trigger_scene"),
    "vault": ("vault_scene", "build_vault_scene"),
    "vocabulary": ("vocabulary_scene", "build_vocabulary_scene"),
}
SCENES = {*SCENE_BUILDERS, *MANIFEST_CARDS, "overflow", "overflow-2000",
          "boolean", "coin", "delayed-secret", "delegated-secret", "dice",
          "dungeon", "foreign-roles", "initiative", "integer", "monarch",
          "roles", "search-decline", "search-empty", "search-one", "secret",
          "surveil", "vote"}


def _scene(name, fixtures, stack):
    if name in {"overflow", "overflow-2000"}:
        from overflow_scene import build_overflow_scene
        return build_overflow_scene(stack, count=2000 if name == "overflow-2000" else 512)
    if name in SCENE_BUILDERS:
        module, function = SCENE_BUILDERS[name]
        return getattr(import_module(module), function)(stack)
    if name in {"roles", "foreign-roles"}:
        from test_ui_multirole import build_roles_scene
        return build_roles_scene(stack, foreign=name == "foreign-roles")
    if name in {"search-decline", "search-empty", "search-one"}:
        from test_ui_search_outcomes import build_search_scene
        return build_search_scene(stack, name)
    if name in MANIFEST_CARDS:
        from test_ui_manifest_dread import build_manifest_dread_scene
        return build_manifest_dread_scene(stack, names=MANIFEST_CARDS[name], before_resolution=len(MANIFEST_CARDS[name]) <= 1)
    if name in {"integer", "boolean"}:
        from scalar_scene import build_scalar_scene
        return build_scalar_scene(stack, name)
    if name in {"monarch", "initiative", "dungeon"}:
        from designation_scene import build_designation_scene
        return build_designation_scene(name, stack)

    from test_combat_surveil_land_return import CombatSurveilLandReturnTests
    from test_cast_coin_owner_transform import RalCoinAndEntryTests
    from test_closure_w218_03 import CombinedRollTests
    from test_planar_vote import PathTests
    from test_secret_number_extremes import SecretNumberExtremesTests

    kind = {
        "surveil": CombatSurveilLandReturnTests,
        "coin": RalCoinAndEntryTests, "dice": CombinedRollTests, "vote": PathTests,
        "delayed-secret": SecretNumberExtremesTests,
        "secret": SecretNumberExtremesTests, "delegated-secret": SecretNumberExtremesTests,
    }[name]
    if kind not in fixtures:
        kind.setUpClass()
        stack.callback(kind.tearDownClass)
        fixtures.add(kind)
    fixture = kind()
    if name == "surveil":
        game, source, top, *_ = fixture.scene(40072901)
        fixture.await_surveil(game, source, top)
    elif name == "coin":
        game, _, _ = fixture.ordinary_scene(61509800)
    elif name == "vote":
        game = fixture.session(7314801)
        fixture.start(game, "Enigma", {"C": 4, "U": 1}, ["B"])
    elif name == "dice":
        game = fixture.session(894215)
        fixture.add(game.engine, "Grizzly Bears")
        fixture.add(game.engine, "Night Shift of the Living Dead")
        reversal = fixture.add(game.engine, "Wyll's Reversal", zone="hand")
        bolt = fixture.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        fixture.prepare(game, mana={"C": 2, "R": 1})
        game.state.players["B"].mana_pool["R"] = 1
        fixture.checkpoint(game)
        fixture.cast_for(game, "B", bolt, ["C"])
        fixture.cast_for(game, "A", reversal, [game.state.stack[-1].ref])
        fixture.resolve(game)
    else:
        game, _ = fixture.begin(107120421, protected="D")
        if name == "delegated-secret":
            from quorune.permissions import CapabilityManager

            # Start a new native checkpoint before anyone has committed.
            game.state.players["A"].stats["turn_controlled_by"] = "B"
            CapabilityManager(game.state).reissue_pending()
            fixture.checkpoint(game)
    return game


def interaction_app(create_app, stack):
    app = create_app()
    fixtures = set()
    lock = asyncio.Lock()

    @app.post("/api/v1/test/interaction/{scene}", dependencies=[Depends(_csrf)])
    async def seed(scene: str, request: Request, guest_ids: list[str] = Body(embed=True),
                   host=Depends(_guest), runtime=Depends(_runtime)):
        if scene not in SCENES:
            raise HTTPException(404)
        if len(guest_ids) != 5 or len(set(guest_ids)) != 5 or guest_ids[0] != host["guest_id"]:
            raise HTTPException(403)
        async with lock:
            game = await asyncio.to_thread(_scene, scene, fixtures, stack)
        store = runtime.store
        seed = game.state.config.seed
        room, invite = store.create_room(guest_ids[0], seed=seed, player_count=4, visibility="public")
        if scene == "delayed-secret":
            from server.spectator_delay import configure_spectator_delay
            configure_spectator_delay(store, room["room_id"], guest_ids[0], 12)
        for seat, guest in zip("BCD", guest_ids[1:4], strict=True):
            store.join_room(guest, invite_code=invite, seat=seat)
        store.join_spectator(guest_ids[4], invite_code=invite)
        room_id = room["room_id"]
        # Native fixture decks live in the session. No external deck imports or edits.
        roster = tuple((seat, guest, None, 0) for seat, guest in zip("ABCD", guest_ids[:4], strict=True))
        spec = RoomStartSpec(seed, "commander_review", {}, roster)
        await runtime.start_game(room_id, spec, config=game.state.config, first_player="A",
                                 use_reviewed_card_data=False, token=_bearer(request), lesson_session=game)
        return {"room_id": room_id, "game_id": game.state.game_id}

    return app
