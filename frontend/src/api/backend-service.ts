import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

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

// 跨模块协同接口

export interface EventImpactResult {
  灾害事件: string
  事件状态: string
  发生地点: string
  影响范围: string
  关联模块: Array<{
    module: string
    count: number
    entries: Array<{
      id: number
      模块: string
      标识: string
      状态: string
      待处理: boolean
      异常: boolean
    }>
  }>
  总关联记录数: number
}

export async function getEventImpact(eventId: number): Promise<EventImpactResult> {
  const response = await request(`/api/cross-module/event-impact/${eventId}`)
  if (!response.ok) throw new Error('灾害影响链查询失败')
  return await response.json()
}

export interface StockCheckResult {
  请求数量: number
  可用储量: number
  是否充足: boolean
  匹配站点: Array<{
    站点名称: string
    现存数量: number
  }>
  短缺数量: number
}

export async function checkStock(material: string, quantity: number): Promise<StockCheckResult> {
  const response = await request(`/api/cross-module/stock-check?material_name=${encodeURIComponent(material)}&quantity=${quantity}`)
  if (!response.ok) throw new Error('储量查询失败')
  return await response.json()
}

// 入站核定（社会捐赠实物接收）

export interface StationCapacity {
  station_id: number
  站点名称: string
  启用: boolean
  物资品类: string
  接收上限: number
  现存数量: number
  预留待收: number
  剩余接收能力: number
  品类匹配: boolean
}

export interface InboundCheck {
  id: number
  donation_id: number | null
  捐赠方: string
  品类: string
  单位: string
  捐赠总数: number
  拆箱同意: string
  拆箱经办: string
  拆箱时间: string
  撤回时间: string
  封锁站点: number[]
  status: string
  pending: boolean
  abnormal: boolean
  待分配数量: number
  已分配数量: number
  实收总量: number
  拒收总量: number
  已确认退回总量: number
  分配联: InboundSlip[]
  到站回执: InboundReceipt[]
  退回凭据: ReturnNote[]
}

export interface InboundSlip {
  id: number
  check_id: number
  station_id: number
  站点名称: string
  分配数量: number
  已收数量: number
  拒收数量: number
  待收数量: number
  status: string
  创建时间: string
  撤回时间?: string
}

export interface InboundReceipt {
  id: number
  slip_id: number
  回执编号: string
  实收数量: number
  拒收数量: number
  拒收原因: string
  退回凭据编号: string
  提交时间: string
}

export interface ReturnNote {
  id: number
  slip_id: number
  凭据编号: string
  拒收数量: number
  拒收原因: string
  status: string
  创建时间: string
  确认时间: string
}

async function inboundPost<T>(path: string, body?: unknown): Promise<ActionResult & { entry?: T }> {
  const response = await request(path, {
    method: 'POST',
    body: JSON.stringify(body ?? {}),
  })
  return await response.json()
}

export async function listStationCapacities(): Promise<StationCapacity[]> {
  const response = await request('/api/inbound/stations')
  if (!response.ok) throw new Error('站点接收能力读取失败')
  return (await response.json()).items
}

export async function listInboundChecks(): Promise<InboundCheck[]> {
  const response = await request('/api/inbound/checks')
  if (!response.ok) throw new Error('入站核定单读取失败')
  return (await response.json()).items
}

export async function getInboundCheck(id: number): Promise<InboundCheck> {
  const response = await request(`/api/inbound/checks/${id}`)
  if (!response.ok) throw new Error('入站核定单读取失败')
  return await response.json()
}

export async function createInboundCheck(values: {
  捐赠方: string
  品类: string
  单位: string
  捐赠总数: number
  donation_id?: number | null
}): Promise<ActionResult> {
  return inboundPost('/api/inbound/checks', values)
}

export async function approveAllocation(
  checkId: number,
  lines: { station_id: number; quantity: number }[],
): Promise<ActionResult> {
  return inboundPost(`/api/inbound/checks/${checkId}/allocation`, { lines })
}

export async function submitInboundReceipt(
  checkId: number,
  payload: { slip_id: number; receipt_no: string; received: number; rejected?: number; reason?: string },
): Promise<ActionResult> {
  return inboundPost(`/api/inbound/checks/${checkId}/receipts`, payload)
}

export async function confirmReturn(noteId: number): Promise<ActionResult> {
  return inboundPost(`/api/inbound/returns/${noteId}/confirm`)
}

export async function saveUnsealAgreement(checkId: number, handler: string): Promise<ActionResult> {
  return inboundPost(`/api/inbound/checks/${checkId}/unseal`, { handler })
}

export async function withdrawUnseal(checkId: number): Promise<ActionResult> {
  return inboundPost(`/api/inbound/checks/${checkId}/unseal/withdraw`)
}

export async function settleInboundCheck(checkId: number): Promise<ActionResult> {
  return inboundPost(`/api/inbound/checks/${checkId}/settle`)
}