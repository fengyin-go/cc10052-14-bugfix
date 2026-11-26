<template>
  <section class="scope-panel" data-testid="report-evidence-panel">
    <header class="scope-head">
      <div>
        <h3>报告取证请求</h3>
        <p class="page-desc">
          打开取证请求即展示报告实际采用的因子权重与归一规则；报告只按所选窗口与方法消费证据。
        </p>
      </div>
      <span class="scope-badge" :data-status="evidence?.结论状态 ?? '未取证'">
        {{ evidence?.结论状态 ?? '未取证' }}
      </span>
    </header>

    <form class="analysis-form" @submit.prevent="loadEvidence">
      <label>
        <span>报告 id</span>
        <input v-model="reportId" data-testid="report-id" placeholder="如 1" />
      </label>
      <button class="btn primary" type="submit" data-testid="report-evidence-load">打开取证请求</button>
    </form>

    <form class="analysis-form" @submit.prevent="generate">
      <label>
        <span>数据窗口</span>
        <input v-model="draftWindow" data-testid="report-gen-window" placeholder="如 最近7天" />
      </label>
      <label>
        <span>归因方法</span>
        <select v-model="draftMethod" data-testid="report-gen-method">
          <option value="shapley">shapley</option>
          <option value="last_touch">last_touch</option>
        </select>
      </label>
      <label>
        <span>指定证据（可选）</span>
        <input v-model="draftEvidence" data-testid="report-gen-evidence" placeholder="如 EV-0001" />
      </label>
      <button class="btn" type="submit" data-testid="report-generate">按所选范围生成</button>
    </form>

    <p v-if="message" class="error-text" data-testid="report-evidence-message">{{ message }}</p>
    <p v-if="generateMessage" class="scope-message" data-testid="report-generate-message">
      {{ generateMessage }}
    </p>

    <template v-if="evidence?.ok">
      <div class="scope-grid">
        <article class="scope-card">
          <span class="stat-label">数据窗口</span>
          <strong class="stat-value" data-testid="report-window">{{ evidence.数据窗口 }}</strong>
        </article>
        <article class="scope-card">
          <span class="stat-label">归因方法</span>
          <strong class="stat-value" data-testid="report-method">{{ evidence.归因方法 }}</strong>
        </article>
        <article class="scope-card">
          <span class="stat-label">归一化分母</span>
          <strong class="stat-value" data-testid="report-denominator">{{ evidence.归一化分母 }}</strong>
        </article>
      </div>
      <p v-if="evidence.证据是否已被更正" class="error-text" data-testid="report-superseded">
        该报告引用的证据随后被更正（后续证据 {{ evidence.后续证据编码 }}），
        报告仍按原证据复算。
      </p>
      <table class="data-table" data-testid="report-weight-table">
        <thead>
          <tr><th>贡献因子</th><th>贡献权重</th><th>原始权重</th><th>因子版次</th><th>证据编码</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in evidence.实际采用权重" :key="`${item.贡献因子}-${item.版次}`">
            <td>{{ item.贡献因子 }}</td>
            <td>{{ item.贡献权重 }}</td>
            <td>{{ item.原始权重 }}</td>
            <td>{{ item.版次 }}</td>
            <td>{{ item.证据编码 }}</td>
          </tr>
        </tbody>
      </table>
      <p class="scope-rule" data-testid="report-rule">归一规则：{{ evidence.归一规则 }}</p>
      <table v-if="evidence.复算" class="data-table" data-testid="report-recompute-table">
        <thead>
          <tr><th>贡献因子</th><th>记录权重</th><th>复算权重</th><th>一致</th></tr>
        </thead>
        <tbody>
          <tr v-for="item in evidence.复算.复算明细" :key="item.贡献因子">
            <td>{{ item.贡献因子 }}</td>
            <td>{{ item.记录权重 }}</td>
            <td>{{ item.复算权重 }}</td>
            <td>{{ item.一致 ? '一致' : '不一致' }}</td>
          </tr>
        </tbody>
      </table>
      <p class="scope-rule" data-testid="report-recompute-total">
        复算合计：{{ evidence.复算?.合计 }}
      </p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'

import { fetchReportEvidence, generateReportWithScope } from '@/api/attribution'
import type { ReportEvidence } from '@/data/types'

const reportId = ref('1')
const evidence = ref<ReportEvidence | null>(null)
const message = ref('')
const generateMessage = ref('')
const draftWindow = ref('最近7天')
const draftMethod = ref('shapley')
const draftEvidence = ref('')

async function loadEvidence() {
  message.value = ''
  try {
    evidence.value = await fetchReportEvidence(Number(reportId.value))
    if (!evidence.value.ok) {
      message.value = evidence.value.message ?? '取证失败'
      return
    }
    draftWindow.value = evidence.value.数据窗口 || draftWindow.value
    draftMethod.value = evidence.value.归因方法 || draftMethod.value
    draftEvidence.value = evidence.value.证据?.证据编码 ?? ''
  } catch (error) {
    evidence.value = null
    message.value = error instanceof Error ? error.message : '取证请求失败'
  }
}

async function generate() {
  generateMessage.value = ''
  message.value = ''
  try {
    const result = await generateReportWithScope(Number(reportId.value), {
      数据窗口: draftWindow.value,
      归因方法: draftMethod.value,
      归因证据: draftEvidence.value,
    })
    generateMessage.value = result.message
    await loadEvidence()
  } catch (error) {
    message.value = error instanceof Error ? error.message : '报告生成失败'
  }
}

watch(reportId, () => {
  evidence.value = null
})
</script>

<style scoped>
.scope-panel { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; margin: 12px 0; }
.scope-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.scope-head h3 { margin: 0; }
.scope-badge { font-size: 12px; padding: 3px 10px; border-radius: 999px; background: #eef2f7; color: var(--muted); }
.scope-badge[data-status="可出归因结论"] { background: #e7f8ee; color: #11703a; }
.scope-badge[data-status="不可出归因结论"] { background: #fde8e8; color: #b42318; }
.scope-grid { display: flex; gap: 12px; margin: 10px 0; }
.scope-card { flex: 1; border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
.scope-rule { color: var(--muted); font-size: 12px; }
.scope-message { color: #11703a; font-size: 13px; }
</style>
