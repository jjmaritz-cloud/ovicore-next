import os
import base64
import json
import re
import urllib.error
import urllib.request
from .routers.auth import get_current_user
from .feed_catalog.models import declare_models
from .feed_catalog.router import make_feed_catalog_router
from .feed_catalog.energy import declare_energy_model, make_energy_router, estimate_ration_amen
from .feed_catalog.programs import declare_program_models, make_program_router
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from io import BytesIO
from fastapi import Body, Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload
from openpyxl import load_workbook
from app.routers import broiler_processing
from app.routers import app_notes
from app.routers import broiler_supply
from app.routers import hatchery
from app.routers import access
from app.routers import auth
from app.routers import standards
from app.routers import flock_purge
from app.routers import company_deletion
from app.routers import daily_data_import
from app.routers.standards import PerformanceStandard
from app import models, schemas, bmp_activities as bmp_ops
from app import grading_models
from app.routers import egg_storage
from app.routers import ai_intelligence

from .db import Base, engine, SessionLocal, get_db
# Register Feed Operations models with the existing OviCore database.
FeedMill, FeedIngredient, FeedRation = declare_models(Base)
FlockRationEnergyAssignment = declare_energy_model(Base)
FeedProgram, FlockFeedProgram = declare_program_models(Base)

from .models import (
    Company,
    BroilerFarm,
    BroilerShed,
    BroilerPlacementPlan,
    BroilerFlockProfile,
    BroilerDailyPerformance,
    BroilerPaperCapture,
)
from .schemas import (
    BroilerDemandPlanCreate,
    BroilerFlockCreationIn,
    FlockTechnicalContactIn,
    BroilerDemandPlanOut,
    BroilerDemandPlanPatch,
    BroilerFarmCreate,
    BroilerFarmPatch,
    BroilerFarmOut,
    BroilerShedCreate,
    BroilerShedPatch,
    BroilerShedOut,
    BroilerDailyPerformanceCreate,
    BroilerDailyPerformancePatch,
    BroilerDailyPerformanceOut,
    BroilerPaperCaptureSourceData,
    BroilerPaperCaptureReview,
    BroilerPaperCaptureExtractOut,
    BroilerPaperCaptureApproveIn,
    BroilerPaperCaptureApproveOut,
    LayerRearingFlockCreate,
    LayerRearingFlockPatch,
    LayerRearingFlockOut,
    LayerRearingDailyPerformanceCreate,
    LayerRearingDailyPerformancePatch,
    LayerRearingDailyPerformanceOut,
    BreederRearingFlockCreate,
    BreederRearingFlockPatch,
    BreederRearingFlockOut,
    BreederRearingTransferCreate,
    BreederProductionFlockOut,
    BreederTransferResult,
    BreederProductionDailyPerformanceCreate,
    BreederProductionDailyPerformancePatch,
    BreederProductionDailyPerformanceOut,
    CommercialLayerFlockCreate,
    CommercialLayerFlockPatch,
    CommercialLayerFlockOut,
    CommercialLayerDailyPerformanceCreate,
    CommercialLayerDailyPerformancePatch,
    CommercialLayerPerformanceOut,
    LayerRearingTransferCreate,
    LayerRearingTransferResult,
)
from .calculations import build_plan_response
from .seed import seed_demo_data

def require_feed_editor(
    current_user: models.AppUser = Depends(get_current_user),
):
    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="Feed catalogue editing permission required",
        )

    if not current_user.is_global_admin and current_user.company_id is None:
        raise HTTPException(
            status_code=403,
            detail="Your account is not assigned to a company",
        )

    return current_user

app = FastAPI(title="OviCore Broiler Module API", version="0.1.0")
app.include_router(broiler_processing.router)
app.include_router(ai_intelligence.router)
app.include_router(app_notes.router)
app.include_router(broiler_supply.router)
app.include_router(hatchery.router)
app.include_router(access.router)
app.include_router(auth.router)
app.include_router(egg_storage.router)
app.include_router(standards.router)
from app.integrations.router import router as integrations_router
app.include_router(integrations_router)
from app.routers import bmp_approval
app.include_router(bmp_approval.router)
from app.routers import bmp_workflow
app.include_router(bmp_workflow.router)
app.include_router(bmp_workflow.permissions.router)
app.include_router(daily_data_import.router)
app.include_router(flock_purge.router)
app.include_router(company_deletion.router)
from .feed_catalog.silos import make_silo_router, FeedSilo, FeedSiloShed
app.include_router(make_silo_router(get_db, get_current_user))
from .feed_catalog.shed_inventory import make_shed_feed_router, ShedFeedCapacity
app.include_router(make_shed_feed_router(get_db, get_current_user))

app.include_router(
    make_feed_catalog_router(
        get_db=get_db,
        get_current_user=get_current_user,
        models=(FeedMill, FeedIngredient, FeedRation),
        require_feed_editor=require_feed_editor,
    )
)

# Dated energy assignments are immutable snapshots of approved rations.
app.include_router(make_energy_router(
    get_db=get_db,
    get_current_user=get_current_user,
    resolve_company_id=lambda user, cid: resolve_company_id(user, cid),
    has_farm_access=access.user_has_farm_access,
    layer_models=models.CommercialLayerFlock,
    feed_models=(FeedIngredient, FeedRation),
    assignment_model=FlockRationEnergyAssignment,
))

# Immutable approved feeding programs and flock links (no automatic actual changes).
app.include_router(make_program_router(
    get_db=get_db,
    get_current_user=get_current_user,
    resolve_company_id=lambda user, cid: resolve_company_id(user, cid),
    has_farm_access=access.user_has_farm_access,
    flock_model=models.CommercialLayerFlock,
    ration_model=FeedRation,
    mill_model=FeedMill,
    program_model=FeedProgram,
    link_model=FlockFeedProgram,
))

origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
]

env_origins = os.getenv("CORS_ORIGINS")
if env_origins:
    origins.extend([origin.strip() for origin in env_origins.split(",") if origin.strip()])

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(set(origins)),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def resolve_company_id(
    current_user: models.AppUser,
    requested_company_id: int | None = None,
) -> int:
    """
    Normal company users are always restricted to their own company.

    Global Admin may optionally supply a company ID when managing
    another company.
    """

    if current_user.is_global_admin:
        if requested_company_id is None:
            raise HTTPException(
                status_code=400,
                detail="company_id is required for Global Admin access",
            )

        return requested_company_id

    if current_user.company_id is None:
        raise HTTPException(
            status_code=403,
            detail="Your account is not assigned to a company",
        )

    return current_user.company_id


def require_farm_access(
    db: Session,
    current_user: models.AppUser,
    farm_id: int,
) -> BroilerFarm:
    farm = (
        db.query(BroilerFarm)
        .filter(BroilerFarm.id == farm_id)
        .first()
    )

    if not farm:
        raise HTTPException(
            status_code=404,
            detail="Broiler farm not found",
        )

    if current_user.is_global_admin:
        return farm

    if farm.company_id != current_user.company_id:
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this company",
        )

    if current_user.is_company_admin:
        return farm

    access = (
        db.query(models.UserFarmAccess)
        .filter(
            models.UserFarmAccess.user_id == current_user.id,
            models.UserFarmAccess.farm_id == farm_id,
        )
        .first()
    )

    if not access:
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this farm",
        )

    return farm

def build_shed_response(
    shed: BroilerShed,
    farm_name: str | None = None,
) -> BroilerShedOut:
    """
    Return every current Shed model field.

    This prevents newly added setup fields from disappearing when
    the frontend reloads the Shed Register after saving.
    """
    data = {
        column.name: getattr(shed, column.name)
        for column in shed.__table__.columns
    }

    data["farm_name"] = farm_name

    return BroilerShedOut.model_validate(data)

def build_daily_performance_response(
    entry: BroilerDailyPerformance,
    cumulative_mortality_birds: int | None = None,
):
    plan = entry.placement_plan
    farm = plan.farm if plan else None
    shed = plan.shed if plan else None

    opening_birds = entry.opening_birds or 0
    mortality_birds = entry.mortality_birds or 0
    cull_birds = entry.cull_birds or 0
    closing_birds = entry.closing_birds or 0
    feed_kg = float(entry.feed_kg) if entry.feed_kg is not None else 0

    daily_mortality_pct = None
    if opening_birds > 0:
        daily_mortality_pct = (mortality_birds / opening_birds) * 100

    cumulative_mortality_pct = None
    if opening_birds > 0 and cumulative_mortality_birds is not None:
        cumulative_mortality_pct = (cumulative_mortality_birds / opening_birds) * 100

    feed_per_bird_g = None
    if closing_birds > 0 and feed_kg > 0:
        feed_per_bird_g = (feed_kg * 1000) / closing_birds

    return BroilerDailyPerformanceOut(
        id=entry.id,
        company_id=entry.company_id,
        placement_plan_id=entry.placement_plan_id,

        farm_name=farm.farm_name if farm else None,
        shed_name=shed.shed_name if shed else None,
        cycle_code=plan.cycle_code if plan else None,

        entry_date=entry.entry_date,
        age_days=entry.age_days,

        opening_birds=entry.opening_birds,

        mortality_front=entry.mortality_front or 0,
        mortality_middle=entry.mortality_middle or 0,
        mortality_back=entry.mortality_back or 0,
        mortality_other=entry.mortality_other or 0,
        mortality_birds=entry.mortality_birds or 0,

        cull_legs=entry.cull_legs or 0,
        cull_runts=entry.cull_runts or 0,
        cull_beak=entry.cull_beak or 0,
        cull_other=entry.cull_other or 0,
        cull_birds=entry.cull_birds or 0,

        closing_birds=entry.closing_birds,

        feed_kg=float(entry.feed_kg) if entry.feed_kg is not None else None,
        water_litres=float(entry.water_litres) if entry.water_litres is not None else None,
        avg_weight_kg=float(entry.avg_weight_kg) if entry.avg_weight_kg is not None else None,
        body_weight_kg=float(entry.avg_weight_kg) if entry.avg_weight_kg is not None else None,

        daily_mortality_pct=daily_mortality_pct,
        cumulative_mortality_birds=cumulative_mortality_birds,
        cumulative_mortality_pct=cumulative_mortality_pct,
        feed_per_bird_g=feed_per_bird_g,

        notes=entry.notes,
        last_saved_by=entry.last_saved_by,
        last_saved_at=entry.last_saved_at,
    )



def ensure_module_access_schema() -> None:
    """
    Add the farm classification column to existing databases.

    Base.metadata.create_all() creates the new user_module_access table,
    but it does not add columns to an existing broiler_farms table.
    """
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    if "broiler_farms" not in table_names:
        return

    farm_columns = {
        column["name"]
        for column in inspector.get_columns("broiler_farms")
    }

    if "farm_type" not in farm_columns:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "ALTER TABLE broiler_farms "
                    "ADD COLUMN farm_type VARCHAR(50) "
                    "NOT NULL DEFAULT 'broiler'"
                )
            )

    # Classify existing demonstration/master-data farms using their names.
    with engine.begin() as connection:
        connection.execute(
            text(
                """
                UPDATE broiler_farms
                SET farm_type = CASE
                    WHEN LOWER(farm_name) LIKE '%breeder rearing%'
                        THEN 'breeder_rearing'
                    WHEN LOWER(farm_name) LIKE '%breeder layer%'
                        THEN 'breeder_layers'
                    WHEN LOWER(farm_name) LIKE '%rearing%'
                        THEN 'layer_rearing'
                    WHEN LOWER(farm_name) LIKE '%layer%'
                        THEN 'commercial_layers'
                    ELSE COALESCE(NULLIF(farm_type, ''), 'broiler')
                END
                """
            )
        )



def ensure_broiler_shed_setup_schema() -> None:
    """
    Bring older broiler_sheds tables up to the current Shed setup model.

    SQLAlchemy's create_all() creates missing tables but does not add new
    columns to tables that already exist. Older Render/PostgreSQL databases
    therefore need these setup fields added explicitly before any ORM query
    loads BroilerShed.
    """
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    if "broiler_sheds" not in table_names:
        return

    existing_columns = {
        column["name"]
        for column in inspector.get_columns("broiler_sheds")
    }

    # Keep these definitions portable across PostgreSQL and SQLite.
    # shed_type mirrors the current model's required default; all other
    # expanded setup fields are nullable.
    column_sql = {
        "shed_type": "VARCHAR(80) NOT NULL DEFAULT 'Broiler'",
        "housing_system": "VARCHAR(80)",
        "capacity_birds": "INTEGER",
        "length_m": "NUMERIC(10, 2)",
        "width_m": "NUMERIC(10, 2)",
        "number_of_levels": "INTEGER",
        "number_of_sections": "INTEGER",
        "ventilation_type": "TEXT",
        "cooling_system": "TEXT",
        "heating_system": "TEXT",
        "lighting_system": "TEXT",
        "water_system": "TEXT",
        "feeder_system": "TEXT",
        "nest_type": "TEXT",
        "egg_collection_system": "TEXT",
        "manure_system": "TEXT",
        "year_commissioned": "INTEGER",
        "male_female_support": "VARCHAR(80)",
        "environmental_controller": "TEXT",
        "controller_id": "TEXT",
        "water_meter_id": "TEXT",
        "power_meter_id": "TEXT",
        "notes": "TEXT",
    }

    with engine.begin() as connection:
        for column_name, sql_type in column_sql.items():
            if column_name not in existing_columns:
                connection.execute(
                    text(
                        f"ALTER TABLE broiler_sheds "
                        f"ADD COLUMN {column_name} {sql_type}"
                    )
                )


def ensure_commercial_layer_transfer_schema() -> None:
    """
    Upgrade an existing commercial_layer_flocks table created by the
    performance-graph foundation.

    SQLAlchemy create_all() creates new tables but does not add columns to
    an existing table, so the source rearing link must be added explicitly.
    The column remains nullable for any historical/manual commercial-layer
    rows that predate the transfer workflow.
    """
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    if "commercial_layer_flocks" not in table_names:
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("commercial_layer_flocks")
    }

    with engine.begin() as connection:
        if "source_rearing_flock_id" not in columns:
            connection.execute(
                text(
                    "ALTER TABLE commercial_layer_flocks "
                    "ADD COLUMN source_rearing_flock_id INTEGER"
                )
            )

        # PostgreSQL supports a partial unique index, which protects
        # transferred flocks while still allowing older rows with NULL.
        if engine.dialect.name == "postgresql":
            connection.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS "
                    "uq_commercial_layer_source_rearing_flock "
                    "ON commercial_layer_flocks "
                    "(source_rearing_flock_id) "
                    "WHERE source_rearing_flock_id IS NOT NULL"
                )
            )
        elif engine.dialect.name == "sqlite":
            connection.execute(
                text(
                    "CREATE UNIQUE INDEX IF NOT EXISTS "
                    "uq_commercial_layer_source_rearing_flock "
                    "ON commercial_layer_flocks "
                    "(source_rearing_flock_id)"
                )
            )

def ensure_commercial_layer_operational_schema() -> None:
    """
    Add Commercial Layers flock-planning and egg-quality columns to
    existing databases.

    Base.metadata.create_all() creates new tables, but it does not add
    columns to existing tables.
    """
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    with engine.begin() as connection:
        if "commercial_layer_flocks" in table_names:
            flock_columns = {
                column["name"]
                for column in inspector.get_columns(
                    "commercial_layer_flocks"
                )
            }

            if "planned_depletion_date" not in flock_columns:
                connection.execute(
                    text(
                        "ALTER TABLE commercial_layer_flocks "
                        "ADD COLUMN planned_depletion_date DATE"
                    )
                )

        if "commercial_layer_daily_performance" in table_names:
            performance_columns = {
                column["name"]
                for column in inspector.get_columns(
                    "commercial_layer_daily_performance"
                )
            }

            column_sql = {
                "saleable_eggs": (
                    "INTEGER NOT NULL DEFAULT 0"
                ),
                "seconds": (
                    "INTEGER NOT NULL DEFAULT 0"
                ),
                "cracks": (
                    "INTEGER NOT NULL DEFAULT 0"
                ),
                "rejects": (
                    "INTEGER NOT NULL DEFAULT 0"
                ),
            }

            for column_name, sql_type in column_sql.items():
                if column_name not in performance_columns:
                    connection.execute(
                        text(
                            "ALTER TABLE "
                            "commercial_layer_daily_performance "
                            f"ADD COLUMN {column_name} {sql_type}"
                        )
                    )

def ensure_layer_transfer_schema() -> None:
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    if "layer_rearing_flocks" not in table_names:
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("layer_rearing_flocks")
    }

    column_sql = {
        "actual_transfer_date": "DATE",
        "birds_transferred": "INTEGER",
        "transfer_notes": "TEXT",
        "transferred_by": "VARCHAR(255)",
        "transferred_at": "TIMESTAMP",
    }

    with engine.begin() as connection:
        for column_name, sql_type in column_sql.items():
            if column_name not in columns:
                connection.execute(
                    text(
                        f"ALTER TABLE layer_rearing_flocks "
                        f"ADD COLUMN {column_name} {sql_type}"
                    )
                )


def ensure_breeder_transfer_schema() -> None:
    """
    Add transfer audit columns to existing breeder rearing databases.

    Base.metadata.create_all() creates the new breeder_production_flocks
    table, but does not add columns to an existing breeder_rearing_flocks
    table.
    """
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    if "breeder_rearing_flocks" not in table_names:
        return

    columns = {
        column["name"]
        for column in inspector.get_columns("breeder_rearing_flocks")
    }

    column_sql = {
        "actual_transfer_date": "DATE",
        "females_transferred": "INTEGER",
        "males_transferred": "INTEGER",
        "transfer_notes": "TEXT",
        "transferred_by": "VARCHAR(255)",
        "transferred_at": "TIMESTAMP",
    }

    with engine.begin() as connection:
        for column_name, sql_type in column_sql.items():
            if column_name not in columns:
                connection.execute(
                    text(
                        f"ALTER TABLE breeder_rearing_flocks "
                        f"ADD COLUMN {column_name} {sql_type}"
                    )
                )


def ensure_user_activity_schema() -> None:
    """Add user-usage summary columns to existing app_users tables."""
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())

    if "app_users" not in table_names:
        return

    existing_columns = {
        column["name"]
        for column in inspector.get_columns("app_users")
    }

    column_sql = {
        "last_active_at": "TIMESTAMP",
        "last_module": "VARCHAR(80)",
        "last_page": "VARCHAR(255)",
    }

    with engine.begin() as connection:
        for column_name, sql_type in column_sql.items():
            if column_name not in existing_columns:
                connection.execute(
                    text(
                        f"ALTER TABLE app_users "
                        f"ADD COLUMN {column_name} {sql_type}"
                    )
                )


def repair_shed_company_links(db: Session) -> int:
    """
    Align every shed's company_id with its parent farm.

    Older sandbox data could contain sheds created before the
    farm/company validation was enforced. This repair is safe because
    the farm is the authoritative owner of the shed.
    """
    mismatched = (
        db.query(BroilerShed)
        .join(
            BroilerFarm,
            BroilerFarm.id == BroilerShed.farm_id,
        )
        .filter(
            BroilerShed.company_id
            != BroilerFarm.company_id
        )
        .all()
    )

    repaired = 0

    for shed in mismatched:
        farm = (
            db.query(BroilerFarm)
            .filter(BroilerFarm.id == shed.farm_id)
            .first()
        )

        if not farm:
            continue

        shed.company_id = farm.company_id
        repaired += 1

    if repaired:
        db.commit()

    return repaired

@app.on_event("startup")
def startup():
    Base.metadata.create_all(bind=engine)
    ensure_module_access_schema()
    ensure_broiler_shed_setup_schema()
    ensure_commercial_layer_transfer_schema()
    ensure_commercial_layer_operational_schema()
    ensure_layer_transfer_schema()
    ensure_breeder_transfer_schema()
    ensure_user_activity_schema()

    should_seed_demo_data = (
        os.getenv("SEED_DEMO_DATA", "false").strip().lower()
        in {"1", "true", "yes", "on"}
    )

    db = SessionLocal()

    try:
        repair_shed_company_links(db)

        if should_seed_demo_data:
            seed_demo_data(db)
    finally:
        db.close()


@app.get("/api/health")
def health():
    return {"status": "ok", "module": "broilers"}

@app.get(
    "/api/broilers/demand-plans",
    response_model=list[BroilerDemandPlanOut],
)
def list_demand_plans(
    company_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(BroilerPlacementPlan)
        .options(
            joinedload(BroilerPlacementPlan.farm),
            joinedload(BroilerPlacementPlan.shed),
        )
        .filter(
            BroilerPlacementPlan.company_id
            == resolved_company_id
        )
    )

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id
                == current_user.id
            )
        )

        query = query.filter(
            BroilerPlacementPlan.farm_id.in_(
                permitted_farm_ids
            )
        )

    plans = (
        query
        .order_by(
            BroilerPlacementPlan.placement_date.asc(),
            BroilerPlacementPlan.id.asc(),
        )
        .all()
    )

    return [
        build_plan_response(plan)
        for plan in plans
    ]


@app.patch(
    "/api/broilers/demand-plans/{plan_id}",
    response_model=BroilerDemandPlanOut,
)
def update_demand_plan(
    plan_id: int,
    payload: dict = Body(...),
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = (
        db.query(BroilerPlacementPlan)
        .options(
            joinedload(BroilerPlacementPlan.farm),
            joinedload(BroilerPlacementPlan.shed),
        )
        .filter(
            BroilerPlacementPlan.id == plan_id
        )
        .first()
    )

    if not plan:
        raise HTTPException(
            status_code=404,
            detail="Broiler demand plan not found",
        )

    require_farm_access(
        db,
        current_user,
        plan.farm_id,
    )

    if (
        not current_user.is_global_admin
        and plan.company_id != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this company",
        )

    plan = bmp_lock_lifecycle(db, current_user, plan, models.BroilerPlacementPlan)
    # Validate the standard demand-plan fields while retaining farm_id and
    # shed_id, which older BroilerDemandPlanPatch schemas may ignore.
    validated_payload = BroilerDemandPlanPatch.model_validate(payload)
    data = validated_payload.model_dump(exclude_unset=True)

    requested_farm_id = payload.get("farm_id", plan.farm_id)
    requested_shed_id = payload.get("shed_id", plan.shed_id)

    try:
        requested_farm_id = int(requested_farm_id)
        requested_shed_id = int(requested_shed_id)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail="farm_id and shed_id must be valid integers",
        )

    target_farm = require_farm_access(
        db,
        current_user,
        requested_farm_id,
    )

    target_shed = (
        db.query(BroilerShed)
        .filter(
            BroilerShed.id == requested_shed_id,
            BroilerShed.active == True,
        )
        .first()
    )

    if not target_shed:
        raise HTTPException(
            status_code=404,
            detail="Broiler shed not found or inactive",
        )

    if (
        target_shed.farm_id != target_farm.id
        or target_shed.company_id != target_farm.company_id
        or target_farm.company_id != plan.company_id
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "The selected shed does not belong to the selected farm "
                "and company."
            ),
        )

    if plan.bmp_snapshot:
        if target_farm.id != plan.farm_id or target_shed.id != plan.shed_id or ("placement_date" in data and data["placement_date"] != plan.placement_date):
            raise HTTPException(409, "Assigned BMP flock location/date changes require administrator reconciliation")
        next_status = (data.get("status", plan.status) or "").strip().lower()
        if plan.bmp_activity_state and next_status in {"draft", "planned"}:
            raise HTTPException(409, "Cannot return an activated BMP flock to planning")
        if next_status in {"placed", "growing", "active", "harvesting"} and (not plan.hatch_date or plan.hatch_date > bmp_today() or not plan.placement_date or plan.placement_date > bmp_today()):
            raise HTTPException(422, "Valid hatch and placement dates are required before BMP activation")
    plan.farm_id = target_farm.id
    plan.shed_id = target_shed.id

    for field, value in data.items():
        if field not in {"farm_id", "shed_id", "company_id"}:
            setattr(plan, field, value)

    plan.last_saved_by = current_user.full_name
    plan.last_saved_at = datetime.utcnow()
    bmp_auto_sync(plan, current_user)

    db.commit()
    db.refresh(plan)

    return build_plan_response(plan)


def require_broiler_flock_creator(db: Session, user, company_id: int):
    # First pilot: only global and company administrators may schedule flocks.
    if not (user.is_global_admin or user.is_company_admin):
        raise HTTPException(status_code=403, detail="Flock creation requires administrator access")
    if not user.is_global_admin and user.company_id != company_id:
        raise HTTPException(status_code=403, detail="Company access denied")
    company = db.query(Company).filter(Company.id == company_id, Company.active == True).first()
    if not company or not company.enable_broilers:
        raise HTTPException(status_code=403, detail="Broiler production is not enabled for this company")
    return company


def broiler_creation_sheds(db: Session, company_id: int):
    return db.query(BroilerShed).join(BroilerFarm, BroilerFarm.id == BroilerShed.farm_id).filter(
        BroilerShed.company_id == company_id, BroilerFarm.company_id == company_id,
        BroilerShed.active == True, BroilerFarm.active == True,
        BroilerFarm.farm_type == "broiler", BroilerShed.shed_type == "Broiler",
    )


FLOCK_CONTACT_ROLES = ("veterinarian", "hatchery", "nutritionist", "technical_advisor", "processor")


def display_flock_contact(contact):
    return {"id": contact.id, "role": contact.role, "name": contact.name, "active": contact.active}


def validate_flock_contacts(db, company_id, profile):
    snapshots = {}
    for role in FLOCK_CONTACT_ROLES:
        contact_id = getattr(profile, f"{role}_id")
        if contact_id is None:
            continue
        contact = db.query(models.FlockTechnicalContact).filter(
            models.FlockTechnicalContact.id == contact_id,
            models.FlockTechnicalContact.company_id == company_id,
            models.FlockTechnicalContact.role == role,
            models.FlockTechnicalContact.active == True,
        ).with_for_update().first()
        if not contact:
            raise HTTPException(status_code=422, detail=f"Select an active {role} belonging to this company")
        snapshots[f"{role}_name_at_creation"] = contact.name
    return snapshots


