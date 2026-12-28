"use client";

import { Smartphone } from "lucide-react";
import { useSyncExternalStore } from "react";
import { install, installState, onInstallChange } from "@/lib/install";

export function InstallApp() {
  const state = useSyncExternalStore(onInstallChange, installState, () => "");
  if (!state) return null;
  return (
    <section className="install-app" aria-labelledby="install-app">
      <Smartphone size={24} aria-hidden="true" />
      <div>
        <h2 id="install-app">Add SeoulMate to your phone</h2>
        <p>{state === "ios" ? "In Safari, tap Share, then “Add to Home Screen”." : "It opens like an app."}</p>
      </div>
      {state === "ready" && <button type="button" className="outline-button" onClick={() => void install()}>Add</button>}
    </section>
  );
}
