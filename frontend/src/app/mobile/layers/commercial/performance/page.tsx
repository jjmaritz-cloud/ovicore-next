"use client";
import LayerNav from "../../../LayerNav";
import MobileWorkspaceLinks from "../../../MobileWorkspaceLinks";

import Image from "next/image";
import { useEffect, useMemo, useState } from "react";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import styles from "../mobileLayers.module.css";
import PerformanceGraph from "../../../PerformanceGraph";
import graphStyles from "../../../performanceGraph.module.css";

type Flock = { id: number; farm_name: string; shed_name: string; flock_code: string; hatch_date?: string | null; placement_date?: string | null; age_at_placement_weeks?: number | null };
type Row = {
  entry_date: string;
  age_weeks?: number | null;
  flock_age_weeks?: number | null;
  age_in_weeks?: number | null;
  production_pct?: number | null;
  cumulative_mortality_pct?: number | null;
  egg_weight_g?: number | null;
  feed_g_bird_day?: number | null;
  water_ml_bird_day?: number | null;
  water_intake_ml_bird_day?: number | null;
  eggs_per_bird_cumulative?: number | null;
  bodyweight_g?: number | null;
  production_standard_pct?: number | null;
  mortality_standard_pct?: number | null;
  egg_weight_standard_g?: number | null;
  feed_standard_g_bird_day?: number | null;
  eggs_per_bird_standard?: number | null;
  bodyweight_standard_g?: number | null;
};
type Key = "production" | "mortality" | "eggWeight" | "feed" | "water" | "eggs" | "bodyweight";
type MetricDef = { key: Key; label: string; short: string; unit: string; color: string; value: (row: Row) => number | null };
const defs: MetricDef[] = [
  { key: "production", short: "Production", label: "Hen-day production", unit: "%", color: "#1680d5", value: r => r.production_pct ?? null },
  { key: "mortality", short: "Mortality", label: "Cumulative mortality", unit: "%", color: "#e44c59", value: r => r.cumulative_mortality_pct ?? null },
  { key: "eggWeight", short: "Egg wt", label: "Egg weight", unit: "g", color: "#23a56c", value: r => r.egg_weight_g ?? null },
  { key: "feed", short: "Feed", label: "Feed intake", unit: "g/bird/day", color: "#f68b27", value: r => r.feed_g_bird_day ?? null },
  { key: "water", short: "Water", label: "Water intake", unit: "mL/bird/day", color: "#55a5b3", value: r => r.water_ml_bird_day ?? r.water_intake_ml_bird_day ?? null },
  { key: "eggs", short: "Eggs/bird", label: "Eggs per bird", unit: "", color: "#8250ce", value: r => r.eggs_per_bird_cumulative ?? null },
  { key: "bodyweight", short: "Body wt", label: "Bodyweight", unit: "g", color: "#9c634d", value: r => r.bodyweight_g ?? null },
];
function companyIdFromUser(u: any) {
  if (!u) return null;
  if (!u.is_global_admin) return u.company_id;
  if (typeof window === "undefined") return null;
  const n = Number(localStorage.getItem("ovicore_selected_company_id"));
  return Number.isInteger(n) && n > 0 ? n : null;
}
function standardValue(row:Row,key:Key):number|null{switch(key){case "production":return row.production_standard_pct??null;case "mortality":return row.mortality_standard_pct??null;case "eggWeight":return row.egg_weight_standard_g??null;case "feed":return row.feed_standard_g_bird_day??null;case "eggs":return row.eggs_per_bird_standard??null;case "bodyweight":return row.bodyweight_standard_g??null;default:return null;}}
function ageLabel(row:Row,flock?:Flock){const age=row.age_weeks??row.flock_age_weeks??row.age_in_weeks;if(typeof age==="number"&&Number.isFinite(age))return `${Math.floor(age)}w`;const t=Date.parse(row.entry_date.slice(0,10));const hatch=flock?.hatch_date?Date.parse(flock.hatch_date.slice(0,10)):NaN;const placement=flock?.placement_date?Date.parse(flock.placement_date.slice(0,10)):NaN;if(Number.isFinite(t)&&Number.isFinite(hatch))return `${Math.floor((t-hatch)/604800000)}w`;if(Number.isFinite(t)&&Number.isFinite(placement)&&typeof flock?.age_at_placement_weeks==="number")return `${Math.floor((t-placement)/604800000)+flock.age_at_placement_weeks}w`;return row.entry_date.slice(5,10);}

