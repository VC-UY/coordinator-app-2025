"""
Export ZIP d'une expérience coordinateur (mémoire / annexes).

Contenu:
  experiment_meta.json  — id, horodatage, notes
  volunteers.csv        — volontaires (sans mot de passe)
  tasks.jsonl           — toutes les tâches
  workflows.jsonl       — workflows
  summary.txt           — agrégats lisibles
"""
from __future__ import annotations

import csv
import io
import json
import zipfile
from collections import Counter
from datetime import datetime, timezone

from django.http import HttpResponse
from rest_framework import permissions
from rest_framework.views import APIView

from volunteer.models import Volunteer

from .models import Task, Workflow


def _iso(dt):
    if not dt:
        return None
    if getattr(dt, "tzinfo", None) is None:
        return dt.replace(tzinfo=timezone.utc).isoformat()
    return dt.isoformat()


def _task_row(task: Task) -> dict:
    assigned = None
    try:
        if task.assigned_to:
            assigned = {
                "id": str(task.assigned_to.id),
                "username": task.assigned_to.username,
                "name": task.assigned_to.name,
            }
    except Exception:
        assigned = {"id": str(getattr(task, "assigned_to", None))}

    duration_s = None
    if task.start_time and task.end_time:
        try:
            duration_s = (task.end_time - task.start_time).total_seconds()
        except Exception:
            duration_s = None

    return {
        "id": str(task.id),
        "workflow_id": str(task.workflow.id) if task.workflow else None,
        "name": task.name,
        "status": task.status,
        "is_subtask": bool(task.is_subtask),
        "progress": task.progress,
        "attempts": task.attempts,
        "created_at": _iso(task.created_at),
        "start_time": _iso(task.start_time),
        "end_time": _iso(task.end_time),
        "duration_s": duration_s,
        "assigned_to": assigned,
        "required_resources": task.required_resources or {},
        "error_details": task.error_details or {},
        "results": task.results or {},
        "tags": list(task.tags or []),
    }


def _workflow_row(wf: Workflow) -> dict:
    owner = None
    try:
        if wf.owner:
            owner = {
                "id": str(wf.owner.id),
                "username": wf.owner.username,
                "email": wf.owner.email,
            }
    except Exception:
        owner = None
    return {
        "id": str(wf.id),
        "name": wf.name,
        "workflow_type": wf.workflow_type,
        "status": wf.status,
        "created_at": _iso(wf.created_at),
        "updated_at": _iso(wf.updated_at),
        "priority": wf.priority,
        "owner": owner,
        "tags": list(wf.tags or []),
        "metadata": wf.metadata or {},
    }


