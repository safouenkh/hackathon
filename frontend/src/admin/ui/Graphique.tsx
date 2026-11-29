import { useEffect, useId, useRef, useState } from 'react'

export interface Courbe { cle: string; libelle: string; couleur: string; valeurs: number[] }

/** Courbe lissée « monotone » (Fritsch-Carlson) : elle passe par chaque point sans jamais dépasser les valeurs, donc
 *  elle n'invente ni creux sous zéro ni pic entre deux points. */
export function cheminLisse(p: [number, number][]): string {
  if (!p.length) return ''
  if (p.length === 1) return `M${p[0][0]},${p[0][1]}`
  const dx = p.slice(1).map((q, i) => q[0] - p[i][0])
  const pente = p.slice(1).map((q, i) => (q[1] - p[i][1]) / dx[i])
  const t = p.map((_, i) => (i === 0 ? pente[0] : i === p.length - 1 ? pente[i - 1]
    : pente[i - 1] * pente[i] <= 0 ? 0 : (pente[i - 1] + pente[i]) / 2))
  pente.forEach((m, i) => {
    if (m === 0) { t[i] = 0; t[i + 1] = 0; return }
    const a = t[i] / m, b = t[i + 1] / m, s = a * a + b * b
    if (s > 9) { const k = 3 / Math.sqrt(s); t[i] = k * a * m; t[i + 1] = k * b * m }
  })
  return pente.reduce((d, _, i) => {
    const [x0, y0] = p[i], [x1, y1] = p[i + 1], h = dx[i] / 3
    return `${d} C${x0 + h},${y0 + t[i] * h} ${x1 - h},${y1 - t[i + 1] * h} ${x1},${y1}`
  }, `M${p[0][0]},${p[0][1]}`)
}

function libellePoint(p: string, long = false) {
  const [j, h] = p.split('T')
  const [a, m, d] = j.split('-').map(Number)
  const date = new Date(a, m - 1, d)
  if (h) return long ? `${date.toLocaleDateString('fr-FR', { day: 'numeric', month: 'long' })}, ${h.slice(0, 2)} h` : `${h.slice(0, 2)} h`
  return date.toLocaleDateString('fr-FR', long ? { weekday: 'short', day: 'numeric', month: 'long' } : { day: 'numeric', month: 'short' })
}

/** Courbes lissées avec dégradé dessous, sur un seul axe (des nombres). Survol ou flèches du clavier : repère vertical
 *  et bulle avec toutes les valeurs. Un tableau caché donne les mêmes chiffres aux lecteurs d'écran. */
