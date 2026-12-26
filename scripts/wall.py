"""memory-wall: a square (1:1) memory-wall recap reel from one hero video, 10-20 clips and a song.

  wall new <job> --hero H --clips a.mp4 b.mov folder/ ... [--music M] [--empty E] [--top1 "Thank you" --big1 2026 --top2 Hello --big2 2027]
  wall look <job> hero|empty|c03 <from> <to>     closer look at a stretch of one video
  wall prep <job>                                build the parts (only what changed)
  wall still <job> [t1,t2,...]                   preview pictures
  wall plan <job>                                which moment is in which place
  wall render <job>                              final video + checks
"""
import cv2, numpy as np, sys, os, json, subprocess, argparse, glob, shutil, zlib, pickle, hashlib, wave, re
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); import comp
C = os.path.expanduser('~/.cache/memory-wall'); FPS = 24
VID = ('.mp4', '.mov', '.m4v', '.mkv', '.webm', '.avi'); PIC = ('.jpg', '.jpeg', '.png', '.heic', '.webp')
TAG = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']
# Beat times of the trend sound this look comes from, so a reel fits it without the audio file. The audio itself is not included.
TREND = dict(color=1.333, thanks=3.82, switch=9.32, end=13.37, onsets=[.09, .21, .3, .46, .59, .72, .81, .97, 1.22, 3.82, 3.94, 4.04, 4.54, 4.82, 4.97, 9.32, 9.39])
OWN = os.path.expanduser('~/.config/memory-wall/trend-sound')     # someone's own private copy of it, if they have one
def die(m): raise SystemExit('STOP: '+m)
def run(cmd, **k):
    r = subprocess.run(cmd, capture_output=True, cwd=C, **k)
    if r.returncode: die(f'{os.path.basename(cmd[0])} failed: '+r.stderr.decode(errors='ignore').strip()[-500:])
    return r
def ff(*a):
    a = list(map(str, a)); r = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', *a], capture_output=True, cwd=C)
    if r.returncode and '-hwaccel' in a:    # the Mac's video chip refused this file: read it in software instead
        k = a.index('-hwaccel'); return ff(*a[:k], *a[k+2:])
    if r.returncode: die('ffmpeg failed: '+r.stderr.decode(errors='ignore').strip()[-500:])
    return r
def save(job, c): json.dump(c, open(job+'/project.json', 'w'), indent=1, ensure_ascii=False)
def sig(*a): return hashlib.md5(json.dumps(a, sort_keys=True).encode()).hexdigest()


def lut(kind):      # iPhone HDR (hlg) or HDR10 (pq) -> normal video colour, soft highlights
    f = f'{C}/{kind}.cube'
    if os.path.exists(f): return
    n = 33; g = np.linspace(0, 1, n); b, gg, r = np.meshgrid(g, g, g, indexing='ij'); s = np.stack([r, gg, b], -1).reshape(-1, 3)
    if kind == 'hlg':
        a, bb, c = .17883277, .28466892, .55991073; inv = lambda v: np.where(v <= .5, v*v/3, (np.exp((v-c)/a)+bb)/12)
        L = inv(s); Y = L@[.2627, .678, .0593]; L = L*np.maximum(Y, 1e-6)[:, None]**.2/inv(np.array(.75))**1.2
    else:
        p = np.maximum(s, 0)**(1/78.84375); L = (np.maximum(p-.8359375, 0)/(18.8515625-18.6875*p))**(1/.1593017578125)*10000/203
    L = np.maximum(L@np.array([[1.6605, -.5876, -.0728], [-.1246, 1.1329, -.0083], [-.0182, -.1006, 1.1187]]).T, 0)
    m = L.max(1, keepdims=True); L = L*(m*(1+m/16)/(1+.55*m)*1.12)/np.maximum(m, 1e-6); o = np.clip(L, 0, 1)**(1/2.2)
    open(f, 'w').write('LUT_3D_SIZE 33\n'+'\n'.join('%.5f %.5f %.5f' % tuple(x) for x in o))

def probe(f):
    if f.lower().endswith(PIC):
        w, h = [int(x) for x in re.findall(r'pixel(?:Width|Height): (\d+)', run(['sips', '-g', 'pixelWidth', '-g', 'pixelHeight', f]).stdout.decode())]
        return dict(file=f, w=w, h=h, dur=4., fps=24., rot=0, deep=False, hdr='', pic=True)
    r = json.loads(run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', f]).stdout); v = [s for s in r['streams'] if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')]
    if not v: die(f'{f} has no picture in it')
    v = v[0]; rot = next((d['rotation'] for d in v.get('side_data_list', []) if 'rotation' in d), 0); w, h = v['width'], v['height']
    if round(abs(rot)/90) % 2: w, h = h, w
    a, b = v['avg_frame_rate'].split('/'); fps = float(a)/float(b) if float(b) else 30.
    return dict(file=f, w=w, h=h, dur=float(v.get('duration') or r['format']['duration']), fps=round(fps, 2), rot=round(rot/90)*90 % 360, deep='10' in v.get('pix_fmt', ''), hdr={'arib-std-b67': 'hlg', 'smpte2084': 'pq'}.get(v.get('color_transfer'), ''), pic=False)
def colour(i, w, h):     # filter chain: normal video colour at w x h
    if i['hdr']:
        lut(i['hdr']); return f"scale={w}:{h}:flags=area:in_color_matrix=bt2020,format=gbrp10le,lut3d={i['hdr']}.cube,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv"
    return f'scale={w}:{h}:flags=area:out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv'
