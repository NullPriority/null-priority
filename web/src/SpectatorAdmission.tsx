import { useRef, useState } from "react";
import { request } from "./api";
import { useVisibleRoomPoll } from "./RoomSocial";

const pollInterval = 3_000;

export type SpectatorRequestStatus = "pending" | "approved" | "declined" | "revoked";
type SpectatorReview = "approve" | "decline" | "revoke";
type ViewerRequest = { game_id: string; status: SpectatorRequestStatus };
type HostRequest = { id: string; display_name: string; status: "pending" | "approved" };

function admissionPath(gameId: string) {
  return `/api/v1/games/${encodeURIComponent(gameId)}/spectator-requests`;
}

export function useSpectatorRequests(enabled: boolean) {
  const [statuses, setStatuses] = useState<Partial<Record<string, SpectatorRequestStatus>>>({});
  const changes = useRef(0);
  const refresh = useVisibleRoomPoll(enabled, pollInterval, async (signal) => {
    const revision = changes.current;
    const { requests } = await request<{ requests: ViewerRequest[] }>("/api/v1/me/spectator-requests", { signal });
    if (!signal.aborted && revision === changes.current) {
      setStatuses(Object.fromEntries(requests.map(({ game_id, status }) => [game_id, status])));
    }
  });

  async function ask(gameId: string) {
    const { status } = await request<{ status: SpectatorRequestStatus }>(admissionPath(gameId), { method: "POST" });
    changes.current += 1;
    setStatuses((current) => ({ ...current, [gameId]: status }));
    refresh();
  }

  return { statuses, ask };
}

export function SpectatorAdmissionPanel({ gameId }: { gameId: string }) {
  const [expanded, setExpanded] = useState(false);
  const [requests, setRequests] = useState<HostRequest[]>();
  const [readProblem, setReadProblem] = useState("");
  const [reviewProblem, setReviewProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const changes = useRef(0);
  const refresh = useVisibleRoomPoll(expanded, pollInterval, async (signal) => {
    const revision = changes.current;
    try {
      const { requests: incoming } = await request<{ requests: HostRequest[] }>(admissionPath(gameId), { signal });
      if (signal.aborted || revision !== changes.current) return;
      setRequests(incoming);
      setReadProblem("");
    } catch (error) {
      if (!signal.aborted) setReadProblem("Couldn’t load spectator requests.");
      throw error;
    }
  });

  async function decide(id: string, decision: SpectatorReview) {
    setBusy(true);
    setReviewProblem("");
    try {
      const { status } = await request<{ status: SpectatorRequestStatus }>(
        `${admissionPath(gameId)}/${encodeURIComponent(id)}`,
        { method: "PUT", body: JSON.stringify({ decision }) },
      );
      changes.current += 1;
      setRequests((current) => current?.flatMap((row) => row.id !== id ? [row]
        : status === "approved" ? [{ ...row, status }] : []));
      refresh();
    } catch (error) {
      setReviewProblem(error instanceof Error ? error.message : "Couldn’t review this request.");
      refresh();
    } finally {
      setBusy(false);
    }
  }

  return <details onToggle={(event) => setExpanded(event.currentTarget.open)}>
    <summary>Spectator requests</summary>
    {readProblem && <p role="alert">{readProblem}</p>}
    {reviewProblem && <p role="alert">{reviewProblem}</p>}
    {!readProblem && !requests && <p role="status">Loading spectator requests…</p>}
    {!readProblem && requests?.length === 0 && <p>No spectator requests.</p>}
    {Boolean(requests?.length) && <ul className="community-table-list" aria-label="Spectator requests">
      {requests?.map(({ id, display_name: name, status }) => <li key={id} className="profile-recent-entry">
        <span>{name}</span>
        <div className="community-table-actions">
          {status === "pending" ? <>
            <button type="button" className="secondary-button" disabled={busy}
              onClick={() => void decide(id, "approve")}>Approve</button>
            <button type="button" className="secondary-button" disabled={busy}
              onClick={() => void decide(id, "decline")}>Decline</button>
          </> : <button type="button" className="secondary-button" disabled={busy}
            onClick={() => void decide(id, "revoke")}>Revoke access</button>}
        </div>
      </li>)}
    </ul>}
  </details>;
}
