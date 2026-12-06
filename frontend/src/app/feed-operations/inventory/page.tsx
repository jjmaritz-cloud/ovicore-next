"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import styles from "./page.module.css";

type Site = { id: number; name: string; active: boolean };
type Observation={id:number;stock_t:number;kind:string;notes:string;actor_id:number;recorded_at:string};
type Shed=Site & {capacity_t:number|null;latest:Observation|null};
type FarmData={farm_active:boolean;sheds:Shed[]};
const endpoint = "/api/feed-operations/silos";
const inventory = "/api/feed-operations/shed-inventory";
async function request<T>(url:string,init:RequestInit={}):Promise<T>{
  const r=await fetch(url,{...init,credentials:"include",cache:"no-store"});
  if(!r.ok){let message=`Request failed (${r.status})`;try{const body=await r.json();if(typeof body.detail==="string")message=body.detail;else if(Array.isArray(body.detail))message=body.detail.map((v:{msg?:string})=>v.msg||"Invalid value").join("; ");}catch{}throw new Error(message);}
  return r.json();
}
function err(e:unknown){return e instanceof Error?e.message:String(e);}
function Inventory(){
  const params=useSearchParams();
  const {currentUser,loadingUser,userError}=useCurrentUser();
  const [selectedCompany,setSelectedCompany]=useState(0);
  useEffect(()=>{setSelectedCompany(Number(window.localStorage.getItem("ovicore_selected_company_id"))||0);},[params]);
  const companyId=currentUser?.is_global_admin?Number(params.get("company_id"))||selectedCompany:currentUser?.company_id||0;
  const editor=!!(currentUser?.is_global_admin||currentUser?.is_company_admin);
  return <main className={styles.page}><header className={styles.hero}><div><span>OVICORE / FEED OPERATIONS</span><h1>Feed Inventory</h1><p>Manage allocated shed storage and verified feed stock.</p></div><Link href={`/feed-operations${companyId?`?company_id=${companyId}`:""}`}>Feed Operations</Link></header>
    {loadingUser?<p>Loading your permissions…</p>:userError?<p role="alert">{userError}</p>:!companyId?<p>Select a company from OviCore Home before opening Feed Inventory.</p>:<CompanyRegister key={`${currentUser?.id}:${companyId}`} companyId={companyId} editor={editor}/>}
  </main>;
}
function CompanyRegister({companyId,editor}:{companyId:number;editor:boolean}){
  const [farms,setFarms]=useState<Site[]>([]);const [farm,setFarm]=useState(0);const [error,setError]=useState("");const [loading,setLoading]=useState(true);
  useEffect(()=>{const c=new AbortController();request<Site[]>(`${endpoint}/farms?company_id=${companyId}`,{signal:c.signal}).then(v=>{if(!c.signal.aborted){setFarms(v);setFarm(v.find(x=>x.active)?.id||v[0]?.id||0);setLoading(false);}}).catch(e=>{if(!c.signal.aborted){setError(err(e));setLoading(false);}});return()=>c.abort();},[companyId]);
  return <><div className={styles.toolbar}><strong>Shed feed management</strong><label>Farm <select value={farm} onChange={e=>setFarm(Number(e.target.value))} disabled={loading}><option value={0}>Select farm</option>{farms.map(f=><option key={f.id} value={f.id}>{f.name}{!f.active?" (inactive)":""}</option>)}</select></label></div>{error&&<p className={styles.error} role="alert">{error}</p>}{loading?<p>Loading farms…</p>:farm?<FarmRegister key={farm} companyId={companyId} farmId={farm} editor={editor}/>:<p>No accessible farms found.</p>}</>;
}
function FarmRegister({companyId,farmId,editor}:{companyId:number;farmId:number;editor:boolean}){
 const [data,setData]=useState<FarmData|null>(null),[error,setError]=useState(""),[message,setMessage]=useState(""),[busy,setBusy]=useState(false),[reload,setReload]=useState(0);
 const [draft,setDraft]=useState<{shed:Shed;mode:"capacity"|"stock";value:string;notes:string}|null>(null);
 const [history,setHistory]=useState<{name:string;rows:Observation[]}|null>(null);
 const q=`?company_id=${companyId}&farm_id=${farmId}`;
 useEffect(()=>{const c=new AbortController();request<FarmData>(inventory+q,{signal:c.signal}).then(v=>{if(!c.signal.aborted)setData(v)}).catch(e=>{if(!c.signal.aborted){setData(null);setError(err(e))}});return()=>c.abort()},[q,reload]);
 async function save(){if(!draft||busy)return;setBusy(true);setError("");setMessage("");try{const isCap=draft.mode==="capacity";await request(`${inventory}/${draft.shed.id}/${draft.mode}${q}`,{method:isCap?"PUT":"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(isCap?{capacity_t:draft.value}:{stock_t:draft.value,kind:draft.shed.latest?"stocktake":"opening",notes:draft.notes})});setDraft(null);setHistory(null);setMessage("Saved successfully.");setReload(n=>n+1)}catch(e){setError(err(e))}finally{setBusy(false)}}
 async function showHistory(s:Shed){setBusy(true);setError("");try{setHistory({name:s.name,rows:await request<Observation[]>(`${inventory}/${s.id}/history${q}`)})}catch(e){setError(err(e))}finally{setBusy(false)}}
 const active=data?.sheds.filter(s=>s.active)||[];const known=active.filter(s=>s.latest!==null);const configured=active.filter(s=>s.capacity_t!==null);
 const fmt=(n:number|null)=>n===null?"Not recorded":`${n.toLocaleString(undefined,{maximumFractionDigits:3})} t`;
 return <>{error&&<p role="alert" className={styles.error}>{error}</p>}{message&&<p role="status" className={styles.message}>{message}</p>}{!data?<p>{error?"Unable to load inventory.":"Loading sheds…"} <button onClick={()=>{setError("");setReload(n=>n+1)}}>Retry</button></p>:<>
 <div className={styles.stats}><div><small>Active sheds</small><strong>{active.length}</strong></div><div><small>Allocated capacity ({configured.length}/{active.length} sheds)</small><strong>{fmt(configured.length?configured.reduce((a,s)=>a+(s.capacity_t||0),0):null)}</strong></div><div><small>Last recorded stock ({known.length}/{active.length} sheds)</small><strong>{fmt(known.length?known.reduce((a,s)=>a+(s.latest?.stock_t||0),0):null)}</strong></div><div><small>Stock not recorded</small><strong>{active.length-known.length}</strong></div></div>
 <section className={styles.panel}><h2>Stock by shed</h2><p>Enter only the distinct quantity and capacity allocated to each shed. Do not count shared storage twice. Last recorded stock is a snapshot, not a calculated current balance.</p><div className={styles.tableWrap}><table><thead><tr>{["Shed","Allocated capacity","Last recorded stock","Recorded at","Status","Actions"].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{data.sheds.map(s=><tr key={s.id}><td><b>{s.name}</b></td><td>{fmt(s.capacity_t)}</td><td>{fmt(s.latest?.stock_t??null)}</td><td>{s.latest?new Date(s.latest.recorded_at).toLocaleString():"—"}</td><td>{!s.active?"Inactive":!s.latest?"Not recorded":"Recorded"}</td><td>{editor&&data.farm_active&&s.active&&<button disabled={busy||!!draft} onClick={()=>setDraft({shed:s,mode:"capacity",value:s.capacity_t===null?"":String(s.capacity_t),notes:""})}>Capacity</button>} {data.farm_active&&s.active&&s.capacity_t!==null&&<button disabled={busy||!!draft} onClick={()=>setDraft({shed:s,mode:"stock",value:"",notes:""})}>{s.latest?"Stocktake":"Opening stock"}</button>} <button disabled={busy} onClick={()=>showHistory(s)}>History</button></td></tr>)}</tbody></table>{!data.sheds.length&&<p>No sheds registered for this farm.</p>}</div></section>
 {draft&&<section className={styles.panel}><h2>{draft.shed.name} · {draft.mode==="capacity"?"Allocated storage capacity":draft.shed.latest?"Record stocktake":"Record opening stock"}</h2><form onSubmit={e=>{e.preventDefault();void save()}}><div className={styles.fields}><label>Tonnes<input required type="number" min={draft.mode==="capacity"?"0.001":"0"} step="0.001" value={draft.value} onChange={e=>setDraft({...draft,value:e.target.value})}/></label>{draft.mode==="stock"&&<label>Notes (optional)<textarea maxLength={500} value={draft.notes} onChange={e=>setDraft({...draft,notes:e.target.value})}/></label>}</div><div className={styles.toolbar}><button className={styles.primary} disabled={busy}>Save</button><button type="button" disabled={busy} onClick={()=>setDraft(null)}>Cancel</button></div></form></section>}
 {history&&<section className={styles.panel}><div className={styles.toolbar}><h2>{history.name} · Stock history</h2><button onClick={()=>setHistory(null)}>Close</button></div><div className={styles.tableWrap}><table><thead><tr>{["Date","Type","Tonnes","Recorded by (ID)","Notes"].map(h=><th key={h}>{h}</th>)}</tr></thead><tbody>{history.rows.map(x=><tr key={x.id}><td>{new Date(x.recorded_at).toLocaleString()}</td><td>{x.kind}</td><td>{fmt(x.stock_t)}</td><td>{x.actor_id}</td><td>{x.notes}</td></tr>)}</tbody></table>{!history.rows.length&&<p>No stock observations yet.</p>}</div></section>}
 <p className={styles.note}>Stage 1C: physical stock observations only. Rations, usage, receipts, orders and runout forecasting will be connected in subsequent stages.</p></>}</>;
}
export default function Page(){return <Suspense fallback={<p>Loading feed inventory…</p>}><Inventory/></Suspense>}
