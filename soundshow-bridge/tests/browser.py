"""Real Chromium/WebRTC journey; local signalling and a fake SoundShow only."""
import asyncio
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright
from improvisation import exercise as exercise_improvisation

BASE=Path(__file__).resolve().parents[1]
REPO=BASE.parent
spec=importlib.util.spec_from_file_location('bridge',BASE/'bridge.py')
bridge=importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


async def wait_expression(page, expression, timeout=20000):
    # Playwright's wait_for_function uses eval(), which our production CSP rejects.
    # Evaluate the predicate via the debugger without weakening that CSP.
    deadline=time.monotonic()+timeout/1000
    while time.monotonic()<deadline:
        if await page.evaluate(expression):return
        await asyncio.sleep(.05)
    raise AssertionError('Browser condition did not become true: '+expression)


async def assert_audible(page):
    allow=page.get_by_role('button',name='Autoriser l’image et le son',exact=True)
    if await allow.is_visible():await allow.click()
    peak=await page.evaluate('''async()=>{
        const context=new AudioContext();await context.resume();
        try{
            const source=context.createMediaStreamSource(document.querySelector('video').srcObject);
            const analyser=context.createAnalyser();source.connect(analyser);
            const data=new Float32Array(analyser.fftSize);let peak=0;
            for(let attempt=0;attempt<30&&peak<=.001;attempt++){
                await new Promise(resolve=>setTimeout(resolve,100));
                analyser.getFloatTimeDomainData(data);peak=Math.max(...data.map(Math.abs));
            }
            return peak;
        }finally{await context.close();}
    }''')
    assert peak>.001, f'The real received audio is silent: {peak}'


class FakeShow:
    def __init__(self):
        self.sockets=set()
        self.commands=[]
        self.state={'project':{'name':'Premier essai','categories':[{'playables':[
            {'id':'movie','name':'Vidéo de test','kind':'video'},
            {'id':'rain','name':'Pluie','kind':'sound'}]}]},'players':[]}

    async def websocket(self,request):
        ws=web.WebSocketResponse();await ws.prepare(request)
        hello=await ws.receive_json();self.commands.append(hello)
        assert hello['type']=='hello' and hello['version']==2
        self.sockets.add(ws)
        await ws.send_json({'type':'hello_ok','features':['runtime_snapshots']})
        await ws.send_json({'type':'state','state':self.state})
        try:
            async for message in ws:
                if message.type!=web.WSMsgType.TEXT:continue
                data=json.loads(message.data);self.commands.append(data)
                if data['type']=='request_state':
                    # Like SoundShow, report an advancing position.
                    if self.state['players'] and self.state['players'][0]['is_playing']:
                        self.state['players'][0]['position_seconds']+=2
                    await ws.send_json({'type':'state','state':self.state})
        finally:self.sockets.discard(ws)
        return ws

    async def emit(self,playing=True,position=0,volume=100,stop=False,loop=False):
        self.state['players']=[] if stop else [{'id':'runtime-movie','kind':'video','source_playable_id':'movie',
            'is_playing':playing,'position_seconds':position,'volume_percent':volume,'loop_enabled':loop}]
        for ws in self.sockets:
            await ws.send_json({'type':'players_snapshot','players':self.state['players']})


def add_signalling(app):
    peers={}
    async def identity(request):return web.Response(text=str(uuid.uuid4()))
    async def socket(request):
        peer_id=request.query['id'];ws=web.WebSocketResponse();await ws.prepare(request);peers[peer_id]=ws
        await ws.send_json({'type':'OPEN'})
        try:
            async for message in ws:
                if message.type!=web.WSMsgType.TEXT:continue
                data=json.loads(message.data)
                if data.get('type')=='HEARTBEAT':continue
                target=peers.get(data.get('dst'))
                if target is not None and not target.closed:await target.send_json({**data,'src':peer_id})
        finally:
            if peers.get(peer_id) is ws:peers.pop(peer_id,None)
        return ws
    app.router.add_get('/signal/peerjs/id',identity)
    app.router.add_get('/signal/peerjs',socket)