@app.get("/api/broilers/flock-contacts")
def list_flock_contacts(company_id: int, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    company = require_broiler_flock_creator(db, current_user, company_id)
    return [display_flock_contact(c) for c in db.query(models.FlockTechnicalContact).filter(
        models.FlockTechnicalContact.company_id == company.id).order_by(models.FlockTechnicalContact.role, models.FlockTechnicalContact.name).all()]


@app.post("/api/broilers/flock-contacts", status_code=201)
def create_flock_contact(payload: FlockTechnicalContactIn, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    company = require_broiler_flock_creator(db, current_user, payload.company_id)
    contact = models.FlockTechnicalContact(company_id=company.id, role=payload.role, name=payload.name,
        active=True, created_by=current_user.full_name)
    db.add(contact)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="This contact already exists for this company and role")
    db.refresh(contact)
    return display_flock_contact(contact)


@app.patch("/api/broilers/flock-contacts/{contact_id}/active")
def set_flock_contact_active(contact_id: int, company_id: int, active: bool = Body(embed=True), current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    company = require_broiler_flock_creator(db, current_user, company_id)
    contact = db.query(models.FlockTechnicalContact).filter(models.FlockTechnicalContact.id == contact_id,
        models.FlockTechnicalContact.company_id == company.id).with_for_update().first()
    if not contact:
        raise HTTPException(status_code=404, detail="Contact not found")
    contact.active = active
    db.commit()
    db.refresh(contact)
    return display_flock_contact(contact)


BMP_MODULES = {"Broilers": "enable_broilers", "Commercial Rearing": "enable_layers",
               "Commercial Layers": "enable_layers", "Breeder Rearing": "enable_breeders",
               "Breeder Production": "enable_breeders"}


def bmp_company(db, user, company_id, production_type=None):
    if not (user.is_global_admin or user.is_company_admin) or (not user.is_global_admin and user.company_id != company_id):
        raise HTTPException(403, "Company administrator access required")
    company = db.query(Company).filter(Company.id == company_id, Company.active == True).first()
    if not company or (production_type is not None and not getattr(company, BMP_MODULES.get(production_type, "invalid"), False)):
        raise HTTPException(403, "Company or production module unavailable")
    return company


def bmp_types(company):
    return [kind for kind, flag in BMP_MODULES.items() if getattr(company, flag, False)]


def bmp_out(row, db=None, actor=None):
    result = {key: getattr(row, key) for key in ("id", "company_id", "family_key", "version", "production_type", "name", "status", "tasks", "revision", "created_by_user_id", "created_by", "created_at", "approved_by", "approved_at", "archived_by", "archived_at", "effective_date", "change_summary", "superseded_at", "superseded_by_id")}
    if db is not None:
        result["has_review"] = bmp_workflow.latest(db, row) is not None
        if actor is not None:
            result["can_edit_draft"] = bmp_workflow.can_edit_draft(db, row, actor)
            blocker = bmp_workflow.archive_blocker(db, row, actor) if row.status in ("Draft", "Approved") else None
            result["can_archive"] = row.status in ("Draft", "Approved") and blocker is None
            result["can_revise"] = row.status in ("Approved", "Archived", "Rejected") and bmp_workflow.permissions.can_create(db, actor, row)
            review = bmp_workflow.latest(db,row)
            result["has_review"] = bool(review and bmp_workflow.allowed_read(db,actor,row,review.state))
            result["history_restricted"] = bool(review and not result["has_review"])
            result["archive_blocked_reason"] = blocker[1] if blocker else None
    return result


@app.get("/api/bmp/companies")
def bmp_companies(current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    query = db.query(Company).filter(Company.active == True)
    if not current_user.is_global_admin:
        query = query.filter(Company.id == current_user.company_id)
    result=[]
    for c in query.order_by(Company.company_name).all():
        types=bmp_workflow.permissions.studio_types(db,current_user,c)
        if types:
            result.append({"id":c.id,"name":c.company_name,"types":types,"create_types":[t for t in types if bmp_workflow.permissions.rights(db,current_user,c.id,t)["create_amend"]],"path_types":[t for t in types if any(bmp_workflow.permissions.rights(db,current_user,c.id,t)[k] for k in ("create_amend","view_drafts"))]})
    return result


@app.get("/api/bmp/versions")
def bmp_versions(company_id: int, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    company = bmp_workflow.company_for(db,current_user,company_id)
    types=bmp_workflow.permissions.studio_types(db,current_user,company)
    if not types: raise HTTPException(403,"BMP Studio access required")
    return [bmp_out(row, db, current_user) for row in db.query(models.BMPVersion).filter(models.BMPVersion.company_id == company.id,
        models.BMPVersion.production_type.in_(types)).order_by(models.BMPVersion.name, models.BMPVersion.version.desc()).all() if bmp_workflow.permissions.can_view_version(db,current_user,row)]


@app.get("/api/bmp/assignment-options")
def bmp_assignment_options(company_id: int, production_type: str, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    # Existing operational assignment authority, not Studio access. Return only minimal effective released choices.
    company=bmp_company(db,current_user,company_id,production_type)
    return [{"id":r.id,"name":r.name,"version":r.version,"production_type":r.production_type,"status":r.status,"effective_date":r.effective_date} for r in db.query(models.BMPVersion).filter_by(company_id=company.id,production_type=production_type,status="Approved").order_by(models.BMPVersion.name).all() if not r.effective_date or r.effective_date<=bmp_today()]


@app.post("/api/bmp/versions", status_code=201)
def bmp_create(company_id: int, payload: schemas.BMPDraftIn, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    import uuid
    company = bmp_workflow.company_for(db,current_user,company_id,True)
    if not bmp_workflow.permissions.rights(db,current_user,company_id,payload.production_type)["create_amend"]:
        raise HTTPException(403,"BMP create/amend permission required")
    row = models.BMPVersion(company_id=company.id, family_key=str(uuid.uuid4()), version=1,
        production_type=payload.production_type, name=payload.name, tasks=[t.model_dump() for t in payload.tasks],
        status="Draft", revision=1, created_by=current_user.full_name, created_by_user_id=current_user.id,
        effective_date=payload.effective_date, change_summary=payload.change_summary)
    db.add(row); db.commit(); db.refresh(row)
    return bmp_out(row, db, current_user)


def bmp_locked(db, user, company_id, version_id):
    company = bmp_workflow.company_for(db,user,company_id,True)
    # Serialize version creation and status changes per company.
    row = db.query(models.BMPVersion).filter(models.BMPVersion.id == version_id,
        models.BMPVersion.company_id == company.id, models.BMPVersion.production_type.in_(bmp_types(company))).with_for_update().first()
    if not row or not bmp_workflow.permissions.can_view_version(db,user,row):
        raise HTTPException(404, "BMP version not found")
    if not bmp_workflow.permissions.can_create(db,user,row):
        raise HTTPException(403,"BMP create/amend permission required")
    return row


@app.put("/api/bmp/versions/{version_id}")
def bmp_update(version_id: int, company_id: int, payload: schemas.BMPDraftUpdate, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    row = bmp_locked(db, current_user, company_id, version_id)
    if row.status != "Draft" or row.revision != payload.revision:
        raise HTTPException(409, "Draft changed or locked; reload before editing")
    if not bmp_workflow.can_edit_draft(db, row, current_user):
        raise HTTPException(403, "Only the identified creator may edit this draft. Recreate legacy drafts.")
    if row.production_type != payload.production_type:
        raise HTTPException(422, "Production type cannot change within a version family")
    row.name = payload.name; row.tasks = [t.model_dump() for t in payload.tasks]; row.revision += 1
    row.effective_date = payload.effective_date; row.change_summary = payload.change_summary
    db.commit(); db.refresh(row); return bmp_out(row, db, current_user)


@app.post("/api/bmp/versions/{version_id}/{action}")
def bmp_action(version_id: int, action: str, company_id: int, revision: int, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    row = bmp_locked(db, current_user, company_id, version_id)
    if row.revision != revision:
        raise HTTPException(409, "Version changed; reload first")
    if action == "submit":
        company = bmp_workflow.company_for(db,current_user,company_id)
        bmp_workflow.submit(db, row, current_user, company)
    elif action == "approve":
        raise HTTPException(409, "Direct approval disabled; submit for mandatory review")
    elif action == "archive":
        blocker = bmp_workflow.archive_blocker(db, row, current_user)
        if blocker:
            raise HTTPException(*blocker)
        row.status = "Archived"; row.archived_by = current_user.full_name; row.archived_at = datetime.utcnow(); row.revision += 1
    elif action == "revise" and row.status in ("Approved", "Archived", "Rejected"):
        latest = db.query(models.BMPVersion).filter(models.BMPVersion.company_id == company_id,
            models.BMPVersion.family_key == row.family_key).order_by(models.BMPVersion.version.desc()).first()
        if latest.id != row.id:
            raise HTTPException(409, "Create revisions from the latest version only")
        row = models.BMPVersion(company_id=company_id, family_key=row.family_key, version=row.version+1,
            production_type=row.production_type, name=row.name, tasks=row.tasks, status="Draft", revision=1,
            created_by=current_user.full_name, created_by_user_id=current_user.id)
        db.add(row)
    else:
        raise HTTPException(409, "Invalid status transition")
    db.commit(); db.refresh(row); return bmp_out(row, db, current_user)


def bmp_today():
    # Australian sandbox default. Other installations can configure the business timezone.
    try:
        return datetime.now(ZoneInfo(os.getenv("OVICORE_BMP_TIMEZONE", "Australia/Sydney"))).date()
    except ZoneInfoNotFoundError:
        raise HTTPException(503, "BMP timezone unavailable; configure OVICORE_BMP_TIMEZONE and timezone data")


def validate_bmp_assignment(db, company_id, version_id, production_type="Broilers"):
    if version_id is None:
        return {}
    row = db.query(models.BMPVersion).filter(models.BMPVersion.id == version_id,
        models.BMPVersion.company_id == company_id, models.BMPVersion.production_type == production_type,
        models.BMPVersion.status == "Approved").with_for_update().first()
    if not row or (row.effective_date is not None and row.effective_date > bmp_today()):
        raise HTTPException(422, "Select an effective, approved BMP for this company and production type")
    return {"bmp_name_at_creation": f"{row.name} · v{row.version}", "bmp_snapshot": {
        "id": row.id, "name": row.name, "version": row.version, "production_type": row.production_type, "tasks": row.tasks,
        "effective_date": row.effective_date.isoformat() if row.effective_date else None,
        "change_summary": row.change_summary, "family_key": row.family_key}}


LAYER_BMP_TYPES = {
    "broilers": (models.BroilerPlacementPlan, "Broilers", "broiler"),
    "rearing": (models.LayerRearingFlock, "Commercial Rearing", "layer_rearing"),
    "commercial": (models.CommercialLayerFlock, "Commercial Layers", "commercial_layers"),
}


def set_layer_bmp(db, user, flock, production_type, version_id, expected_version_id, reason):
    # Caller serializes programme approval and assignment on the company row.
    previous = flock.bmp_snapshot
    previous_id = previous.get("id") if previous else None
    if previous_id != expected_version_id:
        raise HTTPException(409, "Flock BMP has changed; reload before assigning")
    if production_type == "Broilers" and (not flock.hatch_date or not flock.placement_date or flock.hatch_date > flock.placement_date):
        raise HTTPException(422, "A valid recorded hatch date and placement date are required for broiler BMP assignment")
    selected = validate_bmp_assignment(db, flock.company_id, version_id, production_type)["bmp_snapshot"]
    if previous:
        if selected["id"] == previous_id:
            raise HTTPException(409, "This version is already assigned")
        if selected["family_key"] != previous.get("family_key"):
            if flock.bmp_activity_state:
                raise HTTPException(409, "Changing programme family after activities are activated requires a separate reconciliation")
        elif selected["version"] <= previous["version"]:
            raise HTTPException(422, "Only a newer approved version of the assigned programme can replace it")
    history = list(flock.bmp_assignment_history or [])
    history.append({"previous": previous, "assigned": selected, "reason": reason,
                    "user_id": user.id, "user_name": user.full_name,
                    "assigned_at_utc": datetime.utcnow().isoformat() + "Z"})
    flock.bmp_snapshot = selected
    flock.bmp_assignment_history = history
    # Assignment and schedule generation share the same transaction. Draft flocks wait for operational status.
    bmp_auto_sync(flock, user)


def initial_layer_bmp(db, user, flock, production_type, version_id):
    if version_id is not None:
        company = bmp_company(db, user, flock.company_id, production_type)
        farm_type = {"Broilers": "broiler", "Commercial Rearing": "layer_rearing", "Commercial Layers": "commercial_layers"}[production_type]
        farm = db.query(BroilerFarm).filter(BroilerFarm.id == flock.farm_id,
            BroilerFarm.company_id == company.id, BroilerFarm.active == True,
            BroilerFarm.farm_type == farm_type).first()
        if not farm or not access.user_has_farm_access(db, user, flock.farm_id):
            raise HTTPException(403, "Access to an active farm of this production type is required")
        if (flock.status or "").strip().lower() in {"transferred", "depleted", "closed", "cancelled", "canceled", "processed", "completed"}:
            raise HTTPException(409, "Completed or cancelled flocks cannot be assigned")
        db.query(Company).filter(Company.id == company.id).with_for_update().one()
        set_layer_bmp(db, user, flock, production_type, version_id, None, "Assigned at flock creation")


def layer_bmp_target(db, user, company_id, kind, flock_id, lock=False, admin_only=True):
    if kind not in LAYER_BMP_TYPES:
        raise HTTPException(404, "Unknown flock production type")
    model, production_type, farm_type = LAYER_BMP_TYPES[kind]
    if admin_only:
        company = bmp_company(db, user, company_id, production_type)
    else:
        if not user.is_global_admin and user.company_id != company_id:
            raise HTTPException(403, "Company access required")
        company = db.query(Company).filter(Company.id == company_id, Company.active == True).first()
        if not company or not getattr(company, BMP_MODULES[production_type], False):
            raise HTTPException(403, "Company or production module unavailable")
    if lock:
        db.query(Company).filter(Company.id == company.id).with_for_update().one()
    query = db.query(model).filter(model.id == flock_id, model.company_id == company.id)
    flock = (query.with_for_update() if lock else query).first()
    if not flock:
        raise HTTPException(404, "Flock not found")
    if not access.user_has_farm_access(db, user, flock.farm_id):
        raise HTTPException(403, "Farm access required")
    farm = db.query(BroilerFarm).filter(BroilerFarm.id == flock.farm_id,
        BroilerFarm.company_id == company.id, BroilerFarm.active == True,
        BroilerFarm.farm_type == farm_type).first()
    if not farm:
        raise HTTPException(422, "Flock is not on an active farm of the selected production type")
    if kind == "broilers" and not db.query(models.BroilerShed).filter(models.BroilerShed.id == flock.shed_id, models.BroilerShed.company_id == company_id, models.BroilerShed.farm_id == flock.farm_id, models.BroilerShed.active == True, models.BroilerShed.shed_type == "Broiler").first():
        raise HTTPException(422, "Broiler shed unavailable")
    return flock, production_type


@app.get("/api/bmp/layer-flocks/{kind}/{flock_id}")
def layer_bmp_options(kind: str, flock_id: int, company_id: int,
        current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    flock, production_type = layer_bmp_target(db, current_user, company_id, kind, flock_id, admin_only=False)
    current = flock.bmp_snapshot
    if not (current_user.is_global_admin or current_user.is_company_admin):
        return {"current": current, "history": [], "options": [], "locked": True, "can_manage": False}

    today = bmp_today()
    rows = db.query(models.BMPVersion).filter(models.BMPVersion.company_id == company_id,
        models.BMPVersion.production_type == production_type, models.BMPVersion.status == "Approved").order_by(
        models.BMPVersion.name, models.BMPVersion.version.desc()).all()
    options = [bmp_out(row) for row in rows if (row.effective_date is None or row.effective_date <= today)
               and (not current or (row.family_key == current.get("family_key") and row.version > current["version"])
                    or (not flock.bmp_activity_state and row.family_key != current.get("family_key")))]
    return {"current": current, "history": flock.bmp_assignment_history or [], "options": options,
            "can_manage": True, "locked": (flock.status or "").strip().lower() in {"transferred", "depleted", "closed", "cancelled", "canceled", "processed", "completed"}}


@app.post("/api/bmp/layer-flocks/{kind}/{flock_id}")
def layer_bmp_assign(kind: str, flock_id: int, company_id: int, payload: schemas.LayerBMPAssignmentIn,
        current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    flock, production_type = layer_bmp_target(db, current_user, company_id, kind, flock_id, lock=True)
    if (flock.status or "").strip().lower() in {"transferred", "depleted", "closed", "cancelled", "canceled", "processed", "completed"}:
        raise HTTPException(409, "Completed or cancelled flocks cannot be reassigned")
    set_layer_bmp(db, current_user, flock, production_type, payload.version_id,
                  payload.expected_version_id, payload.reason)
    db.commit()
    return {"current": flock.bmp_snapshot, "history": flock.bmp_assignment_history}




def bmp_lock_lifecycle(db, user, flock, model):
    db.query(Company).filter(Company.id == flock.company_id).with_for_update().one()
    locked = db.query(model).filter(model.id == flock.id, model.company_id == flock.company_id).populate_existing().with_for_update(of=model).first()
    if not locked:
        raise HTTPException(404, "Flock not found")
    if not access.user_has_farm_access(db, user, locked.farm_id):
        raise HTTPException(403, "Farm access required")
    return locked


def bmp_operational_open(flock):
    return (flock.status or "").strip().lower() in {"placed", "growing", "transfer due", "housed", "active", "depletion due", "harvesting"}


def bmp_actor(user):
    return {"user_id": user.id, "account_name": user.full_name}


def bmp_auto_sync(flock, user):
    """Safe first activation or version reconciliation; caller holds company/flock locks."""
    if not bmp_operational_open(flock) or not flock.bmp_snapshot:
        return False
    today = bmp_today()
    if not flock.hatch_date or flock.hatch_date > today:
        return False
    if isinstance(flock, models.BroilerPlacementPlan) and (not flock.placement_date or flock.placement_date > today or flock.hatch_date > flock.placement_date):
        return False
    state = flock.bmp_activity_state or {}
    actor = {"account_name": "OviCore automatic scheduling", "triggered_by_user_id": user.id}
    timestamp = datetime.utcnow().isoformat() + "Z"
    if state.get("version_id") == flock.bmp_snapshot.get("id"):
        reconciled = bmp_ops.backfill_initial_history(state, flock.bmp_snapshot, flock.hatch_date,
            flock.bmp_assignment_history, actor, timestamp)
        if reconciled is not state:
            flock.bmp_activity_state = reconciled
            return True
        return False
    try:
        # Capture the prior initial version before replacing its activation cutoff, where identifiable.
        if state.get("version_id") and not state.get("initial_history_version_id"):
            history = flock.bmp_assignment_history or []
            prior = (history[-1].get("previous") or {}) if history else {}
            if len(history) == 2 and prior.get("id") == state.get("version_id"):
                state = bmp_ops.backfill_initial_history(state, prior, flock.hatch_date, history[:-1], actor, timestamp)
            else:
                state = {**state, "historical_review_required": True}
        try:
            flock.bmp_activity_state = bmp_ops.activate(
                flock.bmp_snapshot, flock.hatch_date, today, state,
                actor, timestamp, include_initial_history=True)
        except ValueError as exc:
            if state.get("version_id") or str(exc) != "Activity history limit exceeded; review the programme schedule":
                raise
            # Large pre-adoption history must not block a valid live schedule.
            operational = bmp_ops.activate(flock.bmp_snapshot, flock.hatch_date, today, state, actor, timestamp)
            flock.bmp_activity_state = {**operational, "historical_review_required": True}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return True


def bmp_activity_response(flock, user):
    state = flock.bmp_activity_state or {}
    today_date = bmp_today()
    today = today_date.isoformat()
    version = (flock.bmp_snapshot or {}).get("id")
    records = []
    for record in state.get("records", []):
        status = record["status"]
        if status == "pending":
            status = "overdue" if record["due_date"] < today else "due" if record["start_date"] <= today else "upcoming"
        policy = bmp_ops.resolve_policy(record, flock.bmp_snapshot,
            flock.bmp_assignment_history, flock.hatch_date)
        notification = bmp_ops.notification_state(record, policy, today_date)
        admin_open = bool(bmp_operational_open(flock) and (user.is_global_admin or user.is_company_admin))
        records.append({**record, "display_status": status, **notification,
                        "can_extend_deadline": bool(record["status"] == "pending" and admin_open),
                        "can_exempt": bool(record["status"] in ("pending", "historical_unverified") and admin_open),
                        "can_reconcile": bool(record["status"] == "historical_unverified" and admin_open),
                        "can_complete_activity": bool(bmp_operational_open(flock) and (status in ("due", "overdue") or (status == "historical_unverified" and admin_open)))})
    return {"records": records, "today": today, "activated_version_id": state.get("version_id"),
            "can_activate": False, "historical_review_required": bool(state.get("historical_review_required")),
            "can_complete": bmp_operational_open(flock), "version_changed": bool(state and state.get("version_id") != version)}


@app.get("/api/bmp/layer-activities/{kind}/{flock_id}")
def bmp_layer_activities(kind: str, flock_id: int, company_id: int,
        current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    flock, _ = layer_bmp_target(db, current_user, company_id, kind, flock_id, admin_only=False)
    return bmp_activity_response(flock, current_user)


@app.post("/api/bmp/layer-activities/{kind}/{flock_id}/sync")
def bmp_sync_layer(kind: str, flock_id: int, company_id: int,
        current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    flock, _ = layer_bmp_target(db, current_user, company_id, kind, flock_id, lock=True, admin_only=False)
    bmp_auto_sync(flock, current_user)
    db.commit()
    return bmp_activity_response(flock, current_user)


def rearing_dashboard_flock(db, flock, farm_name, shed_name, today):
    # Latest recorded values only; do not present placement numbers as current stock.
    model = models.LayerRearingDailyPerformance
    q = db.query(model).filter(model.company_id == flock.company_id,
        model.flock_id == flock.id, model.entry_date <= today)
    latest = q.order_by(model.entry_date.desc(), model.id.desc()).first()
    weight = q.filter(model.avg_weight_kg.isnot(None)).order_by(model.entry_date.desc(), model.id.desc()).first()
    bw = float(weight.avg_weight_kg) * 1000 if weight else None
    age = (weight.entry_date - flock.hatch_date).days if weight and flock.hatch_date else None
    # Use exact, unambiguous rearing breed standards only; no assumed mapping.
    target = None
    if age is not None and age >= 0 and flock.breed:
        candidates = db.query(PerformanceStandard).filter(
            PerformanceStandard.active == True, PerformanceStandard.species == "Chicken",
            PerformanceStandard.breed == flock.breed, PerformanceStandard.age_day == age,
            PerformanceStandard.phase.in_(["Rearing", "Commercial Rearing"]),
            PerformanceStandard.module.in_(["Layers", "Commercial Rearing"]),
            PerformanceStandard.standard_type == "Breed", PerformanceStandard.company_id.is_(None),
            PerformanceStandard.body_weight_g > 0).all()
        if len(candidates) == 1:
            target = candidates[0].body_weight_g
    recent = q.filter(model.entry_date >= today - timedelta(days=29)).order_by(model.entry_date.asc(), model.id.asc()).all()
    by_date = {r.entry_date: r for r in recent}
    trend = []
    for day, r in by_date.items():
        opening, closing = r.opening_birds, r.closing_birds
        trend.append({"date": day.isoformat(), "weight": float(r.avg_weight_kg)*1000 if r.avg_weight_kg is not None else None,
            "feed": round(float(r.feed_kg)*2000/(opening+closing), 2) if r.feed_kg is not None and opening is not None and closing is not None and opening+closing>0 else None,
            "mortality": round(r.mortality_birds/opening*100, 3) if opening and opening>0 and r.mortality_birds is not None else None})
    closing = latest.closing_birds if latest else None
    opening = latest.opening_birds if latest else None
    return {"id": flock.id, "farm_id": flock.farm_id, "shed_id": flock.shed_id,
        "farm_name": farm_name, "shed_name": shed_name, "flock_code": flock.flock_code,
        "breed": flock.breed, "status": flock.status,
        "bmp_name": (flock.bmp_snapshot or {}).get("name"),
        "bmp_version": (flock.bmp_snapshot or {}).get("version"),
        "age_days": (today - flock.hatch_date).days if flock.hatch_date else None,
        "birds": closing, "record_date": latest.entry_date.isoformat() if latest else None, "trend": trend,
        "bodyweight_g": bw, "weight_date": weight.entry_date.isoformat() if weight else None,
        "weight_target_g": target, "weight_variance_pct": round((bw / target - 1) * 100, 2) if bw is not None and target else None,
        "feed_g": round(float(latest.feed_kg) * 2000 / (opening + closing), 2) if latest and latest.feed_kg is not None and opening is not None and closing is not None and opening + closing > 0 else None,
        "mortality_pct": round(latest.mortality_birds / opening * 100, 3) if latest and opening and opening > 0 and latest.mortality_birds is not None else None,
        "transfer_date": flock.planned_transfer_date.isoformat() if flock.planned_transfer_date else None,
        "completed": 0, "on_time": 0, "schedule_issue": False}


def commercial_dashboard_flock(db, flock, farm_name, shed_name, today):
    model = models.CommercialLayerDailyPerformance
    q = db.query(model).filter(model.company_id == flock.company_id,
        model.flock_id == flock.id, model.entry_date <= today)
    latest = q.order_by(model.entry_date.desc(), model.id.desc()).first()
    weight = q.filter(model.bodyweight_g.isnot(None)).order_by(model.entry_date.desc(), model.id.desc()).first()
    def metrics(row):
        opening, closing = row.opening_birds, row.closing_birds
        eggs = row.total_eggs
        feed = float(row.feed_kg) if row.feed_kg is not None else None
        ew = float(row.egg_weight_g) if row.egg_weight_g is not None else None
        mass = eggs * ew / 1000 if eggs is not None and eggs > 0 and ew is not None and ew > 0 else None
        return {"date": row.entry_date.isoformat(), "weight": float(row.bodyweight_g) if row.bodyweight_g is not None else None,
            "feed": feed * 1000 / closing if feed is not None and closing and closing > 0 else None,
            "mortality": row.mortality_birds / opening * 100 if opening and opening > 0 and row.mortality_birds is not None else None,
            "production": eggs / opening * 100 if eggs is not None and opening and opening > 0 else None,
            "production_target": float(row.production_standard_pct) if row.production_standard_pct is not None else None,
            "egg_weight": ew, "fcr": feed / mass if feed is not None and mass else None,
            "water": float(row.water_litres) * 1000 / closing if row.water_litres is not None and closing and closing > 0 else None,
            "opening": opening, "closing": closing, "eggs": eggs, "feed_kg": feed, "egg_mass_kg": mass}
    recent = q.filter(model.entry_date >= today - timedelta(days=29)).order_by(model.entry_date.asc(), model.id.asc()).all()
    trend = [metrics(row) for row in recent]
    current = metrics(latest) if latest else {}
    bw = float(weight.bodyweight_g) if weight else None
    target = float(weight.bodyweight_standard_g) if weight and weight.bodyweight_standard_g is not None and weight.bodyweight_standard_g > 0 else None
    return {"id": flock.id, "farm_id": flock.farm_id, "shed_id": flock.shed_id,
        "farm_name": farm_name, "shed_name": shed_name, "flock_code": flock.flock_code, "breed": flock.breed,
        "bmp_name": (flock.bmp_snapshot or {}).get("name"), "bmp_version": (flock.bmp_snapshot or {}).get("version"),
        "age_days": (today - flock.hatch_date).days if flock.hatch_date else None,
        "birds": latest.closing_birds if latest else None, "record_date": latest.entry_date.isoformat() if latest else None,
        "bodyweight_g": bw, "weight_date": weight.entry_date.isoformat() if weight else None,
        "weight_target_g": target, "weight_variance_pct": (bw / target - 1) * 100 if bw is not None and target else None,
        "feed_g": current.get("feed"), "mortality_pct": current.get("mortality"),
        "production": current.get("production"), "production_target": current.get("production_target"),
        "egg_weight": current.get("egg_weight"), "fcr": current.get("fcr"), "water": current.get("water"),
        "transfer_date": flock.planned_depletion_date.isoformat() if flock.planned_depletion_date else None,
        "trend": trend, "completed": 0, "on_time": 0, "schedule_issue": False}


@app.post("/api/bmp/action-centre")
def bmp_action_centre(company_id: int,
        current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db), scope: str | None = None,
        history_page: int = 0):
    # Explicit tenant context, including for global administrators. Never return cross-company tasks.
    if not current_user.is_global_admin and current_user.company_id != company_id:
        raise HTTPException(403, "Company access required")
    company = db.query(Company).filter(Company.id == company_id, Company.active == True).with_for_update().first()
    if not company:
        raise HTTPException(404, "Company unavailable")
    if history_page < 0:
        raise HTTPException(422, "Invalid activity history page")
    if scope not in (None, "rearing", "commercial"):
        raise HTTPException(422, "Unsupported dashboard scope")
    if scope in ("rearing", "commercial") and not company.enable_layers:
        raise HTTPException(403, "Layer module unavailable")
    today_date = bmp_today()
    today = today_date.isoformat()
    items, history_items, historical_issues, issues, dashboard_farms, dashboard_flocks = [], [], [], [], [], []
    history_total, historical_pending = 0, 0
    for kind, (model, production_type, farm_type) in LAYER_BMP_TYPES.items():
        if scope and kind != scope:
            continue
        if not getattr(company, BMP_MODULES[production_type], False):
            continue
        farms = db.query(BroilerFarm).filter(BroilerFarm.company_id == company_id,
            BroilerFarm.active == True, BroilerFarm.farm_type == farm_type).all()
        allowed = {farm.id: farm.farm_name for farm in farms
                   if access.user_has_farm_access(db, current_user, farm.id)}
        if scope in ("rearing", "commercial"):
            dashboard_farms.extend({"id": k, "name": v} for k, v in allowed.items())
        if not allowed:
            continue
        sheds = {shed.id: shed.shed_name for shed in db.query(models.BroilerShed).filter(
            models.BroilerShed.company_id == company_id, models.BroilerShed.farm_id.in_(list(allowed))).all()}
        housing = {shed.id: shed.housing_system for shed in db.query(models.BroilerShed).filter(
            models.BroilerShed.company_id == company_id, models.BroilerShed.farm_id.in_(list(allowed))).all()} if scope == "commercial" else {}
        flocks = db.query(model).filter(model.company_id == company_id,
            model.farm_id.in_(list(allowed))).order_by(model.id).with_for_update(of=model).all()
        for flock in flocks:
            if kind == "broilers" and not db.query(models.BroilerShed).filter(models.BroilerShed.id == flock.shed_id, models.BroilerShed.company_id == company_id, models.BroilerShed.farm_id == flock.farm_id, models.BroilerShed.active == True, models.BroilerShed.shed_type == "Broiler").first():
                continue
            if not bmp_operational_open(flock):
                continue
            if scope in ("rearing", "commercial"):
                builder = rearing_dashboard_flock if kind == "rearing" else commercial_dashboard_flock
                dashboard_flocks.append(builder(db, flock, allowed[flock.farm_id],
                    sheds.get(flock.shed_id, "Shed unavailable"), today_date))
            if scope == "commercial":
                dashboard_flocks[-1]["housing_system"] = housing.get(flock.shed_id)
            if not flock.bmp_snapshot:
                continue
            try:
                bmp_auto_sync(flock, current_user)
            except HTTPException as exc:
                if exc.status_code != 422:
                    raise
                issues.append({"flock_code": flock.flock_code, "message": "Programme schedule needs administrator review"})
            state = flock.bmp_activity_state or {}
            if state.get("version_id") != flock.bmp_snapshot.get("id"):
                if not any(i["flock_code"] == flock.flock_code for i in issues):
                    issues.append({"flock_code": flock.flock_code, "message": "Valid hatch date or schedule required"})
            records = bmp_activity_response(flock, current_user)["records"]
            if scope is None and state.get("historical_review_required"):
                historical_issues.append({"flock_code": flock.flock_code, "message": "Historical reconstruction needs administrator review (activation dates, version history or record limit). No uncertain tasks were inferred."})
            if scope in ("rearing", "commercial"):
                completed = [r for r in records if r["display_status"] == "completed" and not r.get("historical_resolution")]
                dashboard_flocks[-1]["completion_history"] = [{"title": r.get("title"), "due_date": r.get("due_date"), "actual_date": r.get("actual_date"), "signed_at": r.get("signed_at"), "version": r.get("version")} for r in completed]
                dashboard_flocks[-1]["completed"] = len(completed)
                dashboard_flocks[-1]["on_time"] = sum(bool(r.get("actual_date") and r["actual_date"] <= r["due_date"]) for r in completed)
                dashboard_flocks[-1]["schedule_issue"] = state.get("version_id") != flock.bmp_snapshot.get("id") or any(i["flock_code"] == flock.flock_code for i in issues)
            for record in records:
                active = record["display_status"] in ("due", "overdue", "upcoming")
                if not active:
                    if scope is not None:
                        continue
                    history_total += 1
                    historical_pending += int(record["display_status"] == "historical_unverified")
                    if not history_page:
                        continue
                target = items if active else history_items
                target.append({**record, "company_id": company_id, "flock_id": flock.id,
                    "flock_code": flock.flock_code, "kind": kind, "production_type": production_type,
                    "farm_id": flock.farm_id, "shed_id": flock.shed_id, "farm_name": allowed[flock.farm_id], "shed_name": sheds.get(flock.shed_id, "Shed unavailable")})
    db.commit()
    items.sort(key=lambda r: (r["due_date"], r["start_date"], r["id"]))
    result = {"today": today, "items": items, "issues": issues}
    if scope is None:
        page_size = 100
        history_items.sort(key=lambda r: (r["display_status"] != "historical_unverified", r["due_date"], r["id"]))
        page = max(history_page, 1)
        result.update(history=history_items[(page-1)*page_size:page*page_size], history_total=history_total,
                      historical_pending=historical_pending, historical_issues=historical_issues,
                      history_page=history_page, history_page_size=page_size)
    if scope in ("rearing", "commercial"):
        result.update(farms=dashboard_farms, flocks=dashboard_flocks)
    return result


@app.post("/api/bmp/layer-activities/{kind}/{flock_id}/activate")
def bmp_activate_layer(kind: str, flock_id: int, company_id: int, payload: schemas.BMPActivityActivationIn,
        current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    flock, _ = layer_bmp_target(db, current_user, company_id, kind, flock_id, lock=True)
    if not bmp_operational_open(flock) or not flock.bmp_snapshot or flock.bmp_snapshot.get("id") != payload.version_id:
        raise HTTPException(409, "Active flock and current BMP version required; reload")
    bmp_auto_sync(flock, current_user)
    if (flock.bmp_activity_state or {}).get("version_id") != payload.version_id:
        raise HTTPException(422, "Valid hatch date required")
    db.commit()
    return bmp_activity_response(flock, current_user)


@app.post("/api/bmp/layer-activities/{kind}/{flock_id}/complete")
def bmp_complete_layer(kind: str, flock_id: int, company_id: int, payload: schemas.BMPActivityCompletionIn,
        current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    flock, _ = layer_bmp_target(db, current_user, company_id, kind, flock_id, lock=True, admin_only=False)
    if not bmp_operational_open(flock) or not payload.confirmed:
        raise HTTPException(409, "Active flock and explicit completion confirmation required")
    bmp_auto_sync(flock, current_user)
    record = next((r for r in (flock.bmp_activity_state or {}).get("records", []) if r["id"] == payload.activity_id), None)
    if record and record["status"] == "historical_unverified":
        if not (current_user.is_global_admin or current_user.is_company_admin):
            raise HTTPException(403, "Administrator approval required for historical completion")
        if payload.expected_status != "historical_unverified" or payload.expected_due_date is None:
            raise HTTPException(409, "Review the historical activity before confirming completion")
    if record and ((payload.expected_status is not None and record["status"] != payload.expected_status) or
                   (payload.expected_due_date is not None and record["due_date"] != payload.expected_due_date.isoformat())):
        raise HTTPException(409, "Activity changed; refresh before confirming completion")
    try:
        flock.bmp_activity_state = bmp_ops.complete(flock.bmp_activity_state, payload.activity_id,
            payload.actual_date, bmp_today(), bmp_actor(current_user), datetime.utcnow().isoformat() + "Z", payload.comments)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return bmp_activity_response(flock, current_user)


@app.post("/api/bmp/layer-activities/{kind}/{flock_id}/extend-deadline")
def bmp_extend_layer_deadline(kind: str, flock_id: int, company_id: int, payload: schemas.BMPDeadlineExtensionIn,
        current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    flock, _ = layer_bmp_target(db, current_user, company_id, kind, flock_id, lock=True, admin_only=True)
    if not bmp_operational_open(flock) or not payload.confirmed:
        raise HTTPException(409, "Active flock and explicit approval required")
    bmp_auto_sync(flock, current_user)
    try:
        flock.bmp_activity_state = bmp_ops.extend_deadline(flock.bmp_activity_state, payload.activity_id,
            payload.expected_due_date, payload.revised_due_date, bmp_today(), bmp_actor(current_user),
            datetime.utcnow().isoformat() + "Z", payload.reason)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return bmp_activity_response(flock, current_user)


@app.post("/api/bmp/layer-activities/{kind}/{flock_id}/resolve")
def bmp_resolve_layer_activity(kind: str, flock_id: int, company_id: int, payload: schemas.BMPActivityResolutionIn,
        current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    flock, _ = layer_bmp_target(db, current_user, company_id, kind, flock_id, lock=True, admin_only=True)
    if not bmp_operational_open(flock) or not payload.confirmed:
        raise HTTPException(409, "Active flock and explicit approval required")
    bmp_auto_sync(flock, current_user)
    try:
        flock.bmp_activity_state = bmp_ops.resolve_activity(flock.bmp_activity_state, payload.activity_id,
            payload.expected_status, payload.expected_due_date, payload.action, bmp_actor(current_user),
            datetime.utcnow().isoformat() + "Z", payload.reason)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    db.commit()
    return bmp_activity_response(flock, current_user)


def broiler_programme_options(db, company_id):
    # Shared published breed references are allowed; private standards remain tenant scoped.
    standards_by_key = {}
    for row in db.query(PerformanceStandard).filter(
        PerformanceStandard.module == "Broilers", PerformanceStandard.species == "Chicken",
        PerformanceStandard.active == True, PerformanceStandard.age_day.isnot(None),
        ((PerformanceStandard.company_id == None) & (PerformanceStandard.standard_type == "Breed")) |
        ((PerformanceStandard.company_id == company_id) & (PerformanceStandard.standard_type == "Company")),
    ).order_by(PerformanceStandard.age_day, PerformanceStandard.id).all():
        key = ("breed:" if row.company_id is None else "company:") + row.standard_code
        standards_by_key.setdefault(key, []).append(row)
    standards = {}
    for key, rows in standards_by_key.items():
        first = rows[0]
        # Reject ambiguous or internally inconsistent standard series.
        if len({r.age_day for r in rows}) != len(rows) or len({(r.standard_name, r.breed) for r in rows}) != 1:
            continue
        standards[key] = {"id": key, "name": first.standard_name, "breed": first.breed,
            "code": first.standard_code, "scope": "Breed" if first.company_id is None else "Company",
            "rows": [{"age_day": r.age_day, "body_weight_g": r.body_weight_g,
                      "feed_avg_g_bird_day": r.feed_avg_g_bird_day, "liveability_pct": r.liveability_pct}
                     for r in rows]}
    mills = {m.id for m in db.query(FeedMill).filter(FeedMill.company_id == company_id, FeedMill.status == "Active").all()}
    rations = {r.id: r for r in db.query(FeedRation).filter(FeedRation.company_id == company_id,
        FeedRation.status == "Approved", FeedRation.phase.in_(["Broiler Starter", "Broiler Grower", "Broiler Finisher"])).all()}
    programs = {}
    for program in db.query(FeedProgram).filter(FeedProgram.company_id == company_id,
        FeedProgram.status == "Approved").order_by(FeedProgram.name, FeedProgram.version.desc()).all():
        stages = program.stages
        if program.mill_id not in mills or not isinstance(stages, list) or not stages:
            continue
        if not all(isinstance(stage, dict) and isinstance(stage.get("ration_id"), str) and
                   stage["ration_id"] in rations and rations[stage["ration_id"]].mill_id == program.mill_id
                   for stage in stages):
            continue
        programs[program.id] = {"id": program.id, "name": program.name, "version": program.version,
            "mill_id": program.mill_id, "stages": stages}
    return standards, programs


def validate_broiler_programmes(db, company_id, profile):
    if not profile.standard_key and not profile.feeding_program_id:
        return {}
    standards, programs = broiler_programme_options(db, company_id)
    snapshots = {}
    if profile.standard_key:
        standard = standards.get(profile.standard_key)
        if not standard:
            raise HTTPException(422, "Select an available Broiler performance standard")
        if profile.breed and standard["breed"] and profile.breed.casefold() != standard["breed"].casefold():
            raise HTTPException(422, "Breed must match the selected performance standard")
        snapshots["standard_name_at_creation"] = standard["name"] + " (" + standard["code"] + ")"
        snapshots["standard_snapshot"] = standard
        if standard["breed"]:
            snapshots["breed"] = standard["breed"]
    if profile.feeding_program_id:
        program = programs.get(profile.feeding_program_id)
        if not program or not profile.feed_mill_id or program["mill_id"] != profile.feed_mill_id:
            raise HTTPException(422, "Select an approved Broiler feeding programme for the assigned mill")
        snapshots["feeding_program_name_at_creation"] = f'{program["name"]} · v{program["version"]}'
        snapshots["feeding_program_snapshot"] = program
    return snapshots


@app.get("/api/broilers/flock-programmes")
def list_broiler_flock_programmes(company_id: int, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    company = require_broiler_flock_creator(db, current_user, company_id)
    standards, programs = broiler_programme_options(db, company.id)
    return {"standards": [{k: v for k, v in item.items() if k != "rows"} for item in standards.values()],
            "feeding_programs": [{k: v for k, v in item.items() if k != "stages"} for item in programs.values()],
            "bmps": [{"id": str(r.id), "name": r.name, "version": r.version} for r in db.query(models.BMPVersion).filter(models.BMPVersion.company_id == company.id, models.BMPVersion.production_type == "Broilers", models.BMPVersion.status == "Approved").order_by(models.BMPVersion.name, models.BMPVersion.version.desc()).all()]}


@app.get("/api/broilers/flock-creation-context")
def broiler_flock_creation_context(company_id: int, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    company = require_broiler_flock_creator(db, current_user, company_id)
    return {"company_id": company.id, "company_name": company.company_name,
            "sheds": [build_shed_response(shed, shed.farm.farm_name) for shed in broiler_creation_sheds(db, company.id).all()],
            "mills": [{"id": m.id, "name": m.name} for m in db.query(FeedMill).filter(FeedMill.company_id == company.id, FeedMill.status == "Active").order_by(FeedMill.name).all()]}


class ScheduledBroilerFlockCreate(BroilerFlockCreationIn):
    company_id: int  # Explicit company is mandatory in this workflow.


@app.get("/api/broilers/flock-creation/{plan_id}/profile")
def get_broiler_flock_profile(plan_id: int, company_id: int, current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    company = require_broiler_flock_creator(db, current_user, company_id)
    plan = db.query(BroilerPlacementPlan).filter(BroilerPlacementPlan.id == plan_id, BroilerPlacementPlan.company_id == company.id).first()
    if not plan:
        raise HTTPException(status_code=404, detail="Flock not found")
    require_farm_access(db, current_user, plan.farm_id)
    profile = db.query(BroilerFlockProfile).filter(BroilerFlockProfile.placement_plan_id == plan.id, BroilerFlockProfile.company_id == company.id).first()
    return {"placement_plan_id": plan.id, "details": profile.details if profile else {}}


@app.post("/api/broilers/flock-creation", response_model=BroilerDemandPlanOut)
def create_scheduled_broiler_flock(payload: ScheduledBroilerFlockCreate,
    current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    company = require_broiler_flock_creator(db, current_user, payload.company_id)
    db.query(Company).filter(Company.id == company.id).with_for_update().one()
    if payload.profile.bmp_version_id and not payload.profile.hatch_date:
        raise HTTPException(422, "Enter the hatch date when assigning a BMP")
    # Lock the physical shed during validation and insertion (PostgreSQL).
    shed = broiler_creation_sheds(db, company.id).filter(
        BroilerShed.id == payload.shed_id, BroilerShed.farm_id == payload.farm_id
    ).with_for_update(of=BroilerShed).first()
    if not shed:
        raise HTTPException(status_code=400, detail="Choose an active Broiler farm and shed in the selected company")
    code = (payload.cycle_code or "").strip()
    if not code or len(code) > 100 or not payload.placement_date or not payload.planned_birds or payload.planned_birds <= 0:
        raise HTTPException(status_code=422, detail="Cycle code, placement date and positive planned birds are required")
    import math
    density, weight, days, allowance = payload.target_density_kg_m2, payload.target_lw_kg, payload.growout_days, payload.chick_allowance_pct
    if density is None or weight is None or days is None or allowance is None or not all(math.isfinite(v) for v in (density, weight, allowance)) or not (0 < density < 100 and 0 < weight < 20 and 1 <= days <= 365 and 0 <= allowance <= 100):
        raise HTTPException(status_code=422, detail="Enter valid planning targets and chick allowance")
    if float(shed.floor_area_m2 or 0) <= 0:
        raise HTTPException(status_code=422, detail="Configure the shed floor area first")
    if shed.capacity_birds and payload.planned_birds > shed.capacity_birds:
        raise HTTPException(status_code=422, detail="Planned birds exceed configured shed capacity")
    if db.query(BroilerPlacementPlan).filter(BroilerPlacementPlan.company_id == company.id, BroilerPlacementPlan.cycle_code == code).first():
        raise HTTPException(status_code=409, detail="This flock code already exists in the selected company")
    end = payload.placement_date + timedelta(days=days)
    for existing in db.query(BroilerPlacementPlan).filter(BroilerPlacementPlan.company_id == company.id, BroilerPlacementPlan.shed_id == shed.id).all():
        state = (existing.status or "").strip().lower()
        if state in {"closed", "processed", "completed", "cancelled", "canceled"}:
            continue
        if not existing.placement_date:
            raise HTTPException(status_code=409, detail="An undated open cycle exists for this shed; review it first")
        existing_end = existing.placement_date + timedelta(days=existing.growout_days or shed.default_growout_days or 42)
        if state in {"active", "placed", "growing", "harvesting"} and existing_end < date.today():
            raise HTTPException(status_code=409, detail="An overdue active cycle must be reconciled before scheduling this shed")
        if payload.placement_date <= existing_end and existing.placement_date <= end:
            raise HTTPException(status_code=409, detail="Placement overlaps an existing open cycle in this shed")
    if payload.profile.hatch_date and payload.profile.hatch_date > payload.placement_date:
        raise HTTPException(status_code=422, detail="Hatch date cannot follow placement date")
    if payload.profile.feed_mill_id and not db.query(FeedMill).filter(
        FeedMill.id == payload.profile.feed_mill_id, FeedMill.company_id == company.id,
        FeedMill.status == "Active").first():
        raise HTTPException(status_code=422, detail="Select an active feed mill belonging to this company")
    # Use the existing authoritative record, never activate a planned placement.
    payload = payload.model_copy(update={"cycle_code": code, "status": "Planned"})
    return create_demand_plan(payload, current_user, db)


@app.post(
    "/api/broilers/demand-plans",
    response_model=BroilerDemandPlanOut,
)
def create_demand_plan(
    payload: BroilerDemandPlanCreate,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    farm = require_farm_access(
        db,
        current_user,
        payload.farm_id,
    )

    shed = (
        db.query(BroilerShed)
        .filter(
            BroilerShed.id == payload.shed_id
        )
        .first()
    )

    if not shed:
        raise HTTPException(
            status_code=404,
            detail="Broiler shed not found",
        )

    if (
        shed.farm_id != farm.id
        or shed.company_id != farm.company_id
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "The selected shed does not belong "
                "to the selected farm."
            ),
        )

    plan = BroilerPlacementPlan(
        company_id=farm.company_id,
        farm_id=farm.id,
        shed_id=shed.id,
        cycle_code=payload.cycle_code,
        placement_date=payload.placement_date,
        planned_birds=payload.planned_birds,
        target_density_kg_m2=(
            payload.target_density_kg_m2
        ),
        target_lw_kg=payload.target_lw_kg,
        growout_days=payload.growout_days,
        chick_allowance_pct=(
            payload.chick_allowance_pct
        ),
        notes=payload.notes,
        status=payload.status,
        last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow(),
    )

    db.add(plan)
    if isinstance(payload, BroilerFlockCreationIn):
        db.flush()
        details = payload.profile.model_dump(mode="json", exclude_none=True)
        details.update(validate_flock_contacts(db, farm.company_id, payload.profile))
        details.update(validate_broiler_programmes(db, farm.company_id, payload.profile))
        plan.hatch_date = payload.profile.hatch_date
        if payload.profile.bmp_version_id:
            initial_layer_bmp(db, current_user, plan, "Broilers", payload.profile.bmp_version_id)
            details.update({"bmp_snapshot": plan.bmp_snapshot, "bmp_name_at_creation": f"{plan.bmp_snapshot['name']} · v{plan.bmp_snapshot['version']}"})
        if payload.profile.feed_mill_id:
            mill = db.query(FeedMill).filter(FeedMill.id == payload.profile.feed_mill_id,
                FeedMill.company_id == farm.company_id, FeedMill.status == "Active").first()
            if not mill:
                raise HTTPException(status_code=422, detail="Feed mill is no longer available")
            details["feed_mill_name_at_creation"] = mill.name
        db.add(BroilerFlockProfile(placement_plan_id=plan.id, company_id=farm.company_id, details=details))
    db.commit()
    db.refresh(plan)

    plan = (
        db.query(BroilerPlacementPlan)
        .options(
            joinedload(BroilerPlacementPlan.farm),
            joinedload(BroilerPlacementPlan.shed),
        )
        .filter(
            BroilerPlacementPlan.id == plan.id,
            BroilerPlacementPlan.company_id
            == farm.company_id,
        )
        .first()
    )

    return build_plan_response(plan)


@app.delete("/api/broilers/demand-plans/{plan_id}")
def delete_demand_plan(
    plan_id: int,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )

    plan = (
        db.query(BroilerPlacementPlan)
        .filter(
            BroilerPlacementPlan.id == plan_id
        )
        .first()
    )

    if not plan:
        raise HTTPException(
            status_code=404,
            detail="Broiler demand plan not found",
        )

    require_farm_access(
        db,
        current_user,
        plan.farm_id,
    )

    if not current_user.is_global_admin and plan.company_id != current_user.company_id:
        raise HTTPException(403, "Company access required")
    plan = bmp_lock_lifecycle(db, current_user, plan, models.BroilerPlacementPlan)
    if plan.bmp_snapshot or plan.bmp_activity_state:
        raise HTTPException(409, "Close this flock to preserve BMP assignment and audit history")
    linked_entries = (
        db.query(BroilerDailyPerformance)
        .filter(
            BroilerDailyPerformance.company_id
            == plan.company_id,
            BroilerDailyPerformance.placement_plan_id
            == plan.id,
        )
        .count()
    )

    if linked_entries > 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "Cannot delete this plan because it has "
                "daily performance records."
            ),
        )

    db.delete(plan)
    db.commit()

    return {
        "deleted": True,
        "id": plan_id,
    }


@app.post(
    "/api/broilers/demand-plans/new-row",
    response_model=BroilerDemandPlanOut,
)
def create_broiler_demand_plan_new_row(
    company_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(BroilerShed)
        .join(
            BroilerFarm,
            BroilerFarm.id == BroilerShed.farm_id,
        )
        .filter(
            BroilerShed.active == True,
            BroilerShed.company_id
            == resolved_company_id,
            BroilerFarm.company_id
            == resolved_company_id,
        )
    )

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id
                == current_user.id
            )
        )

        query = query.filter(
            BroilerShed.farm_id.in_(
                permitted_farm_ids
            )
        )

    shed = (
        query
        .order_by(BroilerShed.id.asc())
        .first()
    )

    if not shed:
        raise HTTPException(
            status_code=400,
            detail=(
                "No active broiler sheds are available "
                "for this user and company."
            ),
        )

    farm = require_farm_access(
        db,
        current_user,
        shed.farm_id,
    )

    existing_count = (
        db.query(BroilerPlacementPlan)
        .filter(
            BroilerPlacementPlan.company_id
            == resolved_company_id
        )
        .count()
    )

    next_number = existing_count + 1

    plan = BroilerPlacementPlan(
        company_id=resolved_company_id,
        farm_id=farm.id,
        shed_id=shed.id,
        cycle_code=f"BR-NEW-{next_number:03d}",
        placement_date=None,
        planned_birds=None,
        target_density_kg_m2=(
            shed.default_density_kg_m2
        ),
        target_lw_kg=shed.default_target_lw_kg,
        growout_days=shed.default_growout_days,
        chick_allowance_pct=1.5,
        notes="",
        status="Draft",
        last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow(),
    )

    db.add(plan)
    db.commit()
    db.refresh(plan)

    plan = (
        db.query(BroilerPlacementPlan)
        .options(
            joinedload(BroilerPlacementPlan.farm),
            joinedload(BroilerPlacementPlan.shed),
        )
        .filter(
            BroilerPlacementPlan.id == plan.id,
            BroilerPlacementPlan.company_id
            == resolved_company_id,
        )
        .first()
    )

    return build_plan_response(plan)

@app.get(
    "/api/broilers/farms",
    response_model=list[BroilerFarmOut],
)
def list_broiler_farms(
    company_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(BroilerFarm)
        .filter(
            BroilerFarm.company_id == resolved_company_id
        )
    )

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id
                == current_user.id
            )
        )

        query = query.filter(
            BroilerFarm.id.in_(permitted_farm_ids)
        )

    return (
        query
        .order_by(BroilerFarm.farm_name.asc())
        .all()
    )


@app.post(
    "/api/broilers/farms",
    response_model=BroilerFarmOut,
)
def create_broiler_farm(
    payload: BroilerFarmCreate,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )

    resolved_company_id = resolve_company_id(
        current_user,
        payload.company_id,
    )

    if not current_user.is_global_admin:
        resolved_company_id = current_user.company_id

    company = (
        db.query(Company)
        .filter(
            Company.id == resolved_company_id,
            Company.active == True,
        )
        .first()
    )

    if not company:
        raise HTTPException(
            status_code=404,
            detail="Company not found or inactive",
        )

    existing = (
        db.query(BroilerFarm)
        .filter(
            BroilerFarm.company_id
            == resolved_company_id,
            BroilerFarm.farm_name
            == payload.farm_name.strip(),
        )
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=400,
            detail=(
                "A farm with this name already exists "
                "for the company."
            ),
        )

    allowed_farm_types = {
        "broiler",
        "breeder_rearing",
        "breeder_layers",
        "layer_rearing",
        "commercial_layers",
        "hatchery",
        "feed_mill",
        "grading",
        "processing",
    }

    farm_type = payload.farm_type.strip().lower()

    if farm_type not in allowed_farm_types:
        raise HTTPException(
            status_code=400,
            detail="Invalid farm type",
        )

    farm = BroilerFarm(
        company_id=resolved_company_id,
        farm_name=payload.farm_name.strip(),
        farm_type=farm_type,
        farm_code=(
            payload.farm_code.strip()
            if payload.farm_code
            else None
        ),
        active=payload.active,
    )

    db.add(farm)
    db.commit()
    db.refresh(farm)

    return farm


@app.patch(
    "/api/broilers/farms/{farm_id}",
    response_model=BroilerFarmOut,
)
def update_broiler_farm(
    farm_id: int,
    payload: BroilerFarmPatch,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )

    farm = require_farm_access(
        db,
        current_user,
        farm_id,
    )

    data = payload.model_dump(exclude_unset=True)

    if "farm_name" in data and data["farm_name"]:
        farm_name = data["farm_name"].strip()

        duplicate = (
            db.query(BroilerFarm)
            .filter(
                BroilerFarm.company_id
                == farm.company_id,
                BroilerFarm.farm_name
                == farm_name,
                BroilerFarm.id != farm.id,
            )
            .first()
        )

        if duplicate:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Another farm with this name already "
                    "exists for the company."
                ),
            )

        data["farm_name"] = farm_name

    if "farm_code" in data and data["farm_code"]:
        data["farm_code"] = data["farm_code"].strip()

    if "farm_type" in data and data["farm_type"]:
        allowed_farm_types = {
            "broiler",
            "breeder_rearing",
            "breeder_layers",
            "layer_rearing",
            "commercial_layers",
            "hatchery",
            "feed_mill",
            "grading",
            "processing",
        }

        farm_type = data["farm_type"].strip().lower()

        if farm_type not in allowed_farm_types:
            raise HTTPException(
                status_code=400,
                detail="Invalid farm type",
            )

        data["farm_type"] = farm_type

    for field, value in data.items():
        setattr(farm, field, value)

    db.commit()
    db.refresh(farm)

    return farm


@app.delete("/api/broilers/farms/{farm_id}")
def delete_broiler_farm(
    farm_id: int,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not current_user.is_global_admin:
        raise HTTPException(
            status_code=403,
            detail="Global Admin access required",
        )

    farm = require_farm_access(
        db,
        current_user,
        farm_id,
    )

    linked_sheds = (
        db.query(BroilerShed)
        .filter(
            BroilerShed.farm_id == farm.id,
            BroilerShed.company_id == farm.company_id,
        )
        .count()
    )

    if linked_sheds > 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "Cannot delete farm because it has linked "
                "sheds. Set the farm inactive instead."
            ),
        )

    if db.query(FeedSilo).filter_by(farm_id=farm.id).first():
        raise HTTPException(409, "Farm has registered feed silos. Set the farm inactive instead.")

    db.delete(farm)
    db.commit()

    return {
        "deleted": True,
        "id": farm_id,
    }

@app.get(
    "/api/broilers/sheds",
    response_model=list[BroilerShedOut],
)
def list_broiler_sheds(
    company_id: int | None = None,
    farm_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(
            BroilerShed,
            BroilerFarm.farm_name,
        )
        .join(
            BroilerFarm,
            BroilerFarm.id == BroilerShed.farm_id,
        )
        .filter(
            BroilerFarm.company_id
            == resolved_company_id,
        )
    )

    if farm_id is not None:
        require_farm_access(
            db,
            current_user,
            farm_id,
        )

        query = query.filter(
            BroilerShed.farm_id == farm_id
        )

    elif not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id
                == current_user.id
            )
        )

        query = query.filter(
            BroilerShed.farm_id.in_(permitted_farm_ids)
        )

    sheds = (
        query
        .order_by(
            BroilerFarm.farm_name.asc(),
            BroilerShed.shed_name.asc(),
        )
        .all()
    )

    return [
        build_shed_response(
            shed,
            farm_name=farm_name,
        )
        for shed, farm_name in sheds
    ]


@app.post(
    "/api/broilers/sheds",
    response_model=BroilerShedOut,
)
def create_broiler_shed(
    payload: BroilerShedCreate,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )

    farm = require_farm_access(
        db,
        current_user,
        payload.farm_id,
    )

    if (
        current_user.is_global_admin
        and payload.company_id != farm.company_id
    ):
        raise HTTPException(
            status_code=400,
            detail=(
                "The selected company does not match "
                "the farm company."
            ),
        )

    existing = (
        db.query(BroilerShed)
        .filter(
            BroilerShed.company_id == farm.company_id,
            BroilerShed.farm_id == farm.id,
            BroilerShed.shed_name
            == payload.shed_name.strip(),
        )
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=400,
            detail=(
                "A shed with this name already exists "
                "on the selected farm."
            ),
        )

    shed = BroilerShed(
        company_id=farm.company_id,
        farm_id=farm.id,
        shed_name=payload.shed_name.strip(),
        shed_code=(
            payload.shed_code.strip()
            if payload.shed_code
            else None
        ),
        floor_area_m2=payload.floor_area_m2,
        default_density_kg_m2=(
            payload.default_density_kg_m2
        ),
        default_target_lw_kg=(
            payload.default_target_lw_kg
        ),
        default_growout_days=(
            payload.default_growout_days
        ),
        active=payload.active,
    )

    db.add(shed)
    db.commit()
    db.refresh(shed)

    return build_shed_response(
        shed,
        farm_name=farm.farm_name,
    )


@app.patch(
    "/api/broilers/sheds/{shed_id}",
    response_model=BroilerShedOut,
)
def update_broiler_shed(
    shed_id: int,
    payload: BroilerShedPatch,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )

    shed = (
        db.query(BroilerShed)
        .filter(BroilerShed.id == shed_id)
        .with_for_update()
        .first()
    )

    if not shed:
        raise HTTPException(
            status_code=404,
            detail="Broiler shed not found",
        )

    require_farm_access(
        db,
        current_user,
        shed.farm_id,
    )

    data = payload.model_dump(exclude_unset=True)

    if "farm_id" in data:
        if data["farm_id"] != shed.farm_id and db.get(ShedFeedCapacity, shed.id):
            raise HTTPException(409, "Shed has feed inventory history; use a reviewed relocation process.")
        if data["farm_id"] != shed.farm_id and db.query(FeedSiloShed).filter_by(shed_id=shed.id).first():
            raise HTTPException(409, "Disconnect feed silo links before moving this shed to another farm.")
        target_farm = require_farm_access(
            db,
            current_user,
            data["farm_id"],
        )

        if target_farm.company_id != shed.company_id:
            raise HTTPException(
                status_code=400,
                detail=(
                    "A shed cannot be moved to a farm "
                    "belonging to another company."
                ),
            )

    target_farm_id = data.get(
        "farm_id",
        shed.farm_id,
    )

    if "shed_name" in data and data["shed_name"]:
        shed_name = data["shed_name"].strip()

        duplicate = (
            db.query(BroilerShed)
            .filter(
                BroilerShed.company_id
                == shed.company_id,
                BroilerShed.farm_id
                == target_farm_id,
                BroilerShed.shed_name
                == shed_name,
                BroilerShed.id != shed.id,
            )
            .first()
        )

        if duplicate:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Another shed with this name already "
                    "exists on the selected farm."
                ),
            )

        data["shed_name"] = shed_name

    if "shed_code" in data and data["shed_code"]:
        data["shed_code"] = data["shed_code"].strip()

    for field, value in data.items():
        setattr(shed, field, value)

    db.commit()
    db.refresh(shed)

    farm = require_farm_access(
        db,
        current_user,
        shed.farm_id,
    )

    return build_shed_response(
        shed,
        farm_name=farm.farm_name,
    )


@app.delete("/api/broilers/sheds/{shed_id}")
def delete_broiler_shed(
    shed_id: int,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not current_user.is_global_admin:
        raise HTTPException(
            status_code=403,
            detail="Global Admin access required",
        )

    shed = (
        db.query(BroilerShed)
        .filter(BroilerShed.id == shed_id)
        .first()
    )

    if not shed:
        raise HTTPException(
            status_code=404,
            detail="Broiler shed not found",
        )

    require_farm_access(
        db,
        current_user,
        shed.farm_id,
    )

    linked_plans = (
        db.query(BroilerPlacementPlan)
        .filter(
            BroilerPlacementPlan.shed_id == shed.id,
            BroilerPlacementPlan.company_id
            == shed.company_id,
        )
        .count()
    )

    if linked_plans > 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "Cannot delete shed because it has linked "
                "placement plans. Set the shed inactive instead."
            ),
        )

    if db.query(FeedSiloShed).filter_by(shed_id=shed.id).first():
        raise HTTPException(409, "Shed has feed silo connections. Set the shed inactive instead.")

    if db.get(ShedFeedCapacity, shed.id):
        raise HTTPException(409, "Shed has feed inventory configuration. Set inactive instead.")
    db.delete(shed)
    db.commit()

    return {
        "deleted": True,
        "id": shed_id,
    }

def recalculate_daily_performance_entry(entry: BroilerDailyPerformance):
    mortality_total = (
        int(entry.mortality_front or 0)
        + int(entry.mortality_middle or 0)
        + int(entry.mortality_back or 0)
        + int(entry.mortality_other or 0)
    )

    cull_total = (
        int(entry.cull_legs or 0)
        + int(entry.cull_runts or 0)
        + int(entry.cull_beak or 0)
        + int(entry.cull_other or 0)
    )

    entry.mortality_birds = mortality_total
    entry.cull_birds = cull_total

    if entry.opening_birds is not None:
        entry.closing_birds = (
            int(entry.opening_birds or 0)
            - mortality_total
            - cull_total
        )
    else:
        entry.closing_birds = None

    return entry
    
@app.get(
    "/api/broilers/performance",
    response_model=list[BroilerDailyPerformanceOut],
)
def list_broiler_performance(
    company_id: int | None = None,
    placement_plan_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(BroilerDailyPerformance)
        .options(
            joinedload(
                BroilerDailyPerformance.placement_plan
            ).joinedload(BroilerPlacementPlan.farm),
            joinedload(
                BroilerDailyPerformance.placement_plan
            ).joinedload(BroilerPlacementPlan.shed),
        )
        .join(
            BroilerPlacementPlan,
            BroilerPlacementPlan.id
            == BroilerDailyPerformance.placement_plan_id,
        )
        .filter(
            BroilerDailyPerformance.company_id
            == resolved_company_id,
            BroilerPlacementPlan.company_id
            == resolved_company_id,
        )
    )

    if placement_plan_id is not None:
        plan = (
            db.query(BroilerPlacementPlan)
            .filter(
                BroilerPlacementPlan.id
                == placement_plan_id,
                BroilerPlacementPlan.company_id
                == resolved_company_id,
            )
            .first()
        )

        if not plan:
            raise HTTPException(
                status_code=404,
                detail="Broiler placement plan not found",
            )

        require_farm_access(
            db,
            current_user,
            plan.farm_id,
        )

        query = query.filter(
            BroilerDailyPerformance.placement_plan_id
            == placement_plan_id
        )

    elif not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id
                == current_user.id
            )
        )

        query = query.filter(
            BroilerPlacementPlan.farm_id.in_(
                permitted_farm_ids
            )
        )

    entries = (
        query
        .order_by(
            BroilerDailyPerformance.placement_plan_id.asc(),
            BroilerDailyPerformance.entry_date.asc(),
            BroilerDailyPerformance.id.asc(),
        )
        .all()
    )

    cumulative_by_plan: dict[int, int] = {}
    output = []

    for entry in entries:
        plan_id = entry.placement_plan_id

        cumulative_by_plan.setdefault(
            plan_id,
            0,
        )

        cumulative_by_plan[plan_id] += int(
            entry.mortality_birds or 0
        )

        output.append(
            build_daily_performance_response(
                entry,
                cumulative_mortality_birds=(
                    cumulative_by_plan[plan_id]
                ),
            )
        )

    return output


@app.post(
    "/api/broilers/performance",
    response_model=BroilerDailyPerformanceOut,
)
def create_broiler_performance(
    payload: BroilerDailyPerformanceCreate,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = (
        db.query(BroilerPlacementPlan)
        .options(
            joinedload(BroilerPlacementPlan.farm),
            joinedload(BroilerPlacementPlan.shed),
        )
        .filter(
            BroilerPlacementPlan.id
            == payload.placement_plan_id
        )
        .first()
    )

    if not plan:
        raise HTTPException(
            status_code=404,
            detail="Broiler placement plan not found",
        )

    require_farm_access(
        db,
        current_user,
        plan.farm_id,
    )

    if (
        not current_user.is_global_admin
        and plan.company_id != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this company",
        )

    existing = (
        db.query(BroilerDailyPerformance)
        .filter(
            BroilerDailyPerformance.company_id
            == plan.company_id,
            BroilerDailyPerformance.placement_plan_id
            == plan.id,
            BroilerDailyPerformance.entry_date
            == payload.entry_date,
        )
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=400,
            detail=(
                "A performance entry already exists "
                "for this cycle and date."
            ),
        )

    data = payload.model_dump()

    data["company_id"] = plan.company_id

    if "body_weight_kg" in data:
        data["avg_weight_kg"] = data.pop(
            "body_weight_kg"
        )

    entry = BroilerDailyPerformance(**data)

    recalculate_daily_performance_entry(entry)

    entry.last_saved_by = current_user.full_name
    entry.last_saved_at = datetime.utcnow()

    db.add(entry)
    db.commit()
    db.refresh(entry)

    entry = (
        db.query(BroilerDailyPerformance)
        .options(
            joinedload(
                BroilerDailyPerformance.placement_plan
            ).joinedload(BroilerPlacementPlan.farm),
            joinedload(
                BroilerDailyPerformance.placement_plan
            ).joinedload(BroilerPlacementPlan.shed),
        )
        .filter(
            BroilerDailyPerformance.id == entry.id,
            BroilerDailyPerformance.company_id
            == plan.company_id,
        )
        .first()
    )

    return build_daily_performance_response(
        entry,
        cumulative_mortality_birds=(
            entry.mortality_birds or 0
        ),
    )


@app.patch(
    "/api/broilers/performance/{entry_id}",
    response_model=BroilerDailyPerformanceOut,
)
def update_broiler_performance(
    entry_id: int,
    payload: BroilerDailyPerformancePatch,
    expected_last_saved_at: str | None = Header(
        default=None,
        alias="X-OviCore-Expected-Last-Saved-At",
    ),
    mobile_sync: str | None = Header(
        default=None,
        alias="X-OviCore-Mobile-Sync",
    ),
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = (
        db.query(BroilerDailyPerformance)
        .options(
            joinedload(
                BroilerDailyPerformance.placement_plan
            ).joinedload(BroilerPlacementPlan.farm),
            joinedload(
                BroilerDailyPerformance.placement_plan
            ).joinedload(BroilerPlacementPlan.shed),
        )
        .filter(
            BroilerDailyPerformance.id == entry_id
        )
        .first()
    )

    if not entry:
        raise HTTPException(
            status_code=404,
            detail="Broiler performance entry not found",
        )

    plan = entry.placement_plan

    if not plan:
        raise HTTPException(
            status_code=400,
            detail="Performance entry has no valid placement plan",
        )

    require_farm_access(
        db,
        current_user,
        plan.farm_id,
    )

    if (
        not current_user.is_global_admin
        and entry.company_id != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this company",
        )

    if expected_last_saved_at is not None:
        actual_last_saved_at = (
            entry.last_saved_at.isoformat()
            if entry.last_saved_at is not None
            else ""
        )

        expected_normalised = (
            expected_last_saved_at
            .strip()
            .replace("Z", "+00:00")
        )

        actual_normalised = (
            actual_last_saved_at
            .strip()
            .replace("Z", "+00:00")
        )

        try:
            expected_dt = datetime.fromisoformat(
                expected_normalised
            )
            actual_dt = datetime.fromisoformat(
                actual_normalised
            )
            same_version = (
                expected_dt.replace(tzinfo=None)
                == actual_dt.replace(tzinfo=None)
            )
        except ValueError:
            same_version = (
                expected_normalised
                == actual_normalised
            )

        if not same_version:
            raise HTTPException(
                status_code=409,
                detail=(
                    "This performance entry changed in "
                    "OviCore after it was loaded on mobile. "
                    "Review the sync conflict before updating."
                ),
            )

    data = payload.model_dump(
        exclude_unset=True
    )

    if (
        mobile_sync is not None
        and mobile_sync.strip().lower()
        in {"1", "true", "yes", "on"}
    ):
        data = {
            field: value
            for field, value in data.items()
            if value is not None
        }

    if "body_weight_kg" in data:
        data["avg_weight_kg"] = data.pop(
            "body_weight_kg"
        )

    if (
        mobile_sync is not None
        and mobile_sync.strip().lower()
        in {"1", "true", "yes", "on"}
    ):
        protected_fields = []

        for field, incoming_value in data.items():
            if field in {
                "placement_plan_id",
                "entry_date",
                "age_days",
                "mortality_birds",
                "cull_birds",
                "closing_birds",
                "last_saved_by",
            }:
                continue

            existing_value = getattr(
                entry,
                field,
                None,
            )

            if (
                existing_value is None
                or incoming_value is None
            ):
                continue

            try:
                values_are_equal = (
                    float(existing_value)
                    == float(incoming_value)
                )
            except (TypeError, ValueError):
                values_are_equal = (
                    str(existing_value).strip()
                    == str(incoming_value).strip()
                )

            if not values_are_equal:
                protected_fields.append(field)

        if protected_fields:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Mobile sync cannot overwrite existing "
                    "OviCore values. Protected fields: "
                    + ", ".join(protected_fields)
                ),
            )

    if "entry_date" in data:
        duplicate = (
            db.query(BroilerDailyPerformance)
            .filter(
                BroilerDailyPerformance.company_id
                == entry.company_id,
                BroilerDailyPerformance.placement_plan_id
                == entry.placement_plan_id,
                BroilerDailyPerformance.entry_date
                == data["entry_date"],
                BroilerDailyPerformance.id != entry.id,
            )
            .first()
        )

        if duplicate:
            raise HTTPException(
                status_code=400,
                detail=(
                    "A performance entry already exists "
                    "for this cycle and date."
                ),
            )

    for field, value in data.items():
        setattr(entry, field, value)

    recalculate_daily_performance_entry(entry)

    entry.last_saved_by = current_user.full_name
    entry.last_saved_at = datetime.utcnow()

    db.commit()
    db.refresh(entry)

    cumulative_mortality = (
        db.query(BroilerDailyPerformance)
        .filter(
            BroilerDailyPerformance.company_id
            == entry.company_id,
            BroilerDailyPerformance.placement_plan_id
            == entry.placement_plan_id,
            BroilerDailyPerformance.entry_date
            <= entry.entry_date,
        )
        .with_entities(
            BroilerDailyPerformance.mortality_birds
        )
        .all()
    )

    cumulative_mortality_birds = sum(
        int(row[0] or 0)
        for row in cumulative_mortality
    )

    return build_daily_performance_response(
        entry,
        cumulative_mortality_birds=(
            cumulative_mortality_birds
        ),
    )


@app.delete("/api/broilers/performance/{entry_id}")
def delete_broiler_performance(
    entry_id: int,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = (
        db.query(BroilerDailyPerformance)
        .options(
            joinedload(
                BroilerDailyPerformance.placement_plan
            )
        )
        .filter(
            BroilerDailyPerformance.id == entry_id
        )
        .first()
    )

    if not entry:
        raise HTTPException(
            status_code=404,
            detail="Broiler performance entry not found",
        )

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )

    plan = entry.placement_plan

    if not plan:
        raise HTTPException(
            status_code=400,
            detail="Performance entry has no valid placement plan",
        )

    require_farm_access(
        db,
        current_user,
        plan.farm_id,
    )

    db.delete(entry)
    db.commit()

    return {
        "deleted": True,
        "id": entry_id,
    }


@app.post(
    "/api/broilers/performance/recalculate-cycle/{placement_plan_id}"
)
def recalculate_broiler_performance_cycle(
    placement_plan_id: int,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = (
        db.query(BroilerPlacementPlan)
        .filter(
            BroilerPlacementPlan.id
            == placement_plan_id
        )
        .first()
    )

    if not plan:
        raise HTTPException(
            status_code=404,
            detail="Broiler placement plan not found",
        )

    require_farm_access(
        db,
        current_user,
        plan.farm_id,
    )

    entries = (
        db.query(BroilerDailyPerformance)
        .filter(
            BroilerDailyPerformance.company_id
            == plan.company_id,
            BroilerDailyPerformance.placement_plan_id
            == placement_plan_id,
        )
        .order_by(
            BroilerDailyPerformance.entry_date.asc(),
            BroilerDailyPerformance.age_days.asc(),
            BroilerDailyPerformance.id.asc(),
        )
        .all()
    )

    if not entries:
        raise HTTPException(
            status_code=404,
            detail=(
                "No performance entries found "
                "for this cycle."
            ),
        )

    previous_closing_birds = None

    for index, entry in enumerate(entries):
        if (
            index > 0
            and previous_closing_birds is not None
        ):
            entry.opening_birds = (
                previous_closing_birds
            )

        recalculate_daily_performance_entry(entry)

        previous_closing_birds = entry.closing_birds
        entry.last_saved_at = datetime.utcnow()
        entry.last_saved_by = current_user.full_name

    db.commit()

    return {
        "ok": True,
        "placement_plan_id": placement_plan_id,
        "rows_recalculated": len(entries),
    }


# ---------------------------------------------------------------------
# Broiler Paper Capture
# Handwritten AM / PM shed sheet -> AI extraction -> human review -> save
# ---------------------------------------------------------------------

PAPER_CAPTURE_TEMPLATE_VERSION = "broiler-v1"
PAPER_CAPTURE_MODEL = os.getenv(
    "PAPER_CAPTURE_MODEL",
    "gpt-5.6-luna",
).strip()


def _paper_capture_template_parts(
    template_id: str,
) -> tuple[int, date] | None:
    match = re.fullmatch(
        r"BRS-(\d+)-(\d{8})",
        (template_id or "").strip().upper(),
    )

    if not match:
        return None

    try:
        plan_id = int(match.group(1))
        entry_date = datetime.strptime(
            match.group(2),
            "%Y%m%d",
        ).date()
    except (TypeError, ValueError):
        return None

    return plan_id, entry_date


def _paper_capture_number(value):
    if value is None or value == "":
        return None

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None

    return number


def _paper_capture_int(value) -> int | None:
    number = _paper_capture_number(value)
    if number is None:
        return None
    return int(round(number))


def _paper_capture_float(value) -> float | None:
    number = _paper_capture_number(value)
    if number is None:
        return None
    return float(number)


def _paper_capture_sum_int(*values) -> int:
    return sum(
        value
        for value in (
            _paper_capture_int(item)
            for item in values
        )
        if value is not None
    )


def _paper_capture_sum_float(*values) -> float | None:
    cleaned = [
        value
        for value in (
            _paper_capture_float(item)
            for item in values
        )
        if value is not None
    ]

    if not cleaned:
        return None

    return round(sum(cleaned), 2)


def _paper_capture_proposed(
    source: dict,
) -> tuple[dict, list[str]]:
    warnings: list[str] = []

    opening_am = _paper_capture_int(
        source.get("opening_birds_am")
    )
    opening_pm = _paper_capture_int(
        source.get("opening_birds_pm")
    )

    opening_birds = (
        opening_am
        if opening_am is not None
        else opening_pm
    )

    if (
        opening_am is not None
        and opening_pm is not None
        and opening_am != opening_pm
    ):
        warnings.append(
            "AM and PM Opening Birds differ. "
            "OviCore proposed the AM value; confirm it during review."
        )

    body_am = _paper_capture_float(
        source.get("body_weight_kg_am")
    )
    body_pm = _paper_capture_float(
        source.get("body_weight_kg_pm")
    )

    body_weight = (
        body_pm
        if body_pm is not None
        else body_am
    )

    if (
        body_am is not None
        and body_pm is not None
        and abs(body_am - body_pm) > 0.02
    ):
        warnings.append(
            "Both AM and PM bodyweights were recorded and differ. "
            "OviCore proposed the PM value; confirm it during review."
        )

    observations = (
        str(source.get("observations") or "").strip()
    )
    actions = (
        str(source.get("actions_taken") or "").strip()
    )

    note_parts = []
    if observations:
        note_parts.append(
            f"Paper observations: {observations}"
        )
    if actions:
        note_parts.append(
            f"Actions taken: {actions}"
        )

    proposed = {
        "opening_birds": opening_birds,

        "mortality_front": _paper_capture_sum_int(
            source.get("mortality_front_am"),
            source.get("mortality_front_pm"),
        ),
        "mortality_middle": _paper_capture_sum_int(
            source.get("mortality_middle_am"),
            source.get("mortality_middle_pm"),
        ),
        "mortality_back": _paper_capture_sum_int(
            source.get("mortality_back_am"),
            source.get("mortality_back_pm"),
        ),
        "mortality_other": _paper_capture_sum_int(
            source.get("mortality_other_am"),
            source.get("mortality_other_pm"),
        ),

        "cull_legs": _paper_capture_sum_int(
            source.get("cull_legs_am"),
            source.get("cull_legs_pm"),
        ),
        "cull_runts": _paper_capture_sum_int(
            source.get("cull_runts_am"),
            source.get("cull_runts_pm"),
        ),
        "cull_beak": _paper_capture_sum_int(
            source.get("cull_beak_am"),
            source.get("cull_beak_pm"),
        ),
        "cull_other": _paper_capture_sum_int(
            source.get("cull_other_am"),
            source.get("cull_other_pm"),
        ),

        "feed_kg": _paper_capture_sum_float(
            source.get("feed_kg_am"),
            source.get("feed_kg_pm"),
        ),
        "water_litres": _paper_capture_sum_float(
            source.get("water_litres_am"),
            source.get("water_litres_pm"),
        ),
        "body_weight_kg": body_weight,
        "notes": "\n".join(note_parts) or None,
    }

    return proposed, warnings


def _paper_capture_json_schema() -> dict:
    nullable_integer = {
        "anyOf": [
            {"type": "integer"},
            {"type": "null"},
        ]
    }
    nullable_number = {
        "anyOf": [
            {"type": "number"},
            {"type": "null"},
        ]
    }
    nullable_string = {
        "anyOf": [
            {"type": "string"},
            {"type": "null"},
        ]
    }

    integer_fields = [
        "opening_birds_am",
        "opening_birds_pm",
        "mortality_front_am",
        "mortality_front_pm",
        "mortality_middle_am",
        "mortality_middle_pm",
        "mortality_back_am",
        "mortality_back_pm",
        "mortality_other_am",
        "mortality_other_pm",
        "cull_legs_am",
        "cull_legs_pm",
        "cull_runts_am",
        "cull_runts_pm",
        "cull_beak_am",
        "cull_beak_pm",
        "cull_other_am",
        "cull_other_pm",
    ]

    number_fields = [
        "feed_kg_am",
        "feed_kg_pm",
        "water_litres_am",
        "water_litres_pm",
        "body_weight_kg_am",
        "body_weight_kg_pm",
    ]

    confidence_fields = [
        "template_id",
        *integer_fields,
        *number_fields,
        "observations",
        "actions_taken",
    ]

    properties = {
        "template_id": {"type": "string"},
        **{
            field: nullable_integer
            for field in integer_fields
        },
        **{
            field: nullable_number
            for field in number_fields
        },
        "observations": nullable_string,
        "actions_taken": nullable_string,
        "confidence": {
            "type": "object",
            "properties": {
                field: {
                    "type": "number",
                    "minimum": 0,
                    "maximum": 1,
                }
                for field in confidence_fields
            },
            "required": confidence_fields,
            "additionalProperties": False,
        },
    }

    return {
        "type": "object",
        "properties": properties,
        "required": list(properties.keys()),
        "additionalProperties": False,
    }


def _paper_capture_extract_with_openai(
    image_bytes: bytes,
    content_type: str,
) -> dict:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()

    if not api_key:
        raise HTTPException(
            status_code=503,
            detail=(
                "Paper Capture AI is not configured. "
                "Set OPENAI_API_KEY on the backend service."
            ),
        )

    encoded = base64.b64encode(
        image_bytes
    ).decode("ascii")

    data_url = (
        f"data:{content_type};base64,{encoded}"
    )

    prompt = """
You are reading an OviCore Broiler Shed Daily Record V1.
The form has printed labels and handwritten AM / PM entries.

Return only the requested structured data.

Rules:
- Read the printed Template ID in the top-right area. It looks like
  BRS-<placement_plan_id>-<YYYYMMDD>.
- Read handwritten values only from their labelled AM / PM cells.
- Do not invent missing numbers. Use null when a cell is blank, crossed
  out, unreadable, or genuinely uncertain.
- Whole bird counts must be integers.
- Feed and water may contain decimals.
- Bodyweight is kilograms.
- observations is the handwritten text under Observations / Issues Noticed.
- actions_taken is the handwritten text under Actions Taken Today.
- confidence values are 0 to 1 and must reflect confidence in the exact
  value read from that cell.
- Ignore the printed OK / Issue, Normal / Issue and No / Yes guide text
  for this V1 extraction.
"""

    request_body = {
        "model": PAPER_CAPTURE_MODEL,
        "input": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": prompt,
                    },
                    {
                        "type": "input_image",
                        "image_url": data_url,
                        "detail": "high",
                    },
                ],
            }
        ],
        "text": {
            "format": {
                "type": "json_schema",
                "name": "ovicore_broiler_paper_capture",
                "strict": True,
                "schema": _paper_capture_json_schema(),
            }
        },
    }

    request = urllib.request.Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(
            request,
            timeout=90,
        ) as response:
            response_json = json.loads(
                response.read().decode("utf-8")
            )
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode(
            "utf-8",
            errors="replace",
        )
        raise HTTPException(
            status_code=502,
            detail=(
                "Paper Capture AI request failed. "
                f"OpenAI returned {exc.code}: {detail[:600]}"
            ),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Paper Capture AI request failed: {exc}",
        )

    output_text = ""

    for output_item in response_json.get(
        "output",
        [],
    ):
        for content_item in output_item.get(
            "content",
            [],
        ):
            if content_item.get("type") == "output_text":
                output_text = content_item.get(
                    "text",
                    "",
                )
                break
        if output_text:
            break

    if not output_text:
        raise HTTPException(
            status_code=502,
            detail="Paper Capture AI returned no readable extraction.",
        )

    try:
        return json.loads(output_text)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=502,
            detail=(
                "Paper Capture AI returned invalid structured data: "
                f"{exc}"
            ),
        )


