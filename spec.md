# キャラクター音声応答・韻律制御比較実験システム 仕様書

## 1. 文書情報

### 1.1 文書名

キャラクター音声応答・韻律制御比較実験システム 仕様書

### 1.2 目的

本システムは、複数キャラクターの口調・思考傾向・韻律傾向を LLM に再現させ、その返答を VOICEVOX Engine および VOICEVOX Core に適用したときの自然さ、制御しやすさ、再現性を比較するための実験用アプリケーションである。

比較対象は以下の軸を持つ。

* LLM の違い
  * ローカル LLM
  * OpenAI API
* 音声合成方式の違い
  * VOICEVOX Engine
  * VOICEVOX Core
* 音声制御の違い
  * テキストのみ
  * テキスト + global prosody
  * テキスト + global prosody + 読み補正 + 強調指定
* キャラクターの違い
  * 四国めたん
  * ずんだもん
  * 春日部つむぎ
* 会話方式の違い
  * Stateless
  * Chat
  * Auto Dialogue
* 表示方式の違い
  * 音声のみ
  * 口パク付き
  * 口パク + 瞬き付き

### 1.3 想定用途

本システムは実験目的で使用する。
商用運用、配布用完成品、リアルタイム対話製品の完成版は対象外とする。

---

## 2. スコープ

### 2.1 対象

本仕様の対象は以下とする。

* テキスト入力による発話生成
* LLM によるキャラクター口調の返答生成
* LLM による韻律制御用 JSON 生成
* VOICEVOX Engine / Core を用いた音声合成
* `AudioQuery` 相当データからの lab 生成
* lab ベースの口パク
* 差分画像方式による瞬き
* 会話ログ保持
* セッション管理
* キャラクター同士の自動会話
* 実験条件ごとの比較実行
* 音声、JSON、中間生成物、メトリクスの保存

### 2.2 対象外

本仕様では以下を対象外とする。

* STT
* マイク入力
* 完全リアルタイム会話
* Live2D
* 視線制御
* 顔の傾き
* 体の揺れ
* 高度な感情表情制御
* 複数話者同時発声
* 商用配布用インストーラ
* 本番用の高負荷最適化
* 立ち絵アセットのライセンス確定

---

## 3. 基本方針

### 3.1 入力方式

入力はテキストのみとする。
今回の主題は LLM と TTS の比較であり、STT は評価軸を増やしすぎるため採用しない。

### 3.2 アバター方式

Live2D は採用しない。
アバターは差分画像方式とし、以下の構成で扱う。

* 体 + 髪 + 顔土台を含む固定背景画像
* 目画像差し替えによる瞬き
* 口画像差し替えによる口パク

### 3.3 PSD の扱い

PSD は素材の元データとして扱う。
実行時に PSD を直接操作しない。必要な画像は事前に PNG へ書き出して使用する。

### 3.4 口パク方式

口パクは lab ベースで制御する。
VOICEVOX Engine / Core から直接 lab を受け取る前提にはせず、`AudioQuery` 相当の情報からアプリ側で lab および viseme タイムラインを生成する。

### 3.5 会話方式

単発試行と会話継続の両方を扱えるようにする。
通常利用では Chat 方式を標準とし、比較実験では Stateless を使えるようにする。
加えて、キャラクター同士が自動で会話を継続する Auto Dialogue モードを持つ。

---

## 4. 対象環境

* OS: Windows 11 x64
* CPU: Intel Core Ultra 7 165U
* RAM: 32GB
* 実装言語: Python
* 初期実装: Python 単体で完結
* ネット接続

  * OpenAI 利用時は必要
  * ローカル LLM / ローカル TTS のみ使用時は不要

---

## 5. システム構成

本システムは以下の論理層で構成する。

1. UI 層
2. Orchestrator 層
3. Session 管理層
4. LLM Provider 層
5. Response Normalizer 層
6. Prosody Adapter 層
7. TTS Backend 層
8. LipSync Generator 層
9. Avatar Renderer 層
10. Artifact Store 層

### 5.1 処理フロー

```text
テキスト入力
  -> Session 管理
  -> LLM Provider
  -> 正規化済みレスポンス JSON
  -> Prosody Adapter
  -> VOICEVOX Engine / Core
  -> WAV
  -> LipSync Generator
     -> output.lab
     -> viseme_timeline.json
  -> Avatar Renderer
  -> 保存
  -> 比較表示
```

### 5.2 Auto Dialogue 時の処理フロー

```text
テーマ入力 or 初回発話
  -> 発話者スケジューラ
  -> 対象キャラクター用 LLM 呼び出し
  -> 正規化済みレスポンス JSON
  -> TTS
  -> 口パク / 瞬き表示
  -> ターン保存
  -> 停止条件判定
  -> 継続なら次キャラクターへ
```

---

## 6. キャラクター要件

本システムでは、選択されたキャラクターに応じて LLM の返答内容と韻律傾向を変化させる。

### 6.1 対象キャラクター

* 四国めたん
* ずんだもん
* 春日部つむぎ

### 6.2 キャラクター別の話し方傾向

#### 四国めたん

* 理屈っぽい
* 説明の筋道を立てやすい
* やや理知的
* 落ち着いた印象
* 感情よりも整理を優先する
* prosody は比較的安定し、抑揚はやや控えめでもよい

