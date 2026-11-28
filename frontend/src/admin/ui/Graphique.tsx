import { useMemo, useState } from 'react'

/** Colonnes par jour (une seule série : pas de légende, le titre de la carte la nomme). Couleur validée (AFI bleu
 *  #0A6FA9, clair et sombre). Survol : bulle avec la date et la valeur ; le tableau de la carte voisine donne le détail. */
export function ColonnesParJour({ points, jours = 30, unite }: { points: { jour: string; n: number }[]; jours?: number; unite: string }) {
  const [survol, setSurvol] = useState<number | null>(null)
  const serie = useMemo(() => {
    const parJour = new Map(points.map((p) => [p.jour.slice(0, 10), p.n]))
    const auj = new Date()
    return Array.from({ length: jours }, (_, i) => {
      const d = new Date(auj.getFullYear(), auj.getMonth(), auj.getDate() - (jours - 1 - i))
      const cle = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
      return { date: d, n: parJour.get(cle) ?? 0 }
    })
  }, [points, jours])
  const L = 640, H = 200, g = 34, b = 26, h = 10
  const max = Math.max(1, ...serie.map((s) => s.n))
  const pas = max <= 4 ? 1 : Math.ceil(max / 4)
  const haut = Math.ceil(max / pas) * pas
  const bande = (L - g) / jours
  const epaisseur = Math.min(14, bande - 2)
  const y = (v: number) => H - b - ((H - b - h) * v) / haut
  const graduations = Array.from({ length: haut / pas + 1 }, (_, i) => i * pas)
  const p = survol !== null ? serie[survol] : null

  return (
    <div className="graphique">
      <svg viewBox={`0 0 ${L} ${H}`} role="img"
        aria-label={`${unite} par jour sur ${jours} jours : ${serie.reduce((s, x) => s + x.n, 0)} au total`}>
        {graduations.map((v) => (
          <g key={v}>
            <line className={v === 0 ? 'axe' : 'grille-ligne'} x1={g} x2={L} y1={y(v)} y2={y(v)} />
            <text x={g - 8} y={y(v) + 4} textAnchor="end">{v}</text>
          </g>
        ))}
        {serie.map((s, i) => {
          const x = g + i * bande + (bande - epaisseur) / 2
          const hauteur = H - b - y(s.n)
          const r = Math.min(4, hauteur / 2)
          return (
            <g key={i}>
              {s.n > 0 && (
                <path className={`barre-donnee ${survol === i ? 'active' : ''}`}
                  d={`M${x},${H - b} V${y(s.n) + r} Q${x},${y(s.n)} ${x + r},${y(s.n)} H${x + epaisseur - r} Q${x + epaisseur},${y(s.n)} ${x + epaisseur},${y(s.n) + r} V${H - b} Z`} />
              )}
              {(i % 7 === (jours - 1) % 7) && (
                <text x={x + epaisseur / 2} y={H - 8} textAnchor="middle">
                  {s.date.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short' })}
                </text>
              )}
              <rect className="cible" x={g + i * bande} y={h} width={bande} height={H - b - h}
                onPointerEnter={() => setSurvol(i)} onPointerLeave={() => setSurvol(null)} />
            </g>
          )
        })}
      </svg>
      {p && survol !== null && (
        <div className="bulle-info" style={{ left: `${((g + survol * bande + bande / 2) / L) * 100}%`, top: `${(y(p.n) / H) * 100}%` }}>
          <strong className="chiffre">{p.n}</strong>
          {p.date.toLocaleDateString('fr-FR', { weekday: 'short', day: 'numeric', month: 'long' })}
        </div>
      )}
    </div>
  )
}
