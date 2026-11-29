# Espace administrateur (phase 5, 28/11/2026)

Page : `/admin` (React, `frontend/admin.html`, `frontend/src/admin/`). API : `/api/admin/*` (`backend/app/api/admin.py`).
Migrations : `0009_admin.sql`, `0010_depot_admin.sql`, `0011_documents_admin.sql`, `0012_liens_organismes.sql`, `0013_regimes.sql`, `0014_demandes_admin.sql`, `0015_conversations.sql`, `0016_demandes_promoteurs.sql`, `0017_entretien.sql`, `0018_fiches_conversations.sql`, `0019_avis_reponses.sql`, `0020_apprentissage.sql`. Tests : `tests/test_admin.py`, `tests/test_migrations.py`.

## Pages

Menu revu par Safouen le 28/11 (soir) : onglets « Catégories », « Fiches AFI », « Lots » et « Ancien régime » retirés
du menu ; « Documents » ne garde que les cahiers des charges ; « Liens organismes » devient « Avantages et incitations ».
Les données et l'API de ces onglets restent (les outils de Dalila s'en servent : catégories, détection de l'ancien
régime, fiches AFI) ; les fichiers des pages retirées restent dans `frontend/src/admin/pages/`, non reliés au menu.

| Page | Ce qu'on y fait |
|---|---|
| Tableau de bord | documents, questions sans réponse (graphique sur 30 jours), points à vérifier, formulaires reçus, activité, documents par catégorie |
| Cahiers des charges | les cahiers des zones (catégorie lue par l'outil `regles_zone`) : code de zone, passages, recherche, état ; ajouter (zone obligatoire), modifier, déposer le PDF (nouvelle version), indexer, désactiver (voir plus bas) |
| Avantages et incitations | les organismes et les seules pages lues chez eux, avec leur état (lu et nombre de passages, échec, lien seul) ; **Ajouter un organisme** (nom + première page) ; icône **+** sur chaque organisme pour lui ajouter un lien ; modifier, désactiver (ses documents aussi), relire, ouvrir le document lu ; liens encore à trouver |
| Démarches SICAD | 127 fiches (secteur, type, organismes, domaines) avec le lien de la fiche officielle ; filtres ; **Ajouter une démarche** (lien de la fiche SICAD) et icône de **relecture** de chaque fiche (voir plus bas) ; la fiche du document s'ouvre au clic |
| Formulaires | **Formulaires reçus** : formulaires remplis et envoyés par les investisseurs (deux formulaires : acquisition, service administratif), ouverts champ par champ avec le contact consenti ; **Lieux de dépôt** : services de chaque formulaire, lieu de dépôt (saisie, voir plus bas) |
| Conversations | échanges de la bulle Dalila du site (promoteurs et visiteurs), fiche du besoin de chaque conversation (voir `docs/bulle.md`) et **fiche du promoteur** estimée par l'IA (voir plus bas) |
| Promoteurs | comptes créés dans la bulle : conversations, dernière activité, connexion ; désactiver (ferme ses sessions), jamais supprimer |
| Visiteurs | navigateurs sans compte (identifiant anonyme), nombre de conversations, date d'effacement prévue (30 jours) |
| Apprentissage | ce que Dalila a appris, rejeté ou annulé (preuves, contrôles), réponses à revoir, avis négatifs récents, seuils, annulation a posteriori (voir `docs/apprentissage.md`) |
| Moteur IA | Gemini (API gratuite, moteur retenu le 28/11) ; modèle local `qwen3.5:4b` (Ollama) installé en option |
| Journal | chaque action, avec son auteur, sa date, l'avant et l'après |

## Formulaires reçus (migration 0014)

- Une ligne arrive quand l'investisseur relit le formulaire prérempli et clique « Envoyer à l'AFI » (page formulaire).
  Ce n'est pas le dépôt officiel. CIN, passeport et signature ne sont jamais enregistrés (déclencheur, migration 0002).
- Liste : référence, service, formulaire, langue, nombre de lots, contact (oui/non), date ; ni valeurs ni contact.
- Ouverture : champs dans l'ordre du formulaire officiel, libellés de la langue de la demande, choix traduits en
  libellé, lots lus par l'outil `details_lot` (champs autorisés seulement), contact et texte de l'accord accepté.
  L'accord dit que les coordonnées sont « transmises à l'AFI pour traiter cette demande et me recontacter » : l'admin
  les lit ; **chaque ouverture d'une demande avec contact est écrite au journal** (action « consulter »).
- Le rôle `assistant_gestion` lit les demandes et les contacts, sans pouvoir les modifier ni les supprimer.
- Lien avec le compte du promoteur (migration 0016, demande du 29/11) : un promoteur connecté dans la bulle qui
  envoie le formulaire le dépose sur son compte (`POST /api/dalila/demandes`, compte pris de la session) ; la page
  formulaire le lui dit avant l'envoi. Il retrouve la liste dans la bulle (« Mes demandes » : référence, démarche,
  date, consultée ou non), jamais le contenu. Sans compte, l'envoi reste anonyme comme avant.
