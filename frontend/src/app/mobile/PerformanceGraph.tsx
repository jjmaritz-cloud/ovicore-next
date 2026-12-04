"use client";
import {useEffect,useMemo,useRef,useState} from "react";
import {Maximize,Minimize} from "lucide-react";
import styles from "./performanceGraph.module.css";
export type GraphPoint={key:string;label:string;actual:number|null;standard:number|null};
export type GraphOption<K extends string>={value:K;label:string};
const valid=(v:number|null):v is number=>typeof v==="number"&&Number.isFinite(v);
const day=(s:string)=>Date.parse(s.slice(0,10)+"T12:00:00Z");
export default function PerformanceGraph<K extends string>({data,metric,options,onMetricChange,unit,decimals,standardName,defaultWeekly=false,weeklyMethod="average"}:{data:GraphPoint[];metric:K;options:GraphOption<K>[];onMetricChange:(m:K)=>void;unit:string;decimals:number;standardName?:string|null;defaultWeekly?:boolean;weeklyMethod?:"average"|"last"|"sum"}){
 const [period,setPeriod]=useState<7|14|30|"all">("all"),[weekly,setWeekly]=useState(defaultWeekly),[showStandard,setShowStandard]=useState(true),[full,setFull]=useState(false),[selected,setSelected]=useState<number|null>(null);
 const plot=useRef<HTMLDivElement>(null);const [size,setSize]=useState({w:360,h:260});
 useEffect(()=>{const el=plot.current;if(!el)return;const update=()=>{const r=el.getBoundingClientRect();if(r.width>0&&r.height>0)setSize({w:r.width,h:r.height});};update();const observer=new ResizeObserver(update);observer.observe(el);return()=>observer.disconnect();},[]);
 useEffect(()=>{setSelected(null);},[metric,period,weekly,data]);
 useEffect(()=>{if(!full)return;const listener=(e:KeyboardEvent)=>{if(e.key==="Escape")setFull(false);};window.addEventListener("keydown",listener);return()=>window.removeEventListener("keydown",listener);},[full]);
 const points=useMemo(()=>{const sorted=[...data].filter(p=>Number.isFinite(day(p.key))).sort((a,b)=>day(a.key)-day(b.key));const end=sorted.length?day(sorted[sorted.length-1].key):0;const filtered=period==="all"?sorted:sorted.filter(p=>day(p.key)>=end-(period-1)*86400000);if(!weekly)return filtered;
 const groups=new Map<number,GraphPoint[]>();for(const p of filtered){const date=new Date(day(p.key));const start=day(p.key)-((date.getUTCDay()+6)%7)*86400000;const group=groups.get(start)||[];group.push(p);groups.set(start,group);}
 const aggregate=(values:(number|null)[],method:string)=>{const nums=values.filter(valid);return !nums.length?null:method==="last"?nums[nums.length-1]:method==="sum"?nums.reduce((a,b)=>a+b,0):nums.reduce((a,b)=>a+b,0)/nums.length;};
 return Array.from(groups.entries()).map(([start,g])=>({key:new Date(start).toISOString().slice(0,10),label:g[g.length-1].label,actual:aggregate(g.map(p=>p.actual),weeklyMethod),standard:aggregate(g.map(p=>p.standard),weeklyMethod)}));},[data,period,weekly,weeklyMethod]);
 const hasStandard=points.some(p=>valid(p.standard));const vals=points.flatMap(p=>showStandard?[p.actual,p.standard]:[p.actual]).filter(valid);const actualExists=points.some(p=>valid(p.actual));const min=vals.length?Math.min(...vals):0,max=vals.length?Math.max(...vals):1;const pad=Math.max((max-min)*.1,Math.abs(max)*.02,.01);const lo=min>=0?Math.max(0,min-pad):min-pad,hi=max+pad;
 const W=size.w,H=size.h,L=56,R=18,T=14,B=38;const pw=Math.max(1,W-L-R),ph=Math.max(1,H-T-B);const start=points.length?day(points[0].key):0,end=points.length?day(points[points.length-1].key):0;
 const x=(p:GraphPoint)=>L+(end===start ? .5 :(day(p.key)-start)/(end-start))*pw;const y=(v:number)=>T+ph*(1-(v-lo)/(hi-lo));
 const line=(key:"actual"|"standard")=>points.filter(p=>valid(p[key])).map(p=>`${x(p)},${y(p[key] as number)}`).join(" ");
 const index=selected===null?points.length-1:Math.min(selected,points.length-1);const current=points[index];const format=(v:number|null|undefined)=>valid(v??null)?Number(v).toFixed(decimals):"—";
 const inspect=(clientX:number,node:SVGSVGElement)=>{if(!points.length)return;const rect=node.getBoundingClientRect();const px=(clientX-rect.left)*W/rect.width;let best=0;for(let i=1;i<points.length;i++)if(Math.abs(x(points[i])-px)<Math.abs(x(points[best])-px))best=i;setSelected(best);};
 const ticks=points.filter((_,i)=>i===0||i===points.length-1||(points.length>2&&i%Math.max(1,Math.ceil(points.length/Math.max(2,Math.floor(pw/68))))===0));
 return <section className={`${styles.graph} ${full?styles.full:""}`} aria-label="Performance graph">
 <div className={styles.controls}><select aria-label="Metric" value={metric} onChange={e=>onMetricChange(e.target.value as K)}>{options.map(o=><option key={o.value} value={o.value}>{o.label}</option>)}</select><button type="button" className={styles.expand} onClick={()=>setFull(v=>!v)} aria-label={full?"Exit full screen":"Full screen"}>{full?<Minimize size={20}/>:<Maximize size={20}/>}</button></div>
 <div className={styles.filters}><div className={styles.segment} aria-label="Date range">{([7,14,30,"all"] as const).map(p=><button key={p} type="button" aria-pressed={period===p} onClick={()=>setPeriod(p)}>{p==="all"?"All":`${p}D`}</button>)}</div><div className={styles.segment} aria-label="Reporting interval"><button type="button" aria-pressed={!weekly} onClick={()=>setWeekly(false)}>Daily</button><button type="button" aria-pressed={weekly} onClick={()=>setWeekly(true)}>Weekly</button></div></div>
 <div className={styles.plot} ref={plot}>{!actualExists&&!(showStandard&&hasStandard)?<div className={styles.empty}>No recorded values for this metric and period.</div>:<svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${options.find(o=>o.value===metric)?.label||metric} (${unit})`} onPointerDown={e=>{e.currentTarget.setPointerCapture(e.pointerId);inspect(e.clientX,e.currentTarget);}} onPointerMove={e=>{if(e.buttons||e.pointerType==="mouse")inspect(e.clientX,e.currentTarget);}}>
 {[0,1,2,3,4].map(i=>{const v=hi-(hi-lo)*i/4;const yy=T+ph*i/4;return <g key={i}><line x1={L} x2={W-R} y1={yy} y2={yy} stroke="#dce7e1" strokeDasharray="3 4"/><text x={L-7} y={yy+4} textAnchor="end">{Number(v.toFixed(decimals))}</text></g>;})}
 {showStandard&&hasStandard&&<polyline points={line("standard")} fill="none" stroke="#85948e" strokeWidth="2" strokeDasharray="6 4"/>}<polyline points={line("actual")} fill="none" stroke="#137b59" strokeWidth="2.5" strokeLinejoin="round"/>
 {points.filter(p=>valid(p.actual)).map(p=><circle key={p.key} cx={x(p)} cy={y(p.actual as number)} r={points.length>50?1.5:2.5} fill="#137b59"/>)}
 {current&&<g><line x1={x(current)} x2={x(current)} y1={T} y2={H-B} stroke="#9eaaa3" strokeDasharray="3 3"/>{valid(current.actual)&&<circle cx={x(current)} cy={y(current.actual)} r="5" fill="#d88a25" stroke="white" strokeWidth="1.5"/>}</g>}
 {ticks.map(p=><text key={p.key} x={x(p)} y={H-B+19} textAnchor="middle">{p.label}</text>)}<text x={L+pw/2} y={H-3} textAnchor="middle">{unit||"Value"} · {weekly?"Weekly":"Daily"}</text></svg>}</div>
 <div className={styles.legend}><span><i/>Actual</span>{hasStandard&&<label><input type="checkbox" checked={showStandard} onChange={e=>setShowStandard(e.target.checked)}/><i/>Standard</label>}{hasStandard&&standardName&&<small>{standardName}</small>}</div>
 {current&&<div className={styles.readout} aria-live="polite"><span>{current.label} · {new Date(day(current.key)).toLocaleDateString("en-AU",{day:"numeric",month:"short",timeZone:"UTC"})}{weekly?" (week commencing)":""}</span><strong>{format(current.actual)} {unit}</strong>{showStandard&&hasStandard&&<span>Std {format(current.standard)} · Δ {valid(current.actual)&&valid(current.standard)?format(current.actual-current.standard):"—"}</span>}</div>}
 </section>;
}
