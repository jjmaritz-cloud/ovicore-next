"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import styles from "./OviCoreFlockForm.module.css";

type Kind = "rearing" | "commercial";
type Values = Record<string, string>;
type Shed = { id: number; farm_id: number; farm_name: string; shed_name: string };
type Audit = { id: number; admin_name: string; reason: string; created_at: string; changes: Record<string, {previous: unknown; new: unknown}> };
type Props = { kind: Kind; companyId: number; flockId: number; location: string; bmpName: string; initial: Values; expected: string | null; destinations: Shed[]; onClose: () => void; onSaved: () => Promise<void>; onBMP: () => void };

export default function LayerFlockEditForm({kind, companyId, flockId, location, bmpName, initial, expected, destinations, onClose, onSaved, onBMP}: Props) {
  const rear = kind === "rearing";
  const placement = rear ? "placement_date" : "housed_date";
  const birds = rear ? "birds_placed" : "birds_housed";
  const end = rear ? "planned_transfer_date" : "planned_depletion_date";
  const closed = ["closed", "transferred", "depleted", "cancelled", "canceled"].includes(initial.status.toLowerCase());
  const statuses = rear ? ["Draft", "Planned", "Placed", "Growing", "Transfer Due", "Closed"] : ["Draft", "Planned", "Housed", "Active", "Depletion Due", "Depleted", "Closed"];
  const dialog = useRef<HTMLDialogElement>(null);
  const lock = useRef(false);
  const [values, setValues] = useState(initial);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [audit, setAudit] = useState<Audit[]>([]);
  const [auditError, setAuditError] = useState("");
  const [auditLoading, setAuditLoading] = useState(true);
  const [review, setReview] = useState(false);
  const path = `/api/layers/${kind}/flocks/${flockId}`;
  useEffect(() => { dialog.current?.showModal(); }, []);
  useEffect(() => {
    const c = new AbortController();
    fetch(`${path}/amendments?company_id=${companyId}`, {credentials: "include", cache: "no-store", signal: c.signal})
      .then(async r => { if (!r.ok) throw Error(`History unavailable (${r.status})`); return r.json(); })
      .then(data => { if (!c.signal.aborted) setAudit(data); })
      .catch(e => { if (!c.signal.aborted) setAuditError(e.message); })
      .finally(() => { if (!c.signal.aborted) setAuditLoading(false); });
    return () => c.abort();
  }, [path, companyId]);
  const get = (key: string) => values[key] ?? "";
  const set = (key: string, value: string) => { setValues(old => ({...old, [key]: value, ...(key === "destination_farm_id" ? {destination_shed_id: ""} : {})})); setReview(false); };
  const fields: {key: string; label: string; type?: string}[] = [
    {key: "flock_code", label: "Flock code"}, {key: "breed", label: "Breed / strain"},
    {key: "hatch_date", label: "Hatch date", type: "date"}, {key: placement, label: rear ? "Placement date" : "Housing date", type: "date"},
    {key: birds, label: rear ? "Birds placed" : "Birds housed", type: "number"}, {key: end, label: rear ? "Planned transfer date" : "Planned depletion date", type: "date"},
  ];
  const changed = Object.keys(initial).filter(k => get(k) !== initial[k]);
  const label = (k: string) => fields.find(f => f.key === k)?.label ?? k.replaceAll("_", " ");
  const show = (v: unknown) => v == null || v === "" ? "—" : String(v);
  const farms = Array.from(new Map(destinations.map(s => [s.farm_id, s.farm_name])).entries());
  async function submit(e: FormEvent) {
    e.preventDefault(); if (lock.current || !changed.length) return; setError("");
    if (!reason.trim()) {setError("Enter a reason for this amendment."); return;}
    if (changed.includes("flock_code") && !get("flock_code").trim()) {setError("Flock code is required."); return;}
    if (changed.includes(birds) && (!Number.isSafeInteger(Number(get(birds))) || Number(get(birds)) <= 0)) {setError("Enter a positive whole bird count."); return;}
    if (changed.some(k => ["hatch_date", placement, end].includes(k)) && (!get("hatch_date") || !get(placement) || get("hatch_date") > get(placement) || (get(end) && get(end) < get(placement)))) {setError("Check the date sequence: hatch, placement/housing, transfer/depletion."); return;}
    if (rear && changed.some(k => k.startsWith("destination_")) && ((get("destination_farm_id") || get("destination_shed_id")) && !destinations.some(s => String(s.id) === get("destination_shed_id") && String(s.farm_id) === get("destination_farm_id")))) {setError("Select both destination farm and shed, or leave both blank."); return;}
    if (!review) {setReview(true); return;}
    const body: Record<string, unknown> = {amendment_reason: reason.trim(), expected_last_saved_at: expected};
    for (const k of changed) body[k] = [birds, "destination_farm_id", "destination_shed_id"].includes(k) ? (get(k) ? Number(get(k)) : null) : ["hatch_date", placement, end, "breed"].includes(k) ? (get(k) || null) : get(k);
    lock.current = true; setBusy(true);
    try {
      const r = await fetch(path, {method: "PATCH", credentials: "include", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body)});
      if (!r.ok) { const data = await r.json().catch(() => null); throw Error(typeof data?.detail === "string" ? data.detail : `Amendment failed (${r.status}). Check fields or reload.`); }
      onClose(); await onSaved();
    } catch(e) {setError(e instanceof Error ? e.message : "Amendment failed");}
    finally {lock.current = false; setBusy(false);}
  }
  return <dialog ref={dialog} className={styles.dialog} aria-labelledby="edit-flock-title" onCancel={e => {e.preventDefault(); if (!busy) onClose();}}>
    <form onSubmit={submit}>
      <header className={styles.header}><div><small>OVICORE · ADMINISTRATOR ONLY</small><h2 id="edit-flock-title">Edit flock — {initial.flock_code}</h2></div><button type="button" onClick={onClose} disabled={busy} aria-label="Close">×</button></header>
      <div className={styles.body}>
        <div className={styles.context}><strong>{location}</strong><span>Company {companyId}</span></div>
        <p className={styles.hint}>Corrections affecting recorded production, completed transfers or activated BMP schedules are blocked until a historical reconciliation workflow is available. Physical moves must use a separate reviewed process. {closed && "Closed flocks: notes only."}</p>
        {error && <p role="alert" className={styles.error}>{error}</p>}
        <h3>Flock identity and lifecycle</h3>
        <div className={styles.grid}>{fields.map(f => <label key={f.key}>{f.label}<input type={f.type || "text"} min={f.type === "number" ? 1 : undefined} step={f.type === "number" ? 1 : undefined} value={get(f.key)} disabled={busy || closed} onChange={e => set(f.key, e.target.value)}/></label>)}
        <label>Status<select value={get("status")} disabled={busy || closed} onChange={e => set("status", e.target.value)}>{Array.from(new Set([initial.status, ...statuses])).map(s => <option key={s}>{s}</option>)}</select></label>
        {rear && <><label>Destination farm<select value={get("destination_farm_id")} disabled={busy || closed} onChange={e => set("destination_farm_id", e.target.value)}><option value="">None</option>{farms.map(([id,name]) => <option key={id} value={id}>{name}</option>)}</select></label><label>Destination shed<select value={get("destination_shed_id")} disabled={busy || closed} onChange={e => set("destination_shed_id", e.target.value)}><option value="">None</option>{destinations.filter(s => String(s.farm_id) === get("destination_farm_id")).map(s => <option key={s.id} value={s.id}>{s.shed_name}</option>)}</select></label></>}
        </div>
        <label>Notes<textarea rows={3} value={get("notes")} disabled={busy} onChange={e => set("notes", e.target.value)}/></label>
        <div className={styles.contactPanel}><strong>Assigned BMP: {bmpName}</strong><p className={styles.hint}>Use the approved programme assignment workflow. Existing completed activities and programme snapshots are retained.</p><button type="button" className={styles.contactButton} disabled={busy || changed.length > 0} onClick={onBMP}>Assign / review BMP</button></div>
        <label>Reason for new amendment (required)<textarea rows={3} maxLength={1000} value={reason} disabled={busy} onChange={e => {setReason(e.target.value); setReview(false);}}/></label>
        {review && <section className={styles.contactPanel} aria-label="Review changes"><strong>Review {changed.length} amendment(s)</strong>{changed.map(k => <div key={k}>{label(k)}: {show(initial[k])} → {show(get(k))}</div>)}<p className={styles.hint}>Confirm to record these changes and your reason in the audit history.</p></section>}
        <h3>Amendment history</h3>
        {auditLoading ? <p className={styles.hint}>Loading history…</p> : auditError ? <p role="alert" className={styles.error}>{auditError}</p> : !audit.length ? <p className={styles.hint}>No recorded amendments yet.</p> : audit.map(a => <details key={a.id} className={styles.contactPanel}><summary>{new Date(a.created_at).toLocaleString("en-AU", {timeZone:"Australia/Sydney"})} · {a.admin_name}</summary><p><strong>Reason for amendment:</strong> {a.reason}</p>{Object.entries(a.changes).map(([k,v]) => <div key={k}>{label(k)}: {show(v.previous)} → {show(v.new)}</div>)}</details>)}
      </div>
      <footer className={styles.footer}><button type="button" disabled={busy} onClick={onClose}>Cancel</button><button type="submit" className={styles.primary} disabled={busy || !changed.length || !reason.trim()}>{busy ? "Saving…" : review ? "Confirm & save" : "Review changes"}</button></footer>
    </form>
  </dialog>;
}
