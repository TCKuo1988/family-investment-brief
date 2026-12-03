"""Prepare a LINE push preview or submit it to one configured destination."""
import argparse
import json
import os
import subprocess
from datetime import date
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid5

ENDPOINT = 'https://api.line.me/v2/bot/message/push'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--date', required=True, type=date.fromisoformat, help='晨報日期 YYYY-MM-DD，供 LINE 重試去重')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--send', action='store_true')
    mode.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    batches = [
        json.loads((args.directory / f'line-batch-{index}.json').read_text(encoding='utf-8'))['messages']
        for index in (1, 2)
    ]
    if any(len(batch) != 3 for batch in batches):
        parser.error('每批須包含三張圖卡')
    if not (args.send or args.verify):
        print(json.dumps(batches, indent=2))
        return

    recipient = os.environ.get('LINE_RECIPIENT_ID', '').strip() or os.environ.get('LINE_GROUP_ID', '').strip()
    token = os.environ.get('LINE_CHANNEL_ACCESS_TOKEN', '').strip()
    if args.send and (not recipient or not token):
        parser.error('須設定 LINE_CHANNEL_ACCESS_TOKEN 及 LINE_GROUP_ID（或 LINE_RECIPIENT_ID）')
    checked_urls = set()
    for batch in batches:
        for message in batch:
            for key, size_limit in (('previewImageUrl', 1024 * 1024), ('originalContentUrl', 10 * 1024 * 1024)):
                url = message[key]
                if url in checked_urls:
                    continue
                parts = urlsplit(url)
                if parts.scheme != 'https' or not parts.hostname or parts.hostname.endswith('.invalid') or parts.username:
                    parser.error('正式發送須使用 LINE 可存取的 HTTPS 圖片網址')
                result = subprocess.run(
                    ['curl', '--silent', '--show-error', '--max-time', '15', '--max-filesize',
                     str(size_limit), '--proto', '=https', '--config', '-', '--output', os.devnull,
                     '--write-out', '%{http_code} %{content_type}'],
                    input=f'url = "{url}"\n', text=True, capture_output=True,
                )
                status, _, content_type = result.stdout.partition(' ')
                if result.returncode or status != '200':
                    if args.verify:
                        unsigned = url.split('?', 1)[0]
                        for label, candidate in (
                            ('未簽署', unsigned),
                            ('以測試簽章簽署', url.rsplit('=', 1)[0] + '=' + '0' * 64),
                        ):
                            probe = subprocess.run(
                                ['curl', '--silent', '--max-time', '12', '--config', '-',
                                 '--output', os.devnull, '--write-out', '%{http_code} %{size_download}'],
                                input=f'url = "{candidate}"\n', text=True, capture_output=True,
                            )
                            print(f'{label}：{probe.stdout}')
                    parser.error(f'圖卡無法讀取（HTTP {status or "未知"}，Content-Type {content_type or "空"}）')
                if content_type.split(';', 1)[0] not in ('image/png', 'image/jpeg'):
                    parser.error('圖卡網址須回傳 PNG 或 JPEG')
                checked_urls.add(url)

    if args.verify:
        print(f'六張圖卡的限時網址均可讀取（{len(checked_urls)} 個網址）')
        return

    for index, messages in enumerate(batches, 1):
        retry_key = str(uuid5(NAMESPACE_URL, f'tck-line/{recipient}/{args.date}/{index}'))
        request = Request(
            ENDPOINT,
            data=json.dumps({'to': recipient, 'messages': messages}).encode('utf-8'),
            headers={
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/json',
                'X-Line-Retry-Key': retry_key,
            },
            method='POST',
        )
        try:
            with urlopen(request, timeout=20) as response:
                print(f'第 {index} 批 LINE 已接受（HTTP {response.status}）')
        except HTTPError as error:
            if error.code == 409 and error.headers.get('x-line-accepted-request-id'):
                print(f'第 {index} 批 LINE 已接受過')
                continue
            parser.exit(1, f'第 {index} 批失敗（HTTP {error.code}）\n')
        except (URLError, TimeoutError):
            parser.exit(1, f'第 {index} 批連線失敗，可用同一日期與收件對象重試\n')


if __name__ == '__main__':
    main()
