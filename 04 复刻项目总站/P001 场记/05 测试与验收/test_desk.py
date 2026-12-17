"""Run with python3 test_desk.py. Isolated Chrome profile, synthetic scripts only."""
import subprocess,sys,tempfile,socket,time,urllib.request,json
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]/'04 程序源码'
def check(t,tmp):
    errors=[]
    t.on('pageerror', lambda e: errors.append(str(e)))
    t.on('dialog',lambda d:d.accept())
    t.set_default_timeout(4000)
    t.goto(url)
    def click(name):t.get_by_role('button',name=name,exact=True).click()
    def edit(value):
        click('定向改写')
        t.fill('#value',value)
        t.click('#ok')
        click('应用改动')
    def export(k):
        t.click('#export')
        with t.expect_download() as info: t.locator('[data-op=download][data-arg="'+k+'"]').click()
        p=tmp/info.value.suggested_filename
        info.value.save_as(p)
        return p
    def load(p):
        click('导入')
        t.set_input_files('#file',str(p))
        t.wait_for_function("document.querySelector('#info').textContent.length>0")
        click('打开项目')
    assert '3 处关联 · 1 个镜头' in t.inner_text('#refs')
    assert '悬念' in t.inner_text('#refs')
    base=export('原稿').read_bytes()
    edit('季禾将一封信放在长椅上。')
    click('分镜')
    assert '请复审' in t.inner_text('#paper')
    click('改动')
    assert t.locator('[data-op=review]').count()==3
    t.locator('[data-op=review]').nth(1).click()
    click('保留悬念')
    assert t.locator('[data-op=review]').all_text_contents()==['待复核','保留悬念','待复核']
    assert '保留悬念' in export('交接表').read_text()
    t.reload()
    click('↶ 撤销')
    assert export('当前剧本').read_bytes()==base
    click('分镜')
    assert '请复审' not in t.inner_text('#paper')
    print('PASS 引用、局部复核、分镜、持久化、交接、撤销')
    old='柳清：红印仍在。'
    text='\r\n'.join(f'第{i}场 灯下\r\n'+(old if i in (1,60,100) else '风吹过窗台。')+'\r\n' for i in range(1,101))
    p=tmp/'长剧.txt';p.write_bytes(text.encode())
    load(p)
    assert t.locator('#scenes button').count()==100
    t.fill('#search','第60场')
    t.locator('#scenes button').click()
    t.locator('.line').first.click()
    t.fill('#term','红印')
    assert '2 处关联' in t.inner_text('#refs')
    click('标注场记')
    t.select_option('#type',label='角色自述')
    t.fill('#value','自述，未验证')
    click('确认')
    edit('柳清：印已毁。')
    assert '来源已变' in t.inner_text('#tools')
    expected=text.replace('第60场 灯下\r\n'+old,'第60场 灯下\r\n柳清：印已毁。')
    assert export('当前剧本').read_bytes()==expected.encode()
    assert export('原稿').read_bytes()==text.encode()
    click('分镜');click('＋ 为选中行添加镜头')
    t.fill('#value','近景 · 指尖');click('确认')
    snap=export('完整项目')
    click('打开示例剧本');load(snap)
    click('分镜');assert '近景 · 指尖' in t.inner_text('#paper')
    assert export('当前剧本').read_bytes()==expected.encode()
    print('PASS 100 场，重复台词只改第 60 场，CRLF、空行、场记与分镜分离')
    click('导入');t.fill('#source','第1集 海边\n陈谷：接下来叫我灰雀。\n第2集 小楼\n阿佑：灰雀到门口了。\n第3集 楼上\n窗帘后的人悄悄放下望远镜。')
    click('打开项目')
    for a,b in [(2,4),(4,6),(6,2)]:
        t.locator('#scenes button').nth(a//2-1).click()
        t.locator('.line').first.click()
        click('管理下游引用')
        t.fill('#dest',str(b))
        click('绑定引用')
    t.reload()
    t.locator('.line').first.click()
    t.fill('#term','陈谷')
    assert '直接引用' in t.inner_text('#refs') and '间接引用' in t.inner_text('#refs')
    assert t.locator('#refs [data-op=jump]').count()==2
    edit('陈谷：接下来叫我竹叶。')
    click('改动')
    assert t.locator('[data-op=review]').count()==2
    print('PASS 跨集别名、无共同词的间接引用、循环去重')
    click('导入');t.fill('#source','夜色很深。\n阿京：走吧。')
    assert '未识别场次' in t.inner_text('#info')
    click('打开项目')
    click('＋ 续写本场');t.fill('#value','车开远了。');click('确认')
    assert export('当前剧本').read_text().endswith('车开远了。')
    click('助手');assert t.locator('#action option').count()==20
    t.select_option('#action','11')
    if '--model' in sys.argv:
        before=export('当前剧本').read_bytes()
        click('生成建议')
        t.wait_for_selector('#paper pre',timeout=110000)
        assert t.inner_text('#paper pre').strip()
        assert before==export('当前剧本').read_bytes()
        print('PASS 本机模型返回独立草稿',t.inner_text('#paper pre')[:55])
    t.set_viewport_size({'width':390,'height':844})
    assert t.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert not errors,errors
    print('PASS 零场、续写、20 个任务入口、窄屏无横向溢出')
if __name__=='__main__':
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));port=s.getsockname()[1]
    url=f'http://127.0.0.1:{port}/'
    server=subprocess.Popen([sys.executable,str(ROOT/'server.py'),str(port)])
    try:
        with sync_playwright() as pw,tempfile.TemporaryDirectory() as td:
            browser=pw.chromium.launch(channel='chrome')
            check(browser.new_page(),Path(td))
            browser.close()
    finally:
        server.terminate();server.wait()
