"""归因取数与报告取证扩展接口。

这些是固定路径（/api/attr_analysis/scope/*、/api/report_gen/{id}/evidence 等），
必须比通用资源路由 /api/{module}/{entry_id} 更早注册，否则会被动态路径
抢先匹配成「模块=attr_analysis、id=scope」之类的错误请求。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from app.schemas import (
    AttributionRunPayload,
    CorrectionPayload,
    ReportGeneratePayload,
    ScopePayload,
)
from app.services.attr_analysis import AttrAnalysisService
from app.services.report_gen import ReportGenService
from app.services import service_for

router = APIRouter(prefix="/api", tags=["归因取证"])


def attr_service() -> AttrAnalysisService:
    service = service_for("attr_analysis")
    assert isinstance(service, AttrAnalysisService)
    return service


def report_service() -> ReportGenService:
    service = service_for("report_gen")
    assert isinstance(service, ReportGenService)
    return service


@router.post("/attr_analysis/scope/preview", response_model=dict)
def preview_attribution_scope(payload: ScopePayload) -> dict[str, Any]:
    """确认计算范围：展示同实验/同窗口/同方法的因子与拟用归一化分母。"""
    return attr_service().preview_scope(
        payload.实验编码, payload.数据窗口, payload.归因方法, batch=payload.归因批次)


@router.post("/attr_analysis/scope/run", response_model=dict)
def run_attribution_scope(payload: AttributionRunPayload) -> dict[str, Any]:
    """按确认后的范围执行归因，产出可关联报告的窗口权重证据。"""
    return attr_service().normalize_scope(
        payload.实验编码,
        payload.数据窗口,
        payload.归因方法,
        batch=payload.归因批次,
        actor=payload.确认人 or "归因复核",
        confirm=payload.确认计算范围,
    )


@router.get("/attr_analysis/evidence", response_model=dict)
def list_attribution_evidence(
    exp_code: str = Query(default=""),
    window: str = Query(default=""),
    method: str = Query(default=""),
    batch: str = Query(default=""),
) -> dict[str, Any]:
    """按范围查询窗口权重证据，供归因页与报告页勾稽。"""
    service = attr_service()
    items = service.list_evidence(
        exp_code=exp_code, window=window, method=method, batch=batch)
    return {"items": items, "total": len(items)}


@router.get("/attr_analysis/evidence/{code}", response_model=dict)
def get_attribution_evidence(code: str) -> dict[str, Any]:
    """读取单份证据并凭快照复算历史权重。"""
    return attr_service().get_evidence(code)


@router.post("/attr_analysis/{entry_id}/correction", response_model=dict)
def correct_attribution_factor(entry_id: int, payload: CorrectionPayload) -> dict[str, Any]:
    """对单个因子做带独立数据依据的更正，并另起证据版次。"""
    return attr_service().correct_factor(
        entry_id,
        payload.贡献权重,
        basis=payload.更正依据,
        source=payload.更正来源,
        actor=payload.操作人 or "",
    )


@router.post("/report_gen/{entry_id}/evidence", response_model=dict)
def report_evidence(entry_id: int) -> dict[str, Any]:
    """报告生成器打开取证请求：展示实际采用的权重与归一规则。"""
    return report_service().report_evidence(entry_id)


@router.post("/report_gen/{entry_id}/generate", response_model=dict)
def generate_report(entry_id: int, payload: ReportGeneratePayload) -> dict[str, Any]:
    """按所选窗口/方法消费归因运算入口产出的证据来写归因章节。"""
    return report_service().generate_report(
        entry_id,
        window=payload.数据窗口,
        method=payload.归因方法,
        evidence_code=payload.归因证据,
        conclusion_note=payload.结论说明 or "",
    )