def fit(i, L): s = min(1, L/max(i['w'], i['h'])); return int(i['w']*s)//2*2, int(i['h']*s)//2*2
def source(i, t=0, d=None):     # input arguments; photos become a short still video
    if not i['pic']: return ['-ss', f'{max(t, 0):.3f}']+(['-t', f'{d:.3f}'] if d else [])+['-i', i['file']]
    j = f"{C}/pic_{sig(i['file'])}.jpg"
    if not os.path.exists(j): run(['sips', '-s', 'format', 'jpeg', '-Z', '2200', i['file'], '--out', j])
    return ['-loop', '1', '-r', '24', '-t', f'{d or 4:.3f}', '-i', j]
def pull(i, t, d, when, w, h, out, crop=None, tail=''):
    """Read part of a video at w x h. crop = (left, top, width, height) in pixels of the w x h picture.
    Big files are shrunk by the graphics chip first, which is several times faster; anything it can't read goes the normal way."""
    c = 'crop={2}:{3}:{0}:{1},'.format(*crop) if crop else ''; cw, ch = crop[2:] if crop else (w, h); end = c+colour(i, cw, ch)+tail
    if not i['pic'] and i['w']*i['h'] > 1e6:
        a, b = (h, w) if i['rot'] in (90, 270) else (w, h); turn = {0: '', 90: 'transpose=2,', 180: 'hflip,vflip,', 270: 'transpose=1,'}[i['rot']]
        q = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-display_rotation', '0', '-hwaccel', 'videotoolbox', '-hwaccel_output_format', 'videotoolbox_vld', *source(i, t, d), '-an', '-vf', f"{when},scale_vt=w={a}:h={b},hwdownload,format={'p010le' if i['deep'] else 'nv12'},{turn}{end}", *map(str, out)]
        p = subprocess.run(q, capture_output=True, cwd=C)
        if not p.returncode and not p.stderr.strip(): return p
    return ff(*source(i, t, d), '-an', '-vf', f'{when},scale={w}:{h}:flags=area,{end}', *out)
def grab(i, fps, L, t=0, d=None):   # frames in memory
    w, h = fit(i, L); r = pull(i, t, d, f'fps={fps}', w, h, ['-pix_fmt', 'bgr24', '-f', 'rawvideo', '-']); return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w, 3)
