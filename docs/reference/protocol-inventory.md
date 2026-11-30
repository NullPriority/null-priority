---
title: "Generated protocol inventory"
status: "generated"
authoritative_source: "server FastAPI OpenAPI output and versioned schemas/*.json"
verified: "101abe2c3d2e2b36886a1abda31d76885059edadc2792b9904083e1a55586d8f"
audience: "client, server, and protocol contributors"
maintenance: "generated"
generated_source: "coverage/protocol-inventory.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_protocol_reference.py --write"
---

# Generated protocol inventory

Source fingerprint: `3053bed26a52f45f715e7a3bc0cb4d4fd7fb72bbba6c882e26c3a0437607d4d9`

## Current top-level state

- API title: `Null Priority Server`
- API version: `0.9.0`
- HTTP operations: `180`
- WebSocket routes: `1`
- Versioned schemas: `17`

## Top blockers

- None detected by the inventory generator.

## HTTP operations

| Method | Path | Operation ID |
| --- | --- | --- |
| `GET` | `/api/v1/ai-games` | `ai_games_api_v1_ai_games_get` |
| `GET` | `/api/v1/auth/discord/callback` | `complete_discord_sign_in_api_v1_auth_discord_callback_get` |
| `POST` | `/api/v1/auth/discord/start` | `begin_discord_sign_in_api_v1_auth_discord_start_post` |
| `POST` | `/api/v1/auth/logout` | `sign_out_api_v1_auth_logout_post` |
| `GET` | `/api/v1/auth/providers` | `authentication_providers_api_v1_auth_providers_get` |
| `GET` | `/api/v1/cards/{oracle_prefix}/image` | `card_image_api_v1_cards__oracle_prefix__image_get` |
| `POST` | `/api/v1/club-invites/accept` | `accept_api_v1_club_invites_accept_post` |
| `POST` | `/api/v1/club-invites/preview` | `inspect_invite_api_v1_club_invites_preview_post` |
| `POST` | `/api/v1/clubs` | `create_api_v1_clubs_post` |
| `GET` | `/api/v1/clubs/{club_id}` | `detail_api_v1_clubs__club_id__get` |
| `DELETE` | `/api/v1/clubs/{club_id}/invite` | `withdraw_invite_api_v1_clubs__club_id__invite_delete` |
| `POST` | `/api/v1/clubs/{club_id}/invite` | `invite_api_v1_clubs__club_id__invite_post` |
| `POST` | `/api/v1/clubs/{club_id}/matches` | `report_api_v1_clubs__club_id__matches_post` |
| `POST` | `/api/v1/clubs/{club_id}/matches/{report_id}/confirm` | `confirm_api_v1_clubs__club_id__matches__report_id__confirm_post` |
| `DELETE` | `/api/v1/clubs/{club_id}/members/{member_id}` | `remove_api_v1_clubs__club_id__members__member_id__delete` |
| `PUT` | `/api/v1/clubs/{club_id}/members/{member_id}` | `member_role_api_v1_clubs__club_id__members__member_id__put` |
| `DELETE` | `/api/v1/clubs/{club_id}/membership` | `leave_api_v1_clubs__club_id__membership_delete` |
| `POST` | `/api/v1/clubs/{club_id}/nights` | `schedule_api_v1_clubs__club_id__nights_post` |
| `DELETE` | `/api/v1/clubs/{club_id}/nights/{night_id}` | `cancel_api_v1_clubs__club_id__nights__night_id__delete` |
| `PUT` | `/api/v1/clubs/{club_id}/nights/{night_id}` | `reschedule_api_v1_clubs__club_id__nights__night_id__put` |
| `GET` | `/api/v1/clubs/{club_id}/standings` | `read_api_v1_clubs__club_id__standings_get` |
| `GET` | `/api/v1/games/{game_id}` | `inspect_game_api_v1_games__game_id__get` |
| `GET` | `/api/v1/games/{game_id}/artwork/image` | `image_api_v1_games__game_id__artwork_image_get` |
| `GET` | `/api/v1/games/{game_id}/artwork/mine` | `mine_api_v1_games__game_id__artwork_mine_get` |
| `PUT` | `/api/v1/games/{game_id}/artwork/selection` | `select_api_v1_games__game_id__artwork_selection_put` |
| `GET` | `/api/v1/games/{game_id}/artwork/status` | `status_api_v1_games__game_id__artwork_status_get` |
| `PATCH` | `/api/v1/games/{game_id}/codex-seats/{seat}/speed` | `game_speed_api_v1_games__game_id__codex_seats__seat__speed_patch` |
| `POST` | `/api/v1/games/{game_id}/commands` | `submit_command_api_v1_games__game_id__commands_post` |
| `POST` | `/api/v1/games/{game_id}/decision-bookmarks` | `bookmark_decision_api_v1_games__game_id__decision_bookmarks_post` |
| `GET` | `/api/v1/games/{game_id}/emotes` | `table_emotes_api_v1_games__game_id__emotes_get` |
| `POST` | `/api/v1/games/{game_id}/emotes` | `send_table_emote_api_v1_games__game_id__emotes_post` |
| `GET` | `/api/v1/games/{game_id}/events` | `public_game_events_api_v1_games__game_id__events_get` |
| `GET` | `/api/v1/games/{game_id}/events/history` | `public_game_event_history_api_v1_games__game_id__events_history_get` |
| `GET` | `/api/v1/games/{game_id}/my-deck` | `submitted_deck_api_v1_games__game_id__my_deck_get` |
| `PUT` | `/api/v1/games/{game_id}/priority-holds` | `update_priority_holds_api_v1_games__game_id__priority_holds_put` |
| `GET` | `/api/v1/games/{game_id}/progress` | `game_progress_api_v1_games__game_id__progress_get` |
| `GET` | `/api/v1/games/{game_id}/recap` | `read_recap_api_v1_games__game_id__recap_get` |
| `PUT` | `/api/v1/games/{game_id}/recap/deck` | `change_deck_api_v1_games__game_id__recap_deck_put` |
| `PUT` | `/api/v1/games/{game_id}/recap/publication` | `change_publication_api_v1_games__game_id__recap_publication_put` |
| `GET` | `/api/v1/games/{game_id}/recap/settings` | `read_settings_api_v1_games__game_id__recap_settings_get` |
| `GET` | `/api/v1/games/{game_id}/rematch` | `rematch_room_api_v1_games__game_id__rematch_get` |
| `POST` | `/api/v1/games/{game_id}/rematch` | `rematch_api_v1_games__game_id__rematch_post` |
| `GET` | `/api/v1/games/{game_id}/replay-chapters` | `list_replay_chapters_api_v1_games__game_id__replay_chapters_get` |
| `POST` | `/api/v1/games/{game_id}/replay-clips` | `make_replay_clip_api_v1_games__game_id__replay_clips_post` |
| `POST` | `/api/v1/games/{game_id}/resume` | `resume_game_api_v1_games__game_id__resume_post` |
| `DELETE` | `/api/v1/games/{game_id}/room-membership` | `leave_game_room_api_v1_games__game_id__room_membership_delete` |
| `GET` | `/api/v1/games/{game_id}/spectator-requests` | `incoming_requests_api_v1_games__game_id__spectator_requests_get` |
| `POST` | `/api/v1/games/{game_id}/spectator-requests` | `request_watch_api_v1_games__game_id__spectator_requests_post` |
| `PUT` | `/api/v1/games/{game_id}/spectator-requests/{request_id}` | `review_watch_api_v1_games__game_id__spectator_requests__request_id__put` |
| `POST` | `/api/v1/games/{game_id}/spectator-shares` | `request_share_api_v1_games__game_id__spectator_shares_post` |
| `GET` | `/api/v1/games/{game_id}/spectator-shares/owner` | `incoming_api_v1_games__game_id__spectator_shares_owner_get` |
| `GET` | `/api/v1/games/{game_id}/spectator-shares/viewer` | `outgoing_api_v1_games__game_id__spectator_shares_viewer_get` |
| `PUT` | `/api/v1/games/{game_id}/spectator-shares/{request_id}` | `review_api_v1_games__game_id__spectator_shares__request_id__put` |
| `GET` | `/api/v1/games/{game_id}/spectator-shares/{request_id}/content` | `content_api_v1_games__game_id__spectator_shares__request_id__content_get` |
| `GET` | `/api/v1/games/{game_id}/state` | `game_state_api_v1_games__game_id__state_get` |
| `POST` | `/api/v1/games/{game_id}/stop` | `stop_game_api_v1_games__game_id__stop_post` |
| `POST` | `/api/v1/games/{game_id}/turn-clock` | `change_turn_clock_api_v1_games__game_id__turn_clock_post` |
| `POST` | `/api/v1/guests` | `create_guest_api_v1_guests_post` |
| `GET` | `/api/v1/health` | `health_api_v1_health_get` |
| `GET` | `/api/v1/me` | `me_api_v1_me_get` |
| `GET` | `/api/v1/me/clubs` | `my_clubs_api_v1_me_clubs_get` |
| `GET` | `/api/v1/me/decision-bookmarks` | `my_decision_bookmarks_api_v1_me_decision_bookmarks_get` |
| `POST` | `/api/v1/me/deck-editor/check` | `check_list_api_v1_me_deck_editor_check_post` |
| `POST` | `/api/v1/me/deck-editor/import` | `import_list_api_v1_me_deck_editor_import_post` |
| `GET` | `/api/v1/me/deck-editor/printings` | `deck_editor_printings_api_v1_me_deck_editor_printings_get` |
| `GET` | `/api/v1/me/deck-editor/search` | `search_cards_api_v1_me_deck_editor_search_get` |
| `DELETE` | `/api/v1/me/deck-editor/share/{deck_id}` | `revoke_share_api_v1_me_deck_editor_share__deck_id__delete` |
| `GET` | `/api/v1/me/deck-editor/share/{deck_id}` | `share_status_api_v1_me_deck_editor_share__deck_id__get` |
| `POST` | `/api/v1/me/deck-editor/share/{deck_id}` | `create_share_api_v1_me_deck_editor_share__deck_id__post` |
| `GET` | `/api/v1/me/deck-follows` | `followed_decks_api_v1_me_deck_follows_get` |
| `GET` | `/api/v1/me/decks` | `saved_decks_api_v1_me_decks_get` |
| `POST` | `/api/v1/me/decks/draft` | `save_draft_api_v1_me_decks_draft_post` |
| `DELETE` | `/api/v1/me/decks/{deck_id}` | `delete_saved_deck_api_v1_me_decks__deck_id__delete` |
| `GET` | `/api/v1/me/decks/{deck_id}` | `saved_deck_api_v1_me_decks__deck_id__get` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork` | `read_api_v1_me_decks__deck_id__artwork_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/batch` | `read_batch_api_v1_me_decks__deck_id__artwork_batch_get` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/batch/apply` | `apply_batch_api_v1_me_decks__deck_id__artwork_batch_apply_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/batch/cancel` | `cancel_batch_api_v1_me_decks__deck_id__artwork_batch_cancel_post` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/batch/edited-face` | `replace_batch_face_api_v1_me_decks__deck_id__artwork_batch_edited_face_put` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/batch/pause` | `pause_batch_api_v1_me_decks__deck_id__artwork_batch_pause_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/batch/run` | `run_batch_api_v1_me_decks__deck_id__artwork_batch_run_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/batch/sample` | `sample_batch_api_v1_me_decks__deck_id__artwork_batch_sample_post` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/batch/sample/title` | `update_sample_title_api_v1_me_decks__deck_id__artwork_batch_sample_title_put` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/adjustment` | `adjust_candidate_api_v1_me_decks__deck_id__artwork_candidates_adjustment_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/feedback` | `feedback_candidate_api_v1_me_decks__deck_id__artwork_candidates_feedback_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/generate` | `generate_candidate_api_v1_me_decks__deck_id__artwork_candidates_generate_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/import` | `upload_api_v1_me_decks__deck_id__artwork_candidates_import_post` |
| `DELETE` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}` | `remove_api_v1_me_decks__deck_id__artwork_candidates__candidate__delete` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/image` | `candidate_image_api_v1_me_decks__deck_id__artwork_candidates__candidate__image_get` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/retry` | `retry_api_v1_me_decks__deck_id__artwork_candidates__candidate__retry_post` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/review` | `review_api_v1_me_decks__deck_id__artwork_candidates__candidate__review_put` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/status` | `generation_status_api_v1_me_decks__deck_id__artwork_candidates__candidate__status_get` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/codex/authorize` | `authorize_codex_api_v1_me_decks__deck_id__artwork_codex_authorize_post` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/faces/{oracle}/{face}` | `read_face_api_v1_me_decks__deck_id__artwork_faces__oracle___face__get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/publication` | `change_publication_api_v1_me_decks__deck_id__artwork_publication_put` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/revisions` | `create_revision_api_v1_me_decks__deck_id__artwork_revisions_post` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/revisions/{revision}/faces/{oracle}/{face}/image` | `revision_image_api_v1_me_decks__deck_id__artwork_revisions__revision__faces__oracle___face__image_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/selection` | `select_revision_api_v1_me_decks__deck_id__artwork_selection_put` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/selection/edited-face` | `replace_selected_face_api_v1_me_decks__deck_id__artwork_selection_edited_face_put` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/theme` | `save_theme_api_v1_me_decks__deck_id__artwork_theme_put` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/theme/direction` | `read_api_v1_me_decks__deck_id__artwork_theme_direction_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/theme/direction/guide` | `save_guide_api_v1_me_decks__deck_id__artwork_theme_direction_guide_put` |
| `DELETE` | `/api/v1/me/decks/{deck_id}/artwork/theme/direction/reference` | `remove_reference_api_v1_me_decks__deck_id__artwork_theme_direction_reference_delete` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/theme/direction/reference` | `read_reference_api_v1_me_decks__deck_id__artwork_theme_direction_reference_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/theme/direction/reference` | `save_reference_api_v1_me_decks__deck_id__artwork_theme_direction_reference_put` |
| `GET` | `/api/v1/me/decks/{deck_id}/performance` | `deck_performance_api_v1_me_decks__deck_id__performance_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/previous-revision` | `previous_revision_api_v1_me_decks__deck_id__previous_revision_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/previous-revision/legality` | `previous_revision_legality_api_v1_me_decks__deck_id__previous_revision_legality_get` |
| `GET` | `/api/v1/me/games` | `recent_games_api_v1_me_games_get` |
| `DELETE` | `/api/v1/me/invites/{invite_id}` | `dismiss_invite_api_v1_me_invites__invite_id__delete` |
| `POST` | `/api/v1/me/invites/{invite_id}/accept` | `accept_invite_api_v1_me_invites__invite_id__accept_post` |
| `GET` | `/api/v1/me/playgroups` | `playgroups_api_v1_me_playgroups_get` |
| `POST` | `/api/v1/me/playgroups` | `save_playgroup_api_v1_me_playgroups_post` |
| `DELETE` | `/api/v1/me/playgroups/{playgroup_id}` | `remove_playgroup_api_v1_me_playgroups__playgroup_id__delete` |
| `PATCH` | `/api/v1/me/playgroups/{playgroup_id}` | `update_playgroup_api_v1_me_playgroups__playgroup_id__patch` |
| `GET` | `/api/v1/me/practice` | `owner_practice_api_v1_me_practice_get` |
| `POST` | `/api/v1/me/practice/setups` | `new_practice_setup_api_v1_me_practice_setups_post` |
| `POST` | `/api/v1/me/practice/setups/{setup_id}/start` | `start_practice_api_v1_me_practice_setups__setup_id__start_post` |
| `POST` | `/api/v1/me/presence` | `presence_api_v1_me_presence_post` |
| `GET` | `/api/v1/me/profile` | `player_profile_api_v1_me_profile_get` |
| `GET` | `/api/v1/me/profile/community` | `community_api_v1_me_profile_community_get` |
| `PATCH` | `/api/v1/me/profile/visibility` | `visibility_api_v1_me_profile_visibility_patch` |
| `GET` | `/api/v1/me/replay-playlists` | `list_playlists_api_v1_me_replay_playlists_get` |
| `POST` | `/api/v1/me/replay-playlists` | `create_playlist_api_v1_me_replay_playlists_post` |
| `GET` | `/api/v1/me/replay-playlists/{playlist_id}` | `get_playlist_api_v1_me_replay_playlists__playlist_id__get` |
| `PUT` | `/api/v1/me/replay-playlists/{playlist_id}` | `update_playlist_api_v1_me_replay_playlists__playlist_id__put` |
| `DELETE` | `/api/v1/me/replay-playlists/{playlist_id}/share` | `revoke_playlist_api_v1_me_replay_playlists__playlist_id__share_delete` |
| `POST` | `/api/v1/me/replay-playlists/{playlist_id}/share` | `publish_playlist_api_v1_me_replay_playlists__playlist_id__share_post` |
| `GET` | `/api/v1/me/response-times` | `recent_api_v1_me_response_times_get` |
| `GET` | `/api/v1/me/response-times/{game_id}` | `breakdown_api_v1_me_response_times__game_id__get` |
| `GET` | `/api/v1/me/spectator-requests` | `my_requests_api_v1_me_spectator_requests_get` |
| `GET` | `/api/v1/me/system-accounts` | `list_system_accounts_api_v1_me_system_accounts_get` |
| `PUT` | `/api/v1/me/system-accounts/{account_id}` | `update_system_account_api_v1_me_system_accounts__account_id__put` |
| `GET` | `/api/v1/me/table-preferences` | `read_player_table_settings_api_v1_me_table_preferences_get` |
| `PATCH` | `/api/v1/me/table-preferences` | `update_player_table_settings_api_v1_me_table_preferences_patch` |
| `GET` | `/api/v1/profiles` | `profiles_api_v1_profiles_get` |
| `GET` | `/api/v1/profiles/{profile_id}` | `detail_api_v1_profiles__profile_id__get` |
| `DELETE` | `/api/v1/profiles/{profile_id}/follow` | `unfollow_api_v1_profiles__profile_id__follow_delete` |
| `PUT` | `/api/v1/profiles/{profile_id}/follow` | `follow_api_v1_profiles__profile_id__follow_put` |
| `GET` | `/api/v1/public/decks` | `public_decks_api_v1_public_decks_get` |
| `GET` | `/api/v1/public/decks/{deck_id}` | `public_deck_api_v1_public_decks__deck_id__get` |
| `GET` | `/api/v1/public/decks/{deck_id}/artwork` | `published_faces_api_v1_public_decks__deck_id__artwork_get` |
| `GET` | `/api/v1/public/decks/{deck_id}/artwork/{token}/faces/{oracle}/{face}/image` | `published_image_api_v1_public_decks__deck_id__artwork__token__faces__oracle___face__image_get` |
| `POST` | `/api/v1/public/decks/{deck_id}/copy` | `copy_public_deck_api_v1_public_decks__deck_id__copy_post` |
| `GET` | `/api/v1/public/decks/{deck_id}/export` | `export_deck_api_v1_public_decks__deck_id__export_get` |
| `DELETE` | `/api/v1/public/decks/{deck_id}/follow` | `unfollow_public_deck_api_v1_public_decks__deck_id__follow_delete` |
| `PUT` | `/api/v1/public/decks/{deck_id}/follow` | `follow_public_deck_api_v1_public_decks__deck_id__follow_put` |
| `GET` | `/api/v1/public/games` | `browse_public_games_api_v1_public_games_get` |
| `GET` | `/api/v1/public/games/{game_id}` | `view_public_game_api_v1_public_games__game_id__get` |
| `POST` | `/api/v1/public/games/{game_id}/watch` | `watch_public_game_api_v1_public_games__game_id__watch_post` |
| `GET` | `/api/v1/public/rooms` | `public_rooms_api_v1_public_rooms_get` |
| `POST` | `/api/v1/public/rooms/{room_id}/join` | `join_public_api_v1_public_rooms__room_id__join_post` |
| `GET` | `/api/v1/replay-clips/{clip_id}` | `read_replay_clip_api_v1_replay_clips__clip_id__get` |
| `POST` | `/api/v1/replay-clips/{clip_id}/consent` | `consent_replay_clip_api_v1_replay_clips__clip_id__consent_post` |
| `POST` | `/api/v1/replay-clips/{clip_id}/dry-delivery` | `dry_run_replay_delivery_api_v1_replay_clips__clip_id__dry_delivery_post` |
| `POST` | `/api/v1/replay-playlists/open-shared` | `open_shared_playlist_api_v1_replay_playlists_open_shared_post` |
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
| `PUT` | `/api/v1/rooms/{room_id}/join-requests/{request_id}` | `review_join_request_api_v1_rooms__room_id__join_requests__request_id__put` |
| `DELETE` | `/api/v1/rooms/{room_id}/membership` | `leave_room_api_v1_rooms__room_id__membership_delete` |
| `GET` | `/api/v1/rooms/{room_id}/online-players` | `online_players_api_v1_rooms__room_id__online_players_get` |
| `POST` | `/api/v1/rooms/{room_id}/player-invites` | `invite_player_api_v1_rooms__room_id__player_invites_post` |
| `POST` | `/api/v1/rooms/{room_id}/playgroups/{playgroup_id}/invite` | `invite_playgroup_api_v1_rooms__room_id__playgroups__playgroup_id__invite_post` |
| `POST` | `/api/v1/rooms/{room_id}/replace` | `replace_room_api_v1_rooms__room_id__replace_post` |
| `PUT` | `/api/v1/rooms/{room_id}/rule-zero` | `update_rule_zero_api_v1_rooms__room_id__rule_zero_put` |
| `DELETE` | `/api/v1/rooms/{room_id}/seats/{seat}` | `remove_room_seat_api_v1_rooms__room_id__seats__seat__delete` |
| `PUT` | `/api/v1/rooms/{room_id}/spectator-delay` | `update_spectator_delay_api_v1_rooms__room_id__spectator_delay_put` |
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
