# Run Nyckel on GitHub (free, ~15 minutes)

GitHub runs the bot for you 3× a day on its servers. Your laptop can be off.

## 0. Before you start
- A GitHub account. Tip: as a student, claim the free **GitHub Student Developer Pack**
  (education.github.com/pack). It includes GitHub Pro, which lets you keep the repo **private**
  and still publish the dashboard. Without Pro, make the repo **public**: the code is visible,
  but your passwords (secrets) and listings (encrypted) are not.
- An iCloud **app-specific password**: appleid.apple.com → Sign-In and Security →
  App-Specific Passwords → "+" → name it *Nyckel* → copy the `xxxx-xxxx-xxxx-xxxx` code.

## 1. Create the repo
github.com → **New repository** → name `nyckel` → Private (with Pro) or Public → **Create**.
Leave "Add a README" unticked.

## 2. Upload the code (Terminal on your Mac)
```bash
cd ~/Downloads && unzip nyckel.zip && cd nyckel
git init -b main
git add .
git commit -m "Nyckel"
git remote add origin https://github.com/YOUR-USERNAME/nyckel.git
git push -u origin main
```
When git asks for a password, use a **personal access token**, not your GitHub password
(github.com → Settings → Developer settings → Personal access tokens → Tokens (classic) →
Generate, tick `repo` and `workflow`). Or install **GitHub Desktop** and use *Add existing repository*.

> Uploading through the website's drag-and-drop skips the hidden `.github` folder on a Mac,
> and that folder holds the schedule. Use Terminal or GitHub Desktop.

## 3. Add your secrets
Repo → **Settings → Secrets and variables → Actions → New repository secret**. Add these four:

| Name | Value |
|---|---|
| `NYCKEL_PASSWORD` | A passphrase you'll type to open the dashboard |
| `SMTP_USER` | `apapaliolios@icloud.com` |
| `SMTP_PASS` | The app-specific password from step 0 |
| `MAIL_TO` | `apapaliolios@icloud.com` |

Optional: `RESROBOT_KEY` (free at trafiklab.se) for real SL travel times instead of estimates.

## 4. Turn on the dashboard page
Repo → **Settings → Pages → Build and deployment → Source: GitHub Actions**.

## 5. First run
Repo → **Actions** tab → if asked, click *I understand… enable workflows* → **hunt** →
**Run workflow** → edition `morning` → **Run workflow**. It takes 2–4 minutes.

Click the run to watch it. The step **"Source health check"** lists each site with ✓/✕ and
how many listings it found. This is the first real test against the live sites.

## 6. Done
- An email *☀️ Nyckel Morgonradar…* arrives at your iCloud address.
- Dashboard: `https://YOUR-USERNAME.github.io/nyckel/` → enter `NYCKEL_PASSWORD`.
- From now on it runs at about 07:10, 12:10 and 19:10 every day. GitHub's timer can start 5–20 minutes late at busy times.

## Changing things
Edit `config.yaml` on github.com (pencil icon) to change budgets, dates, areas, weights or sites,
then commit. The next run uses it.

## If something fails
| Symptom | Fix |
|---|---|
| Run is red at "hunt" with `SMTP… authentication` | Wrong app-specific password, or `SMTP_USER` isn't your full iCloud address |
| Health check shows `✕ Qasa` | Send me the error line. The site may have changed or blocked GitHub's servers. |
| Pages step fails "environment protection" | Settings → Environments → github-pages → allow branch `main` |
| No runs after weeks | Actions tab → hunt → **Enable workflow** (the bot also makes a monthly keep-alive commit to prevent this) |
