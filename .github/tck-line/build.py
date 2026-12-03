"""Render a daily Codex brief and prepare two LINE Messaging API batches."""
import argparse
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageDraw, ImageFont

LABELS = ('市場解讀', '總經與政策', '台股與 006208', '訂閱文章', 'Podcast 重點', '個股與家庭投資')
TOKENS = re.compile(r"[A-Za-z0-9]+(?:[./:–+%-][A-Za-z0-9]+)*%?|[^\n]")


def font(size, bold=False):
    style = 'Bold' if bold else 'Regular'
    return ImageFont.truetype(f'/usr/share/fonts/opentype/noto/NotoSansCJK-{style}.ttc', size, index=3)


def wrap(draw, value, face, width):
    lines = []
    for paragraph in value.splitlines():
        line = ''
        for token in TOKENS.findall(paragraph):
            if line and draw.textlength(line + token, font=face) > width and token not in '，。；、！？':
                lines.append(line.rstrip())
                line = ''
            line += token if line else token.lstrip()
        if line.strip():
            lines.append(line.rstrip())
    return lines


def render(day, index, card):
    label, title, sections = card
    image = Image.new('RGB', (900, 1380), '#EFF8F6')
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 900, 10), fill='#109C8D')
    draw.text((57, 42), 'TCK 台美股晨報', font=font(29, True), fill='#12353C')
    draw.text((840, 45), f'{day:%Y/%m/%d}    {index:02d} / 06', font=font(24), fill='#466268', anchor='ra')
    draw.line((57, 96, 843, 96), fill='#BBDAD4', width=2)
    draw.text((57, 120), label, font=font(48, True), fill='#00695E')
    y = 202
    for line in wrap(draw, title, font(40, True), 785):
        draw.text((57, y), line, font=font(40, True), fill='#102F3B')
        y += 58
    y += 18
    for heading, body in sections:
        heading_lines = wrap(draw, heading, font(30, True), 722)
        body_lines = wrap(draw, body, font(36), 722)
        height = 39 + 39 * len(heading_lines) + 51 * len(body_lines)
        if y + height >= 1310:
            raise ValueError(f'{label}內容超出版面，請依小標分段精簡後重建')
        draw.rounded_rectangle((57, y, 843, y + height), radius=23, fill='#FFFFFF', outline='#DAEBE7', width=2)
        for row, line in enumerate(heading_lines):
            draw.text((85, y + 17 + 39 * row), line, font=font(30, True), fill='#087C70')
        for row, line in enumerate(body_lines):
            draw.text((85, y + 27 + 39 * len(heading_lines) + 51 * row), line, font=font(36), fill='#173B45')
        y += height + 17
    draw.line((57, 1315, 843, 1315), fill='#BBDAD4', width=2)
    draw.text((57, 1328), '完整分析、來源與節目時間點見 Codex 對話', font=font(22), fill='#466268')
    return image


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('brief', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--image-base-url', help='HTTPS 目錄網址，指向放置當日圖卡的路徑')
    args = parser.parse_args()
    brief = json.loads(args.brief.read_text(encoding='utf-8'))
    day = date.fromisoformat(brief['date'])
    cards = brief['cards']
    if tuple(card[0] for card in cards) != LABELS:
        parser.error('晨報須依既定順序包含六個分類')
    urls = []
    if args.image_base_url:
        base = urlsplit(args.image_base_url)
        if base.scheme != 'https' or not base.hostname or base.username or base.query or base.fragment:
            parser.error('圖卡目錄須為不含帳密、查詢字串或片段的 HTTPS 網址')
        urls = [f"{args.image_base_url.rstrip('/')}/{index:02d}.png" for index in range(1, 7)]
        if any(len(url) > 2000 or not url.isascii() or any(ch.isspace() for ch in url) for url in urls):
            parser.error('圖卡網址須為有效的 ASCII URL，長度上限 2000 字元')

    images = [render(day, index, card) for index, card in enumerate(cards, 1)]
    args.output.mkdir(parents=True, exist_ok=False)
    for index, image in enumerate(images, 1):
        image.save(args.output / f'{index:02d}.png', optimize=True)
    if urls:
        prepare_batches(args.output, urls)


def prepare_batches(directory, urls):
    messages = [{'type': 'image', 'originalContentUrl': url, 'previewImageUrl': url} for url in urls]
    for index, batch in enumerate((messages[:3], messages[3:]), 1):
        path = directory / f'line-batch-{index}.json'
        path.touch(mode=0o600)
        with path.open('w', encoding='utf-8') as output:
            json.dump({'messages': batch}, output, indent=2)
            output.write('\n')


if __name__ == '__main__':
    main()
