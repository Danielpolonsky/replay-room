"""Launch a private offline copy in your default browser. No HTTP server."""
import json
import re
import webbrowser
from base64 import b64encode
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"


def build():
    if not (DIST / "lab.json").exists() or not (DIST / "data.json").exists():
        from engine.export import export
        export(DIST)
    index = (DIST / "index.html").read_text(encoding="utf-8")
    assets = {p.relative_to(DIST).as_posix(): json.loads(p.read_text(encoding="utf-8"))
              for p in DIST.rglob("*.json")}
    bundle = json.dumps(assets, ensure_ascii=True, separators=(",", ":")).replace("<", "\\u003c")
    index = re.sub(r'<link rel="stylesheet" href="([^"]+)">',
                   lambda m: "<style>" + (DIST / m[1]).read_text(encoding="utf-8") + "</style>", index)
    logo = "data:image/svg+xml;base64,"+b64encode((DIST / "mark.svg").read_bytes()).decode("ascii")
    def inline(match):
        js = (DIST / match[1]).read_text(encoding="utf-8")
        if match[1] == "app.js":
            js = re.sub(r"const loadJSON=async path=>.*?;\n",
                        "const loadJSON = async path => offlineAssets[path];\n", js)
        return "<script>\n" + js.replace("</script>", r"<\/script>") + "\n</script>"
    scripts = "".join(inline(m) for m in re.finditer(r'<script defer src="([^"]+)"></script>',index))
    index = re.sub(r'<script defer src="([^"]+)"></script>', "", index)
    doc = index.replace("</body>", "<script>const offlineAssets="+bundle+"</script>"+scripts+"</body>")
    for name, mime in [("runs.csv","text/csv"),("summary.json","application/json")]:
        url = "data:"+mime+";base64,"+b64encode((DIST/name).read_bytes()).decode("ascii")
        doc = doc.replace(f'href="{name}" download',f'href="{url}" download="{name}"')
    dest = ROOT / ".offline" / "ReplayRoom.html"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(doc.replace("mark.svg",logo), encoding="utf-8")
    return dest


if __name__ == "__main__":
    target = build()
    print("Opening",target)
    webbrowser.open(target.as_uri())

