"use client";
import {LayoutDashboard,Settings} from "lucide-react";
import styles from "./sharedMobile.module.css";
export default function MobileWorkspaceLinks(){return <div className={styles.headerControls}><a href="/mobile?select=module"><LayoutDashboard size={18} strokeWidth={2} aria-hidden="true"/>Modules</a><a href="/mobile?select=profile"><Settings size={18} strokeWidth={2} aria-hidden="true"/>Account</a></div>}
