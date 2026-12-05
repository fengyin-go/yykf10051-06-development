<template>
  <section class="page flatness-page" data-module="roughness" data-view="flatness-import">
    <header class="page-head">
      <div>
        <h2>平整度测量 · 分段导入</h2>
        <p class="page-desc">
          检测员按仪器实测起止桩号上传分段记录；同一车道重叠测段在评级轮次中只计一次，
          每份仪器凭据与旧读数都可回查。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn primary" data-testid="go-grade-list" to="/grade">
          前往路况评级送审清单
        </RouterLink>
        <RouterLink class="btn ghost" data-testid="go-legacy-workbench" to="/workbench/roughness">
          通用登记工作台
        </RouterLink>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card">
        <span class="stat-label">已接收仪器凭据</span>
        <strong class="stat-value" data-testid="stat-file-count">{{ files.length }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">仪器原测段总数</span>
        <strong class="stat-value" data-testid="stat-segment-count">{{ segmentTotal }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">当前车道并集有效长度</span>
        <strong class="stat-value">
          <span data-testid="coverage-effective-length">{{ coverage ? coverage.effective_length_m : '—' }}</span>
          <small v-if="coverage">米</small>
        </strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">重叠长度（只计一次）</span>
        <strong class="stat-value overlap-value">
          <span data-testid="coverage-overlap-length">{{ coverage ? coverage.overlap_length_m : '—' }}</span>
          <small v-if="coverage">米</small>
        </strong>
      </article>
    </div>

    <div class="flat-grid">
      <!-- 上传区 -->
      <form class="card upload-card" data-testid="flatness-upload-form" @submit.prevent="submitUpload">
        <h3>仪器记录上传</h3>
        <p class="card-hint">填写单测段读数，或选择仪器导出的 CSV / JSON / TXT 文件；相同测段内容换文件名重传会自动识别为同一份凭据。</p>

        <label class="field">
          <span>文件名</span>
          <input v-model="form.fileName" data-testid="import-文件名" placeholder="例如 K6东行+000-200.iri" />
        </label>
        <div class="field-row">
          <label class="field">
            <span>路线</span>
            <input v-model="form.route" data-testid="import-路线编号" placeholder="K6" />
          </label>
          <label class="field">
            <span>方向</span>
            <select v-model="form.direction" data-testid="import-方向">
              <option v-for="d in directions" :key="d" :value="d">{{ d }}</option>
            </select>
          </label>
          <label class="field narrow">
            <span>车道号</span>
            <input v-model="form.laneNo" data-testid="import-车道号" placeholder="选填" />
          </label>
        </div>
        <div class="field-row">
          <label class="field">
            <span>起点桩号</span>
            <input v-model="form.start" data-testid="import-起点桩号" placeholder="K6+000" required />
          </label>
          <label class="field">
            <span>终点桩号</span>
            <input v-model="form.end" data-testid="import-终点桩号" placeholder="K6+200" required />
          </label>
        </div>
        <div class="field-row">
          <label class="field">
            <span>IRI 值</span>
            <input v-model="form.iri" data-testid="import-IRI值" type="number" step="0.01" min="0" placeholder="2.0" required />
          </label>
          <label class="field">
            <span>测量日期</span>
            <input v-model="form.date" data-testid="import-测量日期" type="date" />
          </label>
        </div>
        <div class="field-row">
          <label class="field">
            <span>仪器编号</span>
            <input v-model="form.instrument" data-testid="import-仪器编号" placeholder="IRI-0001" />
          </label>
          <label class="field">
            <span>检测员</span>
            <input v-model="form.operator" data-testid="import-负责人" placeholder="检测员姓名" />
          </label>
        </div>

        <label class="field file-field">
          <span>仪器文件（可选，解析后覆盖上方桩号/IRI）</span>
          <input
            ref="fileInput"
            type="file"
            data-testid="instrument-file-input"
            accept=".json,.csv,.txt,text/csv,application/json"
            @change="onPickFile"
          />
          <em v-if="pickedFileName" class="picked">已选择：{{ pickedFileName }}（{{ fileContent?.length ?? 0 }} 字符）</em>
        </label>

        <div class="page-actions">
          <button class="btn primary" type="submit" data-testid="upload-instrument" :disabled="submitting">
            {{ submitting ? '上传识别中…' : '上传仪器记录' }}
          </button>
          <button class="btn ghost" type="button" data-testid="reset-import-form" @click="resetForm">清空</button>
        </div>
        <p v-if="message" class="form-message" :class="message.kind" data-testid="import-message">
          {{ message.text }}
          <RouterLink v-if="message.gradeId" class="inline-link" :to="`/grade?gradeId=${message.gradeId}`">
            打开评级轮次 →
          </RouterLink>
        </p>
      </form>

      <div class="right-col">
        <!-- 覆盖核对 -->
        <section class="card">
          <div class="card-head">
            <h3>覆盖长度核对</h3>
            <div class="card-actions">
              <select v-model="selectedLane" data-testid="coverage-lane-select" @change="loadCoverage">
                <option value="">选择车道</option>
                <option v-for="lane in lanes" :key="lane" :value="lane">{{ lane }}</option>
              </select>
              <button class="btn" type="button" data-testid="check-coverage" :disabled="coverageLoading" @click="loadCoverage">
                核对覆盖
              </button>
            </div>
          </div>
          <p v-if="coverageError" class="error-text" data-testid="coverage-error">{{ coverageError }}</p>
          <div v-if="coverage" class="coverage-body">
            <p class="coverage-line">
              车道 <strong>{{ coverage.lane_label }}</strong> 共 {{ coverage.files.length }} 份依据、
              切分 {{ coverage.pieces.length }} 个测段片；
              并集完整覆盖 <strong data-testid="coverage-range">{{ coverageRangeText }}</strong>。
            </p>
            <div
              v-for="overlap in coverage.overlaps"
              :key="overlap.key"
              class="overlap-box"
              data-testid="coverage-overlap"
            >
              <div class="overlap-title">
                重叠段 {{ overlap.range_text }} · 有效长度 {{ overlap.length_m }} 米（同一轮只计一次）
              </div>
              <div v-for="reading in overlap.readings" :key="reading.segment_uid" class="reading-row">
                <span class="badge basis">第{{ reading.basis_no }}份依据 {{ reading.file_code }}</span>
                <span class="reading-name" :title="reading.file_name">{{ reading.file_name }}</span>
                <span class="reading-iri">IRI {{ reading.iri }}</span>
                <span class="reading-range">{{ reading.start_station }}~{{ reading.end_station }}</span>
              </div>
            </div>
            <p v-if="!coverage.overlaps.length" class="muted">各依据之间没有重叠区间。</p>
          </div>
          <p v-else class="muted">上传文件后选择车道并点击“核对覆盖”，查看并集长度与重叠读数。</p>
        </section>

        <!-- 采集依据列表 -->
        <section class="card">
          <div class="card-head">
            <h3>已接收仪器采集依据</h3>
            <span class="muted">内容指纹去重 · 改名重传不新增依据</span>
          </div>
          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr>
                  <th>凭据编号</th><th>文件名/别名</th><th>车道</th><th>实测测段</th><th>IRI</th>
                  <th>长度(米)</th><th>指纹</th><th>接收时间</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="file in files" :key="file.id" :data-testid="`file-row-${file.id}`" :data-code="file.file_code">
                  <td>
                    <strong>{{ file.file_code }}</strong>
                    <span class="badge basis">第{{ file.basis_no }}份</span>
                    <span v-if="(file.import_count ?? 1) > 1" class="badge dup" :data-testid="`file-duplicate-${file.id}`">
                      重传{{ file.import_count }}次已识别
                    </span>
                  </td>
                  <td>
                    <div>{{ file.file_name }}</div>
                    <div v-for="alias in extraNames(file)" :key="alias" class="alias">别名：{{ alias }}</div>
                  </td>
                  <td>{{ file.lane_label }}</td>
                  <td>
                    <div v-for="seg in file.segments" :key="seg.segment_uid" class="seg-line">
                      {{ seg.start_station }}~{{ seg.end_station }}
                    </div>
                  </td>
                  <td>
                    <div v-for="seg in file.segments" :key="seg.segment_uid">{{ seg.iri }}</div>
                  </td>
                  <td>{{ totalLength(file) }}</td>
                  <td><code>{{ file.content_hash.slice(0, 8) }}</code></td>
                  <td class="nowrap">{{ file.received_at }}</td>
                </tr>
                <tr v-if="!files.length">
                  <td colspan="8" class="empty-state">暂无仪器记录，请先上传第一份测段文件。</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>

    <!-- 原测段检索 -->
    <section class="card search-card">
      <div class="card-head">
        <h3>该轮原测段检索</h3>
        <span class="muted">可按评级轮次号（如 PR-0001）、桩号（K6+150）、测段编号或 IRI 检索</span>
      </div>
      <form class="filter-bar" data-testid="segment-search-form" @submit.prevent="searchSegments">
        <label class="filter-item grow">
          <span>关键词</span>
          <input v-model="searchKeyword" data-testid="segment-keyword" placeholder="PR-0001 / K6+150 / RF-0002-S01" />
        </label>
        <label class="filter-item">
          <span>车道</span>
          <input v-model="searchLane" data-testid="segment-lane" placeholder="K6东行（选填）" />
        </label>
        <button class="btn primary" type="submit" data-testid="search-segments" :disabled="searching">检索原测段</button>
      </form>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>原测段编号</th><th>车道</th><th>桩号区间</th><th>长度(米)</th><th>IRI</th>
              <th>来源仪器凭据</th><th>所属评级轮次</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="seg in segmentResults" :key="String(seg.segment_uid)" :data-testid="`segment-row-${seg.segment_uid}`">
              <td><code>{{ seg.segment_uid }}</code></td>
              <td>{{ String(seg.lane_label ?? '') }}</td>
              <td>{{ seg.start_station }}~{{ seg.end_station }}</td>
              <td>{{ seg.length_m }}</td>
              <td>{{ seg.iri }}</td>
              <td>{{ seg.file_code }} · {{ seg.file_name }}</td>
              <td>
                <RouterLink
                  v-for="round in (seg.rounds as Array<{ round_code: string; status: string; grade_id?: number }> ?? [])"
                  :key="round.round_code"
                  class="inline-link"
                  :to="round.grade_id ? `/grade?gradeId=${round.grade_id}` : '/grade'"
                >
                  {{ round.round_code }}（{{ round.status }}）
                </RouterLink>
                <span v-if="!(seg.rounds as unknown[] | undefined)?.length" class="muted">未入轮</span>
              </td>
            </tr>
            <tr v-if="!segmentResults.length">
              <td colspan="7" class="empty-state">输入关键词后检索仪器原测段。</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <!-- 通用平整度台账（原有模块数据） -->
    <section class="card">
      <div class="card-head">
        <h3>平整度通用台账</h3>
        <RouterLink class="link" to="/workbench/roughness">在通用工作台执行状态动作 →</RouterLink>
      </div>
      <div class="table-scroll">
        <table class="data-table">
          <thead>
            <tr><th>测量编号</th><th>IRI值</th><th>测量长度</th><th>评定结果</th><th>负责人</th><th>状态</th><th>附注</th></tr>
          </thead>
          <tbody>
            <tr v-for="row in genericRows" :key="String(row.id)" :data-testid="`generic-rough-row-${row.id}`">
              <td>{{ row['测量编号'] ?? '—' }}</td>
              <td>{{ row['IRI值'] ?? '—' }}</td>
              <td>{{ row['测量长度'] ?? '—' }}</td>
              <td>{{ row['评定结果'] ?? '—' }}</td>
              <td>{{ row['负责人'] ?? '—' }}</td>
              <td><span class="status-tag" :data-status="String(row.status)">{{ row.status }}</span></td>
              <td class="wrap">{{ row['附注'] ?? '—' }}</td>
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

import { listEntries } from '@/api/backend-service'
import {
  getCoverage,
  importInstrument,
  listInstrumentFiles,
  searchOriginalSegments,
  type SourceFile,
} from '@/api/flatness'
import type { EntryRow } from '@/data/types'

const route = useRoute()

type FormState = {
  fileName: string
  route: string
  direction: string
  laneNo: string
  start: string
  end: string
  iri: string
  date: string
  instrument: string
  operator: string
}

function todayLocal(): string {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${now.getFullYear()}-${month}-${day}`
}

const directions = ['东行', '西行', '南行', '北行']
const form = ref<FormState>({
  fileName: '', route: 'K6', direction: '东行', laneNo: '',
  start: 'K6+000', end: 'K6+200', iri: '2.0', date: todayLocal(),
  instrument: '', operator: '检测员',
})
const fileInput = ref<HTMLInputElement | null>(null)
const pickedFileName = ref('')
const fileContent = ref<string | null>(null)
const submitting = ref(false)
const message = ref<{ kind: 'ok' | 'error'; text: string; gradeId?: number } | null>(null)

const files = ref<SourceFile[]>([])
const coverage = ref<Awaited<ReturnType<typeof getCoverage>> | null>(null)
const coverageLoading = ref(false)
const coverageError = ref('')
const selectedLane = ref('')

const searchKeyword = ref('')
const searchLane = ref('')
const searching = ref(false)
const segmentResults = ref<Array<Record<string, unknown>>>([])

const genericRows = ref<EntryRow[]>([])

const segmentTotal = computed(() =>
  files.value.reduce((sum, file) => sum + file.segments.length, 0),
)
const lanes = computed(() => {
  const set = new Set<string>()
  for (const file of files.value) set.add(file.lane_label)
  return [...set]
})
const coverageRangeText = computed(() => {
  if (!coverage.value || !coverage.value.pieces.length) return '—'
  const first = coverage.value.pieces[0]
  const last = coverage.value.pieces[coverage.value.pieces.length - 1]
  return `${first.start_station}~${last.end_station}`
})

function extraNames(file: SourceFile): string[] {
  return (file.known_file_names ?? [file.file_name]).filter((name) => name !== file.file_name)
}

function totalLength(file: SourceFile): number {
  return file.segments.reduce((sum, seg) => sum + seg.length_m, 0)
}

async function onPickFile(event: Event) {
  const input = event.target as HTMLInputElement
  const picked = input.files?.[0]
  if (!picked) return
  pickedFileName.value = picked.name
  fileContent.value = await picked.text()
  if (!form.value.fileName) form.value.fileName = picked.name
}

function resetForm() {
  form.value = {
    fileName: '', route: '', direction: '东行', laneNo: '',
    start: '', end: '', iri: '', date: todayLocal(), instrument: '', operator: '',
  }
  pickedFileName.value = ''
  fileContent.value = null
  if (fileInput.value) fileInput.value.value = ''
  message.value = null
}

async function loadFiles(preferLane?: string) {
  const result = await listInstrumentFiles()
  files.value = result.items
  if (!selectedLane.value && lanes.value.length) {
    selectedLane.value = preferLane || lanes.value[0]
    await loadCoverage()
  }
}

async function loadCoverage() {
  if (!selectedLane.value) {
    coverage.value = null
    return
  }
  coverageLoading.value = true
  coverageError.value = ''
  try {
    const result = await getCoverage(selectedLane.value)
    if ((result as { ok?: boolean }).ok === false) {
      coverage.value = null
      coverageError.value = result.message || '覆盖核对失败'
    } else {
      coverage.value = result
    }
  } catch (error) {
    coverage.value = null
    coverageError.value = error instanceof Error ? error.message : '覆盖核对失败'
  } finally {
    coverageLoading.value = false
  }
}

async function submitUpload() {
  submitting.value = true
  message.value = null
  try {
    const payload: Record<string, unknown> = {
      文件名: form.value.fileName || pickedFileName.value || undefined,
      路线编号: form.value.route || undefined,
      方向: form.value.direction,
      车道号: form.value.laneNo || undefined,
      起点桩号: form.value.start,
      终点桩号: form.value.end,
      IRI值: form.value.iri,
      测量日期: form.value.date || undefined,
      仪器编号: form.value.instrument || undefined,
      负责人: form.value.operator || undefined,
    }
    if (fileContent.value != null && pickedFileName.value) {
      payload.file_name = pickedFileName.value
      payload.content = fileContent.value
    }
    const result = await importInstrument(payload)
    if (!result.ok) {
      message.value = { kind: 'error', text: result.message }
      return
    }
    message.value = {
      kind: 'ok',
      text: result.message + (result.duplicate ? '（重复上传已去重）' : ''),
      gradeId: result.grade_id,
    }
    pickedFileName.value = ''
    fileContent.value = null
    if (fileInput.value) fileInput.value.value = ''
    await loadFiles(result.lane?.label)
    if (result.lane?.label) {
      selectedLane.value = result.lane.label
      await loadCoverage()
    }
    await loadGenericRows()
  } catch (error) {
    message.value = { kind: 'error', text: error instanceof Error ? error.message : '上传失败' }
  } finally {
    submitting.value = false
  }
}

async function searchSegments() {
  searching.value = true
  try {
    const result = await searchOriginalSegments({
      keyword: searchKeyword.value,
      lane: searchLane.value,
      round_id: route.query.round ? Number(route.query.round) : undefined,
    })
    segmentResults.value = result.items
  } catch (error) {
    message.value = { kind: 'error', text: error instanceof Error ? error.message : '检索失败' }
  } finally {
    searching.value = false
  }
}

async function loadGenericRows() {
  try {
    const page = await listEntries('roughness')
    genericRows.value = page.items
  } catch {
    genericRows.value = []
  }
}

onMounted(async () => {
  await Promise.all([loadFiles(), loadGenericRows()])
  const q = route.query.q
  if (typeof q === 'string' && q) {
    searchKeyword.value = q
    await searchSegments()
  }
})
</script>

<style scoped>
.flat-grid {
  display: grid;
  grid-template-columns: minmax(320px, 400px) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
  margin-bottom: 16px;
}
.card {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px 18px;
  margin-bottom: 16px;
}
.card h3 { margin: 0 0 6px; font-size: 16px; }
.card-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; }
.card-actions { display: flex; gap: 8px; align-items: center; }
.card-hint { color: var(--muted); font-size: 12px; line-height: 1.6; margin: 0 0 12px; }
.field { display: flex; flex-direction: column; gap: 4px; margin-bottom: 10px; font-size: 12px; color: var(--muted); }
.field input, .field select {
  font: inherit; color: #1f2937; border: 1px solid #9eafa4; border-radius: 6px; padding: 8px 10px; background: #fff;
}
.field-row { display: flex; gap: 10px; }
.field-row .field { flex: 1; }
.field.narrow { flex: 0 0 84px; }
.file-field input[type='file'] { padding: 6px; }
.picked { color: #175849; font-style: normal; font-size: 12px; }
.form-message { margin: 10px 0 0; padding: 8px 10px; border-radius: 6px; font-size: 13px; line-height: 1.6; }
.form-message.ok { background: #e7f3ec; color: #166534; }
.form-message.error { background: #fdecea; color: #b42318; }
.inline-link { color: var(--brand); margin-left: 8px; white-space: nowrap; }
.right-col { min-width: 0; }
.muted { color: var(--muted); font-size: 12px; }
.coverage-line { font-size: 13px; line-height: 1.8; margin: 0 0 10px; }
.overlap-box { border: 1px solid #e0b341; background: #fff8e6; border-radius: 8px; padding: 10px 12px; margin-bottom: 8px; }
.overlap-title { font-size: 13px; font-weight: 700; color: #8a5a00; margin-bottom: 6px; }
.reading-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; font-size: 12px; padding: 3px 0; }
.reading-name { color: #374151; max-width: 260px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.reading-iri { font-weight: 700; color: #b42318; }
.reading-range { color: var(--muted); }
.badge { display: inline-block; border-radius: 999px; padding: 1px 8px; font-size: 11px; margin-right: 6px; white-space: nowrap; }
.badge.basis { background: #e6ede7; color: #344e40; }
.badge.dup { background: #fdecea; color: #b42318; }
.alias { color: var(--muted); font-size: 11px; }
.seg-line { font-size: 12px; white-space: nowrap; }
.nowrap { white-space: nowrap; }
.wrap { min-width: 220px; }
.overlap-value { color: #b45309; }
.status-tag { border-radius: 999px; padding: 2px 10px; font-size: 12px; background: #e6ede7; color: #344e40; }
.status-tag[data-status='已确认'] { background: #dcfce7; color: #166534; }
.status-tag[data-status='待确认'] { background: #fef3c7; color: #92400e; }
.status-tag[data-status='已撤回'] { background: #fee2e2; color: #991b1b; }
.grow { flex: 1; min-width: 220px; }
@media (max-width: 1080px) {
  .flat-grid { grid-template-columns: 1fr; }
}
</style>
