"""Moteur local du banc : un serveur Ollama (licence MIT) sur la machine, sans aucun appel extérieur.

Le banc (app.banc.gemini.Banc) garde son historique au format google.genai ; ce client présente la même méthode
`models.generate_content` et convertit vers l'API /api/chat d'Ollama (documentation consultée le 28/11/2026 :
messages system/user/assistant/tool, `tool_calls`, `tool_name`, `think`, `options.num_ctx`, `keep_alive`).
Ainsi les protections du banc (masquage, contrôle des chiffres, identifiants de lot, délai) valent pour les deux.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx

SEUIL_CONTEXTE = 0.95   # au-delà, Ollama coupe le début de la conversation : les consignes peuvent être perdues


class ErreurOllama(RuntimeError):
    """Réponse en erreur du serveur local ; `status_code` est lu par le banc pour son message court."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def _outils(config) -> list[dict[str, Any]]:
    outils = []
    for outil in config.tools or []:
        for d in outil.function_declarations or []:
            outils.append({"type": "function", "function": {
                "name": d.name, "description": d.description or "",
                "parameters": d.parameters_json_schema or {"type": "object", "properties": {}}}})
    return outils


def _messages(contents, consignes: str | None) -> list[dict[str, Any]]:
    """Historique google.genai -> messages Ollama. La réflexion du modèle est renvoyée avec ses appels d'outils."""
    messages: list[dict[str, Any]] = [{"role": "system", "content": consignes}] if consignes else []
    for c in contents:
        parts = c.parts or []
        if c.role == "model":
            m: dict[str, Any] = {"role": "assistant",
                                 "content": "".join(p.text for p in parts if p.text and not p.thought)}
            reflexion = "".join(p.text for p in parts if p.text and p.thought)
            if reflexion:
                m["thinking"] = reflexion
            appels = [{"function": {"name": p.function_call.name, "arguments": dict(p.function_call.args or {})}}
                      for p in parts if p.function_call]
            if appels:
                m["tool_calls"] = appels
            messages.append(m)
            continue
        textes = [p.text for p in parts if p.text]
        if textes:
            messages.append({"role": "user", "content": "\n".join(textes)})
        for p in parts:
            if p.function_response:
                messages.append({"role": "tool", "tool_name": p.function_response.name,
                                 "content": json.dumps(p.function_response.response, ensure_ascii=False)})
    return messages


class _Modeles:
    def __init__(self, client: "ClientOllama"):
        self._c = client

    def generate_content(self, model: str, contents, config):
        from google.genai import types as t

        c = self._c
        delai_ms = getattr(getattr(config, "http_options", None), "timeout", None)
        delai = delai_ms / 1000 if delai_ms else c.delai_s
        corps = {"model": model, "messages": _messages(contents, config.system_instruction), "tools": _outils(config),
                 "stream": False, "think": c.reflexion, "keep_alive": c.keep_alive,
                 "options": {"temperature": config.temperature if config.temperature is not None else 0.2,
                             "num_ctx": c.num_ctx}}
        rep = c.http.post("/api/chat", json=corps, timeout=httpx.Timeout(delai))
        if rep.status_code != 200:
            try:
                detail = rep.json().get("error", "")
            except ValueError:
                detail = ""
            raise ErreurOllama(rep.status_code, str(detail)[:200])
        donnees = rep.json()
        message = donnees.get("message") or {}
        entree, sortie = donnees.get("prompt_eval_count") or 0, donnees.get("eval_count") or 0
        if entree + sortie >= SEUIL_CONTEXTE * c.num_ctx:
            c.journal(f"  !! contexte presque plein : {entree + sortie} jetons sur num_ctx={c.num_ctx}")
        parts = []
        if message.get("thinking"):
            parts.append(t.Part(text=message["thinking"], thought=True))
        texte = message.get("content") or ""
        if texte:
            parts.append(t.Part.from_text(text=texte))
        appels = []
        for a in message.get("tool_calls") or []:
            f = a.get("function") or {}
            arguments = f.get("arguments") or {}
            if isinstance(arguments, str):           # certains modèles renvoient les arguments en texte JSON
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    arguments = {}
            part = t.Part.from_function_call(name=f.get("name", ""), args=arguments)
            parts.append(part)
            appels.append(part.function_call)
        usage = SimpleNamespace(prompt_token_count=entree, candidates_token_count=sortie)
        if not texte and not appels:
            return SimpleNamespace(candidates=[], function_calls=[], text="", usage_metadata=usage)
        return SimpleNamespace(candidates=[SimpleNamespace(content=t.Content(role="model", parts=parts))],
                               function_calls=appels, text=texte, usage_metadata=usage)


class ClientOllama:
    """Client du serveur Ollama local, avec l'interface `client.models.generate_content` du banc."""

    def __init__(self, url: str, num_ctx: int, reflexion: bool = False, keep_alive: str = "30m",
                 delai_s: float = 30.0, journal=print, transport: httpx.BaseTransport | None = None):
        self.num_ctx = num_ctx
        self.reflexion = reflexion
        self.keep_alive = keep_alive
        self.delai_s = delai_s
        self.journal = journal
        self.http = httpx.Client(base_url=url, transport=transport)
        self.models = _Modeles(self)
