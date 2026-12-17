---
title: "Generated protocol inventory"
status: "generated"
authoritative_source: "server FastAPI OpenAPI output and versioned schemas/*.json"
verified: "d9d2b8491e2b20d630a7fa55247beab9f797dec0eef30c03cc54c19e4359da15"
audience: "client, server, and protocol contributors"
maintenance: "generated"
generated_source: "coverage/protocol-inventory.json"
generation_command: ".\.venv\Scripts\python.exe scripts\update_protocol_reference.py --write"
---

# Generated protocol inventory

Source fingerprint: `202dfbfc3f0597f090b2f3ba81fd9818759b0605b7e0e03656cde1e5779e3327`

## Current top-level state

- API title: `Null Priority Server`
- API version: `0.9.0`
- HTTP operations: `254`
- WebSocket routes: `1`
- Versioned schemas: `17`

## Top blockers

- None detected by the inventory generator.

## HTTP operations

| Method | Path | Operation ID |
| --- | --- | --- |
| `GET` | `/api/v1/admin` | `administration_api_v1_admin_get` |
| `GET` | `/api/v1/admin/accounts/{account_id}/grants` | `read_grants_api_v1_admin_accounts__account_id__grants_get` |
| `POST` | `/api/v1/admin/accounts/{account_id}/{action}` | `administer_account_api_v1_admin_accounts__account_id___action__post` |
| `GET` | `/api/v1/admin/analytics` | `admin_analytics_api_v1_admin_analytics_get` |
| `GET` | `/api/v1/admin/artwork/templates` | `list_managed_templates_api_v1_admin_artwork_templates_get` |
| `POST` | `/api/v1/admin/artwork/templates/approve` | `approve_collection_api_v1_admin_artwork_templates_approve_post` |
| `POST` | `/api/v1/admin/artwork/templates/discard-all` | `discard_collection_api_v1_admin_artwork_templates_discard_all_post` |
| `POST` | `/api/v1/admin/artwork/templates/queue` | `generate_drafts_api_v1_admin_artwork_templates_queue_post` |
| `POST` | `/api/v1/admin/artwork/templates/queue/stop` | `stop_generation_api_v1_admin_artwork_templates_queue_stop_post` |
| `GET` | `/api/v1/admin/artwork/templates/source/{oracle}/{face}` | `source_fields_api_v1_admin_artwork_templates_source__oracle___face__get` |
| `PUT` | `/api/v1/admin/artwork/templates/{template}` | `save_template_api_v1_admin_artwork_templates__template__put` |
| `POST` | `/api/v1/admin/artwork/templates/{template}/approve` | `approve_template_api_v1_admin_artwork_templates__template__approve_post` |
| `POST` | `/api/v1/admin/artwork/templates/{template}/discard` | `discard_template_api_v1_admin_artwork_templates__template__discard_post` |
| `PUT` | `/api/v1/admin/artwork/templates/{template}/draft` | `replace_draft_api_v1_admin_artwork_templates__template__draft_put` |
| `PUT` | `/api/v1/admin/artwork/templates/{template}/draft/recipe` | `stage_draft_recipe_api_v1_admin_artwork_templates__template__draft_recipe_put` |
| `GET` | `/api/v1/admin/artwork/templates/{template}/draft/{digest}` | `draft_preview_api_v1_admin_artwork_templates__template__draft__digest__get` |
| `GET` | `/api/v1/admin/artwork/templates/{template}/draft/{digest}/thumbnail` | `draft_thumbnail_api_v1_admin_artwork_templates__template__draft__digest__thumbnail_get` |
| `GET` | `/api/v1/admin/dashboard` | `admin_dashboard_api_v1_admin_dashboard_get` |
| `GET` | `/api/v1/admin/game-performance` | `games_api_v1_admin_game_performance_get` |
| `GET` | `/api/v1/admin/game-performance/{game_id}` | `breakdown_api_v1_admin_game_performance__game_id__get` |
| `PUT` | `/api/v1/admin/grants` | `edit_grant_api_v1_admin_grants_put` |
| `GET` | `/api/v1/admin/matches` | `matches_api_v1_admin_matches_get` |
| `GET` | `/api/v1/admin/matches/{game_id}` | `read_match_api_v1_admin_matches__game_id__get` |
| `DELETE` | `/api/v1/admin/roles/{role_id}` | `remove_role_api_v1_admin_roles__role_id__delete` |
| `PUT` | `/api/v1/admin/roles/{role_id}` | `edit_role_api_v1_admin_roles__role_id__put` |
| `PUT` | `/api/v1/admin/site-controls` | `site_controls_api_v1_admin_site_controls_put` |
| `GET` | `/api/v1/ai-games` | `ai_games_api_v1_ai_games_get` |
| `GET` | `/api/v1/artwork/templates` | `list_public_templates_api_v1_artwork_templates_get` |
| `GET` | `/api/v1/artwork/templates/recipe-catalog` | `recipe_catalog_api_v1_artwork_templates_recipe_catalog_get` |
| `GET` | `/api/v1/artwork/templates/{template}/{digest}.png` | `public_preview_api_v1_artwork_templates__template___digest__png_get` |
| `GET` | `/api/v1/auth/discord/callback` | `complete_discord_sign_in_api_v1_auth_discord_callback_get` |
| `POST` | `/api/v1/auth/discord/start` | `begin_discord_sign_in_api_v1_auth_discord_start_post` |
| `POST` | `/api/v1/auth/logout` | `sign_out_api_v1_auth_logout_post` |
| `GET` | `/api/v1/auth/providers` | `authentication_providers_api_v1_auth_providers_get` |
| `POST` | `/api/v1/bug-reports` | `bug_report_api_v1_bug_reports_post` |
| `GET` | `/api/v1/cards/reference` | `card_reference_api_v1_cards_reference_get` |
| `GET` | `/api/v1/cards/{oracle_prefix}/image` | `card_image_api_v1_cards__oracle_prefix__image_get` |
| `GET` | `/api/v1/games/{game_id}` | `inspect_game_api_v1_games__game_id__get` |
| `POST` | `/api/v1/games/{game_id}/abandon` | `abandon_game_api_v1_games__game_id__abandon_post` |
| `GET` | `/api/v1/games/{game_id}/artwork/image` | `image_api_v1_games__game_id__artwork_image_get` |
| `GET` | `/api/v1/games/{game_id}/artwork/mine` | `mine_api_v1_games__game_id__artwork_mine_get` |
| `GET` | `/api/v1/games/{game_id}/artwork/preload` | `preload_api_v1_games__game_id__artwork_preload_get` |
| `PUT` | `/api/v1/games/{game_id}/artwork/selection` | `select_api_v1_games__game_id__artwork_selection_put` |
| `GET` | `/api/v1/games/{game_id}/artwork/status` | `status_api_v1_games__game_id__artwork_status_get` |
| `GET` | `/api/v1/games/{game_id}/chat` | `read_chat_api_v1_games__game_id__chat_get` |
| `POST` | `/api/v1/games/{game_id}/chat` | `send_chat_api_v1_games__game_id__chat_post` |
| `PATCH` | `/api/v1/games/{game_id}/codex-seats/{seat}/speed` | `game_speed_api_v1_games__game_id__codex_seats__seat__speed_patch` |
| `POST` | `/api/v1/games/{game_id}/commands` | `submit_command_api_v1_games__game_id__commands_post` |
| `POST` | `/api/v1/games/{game_id}/decision-bookmarks` | `bookmark_decision_api_v1_games__game_id__decision_bookmarks_post` |
| `GET` | `/api/v1/games/{game_id}/deck-primers` | `game_deck_primers_api_v1_games__game_id__deck_primers_get` |
| `GET` | `/api/v1/games/{game_id}/emotes` | `table_emotes_api_v1_games__game_id__emotes_get` |
| `POST` | `/api/v1/games/{game_id}/emotes` | `send_table_emote_api_v1_games__game_id__emotes_post` |
| `GET` | `/api/v1/games/{game_id}/events` | `public_game_events_api_v1_games__game_id__events_get` |
| `GET` | `/api/v1/games/{game_id}/events/history` | `public_game_event_history_api_v1_games__game_id__events_history_get` |
| `GET` | `/api/v1/games/{game_id}/loop-shortcut` | `loop_shortcut_status_api_v1_games__game_id__loop_shortcut_get` |
| `POST` | `/api/v1/games/{game_id}/loop-shortcut` | `respond_to_loop_shortcut_api_v1_games__game_id__loop_shortcut_post` |
| `GET` | `/api/v1/games/{game_id}/my-deck` | `submitted_deck_api_v1_games__game_id__my_deck_get` |
| `GET` | `/api/v1/games/{game_id}/priority-holds` | `read_priority_holds_api_v1_games__game_id__priority_holds_get` |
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
| `GET` | `/api/v1/games/{game_id}/rewind` | `rewind_choices_api_v1_games__game_id__rewind_get` |
| `POST` | `/api/v1/games/{game_id}/rewind` | `propose_rewind_api_v1_games__game_id__rewind_post` |
| `POST` | `/api/v1/games/{game_id}/rewind/vote` | `vote_rewind_api_v1_games__game_id__rewind_vote_post` |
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
| `GET` | `/api/v1/games/{game_id}/table-talk` | `table_talk_api_v1_games__game_id__table_talk_get` |
| `POST` | `/api/v1/games/{game_id}/table-talk` | `send_table_talk_api_v1_games__game_id__table_talk_post` |
| `POST` | `/api/v1/games/{game_id}/turn-clock` | `change_turn_clock_api_v1_games__game_id__turn_clock_post` |
| `POST` | `/api/v1/guests` | `create_guest_api_v1_guests_post` |
| `GET` | `/api/v1/health` | `health_api_v1_health_get` |
| `GET` | `/api/v1/local-print` | `local_print_status_api_v1_local_print_get` |
| `POST` | `/api/v1/local-print/authorize` | `authorize_local_print_api_v1_local_print_authorize_post` |
| `POST` | `/api/v1/local-print/continue` | `confirm_test_sheet_api_v1_local_print_continue_post` |
| `POST` | `/api/v1/local-print/end` | `end_local_print_api_v1_local_print_end_post` |
| `POST` | `/api/v1/local-print/side` | `print_side_api_v1_local_print_side_post` |
| `GET` | `/api/v1/me` | `me_api_v1_me_get` |
| `POST` | `/api/v1/me/card-names` | `suggest_card_names_api_v1_me_card_names_post` |
| `GET` | `/api/v1/me/decision-bookmarks` | `my_decision_bookmarks_api_v1_me_decision_bookmarks_get` |
| `POST` | `/api/v1/me/deck-editor/check` | `check_list_api_v1_me_deck_editor_check_post` |
| `GET` | `/api/v1/me/deck-editor/codex` | `codex_options_api_v1_me_deck_editor_codex_get` |
| `POST` | `/api/v1/me/deck-editor/codex/build` | `codex_build_api_v1_me_deck_editor_codex_build_post` |
| `GET` | `/api/v1/me/deck-editor/codex/jobs/active` | `active_codex_deck_job_api_v1_me_deck_editor_codex_jobs_active_get` |
| `GET` | `/api/v1/me/deck-editor/codex/jobs/{job_id}` | `codex_deck_job_status_api_v1_me_deck_editor_codex_jobs__job_id__get` |
| `GET` | `/api/v1/me/deck-editor/codex/models` | `codex_deck_models_api_v1_me_deck_editor_codex_models_get` |
| `POST` | `/api/v1/me/deck-editor/codex/{purpose}` | `codex_advice_api_v1_me_deck_editor_codex__purpose__post` |
| `POST` | `/api/v1/me/deck-editor/import` | `import_list_api_v1_me_deck_editor_import_post` |
| `GET` | `/api/v1/me/deck-editor/printings` | `deck_editor_printings_api_v1_me_deck_editor_printings_get` |
| `GET` | `/api/v1/me/deck-editor/search` | `search_cards_api_v1_me_deck_editor_search_get` |
| `DELETE` | `/api/v1/me/deck-editor/share/{deck_id}` | `revoke_share_api_v1_me_deck_editor_share__deck_id__delete` |
| `GET` | `/api/v1/me/deck-editor/share/{deck_id}` | `share_status_api_v1_me_deck_editor_share__deck_id__get` |
| `POST` | `/api/v1/me/deck-editor/share/{deck_id}` | `create_share_api_v1_me_deck_editor_share__deck_id__post` |
| `POST` | `/api/v1/me/deck-editor/tokens` | `related_tokens_api_v1_me_deck_editor_tokens_post` |
| `GET` | `/api/v1/me/deck-follows` | `followed_decks_api_v1_me_deck_follows_get` |
| `GET` | `/api/v1/me/deck-follows/{lineage_id}/revisions/{revision_id}` | `followed_revision_api_v1_me_deck_follows__lineage_id__revisions__revision_id__get` |
| `POST` | `/api/v1/me/deck-follows/{lineage_id}/revisions/{revision_id}/copy` | `copy_followed_revision_api_v1_me_deck_follows__lineage_id__revisions__revision_id__copy_post` |
| `GET` | `/api/v1/me/deck-likes` | `liked_decks_api_v1_me_deck_likes_get` |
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
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/discard-drafts` | `discard_card_drafts_api_v1_me_decks__deck_id__artwork_candidates_discard_drafts_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/feedback` | `feedback_candidate_api_v1_me_decks__deck_id__artwork_candidates_feedback_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/generate` | `generate_candidate_api_v1_me_decks__deck_id__artwork_candidates_generate_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/import` | `upload_api_v1_me_decks__deck_id__artwork_candidates_import_post` |
| `DELETE` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}` | `remove_api_v1_me_decks__deck_id__artwork_candidates__candidate__delete` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/before` | `before_image_api_v1_me_decks__deck_id__artwork_candidates__candidate__before_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/image` | `candidate_image_api_v1_me_decks__deck_id__artwork_candidates__candidate__image_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/layers` | `layer_index_api_v1_me_decks__deck_id__artwork_candidates__candidate__layers_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/layers/{role}` | `layer_image_api_v1_me_decks__deck_id__artwork_candidates__candidate__layers__role__get` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/lettering` | `studio_lettering_api_v1_me_decks__deck_id__artwork_candidates__candidate__lettering_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/lettering` | `finish_lettering_api_v1_me_decks__deck_id__artwork_candidates__candidate__lettering_put` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/retry` | `retry_api_v1_me_decks__deck_id__artwork_candidates__candidate__retry_post` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/review` | `review_api_v1_me_decks__deck_id__artwork_candidates__candidate__review_put` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/candidates/{candidate}/status` | `generation_status_api_v1_me_decks__deck_id__artwork_candidates__candidate__status_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/faces/{oracle}/{face}` | `read_face_api_v1_me_decks__deck_id__artwork_faces__oracle___face__get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/publication` | `change_publication_api_v1_me_decks__deck_id__artwork_publication_put` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/recipes` | `read_api_v1_me_decks__deck_id__artwork_recipes_get` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/recipes/analyze` | `analyze_style_api_v1_me_decks__deck_id__artwork_recipes_analyze_post` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/recipes/assignment` | `assign_recipe_api_v1_me_decks__deck_id__artwork_recipes_assignment_put` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/recipes/ingredients` | `add_ingredient_api_v1_me_decks__deck_id__artwork_recipes_ingredients_post` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/recipes/queue` | `recipe_queue_status_api_v1_me_decks__deck_id__artwork_recipes_queue_get` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/recipes/queue` | `start_recipe_queue_api_v1_me_decks__deck_id__artwork_recipes_queue_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/recipes/queue/stop` | `stop_recipe_queue_api_v1_me_decks__deck_id__artwork_recipes_queue_stop_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/recipes/saved` | `save_recipe_api_v1_me_decks__deck_id__artwork_recipes_saved_post` |
| `DELETE` | `/api/v1/me/decks/{deck_id}/artwork/recipes/{kind}/{item}` | `remove_item_api_v1_me_decks__deck_id__artwork_recipes__kind___item__delete` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/recover-previous` | `recover_api_v1_me_decks__deck_id__artwork_recover_previous_post` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/revisions` | `create_revision_api_v1_me_decks__deck_id__artwork_revisions_post` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/revisions/{revision}/faces/{oracle}/{face}/image` | `revision_image_api_v1_me_decks__deck_id__artwork_revisions__revision__faces__oracle___face__image_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/selection` | `select_revision_api_v1_me_decks__deck_id__artwork_selection_put` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/selection/edited-face` | `replace_selected_face_api_v1_me_decks__deck_id__artwork_selection_edited_face_put` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/selection/face` | `select_face_artwork_api_v1_me_decks__deck_id__artwork_selection_face_put` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/selection/ready-drafts` | `apply_ready_artwork_api_v1_me_decks__deck_id__artwork_selection_ready_drafts_put` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/storage` | `review_storage_api_v1_me_decks__deck_id__artwork_storage_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/storage/archive` | `download_artwork_archive_api_v1_me_decks__deck_id__artwork_storage_archive_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/storage/candidates/{candidate}` | `keep_artwork_candidate_api_v1_me_decks__deck_id__artwork_storage_candidates__candidate__put` |
| `POST` | `/api/v1/me/decks/{deck_id}/artwork/storage/remove-unused` | `remove_unused_api_v1_me_decks__deck_id__artwork_storage_remove_unused_post` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/theme` | `save_theme_api_v1_me_decks__deck_id__artwork_theme_put` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/theme/direction` | `read_api_v1_me_decks__deck_id__artwork_theme_direction_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/theme/direction/guide` | `save_guide_api_v1_me_decks__deck_id__artwork_theme_direction_guide_put` |
| `DELETE` | `/api/v1/me/decks/{deck_id}/artwork/theme/direction/reference` | `remove_reference_api_v1_me_decks__deck_id__artwork_theme_direction_reference_delete` |
| `GET` | `/api/v1/me/decks/{deck_id}/artwork/theme/direction/reference` | `read_reference_api_v1_me_decks__deck_id__artwork_theme_direction_reference_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/artwork/theme/direction/reference` | `save_reference_api_v1_me_decks__deck_id__artwork_theme_direction_reference_put` |
| `GET` | `/api/v1/me/decks/{deck_id}/performance` | `deck_performance_api_v1_me_decks__deck_id__performance_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/previous-revision` | `previous_revision_api_v1_me_decks__deck_id__previous_revision_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/previous-revision/legality` | `previous_revision_legality_api_v1_me_decks__deck_id__previous_revision_legality_get` |
| `GET` | `/api/v1/me/decks/{deck_id}/primer` | `saved_primer_api_v1_me_decks__deck_id__primer_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/primer` | `save_primer_api_v1_me_decks__deck_id__primer_put` |
| `GET` | `/api/v1/me/decks/{deck_id}/reviews` | `saved_deck_reviews_api_v1_me_decks__deck_id__reviews_get` |
| `PUT` | `/api/v1/me/decks/{deck_id}/reviews/{review_id}/decision` | `deck_review_decision_api_v1_me_decks__deck_id__reviews__review_id__decision_put` |
| `POST` | `/api/v1/me/decks/{deck_id}/reviews/{review_id}/proposal` | `staged_review_proposal_api_v1_me_decks__deck_id__reviews__review_id__proposal_post` |
| `GET` | `/api/v1/me/games` | `recent_games_api_v1_me_games_get` |
| `DELETE` | `/api/v1/me/invites/{invite_id}` | `dismiss_invite_api_v1_me_invites__invite_id__delete` |
| `POST` | `/api/v1/me/invites/{invite_id}/accept` | `accept_invite_api_v1_me_invites__invite_id__accept_post` |
| `GET` | `/api/v1/me/permissions` | `my_permissions_api_v1_me_permissions_get` |
| `GET` | `/api/v1/me/practice` | `owner_practice_api_v1_me_practice_get` |
| `POST` | `/api/v1/me/practice/learn/{lesson}` | `guided_game_api_v1_me_practice_learn__lesson__post` |
| `POST` | `/api/v1/me/practice/learn/{lesson}/prepare` | `prepare_position_api_v1_me_practice_learn__lesson__prepare_post` |
| `POST` | `/api/v1/me/practice/setups` | `new_practice_setup_api_v1_me_practice_setups_post` |
| `POST` | `/api/v1/me/practice/setups/{setup_id}/start` | `start_practice_api_v1_me_practice_setups__setup_id__start_post` |
| `POST` | `/api/v1/me/presence` | `presence_api_v1_me_presence_post` |
| `GET` | `/api/v1/me/profile` | `player_profile_api_v1_me_profile_get` |
| `GET` | `/api/v1/me/profile/community` | `community_api_v1_me_profile_community_get` |
| `DELETE` | `/api/v1/me/profile/friends/{friendship_id}` | `remove_friend_api_v1_me_profile_friends__friendship_id__delete` |
| `PUT` | `/api/v1/me/profile/friends/{friendship_id}/accept` | `accept_friend_api_v1_me_profile_friends__friendship_id__accept_put` |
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
| `PUT` | `/api/v1/profiles/{profile_id}/friend` | `request_friend_api_v1_profiles__profile_id__friend_put` |
| `GET` | `/api/v1/public/decks` | `public_decks_api_v1_public_decks_get` |
| `GET` | `/api/v1/public/decks/{deck_id}` | `public_deck_api_v1_public_decks__deck_id__get` |
| `GET` | `/api/v1/public/decks/{deck_id}/artwork` | `published_faces_api_v1_public_decks__deck_id__artwork_get` |
| `GET` | `/api/v1/public/decks/{deck_id}/artwork/{token}/faces/{oracle}/{face}/image` | `published_image_api_v1_public_decks__deck_id__artwork__token__faces__oracle___face__image_get` |
| `POST` | `/api/v1/public/decks/{deck_id}/copy` | `copy_public_deck_api_v1_public_decks__deck_id__copy_post` |
| `GET` | `/api/v1/public/decks/{deck_id}/export` | `export_deck_api_v1_public_decks__deck_id__export_get` |
| `DELETE` | `/api/v1/public/decks/{deck_id}/follow` | `unfollow_public_deck_api_v1_public_decks__deck_id__follow_delete` |
| `PUT` | `/api/v1/public/decks/{deck_id}/follow` | `follow_public_deck_api_v1_public_decks__deck_id__follow_put` |
| `DELETE` | `/api/v1/public/decks/{deck_id}/like` | `unlike_public_deck_api_v1_public_decks__deck_id__like_delete` |
| `PUT` | `/api/v1/public/decks/{deck_id}/like` | `like_public_deck_api_v1_public_decks__deck_id__like_put` |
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
| `GET` | `/api/v1/rooms/{room_id}/artwork/preload` | `lobby_preload_api_v1_rooms__room_id__artwork_preload_get` |
| `GET` | `/api/v1/rooms/{room_id}/codex-seats` | `options_api_v1_rooms__room_id__codex_seats_get` |
| `PUT` | `/api/v1/rooms/{room_id}/codex-seats/{seat}` | `assign_api_v1_rooms__room_id__codex_seats__seat__put` |
| `PATCH` | `/api/v1/rooms/{room_id}/codex-seats/{seat}/speed` | `room_speed_api_v1_rooms__room_id__codex_seats__seat__speed_patch` |
| `DELETE` | `/api/v1/rooms/{room_id}/deck` | `clear_deck_api_v1_rooms__room_id__deck_delete` |
| `GET` | `/api/v1/rooms/{room_id}/deck` | `submitted_deck_api_v1_rooms__room_id__deck_get` |
| `PUT` | `/api/v1/rooms/{room_id}/deck` | `upload_deck_api_v1_rooms__room_id__deck_put` |
| `POST` | `/api/v1/rooms/{room_id}/invite` | `rotate_room_invite_api_v1_rooms__room_id__invite_post` |
| `PUT` | `/api/v1/rooms/{room_id}/join-requests/{request_id}` | `review_join_request_api_v1_rooms__room_id__join_requests__request_id__put` |
| `DELETE` | `/api/v1/rooms/{room_id}/membership` | `leave_room_api_v1_rooms__room_id__membership_delete` |
| `GET` | `/api/v1/rooms/{room_id}/online-players` | `online_players_api_v1_rooms__room_id__online_players_get` |
| `POST` | `/api/v1/rooms/{room_id}/player-invites` | `invite_player_api_v1_rooms__room_id__player_invites_post` |
| `POST` | `/api/v1/rooms/{room_id}/replace` | `replace_room_api_v1_rooms__room_id__replace_post` |
| `PUT` | `/api/v1/rooms/{room_id}/rule-zero` | `update_rule_zero_api_v1_rooms__room_id__rule_zero_put` |
| `DELETE` | `/api/v1/rooms/{room_id}/seats/{seat}` | `remove_room_seat_api_v1_rooms__room_id__seats__seat__delete` |
| `POST` | `/api/v1/rooms/{room_id}/start` | `start_game_api_v1_rooms__room_id__start_post` |
| `PUT` | `/api/v1/rooms/{room_id}/table-map` | `set_table_map_api_v1_rooms__room_id__table_map_put` |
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
