# Deploying CityPulse (Option A — 100% Free)

## Part 1: Deploy the Backend + Web App to Hugging Face Spaces (Docker, 16 GB Free RAM)

1. Sign in with the Hugging Face CLI (create a **Write** token at https://huggingface.co/settings/tokens):
   ```powershell
   hf auth login
   ```
2. Run the deploy script (replace `your-hf-username` with your Hugging Face username):
   ```powershell
   .\deploy\deploy_hf.ps1 -RepoId "your-hf-username/citypulse"
   ```
3. Wait ~2–4 minutes for Hugging Face to build the Docker image.
   - Space page: `https://huggingface.co/spaces/your-hf-username/citypulse`
   - Direct app URL: `https://your-hf-username-citypulse.hf.space`
   - Health check: `https://your-hf-username-citypulse.hf.space/api/v1/health`

> Tip: If you also push this repo to GitHub, `artifacts/*.joblib` is configured with Git LFS in `.gitattributes`.

---

## Part 2 (Optional): Put a Free Cloudflare Worker in Front

Use this if you want a clean `https://citypulse.<your-subdomain>.workers.dev` URL (or custom domain) without the Hugging Face iframe, plus Cloudflare edge caching on `/assets/*`.

1. Install Cloudflare's `cf` CLI and sign in:
   ```powershell
   npm install --global cf
   cf auth login
   ```
2. Deploy the Worker pointing at your live Hugging Face Space URL:
   ```powershell
   cd deploy\cloudflare-worker
   $env:CITYPULSE_ORIGIN_URL = "https://your-hf-username-citypulse.hf.space"
   cf deploy
   ```
   *(Or edit `ORIGIN_URL` directly in `deploy/cloudflare-worker/cloudflare.config.ts` and run `cf deploy`.)*
