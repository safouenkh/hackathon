import {
  createContext, useCallback, useContext, useEffect, useId, useLayoutEffect, useRef, useState,
  type ButtonHTMLAttributes, type ReactNode,
} from 'react'
import { Icone } from './Icone'

/* ---------- Bouton capsule ---------- */
type Variante = 'primaire' | 'secondaire' | 'discret' | 'danger'
export function Bouton({ variante = 'secondaire', petit, icone, charge, children, className = '', ...reste }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variante?: Variante; petit?: boolean; icone?: string; charge?: boolean }) {
  return (
    <button {...reste} disabled={reste.disabled || charge} aria-busy={charge || undefined}
      className={`bouton ${variante} ${petit ? 'petit-b' : ''} ${!children ? 'icone' : ''} ${className}`}>
      {charge ? <span className="tourne" aria-hidden="true" /> : icone && <Icone nom={icone} taille={petit ? 18 : 20} />}
      {children}
    </button>
  )
}

/* ---------- Badge (état : toujours un libellé, jamais la couleur seule) ---------- */
export function Badge({ ton = 'neutre', icone, children, long }: { ton?: 'ok' | 'attention' | 'erreur' | 'info' | 'neutre'; icone?: string; children: ReactNode; long?: boolean }) {
  return <span className={`badge ${ton} ${long ? 'long' : ''}`}>{icone && <Icone nom={icone} taille={14} />}{children}</span>
}

/* ---------- Squelette ---------- */
export function Squelette({ h = 18, l = '100%', r }: { h?: number; l?: number | string; r?: number }) {
  return <div className="squelette" style={{ height: h, width: l, borderRadius: r }} aria-hidden="true" />
}

export function Chargement({ lignes = 4 }: { lignes?: number }) {
  return (
    <div role="status" aria-label="Chargement" style={{ display: 'grid', gap: 14 }}>
      {Array.from({ length: lignes }, (_, i) => <Squelette key={i} h={i === 0 ? 26 : 16} l={i === 0 ? '40%' : `${92 - i * 9}%`} />)}
    </div>
  )
}

export function Vide({ icone = 'info', titre, children }: { icone?: string; titre: string; children?: ReactNode }) {
  return <div className="vide"><Icone nom={icone} taille={32} /><p><strong>{titre}</strong></p>{children && <p className="petit">{children}</p>}</div>
}

/* ---------- Case à cocher (input natif masqué : accessibilité conservée) ---------- */
export function Case({ coche, surChange, children, aide, disabled }:
  { coche: boolean; surChange: (v: boolean) => void; children: ReactNode; aide?: ReactNode; disabled?: boolean }) {
  return (
    <label className="case">
      <input type="checkbox" checked={coche} disabled={disabled} onChange={(e) => surChange(e.target.checked)} />
      <span className="case-boite"><Icone nom="coche" taille={14} /></span>
      <span className="case-texte">{children}{aide && <small>{aide}</small>}</span>
    </label>
  )
}

/* ---------- Interrupteur ---------- */
export function Interrupteur({ actif, surChange, libelle, disabled }:
  { actif: boolean; surChange: (v: boolean) => void; libelle: string; disabled?: boolean }) {
  return <button type="button" role="switch" aria-checked={actif} aria-label={libelle} className="interrupteur"
    disabled={disabled} onClick={() => surChange(!actif)} />
}

/* ---------- Contrôle segmenté (radiogroup) ---------- */
export function Segmente<T extends string>({ valeur, options, surChange, libelle }:
  { valeur: T; options: { valeur: T; libelle: string; icone?: string }[]; surChange: (v: T) => void; libelle: string }) {
  const i = Math.max(0, options.findIndex((o) => o.valeur === valeur))
  const clavier = (e: React.KeyboardEvent) => {
    const d = e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 0
    if (d) { e.preventDefault(); surChange(options[(i + d + options.length) % options.length].valeur) }
  }
  return (
    <div className="segmente" role="radiogroup" aria-label={libelle} onKeyDown={clavier}>
      <span className="segmente-curseur" aria-hidden="true"
        style={{ width: `calc((100% - 8px) / ${options.length})`, transform: `translateX(${i * 100}%)` }} />
      {options.map((o) => (
        <button key={o.valeur} type="button" role="radio" aria-checked={o.valeur === valeur}
          tabIndex={o.valeur === valeur ? 0 : -1} onClick={() => surChange(o.valeur)}>
          {o.icone && <Icone nom={o.icone} taille={18} />}{o.libelle}
        </button>
      ))}
    </div>
  )
}

/* ---------- Sortie animée : garde l'élément le temps de son animation de sortie ---------- */
function useSortieAnimee(ouvert: boolean, duree = 200) {
  const [monte, setMonte] = useState(ouvert)
  const [sortie, setSortie] = useState(false)
  useEffect(() => {
    if (ouvert) { setMonte(true); setSortie(false); return }
    if (!monte) return
    setSortie(true)
    const reduit = matchMedia('(prefers-reduced-motion: reduce)').matches
    const t = setTimeout(() => { setMonte(false); setSortie(false) }, reduit ? 0 : duree)
    return () => clearTimeout(t)
  }, [ouvert]) // eslint-disable-line react-hooks/exhaustive-deps
  return { monte, sortie }
}

