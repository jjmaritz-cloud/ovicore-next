"use client";
import {useEffect,useState} from "react";
import styles from "./BMPApprovalPath.module.css";
type Grant={production_type:string;can_delegate:boolean;can_substitute:boolean;can_override:boolean;revision:number};
type Payload={user_id:number;company_id:number;can_edit:boolean;permissions:Grant[]};
const fields=[{key:"can_delegate",label:"Authorised delegation manager"},{key:"can_substitute",label:"Authorised substitute reviewer"},{key:"can_override",label:"Authorised approval override reviewer"}] as const;
async function request(url:string,body?:unknown,signal?:AbortSignal):Promise<Payload>{
 const res=await fetch(url,{method:body===undefined?"GET":"PUT",credentials:"include",cache:"no-store",signal,...(body===undefined?{}:{headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})});
 const data=await res.json().catch(()=>null);
 if(!res.ok)throw Error(typeof data?.detail==="string"?data.detail:`Permission request failed (${res.status})`);
 return data as Payload;
}
export default function BMPResolutionAuthority({companyId,userId,userName}:{companyId:number;userId:number;userName:string}){
 const [data,setData]=useState<Payload|null>(null),[module,setModule]=useState(""),[draft,setDraft]=useState<Grant|null>(null),[reason,setReason]=useState(""),[busy,setBusy]=useState(true),[error,setError]=useState(""),[message,setMessage]=useState(""),[reload,setReload]=useState(0);
 const url=`/api/bmp-permissions/resolution-users/${userId}?company_id=${companyId}`;
 useEffect(()=>{const controller=new AbortController();setBusy(true);setData(null);setDraft(null);setError("");setMessage("");request(url,undefined,controller.signal).then(v=>{if(!controller.signal.aborted){setData(v);setModule(old=>v.permissions.some(p=>p.production_type===old)?old:v.permissions[0]?.production_type??"");}}).catch(e=>{if(!controller.signal.aborted)setError(e.message)}).finally(()=>{if(!controller.signal.aborted)setBusy(false)});return()=>controller.abort()},[url,reload]);
 useEffect(()=>{setDraft(data?.permissions.find(p=>p.production_type===module)??null);setReason("")},[data,module]);
 const saved=data?.permissions.find(p=>p.production_type===module);
 const changed=!!draft&&fields.some(f=>draft[f.key]!==saved?.[f.key]);
 async function save(){if(!draft||!changed||!data?.can_edit||!reason.trim()||busy)return;setBusy(true);setError("");setMessage("");try{const next=await request(url,{...draft,reason:reason.trim()});setData(next);setMessage("Exceptional approval authority saved and audited.")}catch(e){setError(e instanceof Error?e.message:"Save failed")}finally{setBusy(false)}}
 return <section className={styles.panel} aria-label="BMP exceptional approval authority"><div className={styles.toolbar}><strong>BMP Exceptional Approval Authority</strong><span className={styles.note}>{userName}</span><label className={styles.field}>Production type <select value={module} disabled={busy||!data} onChange={e=>{if(!changed||window.confirm("Discard unsaved permission changes?")){setModule(e.target.value);setMessage("")}}}>{data?.permissions.map(p=><option key={p.production_type}>{p.production_type}</option>)}</select></label><button type="button" className="ovicore-btn" disabled={busy} onClick={()=>{if(!changed||window.confirm("Discard unsaved permission changes?"))setReload(x=>x+1)}}>Reload</button></div>
 {error&&<p className={styles.error} role="alert">{error}</p>}{message&&<p role="status" className={styles.note}>{message}</p>}{busy&&!data&&<p className={styles.note}>Loading permissions…</p>}
 {draft&&<><div className={styles.editor} style={{flexWrap:"wrap"}}>{fields.map(f=><label key={f.key} className={styles.checkbox}><input type="checkbox" checked={draft[f.key]} disabled={busy||!data?.can_edit} onChange={e=>setDraft({...draft,[f.key]:e.target.checked})}/>{f.label}</label>)}</div>{data?.can_edit?<div className={styles.editor} style={{flexWrap:"wrap"}}><label className={styles.field}>Reason for change <input value={reason} maxLength={500} disabled={busy} onChange={e=>setReason(e.target.value)} placeholder="Required for audit"/></label><button type="button" className="ovicore-btn ovicore-btn-primary" disabled={busy||!changed||!reason.trim()} onClick={save}>Save exceptional authority</button></div>:<p className={styles.note}>Only Global Admin can configure exceptional approval authority for an active company user.</p>}</>}
 {data&&!draft&&<p className={styles.note}>No enabled production modules.</p>}
 <p className={styles.note}>Default denied. Assign only to qualified individuals for this production type. Delegation and override managers also require draft/history view permission. Overrides are personal independent reviews, not waivers. Authority does not change configured mandatory approval paths.</p></section>
}
