import { useEffect, useState } from 'react'
import { api, messageErreur } from '../api'
import { naviguer, useChemin } from '../routeur'
import { Badge, Bouton, Chargement, dateHeure, Fenetre, Interrupteur, nombre, useRessource, useToast, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'

/* ---------- types ---------- */

interface ConvLigne {
  id: string; titre: string | null; langue: string | null; cree_le: string; mise_a_jour_le: string
  visiteur_id: number | null; promoteur_id: number | null; promoteur_email: string | null; promoteur_nom: string | null
  messages: number
}
interface Message {
  id: number; role: 'utilisateur' | 'dalila'; texte: string; langue: string | null; donnees_masquees: string[]
  outils: { outil: string; arguments: Record<string, unknown> }[]; sources: { titre?: string; url?: string; date?: string }[]
  a_confirmer: { texte: string; note: string }[]; controle_ok: boolean | null; duree_ms: number | null; modele: string | null; cree_le: string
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
  const promoteur = params.get('promoteur'), visiteur = params.get('visiteur')
  const [qui, setQui] = useState<'tous' | 'promoteurs' | 'visiteurs'>('tous')
  const [q, setQ] = useState('')
  const [terme, setTerme] = useState('')
  const [page, setPage] = useState(1)
  const [ouverte, setOuverte] = useState<string | null>(null)
  useEffect(() => { const t = setTimeout(() => setTerme(q), 250); return () => clearTimeout(t) }, [q])
  const req = new URLSearchParams({ page: String(page), par_page: '25', qui })
  if (terme.trim()) req.set('q', terme.trim())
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
        </div>
        {liste.charge && !d ? <Chargement lignes={6} /> : liste.erreur ? (
          <Vide icone="alerte" titre="Conversations indisponibles">{messageErreur(liste.erreur)}</Vide>
        ) : d && d.conversations.length === 0 ? (
          <Vide icone="question" titre="Aucune conversation">Elles arrivent quand un visiteur ou un promoteur écrit à Dalila sur le site.</Vide>
        ) : (
          <div className="tableau-conteneur" aria-busy={liste.charge}>
            <table className="tableau">
              <thead><tr><th>Conversation</th><th>Qui</th><th>Langue</th><th className="num">Messages</th><th>Dernier message</th></tr></thead>
              <tbody>
                {d?.conversations.map((x) => (
                  <tr key={x.id} className="cliquable" tabIndex={0} onClick={() => setOuverte(x.id)}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOuverte(x.id) } }}>
                    <td className="cellule-titre" dir="auto">{x.titre ?? 'Sans message'}</td>
                    <td>{x.promoteur_id ? <Badge ton="info" long>{x.promoteur_nom ?? x.promoteur_email}</Badge> : <Badge>Visiteur n° {x.visiteur_id}</Badge>}</td>
                    <td className="petit">{x.langue ? LANGUES[x.langue] ?? x.langue : '—'}</td>
                    <td className="num">{nombre(x.messages)}</td>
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
      <PanneauConversation id={ouverte} surFermer={() => setOuverte(null)} />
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

function PanneauConversation({ id, surFermer }: { id: string | null; surFermer: () => void }) {
  const toast = useToast()
  const [d, setD] = useState<ConvDetail | null>(null)
  useEffect(() => {
    if (id === null) return
    let vivant = true
    setD(null)
    api.get<ConvDetail>(`/conversations/${id}`).then((x) => vivant && setD(x), (e) => { if (vivant) { toast(messageErreur(e), true); surFermer() } })
    return () => { vivant = false }
  }, [id]) // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Fenetre panneau ouvert={id !== null} surFermer={surFermer} titre={d?.titre ?? 'Conversation'}
      sousTitre={d ? <>{d.promoteur_id ? `Promoteur : ${d.promoteur_nom ? `${d.promoteur_nom} · ` : ''}${d.promoteur_email}` : `Visiteur n° ${d.visiteur_id}`} · {dateHeure(d.cree_le)}</> : undefined}
      pied={<Bouton variante="discret" onClick={surFermer}>Fermer</Bouton>}>
      {!d ? <Chargement lignes={8} /> : (
        <>
          <Profil p={d.profil} />
          <FicheEstimee id={d.id} f={d.fiche_ia} surMaj={(x) => setD({ ...d, fiche_ia: x })} />
          <section className="groupe">
            <h3 className="etiquette">Échanges</h3>
            <ol className="echanges">
              {d.messages.map((m) => (
                <li key={m.id} className={`echange ${m.role}`}>
                  <div className="echange-tete">
                    <strong>{m.role === 'utilisateur' ? 'Investisseur' : 'Dalila'}</strong>
                    <span className="petit">{dateHeure(m.cree_le)}{m.duree_ms ? ` · ${(m.duree_ms / 1000).toFixed(1)} s` : ''}{m.modele ? ` · ${m.modele}` : ''}</span>
                    {m.donnees_masquees.length > 0 && <Badge ton="attention" icone="alerte">Données retirées : {m.donnees_masquees.join(', ')}</Badge>}
                    {m.controle_ok === false && <Badge ton="erreur" icone="alerte">Contrôle des chiffres : écart</Badge>}
                  </div>
                  <p dir="auto">{m.texte}</p>
                  {m.sources.length > 0 && <p className="petit">Sources : {m.sources.map((s) => s.titre).filter(Boolean).join(' · ')}</p>}
                </li>
              ))}
            </ol>
          </section>
        </>
      )}
    </Fenetre>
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
