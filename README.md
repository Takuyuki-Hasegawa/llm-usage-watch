# llm-usage-watch

日本語 | [English](README.en.md)

Claude（Claude Code）のプランの使用量と、無料の LLM API（Groq / Gemini / NVIDIA）の使用量を、デスクトップの小さな窓に出す Windows 用のアプリ。使用量が 20% / 40% / 60% / 80% / 95% を超えると、Windows の通知で知らせる。

![使用量の小窓](docs/screenshot.png)

## ほかのアプリとのちがい

Claude のプランの使用量を出すアプリはほかにもある。多くは Claude Code のログイン情報（`~/.claude/.credentials.json` のトークン）を読んで、Anthropic の公開されていない窓口に問い合わせている。このアプリは次の2点がちがう。

- **ログイン情報に触らない。** Claude Code がステータスラインに渡す数字（`rate_limits`）を書き出して読むだけ。トークンを読まず、公開されていない窓口も使わない。そのかわり、Claude Code を開いている間だけ更新される
- **無料の LLM API の使用量も同じ窓で見られる。** Groq・Gemini・NVIDIA に簡単な仕事を任せている人向けに、Claude と無料 API の両方の残りを一度に見られる

ほかに、ふつうの窓と同じ動き（タスクバー・Alt+Tab・クリックで前に出る）に「固定」「裏へ」を足したこと、日本語と英語、6つの色のテーマを切り替えられることも特徴。

## 見られるもの

