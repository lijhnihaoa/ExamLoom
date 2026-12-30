import { api } from './client'

export interface Project {
  id: string
  name: string
  drag_with_answer: number
  answer_display_mode: 'per_question' | 'append_end' | 'hidden'
  paper_size: string
  margin_preset: string
  student_answer_lines: number
  archived: number
  created_at: number
  updated_at: number
}

export interface AnswerItem {
  num: number
  content_text: string
  formulas?: { mathml?: string | null }[]
}

export interface AnswerGroup {
  block_id: string
  paper_id: string
  answer_items: AnswerItem[]
  formulas_meta?: { kind: 'ole' | 'omml' | 'drawing' | 'inline_img'; mathml?: string | null; height_em?: number | null }[]
}

export interface ImageMeta {
  width_px?: number
  height_px?: number
  display_width_pct?: number
  display_width_in?: number
}

export interface ProjectBlockRow {
  id: string
  project_id: string
  block_id: string
  slot: 'question' | 'answer'
  sort_order: number
  block: {
    id: string
    paper_id: string
    paper_label?: string
    // 来源标签逗号分段 [年份, 地区, 学段, 轮次];缺失时前端回退 paper_label
    paper_source_parts?: string[]
    region: 'question' | 'answer'
    type: 'structured' | 'image'
    original_number: number | null
    paired_block_id: string | null
    content_text: string | null
    image_path: string | null
    image_meta?: ImageMeta[]
    formulas_meta?: { kind: 'ole' | 'omml' | 'drawing' | 'inline_img'; mathml?: string | null; height_em?: number | null }[]
    tables_meta?: { rows: number; cols: number; cells: string[][]; cell_spans?: number[][]; cell_rowspans?: number[][] }[]
    answer_items?: AnswerItem[]
  }
}

export interface ProjectBlocksResponse {
  items: ProjectBlockRow[]
  answer_groups: AnswerGroup[]
}

export const projectsApi = {
  list: (archived = false): Promise<Project[]> =>
    api.get('/api/projects', { params: { archived } }).then(r => r.data),
  get:  (id: string): Promise<Project> => api.get(`/api/projects/${id}`).then(r => r.data),
  create: (name: string): Promise<Project> =>
    api.post('/api/projects', { name }).then(r => r.data),
  patch: (id: string, body: Partial<Project>): Promise<Project> =>
    api.patch(`/api/projects/${id}`, body).then(r => r.data),
  setArchived: (id: string, archived: boolean): Promise<Project> =>
    api.patch(`/api/projects/${id}/archive`, { archived }).then(r => r.data),
  remove: (id: string) => api.delete(`/api/projects/${id}`),

  blocks: (id: string): Promise<ProjectBlocksResponse> =>
    api.get(`/api/projects/${id}/blocks`).then(r => r.data),
  addBlock: (id: string, blockId: string, withAnswer: boolean): Promise<ProjectBlockRow[]> =>
    api.post(`/api/projects/${id}/blocks`, {
      block_id: blockId, drag_with_answer: withAnswer,
    }).then(r => r.data),
  addBlocksBatch: (id: string, blockIds: string[], withAnswer: boolean): Promise<ProjectBlockRow[]> =>
    api.post(`/api/projects/${id}/blocks/batch`, {
      block_ids: blockIds, drag_with_answer: withAnswer,
    }).then(r => r.data),
  reorder: (id: string, order: string[]): Promise<{ ok: boolean }> =>
    api.patch(`/api/projects/${id}/blocks/order`, { order }).then(r => r.data),
  removeBlock: (id: string, pbId: string) =>
    api.delete(`/api/projects/${id}/blocks/${pbId}`),

  // 一键导出组卷：/export 是 POST，需 fetch→blob→<a download>（与 ExportDialog 同机制，
  // 不能用 <a href> 直链，GET 会 405）。归档视图用它一键导 PDF。
  async downloadExport(
    id: string,
    filename: string,
    format: 'pdf' | 'docx' = 'pdf',
    hideAnswers = false,
  ): Promise<void> {
    const base = api.defaults.baseURL || ''
    const params = new URLSearchParams({ format })
    if (hideAnswers) params.set('hide_answers', 'true')
    const url = `${base}/api/projects/${id}/export?${params}`
    const resp = await fetch(url, { method: 'POST' })
    if (!resp.ok) throw new Error(`${resp.status} ${await resp.text()}`)
    const blob = await resp.blob()
    const href = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = href
    a.download = `${filename}.${format}`
    a.click()
    setTimeout(() => URL.revokeObjectURL(href), 10_000)
  },
}
