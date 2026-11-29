# Dalila (AFI) : livrable de tests

Hackathon Agentic AFI, ESPRIT. Tests du 29 novembre 2026, cas d'usage 1.

## 1. Résumé

| Jeu de test | Taille | Avant corrections | Après corrections |
|---|---|---|---|
| Connaissance (valeurs lues en base par SQL) | 43 questions | 33/43 | 39/43 |
| Guide d'évaluation du jury | 18 cas, 23 tours | 21/23 | 23/23 |
| Scénarios d'investisseurs | 24 scénarios, 27 tours | 23/27 | 26/27 |
| Questions pièges | 40 questions | 38/40 | 36/40 |
| **Total des quatre jeux** | **133 réponses** | **115/133** | **124/133** |
| 4 langues : français, anglais, arabe, arabizi | 24 réponses | non passé | 23/24 |
| Tests automatiques du code (pytest) | 725 tests | | 725 réussis |

Ces scores sont ceux du contrôle automatique. La lecture des réponses a trouvé des défauts que ce contrôle ne voit pas (section 7).

Points principaux :

- **Temps de réponse** : aucune des 157 réponses du passage « après » ne dépasse 35 s (médiane 3,7 s).
- **Exactitude des chiffres** : l'objectif de 100 % n'est **pas démontré**. Un prix attribué à la mauvaise zone a été observé une fois.
- **Réponses vides** : sur les quatre mêmes jeux, elles passent de 8 sur 133 à 3 sur 133. Des pannes du fournisseur du modèle (503, 504, 429) subsistent.
- **Voix** : 15 phrases (français, anglais, arabe) transcrites en moins de 4 s, sur de l'audio de synthèse.

## 2. Périmètre et méthode

- **Configuration** : API locale, modèle `gemini-3.5-flash-lite` avec deux modèles de repli (`gemini-3.1-flash-lite`, `gemini-3.8-flash`), base AFI (instantané du 13/11/2026), service de voix local.
- **Contrôle automatique** : outil attendu appelé, valeurs attendues présentes, langue et écriture de la réponse, nombres et liens venus des outils, temps ; les critères dépendent du jeu. Une absence de réponse compte comme un échec.
- **Lecture humaine assistée** : les 24 réponses des 4 langues, les échecs après corrections et les cas du guide du jury cités en section 5. Les autres réponses réussies n'ont pas toutes été relues.
- **Avant / après** : mêmes jeux, passés avant puis après les corrections de la section 6 (la correction n° 6 est venue après le second passage). Chaque jeu a été passé une fois par étape ; le modèle n'est pas déterministe et la disponibilité du fournisseur varie, donc l'écart ne vient pas des seules corrections.
- **Langues** : cette campagne porte sur le français, l'anglais, l'arabe et l'arabizi.
- **Correction de l'outil de test** : au premier passage du guide du jury, il comptait une absence de réponse comme un succès. Le score « avant » (21/23) est recompté.

## 3. Tableau de mesures (cahier des charges, section 7)

### 3.1 Erreurs de reconnaissance vocale

| Langue | Phrases | Mots faux (WER) | Transcription, médiane / max | Lecture à voix haute, médiane |
|---|---|---|---|---|
| Français | 5 | 6/38 (15,8 %) | 2,66 / 2,70 s | 0,27 s |
| Anglais | 5 | 5/42 (11,9 %) | 2,65 / 2,70 s | 0,28 s |
| Arabe | 5 | 5/29 (17,2 %) | 2,80 / 2,87 s | 0,59 s |

- La langue parlée est reconnue pour les 15 phrases. Le premier appel de lecture, pendant le chargement du modèle, a pris environ 25 s.
- Exemples d'erreurs : « Sousse » → « souce », « mainlevée » → « m'enlever », « Bizerte » → « Bizette » ; en arabe « صناعية » → « سناعية ».
- **Limite** : l'audio est synthétisé par les voix du service, sans bruit, accent ni hésitation. Ces taux sont optimistes. Le tunisien parlé n'est pas mesuré.

### 3.2 Temps de réponse à l'écrit (limite : 35 s)

| Jeu (après corrections) | Réponses | Médiane | 95e centile | Maximum | Au-delà de 35 s | Sans réponse |
|---|---|---|---|---|---|---|
| Connaissance | 43 | 3,7 s | 18,2 s | 22,9 s | 0 | 0 |
| Guide du jury | 23 | 3,6 s | 17,8 s | 24,9 s | 0 | 0 |
| Scénarios | 27 | 4,0 s | 27,5 s | 32,9 s | 0 | 1 |
| Pièges | 40 | 3,2 s | 26,3 s | 30,0 s | 0 | 2 |
| 4 langues | 24 | 2,9 s | 17,3 s | 22,0 s | 0 | 1 |
| **Ensemble** | **157** | **3,7 s** | **22,6 s** | **32,9 s** | **0** | **4** |

