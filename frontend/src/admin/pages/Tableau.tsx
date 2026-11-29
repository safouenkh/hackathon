import { useState } from 'react'
import { api, messageErreur } from '../api'
import { lien, naviguer } from '../routeur'
import type { Compte, FiltreTableau, Tableau } from '../types'
import { Badge, Bouton, Chargement, nombre, Selecteur, useRessource, Vide } from '../ui/composants'
import { Calendrier, decaler, iso } from '../ui/Calendrier'
import { Anneau, CourbesDegradees } from '../ui/Graphique'
import { Icone } from '../ui/Icone'

/* Tableau de bord métier (demande du 29/11) : une grande courbe, quatre graphiques ; tout le reste sert de filtre.
   Des totaux seulement ; on compte des conversations (calcul : backend app/admin/analytique.py). */

/* Couleur fixe par courbe (validée pour le daltonisme, toutes paires, en clair et en sombre le 29/11). */
const COULEURS: Record<string, string> = {
  recherches: 'var(--courbe-1)', projets: 'var(--courbe-2)', preparations: 'var(--courbe-3)', formulaires: 'var(--courbe-4)',
}

function salutation() {
  const h = new Date().getHours()
  return h < 5 || h >= 18 ? 'Bonsoir' : 'Bonjour'
}
const jour = (s: string) => new Date(s).toLocaleDateString('fr-FR')

export function PageTableau({ compte }: { compte: Compte }) {
  const [periode, setPeriode] = useState(() => ({ du: decaler(iso(new Date()), -29), au: iso(new Date()) }))
  const [filtres, setFiltres] = useState<Record<string, string>>({})
  const [masquees, setMasquees] = useState<string[]>([])
  const [plus, setPlus] = useState(false)
  const [simulation, setSimulation] = useState(true)
  const req = new URLSearchParams(periode)
  Object.entries(filtres).forEach(([c, v]) => req.append('filtre', `${c}:${v}`))
  if (!simulation) req.set('simulation', 'false')
  const { donnees: t, erreur, charge } = useRessource(() => api.get<Tableau>(`/tableau?${req}`), [req.toString()])
  const prenom = compte.nom_affiche.split(/\s+/)[0]

  /* Valeur vide ou déjà choisie : le filtre est retiré (un second clic sur un graphique l'annule). */
  const filtrer = (code: string, valeur: string) => setFiltres((f) => {
    const neuf = { ...f }
    if (!valeur || f[code] === valeur) delete neuf[code]
    else neuf[code] = valeur
    return neuf
  })
  const choisir = (code: string, valeur: string) => setFiltres((f) => {
    const neuf = { ...f }
    if (valeur) neuf[code] = valeur
    else delete neuf[code]
    return neuf
  })
  const nbFiltres = Object.keys(filtres).length
  const principaux = t?.filtres.filter((f) => f.principal) ?? []
  const autres = t?.filtres.filter((f) => !f.principal) ?? []
  const autresActifs = autres.filter((f) => filtres[f.code]).length
  const filtre = (f: FiltreTableau) => <Filtre key={f.code} f={f} valeur={filtres[f.code] ?? ''} surChange={(v) => choisir(f.code, v)} />

  return (
    <>
      <div className="entete-page">
        <div>
          <p className="sur-titre">{salutation()}, {prenom}</p>
          <h1 className="titre-page">Tableau de bord</h1>
          <p className="sous-titre">Ce que cherchent les investisseurs, et ce qui aboutit.</p>
        </div>
        <Calendrier du={periode.du} au={periode.au} surChange={(du, au) => setPeriode({ du, au })} />
      </div>

      {t && t.simulation.conversations > 0 && (
        <div className={`bandeau-simulation ${simulation ? 'actif' : ''}`} role="status">
          <Badge ton={simulation ? 'attention' : 'neutre'} icone="info">{simulation ? 'Données simulées incluses' : 'Données réelles seulement'}</Badge>
          <span className="petit">{simulation
            ? `${nombre(t.simulation.conversations)} conversations et ${nombre(t.simulation.formulaires)} formulaires fictifs, générés pour la démonstration, s'ajoutent aux vrais chiffres.`
            : 'La simulation est masquée : seuls les vrais visiteurs sont comptés.'}</span>
          <Bouton variante="discret" onClick={() => setSimulation(!simulation)}>{simulation ? 'Masquer la simulation' : 'Afficher la simulation'}</Bouton>
        </div>
      )}

      {t && (
        <div className="filtres-tableau" role="group" aria-label="Filtres">
          <div className="filtres-ligne">
            {principaux.map(filtre)}
            {autres.length > 0 && <Bouton icone={plus ? 'haut' : 'bas'} aria-expanded={plus} onClick={() => setPlus(!plus)}>
              {plus ? 'Moins de filtres' : 'Plus de filtres'}{autresActifs > 0 ? ` (${autresActifs})` : ''}</Bouton>}
            {nbFiltres > 0 && <Bouton variante="discret" icone="fermer" onClick={() => setFiltres({})}>Effacer les filtres</Bouton>}
          </div>
          {plus && <div className="filtres-ligne filtres-plus">{autres.map(filtre)}</div>}
        </div>
      )}

      {erreur ? <div className="carte"><Vide icone="alerte" titre="Tableau de bord indisponible">{messageErreur(erreur)}</Vide></div>
        : !t ? <div className="carte"><Chargement lignes={10} /></div>
          : <Contenu t={t} charge={charge} filtres={filtres} filtrer={filtrer} masquees={masquees}
              basculer={(cle) => setMasquees((m) => m.includes(cle) ? m.filter((x) => x !== cle) : [...m, cle])} />}
    </>
  )
}

