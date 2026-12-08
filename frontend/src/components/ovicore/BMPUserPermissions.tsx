"use client";
import {useEffect,useState} from "react";
import styles from "./BMPApprovalPath.module.css";
type Grant={production_type:string;view_released:boolean;view_drafts:boolean;create_amend:boolean;revision:number};
type Payload={user_id:number;company_id:number;can_edit:boolean;permissions:Grant[]};
const fields=[{key:"view_released",label:"View released programmes"},{key:"view_drafts",label:"View drafts and review history"},{key:"create_amend",label:"Create and amend own drafts"}] as const;
async function request(url:string,body?:unknown,signal?:AbortSignal):Promise<Payload>{
 const res=await fetch(url,{method:body===undefined?"GET":"PUT",credentials:"include",cache:"no-store",signal,...(body===undefined?{}:{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})});
 const data=await res.json().catch(()=>null);
 if(!res.ok)throw Error(typeof data?.detail==="string"?data.detail:`Permission request failed (${res.status})`);
 return data as Payload;
}
export default function BMPUserPermissions({companyId,userId,userName}:{companyId:number;userId:number;userName:string}){
 const [data,setData]=useState<Payload|null>(null),[module,setModule]=useState(""),[draft,setDraft]=useState<Grant|null>(null),[reason,setReason]=useState(""),[busy,setBusy]=useState(true),[error,setError]=useState(""),[message,setMessage]=useState(""),[reload,setReload]=useState(0);
 const url=`/api/bmp-permissions/users/${userId}?company_id=${companyId}`;
 useEffect(()=>{const controller=new AbortController();setBusy(true);setData(null);setDraft(null);setError("");setMessage("");request(url,undefined,controller.signal).then(v=>{if(!controller.signal.aborted){setData(v);setModule(old=>v.permissions.some(p=>p.production_type===old)?old:v.permissions[0]?.production_type??"");}}).catch(e=>{if(!controller.signal.aborted)setError(e.message)}).finally(()=>{if(!controller.signal.aborted)setBusy(false)});return()=>controller.abort()},[url,reload]);
 useEffect(()=>{setDraft(data?.permissions.find(p=>p.production_type===module)??null);setReason("")},[data,module]);
 const saved=data?.permissions.find(p=>p.production_type===module);
 const changed=!!draft&&fields.some(f=>draft[f.key]!==saved?.[f.key]);
 async function save(){if(!draft||!changed||!data?.can_edit||!reason.trim()||busy)return;setBusy(true);setError("");setMessage("");try{const next=await request(url,{...draft,reason:reason.trim()});setData(next);setMessage("Programme permissions saved and audited.")}catch(e){setError(e instanceof Error?e.message:"Save failed")}finally{setBusy(false)}}
 return <section className={styles.panel} aria-label="BMP programme permissions"><div className={styles.toolbar}><strong>BMP Programme Access</strong><span className={styles.note}>{userName}</span><label className={styles.field}>Production type <select value={module} disabled={busy||!data} onChange={e=>{if(!changed||window.confirm("Discard unsaved permission changes?")){setModule(e.target.value);setMessage("")}}}>{data?.permissions.map(p=><option key={p.production_type}>{p.production_type}</option>)}</select></label><button type="button" className="ovicore-btn" disabled={busy} onClick={()=>{if(!changed||window.confirm("Discard unsaved permission changes?"))setReload(x=>x+1)}}>Reload</button></div>
 {error&&<p className={styles.error} role="alert">{error}</p>}{message&&<p role="status" className={styles.note}>{message}</p>}{busy&&!data&&<p className={styles.note}>Loading permissions…</p>}
 {draft&&<><div className={styles.editor} style={{flexWrap:"wrap"}}>{fields.map(f=><label key={f.key} className={styles.checkbox}><input type="checkbox" checked={draft[f.key]} disabled={busy||!data?.can_edit} onChange={e=>setDraft({...draft,[f.key]:e.target.checked})}/>{f.label}</label>)}</div>{data?.can_edit?<div className={styles.editor} style={{flexWrap:"wrap"}}><label className={styles.field}>Reason for change <input value={reason} maxLength={500} disabled={busy} onChange={e=>setReason(e.target.value)} placeholder="Required for audit"/></label><button type="button" className="ovicore-btn ovicore-btn-primary" disabled={busy||!changed||!reason.trim()} onClick={save}>Save programme access</button></div>:<p className={styles.note}>Another active company administrator must configure this account.</p>}</>}
 {data&&!draft&&<p className={styles.note}>No enabled production modules.</p>}
 <p className={styles.note}>Access applies to the selected company and production type only. Approval authority is configured separately below; locked review assignments and flock operational access are unchanged. New accounts have no Studio grants until authorised.</p></section>
}
