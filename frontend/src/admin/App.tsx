import { useEffect, useState, type FormEvent } from 'react'
import { api, ErreurApi, messageErreur } from './api'
import { lien, naviguer, useChemin } from './routeur'
import type { Compte } from './types'
import { Bouton, Menu, Squelette } from './ui/composants'
import { Icone } from './ui/Icone'
import { Logo } from './ui/Logo'
import { useTheme, type Theme } from './ui/theme'
import { PageConversations, PagePromoteurs, PageVisiteurs } from './pages/Conversations'
import { PageApprentissage } from './pages/Apprentissage'
import { PageCarte } from './pages/Carte'
import { PageDocuments } from './pages/Documents'
import { PageFormulaires } from './pages/Formulaires'
import { PageJournal } from './pages/Journal'
import { PageLiens } from './pages/Liens'
import { PageMoteur } from './pages/Moteur'
import { PageSicad } from './pages/Sicad'
import { PageTableau } from './pages/Tableau'

const PAGES = [
  { chemin: '/', nom: 'Tableau de bord', icone: 'tableau', titre: 'Tableau de bord' },
  { chemin: '/documents', nom: 'Cahiers des charges', icone: 'documents', titre: 'Cahiers des charges' },
  { chemin: '/liens', nom: 'Avantages et incitations', icone: 'externe', titre: 'Avantages et incitations' },
  { chemin: '/sicad', nom: 'Démarches SICAD', icone: 'demarches', titre: 'Démarches SICAD' },
  { chemin: '/carte', nom: 'Carte des lots', icone: 'lots', titre: 'Carte des lots' },
  { chemin: '/formulaires', nom: 'Formulaires', icone: 'formulaires', titre: 'Formulaires' },
  { chemin: '/conversations', nom: 'Conversations', icone: 'conversations', titre: 'Conversations' },
  { chemin: '/promoteurs', nom: 'Promoteurs', icone: 'promoteurs', titre: 'Promoteurs' },
  { chemin: '/visiteurs', nom: 'Visiteurs', icone: 'visiteurs', titre: 'Visiteurs' },
  { chemin: '/apprentissage', nom: 'Apprentissage', icone: 'apprentissage', titre: 'Apprentissage' },
  { chemin: '/moteur', nom: 'Moteur IA', icone: 'moteur', titre: 'Moteur IA' },
  { chemin: '/journal', nom: 'Journal', icone: 'journal', titre: 'Journal' },
] as const

export function App() {
  const [compte, setCompte] = useState<Compte | null | undefined>(undefined)
  useEffect(() => { api.get<Compte>('/moi').then(setCompte, () => setCompte(null)) }, [])
  useEffect(() => {      // session expirée pendant l'usage : retour à la connexion
    const surErreur = (e: PromiseRejectionEvent) => { if (e.reason instanceof ErreurApi && e.reason.statut === 401) setCompte(null) }
    window.addEventListener('unhandledrejection', surErreur)
    return () => window.removeEventListener('unhandledrejection', surErreur)
  }, [])
  if (compte === undefined) return <div className="connexion"><Squelette h={320} l={420} r={28} /></div>
  if (compte === null) return <Connexion surConnexion={setCompte} />
  return <Coquille compte={compte} surDeconnexion={() => setCompte(null)} />
}

