# Entretien guidé : banque de questions (validée par Safouen le 29/11/2026)

Source : `entretien/questions.json` (libellés fr, ar, en), importé dans `assistant.entretien_questions` (migration 0017)
par `scripts.importer_entretien`. Le tableau ci-dessous en est le résumé ; la colonne « Prio. » d'origine a été
réordonnée le 29/11 pour suivre l'exemple du document (appui et diplôme avant le terrain) : voir le fichier pour les
priorités en vigueur. Règle de sélection : dans l'ordre de priorité ; une question en attente d'une réponse passe
avant les moins prioritaires ; 6 questions par carte, 10 au total.

## Principe

- Valable pour **tout** porteur de projet (jeune diplômé, entreprise qui s'agrandit, investisseur étranger, projet
  agricole, industriel ou de services…). Les pépinières ne sont qu'une piste parmi d'autres de l'étude.
- **10 questions au plus**, posées en cartes (boutons ou champs libres), dans la langue de l'investisseur.
- Le **code** choisit les questions : ordre de priorité, conditions sur les réponses déjà données, et jamais une
  question dont la conversation donne déjà la réponse. Pas d'appel au modèle pour choisir.
- Aucune question sur l'identité (nom, CIN, téléphone, adresse, e-mail).
- Chaque question sert un outil qui existe : elle n'est posée que parce qu'une réponse change ce que Dalila peut
  chercher. Colonne « Sert à » = argument réel de l'outil.

## Questions

| Prio. | Code | Question (fr) | Type, choix | Posée si | Sert à |
|---|---|---|---|---|---|
| 1 | `profil` | Où en êtes-vous ? | choix : Je crée ma première entreprise · J'ai déjà une entreprise · Je représente un groupe ou un investisseur étranger | toujours | oriente la suite (q. 9, 10) |
| 2 | `secteur` | Dans quel secteur ? | choix : Industrie · Agriculture · Pêche et aquaculture · Services liés à l'industrie · Autre | toujours | `avantages.secteur` |
| 3 | `activite` | Quelle activité exactement ? | texte | toujours | `avantages.activite`, `demarches_administratives.activite`, `chercher_lots.activite` |
| 4 | `stade` | À quel stade est le projet ? | choix : Idée · Étude en cours · Financement trouvé · Prêt à démarrer · Extension d'un site existant | toujours | étapes de l'étude (accompagnement d'abord, ou terrain et démarches) |
| 5 | `gouvernorat` | Dans quel gouvernorat souhaitez-vous vous installer ? | texte (ou « pas encore décidé ») | toujours | `chercher_lots.gouvernorat`, `avantages.gouvernorat` |
| 6 | `investissement_dt` | Coût total prévu du projet ? | nombre, DT (« je ne sais pas » accepté) | stade ≠ Idée | `avantages.investissement_dt` (organisme compétent selon le montant) |
| 7 | `besoin_terrain` | Avez-vous besoin d'un terrain industriel ? | choix : Oui · Non · Je ne sais pas | secteur ≠ Agriculture, ou profil ≠ première entreprise | décide la partie « terrain » de l'étude |
| 8 | `surface_m2` | Quelle surface de terrain ? | nombre, m² | besoin_terrain = Oui | `chercher_lots.surface_min_m2` |
| 9 | `budget_terrain_dt` | Budget pour le terrain ? | nombre, DT | besoin_terrain = Oui | `chercher_lots.budget_max_dt` |
| 10 | `proximite` | Un équipement doit-il être proche ? | choix multiple : Port · Aéroport · Autoroute · Gare · Aucun | besoin_terrain = Oui | `chercher_lots.pres_de` |
| 11 | `investisseur_etranger` | L'investisseur est-il étranger ? | choix : Oui · Non | profil = groupe/étranger, ou non déjà connu | `avantages.investisseur_etranger` |
| 12 | `emplois` | Combien d'emplois prévus ? | nombre | stade ≠ Idée | `preparer_demande.projet.nombre_emplois` |
| 13 | `export` | Produirez-vous pour l'export ? | choix : Totalement · En partie · Non | secteur = Industrie | `avantages.question` (régime exportateur), `demarches_administratives` (export) |
| 14 | `accompagnement` | Quel appui cherchez-vous ? | choix multiple : Étude de marché et plan d'affaires · Financement · Hébergement de démarrage · Démarches administratives · Terrain | stade ∈ Idée, Étude en cours | `avantages.question` (organismes d'accompagnement, dont pépinières si les sources le disent) |
| 15 | `diplome` | Êtes-vous diplômé (supérieur ou formation professionnelle) ? | choix : Oui · Non | profil = première entreprise ET stade ∈ Idée, Étude | condition écrite dans les sources des pépinières (APII, APIA) : vérifiée, jamais supposée |
| 16 | `rejets` | L'activité produit-elle des rejets (liquides, gaz) ? | choix : Oui · Non · Je ne sais pas | secteur = Industrie | `demarches_administratives` (étude d'impact, assainissement), `regles_zone` |

Ordre : priorité, puis les conditions ; on s'arrête à 10. Exemples : un jeune diplômé avec une idée de transformation
alimentaire reçoit 1-5, 14, 15, 7 puis 8-9 s'il veut un terrain ; un groupe étranger qui agrandit une usine reçoit 1-13
sans 14-15.

## L'étude remise (PDF)

Page imprimable (« Enregistrer en PDF »), sections selon les réponses, chaque fait avec sa source :
résumé du projet (réponses) · organismes compétents et avantages (`avantages`) · accompagnement (organismes, dont
pépinières si les conditions sources correspondent) · terrains et zones (`chercher_lots`, `lots_proches`) · démarches
AFI et hors AFI (`demarche`, `demarches_administratives`) · règles de la zone (`regles_zone`) · prochaines étapes ·
« à confirmer » et informations absentes des sources (dites, jamais complétées).

## À valider

1. La liste et l'ordre des questions, les choix proposés et les conditions.
2. Les sections de l'étude.
3. Questions 15 (diplôme) et 4 (stade) : utiles, ou trop personnelles ?
