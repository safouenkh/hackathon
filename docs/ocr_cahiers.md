# Comparaison OCR / texte du paquet GraphRAG des cahiers des charges

Généré par `scripts.lire_ocr --comparer-cahiers 3` le 29/11/2026 : OCR local (Docling 2.154.0 + RapidOCR 3.10.0, français, page entière) des 3 premières pages de chaque cahier, comparé page par page au texte actuel en base (passages du paquet). **Rien n'est remplacé** : décision de Safouen à prendre sur ces chiffres.

- mots OCR dans le paquet : part des mots (4 lettres et plus) lus par l'OCR présents dans tout le texte du paquet ;
- rappel par page : part des mots du paquet retrouvés par l'OCR sur la même page (cahiers paginés seulement) ;
- page à vérifier : score OCR de Docling < 0.8 ou moins de 40 caractères lus.

| Cahier | Pages lues | s/page | Score OCR moyen | Pages à vérifier | Mots OCR dans le paquet | Rappel par page |
|---|---|---|---|---|---|---|
| 930207__cc-mghira-01-1999.pdf | 3 | 5.81 | 0.943 | 0 | 0.86 | non paginé |
| 930208__cc-mghira-02-2002-compressed.pdf | 3 | 2.9 | 0.886 | 0 | 0.947 | non paginé |
| 930209__cc-mghira-03-2010-compressed.pdf | 3 | 5.33 | 0.931 | 0 | 0.919 | 0.308 |
| 930301__cc-ariana-airoport-1997-compressed.pdf | 3 | 1.69 | 0.947 | 0 | 0.867 | non paginé |
| 930302__cc-kalaat-el-andalous-2013-compressed.pdf | 3 | 2.39 | 0.927 | 0 | 0.972 | non paginé |
| 930506__cc-soliman-2004-compressed.pdf | 3 | 1.42 | 0.943 | 0 | 0.946 | non paginé |
| 930902__cc-ghazela-2002-compressed.pdf | 3 | 1.99 | 0.878 | 1 | 0.921 | non paginé |
| 930918__cc-utique-2019-compressed.pdf | 3 | 2.41 | 0.982 | 0 | 0.945 | 0.844 |
| 931208__cc-beni-khaled-2017-compressed.pdf | 3 | 2.27 | 0.987 | 0 | 0.986 | 0.806 |
| 931301__cc-kasserine-2011.pdf | 3 | 1.91 | 0.984 | 0 | 0.993 | 0.684 |
| 931402__cc-kairouen-02-2010-compressed.pdf | 3 | 2.8 | 0.945 | 0 | 0.921 | 0.332 |
| 931803__cc-elkrib-2020-compressed.pdf | 3 | 3.59 | 0.933 | 0 | 0.927 | non paginé |
| 931804__cc-kef-extension-2018-compressed.pdf | 3 | 2.32 | 0.985 | 0 | 0.994 | non paginé |
| 9318300__cc-kef-oued-rmal-2018.pdf | 3 | 4.21 | 0.927 | 0 | 0.95 | non paginé |
| 931897__cc-jelma-2021-compressed.pdf | 3 | 1.65 | 0.967 | 0 | 0.936 | 0.42 |
| 931900__cc-lassouda-2015-compressed.pdf | 3 | 7.33 | 0.96 | 0 | 0.91 | non paginé |
| 932107__cc-sbikha-01-2020-compressed.pdf | 3 | 1.91 | 0.986 | 0 | 0.993 | 0.592 |
| 932108__cc-sbeitla-2013-compressed.pdf | 3 | 2.33 | 0.904 | 0 | 0.87 | non paginé |
| 932112__cc-korba-2017-compressed.pdf | 3 | 2.51 | 0.974 | 1 | 0.984 | 0.513 |
| 932114__cc-kastilia-touzeur-2018.pdf | 3 | 4.71 | 0.947 | 0 | 0.963 | 0.894 |
| 932117__cc-golaa-kebili-2015.pdf | 3 | 3.68 | 0.973 | 0 | 0.984 | non paginé |
| 932119__cc-ras-el-marj-2022-compressed.pdf | 3 | 3.55 | 0.939 | 1 | 0.978 | non paginé |
| 932128__cc-staftimi-kebili-2017.pdf | 3 | 3.27 | 0.963 | 0 | 0.972 | 0.565 |
