"use client";
import {useState} from "react";
import {ChevronRight} from "lucide-react";
import MobileNav,{type MobileSection} from "./MobileNav";
import MobileWorkspaceLinks from "./MobileWorkspaceLinks";
import BmpAlerts from "./BmpAlerts";
import {useOverdueBmp} from "./LayerNav";
import {useCurrentUser} from "@/hooks/useCurrentUser";
import styles from "./sharedMobile.module.css";
export default function PendingWorkspace({module,rearing=false}:{module:string;rearing?:boolean}){
 const [tab,setTab]=useState<MobileSection>("Home");const {currentUser,loadingUser,userError}=useCurrentUser();const raw=currentUser?.is_global_admin&&typeof window!=="undefined"?Number(localStorage.getItem("ovicore_selected_company_id")):currentUser?.company_id;const cid=raw&&Number.isInteger(raw)&&raw>0?raw:null;const overdue=useOverdueBmp("rearing",rearing?cid:null,rearing?currentUser?.id??null:null);
 return <main className={styles.moduleShell}><header className={styles.moduleHeader}><div><strong>OviCore</strong><small>{module}</small></div><MobileWorkspaceLinks/></header><section className={styles.moduleContent}><h1>{tab==="Home"?module:tab==="Capture"?"Daily data capture":tab==="Graphs"?"Performance graphs":"Notifications"}</h1>{tab==="Home"?<><p>Choose a task.</p>{(["Capture","Graphs","Alerts"] as MobileSection[]).map(section=><button key={section} className={styles.action} style={{width:"100%"}} onClick={()=>setTab(section)}>{section==="Capture"?"Daily data capture":section==="Graphs"?"Performance graphs":"Notifications"}<ChevronRight size={18}/></button>)}</>:tab==="Alerts"&&rearing?(loadingUser?<p>Checking session…</p>:userError?<p role="alert">{userError}</p>:currentUser?<BmpAlerts companyId={cid} kind="rearing"/>:<p>Sign in to view tasks.</p>):<div className={styles.notice}>This function is not yet available on mobile for {module}. No production data is shown.</div>}</section><MobileNav active={tab} onSelect={setTab} overdue={overdue}/></main>;
}
