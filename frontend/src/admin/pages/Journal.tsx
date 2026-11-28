import { Fragment, useState } from 'react'
import { api, messageErreur } from '../api'
import type { EntreeJournal } from '../types'
import { Badge, Bouton, Chargement, dateHeure, nombre, useRessource, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'
import { ACTIONS, OBJETS } from './libelles'

interface Reponse { journal: EntreeJournal[]; total: number; page: number; par_page: number }

export function PageJournal() {
  const [page, setPage] = useState(1)
  const [ouvert, setOuvert] = useState<number | null>(null)
  const { donnees, erreur, charge } = useRessource(() => api.get<Reponse>(`/journal?page=${page}&par_page=30`), [page])
  const pages = donnees ? Math.max(1, Math.ceil(donnees.total / donnees.par_page)) : 1
  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Journal</h1>
          <p className="sous-titre">Chaque modification, avec son auteur et sa date. Rien ne s'efface.</p>
        </div>
        {donnees && <Badge>{nombre(donnees.total)} entrée{donnees.total > 1 ? 's' : ''}</Badge>}
      </div>
      <div className="carte">
        {charge && !donnees ? <Chargement lignes={8} /> : erreur ? <Vide icone="alerte" titre="Journal indisponible">{messageErreur(erreur)}</Vide>
          : donnees && donnees.journal.length === 0 ? <Vide titre="Aucune action pour l'instant" /> : (
          <div className="tableau-conteneur" aria-busy={charge}>
            <table className="tableau">
              <thead><tr><th>Quand</th><th>Action</th><th>Élément</th><th>Par</th><th><span className="masque-visuel">Détail</span></th></tr></thead>
              <tbody>
                {donnees?.journal.map((j) => {
                  const detail = j.avant !== null || j.apres !== null
                  return (
                    <Fragment key={j.id}>
                      <tr>
                        <td className="petit">{dateHeure(j.le)}</td>
                        <td><Badge ton={ACTIONS[j.action]?.ton ?? 'neutre'}>{ACTIONS[j.action]?.libelle ?? j.action}</Badge></td>
                        <td>{OBJETS[j.objet] ?? j.objet}{j.objet_id ? <span className="code"> · {j.objet_id}</span> : null}</td>
                        <td>{j.compte}</td>
                        <td className="num">{detail && (
                          <Bouton petit variante="discret" aria-expanded={ouvert === j.id} onClick={() => setOuvert(ouvert === j.id ? null : j.id)}>
                            {ouvert === j.id ? 'Masquer' : 'Détail'}<Icone nom="chevron" taille={16} /></Bouton>)}</td>
                      </tr>
                      {ouvert === j.id && (
                        <tr><td colSpan={5}>
                          <div className="grille grille-2" style={{ gap: 12 }}>
                            <div><p className="etiquette">Avant</p><pre className="json">{JSON.stringify(j.avant, null, 2) ?? '—'}</pre></div>
                            <div><p className="etiquette">Après</p><pre className="json">{JSON.stringify(j.apres, null, 2) ?? '—'}</pre></div>
                          </div>
                        </td></tr>
                      )}
                    </Fragment>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {donnees && pages > 1 && (
          <div className="pagination">
            <span className="petit">Page {page} sur {pages}</span>
            <div style={{ display: 'flex', gap: 8 }}>
              <Bouton petit icone="gauche" aria-label="Page précédente" disabled={page <= 1} onClick={() => setPage(page - 1)} />
              <Bouton petit icone="droite" aria-label="Page suivante" disabled={page >= pages} onClick={() => setPage(page + 1)} />
            </div>
          </div>
        )}
      </div>
    </>
  )
}
