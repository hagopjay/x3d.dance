// Plays one loop exactly and returns its fingerprint, off the main thread so the picture keeps moving.
import * as S from './spring.mjs';
let body, clip, pose;
onmessage = async ({ data }) => {
  if (data.body) { body = data.body; clip = data.clip; pose = S.fk(body, clip); }
  const run = S.dance(body, pose, clip, data.settings), peak = {};
  for (const r of S.REGIONS) { const a = run.Y[r], b = run.Y[r + '_tip']; let m = 0; for (let i = 0; i < a.length; i += 3) m = Math.max(m, S.length([a[i] + b[i], a[i + 1] + b[i + 1], a[i + 2] + b[i + 2]])); peak[r] = 1000 * m; }
  postMessage({ id: data.id, print: await S.fingerprint(run.Y), peak, clamped: run.clamped, gap: run.gap });
};