def _paper_capture_overall_confidence(
    source: dict,
) -> float | None:
    confidence = source.get("confidence") or {}

    values = [
        float(value)
        for value in confidence.values()
        if isinstance(value, (int, float))
    ]

    if not values:
        return None

    return round(sum(values) / len(values), 3)


@app.post(
    "/api/paper-capture/broilers/extract",
    response_model=BroilerPaperCaptureExtractOut,
)
async def extract_broiler_paper_capture(
    company_id: int | None = Form(None),
    image: UploadFile = File(...),
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    content_type = (
        image.content_type
        or "application/octet-stream"
    ).lower()

    allowed_types = {
        "image/jpeg",
        "image/png",
        "image/webp",
    }

    if content_type not in allowed_types:
        raise HTTPException(
            status_code=400,
            detail=(
                "Upload a JPG, PNG or WEBP photo of the completed sheet."
            ),
        )

    image_bytes = await image.read()

    if not image_bytes:
        raise HTTPException(
            status_code=400,
            detail="The uploaded image is empty.",
        )

    if len(image_bytes) > 12 * 1024 * 1024:
        raise HTTPException(
            status_code=400,
            detail="The uploaded image must be 12 MB or smaller.",
        )

    source = _paper_capture_extract_with_openai(
        image_bytes,
        content_type,
    )

    template_id = str(
        source.get("template_id")
        or ""
    ).strip().upper()

    template_parts = _paper_capture_template_parts(
        template_id
    )

    if template_parts is None:
        raise HTTPException(
            status_code=422,
            detail=(
                "OviCore could not read a valid template ID from the sheet. "
                "Retake the photo with the top-right template area visible."
            ),
        )

    plan_id, entry_date = template_parts

    plan = (
        db.query(BroilerPlacementPlan)
        .options(
            joinedload(BroilerPlacementPlan.farm),
            joinedload(BroilerPlacementPlan.shed),
        )
        .filter(
            BroilerPlacementPlan.id == plan_id,
            BroilerPlacementPlan.company_id
            == resolved_company_id,
        )
        .first()
    )

    if not plan:
        raise HTTPException(
            status_code=404,
            detail=(
                "The sheet template does not match an OviCore "
                "broiler cycle for this company."
            ),
        )

    require_farm_access(
        db,
        current_user,
        plan.farm_id,
    )

    proposed, warnings = _paper_capture_proposed(
        source
    )

    confidence = _paper_capture_overall_confidence(
        source
    )

    low_confidence_fields = [
        field
        for field, value in (
            source.get("confidence") or {}
        ).items()
        if isinstance(value, (int, float))
        and value < 0.80
    ]

    if low_confidence_fields:
        warnings.append(
            "Low-confidence fields require review: "
            + ", ".join(
                field.replace("_", " ")
                for field in low_confidence_fields
            )
            + "."
        )

    capture = BroilerPaperCapture(
        company_id=resolved_company_id,
        placement_plan_id=plan.id,
        template_id=template_id,
        template_version=PAPER_CAPTURE_TEMPLATE_VERSION,
        entry_date=entry_date,
        source_filename=image.filename,
        source_mime_type=content_type,
        source_image_base64=base64.b64encode(
            image_bytes
        ).decode("ascii"),
        raw_extraction_json=json.dumps(
            source,
            ensure_ascii=False,
        ),
        reviewed_json=json.dumps(
            proposed,
            ensure_ascii=False,
        ),
        overall_confidence=confidence,
        status="Review Required",
        extracted_by_model=PAPER_CAPTURE_MODEL,
    )

    db.add(capture)
    db.commit()
    db.refresh(capture)

    age_days = (
        (entry_date - plan.placement_date).days
        if plan.placement_date
        else None
    )

    return BroilerPaperCaptureExtractOut(
        id=capture.id,
        company_id=capture.company_id,
        placement_plan_id=capture.placement_plan_id,
        template_id=capture.template_id,
        entry_date=capture.entry_date,
        farm_name=(
            plan.farm.farm_name
            if plan.farm
            else None
        ),
        shed_name=(
            plan.shed.shed_name
            if plan.shed
            else None
        ),
        cycle_code=plan.cycle_code,
        age_days=age_days,
        status=capture.status,
        overall_confidence=capture.overall_confidence,
        source=BroilerPaperCaptureSourceData.model_validate(
            source
        ),
        proposed=BroilerPaperCaptureReview.model_validate(
            proposed
        ),
        warnings=warnings,
    )


@app.post(
    "/api/paper-capture/broilers/{capture_id}/approve",
    response_model=BroilerPaperCaptureApproveOut,
)
def approve_broiler_paper_capture(
    capture_id: int,
    payload: BroilerPaperCaptureApproveIn,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    capture = (
        db.query(BroilerPaperCapture)
        .filter(
            BroilerPaperCapture.id == capture_id
        )
        .first()
    )

    if not capture:
        raise HTTPException(
            status_code=404,
            detail="Paper Capture record not found.",
        )

    plan = (
        db.query(BroilerPlacementPlan)
        .options(
            joinedload(BroilerPlacementPlan.farm),
            joinedload(BroilerPlacementPlan.shed),
        )
        .filter(
            BroilerPlacementPlan.id
            == capture.placement_plan_id
        )
        .first()
    )

    if not plan:
        raise HTTPException(
            status_code=404,
            detail="The linked Broiler cycle no longer exists.",
        )

    require_farm_access(
        db,
        current_user,
        plan.farm_id,
    )

    if (
        not current_user.is_global_admin
        and capture.company_id
        != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this company.",
        )

    existing = (
        db.query(BroilerDailyPerformance)
        .filter(
            BroilerDailyPerformance.company_id
            == capture.company_id,
            BroilerDailyPerformance.placement_plan_id
            == capture.placement_plan_id,
            BroilerDailyPerformance.entry_date
            == capture.entry_date,
        )
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=409,
            detail=(
                "Daily Data Entry already contains a record for this "
                "cycle and date. Review the existing entry instead of "
                "overwriting it from paper."
            ),
        )

    reviewed = payload.reviewed

    age_days = (
        (capture.entry_date - plan.placement_date).days
        if plan.placement_date
        else None
    )

    entry = BroilerDailyPerformance(
        company_id=capture.company_id,
        placement_plan_id=capture.placement_plan_id,
        entry_date=capture.entry_date,
        age_days=age_days,
        opening_birds=reviewed.opening_birds,

        mortality_front=reviewed.mortality_front,
        mortality_middle=reviewed.mortality_middle,
        mortality_back=reviewed.mortality_back,
        mortality_other=reviewed.mortality_other,

        cull_legs=reviewed.cull_legs,
        cull_runts=reviewed.cull_runts,
        cull_beak=reviewed.cull_beak,
        cull_other=reviewed.cull_other,

        feed_kg=reviewed.feed_kg,
        water_litres=reviewed.water_litres,
        avg_weight_kg=reviewed.body_weight_kg,
        notes=reviewed.notes,

        last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow(),
    )

    recalculate_daily_performance_entry(entry)

    db.add(entry)
    db.flush()

    capture.performance_entry_id = entry.id
    capture.reviewed_json = json.dumps(
        reviewed.model_dump(),
        ensure_ascii=False,
    )
    capture.status = "Approved"
    capture.reviewed_by = current_user.full_name
    capture.reviewed_at = datetime.utcnow()

    db.commit()
    db.refresh(entry)

    entry = (
        db.query(BroilerDailyPerformance)
        .options(
            joinedload(
                BroilerDailyPerformance.placement_plan
            ).joinedload(BroilerPlacementPlan.farm),
            joinedload(
                BroilerDailyPerformance.placement_plan
            ).joinedload(BroilerPlacementPlan.shed),
        )
        .filter(
            BroilerDailyPerformance.id == entry.id
        )
        .first()
    )

    return BroilerPaperCaptureApproveOut(
        capture_id=capture.id,
        performance_entry=build_daily_performance_response(
            entry,
            cumulative_mortality_birds=(
                entry.mortality_birds or 0
            ),
        ),
        status=capture.status,
    )




def _import_text(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _import_bool(value, default: bool = True) -> bool:
    if value is None or _import_text(value) == "":
        return default
    return _import_text(value).lower() in {
        "1", "true", "yes", "y", "on", "active"
    }


def _import_int(
    value,
    field_name: str,
    row_number: int,
    errors: list[str],
) -> int | None:
    if value is None or _import_text(value) == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        errors.append(
            f"Row {row_number}: {field_name} must be a whole number."
        )
        return None


def _import_float(
    value,
    field_name: str,
    row_number: int,
    errors: list[str],
) -> float | None:
    if value is None or _import_text(value) == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        errors.append(
            f"Row {row_number}: {field_name} must be numeric."
        )
        return None


def _import_date(
    value,
    field_name: str,
    row_number: int,
    errors: list[str],
) -> date | None:
    if value is None or _import_text(value) == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = _import_text(value)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    errors.append(
        f"Row {row_number}: {field_name} must be a valid date, "
        "preferably yyyy-mm-dd."
    )
    return None


def _sheet_records(
    workbook,
    sheet_name: str,
    required_headers: set[str] | None = None,
) -> list[tuple[int, dict[str, object]]]:
    if sheet_name not in workbook.sheetnames:
        return []

    sheet = workbook[sheet_name]
    header_row: int | None = None
    headers: list[str] = []
    records: list[tuple[int, dict[str, object]]] = []
    required = required_headers or set()

    for row_number, cells in enumerate(sheet.iter_rows(), start=1):
        values = [cell.value for cell in cells]

        if header_row is None:
            if row_number > 20:
                return []

            normalised = [
                _import_text(value).rstrip(" *").strip()
                for value in values
            ]
            present = {value for value in normalised if value}

            if (
                (required and required.issubset(present))
                or (
                    not required
                    and any(
                        _import_text(value).endswith("*")
                        for value in values
                    )
                )
            ):
                header_row = row_number
                headers = normalised
            continue

        if not any(
            value is not None and _import_text(value) != ""
            for value in values
        ):
            continue

        record = {
            headers[index]: (
                values[index] if index < len(values) else None
            )
            for index in range(len(headers))
            if headers[index]
        }
        records.append((row_number, record))

    return records


@app.post("/api/admin/data-import")
async def import_master_data(
    company_id: int = Form(...),
    commit: bool = Form(False),
    allow_updates: bool = Form(False),
    workbook: UploadFile = File(...),
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not current_user.is_global_admin:
        raise HTTPException(
            status_code=403,
            detail="Global Admin access required",
        )

    company = (
        db.query(Company)
        .filter(
            Company.id == company_id,
            Company.active == True,
        )
        .first()
    )

    if not company:
        raise HTTPException(
            status_code=404,
            detail="Selected company was not found or is inactive.",
        )

    filename = workbook.filename or ""
    if not filename.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=400,
            detail="Upload an .xlsx OviCore import workbook.",
        )

    try:
        content = await workbook.read()
        excel = load_workbook(
            filename=BytesIO(content),
            data_only=True,
            read_only=True,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read workbook: {exc}",
        )

    farm_rows = _sheet_records(
        excel,
        "Farms",
        {"Farm Code", "Farm Name", "Active"},
    )
    shed_rows = _sheet_records(
        excel,
        "Sheds",
        {"Farm Code", "Shed Code", "Shed Name"},
    )
    flock_rows = _sheet_records(
        excel,
        "Flocks",
        {"Farm Code", "Shed Code", "Flock Code"},
    )
    standard_rows = _sheet_records(
        excel,
        "Breed Standard",
        {"Standard Code", "Breed", "Age Day", "Bodyweight g"},
    )
    performance_rows = _sheet_records(
        excel,
        "Daily Performance",
        {"Farm Code", "Shed Code", "Flock Code", "Entry Date"},
    )

    errors: list[str] = []
    warnings: list[str] = []
    actions = {
        "farms": {"create": 0, "update": 0, "unchanged": 0},
        "sheds": {"create": 0, "update": 0, "unchanged": 0},
        "flocks": {"create": 0, "update": 0, "unchanged": 0},
        "standards": {"create": 0, "update": 0, "unchanged": 0},
        "performance": {"create": 0, "update": 0, "unchanged": 0},
    }

    if not farm_rows:
        errors.append(
            "The Farms sheet is missing or contains no data rows."
        )
    if not shed_rows:
        errors.append(
            "The Sheds sheet is missing or contains no data rows."
        )
    if not flock_rows:
        errors.append(
            "The Flocks sheet is missing or contains no data rows."
        )
    if not standard_rows:
        warnings.append(
            "The Breed Standard sheet is missing or contains no data rows."
        )
    if not performance_rows:
        warnings.append(
            "The Daily Performance sheet is missing or contains no data rows."
        )

    existing_farms = (
        db.query(BroilerFarm)
        .filter(BroilerFarm.company_id == company_id)
        .all()
    )
    farm_by_code = {
        _import_text(farm.farm_code).lower(): farm
        for farm in existing_farms
        if _import_text(farm.farm_code)
    }

    workbook_farm_codes: set[str] = set()
    parsed_farms: list[dict[str, object]] = []

    for row_number, row in farm_rows:
        farm_code = _import_text(row.get("Farm Code"))
        farm_name = _import_text(row.get("Farm Name"))

        if not farm_code:
            errors.append(
                f"Farms row {row_number}: Farm Code is required."
            )
            continue
        if not farm_name:
            errors.append(
                f"Farms row {row_number}: Farm Name is required."
            )
            continue

        code_key = farm_code.lower()
        if code_key in workbook_farm_codes:
            errors.append(
                f"Farms row {row_number}: duplicate Farm Code "
                f"'{farm_code}'."
            )
            continue
        workbook_farm_codes.add(code_key)

        active = _import_bool(row.get("Active"), True)
        existing = farm_by_code.get(code_key)

        if existing is None:
            actions["farms"]["create"] += 1
        else:
            changed = (
                existing.farm_name != farm_name
                or bool(existing.active) != active
            )
            if changed and allow_updates:
                actions["farms"]["update"] += 1
            elif changed:
                actions["farms"]["unchanged"] += 1
                warnings.append(
                    f"Farms row {row_number}: '{farm_code}' exists "
                    "and differs; enable Allow updates to change it."
                )
            else:
                actions["farms"]["unchanged"] += 1

        parsed_farms.append({
            "row": row_number,
            "farm_code": farm_code,
            "farm_name": farm_name,
            "active": active,
            "existing": existing,
        })

    existing_sheds = (
        db.query(BroilerShed)
        .filter(BroilerShed.company_id == company_id)
        .all()
    )
    farm_code_by_id = {
        farm.id: _import_text(farm.farm_code).lower()
        for farm in existing_farms
    }
    shed_by_key = {
        (
            farm_code_by_id.get(shed.farm_id, ""),
            _import_text(shed.shed_code).lower(),
        ): shed
        for shed in existing_sheds
        if _import_text(shed.shed_code)
    }

    workbook_shed_keys: set[tuple[str, str]] = set()
    parsed_sheds: list[dict[str, object]] = []

    for row_number, row in shed_rows:
        farm_code = _import_text(row.get("Farm Code"))
        shed_code = _import_text(row.get("Shed Code"))
        shed_name = _import_text(row.get("Shed Name"))

        if not farm_code or not shed_code or not shed_name:
            errors.append(
                f"Sheds row {row_number}: Farm Code, Shed Code and "
                "Shed Name are required."
            )
            continue

        composite_key = (farm_code.lower(), shed_code.lower())

        if (
            composite_key[0] not in workbook_farm_codes
            and composite_key[0] not in farm_by_code
        ):
            errors.append(
                f"Sheds row {row_number}: Farm Code "
                f"'{farm_code}' was not found."
            )
            continue

        if composite_key in workbook_shed_keys:
            errors.append(
                f"Sheds row {row_number}: duplicate Shed Code "
                f"'{shed_code}' for Farm Code '{farm_code}'."
            )
            continue
        workbook_shed_keys.add(composite_key)

        floor_area = _import_float(
            row.get("Floor Area m²"),
            "Floor Area m²",
            row_number,
            errors,
        )
        active = _import_bool(row.get("Active"), True)
        existing = shed_by_key.get(composite_key)

        if existing is None:
            actions["sheds"]["create"] += 1
        else:
            changed = (
                existing.shed_name != shed_name
                or bool(existing.active) != active
                or (
                    floor_area is not None
                    and float(existing.floor_area_m2 or 0) != floor_area
                )
            )
            if changed and allow_updates:
                actions["sheds"]["update"] += 1
            elif changed:
                actions["sheds"]["unchanged"] += 1
                warnings.append(
                    f"Sheds row {row_number}: "
                    f"'{farm_code}/{shed_code}' exists and differs; "
                    "enable Allow updates to change it."
                )
            else:
                actions["sheds"]["unchanged"] += 1

        parsed_sheds.append({
            "row": row_number,
            "farm_code": farm_code,
            "shed_code": shed_code,
            "shed_name": shed_name,
            "floor_area_m2": floor_area or 1.0,
            "active": active,
            "existing": existing,
        })

    existing_plans = (
        db.query(BroilerPlacementPlan)
        .filter(BroilerPlacementPlan.company_id == company_id)
        .all()
    )
    plan_by_code = {
        _import_text(plan.cycle_code).lower(): plan
        for plan in existing_plans
        if _import_text(plan.cycle_code)
    }

    workbook_flock_codes: set[str] = set()
    parsed_flocks: list[dict[str, object]] = []

    for row_number, row in flock_rows:
        farm_code = _import_text(row.get("Farm Code"))
        shed_code = _import_text(row.get("Shed Code"))
        flock_code = _import_text(row.get("Flock Code"))
        module = _import_text(row.get("Module"))

        if not farm_code or not shed_code or not flock_code:
            errors.append(
                f"Flocks row {row_number}: Farm Code, Shed Code and "
                "Flock Code are required."
            )
            continue

        if module and module.lower() != "broilers":
            warnings.append(
                f"Flocks row {row_number}: module '{module}' was "
                "skipped; this importer currently creates broiler "
                "flocks only."
            )
            continue

        shed_lookup_key = (farm_code.lower(), shed_code.lower())
        if (
            shed_lookup_key not in workbook_shed_keys
            and shed_lookup_key not in shed_by_key
        ):
            errors.append(
                f"Flocks row {row_number}: shed "
                f"'{farm_code}/{shed_code}' was not found."
            )
            continue

        code_key = flock_code.lower()
        if code_key in workbook_flock_codes:
            errors.append(
                f"Flocks row {row_number}: duplicate Flock Code "
                f"'{flock_code}'."
            )
            continue
        workbook_flock_codes.add(code_key)

        placement_date = _import_date(
            row.get("Placement Date"),
            "Placement Date",
            row_number,
            errors,
        )
        placed_birds = _import_int(
            row.get("Placed Birds"),
            "Placed Birds",
            row_number,
            errors,
        )
        if placement_date is None or placed_birds is None:
            continue
        if placed_birds <= 0:
            errors.append(
                f"Flocks row {row_number}: Placed Birds must be "
                "greater than zero."
            )
            continue

        planned_end = _import_date(
            row.get("Planned Processing/Transfer Date"),
            "Planned Processing/Transfer Date",
            row_number,
            errors,
        )
        growout_days = (
            max(1, (planned_end - placement_date).days)
            if planned_end
            else 42
        )
        status = _import_text(row.get("Status")) or "Active"
        notes = _import_text(row.get("Notes"))
        existing = plan_by_code.get(code_key)

        if existing is None:
            actions["flocks"]["create"] += 1
        else:
            changed = (
                existing.placement_date != placement_date
                or int(existing.planned_birds or 0) != placed_birds
                or _import_text(existing.status) != status
                or _import_text(existing.notes) != notes
            )
            if changed and allow_updates:
                actions["flocks"]["update"] += 1
            elif changed:
                actions["flocks"]["unchanged"] += 1
                warnings.append(
                    f"Flocks row {row_number}: '{flock_code}' exists "
                    "and differs; enable Allow updates to change it."
                )
            else:
                actions["flocks"]["unchanged"] += 1

        parsed_flocks.append({
            "row": row_number,
            "farm_code": farm_code,
            "shed_code": shed_code,
            "flock_code": flock_code,
            "breed": _import_text(row.get("Breed")) or None,
            "placement_date": placement_date,
            "placed_birds": placed_birds,
            "growout_days": growout_days,
            "status": status,
            "notes": notes,
            "existing": existing,
        })

    parsed_standards: list[dict[str, object]] = []
    standard_codes: set[str] = set()

    for row_number, row in standard_rows:
        standard_code = (
            _import_text(row.get("Standard Code"))
            .upper()
            .replace(" ", "_")
        )
        breed = _import_text(row.get("Breed"))
        age_day = _import_int(
            row.get("Age Day"),
            "Age Day",
            row_number,
            errors,
        )
        bodyweight_g = _import_float(
            row.get("Bodyweight g"),
            "Bodyweight g",
            row_number,
            errors,
        )
        daily_feed = _import_float(
            row.get("Daily Feed g/bird"),
            "Daily Feed g/bird",
            row_number,
            errors,
        )
        livability = _import_float(
            row.get("Target Livability %"),
            "Target Livability %",
            row_number,
            errors,
        )

        if not standard_code or not breed:
            errors.append(
                f"Breed Standard row {row_number}: Standard Code "
                "and Breed are required."
            )
            continue
        if age_day is None or bodyweight_g is None:
            continue

        standard_codes.add(standard_code)
        parsed_standards.append({
            "row": row_number,
            "standard_code": standard_code,
            "standard_name": f"{breed} Broiler Standard",
            "breed": breed,
            "age_day": age_day,
            "body_weight_g": bodyweight_g,
            "feed_avg_g_bird_day": daily_feed,
            "liveability_pct": livability,
        })

    if len(standard_codes) > 1:
        errors.append(
            "The Breed Standard sheet must contain only one "
            "Standard Code per workbook."
        )

    existing_standard_rows: list[PerformanceStandard] = []
    active_standard_code = (
        next(iter(standard_codes)) if standard_codes else None
    )

    if active_standard_code:
        existing_standard_rows = (
            db.query(PerformanceStandard)
            .filter(
                PerformanceStandard.standard_code
                == active_standard_code,
                PerformanceStandard.standard_type == "Breed",
                PerformanceStandard.company_id.is_(None),
            )
            .all()
        )

        if not existing_standard_rows:
            actions["standards"]["create"] = len(parsed_standards)
        elif allow_updates:
            actions["standards"]["update"] = len(parsed_standards)
        else:
            actions["standards"]["unchanged"] = len(
                existing_standard_rows
            )
            warnings.append(
                f"Breed standard '{active_standard_code}' already "
                "exists. Enable Allow updates to replace it."
            )

    existing_performance = (
        db.query(BroilerDailyPerformance)
        .filter(BroilerDailyPerformance.company_id == company_id)
        .all()
    )
    perf_by_key = {
        (entry.placement_plan_id, entry.entry_date): entry
        for entry in existing_performance
    }
    parsed_performance: list[dict[str, object]] = []
    workbook_perf_keys: set[tuple[str, date]] = set()

    for row_number, row in performance_rows:
        flock_code = _import_text(row.get("Flock Code"))
        entry_date = _import_date(
            row.get("Entry Date"),
            "Entry Date",
            row_number,
            errors,
        )

        if not flock_code or entry_date is None:
            errors.append(
                f"Daily Performance row {row_number}: Flock Code "
                "and Entry Date are required."
            )
            continue

        code_key = flock_code.lower()
        if (
            code_key not in workbook_flock_codes
            and code_key not in plan_by_code
        ):
            errors.append(
                f"Daily Performance row {row_number}: Flock Code "
                f"'{flock_code}' was not found."
            )
            continue

        workbook_key = (code_key, entry_date)
        if workbook_key in workbook_perf_keys:
            errors.append(
                f"Daily Performance row {row_number}: duplicate "
                f"entry for '{flock_code}' on {entry_date}."
            )
            continue
        workbook_perf_keys.add(workbook_key)

        age_days = _import_int(
            row.get("Age Days"),
            "Age Days",
            row_number,
            errors,
        )
        opening = _import_int(
            row.get("Opening Birds"),
            "Opening Birds",
            row_number,
            errors,
        )
        mortality = _import_int(
            row.get("Mortality Birds"),
            "Mortality Birds",
            row_number,
            errors,
        ) or 0
        culls = _import_int(
            row.get("Cull Birds"),
            "Cull Birds",
            row_number,
            errors,
        ) or 0
        closing = _import_int(
            row.get("Closing Birds"),
            "Closing Birds",
            row_number,
            errors,
        )
        feed_kg = _import_float(
            row.get("Feed kg"),
            "Feed kg",
            row_number,
            errors,
        )
        water_l = _import_float(
            row.get("Water L"),
            "Water L",
            row_number,
            errors,
        )
        bodyweight = _import_float(
            row.get("Bodyweight kg"),
            "Bodyweight kg",
            row_number,
            errors,
        )
        notes = _import_text(row.get("Comments"))

        existing_plan = plan_by_code.get(code_key)
        existing_entry = (
            perf_by_key.get((existing_plan.id, entry_date))
            if existing_plan
            else None
        )

        if existing_entry is None:
            actions["performance"]["create"] += 1
        else:
            changed = (
                int(existing_entry.opening_birds or 0)
                != int(opening or 0)
                or int(existing_entry.mortality_birds or 0)
                != mortality
                or int(existing_entry.cull_birds or 0) != culls
                or float(existing_entry.feed_kg or 0)
                != float(feed_kg or 0)
                or float(existing_entry.water_litres or 0)
                != float(water_l or 0)
                or float(existing_entry.avg_weight_kg or 0)
                != float(bodyweight or 0)
            )
            if changed and allow_updates:
                actions["performance"]["update"] += 1
            else:
                actions["performance"]["unchanged"] += 1

        parsed_performance.append({
            "row": row_number,
            "flock_code": flock_code,
            "entry_date": entry_date,
            "age_days": age_days,
            "opening_birds": opening,
            "mortality_birds": mortality,
            "cull_birds": culls,
            "closing_birds": closing,
            "feed_kg": feed_kg,
            "water_litres": water_l,
            "avg_weight_kg": bodyweight,
            "notes": notes,
            "existing": existing_entry,
        })

    result = {
        "company": {
            "id": company.id,
            "name": (
                getattr(company, "company_name", None)
                or getattr(company, "name", None)
                or f"Company {company.id}"
            ),
        },
        "filename": filename,
        "mode": "commit" if commit else "preview",
        "allow_updates": allow_updates,
        "actions": actions,
        "errors": errors,
        "warnings": warnings,
        "committed": False,
    }

    if errors or not commit:
        return result

    try:
        farm_objects: dict[str, BroilerFarm] = dict(farm_by_code)

        for item in parsed_farms:
            existing = item["existing"]
            if existing is None:
                existing = BroilerFarm(
                    company_id=company_id,
                    farm_code=item["farm_code"],
                    farm_name=item["farm_name"],
                    active=item["active"],
                )
                db.add(existing)
                db.flush()
            elif allow_updates:
                existing.farm_name = item["farm_name"]
                existing.active = item["active"]

            farm_objects[str(item["farm_code"]).lower()] = existing

        shed_objects: dict[
            tuple[str, str],
            BroilerShed,
        ] = dict(shed_by_key)

        for item in parsed_sheds:
            farm = farm_objects[str(item["farm_code"]).lower()]
            key = (
                str(item["farm_code"]).lower(),
                str(item["shed_code"]).lower(),
            )
            existing = item["existing"]

            if existing is None:
                existing = BroilerShed(
                    company_id=company_id,
                    farm_id=farm.id,
                    shed_code=item["shed_code"],
                    shed_name=item["shed_name"],
                    floor_area_m2=item["floor_area_m2"],
                    default_density_kg_m2=32.0,
                    default_target_lw_kg=2.5,
                    default_growout_days=42,
                    active=item["active"],
                )
                db.add(existing)
                db.flush()
            elif allow_updates:
                existing.farm_id = farm.id
                existing.shed_name = item["shed_name"]
                existing.floor_area_m2 = item["floor_area_m2"]
                existing.active = item["active"]

            shed_objects[key] = existing

        plan_objects: dict[str, BroilerPlacementPlan] = dict(
            plan_by_code
        )

        for item in parsed_flocks:
            key = (
                str(item["farm_code"]).lower(),
                str(item["shed_code"]).lower(),
            )
            farm = farm_objects[str(item["farm_code"]).lower()]
            shed = shed_objects[key]
            existing = item["existing"]

            if existing is None:
                existing = BroilerPlacementPlan(
                    company_id=company_id,
                    farm_id=farm.id,
                    shed_id=shed.id,
                    cycle_code=item["flock_code"],
                    placement_date=item["placement_date"],
                    planned_birds=item["placed_birds"],
                    target_density_kg_m2=(
                        shed.default_density_kg_m2
                    ),
                    target_lw_kg=shed.default_target_lw_kg,
                    growout_days=item["growout_days"],
                    chick_allowance_pct=1.5,
                    notes=item["notes"],
                    status=item["status"],
                    last_saved_by=current_user.full_name,
                    last_saved_at=datetime.utcnow(),
                )
                db.add(existing)
                db.flush()
            elif allow_updates:
                existing = bmp_lock_lifecycle(db, current_user, existing, models.BroilerPlacementPlan)
                if existing.bmp_snapshot or existing.bmp_activity_state:
                    raise HTTPException(409, "Master import cannot amend a BMP-assigned broiler flock; review it separately")
                existing.farm_id = farm.id
                existing.shed_id = shed.id
                existing.placement_date = item["placement_date"]
                existing.planned_birds = item["placed_birds"]
                existing.growout_days = item["growout_days"]
                existing.notes = item["notes"]
                existing.status = item["status"]
                existing.last_saved_by = current_user.full_name
                existing.last_saved_at = datetime.utcnow()

            plan_objects[
                str(item["flock_code"]).lower()
            ] = existing

        if parsed_standards and (
            not existing_standard_rows or allow_updates
        ):
            if existing_standard_rows:
                (
                    db.query(PerformanceStandard)
                    .filter(
                        PerformanceStandard.standard_code
                        == active_standard_code,
                        PerformanceStandard.standard_type == "Breed",
                        PerformanceStandard.company_id.is_(None),
                    )
                    .delete(synchronize_session=False)
                )

            now = datetime.utcnow()
            for item in parsed_standards:
                db.add(
                    PerformanceStandard(
                        company_id=None,
                        standard_code=item["standard_code"],
                        standard_name=item["standard_name"],
                        standard_type="Breed",
                        module="Broilers",
                        species="Chicken",
                        breed=item["breed"],
                        phase="Growout",
                        age_day=item["age_day"],
                        age_week=None,
                        body_weight_g=item["body_weight_g"],
                        feed_avg_g_bird_day=(
                            item["feed_avg_g_bird_day"]
                        ),
                        liveability_pct=item["liveability_pct"],
                        source_file=filename,
                        active=True,
                        created_at=now,
                        updated_at=now,
                        imported_by=current_user.full_name,
                    )
                )

        for item in parsed_performance:
            plan = plan_objects[
                str(item["flock_code"]).lower()
            ]
            existing = item["existing"]

            if existing is None:
                existing = BroilerDailyPerformance(
                    company_id=company_id,
                    placement_plan_id=plan.id,
                    entry_date=item["entry_date"],
                )
                db.add(existing)
            elif not allow_updates:
                continue

            existing.age_days = item["age_days"]
            existing.opening_birds = item["opening_birds"]
            existing.mortality_front = 0
            existing.mortality_middle = 0
            existing.mortality_back = 0
            existing.mortality_other = item["mortality_birds"]
            existing.cull_legs = 0
            existing.cull_runts = 0
            existing.cull_beak = 0
            existing.cull_other = item["cull_birds"]
            existing.closing_birds = item["closing_birds"]
            existing.feed_kg = item["feed_kg"]
            existing.water_litres = item["water_litres"]
            existing.avg_weight_kg = item["avg_weight_kg"]
            existing.notes = item["notes"]
            existing.last_saved_by = current_user.full_name
            existing.last_saved_at = datetime.utcnow()
            recalculate_daily_performance_entry(existing)

        db.commit()
        result["committed"] = True
        return result

    except Exception as exc:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Import failed and was rolled back: {exc}",
        )
# ---------------------------------------------------------------------
# Commercial Rearing Flock Register
# ---------------------------------------------------------------------


def _layer_rearing_age_weeks(
    flock: models.LayerRearingFlock,
) -> float | None:
    """
    Calculate flock age using hatch date where available.

    Placement date is used as a fallback so older records without a
    hatch date can still display an age.
    """
    start_date = flock.hatch_date or flock.placement_date

    if start_date is None:
        return None

    return round((date.today() - start_date).days / 7, 2)


def _layer_rearing_days_to_transfer(
    flock: models.LayerRearingFlock,
) -> int | None:
    if flock.planned_transfer_date is None:
        return None

    return (flock.planned_transfer_date - date.today()).days


def _layer_rearing_transfer_readiness(
    flock: models.LayerRearingFlock,
    days_to_transfer: int | None,
) -> str:
    status = (flock.status or "").strip().lower()

    if status == "transferred":
        return "Transferred"

    if status == "closed":
        return "Closed"

    if days_to_transfer is None:
        return "Not assessed"

    if days_to_transfer < 0:
        return "Review required"

    if days_to_transfer <= 7:
        return "Ready for transfer"

    if days_to_transfer <= 14:
        return "Review required"

    return "Not assessed"


def build_layer_rearing_flock_response(
    flock: models.LayerRearingFlock,
) -> LayerRearingFlockOut:
    days_to_transfer = _layer_rearing_days_to_transfer(flock)

    return LayerRearingFlockOut(
        bmp_name=(flock.bmp_snapshot or {}).get("name"),
        bmp_version=(flock.bmp_snapshot or {}).get("version"),
        bmp_version_id=(flock.bmp_snapshot or {}).get("id"),
        id=flock.id,
        company_id=flock.company_id,
        farm_id=flock.farm_id,
        shed_id=flock.shed_id,
        farm_name=(
            flock.farm.farm_name
            if flock.farm is not None
            else ""
        ),
        shed_name=(
            flock.shed.shed_name
            if flock.shed is not None
            else ""
        ),
        destination_farm_id=flock.destination_farm_id,
        destination_shed_id=flock.destination_shed_id,
        destination_farm_name=(
            flock.destination_farm.farm_name
            if flock.destination_farm is not None
            else None
        ),
        destination_shed_name=(
            flock.destination_shed.shed_name
            if flock.destination_shed is not None
            else None
        ),
        flock_code=flock.flock_code,
        breed=flock.breed,
        hatch_date=flock.hatch_date,
        placement_date=flock.placement_date,
        birds_placed=flock.birds_placed,
        planned_transfer_date=flock.planned_transfer_date,
        actual_transfer_date=flock.actual_transfer_date,
        birds_transferred=flock.birds_transferred,
        transfer_notes=flock.transfer_notes,
        transferred_by=flock.transferred_by,
        transferred_at=flock.transferred_at,
        commercial_layer_flock_id=(
            flock.commercial_layer_flock.id
            if getattr(flock, "commercial_layer_flock", None)
            else None
        ),
        current_age_weeks=_layer_rearing_age_weeks(flock),

        # These fields will later be driven by the shared Daily House Card.
        # Until daily rearing performance is connected, birds placed is the
        # best available opening position and performance variances remain
        # unassessed.
        current_birds=flock.birds_placed,
        cumulative_mortality_pct=None,
        bodyweight_variance_pct=None,

        days_to_transfer=days_to_transfer,
        transfer_readiness=_layer_rearing_transfer_readiness(
            flock,
            days_to_transfer,
        ),
        status=flock.status,
        notes=flock.notes,
        last_saved_by=flock.last_saved_by,
        last_saved_at=flock.last_saved_at,
    )


def _get_layer_rearing_flock(
    db: Session,
    flock_id: int,
) -> models.LayerRearingFlock:
    flock = (
        db.query(models.LayerRearingFlock)
        .options(
            joinedload(models.LayerRearingFlock.farm),
            joinedload(models.LayerRearingFlock.shed),
            joinedload(models.LayerRearingFlock.destination_farm),
            joinedload(models.LayerRearingFlock.destination_shed),
            joinedload(models.LayerRearingFlock.commercial_layer_flock),
        )
        .filter(models.LayerRearingFlock.id == flock_id)
        .first()
    )

    if flock is None:
        raise HTTPException(
            status_code=404,
            detail="Commercial Rearing flock not found",
        )

    return flock


def _validate_layer_rearing_location(
    db: Session,
    current_user: models.AppUser,
    company_id: int,
    farm_id: int,
    shed_id: int,
    *,
    require_user_farm_access: bool,
    location_label: str,
) -> tuple[BroilerFarm, BroilerShed]:
    farm = (
        db.query(BroilerFarm)
        .filter(
            BroilerFarm.id == farm_id,
            BroilerFarm.company_id == company_id,
            BroilerFarm.active == True,
        )
        .first()
    )

    if farm is None:
        raise HTTPException(
            status_code=404,
            detail=f"{location_label} farm was not found or is inactive",
        )

    if (
        require_user_farm_access
        and not access.user_has_farm_access(
            db,
            current_user,
            farm.id,
        )
    ):
        raise HTTPException(
            status_code=403,
            detail=f"You do not have access to the {location_label.lower()} farm",
        )

    shed = (
        db.query(BroilerShed)
        .filter(
            BroilerShed.id == shed_id,
            BroilerShed.company_id == company_id,
            BroilerShed.farm_id == farm.id,
            BroilerShed.active == True,
        )
        .first()
    )

    if shed is None:
        raise HTTPException(
            status_code=400,
            detail=(
                f"The selected {location_label.lower()} shed does not "
                "belong to the selected farm and company, or is inactive."
            ),
        )

    return farm, shed


def _validate_layer_rearing_destination(
    db: Session,
    current_user: models.AppUser,
    company_id: int,
    destination_farm_id: int | None,
    destination_shed_id: int | None,
) -> tuple[int | None, int | None]:
    if destination_farm_id is None and destination_shed_id is None:
        return None, None

    if destination_farm_id is None or destination_shed_id is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "Destination farm and destination shed must either both "
                "be selected or both be blank."
            ),
        )

    _validate_layer_rearing_location(
        db,
        current_user,
        company_id,
        destination_farm_id,
        destination_shed_id,
        require_user_farm_access=False,
        location_label="Destination",
    )

    return destination_farm_id, destination_shed_id