#### ずんだもん

* 素朴
* 勢い重視
* 少し抜け感がある
* 深い分析より、思いつきっぽく返すことがある
* 親しみやすい
* prosody はやや抑揚強めでもよい

#### 春日部つむぎ

* 直感的
* テンポがよい
* 感覚で判断したような返しが多い
* 軽快
* 説明を詰めすぎず自然な言い回しを優先する
* prosody は軽めで前向きな印象でもよい

### 6.3 キャラクター表現の制約

キャラクターらしさは出すが、以下は避ける。

* 過剰な誇張
* 記号的すぎる語尾連発
* 不自然な芝居がかった言い回し
* 内容が崩壊するほどの性格演出

---

## 7. 実験条件

### 7.1 基本比較条件

最低限、以下の 4 条件を切り替えて実行できること。

| 条件ID | LLM        | TTS             |
| ---- | ---------- | --------------- |
| A    | OpenAI API | VOICEVOX Engine |
| B    | OpenAI API | VOICEVOX Core   |
| C    | ローカル LLM   | VOICEVOX Engine |
| D    | ローカル LLM   | VOICEVOX Core   |

### 7.2 制御モード

各条件で以下の 3 モードを比較できること。

| モード | 内容                                                          |
| --- | ----------------------------------------------------------- |
| M1  | spoken_text のみ                                              |
| M2  | spoken_text + global prosody                                |
| M3  | spoken_text + global prosody + reading_overrides + emphasis |

### 7.3 キャラクター軸

各入力に対して、以下のキャラクターを切り替えられること。

* 四国めたん
* ずんだもん
* 春日部つむぎ

### 7.4 表示軸

各実験で以下の表示状態を切り替えられること。

* 音声のみ
* 口パクあり
* 口パク + 瞬きあり

### 7.5 会話管理軸

各実験で以下の会話管理モードを切り替えられること。

* Stateless モード
* Chat モード
* Auto Dialogue モード

---

## 8. LLM 要件

### 8.1 共通方針

LLM は返答文だけでなく、音声制御に必要な情報を含む構造化データを返す。

### 8.2 LLM の責務

LLM は以下を返す。

* `spoken_text`
* `persona`
* `prosody`
* `delivery_notes`
* `reading_overrides`
* `emphasis`

### 8.3 返答の基本ルール

* キャラクターらしさを反映する
* 原則 1〜2 文
* 20〜80 文字程度を目安とする
* 内容は簡潔でよい
* 必ず JSON として返す
* 不明な値は安全なデフォルト寄りで返す

### 8.4 キャラクター別指示

#### 四国めたん

* 整理して話す
* 筋道立てて説明する
* やや理屈っぽくてよい
* 落ち着きがある
* 相手の呼び方: ずんだもん→「ずんだもん」、春日部つむぎ→「つむぎ」

#### ずんだもん

* 親しみやすい
* 素朴
* 少し抜け感がある
* 深く考え込みすぎず、勢いで返してもよい
* 一人称は「ずんだもん」を使う
* 相手の呼び方: 四国めたん→「めたん」、春日部つむぎ→「つむぎ」

#### 春日部つむぎ

* 直感的
* テンポがよい
* 感覚で素早く返す
* かたい説明より自然な言い回しを優先する
* 相手の呼び方: 四国めたん→「めたんさん」、ずんだもん→「ずんだもん先輩」

### 8.5 Provider 方針

* OpenAI Provider は Structured Outputs を優先使用する
* Local Provider は OpenAI 互換 endpoint を第一候補とする
* Local Provider では JSON 破綻が起きうる前提で、アプリ側で再検証する
* Local Provider の `temperature` は `0.3` を既定とする
* Local Provider では compact prompt を使用する（詳細は §8.7）

### 8.6 Auto Dialogue 時の追加ルール

Auto Dialogue では各キャラクターに以下の制約を加える。

* 直前発話の単なる言い換えを避ける
* 少なくとも 1 つの新規情報、補足、質問、または視点追加を行う
* 会話テーマから大きく逸脱しない
* 必要に応じて結論に近づける
* 無意味な同意の繰り返しを避ける

通常会話 / Auto Dialogue の両方で、以下のキャラクター口調制約を system prompt に含めること。

* 四国めたん: です・ます調に寄せすぎず、自然体で少し知的な口調。ずんだもんは「ずんだもん」、春日部つむぎは「つむぎ」と呼ぶ
* ずんだもん: 一人称を `ずんだもん` にし、語尾を `なのだ` に寄せる。四国めたんは「めたん」、春日部つむぎは「つむぎ」と呼ぶ
* 春日部つむぎ: 一人称を `あーし` にする。四国めたんは「めたんさん」、ずんだもんは「ずんだもん先輩」と呼ぶ

また、英単語・略語・製品名が `spoken_text` に残る場合は、原則としてカタカナ寄りに言い換えること。
英字表記を残す必要がある場合は、`reading_overrides` にカタカナ読みを入れて補正すること。

### 8.7 compact prompt（Local LLM 用）

Local LLM 向けには、OpenAI 向けのフルプロンプトの代わりに compact prompt を使用する。

