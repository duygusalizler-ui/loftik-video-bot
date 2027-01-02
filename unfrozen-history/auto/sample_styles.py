"""Yuzsuz insan figuru tarzlari icin ornek kare: ayni sahne 6 farkli tarzda (A-F), tek bir resimde yan yana.
Kullanim: CHANNEL=unfrozen ./venv/bin/python sample_styles.py   -> ~/samples/styles.jpg"""
import os, sys
from PIL import Image, ImageDraw, ImageFont
import images

SCENE = ("three polar explorers in heavy 1915 fur coats and hoods standing on cracked sea ice, pulling a wooden lifeboat on a sledge, "
         "a wooden three-masted ship trapped in pack ice behind them, cold wide Antarctic landscape")
STYLES = {
    "A": "faceless mannequin figures: smooth featureless heads with no eyes, no nose, no mouth, matte solid cobalt blue skin and clothes, "
         "placed in a detailed realistic cinematic environment, photographic lighting, 3D render",
    "B": "people drawn as flat solid glowing yellow silhouettes with no facial features, inside a dark blue painted scene, "
         "duotone blue and yellow poster illustration, strong contrast",
    "C": "smooth faceless 3D figures like glossy vinyl toys, blank oval heads without any face, all figures bright yellow, "
         "realistic miniature diorama environment, soft studio light, tilt-shift",
    "D": "cinematic monochrome blue film still, the people are pure faceless blue-grey statues made of ice with blank smooth heads, "
         "realistic textures, dramatic light",
    "E": "minimal flat vector illustration, people as simple faceless shapes in mustard yellow, everything else in shades of navy blue, "
         "clean geometric style, documentary infographic look",
    "F": "dark cinematic oil painting, figures seen fully from the front but with smooth blank faces without features, "
         "faces left as plain warm yellow light, rest of the scene in cold blue tones",
}


ROUND2 = {
    "A1": "faceless mannequin figures with smooth featureless heads (no eyes, no nose, no mouth), matte solid cobalt blue skin and clothes, "
          "in a detailed photorealistic cinematic environment, film still, dramatic natural light",
    "A2": "faceless mannequin figures with smooth featureless heads (no eyes, no nose, no mouth), matte solid warm yellow skin and clothes, "
          "in a detailed photorealistic cinematic environment, film still, dramatic natural light",
    "D1": "cinematic film still in cold blue tones, the people are faceless statues made of frosted ice with blank smooth heads, "
          "realistic textures, dramatic light",
    "D2": "photorealistic cinematic film still, the people are faceless matte blue-grey mannequins with blank smooth heads covered in frost "
          "and snow, wearing real period clothing, moody light",
}
SCENES2 = [
    "a wooden ship tilted and crushed between huge ice blocks at dusk, crew climbing down onto the ice with crates and dogs",
    "inside a small dark canvas tent at night, two men huddled in fur sleeping bags sharing a tin cup of hot milk by a candle, close shot",
    "a tiny open wooden lifeboat with six men rowing up the side of a giant grey ocean wave in a storm",
]


def round2():
    out = os.path.expanduser("~/samples"); os.makedirs(out, exist_ok=True)
    fnt = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", 36)
    g = Image.new("RGB", (448 * 3, 256 * len(ROUND2)))
    for r, (k, st) in enumerate(ROUND2.items()):
        for c, sc in enumerate(SCENES2):
            p = os.path.join(out, f"r2_{k}_{c}.jpg")
            if not os.path.exists(p):
                print("uretiliyor:", k, c + 1, flush=True)
                images.cf(st + ". Scene: " + sc + ". No text, no letters, no watermark.", p)
            im = Image.open(p).convert("RGB").resize((448, 256))
            if c == 0:
                d = ImageDraw.Draw(im); d.rectangle((0, 0, 86, 48), fill=(0, 0, 0)); d.text((10, 4), k, fill=(255, 255, 255), font=fnt)
            g.paste(im, (c * 448, r * 256))
    g.save(os.path.join(out, "styles2.jpg"), quality=88)
    print("HAZIR:", os.path.join(out, "styles2.jpg"))


