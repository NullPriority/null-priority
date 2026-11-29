---
title: "Generated protocol inventory"
status: "generated"
authoritative_source: "server FastAPI OpenAPI output and versioned schemas/*.json"
verified: "9426a9088f82fb795ff9f6b55559f1f3dbd4bda14fa31af9998eaa739ded3ce2"
audience: "client, server, and protocol contributors"
maintenance: "generated"
generated_source: "coverage/protocol-inventory.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_protocol_reference.py --write"
---

# Generated protocol inventory

Source fingerprint: `4f00812a8c822a7dfb2614e868ac64f0a8a8b8c336f2d590bf0e20169cd2bf30`

## Current top-level state

- API title: `Null Priority Server`
- API version: `0.9.0`
- HTTP operations: `89`
- WebSocket routes: `1`
- Versioned schemas: `17`

## Top blockers

- None detected by the inventory generator.

## HTTP operations

| Method | Path | Operation ID |
| --- | --- | --- |
| `GET` | `/api/v1/auth/discord/callback` | `complete_discord_sign_in_api_v1_auth_discord_callback_get` |
| `POST` | `/api/v1/auth/discord/start` | `begin_discord_sign_in_api_v1_auth_discord_start_post` |
| `POST` | `/api/v1/auth/logout` | `sign_out_api_v1_auth_logout_post` |
| `GET` | `/api/v1/auth/providers` | `authentication_providers_api_v1_auth_providers_get` |
| `GET` | `/api/v1/cards/{oracle_prefix}/image` | `card_image_api_v1_cards__oracle_prefix__image_get` |
| `GET` | `/api/v1/games/{game_id}` | `inspect_game_api_v1_games__game_id__get` |
| `GET` | `/api/v1/games/{game_id}/artwork/image` | `image_api_v1_games__game_id__artwork_image_get` |
| `GET` | `/api/v1/games/{game_id}/artwork/mine` | `mine_api_v1_games__game_id__artwork_mine_get` |
| `PUT` | `/api/v1/games/{game_id}/artwork/selection` | `select_api_v1_games__game_id__artwork_selection_put` |
| `GET` | `/api/v1/games/{game_id}/artwork/status` | `status_api_v1_games__game_id__artwork_status_get` |
| `PATCH` | `/api/v1/games/{game_id}/codex-seats/{seat}/speed` | `game_speed_api_v1_games__game_id__codex_seats__seat__speed_patch` |
| `POST` | `/api/v1/games/{game_id}/commands` | `submit_command_api_v1_games__game_id__commands_post` |
| `GET` | `/api/v1/games/{game_id}/events` | `public_game_events_api_v1_games__game_id__events_get` |
| `PUT` | `/api/v1/games/{game_id}/priority-holds` | `update_priority_holds_api_v1_games__game_id__priority_holds_put` |
| `GET` | `/api/v1/games/{game_id}/progress` | `game_progress_api_v1_games__game_id__progress_get` |
| `POST` | `/api/v1/games/{game_id}/rematch` | `rematch_api_v1_games__game_id__rematch_post` |
| `POST` | `/api/v1/games/{game_id}/replay-clips` | `make_replay_clip_api_v1_games__game_id__replay_clips_post` |
| `POST` | `/api/v1/games/{game_id}/resume` | `resume_game_api_v1_games__game_id__resume_post` |
| `GET` | `/api/v1/games/{game_id}/state` | `game_state_api_v1_games__game_id__state_get` |
| `POST` | `/api/v1/games/{game_id}/stop` | `stop_game_api_v1_games__game_id__stop_post` |
| `POST` | `/api/v1/guests` | `create_guest_api_v1_guests_post` |
| `GET` | `/api/v1/health` | `health_api_v1_health_get` |
| `GET` | `/api/v1/me` | `me_api_v1_me_get` |
| `POST` | `/api/v1/me/deck-editor/check` | `check_list_api_v1_me_deck_editor_check_post` |
| `POST` | `/api/v1/me/deck-editor/import` | `import_list_api_v1_me_deck_editor_import_post` |
| `GET` | `/api/v1/me/deck-editor/printings` | `deck_editor_printings_api_v1_me_deck_editor_printings_get` |
| `GET` | `/api/v1/me/deck-editor/search` | `search_cards_api_v1_me_deck_editor_search_get` |
| `DELETE` | `/api/v1/me/deck-editor/share/{deck_id}` | `revoke_share_api_v1_me_deck_editor_share__deck_id__delete` |
| `GET` | `/api/v1/me/deck-editor/share/{deck_id}` | `share_status_api_v1_me_deck_editor_share__deck_id__get` |
| `POST` | `/api/v1/me/deck-editor/share/{deck_id}` | `create_share_api_v1_me_deck_editor_share__deck_id__post` |
| `GET` | `/api/v1/me/decks` | `saved_decks_api_v1_me_decks_get` |
| `POST` | `/api/v1/me/decks/draft` | `save_draft_api_v1_me_decks_draft_post` |
| `DELETE` | `/api/v1/me/decks/{deck_id}` | `delete_saved_deck_api_v1_me_decks__deck_id__delete` |
| `GET` | `/api/v1/me/decks/{deck_id}` | `saved_deck_api_v1_me_decks__deck_id__get` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork` | `read_api_v1_me_decks__deck_id__artwork_get` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/generate` | `generate_candidate_api_v1_me_decks__deck_id__artwork_candidates_generate_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/import` | `upload_api_v1_me_decks__deck_id__artwork_candidates_import_post` |
| `DELETE` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}` | `remove_api_v1_me_decks__deck_id__artwork_candidates__candidate__delete` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/image` | `candidate_image_api_v1_me_decks__deck_id__artwork_candidates__candidate__image_get` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/retry` | `retry_api_v1_me_decks__deck_id__artwork_candidates__candidate__retry_post` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/review` | `review_api_v1_me_decks__deck_id__artwork_candidates__candidate__review_put` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/status` | `generation_status_api_v1_me_decks__deck_id__artwork_candidates__candidate__status_get` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/codex/authorize` | `authorize_codex_api_v1_me_decks__deck_id__artwork_codex_authorize_post` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/faces/{oracle}/{face}` | `read_face_api_v1_me_decks__deck_id__artwork_faces__oracle___face__get` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/revisions` | `create_revision_api_v1_me_decks__deck_id__artwork_revisions_post` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/revisions/{revision}/faces/{oracle}/{face}/image` | `revision_image_api_v1_me_decks__deck_id__artwork_revisions__revision__faces__oracle___face__image_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/selection` | `select_revision_api_v1_me_decks__deck_id__artwork_selection_put` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/theme` | `save_theme_api_v1_me_decks__deck_id__artwork_theme_put` |
| `GET` | `/api/v1/me/games` | `recent_games_api_v1_me_games_get` |
| `DELETE` | `/api/v1/me/invites/{invite_id}` | `dismiss_invite_api_v1_me_invites__invite_id__delete` |
| `POST` | `/api/v1/me/invites/{invite_id}/accept` | `accept_invite_api_v1_me_invites__invite_id__accept_post` |
| `POST` | `/api/v1/me/presence` | `presence_api_v1_me_presence_post` |
| `GET` | `/api/v1/me/profile` | `player_profile_api_v1_me_profile_get` |
| `GET` | `/api/v1/me/profile/community` | `community_api_v1_me_profile_community_get` |
| `PATCH` | `/api/v1/me/profile/visibility` | `visibility_api_v1_me_profile_visibility_patch` |
| `GET` | `/api/v1/me/table-preferences` | `read_player_table_settings_api_v1_me_table_preferences_get` |
| `PATCH` | `/api/v1/me/table-preferences` | `update_player_table_settings_api_v1_me_table_preferences_patch` |
| `GET` | `/api/v1/profiles` | `profiles_api_v1_profiles_get` |
| `GET` | `/api/v1/profiles/{profile_id}` | `detail_api_v1_profiles__profile_id__get` |
| `DELETE` | `/api/v1/profiles/{profile_id}/follow` | `unfollow_api_v1_profiles__profile_id__follow_delete` |
| `PUT` | `/api/v1/profiles/{profile_id}/follow` | `follow_api_v1_profiles__profile_id__follow_put` |
| `GET` | `/api/v1/public/games` | `browse_public_games_api_v1_public_games_get` |
| `GET` | `/api/v1/public/games/{game_id}` | `view_public_game_api_v1_public_games__game_id__get` |
| `POST` | `/api/v1/public/games/{game_id}/watch` | `watch_public_game_api_v1_public_games__game_id__watch_post` |
| `GET` | `/api/v1/public/rooms` | `public_rooms_api_v1_public_rooms_get` |
| `POST` | `/api/v1/public/rooms/{room_id}/join` | `join_public_api_v1_public_rooms__room_id__join_post` |
| `GET` | `/api/v1/replay-clips/{clip_id}` | `read_replay_clip_api_v1_replay_clips__clip_id__get` |
| `POST` | `/api/v1/replay-clips/{clip_id}/consent` | `consent_replay_clip_api_v1_replay_clips__clip_id__consent_post` |
| `POST` | `/api/v1/replay-clips/{clip_id}/dry-delivery` | `dry_run_replay_delivery_api_v1_replay_clips__clip_id__dry_delivery_post` |
| `POST` | `/api/v1/rooms` | `create_room_api_v1_rooms_post` |
| `POST` | `/api/v1/rooms/join` | `join_room_api_v1_rooms_join_post` |
| `POST` | `/api/v1/rooms/watch` | `watch_room_api_v1_rooms_watch_post` |
| `GET` | `/api/v1/rooms/{room_id}` | `get_room_api_v1_rooms__room_id__get` |
| `GET` | `/api/v1/rooms/{room_id}/codex-seats` | `options_api_v1_rooms__room_id__codex_seats_get` |
| `POST` | `/api/v1/rooms/{room_id}/codex-seats/authorize` | `authorize_api_v1_rooms__room_id__codex_seats_authorize_post` |
| `PUT` | `/api/v1/rooms/{room_id}/codex-seats/{seat}` | `assign_api_v1_rooms__room_id__codex_seats__seat__put` |
| `PATCH` | `/api/v1/rooms/{room_id}/codex-seats/{seat}/speed` | `room_speed_api_v1_rooms__room_id__codex_seats__seat__speed_patch` |
| `DELETE` | `/api/v1/rooms/{room_id}/deck` | `clear_deck_api_v1_rooms__room_id__deck_delete` |
| `PUT` | `/api/v1/rooms/{room_id}/deck` | `upload_deck_api_v1_rooms__room_id__deck_put` |
| `POST` | `/api/v1/rooms/{room_id}/invite` | `rotate_room_invite_api_v1_rooms__room_id__invite_post` |
| `DELETE` | `/api/v1/rooms/{room_id}/membership` | `leave_room_api_v1_rooms__room_id__membership_delete` |
| `GET` | `/api/v1/rooms/{room_id}/online-players` | `online_players_api_v1_rooms__room_id__online_players_get` |
| `POST` | `/api/v1/rooms/{room_id}/player-invites` | `invite_player_api_v1_rooms__room_id__player_invites_post` |
| `POST` | `/api/v1/rooms/{room_id}/replace` | `replace_room_api_v1_rooms__room_id__replace_post` |
| `DELETE` | `/api/v1/rooms/{room_id}/seats/{seat}` | `remove_room_seat_api_v1_rooms__room_id__seats__seat__delete` |
| `POST` | `/api/v1/rooms/{room_id}/start` | `start_game_api_v1_rooms__room_id__start_post` |
| `GET` | `/api/v1/system` | `system_status_api_v1_system_get` |
| `POST` | `/api/v1/system/refresh` | `refresh_system_api_v1_system_refresh_post` |
| `GET` | `/shared-deck/{token}` | `read_share_shared_deck__token__get` |

## WebSocket routes

- `/api/v1/games/{game_id}/stream`

Complete request, response, route, and schema summaries are in the
[machine-readable protocol inventory](../../coverage/protocol-inventory.json).
The versioned schema bodies remain authoritative in [`schemas/`](../../schemas/).

Exact generation command:

```powershell
.\.venv\Scripts\python.exe scripts\update_protocol_reference.py --write
```
