const key = (id: string, course: string) => "np:tutorials:1:" + id + ":" + course;
export function complete(guestId: string, course: string) {
  try { localStorage.setItem(key(guestId, course), "done"); } catch { /* Storage is optional. */ }
}
export function finished(guestId: string, course: string) {
  try { return localStorage.getItem(key(guestId, course)) === "done"; } catch { return false; }
}
