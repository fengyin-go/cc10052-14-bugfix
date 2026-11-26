/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 归因范围内单个因子的取证信息：同名因子靠批次/版次/来源区分。 */
export type AttributionFactor = {
  id?: number
  归因批次: string
  实验编码: string
  数据窗口: string
  归因方法: string
  版次: string
  贡献因子: string
  贡献权重: string
  原始权重: string
  状态: string
  是否有效: boolean
  不可用原因: string
  问题来源: string
}

export type AttributionScopePreview = {
  ok: boolean
  message?: string
  实验编码: string
  数据窗口: string
  归因方法: string
  因子: AttributionFactor[]
  有效因子数: number
  无效因子: AttributionFactor[]
  归一化分母: string
  归一规则: string
  结论状态: string
  不可出结论原因: string
}

export type AttributionEvidenceItem = {
  贡献因子: string
  来源id: number
  归因批次: string
  版次: string
  原始权重: string
  归一权重: string
  是否有效: boolean
  不可用原因?: string
  问题来源?: string
}

export type AttributionEvidence = {
  证据编码: string
  证据类型: string
  实验编码: string
  数据窗口: string
  归因方法: string
  归因批次: string
  版次: string
  因子权重: AttributionEvidenceItem[]
  有效因子数: number
  无效因子: AttributionEvidenceItem[]
  归一化分母: string
  归一规则: string
  结论状态: string
  不可出结论原因: string
  确认人: string
  创建时间: string
  替代证据: string
  被替代证据: string
  关联报告: string[]
}

export type RecomputeResult = {
  ok: boolean
  证据编码: string
  归因方法: string
  数据窗口: string
  归一化分母: string
  归一规则: string
  复算明细: {
    贡献因子: string
    复算权重: string
    记录权重: string
    一致: boolean
  }[]
  合计: string
  是否被更正: boolean
  后续证据编码: string
}

export type ReportEvidence = {
  ok: boolean
  message?: string
  实际采用权重: {
    贡献因子: string
    贡献权重: string
    原始权重: string
    版次: string
    证据编码: string
    归因方法: string
    数据窗口: string
    是否有效: boolean
  }[]
  数据窗口: string
  归因方法: string
  归一化分母: string
  归一规则: string
  结论状态: string
  复算: RecomputeResult
  证据是否已被更正: boolean
  后续证据编码: string
  证据?: AttributionEvidence
}
