"""归因归一化与报告取证的回归测试。

直接用标准库 unittest，避免给运行环境引入额外依赖：
    cd backend && .venv/bin/python -m unittest discover -s tests -v
"""
from __future__ import annotations

import unittest

from app.services import service_for
from app.services.attr_analysis import (
    CONCLUSIVE_TEXT,
    INCONCLUSIVE_TEXT,
    AttrAnalysisService,
    EVIDENCE_TABLE,
)
from app.services.report_gen import ReportGenService
from app.store import store


def reset_rows() -> None:
    """每个用例前清空并重建本次场景的数据，避免用例之间互相污染。"""
    attr = store.rows("attr_analysis")
    attr.clear()
    attr.extend([
        {
            "id": 1, "status": "排队中", "pending": True, "abnormal": False,
            "归因批次": "AT-S", "实验编码": "EXP-A", "数据窗口": "最近7天",
            "贡献因子": "a", "贡献权重": "1", "归因方法": "shapley", "版次": "v1",
        },
        {
            "id": 2, "status": "排队中", "pending": True, "abnormal": False,
            "归因批次": "AT-S", "实验编码": "EXP-A", "数据窗口": "最近7天",
            "贡献因子": "b", "贡献权重": "1", "归因方法": "shapley", "版次": "v1",
        },
        {
            "id": 3, "status": "排队中", "pending": True, "abnormal": False,
            "归因批次": "AT-L", "实验编码": "EXP-A", "数据窗口": "最近7天",
            "贡献因子": "a", "贡献权重": "2", "归因方法": "last_touch", "版次": "v1",
        },
    ])
    reports = store.rows("report_gen")
    reports.clear()
    reports.extend([
        {
            "id": 1, "status": "排队中", "pending": True, "abnormal": False,
            "报告编码": "RPT-1", "实验编码": "EXP-A", "报告模板": "归因分析模板",
            "数据窗口": "最近7天", "归因方法": "shapley", "生成状态": "排队中",
        },
        {
            "id": 2, "status": "排队中", "pending": True, "abnormal": False,
            "报告编码": "RPT-2", "实验编码": "EXP-A", "报告模板": "归因分析模板",
            "数据窗口": "最近7天", "归因方法": "last_touch", "生成状态": "排队中",
        },
    ])
    sig = store.rows("significance_test")
    sig.clear()
    sig.extend([
        {"id": 1, "status": "已检验", "实验编码": "EXP-A", "指标编码": "a",
         "P值": "0.01", "置信区间": "[0.1, 0.2]"},
        {"id": 2, "status": "已检验", "实验编码": "EXP-A", "指标编码": "b",
         "P值": "0.02", "置信区间": "[0.05, 0.15]"},
    ])
    store.rows(EVIDENCE_TABLE).clear()
    store.rows("_attribution_corrections").clear()
    store.rows("report_dist").clear()


class AttributionScopeTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_rows()
        self.attr: AttrAnalysisService = service_for("attr_analysis")  # type: ignore[assignment]
        self.report: ReportGenService = service_for("report_gen")  # type: ignore[assignment]

    def test_same_window_same_method_share_denominator_only(self) -> None:
        shapley = self.attr.normalize_scope(
            "EXP-A", "最近7天", "shapley", confirm=True)
        self.assertTrue(shapley["ok"])
        weights = {item["贡献因子"]: item["归一权重"] for item in shapley["证据"]["因子权重"]}
        self.assertEqual(weights, {"a": "0.5", "b": "0.5"})
        self.assertEqual(shapley["证据"]["归一化分母"], "2")

        last_touch = self.attr.normalize_scope(
            "EXP-A", "最近7天", "last_touch", confirm=True)
        weights = {item["贡献因子"]: item["归一权重"] for item in last_touch["证据"]["因子权重"]}
        # last_touch 只有 a=2，归一后为 1；shapley 的两个因子不能混入。
        self.assertEqual(weights, {"a": "1"})
        self.assertEqual(last_touch["证据"]["归一化分母"], "2")

    def test_other_window_does_not_join_denominator(self) -> None:
        self.attr.normalize_scope("EXP-A", "最近7天", "shapley", confirm=True)
        store.rows("attr_analysis").append({
            "id": 9, "status": "排队中", "归因批次": "AT-14", "实验编码": "EXP-A",
            "数据窗口": "最近14天", "贡献因子": "a", "贡献权重": "8",
            "归因方法": "shapley",
        })
        preview = self.attr.preview_scope("EXP-A", "最近7天", "shapley")
        self.assertEqual(preview["归一化分母"], "2")
        self.assertEqual({f["贡献因子"] for f in preview["因子"]}, {"a", "b"})

    def test_invalid_and_negative_weights_are_flagged_not_shared(self) -> None:
        rows = store.rows("attr_analysis")
        rows.extend([
            {"id": 4, "status": "排队中", "归因批次": "AT-BAD", "实验编码": "EXP-A",
             "数据窗口": "最近7天", "贡献因子": "c", "贡献权重": "oops",
             "归因方法": "shapley"},
            {"id": 5, "status": "排队中", "归因批次": "AT-BAD", "实验编码": "EXP-A",
             "数据窗口": "最近7天", "贡献因子": "d", "贡献权重": "-1",
             "归因方法": "shapley"},
        ])
        result = self.attr.normalize_scope("EXP-A", "最近7天", "shapley", confirm=True)
        self.assertTrue(result["ok"])
        invalid = {item["贡献因子"]: item for item in result["证据"]["无效因子"]}
        self.assertEqual(set(invalid), {"c", "d"})
        self.assertIn("无法解析", invalid["c"]["不可用原因"])
        self.assertIn("负值", invalid["d"]["不可用原因"])
        self.assertTrue(all(item["问题来源"] for item in invalid.values()))
        weights = {
            item["贡献因子"]: item["归一权重"]
            for item in result["证据"]["因子权重"] if item["是否有效"]
        }
        self.assertEqual(weights, {"a": "0.5", "b": "0.5"})
        self.assertEqual(result["证据"]["归一化分母"], "2")

    def test_zero_total_marks_inconclusive(self) -> None:
        for row in store.rows("attr_analysis"):
            if row.get("归因方法") == "shapley":
                row["贡献权重"] = "0"
        result = self.attr.normalize_scope("EXP-A", "最近7天", "shapley", confirm=True)
        self.assertFalse(result["ok"])
        self.assertEqual(result["结论状态"], INCONCLUSIVE_TEXT)
        self.assertEqual(store.find("attr_analysis", 1)["status"], "归因失败")

    def test_scope_requires_window_and_method(self) -> None:
        preview = self.attr.preview_scope("EXP-A", "", "shapley")
        self.assertFalse(preview["ok"])
        preview = self.attr.preview_scope("EXP-A", "最近7天", "")
        self.assertFalse(preview["ok"])
        unconfirmed = self.attr.normalize_scope("EXP-A", "最近7天", "shapley")
        self.assertFalse(unconfirmed["ok"])
        self.assertEqual(store.rows(EVIDENCE_TABLE), [])

    def test_correction_requires_independent_basis(self) -> None:
        result = self.attr.correct_factor(2, "3", basis="", source="metric_compute#1")
        self.assertFalse(result["ok"])
        self.assertEqual(store.find("attr_analysis", 2)["贡献权重"], "1")
        result = self.attr.correct_factor(2, "3", basis="重算批B-0901", source="")
        self.assertFalse(result["ok"])


