import { Fragment, useState } from 'react'
import { api, messageErreur } from '../api'
import { naviguer } from '../routeur'
import { Badge, Bouton, Case, Chargement, dateHeure, Fenetre, nombre, useRessource, useToast, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'

/* Supervision de l'apprentissage (migration 0020, cas d'utilisation 12) : l'apprentissage se fait sans l'agent ;
 * il consulte ce qui a été appris ou rejeté, avec preuves et contrôles, et annule un ajout après coup. */

type Statut = 'propose' | 'publie' | 'rejete' | 'annule' | 'bloque'
interface Controle { ok: boolean; detail: string }
interface Candidat {
  id: number; type: 'synonyme' | 'connaissance'; expression: string
  cible: { famille?: string; code?: string; passage_id?: string; document_id?: number }
  preuves: { conversations?: number; personnes?: number; signaux?: number; similarite?: number; conversation_ids?: string[] }
  controles: Record<string, Controle>; statut: Statut; raison: string | null; cree_le: string; decide_le: string | null; decide_par: string | null
}
interface Entree { id: number; candidat_id: number; action: string; raison: string; par: string; le: string; type: string; expression: string }
interface Parametre { cle: string; valeur: number; description: string; modifie_par: string; modifie_le: string }
interface AvisNegatif { message_id: number; conversation_id: string; raison: string | null; commentaire: string | null; modifie_le: string; question: string | null }
interface Alerte { theme: string; notes: number; negatifs: number; taux: number }
interface Vue {
  candidats: Candidat[]; total: number; comptes: Partial<Record<Statut, number>>; journal: Entree[]; parametres: Parametre[]
  avis_negatifs: AvisNegatif[]; signaux_30j: Record<string, number>; page: number; par_page: number
  chaine: { en_cours: boolean; dernier: number; rapport: { publies?: number; rejetes?: number; proposes?: number; alertes?: Alerte[]; erreurs?: string[]; duree_s?: number } | null }
}

const STATUTS: Record<Statut, { libelle: string; ton: 'ok' | 'info' | 'attention' | 'erreur' | 'neutre' }> = {
  propose: { libelle: 'Proposé', ton: 'info' }, publie: { libelle: 'Appris', ton: 'ok' }, rejete: { libelle: 'Rejeté', ton: 'neutre' },
  annule: { libelle: 'Annulé', ton: 'attention' }, bloque: { libelle: 'Bloqué', ton: 'erreur' },
}
const JOURNAL: Record<string, { libelle: string; ton: 'ok' | 'info' | 'attention' | 'erreur' | 'neutre' }> = {
  publication: { libelle: 'Appris', ton: 'ok' }, rejet: { libelle: 'Rejeté', ton: 'neutre' },
  annulation: { libelle: 'Annulé', ton: 'attention' }, blocage: { libelle: 'Bloqué', ton: 'erreur' },
}
const CONTROLES: Record<string, string> = {
  seuils: 'Conversations et personnes distinctes', expression: 'Expression valable', prix_disponibilite_regle: 'Ni prix, ni disponibilité, ni règle',
  donnees_personnelles: 'Aucune donnée personnelle', ontologie: 'Cohérence avec l\'ontologie', non_regression: 'Non-régression',
  expression_reconnue: 'Expression comprise après ajout', source_officielle: 'Source officielle', similarite: 'Proximité avec la source',
}
const SIGNAUX: Record<string, string> = {
  non_reconnu: 'Non compris', besoin_non_couvert: 'Sans réponse', avis_negatif: 'Avis négatifs', valeur_refusee: 'Réponses refusées', reformulation: 'Reformulations',
}
const THEMES: Record<string, string> = {
  sans_outil: 'Réponse sans outil', chercher_lots: 'Recherche de lots', avantages: 'Avantages', services_afi: 'Services AFI',
  demarche: 'Démarches AFI', entretien: 'Entretien guidé', details_zone: 'Fiche de zone', connaissances_afi: 'Fiches AFI',
}
const RAISONS: Record<string, string> = { pas_compris: 'Pas compris', information_fausse: 'Information fausse', incomplete: 'Incomplète', autre: 'Autre' }

function cible(c: Candidat) {
  if (c.type === 'synonyme') return <>{c.cible.famille === 'service' ? 'Service' : c.cible.famille === 'secteur' ? 'Secteur' : c.cible.famille} <span className="code">{c.cible.code}</span></>
  return <>Passage officiel <span className="code">doc. {c.cible.document_id}</span></>
}

export function PageApprentissage() {
  const toast = useToast()
  const [statut, setStatut] = useState<Statut | ''>('')
  const [page, setPage] = useState(1)
  const [detail, setDetail] = useState<number | null>(null)
  const [annuler, setAnnuler] = useState<{ c: Candidat; bloquer: boolean } | null>(null)
  const vue = useRessource(() => api.get<Vue>(`/apprentissage?page=${page}&par_page=25${statut ? `&statut=${statut}` : ''}`), [page, statut])
  const d = vue.donnees
  const lancer = async () => {
    try {
      const r = await api.post<{ lance: boolean }>('/apprentissage/lancer')
      toast(r.lance ? 'Passe lancée : rechargez dans quelques secondes.' : 'Une passe est déjà en cours.')
      setTimeout(vue.recharger, 4000)
    } catch (e) { toast(messageErreur(e), true) }
  }
  const alertes = d?.chaine.rapport?.alertes ?? []
  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Apprentissage</h1>
          <p className="sous-titre">Dalila apprend seule, sous contrôle : un mot n'est appris qu'après le même échec dans plusieurs conversations
            de personnes différentes, une reformulation réussie et tous les contrôles automatiques. Rien n'est jamais appris sur un prix,
            une disponibilité ou une règle. Vous pouvez annuler un ajout à tout moment.</p>
        </div>
        <Bouton icone="verifier" onClick={lancer} charge={d?.chaine.en_cours}>Lancer une passe</Bouton>
      </div>

      {d && (
        <div className="grille grille-stats" style={{ marginBottom: 16 }}>
          {([['publie', 'Appris'], ['rejete', 'Rejetés'], ['annule', 'Annulés'], ['bloque', 'Bloqués']] as [Statut, string][]).map(([s, n]) => (
            <div key={s} className="carte stat"><div><p className="stat-libelle">{n}</p>
              <p className="stat-valeur">{nombre(d.comptes[s] ?? 0)}</p></div></div>
          ))}
        </div>
      )}
      {d && (
        <p className="note info"><Icone nom="info" taille={18} />Signaux des 30 derniers jours :{' '}
          {Object.keys(d.signaux_30j).length === 0 ? 'aucun' : Object.entries(d.signaux_30j).map(([k, n]) => `${SIGNAUX[k] ?? k} ${n}`).join(' · ')}
          {d.chaine.rapport && <> · dernière passe : {d.chaine.rapport.publies ?? 0} appris, {d.chaine.rapport.rejetes ?? 0} rejeté(s)
            {d.chaine.dernier ? `, ${dateHeure(new Date(d.chaine.dernier * 1000).toISOString())}` : ''}</>}</p>
      )}

      {alertes.length > 0 && (
        <div className="carte" style={{ marginBottom: 16 }}>
          <h2 className="etiquette"><Icone nom="alerte" taille={16} /> Réponses à revoir</h2>
          <ul className="liste-simple">
            {alertes.map((a) => <li key={a.theme}><strong>{THEMES[a.theme] ?? a.theme}</strong> : {Math.round(a.taux * 100)} % d'avis négatifs
              ({a.negatifs} sur {a.notes} réponses notées)</li>)}
          </ul>
          <p className="aide">Signalé pour relecture : rien n'est appris automatiquement à partir de ce taux.</p>
        </div>
      )}

      <div className="onglets" role="tablist" aria-label="Statut">
        {([['', 'Tout'], ['publie', 'Appris'], ['rejete', 'Rejetés'], ['annule', 'Annulés'], ['bloque', 'Bloqués']] as const).map(([v, n]) => (
          <button key={v} type="button" role="tab" className="onglet" aria-selected={statut === v} onClick={() => { setStatut(v); setPage(1) }}>{n}</button>
        ))}
      </div>
      <div className="carte">
        {vue.charge && !d ? <Chargement lignes={6} /> : vue.erreur ? <Vide icone="alerte" titre="Apprentissage indisponible">{messageErreur(vue.erreur)}</Vide>
          : d && d.candidats.length === 0 ? (
            <Vide icone="apprentissage" titre="Rien pour l'instant">Les propositions apparaissent quand le même problème revient dans plusieurs conversations.</Vide>
          ) : (
          <div className="tableau-conteneur" aria-busy={vue.charge}>
            <table className="tableau">
              <thead><tr><th>Expression</th><th>Rattachée à</th><th>Preuves</th><th>Statut</th><th>Décision</th><th><span className="masque-visuel">Actions</span></th></tr></thead>
              <tbody>
                {d?.candidats.map((c) => (
                  <Fragment key={c.id}>
                    <tr>
                      <td className="cellule-titre" dir="auto">« {c.expression} »<span>{c.type === 'synonyme' ? 'Synonyme' : 'Connaissance'}</span></td>
                      <td>{cible(c)}</td>
                      <td className="petit">{c.preuves.conversations ?? 0} conversation(s) · {c.preuves.personnes ?? 0} personne(s)
                        {c.preuves.similarite !== undefined && ` · proximité ${c.preuves.similarite}`}</td>
                      <td><Badge ton={STATUTS[c.statut].ton}>{STATUTS[c.statut].libelle}</Badge></td>
                      <td className="petit">{c.decide_le ? `${dateHeure(c.decide_le)} · ${c.decide_par}` : '—'}{c.raison && c.statut !== 'publie' && <div>{c.raison}</div>}</td>
                      <td className="num" style={{ whiteSpace: 'nowrap' }}>
                        <Bouton petit variante="discret" aria-expanded={detail === c.id} onClick={() => setDetail(detail === c.id ? null : c.id)}>
                          Contrôles<Icone nom="chevron" taille={16} /></Bouton>
                        {c.statut === 'publie' && <Bouton petit onClick={() => setAnnuler({ c, bloquer: false })}>Annuler</Bouton>}
                        {(c.statut === 'rejete' || c.statut === 'annule') && <Bouton petit variante="discret" onClick={() => setAnnuler({ c, bloquer: true })}>Ne plus proposer</Bouton>}
                      </td>
                    </tr>
                    {detail === c.id && (
                      <tr><td colSpan={6}>
                        <ul className="controles">
                          {Object.entries(c.controles).map(([k, v]) => (
                            <li key={k} className={v.ok ? 'ok' : 'ko'}><Icone nom={v.ok ? 'coche' : 'fermer'} taille={16} />
                              <strong>{CONTROLES[k] ?? k}</strong> — <span dir="auto">{v.detail}</span></li>
                          ))}
                          {Object.keys(c.controles).length === 0 && <li>Pas encore contrôlé.</li>}
                        </ul>
                        {c.preuves.conversation_ids && c.preuves.conversation_ids.length > 0 && (
                          <p className="petit">Conversations : {c.preuves.conversation_ids.map((id, i) => (
                            <span key={id}>{i > 0 && ' · '}<a href="#" onClick={(e) => { e.preventDefault(); naviguer('/conversations', { id }) }}>{id.slice(0, 8)}</a></span>
                          ))}</p>
                        )}
                      </td></tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {d && d.total > d.par_page && (
          <div className="pagination">
            <span className="petit">page {page} sur {Math.ceil(d.total / d.par_page)}</span>
            <div style={{ display: 'flex', gap: 8 }}>
              <Bouton petit icone="gauche" aria-label="Page précédente" disabled={page <= 1} onClick={() => setPage(page - 1)} />
              <Bouton petit icone="droite" aria-label="Page suivante" disabled={page >= Math.ceil(d.total / d.par_page)} onClick={() => setPage(page + 1)} />
            </div>
          </div>
        )}
      </div>

      {d && (
        <div className="grille grille-2" style={{ marginTop: 16, alignItems: 'start' }}>
          <div className="carte">
            <h2 className="etiquette"><Icone nom="pouce_bas" taille={16} /> Avis négatifs récents</h2>
            {d.avis_negatifs.length === 0 ? <p className="petit">Aucun.</p> : (
              <ul className="liste-avis">
                {d.avis_negatifs.map((a) => (
                  <li key={a.message_id}>
                    <a href="#" dir="auto" onClick={(e) => { e.preventDefault(); naviguer('/conversations', { id: a.conversation_id }) }}>« {a.question ?? '—'} »</a>
                    <div className="petit">{dateHeure(a.modifie_le)}{a.raison && ` · ${RAISONS[a.raison] ?? a.raison}`}</div>
                    {a.commentaire && <p className="commentaire-avis" dir="auto"><Icone nom="commentaire" taille={14} /> {a.commentaire}</p>}
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div className="carte">
            <h2 className="etiquette">Seuils</h2>
            <Seuils parametres={d.parametres} surMaj={vue.recharger} />
          </div>
        </div>
      )}

      {d && (
        <div className="carte" style={{ marginTop: 16 }}>
          <h2 className="etiquette">Journal de l'apprentissage</h2>
          {d.journal.length === 0 ? <p className="petit">Vide.</p> : (
            <div className="tableau-conteneur">
              <table className="tableau">
                <thead><tr><th>Quand</th><th>Action</th><th>Expression</th><th>Raison</th><th>Par</th></tr></thead>
                <tbody>{d.journal.map((j) => (
                  <tr key={j.id}><td className="petit">{dateHeure(j.le)}</td>
                    <td><Badge ton={JOURNAL[j.action]?.ton ?? 'neutre'}>{JOURNAL[j.action]?.libelle ?? j.action}</Badge></td>
                    <td dir="auto">« {j.expression} »</td><td className="petit" dir="auto">{j.raison}</td><td className="petit">{j.par}</td></tr>
                ))}</tbody>
              </table>
            </div>
          )}
        </div>
      )}
      <FenetreAnnulation cible={annuler} surFermer={() => setAnnuler(null)} surFait={() => { setAnnuler(null); vue.recharger() }} />
    </>
  )
}

function Seuils({ parametres, surMaj }: { parametres: Parametre[]; surMaj: () => void }) {
  const toast = useToast()
  const [valeurs, setValeurs] = useState<Record<string, string>>({})
  const enregistrer = async (cle: string) => {
    try {
      await api.put(`/apprentissage/parametres/${cle}`, { valeur: Number(valeurs[cle]) })
      toast('Seuil enregistré.')
      setValeurs((v) => { const x = { ...v }; delete x[cle]; return x })
      surMaj()
    } catch (e) { toast(messageErreur(e), true) }
  }
  return (
    <dl className="champs-recus">
      {parametres.map((p) => (
        <div key={p.cle} className="champ-recu">
          <dt>{p.description}</dt>
          <dd style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <input className="champ" style={{ maxWidth: 110 }} type="number" step={p.cle === 'alerte_taux_negatif' ? 0.05 : 1}
              min={p.cle === 'alerte_taux_negatif' ? 0.05 : 1} max={p.cle === 'alerte_taux_negatif' ? 1 : 365}
              aria-label={p.description} value={valeurs[p.cle] ?? String(Number(p.valeur))}
              onChange={(e) => setValeurs({ ...valeurs, [p.cle]: e.target.value })} />
            {valeurs[p.cle] !== undefined && <Bouton petit variante="primaire" onClick={() => enregistrer(p.cle)}>Enregistrer</Bouton>}
          </dd>
        </div>
      ))}
    </dl>
  )
}

function FenetreAnnulation({ cible, surFermer, surFait }: { cible: { c: Candidat; bloquer: boolean } | null; surFermer: () => void; surFait: () => void }) {
  const toast = useToast()
  const [raison, setRaison] = useState('')
  const [bloquer, setBloquer] = useState(false)
  const [charge, setCharge] = useState(false)
  if (!cible) return <Fenetre ouvert={false} surFermer={surFermer} titre="">{null}</Fenetre>
  const blocage = cible.bloquer || bloquer
  const envoyer = async () => {
    setCharge(true)
    try {
      await api.post(`/apprentissage/${cible.c.id}/annuler`, { raison, bloquer: blocage })
      toast(cible.c.statut === 'publie' ? 'Apprentissage annulé : Dalila ne l\'utilise plus.' : 'Proposition bloquée.')
      setRaison(''); setBloquer(false); surFait()
    } catch (e) { toast(messageErreur(e), true) } finally { setCharge(false) }
  }
  return (
    <Fenetre ouvert surFermer={surFermer} titre={cible.c.statut === 'publie' ? 'Annuler cet apprentissage' : 'Ne plus proposer'}
      sousTitre={<>« {cible.c.expression} »</>}
      pied={<><Bouton variante="discret" onClick={surFermer}>Fermer</Bouton>
        <Bouton variante="primaire" charge={charge} disabled={raison.trim().length < 3} onClick={envoyer}>Confirmer</Bouton></>}>
      <div className="groupe">
        <label className="etiquette" htmlFor="raison-annulation">Raison (gardée au journal)</label>
        <textarea id="raison-annulation" className="champ" rows={3} maxLength={500} value={raison} onChange={(e) => setRaison(e.target.value)} />
      </div>
      {cible.c.statut === 'publie' && !cible.bloquer && (
        <Case coche={bloquer} surChange={setBloquer} aide="La même proposition ne reviendra plus.">Ne plus proposer</Case>
      )}
    </Fenetre>
  )
}
