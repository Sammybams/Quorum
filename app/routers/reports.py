from __future__ import annotations

import logging

from datetime import date, datetime

from fastapi import APIRouter, Depends, HTTPException

from .. import schemas
from ..database import DESC, MongoStore, get_db, store
from ..pagination import PageParams, page_params, paged
from ..jobs import INTERRUPTED_MESSAGE, is_stale, run_in_background
from ..rbac import require_workspace_permission
from ..services.ai import ai_block_message, usage_logger
from ..services.reports import (
    ReportGenerationError,
    compile_report_snapshot,
    report_ai_configured,
    fallback_report_narrative,
    generate_report_narrative,
)

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/workspaces/{workspace_id}/reports", tags=["reports"])


def _parse_date_or_400(value: str, field_name: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"{field_name} must be YYYY-MM-DD") from exc


def _workspace_or_404(db: MongoStore, workspace_id: int):
    workspace = db.find_by_id("workspaces", workspace_id)
    if not workspace:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return workspace


def _report_summary_out(report) -> schemas.ReportSummaryOut:
    return schemas.ReportSummaryOut(
        id=report.id,
        workspace_id=report.workspace_id,
        title=report.title,
        period_start=report.period_start,
        period_end=report.period_end,
        period_label=report.get("period_label"),
        status=report.get("status", "pending"),
        overall_score=report.get("overall_score"),
        overall_grade=report.get("overall_grade"),
        generated_at=report.get("generated_at"),
        pdf_url=report.get("pdf_url"),
        created_at=report.created_at,
    )


def _report_detail_out(report) -> schemas.ReportDetailOut:
    narrative = report.get("ai_narrative") or None
    return schemas.ReportDetailOut(
        **_report_summary_out(report).model_dump(),
        enabled_categories=report.get("enabled_categories", []),
        context_notes=report.get("context_notes"),
        generation_error=report.get("generation_error"),
        data_snapshot=report.get("data_snapshot", []),
        ai_narrative=narrative,
    )


@router.get("", response_model=schemas.Page[schemas.ReportSummaryOut])
def list_reports(
    workspace_id: int,
    page: PageParams = Depends(page_params),
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("reports.view")),
):
    _workspace_or_404(db, workspace_id)
    return paged(
        db, "reports", {"workspace_id": workspace_id}, [("created_at", DESC)], page,
        out=lambda rows: [_report_summary_out(_expire_stale_report(db, report)) for report in rows],
    )


@router.get("/{report_id}", response_model=schemas.ReportDetailOut)
def get_report(
    workspace_id: int,
    report_id: int,
    db: MongoStore = Depends(get_db),
    _membership=Depends(require_workspace_permission("reports.view")),
):
    report = _expire_stale_report(db, db.find_one("reports", {"id": report_id, "workspace_id": workspace_id}))
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return _report_detail_out(report)


@router.post("/generate", response_model=schemas.ReportDetailOut, status_code=201)
def generate_report(
    workspace_id: int,
    payload: schemas.ReportGenerateRequest,
    db: MongoStore = Depends(get_db),
    membership=Depends(require_workspace_permission("reports.generate")),
):
    workspace = _workspace_or_404(db, workspace_id)
    period_start = _parse_date_or_400(payload.period_start, "period_start")
    period_end = _parse_date_or_400(payload.period_end, "period_end")
    if period_end < period_start:
        raise HTTPException(status_code=400, detail="period_end must be on or after period_start")

    report = db.insert(
        "reports",
        {
            "workspace_id": workspace_id,
            "title": payload.title.strip(),
            "period_start": period_start.isoformat(),
            "period_end": period_end.isoformat(),
            "period_label": payload.period_label.strip() if payload.period_label else None,
            "status": "generating",
            "generated_by": membership.id,
            "enabled_categories": payload.enabled_categories,
            "context_notes": payload.context_notes.strip() if payload.context_notes else None,
            "generated_at": None,
            "pdf_url": None,
            "ai_narrative": None,
            "data_snapshot": [],
            "overall_score": None,
            "overall_grade": None,
            "generation_error": None,
        },
    )

    try:
        snapshot = compile_report_snapshot(
            db,
            workspace=workspace,
            period_start=period_start,
            period_end=period_end,
            enabled_categories=payload.enabled_categories,
        )
    except Exception as exc:
        logger.exception("Compiling the report snapshot failed (workspace %s)", workspace_id)
        report["status"] = "failed"
        report["generation_error"] = str(exc)[:240]
        report = db.save("reports", report)
        return _report_detail_out(report)

    # The numbers are ready now; only the written summary waits on the AI.
    report["period_label"] = payload.period_label.strip() if payload.period_label else snapshot["period"]["label"]
    report["data_snapshot"] = snapshot["categories"]
    report["overall_score"] = snapshot["overall_score"]
    report["overall_grade"] = snapshot["overall_grade"]

    blocked = ai_block_message(db, workspace_id, membership.user_id, "report_narrative") if report_ai_configured() else None
    if blocked or not report_ai_configured():
        report["status"] = "complete"
        report["ai_narrative"] = fallback_report_narrative(snapshot, payload.context_notes)
        report["generated_at"] = datetime.utcnow()
        report["generation_error"] = blocked
        report = db.save("reports", report)
        return _report_detail_out(report)

    report["status"] = "generating"
    report["generation_started_at"] = datetime.utcnow()
    report = db.save("reports", report)
    run_in_background("report_narrative", _write_narrative_job, report.id, snapshot, payload.context_notes, membership.user_id)
    return _report_detail_out(db.find_by_id("reports", report.id))


def _write_narrative_job(report_id: int, snapshot: dict, context_notes: str | None, user_id: int | None) -> None:
    """Runs in the background: write the report's summary with the AI, or fall back to the template."""
    db = store
    report = db.find_by_id("reports", report_id)
    if not report:
        return
    generation_error = None
    try:
        narrative = generate_report_narrative(snapshot, context_notes, usage_logger(db, report.workspace_id, user_id))
    except ReportGenerationError as exc:
        generation_error = str(exc)[:240]
        narrative = fallback_report_narrative(snapshot, context_notes)
    report = db.find_by_id("reports", report_id)
    if not report:
        return
    report["status"] = "complete"
    report["ai_narrative"] = narrative
    report["generated_at"] = datetime.utcnow()
    report["generation_error"] = generation_error
    db.save("reports", report)


def _expire_stale_report(db: MongoStore, report):
    """A report left "generating" by a restart keeps its numbers and gets the standard summary."""
    if report and report.get("status") == "generating" and is_stale(report.get("generation_started_at") or report.get("created_at")):
        report["status"] = "complete"
        report["generation_error"] = INTERRUPTED_MESSAGE
        if not report.get("ai_narrative") and report.get("overall_score") is not None:
            workspace = db.find_by_id("workspaces", report.workspace_id)
            report["ai_narrative"] = fallback_report_narrative(
                {
                    "workspace": {"name": workspace.name if workspace else "This workspace"},
                    "categories": report.get("data_snapshot") or [],
                    "overall_score": report.get("overall_score"),
                    "overall_grade": report.get("overall_grade"),
                    "period": {"label": report.get("period_label") or ""},
                },
                report.get("context_notes"),
            )
        report = db.save("reports", report)
    return report
