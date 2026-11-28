import { useState } from 'react'
import { api, messageErreur } from '../api'
import { Badge, Bouton, Chargement, dateCourte, dateHeure, Fenetre, nombre, Selecteur, useRessource, useToast, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'
import { PanneauDocument } from './Documents'
import { BandeauRelecture, useRelecture } from './Liens'

interface Fiche {
  document_id: number; actif: boolean; titre: string; type_fiche: string | null; organismes: string[]; secteur: string | null
  domaines: string[]; documents_joints: string[]; url: string; collecte_le: string | null; lue: boolean
  statut_lecture: string | null; erreur_lecture: string | null; lu_le: string | null
}
interface Facette { valeur: string; n: number }
interface Reponse { fiches: Fiche[]; total: number; page: number; par_page: number; secteurs: Facette[]; types: Facette[]; organismes: Facette[] }

const TYPES_FICHE: Record<string, string> = { cahier_des_charges: 'Cahier des charges', prestation: 'Prestation' }
const STATUTS: Record<string, string> = { interdit_robots: 'refusée par le robots.txt du site', echec: 'en échec' }
const lienSur = (u: string | null) => (u && /^https?:\/\//i.test(u) ? u : null)

function EtatLecture({ f }: { f: Fiche }) {
  if (!f.statut_lecture || f.statut_lecture === 'dump_afi') return null
  if (f.statut_lecture === 'ok') return <Badge ton="ok" icone="coche">Relue le {dateCourte(f.lu_le)}</Badge>
  return <Badge ton="erreur" icone="alerte" long>Lecture {STATUTS[f.statut_lecture] ?? f.statut_lecture}{f.lu_le ? ` (${dateHeure(f.lu_le)})` : ''}</Badge>
}

export function PageSicad() {
  const [q, setQ] = useState('')
  const [secteur, setSecteur] = useState('')
  const [typeFiche, setTypeFiche] = useState('')
  const [organisme, setOrganisme] = useState('')
  const [etat, setEtat] = useState('tous')
  const [page, setPage] = useState(1)
  const [ouvert, setOuvert] = useState<number | null>(null)
  const [ajout, setAjout] = useState(false)
  const req = new URLSearchParams({ page: String(page), par_page: '25', etat })
  if (q.trim()) req.set('q', q.trim())
  if (secteur) req.set('secteur', secteur)
  if (typeFiche) req.set('type_fiche', typeFiche)
  if (organisme) req.set('organisme', organisme)
  const liste = useRessource(() => api.get<Reponse>(`/sicad?${req}`), [req.toString()])
  const { relecture, relire, reprendre } = useRelecture(liste.recharger)
  const d = liste.donnees
  const pages = d ? Math.max(1, Math.ceil(d.total / d.par_page)) : 1
  const raz = (f: () => void) => { f(); setPage(1) }
  const enCours = !!relecture?.en_cours

  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Démarches SICAD</h1>
          <p className="sous-titre">Démarches administratives et cahiers des charges hors AFI, avec le lien de chaque fiche officielle.</p>
        </div>
        <Bouton variante="primaire" icone="plus" onClick={() => setAjout(true)}>Ajouter une démarche</Bouton>
      </div>
      {relecture?.demarches && <BandeauRelecture r={relecture} />}
      {d && d.secteurs.length > 1 && (
        <section className="organismes" aria-label="Secteurs">
          <button type="button" className="puce-organisme" aria-pressed={!secteur} onClick={() => raz(() => setSecteur(''))}>Tous les secteurs</button>
          {d.secteurs.map((s) => (
            <button key={s.valeur} type="button" className="puce-organisme" aria-pressed={secteur === s.valeur}
              onClick={() => raz(() => setSecteur(secteur === s.valeur ? '' : s.valeur))}>
              {s.valeur}<span className="chiffre">{nombre(s.n)}</span></button>
          ))}
        </section>
      )}
      <div className="carte">
        <div className="barre-outils">
          <form className="recherche" role="search" onSubmit={(e) => e.preventDefault()}>
            <Icone nom="recherche" />
            <input type="search" placeholder="Titre, domaine, document joint" aria-label="Rechercher une démarche" value={q}
              onChange={(e) => raz(() => setQ(e.target.value))} />
          </form>
          <Selecteur libelle="Type de fiche" vide="Tous les types" valeur={typeFiche} surChange={(v) => raz(() => setTypeFiche(v))}
            options={[{ valeur: '', libelle: 'Tous les types' },
              ...(d?.types ?? []).map((t) => ({ valeur: t.valeur, libelle: TYPES_FICHE[t.valeur] ?? t.valeur, detail: String(t.n) }))]} />
          <Selecteur libelle="Organisme" vide="Tous les organismes" valeur={organisme} largeur={320} surChange={(v) => raz(() => setOrganisme(v))}
            options={[{ valeur: '', libelle: 'Tous les organismes' },
              ...(d?.organismes ?? []).map((o) => ({ valeur: o.valeur, libelle: o.valeur, detail: String(o.n) }))]} />
          <Selecteur libelle="État" vide="Actives et désactivées" valeur={etat} surChange={(v) => raz(() => setEtat(v))}
            options={[{ valeur: 'tous', libelle: 'Actives et désactivées' }, { valeur: 'actifs', libelle: 'Actives' },
              { valeur: 'desactives', libelle: 'Désactivées' }]} />
        </div>
        {liste.charge && !d ? <Chargement lignes={8} /> : liste.erreur ? (
          <Vide icone="alerte" titre="Liste indisponible">{messageErreur(liste.erreur)}</Vide>
        ) : d && d.fiches.length === 0 ? <Vide icone="recherche" titre="Aucune démarche">Retirez un filtre.</Vide> : (
          <div className="tableau-conteneur" aria-busy={liste.charge}>
            <table className="tableau">
              <thead><tr><th>Démarche</th><th>Type</th><th>Organisme</th><th>Collectée</th>
                <th><span className="masque-visuel">Fiche officielle et relecture</span></th></tr></thead>
              <tbody>
                {d?.fiches.map((f) => {
                  const lien = lienSur(f.url)
                  return (
                    <tr key={f.document_id} className={`cliquable ${f.actif ? '' : 'desactive'}`} tabIndex={0} onClick={() => setOuvert(f.document_id)}
                      onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setOuvert(f.document_id) } }}>
                      <td className="cellule-titre" dir="auto">{f.titre}
                        <span>{[f.secteur, ...f.domaines].filter(Boolean).join(' · ')}
                          {!f.actif && <> · <Badge ton="attention">Désactivée</Badge></>}
                          {!f.lue && <> · <Badge ton="attention" icone="alerte">Pas encore lue</Badge></>}</span>
                        <span className="badges" style={{ marginTop: 4 }}><EtatLecture f={f} /></span></td>
                      <td>{f.type_fiche ? <Badge ton={f.type_fiche === 'cahier_des_charges' ? 'info' : 'neutre'}>{TYPES_FICHE[f.type_fiche] ?? f.type_fiche}</Badge> : '—'}</td>
                      <td className="petit">{f.organismes.join(', ')}</td>
                      <td className="petit">{dateCourte(f.collecte_le)}</td>
                      <td><div className="lien-actions">
                        {f.actif && lien && <Bouton petit variante="discret" icone="moteur" aria-label={`Relire la fiche : ${f.titre}`}
                          title="Relire la fiche officielle" disabled={enCours}
                          onClick={(e) => { e.stopPropagation(); relire({ demarches: [f.url] }, 'Lecture de la fiche lancée…') }} />}
                        {lien && <a className="bouton discret petit-b icone" href={lien} target="_blank" rel="noopener noreferrer"
                          aria-label={`Fiche officielle : ${f.titre}`} title={lien} onClick={(e) => e.stopPropagation()}>
                          <Icone nom="externe" taille={18} /></a>}
                      </div></td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
        {d && (
          <div className="pagination">
            <span className="petit">{nombre(d.total)} démarche{d.total > 1 ? 's' : ''}{pages > 1 && ` · page ${page} sur ${pages}`}</span>
            {pages > 1 && <div style={{ display: 'flex', gap: 8 }}>
              <Bouton petit icone="gauche" aria-label="Page précédente" disabled={page <= 1} onClick={() => setPage(page - 1)} />
              <Bouton petit icone="droite" aria-label="Page suivante" disabled={page >= pages} onClick={() => setPage(page + 1)} />
            </div>}
          </div>
        )}
      </div>
      <PanneauDocument id={ouvert} surFermer={() => setOuvert(null)} surChange={liste.recharger} />
      {ajout && <FenetreDemarche exemple={d?.fiches.find((f) => lienSur(f.url))?.url ?? null} enCours={enCours}
        surFermer={() => setAjout(false)} surAjoute={() => { setAjout(false); liste.recharger(); reprendre() }} />}
    </>
  )
}

function FenetreDemarche({ exemple, enCours, surFermer, surAjoute }:
  { exemple: string | null; enCours: boolean; surFermer: () => void; surAjoute: () => void }) {
  const toast = useToast()
  const [url, setUrl] = useState('')
  const [titre, setTitre] = useState('')
  const [charge, setCharge] = useState(false)
  const urlFausse = !!url.trim() && !/^https?:\/\/[^\s<>"]+$/.test(url.trim())
  const ajouter = async () => {
    setCharge(true)
    try {
      const r = await api.post<{ document_id: number; lecture_lancee: boolean }>('/sicad', { url: url.trim(), titre: titre.trim() })
      toast(r.lecture_lancee ? 'Démarche ajoutée : lecture de sa fiche lancée…'
        : 'Démarche ajoutée. Une relecture est déjà en cours : relisez sa fiche ensuite (icône de relecture).', !r.lecture_lancee)
      surAjoute()
    } catch (e) { toast(messageErreur(e), true) } finally { setCharge(false) }
  }
  return (
    <Fenetre ouvert surFermer={surFermer} titre="Ajouter une démarche"
      sousTitre="Par le lien de sa fiche officielle sur SICAD. Dalila la lit seulement après une lecture réussie."
      pied={<><Bouton variante="discret" onClick={surFermer}>Annuler</Bouton>
        <Bouton variante="primaire" charge={charge} disabled={urlFausse || !url.trim() || titre.trim().length < 3} onClick={ajouter}>
          Ajouter et lire</Bouton></>}>
      <div className="groupe">
        <label className="etiquette" htmlFor="dm-url">Lien de la fiche SICAD</label>
        <input id="dm-url" className="champ" type="url" maxLength={1000} autoFocus value={url} aria-invalid={urlFausse}
          onChange={(e) => setUrl(e.target.value)} placeholder={exemple ?? 'http://…'} />
        {urlFausse && <p className="message-champ">Le lien doit commencer par http:// ou https://</p>}
        <p className="aide">Seul le site des fiches SICAD déjà en base est accepté.</p>
      </div>
      <div className="groupe">
        <label className="etiquette" htmlFor="dm-titre">Titre (remplacé par celui de la fiche après lecture)</label>
        <input id="dm-titre" className="champ" maxLength={300} value={titre} onChange={(e) => setTitre(e.target.value)} />
      </div>
      {enCours && <p className="note info"><Icone nom="info" taille={18} />Une relecture est en cours : la démarche sera ajoutée,
        sa fiche se relit ensuite.</p>}
    </Fenetre>
  )
}