@app.get(
    "/api/layers/rearing/flocks",
    response_model=list[LayerRearingFlockOut],
)
def list_layer_rearing_flocks(
    company_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(models.LayerRearingFlock)
        .options(
            joinedload(models.LayerRearingFlock.farm),
            joinedload(models.LayerRearingFlock.shed),
            joinedload(models.LayerRearingFlock.destination_farm),
            joinedload(models.LayerRearingFlock.destination_shed),
        )
        .filter(
            models.LayerRearingFlock.company_id
            == resolved_company_id
        )
    )

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id
                == current_user.id
            )
        )

        query = query.filter(
            models.LayerRearingFlock.farm_id.in_(
                permitted_farm_ids
            )
        )

    flocks = (
        query
        .order_by(
            models.LayerRearingFlock.placement_date.desc(),
            models.LayerRearingFlock.id.desc(),
        )
        .all()
    )

    return [
        build_layer_rearing_flock_response(flock)
        for flock in flocks
    ]


@app.post(
    "/api/layers/rearing/flocks",
    response_model=LayerRearingFlockOut,
)
def create_layer_rearing_flock(
    payload: LayerRearingFlockCreate,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (current_user.is_global_admin or current_user.is_company_admin):
        raise HTTPException(403, "Administrator access required for flock management")

    resolved_company_id = resolve_company_id(
        current_user,
        payload.company_id,
    )

    flock_code = payload.flock_code.strip()

    if not flock_code:
        raise HTTPException(
            status_code=400,
            detail="Flock code is required",
        )

    _validate_layer_rearing_location(
        db,
        current_user,
        resolved_company_id,
        payload.farm_id,
        payload.shed_id,
        require_user_farm_access=True,
        location_label="Rearing",
    )

    destination_farm_id, destination_shed_id = (
        _validate_layer_rearing_destination(
            db,
            current_user,
            resolved_company_id,
            payload.destination_farm_id,
            payload.destination_shed_id,
        )
    )

    duplicate = (
        db.query(models.LayerRearingFlock)
        .filter(
            models.LayerRearingFlock.company_id
            == resolved_company_id,
            models.LayerRearingFlock.flock_code
            == flock_code,
        )
        .first()
    )

    if duplicate is not None:
        raise HTTPException(
            status_code=400,
            detail="Flock code already exists for this company",
        )

    flock = models.LayerRearingFlock(
        company_id=resolved_company_id,
        farm_id=payload.farm_id,
        shed_id=payload.shed_id,
        destination_farm_id=destination_farm_id,
        destination_shed_id=destination_shed_id,
        flock_code=flock_code,
        breed=payload.breed.strip() if payload.breed else None,
        hatch_date=payload.hatch_date,
        placement_date=payload.placement_date,
        birds_placed=payload.birds_placed,
        planned_transfer_date=payload.planned_transfer_date,
        status=payload.status.strip() or "Draft",
        notes=payload.notes.strip() if payload.notes else "",
        last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow(),
    )

    initial_layer_bmp(db, current_user, flock, "Commercial Rearing", payload.bmp_version_id)
    db.add(flock)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Flock code already exists for this company",
        )

    return build_layer_rearing_flock_response(
        _get_layer_rearing_flock(db, flock.id)
    )


