import { bindings, defineConfig } from "cf/config";
import * as entrypoint from "./src/index.ts" with { type: "cf-worker" };

export default defineConfig({
  worker: {
    name: "citypulse",
    compatibilityDate: "2026-12-02",
    entrypoint,
    env: {
      // Replace with your live Hugging Face Space direct URL after deploying,
      // e.g. "https://your-username-citypulse.hf.space"
      ORIGIN_URL: bindings.text(
        process.env.CITYPULSE_ORIGIN_URL || "https://REPLACE-WITH-YOUR-SPACE.hf.space"
      ),
    },
  },
});
