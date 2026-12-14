export type VisualKind = 'mindmap' | 'diagram'
export type VisualShape = 'rectangle' | 'diamond' | 'ellipse' | 'parallelogram' | 'document' | 'database' | 'hexagon' | 'entity'
export type VisualNode = { id: string; text: string; x: number; y: number; shape?: VisualShape }
export type VisualEdge = { from: string; to: string }
export type VisualDocument = { kind: VisualKind; nodes: VisualNode[]; edges: VisualEdge[] }

const marker = '<!-- board-visual:v1 -->\n'

export function createVisualDocument(kind: VisualKind): VisualDocument {
  if (kind === 'mindmap') return {
    kind,
    nodes: [
      { id: 'root', text: '중심 주제', x: 70, y: 300 },
      { id: 'branch-1', text: '첫 번째 생각', x: 360, y: 130 },
      { id: 'branch-2', text: '두 번째 생각', x: 360, y: 300 },
      { id: 'branch-3', text: '세 번째 생각', x: 360, y: 470 },
    ],
    edges: ['branch-1', 'branch-2', 'branch-3'].map(to => ({ from: 'root', to })),
  }
  return {
    kind,
    nodes: [
      { id: 'root', text: '시작', x: 90, y: 300, shape: 'ellipse' },
      { id: 'step', text: '처리 단계', x: 430, y: 300, shape: 'rectangle' },
      { id: 'decision', text: '조건 확인', x: 770, y: 300, shape: 'diamond' },
    ],
    edges: [{ from: 'root', to: 'step' }, { from: 'step', to: 'decision' }],
  }
}

export function serializeVisualDocument(document: VisualDocument): string {
  return marker + JSON.stringify(document)
}

function normalizeShape(shape: VisualShape | undefined): VisualShape {
  switch (shape) {
    case 'diamond': case 'ellipse': case 'parallelogram': case 'document': case 'database': case 'hexagon': case 'entity':
      return shape
    default:
      return 'rectangle'
  }
}

export function parseVisualDocument(content: string): VisualDocument | null {
  if (!content.startsWith(marker)) return null
  try {
    const value: unknown = JSON.parse(content.slice(marker.length))
    if (!value || typeof value !== 'object') return null
    const doc = value as Partial<VisualDocument>
    if ((doc.kind !== 'mindmap' && doc.kind !== 'diagram') || !Array.isArray(doc.nodes) || !Array.isArray(doc.edges)) return null
    const nodes = doc.nodes.filter((node): node is VisualNode =>
      typeof node?.id === 'string' && typeof node.text === 'string' && Number.isFinite(node.x) && Number.isFinite(node.y),
    ).slice(0, 100).map(node => ({ ...node, shape: normalizeShape(node.shape) }))
    const ids = new Set(nodes.map(node => node.id))
    const edges = doc.edges.filter((edge): edge is VisualEdge =>
      typeof edge?.from === 'string' && typeof edge.to === 'string' && ids.has(edge.from) && ids.has(edge.to),
    ).slice(0, 150)
    return { kind: doc.kind, nodes, edges }
  } catch {
    return null
  }
}

export function isVisualDocument(content: string): boolean {
  return parseVisualDocument(content) !== null
}
