// 返回 false 表示当前未消费 Esc，继续向更早注册的处理器传递；返回 true 或 void 视为已消费。
type Handler = () => boolean | void
const handlers = new Map<string, Handler>()

export function onEsc(key: string, fn: Handler) { handlers.set(key, fn) }
export function offEsc(key: string) { handlers.delete(key) }
export function fireEsc(): boolean {
  const keys = Array.from(handlers.keys())
  for (let i = keys.length - 1; i >= 0; i--) {
    const handled = handlers.get(keys[i])?.()
    if (handled !== false) return true
  }
  return false
}
