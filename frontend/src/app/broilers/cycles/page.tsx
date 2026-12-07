"use client";

import OviCoreFlockForm, { OviCoreFlockProfile } from "@/components/flocks/OviCoreFlockForm";
import LayerBMPAssignment from "@/components/ovicore/LayerBMPAssignment";
import OviCoreMasterPage from "@/components/ovicore/OviCoreMasterPage";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AgGridReact } from "ag-grid-react";
import {
  AllCommunityModule,
  ModuleRegistry,
  type ColDef,
  type GridReadyEvent,
  type ICellRendererParams,
  type ValueFormatterParams,
} from "ag-grid-community";

ModuleRegistry.registerModules([AllCommunityModule]);

import "ag-grid-community/styles/ag-grid.css";
import "ag-grid-community/styles/ag-theme-quartz.css";

type BroilerCycleRow = {
  id: number;
  companyId?: number;
  farmId?: number;
  shedId?: number;

  farmName: string;
  shedName: string;
  cycleCode: string;

  placementDate: string | null;
  processingDate: string | null;

  plannedBirds: number | null;
  requiredChicks: number | null;
  targetDensityKgM2: number | null;
  targetLwKg: number | null;
  plannedKgM2: number | null;
  chickAllowancePct: number | null;
  floorAreaM2: number | null;
  calculatedCapacity: number | null;
  growoutDays: number | null;

  reviewFlag: string;
  status: string;
  notes: string | null;
  lastSavedAt: string | null;
  lastSavedBy: string | null;
};


const API_BASE = "";

async function authenticatedFetch(
  input: RequestInfo | URL,
  init: RequestInit = {},
) {
  const response = await fetch(input, {
    ...init,
    credentials: "include",
  });

  if (response.status === 401) {
    const nextPath =
      `${window.location.pathname}${window.location.search}`;

    window.location.href =
      `/login?next=${encodeURIComponent(nextPath)}`;

    throw new Error("Your login session has expired.");
  }

  return response;
}

function getActiveCompanyId() {
  if (typeof window === "undefined") return null;

  const searchParams = new URLSearchParams(window.location.search);
  const companyFromUrl = Number(searchParams.get("company_id"));

  if (Number.isInteger(companyFromUrl) && companyFromUrl > 0) {
    return companyFromUrl;
  }

  const rememberedCompany = Number(
    window.localStorage.getItem("ovicore_selected_company_id"),
  );

  return Number.isInteger(rememberedCompany) && rememberedCompany > 0
    ? rememberedCompany
    : null;
}

function isoToDisplayDate(value: string | null | undefined) {
  if (!value) return "";

  if (/^\d{2}-\d{2}-\d{4}$/.test(value)) return value;

  const match = value.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return value;

  return `${match[3]}-${match[2]}-${match[1]}`;
}

function displayDateToIso(value: string | null | undefined) {
  if (!value) return null;

  const clean = String(value).trim();

  const ddmmyyyy = clean.match(/^(\d{2})-(\d{2})-(\d{4})$/);
  if (ddmmyyyy) return `${ddmmyyyy[3]}-${ddmmyyyy[2]}-${ddmmyyyy[1]}`;

  const slashDate = clean.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
  if (slashDate) return `${slashDate[3]}-${slashDate[2]}-${slashDate[1]}`;

  const iso = clean.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (iso) return clean;

  return clean;
}

function isoToDisplayDateTime(value: string | null | undefined) {
  if (!value) return "";

  const clean = String(value).trim();

  const match = clean.match(/^(\d{4})-(\d{2})-(\d{2})T? ?(\d{2})?:?(\d{2})?/);
  if (!match) return clean;

  const yyyy = match[1];
  const mm = match[2];
  const dd = match[3];
  const hh = match[4] ?? "";
  const min = match[5] ?? "";

  if (hh && min) return `${dd}-${mm}-${yyyy} ${hh}:${min}`;

  return `${dd}-${mm}-${yyyy}`;
}

