import { useEffect, useState } from 'react'
import { api, messageErreur } from '../api'
import type { Moteur } from '../types'
import { Badge, Bouton, Chargement, dateHeure, Segmente, Selecteur, useRessource, useToast, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'

const taille = (o: number) => (o >= 1e9 ? `${(o / 1e9).toFixed(1).replace('.', ',')} Go` : `${Math.round(o / 1e6)} Mo`)

export function PageMoteur() {
  const toast = useToast()
  const { donnees: m, erreur, charge, recharger } = useRessource(() => api.get<Moteur>('/moteur'), [])
  const [moteur, setMoteur] = useState<'ollama' | 'gemini'>('ollama')
  const [local, setLocal] = useState('')
  const [gemini, setGemini] = useState('')
  const [envoi, setEnvoi] = useState(false)
  useEffect(() => { if (m) { setMoteur(m.llm_moteur); setLocal(m.ollama_model ?? ''); setGemini(m.gemini_model ?? '') } }, [m])
  const change = m && (moteur !== m.llm_moteur || local !== (m.ollama_model ?? '') || gemini !== (m.gemini_model ?? ''))
  const enregistrer = async () => {
    setEnvoi(true)
    try {
      await api.put('/moteur', { llm_moteur: moteur, ollama_model: local || null, gemini_model: gemini || null })
      toast(moteur === 'ollama' ? 'Dalila utilise maintenant le modèle local' : 'Dalila utilise maintenant Gemini'); recharger()
    } catch (e) { toast(messageErreur(e), true) } finally { setEnvoi(false) }
  }
  const trace = m?.enregistre.llm_moteur

  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Moteur IA</h1>
          <p className="sous-titre">Le modèle qui rédige les réponses de Dalila. Les chiffres viennent toujours des outils et sont contrôlés.</p>
        </div>
      </div>
      {charge && !m ? <div className="carte"><Chargement lignes={6} /></div>
        : erreur || !m ? <div className="carte"><Vide icone="alerte" titre="Réglage indisponible">{messageErreur(erreur)}</Vide></div> : (
        <div className="grille grille-2">
          <div className="carte">
            <h2 className="titre-carte" style={{ marginBottom: 16 }}>Moteur utilisé</h2>
            <Segmente libelle="Moteur du LLM" valeur={moteur} surChange={setMoteur}
              options={[{ valeur: 'ollama', libelle: 'Local', icone: 'local' }, { valeur: 'gemini', libelle: 'Gemini', icone: 'nuage' }]} />
            <div style={{ marginTop: 24 }}>
              {moteur === 'ollama' ? (
                <div className="groupe">
                  <span className="etiquette" id="modele-local">Modèle local (Ollama)</span>
                  {m.modeles_locaux.length > 0 ? (
                    <Selecteur libelle="Modèle local" vide="Choisir un modèle" valeur={local} surChange={setLocal} largeur={320}
                      options={m.modeles_locaux.map((x) => ({ valeur: x.nom, libelle: x.nom, detail: taille(x.taille) }))} />
                  ) : (
                    <input className="champ" aria-labelledby="modele-local" placeholder="ex. qwen3.5:4b" value={local}
                      onChange={(e) => setLocal(e.target.value.trim())} />
                  )}
                  <p className="aide">{m.ollama_joignable
                    ? `${m.modeles_locaux.length} modèle${m.modeles_locaux.length > 1 ? 's' : ''} installé${m.modeles_locaux.length > 1 ? 's' : ''} sur ce poste.`
                    : "Ollama ne répond pas sur ce poste : lancez-le, puis rechargez la page."}</p>
                </div>
              ) : (
                <div className="groupe">
                  <label className="etiquette" htmlFor="modele-gemini">Modèle Gemini</label>
                  <input id="modele-gemini" className="champ" value={gemini} onChange={(e) => setGemini(e.target.value.trim())} />
                  <p className="aide">{m.cle_gemini_presente ? 'Clé Gemini présente sur le serveur.' : 'Aucune clé Gemini sur le serveur : Dalila ne pourra pas répondre.'}</p>
                </div>
              )}
            </div>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 10 }}>
              <Bouton variante="discret" disabled={!change} onClick={() => { setMoteur(m.llm_moteur); setLocal(m.ollama_model ?? ''); setGemini(m.gemini_model ?? '') }}>Annuler</Bouton>
              <Bouton variante="primaire" charge={envoi} disabled={!change || (moteur === 'ollama' && !local)} onClick={enregistrer}>Appliquer</Bouton>
            </div>
          </div>
          <div className="carte">
            <h2 className="titre-carte" style={{ marginBottom: 14 }}>État</h2>
            <ul className="liste">
              <li><Icone nom="local" /><div><strong>Modèle local</strong><div className="petit">Les questions restent sur ce poste.</div></div>
                <span className="espace" />{!m.ollama_joignable ? <Badge ton="attention" icone="alerte">Arrêté</Badge>
                  : m.modeles_locaux.length ? <Badge ton="ok" icone="coche">Prêt</Badge>
                  : <Badge ton="attention" icone="alerte">Aucun modèle</Badge>}</li>
              <li><Icone nom="nuage" /><div><strong>Gemini</strong><div className="petit">Service de Google, pour comparer. Les données personnelles sont retirées avant l'envoi.</div></div>
                <span className="espace" />{m.cle_gemini_presente ? <Badge ton="ok" icone="coche">Clé présente</Badge> : <Badge>Sans clé</Badge>}</li>
            </ul>
            <p className="petit" style={{ marginBottom: 0 }}>{trace ? `Dernier changement : ${trace.modifie_par}, ${dateHeure(trace.modifie_le)}.` : 'Réglage du fichier de configuration du serveur (aucun changement depuis la page admin).'}</p>
          </div>
        </div>
      )}
    </>
  )
}
