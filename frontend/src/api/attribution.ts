import { request } from './client'
import type {
  AttributionEvidence,
  AttributionScopePreview,
  ReportEvidence,
} from '@/data/types'

/** 归因取证与报告取证接口：页面按实验/窗口/方法确认范围并回查证据。 */

export type ScopeInput = {
  expCode: string
  window: string
  method: string
  batch?: string
}

export async function previewAttributionScope(
  scope: ScopeInput,
): Promise<AttributionScopePreview> {
  const response = await request('/api/attr_analysis/scope/preview', {
    method: 'POST',
    body: JSON.stringify({
      实验编码: scope.expCode,
      数据窗口: scope.window,
      归因方法: scope.method,
      归因批次: scope.batch ?? '',
    }),
  })
  return await response.json()
}

export async function runAttributionScope(
  scope: ScopeInput,
  actor = '归因复核',
): Promise<{
  ok: boolean
  message: string
  证据?: AttributionEvidence
  证据编码?: string
  归一化分母?: string
  结论状态?: string
}> {
  const response = await request('/api/attr_analysis/scope/run', {
    method: 'POST',
    body: JSON.stringify({
      实验编码: scope.expCode,
      数据窗口: scope.window,
      归因方法: scope.method,
      归因批次: scope.batch ?? '',
      确认人: actor,
      确认计算范围: true,
    }),
  })
  return await response.json()
}

export async function listAttributionEvidence(
  filters: Partial<ScopeInput> = {},
): Promise<{ items: AttributionEvidence[]; total: number }> {
  const query = new URLSearchParams()
  if (filters.expCode) query.set('exp_code', filters.expCode)
  if (filters.window) query.set('window', filters.window)
  if (filters.method) query.set('method', filters.method)
  if (filters.batch) query.set('batch', filters.batch)
  const response = await request(`/api/attr_analysis/evidence?${query.toString()}`)
  return await response.json()
}

export async function getAttributionEvidence(
  code: string,
): Promise<{ ok: boolean; message?: string; 证据?: AttributionEvidence }> {
  const response = await request(
    `/api/attr_analysis/evidence/${encodeURIComponent(code)}`,
  )
  return await response.json()
}

export async function correctAttributionFactor(
  entryId: number,
  payload: { 贡献权重: string; 更正依据: string; 更正来源: string; 操作人?: string },
): Promise<{ ok: boolean; message: string; 证据?: AttributionEvidence }> {
  const response = await request(`/api/attr_analysis/${entryId}/correction`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}

export async function fetchReportEvidence(entryId: number): Promise<ReportEvidence> {
  const response = await request(`/api/report_gen/${entryId}/evidence`, {
    method: 'POST',
  })
  return await response.json()
}

export async function generateReportWithScope(
  entryId: number,
  payload: { 数据窗口: string; 归因方法: string; 归因证据?: string; 结论说明?: string },
): Promise<{ ok: boolean; message: string }> {
  const response = await request(`/api/report_gen/${entryId}/generate`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return await response.json()
}