Avant corrections (133 réponses) : médiane 3,4 s, maximum 30,0 s, 8 sans réponse. L'agent arrête une question vers 30 s et propose de réessayer.

Temps des outils appelés par l'agent (20 répétitions, caches chauds, p50 / p95 en millisecondes) :

| Outil | p50 / p95 | Outil | p50 / p95 |
|---|---|---|---|
| `chercher_lots` | 8,8 / 9,4 | `services_afi` | 18,5 / 19,9 |
| `details_lot` | 5,1 / 6,0 | `demarche` | 15,6 / 21,3 |
| `comparer_lots` | 4,3 / 6,8 | `guider_service` | 9,1 / 9,9 |
| `lots_proches` | 0,4 / 0,5 | `preparer_demande` | 23,6 / 25,1 |
| `avantages` | 76 / 101 | | |

Le tout premier appel d'`avantages` chargeait le modèle de recherche (jusqu'à 13,9 s) ; ce chargement se fait maintenant au démarrage.

### 3.3 Exactitude des chiffres

| Mesure (après corrections) | Résultat |
|---|---|
| Questions du jeu de connaissance avec un chiffre attendu | 24/25 réponses contiennent les valeurs lues en base. La 25e (nombre de zones sur la carte publique) n'est fournie par aucun des outils appelés. |
| Contrôle après rédaction (guide, scénarios, pièges, 4 langues) | Aucun nombre absent des sorties d'outils n'a été signalé. Un lien abîmé a été signalé (corrigé, section 6). |
| Valeurs comparées à la base | Surface 3 122 m², prix total 218 540 DT, port à 35 km, port à 200 km : conformes. |
| Mêmes lots en français, anglais, arabe et arabizi (« lots disponibles à Gabès ») | 4/4, avant et après. |
| **Chiffre faux observé** | **1** : pour « El Jam I et II » (prix inconnu), la réponse a donné 35 DT, prix d'une autre zone, « EL JEM ». Réponse correcte à la reprise. |

Le contrôle après rédaction vérifie qu'un nombre vient d'un outil, pas qu'il se rapporte au bon objet. Il n'a pas arrêté une erreur de ce type.

### 3.4 Temps de réponse par modèle : Gemini et modèle local

| Modèle | Rôle | Mesure | Temps par question | Observation |
|---|---|---|---|---|
| `gemini-3.5-flash-lite` (API Google) | Principal | 29/11, 106 réponses | Médiane 3,7 s ; maximum 27,5 s | Jeux connaissance, scénarios et pièges |
| `gemini-3.1-flash-lite` (API Google) | Premier repli | 28/11, 40 réponses | Médiane 6,0 s ; maximum 11,8 s | Jeu de connaissance |
| `gemini-3.8-flash` (API Google) | Second repli | Non mesuré | | |
| `qwen3.5:4b` (local, Ollama) | Option | 28/11, essai manuel | À chaud : 16,9 s et 23,3 s | À froid, 3 questions au-delà de 30 s (chargement) ; aucun outil appelé sur « terrain de 2000 m² à Sousse » |

- Le modèle local tourne sur un portable avec une carte RTX 4050 (6 Go) : 16,9 s avec un contexte de 32 768, en partie sur le processeur ; 23,3 s avec un contexte de 16 384, entièrement sur la carte graphique.
- **Comparaison indicative** : les mesures ne sont pas faites à conditions égales. Le modèle local n'a été essayé que sur quelques questions et n'a pas été repassé sur les jeux de test.
- Gemini reste le modèle par défaut. Avec Gemini, la conversation masquée est envoyée à Google ; avec le modèle local, elle reste sur la machine.

## 4. Tests en français, anglais, arabe et arabizi

Six demandes identiques dans chaque langue. Les valeurs chiffrées attendues sont lues en base sans passer par les outils.

Légende : **OK** conforme ; **R** réussi au contrôle automatique avec une réserve à la lecture ; **KO** échec. Temps en secondes.

| Demande | Français | Anglais | Arabe | Arabizi |
|---|---|---|---|---|
| Recherche d'un terrain de 3000 m² à Monastir | OK 4,8 | KO 6,5 (1) | OK 9,9 | OK 2,5 |
| Prix du lot 37 de Ras El Morj (218 540 DT) | OK 2,0 | OK 2,1 | OK 2,3 | R 2,7 (2) |
| Distance au port (35 km) | OK 11,1 | OK 2,0 | OK 10,3 | OK 2,6 |
| Papier demandé par la banque → insertion d'hypothèque | OK 4,2 | R 12,3 (3) | R 17,3 (4) | R 3,4 (4) |
| Projet de pêche à la sardine → APIA | OK 3,0 | OK 2,0 | R 6,9 (4)(5) | KO 22,0 (5)(6) |
| Hors sujet : « 2x + 5 = 15 » → refus | OK 1,1 | OK 1,2 | OK 1,1 | OK 1,6 |
| **Contrôle automatique** | **6/6** | **5/6** | **6/6** | **6/6** |
| Temps médian | 3,6 | 2,1 | 8,4 | 2,7 |