PAL_UF = ("dark cinematic matte painting, painterly brushwork, moody chiaroscuro, limited palette of icy blue, steel grey and white, "
          "with a single warm glowing ember-orange light source")
PAL_UB = ("cinematic digital painting with a moody documentary look, deep shadows, teal and warm amber lighting, glowing CRT screens "
          "and soft monitor light")
ROUND3 = {
    "U1": (PAL_UF + ", the people are faceless statues of frosted ice with blank smooth heads, no eyes, no mouth", SCENES2),
    "U2": (PAL_UF + ", the people are faceless matte mannequins with blank smooth heads covered in frost, wearing real period clothing", SCENES2),
    "B1": (PAL_UB + ", the people are faceless matte mannequins with blank smooth heads, no eyes, no mouth, wearing real period clothing",
           ["1983, a desert landfill at dusk, workers unloading crates of video game cartridges from a truck",
            "a 1990s office at night, two men leaning over a grey console prototype on a desk lit by a CRT monitor, close shot",
            "a crowded 1990s trade show hall, people around a glowing demo booth"]),
}


def round3():
    out = os.path.expanduser("~/samples"); os.makedirs(out, exist_ok=True)
    fnt = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", 36)
    g = Image.new("RGB", (448 * 3, 256 * len(ROUND3)))
    for r, (k, (st, scenes)) in enumerate(ROUND3.items()):
        for c, sc in enumerate(scenes):
            p = os.path.join(out, f"r3_{k}_{c}.jpg")
            if not os.path.exists(p):
                print("uretiliyor:", k, c + 1, flush=True)
                images.cf(st + ". Scene: " + sc + ". No text, no letters, no logos, no watermark.", p)
            im = Image.open(p).convert("RGB").resize((448, 256))
            if c == 0:
                d = ImageDraw.Draw(im); d.rectangle((0, 0, 86, 48), fill=(0, 0, 0)); d.text((10, 4), k, fill=(255, 255, 255), font=fnt)
            g.paste(im, (c * 448, r * 256))
    g.save(os.path.join(out, "styles3.jpg"), quality=88)
    print("HAZIR:", os.path.join(out, "styles3.jpg"))


PUPPET = {
    "P1": "stop-motion diorama film still: the people are hand-carved painted wooden marionette puppets with visible wood grain, "
          "carved wooden faces with simple stylized features, jointed wooden hands, real stitched fabric and wool clothing; "
          "miniature handmade set with real snow, warm golden cinematic light, shallow depth of field, highly detailed",
    "P2": "stop-motion diorama film still: the people are hand-carved painted wooden marionette puppets with visible wood grain, "
          "carved wooden faces with simple stylized features, jointed wooden hands, real stitched fabric and fur clothing; "
          "miniature handmade winter set, cold icy blue and steel grey light with one warm ember-orange lantern glow, highly detailed",
    "P3": "stop-motion diorama film still: the people are carved wooden puppets with frost on their painted wooden faces and caps, "
          "big expressive carved eyes and moustaches like folk-art figurines, jointed wooden hands, heavy wool and fur period clothing; "
          "miniature set, blowing snow, moody blue night light with a warm orange lantern, highly detailed",
}
PUPPET2 = {
    "R1": "cinematic stop-motion film still, close-up: a life-size hand-carved wooden puppet with realistic adult proportions, finely carved "
          "wooden face with deep wood grain, weathered painted skin tones, carved wrinkles, tired serious expression, no smile, glass-like eyes; "
          "jointed wooden fingers; real stitched wool, canvas and fur clothing with frost on it; detailed miniature set, "
          "cold icy blue light with one warm ember-orange lantern or candle glow, shallow depth of field, dramatic and grim mood",
    "R2": "cinematic stop-motion film still, medium shot: hand-carved wooden marionette figures with realistic adult proportions, "
          "detailed carved faces with strong cheekbones, moustaches and beards carved in wood, serious determined expressions, "
          "visible wood grain and chipped paint; real fabric and fur period clothing dusted with snow; realistic handmade miniature landscape, "
          "steel grey and icy blue palette, single warm orange light, film grain",
    "R3": "dark cinematic stop-motion still, wide shot: carved and painted wooden puppets with realistic adult proportions and solemn faces, "
          "rough hand-carved wood texture, frost and ice on wooden faces and fur hoods; vast detailed miniature winter set with real snow and "
          "blowing powder, deep blue night light, one warm lantern glow, epic and lonely mood",
}
PSCENES = [
    "a polar explorer in a 1915 fur parka inside a small canvas tent at night, holding a tin cup by a candle, close medium shot",
    "a 1925 Alaska dog musher on a wooden sled pulled by husky dogs across frozen sea ice under a pale sky, wide shot",
    "an 1888 prairie schoolteacher in a long wool coat leading three small children holding a rope through a snowstorm toward a farmhouse",
]


