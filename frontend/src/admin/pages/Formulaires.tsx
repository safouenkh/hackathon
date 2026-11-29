import { useEffect, useState } from 'react'
import { api, messageErreur } from '../api'
import type { Depot, Formulaire, Lieu, ServiceFormulaire } from '../types'
import { Badge, Bouton, Chargement, dateHeure, Fenetre, nombre, useRessource, useToast, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'
import { LANGUES } from './libelles'

interface Reponse {
  formulaires: Formulaire[]
  parcours_sans_formulaire: (Omit<ServiceFormulaire, 'a_verifier' | 'note_verification'>)[]
}

const sur = (u: string | null) => (u && /^(https?:\/\/|\/)/i.test(u) ? u : null)

interface DemandeLigne {
  id: number; reference: string; formulaire: string; formulaire_titre: string; service_nom: string; parcours: string
  parcours_titre: string; langue: string; lot_ids: number[]; statut: string; envoyee_le: string; contact: boolean
  consultee_le: string | null; promoteur_email: string | null
}
interface Demandes {
  demandes: DemandeLigne[]; total: number; nouvelles: number; page: number; par_page: number
  par_formulaire: { code: string; titre: string; demandes: number }[]
}
interface DemandeDetail extends Omit<DemandeLigne, 'contact'> {
  sections: { code: string; libelle: string; champs: { code: string; libelle: string; categorie: string; valeur: string; unite: string | null }[] }[]
  a_un_contact: boolean; consentement_texte: string | null; consentement_le: string | null; consultee_par: string | null
  lots: { lot_id: number; numero: string | null; zone_nom: string | null; surface_m2: number | null; statut: string | null }[]
}

export function PageFormulaires() {
  const [onglet, setOnglet] = useState<'recus' | 'lieux'>('recus')
  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Formulaires</h1>
          <p className="sous-titre">Les formulaires remplis et envoyés par les investisseurs, et où chaque formulaire se dépose.</p>
        </div>
      </div>
      <div className="onglets" role="tablist" aria-label="Formulaires">
        <button type="button" role="tab" className="onglet" aria-selected={onglet === 'recus'} onClick={() => setOnglet('recus')}>
          Formulaires reçus</button>
        <button type="button" role="tab" className="onglet" aria-selected={onglet === 'lieux'} onClick={() => setOnglet('lieux')}>
          Lieux de dépôt</button>
      </div>
      {onglet === 'recus' ? <FormulairesRecus /> : <LieuxDeDepot />}
    </>
  )
}

/* ---------- Formulaires reçus ---------- */

