import { ref } from 'vue'

const STORAGE_KEY = 'rdg-theme'

function resolveInitialTheme() {
  if (typeof window === 'undefined') return 'light'
  const saved = window.localStorage.getItem(STORAGE_KEY)
  if (saved === 'dark' || saved === 'light') return saved
  return 'light'
}

export const currentTheme = ref(resolveInitialTheme())

export function applyTheme(mode) {
  const next = mode === 'dark' ? 'dark' : 'light'
  currentTheme.value = next
  if (typeof document !== 'undefined') {
    document.documentElement.setAttribute('data-theme', next)
    document.documentElement.style.colorScheme = next
  }
  if (typeof window !== 'undefined') {
    window.localStorage.setItem(STORAGE_KEY, next)
  }
}

export function toggleTheme() {
  applyTheme(currentTheme.value === 'dark' ? 'light' : 'dark')
}

applyTheme(currentTheme.value)