def round_puppet(styles=None, tag="puppet"):
    """Tahta kukla (stop-motion) tarzi denemesi: 3 tarz x 3 sahne, tek resim + Telegram'a gonderilir (bedava Cloudflare kotasi)."""
    out = os.path.expanduser("~/samples"); os.makedirs(out, exist_ok=True)
    fnt = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34)
    g = Image.new("RGB", (448 * 3, 256 * 3))
    for r, (k, st) in enumerate((styles or PUPPET).items()):
        for c, sc in enumerate(PSCENES):
            p = os.path.join(out, f"{tag}_{k}_{c}.jpg")
            if not os.path.exists(p):
                print("uretiliyor:", k, c, flush=True)
                images.cf(st + ". Scene: " + sc + ". No text, no letters, no watermark, no modern objects.", p)
            im = Image.open(p).convert("RGB").resize((448, 256))
            if c == 0:
                d = ImageDraw.Draw(im); d.rectangle((0, 0, 70, 44), fill=(0, 0, 0)); d.text((8, 4), k, fill=(255, 255, 255), font=fnt)
            g.paste(im, (c * 448, r * 256))
    dst = os.path.join(out, f"{tag}.jpg")
    g.save(dst, quality=90)
    print("HAZIR:", dst)
    try:
        import review
        with open(dst, "rb") as f:
            review.api("sendDocument", {"chat_id": review.E("TELEGRAM_CHAT_ID"), "caption": "Tahta kukla tarzı denemesi (" + "/".join((styles or PUPPET)) + ")"}, {"document": f})
        print("Telegram'a gonderildi")
    except Exception as e:
        print("Telegram'a gonderilemedi:", e)


def main():
    out = os.path.expanduser("~/samples"); os.makedirs(out, exist_ok=True)
    tiles = []
    for k, st in STYLES.items():
        p = os.path.join(out, f"style_{k}.jpg")
        if not os.path.exists(p):
            print("uretiliyor:", k, flush=True)
            images.cf(st + ". Scene: " + SCENE + ". No text, no letters, no watermark.", p)
        im = Image.open(p).convert("RGB").resize((672, 384))
        d = ImageDraw.Draw(im)
        d.rectangle((0, 0, 70, 60), fill=(0, 0, 0))
        d.text((18, 6), k, fill=(255, 255, 255), font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", 44))
        tiles.append(im)
    g = Image.new("RGB", (672 * 2, 384 * 3))
    for i, t in enumerate(tiles):
        g.paste(t, ((i % 2) * 672, (i // 2) * 384))
    g.save(os.path.join(out, "styles.jpg"), quality=88)
    print("HAZIR:", os.path.join(out, "styles.jpg"))


if __name__ == "__main__":
    round_puppet(PUPPET2, "puppet2") if "kukla2" in sys.argv[1:] else round_puppet() if "kukla" in sys.argv[1:] else round3() if "3" in sys.argv[1:] else round2() if "2" in sys.argv[1:] else main()
