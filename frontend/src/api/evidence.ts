/** 缺证办理接口封装。 */
import { request } from './client'

export type EvidenceRecord = {
  id: number
  status: string
  pending?: boolean
  abnormal?: boolean
  [field: string]: unknown
}

export type EvidenceReceipt = EvidenceRecord & {
  回执编号?: string
  整改单编号?: string
  整改事项?: string
  责任班组?: string
  原说明编号?: string
  原说明内容?: string
  原说明人?: string
  原审核人?: string
  要求到场范围?: string
  已核实范围?: string
  仍需到场范围?: string
  待补证范围?: string
  不合格范围?: string
  不合格记录?: string
  下一趟到场要求?: string
  到场补验记录?: string
  复验记录?: string
  补证材料?: string
  例外依据?: string
  下场记录?: EvidenceRecord[]
}

export type EvidenceResult = {
  ok: boolean
  message: string
  entry?: EvidenceRecord | null
  receipt?: EvidenceRecord | null
}

async function postValues(path: string, values: Record<string, unknown>): Promise<EvidenceResult> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return (await response.json()) as EvidenceResult
}

async function getJson<T>(path: string): Promise<T> {
  const response = await request(path)
  if (!response.ok) throw new Error(`接口返回 ${response.status}`)
  return (await response.json()) as T
}

export function loadSummary() {
  return getJson<Record<string, number>>('/api/evidence/summary')
}

export function listRequests(params: Record<string, string> = {}) {
  const query = new URLSearchParams(params).toString()
  return getJson<EvidenceRecord[]>(`/api/evidence/requests?${query}`)
}

export function listReceipts(params: Record<string, string> = {}) {
  const query = new URLSearchParams(params).toString()
  return getJson<EvidenceReceipt[]>(`/api/evidence/receipts?${query}`)
}

export function getReceipt(id: number) {
  return getJson<EvidenceReceipt & { 到场记录?: EvidenceRecord[]; 照片记录?: EvidenceRecord[] }>(
    `/api/evidence/receipts/${id}`,
  )
}

export function listPhotos(params: Record<string, string> = {}) {
  const query = new URLSearchParams(params).toString()
  return getJson<EvidenceRecord[]>(`/api/evidence/photos?${query}`)
}

export function listTodos(params: Record<string, string> = {}) {
  const query = new URLSearchParams(params).toString()
  return getJson<EvidenceRecord[]>(`/api/evidence/todos?${query}`)
}

export function listExceptions(params: Record<string, string> = {}) {
  const query = new URLSearchParams(params).toString()
  return getJson<EvidenceRecord[]>(`/api/evidence/exceptions?${query}`)
}

export function submitRequest(values: Record<string, unknown>) {
  return postValues('/api/evidence/requests', values)
}

export function reviewRequest(id: number, values: Record<string, unknown>) {
  return postValues(`/api/evidence/requests/${id}/review`, values)
}

export function submitVisit(receiptId: number, values: Record<string, unknown>) {
  return postValues(`/api/evidence/receipts/${receiptId}/visits`, values)
}

export function submitPhoto(receiptId: number, values: Record<string, unknown>) {
  return postValues(`/api/evidence/receipts/${receiptId}/photos`, values)
}

export function verifyPhoto(receiptId: number, photoId: number, values: Record<string, unknown>) {
  return postValues(`/api/evidence/receipts/${receiptId}/photos/${photoId}/verify`, values)
}

export function closeReceipt(receiptId: number, values: Record<string, unknown>) {
  return postValues(`/api/evidence/receipts/${receiptId}/close`, values)
}

export function grantException(values: Record<string, unknown>) {
  return postValues('/api/evidence/exceptions', values)
}