/* ---------- Liste déroulante (listbox WAI-ARIA, clavier complet) ---------- */
export interface Option { valeur: string; libelle: string; detail?: string }
export function Selecteur({ valeur, options, surChange, libelle, vide = 'Tous', largeur }:
  { valeur: string; options: Option[]; surChange: (v: string) => void; libelle: string; vide?: string; largeur?: number }) {
  const [ouvert, setOuvert] = useState(false)
  const [actif, setActif] = useState(0)
  const racine = useRef<HTMLDivElement>(null)
  const bouton = useRef<HTMLButtonElement>(null)
  const id = useId()
  const { monte, sortie } = useSortieAnimee(ouvert, 140)
  const choisie = options.find((o) => o.valeur === valeur)
  const recherche = useRef({ texte: '', t: 0 })

  useEffect(() => {
    if (!ouvert) return
    const dehors = (e: PointerEvent) => { if (!racine.current?.contains(e.target as Node)) setOuvert(false) }
    document.addEventListener('pointerdown', dehors)
    return () => document.removeEventListener('pointerdown', dehors)
  }, [ouvert])

  const ouvrir = () => { setActif(Math.max(0, options.findIndex((o) => o.valeur === valeur))); setOuvert(true) }
  const choisir = (i: number) => { surChange(options[i].valeur); setOuvert(false); bouton.current?.focus() }
  const clavier = (e: React.KeyboardEvent) => {
    if (!ouvert) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(e.key)) { e.preventDefault(); ouvrir() }
      return
    }
    const fin = options.length - 1
    if (e.key === 'Escape') { e.preventDefault(); setOuvert(false) }
    else if (e.key === 'ArrowDown') { e.preventDefault(); setActif((a) => Math.min(fin, a + 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActif((a) => Math.max(0, a - 1)) }
    else if (e.key === 'Home') { e.preventDefault(); setActif(0) }
    else if (e.key === 'End') { e.preventDefault(); setActif(fin) }
    else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); choisir(actif) }
    else if (e.key === 'Tab') setOuvert(false)
    else if (e.key.length === 1) {       // saisie rapide : aller à l'option qui commence par ces lettres
      const r = recherche.current
      r.texte = (Date.now() - r.t < 700 ? r.texte : '') + e.key.toLowerCase(); r.t = Date.now()
      const j = options.findIndex((o) => o.libelle.toLowerCase().startsWith(r.texte))
      if (j >= 0) setActif(j)
    }
  }
  useEffect(() => {
    if (ouvert) document.getElementById(`${id}-${actif}`)?.scrollIntoView({ block: 'nearest' })
  }, [actif, ouvert, id])

  return (
    <div className="selecteur" ref={racine} style={largeur ? { minWidth: `min(${largeur}px, 100%)` } : undefined}>
      <button ref={bouton} type="button" className="selecteur-bouton" aria-haspopup="listbox" aria-expanded={ouvert}
        aria-label={`${libelle} : ${choisie?.libelle ?? vide}`} aria-controls={`${id}-liste`}
        aria-activedescendant={ouvert ? `${id}-${actif}` : undefined}
        onClick={() => (ouvert ? setOuvert(false) : ouvrir())} onKeyDown={clavier} style={{ width: '100%' }}>
        <span className={`selecteur-valeur ${choisie ? '' : 'vide'}`}>{choisie?.libelle ?? vide}</span>
        <Icone nom="chevron" taille={18} />
      </button>
      {monte && (
        <ul className="surgissant" role="listbox" id={`${id}-liste`} aria-label={libelle} data-sortie={sortie || undefined}>
          {options.map((o, i) => (
            <li key={o.valeur} id={`${id}-${i}`} role="option" className="option" aria-selected={o.valeur === valeur}
              data-actif={i === actif} onPointerEnter={() => setActif(i)}
              onPointerDown={(e) => e.preventDefault()} onClick={() => choisir(i)}>
              <span>{o.libelle}{o.detail && <span className="petit"> · {o.detail}</span>}</span>
              <Icone nom="coche" taille={16} className="coche" />
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/* ---------- Menu (bouton + liste d'actions) ---------- */
export function Menu({ declencheur, children, libelle }: { declencheur: (p: { ouvert: boolean; basculer: () => void }) => ReactNode; children: (fermer: () => void) => ReactNode; libelle: string }) {
  const [ouvert, setOuvert] = useState(false)
  const racine = useRef<HTMLDivElement>(null)
  const { monte, sortie } = useSortieAnimee(ouvert, 140)
  useEffect(() => {
    if (!ouvert) return
    const dehors = (e: PointerEvent) => { if (!racine.current?.contains(e.target as Node)) setOuvert(false) }
    const echap = (e: KeyboardEvent) => { if (e.key === 'Escape') setOuvert(false) }
    document.addEventListener('pointerdown', dehors); document.addEventListener('keydown', echap)
    return () => { document.removeEventListener('pointerdown', dehors); document.removeEventListener('keydown', echap) }
  }, [ouvert])
  return (
    <div className="selecteur" ref={racine}>
      {declencheur({ ouvert, basculer: () => setOuvert((o) => !o) })}
      {monte && <div className="surgissant a-droite" role="menu" aria-label={libelle} data-sortie={sortie || undefined}>
        {children(() => setOuvert(false))}</div>}
    </div>
  )
}

/* ---------- Fenêtre : modale centrée ou panneau latéral (<dialog> natif : focus piégé, Échap) ---------- */
export function Fenetre({ ouvert, surFermer, titre, sousTitre, panneau, children, pied }:
  { ouvert: boolean; surFermer: () => void; titre: string; sousTitre?: ReactNode; panneau?: boolean; children: ReactNode; pied?: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  const { monte, sortie } = useSortieAnimee(ouvert, panneau ? 220 : 180)
  const idTitre = useId()
  useLayoutEffect(() => {
    const d = ref.current
    if (monte && d && !d.open) d.showModal()
    if (!monte && d?.open) d.close()
  }, [monte])
  if (!monte) return null
  return (
    <dialog ref={ref} className={`fenetre ${panneau ? 'panneau' : ''}`} aria-labelledby={idTitre} data-sortie={sortie || undefined}
      onCancel={(e) => { e.preventDefault(); surFermer() }}
      onPointerDown={(e) => { if (e.target === ref.current) surFermer() }}>
      <div className={panneau ? 'feuille' : 'modale'}>
        <div className="fenetre-tete">
          <div><h2 id={idTitre}>{titre}</h2>{sousTitre && <p className="sous-titre">{sousTitre}</p>}</div>
          <Bouton variante="discret" petit icone="fermer" aria-label="Fermer" onClick={surFermer} />
        </div>
        {children}
        {pied && <div className="fenetre-pied">{pied}</div>}
      </div>
    </dialog>
  )
}

/* ---------- Notifications (retour immédiat à chaque action) ---------- */
interface Toast { id: number; texte: string; erreur?: boolean; sortie?: boolean }
const ContexteToast = createContext<(texte: string, erreur?: boolean) => void>(() => {})
export const useToast = () => useContext(ContexteToast)

export function FournisseurToasts({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([])
  const suivant = useRef(1)
  const afficher = useCallback((texte: string, erreur = false) => {
    const id = suivant.current++
    setToasts((t) => [...t.slice(-2), { id, texte, erreur }])
    setTimeout(() => setToasts((t) => t.map((x) => (x.id === id ? { ...x, sortie: true } : x))), erreur ? 5200 : 3200)
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), erreur ? 5420 : 3420)
  }, [])
  // Couche supérieure (popover) : la notification reste visible au-dessus d'une fenêtre <dialog> ouverte.
  const zone = useRef<HTMLDivElement>(null)
  const nouveau = toasts.filter((t) => !t.sortie).at(-1)?.id
  useLayoutEffect(() => {
    const z = zone.current
    if (!z || typeof z.showPopover !== 'function') return
    if (z.matches(':popover-open')) z.hidePopover()
    if (toasts.length) z.showPopover()
  }, [nouveau, toasts.length === 0]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <ContexteToast.Provider value={afficher}>
      {children}
      <div ref={zone} popover="manual" className="toasts" role="status" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast ${t.erreur ? 'erreur' : ''}`} data-sortie={t.sortie || undefined}>
            <Icone nom={t.erreur ? 'alerte' : 'coche'} taille={18} />{t.texte}
          </div>
        ))}
      </div>
    </ContexteToast.Provider>
  )
}

/* ---------- Chargement d'une ressource ---------- */
export function useRessource<T>(charger: () => Promise<T>, deps: unknown[]) {
  const [etat, setEtat] = useState<{ donnees?: T; erreur?: unknown; charge: boolean }>({ charge: true })
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let vivant = true
    setEtat((e) => ({ ...e, charge: true }))
    charger().then((donnees) => vivant && setEtat({ donnees, charge: false }),
      (erreur) => vivant && setEtat({ erreur, charge: false }))
    return () => { vivant = false }
  }, [...deps, version]) // eslint-disable-line react-hooks/exhaustive-deps
  return { ...etat, recharger: () => setVersion((v) => v + 1) }
}

export const dateCourte = (s: string | null | undefined) =>
  s ? new Date(s).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' }) : '—'
export const dateHeure = (s: string | null | undefined) =>
  s ? new Date(s).toLocaleString('fr-FR', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—'
export const nombre = (n: number) => n.toLocaleString('fr-FR')
