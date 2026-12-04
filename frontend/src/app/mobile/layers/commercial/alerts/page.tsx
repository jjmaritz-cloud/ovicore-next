"use client";
import LayerNav from "../../../LayerNav";
import MobileWorkspaceLinks from "../../../MobileWorkspaceLinks";
import Link from "next/link";
import {useCurrentUser} from "@/hooks/useCurrentUser";
import BmpAlerts from "../../../BmpAlerts";
import styles from "../mobileLayers.module.css";
export default function MobileLayerAlerts(){const {currentUser,loadingUser,userError}=useCurrentUser();const selected=currentUser?.is_global_admin&&typeof window!=="undefined"?Number(localStorage.getItem("ovicore_selected_company_id")):currentUser?.company_id;const companyId=selected&&Number.isInteger(selected)&&selected>0?selected:null;return <main className={styles.shell}><header className={styles.header}><div className={styles.brand}><strong>OviCore · Alerts</strong></div><MobileWorkspaceLinks/></header><div className={styles.content}><h1 className={styles.title}>Notifications</h1>{loadingUser?<p>Checking session…</p>:userError?<p role="alert">{userError}</p>:currentUser?<BmpAlerts companyId={companyId} kind="commercial"/>:<p>Sign in to view tasks.</p>}<section className={styles.section}><Link className={styles.card} href="/mobile/layers/commercial/intelligence"><strong>Performance alerts</strong><small>Open existing farm intelligence.</small></Link></section></div><LayerNav active="Alerts"/></main>}
