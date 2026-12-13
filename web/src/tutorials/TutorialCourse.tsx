import { lazy, Suspense } from "react";
import type { Room } from "../api";
import { complete } from "./TutorialHub";

const Gameplay = lazy(() => import("./gameplay/GameplayTutorial").then(m => ({ default: m.GameplayTutorial })));
const Editor = lazy(() => import("./editor/DeckEditorTutorial").then(m => ({ default: m.DeckEditorTutorial })));
const FirstMatch = lazy(() => import("./FirstMatch"));

export default function TutorialCourse({ guestId, course, permission, onRoom, navigate }: {
  guestId: string; course: "gameplay" | "editor" | "match";
  permission?: boolean; onRoom: (room: Room, code: string) => void; navigate: (path: string) => void;
}) {
  const onExit = () => navigate("#/tutorials");
  function finish(path = "") {
    complete(guestId, course);
    navigate(path);
  }
  return <Suspense fallback={<main className="loading-screen" role="status">Preparing your lesson…</main>}>
    {course === "gameplay" ? <Gameplay onExit={onExit} onComplete={() => finish()} onPractice={() => finish("#/tutorials/match")} />
      : course === "editor" ? <Editor onExit={onExit} onComplete={() => finish()} />
      : <FirstMatch onExit={onExit} onHome={() => navigate("")} permission={permission} onRoom={onRoom} />}
  </Suspense>;
}