| 場所 | 中身 |
|---|---|
| Claude | プランの使用量。5時間ごとの上限と1週間の上限に対して何%か、リセットまでの残り時間。バーの上の目盛りが通知の区切り。60% 未満は緑、60〜80% は黄、80% 以上は赤 |
| 無料 API | [cheap-llm-mcp](https://github.com/Takuyuki-Hasegawa/cheap-llm-mcp)（無料の LLM API に簡単な仕事を任せる MCP サーバー）で呼んだ回数。Groq は API が返す本当の残り回数（1日1000回）、Gemini は1日の目安、NVIDIA は1分あたりの上限に対する直近1分の回数。Cloudflare（画像を作る `cheap_image_generate`）は、1日の無料枠（約250ステップ）に対する今日のステップ数と枚数 |

無料 API の欄は、cheap-llm-mcp を使っていなければ 0 回のまま出るだけ。Claude の欄はそれだけで使える。

## 必要なもの

- Windows 10 / 11
- Python 3.10 以上
- Node.js 18 以上（Claude Code が入っていれば、すでにある）
- [Claude Code](https://docs.claude.com/en/docs/claude-code)（Pro / Max などのプランでログインしていること。プランの使用量はステータスラインに渡される `rate_limits` から読む）

## インストール

1. ダウンロードする

   ```
   git clone https://github.com/Takuyuki-Hasegawa/llm-usage-watch.git
   cd llm-usage-watch
   ```

2. Python の仮想環境を作って、PySide6 を入れる

   ```
   py -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

3. Claude Code のステータスラインに `bridge.mjs` を登録する

   `%USERPROFILE%\.claude\settings.json` に次を足す（パスは自分の置き場所に合わせる）。

   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "node C:/path/to/llm-usage-watch/bridge.mjs"
     }
   }
   ```

   Claude Code を開くと、画面の下の行に「5時間 ○%・1週間 ○%」が出て、同じ数字が `%USERPROFILE%\.claude\usage_widget\plan.json` に書かれる。

4. 起動する

   `start.vbs` をダブルクリックする（黒い画面は出ない）。

### Windows の検索・スタートメニューから起動する（任意）

PowerShell で次を流すと、スタートメニューに「LLM Usage Watch」が入る。Windows の検索で「LLM」と打てば出てくる。右クリックで「スタートにピン留め」「タスクバーにピン留め」もできる。アイコン（`icon.ico`）は `make_icon.py` で作り直せる。

```powershell
$dir = "<このフォルダの場所>"
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$env:APPDATA\Microsoft\Windows\Start Menu\Programs\LLM Usage Watch.lnk")
$s.TargetPath = "$env:WINDIR\System32\wscript.exe"; $s.Arguments = "`"$dir\start.vbs`""
$s.WorkingDirectory = $dir; $s.IconLocation = "$dir\icon.ico,0"; $s.Save()
```

### PC の起動時に自動で立ち上げる（任意）

`Win + R` で `shell:startup` を開き、`start.vbs` のショートカットを置く。

## 使い方

- ふつうの窓と同じ動き：タスクバーにボタンが出る、Alt+Tab で選べる、クリックで前に出る、ほかの窓をクリックすると後ろに隠れる
- 「無料 API」の横の「グラフ」：無料 API の分析の窓を、小窓のすぐ下（場所がなければ上）に開く。もう一度押すと閉じる。今日／7日／30日で切り替える。いちばん大事な点数は「失敗も含めた、1回の答えにかかる時間」＝（成功した時間＋失敗して待った時間）÷ 成功した回数。これを、成功した回の時間と失敗で待った時間の積み上げで見せる。ほかに成功率と、数字の表（100回答えるのに何分か）。色は小窓のテーマに合わせる
- 右上のボタン

  | ボタン | すること |
  |---|---|
  | 固定 | 押している間だけ、いつも手前に出す（緑色になる）。もう一度押すと戻る |
  | 裏へ | 1回だけ、いちばん裏へ送る。クリックすればまた前に出る |
  | － | 最小化（タスクバーから戻す） |

- 窓はドラッグで動かせる。位置は次の起動でも残る
- 右クリック（窓の上、またはタスクバーの右下のアイコン）：前に出す・更新・固定・裏へ・最小化・終了
- 30秒ごとに読み直す
- タスクバーと通知領域のアイコンは、使用量のいちばん多いものの色（緑・黄・赤）の丸

### 言葉と色のテーマ

右クリック →「言葉 / Language」で日本語と英語、「色のテーマ」で6つのテーマを切り替えられる。選んだものは次の起動でも残る。

![6つの色のテーマ](docs/themes.png)

| テーマ | 感じ |
|---|---|
| ミッドナイト | 落ち着いた濃い紺（最初の設定） |
| ライト | 白地。明るい壁紙に合う |
| ネオン | 紫の地に光る水色の棒 |
| フォレスト | 深い緑。角が丸い |
| さくら | 淡いピンク |
| ターミナル | 黒地に緑の等幅文字。角がとがっている |
- 通知は、同じ区切りについてはリセットまで1回だけ出る

## 設定（`config.json`）

```json
{
  "thresholds": [20, 40, 60, 80, 95],
  "limits": {
    "groq": { "per_day": 1000 },
    "gemini": { "per_day": 1000, "per_minute": 15 },
    "nvidia": { "per_minute": 40 },
    "cloudflare": { "steps_per_day": 250 }
  },
  "refresh_seconds": 30,
  "cheap_llm_usage": ""
}
```

| 項目 | 意味 |
|---|---|
| `thresholds` | 通知を出す区切り（%） |
| `limits` | 無料 API の上限。`per_day`＝1日の回数、`per_minute`＝1分あたりの回数。Groq は API が返す本当の数字を優先する |
| `refresh_seconds` | 読み直す間隔（秒） |
| `cheap_llm_usage` | cheap-llm-mcp の `usage.jsonl` の場所。空なら、となりのフォルダの `cheap-llm-mcp/usage.jsonl` |

## 仕組み

```
Claude Code ──(ステータスライン)──> bridge.mjs ──> ~/.claude/usage_widget/plan.json ─┐
cheap-llm-mcp ──(1回ごと)──────────────────────> usage.jsonl ──────────────────────┴─> widget.py（小窓・通知）
```

| ファイル | 役わり |
|---|---|
| `widget.py` | 小窓（PySide6）。数字を読んで描き、区切りを超えたら通知する |
| `bridge.mjs` | Claude Code のステータスラインから呼ばれ、`rate_limits` を `plan.json` に書く |
| `start.vbs` | 黒い画面を出さずに起動する |
| `analysis.py` | 無料 API の分析の窓（Qt Charts）。`python analysis.py 画像.png` で画面に出さずに画像に書き出せる |
| `icon.ico`・`make_icon.py` | スタートメニューのショートカットのアイコンと、それを作るもの |
| `config.json` | 設定 |

窓の位置と通知済みの区切りは `%USERPROFILE%\.claude\usage_widget\widget_state.json` に残る。

## 気をつけること

- Claude の数字は、**Claude Code を開いているときだけ更新される**（ステータスラインが動いているときに書かれるため）。閉じている間は、見出しの横の「更新 ○分前」が古くなっていく
- Gemini と NVIDIA は残り回数を返さないので、`config.json` の目安に対する割合で出している
- Windows 専用（窓の重なり順と最小化に Windows の API を使っている）

## License

MIT