| 項目 | フルプロンプト（OpenAI） | compact（Local LLM） |
|------|----------------------|---------------------|
| JSON スキーマ | フル（全フィールド） | 最小（`spoken_text` のみ） |
| 制約説明 | 詳細 | 口調制約のみ |
| prosody / reading_overrides / emphasis | 要求する | 要求しない |
| schema 準拠率の確保手段 | Structured Outputs | フィールド削減 |
| token 数 | 多 | 通常の 1/2 以下 |

共通方針:

* 日本語で返す
* 過剰な装飾を避ける
* キャラクターらしさを保つ
* 英字語が `spoken_text` に残る場合はカタカナ寄りにする

#### system prompt 要件

* キャラクターの口調・一人称・語尾の制約を含める
* JSON 返答形式を指定する（`spoken_text` のみ）
* 1〜2 文に収めるよう指示する
* 英字語は `spoken_text` をカタカナ寄りにする
* `Q:` / `A:` 形式の例示を含める

#### user prompt 要件

* 入力テキストとテーマ（ラベル: `ユーザー指示:` / `テーマ:`）
* 直前の発話（Auto Dialogue 時は最近 N ターン）
* 口調制約を守り、1〜2 文で JSON を返す旨の指示

#### Auto Dialogue での扱い

Auto Dialogue でも compact prompt を使用する。

* 発話順（キャラクター名）
* 直前の発話一覧（最近 N ターン）
* 次の発話者を明示し、そのキャラクターの口調で返すよう指示する
* 直前の発話の言い換えを避け、新しい視点・補足・質問を加えるよう誘導する

---

## 9. 正規化レスポンス仕様

### 9.1 返却形式

```json
{
  "spoken_text": "おはよう。今日はいい感じっぽいね。",
  "persona": {
    "character": "kasukabe_tsumugi",
    "style": "intuitive_light"
  },
  "prosody": {
    "speed_scale": 1.08,
    "pitch_scale": 0.06,
    "intonation_scale": 1.12,
    "volume_scale": 1.0,
    "pre_phoneme_length": 0.08,
    "post_phoneme_length": 0.10,
    "interrogative": false
  },
  "delivery_notes": [
    "軽く入る",
    "語尾は重くしない"
  ],
  "reading_overrides": [
    {
      "surface": "OpenAI",
      "reading": "オープンエーアイ"
    }
  ],
  "emphasis": [
    {
      "surface": "いい感じ",
      "strength": 0.10
    }
  ]
}
```

### 9.2 フィールド仕様

#### spoken_text

* 必須
* 1〜120 文字

#### persona.character

* 必須
* `zundamon`
* `shikoku_metan`
* `kasukabe_tsumugi`

#### persona.style

* 必須
* `friendly_bright`
* `gentle_explainer`
* `slightly_excited`
* `apologetic_soft`
* `logical_calm`
* `intuitive_light`

#### prosody.speed_scale

* 必須
* 0.70〜1.40

#### prosody.pitch_scale

* 必須
* -0.15〜0.25

#### prosody.intonation_scale

* 必須
* 0.50〜1.80

#### prosody.volume_scale

* 必須
* 0.50〜1.50

#### prosody.pre_phoneme_length

* 必須
* 0.00〜0.30

#### prosody.post_phoneme_length

* 必須
* 0.00〜0.40

#### prosody.interrogative

* 必須
* boolean

#### delivery_notes

* 任意
* 最大 5 件

#### reading_overrides

* 任意
* 最大 8 件

#### emphasis

* 任意
* 最大 8 件

---

## 10. キャラクター別 prosody デフォルト

LLM の出力が不足した場合や補正が必要な場合に備え、キャラクター別の初期傾向を持つ。

### 10.1 四国めたん

* speed_scale: 1.05〜1.15（既定値 1.10）
* pitch_scale: 0.00〜0.08
* intonation_scale: 0.90〜1.10

### 10.2 ずんだもん

* speed_scale: 1.10〜1.20（既定値 1.15）
* pitch_scale: 0.05〜0.12
* intonation_scale: 1.10〜1.30

### 10.3 春日部つむぎ

* speed_scale: 1.05〜1.15（既定値 1.10）
* pitch_scale: 0.03〜0.10
* intonation_scale: 1.00〜1.20

これらは固定値ではなく、補助的な初期傾向として扱う。

---

## 11. VOICEVOX Engine 要件

### 11.1 役割

VOICEVOX Engine は HTTP API を用いた音声合成 backend とする。

### 11.2 入力

* `spoken_text`
* `style_id`
* global prosody
* `reading_overrides`
* `emphasis`

### 11.3 処理

1. `spoken_text` から `audio_query` を生成する
2. 以下を上書きする
   * `speedScale`
   * `pitchScale`
   * `intonationScale`
   * `volumeScale`
   * `prePhonemeLength`
   * `postPhonemeLength`
3. 読み補正を適用する
4. 強調対象を `accent_phrases` に反映する
5. `synthesis` を実行する
6. WAV を出力する
7. `audio_query` から lab / viseme を生成する

### 11.4 出力

* WAV
* `engine_query.json`
* `output.lab`
* `viseme_timeline.json`

---

## 12. VOICEVOX Core 要件

### 12.1 役割

VOICEVOX Core は Python ライブラリ方式の音声合成 backend とする。

### 12.2 入力

