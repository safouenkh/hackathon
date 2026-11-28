import { useEffect, useState } from 'react'
import { api, messageErreur } from '../api'
import { Badge, Bouton, Chargement, nombre, Selecteur, useRessource, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'

type Statut = 'disponible' | 'non_disponible' | 'aux_encheres' | 'inconnu'
interface Lot {
  lot_id: number; numero: string | null; zone_id: number | null; zone_nom: string | null; gouvernorat: string | null
  surface_m2: number | null; prix_indicatif_dt_m2: number | null; prix_total_indicatif_dt: number | null
  statut: Statut; code_etape: number | null; avertissements: string[]
}
interface Reponse {
  lots: Lot[]; total: number; page: number; par_page: number; par_statut: Partial<Record<Statut, number>>
  zones: { code: number; nom: string }[]; gouvernorats: { id: number; nom: string }[]; date_donnees: string
}

const STATUTS: Record<Statut, { libelle: string; ton: 'ok' | 'neutre' | 'info' | 'attention' }> = {
  disponible: { libelle: 'Disponible', ton: 'ok' },
  aux_encheres: { libelle: 'Aux enchères', ton: 'info' },
  non_disponible: { libelle: 'Non disponible', ton: 'neutre' },
  inconnu: { libelle: "Gris : pas d'information", ton: 'attention' },
}

export function PageLots() {
  const [numero, setNumero] = useState('')
  const [terme, setTerme] = useState('')
  useEffect(() => { const t = setTimeout(() => setTerme(numero), 250); return () => clearTimeout(t) }, [numero])
  const [zone, setZone] = useState('')
  const [gouv, setGouv] = useState('')
  const [statut, setStatut] = useState<Statut | ''>('')
  const [page, setPage] = useState(1)
  const req = new URLSearchParams({ page: String(page), par_page: '25' })
  if (terme.trim()) req.set('numero', terme.trim())
  if (zone === '__orphelins') req.set('orphelins', 'true')
  else if (zone) req.set('zone', zone)
  if (gouv) req.set('gouvernorat', gouv)
  if (statut) req.set('statut', statut)
  const liste = useRessource(() => api.get<Reponse>(`/lots?${req}`), [req.toString()])
  const d = liste.donnees
  const pages = d ? Math.max(1, Math.ceil(d.total / d.par_page)) : 1
  const totalSansStatut = d ? Object.values(d.par_statut).reduce((a, b) => a + (b ?? 0), 0) : 0

  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Lots</h1>
          <p className="sous-titre">Les lots de l'AFI, en lecture seule, tels que Dalila les lit : statut, surface et prix indicatif.</p>
        </div>
        {d && <Badge icone="info">Instantané du {new Date(d.date_donnees).toLocaleDateString('fr-FR')} · lecture seule</Badge>}
      </div>

      <section className="organismes" aria-label="Statut des lots">
        <button type="button" className="puce-organisme" aria-pressed={!statut} onClick={() => { setStatut(''); setPage(1) }}>
          Tous les statuts{d && <span className="chiffre">{nombre(totalSansStatut)}</span>}</button>
        {(Object.keys(STATUTS) as Statut[]).map((s) => (
          <button key={s} type="button" className="puce-organisme" aria-pressed={statut === s}
            onClick={() => { setStatut(statut === s ? '' : s); setPage(1) }}>
            {STATUTS[s].libelle}{d && <span className="chiffre">{nombre(d.par_statut[s] ?? 0)}</span>}</button>
        ))}
      </section>

      <div className="carte">
        <div className="barre-outils">
          <form className="recherche" role="search" onSubmit={(e) => e.preventDefault()}>
            <Icone nom="recherche" />
            <input type="search" placeholder="Numéro de lot" aria-label="Rechercher un numéro de lot" value={numero}
              onChange={(e) => { setNumero(e.target.value); setPage(1) }} />
          </form>
          <Selecteur libelle="Gouvernorat" vide="Tous les gouvernorats" valeur={gouv} surChange={(v) => { setGouv(v); setZone(''); setPage(1) }}
            options={[{ valeur: '', libelle: 'Tous les gouvernorats' }, ...(d?.gouvernorats ?? []).map((g) => ({ valeur: String(g.id), libelle: g.nom }))]} />
          <Selecteur libelle="Zone" vide="Toutes les zones" valeur={zone} largeur={320} surChange={(v) => { setZone(v); setPage(1) }}
            options={[{ valeur: '', libelle: 'Toutes les zones' }, { valeur: '__orphelins', libelle: 'Lots sans zone (orphelins)' },
              ...(d?.zones ?? []).map((z) => ({ valeur: String(z.code), libelle: z.nom, detail: String(z.code) }))]} />
        </div>

        {liste.charge && !d ? <Chargement lignes={10} /> : liste.erreur ? (
          <Vide icone="alerte" titre="Lots indisponibles">{messageErreur(liste.erreur)}</Vide>
        ) : d && d.lots.length === 0 ? <Vide icone="recherche" titre="Aucun lot">Retirez un filtre.</Vide> : (
          <div className="tableau-conteneur" aria-busy={liste.charge}>
            <table className="tableau tableau-compact">
              <thead><tr><th>Lot</th><th>Zone</th><th className="num">Surface (m²)</th><th className="num">Prix indicatif (DT/m²)</th>
                <th className="num">Total indicatif (DT)</th><th>Statut</th></tr></thead>
              <tbody>
                {d?.lots.map((l) => (
                  <tr key={l.lot_id}>
                    <td className="cellule-titre">{l.numero ?? '—'}<span>n° interne {l.lot_id}</span></td>
                    <td>{l.zone_nom ?? <Badge ton="attention" icone="alerte">Sans zone</Badge>}
                      {l.gouvernorat && <span className="petit" style={{ display: 'block' }}>{l.gouvernorat}</span>}</td>
                    <td className="num">{l.surface_m2 !== null ? nombre(l.surface_m2) : '—'}</td>
                    <td className="num">{l.prix_indicatif_dt_m2 !== null ? nombre(l.prix_indicatif_dt_m2) : '—'}</td>
                    <td className="num">{l.prix_total_indicatif_dt !== null ? nombre(l.prix_total_indicatif_dt) : '—'}</td>
                    <td><Badge ton={STATUTS[l.statut].ton}>{STATUTS[l.statut].libelle}</Badge></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {d && (
          <div className="pagination">
            <span className="petit">{nombre(d.total)} lot{d.total > 1 ? 's' : ''}{pages > 1 && ` · page ${page} sur ${nombre(pages)}`}</span>
            {pages > 1 && <div style={{ display: 'flex', gap: 8 }}>
              <Bouton petit icone="gauche" aria-label="Page précédente" disabled={page <= 1} onClick={() => setPage(page - 1)} />
              <Bouton petit icone="droite" aria-label="Page suivante" disabled={page >= pages} onClick={() => setPage(page + 1)} />
            </div>}
          </div>
        )}
        <p className="note info" style={{ marginTop: 16 }}><Icone nom="info" taille={18} />Données du dump de l'AFI, jamais modifiées ici.
          Prix indicatifs ; une disponibilité est toujours à reconfirmer auprès de l'AFI. Statut d'après le code d'étape (docs/statuts_lots.md).</p>
      </div>
    </>
  )
}
