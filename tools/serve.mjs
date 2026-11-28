// Local server for the lab (the AudioWorklet and fetch() need http://, and
// X_ITE needs application/wasm). Usage: node tools/serve.mjs web 8642
import path from "node:path";
import { serve } from "../test/serve.mjs";
const root = path.resolve(process.argv[2] || "web");
const port = +(process.argv[3] || 8642);
const s = serve(root);
s.srv.close(); // re-listen on the requested port
s.srv.listen(port, () => console.log(`x3d.dance lab: http://localhost:${port}/  (serving ${root})`));
