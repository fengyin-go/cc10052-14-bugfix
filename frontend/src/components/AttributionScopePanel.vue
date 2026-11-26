<template>
  <section class="scope-panel" data-testid="attribution-scope-panel">
    <header class="scope-head">
      <div>
        <h3>确认归因计算范围</h3>
        <p class="page-desc">
          按实验、数据窗口与归因方法确认范围；只有同窗同方法的有效因子共享归一化分母。
        </p>
      </div>
      <span class="scope-badge" :data-status="preview?.结论状态 ?? '未确认'">
        {{ preview?.结论状态 ?? '范围未确认' }}
      </span>
    </header>

    <form class="analysis-form" @submit.prevent="loadPreview">
      <label>
        <span>实验编码</span>
        <input v-model="scope.expCode" data-testid="scope-exp" placeholder="如 EXP_-0003" required />
      </label>
      <label>
        <span>数据窗口</span>
        <input v-model="scope.window" data-testid="scope-window" placeholder="如 最近7天" required />
      </label>
      <label>
        <span>归因方法</span>
        <select v-model="scope.method" data-testid="scope-method">
          <option value="shapley">shapley</option>
          <option value="last_touch">last_touch</option>
        </select>
      </label>
      <label>
        <span>归因批次（可选）</span>
        <input v-model="scope.batch" data-testid="scope-batch" placeholder="留空=整个范围" />
      </label>
      <button class="btn" type="submit" data-testid="scope-preview">确认范围</button>
      <button
        class="btn primary"
        type="button"
        data-testid="scope-run"
        :disabled="!preview?.ok || running"
        @click="submitScope"
      >
        {{ running ? '提交中…' : '按此范围开始归因' }}
      </button>
    </form>

    <p v-if="message" class="scope-message" data-testid="scope-message">{{ message }}</p>
    <p v-if="errorMessage" class="error-text" data-testid="scope-error">{{ errorMessage }}</p>

    <div v-if="preview?.ok" class="scope-grid">
      <article class="scope-card">
        <span class="stat-label">归一化分母</span>
        <strong class="stat-value" data-testid="scope-denominator">{{ preview.归一化分母 }}</strong>
      </article>
      <article class="scope-card">
        <span class="stat-label">有效因子</span>
        <strong class="stat-value" data-testid="scope-valid-count">{{ preview.有效因子数 }}</strong>
      </article>
      <article class="scope-card">
        <span class="stat-label">无效因子</span>
        <strong class="stat-value" data-testid="scope-invalid-count">{{ preview.无效因子.length }}</strong>
      </article>
    </div>

    <p v-if="preview && !preview.ok" class="error-text">{{ preview.message }}</p>
    <p v-if="preview?.不可出结论原因" class="error-text" data-testid="scope-inconclusive">
      {{ preview.不可出结论原因 }}
    </p>

    <table v-if="preview?.因子?.length" class="data-table" data-testid="scope-factor-table">
      <thead>
        <tr>
          <th>归因批次</th>
          <th>提交版次</th>
          <th>贡献因子</th>
          <th>原始权重</th>
          <th>是否有效</th>
          <th>说明 / 来源</th>
        </tr>
      </thead>
      <tbody>
        <tr
          v-for="factor in preview.因子"
          :key="`${factor.归因批次}-${factor.贡献因子}-${factor.id}`"
          :data-testid="`scope-factor-${factor.归因批次}-${factor.贡献因子}`"
        >
          <td>{{ factor.归因批次 }}</td>
          <td>{{ factor.版次 }}</td>
          <td>{{ factor.贡献因子 }}</td>
          <td>{{ factor.原始权重 }}</td>
          <td>{{ factor.是否有效 ? '有效' : '无效' }}</td>
          <td>
            <span v-if="factor.是否有效">计入分母</span>
            <span v-else class="error-text">
              {{ factor.不可用原因 }}（{{ factor.问题来源 }}）
            </span>
          </td>
        </tr>
      </tbody>
    </table>
    <p v-if="preview?.归一规则" class="scope-rule" data-testid="scope-rule">
      归一规则：{{ preview.归一规则 }}
    </p>

    <section class="evidence-block">
      <header class="scope-head">
        <h4>窗口权重证据</h4>
        <button class="btn ghost" type="button" data-testid="refresh-evidence" @click="loadEvidence">
          刷新证据
        </button>
      </header>
      <p v-if="!evidence.length" class="page-desc" data-testid="evidence-empty">
        该范围暂无证据，提交归因后生成。
      </p>
      <table v-else class="data-table" data-testid="evidence-table">
        <thead>
          <tr>
            <th>证据编码</th>
            <th>版次</th>
            <th>窗口</th>
            <th>方法</th>
            <th>归一化分母</th>
            <th>结论</th>
            <th>关联报告</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="item in evidence"
            :key="item.证据编码"
            :data-testid="`evidence-${item.证据编码}`"
            @click="selectEvidence(item)"
          >
            <td>{{ item.证据编码 }}</td>
            <td>{{ item.版次 }}</td>
            <td>{{ item.数据窗口 }}</td>
            <td>{{ item.归因方法 }}</td>
            <td>{{ item.归一化分母 }}</td>
            <td>{{ item.结论状态 }}</td>
            <td>{{ item.关联报告.join('、') || '—' }}</td>
          </tr>
        </tbody>
      </table>
      <div v-if="selected" class="evidence-detail" data-testid="evidence-detail">
        <h4>
          {{ selected.证据编码 }} {{ selected.版次 }} 明细
          <span v-if="selected.被替代证据" class="error-text">
            （已被 {{ selected.被替代证据 }} 替代）
          </span>
        </h4>
        <p class="page-desc">
          {{ selected.数据窗口 }} / {{ selected.归因方法 }} · 分母 {{ selected.归一化分母 }}
        </p>
        <table class="data-table">
          <thead>
            <tr><th>贡献因子</th><th>外来源批次</th><th>因子版次</th><th>原始权重</th><th>归一权重</th><th>是否有效</th></tr>
          </thead>
          <tbody>
            <tr v-for="item in selected.因子权重" :key="`${item.归因批次}-${item.贡献因子}`">
              <td>{{ item.贡献因子 }}</td>
              <td>{{ item.归因批次 }}</td>
              <td>{{ item.版次 }}</td>
              <td>{{ item.原始权重 }}</td>
              <td>{{ item.归一权重 }}</td>
              <td>{{ item.是否有效 ? '有效' : `无效：${item.不可用原因}` }}</td>
            </tr>
          </tbody>
        </table>
        <p class="scope-rule">{{ selected.归一规则 }}</p>
      </div>
    </section>

    <section class="correction-block" data-testid="correction-block">
      <h4>因子权重更正（需独立数据依据）</h4>
      <form class="analysis-form" @submit.prevent="submitCorrection">
        <label>
          <span>因子记录 id</span>
          <input v-model="correction.entryId" data-testid="correction-entry" placeholder="列表中的行 id" required />
        </label>
        <label>
          <span>更正后权重</span>
          <input v-model="correction.weight" data-testid="correction-weight" required />
        </label>
        <label>
          <span>数据依据</span>
          <input v-model="correction.basis" data-testid="correction-basis" placeholder="如重算批 B-0901 结果" required />
        </label>
        <label>
          <span>数据来源</span>
          <input v-model="correction.source" data-testid="correction-source" placeholder="如 metric_compute#42" required />
        </label>
        <button class="btn" type="submit" data-testid="correction-submit">提交更正</button>
      </form>
      <p v-if="correctionMessage" class="scope-message" data-testid="correction-message">
        {{ correctionMessage }}
      </p>
    </section>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  correctAttributionFactor,
  listAttributionEvidence,
  previewAttributionScope,
  runAttributionScope,
} from '@/api/attribution'
import type { AttributionEvidence, AttributionScopePreview } from '@/data/types'