function numberFormatter(params: ValueFormatterParams) {
  if (params.value === null || params.value === undefined || params.value === "") return "";
  const value = Number(params.value);
  if (Number.isNaN(value)) return params.value;
  return value.toLocaleString();
}

function decimalFormatter(params: ValueFormatterParams) {
  if (params.value === null || params.value === undefined || params.value === "") return "";
  const value = Number(params.value);
  if (Number.isNaN(value)) return params.value;
  return value.toFixed(2);
}

function StatusPill(params: ICellRendererParams) {
  const value = String(params.value ?? "Draft");
  const normalised = value.toLowerCase();

  let className = "status-pill status-draft";

  if (normalised.includes("saved") || normalised.includes("planned")) {
    className = "status-pill status-ready";
  }

  if (normalised.includes("placed") || normalised.includes("growing")) {
    className = "status-pill status-ready";
  }

  if (normalised.includes("review")) {
    className = "status-pill status-review";
  }

  if (normalised.includes("closed") || normalised.includes("processed")) {
    className = "status-pill status-ready";
  }

  return <span className={className}>{value}</span>;
}

function ReviewPill(params: ICellRendererParams) {
  const value = String(params.value ?? "");
  const normalised = value.toLowerCase();

  let className = "review-pill review-ready";

  if (normalised.includes("review")) className = "review-pill review-warning";
  if (normalised.includes("missing")) className = "review-pill review-missing";

  return <span className={className}>{value || "Ready"}</span>;
}

