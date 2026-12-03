"""Step 4: inline web/engine.js and results/inr/candidates.json into the self-contained btc_strategy.html."""
from core.paths import WEB, CANDIDATES, HTML_OUT

if __name__ == "__main__":
    tpl = (WEB / "template.html").read_text(encoding="utf-8")
    engine = (WEB / "engine.js").read_text(encoding="utf-8")
    data = CANDIDATES.read_text(encoding="utf-8")
    html = tpl.replace("/*__ENGINE__*/", engine).replace("/*__DATA__*/", data)
    HTML_OUT.write_text(html, encoding="utf-8")
    print("wrote", HTML_OUT, f"{len(html) / 1024:.0f} KB")
