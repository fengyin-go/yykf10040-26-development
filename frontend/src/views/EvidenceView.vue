<template>
  <section class="page" data-module="evidence">
    <header class="page-head">
      <div>
        <h2>缺证办理</h2>
        <p class="page-desc">
          整改单现场无法拍摄时，班组先提交缺证说明；安全负责人出具缺证补验回执并写明到场范围；
          安全员到场核验、班组补证后，由安全员关闭本轮复核。照片只作佐证，不能替代到场。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="open-exception" type="button" @click="openException">
          登记例外复核
        </button>
        <button class="btn primary" data-testid="open-evidence-request" type="button" @click="openRequest">
          申请缺证办理
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in statCards" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p v-if="pageError" class="error-text" data-testid="evidence-error">{{ pageError }}</p>
    <p v-if="pageMessage" class="notice-text" data-testid="evidence-message">{{ pageMessage }}</p>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>整改单编号</span>
        <input v-model="filters.rectify_no" data-testid="filter-rectify-no" placeholder="如 H12" />
      </label>
      <label class="filter-item">
        <span>状态</span>
        <select v-model="filters.status" data-testid="filter-status">
          <option value="">全部</option>
          <option v-for="status in receiptStatuses" :key="status" :value="status">{{ status }}</option>
        </select>
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <h3 class="section-title">缺证补验回执</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>回执编号</th>
            <th>整改单</th>
            <th>整改事项</th>
            <th>要求到场范围</th>
            <th>已核实范围</th>
            <th>仍需到场范围</th>
            <th>待补证范围</th>
            <th>下一趟到场要求</th>
            <th>状态</th>
            <th>办理</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="receipt in receipts"
            :key="receipt.id"
            :data-testid="`receipt-${receipt.回执编号}`"
            :data-status="receipt.status"
          >
            <td>{{ receipt.回执编号 }}</td>
            <td>{{ receipt.整改单编号 }}</td>
            <td>{{ receipt.整改事项 }}</td>
            <td>{{ receipt.要求到场范围 || '无' }}</td>
            <td>{{ receipt.已核实范围 || '无' }}</td>
            <td>{{ receipt.仍需到场范围 || '无' }}</td>
            <td>{{ receipt.待补证范围 || '无' }}</td>
            <td>{{ receipt.下一趟到场要求 }}</td>
            <td>{{ receipt.status }}</td>
            <td class="row-actions">
              <button class="link" data-testid="open-receipt-detail" type="button" @click="openDetail(receipt)">
                查看
              </button>
              <button class="link" data-testid="open-visit" type="button" @click="openVisit(receipt)">
                到场核验
              </button>
              <button class="link" data-testid="open-photo" type="button" @click="openPhoto(receipt)">
                补交照片
              </button>
              <button class="link" data-testid="open-close" type="button" @click="openClose(receipt)">
                关闭复核
              </button>
            </td>
          </tr>
          <tr v-if="!receipts.length">
            <td colspan="10" class="empty-state" data-testid="receipt-empty">
              暂无缺证补验回执。现场无法拍摄的整改单可点“申请缺证办理”。
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <h3 class="section-title">缺证说明</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>说明编号</th>
            <th>整改单</th>
            <th>说明内容</th>
            <th>说明人</th>
            <th>提交时间</th>
            <th>轮次</th>
            <th>审核人</th>
            <th>受理回执</th>
            <th>状态</th>
            <th>审核</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="request in requests"
            :key="request.id"
            :data-testid="`request-${request.说明编号}`"
            :data-status="request.status"
          >
            <td>{{ request.说明编号 }}</td>
            <td>{{ request.整改单编号 }}</td>
            <td :class="{ 'empty-content': !request.说明内容 }">
              {{ request.说明内容 || '（空说明：资料异常，不产出回执）' }}
            </td>
            <td>{{ request.说明人 || '—' }}</td>
            <td>{{ request.提交时间 || '—' }}</td>
            <td>{{ request.轮次 }}</td>
            <td>{{ request.审核人 || '—' }}</td>
            <td>{{ request.受理回执编号 || '—' }}</td>
            <td>{{ request.status }}</td>
            <td class="row-actions">
              <button
                class="link"
                data-testid="review-accept"
                type="button"
                :disabled="request.status !== '待审核'"
                @click="openReview(request, '受理')"
              >
                受理出具回执
              </button>
              <button
                class="link"
                data-testid="review-reject"
                type="button"
                :disabled="request.status !== '待审核'"
                @click="openReview(request, '退回')"
              >
                退回
              </button>
            </td>
          </tr>
          <tr v-if="!requests.length">
            <td colspan="10" class="empty-state">暂无缺证说明。</td>
          </tr>
        </tbody>
      </table>
    </div>

    <h3 class="section-title">整改待办</h3>
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>待办编号</th>
            <th>整改单</th>
            <th>责任班组</th>
            <th>事项</th>
            <th>待补证范围</th>
            <th>待到场范围</th>
            <th>下一趟到场要求</th>
            <th>状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="todo in todos" :key="todo.id" :data-testid="`todo-${todo.待办编号}`">
            <td>{{ todo.待办编号 }}</td>
            <td>{{ todo.整改单编号 }}</td>
            <td>{{ todo.责任班组 }}</td>
            <td>{{ todo.事项 }}</td>
            <td>{{ todo.待补证范围 }}</td>
            <td>{{ todo.待到场范围 }}</td>
            <td>{{ todo.下一趟到场要求 }}</td>
            <td>{{ todo.status }}</td>
          </tr>
          <tr v-if="!todos.length">
            <td colspan="8" class="empty-state">暂无整改待办。</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 缺证说明弹窗：空内容时解释无照片空态 -->
    <div v-if="dialog === 'request'" class="modal-backdrop" data-testid="evidence-request-modal">
      <form class="modal" @submit.prevent="sendRequest">
        <h3>申请缺证办理</h3>
        <label class="create-field">
          <span>整改单编号</span>
          <input v-model="requestForm.rectify_no" data-testid="request-rectify-no" placeholder="如 H12" required />
        </label>
        <label class="create-field">
          <span>说明人</span>
          <input v-model="requestForm.actor" data-testid="request-actor" placeholder="班组 / 班组长" required />
        </label>
        <label class="create-field">
          <span>说明内容（无法拍摄的原因）</span>
          <textarea
            v-model="requestForm.content"
            data-testid="request-content"
            rows="3"
            placeholder="如：通道被材料挡住，无法拍摄，只能看到右侧通道"
          />
        </label>
        <label class="create-field">
          <span>已掌握的材料</span>
          <input v-model="requestForm.evidence" data-testid="request-evidence" placeholder="如：旁站记录、目测结果" />
        </label>
        <p class="hint" data-testid="empty-photo-hint">
          现场无法拍摄的整改单本来就没有照片。空说明属于资料异常，不会产出缺证补验回执；
          请先写明无法拍摄的原因。照片只在后续补证时作佐证，已要求到场的范围仍需安全员实际到场核验。
        </p>
        <div class="page-actions">
          <button class="btn" type="button" @click="dialog = ''">取消</button>
          <button class="btn primary" data-testid="submit-evidence-request" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '提交缺证说明' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 审核弹窗 -->
    <div v-if="dialog === 'review'" class="modal-backdrop" data-testid="evidence-review-modal">
      <form class="modal" @submit.prevent="sendReview">
        <h3>{{ reviewAction }}缺证说明 {{ activeRequest?.说明编号 }}</h3>
        <label class="create-field">
          <span>审核人（安全负责人）</span>
          <input v-model="reviewForm.reviewer" data-testid="review-actor" placeholder="如：安全负责人 王安全" required />
        </label>
        <label v-if="reviewAction === '受理'" class="create-field">
          <span>要求到场范围（明确写清左 / 右）</span>
          <input v-model="reviewForm.scope" data-testid="review-scope" placeholder="如：左侧、右侧" />
        </label>
        <label class="create-field">
          <span>审核意见{{ reviewAction === '退回' ? '（退回原因）' : ' / 到场理由' }}</span>
          <textarea v-model="reviewForm.note" data-testid="review-note" rows="2" />
        </label>
        <p class="hint">回执只对本整改单有效，邻区已批准的例外不能替本单使用。</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="dialog = ''">取消</button>
          <button class="btn primary" data-testid="submit-review" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '确认' + reviewAction }}
          </button>
        </div>
      </form>
    </div>

    <!-- 到场核验弹窗 -->
    <div v-if="dialog === 'visit'" class="modal-backdrop" data-testid="evidence-visit-modal">
      <form class="modal" @submit.prevent="sendVisit">
        <h3>到场核验 · {{ activeReceipt?.回执编号 }}</h3>
        <dl class="receipt-facts">
          <dt>原说明</dt><dd>{{ activeReceipt?.原说明内容 }}</dd>
          <dt>原审核人</dt><dd>{{ activeReceipt?.原审核人 }}</dd>
          <dt>已核实范围</dt><dd>{{ activeReceipt?.已核实范围 || '无' }}</dd>
          <dt>仍需到场范围</dt><dd data-testid="visit-remaining">{{ activeReceipt?.仍需到场范围 || '无' }}</dd>
          <dt>下一趟到场要求</dt><dd data-testid="visit-next">{{ activeReceipt?.下一趟到场要求 }}</dd>
        </dl>
        <label class="create-field">
          <span>到场人（安全员）</span>
          <input v-model="visitForm.actor" data-testid="visit-actor" required />
        </label>
        <label class="create-field">
          <span>到场时间</span>
          <input v-model="visitForm.time" data-testid="visit-time" placeholder="YYYY-MM-DD HH:MM" />
        </label>
        <label class="create-field">
          <span>本次实际核过的范围</span>
          <input v-model="visitForm.scope" data-testid="visit-scope" placeholder="只填这次真正看过的，如：右侧" required />
        </label>
        <label class="create-field">
          <span>分段结论（范围:合格/不合格，用“；”分隔）</span>
          <input v-model="visitForm.segments" data-testid="visit-segments" placeholder="如：右侧:合格" />
        </label>
        <label class="create-field">
          <span>整体结论</span>
          <input v-model="visitForm.verdict" data-testid="visit-verdict" placeholder="合格 / 不合格" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="dialog = ''">取消</button>
          <button class="btn primary" data-testid="submit-visit" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '登记到场结果' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 补交照片弹窗 -->
    <div v-if="dialog === 'photo'" class="modal-backdrop" data-testid="evidence-photo-modal">
      <form class="modal" @submit.prevent="sendPhoto">
        <h3>补交照片 · {{ activeReceipt?.回执编号 }}</h3>
        <p class="hint" data-testid="photo-scope-hint">
          要求范围：{{ activeReceipt?.要求到场范围 }}。拍摄部位和实际时点必须同时填写；
          照片只作佐证，已要求到场的范围仍需安全员实地核验。
        </p>
        <label class="create-field">
          <span>拍摄部位（单个）</span>
          <input v-model="photoForm.part" data-testid="photo-part" placeholder="如：左侧" required />
        </label>
        <label class="create-field">
          <span>实际拍摄时间</span>
          <input v-model="photoForm.shot_at" data-testid="photo-time" placeholder="YYYY-MM-DD HH:MM" required />
        </label>
        <label class="create-field">
          <span>补交时间</span>
          <input v-model="photoForm.submitted_at" data-testid="photo-submitted" placeholder="留空取当前时间" />
        </label>
        <label class="create-field">
          <span>照片说明 / 声称的结论</span>
          <input v-model="photoForm.claim" data-testid="photo-claim" placeholder="如：已清空" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="dialog = ''">取消</button>
          <button class="btn primary" data-testid="submit-photo" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '提交照片' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 关闭弹窗 -->
    <div v-if="dialog === 'close'" class="modal-backdrop" data-testid="evidence-close-modal">
      <form class="modal" @submit.prevent="sendClose">
        <h3>关闭本轮复核 · {{ activeReceipt?.回执编号 }}</h3>
        <dl class="receipt-facts">
          <dt>已核实范围</dt><dd>{{ activeReceipt?.已核实范围 || '无' }}</dd>
          <dt>仍需到场范围</dt><dd>{{ activeReceipt?.仍需到场范围 || '无' }}</dd>
          <dt>待补证范围</dt><dd>{{ activeReceipt?.待补证范围 || '无' }}</dd>
        </dl>
        <label class="create-field">
          <span>关闭人（安全员）</span>
          <input v-model="closeForm.closer" data-testid="close-actor" required />
        </label>
        <label class="create-field">
          <span>复验记录 / 说明</span>
          <input v-model="closeForm.note" data-testid="close-note" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="dialog = ''">取消</button>
          <button class="btn primary" data-testid="submit-close" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '提交关闭' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 例外登记弹窗 -->
    <div v-if="dialog === 'exception'" class="modal-backdrop" data-testid="exception-modal">
      <form class="modal" @submit.prevent="sendException">
        <h3>登记例外复核</h3>
        <p class="hint">例外只对本整改单有效。邻区 H13 曾批准的例外不能替 H12 使用。</p>
        <label class="create-field">
          <span>整改单编号</span>
          <input v-model="exceptionForm.rectify_no" data-testid="exception-rectify-no" required />
        </label>
        <label class="create-field">
          <span>批准人（安全负责人）</span>
          <input v-model="exceptionForm.approver" data-testid="exception-approver" required />
        </label>
        <label class="create-field">
          <span>例外依据</span>
          <textarea v-model="exceptionForm.basis" data-testid="exception-basis" rows="2" required />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="dialog = ''">取消</button>
          <button class="btn primary" data-testid="submit-exception" type="submit" :disabled="busy">
            {{ busy ? '提交中…' : '登记例外' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 回执详情：原说明 / 原审核人 / 每次到场核过什么 / 现场后来变了什么 -->
    <div v-if="dialog === 'detail'" class="modal-backdrop" data-testid="receipt-detail-modal">
      <div class="modal">
        <h3>回执 {{ activeReceipt?.回执编号 }}</h3>
        <dl class="receipt-facts">
          <dt>整改单</dt><dd>{{ activeReceipt?.整改单编号 }}</dd>
          <dt>原说明</dt>
          <dd data-testid="detail-original-request">
            {{ activeReceipt?.原说明编号 }}：{{ activeReceipt?.原说明内容 }}（{{ activeReceipt?.原说明人 }}）
          </dd>
          <dt>原审核人</dt><dd data-testid="detail-reviewer">{{ activeReceipt?.原审核人 }}</dd>
          <dt>当时到场核过的</dt><dd>{{ activeReceipt?.到场补验记录 }}</dd>
          <dt>仍需到场</dt><dd data-testid="detail-remaining">{{ activeReceipt?.仍需到场范围 }}</dd>
          <dt>下一趟要求</dt><dd>{{ activeReceipt?.下一趟到场要求 }}</dd>
          <dt>不合格记录</dt><dd data-testid="detail-failed">{{ activeReceipt?.不合格记录 }}</dd>
          <dt>后补照片</dt><dd>{{ activeReceipt?.补证材料 }}</dd>
        </dl>

        <h4>每次到场记录</h4>
        <div class="table-scroll"><table class="data-table">
          <thead><tr><th>到场编号</th><th>时间</th><th>到场人</th><th>核验范围</th><th>分段结论</th></tr></thead>
          <tbody>
            <tr v-for="visit in activeDetail?.到场记录 || []" :key="visit.id">
              <td>{{ visit.到场编号 }}</td>
              <td>{{ visit.到场时间 }}</td>
              <td>{{ visit.到场人 }}</td>
              <td>{{ visit.核验范围 }}</td>
              <td>{{ visit.分段结论 }}</td>
            </tr>
            <tr v-if="!(activeDetail?.到场记录 || []).length">
              <td colspan="5" class="empty-state" data-testid="visit-empty">还没有到场核验记录。</td>
            </tr>
          </tbody>
        </table></div>

        <h4>后补照片</h4>
        <div class="table-scroll"><table class="data-table">
          <thead><tr><th>照片编号</th><th>部位</th><th>拍摄时间</th><th>补交时间</th><th>结论</th><th>核验说明</th></tr></thead>
          <tbody>
            <tr v-for="photo in activeDetail?.照片记录 || []" :key="photo.id">
              <td>{{ photo.照片编号 }}</td>
              <td>{{ photo.拍摄部位 }}</td>
              <td>{{ photo.拍摄时间 }}</td>
              <td>{{ photo.补交时间 }}</td>
              <td>{{ photo.核验结论 }}</td>
              <td>{{ photo.核验说明 }}</td>
            </tr>
            <tr v-if="!(activeDetail?.照片记录 || []).length">
              <td colspan="6" class="empty-state" data-testid="photo-empty">
                暂无照片——现场无法拍摄的整改单本来就没有照片；照片不是关闭条件，
                已要求到场的范围需由安全员实际到场核验。
              </td>
            </tr>
          </tbody>
        </table></div>

        <div class="page-actions">
          <button class="btn" type="button" @click="dialog = ''">关闭查看</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>回执 {{ receipts.length }} 条 · 说明 {{ requests.length }} 条 · 待办 {{ todos.length }} 条</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  closeReceipt,
  getReceipt,
  grantException,
  listReceipts,
  listRequests,
  listTodos,
  loadSummary,
  reviewRequest,
  submitPhoto,
  submitRequest,
  submitVisit,
  type EvidenceReceipt,
  type EvidenceRecord,
} from '@/api/evidence'
import { EVIDENCE_META } from '@/data/evidence'

const receiptStatuses = EVIDENCE_META.statuses
const receipts = ref<EvidenceReceipt[]>([])
const requests = ref<EvidenceRecord[]>([])
const todos = ref<EvidenceRecord[]>([])
const summary = ref<Record<string, number>>({})
const pageError = ref('')
const pageMessage = ref('')
const filters = ref<{ rectify_no: string; status: string }>({ rectify_no: '', status: '' })
const dialog = ref<'' | 'request' | 'review' | 'visit' | 'photo' | 'close' | 'exception' | 'detail'>('')
const busy = ref(false)

const activeRequest = ref<EvidenceRecord | null>(null)
const activeReceipt = ref<EvidenceReceipt | null>(null)
const activeDetail = ref<
  (EvidenceReceipt & { 到场记录?: EvidenceRecord[]; 照片记录?: EvidenceRecord[] }) | null
>(null)
const reviewAction = ref<'受理' | '退回'>('受理')

const requestForm = ref({ rectify_no: '', actor: '', content: '', evidence: '' })
const reviewForm = ref({ reviewer: '', scope: '', note: '' })
const visitForm = ref({ actor: '', time: '', scope: '', segments: '', verdict: '' })
const photoForm = ref({ part: '', shot_at: '', submitted_at: '', claim: '' })
const closeForm = ref({ closer: '', note: '' })
const exceptionForm = ref({ rectify_no: '', approver: '', basis: '' })

const statCards = computed(() => [
  { label: '缺证说明', value: summary.value['说明'] ?? requests.value.length },
  { label: '待到场回执', value: summary.value['待到场回执'] ?? 0 },
  { label: '待补证回执', value: summary.value['待补证回执'] ?? 0 },
  { label: '已关闭回执', value: summary.value['已关闭回执'] ?? 0 },
])

function resetFilters() {
  filters.value = { rectify_no: '', status: '' }
  void reload()
}

async function reload() {
  pageError.value = ''
  try {
    const rectify = filters.value.rectify_no.trim()
    const receiptParams: Record<string, string> = {}
    if (rectify) receiptParams.rectify_no = rectify
    if (filters.value.status) receiptParams.status = filters.value.status
    const relatedParams: Record<string, string> = rectify ? { rectify_no: rectify } : {}
    const [r, q, t, s] = await Promise.all([
      listReceipts(receiptParams),
      listRequests(relatedParams),
      listTodos(relatedParams),
      loadSummary(),
    ])
    receipts.value = r
    requests.value = q
    todos.value = t
    summary.value = s
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '缺证办理数据读取失败'
  }
}

function openRequest() {
  requestForm.value = { rectify_no: '', actor: '', content: '', evidence: '' }
  pageError.value = ''
  dialog.value = 'request'
}

function openException() {
  exceptionForm.value = { rectify_no: '', approver: '', basis: '' }
  pageError.value = ''
  dialog.value = 'exception'
}

function openReview(request: EvidenceRecord, action: '受理' | '退回') {
  activeRequest.value = request
  reviewAction.value = action
  reviewForm.value = { reviewer: '', scope: '', note: '' }
  dialog.value = 'review'
}

function openVisit(receipt: EvidenceReceipt) {
  activeReceipt.value = receipt
  visitForm.value = { actor: '', time: '', scope: '', segments: '', verdict: '' }
  dialog.value = 'visit'
}

function openPhoto(receipt: EvidenceReceipt) {
  activeReceipt.value = receipt
  photoForm.value = { part: '', shot_at: '', submitted_at: '', claim: '' }
  dialog.value = 'photo'
}

function openClose(receipt: EvidenceReceipt) {
  activeReceipt.value = receipt
  closeForm.value = { closer: '', note: '' }
  dialog.value = 'close'
}

async function openDetail(receipt: EvidenceReceipt) {
  activeReceipt.value = receipt
  activeDetail.value = await getReceipt(Number(receipt.id))
  dialog.value = 'detail'
}

async function run(operation: () => Promise<{ ok: boolean; message: string }>) {
  busy.value = true
  pageError.value = ''
  pageMessage.value = ''
  try {
    const result = await operation()
    if (!result.ok) {
      pageError.value = result.message
      return
    }
    pageMessage.value = result.message
    dialog.value = ''
    await reload()
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '操作失败'
  } finally {
    busy.value = false
  }
}

function sendRequest() {
  return run(() => submitRequest({ ...requestForm.value }))
}

function sendReview() {
  const request = activeRequest.value
  if (!request) return
  return run(() => reviewRequest(Number(request.id), { action: reviewAction.value, ...reviewForm.value }))
}

function sendVisit() {
  const receipt = activeReceipt.value
  if (!receipt) return
  return run(() => submitVisit(Number(receipt.id), { ...visitForm.value }))
}

function sendPhoto() {
  const receipt = activeReceipt.value
  if (!receipt) return
  return run(() => submitPhoto(Number(receipt.id), { ...photoForm.value }))
}

function sendClose() {
  const receipt = activeReceipt.value
  if (!receipt) return
  return run(() => closeReceipt(Number(receipt.id), { ...closeForm.value }))
}

function sendException() {
  return run(() => grantException({ ...exceptionForm.value }))
}

onMounted(reload)
</script>