def small(job, k, i):   # one light copy per video, so the big file is read only once
    f = f'{job}/work/small/{k}.mp4'; kf = f+'.key'; key = sig(i['file'], i['dur'])
    if not (os.path.exists(kf) and open(kf).read() == key):
        os.makedirs(job+'/work/small', exist_ok=True); w, h = fit(i, 640); fps = 24 if i['pic'] else min(10, 900/i['dur'])
        pull(i, 0, None, f'fps={fps:.4f}', w, h, ['-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '14', '-g', '10', *TAG, f]); open(kf, 'w').write(key)
    q = probe(f); return dict(q, dur=min(q['dur'], i['dur']))
def pack(fr, width, out):       # rows of different widths, no gaps
    rows = [[]]; H = fr[0].shape[0]
    for f in fr:
        if rows[-1] and sum(x.shape[1]+4 for x in rows[-1])+f.shape[1] > width: rows.append([])
        rows[-1].append(f)
    sheet([cv2.hconcat([cv2.copyMakeBorder(x, 0, 0, 0, 4, cv2.BORDER_CONSTANT) for x in q]) for q in rows], 1, out)
def label(f, s, h=None):
    f = np.ascontiguousarray(f if h is None else cv2.resize(f, (round(f.shape[1]*h/f.shape[0]), h), interpolation=cv2.INTER_AREA)).copy()
    for c, t in (((0, 0, 0), 4), ((255, 255, 255), 1)): cv2.putText(f, s, (5, 19), cv2.FONT_HERSHEY_SIMPLEX, .55, c, t, cv2.LINE_AA)
    return f
def sheet(fr, cols, out):
    H = max(f.shape[0] for f in fr); W = max(f.shape[1] for f in fr); fr = [cv2.copyMakeBorder(f, 0, H-f.shape[0]+4, 0, W-f.shape[1]+4, cv2.BORDER_CONSTANT) for f in fr]
    fr += [np.zeros_like(fr[0])]*(-len(fr) % cols); cv2.imwrite(out, np.vstack([np.hstack(fr[k:k+cols]) for k in range(0, len(fr), cols)]), [1, 88]); print('picture:', out)


def matte(video, mode, w, h):
    r = run([C+'/matte', video, mode, str(w), str(h)]); return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w)
def lift_for_matte(luma): return 'eq=gamma=1.9:contrast=1.1' if luma < .2 else 'eq=gamma=1.4' if luma < .3 else 'null'

def read_hero(full, i, tmp):
    """Rough guess of: empty room, seated, arms start to open. Claude confirms it by eye."""
    fps = 3; w, h = fit(i, 640); fr = grab(i, fps, 640, 0, min(i['dur'], 120)); lum = float(fr.mean()/255); f = tmp+'/hero_small.mp4'
    ff(*source(i, 0, 120), '-an', '-vf', f'fps={fps},'+colour(i, w, h)+','+lift_for_matte(lum), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '16', *TAG, f)
    m = matte(f, 'person', w, h) > 128; T = np.arange(len(m))/fps; area = m.mean((1, 2))
    top = np.array([np.where(x.any(1))[0].min()/h if x.any() else 1. for x in m]); wid = np.array([np.ptp(np.where(x.any(0))[0])/w if x.any() else 0. for x in m]); cx = np.array([np.where(x)[1].mean()/w if x.any() else -1 for x in m])
    seen = (area > .002) & (wid > .05); g = dict(empty=None, seated=None, arms_open=None)
    if not seen.any(): return g, lum
    hs, ed = np.histogram(top[seen], bins=np.arange(0, 1.03, .02)); b = int(hs.argmax()); rest = seen & (abs(top-(ed[b]+.01)) < .03)      # the head height seen most often = sitting
    st, sx = np.median(top[rest]), np.median(cx[rest]); mid = seen & (abs(cx-sx) < .07); calm = mid & (abs(top-st) < .025)
    ok = [k for k in np.where(calm)[0] if calm[k:k+6].sum() >= 4]
    if ok: g['seated'] = round(float(T[ok[0]])+.3, 2)
    if ok:                  # sharpen it: first moment the full cut-out (person + chair) already has its usual seated shape
        v = matte(f, 'fg', w, h) > 128; ref = np.median(v[np.where(calm)[0]].astype(np.uint8), axis=0) > 0; y0 = int(st*h); y1 = int(y0+1.6*ref.sum(1).max()); v = v[:, max(0, y0-8):y1]; ref = ref[max(0, y0-8):y1]; iou = (v & ref).sum((1, 2))/np.maximum((v | ref).sum((1, 2)), 1)
        good = (iou > .8) & (T <= T[ok[0]]+.7); q = [k for k in np.where(good)[0] if iou[k:k+5].min() > .7 and T[k] > T[ok[0]]-4]
        if q: g['seated'] = round(float(T[q[0]])+.1, 2)
    gone = np.where(area < .0005)[0]; gone = gone[T[gone] < (g['seated'] or 1e9)]
    if len(gone):       # the middle of the longest empty stretch
        s = max(np.split(gone, np.where(np.diff(gone) > 1)[0]+1), key=len)
        if len(s) >= 2: g['empty'] = round(float(T[s[len(s)//2]]), 2)
    if g['seated'] is not None:
        up = np.where((T > g['seated']) & mid & (top < st-.06))[0]
        if len(up): g['arms_open'] = round(float(T[max(np.split(up, np.where(np.diff(up) > 3)[0]+1), key=len)[-1]])+.1, 2)
    return g, lum


def onsets(f, d=120):
    w = f'{C}/on.wav'; ff('-i', f, '-t', d, '-vn', '-ac', 1, '-ar', 48000, w); x = wave.open(w); a = np.frombuffer(x.readframes(x.getnframes()), np.int16)/32768; os.remove(w)
    N, hp = 1024, 240; F = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(np.pad(a, (N//2, N)), N)[::hp]*np.hanning(N), axis=1)); L = np.log1p(30*F)
    v = np.maximum(np.diff(L, axis=0, prepend=L[:1]), 0).mean(1); v[:2] = 0; v /= max(v.max(), 1e-9)
    return [(round(i*hp/48000, 2), round(float(v[i]), 2)) for i in range(3, len(v)-3) if v[i] == v[max(0, i-14):i+15].max() and v[i] > .22], len(a)/48000
def timing(on, length, start):
    on = [(t-start, s) for t, s in on if t-start > .05]; T = dict(comp.TEMPLATE); room = {'color': .30, 'thanks': .55, 'switch': .9}
    for k, w in room.items():
        lead = .113 if k == 'color' else 0; c = [(s*np.exp(-((t+lead-T[k])/w)**2), t) for t, s in on if abs(t+lead-T[k]) < 2*w]
        if c: b = max(c)[1]; b = min(t for t, s in on if 0 <= b-t < .13); T[k] = round(float(b+lead), 3)
    T['end'] = round(min(T['switch']+4.05, length-start) if length else T['switch']+4.05, 3)
    if T['end'] < T['switch']+1.5: print(f'WARNING: the song is only {length-start:.1f} s; it needs about 13.4 s. The end will be silent.'); T['end'] = round(T['switch']+4.05, 3)
    T['onsets'] = [round(t, 3) for t, s in on if t < T['end']]; return T


def moments(clips, sm, tmp):
    """Pick about 35 good moments over all clips and a crop around the face or main subject."""
    n = {k: 1 for k in clips}; cap = {k: 1 if i['pic'] else min(6, int(i['dur']/1.0)+1) for k, i in clips.items()}
    while sum(n.values()) < comp.EVENTS:
        k = max((k for k in n if n[k] < cap[k]), key=lambda k: clips[k]['dur']**.5/(n[k]+1), default=None)
        if k is None: break
        n[k] += 1
    def pick(k):
        i = clips[k]; fps = 1 if i['pic'] else min(5, 160/i['dur']); fr = grab(sm[k], fps, 640, 0, 1 if i['pic'] else None); T = np.arange(len(fr))/fps
        g = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in fr]; sh = np.array([cv2.Laplacian(x, cv2.CV_32F).var() for x in g]); lu = np.array([x.mean()/255 for x in g])
        sc = np.sqrt(sh/max(np.median(sh), 1e-6))*np.where((lu < .07) | (lu > .93), .3, 1); out = []; end = max(.05, i['dur']-min(.9, i['dur']*.3)); e = np.linspace(0, end, n[k]+1)
        for j in range(n[k]):
            gap = min(1.2, .7*end/n[k]); c = [x for x in range(len(T)) if e[j] <= T[x] < e[j+1] and (not out or T[x] >= out[-1][2]+gap)] or [int(np.argmin(abs(T-e[j])))]; b = max(c, key=lambda x: sc[x])
            q = f'{tmp}/{k}{"abcdef"[j]}.jpg'; cv2.imwrite(q, fr[b]); out.append((k+'abcdef'[j], k, 0. if i['pic'] else round(float(T[b]), 2), q))
        return out
    with ThreadPoolExecutor(4) as x: L = [q for r in x.map(pick, clips) for q in r]
    foc = run([C+'/matte', 'focus', *[q[3] for q in L]]).stdout.decode().split('\n'); shots = []; pics = []
    for (sid, k, t, q), f in zip(L, foc):
        i = clips[k]; kind, *b = f.split(); x0, y0, x1, y1 = map(float, b); asp = i['w']/i['h']; w, h = (1., min(1., asp/.85)) if asp <= .85 else (min(1., 1.2/asp), 1.)
        if kind == 'face': h = min(1., max(h, (y1-y0)*1.5)); w = min(1., max(w, (x1-x0)*1.4))
        X = float(np.clip((x0+x1)/2-w/2, 0, 1-w)); Y = float(np.clip((y0+y1)/2-h*(.45 if kind == 'face' else .5), 0, 1-h)); shots.append(dict(id=sid, clip=k, t=t, box=[round(v, 3) for v in (X, Y, X+w, Y+h)]))
    return shots
def shot_sheet(job, c):
    fr = []
    def one(q):
        i = small(job, q['clip'], c['clips'][q['clip']]); f = grab(i, 24, 640, min(q['t'], max(0, i['dur']-.15)), .15)
        if not len(f): return label(np.zeros((230, 130, 3), np.uint8), q['id']+' EMPTY')
        f = f[0].copy(); h, w = f.shape[:2]; x0, y0, x1, y1 = q['box']; d = (f*.35).astype(np.uint8); a = slice(int(y0*h), int(y1*h)), slice(int(x0*w), int(x1*w)); d[a] = f[a]
        return label(d, f"{q['id']} {q['t']:g}s", 230)
    with ThreadPoolExecutor(4) as x: fr = list(x.map(one, c['shots']))
    pack(fr, 1500, job+'/look/shots.jpg')


def cmd_new(a):
    job = os.path.abspath(os.path.expanduser(a.job)); ex = lambda f: os.path.abspath(os.path.expanduser(f)) if f else None
    if os.path.exists(job+'/project.json') and not a.force: die(f'{job} already has a project. Edit project.json, or pass --force to start over')
    hero, music, empty = ex(a.hero), ex(a.music), ex(a.empty); L = []; trend = not music
    if trend: music = next((f for f in sorted(glob.glob(OWN+'.*'))), None)
    for f in map(ex, a.clips): L += sorted(glob.glob(glob.escape(f)+'/*')) if os.path.isdir(f) else [f]
    L = [f for f in dict.fromkeys(L) if f.lower().endswith(VID+PIC) and f not in (hero, empty)]
    for f in [hero, music, empty, *L]:
        if f and not os.path.exists(f): die('file not found: '+f)
    if len(L) < 4: die(f'only {len(L)} clips found; it needs at least 4, and looks best with 10-20')
    if not 10 <= len(L) <= 20: print(f'NOTE: {len(L)} clips. 10-20 looks best' + ('; clips will repeat.' if len(L) < 10 else '; some may appear only once.'))
    for d in ('work/tmp', 'look', 'previews'): os.makedirs(f'{job}/{d}', exist_ok=True)
    tmp = job+'/work/tmp'; H = probe(hero); clips = {f'c{k+1:02d}': probe(f) for k, f in enumerate(L)}
    c = dict(out=job+'/memory-wall.mp4', text=dict(top1=a.top1, big1=a.big1, top2=a.top2, big2=a.big2), font=None, music=dict(file=music, start=0.), timing={},
             hero=dict(H, seated=None, arms_open=None, empty=None, exclude=[], brightness=1.0, zoom=1.0), clips=clips, shots=[], pins={})
    if trend: c['timing'] = dict(TREND); print('song: the trend sound,', 'using your own copy of it' if music else 'timing only. The video will have no sound; add the sound in Instagram')
    elif music: on, ln = onsets(music); c['timing'] = timing(on, ln, 0.); print(f'song: {ln:.1f} s, sounds at (time, strength):', ' '.join(f'{t}/{s}' for t, s in on if t < 20))
    print('timing:', {k: v for k, v in c['timing'].items() if k != 'onsets'})
    with ThreadPoolExecutor(4) as x: j = {k: x.submit(small, job, k, i) for k, i in dict(clips, hero=H).items()}; S = {k: v.result() for k, v in j.items()}
    with ThreadPoolExecutor(2) as x:
        jh = x.submit(read_hero, H, S['hero'], tmp); js = x.submit(moments, clips, S, tmp); g, lum = jh.result(); c['shots'] = js.result()
    c['hero'].update(seated=g['seated'], arms_open=g['arms_open'], empty=dict(file=empty, t=round(probe(empty)['dur']/2, 2)) if empty else dict(file=None, t=g['empty']) if g['empty'] is not None else None); c['hero']['luma'] = round(lum, 3)
    save(job, c); print(f"hero: {H['w']}x{H['h']}, {H['dur']:.1f} s; my guess (check it by eye): empty room {g['empty']}, seated {g['seated']}, arms start to open {g['arms_open']}")
    st = max(.5, H['dur']/40); fr = grab(S['hero'], 1/st, 640); sheet([label(f, f'{k*st:.1f}s', 260 if H['h'] > H['w'] else 170) for k, f in enumerate(fr)], 10 if H['h'] > H['w'] else 7, job+'/look/hero.jpg')
    def row(k): i = S[k]; f = grab(i, max(.05, min(24, 8/i['dur'])), 640); return [label(x, f"{k} {j*i['dur']/8:.1f}", 170) for j, x in enumerate(f[:8])]
    with ThreadPoolExecutor(4) as x: R = list(x.map(row, clips))
    pack([cv2.hconcat(r) for r in R], 1900, job+'/look/clips.jpg'); shot_sheet(job, c); shutil.rmtree(tmp); os.makedirs(tmp)
    for k, i in clips.items(): print(f"{k}: {os.path.basename(i['file'])} {i['w']}x{i['h']} {i['dur']:.1f}s {i['fps']:g}fps {i['hdr']}")
    print('project:', job+'/project.json')

def cmd_look(a):
    c = json.load(open(a.job+'/project.json'))
    n = a.what
    if a.what == 'hero': i = c['hero']
    elif a.what == 'empty': i = probe(((c['hero']['empty'] or {}).get('file')) or c['hero']['file'])
    else: i = c['clips'].get(a.what) or die('no such clip: '+a.what)
    d = min(a.to, i['dur'])-a.frm
    if d <= 0: die(f"that video is {i['dur']:.1f} s long")
    f = grab(i, 20/d, 640, a.frm, d); sheet([label(x, f'{a.frm+k*d/20:.2f}s', 300) for k, x in enumerate(f[:20])], 10, f'{a.job}/look/{a.what}_{a.frm:g}-{a.to:g}.jpg')


def align(e, h):        # the empty-room video may be framed a little differently from the hero
    g = lambda i: cv2.createCLAHE(3, (8, 8)).apply(cv2.cvtColor(i, cv2.COLOR_BGR2GRAY)); d = cv2.SIFT_create(6000); k1, d1 = d.detectAndCompute(g(e), None); k2, d2 = d.detectAndCompute(g(h), None)
    if d1 is None or d2 is None: return None, 0
    m = [p[0] for p in cv2.BFMatcher().knnMatch(d1, d2, k=2) if len(p) == 2 and p[0].distance < .72*p[1].distance]
    if len(m) < 12: return None, len(m)
    H, ok = cv2.findHomography(np.float32([k1[x.queryIdx].pt for x in m]), np.float32([k2[x.trainIdx].pt for x in m]), cv2.RANSAC, 4); n = int(ok.sum()) if ok is not None else 0
    return (cv2.warpPerspective(e, H, (h.shape[1], h.shape[0]), borderMode=cv2.BORDER_REPLICATE) if n >= 12 else None), n

def steady(m, f0):
    """The raw cut-out flickers: the chair or dark clothes drop out, floor and legs under the chair come and go. Compare all frames and settle it."""
    m = m.copy(); on = m[f0:] > 128; part = on.mean(0); h = m.shape[1]; bot = np.array([np.where(x.sum(1) > 3)[0].max() if x.any() else 0 for x in on])
    low = int(np.percentile(bot, 15)+.008*h); core = cv2.erode((part > .72).astype(np.uint8), np.ones((5, 5)))     # solid in most frames = always solid
    wd = (part > .5).sum(1); pk = int(np.argmax(np.convolve(wd, np.ones(9)/9, 'same'))); thin = np.where(wd[pk:] < .80*np.median(wd[pk:pk+max(5, (low-pk)//3)]))[0]
    if len(thin):
        y = pk+int(thin[0]); cols = np.where(core[max(pk-9, 0):max(y-int(.01*h), pk+1)].mean(0) > .5)[0]
        if len(cols):
            x0, x1 = cols[0], cols[-1]+1; seat = part[y:, x0:x1] > .1; full = np.where(seat.sum(1) < .75*(x1-x0))[0]; n = int(full[0]) if len(full) else len(seat)
            if n > .03*h:       # as wide as the body = the back of the chair: always solid
                s = cv2.morphologyEx(seat[:n].astype(np.uint8), cv2.MORPH_CLOSE, np.ones((25, 25))); top = max(y-int(.012*h), 0); core[y:y+n, x0:x1] |= s; core[top:y, x0:x1] = 1; y += n; low = max(low, y)
        q = part[y:low]; q = q[q > .1]
        if q.size and (4*q*(1-q)).mean() > .15: low = y       # narrow and flickering = legs or floor under the chair: gone
    m[:, low:] = 0; core[low:] = 0; core = cv2.GaussianBlur(core*255., (0, 0), 2).astype(np.uint8)
    for x in m[max(f0-4, 0):]: np.maximum(x, core, out=x)
    return m
def prep_hero(job, P):
    c = P.c; h = c['hero']; W = P.work; T = P.t; nf = P.nf; T1 = P.warp(.46); key = sig(h['file'], h['seated'], h['arms_open'], h['empty'], T); mf = W+'/hero.json'; old = json.load(open(mf)) if os.path.exists(mf) else {}
    if h['seated'] is None: die('hero.seated is empty: put the time (seconds) where the person sits still')
    w, hh = fit(h, 3360)
    if old.get('key') != key:
        shutil.rmtree(W+'/tmp', ignore_errors=True); os.makedirs(W+'/tmp')
        s = (h['arms_open']-T['switch']) if h['arms_open'] is not None else h['seated']-T1
        cut = 0 if s+T1 >= h['seated']-.05 else round(T['thanks']*FPS)      # not seated yet: use two takes, joined under the white flash
        if cut: print(f'hero: two parts, joined under the flash at {cut/FPS:.2f}s (seated part from {h["seated"]}s, then from {s+cut/FPS:.2f}s)')
        else: print(f'hero: one continuous take from {s:.2f}s')
        parts = [(h['seated']-T1, 0, cut), (s, cut, nf)] if cut else [(s, 0, nf)]
        if s+T['end'] > h['dur']+.05: print(f"WARNING: the hero ends {s+T['end']-h['dur']:.1f}s too early; its last frame is held. Shorter timing.end fixes it")
        for j, (s0, a, b) in enumerate(parts):
            t = s0+a/FPS; pad = max(0, round(-t*FPS)); n = b-a
            pull(h, t, n/FPS+.2, f'fps={FPS}', w, hh, tail=f',tpad=start={pad}:start_mode=clone:stop=-1:stop_mode=clone', out=['-frames:v', n, '-c:v', 'h264_videotoolbox', '-b:v', '90M', '-g', '24', '-bf', '0', *TAG, f'{W}/tmp/h{j}.mp4'])
        open(W+'/tmp/l.txt', 'w').write(''.join(f"file 'h{j}.mp4'\n" for j in range(len(parts)))); ff('-f', 'concat', '-safe', 0, '-i', W+'/tmp/l.txt', '-c', 'copy', W+'/hero.mp4')
        cap = cv2.VideoCapture(W+'/hero.mp4'); got = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); cap.set(1, int(T1*FPS)+6); ref = cap.read()[1]
        if got != nf: die(f'hero part has {got} frames instead of {nf}')
        lum = float((ref@np.float32([.114, .587, .299])).mean()/255); s = min(1, 1536/max(w, hh)); mw, mh = int(w*s)//2*2, int(hh*s)//2*2
        ff('-hwaccel', 'videotoolbox', '-i', W+'/hero.mp4', '-an', '-vf', f'scale={int(mw*1.25)//2*2}:{int(mh*1.25)//2*2}:flags=area,format=yuv420p,'+lift_for_matte(lum), '-c:v', 'h264_videotoolbox', '-b:v', '30M', '-bf', '0', *TAG, W+'/tmp/m.mp4')
        m = matte(W+'/tmp/m.mp4', 'fg', mw, mh)
        if len(m) == nf+1: m = m[1:]
        if abs(len(m)-nf) > 1: die(f'cut-out has {len(m)} frames, hero has {nf}')
        m = steady(m, int(T1*FPS)+4)
        pickle.dump([zlib.compress(x.tobytes(), 1) for x in m], open(W+'/matte.bin', 'wb')); e = h['empty']; ok = False
        if e and e.get('t') is not None:
            i = probe(e['file']) if e.get('file') else h; ew, eh = fit(i, 3360); pull(i, e['t'], .5, 'fps=24', ew, eh, ['-frames:v', 1, W+'/empty.png']); im = cv2.imread(W+'/empty.png'); ok = True
            if e.get('file'):
                al, n = align(im, ref); ok = al is not None; print(f'empty room video lined up with the hero ({n} matching points)' if ok else f'WARNING: the empty-room video does not match the hero view ({n} points); opening without it')
                if ok: cv2.imwrite(W+'/empty.png', al)
        else: print('NOTE: no empty-room moment; the reel opens with the person already there')
        old = dict(key=key, w=w, h=hh, mw=mw, mh=mh, luma=lum, empty=ok); json.dump(old, open(mf, 'w')); shutil.rmtree(W+'/tmp')
    frame_hero(job, P, old); return old
def frame_hero(job, P, m):
    """Put the person at the same size and place in any hero shot, and keep raised hands inside the frame."""
    h = P.c['hero']; M = comp.load_matte(P.work); mw, mh = m['mw'], m['mh']; ex = np.ones((mh, mw), bool); f0 = int(P.warp(.46)*FPS)+4
    for x0, y0, x1, y1 in h['exclude']: ex[int(y0*mh):int(np.ceil(y1*mh)), int(x0*mw):int(np.ceil(x1*mw))] = 0
    get = lambda n: (np.frombuffer(zlib.decompress(M[min(n, len(M)-1)]), np.uint8).reshape(mh, mw) > 128) & ex
    q = [get(n) for n in range(f0, f0+40, 8)]; area = np.median([x.sum() for x in q])
    if area < .002*mw*mh: die('no person found at the start of the hero: check hero.seated, or look at the lighting')
    s = m['w']/mw; body = np.sqrt(area)*s; r = q[len(q)//2]; ys, xs = np.where(r); keep = cv2.morphologyEx(r.astype(np.uint8), cv2.MORPH_OPEN, np.ones((7, 7))); ys, xs = np.where(keep); top = ys.min(); ax = xs[ys < top+max(4, .07*np.sqrt(area))].mean()*s; ay = top*s+.05*body
    k0 = comp.BODY/body*h.get('zoom', 1.); need = max(comp.W/m['w'], comp.H/m['h'])
    if k0 < need: print(f'NOTE: the person is large in the hero ({need/k0:.2f}x bigger on screen than planned); a wider shot works better'); k0 = need
    if k0 > 1.3: print(f'WARNING: the person is small in the hero, so it is enlarged {k0*comp.GROW:.1f}x and may look soft')
    tx = np.clip(comp.CX-ax*k0, comp.W-m['w']*k0, 0); ty = np.clip(comp.PY-ay*k0, comp.H-m['h']*k0, 0); cx, cy = tx+ax*k0, ty+ay*k0
    tops = []; end = P.t['end']
    for n in range(f0, P.nf, 3): y = np.where(cv2.erode(get(n).astype(np.uint8), np.ones((3, 3))).any(1))[0]; tops.append((n/FPS, y.min()*s if len(y) else ay))
    for grow in (comp.GROW, 1.44, 1.36, 1.28, 1.2, 1.12):
        hi = min(cy+(y-ay)*k0*grow**((t/end)**.95) for t, y in tops)
        if hi >= 12: break
    if hi < 0: print(f'WARNING: raised hands go {-hi:.0f} px out of the top; lower hero.zoom (now {h.get("zoom", 1.)})')
    m.update(ax=float(ax), ay=float(ay), k0=float(k0), cx=float(cx), cy=float(cy), grow=grow, lift=float(np.clip(1.75*(.0806/max(m['luma'], .01))**.72, .5, 2.4)*h.get('brightness', 1.))); json.dump(m, open(P.work+'/hero.json', 'w'))
    print(f'framing: person at {cx:.0f},{cy:.0f}, push-in {grow}x, highest hand {hi:.0f}px from the top, brightness x{m["lift"]:.2f}')
    cap = cv2.VideoCapture(P.work+'/hero.mp4'); fr = []
    for n in np.linspace(f0, P.nf-2, 10).astype(int):
        cap.set(1, int(n)); f = cv2.resize(cap.read()[1], (mw, mh), interpolation=cv2.INTER_AREA).astype(np.float32); f = np.minimum(f*np.clip(.3/max(m['luma'], .01), 1, 3), 255)
        g = get(int(n)); f[g] = f[g]*.5+np.float32([60, 60, 255])*.5; fr.append(label(f.astype(np.uint8), f'{n/FPS:.1f}s', 420 if mh > mw else 230))
    sheet(fr, 5, job+'/look/cutout.jpg')

def prep_shots(job, P):
    c = P.c; D = P.work+'/shots'; os.makedirs(D, exist_ok=True); ids = [q['id'] for q in c['shots']]
    if len(set(ids)) != len(ids): die('two shots have the same id')
    def go(q):
        i = c['clips'].get(q['clip']) or die(f"shot {q['id']}: no clip {q['clip']}"); left = i['dur']-q['t']; sp = q.get('speed')
        if left < .15: die(f"shot {q['id']} starts at {q['t']}s but the clip is {i['dur']:.1f}s long")
        if not sp: sp = 1. if i['fps'] < 47 or i['pic'] else float(np.clip(left/2.4, .4, .7))
        x0, y0, x1, y1 = q['box']
        if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1): die(f"shot {q['id']}: box must be [left, top, right, bottom] between 0 and 1")
        key = sig(i['file'], q['t'], q['box'], sp); f = f"{D}/{q['id']}.mp4"; kf = f+'.key'; secs = round(min(3.9, left/sp), 2)
        if not (os.path.exists(f) and os.path.exists(kf) and open(kf).read() == key):
            w, h = (x1-x0)*i['w'], (y1-y0)*i['h']; z = 620/max(w, h); ow, oh = [max(16, int(v*z)//2*2) for v in (w, h)]
            fw, fh = round(ow/(x1-x0)/2)*2, round(oh/(y1-y0)/2)*2; L = min(int(x0*fw)//2*2, fw-ow), min(int(y0*fh)//2*2, fh-oh)
            if min(L) < 0: L = (0, 0); ow, oh = min(ow, fw), min(oh, fh)
            pull(i, q['t'], secs*sp, f'setpts=PTS/{sp:.3f},fps={FPS}', fw, fh, ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', *TAG, f], crop=(*L, ow, oh)); open(kf, 'w').write(key)
            if not cv2.VideoCapture(f).read()[0]: die(f"shot {q['id']} came out empty")
        return secs
    with ThreadPoolExecutor(4) as x:
        for q, s in zip(c['shots'], x.map(go, c['shots'])): q['secs'] = s
    save(job, c); print(f"{len(ids)} moments ready for {comp.EVENTS} places"); shot_sheet(job, c)

def cmd_prep(a):
    P = comp.Project(a.job)
    with ThreadPoolExecutor(2) as x: j = [x.submit(prep_shots, a.job, P), x.submit(prep_hero, a.job, P)]; [k.result() for k in j]
    comp.plan(comp.Project(a.job)); print('next: wall still')
def ready(job):
    if not os.path.exists(job+'/work/matte.bin') or not os.path.exists(job+'/work/shots'): die('run "wall prep" first')
def cmd_plan(a):
    P = comp.Project(a.job); [print(f"{k:2d}  {e['tb']:5.2f}-{e['te']:5.2f}s  at x{e['x']} y{e['y']}  {e['n']}") for k, e in enumerate(comp.plan(P))]; print('To move one: "pins": {"<number>": "<shot id>"} in project.json')

def cmd_still(a):
    ready(a.job); P = comp.Project(a.job); T = [float(x) for x in a.times.split(',')] if a.times else [round(P.warp(x), 2) for x in (.10, .40, .95, 1.5, 3.4, 5.4, 6.6, 7.6, 9.1, 10.5)]
    k = max(1, min(4, len(T))); D = a.job+'/previews'
    if a.one:
        p = comp.Painter(P)
        for t in T: cv2.imwrite(f'{D}/{t:05.2f}.jpg', p.frame(min(int(t*FPS+.01), P.nf-1)), [1, 93])
        return
    J = [subprocess.Popen([sys.executable, __file__, 'still', a.job, ','.join(map(str, T[j::k])), '--one']) for j in range(k)]
    if any(j.wait() for j in J): die('preview failed')
    fr = [label(cv2.imread(f'{D}/{t:05.2f}.jpg'), f'{t}s', 640 if len(T) < 5 else 520) for t in T]; sheet(fr, min(len(T), 5 if len(T) > 6 else 3), a.job+'/look/preview.jpg')

def sound(job, P):
    m = P.c['music']; W = P.work; d = P.t['end']; out = W+'/sound.m4a'; end = f'apad,atrim=0:{d:.3f},afade=t=out:st={d-.175:.3f}:d=0.175'
    if m.get('file'):
        e = run(['ffmpeg', '-nostdin', '-hide_banner', '-ss', str(m.get('start', 0)), '-t', str(d), '-i', m['file'], '-vn', '-af', 'ebur128=peak=true', '-f', 'null', '-']).stderr.decode()
        I = float(re.findall(r'I:\s+(-?[\d.]+) LUFS', e)[-1]); pk = float((re.findall(r'Peak:\s+(-?[\d.]+) dBFS', e) or ['0'])[-1]); g = min(-14-I, -1-pk)
        ff('-ss', m.get('start', 0), '-t', d, '-i', m['file'], '-vn', '-af', f'volume={g:.2f}dB,aresample=48000,{end}', '-ac', 2, '-c:a', 'aac', '-b:a', '256k', out); return out
    if not P.c.get('sfx'): print('NOTE: no sound in the file. It is timed to the trend sound: add that in Instagram, starting from its very beginning'); return None
    S = os.path.expanduser(P.c['sfx']); add = [(f, t, s, l, v) for f, t, s, l, v in (('fortextshowcase.mp3', P.warp(.33), .19, .5, .4), ('transition.mp3', P.t['color'], 0, 1.9, .5), ('fortextshowcase.mp3', P.t['thanks'], .19, .5, .5), ('keyboard.mp3', P.t['switch'], .44, .35, .6)) if os.path.exists(f'{S}/{f}')]
    if not add: print('WARNING: no known sound effects in that folder: the video is silent'); return None
    i = []; g = ''
    for k, (f, t, s, l, v) in enumerate(add): i += ['-i', f'{S}/{f}']; g += f'[{k}:a]atrim={s}:{s+l},asetpts=PTS-STARTPTS,volume={v},aformat=channel_layouts=stereo:sample_rates=48000,adelay={int(t*1000)}:all=1[a{k}];'
    ff(*i, '-filter_complex', g+''.join(f'[a{k}]' for k in range(len(add)))+f'amix={len(add)}:normalize=0,{end}[o]', '-map', '[o]', '-c:a', 'aac', '-b:a', '256k', out); print('NOTE: no music, only a few sound effects'); return out

def cmd_render(a):
    ready(a.job); P = comp.Project(a.job); comp.plan(P); W = P.work; out = os.path.expanduser(P.c['out']); k = max(2, min(5, (os.cpu_count() or 4)//2)); e = np.linspace(0, P.nf, k+1).astype(int)
    J = [subprocess.Popen([sys.executable, HERE+'/comp.py', a.job, str(e[j]), str(e[j+1]), f'{W}/part{j}.mp4']) for j in range(k)]; au = sound(a.job, P)
    if any([j.wait() for j in J]): die('render failed')
    open(W+'/parts.txt', 'w').write(''.join(f"file 'part{j}.mp4'\n" for j in range(k)))
    ff('-f', 'concat', '-safe', 0, '-i', W+'/parts.txt', *(['-i', au, '-map', '0:v', '-map', '1:a'] if au else []), '-c', 'copy', '-t', f'{P.nf/FPS:.4f}', '-movflags', '+faststart', out)
    for j in range(k): os.remove(f'{W}/part{j}.mp4')
    i = probe(out); cap = cv2.VideoCapture(out); fr = []; n = 0; dark = 0
    while 1:
        ok, f = cap.read()
        if not ok: break
        dark += f.mean() < 4
        if n % 6 == 0: fr.append(label(f, f'{n/FPS:.2f}', 200))
        n += 1
    ok = lambda b: 'ok' if b else 'PROBLEM'; print(f"size {i['w']}x{i['h']}: {ok(i['w'] == i['h'] == 1080)}\nframes {n} of {P.nf}: {ok(n == P.nf)}\nblack frames {dark}: {ok(dark == 0)}")
    if au:
        r = run(['ffmpeg', '-nostdin', '-hide_banner', '-i', out, '-vn', '-af', 'ebur128=peak=true', '-f', 'null', '-']).stderr.decode(); print('loudness', re.findall(r'I:\s+(-?[\d.]+) LUFS', r)[-1], 'LUFS, peak', re.findall(r'Peak:\s+(-?[\d.]+) dBFS', r)[-1], 'dBFS')
    sheet(fr, 11, a.job+'/look/final.jpg'); print(f'video: {out} ({n/FPS:.1f} s, {os.path.getsize(out)/1e6:.0f} MB)')


p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='cmd', required=True)
q = s.add_parser('new'); q.add_argument('job'); q.add_argument('--hero', required=True); q.add_argument('--clips', nargs='+', required=True); q.add_argument('--music'); q.add_argument('--empty'); q.add_argument('--force', action='store_true')
for k, v in dict(top1='Thank you', big1='2026', top2='Hello', big2='2027').items(): q.add_argument('--'+k, default=v)
q = s.add_parser('look'); q.add_argument('job'); q.add_argument('what'); q.add_argument('frm', type=float); q.add_argument('to', type=float)
q = s.add_parser('still'); q.add_argument('job'); q.add_argument('times', nargs='?'); q.add_argument('--one', action='store_true')
q = s.add_parser('timing'); q.add_argument('job'); q.add_argument('start', type=float)
for k in ('prep', 'plan', 'render'): s.add_parser(k).add_argument('job')
def cmd_timing(a):      # use another part of the song: finds the beats again from <start>
    c = json.load(open(a.job+'/project.json')); on, ln = onsets(c['music']['file'] or die('no music in this project'), a.start+30); ln = probe_len(c['music']['file']); c['music']['start'] = a.start; c['timing'] = timing(on, ln, a.start); save(a.job, c); print({k: v for k, v in c['timing'].items() if k != 'onsets'})
def probe_len(f): return float(run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', f]).stdout)
if __name__ == '__main__':
    a = p.parse_args(); os.makedirs(C, exist_ok=True); a.job = os.path.abspath(os.path.expanduser(a.job)); globals()['cmd_'+a.cmd](a)
