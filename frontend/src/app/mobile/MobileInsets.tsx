"use client";
import {useEffect} from "react";
export default function MobileInsets({children}:{children:React.ReactNode}){useEffect(()=>{const root=document.documentElement;const native=/Android/i.test(navigator.userAgent)&&(/; wv\)/i.test(navigator.userAgent)||Boolean((window as Window & {Capacitor?:{isNativePlatform?:()=>boolean}}).Capacitor?.isNativePlatform?.()));if(native)root.classList.add("ovicoreAndroidWebView");return()=>root.classList.remove("ovicoreAndroidWebView");},[]);return <>{children}</>;}
