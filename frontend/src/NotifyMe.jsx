import { useEffect, useState } from "react";
import { api } from "./api.js";

// "Notify me": asks the browser for permission and registers this phone for the order's updates.
function keyBytes(b64) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

const supported = () =>
  typeof window !== "undefined" && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

export default function NotifyMe({ pushKey, apiUrl }) {
  const [state, setState] = useState("idle"); // idle | on | busy | blocked | error | unsupported
  const [msg, setMsg] = useState("");
  const storeKey = "sadhana-notify:" + apiUrl;

  useEffect(() => {
    if (!supported()) return setState("unsupported");
    if (Notification.permission === "denied") return setState("blocked");
    if (Notification.permission === "granted" && localStorage.getItem(storeKey)) setState("on");
  }, [storeKey]);

  if (!pushKey || state === "unsupported") return null;

  async function turnOn() {
    setState("busy");
    try {
      const perm = await Notification.requestPermission();
      if (perm !== "granted") { setState(perm === "denied" ? "blocked" : "idle"); return; }
      const reg = (await navigator.serviceWorker.getRegistration()) || (await navigator.serviceWorker.register("/sw.js"));
      await navigator.serviceWorker.ready;
      let sub = await reg.pushManager.getSubscription();
      if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(pushKey) });
      const d = await api(apiUrl, { subscription: sub.toJSON() });
      if (!d.ok) throw new Error(d.message);
      localStorage.setItem(storeKey, "1");
      setState("on");
    } catch (e) {
      setMsg(e.message || "Could not turn on notifications.");
      setState("error");
    }
  }

  return (
    <div className="notify-box">
      <i className={"bi " + (state === "on" ? "bi-bell-fill" : "bi-bell")} aria-hidden="true" style={{ fontSize: "1.3rem", color: "var(--primary)" }} />
      <p className="small">
        {state === "on" && "Notifications are on. We will tell you on this phone when we reply or your order moves."}
        {state === "blocked" && "Notifications are blocked for this site. Allow them in your browser settings to get updates."}
        {state === "error" && msg}
        {(state === "idle" || state === "busy") && "Get a notification on this phone when we reply or your order moves."}
      </p>
      {(state === "idle" || state === "busy" || state === "error") && (
        <button type="button" className="btn btn-sm btn-primary" onClick={turnOn} disabled={state === "busy"}>
          {state === "busy" ? "Turning on..." : "Notify me"}
        </button>
      )}
    </div>
  );
}