* `spoken_text`
* `style_id`
* global prosody
* `reading_overrides`
* `emphasis`

### 12.3 処理

1. 起動時に Synthesizer を初期化する
2. VVM をロードする
3. `create_audio_query(text, style_id)` で query を作成する
4. 以下を上書きする
   * `speed_scale`
   * `pitch_scale`
   * `intonation_scale`
   * `volume_scale`
   * `pre_phoneme_length`
   * `post_phoneme_length`
5. 読み補正を適用する
6. 強調対象を `accent_phrases[].moras[]` に反映する
7. `synthesis(audio_query, style_id)` を実行する
8. WAV を出力する
9. `AudioQuery` から lab / viseme を生成する

### 12.4 出力

* WAV
* `core_query.json`
* `output.lab`
* `viseme_timeline.json`

---

## 13. キャラクター別 style_id 設定

キャラクターごとに Engine / Core の style_id を設定できること。

設定例:

```yaml
tts:
  characters:
    shikoku_metan:
      engine_style_id: 2
      core_style_id: 2
    zundamon:
      engine_style_id: 3
      core_style_id: 3
    kasukabe_tsumugi:
      engine_style_id: 8
      core_style_id: 8
```

style_id は固定値として埋め込まず、設定ファイルから変更可能とする。

UI では、選択中キャラクターで有効な style のみを `Voice Style` 候補として表示すること。
無効な `style_id_override` が指定された場合は、対象キャラクターの既定 style にフォールバックすること。

Auto Dialogue では手動の `style_id_override` を全話者へ使い回さず、各話者の既定 style を自動使用すること。

---

## 14. Prosody Adapter 要件

### 14.1 役割

Prosody Adapter は、LLM の正規化済み JSON を Engine / Core それぞれの `AudioQuery` へ変換する。

### 14.2 必須反映項目

* spoken_text
* speed_scale
* pitch_scale
* intonation_scale
* volume_scale
* pre_phoneme_length
* post_phoneme_length

### 14.3 条件付き反映項目

* interrogative
* reading_overrides
* emphasis

### 14.4 読み補正方針

* 固有名詞
* 英単語
* 略語

を主な補正対象とする。

一致優先順位は以下とする。

1. 完全一致
2. 長い語から部分一致
3. 失敗時は warning を残してデフォルト読み

### 14.5 強調反映方針

初期版では簡易反映とする。

* 該当語を含むアクセント句を探索
* 句内モーラの pitch を微増
* 必要であれば当該句の speed をわずかに下げる
* 対象が見つからない場合は無視する

### 14.6 M2 / M3 prosody 安定化

M2 / M3 は LLM 生成の prosody をそのまま適用せず、キャラクター既定値へ寄せてから適用する。

* `pitch_scale` と `intonation_scale` は極端な高音化を避けるため、既定値近傍の安全域へ clamp する
* M2 は `reading_overrides` と `emphasis` を無効化しつつ、global prosody は安定化後の値を使う
* M3 は `reading_overrides` と `emphasis` を維持しつつ、global prosody のみ安定化する

---

## 15. lab 生成要件

### 15.1 方針

lab はアプリ側で生成する。

### 15.2 元データ

Engine / Core から得た `AudioQuery` 相当のモーラ情報をもとに、時刻付き音素列へ変換する。

### 15.3 最小単位

* 子音
* 母音
* 撥音 `N`
* 無音 / ポーズ

### 15.4 時刻基準

* 先頭時刻は 0
* 保存形式は 100ns 単位の整数でよい
* 内部処理は ms でもよい

### 15.5 例

```text
0 1200000 sil
1200000 1800000 k
1800000 2600000 o
2600000 3400000 N
3400000 4200000 pau
```

---

## 16. 口パク要件

### 16.1 口形セット

口形は以下の 6 種とする。

* A
* I
* U
* E
* O
* CLOSE

### 16.2 音素から口形へのマッピング

* `a` -> A
* `i` -> I
* `u` -> U
* `e` -> E
* `o` -> O
* `N` -> CLOSE
* `sil` -> CLOSE
* `pau` -> CLOSE
* `cl` -> CLOSE

その他の子音は、原則として直後の母音口形へ吸収する。
直後に母音が存在しない場合は CLOSE とする。

### 16.3 viseme タイムライン

lab から表示用タイムラインを生成する。

例:

```json
[
  { "start_ms": 120, "end_ms": 260, "mouth": "O" },
  { "start_ms": 260, "end_ms": 340, "mouth": "CLOSE" }
]
```

### 16.4 口パクオフセット

音声再生と口パク表示のずれ補正のため、`lip_sync_offset_ms` を設ける。

定義は以下とする。

* `0`: 補正なし
* 正の値: 口パクを遅らせる
* 負の値: 口パクを早める

計算式:

```text
mouth_display_time = viseme_time + lip_sync_offset_ms
```

この値は viseme 側にのみ適用し、WAV 自体には適用しない。

### 16.5 オフセット設定

* 範囲: -300ms 〜 +300ms
* 刻み: 10ms
* 初期値: 0ms
* UI と設定ファイルの両方から変更可能

---

## 17. 瞬き要件

### 17.1 目形セット

* OPEN
* HALF
* CLOSE

### 17.2 アニメーション順序

