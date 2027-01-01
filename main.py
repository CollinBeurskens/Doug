import argparse
import base64
import html
import io
import mimetypes
import re
import urllib.request
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

parser = argparse.ArgumentParser(
    description="Generate a high-quality project banner."
)

parser.add_argument("--logo", required=True, help="Path to logo")
parser.add_argument("--text", required=True, help="Project name")
parser.add_argument("--output", default="banner", help="Output filename")
parser.add_argument("--scale", type=int, default=4, choices=range(1, 7))
parser.add_argument(
    "--keep-html",
    action="store_true",
    help="Also write the intermediate HTML file",
)

args = parser.parse_args()

logo_path = Path(args.logo).resolve()

if not logo_path.exists():
    parser.error(f"Logo not found: {logo_path}")


WIDTH = 1500
HEIGHT = 500

PADDING = 75
LOGO_HEIGHT = 350
MAX_LOGO_WIDTH = 400
GAP = 35

CACHE_DIR = Path("fonts")
CACHE_DIR.mkdir(exist_ok=True)

def file_to_data_uri(path: Path) -> str:
    mime, _ = mimetypes.guess_type(path.name)
    if mime is None:
        ext = path.suffix.lower()
        mime = {
            ".woff2": "font/woff2",
            ".woff":  "font/woff",
            ".ttf":   "font/ttf",
            ".otf":   "font/otf",
            ".png":   "image/png",
        }.get(ext, "application/octet-stream")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def bytes_to_data_uri(data: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def trim_transparent_border(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    bbox = rgba.getbbox()
    if bbox:
        rgba = rgba.crop(bbox)
    return rgba


def http_get(url: str, timeout: int = 20) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "BannerStudio"}
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


def cached_font(name: str, url: str) -> Path:
    path = CACHE_DIR / name
    if path.exists() and path.stat().st_size > 1000:
        print(f"[CACHE] {name}")
        return path
    print(f"[DOWNLOAD] {name}")
    data = http_get(url)
    if len(data) < 1000:
        raise RuntimeError(f"Invalid font file from {url}")
    path.write_bytes(data)
    print(f"[OK] {name}")
    return path

GOOGLE_SANS_CSS_URL = (
    "https://fonts.googleapis.com/css2"
    "?family=Google+Sans:ital,opsz,wght@0,17..18,400..700;1,17..18,400..700"
    "&display=swap"
)

GOOGLE_FONTS_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


def fetch_google_sans_faces() -> list[tuple[str, str, str, str]]:
    req = urllib.request.Request(GOOGLE_SANS_CSS_URL, headers=GOOGLE_FONTS_HEADERS)
    try:
        css = urllib.request.urlopen(req, timeout=20).read().decode("utf-8")
    except Exception as e:
        raise RuntimeError(f"Failed to fetch Google Fonts CSS: {e}")

    faces = []
    for match in re.finditer(
        r"/\*\s*([a-z-]+)\s*\*/\s*"
        r"@font-face\s*\{(.*?)\}",
        css,
        re.DOTALL,
    ):
        subset, body = match.group(1), match.group(2)

        if subset not in ("latin", "latin-ext"):
            continue

        def grab(prop):
            m = re.search(rf"{prop}\s*:\s*([^;]+);", body)
            return m.group(1).strip().strip("'\"") if m else None

        style = grab("font-style") or "normal"
        weight = grab("font-weight") or "400"
        src_match = re.search(r"url\((https://[^)]+\.woff2)\)", body)
        if not src_match:
            continue
        url = src_match.group(1)

        fname = f"GoogleSans-{style}-{weight.replace(' ', '-')}-{subset}.woff2"
        try:
            path = cached_font(fname, url)
        except Exception as e:
            print(f"[WARN] Skipping {fname}: {e}")
            continue
        faces.append((style, weight, subset, file_to_data_uri(path)))

    if not faces:
        raise RuntimeError(
            "Could not extract any latin @font-face blocks from Google Fonts CSS."
        )
    return faces


print("[FONT] Fetching Google Sans from Google Fonts...")
google_faces = fetch_google_sans_faces()
print(f"[FONT] Got {len(google_faces)} latin face(s):")
for style, weight, subset, _ in google_faces:
    print(f"       - {style} {weight} ({subset})")

font_face_css = "\n".join(
    f"""
@font-face {{
    font-family: "Google Sans";
    font-style: {style};
    font-weight: {weight};
    font-display: block;
    src: url("{uri}") format("woff2");
}}
"""
    for style, weight, subset, uri in google_faces
)

with Image.open(logo_path) as image:
    original_width, original_height = image.size
    trimmed = trim_transparent_border(image)

trimmed_width, trimmed_height = trimmed.size

aspect_ratio = trimmed_width / trimmed_height

logo_width = LOGO_HEIGHT * aspect_ratio
logo_height = LOGO_HEIGHT

if logo_width > MAX_LOGO_WIDTH:
    logo_width = MAX_LOGO_WIDTH
    logo_height = logo_width / aspect_ratio

logo_width = int(logo_width)
logo_height = int(logo_height)

print(f"\n[LOGO] {original_width}x{original_height} "
      f"(trimmed to {trimmed_width}x{trimmed_height})")
print(f"[BANNER] {WIDTH}x{HEIGHT}")

buf = io.BytesIO()
trimmed.save(buf, format="PNG", optimize=True)
logo_uri = "data:image/png;base64," + base64.b64encode(
    buf.getvalue()
).decode("ascii")

project_name = html.escape(args.text)

document = f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">

<style>
{font_face_css}

* {{
    margin: 0;
    padding: 0;
    box-sizing: border-box;
}}

html, body {{
    width: {WIDTH}px;
    height: {HEIGHT}px;
    overflow: hidden;
}}

body {{
    background: linear-gradient(
        120deg,
        #080808 0%,
        #050505 50%,
        #020202 100%
    );
    font-family: "Google Sans", sans-serif;
}}

.banner {{
    display: flex;
    align-items: center;
    justify-content: center;
    width: 100%;
    height: 100%;
    padding: {PADDING}px;
    gap: {GAP}px;
}}

.logo {{
    width: {logo_width}px;
    height: {logo_height}px;
    object-fit: contain;
    object-position: center;
    flex-shrink: 0;
    display: block;
}}

.content {{
    min-width: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    text-align: center;
}}

.title {{
    color: #ffffff;
    font-size: 150px;
    font-weight: 700;
    letter-spacing: -3px;
    line-height: 1.15;
    overflow-wrap: anywhere;
    word-break: normal;
    text-align: center;
    margin: 0;
}}

</style>
</head>

<body>

<div class="banner">
    <img class="logo" src="{logo_uri}" alt="">
    <div class="content">
        <h1 class="title">{project_name}</h1>
    </div>
</div>

<script>
function resizeText() {{
    const title   = document.querySelector(".title");
    const banner  = document.querySelector(".banner");
    const logo    = document.querySelector(".logo");

    const availableWidth =
        banner.clientWidth -
        logo.offsetWidth -
        {GAP} -
        ({PADDING} * 2);

    const maxHeight = banner.clientHeight - ({PADDING} * 2);

    title.style.maxWidth = Math.max(availableWidth, 0) + "px";

    const fits = (size) => {{
        title.style.fontSize = size + "px";
        return (
            title.scrollWidth  <= availableWidth &&
            title.scrollHeight <= maxHeight
        );
    }};

    let lo = 20, hi = 200, best = lo;
    for (let i = 0; i < 12 && lo <= hi; i++) {{
        const mid = (lo + hi) >> 1;
        if (fits(mid)) {{ best = mid; lo = mid + 1; }}
        else           {{ hi = mid - 1; }}
    }}

    title.style.fontSize = best + "px";
    return best;
}}

window.resizeText = resizeText;
</script>

</body>
</html>
"""

output_png = Path(f"{args.output}.png")

if args.keep_html:
    Path(f"{args.output}.html").write_text(document, encoding="utf-8")
    print("[HTML] Generated")

print("[RENDER] Generating PNG...")

with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=True,
        args=[
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-sync",
            "--disable-default-apps",
            "--disable-translate",
            "--mute-audio",
            "--hide-scrollbars",
            "--single-process",
        ],
    )

    context = browser.new_context(
        viewport={"width": WIDTH, "height": HEIGHT},
        device_scale_factor=args.scale,
    )

    page = context.new_page()

    page.set_content(document, wait_until="load")

    page.evaluate("""async () => {
        await Promise.all([
            document.fonts.load('400 100px "Google Sans"'),
            document.fonts.load('700 100px "Google Sans"'),
        ]);
        await document.fonts.ready;
    }""")

    page.evaluate("""() => {
        const img = document.querySelector('.logo');
        if (!img) return;
        if (!img.complete) {
            return new Promise((res, rej) => {
                img.addEventListener('load',  res,  {once: true});
                img.addEventListener('error', rej,  {once: true});
            });
        }
        return img.decode ? img.decode().catch(() => {}) : undefined;
    }""")

    page.evaluate(
        "() => new Promise(r => requestAnimationFrame(() => "
        "requestAnimationFrame(r)))"
    )

    page.evaluate("() => window.resizeText()")

    page.evaluate(
        "() => new Promise(r => requestAnimationFrame(() => "
        "requestAnimationFrame(r)))"
    )

    page.screenshot(
        path=str(output_png),
        full_page=False,
        animations="disabled",
    )

    page.close()
    context.close()
    browser.close()

print("\n================================")
print("       BANNER GENERATED")
print("================================")
if args.keep_html:
    print(f"HTML: {Path(f'{args.output}.html').resolve()}")
print(f"PNG:  {output_png.resolve()}")
print(f"Size: {WIDTH * args.scale}x{HEIGHT * args.scale}")
print("================================")