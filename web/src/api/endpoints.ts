import type { CommandEnvelope, CommandReceipt, ManaPreviewRequest, ManaPreviewResponse } from "../generated/protocol";
import type { EmptyPriorityHolds } from "../tableAutomation";
import type { PriorityPolicyEdit } from "../table/session/priorityHoldPolicy";
import { deckEditorHeaders, request, requestDeckAdvice, requestJson, waitForDeckAdvice } from "./client.ts";
import type { PlayerTableSettings, TablePreferenceChanges } from "./client.ts";
import type { LocalAiSeatInput } from "./types/rooms.ts";
import type {
  ArtworkCarryOutcome,
  CatalogDeckCard,
  ClipAudience,
  CodexDeckInput,
  CodexDeckReview,
  CodexSeatConfiguration,
  CodexSeatInput,
  DeckAdviceModels,
  DeckAdvicePurpose,
  DeckDirectoryFilters,
  DeckEditorPayload,
  DeckImportPreview,
  DeckPerformance,
  DeckPrintingPage,
  DeckPrintingSet,
  DeckSubmission,
  DeckTokenResult,
  DetectedLoop,
  EditableDeckEntry,
  FollowedDeck,
  Friendship,
  GameLifecycle,
  GeneratedDeckPrimer,
  Guest,
  ImportVisibility,
  LoopResponse,
  OnlinePlayer,
  OpposingDeckPrimer,
  PlayerInvitation,
  PlayerProfile,
  PodReadiness,
  PreconDetail,
  PreconListResponse,
  ProfileActivity,
  ProfileFriend,
  ProfileCommunity,
  ProfileSummary,
  ProfileVisibility,
  PublicDeckDetailResponse,
  PublicDeckSummary,
  PublicEventHistoryPage,
  PublicEventPage,
  PublicGame,
  PublicRoom,
  RecentGame,
  ReplayChapterIndex,
  ReplayClipFrame,
  ReplayClipPreview,
  ReviewDecision,
  RewindOptions,
  RewindProposalState,
  Room,
  RoomDeckSource,
  RoomRuleZero,
  RoomStartOptions,
  SavedDeck,
  SavedDeckLegalityComparison,
  SavedDeckPrimer,
  SavedDeckReview,
  SavedDeckWorkspace,
  SavedRevisionPair,
  StagedDeckReview,
  SubmittedDeckEditor,
  SystemStatus,
  TableVisibility,
  WorkspaceDeck,
  WorkspaceDeckCheck,
  WorkspaceDeckInput,
  WorkspaceDeckOrigin,
  WorkspaceDeckSave,
} from "./types.ts";

type DiscordSocialSettings = {
  offline_invites: boolean;
  friend_requests: boolean;
  notifications_enabled: boolean;
  available: boolean;
  private_notices: boolean;
};

export type SessionRestore = boolean | `${"invitation" | "friend-request"}:${string}`;

