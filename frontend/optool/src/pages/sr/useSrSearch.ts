import { ref, computed } from 'vue'
import { REQUEST_TYPE_LABEL, SR_PRIORITY_LABEL } from 'src/services/sr'

// ── 타입 ─────────────────────────────────────────────────────────────────────

export type SRFilterOptions = {
  requesterNames: string[]
  requesterDepartments: string[]
  relatedSystems: string[]
}

export type SrFilterState = {
  requestType:         string[]
  requesterDepartment: string[]
  requesterName:       string[]
  relatedSystem:       string[]
  assigneeId:          string[]
  priority:            string[]
  deployment:          string
  isUrgent:            boolean
  isDelayed:           boolean
  myAssigned:          boolean
  createdFrom:         string
  createdTo:           string
  dueDateFrom:         string
  dueDateTo:           string
  plannedDueDateFrom:  string
  plannedDueDateTo:    string
}

export type SrFilterPreset = {
  name:   string
  tab:    string[]
  filter: SrFilterState
}

export type SrActiveChip = {
  key:   string
  label: string
  value: string
}

// ── 상수 ─────────────────────────────────────────────────────────────────────

const PRESET_KEY = 'sr-manage-presets'

export const SR_STATUS_TAB_OPTIONS = [
  { value: 'all',          label: '전체',         color: 'grey-7'   },
  { value: 'SUBMITTED',    label: '접수',          color: 'blue-5'   },
  { value: 'REVIEWING',    label: '검토 중',       color: 'orange-5' },
  { value: 'PENDING_INFO', label: '추가 확인',     color: 'amber-7'  },
  { value: 'APPROVED',     label: '승인',          color: 'teal-5'   },
  { value: 'ASSIGNED',     label: '담당자 배정',   color: 'cyan-7'   },
  { value: 'IN_PROGRESS',  label: '처리 중',       color: 'blue-8'   },
  { value: 'COMPLETED',    label: '처리 완료',     color: 'green-6'  },
  { value: 'CONFIRMING',   label: '요청자 확인',   color: 'purple-5' },
  { value: 'CLOSED',       label: '최종 완료',     color: 'green-9'  },
  { value: 'ON_HOLD',      label: '보류',          color: 'brown-5'  },
  { value: 'REJECTED',     label: '반려',          color: 'red-6'    },
  { value: 'CANCELLED',    label: '취소',          color: 'grey-6'   },
]

export const SR_SORT_OPTIONS = [
  { label: '최신 접수순',   sortBy: 'created_at',       descending: true  },
  { label: '오래된 접수순', sortBy: 'created_at',       descending: false },
  { label: '마감 임박순',   sortBy: 'desired_due_date', descending: false },
  { label: '우선순위순',    sortBy: 'priority',         descending: true  },
  { label: '최근 수정순',   sortBy: 'updated_at',       descending: true  },
]

// ── 헬퍼 ─────────────────────────────────────────────────────────────────────

export function defaultSrFilter(): SrFilterState {
  return {
    requestType: [], requesterDepartment: [], requesterName: [],
    relatedSystem: [], assigneeId: [], priority: [], deployment: '',
    isUrgent: false, isDelayed: false, myAssigned: false,
    createdFrom: '', createdTo: '',
    dueDateFrom: '', dueDateTo: '',
    plannedDueDateFrom: '', plannedDueDateTo: '',
  }
}

// 이전에 저장된 단일 값 프리셋도 배열 형태로 복원한다.
export function normalizeSrFilter(input: Partial<SrFilterState>): SrFilterState {
  const result = { ...defaultSrFilter(), ...input }
  for (const key of multiKeys) {
    const value: unknown = result[key]
    result[key] = Array.isArray(value) ? value.filter((v): v is string => typeof v === 'string' && !!v) : typeof value === 'string' && value ? [value] : []
  }
  return result
}

const multiKeys = ['requestType', 'requesterDepartment', 'requesterName', 'relatedSystem', 'assigneeId', 'priority'] as const

/**
 * activeTab 배열 규칙:
 *   [] → 전체 (필터 없음)
 *   ['SUBMITTED','REVIEWING'] → 해당 상태들만 포함
 *   ['!COMPLETED'] → 해당 상태 제외
 *   includes와 excludes 동시 존재 시 includes 우선
 */
