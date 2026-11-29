"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import styles from "./OviCoreFlockForm.module.css";

type Shed = {id:number; farm_id:number; farm_name:string; shed_name:string; shed_code?:string; floor_area_m2:number; capacity_birds?:number; default_density_kg_m2:number; default_target_lw_kg:number; default_growout_days:number};
type Context = {company_id:number; company_name:string; sheds:Shed[]; mills:{id:string;name:string}[]};
const contactRoles = [
  ["veterinarian", "Veterinarian"],
  ["hatchery", "Hatchery / chick supplier"],
  ["nutritionist", "Nutritionist"],
  ["technical_advisor", "Technical advisor"],
  ["processor", "Processor / customer"],
] as const;
type ProgrammeOptions = {standards:{id:string;name:string;breed:string|null;code:string;scope:string}[]; feeding_programs:{id:string;name:string;version:number;mill_id:string}[]; bmps:{id:string;name:string;version:number}[]};
type Contact = {id:number;role:string;name:string;active:boolean};
async function request(url:string, init?:RequestInit) {
  const res=await fetch(url,{...init,credentials:"include",cache:"no-store"});
  const data=await res.json().catch(()=>null);
  if(!res.ok) throw new Error(typeof data?.detail==="string"?data.detail:`Request failed (${res.status})`);
  return data;
}
export default function OviCoreFlockForm({companyId,onClose,onCreated}:{companyId:number;onClose:()=>void;onCreated:()=>void|Promise<void>}) {
  const dialog=useRef<HTMLDialogElement>(null);
  const [context,setContext]=useState<Context|null>(null), [error,setError]=useState(""), [busy,setBusy]=useState(false);
  const [farm,setFarm]=useState(""), [shedId,setShedId]=useState(""), [code,setCode]=useState(""), [placement,setPlacement]=useState(""), [birds,setBirds]=useState(""), [density,setDensity]=useState(""), [weight,setWeight]=useState(""), [days,setDays]=useState(""), [allowance,setAllowance]=useState("1.5"), [notes,setNotes]=useState("");
  const [tab,setTab]=useState(0);
  const [programmes,setProgrammes]=useState<ProgrammeOptions|null>(null),[programmesError,setProgrammesError]=useState("");
  useEffect(()=>{let live=true;setProgrammes(null);setProgrammesError("");request(`/api/broilers/flock-programmes?company_id=${companyId}`).then((r:ProgrammeOptions)=>{if(live)setProgrammes(r)}).catch(e=>{if(live)setProgrammesError(e.message)});return()=>{live=false}},[companyId]);
  const [contacts,setContacts]=useState<Contact[]>([]), [contactsError,setContactsError]=useState(""), [contactsReady,setContactsReady]=useState(false);
  const [manageContacts,setManageContacts]=useState(false), [contactRole,setContactRole]=useState<string>("veterinarian"), [contactName,setContactName]=useState(""), [contactBusy,setContactBusy]=useState(false);
  useEffect(()=>{let live=true;setContacts([]);setContactsReady(false);setContactsError("");request(`/api/broilers/flock-contacts?company_id=${companyId}`).then((r:Contact[])=>{if(live){setContacts(r);setContactsReady(true)}}).catch(e=>{if(live)setContactsError(e.message)});return()=>{live=false}},[companyId]);
  async function addContact(){if(contactBusy||!contactName.trim())return;setContactBusy(true);setContactsError("");try{const c:Contact=await request("/api/broilers/flock-contacts",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({company_id:companyId,role:contactRole,name:contactName.trim()})});setContacts(old=>[...old,c]);setContactName("");update(`${c.role}_id`,String(c.id));}catch(e){setContactsError(e instanceof Error?e.message:"Could not add contact")}finally{setContactBusy(false)}}
  async function toggleContact(c:Contact){if(contactBusy)return;setContactBusy(true);setContactsError("");try{const changed:Contact=await request(`/api/broilers/flock-contacts/${c.id}/active?company_id=${companyId}`,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({active:!c.active})});setContacts(old=>old.map(x=>x.id===changed.id?changed:x));if(!changed.active)setProfile(old=>old[`${c.role}_id`]===String(c.id)?{...old,[`${c.role}_id`]:""}:old)}catch(e){setContactsError(e instanceof Error?e.message:"Could not update contact")}finally{setContactBusy(false)}}
  const [profile,setProfile]=useState<Record<string,string>>({});
  const update=(key:string,value:string)=>setProfile(prev=>({...prev,[key]:value,...(key==="feed_mill_id"?{feeding_program_id:""}:key==="breed"?{standard_key:""}:{})}));
  const profileFields=[["breed","Breed / strain"],["parent_flock_reference","Parent flock reference"],["hatchery_batch","Hatchery batch number"],["customer_reference","Customer flock reference"]];
  useEffect(()=>{dialog.current?.showModal(); let live=true; request(`/api/broilers/flock-creation-context?company_id=${companyId}`).then(c=>{if(live)setContext(c)}).catch(e=>{if(live)setError(e.message)}); return ()=>{live=false};},[companyId]);
  const sheds=context?.sheds??[], shed=sheds.find(s=>String(s.id)===shedId);
  const farms=Array.from(new Map(sheds.map(s=>[s.farm_id,s.farm_name])).entries());
  const capacity=shed&&Number(weight)>0&&Number(density)>0?Math.floor(shed.floor_area_m2*Number(density)/Number(weight)):null;
  const pickup=placement&&Number(days)>0?new Date(new Date(placement+"T00:00:00Z").getTime()+Number(days)*86400000).toISOString().slice(0,10):"—";
  function chooseShed(id:string){setShedId(id);const s=sheds.find(x=>String(x.id)===id);if(s){setDensity(String(s.default_density_kg_m2));setWeight(String(s.default_target_lw_kg));setDays(String(s.default_growout_days));setCode(`BR-${s.id}-${Date.now().toString(36).toUpperCase()}`);}}
  async function submit(e:FormEvent){e.preventDefault();if(busy||!shed||!context)return;if(profile.hatch_date&&profile.hatch_date>placement){setTab(1);setError("Hatch date cannot follow placement date");return;}setBusy(true);setError("");try{await request("/api/broilers/flock-creation",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({company_id:companyId,farm_id:shed.farm_id,shed_id:shed.id,cycle_code:code,placement_date:placement,planned_birds:Number(birds),target_density_kg_m2:Number(density),target_lw_kg:Number(weight),growout_days:Number(days),chick_allowance_pct:Number(allowance),notes,status:"Planned",profile:Object.fromEntries(Object.entries(profile).filter(([,v])=>v.trim()!=="").map(([k,v])=>[k,k==="expected_arrival_weight_g"||k==="bmp_version_id"?Number(v):v]))})});onClose();await onCreated();}catch(e){setError(e instanceof Error?e.message:"Could not create flock");setBusy(false);}}
  return <dialog ref={dialog} className={styles.dialog} onCancel={e=>{e.preventDefault();if(!busy)onClose();}} aria-labelledby="new-flock-title"><form onSubmit={submit} onInvalidCapture={e=>{if((e.target as HTMLElement).closest("[data-placement]"))setTab(0);else setTab(1);}}><header className={styles.header}><div><small>OVICORE · BROILER PRODUCTION</small><h2 id="new-flock-title">Create new flock</h2></div><button type="button" onClick={onClose} disabled={busy} aria-label="Close">×</button></header><div className={styles.body}>
  {error&&<p role="alert" className={styles.error}>{error}</p>}
  {!context&&!error&&<p>Loading authorised farms and sheds…</p>}
  {context&&<><div className={styles.context}><strong>{context.company_name}</strong><span>Broilers · Planned placement</span></div><nav className={styles.tabs} aria-label="Flock form sections">{["Placement","Flock details","Technical & suppliers","Programmes"].map((label,i)=><button key={label} type="button" aria-pressed={tab===i} onClick={()=>setTab(i)}>{label}</button>)}</nav><div className={styles.panel} data-placement hidden={tab!==0}><h3>Flock identity</h3><div className={styles.grid}>
  <label>Farm<select required value={farm} onChange={e=>{setFarm(e.target.value);setShedId("");setCode("");}}><option value="">Select farm</option>{farms.map(([id,name])=><option key={id} value={id}>{name}</option>)}</select></label>
  <label>Shed<select required value={shedId} onChange={e=>chooseShed(e.target.value)}><option value="">Select shed</option>{sheds.filter(s=>String(s.farm_id)===farm).map(s=><option key={s.id} value={s.id}>{s.shed_name}</option>)}</select></label>
  <label>Flock code<input required maxLength={100} value={code} onChange={e=>setCode(e.target.value)}/></label><label>Planned placement date<input required type="date" value={placement} onChange={e=>setPlacement(e.target.value)}/></label></div>
  <h3>Placement & planning targets</h3><div className={styles.grid}>
  <label>Planned birds<input required type="number" min="1" step="1" value={birds} onChange={e=>setBirds(e.target.value)}/></label><label>Grow-out days<input required type="number" min="1" max="365" value={days} onChange={e=>setDays(e.target.value)}/></label>
  <label>Target density (kg/m²)<input required type="number" min="0.01" max="99.99" step="0.01" value={density} onChange={e=>setDensity(e.target.value)}/></label><label>Target liveweight (kg)<input required type="number" min="0.01" max="19.99" step="0.01" value={weight} onChange={e=>setWeight(e.target.value)}/></label>
  <label>Chick allowance (%)<input required type="number" min="0" max="100" step="0.01" value={allowance} onChange={e=>setAllowance(e.target.value)}/></label><label>Shed floor area (m²)<input readOnly value={shed?.floor_area_m2??""}/></label></div>
  <div className={styles.context}><span>Estimated final pickup: <strong>{pickup}</strong></span><span>Calculated capacity: <strong>{capacity?.toLocaleString()??"—"}</strong></span></div>
  {capacity!==null&&Number(birds)>capacity&&<p className={styles.error}>Planned birds exceed the simple target-density estimate. Review thinning and stocking targets before placement.</p>}
  <label>Planning notes<textarea rows={3} value={notes} onChange={e=>setNotes(e.target.value)}/></label></div><div className={styles.panel} hidden={tab!==1}><h3>Biological details & traceability</h3><div className={styles.grid}>
  {profileFields.map(([key,label])=><label key={key}>{label}<input maxLength={120} value={profile[key]??""} onChange={e=>update(key,e.target.value)}/></label>)}
  <label>Hatch date<input type="date" max={placement||undefined} value={profile.hatch_date??""} onChange={e=>update("hatch_date",e.target.value)}/></label>
  <label>Expected arrival weight (g)<input type="number" min="0.01" max="200" step="0.01" value={profile.expected_arrival_weight_g??""} onChange={e=>update("expected_arrival_weight_g",e.target.value)}/></label>
  <label>Sex<select value={profile.sex??""} onChange={e=>update("sex",e.target.value)}><option value="">Not specified</option>{["Mixed","Male","Female","Unspecified"].map(v=><option key={v}>{v}</option>)}</select></label>
  <label>Production system<select value={profile.production_system??""} onChange={e=>update("production_system",e.target.value)}><option value="">Not specified</option>{["Conventional","Free range","Other"].map(v=><option key={v}>{v}</option>)}</select></label></div>
  <label>Special flock requirements<textarea rows={3} maxLength={2000} value={profile.special_requirements??""} onChange={e=>update("special_requirements",e.target.value)}/></label></div>
  <div className={styles.panel} hidden={tab!==2}><h3>Technical & supplier details</h3><label>Feed mill<select value={profile.feed_mill_id??""} onChange={e=>update("feed_mill_id",e.target.value)}><option value="">Not assigned</option>{(context.mills??[]).map(m=><option key={m.id} value={m.id}>{m.name}</option>)}</select></label>
  {contactsError&&<p role="alert" className={styles.error}>{contactsError}</p>}
  <div className={styles.grid}>{contactRoles.map(([role,label])=><label key={role}>{label}<select disabled={!contactsReady||contactBusy} value={profile[`${role}_id`]??""} onChange={e=>update(`${role}_id`,e.target.value)}><option value="">Not assigned</option>{contacts.filter(c=>c.role===role&&c.active).sort((a,b)=>a.name.localeCompare(b.name)).map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>)}</div>
  <button type="button" className={styles.contactButton} disabled={!contactsReady||busy} aria-expanded={manageContacts} onClick={()=>setManageContacts(v=>!v)}>{manageContacts?"Hide contact register":"Manage company contacts"}</button>
  {manageContacts&&<section className={styles.contactPanel}><h3>Company contact register</h3><p className={styles.hint}>Contacts are saved immediately to the working company, even if flock creation is cancelled.</p><div className={styles.grid}><label>Role<select value={contactRole} onChange={e=>setContactRole(e.target.value)}>{contactRoles.map(([role,label])=><option key={role} value={role}>{label}</option>)}</select></label><label>Name / organisation<input maxLength={160} value={contactName} onChange={e=>setContactName(e.target.value)}/></label></div><button type="button" className={styles.contactButton} disabled={contactBusy||busy||!contactName.trim()} onClick={addContact}>Add company contact</button>{contacts.filter(c=>c.role===contactRole).map(c=><div key={c.id} className={styles.contactRow}><span>{c.name} · {c.active?"Active":"Inactive"}</span><button type="button" className={styles.contactButton} disabled={contactBusy||busy} onClick={()=>toggleContact(c)}>{c.active?"Deactivate":"Reactivate"}</button></div>)}</section>}
  <label>Technical notes<textarea rows={5} maxLength={2000} value={profile.technical_notes??""} onChange={e=>update("technical_notes",e.target.value)} placeholder="Optional notes about vet, hatchery, nutritionist, processor or programmes — not formal assignments"/></label><p className={styles.hint}>Contacts and feed mill are saved as company-scoped profile assignments. Programme selection is on the Programmes tab. Notifications, approvals and feed ordering integration remain separate.</p></div>
  <div className={styles.panel} hidden={tab!==3}><h3>Production standards & programmes</h3>
  {programmesError&&<p role="alert" className={styles.error}>{programmesError}</p>}
  {!programmes&&!programmesError&&<p className={styles.hint}>Loading authorised programmes…</p>}
  <label>Breed performance standard<select disabled={!programmes} value={profile.standard_key??""} onChange={e=>{const id=e.target.value;const standard=programmes?.standards.find(x=>x.id===id);setProfile(old=>({...old,standard_key:id,...(standard?.breed?{breed:standard.breed}:{})}));}}><option value="">Not assigned</option>{programmes?.standards.map(x=><option key={x.id} value={x.id}>{x.name} · {x.code} ({x.scope})</option>)}</select></label>
  {programmes&&programmes.standards.length===0&&<p className={styles.hint}>No eligible Broiler standards are available. Import a Broiler standard in Administration.</p>}
  <label>Approved feeding programme<select disabled={!programmes||!profile.feed_mill_id} value={profile.feeding_program_id??""} onChange={e=>update("feeding_program_id",e.target.value)}><option value="">Not assigned</option>{programmes?.feeding_programs.filter(x=>x.mill_id===profile.feed_mill_id).map(x=><option key={x.id} value={x.id}>{x.name} · v{x.version}</option>)}</select></label>
  <p className={styles.hint}>{!profile.feed_mill_id?"Choose a feed mill on Technical & suppliers first.":programmes&&!programmes.feeding_programs.some(x=>x.mill_id===profile.feed_mill_id)?"No approved programmes with explicitly classified Broiler rations are available for this mill.":"The selected version is saved with the flock as a planning reference."}</p>
  <label>Batch Management Program (BMP)<select disabled={!programmes} value={profile.bmp_version_id??""} onChange={e=>update("bmp_version_id",e.target.value)}><option value="">Not assigned</option>{programmes?.bmps?.map(b=><option key={b.id} value={b.id}>{b.name} · v{b.version}</option>)}</select></label>
  <p className={styles.hint}>Only approved company-owned Broiler BMPs can be assigned. Create and approve a programme in Flock Management first.</p>
  <div className={styles.context}><span>Assignments are saved as historical snapshots. They do not yet change performance charts, feed orders, actual rations or notifications.</span></div></div>
  <p className={styles.hint}>Creates a planned cycle only. Additional fields are optional. Actual placement confirmation is separate.</p></>}
  </div><footer className={styles.footer}><button type="button" onClick={onClose} disabled={busy}>Cancel</button><button type="submit" disabled={busy||contactBusy||!context||!shed} className={styles.primary}>{busy?"Creating…":"Create planned flock"}</button></footer></form></dialog>;
}