function Connexion({ surConnexion }: { surConnexion: (c: Compte) => void }) {
  const [identifiant, setIdentifiant] = useState('')
  const [mdp, setMdp] = useState('')
  const [erreur, setErreur] = useState('')
  const [charge, setCharge] = useState(false)
  const [secoue, setSecoue] = useState(0)
  useEffect(() => { document.title = 'Connexion · Dalila admin' }, [])
  const envoyer = async (e: FormEvent) => {
    e.preventDefault()
    setCharge(true); setErreur('')
    try {
      await api.post('/connexion', { identifiant: identifiant.trim().toLowerCase(), mot_de_passe: mdp })
      surConnexion(await api.get<Compte>('/moi'))
    } catch (err) {
      setErreur(messageErreur(err)); setMdp(''); setSecoue((s) => s + 1)
    } finally { setCharge(false) }
  }
  return (
    <main className="connexion">
      <div className="connexion-fond" aria-hidden="true" />
      <div className="connexion-theme"><SelecteurTheme /></div>
      <form key={secoue} className={`connexion-carte ${secoue ? 'secoue' : ''}`} onSubmit={envoyer} noValidate>
        <Logo largeur={92} />
        <h1>Espace administrateur</h1>
        <p className="sous-titre">Dalila · Agence Foncière Industrielle</p>
        <div className="groupe">
          <label className="etiquette" htmlFor="identifiant">Identifiant</label>
          <input id="identifiant" className="champ" autoComplete="username" autoCapitalize="none" spellCheck={false}
            value={identifiant} onChange={(e) => setIdentifiant(e.target.value)} required autoFocus />
        </div>
        <div className="groupe">
          <label className="etiquette" htmlFor="mdp">Mot de passe</label>
          <input id="mdp" type="password" className="champ" autoComplete="current-password" value={mdp}
            onChange={(e) => setMdp(e.target.value)} aria-invalid={!!erreur} aria-describedby={erreur ? 'erreur-connexion' : undefined} required />
          {erreur && <p className="message-champ" id="erreur-connexion" role="alert">{erreur}</p>}
        </div>
        <Bouton variante="primaire" type="submit" charge={charge} disabled={!identifiant || !mdp}>Se connecter</Bouton>
      </form>
    </main>
  )
}

