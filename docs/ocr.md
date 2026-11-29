# Lecture OCR des PDF scannés (29/11/2026, migration 0022)

Décision de Safouen (« oui vas-y pour tout ») : OCR **local** (aucun document ne sort de la machine, aucune API
payante), pour les PDF déposés dans l'admin et les PDF lus depuis les liens des organismes ; texte indexé tout de
suite avec l'avertissement « texte non relu » ; pages mal lues « à vérifier » ; les 23 cahiers des charges du paquet
GraphRAG sont seulement **comparés**, rien n'est remplacé sans décision.

## Constat

Les 23 cahiers des charges (`Chatbot Dalila/Dalila use case 1/cahier_charges`, 16 à 55 Mo) sont **entièrement
scannés** : 876 pages, aucune n'a de texte extractible par `pypdf` (mesure du 29/11). Avant l'OCR, un PDF scanné
déposé dans l'admin était gardé sans texte : Dalila ne pouvait pas le citer.

## Chaîne

| Étape | Où | Ce qui se passe |
|---|---|---|
| Déclenchement | admin : dépôt d'un PDF sans texte (automatique, français), bouton « Lire par OCR (français / arabe) » | une ligne `assistant.lectures_ocr` en attente ; une seule active par version |
| Travail | `scripts/lire_ocr.py`, processus séparé, un document à la fois, verrou `stockage/ocr.verrou` | jamais dans l'API ; compte propriétaire de la base comme les autres imports |
| OCR | `backend/app/sources/ocr.py` : Docling + RapidOCR (onnxruntime), page entière | une langue par lecture (RapidOCR n'en lit qu'une) ; repère `<!-- page N -->` par page |
| Contrôle | score OCR de Docling par page < `SCORE_MIN`, ou moins de `CARACTERES_MIN` caractères | page « à vérifier » : ses passages portent `a_verifier` et la raison `ocr_page_peu_lisible` |
| Écriture | même version (le fichier déposé) : `full_text`, provenance « texte obtenu par OCR (moteur, langue, date), non relu », passages | jamais si la version a déjà un texte |
| Index | recherche (Qdrant) si le document est lu par un outil de Dalila | Dalila dit « texte non relu » et, pour un passage à vérifier, de vérifier sur le PDF |
| Liens | `scripts/extraire_sources.py` : un PDF dont `pypdf` ne tire pas de texte passe par l'OCR | méthode notée « ocr (texte non relu) » |

État visible dans la fiche d'un document (admin › Documents) : en attente, en cours, lu (pages, pages à vérifier,
moteur, durée), échec avec la raison.

## Installation

`pip install -e .[ocr]` (Docling, RapidOCR, onnxruntime ; licences MIT et Apache-2.0). **Piège constaté le 29/11 :**
pip remplace alors `torch` CUDA par la version CPU (BGE-M3 passe sur le processeur) ; réinstaller ensuite
`torch==2.11.0` et `torchvision==0.26.0` depuis `https://download.pytorch.org/whl/cu128`.

## Mesure (étape 0)

Mesuré le 29/11 sur ce poste (Docling 2.154.0, RapidOCR 3.10.0, onnxruntime **sur processeur** : le fournisseur
CUDA n'est pas disponible). Détail par cahier : `docs/ocr_cahiers.md` (`scripts.lire_ocr --comparer-cahiers 3`).

- **Durée** : premier passage 55 s/page (téléchargement des modèles depuis Hugging Face compris) ; ensuite 1,4 à
  7,3 s/page (3 premières pages des 23 cahiers). Les 876 pages des cahiers prendraient donc de 20 min à 1 h 50.
- **Mémoire** : 2,2 Go pendant la lecture (processus séparé, un document à la fois).
- **Score OCR de Docling** : moyenne par cahier entre 0,88 et 0,99 ; 3 pages sur 69 marquées « à vérifier ».
- **Fidélité** : de 86 % à 99 % des mots lus par l'OCR se retrouvent dans le texte du paquet GraphRAG. Le rappel
  page par page (cahiers paginés seulement) va de 0,31 à 0,89 : le paquet n'a pas toujours la même pagination que
  le PDF, ce chiffre mesure aussi ce décalage.
- **File réelle** : 2 pages du cahier de Mghira lues par `scripts.lire_ocr` en 22 s, score 0,96, 3 passages aux
  bonnes pages, puis supprimés (essai).
- **Seuils** : `SCORE_MIN` = 0,80 est la limite de la note « GOOD » de Docling ; il n'est **pas calibré** sur de
  vraies pages illisibles (aucune vue sur ces cahiers). Vu sur Ghazela : la page de titre (« INPUSTRIELLE »,
  « CAMIER ») est mal lue sans tomber sous le seuil ; c'est la raison de l'avertissement « texte non relu ».

## Limites

- Une langue par lecture : un document bilingue se lit deux fois mal ; choisir la langue dominante.
- Le texte n'est pas relu : il reste cité avec prudence tant qu'un agent ne l'a pas vérifié.
- Un PDF de plus de `PAGES_MAX` pages n'est lu qu'en partie.
- Tableaux : Docling écarte parfois quelques cellules qu'il ne place dans aucune ligne ou colonne (vu sur Soliman,
  3 cellules sur 43, et Lassouda, 1 sur 95) ; un tableau trop long est gardé en une seule cellule de texte.
