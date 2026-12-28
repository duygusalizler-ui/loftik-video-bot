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
    main()
