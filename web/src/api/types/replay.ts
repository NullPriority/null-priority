export type ClipAudience = "self" | "table" | "public_preview";
export type ReplayChapter = {
  id: string; label: string; kind: "turn" | "stack" | "bookmark";
  first_command: number; last_command: number;
};
export type ReplayChapterIndex = { chapters: ReplayChapter[]; spectator: boolean; public_table: boolean };
export type ReplayClipFrame = {
  command: number;
  turn: { seq?: number; active?: string; phase?: string; step?: string };
  players: Record<string, { life: number; hand_n: number; hand?: { n?: string }[]; bf?: { n?: string }[] }>;
  stack: { label?: string }[];
};
export type ReplayClipPreview = {
  clip_id: string;
  game_id: string;
  audience: ClipAudience;
  expires_at: string;
  author: boolean;
  consents_required: number;
  consents_given: number;
  can_consent: boolean;
  share_preview: ReplayClipFrame[];
  requester_preview?: ReplayClipFrame[];
};
