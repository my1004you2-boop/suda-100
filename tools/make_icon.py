"""앱 아이콘(assets/suda100.ico)을 그린다: 남색 둥근 사각형 위에 탠저린 말풍선, 그 안에 '100'.

    python tools/make_icon.py   (Pillow 필요. 앱을 실행할 때는 필요 없음)

색은 디자인 토큰(talk/webui/static/css/tokens.css)의 라이트 --deep, --brand와 같다.
작은 크기(16·24px)는 숫자가 뭉개지니 말풍선 안에 점 세 개만 그린다.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "suda100.ico"
DEEP = "#22263D"      # --deep
BRAND = "#F0784B"     # --brand
SIZES = [16, 24, 32, 48, 64, 128, 256]
BIG = 1024            # 크게 그린 뒤 줄여서 가장자리를 매끄럽게
FONTS = [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]


def _font(px: int):
    for f in FONTS:
        if Path(f).exists():
            return ImageFont.truetype(f, px)
    return ImageFont.load_default()


def draw(small: bool) -> Image.Image:
    s = BIG
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.22), fill=DEEP)
    # 말풍선: 둥근 사각형 + 왼쪽 아래 꼬리
    box = (int(s * 0.14), int(s * 0.2), int(s * 0.86), int(s * 0.7))
    d.rounded_rectangle(box, radius=int(s * 0.16), fill=BRAND)
    d.polygon([(int(s * 0.26), int(s * 0.62)), (int(s * 0.44), int(s * 0.66)), (int(s * 0.22), int(s * 0.84))],
              fill=BRAND)
    cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
    if small:
        r = int(s * 0.065)
        for dx in (-0.2, 0, 0.2):
            x = cx + int(s * dx)
            d.ellipse((x - r, cy - r, x + r, cy + r), fill=DEEP)
    else:
        font = _font(int(s * 0.3))
        d.text((cx, cy), "100", font=font, fill=DEEP, anchor="mm")
    return im


def main() -> None:
    big, small = draw(False), draw(True)
    frames = [(small if n <= 24 else big).resize((n, n), Image.LANCZOS) for n in SIZES]
    OUT.parent.mkdir(exist_ok=True)
    frames[-1].save(OUT, format="ICO", sizes=[(n, n) for n in SIZES], append_images=frames[:-1])
    print("만들었어요:", OUT)


if __name__ == "__main__":
    main()
