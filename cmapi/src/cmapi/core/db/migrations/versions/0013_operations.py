"""operations and operation_steps: the runs of the built-in operations engine (story #26, criterion 3; docs/02, "One step
library, any engine" and "Built-in engine").

operation_steps has docs/02's columns, with five added:

- `cluster_id`: the cluster of a fan-out item, for the per-cluster cap of a fan-out step ("A fan-out step gets one row per item,
  capped per cluster"); '' for a step that is not about one cluster.
- `inputs`: the item's value, as the step that generated the items wrote it; null for a single step.
- `started_at`, `finished_at` and `updated_at`: when the row first ran, when it reached a final phase, and its last change, so
  the status of record shows progress and a wait's timeout can be measured.

operations has docs/07's columns ("Tracking", the operations table), with these changes:

- `workflow_name` is `run_name`, the name docs/02's RunStatus uses: the run's name on its engine (the operation's own ID on the
  built-in engine), and `engine` names the engine that ran it.
- `started_by_sub` is text, not UUID: cmapi's subjects are the token's `sub`, which a Keycloak service account or another
  issuer need not write as a UUID (change_requests.requester_sub is text too). `started_by` keeps the starter's identity record
  with the roles and groups of the token that started it: the grant the steps act under (docs/reviews/2026-12-01-issue-26-
  operations/design.md, D3).
- `environments`: the environments the operation acts in, null for an instance-wide one, so a read or a cancel checks
  `operations:run` where the operation acts, as `:probe` and `prune:confirm` do.
- `idempotency_key` and `idempotency_fingerprint`: the start's Idempotency-Key under the starter's subject, as change_requests
  keeps a write's (0008, 0009).
- `cancel_requested_by` and `cancel_requested_at`: who asked to stop it, and when; the run is Stopped once no step is running.
- `report`: the built-in engine's report ("reports go into the operations row as JSON instead of S3"); `report_url` is left
  for the Argo and Tekton adapters, which are not built.
- `updated_at`.

change_requests gets no `operation_id` column (docs/07 adds one): the request a step opens is in the step's outputs, and the
request records the step's client and the starter (docs/02, rule 4), so the table of every write stays as it is.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-01
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

RUN_PHASES = "'Pending', 'Running', 'Succeeded', 'Failed', 'Error', 'Stopped'"
STEP_PHASES = "'Pending', 'Running', 'Waiting', 'Succeeded', 'Skipped', 'Failed', 'Error', 'Stopped'"


def upgrade() -> None:
    op.create_table(
        "operations",
        sa.Column("operation_id", sa.String(40), primary_key=True),
        sa.Column("template", sa.String(80), nullable=False),
        sa.Column("parameters", JSONB, nullable=False),
        sa.Column("engine", sa.String(20), nullable=False),
        sa.Column("run_name", sa.String(253), nullable=False),
        sa.Column("phase", sa.String(20), nullable=False, server_default="Pending"),
        sa.Column("environments", JSONB),
        sa.Column("started_by_sub", sa.String(100), nullable=False),
        sa.Column("started_by", JSONB, nullable=False),
        sa.Column("idempotency_key", sa.String(100)),
        sa.Column("idempotency_fingerprint", sa.String(64)),
        sa.Column("cancel_requested_by", sa.String(100)),
        sa.Column("cancel_requested_at", sa.DateTime(timezone=True)),
        sa.Column("report", JSONB),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(f"phase IN ({RUN_PHASES})", name="ck_op_phase"),
        sa.CheckConstraint("(finished_at IS NULL) = (phase IN ('Pending', 'Running'))", name="ck_op_finished"),
        sa.CheckConstraint("(idempotency_key IS NULL) = (idempotency_fingerprint IS NULL)", name="ck_op_idempotency"),
        sa.CheckConstraint("(cancel_requested_at IS NULL) = (cancel_requested_by IS NULL)", name="ck_op_cancel"),
    )
    # One start per Idempotency-Key and caller: a retried POST finds the run it started.
    op.create_index("uq_op_idempotency", "operations", ["started_by_sub", "idempotency_key"], unique=True,
                    postgresql_where=sa.text("idempotency_key IS NOT NULL"))
    op.create_index("idx_op_started", "operations", ["started_at"])
    # The scheduler reads the runs that are not finished on every step it completes.
    op.create_index("idx_op_active", "operations", ["phase"], postgresql_where=sa.text("finished_at IS NULL"))
    op.create_table(
        "operation_steps",
        sa.Column("operation_id", sa.String(40), sa.ForeignKey("operations.operation_id"), nullable=False),
        sa.Column("step", sa.String(80), nullable=False),
        sa.Column("item", sa.String(253), nullable=False, server_default=""),
        sa.Column("cluster_id", sa.String(63), nullable=False, server_default=""),
        sa.Column("phase", sa.String(20), nullable=False, server_default="Pending"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.Column("inputs", JSONB),
        sa.Column("outputs", JSONB),
        sa.Column("last_error", sa.Text),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("operation_id", "step", "item"),
        sa.CheckConstraint(f"phase IN ({STEP_PHASES})", name="ck_opstep_phase"),
        sa.CheckConstraint("attempts >= 0", name="ck_opstep_attempts"),
        sa.CheckConstraint("(finished_at IS NULL) = (phase IN ('Pending', 'Running', 'Waiting'))", name="ck_opstep_finished"),
    )
    # The engine counts the steps in flight across every run (maxConcurrentSteps) and per cluster (a fan-out's cap).
    op.create_index("idx_opstep_active", "operation_steps", ["phase", "cluster_id"],
                    postgresql_where=sa.text("phase IN ('Running', 'Waiting')"))


def downgrade() -> None:
    # The runs' history goes with the tables; the requests that their steps opened stay, each with its own record.
    op.drop_table("operation_steps")
    op.drop_table("operations")