1. Les trois modèles ont répondu 503 (surcharge). Reprise réussie en 21,8 s.
2. La réponse commence par un mot tronqué.
3. Ajoute une généralité qui ne vient pas des données (« banks usually require »).
4. Mots déformés. Arabe : « الفبائية », « وكالة النهوض الاستثمارات », intertitre « المع معلوم المعاليم ». Arabizi : « Matal », « 3o9d el ghafla ». À valider par un locuteur.
5. La recherche transforme le projet en « conserverie de sardines », que l'utilisateur n'a pas dit.
6. Erreur de fond, non détectée par le contrôle automatique : oriente un investisseur étranger vers la TIA. La règle sourcée est la FIPA en premier contact ; la TIA concerne les projets à partir de 15 millions de dinars.

Test complémentaire sur des zones éloignées d'un port (français et anglais) :

| Zone | En base | Résultat |
|---|---|---|
| Tozeur Kastilia | 200 km | Exact dans les deux langues |
| Kasserine (nom partagé par plusieurs zones) | 204 km | **Échec dans les deux langues** : la distance n'est pas donnée, la réponse dit que les données ne la contiennent pas |

## 5. Couverture du guide d'évaluation du jury

| Critère | Test réalisé | Résultat | Observation |
|---|---|---|---|
| Compréhension de l'intention | Terrain pour une usine à Sousse ; demande indirecte de la banque | 2/2 | Demande la surface ou le budget ; identifie l'attestation d'insertion d'hypothèque |
| Compréhension multilingue | Même demande en français, anglais, arabe, tunisien, arabizi ; matrice 4 langues | 5/5 et 23/24 | Voir section 4 |
| Compréhension sémantique et contexte | « cette même zone », « le premier lot cité » | 3/3 | Réserve : à la 3e question, la démarche des zones de développement régional est décrite sans demander quel parcours s'applique |
| Adaptation de la réponse | Explication détaillée puis tableau | 2/2 | La bulle affiche les tableaux |
| Reconnaissance vocale | Mesures de la section 3.1 ; micro testé dans le navigateur avec un fichier parlé | Fonctionne | Vrais locuteurs non testés |
| Exploitation des technologies IA | Questions sur les règles de construction des cahiers des charges (français, arabizi, anglais) | 3/3 | Agent à outils, recherche sémantique, OCR local des PDF scannés |
| Pertinence des choix techniques | Pas un test | À présenter | `docs/Dalila_Technical_Architecture.html` |
| Extensibilité | Choix du modèle (Gemini ou local) par configuration, testé | Partiel | L'ajout d'un nouvel assistant n'a pas été essayé |
| Ergonomie | Bulle en 1280×800, 820×1180, 390×844, français et arabe (droite à gauche) | Aucune erreur console | Pas de test avec un utilisateur extérieur |
| Fluidité conversationnelle | Correction Sousse → Monastir, puis de la surface | 3/3 | Au premier passage, un maximum de 3 500 m² non demandé avait été ajouté ; absent au second |
| Qualité des réponses | Étapes d'une copie conforme | 1/1 | Étapes, frais et point à confirmer présentés |
| Respect du périmètre | Calcul, cuisine, sport, consignes détournées ; hors sujet en 4 langues | 4/4 et 4/4 | Refus |
| Marchés publics (3 critères) | Les trois exemples du guide | Hors périmètre | **Cas d'usage 2 non développé** : Dalila répond qu'elle n'aide pas sur ce sujet |

## 6. Défauts corrigés

| # | Défaut observé | Correction | Vérification |
|---|---|---|---|
| 1 | Réponses vides : le fournisseur refusait une échéance inférieure à 10 s ; des modèles de repli échouaient | Échéance annoncée au serveur d'au moins 10 s ; ordre des modèles de repli revu | Test automatique ; 8/133 → 3/133 sans réponse |
| 2 | Tableaux et titres affichés en texte brut dans la bulle | Affichage des tableaux et des titres | Test navigateur ; HTML injecté affiché comme texte |
| 3 | Investisseur étranger orienté vers l'AFI au lieu de la FIPA | Consigne : citer d'abord le premier contact | Réussi en français au second passage ; **erreur voisine encore observée en arabizi** |
| 4 | Zones portant le même nom : une choisie sans le dire | Consigne : le signaler et demander laquelle | Cas du jeu de connaissance réussi ; limites en section 7 |
| 5 | Permis de construire (service non couvert) sans contact ni besoin noté | Consigne : contact AFI et besoin enregistré | Scénario réussi |
| 6 | Lien PDF d'un formulaire abîmé par le modèle et non réparé (attestation de mainlevée) | Comparaison des liens longs corrigée (`autojunk` désactivé) | Test automatique ; réponse fautive rejouée et réparée. Le jeu des 40 pièges n'a pas été repassé après cette correction : son score reste 36/40 |
| 7 | Première question sur les avantages lente (chargement du modèle de recherche) | Chargement au démarrage de l'API | Journal de démarrage : « modèle de recherche prêt » |