export function CourbesDegradees({ points, series, description }: { points: string[]; series: Courbe[]; description: string }) {
  const id = useId().replace(/:/g, '')
  const boite = useRef<HTMLDivElement>(null)
  const [L, setL] = useState(900)
  const [i, setI] = useState<number | null>(null)
  useEffect(() => {
    const el = boite.current
    if (!el) return
    const o = new ResizeObserver(([e]) => setL(Math.max(260, Math.round(e.contentRect.width))))
    o.observe(el)
    return () => o.disconnect()
  }, [])
  useEffect(() => setI(null), [points.join()])

  const H = 300, g = 34, dr = 12, haut = 14, bas = 28
  const max = Math.max(1, ...series.flatMap((s) => s.valeurs))
  const pas = max <= 4 ? 1 : Math.ceil(max / 4)
  const plafond = Math.max(4, Math.ceil(max / pas) * pas)
  const x = (n: number) => points.length > 1 ? g + (n * (L - g - dr)) / (points.length - 1) : (g + L - dr) / 2
  const y = (v: number) => H - bas - ((H - bas - haut) * v) / plafond
  const toutes = Math.max(1, Math.ceil(points.length / Math.max(2, Math.floor((L - g) / 74))))
  const graduations = Array.from({ length: Math.floor(plafond / pas) + 1 }, (_, n) => n * pas)

  const suivre = (e: React.PointerEvent) => {
    const r = e.currentTarget.getBoundingClientRect()
    const n = Math.round(((e.clientX - r.left - g) / Math.max(1, L - g - dr)) * (points.length - 1))
    setI(Math.min(points.length - 1, Math.max(0, n)))
  }
  const clavier = (e: React.KeyboardEvent) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
    e.preventDefault()
    setI((n) => Math.min(points.length - 1, Math.max(0, (n ?? points.length - 1) + (e.key === 'ArrowLeft' ? -1 : 1))))
  }

  return (
    <div className="courbes" ref={boite}>
      <svg width={L} height={H} viewBox={`0 0 ${L} ${H}`} role="img" aria-label={`${description}. Flèches gauche et droite pour lire les valeurs.`}
        tabIndex={0} onKeyDown={clavier} onPointerMove={suivre} onPointerLeave={() => setI(null)} onBlur={() => setI(null)}>
        <defs>{series.map((s) => (
          <linearGradient key={s.cle} id={`${id}-${s.cle}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={s.couleur} stopOpacity={0.26} />
            <stop offset="100%" stopColor={s.couleur} stopOpacity={0} />
          </linearGradient>))}</defs>
        {graduations.map((v) => (
          <g key={v}>
            <line className={v === 0 ? 'axe' : 'grille-ligne'} x1={g} x2={L - dr} y1={y(v)} y2={y(v)} />
            <text x={g - 8} y={y(v) + 4} textAnchor="end">{v}</text>
          </g>))}
        {points.map((p, n) => ((points.length - 1 - n) % toutes === 0 ? (
          <text key={p} x={x(n)} y={H - 8} textAnchor={n === points.length - 1 ? 'end' : n === 0 ? 'start' : 'middle'}>{libellePoint(p)}</text>) : null))}
        {series.map((s) => {
          const trace = s.valeurs.map((v, n) => [x(n), y(v)] as [number, number])
          const ligne = cheminLisse(trace)
          return (
            <g key={s.cle}>
              {trace.length > 1 && <path d={`${ligne} L${x(trace.length - 1)},${y(0)} L${x(0)},${y(0)} Z`} fill={`url(#${id}-${s.cle})`} />}
              <path className="courbe" d={ligne} stroke={s.couleur} />
              {trace.length === 1 && <circle cx={trace[0][0]} cy={trace[0][1]} r="5" fill={s.couleur} />}
            </g>)
        })}
        {i !== null && <g>
          <line className="repere" x1={x(i)} x2={x(i)} y1={haut} y2={y(0)} />
          {series.map((s) => <circle key={s.cle} className="point-repere" cx={x(i)} cy={y(s.valeurs[i] ?? 0)} r="5" fill={s.couleur} />)}
        </g>}
      </svg>
      {i !== null && points[i] && (
        <div className="bulle-courbes" style={x(i) > L / 2 ? { right: L - x(i) + 14 } : { left: x(i) + 14 }}>
          <strong>{libellePoint(points[i], true)}</strong>
          <ul>{series.map((s) => (
            <li key={s.cle}><span className="pastille-serie" style={{ background: s.couleur }} aria-hidden="true" />
              <span>{s.libelle}</span><b className="chiffre">{s.valeurs[i] ?? 0}</b></li>))}</ul>
        </div>)}
      <div className="masque-visuel"><table>
        <caption>{description}</caption>
        <thead><tr><th scope="col">Moment</th>{series.map((s) => <th key={s.cle} scope="col">{s.libelle}</th>)}</tr></thead>
        <tbody>{points.map((p, n) => <tr key={p}><th scope="row">{libellePoint(p, true)}</th>{series.map((s) => <td key={s.cle}>{s.valeurs[n]}</td>)}</tr>)}</tbody>
      </table></div>
    </div>
  )
}

/** Anneau de répartition (5 parts au plus). La couleur suit la part (ordre fixe de la liste), jamais son rang ; la
 *  légende donne toujours le libellé et le nombre, et sert de filtre. */
export function Anneau({ parts, centre, description, choisi, surChoix }: {
  parts: { cle: string; libelle: string; n: number }[]; centre: string; description: string
  choisi?: string; surChoix: (cle: string) => void
}) {
  const [survol, setSurvol] = useState<string | null>(null)
  const total = parts.reduce((s, p) => s + p.n, 0)
  const R = 62, C = 2 * Math.PI * R, ecart = parts.filter((p) => p.n > 0).length > 1 ? 2 : 0
  let cumul = 0
  const vise = survol ?? choisi ?? null
  const mis = parts.find((p) => p.cle === vise)
  return (
    <div className="anneau">
      <div className="anneau-dessin">
        <svg viewBox="0 0 160 160" role="img" aria-label={description}>
          <circle className="anneau-fond" cx="80" cy="80" r={R} />
          {parts.map((p, n) => {
            if (!p.n) return null
            const longueur = (C * p.n) / total
            const decalage = -cumul
            cumul += longueur
            return <circle key={p.cle} cx="80" cy="80" r={R} transform="rotate(-90 80 80)"
              className={vise && vise !== p.cle ? 'attenue' : ''} stroke={`var(--serie-${(n % 5) + 1})`}
              strokeDasharray={`${Math.max(0, longueur - ecart)} ${C}`} strokeDashoffset={decalage}
              onClick={() => surChoix(p.cle)} onPointerEnter={() => setSurvol(p.cle)} onPointerLeave={() => setSurvol(null)} />
          })}
        </svg>
        <div className="anneau-centre" aria-hidden="true">
          <strong className="chiffre">{mis ? mis.n : total}</strong>
          <span>{mis ? mis.libelle : centre}</span>
        </div>
      </div>
      <ul className="anneau-legende">
        {parts.map((p, n) => (
          <li key={p.cle}>
            <button type="button" aria-pressed={choisi === p.cle} disabled={!p.n && choisi !== p.cle} onClick={() => surChoix(p.cle)}
              onPointerEnter={() => setSurvol(p.cle)} onPointerLeave={() => setSurvol(null)}>
              <span className="pastille-serie" style={{ background: `var(--serie-${(n % 5) + 1})` }} aria-hidden="true" />
              <span>{p.libelle}</span><span className="chiffre">{p.n.toLocaleString('fr-FR')}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}
