import { artworkGenerationErrors } from "../artworkGeneration";
import { isPending, tileTitle, type Job, type WorkFace } from "./model";

export function RenderList({ jobs, review }: { jobs: { face: WorkFace; job: Job }[]; review: (key: string) => void }) {
  const pending = jobs.filter(({ job }) => isPending(job));
  const waiting = pending.filter(({ job }) => job.phase === "queued" || job.status === "submitting").length;
  return <section className="workbench-box" aria-label="Renders">
    <h3>Renders</h3>
    {pending.length > 0 && <p role="status">{pending.length - waiting} rendering · {waiting} queued</p>}
    <details><summary>View {jobs.length} {jobs.length === 1 ? "render" : "renders"}{jobs.some(item => item.job.status === "failed") && " · Needs attention"}</summary>
    <ul className="workbench-render-list">
      {[...jobs].sort((a, b) => Number(isPending(b.job)) - Number(isPending(a.job)) || a.job.started - b.job.started).map(({ face, job }) => {
        const label = job.applied ? "Applied" : job.status === "ready" ? "Ready for review" : job.status === "failed" ? "Needs attention"
          : job.status === "submitting" ? "Submitting" : job.phase === "queued" ? "Queued" : "In progress";
        return <li key={job.id}><button type="button" className="quiet-button" onClick={() => review(face.key)}>{tileTitle(face)}</button>
          <span>{label}</span>
          {job.failure && <span>{artworkGenerationErrors[job.failure] ?? job.failure}</span>}
        </li>;
      })}
    </ul></details>
  </section>;
}
