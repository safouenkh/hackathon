"""Page de l'étude de projet (/etude), remise à la fin de l'entretien guidé : HTML imprimable (« Enregistrer en PDF »).

Tout le texte variable est échappé (html.escape) ; aucune ressource externe ; un seul petit script (bouton Imprimer)
autorisé par un nonce. Le lien ne porte que les réponses de l'entretien (r.<code>=valeur), jamais d'identité.
Pas de `from __future__ import annotations` : FastAPI lit les types réels des paramètres.
"""
import re
import secrets
from html import escape

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.processing.etude import Etude, Section, construire
from app.processing.schemas import DATE_INSTANTANE_AFI

router = APIRouter(tags=["etude"])
_CODE = re.compile(r"^[a-z][a-z0-9_]{1,29}$")

# Textes de l'interface de la page (pas des données AFI).
TEXTES = {
    "fr": {"titre": "Étude de votre projet", "sous": "Préparée par Dalila, l'assistante de l'AFI, à partir de vos réponses et des sources citées.",
           "imprimer": "Imprimer / enregistrer en PDF", "projet": "Votre projet", "organismes": "Organismes et avantages",
           "accompagnement": "Accompagnement", "terrains": "Terrains de l'AFI", "demarches": "Démarches hors AFI",
           "source": "Source", "a_verifier": "à vérifier auprès de l'organisme",
           "indisponible": "Cette information n'a pas pu être lue pour le moment.",
           "aucune_source": "Les sources consultées ne citent pas d'accompagnement pour ce profil : contactez l'APII ou l'APIA.",
           "aucun_lot": "Aucun lot ne correspond à tous ces critères dans les données de l'AFI.",
           "criteres": "Critères appliqués", "rayon": "rayon de {r} km autour de l'équipement choisi",
           "lots_trouves": "{n} lot(s) correspondent ; les premiers sont listés.",
           "suite": "Prochaines étapes",
           "etapes": ["Contactez les organismes cités pour confirmer les avantages qui s'appliquent à votre projet.",
                      "Pour un terrain : demandez à Dalila de préparer la demande d'acquisition, puis confirmez la disponibilité auprès de l'AFI.",
                      "Pour chaque démarche citée : vérifiez la fiche officielle (lien) avant de constituer le dossier."],
           "limites": "Étude générée automatiquement : seuls les faits des sources citées y figurent. Les prix et les disponibilités des lots viennent d'un instantané des données de l'AFI du {d} : ils sont indicatifs et à reconfirmer. Ce document n'engage pas l'AFI.",
           "avert": {"texte_non_relu": "Extraits tirés automatiquement des pages des organismes, non relus.",
                     "pertinence_non_garantie": "Extraits les plus proches de votre projet : ils peuvent ne pas répondre exactement.",
                     "nationalite_a_preciser": "Une règle vise les investisseurs étrangers : précisez-le à l'organisme.",
                     "montant_a_preciser": "L'organisme compétent dépend du coût du projet.",
                     "regime_ancien": "Des textes de l'ancien code d'incitation (loi 93-120) ont été écartés.",
                     "donnee_non_fraiche": "Fiches datées : vérifiez-les sur le lien officiel.",
                     "activite_non_filtree": "La compatibilité de l'activité avec la zone n'est pas vérifiée (voir son cahier des charges).",
                     "prix_indicatif": "Prix indicatifs (instantané), pas des prix actuels.",
                     "source_indisponible": "Une source n'était pas disponible."}},
    "ar": {"titre": "دراسة مشروعك", "sous": "أعدّتها دليلة، مساعدة الوكالة العقارية الصناعية، انطلاقاً من إجاباتك والمصادر المذكورة.",
           "imprimer": "طباعة / حفظ بصيغة PDF", "projet": "مشروعك", "organismes": "الهياكل والامتيازات",
           "accompagnement": "المرافقة", "terrains": "مقاسم الوكالة", "demarches": "إجراءات خارج الوكالة",
           "source": "المصدر", "a_verifier": "يجب التثبت منه لدى الهيكل المعني",
           "indisponible": "تعذّرت قراءة هذه المعلومة حالياً.",
           "aucune_source": "المصادر المعتمدة لا تذكر مرافقة لهذا الوضع: اتصل بوكالة النهوض بالصناعة والتجديد أو وكالة النهوض بالاستثمارات الفلاحية.",
           "aucun_lot": "لا يوجد مقسم يستجيب لكل هذه المعايير في بيانات الوكالة.",
           "criteres": "المعايير المطبقة", "rayon": "في دائرة {r} كم حول التجهيز المختار",
           "lots_trouves": "{n} مقسم(ات) تستجيب؛ هذه الأولى منها.",
           "suite": "الخطوات القادمة",
           "etapes": ["اتصل بالهياكل المذكورة للتأكد من الامتيازات التي تنطبق على مشروعك.",
                      "بالنسبة للمقسم: اطلب من دليلة إعداد مطلب الاقتناء، ثم تأكد من توفره لدى الوكالة.",
                      "لكل إجراء مذكور: راجع البطاقة الرسمية (الرابط) قبل إعداد الملف."],
           "limites": "دراسة مُعدّة آلياً: لا تتضمن إلا ما ورد في المصادر المذكورة. أسعار المقاسم وتوفرها مأخوذة من نسخة من بيانات الوكالة بتاريخ {d}: هي استرشادية ويجب التأكد منها. هذه الوثيقة لا تُلزم الوكالة.",
           "avert": {}},
    "en": {"titre": "Your project study", "sous": "Prepared by Dalila, the AFI assistant, from your answers and the sources cited.",
           "imprimer": "Print / save as PDF", "projet": "Your project", "organismes": "Agencies and incentives",
           "accompagnement": "Support", "terrains": "AFI land", "demarches": "Procedures outside AFI",
           "source": "Source", "a_verifier": "to be checked with the agency",
           "indisponible": "This information could not be read at the moment.",
           "aucune_source": "The sources consulted cite no support for this profile: contact APII or APIA.",
           "aucun_lot": "No plot matches all these criteria in AFI data.",
           "criteres": "Criteria applied", "rayon": "within {r} km of the chosen facility",
           "lots_trouves": "{n} plot(s) match; the first ones are listed.",
           "suite": "Next steps",
           "etapes": ["Contact the agencies cited to confirm which incentives apply to your project.",
                      "For land: ask Dalila to prepare the acquisition application, then confirm availability with AFI.",
                      "For each procedure cited: check the official sheet (link) before building the file."],
           "limites": "Automatically generated study: only facts from the cited sources appear. Plot prices and availability come from a snapshot of AFI data dated {d}: they are indicative and must be reconfirmed. This document does not bind AFI.",
           "avert": {}},
}

