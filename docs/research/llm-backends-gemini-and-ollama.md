# Backends LLM à 0 € : Google Gemini API (`google-genai`) et Ollama

## Question

Quels sont le SDK officiel, la forme d'appel d'outils (function calling), les identifiants de modèles Flash et les contraintes de quota/API pour utiliser l'API Google Gemini (free tier / Google AI Pro) et Ollama en local à 0 € depuis Python ?

## Findings

- Le SDK Python officiel actuel pour l'API Gemini est `google-genai` (`from google import genai; from google.genai import types`), initialisé via `genai.Client()` qui lit `GEMINI_API_KEY` depuis l'environnement - `https://ai.google.dev/gemini-api/docs` (documentation Google AI for Developers).
- Les appels de fonctions utilisent `types.Tool(function_declarations=[...])` passé dans `types.GenerateContentConfig(tools=[...], temperature=0.0)` à `client.models.generate_content(...)`, et les appels demandés par le modèle sont exposés dans `response.function_calls` (`name`, `args`) - `https://ai.google.dev/gemini-api/docs/function-calling`.
- Les identifiants de modèles Flash documentés sur `ai.google.dev/gemini-api/docs/models` incluent `gemini-3.8-flash`, `gemini-3.5-flash-lite` et l'alias `gemini-flash-latest` (tandis que `gemini-2.5-flash` est déprécié) - `https://ai.google.dev/gemini-api/docs/models`.
- Le free tier Gemini API applique des limites RPM, TPM et RPD par projet et renvoie `429 ResourceExhausted` en cas de dépassement ; les déclarations d'outils et résultats d'outils comptent dans le budget TPM, ce qui justifie un backoff exponentiel et des schémas d'outils concis - `https://ai.google.dev/gemini-api/docs/rate-limits`.
- L'abonnement Google AI Pro fournit des crédits/quotas développeur applicables à l'API Gemini via Google AI Studio / Google Developer Program - documentation Google AI Pro / Google AI Studio.
- Ollama expose le tool calling en local sur `POST http://localhost:11434/api/chat` (et un endpoint compatible OpenAI `/v1/chat/completions`) via un tableau `tools` de format JSON Schema ; le modèle répond dans `message.tool_calls` (`function.name`, `function.arguments`) et reçoit le retour dans un message `{"role": "tool", "tool_name": ..., "content": ...}` - `https://github.com/ollama/ollama/blob/main/docs/api.md`.
- Sur la machine locale, `ollama` est installé (`/opt/homebrew/bin/ollama`) sans modèle téléchargé, sur un Apple M1 avec 8 Go de RAM (`sysctl hw.memsize` = `8589934592`) - vérifié par exécution locale.

- Vérifié sur la clé `GEMINI_API_KEY` locale avec `google-genai==3.12.0` (API `v1`) : `gemini-flash-latest` et `gemini-2.5-flash` renvoient `404 NOT_FOUND`, tandis que `gemini-3.5-flash-lite` répond en ~3,8 s (`1466/11` tokens) et devient le modèle par défaut du projet (`gemini-3.8-flash` est disponible mais très lent : ~10 min sur un appel simple).

## Unverified

- La qualité réelle du tool calling d'un modèle local 3B–4B dans Ollama sur 8 Go RAM en parallèle de Docker Postgres - à vérifier empiriquement par un run du harnais sur Ollama une fois l'adaptateur en place.
