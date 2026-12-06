"""castgfx.py: English P14, the character slideshow captions (issue #2; docs/re/graphics.md P14).

Third attract demo at the title (cross cycles op1.pmf, op2.pmf, slideshow): a portrait over a GLB O* background with
a caption (name, "cv: actor", 2-3 lines). Each slide is a MAP.DAT pair (header 1290 + 2k, data 1291 + 2k): header
offset table at 0x18, its last entry = upload records (12 bytes: u16 data offset in sectors, u16 flags, VRAM x, y,
w, h); data = linear 8bpp rects. The caption is two same-size rects, a soft shadow layer then the text layer, both
plain intensity (gray CLUT ramp: 0-31, 0-255 on the three PSP-only cast slides). Both are redrawn from scratch in
Liberation Sans at the same size and peak level, laid out like the JP (name, indented cv line, description).

    python -X utf8 tools/castgfx.py OUT.png     original | English, every caption (text layer over shadow, 2x)
"""
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import dat  # noqa: E402

FONT = ROOT / "fonts/LiberationSans-Regular.ttf"
FIRST = 1290
# head entry: (name, cv actor, description); the hero has no name or cv line
CAPS = {
    1290: ("", "", "Raised by Rolandia's Court Magician, a boy who cannot see his own future"),
    1292: ("Tippi", "Megumi Toyoguchi", "A sharp-tongued magical being made to keep an eye on the hero"),
    1294: ("Luise", "Rika Komatsu", "Daughter of Rolandia's Court Magician and the hero's adoptive sister"),
    1296: ("Wallace", "Tessho Genda", "A wandering warrior who holds to his convictions though he lost his eyes "
           "and sword arm"),
    1298: ("Misha", "Machiko Toyoshima", "A Magic Academy student whose one flaw is that she's a bit clumsy"),
    1300: ("Ariost", "Shinichiro Miki", "A young genius magic scholar who researches flight"),
    1302: ("Karen", "Ruri Asano", "A kind-hearted woman who uses herbal lore to save people"),
    1304: ("Xenos", "Koichi Tochika", "A master swordsman who takes dangerous mercenary work to support his "
           "sister Karen"),
    1306: ("Elliot", "Tomoko Ishimura", "A timid boy on the run from someone who wants him dead"),
    1308: ("Julian Douglas", "Chiharu Tezuka", "A swordsman striving to be an Imperial Knight, the pride of "
           "Burnstein"),
    1310: ("Ernest Lyell", "Ryotaro Okiayu", "A taciturn Imperial Knight who never loses his composure"),
    1312: ("Oscar Reeves", "Yuji Ueda", "An Imperial Knight who hides a will of steel behind a gentle smile"),
    1314: ("Amelia", "Yukari Tamura", "A bit scatterbrained, but a first-rate engineering researcher"),
    1316: ("Melfie", "Maho Tomita", "A Featherian girl who hates humans and Growsians"),
    1318: ("Justin", "Yasunori Masutani", "A gentle young man, the only one Melfie opens her heart to"),
}


def records(head):
    ro = struct.unpack_from("<9I", head, 0x18)[-1]
    return [r for r in (struct.unpack_from("<6H", head, ro + 12 * k) for k in range(8)) if r[4]]


