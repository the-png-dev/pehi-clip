"""Client des fournisseurs d'IA compatibles OpenAI.

OpenCode Go exige un en-tête `x-opencode-session` stable et facture les tokens
de raisonnement : on envoie `reasoning_effort: "none"` et on ne l'enlève que si
le serveur le refuse. DeepSeek direct utilise la même boucle, sans ces détails.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from ..config import AiConfig, Settings
from ..errors import AiError

log = logging.getLogger("pehi.ai")

USER_AGENT = "pehi-clip/0.1"


def parse_json_loose(text: str) -> dict:
    """Extrait un objet JSON même si le modèle l'a entouré de texte ou de fences."""
    raw = (text or "").strip()
    if not raw:
        raise AiError("réponse vide du modèle")
    if raw.startswith("```"):
        raw = raw.split("```", 2)[1] if raw.count("```") >= 2 else raw.strip("`")
        if raw.lstrip().lower().startswith("json"):
            raw = raw.lstrip()[4:]
    start = raw.find("{")
    end = raw.rfind("}")
    if start == -1 or end <= start:
        raise AiError(f"aucun objet JSON dans la réponse : {raw[:160]!r}")
    candidate = raw[start : end + 1]
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise AiError(f"JSON invalide ({exc.msg}) : {candidate[:200]!r}") from exc
    if not isinstance(parsed, dict):
        raise AiError("le modèle n'a pas renvoyé un objet JSON")
    return parsed


