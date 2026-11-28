/** 纯前端数据层的公共类型：与全栈版后端返回的结构保持一致，换回后端时页面不用改。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
  entry?: Record<string, unknown> | null
}

export type DispatchReceipt = {
  id: number
  回执编号: string
  指令编号: number
  status: string
  原签收船员: string
  当前办理船员: string
  替班船员: string
  关联排班: string | number
  签收凭据: string
  执行凭据: string
  签收时间: string
  交接时间: string
  执行确认时间: string
  办理结果: string
  指令快照: EntryRow
  备注说明: string
}

export type DispatchSignoffView = {
  note: EntryRow
  receipt: DispatchReceipt | null
  history: DispatchReceipt[]
  receipt_statuses: string[]
  current_handler: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
