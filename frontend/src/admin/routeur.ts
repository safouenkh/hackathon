import { useEffect, useState } from 'react'

/** Routage minimal par l'historique du navigateur (aucune dépendance) : /admin, /admin/documents, … */
const BASE = '/admin'

export function naviguer(chemin: string, params?: Record<string, string>) {
  const q = params ? '?' + new URLSearchParams(params).toString() : ''
  const cible = BASE + (chemin === '/' ? '' : chemin) + q
  if (cible !== location.pathname + location.search) {
    history.pushState(null, '', cible)
    window.dispatchEvent(new PopStateEvent('popstate'))
  }
  window.scrollTo({ top: 0 })
}

export function useChemin(): { chemin: string; params: URLSearchParams } {
  const lire = () => ({
    chemin: location.pathname.replace(/^\/admin/, '') || '/',
    params: new URLSearchParams(location.search),
  })
  const [etat, setEtat] = useState(lire)
  useEffect(() => {
    const surRetour = () => setEtat(lire())
    window.addEventListener('popstate', surRetour)
    return () => window.removeEventListener('popstate', surRetour)
  }, [])
  return etat
}

export function lien(chemin: string) {
  return BASE + (chemin === '/' ? '' : chemin)
}