class AiClient:
    def __init__(self, settings: Settings, config: AiConfig | None = None):
        self.settings = settings
        self.cfg = config or settings.ai()
        self._effort = self.cfg.effort
        self._json_mode = True
        self.usage = {"requests": 0, "prompt_tokens": 0, "completion_tokens": 0}

    # ------------------------------------------------------------------ interne
    def _session_id(self) -> str:
        forced = (self.settings.opencode_session or "").strip()
        if forced:
            return forced
        day = datetime.now(UTC).strftime("%Y%m%d")
        return f"pehi-{self.cfg.model}-{day}"

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        }
        # Un endpoint local (Ollama, LM Studio) peut très bien vivre sans clé.
        if self.cfg.api_key:
            headers["Authorization"] = f"Bearer {self.cfg.api_key}"
        if self.cfg.session_header:
            # Sans cet en-tête, OpenCode Go répond 400 MissingSessionID.
            headers["x-opencode-session"] = self._session_id()
        return headers

    def _payload(self, messages: list[dict], *, max_tokens: int, temperature: float) -> dict:
        payload: dict[str, Any] = {
            "model": self.cfg.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if self._effort:
            payload["reasoning_effort"] = self._effort
        if self._json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    @property
    def endpoint(self) -> str:
        return f"{self.cfg.base_url.rstrip('/')}/chat/completions"

    # ---------------------------------------------------------------------- API
    def chat(
        self,
        messages: list[dict],
        *,
        max_tokens: int = 1600,
        temperature: float = 0.4,
    ) -> str:
        last_error = ""
        for attempt in range(self.settings.ai_retries + 1):
            try:
                response = httpx.post(
                    self.endpoint,
                    headers=self._headers(),
                    json=self._payload(
                        messages, max_tokens=max_tokens, temperature=temperature
                    ),
                    timeout=self.settings.ai_timeout_s,
                )
            except httpx.HTTPError as exc:
                last_error = f"réseau : {exc}"
                if attempt < self.settings.ai_retries:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise AiError(last_error) from exc

            if response.status_code == 400:
                detail = (response.text or "")[:400]
                low = detail.lower()
                # Certains contrats refusent un levier : on rejoue sans lui.
                if self._effort and ("effort" in low or "reasoning" in low):
                    log.info("le fournisseur refuse reasoning_effort, rejeu sans le levier")
                    self._effort = None
                    continue
                if self._json_mode and ("response_format" in low or "json" in low):
                    log.info("le fournisseur refuse response_format, rejeu en texte")
                    self._json_mode = False
                    continue
                raise AiError(f"requête refusée (400) : {detail}")

            if response.status_code in (401, 403):
                raise AiError(
                    "clé refusée par le fournisseur (401/403) — vérifie OPENCODE_API_KEY "
                    "et le forfait OpenCode Go"
                )
            if response.status_code == 429 or response.status_code >= 500:
                last_error = f"HTTP {response.status_code} : {(response.text or '')[:200]}"
                if attempt < self.settings.ai_retries:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                raise AiError(f"fournisseur indisponible — {last_error}")
            if response.status_code != 200:
                raise AiError(
                    f"HTTP {response.status_code} : {(response.text or '')[:300]}"
                )

            try:
                data = response.json()
            except ValueError as exc:
                raise AiError("réponse du fournisseur non-JSON") from exc

            usage = data.get("usage") or {}
            self.usage["requests"] += 1
            self.usage["prompt_tokens"] += int(usage.get("prompt_tokens") or 0)
            self.usage["completion_tokens"] += int(usage.get("completion_tokens") or 0)

            choices = data.get("choices") or []
            if not choices:
                raise AiError("réponse sans choix")
            message = choices[0].get("message") or {}
            content = message.get("content")
            if isinstance(content, list):
                content = "".join(
                    part.get("text", "") for part in content if isinstance(part, dict)
                )
            if not (content or "").strip():
                reasoning = message.get("reasoning_content") or ""
                raise AiError(
                    "le modèle n'a produit aucun contenu final"
                    + (f" (raisonnement : {reasoning[:120]!r})" if reasoning else "")
                )
            return str(content)

        raise AiError(last_error or "appel modèle impossible")

    def chat_json(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int = 1600,
        temperature: float = 0.4,
    ) -> dict:
        text = self.chat(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_tokens=max_tokens,
            temperature=temperature,
        )
        return parse_json_loose(text)

    # -------------------------------------------------------------------- santé
    def list_models(self) -> list[str]:
        """Modèles exposés par l'endpoint, pour peupler le sélecteur."""
        if self.cfg.provider == "mock":
            return ["mock"]
        url = f"{self.cfg.base_url.rstrip('/')}/models"
        try:
            response = httpx.get(url, headers=self._headers(), timeout=20)
        except httpx.HTTPError as exc:
            raise AiError(f"réseau : {exc}") from exc
        if response.status_code in (401, 403):
            raise AiError("clé refusée par le fournisseur (401/403)")
        if response.status_code != 200:
            raise AiError(f"HTTP {response.status_code} : {(response.text or '')[:200]}")
        try:
            data = response.json()
        except ValueError as exc:
            raise AiError("le fournisseur n'a pas renvoyé de JSON") from exc
        items = data.get("data") if isinstance(data, dict) else None
        models = [
            str(item.get("id"))
            for item in (items or [])
            if isinstance(item, dict) and item.get("id")
        ]
        return sorted(models)

    def probe(self) -> dict:
        if self.cfg.provider == "mock":
            return {"ok": True, "provider": "mock", "model": "mock", "detail": "mode hors-ligne"}
        url = f"{self.cfg.base_url.rstrip('/')}/models"
        try:
            response = httpx.get(url, headers=self._headers(), timeout=15)
        except httpx.HTTPError as exc:
            return {
                "ok": False,
                "provider": self.cfg.provider,
                "model": self.cfg.model,
                "detail": f"réseau : {exc}",
            }
        if response.status_code in (401, 403):
            return {
                "ok": False,
                "provider": self.cfg.provider,
                "model": self.cfg.model,
                "detail": "clé refusée (401/403)",
            }
        if response.status_code == 404:
            return {
                "ok": True,
                "provider": self.cfg.provider,
                "model": self.cfg.model,
                "detail": "endpoint /models absent — clé non vérifiée",
            }
        if response.status_code != 200:
            return {
                "ok": False,
                "provider": self.cfg.provider,
                "model": self.cfg.model,
                "detail": f"HTTP {response.status_code}",
            }
        try:
            ids = [item.get("id") for item in (response.json().get("data") or [])]
        except ValueError:
            ids = []
        present = self.cfg.model in ids
        return {
            "ok": True,
            "provider": self.cfg.provider,
            "model": self.cfg.model,
            "detail": "" if present or not ids else "modèle absent du catalogue",
            "models": ids[:12],
        }