export function buildSrApiParams(
  filter: SrFilterState,
  tab: string[],
  extra: Record<string, string | number | boolean> = {},
): Record<string, string | number | boolean> {
  const p: Record<string, string | number | boolean> = { ...extra }

  if (tab.length) {
    const includes = tab.filter(s => s !== 'all' && !s.startsWith('!'))
    const excludes = tab.filter(s => s.startsWith('!')).map(s => s.slice(1))
    if (includes.length)      p.status = includes.join(',')
    else if (excludes.length) p.status = excludes.map(s => `!${s}`).join(',')
  }

  const add = (key: string, values: string[]) => {
    if (values.length === 1) p[key] = values[0]!
    else if (values.length > 1) p[`${key}_in`] = JSON.stringify(values)
  }
  add('request_type', filter.requestType)
  add('requester_department', filter.requesterDepartment)
  add('requester_name', filter.requesterName)
  add('related_system', filter.relatedSystem)
  add('assignee_id', filter.assigneeId)
  add('priority', filter.priority)
  if (filter.deployment)              p.deployment           = filter.deployment
  if (filter.isUrgent)                p.is_urgent            = true
  if (filter.isDelayed)               p.is_delayed           = true
  if (filter.myAssigned)              p.my_assigned          = true
  if (filter.createdFrom)             p.created_from         = filter.createdFrom
  if (filter.createdTo)               p.created_to           = filter.createdTo
  if (filter.dueDateFrom)             p.desired_due_from     = filter.dueDateFrom
  if (filter.dueDateTo)               p.desired_due_to       = filter.dueDateTo
  if (filter.plannedDueDateFrom)      p.planned_due_from     = filter.plannedDueDateFrom
  if (filter.plannedDueDateTo)        p.planned_due_to       = filter.plannedDueDateTo
  return p
}

// ── 컴포저블 ─────────────────────────────────────────────────────────────────

