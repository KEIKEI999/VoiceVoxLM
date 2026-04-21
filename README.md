# VoiceVoxLM

`spec.md` に沿って構築した、LLM・VOICEVOX・口パク比較実験用の Python / Streamlit アプリです。

## 概要

以下の記事で概要説明をしています。

https://www.simulationroom999.com/blog/voicevox-lipsync-openai-local-llm-engine-core-comparison/

## できること

* OpenAI / Local LLM 切り替え
* VOICEVOX Engine / Core 切り替え
* M1 / M2 / M3 制御モード
* Chat / Stateless / Auto Dialogue
* Auto Dialogue のライブ進行表示
* WAV / lab / viseme / metrics 保存
* 4 条件比較実行
* `config/app.yaml` でキャラごとの目・口位置を調整可能
* 外部 API や TTS backend が未接続でも、オフラインフォールバックで動作継続

## 通常利用時の起動手順

普段使いでは、次の順番で起動すれば動きます。

1. conda 環境を有効化する

```powershell
conda activate voicevoxlm
```

2. Local LLM を使う場合は OVMS を起動する

```powershell
& .\tools\ovms\package\ovms\setupvars.ps1

& .\tools\ovms\package\ovms\ovms.exe `
  --rest_port 8010 `
  --source_model OpenVINO/Qwen3-8B-int4-ov `
  --model_repository_path C:\ovms_models `
  --tool_parser hermes3 `
  --reasoning_parser qwen3 `
  --target_device GPU `
  --cache_size 2 `
  --task text_generation
```

3. VOICEVOX Engine を使う場合は別ターミナルで起動する

```powershell
& .\tools\voicevox_engine\run.exe --host 127.0.0.1 --port 50021
```

4. アプリを起動する

```powershell
python -m streamlit run app.py
```

5. ブラウザで確認する

* Chat なら `Conversation Mode = chat`
* 複数人会話なら `Conversation Mode = auto_dialogue`
* 単発会話では `Voice Style` は選択中キャラクターで有効な style のみ候補に出ます
* Auto Dialogue では、四国めたん・ずんだもん・春日部つむぎの既定スタイルを話者ごとに自動使用
* `Start Auto Dialogue` を押すと、UI 上で 1 ターンずつ会話が進む
* 右側 `Timeline Replay` で、生成済みの会話タイムラインを順番再生可能
* `Reset` は会話履歴を空に戻します。Windows / OneDrive 上で古い音声ファイルがロック中でも、セッションは継続利用できるようにしてあります

### アバターの目・口位置を調整する

アバターの目と口の位置は `config/app.yaml` の `avatar_layout.characters.<character>` で調整できます。

```yaml
avatar_layout:
  characters:
    shikoku_metan:
      left_eye: { left: 220, top: 235, width: 60, height: 30 }
      right_eye: { left: 360, top: 235, width: 60, height: 30 }
      mouth: { left: 245, top: 330, width: 150, height: 100 }
```

調整項目:

* `left`, `top`: 左上座標
* `width`, `height`: パーツの描画サイズ

値を変更してアプリを再読み込みすると、`assets/avatar/<character>/layout.json` が更新され、目・口画像も再生成されます。

## 前提

* OS: Windows 11 x64
* Python: Anaconda 系を使用
* 推奨: `base` 直使用ではなく専用 conda env を作成
* Git が使えること

## 公式ダウンロード元

* VOICEVOX Engine Releases
  * https://github.com/VOICEVOX/voicevox_engine/releases
* VOICEVOX Engine リポジトリ
  * https://github.com/VOICEVOX/voicevox_engine
* VOICEVOX Core Releases
  * https://github.com/VOICEVOX/voicevox_core/releases
* VOICEVOX エディタ
  * https://github.com/VOICEVOX/voicevox
* OpenVINO Model Server baremetal docs
  * https://docs.openvino.ai/2026/model-server/ovms_docs_deploying_server_baremetal.html
* OpenVINO Model Server Releases
  * https://github.com/openvinotoolkit/model_server/releases
* OpenVINO/Qwen3-8B-int4-ov model card
  * https://huggingface.co/OpenVINO/Qwen3-8B-int4-ov
* Qwen/Qwen3-8B original model card
  * https://huggingface.co/Qwen/Qwen3-8B

補足:

