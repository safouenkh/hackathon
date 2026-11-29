"""Mesure la reconnaissance et la lecture vocales (tableau de mesures du cahier : erreurs de reconnaissance, temps).

    .venv\\Scripts\\python.exe -m scripts.mesurer_voix --sortie dossier

LIMITE À DÉCLARER : l'audio est SYNTHÉTISÉ par les voix du service (phrase écrite -> voix -> transcription), sans
bruit, sans accent ni hésitation. Le taux d'erreur obtenu est donc optimiste et ne remplace pas une mesure avec de
vrais locuteurs. Le tunisien, l'algérien et le libyen ne sont pas mesurés (pas de voix de ces dialectes ici).
Taux d'erreur de mots (WER) : distance d'édition entre les mots, sans casse ni ponctuation, divisée par le nombre
de mots de la phrase de référence.
"""
from __future__ import annotations

import argparse
import base64
import json
import re
import statistics
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.langue import client  # noqa: E402

PHRASES = {
    "fr": ["Je cherche un terrain industriel à Sousse.", "Quel est le prix du lot à Monastir ?",
           "Comment obtenir une attestation de mainlevée ?", "Je veux un lot près du port de Bizerte.",
           "Quels sont les services de l'agence foncière ?"],
    "en": ["I am looking for industrial land in Sousse.", "What is the price of the plot in Monastir?",
           "How can I get a certified copy of my contract?", "I want a plot near the port of Bizerte.",
           "Which services does the agency offer?"],
    "ar": ["أبحث عن أرض صناعية في سوسة.", "ما هو ثمن المقسم في المنستير؟", "كيف أحصل على شهادة رفع اليد؟",
           "أريد مقسما قرب ميناء بنزرت.", "ما هي خدمات الوكالة العقارية الصناعية؟"],
    "de": ["Ich suche ein Industriegrundstück in Sousse.", "Wie hoch ist der Preis des Grundstücks in Monastir?",
           "Wie bekomme ich eine beglaubigte Kopie meines Vertrags?",
           "Ich möchte ein Grundstück in der Nähe des Hafens von Bizerte.", "Welche Dienste bietet die Agentur an?"],
    "tr": ["Sousse bölgesinde sanayi arsası arıyorum.", "Monastir'deki arsanın fiyatı nedir?",
           "Sözleşmemin onaylı bir kopyasını nasıl alabilirim?", "Bizerte limanına yakın bir arsa istiyorum.",
           "Ajans hangi hizmetleri sunuyor?"],
}


def mots(texte: str) -> list[str]:
    t = unicodedata.normalize("NFKD", texte.replace("İ", "i"))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    t = t.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ـ": ""}))
    return re.findall(r"\w+", t)


def distance(a: list[str], b: list[str]) -> int:
    ligne = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prec, ligne[0] = ligne[0], i
        for j, y in enumerate(b, 1):
            prec, ligne[j] = ligne[j], min(ligne[j] + 1, ligne[j - 1] + 1, prec + (x != y))
    return ligne[-1]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--sortie", type=Path, required=True)
    a = p.parse_args()
    resultats = {}
    for langue, phrases in PHRASES.items():
        client.transcrire(base64.b64decode(client.lire(phrases[0], langue)["audio_base64"]), "audio/wav", "auto")  # chauffe
        lignes = []
        for phrase in phrases:
            t0 = time.perf_counter()
            audio = base64.b64decode(client.lire(phrase, langue)["audio_base64"])
            t1 = time.perf_counter()
            try:
                r = client.transcrire(audio, "audio/wav", "auto")
                texte, detectee = r["texte"], r["langue"]
            except client.AucuneParole:
                texte, detectee = "", None
            t2 = time.perf_counter()
            ref = mots(phrase)
            lignes.append({"reference": phrase, "reconnu": texte, "langue_detectee": detectee,
                           "erreurs": distance(ref, mots(texte)), "mots": len(ref),
                           "lecture_s": round(t1 - t0, 2), "transcription_s": round(t2 - t1, 2)})
        wer = sum(x["erreurs"] for x in lignes) / sum(x["mots"] for x in lignes)
        resultats[langue] = {"wer": round(wer, 3), "phrases": lignes,
                             "transcription_mediane_s": round(statistics.median(x["transcription_s"] for x in lignes), 2),
                             "transcription_max_s": max(x["transcription_s"] for x in lignes),
                             "lecture_mediane_s": round(statistics.median(x["lecture_s"] for x in lignes), 2),
                             "sous_4_s": sum(x["transcription_s"] <= 4 for x in lignes)}
        r = resultats[langue]
        print(f"{langue}: WER {wer:.1%} ({sum(x['erreurs'] for x in lignes)}/{sum(x['mots'] for x in lignes)} mots) ; "
              f"transcription médiane {r['transcription_mediane_s']} s, max {r['transcription_max_s']} s, "
              f"{r['sous_4_s']}/5 sous 4 s ; lecture médiane {r['lecture_mediane_s']} s")
        for x in lignes:
            if x["erreurs"]:
                print(f"     « {x['reference']} » -> « {x['reconnu']} »")
    a.sortie.mkdir(parents=True, exist_ok=True)
    fichier = a.sortie / f"voix_{datetime.now():%Y-%m-%d_%H%M}.json"
    fichier.write_text(json.dumps(resultats, ensure_ascii=False, indent=1), encoding="utf-8")
    print("détail :", fichier)


if __name__ == "__main__":
    main()
