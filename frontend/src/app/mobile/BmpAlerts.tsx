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
export default function BmpAlerts({companyId,kind="commercial"}:{companyId:number|null;kind?:Task["kind"]}){
 return <BmpPanel key={`${companyId}-${kind}`} companyId={companyId} kind={kind}/>;
}
function BmpPanel({companyId,kind}:{companyId:number|null;kind:Task["kind"]}){
 const [data,setData]=useState<Result|null>(null),[error,setError]=useState(""),[loading,setLoading]=useState(true),[filter,setFilter]=useState<Status|"all">("all"),[selected,setSelected]=useState<Task|null>(null),[actual,setActual]=useState(""),[comments,setComments]=useState(""),[confirmed,setConfirmed]=useState(false),[saving,setSaving]=useState(false),[signError,setSignError]=useState(""),[success,setSuccess]=useState(""),[revision,setRevision]=useState(0);
 const refresh=useCallback(()=>setRevision(v=>v+1),[]);
 useEffect(()=>{if(!companyId){setLoading(false);return;}const c=new AbortController();setLoading(true);setData(null);setError("");request<Result>(`/api/bmp/action-centre?company_id=${companyId}&scope=${kind}`,undefined,c.signal).then(d=>{if(c.signal.aborted)return;if(!Array.isArray(d.items)||!Array.isArray(d.issues)||typeof d.today!=="string")throw new Error("BMP response unavailable.");setData({...d,items:d.items.filter(t=>t.company_id===companyId&&t.kind===kind&&["overdue","due","upcoming"].includes(t.display_status))});}).catch(e=>{if(!c.signal.aborted)setError(e instanceof Error?e.message:"Could not load BMP tasks.");}).finally(()=>{if(!c.signal.aborted)setLoading(false);});return()=>c.abort();},[companyId,kind,revision]);
 async function complete(){if(!selected||!data||saving||!confirmed||!actual||actual<selected.start_date||actual>data.today||selected.company_id!==companyId)return;setSaving(true);setSignError("");try{await request(`/api/bmp/layer-activities/${selected.kind}/${selected.flock_id}/complete?company_id=${companyId}`,{activity_id:selected.id,actual_date:actual,confirmed:true,comments});setSuccess(`${selected.title} signed off.`);setSelected(null);refresh();window.dispatchEvent(new Event("ovicore-bmp-changed"));}catch(e){setSignError(e instanceof Error?e.message:"Could not confirm completion.");}finally{setSaving(false);}}
 const items=[...(data?.items??[])].sort((a,b)=>["overdue","due","upcoming"].indexOf(a.display_status)-["overdue","due","upcoming"].indexOf(b.display_status)||a.due_date.localeCompare(b.due_date));
 return <section className={styles.panel} aria-label="BMP notifications">
  <div className={styles.heading}><h2>BMP tasks</h2><button type="button" onClick={refresh} disabled={loading||saving}>Refresh</button></div>
  {loading&&<p role="status">Checking tasks…</p>}{error&&<p role="alert" className={styles.error}>{error}</p>}{!companyId&&<p>Select a company first.</p>}{success&&<p role="status">{success}</p>}
  {data&&<><div className={styles.filters}>{(["overdue","due","upcoming"] as Status[]).map(status=><button key={status} type="button" aria-pressed={filter===status} data-status={status} onClick={()=>{setFilter(filter===status?"all":status);setSelected(null);}} disabled={saving}><strong>{items.filter(t=>t.display_status===status).length}</strong>{status==="due"?"Due / open":labels[status]}</button>)}</div>
  {data.issues.length>0&&<details className={styles.notice}><summary>Some BMP records need review ({data.issues.length})</summary>{data.issues.map((issue,i)=><p key={i}>{issue.flock_code}: {issue.message}</p>)}</details>}
  {items.filter(t=>filter==="all"||t.display_status===filter).length===0&&<p>No tasks returned for this filter. Compliance is not verified.</p>}
  {items.filter(t=>filter==="all"||t.display_status===filter).map(t=>{const open=selected?.id===t.id&&selected?.flock_id===t.flock_id;return <article key={`${t.kind}-${t.flock_id}-${t.id}`} className={styles.task} data-status={t.display_status}>
    <button className={styles.taskRow} type="button" aria-expanded={open} disabled={saving} onClick={()=>{setSelected(open?null:t);setActual("");setComments("");setConfirmed(false);setSignError("");}}><span><strong>{t.title}</strong><small>{t.farm_name} · {t.shed_name}</small><small data-status={t.display_status}>{labels[t.display_status]} · {t.due_date}</small></span><span aria-hidden="true">{open?"⌄":"›"}</span></button>
    {open&&<div className={styles.details}><p>Flock {t.flock_code}</p>{t.instructions&&<p>{t.instructions}</p>}{t.display_status!=="upcoming"&&<form className={styles.signoff} onSubmit={e=>{e.preventDefault();void complete();}}><h3>Confirm actual completion</h3><label>Actual completion date<input type="date" required min={t.start_date} max={data.today} value={actual} onChange={e=>setActual(e.target.value)} disabled={saving}/></label><label>Comments<textarea rows={2} maxLength={4000} value={comments} onChange={e=>setComments(e.target.value)} disabled={saving}/></label><label className={styles.check}><input type="checkbox" checked={confirmed} onChange={e=>setConfirmed(e.target.checked)} disabled={saving}/>I confirm this activity was actually completed.</label>{signError&&<p role="alert" className={styles.error}>{signError}</p>}<button type="submit" disabled={saving||!confirmed||!actual||actual<t.start_date||actual>data.today}>{saving?"Submitting…":"Confirm completion"}</button><button type="button" disabled={saving} onClick={()=>setSelected(null)}>Cancel</button></form>}</div>}
  </article>;})}
  </>}
 </section>;
}