```text
OPEN -> HALF -> CLOSE -> HALF -> OPEN
```

### 17.3 発生ルール

* 通常時は 2.5〜5.0 秒のランダム間隔
* たまに二連続瞬きを許可
* 発話中は頻度を少し下げる
* 文末でたまに 1 回入ってもよい

### 17.4 音声との関係

瞬きは音声とは独立制御とする。

---

## 18. アバター画像要件

### 18.1 必須アセット

```text
avatar/
  base.png
  eyes/
    open.png
    half.png
    close.png
  mouths/
    A.png
    I.png
    U.png
    E.png
    O.png
    CLOSE.png
```

### 18.2 base.png の役割

`base.png` は以下を含む固定背景とする。

* 体
* 髪
* 顔土台
* のっぺら顔部分

### 18.3 目画像の役割

目画像は瞬き専用の差分とする。

### 18.4 口画像の役割

口画像は口パク専用の差分とする。

---

## 19. 会話状態管理要件

### 19.1 モード

本システムは以下の 3 モードを持つ。

#### Stateless モード

各入力を独立した試行として扱い、過去ターンを参照しない。
厳密な比較実験やベンチマーク用途に使う。

#### Chat モード

セッション単位で会話履歴を保持し、過去ターンの一部を参照して応答生成を行う。
通常の対話実験ではこちらを標準とする。

#### Auto Dialogue モード

ユーザーが与えたテーマまたは初回発話を起点として、複数キャラクターが自動的に会話を継続する。
比較実験では、キャラ保持率、会話の前進性、LLM 差の観察に使う。

### 19.2 セッション

会話は `session_id` 単位で管理する。
1 セッションは複数ターンから構成される。

各セッションは以下を持つ。

* `session_id`
* `title`
* `conversation_mode`
* `character_set`
* `llm_provider`
* `tts_backend`
* `created_at`
* `updated_at`
* `summary`
* `turns`

### 19.3 ターン

各ターンは以下を持つ。

* `turn_id`
* `speaker`
* `utterance_type`
  * `user`
  * `assistant`
  * `auto_character`
  * `system`
* `user_text`
* `assistant_spoken_text`
* `normalized_response`
* `llm_raw_response`
* `output_wav_path`
* `output_lab_path`
* `viseme_timeline_path`
* `reply_to_turn_id`
* `metrics`
* `timestamp`

### 19.4 LLM に渡す履歴

LLM に渡す履歴は以下に限定する。

* system prompt
* セッション要約
* 直近 N ターンの user / assistant テキスト
* Auto Dialogue 時は直近のキャラクター発話列
* 今回の入力または会話テーマ

### 19.5 LLM に通常渡さない情報

以下は保存対象ではあるが、通常は LLM に渡さない。

* `engine_query.json`
* `core_query.json`
* lab
* viseme
* metrics
* 口パクオフセット
* 内部デバッグログ

### 19.6 履歴圧縮

履歴が長くなった場合は、古いターンを `summary` に圧縮し、直近 N ターンのみを生履歴として保持する。

推奨値:

* 直近 4 往復〜6 往復を生履歴
* それ以前は summary 化

### 19.7 セッション操作

UI から以下を行えること。

* 新規セッション作成
* セッション名変更
* セッション削除
* 履歴リセット
* セッション複製

セッション複製では、ある時点までの文脈を引き継いだまま provider や backend を変えて比較できること。
履歴リセット時は、Windows / OneDrive 上で古い音声ファイルがロック中でも UI 全体が異常終了しないこと。
ロック中ファイルの即時削除に失敗した場合でも、会話履歴は空に戻し、セッションを継続利用可能とすること。
セッション削除（Delete）についても同様に、ロック中ファイルが存在する場合は再試行とアクセス権修正を行い、削除処理が異常終了しないこと。

---

## 20. Auto Dialogue 要件

### 20.1 目的

Auto Dialogue は、複数キャラクターがテーマに沿って自動的に会話を進める実験モードである。

### 20.2 対象キャラクター

Auto Dialogue では以下のキャラクターを使用できる。

* 四国めたん
* ずんだもん
* 春日部つむぎ

### 20.3 発話者決定方式

次発話者の決定方式として以下を持つ。

* 固定順
* ランダム
* 役割固定

### 20.4 役割固定モード

役割固定モードでは、以下のような役割設定を持てること。

* 四国めたん: 解説役
* ずんだもん: 素朴な質問役
* 春日部つむぎ: 直感的なまとめ役

役割定義は設定ファイルで変更可能とする。

### 20.5 停止条件

Auto Dialogue は以下のいずれかで終了する。

* 最大ターン数に達した
* まとめ役が結論を述べた
* 同内容の繰り返しが一定回数発生した
* ユーザーが停止した

推奨初期値:

* 最大ターン数: 9 または 12
* 同内容判定: 類似発話が 2 回連続で出たら停止

### 20.6 初期実装の推奨動作

初期実装では以下を標準とする。

* 3 キャラ固定
* 順番固定
* 最大 9 ターン
* 最後はまとめ役が終了発話する

### 20.7 生成上の制約

各ターンでは以下を満たすよう誘導する。