export default function MobileLayerPerformance() {
  const { currentUser } = useCurrentUser();
  const companyId = useMemo(() => companyIdFromUser(currentUser), [currentUser]);
  const [flocks,setFlocks] = useState<Flock[]>([]), [flockId,setFlockId] = useState<number | "">("");
  const [rows,setRows] = useState<Row[]>([]), [metric,setMetric] = useState<Key>("production");
  const [msg,setMsg] = useState("");
  useEffect(() => {if(!companyId)return;let cancelled=false;void(async()=>{try{const r=await fetch(`/api/layers/commercial/flocks?company_id=${companyId}`,{credentials:"include"});if(!r.ok)throw new Error();const d:Flock[]=await r.json();if(!cancelled){setFlocks(d);setFlockId(d[0]?.id??"");}}catch{if(!cancelled)setMsg("Could not load flocks.");}})();return()=>{cancelled=true;};},[companyId]);
  useEffect(() => {if(!companyId||!flockId)return;let cancelled=false;setRows([]);void(async()=>{try{const r=await fetch(`/api/layers/commercial/performance?company_id=${companyId}&flock_id=${flockId}`,{credentials:"include",cache:"no-store"});if(!r.ok)throw new Error(`Could not load performance (${r.status}).`);const d:Row[]=await r.json();if(!cancelled){setRows(d);localStorage.setItem(`ovicore_mobile_layer_perf_${companyId}_${flockId}`,JSON.stringify(d));setMsg("");}}catch(e){if(cancelled)return;const raw=localStorage.getItem(`ovicore_mobile_layer_perf_${companyId}_${flockId}`);if(raw){try{setRows(JSON.parse(raw));setMsg("Offline mode: showing last synced performance.");}catch{setMsg("Could not read offline performance data.");}}else setMsg(e instanceof Error?e.message:"Could not load performance.");}})();return()=>{cancelled=true;};},[companyId,flockId]);
  const ordered=useMemo(()=>[...rows].sort((a,b)=>a.entry_date.localeCompare(b.entry_date)),[rows]);
  const chosen=defs.find(d=>d.key===metric)!;
  const flock=flocks.find(f=>f.id===Number(flockId));
  const flockName=flock?`${flock.farm_name} · ${flock.shed_name}`:"Commercial Layers";
  const points=useMemo(()=>ordered.map(row=>({key:row.entry_date,label:ageLabel(row,flock),actual:chosen.value(row),standard:standardValue(row,metric)})),[ordered,flock,chosen,metric]);
  return <main className={styles.shell}>
    <header className={styles.header}><div className={styles.brand}><Image src="/assets/ovicore-icon.png" alt="OviCore" width={28} height={28}/><div><strong>Performance graphs</strong><span>{flockName}</span></div></div><MobileWorkspaceLinks/></header>
    <div className={styles.content}>{msg&&<div className={styles.notice}>{msg}</div>}
    <div className={graphStyles.selector}><label>Flock<select aria-label="Select flock" value={flockId} onChange={e=>{setRows([]);setFlockId(Number(e.target.value));}}>{!flocks.length&&<option value="">No flocks available</option>}{flocks.map(f=><option key={f.id} value={f.id}>{f.farm_name} / {f.shed_name} / {f.flock_code}</option>)}</select></label></div>
    {flock&&<PerformanceGraph key={flock.id} data={points} metric={metric} options={defs.map(d=>({value:d.key,label:d.label}))} onMetricChange={setMetric} unit={chosen.unit} decimals={metric==="bodyweight"?0:metric==="mortality"?2:1} defaultWeekly weeklyMethod={["mortality","eggs","bodyweight"].includes(metric)?"last":"average"}/>}
    </div><LayerNav active="Graphs"/>
  </main>;
}
