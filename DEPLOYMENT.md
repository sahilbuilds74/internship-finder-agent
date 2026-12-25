# Internship Finder deployment

This copy is prepared for Render. It has not been published. The original project and its local data remain unchanged.

## Publish

1. Create a private GitHub repository and upload the contents of this folder. The local `.env` and database are intentionally excluded.
2. In Render, choose **New > Blueprint**, connect the repository and review the proposed service and disk charges before applying.
3. Open the generated HTTPS address. The server runs on Render, so your laptop and VS Code can be closed.
4. Each browser gets its own saved workspace. Use **Run Scout Agent Now** to fetch listings. Browser data is retained on the Render disk while the browser cookie remains available. Clearing cookies loses access to that workspace. This is not an account system or cross-device sync.

The included configuration uses a paid Starter service and a persistent disk for continuous hosting and saved data. Render's free service can sleep and loses local files on restart. See https://render.com/docs/disks and https://render.com/docs/free.

## Notes

- The hosted copy starts with fresh data. Export or migrate your local database separately if you need its existing records.
- Scout runs currently start from the button and can take time while external sources respond. Source availability and results depend on the providers.
- Gmail sending is unconfigured by default. Avoid adding personal Gmail credentials to a public shared service. Resume paths refer to the server filesystem and local laptop paths will not work on the host.
- For local use, install `requirements.txt` and run `python app.py`. Set `BROWSER_STORAGE=true` to use separate browser workspaces locally.
