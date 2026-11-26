"""归因分析器领域服务：管理实验差异的贡献因子分解、归因方法调度与结果复核。

数据链路位置：归因分析层，消费显著性检验的显著结果与指标口径，把实验差异
分解到具体因子贡献，并输出给报告生成器形成归因章节。

归一化口径（本模块的硬约束）：
- 只有「同一实验 + 同一数据窗口 + 同一归因方法」下的有效因子共享同一个
  归一化分母，不同窗口或不同方法的因子绝不合并计算。
- 无法解析或负值的因子会被剔除并标注来源，不参与分母，也不会被分摊到
  其他批次或其他范围的因子上。
- 分母为零或没有任何合法因子时，该范围被标记为「不可出归因结论」。

每次归一化都会生成一份不可变的「窗口权重证据」快照，报告只引用证据编码，
因此历史报告可以凭快照复算它当时引用的具体权重，之后的更正另起版次。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

EVIDENCE_TABLE = "_attribution_evidence"
CORRECTION_TABLE = "_attribution_corrections"
SCOPE_FIELDS = ("实验编码", "数据窗口", "归因方法")

NORMALIZATION_RULE = (
    "同一实验、同一数据窗口、同一归因方法下的有效因子，"
    "以其原始权重之和为分母分别归一（归一权重=原始权重/分母）；"
    "无法解析或负值的因子剔除并标注来源，不参与分母，也不分摊给其他批次。"
)
INCONCLUSIVE_TEXT = "不可出归因结论"
CONCLUSIVE_TEXT = "可出归因结论"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fmt_weight(value: float) -> str:
    """把浮点权重写成稳定的十进制字符串，避免 0.30000000000000004 之类的噪声。"""
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return text or "0"


def _parse_weight(raw: Any) -> tuple[float | None, str]:
    """解析原始权重；返回 (数值或 None, 不可用原因)。"""
    text = str(raw if raw is not None else "").strip()
    if text == "":
        return None, "权重缺失，无法解析"
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None, "权重无法解析为数值"
    if value != value or value in (float("inf"), float("-inf")):
        return None, "权重不是有限数值"
    if value < 0:
        return None, "权重为负值"
    return value, ""


def _raw_weight(row: dict[str, Any]) -> Any:
    """归一化只认原始权重；已归一过的行保留原始权重，避免拿归一值再归一。"""
    raw = row.get("原始权重")
    if raw is None or str(raw).strip() == "":
        return row.get("贡献权重")
    return raw


def _evidence_rows() -> list[dict[str, Any]]:
    return store.rows(EVIDENCE_TABLE)


def _correction_rows() -> list[dict[str, Any]]:
    return store.rows(CORRECTION_TABLE)


def _next_evidence_code() -> str:
    return f"EV-{len(_evidence_rows()) + 1:04d}"


def _find_evidence(code: str) -> dict[str, Any] | None:
    return next((row for row in _evidence_rows() if row.get("证据编码") == code), None)


def _scope_key(row: dict[str, Any]) -> tuple[str, str, str]:
    return tuple(str(row.get(field, "")).strip() for field in SCOPE_FIELDS)  # type: ignore[return-value]


class AttrAnalysisService(BaseModuleService):
    MODULE = "attr_analysis"
    ENTITY = "归因结果"
    OPERATION_TERM = "校验"
    LIST_FIELDS = ["归因批次", "实验编码", "数据窗口", "贡献因子", "贡献权重", "归因方法", "版次"]
    REQUIRED_FIELDS = ["归因批次", "实验编码", "数据窗口", "贡献因子", "归因方法"]
    STATUS_ORDER = ["排队中", "已归因", "归因失败"]
    ACTION_RULES = {"开始归因": "已归因", "重试归因": "归因失败"}
    NEGATIVE_ACTIONS = []

    # ------------------------------------------------------------------
    # 动作入口：页面按钮仍走统一动作路由，但改由领域逻辑判定范围与取证。
    # ------------------------------------------------------------------

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "开始归因":
            result = self.run_attribution(entry_id)
            ok = bool(result.get("ok"))
            return (entry if ok else None), str(result.get("message", ""))
        if action == "重试归因":
            result = self.retry_failed(entry_id)
            ok = bool(result.get("ok"))
            return (entry if ok else None), str(result.get("message", ""))
        return super().run_action(entry_id, action)

    # ------------------------------------------------------------------
    # 范围识别与预览
    # ------------------------------------------------------------------

    def scope_factors(
        self,
        exp_code: str,
        window: str,
        method: str,
        *,
        include_invalid: bool = True,
        batch: str = "",
    ) -> list[dict[str, Any]]:
        """列出某个「实验/窗口/方法」范围内的因子，同名因子靠范围与版次区分。"""
        factors: list[dict[str, Any]] = []
        for row in store.rows(self.MODULE):
            if str(row.get("实验编码", "")) != exp_code:
                continue
            if str(row.get("数据窗口", "")) != window:
                continue
            if str(row.get("归因方法", "")) != method:
                continue
            if batch and str(row.get("归因批次", "")) != batch:
                continue
            value, reason = _parse_weight(_raw_weight(row))
            if value is None and not include_invalid:
                continue
            factors.append({
                "id": row.get("id"),
                "归因批次": row.get("归因批次", ""),
                "实验编码": row.get("实验编码", ""),
                "数据窗口": row.get("数据窗口", ""),
                "归因方法": row.get("归因方法", ""),
                "版次": row.get("版次") or "v1",
                "贡献因子": row.get("贡献因子", ""),
                "贡献权重": row.get("贡献权重", ""),
                "原始权重": _raw_weight(row),
                "状态": row.get("status", ""),
                "是否有效": value is not None,
                "不可用原因": reason,
                "问题来源": (f"{self.MODULE}#{row.get('id')} / 归因批次 "
                             f"{row.get('归因批次', '')} / 因子 {row.get('贡献因子', '')}")
                if reason else "",
            })
        return factors

    def preview_scope(
        self,
        exp_code: str,
        window: str,
        method: str,
        *,
        batch: str = "",
    ) -> dict[str, Any]:
        """确认计算范围时展示：同窗同方法的因子、有效性与拟用归一化分母。"""
        error = self._validate_scope(exp_code, window, method)
        if error:
            return {"ok": False, "message": error}
        factors = self.scope_factors(exp_code, window, method, batch=batch)
        valid = [f for f in factors if f["是否有效"]]
        invalid = [f for f in factors if not f["是否有效"]]
        # 分母按原始权重预演，不能拿已归一过的贡献权重再加总。
        denominator = round(sum(float(f["原始权重"]) for f in valid), 6)
        conclusion = (
            CONCLUSIVE_TEXT
            if valid and denominator > 0
            else INCONCLUSIVE_TEXT
        )
        return {
            "ok": True,
            "实验编码": exp_code,
            "数据窗口": window,
            "归因方法": method,
            "因子": factors,
            "有效因子数": len(valid),
            "无效因子": invalid,
            "归一化分母": _fmt_weight(denominator),
            "归一规则": NORMALIZATION_RULE,
            "结论状态": conclusion,
            "不可出结论原因": self._inconclusive_reason(valid, denominator),
        }

    # ------------------------------------------------------------------
    # 归因运算入口：同窗同方法归一 + 证据快照
    # ------------------------------------------------------------------

    def run_attribution(self, entry_id: int, *, batch: str = "") -> dict[str, Any]:
        """执行归因：按该因子所属范围归一化，并产出可关联报告的权重证据。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "归因批次不存在"}
        exp_code = str(entry.get("实验编码", "")).strip()
        window = str(entry.get("数据窗口", "")).strip()
        method = str(entry.get("归因方法", "")).strip()
        error = self._validate_scope(exp_code, window, method)
        if error:
            entry["status"] = "归因失败"
            entry["abnormal"] = True
            entry["失败原因"] = error
            return {"ok": False, "message": error}
        if not batch:
            batch = str(entry.get("归因批次", ""))
        return self.normalize_scope(
            exp_code, window, method, batch=batch,
            actor="归因复核", confirm=True,
        )

    def normalize_scope(
        self,
        exp_code: str,
        window: str,
        method: str,
        *,
        batch: str = "",
        actor: str = "归因复核",
        confirm: bool = False,
    ) -> dict[str, Any]:
        """在指定范围内归一化权重并生成证据快照。

        只有同实验、同窗口、同方法的有效因子会进入分母；无效因子只被标注
        来源，不会被计入，也不会被摊到其他批次。
        """
        error = self._validate_scope(exp_code, window, method)
        if error:
            return {"ok": False, "message": error}
        if not confirm:
            return {"ok": False, "message": "须先确认实验、窗口与方法范围"}

        factors = self.scope_factors(exp_code, window, method, batch=batch)
        if not factors:
            return {"ok": False, "message": "该实验/窗口/方法范围下没有可归因因子"}

        valid: list[tuple[dict[str, Any], float]] = []
        invalid: list[dict[str, Any]] = []
        for factor in factors:
            value, reason = _parse_weight(factor.get("原始权重"))
            if value is None:
                invalid.append({**factor, "不可用原因": reason})
            else:
                valid.append((factor, value))

        denominator = round(sum(value for _, value in valid), 6)
        conclusive = bool(valid) and denominator > 0
        reason_text = self._inconclusive_reason(
            [f for f, _ in valid], denominator)

        detail: list[dict[str, Any]] = []
        for factor, value in valid:
            normalized = value / denominator if conclusive else 0.0
            row = store.find(self.MODULE, int(factor["id"]))
            if row is not None:
                row["原始权重"] = _fmt_weight(value)
                row["贡献权重"] = _fmt_weight(normalized)
                row["归一化分母"] = _fmt_weight(denominator)
                row["归一规则"] = NORMALIZATION_RULE
                row["status"] = "已归因" if conclusive else "归因失败"
                row["pending"] = False
                row["abnormal"] = not conclusive
                row["问题来源"] = ""
                row["归因结论"] = CONCLUSIVE_TEXT if conclusive else INCONCLUSIVE_TEXT
            detail.append({
                "贡献因子": factor["贡献因子"],
                "来源id": factor["id"],
                "归因批次": factor["归因批次"],
                "版次": factor["版次"],
                "原始权重": _fmt_weight(value),
                "归一权重": _fmt_weight(normalized) if conclusive else "0",
                "是否有效": True,
            })

        for factor in invalid:
            row = store.find(self.MODULE, int(factor["id"]))
            if row is not None:
                row["status"] = "归因失败"
                row["pending"] = False
                row["abnormal"] = True
                row["失败原因"] = factor["不可用原因"]
                row["问题来源"] = factor["问题来源"]
                row["归因结论"] = INCONCLUSIVE_TEXT
            detail.append({
                "贡献因子": factor["贡献因子"],
                "来源id": factor["id"],
                "归因批次": factor["归因批次"],
                "版次": factor["版次"],
                "原始权重": str(factor.get("原始权重", factor["贡献权重"])),
                "归一权重": "",
                "是否有效": False,
                "不可用原因": factor["不可用原因"],
                "问题来源": factor["问题来源"],
            })

        invisible_detail = [
            {
                "贡献因子": item["贡献因子"],
                "来源id": item["来源id"],
                "归因批次": item["归因批次"],
                "版次": item["版次"],
                "原始权重": item["原始权重"],
                "不可用原因": item["不可用原因"],
                "问题来源": item["问题来源"],
            }
            for item in detail if not item["是否有效"]
        ]

        previous = self._latest_evidence(exp_code, window, method)

        # 同一范围再次提交且结果未变化时复用原证据：未发生更正就不该把
        # 已发布报告引用的证据标记为「被替代」。
        if previous is not None and self._same_result(previous, detail, conclusive):
            for row in store.rows(self.MODULE):
                if _scope_key(row) != (exp_code, window, method):
                    continue
                row["证据编码"] = previous["证据编码"]
                row["证据版次"] = previous["版次"]
            return {
                "ok": conclusive,
                "message": (
                    f"范围 {exp_code}/{window}/{method} 结果未变化，"
                    f"沿用证据 {previous['证据编码']} {previous['版次']}"
                ),
                "证据": previous,
                "证据编码": previous["证据编码"],
                "归一化分母": previous["归一化分母"],
                "结论状态": previous["结论状态"],
                "复用": True,
            }

        version_no = len([
            e for e in _evidence_rows()
            if _scope_key(e) == (exp_code, window, method)
        ]) + 1
        evidence = {
            "证据编码": _next_evidence_code(),
            "证据类型": "窗口权重证据",
            "实验编码": exp_code,
            "数据窗口": window,
            "归因方法": method,
            "归因批次": batch,
            "版次": f"v{version_no}",
            "因子权重": detail,
            "有效因子数": len(valid),
            "无效因子": invisible_detail,
            "归一化分母": _fmt_weight(denominator) if conclusive else "0",
            "归一规则": NORMALIZATION_RULE,
            "结论状态": CONCLUSIVE_TEXT if conclusive else INCONCLUSIVE_TEXT,
            "不可出结论原因": reason_text,
            "确认人": actor,
            "创建时间": _now(),
            "替代证据": previous.get("证据编码", "") if previous else "",
            "被替代证据": "",
            "关联报告": [],
        }
        if previous is not None:
            previous["被替代证据"] = evidence["证据编码"]
        _evidence_rows().append(evidence)

        for row in store.rows(self.MODULE):
            if _scope_key(row) != (exp_code, window, method):
                continue
            if row.get("status") == "归因失败" and not row.get("问题来源"):
                continue
            row["证据编码"] = evidence["证据编码"]
            row["证据版次"] = evidence["版次"]

        report_code = self._enqueue_report(evidence) if conclusive else ""
        if report_code:
            evidence["关联报告"].append(report_code)

        if conclusive:
            message = (
                f"归因完成：{exp_code}/{window}/{method} 共 {len(valid)} 个有效因子，"
                f"已按同窗同方法归一（证据 {evidence['证据编码']} {evidence['版次']}）"
            )
            if report_code:
                message += f"，报告 {report_code} 已排队"
        else:
            message = (
                f"该范围不可出归因结论（证据 {evidence['证据编码']}）：{reason_text}"
            )
        return {
            "ok": conclusive,
            "message": message,
            "证据": evidence,
            "证据编码": evidence["证据编码"],
            "归一化分母": evidence["归一化分母"],
            "结论状态": evidence["结论状态"],
        }

    def retry_failed(self, entry_id: int) -> dict[str, Any]:
        """重试归因失败批次，切换归因方法后回到排队。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None or entry.get("status") != "归因失败":
            return {"ok": False, "message": "仅归因失败批次可重试"}
        method = str(entry.get("归因方法", "shapley"))
        entry["归因方法"] = "last_touch" if method == "shapley" else "shapley"
        entry["status"] = "排队中"
        entry["pending"] = True
        entry["abnormal"] = False
        entry["失败原因"] = ""
        entry["归因结论"] = ""
        return {"ok": True, "message": f"已切换为 {entry['归因方法']} 并重新排队"}

    def batch_run_queued(self) -> dict[str, Any]:
        """批量执行排队中的归因批次（按各自范围分组归一）。"""
        queued = [r for r in store.rows(self.MODULE) if r.get("status") == "排队中"]
        scopes = {_scope_key(row) for row in queued}
        done = 0
        for exp_code, window, method in scopes:
            if self.normalize_scope(
                exp_code, window, method, actor="批量归因", confirm=True
            ).get("ok"):
                done += 1
        return {"ok": True, "message": f"批量归因完成 {done} 个范围", "total": len(scopes)}

    # ------------------------------------------------------------------
    # 更正：必须带独立数据依据，旧证据保持不可变
    # ------------------------------------------------------------------

    def correct_factor(
        self,
        entry_id: int,
        new_weight: str,
        *,
        basis: str,
        source: str = "",
        actor: str = "",
    ) -> dict[str, Any]:
        """更正单个因子权重，并要求独立数据依据；旧证据不被改写。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "归因批次不存在"}
        if not str(basis).strip():
            return {"ok": False, "message": "更正必须提供独立数据依据，未记录更正"}
        value, reason = _parse_weight(new_weight)
        if value is None:
            return {"ok": False, "message": f"更正权重不可用：{reason}"}
        if str(source).strip() == "":
            return {"ok": False, "message": "更正必须指明数据来源"}

        before = str(entry.get("原始权重", entry.get("贡献权重", "")))
        version = str(entry.get("版次", "v1"))
        version_no = int(version.lstrip("v")) if version.lstrip("v").isdigit() else 1
        entry["原始权重"] = _fmt_weight(value)
        entry["贡献权重"] = _fmt_weight(value)
        entry["版次"] = f"v{version_no + 1}"
        entry["status"] = "排队中"
        entry["pending"] = True
        entry["abnormal"] = False
        entry["更正依据"] = str(basis)
        entry["更正来源"] = str(source)
        entry["更正时间"] = _now()
        entry["更正前权重"] = before
        entry["问题来源"] = ""

        _correction_rows().append({
            "id": len(_correction_rows()) + 1,
            "归因结果id": entry_id,
            "归因批次": entry.get("归因批次", ""),
            "实验编码": entry.get("实验编码", ""),
            "数据窗口": entry.get("数据窗口", ""),
            "归因方法": entry.get("归因方法", ""),
            "贡献因子": entry.get("贡献因子", ""),
            "更正前权重": before,
            "更正后权重": _fmt_weight(value),
            "更正依据": str(basis),
            "更正来源": str(source),
            "操作人": actor,
            "更正时间": _now(),
        })

        normalized = self.normalize_scope(
            str(entry.get("实验编码", "")),
            str(entry.get("数据窗口", "")),
            str(entry.get("归因方法", "")),
            actor=actor or "权重更正",
            confirm=True,
        )
        return {
            "ok": normalized.get("ok", False),
            "message": (
                f"因子 {entry.get('贡献因子')} 已更正为 {_fmt_weight(value)}，"
                f"并生成 {normalized.get('证据编码', '')} 版次证据；历史报告仍引用原证据"
            ),
            "更正": _correction_rows()[-1],
            "证据": normalized.get("证据"),
        }

    # ------------------------------------------------------------------
    # 证据查询与复算
    # ------------------------------------------------------------------

    def list_evidence(
        self,
        *,
        exp_code: str = "",
        window: str = "",
        method: str = "",
        batch: str = "",
    ) -> list[dict[str, Any]]:
        rows = _evidence_rows()
        result = []
        for row in rows:
            if exp_code and row.get("实验编码") != exp_code:
                continue
            if window and row.get("数据窗口") != window:
                continue
            if method and row.get("归因方法") != method:
                continue
            if batch and row.get("归因批次") != batch:
                continue
            result.append(row)
        return result

    def get_evidence(self, code: str) -> dict[str, Any]:
        evidence = _find_evidence(code)
        if evidence is None:
            return {"ok": False, "message": f"证据 {code} 不存在"}
        check = self.recompute_evidence(code)
        return {"ok": True, "证据": evidence, "复算": check}

    def recompute_evidence(self, code: str) -> dict[str, Any]:
        """凭证据快照复算历史权重，确认当时引用的具体权重与归一规则。"""
        evidence = _find_evidence(code)
        if evidence is None:
            return {"ok": False, "message": f"证据 {code} 不存在"}
        total = 0.0
        weights: list[dict[str, Any]] = []
        for item in evidence.get("因子权重", []):
            if not item.get("是否有效"):
                continue
            raw = float(item.get("原始权重", "0") or 0)
            total += raw
            weights.append({
                "贡献因子": item.get("贡献因子"),
                "归一权重": item.get("归一权重"),
                "原始权重": item.get("原始权重"),
            })
        recomputed = []
        if total > 0:
            for item in evidence.get("因子权重", []):
                if not item.get("是否有效"):
                    continue
                raw = float(item.get("原始权重", "0") or 0)
                recomputed.append({
                    "贡献因子": item.get("贡献因子"),
                    "复算权重": _fmt_weight(raw / total),
                    "记录权重": item.get("归一权重"),
                    "一致": abs(raw / total - float(item.get("归一权重", "0") or 0)) < 1e-6,
                })
        return {
            "ok": total > 0,
            "证据编码": code,
            "归因方法": evidence.get("归因方法"),
            "数据窗口": evidence.get("数据窗口"),
            "归一化分母": _fmt_weight(total),
            "归一规则": evidence.get("归一规则", NORMALIZATION_RULE),
            "复算明细": recomputed,
            "合计": _fmt_weight(sum(float(item["复算权重"]) for item in recomputed)),
            "是否被更正": bool(evidence.get("被替代证据")),
            "后续证据编码": evidence.get("被替代证据", ""),
        }

    @staticmethod
    def _enqueue_report(evidence: dict[str, Any]) -> str:
        """为一份可出结论的证据登记排队报告，报告按该证据的窗口/方法取证。"""
        rows = store.rows("report_gen")
        code = f"RPT-{evidence['证据编码']}"
        if any(row.get("报告编码") == code for row in rows):
            return code
        rows.append({
            "id": max((int(r.get("id", 0)) for r in rows), default=0) + 1,
            "报告编码": code,
            "实验编码": evidence.get("实验编码", ""),
            "报告模板": "归因分析模板",
            "数据窗口": evidence.get("数据窗口", ""),
            "归因方法": evidence.get("归因方法", ""),
            "生成状态": "排队中",
            "证据编码": evidence.get("证据编码", ""),
            "证据版次": evidence.get("版次", ""),
            "status": "排队中",
            "pending": True,
            "abnormal": False,
        })
        return code

    def _latest_evidence(self, exp_code: str, window: str, method: str) -> dict[str, Any] | None:
        matches = [
            row for row in _evidence_rows()
            if _scope_key(row) == (exp_code, window, method)
        ]
        return matches[-1] if matches else None

    @staticmethod
    def _same_result(
        previous: dict[str, Any],
        detail: list[dict[str, Any]],
        conclusive: bool,
    ) -> bool:
        """比较两次计算的因子权重明细是否逐项一致（版次变化也算结果变化）。"""
        old = previous.get("因子权重", [])
        if len(old) != len(detail):
            return False
        if bool(previous.get("结论状态") == CONCLUSIVE_TEXT) != conclusive:
            return False
        for before, after in zip(old, detail):
            if before.get("贡献因子") != after.get("贡献因子"):
                return False
            if before.get("版次") != after.get("版次"):
                return False
            if before.get("原始权重") != after.get("原始权重"):
                return False
            if before.get("归一权重") != after.get("归一权重"):
                return False
        return True

    # ------------------------------------------------------------------
    # 供其他模块消费
    # ------------------------------------------------------------------

    def consume_from_significance_test(self, exp_code: str) -> list[dict[str, Any]]:
        """读取显著性检验层的显著结果，确定可归因因子清单。"""
        factors = []
        for r in store.rows("significance_test"):
            if r.get("实验编码") != exp_code or r.get("status") != "已检验":
                continue
            try:
                if float(r.get("P值", "1.0")) < 0.05:
                    factors.append({
                        "贡献因子": r.get("指标编码", ""),
                        "置信区间": r.get("置信区间", ""),
                    })
            except ValueError:
                continue
        return factors

    def consume_from_metric_catalog(self, metric_code: str) -> dict[str, Any]:
        """读取指标口径中心的口径定义，校验归因因子是否可计算。"""
        metric = next(
            (m for m in store.rows("metric_catalog") if m.get("指标编码") == metric_code),
            None,
        )
        if metric is None:
            return {"ok": False, "message": f"口径 {metric_code} 不存在"}
        return {
            "ok": True,
            "计算口径": metric.get("计算口径", ""),
            "口径版本": metric.get("口径版本", ""),
            "状态": metric.get("status", ""),
        }

    def export_factor_weights(self, exp_code: str) -> list[dict[str, Any]]:
        """导出实验的因子贡献权重清单（附带范围，避免跨窗口混用）。"""
        return [
            {
                "归因批次": r.get("归因批次", ""),
                "实验编码": r.get("实验编码", ""),
                "数据窗口": r.get("数据窗口", ""),
                "归因方法": r.get("归因方法", ""),
                "版次": r.get("版次", ""),
                "贡献因子": r.get("贡献因子", ""),
                "贡献权重": r.get("贡献权重", ""),
                "证据编码": r.get("证据编码", ""),
            }
            for r in store.rows(self.MODULE)
            if r.get("实验编码") == exp_code and r.get("status") == "已归因"
        ]

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    @staticmethod
    def _validate_scope(exp_code: str, window: str, method: str) -> str:
        if not exp_code.strip():
            return "缺少实验编码，无法确认计算范围"
        if not window.strip():
            return "缺少数据窗口，无法确认计算范围"
        if not method.strip():
            return "缺少归因方法，无法确认计算范围"
        return ""

    @staticmethod
    def _inconclusive_reason(valid: list[Any], denominator: float) -> str:
        if not valid:
            return "没有可解析且非负的合法因子，不能分摊到其他批次"
        if denominator <= 0:
            return "有效因子总权重为零，无法确定归一化分母"
        return ""
