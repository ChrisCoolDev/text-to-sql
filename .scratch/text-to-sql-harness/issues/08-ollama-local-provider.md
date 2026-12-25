# 08: Adaptateur LLM local Ollama (`--provider ollama`)

**What becomes true:** On peut exécuter `ask` et `eval` (en mode `baseline`, et en mode `agent` avec tool calling dès que le ticket 06 est présent) contre un modèle local servi par Ollama via son endpoint `/api/chat`, à 0 € et hors ligne, simplement en passant `--provider ollama` (et en configurant le modèle via flag ou variable d'environnement).

**Blocked by:** 01

**Status:** open

**Type:** build

## Acceptance criteria

- [ ] L'adaptateur Ollama implémente exactement la même interface fournisseur que l'adaptateur Gemini, supporte la génération simple et les appels d'outils structurés via `POST /api/chat` (`tools`, `message.tool_calls`, retour `role: "tool"`), remonte latence et compteurs de tokens, et remonte une erreur explicite si le serveur Ollama local n'est pas joignable - checked by: tests de contrat sur réponses HTTP enregistrées et test d'erreur de connexion.
- [ ] La CLI accepte `--provider gemini|ollama` et `--model` sur `ask` (et `eval` si présent) sans modifier la logique métier de l'orchestrateur - checked by: tests sur le seam CLI et le seam `ask`.
- [ ] Typecheck et suite complète sont au vert - checked by: exécution de `./checks.sh` avec code de sortie 0.

## Evidence

(À remplir en stage 5.)

## Review

(À remplir en stage 6.)

## Notes

Si un petit modèle local (3B-4B adapté aux 8 Go de RAM de l'Apple M1) est téléchargé par l'utilisateur lors du ticket, documenter le modèle testé et ses performances observées dans l'évidence du ticket.
