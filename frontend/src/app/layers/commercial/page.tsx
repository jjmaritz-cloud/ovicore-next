"use client";
import {Suspense} from "react";
import {useSearchParams} from "next/navigation";
import OperationalOverview from "./OperationalOverview";
import LegacyPerformanceOverview from "./LegacyPerformanceOverview";
function View(){const query=useSearchParams();return query.get("view")==="performance"?<LegacyPerformanceOverview/>:<OperationalOverview/>;}
export default function Page(){return <Suspense fallback={null}><View/></Suspense>;}
