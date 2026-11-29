# Bulle Dalila sur le site de l'AFI (28/11/2026)

Site de l'équipe : dépôt `mohamedyassineabdi/AFI-` (copie locale `Desktop/AFI-site`), page `redesign/` servie sur
`http://127.0.0.1:8002`. Le site n'avait ni comptes ni chat (README : « No MEHAT or chatbot code is included ») ;
décisions de Safouen : **A1** comptes promoteurs créés par nous (e-mail + mot de passe), **B1** bulle dans les fichiers
du site, qui appelle l'API de Dalila.

## Lancer

```text
# Dalila (ce dépôt) : la bulle s'active avec SITE_ORIGINES
SITE_ORIGINES=http://127.0.0.1:8002 DALILA_COOKIE_SECURISE=false  .venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8020
# Site (dépôt AFI-)
python redesign/server.py --port 8002
# Carte des lots (dépôt AFI-, dossier gis) : cible du bouton « Réserver un terrain » (http://127.0.0.1:8001/)
cd gis && python server.py --port 8001
```

Sans le serveur de la carte, « Réserver un terrain » mène à une page injoignable (constaté le 29/11).

L'adresse de l'API est dans `redesign/public/index.html` : `<meta name="dalila-api" content="http://127.0.0.1:8020/api/dalila">`.
Le serveur du site en déduit sa règle de sécurité (`connect-src`) : une seule valeur à changer en production.

## Ce qui a changé dans le site (dépôt AFI-)

- `redesign/public/dalila-bulle.js` et `dalila-bulle.css` (aucune dépendance) ; deux lignes dans `index.html` ;
- `redesign/server.py` : `connect-src` autorise l'origine de l'API lue dans le `<meta>` (rien d'autre n'est ouvert).

La bulle suit la langue du site (fr, en, ar ; RTL en arabe) ; Dalila répond dans la langue de l'utilisateur.
Le texte reçu n'est jamais inséré comme du HTML : `[[CHOIX]]` deviennent des boutons, `[[LOT:id]]` un lien vers la
fiche du site (`#terrain/<id>`) **seulement si le site connaît ce lot** (il en montre 720 sur 6 579 : disponibles et aux
enchères de sa copie ; sur 400 lots testés, 399 ont le même identifiant, la même zone et le même numéro que la base),
`[[ZONE:id]]` la liste filtrée (`#terrains?zone_id=<id>`), `[[PDF]]` un lien, le formulaire prérempli un lien vers la
page formulaire de Dalila. Sources et points « à confirmer auprès de l'AFI » s'affichent sous la réponse.

## Carte de questions (29/11)

Quand Dalila a besoin de plusieurs informations avant de répondre, elle appelle l'outil `poser_questions`
(`backend/app/processing/questions.py`) : 1 à 10 questions, chacune à boutons (`choix`), à cases (`choix_multiple`)
ou à champ libre (`texte`, `nombre` avec unité). Le **code** ajoute la carte à la fin de la réponse, une balise par
question : `[[QUESTION:code|type|libellé|choix1;choix2|unité]]` ; une balise QUESTION écrite par le modèle est retirée.
La carte est donc enregistrée avec le texte et réapparaît dans une conversation rouverte.

- Questions sur l'identité (nom, CIN, passeport, téléphone, adresse, e-mail, signature, en fr/en/ar/arabizi) refusées
  par l'outil (`question_refusee`) : elles se saisissent seulement sur la page du formulaire.
