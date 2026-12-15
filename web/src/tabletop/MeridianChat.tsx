import { interfaceSound } from "./audio/interfaceSound";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { request } from "../api";
import { useVisibleRoomPoll } from "../RoomSocial";
import { SeatLabel } from "../SeatLabel";
import styles from "./meridianChat.module.css";

type Message = { id: string; from_seat: string; to_seat: string; message: string };
type ChatFeed = { messages: Message[]; codex_seats: string[] };

export function MeridianChat({ gameId, canChat, emotes }: { gameId: string; canChat: boolean; emotes: ReactNode }) {
  const url = "/api/v1/games/" + gameId + "/chat";
  const [open, setOpen] = useState(false);
  const [feed, setFeed] = useState<ChatFeed>();
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const history = useRef<HTMLOListElement>(null);
  const composition = useRef<HTMLInputElement>(null);
  const refresh = useVisibleRoomPoll(open && canChat, 1800, async signal => {
    try {
      const next = await request<ChatFeed>(url, { cache: "no-store", signal });
      if (!signal.aborted) setFeed(next);
    } catch (caught) {
      if (!signal.aborted) setError(caught instanceof Error ? caught.message : "Chat is unavailable.");
    }
  });

  const latest = feed?.messages.at(-1)?.id;
  const seen = useRef<{ game: string; id?: string } | null>(null);
  useEffect(() => {
    if (!feed) return;
    if (seen.current?.game === gameId && latest && latest !== seen.current.id && !open) interfaceSound("chat");
    seen.current = { game: gameId, id: latest };
  }, [gameId, latest, open, feed]);
  useEffect(() => {
    if (open && history.current) history.current.scrollTop = history.current.scrollHeight;
  }, [open, latest]);

  async function send() {
    const message = input.trim();
    if (!message || sending) return;
    setSending(true);
    setError("");
    try {
      const result = await request<{ message: Message }>(url, {
        method: "POST", body: JSON.stringify({ message }),
      });
      setInput("");
      setFeed(previous => previous && !previous.messages.some(item => item.id === result.message.id)
        ? { ...previous, messages: [...previous.messages, result.message].slice(-40) } : previous);
      refresh();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The message could not be sent.");
    } finally {
      setSending(false);
      composition.current?.focus({ preventScroll: true });
    }
  }

  return <details className={styles.chat} onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="link-button">Chat</summary>
    <section className={styles.panel} aria-label="Table chat">
      {canChat && <><ol aria-label="Chat messages" ref={history} aria-live="polite">
        {feed?.messages.map(note => <li key={note.id}>
          <SeatLabel seat={note.from_seat} />
          {note.to_seat && <small>@{note.to_seat.toLowerCase()}</small>}
          <span>{note.message}</span>
        </li>)}
        {feed?.messages.length === 0 && <li className={styles.empty}>No messages yet</li>}
      </ol>
      <form onSubmit={event => { event.preventDefault(); void send(); }}>
        <input ref={composition} value={input} aria-label="Chat message" maxLength={280}
          placeholder={feed?.codex_seats.length ? "Message or mention a seat" : "Message the table"}
          onChange={event => setInput(event.currentTarget.value)} />
        <button type="submit" disabled={sending || !feed || !input.trim()}>Send</button>
      </form>
      {error && <small role="status">{error}</small>}</>}
      {emotes}
    </section>
  </details>;
}
