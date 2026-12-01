# Network and security plan: camera, backend and dashboard

The exact API contract (fields, examples, errors) is in **BACKEND_HANDOFF.md**.
This page explains how the pieces connect safely across machines.

## Pieces

1. **Camera page** (your website, in a browser). Asks for camera permission,
   grabs a JPEG every 2-5 seconds and sends it to **your** backend.
2. **Your backend** (any framework). Keeps the FloodFront token secret, calls
   `POST /v1/frame` for each frame and `POST /v1/review` for the ranked list.
3. **FloodFront API** (`python -m floodfront_api`). Runs the water and people
   models, fetches rain and ranks sites. It never serves a web page.
4. **Dashboard** (your website). Shows the ranked list, reasons and overlay.

The packaged test page (`floodfront_live`, port 8765) is a separate
single-laptop demo. It only accepts requests from the same laptop on purpose.
Do not remove those checks to "make it work over Wi-Fi".

## Why HTTPS is needed

Browsers only allow camera access (`getUserMedia`) on `https://` pages or on
`http://localhost`. A camera page opened as `http://192.168.x.x` from another
laptop will not get camera permission. Options, simplest first:

- **Everything on one laptop:** the website backend calls `http://127.0.0.1:8800`.
- **Hosted website:** use the host's HTTPS, and run FloodFront next to the
  backend so they talk over 127.0.0.1.
- **FloodFront on a different machine:** keep it on 127.0.0.1 there and expose
  it through an HTTPS tunnel or reverse proxy (for example Cloudflare Tunnel or
  Tailscale Funnel). Never send the token over plain HTTP on a shared network.

## Access control and limits (already built into the API)

- Every request needs `Authorization: Bearer <token>`. The token must be at
  least 16 characters, and the launcher creates a random 43-character one.
  Keep it in the backend only: not in the browser, not in URLs, not in git.
- No CORS headers are sent, so browsers cannot call the API directly. Only your
  backend can.
- Images: JPEG/PNG/WebP, at most 2 MB and 4 megapixels. Request bodies: at
  most 4 MB (`/v1/frame`) and 256 KB (`/v1/review`).
- At most 2 frames per second across all cameras (HTTP 429 above that).
- Frames are processed in memory and never written to disk. If you decide to
  keep some, say so on the page, keep them for a short fixed time, and blur
  faces and number plates.

## Still needed from teammates

- Where the website and backend will be hosted, and the HTTPS address.
- The real list of sites: `site_id`, name, latitude/longitude, nearest Telangana
  gauge ID, and checked hotspot status. (18 reported 2026 spots are ready-made
  in the `PRESETS` list in `floodfront_live/index.html`.)
- Sensor models and units, if a water-level sensor is added later.
