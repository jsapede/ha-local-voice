# Configuration côté Home Assistant

Deux intégrations Wyoming et une entrée dans le pipeline suffisent. Le reste de
ce document sert au réglage de l'agent de conversation, qui décide de la
latence perçue autant que la synthèse.

## 1. Ajouter les deux entrées Wyoming

Paramètres, Appareils et services, Ajouter une intégration, Wyoming.

| Entrée | Hôte | Port | Entité créée |
|---|---|---|---|
| Transcription | IP de la machine | 10300 | `stt.onnx_asr` |
| Synthèse | IP de la machine | 10200 | `tts.pocket_tts` |

Home Assistant valide la connexion au moment de l'ajout. Si l'entrée reste en
`not_loaded`, le port est fermé ou le service est arrêté : voyez
`journalctl -u wyoming-asr` et `journalctl -u wyoming-pocket-tts` sur la machine
qui héberge les modèles.

Les deux entrées se créent et se suppriment sans redémarrer Home Assistant. Une
entrée désactivée qui pointe vers un port fermé produit une erreur dans le
journal toutes les quelques minutes ; supprimez-la plutôt que de la laisser
désactivée.

## 2. Rattacher au pipeline

Paramètres, Assistants vocaux, votre pipeline.

- Moteur de conversation : celui que vous utilisez déjà
- Reconnaissance vocale : `stt.onnx_asr`
- Synthèse : `tts.pocket_tts`
- Voix : `estelle`
- Langue : `fr`

Côté application Companion, le pipeline utilisé est choisi dans ses propres
réglages. Un pipeline modifié dans Home Assistant ne change rien à l'application
si elle en désigne un autre.

## 3. Régler l'agent de conversation

Le TTS n'est pas streamé : Home Assistant rassemble tout le texte avant de
synthétiser. La latence perçue suit donc le nombre de mots produits. Sur Pocket
TTS, comptez environ 0,4 s de calcul par seconde d'audio.

Avec `extended_openai_conversation`, les réglages se trouvent dans les options de
l'entrée, pas dans le fichier d'intégration.

**`max_tokens`.** Le défaut est 500, dix fois trop pour du vocal. Mettez 200 et
pas moins : une réponse purement conversationnelle tient dans 80 jetons, mais un
appel de fonction (nom plus arguments `execute_service`) dépasse cette borne et
la requête échoue en `token length(80) exceeded`, sans que le prompt soit en
cause.

**`temperature`** à 0,3 pour stabiliser le ton. **`top_p`** peut rester à 1.
Aucun des deux ne raccourcit la réponse : ils changent la formulation, pas le
nombre de mots.

**Le prompt.** Ajoutez un bloc en tête, jamais à la place de l'existant : le
prompt par défaut contient le contexte domotique et la liste des entités, et le
remplacer casse l'accès aux équipements.

```
## Contraintes vocales, prioritaires sur tout le reste
- La réponse est lue par un TTS : visez 12 mots, jamais plus de 20.
- Une seule phrase. Pas de liste, pas de markdown, pas de symbole, pas d'emoji.
- Donnez le résultat directement, sans reformuler la question ni annoncer la procédure.
- Écrivez les nombres et les unités en toutes lettres : vingt et un degrés, pas 21°C.
- Si la demande contient plusieurs actions, exécutez-les puis résumez en une phrase.
```

## 4. Vérifier sans jouer de son

Le service `conversation.process` accepte `return_response` et renvoie le texte
exact que le TTS recevra. Pratique pour mesurer la longueur des réponses sans
réveiller la maison.

```sh
curl -s -X POST \
  -H "Authorization: Bearer $HASS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"text":"Quelle est la température du salon ?","language":"fr","agent_id":"conversation.extended_openai_conversation"}' \
  "$HASS_URL/api/services/conversation/process?return_response" \
  | jq -r '.service_response.response.speech.plain.speech'
```

Comptez les mots. Une réponse de 20 mots coûte environ 8 secondes de synthèse,
une de 6 mots environ 2,5 secondes.

## 5. Si la voix ne sort pas dans l'application

Le test de voix de l'interface et le dialogue empruntent deux chemins différents.
Faites parler une enceinte avec `tts.speak` : si l'entité passe à `playing`, la
chaîne Home Assistant vers Wyoming fonctionne et le problème est dans
l'application.

```sh
curl -s -X POST \
  -H "Authorization: Bearer $HASS_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"entity_id":"tts.pocket_tts","media_player_entity_id":"media_player.votre_enceinte","message":"Test de la chaîne vocale.","cache":false}' \
  "$HASS_URL/api/services/tts/speak"
```

Sur Android, le coupable habituel est le mode streaming. Voir la section
correspondante du `README.md`.
