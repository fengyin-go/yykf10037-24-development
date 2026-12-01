/** 社会捐赠批量召回接口封装：分拨多选、召回交割单、逐车核实、签收相遇、再分配份额。 */
import { request } from './client'

export interface RecallAllocation {
  id: number
  donation_id: number
  分拨编号: string
  车辆: string
  物资名称: string
  分拨数量: number
  单位: string
  交接地点: string
  接收单位: string
  签收状态: string
  回执状态: string
  可召回: boolean
  active_recall_id: number | null
  已收回数量: number
  有效签收: boolean
  交割单编号: string | null
  交割单状态: string | null
  备注说明: string | null
}

export interface RecallLine {
  分拨id: number
  分拨编号: string
  车辆: string
  分拨数量: number
  初始结论: string
  办理结果: string
  核实方: string | null
  核实数量: number | null
  收回数量: number
  签收凭据: string | null
  是否可召回: boolean | null
  已办结: boolean
  备注: string | null
}

export interface RecallOrder {
  id: number
  donation_id: number
  交割单编号: string
  批次说明: string
  状态: string
  创建时间: string
  更新时间: string
  中断原因: string | null
  分拨结果: RecallLine[]
  备注说明: string | null
}

export interface RecallEvent {
  id: number
  时间: string
  类型: string
  交割单id: number | null
  分拨id: number | null
  动作: string
  数量: number
  说明: string
}

export interface AvailableShare {
  donation_id: number | null
  确实收回数量: number
  已再分配数量: number
  可用份额: number
}

export interface RecallResult<T> {
  ok: boolean
  message: string
  order?: T | null
  entry?: Record<string, unknown> | null
}

const BASE = '/api/donation-recall'

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(`${BASE}${path}`, init)
  if (!response.ok) throw new Error('召回接口请求失败')
  return (await response.json()) as T
}

function post(path: string, body: unknown) {
  return call<RecallResult<RecallOrder>>(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export async function fetchAllocations(donationId?: number): Promise<RecallAllocation[]> {
  const query = donationId ? `?donation_id=${donationId}` : ''
  const data = await call<{ items: RecallAllocation[] }>(`/allocations${query}`)
  return data.items
}

export async function fetchOrders(): Promise<RecallOrder[]> {
  const data = await call<{ items: RecallOrder[] }>('/orders')
  return data.items
}

export async function fetchOrderDetail(orderId: number): Promise<{ order: RecallOrder; events: RecallEvent[] }> {
  return call<{ order: RecallOrder; events: RecallEvent[] }>(`/orders/${orderId}`)
}

export function createRecallOrder(allocationIds: number[], batchNote?: string, remark?: string) {
  return post('/orders', { allocation_ids: allocationIds, batch_note: batchNote, remark })
}

export function verifyLine(
  orderId: number,
  payload: {
    allocation_id: number
    can_recall: boolean
    verified_qty: number
    verifier: string
    receipt_no?: string
    note?: string
  },
) {
  return post(`/orders/${orderId}/verify`, payload)
}

export function suspendOrder(orderId: number, reason?: string) {
  return post(`/orders/${orderId}/suspend`, { reason })
}

export function resumeOrder(orderId: number) {
  return post(`/orders/${orderId}/resume`, {})
}

export async function registerSignoff(allocationId: number, receiptNo: string, note?: string) {
  return call<RecallResult<RecallOrder>>('/signoff', {
    method: 'POST',
    body: JSON.stringify({ allocation_id: allocationId, receipt_no: receiptNo, note }),
  })
}

export async function fetchAllocationEvents(allocationId: number): Promise<RecallEvent[]> {
  const data = await call<{ items: RecallEvent[] }>(`/allocations/${allocationId}/events`)
  return data.items
}

export async function fetchAvailableShare(donationId?: number): Promise<AvailableShare> {
  const query = donationId ? `?donation_id=${donationId}` : ''
  return call<AvailableShare>(`/available-share${query}`)
}

export async function createReallocation(payload: {
  donation_id?: number
  allocation_ids: number[]
  物资名称?: string
  quantity: number
  目标地点: string
  接收单位?: string
}): Promise<RecallResult<Record<string, unknown>>> {
  return call<RecallResult<Record<string, unknown>>>('/reallocations', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}