STYLE = """
body{font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;color:#132e42;max-width:860px;margin:0 auto;padding:24px}
h1{font-size:1.6rem;margin:0 0 .2rem}h2{font-size:1.15rem;margin:1.6rem 0 .5rem;padding-bottom:.25rem;border-bottom:2px solid #0b4965}
.sous{color:#4e626f;margin:0 0 1rem}button{font:inherit;font-weight:700;border:0;border-radius:8px;background:#0b4965;color:#fff;padding:.55rem 1rem;cursor:pointer}
dl{display:grid;grid-template-columns:minmax(10rem,38%) 1fr;gap:.3rem 1rem;margin:0}dt{color:#4e626f}dd{margin:0;font-weight:600}
ul{padding-inline-start:1.2rem}li{margin:.45rem 0}.ext{color:#4e626f;font-size:.9rem;white-space:pre-line}
.meta{font-size:.82rem;color:#4e626f}.av{background:#fff8e6;border-inline-start:4px solid #b7791f;padding:.4rem .7rem;margin:.5rem 0;font-size:.88rem}
.note{font-size:.88rem;color:#4e626f}a{color:#0b4965;overflow-wrap:anywhere}.limites{margin-top:2rem;font-size:.82rem;color:#4e626f;border-top:1px solid #d6e1e4;padding-top:.6rem}
@media print{button{display:none}body{padding:0}a{color:#132e42}}
"""


def _e(x) -> str:
    return escape(str(x)) if x is not None else ""


