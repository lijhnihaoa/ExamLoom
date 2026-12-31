import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import CanvasArea from '../CanvasArea.vue'
import { useProjects } from '../../stores/projects'

describe('CanvasArea lookupAnswer', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('paired_block_id 非空的解答题不从 answerGroups 错贴同题号选择题答案', () => {
    const projects = useProjects()
    projects.currentId = 'proj1'
    projects.hideAnswers = false
    projects.answerGroups = [{
      block_id: 'ag1',
      paper_id: 'P1',
      answer_items: [{ num: 1, content_text: 'A' }],
      formulas_meta: [],
    }]
    projects.canvasRows = [
      {
        id: 'pb-essay',
        project_id: 'proj1',
        block_id: 'q-essay',
        slot: 'question',
        sort_order: 100,
        block: {
          id: 'q-essay',
          paper_id: 'P1',
          region: 'question',
          type: 'structured',
          original_number: 1,
          paired_block_id: 'ans-essay',
          content_text: '重新编号的解答题',
          image_path: null,
        },
      },
      {
        id: 'pb-choice',
        project_id: 'proj1',
        block_id: 'q-choice',
        slot: 'question',
        sort_order: 200,
        block: {
          id: 'q-choice',
          paper_id: 'P1',
          region: 'question',
          type: 'structured',
          original_number: 1,
          paired_block_id: null,
          content_text: '选择题题干',
          image_path: null,
        },
      },
    ]

    const wrapper = mount(CanvasArea, {
      global: {
        stubs: {
          CanvasHeader: true,
          VueDraggableNext: {
            props: ['list'],
            template: '<div><slot /></div>',
          },
          CanvasBlock: {
            props: ['row', 'answerItem'],
            template: '<div class="cb-stub" :data-id="row.block_id">{{ answerItem ? answerItem.content_text : "NONE" }}</div>',
          },
        },
      },
    })

    expect(wrapper.find('[data-id="q-essay"]').text()).toBe('NONE')
    expect(wrapper.find('[data-id="q-choice"]').text()).toBe('A')
  })
})
