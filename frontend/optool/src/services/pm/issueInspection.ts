import {
  changeInspection, getInspectionTasks, registerInspection, searchInspectionAssets,
  type InspectionTask,
} from '../inspection'

type AssetRef = { id: string }

export function sameAssetIds(left: AssetRef[], right: AssetRef[]) {
  const ids = new Set(left.map(a => a.id))
  return left.length === right.length && right.every(a => ids.has(a.id))
}

export async function inspectionTargets(assetIds: string[]) {
  if (!assetIds.length) return { asset_ids: [], common: true }
  const available = new Set((await searchInspectionAssets('', assetIds)).map(a => a.id))
  if (assetIds.some(id => !available.has(id))) {
    throw new Error('선택한 자산 중 삭제된 항목이 있습니다. 자산을 다시 선택해 주세요.')
  }
  return { asset_ids: assetIds, common: false }
}

export async function saveIssueInspection(
  payload: Parameters<typeof registerInspection>[0],
  existing?: InspectionTask,
) {
  const { issue_id, month, asset_ids, common } = payload
  try {
    if (existing) {
      await changeInspection(existing, { action: 'targets', asset_ids, common })
    } else {
      await registerInspection(payload)
    }
  } catch (error) {
    // 응답만 유실된 경우 같은 이슈·월·대상이 이미 저장되었는지 확인한다.
    const saved = await getInspectionTasks(month, { include_overdue: false, issue_id }).catch(() => null)
    const linked = saved?.items.some(t => t.issueId === issue_id && t.month === month
      && t.state === 'ACTIVE' && t.common === common
      && sameAssetIds(t.assets, asset_ids.map(id => ({ id }))))
    if (!linked) throw error
  }
}