function FormulairesRecus() {
  const [formulaire, setFormulaire] = useState('')
  const [page, setPage] = useState(1)
  const [ouverte, setOuverte] = useState<number | null>(null)
  const req = new URLSearchParams({ page: String(page), par_page: '25' })
  if (formulaire) req.set('formulaire', formulaire)
  const liste = useRessource(() => api.get<Demandes>(`/demandes?${req}`), [req.toString()])
  const fermer = () => { setOuverte(null); liste.recharger() }        // « Nouveau » disparaît après ouverture
  const d = liste.donnees
  const pages = d ? Math.max(1, Math.ceil(d.total / d.par_page)) : 1
  const tous = d?.par_formulaire.reduce((n, f) => n + f.demandes, 0) ?? 0
  return (
    <>
      {d && (
        <section className="organismes" aria-label="Type de formulaire">
          <button type="button" className="puce-organisme" aria-pressed={!formulaire} onClick={() => { setFormulaire(''); setPage(1) }}>
            Tous<span className="chiffre">{nombre(tous)}</span></button>
          {d.par_formulaire.map((f) => (
            <button key={f.code} type="button" className="puce-organisme" aria-pressed={formulaire === f.code}
              onClick={() => { setFormulaire(formulaire === f.code ? '' : f.code); setPage(1) }}>
              {f.titre}<span className="chiffre">{nombre(f.demandes)}</span></button>
          ))}
        </section>
      )}
      <div className="carte">
        {liste.charge && !d ? <Chargement lignes={6} /> : liste.erreur ? (
          <Vide icone="alerte" titre="Formulaires reçus indisponibles">{messageErreur(liste.erreur)}</Vide>
        ) : d && d.demandes.length === 0 ? (
          <Vide icone="formulaires" titre="Aucun formulaire reçu">
            Un formulaire arrive ici quand un investisseur le relit et clique sur « Envoyer à l'AFI » depuis la page formulaire de Dalila.
          </Vide>
        ) : (
          <div className="tableau-conteneur" aria-busy={liste.charge}>
            <table className="tableau">
              <thead><tr><th>Référence</th><th>Service demandé</th><th>Formulaire</th><th>Promoteur</th><th>Lots</th><th>Contact</th><th>Reçu le</th></tr></thead>
              <tbody>
                {d?.demandes.map((x) => (
                  <tr key={x.id} className="cliquable" tabIndex={0} onClick={() => setOuverte(x.id)}
                    onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOuverte(x.id) } }}>
                    <td className="code">{x.reference}{!x.consultee_le && <> <Badge ton="attention">Nouveau</Badge></>}</td>
                    <td className="cellule-titre">{x.service_nom}<span>{x.parcours_titre}</span></td>
                    <td className="petit">{x.formulaire_titre} · {LANGUES[x.langue] ?? x.langue}</td>
                    <td className="petit">{x.promoteur_email ?? 'Sans compte'}</td>
                    <td className="petit chiffre">{x.lot_ids.length || '—'}</td>
                    <td>{x.contact ? <Badge ton="ok" icone="coche">Consenti</Badge> : <Badge>Sans contact</Badge>}</td>
                    <td className="petit">{dateHeure(x.envoyee_le)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {d && d.total > 0 && (
          <div className="pagination">
            <span className="petit">{nombre(d.total)} formulaire{d.total > 1 ? 's' : ''} reçu{d.total > 1 ? 's' : ''}{pages > 1 && ` · page ${page} sur ${pages}`}</span>
            {pages > 1 && <div style={{ display: 'flex', gap: 8 }}>
              <Bouton petit icone="gauche" aria-label="Page précédente" disabled={page <= 1} onClick={() => setPage(page - 1)} />
              <Bouton petit icone="droite" aria-label="Page suivante" disabled={page >= pages} onClick={() => setPage(page + 1)} />
            </div>}
          </div>
        )}
      </div>
      <p className="note info" style={{ marginTop: 16 }}><Icone nom="info" taille={18} />Ce n'est pas le dépôt officiel : l'investisseur
        dépose encore le formulaire signé à l'AFI. Les CIN, passeports et signatures ne sont jamais enregistrés. Un formulaire
        envoyé par un promoteur connecté porte son compte ; « Nouveau » : pas encore ouvert.</p>
      <PanneauDemande id={ouverte} surFermer={fermer} />
    </>
  )
}

function PanneauDemande({ id, surFermer }: { id: number | null; surFermer: () => void }) {
  const toast = useToast()
  const [d, setD] = useState<DemandeDetail | null>(null)
  useEffect(() => {
    if (id === null) return
    let vivant = true
    setD(null)
    api.get<DemandeDetail>(`/demandes/${id}`).then((x) => vivant && setD(x), (e) => { if (vivant) { toast(messageErreur(e), true); surFermer() } })
    return () => { vivant = false }
  }, [id]) // eslint-disable-line react-hooks/exhaustive-deps
  const rtl = d?.langue === 'ar'
  return (
    <Fenetre panneau ouvert={id !== null} surFermer={surFermer} titre={d ? `Formulaire ${d.reference}` : 'Formulaire reçu'}
      sousTitre={d ? <>{d.service_nom} · {d.parcours_titre}</> : undefined}
      pied={<Bouton variante="discret" onClick={surFermer}>Fermer</Bouton>}>
      {!d ? <Chargement lignes={8} /> : (
        <>
          <div className="badges" style={{ marginBottom: 18 }}>
            <Badge ton="info">{d.formulaire_titre}</Badge>
            <Badge>{LANGUES[d.langue] ?? d.langue}</Badge>
            <Badge>Reçu le {dateHeure(d.envoyee_le)}</Badge>
            <Badge>{d.promoteur_email ? `Compte : ${d.promoteur_email}` : 'Sans compte'}</Badge>
            {d.consultee_le && <Badge>Consulté le {dateHeure(d.consultee_le)} par {d.consultee_par}</Badge>}
          </div>
          {d.lots.length > 0 && (
            <section className="groupe">
              <h3 className="etiquette">Lots choisis</h3>
              <ul className="liste">{d.lots.map((l) => (
                <li key={l.lot_id}><span className="point" aria-hidden="true" />
                  <span>{l.zone_nom ?? 'Zone inconnue'} · lot {l.numero ?? '?'}{l.surface_m2 ? ` · ${nombre(l.surface_m2)} m²` : ''}
                    <span className="code"> · id {l.lot_id}</span></span></li>))}</ul>
            </section>
          )}
          {d.sections.length === 0 ? <p className="petit">Aucun champ rempli.</p> : d.sections.map((s) => (
            <section key={s.code} className="groupe" dir={rtl ? 'rtl' : undefined} lang={d.langue}>
              <h3 className="etiquette">{s.libelle}</h3>
              <dl className="champs-recus">
                {s.champs.map((c) => (
                  <div key={c.code} className="champ-recu">
                    <dt>{c.libelle}{c.categorie === 'contact' && <Badge ton="info">Contact</Badge>}</dt>
                    <dd dir="auto">{c.valeur}{c.unite ? ` ${c.unite}` : ''}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
          {d.a_un_contact && d.consentement_texte && (
            <p className="note info"><Icone nom="info" taille={18} />
              <span>Accord du client{d.consentement_le ? ` (${dateHeure(d.consentement_le)})` : ''} : « {d.consentement_texte} »
                <br />Votre consultation de ce contact est notée au journal.</span></p>
          )}
        </>
      )}
    </Fenetre>
  )
}

/* ---------- Lieux de dépôt ---------- */

function LieuxDeDepot() {
  const { donnees, erreur, charge, recharger } = useRessource(() => api.get<Reponse>('/formulaires'), [])
  const [edition, setEdition] = useState<ServiceFormulaire | null>(null)
  const tous = donnees ? [...donnees.formulaires.flatMap((f) => f.services), ...donnees.parcours_sans_formulaire] : []
  const manques = new Set(tous.filter((s) => !s.lieux_depot.length).map((s) => s.parcours)).size
  const brouillons = new Set(tous.filter((s) => s.brouillon).map((s) => s.parcours)).size
  return (
    <>
      <div className="entete-page" style={{ marginTop: 0 }}>
        <p className="sous-titre" style={{ margin: 0 }}>Pour chaque formulaire : les services qui en ont besoin et où l'investisseur le dépose.</p>
        <div className="badges">
          {donnees && brouillons > 0 && <Badge ton="info" icone="modifier">{brouillons} brouillon{brouillons > 1 ? 's' : ''} non publié{brouillons > 1 ? 's' : ''}</Badge>}
          {donnees && (manques
            ? <Badge ton="attention" icone="alerte">{manques} lieu{manques > 1 ? 'x' : ''} de dépôt à compléter</Badge>
            : <Badge ton="ok" icone="coche">Tous les lieux sont connus</Badge>)}
        </div>
      </div>
      {charge && !donnees ? <div className="carte"><Chargement lignes={8} /></div>
        : erreur ? <div className="carte"><Vide icone="alerte" titre="Formulaires indisponibles">{messageErreur(erreur)}</Vide></div> : (
        <div className="grille">
          {donnees?.formulaires.map((f) => (
            <article key={f.id} className="carte">
              <div className="carte-tete">
                <div style={{ display: 'flex', gap: 14, alignItems: 'center' }}>
                  <span className="pastille-icone bleu"><Icone nom="formulaires" taille={24} /></span>
                  <div><h2 className="titre-carte">{f.titre}</h2><span className="code">{f.code}</span></div>
                </div>
                <div className="badges">
                  {f.variantes.map((v) => {
                    const url = sur(v.url_fichier) ?? sur(v.url_page)
                    const libelle = LANGUES[v.langue] ?? v.langue
                    return url
                      ? <a key={v.langue} className="bouton secondaire petit-b" href={url} target="_blank" rel="noopener noreferrer"
                          lang={v.langue} title={v.titre_officiel}><Icone nom="externe" taille={16} />{libelle}</a>
                      : <Badge key={v.langue}>{libelle}</Badge>
                  })}
                </div>
              </div>
              <h3 className="etiquette" style={{ marginBottom: 0 }}>Utilisé par {f.services.length} service{f.services.length > 1 ? 's' : ''}</h3>
              {f.services.map((s) => <Service key={s.parcours} s={s} surModifier={() => setEdition(s)} />)}
            </article>
          ))}
          {donnees && donnees.parcours_sans_formulaire.length > 0 && (
            <article className="carte">
              <div className="carte-tete"><h2 className="titre-carte">Démarches sans formulaire relié</h2></div>
              {donnees.parcours_sans_formulaire.map((s) => {
                const complet = { ...s, a_verifier: false, note_verification: null }
                return <Service key={s.parcours} s={complet} surModifier={() => setEdition(complet)} />
              })}
            </article>
          )}
        </div>
      )}
      {edition && <FenetreDepot service={edition} surFermer={() => setEdition(null)} surChange={recharger} />}
    </>
  )
}

function Service({ s, surModifier }: { s: ServiceFormulaire; surModifier: () => void }) {
  return (
    <section className="service">
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', alignItems: 'flex-start' }}>
        <div><h4>{s.service_nom}</h4><p className="petit" style={{ margin: 0 }}>{s.parcours_titre}</p></div>
        <div className="badges">
          {s.brouillon && <Badge ton="info" icone="modifier">Brouillon v{s.brouillon}</Badge>}
          {s.lieux_depot.length
            ? <Badge ton="ok" icone="lieu">{s.lieux_depot.length === 1 ? '1 lieu de dépôt' : `${s.lieux_depot.length} étapes de dépôt`}</Badge>
            : <Badge ton="attention" icone="alerte">Lieu non précisé</Badge>}
          <Bouton petit variante="discret" icone="modifier" onClick={surModifier}
            aria-label={`Lieu de dépôt : ${s.service_nom}, ${s.parcours_titre}`}>Lieu de dépôt</Bouton>
        </div>
      </div>
      {s.lieux_depot.length > 0
        ? <ol className="etapes-depot">{s.lieux_depot.map((l, i) => <li key={i}>{l}</li>)}</ol>
        : <p className="note" style={{ marginTop: 10 }}><Icone nom="alerte" taille={18} />
            Les sources ne disent pas où déposer ce dossier. Dalila donne le contact de l'AFI, sans deviner.</p>}
      {s.a_verifier && s.note_verification && (
        <p className="note info" style={{ marginTop: 10 }}><Icone nom="info" taille={18} />{s.note_verification}</p>
      )}
    </section>
  )
}

/* ---------- Saisie des lieux de dépôt : brouillon, puis publication ---------- */

interface Ligne extends Lieu { cle: number }
let compteur = 0
const lignes = (l: Lieu[]): Ligne[] => l.map((x) => ({ ...x, cle: ++compteur }))
const pareil = (a: Lieu[], b: Lieu[]) => JSON.stringify(a) === JSON.stringify(b)
const URL_OK = /^https?:\/\/[^\s<>"]+$/

function FenetreDepot({ service, surFermer, surChange }: { service: ServiceFormulaire; surFermer: () => void; surChange: () => void }) {
  const toast = useToast()
  const [depot, setDepot] = useState<Depot | null>(null)
  const [erreur, setErreur] = useState<unknown>(null)
  const [liste, setListe] = useState<Ligne[]>([])
  const [source, setSource] = useState('')
  const [action, setAction] = useState<'' | 'enregistrer' | 'publier' | 'abandonner'>('')
  const [confirmeAbandon, setConfirmeAbandon] = useState(false)
  const recevoir = (d: Depot) => { setDepot(d); setListe(lignes((d.brouillon ?? d.publie)?.lieux ?? [])); setConfirmeAbandon(false) }
  useEffect(() => {
    let vivant = true
    api.get<Depot>(`/parcours/${service.parcours}/depot`).then((d) => vivant && recevoir(d), (e) => vivant && setErreur(e))
    return () => { vivant = false }
  }, [service.parcours]) // eslint-disable-line react-hooks/exhaustive-deps

  const actuels: Lieu[] = liste.map(({ texte, url }) => ({ texte: texte.trim(), url: url?.trim() || null }))
  const reference = (depot?.brouillon ?? depot?.publie)?.lieux ?? []
  const modifie = depot !== null && !pareil(actuels, reference)
  const invalides = actuels.some((l) => l.texte.length < 3 || (l.url !== null && !URL_OK.test(l.url)))
  const aPublier = !!depot?.brouillon || modifie

  const changer = (i: number, champ: 'texte' | 'url', v: string) => setListe(liste.map((l, j) => (j === i ? { ...l, [champ]: v } : l)))
  const deplacer = (i: number, d: -1 | 1) => {
    const n = [...liste]; [n[i], n[i + d]] = [n[i + d], n[i]]; setListe(n)
  }
  const executer = async (quoi: typeof action, f: () => Promise<Depot>, message: string) => {
    setAction(quoi)
    try { recevoir(await f()); toast(message); surChange() }
    catch (e) { toast(messageErreur(e), true) } finally { setAction('') }
  }
  const enregistrer = () => api.put<Depot>(`/parcours/${service.parcours}/depot`, { lieux: actuels })
  const publier = () => executer('publier', async () => {
    if (modifie) await enregistrer()
    return api.post<Depot>(`/parcours/${service.parcours}/publier`, { source: source.trim() })
  }, 'Publié : Dalila donne maintenant ces lieux')

  return (
    <Fenetre ouvert panneau surFermer={surFermer} titre="Lieu de dépôt"
      sousTitre={<>{service.service_nom} · {service.parcours_titre}</>}
      pied={depot && <>
        {depot.brouillon && (confirmeAbandon
          ? <Bouton variante="danger" charge={action === 'abandonner'} onClick={() => executer('abandonner',
              () => api.supprimer<Depot>(`/parcours/${service.parcours}/brouillon`), 'Brouillon abandonné')}>Confirmer l'abandon</Bouton>
          : <Bouton variante="discret" icone="corbeille" onClick={() => setConfirmeAbandon(true)}>Abandonner le brouillon</Bouton>)}
        <span className="espace" />
        <Bouton variante="secondaire" charge={action === 'enregistrer'} disabled={!modifie || invalides || !!action}
          onClick={() => executer('enregistrer', enregistrer, 'Brouillon enregistré (pas encore visible par Dalila)')}>
          Enregistrer le brouillon</Bouton>
        <Bouton variante="primaire" icone="envoi" charge={action === 'publier'}
          disabled={!aPublier || invalides || source.trim().length < 3 || !!action} onClick={publier}>Publier</Bouton>
      </>}>
      {erreur ? <Vide icone="alerte" titre="Démarche indisponible">{messageErreur(erreur)}</Vide>
        : !depot ? <Chargement lignes={6} /> : <>
        <section className="groupe">
          <h3 className="etiquette">Ce que Dalila répond aujourd'hui</h3>
          {depot.dalila_dit.length
            ? <ol className="etapes-depot">{depot.dalila_dit.map((l, i) => <li key={i}>{l}</li>)}</ol>
            : <p className="note"><Icone nom="alerte" taille={18} />« Lieu non précisé » : Dalila donne le contact de l'AFI.</p>}
          <p className="aide">Les lieux saisis ici passent en premier ; viennent ensuite les phrases de la fiche officielle
            qui parlent du dépôt (on ne les modifie pas ici).</p>
        </section>

        <div className="badges" style={{ marginBottom: 14 }}>
          {depot.publie && <Badge ton="ok" icone="coche">Publiée : v{depot.publie.numero}{depot.publie.publie_le ? ` · ${dateHeure(depot.publie.publie_le)}` : ''}</Badge>}
          {depot.brouillon
            ? <Badge ton="info" icone="modifier">Brouillon v{depot.brouillon.numero} · {depot.brouillon.cree_par}</Badge>
            : <Badge>Aucun brouillon</Badge>}
        </div>

        <fieldset className="groupe" style={{ border: 0, padding: 0, margin: '0 0 18px' }}>
          <legend className="etiquette">Lieux saisis par l'AFI, dans l'ordre</legend>
          {!depot.brouillon && <p className="aide" style={{ marginTop: 0 }}>Le premier enregistrement crée un brouillon (copie de la
            version publiée) ; Dalila ne le voit qu'après publication.</p>}
          {liste.length === 0 && <p className="petit" style={{ margin: '0 0 10px' }}>Aucun lieu saisi.</p>}
          <ol className="lieux-saisis">
            {liste.map((l, i) => {
              const urlFausse = !!l.url?.trim() && !URL_OK.test(l.url.trim())
              return (
                <li key={l.cle} className="lieu-saisi">
                  <span className="lieu-numero" aria-hidden="true">{i + 1}</span>
                  <div className="lieu-champs">
                    <label className="masque-visuel" htmlFor={`lieu-${l.cle}`}>Lieu {i + 1}</label>
                    <textarea id={`lieu-${l.cle}`} className="champ" rows={2} maxLength={500} value={l.texte}
                      placeholder="Ex. : bureau d'ordre central de l'AFI"
                      aria-invalid={l.texte.trim().length > 0 && l.texte.trim().length < 3}
                      onChange={(e) => changer(i, 'texte', e.target.value)} />
                    <label className="masque-visuel" htmlFor={`url-${l.cle}`}>Lien de la source du lieu {i + 1}</label>
                    <input id={`url-${l.cle}`} className="champ" type="url" maxLength={500} value={l.url ?? ''}
                      placeholder="Lien de la source (facultatif) : https://…" aria-invalid={urlFausse}
                      onChange={(e) => changer(i, 'url', e.target.value)} />
                    {urlFausse && <p className="message-champ">Le lien doit commencer par http:// ou https://</p>}
                  </div>
                  <div className="lieu-actions">
                    <Bouton petit variante="discret" icone="haut" aria-label={`Monter le lieu ${i + 1}`} disabled={i === 0} onClick={() => deplacer(i, -1)} />
                    <Bouton petit variante="discret" icone="bas" aria-label={`Descendre le lieu ${i + 1}`} disabled={i === liste.length - 1} onClick={() => deplacer(i, 1)} />
                    <Bouton petit variante="discret" icone="corbeille" aria-label={`Retirer le lieu ${i + 1}`}
                      onClick={() => setListe(liste.filter((_, j) => j !== i))} />
                  </div>
                </li>
              )
            })}
          </ol>
          <Bouton petit variante="secondaire" icone="plus" disabled={liste.length >= 10}
            onClick={() => setListe([...liste, { texte: '', url: null, cle: ++compteur }])}>Ajouter un lieu</Bouton>
        </fieldset>

        <div className="groupe">
          <label className="etiquette" htmlFor="depot-source">D'où vient cette information ? (obligatoire pour publier)</label>
          <input id="depot-source" className="champ" maxLength={300} value={source} onChange={(e) => setSource(e.target.value)}
            placeholder="Ex. : note de la direction commerciale du 28/11/2026" />
          <p className="aide"><Icone nom="info" taille={14} /> Publier archive la version actuelle (jamais supprimée) ;
            l'auteur, la source, l'avant et l'après vont au journal.</p>
        </div>
      </>}
    </Fenetre>
  )
}