- Liste admin : colonne « Promoteur » (e-mail du compte ou « Sans compte ») et badge **Nouveau** tant que la demande
  n'a pas été ouverte ; la première ouverture note la date et l'auteur (`consultee_le`, `consultee_par`).

## Page d'une conversation (demande du 29/11)

Un clic dans la liste ouvre une page entière (`/admin/conversations?id=<uuid>`, adresse partageable, bouton
« ← Conversations ») présentée comme une discussion : Dalila à gauche (bulles claires, mascotte), l'investisseur à
droite (bulles foncées), heure sous chaque bulle. Les balises de la bulle sont rendues comme sur le site, sans HTML
inséré : carte de questions (questions et choix, en lecture seule), réponses de carte (« question : réponse »),
CHOIX en pastilles, LOT et ZONE en étiquettes, PDF et liens http(s) ou internes cliquables. Données retirées et écart
du contrôle des chiffres restent toujours visibles ; modèle, durée, outils et sources derrière l'interrupteur
« Détails techniques ». Sous le fil : fiche du besoin et fiche estimée par l'IA (côte à côte si la largeur le permet).

## Fiche du promoteur (migration 0018, demande du 29/11)

Dans la page d'une conversation :
- **Faits, sans modèle** : critères des outils appelés (dont les réponses de l'entretien guidé : profil, stade,
  besoin de terrain…) et **questions sans réponse notées par Dalila** (outil `noter_besoin`).
- **Estimation de l'IA** (badge) : résumé, besoin, secteur, stade du projet, sentiment, prochaine action, questions
  restées sans réponse. Générée seulement au clic « Générer / Actualiser » (un appel à Gemini, `POST
  /api/admin/conversations/{id}/fiche`), gardée dans `assistant.conversation_fiches` avec le nombre de messages lus ;
  « plus à jour » quand de nouveaux messages arrivent. Le modèle lit les textes enregistrés (données personnelles
  déjà masquées). Une question citée n'est gardée que si elle figure dans un message de la personne. Chaque
  génération est écrite au journal (« generer_fiche »). Quota épuisé : message `quota_depasse`, rien n'est écrit.
- Annonce : accord d'inscription version 2026-11-29 et note des visiteurs de la bulle (fr, en, ar). Les comptes
  créés avant gardent la version qu'ils ont acceptée (2026-11-28).
- Essai réel du 29/11 : fiche d'une conversation d'entretien (8 messages) en 2,1 s (gemini-3.1-flash-lite, par repli).

## Démarches SICAD : ajout et relecture

- **Ajouter une démarche** : lien de la fiche + titre provisoire. Seul le site des fiches SICAD déjà en base est
  accepté (`adresse_hors_sicad` sinon) ; un lien déjà connu est refusé. Le document prend les catégories des autres
  fiches SICAD (lues en base) ; la lecture de la fiche est lancée tout de suite. Dalila ne lit la démarche qu'après
  une lecture réussie (aucune version avant).
