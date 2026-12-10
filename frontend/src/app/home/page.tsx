"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  Bird,
  Bell,
  Building2,
  RefreshCw,
  Info,
  ChevronDown,
  ClipboardCheck,
  Syringe,
  Sun,
  Wheat,
  BrainCircuit,
  Compass,
  ChartNoAxesCombined,
  Drumstick,
  Egg,
  Factory,
  FileText,
  Network,
  PackageCheck,
  Search,
  LogOut,
  ShieldCheck,
  Sprout,
  Users,
  type LucideIcon,
} from "lucide-react";

type ModuleIcon = LucideIcon;
type ModuleGroup =
  | "Egg Production"
  | "Broiler Production"
  | "Breeder & Hatchery"
  | "Planning & Operations"
  | "People, Safety & Compliance"
  | "Management & Setup";

type FilterKey = "All" | "Frequently Used" | ModuleGroup;

type ModuleCard = {
  name: string;
  eyebrow: string;
  description: string;
  tags: string[];
  href?: string;
  status: string;
  statusClass: string;
  icon: ModuleIcon;
  iconClass: string;
  group: ModuleGroup;
  featured?: boolean;
};

const modules: ModuleCard[] = [
  {
    name: "Commercial Rearing",
    eyebrow: "Pullet development",
    description:
      "Placements, growth, bodyweight, uniformity, feed, mortality and transfer readiness.",
    tags: ["Growth", "Uniformity", "Transfers"],
    href: "/layers/rearing",
    status: "Core",
    statusClass: "home-status-foundation",
    icon: Sprout,
    iconClass: "home-icon-rearing",
    group: "Egg Production",
    featured: true,
  },
  {
    name: "Commercial Layers",
    eyebrow: "Egg production",
    description:
      "Egg production, feed intake, mortality, standards, flock performance and profitability.",
    tags: ["Production", "Feed", "Performance"],
    href: "/layers/commercial",
    status: "Core",
    statusClass: "home-status-foundation",
    icon: ChartNoAxesCombined,
    iconClass: "home-icon-layers",
    group: "Egg Production",
    featured: true,
  },
  {
    name: "Grading",
    eyebrow: "Egg packing",
    description:
      "Egg receipts, grading results, pack sizes, rejects, stock movements and dispatch.",
    tags: ["Egg receipts", "Pack sizes", "Dispatch"],
    href: "/grading",
    status: "Admin pilot",
    statusClass: "home-status-live",
    icon: PackageCheck,
    iconClass: "home-icon-grading",
    group: "Egg Production",
  },
  {
    name: "Broilers",
    eyebrow: "Placement and performance",
    description:
      "Placements, shed density, daily house cards, growth signals and broiler supply pressure.",
    tags: ["Placements", "Daily entry", "Performance"],
    href: "/broilers",
    status: "Core",
    statusClass: "home-status-live",
    icon: Drumstick,
    iconClass: "home-icon-broilers",
    group: "Broiler Production",
    featured: true,
  },
  {
    name: "Processing",
    eyebrow: "Plant output",
    description:
      "Plant load, processing actuals, liveweight, dressed weight, yield and condemnation.",
    tags: ["Plant load", "Yield", "Close-out"],
    status: "Paid add-on",
    statusClass: "home-status-next",
    icon: Factory,
    iconClass: "home-icon-processing",
    group: "Broiler Production",
  },
  {
    name: "Breeder Rearing",
    eyebrow: "Parent stock development",
    description:
      "Placements, growth, bodyweight, uniformity, mortality, feed and transfer readiness.",
    tags: ["Growth", "Uniformity", "Transfers"],
    href: "/breeders/flocks",
    status: "Core",
    statusClass: "home-status-foundation",
    icon: Sprout,
    iconClass: "home-icon-rearing",
    group: "Breeder & Hatchery",
  },
  {
    name: "Breeder Production",
    eyebrow: "Parent stock production",
    description:
      "Breeder egg production, fertility, male ratio, mortality, hatch egg flow and flock performance.",
    tags: ["Production", "Fertility", "Hatch eggs"],
    href: "/breeders/production",
    status: "Core",
    statusClass: "home-status-foundation",
    icon: Bird,
    iconClass: "home-icon-breeders",
    group: "Breeder & Hatchery",
  },
  {
    name: "Hatchery",
    eyebrow: "Eggs to chicks",
    description:
      "Egg receiving, setters, hatchability, chick output and weekly chick availability.",
    tags: ["Eggs set", "Hatch %", "Chicks available"],
    href: "/hatchery",
    status: "Paid add-on",
    statusClass: "home-status-planned",
    icon: Egg,
    iconClass: "home-icon-hatchery",
    group: "Breeder & Hatchery",
  },
  {
    // Shared AI entry point. Module-specific Intelligence screens remain separate.
    name: "OviCore Intelligence",
    eyebrow: "Ask OviCore AI",
    description:
      "Ask questions about flock performance, mortality, feed, water and production across authorised operations.",
    tags: ["Ask questions", "Performance", "Insights"],
    href: "/intelligence",
    status: "New",
    statusClass: "home-status-live",
    icon: BrainCircuit,
    iconClass: "home-icon-planning",
    group: "Planning & Operations",
    featured: true,
  },
  {
    name: "Planning",
    eyebrow: "Command centre",
    description:
      "Connect supply, capacity, placements and demand in one integrated planning view.",
    tags: ["Supply vs demand", "Risk weeks", "Capacity"],
    href: "/planning",
    status: "Paid add-on",
    statusClass: "home-status-foundation",
    icon: Network,
    iconClass: "home-icon-planning",
    group: "Planning & Operations",
  },
	{
		name: "Feed Operations",
		eyebrow: "Feed management & supply",
		description:
			"Mill management, ration pricing, shed-based feed ordering, receiving and feed inventory.",
		tags: ["Mill management", "Feed ordering", "Receiving"],
		href: "/feed-operations",
		status: "Core",
		statusClass: "home-status-core",
		icon: Factory,
		iconClass: "home-icon-processing",
		group: "Planning & Operations",
	},
  {
    name: "Biosecurity & People Tracker",
    eyebrow: "People movement & site protection",
    description:
      "Track people, vehicles and biosecurity risk across farms with QR sign-in, movement history, entry screening and traceability.",
    tags: ["QR sign-in", "People tracker", "Risk alerts"],
    href: "/biosecurity",
    status: "Paid add-on",
    statusClass: "home-status-future",
    icon: Users,
    iconClass: "home-icon-admin",
    group: "People, Safety & Compliance",
  },
  {
    name: "People, Safety & Compliance",
    eyebrow: "Workforce and assurance",
    description:
      "Safety, training, incident management, audit readiness, corrective actions and compliance oversight.",
    tags: ["Safety", "Training", "Audit readiness"],
    href: "/compliance",
    status: "Core",
    statusClass: "home-status-foundation",
    icon: ShieldCheck,
    iconClass: "home-icon-admin",
    group: "People, Safety & Compliance",
  },
  {
    name: "Flock Management",
    eyebrow: "Batch management programs",
    description: "Prepare feed, lighting, vaccination and treatment schedules in one reusable flock program.",
    tags: ["BMP templates", "Programs", "Flock setup"],
    href: "/management/flocks",
    status: "New",
    statusClass: "home-status-live",
    icon: ClipboardCheck,
    iconClass: "home-icon-admin",
    group: "Management & Setup",
    featured: true,
  },
  {
    name: "Guided Tour",
    eyebrow: "Explore OviCore",
    description:
      "Take a guided walkthrough of OviCore operations, Intelligence, flock comparison, integrated planning and Audit Readiness.",
    tags: ["Overview", "AI", "Planning", "Feedback"],
    href: "/tour",
    status: "Start here",
    statusClass: "home-status-live",
    icon: Compass,
    iconClass: "home-icon-planning",
    group: "Management & Setup",
    featured: true,
  },
  {
    name: "Paper Capture & Templates",
    eyebrow: "Smart paper-to-digital workflows",
    description:
      "Print pre-filled shed sheets and capture completed paper records into OviCore using AI.",
    tags: ["Templates", "Pre-filled sheets", "AI capture"],
    href: "/paper-capture",
    status: "New",
    statusClass: "home-status-live",
    icon: FileText,
    iconClass: "home-icon-admin",
    group: "Management & Setup",
    featured: true,
  },
  {
    name: "Admin",
    eyebrow: "OviCore setup",
    description:
      "Companies, farms, sheds, users, access levels and module settings.",
    tags: ["Companies", "Farms & sheds", "Users"],
    href: "/admin",
    status: "Global admin",
    statusClass: "home-status-admin",
    icon: ShieldCheck,
    iconClass: "home-icon-admin",
    group: "Management & Setup",
    featured: true,
  },
];

