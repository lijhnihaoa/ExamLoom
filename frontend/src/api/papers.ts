import { api } from './client'

export interface Paper {
  id: string
  filename: string
  file_type: string
  status: string
  progress: number
  stage_message?: string
  error_message?: string
  archived?: boolean
  created_at?: number
}

export interface UploadResult extends Paper {
  reused: boolean
}

export interface FormulaMeta {
  kind: 'ole' | 'omml' | 'drawing' | 'inline_img'
  mathml?: string | null
  // inline_img 按文档原始尺寸算出的显示高度（em）；后端 _formulas_meta 注入
  height_em?: number | null
}

export interface TableMeta {
  rows: number
  cols: number
  cells: string[][]
  cell_spans?: number[][]
}

export interface ImageMeta {
  width_px?: number
  height_px?: number
  display_width_pct?: number
  display_width_in?: number
}

export interface Block {
  id: string
  paper_id: string
  region: 'question' | 'answer' | 'pasted'
  type: 'structured' | 'image' | 'section_header' | 'choice' | 'fill' | 'essay' | 'unknown'
  original_number: number | null
  order_in_region: number
  content_text?: string | null
  image_path?: string | null
  image_meta?: ImageMeta[]
  confidence: number | null
  formulas_meta?: FormulaMeta[]
  tables_meta?: TableMeta[]
  answer_items?: { num: number; content_text: string }[]
  media_status?: 'pending' | 'partial' | 'ready' | 'failed'
  missing_media_count?: number
  media_error?: string | null
  source?: 'upload' | 'pasted'
}

export const papersApi = {
  list: (archived = false): Promise<Paper[]> =>
    api.get('/api/papers', { params: { archived } }).then(r => r.data),
  setArchived: (id: string, archived: boolean): Promise<Paper> =>
    api.patch(`/api/papers/${id}/archive`, { archived }).then(r => r.data),
  usage: (id: string): Promise<{ project_count: number }> =>
    api.get(`/api/papers/${id}/usage`).then(r => r.data),
  upload: (
    file: File,
    onProgress?: (loaded: number, total: number) => void,
  ): Promise<UploadResult> => {
    const fd = new FormData()
    fd.append('file', file)
    return api.post('/api/papers', fd, {
      // 文件可能很大,关掉默认 60s 超时
      timeout: 0,
      onUploadProgress: e => {
        if (onProgress && e.total) onProgress(e.loaded, e.total)
      },
    }).then(r => r.data)
  },
  blocks: (paperId: string, region?: 'question' | 'answer'): Promise<Block[]> =>
    api.get(`/api/papers/${paperId}/blocks`, { params: { region } }).then(r => r.data),
  remove: (id: string) => api.delete(`/api/papers/${id}`),
  removeBlock: (blockId: string) => api.delete(`/api/blocks/${blockId}`),
  retry: (id: string) => api.post(`/api/papers/${id}/retry`),
  imageUrl: (blockId: string): string => {
    const base = api.defaults.baseURL || ''
    return `${base}/api/blocks/${blockId}/image`
  },
  imageUrlAt: (blockId: string, idx: number): string => {
    const base = api.defaults.baseURL || ''
    return `${base}/api/blocks/${blockId}/images/${idx}`
  },
  formulaPreviewUrl: (blockId: string, idx: number): string => {
    const base = api.defaults.baseURL || ''
    return `${base}/api/blocks/${blockId}/formulas/${idx}/preview`
  },
}
