"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname } from "next/navigation";

const IDLE_TIMEOUT_MS = 2 * 60 * 1000;
const WARNING_MS = 1 * 60 * 1000;
const ACTIVITY_EVENTS: Array<keyof WindowEventMap> = [
  "mousedown", "mousemove", "keydown", "scroll", "touchstart", "click",
];

type Phase = "active" | "warning" | "expired" | "manual";

export default function IdleLogout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const exempt = pathname === "/login" || pathname === "/forgot-password" ||
    pathname === "/reset-password" || pathname === "/mobile" || pathname.startsWith("/mobile/");
  const [phase, setPhase] = useState<Phase>("active");
  const phaseRef = useRef<Phase>("active");
  const deadline = useRef(0);
  const [seconds, setSeconds] = useState(Math.ceil(WARNING_MS / 1000));
  const [logoutStatus, setLogoutStatus] = useState<"pending" | "done" | "failed">("pending");
  const nextPath = useRef("/home");
  const dialog = useRef<HTMLDialogElement>(null);
  const busy = useRef(false);

  const changePhase = useCallback((value: Phase) => {
    phaseRef.current = value;
    setPhase(value);
  }, []);

  const finishLogout = useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    setLogoutStatus("pending");
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch("/api/auth/logout", {
        method: "POST", credentials: "include", cache: "no-store", signal: controller.signal,
      });
      if (!response.ok) throw new Error("Logout request failed");
      setLogoutStatus("done");
      if (phaseRef.current === "manual") window.location.replace("/login");
    } catch {
      // Never restore protected content if logout could not be confirmed.
      setLogoutStatus("failed");
    } finally {
      window.clearTimeout(timeout);
      busy.current = false;
    }
  }, []);

  const beginLogout = useCallback((reason: "expired" | "manual") => {
    if (phaseRef.current === "expired" || phaseRef.current === "manual") return;
    nextPath.current = window.location.pathname + window.location.search;
    document.documentElement.dataset.ovicoreSessionLocked = "true";
    changePhase(reason);
    try {
      window.localStorage.removeItem("ovicore_selected_company_id");
      window.localStorage.removeItem("ovicore_mobile_cached_user");
    } catch { /* Storage may be unavailable; still attempt server logout. */ }
    void finishLogout();
  }, [changePhase, finishLogout]);

  const checkDeadline = useCallback(() => {
    if (phaseRef.current === "expired" || phaseRef.current === "manual") return;
    const remaining = deadline.current - Date.now();
    if (remaining <= 0) {
      beginLogout("expired");
    } else if (remaining <= WARNING_MS) {
      setSeconds(Math.ceil(remaining / 1000));
      changePhase("warning");
    }
  }, [beginLogout, changePhase]);

  const staySignedIn = useCallback(() => {
    if (phaseRef.current !== "warning") return;
    if (Date.now() >= deadline.current) { beginLogout("expired"); return; }
    deadline.current = Date.now() + IDLE_TIMEOUT_MS;
    changePhase("active");
  }, [beginLogout, changePhase]);

  useEffect(() => {
    if (exempt) return;
    deadline.current = Date.now() + IDLE_TIMEOUT_MS;
    const onActivity = (event: Event) => {
      checkDeadline();
      if (phaseRef.current === "active") {
        deadline.current = Date.now() + IDLE_TIMEOUT_MS;
      } else if (!(event.target instanceof Node && dialog.current?.contains(event.target))) {
        // A suspended tab may wake on a click before React paints the modal.
        if (event.cancelable) event.preventDefault();
        event.stopImmediatePropagation();
      }
    };
    const tick = window.setInterval(checkDeadline, 1000);
    ACTIVITY_EVENTS.forEach(name => window.addEventListener(name, onActivity, { passive: false, capture: true }));
    document.addEventListener("visibilitychange", checkDeadline);
    window.addEventListener("focus", checkDeadline);
    window.addEventListener("pageshow", checkDeadline);
    return () => {
      window.clearInterval(tick);
      ACTIVITY_EVENTS.forEach(name => window.removeEventListener(name, onActivity, true));
      document.removeEventListener("visibilitychange", checkDeadline);
      window.removeEventListener("focus", checkDeadline);
      window.removeEventListener("pageshow", checkDeadline);
    };
  }, [exempt, checkDeadline]);

  useEffect(() => {
    const element = dialog.current;
    if (phase !== "active" && !exempt && element && !element.open) element.showModal();
    return () => { if (element?.open) element.close(); };
  }, [phase, exempt]);

  const locked = phase === "expired" || phase === "manual";
  const signIn = () => window.location.replace(`/login?reason=idle&next=${encodeURIComponent(nextPath.current)}`);

  return (
    <>
      {!locked || exempt ? children : <div className="session-locked" aria-hidden="true" />}
      {phase !== "active" && !exempt && (
        <dialog ref={dialog} className="session-dialog" aria-labelledby="session-title" aria-describedby="session-detail"
          onCancel={event => event.preventDefault()}>
          <div className="session-icon" aria-hidden="true">{locked ? "🔒" : "!"}</div>
          <div className="session-eyebrow">OVICORE · SESSION SECURITY</div>
          <h2 id="session-title">{phase === "expired" ? "Session expired" : phase === "manual" ? "Signing out" : "Are you still working?"}</h2>
          <p id="session-detail">{phase === "expired" ? "Your session has expired due to inactivity. Sign in again to continue." : phase === "manual" ? "Your OviCore session is being closed." : "OviCore will sign you out due to inactivity. Save any unfinished work after choosing Stay signed in."}</p>
          {phase === "warning" && <div className="session-countdown" aria-label="Time remaining">{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}</div>}
          {locked && logoutStatus === "pending" && <p role="status">Closing your session…</p>}
          {locked && logoutStatus === "failed" && <p role="alert">Could not confirm sign-out. Your screen remains locked. Check your connection and retry.</p>}
          <div className="session-actions">
            {phase === "warning" ? <><button type="button" className="secondary" onClick={() => beginLogout("manual")}>Sign out now</button><button type="button" autoFocus onClick={staySignedIn}>Stay signed in</button></> : logoutStatus === "failed" ? <button type="button" onClick={() => void finishLogout()}>Retry sign-out</button> : phase === "expired" ? <button type="button" disabled={logoutStatus !== "done"} onClick={signIn}>Sign in again</button> : null}
          </div>
        </dialog>
      )}
      <style jsx>{`
        .session-locked { position: fixed; inset: 0; background: #aeb5b1; z-index: 99998; }
        .session-dialog { position: fixed; inset: 0; margin: auto; width: min(calc(100% - 32px), 440px); max-height: calc(100% - 32px); overflow: auto; box-sizing: border-box; padding: 26px; border: 1px solid #d7e5dc; border-radius: 16px; background: white; color: #123d2e; box-shadow: 0 24px 70px #10271c55; }
        .session-dialog::backdrop { background: rgba(35, 43, 39, .66); backdrop-filter: grayscale(1) blur(8px); }
        .session-icon { display: grid; place-items: center; width: 44px; height: 44px; border-radius: 12px; background: #fff2d9; color: #946000; font-size: 24px; font-weight: 800; margin-bottom: 14px; }
        .session-eyebrow { color: #687970; font-size: 11px; font-weight: 800; letter-spacing: .08em; }
        h2 { margin: 8px 0; font-size: 25px; line-height: 1.2; }
        p { font-size: 14px; line-height: 1.6; color: #53665c; margin: 10px 0; }
        .session-countdown { font-size: 34px; font-variant-numeric: tabular-nums; font-weight: 750; color: #946000; margin-top: 14px; }
        .session-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 10px; margin-top: 22px; }
        button { min-height: 44px; padding: 10px 16px; border: 1px solid #086445; border-radius: 8px; background: #086445; color: white; font-size: 14px; font-weight: 700; cursor: pointer; }
        button.secondary { background: white; color: #31594a; border-color: #ccdcd3; }
        button:disabled { opacity: .5; cursor: wait; }
      `}</style>
    </>
  );
}
