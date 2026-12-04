import { useEffect, useState } from "react";

export function FullscreenToggle() {
  const [fullscreen, setFullscreen] = useState(() => Boolean(document.fullscreenElement));
  const [problem, setProblem] = useState("");

  useEffect(() => {
    function update() {
      setFullscreen(Boolean(document.fullscreenElement));
      setProblem("");
    }
    document.addEventListener("fullscreenchange", update);
    return () => document.removeEventListener("fullscreenchange", update);
  }, []);

  if (!document.fullscreenEnabled) return null;

  async function toggle() {
    setProblem("");
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else {
        await document.documentElement.requestFullscreen();
      }
    } catch {
      setProblem("Fullscreen is unavailable in this browser window.");
    }
  }

  return <>
    <button className="secondary-button" type="button" onClick={() => void toggle()}>
      {fullscreen ? "Exit fullscreen" : "Fullscreen"}
    </button>
    {problem && <span role="status">{problem}</span>}
  </>;
}
