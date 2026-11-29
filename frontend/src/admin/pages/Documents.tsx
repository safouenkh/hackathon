import { useEffect, useRef, useState, type DragEvent } from 'react'
import { api, deposer, messageErreur } from '../api'
import { naviguer, useChemin } from '../routeur'
import type { Categorie, Depose, Document, DocumentDetail, LectureOcr } from '../types'
import {
  Badge, Bouton, Chargement, dateCourte, dateHeure, Fenetre, nombre, Selecteur, useRessource, useToast, Vide,
} from '../ui/composants'
import { Icone } from '../ui/Icone'
import { LANGUES, OUTILS, SANS_TEXTE, TYPES } from './libelles'

interface Liste {
  documents: Document[]; total: number; page: number; par_page: number; types: string[]; organisations: string[]
  types_categorie: string[]; par_organisation: { organisation: string; documents: number }[]
}
type Etat = 'tous' | 'actifs' | 'desactives'

/** Outil de Dalila qui lit les cahiers des charges : la catégorie de cette page est celle qui le porte (en base). */
const OUTIL_CAHIERS = 'regles_zone'

const lienSur = (u: string | null) => (u && /^https?:\/\//i.test(u) ? u : null)
const taille = (o: number) => (o < 1024 ? `${o} o` : o < 1048576 ? `${(o / 1024).toFixed(0)} Ko` : `${(o / 1048576).toFixed(1)} Mo`)

export function PageDocuments() {
  const { params } = useChemin()
  const [q, setQ] = useState(params.get('q') ?? '')
  const [etat, setEtat] = useState<Etat>('tous')
  const [page, setPage] = useState(1)
  const [ouvert, setOuvert] = useState<number | null>(null)
  const [creation, setCreation] = useState(false)
  useEffect(() => { setQ(params.get('q') ?? ''); setPage(1) }, [params])
  const [terme, setTerme] = useState(q)
  useEffect(() => { const t = setTimeout(() => setTerme(q), 220); return () => clearTimeout(t) }, [q])

  const cats = useRessource(() => api.get<{ categories: Categorie[] }>('/categories'), [])
  const categorie = cats.donnees?.categories.find((k) => k.actif && k.outils.includes(OUTIL_CAHIERS))
  const requete = new URLSearchParams({ page: String(page), par_page: '25', etat })
  if (terme.trim()) requete.set('q', terme.trim())
  if (categorie) requete.set('categorie', categorie.code)
  const liste = useRessource(() => (categorie ? api.get<Liste>(`/documents?${requete}`) : Promise.resolve(null)),
    [requete.toString(), categorie?.code ?? ''])
  const pages = liste.donnees ? Math.max(1, Math.ceil(liste.donnees.total / liste.donnees.par_page)) : 1

  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Cahiers des charges</h1>
          <p className="sous-titre">Les cahiers des charges des zones industrielles, lus par Dalila pour les règles de chaque zone.</p>
        </div>
        <Bouton variante="primaire" icone="plus" disabled={!categorie} onClick={() => setCreation(true)}>Nouveau cahier des charges</Bouton>
      </div>

      <div className="carte">
        <div className="barre-outils">
          <form className="recherche" role="search" onSubmit={(e) => e.preventDefault()}>
            <Icone nom="recherche" />
            <input type="search" placeholder="Titre ou zone" aria-label="Filtrer par titre" value={q}
              onChange={(e) => { setQ(e.target.value); setPage(1) }} />
          </form>
          <Selecteur libelle="État" vide="Actifs et désactivés" valeur={etat} surChange={(v) => { setEtat(v as Etat); setPage(1) }}
            options={[{ valeur: 'tous', libelle: 'Actifs et désactivés' }, { valeur: 'actifs', libelle: 'Actifs' },
              { valeur: 'desactives', libelle: 'Désactivés' }]} />
        </div>

        {cats.charge && !cats.donnees || liste.charge && !liste.donnees ? <Chargement lignes={8} /> : cats.erreur || liste.erreur ? (
          <Vide icone="alerte" titre="Liste indisponible">{messageErreur(cats.erreur ?? liste.erreur)}</Vide>
        ) : !categorie ? (
          <Vide icone="alerte" titre="Aucune catégorie lue par l'outil des règles de zone">
            Sans elle, Dalila ne lit aucun cahier des charges.</Vide>
        ) : liste.donnees && liste.donnees.documents.length === 0 ? (
          <Vide icone="recherche" titre="Aucun cahier des charges">Essayez un autre mot, retirez un filtre, ou ajoutez un cahier.</Vide>
        ) : (
          <div className="tableau-conteneur" aria-busy={liste.charge}>
            <table className="tableau">
              <thead><tr><th>Cahier des charges</th><th className="num">Zone</th><th className="num">Passages</th>
                <th>Collecté</th><th><span className="masque-visuel">Lien de la source</span></th></tr></thead>
              <tbody>
                {liste.donnees?.documents.map((d) => {
                  const lien = lienSur(d.source_url)
                  return (
                    <tr key={d.id} className={`cliquable ${d.actif ? '' : 'desactive'}`} tabIndex={0} onClick={() => setOuvert(d.id)}
                      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOuvert(d.id) } }}>
                      <td className="cellule-titre" dir="auto">{d.titre}
                        <span>{d.organisation}{!d.actif && <> · <Badge ton="attention">Désactivé</Badge></>}
                          {d.versions === 0 && <> · <Badge ton="attention" icone="alerte">Sans fichier</Badge></>}</span></td>
                      <td className="num code">{d.zone_id ?? '—'}</td>
                      <td className="num">{nombre(d.passages)}</td>
                      <td className="petit">{dateCourte(d.collecte_le)}</td>
                      <td>{lien && <a className="bouton discret petit-b icone" href={lien} target="_blank" rel="noopener noreferrer"
                        aria-label={`Ouvrir la source : ${d.titre}`} title={lien} onClick={(e) => e.stopPropagation()}>
                        <Icone nom="externe" taille={18} /></a>}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {liste.donnees && (
          <div className="pagination">
            <span className="petit">{nombre(liste.donnees.total)} cahier{liste.donnees.total > 1 ? 's' : ''} des charges{pages > 1 && ` · page ${page} sur ${pages}`}</span>
            {pages > 1 && <div style={{ display: 'flex', gap: 8 }}>
              <Bouton petit icone="gauche" aria-label="Page précédente" disabled={page <= 1} onClick={() => setPage(page - 1)} />
              <Bouton petit icone="droite" aria-label="Page suivante" disabled={page >= pages} onClick={() => setPage(page + 1)} />
            </div>}
          </div>
        )}
      </div>
      <PanneauDocument id={ouvert} surFermer={() => setOuvert(null)} surChange={liste.recharger} />
      {creation && categorie && liste.donnees && <FenetreNouveau categorie={categorie} types={liste.donnees.types_categorie}
        organisations={liste.donnees.par_organisation.map((o) => o.organisation)}
        surFermer={() => setCreation(false)} surCree={(id) => { setCreation(false); liste.recharger(); setOuvert(id) }} />}
    </>
  )
}

/* ---------- Nouveau cahier des charges ---------- */

function FenetreNouveau({ categorie, types, organisations, surFermer, surCree }:
  { categorie: Categorie; types: string[]; organisations: string[]; surFermer: () => void; surCree: (id: number) => void }) {
  const toast = useToast()
  // Type et organisme : ceux des cahiers déjà en base (le plus fréquent d'abord), modifiables.
  const [v, setV] = useState({ titre: '', type: types[0] ?? '', organisation: organisations[0] ?? '', url: '', langue: 'fr', zone_id: '' })
  const [charge, setCharge] = useState(false)
  const urlFausse = !!v.url.trim() && !/^https?:\/\/[^\s<>"]+$/.test(v.url.trim())
  const zoneFausse = !!v.zone_id && !/^\d{1,10}$/.test(v.zone_id)
  const pret = v.titre.trim().length >= 3 && v.type && v.organisation.trim().length >= 2 && !urlFausse
    && /^\d{1,10}$/.test(v.zone_id)
  const creer = async () => {
    setCharge(true)
    try {
      const d = await api.post<Document>('/documents', { titre: v.titre, type: v.type, organisation: v.organisation,
        url: v.url.trim() || null, langue: v.langue || null, zone_id: Number(v.zone_id), categories: [categorie.code] })
      toast('Cahier des charges créé : déposez maintenant son fichier'); surCree(d.id)
    } catch (e) { toast(messageErreur(e), true) } finally { setCharge(false) }
  }
  return (
    <Fenetre ouvert surFermer={surFermer} titre="Nouveau cahier des charges"
      sousTitre="Le fichier (PDF) se dépose juste après, dans la fiche du cahier."
      pied={<><Bouton variante="discret" onClick={surFermer}>Annuler</Bouton>
        <Bouton variante="primaire" charge={charge} disabled={!pret} onClick={creer}>Créer</Bouton></>}>
      <div className="groupe">
        <label className="etiquette" htmlFor="nd-titre">Titre</label>
        <input id="nd-titre" className="champ" maxLength={300} autoFocus value={v.titre} onChange={(e) => setV({ ...v, titre: e.target.value })}
          placeholder="Ex. : Cahier des charges de la zone industrielle de …" />
      </div>
      <div className="deux-colonnes">
        <div className="groupe">
          <label className="etiquette" htmlFor="nd-zone">Code de la zone industrielle</label>
          <input id="nd-zone" className="champ" inputMode="numeric" maxLength={10} value={v.zone_id} aria-invalid={zoneFausse}
            onChange={(e) => setV({ ...v, zone_id: e.target.value.trim() })} placeholder="Ex. : 931803" />
          {zoneFausse && <p className="message-champ">Chiffres seulement (code de la zone dans la base AFI).</p>}
        </div>
        <div className="groupe">
          <span className="etiquette">Langue</span>
          <Selecteur libelle="Langue" vide="Non précisée" valeur={v.langue} surChange={(l) => setV({ ...v, langue: l })}
            options={[{ valeur: '', libelle: 'Non précisée' }, ...Object.entries(LANGUES).map(([c, l]) => ({ valeur: c, libelle: l }))]} />
        </div>
      </div>
      <div className="deux-colonnes">
        <div className="groupe">
          <label className="etiquette" htmlFor="nd-org">Organisme</label>
          <input id="nd-org" className="champ" list="nd-orgs" maxLength={80} value={v.organisation}
            onChange={(e) => setV({ ...v, organisation: e.target.value })} />
          <datalist id="nd-orgs">{organisations.map((o) => <option key={o} value={o} />)}</datalist>
        </div>
        <div className="groupe">
          <span className="etiquette">Type</span>
          <Selecteur libelle="Type" vide="Choisir un type" valeur={v.type} surChange={(t) => setV({ ...v, type: t })}
            options={types.map((t) => ({ valeur: t, libelle: TYPES[t] ?? t }))} />
        </div>
      </div>
      <div className="groupe">
        <label className="etiquette" htmlFor="nd-url">Lien de la source (facultatif)</label>
        <input id="nd-url" className="champ" type="url" maxLength={1000} value={v.url} aria-invalid={urlFausse}
          onChange={(e) => setV({ ...v, url: e.target.value })} placeholder="https://…" />
        {urlFausse && <p className="message-champ">Le lien doit commencer par http:// ou https://</p>}
      </div>
      <p className="aide"><Icone nom="info" taille={14} /> Rangé dans « {categorie.nom} » : Dalila le lit pour les règles de la zone,
        une fois le fichier déposé et indexé.</p>
    </Fenetre>
  )
}

/* ---------- Fiche d'un document : informations, catégories, fichiers, versions, état ---------- */

export function PanneauDocument({ id, surFermer, surChange }:
  { id: number | null; surFermer: () => void; surChange: () => void }) {
  const toast = useToast()
  const [doc, setDoc] = useState<DocumentDetail | null>(null)
  const [infos, setInfos] = useState({ titre: '', langue: '', zone_id: '' })
  const [action, setAction] = useState('')
  const [progres, setProgres] = useState<number | null>(null)
  const [confirme, setConfirme] = useState(false)
  const [survol, setSurvol] = useState(false)
  const champFichier = useRef<HTMLInputElement>(null)
  const suivi = useRef<number | undefined>(undefined)

  const recevoir = (d: DocumentDetail) => {
    setDoc(d); setConfirme(false)
    setInfos({ titre: d.titre, langue: d.langue ?? '', zone_id: d.zone_id ? String(d.zone_id) : '' })
  }
  const relire = (docId: number) => api.get<DocumentDetail>(`/documents/${docId}`).then(recevoir)
  useEffect(() => {
    window.clearTimeout(suivi.current)
    if (id === null) return
    setDoc(null)
    relire(id).catch((e) => { toast(messageErreur(e), true); surFermer() })
  }, [id]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => window.clearTimeout(suivi.current), [])

  // Indexation en arrière-plan : la fiche est relue jusqu'à la fin (2 minutes au plus).
  const suivre = (docId: number, essais = 60) => {
    suivi.current = window.setTimeout(async () => {
      try {
        const d = await api.get<DocumentDetail>(`/documents/${docId}`)
        recevoir(d)
        const r = d.indexations[0]
        if (r?.status === 'en_cours' && essais > 0) suivre(docId, essais - 1)
        else if (r?.status === 'reussi') { toast(`Indexé : ${r.counts.passages ?? 0} passages lisibles par Dalila`); surChange() }
        else if (r?.status === 'echec') toast(`Indexation échouée : ${r.error ?? 'erreur inconnue'}`, true)
      } catch { /* nouvel essai au prochain tour */ if (essais > 0) suivre(docId, essais - 1) }
    }, 2000)
  }

  const zoneFausse = !!infos.zone_id && !/^\d{1,10}$/.test(infos.zone_id)
  const infosChangees = doc && (infos.titre.trim() !== doc.titre || (infos.langue || null) !== doc.langue
    || (infos.zone_id ? Number(infos.zone_id) : null) !== doc.zone_id)

  const executer = async (quoi: string, f: () => Promise<unknown>, message?: string) => {
    if (!doc) return
    setAction(quoi)
    try { await f(); if (message) toast(message); await relire(doc.id); surChange() }
    catch (e) { toast(messageErreur(e), true) } finally { setAction('') }
  }
  const enregistrer = () => executer('enregistrer', async () => {
    await api.patch(`/documents/${doc!.id}`, { titre: infos.titre.trim(), langue: infos.langue || null,
      zone_id: infos.zone_id ? Number(infos.zone_id) : null })
  }, 'Document enregistré')
  const envoyer = (f: File | undefined) => {
    if (!f || !doc) return
    if (f.size > 60 * 1024 * 1024) { toast('Fichier trop gros (60 Mo au plus).', true); return }
    setProgres(0)
    executer('deposer', async () => {
      const r = await deposer<Depose>(`/documents/${doc.id}/fichier?nom=${encodeURIComponent(f.name)}`, f, setProgres)
      toast(r.texte ? `Nouvelle version : ${r.passages} passage${r.passages > 1 ? 's' : ''} lu${r.passages > 1 ? 's' : ''}. Indexez-la pour que Dalila la trouve.`
        : r.ocr?.lecture_id ? 'PDF scanné : lecture OCR lancée en arrière-plan (suivi ci-dessous).'
        : `Fichier gardé, sans texte : ${SANS_TEXTE[r.sans_texte ?? ''] ?? r.sans_texte}`, !r.texte && !r.ocr?.lecture_id)
    }).finally(() => { setProgres(null); if (champFichier.current) champFichier.current.value = '' })
  }
  const indexer = () => executer('indexer', async () => {
    await api.post(`/documents/${doc!.id}/indexer`)
    toast('Indexation lancée…'); suivre(doc!.id)
  })
  const basculer = () => executer('etat', () => api.patch(`/documents/${doc!.id}`, { actif: !doc!.actif }),
    doc?.actif ? 'Document désactivé : Dalila ne le lit plus' : 'Document réactivé')
  const deposeSurZone = (e: DragEvent) => { e.preventDefault(); setSurvol(false); envoyer(e.dataTransfer.files[0]) }

  const derniere = doc?.liste_versions[0]
  const index = doc?.indexations[0]
  const aIndexer = derniere && derniere.passages > 0 && !(index && index.version_id === derniere.id && index.status === 'reussi')

  return (
    <Fenetre panneau ouvert={id !== null} surFermer={surFermer} titre={doc?.titre ?? 'Document'}
      sousTitre={doc ? `${doc.organisation} · ${TYPES[doc.type] ?? doc.type}` : undefined}
      pied={doc && <>
        <Bouton variante="discret" onClick={surFermer}>Fermer</Bouton>
        <Bouton variante="primaire" charge={action === 'enregistrer'} disabled={!infosChangees || zoneFausse
          || infos.titre.trim().length < 3 || !!action} onClick={enregistrer}>Enregistrer</Bouton>
      </>}>
      {!doc ? <Chargement lignes={8} /> : (
        <>
          <div className="badges" style={{ marginBottom: 18 }}>
            {doc.actif ? <Badge ton="ok" icone="coche">Actif</Badge> : <Badge ton="attention" icone="alerte">Désactivé : Dalila ne le lit pas</Badge>}
            {doc.lu_par.length ? doc.lu_par.map((o) => <Badge key={o} ton="info">Lu par : {OUTILS[o] ?? o}</Badge>)
              : <Badge>Rangement seulement</Badge>}
          </div>

          <section className="groupe">
            <h3 className="etiquette">Informations</h3>
            <label className="masque-visuel" htmlFor="doc-titre">Titre</label>
            <input id="doc-titre" className="champ" maxLength={300} value={infos.titre} dir="auto"
              onChange={(e) => setInfos({ ...infos, titre: e.target.value })} />
            <div className="deux-colonnes" style={{ marginTop: 10 }}>
              <Selecteur libelle="Langue" vide="Langue non précisée" valeur={infos.langue} surChange={(l) => setInfos({ ...infos, langue: l })}
                options={[{ valeur: '', libelle: 'Langue non précisée' }, ...Object.entries(LANGUES).map(([c, l]) => ({ valeur: c, libelle: l }))]} />
              <div>
                <label className="masque-visuel" htmlFor="doc-zone">Code de la zone</label>
                <input id="doc-zone" className="champ" inputMode="numeric" maxLength={10} placeholder="Zone (facultatif)"
                  value={infos.zone_id} aria-invalid={zoneFausse} onChange={(e) => setInfos({ ...infos, zone_id: e.target.value.trim() })} />
              </div>
            </div>
          </section>

          <section className="groupe">
            <h3 className="etiquette">Fichier</h3>
            <div className={`zone-depot ${survol ? 'survol' : ''}`} onDragOver={(e) => { e.preventDefault(); setSurvol(true) }}
              onDragLeave={() => setSurvol(false)} onDrop={deposeSurZone}>
              <Icone nom="documents" taille={26} />
              <div>
                <strong>{doc.versions ? 'Remplacer par un nouveau fichier' : 'Déposer le fichier'}</strong>
                <p className="petit" style={{ margin: '2px 0 0' }}>PDF, Markdown, texte, Word, Excel ou image · 60 Mo au plus.
                  {doc.versions > 0 && ' La version actuelle reste dans l\'historique.'}</p>
              </div>
              <input ref={champFichier} type="file" className="masque-visuel" id="doc-fichier"
                accept=".pdf,.md,.txt,.docx,.xlsx,.png,.jpg,.jpeg" onChange={(e) => envoyer(e.target.files?.[0])} />
              <label htmlFor="doc-fichier" className="bouton secondaire petit-b" aria-disabled={!!action}>Choisir…</label>
            </div>
            {progres !== null && (
              <div className="progres" role="progressbar" aria-label="Envoi du fichier" aria-valuemin={0} aria-valuemax={100}
                aria-valuenow={Math.round(progres * 100)}><span style={{ transform: `scaleX(${progres})` }} /></div>
            )}
            {derniere && (
              <div className="indexation">
                {index?.status === 'en_cours' ? <Badge ton="info">Indexation en cours…</Badge>
                  : index?.status === 'echec' && index.version_id === derniere.id ? <Badge ton="erreur" icone="alerte">Indexation échouée : {index.error}</Badge>
                  : !aIndexer && derniere.passages > 0 ? <Badge ton="ok" icone="coche">Dernière version indexée</Badge>
                  : derniere.passages === 0 ? <Badge ton="attention" icone="alerte">Sans texte : rien à indexer</Badge>
                  : <Badge ton="attention" icone="alerte">Dernière version pas encore indexée</Badge>}
                {aIndexer && <Bouton petit variante="secondaire" icone="moteur" charge={action === 'indexer'}
                  disabled={!doc.lu_par.length || index?.status === 'en_cours' || !!action} onClick={indexer}>Indexer maintenant</Bouton>}
              </div>
            )}
            {derniere && (derniere.media_type === 'application/pdf') && (
              <BlocOcr docId={doc.id} versionId={derniere.id} aDuTexte={derniere.a_du_texte}
                surFini={() => { relire(doc.id); surChange() }} />
            )}
          </section>

          <section className="groupe">
            <h3 className="etiquette">Versions</h3>
            {doc.liste_versions.length === 0 ? <p className="petit" style={{ margin: 0 }}>Aucune version : déposez un fichier.</p> : (
              <ol className="versions">
                {doc.liste_versions.map((v, i) => {
                  const fichiers = doc.liste_fichiers.filter((f) => f.version_id === v.id)
                  return (
                    <li key={v.id}>
                      <div className="version-tete">
                        <strong>{i === 0 ? 'Actuelle' : `Version ${doc.liste_versions.length - i}`}</strong>
                        <span className="petit">{dateCourte(v.collecte_le ?? v.cree_le)}</span>
                        <span className="petit chiffre">{v.a_du_texte ? `${nombre(v.passages)} passage${v.passages > 1 ? 's' : ''}` : 'sans texte'}</span>
                      </div>
                      {v.provenance && <p className="petit" style={{ margin: '2px 0 0' }}>{v.provenance}</p>}
                      {fichiers.map((f) => (
                        <a key={f.id} className="fichier" href={`/api/admin/fichiers/${f.id}`} download={f.nom_origine}>
                          <Icone nom="documents" taille={16} /><span>{f.nom_origine}</span><span className="petit">{taille(f.taille)}</span>
                        </a>
                      ))}
                    </li>
                  )
                })}
              </ol>
            )}
          </section>

          {lienSur(doc.source_url) && (
            <a className="bouton secondaire petit-b" href={lienSur(doc.source_url)!} target="_blank" rel="noopener noreferrer">
              <Icone nom="externe" taille={18} />Voir la source</a>
          )}

          <section className="groupe zone-etat">
            <h3 className="etiquette">{doc.actif ? 'Désactiver' : 'Réactiver'}</h3>
            {doc.actif && doc.lie_a.length > 0 ? (
              <p className="note info"><Icone nom="info" taille={18} />Ce document porte {doc.lie_a.map((l) => l.replace(':', ' « ') + ' »').join(', ')} :
                il se gère depuis la page Formulaires (versions de la démarche), pas d'ici.</p>
            ) : (
              <>
                <p className="petit" style={{ marginTop: 0 }}>{doc.actif
                  ? "Dalila ne le lira plus. Rien n'est effacé : fichiers, versions et journal restent, et vous pouvez le réactiver."
                  : 'Dalila le lira de nouveau (selon ses catégories).'}</p>
                {doc.actif && !confirme
                  ? <Bouton variante="discret" icone="corbeille" onClick={() => setConfirme(true)}>Désactiver ce document</Bouton>
                  : <Bouton variante={doc.actif ? 'danger' : 'secondaire'} charge={action === 'etat'} onClick={basculer}>
                      {doc.actif ? 'Confirmer la désactivation' : 'Réactiver ce document'}</Bouton>}
              </>
            )}
          </section>

          <p className="petit" style={{ marginTop: 18 }}>Identifiant interne <span className="code">{doc.id}</span>
            {doc.modifie_par && <> · modifié par {doc.modifie_par} le {dateHeure(doc.modifie_le)}</>} ·{' '}
            <a href="#" onClick={(e) => { e.preventDefault(); surFermer(); naviguer('/journal') }}>journal</a></p>
        </>
      )}
    </Fenetre>
  )
}

/* Lecture OCR d'un PDF scanné (migration 0022) : demandée à la main ou au dépôt, faite en arrière-plan.
   Le texte obtenu n'est pas relu : Dalila le dit ; les pages mal lues sont marquées « à vérifier ». */
const ETAT_OCR: Record<LectureOcr['statut'], string> = {
  en_attente: 'Lecture OCR en attente…', en_cours: 'Lecture OCR en cours…', termine: 'Lu par OCR', echec: 'Lecture OCR échouée',
}
const ERREUR_OCR: Record<string, string> = {
  aucun_texte_lu: 'aucun texte lu sur les pages', texte_deja_present: 'la version a déjà un texte',
  fichier_introuvable: 'fichier introuvable', pas_un_pdf: 'ce n\'est pas un PDF',
}

function BlocOcr({ docId, versionId, aDuTexte, surFini }:
  { docId: number; versionId: number; aDuTexte: boolean; surFini: () => void }) {
  const toast = useToast()
  const [lectures, setLectures] = useState<LectureOcr[] | null>(null)
  const [envoi, setEnvoi] = useState('')
  const suivi = useRef<number | undefined>(undefined)
  const vueActive = useRef(false)                  // une lecture en cours a été vue : annoncer sa fin
  const derniere = lectures?.find((l) => l.version_id === versionId)
  const active = derniere && (derniere.statut === 'en_attente' || derniere.statut === 'en_cours')

  const charger = async (essais = 720) => {         // relue toutes les 5 s pendant 1 h au plus
    window.clearTimeout(suivi.current)
    try {
      const r = await api.get<{ lectures: LectureOcr[] }>(`/documents/${docId}/ocr`)
      setLectures(r.lectures)
      const l = r.lectures.find((x) => x.version_id === versionId)
      if (l && (l.statut === 'en_attente' || l.statut === 'en_cours')) {
        vueActive.current = true
        if (essais > 0) suivi.current = window.setTimeout(() => charger(essais - 1), 5000)
      } else if (l && vueActive.current) {
        vueActive.current = false
        if (l.statut === 'termine') { toast(`Lu par OCR : ${l.passages ?? 0} passages, ${l.pages_a_verifier.length} page(s) à vérifier`); surFini() }
        else toast(`Lecture OCR échouée : ${ERREUR_OCR[l.erreur ?? ''] ?? l.erreur}`, true)
      }
    } catch (e) { toast(messageErreur(e), true) }
  }
  useEffect(() => { charger(); return () => window.clearTimeout(suivi.current) }, [docId, versionId]) // eslint-disable-line react-hooks/exhaustive-deps

  const demander = async (langue: 'fr' | 'ar') => {
    setEnvoi(langue)
    try { await api.post(`/documents/${docId}/ocr`, { langue }); toast('Lecture OCR lancée en arrière-plan'); await charger() }
    catch (e) { toast(messageErreur(e), true) } finally { setEnvoi('') }
  }

  if (lectures === null) return null
  return (
    <div className="indexation" aria-live="polite">
      {derniere ? (
        <Badge ton={derniere.statut === 'termine' ? (derniere.pages_a_verifier.length ? 'attention' : 'ok')
          : derniere.statut === 'echec' ? 'erreur' : 'info'} icone={derniere.statut === 'echec' ? 'alerte' : undefined}>
          {ETAT_OCR[derniere.statut]}
          {derniere.statut === 'termine' && ` · ${derniere.pages ?? 0} pages, ${derniere.pages_a_verifier.length} à vérifier${derniere.pages_a_verifier.length ? ` (p. ${derniere.pages_a_verifier.slice(0, 8).join(', ')}${derniere.pages_a_verifier.length > 8 ? '…' : ''})` : ''}`}
          {derniere.statut === 'echec' && ` : ${ERREUR_OCR[derniere.erreur ?? ''] ?? derniere.erreur}`}
        </Badge>
      ) : !aDuTexte && <Badge ton="attention" icone="alerte">PDF scanné : pas de texte lisible par Dalila</Badge>}
      {!aDuTexte && !active && (
        <>
          <Bouton petit variante="secondaire" icone="moteur" charge={envoi === 'fr'} disabled={!!envoi} onClick={() => demander('fr')}>Lire par OCR (français)</Bouton>
          <Bouton petit variante="discret" charge={envoi === 'ar'} disabled={!!envoi} onClick={() => demander('ar')}>Lire par OCR (arabe)</Bouton>
        </>
      )}
      {derniere?.statut === 'termine' && <p className="petit" style={{ margin: '6px 0 0' }}>
        Texte obtenu par OCR, non relu : Dalila le cite en disant de vérifier sur le PDF. {derniere.moteur} · {derniere.duree_s ?? '?'} s.</p>}
    </div>
  )
}
