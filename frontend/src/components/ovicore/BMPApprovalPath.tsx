"use client";
import { useEffect, useState } from "react";
import styles from "./BMPApprovalPath.module.css";
type User = {id:number; full_name:string; active:boolean; is_global_admin:boolean};
type Position = {id:number; level:number; user_id:number|null; name:string; status:string};
type Path = {production_type:string; valid:boolean; positions:Position[]};
async function request(url:string, method="GET", body?:unknown):Promise<Path[]> {
 const response=await fetch(url,{method,credentials:"include",cache:"no-store",...(body===undefined?{}:{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})});
 const data=await response.json().catch(()=>null);
 if(!response.ok)throw new Error(typeof data?.detail==="string"?data.detail:`Request failed (${response.status})`);
 return data as Path[];
}
export default function BMPApprovalPath({companyId,user,users,preferredModule,allowedModules}:{companyId:number;user?:User;users?:User[];preferredModule?:string;allowedModules?:string[]}) {
 const [paths,setPaths]=useState<Path[]>([]),[module,setModule]=useState(""),[error,setError]=useState(""),[busy,setBusy]=useState(true),[loaded,setLoaded]=useState(false),[refresh,setRefresh]=useState(0);
 const [enabled,setEnabled]=useState(false),[level,setLevel]=useState(1),[replacement,setReplacement]=useState<number|null>(null),[candidate,setCandidate]=useState(""),[reason,setReason]=useState("");
 const base=`/api/bmp-approval`; const query=`?company_id=${companyId}`;
 useEffect(()=>{let live=true;setBusy(true);setLoaded(false);setPaths([]);setError("");request(`${base}/paths${query}`).then(p=>{if(live){p=allowedModules?p.filter(x=>allowedModules.includes(x.production_type)):p;setPaths(p);setModule(old=>p.some(x=>x.production_type===old)?old:p[0]?.production_type??"");setLoaded(true);}}).catch(e=>{if(live)setError(e.message)}).finally(()=>{if(live)setBusy(false)});return()=>{live=false}},[companyId,refresh]);
 useEffect(()=>{if(preferredModule&&paths.some(p=>p.production_type===preferredModule))setModule(preferredModule)},[preferredModule,paths]);
 const path=paths.find(p=>p.production_type===module);const position=path?.positions.find(p=>p.user_id===user?.id&&user?.id!=null);
 useEffect(()=>{setEnabled(!!position);setLevel(position?.level??1);setReplacement(null);setCandidate("");setReason("")},[module,user?.id,position?.id,position?.level]);
 async function save(){if(!user||!path||busy)return;setBusy(true);setError("");try{setPaths(await request(`${base}/users/${user.id}${query}`,"PUT",{enabled,level,production_type:module}));}catch(e){setError(e instanceof Error?e.message:"Save failed")}finally{setBusy(false)}}
 async function replace(){if(!replacement||!candidate||!reason.trim()||busy)return;setBusy(true);setError("");try{setPaths(await request(`${base}/positions/${replacement}/replace${query}`,"POST",{user_id:Number(candidate),reason:reason.trim()}));setReplacement(null);setCandidate("");setReason("")}catch(e){setError(e instanceof Error?e.message:"Replacement failed")}finally{setBusy(false)}}
 const levels=[...new Set(path?.positions.map(p=>p.level)??[])].sort((a,b)=>a-b);
 const available=users?.filter(u=>u.active&&!u.is_global_admin&&!path?.positions.some(p=>p.user_id===u.id))??[];
 return <section className={styles.panel} aria-label="BMP approval path">
  <div className={styles.toolbar}>
   <div className={styles.heading}><span className={styles.headingIcon} aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"><rect x="9" y="2" width="6" height="5" rx="1"/><path d="M12 7v5M5 16v-4h14v4"/><rect x="2" y="16" width="6" height="5" rx="1"/><rect x="16" y="16" width="6" height="5" rx="1"/></svg></span><strong>BMP Approval Path</strong></div>
   <label className={styles.field}>Production type <select aria-label="Production module" value={module} onChange={e=>setModule(e.target.value)} disabled={busy||!loaded}>{paths.map(p=><option key={p.production_type}>{p.production_type}</option>)}</select></label>
   {path&&<span className={`${styles.status} ${path.valid?styles.good:styles.bad}`}>{path.valid?"Configured":"Incomplete — approver required"}</span>}
   <button type="button" className={`ovicore-btn ${styles.reload}`} disabled={busy} onClick={()=>setRefresh(x=>x+1)}>↻ Reload path</button>
  </div>
  {error&&<p role="alert" className={styles.error}>{error}</p>}{busy&&!loaded&&<p className={styles.note}>Loading approval path…</p>}
  {path&&<>
   <div className={styles.flow}>
    {levels.length===0&&<span className={styles.note}>No approvers configured.</span>}
    {levels.map((l,i)=><div key={l} className={styles.step}>
     {i>0&&<span className={styles.arrow} aria-hidden="true">→</span>}
     <div className={styles.group}>
      <span className={styles.level}>Level {l}</span>
      {path.positions.filter(p=>p.level===l).map(p=><div key={p.id} className={`${styles.person} ${p.status!=="Active"?styles.personWarning:""}`}>
       <span className={styles.avatar} aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"><circle cx="12" cy="8" r="3.5"/><path d="M5 20v-2a7 7 0 0 1 14 0v2"/></svg></span>
       <div className={styles.identity}><strong>{p.name}</strong><small className={p.status!=="Active"?styles.error:styles.personMeta}>{p.status==="Active"?"BMP approver · Active":p.status}</small></div>
       {users&&<button type="button" className={`ovicore-btn ${styles.replace}`} disabled={busy} onClick={()=>{setReplacement(p.id);setCandidate("");setReason("")}}>Replace</button>}
      </div>)}
      {path.positions.filter(p=>p.level===l).length>1&&<small className={styles.personMeta}>Same approval level</small>}
     </div>
    </div>)}
   </div>
   {user&&user.active&&!user.is_global_admin&&<div className={styles.editor}><div className={styles.identity}><small>Selected user</small><strong>{user.full_name}</strong></div><label className={styles.checkbox}><input type="checkbox" checked={enabled} disabled={busy} onChange={e=>setEnabled(e.target.checked)}/> Authorised BMP approver</label>{enabled&&<label className={styles.field}>Level <select value={level} disabled={busy} onChange={e=>setLevel(Number(e.target.value))}>{Array.from({length:10},(_,i)=><option key={i+1}>{i+1}</option>)}</select></label>}<button type="button" className="ovicore-btn ovicore-btn-primary" disabled={busy} onClick={save}>Save BMP permission</button></div>}
   {replacement!==null&&<div className={styles.editor}><select aria-label="Replacement approver" value={candidate} onChange={e=>setCandidate(e.target.value)} disabled={busy}><option value="">Select replacement</option>{available.map(u=><option key={u.id} value={u.id}>{u.full_name}</option>)}</select><input aria-label="Reason for replacement" placeholder="Reason for replacement" value={reason} maxLength={500} onChange={e=>setReason(e.target.value)} disabled={busy}/><button type="button" className="ovicore-btn ovicore-btn-primary" disabled={busy||!candidate||!reason.trim()} onClick={replace}>Save replacement</button><button type="button" className="ovicore-btn" disabled={busy} onClick={()=>setReplacement(null)}>Cancel</button></div>}
  </>}
  <div className={styles.note}><span aria-hidden="true">ⓘ</span> Company approval path for new submissions. Each submitted version retains its own locked approval path. Same-level approvers must all sign off before the next level.</div>
 </section>
}