* 直前発話の単なる言い換えをしない
* 新しい視点、補足、質問、まとめのいずれかを含む
* テーマから大きく逸脱しない
* 過度な冗長化を避ける
* 直前発話と内容が類似している場合（簡易テキスト距離で判定）、再生成を促すフィードバックをプロンプトに追加する

### 20.8 出力

Auto Dialogue では各ターンごとに通常の artifact を保存する。
加えて、セッション全体のまとめを保存する。

### 20.9 ライブ UI 要件

* ライブ進行時は 3 キャラクターを同時にステージへ並べて表示する
* 新しいターンが確定した時点で吹き出しを対象キャラクターへ表示し、同じターンの音声を自動再生する
* 口パクはそのターンの `viseme_timeline_adjusted.json` に合わせて行う
* 瞬きは音声再生と独立した常時ループとする
* 前発話の WAV 再生と次ターン生成をオーバーラップしてよいが、次の音声再生は前 WAV の完了後に開始すること
* 生成済みタイムラインの再生 UI は別途保持し、手動 replay も可能とする

---

## 21. UI 要件

UI は実験のしやすさを優先する。

### 21.1 画面構成

* 左ペイン: セッション一覧
* 中央ペイン: Chat 形式の会話履歴
* 右ペイン: 現在ターンの詳細情報

Stage のレイアウトは上部に時系列タイムライン、下部に大きめのアバターを配置する。
各アバターは下端寄せで表示し、最新の吹き出しをアバター直上へ保持する。
Stage はアバター表示を優先し、Stage 内の縦ログ一覧を必須にしない。時系列ログと個別 WAV 再生は Conversation ペインで担保してよい。

### 21.2 入力

* テキスト入力欄
* テーマ入力欄
* 実験プリセット選択
* 送信ボタン
* Auto Dialogue 開始ボタン
* 停止ボタン

### 21.3 条件選択

* character
  * 四国めたん
  * ずんだもん
  * 春日部つむぎ
* conversation mode
  * Chat
  * Stateless
  * Auto Dialogue
* LLM provider
  * OpenAI
  * Local
* TTS backend
  * Engine
  * Core
* 制御モード
  * M1 / M2 / M3
* Voice Style
  * 選択中キャラクターで有効な style_id のみ候補表示
  * Auto Dialogue 時は手動指定を無効化し、各キャラクター既定値を利用
* アバター表示 ON/OFF
* 口パク ON/OFF
* 瞬き ON/OFF
* `lip_sync_offset_ms`
* Auto Dialogue 発話者決定方式
* 最大ターン数

### 21.4 出力表示

* spoken_text
* speaker
* LLM 生レスポンス
* 正規化済み JSON
* WAV 再生
* 立ち絵表示
* lab 内容プレビュー
* viseme タイムラインプレビュー
* 実行時間
* 保存先
* 複数アバターを並べた会話ステージ表示
* 吹き出し付きの最新発話表示
* 生成済みタイムラインの逐次再生
* Auto Dialogue ライブ進行時のターンごとの更新表示
* 各発話の生成情報（LLM / Mode (M1/M2/M3) / TTS / Model / Style）
* Timeline Replay の開始位置（`Replay Start`）を明示選択できる

### 21.5 比較実行

同一入力に対して以下を一括実行できること。

* 4 条件比較
* 同一キャラクターの比較
* 同一セッション分岐比較
* 同一テーマでの Auto Dialogue 比較

### 21.6 会話ログ UI

* 会話履歴は上方向が過去、下方向が最新の時系列を維持する
* 履歴はキャラクターごとに列を分け、発話したキャラクターの列にのみ吹き出しを表示する
* 3 人会話では 3 列タイムライン表示を標準とする
* 各行には少なくとも turn id または時刻を表示し、時系列が追えること

---

## 22. 保存仕様

### 22.1 セッション保存構成

```text
sessions/
  session_001/
    session.json
    summary.json
    turns/
      0001/
        request.json
        llm_raw.json
        normalized_response.json
        engine_query.json
        core_query.json
        output.wav
        output.lab
        viseme_timeline.json
        viseme_timeline_adjusted.json
        avatar_config.json
        metrics.json
        summary.md
      0002/
      0003/
```

### 22.2 最低保存項目

* 入力テキスト
* テーマ
* character
* speaker
* conversation mode
* control mode (M1/M2/M3)
* provider 設定
* model 名
* backend 種類
* style_id
* 正規化 JSON
* LLM 生レスポンス
* query 情報
* WAV
* lab
* viseme
* オフセット値
* 実行時間
* エラー情報

### 22.3 Auto Dialogue 追加保存項目

* 発話順
* 停止理由
* 最終まとめ
* 各ターンの役割情報

---

## 23. メトリクス

以下を最低限保存する。

* `llm_latency_ms`
* `tts_latency_ms`
* `total_latency_ms`
* `json_validation_pass`
* `retry_count`
* `spoken_text_length`
* `reading_override_count`
* `emphasis_count`
* `wav_duration_ms`
* `lip_sync_offset_ms`
* `avatar_enabled`
* `lip_sync_enabled`
* `blink_enabled`
* `session_id`
* `turn_id`
* `speaker`
* `conversation_mode`

任意で保存してよいもの:

* `cpu_percent`
* `memory_mb`
* `render_latency_ms`

---

## 24. エラー処理

