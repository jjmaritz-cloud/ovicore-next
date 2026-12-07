"use client";
import { useEffect, useState } from "react";
type User = {id:number; full_name:string; active:boolean; is_global_admin:boolean};
type Position = {id:number; level:number; user_id:number|null; name:string; status:string};
type Path = {production_type:string; valid:boolean; positions:Position[]};
async function request(url:string, method="GET", body?:unknown):Promise<Path[]> {
 const response=await fetch(url,{method,credentials:"include",cache:"no-store",...(body===undefined?{}:{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})});
 const data=await response.json().catch(()=>null);
 if(!response.ok)throw new Error(typeof data?.detail==="string"?data.detail:`Request failed (${response.status})`);
 return data as Path[];
}
export default function BMPApprovalPath({companyId,user,users,preferredModule}:{companyId:number;user?:User;users?:User[];preferredModule?:string}) {
 const [paths,setPaths]=useState<Path[]>([]),[module,setModule]=useState(""),[error,setError]=useState(""),[busy,setBusy]=useState(true),[loaded,setLoaded]=useState(false),[refresh,setRefresh]=useState(0);
 const [enabled,setEnabled]=useState(false),[level,setLevel]=useState(1),[replacement,setReplacement]=useState<number|null>(null),[candidate,setCandidate]=useState(""),[reason,setReason]=useState("");
 const base=`/api/bmp-approval`; const query=`?company_id=${companyId}`;
 useEffect(()=>{let live=true;setBusy(true);setLoaded(false);setPaths([]);setError("");request(`${base}/paths${query}`).then(p=>{if(live){setPaths(p);setModule(old=>p.some(x=>x.production_type===old)?old:p[0]?.production_type??"");setLoaded(true);}}).catch(e=>{if(live)setError(e.message)}).finally(()=>{if(live)setBusy(false)});return()=>{live=false}},[companyId,refresh]);
 useEffect(()=>{if(preferredModule&&paths.some(p=>p.production_type===preferredModule))setModule(preferredModule)},[preferredModule,paths]);
 const path=paths.find(p=>p.production_type===module);const position=path?.positions.find(p=>p.user_id===user?.id&&user?.id!=null);
 useEffect(()=>{setEnabled(!!position);setLevel(position?.level??1);setReplacement(null);setCandidate("");setReason("")},[module,user?.id,position?.id,position?.level]);
 async function save(){if(!user||!path||busy)return;setBusy(true);setError("");try{setPaths(await request(`${base}/users/${user.id}${query}`,"PUT",{enabled,level,production_type:module}));}catch(e){setError(e instanceof Error?e.message:"Save failed")}finally{setBusy(false)}}
 async function replace(){if(!replacement||!candidate||!reason.trim()||busy)return;setBusy(true);setError("");try{setPaths(await request(`${base}/positions/${replacement}/replace${query}`,"POST",{user_id:Number(candidate),reason:reason.trim()}));setReplacement(null);setCandidate("");setReason("")}catch(e){setError(e instanceof Error?e.message:"Replacement failed")}finally{setBusy(false)}}
 const levels=[...new Set(path?.positions.map(p=>p.level)??[])].sort((a,b)=>a-b);
 const available=users?.filter(u=>u.active&&!u.is_global_admin&&!path?.positions.some(p=>p.user_id===u.id))??[];
 return <section style={{margin:"10px 0",padding:12,border:"1px solid #d5e3dc",borderRadius:8,background:"var(--ovicore-surface, white)",color:"var(--ovicore-green-900, #164b37)",fontSize:13}}>
 <div style={{display:"flex",alignItems:"center",gap:10,flexWrap:"wrap"}}><strong>BMP Approval Path</strong><select aria-label="Production module" value={module} onChange={e=>setModule(e.target.value)} disabled={busy||!loaded}>{paths.map(p=><option key={p.production_type}>{p.production_type}</option>)}</select><button type="button" className="ovicore-btn" disabled={busy} onClick={()=>setRefresh(x=>x+1)}>Reload path</button>{path&&<strong style={{color:path.valid?"#17623e":"#a12828"}}>{path.valid?"Configured":"Incomplete — approver required"}</strong>}</div>
 {error&&<p role="alert" style={{color:"#a12828"}}>{error}</p>}{busy&&!loaded&&<p>Loading approval path…</p>}
 {path&&<><div style={{display:"flex",alignItems:"center",flexWrap:"wrap",gap:8,marginTop:10}}>{levels.length===0&&<span>No approvers configured.</span>}{levels.map((l,i)=><div key={l} style={{display:"flex",alignItems:"center",gap:8}}>{i>0&&<span aria-hidden="true">→</span>}<div style={{padding:"6px 10px",border:"1px solid #d5e3dc",borderRadius:6}}><small>Level {l}</small>{path.positions.filter(p=>p.level===l).map(p=><div key={p.id}><strong>{p.name}</strong>{p.status!=="Active"&&<span style={{color:"#a12828"}}> · {p.status}</span>}{users&&<button type="button" className="ovicore-btn" disabled={busy} onClick={()=>{setReplacement(p.id);setCandidate("");setReason("")}}>Replace</button>}</div>)}</div></div>)}</div>
 {user&&user.active&&!user.is_global_admin&&<div style={{display:"flex",gap:10,alignItems:"center",flexWrap:"wrap",marginTop:12}}><span>{user.full_name}</span><label><input type="checkbox" checked={enabled} disabled={busy} onChange={e=>setEnabled(e.target.checked)}/> Authorised BMP approver</label>{enabled&&<label>Level <select value={level} disabled={busy} onChange={e=>setLevel(Number(e.target.value))}>{Array.from({length:10},(_,i)=><option key={i+1}>{i+1}</option>)}</select></label>}<button type="button" className="ovicore-btn ovicore-btn-primary" disabled={busy} onClick={save}>Save BMP permission</button></div>}
 {replacement!==null&&<div style={{display:"flex",gap:8,flexWrap:"wrap",marginTop:10}}><select aria-label="Replacement approver" value={candidate} onChange={e=>setCandidate(e.target.value)} disabled={busy}><option value="">Select replacement</option>{available.map(u=><option key={u.id} value={u.id}>{u.full_name}</option>)}</select><input aria-label="Reason for replacement" placeholder="Reason for replacement" value={reason} maxLength={500} onChange={e=>setReason(e.target.value)} disabled={busy}/><button type="button" className="ovicore-btn ovicore-btn-primary" disabled={busy||!candidate||!reason.trim()} onClick={replace}>Save replacement</button><button type="button" className="ovicore-btn" disabled={busy} onClick={()=>setReplacement(null)}>Cancel</button></div>}
 </>}
 <small style={{display:"block",marginTop:8}}>Configuration preview only. Multi-approver enforcement and creator notifications are not yet enabled. Current BMP approval process remains unchanged.</small>
 </section>
}
