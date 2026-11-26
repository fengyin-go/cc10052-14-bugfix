# 实验指标分析与归因评估平台

支撑AB实验分组、指标口径计算、显著性检验、归因分析与报告分发的实验评估平台

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8022/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5202/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8022`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 事件接入 | `event_stream` | 事件定义 | 事件编码、事件名称、属性字段 |
| 实验设计 | `exp_design` | 实验方案 | 实验编码、实验名称、分组策略 |
| 分组分配器 | `variant_assign` | 分组结果 | 分配批次、用户标识、实验编码 |
| 指标口径中心 | `metric_catalog` | 指标定义 | 指标编码、指标名称、计算口径 |
| 指标计算作业 | `metric_compute` | 计算作业 | 作业名称、指标编码、计算窗口 |
| 显著性检验 | `significance_test` | 检验结果 | 检验批次、实验编码、指标编码 |
| 归因分析器 | `attr_analysis` | 归因结果 | 归因批次、实验编码、贡献因子 |
| 人群圈选器 | `cohort_builder` | 人群包 | 人群编码、人群名称、圈选条件 |
| 报告生成器 | `report_gen` | 分析报告 | 报告编码、实验编码、报告模板 |
| 报告分发 | `report_dist` | 分发记录 | 分发批次、报告编码、接收方 |
| 窗口调度器 | `window_scheduler` | 调度计划 | 计划名称、指标编码、窗口粒度 |
| 数据时效监控 | `data_freshness` | 时效记录 | 监控对象、数据域、最新水位 |
| 指标异常检测 | `anomaly_metric` | 异常事件 | 异常编号、指标编码、基线区间 |
| 实验归档库 | `exp_archive` | 归档实验 | 实验编码、结束时间、结论摘要 |
| 样本量核对 | `sample_ratio` | 核对结果 | 核对批次、实验编码、计划比例 |
| AA预检器 | `aa_check` | AA检验 | 检验编码、实验编码、检验窗口 |
| 切片分析器 | `segment_slice` | 切片结果 | 切片批次、实验编码、切片维度 |
| 曝光日志接入 | `exposure_log` | 曝光记录 | 日志批次、实验编码、用户标识 |
| 结论评审队列 | `conclusion_review` | 评审记录 | 记录编号、实验编码、评审结论 |
| 指标查询服务 | `metric_api` | 查询接口 | 接口编码、指标编码、服务对象 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载真实业务差异并维持36题位容量。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 归因归一化与报告取证

归因因子必须带「实验编码 + 数据窗口 + 归因方法」，页面上同名因子靠这三项
区分归属范围，靠「版次」区分更正后的提交。

- 归一化范围：只有同实验、同窗口、同方法的有效因子共享归一化分母；
  其他窗口/方法的因子绝不并入同一组。
- 无效因子：无法解析或负值的权重会被剔除并在证据里标注来源
  （`问题来源`），既不参与分母，也不分摊给其他批次。
- 不可出结论：有效因子总权重为零或没有合法因子时，该范围标记为
  「不可出归因结论」，报告生成会被拒绝且不写入归因明细。
- 窗口权重证据：每次提交按范围生成不可变的 `EV-xxxx` 快照（含因子原始/
  归一权重、分母、归一规则、版次、关联报告）；同一范围结果未变化时复用
  原证据，不产生新版本。
- 更正：只接受带「独立数据依据 + 数据来源」的更正，旧证据不被改写，
  更正另起证据版次，历史报告仍可凭原快照复算当时的权重。
- 报告取证：报告只按自身声明的窗口/方法消费证据，退回补来的其他范围
  会被拒绝混用；`POST /api/report_gen/{id}/evidence` 展示实际采用的
  因子权重、归一化分母与归一规则，并给出复算校验。

关键接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/attr_analysis/scope/preview` | 按实验/窗口/方法确认计算范围 |
| POST | `/api/attr_analysis/scope/run` | 按确认范围归一化并生成证据 |
| GET | `/api/attr_analysis/evidence` | 按范围查询证据 |
| GET | `/api/attr_analysis/evidence/{code}` | 读取证据并凭快照复算 |
| POST | `/api/attr_analysis/{id}/correction` | 带独立依据的因子更正 |
| POST | `/api/report_gen/{id}/evidence` | 报告取证请求 |
| POST | `/api/report_gen/{id}/generate` | 按所选窗口/方法生成报告 |

回归测试：

```bash
cd backend && .venv/bin/python -m unittest discover -s tests -v
```

领域：数据工程
子方向：数据分析与数据应用
