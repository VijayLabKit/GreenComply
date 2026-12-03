import os
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "")

JWT_SECRET = os.getenv("JWT_SECRET", "dev-secret-change-me")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "1440"))

# Origins always allowed, in addition to whatever CORS_ORIGINS provides.
# The deployed frontend must work even if the env var on the hosting service
# is stale (Render dashboard edits are easy to forget after a new deploy).
# Local dev is opened from either hostname — browsers send the origin exactly
# as typed, so both loopback forms must be present or the preflight is rejected
# and the UI shows a generic "login failed".
KNOWN_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "https://green-comply-coral.vercel.app",
]

# Any loopback origin, whatever port the local dev server picks. Browsers send
# the origin exactly as typed, so a regex avoids the classic "login failed"
# preflight rejection when Vite shifts ports or you open 127.0.0.1 instead of
# localhost. Non-loopback origins must still be listed explicitly.
LOOPBACK_ORIGIN_REGEX = r"^http://(localhost|127\.0\.0\.1|\[::1\])(:\d+)?$"

CORS_ORIGINS = list(dict.fromkeys(
    KNOWN_ORIGINS + [
        o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()
    ]
))

# True once real Supabase credentials are supplied. Until then, the API
# serves realistic seeded demo data from memory so the product can be
# demoed end-to-end with zero external setup.
SUPABASE_CONFIGURED = bool(SUPABASE_URL and SUPABASE_KEY)
