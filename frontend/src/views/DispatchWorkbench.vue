<template>
  <section class="page" data-module="dispatch_note">
    <header class="page-head">
      <div>
        <h2>调度指令 · 指令交接回执</h2>
        <p class="page-desc">
          船员签收指令即保存接收凭据并生成交接回执；替班交接须消费回执确认待续办指令归属，
          同一指令至多一份有效确认执行，刷新后可随时回查办理结果。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记指令单
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出调度指令清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th v-for="column in meta.fields" :key="column">{{ column }}</th>
            <th>当前状态</th>
            <th>交接操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
            <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
            <td>{{ row.status }}</td>
            <td class="row-actions">
              <button
                class="link"
                type="button"
                :data-testid="`action-${row.id}-签收指令`"
                @click="openSignoff(row)"
              >
                签收指令
              </button>
              <button
                class="link"
                type="button"
                :data-testid="`action-${row.id}-替班交接`"
                @click="openHandover(row)"
              >
                替班交接
              </button>
              <button
                class="link"
                type="button"
                :data-testid="`action-${row.id}-确认执行`"
                @click="openExecution(row)"
              >
                确认执行
              </button>
              <button
                class="link"
                type="button"
                :data-testid="`action-${row.id}-回查回执`"
                @click="openReview(row)"
              >
                回查回执
              </button>
            </td>
          </tr>
          <tr v-if="!rows.length">
            <td :colspan="meta.fields.length + 2" class="empty-state">
              暂无调度指令数据，可先登记指令单
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记指令单</h3>
        <label v-for="field in createFields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 签收指令 -->
    <div v-if="signoffTarget" class="modal-backdrop" data-testid="signoff-modal">
      <form class="modal" @submit.prevent="submitSignoff">
        <h3>签收指令 #{{ signoffTarget.id }}</h3>
        <p class="modal-tip">保存实际接收凭据并生成指令交接回执，响应中断后凭凭据幂等重试。</p>
        <label class="create-field">
          <span>实际接收船员</span>
          <input v-model="signoffCrew" data-testid="signoff-crew" required placeholder="例如：船员甲" />
        </label>
        <label class="create-field">
          <span>签收凭据（自动生成，可留存）</span>
          <input v-model="signoffCredential" data-testid="signoff-credential" readonly />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="signoffTarget = null">取消</button>
          <button class="btn primary" data-testid="submit-signoff" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认签收' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 替班交接 -->
    <div v-if="handoverTarget" class="modal-backdrop" data-testid="handover-modal">
      <form class="modal" @submit.prevent="submitHandover">
        <h3>替班交接 · 指令 #{{ handoverTarget.id }}</h3>
        <p class="modal-tip">交接将消费指令交接回执，保存的签收必须与替班办理人对上。</p>
        <label class="create-field">
          <span>排班单编号</span>
          <input v-model.number="handoverShiftId" data-testid="handover-shift" required type="number" />
        </label>
        <label class="create-field">
          <span>接替的替班船员</span>
          <input v-model="handoverSuccessor" data-testid="handover-successor" required placeholder="例如：船员乙" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="handoverTarget = null">取消</button>
          <button class="btn primary" data-testid="submit-handover" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认交接' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 确认执行 -->
    <div v-if="executionTarget" class="modal-backdrop" data-testid="execution-modal">
      <form class="modal" @submit.prevent="submitExecution">
        <h3>确认执行 · 指令 #{{ executionTarget.id }}</h3>
        <p class="modal-tip">仅当前归属船员可确认；同一指令至多一份有效确认执行。</p>
        <label class="create-field">
          <span>办理船员</span>
          <input v-model="executionCrew" data-testid="execution-crew" required placeholder="签收船员或接替者" />
        </label>
        <label class="create-field">
          <span>办理结果</span>
          <input v-model="executionResult" data-testid="execution-result" placeholder="例如：已按指令完成" />
        </label>
        <label class="create-field">
          <span>执行凭据（自动生成）</span>
          <input v-model="executionCredential" data-testid="execution-credential" readonly />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="executionTarget = null">取消</button>
          <button class="btn primary" data-testid="submit-execution" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '确认执行' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 回查回执 -->
    <div v-if="reviewTarget" class="modal-backdrop" data-testid="review-modal">
      <div class="modal">
        <h3>交接回执回查 · 指令 #{{ reviewTarget.id }}</h3>
        <div v-if="reviewView">
          <p class="modal-tip">
            当前归属办理人：<strong>{{ reviewView.current_handler || '—' }}</strong>
          </p>
          <div v-if="reviewView.receipt" class="receipt-card" data-testid="review-receipt">
            <dl class="receipt-grid">
              <dt>回执编号</dt><dd>{{ reviewView.receipt.回执编号 }}</dd>
              <dt>回执状态</dt><dd>{{ reviewView.receipt.status }}</dd>
              <dt>原签收船员</dt><dd>{{ reviewView.receipt.原签收船员 }}</dd>
              <dt>当前办理船员</dt><dd>{{ reviewView.receipt.当前办理船员 }}</dd>
              <dt>替班船员</dt><dd>{{ reviewView.receipt.替班船员 || '—' }}</dd>
              <dt>关联排班</dt><dd>{{ reviewView.receipt.关联排班 || '—' }}</dd>
              <dt>签收凭据</dt><dd class="mono">{{ reviewView.receipt.签收凭据 }}</dd>
              <dt>执行凭据</dt><dd class="mono">{{ reviewView.receipt.执行凭据 || '—' }}</dd>
              <dt>签收时间</dt><dd>{{ reviewView.receipt.签收时间 }}</dd>
              <dt>交接时间</dt><dd>{{ reviewView.receipt.交接时间 || '—' }}</dd>
              <dt>执行确认时间</dt><dd>{{ reviewView.receipt.执行确认时间 || '—' }}</dd>
              <dt>办理结果</dt><dd>{{ reviewView.receipt.办理结果 || '—' }}</dd>
            </dl>
            <details class="snapshot-box">
              <summary>签收当时的指令快照</summary>
              <pre class="mono">{{ JSON.stringify(reviewView.receipt.指令快照, null, 2) }}</pre>
            </details>
          </div>
          <p v-else class="empty-state" data-testid="review-empty">
            该指令尚未保存指令签收，暂无交接回执。
          </p>
        </div>
        <div v-else class="empty-state">回执加载中…</div>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="reviewTarget = null">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条调度指令记录</span>
      <span v-if="infoMessage" class="info-text">{{ infoMessage }}</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  confirmExecution,
  createEntry,
  downloadEntries,
  fetchSignoffView,
  listEntries,
  moduleMeta,
  newClientCredential,
  saveHandover,
  saveSignoff,
} from '@/api/backend-service'
import type { DispatchSignoffView, EntryRow } from '@/data/types'

