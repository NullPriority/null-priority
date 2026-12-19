import { BugReport } from "./BugReport";
import { ExistingDeckImport } from "./DeckWorkspaceImport";
import type { DeckImportPreview } from "./api";
import { ServiceNotices } from "./ServiceNotices";
import { interfaceSound } from "./tabletop/audio/interfaceSound";
import { type FormEvent, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { inviteLink } from "./lobbyRoutes";
import { warmLobbyPrints } from "./MatchArtwork";
import { api, ApiError, type EditableDeckEntry, type DeckCardSummary, type FollowedDeck, type Guest, type LegalityConfirmationRequired, type PreconSummary, type Room, type SavedDeck, type StartingPlayer } from "./api";
import { defaultFigure, roster } from "./tabletop/motion/figureCatalog";
import { worldFor, worldSetting, worldIds, worlds } from "./tabletop/scene/worlds";
import { useTableArrival } from "./tabletop/useTableArrival";
import { dressRoom, resolveLook, rememberSource, sourceDeck } from "./tabletop/deckAppearance";
import { DeckAppearance } from "./tabletop/DeckStyleStudio";
import type { DeckEditorPayload, RoomRuleZero as RuleZeroChecklist } from "./api";
import { DeckEditor, deckEditorText } from "./DeckEditor";
import { DeckReadiness } from "./DeckReadiness";
import { deckSubmissionNotice } from "./deckSubmissionNotice";
import type { JsonValue } from "./generated/protocol";
import type { SavedDeckSelection } from "./PlayLibrary";
import { tableSeat } from "./SeatLabel";
import { CodexSeatForm } from "./CodexSeatForm";
import { CodexSpeedControls } from "./CodexSpeedControls";
import { RoomPlayerInvites } from "./RoomSocialViews";
import { RoomRules } from "./RoomRuleZero";
import { collectionOf, RoomDeckPicker } from "./RoomDeckPicker";
import "./room-deck-picker.css";
import nullMark from "../../docs/design/tabletop-ui-v2/null-mark.svg";

const ROOM_DECK_FORM = "room-deck-form";
const DEFAULT_DECK_NAME = "My Commander deck";

function readable(value: JsonValue | undefined, fallback = "Unknown"): string {
  const text = String(value ?? "").replaceAll("_", " ").trim();
  return text ? text.replace(/\b\w/g, (letter) => letter.toUpperCase()) : fallback;
}

export function inviteStorageKey(roomId: string): string {
  return `commander-invite:${roomId}`;
}

export function RoomView({
  guest,
  initial,
  invite,
  onGame,
  onRoom,
  onLeave,
  initialSavedDeck,
  meridian = false,
}: {
  meridian?: boolean;
  guest: Guest;
  initial: Room;
  invite: string;
  onGame: (gameId: string) => void;
  onRoom: (room: Room, invite?: string) => void;
  onLeave: () => void;
  initialSavedDeck?: SavedDeckSelection;
}) {
  const [room, setRoom] = useState(initial);
  const roomActions = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const actions = roomActions.current;
    if (!actions || !meridian) return;
    const owner = actions.ownerDocument;
    const closeOtherPanels = (event: Event) => {
      const target = event.target;
      if (!(target instanceof Node)) return;
      for (const panel of actions.querySelectorAll<HTMLDetailsElement>(":scope > details[open]")) {
        if (!panel.contains(target)) panel.open = false;
      }
    };
    owner.addEventListener("pointerdown", closeOtherPanels, true);
    owner.addEventListener("focusin", closeOtherPanels);
    return () => {
      owner.removeEventListener("pointerdown", closeOtherPanels, true);
      owner.removeEventListener("focusin", closeOtherPanels);
    };
  }, [meridian]);
  useLayoutEffect(() => {
    window.scrollTo({ top: 0, behavior: "instant" });
  }, [initial.room_id]);
  const [currentInvite, setCurrentInvite] = useState(invite);
  const initialSeat = initial.seats.find((seat) => seat.guest_id === guest.guest_id);
  const initialDeck = initialSeat?.deck;
  const [name, setName] = useState(initialSavedDeck?.name ?? initialDeck?.name ?? DEFAULT_DECK_NAME);
  const [commander, setCommander] = useState("");
  const [decklist, setDecklist] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [editor, setEditor] = useState<{ id?: string; entries: EditableDeckEntry[]; refs: Record<string, string>; details?: Record<string, DeckCardSummary> }>();
  const [visualEditor, setVisualEditor] = useState(false);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [savedDecks, setSavedDecks] = useState<SavedDeck[]>([]);
  const [followedDecks, setFollowedDecks] = useState<FollowedDeck[]>([]);
  const [likedDecks, setLikedDecks] = useState<FollowedDeck[]>([]);
  const [preconDecks, setPreconDecks] = useState<PreconSummary[]>([]);
  const [libraryLoading, setLibraryLoading] = useState({ saved: true, followed: true, liked: true, precon: true });
  const [, refreshPortrait] = useState(0);
  const [savedDeckId, setSavedDeckId] = useState(() => {
    if (initialSavedDeck?.precon) return "precon:" + initialSavedDeck.id;
    if (initialSavedDeck?.liked) return "liked:" + initialSavedDeck.id;
    if (initialSavedDeck?.followed) return "followed:" + initialSavedDeck.id;
    return initialSavedDeck?.id ?? (initialDeck?.followed || initialDeck?.liked ? "" : initialDeck?.deck_id) ?? "";
  });
  const collection = collectionOf(savedDeckId);
  const sharedDeck = collection !== "saved";
  const automaticSubmission = useRef<Promise<void> | null>(null);
  const pickedInRoom = useRef(false);
  const [messageText, setMessage] = useState("");
  const [repeatImport, setRepeatImport] = useState<{ preview: DeckImportPreview; edit: boolean }>();
  const [savedDeckProblem, setSavedDeckProblem] = useState("");
  const [messageKind, setMessageKind] = useState<"success" | "warning" | "error">("success");
  const [roomBusy, setBusy] = useState(false);
  const [codexSetupBusy, setCodexSetupBusy] = useState(false);
  const [checkingDeck, setCheckingDeck] = useState(false);
  const deckSubmission = useRef(false);
  const busy = roomBusy;
  const deckBusy = roomBusy || checkingDeck;
  const [reconnecting, setReconnecting] = useState(false);
  const startHold = room.restarting ? "Server update in progress. Your lobby is saved. Start will return automatically."
    : reconnecting ? "Reconnecting to the server. Start will return when the lobby reconnects." : "";
  const startBusy = deckBusy || codexSetupBusy || Boolean(startHold);
  const [legalityReview, setLegalityReview] = useState<LegalityConfirmationRequired | null>(null);
  const [nextPlayerCount, setNextPlayerCount] = useState<2 | 4>(initial.seat_count);
  const [firstPlayer, setFirstPlayer] = useState<StartingPlayer>("random");
  const [startingLifeInput, setStartingLifeInput] = useState("");
  const [codexConnectionRefresh, setCodexConnectionRefresh] = useState(0);
  const mine = room.seats.find((seat) => seat.mine);
  useEffect(() => {
    if (meridian && mine?.ready && !room.game_id && !room.spectator) return warmLobbyPrints(room.room_id);
  }, [meridian, room.room_id, room.game_id, room.spectator, mine?.ready, mine?.deck?.deck_id, mine?.seat]);
  const owner = room.owner_guest_id === guest.guest_id;
  const occupiedSeats = room.seats.filter((seat) => seat.codex || seat.guest_id !== null);
  const hasOpenSeat = occupiedSeats.length < room.seat_count || occupiedSeats.some(seat => seat.codex_replaceable);
  const allowsSpectators = room.visibility === "public";
  const canCloseLobby = owner && room.status === "open" && !room.game_id
    && occupiedSeats.every((seat) => seat.mine || seat.codex);
  const hasCodex = occupiedSeats.some((seat) => seat.codex);
  const codexSpeeds = owner ? occupiedSeats.flatMap(({ seat, codex_speed }) => codex_speed ? [{ seat, ...codex_speed }] : []) : [];
  const openCodexSeats = room.seats.filter((seat) => !seat.mine && !seat.codex && seat.guest_id === null)
    .map((seat) => seat.seat);
  const ownCodexSeat = owner && !room.spectator && mine?.guest_id === guest.guest_id && !mine.codex ? mine.seat : undefined;
  const minimumPlayers = room.seat_count === 2 ? 2 : 3;
  const enoughPlayers = occupiedSeats.length >= minimumPlayers;
  const requiredDeckCount = Math.max(minimumPlayers, occupiedSeats.length);
  const readyCount = occupiedSeats.filter((seat) => seat.ready).length;
  const lobbyCounts = useRef({ room: room.room_id, seats: occupiedSeats.length, ready: readyCount });
  useEffect(() => {
    const before = lobbyCounts.current;
    if (meridian && !room.game_id && room.room_id === before.room) {
      if (before.seats < occupiedSeats.length) interfaceSound("seat");
      else if (before.ready < readyCount) interfaceSound("ready");
    }
    lobbyCounts.current = { room: room.room_id, seats: occupiedSeats.length, ready: readyCount };
  }, [meridian, room.room_id, room.game_id, occupiedSeats.length, readyCount]);
  const allReady = readyCount === requiredDeckCount;
  const allDecksSubmitted = enoughPlayers && occupiedSeats.every((seat) => seat.deck !== null);
  const reviewingDraft = !mine?.ready && Boolean(mine?.deck?.preflight);
  const startingSeat = occupiedSeats.some((seat) => seat.seat === firstPlayer) ? firstPlayer : "random";
  const startingLife = startingLifeInput === "" ? undefined : Number(startingLifeInput);
  const invalidStartingLife = startingLife !== undefined && (!Number.isSafeInteger(startingLife) || startingLife < 1);
  const showDeckPicker = !room.spectator && !mine?.ready;
  const submittedShared = mine?.deck?.followed || mine?.deck?.liked;
  const hasLink = Boolean(sourceUrl.trim());
  const deckName = name.trim() || (!visualEditor && (hasLink || savedDeckId) ? DEFAULT_DECK_NAME : "");
  const canSubmitDeck = Boolean(deckName) && (visualEditor ? Boolean(editor?.entries.length)
    : Boolean(savedDeckId || hasLink || (commander.trim() && decklist.trim())));

  useLayoutEffect(() => {
    window.scrollTo({ top: 0, left: 0, behavior: "instant" });
  }, []);

  useEffect(() => {
    if (room.spectator) return;
    const controller = new AbortController();
    const { signal } = controller;
    if (initialSavedDeck?.submit && !automaticSubmission.current) {
      automaticSubmission.current = submitDeck(undefined, initialSavedDeck);
    }

    async function loadLibrary() {
      // A direct start uses the exact chosen revision before refreshing any list.
      if (automaticSubmission.current) await automaticSubmission.current;
      if (signal.aborted) return;
      function report(problem: string) {
        if (!signal.aborted) setSavedDeckProblem(current => [current, problem].filter(Boolean).join(" "));
      }
      function finished(source: keyof typeof libraryLoading) {
        if (!signal.aborted) setLibraryLoading(current => ({ ...current, [source]: false }));
      }
      async function loadShared(source: "followed" | "liked") {
        try {
          const { decks } = source === "liked" ? await api.likedDecks(signal) : await api.followedDecks(signal);
          if (signal.aborted) return;
          if (source === "liked") setLikedDecks(decks);
          else setFollowedDecks(decks);
          if (!pickedInRoom.current && initialSavedDeck?.[source] && !initialSavedDeck.submit) {
            const current = decks.find(item => item.id === initialSavedDeck.id)?.deck;
            if (current) setName(current.name);
            else {
              setSavedDeckId("");
              report("That " + source + " deck is no longer public.");
            }
          }
        } catch {
          report(source === "liked" ? "Liked decks could not be loaded." : "Followed decks could not be loaded.");
        } finally { finished(source); }
      }
      // A slow public collection must not block selection of a local list.
      void loadShared("followed");
      void loadShared("liked");
      void (async () => {
        try {
          const { precons } = await api.precons(undefined, signal);
          if (!signal.aborted) setPreconDecks(precons);
        } catch {
          // Precons are optional in room setup; never block saved/pasted decks.
        } finally { finished("precon"); }
      })();
      try {
        const { decks } = await api.savedDecks(signal);
        if (signal.aborted) return;
        setSavedDecks(decks);
        if (!pickedInRoom.current && !initialSavedDeck?.submit && !initialSavedDeck?.followed && !initialSavedDeck?.liked && !initialSavedDeck?.precon) {
          const preferred = decks.find(deck => deck.id === initialSavedDeck?.id);
          if (preferred && initialSavedDeck?.edit) void loadDeckForEditing(preferred.id);
          else if (preferred) setName(preferred.name);
          else if (!initialSavedDeck && !initialDeck?.followed && !initialDeck?.liked && initialDeck?.preflight && !initialSeat?.ready) {
            void loadDeckForEditing();
          }
        }
      } catch {
        report("Saved decks could not be loaded. Paste a list or import a public deck link.");
      } finally { finished("saved"); }
    }
    void loadLibrary();
    return () => controller.abort();
  }, [initialSavedDeck, room.spectator]);

  function chooseSavedDeck(id: string, selectedName?: string) {
    pickedInRoom.current = true;
    setEditor(undefined);
    setVisualEditor(false);
    setLegalityReview(null);
    setPasteOpen(false);
    setSourceUrl("");
    setDecklist("");
    setCommander("");
    setSavedDeckId(id);
    setName(selectedName ?? DEFAULT_DECK_NAME);
  }

  function openDeckEditor(id: string, { deck, card_refs, card_details }: DeckEditorPayload) {
    setEditor({ id, entries: deck.entries, refs: card_refs, details: card_details });
    setVisualEditor(true);
    setPasteOpen(false);
    setName(deck.name);
    setCommander(deck.commanders[0] ?? "");
    setDecklist(deckEditorText(deck.entries));
    setSourceUrl("");
    setSavedDeckId("");
  }

  async function loadDeckForEditing(id?: string) {
    setBusy(true);
    try {
      if (id) openDeckEditor(id, await api.savedDeck(id));
      else {
        const submitted = await api.submittedDeckEditor(room.room_id);
        openDeckEditor(submitted.source_deck_id, submitted);
      }
    } catch (caught) {
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : "Couldn't open the saved list.");
    } finally {
      setBusy(false);
    }
  }

  async function editPublicDeck() {
    setBusy(true);
    setMessage("");
    try {
      const preview = await api.previewDeckImport({ name: deckName, source_url: sourceUrl.trim() });
      if (preview.matches?.length) {
        setRepeatImport({preview, edit:true});
        return;
      }
      const {deck, card_details} = preview;
      setEditor({ entries: deck.entries, refs: {}, details: card_details });
      setName(deck.name);
      setCommander(deck.commanders[0] ?? "");
      setDecklist(deckEditorText(deck.entries));
      setSourceUrl("");
      setPasteOpen(false);
      setVisualEditor(true);
    } catch (caught) {
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : "Couldn't import the public list.");
    } finally {
      setBusy(false);
    }
  }

  async function copyInvite(asLink = false) {
    if (!currentInvite) return;
    try {
      await navigator.clipboard.writeText(asLink ? inviteLink(currentInvite, window.location.href) : currentInvite);
      setMessage(asLink ? "Invite link copied." : "Invite code copied.");
    } catch {
      setMessage("Could not copy automatically. Select the invite code and copy it manually.");
    }
  }

  async function replaceInvite() {
    setBusy(true);
    try {
      const result = await api.rotateInvite(room.room_id);
      setCurrentInvite(result.invite_code);
      sessionStorage.setItem(inviteStorageKey(room.room_id), result.invite_code);
      setMessageKind("success");
      setMessage("A new invite code was created. The previous code no longer works.");
    } catch (caught) {
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    let stopped = false;
    let timer = 0;
    let delay = 750;

    async function pollRoom() {
      if (stopped) return;
      let continuePolling = true;
      try {
        const result = await api.room(room.room_id);
        delay = 750;
        if (!stopped) setReconnecting(false);
        if (result.room.status === "closed") {
          continuePolling = false;
          if (!stopped) onLeave();
        } else if (!stopped) {
          setRoom(result.room);
          if (result.room.game_id) {
            dressRoom(guest.guest_id, result.room);
            onGame(result.room.game_id);
          }
        }
      } catch (caught) {
        if (caught instanceof ApiError && (caught.status === 403 || caught.status === 404)) {
          continuePolling = false;
          if (!stopped) onLeave();
        } else if (!stopped && (caught instanceof TypeError || (caught instanceof ApiError && caught.status >= 500))) {
          setReconnecting(true);
          delay = Math.min(delay * 2, 3000);
        } else if (!stopped) {
          delay = Math.min(delay * 2, 5000);
          setMessageKind("error");
          setMessage(caught instanceof Error ? caught.message : String(caught));
        }
      }
      if (!stopped && continuePolling) timer = window.setTimeout(pollRoom, delay);
    }
    timer = window.setTimeout(pollRoom, delay);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
    };
  }, [room.room_id, onGame, onLeave, guest.guest_id]);

  async function makeNewRoom() {
    setBusy(true);
    try {
      const oldRoomId = room.room_id;
      const result = await api.replaceRoom(oldRoomId, nextPlayerCount);
      sessionStorage.removeItem(inviteStorageKey(oldRoomId));
      onRoom(result.room, result.invite_code);
    } catch (caught) {
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  async function leaveRoom() {
    setBusy(true);
    try {
      await api.leaveRoom(room.room_id);
      onLeave();
    } catch (caught) {
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  async function removeSeat(seat: string, expectedToken?: string) {
    setBusy(true);
    try {
      const result = await api.removeSeat(room.room_id, seat, expectedToken);
      setRoom(result.room);
      setMessageKind("success");
      setMessage(`Seat ${seat} was removed and is open again.`);
    } catch (caught) {
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  async function reviewJoin(requestId: string, decision: "permit_once" | "ban") {
    setBusy(true);
    try {
      const result = await api.reviewRoomJoin(room.room_id, requestId, decision);
      setRoom(result.room);
      setMessageKind("success");
      setMessage(decision === "permit_once" ? "The player can join this room once more." : "The player is banned from this room.");
    } catch (caught) {
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : "Couldn’t review that join request.");
    } finally {
      setBusy(false);
    }
  }

  async function changeCodexSpeed(seat: string, ultrafast: boolean) {
    try {
      const changed = await api.changeCodexSeatSpeed("rooms", room.room_id, seat, ultrafast);
      setRoom((current) => ({
        ...current,
        seats: current.seats.map((row) => row.seat === changed.seat && row.codex_speed
          ? { ...row, codex_speed: { ...row.codex_speed, ultrafast: changed.ultrafast } } : row),
      }));
    } catch (caught) {
      if (caught instanceof ApiError && (caught.status === 403 || caught.status === 503)) {
        setCodexConnectionRefresh((refresh) => refresh + 1);
      }
      throw caught;
    }
  }

  async function submitDeck(legalityConfirmation?: string, selectedRevision?: SavedDeckSelection) {
    if (deckSubmission.current) return;
    deckSubmission.current = true;
    setCheckingDeck(true);
    if (!legalityConfirmation) setLegalityReview(null);
    const shared = selectedRevision
      ? selectedRevision.followed || selectedRevision.liked || selectedRevision.precon
      : sharedDeck;
    const submittedFollow = selectedRevision ? (selectedRevision.followed ? selectedRevision.id : undefined)
      : collection === "followed" ? savedDeckId.slice("followed:".length) : undefined;
    const submittedLike = selectedRevision ? (selectedRevision.liked ? selectedRevision.id : undefined)
      : collection === "liked" ? savedDeckId.slice("liked:".length) : undefined;
    const submittedPrecon = selectedRevision ? (selectedRevision.precon ? selectedRevision.id : undefined)
      : collection === "precon" ? savedDeckId.slice("precon:".length) : undefined;
    const savedSource = shared ? undefined : selectedRevision?.id ?? (savedDeckId || undefined);
    const imported = !shared && !savedSource && !(visualEditor && editor?.id);
    try {
      const result = await api.deck(
        room.room_id,
        selectedRevision?.name ?? deckName,
        selectedRevision || savedDeckId ? "" : commander,
        selectedRevision || visualEditor || savedDeckId || sourceUrl.trim() ? "" : decklist,
        selectedRevision || visualEditor || savedDeckId ? undefined : sourceUrl.trim() || undefined,
        legalityConfirmation,
        savedSource,
        !selectedRevision && visualEditor && editor ? { entries: editor.entries, edited_deck_id: editor.id } : undefined,
        submittedFollow,
        imported && !visualEditor,
        submittedLike,
        submittedPrecon,
      );
      rememberSource(guest.guest_id, "submitted", result.deck.deck_id, savedSource ?? (visualEditor ? editor?.id : undefined));
      setLegalityReview(null);
      if (imported) {
        const { deck_id: id, name, commanders } = result.deck;
        setSavedDecks((decks) => [{ id, name, commanders }, ...decks.filter((deck) => deck.id !== id)]);
      }
      if (result.preflight.programs_ready === false && !result.preflight.data_integrity_issue) {
        setMessage("Some cards lack verified rules support. See your deck checks for the full list.");
        setMessageKind("warning");
        if (!shared) await loadDeckForEditing();
      } else if (result.preflight.data_integrity_issue) {
        setMessage(imported ? "Draft saved. Review the card data before starting a game with this deck."
          : "Review the card data before starting a game with this deck.");
        setMessageKind("warning");
      } else {
        const notice = deckSubmissionNotice(result);
        setMessage(notice.message);
        setMessageKind(notice.kind);
      }
      setRoom((await api.room(room.room_id)).room);
    } catch (caught) {
      const detail = caught instanceof ApiError ? caught.detail : null;
      if (detail && typeof detail === "object" && "code" in detail && detail.code === "existing_deck_import"
          && "matches" in detail && Array.isArray(detail.matches) && detail.matches.length && "deck" in detail) {
        setRepeatImport({preview: {card_details:{}, deck:detail.deck, matches:detail.matches} as DeckImportPreview, edit:false});
        return;
      }
      if (
        detail
        && typeof detail === "object"
        && "code" in detail
        && detail.code === "legality_confirmation_required"
      ) {
        setLegalityReview(detail as LegalityConfirmationRequired);
        setMessageKind("warning");
        setMessage("Review and confirm the preview-card legality warning to continue.");
        return;
      }
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : String(caught));
    } finally {
      deckSubmission.current = false;
      setCheckingDeck(false);
    }
  }

  async function upload(event: FormEvent) {
    event.preventDefault();
    if (!deckBusy && canSubmitDeck) await submitDeck();
  }

  async function unready() {
    setBusy(true);
    try {
      const result = await api.clearDeck(room.room_id);
      setRoom(result.room);
      if (result.editor && !submittedShared) {
        openDeckEditor(result.editor.source_deck_id, result.editor);
      } else if (submittedShared) {
        chooseSavedDeck("");
      }
      setLegalityReview(null);
      setMessageKind("success");
      setMessage(result.editor && !submittedShared ? "Edit your current list or choose another deck, then check and use it."
        : "Choose a deck to check and use at this table.");
    } catch (caught) {
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  async function saveRuleZero(checklist: RuleZeroChecklist) {
    setBusy(true);
    try {
      const { room: saved } = await api.updateRoomRuleZero(room.room_id, checklist);
      setRoom((current) => ({ ...current, rule_zero: saved.rule_zero }));
    } finally {
      setBusy(false);
    }
  }

  async function start(useReviewedCardData = false) {
    if (startHold) return;
    setBusy(true);
    try {
      const result = await api.start(room.room_id, {
        first_player: startingSeat,
        starting_life: startingLife,
        use_reviewed_card_data: useReviewedCardData,
      });
      dressRoom(guest.guest_id, room, result.game_id);
      onGame(result.game_id);
    } catch (caught) {
      if (hasCodex && caught instanceof ApiError && caught.status === 403) {
        setCodexConnectionRefresh((refresh) => refresh + 1);
      }
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }

  const canInvite = !room.spectator && Boolean(mine) && room.status === "open" && !room.game_id
    && (hasOpenSeat || allowsSpectators);
  const invitePlayers = canInvite && <RoomPlayerInvites roomId={room.room_id} watchOnly={!hasOpenSeat}
    allowWatch={allowsSpectators} unified={meridian} />;

  const codexSetup = owner && room.status === "open" && !room.game_id && (openCodexSeats.length > 0 || ownCodexSeat || hasCodex) && (
        <CodexSeatForm key={room.room_id} roomId={room.room_id} openSeats={openCodexSeats} ownSeat={ownCodexSeat}
          canSetUpCodexTable={Boolean(ownCodexSeat) && room.seats.every((seat) => seat.mine || seat.codex || !seat.guest_id)}
          savedDecks={savedDecks} disabled={busy} refreshConnection={codexConnectionRefresh} backfillVacancies={meridian}
          onPendingChange={setCodexSetupBusy}
          onAdded={(updated, seats) => {
            setRoom(updated);
            if (!seats.length) return;
            setMessageKind("success");
            const hasReservation = meridian && seats.some(seat => !updated.seats.some(row => row.seat === seat && row.codex));
            if (hasReservation) setMessage("Codex is ready to fill the selected seats when vacant.");
            else setMessage(seats.length === 1 ? `Codex was added to seat ${seats[0]}.`
              : `Codex was added to seats ${seats.join(", ")}.`);
          }} />
      );

  const localDeck = mine?.deck && !submittedShared ? sourceDeck(guest.guest_id, "submitted", mine.deck.deck_id) : undefined;
  const look = mine && !mine.codex && !room.spectator ? resolveLook(guest.guest_id, localDeck) : undefined;
  const localFigure = look?.figure;
  const device = useMemo(() => {
    try { return JSON.parse(localStorage.getItem("np:tabletop:v1:" + guest.guest_id) ?? "null"); }
    catch { return null; }
  }, [guest.guest_id]);
  const environment = worldSetting(room.table_map ?? look?.environment ?? device?.environment);
  useTableArrival(Boolean(meridian && !room.game_id && mine?.ready && !room.spectator),
    import.meta.env.VITE_TABLETOP_SCENE_ENABLED !== "0" && device?.scene !== false,
    worldFor(room.room_id, environment));

  async function selectTableMap(value: string) {
    setBusy(true);
    try {
      const { table_map } = await api.setTableMap(room.room_id, value || null);
      setRoom(current => ({ ...current, table_map: table_map ?? undefined }));
    } catch (caught) {
      setMessageKind("error");
      setMessage(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setBusy(false);
    }
  }
  const submitted = room.seats.filter(seat => seat.deck);
  const incomplete = submitted.filter(seat => seat.deck?.coverage_complete === false);
  const pending = submitted.filter(seat => seat.deck?.coverage_complete === undefined);
  const hostActions = <div className="new-room-control">
    <select
      aria-label="New room size"
      data-testid="new-room-size"
      value={nextPlayerCount}
      onChange={(event) => setNextPlayerCount(Number(event.target.value) as 2 | 4)}
    >
      <option value={4}>3–4 players</option>
      <option value={2}>1v1 duel</option>
    </select>
    <button type="button" className="quiet-button" data-testid="new-room" disabled={busy} onClick={makeNewRoom}>New room</button>
    {canCloseLobby && <button type="button" className="quiet-button" data-testid="close-room"
      disabled={busy} onClick={leaveRoom}>Close room</button>}
  </div>;
  const seating = <>
    {meridian && room.status === "open" && <div className="room-ready-summary">
      {owner ? <label>Table map
        <select aria-label="Table map" disabled={busy} value={room.table_map ?? ""}
          onChange={event => void selectTableMap(event.currentTarget.value)}>
          <option value="">Player preferences</option>
          {worldIds.map(id => <option key={id} value={id}>{worlds[id].name}</option>)}
          <option value="quiet">Quiet felt</option>
        </select>
      </label> : room.table_map && <span>Table map · {environment === "quiet" || environment === "random"
        ? "Quiet felt" : worlds[environment].name}</span>}
      <strong>{readyCount} ready</strong>
      <span>{occupiedSeats.length} of {room.seat_count} seats filled</span>
    </div>}
    {owner && room.status === "open" && submitted.length > 0 &&
      <div className="room-coverage" role="status">
        <strong>{submitted.length - incomplete.length - pending.length} of {submitted.length} submitted decks have full card coverage</strong>
        {incomplete.length > 0 && <span>Missing coverage · {incomplete.map(s => "Seat " + s.seat).join(", ")}</span>}
        {pending.length > 0 && <span>Coverage unverified · {pending.map(s => "Seat " + s.seat).join(", ")}</span>}
      </div>}
    <section aria-label={meridian ? "Table seats" : undefined} className={`seat-row seats-${room.seat_count}`}>
      {room.seats.map((seat) => {
        const figure = (seat.mine && !seat.codex && localFigure) || defaultFigure(seat.seat);
        return <article key={seat.seat} className={`seat-card ${seat.mine ? "mine" : ""}`} data-testid={`seat-${seat.seat}`} data-meridian-seat={meridian ? seat.seat : undefined}>
          {meridian ? <div className="meridian-seat-portrait">
            {(seat.guest_id || seat.codex) && <img src={`/assets/figures/${figure}.webp`} alt={roster[figure].name} />}
            <span className="seat-letter">{seat.seat}</span>
          </div>
            : <div className="seat-letter">{seat.seat}</div>}
          <div>
            <strong>{seat.display_name ?? (seat.codex ? "Codex" : "Open seat")}</strong>
            {seat.codex && <span className="codex-seat-badge">Codex player</span>}
            {(!meridian || seat.deck) && <small>{seat.deck?.name ?? "No deck submitted"}</small>}
          </div>
          <span className={`seat-state ${seat.ready ? "ready" : "waiting"}`}><i aria-hidden="true" />
            {seat.ready ? "Deck submitted" : seat.deck ? seat.mine && seat.deck.preflight?.programs_ready === false
              ? seat.deck.preflight.data_integrity_issue ? "Card data changed" : "Unsupported cards"
              : "Deck needs review" : seat.guest_id || seat.codex ? "Choosing a deck" : "Open"}
          </span>
          {owner && (seat.guest_id || seat.codex) && !seat.mine && (
            <button type="button" className="seat-remove" data-testid={`remove-seat-${seat.seat}`} disabled={busy} onClick={() => void removeSeat(seat.seat, seat.removal_token)}>Remove</button>
          )}
        </article>;
      })}
    </section>
    {room.status === "open" && !room.game_id && (owner || mine) && <RoomRules value={room.rule_zero}
      disabled={busy} onSave={owner ? saveRuleZero : undefined} />}
  </>;

  return (
    <main className="page-shell room-shell" data-meridian-lobby={meridian || undefined}>
      {repeatImport && <ExistingDeckImport incoming={repeatImport.preview} guestId={guest.guest_id} match
        onCancel={() => setRepeatImport(undefined)}
        onMatched={({summary}, prior) => {
          setRepeatImport(undefined);
          setSavedDecks(decks => [summary, ...decks.filter(item => item.id !== summary.id && item.id !== prior)]);
          chooseSavedDeck(summary.id);
          setSourceUrl("");
          setName(summary.name);
          if (repeatImport.edit) void loadDeckForEditing(summary.id);
          else void submitDeck(undefined, { id:summary.id, name:summary.name });
        }} />}
      <header className="room-header">
        <div>
          <div className="eyebrow">{room.seat_count === 2 ? "COMMANDER DUEL" : "COMMANDER MULTIPLAYER"}</div>
          <h1 className={meridian ? "meridian-room-title" : undefined}>
            {meridian && <img className="meridian-lobby-mark" src={nullMark} alt="" />}
            {room.seat_count === 2 ? "Commander duel" : "Commander table"}
          </h1>
          <p className="room-visibility">{room.visibility === "public" ? "Public lobby and spectators" : "Invite only"}</p>
        </div>
        <div className="room-header-actions" ref={roomActions} onKeyDown={event => {
          if (!meridian || event.defaultPrevented || event.key !== "Escape") return;
          const panel = event.currentTarget.querySelector<HTMLDetailsElement>(":scope > details[open]");
          if (!panel) return;
          event.preventDefault();
          panel.open = false;
          panel.querySelector("summary")?.focus({ preventScroll: true });
        }}>
          {owner && <button type="button" className="quiet-button" data-testid="room-library" disabled={busy}
            onClick={onLeave}>Home</button>}
          {owner && currentInvite && (
            <div className="invite-chip">
              <div><span>Invite code</span><strong data-testid="room-invite">{currentInvite}</strong></div>
              <div className="invite-actions">
                <button type="button" className={meridian ? "room-copy-link" : "quiet-button"} onClick={() => void copyInvite(true)}>Copy invite link</button>
                <button type="button" className="icon-button" aria-label="Copy invite code" onClick={() => void copyInvite()}>Copy</button>
                {!meridian && <button type="button" className="quiet-button" data-testid="replace-invite" disabled={busy} onClick={replaceInvite}>Replace</button>}
              </div>
            </div>
          )}
          {owner && !currentInvite && (
            <button type="button" data-testid="replace-invite" disabled={busy} onClick={replaceInvite}>Generate new invite</button>
          )}
          {owner ? (
            meridian ? <details className="room-management">
              <summary>Manage table</summary>
              <div className="room-management-body">
                {currentInvite && <button type="button" className="secondary-button" data-testid="replace-invite"
                  disabled={busy} onClick={replaceInvite}>Replace invite code</button>}
                {hostActions}
              </div>
            </details> : hostActions
          ) : (
            <button type="button" className="quiet-button" data-testid="leave-room" disabled={busy} onClick={leaveRoom}>Leave room</button>
          )}
          {meridian && invitePlayers}
          {meridian && codexSetup}
          <BugReport roomId={room.room_id} host={owner} />
        </div>
      </header>
      {meridian ? <div className="meridian-room-seating">{seating}</div> : seating}
      {owner && room.status === "open" && !room.game_id && Boolean(room.join_requests?.length) && (
        <section className="panel community-tables" aria-labelledby="room-join-requests">
          <h2 id="room-join-requests">Join requests</h2>
          <ul className="community-table-list">{room.join_requests?.map((request) => <li key={request.id}>
            <strong>{request.display_name}</strong>
            <div className="social-actions">
              <button type="button" className="secondary-button" disabled={busy}
                aria-label={`Let ${request.display_name} join once more`}
                onClick={() => void reviewJoin(request.id, "permit_once")}>Let join once more</button>
              <button type="button" className="quiet-button" disabled={busy}
                aria-label={`Ban ${request.display_name} from this room`}
                onClick={() => void reviewJoin(request.id, "ban")}>Ban from room</button>
            </div>
          </li>)}</ul>
        </section>
      )}
      {!meridian && codexSetup}
      {room.status === "open" && !room.game_id && codexSpeeds.length > 0 && <details className="codex-room-speed">
        <summary>Codex seat speeds</summary>
        <CodexSpeedControls seats={codexSpeeds} disabled={busy} onChange={changeCodexSpeed} />
      </details>}
      {!meridian && invitePlayers}
      {room.spectator && (
        <section className="watch-room-card" data-testid="watch-mode">
          <div>
            <div className="eyebrow">READ-ONLY TABLE ACCESS</div>
            <h2>You are watching this table</h2>
            <p>Public zones and the public game log are available. Hands, private choices, and player capabilities stay hidden.</p>
          </div>
          <button type="button" className="quiet-button" data-testid="leave-watch-room" disabled={busy} onClick={leaveRoom}>Leave table</button>
        </section>
      )}
      {!room.spectator && mine?.deck && (mine.ready || reviewingDraft) && (
        <section className="deck-ready-card" data-testid={reviewingDraft ? "deck-review-summary" : "deck-ready-summary"}>
          <div>
            <h2>{mine.deck.name}</h2>
            <DeckReadiness deck={mine.deck} />
          </div>
          <div className="deck-ready-actions">
            {meridian && !submittedShared && <DeckAppearance guest={guest.guest_id} deck={localDeck!} onSaved={() => refreshPortrait(n => n + 1)} name={mine.deck.name} />}
            {mine.ready || submittedShared ? <button type="button" className="quiet-button" data-testid="unready-deck" disabled={busy} onClick={unready}>Change deck</button>
              : <button type="button" className="quiet-button" disabled={busy} onClick={() => void loadDeckForEditing()}>Edit saved draft</button>}
          </div>
        </section>
      )}
      {showDeckPicker && (
        <section className="panel deck-panel room-deck-picker" aria-labelledby="room-deck-heading">
          <div>
            <div className="eyebrow">SEAT {mine?.seat}</div>
            <h2 id="room-deck-heading">Validate your deck</h2>
            <p>Choose from your library, import a public deck link, or paste a list.</p>
          </div>
          <form id={ROOM_DECK_FORM} onSubmit={upload} className="deck-form">
            <RoomDeckPicker saved={savedDecks} followed={followedDecks} liked={likedDecks} precons={preconDecks} selectedId={savedDeckId}
              meridian={meridian} onChoose={chooseSavedDeck} busy={deckBusy} loading={libraryLoading} />
            {sharedDeck ? <p className="wide">{collection === "precon" ? "Commander precon" : collection === "liked" ? "Liked" : "Followed"} deck · read-only</p> : savedDeckId ?
              <button type="button" className="secondary-button" disabled={busy}
                onClick={() => void loadDeckForEditing(savedDeckId)}>Edit saved list</button> : visualEditor && editor ? <>
              <label className="wide">Deck name<input data-testid="deck-name" value={name} onChange={(event) => setName(event.target.value)} required /></label>
              <DeckEditor key={editor.id ?? "new"} entries={editor.entries} cardRefs={editor.refs} cardDetails={editor.details}
                rulesReviewRows={new Set(editor.entries.flatMap((entry, index) =>
                  ["commander", "mainboard", "companion"].includes(entry.board)
                    && mine?.deck?.preflight?.problem_card_names?.includes(entry.name) ? [index] : []))}
                onDiscover={(card) => setEditor(old => old && ({ ...old, details: { ...old.details, [card.name]: card } }))}
                onChange={(entries) => setEditor(old => old && ({ ...old, entries }))} />
              <button type="button" className="secondary-button" onClick={() => {
                setDecklist(deckEditorText(editor.entries));
                setCommander(editor.entries.find((entry) => entry.board === "commander")?.name ?? "");
                setVisualEditor(false);
                setPasteOpen(true);
              }}>Edit as text</button>
            </> : <>
              <label className="wide">Public deck URL<input data-testid="deck-source-url" value={sourceUrl}
                autoComplete="off" inputMode="url" disabled={deckBusy}
                onChange={(event) => { setEditor(undefined); setSourceUrl(event.target.value); }}
                placeholder="Moxfield, Archidekt, or TappedOut" /></label>
              {hasLink && <button type="button" className="secondary-button" disabled={busy}
                onClick={() => void editPublicDeck()}>Import and edit visually</button>}
              <details open={pasteOpen} onToggle={(event) => setPasteOpen(event.currentTarget.open)} className="room-deck-paste wide">
                <summary data-testid="deck-paste-toggle">Paste a deck list</summary>
                <div className="room-deck-paste-fields">
                  <label>Deck name<input data-testid="deck-name" value={name} onChange={(event) => setName(event.target.value)} required={pasteOpen && !hasLink} /></label>
                  <label>Commander (required for pasted text)<input data-testid="commander-name" value={commander} onChange={(event) => {
                    setEditor(undefined);
                    setCommander(event.target.value);
                    setSourceUrl("");
                  }} /></label>
                  <label className="wide">Deck list<textarea data-testid="deck-list" value={decklist} onChange={(event) => {
                    setEditor(undefined);
                    setDecklist(event.target.value);
                    setSourceUrl("");
                  }} rows={12} /></label>
                  {(editor || (!hasLink && !decklist.trim())) && <button type="button" className="secondary-button"
                    onClick={() => {
                      if (!editor) setEditor({ entries: [], refs: {} });
                      setVisualEditor(true);
                    }}>{editor ? "Edit visually" : "Build visually"}</button>}
                </div>
              </details>
            </>}
          </form>
        </section>
      )}
      {!room.spectator && !mine?.ready && legalityReview && (
        <section className="preview-review" role="alert" data-testid="legality-confirmation">
          <div>
            <div className="eyebrow">PREVIEW CARD WARNING</div>
            <h2>These cards are not Commander-legal yet.</h2>
            <p>These cards have future release dates. Confirm to submit this list and check its card behavior.</p>
          </div>
          <ul>
            {legalityReview.issues.map((issue) => (
              <li key={`${issue.card}:${issue.board}`}>
                <strong>{issue.card}</strong>
                <span>{readable(issue.legality)} · releases {issue.released_at ?? "unknown"}</span>
              </li>
            ))}
          </ul>
          <button
            type="button"
            data-testid="confirm-preview-legality"
            disabled={deckBusy}
            onClick={() => void submitDeck(legalityReview.confirmation)}
          >
            {busy ? "Confirming…" : "I understand — use this preview list"}
          </button>
        </section>
      )}
      {showDeckPicker && <div className="room-action-bar" data-testid="room-action-bar">
        <div className="room-deck-submit">
          <button data-testid="submit-deck" form={ROOM_DECK_FORM} disabled={deckBusy || !canSubmitDeck} type="submit">
            {checkingDeck ? "Checking deck…" : "Check and use this deck"}
          </button>
        </div>
      </div>}
      {owner && (
        <div className="start-bar">
          <div className="readiness-copy">
            <strong>{readyCount} of {requiredDeckCount} decks ready</strong>
            <span role={startHold ? "status" : undefined}>{startHold || (allReady ? "You can start the game."
              : !enoughPlayers ? `At least ${minimumPlayers} players must join.`
              : allDecksSubmitted ? room.needs_deck_repair ? "A player needs to replace unsupported cards." : "A submitted deck needs review before play."
              : "Each seated player needs to submit a deck.")}</span>
          </div>
          <div className="readiness-meter" aria-hidden="true"><span style={{ width: `${readyCount / requiredDeckCount * 100}%` }} /></div>
          <div className="room-start-actions">
            <label>Starting player
              <select value={startingSeat} disabled={busy} onChange={(event) => setFirstPlayer(tableSeat(event.target.value) ?? "random")}>
                <option value="random">Random</option>
                {occupiedSeats.map((seat) => <option key={seat.seat} value={seat.seat}>Seat {seat.seat} · {seat.display_name}</option>)}
              </select>
            </label>
            <span title={startHold || undefined} tabIndex={startHold ? 0 : undefined} aria-label={startHold || undefined}>
              <button data-testid="start-game" title={startHold || undefined} disabled={startBusy || invalidStartingLife || !allReady} onClick={() => void start()}>{room.seat_count === 2 ? "Start duel" : "Start game"}</button>
            </span>
          </div>
          <details className="advanced-start-settings">
            <summary>Advanced settings</summary>
            <label>Starting life per player
              <input type="number" min={1} max={Number.MAX_SAFE_INTEGER} step={1} placeholder="40"
                value={startingLifeInput} disabled={busy} aria-invalid={invalidStartingLife || undefined}
                aria-describedby={invalidStartingLife ? "starting-life-error" : undefined}
                onChange={(event) => setStartingLifeInput(event.target.value)} />
            </label>
            {invalidStartingLife && <small id="starting-life-error" role="alert">Enter a valid whole number greater than zero.</small>}
          </details>
          {allDecksSubmitted && !allReady && !room.needs_deck_repair && <details className="reviewed-rules-action">
            <summary>Use earlier card data</summary>
            <div>
              <p>Start this match using one retained version of the card data for the whole table. Every submitted deck must pass its checks with that version.</p>
              <button type="button" className="quiet-button" title={startHold || undefined} disabled={startBusy || invalidStartingLife} onClick={() => void start(true)}>
                {busy ? "Checking decks…" : "Start with earlier card data"}
              </button>
            </div>
          </details>}
        </div>
      )}
      {messageText && <div className={`${messageKind}-banner`} role={messageKind === "error" ? "alert" : "status"}>{messageText}</div>}
      {savedDeckProblem && <div className="warning-banner" role="status">{savedDeckProblem}</div>}
      <ServiceNotices />
    </main>
  );
}
