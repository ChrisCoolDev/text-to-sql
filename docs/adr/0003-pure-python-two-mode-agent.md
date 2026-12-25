# 0003 — Architecture pure Python à deux modes comparables sans framework agentique

L'agent est implémenté en Python pur sans framework agentique (ni LangChain, ni LangGraph, ni LlamaIndex), derrière une interface fournisseur LLM fine (Google Gemini API par défaut, adaptateur optionnel Ollama). Deux modes partagent le même contrat d'entrée/sortie et le même harnais : un mode `baseline` (one-shot) et un mode `agent` (boucle d'outils bornée avec auto-correction sur erreur PostgreSQL).

## What would reverse it

Un besoin d'orchestration multi-agents complexe ou de reprise d'état distribuée qui dépasserait clairement une boucle synchrone bornée en Python pur.

## Considered options

- **Framework agentique (LangChain / LangGraph / LlamaIndex)**: masque les prompts, la boucle tool-use et le traçage derrière des abstractions lourdes, en contradiction avec l'objectif d'apprentissage des concepts et les refus de `PROJECT.md`.
- **Mode agent unique sans baseline**: empêcherait de mesurer objectivement dans le harnais le gain réel (et le surcoût en latence/tokens) de la boucle agentique par rapport à un simple appel one-shot.

## Consequences

Chaque étape (prompt envoyé, appels d'outils, SQL intermédiaires, erreurs PostgreSQL, latence, tokens) reste directement observable et facile à tracer. Le harnais peut comparer objectivement plusieurs configurations (`baseline` vs `agent`, modèle Gemini vs Ollama).
