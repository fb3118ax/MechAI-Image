# MechAI (image + text)

Images appear only when the question asks ("show me", "diagram", "picture", "photo").

## 1. Deploy the backend (PowerShell, from this folder)
Copy your `.env` here, start Docker Desktop, then:

    az login
    powershell -ExecutionPolicy Bypass -File .\deploy.ps1

## 2. New GitHub repo
Create an empty repo on GitHub, then from this folder:

    git init -b main
    git add .
    git status        # .env, images/ and BMW_RAG_db/ must NOT be listed
    git commit -m "MechAI image + text"
    git remote add origin <new-repo-url>
    git push -u origin main

Keep this folder: `images/` and `BMW_RAG_db/` are not in git but are needed to deploy.

## 3. Vercel
New project from the new repo, root directory `frontend`, set `VITE_API_URL` to the backend URL.
Name it starting with `mech-ai`, or set `CORS_ORIGIN_REGEX` on the container app.

## 4. Check
- "What do the steering wheel buttons do?" -> text only
- "Show me the vehicle cockpit" -> text + images
- "Show me that" as a follow-up -> images for the previous topic
- Reopen a chat from history -> images still there

Set a budget alert. The registry has a fixed monthly cost.