@app.post(
    "/api/layers/rearing/flocks/new-row",
    response_model=LayerRearingFlockOut,
)
def create_layer_rearing_flock_new_row(
    company_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (current_user.is_global_admin or current_user.is_company_admin):
        raise HTTPException(403, "Administrator access required for flock management")

    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(BroilerShed)
        .join(
            BroilerFarm,
            BroilerFarm.id == BroilerShed.farm_id,
        )
        .filter(
            BroilerShed.company_id == resolved_company_id,
            BroilerShed.active == True,
            BroilerFarm.company_id == resolved_company_id,
            BroilerFarm.active == True,
            BroilerFarm.farm_type == "layer_rearing",
        )
    )

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id
                == current_user.id
            )
        )

        query = query.filter(
            BroilerShed.farm_id.in_(permitted_farm_ids)
        )

    shed = (
        query
        .order_by(
            BroilerFarm.farm_name.asc(),
            BroilerShed.shed_name.asc(),
        )
        .first()
    )

    if shed is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "No active Commercial Rearing sheds are available for "
                "this user and company. Create or classify a farm as "
                "'layer_rearing' first."
            ),
        )

    existing_count = (
        db.query(models.LayerRearingFlock)
        .filter(
            models.LayerRearingFlock.company_id
            == resolved_company_id
        )
        .count()
    )

    next_number = existing_count + 1
    flock_code = f"LR-NEW-{next_number:03d}"

    while (
        db.query(models.LayerRearingFlock)
        .filter(
            models.LayerRearingFlock.company_id
            == resolved_company_id,
            models.LayerRearingFlock.flock_code
            == flock_code,
        )
        .first()
        is not None
    ):
        next_number += 1
        flock_code = f"LR-NEW-{next_number:03d}"

    flock = models.LayerRearingFlock(
        company_id=resolved_company_id,
        farm_id=shed.farm_id,
        shed_id=shed.id,
        destination_farm_id=None,
        destination_shed_id=None,
        flock_code=flock_code,
        breed=None,
        hatch_date=None,
        placement_date=None,
        birds_placed=None,
        planned_transfer_date=None,
        status="Draft",
        notes="",
        last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow(),
    )

    db.add(flock)
    db.commit()

    return build_layer_rearing_flock_response(
        _get_layer_rearing_flock(db, flock.id)
    )