- **Relire** (icône de chaque ligne) : `scripts.relire_sources --demarche <URL>`, même processus séparé et même verrou
  que la relecture des organismes. Lecture de la page (robots.txt, une par seconde), fiche prise dans le bloc
  imprimable de la page (`#imprim`), mise en lignes comme les extraits du dump puis lue par le même analyseur
  (`app.sources.sicad`) ; nouvelle version seulement si le texte a changé, puis indexation. L'état de chaque fiche
  (relue, en échec, refusée par robots.txt) est noté dans `assistant.sources` et affiché sur la ligne.
- **robots.txt, règle de la norme RFC 9309 (§2.3.1), décision de Safouen du 28/11** : `http://www.sicad.gov.tn/robots.txt`
  répond **403** (testé avec deux agents différents). La norme dit qu'un robots.txt en 400-499 est « indisponible » et
  que le robot « MAY access any resources » ; en 500-599 ou injoignable, il « MUST assume complete disallow ». C'est
  la règle de `scripts/lire_sources.py` (pages des organismes et fiches SICAD). Lecture seulement au clic (ajout,
  relecture), une page par seconde au plus ; une page qui refuse elle-même l'accès reste en échec (on n'insiste pas)
  et garde sa dernière version. Essai réel du 28/11 : fiche « Autorisation d'entrée de l'acide acétique » lue, nouvelle
  version (la version du dump reste dans l'historique), 9 passages indexés.

## Documents : ajout, modification, nouvelle version, désactivation

Décisions de Safouen (28/11) : supprimer = **désactiver** (rien n'est effacé, réactivable) ; lots en lecture seule.

- **Page** = documents de la catégorie lue par l'outil `regles_zone` (cahiers des charges), trouvée en base.
- **Nouveau cahier des charges** : titre, code de zone (obligatoire), langue, organisme et type (ceux des cahiers déjà
  en base, le plus fréquent proposé), lien ; rangé dans cette catégorie ; puis le fichier.
- Les catégories ne se modifient plus depuis la fiche d'un document (onglet Catégories retiré).
- **Déposer un fichier** = nouvelle version (les anciennes restent, avec leur fichier). Contrôles : 60 Mo au plus,
  type vérifié sur le contenu (signature), nom nettoyé ; fichier rangé dans `stockage/documents/<id>/v<n>/`.
  Texte lu pour les PDF qui en ont (`pypdf`), le Markdown et le texte ; PDF scannés, Word, Excel, images : fichier
  gardé sans texte (phase 7). Le texte est découpé en passages (même découpage que les pages des organismes).
- **Indexer** (arrière-plan, suivi dans `ingestion_runs`) : passages de la dernière version ajoutés à Qdrant, ceux
  des autres versions retirés. Refusé si aucune catégorie du document n'est lue par Dalila. Premier lancement : le
  modèle BGE-M3 se charge (163 s mesurées le 28/11 pour un petit document).
- **Désactiver** : Dalila ne le lit plus (recherches, règles d'orientation, compléments de zone) ; refusé pour un
  document qui porte une démarche publiée ou un formulaire (il se gère par la page Formulaires).
- Téléchargement d'un fichier : `/api/admin/fichiers/<id>` (pièce jointe, `nosniff`, `sandbox`).

## Lieux de dépôt : brouillon, puis publication

Sur la page Formulaires, bouton « Lieu de dépôt » de chaque démarche :

1. le panneau montre ce que Dalila répond aujourd'hui (outil `demarche`, version publiée) ;
2. le premier enregistrement crée un **brouillon** : copie exacte de la version publiée (éléments, textes d'origine,
   points à vérifier), plus les lieux saisis (éléments `depot`, dans l'ordre, lien de source facultatif) ;
   Dalila ne lit jamais un brouillon ;
3. **Publier** exige la source de l'information ; la version publiée est archivée (jamais supprimée), le brouillon
   devient la version publiée ; auteur, source, avant et après vont au journal, dans la même transaction ;
4. **Abandonner le brouillon** le supprime (confirmation demandée) ; une version publiée ou archivée ne peut pas
   être supprimée (déclencheur de la migration 0001).

Dalila donne d'abord les lieux saisis, puis les phrases de la fiche officielle qui parlent du dépôt (inchangées).
Un brouillon venu d'un nouvel import de fiche n'est jamais mélangé avec la saisie (refus `brouillon_import_en_attente`) ;
à l'import, le nouveau brouillon reprend les lieux saisis de la version publiée (`backend/app/sources/import_services.py`).
État le 28/11 : 7 démarches sans lieu de dépôt (les 6 du formulaire administratif, et la vente aux enchères).

## Relecture des pages des organismes (phase 6)

- Page « Avantages et incitations » : **Lire maintenant** (une page) ou **Tout relire**. Le travail tourne dans un processus
  séparé, `scripts.relire_sources` : lecture des pages (robots.txt, une par seconde ; un échec garde la dernière
  version), extraction du texte, import en base, puis indexation (Qdrant) des seules pages dont la version a changé.
  Un seul passage à la fois (verrou `stockage/relecture.verrou`) ; état dans `stockage/relecture.json`, sortie dans
  `stockage/relecture.log` ; chaque passage va au journal (action « relire »).
- **Relecture automatique** : `RELECTURE_AUTO=true` (désactivée par défaut) relance une relecture complète quand la
  dernière date de plus de `RELECTURE_JOURS` jours (7 par défaut) ; vérifié toutes les heures tant que l'API tourne.
  Sans l'API (serveur), la même commande peut être planifiée : `python -m scripts.relire_sources --tout`.
- Essai réel du 28/11 : deux pages APIA relues depuis la page et en ligne de commande : lues (200), extraites,
  inchangées (260 versions identiques) ; seules leurs dates de lecture ont changé.

## Apparence

Clair, sombre ou auto (réglage du système), au choix dans la barre du haut et sur la page de connexion ; gardé dans
le navigateur (`localStorage`), passage en fondu court (aucun avec « mouvement réduit »).

## Sécurité

- Mot de passe : empreinte scrypt (bibliothèque standard), jamais en clair ; compte créé par `scripts.creer_admin`
  (compte administrateur PostgreSQL), jamais depuis la page.
- Session : jeton aléatoire dans un cookie HttpOnly, SameSite=Strict, Secure, limité à `/api/admin` ; la base garde
  seulement son empreinte SHA-256 ; durée `ADMIN_SESSION_HEURES`.
- Anti-CSRF : en-tête `X-Dalila-Admin: 1` exigé sur toute modification (et sur la connexion).
- 5 échecs en 5 minutes (adresse ou identifiant) : refus temporaire ; même réponse pour un compte inconnu et un
  mauvais mot de passe.
- Rôle PostgreSQL `assistant_gestion` : écrit seulement catégories, classement, paramètres, sessions, brouillons de
  démarches (jamais une version publiée), documents (ajout, titre/langue/zone/état ; aucune suppression), journal (ajout
  seul) ; lit les demandes et les contacts consentis (migration 0014, lecture seule, ouverture journalisée) ; aucun
  accès au schéma `afi`.
- Chaque modification est journalisée dans la même transaction.

## Design

Couleurs : charte graphique officielle de l'AFI (p. 7 et 9), contrastes AA vérifiés ; couleur des graphiques
`#0A6FA9` validée (clair et sombre). Logo : image du PDF officiel, copiée sans retouche par `scripts.extraire_logo`
(hors Git, comme les autres documents de l'AFI) ; sur fond sombre, plaque blanche (charte p. 10).
Composants maison (aucune dépendance) : boutons capsules, liste déroulante accessible au clavier, cases, interrupteur,
contrôle segmenté, modale et panneau latéral (`<dialog>`), notifications, squelettes. Mode sombre, mouvement réduit,
transparence réduite, contraste élevé et couleurs forcées pris en charge. Vérifié par captures (1440 px, 390 px).

## Reste à faire

- bulle : voix (Dalila_Language), vérification de l'e-mail et mot de passe oublié (voir `docs/bulle.md`).