export function useSrSearch() {
  const filter    = ref<SrFilterState>(defaultSrFilter())
  const search    = ref('')
  const activeTab = ref<string[]>([])   // [] = 전체
  const presets   = ref<SrFilterPreset[]>(
    JSON.parse(localStorage.getItem(PRESET_KEY) ?? '[]') as SrFilterPreset[],
  )

  // 적용된 필터 칩 목록 (search·tab 제외, 고급 필터만)
  const activeChips = computed<SrActiveChip[]>(() => {
    const chips: SrActiveChip[] = []
    const f = filter.value
    const rtLabel = (v: string) => (REQUEST_TYPE_LABEL as Record<string, string>)[v] ?? v
    const prLabel = (v: string) => (SR_PRIORITY_LABEL  as Record<string, string>)[v] ?? v

    if (f.requesterDepartment.length) chips.push({ key: 'requesterDepartment', label: '요청 부서', value: f.requesterDepartment.join(', ') })
    if (f.requesterName.length)       chips.push({ key: 'requesterName', label: '요청자', value: f.requesterName.join(', ') })
    if (f.requestType.length)         chips.push({ key: 'requestType', label: '유형', value: f.requestType.map(rtLabel).join(', ') })
    if (f.relatedSystem.length)       chips.push({ key: 'relatedSystem', label: '관련 시스템', value: f.relatedSystem.join(', ') })
    if (f.assigneeId.length)          chips.push({ key: 'assigneeId', label: '담당자', value: f.assigneeId.join(', ') })
    if (f.priority.length)            chips.push({ key: 'priority', label: '중요도', value: f.priority.map(prLabel).join(', ') })
    if (f.deployment)                 chips.push({ key: 'deployment', label: '배포', value: f.deployment })
    if (f.isUrgent)                                 chips.push({ key: 'isUrgent',             label: '긴급',        value: 'ON' })
    if (f.isDelayed)                                chips.push({ key: 'isDelayed',            label: '지연',        value: 'ON' })
    if (f.myAssigned)                               chips.push({ key: 'myAssigned',           label: '내 담당',     value: 'ON' })
    if (f.createdFrom || f.createdTo)               chips.push({ key: 'created',              label: '접수일',      value: `${f.createdFrom || '-'} ~ ${f.createdTo || '-'}` })
    if (f.dueDateFrom || f.dueDateTo)               chips.push({ key: 'dueDate',              label: '희망완료일',  value: `${f.dueDateFrom || '-'} ~ ${f.dueDateTo || '-'}` })
    if (f.plannedDueDateFrom || f.plannedDueDateTo) chips.push({ key: 'plannedDate',          label: '완료목표일',  value: `${f.plannedDueDateFrom || '-'} ~ ${f.plannedDueDateTo || '-'}` })
    return chips
  })

  const activeFilterCount = computed(() => activeChips.value.length)

  function clearChip(key: string) {
    const f = filter.value
    switch (key) {
      case 'requesterDepartment': f.requesterDepartment = [];              break
      case 'requesterName':       f.requesterName       = [];              break
      case 'requestType':         f.requestType         = [];            break
      case 'relatedSystem':       f.relatedSystem       = [];              break
      case 'assigneeId':          f.assigneeId          = [];            break
      case 'priority':            f.priority            = [];            break
      case 'deployment':          f.deployment          = '';            break
      case 'isUrgent':            f.isUrgent            = false;           break
      case 'isDelayed':           f.isDelayed           = false;           break
      case 'myAssigned':          f.myAssigned          = false;           break
      case 'created':             f.createdFrom = ''; f.createdTo = '';    break
      case 'dueDate':             f.dueDateFrom = ''; f.dueDateTo = '';    break
      case 'plannedDate':         f.plannedDueDateFrom = ''; f.plannedDueDateTo = ''; break
    }
  }

  function reset() {
    filter.value    = defaultSrFilter()
    search.value    = ''
    activeTab.value = []
  }

  function readUrl(query: Record<string, string | (string | null)[]>) {
    const s = (k: string): string | undefined => {
      const v = query[k]
      return v ? String(v) : undefined
    }
    const st = s('tab')
    if (st) {
      // backwards compat: tab=delayed → isDelayed toggle
      if (st === 'delayed') {
        filter.value.isDelayed = true
        activeTab.value = []
      } else {
        activeTab.value = st.split(',').filter(value => !!value && value !== 'all')
      }
    }
    const f = filter.value
    const readMany = (key: string): string[] => {
      const many = s(`${key}_many`)
      if (many) {
        try {
          const parsed: unknown = JSON.parse(many)
          if (Array.isArray(parsed)) return parsed.filter((v): v is string => typeof v === 'string' && !!v)
        } catch { /* Ignore malformed saved URLs. */ }
      }
      const single = s(key)
      return single ? [single] : []
    }
    f.requesterDepartment = readMany('dept')
    f.requesterName = readMany('name')
    f.requestType = readMany('type')
    f.relatedSystem = readMany('sys')
    f.assigneeId = readMany('assignee')
    f.priority = readMany('priority')
    f.deployment = s('deployment') ?? ''
    if (s('urgent'))   f.isUrgent            = s('urgent') === '1'
    if (s('delayed'))  f.isDelayed           = s('delayed') === '1'
    if (s('mine'))     f.myAssigned          = s('mine') === '1'
    if (s('cfrom'))    f.createdFrom         = s('cfrom')!
    if (s('cto'))      f.createdTo           = s('cto')!
    if (s('dfrom'))    f.dueDateFrom         = s('dfrom')!
    if (s('dto'))      f.dueDateTo           = s('dto')!
    if (s('pfrom'))    f.plannedDueDateFrom  = s('pfrom')!
    if (s('pto'))      f.plannedDueDateTo    = s('pto')!
    if (s('q'))        search.value          = s('q')!
  }

  function toUrlQuery(
    page: number,
    rowsPerPage: number,
    sortBy: string,
    descending: boolean,
  ): Record<string, string> {
    const q: Record<string, string> = {}
    const f = filter.value
    if (activeTab.value.length)      q.tab      = activeTab.value.join(',')
    const addMany = (key: string, values: string[]) => {
      if (values.length === 1) q[key] = values[0]!
      else if (values.length > 1) q[`${key}_many`] = JSON.stringify(values)
    }
    addMany('dept', f.requesterDepartment)
    addMany('name', f.requesterName)
    addMany('type', f.requestType)
    addMany('sys', f.relatedSystem)
    addMany('assignee', f.assigneeId)
    addMany('priority', f.priority)
    if (f.deployment)                q.deployment = f.deployment
    if (f.isUrgent)                  q.urgent   = '1'
    if (f.isDelayed)                 q.delayed  = '1'
    if (f.myAssigned)                q.mine     = '1'
    if (f.createdFrom)               q.cfrom    = f.createdFrom
    if (f.createdTo)                 q.cto      = f.createdTo
    if (f.dueDateFrom)               q.dfrom    = f.dueDateFrom
    if (f.dueDateTo)                 q.dto      = f.dueDateTo
    if (f.plannedDueDateFrom)        q.pfrom    = f.plannedDueDateFrom
    if (f.plannedDueDateTo)          q.pto      = f.plannedDueDateTo
    if (search.value)                q.q        = search.value
    if (page > 1)                    q.page     = String(page)
    if (rowsPerPage !== 20)          q.rows     = String(rowsPerPage)
    if (sortBy !== 'created_at')     q.sort     = sortBy
    if (!descending)                 q.asc      = '1'
    return q
  }

  function savePreset(name: string) {
    const list = [...presets.value, { name, tab: [...activeTab.value], filter: { ...filter.value } }]
    presets.value = list
    localStorage.setItem(PRESET_KEY, JSON.stringify(list))
  }

  function loadPreset(p: SrFilterPreset) {
    activeTab.value = (p.tab ?? []).filter(value => value !== 'all')
    filter.value    = normalizeSrFilter(p.filter)
  }

  function removePreset(i: number) {
    const list = presets.value.filter((_, idx) => idx !== i)
    presets.value = list
    localStorage.setItem(PRESET_KEY, JSON.stringify(list))
  }

  return {
    filter, search, activeTab, presets,
    activeChips, activeFilterCount,
    clearChip, reset, readUrl, toUrlQuery,
    savePreset, loadPreset, removePreset,
  }
}