def layers(head):
    """[(shadow byte offset, text byte offset, w, h)] in the data entry."""
    rs = records(head)
    if len(rs) == 5 and rs[1][4:] == rs[2][4:] == (176, 56):  # hero: caption pair first, GROWLANSER logo pair last
        rs = rs[:3]
    o1, _, _, _, w, h = rs[-1]
    if rs[-2][4:] != (w, h):  # Melfie: one 168x160 rect, text on top, shadow below
        return [(o1 * 2048 + w * h // 2, o1 * 2048, w, h // 2)]
    return [(rs[-2][0] * 2048, o1 * 2048, w, h)]


def font(size):
    return ImageFont.truetype(str(FONT), size)


def wrap(text, f, width):
    lines, cur = [], ""
    for word in text.split():
        t = (cur + " " + word).strip()
        if cur and f.getlength(t) > width:
            lines.append(cur)
            cur = word
        else:
            cur = t
    return lines + [cur]


def draw(name, cv, desc, w, h):
    """Text mask 0..1, laid out like the JP: name at y 6 (16 px), cv line at y 30 indented, description from y 43."""
    im = Image.new("L", (w * 4, h * 4))
    d = ImageDraw.Draw(im)
    y = 6
    if name:
        d.text((8 * 4, (y - 3) * 4), name, font=font(16 * 4), fill=255)
        cx = min(40, w - 6 - font(11).getlength("cv: " + cv))  # JP indent, less where the name is long
        d.text((cx * 4, (29 - 2) * 4), "cv: " + cv, font=font(11 * 4), fill=255)
        y = 43
    for size in (12, 11, 10):  # largest size whose wrap fits the rect
        f, pitch = font(size * 4), size + 3
        lines = wrap(desc, f, (w - 12) * 4)
        if y + pitch * len(lines) - 2 <= h:
            break
    else:
        raise ValueError(f"caption does not fit {w}x{h}: {desc!r}")
    for k, line in enumerate(lines):
        d.text((8 * 4, (y - 2 + pitch * k) * 4), line, font=f, fill=255)
    a = np.asarray(im.resize((w, h), Image.LANCZOS), np.float32) / 255
    if name:
        assert font(16).getlength(name) <= w - 12 and font(11).getlength("cv: " + cv) <= w - 14, name
    return np.clip(a, 0, 1)


def levels(head):
    """Gray level 0-31 of each index of the caption CLUT (the third, header 0x498)."""
    return np.array(struct.unpack_from("<256H", head, 0x498)) & 31


def render(mask, lv, bg):
    """(shadow, text) index arrays: levels up to the original's peak, mapped back through the CLUT."""
    inv = {}
    for i in range(255, -1, -1):
        if lv[i] >= 0:
            inv[int(lv[i])] = i
    inv[0] = bg
    peak = max(inv)

    def idx(a):
        q = np.round(a * peak).astype(int)
        return np.vectorize(lambda v: inv[min(inv, key=lambda k: abs(k - v))])(q).astype(np.uint8)
    glow = ndimage.gaussian_filter(ndimage.grey_dilation(mask, size=3), 1.2)
    return idx(np.clip(glow / max(glow.max(), 1e-6) * 1.4, 0, 1)), idx(mask)


def patch(get):
    """get(entry) -> original MAP.DAT entry bytes; returns {data entry: English bytes}."""
    out = {}
    for head, (name, cv, desc) in CAPS.items():
        b = bytearray(get(head + 1))
        lv = levels(get(head))
        for so, to, w, h in layers(get(head)):
            used = np.frombuffer(b[to:to + w * h], np.uint8)
            bg = int(np.bincount(used).argmax())  # 0, or 4 (opaque black, drawn additive) on the PSP-only slides
            lv2 = np.where(np.isin(np.arange(256), used), lv, -99)  # only indices the original layer uses
            s, t = render(draw(name, cv, desc, w, h), lv2, bg)
            b[so:so + w * h] = s.tobytes()
            b[to:to + w * h] = t.tobytes()
        out[head + 1] = bytes(b)
    return out


def preview(out, m):
    get = lambda i: dat.entry(m, i)  # noqa: E731
    new = patch(get)
    tiles = []
    for head in CAPS:
        lv = levels(get(head))
        for so, to, w, h in layers(get(head)):
            pair = []
            for b in (get(head + 1), new[head + 1]):
                s = lv[np.frombuffer(b[so:so + w * h], np.uint8).reshape(h, w)] / 31
                t = lv[np.frombuffer(b[to:to + w * h], np.uint8).reshape(h, w)] / 31
                v = 70 + t * 185 - s * 70 * (t == 0)  # text white over a dark glow on mid grey
                pair.append(Image.fromarray(np.clip(v, 0, 255).astype(np.uint8)))
            tiles.append(pair)
    W, H = max(p[0].width for p in tiles), max(p[0].height for p in tiles)
    sheet = Image.new("L", ((W * 2 + 12), (H + 4) * len(tiles)), 0)
    for k, (a, b) in enumerate(tiles):
        sheet.paste(a, (0, k * (H + 4)))
        sheet.paste(b, (W + 8, k * (H + 4)))
    sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST).save(out)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    preview(sys.argv[1], (ROOT / "work/iso/PSP_GAME/USRDIR/gr_data1/MAP.DAT").read_bytes())
