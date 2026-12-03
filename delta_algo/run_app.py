"""Start the algo dashboard:  python run_app.py
First run creates .env with a random dashboard password (printed below)."""
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV = ROOT / ".env"


def first_run():
    if ENV.exists():
        return None
    pw = secrets.token_urlsafe(12)
    text = (ROOT / ".env.example").read_text(encoding="utf-8").replace("DASHBOARD_PASSWORD=change-me", f"DASHBOARD_PASSWORD={pw}")
    ENV.write_text(text, encoding="utf-8")
    return pw


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    pw = first_run()
    from dotenv import load_dotenv
    load_dotenv(ENV)
    host = os.environ.get("APP_HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(os.environ.get("APP_PORT", "8800") or 8800)
    if not os.environ.get("DASHBOARD_PASSWORD", "").strip() or os.environ["DASHBOARD_PASSWORD"].strip() == "change-me":
        sys.exit("Set DASHBOARD_PASSWORD in .env first.")
    if host not in ("127.0.0.1", "localhost"):
        print(f"WARNING: dashboard is reachable from other machines on {host}. Use only behind HTTPS/VPN.")
    print("=" * 64)
    print(f" Dashboard:  http://{host}:{port}")
    if pw:
        print(f" First run – dashboard password: {pw}")
        print(f" (saved in {ENV}; change it there any time)")
    else:
        print(f" Password:   DASHBOARD_PASSWORD in {ENV}")
    print(" Stop with Ctrl+C. Open positions keep their SL/TP on Delta.")
    print("=" * 64, flush=True)
    import uvicorn
    uvicorn.run("web.app:app", host=host, port=port, log_level="warning")
