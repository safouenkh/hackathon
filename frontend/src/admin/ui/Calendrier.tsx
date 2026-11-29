import { useEffect, useRef, useState } from 'react'
import { Icone } from './Icone'

/* Calendrier de période : raccourcis, puis un clic pour le début et un clic pour la fin. Les jours sont des chaînes
   « AAAA-MM-JJ » (jours civils, sans fuseau). Clavier : flèches (jour, semaine), Entrée, Échap. Jours à venir fermés. */

export const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
export const lireJour = (s: string) => { const [a, m, j] = s.split('-').map(Number); return new Date(a, m - 1, j) }
export const decaler = (s: string, jours: number) => { const d = lireJour(s); d.setDate(d.getDate() + jours); return iso(d) }

const court = (s: string) => lireJour(s).toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' })

export function raccourcis(auj: string) {
  const d = lireJour(auj)
  return [
    { nom: "Aujourd'hui", du: auj, au: auj },
    { nom: '7 derniers jours', du: decaler(auj, -6), au: auj },
    { nom: '30 derniers jours', du: decaler(auj, -29), au: auj },
    { nom: 'Ce mois-ci', du: iso(new Date(d.getFullYear(), d.getMonth(), 1)), au: auj },
    { nom: 'Mois dernier', du: iso(new Date(d.getFullYear(), d.getMonth() - 1, 1)), au: iso(new Date(d.getFullYear(), d.getMonth(), 0)) },
  ]
}

export function Calendrier({ du, au, surChange }: { du: string; au: string; surChange: (du: string, au: string) => void }) {
  const auj = iso(new Date())
  const [ouvert, setOuvert] = useState(false)
  const [mois, setMois] = useState(() => lireJour(au))
  const [debut, setDebut] = useState<string | null>(null)          // premier clic, en attente de la fin
  const [survol, setSurvol] = useState<string | null>(null)
  const [focus, setFocus] = useState(au)
  const racine = useRef<HTMLDivElement>(null)
  const bouton = useRef<HTMLButtonElement>(null)
  const deplace = useRef(false)

  useEffect(() => {
    if (!ouvert) return
    const dehors = (e: PointerEvent) => { if (!racine.current?.contains(e.target as Node)) setOuvert(false) }
    document.addEventListener('pointerdown', dehors)
    return () => document.removeEventListener('pointerdown', dehors)
  }, [ouvert])
  useEffect(() => {
    if (ouvert && deplace.current) { racine.current?.querySelector<HTMLButtonElement>(`[data-jour="${focus}"]`)?.focus(); deplace.current = false }
  }, [focus, mois, ouvert])

  const ouvrir = () => { setMois(lireJour(au)); setFocus(au); setDebut(null); setSurvol(null); setOuvert(true); deplace.current = true }
  const fermer = () => { setOuvert(false); bouton.current?.focus() }
  const choisir = (j: string) => {
    if (!debut) { setDebut(j); setSurvol(j); return }
    surChange(j < debut ? j : debut, j < debut ? debut : j)
    fermer()
  }
  const aller = (j: string) => {
    const cible = j > auj ? auj : j
    setFocus(cible); setMois(lireJour(cible)); deplace.current = true
  }
  const clavier = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') { e.preventDefault(); fermer(); return }
    if (!(e.target as HTMLElement).dataset.jour) return
    const pas: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }
    if (pas[e.key] !== undefined) { e.preventDefault(); aller(decaler(focus, pas[e.key])) }
  }

  const premier = new Date(mois.getFullYear(), mois.getMonth(), 1)
  const vides = (premier.getDay() + 6) % 7                          // semaine du lundi au dimanche
  const nb = new Date(mois.getFullYear(), mois.getMonth() + 1, 0).getDate()
  const [a, b] = debut ? [debut, survol ?? debut].sort() : [du, au]
  const changerMois = (n: number) => setMois(new Date(mois.getFullYear(), mois.getMonth() + n, 1))
  const jourDuMois = Array.from({ length: nb }, (_, i) => iso(new Date(mois.getFullYear(), mois.getMonth(), i + 1)))
  const tabulable = jourDuMois.includes(focus) ? focus : jourDuMois[0]
  const actif = raccourcis(auj).find((r) => r.du === du && r.au === au)

  return (
    <div className="selecteur calendrier" ref={racine} onKeyDown={clavier}>
      <button ref={bouton} type="button" className="selecteur-bouton" aria-haspopup="dialog" aria-expanded={ouvert}
        onClick={() => (ouvert ? setOuvert(false) : ouvrir())}>
        <span className="calendrier-valeur"><Icone nom="calendrier" taille={18} />
          {actif ? actif.nom : du === au ? court(du) : `${court(du)} – ${court(au)}`}</span>
        <Icone nom="chevron" taille={18} />
      </button>
      {ouvert && (
        <div className="surgissant calendrier-panneau" role="dialog" aria-label="Choisir la période">
          <ul className="calendrier-raccourcis">{raccourcis(auj).map((r) => (
            <li key={r.nom}><button type="button" aria-pressed={actif?.nom === r.nom}
              onClick={() => { surChange(r.du, r.au); fermer() }}>{r.nom}</button></li>))}</ul>
          <div className="calendrier-mois">
            <div className="calendrier-tete">
              <button type="button" aria-label="Mois précédent" onClick={() => changerMois(-1)}><Icone nom="gauche" taille={18} /></button>
              <strong aria-live="polite">{premier.toLocaleDateString('fr-FR', { month: 'long', year: 'numeric' })}</strong>
              <button type="button" aria-label="Mois suivant" disabled={iso(new Date(mois.getFullYear(), mois.getMonth() + 1, 1)) > auj}
                onClick={() => changerMois(1)}><Icone nom="droite" taille={18} /></button>
            </div>
            <div className="calendrier-grille">
              {['lu', 'ma', 'me', 'je', 've', 'sa', 'di'].map((j) => <span key={j} className="calendrier-semaine" aria-hidden="true">{j}</span>)}
              {Array.from({ length: vides }, (_, i) => <span key={`v${i}`} />)}
              {jourDuMois.map((j) => (
                <button key={j} type="button" data-jour={j} disabled={j > auj} tabIndex={j === tabulable ? 0 : -1}
                  className={`calendrier-jour ${j >= a && j <= b ? 'dans' : ''} ${j === a || j === b ? 'borne' : ''} ${j === auj ? 'aujourdhui' : ''}`}
                  aria-label={lireJour(j).toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' })}
                  aria-pressed={j >= a && j <= b}
                  onClick={() => choisir(j)} onPointerEnter={() => debut && setSurvol(j)} onFocus={() => { setFocus(j); if (debut) setSurvol(j) }}>
                  {Number(j.slice(8))}
                </button>))}
            </div>
            <p className="petit calendrier-aide" aria-live="polite">{debut ? `Du ${court(debut)} : choisissez le dernier jour.` : 'Choisissez le premier jour, puis le dernier.'}</p>
          </div>
        </div>
      )}
    </div>
  )
}
