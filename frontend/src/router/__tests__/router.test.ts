import { describe, expect, it } from 'vitest'
import { router } from '../index'

describe('router', () => {
  it('注册了 /、/archive、/help 三个路由', () => {
    const paths = router.getRoutes().map(r => r.path).sort()
    expect(paths).toEqual(['/', '/archive', '/help'])
  })
})
