# Ancien et nouveau régime d'incitation : décisions (28/11/2026)

Décidé avec Safouen le 28/11/2026, après l'essai `trou-27` : Dalila a présenté des primes de l'ancien code
d'incitation (loi n° 93-120) comme des avantages actuels.

## Règles

1. Pour un nouveau projet, seule la règle actuelle est donnée. La base contient le nouveau texte : 13 passages
   citent la loi 2016-71, 4 la loi 93-120 (comptage du 28/11 sur `assistant.document_chunks`).
2. Pour un projet ancien, Dalila dit que les règles ont changé, donne d'abord la règle actuelle et n'écrit un
   chiffre ancien qu'à côté de la mention « loi 93-120 ».
3. On ne supprime pas l'ancien texte : il sert à dire ce qui a changé, et le supprimer effacerait la trace.

## Ce qui est fait (28/11)

- `avantages` range les extraits de l'ancien code dans `anciennes_regles`, jamais dans `incitations`.
- Le banc contrôle chaque réponse : un chiffre venu seulement d'un extrait ancien, sans « loi 93-120 » dans la
  réponse, déclenche une demande de correction (une seule par question).

## Fait avec la page admin (28/11, migration 0013, page « Ancien régime »)

- **Régimes en base** (`assistant.regimes_juridiques`) : intitulé, motif de reconnaissance, en vigueur ou remplacé,
  remplacé par. Le motif autrefois écrit dans `avantages.py` est en base ; l'admin le modifie (expression vérifiée).
- **Phrase source du remplacement** : fiche AFI n° 55 (`afi.chatbot_connaissances`, validée par l'AFI, mise à jour
  le 23/09/2026) : « ancien Code d'incitation aux investissements, remplacé depuis 2017 par la loi de
  l'investissement n° 2016-71 ». Refusée à l'enregistrement si elle n'est pas dans la source ; revérifiée à chaque
  appel de `avantages` (sortie `remplacements`, sinon avertissement `remplacement_non_source`).
- **Décisions de l'admin** (`assistant.decisions_passages`) : « ancien régime » (avec le régime et, au choix, le
  document de la règle actuelle qui le remplace) ou « règle actuelle » ; rattachées au texte du passage (empreinte
  des mots), pas à son identifiant : un nouveau découpage les garde ; un texte modifié perd sa décision, listée en
  « Décisions à reprendre ». Une décision remplacée ou retirée reste en base (inactive) et au journal.
- `avantages` : la décision de l'admin prime sur le motif ; chaque ancienne règle porte `regime`, `decision_admin`,
  `remplacee_par` (et son lien). Le banc reconnaît la mention de l'ancien régime avec les motifs en base.
- 28/11 : 88 passages des pages lues par `avantages` reconnus comme relevant de la loi 93-120 (pages APIA annoncées
  « selon les exigences de la loi n°93-120 ») ; aucun n'est encore tranché par l'admin.

## Prévu à l'origine (gardé pour l'historique)

- **Remplacer, pas supprimer** : quand l'admin ajoute une nouvelle règle, l'ancienne est archivée et pointe vers
  la nouvelle (« remplacée par »). Dalila donne la nouvelle ; l'ancienne ne sert qu'aux projets anciens.
- **Décision de l'admin dans une table séparée** (passage, décision, auteur, date). Une colonne dans
  `assistant.document_chunks` ne suffit pas : un nouveau découpage supprime puis réinsère les passages
  (`backend/app/sources/organismes.py`), et la décision serait perdue.
- **Nouvelle version d'un texte** : si le passage est identique, la décision est reprise ; sinon il redevient
  « à relire » pour l'admin, et l'ancienne décision reste dans le journal.
- La phrase « la loi 93-120 a été remplacée par la loi 2016-71 » doit venir d'une source en base, pas du code.
