type Handler = () => void
const handlers = new Map<string, Handler>()

export function onEsc(key: string, fn: Handler) { handlers.set(key, fn) }
export function offEsc(key: string) { handlers.delete(key) }
export function fireEsc() {
  // LIFO: only triggers the last registered handler
  const keys = Array.from(handlers.keys())
  if (keys.length === 0) return false
  const last = keys[keys.length - 1]
  handlers.get(last)!()
  return true
}