- La bulle envoie les réponses en un seul message, une ligne par question : `• code : valeur` (unité ajoutée aux
  nombres : « 20000000 DT » n'est pas pris pour un téléphone par le masquage) ; 500 caractères au plus ; la carte
  se désactive après l'envoi. Ce message garde la langue de la conversation (comme un clic sur un bouton CHOIX).
- Le contrôle des chiffres ignore la carte (ce sont des questions) ; la voix lit seulement les questions.
- Essais réels du 29/11 (Gemini 3.5 flash-lite) : carte posée en français (3 questions), en arabizi (4) et en arabe
  (4, dont « investisseur étranger ? » oui/non) ; réponses à la carte en français → `chercher_lots` appelé avec
  gouvernorat, surface et budget (0 lot : vérifié en appelant l'outil). Rendu et envoi vérifiés dans Chrome (fr, ar).

## Remplir un formulaire depuis le chat (29/11)

« aaweni bech na3mer demande d'acquisition » : Dalila choisit le service, demande le parcours (boutons), appelle
`preparer_demande`, pose les questions du formulaire en carte, puis rappelle `preparer_demande` avec
`champs={code: valeur}` et donne le lien de la page préremplie.

- `preparer_demande` accepte `champs` : seulement les champs « projet » du formulaire, contrôlés comme à l'envoi
  (type, choix permis, longueur) ; un choix peut être donné par son libellé (toute langue), converti en valeur
  officielle ; une valeur refusée est écartée (`valeur_refusee`), jamais devinée. Contact, CIN, passeport, signature :
  toujours refusés (catégorie du champ).
- Tant qu'aucune réponse n'est donnée, l'outil émet `questions_a_poser` (le modèle sautait la carte sans lui).
- `champs_projet_a_completer` donne le type et les libellés des choix de chaque champ (pour faire la carte).
- Le lien porte les réponses en `c.<code>=valeur` ; la page (`GET /api/formulaires/{parcours}`) les relit (40 au
  plus) et les contrôle de nouveau ; elles s'affichent « prérempli » (origine `conversation`).
- Essai réel du 29/11 (arabizi) : boutons de zone → carte de 5 questions → lien avec 5 champs préremplis, vérifiés
  en relisant la page. Limites vues : le modèle a aussi donné le lien dans le tour de la carte ; une fois sur deux
  il a répondu en lettres arabes à un message en arabizi.

## Entretien guidé et étude imprimable (29/11)

« Je suis jeune diplômé, je veux lancer mon projet, guidez-moi » : Dalila appelle l'outil `entretien`
(`backend/app/processing/entretien.py`). La banque de questions est en base (`assistant.entretien_questions`,
migration 0017, importée depuis `entretien/questions.json` par `scripts.importer_entretien` ; résumé et décisions :
`docs/entretien_questions.md`). Le code choisit les questions : ordre de priorité, conditions sur les réponses déjà
données, une question en attente passe avant les moins prioritaires, 6 par carte, 10 au total ; la carte est posée
par le code (comme `poser_questions`), libellés en fr, ar ou en. À la fin, l'outil rend `url_etude`.

`/etude` (`backend/app/api/etude.py`, `backend/app/processing/etude.py`) : page HTML imprimable (bouton « Imprimer /
enregistrer en PDF »), construite par le code à partir des outils `avantages`, `chercher_lots` (rayon de 50 km
autour d'un équipement, écrit dans l'étude) et `demarches_administratives` ; chaque élément avec sa source, sa date
et les avertissements en clair ; prochaines étapes seulement pour les sections présentes ; date de l'instantané des
prix. Le lien ne porte que les réponses (aucune identité) ; tout est échappé ; CSP `default-src 'none'` avec un
seul script autorisé par nonce. Pas de PDF côté serveur (aucune bibliothèque ajoutée).

Essai réel du 29/11 (Gemini) : cartes 1-5, puis appui, diplôme et besoin de terrain, puis surface et budget
(10 questions), puis le lien de l'étude ; rendu vérifié dans Chrome. Défauts trouvés et corrigés : une virgule dans
un libellé de choix coupait la réponse (virgules interdites à l'import), le quota partait avant la surface (règle
d'attente), le modèle avait commenté l'étude (consigne resserrée).

Retours de Safouen sur l'étude (29/11, essai jeune diplômé, pêche, idée) et corrections :
- **Réponses inventées** : le modèle avait rempli l'activité et le gouvernorat laissés vides avec « Pêche et
  aquaculture ». Le Banc (`Banc.noter`, `Banc.reponses_entretien`) garde les lignes « • code : valeur » réellement
  envoyées (aussi pour une conversation reprise depuis la base) et remplace les réponses passées à `entretien` : une
  valeur proposée par le modèle n'est gardée que si elle figure, mot entier, dans un message libre de l'investisseur ;
  une question de carte laissée vide est « passée ». Dans l'étude, une question de base sans réponse est « Non précisé ».
- **Gouvernorat** contrôlé par la liste de référence (`reference.gouv_id_depuis_nom`) : nom officiel, sinon refus.
- **Pépinières** : l'accompagnement est cherché à part, une recherche `avantages` par appui (pépinières,
  financement, plan d'affaires) ; une première entreprise au stade idée ou étude reçoit toujours la recherche
  « pépinière ». Une phrase de la source qui parle des diplômés est citée telle quelle si l'investisseur a répondu à
  la question du diplôme.
- **Lisibilité** : tableaux et listes Markdown des sources rendus en vrais tableaux et listes (texte échappé d'abord,
  coupe par lignes) ; une carte par page source titrée par le nom du document ; restes de navigation retirés
  (« Lire la suite », « AddToAny ») ; encadré « En bref » (projet, organisme à contacter en premier) ; avertissements
  en phrases simples, une seule fois, seulement s'ils changent quelque chose (ex. « ancien code écarté » caché) ;
  impression A4 sans coupure de carte, liens écrits en clair sur papier.
- **Appel d'outil écrit en texte** (modèle de repli sous quota : « [[entretien(langue="fr")]] ») : une correction est
  demandée au modèle, sinon le texte de l'appel est retiré.
- **Questions écrites sans carte** (cas réel « I am a german investor » : 4 informations demandées dans une phrase,
  aucun outil appelé) : consigne 6c élargie à l'investisseur qui se présente sans question précise (-> entretien) ;
  filet de sécurité dans le code (`questions.demande_plusieurs_infos` : au moins 2 phrases interrogatives, ou une
  question qui énumère au moins 3 éléments, sans carte dans le tour) -> une correction demandée au modèle.
Limites : le texte des sources n'est pas réécrit (un tableau à cellules fusionnées sur le site de l'APIA reste
décalé) ; la pertinence des extraits dépend de la recherche (ex. « prêts fonciers » proposé pour le financement).

## API (`/api/dalila`, `backend/app/api/dalila.py`)

| Route | Rôle |
|---|---|
| `GET /etat` | moteur prêt, compte connecté, texte de l'accord d'inscription, durée de conservation |
| `POST /inscription`, `/connexion`, `/deconnexion` | compte promoteur (e-mail + mot de passe ≥ 10 caractères, accord versionné `conversation/comptes.json`) |
| `GET /conversations`, `POST /conversations` | conversations du promoteur connecté, sinon du visiteur de ce navigateur |
| `GET /conversations/{id}`, `POST /conversations/{id}/messages`, `DELETE /conversations/{id}` | lire, écrire (500 caractères au plus), supprimer — propriétaire seulement |

Sécurité : application FastAPI séparée, seule à accepter les origines de `SITE_ORIGINES` (CORS avec cookies) ;
l'admin et les autres routes restent fermés. Cookies HttpOnly, SameSite=Lax, limités à `/api/dalila` ; la base garde
l'empreinte SHA-256 des jetons et l'empreinte scrypt des mots de passe. En-tête `X-Dalila: 1` exigé pour modifier.
Messages bornés (30 par visiteur et par adresse en 10 minutes) ; tentatives de connexion et inscriptions bornées.

L'agent est celui du banc (`app.banc.gemini.Banc`) : masquage des données personnelles **avant** le LLM et avant
l'enregistrement, contrôle des chiffres et des balises, délai de 30 s par question. Une erreur du modèle (délai
dépassé, indisponible) n'est jamais enregistrée comme réponse. Une conversation active garde son agent en mémoire
(100 au plus) ; sinon elle est reprise depuis la base : les 40 derniers messages, en texte. Depuis le 29/11, les
réponses qui avaient passé le contrôle gardent leurs balises et leurs nombres autorisés (un lot ou un prix déjà cité
n'est plus refusé après un redémarrage), et la lecture prend les **derniers** messages (avant : les 200 premiers).

## Mémoire du promoteur (29/11, cahier F03 et cas 10, migration 0021)

Pour un **promoteur connecté** qui a accepté l'accord `2026-11-29.2` (`comptes.json`, `memoire_versions`), Dalila
reçoit au début de chaque conversation un texte markdown construit **par le code**, sans appel au modèle
(`backend/app/conversation/memoire.py`). Rien n'est stocké : le texte est reconstruit depuis la base à la création de
l'agent, donc une conversation supprimée en sort aussitôt.

- **Contenu** : réponses de l'investisseur aux questions de la banque d'entretien (cartes), puis pour ses 3 dernières
  conversations : titre, services (`demarche`, `preparer_demande`), lieux, lots consultés (« Lot 37 - Ras El
  Morj »), critères de recherche de lots, besoins exprimés ; ensuite ses 5 dernières demandes (référence, démarche,
  consultée ou non).
- **Exclu** : toute réponse de Dalila, donc aucun prix, aucun statut, aucune disponibilité (les outils les relisent),
  et rien d'un visiteur ni d'un autre compte. Crochets, titres et balises venus de l'investisseur sont retirés : le
  texte est présenté au modèle comme une **donnée**, jamais une consigne.
- **Taille** : 1 500 caractères au plus (les conversations les plus anciennes partent d'abord). Le texte est joint une
  fois à la première question, puis reste dans l'historique de la conversation. Ses nombres sont autorisés par le
  contrôle (ex. « votre budget de 300 000 DT »).
- **Accord** : un compte créé avant n'a pas de mémoire tant qu'il n'a pas accepté le nouveau texte (« Mon compte »,
  `POST /accord`).
- **Transparence** : « Mon compte » › « Ce que Dalila retient de moi » affiche le texte exact (`GET /memoire`), comme
  le recevrait une nouvelle conversation.

Essai réel du 29/11 (Gemini, API 8020, compte d'essai supprimé ensuite) : conversation 1 « unité de trituration
d'huile d'olive à Sfax, terrain d'au moins 3000 m² » puis « attestation de situation foncière » ; conversation 2
« vous vous souvenez de mon projet ? » : Dalila reprend Sfax, l'huile d'olive, les 3000 m² et propose la recherche
ou la démarche, sans nouvelle question. Les 3 réponses ont passé le contrôle des chiffres.

Limites : seuls ces champs sont retenus (pas les nuances d'une discussion) ; le texte est en français quelle que soit
la langue ; les réponses aux cartes d'une ancienne conversation ne sont pas reprises d'office par l'outil `entretien`
(Dalila demande de confirmer) ; il n'y a pas d'interrupteur pour retirer son accord, seulement la suppression des
conversations.

## Comptes, conservation (migration 0015)

- Un visiteur (cookie anonyme) qui crée un compte ou se connecte : ses conversations de ce navigateur passent à son
  compte. Après déconnexion, le navigateur ne les montre plus.
- Conservation : visiteurs, **30 jours** après le dernier message (`CONSERVATION_VISITEURS_JOURS`, purge au démarrage
  puis toutes les heures) ; promoteurs, jusqu'à ce qu'ils les suppriment (bouton corbeille de l'historique).
- Admin : onglets **Conversations** (fiche du besoin tirée des arguments des outils appelés : activité, gouvernorat,
  zone, surface, budget, service…, rien de déduit), **Promoteurs** (désactiver ferme ses sessions ; jamais supprimé
  d'ici), **Visiteurs** (identifiant anonyme, date d'effacement prévue). L'admin ne lit jamais l'empreinte du mot de passe.

## Carte interactive pilotée par Dalila (29/11)

Quand le promoteur demande des lots précis, la **carte du site** (copie locale de la carte publique de l'AFI,
`AFI-site/gis`, port 8001) s'ouvre à côté de la conversation et se place d'elle-même sur la zone et les lots.

- **Ce qui décide** : `backend/app/conversation/carte.py` lit les outils **réellement appelés** pendant le tour
  (`details_lot`, `comparer_lots`, `chercher_lots`, `details_zone`), jamais le texte du modèle, et renvoie
  `carte: {zone_id, lot_ids, focus}` dans la réponse de `POST /conversations/{id}/messages` (sinon `null`). Aucun
  appel au modèle en plus. Une zone masquée sur la carte publique (`zones.zone_show = 0`) ne produit pas d'action.
- **Bulle** (`dalila-bulle.js`) : panneau « Carte des lots AFI » à côté de la conversation (au-dessus sur petit
  écran), cadre vers `<meta name="carte-afi">`, ordre envoyé par `postMessage` à cette seule origine ; bouton « Voir
  sur la carte » sous la réponse pour y revenir ; fermer la bulle ferme la carte.
- **Carte** (`gis/public/dalila-pont.js`) : n'accepte que les origines de `<meta name="dalila-parents">` (le serveur
  met les mêmes dans `frame-ancestors`, jamais `*`) et un seul ordre, « montrer » ; elle refait ce que fait un
  visiteur (bouton de la zone de `map-app.js`), surligne les lots, centre et ouvre le lot. Elle répond son état :
  prête, fait, zone absente de la carte, lot non dessiné (la bulle l'affiche).
- **Sécurité** : site, `frame-src` limité à la carte ; carte, `frame-ancestors` limité au site et plus
  d'`X-Frame-Options: DENY` (le CSP le remplace) ; cadre `sandbox` (scripts, même origine, fenêtres).

Essai du 29/11 (Chrome sans interface) : la page du site charge la carte dans un cadre et envoie « zone 932119,
lot 7079 » ; la carte répond `pret` puis `ok` (lot 7079), affiche « Ras El Morj Monastir [932119] » et surligne le
lot 37 ; aucune erreur de console ni de CSP. La fenêtre « DISCLAMER » de la carte officielle s'affiche une fois au
chargement (gardée telle quelle).

**Carte en grand** (demande du 29/11) : le bouton « agrandir » du panneau ouvre la carte dans un nouvel onglet avec
la dernière action de Dalila dans l'ancre, `#dalila=zone=931899&lots=6609,6610&focus=6610` (l'ancre n'est jamais
envoyée au serveur). Le pont la lit quand la carte est ouverte seule et fait le même travail. Il n'accepte que des
entiers (10 lots au plus) ; un lien venu d'ailleurs ne peut donc que montrer des lots, comme un visiteur qui clique.
Essai du 29/11 (Chrome sans interface) : zone 931899 ouverte (77 lots dessinés) ; avec deux lots, les deux sont
surlignés, la carte se centre sur le lot 2 et ouvre sa fiche ; une ancre invalide ne fait rien.

## Essais du 28/11

- Navigateur réel (Chrome), site + API : question en français → réponse de Gemini en 13,2 s avec lot, zone et sources ;
  arabizi → réponse en arabizi avec boutons de choix ; une question a dépassé 30 s (message d'erreur affiché, rien
  d'enregistré) ; inscription depuis la bulle → conversation rattachée au compte, visible dans l'admin.
- Tests : `tests/test_bulle.py` (faux modèle, vraie base), `tests/test_migrations.py` (droits 0015) ; tests du site
  (Python 19, dont 2 ignorés par le site ; traductions) inchangés et verts.
- Modèle local `qwen3.5:4b` (Apache 2.0, 4,2 milliards de paramètres, outils) : à froid, 3 questions au-delà de 30 s
  (chargement) ; à chaud 16,9 s (contexte 32 768, 23 % sur processeur) et 23,3 s (contexte 16 384, tout sur la carte),
  mais sans appeler d'outil sur « terrain de 2000 m² à Sousse » (il demande le budget). Gemini reste le moteur ;
  le banc complet décidera.

## Limites

- Pas de vérification de l'e-mail (aucun serveur d'envoi) ni de mot de passe oublié.
- Voix (Dalila_Language) pas encore branchée dans la bulle.
- Cookies `Secure` à remettre (`DALILA_COOKIE_SECURISE=true`) dès que le site et l'API sont en HTTPS.