* VOICEVOX Engine の公式 release ページには Windows の CPU 版パッケージがあります。
* VOICEVOX Core の公式 release ページには Windows x64 用の downloader と Python wheel があります。
* 公式の VOICEVOX エディタ README では、Windows の既定インストール先の engine 実行ファイル例として `C:/Users/(ユーザー名)/AppData/Local/Programs/VOICEVOX/vv-engine/run.exe` が案内されています。

## 推奨ディレクトリ構成

本リポジトリ配下に Engine / Core を置く場合は、次のような構成を推奨します。

```text
VoiceVoxLM/
  app.py
  config/
  src/
  tests/
  tools/
    downloads/
      voicevox_core/
        download-windows-x64.exe
        voicevox_core-<version>-cp310-abi3-win_amd64.whl
      voicevox_engine/
        <engine release archive>
    voicevox_engine/
      <engine extracted files>
    voicevox_core/
      c_api/
      onnxruntime/
      additional_libraries/
      models/
      dict/
    ovms/
      package/
        ovms/
          ovms.exe
          setupvars.ps1
```

## Step 1. conda 環境を作成

推奨は Python 3.12 系です。
このプロジェクトのテストとビルドは Python 3.12 で確認しています。

```powershell
conda create -n voicevoxlm python=3.12 -y
conda activate voicevoxlm
```

`base` を使う場合は読み替えてくださいが、依存衝突を避けるため専用 env を推奨します。

## Step 2. Python 依存関係を入れる

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
```

`requirements.txt` には通常起動と検証で使う依存をまとめています。  
`voicevox_core` wheel は別配布なので、この手順とは別に Step 6 で入れてください。

## Step 3. `.env` を作る

```powershell
Copy-Item .env.example .env -Force
```

最低限、次の値を確認してください。

```env
OPENAI_API_KEY=
OPENAI_MODEL=gpt-5.4-mini
LOCAL_LLM_BASE_URL=http://127.0.0.1:8010/v3
LOCAL_LLM_MODEL=OpenVINO/Qwen3-8B-int4-ov
VOICEVOX_ENGINE_URL=http://127.0.0.1:50021
VOICEVOX_CORE_VVM_PATH=./tools/voicevox_core/models/vvms/0.vvm
VOICEVOX_CORE_ONNXRUNTIME_DIR=
VOICEVOX_OPENJTALK_DICT_DIR=
APP_OUTPUT_DIR=./sessions
```

補足:

* `OPENAI_MODEL` の既定値は `gpt-5.4-mini` です。
* `OPENAI_API_KEY` は `.env` に直接書かなくても動きます。実行時は OS の環境変数 `OPENAI_API_KEY` を優先し、未設定のときだけ `.env` を参照します。
* キャラクター口調は LLM プロンプトで制約しています。ずんだもんは一人称 `ずんだもん`・語尾 `なのだ` 基調、春日部つむぎは一人称 `あーし`、四国めたんはですます調に寄せすぎない方針です。

## Step 4. アプリだけ先に起動して確認する

外部 backend 未接続でもフォールバックで動くため、まずはこの段階で UI が上がることを確認できます。

```powershell
python -m streamlit run app.py
```

## Step 5. VOICEVOX Engine を用意する

### 5-1. ダウンロード元

公式 release ページ:

* https://github.com/VOICEVOX/voicevox_engine/releases

ダウンロード対象:

* Windows x64 の場合は `Windows（CPU版）` を選ぶ

### 5-2. このリポジトリ配下へ置く

ダウンロードしたアーカイブを次へ展開します。

```text
tools/voicevox_engine/
```

### 5-3. Engine を起動する

このアプリは Engine の HTTP API に接続するため、Engine 側を別プロセスで起動しておく必要があります。

起動方法は次のどちらかです。

1. 公式 VOICEVOX エディタを使う
2. Engine release を展開して、その中の実行ファイルで起動する

公式 source では、製品版 VOICEVOX に含まれる engine の例として `vv-engine/run.exe` が案内されています。
既定インストール先の例:

```text
C:/Users/<username>/AppData/Local/Programs/VOICEVOX/vv-engine/run.exe
```

Engine release を repo 配下へ展開した場合も、展開先の engine 実行ファイルを起動してください。

起動後、`.env` の `VOICEVOX_ENGINE_URL` を実際の待受 URL に合わせます。
既定は次です。

```env
VOICEVOX_ENGINE_URL=http://127.0.0.1:50021
```

## Step 6. VOICEVOX Core を用意する

### 6-1. ダウンロード元

公式 release ページ:

* https://github.com/VOICEVOX/voicevox_core/releases

release ページには少なくとも次があります。

* Windows x64 downloader: `download-windows-x64.exe`
* Windows x64 Python wheel: `voicevox_core-<version>-cp310-abi3-win_amd64.whl`

### 6-2. downloader と wheel を保存する

次に置きます。

```text
tools/downloads/voicevox_core/
```

### 6-3. wheel をインストールする

```powershell
$wheel = Get-ChildItem .\tools\downloads\voicevox_core\voicevox_core-*-win_amd64.whl |
  Sort-Object LastWriteTime -Descending |
  Select-Object -First 1