function Coquille({ compte, surDeconnexion }: { compte: Compte; surDeconnexion: () => void }) {
  const { chemin, params } = useChemin()
  const [menu, setMenu] = useState(false)
  const [q, setQ] = useState(params.get('q') ?? '')
  const page = PAGES.find((p) => p.chemin === chemin) ?? PAGES[0]
  useEffect(() => { document.title = `${page.titre} · Dalila admin`; setMenu(false) }, [page])
  const deconnecter = async () => { try { await api.post('/deconnexion') } finally { surDeconnexion() } }
  const initiales = compte.nom_affiche.split(/\s+/).map((m) => m[0]).join('').slice(0, 2).toUpperCase()

  return (
    <div className="coquille" data-menu={menu ? 'ouvert' : undefined}>
      {menu && <div className="voile-menu" onClick={() => setMenu(false)} aria-hidden="true" />}
      <aside className="barre" aria-label="Navigation principale">
        <div className="barre-interieur">
          <div className="marque">
            <Logo />
            <div className="marque-nom"><strong>Dalila</strong><span>Espace administrateur</span></div>
          </div>
          <nav>
            <ul className="nav">
              {PAGES.map((p) => (
                <li key={p.chemin}>
                  <a href={lien(p.chemin)} aria-current={p === page ? 'page' : undefined}
                    onClick={(e) => { e.preventDefault(); naviguer(p.chemin) }}>
                    <Icone nom={p.icone} />{p.nom}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
          <div className="nav-pied">
            <svg className="arcs" width="54" height="30" viewBox="0 0 54 30" aria-hidden="true">
              <path d="M4 28a24 24 0 0 1 24-24" stroke="#0A6FA9" strokeWidth="5" fill="none" strokeLinecap="round" />
              <path d="M14 28a14 14 0 0 1 14-14" stroke="#04B4E3" strokeWidth="5" fill="none" strokeLinecap="round" />
              <path d="M34 6a22 22 0 0 1 14 8" stroke="#E94E1B" strokeWidth="5" fill="none" strokeLinecap="round" />
              <path d="M34 16a12 12 0 0 1 8 6" stroke="#008D36" strokeWidth="5" fill="none" strokeLinecap="round" />
            </svg>
            <strong>Rien n'est inventé</strong>
            <p>Chaque modification est tracée dans le journal, avec son auteur.</p>
          </div>
        </div>
      </aside>

      <div className="principal">
        <header className="haut">
          <Bouton variante="discret" icone="menu" aria-label="Ouvrir le menu" className="bouton-menu" onClick={() => setMenu(true)} />
          <form className="recherche" role="search" onSubmit={(e) => { e.preventDefault(); naviguer('/documents', q.trim() ? { q: q.trim() } : undefined) }}>
            <Icone nom="recherche" />
            <input type="search" placeholder="Rechercher un cahier des charges…" aria-label="Rechercher un cahier des charges"
              value={q} onChange={(e) => setQ(e.target.value)} />
          </form>
          <span className="espace" />
          <SelecteurTheme />
          <Menu libelle="Compte" declencheur={({ ouvert, basculer }) => (
            <button type="button" className="utilisateur" aria-haspopup="menu" aria-expanded={ouvert} onClick={basculer}>
              <span className="avatar" aria-hidden="true">{initiales}</span>
              <span className="nom-utilisateur">{compte.nom_affiche}</span>
              <Icone nom="chevron" taille={18} />
            </button>
          )}>
            {(fermer) => (
              <>
                <div style={{ padding: '10px 12px 8px' }}><strong>{compte.nom_affiche}</strong><div className="petit">{compte.identifiant}</div></div>
                <button type="button" role="menuitem" className="menu-item" onClick={() => { fermer(); naviguer('/journal') }}>
                  <Icone nom="journal" taille={18} />Mon activité</button>
                <button type="button" role="menuitem" className="menu-item" onClick={() => { fermer(); deconnecter() }}>
                  <Icone nom="sortie" taille={18} />Se déconnecter</button>
              </>
            )}
          </Menu>
        </header>
        <main className="contenu" id="contenu">
          <div className="page" key={chemin}>
            {page.chemin === '/' && <PageTableau compte={compte} />}
            {page.chemin === '/documents' && <PageDocuments />}
            {page.chemin === '/liens' && <PageLiens />}
            {page.chemin === '/sicad' && <PageSicad />}
            {page.chemin === '/carte' && <PageCarte />}
            {page.chemin === '/formulaires' && <PageFormulaires />}
            {page.chemin === '/conversations' && <PageConversations />}
            {page.chemin === '/promoteurs' && <PagePromoteurs />}
            {page.chemin === '/visiteurs' && <PageVisiteurs />}
            {page.chemin === '/apprentissage' && <PageApprentissage />}
            {page.chemin === '/moteur' && <PageMoteur />}
            {page.chemin === '/journal' && <PageJournal />}
          </div>
        </main>
      </div>
    </div>
  )
}

const THEMES: { t: Theme; nom: string; icone: string }[] = [
  { t: 'clair', nom: 'Clair', icone: 'soleil' },
  { t: 'sombre', nom: 'Sombre', icone: 'lune' },
  { t: 'auto', nom: 'Auto (système)', icone: 'local' },
]

function SelecteurTheme() {
  const [theme, choisir] = useTheme()
  const actuel = THEMES.find((x) => x.t === theme) ?? THEMES[2]
  return (
    <Menu libelle="Apparence" declencheur={({ ouvert, basculer }) => (
      <button type="button" className="bouton discret icone" aria-haspopup="menu" aria-expanded={ouvert} onClick={basculer}
        aria-label={`Apparence : ${actuel.nom}`} title={`Apparence : ${actuel.nom}`}>
        <Icone nom={actuel.icone} />
      </button>
    )}>
      {(fermer) => THEMES.map((x) => (
        <button key={x.t} type="button" role="menuitemradio" aria-checked={x.t === theme} className="menu-item"
          onClick={() => { choisir(x.t); fermer() }}>
          <Icone nom={x.icone} taille={18} />{x.nom}
          {x.t === theme && <Icone nom="coche" taille={18} className="menu-coche" />}
        </button>
      ))}
    </Menu>
  )
}
