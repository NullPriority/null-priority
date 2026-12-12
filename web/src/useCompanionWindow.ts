import { useCallback, useEffect, useRef, useState } from "react";

function stylesheetText(link: HTMLLinkElement): string | undefined {
  try {
    if (!link.sheet || new URL(link.href).origin !== window.location.origin) return undefined;
    const rules = Array.from(link.sheet.cssRules, rule => rule.cssText).join("\n");
    return rules.replace(/url\((?:"([^"]*)"|'([^']*)'|([^\s"'()]+))\)/gi, (match, double, single, bare) => {
      const url = String(double ?? single ?? bare ?? "");
      if (!url || url.startsWith("#") || url.startsWith("/") || /^[a-z][\w+.-]*:/i.test(url)) return match;
      return 'url("' + new URL(url, link.href).href + '")';
    });
  } catch {
    return undefined;
  }
}

export function useCompanionWindow(title: string, features: string) {
  const companion = useRef<Window | null>(null);
  const [host, setHost] = useState<HTMLElement | null>(null);
  const close = useCallback(() => {
    const popup = companion.current;
    if (!popup) return;
    companion.current = null;
    setHost(null);
    if (!popup.closed) popup.close();
  }, []);
  useEffect(() => {
    window.addEventListener("pagehide", close);
    return () => {
      window.removeEventListener("pagehide", close);
      close();
    };
  }, [close]);

  function open() {
    if (companion.current && !companion.current.closed) {
      companion.current.focus();
      return true;
    }
    const popup = window.open("", "_blank", `popup,${features}`);
    if (!popup) return false;
    companion.current = popup;
    popup.document.title = title;
    popup.document.documentElement.lang = document.documentElement.lang || "en";
    for (const source of document.querySelectorAll<HTMLLinkElement | HTMLStyleElement>("link[rel=stylesheet], style")) {
      if (source instanceof HTMLLinkElement) {
        if (source.disabled) continue;
        const content = stylesheetText(source);
        if (content !== undefined) {
          const style = popup.document.createElement("style");
          style.media = source.media;
          style.textContent = content;
          popup.document.head.append(style);
          continue;
        }
        const sheet = popup.document.createElement("link");
        sheet.rel = "stylesheet";
        sheet.media = source.media;
        if (source.integrity || new URL(source.href).origin !== window.location.origin) {
          sheet.crossOrigin = source.crossOrigin;
          sheet.integrity = source.integrity;
        }
        sheet.href = source.href;
        popup.document.head.append(sheet);
      } else {
        const style = popup.document.createElement("style");
        style.media = source.media;
        style.textContent = source.textContent;
        popup.document.head.append(style);
      }
    }
    const node = popup.document.createElement("div");
    popup.document.body.append(node);
    popup.addEventListener("pagehide", () => {
      if (companion.current !== popup) return;
      companion.current = null;
      setHost(null);
    }, { once: true });
    setHost(node);
    return true;
  }

  return { host, open, close };
}