python -m pip install $wheel.FullName
```

### 6-4. official downloader で Core 本体と辞書を取る

このプロジェクトで確認した `download-windows-x64.exe --help` では、次が確認できました。

* `--output <DIRECTORY>`
* `--devices <cpu|cuda|directml>`
* `--models-pattern <GLOB>`
* 既定の出力先は `.\voicevox_core`
* 展開先は `c_api/`, `onnxruntime/`, `additional_libraries/`, `models/`, `dict/`

CPU 版を repo 配下へ取る例:

```powershell
& .\tools\downloads\voicevox_core\download-windows-x64.exe `
  --output .\tools\voicevox_core `
  --devices cpu `
  --models-pattern '[0-9]*.vvm'
```

補足:

* 上の `--models-pattern '[0-9]*.vvm'` は、公式 help の「トーク用 VVM に絞る」例に合わせています。
* GitHub の rate limit を避けたい場合は `GH_TOKEN` または `GITHUB_TOKEN` を設定してください。

### 6-5. `.env` を設定する

ダウンロード後、少なくとも次を設定します。

```env
VOICEVOX_CORE_ONNXRUNTIME_DIR=./tools/voicevox_core/onnxruntime/lib
VOICEVOX_OPENJTALK_DICT_DIR=./tools/voicevox_core/dict/open_jtalk_dic_utf_8-1.11
VOICEVOX_CORE_VVM_PATH=./tools/voicevox_core/models/vvms/0.vvm
```

注意:

* `VOICEVOX_CORE_VVM_PATH` は共通の既定 VVM として使われます。
* 複数キャラクターで VVM を分けたい場合は、`config/app.yaml` の `tts.characters.<character>.core_vvm_path` を設定してください。
* Core backend は、指定された VVM に対象 `style_id` が無い場合、同じ `vvms/` 配下から一致する `style_id` を持つ別 VVM を自動選択します。

`config/app.yaml` の例:

```yaml
tts:
  characters:
    shikoku_metan:
      engine_style_id: 2
      core_style_id: 2
      core_vvm_path: ./tools/voicevox_core/models/vvms/0.vvm
    zundamon:
      engine_style_id: 3
      core_style_id: 3
      core_vvm_path: ./tools/voicevox_core/models/vvms/0.vvm
    kasukabe_tsumugi:
      engine_style_id: 8
      core_style_id: 8
      core_vvm_path: ./tools/voicevox_core/models/vvms/0.vvm
```

必要なら環境変数でも上書きできます。

```env
VOICEVOX_CORE_VVM_PATH_SHIKOKU_METAN=./tools/voicevox_core/models/vvms/0.vvm
VOICEVOX_CORE_VVM_PATH_ZUNDAMON=./tools/voicevox_core/models/vvms/0.vvm
VOICEVOX_CORE_VVM_PATH_KASUKABE_TSUMUGI=./tools/voicevox_core/models/vvms/0.vvm
```

## Step 7. OVMS と Qwen3-8B-int4-ov を用意する

この README では、Local LLM は次の前提でセットアップします。

* OVMS はこのリポジトリ配下 `tools/ovms/package/ovms/` に配置する
* モデルは `C:\ovms_models\OpenVINO\Qwen3-8B-int4-ov` に配置済みである前提
* モデル名は `OpenVINO/Qwen3-8B-int4-ov`
* OVMS の待受は `http://127.0.0.1:8010/v3`

### 7-1. OVMS の取得元

取得元:

