import type { Seat } from "./api";
import { difficultyName } from "./LocalAiDifficulty";
import { defaultFigure, roster } from "./tabletop/motion/figureCatalog";

function seatStatus({ ready, deck, guest_id, codex, mine }: Seat) {
  if (ready) return "Deck submitted";
  if (!deck) return guest_id || codex ? "Choosing a deck" : "Open";
  if (mine && deck.preflight?.programs_ready === false) {
    return deck.preflight.data_integrity_issue ? "Card data changed" : "Unsupported cards";
  }
  return "Deck needs review";
}

export function RoomSeats({ seats, count, meridian, localFigure, busy, onAdd, onRemove }: {
  seats: Seat[];
  count: 2 | 4;
  meridian: boolean;
  localFigure?: keyof typeof roster;
  busy: boolean;
  onAdd?: (seat: string) => void;
  onRemove?: (seat: string, token?: string) => void;
}) {
  return (
    <section aria-label={meridian ? "Table seats" : undefined} className={`seat-row seats-${count}`}>
      {seats.map((seat) => {
        const figure = (seat.mine && !seat.codex && localFigure) || defaultFigure(seat.seat);
        return <article key={seat.seat} className={`seat-card ${seat.mine ? "mine" : ""}`} data-testid={`seat-${seat.seat}`} data-meridian-seat={meridian ? seat.seat : undefined}>
          {meridian ? <div className="meridian-seat-portrait">
            {(seat.guest_id || seat.codex) && <img src={`/assets/figures/${figure}.webp`} alt={roster[figure].name} />}
            <span className="seat-letter">{seat.seat}</span>
          </div>
            : <div className="seat-letter">{seat.seat}</div>}
          <div className="seat-identity">
            <strong title={seat.display_name ?? undefined}>{seat.display_name ?? (seat.local_ai ? "Local AI" : seat.codex ? "Codex" : "Open seat")}</strong>
            {seat.local_ai && seat.local_ai_difficulty && <span className="codex-seat-badge">
              Level {seat.local_ai_difficulty} · {difficultyName(seat.local_ai_difficulty)}
            </span>}
            {seat.codex && !seat.local_ai && <span className="codex-seat-badge">{seat.personal_pilot ? seat.personal_mine ? "Your AI" : "Personal AI"
              : seat.codex_replaceable ? "Codex · open to players" : "Codex player"}</span>}
            {(!meridian || seat.deck) && <small title={seat.deck?.name}>{seat.deck?.name ?? "No deck submitted"}</small>}
          </div>
          <div className="seat-footer">
            {onAdd && !seat.guest_id && !seat.codex ? <button type="button" className="add-seat"
              disabled={busy} aria-label={`Add Codex to seat ${seat.seat}`} onClick={() => onAdd(seat.seat)}>
              <span aria-hidden="true">＋</span> Add Codex</button> :
            <span className={`seat-state ${seat.ready ? "ready" : "waiting"}`}><i aria-hidden="true" />
              {seatStatus(seat)}
            </span>}
            {onRemove && (seat.guest_id || seat.codex) && !seat.mine && !(seat.personal_mine && seat.personal_delegated) && (
              <button type="button" className="seat-remove" data-testid={`remove-seat-${seat.seat}`} disabled={busy} onClick={() => void onRemove(seat.seat, seat.removal_token)}>Remove</button>
            )}
          </div>
        </article>;
      })}
    </section>
  );
}
