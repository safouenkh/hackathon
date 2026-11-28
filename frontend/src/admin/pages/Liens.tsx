import { useEffect, useRef, useState } from 'react'
import { api, messageErreur } from '../api'
import { Badge, Bouton, Chargement, dateHeure, Fenetre, Interrupteur, nombre, useRessource, useToast, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'
import { PanneauDocument } from './Documents'

interface Lien {
  id: number; organisation: string; sujet: string; titre: string; url: string; lien_seul: string | null; actif: boolean
  note: string | null; cree_par: string; cree_le: string; modifie_par: string | null; modifie_le: string | null
  statut_lecture: string | null; erreur_lecture: string | null; lu_le: string | null; document_id: number | null; passages: number
}
interface Reponse { liens: Lien[]; a_trouver: { organisation: string; sujet: string; note: string }[] }
interface Relecture {
  en_cours: boolean; debut?: string; fin?: string | null; par?: string; tout?: boolean; urls?: string[] | null; ok?: boolean | null
  erreur?: string | null; derniere_complete?: string; automatique: boolean; prochaine: string | null
  demarches?: string[] | null
  etapes?: { lecture?: { liens: number; lus: number; echecs: string[] }; import?: { versions_creees: number; redecoupees: number }
    indexation?: { documents?: number; passages?: number; erreur?: string } }
}
interface Edition {
  id: number | null; organisation: string; sujet: string; titre: string; url: string; lien_seul: string; note: string
  mode: 'organisme' | 'lien' | 'modifier'           // nouvel organisme (avec son 1er lien), lien d'un organisme, modification
}

const SUJETS: Record<string, string> = {
  avantages: 'Avantages', idees_projets: 'Idées de projets', pepinieres: 'Pépinières', accompagnement: 'Accompagnement',
  procedures: 'Procédures', organisme: "L'organisme", faq: 'Questions fréquentes', couts: 'Coûts', contact: 'Contact',
}
const URL_OK = /^https?:\/\/[^\s<>"]+$/
const SUJET_OK = /^[a-z][a-z0-9_]{1,40}$/

function Etat({ l }: { l: Lien }) {
  if (!l.actif) return <Badge ton="neutre">Désactivé</Badge>
  if (l.lien_seul) return <Badge ton="info" icone="info">Lien seul</Badge>
  if (l.statut_lecture === 'ok') return <Badge ton="ok" icone="coche">Lu · {nombre(l.passages)} passage{l.passages > 1 ? 's' : ''}</Badge>
  if (l.statut_lecture === null) return <Badge ton="attention" icone="alerte">Pas encore lu</Badge>
  return <Badge ton="erreur" icone="alerte">Lecture en échec</Badge>
}

/** État de la relecture (un seul passage à la fois, pour les liens comme pour les démarches), suivi jusqu'à la fin. */
export function useRelecture(surFin: () => void) {
  const toast = useToast()
  const [relecture, setRelecture] = useState<Relecture | null>(null)
  const suivi = useRef<number | undefined>(undefined)
  const fin = useRef(surFin)
  fin.current = surFin
  const suivre = () => {
    window.clearTimeout(suivi.current)
    api.get<Relecture>('/relecture').then((r) => {
      setRelecture((avant) => {
        if (avant?.en_cours && !r.en_cours) {
          const echecs = r.etapes?.lecture?.echecs?.length ?? 0
          toast(!r.ok ? `Relecture en échec : ${r.erreur ?? 'erreur inconnue'}`
            : echecs ? `Relecture terminée : ${echecs} page${echecs > 1 ? 's' : ''} non lue${echecs > 1 ? 's' : ''}` : 'Relecture terminée',
          !r.ok || echecs > 0)
          fin.current()
        }
        return r
      })
      if (r.en_cours) suivi.current = window.setTimeout(suivre, 3000)
    }, () => { suivi.current = window.setTimeout(suivre, 10000) })
  }
  useEffect(() => { suivre(); return () => window.clearTimeout(suivi.current) }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const relire = async (corps: { tout?: boolean; urls?: string[]; demarches?: string[] }, message: string) => {
    try {
      const r = await api.post<Relecture>('/relecture', corps)
      setRelecture(r); toast(message)
      suivi.current = window.setTimeout(suivre, 2000)
    } catch (e) { toast(messageErreur(e), true) }
  }
  /** Après un lancement fait ailleurs (ex. ajout d'une démarche) : reprendre le suivi. */
  const reprendre = () => { window.clearTimeout(suivi.current); suivi.current = window.setTimeout(suivre, 1500) }
  return { relecture, relire, reprendre }
}

const VIDE = { id: null, organisation: '', sujet: '', titre: '', url: '', lien_seul: '', note: '' }

export function PageLiens() {
  const toast = useToast()
  const { donnees, erreur, charge, recharger } = useRessource(() => api.get<Reponse>('/liens'), [])
  const [edition, setEdition] = useState<Edition | null>(null)
  const [enCours, setEnCours] = useState<number | null>(null)
  const [docOuvert, setDocOuvert] = useState<number | null>(null)
  const { relecture, relire } = useRelecture(recharger)
  const parOrganisme = new Map<string, Lien[]>()
  for (const l of donnees?.liens ?? []) parOrganisme.set(l.organisation, [...(parOrganisme.get(l.organisation) ?? []), l])
  const basculer = async (l: Lien, actif: boolean) => {
    setEnCours(l.id)
    try {
      await api.patch(`/liens/${l.id}`, { actif })
      toast(actif ? 'Lien réactivé, ses documents aussi' : "Lien désactivé : il n'est plus lu, ses documents non plus")
      recharger()
    } catch (e) { toast(messageErreur(e), true) } finally { setEnCours(null) }
  }

  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Avantages et incitations</h1>
          <p className="sous-titre">Les organismes (APIA, APII, TIA, FIPA…) et les seules pages que Dalila lit chez eux pour les avantages.
            Un lien se désactive, il ne se supprime pas.</p>
        </div>
        <div className="badges">
          <Bouton variante="secondaire" icone="moteur" disabled={!!relecture?.en_cours}
            onClick={() => relire({ tout: true }, 'Relecture de toutes les pages lancée…')}>Tout relire</Bouton>
          <Bouton variante="primaire" icone="plus" onClick={() => setEdition({ ...VIDE, mode: 'organisme' })}>Ajouter un organisme</Bouton>
        </div>
      </div>
      {relecture && !relecture.demarches && <BandeauRelecture r={relecture} />}
      {charge && !donnees ? <div className="carte"><Chargement lignes={8} /></div> : erreur ? (
        <div className="carte"><Vide icone="alerte" titre="Liens indisponibles">{messageErreur(erreur)}</Vide></div>
      ) : (
        <div className="grille">
          {[...parOrganisme].map(([org, liens]) => (
            <article key={org} className="carte">
              <div className="carte-tete">
                <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
                  <span className="pastille-icone bleu"><Icone nom="externe" taille={22} /></span>
                  <div><h2 className="titre-carte">{org}</h2>
                    <span className="petit">{liens.length} lien{liens.length > 1 ? 's' : ''} · {liens.filter((l) => l.actif && l.statut_lecture === 'ok').length} lu{liens.filter((l) => l.actif && l.statut_lecture === 'ok').length > 1 ? 's' : ''}</span></div>
                </div>
                <Bouton petit variante="secondaire" icone="plus" aria-label={`Ajouter un lien à ${org}`} title={`Ajouter un lien à ${org}`}
                  onClick={() => setEdition({ ...VIDE, organisation: org, mode: 'lien' })} />
              </div>
              <ul className="liens">
                {liens.map((l) => (
                  <li key={l.id} className={l.actif ? '' : 'desactive'}>
                    <div className="lien-corps">
                      <div className="lien-titre">
                        <strong dir="auto">{l.titre}</strong>
                        <Badge>{SUJETS[l.sujet] ?? l.sujet}</Badge>
                        <Etat l={l} />
                      </div>
                      <a className="lien-url" href={l.url} target="_blank" rel="noopener noreferrer">{l.url}</a>
                      {l.lien_seul && <p className="petit" style={{ margin: '4px 0 0' }}>{l.lien_seul}</p>}
                      {l.actif && l.statut_lecture && l.statut_lecture !== 'ok' && l.erreur_lecture && (
                        <p className="petit" style={{ margin: '4px 0 0' }}>Dernière tentative{l.lu_le ? ` (${dateHeure(l.lu_le)})` : ''} : {l.erreur_lecture}</p>)}
                    </div>
                    <div className="lien-actions">
                      {l.actif && !l.lien_seul && <Bouton petit variante="discret" icone="moteur" aria-label={`Lire maintenant : ${l.titre}`}
                        title="Lire maintenant" disabled={!!relecture?.en_cours} onClick={() => relire({ urls: [l.url] }, 'Lecture de la page lancée…')} />}
                      {l.document_id && <Bouton petit variante="discret" icone="documents" aria-label={`Document lu : ${l.titre}`}
                        title="Document lu (versions, passages)" onClick={() => setDocOuvert(l.document_id)} />}
                      <Bouton petit variante="discret" icone="modifier" aria-label={`Modifier ${l.titre}`}
                        onClick={() => setEdition({ id: l.id, organisation: l.organisation, sujet: l.sujet, titre: l.titre, url: l.url,
                          lien_seul: l.lien_seul ?? '', note: l.note ?? '', mode: 'modifier' })} />
                      <Interrupteur actif={l.actif} libelle={`Lien ${l.titre} actif`} disabled={enCours === l.id} surChange={(v) => basculer(l, v)} />
                    </div>
                  </li>
                ))}
              </ul>
            </article>
          ))}
          {donnees && donnees.a_trouver.length > 0 && (
            <article className="carte">
              <div className="carte-tete"><h2 className="titre-carte">Encore à trouver</h2></div>
              <ul className="liste">
                {donnees.a_trouver.map((x, i) => <li key={i}><span className="point" /><span><strong>{x.organisation}</strong> · {x.note}</span></li>)}
              </ul>
            </article>
          )}
          <p className="note info"><Icone nom="info" taille={18} />Lire une page : la lire sur le site (robots.txt respecté, une page par
            seconde), extraire son texte, l'enregistrer en base et l'indexer si elle a changé. Une lecture en échec garde la dernière version.</p>
        </div>
      )}
      {edition && <FenetreLien edition={edition} organisations={[...parOrganisme.keys()]} surFermer={() => setEdition(null)}
        surEnregistre={() => { setEdition(null); recharger() }} />}
      <PanneauDocument id={docOuvert} surFermer={() => setDocOuvert(null)} surChange={recharger} />
    </>
  )
}

function FenetreLien({ edition, organisations, surFermer, surEnregistre }:
  { edition: Edition; organisations: string[]; surFermer: () => void; surEnregistre: () => void }) {
  const toast = useToast()
  const [v, setV] = useState(edition)
  const [charge, setCharge] = useState(false)
  const nouveau = edition.id === null
  const organismeConnu = edition.mode === 'organisme'
    && organisations.some((o) => o.toLowerCase() === v.organisation.trim().toLowerCase())
  const urlFausse = nouveau && !!v.url && !URL_OK.test(v.url.trim())
  const sujetFaux = !!v.sujet && !SUJET_OK.test(v.sujet)
  const pret = v.organisation.trim().length >= 2 && !organismeConnu && SUJET_OK.test(v.sujet) && v.titre.trim().length >= 2
    && (!nouveau || URL_OK.test(v.url.trim())) && (!v.lien_seul || v.lien_seul.trim().length >= 5)
  const enregistrer = async () => {
    setCharge(true)
    try {
      if (nouveau) await api.post('/liens', { organisation: v.organisation, sujet: v.sujet, titre: v.titre, url: v.url.trim(),
        lien_seul: v.lien_seul.trim() || null, note: v.note.trim() || null })
      else await api.patch(`/liens/${edition.id}`, { organisation: v.organisation, sujet: v.sujet, titre: v.titre, note: v.note.trim() || null })
      toast(edition.mode === 'organisme' ? 'Organisme ajouté avec son premier lien : lisez-le avec « Lire maintenant »'
        : nouveau ? 'Lien ajouté : lisez-le avec « Lire maintenant »' : 'Lien enregistré'); surEnregistre()
    } catch (e) { toast(messageErreur(e), true) } finally { setCharge(false) }
  }
  return (
    <Fenetre ouvert surFermer={surFermer}
      titre={edition.mode === 'organisme' ? 'Nouvel organisme' : nouveau ? `Nouveau lien · ${edition.organisation}` : 'Modifier le lien'}
      sousTitre={edition.mode === 'organisme' ? "Un organisme existe par ses pages : donnez son nom et l'adresse de sa première page."
        : nouveau ? 'Seules les pages listées ici sont lues.' : v.url}
      pied={<><Bouton variante="discret" onClick={surFermer}>Annuler</Bouton>
        <Bouton variante="primaire" charge={charge} disabled={!pret} onClick={enregistrer}>{nouveau ? 'Ajouter' : 'Enregistrer'}</Bouton></>}>
      {edition.mode === 'organisme' && (
        <div className="groupe">
          <label className="etiquette" htmlFor="li-org-nouveau">Nom de l'organisme</label>
          <input id="li-org-nouveau" className="champ" maxLength={80} autoFocus value={v.organisation} aria-invalid={organismeConnu}
            onChange={(e) => setV({ ...v, organisation: e.target.value })} placeholder="Ex. : CEPEX, ONTT…" />
          {organismeConnu && <p className="message-champ">Cet organisme existe déjà : ajoutez le lien depuis sa carte (icône +).</p>}
        </div>
      )}
      {nouveau && (
        <div className="groupe">
          <label className="etiquette" htmlFor="li-url">Adresse de la page</label>
          <input id="li-url" className="champ" type="url" maxLength={1000} autoFocus={edition.mode === 'lien'} value={v.url} aria-invalid={urlFausse}
            onChange={(e) => setV({ ...v, url: e.target.value })} placeholder="https://…" />
          {urlFausse && <p className="message-champ">L'adresse doit commencer par http:// ou https://</p>}
          <p className="aide">Elle ne change plus ensuite : pour une autre adresse, ajoutez un lien et désactivez l'ancien.</p>
        </div>
      )}
      <div className="deux-colonnes">
        {edition.mode === 'modifier' && (
          <div className="groupe">
            <label className="etiquette" htmlFor="li-org">Organisme</label>
            <input id="li-org" className="champ" list="li-orgs" maxLength={80} value={v.organisation}
              onChange={(e) => setV({ ...v, organisation: e.target.value })} />
            <datalist id="li-orgs">{organisations.map((o) => <option key={o} value={o} />)}</datalist>
          </div>
        )}
        <div className="groupe">
          <label className="etiquette" htmlFor="li-sujet">Sujet</label>
          <input id="li-sujet" className="champ code" list="li-sujets" maxLength={41} value={v.sujet} aria-invalid={sujetFaux}
            onChange={(e) => setV({ ...v, sujet: e.target.value.trim() })} />
          <datalist id="li-sujets">{Object.entries(SUJETS).map(([c, n]) => <option key={c} value={c}>{n}</option>)}</datalist>
        </div>
      </div>
      <div className="groupe">
        <label className="etiquette" htmlFor="li-titre">Titre</label>
        <input id="li-titre" className="champ" maxLength={300} value={v.titre} onChange={(e) => setV({ ...v, titre: e.target.value })} />
      </div>
      {nouveau && (
        <div className="groupe">
          <label className="etiquette" htmlFor="li-seul">Lien seul (facultatif)</label>
          <input id="li-seul" className="champ" maxLength={500} value={v.lien_seul} onChange={(e) => setV({ ...v, lien_seul: e.target.value })}
            placeholder="Raison : ex. la page contient des données personnelles" />
          <p className="aide">Rempli : le contenu ne sera jamais lu ni stocké ; Dalila donne seulement le lien.</p>
        </div>
      )}
      <div className="groupe">
        <label className="etiquette" htmlFor="li-note">Note (facultatif)</label>
        <textarea id="li-note" className="champ" maxLength={500} value={v.note} onChange={(e) => setV({ ...v, note: e.target.value })} />
      </div>
    </Fenetre>
  )
}

export function BandeauRelecture({ r }: { r: Relecture }) {
  const lecture = r.etapes?.lecture
  const imp = r.etapes?.import
  const idx = r.etapes?.indexation
  if (r.en_cours) return (
    <div className="note info bandeau" role="status"><span className="tourne" aria-hidden="true" />
      <span>Relecture en cours{r.tout ? ' (toutes les pages)' : r.urls?.length ? ` (${r.urls.length} page${r.urls.length > 1 ? 's' : ''})` : ''}
        {r.debut && ` depuis ${dateHeure(r.debut)}`} · lancée par {r.par}. Les pages sont lues une par seconde.</span></div>)
  if (!r.fin) return r.automatique ? <p className="note info bandeau"><Icone nom="info" taille={18} />Relecture automatique : prochaine le {dateHeure(r.prochaine)}.</p> : null
  return (
    <div className={`note ${r.ok ? 'info' : ''} bandeau`} role="status">
      <Icone nom={r.ok ? 'coche' : 'alerte'} taille={18} />
      <span>Dernière relecture le {dateHeure(r.fin)} ({r.par}) : {r.ok ? 'réussie' : `en échec — ${r.erreur}`}
        {lecture && ` · ${lecture.lus}/${lecture.liens} page${lecture.liens > 1 ? 's' : ''} lue${lecture.lus > 1 ? 's' : ''}`}
        {imp && ` · ${imp.versions_creees} nouvelle${imp.versions_creees > 1 ? 's' : ''} version${imp.versions_creees > 1 ? 's' : ''}, ${imp.redecoupees} redécoupée${imp.redecoupees > 1 ? 's' : ''}`}
        {idx && (idx.erreur ? ` · index non mis à jour (${idx.erreur})` : ` · ${idx.passages ?? 0} passage${(idx.passages ?? 0) > 1 ? 's' : ''} indexé${(idx.passages ?? 0) > 1 ? 's' : ''}`)}
        {r.automatique ? ` · prochaine relecture automatique le ${dateHeure(r.prochaine)}` : ' · relecture automatique désactivée (RELECTURE_AUTO)'}</span>
    </div>
  )
}
