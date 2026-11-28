import { useState } from 'react'
import { api, messageErreur } from '../api'
import { Badge, Bouton, Chargement, dateCourte, dateHeure, Fenetre, Interrupteur, Segmente, Selecteur, useRessource, useToast, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'

interface Regime {
  code: string; intitule: string; motif: string; en_vigueur: boolean; remplace_par: string | null
  remplace_par_intitule: string | null; source_cle: string | null; source_titre: string | null; source_date: string | null
  citation: string | null; citation_verifiee: boolean
}
interface Decision {
  decision: 'regime_actuel' | 'ancien_regime'; regime: string | null; remplace_par_document: number | null
  remplace_par_titre: string | null; decide_par: string; decide_le: string
}
interface Passage {
  document_id: number; empreinte: string; titre: string; organisation: string; url: string | null
  section: string[] | null; texte: string; detection: string | null; decision: Decision | null
}
interface AReprendre { document_id: number; empreinte: string; extrait: string; decision: string; regime: string | null; decide_par: string; decide_le: string; titre: string }
interface Reponse { regimes: Regime[]; passages: Passage[]; a_reprendre: AReprendre[]; documents: { id: number; titre: string; organisation: string }[] }
type Filtre = 'tous' | 'a_trancher' | 'tranches'

export function PageRegimes() {
  const { donnees, erreur, charge, recharger } = useRessource(() => api.get<Reponse>('/regimes'), [])
  const [filtre, setFiltre] = useState<Filtre>('a_trancher')
  const [edition, setEdition] = useState<(Regime & { nouveau: boolean }) | null>(null)
  const d = donnees
  const nomRegime = new Map((d?.regimes ?? []).map((r) => [r.code, r.intitule]))
  const passages = (d?.passages ?? []).filter((p) => filtre === 'tous' || (filtre === 'tranches') === !!p.decision)
  const aTrancher = (d?.passages ?? []).filter((p) => !p.decision).length

  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Ancien régime</h1>
          <p className="sous-titre">Les textes d'un régime remplacé ne sont jamais donnés comme règle actuelle. Rien n'est supprimé : une ancienne règle pointe vers celle qui la remplace.</p>
        </div>
        <Bouton variante="secondaire" icone="plus" onClick={() => setEdition({ code: '', intitule: '', motif: '', en_vigueur: true, remplace_par: null,
          remplace_par_intitule: null, source_cle: null, source_titre: null, source_date: null, citation: null, citation_verifiee: false, nouveau: true })}>
          Nouveau régime</Bouton>
      </div>
      {charge && !d ? <div className="carte"><Chargement lignes={8} /></div> : erreur ? (
        <div className="carte"><Vide icone="alerte" titre="Régimes indisponibles">{messageErreur(erreur)}</Vide></div>
      ) : d && (
        <div className="grille">
          <div className="grille grille-cartes">
            {d.regimes.map((r) => (
              <article key={r.code} className="carte regime">
                <div className="carte-tete" style={{ margin: 0 }}>
                  <div><h2 className="titre-carte">{r.intitule}</h2><span className="code">{r.code}</span></div>
                  <Bouton petit variante="discret" icone="modifier" aria-label={`Modifier ${r.intitule}`} onClick={() => setEdition({ ...r, nouveau: false })} />
                </div>
                <div className="badges">
                  {r.en_vigueur ? <Badge ton="ok" icone="coche">En vigueur</Badge>
                    : <Badge long ton="attention">Remplacé{r.remplace_par_intitule ? ` par : ${r.remplace_par_intitule}` : ''}</Badge>}
                </div>
                {r.citation && (
                  <figure className="citation">
                    <blockquote>« {r.citation} »</blockquote>
                    <figcaption className="petit">{r.source_titre ?? r.source_cle}{r.source_date && ` · ${dateCourte(r.source_date)}`}</figcaption>
                    {r.citation_verifiee ? <Badge ton="ok" icone="coche">Phrase trouvée dans la source</Badge>
                      : <Badge long ton="erreur" icone="alerte">Phrase absente de la source : Dalila ne l'affirme plus</Badge>}
                  </figure>
                )}
                <p className="petit" style={{ margin: 0 }}>Reconnu dans un texte par : <span className="code">{r.motif}</span></p>
              </article>
            ))}
          </div>

          <section className="carte">
            <div className="carte-tete">
              <div><h2 className="titre-carte">Passages à relire</h2>
                <p className="petit" style={{ margin: 0 }}>Pages lues par l'outil « avantages » qui citent un régime remplacé. Votre décision prime sur la reconnaissance automatique et suit le texte même si la page est redécoupée.</p></div>
              <div className="organismes" style={{ margin: 0 }} role="group" aria-label="Filtrer les passages">
                {([['a_trancher', 'À trancher', aTrancher], ['tranches', 'Tranchés', (d.passages.length - aTrancher)], ['tous', 'Tous', d.passages.length]] as const)
                  .map(([v, l, n]) => <button key={v} type="button" className="puce-organisme" aria-pressed={filtre === v} onClick={() => setFiltre(v)}>
                    {l}<span className="chiffre">{n}</span></button>)}
              </div>
            </div>
            {passages.length === 0 ? <Vide icone="coche" titre={filtre === 'a_trancher' ? 'Tout est tranché' : 'Aucun passage'} /> : (
              <div className="passages">
                {passages.map((p) => <CartePassage key={`${p.document_id}-${p.empreinte}`} p={p} regimes={d.regimes}
                  documents={d.documents} nomRegime={nomRegime} surChange={recharger} />)}
              </div>
            )}
          </section>

          {d.a_reprendre.length > 0 && (
            <section className="carte">
              <div className="carte-tete"><div><h2 className="titre-carte">Décisions à reprendre</h2>
                <p className="petit" style={{ margin: 0 }}>Le texte de ces passages a changé (nouvelle version de la page) : la décision ne s'applique plus. Relisez le nouveau passage ci-dessus.</p></div></div>
              <ul className="liste">
                {d.a_reprendre.map((x) => (
                  <li key={`${x.document_id}-${x.empreinte}`}><span className="point" />
                    <span><strong>{x.titre}</strong> · {x.decision === 'ancien_regime' ? 'ancien régime' : 'règle actuelle'} ({x.decide_par}, {dateHeure(x.decide_le)})
                      <span className="petit" style={{ display: 'block' }}>{x.extrait.slice(0, 240)}{x.extrait.length > 240 ? '…' : ''}</span></span></li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}
      {edition && d && <FenetreRegime regime={edition} regimes={d.regimes} surFermer={() => setEdition(null)}
        surEnregistre={() => { setEdition(null); recharger() }} />}
    </>
  )
}

function CartePassage({ p, regimes, documents, nomRegime, surChange }:
  { p: Passage; regimes: Regime[]; documents: Reponse['documents']; nomRegime: Map<string, string>; surChange: () => void }) {
  const toast = useToast()
  const anciens = regimes.filter((r) => !r.en_vigueur)
  const [choix, setChoix] = useState<'regime_actuel' | 'ancien_regime'>(p.decision?.decision ?? (p.detection ? 'ancien_regime' : 'regime_actuel'))
  const [regime, setRegime] = useState(p.decision?.regime ?? p.detection ?? anciens[0]?.code ?? '')
  const [remplace, setRemplace] = useState(p.decision?.remplace_par_document ? String(p.decision.remplace_par_document) : '')
  const [ouvert, setOuvert] = useState(false)
  const [charge, setCharge] = useState('')
  const lien = p.url && /^https?:\/\//i.test(p.url) ? p.url : null
  const executer = async (quoi: string, f: () => Promise<unknown>, message: string) => {
    setCharge(quoi)
    try { await f(); toast(message); surChange() } catch (e) { toast(messageErreur(e), true) } finally { setCharge('') }
  }
  return (
    <article className="passage">
      <div className="passage-tete">
        <div>
          <strong dir="auto">{p.titre}</strong>
          <span className="petit"> · {p.organisation}{p.section?.length ? ` · ${p.section.join(' › ')}` : ''}</span>
        </div>
        <div className="badges">
          {p.detection && <Badge long ton="attention">Reconnu : {nomRegime.get(p.detection) ?? p.detection}</Badge>}
          {p.decision ? <Badge ton={p.decision.decision === 'ancien_regime' ? 'info' : 'ok'} icone="verifier">
            {p.decision.decision === 'ancien_regime' ? 'Ancien régime' : 'Règle actuelle'} · {p.decision.decide_par}</Badge>
            : <Badge ton="neutre">Non tranché</Badge>}
          {lien && <a className="bouton discret petit-b icone" href={lien} target="_blank" rel="noopener noreferrer" aria-label={`Ouvrir la page : ${p.titre}`}>
            <Icone nom="externe" taille={18} /></a>}
        </div>
      </div>
      <p className={`fiche-reponse ${ouvert ? 'ouverte' : ''}`} style={{ marginLeft: 0 }} dir="auto">{p.texte}</p>
      {p.texte.length > 260 && <button type="button" className="lien-bouton" aria-expanded={ouvert} onClick={() => setOuvert(!ouvert)}>
        {ouvert ? 'Réduire' : 'Lire tout le passage'}</button>}
      <div className="passage-decision">
        <Segmente libelle="Décision" valeur={choix} surChange={setChoix}
          options={[{ valeur: 'ancien_regime', libelle: 'Ancien régime' }, { valeur: 'regime_actuel', libelle: 'Règle actuelle' }]} />
        {choix === 'ancien_regime' && <>
          <Selecteur libelle="Régime remplacé" vide="Régime" valeur={regime} surChange={setRegime}
            options={anciens.map((r) => ({ valeur: r.code, libelle: r.intitule }))} />
          <Selecteur libelle="Remplacé par" vide="Remplacé par (facultatif)" valeur={remplace} largeur={340} surChange={setRemplace}
            options={[{ valeur: '', libelle: 'Remplacé par : non précisé' },
              ...documents.filter((x) => x.id !== p.document_id).map((x) => ({ valeur: String(x.id), libelle: x.titre, detail: x.organisation }))]} />
        </>}
        <span className="espace" />
        {p.decision && <Bouton petit variante="discret" charge={charge === 'retirer'} onClick={() => executer('retirer',
          () => api.post('/regimes/decisions/retirer', { document_id: p.document_id, empreinte: p.empreinte }), 'Décision retirée : la reconnaissance automatique reprend')}>
          Retirer</Bouton>}
        <Bouton petit variante="primaire" charge={charge === 'decider'} disabled={choix === 'ancien_regime' && !regime} onClick={() => executer('decider',
          () => api.post('/regimes/decisions', { document_id: p.document_id, empreinte: p.empreinte, decision: choix,
            regime: choix === 'ancien_regime' ? regime : null, remplace_par_document: choix === 'ancien_regime' && remplace ? Number(remplace) : null }),
          choix === 'ancien_regime' ? 'Classé ancien régime : jamais donné comme règle actuelle' : 'Classé règle actuelle')}>
          {p.decision ? 'Mettre à jour' : 'Trancher'}</Bouton>
      </div>
    </article>
  )
}

function FenetreRegime({ regime, regimes, surFermer, surEnregistre }:
  { regime: Regime & { nouveau: boolean }; regimes: Regime[]; surFermer: () => void; surEnregistre: () => void }) {
  const toast = useToast()
  const [v, setV] = useState({ code: regime.code, intitule: regime.intitule, motif: regime.motif, en_vigueur: regime.en_vigueur,
    remplace_par: regime.remplace_par ?? '', source_cle: regime.source_cle ?? '', citation: regime.citation ?? '' })
  const [charge, setCharge] = useState(false)
  const codeOk = !regime.nouveau || /^[a-z][a-z0-9_]{1,40}$/.test(v.code)
  const sourceOk = (!!v.source_cle.trim()) === (!!v.citation.trim()) && (!v.remplace_par || (!!v.citation.trim() && !v.en_vigueur))
  const pret = codeOk && v.intitule.trim().length >= 3 && v.motif.trim().length >= 2 && sourceOk && (!v.citation || v.citation.trim().length >= 20)
  const enregistrer = async () => {
    setCharge(true)
    const corps = { intitule: v.intitule, motif: v.motif, en_vigueur: v.en_vigueur, remplace_par: v.remplace_par || null,
      source_cle: v.source_cle.trim() || null, citation: v.citation.trim() || null }
    try {
      if (regime.nouveau) await api.post('/regimes', { ...corps, code: v.code })
      else await api.put(`/regimes/${regime.code}`, corps)
      toast('Régime enregistré'); surEnregistre()
    } catch (e) { toast(messageErreur(e), true) } finally { setCharge(false) }
  }
  return (
    <Fenetre ouvert surFermer={surFermer} titre={regime.nouveau ? 'Nouveau régime' : `Modifier : ${regime.intitule}`}
      sousTitre="Un remplacement doit citer la phrase exacte d'une source en base : elle est vérifiée à l'enregistrement."
      pied={<><Bouton variante="discret" onClick={surFermer}>Annuler</Bouton>
        <Bouton variante="primaire" charge={charge} disabled={!pret} onClick={enregistrer}>Enregistrer</Bouton></>}>
      {regime.nouveau && <div className="groupe">
        <label className="etiquette" htmlFor="rg-code">Code</label>
        <input id="rg-code" className="champ code" maxLength={41} value={v.code} aria-invalid={!!v.code && !codeOk}
          onChange={(e) => setV({ ...v, code: e.target.value.trim() })} placeholder="ex. loi_2026_12" />
      </div>}
      <div className="groupe">
        <label className="etiquette" htmlFor="rg-int">Intitulé</label>
        <input id="rg-int" className="champ" maxLength={300} value={v.intitule} onChange={(e) => setV({ ...v, intitule: e.target.value })} />
      </div>
      <div className="groupe">
        <label className="etiquette" htmlFor="rg-motif">Reconnu dans un texte par (expression régulière)</label>
        <input id="rg-motif" className="champ code" maxLength={500} value={v.motif} onChange={(e) => setV({ ...v, motif: e.target.value })} />
        <p className="aide">Ex. <span className="code">93\s*-\s*120</span> reconnaît « 93-120 » et « 93 - 120 ».</p>
      </div>
      <div className="groupe" style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
        <Interrupteur actif={v.en_vigueur} libelle="Régime en vigueur" surChange={(x) => setV({ ...v, en_vigueur: x, remplace_par: x ? '' : v.remplace_par })} />
        <span>{v.en_vigueur ? 'En vigueur' : 'Remplacé'}</span>
      </div>
      {!v.en_vigueur && <div className="groupe">
        <span className="etiquette">Remplacé par</span>
        <Selecteur libelle="Remplacé par" vide="Non précisé" valeur={v.remplace_par} surChange={(x) => setV({ ...v, remplace_par: x })}
          options={[{ valeur: '', libelle: 'Non précisé' }, ...regimes.filter((r) => r.code !== regime.code).map((r) => ({ valeur: r.code, libelle: r.intitule }))]} />
      </div>}
      <div className="groupe">
        <label className="etiquette" htmlFor="rg-src">Document source (clé)</label>
        <input id="rg-src" className="champ code" maxLength={200} value={v.source_cle} onChange={(e) => setV({ ...v, source_cle: e.target.value.trim() })}
          placeholder="ex. connaissance:55" />
      </div>
      <div className="groupe">
        <label className="etiquette" htmlFor="rg-cit">Phrase exacte de la source</label>
        <textarea id="rg-cit" className="champ" maxLength={1000} value={v.citation} onChange={(e) => setV({ ...v, citation: e.target.value })} />
        {!sourceOk && <p className="message-champ">Un remplacement demande un document source et sa phrase exacte.</p>}
      </div>
    </Fenetre>
  )
}
