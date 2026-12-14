"""Isolated, read-only 64×32 public demo; synthetic examples only.

Never reads a board config, network feed, actual framebuffer or Wi-Fi status.
"""
from .f1_runtime import DEFAULT_F1, F1Runtime
from .nascar_runtime import DEFAULT_NASCAR, NASCARRuntime
from .mlb_classic import BaseballGame, MLBClassicScreen
from .display import splash
from .web_preview import frame_payload


def demo_payload(now):
    seconds = int(now) % 90
    slot = seconds // 15
    t = seconds % 15
    if slot == 0:
        frame, label = splash(), 'Universal LED Scoreboard'
    elif slot == 1:
        frame = MLBClassicScreen(BaseballGame(away='ATL', home='NYM', away_runs=3, home_runs=2,
                                               away_hits=5, home_hits=4, inning=6,
                                               outs=t//5, bases=(True, False, True), status='live')).render()
        label = 'Baseball · simulated score'
    else:
        is_f1 = slot in (2,3)
        key = 'f1' if is_f1 else 'nascar'
        defaults = DEFAULT_F1 if is_f1 else DEFAULT_NASCAR
        settings = {'sports': {key:{'enabled':True}}, key:{**defaults,'replay':True}}
        clock = [0]
        # Deliberately incapable of fetching real data.
        if is_f1:
            adapter = F1Runtime(lambda:settings, calendar=object(), live=object(), espn=object(),
                                clock=lambda:clock[0])
        else:
            adapter = NASCARRuntime(lambda:settings, provider=object(),clock=lambda:clock[0])
        adapter.refresh_once()
        clock[0] = 15 + t + (15 if slot in (3,5) else 0)
        pages = adapter.rotation_games()
        page = next((p for p in pages if p.map_view == (slot in (3,5))), pages[0])
        frame = adapter.frame_for_game(page, elapsed=t)
        label = ('Formula 1' if is_f1 else 'NASCAR Cup') + (' · simulated circuit' if page.map_view else ' · simulated timing')
    return {**frame_payload(frame),'label':label,'simulation':True}


DEMO_HTML = '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ULS | Scoreboard demo</title><link rel="stylesheet" href="/demo/demo.css"><script src="/demo/demo.js" defer></script></head>
<body><main><header><a href="/">ULS</a><span>64 × 32 LED matrix</span></header>
<h1>Watch the scoreboard</h1>
<p>Real ULS rendering, simulated sports data.</p>
<canvas id="led" width="64" height="32" aria-label="Animated 64 by 32 scoreboard preview"></canvas>
<p id="label" role="status">Loading demo…</p>
<div class="controls"><button id="mode" type="button" aria-pressed="true">LED view</button><button id="pause" type="button" aria-pressed="false">Pause</button></div>
<p class="note">This public demo is isolated from every physical board and does not show live scores.</p></main></body></html>'''
DEMO_CSS = '''
*{box-sizing:border-box}body{background:#101722;color:#e9eef5;font:16px system-ui;margin:0}
main{max-width:980px;margin:auto;padding:clamp(16px,4vw,44px)}header{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #37455a;padding-bottom:14px}
a{font-size:24px;font-weight:800;color:#e9eef5;text-decoration:none}header span,.note{color:#a9b7c9;font-size:.9rem}
h1{margin:36px 0 8px;font-size:clamp(28px,4vw,42px);letter-spacing:-.03em}p{margin:8px 0 24px}
canvas{width:100%;max-width:896px;aspect-ratio:2/1;display:block;background:#08090a;border:clamp(4px,1vw,10px) solid #344258;border-radius:9px;image-rendering:pixelated}
#label{margin-top:14px;color:#d5ddeb}.controls{display:flex;gap:8px;margin:16px 0}
button{background:#202b3d;color:#e9eef5;border:1px solid #53627a;border-radius:7px;padding:10px 16px;cursor:pointer;font:inherit}
button:focus-visible,a:focus-visible{outline:3px solid #d7b46d;outline-offset:4px}
'''
DEMO_JS = '''
const canvas=document.getElementById('led'),ctx=canvas.getContext('2d');
let led=true,paused=false,frame=null,busy=false;
const mode=document.getElementById('mode'),pause=document.getElementById('pause'),label=document.getElementById('label');
function draw(){if(!frame)return;const scale=8;canvas.width=64*scale;canvas.height=32*scale;
 ctx.fillStyle='#08090a';ctx.fillRect(0,0,canvas.width,canvas.height);
 frame.pixels.forEach((p,i)=>{if(!p.some(Boolean))return;ctx.fillStyle='rgb('+p.join(',')+')';const x=(i%64)*scale,y=Math.floor(i/64)*scale;
 if(led){ctx.beginPath();ctx.arc(x+4,y+4,2.9,0,Math.PI*2);ctx.fill()}else{ctx.fillRect(x,y,scale,scale)}});
 label.textContent=frame.label;
}
mode.addEventListener('click',()=>{led=!led;mode.textContent=led?'LED view':'Sharp pixels';mode.setAttribute('aria-pressed',String(led));draw()});
pause.addEventListener('click',()=>{paused=!paused;pause.textContent=paused?'Resume':'Pause';pause.setAttribute('aria-pressed',String(paused));if(!paused)refresh()});
async function refresh(){if(paused||busy||document.hidden)return;busy=true;try{const r=await fetch('/demo/frame.json');if(!r.ok)throw Error();const result=await r.json();if(!paused&&result.simulation===true&&result.width===64&&result.height===32&&result.pixels.length===2048){frame=result;draw()}}catch(_){label.textContent='Demo temporarily unavailable'}finally{busy=false}}
refresh();setInterval(refresh,1000);
'''