# Administrator-only amendments to layer flock master records.
# Operational data and completed BMP activities are deliberately not rewritten here.
def validate_layer_flock_amendment(db, flock, kind, data, reason, expected):
    if not reason or not reason.strip() or len(reason.strip()) > 1000:
        raise HTTPException(422, "An amendment reason (1–1000 characters) is required")
    if expected != flock.last_saved_at:
        raise HTTPException(409, "Flock has changed. Reload before editing.")
    changed = {key for key, value in data.items() if getattr(flock, key) != value}
    rear = kind == "rearing"
    placement = "placement_date" if rear else "housed_date"
    birds = "birds_placed" if rear else "birds_housed"
    end = "planned_transfer_date" if rear else "planned_depletion_date"
    critical = {"hatch_date", placement, birds, "breed", "farm_id", "shed_id"}
    linked = bool(flock.actual_transfer_date or flock.commercial_layer_flock) if rear else bool(flock.source_rearing_flock_id)
    closed = (flock.status or "").strip().lower() in {"transferred", "depleted", "closed", "cancelled", "canceled"}
    if closed and changed - {"notes"}:
        raise HTTPException(409, "Closed or transferred flocks can only have notes amended here")
    if changed & critical:
        daily_model = models.LayerRearingDailyPerformance if rear else models.CommercialLayerDailyPerformance
        recorded = db.query(daily_model.id).filter(daily_model.flock_id == flock.id, daily_model.company_id == flock.company_id).first()
        if recorded or linked or flock.bmp_activity_state:
            raise HTTPException(409, "This correction affects recorded production, a transfer or an activated BMP. A historical reconciliation is required; no changes saved.")
    if linked and changed & {"destination_farm_id", "destination_shed_id"}:
        raise HTTPException(409, "A completed transfer cannot be changed here")
    if changed & {"hatch_date", placement, end}:
        hatch, placed, planned = (data.get(k, getattr(flock, k)) for k in ("hatch_date", placement, end))
        if not hatch or not placed or hatch > placed or (planned and planned < placed):
            raise HTTPException(422, "Dates must follow hatch, placement/housing, then planned transfer/depletion")
    if birds in changed and (data[birds] is None or data[birds] <= 0):
        raise HTTPException(422, "Bird count must be a positive whole number")
    if "status" in changed:
        allowed = {"draft", "planned", "placed", "growing", "transfer due", "closed"} if rear else {"draft", "planned", "housed", "active", "depletion due", "depleted", "closed"}
        if (data["status"] or "").strip().lower() not in allowed:
            raise HTTPException(422, "Invalid flock status")
        if (data["status"] or "").strip().lower() in {"draft", "planned"} and (flock.bmp_activity_state or bmp_operational_open(flock)):
            raise HTTPException(409, "An operational flock cannot be returned to draft/planned")
    if changed & {"farm_id", "shed_id"}:
        # Physical moves need the lifecycle workflow, not an identity edit.
        raise HTTPException(409, "Farm and shed amendments require a separate movement review")


def record_layer_flock_amendment(db, user, flock, kind, data, reason):
    def serial(value):
        return value.isoformat() if isinstance(value, (date, datetime)) else value
    changes = {key: {"previous": serial(getattr(flock, key)), "new": serial(value)}
               for key, value in data.items() if getattr(flock, key) != value}
    if changes:
        db.add(models.LayerFlockAmendment(company_id=flock.company_id, flock_id=flock.id,
            kind=kind, flock_code=flock.flock_code, admin_user_id=user.id, admin_name=user.full_name,
            reason=reason.strip(), changes=changes, created_at=datetime.utcnow()))


@app.get("/api/layers/{kind}/flocks/{flock_id}/amendments")
def list_layer_flock_amendments(kind: str, flock_id: int, company_id: int,
        current_user: models.AppUser = Depends(get_current_user), db: Session = Depends(get_db)):
    flock, _ = layer_bmp_target(db, current_user, company_id, kind, flock_id)
    rows = db.query(models.LayerFlockAmendment).filter_by(company_id=flock.company_id, kind=kind, flock_id=flock.id).order_by(models.LayerFlockAmendment.id.desc()).limit(100).all()
    return [{"id": row.id, "admin_name": row.admin_name, "reason": row.reason, "changes": row.changes,
             "created_at": row.created_at.isoformat() + "Z"} for row in rows]


@app.patch(
    "/api/layers/rearing/flocks/{flock_id}",
    response_model=LayerRearingFlockOut,
)
def update_layer_rearing_flock(
    flock_id: int,
    payload: LayerRearingFlockPatch,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (current_user.is_global_admin or current_user.is_company_admin):
        raise HTTPException(403, "Administrator access required to amend a flock")

    flock = _get_layer_rearing_flock(db, flock_id)

    if (
        not current_user.is_global_admin
        and flock.company_id != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this company",
        )

    if not access.user_has_farm_access(
        db,
        current_user,
        flock.farm_id,
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this rearing farm",
        )

    bmp_company(db, current_user, flock.company_id, "Commercial Rearing")
    flock = bmp_lock_lifecycle(db, current_user, flock, models.LayerRearingFlock)

    data = payload.model_dump(exclude_unset=True)

    reason = data.pop("amendment_reason", None)
    expected = data.pop("expected_last_saved_at", None)
    validate_layer_flock_amendment(db, flock, "rearing", data, reason, expected)

    if flock.bmp_activity_state and "hatch_date" in data and data["hatch_date"] != flock.hatch_date:
        raise HTTPException(409, "Hatch date cannot change after BMP activities are activated")

    target_farm_id = data.get("farm_id", flock.farm_id)
    target_shed_id = data.get("shed_id", flock.shed_id)

    _validate_layer_rearing_location(
        db,
        current_user,
        flock.company_id,
        target_farm_id,
        target_shed_id,
        require_user_farm_access=True,
        location_label="Rearing",
    )

    destination_farm_id = data.get(
        "destination_farm_id",
        flock.destination_farm_id,
    )
    destination_shed_id = data.get(
        "destination_shed_id",
        flock.destination_shed_id,
    )

    destination_farm_id, destination_shed_id = (
        _validate_layer_rearing_destination(
            db,
            current_user,
            flock.company_id,
            destination_farm_id,
            destination_shed_id,
        )
    )

    if "flock_code" in data:
        flock_code = (data["flock_code"] or "").strip()

        if not flock_code:
            raise HTTPException(
                status_code=400,
                detail="Flock code is required",
            )

        duplicate = (
            db.query(models.LayerRearingFlock)
            .filter(
                models.LayerRearingFlock.company_id
                == flock.company_id,
                models.LayerRearingFlock.flock_code
                == flock_code,
                models.LayerRearingFlock.id != flock.id,
            )
            .first()
        )

        if duplicate is not None:
            raise HTTPException(
                status_code=400,
                detail="Flock code already exists for this company",
            )

        data["flock_code"] = flock_code

    if "breed" in data:
        data["breed"] = (
            data["breed"].strip()
            if data["breed"]
            else None
        )

    if "status" in data:
        if (data["status"] or "").strip().lower() == "transferred":
            raise HTTPException(
                status_code=400,
                detail=(
                    "Use Transfer selected flock to complete a transfer. "
                    "The status cannot be manually changed to Transferred."
                ),
            )

        data["status"] = (
            data["status"].strip()
            if data["status"]
            else "Draft"
        )

    if "notes" in data:
        data["notes"] = (
            data["notes"].strip()
            if data["notes"]
            else ""
        )

    data["farm_id"] = target_farm_id
    data["shed_id"] = target_shed_id
    data["destination_farm_id"] = destination_farm_id
    data["destination_shed_id"] = destination_shed_id

    record_layer_flock_amendment(db, current_user, flock, "rearing", data, reason)
    for field, value in data.items():
        setattr(flock, field, value)

    bmp_auto_sync(flock, current_user)

    flock.last_saved_by = current_user.full_name
    flock.last_saved_at = datetime.utcnow()

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=400,
            detail="Flock code already exists for this company",
        )

    return build_layer_rearing_flock_response(
        _get_layer_rearing_flock(db, flock.id)
    )


@app.delete("/api/layers/rearing/flocks/{flock_id}")
def delete_layer_rearing_flock(
    flock_id: int,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (current_user.is_global_admin or current_user.is_company_admin):
        raise HTTPException(403, "Administrator access required for flock management")

    flock = _get_layer_rearing_flock(db, flock_id)

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )

    if (
        not current_user.is_global_admin
        and flock.company_id != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this company",
        )

    if not access.user_has_farm_access(
        db,
        current_user,
        flock.farm_id,
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this rearing farm",
        )

    flock = bmp_lock_lifecycle(db, current_user, flock, models.LayerRearingFlock)

    if (flock.status or "").strip().lower() not in {
        "draft",
        "planned",
    }:
        raise HTTPException(
            status_code=400,
            detail=(
                "Only Draft or Planned flocks can be deleted. "
                "Use Transferred or Closed for operational history."
            ),
        )

    deleted_id = flock.id
    deleted_code = flock.flock_code

    if flock.bmp_activity_state:
        raise HTTPException(409, "Close this flock to preserve its BMP activity audit history")

    db.delete(flock)
    db.commit()

    return {
        "deleted": True,
        "id": deleted_id,
        "flock_code": deleted_code,
    }


# ---------------------------------------------------------------------
# Breeder Rearing Flock Register
# ---------------------------------------------------------------------

def _get_breeder_rearing_flock(db: Session, flock_id: int):
    flock = (
        db.query(models.BreederRearingFlock)
        .options(
            joinedload(models.BreederRearingFlock.farm),
            joinedload(models.BreederRearingFlock.shed),
            joinedload(models.BreederRearingFlock.destination_farm),
            joinedload(models.BreederRearingFlock.destination_shed),
            joinedload(models.BreederRearingFlock.production_flock),
        )
        .filter(models.BreederRearingFlock.id == flock_id)
        .first()
    )
    if flock is None:
        raise HTTPException(status_code=404, detail="Breeder Rearing flock not found")
    return flock

def _validate_breeder_rearing_location(
    db: Session, current_user: models.AppUser, company_id: int,
    farm_id: int, shed_id: int, required_type: str, require_access: bool, label: str,
):
    farm = (
        db.query(BroilerFarm)
        .filter(
            BroilerFarm.id == farm_id,
            BroilerFarm.company_id == company_id,
            BroilerFarm.active == True,
            BroilerFarm.farm_type == required_type,
        )
        .first()
    )
    if farm is None:
        raise HTTPException(status_code=400, detail=f"{label} farm has the wrong farm type or is inactive")
    if require_access and not access.user_has_farm_access(db, current_user, farm.id):
        raise HTTPException(status_code=403, detail=f"You do not have access to the {label.lower()} farm")
    shed = (
        db.query(BroilerShed)
        .filter(
            BroilerShed.id == shed_id,
            BroilerShed.company_id == company_id,
            BroilerShed.farm_id == farm.id,
            BroilerShed.active == True,
        )
        .first()
    )
    if shed is None:
        raise HTTPException(status_code=400, detail=f"The selected {label.lower()} shed does not belong to the selected farm")
    return farm, shed

def _breeder_rearing_response(flock):
    females = int(flock.female_birds or 0)
    males = int(flock.male_birds or 0)
    start_date = flock.hatch_date or flock.placement_date
    age_weeks = round((date.today() - start_date).days / 7, 2) if start_date else None
    days_to_transfer = (flock.planned_transfer_date - date.today()).days if flock.planned_transfer_date else None
    male_ratio = round((males / females) * 100, 2) if females > 0 else None
    return BreederRearingFlockOut(
        id=flock.id, company_id=flock.company_id,
        farm_id=flock.farm_id, shed_id=flock.shed_id,
        farm_name=flock.farm.farm_name if flock.farm else "",
        shed_name=flock.shed.shed_name if flock.shed else "",
        destination_farm_id=flock.destination_farm_id,
        destination_shed_id=flock.destination_shed_id,
        destination_farm_name=flock.destination_farm.farm_name if flock.destination_farm else None,
        destination_shed_name=flock.destination_shed.shed_name if flock.destination_shed else None,
        flock_code=flock.flock_code, breed=flock.breed,
        hatch_date=flock.hatch_date, placement_date=flock.placement_date,
        female_birds=flock.female_birds, male_birds=flock.male_birds,
        total_birds=females + males, male_ratio_pct=male_ratio,
        planned_transfer_date=flock.planned_transfer_date,
        actual_transfer_date=flock.actual_transfer_date,
        females_transferred=flock.females_transferred,
        males_transferred=flock.males_transferred,
        transfer_notes=flock.transfer_notes,
        transferred_by=flock.transferred_by,
        transferred_at=flock.transferred_at,
        production_flock_id=(
            flock.production_flock.id
            if getattr(flock, "production_flock", None)
            else None
        ),
        current_age_weeks=age_weeks, days_to_transfer=days_to_transfer,
        status=flock.status, notes=flock.notes,
        last_saved_by=flock.last_saved_by, last_saved_at=flock.last_saved_at,
    )

@app.get("/api/breeders/rearing/flocks", response_model=list[BreederRearingFlockOut])
def list_breeder_rearing_flocks(
    company_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(current_user, company_id)
    query = (
        db.query(models.BreederRearingFlock)
        .options(
            joinedload(models.BreederRearingFlock.farm),
            joinedload(models.BreederRearingFlock.shed),
            joinedload(models.BreederRearingFlock.destination_farm),
            joinedload(models.BreederRearingFlock.destination_shed),
            joinedload(models.BreederRearingFlock.production_flock),
        )
        .filter(models.BreederRearingFlock.company_id == resolved_company_id)
    )
    if not (current_user.is_global_admin or current_user.is_company_admin):
        permitted = db.query(models.UserFarmAccess.farm_id).filter(models.UserFarmAccess.user_id == current_user.id)
        query = query.filter(models.BreederRearingFlock.farm_id.in_(permitted))
    return [_breeder_rearing_response(row) for row in query.order_by(models.BreederRearingFlock.id.desc()).all()]

@app.post("/api/breeders/rearing/flocks/new-row", response_model=BreederRearingFlockOut)
def create_breeder_rearing_flock_new_row(
    company_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(current_user, company_id)
    query = (
        db.query(BroilerShed)
        .join(BroilerFarm, BroilerFarm.id == BroilerShed.farm_id)
        .filter(
            BroilerShed.company_id == resolved_company_id,
            BroilerShed.active == True,
            BroilerFarm.company_id == resolved_company_id,
            BroilerFarm.active == True,
            BroilerFarm.farm_type == "breeder_rearing",
        )
    )
    if not (current_user.is_global_admin or current_user.is_company_admin):
        permitted = db.query(models.UserFarmAccess.farm_id).filter(models.UserFarmAccess.user_id == current_user.id)
        query = query.filter(BroilerShed.farm_id.in_(permitted))
    shed = query.order_by(BroilerFarm.farm_name.asc(), BroilerShed.shed_name.asc()).first()
    if shed is None:
        raise HTTPException(status_code=400, detail="No active Breeder Rearing shed is available")
    next_number = db.query(models.BreederRearingFlock).filter(models.BreederRearingFlock.company_id == resolved_company_id).count() + 1
    flock_code = f"BRR-NEW-{next_number:03d}"
    while db.query(models.BreederRearingFlock).filter(models.BreederRearingFlock.company_id == resolved_company_id, models.BreederRearingFlock.flock_code == flock_code).first():
        next_number += 1
        flock_code = f"BRR-NEW-{next_number:03d}"
    flock = models.BreederRearingFlock(
        company_id=resolved_company_id, farm_id=shed.farm_id, shed_id=shed.id,
        flock_code=flock_code, status="Draft", notes="",
        last_saved_by=current_user.full_name, last_saved_at=datetime.utcnow(),
    )
    db.add(flock)
    db.commit()
    return _breeder_rearing_response(_get_breeder_rearing_flock(db, flock.id))

@app.patch("/api/breeders/rearing/flocks/{flock_id}", response_model=BreederRearingFlockOut)
def update_breeder_rearing_flock(
    flock_id: int, payload: BreederRearingFlockPatch,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    flock = _get_breeder_rearing_flock(db, flock_id)
    if not current_user.is_global_admin and flock.company_id != current_user.company_id:
        raise HTTPException(status_code=403, detail="You do not have access to this company")
    if not access.user_has_farm_access(db, current_user, flock.farm_id):
        raise HTTPException(status_code=403, detail="You do not have access to this Breeder Rearing farm")
    data = payload.model_dump(exclude_unset=True)
    farm_id = data.get("farm_id", flock.farm_id)
    shed_id = data.get("shed_id", flock.shed_id)
    _validate_breeder_rearing_location(db, current_user, flock.company_id, farm_id, shed_id, "breeder_rearing", True, "Breeder Rearing")
    destination_farm_id = data.get("destination_farm_id", flock.destination_farm_id)
    destination_shed_id = data.get("destination_shed_id", flock.destination_shed_id)
    if (destination_farm_id is None) != (destination_shed_id is None):
        raise HTTPException(status_code=400, detail="Destination farm and shed must both be selected or both be blank")
    if destination_farm_id is not None:
        _validate_breeder_rearing_location(db, current_user, flock.company_id, destination_farm_id, destination_shed_id, "breeder_layers", False, "Breeder Production")
    if "flock_code" in data:
        code = (data["flock_code"] or "").strip()
        if not code:
            raise HTTPException(status_code=400, detail="Flock code is required")
        duplicate = db.query(models.BreederRearingFlock).filter(models.BreederRearingFlock.company_id == flock.company_id, models.BreederRearingFlock.flock_code == code, models.BreederRearingFlock.id != flock.id).first()
        if duplicate:
            raise HTTPException(status_code=400, detail="Flock code already exists")
        data["flock_code"] = code
    if "status" in data and (data["status"] or "").strip().lower() == "transferred":
        raise HTTPException(
            status_code=400,
            detail=(
                "Use Transfer selected flock to complete a transfer. "
                "The status cannot be manually changed to Transferred."
            ),
        )

    for field in ("breed", "status", "notes"):
        if field in data:
            data[field] = data[field].strip() if data[field] else ("Draft" if field == "status" else None if field == "breed" else "")
    data.update({"farm_id": farm_id, "shed_id": shed_id, "destination_farm_id": destination_farm_id, "destination_shed_id": destination_shed_id})
    for field, value in data.items():
        setattr(flock, field, value)
    flock.last_saved_by = current_user.full_name
    flock.last_saved_at = datetime.utcnow()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="Flock code already exists")
    return _breeder_rearing_response(_get_breeder_rearing_flock(db, flock.id))

@app.delete("/api/breeders/rearing/flocks/{flock_id}")
def delete_breeder_rearing_flock(
    flock_id: int,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    flock = _get_breeder_rearing_flock(db, flock_id)
    if not (current_user.is_global_admin or current_user.is_company_admin):
        raise HTTPException(status_code=403, detail="Admin access required")
    if (flock.status or "").strip().lower() not in {"draft", "planned"}:
        raise HTTPException(status_code=400, detail="Only Draft or Planned flocks can be deleted")
    deleted_id = flock.id
    db.delete(flock)
    db.commit()
    return {"deleted": True, "id": deleted_id}


# ---------------------------------------------------------------------
# Breeder Rearing -> Breeder Production Transfer
# ---------------------------------------------------------------------

def _breeder_production_response(
    flock: models.BreederProductionFlock,
) -> BreederProductionFlockOut:
    females = int(flock.opening_female_birds or 0)
    males = int(flock.opening_male_birds or 0)

    return BreederProductionFlockOut(
        id=flock.id,
        company_id=flock.company_id,
        source_rearing_flock_id=flock.source_rearing_flock_id,
        farm_id=flock.farm_id,
        shed_id=flock.shed_id,
        farm_name=flock.farm.farm_name if flock.farm else "",
        shed_name=flock.shed.shed_name if flock.shed else "",
        flock_code=flock.flock_code,
        breed=flock.breed,
        hatch_date=flock.hatch_date,
        transfer_date=flock.transfer_date,
        opening_female_birds=females,
        opening_male_birds=males,
        total_opening_birds=females + males,
        male_ratio_pct=(
            round((males / females) * 100, 2)
            if females > 0
            else None
        ),
        status=flock.status,
        notes=flock.notes,
        last_saved_by=flock.last_saved_by,
        last_saved_at=flock.last_saved_at,
    )


def _get_breeder_production_flock(
    db: Session,
    flock_id: int,
) -> models.BreederProductionFlock:
    flock = (
        db.query(models.BreederProductionFlock)
        .options(
            joinedload(models.BreederProductionFlock.farm),
            joinedload(models.BreederProductionFlock.shed),
        )
        .filter(models.BreederProductionFlock.id == flock_id)
        .first()
    )

    if flock is None:
        raise HTTPException(
            status_code=404,
            detail="Breeder Production flock not found",
        )

    return flock


@app.get(
    "/api/breeders/production/flocks",
    response_model=list[BreederProductionFlockOut],
)
def list_breeder_production_flocks(
    company_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(models.BreederProductionFlock)
        .options(
            joinedload(models.BreederProductionFlock.farm),
            joinedload(models.BreederProductionFlock.shed),
        )
        .filter(
            models.BreederProductionFlock.company_id
            == resolved_company_id
        )
    )

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id
                == current_user.id
            )
        )

        query = query.filter(
            models.BreederProductionFlock.farm_id.in_(
                permitted_farm_ids
            )
        )

    flocks = (
        query
        .order_by(
            models.BreederProductionFlock.transfer_date.desc(),
            models.BreederProductionFlock.id.desc(),
        )
        .all()
    )

    return [
        _breeder_production_response(flock)
        for flock in flocks
    ]


@app.post(
    "/api/breeders/rearing/flocks/{flock_id}/transfer",
    response_model=BreederTransferResult,
)
def transfer_breeder_rearing_flock(
    flock_id: int,
    payload: BreederRearingTransferCreate,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    flock = _get_breeder_rearing_flock(db, flock_id)

    if (
        not current_user.is_global_admin
        and flock.company_id != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this company",
        )

    if not access.user_has_farm_access(
        db,
        current_user,
        flock.farm_id,
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this Breeder Rearing farm",
        )

    if (flock.status or "").strip().lower() == "transferred":
        raise HTTPException(
            status_code=409,
            detail="This Breeder Rearing flock has already been transferred",
        )

    existing_production = (
        db.query(models.BreederProductionFlock)
        .filter(
            models.BreederProductionFlock.source_rearing_flock_id
            == flock.id
        )
        .first()
    )

    if existing_production is not None:
        raise HTTPException(
            status_code=409,
            detail="A Breeder Production flock already exists for this rearing flock",
        )

    if payload.females_transferred < 0 or payload.males_transferred < 0:
        raise HTTPException(
            status_code=400,
            detail="Transferred bird numbers cannot be negative",
        )

    available_females = int(flock.female_birds or 0)
    available_males = int(flock.male_birds or 0)

    if payload.females_transferred > available_females:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Females transferred cannot exceed the rearing position "
                f"of {available_females:,}."
            ),
        )

    if payload.males_transferred > available_males:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Males transferred cannot exceed the rearing position "
                f"of {available_males:,}."
            ),
        )

    if (
        payload.females_transferred
        + payload.males_transferred
        <= 0
    ):
        raise HTTPException(
            status_code=400,
            detail="At least one bird must be transferred",
        )

    destination_farm, destination_shed = (
        _validate_breeder_rearing_location(
            db,
            current_user,
            flock.company_id,
            payload.destination_farm_id,
            payload.destination_shed_id,
            "breeder_layers",
            False,
            "Breeder Production",
        )
    )

    production_flock = models.BreederProductionFlock(
        company_id=flock.company_id,
        source_rearing_flock_id=flock.id,
        farm_id=destination_farm.id,
        shed_id=destination_shed.id,
        flock_code=flock.flock_code,
        breed=flock.breed,
        hatch_date=flock.hatch_date,
        transfer_date=payload.actual_transfer_date,
        opening_female_birds=payload.females_transferred,
        opening_male_birds=payload.males_transferred,
        status="Active",
        notes=(
            payload.transfer_notes.strip()
            if payload.transfer_notes
            else ""
        ),
        last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow(),
    )

    flock.destination_farm_id = destination_farm.id
    flock.destination_shed_id = destination_shed.id
    flock.actual_transfer_date = payload.actual_transfer_date
    flock.females_transferred = payload.females_transferred
    flock.males_transferred = payload.males_transferred
    flock.transfer_notes = (
        payload.transfer_notes.strip()
        if payload.transfer_notes
        else ""
    )
    flock.transferred_by = current_user.full_name
    flock.transferred_at = datetime.utcnow()
    flock.status = "Transferred"
    flock.last_saved_by = current_user.full_name
    flock.last_saved_at = datetime.utcnow()

    db.add(production_flock)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "The transfer could not be completed because a matching "
                "Breeder Production flock already exists."
            ),
        )

    db.refresh(production_flock)

    rearing_result = _get_breeder_rearing_flock(
        db,
        flock.id,
    )
    production_result = _get_breeder_production_flock(
        db,
        production_flock.id,
    )

    return BreederTransferResult(
        rearing_flock=_breeder_rearing_response(
            rearing_result
        ),
        production_flock=_breeder_production_response(
            production_result
        ),
    )


# ---------------------------------------------------------------------
# Breeder Production Daily House Card
# ---------------------------------------------------------------------

def _get_breeder_production_daily_entry(
    db: Session,
    entry_id: int,
) -> models.BreederProductionDailyPerformance:
    entry = (
        db.query(models.BreederProductionDailyPerformance)
        .options(
            joinedload(
                models.BreederProductionDailyPerformance.flock
            ).joinedload(models.BreederProductionFlock.farm),
            joinedload(
                models.BreederProductionDailyPerformance.flock
            ).joinedload(models.BreederProductionFlock.shed),
        )
        .filter(
            models.BreederProductionDailyPerformance.id
            == entry_id
        )
        .first()
    )

    if entry is None:
        raise HTTPException(
            status_code=404,
            detail="Breeder Production daily entry not found",
        )

    return entry


def _validate_breeder_production_flock_access(
    db: Session,
    current_user: models.AppUser,
    flock_id: int,
) -> models.BreederProductionFlock:
    flock = _get_breeder_production_flock(db, flock_id)

    if (
        not current_user.is_global_admin
        and flock.company_id != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this company",
        )

    if not access.user_has_farm_access(
        db,
        current_user,
        flock.farm_id,
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this Breeder Production farm",
        )

    return flock


def _recalculate_breeder_production_entry(
    entry: models.BreederProductionDailyPerformance,
):
    opening_females = int(entry.opening_female_birds or 0)
    opening_males = int(entry.opening_male_birds or 0)

    female_losses = (
        int(entry.female_mortality or 0)
        + int(entry.female_culls or 0)
    )
    male_losses = (
        int(entry.male_mortality or 0)
        + int(entry.male_culls or 0)
    )

    entry.closing_female_birds = max(
        0,
        opening_females - female_losses,
    )
    entry.closing_male_birds = max(
        0,
        opening_males - male_losses,
    )

    return entry


def _recalculate_breeder_production_flock_sequence(
    db: Session,
    flock: models.BreederProductionFlock,
    saved_by: str,
) -> int:
    """
    Recalculate the full Breeder Production bird-position sequence.

    The first daily row opens from the transferred production position.
    Every later row opens from the previous day's closing position.
    Female and male positions are rolled forward independently.
    """
    entries = (
        db.query(models.BreederProductionDailyPerformance)
        .filter(
            models.BreederProductionDailyPerformance.flock_id
            == flock.id
        )
        .order_by(
            models.BreederProductionDailyPerformance.entry_date.asc(),
            models.BreederProductionDailyPerformance.id.asc(),
        )
        .all()
    )

    previous_female_closing = int(
        flock.opening_female_birds or 0
    )
    previous_male_closing = int(
        flock.opening_male_birds or 0
    )

    for entry in entries:
        entry.opening_female_birds = (
            previous_female_closing
        )
        entry.opening_male_birds = (
            previous_male_closing
        )

        _recalculate_breeder_production_entry(entry)

        previous_female_closing = int(
            entry.closing_female_birds or 0
        )
        previous_male_closing = int(
            entry.closing_male_birds or 0
        )

        entry.last_saved_by = saved_by
        entry.last_saved_at = datetime.utcnow()

    return len(entries)


