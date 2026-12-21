"""Run against an isolated, empty library using installed Google Chrome."""
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree
from zipfile import ZipFile
import socket

from playwright.sync_api import expect, sync_playwright
from 检查启动 import service

HERE = Path(__file__).resolve().parent


def edit(page, text):
    def saved(response):
        request = response.request
        return (request.method == 'POST' and request.post_data_json.get('action') == 'save'
                and response.status == 200)

    with page.expect_response(saved):
        page.locator('#script').fill(text)
    expect(page.locator('body')).to_contain_text('在线 · 已同步')


def check_exports(page, folder):
    form = page.locator('#form')
    for fmt in ('PDF', 'TXT', 'DOCX', 'FDX'):
        page.locator('[data-do=export]').first.click()
        form.locator('[name=format]').select_option(fmt)
        with page.expect_download() as download:
            form.locator('.primary').click()
        path = folder / ('剧本.' + fmt.lower())
        download.value.save_as(path)
        if fmt == 'PDF':
            data = path.read_bytes()
            if not data.startswith(b'%PDF-') or not data.rstrip().endswith(b'%%EOF'):
                raise ValueError('PDF 不完整')
            print('PDF 文件头和结束标记正常')
            continue
        if fmt == 'DOCX':
            with ZipFile(path) as archive:
                text = ''.join(ElementTree.fromstring(archive.read('word/document.xml')).itertext())
        elif fmt == 'FDX':
            text = ''.join(ElementTree.parse(path).getroot().itertext())
        else:
            text = path.read_text(encoding='utf-8')
        if '十一点五十' in text or any(part not in text for part in ('十一点四十五', '还有面吗？', '方姨，再拿个碗。')):
            raise ValueError(fmt + ' 未读到正确改稿')
        print(fmt, '改稿和对白一致')


def main():
    body = (HERE / '最后一碗面.md').read_text(encoding='utf-8').rstrip()
    changed = body.replace('十一点五十', '十一点四十五')
    with TemporaryDirectory() as home, sync_playwright() as pw:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        url = f'http://127.0.0.1:{port}/'
        browser = pw.chromium.launch(channel='chrome')
        context = browser.new_context()
        with service(home, port) as key:
            page = context.new_page()
            page.goto(url + '#access=' + key)
            page.locator('[data-do=create]').first.click()
            page.locator('#form [name=title]').fill('最后一碗面')
            page.locator('#form .primary').click()
            edit(page, body)
            edit(page, changed)
            page.close()
        with service(home, port):
            page = context.new_page()
            page.goto(url)
            page.locator('[data-do=open]').first.click()
            expect(page.locator('#script')).to_have_value(changed)
            print('重启后从同一网址读回改稿')
            check_exports(page, Path(home))
            page.locator('[data-do=export]').first.click()
            page.locator('#form [data-do=cancel]').last.click()
            page.reload()
            expect(page.locator('#script')).to_have_value(changed)
            print('取消导出并刷新后原稿一致')
        browser.close()


if __name__ == '__main__':
    main()
