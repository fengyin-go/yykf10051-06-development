/** 分段平整度导入与路况评级轮次的接口封装。 */
import { request } from './client'

export type CandidateReading = {
  file_id: number
  file_code: string
  file_name: string
  basis_no: number
  segment_uid: string
  seq: number
  start_station: string
  end_station: string
  start_m: number
  end_m: number
  length_m: number
  iri: number
}

export type LedgerPiece = {
  key: string
  seq: number
  start_m: number
  end_m: number
  start_station: string
  end_station: string
  range_text: string
  length_m: number
  overlap: boolean
  candidates: CandidateReading[]
  adopted?: CandidateReading
  alternatives?: CandidateReading[]
}

export type OverlapLedger = {
  key: string
  range_text: string
  start_m: number
  end_m: number
  length_m: number
  readings?: CandidateReading[]
  adopted_version?: CandidateReading
  other_versions?: CandidateReading[]
  note?: string
}

export type SourceFile = {
  id: number
  file_code: string
  file_name: string
  known_file_names?: string[]
  content_hash: string
  basis_no: number
  received_at?: string
  instrument_id?: string
  operator?: string
  measure_date?: string
  lane_key: string
  lane_label: string
  segments: Array<{
    seq: number
    segment_uid: string
    start_station: string
    end_station: string
    start_m: number
    end_m: number
    length_m: number
    iri: number
  }>
  import_count?: number
}

export type AdoptedSegment = {
  seq: number
  segment_uid: string
  file_id: number
  file_code: string
  file_name: string
  basis_no: number
  iri: number
  start_m: number
  end_m: number
  start_station: string
  end_station: string
  range_text: string
  length_m: number
  contains_overlap: boolean
  overlap_piece_keys: string[]
}

export type SignReceipt = {
  receipt_id: string
  round_id: number
  round_code: string
  grade_id: number
  grade_code: string
  lane_key: string
  lane_label: string
  signer: string
  signed_at: string
  status: string
  policy: string
  effective_length_m: number
  overlap_length_m: number
  weighted_iri: number
  suggested_grade: string
  adopted_grade: string
  adopted_segments: AdoptedSegment[]
  ledger_pieces: Array<{
    key: string
    range_text: string
    length_m: number
    iri: number
    source_file_code: string
    source_file_id: number
    source_segment_uid: string
    overlap: boolean
  }>
  overlap_ledger: OverlapLedger[]
  source_files: Array<{
    file_id: number
    file_code: string
    file_name: string
    known_file_names: string[]
    basis_no: number
    content_hash: string
    received_at: string
  }>
  remark: string
  reconstruction: string
}

export type RatingRound = {
  id: number
  round_code: string
  grade_id: number
  grade_code: string
  lane_key: string
  lane_label: string
  status: string
  signer: string
  signed_at?: string
  created_at: string
  updated_at: string
  sources: SourceFile[]
  ledger?: { pieces: LedgerPiece[]; effective_length_m: number; overlap_length_m: number; overlaps: OverlapLedger[] }
  receipt?: SignReceipt | null
  review?: { reason: string; signer: string; at: string } | null
  policy?: string
  decision?: Record<string, string> | null
  has_supplement?: boolean
  grade_status?: string
}

export type FlatnessResult = {
  ok: boolean
  message: string
  duplicate?: boolean
  already_signed?: boolean
  file?: SourceFile
  files_count_lane?: number
  grade_id?: number
  lane?: { key: string; label: string }
  round?: RatingRound
  ledger?: { pieces: LedgerPiece[]; effective_length_m: number; overlap_length_m: number; overlaps: OverlapLedger[] }
  receipt?: SignReceipt
  grade?: Record<string, unknown>
}

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  return (await response.json()) as T
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}`)
  return (await response.json()) as T
}

export function importInstrument(payload: Record<string, unknown>): Promise<FlatnessResult> {
  return postJson<FlatnessResult>('/api/roughness/import', payload)
}

export function supplementToGrade(gradeId: number, payload: Record<string, unknown>): Promise<FlatnessResult> {
  return postJson<FlatnessResult>(`/api/grade/${gradeId}/supplement`, payload)
}

export function signRound(
  gradeId: number,
  body: { signer: string; policy?: string; decision?: Record<string, string>; grade?: string; remark?: string },
): Promise<FlatnessResult> {
  return postJson<FlatnessResult>(`/api/grade/${gradeId}/sign`, body)
}

export function recheckRound(gradeId: number, body: { reason: string; signer: string }): Promise<FlatnessResult> {
  return postJson<FlatnessResult>(`/api/grade/${gradeId}/recheck`, body)
}

export function listInstrumentFiles(lane = '', keyword = ''): Promise<{ items: SourceFile[]; total: number }> {
  const query = new URLSearchParams()
  if (lane) query.set('lane', lane)
  if (keyword) query.set('keyword', keyword)
  const qs = query.toString()
  return getJson(`/api/roughness/files${qs ? `?${qs}` : ''}`)
}

export function searchOriginalSegments(params: {
  keyword?: string
  lane?: string
  round_id?: number
  file_id?: number
}): Promise<{ items: Array<Record<string, unknown> & { segment_uid: string; file_code: string; range_text?: string }>; total: number }> {
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '' && value !== null) query.set(key, String(value))
  }
  const qs = query.toString()
  return getJson(`/api/roughness/segments${qs ? `?${qs}` : ''}`)
}

export function getCoverage(lane: string): Promise<{
  ok?: boolean
  message?: string
  lane_label: string
  effective_length_m: number
  overlap_length_m: number
  files: Array<{ id: number; file_code: string; file_name: string; basis_no: number }>
  pieces: LedgerPiece[]
  overlaps: OverlapLedger[]
}> {
  return getJson(`/api/roughness/coverage?${new URLSearchParams({ lane })}`)
}

export function listRatingRounds(lane = '', status = ''): Promise<{ items: RatingRound[]; total: number }> {
  const query = new URLSearchParams()
  if (lane) query.set('lane', lane)
  if (status) query.set('status', status)
  const qs = query.toString()
  return getJson(`/api/grade/rounds${qs ? `?${qs}` : ''}`)
}

export function getReconciliation(gradeId: number): Promise<{
  ok: boolean
  message?: string
  grade: Record<string, unknown>
  round: RatingRound
  ledger: { pieces: LedgerPiece[]; effective_length_m: number; overlap_length_m: number; overlaps: OverlapLedger[] }
  receipt: SignReceipt | null
}> {
  return getJson(`/api/grade/${gradeId}/reconciliation`)
}