* OpenVINO Model Server Releases
  * https://github.com/openvinotoolkit/model_server/releases
* baremetal 配置手順
  * https://docs.openvino.ai/2026/model-server/ovms_docs_deploying_server_baremetal.html

Windows では、release の binary package を取得して使います。

### 7-2. OVMS をこのリポジトリ配下へ置く

公式の Windows 用 binary package を取得し、次のように展開します。

```text
tools/ovms/package/ovms/
```

必要なファイルの例:

* `tools/ovms/package/ovms/ovms.exe`
* `tools/ovms/package/ovms/setupvars.ps1`

### 7-3. Qwen3-8B-int4-ov の取得元

取得元:

* OpenVINO/Qwen3-8B-int4-ov model card
  * https://huggingface.co/OpenVINO/Qwen3-8B-int4-ov
* 元モデル Qwen/Qwen3-8B
  * https://huggingface.co/Qwen/Qwen3-8B

### 7-4. Qwen3-8B-int4-ov をセットアップする

この README では、最終配置先を次に揃えます。

```text
C:\ovms_models\OpenVINO\Qwen3-8B-int4-ov
```

まだ配置していない場合は、Anaconda env で次を実行します。

```powershell
conda activate voicevoxlm
python -m pip install huggingface_hub
```

```powershell
@'
import huggingface_hub as hf_hub

hf_hub.snapshot_download(
    repo_id="OpenVINO/Qwen3-8B-int4-ov",
    local_dir=r"C:\ovms_models\OpenVINO\Qwen3-8B-int4-ov",
)
'@ | python -
```

この取得方法は、モデルカードにある `snapshot_download` の手順に合わせています。

### 7-5. Qwen3-8B-int4-ov の配置前提

この手順では、モデル本体は次の場所にある前提です。

```text
C:\ovms_models\OpenVINO\Qwen3-8B-int4-ov
```

### 7-6. OVMS を起動する

PowerShell で repo ルートに移動し、次を実行します。

```powershell
& .\tools\ovms\package\ovms\setupvars.ps1

& .\tools\ovms\package\ovms\ovms.exe `
  --rest_port 8010 `
  --source_model OpenVINO/Qwen3-8B-int4-ov `
  --model_repository_path C:\ovms_models `
  --tool_parser hermes3 `
  --reasoning_parser qwen3 `
  --target_device GPU `
  --cache_size 2 `
  --task text_generation
```

補足:

* 上の起動方法で、OVMS は `C:\ovms_models\OpenVINO\Qwen3-8B-int4-ov` を使って配信します。
* 初回ロードには少し時間がかかります。今回の実確認では、モデルが `AVAILABLE` になるまでおおむね 50 秒前後かかりました。
* `GPU` で問題が出る場合は、`--target_device CPU` か `--target_device NPU` に変更してください。

### 7-7. `.env` を Local LLM 用に設定する

```env
LOCAL_LLM_BASE_URL=http://127.0.0.1:8010/v3
LOCAL_LLM_MODEL=OpenVINO/Qwen3-8B-int4-ov
```

補足:

* このアプリは `LOCAL_LLM_BASE_URL` に `/v1` を補って `chat/completions` を呼びます。
* OVMS は `v3` と `v3/v1` の両方の OpenAI 互換 path を受けられる前提で確認しています。

### 7-8. Local LLM の疎通確認

OVMS 起動後、まず次でモデル一覧が見えるかを確認できます。

```text
http://127.0.0.1:8010/v3/models
```

今回の環境では、`OpenVINO/Qwen3-8B-int4-ov` が見えることを確認済みです。

## Step 8. OpenAI / Local LLM を使う場合の設定

### OpenAI

```env
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-5.4-mini
```

PowerShell 例:

```powershell
$env:OPENAI_API_KEY="sk-..."
```

補足:

* `.env` の `OPENAI_API_KEY` は空欄のままで構いません。
* 英単語や略語が入る入力では、LLM 側プロンプトで `spoken_text` をカタカナ寄りに返すよう制約しています。
* それでも英字表記を残したい語がある場合は、`reading_overrides` にカタカナ読みを入れて補正する方針です。

### Local LLM

Qwen3-8B-int4-ov + OVMS を使う場合の既定値です。

```env
LOCAL_LLM_BASE_URL=http://127.0.0.1:8010/v3
LOCAL_LLM_MODEL=OpenVINO/Qwen3-8B-int4-ov
```

