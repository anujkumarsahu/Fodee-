// Writes dist/_redirects after the build: proxy the API to Render, then fall back to the single-page app.
import { writeFileSync } from "node:fs";

const raw = (process.env.BACKEND_URL || "").trim().replace(/\/+$/, "");
if (!/^https:\/\/[a-z0-9.-]+$/i.test(raw)) {
  console.error("BACKEND_URL must be set in Netlify to your Render address, for example https://fodee-api.onrender.com");
  process.exit(1);
}
const rules = [`/api/* ${raw}/api/:splat 200`, `/media/* ${raw}/media/:splat 200`, "/* /index.html 200", ""].join("\n");
writeFileSync(new URL("../dist/_redirects", import.meta.url), rules);
console.log(`Wrote dist/_redirects -> ${raw}`);