def _breeder_production_daily_response(
    entry: models.BreederProductionDailyPerformance,
) -> BreederProductionDailyPerformanceOut:
    flock = entry.flock
    farm = flock.farm if flock else None
    shed = flock.shed if flock else None

    opening_females = int(entry.opening_female_birds or 0)
    closing_females = int(entry.closing_female_birds or 0)
    closing_males = int(entry.closing_male_birds or 0)
    total_closing = closing_females + closing_males

    total_eggs = int(entry.total_eggs or 0)
    hatching_eggs = int(entry.hatching_eggs or 0)
    floor_eggs = int(entry.floor_eggs or 0)

    production_pct = (
        round((total_eggs / opening_females) * 100, 3)
        if opening_females > 0
        else None
    )

    standard_pct = (
        float(entry.production_standard_pct)
        if entry.production_standard_pct is not None
        else None
    )

    variance_pct = (
        round(production_pct - standard_pct, 3)
        if production_pct is not None
        and standard_pct is not None
        else None
    )

    hatching_egg_pct = (
        round((hatching_eggs / total_eggs) * 100, 3)
        if total_eggs > 0
        else None
    )

    floor_egg_pct = (
        round((floor_eggs / total_eggs) * 100, 3)
        if total_eggs > 0
        else None
    )

    male_ratio_pct = (
        round((closing_males / closing_females) * 100, 3)
        if closing_females > 0
        else None
    )

    feed_kg = (
        float(entry.feed_kg)
        if entry.feed_kg is not None
        else None
    )

    feed_per_bird_g = (
        round((feed_kg * 1000) / total_closing, 3)
        if feed_kg is not None and total_closing > 0
        else None
    )

    return BreederProductionDailyPerformanceOut(
        id=entry.id,
        company_id=entry.company_id,
        flock_id=entry.flock_id,

        farm_name=farm.farm_name if farm else "",
        shed_name=shed.shed_name if shed else "",
        flock_code=flock.flock_code if flock else "",
        breed=flock.breed if flock else None,

        entry_date=entry.entry_date,
        age_days=entry.age_days,

        opening_female_birds=entry.opening_female_birds,
        female_mortality=int(entry.female_mortality or 0),
        female_culls=int(entry.female_culls or 0),
        closing_female_birds=entry.closing_female_birds,

        opening_male_birds=entry.opening_male_birds,
        male_mortality=int(entry.male_mortality or 0),
        male_culls=int(entry.male_culls or 0),
        closing_male_birds=entry.closing_male_birds,

        total_closing_birds=total_closing,
        male_ratio_pct=male_ratio_pct,

        feed_kg=feed_kg,
        water_litres=(
            float(entry.water_litres)
            if entry.water_litres is not None
            else None
        ),
        feed_per_bird_g=feed_per_bird_g,

        female_bodyweight_kg=(
            float(entry.female_bodyweight_kg)
            if entry.female_bodyweight_kg is not None
            else None
        ),
        male_bodyweight_kg=(
            float(entry.male_bodyweight_kg)
            if entry.male_bodyweight_kg is not None
            else None
        ),

        total_eggs=total_eggs,
        hatching_eggs=hatching_eggs,
        floor_eggs=floor_eggs,
        rejects=int(entry.rejects or 0),

        production_pct=production_pct,
        production_standard_pct=standard_pct,
        production_variance_pct=variance_pct,
        hatching_egg_pct=hatching_egg_pct,
        floor_egg_pct=floor_egg_pct,

        notes=entry.notes,
        last_saved_by=entry.last_saved_by,
        last_saved_at=entry.last_saved_at,
    )


@app.get(
    "/api/breeders/production/daily-performance",
    response_model=list[BreederProductionDailyPerformanceOut],
)
def list_breeder_production_daily_performance(
    company_id: int | None = None,
    flock_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(models.BreederProductionDailyPerformance)
        .options(
            joinedload(
                models.BreederProductionDailyPerformance.flock
            ).joinedload(models.BreederProductionFlock.farm),
            joinedload(
                models.BreederProductionDailyPerformance.flock
            ).joinedload(models.BreederProductionFlock.shed),
        )
        .join(
            models.BreederProductionFlock,
            models.BreederProductionFlock.id
            == models.BreederProductionDailyPerformance.flock_id,
        )
        .filter(
            models.BreederProductionDailyPerformance.company_id
            == resolved_company_id,
            models.BreederProductionFlock.company_id
            == resolved_company_id,
        )
    )

    if flock_id is not None:
        flock = _validate_breeder_production_flock_access(
            db,
            current_user,
            flock_id,
        )

        query = query.filter(
            models.BreederProductionDailyPerformance.flock_id
            == flock.id
        )

    elif not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id == current_user.id
            )
        )

        query = query.filter(
            models.BreederProductionFlock.farm_id.in_(
                permitted_farm_ids
            )
        )

    entries = (
        query
        .order_by(
            models.BreederProductionDailyPerformance.entry_date.asc(),
            models.BreederProductionDailyPerformance.id.asc(),
        )
        .all()
    )

    if flock_id is not None:
        flock = _validate_breeder_production_flock_access(
            db,
            current_user,
            flock_id,
        )

        _recalculate_breeder_production_flock_sequence(
            db,
            flock,
            current_user.full_name,
        )

        db.commit()

        entries = (
            query
            .order_by(
                models.BreederProductionDailyPerformance.entry_date.asc(),
                models.BreederProductionDailyPerformance.id.asc(),
            )
            .all()
        )

    return [
        _breeder_production_daily_response(entry)
        for entry in entries
    ]


@app.post(
    "/api/breeders/production/daily-performance/new-row",
    response_model=BreederProductionDailyPerformanceOut,
)
def create_breeder_production_daily_row(
    flock_id: int,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    flock = _validate_breeder_production_flock_access(
        db,
        current_user,
        flock_id,
    )

    previous = (
        db.query(models.BreederProductionDailyPerformance)
        .filter(
            models.BreederProductionDailyPerformance.flock_id
            == flock.id
        )
        .order_by(
            models.BreederProductionDailyPerformance.entry_date.desc(),
            models.BreederProductionDailyPerformance.id.desc(),
        )
        .first()
    )

    if previous is not None:
        entry_date = previous.entry_date + timedelta(days=1)
        opening_females = int(previous.closing_female_birds or 0)
        opening_males = int(previous.closing_male_birds or 0)
    else:
        entry_date = flock.transfer_date
        opening_females = int(flock.opening_female_birds or 0)
        opening_males = int(flock.opening_male_birds or 0)

    age_days = (
        (entry_date - flock.hatch_date).days
        if flock.hatch_date is not None
        else None
    )

    entry = models.BreederProductionDailyPerformance(
        company_id=flock.company_id,
        flock_id=flock.id,
        entry_date=entry_date,
        age_days=age_days,
        opening_female_birds=opening_females,
        female_mortality=0,
        female_culls=0,
        opening_male_birds=opening_males,
        male_mortality=0,
        male_culls=0,
        feed_kg=None,
        water_litres=None,
        female_bodyweight_kg=None,
        male_bodyweight_kg=None,
        total_eggs=0,
        hatching_eggs=0,
        floor_eggs=0,
        rejects=0,
        production_standard_pct=None,
        notes="",
        last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow(),
    )

    _recalculate_breeder_production_entry(entry)

    db.add(entry)
    db.flush()

    _recalculate_breeder_production_flock_sequence(
        db,
        flock,
        current_user.full_name,
    )

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="A daily entry already exists for this flock and date",
        )

    return _breeder_production_daily_response(
        _get_breeder_production_daily_entry(db, entry.id)
    )


@app.post(
    "/api/breeders/production/daily-performance",
    response_model=BreederProductionDailyPerformanceOut,
)
def create_breeder_production_daily_performance(
    payload: BreederProductionDailyPerformanceCreate,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    flock = _validate_breeder_production_flock_access(
        db,
        current_user,
        payload.flock_id,
    )

    if payload.company_id != flock.company_id:
        raise HTTPException(
            status_code=400,
            detail="The selected company does not match the flock company",
        )

    existing = (
        db.query(models.BreederProductionDailyPerformance)
        .filter(
            models.BreederProductionDailyPerformance.flock_id
            == flock.id,
            models.BreederProductionDailyPerformance.entry_date
            == payload.entry_date,
        )
        .first()
    )

    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="A daily entry already exists for this flock and date",
        )

    data = payload.model_dump()
    data["company_id"] = flock.company_id

    entry = models.BreederProductionDailyPerformance(**data)

    _recalculate_breeder_production_entry(entry)

    entry.last_saved_by = current_user.full_name
    entry.last_saved_at = datetime.utcnow()

    db.add(entry)
    db.flush()

    _recalculate_breeder_production_flock_sequence(
        db,
        flock,
        current_user.full_name,
    )

    db.commit()

    return _breeder_production_daily_response(
        _get_breeder_production_daily_entry(db, entry.id)
    )


@app.patch(
    "/api/breeders/production/daily-performance/{entry_id}",
    response_model=BreederProductionDailyPerformanceOut,
)
def update_breeder_production_daily_performance(
    entry_id: int,
    payload: BreederProductionDailyPerformancePatch,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = _get_breeder_production_daily_entry(
        db,
        entry_id,
    )

    flock = _validate_breeder_production_flock_access(
        db,
        current_user,
        entry.flock_id,
    )

    data = payload.model_dump(exclude_unset=True)

    integer_fields = {
        "opening_female_birds",
        "female_mortality",
        "female_culls",
        "opening_male_birds",
        "male_mortality",
        "male_culls",
        "total_eggs",
        "hatching_eggs",
        "floor_eggs",
        "rejects",
    }

    for field in integer_fields:
        if field in data and data[field] is not None and data[field] < 0:
            raise HTTPException(
                status_code=400,
                detail=f"{field.replace('_', ' ').title()} cannot be negative",
            )

    if "entry_date" in data:
        duplicate = (
            db.query(models.BreederProductionDailyPerformance)
            .filter(
                models.BreederProductionDailyPerformance.flock_id
                == flock.id,
                models.BreederProductionDailyPerformance.entry_date
                == data["entry_date"],
                models.BreederProductionDailyPerformance.id
                != entry.id,
            )
            .first()
        )

        if duplicate is not None:
            raise HTTPException(
                status_code=409,
                detail="A daily entry already exists for this flock and date",
            )

        if flock.hatch_date is not None:
            data["age_days"] = (
                data["entry_date"] - flock.hatch_date
            ).days

    for field, value in data.items():
        setattr(entry, field, value)

    _recalculate_breeder_production_entry(entry)

    entry.last_saved_by = current_user.full_name
    entry.last_saved_at = datetime.utcnow()

    _recalculate_breeder_production_flock_sequence(
        db,
        flock,
        current_user.full_name,
    )

    db.commit()

    return _breeder_production_daily_response(
        _get_breeder_production_daily_entry(db, entry.id)
    )


@app.delete(
    "/api/breeders/production/daily-performance/{entry_id}"
)
def delete_breeder_production_daily_performance(
    entry_id: int,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )

    entry = _get_breeder_production_daily_entry(
        db,
        entry_id,
    )

    _validate_breeder_production_flock_access(
        db,
        current_user,
        entry.flock_id,
    )

    deleted_id = entry.id
    db.delete(entry)
    db.commit()

    return {
        "deleted": True,
        "id": deleted_id,
    }


# ---------------------------------------------------------------------
# Commercial Layer Performance
# ---------------------------------------------------------------------


# ---------------------------------------------------------------------
# Commercial Layer Flock Register CRUD
# ---------------------------------------------------------------------

def _get_commercial_layer_flock(
    db: Session,
    flock_id: int,
) -> models.CommercialLayerFlock:
    flock = (
        db.query(models.CommercialLayerFlock)
        .options(
            joinedload(models.CommercialLayerFlock.farm),
            joinedload(models.CommercialLayerFlock.shed),
            joinedload(models.CommercialLayerFlock.source_rearing_flock),
            joinedload(models.CommercialLayerFlock.daily_performance),
        )
        .filter(
            models.CommercialLayerFlock.id == flock_id
        )
        .first()
    )

    if flock is None:
        raise HTTPException(
            status_code=404,
            detail="Commercial Layer flock not found",
        )

    return flock


def _validate_commercial_layer_location(
    db: Session,
    current_user: models.AppUser,
    company_id: int,
    farm_id: int,
    shed_id: int,
) -> tuple[BroilerFarm, BroilerShed]:
    farm = (
        db.query(BroilerFarm)
        .filter(
            BroilerFarm.id == farm_id,
            BroilerFarm.company_id == company_id,
            BroilerFarm.active == True,
            BroilerFarm.farm_type == "commercial_layers",
        )
        .first()
    )

    if farm is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "The selected farm must be an active "
                "Commercial Layers farm."
            ),
        )

    if not access.user_has_farm_access(
        db,
        current_user,
        farm.id,
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "You do not have access to this "
                "Commercial Layers farm."
            ),
        )

    shed = (
        db.query(BroilerShed)
        .filter(
            BroilerShed.id == shed_id,
            BroilerShed.company_id == company_id,
            BroilerShed.farm_id == farm.id,
            BroilerShed.active == True,
        )
        .first()
    )

    if shed is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "The selected shed does not belong to the "
                "selected Commercial Layers farm and company."
            ),
        )

    return farm, shed


def _commercial_layer_current_values(
    flock: models.CommercialLayerFlock,
) -> dict:
    entries = sorted(
        list(flock.daily_performance or []),
        key=lambda item: (
            item.entry_date or date.min,
            item.id or 0,
        ),
    )

    latest = entries[-1] if entries else None

    cumulative_mortality = sum(
        int(entry.mortality_birds or 0)
        for entry in entries
    )

    housed_birds = int(flock.birds_housed or 0)

    current_birds = (
        int(latest.closing_birds or 0)
        if latest is not None
        else housed_birds
    )

    latest_production_pct = None
    latest_feed_g_bird_day = None

    if latest is not None:
        opening_birds = int(latest.opening_birds or 0)
        total_eggs = int(latest.total_eggs or 0)
        feed_kg = (
            float(latest.feed_kg)
            if latest.feed_kg is not None
            else None
        )

        if opening_birds > 0:
            latest_production_pct = round(
                (total_eggs / opening_birds) * 100,
                3,
            )

        if (
            feed_kg is not None
            and current_birds > 0
        ):
            latest_feed_g_bird_day = round(
                (feed_kg * 1000) / current_birds,
                3,
            )

    cumulative_mortality_pct = (
        round(
            (cumulative_mortality / housed_birds) * 100,
            3,
        )
        if housed_birds > 0
        else None
    )

    start_date = flock.hatch_date or flock.housed_date

    current_age_weeks = (
        round(
            (date.today() - start_date).days / 7,
            2,
        )
        if start_date is not None
        else None
    )

    status = (flock.status or "").strip().lower()

    if status in {"depleted", "closed"}:
        production_status = "Closed"
    elif latest_production_pct is None:
        production_status = "Not started"
    elif latest_production_pct >= 85:
        production_status = "Peak production"
    elif latest_production_pct >= 50:
        production_status = "In production"
    else:
        production_status = "Review"

    return {
        "current_age_weeks": current_age_weeks,
        "current_birds": current_birds,
        "latest_production_pct": latest_production_pct,
        "latest_feed_g_bird_day":
            latest_feed_g_bird_day,
        "cumulative_mortality_pct":
            cumulative_mortality_pct,
        "production_status": production_status,
    }


def _commercial_layer_flock_response(
    flock: models.CommercialLayerFlock,
) -> CommercialLayerFlockOut:
    calculated = _commercial_layer_current_values(
        flock
    )

    return CommercialLayerFlockOut(
        bmp_name=(flock.bmp_snapshot or {}).get("name"),
        bmp_version=(flock.bmp_snapshot or {}).get("version"),
        bmp_version_id=(flock.bmp_snapshot or {}).get("id"),
        id=flock.id,
        source_rearing_flock_id=(
            flock.source_rearing_flock_id
        ),
        source_rearing_flock_code=(
            flock.source_rearing_flock.flock_code
            if flock.source_rearing_flock
            else None
        ),
        company_id=flock.company_id,
        farm_id=flock.farm_id,
        shed_id=flock.shed_id,
        farm_name=(
            flock.farm.farm_name
            if flock.farm
            else ""
        ),
        shed_name=(
            flock.shed.shed_name
            if flock.shed
            else ""
        ),
        flock_code=flock.flock_code,
        breed=flock.breed,
        hatch_date=flock.hatch_date,
        housed_date=flock.housed_date,
        birds_housed=flock.birds_housed,
        planned_depletion_date=(
            flock.planned_depletion_date
        ),
        current_age_weeks=(
            calculated["current_age_weeks"]
        ),
        current_birds=calculated["current_birds"],
        latest_production_pct=(
            calculated["latest_production_pct"]
        ),
        latest_feed_g_bird_day=(
            calculated["latest_feed_g_bird_day"]
        ),
        cumulative_mortality_pct=(
            calculated["cumulative_mortality_pct"]
        ),
        production_status=(
            calculated["production_status"]
        ),
        status=flock.status,
        notes=flock.notes,
        last_saved_by=flock.last_saved_by,
        last_saved_at=flock.last_saved_at,
    )


@app.post(
    "/api/layers/commercial/flocks/new-row",
    response_model=CommercialLayerFlockOut,
)
def create_commercial_layer_flock_new_row(
    company_id: int | None = None,
    current_user: models.AppUser = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    if not (current_user.is_global_admin or current_user.is_company_admin):
        raise HTTPException(403, "Administrator access required for flock management")

    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(BroilerShed)
        .join(
            BroilerFarm,
            BroilerFarm.id == BroilerShed.farm_id,
        )
        .filter(
            BroilerShed.company_id
            == resolved_company_id,
            BroilerShed.active == True,
            BroilerFarm.company_id
            == resolved_company_id,
            BroilerFarm.active == True,
            BroilerFarm.farm_type
            == "commercial_layers",
        )
    )

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id
                == current_user.id
            )
        )

        query = query.filter(
            BroilerShed.farm_id.in_(
                permitted_farm_ids
            )
        )

    shed = (
        query
        .order_by(
            BroilerFarm.farm_name.asc(),
            BroilerShed.shed_name.asc(),
        )
        .first()
    )

    if shed is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "No active Commercial Layers shed is "
                "available for this user and company."
            ),
        )

    next_number = (
        db.query(models.CommercialLayerFlock)
        .filter(
            models.CommercialLayerFlock.company_id
            == resolved_company_id
        )
        .count()
        + 1
    )

    flock_code = f"CL-NEW-{next_number:03d}"

    while (
        db.query(models.CommercialLayerFlock)
        .filter(
            models.CommercialLayerFlock.company_id
            == resolved_company_id,
            models.CommercialLayerFlock.flock_code
            == flock_code,
        )
        .first()
        is not None
    ):
        next_number += 1
        flock_code = f"CL-NEW-{next_number:03d}"

    flock = models.CommercialLayerFlock(
        company_id=resolved_company_id,
        source_rearing_flock_id=None,
        farm_id=shed.farm_id,
        shed_id=shed.id,
        flock_code=flock_code,
        breed=None,
        hatch_date=None,
        housed_date=None,
        birds_housed=None,
        planned_depletion_date=None,
        status="Draft",
        notes="",
        last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow(),
    )

    db.add(flock)
    db.commit()

    return _commercial_layer_flock_response(
        _get_commercial_layer_flock(
            db,
            flock.id,
        )
    )


@app.post(
    "/api/layers/commercial/flocks",
    response_model=CommercialLayerFlockOut,
)
def create_commercial_layer_flock(
    payload: CommercialLayerFlockCreate,
    current_user: models.AppUser = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    if not (current_user.is_global_admin or current_user.is_company_admin):
        raise HTTPException(403, "Administrator access required for flock management")

    resolved_company_id = resolve_company_id(
        current_user,
        payload.company_id,
    )

    _validate_commercial_layer_location(
        db,
        current_user,
        resolved_company_id,
        payload.farm_id,
        payload.shed_id,
    )

    flock_code = payload.flock_code.strip()

    if not flock_code:
        raise HTTPException(
            status_code=400,
            detail="Flock code is required",
        )

    duplicate = (
        db.query(models.CommercialLayerFlock)
        .filter(
            models.CommercialLayerFlock.company_id
            == resolved_company_id,
            models.CommercialLayerFlock.flock_code
            == flock_code,
        )
        .first()
    )

    if duplicate is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "Flock code already exists for "
                "this company."
            ),
        )

    flock = models.CommercialLayerFlock(
        company_id=resolved_company_id,
        source_rearing_flock_id=None,
        farm_id=payload.farm_id,
        shed_id=payload.shed_id,
        flock_code=flock_code,
        breed=(
            payload.breed.strip()
            if payload.breed
            else None
        ),
        hatch_date=payload.hatch_date,
        housed_date=payload.housed_date,
        birds_housed=payload.birds_housed,
        planned_depletion_date=(
            payload.planned_depletion_date
        ),
        status=payload.status.strip() or "Draft",
        notes=(
            payload.notes.strip()
            if payload.notes
            else ""
        ),
        last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow(),
    )

    initial_layer_bmp(db, current_user, flock, "Commercial Layers", payload.bmp_version_id)
    db.add(flock)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "Flock code already exists for "
                "this company."
            ),
        )

    return _commercial_layer_flock_response(
        _get_commercial_layer_flock(
            db,
            flock.id,
        )
    )


@app.patch(
    "/api/layers/commercial/flocks/{flock_id}",
    response_model=CommercialLayerFlockOut,
)
def update_commercial_layer_flock(
    flock_id: int,
    payload: CommercialLayerFlockPatch,
    current_user: models.AppUser = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    if not (current_user.is_global_admin or current_user.is_company_admin):
        raise HTTPException(403, "Administrator access required to amend a flock")

    flock = _get_commercial_layer_flock(
        db,
        flock_id,
    )

    if (
        not current_user.is_global_admin
        and flock.company_id
        != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "You do not have access to "
                "this company."
            ),
        )

    if not access.user_has_farm_access(
        db,
        current_user,
        flock.farm_id,
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "You do not have access to this "
                "Commercial Layers farm."
            ),
        )

    bmp_company(db, current_user, flock.company_id, "Commercial Layers")
    flock = bmp_lock_lifecycle(db, current_user, flock, models.CommercialLayerFlock)

    data = payload.model_dump(
        exclude_unset=True
    )

    reason = data.pop("amendment_reason", None)
    expected = data.pop("expected_last_saved_at", None)
    validate_layer_flock_amendment(db, flock, "commercial", data, reason, expected)

    if flock.bmp_activity_state and "hatch_date" in data and data["hatch_date"] != flock.hatch_date:
        raise HTTPException(409, "Hatch date cannot change after BMP activities are activated")

    target_farm_id = data.get(
        "farm_id",
        flock.farm_id,
    )
    target_shed_id = data.get(
        "shed_id",
        flock.shed_id,
    )

    _validate_commercial_layer_location(
        db,
        current_user,
        flock.company_id,
        target_farm_id,
        target_shed_id,
    )

    if "flock_code" in data:
        flock_code = (
            data["flock_code"] or ""
        ).strip()

        if not flock_code:
            raise HTTPException(
                status_code=400,
                detail="Flock code is required",
            )

        duplicate = (
            db.query(models.CommercialLayerFlock)
            .filter(
                models.CommercialLayerFlock.company_id
                == flock.company_id,
                models.CommercialLayerFlock.flock_code
                == flock_code,
                models.CommercialLayerFlock.id
                != flock.id,
            )
            .first()
        )

        if duplicate is not None:
            raise HTTPException(
                status_code=409,
                detail=(
                    "Flock code already exists for "
                    "this company."
                ),
            )

        data["flock_code"] = flock_code

    if "breed" in data:
        data["breed"] = (
            data["breed"].strip()
            if data["breed"]
            else None
        )

    if "status" in data:
        data["status"] = (
            data["status"].strip()
            if data["status"]
            else "Draft"
        )

    if "notes" in data:
        data["notes"] = (
            data["notes"].strip()
            if data["notes"]
            else ""
        )

    data["farm_id"] = target_farm_id
    data["shed_id"] = target_shed_id

    record_layer_flock_amendment(db, current_user, flock, "commercial", data, reason)
    for field, value in data.items():
        setattr(flock, field, value)

    bmp_auto_sync(flock, current_user)

    flock.last_saved_by = current_user.full_name
    flock.last_saved_at = datetime.utcnow()

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "Flock code already exists for "
                "this company."
            ),
        )

    return _commercial_layer_flock_response(
        _get_commercial_layer_flock(
            db,
            flock.id,
        )
    )


@app.delete(
    "/api/layers/commercial/flocks/{flock_id}"
)
def delete_commercial_layer_flock(
    flock_id: int,
    current_user: models.AppUser = Depends(
        get_current_user
    ),
    db: Session = Depends(get_db),
):
    if not (current_user.is_global_admin or current_user.is_company_admin):
        raise HTTPException(403, "Administrator access required for flock management")

    flock = _get_commercial_layer_flock(
        db,
        flock_id,
    )

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        raise HTTPException(
            status_code=403,
            detail="Admin access required",
        )

    if (
        not current_user.is_global_admin
        and flock.company_id
        != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "You do not have access to "
                "this company."
            ),
        )

    if not access.user_has_farm_access(
        db,
        current_user,
        flock.farm_id,
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                "You do not have access to this "
                "Commercial Layers farm."
            ),
        )

    flock = bmp_lock_lifecycle(db, current_user, flock, models.CommercialLayerFlock)

    if flock.source_rearing_flock_id is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                "A transferred flock cannot be deleted. "
                "Use Depleted or Closed to preserve the "
                "flock lifecycle."
            ),
        )

    linked_entries = (
        db.query(
            models.CommercialLayerDailyPerformance
        )
        .filter(
            models.CommercialLayerDailyPerformance.flock_id
            == flock.id
        )
        .count()
    )

    if linked_entries > 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "This flock has Daily House Card records "
                "and cannot be deleted."
            ),
        )

    if (flock.status or "").strip().lower() not in {
        "draft",
        "planned",
    }:
        raise HTTPException(
            status_code=400,
            detail=(
                "Only Draft or Planned flocks can be "
                "deleted."
            ),
        )

    deleted_id = flock.id
    deleted_code = flock.flock_code

    if flock.bmp_activity_state:
        raise HTTPException(409, "Close this flock to preserve its BMP activity audit history")

    db.delete(flock)
    db.commit()

    return {
        "deleted": True,
        "id": deleted_id,
        "flock_code": deleted_code,
    }


@app.get(
    "/api/layers/commercial/flocks",
    response_model=list[CommercialLayerFlockOut],
)
def list_commercial_layer_flocks(
    company_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(models.CommercialLayerFlock)
        .options(
            joinedload(models.CommercialLayerFlock.farm),
            joinedload(models.CommercialLayerFlock.shed),
            joinedload(
                models.CommercialLayerFlock.source_rearing_flock
            ),
            joinedload(
                models.CommercialLayerFlock.daily_performance
            ),
        )
        .filter(
            models.CommercialLayerFlock.company_id
            == resolved_company_id
        )
    )

    if not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id == current_user.id
            )
        )

        query = query.filter(
            models.CommercialLayerFlock.farm_id.in_(
                permitted_farm_ids
            )
        )

    return [
        _commercial_layer_flock_response(flock)
        for flock in (
            query
            .order_by(
                models.CommercialLayerFlock.housed_date.desc(),
                models.CommercialLayerFlock.id.desc(),
            )
            .all()
        )
    ]


