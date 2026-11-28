import { api } from '../api'
import { lien, naviguer } from '../routeur'
import type { Compte, Tableau } from '../types'
import { Badge, Chargement, dateHeure, nombre, useRessource, Vide } from '../ui/composants'
import { ColonnesParJour } from '../ui/Graphique'
import { Icone } from '../ui/Icone'
import { ACTIONS, OBJETS } from './libelles'

function salutation() {
  const h = new Date().getHours()
  return h < 5 || h >= 18 ? 'Bonsoir' : 'Bonjour'
}

export function PageTableau({ compte }: { compte: Compte }) {
  const { donnees: t, erreur, charge } = useRessource(() => api.get<Tableau>('/tableau'), [])
  const prenom = compte.nom_affiche.split(/\s+/)[0]
  return (
    <>
      <div className="entete-page">
        <div>
          <p className="sur-titre">{salutation()}, {prenom}</p>
          <h1 className="titre-page">Tableau de bord</h1>
          <p className="sous-titre">Ce que Dalila sait, ce qui reste à vérifier, ce que les investisseurs demandent.</p>
        </div>
        {t && <Badge ton={t.moteur.llm_moteur === 'ollama' ? 'ok' : 'info'} icone={t.moteur.llm_moteur === 'ollama' ? 'local' : 'nuage'}>
          {t.moteur.llm_moteur === 'ollama' ? 'Modèle local' : 'Gemini'} · {t.moteur.modele || 'non choisi'}</Badge>}
      </div>

      {erreur ? <div className="carte"><Vide icone="alerte" titre="Tableau de bord indisponible">La base ne répond pas.</Vide></div> : (
        <>
          <section className="grille grille-stats" aria-label="Indicateurs">
            <Stat icone="documents" ton="bleu" libelle="Documents" valeur={t?.documents}
              detail={t && t.documents_sans_categorie > 0 ? `${t.documents_sans_categorie} sans catégorie` : 'tous classés'} />
            <Stat icone="question" ton="orange" libelle="Questions sans réponse" valeur={t?.besoins_non_couverts}
              detail="notées par Dalila" />
            <Stat icone="verifier" ton="rouge" libelle="Points à vérifier" valeur={t?.points_a_verifier} vers="/formulaires"
              detail="dans les démarches publiées" />
            <Stat icone="envoi" ton="vert" libelle="Formulaires reçus" valeur={t?.demandes} vers="/formulaires" detail="envoyés par les investisseurs" />
          </section>

          <section className="grille grille-2 grille-haut" style={{ marginTop: 20 }}>
            <div className="carte">
              <div className="carte-tete">
                <div><h2 className="titre-carte">Questions sans réponse</h2><p className="petit" style={{ margin: 0 }}>30 derniers jours, par jour</p></div>
              </div>
              {charge || !t ? <Chargement lignes={5} /> : <ColonnesParJour points={t.besoins_par_jour} unite="Questions sans réponse" />}
            </div>
            <div className="carte">
              <div className="carte-tete"><h2 className="titre-carte">Dernières questions</h2></div>
              {charge || !t ? <Chargement /> : t.derniers_besoins.length === 0
                ? <Vide icone="coche" titre="Aucune question sans réponse" />
                : <ul className="liste">{t.derniers_besoins.map((b) => (
                    <li key={b.id}><span className="point" aria-hidden="true" />
                      <div><div dir="auto">{b.question}</div><div className="petit">{dateHeure(b.note_le)}{b.langue ? ` · ${b.langue}` : ''}</div></div>
                    </li>))}</ul>}
            </div>
          </section>

          <section className="grille grille-2" style={{ marginTop: 20 }}>
            <div className="carte">
              <div className="carte-tete">
                <h2 className="titre-carte">Activité récente</h2>
                <a href={lien('/journal')} onClick={(e) => { e.preventDefault(); naviguer('/journal') }}>Tout le journal</a>
              </div>
              {charge || !t ? <Chargement /> : t.journal.length === 0 ? <Vide titre="Aucune action pour l'instant" /> : (
                <div className="tableau-conteneur">
                  <table className="tableau">
                    <thead><tr><th>Action</th><th>Élément</th><th>Par</th><th>Quand</th></tr></thead>
                    <tbody>{t.journal.map((j) => (
                      <tr key={j.id}>
                        <td><Badge ton={ACTIONS[j.action]?.ton ?? 'neutre'}>{ACTIONS[j.action]?.libelle ?? j.action}</Badge></td>
                        <td>{OBJETS[j.objet] ?? j.objet}{j.objet_id ? <span className="code"> · {j.objet_id}</span> : null}</td>
                        <td>{j.compte}</td><td className="petit">{dateHeure(j.le)}</td>
                      </tr>))}</tbody>
                  </table>
                </div>)}
            </div>
            <div className="carte">
              <div className="carte-tete">
                <h2 className="titre-carte">Documents par catégorie</h2>
              </div>
              {charge || !t ? <Chargement /> : (
                <ul className="liste">{t.categories.map((k) => (
                  <li key={k.id} style={{ display: 'block' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, marginBottom: 6 }}>
                      <span>{k.nom}{!k.actif && <span className="petit"> · désactivée</span>}</span>
                      <span className="chiffre">{nombre(k.documents)}</span>
                    </div>
                    <div className="jauge" aria-hidden="true"><span style={{ width: `${(100 * k.documents) / Math.max(1, t.documents)}%` }} /></div>
                  </li>))}</ul>)}
            </div>
          </section>
        </>
      )}
    </>
  )
}

function Stat({ icone, ton, libelle, valeur, detail, vers }:
  { icone: string; ton: string; libelle: string; valeur?: number; detail: string; vers?: string }) {
  const contenu = (
    <>
      <span className={`pastille-icone ${ton}`}><Icone nom={icone} taille={24} /></span>
      <div>
        <p className="stat-libelle">{libelle}</p>
        <p className="stat-valeur chiffre">{valeur === undefined ? <span className="squelette" style={{ display: 'inline-block', width: 64, height: 30 }} /> : nombre(valeur)}</p>
        <p className="petit" style={{ margin: 0 }}>{detail}</p>
      </div>
    </>
  )
  return vers
    ? <a className="carte stat" href={lien(vers)} onClick={(e) => { e.preventDefault(); naviguer(vers) }}>{contenu}</a>
    : <div className="carte stat">{contenu}</div>
}
