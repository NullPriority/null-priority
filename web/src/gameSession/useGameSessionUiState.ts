import { useCallback, useEffect, useState } from "react";
import type { JsonValue, LegalAction } from "../generated/protocol.ts";
import type { ProjectedView } from "../protocol.ts";
import { asList, asRecord } from "../CardSurface.tsx";
import type { OpenTableZone } from "../TableZones.tsx";
import type { SessionBlockDraft, SessionChoicePreview } from "./types.ts";

export function useGameSessionUiState(view: ProjectedView | null) {
  const [actionChoices, setActionChoices] = useState<LegalAction[]>([]);
  const [minimizedChoice, setMinimizedChoice] = useState<string | null>(null);
  // Keep the preview's React owner mounted when resizing across the menu breakpoint.
  const [previewCompact, setPreviewCompact] = useState<boolean | null>(null);
  const [compactOwnBoard, setCompactOwnBoard] = useState(true);
  const [followedSeat, setFollowedSeat] = useState("");
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [handManuallyCollapsed, setHandManuallyCollapsed] = useState(false);
  const [blockDraft, setBlockDraft] = useState<SessionBlockDraft>();
  const [activityCollapsed, setActivityCollapsed] = useState(false);
  const [activityFullscreen, setActivityFullscreen] = useState(false);
  const [detachedSeats, setDetachedSeats] = useState<string[]>([]);
  const [detachedStackFocus, setDetachedStackFocus] = useState("");
  const [detachedTraceStackId, setDetachedTraceStackId] = useState("");
  const [detachedInspectionRef, setDetachedInspectionRef] = useState("");
  const [inspectedCard, setInspectedCard] = useState<JsonValue | null>(null);
  const [choicePreview, setChoicePreview] = useState<SessionChoicePreview>();
  const [focusedStackId, setFocusedStackId] = useState("");
  const [traceStackId, setTraceStackId] = useState("");
  const [stackMinimized, setStackMinimized] = useState(false);
  const [railOpen, setRailOpen] = useState(false);
  const [cardContext, setCardContext] = useState<JsonValue | null>(null);
  const [publicStage, setPublicStage] = useState("");
  const [targetListDecision, setTargetListDecision] = useState("");
  const [zoneBrowser, setZoneBrowser] = useState<OpenTableZone | null>(null);
  const [pinnedCardRef, setPinnedCardRef] = useState<string | null>(null);
  const [dismissedLoopResult, setDismissedLoopResult] = useState<string | null>(null);
  const [showInspection, setShowInspection] = useState(false);
  const [rewindOpen, setRewindOpen] = useState(false);
  const [dragRelease, setDragRelease] = useState(0);

  useEffect(() => {
    if (zoneBrowser?.zone !== "known_hand") return;
    const current = asRecord(asRecord(view?.state.players)[zoneBrowser.seat]);
    if (!asList(current.known_hand).length) setZoneBrowser(null);
  }, [view, zoneBrowser]);

  const resetOnTimelineChange = useCallback(() => {
    setActionChoices([]);
    setChoicePreview(undefined);
    setInspectedCard(null);
    setBlockDraft(undefined);
  }, []);

  const resetOnPrincipalChange = useCallback(() => {
    setInspectedCard(null);
    setPinnedCardRef(null);
    setZoneBrowser(null);
    setCardContext(null);
    setChoicePreview(undefined);
    setActionChoices([]);
    setActivityFullscreen(false);
  }, []);

  return {
    actionChoices, setActionChoices,
    minimizedChoice, setMinimizedChoice,
    previewCompact, setPreviewCompact,
    compactOwnBoard, setCompactOwnBoard,
    followedSeat, setFollowedSeat,
    paletteOpen, setPaletteOpen,
    handManuallyCollapsed, setHandManuallyCollapsed,
    blockDraft, setBlockDraft,
    activityCollapsed, setActivityCollapsed,
    activityFullscreen, setActivityFullscreen,
    detachedSeats, setDetachedSeats,
    detachedStackFocus, setDetachedStackFocus,
    detachedTraceStackId, setDetachedTraceStackId,
    detachedInspectionRef, setDetachedInspectionRef,
    inspectedCard, setInspectedCard,
    choicePreview, setChoicePreview,
    focusedStackId, setFocusedStackId,
    traceStackId, setTraceStackId,
    stackMinimized, setStackMinimized,
    railOpen, setRailOpen,
    cardContext, setCardContext,
    publicStage, setPublicStage,
    targetListDecision, setTargetListDecision,
    zoneBrowser, setZoneBrowser,
    pinnedCardRef, setPinnedCardRef,
    dismissedLoopResult, setDismissedLoopResult,
    showInspection, setShowInspection,
    rewindOpen, setRewindOpen,
    dragRelease, setDragRelease,
    resetOnTimelineChange,
    resetOnPrincipalChange,
  };
}