### 24.1 LLM 応答失敗

* JSON パース失敗時は 1 回再試行
* 再試行後も失敗なら raw を保存して停止

### 24.2 Schema 不一致

* バリデーションエラーを保存
* 補正可能なら補正
* 補正不可なら再試行

### 24.3 Engine 接続失敗

* 明示メッセージを表示
* URL と疎通確認結果を保存

### 24.4 Core 初期化失敗

以下を区別して表示する。

* ONNX Runtime 不足
* 辞書不足
* VVM 不足
* モデルロード失敗

### 24.5 読み補正失敗

* warning 扱い
* 合成は継続

### 24.6 emphasis 適用失敗

* warning 扱い
* global prosody のみで継続

### 24.7 viseme 生成失敗

* lab を保存可能なら保存
* 口パクなしで音声再生継続

### 24.8 Local Provider の JSON 破綻

* 生レスポンス保存
* 再試行
* それでも失敗なら UI に `schema 未準拠` と表示

### 24.9 Auto Dialogue の会話ループ

* 類似発話の繰り返しを検出したら自動停止
* 停止理由を保存する

---

## 25. 設定ファイル

### 25.1 `.env`

```env
OPENAI_API_KEY=
OPENAI_MODEL=gpt-5.4-mini
LOCAL_LLM_BASE_URL=
LOCAL_LLM_MODEL=
VOICEVOX_ENGINE_URL=http://127.0.0.1:50021
VOICEVOX_CORE_VVM_PATH=
VOICEVOX_CORE_ONNXRUNTIME_DIR=
VOICEVOX_OPENJTALK_DICT_DIR=
APP_OUTPUT_DIR=./sessions
```

`OPENAI_API_KEY` は `.env` に直接書かなくてもよく、OS 環境変数を優先し、未設定時のみ `.env` を参照すること。

### 25.2 `config/app.yaml`

```yaml
llm:
  provider_default: openai
  max_retries: 1
  timeout_sec: 180

conversation:
  mode_default: chat
  recent_turns_for_context: 4
  summary_update_every_n_turns: 5

auto_dialogue:
  speaker_order: [shikoku_metan, zundamon, kasukabe_tsumugi]
  speaker_selection_mode: fixed_order
  max_turns: 9
  repeated_similarity_stop_count: 2
  roles:
    shikoku_metan: explainer
    zundamon: naive_questioner
    kasukabe_tsumugi: intuitive_summarizer

tts:
  backend_default: engine
  characters:
    shikoku_metan:
      engine_style_id: 2
      core_style_id: 2
    zundamon:
      engine_style_id: 3
      core_style_id: 3
    kasukabe_tsumugi:
      engine_style_id: 8
      core_style_id: 8

avatar:
  enabled: true
  lip_sync_enabled: true
  blink_enabled: true
  lip_sync_offset_ms: 0
  blink_interval_min_ms: 2500
  blink_interval_max_ms: 5000

avatar_layout:
  characters:
    shikoku_metan:
      left_eye: { left: 220, top: 235, width: 60, height: 30 }
      right_eye: { left: 360, top: 235, width: 60, height: 30 }
      mouth: { left: 245, top: 330, width: 150, height: 100 }
    zundamon:
      left_eye: { left: 220, top: 235, width: 60, height: 30 }
      right_eye: { left: 360, top: 235, width: 60, height: 30 }
      mouth: { left: 245, top: 330, width: 150, height: 100 }
    kasukabe_tsumugi:
      left_eye: { left: 220, top: 235, width: 60, height: 30 }
      right_eye: { left: 360, top: 235, width: 60, height: 30 }
      mouth: { left: 245, top: 330, width: 150, height: 100 }

experiment:
  compare_four_conditions: true
  save_all_artifacts: true
```

`llm.timeout_sec` の既定値は `180` としている。ローカル LLM / OVMS は OpenAI より応答が遅い傾向があるためデフォルトを引き上げた。

`avatar_layout.characters.<character>` では、目と口の位置・サイズをキャラクターごとに調整できること。
設定変更時は対応するアバター素材を再生成し、次回表示に反映すること。

---

## 26. テストケース

最低 20 ケースを固定サンプルとして持つ。

### 26.1 カテゴリ

* 挨拶
* 説明
* 質問応答
* 驚き
* 謝罪
* 依頼
* 肯定
* 否定
* 英単語混じり
* 専門用語混じり
* 継続会話
* 自動会話

### 26.2 例

* おはよう
* この機能は何？
* 今日は忙しい？
* えっ、本当？
* ごめん、ちょっと待って
* OVMS って何？
* OpenAI API を使うとどう変わる？
* 今までの話をまとめて
* このテーマで 3 人で話して

### 26.3 キャラクター比較

各ケースは最低でも以下の 3 キャラクターで比較可能であること。

* 四国めたん
* ずんだもん
* 春日部つむぎ

### 26.4 会話継続比較

最低 5 ターン程度の継続会話ケースを持つこと。

目的:

* キャラ保持率確認
* 会話要約の妥当性確認
* provider 切替時の文脈保持確認

### 26.5 Auto Dialogue 比較

最低 3 テーマ以上で Auto Dialogue を確認すること。

例:

* OpenAI とローカル LLM の違い
* VOICEVOX Engine と Core の違い
* lab 口パクの利点

