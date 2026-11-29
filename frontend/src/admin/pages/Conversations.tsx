import { useEffect, useState, type ReactNode } from 'react'
import { api, messageErreur } from '../api'
import { naviguer, useChemin } from '../routeur'
import { Badge, Bouton, Chargement, dateHeure, Interrupteur, nombre, Segmente, useRessource, useToast, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'

/* ---------- types ---------- */

interface ConvLigne {
  id: string; titre: string | null; langue: string | null; cree_le: string; mise_a_jour_le: string
  visiteur_id: number | null; promoteur_id: number | null; promoteur_email: string | null; promoteur_nom: string | null
  messages: number; avis_positifs?: number; avis_negatifs?: number; commentaires?: number
}
interface Message {
  id: number; role: 'utilisateur' | 'dalila'; texte: string; langue: string | null; donnees_masquees: string[]
  outils: { outil: string; arguments: Record<string, unknown> }[]; sources: { titre?: string; url?: string; date?: string }[]
  a_confirmer: { texte: string; note: string }[]; controle_ok: boolean | null; duree_ms: number | null; modele: string | null; cree_le: string
  avis?: 1 | -1 | null; avis_raison?: string | null; avis_commentaire?: string | null
}
interface FicheIA {
  resume: string; besoin: string; secteur: string; stade: string; sentiment: string
  questions_sans_reponse: string[]; prochaine_action: string
}
interface ConvDetail extends Omit<ConvLigne, 'messages'> {
  messages: Message[]
  profil: { outils: Record<string, number>; criteres: Record<string, unknown[]>; besoins_non_couverts: string[] }
  fiche_ia: { fiche: FicheIA; messages_lus: number; modele: string; genere_par: string; genere_le: string; a_jour: boolean } | null
}
interface Promoteur {
  id: number; email: string; nom_affiche: string | null; actif: boolean; cree_le: string; derniere_connexion: string | null
  accord_version: string; desactive_par: string | null; desactive_le: string | null; conversations: number
  derniere_activite: string | null; sessions: number
}
interface Visiteur {
  id: number; cree_le: string; vu_le: string; promoteur_id: number | null; promoteur_email: string | null
  conversations: number; derniere_activite: string | null; effacement_le: string | null
}

/* Libellés des critères (noms des champs d'entrée des outils de Dalila) et des outils. */
const CRITERES: Record<string, string> = {
  activite: 'Activité', besoin: 'Besoin (ses mots)', question: 'Question', budget_max_dt: 'Budget maximum (DT)',
  investissement_dt: 'Investissement (DT)', gouvernorat: 'Gouvernorat', zone_nom: 'Zone', zone_id: 'Zone (code)',
  zone_ids: 'Zones (codes)', surface_min_m2: 'Surface minimum (m²)', surface_max_m2: 'Surface maximum (m²)',
  secteur: 'Secteur', service: 'Service AFI', parcours: 'Démarche', lot_id: 'Lot (id)', lot_ids: 'Lots (id)',
  numero: 'Numéro de lot', pres_de: 'Près de', distance_max_km: 'Distance maximum (km)', investisseur_etranger: 'Investisseur étranger',
  nombre_emplois: 'Emplois', surface_souhaitee_m2: 'Surface souhaitée (m²)', statuts: 'Statuts', categorie: 'Catégorie',
  profil: 'Profil (entretien)', stade: 'Stade (entretien)', besoin_terrain: 'Besoin de terrain', surface_m2: 'Surface (m²)',
  budget_terrain_dt: 'Budget terrain (DT)', proximite: 'Proximité', accompagnement: 'Appui recherché', diplome: 'Diplômé',
  emplois: 'Emplois', export: 'Export', rejets: 'Rejets', champs: 'Champs du formulaire',
}
const OUTILS_NOMS: Record<string, string> = {
  chercher_lots: 'Recherche de lots', details_lot: 'Fiche de lot', comparer_lots: 'Comparaison de lots', lots_proches: 'Lots proches',
  details_zone: 'Fiche de zone', avantages: 'Avantages', services_afi: 'Services AFI', demarche: 'Démarche AFI',
  guider_service: 'Guide de démarche', preparer_demande: 'Formulaire prérempli', regles_zone: 'Règles de zone',
  demarches_administratives: 'Démarches SICAD', connaissances_afi: 'Fiches AFI', noter_besoin: 'Besoin non couvert',
  poser_questions: 'Carte de questions', entretien: 'Entretien guidé',
}
const RAISONS_AVIS: Record<string, string> = { pas_compris: 'pas compris', information_fausse: 'information fausse', incomplete: 'incomplète', autre: 'autre' }
const STADES: Record<string, string> = { idee: 'Idée', etude: 'Étude', financement: 'Financement trouvé', pret: 'Prêt à démarrer', extension: 'Extension', inconnu: 'Inconnu' }
const SENTIMENTS: Record<string, string> = { satisfait: 'Satisfait', neutre: 'Neutre', hesitant: 'Hésitant', mecontent: 'Mécontent', inconnu: 'Inconnu' }
const LANGUES: Record<string, string> = { fr: 'Français', ar: 'Arabe', aeb: 'Tunisien', en: 'Anglais', de: 'Allemand', tr: 'Turc', arq: 'Algérien', ayl: 'Libyen' }
const ignoree = (k: string) => ['limite', 'tri', 'position', 'type', 'langue', 'uniquement_avec_lots_disponibles', 'point'].includes(k)

function Pagination({ total, page, parPage, surPage, unite }: { total: number; page: number; parPage: number; surPage: (p: number) => void; unite: string }) {
  const pages = Math.max(1, Math.ceil(total / parPage))
  return (
    <div className="pagination">
      <span className="petit">{nombre(total)} {unite}{total > 1 ? 's' : ''}{pages > 1 && ` · page ${page} sur ${pages}`}</span>
      {pages > 1 && <div style={{ display: 'flex', gap: 8 }}>
        <Bouton petit icone="gauche" aria-label="Page précédente" disabled={page <= 1} onClick={() => surPage(page - 1)} />
        <Bouton petit icone="droite" aria-label="Page suivante" disabled={page >= pages} onClick={() => surPage(page + 1)} />
      </div>}
    </div>
  )
}

/* ---------- Conversations ---------- */

export function PageConversations() {
  const { params } = useChemin()
  const id = params.get('id')
  return id ? <PageConversation id={id} /> : <ListeConversations />
}

function ListeConversations() {
  const { params } = useChemin()
  const promoteur = params.get('promoteur'), visiteur = params.get('visiteur')
  const [qui, setQui] = useState<'tous' | 'promoteurs' | 'visiteurs'>('tous')
  const [avis, setAvis] = useState<'' | 'negatifs' | 'commentaires'>('')
  const [q, setQ] = useState('')
  const [terme, setTerme] = useState('')
  const [page, setPage] = useState(1)
  useEffect(() => { const t = setTimeout(() => setTerme(q), 250); return () => clearTimeout(t) }, [q])
  const req = new URLSearchParams({ page: String(page), par_page: '25', qui })
  if (terme.trim()) req.set('q', terme.trim())
  if (avis) req.set('avis', avis)
  if (promoteur) req.set('promoteur', promoteur)
  if (visiteur) req.set('visiteur', visiteur)
  const liste = useRessource(() => api.get<{ conversations: ConvLigne[]; total: number; page: number; par_page: number; conservation_visiteurs_jours: number }>(
    `/conversations?${req}`), [req.toString()])
  const d = liste.donnees
  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Conversations</h1>
          <p className="sous-titre">Les échanges de la bulle Dalila du site, avec la fiche du besoin de chaque promoteur ou visiteur.
            Données personnelles retirées avant l'envoi au modèle et l'enregistrement.</p>
        </div>
      </div>
      {(promoteur || visiteur) && (
        <p className="note info"><Icone nom="info" taille={18} />Filtré sur {promoteur ? `le promoteur n° ${promoteur}` : `le visiteur n° ${visiteur}`} ·{' '}
          <a href="#" onClick={(e) => { e.preventDefault(); naviguer('/conversations') }}>tout afficher</a></p>
      )}
      <div className="onglets" role="tablist" aria-label="Qui">
        {([['tous', 'Toutes'], ['promoteurs', 'Promoteurs'], ['visiteurs', 'Visiteurs']] as const).map(([v, n]) => (
          <button key={v} type="button" role="tab" className="onglet" aria-selected={qui === v} onClick={() => { setQui(v); setPage(1) }}>{n}</button>
        ))}
      </div>
      <div className="carte">
        <div className="barre-outils">
          <form className="recherche" role="search" onSubmit={(e) => e.preventDefault()}>
            <Icone nom="recherche" />
            <input type="search" placeholder="Mot du message, titre, e-mail" aria-label="Rechercher une conversation" value={q}
              onChange={(e) => { setQ(e.target.value); setPage(1) }} />
          </form>
          <Segmente libelle="Avis" valeur={avis} surChange={(v) => { setAvis(v); setPage(1) }} options={[
            { valeur: '', libelle: 'Tous les avis' }, { valeur: 'negatifs', libelle: 'Avis négatif', icone: 'pouce_bas' },
            { valeur: 'commentaires', libelle: 'Avec commentaire', icone: 'commentaire' }]} />
        </div>
        {liste.charge && !d ? <Chargement lignes={6} /> : liste.erreur ? (
          <Vide icone="alerte" titre="Conversations indisponibles">{messageErreur(liste.erreur)}</Vide>
        ) : d && d.conversations.length === 0 ? (
          <Vide icone="question" titre="Aucune conversation">Elles arrivent quand un visiteur ou un promoteur écrit à Dalila sur le site.</Vide>
        ) : (
          <div className="tableau-conteneur" aria-busy={liste.charge}>
            <table className="tableau">
              <thead><tr><th>Conversation</th><th>Qui</th><th>Langue</th><th className="num">Messages</th><th>Avis</th><th>Dernier message</th></tr></thead>
              <tbody>
                {d?.conversations.map((x) => (
                  <tr key={x.id} className="cliquable" tabIndex={0} onClick={() => naviguer('/conversations', { id: x.id })}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); naviguer('/conversations', { id: x.id }) } }}>
                    <td className="cellule-titre" dir="auto">{x.titre ?? 'Sans message'}</td>
                    <td>{x.promoteur_id ? <Badge ton="info" long>{x.promoteur_nom ?? x.promoteur_email}</Badge> : <Badge>Visiteur n° {x.visiteur_id}</Badge>}</td>
                    <td className="petit">{x.langue ? LANGUES[x.langue] ?? x.langue : '—'}</td>
                    <td className="num">{nombre(x.messages)}</td>
                    <td className="petit">{(x.avis_positifs || x.avis_negatifs || x.commentaires) ? (
                      <span className="avis-ligne" aria-label={`${x.avis_positifs} utile, ${x.avis_negatifs} pas utile, ${x.commentaires} commentaire(s)`}>
                        {!!x.avis_positifs && <><Icone nom="pouce" taille={15} className="pos" />{x.avis_positifs}</>}
                        {!!x.avis_negatifs && <><Icone nom="pouce_bas" taille={15} className="neg" />{x.avis_negatifs}</>}
                        {!!x.commentaires && <><Icone nom="commentaire" taille={15} />{x.commentaires}</>}
                      </span>) : '—'}</td>
                    <td className="petit">{dateHeure(x.mise_a_jour_le)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {d && d.total > 0 && <Pagination total={d.total} page={page} parPage={d.par_page} surPage={setPage} unite="conversation" />}
      </div>
      {d && <p className="note info" style={{ marginTop: 16 }}><Icone nom="info" taille={18} />Conservation : conversations des visiteurs effacées
        {` ${d.conservation_visiteurs_jours} jours`} après leur dernier message ; celles des promoteurs gardées jusqu'à ce qu'ils les suppriment.</p>}
    </>
  )
}

function Profil({ p }: { p: ConvDetail['profil'] }) {
  const criteres = Object.entries(p.criteres).filter(([k]) => !ignoree(k))
  return (
    <section className="groupe">
      <h3 className="etiquette">Fiche du besoin</h3>
      {criteres.length === 0 && Object.keys(p.outils).length === 0 ? <p className="petit" style={{ margin: 0 }}>Aucun outil appelé : pas encore de besoin précis.</p> : (
        <>
          <dl className="champs-recus">
            {criteres.map(([k, v]) => (
              <div key={k} className="champ-recu"><dt>{CRITERES[k] ?? k}</dt><dd dir="auto">{v.map(String).join(' · ')}</dd></div>
            ))}
          </dl>
          <div className="badges" style={{ marginTop: 10 }}>
            {Object.entries(p.outils).map(([o, n]) => <Badge key={o}>{OUTILS_NOMS[o] ?? o}{n > 1 ? ` ×${n}` : ''}</Badge>)}
          </div>
          <p className="aide">D'après les recherches que Dalila a faites pour cette personne ; rien n'est déduit.</p>
        </>
      )}
      {p.besoins_non_couverts.length > 0 && (
        <>
          <h4 className="etiquette" style={{ marginTop: 14 }}>Questions sans réponse (notées par Dalila)</h4>
          <ul className="petit">{p.besoins_non_couverts.map((q) => <li key={q} dir="auto">{q}</li>)}</ul>
        </>
      )}
    </section>
  )
}

function FicheEstimee({ id, f, surMaj }: { id: string; f: ConvDetail['fiche_ia']; surMaj: (x: ConvDetail['fiche_ia']) => void }) {
  const toast = useToast()
  const [enCours, setEnCours] = useState(false)
  const generer = async () => {
    setEnCours(true)
    try {
      const r = await api.post<{ fiche: FicheIA; messages_lus: number; modele: string; a_jour: boolean }>(`/conversations/${id}/fiche`, {})
      surMaj({ ...r, genere_par: 'vous', genere_le: new Date().toISOString() })
    } catch (e) { toast(messageErreur(e), true) } finally { setEnCours(false) }
  }
  const x = f?.fiche
  return (
    <section className="groupe">
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <h3 className="etiquette">Fiche du promoteur <Badge ton="attention">Estimation de l'IA</Badge></h3>
        <Bouton petit variante={f ? 'discret' : undefined} icone="verifier" disabled={enCours} onClick={generer}>
          {enCours ? 'Génération…' : f ? 'Actualiser' : 'Générer'}</Bouton>
      </div>
      {!x ? <p className="petit" style={{ margin: 0 }}>Pas encore générée. Un clic envoie les messages (données personnelles déjà retirées) au modèle, une seule fois.</p> : (
        <>
          {!f!.a_jour && <p className="note"><Icone nom="alerte" taille={16} />De nouveaux messages sont arrivés depuis : actualisez si besoin.</p>}
          <p dir="auto" style={{ marginTop: 0 }}>{x.resume}</p>
          <dl className="champs-recus">
            <div className="champ-recu"><dt>Besoin</dt><dd dir="auto">{x.besoin}</dd></div>
            <div className="champ-recu"><dt>Secteur</dt><dd dir="auto">{x.secteur}</dd></div>
            <div className="champ-recu"><dt>Stade du projet</dt><dd>{STADES[x.stade] ?? x.stade}</dd></div>
            <div className="champ-recu"><dt>Sentiment</dt><dd>{SENTIMENTS[x.sentiment] ?? x.sentiment}</dd></div>
            <div className="champ-recu"><dt>Prochaine action</dt><dd dir="auto">{x.prochaine_action}</dd></div>
          </dl>
          {x.questions_sans_reponse.length > 0 && <>
            <h4 className="etiquette" style={{ marginTop: 14 }}>Questions restées sans réponse</h4>
            <ul className="petit">{x.questions_sans_reponse.map((q) => <li key={q} dir="auto">{q}</li>)}</ul>
          </>}
          <p className="aide">Estimée par {f!.modele} sur {f!.messages_lus} messages, le {dateHeure(f!.genere_le)} ({f!.genere_par}). À vérifier en lisant les échanges ;
            les questions citées sont recopiées des messages de la personne.</p>
        </>
      )}
    </section>
  )
}

/* ---------- Une conversation, présentée comme une discussion (demande du 29/11) ---------- */

interface QuestionCarte { code: string; type: string; libelle: string; choix: string[]; unite: string }

/** Balises de la bulle (mêmes formats que dalila-bulle.js) : [[QUESTION:code|type|libellé|choix;…|unité]],
 *  [[LOT:id:nom]], [[ZONE:id:nom]], [[CHOIX:texte]], [[PDF:url:libellé]], liens et **gras**. Le texte n'est jamais
 *  inséré comme du HTML : React l'échappe ; seuls les liens http(s) ou internes (/formulaire, /etude) sont cliquables. */
const MOTIF = /\[\[(LOT|ZONE|CHOIX|PDF):([^\]]*)\]\]|\[([^\]\n]{1,200})\]\((https?:\/\/[^\s)]+|\/(?:formulaire|etude)[^\s)]*)\)|(https?:\/\/[^\s<>"')\]]+|\/(?:formulaire|etude)[^\s<>"')\]]*)|\*\*([^*\n]{1,200})\*\*/g
const lienSur = (u: string) => (/^https?:\/\//.test(u) || /^\/(formulaire|etude)/.test(u) ? u : null)
const REPONSE_CARTE = /^\s*•\s*([a-z0-9 ]{2,30}?)\s*:\s*(.+)$/

function lireQuestion(corps: string): QuestionCarte | null {
  const p = corps.split('|')
  if (p.length !== 5 || !p[2].trim()) return null
  return { code: p[0], type: p[1], libelle: p[2], choix: p[3] ? p[3].split(';').filter(Boolean) : [], unite: p[4] }
}

function lireMessage(texte: string) {
  const questions: QuestionCarte[] = []
  const choix: string[] = []
  const sansCarte = texte.replace(/\[\[QUESTION:([^\]\n]*)\]\]/g, (_, c: string) => { const q = lireQuestion(c); if (q) questions.push(q); return '' }).trim()
  const noeuds: ReactNode[] = []
  let dernier = 0, n = 0
  for (const m of sansCarte.matchAll(MOTIF)) {
    if (m.index! > dernier) noeuds.push(sansCarte.slice(dernier, m.index))
    dernier = m.index! + m[0].length
    const k = `b${n++}`
    if (m[1] === 'CHOIX') choix.push(m[2])
    else if (m[1] === 'PDF') {
      const i = m[2].lastIndexOf(':'), url = i > 0 ? m[2].slice(0, i) : m[2], lib = i > 0 ? m[2].slice(i + 1) : 'PDF'
      const sur = lienSur(url)
      noeuds.push(sur ? <a key={k} href={sur} target="_blank" rel="noopener noreferrer">{lib}</a> : lib)
    } else if (m[1]) {
      const i = m[2].indexOf(':')
      noeuds.push(<span key={k} className="balise-objet" title={`${m[1] === 'LOT' ? 'Lot' : 'Zone'} n° ${m[2].slice(0, i)}`}>
        <Icone nom={m[1] === 'LOT' ? 'lots' : 'lieu'} taille={14} />{i >= 0 ? m[2].slice(i + 1) : m[2]}</span>)
    } else if (m[3]) {
      const sur = lienSur(m[4])
      noeuds.push(sur ? <a key={k} href={sur} target="_blank" rel="noopener noreferrer">{m[3]}</a> : m[3])
    } else if (m[5]) {
      noeuds.push(<a key={k} href={m[5]} target="_blank" rel="noopener noreferrer">{m[5]}</a>)
    } else if (m[6]) noeuds.push(<strong key={k}>{m[6]}</strong>)
  }
  if (dernier < sansCarte.length) noeuds.push(sansCarte.slice(dernier))
  return { noeuds, choix, questions }
}

/** Message de l'investisseur fait seulement de lignes « • code : valeur » (réponses à une carte). */
function reponsesCarte(texte: string): [string, string][] | null {
  const lignes = texte.split('\n').filter((l) => l.trim())
  const lues = lignes.map((l) => l.match(REPONSE_CARTE))
  return lues.length > 0 && lues.every(Boolean) ? lues.map((m) => [m![1].replace(/ /g, '_'), m![2]]) : null
}

function Bulle({ m, libelles, details }: { m: Message; libelles: Record<string, string>; details: boolean }) {
  const dalila = m.role === 'dalila'
  const carte = dalila ? null : reponsesCarte(m.texte)
  const { noeuds, choix, questions } = carte ? { noeuds: [], choix: [], questions: [] } : lireMessage(m.texte)
  const heure = new Date(m.cree_le).toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' })
  return (
    <li className={`fil-message ${dalila ? 'dalila' : 'investisseur'}`}>
      {dalila && <img className="fil-avatar" src="/afi/dalila-avatar.png" alt="" width={34} height={34}
        onError={(e) => { e.currentTarget.style.visibility = 'hidden' }} />}
      <div className="fil-corps">
        <div className="fil-bulle">
          {carte ? (
            <dl className="fil-reponses">
              {carte.map(([code, v]) => <div key={code}><dt>{libelles[code] ?? CRITERES[code] ?? code.replace(/_/g, ' ')}</dt><dd dir="auto">{v}</dd></div>)}
            </dl>
          ) : noeuds.length > 0 && <p dir="auto">{noeuds}</p>}
          {choix.length > 0 && <div className="fil-choix">{choix.map((c) => <span key={c} className="fil-pastille" dir="auto">{c}</span>)}</div>}
          {questions.length > 0 && (
            <div className="fil-carte" aria-label="Carte de questions envoyée">
              <div className="fil-carte-titre"><Icone nom="question" taille={16} />Carte de questions ({questions.length})</div>
              <ol>
                {questions.map((q) => (
                  <li key={q.code}>
                    <span dir="auto">{q.libelle}</span>
                    {q.choix.length > 0
                      ? <div className="fil-choix">{q.choix.map((c) => <span key={c} className="fil-pastille" dir="auto">{c}</span>)}</div>
                      : <div className="fil-champ">{q.type === 'nombre' ? `Nombre${q.unite ? ` (${q.unite})` : ''}` : 'Réponse libre'}</div>}
                  </li>
                ))}
              </ol>
            </div>
          )}
        </div>
        <div className="fil-meta">
          <span title={dateHeure(m.cree_le)}>{heure}</span>
          {m.donnees_masquees.length > 0 && <Badge ton="attention" icone="alerte">Données retirées : {m.donnees_masquees.join(', ')}</Badge>}
          {m.controle_ok === false && <Badge ton="erreur" icone="alerte">Contrôle des chiffres : écart</Badge>}
          {dalila && m.avis && <span className={`fil-avis ${m.avis === 1 ? 'positif' : 'negatif'}`}>
            <Icone nom={m.avis === 1 ? 'pouce' : 'pouce_bas'} taille={14} />{m.avis === 1 ? 'Utile' : `Pas utile${m.avis_raison ? ` · ${RAISONS_AVIS[m.avis_raison] ?? m.avis_raison}` : ''}`}</span>}
          {details && dalila && <span>{[m.modele, m.duree_ms ? `${(m.duree_ms / 1000).toFixed(1)} s` : null,
            m.outils.length ? `Outils : ${m.outils.map((o) => OUTILS_NOMS[o.outil] ?? o.outil).join(', ')}` : 'Aucun outil'].filter(Boolean).join(' · ')}</span>}
        </div>
        {dalila && m.avis_commentaire && <p className="fil-commentaire" dir="auto"><Icone nom="commentaire" taille={14} /> {m.avis_commentaire}</p>}
        {details && m.sources.length > 0 && <p className="fil-sources">Sources : {m.sources.map((x, i) => {
          const sur = x.url ? lienSur(x.url) : null
          return <span key={i}>{i > 0 && ' · '}{sur ? <a href={sur} target="_blank" rel="noopener noreferrer">{x.titre ?? x.url}</a> : x.titre}</span>
        })}</p>}
      </div>
    </li>
  )
}

function PageConversation({ id }: { id: string }) {
  const [d, setD] = useState<ConvDetail | null>(null)
  const [erreur, setErreur] = useState<unknown>(null)
  const [details, setDetails] = useState(false)
  useEffect(() => {
    let vivant = true
    setD(null); setErreur(null)
    api.get<ConvDetail>(`/conversations/${id}`).then((x) => vivant && setD(x), (e) => vivant && setErreur(e))
    return () => { vivant = false }
  }, [id])
  const retour = () => (history.length > 1 ? history.back() : naviguer('/conversations'))
  // Libellés des questions posées par carte : la réponse « • code : valeur » s'affiche avec sa question.
  const libelles: Record<string, string> = {}
  d?.messages.forEach((m) => { if (m.role === 'dalila') lireMessage(m.texte).questions.forEach((q) => { libelles[q.code] = q.libelle }) })
  return (
    <>
      <div className="entete-page">
        <div style={{ minWidth: 0 }}>
          <Bouton variante="discret" petit icone="gauche" onClick={retour}>Conversations</Bouton>
          <h1 className="titre-page" dir="auto" style={{ marginTop: 8 }}>{d?.titre ?? 'Conversation'}</h1>
          {d && <p className="sous-titre">{d.promoteur_id ? <>Promoteur : {d.promoteur_nom ? `${d.promoteur_nom} · ` : ''}{d.promoteur_email}</> : <>Visiteur n° {d.visiteur_id}</>}
            {' '}· commencée le {dateHeure(d.cree_le)} · {nombre(d.messages.length)} message{d.messages.length > 1 ? 's' : ''}</p>}
        </div>
        {d && <label className="interrupteur-libelle"><Interrupteur actif={details} surChange={setDetails} libelle="Détails techniques" />Détails techniques</label>}
      </div>
      {erreur ? <div className="carte"><Vide icone="alerte" titre="Conversation indisponible">{messageErreur(erreur)}</Vide></div>
        : !d ? <div className="carte"><Chargement lignes={8} /></div> : (
        <div className="conversation-page">
          <section className="carte fil" aria-label="Échanges">
            {d.messages.length === 0 ? <Vide icone="conversations" titre="Aucun message">La conversation est vide.</Vide> : (
              <ol className="fil-liste">
                {d.messages.map((m) => <Bulle key={m.id} m={m} libelles={libelles} details={details} />)}
              </ol>
            )}
          </section>
          <section className="conversation-fiches" aria-label="Fiches">
            <div className="carte"><Profil p={d.profil} /></div>
            <div className="carte"><FicheEstimee id={d.id} f={d.fiche_ia} surMaj={(x) => setD({ ...d, fiche_ia: x })} /></div>
          </section>
        </div>
      )}
    </>
  )
}

/* ---------- Promoteurs ---------- */

export function PagePromoteurs() {
  const toast = useToast()
  const [q, setQ] = useState('')
  const [terme, setTerme] = useState('')
  const [page, setPage] = useState(1)
  const [enCours, setEnCours] = useState<number | null>(null)
  useEffect(() => { const t = setTimeout(() => setTerme(q), 250); return () => clearTimeout(t) }, [q])
  const req = new URLSearchParams({ page: String(page), par_page: '25' })
  if (terme.trim()) req.set('q', terme.trim())
  const liste = useRessource(() => api.get<{ promoteurs: Promoteur[]; total: number; par_page: number }>(`/promoteurs?${req}`), [req.toString()])
  const d = liste.donnees
  const basculer = async (p: Promoteur, actif: boolean) => {
    setEnCours(p.id)
    try {
      await api.patch(`/promoteurs/${p.id}`, { actif })
      toast(actif ? 'Compte réactivé' : 'Compte désactivé : il ne peut plus se connecter, ses sessions sont fermées')
      liste.recharger()
    } catch (e) { toast(messageErreur(e), true) } finally { setEnCours(null) }
  }
  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Promoteurs</h1>
          <p className="sous-titre">Comptes créés dans la bulle Dalila (e-mail et mot de passe). Un compte se désactive, il ne se supprime pas.</p>
        </div>
      </div>
      <div className="carte">
        <div className="barre-outils">
          <form className="recherche" role="search" onSubmit={(e) => e.preventDefault()}>
            <Icone nom="recherche" />
            <input type="search" placeholder="E-mail ou nom" aria-label="Rechercher un promoteur" value={q} onChange={(e) => { setQ(e.target.value); setPage(1) }} />
          </form>
        </div>
        {liste.charge && !d ? <Chargement lignes={6} /> : liste.erreur ? (
          <Vide icone="alerte" titre="Promoteurs indisponibles">{messageErreur(liste.erreur)}</Vide>
        ) : d && d.promoteurs.length === 0 ? <Vide icone="question" titre="Aucun promoteur">Les comptes se créent dans la bulle du site.</Vide> : (
          <div className="tableau-conteneur" aria-busy={liste.charge}>
            <table className="tableau">
              <thead><tr><th>Promoteur</th><th className="num">Conversations</th><th>Dernière activité</th><th>Inscrit le</th><th>Connecté</th><th>Actif</th></tr></thead>
              <tbody>
                {d?.promoteurs.map((p) => (
                  <tr key={p.id} className={p.actif ? '' : 'desactive'}>
                    <td className="cellule-titre">{p.nom_affiche ?? p.email}<span>{p.nom_affiche ? p.email : `n° ${p.id}`}
                      {!p.actif && <> · désactivé par {p.desactive_par} le {dateHeure(p.desactive_le)}</>}</span></td>
                    <td className="num">{p.conversations > 0
                      ? <a href="#" onClick={(e) => { e.preventDefault(); naviguer('/conversations', { promoteur: String(p.id) }) }}>{nombre(p.conversations)}</a>
                      : '0'}</td>
                    <td className="petit">{p.derniere_activite ? dateHeure(p.derniere_activite) : '—'}</td>
                    <td className="petit">{dateHeure(p.cree_le)}</td>
                    <td>{p.sessions > 0 ? <Badge ton="ok">En ligne</Badge> : <span className="petit">{p.derniere_connexion ? dateHeure(p.derniere_connexion) : '—'}</span>}</td>
                    <td><Interrupteur actif={p.actif} libelle={`Compte ${p.email} actif`} disabled={enCours === p.id} surChange={(v) => basculer(p, v)} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {d && d.total > 0 && <Pagination total={d.total} page={page} parPage={d.par_page} surPage={setPage} unite="promoteur" />}
      </div>
    </>
  )
}

/* ---------- Visiteurs ---------- */

export function PageVisiteurs() {
  const [page, setPage] = useState(1)
  const liste = useRessource(() => api.get<{ visiteurs: Visiteur[]; total: number; par_page: number; conservation_visiteurs_jours: number }>(
    `/visiteurs?page=${page}&par_page=25`), [page])
  const d = liste.donnees
  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Visiteurs</h1>
          <p className="sous-titre">Navigateurs sans compte qui ont écrit à Dalila (identifiant anonyme, aucun nom).
            {d && ` Leurs conversations sont effacées ${d.conservation_visiteurs_jours} jours après le dernier message.`}</p>
        </div>
      </div>
      <div className="carte">
        {liste.charge && !d ? <Chargement lignes={6} /> : liste.erreur ? (
          <Vide icone="alerte" titre="Visiteurs indisponibles">{messageErreur(liste.erreur)}</Vide>
        ) : d && d.visiteurs.length === 0 ? <Vide icone="question" titre="Aucun visiteur" /> : (
          <div className="tableau-conteneur" aria-busy={liste.charge}>
            <table className="tableau">
              <thead><tr><th>Visiteur</th><th className="num">Conversations</th><th>Dernier message</th><th>Effacement prévu</th><th>Premier passage</th></tr></thead>
              <tbody>
                {d?.visiteurs.map((v) => (
                  <tr key={v.id}>
                    <td className="cellule-titre">Visiteur n° {v.id}
                      {v.promoteur_email && <span>A créé un compte ou s'est connecté : {v.promoteur_email}</span>}</td>
                    <td className="num">{v.conversations > 0
                      ? <a href="#" onClick={(e) => { e.preventDefault(); naviguer('/conversations', { visiteur: String(v.id) }) }}>{nombre(v.conversations)}</a>
                      : '0'}</td>
                    <td className="petit">{v.derniere_activite ? dateHeure(v.derniere_activite) : '—'}</td>
                    <td className="petit">{v.effacement_le ? dateHeure(v.effacement_le) : '—'}</td>
                    <td className="petit">{dateHeure(v.cree_le)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {d && d.total > 0 && <Pagination total={d.total} page={page} parPage={d.par_page} surPage={setPage} unite="visiteur" />}
      </div>
    </>
  )
}