const scope = reactive({ expCode: 'EXP_-0003', window: '最近7天', method: 'shapley', batch: '' })
const correction = reactive({ entryId: '', weight: '', basis: '', source: '' })
const preview = ref<AttributionScopePreview | null>(null)
const evidence = ref<AttributionEvidence[]>([])
const selected = ref<AttributionEvidence | null>(null)
const message = ref('')
const errorMessage = ref('')
const correctionMessage = ref('')
const running = ref(false)

async function loadPreview() {
  errorMessage.value = ''
  message.value = ''
  try {
    preview.value = await previewAttributionScope(scope)
    if (!preview.value.ok) errorMessage.value = preview.value.message ?? '范围无法确认'
  } catch (error) {
    preview.value = null
    errorMessage.value = error instanceof Error ? error.message : '范围确认失败'
  }
}

async function submitScope() {
  running.value = true
  errorMessage.value = ''
  message.value = ''
  try {
    const result = await runAttributionScope(scope)
    message.value = result.message
    if (!result.ok) errorMessage.value = result.message
    preview.value = await previewAttributionScope(scope)
    await loadEvidence()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '归因提交失败'
  } finally {
    running.value = false
  }
}

async function loadEvidence() {
  try {
    const payload = await listAttributionEvidence({
      expCode: scope.expCode,
      window: scope.window,
      method: scope.method,
    })
    evidence.value = payload.items
    if (selected.value) {
      selected.value =
        payload.items.find((item) => item.证据编码 === selected.value?.证据编码) ?? null
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '证据读取失败'
  }
}

function selectEvidence(item: AttributionEvidence) {
  selected.value = item
}

async function submitCorrection() {
  correctionMessage.value = ''
  errorMessage.value = ''
  try {
    const result = await correctAttributionFactor(Number(correction.entryId), {
      贡献权重: correction.weight,
      更正依据: correction.basis,
      更正来源: correction.source,
      操作人: '归因复核',
    })
    correctionMessage.value = result.message
    if (!result.ok) errorMessage.value = result.message
    await loadPreview()
    await loadEvidence()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '更正失败'
  }
}

onMounted(async () => {
  await loadPreview()
  await loadEvidence()
})
</script>

<style scoped>
.scope-panel { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 14px; margin: 12px 0; }
.scope-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.scope-head h3, .scope-head h4 { margin: 0; }
.scope-badge { font-size: 12px; padding: 3px 10px; border-radius: 999px; background: #eef2f7; color: var(--muted); }
.scope-badge[data-status="可出归因结论"] { background: #e7f8ee; color: #11703a; }
.scope-badge[data-status="不可出归因结论"] { background: #fde8e8; color: #b42318; }
.scope-grid { display: flex; gap: 12px; margin: 10px 0; }
.scope-card { flex: 1; border: 1px solid var(--border); border-radius: 8px; padding: 8px 10px; }
.scope-message { color: #11703a; font-size: 13px; }
.scope-rule { color: var(--muted); font-size: 12px; }
.evidence-block, .correction-block { margin-top: 16px; border-top: 1px dashed var(--border); padding-top: 12px; }
.evidence-detail { margin-top: 12px; }
.data-table tbody tr { cursor: default; }
#evidence-table tbody tr { cursor: pointer; }
</style>