@app.get(
    "/api/layers/commercial/performance",
    response_model=list[CommercialLayerPerformanceOut],
)
def list_commercial_layer_performance(
    company_id: int | None = None,
    flock_id: int | None = None,
    include_rearing: bool = False,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_company_id = resolve_company_id(
        current_user,
        company_id,
    )

    query = (
        db.query(models.CommercialLayerDailyPerformance)
        .options(
            joinedload(
                models.CommercialLayerDailyPerformance.flock
            ).joinedload(models.CommercialLayerFlock.farm),
            joinedload(
                models.CommercialLayerDailyPerformance.flock
            ).joinedload(models.CommercialLayerFlock.shed),
        )
        .join(
            models.CommercialLayerFlock,
            models.CommercialLayerFlock.id
            == models.CommercialLayerDailyPerformance.flock_id,
        )
        .filter(
            models.CommercialLayerDailyPerformance.company_id
            == resolved_company_id,
            models.CommercialLayerFlock.company_id
            == resolved_company_id,
        )
    )

    if flock_id is not None:
        flock = (
            db.query(models.CommercialLayerFlock)
            .filter(
                models.CommercialLayerFlock.id == flock_id,
                models.CommercialLayerFlock.company_id
                == resolved_company_id,
            )
            .first()
        )

        if flock is None:
            raise HTTPException(
                status_code=404,
                detail="Commercial Layer flock not found",
            )

        if not access.user_has_farm_access(
            db,
            current_user,
            flock.farm_id,
        ):
            raise HTTPException(
                status_code=403,
                detail="You do not have access to this Commercial Layer farm",
            )

        query = query.filter(
            models.CommercialLayerDailyPerformance.flock_id
            == flock.id
        )

    elif not (
        current_user.is_global_admin
        or current_user.is_company_admin
    ):
        permitted_farm_ids = (
            db.query(models.UserFarmAccess.farm_id)
            .filter(
                models.UserFarmAccess.user_id == current_user.id
            )
        )

        query = query.filter(
            models.CommercialLayerFlock.farm_id.in_(
                permitted_farm_ids
            )
        )

    entries = (
        query
        .order_by(
            models.CommercialLayerDailyPerformance.flock_id.asc(),
            models.CommercialLayerDailyPerformance.entry_date.asc(),
            models.CommercialLayerDailyPerformance.id.asc(),
        )
        .all()
    )

    energy_assignments_by_flock = {}
    if entries:
        ids = {entry.flock_id for entry in entries}
        energy_assignments = db.query(FlockRationEnergyAssignment).filter(
            FlockRationEnergyAssignment.company_id == resolved_company_id,
            FlockRationEnergyAssignment.flock_id.in_(ids),
        ).order_by(FlockRationEnergyAssignment.effective_from).all()
        for assignment in energy_assignments:
            energy_assignments_by_flock.setdefault(assignment.flock_id, []).append(assignment)

    cumulative_mortality_by_flock: dict[int, int] = {}
    cumulative_eggs_by_flock: dict[int, int] = {}
    output: list[CommercialLayerPerformanceOut] = []

    for entry in entries:
        flock = entry.flock
        flock_id_key = entry.flock_id

        cumulative_mortality_by_flock.setdefault(
            flock_id_key,
            0,
        )
        cumulative_eggs_by_flock.setdefault(
            flock_id_key,
            0,
        )

        cumulative_mortality_by_flock[flock_id_key] += int(
            entry.mortality_birds or 0
        )
        cumulative_eggs_by_flock[flock_id_key] += int(
            entry.total_eggs or 0
        )

        opening_birds = int(entry.opening_birds or 0)
        closing_birds = int(entry.closing_birds or 0)
        total_eggs = int(entry.total_eggs or 0)
        housed_birds = int(flock.birds_housed or 0) if flock else 0
        feed_kg = (
            float(entry.feed_kg)
            if entry.feed_kg is not None
            else None
        )

        production_pct = (
            round((total_eggs / opening_birds) * 100, 3)
            if opening_birds > 0
            else None
        )
        cumulative_mortality_pct = (
            round(
                (
                    cumulative_mortality_by_flock[flock_id_key]
                    / housed_birds
                )
                * 100,
                3,
            )
            if housed_birds > 0
            else None
        )
        feed_g_bird_day = (
            round((feed_kg * 1000) / closing_birds, 3)
            if feed_kg is not None and closing_birds > 0
            else None
        )
        eggs_per_bird_cumulative = (
            round(
                cumulative_eggs_by_flock[flock_id_key]
                / housed_birds,
                4,
            )
            if housed_birds > 0
            else None
        )

        # A dated assignment uses the snapshotted estimated AMEn for that date.
        # No age-based ration inference; no backfilling before the first confirmed assignment.
        current_energy_assignment = next((a for a in reversed(
            energy_assignments_by_flock.get(flock_id_key, []))
            if a.effective_from <= entry.entry_date), None)
        energy_amen = (float(current_energy_assignment.amen_kcal_kg)
                       if current_energy_assignment else None)
        energy_intake = (round(feed_g_bird_day * energy_amen / 1000, 3)
                         if feed_g_bird_day is not None and 0 < feed_g_bird_day <= 200
                         and energy_amen is not None else None)
        reference_energy = (round(float(entry.feed_standard_g_bird_day) * energy_amen / 1000, 3)
                            if entry.feed_standard_g_bird_day is not None
                            and 0 < float(entry.feed_standard_g_bird_day) <= 200
                            and energy_amen is not None else None)
        output.append(
            CommercialLayerPerformanceOut(
                id=entry.id,
                company_id=entry.company_id,
                flock_id=entry.flock_id,
                farm_name=(
                    flock.farm.farm_name
                    if flock and flock.farm
                    else ""
                ),
                shed_name=(
                    flock.shed.shed_name
                    if flock and flock.shed
                    else ""
                ),
                flock_code=flock.flock_code if flock else "",
                breed=flock.breed if flock else None,
                entry_date=entry.entry_date,
                age_days=entry.age_days,
                age_weeks=(
                    round(entry.age_days / 7, 2)
                    if entry.age_days is not None
                    else None
                ),
                opening_birds=entry.opening_birds,
                mortality_birds=int(entry.mortality_birds or 0),
                cull_birds=int(entry.cull_birds or 0),
                closing_birds=entry.closing_birds,
                total_eggs=total_eggs,
                production_pct=production_pct,
                cumulative_mortality_pct=cumulative_mortality_pct,
                egg_weight_g=(
                    float(entry.egg_weight_g)
                    if entry.egg_weight_g is not None
                    else None
                ),
                feed_g_bird_day=feed_g_bird_day,
                ration_amen_kcal_kg=energy_amen,
                energy_kcal_bird_day=energy_intake,
                reference_amen_kcal_kg=energy_amen,
                energy_standard_kcal_bird_day=reference_energy,
                # Water is stored in litres on the Daily House Card.
                # Expose both the recorded total and the calculated mL/bird/day.
                # Do not turn a missing entry into a false zero reading.
                water_litres=(
                    float(entry.water_litres)
                    if entry.water_litres is not None
                    else None
                ),
                water_ml_bird_day=(
                    round(float(entry.water_litres) * 1000 / closing_birds, 3)
                    if entry.water_litres is not None and closing_birds > 0
                    else None
                ),
                eggs_per_bird_cumulative=eggs_per_bird_cumulative,
                bodyweight_g=(
                    float(entry.bodyweight_g)
                    if entry.bodyweight_g is not None
                    else None
                ),
                production_standard_pct=(
                    float(entry.production_standard_pct)
                    if entry.production_standard_pct is not None
                    else None
                ),
                mortality_standard_pct=(
                    float(entry.mortality_standard_pct)
                    if entry.mortality_standard_pct is not None
                    else None
                ),
                egg_weight_standard_g=(
                    float(entry.egg_weight_standard_g)
                    if entry.egg_weight_standard_g is not None
                    else None
                ),
                feed_standard_g_bird_day=(
                    float(entry.feed_standard_g_bird_day)
                    if entry.feed_standard_g_bird_day is not None
                    else None
                ),
                eggs_per_bird_standard=(
                    float(entry.eggs_per_bird_standard)
                    if entry.eggs_per_bird_standard is not None
                    else None
                ),
                bodyweight_standard_g=(
                    float(entry.bodyweight_standard_g)
                    if entry.bodyweight_standard_g is not None
                    else None
                ),
                notes=entry.notes,
                last_saved_by=entry.last_saved_by,
                last_saved_at=entry.last_saved_at,
            )
        )

    # Full lifecycle is opt-in. Existing Daily House Card and other consumers
    # continue receiving the original laying-only measurements by default.
    if include_rearing and flock_id is not None:
        source_flock = (
            db.query(models.CommercialLayerFlock)
            .filter(
                models.CommercialLayerFlock.id == flock_id,
                models.CommercialLayerFlock.company_id == resolved_company_id,
            )
            .first()
        )
        if source_flock and source_flock.source_rearing_flock_id:
            rearing_flock = (
                db.query(models.LayerRearingFlock)
                .filter(
                    models.LayerRearingFlock.id == source_flock.source_rearing_flock_id,
                    models.LayerRearingFlock.company_id == resolved_company_id,
                )
                .first()
            )
            # Respect access to the historical farm as well as the laying farm.
            if rearing_flock and access.user_has_farm_access(
                db, current_user, rearing_flock.farm_id
            ):
                rearing_entries = (
                    db.query(models.LayerRearingDailyPerformance)
                    .filter(
                        models.LayerRearingDailyPerformance.company_id == resolved_company_id,
                        models.LayerRearingDailyPerformance.flock_id == rearing_flock.id,
                    )
                    .order_by(
                        models.LayerRearingDailyPerformance.entry_date.asc(),
                        models.LayerRearingDailyPerformance.id.asc(),
                    )
                    .all()
                )
                rearing_output = []
                rearing_mortality = 0
                rearing_birds = int(rearing_flock.birds_placed or 0)
                for entry in rearing_entries:
                    if (
                        rearing_flock.actual_transfer_date is not None
                        and entry.entry_date >= rearing_flock.actual_transfer_date
                    ):
                        continue
                    age_days = entry.age_days
                    if age_days is None and rearing_flock.hatch_date:
                        age_days = (entry.entry_date - rearing_flock.hatch_date).days
                    if age_days is None or age_days < 0:
                        continue
                    rearing_mortality += int(entry.mortality_birds or 0)
                    closing_birds = int(entry.closing_birds or 0)
                    rearing_output.append(
                        CommercialLayerPerformanceOut(
                            id=entry.id,
                            company_id=resolved_company_id,
                            flock_id=source_flock.id,
                            farm_name=rearing_flock.farm.farm_name if rearing_flock.farm else "",
                            shed_name=rearing_flock.shed.shed_name if rearing_flock.shed else "",
                            flock_code=rearing_flock.flock_code,
                            breed=rearing_flock.breed,
                            entry_date=entry.entry_date,
                            age_days=age_days,
                            age_weeks=round(age_days / 7, 2),
                            opening_birds=entry.opening_birds,
                            mortality_birds=int(entry.mortality_birds or 0),
                            cull_birds=int(entry.cull_birds or 0),
                            closing_birds=entry.closing_birds,
                            cumulative_mortality_pct=(
                                round(rearing_mortality / rearing_birds * 100, 3)
                                if rearing_birds > 0 else None
                            ),
                            feed_g_bird_day=(
                                round(float(entry.feed_kg) * 1000 / closing_birds, 3)
                                if entry.feed_kg is not None and closing_birds > 0 else None
                            ),
                            water_litres=(
                                float(entry.water_litres)
                                if entry.water_litres is not None else None
                            ),
                            water_ml_bird_day=(
                                round(float(entry.water_litres) * 1000 / closing_birds, 3)
                                if entry.water_litres is not None and closing_birds > 0 else None
                            ),
                            bodyweight_g=(
                                float(entry.avg_weight_kg) * 1000
                                if entry.avg_weight_kg is not None else None
                            ),
                            notes=entry.notes,
                            last_saved_by=entry.last_saved_by,
                            last_saved_at=entry.last_saved_at,
                        )
                    )
                # Cumulative mortality must be continuous through transfer.
                # Only adjust laying rows when there is actual rearing history.
                if rearing_output and rearing_birds > 0:
                    for index, row in enumerate(output):
                        if row.cumulative_mortality_pct is None:
                            continue
                        # Row's percentage represents mortality to that date;
                        # derive it using the housed bird base before combining.
                        housed_birds = int(source_flock.birds_housed or 0)
                        deaths_to_date = (
                            row.cumulative_mortality_pct * housed_birds / 100
                            if housed_birds > 0 else 0
                        )
                        output[index] = row.model_copy(update={
                            "cumulative_mortality_pct": round(
                                (rearing_mortality + deaths_to_date) / rearing_birds * 100, 3
                            )
                        })
                output = rearing_output + output
                output.sort(key=lambda row: (row.age_days if row.age_days is not None else 10**9, row.entry_date))

    return output


# ---------------------------------------------------------------------
# Commercial Layers Daily House Card - persistent daily data
# ---------------------------------------------------------------------

def _layer_daily_response(entry: models.CommercialLayerDailyPerformance) -> dict:
    # The House Card uses kg for bodyweight and grams for per-bird feed.
    opening = int(entry.opening_birds or 0)
    closing = int(entry.closing_birds or 0)
    eggs = int(entry.total_eggs or 0)
    feed = float(entry.feed_kg) if entry.feed_kg is not None else None
    std = float(entry.production_standard_pct) if entry.production_standard_pct is not None else None
    production = round(eggs * 100 / opening, 2) if opening else None
    return {
        "id": entry.id,
        "company_id": entry.company_id,
        "flock_id": entry.flock_id,
        "entry_date": entry.entry_date,
        "age_days": entry.age_days,
        "opening_birds": opening,
        "mortality": int(entry.mortality_birds or 0),
        "culls": int(entry.cull_birds or 0),
        "closing_birds": closing,
        "feed_kg": feed,
        "water_litres": float(entry.water_litres) if entry.water_litres is not None else None,
        "feed_per_bird_g": round(feed * 1000 / closing, 1) if feed is not None and closing else None,
        "bodyweight_kg": float(entry.bodyweight_g) / 1000 if entry.bodyweight_g is not None else None,
        "total_eggs": eggs,
        "saleable_eggs": int(entry.saleable_eggs or 0),
        "seconds": int(entry.seconds or 0),
        "cracks": int(entry.cracks or 0),
        "rejects": int(entry.rejects or 0),
        "production_pct": production,
        "production_standard_pct": std,
        "production_variance_pct": round(production - std, 2) if production is not None and std is not None else None,
        "saleable_pct": round(int(entry.saleable_eggs or 0) * 100 / eggs, 2) if eggs else None,
        "feed_per_dozen_kg": round(feed / (eggs / 12), 3) if feed is not None and eggs else None,
        "notes": entry.notes,
    }


def _layer_daily_flock(db: Session, current_user: models.AppUser, flock_id: int, company_id: int | None):
    resolved = resolve_company_id(current_user, company_id)
    flock = db.query(models.CommercialLayerFlock).filter(
        models.CommercialLayerFlock.id == flock_id,
        models.CommercialLayerFlock.company_id == resolved,
    ).first()
    if not flock:
        raise HTTPException(status_code=404, detail="Commercial Layers flock not found in this company")
    if not access.user_has_farm_access(db, current_user, flock.farm_id):
        raise HTTPException(status_code=403, detail="No access to this Commercial Layers farm")
    return flock


def _layer_daily_apply(entry, changes: dict):
    # Never trust calculated values or company/flock reassignment from the browser.
    fields = {"entry_date", "age_days", "mortality", "culls", "feed_kg", "water_litres", "bodyweight_kg", "egg_weight_g", "total_eggs", "saleable_eggs", "seconds", "cracks", "rejects", "production_standard_pct", "mortality_standard_pct", "egg_weight_standard_g", "feed_standard_g_bird_day", "eggs_per_bird_standard", "bodyweight_standard_g", "notes"}
    for name, value in changes.items():
        if name not in fields:
            continue
        target = {"mortality": "mortality_birds", "culls": "cull_birds", "bodyweight_kg": "bodyweight_g"}.get(name, name)
        if name == "bodyweight_kg":
            value = round(value * 1000, 2) if value is not None else None
        setattr(entry, target, value)


def _layer_daily_recalculate(db: Session, flock):
    # Recalculate saved stock positions chronologically, including subsequent days
    # when an earlier mortality/cull figure is corrected.
    entries = db.query(models.CommercialLayerDailyPerformance).filter(
        models.CommercialLayerDailyPerformance.company_id == flock.company_id,
        models.CommercialLayerDailyPerformance.flock_id == flock.id,
    ).order_by(models.CommercialLayerDailyPerformance.entry_date, models.CommercialLayerDailyPerformance.id).all()
    opening = int(flock.birds_housed or 0)
    for item in entries:
        mortality = int(item.mortality_birds or 0)
        culls = int(item.cull_birds or 0)
        eggs = int(item.total_eggs or 0)
        grades = [int(getattr(item, field) or 0) for field in ("saleable_eggs", "seconds", "cracks", "rejects")]
        if min(mortality, culls, eggs, *grades) < 0 or mortality + culls > opening:
            raise HTTPException(status_code=422, detail=f"Invalid bird/egg counts on {item.entry_date}")
        if sum(grades) > eggs:
            raise HTTPException(status_code=422, detail=f"Egg categories exceed total eggs on {item.entry_date}")
        if item.entry_date < flock.housed_date:
            raise HTTPException(status_code=422, detail="Entry date is before housing date")
        item.opening_birds = opening
        item.closing_birds = opening - mortality - culls
        opening = item.closing_birds


@app.get("/api/layers/commercial/daily-performance")
def list_commercial_layer_daily_performance(
    company_id: int | None = None,
    flock_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved = resolve_company_id(current_user, company_id)
    query = db.query(models.CommercialLayerDailyPerformance).join(
        models.CommercialLayerFlock,
        models.CommercialLayerFlock.id == models.CommercialLayerDailyPerformance.flock_id,
    ).filter(
        models.CommercialLayerDailyPerformance.company_id == resolved,
        models.CommercialLayerFlock.company_id == resolved,
    )
    if flock_id is not None:
        _layer_daily_flock(db, current_user, flock_id, resolved)
        query = query.filter(models.CommercialLayerDailyPerformance.flock_id == flock_id)
    elif not (current_user.is_global_admin or current_user.is_company_admin):
        allowed = db.query(models.UserFarmAccess.farm_id).filter(models.UserFarmAccess.user_id == current_user.id)
        query = query.filter(models.CommercialLayerFlock.farm_id.in_(allowed))
    entries = query.order_by(models.CommercialLayerDailyPerformance.flock_id, models.CommercialLayerDailyPerformance.entry_date).all()
    return [_layer_daily_response(item) for item in entries]


@app.post("/api/layers/commercial/daily-performance", status_code=201)
def create_commercial_layer_daily_performance(
    payload: CommercialLayerDailyPerformanceCreate,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    flock = _layer_daily_flock(db, current_user, payload.flock_id, payload.company_id)
    if flock.housed_date is None or flock.birds_housed is None:
        raise HTTPException(status_code=422, detail="Flock housing date and birds housed are required")
    existing = db.query(models.CommercialLayerDailyPerformance).filter_by(flock_id=flock.id, entry_date=payload.entry_date).first()
    if existing:
        raise HTTPException(status_code=409, detail="A daily entry already exists for this flock and date")
    entry = models.CommercialLayerDailyPerformance(company_id=flock.company_id, flock_id=flock.id, entry_date=payload.entry_date)
    _layer_daily_apply(entry, payload.model_dump(exclude_unset=True))
    entry.last_saved_by = current_user.full_name
    entry.last_saved_at = datetime.utcnow()
    try:
        db.add(entry)
        db.flush()
        _layer_daily_recalculate(db, flock)
        db.commit()
        db.refresh(entry)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Daily entry already exists")
    except Exception:
        db.rollback()
        raise
    return _layer_daily_response(entry)


@app.patch("/api/layers/commercial/daily-performance/{entry_id}")
def update_commercial_layer_daily_performance(
    entry_id: int,
    payload: CommercialLayerDailyPerformancePatch,
    company_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = db.query(models.CommercialLayerDailyPerformance).filter_by(id=entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Daily entry not found")
    flock = _layer_daily_flock(db, current_user, entry.flock_id, company_id if company_id is not None else entry.company_id)
    if entry.company_id != flock.company_id:
        raise HTTPException(status_code=403, detail="Company mismatch")
    if flock.housed_date is None or flock.birds_housed is None:
        raise HTTPException(status_code=422, detail="Flock housing date and birds housed are required")
    changes = payload.model_dump(exclude_unset=True)
    new_date = changes.get("entry_date", entry.entry_date)
    if new_date != entry.entry_date:
        duplicate = db.query(models.CommercialLayerDailyPerformance).filter(
            models.CommercialLayerDailyPerformance.flock_id == flock.id,
            models.CommercialLayerDailyPerformance.entry_date == new_date,
            models.CommercialLayerDailyPerformance.id != entry.id,
        ).first()
        if duplicate:
            raise HTTPException(status_code=409, detail="An entry already exists for the requested date")
    _layer_daily_apply(entry, changes)
    entry.last_saved_by = current_user.full_name
    entry.last_saved_at = datetime.utcnow()
    try:
        _layer_daily_recalculate(db, flock)
        db.commit()
        db.refresh(entry)
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="An entry already exists for this date")
    except Exception:
        db.rollback()
        raise
    return _layer_daily_response(entry)


@app.post(
    "/api/layers/rearing/flocks/{flock_id}/transfer",
    response_model=LayerRearingTransferResult,
)
def transfer_layer_rearing_flock(
    flock_id: int,
    payload: LayerRearingTransferCreate,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not (current_user.is_global_admin or current_user.is_company_admin):
        raise HTTPException(403, "Administrator access required for flock management")

    flock = _get_layer_rearing_flock(db, flock_id)

    if (
        not current_user.is_global_admin
        and flock.company_id != current_user.company_id
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this company",
        )

    if not access.user_has_farm_access(
        db,
        current_user,
        flock.farm_id,
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this Commercial Rearing farm",
        )

    flock = bmp_lock_lifecycle(db, current_user, flock, models.LayerRearingFlock)

    if (flock.status or "").strip().lower() == "transferred":
        raise HTTPException(
            status_code=409,
            detail="This Commercial Rearing flock has already been transferred",
        )

    existing = (
        db.query(models.CommercialLayerFlock)
        .filter(
            models.CommercialLayerFlock.source_rearing_flock_id
            == flock.id
        )
        .first()
    )
    if existing is not None:
        raise HTTPException(
            status_code=409,
            detail="A Commercial Layer flock already exists for this rearing flock",
        )

    if payload.birds_transferred <= 0:
        raise HTTPException(
            status_code=400,
            detail="Birds transferred must be greater than zero",
        )

    available_birds = int(flock.birds_placed or 0)
    if payload.birds_transferred > available_birds:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Birds transferred cannot exceed the rearing position "
                f"of {available_birds:,}."
            ),
        )

    destination_farm, destination_shed = (
        _validate_layer_rearing_location(
            db,
            current_user,
            flock.company_id,
            payload.destination_farm_id,
            payload.destination_shed_id,
            require_user_farm_access=False,
            location_label="Commercial Layers",
        )
    )

    if destination_farm.farm_type != "commercial_layers":
        raise HTTPException(
            status_code=400,
            detail="The destination farm must be classified as Commercial Layers",
        )

    commercial_flock = models.CommercialLayerFlock(
        source_rearing_flock_id=flock.id,
        company_id=flock.company_id,
        farm_id=destination_farm.id,
        shed_id=destination_shed.id,
        flock_code=flock.flock_code,
        breed=flock.breed,
        hatch_date=flock.hatch_date,
        housed_date=payload.actual_transfer_date,
        birds_housed=payload.birds_transferred,
        status="Active",
        notes=(payload.transfer_notes or "").strip(),
        last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow(),
    )

    flock.destination_farm_id = destination_farm.id
    flock.destination_shed_id = destination_shed.id
    flock.actual_transfer_date = payload.actual_transfer_date
    flock.birds_transferred = payload.birds_transferred
    flock.transfer_notes = (payload.transfer_notes or "").strip()
    flock.transferred_by = current_user.full_name
    flock.transferred_at = datetime.utcnow()
    flock.status = "Transferred"
    flock.last_saved_by = current_user.full_name
    flock.last_saved_at = datetime.utcnow()

    db.add(commercial_flock)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=(
                "The transfer could not be completed because a matching "
                "Commercial Layer flock already exists."
            ),
        )

    db.refresh(commercial_flock)

    return LayerRearingTransferResult(
        rearing_flock=build_layer_rearing_flock_response(
            _get_layer_rearing_flock(db, flock.id)
        ),
        commercial_layer_flock=_commercial_layer_flock_response(
            (
                db.query(models.CommercialLayerFlock)
                .options(
                    joinedload(models.CommercialLayerFlock.farm),
                    joinedload(models.CommercialLayerFlock.shed),
                )
                .filter(models.CommercialLayerFlock.id == commercial_flock.id)
                .first()
            )
        ),
    )


# ---------------------------------------------------------------------
# Commercial Rearing Daily House Card - persisted daily performance
# ---------------------------------------------------------------------

def _rearing_performance_flock(db: Session, current_user: models.AppUser,
                              flock_id: int, company_id: int):
    flock = (
        db.query(models.LayerRearingFlock)
        .options(joinedload(models.LayerRearingFlock.farm),
                 joinedload(models.LayerRearingFlock.shed))
        .filter(models.LayerRearingFlock.id == flock_id,
                models.LayerRearingFlock.company_id == company_id)
        .first()
    )
    if flock is None:
        raise HTTPException(status_code=404, detail="Commercial Rearing flock not found")
    if not access.user_has_farm_access(db, current_user, flock.farm_id):
        raise HTTPException(status_code=403, detail="No access to this rearing farm")
    return flock


def _rearing_performance_output(entry, flock, db: Session):
    # Historical cumulative mortality comes from stored daily records, not
    # a sum of daily percentages. Cull losses remain separate.
    cumulative = (
        db.query(models.LayerRearingDailyPerformance)
        .filter(models.LayerRearingDailyPerformance.company_id == entry.company_id,
                models.LayerRearingDailyPerformance.flock_id == entry.flock_id,
                models.LayerRearingDailyPerformance.entry_date <= entry.entry_date)
        .all()
    )
    deaths = sum(int(r.mortality_birds or 0) for r in cumulative)
    initial = int(flock.birds_placed or 0)
    opening = int(entry.opening_birds) if entry.opening_birds is not None else None
    closing = int(entry.closing_birds) if entry.closing_birds is not None else None
    denom = opening if opening and opening > 0 else initial
    feed = float(entry.feed_kg) if entry.feed_kg is not None else None
    weight = float(entry.avg_weight_kg) if entry.avg_weight_kg is not None else None
    return LayerRearingDailyPerformanceOut(
        id=entry.id, company_id=entry.company_id, flock_id=entry.flock_id,
        farm_name=flock.farm.farm_name if flock.farm else None,
        shed_name=flock.shed.shed_name if flock.shed else None,
        flock_code=flock.flock_code, breed=flock.breed,
        entry_date=entry.entry_date, age_days=entry.age_days,
        opening_birds=entry.opening_birds,
        mortality_front=int(entry.mortality_front or 0),
        mortality_middle=int(entry.mortality_middle or 0),
        mortality_back=int(entry.mortality_back or 0),
        mortality_other=int(entry.mortality_other or 0),
        mortality_birds=int(entry.mortality_birds or 0),
        cull_legs=int(entry.cull_legs or 0),
        cull_runts=int(entry.cull_runts or 0),
        cull_beak=int(entry.cull_beak or 0),
        cull_other=int(entry.cull_other or 0),
        cull_birds=int(entry.cull_birds or 0),
        closing_birds=entry.closing_birds,
        feed_kg=feed,
        water_litres=float(entry.water_litres) if entry.water_litres is not None else None,
        avg_weight_kg=weight, body_weight_kg=weight,
        daily_mortality_pct=round(int(entry.mortality_birds or 0) / denom * 100, 4) if denom else None,
        cumulative_mortality_birds=deaths,
        cumulative_mortality_pct=round(deaths / initial * 100, 4) if initial else None,
        feed_per_bird_g=round(feed * 1000 / closing, 3) if feed is not None and closing and closing > 0 else None,
        average_daily_gain_g=None,
        notes=entry.notes, last_saved_by=entry.last_saved_by,
        last_saved_at=entry.last_saved_at,
    )


def _validate_rearing_daily_numbers(data: dict):
    count_fields = (
        "opening_birds", "mortality_front", "mortality_middle", "mortality_back",
        "mortality_other", "mortality_birds", "cull_legs", "cull_runts",
        "cull_beak", "cull_other", "cull_birds", "closing_birds",
    )
    for key in count_fields + ("feed_kg", "water_litres", "avg_weight_kg", "body_weight_kg"):
        value = data.get(key)
        if value is not None and value < 0:
            raise HTTPException(status_code=422, detail=f"{key} cannot be negative")
    if data.get("entry_date") is None:
        raise HTTPException(status_code=422, detail="entry_date is required")


def _normalise_rearing_daily(data: dict):
    data = dict(data)
    if "body_weight_kg" in data:
        data["avg_weight_kg"] = data.pop("body_weight_kg")
    # Count totals are saved from the Daily House Card (which supports
    # both split-category and legacy total-only records).
    return data


@app.get("/api/layers/rearing/performance", response_model=list[LayerRearingDailyPerformanceOut])
def list_layer_rearing_performance(
    company_id: int | None = None,
    flock_id: int | None = None,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company = resolve_company_id(current_user, company_id)
    query = (
        db.query(models.LayerRearingDailyPerformance)
        .join(models.LayerRearingFlock,
              models.LayerRearingFlock.id == models.LayerRearingDailyPerformance.flock_id)
        .filter(models.LayerRearingDailyPerformance.company_id == company,
                models.LayerRearingFlock.company_id == company)
    )
    if flock_id is not None:
        _rearing_performance_flock(db, current_user, flock_id, company)
        query = query.filter(models.LayerRearingDailyPerformance.flock_id == flock_id)
    if not (current_user.is_global_admin or current_user.is_company_admin):
        permitted = db.query(models.UserFarmAccess.farm_id).filter(
            models.UserFarmAccess.user_id == current_user.id)
        query = query.filter(models.LayerRearingFlock.farm_id.in_(permitted))
    entries = query.order_by(models.LayerRearingDailyPerformance.entry_date.asc(),
                             models.LayerRearingDailyPerformance.id.asc()).all()
    flocks = {}
    output = []
    for entry in entries:
        if entry.flock_id not in flocks:
            flocks[entry.flock_id] = _rearing_performance_flock(
                db, current_user, entry.flock_id, company)
        output.append(_rearing_performance_output(entry, flocks[entry.flock_id], db))
    return output


@app.post("/api/layers/rearing/performance", response_model=LayerRearingDailyPerformanceOut,
          status_code=201)
def create_layer_rearing_performance(
    payload: LayerRearingDailyPerformanceCreate,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    company = resolve_company_id(current_user, payload.company_id)
    if payload.company_id != company:
        raise HTTPException(status_code=403, detail="Company mismatch")
    flock = _rearing_performance_flock(db, current_user, payload.flock_id, company)
    data = _normalise_rearing_daily(payload.model_dump(exclude_unset=True))
    _validate_rearing_daily_numbers(data)
    existing = db.query(models.LayerRearingDailyPerformance).filter(
        models.LayerRearingDailyPerformance.company_id == company,
        models.LayerRearingDailyPerformance.flock_id == payload.flock_id,
        models.LayerRearingDailyPerformance.entry_date == payload.entry_date,
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="Entry already exists for this flock/date; reload and edit")
    data.pop("company_id", None)
    entry = models.LayerRearingDailyPerformance(
        company_id=company, **data, last_saved_by=current_user.full_name,
        last_saved_at=datetime.utcnow())
    db.add(entry)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A record already exists for this flock/date")
    db.refresh(entry)
    return _rearing_performance_output(entry, flock, db)


@app.patch("/api/layers/rearing/performance/{entry_id}", response_model=LayerRearingDailyPerformanceOut)
def patch_layer_rearing_performance(
    entry_id: int,
    payload: LayerRearingDailyPerformancePatch,
    current_user: models.AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    entry = db.query(models.LayerRearingDailyPerformance).filter(
        models.LayerRearingDailyPerformance.id == entry_id).first()
    if entry is None:
        raise HTTPException(status_code=404, detail="Commercial Rearing daily record not found")
    company = resolve_company_id(current_user, entry.company_id)
    if company != entry.company_id:
        raise HTTPException(status_code=403, detail="Company mismatch")
    flock = _rearing_performance_flock(db, current_user, entry.flock_id, company)
    data = _normalise_rearing_daily(payload.model_dump(exclude_unset=True))
    if "entry_date" in data and data["entry_date"] is None:
        raise HTTPException(status_code=422, detail="entry_date cannot be blank")
    _validate_rearing_daily_numbers({**{"entry_date": entry.entry_date}, **data})
    if "entry_date" in data and data["entry_date"] != entry.entry_date:
        exists = db.query(models.LayerRearingDailyPerformance.id).filter(
            models.LayerRearingDailyPerformance.flock_id == entry.flock_id,
            models.LayerRearingDailyPerformance.entry_date == data["entry_date"],
            models.LayerRearingDailyPerformance.id != entry.id,
        ).first()
        if exists:
            raise HTTPException(status_code=409, detail="Entry already exists for this flock/date")
    for key, value in data.items():
        setattr(entry, key, value)
    entry.last_saved_by = current_user.full_name
    entry.last_saved_at = datetime.utcnow()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="A record already exists for this flock/date")
    db.refresh(entry)
    return _rearing_performance_output(entry, flock, db)
