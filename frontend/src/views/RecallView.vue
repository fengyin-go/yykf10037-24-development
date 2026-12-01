<template>
  <section class="page" data-testid="recall-page">
    <header class="page-head">
      <div>
        <h2>社会捐赠 · 批量召回与交割单</h2>
        <p class="page-desc">
          多选同一批次的未办分拨批量召回，出具召回交割单；库房和收货点逐车核实实际交接，
          已签收分拨保留原去向与凭据，签收与召回相遇的结果全程可回查。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn ghost" to="/donation">返回社会捐赠列表</RouterLink>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">确实收回数量（箱）</span>
        <strong class="stat-value">{{ share.确实收回数量 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已再分配数量（箱）</span>
        <strong class="stat-value">{{ share.已再分配数量 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">可重新分配份额（箱）</span>
        <strong class="stat-value" data-testid="available-share">{{ share.可用份额 }}</strong>
      </article>
    </div>

    <p v-if="message" :class="messageError ? 'error-text' : 'info-text'" data-testid="recall-message">
      {{ message }}
    </p>

    <!-- 分拨池：多选未办分拨 -->
    <section class="recall-section">
      <h3>捐赠分拨池</h3>
      <div class="recall-toolbar">
        <label class="filter-item">
          <span>批次说明</span>
          <input v-model="batchNote" data-testid="batch-note" placeholder="如：水厂饮用水整组召回" />
        </label>
        <button
          class="btn primary"
          type="button"
          data-testid="batch-recall"
          :disabled="!selection.length"
          @click="submitBatchRecall"
        >
          批量召回（已选 {{ selection.length }} 条未办分拨）
        </button>
      </div>
      <table class="data-table">
        <thead>
          <tr>
            <th>选择</th><th>分拨编号</th><th>车辆</th><th>数量</th><th>交接地点</th>
            <th>接收单位</th><th>签收状态</th><th>回执</th><th>已收回</th><th>所在交割单</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in allocations" :key="row.id" :data-status="row.签收状态">
            <td>
              <input
                type="checkbox"
                :value="row.id"
                :disabled="!selectable(row)"
                :data-testid="`select-${row.id}`"
                v-model="selection"
              />
            </td>
            <td>{{ row.分拨编号 }}</td>
            <td>{{ row.车辆 }}</td>
            <td>{{ row.分拨数量 }}{{ row.单位 }}</td>
            <td>{{ row.交接地点 }}</td>
            <td>{{ row.接收单位 }}</td>
            <td>
              <span :class="row.有效签收 ? 'badge badge-signed' : 'badge badge-pending'">{{ row.签收状态 }}</span>
            </td>
            <td>{{ row.回执状态 }}</td>
            <td>{{ row.已收回数量 }}</td>
            <td>
              <button
                v-if="row.交割单编号"
                class="link"
                type="button"
                :data-testid="`open-order-${row.active_recall_id}`"
                @click="openOrder(row.active_recall_id!)"
              >
                {{ row.交割单编号 }}（{{ row.交割单状态 }}）
              </button>
              <span v-else>—</span>
            </td>
            <td class="row-actions">
              <button
                v-if="!row.有效签收"
                class="link"
                type="button"
                :data-testid="`signoff-${row.id}`"
                @click="openSignoff(row)"
              >
                登记签收
              </button>
              <button class="link" type="button" :data-testid="`events-${row.id}`" @click="openEvents(row)">
                流水回查
              </button>
            </td>
          </tr>
        </tbody>
      </table>
      <p class="hint">说明：已签收或已纳入交割单的分拨不可勾选；已签收分拨保留原去向和签收凭据。</p>
    </section>

    <!-- 召回交割单 -->
    <section class="recall-section">
      <h3>召回交割单</h3>
      <div class="order-layout">
        <ul class="order-list" data-testid="order-list">
          <li
            v-for="order in orders"
            :key="order.id"
            :class="['order-item', { active: activeOrderId === order.id }]"
            :data-testid="`order-row-${order.id}`"
          >
            <button class="link order-title" type="button" @click="openOrder(order.id)">
              {{ order.交割单编号 }}
            </button>
            <span :class="['badge', orderStatusClass(order.状态)]">{{ order.状态 }}</span>
            <small class="muted">{{ order.分拨结果.length }} 条分拨 · {{ order.更新时间 }}</small>
          </li>
          <li v-if="!orders.length" class="muted">暂无交割单</li>
        </ul>

        <div v-if="activeOrder" class="order-detail" data-testid="order-detail">
          <div class="order-head">
            <div>
              <strong>{{ activeOrder.交割单编号 }}</strong>
              <span :class="['badge', orderStatusClass(activeOrder.状态)]">{{ activeOrder.状态 }}</span>
            </div>
            <div class="row-actions">
              <button
                v-if="activeOrder.状态 === '已中断'"
                class="btn primary"
                type="button"
                data-testid="resume-order"
                @click="resume"
              >
                恢复办理
              </button>
              <template v-else-if="activeOrder.状态 === '办理中'">
                <input v-model="suspendReason" placeholder="中断原因（可选）" data-testid="suspend-reason" />
                <button class="btn" type="button" data-testid="suspend-order" @click="suspend">中断办理</button>
              </template>
            </div>
          </div>
          <p class="hint">{{ activeOrder.批次说明 }} ｜ 创建 {{ activeOrder.创建时间 }} ｜ 更新 {{ activeOrder.更新时间 }}</p>
          <p v-if="activeOrder.中断原因" class="error-text">中断原因：{{ activeOrder.中断原因 }}</p>

          <table class="data-table">
            <thead>
              <tr>
                <th>车辆</th><th>分拨数量</th><th>办理结果</th><th>核实方</th>
                <th>核实/收回</th><th>签收凭据</th><th>逐车核实</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="line in activeOrder.分拨结果" :key="line.分拨id">
                <td>{{ line.车辆 }}</td>
                <td>{{ line.分拨数量 }}</td>
                <td>
                  <span :class="['badge', lineResultClass(line.办理结果)]">{{ line.办理结果 }}</span>
                </td>
                <td>{{ line.核实方 ?? '—' }}</td>
                <td>{{ line.核实数量 ?? '—' }} / {{ line.收回数量 }}</td>
                <td>{{ line.签收凭据 ?? '—' }}</td>
                <td>
                  <form
                    v-if="canVerify(line)"
                    class="verify-form"
                    @submit.prevent="submitVerify(line)"
                  >
                    <label>
                      结论
                      <select v-model="verifyForms[line.分拨id].can_recall" :data-testid="`can-${line.分拨id}`">
                        <option :value="true">可召回</option>
                        <option :value="false">不可召回</option>
                      </select>
                    </label>
                    <label>
                      数量
                      <input
                        v-model.number="verifyForms[line.分拨id].verified_qty"
                        type="number"
                        min="0"
                        :max="line.分拨数量"
                        :data-testid="`qty-${line.分拨id}`"
                      />
                    </label>
                    <label>
                      核实方
                      <input
                        v-model="verifyForms[line.分拨id].verifier"
                        placeholder="库房/收货点/学校"
                        :data-testid="`verifier-${line.分拨id}`"
                      />
                    </label>
                    <button class="btn primary" type="submit" :data-testid="`verify-submit-${line.分拨id}`">
                      提交核实
                    </button>
                  </form>
                  <span v-else class="muted">已办结{{ line.备注 ? '：' + line.备注 : '' }}</span>
                </td>
              </tr>
            </tbody>
          </table>

          <h4>办理流水（可回查）</h4>
          <ul class="event-list" data-testid="event-list">
            <li v-for="event in activeEvents" :key="event.id">
              <span class="muted">{{ event.时间 }}</span>
              <span class="badge badge-event">{{ event.类型 }}</span>
              <strong>{{ event.动作 }}</strong>
              <span v-if="event.数量">×{{ event.数量 }}</span>
              <span class="muted">{{ event.说明 }}</span>
            </li>
          </ul>
        </div>
      </div>
    </section>

    <!-- 再分配 -->
    <section class="recall-section">
      <h3>收回实物另行分配（安置点等）</h3>
      <form class="realloc-form" @submit.prevent="submitReallocation">
        <label class="filter-item">
          <span>物资名称</span>
          <input v-model="reallocForm.物资名称" data-testid="realloc-name" />
        </label>
        <label class="filter-item">
          <span>调配数量</span>
          <input v-model.number="reallocForm.quantity" type="number" min="1" data-testid="realloc-qty" />
        </label>
        <label class="filter-item">
          <span>目标地点</span>
          <input v-model="reallocForm.目标地点" placeholder="如：美姑县中学安置点" data-testid="realloc-target" required />
        </label>
        <label class="filter-item">
          <span>接收单位</span>
          <input v-model="reallocForm.接收单位" data-testid="realloc-receiver" />
        </label>
        <button class="btn primary" type="button" data-testid="realloc-submit" @click="submitReallocation">
          生成再分配调配单
        </button>
      </form>
      <p class="hint">仅可使用「确实收回」且未签收占用的实物；物资调配确认签收时会再次硬核对可用份额。</p>
    </section>

    <!-- 签收登记弹窗 -->
    <div v-if="signoffTarget" class="modal-backdrop" data-testid="signoff-modal">
      <form class="modal" @submit.prevent="submitSignoff">
        <h3>登记有效签收 · {{ signoffTarget.车辆 }}（{{ signoffTarget.分拨编号 }}）</h3>
        <p class="hint">原去向「{{ signoffTarget.接收单位 }}」与签收凭据将保留；若与召回结论相遇，系统自动撤销可重新分配数量。</p>
        <label class="create-field">
          <span>学校留存收据编号</span>
          <input v-model="signoffReceipt" required data-testid="signoff-receipt" placeholder="如：SZ-SCHOOL-20260902-07" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="signoffTarget = null">取消</button>
          <button class="btn primary" type="submit" data-testid="signoff-confirm">确认签收</button>
        </div>
      </form>
    </div>

    <!-- 分拨流水弹窗 -->
    <div v-if="eventsTarget" class="modal-backdrop" data-testid="events-modal">
      <div class="modal">
        <h3>分拨流水 · {{ eventsTarget.车辆 }}（{{ eventsTarget.分拨编号 }}）</h3>
        <ul class="event-list">
          <li v-for="event in allocationEvents" :key="event.id">
            <span class="muted">{{ event.时间 }}</span>
            <span class="badge badge-event">{{ event.类型 }}</span>
            <strong>{{ event.动作 }}</strong>
            <span class="muted">{{ event.说明 }}</span>
          </li>
          <li v-if="!allocationEvents.length" class="muted">暂无流水</li>
        </ul>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="eventsTarget = null">关闭</button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  createReallocation,
  createRecallOrder,
  fetchAllocationEvents,
  fetchAllocations,
  fetchAvailableShare,
  fetchOrderDetail,
  fetchOrders,
  registerSignoff,
  resumeOrder,
  suspendOrder,
  verifyLine,
} from '@/api/recall-service'
import type { AvailableShare, RecallAllocation, RecallEvent, RecallLine, RecallOrder } from '@/api/recall-service'

const DONATION_ID = 5

const allocations = ref<RecallAllocation[]>([])
const orders = ref<RecallOrder[]>([])
const activeOrder = ref<RecallOrder | null>(null)
const activeEvents = ref<RecallEvent[]>([])
const activeOrderId = ref<number | null>(null)
const share = ref<AvailableShare>({ donation_id: null, 确实收回数量: 0, 已再分配数量: 0, 可用份额: 0 })

const selection = ref<number[]>([])
const batchNote = ref('')
const suspendReason = ref('')
const message = ref('')
const messageError = ref(false)

const verifyForms = reactive<Record<number, { can_recall: boolean; verified_qty: number; verifier: string }>>({})

const signoffTarget = ref<RecallAllocation | null>(null)
const signoffReceipt = ref('')
const eventsTarget = ref<RecallAllocation | null>(null)
const allocationEvents = ref<RecallEvent[]>([])

const reallocForm = reactive({ 物资名称: '饮用水', quantity: 10, 目标地点: '', 接收单位: '' })

function flash(text: string, isError = false) {
  message.value = text
  messageError.value = isError
}

function selectable(row: RecallAllocation): boolean {
  return row.签收状态 !== '已签收' && !row.有效签收 && row.active_recall_id === null
}

function orderStatusClass(status: string): string {
  if (status === '已办结') return 'badge-done'
  if (status === '已中断') return 'badge-suspended'
  return 'badge-pending'
}

function lineResultClass(result: string): string {
  if (result === '已确认可召回') return 'badge-done'
  if (result === '不可召回' || result === '签收在先不可召回') return 'badge-suspended'
  return 'badge-pending'
}

function canVerify(line: RecallLine): boolean {
  return activeOrder.value?.状态 === '办理中' && !line.已办结
}

function ensureVerifyForm(line: RecallLine) {
  if (!verifyForms[line.分拨id]) {
    verifyForms[line.分拨id] = {
      can_recall: true,
      verified_qty: line.分拨数量,
      verifier: '',
    }
  }
}

async function loadShare() {
  share.value = await fetchAvailableShare(DONATION_ID)
}

async function loadAllocations() {
  allocations.value = await fetchAllocations(DONATION_ID)
}

async function loadOrders() {
  orders.value = await fetchOrders()
}

async function reloadAll(keepOrder = true) {
  await Promise.all([loadAllocations(), loadOrders(), loadShare()])
  selection.value = selection.value.filter((id) => {
    const row = allocations.value.find((item) => item.id === id)
    return row ? selectable(row) : false
  })
  if (keepOrder && activeOrderId.value) {
    await openOrder(activeOrderId.value)
  }
}

async function openOrder(orderId: number) {
  const detail = await fetchOrderDetail(orderId)
  activeOrder.value = detail.order
  activeEvents.value = detail.events
  activeOrderId.value = orderId
  detail.order.分拨结果.forEach(ensureVerifyForm)
}

async function submitBatchRecall() {
  try {
    const result = await createRecallOrder([...selection.value], batchNote.value || undefined)
    if (!result.ok || !result.order) throw new Error(result.message)
    flash(result.message)
    selection.value = []
    await reloadAll(false)
    await openOrder(result.order.id)
  } catch (error) {
    flash(error instanceof Error ? error.message : '批量召回失败', true)
  }
}

async function submitVerify(line: RecallLine) {
  if (!activeOrderId.value) return
  const form = verifyForms[line.分拨id]
  try {
    const result = await verifyLine(activeOrderId.value, {
      allocation_id: line.分拨id,
      can_recall: form.can_recall,
      verified_qty: form.verified_qty,
      verifier: form.verifier,
    })
    if (!result.ok || !result.order) throw new Error(result.message)
    flash(result.message)
    await reloadAll(true)
  } catch (error) {
    flash(error instanceof Error ? error.message : '逐车核实失败', true)
  }
}

async function suspend() {
  if (!activeOrderId.value) return
  try {
    const result = await suspendOrder(activeOrderId.value, suspendReason.value || undefined)
    if (!result.ok) throw new Error(result.message)
    suspendReason.value = ''
    flash(result.message)
    await reloadAll(true)
  } catch (error) {
    flash(error instanceof Error ? error.message : '中断失败', true)
  }
}

async function resume() {
  if (!activeOrderId.value) return
  try {
    const result = await resumeOrder(activeOrderId.value)
    if (!result.ok) throw new Error(result.message)
    flash(result.message)
    await reloadAll(true)
  } catch (error) {
    flash(error instanceof Error ? error.message : '恢复失败', true)
  }
}

function openSignoff(row: RecallAllocation) {
  signoffTarget.value = row
  signoffReceipt.value = ''
}

async function submitSignoff() {
  if (!signoffTarget.value) return
  try {
    const result = await registerSignoff(signoffTarget.value.id, signoffReceipt.value)
    if (!result.ok) throw new Error(result.message)
    flash(result.message)
    signoffTarget.value = null
    await reloadAll(true)
  } catch (error) {
    flash(error instanceof Error ? error.message : '签收登记失败', true)
  }
}

async function openEvents(row: RecallAllocation) {
  eventsTarget.value = row
  allocationEvents.value = await fetchAllocationEvents(row.id)
}

async function submitReallocation() {
  try {
    const result = await createReallocation({
      donation_id: DONATION_ID,
      allocation_ids: [],
      物资名称: reallocForm.物资名称,
      quantity: reallocForm.quantity,
      目标地点: reallocForm.目标地点,
      接收单位: reallocForm.接收单位 || undefined,
    })
    if (!result.ok) throw new Error(result.message)
    flash(result.message)
    reallocForm.目标地点 = ''
    await loadShare()
  } catch (error) {
    flash(error instanceof Error ? error.message : '再分配失败', true)
  }
}

onMounted(async () => {
  try {
    await reloadAll(false)
  } catch (error) {
    flash(error instanceof Error ? error.message : '召回数据加载失败', true)
  }
})
</script>

<style scoped>
.recall-section {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 14px 16px;
  margin: 14px 0;
}
.recall-section h3 {
  margin: 0 0 10px;
  font-size: 15px;
}
.recall-toolbar {
  display: flex;
  gap: 12px;
  align-items: flex-end;
  margin-bottom: 10px;
}
.order-layout {
  display: grid;
  grid-template-columns: 260px 1fr;
  gap: 14px;
  align-items: start;
}
.order-list {
  list-style: none;
  margin: 0;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: 8px;
  overflow: hidden;
}
.order-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 10px;
  border-bottom: 1px solid #eef1f5;
  cursor: pointer;
}
.order-item.active {
  background: #eff6ff;
}
.order-title {
  text-align: left;
  font-size: 14px;
  font-weight: 600;
}
.order-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 8px;
}
.order-head input {
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 6px 8px;
}
.verify-form {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: flex-end;
}
.verify-form label {
  display: flex;
  flex-direction: column;
  font-size: 11px;
  color: var(--muted);
  gap: 2px;
}
.verify-form input,
.verify-form select {
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 5px 7px;
  min-width: 80px;
}
.event-list {
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
  max-height: 220px;
  overflow-y: auto;
}
.event-list li {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 5px 0;
  border-bottom: 1px dashed #eef1f5;
  font-size: 12px;
}
.realloc-form {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: flex-end;
}
.badge {
  display: inline-block;
  padding: 1px 8px;
  border-radius: 10px;
  font-size: 12px;
  white-space: nowrap;
}
.badge-pending {
  background: #fef3c7;
  color: #92400e;
}
.badge-signed,
.badge-suspended {
  background: #fee2e2;
  color: #b42318;
}
.badge-done {
  background: #dcfce7;
  color: #166534;
}
.badge-event {
  background: #e0e7ff;
  color: #3730a3;
}
.muted {
  color: var(--muted);
  font-size: 12px;
}
.hint {
  color: var(--muted);
  font-size: 12px;
  margin: 8px 0 0;
}
.info-text {
  color: #166534;
  font-size: 13px;
}
</style>
