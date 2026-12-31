// An image URL can be available a frame before its pixels, especially on
// the first public appearance of an opposing card. Keep that exact surface
// out of the compositor until decode completes. No new network request.
export function waitForPrint(image: HTMLImageElement, finish: (ready: boolean) => void, limit = 1600) {
  let live = true;
  const owner = image.ownerDocument.defaultView!;
  const src = image.getAttribute("src");
  const timer = owner.setTimeout(() => settle(false), limit);
  function cancel() {
    live = false;
    owner.clearTimeout(timer);
  }
  function settle(ok: boolean) {
    if (!live) return;
    cancel();
    if (image.isConnected && image.getAttribute("src") === src) {
      finish(ok && image.complete && image.naturalWidth > 0 && image.naturalHeight > 0);
    }
  }
  void image.decode().then(() => settle(true), () => settle(false));
  return cancel;
}
