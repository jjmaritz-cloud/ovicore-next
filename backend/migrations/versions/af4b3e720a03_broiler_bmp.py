"""Broiler BMP lifecycle fields; retain existing creation snapshots."""
from alembic import op
import sqlalchemy as sa
from datetime import date
revision = "af4b3e720a03"
down_revision = "9f3e2d710a02"
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    table = "broiler_placement_plans"
    cols = {c["name"] for c in sa.inspect(conn).get_columns(table)}
    for name, typ in (("hatch_date", sa.Date()), ("bmp_snapshot", sa.JSON()), ("bmp_assignment_history", sa.JSON()), ("bmp_activity_state", sa.JSON())):
        if name not in cols:
            op.add_column(table, sa.Column(name, typ, nullable=True))
    meta = sa.MetaData()
    plans = sa.Table(table, meta, autoload_with=conn)
    profiles = sa.Table("broiler_flock_profiles", meta, autoload_with=conn)
    rows = conn.execute(sa.select(plans.c.id, profiles.c.details).join(profiles, sa.and_(plans.c.id == profiles.c.placement_plan_id, plans.c.company_id == profiles.c.company_id)).where(plans.c.bmp_snapshot.is_(None))).all()
    for pid, details in rows:
        if not isinstance(details, dict):
            continue
        snapshot = details.get("bmp_snapshot")
        hatch = None
        try:
            hatch = date.fromisoformat(details.get("hatch_date") or "")
        except (ValueError, TypeError):
            pass
        values = {"hatch_date": hatch}
        if isinstance(snapshot, dict) and snapshot.get("production_type") == "Broilers" and snapshot.get("id") and isinstance(snapshot.get("tasks"), list):
            values["bmp_snapshot"] = snapshot
        conn.execute(plans.update().where(plans.c.id == pid).values(**values))


def downgrade():
    raise RuntimeError("BMP audit history may exist; restore a verified backup instead")
