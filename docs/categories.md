# Catégories de documents (phase 4, 28/11/2026)

Migration `0008_categories.sql`. Les catégories sont des **données en base**, gérées par l'admin (phase 5) : le
code ne contient aucune liste de catégories ni de types de document à lire.

## Principe

- `assistant.categories` : code, nom, description, `outils` (outils de Dalila qui cherchent dans la catégorie),
  ordre, actif. Une catégorie se désactive, elle ne se supprime pas.
- `assistant.document_categories` : un document peut avoir plusieurs catégories.
- Un outil de recherche lit les documents des catégories **actives** qui le citent dans `outils`
  (`repositories/documents.documents_des_outils`). L'index Qdrant n'a pas été reconstruit : le filtre se fait
  sur `document_id`, venu de la base.
- `passages_a_indexer` indexe les documents des catégories qui servent au moins un outil.

## Classement de départ (repris du type des 292 documents, 28/11)

| Catégorie | Outils | Documents |
|---|---|---|
| Cahiers des charges | `regles_zone` | 23 |
| Avantages et financement | `avantages` | 44 (pages APIA, APII, FIPA, TIA) |
| Démarches administratives | `demarches_administratives` | 127 (fiches SICAD) |
| Informations sur l'AFI | `connaissances_afi` | 83 |
| Services AFI | aucun | 11 (9 fiches et 2 pages « Nos services ») |
| Formulaires | aucun | 3 |
| Zones industrielles | aucun | 1 |

Chaque outil lit exactement les mêmes documents qu'avant (`tests/test_categories.py`, comparaison SQL
indépendante par type). À relire par l'admin : certaines pages d'organismes décrivent peut-être une démarche
plutôt qu'un avantage.

## Formulaires et lieu de dépôt

La catégorie « Formulaires » range les PDF. Ce qu'il faut savoir pour **envoyer** un formulaire est dans la
démarche du service :

- `assistant.parcours_formulaires` : les services (parcours) qui ont besoin de chaque formulaire ;
- nouveau type d'élément `depot` : où déposer ou à qui adresser le dossier, dans l'ordre (ex. 1. AFI,
  2. gouvernorat de la zone), saisi par l'admin avec sa source ; `demarche` les donne en premier, puis les
  phrases de la fiche qui parlent de dépôt. Une ligne « à vérifier » n'est jamais donnée comme lieu.

Constat du 28/11 (sources lues : démarches publiées, fiches des services, page « Nos services » en français et
en arabe, les 3 formulaires) :

| Service | Formulaire | Lieu de dépôt dans les sources |
|---|---|---|
| Acquisition (2 parcours) | Demande d'acquisition | AFI (bureau d'ordre central, délégations ou représentations régionales), puis gouvernorat de la zone |
| Situation foncière, hypothèque, mainlevée, leasing, copie conforme | Demande de service administratif | « au nom du PDG de l'AFI » : **aucun lieu** |
| Acte de précision ou contrat final | Demande de service administratif | lieu cité mais marqué « à vérifier » |
| Vente aux enchères | aucun formulaire relié | aucun lieu |

Les 3 PDF de formulaires n'ont pas de texte extrait en base (lus directement le 28/11).
