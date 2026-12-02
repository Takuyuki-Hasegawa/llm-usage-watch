# llm-usage-watch

[日本語](README.md) | English

A small Windows desktop widget that shows your Claude (Claude Code) plan usage and your free LLM API usage (Groq / Gemini / NVIDIA). It sends a Windows notification when usage passes 20% / 40% / 60% / 80% / 95%.

![The widget](docs/screenshot_en.png)

## How it differs from other tools

There are other apps that show Claude plan usage. Most of them read Claude Code's login token (`~/.claude/.credentials.json`) and call an undocumented Anthropic endpoint. This widget is different in two ways:

- **It never touches your credentials.** It only saves the numbers Claude Code already passes to its status line (`rate_limits`) and reads them. No token, no undocumented endpoint. The trade-off: numbers update only while Claude Code is open.
- **It also shows free LLM API usage.** If you offload simple tasks to Groq, Gemini, or NVIDIA, you can see both Claude and the free APIs in one window.

It also behaves like a normal window (taskbar, Alt+Tab, click to bring to front) with extra Pin / Back buttons, and you can switch between Japanese and English and between 6 color themes.

## What it shows

| Section | Contents |
|---|---|
| Claude | Plan usage against the 5-hour and weekly limits, and time until reset. Tick marks on the bars are the notification thresholds. Green under 60%, yellow 60–80%, red 80% and above |
| Free APIs | Calls made through [cheap-llm-mcp](https://github.com/Takuyuki-Hasegawa/cheap-llm-mcp) (an MCP server that offloads simple tasks to free LLM APIs). Groq shows the real remaining count returned by the API (1,000/day). Gemini shows usage against a daily estimate. NVIDIA shows calls in the last minute against its per-minute limit. Cloudflare (image generation with `cheap_image_generate`) shows today's steps against the free daily budget (about 250 steps) and the number of images |

If you don't use cheap-llm-mcp, the Free APIs section just stays at 0. The Claude section works on its own.

## Requirements

- Windows 10 / 11
- Python 3.10+
- Node.js 18+ (already there if you have Claude Code)
- [Claude Code](https://docs.claude.com/en/docs/claude-code), logged in with a subscription plan such as Pro or Max (plan usage comes from the `rate_limits` field passed to the status line)

## Install

1. Clone

   ```
   git clone https://github.com/Takuyuki-Hasegawa/llm-usage-watch.git
   cd llm-usage-watch
   ```

2. Create a virtual environment and install PySide6

   ```
   py -m venv .venv
   .venv\Scripts\python -m pip install -r requirements.txt
   ```

3. Register `bridge.mjs` as Claude Code's status line

   Add this to `%USERPROFILE%\.claude\settings.json` (adjust the path):

   ```json
   {
     "statusLine": {
       "type": "command",
       "command": "node C:/path/to/llm-usage-watch/bridge.mjs"
     }
   }
   ```

   When you open Claude Code, the bottom line shows "5時間 ○%・1週間 ○%" and the same numbers are written to `%USERPROFILE%\.claude\usage_widget\plan.json`.

4. Start

   Double-click `start.vbs` (no console window appears).

### Launch from Windows search / the Start menu (optional)

Run the following in PowerShell to add "LLM Usage Watch" to the Start menu. Type "LLM" in Windows search to find it; right-click to pin it to Start or the taskbar. The icon (`icon.ico`) can be regenerated with `make_icon.py`.

```powershell
$dir = "<path to this folder>"
$s = (New-Object -ComObject WScript.Shell).CreateShortcut("$env:APPDATA\Microsoft\Windows\Start Menu\Programs\LLM Usage Watch.lnk")
$s.TargetPath = "$env:WINDIR\System32\wscript.exe"; $s.Arguments = "`"$dir\start.vbs`""
$s.WorkingDirectory = $dir; $s.IconLocation = "$dir\icon.ico,0"; $s.Save()
```

### Start automatically with Windows (optional)

Press `Win + R`, open `shell:startup`, and put a shortcut to `start.vbs` there.

## Usage

- Behaves like a normal window: taskbar button, Alt+Tab, click to bring it to front, other windows cover it
- "Charts" next to "Free APIs": opens the free-API analysis window just below the widget (above if there is no room). Press again to close. Switch between today / 7 days / 30 days. The key score is time per answer including failures = (time of successful calls + time wasted on failures) / number of successes, shown as stacked bars. Also success rate and a table (minutes for 100 answers). Colors follow the widget theme
- Buttons at the top right

  | Button | Action |
  |---|---|
  | Pin | Keep it always on top while pinned (turns green). Click again to unpin |
  | Back | Send it to the very back once. Click it to bring it forward again |
  | – | Minimize (restore from the taskbar) |

- Drag to move. The position is remembered
- Right-click (on the widget or on the tray icon): bring to front, refresh, always on top, send to back, minimize, language, theme, quit
- Refreshes every 30 seconds
- The taskbar / tray icon is a single dot colored by the highest usage (green, yellow, red)
- Each threshold notifies only once until the limit resets

### Language and themes

Right-click → "言葉 / Language" to switch between Japanese and English, and "Theme" to pick one of 6 themes. Your choice is remembered.

![6 themes](docs/themes_en.png)

| Theme | Look |
|---|---|
| Midnight | Calm dark navy (default) |
| Light | White, fits bright wallpapers |
| Neon | Purple background with glowing cyan bars |
| Forest | Deep green, rounded corners |
| Sakura | Soft pink |
| Terminal | Black with green monospace text, sharp corners |

## Settings (`config.json`)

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

| Key | Meaning |
|---|---|
| `thresholds` | Notification thresholds (%) |
| `limits` | Free API limits. `per_day` = requests per day, `per_minute` = requests per minute. For Groq, the real numbers returned by the API take priority |
| `refresh_seconds` | Refresh interval (seconds) |
| `cheap_llm_usage` | Path to cheap-llm-mcp's `usage.jsonl`. If empty, `../cheap-llm-mcp/usage.jsonl` next to this folder is used |

## How it works

```
Claude Code ──(status line)──> bridge.mjs ──> ~/.claude/usage_widget/plan.json ─┐
cheap-llm-mcp ──(each call)──────────────────> usage.jsonl ─────────────────────┴─> widget.py (window, notifications)
```

| File | Role |
|---|---|
| `widget.py` | The window (PySide6). Reads the numbers, draws them, and notifies when a threshold is passed |
| `bridge.mjs` | Called by Claude Code's status line; writes `rate_limits` to `plan.json` |
| `start.vbs` | Starts the widget without a console window |
| `config.json` | Settings |

The window position, language, theme, and already-notified thresholds are stored in `%USERPROFILE%\.claude\usage_widget\widget_state.json`.

## Notes

- Claude numbers **update only while Claude Code is open** (they are written when the status line runs). While it's closed, the "· ○m ago" next to the title gets older
- Gemini and NVIDIA don't return remaining counts, so they are shown against the estimates in `config.json`
- Windows only (it uses Windows APIs for window ordering and minimizing)

## License

MIT