export default function BroilerCycleRegisterPage() {
  const gridRef = useRef<AgGridReact<BroilerCycleRow>>(null);

  const [activeCompanyId, setActiveCompanyId] = useState<number | null>(null);
  const [rows, setRows] = useState<BroilerCycleRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [searchText, setSearchText] = useState("");
  const [gridHeight, setGridHeight] = useState(360);
  const resizeStart = useRef<{ y: number; height: number } | null>(null);
  const heightKey = "ovicore_broiler_cycles_grid_height";

  useEffect(() => {
    try {
      const saved = Number(window.localStorage.getItem(heightKey));
      if (saved >= 180 && saved <= 1000) setGridHeight(saved);
    } catch { /* storage may be unavailable */ }
  }, []);

  const resizeGrid = (height: number) => {
    const next = Math.min(1000, Math.max(180, Math.round(height)));
    setGridHeight(next);
    try { window.localStorage.setItem(heightKey, String(next)); } catch { /* optional preference */ }
  };
  const [newFlockOpen,setNewFlockOpen] = useState(false);
  const [profilePlanId,setProfilePlanId] = useState<number|null>(null);
  const [bmpTarget,setBmpTarget] = useState<{companyId:number;id:number;code:string}|null>(null);
  const [selectedCycleId, setSelectedCycleId] = useState<number | null>(null);

  const dirtyRowIds = useRef<Set<number>>(new Set());

  const fetchRows = useCallback(async () => {
    if (!activeCompanyId) {
      setRows([]);
      setLoading(false);
      alert("Select a working company before loading Broiler Cycles.");
      return;
    }

    setLoading(true);
    setSelectedCycleId(null);
    gridRef.current?.api?.deselectAll();

    try {
      const response = await authenticatedFetch(
        `${API_BASE}/api/broilers/demand-plans?company_id=${activeCompanyId}`,
        {
          cache: "no-store",
        },
      );

      if (!response.ok) {
        const errorText = await response.text();
        throw new Error(
          `Could not load cycles. ${response.status}: ${errorText}`,
        );
      }

      const data = await response.json();

      const mappedRows: BroilerCycleRow[] = data.map((row: any) => ({
        id: row.id,
        companyId: row.company_id,
        farmId: row.farm_id,
        shedId: row.shed_id,

        farmName: row.farm_name,
        shedName: row.shed_name,
        cycleCode: row.cycle_code,

        placementDate: isoToDisplayDate(row.placement_date),
        processingDate: isoToDisplayDate(row.processing_date),

        plannedBirds: row.planned_birds,
        requiredChicks: row.required_chicks,
        targetDensityKgM2: row.target_density_kg_m2,
        targetLwKg: row.target_lw_kg,
        plannedKgM2: row.planned_kg_m2,
        chickAllowancePct: row.chick_allowance_pct ?? null,
        floorAreaM2: row.floor_area_m2 ?? null,
        calculatedCapacity: row.calculated_capacity_birds ?? null,
        growoutDays: row.growout_days,

        reviewFlag: row.review_flag,
        status: row.status,
        notes: row.notes,
        lastSavedAt: isoToDisplayDateTime(row.last_saved_at),
        lastSavedBy: row.last_saved_by,
      }));

      setRows(mappedRows.sort((a, b) => a.id - b.id));
      dirtyRowIds.current.clear();
    } catch (error) {
      console.error(error);
      alert(
        error instanceof Error
          ? error.message
          : "Could not load broiler cycles.",
      );
    } finally {
      setLoading(false);
    }
  }, [activeCompanyId]);
  useEffect(() => {
    setActiveCompanyId(getActiveCompanyId());
  }, []);

  useEffect(() => {
    if (activeCompanyId) {
      window.localStorage.setItem(
        "ovicore_selected_company_id",
        String(activeCompanyId),
      );

      void fetchRows();
    }
  }, [activeCompanyId, fetchRows]);

  const defaultColDef = useMemo<ColDef<BroilerCycleRow>>(
    () => ({
      resizable: true,
      sortable: true,
      filter: true,
      minWidth: 120,
      cellClass: "center-cell",
      headerClass: "center-header",
    }),
    []
  );

  const columnDefs = useMemo<ColDef<BroilerCycleRow>[]>(
    () => [
      {
        field: "farmName",
        headerName: "Farm",
        pinned: "left",
        minWidth: 180,
        editable: false,
        cellClass: "identity-cell",
      },
      {
        field: "shedName",
        headerName: "Shed",
        pinned: "left",
        minWidth: 125,
        editable: false,
        cellClass: "identity-cell",
      },
      {
        field: "cycleCode",
        headerName: "Cycle Code",
        pinned: "left",
        minWidth: 160,
        editable: true,
        cellClass: "editable-cell",
      },
      {
        field: "placementDate",
        headerName: "Placement Date",
        minWidth: 155,
        editable: true,
        cellClass: "editable-cell",
      },
      {
        field: "processingDate",
        headerName: "Processing Date",
        minWidth: 160,
        editable: false,
        cellClass: "calculated-cell",
      },
      {
        field: "plannedBirds",
        headerName: "Planned Birds",
        minWidth: 155,
        valueFormatter: numberFormatter,
        editable: true,
        cellClass: "editable-cell",
      },
      {
        field: "requiredChicks",
        headerName: "Required Chicks",
        minWidth: 165,
        valueFormatter: numberFormatter,
        editable: false,
        cellClass: "calculated-cell",
      },
      {
        field: "targetDensityKgM2",
        headerName: "Target kg/m²",
        minWidth: 145,
        valueFormatter: decimalFormatter,
        editable: true,
        cellClass: "editable-cell",
      },
      {
        field: "targetLwKg",
        headerName: "Target LW kg",
        minWidth: 145,
        valueFormatter: decimalFormatter,
        editable: true,
        cellClass: "editable-cell",
      },
      {
        field: "plannedKgM2",
        headerName: "Planned kg/m²",
        minWidth: 155,
        valueFormatter: decimalFormatter,
        editable: false,
        cellClass: "calculated-cell",
      },
      {
        field: "growoutDays",
        headerName: "Growout Days",
        minWidth: 145,
        valueFormatter: numberFormatter,
        editable: true,
        cellClass: "editable-cell",
      },
      {
        field: "status",
        headerName: "Cycle Status",
        minWidth: 155,
        editable: true,
        cellEditor: "agSelectCellEditor",
        cellEditorParams: {
          values: ["Draft", "Planned", "Placed", "Growing", "Processed", "Closed"],
        },
        cellRenderer: StatusPill,
        cellClass: "editable-cell",
      },
      {
        field: "reviewFlag",
        headerName: "Review Flag",
        minWidth: 210,
        editable: false,
        cellRenderer: ReviewPill,
        cellClass: "center-cell",
      },
      {
        field: "notes",
        headerName: "Notes",
        minWidth: 300,
        flex: 1,
        editable: true,
        cellClass: "editable-cell notes-cell",
      },
      {
        field: "lastSavedAt",
        headerName: "Last Saved",
        minWidth: 180,
        editable: false,
        cellClass: "calculated-cell",
      },
      {
        field: "lastSavedBy",
        headerName: "Saved By",
        minWidth: 140,
        editable: false,
        cellClass: "calculated-cell",
      },
    ],
    []
  );

  const onGridReady = useCallback((params: GridReadyEvent) => {
    setTimeout(() => {
      params.api.sizeColumnsToFit();

      const allColumnIds: string[] = [];
      params.api.getColumns()?.forEach((column) => allColumnIds.push(column.getId()));
      params.api.autoSizeColumns(allColumnIds, false);
    }, 100);
  }, []);

  const saveDirtyRows = useCallback(async () => {
    const api = gridRef.current?.api;
    if (!api) return;

    api.stopEditing();

    const dirtyIds = Array.from(dirtyRowIds.current);

    if (dirtyIds.length === 0) {
      alert("No changes to save.");
      return;
    }

    const rowMap = new Map<number, BroilerCycleRow>();

    api.forEachNode((node) => {
      if (node.data) rowMap.set(node.data.id, node.data);
    });

    setSaving(true);

    try {
      for (const id of dirtyIds) {
        const row = rowMap.get(id);
        if (!row) continue;

        if (!row.cycleCode || row.cycleCode.trim() === "") {
          alert("Cycle code is required.");
          setSaving(false);
          return;
        }

        const response = await authenticatedFetch(`${API_BASE}/api/broilers/demand-plans/${id}`, {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            cycle_code: row.cycleCode,
            placement_date: displayDateToIso(row.placementDate),
            planned_birds:
              row.plannedBirds === null || row.plannedBirds === undefined
                ? null
                : Number(row.plannedBirds),
            target_density_kg_m2:
              row.targetDensityKgM2 === null || row.targetDensityKgM2 === undefined
                ? null
                : Number(row.targetDensityKgM2),
            target_lw_kg:
              row.targetLwKg === null || row.targetLwKg === undefined
                ? null
                : Number(row.targetLwKg),
            growout_days:
              row.growoutDays === null || row.growoutDays === undefined
                ? null
                : Number(row.growoutDays),
            notes: row.notes ?? "",
            status: row.status,
            last_saved_by: "JJ",
          }),
        });

        if (!response.ok) {
          const errorText = await response.text();
          throw new Error(`Could not save ${row.cycleCode}. ${response.status}: ${errorText}`);
        }
      }

      dirtyRowIds.current.clear();
      await fetchRows();
      alert("Cycles saved.");
    } catch (error) {
      console.error(error);
      alert("Could not save broiler cycles.");
    } finally {
      setSaving(false);
    }
  }, [fetchRows]);

  const deleteSelectedCycle = useCallback(async () => {
    const api = gridRef.current?.api;
    if (!api) return;

    const selectedRows = api.getSelectedRows();

    if (selectedRows.length === 0) {
      alert("Select a cycle to delete.");
      return;
    }

    const row = selectedRows[0];

    const confirmed = window.confirm(`Delete cycle ${row.cycleCode}? This cannot be undone.`);
    if (!confirmed) return;

    setSaving(true);

    try {
      const response = await authenticatedFetch(`${API_BASE}/api/broilers/demand-plans/${row.id}`, {
        method: "DELETE",
      });

      if (!response.ok) {
        const errorText = await response.text();
        throw new Error(errorText);
      }

      await fetchRows();
    } catch (error) {
      console.error(error);
      alert("Could not delete cycle.");
    } finally {
      setSaving(false);
    }
  }, [fetchRows]);

  const kpis = useMemo(() => {
    const totalCycles = rows.length;
    const plannedCycles = rows.filter((row) =>
      ["planned", "placed", "growing", "active"].includes(String(row.status ?? "").toLowerCase())
    ).length;

    const totalPlannedBirds = rows.reduce((sum, row) => sum + Number(row.plannedBirds ?? 0), 0);

    const missingRequired = rows.filter((row) =>
      String(row.reviewFlag ?? "").toLowerCase().includes("missing")
    ).length;

    return {
      totalCycles,
      plannedCycles,
      totalPlannedBirds,
      missingRequired,
    };
  }, [rows]);

  return (
    <OviCoreMasterPage module="broilers" eyebrow="OviCore Broiler Production" title="Broiler Flock Register" description="Manage placement cycles.">
        <div className="top-actions">
            <input
              className="search-box"
              value={searchText}
              onChange={(event) => setSearchText(event.target.value)}
              placeholder="Search farm, shed, cycle or status"
            />
          </div>

        <section className="kpi-grid">
          <div className="kpi-card">
            <span>Total cycles</span>
            <strong>{kpis.totalCycles.toLocaleString()}</strong>
            <p>All broiler placement cycles</p>
          </div>

          <div className="kpi-card">
            <span>Planned / active</span>
            <strong>{kpis.plannedCycles.toLocaleString()}</strong>
            <p>Planned, placed or growing</p>
          </div>

          <div className="kpi-card">
            <span>Total planned birds</span>
            <strong>{kpis.totalPlannedBirds.toLocaleString()}</strong>
            <p>Across all cycle rows</p>
          </div>

          <div className="kpi-card">
            <span>Missing required data</span>
            <strong>{kpis.missingRequired.toLocaleString()}</strong>
            <p>Rows needing completion</p>
          </div>
        </section>

        <section className="grid-card" style={{ height: "auto", flex: "none" }}>
          <div className="grid-card-head">
            <div>
              <h3>Broiler Cycles</h3>
              <p>Manage cycle status, placement details and planning handover.</p>
            </div>

            <div className="grid-buttons">
              <button type="button" className="primary" disabled={!activeCompanyId || saving || loading} onClick={()=>{if(dirtyRowIds.current.size){alert("Save existing changes before creating a flock.");return;}setNewFlockOpen(true);}}>+ New flock</button>
              <button type="button" disabled={!activeCompanyId || loading || saving || selectedCycleId === null} onClick={()=>{const row=gridRef.current?.api.getSelectedRows()[0];if(row && row.id === selectedCycleId)setProfilePlanId(row.id);}}>Flock details</button>
              <button type="button" disabled={!activeCompanyId || loading || saving || selectedCycleId === null} onClick={()=>{if(dirtyRowIds.current.size){alert("Save existing changes before opening BMP.");return;}const row=gridRef.current?.api.getSelectedRows()[0];if(activeCompanyId && row && row.id===selectedCycleId)setBmpTarget({companyId:activeCompanyId,id:row.id,code:row.cycleCode||`Broiler #${row.id}`});}}>BMP</button>
              <button type="button" onClick={deleteSelectedCycle} disabled={saving}>
                Delete selected cycle
              </button>

              <button type="button" onClick={fetchRows} disabled={saving}>
                Reload data
              </button>

              <button type="button" className="primary" onClick={saveDirtyRows} disabled={saving}>
                {saving ? "Saving..." : "Save changes"}
              </button>
            </div>
          </div>

          <div className="formula-bar">
            <div className="formula-name">Cycle flow</div>
            <div className="formula-text">
              Select a cycle and click Flock details to review its saved profile. Supply & Demand reads the same placement records.
            </div>
          </div>

          <div className="ag-theme-quartz broiler-grid" style={{ height: gridHeight, minHeight: 180, flex: "none" }}>
            <AgGridReact<BroilerCycleRow>
              ref={gridRef}
              rowData={rows}
              columnDefs={columnDefs}
              defaultColDef={defaultColDef}
              getRowId={(params) => String(params.data.id)}
              quickFilterText={searchText}
              rowSelection="single"
              suppressRowClickSelection={false}
              animateRows
              rowHeight={38}
              headerHeight={38}
              loading={loading}
              onGridReady={onGridReady}
              onSelectionChanged={(event) => setSelectedCycleId(event.api.getSelectedRows()[0]?.id ?? null)}
              onCellValueChanged={(event) => {
                if (event.data?.id) {
                  dirtyRowIds.current.add(event.data.id);
                }
              }}
            />
          </div>
          <div
            className="cycles-resize-handle"
            role="separator"
            tabIndex={0}
            aria-label="Resize Broiler Cycles table"
            aria-orientation="horizontal"
            aria-valuemin={180}
            aria-valuemax={1000}
            aria-valuenow={gridHeight}
            title="Drag to resize table · double-click to reset"
            onPointerDown={(event) => {
              if (!event.isPrimary || event.button !== 0) return;
              event.preventDefault();
              event.currentTarget.setPointerCapture(event.pointerId);
              resizeStart.current = { y: event.clientY, height: gridHeight };
            }}
            onPointerMove={(event) => {
              if (resizeStart.current && event.currentTarget.hasPointerCapture(event.pointerId)) {
                resizeGrid(resizeStart.current.height + event.clientY - resizeStart.current.y);
              }
            }}
            onLostPointerCapture={() => { resizeStart.current = null; }}
            onDoubleClick={() => resizeGrid(360)}
            onKeyDown={(event) => {
              if (event.key === "ArrowUp" || event.key === "ArrowDown") {
                event.preventDefault();
                resizeGrid(gridHeight + (event.key === "ArrowDown" ? 24 : -24));
              } else if (event.key === "Home" || event.key === "End") {
                event.preventDefault();
                resizeGrid(event.key === "Home" ? 180 : 1000);
              }
            }}
          ><span /></div>
          <style jsx>{`
            .cycles-resize-handle {
              flex: 0 0 14px;
              display: flex;
              align-items: center;
              justify-content: center;
              cursor: ns-resize;
              touch-action: none;
              user-select: none;
              background: linear-gradient(to bottom, #f8fbf9, #eef5f1);
              border-top: 1px solid #dbe7e0;
            }
            .cycles-resize-handle span {
              width: 58px;
              height: 4px;
              border-radius: 999px;
              background: #9db8ab;
            }
            .cycles-resize-handle:hover span,
            .cycles-resize-handle:focus-visible span { background: #4d7e68; }
          `}</style>
        </section>
      {profilePlanId!==null && activeCompanyId && <OviCoreFlockProfile companyId={activeCompanyId} planId={profilePlanId} summary={(()=>{const row=rows.find(r=>r.id===profilePlanId);return row?{"Farm":row.farmName,"Shed":row.shedName,"Cycle code":row.cycleCode,"Placement date":row.placementDate,"Processing date":row.processingDate,"Planned birds":row.plannedBirds,"Required chicks":row.requiredChicks,"Target density (kg/m²)":row.targetDensityKgM2,"Target liveweight (kg)":row.targetLwKg,"Grow-out days":row.growoutDays,"Chick allowance (%)":row.chickAllowancePct,"Shed floor area (m²)":row.floorAreaM2,"Calculated capacity":row.calculatedCapacity,"Planned density (kg/m²)":row.plannedKgM2,"Status":row.status,"Notes":row.notes}:undefined})()} onClose={()=>setProfilePlanId(null)}/>}
      {bmpTarget && bmpTarget.companyId===activeCompanyId && <LayerBMPAssignment key={`${bmpTarget.companyId}:${bmpTarget.id}`} kind="broilers" companyId={bmpTarget.companyId} flockId={bmpTarget.id} flockCode={bmpTarget.code} onClose={()=>setBmpTarget(null)} onSaved={fetchRows}/>}
      {newFlockOpen && activeCompanyId && <OviCoreFlockForm companyId={activeCompanyId} onClose={()=>setNewFlockOpen(false)} onCreated={fetchRows}/> }
    </OviCoreMasterPage>
  );
}