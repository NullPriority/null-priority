import { api, request } from "../../api";

export const topics = {
  types: ["Reading the battlefield", "Explore permanent types, then spend loyalty to draw with Jace."],
  strike: ["Color and combat", "Explore five colors. Compare first strike, double strike and deathtouch."],
  keywords: ["Ready to block", "Stop a flyer. Learn how haste, reach, vigilance, trample and lifelink interact."],
  counters: ["Three becomes four", "Choose X and see how Hardened Scales changes the result."],
  attachments: ["When a creature leaves", "Equip a creature and enchant it. Predict what stays behind."],
  copy: ["Survive the next attack", "Puzzle 2 · You have three mana and six life. Find a way past a Dragon."],
  response: ["Let them commit first", "Puzzle 3 · Defend, wait for the right moment, then attack for the win."],
} as const;
export type Topic = keyof typeof topics;
export const kenrith: Topic[] = ["types","strike","keywords","attachments"];
export const puzzles: Topic[] = ["counters","copy","response"];
export const order = [...kenrith,...puzzles];
export function progress(guestId:string) {
  const completed=kenrith.filter(key=>finished(guestId,key));
  return {
    resume:kenrith.find(key=>!completed.includes(key)) ?? kenrith[0],
    count:completed.length, done:completed.length===kenrith.length
  };
}
export function boardTopic(token?: string): Topic | undefined {
  return order.find(key => key === token);
}
const warming = new Map<Topic | "duel",Promise<void>>();
export function preparePosition(key:Topic | "duel") {
  if(warming.has(key))return;
  // The server constructs only an anonymous position. Start still owns
  // the new game, visibility checks, room and subscription.
  const pending=request<{ready:boolean}>("/api/v1/me/practice/learn/"+key+"/prepare",{method:"POST"})
    .then(()=>{},()=>{}).finally(()=>warming.delete(key));
  warming.set(key,pending);
}
export async function startPosition(key: Topic | "duel" | "table", cancelled?: AbortSignal) {
  // A cancelled fetch can still create a match. Keep its response so an abandoned
  // picker can release only the lesson it actually created.
  const game = await request<{game_id:string;room_id:string}>("/api/v1/me/practice/learn/"+key,{method:"POST"});
  if (cancelled?.aborted) await api.leaveGameRoom(game.game_id);
  return game;
}
export function remember(guestId:string,key:Topic) {
  try { localStorage.setItem("np:board:v1:"+guestId+":"+key,"done"); } catch { /* optional */ }
}
export function finished(guestId:string,key:Topic) {
  try { return localStorage.getItem("np:board:v1:"+guestId+":"+key)==="done"; } catch { return false; }
}
