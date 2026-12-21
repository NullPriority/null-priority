"""Test-only native scene setup. Browser operations still use the unmodified game routes."""

import asyncio

from fastapi import Body, Depends, HTTPException, Request

from server.request_auth import _bearer, _csrf, _guest, _runtime
from server.store import RoomStartSpec


MANIFEST_CARDS = {
    "manifest-zero": (),
    "manifest-creature": ("Viashino Firstblade",),
    "manifest-noncreature": ("Lightning Bolt",),
    "manifest-two": ("Lightning Bolt", "Viashino Firstblade"),
}


def _scene(name, fixtures, stack):
    if name in {"search-decline", "search-empty", "search-one"}:
        from test_ui_search_outcomes import build_search_scene
        return build_search_scene(stack, name)
    if name == "contract":
        from test_ui_apnap import build_contract_scene
        return build_contract_scene(stack)
    if name == "myriad":
        from myriad_scene import build_myriad_scene
        return build_myriad_scene(stack)
    if name == "public-piles":
        from test_ui_public_piles import build_public_piles_scene
        return build_public_piles_scene(stack)
    if name in MANIFEST_CARDS:
        from test_ui_manifest_dread import build_manifest_dread_scene
        return build_manifest_dread_scene(stack, names=MANIFEST_CARDS[name], before_resolution=len(MANIFEST_CARDS[name]) <= 1)
    if name == "combat":
        from combat_scene import build_combat_scene
        return build_combat_scene(stack)
    if name == "payment":
        from payment_scene import build_payment_scene
        return build_payment_scene(stack)
    if name == "map":
        from map_scene import build_map_scene
        return build_map_scene(stack)
    if name in {"integer", "boolean"}:
        from scalar_scene import build_scalar_scene
        return build_scalar_scene(stack, name)
    if name == "search-election":
        from search_election_scene import build_search_election_scene
        return build_search_election_scene(stack)
    if name == "grave-pair":
        from graveyard_pair_scene import build_graveyard_pair_scene
        return build_graveyard_pair_scene(stack)
    if name == "entry-name":
        from entry_name_scene import build_entry_name_scene
        return build_entry_name_scene(stack)
    if name == "library-order":
        from library_order_scene import build_library_order_scene
        return build_library_order_scene(stack)
    if name == "nomination":
        from nomination_scene import build_nomination_scene
        return build_nomination_scene(stack)
    if name == "grave-order":
        from graveyard_order_scene import build_graveyard_order_scene
        return build_graveyard_order_scene(stack)
    if name == "pile":
        from pile_scene import build_pile_scene
        return build_pile_scene(stack)
    if name == "replacement":
        from replacement_scene import build_replacement_scene
        return build_replacement_scene(stack)
    if name == "modes":
        from mode_scene import build_mode_scene
        return build_mode_scene(stack)
    if name == "distribution":
        from distribution_scene import build_distribution_scene
        return build_distribution_scene(stack)
    if name == "copy":
        from copy_scene import build_copy_scene
        return build_copy_scene(stack)
    if name in {"monarch", "initiative", "dungeon"}:
        from designation_scene import build_designation_scene
        return build_designation_scene(name, stack)
    if name == "vault":
        from vault_scene import build_vault_scene
        return build_vault_scene(stack)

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
        if scene not in {*MANIFEST_CARDS, "contract", "search-decline", "search-empty", "search-one", "myriad", "public-piles", "combat", "payment", "map", "integer", "boolean",
                         "search-election", "entry-name", "grave-pair", "library-order", "nomination", "grave-order", "pile", "modes", "replacement", "delayed-secret",
                         "coin", "dice", "vote", "secret", "delegated-secret", "surveil", "vault",
                         "monarch", "initiative", "dungeon", "distribution", "copy"}:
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
