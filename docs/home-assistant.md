# Home Assistant configuration

Two Wyoming integrations and one pipeline entry are enough to get sound. The
rest of this page covers the conversation agent, which shapes perceived latency
as much as the synthesis engine does.

## 1. Add the two Wyoming entries

Settings, Devices and services, Add integration, Wyoming.

| Entry | Host | Port | Entity created |
|---|---|---|---|
| Speech-to-text | this machine's IP | 10300 | `stt.onnx_asr` |
| Text-to-speech | this machine's IP | 10200 | `tts.pocket_tts` |

Home Assistant validates the connection while adding the entry. If it stays
`not_loaded`, the port is closed or the service is down: check
`journalctl -u wyoming-asr` and `journalctl -u wyoming-pocket-tts` on the machine
hosting the models.

Both entries can be added and removed without restarting Home Assistant. A
disabled entry pointing at a closed port logs an error every few minutes; delete
it rather than leaving it disabled.

## 2. Attach to a pipeline

Settings, Voice assistants, your pipeline.

- Conversation agent: whichever you already use
- Speech-to-text: `stt.onnx_asr`
- Text-to-speech: `tts.pocket_tts`
- Voice: `estelle`
- Language: `fr`

The Companion app selects its pipeline in its own settings. Editing a pipeline
in Home Assistant changes nothing if the app points at another one.

## 3. Tune the conversation agent

The TTS is not streamed: Home Assistant collects the entire text before
synthesising. Perceived latency therefore follows the number of words produced.
On Pocket TTS, budget about 0.4 s of compute per second of audio.

With `extended_openai_conversation`, these settings live in the entry options,
not in the integration file.

**`max_tokens`.** The default is 500, ten times too much for voice. Set 200 and
no less: a purely conversational answer fits in 80 tokens, but a function call
(tool name plus `execute_service` arguments) overshoots that bound and the
request fails with `token length(80) exceeded`, with nothing wrong in the prompt.

**`temperature`** at 0.3 to steady the tone. **`top_p`** can stay at 1. Neither
shortens the answer: they change the wording, not the word count.

**The prompt.** Add a block at the top, never in place of what is already there:
the default prompt carries the home-automation context and the entity list, and
replacing it breaks device access.

```
## Voice constraints, overriding everything else
- The answer is read by a TTS: aim for 12 words, never more than 20.
- A single sentence. No list, no markdown, no symbol, no emoji.
- Give the result directly, without restating the question or announcing the procedure.
- Spell out numbers and units: twenty-one degrees, not 21 C.
- If the request contains several actions, run them then summarise in one sentence.
```

## 4. Verify without making noise

The `conversation.process` service accepts `return_response` and returns the
exact text the TTS will receive. Useful to measure answer length without waking
the house.

```sh
curl -s -X POST \
  -H "Authorization: Bearer ***" \
  -H "Content-Type: application/json" \
  -d '{"text":"What is the living room temperature?","language":"en","agent_id":"conversation.extended_openai_conversation"}' \
  "$HASS_URL/api/services/conversation/process?return_response" \
  | jq -r '.service_response.response.speech.plain.speech'
```

Count the words. A 20-word answer costs roughly 8 seconds of synthesis, a
6-word one about 2.5 seconds.

## 5. When the app stays silent

The voice test in the UI and the actual dialogue take two different paths. Make a
speaker talk with `tts.speak`: if the entity reaches `playing`, the Home
Assistant to Wyoming path works and the problem sits in the app.

```sh
curl -s -X POST \
  -H "Authorization: Bearer ***" \
  -H "Content-Type: application/json" \
  -d '{"entity_id":"tts.pocket_tts","media_player_entity_id":"media_player.your_speaker","message":"Voice chain test.","cache":false}' \
  "$HASS_URL/api/services/tts/speak"
```

On Android the usual culprit is streaming mode. See the Troubleshooting section
of the main `README.md`.