## Step 9. アプリを起動する

```powershell
conda activate voicevoxlm
python -m streamlit run app.py
```

## Step 10. テストを実行する

```powershell
conda activate voicevoxlm
python -m pytest
```

期待値:

* すべて成功すると `35 passed` が表示される

## Step 11. ビルドを実行する

```powershell
conda activate voicevoxlm
python -m build
```

期待値:

* `dist/voicevox_lm-<version>.tar.gz`
* `dist/voicevox_lm-<version>-py3-none-any.whl`

## よく使う確認ポイント

### Engine 疎通

Engine が起動していれば、ブラウザまたは HTTP クライアントで次の URL にアクセスできます。

```text
http://127.0.0.1:50021/version
```

### Core 失敗時

次を見直してください。

* `voicevox_core` wheel が `pip install` 済みか
* `VOICEVOX_CORE_VVM_PATH` が実在するか
* `VOICEVOX_OPENJTALK_DICT_DIR` が `dict` を指しているか
* `VOICEVOX_CORE_ONNXRUNTIME_DIR` が実在するか
* `config/app.yaml` の `core_vvm_path` または `VOICEVOX_CORE_VVM_PATH_<CHARACTER>` が正しいか

### OVMS / Local LLM 失敗時

次を見直してください。

* `tools/ovms/package/ovms/ovms.exe` が存在するか
* OVMS を起動する前に `.\tools\ovms\package\ovms\setupvars.ps1` を実行したか
* `C:\ovms_models\OpenVINO\Qwen3-8B-int4-ov` が存在するか
* `http://127.0.0.1:8010/v3/models` に `OpenVINO/Qwen3-8B-int4-ov` が見えるか
* `.env` の `LOCAL_LLM_BASE_URL` と `LOCAL_LLM_MODEL` が一致しているか

## 2026-04-18 時点の確認済み項目

* Anaconda の `voicevoxlm` env で `python -m pytest` を実行し、`35 passed` を確認済み（ユーザー辞書追加後）
* Anaconda の `voicevoxlm` env で `python -m build` を実行し、`dist/voicevox_lm-0.1.0.tar.gz` と `dist/voicevox_lm-0.1.0-py3-none-any.whl` の生成を確認済み
* 実 VOICEVOX Engine `0.25.1` を起動し、`run_turn` で `WAV` / `lab` / `viseme` 保存を確認済み
* 実 VOICEVOX Core `0.16.4` を使い、`run_turn` で `WAV` / `lab` / `viseme` 保存を確認済み
* OpenAI 実 API で `/v1/models` と `OpenAIProvider.generate()`、`run_turn` を確認済み
* 実 OVMS + `OpenVINO/Qwen3-8B-int4-ov` で `/v3/models`、OpenAI 互換 streaming、`LocalOpenAICompatibleProvider.generate()`、`run_turn` を確認済み
* 実 VOICEVOX Core で `style_id=22` を指定し、`0.vvm -> 5.vvm` の自動切替を確認済み
* Streamlit UI の `Lip Sync Offset (ms)` を `120` に設定して送信し、`metrics.json` の `lip_sync_offset_ms=120` と `viseme_timeline_adjusted.json` の `start_ms/end_ms` が raw より `+120ms` ずれることを確認済み
* Streamlit UI の `Start Auto Dialogue` から新規 `auto_dialogue` セッションが作成され、`character_set`、複数 `auto_character` ターン、`stop_reason=max_turns`、`final_summary`、各ターンの `output.wav` 保存とライブ進行表示を確認済み
* `config/app.yaml` の `avatar_layout` を変更すると `assets/avatar/<character>/layout.json` と目口素材が再生成されることを確認済み

## ユーザー辞書機能

Conditions セクション直下の `▼ ユーザー辞書` expander から、読み方・アクセント型をアプリ内で管理できます。

* **単語追加**: 表層形・読み（カタカナ）・品詞・アクセント型・優先度を指定して登録
* **削除**: 登録済み単語を一覧から削除
* **CSV インポート**: 列 `surface,reading,word_type,accent_type,priority` の CSV を一括取り込み
* **CSV エクスポート**: 登録済み辞書を CSV で書き出し
* **Engine に同期**: 登録内容を VOICEVOX Engine へ `/user_dict_word` API 経由で反映
* **Core への適用**: 音声合成時に `voicevox_core.UserDict` へ自動ロード

