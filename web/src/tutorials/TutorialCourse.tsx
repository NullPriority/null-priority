import { lazy, Suspense } from "react";
import type { Room } from "../api";
import { complete } from "./TutorialHub";

const Gameplay = lazy(() => import("./gameplay/StartLesson"));
const Editor = lazy(() => import("./editor/DeckEditorTutorial").then(m => ({ default: m.DeckEditorTutorial })));
const FirstMatch = lazy(() => import("./FirstMatch"));

export default function TutorialCourse({ guestId, course, permission, onRoom, onGame, navigate }: {
  guestId: string; course: "gameplay" | "editor" | "match";
  onGame: (gameId: string, roomId?: string) => void;
  permission?: boolean; onRoom: (room: Room, code: string) => void; navigate: (path: string) => void;
}) {
  const onExit = () => navigate("#/tutorials");
  function finish(path = "") {
    complete(guestId, course);
    navigate(path);
  }
  return <Suspense fallback={<main className="loading-screen" role="status">Preparing your lesson…</main>}>
    {course === "gameplay" ? <Gameplay onExit={onExit} onGame={onGame} />
      : course === "editor" ? <Editor onExit={onExit} onComplete={() => finish()} />
      : <FirstMatch onExit={onExit} onHome={() => navigate("")} permission={permission} onRoom={onRoom} />}
  </Suspense>;
}