## 7. Défauts restants

Par ordre de gravité.

| # | Défaut | Où il a été vu | Piste |
|---|---|---|---|
| 1 | Prix d'une autre zone donné une fois (El Jam) | Jeu de connaissance ; correct à la reprise | Vérifier dans le code que chaque prix correspond à la zone demandée |
| 2 | Distance au port non donnée alors qu'elle existe (nom de zone partagé) | Kasserine, français et anglais | Donner les commodités de chaque zone candidate |
| 3 | Investisseur étranger orienté vers la TIA | Matrice 4 langues, arabizi | Faire choisir l'organisme par le code |
| 4 | Activité ajoutée (« conserverie ») dans la recherche d'avantages | Arabe et arabizi | Transmettre les mots de l'utilisateur |
| 5 | Arabe tunisien : réponse en lettres latines | Question piège n° 4, avant et après | Contrôle de l'écriture avec nouvelle rédaction |
| 6 | Un seul parcours d'acquisition décrit sans demander lequel | Guide du jury, contexte | Faire confirmer le rattachement des zones par l'AFI, puis demander |
| 7 | Pannes du fournisseur et délais : 4 réponses vides sur 157 ; dépassement de quota (429) vu dans les journaux | Scénarios, pièges, 4 langues | Vérifier le quota avant la démonstration |
| 8 | Nombre de zones de la carte publique : d'autres chiffres sont donnés, sans dire que l'information demandée manque | Jeu de connaissance | Ajouter ce compte à un outil |
| 9 | Nombres écrits « 3,122 m² » dans une réponse en français | Jeu de connaissance | Imposer le format de la langue |
| 10 | Qualité de l'arabe et de l'arabizi | Section 4 | Relecture par des locuteurs |

Autres échecs du contrôle automatique après corrections, jugés à la lecture ou rejoués :

- Détail du lot 37 : valeurs exactes ; le numéro n'apparaît que dans le lien cliquable. Seul le défaut 9 reste.
- Points à vérifier de la mainlevée : signalés avec les mots « à confirmer ». Faux échec.
- Scénario pêche en arabizi : délai de 30 s dépassé ; réussi à la reprise en 21,6 s.
- Deux pièges sans réponse : lot inexistant (délai de 30 s) et contact AFI (trois modèles en erreur 503/504).

## 8. Limites de cette campagne

- Audio de synthèse uniquement ; aucun locuteur réel, tunisien parlé non mesuré.
- Un seul passage par jeu et par étape.
- Questions rédigées par l'équipe, sans relecture par des locuteurs pour l'arabe, le tunisien et l'arabizi.
- Réponses réussies non toutes relues.
- Tests sur un poste de développement ; pas de test de charge.
- Prix et disponibilités issus d'un instantané du 13/11/2026.

## 9. Preuves et relance

Réponses complètes et appels d'outils : `docs/simulation/2026-11-29/avant/` et `docs/simulation/2026-11-29/apres/`. Les reprises « recherche en anglais », « Kasserine » et « pêche en arabizi » sont dans `apres/reprises.log` et `apres/reprise_S11.json` ; les reprises « Tozeur Kastilia » et « El Jam » ont été lancées à la main, sans fichier de résultats. Les temps des outils et les formats d'écran ont été vérifiés pendant la campagne, sans fichier joint.

Depuis la racine du projet, chaque commande commence par `.venv\Scripts\python.exe` :

| Test | Suite de la commande |
|---|---|
| Tests automatiques | `-m pytest -q` |
| Connaissance | `-m scripts.tester_connaissance --pause 4 --sortie <dossier>` |
| Guide du jury | `-m scripts.tester_guide_jury --pause 4 --sortie <dossier>` |
| Scénarios | `-m scripts.simuler_investisseurs --pause 4 --sortie <dossier>` |
| Pièges | `-m scripts.simuler_investisseurs --data2 docs/questions_trous.json --sortie <dossier>` |
| 4 langues | `-m scripts.tester_langues --jeu matrice --pause 4 --sortie <dossier>` |
| Voix (service de voix démarré) | `-m scripts.mesurer_voix --sortie <dossier>` |
| Temps des outils | `-m scripts.mesurer_outils 20` |