const meta = moduleMeta('dispatch_note')
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const infoMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const submitting = ref(false)

// 登记弹窗：交接回执相关字段由系统在签收/交接时写入，登记时不收集
const createFields = meta.fields.filter(
  (field) => !['当前办理船员', '交接回执', '签收凭据'].includes(field),
)
const showCreate = ref(false)
const createValues = ref<Record<string, string>>({})

// 签收
const signoffTarget = ref<EntryRow | null>(null)
const signoffCrew = ref('')
const signoffCredential = ref('')

// 替班交接
const handoverTarget = ref<EntryRow | null>(null)
const handoverShiftId = ref<number | null>(null)
const handoverSuccessor = ref('')

// 确认执行
const executionTarget = ref<EntryRow | null>(null)
const executionCrew = ref('')
const executionResult = ref('')
const executionCredential = ref('')

// 回查
const reviewTarget = ref<EntryRow | null>(null)
const reviewView = ref<DispatchSignoffView | null>(null)

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === meta.statuses[meta.statuses.length - 1]).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(createFields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    infoMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    submitting.value = false
  }
}

function openSignoff(row: EntryRow) {
  errorMessage.value = ''
  signoffTarget.value = row
  signoffCrew.value = String(row.接收船员 ?? '')
  signoffCredential.value = newClientCredential('QS', Number(row.id))
}

async function submitSignoff() {
  if (!signoffTarget.value) return
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await saveSignoff(
      Number(signoffTarget.value.id),
      signoffCrew.value.trim(),
      signoffCredential.value,
    )
    if (!result.ok) throw new Error(result.message)
    infoMessage.value = result.message
    signoffTarget.value = null
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '签收失败'
  } finally {
    submitting.value = false
  }
}

function openHandover(row: EntryRow) {
  errorMessage.value = ''
  handoverTarget.value = row
  handoverShiftId.value = null
  handoverSuccessor.value = ''
}

async function submitHandover() {
  if (!handoverTarget.value || handoverShiftId.value === null) return
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await saveHandover(
      Number(handoverTarget.value.id),
      handoverShiftId.value,
      handoverSuccessor.value.trim(),
    )
    if (!result.ok) throw new Error(result.message)
    infoMessage.value = result.message
    handoverTarget.value = null
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '替班交接失败'
  } finally {
    submitting.value = false
  }
}

function openExecution(row: EntryRow) {
  errorMessage.value = ''
  executionTarget.value = row
  executionCrew.value = String(row.当前办理船员 ?? row.接收船员 ?? '')
  executionResult.value = ''
  executionCredential.value = newClientCredential('ZX', Number(row.id))
}

async function submitExecution() {
  if (!executionTarget.value) return
  submitting.value = true
  errorMessage.value = ''
  try {
    const result = await confirmExecution(
      Number(executionTarget.value.id),
      executionCrew.value.trim(),
      executionResult.value.trim(),
      executionCredential.value,
    )
    if (!result.ok) throw new Error(result.message)
    infoMessage.value = result.message
    executionTarget.value = null
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '确认执行失败'
  } finally {
    submitting.value = false
  }
}

async function openReview(row: EntryRow) {
  errorMessage.value = ''
  reviewTarget.value = row
  reviewView.value = null
  try {
    const payload = await fetchSignoffView(Number(row.id))
    if (!payload.ok) throw new Error(payload.message)
    reviewView.value = payload.view
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '回执回查失败'
    reviewTarget.value = null
  }
}

async function reload() {
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(reload)
</script>
