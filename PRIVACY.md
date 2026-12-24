# Privacy

The plugin collects no data for itself and has no analytics. It talks to one service, `https://aniwaffle.com`, and only when Dify asks it to.

| When | What is sent |
| --- | --- |
| You save the API key, or Dify shows the list of voices | Your Aniwaffle API key |
| An app or a workflow turns text into speech | Your API key, the text to speak, the voice ID and the model ID |

The text is whatever your app reads aloud. It can contain personal data if the app's answers do.

Every request also carries the plugin's name and version, such as `dify/0.0.1`, so Aniwaffle can tell which integration is calling. It is the same for everyone who uses this version.

The plugin does not send Dify user IDs, conversation IDs or names. It stores nothing and does not log the text or the key. Dify stores the API key.

How Aniwaffle handles what it receives is described in the Aniwaffle privacy policy: https://aniwaffle.com/privacy

Questions: hello@narya.ai
