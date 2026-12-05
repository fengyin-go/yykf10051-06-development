<template>
  <section class="page grade-page" data-module="grade" data-view="rating-rounds">
    <header class="page-head">
      <div>
        <h2>路况评级 · 分段凭据送审</h2>
        <p class="page-desc">
          评级员从仪器测段凭据确认长度与 IRI：打开拟确认记录、接收补传文件、裁定重叠段版本，
          签字回执固化本轮采纳的每段长度、IRI 与来源。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn primary" data-testid="go-roughness" to="/roughness">返回平整度检索原测段</RouterLink>
        <RouterLink class="btn ghost" data-testid="go-legacy-grade" to="/workbench/grade">通用评级工作台</RouterLink>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">评级轮次</span>
        <strong class="stat-value" data-testid="round-total">{{ rounds.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待处理（拟确认/退回核对）</span>
        <strong class="stat-value pending">{{ openCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已签字轮次</span>
        <strong class="stat-value done">{{ signedCount }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已签轮次累计有效长度</span>
        <strong class="stat-value">{{ signedLength }}<small> 米</small></strong>
      </article>
    </div>

    <div class="grade-grid">
      <!-- 送审清单 -->
      <section class="card round-list-card">
        <div class="card-head"><h3>路况评级送审清单</h3></div>
        <div class="round-list">
          <button
            v-for="round in rounds"
            :key="round.id"
            type="button"
            class="round-item"
            :class="{ active: selectedGradeId === round.grade_id }"
            :data-testid="`grade-row-${round.grade_id}`"
            :data-status="round.status"
            @click="openRound(round.grade_id)"
          >
            <div class="round-item-head">
              <strong>{{ round.round_code }}</strong>
              <span class="status-badge" :class="statusClass(round.status)" :data-testid="`round-status-${round.grade_id}`">
                {{ round.status }}
              </span>
            </div>
            <div class="round-item-sub">{{ round.grade_code }} · {{ round.lane_label }}</div>
            <div class="round-item-meta">
              <span>有效长度 <b>{{ round.ledger?.effective_length_m ?? '—' }}</b> 米</span>
              <span>重叠 <b>{{ round.ledger?.overlap_length_m ?? 0 }}</b> 米</span>
              <span>凭据 {{ round.sources.length }} 份</span>
            </div>
            <div class="round-item-foot">
              <span>{{ round.signer || '待签字' }}</span>
              <span>{{ round.updated_at }}</span>
            </div>
            <span class="open-link" :data-testid="`open-round-${round.grade_id}`">打开核对 →</span>
          </button>
          <p v-if="!rounds.length" class="empty-state">送审清单暂无轮次；在平整度测量上传仪器记录后会自动同步。</p>
        </div>
      </section>

      <!-- 轮次详情 / 签字回执 -->
      <section class="card detail-card" data-testid="round-detail">
        <p v-if="detailLoading" class="muted">正在打开轮次凭据…</p>
        <p v-else-if="!detail" class="muted">从左侧选择一条评级记录，核对仪器测段凭据并办理签字。</p>

        <template v-else>
          <div class="detail-head">
            <div>
              <h3>{{ detail.round.round_code }}
                <span class="status-badge" :class="statusClass(detail.round.status)" data-testid="round-status">
                  {{ detail.round.status }}
                </span>
              </h3>
              <p class="muted">
                {{ detail.round.grade_code }} · {{ detail.round.lane_label }} · 创建于 {{ detail.round.created_at }}
                <template v-if="detail.round.signer"> · 签字人 {{ detail.round.signer }}（{{ detail.round.signed_at }}）</template>
              </p>
            </div>
          </div>

          <p v-if="actionMessage" class="form-message" :class="actionMessage.kind" data-testid="grade-action-message">
            {{ actionMessage.text }}
          </p>

          <!-- 已签字：固化回执 -->
          <div v-if="detail.receipt" class="receipt" data-testid="sign-receipt">
            <div class="receipt-title">
              <span>签字回执 {{ detail.receipt.receipt_id }}</span>
              <span class="status-badge signed">已签字固化</span>
            </div>
            <p class="receipt-recon" data-testid="receipt-reconstruction">{{ detail.receipt.reconstruction }}</p>
            <div class="receipt-meta">
              <span>签字人：{{ detail.receipt.signer }}</span>
              <span>签字时间：{{ detail.receipt.signed_at }}</span>
              <span>加权 IRI：<b>{{ detail.receipt.weighted_iri }}</b></span>
              <span>评定等级：<b>{{ detail.receipt.adopted_grade }}</b>（建议 {{ detail.receipt.suggested_grade }}）</span>
            </div>

            <h4>本轮采纳的每段长度与 IRI</h4>
            <div class="table-scroll">
              <table class="data-table receipt-table">
                <thead>
                  <tr><th>序号</th><th>采纳桩号区间</th><th>长度(米)</th><th>IRI</th><th>采用的仪器记录</th><th>重叠说明</th></tr>
                </thead>
                <tbody>
                  <tr
                    v-for="seg in detail.receipt.adopted_segments"
                    :key="seg.segment_uid"
                    :data-testid="`receipt-adopted-row-${seg.seq}`"
                  >
                    <td>{{ seg.seq }}</td>
                    <td>{{ seg.range_text }}</td>
                    <td><b>{{ seg.length_m }}</b></td>
                    <td>{{ fmtIri(seg.iri) }}</td>
                    <td>
                      <span class="badge basis">{{ seg.file_code }}</span>
                      <span class="receipt-filename" :title="seg.file_name">{{ seg.file_name }}</span>
                    </td>
                    <td>
                      <span v-if="seg.contains_overlap" class="badge overlap">含重叠 {{ seg.overlap_piece_keys.join('、') }}</span>
                      <span v-else class="muted">独立区间</span>
                    </td>
                  </tr>
                </tbody>
                <tfoot>
                  <tr>
                    <td colspan="2">有效长度合计（重叠只计一次）</td>
                    <td><b data-testid="receipt-total-length">{{ detail.receipt.effective_length_m }}</b></td>
                    <td colspan="3"></td>
                  </tr>
                </tfoot>
              </table>
            </div>

            <h4>重叠段版本区分（本轮采纳 vs 另一次测得）</h4>
            <div
              v-for="overlap in detail.receipt.overlap_ledger"
              :key="overlap.key"
              class="overlap-receipt-box"
              :data-testid="`receipt-overlap-${overlap.key}`"
            >
              <div class="overlap-range">{{ overlap.range_text }} · 重叠 {{ overlap.length_m }} 米</div>
              <div class="version adopt" data-testid="receipt-adopted-version">
                <span class="badge adopted">本轮已采纳版本</span>
                <b>{{ overlap.adopted_version?.file_code }}</b>
                （{{ overlap.adopted_version?.file_name }}）· IRI <b>{{ fmtIri(overlap.adopted_version?.iri ?? 0) }}</b>
                · 测段 {{ overlap.adopted_version?.segment_uid }}
              </div>
              <div
                v-for="other in overlap.other_versions"
                :key="other.segment_uid"
                class="version alternative"
                data-testid="receipt-other-version"
              >
                <span class="badge alternative">另一次测得版本（保留回查）</span>
                <b>{{ other.file_code }}</b>
                （{{ other.file_name }}）· IRI <b>{{ fmtIri(other.iri) }}</b>
                · 测段 {{ other.segment_uid }}
              </div>
              <p class="overlap-note">{{ overlap.note }}</p>
            </div>
            <p v-if="!detail.receipt.overlap_ledger.length" class="muted">本轮无重叠段。</p>

            <h4>本轮采集凭据（可回查原文件）</h4>
            <ul class="source-list">
              <li v-for="src in detail.receipt.source_files" :key="src.file_id" :data-testid="`receipt-source-${src.file_id}`">
                <span class="badge basis">{{ src.file_code }}</span>
                {{ src.file_name }}
                <span class="muted">（第{{ src.basis_no }}份依据 · 指纹 {{ src.content_hash.slice(0, 10) }}… · {{ src.received_at }}）</span>
              </li>
            </ul>
            <RouterLink class="btn primary" data-testid="back-to-roughness" :to="`/roughness?q=${detail.receipt.round_code}`">
              返回平整度检索该轮原测段
            </RouterLink>
          </div>

          <!-- 未签字：核对 + 补传 + 签字 -->
          <template v-else>
            <div v-if="detail.round.review" class="review-banner" data-testid="review-banner">
              已要求重新核对：{{ detail.round.review.reason }}（{{ detail.round.review.signer }} · {{ detail.round.review.at }}）
            </div>

            <h4>本轮仪器测段凭据</h4>
            <div class="source-cards">
              <div v-for="src in detail.round.sources" :key="src.id" class="source-card" :data-testid="`source-file-${src.id}`">
                <div class="source-card-head">
                  <span class="badge basis">{{ src.file_code }} · 第{{ src.basis_no }}份采集依据</span>
                  <code>{{ src.content_hash.slice(0, 8) }}</code>
                </div>
                <div class="source-name" :title="src.file_name">{{ src.file_name }}</div>
                <div v-for="seg in src.segments" :key="seg.segment_uid" class="seg-line">
                  {{ seg.segment_uid }}：{{ seg.start_station }}~{{ seg.end_station }} · {{ seg.length_m }} 米 · IRI {{ fmtIri(seg.iri) }}
                </div>
              </div>
            </div>

            <!-- 补传文件 -->
            <form class="supplement-form" data-testid="supplement-form" @submit.prevent="submitSupplement">
              <h4>上传补传仪器文件</h4>
              <p class="card-hint">评级员打开拟确认记录后补传；文件内容与已接收凭据一致时（即使改名）只识别为同一份依据。</p>
              <div class="field-row">
                <label class="field grow"><span>文件名</span>
                  <input v-model="supplement.fileName" data-testid="supplement-文件名" placeholder="补传文件名（可换名）" />
                </label>
                <label class="field"><span>路线</span>
                  <input v-model="supplement.route" data-testid="supplement-路线编号" style="width: 110px" />
                </label>
                <label class="field"><span>方向</span>
                  <select v-model="supplement.direction" data-testid="supplement-方向" style="width: 100px">
                    <option v-for="d in directions" :key="d" :value="d">{{ d }}</option>
                  </select>
                </label>
              </div>
              <div class="field-row">
                <label class="field"><span>起点桩号</span>
                  <input v-model="supplement.start" data-testid="supplement-起点桩号" placeholder="K6+150" />
                </label>
                <label class="field"><span>终点桩号</span>
                  <input v-model="supplement.end" data-testid="supplement-终点桩号" placeholder="K6+250" />
                </label>
                <label class="field"><span>IRI 值</span>
                  <input v-model="supplement.iri" data-testid="supplement-IRI值" type="number" step="0.01" min="0" placeholder="3.0" style="width: 120px" />
                </label>
              </div>
              <label class="field file-field">
                <span>或选择仪器文件（CSV/JSON/TXT）</span>
                <input ref="suppFileInput" type="file" data-testid="supplement-file-input"
                  accept=".json,.csv,.txt,text/csv,application/json" @change="onPickSupplementFile" />
                <em v-if="suppPickedName" class="picked">已选择：{{ suppPickedName }}</em>
              </label>
              <button class="btn" type="submit" data-testid="upload-supplement" :disabled="submitting">
                {{ submitting ? '处理中…' : '上传补传并重新核对' }}
              </button>
            </form>

            <!-- 台账与重叠裁定 -->
            <h4>长度与 IRI 核对台账（重叠段选择本轮采纳版本）</h4>
            <div class="ledger-toolbar">
              <button class="btn ghost" type="button" data-testid="adopt-first" @click="applyPolicy('first')">
                重叠段统一采用首次依据
              </button>
              <button class="btn ghost" type="button" data-testid="adopt-latest" @click="applyPolicy('latest')">
                重叠段统一采用补传最新值
              </button>
              <span class="muted">并集有效长度 <b data-testid="ledger-effective">{{ detail.ledger.effective_length_m }}</b> 米；
                重叠 <b>{{ detail.ledger.overlap_length_m }}</b> 米只计一次</span>
            </div>
            <div class="table-scroll">
              <table class="data-table ledger-table">
                <thead>
                  <tr><th>切片</th><th>桩号区间</th><th>长度(米)</th><th>候选仪器读数（点选本轮采纳）</th></tr>
                </thead>
                <tbody>
                  <tr v-for="piece in detail.ledger.pieces" :key="piece.key" :class="{ 'overlap-row': piece.overlap }">
                    <td>{{ piece.seq }}</td>
                    <td>{{ piece.range_text }}<span v-if="piece.overlap" class="badge overlap">重叠</span></td>
                    <td>{{ piece.length_m }}</td>
                    <td>
                      <div v-for="cand in piece.candidates" :key="cand.segment_uid" class="choice-row">
                        <label class="choice-label" :data-testid="`overlap-choice-${piece.key}-${cand.file_id}`">
                          <input
                            type="radio"
                            :name="`choice-${piece.key}`"
                            :value="String(cand.file_id)"
                            v-model="decisions[piece.key]"
                          />
                          <span class="badge basis">{{ cand.file_code }}</span>
                          <span class="choice-name" :title="cand.file_name">{{ cand.file_name }}</span>
                          <span>IRI <b>{{ fmtIri(cand.iri) }}</b></span>
                          <span class="muted">{{ cand.start_station }}~{{ cand.end_station }}</span>
                          <span v-if="!piece.overlap" class="muted">唯一凭据，自动采纳</span>
                        </label>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>

            <!-- 签字 / 退回 -->
            <div class="sign-bar">
              <label class="field signer-field">
                <span>评级员签字</span>
                <input v-model="signer" data-testid="signer-name" placeholder="评级员姓名" />
              </label>
              <label class="field grade-field">
                <span>评定等级（可改）</span>
                <input v-model="signGrade" data-testid="sign-grade" placeholder="A/B/C/D" style="width: 90px" />
              </label>
              <label class="field grow">
                <span>签字备注</span>
                <input v-model="signRemark" data-testid="sign-remark" placeholder="如：按补传凭据接续合法范围" />
              </label>
            </div>
            <div class="page-actions sign-actions">
              <button class="btn primary" type="button" data-testid="sign-round" :disabled="submitting" @click="submitSign">
                核对无误，签字并生成回执
              </button>
              <div class="recheck-box">
                <input v-model="recheckReason" data-testid="recheck-reason" placeholder="要求重新核对的原因" />
                <button class="btn danger" type="button" data-testid="request-recheck" :disabled="submitting" @click="submitRecheck">
                  要求重新核对
                </button>
              </div>
            </div>
            <p class="muted sign-hint">
              签字后回执固化：本轮采用的每段长度与 IRI、重叠 50 米由哪份记录提供、另一次测得版本均可还原回查；
              若凭据超出合法接续范围或读数存疑，可要求重新核对。
            </p>
          </template>
        </template>
      </section>
    </div>

    <!-- 通用评级台账（原有模块） -->
    <section class="card">
      <div class="card-head">
        <h3>路况评级通用台账</h3>
        <span class="muted">轮次型记录的“评级确认”动作同样会按首次依据完成签字回执</span>
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>评级编号</th><th>路段编号</th><th>评定等级</th><th>评定日期</th><th>负责人</th><th>状态</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in genericRows" :key="String(row.id)" :data-testid="`grade-row-generic-${row.id}`">
              <td>{{ row['评级编号'] ?? '—' }}</td>
              <td>{{ row['路段编号'] ?? '—' }}</td>
              <td>{{ row['评定等级'] ?? '—' }}</td>
              <td>{{ row['评定日期'] ?? '—' }}</td>
              <td>{{ row['负责人'] ?? '—' }}</td>
              <td>{{ row.status }}</td>
              <td class="row-actions">
                <button
                  v-for="action in gradeMeta.actions"
                  :key="action"
                  class="link"
                  type="button"
                  :data-testid="`action-${row.id}-${action}`"
                  @click="runGenericAction(action, row)"
                >{{ action }}</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { listEntries, runAction as applyAction } from '@/api/backend-service'
import {
  getReconciliation,
  listRatingRounds,
  recheckRound,
  signRound,
  supplementToGrade,
  type RatingRound,
} from '@/api/flatness'
import { moduleMeta } from '@/data/modules'
import type { EntryRow } from '@/data/types'

const route = useRoute()
const gradeMeta = moduleMeta('grade')
const directions = ['东行', '西行', '南行', '北行']

type ReconDetail = Awaited<ReturnType<typeof getReconciliation>>

const rounds = ref<RatingRound[]>([])
const genericRows = ref<EntryRow[]>([])
const selectedGradeId = ref<number | null>(null)
const detail = ref<ReconDetail | null>(null)
const detailLoading = ref(false)
const submitting = ref(false)
const actionMessage = ref<{ kind: 'ok' | 'error'; text: string } | null>(null)

const signer = ref('评级员李工')
const signGrade = ref('B')
const signRemark = ref('')
const decisions = ref<Record<string, string>>({})
const recheckReason = ref('重叠段两份仪器读数差异较大，需重新核对')

const supplement = ref({
  fileName: '', route: '', direction: '东行', start: '', end: '', iri: '',
  instrument: '', operator: '', date: new Date().toISOString().slice(0, 10),
})
const suppFileInput = ref<HTMLInputElement | null>(null)
const suppPickedName = ref('')
const suppContent = ref<string | null>(null)

const openCount = computed(() => rounds.value.filter((r) => r.status !== '已签字').length)
const signedCount = computed(() => rounds.value.filter((r) => r.status === '已签字').length)
const signedLength = computed(() =>
  rounds.value
    .filter((r) => r.status === '已签字')
    .reduce((sum, r) => sum + Number(r.ledger?.effective_length_m ?? 0), 0),
)

function fmtIri(value: number): string {
  const number = Number(value)
  if (!Number.isFinite(number)) return String(value)
  return Number.isInteger(number) ? number.toFixed(1) : String(number)
}

function statusClass(status: string): string {
  if (status === '已签字' || status === '已确认') return 'signed'
  if (status === '退回核对' || status === '已撤回') return 'recheck'
  return 'pending'
}

async function loadRounds() {
  const result = await listRatingRounds()
  rounds.value = result.items
}

async function loadGenericRows() {
  const page = await listEntries('grade')
  genericRows.value = page.items
}

async function openRound(gradeId: number) {
  selectedGradeId.value = gradeId
  detailLoading.value = true
  actionMessage.value = null
  try {
    const d = await getReconciliation(gradeId)
    if (!d.ok) {
      detail.value = null
      actionMessage.value = { kind: 'error', text: d.message || '轮次凭据打开失败' }
      return
    }
    detail.value = d
    const gradeOwner = d.grade['负责人']
    if (typeof gradeOwner === 'string' && gradeOwner) signer.value = gradeOwner
    signGrade.value = d.receipt?.adopted_grade ?? ''
    const map: Record<string, string> = {}
    for (const piece of d.ledger.pieces) {
      if (piece.candidates.length) map[piece.key] = String(piece.candidates[0].file_id)
    }
    decisions.value = map
    const [routeName = '', direction = ''] = d.round.lane_key.split('|')
    supplement.value.route = routeName || d.round.lane_label
    supplement.value.direction = direction || '东行'
  } catch (error) {
    detail.value = null
    actionMessage.value = { kind: 'error', text: error instanceof Error ? error.message : '轮次打开失败' }
  } finally {
    detailLoading.value = false
  }
}

async function onPickSupplementFile(event: Event) {
  const input = event.target as HTMLInputElement
  const picked = input.files?.[0]
  if (!picked) return
  suppPickedName.value = picked.name
  suppContent.value = await picked.text()
  if (!supplement.value.fileName) supplement.value.fileName = picked.name
}

function applyPolicy(policy: 'first' | 'latest') {
  if (!detail.value) return
  for (const piece of detail.value.ledger.pieces) {
    if (!piece.overlap || !piece.candidates.length) continue
    const chosen = policy === 'latest' ? piece.candidates[piece.candidates.length - 1] : piece.candidates[0]
    decisions.value[piece.key] = String(chosen.file_id)
  }
}

async function submitSupplement() {
  if (selectedGradeId.value == null) return
  submitting.value = true
  actionMessage.value = null
  try {
    const payload: Record<string, unknown> = {
      文件名: supplement.value.fileName || suppPickedName.value || undefined,
      路线编号: supplement.value.route || undefined,
      方向: supplement.value.direction,
      起点桩号: supplement.value.start,
      终点桩号: supplement.value.end,
      IRI值: supplement.value.iri,
      测量日期: supplement.value.date || undefined,
      仪器编号: supplement.value.instrument || undefined,
      负责人: supplement.value.operator || signer.value,
    }
    if (suppContent.value != null && suppPickedName.value) {
      payload.file_name = suppPickedName.value
      payload.content = suppContent.value
    }
    const result = await supplementToGrade(selectedGradeId.value, payload)
    if (!result.ok) {
      actionMessage.value = { kind: 'error', text: result.message }
      return
    }
    actionMessage.value = { kind: 'ok', text: result.message }
    suppPickedName.value = ''
    suppContent.value = null
    if (suppFileInput.value) suppFileInput.value.value = ''
    supplement.value.start = ''
    supplement.value.end = ''
    supplement.value.iri = ''
    await openRound(selectedGradeId.value)
    await loadRounds()
  } catch (error) {
    actionMessage.value = { kind: 'error', text: error instanceof Error ? error.message : '补传失败' }
  } finally {
    submitting.value = false
  }
}

async function submitSign() {
  if (selectedGradeId.value == null) return
  if (!signer.value.trim()) {
    actionMessage.value = { kind: 'error', text: '请填写评级员签字人' }
    return
  }
  submitting.value = true
  actionMessage.value = null
  try {
    const result = await signRound(selectedGradeId.value, {
      signer: signer.value.trim(),
      grade: signGrade.value.trim() || undefined,
      remark: signRemark.value.trim() || undefined,
      decision: { ...decisions.value },
      policy: 'first',
    })
    if (!result.ok) {
      actionMessage.value = { kind: 'error', text: result.message }
      return
    }
    actionMessage.value = { kind: 'ok', text: result.message }
    await openRound(selectedGradeId.value)
    await loadRounds()
    await loadGenericRows()
  } catch (error) {
    actionMessage.value = { kind: 'error', text: error instanceof Error ? error.message : '签字失败' }
  } finally {
    submitting.value = false
  }
}

async function submitRecheck() {
  if (selectedGradeId.value == null) return
  submitting.value = true
  actionMessage.value = null
  try {
    const result = await recheckRound(selectedGradeId.value, {
      reason: recheckReason.value.trim() || '评级员要求重新核对',
      signer: signer.value.trim() || '评级员',
    })
    if (!result.ok) {
      actionMessage.value = { kind: 'error', text: result.message }
      return
    }
    actionMessage.value = { kind: 'ok', text: result.message }
    await openRound(selectedGradeId.value)
    await loadRounds()
    await loadGenericRows()
  } catch (error) {
    actionMessage.value = { kind: 'error', text: error instanceof Error ? error.message : '退回失败' }
  } finally {
    submitting.value = false
  }
}

async function runGenericAction(action: string, row: EntryRow) {
  try {
    const result = await applyAction('grade', Number(row.id), action)
    if (!result.ok) {
      actionMessage.value = { kind: 'error', text: result.message }
    }
    await Promise.all([loadGenericRows(), loadRounds()])
    if (selectedGradeId.value != null) await openRound(selectedGradeId.value)
  } catch (error) {
    actionMessage.value = { kind: 'error', text: error instanceof Error ? error.message : '操作失败' }
  }
}

onMounted(async () => {
  await Promise.all([loadRounds(), loadGenericRows()])
  const gradeId = route.query.gradeId
  if (typeof gradeId === 'string' && gradeId && /^\d+$/.test(gradeId)) {
    await openRound(Number(gradeId))
  }
})
</script>

<style scoped>
.grade-grid {
  display: grid;
  grid-template-columns: minmax(320px, 420px) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
  margin-bottom: 16px;
}
.card { background: #fff; border: 1px solid var(--border); border-radius: 12px; padding: 16px 18px; margin-bottom: 16px; }
.card-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 10px; }
.card h3 { margin: 0; font-size: 16px; }
.muted { color: var(--muted); font-size: 12px; }
.pending { color: #b45309; }
.done { color: #166534; }
.round-list { display: flex; flex-direction: column; gap: 10px; max-height: 720px; overflow-y: auto; padding-right: 4px; }
.round-item {
  text-align: left; border: 1px solid var(--border); border-radius: 10px; background: #fbfdfc;
  padding: 12px; cursor: pointer; font: inherit; color: inherit; position: relative; width: 100%;
}
.round-item:hover { border-color: #708c70; }
.round-item.active { border-color: var(--brand); box-shadow: 0 0 0 2px rgb(31 111 235 / 14%); background: #f4f8ff; }
.round-item-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.round-item-sub { font-size: 12px; color: var(--muted); margin: 4px 0 8px; }
.round-item-meta { display: flex; flex-wrap: wrap; gap: 10px; font-size: 12px; }
.round-item-foot { display: flex; justify-content: space-between; gap: 8px; font-size: 11px; color: var(--muted); margin-top: 8px; }
.open-link { position: absolute; right: 12px; bottom: 10px; color: var(--brand); font-size: 12px; }
.status-badge { border-radius: 999px; padding: 2px 10px; font-size: 12px; white-space: nowrap; background: #fef3c7; color: #92400e; }
.status-badge.signed { background: #dcfce7; color: #166534; }
.status-badge.recheck { background: #fee2e2; color: #991b1b; }
.detail-head h3 { display: flex; align-items: center; gap: 10px; font-size: 18px; flex-wrap: wrap; }
.form-message { margin: 8px 0; padding: 8px 10px; border-radius: 6px; font-size: 13px; line-height: 1.6; }
.form-message.ok { background: #e7f3ec; color: #166534; }
.form-message.error { background: #fdecea; color: #b42318; }
.review-banner { background: #fdecea; border: 1px solid #f3b4ad; color: #991b1b; border-radius: 8px; padding: 10px 12px; font-size: 13px; margin-bottom: 12px; }
h4 { font-size: 14px; margin: 18px 0 8px; }
.source-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 10px; }
.source-card { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; background: #fafbfc; }
.source-card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
.source-name { font-size: 13px; font-weight: 600; margin: 6px 0; word-break: break-all; }
.seg-line { font-size: 12px; color: #374151; line-height: 1.7; }
.badge { display: inline-block; border-radius: 999px; padding: 1px 8px; font-size: 11px; white-space: nowrap; }
.badge.basis { background: #e6ede7; color: #344e40; }
.badge.overlap { background: #fff1d6; color: #8a5a00; margin-left: 6px; }
.badge.adopted { background: #dcfce7; color: #166534; font-weight: 700; }
.badge.alternative { background: #eef2ff; color: #3730a3; font-weight: 700; }
.supplement-form { border: 1px dashed #9eafa4; border-radius: 10px; padding: 12px 14px; margin: 12px 0; background: #fbfdfc; }
.card-hint { color: var(--muted); font-size: 12px; line-height: 1.6; margin: 0 0 10px; }
.field { display: flex; flex-direction: column; gap: 4px; margin-bottom: 10px; font-size: 12px; color: var(--muted); }
.field input, .field select { font: inherit; color: #1f2937; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px 10px; background: #fff; }
.field-row { display: flex; gap: 10px; }
.field-row .field { flex: 1; }
.field.grow { flex: 1; }
.file-field input[type='file'] { padding: 6px; }
.picked { color: #175849; font-style: normal; font-size: 12px; }
.ledger-toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 8px; }
.ledger-table tr.overlap-row { background: #fffaf0; }
.choice-row { padding: 2px 0; }
.choice-label { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 12px; cursor: pointer; padding: 3px 0; }
.choice-name { max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sign-bar { display: flex; gap: 10px; align-items: flex-end; margin-top: 14px; flex-wrap: wrap; }
.signer-field { width: 200px; }
.grade-field { margin-bottom: 10px; }
.sign-actions { display: flex; justify-content: space-between; gap: 12px; flex-wrap: wrap; align-items: flex-end; }
.recheck-box { display: flex; gap: 8px; align-items: center; flex: 1; min-width: 280px; justify-content: flex-end; }
.recheck-box input { border: 1px solid #9eafa4; border-radius: 6px; padding: 8px 10px; font: inherit; min-width: 220px; flex: 1; max-width: 360px; }
.btn.danger { border-color: #f3b4ad; color: #b42318; background: #fff; }
.btn.danger:hover { background: #fdecea; }
.sign-hint { line-height: 1.7; margin-top: 10px; }
.receipt { border: 2px solid #708c70; border-radius: 12px; padding: 16px; background: #fbfefc; }
.receipt-title { display: flex; justify-content: space-between; align-items: center; gap: 10px; font-size: 17px; font-weight: 700; margin-bottom: 8px; flex-wrap: wrap; }
.receipt-recon { background: #eef5ef; border-radius: 8px; padding: 10px 12px; font-size: 13px; line-height: 1.8; }
.receipt-meta { display: flex; flex-wrap: wrap; gap: 14px; font-size: 12px; color: #374151; margin: 10px 0; }
.receipt-table tfoot td { font-weight: 700; background: #e6ede7; }
.receipt-filename { font-size: 12px; color: var(--muted); display: inline-block; max-width: 220px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; vertical-align: bottom; }
.overlap-receipt-box { border: 1px solid #e0b341; background: #fff8e6; border-radius: 8px; padding: 10px 12px; margin-bottom: 10px; }
.overlap-range { font-weight: 700; color: #8a5a00; font-size: 13px; margin-bottom: 6px; }
.version { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 13px; padding: 4px 0; }
.version.adopt { color: #166534; }
.version.alternative { color: #3730a3; }
.overlap-note { font-size: 12px; color: #6b5410; line-height: 1.7; margin: 6px 0 0; }
.source-list { list-style: none; padding: 0; margin: 0 0 12px; }
.source-list li { font-size: 12px; line-height: 1.9; }
@media (max-width: 1080px) {
  .grade-grid { grid-template-columns: 1fr; }
  .round-list { max-height: none; }
}
</style>