function Filtre({ f, valeur, surChange }: { f: FiltreTableau; valeur: string; surChange: (v: string) => void }) {
  return (
    <div className={`filtre ${valeur ? 'actif' : ''}`}>
      <span className="filtre-nom">{f.libelle}</span>
      <Selecteur libelle={f.libelle} vide="Tout" valeur={valeur} largeur={200} surChange={surChange}
        options={[{ valeur: '', libelle: 'Tout' }, ...f.options.map((o) => ({ valeur: o.valeur, libelle: o.libelle, detail: String(o.n) }))]} />
    </div>
  )
}

function Contenu({ t, charge, filtres, filtrer, masquees, basculer }: {
  t: Tableau; charge: boolean; filtres: Record<string, string>; filtrer: (c: string, v: string) => void
  masquees: string[]; basculer: (cle: string) => void
}) {
  const disponibles = t.series.filter((s) => s.valeurs !== null)
  let visibles = disponibles.filter((s) => !masquees.includes(s.cle))
  if (!visibles.length) visibles = disponibles
  const actifs = t.services.filter((s) => s.consultes || s.preparations || s.formulaires)
  const maxService = Math.max(1, ...actifs.flatMap((s) => [s.consultes, s.preparations, s.formulaires ?? 0]))
  const maxDemande = Math.max(1, ...t.gouvernorats.map((g) => g.demandes))
  const maxOffre = Math.max(1, ...t.gouvernorats.map((g) => g.disponibles))
  const projets = t.secteurs.reduce((n, s) => n + s.n, 0)
  const demandeSurface = t.surfaces.reduce((n, s) => n + s.demandes, 0)
  const maxSurfaceDemande = Math.max(1, ...t.surfaces.map((s) => s.demandes))
  const maxSurfaceOffre = Math.max(1, ...t.surfaces.map((s) => s.disponibles))
  const formulairesHorsFiltre = t.series.some((s) => s.cle === 'formulaires' && s.total === null)

  return (
    <div aria-busy={charge} className="tableau-bord">
      <section className="carte">
        <div className="indicateurs" role="group" aria-label="Indicateurs : cliquez pour afficher ou masquer une courbe">
          {t.series.map((s) => {
            const visible = visibles.some((v) => v.cle === s.cle)
            const ecart = s.precedent === null || s.total === null ? null : s.total - s.precedent
            return (
              <button key={s.cle} type="button" className="indicateur" aria-pressed={visible} disabled={s.total === null} onClick={() => basculer(s.cle)}>
                <span className="indicateur-nom"><span className="pastille-serie" style={{ background: visible ? COULEURS[s.cle] : 'var(--trait-fort)' }} aria-hidden="true" />{s.libelle}</span>
                <span className="indicateur-valeur chiffre">{s.total === null ? '—' : nombre(s.total)}</span>
                {(s.total === null || ecart !== null) && <span className="indicateur-note">
                  {s.total === null || ecart === null ? 'ne se filtre pas ainsi' : ecart === 0 ? 'stable' : `${ecart > 0 ? '+' : '−'}${nombre(Math.abs(ecart))} sur la période précédente`}
                </span>}
              </button>)
          })}
        </div>
        <CourbesDegradees points={t.points} description={`Activité ${t.grain === 'heure' ? 'par heure' : 'par jour'} sur la période`}
          series={visibles.map((s) => ({ cle: s.cle, libelle: s.libelle, couleur: COULEURS[s.cle], valeurs: s.valeurs ?? [] }))} />
      </section>

      <div className="grille grille-egale">
        <section className="carte">
          <h2 className="titre-carte">Demande et offre par gouvernorat</h2>
          <p className="petit">Cliquez sur un gouvernorat pour filtrer.</p>
          {!t.gouvernorats.length ? <Vide icone="lieu" titre="Aucun gouvernorat recherché" /> : (
            <div className="duel">
              <div className="duel-tete" aria-hidden="true"><span>Gouvernorat</span><span>Conversations</span><span>Lots disponibles</span></div>
              <ul>{t.gouvernorats.slice(0, 8).map((g) => (
                <li key={g.gouvernorat}>
                  <button type="button" aria-pressed={filtres.gouvernorat === g.gouvernorat} onClick={() => filtrer('gouvernorat', g.gouvernorat)}
                    aria-label={`${g.gouvernorat} : ${g.demandes} conversation(s), ${g.disponibles} lot(s) disponible(s), ${g.aux_encheres} aux enchères`}>
                    <span className="duel-nom">{g.gouvernorat}</span>
                    <span className="duel-mesure"><i style={{ width: `${(100 * g.demandes) / maxDemande}%` }} className="demande" /><b className="chiffre">{nombre(g.demandes)}</b></span>
                    <span className="duel-mesure">{g.disponibles === 0
                      ? <Badge ton="attention" icone="alerte" long>aucun{g.aux_encheres ? ` · ${g.aux_encheres} aux enchères` : ''}</Badge>
                      : <><i style={{ width: `${(100 * g.disponibles) / maxOffre}%` }} className="offre" /><b className="chiffre">{nombre(g.disponibles)}</b></>}</span>
                  </button>
                </li>))}</ul>
            </div>)}
          <p className="petit source">Disponibilités indicatives, à reconfirmer · {t.offre_source.type === 'carte_publique' ? `carte publique du ${jour(t.offre_source.date)}` : `dump de l'AFI du ${jour(t.offre_source.date)}`}</p>
        </section>

        <section className="carte">
          <h2 className="titre-carte">Secteurs des projets</h2>
          <p className="petit">Cliquez sur un secteur pour filtrer.</p>
          {!projets && !filtres.secteur ? <Vide icone="promoteurs" titre="Aucun secteur indiqué" /> : (
            <Anneau parts={t.secteurs} centre={projets > 1 ? 'projets' : 'projet'} choisi={filtres.secteur} surChoix={(c) => filtrer('secteur', c)}
              description={`Secteurs des projets. ${t.secteurs.map((s) => `${s.libelle} : ${s.n}`).join(', ')}`} />)}
        </section>

        <section className="carte">
          <h2 className="titre-carte">Services de l'AFI</h2>
          <ul className="legende-services" aria-hidden="true">
            <li><span className="pastille-serie consultes" />Consultés</li><li><span className="pastille-serie preparations" />Démarches lancées</li>
            <li><span className="pastille-serie envois" />Formulaires reçus</li>
          </ul>
          {!actifs.length ? <Vide icone="demarches" titre="Aucun service demandé" /> : (
            <ul className="services-barres">{actifs.map((s) => (
              <li key={s.code}>
                <button type="button" aria-pressed={filtres.service === s.code} onClick={() => filtrer('service', s.code)}
                  aria-label={`${s.nom} : ${s.consultes} consultation(s), ${s.preparations} démarche(s) lancée(s), ${s.formulaires === null ? 'formulaires non filtrables' : `${s.formulaires} formulaire(s)`}`}>
                  <span className="services-nom">{s.nom}</span>
                  {([['consultes', s.consultes], ['preparations', s.preparations], ['envois', s.formulaires]] as const).map(([c, n]) => !n ? null : (
                    <span key={c} className="services-barre"><i className={c} style={{ width: `${(100 * n) / maxService}%` }} /><b className="chiffre">{n}</b></span>))}
                </button>
              </li>))}</ul>)}
          {actifs.length < t.services.length && <p className="petit source">{t.services.length - actifs.length} service(s) sans demande sur la période.</p>}
        </section>

        <section className="carte">
          <h2 className="titre-carte">Surfaces demandées et lots disponibles</h2>
          <p className="petit">L'offre répond-elle aux tailles demandées{filtres.gouvernorat ? ` à ${filtres.gouvernorat}` : ''} ? Cliquez sur une surface pour filtrer.</p>
          {!demandeSurface && !filtres.surface_m2 ? <Vide icone="lieu" titre="Aucune surface indiquée" /> : (
            <div className="duel">
              <div className="duel-tete" aria-hidden="true"><span>Surface</span><span>Conversations</span><span>Lots disponibles</span></div>
              <ul>{t.surfaces.map((s) => (
                <li key={s.cle}>
                  <button type="button" aria-pressed={filtres.surface_m2 === s.cle} onClick={() => filtrer('surface_m2', s.cle)}
                    aria-label={`${s.libelle} : ${s.demandes} conversation(s), ${s.disponibles} lot(s) disponible(s)`}>
                    <span className="duel-nom">{s.libelle}</span>
                    <span className="duel-mesure"><i style={{ width: `${(100 * s.demandes) / maxSurfaceDemande}%` }} className="demande" /><b className="chiffre">{nombre(s.demandes)}</b></span>
                    <span className="duel-mesure">{s.disponibles === 0
                      ? <Badge ton="attention" icone="alerte" long>aucun</Badge>
                      : <><i style={{ width: `${(100 * s.disponibles) / maxSurfaceOffre}%` }} className="offre" /><b className="chiffre">{nombre(s.disponibles)}</b></>}</span>
                  </button>
                </li>))}</ul>
            </div>)}
          <p className="petit source">Surface : la dernière dite dans la conversation. Lots disponibles {filtres.gouvernorat ? `du gouvernorat` : 'de toutes les zones'}, même statut que Dalila, indicatifs.</p>
        </section>
      </div>

      <p className="petit note-tableau"><Icone nom="info" taille={16} />
        Des totaux seulement, essais compris ; une conversation compte une fois.
        {t.simulation.incluse && ' Les chiffres comprennent l’usage simulé : ses proportions sont des hypothèses, pas des mesures.'}
        {filtres.origine && ' Tunisien ou étranger : seulement quand la personne l’a dit dans l’entretien.'}
        {t.incomplete && ` Les conversations des visiteurs sont effacées après ${t.conservation_jours} jours : cette période est incomplète.`}
        {!t.comparable && ' Pas de comparaison avec la période précédente (données incomplètes).'}
        {t.premiere_donnee && ` Plus ancienne donnée : ${jour(t.premiere_donnee)}.`}
        {formulairesHorsFiltre && ' Un formulaire n’est relié à aucune conversation : il se filtre seulement par service et gouvernorat.'}
        {t.tronque && ' Volume très élevé : seuls les appels les plus récents sont comptés.'}
        {' '}<a href={lien('/formulaires')} onClick={(e) => { e.preventDefault(); naviguer('/formulaires') }}>Voir les formulaires reçus</a>
      </p>
    </div>
  )
}