辞書データは `config/user_dict.json` に保存されます。
Engine は辞書変更後または初回合成時に自動同期します。Core は合成ごとに辞書をロードします。

品詞の選択肢:

| 値 | 表示 |
|---|---|
| `PROPER_NOUN` | 固有名詞 |
| `COMMON_NOUN` | 普通名詞 |
| `VERB` | 動詞 |
| `ADJECTIVE` | 形容詞 |
| `SUFFIX` | 語尾 |

アクセント型は「何モーラ目まで高音か」を表す整数です。`0` は平板型（語全体を高く読む）です。迷う場合は `0` を使ってください。

## 残件・今後の課題

### コード整理

| # | 内容 | 状態 |
|---|---|---|
| 1 | `_build_audio_bootstrap_html` の WebSocket スクロールロック処理を削除 | ✅ 完了 |

### テスト未カバー

| # | 内容 | 状態 |
|---|---|---|
| 2 | `delete_session` のロック耐性テスト（`_remove_tree_best_effort` 経由に修正済みだがテストなし） | 未対応 |
| 3 | Reset 後の吹き出しクリアテスト（`applyUpdate` 冒頭の `bubbleState` リセットに対応するテストなし） | 未対応 |

### 機能的な未確認・課題

| # | 内容 | 状態 |
|---|---|---|
| 4 | `spoken_kana` の活用方針を決定（現状は保存のみ。VOICEVOX Core の kana API へ渡すかどうか未整理） | 保留 |
| 5 | セッション複製後の `turn_dir` パス整合性を実際の Timeline Replay で検証（複製時に `save_dir` を新 session_id に書き換えているが動作未確認） | 未対応 |

## クレジット

### キャラクター立ち絵素材

本プロジェクトで使用しているキャラクター立ち絵素材は **akihiyo** 様の公開素材を使用しています。

> キャラクター立ち絵: akihiyo 様

素材を利用・再配布する場合は、akihiyo 様の利用規約および各キャラクターの利用規約を必ず確認し、著作者名を明記してください。
立ち絵素材は `assets/avatar/<character>/` 配下に同梱しています。差し替えは同ディレクトリの素材を入れ替えてください。

### VOICEVOX キャラクター

本プロジェクトで使用している VOICEVOX キャラクターの音声モデルおよびキャラクター素材は、それぞれの権利者に帰属します。
詳細は「キャラクター利用規約」セクションを参照してください。

### VOICEVOX Engine / Core

VOICEVOX Engine および VOICEVOX Core は MIT License で提供されています。
Copyright © Hiroshiba Kazuyuki

## ライセンス

本リポジトリのコードは **MIT License** で提供します（詳細は `LICENSE` ファイルを参照）。

ただし以下は MIT License の対象外です。

* **VOICEVOX キャラクター音声モデル（VVM ファイル）** — 各キャラクターの利用規約が適用されます
* **立ち絵アセット（akihiyo 様）** — MIT License の対象外です。再配布・公開する場合は akihiyo 様の利用規約を確認してください

VOICEVOX Engine / Core 本体は MIT License です。

## キャラクター利用規約

VOICEVOX の音声モデルや立ち絵を使用・配布・公開する場合は、**キャラクターごとの利用規約を必ず確認し、クレジット表記が必要な場合は明記してください**。

| キャラクター | 利用規約・クレジット確認先 |
|---|---|
| 四国めたん / ずんだもん | https://zunko.jp/con_ongen_kiyaku.html |
| 春日部つむぎ | https://tsukushinyoki10.wixsite.com/ktsumugiofficial/利用規約 |

また、VOICEVOX 全体のキャラクター一覧と各利用規約へのリンクは公式サイトで確認できます。

* VOICEVOX 公式サイト: https://voicevox.hiroshiba.jp/
* 利用規約まとめページ（エディタ内「利用規約」からも参照可能）

> **注意**: 商用利用・動画投稿・アプリ配布などを行う場合は、各キャラクターの規約で許可範囲を確認してください。規約はキャラクターごとに異なります。

## 参考

* VOICEVOX Engine release には Windows CPU 版 package がある
  * Source: https://github.com/VOICEVOX/voicevox_engine/releases
