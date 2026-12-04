import { useEffect, useRef, useState } from "react";
import { request, type DeckPrinting } from "./api";
import { printingLabel } from "./CardSurface";
import { useVisibleRoomPoll } from "./RoomSocial";
import type { SpectatorRequestStatus } from "./SpectatorAdmission";
import { SubmittedDeckList, type SubmittedDeck } from "./SubmittedDeckViewer";

const scopes = ["hand", "deck"] as const;
type Scope = typeof scopes[number];
type Review = "approve" | "decline" | "revoke";
type RequestStatus = { id: string; status: SpectatorRequestStatus };
type SeatShares = { seat: string } & Partial<Record<Scope, RequestStatus>>;
type OwnerRequest = { id: string; display_name: string; scope: Scope; status: "pending" | "approved" };
type HandCard = { name: string; cid: string; quantity: number; printing: DeckPrinting | null };
type SharedContent = { scope: "hand"; cards: HandCard[] } | ({ scope: "deck" } & SubmittedDeck);

function sharePath(gameId: string) {
  return `/api/v1/games/${encodeURIComponent(gameId)}/spectator-shares`;
}

function SharedCards({ gameId, requestId, seat, scope, onClose }: {
  gameId: string; requestId: string; seat: string; scope: Scope; onClose: () => void;
}) {
  const [content, setContent] = useState<SharedContent>();
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const forgetWhileHidden = () => {
      if (document.visibilityState !== "visible") setContent(undefined);
    };
    document.addEventListener("visibilitychange", forgetWhileHidden);
    return () => document.removeEventListener("visibilitychange", forgetWhileHidden);
  }, []);
  const refresh = useVisibleRoomPoll(true, 2_000, async (signal) => {
    try {
      const result = await request<SharedContent>(`${sharePath(gameId)}/${encodeURIComponent(requestId)}/content`, {
        signal, cache: "no-store",
      });
      if (!signal.aborted && document.visibilityState === "visible") {
        setContent(result);
        setProblem("");
      }
    } catch (error) {
      if (!signal.aborted) {
        setContent(undefined);
        setProblem(error instanceof Error ? error.message : "Couldn’t load the shared cards.");
      }
      throw error;
    }
  });

  return <section aria-label={`Seat ${seat} shared ${scope}`}>
    <h3>Seat {seat} shared {scope}</h3>
    <div className="community-table-actions">
      <button type="button" className="secondary-button" onClick={refresh}>Refresh {scope}</button>
      <button type="button" className="secondary-button" onClick={onClose}>Close</button>
    </div>
    {problem && <p role="alert">{problem}</p>}
    {!problem && !content && <p role="status">Loading shared {scope}…</p>}
    {content?.scope === "deck" && <SubmittedDeckList result={content} />}
    {content?.scope === "hand" && (content.cards.length ? <ul className="community-table-list">
      {content.cards.map((card, index) => {
        const printing = printingLabel({ printing: card.printing });
        return <li key={index} className="profile-recent-entry">
          <span>{card.quantity} × {card.name}</span>{printing && <small>{printing}</small>}
        </li>;
      })}
    </ul> : <p>This hand is empty.</p>)}
  </section>;
}

