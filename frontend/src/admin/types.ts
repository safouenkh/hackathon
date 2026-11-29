export interface Compte { id: number; identifiant: string; nom_affiche: string }

export interface Categorie {
  id: number; code: string; nom: string; description: string | null; outils: string[]
  ordre: number; actif: boolean; documents: number; modifie_par: string | null; modifie_le: string | null
}

export interface Document {
  id: number; titre: string; type: string; langue: string | null; zone_id: number | null; cree_le: string
  actif: boolean; modifie_par: string | null; modifie_le: string | null
  source_id: number; organisation: string; source_url: string | null; versions: number; collecte_le: string | null
  fichiers: number; passages: number; categories: string[]
}

export interface Indexation {
  id: number; version_id: number; status: 'en_cours' | 'reussi' | 'echec'; error: string | null
  counts: { passages?: number }; started_at: string; finished_at: string | null
}

export interface DocumentDetail extends Document {
  liste_versions: { id: number; media_type: string; collecte_le: string | null; validity_status: string | null
    cree_le: string; provenance: string | null; a_du_texte: boolean; passages: number }[]
  liste_fichiers: { id: number; version_id: number | null; role: string; nom_origine: string; media_type: string
    taille: number; ajoute_par: string; ajoute_le: string }[]
  indexations: Indexation[]
  lu_par: string[]                  // outils de Dalila qui lisent ce document (par ses catégories actives)
  lie_a: string[]                   // « demarche:code » ou « formulaire:code » : ne se désactive pas d'ici
}

export interface Depose {
  version_id: number; fichier: string; taille: number; sha256: string; texte: boolean
  sans_texte: string | null; passages: number
  ocr?: { lecture_id?: number; statut?: string; refus?: string }   // PDF scanné : lecture OCR demandée
}

export interface LectureOcr {
  id: number; version_id: number; langue: 'fr' | 'ar'; statut: 'en_attente' | 'en_cours' | 'termine' | 'echec'
  moteur: string | null; pages: number | null; pages_a_verifier: number[]; score_moyen: number | null
  passages: number | null; duree_s: number | null; erreur: string | null; demande_par: string; demande_le: string
  debut_le: string | null; fin_le: string | null
}

export interface EntreeJournal {
  id: number; compte: string; action: string; objet: string; objet_id: string | null
  avant: unknown; apres: unknown; le: string
}

export interface FiltreTableau {
  code: string; libelle: string; principal: boolean
  options: { valeur: string; libelle: string; n: number }[]
}

/** Tableau de bord métier : totaux seulement (backend app/admin/analytique.py). `null` : ne se filtre pas ainsi. */
export interface Tableau {
  du: string; au: string; grain: 'heure' | 'jour'; points: string[]; conversations: number
  comparable: boolean; incomplete: boolean; conservation_jours: number; premiere_donnee: string | null; tronque: boolean
  series: { cle: string; libelle: string; total: number | null; precedent: number | null; valeurs: number[] | null }[]
  gouvernorats: { gouvernorat: string; demandes: number; disponibles: number; aux_encheres: number }[]
  offre_source: { type: 'carte_publique' | 'dump'; date: string }
  secteurs: { cle: string; libelle: string; n: number }[]
  services: { code: string; nom: string; consultes: number; preparations: number; formulaires: number | null }[]
  filtres: FiltreTableau[]
  surfaces: { cle: string; libelle: string; demandes: number; disponibles: number }[]
  /** Usage simulé (migration 0024) : ce qu'il contient et s'il est compté dans les chiffres affichés. */
  simulation: { conversations: number; formulaires: number; incluse: boolean }
}

export interface ServiceFormulaire {
  service: string; service_nom: string; parcours: string; parcours_titre: string
  a_verifier: boolean; note_verification: string | null; lieux_depot: string[]
  brouillon: number | null                     // numéro du brouillon en cours, s'il y en a un
}

export interface Lieu { texte: string; url: string | null }
interface VersionDepot { numero: number; origine: string; note: string | null; cree_par: string; cree_le: string
  publie_par: string | null; publie_le: string | null; lieux: Lieu[] }

export interface Depot {
  id: number; code: string; titre: string; service: string; service_nom: string
  publie: VersionDepot | null; brouillon: VersionDepot | null
  dalila_dit: string[]                         // ce que l'outil `demarche` répond aujourd'hui
}

export interface Formulaire {
  id: number; code: string; titre: string; actif: boolean
  variantes: { langue: string; titre_officiel: string; url_page: string | null; url_fichier: string | null }[]
  services: ServiceFormulaire[]
}

export interface Moteur {
  llm_moteur: 'ollama' | 'gemini'; ollama_model: string; gemini_model: string; cle_gemini_presente: boolean
  ollama_joignable: boolean; modeles_locaux: { nom: string; taille: number }[]
  enregistre: Record<string, { valeur: string; modifie_par: string; modifie_le: string }>
}
