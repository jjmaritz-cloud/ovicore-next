"use client";
import Link from "next/link";
import { Home, ClipboardList, BarChart3, Bell } from "lucide-react";
import styles from "./sharedMobile.module.css";
export type MobileSection = "Home" | "Capture" | "Graphs" | "Alerts";
const icons = { Home, Capture: ClipboardList, Graphs: BarChart3, Alerts: Bell };
type Props = { active: MobileSection | null; links?: Record<MobileSection,string>; onSelect?: (section:MobileSection)=>void; overdue?:number|null };
export default function MobileNav({active,links,onSelect,overdue}:Props){
 return <nav className={styles.nav} aria-label="Mobile navigation">{(Object.keys(icons) as MobileSection[]).map(section=>{
 const Icon=icons[section]; const selected=section===active; const count=section==="Alerts"&&typeof overdue==="number"&&overdue>0?overdue:null;
 const label=count?`${section}, ${count} overdue BMP tasks`:section;
 const content=<><span className={styles.iconSlot}><Icon size={24} strokeWidth={2} aria-hidden="true"/>{count!==null&&<span className={styles.badge}>{count>99?"99+":count}</span>}</span><span className={styles.label}>{section}</span></>;
 return links?<Link key={section} href={links[section]} className={styles.tab} aria-label={label} aria-current={selected?"page":undefined}>{content}</Link>:<button key={section} type="button" onClick={()=>onSelect?.(section)} className={styles.tab} aria-label={label} aria-current={selected?"page":undefined}>{content}</button>;
 })}</nav>;
}
