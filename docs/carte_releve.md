# Relevé de la carte publique des lots (29/11/2026, migration 0023)

Décisions de Safouen (« ok lance la mise à jour de la carte », 29/11) :

1. La **carte publique** de l'AFI (https://afi.e-industrie.gov.tn/) passe **avant le dump** pour le **statut** et le
   **prix** d'un lot, avec sa source et sa date. Un relevé n'est utilisé qu'après le clic « Appliquer » d'un agent AFI.
2. Un lot que le dump donne **disponible ou aux enchères** mais **absent de la carte appliquée** : statut **inconnu**
   (gris), avertissement `absent_carte_publique`. Une absence ne prouve pas qu'il est vendu.
3. Un lot proposé par le dump dans une **zone masquée** sur la carte publique (`zones.zone_show = 0`) n'est plus
   proposé comme disponible : statut **inconnu**, avertissement `zone_non_publiee`. Cette règle s'applique dès
   maintenant, même sans relevé appliqué.

Ce que dit le dump d'un lot « non disponible » absent de la carte reste inchangé. La **surface** reste celle du dump.

## Chaîne

| Étape | Où | Ce qui se passe |
|---|---|---|
| Lancer | admin › Carte des lots, « Lancer un relevé » (ou `python -m scripts.relever_carte`) | processus séparé ; un seul relevé à la fois (index unique) ; source `CARTE_AFI_URL`, ou une autre adresse pour un essai |
| Lire | `backend/app/sources/carte_afi.py` | `apps-lots.php` (zones), `data/lots_kml.php?zone_id=` (lots dessinés de chaque zone), `data/lots.php` (lots proposés) ; robots.txt (RFC 9309, comme les liens des organismes), une requête par seconde |
| Contrôler | idem | champs publics seulement (zone, numéro, étape, surface, prix) ; jamais un promoteur, un contrat, un projet ; valeur mal formée ignorée et comptée |
| Garder | `assistant.releves_carte`, `carte_zones`, `carte_lots` | relevé entier, avec son bilan d'écarts ; échec noté avec sa raison |
| Comparer | admin › écarts (`GET /api/admin/carte/releves/{id}/ecarts`) | par lot : statut, prix, surface, numéro, absent de la carte, absent du dump |
| Appliquer | admin, « Appliquer » (confirmation) | `applique_le` ; journal admin ; caches vidés : Dalila lit tout de suite |
| Revenir | admin, « Revenir au dump » | plus aucun relevé appliqué ; les relevés restent |

Lecture par les outils (`backend/app/repositories/afi.py`, `_FROM_LOT`) : lot présent sur la carte appliquée → son
étape et son prix (le sien, sinon celui de sa zone sur la carte) ; sinon les règles 2 et 3 ; sinon le dump. Chaque lot
dit d'où viennent son statut et son prix (`source_statut`, `source_prix`) ; la provenance porte l'adresse et la date
du relevé. Les tables AFI ne sont jamais modifiées.

## Essais du 29/11

- **Carte officielle** : injoignable depuis ce poste. Le nom se résout (193.95.63.134), la connexion expire après
  20 s, pour robots.txt comme pour `apps-lots.php`. Relevé n° 1 noté en échec, `site_injoignable`.
- **Copie locale** (`AFI-site/gis`, capture du 24/11, port 8001) : relevé n° 2 en 10,4 s, 47 zones, 2 555 lots
  (1 zone sans lot dessiné, 358 parcelles sans numéro de lot ignorées). Les 2 555 lots existent dans le dump, avec
  la même zone. Écarts : 85 statuts (dont 73 disponibles dans le dump et non disponibles sur la carte), 549 prix,
  4 surfaces, 10 numéros, 258 lots proposés par le dump absents de la carte. **Non appliqué** : c'est une capture,
  pas la carte du jour.
- Règle 3 seule (aucun relevé appliqué) : 258 lots de plus passent en « inconnu » dans la recherche (lots proposés
  dans des zones `zone_show = 0`, avec une surface valide).

Tests : `tests/test_releve_carte.py` (lecture contrôlée, écarts, outils avec un relevé appliqué, script),
`tests/test_admin.py::test_releve_carte_ecarts_appliquer_retirer`, `tests/test_migrations.py` (0023). Pendant les
tests, un relevé appliqué est mis de côté puis remis (`tests/conftest.py`).

## Limites

- Le relevé dépend des routes de la carte telles que lues dans `map-app.js` le 29/11 : si l'AFI les change, le relevé
  échoue (raison notée) et Dalila garde le dernier relevé appliqué.
- Un relevé est une photo : il faut le relancer pour suivre la carte (pas de relevé automatique pour l'instant).