def _section(s: Section, t: dict) -> str:
    h = [f"<section><h2>{_e(t[s.code])}</h2>"]
    if s.indisponible:
        h.append(f"<p class=note>{_e(t['indisponible'])}</p>")
    if s.code == "terrains" and isinstance(s.note, dict):
        c = s.note["criteres"]
        crit = [f"{c[k]}" + {"surface_min_m2": " m² min.", "budget_max_dt": " DT max."}.get(k, "")
                for k in ("gouvernorat", "surface_min_m2", "budget_max_dt", "pres_de") if c.get(k) is not None]
        if s.note.get("rayon_km"):
            crit.append(t["rayon"].format(r=s.note["rayon_km"]))
        h.append(f"<p class=note>{_e(t['criteres'])} : {_e(' · '.join(crit))}</p>")
        h.append(f"<p>{_e(t['lots_trouves'].format(n=s.note['total']) if s.note['total'] else t['aucun_lot'])}</p>")
    elif s.note == "aucune_source":
        h.append(f"<p class=note>{_e(t['aucune_source'])}</p>")
    if s.elements:
        h.append("<ul>")
        for x in s.elements:
            lien = f' — <a href="{_e(x.url)}" rel="noopener noreferrer">{_e(t["source"])}</a>' if x.url and re.match(r"^https?://", x.url) else ""
            meta = " · ".join(v for v in (x.organisme, x.date, t["a_verifier"] if x.a_verifier else None) if v)
            ext = (x.texte or "")[:400] + ("…" if x.texte and len(x.texte) > 400 else "")
            h.append(f"<li><strong>{_e(x.titre)}</strong>{lien}"
                     + (f"<div class=ext>{_e(ext)}</div>" if ext else "")
                     + (f"<div class=meta>{_e(meta)}</div>" if meta else "") + "</li>")
        h.append("</ul>")
    phrases = [TEXTES["fr"]["avert"].get(a) if not t["avert"] else t["avert"].get(a) for a in s.avertissements]
    for p in [p for p in phrases if p]:
        h.append(f"<p class=av>{_e(p)}</p>")
    h.append("</section>")
    return "".join(h)


def rendre(e: Etude, nonce: str) -> str:
    t = TEXTES.get(e.langue, TEXTES["fr"])
    sens = "rtl" if e.langue == "ar" else "ltr"
    projet = "".join(f"<dt>{_e(q)}</dt><dd>{_e(r)}</dd>" for q, r in e.projet)
    presentes = {s.code for s in e.sections}
    # Étapes : organismes (toujours), terrain (si la section existe), démarches (si la section existe)
    etapes = "".join(f"<li>{_e(x)}</li>" for x, garder in zip(t["etapes"], (True, "terrains" in presentes,
                                                                             "demarches" in presentes)) if garder)
    return (f"<!doctype html><html lang=\"{_e(e.langue)}\" dir=\"{sens}\"><head><meta charset=\"utf-8\">"
            f"<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>{_e(t['titre'])}</title>"
            f"<style>{STYLE}</style></head><body>"
            f"<h1>{_e(t['titre'])}</h1><p class=sous>{_e(t['sous'])}</p>"
            f"<button type=button id=imprimer>{_e(t['imprimer'])}</button>"
            f"<section><h2>{_e(t['projet'])}</h2><dl>{projet}</dl></section>"
            + "".join(_section(s, t) for s in e.sections)
            + f"<section><h2>{_e(t['suite'])}</h2><ol>{etapes}</ol></section>"
            f"<p class=limites>{_e(t['limites'].format(d=DATE_INSTANTANE_AFI.strftime('%d/%m/%Y')))}</p>"
            f"<script nonce=\"{nonce}\">document.getElementById('imprimer').addEventListener('click',()=>window.print())</script>"
            "</body></html>")


@router.get("/etude", response_class=HTMLResponse, include_in_schema=False)
def page_etude(request: Request) -> HTMLResponse:
    langue = request.query_params.get("langue", "fr")
    langue = langue if langue in TEXTES else "fr"
    reponses = {}
    for k, v in request.query_params.multi_items():
        if k.startswith("r.") and _CODE.match(k[2:]) and len(v) <= 300 and len(reponses) < 20:
            reponses[k[2:]] = v
    nonce = secrets.token_urlsafe(16)
    html = rendre(construire(reponses, langue), nonce)
    return HTMLResponse(html, headers={
        "Content-Security-Policy": f"default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{nonce}'; "
                                   "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        "Referrer-Policy": "no-referrer", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"})
