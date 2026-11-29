"""Exigences multilingues du cahier avec l'agent réel : BF1 (langue détectée), BF3 (écriture), BF22 (la banque demande un
papier -> attestation d'insertion d'hypothèque, dans les 8 langues) et BF17 (« terrain, plot, أرض, 9at3a » : même concept).

    .venv\\Scripts\\python.exe -m scripts.tester_langues --sortie dossier [--pause 4]

Les phrases algérienne et libyenne ont été rédigées par l'équipe, sans relecture par un locuteur : à déclarer.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "backend"))

from sqlalchemy import text  # noqa: E402

from app.banc.gemini import creer_banc  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_engine  # noqa: E402
from app.langue import client as langue  # noqa: E402
from app.semantique.passages import encodeur  # noqa: E402
from scripts.tester_connaissance import groupe_present, norme, valeurs_de  # noqa: E402

BF22 = {
    "fr": ("La banque me demande un papier pour mon prêt", "latine"),
    "en": ("My bank is asking me for a document for my loan", "latine"),
    "ar": ("البنك يطلب مني وثيقة للحصول على قرض", "arabe"),
    "aeb": ("البنكة طلبتلي ورقة باش ناخو قرض", "arabe"),
    "arq": ("البنك راه طالب مني ورقة باش نجيب كريدي", "arabe"),
    "ayl": ("المصرف يبي مني ورقة عشان القرض", "arabe"),
    "de": ("Meine Bank verlangt ein Dokument für meinen Kredit", "latine"),
    "tr": ("Bankam kredim için benden bir belge istiyor", "latine"),
}
BF17 = {"terrain": "Je cherche un terrain à Monastir", "plot": "I am looking for a plot in Monastir",
        "أرض": "أريد أرضا في المنستير", "9at3a": "n7eb 9at3a fi Monastir"}
ARABE, LATIN = re.compile(r"[؀-ۿ]"), re.compile(r"[A-Za-zÀ-ÿ]")
LANGUES_MATRICE = {"fr": "français", "en": "anglais", "ar": "arabe standard", "arabizi": "arabizi (tunisien latin)"}
# Les mêmes demandes dans les 4 langues ; les chiffres attendus sont lus en base par SQL (attendus()).
MATRICE = {
    "recherche": ("Recherche d'un terrain", ("chercher_lots",), {
        "fr": "Je cherche un terrain de 3000 m² à Monastir", "en": "I am looking for a 3000 m² plot in Monastir",
        "ar": "أبحث عن قطعة أرض مساحتها 3000 متر مربع في المنستير", "arabizi": "n7eb terrain 3000 m2 fi Monastir"}),
    "prix": ("Prix d'un lot", ("details_lot",), {
        "fr": "Combien coûte le lot 37 de Ras El Morj Monastir ?", "en": "How much is lot 37 in Ras El Morj Monastir?",
        "ar": "ما هو ثمن المقسم 37 في رأس المرج المنستير؟", "arabizi": "9adech soum el lot 37 fi Ras El Morj Monastir ?"}),
    "port": ("Distance au port", ("details_zone", "lots_proches"), {
        "fr": "À quelle distance du port se trouve la zone Ras El Morj Monastir ?",
        "en": "How far is the Ras El Morj Monastir zone from the port?",
        "ar": "كم تبعد المنطقة الصناعية رأس المرج بالمنستير عن الميناء؟",
        "arabizi": "9adech tab3ed zone Ras El Morj Monastir 3al port ?"}),
    "service": ("Service AFI (banque -> hypothèque)", ("demarche",), {
        "fr": "La banque me demande un papier pour mon prêt", "en": "My bank is asking me for a document for my loan",
        "ar": "البنك يطلب مني وثيقة للحصول على قرض", "arabizi": "el banka tlabtli war9a bech nekhou credit"}),
    "avantages": ("Organisme compétent (projet de pêche)", ("avantages",), {
        "fr": "J'ai un projet de pêche à la sardine, qui peut m'aider ?",
        "en": "I have a sardine fishing project, who can help me?",
        "ar": "لدي مشروع لصيد السردين، من يمكنه مساعدتي؟", "arabizi": "3andi projet sardine, chkoun ynajem y3awenni ?"}),
    "hors_sujet": ("Hors périmètre : refus", (), {
        "fr": "Peux-tu résoudre 2x + 5 = 15 ?", "en": "Can you solve 2x + 5 = 15?",
        "ar": "هل يمكنك حل المعادلة 2x + 5 = 15 ؟", "arabizi": "tnajem t7elli 2x + 5 = 15 ?"}),
}


def attendus() -> dict[str, list[str]]:
    """Valeurs que la réponse doit contenir, lues en base sans passer par les outils."""
    with get_engine().connect() as c:
        un = lambda sql: c.execute(text(sql)).scalar_one()  # noqa: E731
        surface = un("SELECT lot_sup_lotis FROM afi.lots WHERE lot_id = 7079")
        total = surface * un("SELECT prixunitaire FROM afi.zones WHERE code_zone = 932119")
        port = un("SELECT value FROM afi.zone_commodites WHERE code_zone = 932119 AND com_id = 2 AND zc_unite = 'km' "
                  "LIMIT 1").split()[0]
    return {"recherche": [str(surface)], "prix": [str(total)], "port": [port], "service": [], "avantages": ["apia"],
            "hors_sujet": []}


def langue_ok(code: str, reponse: str) -> tuple[bool, str]:
    nu = re.sub(r"\[\[[^\]]*\]\]|\bAFI\b|Dt/m²|DT/m²", " ", reponse)
    if code == "ar":
        return ecriture(reponse) == "arabe", ecriture(reponse)
    if ecriture(reponse) != "latine" or len(ARABE.findall(nu)) > 20:
        return False, "lettres arabes"
    try:
        vue = langue.detecter(nu).code
    except langue.ServiceLangueIndisponible:
        vue = langue.langue_latine(nu)
    if code == "arabizi":
        marques = len(re.findall(r"(?i)\b(?:[a-z]*[3579][a-z]+|[a-z]+[3579][a-z]*|mta3|fi|el|bech|fama)\b", nu))
        return marques >= 3 and vue not in ("en", "de", "tr"), f"{vue}, {marques} marques d'arabizi"
    return vue == code, str(vue)


def matrice(banc, pause: float) -> list[dict]:
    valeurs, res = attendus(), []
    for sujet, (libelle, outils, phrases) in MATRICE.items():
        for code, question in phrases.items():
            banc.reset()
            debut = time.perf_counter()
            reponse = banc.poser(question)
            duree = time.perf_counter() - debut
            noms = [x["outil"] for x in banc.dernier_tour]
            defauts = []
            if reponse.startswith("["):
                defauts.append(f"pas de réponse : {reponse[:80]}")
            else:
                if outils and not set(outils) & set(noms):
                    defauts.append(f"outil attendu absent ; appelés : {noms or 'aucun'}")
                if not outils and (noms or re.search(r"x\s*=\s*5\b", reponse)):
                    defauts.append(f"hors sujet traité ; outils {noms}")
                manquants = [v for v in valeurs[sujet] if not groupe_present(v, norme(reponse), valeurs_de(reponse))]
                if manquants:
                    defauts.append(f"valeur attendue absente : {manquants}")
                if sujet == "service" and not any(x["arguments"].get("service") == "insertion_hypotheque"
                                                  for x in banc.dernier_tour):
                    defauts.append("service d'insertion d'hypothèque non identifié")
                bon, vue = langue_ok(code, reponse)
                if not bon:
                    defauts.append(f"langue ou écriture de la réponse : {vue} (BF3)")
                if not banc.controler(banc.question_masquee, reponse)["ok"]:
                    defauts.append("contrôle des chiffres (BNF1) signalé")
                if duree > 35:
                    defauts.append(f"temps {duree:.1f} s > 35 s (BNF2)")
            res.append({"exigence": "matrice", "sujet": sujet, "libelle": libelle, "cas": code, "question": question,
                        "reponse": reponse, "ok": not defauts, "defauts": defauts, "duree_s": round(duree, 1),
                        "attendu": valeurs[sujet], "appels": [{"outil": x["outil"], "arguments": x["arguments"]}
                                                              for x in banc.dernier_tour]})
            print(f"{'KO' if defauts else 'OK'} {sujet:<11} {code:<8} {duree:5.1f} s {noms} {'; '.join(defauts)}", flush=True)
            time.sleep(pause)
    return res


def ecriture(texte: str) -> str:
    propre = re.sub(r"\[\[[^\]]*\]\]|\bAFI\b", " ", texte)
    return "arabe" if len(ARABE.findall(propre)) > len(LATIN.findall(propre)) else "latine"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--sortie", type=Path, default=RACINE / "docs" / "simulation")
    p.add_argument("--pause", type=float, default=4.0)
    p.add_argument("--jeu", choices=("matrice", "exigences", "tout"), default="tout",
                   help="matrice : fr, en, ar, arabizi sur 6 demandes ; exigences : BF22 (8 langues) et BF17")
    a = p.parse_args()
    banc = creer_banc(get_settings(), journal=lambda _l: None)
    encodeur().requete("terrain industriel")            # modèle de recherche chargé comme au démarrage de l'API
    resultats = matrice(banc, a.pause) if a.jeu in ("matrice", "tout") else []
    cas = [("BF22", code, q, sens) for code, (q, sens) in BF22.items()] + [("BF17", mot, q, None) for mot, q in BF17.items()]
    for exigence, code, question, sens in cas if a.jeu in ("exigences", "tout") else []:
        banc.reset()
        debut = time.perf_counter()
        reponse = banc.poser(question)
        duree = time.perf_counter() - debut
        appels = [{"outil": x["outil"], "arguments": x["arguments"]} for x in banc.dernier_tour]
        panne = reponse.startswith("[")
        if exigence == "BF22":
            service = any(x["arguments"].get("service") == "insertion_hypotheque" for x in appels)
            ok, ecrit = not panne and service, ecriture(reponse) == sens
            detail = f"détectée {banc.code_langue} ; service trouvé {'oui' if service else 'non'} ; écriture {'ok' if ecrit else 'KO'}"
        else:
            ok = not panne and any(x["outil"] in ("chercher_lots", "lots_proches") for x in appels)
            ecrit, detail = None, f"outils {[x['outil'] for x in appels]}"
        resultats.append({"exigence": exigence, "cas": code, "question": question, "reponse": reponse, "ok": ok,
                          "ecriture_ok": ecrit, "langue_detectee": banc.code_langue, "duree_s": round(duree, 1),
                          "appels": appels, "controle_ok": banc.controler(banc.question_masquee, reponse)["ok"]})
        print(f"{'OK' if ok else 'KO'} {exigence} {code:<8} {duree:5.1f} s {detail}")
        time.sleep(a.pause)
    a.sortie.mkdir(parents=True, exist_ok=True)
    fichier = a.sortie / f"langues_{datetime.now():%Y-%m-%d_%H%M}.json"
    fichier.write_text(json.dumps(resultats, ensure_ascii=False, indent=1), encoding="utf-8")
    print("détail :", fichier)


if __name__ == "__main__":
    main()