* VOICEVOX Engine repo では `run.py --voicevox_dir` / `--voicelib_dir` / `--runtime_dir` が案内されている
  * Source: https://github.com/VOICEVOX/voicevox_engine
* VOICEVOX Core release には downloader と Python wheel がある
  * Source: https://github.com/VOICEVOX/voicevox_core/releases
* OpenVINO Model Server は Windows baremetal 配置と `setupvars.ps1` 実行手順が案内されている
  * Source: https://docs.openvino.ai/2026/model-server/ovms_docs_deploying_server_baremetal.html
* OpenVINO Model Server release では Windows binary package と `v3/v1` OpenAI 互換 path 受理が案内されている
  * Source: https://github.com/openvinotoolkit/model_server/releases
* OpenVINO/Qwen3-8B-int4-ov model card では `snapshot_download` と OVMS 起動例が案内されている
  * Source: https://huggingface.co/OpenVINO/Qwen3-8B-int4-ov
* Qwen3-8B の元モデル情報は Qwen の model card にある
  * Source: https://huggingface.co/Qwen/Qwen3-8B

## 運用メモ

### キャラクター口調について

| キャラクター | 口調の特徴 | 相手の呼び方 |
|---|---|---|
| 四国めたん | ですます調に寄せすぎない。知的・断定的でやや皮肉っぽくてもよい | ずんだもん→「ずんだもん」、春日部つむぎ→「つむぎ」 |
| ずんだもん | 一人称: `ずんだもん`。語尾: `なのだ` 基調 | 四国めたん→「めたん」、春日部つむぎ→「つむぎ」 |
| 春日部つむぎ | 一人称: `あーし`。軽快でフランク | 四国めたん→「めたんさん」、ずんだもん→「ずんだもん先輩」 |

### 読み誤りが起きたとき

英字語・固有名詞の読みが期待と異なる場合の対処法:

1. `ユーザー辞書` に表層形と読みを登録する（最も確実）
2. M3 モードで `reading_overrides` にカタカナ読みを入れる
3. `spoken_text` 自体をカタカナ表記に寄せる

`local` のような語は OpenJTalk の解析結果に依存するため、確実に `ローカル` と読ませたい場合はユーザー辞書への登録を推奨します。

### spoken_text / spoken_kana の使い分け

* TTS の入力本体は `spoken_text` です
* `spoken_kana` は参考情報として保存しますが、VOICEVOX Core の kana API（AquesTalk 風表記が必要）へは渡していません
* 英字語の読み崩れが気になる場合はユーザー辞書または `reading_overrides` で補正してください

### M3 イントネーション制限

M3 は `speed_scale` / `pitch_scale` / `intonation_scale` / 音量 / 前後無音長を安定化しますが、アクセント核や accent phrase 分割の直接補正は行いません。固有名詞のイントネーションを安定させたい場合はユーザー辞書を併用してください。

### UI 動作メモ

* `Lip Sync Offset (ms)` の既定値は `-40` です
* `Replay Start` は `Timeline Replay` タブで常時表示されます
* Auto Dialogue の `Text` 欄は会話スタイルや態度の指示として LLM に渡します（例: `けんか腰で議論して`）
* `Conversation` の各発話には LLM / Mode / TTS / Model / Style のバッジを表示します
* 立ち絵を差し替える場合は `assets/avatar/<character>/` 配下の素材を差し替えてください
* 立ち絵素材は akihiyo 様の公開素材を使用しています。クレジット表記は「クレジット」セクションを参照してください


## Local LLM 注意事項

### 応答が遅い場合の確認方法

Local LLM はモデルや環境によって **応答に時間がかかる** ことがあります。
以下の点を確認してください。

* タイムアウト値を延ばす
* モデルのロード完了を待つ
* GPU メモリの空きを確認する
* ターミナルで OVMS のログを確認する

最初の `Send` 実行時は特に時間がかかります。**ローカル LLM のレスポンス待機中に timeout が発生** する場合があります。
また `Send` も `Auto Dialogue` も同様の影響を受けます。

設定で調整できます:

* タイムアウトを延ばすには `config/app.yaml` の `llm.timeout_sec` を変更する（既定値: `120`）
* Local LLM のレスポンスが安定しない場合は timeout 値をさらに増やす
* それでも失敗が続く場合は OpenAI provider に切り替える
