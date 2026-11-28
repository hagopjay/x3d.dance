// Minimal static server for headless tests (correct MIME types matter: X_ITE loads .wasm).
import http from "node:http"; import fs from "node:fs"; import path from "node:path";
const TYPES = { ".html": "text/html", ".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json",
  ".x3d": "model/x3d+xml", ".ttl": "text/turtle", ".wasm": "application/wasm", ".png": "image/png", ".woff2": "font/woff2", ".mp3": "audio/mpeg" };
export function serve(root) {
  const srv = http.createServer((q, r) => {
    const p = path.join(root, decodeURIComponent(q.url.split("?")[0]));
    if (!p.startsWith(root)) { r.writeHead(403); r.end(); return; }
    fs.readFile(p, (e, d) => { if (e) { r.writeHead(404); r.end(); return; } r.writeHead(200, { "content-type": TYPES[path.extname(p)] || "application/octet-stream" }); r.end(d); });
  }).listen(0);
  return { srv, port: () => srv.address().port, close: () => srv.close() };
}
