type InstallEvent = Event & { prompt: () => Promise<{ outcome: string }> };

let saved: InstallEvent | undefined;
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((listener) => listener());

window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  saved = event as InstallEvent;
  tell();
});
window.addEventListener("appinstalled", () => {
  saved = undefined;
  tell();
});

export const isInstalled = () => matchMedia("(display-mode: standalone)").matches;

export function onInstallChange(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** Opens the browser's own install window. Returns help text when the browser has none. */
export async function install(): Promise<string> {
  if (isInstalled()) return "It is already installed.";
  if (saved) {
    const event = saved;
    saved = undefined;
    const { outcome } = await event.prompt();
    return outcome === "accepted" ? "Installed. Look for the icon." : "";
  }
  if (/iphone|ipad/i.test(navigator.userAgent))
    return "In Safari, tap Share, then Add to Home Screen.";
  if (/android/i.test(navigator.userAgent))
    return "Open the browser menu, then tap Install app or Add to Home screen.";
  return "In Chrome or Edge, open the browser menu and choose to install this page as an app.";
}

if (import.meta.env.PROD && "serviceWorker" in navigator)
  window.addEventListener("load", () => void navigator.serviceWorker.register("/sw.js"));
