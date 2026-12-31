"""Makes GPS copies of the demo photos: each gets a camera position (Vazirabad, Nanded) and the time of this run,
inside the file and printed on the picture as a GPS camera does.
The site accepts an uploaded photo only if it was taken in the last 24 hours, so run this again on the demo day:

    apps/api/.venv/Scripts/python demo_photos/make_gps_photos.py
"""
import datetime as dt
import pathlib

from PIL import Image, ImageDraw, ImageFont

HERE = pathlib.Path(__file__).parent
OUT = HERE / "gps"
LAT, LON = 19.152789, 77.321046


def dms(value: float):
    d = int(value); m = int((value - d) * 60); s = round(((value - d) * 60 - m) * 60, 4)
    return (float(d), float(m), s)


PLACE = "Vazirabad, Nanded, Maharashtra, India"


def stamped(picture: Image.Image, when: dt.datetime) -> Image.Image:
    """The picture with a GPS-camera style stamp printed across its lower edge."""
    picture = picture.convert("RGBA")
    size = max(14, picture.width // 40)
    lines = [(PLACE, size + 4), (f"Lat {LAT:.6f}   Long {LON:.6f}", size), (when.strftime("%d/%m/%Y %I:%M %p") + " GMT+05:30", size)]
    fonts = [ImageFont.load_default(size=s) for _, s in lines]
    pad, gap = size, size // 3
    height = 2 * pad + sum(f.getbbox(t)[3] for f, (t, _) in zip(fonts, lines)) + gap * (len(lines) - 1)
    shade = Image.new("RGBA", picture.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(shade)
    draw.rectangle([0, picture.height - height, picture.width, picture.height], fill=(0, 0, 0, 150))
    y = picture.height - height + pad
    for font, (text, _) in zip(fonts, lines):
        draw.text((pad, y), text, font=font, fill=(255, 255, 255, 255))
        y += font.getbbox(text)[3] + gap
    return Image.alpha_composite(picture, shade).convert("RGB")


OUT.mkdir(exist_ok=True)
moment = dt.datetime.now()
now = moment.strftime("%Y:%m:%d %H:%M:%S")  # the camera's local time
for source in sorted(HERE.glob("Photo_*.jpg")):
    exif = Image.Exif()
    exif[0x0132] = now
    exif.get_ifd(0x8769)[0x9003] = now
    exif.get_ifd(0x8825).update({1: "N", 2: dms(LAT), 3: "E", 4: dms(LON)})
    target = OUT / source.name.replace("Photo_", "GPS_Photo_")
    stamped(Image.open(source), moment).save(target, "JPEG", quality=92, exif=exif)
    print(target.name, "| taken", now)
