/** Appels à /api/admin : cookie de session (même origine) et en-tête anti-CSRF sur chaque modification. */

export class ErreurApi extends Error {
  constructor(public statut: number, public code: string) {
    super(code)
  }
}

async function appel<T>(methode: string, chemin: string, corps?: unknown): Promise<T> {
  const r = await fetch(`/api/admin${chemin}`, {
    method: methode,
    credentials: 'same-origin',
    headers: {
      ...(corps !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(methode !== 'GET' ? { 'X-Dalila-Admin': '1' } : {}),
    },
    body: corps !== undefined ? JSON.stringify(corps) : undefined,
  })
  if (!r.ok) {
    let code = 'inconnu'
    try {
      const d = (await r.json())?.detail
      if (typeof d?.code === 'string') code = d.code
    } catch { /* corps non JSON */ }
    throw new ErreurApi(r.status, code)
  }
  return r.json() as Promise<T>
}

export const api = {
  get: <T,>(chemin: string) => appel<T>('GET', chemin),
  post: <T,>(chemin: string, corps?: unknown) => appel<T>('POST', chemin, corps ?? {}),
  put: <T,>(chemin: string, corps: unknown) => appel<T>('PUT', chemin, corps),
  patch: <T,>(chemin: string, corps: unknown) => appel<T>('PATCH', chemin, corps),
  supprimer: <T,>(chemin: string) => appel<T>('DELETE', chemin),
}

/** Envoi d'un fichier (octets bruts) avec progression ; XMLHttpRequest car fetch ne la donne pas à l'envoi. */
export function deposer<T>(chemin: string, fichier: File, surProgres: (p: number) => void): Promise<T> {
  return new Promise((ok, ko) => {
    const x = new XMLHttpRequest()
    x.open('PUT', `/api/admin${chemin}`)
    x.withCredentials = true
    x.setRequestHeader('X-Dalila-Admin', '1')
    x.setRequestHeader('Content-Type', 'application/octet-stream')
    x.upload.onprogress = (e) => { if (e.lengthComputable) surProgres(e.loaded / e.total) }
    x.onload = () => {
      let corps: unknown = null
      try { corps = JSON.parse(x.responseText) } catch { /* corps non JSON */ }
      if (x.status >= 200 && x.status < 300) ok(corps as T)
      else {
        const code = (corps as { detail?: { code?: unknown } } | null)?.detail?.code
        ko(new ErreurApi(x.status, typeof code === 'string' ? code : 'inconnu'))
      }
    }
    x.onerror = () => ko(new TypeError('réseau'))
    x.send(fichier)
  })
}

const MESSAGES: Record<string, string> = {
  identifiants_invalides: 'Identifiant ou mot de passe incorrect.',
  trop_de_tentatives: 'Trop de tentatives. Réessayez dans quelques minutes.',
  admin_non_configure: "L'espace admin n'est pas configuré sur ce serveur (compte de base de données absent).",
  session_expiree: 'Votre session a expiré. Reconnectez-vous.',
  non_connecte: 'Connectez-vous pour continuer.',
  conflit: 'Cet élément existe déjà (même code ou même adresse).',
  periode_invalide: 'Période non valide (un an au plus, jamais dans le futur).',
  filtre_invalide: 'Filtre non reconnu : effacez les filtres.',
  releve_en_cours: 'Un relevé de la carte est déjà en cours : attendez sa fin.',
  releve_non_termine: "Ce relevé n'est pas terminé : il ne peut pas être appliqué.",
  deja_applique: 'Ce relevé est déjà celui que Dalila utilise.',
  aucun_releve_applique: "Aucun relevé n'est appliqué : Dalila utilise déjà le dump.",
  releve_introuvable: 'Relevé introuvable.',
  base_indisponible: 'La base de données ne répond pas. Réessayez.',
  categorie_inconnue: 'Catégorie inconnue.',
  outil_inconnu: 'Outil inconnu.',
  ollama_model_absent: 'Choisissez un modèle local.',
  brouillon_import_en_attente: "Un brouillon venu d'un nouvel import attend sa relecture : publiez-le ou abandonnez-le d'abord.",
  aucune_version_publiee: "Cette démarche n'a pas encore de version publiée.",
  aucun_brouillon: "Aucun brouillon en cours pour cette démarche (déjà publié ou abandonné ?).",
  demarche_introuvable: 'Démarche introuvable ou désactivée.',
  lieu_en_double: 'Le même lieu apparaît deux fois.',
  type_inconnu: 'Type de document inconnu.',
  document_introuvable: 'Document introuvable.',
  document_lie: "Ce document porte une démarche publiée ou un formulaire : il ne se désactive pas d'ici.",
  version_identique: 'Ce fichier est déjà une version de ce document.',
  fichier_trop_gros: 'Fichier trop gros (60 Mo au plus).',
  fichier_vide: 'Le fichier est vide.',
  format_non_accepte: 'Format non accepté : PDF, Markdown, texte, Word, Excel, PNG ou JPEG.',
  contenu_ne_correspond_pas: "Le contenu du fichier ne correspond pas à son extension.",
  nom_de_fichier_invalide: 'Nom de fichier invalide.',
  document_non_lu_par_dalila: "Aucune catégorie de ce document n'est lue par Dalila : classez-le d'abord.",
  aucun_passage: "Aucun texte à indexer dans la dernière version (PDF scanné, Word, Excel ou image : lecture en phase 7).",
  lien_introuvable: 'Lien introuvable.',
  relecture_en_cours: 'Une relecture est déjà en cours.',
  lien_inconnu_ou_inactif: 'Ce lien est inconnu, désactivé ou « lien seul ».',
  citation_absente: 'Cette phrase ne figure pas dans la dernière version du document source.',
  motif_invalide: 'Expression régulière invalide.',
  remplacement_sans_source: "Un remplacement demande un document source et sa phrase exacte (et un régime qui n'est plus en vigueur).",
  regime_introuvable: 'Régime introuvable.',
  regime_inconnu: 'Régime inconnu ou encore en vigueur.',
  remplace_par_inconnu: 'Le régime de remplacement est inconnu.',
  passage_introuvable: "Ce passage n'est plus dans la dernière version du document : rechargez la page.",
  decision_introuvable: 'Aucune décision active sur ce passage.',
  indexation_en_cours: 'Une indexation de ce document est déjà en cours.',
}

export function messageErreur(e: unknown): string {
  if (e instanceof ErreurApi) return MESSAGES[e.code] ?? `Erreur ${e.statut} : action refusée.`
  return 'Le serveur ne répond pas. Vérifiez la connexion.'
}