export function OviCoreFlockProfile({companyId,planId,onClose,summary}:{companyId:number;planId:number;onClose:()=>void;summary?:Record<string,string|number|null>}) {
  type Value=string|number|null|undefined;
  const dialog=useRef<HTMLDialogElement>(null);
  const [tab,setTab]=useState(0);
  const [details,setDetails]=useState<Record<string,unknown>|null>(null),[error,setError]=useState("");
  useEffect(()=>{if(!dialog.current?.open)dialog.current?.showModal();},[]);
  useEffect(()=>{let live=true;setDetails(null);setError("");setTab(0);request(`/api/broilers/flock-creation/${planId}/profile?company_id=${companyId}`).then(r=>{if(live)setDetails(r.details??{})}).catch(e=>{if(live)setError(e.message)});return()=>{live=false};},[companyId,planId]);
  const value=(key:string):Value=>{const v=details?.[key];return typeof v==="string"||typeof v==="number"?v:undefined;};
  const display=(label:string,v:Value)=>{
    if(v===null||v===undefined||v==="")return "Not recorded";
    if(typeof v==="number")return v.toLocaleString("en-AU",{maximumFractionDigits:4});
    if(/date/i.test(label)){const iso=v.match(/^(\d{4})-(\d{2})-(\d{2})$/);if(iso)return `${iso[3]}/${iso[2]}/${iso[1]}`;if(/^\d{2}-\d{2}-\d{4}$/.test(v))return v.replace(/-/g,"/");}
    return v;
  };
  const fields=(items:[string,Value][]) => <div className={styles.grid}>{items.map(([label,v])=><label key={label}>{label}<input readOnly value={display(label,v)}/></label>)}</div>;
  const notes=(label:string,v:Value)=><label>{label}<textarea readOnly rows={4} style={{background:"#edf2ef"}} value={display(label,v)}/></label>;
  const profileFields=(items:[string,string][])=>fields(items.map(([label,key])=>[label,value(key)]));
  const profileState=error?<p role="alert" className={styles.error}>{error}</p>:details===null?<p role="status">Loading flock details…</p>:Object.keys(details).length===0?<p className={styles.hint}>No additional profile information has been recorded for this flock.</p>:null;
  return <dialog ref={dialog} className={styles.dialog} style={{position:"fixed",top:"50%",left:"50%",right:"auto",bottom:"auto",margin:0,transform:"translate(-50%, -50%)",height:"760px",minHeight:"0",maxHeight:"calc(100vh - 32px)",overflow:"hidden",boxSizing:"border-box"}} onCancel={e=>{e.preventDefault();onClose();}} aria-labelledby="flock-profile-title">
    <div style={{display:"flex",flexDirection:"column",height:"100%",maxHeight:"100%",minHeight:0}}>
      <header className={styles.header} style={{flexShrink:0}}><div><small>OVICORE · BROILER PRODUCTION</small><h2 id="flock-profile-title">Flock details</h2></div><button type="button" onClick={onClose} aria-label="Close">×</button></header>
      <div className={styles.body} style={{display:"flex",flexDirection:"column",flex:"1 1 0",minHeight:0,overflow:"hidden",boxSizing:"border-box"}}>
        <div className={styles.context} style={{flexShrink:0}}><strong>{summary?.["Cycle code"]??"Flock"}</strong><span>{summary?.Status??"Not recorded"}</span></div>
        <nav className={styles.tabs} style={{flexShrink:0}} aria-label="Flock details sections">{["Placement","Flock details","Technical & suppliers","Programmes"].map((label,i)=><button key={label} type="button" aria-pressed={tab===i} onClick={()=>setTab(i)}>{label}</button>)}</nav>
        <div key={tab} style={{flex:"1 1 0",minHeight:0,overflowY:"auto",scrollbarGutter:"stable",paddingRight:4}}>
          {tab===0&&<div className={styles.panel}><h3>Flock identity</h3>{fields(["Farm","Shed","Cycle code","Placement date"].map(label=>[label,summary?.[label]]))}<h3>Placement & planning targets</h3>{fields(["Planned birds","Required chicks","Processing date","Grow-out days","Target density (kg/m²)","Target liveweight (kg)","Chick allowance (%)","Shed floor area (m²)","Calculated capacity","Planned density (kg/m²)"].map(label=>[label,summary?.[label]]))}{notes("Planning notes",summary?.Notes)}</div>}
          {tab===1&&<div className={styles.panel}><h3>Biological details & traceability</h3>{profileState}{details!==null&&!error&&<>{profileFields([["Breed / strain","breed"],["Parent flock reference","parent_flock_reference"],["Hatchery batch number","hatchery_batch"],["Customer flock reference","customer_reference"],["Hatch date","hatch_date"],["Expected arrival weight (g)","expected_arrival_weight_g"],["Sex","sex"],["Production system","production_system"]])}{notes("Special flock requirements",value("special_requirements"))}</>}</div>}
          {tab===2&&<div className={styles.panel}><h3>Technical & supplier details</h3>{profileState}{details!==null&&!error&&<>{profileFields([["Feed mill at creation","feed_mill_name_at_creation"],...contactRoles.map(([role,label]):[string,string]=>[`${label} at creation`,`${role}_name_at_creation`])])}{notes("Technical notes",value("technical_notes"))}</>}</div>}
          {tab===3&&<div className={styles.panel}><h3>Production standards & programmes</h3>{profileState}{details!==null&&!error&&profileFields([["Performance standard at creation","standard_name_at_creation"],["Feeding programme at creation","feeding_program_name_at_creation"],["BMP at creation","bmp_name_at_creation"]])}<p className={styles.hint}>These are saved creation-time references, not a live programme assignment or completion record.</p></div>}
        </div>
        <p className={styles.hint} style={{flexShrink:0}}>Read-only view of register values and saved flock profile. Missing values are not estimated.</p>
      </div>
      <footer className={styles.footer} style={{flexShrink:0}}><button type="button" className={styles.primary} onClick={onClose}>Close</button></footer>
    </div>
  </dialog>;
}