type ApprovalNotice = {version_id:number;company_id:number;name:string;version:number;production_type:string;label:string;approved:number;required:number;waiting:string[];waiting_since:string|null;action:string};
type ApprovalSummary={eligible:boolean;items:ApprovalNotice[]};
type NotificationKind = "overdue" | "today" | "upcoming" | "signoff" | "escalation" | "history";
type ReviewMode = "complete" | "extend" | "exempt" | "reopen";
type AuditActor = {account_name?: string; user_id?: number};
type LiveActivity = { id: string; title: string; category: string; instructions: string; responsible: string; version: number; start_date: string; due_date: string; display_status: "overdue" | "due" | "upcoming" | "historical_unverified" | "completed" | "exempted" | "superseded"; company_id: number; flock_id: number; flock_code: string; kind: "rearing" | "commercial" | "broilers"; production_type: string; farm_name: string; shed_name: string; reminder_status?: "none" | "advance" | "due" | "overdue"; escalation_due?: boolean; escalation_role?: string | null; escalation_due_date?: string | null; policy_resolved?: boolean; days_overdue?: number; can_extend_deadline?: boolean; can_exempt?: boolean; can_reconcile?: boolean; can_complete_activity?: boolean; status?: string; original_due_date?: string; historical_origin?: boolean; historical_cutoff?: string; actual_date?: string; signed_by?: AuditActor; signed_at?: string; comments?: string; generated_at?: string; generated_by?: AuditActor; superseded_at?: string; superseded_by?: AuditActor; historical_resolution?: {action:string;reason:string;resolved_by:AuditActor;resolved_at:string}; resolution_history?: {action:string;previous_status:string;new_status:string;due_date:string;reason:string;approved_by:AuditActor;approved_at:string}[]; deadline_extensions?: {previous_due_date:string; revised_due_date:string; reason:string; approved_by:{account_name?:string}; approved_at:string}[] };
type LiveResponse = { today: string; items: LiveActivity[]; issues: {flock_code: string; message: string}[]; history?: LiveActivity[]; history_total?: number; historical_pending?: number; historical_issues?: {flock_code:string;message:string}[]; history_page?:number; history_page_size?:number };
type LiveCompany = { id: number; company_name: string; active: boolean };
const statusLabels: Record<NotificationKind, string> = {overdue: "Overdue", today: "Due / in progress", upcoming: "Upcoming", signoff: "Awaiting sign-off", escalation: "Escalation due", history: "History / review"};
const notificationKind = (item: LiveActivity): Exclude<NotificationKind,"signoff" | "escalation"> => item.display_status === "due" ? "today" : item.display_status === "overdue" || item.display_status === "upcoming" ? item.display_status : "history";
const historicalLabels: Record<string,string> = {historical_unverified:"Historical — unverified", completed:"Completed", exempted:"Exempted", superseded:"Superseded"};
const canSignOff = (item:LiveActivity) => item.can_complete_activity ?? (item.display_status==="due" || item.display_status==="overdue");
// Use the API's operational date, not the browser's local timezone.
function notificationBannerStatus(live: LiveResponse | null, error: string) {
  if (!live || error) return { tone: "neutral", dueSoon: 0 };
  const end = new Date(`${live.today}T00:00:00Z`);
  end.setUTCDate(end.getUTCDate() + 7);
  const cutoff = end.toISOString().slice(0, 10);
  const dueSoon = live.items.filter(item => item.display_status === "due" ||
    (item.display_status === "upcoming" && item.start_date <= cutoff)).length;
  const tone = live.items.some(item => item.display_status === "overdue") ? "urgent" :
    live.issues.length ? "neutral" : dueSoon > 0 ? "warning" : "clear";
  return { tone, dueSoon };
}
const auDate = (value: string) => value.split("-").reverse().join("/");
async function liveRequest<T>(url: string, method = "GET", body?: object, signal?: AbortSignal): Promise<T> {
  const r = await fetch(url, {method, credentials:"include",cache:"no-store", signal, ...(body ? {headers:{"Content-Type":"application/json"},body:JSON.stringify(body)} : {})});
  if (!r.ok) {const error = await r.json().catch(()=>null);throw new Error(r.status===401 ? "Your session expired. Sign in again to load activities." : typeof error?.detail==="string" ? error.detail : `Request failed (${r.status})`);}
  return r.json();
}

const groupOrder: ModuleGroup[] = [
  "Egg Production",
  "Broiler Production",
  "Breeder & Hatchery",
  "Planning & Operations",
  "People, Safety & Compliance",
  "Management & Setup",
];

const filters: FilterKey[] = ["All", "Frequently Used", ...groupOrder];

function ModuleCardView({
  module,
  compact = false,
  companyId,
  requireCompany = false,
}: {
  module: ModuleCard;
  compact?: boolean;
  companyId: number | null;
  requireCompany?: boolean;
}) {
  const companyScoped = module.href !== "/admin" && module.href !== "/tour";
  const blocked = companyScoped && requireCompany && !companyId;
  const href = module.href && companyScoped && companyId ? `${module.href}${module.href.includes("?") ? "&" : "?"}company_id=${companyId}` : module.href;
  const Icon = module.icon;
  const isGuidedTour = module.name === "Guided Tour";
  const isBiosecurity = module.name === "Biosecurity & People Tracker";
  const isPaperCapture = module.name === "Paper Capture & Templates";
  const isAiIntelligence = module.name === "OviCore Intelligence";

  const content = (
    <>
      {isAiIntelligence && (
        <div className="home-ai-orbit" aria-hidden="true">
          <span className="home-ai-orbit-ring home-ai-orbit-ring-outer" />
          <span className="home-ai-orbit-ring home-ai-orbit-ring-inner" />
          <BrainCircuit size={36} strokeWidth={1.5} />
          <span className="home-ai-orbit-pulse" />
        </div>
      )}
      <div className="home-module-card-top">
        <div className={`home-module-icon ${module.iconClass}`}>
          <Icon
            size={compact ? 17 : 19}
            strokeWidth={2.25}
            aria-hidden="true"
          />
        </div>

        <div className="home-module-heading">
          <span className="home-module-eyebrow">
            {module.eyebrow}
          </span>
          <h2>{module.name}</h2>
        </div>

        <span
          className={`home-module-status ${module.statusClass}`}
        >
          {module.status}
        </span>
      </div>

      {!compact && (
        <p className="home-module-description">
          {module.description}
        </p>
      )}

      {!compact && (
        <div className="home-module-tags">
          {module.tags.map((tag) => (
            <span key={tag}>{tag}</span>
          ))}
        </div>
      )}

      <div className="home-module-footer">
        <span>
          {isAiIntelligence ? "Launch Intelligence" : isGuidedTour
            ? "Take the tour"
            : module.href
              ? blocked ? "Select company first" : "Open module"
              : "Module not enabled"}
        </span>
        <span className="home-module-arrow">
          {module.href && !blocked ? "→" : "•"}
        </span>
      </div>
    </>
  );

  if (!href || blocked) {
    return (
      <article
        className={`home-module-card home-module-card-disabled${
          compact ? " home-module-card-compact" : ""
        }${isGuidedTour ? " home-module-card-tour" : ""}${isBiosecurity ? " home-module-card-biosecurity" : ""}${isPaperCapture ? " home-module-card-paper-capture" : ""}${isAiIntelligence ? " home-module-card-ai" : ""}`}
        aria-disabled="true"
      >
        {content}
      </article>
    );
  }

  return (
    <Link
      className={`home-module-card${
        compact ? " home-module-card-compact" : ""
      }${isGuidedTour ? " home-module-card-tour" : ""}${isBiosecurity ? " home-module-card-biosecurity" : ""}${isPaperCapture ? " home-module-card-paper-capture" : ""}${isAiIntelligence ? " home-module-card-ai" : ""}`}
      href={href}
    >
      {content}
    </Link>
  );
}

function CompactActivityRows({item,kind,Icon,open,today,saving,onToggle,onReview}:{item:LiveActivity;kind:ReturnType<typeof notificationKind>;Icon:LucideIcon;open:boolean;today?:string;saving:boolean;onToggle:()=>void;onReview:(item:LiveActivity,mode?:ReviewMode)=>void}) {
  function selectAction(value:string) {
    if(value==="signoff" && canSignOff(item) && !saving) onReview(item);
    else if(value==="extend" && item.can_extend_deadline && !saving) onReview(item,"extend");
    else if(value==="exempt" && item.can_exempt && !saving) onReview(item,"exempt");
    else if(value==="reopen" && item.can_reconcile && !saving) onReview(item,"reopen");
    else if(value==="details") onToggle();
  }
  return <>
    <tr className={`home-compact-row home-compact-row-${kind}`}>
      <td><span className="home-compact-title"><Icon size={16} aria-hidden="true"/><strong>{item.title}</strong></span></td>
      <td>{item.farm_name} / {item.shed_name}</td>
      <td className="home-compact-date">{auDate(item.due_date)}</td>
      <td><span className={`home-compact-status home-compact-status-${item.escalation_due?"overdue":kind}`}>{item.escalation_due?"Escalation due":kind==="today"&&item.due_date===today?"Due today":kind==="history"?historicalLabels[item.display_status]??"History":statusLabels[kind]}</span></td>
      <td><select className="home-compact-action home-compact-selector" aria-label={`Actions for ${item.title}, ${item.shed_name}`} value="" onChange={event=>{const value=event.currentTarget.value; if(value==="flock") { window.location.assign(item.kind==="broilers"?`/broilers/cycles?company_id=${item.company_id}`:`/layers/${item.kind}/flocks?company_id=${item.company_id}`); } else { selectAction(value); }}}>
        <option value="" disabled>Actions</option>
        {canSignOff(item)&&<option value="signoff" disabled={saving}>{item.display_status==="historical_unverified"?"Confirm historical completion":"Sign off"}</option>}
        {item.can_extend_deadline&&<option value="extend" disabled={saving}>Extend deadline</option>}
        {item.can_exempt&&<option value="exempt" disabled={saving}>Approve exemption</option>}
        {item.can_reconcile&&<option value="reopen" disabled={saving}>Return to outstanding</option>}
        <option value="details">{open?"Hide activity details":"View activity details / history"}</option>
        <option value="flock">Open flock register</option>
      </select></td>
    </tr>
    {open && <tr><td colSpan={5} className="home-compact-detail"><div className="home-compact-action-panel">
      <div className="home-compact-meta">{item.production_type} · BMP v{item.version} · {item.flock_code}{item.escalation_due&&<> · Escalation due: {item.escalation_role??"Role not specified"} (recipient not assigned)</>}{item.reminder_status&&item.reminder_status!=="none"&&<> · {item.reminder_status==="advance"?"Advance reminder":item.reminder_status==="due"?"Due-date reminder":"Overdue reminder"}</>}{item.policy_resolved===false&&<> · Reminder configuration needs review</>}</div>
      {Boolean(item.deadline_extensions?.length)&&<details className="home-compact-history"><summary>Deadline approval history</summary>{item.deadline_extensions?.map((entry,i)=><p key={i}>{auDate(entry.previous_due_date)} → {auDate(entry.revised_due_date)} · {entry.approved_by.account_name??"Administrator"} · {entry.approved_at} · {entry.reason}</p>)}</details>}
      <div className="home-compact-meta">Original deadline: {auDate(item.original_due_date??item.due_date)} · Current deadline: {auDate(item.due_date)}{item.generated_at&&<> · Recorded: {item.generated_at} · {item.generated_by?.account_name??"OviCore"}</>}</div>
      {item.historical_origin&&<p>Pre-activation schedule candidate{item.historical_cutoff?` (activation ${auDate(item.historical_cutoff)})`:""}. The programme was not necessarily in force at the original date.</p>}
      {item.actual_date&&<p>Actual completion: {auDate(item.actual_date)} · {item.signed_by?.account_name??"Account unavailable"} · {item.signed_at} · {item.comments}</p>}
      {item.historical_resolution&&<p>Historical completion approved by {item.historical_resolution.resolved_by.account_name??"Administrator"} · {item.historical_resolution.resolved_at} · {item.historical_resolution.reason}</p>}
      {item.resolution_history?.map((event,i)=><p key={`resolution-${i}`}>{event.action==="exempt"?"Approved exemption":"Returned to outstanding"} · {event.approved_by.account_name??"Administrator"} · {event.approved_at} · {event.reason}</p>)}
      {item.superseded_at&&<p>Superseded: {item.superseded_at} · {item.superseded_by?.account_name??"OviCore"}</p>}
    </div></td></tr>}
  </>;
}

