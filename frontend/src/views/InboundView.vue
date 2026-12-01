<template>
  <section class="page" data-module="inbound">
    <header class="page-head">
      <div>
        <h2>入站核定（社会捐赠实物接收）</h2>
        <p class="page-desc">
          按站点接收上限与品类条件出具入站分配联；签收后才计入站点现存数量，
          回执幂等、破损拒收走退回、拆箱撤回只撤未收部分并封锁原站点。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          新增入站核定
        </button>
        <button class="btn" type="button" @click="reload">刷新</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">核定单</span>
        <strong class="stat-value">{{ checks.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待分配（箱）</span>
        <strong class="stat-value">{{ totals.pending }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">累计实收（箱）</span>
        <strong class="stat-value">{{ totals.received }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">拒收退回（箱）</span>
        <strong class="stat-value">{{ totals.rejected }}</strong>
      </article>
    </div>

    <h3 class="section-title">站点接收能力</h3>
    <table class="data-table">
      <thead>
        <tr>
          <th>站点</th>
          <th>启用</th>
          <th>物资品类</th>
          <th>接收上限</th>
          <th>现存数量</th>
          <th>预留待收</th>
          <th>剩余接收能力</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="s in stations" :key="s.station_id" :data-testid="`station-${s.station_id}`">
          <td>{{ s.站点名称 }}</td>
          <td>{{ s.启用 ? '已启用' : '未启用' }}</td>
          <td>{{ s.物资品类 }}</td>
          <td>{{ s.接收上限 }}</td>
          <td>{{ s.现存数量 }}</td>
          <td>{{ s.预留待收 }}</td>
          <td :class="{ 'error-text': s.剩余接收能力 <= 0 }">{{ s.剩余接收能力 }}</td>
        </tr>
      </tbody>
    </table>

    <h3 class="section-title">入站核定单</h3>
    <table class="data-table">
      <thead>
        <tr>
          <th>编号</th>
          <th>捐赠方</th>
          <th>品类</th>
          <th>总数</th>
          <th>待分配</th>
          <th>实收</th>
          <th>拒收</th>
          <th>拆箱同意</th>
          <th>状态</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="c in checks" :key="c.id" :data-testid="`check-${c.id}`">
          <td>{{ c.id }}</td>
          <td>{{ c.捐赠方 }}</td>
          <td>{{ c.品类 }}</td>
          <td>{{ c.捐赠总数 }}{{ c.单位 }}</td>
          <td>{{ c.待分配数量 }}{{ c.单位 }}</td>
          <td>{{ c.实收总量 }}{{ c.单位 }}</td>
          <td>{{ c.拒收总量 }}{{ c.单位 }}</td>
          <td>{{ c.拆箱同意 }}</td>
          <td>{{ c.status }}</td>
          <td class="row-actions">
            <button class="link" type="button" @click="openDetail(c.id)">办理</button>
          </td>
        </tr>
        <tr v-if="!checks.length">
          <td colspan="10" class="empty-state">暂无入站核定单</td>
        </tr>
      </tbody>
    </table>

    <!-- 新增核定单 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>新增入站核定</h3>
        <label class="create-field"><span>捐赠方</span>
          <input v-model="createForm.捐赠方" data-testid="create-donor" required />
        </label>
        <label class="create-field"><span>捐赠品类</span>
          <input v-model="createForm.品类" data-testid="create-category" placeholder="如：饮用水" required />
        </label>
        <label class="create-field"><span>单位</span>
          <input v-model="createForm.单位" data-testid="create-unit" value="箱" required />
        </label>
        <label class="create-field"><span>捐赠总数</span>
          <input v-model.number="createForm.捐赠总数" data-testid="create-total" type="number" min="1" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit">确认登记</button>
        </div>
      </form>
    </div>

    <!-- 办理抽屉 -->
    <div v-if="detail" class="modal-backdrop" data-testid="detail-modal">
      <div class="modal modal-wide">
        <h3>核定单 #{{ detail.id }} 办理（{{ detail.捐赠方 }} · {{ detail.品类 }}）</h3>
        <p>
          总数 {{ detail.捐赠总数 }}{{ detail.单位 }} ｜ 待分配 {{ detail.待分配数量 }} ｜
          已分配预留 {{ detail.已分配数量 }} ｜ 实收 {{ detail.实收总量 }} ｜
          拒收 {{ detail.拒收总量 }} ｜ 状态 {{ detail.status }}
        </p>

        <h4 class="section-title">入站分配联</h4>
        <table class="data-table compact">
          <thead>
            <tr><th>编号</th><th>站点</th><th>分配</th><th>已收</th><th>拒收</th><th>待收</th><th>状态</th></tr>
          </thead>
          <tbody>
            <tr v-for="s in detail.分配联" :key="s.id">
              <td>{{ s.id }}</td><td>{{ s.站点名称 }}</td>
              <td>{{ s.分配数量 }}</td><td>{{ s.已收数量 }}</td>
              <td>{{ s.拒收数量 }}</td><td>{{ s.待收数量 }}</td><td>{{ s.status }}</td>
            </tr>
            <tr v-if="!detail.分配联.length"><td colspan="7" class="empty-state">尚未出具分配联</td></tr>
          </tbody>
        </table>

        <form class="inline-form" @submit.prevent="submitAllocation">
          <h4 class="section-title">审批分配（按接收上限/品类校验，可多行）</h4>
          <div v-for="(line, idx) in allocLines" :key="idx" class="form-line">
            <select v-model.number="line.station_id">
              <option v-for="s in stations" :key="s.station_id" :value="s.station_id">
                {{ s.站点名称 }}（剩余 {{ s.剩余接收能力 }}）
              </option>
            </select>
            <input v-model.number="line.quantity" type="number" min="1" placeholder="数量" />
            <button class="btn ghost" type="button" @click="allocLines.splice(idx, 1)">删除</button>
          </div>
          <div class="page-actions">
            <button class="btn" type="button" @click="addAllocLine">增加线路</button>
            <button class="btn primary" data-testid="submit-allocation" type="submit">出具入站分配联</button>
          </div>
        </form>

        <form class="inline-form" @submit.prevent="submitReceipt">
          <h4 class="section-title">到站回执（同编号重复提交只入账一回）</h4>
          <div class="form-line">
            <select v-model.number="receiptForm.slip_id" data-testid="receipt-slip">
              <option v-for="s in activeSlips" :key="s.id" :value="s.id">
                分配联#{{ s.id }} {{ s.站点名称 }}（待收 {{ s.待收数量 }}）
              </option>
            </select>
            <input v-model="receiptForm.receipt_no" placeholder="回执编号" data-testid="receipt-no" required />
            <input v-model.number="receiptForm.received" type="number" min="0" placeholder="实收" required />
            <input v-model.number="receiptForm.rejected" type="number" min="0" placeholder="拒收" />
            <input v-model="receiptForm.reason" placeholder="拒收原因（如包装破损）" />
            <button class="btn primary" data-testid="submit-receipt" type="submit">提交回执</button>
          </div>
        </form>

        <h4 class="section-title">退回凭据</h4>
        <table class="data-table compact">
          <thead><tr><th>凭据编号</th><th>数量</th><th>原因</th><th>状态</th><th>操作</th></tr></thead>
          <tbody>
            <tr v-for="n in detail.退回凭据" :key="n.id">
              <td>{{ n.凭据编号 }}</td><td>{{ n.拒收数量 }}</td><td>{{ n.拒收原因 }}</td>
              <td>{{ n.status }}</td>
              <td class="row-actions">
                <button v-if="n.status === '待确认'" class="link" type="button" @click="confirmReturnNote(n.id)">
                  捐赠方确认退回
                </button>
              </td>
            </tr>
            <tr v-if="!detail.退回凭据.length"><td colspan="5" class="empty-state">无拒收退回</td></tr>
          </tbody>
        </table>

        <div class="inline-form">
          <h4 class="section-title">拆箱同意与撤回</h4>
          <div class="form-line">
            <input v-model="unsealHandler" placeholder="捐赠经办签认人" data-testid="unseal-handler" />
            <button class="btn" type="button" :disabled="detail.拆箱同意 === '已同意'" @click="saveUnseal">
              保存拆箱同意
            </button>
            <button class="btn" type="button" :disabled="detail.拆箱同意 !== '已同意'" @click="withdraw">
              捐赠方撤回同意
            </button>
          </div>
          <p v-if="detail.封锁站点.length" class="error-text">
            已封锁原接收站点：{{ detail.封锁站点.join('、') }}，未实收部分不得再分给这些站点
          </p>
        </div>

        <div class="page-actions">
          <button class="btn primary" type="button" data-testid="settle" @click="settle">结清登记</button>
          <button class="btn" type="button" @click="detail = null">关闭</button>
        </div>

        <p v-if="message" class="error-text" data-testid="detail-message">{{ message }}</p>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ checks.length }} 张入站核定单</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  approveAllocation,
  confirmReturn,
  createInboundCheck,
  getInboundCheck,
  listInboundChecks,
  listStationCapacities,
  saveUnsealAgreement,
  settleInboundCheck,
  submitInboundReceipt,
  withdrawUnseal,
} from '@/api/backend-service'
import type { InboundCheck, StationCapacity } from '@/api/backend-service'

const checks = ref<InboundCheck[]>([])
const stations = ref<StationCapacity[]>([])
const errorMessage = ref('')
const message = ref('')
const showCreate = ref(false)
const detail = ref<InboundCheck | null>(null)

const createForm = ref({ 捐赠方: '', 品类: '', 单位: '箱', 捐赠总数: 40 })
const allocLines = ref<{ station_id: number; quantity: number }[]>([{ station_id: 0, quantity: 0 }])
const receiptForm = ref({ slip_id: 0, receipt_no: '', received: 0, rejected: 0, reason: '' })
const unsealHandler = ref('')

const totals = computed(() => ({
  pending: checks.value.reduce((sum, c) => sum + c.待分配数量, 0),
  received: checks.value.reduce((sum, c) => sum + c.实收总量, 0),
  rejected: checks.value.reduce((sum, c) => sum + c.拒收总量, 0),
}))

const activeSlips = computed(() =>
  (detail.value?.分配联 ?? []).filter((s) => s.status === '待签收' || s.status === '部分签收'),
)

function addAllocLine() {
  allocLines.value.push({ station_id: stations.value[0]?.station_id ?? 0, quantity: 0 })
}

async function reload() {
  errorMessage.value = ''
  try {
    const [checkList, stationList] = await Promise.all([
      listInboundChecks(),
      listStationCapacities(),
    ])
    checks.value = checkList
    stations.value = stationList
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '数据读取失败'
  }
}

function openCreate() {
  createForm.value = { 捐赠方: '', 品类: '', 单位: '箱', 捐赠总数: 40 }
  showCreate.value = true
}

async function submitCreate() {
  const result = await createInboundCheck({ ...createForm.value })
  if (!result.ok) {
    errorMessage.value = result.message
    return
  }
  showCreate.value = false
  await reload()
}

async function openDetail(id: number) {
  message.value = ''
  detail.value = await getInboundCheck(id)
  allocLines.value = [{ station_id: stations.value[0]?.station_id ?? 0, quantity: 0 }]
  if (activeSlips.value.length) receiptForm.value.slip_id = activeSlips.value[0].id
}

async function submitAllocation() {
  if (!detail.value) return
  const lines = allocLines.value.filter((line) => line.station_id > 0 && line.quantity > 0)
  const result = await approveAllocation(detail.value.id, lines)
  message.value = result.message
  if (result.ok) {
    detail.value = await getInboundCheck(detail.value.id)
    await reload()
  }
}

async function submitReceipt() {
  if (!detail.value) return
  const result = await submitInboundReceipt(detail.value.id, { ...receiptForm.value })
  message.value = result.message
  if (result.ok) {
    detail.value = await getInboundCheck(detail.value.id)
    await reload()
  }
}

async function confirmReturnNote(noteId: number) {
  if (!detail.value) return
  const result = await confirmReturn(noteId)
  message.value = result.message
  detail.value = await getInboundCheck(detail.value.id)
  await reload()
}

async function saveUnseal() {
  if (!detail.value) return
  const result = await saveUnsealAgreement(detail.value.id, unsealHandler.value)
  message.value = result.message
  if (result.ok) detail.value = await getInboundCheck(detail.value.id)
}

async function withdraw() {
  if (!detail.value) return
  const result = await withdrawUnseal(detail.value.id)
  message.value = result.message
  if (result.ok) {
    detail.value = await getInboundCheck(detail.value.id)
    await reload()
  }
}

async function settle() {
  if (!detail.value) return
  const result = await settleInboundCheck(detail.value.id)
  message.value = result.message
  if (result.ok) {
    detail.value = await getInboundCheck(detail.value.id)
    await reload()
  }
}

onMounted(reload)
</script>
