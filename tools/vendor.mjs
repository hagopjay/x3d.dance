// Copy X_ITE's dist into web/vendor/x_ite (kept out of git; MIT, create3000).
import fs from "node:fs";
const src = "node_modules/x_ite/dist", dst = "web/vendor/x_ite";
if (!fs.existsSync(src)) { console.error("run: npm install --no-save x_ite@16.8.1"); process.exit(1); }
fs.rmSync(dst, { recursive: true, force: true });
fs.cpSync(src, dst, { recursive: true });
console.log("X_ITE", JSON.parse(fs.readFileSync("node_modules/x_ite/package.json")).version, "->", dst);
