# Aniwaffle

Text to speech with [Aniwaffle](https://aniwaffle.com)'s anime-style character voices, in Japanese, English and more. Your apps can read their answers aloud, and a workflow can turn text into an MP3 file.

Source code and issues: https://github.com/NaryaAI/dify-plugin-aniwaffle

## Set up

You need an owner or admin account in your Dify workspace, and an Aniwaffle account.

1. Install the plugin.
2. [Create an API key](https://aniwaffle.com/app/keys) in Aniwaffle.
3. In Dify, open **Integrations** > **Model Provider**. On the Aniwaffle card, select **Add API Key**, then **Add API Key** again, paste the key and select **Save**. Dify checks the key right away.
4. On the same page, select **Default Models**. Under **Text-to-Speech Model**, choose a Waffle model and select **Save**.

Speech uses the credits of the Aniwaffle workspace the key belongs to, whoever plays it in your apps.

## Let an app read its answers aloud

1. Open the app's features. In a Chatbot, select **Manage** under the preview chat. In a Chatflow, select **Features** at the top right.
2. Turn on **Text to Speech**. Point at that row, select **Voice Settings** and choose a voice.
3. Publish the app. In the web app, point at an answer and select the speaker icon.

![The voice menu in the app's features](_assets/voices.png)

To play every answer by itself, turn on **Auto Play** in **Voice Settings**. This works in Chatbot apps. In a Chatflow, Dify 1.21.0 ends the answer before the sound arrives, so use the speaker icon there.

## Make an audio file in a workflow

1. In the **User Input** node, add a text field for the words to speak. The text can also come from another node, such as an LLM.
2. After it, add the tool **Audio** > **Text To Speech**, which comes with Dify.
3. In the tool's **Text** field, type `/` and choose that text.
4. Choose a Waffle model under **Model**, and a voice under the field named after that model.
5. After the tool, add an **Output** node. Give the output a name, and choose the tool's `files` as its value. It holds one MP3 file.

![The Text To Speech node with a Waffle model](_assets/workflow.png)

This node accepts the built-in voices only. Voices you made in Aniwaffle Studio work in apps.

## Models

| Model | Best for |
| --- | --- |
| Waffle Mono Flash (`waffle:0.1-flash-preview`) | Everyday conversation, with subtler emotion than Mono. |
| Waffle Mono (`waffle:0.1-preview`) | Expressive character acting. |
| Waffle Stereo (`waffle:0.1-stereo-preview`) | Two channels, with tags that place the voice left or right. |

Every voice in the menu works with every Waffle model. In an app, the menu also shows the voices you made in Aniwaffle Studio.

Audio from a voice marked **(non-commercial)** is not for commercial use. A missing mark on a voice of your own is not a permission. The Free plan is for personal use. See [usage and billing](https://aniwaffle.com/docs/api-reference#billing).

## Direct the voice

Tags in the text set the emotion and the delivery, and add sounds:

```text
<happy>Welcome back!</happy> [laughing] <whispering>I saved you the last waffle.</whispering>
```

You can ask your app's model to write them. Dify's chat hides the tags in `<...>` but shows sounds such as `[laughing]`. See the [tag guide](https://aniwaffle.com/docs/emotion-tags).

Other brackets are read as normal text. Links are read by their name only, and common HTML tags are left out.

If your model writes its thinking in `<think>` tags, that part is not read aloud. **Auto Play** is an exception: Dify sends the answer in pieces there, and the middle of a long thinking block looks like any other text. Turn thinking off in the model's settings, or in a Chatflow turn on **Enable reasoning tag separation** in the LLM node.

## Long texts

The plugin sends long text in several requests of up to 500 characters each, so long answers also work on the Free plan. It cuts at the end of a sentence where it can, or else at a comma or a space. In an app, playback starts when the first part is ready. A workflow waits for the whole file.

The limit is 10,000 characters at a time.

## Connection

The machine that runs Dify's plugins must reach `https://aniwaffle.com` (port 443). The plugin contacts no other server.

## What it sends

| When | What is sent to `https://aniwaffle.com` |
| --- | --- |
| You save the API key, or Dify shows the list of voices | The API key |
| An app or a workflow turns text into speech | The API key, the text to speak, the voice ID and the model ID |

Every request also carries the plugin's name and version, such as `dify/0.0.1`.

Privacy policy: https://aniwaffle.com/privacy

## If there is no sound

| What you see | What to do |
| --- | --- |
| "Invalid API key or token" | Create a new key and save it in **Model Provider**. |
| "This is not an Aniwaffle API key" | The key has a space, a line break or another character that no key has. Copy it again. |
| `insufficient_credit` | The Aniwaffle workspace does not have enough credits. |
| `invalid_voice` | Choose another voice. This one was deleted, belongs to another Aniwaffle workspace or has no usable recording. |
| `rate_limited` | The speech service is busy, or your workspace already runs as many requests at once as it may. The plugin has tried for up to 30 seconds. Try again later. |
| "Aniwaffle sent WAV instead of MP3" | Some older workspaces get WAV. Write to hello@narya.ai to have yours switched to MP3. |
| "Could not reach aniwaffle.com" | Check the network of the machine that runs Dify. |
| Only the built-in voices are in the menu | Dify could not load your workspace's list. Check the key, then open the menu again. |
| No **Text to Speech** in the app's features | Choose a **Text-to-Speech Model** under **Default Models**. |

Questions: hello@narya.ai

## License

BSD-2-Clause
