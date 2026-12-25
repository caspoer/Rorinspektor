// Angre/gjør om for skissen. Lagrer hele skisse-objekter; elementene deles mellom tilstander
// fordi modellen er immutable, så minnebruken vokser bare med endrede elementer.

export const HISTORY_LIMIT = 100

export function createHistory(present) {
  return { past: [], present, future: [] }
}

export function pushHistory(history, next, limit = HISTORY_LIMIT) {
  if (next === history.present) return history
  const past = [...history.past, history.present]
  if (past.length > limit) past.splice(0, past.length - limit)
  return { past, present: next, future: [] }
}

// Erstatter nåværende tilstand uten nytt angresteg (brukes under pågående dra-bevegelse).
export function replacePresent(history, next) {
  return next === history.present ? history : { ...history, present: next }
}

export function undo(history) {
  if (!history.past.length) return history
  const past = history.past.slice(0, -1)
  return { past, present: history.past[history.past.length - 1], future: [history.present, ...history.future] }
}

export function redo(history) {
  if (!history.future.length) return history
  const [present, ...future] = history.future
  return { past: [...history.past, history.present], present, future }
}

export const canUndo = history => history.past.length > 0
export const canRedo = history => history.future.length > 0