async def main():
    fake=FakeShow();fake_app=web.Application();fake_app.router.add_get('/ws',fake.websocket)
    native=bridge.Bridge('browser-test-admin');app=bridge.create_app(native);add_signalling(app)
    async def source(request):
        name=request.match_info['name'];path=REPO/'src/soundshow'/name
        if name not in ('player.mjs','player.css','connection.mjs','protocol.mjs'):raise web.HTTPNotFound()
        return web.FileResponse(path,headers={'Content-Type':'text/css' if name.endswith('.css') else 'text/javascript'})
    async def player_html(request):
        return web.Response(text='<!doctype html><meta name="viewport" content="width=device-width"><script src="/peerjs.min.js" defer></script><script type="module" src="/test/player.mjs"></script>',content_type='text/html')
    async def player_script(request):
        return web.Response(text="import {mountPlayer} from '/test/src/player.mjs';import{decodeSession}from'/test/src/protocol.mjs';window.player=mountPlayer();window.attach=code=>player.use(decodeSession(code));window.waitingReader=()=>{player.destroy();window.player=mountPlayer({showWaiting:true});};",content_type='text/javascript')
    app.router.add_get('/test/src/{name}',source)
    app.router.add_get('/test/player',player_html)
    app.router.add_get('/test/player.mjs',player_script)
    with tempfile.TemporaryDirectory(prefix='soundshow-video-test-') as folder:
        # Open-source Chromium builds omit MP4/H.264/AAC decoders. Exercise the
        # real media transport with VP8/Opus; Windows Chrome also accepts MP4.
        video=Path(folder)/'test.webm'
        subprocess.run([os.environ.get('ARCHIVES_FFMPEG','ffmpeg'),'-hide_banner','-loglevel','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24',
            '-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','30','-c:v','libvpx','-deadline','realtime','-cpu-used','8',
            '-pix_fmt','yuv420p','-c:a','libopus',str(video)],check=True)
        async with TestServer(fake_app,host='127.0.0.1') as soundshow,TestServer(app,host='127.0.0.1') as server:
            async with async_playwright() as p:
                executable=os.environ.get('ARCHIVES_CHROMIUM') or (shutil.which('chromium') if not Path(p.chromium.executable_path).exists() else None)
                launch_options=json.loads(os.environ.get('ARCHIVES_CHROMIUM_OPTIONS', '{}'))
                extra_args=launch_options.pop('args', [])
                browser=await p.chromium.launch(headless=True,executable_path=executable,args=['--no-sandbox','--autoplay-policy=user-gesture-required', *extra_args], **launch_options)
                errors=[]
                try:
                    options={'host':'127.0.0.1','port':server.port,'path':'/signal/','secure':False,'config':{'iceServers':[]}}
                    context=await browser.new_context()
                    await context.add_init_script('window.ArchivesSoundShowPeerOptions='+json.dumps(options)+';window.showOpenFilePicker=undefined;')
                    await context.add_init_script('''window.__speakerConnections=0;const connect=AudioNode.prototype.connect;AudioNode.prototype.connect=function(destination,...rest){if(destination instanceof AudioDestinationNode)window.__speakerConnections++;return connect.call(this,destination,...rest);};''')
                    host=await context.new_page();host.on('pageerror',lambda error:errors.append(str(error)))
                    host.on('console',lambda msg:print('Browser console: '+msg.text,flush=True) if msg.type=='error' else None)
                    await host.goto(str(server.make_url('/'))+'#key=browser-test-admin')
                    await host.locator('#server-settings summary').click()
                    await host.locator('#address').fill(str(soundshow.make_url('/')))
                    await host.locator('#password').fill('native-password')
                    await host.get_by_role('button',name='Connecter SoundShow',exact=True).click()
                    await host.get_by_text('SoundShow connecté — les raccourcis sont suivis.',exact=True).wait_for()
                    await host.locator('#video-options summary').first.click()
                    await host.locator('#file-associations summary').click()
                    async with host.expect_file_chooser() as picker:
                        await host.get_by_role('button',name='Choisir la vidéo',exact=True).click()
                    await (await picker.value).set_files(str(video))
                    # The host prepares pairing automatically after SoundShow connects.
                    # Opening the advanced panel or pressing "Prepare" is no longer required.
                    await wait_expression(host,"document.getElementById('pair-code').value.startsWith('SS2.')")
                    assert await host.get_by_role('button',name='Ouvrir Owlbear et relier les joueurs').is_visible()
                    code=await host.locator('#pair-code').input_value()
                    # Owlbear is the sole game tab: no standalone Archives tab.
                    # The installed extension is hosted in a nested cross-origin iframe.
                    async def fake_owlbear(route):
                        page="""<!doctype html><title>Owlbear — salle MJ</title>
                        <h1>Salle Owlbear</h1>
                        <iframe id="archives-extension" name="archives-extension" src="https://toniogervais.github.io/archives-owlbear/test-owlbear-extension.html"></iframe>"""
                        await route.fulfill(status=200,content_type='text/html',body=page)
                    async def fake_extension(route):
                        page="""<!doctype html><title>Extension Les Archives</title>
                        <script>
                        window.receivedPairing=null;window.controlResult=null;
                        window.localChallenge=crypto.randomUUID();
                        window.issueRemote=command=>{
                          window.controlResult=null;
                          connector?.postMessage({protocol:'archives:soundshow:owlbear-link-v1',
                            type:'remote-command',challenge:window.localChallenge,
                            controlToken:window.controlToken,id:crypto.randomUUID(),command},window.connectorOrigin);
                        };
                        const connector=window.top.opener;
                        function ask(){
                          if(window.receivedPairing)return;
                          connector?.postMessage({protocol:'archives:soundshow:owlbear-link-v1',
                            type:'request',challenge:window.localChallenge},'*');
                        }
                        window.addEventListener('message',event=>{
                          const d=event.data;
                          if(!event.origin.startsWith('http://127.0.0.1:')||event.source!==connector||
                             d?.protocol!=='archives:soundshow:owlbear-link-v1')return;
                          if(d.type==='remote-result'){window.controlResult=d;return;}
                          if(d.type!=='offer'||d.challenge!==window.localChallenge)return;
                          window.controlToken=d.controlToken;window.connectorOrigin=event.origin;
                          window.receivedPairing={peer:d.session?.peer,secretLength:d.session?.secret?.length};
                          connector.postMessage({protocol:d.protocol,type:'accepted',challenge:d.challenge},event.origin);
                        });
                        setInterval(ask,300);ask();
                        </script>"""
                        await route.fulfill(status=200,content_type='text/html',body=page)
                    await context.route('https://www.owlbear.rodeo/**',fake_owlbear)
                    await context.route('https://toniogervais.github.io/archives-owlbear/test-owlbear-extension.html',fake_extension)
                    async with host.expect_popup() as popup:
                        await host.get_by_role('button',name='Ouvrir Owlbear et relier les joueurs').click()
                    owlbear_window=await popup.value
                    await owlbear_window.locator('#archives-extension').wait_for()
                    extension=owlbear_window.frame(name='archives-extension')
                    await wait_expression(extension,'window.receivedPairing?.secretLength===64')
                    assert await extension.evaluate('window.receivedPairing.peer') in code
                    assert 'owlbear.rodeo' in owlbear_window.url
                    assert 'archives.html' not in owlbear_window.url and code not in owlbear_window.url
                    await host.get_by_text('Télécommande reliée à la salle Owlbear.',exact=True).wait_for()
                    print('One click opens Owlbear only; nested Archives extension receives session: OK',flush=True)
                    await extension.evaluate("()=>window.issueRemote({type:'play_playable',playable_id:'rain',action:'start'})")
                    await wait_expression(extension,'window.controlResult?.ok===true')
                    for _ in range(60):
                        if any(cmd.get('type')=='play_playable' and cmd.get('playable_id')=='rain' for cmd in fake.commands):break
                        await asyncio.sleep(.05)
                    assert any(cmd.get('type')=='play_playable' and cmd.get('playable_id')=='rain' for cmd in fake.commands)
                    await extension.evaluate("()=>window.issueRemote({type:'play_playable',playable_id:'movie',action:'fade_in'})")
                    await wait_expression(extension,'window.controlResult?.ok===true')
                    for _ in range(60):
                        if any(cmd.get('type')=='play_playable' and cmd.get('playable_id')=='movie' for cmd in fake.commands):break
                        await asyncio.sleep(.05)
                    assert any(cmd.get('type')=='play_playable' and cmd.get('playable_id')=='movie' for cmd in fake.commands)
                    await extension.evaluate("()=>window.issueRemote({type:'delete_project'})")
                    await wait_expression(extension,'window.controlResult?.ok===false')
                    assert not any(cmd.get('type')=='delete_project' for cmd in fake.commands)
                    print('Owlbear telecommand launches SoundShow audio and video, rejects forbidden commands: OK',flush=True)
                    player_context=await browser.new_context(viewport={'width':800,'height':1100},has_touch=True)
                    await player_context.add_init_script('window.ArchivesSoundShowPeerOptions='+json.dumps(options))
                    tablet=await player_context.new_page();tablet.on('pageerror',lambda error:errors.append(str(error)))
                    await tablet.goto(str(server.make_url('/test/player')))
                    await wait_expression(tablet,'!!window.attach')
                    await tablet.evaluate('code=>window.attach(code)',code)
                    try:
                        await host.get_by_text('1 lecteur(s) connecté(s).',exact=True).wait_for()
                    except Exception:
                        print('Host connection status:',await host.locator('#peer-status').text_content(),flush=True)
                        print('Receiver connection status:',await tablet.locator('.soundshow-view footer').text_content(),flush=True)
                        print('Receiver transport:',await tablet.evaluate('''()=>{const c=window.player.connection,p=c.connection?.peerConnection;return{peerOpen:c.peer?.open,peerDisconnected:c.peer?.disconnected,dataOpen:c.connection?.open,rtc:p?.connectionState,ice:p?.iceConnectionState,gathering:p?.iceGatheringState};}'''),flush=True)
                        raise
                    print('Native connection and paired tablet: OK',flush=True)
                    await fake.emit(playing=True)
                    try:
                        await wait_expression(tablet,'document.querySelector("video").videoWidth>0')
                    except Exception:
                        print('Source media:',await host.evaluate('''()=>{const v=document.getElementById('source');return{status:document.getElementById('stream-status').textContent,width:v.videoWidth,ready:v.readyState,paused:v.paused,error:v.error?.message};}'''),flush=True)
                        print('Receiver media:',await tablet.evaluate('''()=>{const v=document.querySelector('video'),c=window.player.connection;return{status:document.querySelector('.soundshow-view footer').textContent,width:v.videoWidth,ready:v.readyState,paused:v.paused,muted:v.muted,tracks:v.srcObject?.getTracks().map(t=>({kind:t.kind,ready:t.readyState})),rtc:c.call?.peerConnection?.connectionState};}'''),flush=True)
                        raise
                    await wait_expression(tablet,'document.querySelector("video").currentTime>0')
                    assert await host.evaluate('window.__speakerConnections')==0, 'The connector must not play a second soundtrack on the PC.'
                    assert await tablet.locator('video').evaluate('(video)=>video.srcObject.getAudioTracks().length')==1
                    # A tablet with blocked autoplay gets a real, working authorisation button.
                    await assert_audible(tablet)
                    print('Real picture and audible media over WebRTC: OK',flush=True)
                    # A late player receives the current film and its audio without
                    # another launch, file selection, or SoundShow command.
                    launch_count=sum(command.get('type')=='play_playable' for command in fake.commands)
                    late=await player_context.new_page();late.on('pageerror',lambda error:errors.append(str(error)))
                    await late.goto(str(server.make_url('/test/player')))
                    await wait_expression(late,'!!window.attach')
                    await late.evaluate('code=>window.attach(code)',code)
                    await host.get_by_text('2 lecteur(s) connecté(s).',exact=True).wait_for()
                    await wait_expression(late,'document.querySelector("video").videoWidth>0')
                    await assert_audible(late)
                    assert sum(command.get('type')=='play_playable' for command in fake.commands)==launch_count
                    await late.close();await tablet.bring_to_front()
                    print('Late join during a film receives real video and audio without relaunching SoundShow: OK',flush=True)
                    # Lose the media transport while preserving the data channel.
                    # Recovery must establish a fresh real stream automatically.
                    await tablet.evaluate('''()=>{
                        const connection=window.player.connection;
                        window.previousVideoPeer=connection.peer.id;
                        connection.call.emit('error',new Error('Test: media transport interrupted'));
                    }''')
                    await wait_expression(tablet,'window.player.connection.peer?.id && window.player.connection.peer.id!==window.previousVideoPeer && document.querySelector("video").srcObject && document.querySelector("video").videoWidth>0')
                    await assert_audible(tablet)
                    assert sum(command.get('type')=='play_playable' for command in fake.commands)==launch_count
                    print('Media transport failure recovers real video and audio without a SoundShow command: OK',flush=True)
                    await fake.emit(playing=False,position=2,volume=35)
                    await wait_expression(tablet,'document.querySelector("video").paused && Math.abs(document.querySelector("video").volume-.35)<.01')
                    await fake.emit(playing=True,position=8,volume=60)
                    await wait_expression(host,'document.getElementById("source").currentTime>=8')
                    await wait_expression(tablet,'!document.querySelector("video").paused')
                    await tablet.screenshot(path='/tmp/archives-soundshow-tablet.png')
                    await tablet.get_by_role('button',name='Revenir au jeu',exact=True).click()
                    await fake.emit(playing=True,position=9,volume=60)
                    await asyncio.sleep(.2)
                    assert await tablet.locator('.soundshow-view').evaluate('(view)=>view.hidden'), 'A dismissed video must not reopen on a volume/position update.'
                    await fake.emit(stop=True)
                    await wait_expression(tablet,'document.querySelector(".soundshow-view").hidden')
                    await fake.emit(playing=True)
                    await wait_expression(tablet,'!document.querySelector(".soundshow-view").hidden && document.querySelector("video").videoWidth>0')
                    await fake.emit(stop=True)
                    await wait_expression(tablet,'document.querySelector(".soundshow-view").hidden')
                    print('Pause, volume, seek, resume, stop: OK',flush=True)
                    # The Owlbear waiting mode shows connection status before a cue
                    # and still receives real video when the source starts later.
                    await tablet.evaluate('()=>window.waitingReader()')
                    await tablet.evaluate('code=>window.attach(code)',code)
                    await tablet.get_by_text('Prêt — en attente d’une vidéo du MJ.',exact=True).wait_for()
                    assert not await tablet.locator('.soundshow-view').evaluate('(view)=>view.hidden')
                    await fake.emit(playing=True)
                    await wait_expression(tablet,'document.querySelector("video").videoWidth>0 && document.querySelector("video").currentTime>0')
                    await fake.emit(stop=True)
                    await tablet.get_by_text('Prêt — en attente d’une vidéo du MJ.',exact=True).wait_for()
                    print('Visible waiting reader and real media after later source start: OK',flush=True)
                    # First launch of an already-looping video must wrap the timeline.
                    # Without this correction the source started at its very last frame.
                    await fake.emit(playing=True,position=65,loop=True)
                    await wait_expression(host,'document.querySelector("#source").loop && document.querySelector("#source").currentTime > 4 && document.querySelector("#source").currentTime < 10')
                    await wait_expression(tablet,'document.querySelector("video").videoWidth>0')
                    await fake.emit(stop=True)
                    print('Looping source wraps on its initial frame: OK',flush=True)
                    # A dashboard reload must not repeat the two deliberate audio/video launches.
                    launch_count=sum(command.get('type')=='play_playable' for command in fake.commands)
                    assert launch_count==2
                    await exercise_improvisation(host,context,tablet,fake,video,REPO,wait_expression,assert_audible)
                    launch_count=sum(command.get('type')=='play_playable' for command in fake.commands)
                    await host.reload()
                    await host.get_by_text('SoundShow connecté — les raccourcis sont suivis.',exact=True).wait_for()
                    assert sum(command.get('type')=='play_playable' for command in fake.commands)==launch_count
                    assert not errors,errors
                    print('Reload, no replayed SoundShow command, no browser errors: OK',flush=True)
                    await player_context.close();await context.close()
                finally:
                    await browser.close();await native.cancel()


if __name__=='__main__':asyncio.run(main())
