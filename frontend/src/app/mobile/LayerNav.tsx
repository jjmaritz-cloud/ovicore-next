"use client";
import {useEffect,useState} from "react";
import MobileNav,{type MobileSection} from "./MobileNav";
import {useCurrentUser} from "@/hooks/useCurrentUser";
export function useOverdueBmp(kind:"commercial"|"rearing", companyId:number|null, userId:number|null){
 const [result,setResult]=useState<{key:string;count:number}|null>(null); const key=`${userId}:${companyId}:${kind}`;
 useEffect(()=>{if(!companyId||!userId)return;let controller:AbortController|undefined;let disposed=false;
 const load=()=>{controller?.abort();controller=new AbortController();const signal=controller.signal;setResult(null);void fetch(`/api/bmp/action-centre?company_id=${companyId}&scope=${kind}`,{method:"POST",credentials:"include",cache:"no-store",signal}).then(async r=>{if(!r.ok)throw Error();const d=await r.json();if(!Array.isArray(d.items))throw Error();if(!disposed&&!signal.aborted)setResult({key,count:d.items.filter((t:{company_id:number;kind:string;display_status:string})=>t.company_id===companyId&&t.kind===kind&&t.display_status==="overdue").length});}).catch(()=>{});};
 load();window.addEventListener("ovicore-bmp-changed",load);window.addEventListener("focus",load);return()=>{disposed=true;controller?.abort();window.removeEventListener("ovicore-bmp-changed",load);window.removeEventListener("focus",load);};},[companyId,userId,kind,key]);
 return result?.key===key?result.count:null;
}
export default function LayerNav({active}:{active:MobileSection}){
 const {currentUser}=useCurrentUser();const raw=currentUser?.is_global_admin&&typeof window!=="undefined"?Number(localStorage.getItem("ovicore_selected_company_id")):currentUser?.company_id;const companyId=raw&&Number.isInteger(raw)&&raw>0?raw:null;
 const overdue=useOverdueBmp("commercial",companyId,currentUser?.id??null);
 return <MobileNav active={active} overdue={overdue} links={{Home:"/mobile/layers/commercial",Capture:"/mobile/layers/commercial/daily-entry",Graphs:"/mobile/layers/commercial/performance",Alerts:"/mobile/layers/commercial/alerts"}}/>;
}
