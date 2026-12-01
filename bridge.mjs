// Claude Code のステータスラインから呼ばれる。渡された情報のうち、プランの使用量をファイルに書き出す。
// デスクトップの小窓（widget.py）がこのファイルを読む。画面の下の行には短い文字だけ出す。
import { writeFileSync, mkdirSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';

let raw = '';
process.stdin.on('data', (d) => (raw += d));
process.stdin.on('end', () => {
  const dir = join(homedir(), '.claude', 'usage_widget');
  mkdirSync(dir, { recursive: true });
  let d = {};
  try { d = JSON.parse(raw); } catch {}
  writeFileSync(join(dir, 'last_statusline.json'), raw);
  const rl = d.rate_limits;
  if (rl) writeFileSync(join(dir, 'plan.json'), JSON.stringify({ t: new Date().toISOString(), rate_limits: rl }));
  const pct = (x) => (x?.used_percentage != null ? `${Math.round(x.used_percentage)}%` : '-');
  process.stdout.write(rl ? `5時間 ${pct(rl.five_hour)}・1週間 ${pct(rl.seven_day)}` : '');
});