export const api = {
  reportBug: (report: { report_id: string; game_id?: string; room_id?: string; context?: { section: string; view?: string; display: string; viewport: string; observed_at: string }; title: string; description: string; client_build: string }) =>
    request<{ report_id: string; status: "queued" }>("/api/v1/bug-reports", {
      method: "POST", body: JSON.stringify(report),
    }),
  rewindOptions: (game: string, offset: number, signal: AbortSignal) => request<RewindOptions>(
    "/api/v1/games/" + encodeURIComponent(game) + "/rewind?offset=" + offset, { signal, cache: "no-store" }),
  proposeRewind: (game: string, revision: number, command: number) => request<{ proposal: RewindProposalState }>(
    "/api/v1/games/" + encodeURIComponent(game) + "/rewind", {
      method: "POST", body: JSON.stringify({ revision, command }),
    }),
  voteRewind: (game: string, proposal_id: string, approve: boolean) => request<{ proposal: RewindProposalState }>(
    "/api/v1/games/" + encodeURIComponent(game) + "/rewind/vote", {
      method: "POST", body: JSON.stringify({ proposal_id, approve }),
    }),
  system: () => request<SystemStatus>("/api/v1/system"),
  me: (restore: SessionRestore = false) => request<{ guest: Guest; restored_guest?: boolean }>("/api/v1/me", {
    cache: "no-store",
    headers: { "X-Commander-Restore": typeof restore === "string" ? restore : restore ? "1" : "0" },
  }),
  signOut: () => request<{ signed_out: boolean }>("/api/v1/auth/logout", { method: "POST" }),
  replayChapters: (gameId: string, signal?: AbortSignal) =>
    request<ReplayChapterIndex>("/api/v1/games/" + encodeURIComponent(gameId) + "/replay-chapters", { cache: "no-store", signal }),
  makeReplayClip: (gameId: string, draft: {
    first_command: number; last_command: number; audience: ClipAudience; expires_minutes: number; consent: boolean;
  }) => request<ReplayClipPreview>("/api/v1/games/" + encodeURIComponent(gameId) + "/replay-clips", {
    method: "POST", body: JSON.stringify(draft),
  }),
  replayClip: (clipId: string) => request<ReplayClipPreview>(
    "/api/v1/replay-clips/" + encodeURIComponent(clipId), { cache: "no-store" },
  ),
  consentReplayClip: (clipId: string, consent: boolean) => requestJson<ReplayClipPreview>(
    "/api/v1/replay-clips/" + encodeURIComponent(clipId) + "/consent", "POST", { consent }
  ),
  dryReplayDelivery: (clipId: string) => requestJson<{ mode: "dry_run"; frames: ReplayClipFrame[] }>(
    "/api/v1/replay-clips/" + encodeURIComponent(clipId) + "/dry-delivery", "POST", {}
  ),
  authenticationProviders: () => request<Partial<Record<"discord" | "google" | "apple" | "email", boolean>>>("/api/v1/auth/providers", { cache: "no-store" }),
  beginDiscordSignIn: (linkCurrent: boolean) => request<{ authorization_url: string }>("/api/v1/auth/discord/start", {
    method: "POST", body: JSON.stringify({ link_current: linkCurrent }),
  }),
  tableSettings: () => request<PlayerTableSettings>("/api/v1/me/table-preferences", { cache: "no-store" }),
  updateTableSettings: (guestId: string, changes: TablePreferenceChanges) =>
    requestJson<PlayerTableSettings>("/api/v1/me/table-preferences", "PATCH",
  { guest_id: guestId, ...changes }, { keepalive: true }),
  savedDecks: (signal?: AbortSignal) => request<{ decks: SavedDeck[] }>("/api/v1/me/decks", { signal }),
  publicDecks: (filters: URLSearchParams, signal: AbortSignal) =>
    request<{ decks: PublicDeckSummary[]; has_more: boolean; filters?: DeckDirectoryFilters }>(
      "/api/v1/public/decks?" + filters, { cache: "no-store", signal },
    ),
  publicDeck: (deckId: string, signal?: AbortSignal) =>
    request<PublicDeckDetailResponse>("/api/v1/public/decks/" + encodeURIComponent(deckId) + "?workspace=true", { cache: "no-store", signal }),
  setPublicDeckFollow: (deckId: string, following: boolean) =>
    request<{ following: boolean }>("/api/v1/public/decks/" + encodeURIComponent(deckId) + "/follow", {
      method: following ? "PUT" : "DELETE",
    }),
  setPublicDeckLike: (deckId: string, liked: boolean) =>
    request<{ liked: boolean }>("/api/v1/public/decks/" + encodeURIComponent(deckId) + "/like", {
      method: liked ? "PUT" : "DELETE",
    }),
  likedDecks: (signal?: AbortSignal) => request<{ decks: FollowedDeck[] }>("/api/v1/me/deck-likes", { cache: "no-store", signal }),
  followedDecks: (signal?: AbortSignal) => request<{ decks: FollowedDeck[] }>("/api/v1/me/deck-follows", { cache: "no-store", signal }),
  copyPublicDeck: (deckId: string) =>
    request<{ deck: SavedDeck }>("/api/v1/public/decks/" + encodeURIComponent(deckId) + "/copy", { method: "POST" }),
  precons: (filters?: URLSearchParams, signal?: AbortSignal) =>
    request<PreconListResponse>(
      "/api/v1/precons" + (filters && filters.toString() ? "?" + filters.toString() : ""),
      { cache: "no-store", signal },
    ),
  precon: (preconId: string, signal?: AbortSignal) =>
    request<PreconDetail>("/api/v1/precons/" + encodeURIComponent(preconId), { cache: "no-store", signal }),
  copyPrecon: (preconId: string, name?: string) =>
    request<{ deck: SavedDeck }>("/api/v1/precons/" + encodeURIComponent(preconId) + "/copy", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(name?.trim() ? { name: name.trim() } : {}),
    }),
  deckPerformance: (deckId: string, signal: AbortSignal) => request<DeckPerformance>(
    "/api/v1/me/decks/" + encodeURIComponent(deckId) + "/performance", { signal, cache: "no-store" },
  ),
  previousDeckRevision: (deckId: string, signal: AbortSignal) =>
    request<SavedRevisionPair>(
      "/api/v1/me/decks/" + encodeURIComponent(deckId) + "/previous-revision?workspace=true", { cache: "no-store", signal },
    ),
  previousDeckLegality: (deckId: string, signal: AbortSignal) =>
    request<{ comparison: SavedDeckLegalityComparison | null }>(
      "/api/v1/me/decks/" + encodeURIComponent(deckId) + "/previous-revision/legality", { cache: "no-store", signal },
    ),
  savedDeck: (deckId: string, signal?: AbortSignal) => request<DeckEditorPayload>(
    `/api/v1/me/decks/${encodeURIComponent(deckId)}`, { signal },
  ),
  savedDeckWorkspace: (deckId: string, signal?: AbortSignal) => request<SavedDeckWorkspace>(
    `/api/v1/me/decks/${encodeURIComponent(deckId)}?workspace=true`, { cache: "no-store", signal },
  ),
  searchDeckCards: (query: string, signal?: AbortSignal) => request<{ cards: CatalogDeckCard[] }>(
    `/api/v1/me/deck-editor/search?${new URLSearchParams({ query })}`, { signal },
  ),
  saveDeckDraft: (draft: WorkspaceDeckSave) => request<{ deck: SavedDeck; definition: WorkspaceDeck; artwork_carry?: ArtworkCarryOutcome }>("/api/v1/me/decks/draft", {
    method: "POST", body: JSON.stringify(draft),
  }),
  deckShare: (deckId: string, signal: AbortSignal) => request<{ active: boolean }>(
    `/api/v1/me/deck-editor/share/${encodeURIComponent(deckId)}`, { signal, cache: "no-store" },
  ),
  updateDeckShare: (deckId: string, active: boolean) => request<{ active: boolean; path?: string }>(
    `/api/v1/me/deck-editor/share/${encodeURIComponent(deckId)}`, { method: active ? "POST" : "DELETE" },
  ),
  deckPrimer: (deckId: string, signal?: AbortSignal) =>
    request<SavedDeckPrimer>(`/api/v1/me/decks/${encodeURIComponent(deckId)}/primer`, { signal, cache: "no-store" }),
  saveDeckPrimer: (deckId: string, primer: SavedDeckPrimer) =>
    requestJson<SavedDeckPrimer>(`/api/v1/me/decks/${encodeURIComponent(deckId)}/primer`, "PUT", primer),
  opposingDeckPrimers: (gameId: string, signal?: AbortSignal) =>
    request<{ primers: OpposingDeckPrimer[] }>(`/api/v1/games/${encodeURIComponent(gameId)}/deck-primers`, { signal, cache: "no-store" }),
  deckCodexAccess: (signal?: AbortSignal) =>
    request<{ review: boolean; primer: boolean }>("/api/v1/me/deck-editor/codex", { signal, cache: "no-store" }),
  savedDeckReviews: (deckId: string, offset: number, signal?: AbortSignal) =>
    request<{ reviews: SavedDeckReview[]; next_offset: number | null }>(
      `/api/v1/me/decks/${encodeURIComponent(deckId)}/reviews?offset=${offset}`, { signal, cache: "no-store" }),
  decideDeckReview: (deckId: string, reviewId: string, index: number, decision: ReviewDecision | null) =>
    requestJson<{ decisions: Record<string, ReviewDecision> }>(
      `/api/v1/me/decks/${encodeURIComponent(deckId)}/reviews/${encodeURIComponent(reviewId)}/decision`,
      "PUT", { package: index, decision }),
  stageDeckReview: (deckId: string, reviewId: string, applyAll = false) =>
    requestJson<StagedDeckReview>(
      `/api/v1/me/decks/${encodeURIComponent(deckId)}/reviews/${encodeURIComponent(reviewId)}/proposal` +
      (applyAll ? "?apply_all=true" : ""), "POST", {}),
  activeDeckAdvice: (deckId: string | undefined, signal?: AbortSignal) =>
    request<{ jobs: { job_id: string; purpose: DeckAdvicePurpose; primer_draft_key?: string }[] }>(
      "/api/v1/me/deck-editor/codex/jobs/active" + (deckId ? "?deck_id=" + encodeURIComponent(deckId) : ""),
      { signal, cache: "no-store", headers: deckEditorHeaders() },
    ),
  deckAdviceModels: (signal?: AbortSignal) =>
    request<DeckAdviceModels>("/api/v1/me/deck-editor/codex/models", { signal, cache: "no-store" }),
  waitForDeckAdvice,
  requestDeckReview: (draft: CodexDeckInput, signal?: AbortSignal) =>
    requestDeckAdvice<CodexDeckReview>("review", draft, signal),
  generateDeckPrimer: (draft: CodexDeckInput, signal?: AbortSignal) =>
    requestDeckAdvice<GeneratedDeckPrimer>("primer", draft, signal),
  previewDeckImport: (body: { name: string; text?: string; source_url?: string;
    entries?: EditableDeckEntry[]; origin?: WorkspaceDeckOrigin }) => requestJson<DeckImportPreview>("/api/v1/me/deck-editor/import", "POST", body),
  checkWorkspaceDeck: (draft: WorkspaceDeckInput, signal?: AbortSignal, coverage = false) =>
    request<WorkspaceDeckCheck>("/api/v1/me/deck-editor/check" + (coverage ? "?coverage=true" : ""), {
      method: "POST", body: JSON.stringify(draft), signal,
    }),
  deleteSavedDeck: (deckId: string) => request<{ deleted: boolean }>(
    `/api/v1/me/decks/${encodeURIComponent(deckId)}`, { method: "DELETE" },
  ),
  deckTokens: (names: readonly string[], signal?: AbortSignal) =>
    requestJson<DeckTokenResult>("/api/v1/me/deck-editor/tokens", "POST", { names }, { signal }),
  deckPrintings: (name: string, page: number, includeOtherLanguages: boolean, signal?: AbortSignal, setCode = "", tokenOracleId?: string) =>
    request<DeckPrintingPage>(
      "/api/v1/me/deck-editor/printings?" + new URLSearchParams({
        name, page: String(page), include_other_languages: String(includeOtherLanguages),
        ...(setCode ? { set_code: setCode } : {}),
        ...(tokenOracleId ? { token_oracle_id: tokenOracleId } : {}),
      }), { signal },
    ),
  deckPrintingSets: (name: string, includeOtherLanguages: boolean, signal?: AbortSignal, tokenOracleId?: string) =>
    request<{ sets: DeckPrintingSet[] }>(
      "/api/v1/me/deck-editor/printings?" + new URLSearchParams({
        name, sets_only: "true", include_other_languages: String(includeOtherLanguages),
        ...(tokenOracleId ? { token_oracle_id: tokenOracleId } : {}),
      }), { signal },
    ),
  recentGames: (signal?: AbortSignal, availability: "summary" | "verified" = "verified") =>
    request<{ games: RecentGame[] }>("/api/v1/me/games" + (availability === "summary" ? "?availability=summary" : ""), { signal }),
  profile: (signal?: AbortSignal, availability: "summary" | "verified" = "verified") => request<PlayerProfile>(
    "/api/v1/me/profile" + (availability === "summary" ? "?availability=summary" : ""), { cache: "no-store", signal },
  ),
  profileCommunity: (signal?: AbortSignal) =>
    request<ProfileCommunity>("/api/v1/me/profile/community", { cache: "no-store", signal }),
  setProfileVisibility: (visible: boolean) =>
    requestJson<{ profile: ProfileVisibility }>("/api/v1/me/profile/visibility", "PATCH", { public: visible }),
  discoverProfiles: (query: string, signal?: AbortSignal) =>
    request<{ profiles: ProfileSummary[] }>("/api/v1/profiles?" + new URLSearchParams({ q: query }), {
      cache: "no-store", signal,
    }),
  publicProfile: (id: string, signal?: AbortSignal) =>
    request<{ profile: ProfileSummary; activity: ProfileActivity }>("/api/v1/profiles/" + encodeURIComponent(id), {
      cache: "no-store", signal,
    }),
  followProfile: (id: string, follow: boolean) =>
    request<{ following: boolean }>("/api/v1/profiles/" + encodeURIComponent(id) + "/follow", {
      method: follow ? "PUT" : "DELETE",
    }),
  requestFriend: (id: string) => request<{ friendship: Friendship }>(
    "/api/v1/profiles/" + encodeURIComponent(id) + "/friend", { method: "PUT" },
  ),
  acceptFriend: (id: string) => request<{ friendship: Friendship }>(
    "/api/v1/me/profile/friends/" + encodeURIComponent(id) + "/accept", { method: "PUT" },
  ),
  removeFriend: (id: string, expected?: Friendship["status"]) => request<{ friendship: null }>(
    "/api/v1/me/profile/friends/" + encodeURIComponent(id) + (expected ? "?expected=" + expected : ""), { method: "DELETE" },
  ),
  publicGames: (gameId?: string, signal?: AbortSignal, availability: "summary" | "verified" = "verified") => request<{ games: PublicGame[] }>(
    "/api/v1/public/games" + (gameId ? "/" + encodeURIComponent(gameId) : "")
      + (availability === "summary" ? "?availability=summary" : ""), { cache: "no-store", signal },
  ),
  watchPublicGame: (gameId: string) => requestJson<{ game_id: string; room_id: string }>(
    "/api/v1/public/games/" + encodeURIComponent(gameId) + "/watch", "POST", {}
  ),
  guest: (display_name: string) =>
    requestJson<{ guest: Guest }>("/api/v1/guests", "POST", { display_name }),
  createRoom: (player_count: 2 | 4 = 4, visibility: TableVisibility = "public") =>
    requestJson<{ room: Room; invite_code: string }>("/api/v1/rooms", "POST", { player_count, visibility }),
  joinRoom: (invite_code: string, seat: string) =>
    requestJson<{ room: Room }>("/api/v1/rooms/join", "POST", { invite_code, seat }),
  watchRoom: (invite_code: string) =>
    requestJson<{ room: Room }>("/api/v1/rooms/watch", "POST", { invite_code }),
  publicRooms: (signal?: AbortSignal) =>
    request<{ rooms: PublicRoom[] }>("/api/v1/public/rooms", { cache: "no-store", signal }),
  joinPublicRoom: (roomId: string) =>
    requestJson<{ room: Room }>("/api/v1/public/rooms/" + encodeURIComponent(roomId) + "/join", "POST", {}),
  discordMembership: (signal: AbortSignal) =>
    request<{ status: "unlinked" | "member" | "not_member" | "unknown" }>(
      "/api/v1/me/discord-membership", { cache: "no-store", signal }),
  discordSocial: () => request<DiscordSocialSettings>("/api/v1/me/discord-social", { cache: "no-store" }),
  setDiscordSocial: (change: Partial<Pick<DiscordSocialSettings,
    "offline_invites" | "friend_requests" | "notifications_enabled">>) =>
    requestJson<DiscordSocialSettings>("/api/v1/me/discord-social", "PUT", change),
  discordInvites: () => request<{ enabled: boolean; available: boolean }>("/api/v1/me/discord-invites"),
  setDiscordInvites: (enabled: boolean) =>
    requestJson<{ enabled: boolean; available: boolean }>("/api/v1/me/discord-invites", "PUT", { enabled }),
  playerPresence: (available: boolean, allowPrivateProfile: boolean, signal?: AbortSignal, podReady?: PodReadiness | null,
    targetInviteId?: string, targetFriendId?: string, includeFriends?: boolean) =>
    request<{ invites: PlayerInvitation[]; friends?: ProfileFriend[]; available: boolean; pod_ready?: PodReadiness | null }>("/api/v1/me/presence", {
      method: "POST",
      body: JSON.stringify({ available, allow_private_profile: allowPrivateProfile, pod_ready: podReady, target_invite_id: targetInviteId,
        target_friend_id: targetFriendId, include_friends: includeFriends }),
      signal,
    }),
  onlinePlayers: (roomId: string, signal?: AbortSignal, kind?: PlayerInvitation["kind"]) =>
    request<{ players: OnlinePlayer[] }>(
      "/api/v1/rooms/" + encodeURIComponent(roomId) + "/online-players" + (kind ? "?kind=" + kind : ""),
      { cache: "no-store", signal },
    ),
  invitePlayer: (roomId: string, playerId: string, kind: PlayerInvitation["kind"]) =>
    request<{ invited: boolean }>("/api/v1/rooms/" + encodeURIComponent(roomId) + "/player-invites", {
      method: "POST", body: JSON.stringify({ player_id: playerId, kind }),
    }),
  acceptPlayerInvitation: (id: string) =>
    requestJson<{ room: Room }>("/api/v1/me/invites/" + encodeURIComponent(id) + "/accept", "POST", {}),
  dismissPlayerInvitation: (id: string) =>
    request<{ dismissed: boolean }>("/api/v1/me/invites/" + encodeURIComponent(id), { method: "DELETE" }),
  room: (roomId: string) => request<{ room: Room }>(`/api/v1/rooms/${roomId}`),
  updateRoomRuleZero: (roomId: string, checklist: RoomRuleZero) => requestJson<{ room: Room }>(
    `/api/v1/rooms/${encodeURIComponent(roomId)}/rule-zero`, "PUT", checklist
  ),
  codexSeats: (roomId: string, signal?: AbortSignal) =>
    request<CodexSeatConfiguration>(`/api/v1/rooms/${roomId}/codex-seats`, { cache: "no-store", signal }),
  addCodexSeat: (roomId: string, seat: string, settings: CodexSeatInput) =>
    requestJson<{ room: Room }>(`/api/v1/rooms/${roomId}/codex-seats/${seat}`, "PUT", settings),
  addLocalAiSeat: (roomId: string, seat: string, deck: LocalAiSeatInput) =>
    requestJson<{ room: Room }>(`/api/v1/rooms/${roomId}/local-ai-seats/${seat}`, "PUT", deck),
  changeCodexSeatSpeed: (scope: "rooms" | "games", id: string, seat: string, ultrafast: boolean) =>
    requestJson<{ seat: string; ultrafast: boolean }>("/api/v1/" + scope + "/" + encodeURIComponent(id)
      + "/codex-seats/" + encodeURIComponent(seat) + "/speed", "PATCH", { ultrafast }),
  rotateInvite: (roomId: string) =>
    requestJson<{ invite_code: string }>(`/api/v1/rooms/${roomId}/invite`, "POST", {}),
  setTableMap: (roomId: string, table_map: string | null) =>
    requestJson<{ table_map: string | null }>(`/api/v1/rooms/${roomId}/table-map`, "PUT", { table_map }),
  replaceRoom: (roomId: string, player_count: 2 | 4) =>
    requestJson<{ room: Room; invite_code: string }>(`/api/v1/rooms/${roomId}/replace`, "POST",
  { player_count }),
  removeSeat: (roomId: string, seat: string, expectedToken?: string) =>
    request<{ room: Room }>(`/api/v1/rooms/${roomId}/seats/${seat}${expectedToken ? `?expected_token=${encodeURIComponent(expectedToken)}` : ""}`, {
      method: "DELETE",
    }),
  reviewRoomJoin: (roomId: string, requestId: string, decision: "permit_once" | "ban") =>
    request<{ room: Room }>(`/api/v1/rooms/${roomId}/join-requests/${encodeURIComponent(requestId)}`, {
      method: "PUT", body: JSON.stringify({ decision }),
    }),
  leaveRoom: (roomId: string) =>
    request<{ left: boolean }>(`/api/v1/rooms/${roomId}/membership`, {
      method: "DELETE",
    }),
  deck: (
    roomId: string,
    name: string,
    commander: string,
    decklist: string,
    source_url?: string,
    legality_confirmation?: string,
    source: RoomDeckSource = {},
    edited?: { entries: EditableDeckEntry[]; edited_deck_id?: string },
    reviewImport = false,
    import_visibility?: ImportVisibility,
  ) =>
    requestJson<DeckSubmission>(
      `/api/v1/rooms/${roomId}/deck`, "PUT", {
          name,
          commander,
          decklist,
          source_url: source_url || null,
          import_visibility,
          ...(reviewImport && (source_url || decklist.trim()) && !legality_confirmation ? { review_import: true } : {}),
          legality_confirmation: legality_confirmation || null,
          saved_deck_id: null,
          ...source,
          ...(edited ?? {}),
        }
    ),
  submittedDeckEditor: (roomId: string) =>
    request<SubmittedDeckEditor>(`/api/v1/rooms/${roomId}/deck`, { cache: "no-store" }),
  clearDeck: (roomId: string) =>
    request<{ room: Room; editor: SubmittedDeckEditor | null }>(`/api/v1/rooms/${roomId}/deck`, {
      method: "DELETE",
    }),
  start: (roomId: string, options: RoomStartOptions = {}) =>
    requestJson<{ game_id: string }>(`/api/v1/rooms/${roomId}/start`, "POST", options),
  game: (gameId: string, signal?: AbortSignal) =>
    request<{ game: GameLifecycle }>(`/api/v1/games/${gameId}`, { cache: "no-store", signal }),
  leaveGameRoom: (gameId: string) =>
    request<{ left: boolean }>(`/api/v1/games/${encodeURIComponent(gameId)}/room-membership`, {
      method: "DELETE",
    }),
  rematchRoom: (gameId: string, signal?: AbortSignal) =>
    request<{ room: Room | null }>(`/api/v1/games/${encodeURIComponent(gameId)}/rematch`, {
      cache: "no-store", signal,
    }),
  rematch: (gameId: string) =>
    requestJson<{ room: Room; invite_code: string }>(`/api/v1/games/${gameId}/rematch`, "POST", {}),
  events: (gameId: string, after = 0, limit = 100, signal?: AbortSignal) =>
    request<PublicEventPage>(
      `/api/v1/games/${gameId}/events?after=${after}&limit=${limit}`, { signal },
    ),
  eventHistory: (gameId: string, before: number | null = null, limit = 100, signal?: AbortSignal) => {
    const query = new URLSearchParams({ limit: String(limit) });
    if (before !== null) query.set("before", String(before));
    return request<PublicEventHistoryPage>(
      "/api/v1/games/" + encodeURIComponent(gameId) + "/events/history?" + query, { cache: "no-store", signal },
    );
  },
  stop: (gameId: string, reason: string) =>
    requestJson<{ game: GameLifecycle }>(`/api/v1/games/${gameId}/stop`, "POST", { reason }),
  resume: (gameId: string) =>
    requestJson<{ game: GameLifecycle }>(`/api/v1/games/${gameId}/resume`, "POST", {}),
  priorityHolds: (gameId: string, holds: EmptyPriorityHolds) =>
    requestJson<{ holds: typeof holds }>(`/api/v1/games/${gameId}/priority-holds`, "PUT", holds),
  readPriorityPolicy: (gameId: string) =>
    request<unknown>(`/api/v1/games/${gameId}/priority-holds`, { cache: "no-store" }),
  applyPriorityPolicy: (gameId: string, holds: EmptyPriorityHolds, policy: PriorityPolicyEdit) =>
    requestJson<unknown>(`/api/v1/games/${gameId}/priority-holds`, "PUT", { ...holds, policy }),
  detectedLoop: (gameId: string, signal?: AbortSignal) =>
    request<{ loop: DetectedLoop | null }>(`/api/v1/games/${gameId}/loop-shortcut`, { cache: "no-store", signal }),
  respondToLoop: (gameId: string, response: LoopResponse) =>
    requestJson<{ loop: DetectedLoop | null }>(`/api/v1/games/${gameId}/loop-shortcut`, "POST", response),
  manaPreview: (gameId: string, body: ManaPreviewRequest) =>
    requestJson<ManaPreviewResponse>(`/api/v1/games/${encodeURIComponent(gameId)}/mana-preview`, "POST", body),
  command: (gameId: string, envelope: CommandEnvelope, decisionTiming?: string) =>
    requestJson<{ receipt: CommandReceipt }>(`/api/v1/games/${gameId}/commands`, "POST", envelope,
      decisionTiming ? { headers: { "X-NP-Decision-Timing": decisionTiming } } : {}),
};