def build_experiment_zip(
    *,
    experiment_id: str,
    notes: str = "",
    since: datetime | None = None,
) -> tuple[bytes, dict]:
    stamp = datetime.now(timezone.utc)
    stamp_s = stamp.strftime("%Y%m%dT%H%M%SZ")

    volunteers = list(Volunteer.objects.all())
    workflows = list(Workflow.objects.all())
    tasks_qs = Task.objects.all()
    if since is not None:
        tasks_qs = tasks_qs.filter(created_at__gte=since)
    tasks = list(tasks_qs)

    status_counts = Counter(t.status for t in tasks)
    completed = status_counts.get("COMPLETED", 0)
    failed = status_counts.get("FAILED", 0)
    finished = completed + failed
    success_rate = (completed / finished) if finished else None

    durations = [
        (t.end_time - t.start_time).total_seconds()
        for t in tasks
        if t.start_time and t.end_time
    ]
    avg_duration = (sum(durations) / len(durations)) if durations else None

    participants = {
        str(t.assigned_to.id)
        for t in tasks
        if t.assigned_to is not None
    }

    meta = {
        "experiment_id": experiment_id,
        "exported_at": stamp_s,
        "notes": notes,
        "source": "VolunSys-UY1 coordinator",
        "filters": {"since": _iso(since)},
        "counts": {
            "volunteers": len(volunteers),
            "workflows": len(workflows),
            "tasks": len(tasks),
            "participants_assigned": len(participants),
            "tasks_by_status": dict(status_counts),
            "success_rate": success_rate,
            "avg_task_duration_s": avg_duration,
        },
    }

    # volunteers.csv
    vol_buf = io.StringIO()
    writer = csv.writer(vol_buf)
    writer.writerow(
        [
            "id",
            "username",
            "name",
            "status",
            "cpu_model",
            "cpu_cores",
            "total_ram_mb",
            "os",
            "gpu_available",
            "last_activity",
            "is_active",
            "performance_json",
        ]
    )
    for v in volunteers:
        writer.writerow(
            [
                str(v.id),
                v.username,
                v.name,
                v.current_status,
                v.cpu_model,
                v.cpu_cores,
                v.total_ram,
                v.operating_system,
                v.gpu_available,
                _iso(v.last_activity),
                v.is_active,
                json.dumps(v.performance or {}, ensure_ascii=False, default=str),
            ]
        )

    tasks_lines = [
        json.dumps(_task_row(t), ensure_ascii=False, default=str) for t in tasks
    ]
    wf_lines = [
        json.dumps(_workflow_row(w), ensure_ascii=False, default=str) for w in workflows
    ]

    summary_lines = [
        f"Experiment: {experiment_id}",
        f"Exported at (UTC): {stamp_s}",
        f"Notes: {notes or '(none)'}",
        "",
        f"Volunteers registered: {len(volunteers)}",
        f"Participants (assigned ≥1 task): {len(participants)}",
        f"Workflows: {len(workflows)}",
        f"Tasks: {len(tasks)}",
        f"Tasks by status: {dict(status_counts)}",
        f"Success rate (COMPLETED / COMPLETED+FAILED): "
        f"{success_rate:.3f}" if success_rate is not None else "Success rate: n/a",
        f"Avg task duration (s): "
        f"{avg_duration:.2f}" if avg_duration is not None else "Avg task duration (s): n/a",
        "",
        "Files:",
        "  experiment_meta.json — machine-readable metadata",
        "  volunteers.csv       — volunteer fleet snapshot",
        "  tasks.jsonl          — one task per line",
        "  workflows.jsonl      — one workflow per line",
        "  summary.txt          — this file",
    ]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "experiment_meta.json",
            json.dumps(meta, indent=2, ensure_ascii=False),
        )
        zf.writestr("volunteers.csv", vol_buf.getvalue())
        zf.writestr("tasks.jsonl", "\n".join(tasks_lines) + ("\n" if tasks_lines else ""))
        zf.writestr("workflows.jsonl", "\n".join(wf_lines) + ("\n" if wf_lines else ""))
        zf.writestr("summary.txt", "\n".join(summary_lines) + "\n")

    buf.seek(0)
    return buf.getvalue(), meta


class ExperimentExportView(APIView):
    """GET /api/experiments/export.zip?experiment_id=...&notes=..."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        experiment_id = (
            request.query_params.get("experiment_id")
            or f"exp-{datetime.now(timezone.utc).strftime('%Y-%m-%d-%H%M')}"
        ).strip()
        notes = (request.query_params.get("notes") or "").strip()
        since_raw = (request.query_params.get("since") or "").strip()
        since = None
        if since_raw:
            try:
                since = datetime.fromisoformat(since_raw.replace("Z", "+00:00"))
            except ValueError:
                since = None

        payload, meta = build_experiment_zip(
            experiment_id=experiment_id,
            notes=notes,
            since=since,
        )
        stamp = meta["exported_at"]
        filename = f"vcuy-coordinator-{experiment_id}-{stamp}.zip"
        # sanitize filename
        filename = "".join(c if c.isalnum() or c in "-_." else "_" for c in filename)
        resp = HttpResponse(payload, content_type="application/zip")
        resp["Content-Disposition"] = f'attachment; filename="{filename}"'
        return resp
