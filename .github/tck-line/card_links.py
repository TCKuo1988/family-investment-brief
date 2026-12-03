"""Upload cards to the Cloudflare Worker or prepare expiring LINE image URLs."""
import argparse
from datetime import date
import hashlib
import hmac
import os
from pathlib import Path
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from build import prepare_batches


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('upload', 'links'))
    parser.add_argument('directory', type=Path)
    parser.add_argument('edition', type=date.fromisoformat)
    parser.add_argument('run', type=int)
    args = parser.parse_args()
    origin = os.environ['TCK_CARD_ORIGIN'].rstrip('/')
    parts = urlsplit(origin)
    if (parts.scheme != 'https' or not parts.hostname or not parts.hostname.endswith('.workers.dev')
            or parts.username or parts.path or parts.query or parts.fragment):
        parser.error('TCK_CARD_ORIGIN 必須是 HTTPS workers.dev 網址')
    expires = int(time.time()) + 23 * 3600
    urls = []
    for index in range(1, 7):
        name = f'{index:02d}.png'
        path = f'/cards/{args.edition}/{args.run}/{name}'
        if args.mode == 'upload':
            token = os.environ['CARD_UPLOAD_KEY']
            request = Request(origin + path, data=(args.directory / name).read_bytes(), method='PUT',
                              headers={'Authorization': f'Bearer {token}', 'Content-Type': 'image/png'})
            with urlopen(request, timeout=20) as response:
                if response.status != 204:
                    parser.exit(1, f'圖卡 {index} 上傳失敗\n')
        else:
            key = os.environ['CARD_SIGNING_KEY'].strip().encode()
            if not key:
                parser.error('原專案缺少 CARD_SIGNING_KEY')
            signature = hmac.new(key, f'{path}\n{expires}'.encode(), hashlib.sha256).hexdigest()
            urls.append(f'{origin}{path}?expires={expires}&signature={signature}')
    if urls:
        prepare_batches(args.directory, urls)


if __name__ == '__main__':
    main()
