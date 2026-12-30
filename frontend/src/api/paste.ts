import { api } from './client'

export interface PasteDraft {
  draft_index: number
  type: 'choice' | 'fill' | 'essay' | 'unknown'
  content_text: string
  image_paths: string[]
  stripped_number: string | null
  formulas?: Record<string, unknown>[]
  tables?: Record<string, unknown>[]
}

export interface PreviewResult {
  preview_id: string
  blocks: PasteDraft[]
  multi_detected: boolean
  failed: boolean
  failure_reason: string | null
}

export interface ConfirmSelectedBlock {
  draft_index: number
  type: string
  content_text: string
  keep_image_indices: number[]
  force_unknown: boolean
}

export const pasteApi = {
  previewFromClipboard: (
    html: string | null,
    text: string | null,
    images: File[],
  ): Promise<PreviewResult> => {
    const fd = new FormData()
    fd.append('mode', 'paste')
    if (html) fd.append('html', html)
    if (text) fd.append('text', text)
    for (const img of images) fd.append('images', img)
    return api.post('/api/papers/scratchpad/paste/preview', fd).then(r => r.data)
  },

  previewFromDocx: (file: File): Promise<PreviewResult> => {
    const fd = new FormData()
    fd.append('mode', 'docx_upload')
    fd.append('file', file)
    return api.post('/api/papers/scratchpad/paste/preview', fd).then(r => r.data)
  },

  confirm: (
    previewId: string,
    drafts: PasteDraft[],
    selected: ConfirmSelectedBlock[],
  ): Promise<{ created_block_ids: string[] }> =>
    api.post('/api/papers/scratchpad/paste/confirm', {
      preview_id: previewId,
      drafts,
      selected_blocks: selected,
    }).then(r => r.data),

  cancelPreview: (previewId: string): Promise<void> =>
    api.delete(`/api/papers/scratchpad/paste/preview/${previewId}`).then(() => undefined),

  tmpImageUrl: (relPath: string): string => {
    const base = api.defaults.baseURL || ''
    const encoded = relPath
      .replace(/\\/g, '/')
      .split('/')
      .map(seg => encodeURIComponent(seg))
      .join('/')
    return `${base}/media/${encoded}`
  },
}
