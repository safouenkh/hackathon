import { useEffect, useState } from 'react'
import { api, messageErreur } from '../api'
import { Badge, Bouton, Chargement, dateHeure, Fenetre, nombre, Segmente, useRessource, useToast, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'

/* Relevés de la carte publique des lots (migration 0023). Décisions du 29/11 : la carte appliquée passe avant le dump
   pour le statut et le prix ; un lot proposé par le dump mais absent de la carte devient « inconnu » ; rien n'est
   appliqué sans le clic d'un agent AFI. */

type StatutReleve = 'en_cours' | 'termine' | 'echec'
interface Bilan { lots_carte: number; lots_dump: number; par_type: Partial<Record<TypeEcart, number>>; statuts: Record<string, number>; ignores?: Record<string, number> }
interface Releve {
  id: number; source_url: string; statut: StatutReleve; demande_par: string; debut_le: string; fin_le: string | null
  robots_txt: string | null; zones: number | null; lots: number | null; zones_sans_geometrie: number[]
  bilan: Bilan | null; erreur: string | null; applique_le: string | null; applique_par: string | null
}
interface Vue { releves: Releve[]; applique: number | null; source_par_defaut: string }
type TypeEcart = 'statut' | 'prix' | 'absent_de_la_carte' | 'surface' | 'numero' | 'hors_dump'
interface Cote { numero: string | null; etape: number | null; statut: string; surface_m2: number | null; prix_dt_m2: number | string | null }
interface Ecart { lot_id: number; zone_id: number | null; zone: string | null; types: TypeEcart[]; carte: Cote | null; dump: Cote | null }
interface Ecarts { releve: number; total: number; page: number; par_page: number; ecarts: Ecart[] }

const TYPES: Record<TypeEcart, string> = {
  statut: 'Statut', prix: 'Prix', absent_de_la_carte: 'Absent de la carte', surface: 'Surface', numero: 'Numéro',
  hors_dump: 'Absent du dump',
}
const STATUTS: Record<string, string> = {
  disponible: 'Disponible', aux_encheres: 'Aux enchères', non_disponible: 'Non disponible', inconnu: 'Gris : pas d’information',
}
const ERREURS: Record<string, string> = {
  site_injoignable: 'Site injoignable (robots.txt et carte sans réponse) : rien n’a été lu.',
  aucune_zone: 'La carte n’a rendu aucune zone.',
  reponse_non_json: 'La carte a répondu autre chose que des données (page d’erreur ?).',
}
const erreurLisible = (e: string | null) => (e ? ERREURS[e] ?? (e.startsWith('interdit_robots') ? 'Refusé par le robots.txt du site.' : e) : '')

export function PageCarte() {
  const toast = useToast()
  const vue = useRessource(() => api.get<Vue>('/carte/releves'), [])
  const d = vue.donnees
  const enCours = d?.releves.some((r) => r.statut === 'en_cours') ?? false
  useEffect(() => {                         // un relevé dure environ une minute : on suit son état
    if (!enCours) return
    const t = setInterval(vue.recharger, 5000)
    return () => clearInterval(t)
  }, [enCours]) // eslint-disable-line react-hooks/exhaustive-deps
  const [url, setUrl] = useState('')
  const [lance, setLance] = useState(false)
  const [choisi, setChoisi] = useState<number | null>(null)
  const [confirmer, setConfirmer] = useState<Releve | null>(null)
  const [retirer, setRetirer] = useState(false)
  const [charge, setCharge] = useState(false)
  const applique = d?.releves.find((r) => r.id === d.applique)

  const lancer = async () => {
    setLance(true)
    try {
      await api.post('/carte/releves', url.trim() ? { url: url.trim() } : {})
      toast('Relevé lancé : environ une minute.')
      setTimeout(vue.recharger, 1500)
    } catch (e) { toast(messageErreur(e), true) } finally { setLance(false) }
  }
  const appliquer = async (r: Releve) => {
    setCharge(true)
    try {
      await api.post(`/carte/releves/${r.id}/appliquer`)
      toast(`Relevé n° ${r.id} appliqué : Dalila lit maintenant ces statuts et ces prix.`)
      setConfirmer(null); vue.recharger()
    } catch (e) { toast(messageErreur(e), true) } finally { setCharge(false) }
  }
  const revenir = async () => {
    setCharge(true)
    try {
      await api.post('/carte/retirer')
      toast('Dalila revient au dump de l’AFI.')
      setRetirer(false); vue.recharger()
    } catch (e) { toast(messageErreur(e), true) } finally { setCharge(false) }
  }

  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Carte des lots</h1>
          <p className="sous-titre">Relevés de la carte publique de l’AFI. Un relevé appliqué passe avant le dump pour le statut et le prix des lots.</p>
        </div>
        {d && (applique
          ? <Badge ton="ok" icone="coche">Dalila lit le relevé n° {applique.id} du {dateHeure(applique.fin_le)}</Badge>
          : <Badge icone="info">Dalila lit le dump de l’AFI (aucun relevé appliqué)</Badge>)}
      </div>

      <div className="carte">
        <h2 className="titre-carte">Relire la carte</h2>
        <p className="petit">Source : <code>{d?.source_par_defaut ?? '…'}</code>. Une requête par seconde, robots.txt respecté, champs publics seulement
          (zone, numéro, statut, surface, prix). Rien n’est appliqué sans votre clic.</p>
        <div className="barre-outils" style={{ marginTop: 12 }}>
          <input className="champ" type="url" placeholder="Autre adresse (essai, ex. copie locale)" aria-label="Autre adresse de la carte"
            value={url} onChange={(e) => setUrl(e.target.value)} style={{ minWidth: 320 }} />
          <Bouton variante="primaire" icone="lots" charge={lance} disabled={enCours} onClick={lancer}>
            {enCours ? 'Relevé en cours…' : 'Lancer un relevé'}</Bouton>
          {applique && <Bouton icone="gauche" onClick={() => setRetirer(true)}>Revenir au dump</Bouton>}
        </div>
      </div>

      <div className="carte">
        <h2 className="titre-carte">Relevés</h2>
        {vue.charge && !d ? <Chargement lignes={4} /> : vue.erreur ? (
          <Vide icone="alerte" titre="Relevés indisponibles">{messageErreur(vue.erreur)}</Vide>
        ) : d && d.releves.length === 0 ? <Vide icone="lots" titre="Aucun relevé">Lancez le premier relevé ci-dessus.</Vide> : (
          <div className="tableau-conteneur">
            <table className="tableau tableau-compact">
              <thead><tr><th>Relevé</th><th>Source</th><th>État</th><th className="num">Zones</th><th className="num">Lots</th>
                <th>Écarts avec le dump</th><th /></tr></thead>
              <tbody>
                {d?.releves.map((r) => (
                  <tr key={r.id} aria-selected={choisi === r.id}>
                    <td className="cellule-titre">n° {r.id}<span>{dateHeure(r.debut_le)} · {r.demande_par}</span></td>
                    <td className="petit"><code>{r.source_url}</code></td>
                    <td>
                      {r.statut === 'en_cours' && <Badge ton="info">En cours</Badge>}
                      {r.statut === 'echec' && <><Badge ton="erreur" icone="alerte">Échec</Badge><span className="petit" style={{ display: 'block' }}>{erreurLisible(r.erreur)}</span></>}
                      {r.statut === 'termine' && (r.id === d.applique ? <Badge ton="ok" icone="coche">Appliqué</Badge> : <Badge>Terminé</Badge>)}
                      {r.zones_sans_geometrie.length > 0 && <span className="petit" style={{ display: 'block' }}>
                        {r.zones_sans_geometrie.length} zone{r.zones_sans_geometrie.length > 1 ? 's' : ''} sans lot dessiné</span>}
                    </td>
                    <td className="num">{r.zones !== null ? nombre(r.zones) : '—'}</td>
                    <td className="num">{r.lots !== null ? nombre(r.lots) : '—'}</td>
                    <td>{r.bilan ? <ResumeBilan b={r.bilan} /> : '—'}</td>
                    <td style={{ whiteSpace: 'nowrap' }}>
                      {r.statut === 'termine' && <>
                        <Bouton petit icone="recherche" onClick={() => setChoisi(choisi === r.id ? null : r.id)}>
                          {choisi === r.id ? 'Masquer' : 'Écarts'}</Bouton>{' '}
                        {r.id !== d.applique && <Bouton petit variante="primaire" icone="coche" onClick={() => setConfirmer(r)}>Appliquer</Bouton>}
                      </>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {choisi !== null && <TableEcarts releve={choisi} />}

      <p className="note info"><Icone nom="info" taille={18} />Les tables de l’AFI ne sont jamais modifiées : un relevé est gardé à côté.
        Lot présent sur la carte appliquée : son statut et son prix. Lot que le dump disait disponible ou aux enchères mais absent de la carte,
        ou dans une zone masquée sur la carte : « gris », à confirmer auprès de l’AFI. Surface : toujours celle du dump.</p>

      <Fenetre ouvert={confirmer !== null} surFermer={() => setConfirmer(null)} titre={`Appliquer le relevé n° ${confirmer?.id ?? ''} ?`}
        sousTitre={confirmer ? `${confirmer.source_url} · ${dateHeure(confirmer.fin_le)}` : undefined}
        pied={<><Bouton onClick={() => setConfirmer(null)}>Annuler</Bouton>
          <Bouton variante="primaire" icone="coche" charge={charge} onClick={() => confirmer && appliquer(confirmer)}>Appliquer</Bouton></>}>
        {confirmer?.bilan && <div style={{ display: 'grid', gap: 8 }}>
          <p>Dalila lira tout de suite ces statuts et ces prix, au lieu de ceux du dump :</p>
          <ResumeBilan b={confirmer.bilan} detail />
          {confirmer.source_url !== d?.source_par_defaut && <p className="note"><Icone nom="alerte" taille={18} />
            Ce relevé ne vient pas de la carte officielle ({d?.source_par_defaut}).</p>}
        </div>}
      </Fenetre>
      <Fenetre ouvert={retirer} surFermer={() => setRetirer(false)} titre="Revenir au dump ?"
        pied={<><Bouton onClick={() => setRetirer(false)}>Annuler</Bouton>
          <Bouton variante="primaire" charge={charge} onClick={revenir}>Revenir au dump</Bouton></>}>
        <p>Dalila reprendra les statuts et les prix du dump de l’AFI. Les relevés restent dans la liste et peuvent être réappliqués.</p>
      </Fenetre>
    </>
  )
}

function ResumeBilan({ b, detail }: { b: Bilan; detail?: boolean }) {
  const t = b.par_type
  return (
    <div className="petit" style={{ display: 'grid', gap: 2 }}>
      <span>{nombre(t.statut ?? 0)} statut{(t.statut ?? 0) > 1 ? 's' : ''} · {nombre(t.prix ?? 0)} prix · {nombre(t.absent_de_la_carte ?? 0)} absent{(t.absent_de_la_carte ?? 0) > 1 ? 's' : ''} de la carte</span>
      {detail && Object.entries(b.statuts).map(([k, n]) => {
        const [de, vers] = k.split('->')
        return <span key={k}>{nombre(n)} : {STATUTS[de] ?? de} → {STATUTS[vers] ?? vers}</span>
      })}
      {detail && (t.hors_dump ?? 0) > 0 && <span>{nombre(t.hors_dump ?? 0)} lot(s) de la carte absents du dump (ignorés par Dalila)</span>}
    </div>
  )
}

function TableEcarts({ releve }: { releve: number }) {
  const [type, setType] = useState<TypeEcart | ''>('statut')
  const [page, setPage] = useState(1)
  const req = new URLSearchParams({ page: String(page), par_page: '50' })
  if (type) req.set('type', type)
  const r = useRessource(() => api.get<Ecarts>(`/carte/releves/${releve}/ecarts?${req}`), [releve, req.toString()])
  const d = r.donnees
  const pages = d ? Math.max(1, Math.ceil(d.total / d.par_page)) : 1
  const cote = (c: Cote | null) => c
    ? <>{STATUTS[c.statut] ?? c.statut}<span className="petit" style={{ display: 'block' }}>
        {c.prix_dt_m2 !== null ? `${nombre(Number(c.prix_dt_m2))} DT/m²` : 'sans prix'}{c.surface_m2 ? ` · ${nombre(c.surface_m2)} m²` : ''}</span></>
    : <span className="petit">—</span>
  return (
    <div className="carte">
      <div className="barre-outils">
        <h2 className="titre-carte" style={{ margin: 0 }}>Écarts du relevé n° {releve}</h2>
        <Segmente libelle="Type d’écart" valeur={type} surChange={(v) => { setType(v); setPage(1) }}
          options={[{ valeur: '' as const, libelle: 'Tous' }, ...(Object.keys(TYPES) as TypeEcart[]).map((k) => ({ valeur: k, libelle: TYPES[k] }))]} />
      </div>
      {r.charge && !d ? <Chargement lignes={6} /> : r.erreur ? <Vide icone="alerte" titre="Écarts indisponibles">{messageErreur(r.erreur)}</Vide>
        : d && d.ecarts.length === 0 ? <Vide icone="coche" titre="Aucun écart de ce type" /> : (
          <div className="tableau-conteneur" aria-busy={r.charge}>
            <table className="tableau tableau-compact">
              <thead><tr><th>Lot</th><th>Zone</th><th>Dump de l’AFI</th><th>Carte publique</th><th>Écart</th></tr></thead>
              <tbody>
                {d?.ecarts.map((e) => (
                  <tr key={e.lot_id}>
                    <td className="cellule-titre">{e.dump?.numero ?? e.carte?.numero ?? '—'}<span>n° interne {e.lot_id}</span></td>
                    <td>{e.zone ?? e.zone_id ?? '—'}</td>
                    <td>{cote(e.dump)}</td>
                    <td>{cote(e.carte)}</td>
                    <td>{e.types.map((t) => <Badge key={t} ton={t === 'statut' || t === 'absent_de_la_carte' ? 'attention' : 'neutre'}>{TYPES[t]}</Badge>)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      {d && (
        <div className="pagination">
          <span className="petit">{nombre(d.total)} écart{d.total > 1 ? 's' : ''}{pages > 1 && ` · page ${page} sur ${nombre(pages)}`}</span>
          {pages > 1 && <div style={{ display: 'flex', gap: 8 }}>
            <Bouton petit icone="gauche" aria-label="Page précédente" disabled={page <= 1} onClick={() => setPage(page - 1)} />
            <Bouton petit icone="droite" aria-label="Page suivante" disabled={page >= pages} onClick={() => setPage(page + 1)} />
          </div>}
        </div>
      )}
    </div>
  )
}
