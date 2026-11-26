"""报告生成器领域服务：管理实验分析报告的模板编排、数据窗口聚合与生成重试。

数据链路位置：报告生产层，消费归因分析产出的「窗口权重证据」快照，按模板
聚合成分析报告，并把成品交给报告分发推送给业务接收方。

取证硬约束：
- 报告只按自己声明的「数据窗口 + 归因方法」消费同范围的证据，绝不跨窗口、
  跨方法拼权重；退回补来的其他范围不能混入。
- 生成时把该证据里的实际因子权重、归一化分母和归一规则原样抄进报告明细，
  报告结论只用这一套完整结果计算，保证报告明细的权重与方法和窗口对得上。
- 报告保存证据编码与证据版次，历史报告可凭快照复算它当时引用的具体权重；
  之后的权重更正会另起证据版次，旧报告的数据不被改写。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.services.base import BaseModuleService
from app.services.attr_analysis import (
    AttrAnalysisService,
    CONCLUSIVE_TEXT,
    INCONCLUSIVE_TEXT,
    NORMALIZATION_RULE,
)
from app.store import store


def _fmt(value: float) -> str:
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text or "0"


class ReportGenService(BaseModuleService):
    MODULE = "report_gen"
    ENTITY = "分析报告"
    OPERATION_TERM = "校验"
    LIST_FIELDS = ["报告编码", "实验编码", "报告模板", "数据窗口", "归因方法", "生成状态"]
    REQUIRED_FIELDS = ["报告编码", "实验编码", "报告模板", "数据窗口", "归因方法"]
    STATUS_ORDER = ["排队中", "生成中", "已完成", "生成失败"]
    ACTION_RULES = {"开始生成": "生成中", "重试生成": "生成失败"}
    NEGATIVE_ACTIONS = []

    def __init__(self) -> None:
        self.attr_service = AttrAnalysisService()

    # ------------------------------------------------------------------
    # 动作入口
    # ------------------------------------------------------------------

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "开始生成":
            result = self.generate_report(entry_id)
            ok = bool(result.get("ok"))
            return (entry if ok else None), str(result.get("message", ""))
        if action == "重试生成":
            result = self.retry_failed(entry_id)
            ok = bool(result.get("ok"))
            return (entry if ok else None), str(result.get("message", ""))
        return super().run_action(entry_id, action)

    # ------------------------------------------------------------------
    # 报告生成：按所选窗口/方法消费证据
    # ------------------------------------------------------------------

    def generate_report(
        self,
        entry_id: int,
        *,
        window: str = "",
        method: str = "",
        evidence_code: str = "",
        conclusion_note: str = "",
    ) -> dict[str, Any]:
        """按报告所选窗口与方法，消费同范围证据写入归因章节并计算结论。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "报告不存在"}
        if entry.get("status") not in ("排队中", "生成中"):
            return {"ok": False, "message": "仅排队中或生成中的报告可生成"}

        exp_code = str(entry.get("实验编码", "")).strip()
        requested_window = window.strip() or str(entry.get("数据窗口", "")).strip()
        requested_method = method.strip() or str(entry.get("归因方法", "")).strip()
        if not exp_code:
            return self._fail(entry, "报告缺少实验编码，无法定位归因范围")
        if not requested_window or not requested_method:
            return self._fail(entry, "报告未声明数据窗口与归因方法，无法确认归因范围")

        entry["数据窗口"] = requested_window
        entry["归因方法"] = requested_method
        if conclusion_note:
            entry["结论说明"] = conclusion_note

        evidence, reason = self._resolve_evidence(
            entry, exp_code, requested_window, requested_method, evidence_code)
        if evidence is None:
            return self._fail(entry, reason)

        # 退回补来的其他范围证据不能混用：范围必须与报告声明完全一致。
        if (evidence.get("数据窗口") != requested_window
                or evidence.get("归因方法") != requested_method):
            return self._fail(
                entry,
                f"证据 {evidence.get('证据编码')} 属于 "
                f"{evidence.get('数据窗口')}/{evidence.get('归因方法')}，"
                f"与报告声明的 {requested_window}/{requested_method} 不一致，拒绝混用",
            )

        if evidence.get("结论状态") != CONCLUSIVE_TEXT:
            return self._inconclusive(entry, evidence)

        detail = []
        total = 0.0
        for item in evidence.get("因子权重", []):
            row = {
                "贡献因子": item.get("贡献因子", ""),
                "归因方法": requested_method,
                "数据窗口": requested_window,
                "版次": item.get("版次", ""),
                "原始权重": item.get("原始权重", ""),
                "贡献权重": item.get("归一权重", ""),
                "证据编码": evidence.get("证据编码", ""),
                "是否有效": item.get("是否有效", False),
            }
            if item.get("是否有效"):
                try:
                    total += float(item.get("归一权重", "0") or 0)
                except ValueError:
                    return self._fail(entry, "证据中的归一权重不可解析，拒绝出结论")
            else:
                row["不可用原因"] = item.get("不可用原因", "")
                row["问题来源"] = item.get("问题来源", "")
            detail.append(row)
        if not any(item["是否有效"] for item in detail):
            return self._inconclusive(entry, evidence)
        if abs(total - 1.0) > 1e-4:
            return self._fail(
                entry,
                f"证据 {evidence.get('证据编码')} 归一权重合计 {_fmt(total)} 不等于 1，"
                "无法据此计算结论",
            )

        significant = [
            r for r in store.rows("significance_test")
            if r.get("实验编码") == exp_code and r.get("status") == "已检验"
        ]
        if not significant:
            return self._fail(entry, "实验无已检验结论")

        conclusion = self._compose_attribution_conclusion(
            requested_window, requested_method, detail)
        entry["status"] = "已完成"
        entry["生成状态"] = "已完成"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["结论条数"] = str(len(significant) + len(detail))
        entry["证据编码"] = evidence.get("证据编码", "")
        entry["证据版次"] = evidence.get("版次", "")
        entry["归因明细"] = detail
        entry["归一化分母"] = evidence.get("归一化分母", "")
        entry["归一规则"] = evidence.get("归一规则", NORMALIZATION_RULE)
        entry["归因结论状态"] = CONCLUSIVE_TEXT
        entry["归因结论"] = conclusion
        entry["生成时间"] = datetime.now(timezone.utc).isoformat()

        linked = evidence.setdefault("关联报告", [])
        if entry.get("报告编码") and entry.get("报告编码") not in linked:
            linked.append(entry.get("报告编码"))

        dist_rows = store.rows("report_dist")
        dist_rows.append({
            "id": max((int(r.get("id", 0)) for r in dist_rows), default=0) + 1,
            "分发批次": f"RD-{entry_id}-{datetime.now(timezone.utc).timestamp():.0f}",
            "报告编码": entry.get("报告编码", ""),
            "接收方": "实验负责人",
            "分发渠道": "站内信",
            "送达状态": "排队中",
            "status": "排队中",
            "pending": True,
            "abnormal": False,
        })
        return {
            "ok": True,
            "message": (
                f"报告已生成（结论 {entry['结论条数']} 条，采用证据 "
                f"{entry['证据编码']} {entry['证据版次']}），并排队分发"
            ),
            "entry": entry,
        }

    # ------------------------------------------------------------------
    # 取证请求：展示实际采用的权重与归一规则
    # ------------------------------------------------------------------

    def report_evidence(self, entry_id: int) -> dict[str, Any]:
        """报告生成器打开取证请求时展示实际采用的因子权重与归一规则。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "报告不存在"}
        evidence_code = str(entry.get("证据编码", ""))
        if not evidence_code:
            candidates = self.attr_service.list_evidence(
                exp_code=str(entry.get("实验编码", "")),
                window=str(entry.get("数据窗口", "")),
                method=str(entry.get("归因方法", "")),
            )
            evidence_code = candidates[-1]["证据编码"] if candidates else ""
        if not evidence_code:
            return {
                "ok": False,
                "message": "该报告尚未关联窗口权重证据，请先按实验/窗口/方法确认范围",
                "报告": entry,
            }
        resolved = self.attr_service.get_evidence(evidence_code)
        if not resolved.get("ok"):
            return resolved
        evidence = resolved["证据"]
        recompute = resolved["复算"]
        return {
            "ok": True,
            "报告": entry,
            "证据": evidence,
            "实际采用权重": entry.get("归因明细") or [
                {
                    "贡献因子": item.get("贡献因子", ""),
                    "贡献权重": item.get("归一权重", ""),
                    "原始权重": item.get("原始权重", ""),
                    "版次": item.get("版次", ""),
                    "证据编码": evidence.get("证据编码", ""),
                    "归因方法": evidence.get("归因方法", ""),
                    "数据窗口": evidence.get("数据窗口", ""),
                    "是否有效": item.get("是否有效", False),
                }
                for item in evidence.get("因子权重", [])
            ],
            "数据窗口": evidence.get("数据窗口", ""),
            "归因方法": evidence.get("归因方法", ""),
            "归一化分母": evidence.get("归一化分母", ""),
            "归一规则": evidence.get("归一规则", NORMALIZATION_RULE),
            "结论状态": evidence.get("结论状态", INCONCLUSIVE_TEXT),
            "复算": recompute,
            "证据是否已被更正": bool(evidence.get("被替代证据")),
            "后续证据编码": evidence.get("被替代证据", ""),
        }

    # ------------------------------------------------------------------
    # 原有动作：重试、批量、消费
    # ------------------------------------------------------------------

    def retry_failed(self, entry_id: int) -> dict[str, Any]:
        """重试生成失败报告，重新校验数据依赖后回到排队。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None or entry.get("status") != "生成失败":
            return {"ok": False, "message": "仅生成失败报告可重试"}
        exp_code = str(entry.get("实验编码", ""))
        has_result = any(
            r.get("实验编码") == exp_code and r.get("status") == "已检验"
            for r in store.rows("significance_test")
        )
        if not has_result:
            return {"ok": False, "message": "依赖的检验结论仍未就绪，暂不能重试"}
        entry["status"] = "排队中"
        entry["生成状态"] = "排队中"
        entry["pending"] = True
        entry["abnormal"] = False
        entry["失败原因"] = ""
        entry["重试次数"] = str(int(entry.get("重试次数", "0") or 0) + 1)
        return {"ok": True, "message": f"报告已回到排队（第 {entry['重试次数']} 次重试）"}

    def batch_generate(self) -> dict[str, Any]:
        """批量生成全部排队中报告（各报告按各自窗口/方法取证）。"""
        queued = [r for r in store.rows(self.MODULE) if r.get("status") == "排队中"]
        done, failed = 0, 0
        for row in queued:
            if self.generate_report(int(row.get("id", 0))).get("ok"):
                done += 1
            else:
                failed += 1
        return {"ok": True, "message": f"批量生成完成：成功 {done}，失败 {failed}"}

    def consume_from_attr_analysis(self, exp_code: str) -> list[dict[str, Any]]:
        """读取实验各范围的窗口权重证据，供报告选择某一窗口/方法写入章节。"""
        chapters: list[dict[str, Any]] = []
        for evidence in self.attr_service.list_evidence(exp_code=exp_code):
            chapters.append({
                "证据编码": evidence.get("证据编码", ""),
                "数据窗口": evidence.get("数据窗口", ""),
                "归因方法": evidence.get("归因方法", ""),
                "版次": evidence.get("版次", ""),
                "结论状态": evidence.get("结论状态", ""),
                "归一化分母": evidence.get("归一化分母", ""),
                "因子权重": [
                    {
                        "贡献因子": item.get("贡献因子", ""),
                        "贡献权重": item.get("归一权重", ""),
                    }
                    for item in evidence.get("因子权重", [])
                    if item.get("是否有效")
                ],
            })
        return chapters

    def consume_from_exp_design(self, exp_code: str) -> dict[str, Any]:
        """读取实验设计层方案信息，写入报告背景章节。"""
        exp = next((r for r in store.rows("exp_design") if r.get("实验编码") == exp_code), None)
        if exp is None:
            return {"ok": False, "message": f"实验方案 {exp_code} 不存在"}
        return {
            "ok": True,
            "实验名称": exp.get("实验名称", ""),
            "分组策略": exp.get("分组策略", ""),
            "状态": exp.get("status", ""),
        }

    def compose_summary(self, entry_id: int) -> dict[str, Any]:
        """合成报告摘要文本，包含显著结论与所用证据的因子数量。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "报告不存在"}
        exp_code = str(entry.get("实验编码", ""))
        sig_count = sum(
            1 for r in store.rows("significance_test")
            if r.get("实验编码") == exp_code and r.get("status") == "已检验"
        )
        attr_count = len([
            item for item in entry.get("归因明细", [])
            if item.get("是否有效")
        ])
        return {
            "ok": True,
            "摘要": (
                f"实验 {exp_code} 共 {sig_count} 条显著结论、"
                f"{attr_count} 个归因因子（{entry.get('数据窗口', '')}/"
                f"{entry.get('归因方法', '')}）"
            ),
            "数据窗口": entry.get("数据窗口", ""),
            "归因方法": entry.get("归因方法", ""),
            "证据编码": entry.get("证据编码", ""),
        }

    def archive_finished(self, entry_id: int) -> dict[str, Any]:
        """把完成报告的结论写入实验归档库。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None or entry.get("status") != "已完成":
            return {"ok": False, "message": "仅已完成报告可归档"}
        archive_rows = store.rows("exp_archive")
        archive_rows.append({
            "id": max((int(r.get("id", 0)) for r in archive_rows), default=0) + 1,
            "实验编码": entry.get("实验编码", ""),
            "结束时间": datetime.now(timezone.utc).isoformat(),
            "结论摘要": (
                f"报告 {entry.get('报告编码', '')} 结论 {entry.get('结论条数', '0')} 条"
                f"（证据 {entry.get('证据编码', '')} {entry.get('证据版次', '')}）"
            ),
            "归档位置": f"report/{entry.get('报告编码', '')}",
            "保留等级": "标准",
            "status": "待归档",
            "pending": True,
            "abnormal": False,
        })
        return {"ok": True, "message": "报告结论已写入归档库"}

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    def _resolve_evidence(
        self,
        entry: dict[str, Any],
        exp_code: str,
        window: str,
        method: str,
        evidence_code: str,
    ) -> tuple[dict[str, Any] | None, str]:
        """按优先级取证：显式指定 > 报告已绑定 > 同范围最新版。

        报告已绑定的证据优先，保证报告撰写中途发生更正时仍只采用一套完整结果。
        """
        code = evidence_code.strip() or str(entry.get("证据编码", "")).strip()
        if code:
            resolved = self.attr_service.get_evidence(code)
            if not resolved.get("ok"):
                return None, str(resolved.get("message", "证据不存在"))
            evidence = resolved["证据"]
            if evidence.get("实验编码") != exp_code:
                return None, (
                    f"证据 {code} 属于实验 {evidence.get('实验编码')}，"
                    f"与报告实验 {exp_code} 不一致，拒绝混用"
                )
            return evidence, ""
        candidates = self.attr_service.list_evidence(
            exp_code=exp_code, window=window, method=method)
        if not candidates:
            return None, (
                f"实验 {exp_code} 在 {window}/{method} 范围下没有窗口权重证据，"
                "请先在归因分析器确认范围并提交"
            )
        return candidates[-1], ""

    def _fail(self, entry: dict[str, Any], reason: str) -> dict[str, Any]:
        entry["status"] = "生成失败"
        entry["生成状态"] = "生成失败"
        entry["pending"] = False
        entry["abnormal"] = True
        entry["失败原因"] = reason
        entry.pop("归因明细", None)
        entry["归因结论状态"] = INCONCLUSIVE_TEXT
        return {"ok": False, "message": reason, "entry": entry}

    def _inconclusive(self, entry: dict[str, Any], evidence: dict[str, Any]) -> dict[str, Any]:
        entry["证据编码"] = evidence.get("证据编码", "")
        entry["证据版次"] = evidence.get("版次", "")
        entry["归因结论状态"] = INCONCLUSIVE_TEXT
        reason = str(evidence.get("不可出结论原因") or "证据显示该范围不可出归因结论")
        return self._fail(entry, f"该范围不可出归因结论：{reason}")

    @staticmethod
    def _compose_attribution_conclusion(
        window: str, method: str, detail: list[dict[str, Any]]
    ) -> str:
        parts = [
            f"{item['贡献因子']} {item['贡献权重']}"
            for item in detail if item.get("是否有效")
        ]
        return (
            f"{window}窗口、{method}方法下，有效因子贡献占比为："
            + "、".join(parts)
            + "（归一后合计为 1）"
        )
