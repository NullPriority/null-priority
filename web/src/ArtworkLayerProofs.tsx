import { useEffect, useState } from "react";
import { request } from "./api";

const names = {
  illustration: "Full-bleed illustration", frame: "Transparent frame",
  foreground: "Foreground overlap", composite: "Composite before lettering",
};
type Proof = keyof typeof names;

export function ArtworkLayerProofs({ path, initiallyOpen = false }: { path: string; initiallyOpen?: boolean }) {
  const [open, setOpen] = useState(initiallyOpen);
  const [roles, setRoles] = useState<Proof[]>();
  const [selected, setSelected] = useState<Proof>();
  const [image, setImage] = useState<{ role: Proof; src: string }>();
  const [problem, setProblem] = useState("");

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setProblem("");
    void request<{ roles: Proof[] }>(path, { signal: controller.signal, cache: "no-store" })
      .then((result) => {
        if (controller.signal.aborted) return;
        setRoles(result.roles);
        setSelected((current) => current && result.roles.includes(current) ? current
          : result.roles.includes("composite") ? "composite" : result.roles[0]);
      }).catch(() => { if (!controller.signal.aborted) setProblem("Couldn’t load the available proofs."); });
    return () => controller.abort();
  }, [open, path]);

  useEffect(() => {
    if (!open || !selected) return;
    const controller = new AbortController();
    setProblem("");
    void request<{ png: string }>(path + "/" + selected, { signal: controller.signal, cache: "no-store" })
      .then(({ png }) => {
        if (!controller.signal.aborted) setImage({ role: selected, src: "data:image/png;base64," + png });
      }).catch(() => { if (!controller.signal.aborted) setProblem("Couldn’t load this proof."); });
    return () => controller.abort();
  }, [open, path, selected]);

  return <details className="artwork-layer-proofs" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Image generation proofs</summary>
    {open && <>
      {problem && <p role="alert">{problem}</p>}
      {roles?.length === 0 && <p>No proofs are ready. Reopen after this attempt finishes.</p>}
      {roles && roles.length > 0 && <label>View layer
        <select value={selected} onChange={(event) => setSelected(event.target.value as Proof)}>
          {roles.map((role) => <option key={role} value={role}>{names[role]}</option>)}
        </select>
      </label>}
      {image && image.role === selected && <figure>
        <img src={image.src} alt={names[image.role]} />
        <figcaption><a href={image.src} download={image.role + ".png"}>Download {names[image.role].toLowerCase()}</a></figcaption>
      </figure>}
    </>}
  </details>;
}