class ReportEvidenceTest(unittest.TestCase):
    def setUp(self) -> None:
        reset_rows()
        self.attr: AttrAnalysisService = service_for("attr_analysis")  # type: ignore[assignment]
        self.report: ReportGenService = service_for("report_gen")  # type: ignore[assignment]
        self.attr.normalize_scope("EXP-A", "最近7天", "shapley", confirm=True)
        self.attr.normalize_scope("EXP-A", "最近7天", "last_touch", confirm=True)

    def test_report_uses_its_own_window_and_method(self) -> None:
        shapley = self.report.generate_report(1, window="最近7天", method="shapley")
        self.assertTrue(shapley["ok"])
        detail = {row["贡献因子"]: row["贡献权重"] for row in shapley["entry"]["归因明细"]}
        self.assertEqual(detail, {"a": "0.5", "b": "0.5"})

        last_touch = self.report.generate_report(2, window="最近7天", method="last_touch")
        self.assertTrue(last_touch["ok"])
        detail = {row["贡献因子"]: row["贡献权重"] for row in last_touch["entry"]["归因明细"]}
        self.assertEqual(detail, {"a": "1"})

    def test_report_rejects_evidence_from_other_scope(self) -> None:
        shapley_evidence = self.attr.list_evidence(
            exp_code="EXP-A", method="shapley")[-1]["证据编码"]
        result = self.report.generate_report(
            2, window="最近7天", method="last_touch", evidence_code=shapley_evidence)
        self.assertFalse(result["ok"])
        self.assertIn("拒绝混用", result["message"])
        self.assertEqual(store.find("report_gen", 2)["status"], "生成失败")

    def test_report_evidence_shows_weights_and_rule(self) -> None:
        self.report.generate_report(1, window="最近7天", method="shapley")
        payload = self.report.report_evidence(1)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["数据窗口"], "最近7天")
        self.assertEqual(payload["归因方法"], "shapley")
        self.assertEqual(payload["归一化分母"], "2")
        self.assertIn("同一数据窗口", payload["归一规则"])
        weights = {row["贡献因子"]: row["贡献权重"] for row in payload["实际采用权重"]}
        self.assertEqual(weights, {"a": "0.5", "b": "0.5"})
        self.assertTrue(all(row["一致"] for row in payload["复算"]["复算明细"]))

    def test_history_recomputes_original_weights_and_correction_is_new_version(self) -> None:
        self.report.generate_report(1, window="最近7天", method="shapley")
        old_code = store.find("report_gen", 1)["证据编码"]
        correction = self.attr.correct_factor(
            2, "3", basis="重算批B-0901", source="metric_compute#42", actor="alice")
        self.assertTrue(correction["ok"])
        new_code = correction["证据"]["证据编码"]
        self.assertNotEqual(old_code, new_code)

        old = self.attr.get_evidence(old_code)["证据"]
        old_weights = {row["贡献因子"]: row["归一权重"] for row in old["因子权重"]}
        self.assertEqual(old_weights, {"a": "0.5", "b": "0.5"})
        self.assertEqual(old["被替代证据"], new_code)

        payload = self.report.report_evidence(1)
        self.assertTrue(payload["证据是否已被更正"])
        self.assertEqual(payload["后续证据编码"], new_code)
        self.assertEqual(
            {row["贡献因子"]: row["贡献权重"] for row in payload["实际采用权重"]},
            {"a": "0.5", "b": "0.5"},
        )
        recompute = payload["复算"]
        self.assertEqual(recompute["合计"], "1")
        self.assertTrue(all(row["一致"] for row in recompute["复算明细"]))

        new_weights = {row["贡献因子"]: row["归一权重"] for row in correction["证据"]["因子权重"]}
        self.assertEqual(new_weights, {"a": "0.25", "b": "0.75"})

    def test_report_refuses_when_scope_inconclusive(self) -> None:
        for row in store.rows("attr_analysis"):
            if row.get("归因方法") == "shapley":
                row["贡献权重"] = "0"
                row["原始权重"] = "0"
        self.attr.normalize_scope("EXP-A", "最近7天", "shapley", confirm=True)
        result = self.report.generate_report(1, window="最近7天", method="shapley")
        self.assertFalse(result["ok"])
        self.assertIn(INCONCLUSIVE_TEXT, result["message"])
        self.assertEqual(store.find("report_gen", 1)["status"], "生成失败")


class InconclusiveContractTest(unittest.TestCase):
    def test_conclusive_constant_text(self) -> None:
        self.assertEqual(CONCLUSIVE_TEXT, "可出归因结论")


if __name__ == "__main__":
    unittest.main()
