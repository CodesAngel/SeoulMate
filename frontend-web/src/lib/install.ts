// "Add to phone". Chrome, Edge and Android browsers offer it through an event that
// comes once, soon after the page opens, so it is caught here and kept.
type InstallEvent = Event & { prompt: () => Promise<unknown> };

let offer: InstallEvent | null = null;
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((listener) => listener());

if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    offer = event as InstallEvent;
    tell();
  });
  window.addEventListener("appinstalled", () => {
    offer = null;
    tell();
  });
}

export function onInstallChange(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** "ready": one tap adds it. "ios": Safari only does it from its own menu. "": not here, or already added. */
export function installState(): "" | "ready" | "ios" {
  if (window.matchMedia("(display-mode: standalone)").matches) return "";
  if (offer) return "ready";
  return /iPhone|iPad|iPod/.test(navigator.userAgent) && !("standalone" in navigator && navigator.standalone) ? "ios" : "";
}

export async function install() {
  await offer?.prompt();
  offer = null; // an offer works once
  tell();
}
