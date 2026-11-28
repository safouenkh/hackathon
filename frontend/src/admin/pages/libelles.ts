/** Libellés de l'interface pour les codes techniques (les données elles-mêmes viennent de la base). */
export const OUTILS: Record<string, string> = {
  avantages: 'Avantages',
  connaissances_afi: 'Informations AFI',
  demarches_administratives: 'Démarches',
  regles_zone: 'Règles de zone',
}

export const ACTIONS: Record<string, { libelle: string; ton: 'ok' | 'info' | 'attention' | 'neutre' }> = {
  creer: { libelle: 'Création', ton: 'ok' },
  modifier: { libelle: 'Modification', ton: 'info' },
  classer: { libelle: 'Classement', ton: 'info' },
  connexion: { libelle: 'Connexion', ton: 'neutre' },
  reinitialiser: { libelle: 'Mot de passe', ton: 'attention' },
  desactiver: { libelle: 'Désactivation', ton: 'attention' },
  reactiver: { libelle: 'Réactivation', ton: 'ok' },
  nouvelle_version: { libelle: 'Nouvelle version', ton: 'ok' },
  indexer: { libelle: 'Indexation', ton: 'info' },
  creer_brouillon: { libelle: 'Brouillon', ton: 'info' },
  modifier_lieux: { libelle: 'Lieux de dépôt', ton: 'info' },
  publier: { libelle: 'Publication', ton: 'ok' },
  abandonner_brouillon: { libelle: 'Brouillon abandonné', ton: 'attention' },
  decider: { libelle: 'Décision', ton: 'info' },
  relire: { libelle: 'Relecture', ton: 'info' },
  lancer_relecture: { libelle: 'Relecture lancée', ton: 'info' },
  retirer_decision: { libelle: 'Décision retirée', ton: 'attention' },
  consulter: { libelle: 'Consultation', ton: 'neutre' },
}

export const OBJETS: Record<string, string> = {
  categorie: 'Catégorie', document: 'Document', parametre: 'Moteur IA', session: 'Session', compte: 'Compte',
  parcours: 'Démarche', regime: 'Régime', passage: 'Passage', liens: 'Avantages et incitations', lien: "Lien d'organisme",
  demande: 'Formulaire reçu', demarche: 'Démarche SICAD', demarches: 'Démarches SICAD',
  promoteur: 'Compte promoteur',
}

export const TYPES: Record<string, string> = {
  cahier_charges: 'Cahier des charges', page_organisme: "Page d'organisme", fiche_sicad: 'Fiche SICAD',
  fiche_afi: 'Fiche AFI', fiche_service: 'Fiche de service', formulaire: 'Formulaire', page_web: 'Page web',
  donnees_zones: 'Données de zones',
}

export const LANGUES: Record<string, string> = { fr: 'Français', ar: 'العربية', en: 'English' }

/** Pourquoi une version n'a pas de texte (code renvoyé par l'API). */
export const SANS_TEXTE: Record<string, string> = {
  pdf_sans_texte: 'PDF scanné : texte lu en phase 7 (OCR)',
  pdf_protege: 'PDF protégé par mot de passe',
  pdf_illisible: 'PDF illisible',
  pdf_trop_de_pages: 'PDF trop long (plus de 1 500 pages)',
  texte_non_utf8: 'Texte dans un encodage non pris en charge (UTF-8 attendu)',
  fichier_vide: 'Fichier vide',
  format_lu_en_phase_7: 'Word, Excel ou image : lu en phase 7',
}
