import { mediumDateTimeFormat, readableLabel } from "../formatLabel";
import { difficultyName } from "../LocalAiDifficulty";
import type { LocalAiLevel } from "../api/types/rooms";
import type { Match as Lifecycle } from "./types";

export type Match = Lifecycle & {
  created_at?: string; updated_at?: string; state_revision?: number;
  visibility?: string; format_profile?: string; seat_count?: number;
  kind?: "tutorial" | "practice" | "match"; topic?: string | null; practice?: boolean; online_window_seconds?: number;
  participants?: {
    seat: string; name: string; kind: string; host: boolean; departed?: boolean; online: boolean | null;
    system_account?: string; local_ai_difficulty?: LocalAiLevel;
  }[];
  can_spectate?: boolean;
  turn_sequence?: number; active_player?: string; phase?: string; step?: string;
};

export function MatchTime({ value }: { value?: string }) {
  if (!value || !Number.isFinite(Date.parse(value))) return <>Unknown</>;
  return <time dateTime={value} title={value}>{mediumDateTimeFormat.format(new Date(value))}</time>;
}

function seatLabel(player: NonNullable<Match["participants"]>[number]) {
  const name = player.name || "Seat " + player.seat;
  return player.kind === "local_ai" && player.local_ai_difficulty
    ? name + " · " + difficultyName(player.local_ai_difficulty) : name;
}

export function roster(game: Match) {
  return game.participants?.map(player => seatLabel(player) + (player.departed ? " (departed)" : "")).join(" · ");
}

export function MatchKind({ game }: { game: Match }) {
  const kind = game.kind === "tutorial" ? "Tutorial" : game.kind === "practice" || game.practice ? "Practice" : "";
  return kind ? <span className="match-kind"><b>{kind}</b>{game.topic && <span>{game.topic}</span>}</span> : null;
}

export function MatchOverview({ game }: { game: Match }) {
  if (!game.created_at && !game.participants && !game.format_profile) return null;
  return <section className="admin-detail-section" aria-label="Match overview">
    <dl className="match-facts">
      <div><dt>Created</dt><dd><MatchTime value={game.created_at} /></dd></div>
      <div><dt>Last activity</dt><dd><MatchTime value={game.updated_at} /></dd></div>
      {game.format_profile && <div><dt>Format</dt><dd>{readableLabel(game.format_profile, { titleCase: true })}</dd></div>}
      {game.visibility && <div><dt>Lobby</dt><dd>{game.visibility === "invite" ? "Invite only" : readableLabel(game.visibility)}</dd></div>}
      {game.state_revision != null && <div><dt>Revision</dt><dd>{game.state_revision}</dd></div>}
    </dl>
    {game.participants && <>
      <h3>Seats {game.seat_count != null && <small>{game.participants.length} of {game.seat_count} occupied</small>}</h3>
      <ul className="match-roster">
        {game.participants.map(player => <li key={player.seat}>
          <span className="match-seat">Seat {player.seat}</span>
          <span><strong><bdi>{seatLabel(player)}</bdi></strong>
            <small>{player.departed && "Departed · "}{player.host && "Host · "}{player.kind === "local_ai"
              ? <>System user{player.system_account && <> · <bdi>{player.system_account}</bdi></>}</>
              : player.kind === "codex" ? "Codex" : readableLabel(player.kind)}</small></span>
          {player.online != null && <span className={player.online ? "match-online" : "admin-muted"}>
            {player.online ? "Online" : "Offline"}</span>}
        </li>)}
      </ul>
      {game.online_window_seconds != null && <p className="admin-muted">
        Online means active on the site in the last {game.online_window_seconds} seconds.
      </p>}
    </>}
  </section>;
}
