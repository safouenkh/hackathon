# Tableau de bord métier de l'admin (29/11/2026)

Demandes de Safouen : un tableau de bord **côté métier** ; puis, le même jour : moins de cartes, de vrais graphiques,
le reste en **filtres**, un **calendrier** et une courbe **lissée avec dégradé**.
Visuel inspiré d'un exemple fourni par Safouen, refait avec le style de l'admin : **aucune dépendance ajoutée** (ni
Tailwind, ni shadcn, ni recharts).

## À l'écran

| Élément | Contenu | Filtre au clic |
|---|---|---|
| Calendrier | raccourcis (aujourd'hui, 7 et 30 jours, ce mois, mois dernier) ou premier et dernier jour | période |
| Filtres | Gouvernorat, Secteur, Service ; « Plus de filtres » : surface, budget, proximité, réponses de l'entretien, activité, coût, emplois (seulement ceux qui ont des réponses sur la période) | — |
| Courbe | 4 chiffres (recherches, projets, démarches lancées, formulaires) qui affichent ou masquent leur courbe ; courbes lissées « monotones » (jamais sous zéro) avec dégradé ; à l'heure sur 1 ou 2 jours, sinon au jour | — |
| Demande et offre par gouvernorat | conversations et lots disponibles, deux échelles séparées | gouvernorat |
| Secteurs des projets | anneau | secteur |
| Services de l'AFI | consultés, démarches lancées, formulaires reçus (services avec demande) | service |
| Surfaces demandées et lots disponibles | conversations par tranche de surface face aux lots disponibles de même taille (du gouvernorat filtré, sinon de toutes les zones) | surface |

Filtre principal ajouté le 29/11 : **Investisseur** (tunisien / étranger), seulement d'après ce que la personne a dit
dans l'entretien (« l'investisseur est-il étranger ? », ou le profil « groupe ou investisseur étranger ») ; rien n'est
déduit de la langue. Une personne qui ne l'a pas dit n'est dans aucune des deux valeurs. « Questions sans réponse »
a été retiré du tableau de bord : il n'y a plus de liste globale, chaque conversation montre encore les siennes
(onglet Conversations, fiche du besoin) ; la table `assistant.besoins_non_couverts` reste remplie.

## Usage simulé (migration 0024)

`scripts/simuler_usage.py` génère des visiteurs fictifs (30 jours par défaut, ~14 conversations par jour ouvré,
graine fixe) : recherche, entretien, démarche, préparation, parfois formulaire, avec les arguments exacts des outils.
Les lignes vont dans `assistant.simulation_appels` et `assistant.simulation_formulaires` : **jamais** dans les
conversations ni les formulaires reçus ; seul le tableau de bord les lit (bandeau « Données simulées incluses » et
bouton pour les masquer ; `?simulation=false` côté API). Les proportions (`POIDS`) sont des **hypothèses**, pas des
mesures : la simulation montre l'écran, elle ne prouve aucune tendance. Relancer le script remplace la simulation
(dates jusqu'à maintenant) ; `--effacer` la retire. Lancement du 29/11 : 299 conversations, 632 appels, 30 formulaires.

Route : `GET /api/admin/tableau?du=AAAA-MM-JJ&au=AAAA-MM-JJ&filtre=code:valeur` (30 derniers jours par défaut,
un an au plus, 12 filtres au plus). Lectures : `backend/app/repositories/admin.py` ; calcul sans base :
`backend/app/admin/analytique.py` ; écran : `frontend/src/admin/pages/Tableau.tsx`, `ui/Calendrier.tsx`,
`ui/Graphique.tsx`.

## Règles de comptage

- On compte des **conversations** (formulaires : envois). Jours à l'heure de **Tunis**.
- Les filtres portent sur ce que la conversation a exprimé pendant la période ; ils se cumulent (ET). Un graphique
  ignore le filtre de sa propre dimension, pour pouvoir en changer.
- Surface, budget, coût, emplois : dernière valeur dite. Réponses de l'entretien normalisées comme l'outil ; une
  réponse non reconnue est écartée. Tranches (`TRANCHES`) : **affichage** seulement.
- Un **formulaire n'est relié à aucune conversation** : filtrable par service et par gouvernorat (d'après ses lots ;
  un formulaire sans lot n'a pas de gouvernorat). Avec un autre filtre : « — », jamais deviné.
- Comparaison avec la période précédente : seulement si elle est entière et encore conservée (visiteurs effacés après
  30 jours). Une période plus ancienne que 30 jours est signalée incomplète.
- Totaux seulement : ni nom, ni contact, ni contenu de formulaire.
- `preparer_demande` compte même si l'appel a échoué : « démarches lancées », pas « dossiers prêts ».
- Les conversations d'essai sont comptées comme les autres.

## Vérifications du 29/11

- Tests : `tests/test_analytique.py`, `tests/test_admin.py::test_tableau_de_bord_metier_sur_la_base`.
- Couleurs des courbes (bleu, orange, turquoise, framboise) : validateur, **toutes les paires**, aucun échec en clair
  et en sombre (un avertissement en sombre, couvert par la légende écrite et la bulle).
- Chrome sans interface, aperçu local temporaire alimenté par la fonction du serveur sur la base de développement :
  clair, sombre, 400 px ; calendrier (choix de deux jours → requête et courbe à l'heure ; Échap), survol de la
  courbe, filtre au clic, « Plus de filtres », effacement, masquage d'une courbe. **Non vu dans l'admin connecté.**
