"""Configuration UX with a real local API and native WebSocket; storage is a test double."""
import asyncio
import importlib.util
import json
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright
from test_bridge import MemoryStore

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('setup_bridge', ROOT / 'bridge.py')
bridge = importlib.util.module_from_spec(spec); spec.loader.exec_module(bridge)


async def main():
    messages = []
    async def soundshow(request):
        ws = web.WebSocketResponse(); await ws.prepare(request)
        hello = await ws.receive_json(); messages.append(hello)
        if hello.get('password') != 'setup-password':
            await ws.send_json({'type':'hello_rejected', 'reason':'invalid_password'})
            await ws.close(); return ws
        await ws.send_json({'type':'hello_ok', 'features':['ping']})
        await ws.send_json({'type':'state', 'state':{'project':{'name':'Ma partie', 'categories':[]}, 'players':[]}})
        async for message in ws:
            if message.type == web.WSMsgType.TEXT:
                value = json.loads(message.data); messages.append(value)
                if value.get('type') == 'ping': await ws.send_json({'type':'pong'})
        return ws

    app = web.Application(); app.router.add_get('/ws', soundshow)
    store = MemoryStore(); native = bridge.Bridge('setup-browser-key', store=store)
    async with TestServer(app, host='127.0.0.1') as show, TestServer(bridge.create_app(native), host='127.0.0.1') as server:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                page = await browser.new_page(viewport={'width':1100, 'height':900})
                errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
                # Video signalling is irrelevant to configuring the native SoundShow connection.
                await page.route('**/peerjs.min.js', lambda route: route.fulfill(content_type='text/javascript', body='window.Peer=class {on(){} destroy(){this.destroyed=true}}'))
                await page.goto(str(server.make_url('/')) + '#key=setup-browser-key')
                await page.locator('#connect-button').wait_for(state='visible')
                for _ in range(100):
                    if await page.locator('#connect-button').is_enabled(): break
                    await asyncio.sleep(.01)
                assert not await page.locator('#address').is_visible()
                assert await page.locator('#password').is_visible()
                assert await page.locator('#remember').is_checked()
                assert not await page.locator('#share-projection').is_visible()
                await page.screenshot(path='/tmp/archives-soundshow-configuration.png', full_page=True)
                await page.locator('#server-settings summary').click()
                await page.locator('#address').fill(str(show.make_url('/')))
                await page.locator('#password').fill('setup-password')
                await page.locator('#connect-button').click()
                await page.locator('#connection').wait_for(state='hidden')
                assert store.load()['password'] == 'setup-password'
                assert await page.locator('#password').input_value() == ''
                assert 'automatique' in await page.locator('#saved-status').text_content()
                # Reload restores only safe settings, never the secret or any playback command.
                await page.reload(); await page.locator('#connection').wait_for(state='hidden')
                await page.locator('#edit-connection').click()
                assert await page.locator('#password').input_value() == ''
                await page.locator('#connect-button').click()
                await page.locator('#connection').wait_for(state='hidden')
                assert [v['type'] for v in messages] == ['hello', 'hello']
                await page.locator('#forget-connection').click()
                await page.locator('#saved-status').filter(has_text='Réglages oubliés').wait_for()
                assert store.load() is None
                assert native.status == 'connected'
                assert not await page.locator('#remember').is_checked()
                await page.locator('#password').fill('incorrect')
                await page.locator('#connect-button').click()
                await page.locator('#show-status').filter(has_text='Connexion refusée').wait_for()
                assert await page.locator('#connection').is_visible()
                assert store.load() is None
                assert not errors, errors
                await page.set_viewport_size({'width':390, 'height':844})
                assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                print('Setup: one password, advanced settings hidden, protected-store preference, reload without secret, saved reconnect without playback, forget, wrong password and mobile layout: OK')
            finally: await browser.close()


if __name__ == '__main__': asyncio.run(main())
