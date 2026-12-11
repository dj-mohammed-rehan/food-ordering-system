#!/usr/bin/env node
// Extract inline <script> blocks from the HTML pages and syntax-check them.
const fs = require("fs");
const vm = require("vm");
const files = ["user.html", "admin.html", "agents.html", "index.html"];
let bad = 0;
for (const f of files) {
  const html = fs.readFileSync(f, "utf8");
  const re = /<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g;
  let m, i = 0;
  while ((m = re.exec(html)) !== null) {
    i++;
    try {
      new vm.Script(m[1], { filename: `${f}#${i}` });
      console.log(`ok    ${f} script ${i}`);
    } catch (e) {
      bad++;
      console.log(`ERROR ${f} script ${i}: ${e.message}`);
    }
  }
}
process.exit(bad ? 1 : 0);