---

## 27. 受け入れ条件

### 27.1 必須

* Windows 11 上で起動できる
* テキスト入力のみで実験できる
* OpenAI / Local の両方を切り替えられる
* Engine / Core の両方を切り替えられる
* M1 / M2 / M3 を切り替えられる
* WAV を再生できる
* 口パクを表示できる
* 瞬きを表示できる
* `lip_sync_offset_ms` を UI から調整できる
* Chat モードで会話履歴を保持できる
* Stateless モードで単発試行できる
* Auto Dialogue モードでキャラ同士の会話を継続できる
* 実行結果を保存できる

### 27.2 品質目安

* OpenAI provider: 20 ケース中 18 ケース以上で schema 準拠
* Local provider: 20 ケース中 12 ケース以上で schema 準拠
* Engine: 20 ケース中 15 ケース以上で WAV 生成成功
* Core: 20 ケース中 15 ケース以上で WAV 生成成功
* 口パク: 20 ケース中 15 ケース以上で viseme 生成成功
* 瞬き: 全ケースで独立動作
* Chat モード: 5 ターン継続会話で履歴破綻なく応答できる
* Auto Dialogue: 9 ターン会話で無限ループなく終了できる

---

## 28. 非機能要件

* 設定とログの再現性を重視する
* 主要な中間生成物を必ず保存する
* backend 差分は adapter / backend 層に閉じ込める
* UI は見栄えより比較実験のしやすさを優先する
* Python の型ヒントを使う
* 例外を握りつぶさない
* ファイル保存は UTF-8 を原則とする
* 音声保存形式は WAV とする
* 会話ログと技術ログを分離する
* 同一セッションの再現実験がしやすいこと

---

## 29. 将来拡張

本仕様の範囲外だが、将来拡張候補として以下を想定する。

* STT 追加
* `.lab` 直接出力対応の調査
* 母音 5 種 + CLOSE から viseme 細分化への拡張
* 表情差分追加
* 句単位 pause 制御
* より高度なアクセント修正
* Live2D 版の別実装
* セッション要約の自動再生成改善
* provider ごとの会話分岐比較 UI 強化
* Auto Dialogue での役割動的変更
* MCP 化しやすいモジュール分割

---

## 30. ライセンス・クレジット・運用メモ

本システムのコードは MIT License で提供する（詳細は `LICENSE` ファイルを参照）。

### 立ち絵アセット

キャラクター立ち絵素材は **akihiyo** 様の公開素材を使用している。
素材を利用・再配布する場合は、akihiyo 様の利用規約および各キャラクターの利用規約を確認し、著作者名を明記すること。
立ち絵素材は `assets/avatar/<character>/` 配下に同梱する。

### VOICEVOX キャラクター音声モデル

音声モデル（VVM ファイル）は MIT License の対象外であり、各キャラクターの利用規約が適用される。
商用利用・配布・公開を行う場合は、各キャラクターの規約で許可範囲を確認すること。

### VOICEVOX Engine / Core

VOICEVOX Engine および VOICEVOX Core は MIT License（Copyright © Hiroshiba Kazuyuki）。

音声キャラクターやソフトウェアの利用条件は、将来配布や公開を行う段階で別途確認する。
現段階では実験用途の内部検証用仕様として扱う。

---

## 32. ユーザー辞書機能

### 32.1 目的

VOICEVOX の「読み方＆アクセント辞書」に相当する機能をアプリ内で管理し、Engine / Core の両バックエンドに共通で適用する。

### 32.2 辞書エントリ仕様

| フィールド | 型 | 必須 | 説明 |
|---|---|---|---|
| `surface` | string | 必須 | 表層形（変換対象の文字列） |
| `reading` | string | 必須 | 読み（カタカナ） |
| `word_type` | string | 任意 | 品詞（既定: `PROPER_NOUN`） |
| `accent_type` | int | 任意 | アクセント型（既定: `0` = 平板型） |
| `priority` | int 0〜10 | 任意 | 優先度（既定: `10`） |
| `engine_uuid` | string | 自動 | Engine 登録後に付与される UUID |

`word_type` の選択肢: `PROPER_NOUN` / `COMMON_NOUN` / `VERB` / `ADJECTIVE` / `SUFFIX`

### 32.3 保存先

`config/user_dict.json`

### 32.4 Engine バックエンドへの反映

* VOICEVOX Engine の `/user_dict_word` REST API を使って登録・更新・削除を行う
* 辞書が変更された後の初回合成時に自動同期する
* Engine 再起動後は次回の合成時に再同期する
* 登録後に Engine が返す UUID を `engine_uuid` フィールドに保存する

### 32.5 Core バックエンドへの反映

* 合成ごとに `voicevox_core.UserDict` を生成し `Synthesizer.load_user_dict()` で適用する

### 32.6 UI 仕様

* Conditions セクション直下の `st.expander("ユーザー辞書")` に配置する
* 単語追加フォーム（表層形・読み・品詞・アクセント型・優先度）を持つ
* 登録済み一覧を表示し、各エントリを削除できる
* CSV インポート（列: `surface,reading,word_type,accent_type,priority`）
* CSV エクスポート
* `Engine に同期` ボタンで手動強制同期も可能とする

---

