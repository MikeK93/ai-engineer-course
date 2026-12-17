import re
from pathlib import Path
from html.parser import HTMLParser

screens = sorted(Path("_sketch_screens").glob("*.html"))

class Outline(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth = 0
        self.lines = []
        self.skip = 0
        self.capture_text = []
        self.in_style = False
        self.styles = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "svg", "path"):
            if tag == "style":
                self.in_style = True
            else:
                self.skip += 1
            return
        if self.skip:
            return
        ad = dict(attrs)
        interesting = []
        for k in ("class", "id", "href", "type", "placeholder", "aria-label", "role"):
            if k in ad and ad[k]:
                val = ad[k]
                if len(val) > 180:
                    val = val[:180] + "…"
                interesting.append(f'{k}="{val}"')
        indent = "  " * min(self.depth, 12)
        self.lines.append(f"{indent}<{tag} {' '.join(interesting)}>".rstrip())
        self.depth += 1

    def handle_endtag(self, tag):
        if tag == "style" and self.in_style:
            self.in_style = False
            return
        if tag in ("script", "svg", "path") or (self.skip and tag != "style"):
            if self.skip:
                self.skip -= 1
            return
        if self.skip:
            return
        self.depth = max(0, self.depth - 1)

    def handle_data(self, data):
        if self.in_style:
            self.styles.append(data)
            return
        if self.skip:
            return
        text = " ".join(data.split())
        if not text:
            return
        if len(text) > 140:
            text = text[:140] + "…"
        indent = "  " * min(self.depth, 12)
        self.lines.append(f"{indent}{text}")

out = Path("_sketch_outlines")
out.mkdir(exist_ok=True)
for screen in screens:
    html = screen.read_text(encoding="utf-8")
    parser = Outline()
    parser.feed(html)
    body = "\n".join(parser.lines)
    css = "\n".join(parser.styles)
    (out / (screen.stem + ".txt")).write_text(body, encoding="utf-8")
    (out / (screen.stem + ".css")).write_text(css, encoding="utf-8")
    print(screen.name, "outline", len(parser.lines), "css", len(css))
