# Photo Priority App

Local photo-selection server for photographers. Share a private link with a client to preview low-res images, rate photos 1–5 stars (**5 = edit first**), and leave notes. View results on a local dashboard and sync ratings back to darktable XMP sidecars.

## Setup

```bash
python3 -m venv .venv
./.venv/bin/pip install --no-cache-dir -r requirements.txt
```

## Running

Start both servers (client on `127.0.0.1:8000`, dashboard on `127.0.0.1:8001`):

```bash
./.venv/bin/python3 -m app.main
```

- **Dashboard:** `http://127.0.0.1:8001/`
- **Client link:** `http://127.0.0.1:8000/s/<token>` (shown on the dashboard)

### Testing on home Wi-Fi (`--lan`)

```bash
./.venv/bin/python3 -m app.main --lan
```

This binds **only the client server (port 8000)** to `0.0.0.0`. The dashboard stays on `127.0.0.1:8001`.

## Remote access with Cloudflare Tunnel

Never tunnel port `8001`. Only expose port `8000`:

1. Install `cloudflared` from Cloudflare's official instructions for your OS.
2. Run a quick tunnel to the client server only:
   ```bash
   cloudflared tunnel --url http://127.0.0.1:8000
   ```
3. Share `https://<generated-subdomain>.trycloudflare.com/s/<token>` with your client.
4. Stop `cloudflared` (and/or disable the link on the dashboard) when finished.

## darktable sync

1. Close darktable.
2. On the dashboard, open a shoot and click **Sync to darktable**.
3. Review the preview of files to change and any skipped files (unrated, missing XMP, missing `xmp:Rating`, rating `-1`, or duplicate versions like `*_01.ARW.xmp`).
4. Click **Confirm & Sync**. Originals are backed up to `data/backups/<timestamp>/` before writing.

## Tests

```bash
./.venv/bin/python3 -m unittest discover -s tests -v
```

