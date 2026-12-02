"use client";

import { Suspense, useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "next/navigation";
import OviCoreMasterPage from "@/components/ovicore/OviCoreMasterPage";
import { useCurrentUser } from "@/hooks/useCurrentUser";

type Plan = { id: number; farm_name?: string; shed_name?: string; cycle_code?: string; placement_date?: string; processing_date?: string; planned_birds?: number; growout_days?: number };
const fields = [
  ["opening_birds", "Opening birds"], ["mortality_front", "Mortality – front"], ["mortality_middle", "Mortality – middle"], ["mortality_back", "Mortality – back"], ["mortality_other", "Mortality – other"],
  ["cull_legs", "Culls – legs"], ["cull_runts", "Culls – runts"], ["cull_beak", "Culls – beak"], ["cull_other", "Culls – other"], ["feed_kg", "Feed (kg)"], ["water_litres", "Water (L)"], ["body_weight_kg", "Bodyweight (kg)"],
] as const;
type Field = typeof fields[number][0];
type DailyRecord = { id: number; placement_plan_id: number; entry_date: string; closing_birds?: number | null; avg_weight_kg?: number | null; notes?: string | null } & Partial<Record<Field, number | null>>;
const isLoss = (key: Field) => key.startsWith("mortality_") || key.startsWith("cull_");
const day = (value: string) => Date.parse(`${value}T00:00:00Z`) / 86400000;
const today = () => { const n = new Date(); return `${n.getFullYear()}-${String(n.getMonth()+1).padStart(2,"0")}-${String(n.getDate()).padStart(2,"0")}`; };
async function request(url: string, init?: RequestInit) {
  const response = await fetch(url, {...init, credentials:"include", cache:"no-store"});
  if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(typeof body?.detail === "string" ? body.detail : `Request failed (${response.status})`); }
  return response.json();
}
function DailyEntry() {
  const params = useSearchParams();
  const {currentUser, loadingUser, userError} = useCurrentUser();
  const [remembered, setRemembered] = useState<number | null>(null);
  useEffect(() => { setRemembered(Number(localStorage.getItem("ovicore_selected_company_id")) || null); }, []);
  const requested = Number(params.get("company_id"));
  const company = currentUser?.is_global_admin ? (Number.isInteger(requested) && requested > 0 ? requested : remembered) : currentUser?.company_id;
  const [data, setData] = useState<{company:number; plans:Plan[]; records:DailyRecord[]} | null>(null);
  const [planId, setPlanId] = useState(0);
  const [date, setDate] = useState(today);
  const [values, setValues] = useState<Partial<Record<Field,string>>>({});
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);
  const [reload, setReload] = useState(0);
  useEffect(() => {
    if (!company) return;
    const controller = new AbortController();
    setData(null); setPlanId(0); setError("");
    const q = `?company_id=${company}`;
    void Promise.all([request(`/api/broilers/demand-plans${q}`, {signal:controller.signal}), request(`/api/broilers/performance${q}`, {signal:controller.signal})]).then(([plans,records]) => {
      if (!controller.signal.aborted) setData({company,plans,records});
    }).catch(e => {if (!controller.signal.aborted) setError(e instanceof Error ? e.message : "Unable to load daily records.");});
    return () => controller.abort();
  }, [company,reload]);
  const ready = data?.company === company ? data : null;
  const plans = ready?.plans.filter(p => p.placement_date && day(date) >= day(p.placement_date) && (!p.processing_date || day(date) <= day(p.processing_date)) && (p.processing_date || p.growout_days == null || day(date)-day(p.placement_date) <= p.growout_days)) ?? [];
  const plan = plans.find(p => p.id === planId);
  const history = ready?.records.filter(r => r.placement_plan_id === planId) ?? [];
  const existing = history.find(r => r.entry_date === date);
  const previous = history.filter(r => r.entry_date < date).sort((a,b) => b.entry_date.localeCompare(a.entry_date))[0];
  const opening = previous && day(date) - day(previous.entry_date) === 1 ? previous.closing_birds : plan?.placement_date === date ? plan.planned_birds : undefined;
  useEffect(() => {
    const initial: Partial<Record<Field,string>> = {};
    for (const [key] of fields) {
      const value = existing ? (key === "body_weight_kg" ? existing.body_weight_kg ?? existing.avg_weight_kg : existing[key]) : key === "opening_birds" ? opening : isLoss(key) ? 0 : undefined;
      initial[key] = value == null ? "" : String(value);
    }
    setValues(initial); setNotes(existing?.notes ?? "");
  }, [company,planId,date,existing,opening]);
  const losses = fields.filter(([key]) => isLoss(key)).reduce((sum,[key]) => sum + Number(values[key] || 0),0);
  const closing = values.opening_birds ? Number(values.opening_birds)-losses : null;
  async function save(event: FormEvent) {
    event.preventDefault();
    if (!company || !plan || !ready || existing || saving || date > today()) return;
    setError(""); setMessage("");
    if (!values.opening_birds || closing == null || !Number.isFinite(closing) || closing < 0) {setError("Enter opening birds and ensure losses do not exceed opening stock."); return;}
    const numbers: Partial<Record<Field,number>> = {};
    for (const [key] of fields) {
      if (values[key] === "" || values[key] == null) continue;
      const n = Number(values[key]);
      if (!Number.isFinite(n) || n < 0 || ((key === "opening_birds" || isLoss(key)) && !Number.isInteger(n))) {setError(`Invalid value: ${key}`); return;}
      numbers[key] = n;
    }
    setSaving(true);
    try {
      const query = `?company_id=${company}&placement_plan_id=${plan.id}`;
      const latest: DailyRecord[] = await request(`/api/broilers/performance${query}`);
      if (latest.some(r => r.placement_plan_id === plan.id && r.entry_date === date)) throw new Error("A record already exists. Refresh before continuing; no data was overwritten.");
      const saved: DailyRecord = await request("/api/broilers/performance", {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({company_id:company,placement_plan_id:plan.id,entry_date:date,age_days:day(date)-day(plan.placement_date!),...numbers,notes:notes.trim() || null})});
      setData(current => current?.company === company ? {...current,records:[...current.records,saved]} : current);
      setMessage("Daily record saved.");
    } catch(e) {setError(e instanceof Error ? e.message : "Save failed.");} finally {setSaving(false);}
  }
  return <OviCoreMasterPage module="broilers" eyebrow="OviCore Broiler Production" title="Daily Data Entry" description="Record daily shed performance. Existing records are protected from overwrite." actions={[{label:"Refresh",type:"refresh",onClick:()=>setReload(n=>n+1)}]}>
    <section style={{background:"white",border:"1px solid #dce9e2",borderRadius:12,padding:16,color:"#123e2f"}}>
      {userError || error ? <p role="alert" style={{color:"#b42318"}}>{userError || error}</p> : null}
      {message && <p role="status">{message}</p>}
      {loadingUser || (company && !ready && !error) ? <p>Loading flock records…</p> : !company ? <p>Select an authorised working company.</p> : null}
      <form onSubmit={save}>
        <div className="entry-grid"><label>Entry date<input type="date" required value={date} max={today()} disabled={saving} onChange={e=>{setDate(e.target.value);setPlanId(0);setMessage("");}}/></label><label>Farm / shed / flock<select required value={planId || ""} disabled={!ready || saving} onChange={e=>{setPlanId(Number(e.target.value));setMessage("");}}><option value="">Select flock</option>{plans.map(p=><option key={p.id} value={p.id}>{p.farm_name} / {p.shed_name} / {p.cycle_code || p.id}</option>)}</select></label></div>
        {plan && <><p>Age: {day(date)-day(plan.placement_date!)} days {existing ? "· Recorded entry (read only)" : "· New daily entry"}</p>
          <div className="entry-grid">{fields.map(([key,label])=><label key={key}>{label}<input type="number" min="0" step={key === "opening_birds" || isLoss(key) ? "1" : "any"} required={key === "opening_birds" || isLoss(key)} disabled={!!existing || saving} value={values[key] ?? ""} onChange={e=>setValues(v=>({...v,[key]:e.target.value}))}/></label>)}<label>Closing birds<output>{existing ? existing.closing_birds ?? "—" : closing ?? "—"}</output></label></div>
          <label style={{display:"grid",gap:5,marginTop:12}}>Comments<textarea rows={3} disabled={!!existing || saving} value={notes} onChange={e=>setNotes(e.target.value)}/></label>
          <button className="ovicore-btn ovicore-btn-primary" style={{marginTop:12}} type="submit" disabled={!!existing || saving || !ready}>{saving ? "Saving…" : existing ? "Already recorded" : "Save daily record"}</button></>}
      </form>
      <style jsx>{`.entry-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px}.entry-grid label{display:grid;gap:5;font-weight:600;font-size:12px}input,select,textarea,output{min-width:0;border:1px solid #cbdcd3;border-radius:6px;padding:9px;background:#fff;color:#123e2f}input:disabled,textarea:disabled{background:#f2f6f3}`}</style>
    </section>
  </OviCoreMasterPage>;
}
export default function Page(){return <Suspense fallback={null}><DailyEntry/></Suspense>;}