export function SpectatorSharedZones({ gameId }: { gameId: string }) {
  const [expanded, setExpanded] = useState(false);
  const [seats, setSeats] = useState<SeatShares[]>();
  const [shown, setShown] = useState<{ seat: string; scope: Scope; id: string }>();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const changes = useRef(0);
  const refresh = useVisibleRoomPoll(expanded, 2_000, async (signal) => {
    const revision = changes.current;
    try {
      const { seats: current } = await request<{ seats: SeatShares[] }>(sharePath(gameId) + "/viewer", { signal });
      if (signal.aborted || revision !== changes.current) return;
      setSeats(current);
      setShown((prior) => {
        const permission = prior && current.find(({ seat }) => seat === prior.seat)?.[prior.scope];
        return permission?.id === prior?.id && permission?.status === "approved" ? prior : undefined;
      });
    } catch (error) {
      if (!signal.aborted) {
        setSeats(undefined);
        setShown(undefined);
        setProblem(error instanceof Error ? error.message : "Couldn’t check shared cards.");
      }
      throw error;
    }
  });

  async function ask(seat: string, scope: Scope) {
    setBusy(true);
    setProblem("");
    try {
      const permission = await request<RequestStatus>(sharePath(gameId), {
        method: "POST", body: JSON.stringify({ seat, scope }),
      });
      changes.current += 1;
      setSeats((current) => current?.map((row) => row.seat === seat ? { ...row, [scope]: permission } : row));
      refresh();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : `Couldn’t request this ${scope}.`);
    } finally {
      setBusy(false);
    }
  }

  return <details onToggle={(event) => {
    setExpanded(event.currentTarget.open);
    if (!event.currentTarget.open) setShown(undefined);
  }}>
    <summary>Shared hand and deck</summary>
    {problem && <p role="alert">{problem}</p>}
    {!problem && !seats && <p role="status">Loading sharing options…</p>}
    <ul className="community-table-list" aria-label="Seats available for sharing">
      {seats?.map(({ seat, ...permissions }) => <li key={seat} className="profile-recent-entry">
        <strong>Seat {seat}</strong>
        <div className="community-table-actions">
          {scopes.map((scope) => {
            const permission = permissions[scope];
            if (permission?.status === "pending") return <span key={scope} role="status">{scope} request pending</span>;
            if (permission?.status === "revoked" || permission?.status === "declined") {
              return <span key={scope} role="status">{scope} access {permission.status}</span>;
            }
            return <button key={scope} type="button" className="secondary-button" disabled={busy}
              onClick={() => permission ? setShown({ seat, scope, id: permission.id }) : void ask(seat, scope)}>
              {permission ? `View ${scope}` : `Request ${scope}`}
            </button>;
          })}
        </div>
      </li>)}
    </ul>
    {expanded && shown && <SharedCards key={shown.id} gameId={gameId} requestId={shown.id}
      seat={shown.seat} scope={shown.scope} onClose={() => setShown(undefined)} />}
  </details>;
}

export function PlayerShareRequests({ gameId }: { gameId: string }) {
  const [expanded, setExpanded] = useState(false);
  const [requests, setRequests] = useState<OwnerRequest[]>();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const changes = useRef(0);
  const refresh = useVisibleRoomPoll(expanded, 2_000, async (signal) => {
    const revision = changes.current;
    try {
      const { requests: current } = await request<{ requests: OwnerRequest[] }>(sharePath(gameId) + "/owner", { signal });
      if (!signal.aborted && revision === changes.current) setRequests(current);
    } catch (error) {
      if (!signal.aborted) setProblem(error instanceof Error ? error.message : "Couldn’t load sharing requests.");
      throw error;
    }
  });

  async function decide(id: string, decision: Review) {
    setBusy(true);
    setProblem("");
    try {
      const { status } = await request<{ status: SpectatorRequestStatus }>(
        `${sharePath(gameId)}/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify({ decision }) },
      );
      changes.current += 1;
      setRequests((current) => current?.flatMap((row) => row.id !== id ? [row]
        : status === "approved" ? [{ ...row, status }] : []));
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Couldn’t review this sharing request.");
    } finally {
      setBusy(false);
      refresh();
    }
  }

  return <details onToggle={(event) => setExpanded(event.currentTarget.open)}>
    <summary>Card sharing requests</summary>
    {problem && <p role="alert">{problem}</p>}
    {!problem && !requests && <p role="status">Loading sharing requests…</p>}
    {!problem && requests?.length === 0 && <p>No card sharing requests.</p>}
    {Boolean(requests?.length) && <ul className="community-table-list" aria-label="Card sharing requests">
      {requests?.map(({ id, display_name: name, scope, status }) => <li key={id} className="profile-recent-entry">
        <span>{name} · {scope}</span>
        <div className="community-table-actions">
          {status === "pending" ? <>
            <button type="button" className="secondary-button" disabled={busy}
              onClick={() => void decide(id, "approve")}>Approve {scope}</button>
            <button type="button" className="secondary-button" disabled={busy}
              onClick={() => void decide(id, "decline")}>Decline {scope}</button>
          </> : <button type="button" className="secondary-button" disabled={busy}
            onClick={() => void decide(id, "revoke")}>Revoke {scope}</button>}
        </div>
      </li>)}
    </ul>}
  </details>;
}
