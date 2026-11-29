# Apprentissage contrôlé et avis des investisseurs (29/11/2026)

Cas d'utilisation 8 « Donner son avis » et 12 « Superviser l'apprentissage ». Migrations `0019_avis_reponses.sql`
et `0020_apprentissage.sql`. Code : `backend/app/apprentissage/`. Règles (données) : `apprentissage/regles.json`.
Tests : `tests/test_apprentissage.py`. Principe de l'architecture (`AFI_Pipeline_Architecture.md` §11) : plusieurs
conversations distinctes, preuve officielle pour tout ajout factuel, tests avant publication, annulation possible,
jamais un prix, une disponibilité ni une règle appris d'un visiteur.

## Décisions (29/11)

| Sujet | Décision | Pourquoi |
|---|---|---|
| Seuil | une proposition naît quand le même problème revient dans **3 conversations distinctes de 2 personnes sur 30 jours** ; alerte « à revoir » à **30 % d'avis négatifs sur 10 réponses notées** | « plusieurs conversations distinctes » de l'architecture ; 2 personnes : une seule ne peut pas faire apprendre ; valeurs en base, modifiables dans l'admin |
| Publication | **automatique**, seulement pour ce qui ne crée aucun fait : un synonyme (mot nouveau pour un concept existant) ou le lien d'une question vers un passage officiel déjà indexé ; annulation a posteriori | cas 12 : l'apprentissage se fait sans l'agent ; risque borné (rien de nouveau n'est affirmé) |
| Fuseki | **non déployé** : synonymes publiés dans PostgreSQL, lus par l'ontologie en plus du fichier Turtle | aucun code ne lit Fuseki ; un serveur Java permanent sans lecteur serait un coût sans usage |

Un avis négatif seul ne change rien : c'est un signal. Un taux d'avis négatifs signale une réponse à revoir, il
n'apprend rien.

## Chaîne (sans modèle de langage)

1. **Signaux** (bulle, à chaque tour) : `non_reconnu` (services_afi : `besoin_non_reconnu` ; avantages :
   `secteur_a_preciser`, avec l'expression courte passée à l'outil), `besoin_non_couvert` (noter_besoin),
   `valeur_refusee`, `avis_negatif` (pouce baissé, avec la question posée). Texte masqué, 300 caractères.
2. **Error Detector** (`detecteur.py`) : groupe les `non_reconnu` par expression ; dans la même conversation, aux 3
   messages suivants, cherche le concept obtenu en reformulant (`demarche(service=…)`, service reconnu par
   `services_afi`, secteur reconnu). Regroupe les questions sans réponse par sens (BGE-M3, cosinus ≥ 0,85). Calcule
   les alertes par thème (premier outil appelé pour la question).
3. **Candidate Generator** (`generateur.py`) : synonyme si au moins 3 conversations de 2 personnes mènent au MÊME
   concept ; connaissance si un groupe de questions atteint les seuils ET qu'un passage officiel est assez proche.
   Preuves : comptes et identifiants de conversations, jamais de texte. Un candidat déjà connu n'est pas reproposé.
4. **Automatic Validator** (`validateur.py`), chaque contrôle gardé :
   - synonyme : seuils · expression (3 à 60 caractères, 6 mots au plus, pas de chiffre, pas seulement des mots
     vides) · ni prix, ni disponibilité, ni règle · aucune donnée personnelle · ontologie (concept existant, mot pas
     déjà rattaché ailleurs) · **non-régression** (20 phrases de services ou 10 de secteurs, reprises des tests,
     rejouées avec et sans le synonyme : résultat inchangé) · l'expression mène bien au concept ;
   - connaissance : seuils · ni prix, ni disponibilité, ni règle · aucune donnée personnelle · source officielle
     (organisme et lien connus, pas « à vérifier », document lu par un outil) · cosinus ≥ 0,67 · au moins un mot
     significatif commun entre la question et le passage.
5. **Publisher** (`publication.py`) : synonyme -> `assistant.apprentissage_synonymes` (cache de 60 s, vidé à la
   publication) ; connaissance -> point Qdrant `appris` encodé sur la question, qui renvoie au passage officiel
   (la recherche lit `passage_id` dans le payload et retire les doublons).
6. **Learning Log** : `assistant.apprentissage_journal`, en ajout seul (publication, rejet, annulation, blocage,
   avec la raison et les contrôles).
7. **Rollback** : l'agent AFI annule (synonyme désactivé, point Qdrant retiré, effet immédiat) ou bloque une
   proposition (« ne plus proposer »).

Lancement : en arrière-plan après un message ou un avis, au plus une fois toutes les 300 s
(`APPRENTISSAGE_AUTO`, `APPRENTISSAGE_PERIODE_S`), ou par le bouton « Lancer une passe » de l'admin. Désactivé
pendant les tests.

## Seuil de similarité des connaissances : mesure

Mesuré le 29/11 sur l'index réel (détail dans `regles.json`) : questions sans rapport jusqu'à 0,635 (« l'AFI
finance-t-elle le bâtiment ? » -> présentation générale de l'AFI), questions pertinentes à partir de 0,645. Seuil
retenu : 0,67, avec un mot commun exigé. Un vrai cas mesuré (primes jeune promoteur, 0,645) est perdu : il reste un
besoin non couvert pour l'agent. Ce seuil est à revoir quand il y aura plus d'exemples.

## Écrans

- Bulle : 👍 / 👎 sous chaque réponse de Dalila ; sur 👎, raison (pas compris, information fausse, incomplète,
  autre) et commentaire facultatif (300 caractères, données personnelles retirées) ; recliquer retire l'avis.
- Admin, Conversations : colonne Avis (👍, 👎, 💬) et filtre « Avis négatif », « Avec commentaire » ; dans la page
  d'une conversation, l'avis et le commentaire sous la bulle concernée.
- Admin, **Apprentissage** : comptes (appris, rejetés, annulés, bloqués), signaux des 30 jours, réponses à revoir,
  propositions avec preuves et contrôles, Annuler / Ne plus proposer, avis négatifs récents, seuils modifiables,
  journal.

## Essai réel du 29/11 (Gemini, API sur le port 8020)

Deux navigateurs, trois conversations : « Il me faut un certificat foncier pour mon lot » (Gemini :
`services_afi(besoin="certificat foncier")`, non reconnu), puis « Je veux dire une attestation de situation
foncière » (`demarche(service="situation_fonciere")`). Passe : 1 proposé, 1 publié en 1,4 s, 7 contrôles passés
(non-régression : 20 phrases, aucune ne change). Nouvelle conversation ensuite : Dalila va directement à la démarche
`situation_fonciere`, sans signal. Ce synonyme venait de conversations d'essai. Le même soir, le nettoyage du test
`test_apprend_apres_3_conversations_de_2_personnes_puis_annulation`, qui utilisait la même expression, l'a effacé
(candidat, synonyme et journal). Le test utilise désormais une expression à lui (« bulletin cadastral »). Les signaux
de l'essai restent en base : si une passe le republie, l'annuler depuis l'admin si l'AFI ne le valide pas.

## Limites

- La non-régression porte sur les synonymes ; pour une connaissance, les contrôles sont la source officielle, la
  similarité et le mot commun (le passage servi est toujours le texte officiel, jamais un texte de visiteur).
- Un visiteur anonyme peut effacer ses cookies et compter comme une 2e personne : les autres garde-fous (source,
  rien de factuel appris, tests, annulation) bornent l'effet.
- Le concept d'une reformulation n'est cherché que dans les 3 messages suivants de la même conversation.
- Un point Qdrant publié juste avant l'échec de la transaction resterait orphelin (cas non observé).
