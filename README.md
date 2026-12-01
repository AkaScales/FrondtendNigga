# Reel Repurposer

Upload one reel and get five 1080×1920 (9:16) versions for Instagram and Facebook.

```
reel-repurposer/
├── backend/    Video renderer (Python + ffmpeg in Docker). Deploy to Render or Railway.
├── frontend/   Web page (static). Deploy to Vercel.
└── .gitignore
```

Vercel can't run this renderer itself: its functions don't include ffmpeg and stop after a short time limit. So the page lives on Vercel and the rendering runs on Render or Railway.

## 1. Put the project on GitHub

```bash
cd reel-repurposer
git init
git add .
git commit -m "Reel Repurposer"
git branch -M main
git remote add origin https://github.com/YOUR-USER/reel-repurposer.git
git push -u origin main
```

## 2. Deploy the backend on Render

1. In Render, choose **New → Web Service** and connect your GitHub repository.
2. Set **Root Directory** to `backend`. Render detects the Dockerfile.
3. Add the environment variable `CORS_ORIGIN` with your Vercel address, for example `https://reel-repurposer.vercel.app`. You can add it after step 3 and redeploy.
4. Choose a plan with at least 2 GB of memory and deploy.
5. Copy the service URL, for example `https://reel-repurposer-api.onrender.com`.

Railway works the same way: create a service from the repository, set the root directory to `backend`, and deploy from the Dockerfile.

## 3. Deploy the frontend on Vercel

1. Open `frontend/config.js` and set `window.API_BASE` to the backend URL from step 2, then commit and push.
2. In Vercel, choose **Add New → Project**, import the repository, and set **Root Directory** to `frontend`. There is no build step.
3. Deploy, then copy the Vercel address and set it as `CORS_ORIGIN` on the backend (step 2.3).

## Notes

- Rendering is slow on small servers. A 7-second reel can take several minutes per batch.
- Jobs are kept in temporary storage, so restarting the backend clears jobs in progress and finished files.
- The API has no login. Add one before sharing the site publicly, because anyone with the link can use your rendering time.
- Run locally with `cd backend && pip install -r requirements.txt && python app.py`. The frontend's `config.js` points to `http://localhost:8000` by default, so open `frontend/index.html` with a local server, for example `python -m http.server 5500 -d frontend`.
