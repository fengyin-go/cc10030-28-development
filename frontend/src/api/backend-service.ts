import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  DispatchReceipt,
  DispatchSignoffView,
  EntryRow,
  OverviewResult,
  PageResult,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// ---- 调度指令交接回执 ----

export async function fetchSignoffView(noteId: number): Promise<{
  ok: boolean
  message: string
  view: DispatchSignoffView | null
}> {
  const response = await request(`/api/dispatch_note/${noteId}/signoff`)
  if (!response.ok) throw new Error('签收回查读取失败')
  return await response.json()
}

export async function saveSignoff(
  noteId: number,
  crewName: string,
  credential: string,
): Promise<ActionResult & { entry: DispatchReceipt | null }> {
  const response = await request(`/api/dispatch_note/${noteId}/signoff`, {
    method: 'POST',
    body: JSON.stringify({ crewName: crewName, credential }),
  })
  return await response.json()
}

export async function saveHandover(
  noteId: number,
  shiftId: number,
  successor: string,
): Promise<ActionResult & { entry: DispatchReceipt | null }> {
  const response = await request(`/api/dispatch_note/${noteId}/handover`, {
    method: 'POST',
    body: JSON.stringify({ shiftId, successor }),
  })
  return await response.json()
}

export async function confirmExecution(
  noteId: number,
  crewName: string,
  result: string,
  credential: string,
): Promise<ActionResult & { entry: DispatchReceipt | null }> {
  const response = await request(`/api/dispatch_note/${noteId}/confirm-execution`, {
    method: 'POST',
    body: JSON.stringify({ crewName: crewName, result, credential }),
  })
  return await response.json()
}

/** 生成前端幂等凭据：响应中断后用同一凭据重试，后端只落一份回执。 */
export function newClientCredential(prefix: string, noteId: number): string {
  const rand =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID().replace(/-/g, '').slice(0, 12)
      : Math.random().toString(16).slice(2, 14)
  return `${prefix}-${noteId}-${rand}`
}

export type { DispatchReceipt, EntryRow }
