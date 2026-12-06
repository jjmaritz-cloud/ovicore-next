"use client";

import Link from "next/link";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useCurrentUser } from "@/hooks/useCurrentUser";
import styles from "./page.module.css";

type Site = { id: number; name: string; active: boolean };
type Silo = { id:number; code:string; name:string; capacity_t:number; usable_t:number; reserve_t:number; measurement:string; active:boolean; notes:string; shed_ids:number[]; target_ids:number[]; revision:number };
type FarmData = { farm_active:boolean; sheds:Site[]; silos:Silo[] };
type Draft = { code:string; name:string; capacity_t:string; usable_t:string; reserve_t:string; measurement:string; active:boolean; notes:string; shed_ids:number[]; target_ids:number[]; revision?:number };
type History = {revision:number; actor_id:number; changed_at:string; snapshot:Silo};
const blank = ():Draft => ({code:"",name:"",capacity_t:"",usable_t:"",reserve_t:"0",measurement:"Manual",active:true,notes:"",shed_ids:[],target_ids:[]});
const endpoint = "/api/feed-operations/silos";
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
  return <main className={styles.page}><header className={styles.hero}><div><span>OVICORE / FEED OPERATIONS</span><h1>Feed Inventory</h1><p>Manage physical silos and the farm feed distribution network.</p></div><Link href={`/feed-operations${companyId?`?company_id=${companyId}`:""}`}>Feed Operations</Link></header>
    {loadingUser?<p>Loading your permissions…</p>:userError?<p role="alert">{userError}</p>:!companyId?<p>Select a company from OviCore Home before opening Feed Inventory.</p>:<CompanyRegister key={`${currentUser?.id}:${companyId}`} companyId={companyId} editor={editor}/>}
  </main>;
}
function CompanyRegister({companyId,editor}:{companyId:number;editor:boolean}){
  const [farms,setFarms]=useState<Site[]>([]);const [farm,setFarm]=useState(0);const [error,setError]=useState("");const [loading,setLoading]=useState(true);
  useEffect(()=>{const c=new AbortController();request<Site[]>(`${endpoint}/farms?company_id=${companyId}`,{signal:c.signal}).then(v=>{if(!c.signal.aborted){setFarms(v);setFarm(v.find(x=>x.active)?.id||v[0]?.id||0);setLoading(false);}}).catch(e=>{if(!c.signal.aborted){setError(err(e));setLoading(false);}});return()=>c.abort();},[companyId]);
  return <><div className={styles.toolbar}><strong>Silo register</strong><label>Farm <select value={farm} onChange={e=>setFarm(Number(e.target.value))} disabled={loading}><option value={0}>Select farm</option>{farms.map(f=><option key={f.id} value={f.id}>{f.name}{!f.active?" (inactive)":""}</option>)}</select></label></div>{error&&<p className={styles.error} role="alert">{error}</p>}{loading?<p>Loading farms…</p>:farm?<FarmRegister key={farm} companyId={companyId} farmId={farm} editor={editor}/>:<p>No accessible farms found.</p>}</>;
}
function FarmRegister({companyId,farmId,editor}:{companyId:number;farmId:number;editor:boolean}){
  const [data,setData]=useState<FarmData|null>(null);const [error,setError]=useState("");const [message,setMessage]=useState("");const [busy,setBusy]=useState(false);const [reload,setReload]=useState(0);
  const [editId,setEditId]=useState<number|null>(null);const [draft,setDraft]=useState<Draft|null>(null);const [history,setHistory]=useState<History[]|null>(null);const [historyId,setHistoryId]=useState<number|null>(null);
  const formRef=useRef<HTMLElement>(null);
  useEffect(()=>{if(draft && formRef.current)formRef.current.scrollIntoView({block:"nearest",behavior:"smooth"});},[editId,!!draft]);
  const [filter,setFilter]=useState("");const [shedFilter,setShedFilter]=useState(0);
  const query=`?company_id=${companyId}&farm_id=${farmId}`;
  useEffect(()=>{const c=new AbortController();request<FarmData>(endpoint+query,{signal:c.signal}).then(v=>{if(!c.signal.aborted)setData(v);}).catch(e=>{if(!c.signal.aborted)setError(err(e));});return()=>c.abort();},[query,reload]);
  useEffect(()=>{if(historyId===null)return;const c=new AbortController();request<History[]>(`${endpoint}/${historyId}/history${query}`,{signal:c.signal}).then(v=>{if(!c.signal.aborted)setHistory(v);}).catch(e=>{if(!c.signal.aborted)setError(err(e));});return()=>c.abort();},[query,historyId,reload]);
  function start(s?:Silo){setError("");setMessage("");setEditId(s?.id??null);setDraft(s?{code:s.code,name:s.name,capacity_t:String(s.capacity_t),usable_t:String(s.usable_t),reserve_t:String(s.reserve_t),measurement:s.measurement,active:s.active,notes:s.notes,shed_ids:[...s.shed_ids],target_ids:[...s.target_ids],revision:s.revision}:blank());}
  function change<K extends keyof Draft>(key:K,value:Draft[K]){setDraft(d=>d?{...d,[key]:value}:null);}
  async function save(){if(!draft)return;setBusy(true);setError("");setMessage("");try{await request<Silo>(`${endpoint}${editId===null?"":`/${editId}`}${query}`,{method:editId===null?"POST":"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(draft)});setDraft(null);setMessage("Silo configuration saved.");setReload(n=>n+1);}catch(e){setError(err(e));}finally{setBusy(false);}}
  const silos=data?.silos||[];const sheds=data?.sheds||[];const active=silos.filter(s=>s.active);const canEdit=editor&&!!data?.farm_active;
  const shedName=(id:number)=>sheds.find(s=>s.id===id)?.name||`Shed ${id}`;
  const siloName=(id:number)=>{const s=silos.find(x=>x.id===id);return s?`${s.code} · ${s.name}${s.active?"":" (inactive)"}`:`Silo ${id}`;};
  const visible=silos.filter(s=>(!shedFilter||s.shed_ids.includes(shedFilter))&&`${s.code} ${s.name}`.toLowerCase().includes(filter.toLowerCase()));
  function connections(key:"shed_ids"|"target_ids",options:Site[]){return <div className={styles.connections}>{options.length===0?<p>No available connections. Create the receiving silo first.</p>:options.map(o=><label key={o.id}><input type="checkbox" checked={!!draft?.[key].includes(o.id)} disabled={busy||(!o.active&&!draft?.[key].includes(o.id))} onChange={e=>{if(draft)change(key,e.target.checked?[...draft[key],o.id]:draft[key].filter(id=>id!==o.id));}}/>{o.name}{!o.active?" (inactive)":""}</label>)}{draft?.[key].length? <small>Selected order: {draft[key].map(id=>options.find(x=>x.id===id)?.name||id).join(" → ")}. Deselect and reselect to change priority order.</small>:null}</div>;}
  return <>{error&&<p className={styles.error} role="alert">{error}</p>}{message&&<p className={styles.message} role="status">{message}</p>}{!data?<p>{error?"Unable to load register.":"Loading silo register…"} <button onClick={()=>{setError("");setReload(n=>n+1);}}>Retry</button></p>:<>
    <div className={styles.stats}><div><small>Active silos</small><strong>{active.length}</strong></div><div><small>Maximum capacity</small><strong>{active.reduce((n,s)=>n+s.capacity_t,0).toLocaleString()} t</strong></div><div><small>Usable capacity</small><strong>{active.reduce((n,s)=>n+s.usable_t,0).toLocaleString()} t</strong></div><div><small>Physical supply links</small><strong>{silos.reduce((n,s)=>n+s.shed_ids.length+s.target_ids.length,0)}</strong></div></div>
    <section className={styles.panel}><div className={styles.toolbar}><div><h2>Physical silo register</h2><p>Connections indicate possible feed routes, not actual feed currently flowing.</p></div>{canEdit&&<button className={styles.primary} disabled={busy||!!draft} onClick={()=>start()}>+ Add silo</button>}</div>
    {!canEdit&&<p>Read-only access{!data.farm_active?" — inactive farm":" — administrator required for changes"}.</p>}
    <div className={styles.toolbar}><label>Search <input value={filter} onChange={e=>setFilter(e.target.value)} placeholder="Silo code or name"/></label><label>Direct shed connection <select value={shedFilter} onChange={e=>setShedFilter(Number(e.target.value))}><option value={0}>All sheds</option>{sheds.map(s=><option key={s.id} value={s.id}>{s.name}</option>)}</select></label></div>
    <div className={styles.tableWrap}><table><thead><tr>{["Silo","Capacity / usable / reserve","Measurement","Supplies sheds","Supplies silos","Supplied by","Status","Actions"].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{visible.map(s=><tr key={s.id}><td><b>{s.code}</b><br/>{s.name}</td><td>{s.capacity_t} / {s.usable_t} / {s.reserve_t} t</td><td>{s.measurement}</td><td>{s.shed_ids.map(shedName).join(", ")||"—"}</td><td>{s.target_ids.map(siloName).join(", ")||"—"}</td><td>{silos.filter(up=>up.target_ids.includes(s.id)).map(up=>siloName(up.id)).join(", ")||"—"}</td><td>{s.active?"Active":"Inactive"}</td><td>{canEdit&&<button disabled={busy||!!draft} onClick={()=>start(s)}>Edit</button>} <button onClick={()=>{setHistory(null);setHistoryId(s.id);setReload(n=>n+1);}}>History</button></td></tr>)}</tbody></table>{!visible.length&&<p>No silos match this view. {canEdit?"Use Add silo to register storage.":""}</p>}</div></section>
    {draft&&<section ref={formRef} className={styles.panel}><h2>{editId===null?"Add silo":"Edit silo"}</h2>{error&&<p className={styles.error} role="alert">{error}</p>}<form onSubmit={e=>{e.preventDefault();void save();}}><fieldset disabled={busy}><div className={styles.fields}><label>Silo code<input required maxLength={40} value={draft.code} onChange={e=>change("code",e.target.value)}/></label><label>Silo name<input required maxLength={160} value={draft.name} onChange={e=>change("name",e.target.value)}/></label>{([['capacity_t','Maximum capacity (t)'],['usable_t','Usable capacity (t)'],['reserve_t','Minimum reserve (t)']] as const).map(([k,label])=><label key={k}>{label}<input type="number" required step="0.001" min={k==="reserve_t"?0:0.001} value={draft[k]} onChange={e=>change(k,e.target.value)}/></label>)}<label>Measurement method<select value={draft.measurement} onChange={e=>change("measurement",e.target.value)}>{["Manual","Load cell","Estimated"].map(m=><option key={m}>{m}</option>)}</select></label><label className={styles.check}><input type="checkbox" checked={draft.active} onChange={e=>change("active",e.target.checked)}/> Active silo</label><label>Notes<textarea maxLength={2000} value={draft.notes} onChange={e=>change("notes",e.target.value)}/></label></div><div className={styles.fields}><div><h3>Direct supply to sheds</h3>{connections("shed_ids",sheds)}</div><div><h3>Supply to other silos</h3>{connections("target_ids",silos.filter(s=>s.id!==editId).map(s=>({id:s.id,name:`${s.code} · ${s.name}`,active:s.active})))}</div></div><div className={styles.toolbar}><button className={styles.primary} type="submit">{busy?"Saving…":"Save silo"}</button><button type="button" onClick={()=>setDraft(null)}>Cancel</button></div></fieldset></form></section>}
    {historyId!==null&&<section className={styles.panel}><div className={styles.toolbar}><h2>Configuration history — {siloName(historyId)}</h2><button onClick={()=>setHistoryId(null)}>Close</button></div>{history?history.map(h=><details key={h.revision}><summary>Revision {h.revision} · {new Date(h.changed_at).toLocaleString()} · User #{h.actor_id}</summary><p>{h.snapshot.code} · {h.snapshot.name} · {h.snapshot.active?"Active":"Inactive"} · {h.snapshot.capacity_t} t maximum / {h.snapshot.usable_t} t usable / {h.snapshot.reserve_t} t reserve · {h.snapshot.measurement}</p><p>Direct sheds: {h.snapshot.shed_ids.map(id=>`#${id}`).join(", ")||"None"}; downstream silos: {h.snapshot.target_ids.map(id=>`#${id}`).join(", ")||"None"}</p><p>{h.snapshot.notes}</p></details>):<p>Loading history…</p>}</section>}
    <p className={styles.note}>Stage 1B — physical infrastructure only. Stock levels, actual source switching, feed transfers and runout forecasts are not yet enabled.</p>
  </>}</>;
}
export default function Page(){return <Suspense fallback={<p>Loading Feed Inventory…</p>}><Inventory/></Suspense>;}
