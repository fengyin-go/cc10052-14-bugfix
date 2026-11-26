"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class ScopePayload(BaseModel):
    """归因计算范围：实验 + 数据窗口 + 归因方法（可选细化到归因批次/版次）。"""

    实验编码: str = ""
    数据窗口: str = ""
    归因方法: str = ""
    归因批次: str = ""
    版次: str = ""
    确认人: str | None = None


class AttributionRunPayload(ScopePayload):
    确认计算范围: bool = True


class CorrectionPayload(BaseModel):
    """因子权重更正：必须带上可追溯的独立数据依据。"""

    贡献权重: str = ""
    更正依据: str = ""
    更正来源: str = ""
    操作人: str | None = None


class ReportGeneratePayload(BaseModel):
    """报告生成请求：按所选窗口/方法消费归因运算入口的权重证据。"""

    数据窗口: str = ""
    归因方法: str = ""
    归因证据: str = ""
    结论说明: str | None = None
