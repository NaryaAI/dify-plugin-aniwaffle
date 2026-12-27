# Aniwaffle

[Aniwaffle](https://aniwaffle.com?utm_source=github&utm_medium=referral&utm_campaign=integration-dify-ja)のアニメ風キャラクターボイスによるテキスト読み上げです。英語と日本語に対応しています。アプリの返答を読み上げたり、ワークフローでテキストからMP3ファイルを作ったりできます。

ソースコードと不具合の報告：https://github.com/NaryaAI/dify-plugin-aniwaffle

## 設定

Difyのワークスペースのオーナーまたは管理者のアカウントと、Aniwaffleのアカウントが必要です。

1. プラグインをインストールします。
2. Aniwaffleで[APIキーを作成](https://aniwaffle.com/app/keys?utm_source=github&utm_medium=referral&utm_campaign=integration-dify-ja)します。
3. Difyで**連携** › **モデルプロバイダー**を開きます。AniwaffleのカードでAPIキーを追加し、保存します。Difyがその場でキーを確認します。
4. 同じページの**システムモデル設定**を押します。**テキストから音声への変換モデル**でWaffleのモデルを選び、**保存**を押します。

アプリで誰が再生しても、このキーのAniwaffleワークスペースのクレジットを使います。

## アプリの返答を読み上げる

1. アプリの機能の設定を開きます。チャットボットでは、プレビューのチャットの下にある**管理**を押します。チャットフローでは、右上の**機能**を押します。
2. **テキストから音声へ**をオンにします。その行にマウスカーソルを合わせて**音声設定**を押し、ボイスを選びます。
3. アプリを公開します。Webアプリで返答にマウスカーソルを合わせ、スピーカーのアイコンを押します。

返答を自動で読み上げるには、**音声設定**で**自動再生**をオンにします。使えるのはチャットボットです。Dify 1.21.0のチャットフローでは、音声が届く前に返答の通信が終わるため、スピーカーのアイコンを使ってください。

## ワークフローで音声ファイルを作る

1. **ユーザー入力**のノードに、読み上げるテキストの入力フィールドを追加します。LLMなど、ほかのノードのテキストも使えます。
2. その後ろに、Difyに付属する**Audio** › **Text To Speech**のツールを追加します。
3. ツールの**Text**欄で`/`を入力し、そのテキストを選びます。
4. **Model**でWaffleのモデルを選び、そのモデル名が付いた欄でボイスを選びます。
5. ツールの後ろに**出力**のノードを追加します。出力に名前を付け、値にツールの`files`を選びます。MP3ファイルが1つ入ります。

このノードで使えるのは内蔵ボイスだけです。Aniwaffle Studioで作ったボイスは、アプリで使えます。

## モデル

| モデル | 向いている用途 |
| --- | --- |
| Waffle Mono Flash (`waffle:0.1-flash-preview`) | ふだんの会話。感情表現はMonoより控えめです。 |
| Waffle Mono (`waffle:0.1-preview`) | 感情豊かなキャラクターの演技。 |
| Waffle Stereo (`waffle:0.1-stereo-preview`) | 2チャンネル。声を左右に配置するタグが使えます。 |

内蔵ボイスは、どのWaffleモデルでも使えます。アプリの一覧には、Aniwaffle Studioで作ったボイスも表示されます。ほかの音声サービスのカスタムボイスは、モデルによっては使えないことがあります。

**(non-commercial)**と付いたボイスの音声は商用利用できません。自分で作ったボイスにこの印がなくても、商用利用が許可されているという意味ではありません。Freeプランは原則として個人利用向けです。詳しくは[利用量と課金](https://aniwaffle.com/docs/ja/api-reference?utm_source=github&utm_medium=referral&utm_campaign=integration-dify-ja#billing)をご覧ください。

## 声の演技を指定する

テキストにタグを書くと、感情や話し方を指定したり、笑い声などを入れたりできます。

```text
<happy>Welcome back!</happy> [laughing] <whispering>I saved you the last waffle.</whispering>
<happy>おかえり！</happy> [laughing] <whispering>ずっと待ってたんだよ。</whispering>
```

アプリのモデルにタグを書かせることもできます。Difyのチャットでは、`<...>`のタグは表示されませんが、`[laughing]`などはそのまま表示されます。詳しくは[タグのガイド](https://aniwaffle.com/docs/ja/emotion-tags?utm_source=github&utm_medium=referral&utm_campaign=integration-dify-ja)をご覧ください。

ネイティブステレオにも対応しています。定位タグで左耳や右耳のすぐそばに声を配置できるので、ASMRやヘッドホンで聞く音声に向いています。モデルは[Waffle Stereo](https://aniwaffle.com/docs/ja/stereo?utm_source=github&utm_medium=referral&utm_campaign=integration-dify-ja)を選んでください。

```text
<left:near><whispering>聞こえる？</whispering></left:near>
```

ほかのかっこは普通の文字として読みます。`[名前](アドレス)`の形のリンクは名前だけを読み、よく使われるHTMLタグは読みません。

`<think>`タグの中の推論は読み上げません。ただし**自動再生**では、長い推論がいくつかに分かれて届き、途中の部分がAniwaffleに送られて読み上げられることがあります。人に知られたくない内容を扱うときは、モデルの設定で推論をオフにするか、チャットフローのLLMノードで**推論タグの分離を有効にする**をオンにしてください。

## 長いテキスト

長いテキストは、いくつかのリクエストに分けて送ります。そのため、Freeプランでも通常は長い返答を読み上げられます（[上限](https://aniwaffle.com/docs/ja/api-reference?utm_source=github&utm_medium=referral&utm_campaign=integration-dify-ja#limits)）。できるだけ文の終わりで区切り、難しいときは読点や空白で区切ります。各リクエストは、タグとエスケープを含めて500文字以内に収めます。そのため、区切りのない長い文は途中で切ることもあります。アプリでは、最初の部分ができると再生が始まります。ワークフローでは、ファイル全体ができるまで待ちます。

1回の呼び出しで読み上げられるのは、省かれる推論を除いて10,000文字までです。

## 接続

Difyのプラグインを動かすマシンから`https://aniwaffle.com`（ポート443）に接続できる必要があります。ほかのサーバーには接続しません。

## 送信する内容

| タイミング | `https://aniwaffle.com`に送る内容 |
| --- | --- |
| APIキーを保存するとき、Difyが声の一覧を表示するとき | APIキー |
| アプリやワークフローが音声を作るとき | APIキー、読み上げるテキスト、声のID、モデルのID |

どのリクエストにも、プラグインの名前とバージョン（例：`dify/0.0.1`）が付きます。

プライバシーポリシー：https://aniwaffle.com/privacy

お問い合わせ：hello@narya.ai
