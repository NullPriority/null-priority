import { useAdminSnapshot } from "./useAdminSnapshot";

export type PlayerStats = {
  decks: number; published: number; games: number; completed: number; abandoned: number; hosted: number;
  last_game: string | null; following: number; liked: number;
};

const labels = {
  games: "Games played", completed: "Completed", abandoned: "Abandoned", hosted: "Hosted",
  decks: "Saved decks", published: "Public decks", following: "Decks followed", liked: "Decks liked",
};

export function AdminPlayerStats({ id }: { id: string }) {
  const { data, error } = useAdminSnapshot<PlayerStats>("/api/v1/admin/analytics?player=" + encodeURIComponent(id));
  if (error) return <p role="alert">Player statistics unavailable.</p>;
  if (!data) return <p role="status">Loading player statistics…</p>;
  return <section className="admin-activity" aria-label="Player statistics">
    <dl className="admin-player-numbers">
      {(Object.keys(labels) as (keyof typeof labels)[]).map(key => <div key={key}>
        <dt>{labels[key]}</dt><dd>{data[key].toLocaleString()}</dd>
      </div>)}
    </dl>
    <p>{data.last_game ? <>Last game started <time dateTime={data.last_game}>{new Date(data.last_game).toLocaleString()}</time>.</>
      : "No games played yet."} Practice and tutorial games excluded.</p>
  </section>;
}
