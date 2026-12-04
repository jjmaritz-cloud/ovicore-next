"use client";
import {useCallback,useEffect,useState} from "react";
import styles from "./alerts.module.css";
type Status = "overdue" | "due" | "upcoming";
type Task = {id:string;kind:"commercial"|"rearing";company_id:number;flock_id:number;title:string;instructions:string;farm_name:string;shed_name:string;flock_code:string;start_date:string;due_date:string;display_status:Status;production_type:string};
type Result = {today:string;items:Task[];issues:{flock_code:string;message:string}[]};
const labels:Record<Status,string>={overdue:"Overdue",due:"Due today / open",upcoming:"Upcoming"};
async function request<T>(url:string,body?:object,signal?:AbortSignal):Promise<T>{
 const r=await fetch(url,{method:"POST",credentials:"include",cache:"no-store",signal,headers:{"Content-Type":"application/json"},...(body?{body:JSON.stringify(body)}:{})});
 if(r.status===401)throw new Error("Session expired. Return to OviCore and sign in again.");
 if(!r.ok){const data=await r.json().catch(()=>null);throw new Error(typeof data?.detail==="string"?data.detail:`Request failed (${r.status}).`);}
 return await r.json() as T;
}
export default function BmpAlerts({companyId}:{companyId:number|null}){
 return <BmpPanel key={companyId??"none"} companyId={companyId}/>;
}
function BmpPanel({companyId}:{companyId:number|null}){
 const [data,setData]=useState<Result|null>(null),[error,setError]=useState(""),[loading,setLoading]=useState(true),[filter,setFilter]=useState<Status|"all">("all"),[selected,setSelected]=useState<Task|null>(null),[actual,setActual]=useState(""),[comments,setComments]=useState(""),[confirmed,setConfirmed]=useState(false),[saving,setSaving]=useState(false),[signError,setSignError]=useState(""),[success,setSuccess]=useState(""),[revision,setRevision]=useState(0);
 const refresh=useCallback(()=>setRevision(v=>v+1),[]);
 useEffect(()=>{if(!companyId){setLoading(false);return;}const c=new AbortController();setLoading(true);setData(null);setError("");request<Result>(`/api/bmp/action-centre?company_id=${companyId}`,undefined,c.signal).then(d=>{if(c.signal.aborted)return;if(!Array.isArray(d.items)||!Array.isArray(d.issues)||typeof d.today!=="string")throw new Error("BMP response unavailable.");setData({...d,items:d.items.filter(t=>t.company_id===companyId&&(t.kind==="commercial"||t.kind==="rearing")&&["overdue","due","upcoming"].includes(t.display_status))});}).catch(e=>{if(!c.signal.aborted)setError(e instanceof Error?e.message:"Could not load BMP tasks.");}).finally(()=>{if(!c.signal.aborted)setLoading(false);});return()=>c.abort();},[companyId,revision]);
 async function complete(){if(!selected||!data||saving||!confirmed||!actual||actual<selected.start_date||actual>data.today||selected.company_id!==companyId)return;setSaving(true);setSignError("");try{await request(`/api/bmp/layer-activities/${selected.kind}/${selected.flock_id}/complete?company_id=${companyId}`,{activity_id:selected.id,actual_date:actual,confirmed:true,comments});setSuccess(`${selected.title} signed off.`);setSelected(null);refresh();}catch(e){setSignError(e instanceof Error?e.message:"Could not confirm completion.");}finally{setSaving(false);}}
 const items=[...(data?.items??[])].sort((a,b)=>["overdue","due","upcoming"].indexOf(a.display_status)-["overdue","due","upcoming"].indexOf(b.display_status)||a.due_date.localeCompare(b.due_date));
 return <section className={styles.panel} aria-label="BMP notifications">
  <div className={styles.heading}><h2>BMP activities</h2><button type="button" onClick={refresh} disabled={loading||saving}>Refresh</button></div>
  <p>Commercial Rearing and Commercial Layers · assigned farms only. Other production BMP modules are not yet connected.</p>
  {loading&&<p role="status">Checking outstanding tasks…</p>}{error&&<p role="alert" className={styles.error}>{error}</p>}{!companyId&&<p>Select a company in the mobile workspace first.</p>}{success&&<p role="status">{success}</p>}
  {data&&<><div className={styles.filters}>{(["overdue","due","upcoming"] as Status[]).map(status=><button key={status} type="button" aria-pressed={filter===status} data-status={status} onClick={()=>setFilter(filter===status?"all":status)}><strong>{items.filter(t=>t.display_status===status).length}</strong>{labels[status]}</button>)}</div>
  {data.issues.map((issue,i)=><p className={styles.error} key={i}>{issue.flock_code}: {issue.message}</p>)}
  {items.filter(t=>filter==="all"||t.display_status===filter).length===0&&<p>No tasks returned for this filter. This does not verify compliance.</p>}
  {items.filter(t=>filter==="all"||t.display_status===filter).map(t=><article key={`${t.kind}-${t.flock_id}-${t.id}`} className={styles.task} data-status={t.display_status}><small>{labels[t.display_status]} · Due {t.due_date}</small><strong>{t.title}</strong><span>{t.production_type} · {t.farm_name} / {t.shed_name}</span><span>Flock {t.flock_code}</span>{t.instructions&&<p>{t.instructions}</p>}{t.display_status!=="upcoming"&&<button type="button" disabled={saving} onClick={()=>{setSelected(t);setActual(data.today);setComments("");setConfirmed(false);setSignError("");}}>Review & sign off</button>}</article>)}
  {selected&&<form className={styles.signoff} onSubmit={e=>{e.preventDefault();void complete();}}><h3>Confirm actual completion</h3><strong>{selected.title} · {selected.farm_name} / {selected.shed_name}</strong><label>Actual completion date<input type="date" required min={selected.start_date} max={data.today} value={actual} onChange={e=>setActual(e.target.value)} disabled={saving}/></label><label>Comments<textarea maxLength={4000} value={comments} onChange={e=>setComments(e.target.value)} disabled={saving}/></label><label className={styles.check}><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)} disabled={saving}/>I confirm this activity was actually completed.</label>{signError&&<p role="alert" className={styles.error}>{signError}</p>}<button type="submit" disabled={saving||!confirmed||!actual||actual<selected.start_date||actual>data.today}>{saving?"Submitting…":"Confirm completion"}</button><button type="button" disabled={saving} onClick={()=>setSelected(null)}>Cancel</button></form>}
  </>}
 </section>;
}