export default function HomePage() {
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState("");

  async function logout() {
    if (loggingOut) return;
    setLoggingOut(true);
    setLogoutError("");
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    try {
      const response = await fetch("/api/auth/logout", {
        method: "POST",
        credentials: "include",
        cache: "no-store",
        signal: controller.signal,
      });
      if (!response.ok && response.status !== 401) {
        throw new Error("Logout failed");
      }
      // Clear remembered identity and selections, not offline production drafts.
      for (const key of [
        "ovicore_selected_company_id", "ovicore_selected_farm_id",
        "ovicore_selected_shed_id", "ovicore_selected_flock_id",
        "ovicore_mobile_cached_user", "ovicore_mobile_selected_plan_id",
        "ovicore_mobile_selected_module",
      ]) window.localStorage.removeItem(key);
      window.sessionStorage.removeItem("ovicore_logout_message");
      window.location.replace("/login");
    } catch {
      setLogoutError("Could not confirm logout. Check your connection and try again.");
      setLoggingOut(false);
    } finally {
      window.clearTimeout(timeout);
    }
  }

  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notificationFilter, setNotificationFilter] = useState<"all" | NotificationKind | "approvals">("all");
  const [openActivity, setOpenActivity] = useState<string | null>(null);
  const [companies,setCompanies] = useState<LiveCompany[]>([]);
  const [companyId,setCompanyId] = useState<number|null>(null);
  const currentCompanyRef=useRef<number|null>(null);
  const [live,setLive] = useState<LiveResponse|null>(null);
  const [approvalNotices,setApprovalNotices]=useState<ApprovalNotice[]>([]);
  const [approvalError,setApprovalError]=useState("");
  const [approvalEligible,setApprovalEligible]=useState(false);
  const [studioCompanies,setStudioCompanies]=useState<number[]>([]);
  const [error,setError] = useState("");
  const [refresh,setRefresh] = useState(0);
  const [loading,setLoading] = useState(true);
  const [selected,setSelected] = useState<LiveActivity|null>(null);
  const [actual,setActual] = useState("");
  const [reviewMode,setReviewMode] = useState<ReviewMode>("complete");
  const [historyPage,setHistoryPage] = useState(1);
  const viewingHistory=notificationFilter==="history";
  const [comments,setComments] = useState("");
  const [confirmed,setConfirmed] = useState(false);
  const [saving,setSaving] = useState(false);
  const [signError,setSignError] = useState("");
  const [success,setSuccess] = useState("");
  useEffect(()=>{const controller=new AbortController();liveRequest<{id:number}[]>("/api/bmp/companies","GET",undefined,controller.signal).then(rows=>{if(!controller.signal.aborted)setStudioCompanies(rows.map(r=>r.id))}).catch(()=>{if(!controller.signal.aborted)setStudioCompanies([])});return()=>controller.abort()},[companyId,refresh]);
  useEffect(()=>{if(selected)document.getElementById("home-live-signoff")?.scrollIntoView({behavior:"smooth",block:"nearest"});},[selected]);
  useEffect(()=>{
    const controller = new AbortController();
    liveRequest<LiveCompany[]>("/api/access/companies","GET",undefined,controller.signal).then(rows=>{
      if(controller.signal.aborted)return;
      const active=rows.filter(c=>c.active);setCompanies(active);
      const requested=Number(new URLSearchParams(window.location.search).get("company_id"));
      const preferred=Number(window.localStorage.getItem("ovicore_selected_company_id"));
      const resolved=active.find(c=>c.id===requested)?.id ?? active.find(c=>c.id===preferred)?.id ?? (active.length===1 ? active[0].id : null);
      rememberCompany(resolved);
      currentCompanyRef.current=resolved;
      setCompanyId(resolved);
    }).catch(e=>{if(!controller.signal.aborted)setError(e.message);}).finally(()=>{if(!controller.signal.aborted)setLoading(false);});
    return ()=>controller.abort();
  },[]);
  useEffect(()=>{
    if(!companyId)return;
    const controller=new AbortController();
    let pending=false;
    async function load(){
      if(pending || controller.signal.aborted)return;
      pending=true;
      try {const result=await liveRequest<LiveResponse>(`/api/bmp/action-centre?company_id=${companyId}${viewingHistory?`&history_page=${historyPage}`:""}`,"POST",undefined,controller.signal);if(!controller.signal.aborted && currentCompanyRef.current===companyId){setLive(result);setError("");}}
      catch(e){if(!controller.signal.aborted && currentCompanyRef.current===companyId){setLive(null);setSelected(null);setError(e instanceof Error?e.message:"Could not load activities");}}
      finally{pending=false;if(!controller.signal.aborted && currentCompanyRef.current===companyId)setLoading(false);}
    }
    setLoading(true);void load();
    const interval=window.setInterval(()=>{if(document.visibilityState==="visible")void load();},60000);
    const focus=()=>void load();window.addEventListener("focus",focus);
    return ()=>{controller.abort();window.clearInterval(interval);window.removeEventListener("focus",focus);};
  },[companyId,refresh,viewingHistory,historyPage]);
  useEffect(()=>{
    if(!companyId)return;
    const controller=new AbortController();let pending=false;
    async function load(){if(pending||controller.signal.aborted)return;pending=true;
      try{const rows=await liveRequest<ApprovalSummary>(`/api/bmp-workflow/notification-summary?company_id=${companyId}`,"GET",undefined,controller.signal);if(!Array.isArray(rows.items)||typeof rows.eligible!=="boolean")throw new Error("Invalid approval response");if(!controller.signal.aborted&&currentCompanyRef.current===companyId){setApprovalNotices(rows.items);setApprovalEligible(rows.eligible);setApprovalError("");}}
      catch(e){if(!controller.signal.aborted&&currentCompanyRef.current===companyId){setApprovalNotices([]);setApprovalError("BMP approvals unavailable. Refresh to retry.");}}
      finally{pending=false;}}
    void load();const interval=window.setInterval(()=>{if(document.visibilityState==="visible")void load()},60000);const focus=()=>void load();window.addEventListener("focus",focus);
    return()=>{controller.abort();window.clearInterval(interval);window.removeEventListener("focus",focus)};
  },[companyId,refresh]);
  function rememberCompany(id:number|null){
    const storage=window.localStorage;
    if(storage.getItem("ovicore_selected_company_id") !== (id ? String(id) : null)){
      for(const key of ["ovicore_selected_farm_id","ovicore_selected_shed_id","ovicore_selected_flock_id","ovicore_mobile_selected_plan_id"]) storage.removeItem(key);
    }
    if(id) storage.setItem("ovicore_selected_company_id",String(id));
    else storage.removeItem("ovicore_selected_company_id");
    const url=new URL(window.location.href);
    if(url.searchParams.has("company_id")){
      if(id) url.searchParams.set("company_id",String(id)); else url.searchParams.delete("company_id");
      window.history.replaceState(window.history.state,"",url.toString());
    }
  }
  function changeCompany(id:number|null){
    if(saving || (id!==null && !companies.some(c=>c.id===id)))return;
    currentCompanyRef.current=id;
    setLive(null);setApprovalEligible(false);setApprovalNotices([]);setApprovalError("");setError("");setSignError("");setSuccess("");setSelected(null);setActual("");setComments("");setConfirmed(false);setReviewMode("complete");setHistoryPage(1);setCompanyId(id);setLoading(!!id);setNotificationFilter("all");setOpenActivity(null);rememberCompany(id);
  }
  const notifications=[...(live?.items ?? [])].sort((a,b)=>Number(!!b.escalation_due)-Number(!!a.escalation_due)||Number(b.display_status==="overdue")-Number(a.display_status==="overdue")||Number(b.display_status==="due")-Number(a.display_status==="due")||Number(b.reminder_status!==undefined&&b.reminder_status!=="none")-Number(a.reminder_status!==undefined&&a.reminder_status!=="none")||a.due_date.localeCompare(b.due_date));
  const counts={escalation:notifications.filter(x=>x.escalation_due).length,overdue:notifications.filter(x=>x.display_status==="overdue").length,today:notifications.filter(x=>x.display_status==="due").length,upcoming:notifications.filter(x=>x.display_status==="upcoming").length,signoff:notifications.filter(x=>x.display_status!=="upcoming").length};
  const banner = notificationBannerStatus(live, error);
  const visibleApprovals=notificationFilter==="all"||notificationFilter==="approvals"?approvalNotices:[];
  const totalNotifications=notifications.length+approvalNotices.length;
  const matching=viewingHistory?(live?.history_page===historyPage?live.history??[]:[]):notifications.filter(x=>notificationFilter==="all" || (notificationFilter==="signoff" ? x.display_status!=="upcoming" : notificationFilter==="escalation" ? !!x.escalation_due : notificationKind(x)===notificationFilter));

  function review(item:LiveActivity, mode:ReviewMode="complete"){setOpenActivity(null);setReviewMode(mode);setSelected(item);setActual(item.display_status==="historical_unverified"?"":live?.today??"");setComments("");setConfirmed(false);setSignError("");setSuccess("");}
  async function approveExtension(){
    if(!selected||!live||saving||!confirmed||!selected.can_extend_deadline||!actual||actual<=selected.due_date||actual<live.today||!comments.trim()||selected.company_id!==companyId)return;
    setSaving(true);setSignError("");
    try{await liveRequest(`/api/bmp/layer-activities/${selected.kind}/${selected.flock_id}/extend-deadline?company_id=${selected.company_id}`,"POST",{activity_id:selected.id,expected_due_date:selected.due_date,revised_due_date:actual,reason:comments.trim(),confirmed:true});setSuccess(`${selected.title}: deadline extension approved.`);setSelected(null);setRefresh(v=>v+1);}
    catch(e){setSignError(e instanceof Error?e.message:"Approval failed");}finally{setSaving(false);}
  }
  async function approveResolution(){
    if(!selected||!live||saving||!confirmed||!comments.trim()||selected.company_id!==companyId)return;
    if((reviewMode!=="exempt"&&reviewMode!=="reopen")||(reviewMode==="exempt"&&!selected.can_exempt)||(reviewMode==="reopen"&&!selected.can_reconcile))return;
    setSaving(true);setSignError("");
    try{await liveRequest(`/api/bmp/layer-activities/${selected.kind}/${selected.flock_id}/resolve?company_id=${selected.company_id}`,"POST",{activity_id:selected.id,expected_status:selected.status??(selected.display_status==="historical_unverified"?"historical_unverified":"pending"),expected_due_date:selected.due_date,action:reviewMode,reason:comments.trim(),confirmed:true});setSuccess(`${selected.title}: ${reviewMode==="exempt"?"exemption approved":"returned to outstanding"}.`);setSelected(null);setHistoryPage(1);setRefresh(v=>v+1);}
    catch(e){setSignError(e instanceof Error?e.message:"Approval failed");}finally{setSaving(false);}
  }
  async function signOff(){
    if(!selected||!live||saving||!confirmed||!canSignOff(selected)||!actual||actual<selected.start_date||actual>live.today||selected.company_id!==companyId||(selected.display_status==="historical_unverified"&&!comments.trim()))return;
    setSaving(true);setSignError("");
    try{await liveRequest(`/api/bmp/layer-activities/${selected.kind}/${selected.flock_id}/complete?company_id=${selected.company_id}`,"POST",{activity_id:selected.id,actual_date:actual,comments,confirmed:true,...(selected.display_status==="historical_unverified"?{expected_status:"historical_unverified",expected_due_date:selected.due_date}:{})});setLive(old=>old?{...old,items:old.items.filter(x=>x.id!==selected.id)}:old);setSuccess(`${selected.title} signed off.`);setSelected(null);setHistoryPage(1);setRefresh(v=>v+1);}
    catch(e){setSignError(e instanceof Error?e.message:"Sign-off failed");}finally{setSaving(false);}
  }
  const [query, setQuery] = useState("");
  const [activeFilter, setActiveFilter] =
    useState<FilterKey>("All");

  const normalisedQuery = query.trim().toLowerCase();

  const filteredModules = useMemo(
    () =>
      modules.filter((module) => {
        if(module.href==="/management/flocks"&&!(companyId?studioCompanies.includes(companyId):studioCompanies.length>0))return false;
        const matchesFilter =
          activeFilter === "All" ||
          (activeFilter === "Frequently Used"
            ? Boolean(module.featured && module.href)
            : module.group === activeFilter);

        const searchText = [
          module.name,
          module.eyebrow,
          module.description,
          module.group,
          module.status,
          ...module.tags,
        ]
          .join(" ")
          .toLowerCase();

        return (
          matchesFilter &&
          (!normalisedQuery ||
            searchText.includes(normalisedQuery))
        );
      }),
    [activeFilter, normalisedQuery, studioCompanies, companyId],
  );

  return (
    <main className="ovicore-home-shell">
      <section className="ovicore-home-content" data-tour="module-selector">
        <header className="home-select-header">
          <div className="home-select-title">
            <span className="home-hero-eyebrow">
              OviCore intelligence platform
            </span>
            <h1>Select a module</h1>
            <p>
              Find the part of the business you need and open it
              directly.
            </p>
          </div>

          <div className="home-header-actions">
          {companies.length>1 ? <label className="home-header-company">
            <Building2 size={17} aria-hidden="true" />
            <select aria-label="Working company" title={companies.find(c=>c.id===companyId)?.company_name??"Select company"} value={companyId??""} disabled={saving} onChange={e=>changeCompany(e.target.value?Number(e.target.value):null)}>
              <option value="">Select company</option>{companies.map(c=><option key={c.id} value={c.id}>{c.company_name}</option>)}
            </select>
          </label> : companies.length===1 ? <span className="home-header-company-name" title={companies[0].company_name}><Building2 size={17} aria-hidden="true"/><span>{companies[0].company_name}</span></span> : null}
          <label className="home-module-search">
            <Search size={18} aria-hidden="true" />
            <input
              value={query}
              onChange={(event) =>
                setQuery(event.target.value)
              }
              placeholder="Search modules…"
              aria-label="Search OviCore modules"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                aria-label="Clear module search"
              >
                ×
              </button>
            )}
          </label>
          <button type="button" className="home-logout-button" onClick={logout} disabled={loggingOut} aria-busy={loggingOut}>
            <LogOut size={18} aria-hidden="true" />
            {loggingOut ? "Logging out…" : "Logout"}
          </button>
          {logoutError && <p className="home-logout-error" role="alert">{logoutError}</p>}
          </div>
        </header>

        <nav
          className="home-module-filters"
          aria-label="Filter modules by business area"
        >
          {filters.map((filter) => (
            <button
              key={filter}
              type="button"
              className={
                activeFilter === filter ? "active" : ""
              }
              onClick={() => setActiveFilter(filter)}
            >
              {filter}
            </button>
          ))}
        </nav>

        <section className="home-notifications" aria-label="Live notifications and action centre">
          <button
            type="button"
            className={`home-notification-banner home-notification-banner-${approvalNotices.length&&banner.tone==="clear"?"warning":banner.tone}`}
            aria-expanded={notificationsOpen}
            aria-controls="home-notification-details"
            onClick={() => setNotificationsOpen((open) => !open)}
          >
            <span className="home-notification-banner-bell"><Bell size={20} aria-hidden="true" /></span>
            <span className="home-notification-banner-title">{live ? `${totalNotifications} Active Notifications${live.issues.length ? " · Check required" : ""}` : approvalNotices.length ? `${approvalNotices.length} BMP approvals · activities unavailable` : loading ? "Loading notifications…" : error ? "Notifications unavailable" : companies.length ? "Select a company to view notifications" : "No accessible companies"}</span>
            <span className="home-notification-banner-counts">
              <span>{live ? counts.overdue : "—"} Overdue</span>
              <span>{live ? banner.dueSoon : "—"} Due within 7 days</span>
              <span>{live ? counts.upcoming : "—"} Upcoming</span>
              <span>{live ? counts.signoff : "—"} Sign-offs</span>
              <span>{live ? counts.escalation : "—"} Escalation due</span>
              {approvalEligible&&<span>{approvalError?"—":approvalNotices.length} BMP approvals</span>}
            </span>
            <span className="home-notification-banner-action">
              {notificationsOpen ? "Hide notifications" : "Show notifications"}
              <ChevronDown size={17} className={notificationsOpen ? "home-notification-chevron-up" : ""} aria-hidden="true" />
            </span>
          </button>
          <div
            id="home-notification-details"
            className={`home-notification-expander${notificationsOpen ? " is-open" : ""}`}
            inert={!notificationsOpen}
          >
            <div className="home-notification-expander-inner">
              <div className="home-notification-frame">
                {error && <p className="home-live-error" role="alert">{error}</p>}
                {success && <p className="home-live-success" role="status">{success}</p>}
                {live?.issues.map((issue,i)=><p className="home-live-error" key={i}>{issue.flock_code}: {issue.message}</p>)}
                {selected && <section id="home-live-signoff" className="home-live-signoff" aria-label={reviewMode==="extend"?"Approve deadline extension":reviewMode==="exempt"?"Approve exemption":reviewMode==="reopen"?"Return to outstanding":"Activity sign-off"}>
                  <h3>{selected.title}</h3><p>{selected.farm_name} / {selected.shed_name} · {selected.flock_code} · BMP v{selected.version}</p><p>{selected.instructions}</p><p>Scheduled: {auDate(selected.start_date)}{selected.start_date!==selected.due_date?` – ${auDate(selected.due_date)}`:""}</p>
                  {signError && <p className="home-live-error" role="alert">{signError}</p>}
                  {reviewMode==="extend" ? <>
                    <p>Approve a revised deadline for this flock only. Original BMP and completion history remain unchanged.</p>
                    <label>Revised deadline<input type="date" value={actual} min={live?.today} disabled={saving} onChange={e=>setActual(e.target.value)}/></label>
                    <label>Approval reason<textarea value={comments} maxLength={1000} rows={3} disabled={saving} onChange={e=>setComments(e.target.value)}/></label>
                    <label className="home-live-confirm"><input type="checkbox" checked={confirmed} disabled={saving} onChange={e=>setConfirmed(e.target.checked)}/> I approve this deadline extension.</label>
                    <div className="home-live-row-actions"><button type="button" disabled={saving||!live||!confirmed||!actual||actual<=selected.due_date||actual<live.today||!comments.trim()} onClick={()=>void approveExtension()}>{saving?"Saving…":"Approve extension"}</button><button type="button" disabled={saving} onClick={()=>setSelected(null)}>Cancel</button></div>
                  </> : reviewMode==="exempt" || reviewMode==="reopen" ? <>
                    <p>{reviewMode==="exempt"?"Approve a flock-specific exemption. This is not completion and the original activity remains in history.":"Confirm this historical activity remains applicable and outstanding. The original deadline will be retained and overdue/escalation rules will apply."}</p>
                    <label>Approval reason<textarea value={comments} maxLength={1000} rows={3} disabled={saving} onChange={e=>setComments(e.target.value)}/></label>
                    <label className="home-live-confirm"><input type="checkbox" checked={confirmed} disabled={saving} onChange={e=>setConfirmed(e.target.checked)}/> I approve this resolution.</label>
                    <div className="home-live-row-actions"><button type="button" disabled={saving||!confirmed||!comments.trim()} onClick={()=>void approveResolution()}>{saving?"Saving…":reviewMode==="exempt"?"Approve exemption":"Return to outstanding"}</button><button type="button" disabled={saving} onClick={()=>setSelected(null)}>Cancel</button></div>
                  </> : <>
                  {selected.display_status==="historical_unverified"&&<p>Historical activity: enter the actual completion date and supporting comments or evidence reference. Do not confirm unless completion can be verified.</p>}
                  <label>Actual completion date<input type="date" value={actual} min={selected.start_date} max={live?.today} disabled={saving} onChange={e=>setActual(e.target.value)}/></label>
                  <label>{selected.display_status==="historical_unverified"?"Supporting comments / evidence reference (required)":"Comments / actual results"}<textarea value={comments} maxLength={4000} rows={3} disabled={saving} onChange={e=>setComments(e.target.value)}/></label>
                  <label className="home-live-confirm"><input type="checkbox" checked={confirmed} disabled={saving} onChange={e=>setConfirmed(e.target.checked)}/> I confirm this activity has been completed.</label>
                  <div className="home-live-row-actions"><button type="button" disabled={saving||!live||!confirmed||!actual||actual<selected.start_date||actual>live.today||(selected.display_status==="historical_unverified"&&!comments.trim())} onClick={()=>void signOff()}>{saving?"Saving…":"Complete and sign off"}</button><button type="button" disabled={saving} onClick={()=>setSelected(null)}>Cancel</button></div>
                  </>}
                </section>}
                <div className="home-compact-register">
                  <div className="home-compact-filters" aria-label="Filter live notifications">
                    {([ {key:"all",label:"All"}, {key:"overdue",label:"Overdue"}, {key:"today",label:"Due / in progress"}, {key:"upcoming",label:"Upcoming"}, {key:"escalation",label:"Escalation due"}, {key:"history",label:"History / review"} ] as const).map(({key,label})=>(
                      <button type="button" key={key} className={`home-compact-filter home-compact-${key}`} aria-pressed={notificationFilter===key} disabled={saving} onClick={()=>{setNotificationFilter(key);setOpenActivity(null);setHistoryPage(1);}}>{label} <strong>{live?(key==="all"?totalNotifications:key==="history"?(live.historical_pending===undefined?"—":`${live.historical_pending} to review${live.historical_issues?.length?" · review required":""}`):counts[key]):"—"}</strong></button>
                    ))}
                    {(approvalEligible||notificationFilter==="approvals")&&<button type="button" className="home-compact-filter" aria-pressed={notificationFilter==="approvals"} disabled={saving} onClick={()=>{setNotificationFilter("approvals");setOpenActivity(null);setSelected(null)}}>BMP Approvals <strong>{approvalError?"—":approvalNotices.length}</strong></button>}
                    <button className="home-compact-refresh" type="button" aria-label="Refresh activities" title="Refresh activities" disabled={!companyId||saving||loading} onClick={()=>setRefresh(v=>v+1)}><RefreshCw size={15} aria-hidden="true"/></button>
                    <details className="home-compact-help"><summary aria-label="Notification information" title="Notification information"><Info size={15} aria-hidden="true"/></summary><p>Due within 7 days includes activities in progress and upcoming activities starting within the next seven days. Sign-offs are a subset of due and overdue tasks, not additional notifications. Counts may overlap. Activities refresh while this page is open. Escalation due means the configured threshold has been reached; recipient routing and external delivery are not enabled. History / review includes pre-activation unverified and resolved activities; these are excluded from active notification counts. Historical completions confirmed retrospectively are not counted in current operational completion KPIs.</p></details>
                  </div>
                  {!live && !error && <p className="home-notification-disclaimer">{loading ? "Loading authorised activities…" : "Select a company to view its activities."}</p>}
                  {viewingHistory&&live?.historical_issues?.map((issue,i)=><p key={i} className="home-live-error">{issue.flock_code}: {issue.message}</p>)}
                  {viewingHistory&&live&&live.history_total===undefined&&<p className="home-notification-disclaimer">History is not available from the current backend. Check the Sandbox API deployment.</p>}
                  {viewingHistory&&live&&live.history_total!==undefined&&<p className="home-notification-disclaimer">Historical review and audit history for active flocks only. Unverified does not mean overdue or completed. Older closed-flock history is retained in the flock register.</p>}
                  {approvalError&&<p className="home-live-error" role="alert">{approvalError}</p>}
                  {live && !matching.length && !visibleApprovals.length && !(notificationFilter==="approvals"&&approvalError) && <p className="home-live-success">{viewingHistory&&loading?"Loading activity history…":notificationFilter==="approvals"?"No outstanding BMP approvals.":"No activities in this view."}</p>}
                  {(matching.length>0||visibleApprovals.length>0) && <div className="home-compact-scroll" tabIndex={0} aria-label="Activity register">
                    <table className="home-compact-table"><thead><tr><th scope="col">Activity</th><th scope="col">Farm / shed</th><th scope="col">Due date</th><th scope="col">Status</th><th scope="col">Actions</th></tr></thead><tbody>
                    {visibleApprovals.map(item=><tr key={`approval:${item.company_id}:${item.version_id}`}><td><strong>{item.name} · V{item.version}</strong></td><td>{item.production_type} · BMP approval</td><td>—</td><td>{item.label} · {item.approved}/{item.required} approved{item.waiting.length>0&&<><br/>Awaiting {item.waiting.join(", ")}{item.waiting_since&&<><br/><small>Waiting since {new Date(item.waiting_since).toLocaleString("en-AU",{timeZone:"Australia/Sydney"})}</small></>}</>}</td><td><a className="home-compact-filter" href={`/management/flocks/review?company_id=${item.company_id}&version_id=${item.version_id}`}>{item.action}</a></td></tr>)}
                    {matching.map(item=>{
                      const kind=notificationKind(item);
                      const rowKey=`${item.company_id}:${item.kind}:${item.flock_id}:${item.id}`;
                      const Icon=item.category==="vaccination"?Syringe:item.category==="lighting"?Sun:item.category==="nutrition"?Wheat:ClipboardCheck;
                      return <CompactActivityRows key={rowKey} item={item} kind={kind} Icon={Icon} open={openActivity===rowKey} today={live?.today} saving={saving} onToggle={()=>setOpenActivity(current=>current===rowKey?null:rowKey)} onReview={review}/>;
                    })}
                    </tbody></table>
                  </div>}
                  {viewingHistory&&live&&((live.history_total??0)>(live.history_page_size??100)||historyPage>1)&&<div className="home-compact-filters"><button className="home-compact-filter" disabled={saving||loading||historyPage<=1} onClick={()=>{setHistoryPage(p=>p-1);setOpenActivity(null);}}>Previous</button><span>Page {historyPage} · {live.history_total??0} records</span><button className="home-compact-filter" disabled={saving||loading||historyPage*(live.history_page_size??100)>=(live.history_total??0)} onClick={()=>{setHistoryPage(p=>p+1);setOpenActivity(null);}}>Next</button></div>}
                </div>
              </div>
            </div>
          </div>
        </section>

        {activeFilter === "Frequently Used" && (
          <section
            className="home-module-section"
            aria-labelledby="frequently-used-heading"
          >
            <div className="home-section-heading">
              <div>
                <span>Quick access</span>
                <h2 id="frequently-used-heading">
                  Frequently used
                </h2>
              </div>
              <p>
                {filteredModules.length} module
                {filteredModules.length === 1 ? "" : "s"}
              </p>
            </div>

            <div className="home-module-grid home-module-grid-sorted">
              {filteredModules.map((module) => (
                <ModuleCardView
                  key={module.name}
                  module={module}
                  companyId={companyId}
                  requireCompany={companies.length>1}
                />
              ))}
            </div>
          </section>
        )}

        {activeFilter !== "Frequently Used" &&
          groupOrder.map((group) => {

          const groupModules = filteredModules.filter(
            (module) => module.group === group,
          );

          if (!groupModules.length) return null;

          return (
            <section
              className={`home-module-section home-group-${group
                .toLowerCase()
                .replace(/[^a-z]+/g, "-")}`}
              key={group}
              aria-labelledby={`${group}-heading`}
            >
              <div className="home-section-heading">
                <div>
                  <span>Business area</span>
                  <h2 id={`${group}-heading`}>{group}</h2>
                </div>
                <p>
                  {groupModules.length} module
                  {groupModules.length === 1 ? "" : "s"}
                </p>
              </div>

              <div className="home-module-grid home-module-grid-sorted">
                {groupModules.map((module) => (
                  <ModuleCardView
                    key={module.name}
                    module={module}
                  companyId={companyId}
                  requireCompany={companies.length>1}
                  />
                ))}
              </div>
            </section>
          );
          })}

        {!filteredModules.length && (
          <section className="home-module-empty">
            <Search size={28} aria-hidden="true" />
            <h2>No modules found</h2>
            <p>
              Try another search term or select All.
            </p>
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setActiveFilter("All");
              }}
            >
              Show all modules
            </button>
          </section>
        )}
      </section>


      <style jsx global>{`
        .home-header-actions { display:flex; align-items:center; justify-content:flex-end; gap:12px; flex-wrap:wrap; min-width:0; }
        .home-header-actions .home-module-search { flex:1 1 220px; min-width:0; width:auto; max-width:420px; }
        .home-logout-button { display:inline-flex; align-items:center; justify-content:center; gap:8px; min-height:46px; padding:0 16px; border:1px solid rgba(255,255,255,.55); border-radius:13px; background:#fff; color:#075b49; font-size:14px; font-weight:800; white-space:nowrap; cursor:pointer; }
        .home-logout-button:hover:not(:disabled) { background:#e7f7ef; }
        .home-logout-button:focus-visible { outline:3px solid #f8ce78; outline-offset:3px; }
        .home-logout-button:disabled { opacity:.75; cursor:wait; }
        .home-logout-error { flex-basis:100%; color:#fff; background:#852727; padding:8px 12px; border-radius:8px; font-size:13px; margin:0; }
        @media (max-width:900px) { .home-header-actions { justify-content:flex-start; } .home-header-actions .home-module-search { max-width:none; } }
        @media (max-width:480px) { .home-header-actions .home-module-search { flex-basis:100%; } .home-logout-button { margin-left:auto; } }
        /* In-flow notifications accordion: intentionally not a flyout or overlay. */
        .home-notifications { width: 100%; margin: 4px 0; }
        .home-notifications + .home-module-section { margin-top: 4px !important; }
        .home-notification-banner { display: flex; align-items: center; gap: 16px; width: 100%; min-height: 44px; border-radius: 12px; padding: 6px 12px; border: 2px solid #e7ac37; background: linear-gradient(105deg,#a42714,#dc3c20 55%,#b52719); color: white; box-shadow: 0 5px 17px rgba(154,46,29,.16); text-align: left; cursor: pointer; }
        .home-notification-banner-urgent { background: linear-gradient(100deg, #a10e18, #df2b26 52%, #b4111d); box-shadow: 0 3px 9px rgba(163,25,30,.14); }
        .home-notification-banner:hover { filter: brightness(1.035); }
        .home-notification-banner:focus-visible, .home-notification-stat:focus-visible, .home-notification-show-more:focus-visible { outline: 3px solid #0c947e; outline-offset: 3px; }
        .home-notification-banner-bell { display:flex; align-items:center; justify-content:center; flex:0 0 30px; width:30px; height:30px; border:1px solid #ffe6b0; border-radius:50%; color:#fff4cb; background:rgba(255,255,255,.09); }
        .home-notification-banner-title { font-weight:900; font-size: clamp(15px,1.5vw,22px); line-height:1.2; white-space:nowrap; }
        .home-notification-demo-label { font-size:10px; border-radius:5px; padding:3px 5px; background:rgba(255,255,255,.19); vertical-align:middle; letter-spacing:.06em; }
        .home-notification-banner-counts { display:flex; align-items:center; gap:0; flex-wrap:wrap; font-size:12px; font-weight:800; }
        .home-notification-banner-counts span { border-left:1px solid rgba(255,255,255,.45); padding:0 12px; }
        .home-notification-banner-action { margin-left:auto; display:flex; align-items:center; justify-content:center; gap:8px; padding:6px 10px; flex-shrink:0; border-radius:10px; background:#fff; color:#8f2020; font-size:12px; font-weight:900; white-space:nowrap; }
        /* Ease the banner and chevron separately from the expanding page flow. */
        .home-notification-banner { transition: box-shadow .26s ease, filter .26s ease, border-color .26s ease; }
        .home-notification-banner:has(+ .home-notification-expander.is-open) {
          box-shadow: 0 8px 23px rgba(163,25,30,.23);
        }
        .home-notification-banner-action svg {
          transition: transform .46s cubic-bezier(.22,1,.36,1);
        }
        .home-notification-chevron-up { transform: rotate(180deg); }

        /* Keep the panel in normal document flow. The grid row animates its actual
           content height, so all module sections below move rather than overlap. */
        .home-notification-expander {
          display: grid;
          grid-template-rows: 0fr;
          opacity: 0;
          pointer-events: none;
          transition:
            grid-template-rows .54s cubic-bezier(.22,1,.36,1),
            opacity .28s ease;
        }
        .home-notification-expander.is-open {
          grid-template-rows: 1fr;
          opacity: 1;
          pointer-events: auto;
        }
        .home-notification-expander-inner {
          min-height: 0;
          overflow: hidden;
        }
        /* Stagger the content reveal until the section has started unfolding.
           No position:absolute/fixed: this remains a true full-width block. */
        .home-notification-frame {
          margin: 4px 1px 2px;
          padding: 20px;
          border-radius: 16px;
          border: 1px solid #acd6c9;
          background: linear-gradient(120deg,#fff,#f7fbfa);
          box-shadow: 0 5px 15px rgba(3,72,58,.09);
          opacity: 0;
          transform: translate3d(0,-10px,0);
          transition:
            opacity .28s ease,
            transform .43s cubic-bezier(.22,1,.36,1);
        }
        .home-notification-expander.is-open .home-notification-frame {
          opacity: 1;
          transform: translate3d(0,0,0);
          transition-delay: .10s, .07s;
        }
        .home-notification-frame-header { display:flex; justify-content:space-between; align-items:center; gap:16px; margin-bottom:17px; }
        .home-notification-frame-heading { display:flex; align-items:center; gap:12px; }
        .home-notification-frame-icon { width:42px;height:42px;border-radius:50%;background:#fff4d7;color:#d48900;display:flex;align-items:center;justify-content:center;flex-shrink:0; }
        .home-notification-frame-heading h2 { color:#133e35;font-size:20px;line-height:1.25;margin:0;font-weight:900; }
        .home-notification-frame-heading p { font-size:12px; color:#536c70; margin:3px 0 0; }
        .home-notification-demo-heading { display:inline-block; vertical-align:middle; font-size:10px; color:#73530a;background:#fff1bd;padding:2px 5px;border-radius:4px; }
        .home-notification-frame-caption { font-size:11px;color:#6d7880;text-align:right; }
        .home-notification-frame-body { display:grid;grid-template-columns:minmax(200px, 290px) minmax(0, 1fr);gap:22px;align-items:start; }
        .home-notification-summary { display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px; }
        .home-notification-stat { position:relative;display:flex; flex-direction:column; gap:2px; min-height:75px;text-align:left; border:2px solid transparent;border-radius:10px;padding:10px 12px;cursor:pointer;transition:border-color .18s ease,transform .18s ease; }
        .home-notification-stat:hover { transform:translateY(-1px); }
        .home-notification-stat.is-selected { border-color:currentColor; }
        .home-notification-stat strong { font-size:28px;line-height:1;font-weight:900; }
        .home-notification-stat span { font-size:12px; font-weight:800; }
        .home-notification-stat svg { position:absolute;right:11px;top:11px; }
        .home-notification-stat-overdue { color:#b91c1c;background:#ffeded; }
        .home-notification-stat-today { color:#c35e09;background:#fff4e6; }
        .home-notification-stat-upcoming { color:#1367be;background:#eaf4ff; }
        .home-notification-stat-signoff { color:#6d3fbd;background:#f2ecff; }
        .home-notification-list { min-width:0; }
        .home-notification-list-heading { display:flex; justify-content:space-between;align-items:center;padding:1px 6px 7px;color:#174a3d;font-size:12px; }
        .home-notification-list-heading button {color:#08735a;background:transparent;border:0;cursor:pointer;font-weight:800;text-decoration:underline;}
        .home-notification-row { display:grid; grid-template-columns:30px minmax(130px,1fr) minmax(160px,1.25fr) minmax(80px,.53fr) 87px;align-items:center;gap:8px;min-height:40px;padding:5px 10px;border-bottom:1px solid #e0e8e7;font-size:11px;color:#283d40; }
        .home-notification-row strong {font-size:11px;font-weight:850;}
        .home-notification-row-icon {display:flex;align-items:center;justify-content:center;width:27px;height:27px;border-radius:50%;color:#147a54;background:#e1f4eb;}
        .home-notification-row-location {color:#5d6d73;}
        .home-notification-row-due {font-weight:800;}
        .home-notification-row-status {border-radius:999px;padding:5px 7px;text-align:center;font-size:10px;font-weight:850;background:#e9f1fb;color:#2555a3;}
        .home-notification-row-overdue .home-notification-row-due {color:#be2227;}
        .home-notification-row-overdue .home-notification-row-status {background:#ffe0e1;color:#ad1520;}
        .home-notification-row-today .home-notification-row-due {color:#ba600d;}
        .home-notification-row-today .home-notification-row-status {background:#fff0d9;color:#aa5305;}
        .home-notification-row-signoff .home-notification-row-due {color:#7240c1;}
        .home-notification-row-signoff .home-notification-row-status {background:#f1e8ff;color:#7240c1;}
        .home-notification-show-more {display:flex;align-items:center;justify-content:center;gap:7px;width:100%;padding:9px;border:0;background:transparent;color:#08735a;font-size:12px;font-weight:850;cursor:pointer;}
        .home-notification-banner-clear{background:linear-gradient(105deg,#084f41,#087860);border-color:#8ab9a8;box-shadow:none;}
        .home-notification-banner-warning{background:linear-gradient(105deg,#984207,#b45309 55%,#a34408);border-color:#e7ac37;box-shadow:0 5px 17px rgba(154,86,29,.16);}
        .home-notification-banner-neutral{background:linear-gradient(105deg,#43565a,#53696c);border-color:#a1b1b3;box-shadow:none;}
        .home-notification-banner-clear .home-notification-banner-action{color:#07543f;}
        .home-notification-banner-warning .home-notification-banner-action{color:#984207;}
        .home-notification-banner-neutral .home-notification-banner-action{color:#43565a;}
        .home-live-toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:10px 5px;color:#174a3d;font-size:12px;}
        .home-live-toolbar label{display:flex;align-items:center;gap:8px;font-weight:800;}
        .home-live-toolbar select,.home-live-signoff input:not([type=checkbox]),.home-live-signoff textarea{border:1px solid #bfd5cc;border-radius:8px;padding:8px 10px;background:#fff;color:#164638;font:inherit;}
        .home-live-toolbar button,.home-live-row-actions button{border:1px solid #b6d1c5;border-radius:8px;background:#07543f;color:white;padding:7px 12px;font-size:12px;font-weight:800;cursor:pointer;}
        .home-live-toolbar button:disabled,.home-live-row-actions button:disabled{opacity:.45;cursor:not-allowed;}
        .home-live-meta{display:block;font-size:10px;font-weight:400;color:#60756d;margin-top:3px;}
        .home-live-row-actions{display:flex;align-items:center;justify-content:flex-end;gap:10px;padding:5px 8px 9px;font-size:11px;}
        .home-live-row-actions a{color:#07543f;font-weight:700;text-decoration:underline;}
        .home-live-signoff{border:1px solid #bfd5cc;border-radius:12px;padding:14px;margin:6px 5px 12px;background:#fff;color:#153d33;display:grid;gap:9px;font-size:12px;}
        .home-live-signoff h3{font-size:16px;margin:0;}.home-live-signoff p{margin:0;}.home-live-signoff label{display:grid;gap:4px;font-weight:700;}.home-live-signoff .home-live-confirm{display:flex;align-items:center;gap:6px;}.home-live-signoff textarea{width:100%;resize:vertical;}
        .home-live-error,.home-live-success{margin:6px 5px;padding:10px;border-radius:8px;font-size:12px;background:#fce8e8;color:#9d2525;}.home-live-success{background:#e5f2e9;color:#16593f;}
        .home-notification-disclaimer {margin:8px 5px 0;font-size:10px;color:#6f7980;}
        @media (max-width:950px) { .home-notification-banner {flex-wrap:wrap;gap:10px;} .home-notification-banner-counts{order:3;width:100%;padding-left:40px;} .home-notification-frame-body{grid-template-columns:1fr;} .home-notification-row{grid-template-columns:28px minmax(120px,1fr) 84px;} .home-notification-row-location{grid-column:2 / 3;} .home-notification-row-due{grid-column:3;grid-row:1;} .home-notification-row-status{grid-column:3;grid-row:2;} }
        @media (max-width:600px) { .home-notifications{margin:4px 0;} .home-notification-banner{padding:6px 10px;} .home-notification-banner-bell{flex-basis:34px;width:34px;height:34px;} .home-notification-banner-title{font-size:15px;} .home-notification-banner-action{margin-left:0;padding:8px;font-size:11px;} .home-notification-banner-counts{padding-left:0;font-size:10px;} .home-notification-banner-counts span{padding:0 8px 0 0;border-left:0;} .home-notification-frame{padding:12px;} .home-notification-frame-heading h2{font-size:16px;} .home-notification-frame-caption{display:none;} .home-notification-summary{gap:7px;} .home-notification-stat{min-height:69px;} }
        @media (prefers-reduced-motion:reduce) {
          .home-notification-expander, .home-notification-frame,
          .home-notification-banner, .home-notification-banner-action svg,
          .home-notification-stat { transition: none !important; }
        }

        /* OviCore Intelligence: a distinct AI identity within the existing compact module grid. */
        .home-module-card-ai {
          position: relative;
          isolation: isolate;
          overflow: hidden;
          border: 1px solid rgba(100, 241, 213, 0.58) !important;
          background:
            radial-gradient(ellipse at 82% 45%, rgba(99, 102, 241, .36), transparent 42%),
            radial-gradient(ellipse at 27% 105%, rgba(14, 165, 233, .25), transparent 55%),
            linear-gradient(112deg, #061b2a 0%, #102b40 48%, #13204a 100%) !important;
          box-shadow: 0 10px 28px rgba(5, 28, 46, .22), inset 0 0 0 1px rgba(255,255,255,.07) !important;
          transition: transform .2s ease, border-color .2s ease, box-shadow .2s ease;
        }
        .home-module-card-ai::before {
          content: "";
          pointer-events: none;
          position: absolute;
          inset: 0;
          z-index: -1;
          background-image: radial-gradient(circle, rgba(159,255,241,.30) 1px, transparent 1.5px);
          background-size: 22px 22px;
          opacity: .35;
          mask-image: linear-gradient(90deg, transparent 15%, black 100%);
        }
        .home-module-card-ai::after {
          content: "";
          pointer-events: none;
          position: absolute;
          inset: 0;
          border-radius: inherit;
          background: linear-gradient(105deg, transparent 30%, rgba(97, 246, 226, .10) 50%, transparent 70%);
          transform: translateX(-90%);
          transition: transform .55s ease;
        }
        .home-module-card-ai:hover::after { transform: translateX(90%); }
        .home-module-card-ai:hover {
          transform: translateY(-3px);
          border-color: #6ef8e0 !important;
          box-shadow: 0 16px 36px rgba(5, 28, 46, .31), 0 0 22px rgba(45, 212, 191, .22) !important;
        }
        .home-module-card-ai .home-module-card-top,
        .home-module-card-ai .home-module-description,
        .home-module-card-ai .home-module-tags,
        .home-module-card-ai .home-module-footer { position: relative; z-index: 2; }
        .home-module-card-ai .home-module-card-top { padding-right: 86px; }
        .home-module-card-ai .home-module-icon {
          background: linear-gradient(135deg, #2dd4bf, #38bdf8) !important;
          color: #08263b !important;
          box-shadow: 0 0 0 1px rgba(255,255,255,.28), 0 0 22px rgba(45,212,191,.32);
        }
        .home-module-card-ai .home-module-heading h2 {
          color: #fff !important;
          letter-spacing: -.015em;
          text-shadow: 0 0 20px rgba(125,249,233,.25);
        }
        .home-module-card-ai .home-module-eyebrow {
          color: #80f9e5 !important;
          letter-spacing: .12em;
          font-weight: 900 !important;
        }
        .home-module-card-ai .home-module-description { color: #d0e7f2 !important; max-width: 78%; }
        .home-module-card-ai .home-module-tags span {
          background: rgba(125, 249, 233, .10) !important;
          border-color: rgba(125, 249, 233, .30) !important;
          color: #afffed !important;
        }
        .home-module-card-ai .home-module-status {
          background: rgba(125, 249, 233, .15) !important;
          color: #b7fff0 !important;
          border-color: rgba(125, 249, 233, .35) !important;
          box-shadow: 0 0 12px rgba(45,212,191,.16);
        }
        .home-module-card-ai .home-module-footer > span:first-child {
          color: #8bffeb !important;
          font-weight: 900 !important;
        }
        .home-module-card-ai .home-module-arrow {
          background: linear-gradient(135deg, #2dd4bf, #38bdf8) !important;
          color: #062337 !important;
          box-shadow: 0 0 18px rgba(45,212,191,.4) !important;
        }
        .home-ai-orbit {
          position: absolute;
          right: 42px;
          top: 50%;
          z-index: 1;
          width: 84px;
          height: 84px;
          transform: translateY(-50%);
          display: flex;
          align-items: center;
          justify-content: center;
          color: #a5fff0;
          filter: drop-shadow(0 0 13px rgba(61,240,222,.48));
          pointer-events: none;
        }
        .home-ai-orbit-ring {
          position: absolute;
          inset: 7px;
          border: 1px solid rgba(99, 236, 224, .60);
          border-radius: 50%;
          box-shadow: inset 0 0 16px rgba(45,212,191,.14), 0 0 14px rgba(45,212,191,.17);
        }
        .home-ai-orbit-ring-outer { inset: 0; border-style: dashed; opacity: .70; animation: home-ai-spin 22s linear infinite; }
        .home-ai-orbit-ring-inner { inset: 11px; border-color: rgba(151,173,255,.7); }
        .home-ai-orbit-pulse {
          position: absolute;
          width: 7px;
          height: 7px;
          top: 5px;
          right: 14px;
          border-radius: 50%;
          background: #85ffdc;
          box-shadow: 0 0 10px #85ffdc;
          animation: home-ai-pulse 2.5s ease-in-out infinite;
        }
        @keyframes home-ai-spin { to { transform: rotate(360deg); } }
        @keyframes home-ai-pulse { 50% { opacity: .45; transform: scale(.65); } }
        @media (max-width: 650px) {
          .home-ai-orbit { right: 14px; width: 62px; height: 62px; }
          .home-ai-orbit svg { width: 25px; height: 25px; }
          .home-module-card-ai .home-module-card-top { padding-right: 54px; }
          .home-module-card-ai .home-module-description { max-width: 80%; }
        }
        @media (prefers-reduced-motion: reduce) {
          .home-ai-orbit-ring-outer, .home-ai-orbit-pulse { animation: none; }
          .home-module-card-ai, .home-module-card-ai::after { transition: none; }
        }



        .home-module-card-paper-capture {
          position: relative;
          overflow: hidden;
          border: 1px solid rgba(8, 115, 90, 0.42) !important;
          background:
            radial-gradient(circle at 88% 12%, rgba(16, 185, 129, 0.15), transparent 34%),
            linear-gradient(135deg, #f7fffc 0%, #effaf6 58%, #f5fbff 100%) !important;
          box-shadow: 0 10px 26px rgba(8, 115, 90, 0.09) !important;
        }

        .home-module-card-paper-capture::before {
          content: "";
          position: absolute;
          inset: 0 auto 0 0;
          width: 5px;
          background: linear-gradient(180deg, #08735a, #10b981);
        }

        .home-module-card-paper-capture .home-module-icon {
          background: linear-gradient(135deg, #08735a, #10b981) !important;
          color: #fff !important;
          box-shadow: 0 8px 20px rgba(8, 115, 90, 0.18);
        }

        .home-module-card-paper-capture .home-module-heading h2 {
          color: #064e3b !important;
        }

        .home-module-card-paper-capture .home-module-eyebrow {
          color: #08735a !important;
          font-weight: 950 !important;
        }

        .home-module-card-paper-capture .home-module-status {
          background: #dcfce7 !important;
          color: #166534 !important;
          border-color: rgba(22, 101, 52, 0.16) !important;
        }

        .home-module-card-paper-capture:hover {
          border-color: rgba(8, 115, 90, 0.72) !important;
          transform: translateY(-2px);
          box-shadow: 0 16px 36px rgba(8, 115, 90, 0.16) !important;
        }

        .home-module-card-biosecurity {
          position: relative;
          overflow: hidden;
          border: 1px solid rgba(68, 82, 122, 0.35) !important;
          background:
            radial-gradient(circle at 86% 14%, rgba(79, 70, 229, 0.16), transparent 34%),
            radial-gradient(circle at 10% 100%, rgba(14, 165, 233, 0.10), transparent 32%),
            linear-gradient(135deg, #f8fafc 0%, #f4f6ff 54%, #eef7ff 100%) !important;
          box-shadow: 0 10px 26px rgba(37, 51, 89, 0.09) !important;
        }

        .home-module-card-biosecurity::before {
          content: "";
          position: absolute;
          inset: 0 auto 0 0;
          width: 5px;
          background: linear-gradient(180deg, #4338ca, #0ea5e9);
        }

        .home-module-card-biosecurity .home-module-icon {
          background: linear-gradient(135deg, #312e81, #4f46e5 58%, #0ea5e9) !important;
          color: #fff !important;
          box-shadow: 0 8px 20px rgba(67, 56, 202, 0.2);
        }

        .home-module-card-biosecurity .home-module-heading h2 {
          color: #1e1b4b !important;
        }

        .home-module-card-biosecurity .home-module-eyebrow {
          color: #4338ca !important;
          font-weight: 950 !important;
        }

        .home-module-card-biosecurity .home-module-status {
          background: #eef2ff !important;
          color: #3730a3 !important;
          border-color: rgba(67, 56, 202, 0.18) !important;
        }

        .home-module-card-biosecurity:hover {
          border-color: rgba(67, 56, 202, 0.62) !important;
          transform: translateY(-2px);
          box-shadow: 0 16px 38px rgba(67, 56, 202, 0.16) !important;
        }

        .home-module-card-tour {
          position: relative;
          overflow: hidden;
          border: 1px solid rgba(8, 115, 90, 0.5) !important;
          background:
            radial-gradient(circle at 88% 18%, rgba(45, 212, 191, 0.24), transparent 34%),
            linear-gradient(135deg, #dff7ef 0%, #e8f8f3 52%, #edf8fb 100%) !important;
          box-shadow:
            0 10px 28px rgba(8, 115, 90, 0.14),
            inset 0 0 0 1px rgba(255, 255, 255, 0.82) !important;
        }

        .home-module-card-tour::before {
          content: "";
          position: absolute;
          inset: 0 auto 0 0;
          width: 5px;
          background: linear-gradient(180deg, #0f8a69, #14b8a6);
        }

        .home-module-card-tour .home-module-icon {
          background: linear-gradient(135deg, #08735a, #14b8a6) !important;
          color: #fff !important;
          box-shadow: 0 7px 18px rgba(8, 115, 90, 0.22);
        }

        .home-module-card-tour .home-module-heading h2 {
          color: #064e3b !important;
          font-size: 17px !important;
        }

        .home-module-card-tour .home-module-eyebrow {
          color: #08735a !important;
          font-weight: 950 !important;
        }

        .home-module-card-tour .home-module-status {
          background: #08735a !important;
          color: #fff !important;
          border-color: #08735a !important;
          box-shadow: 0 5px 14px rgba(8, 115, 90, 0.16);
        }

        .home-module-card-tour .home-module-description {
          color: #345f54 !important;
          font-weight: 780 !important;
        }

        .home-module-card-tour .home-module-tags span {
          background: rgba(255, 255, 255, 0.76) !important;
          border-color: rgba(8, 115, 90, 0.18) !important;
          color: #08735a !important;
        }

        .home-module-card-tour .home-module-footer > span:first-child {
          display: inline-flex;
          align-items: center;
          justify-content: center;
          min-height: 29px;
          padding: 0 11px;
          border-radius: 999px;
          background: #08735a;
          color: #fff !important;
          font-weight: 950 !important;
          box-shadow: 0 6px 16px rgba(8, 115, 90, 0.18);
        }

        .home-module-card-tour .home-module-arrow {
          width: 30px !important;
          height: 30px !important;
          background: #064e3b !important;
          color: #fff !important;
          box-shadow: 0 6px 16px rgba(6, 78, 59, 0.2);
        }

        .home-module-card-tour::after {
          content: "NEW";
          position: absolute;
          right: 12px;
          bottom: 10px;
          border-radius: 999px;
          padding: 4px 7px;
          background: rgba(255, 255, 255, 0.88);
          color: #08735a;
          border: 1px solid rgba(8, 115, 90, 0.18);
          font-size: 8px;
          font-weight: 1000;
          letter-spacing: 0.1em;
        }

        .home-module-card-tour:hover {
          border-color: rgba(8, 115, 90, 0.75) !important;
          transform: translateY(-2px);
          box-shadow:
            0 16px 36px rgba(8, 115, 90, 0.2),
            inset 0 0 0 1px rgba(255, 255, 255, 0.9) !important;
        }
      
        .home-notification-frame {padding:6px 12px;}
        .home-notification-frame-header {margin-bottom:4px;}
        .home-notification-frame-icon {width:32px;height:32px;}
        .home-notification-frame-heading h2 {font-size:17px;}
        .home-live-toolbar {padding:4px 0 8px;}
        .home-compact-filters {display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:0 0 5px;}
        .home-compact-filter {border:1px solid #ccdcd6;background:white;color:#174a3d;border-radius:7px;padding:6px 10px;font-size:12px;font-weight:700;cursor:pointer;}
        .home-compact-filter strong {margin-left:5px;}
        .home-compact-filter[aria-pressed=true] {background:#07543f;color:white;border-color:#07543f;}
        .home-compact-overdue:not([aria-pressed=true]),.home-compact-escalation:not([aria-pressed=true]) {color:#ad1520;}
        .home-compact-refresh {margin-left:auto;display:inline-flex;align-items:center;justify-content:center;width:30px;height:30px;border:1px solid #ccdcd6;border-radius:7px;background:white;color:#07543f;cursor:pointer;}
        .home-compact-refresh:disabled {opacity:.45;cursor:not-allowed;}
        .home-compact-help {font-size:11px;color:#49635a;max-width:100%;}
        .home-compact-help summary {list-style:none;display:flex;align-items:center;justify-content:center;width:30px;height:30px;border:1px solid #ccdcd6;border-radius:7px;background:white;color:#07543f;}
        .home-compact-help summary::-webkit-details-marker {display:none;}
        .home-compact-help[open] {flex-basis:100%;}
        .home-compact-help[open] summary {margin-left:auto;}
        .home-compact-help[open] p {margin-left:auto;}
        .home-header-company,.home-header-company-name {display:inline-flex;align-items:center;gap:7px;min-width:0;max-width:250px;height:46px;box-sizing:border-box;white-space:nowrap;font-size:13px;font-weight:700;}
        .home-header-company {padding:0 10px;background:#fff;color:#075b49;border:1px solid rgba(255,255,255,.55);border-radius:13px;}
        .home-header-company svg,.home-header-company-name svg {flex-shrink:0;}
        .home-header-company select {min-width:0;max-width:200px;appearance:auto;border:0;background:transparent;color:inherit;font:inherit;cursor:pointer;text-overflow:ellipsis;}
        .home-header-company-name {color:#fff;}
        .home-header-company-name span {overflow:hidden;text-overflow:ellipsis;}
        .home-header-company:focus-within {outline:2px solid #f8ce78;outline-offset:2px;}
        @media(max-width:480px){.home-header-company,.home-header-company-name{max-width:100%;}.home-header-company select{max-width:calc(100vw - 100px);}}
        .home-compact-help summary,.home-compact-history summary {cursor:pointer;text-decoration:underline;}
        .home-compact-help p {max-width:540px;margin:5px 0;line-height:1.4;}
        .home-compact-scroll {max-height:320px;overflow:auto;border:1px solid #dae6e1;border-radius:8px;}
        .home-compact-table {width:100%;min-width:620px;border-collapse:separate;border-spacing:0;text-align:left;font-size:12px;color:#283d40;}
        .home-compact-table th {position:sticky;top:0;z-index:1;background:#edf5f1;color:#174a3d;font-weight:800;padding:7px 10px;white-space:nowrap;}
        .home-compact-table td {padding:6px 10px;border-bottom:1px solid #e0e8e7;vertical-align:middle;}
        .home-compact-table th:last-child,.home-compact-table td:last-child:not([colspan]) {text-align:right;}
        .home-compact-title {display:flex;gap:8px;align-items:center;}
        .home-compact-title svg {color:#147a54;flex-shrink:0;}
        .home-compact-date {white-space:nowrap;font-weight:700;}
        .home-compact-row-overdue .home-compact-date {color:#b91c1c;}
        .home-compact-status {white-space:nowrap;border-radius:999px;padding:3px 8px;font-size:11px;font-weight:700;background:#eaf4ff;color:#2555a3;}
        .home-compact-status-overdue {background:#ffe0e1;color:#ad1520;}
        .home-compact-status-today {background:#fff0d9;color:#aa5305;}
        .home-compact-action {display:inline-flex;align-items:center;gap:5px;border:1px solid #b6d1c5;background:white;color:#07543f;border-radius:6px;padding:5px 9px;font:inherit;font-weight:700;cursor:pointer;white-space:nowrap;}
        .home-compact-selector {display:inline-block;width:112px;max-width:100%;min-height:30px;appearance:auto;padding:5px 8px;}
        .home-compact-selector:focus-visible {outline:2px solid #147a54;outline-offset:2px;}
        .home-compact-detail {background:#f0f7f3;}
        .home-compact-action-panel {display:grid;gap:6px;padding:4px 0;}
        .home-compact-actions {display:flex;align-items:center;gap:8px;flex-wrap:wrap;}
        .home-compact-actions button {border:1px solid #b6d1c5;border-radius:6px;background:#07543f;color:white;padding:6px 10px;font:inherit;font-weight:700;cursor:pointer;}
        .home-compact-actions button:disabled {opacity:.5;cursor:not-allowed;}
        .home-compact-actions a {color:#07543f;text-decoration:underline;font-weight:700;}
        .home-compact-meta,.home-compact-history {font-size:11px;color:#49635a;overflow-wrap:anywhere;}
        .home-compact-history p {margin:4px 0;}
        @media(max-width:600px){.home-notification-frame{padding:6px;}.home-compact-help{margin-left:0;}.home-compact-scroll{max-height:300px;}}
`}</style>
    </main>
  );
}

