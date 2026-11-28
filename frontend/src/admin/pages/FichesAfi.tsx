import { useState } from 'react'
import { api, messageErreur } from '../api'
import type { Categorie } from '../types'
import { Badge, Bouton, Chargement, nombre, Selecteur, useRessource, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'
import { PanneauDocument } from './Documents'

interface Fiche {
  document_id: number; fiche: number | null; actif: boolean; question: string; reponse: string
  collecte_le: string | null; categories: string[]
}
interface Reponse { fiches: Fiche[]; total: number; page: number; par_page: number }

export function PageFichesAfi() {
  const [q, setQ] = useState('')
  const [etat, setEtat] = useState('tous')
  const [page, setPage] = useState(1)
  const [ouvert, setOuvert] = useState<number | null>(null)
  const [deplies, setDeplies] = useState<Set<number>>(new Set())
  const req = new URLSearchParams({ page: String(page), par_page: '20', etat })
  if (q.trim()) req.set('q', q.trim())
  const liste = useRessource(() => api.get<Reponse>(`/fiches-afi?${req}`), [req.toString()])
  const cats = useRessource(() => api.get<{ categories: Categorie[] }>('/categories'), [])
  const noms = new Map((cats.donnees?.categories ?? []).map((k) => [k.code, k.nom]))
  const d = liste.donnees
  const pages = d ? Math.max(1, Math.ceil(d.total / d.par_page)) : 1
  const basculer = (id: number) => setDeplies((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n })

  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Fiches AFI</h1>
          <p className="sous-titre">La base de connaissances de l'AFI : chaque question et la réponse que Dalila peut citer.</p>
        </div>
        {d && <Badge>{nombre(d.total)} fiche{d.total > 1 ? 's' : ''}</Badge>}
      </div>
      <div className="carte" style={{ marginBottom: 16 }}>
        <div className="barre-outils" style={{ margin: 0 }}>
          <form className="recherche" role="search" onSubmit={(e) => e.preventDefault()}>
            <Icone nom="recherche" />
            <input type="search" placeholder="Question ou réponse" aria-label="Rechercher une fiche" value={q}
              onChange={(e) => { setQ(e.target.value); setPage(1) }} />
          </form>
          <Selecteur libelle="État" vide="Actives et désactivées" valeur={etat} surChange={(v) => { setEtat(v); setPage(1) }}
            options={[{ valeur: 'tous', libelle: 'Actives et désactivées' }, { valeur: 'actifs', libelle: 'Actives' },
              { valeur: 'desactives', libelle: 'Désactivées' }]} />
        </div>
      </div>
      {liste.charge && !d ? <div className="carte"><Chargement lignes={8} /></div> : liste.erreur ? (
        <div className="carte"><Vide icone="alerte" titre="Fiches indisponibles">{messageErreur(liste.erreur)}</Vide></div>
      ) : d && d.fiches.length === 0 ? <div className="carte"><Vide icone="recherche" titre="Aucune fiche">Essayez un autre mot.</Vide></div> : (
        <div className="fiches" aria-busy={liste.charge}>
          {d?.fiches.map((f) => {
            const ouverte = deplies.has(f.document_id)
            return (
              <article key={f.document_id} className={`carte fiche ${f.actif ? '' : 'desactive'}`}>
                <div className="fiche-tete">
                  <span className="pastille-numero chiffre" aria-label={`Fiche ${f.fiche ?? ''}`}>{f.fiche ?? '—'}</span>
                  <h2 className="titre-carte" dir="auto">{f.question}</h2>
                  <Bouton petit variante="discret" icone="modifier" onClick={() => setOuvert(f.document_id)}
                    aria-label={`Gérer la fiche ${f.fiche ?? ''}`}>Gérer</Bouton>
                </div>
                <p className={`fiche-reponse ${ouverte ? 'ouverte' : ''}`} dir="auto" id={`rep-${f.document_id}`}>{f.reponse}</p>
                <div className="fiche-pied">
                  <div className="badges">
                    {!f.actif && <Badge ton="attention" icone="alerte">Désactivée</Badge>}
                    {f.categories.map((c) => <Badge key={c} ton="info">{noms.get(c) ?? c}</Badge>)}
                  </div>
                  {f.reponse.length > 260 && (
                    <button type="button" className="lien-bouton" aria-expanded={ouverte} aria-controls={`rep-${f.document_id}`}
                      onClick={() => basculer(f.document_id)}>{ouverte ? 'Réduire' : 'Lire toute la réponse'}</button>
                  )}
                </div>
              </article>
            )
          })}
        </div>
      )}
      {d && pages > 1 && (
        <div className="pagination">
          <span className="petit">Page {page} sur {pages}</span>
          <div style={{ display: 'flex', gap: 8 }}>
            <Bouton petit icone="gauche" aria-label="Page précédente" disabled={page <= 1} onClick={() => setPage(page - 1)} />
            <Bouton petit icone="droite" aria-label="Page suivante" disabled={page >= pages} onClick={() => setPage(page + 1)} />
          </div>
        </div>
      )}
      <PanneauDocument id={ouvert} surFermer={() => setOuvert(null)}
        surChange={liste.recharger} />
    </>
  )
}
