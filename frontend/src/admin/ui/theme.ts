import { useEffect, useState } from 'react'

/** Apparence choisie par l'admin : clair, sombre, ou celle du système (auto). Gardée dans ce navigateur. */
export type Theme = 'clair' | 'sombre' | 'auto'

const CLE = 'dalila-admin-theme'
const sombreSysteme = () => matchMedia('(prefers-color-scheme: dark)')

export function themeEnregistre(): Theme {
  try {
    const t = localStorage.getItem(CLE)
    return t === 'clair' || t === 'sombre' ? t : 'auto'
  } catch { return 'auto' }      // stockage bloqué : on suit le système
}

/** Pose `data-theme` sur <html> ; un changement voulu par l'admin passe en fondu (sauf mouvement réduit). */
export function appliquerTheme(t: Theme, enFondu = false) {
  const racine = document.documentElement
  const resolu = t === 'auto' ? (sombreSysteme().matches ? 'sombre' : 'clair') : t
  if (enFondu && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    racine.classList.add('changement-theme')
    window.setTimeout(() => racine.classList.remove('changement-theme'), 320)
  }
  racine.dataset.theme = resolu
}

export function useTheme(): [Theme, (t: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(themeEnregistre)
  useEffect(() => {
    if (theme !== 'auto') return
    const m = sombreSysteme()
    const suivre = () => appliquerTheme('auto', true)
    m.addEventListener('change', suivre)
    return () => m.removeEventListener('change', suivre)
  }, [theme])
  const choisir = (t: Theme) => {
    try { t === 'auto' ? localStorage.removeItem(CLE) : localStorage.setItem(CLE, t) } catch { /* non gardé */ }
    appliquerTheme(t, true)
    setTheme(t)
  }
  return [theme, choisir]
}
