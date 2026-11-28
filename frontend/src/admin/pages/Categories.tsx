import { useState } from 'react'
import { api, messageErreur } from '../api'
import { naviguer } from '../routeur'
import type { Categorie } from '../types'
import { Badge, Bouton, Case, Chargement, Fenetre, Interrupteur, nombre, useRessource, useToast, Vide } from '../ui/composants'
import { Icone } from '../ui/Icone'
import { OUTILS } from './libelles'

interface Liste { categories: Categorie[]; outils: string[] }
interface Brouillon { code: string; nom: string; description: string; outils: string[]; ordre: number }

const versCode = (nom: string) => nom.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()
  .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '').replace(/^(\d)/, 'c_$1').slice(0, 40)

export function PageCategories() {
  const toast = useToast()
  const { donnees, erreur, charge, recharger } = useRessource(() => api.get<Liste>('/categories'), [])
  const [edition, setEdition] = useState<{ id: number | null; b: Brouillon } | null>(null)
  const [enCours, setEnCours] = useState<number | null>(null)

  const basculer = async (k: Categorie, actif: boolean) => {
    setEnCours(k.id)
    try { await api.patch(`/categories/${k.id}`, { actif }); toast(actif ? `« ${k.nom} » activée` : `« ${k.nom} » désactivée`); recharger() }
    catch (e) { toast(messageErreur(e), true) } finally { setEnCours(null) }
  }
  const nouvelle = () => setEdition({ id: null, b: { code: '', nom: '', description: '', outils: [], ordre: (donnees?.categories.length ?? 0) + 1 } })

  return (
    <>
      <div className="entete-page">
        <div>
          <h1 className="titre-page">Catégories</h1>
          <p className="sous-titre">Ranger les documents et décider quels outils de Dalila les lisent.</p>
        </div>
        <Bouton variante="primaire" icone="plus" onClick={nouvelle}>Nouvelle catégorie</Bouton>
      </div>
      {charge && !donnees ? <div className="grille grille-cartes">{[1, 2, 3].map((i) => <div key={i} className="carte"><Chargement /></div>)}</div>
        : erreur ? <div className="carte"><Vide icone="alerte" titre="Catégories indisponibles">{messageErreur(erreur)}</Vide></div> : (
        <div className="grille grille-cartes">
          {donnees?.categories.map((k) => (
            <article key={k.id} className="carte" style={{ display: 'flex', flexDirection: 'column', gap: 14, opacity: k.actif ? 1 : 0.72 }}>
              <div className="carte-tete" style={{ margin: 0 }}>
                <div>
                  <h2 className="titre-carte">{k.nom}</h2>
                  <span className="code">{k.code}</span>
                </div>
                <Interrupteur actif={k.actif} libelle={`Catégorie ${k.nom} active`} disabled={enCours === k.id}
                  surChange={(v) => basculer(k, v)} />
              </div>
              {k.description && <p style={{ margin: 0, color: 'var(--texte-2)' }}>{k.description}</p>}
              <div className="badges">
                {k.outils.length ? k.outils.map((o) => <Badge key={o} ton="ok" icone="coche">Lue par : {OUTILS[o] ?? o}</Badge>)
                  : <Badge>Rangement seulement</Badge>}
              </div>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: 'auto', gap: 8 }}>
                <a href="#" onClick={(e) => { e.preventDefault(); naviguer('/documents', { categorie: k.code }) }}>
                  <span className="chiffre">{nombre(k.documents)}</span> document{k.documents > 1 ? 's' : ''}</a>
                <Bouton petit variante="discret" icone="modifier" onClick={() => setEdition({ id: k.id, b: {
                  code: k.code, nom: k.nom, description: k.description ?? '', outils: k.outils, ordre: k.ordre } })}>Modifier</Bouton>
              </div>
            </article>
          ))}
        </div>
      )}
      {edition && <FenetreCategorie edition={edition} outils={donnees?.outils ?? []}
        surFermer={() => setEdition(null)} surEnregistre={() => { setEdition(null); recharger() }} />}
    </>
  )
}

function FenetreCategorie({ edition, outils, surFermer, surEnregistre }:
  { edition: { id: number | null; b: Brouillon }; outils: string[]; surFermer: () => void; surEnregistre: () => void }) {
  const toast = useToast()
  const [b, setB] = useState(edition.b)
  const [codeTouche, setCodeTouche] = useState(edition.id !== null)
  const [charge, setCharge] = useState(false)
  const nouvelle = edition.id === null
  const codeValide = /^[a-z][a-z0-9_]{1,40}$/.test(b.code)
  const enregistrer = async () => {
    setCharge(true)
    try {
      if (nouvelle) await api.post('/categories', { ...b, description: b.description || null })
      else await api.patch(`/categories/${edition.id}`, { nom: b.nom, description: b.description || null, outils: b.outils, ordre: b.ordre })
      toast(nouvelle ? 'Catégorie créée' : 'Catégorie enregistrée'); surEnregistre()
    } catch (e) { toast(messageErreur(e), true) } finally { setCharge(false) }
  }
  return (
    <Fenetre ouvert surFermer={surFermer} titre={nouvelle ? 'Nouvelle catégorie' : `Modifier « ${edition.b.nom} »`}
      pied={<>
        <Bouton variante="discret" onClick={surFermer}>Annuler</Bouton>
        <Bouton variante="primaire" charge={charge} disabled={!b.nom.trim() || !codeValide} onClick={enregistrer}>
          {nouvelle ? 'Créer' : 'Enregistrer'}</Bouton>
      </>}>
      <div className="groupe">
        <label className="etiquette" htmlFor="cat-nom">Nom</label>
        <input id="cat-nom" className="champ" value={b.nom} maxLength={80} autoFocus
          onChange={(e) => setB({ ...b, nom: e.target.value, code: codeTouche ? b.code : versCode(e.target.value) })} />
      </div>
      {nouvelle && (
        <div className="groupe">
          <label className="etiquette" htmlFor="cat-code">Code</label>
          <input id="cat-code" className="champ code" value={b.code} maxLength={41} aria-invalid={!!b.code && !codeValide}
            onChange={(e) => { setCodeTouche(true); setB({ ...b, code: e.target.value }) }} />
          <p className="aide">Minuscules, chiffres et « _ ». Il ne change plus après la création.</p>
        </div>
      )}
      <div className="groupe">
        <label className="etiquette" htmlFor="cat-desc">Description</label>
        <textarea id="cat-desc" className="champ" value={b.description} maxLength={500}
          onChange={(e) => setB({ ...b, description: e.target.value })} />
      </div>
      <fieldset className="groupe" style={{ border: 0, padding: 0, margin: '0 0 6px' }}>
        <legend className="etiquette">Outils de Dalila qui lisent cette catégorie</legend>
        <div className="liste-cases">
          {outils.map((o) => (
            <Case key={o} coche={b.outils.includes(o)}
              surChange={(v) => setB({ ...b, outils: v ? [...b.outils, o] : b.outils.filter((x) => x !== o) })}>
              {OUTILS[o] ?? o}
            </Case>
          ))}
        </div>
        <p className="aide"><Icone nom="info" taille={14} /> Sans outil, les documents sont rangés mais Dalila ne les cite pas.</p>
      </fieldset>
    </Fenetre>
  )
}
