"""Frame painter for the memory wall. Used by wall.py; as a script it renders one range: comp.py <job> <first> <last> <out.mp4>

Times in SLOTS and the other constants are "template time", measured on the reel this look comes from.
Project.warp() stretches them onto the real song, so moving timing.color / thanks / switch / end moves everything with it.
"""
import cv2, numpy as np, skia, sys, os, subprocess, json, random, zlib, pickle, hashlib
cv2.setNumThreads(2)
W = H = 1080; FPS = 24
TEMPLATE = dict(color=1.333, thanks=3.83, switch=9.32, end=13.375)
CX, PY, TXY = 540, 405, 612                 # where the head sits, and the middle of the text
GROW = 1.52                                 # how far the slow push-in goes over the whole reel
BODY = 361.                                 # size of the seated person on screen at the start (sqrt of area, px)
# x, y, size, depth, [template times a new clip appears here], time the slot goes empty
SLOTS = [(150,130,240,1.5,[.46,3.28,6.10],8.2),(405,95,190,1.2,[.60,2.57,5.44],7.7),(930,130,245,1.5,[.46,4.66,6.62],8.9),
    (315,305,160,1.1,[.72,3.82],8.6),(770,300,165,1.1,[.82,3.28,6.44],7.9),(100,375,200,1.35,[.60,3.0],7.2),
    (975,375,205,1.35,[.72,2.57,5.86],8.4),(112,615,200,1.3,[.82,4.04],7.96),(968,625,200,1.3,[.98,3.57,6.28],7.6),
    (140,880,240,1.4,[.46,1.72,5.03],8.7),(925,890,250,1.4,[.60,4.39],8.1),(345,985,175,1.2,[.72,3.94,6.44],7.8),
    (670,95,190,1.2,[.46,1.79,5.32],9.05)]
EVENTS = sum(len(s[4]) for s in SLOTS)      # 35 clip appearances
sm = lambda x: np.clip(x, 0, 1)**2*(3-2*np.clip(x, 0, 1))


class Project:
    def __init__(s, job):
        s.job = job; s.work = job+'/work'; s.c = json.load(open(job+'/project.json')); t = s.c['timing']
        s.t = {k: float(t[k]) for k in TEMPLATE}; s.nf = int(round(s.t['end']*FPS))
        s.a = [0]+list(TEMPLATE.values()); s.b = [0]+[s.t[k] for k in TEMPLATE]
        s.on = t.get('onsets', [])
    def warp(s, x): return float(np.interp(x, s.a, s.b))
    def unwarp(s, x): return float(np.interp(x, s.b, s.a))
    def snap(s, x):                         # a clip lands on the nearest sound if one is close enough to belong to it
        y = s.warp(x); n = min(s.on, key=lambda o: abs(o-y), default=None)
        return n if n is not None and abs(n-y) <= .07 else y


def plan(P, fresh=False):
    """Which moment goes in which place. Shuffled so moments of one clip are not side by side at the same time."""
    ev = []
    for i, (x, y, z, d, b, e) in enumerate(SLOTS):
        for j, tb in enumerate(b):
            ev.append(dict(tb=P.snap(tb), te=P.snap(b[j+1]) if j+1 < len(b) else P.warp(e), x=x, y=y, sz=z, p=d, i=i))
    ev.sort(key=lambda e: (e['tb'], e['i'])); shots = {q['id']: q for q in P.c['shots']}; ids = list(shots)
    if not ids: raise SystemExit('project.json has no shots')
    pins = {int(k): v for k, v in P.c.get('pins', {}).items()}
    for k, v in pins.items():
        if v not in shots or not 0 <= k < EVENTS: raise SystemExit(f'pins: "{k}": "{v}" is not a place 0-{EVENTS-1} and a shot id')
    key = hashlib.md5(json.dumps([ids, [q['clip'] for q in shots.values()], [q.get('secs') for q in shots.values()], P.t, P.on, P.c.get('pins', {})]).encode()).hexdigest()
    f = P.work+'/order.json'
    if not fresh and os.path.exists(f):
        o = json.load(open(f))
        if o['key'] == key:
            for e, n in zip(ev, o['names']): e['n'] = n
            return ev
    N = max(EVENTS, len(ids)); n0 = [ids[k % len(ids)] for k in range(N)]
    for k, v in pins.items():
        j = n0.index(v) if v in n0 else k; n0[j], n0[k] = n0[k], v
    live = [(e['tb'], e['te']) for e in ev]; near = np.zeros((N, N))
    for i, a in enumerate(ev):
        for j, b in enumerate(ev):
            if i != j: near[i, j] = max(0, min(a['te'], b['te'])-max(a['tb'], b['tb']))*(1+4*(np.hypot(a['x']-b['x'], a['y']-b['y']) < 620))
            if i != j and a['i'] == b['i']: near[i, j] = .6     # the same place shouldn't show one clip twice in a row
    R = random.Random(7); num = {n: k for k, n in enumerate(ids)}; cl = {c: k for k, c in enumerate(dict.fromkeys(q['clip'] for q in shots.values()))}
    CL = np.array([cl[shots[n]['clip']] for n in ids]); SEC = np.array([shots[n].get('secs', 9.) for n in ids]); ln = np.zeros(N); ln[:EVENTS] = [b-a for a, b in live]
    v = np.array([num[n] for n in n0])
    def cost(v):
        same = CL[v][:, None] == CL[v][None]; twin = v[:, None] == v[None]
        return (near*same).sum()/2+(near*twin).sum()*4+2*np.maximum(0, ln-SEC[v]*1.6).sum()
    c = cost(v); best = (c, v.copy()); T = 2.; free = [k for k in range(N) if k not in pins]
    for _ in range(14000 if len(free) > 1 else 0):
        i, j = R.sample(free, 2)
        if v[i] == v[j]: continue
        v[i], v[j] = v[j], v[i]; d = cost(v)
        if d <= c or R.random() < np.exp((c-d)/T): c = d
        else: v[i], v[j] = v[j], v[i]
        if c < best[0]: best = (c, v.copy())
        T = max(.01, T*.9994)
    names = [ids[k] for k in best[1][:EVENTS]]; json.dump(dict(key=key, names=names), open(f, 'w'))
    for e, n in zip(ev, names): e['n'] = n
    return ev


def load_matte(work): return pickle.load(open(work+'/matte.bin', 'rb'))
def font(P):
    for f in (P.c.get('font'), os.path.expanduser('~/ashai/reel-style-kit/brand/ClashDisplay-Variable.ttf'), os.path.join(os.path.dirname(__file__), '../assets/ArchivoBlack.ttf')):
        if not f: continue
        f = os.path.expanduser(f); F = skia.Typeface.MakeFromFile(f) if os.path.exists(f) else None
        if not F:
            if f == P.c.get('font'): raise SystemExit('cannot open the font '+f)
            continue
        V = skia.FontArguments.VariationPosition
        if F.getVariationDesignParameters(): F = F.makeClone(skia.FontArguments().setVariationDesignPosition(V(V.Coordinates([V.Coordinate(int.from_bytes(b'wght', 'big'), 700)])))) or F
        return F
def feather(w, h):
    q = .27*min(w, h); x = np.minimum(np.arange(w)+.5, w-np.arange(w)-.5)/q; y = np.minimum(np.arange(h)+.5, h-np.arange(h)-.5)/q
    return sm(1-np.sqrt(np.clip(1-x, 0, 1)[None]**2+np.clip(1-y, 0, 1)[:, None]**2)).astype(np.float32)
def grade_clip(f):          # calmer colour so daylight clips sit in the dark room
    f = f.astype(np.float32)/255; l = f@np.float32([.114,.587,.299]); f = l[..., None]+(f-l[..., None])*.80
    f = np.clip(f, 0, 1)**1.34; return f/(1+.34*f)*np.float32([.97,1,1])*1.10
def grade_room(f, lift):    # brings any room to the same low light, keeps lamps and screens glowing
    f = f.astype(np.float32)/255; l = (f@np.float32([.22,.50,.28]))[..., None]
    bl = np.clip((f[..., 0:1]-f[..., 1:2])*3, 0, 1); f = np.clip(l+(f-l)*(1-.22*bl), 0, None); f = f*lift/(1+.80*f.max(-1, keepdims=True))
    return np.clip(f, 0, 1.2)**1.12*np.float32([.94,1.03,1])+np.float32([.022,.014,.012])


class Painter:
    def __init__(s, P):
        s.P = P; s.ev = plan(P); s.m = json.load(open(P.work+'/hero.json')); s.F = font(P)
        s.cap = cv2.VideoCapture(P.work+'/hero.mp4'); s.pos = -1; s.last = None; s.mat = load_matte(P.work); s.clips = {}; s.fe = {}
        e = P.work+'/empty.png'; s.em = cv2.imread(e) if s.m['empty'] else None
        s.T0, s.T1, s.TC = P.warp(.33), P.warp(.46), P.t['color']; s.TI = s.TC-4/FPS; s.TY = P.t['thanks']; s.SW = P.t['switch']
        k = round(s.TY*FPS); s.flash = [(k, k+2), (k+5, k+7)]
        yy, xx = np.mgrid[0:H, 0:W].astype(np.float32); rr = np.sqrt(((xx-W/2)/(W/2))**2*.8+((yy-H/2)/(H/2))**2)
        s.VIG = (1-.55*sm((rr-.45)/1.0))[..., None].astype(np.float32); s.CA = sm((rr-.75)/.6)[..., None].astype(np.float32)
        s.keep = np.ones((s.m['mh'], s.m['mw']), np.float32)
        for x0, y0, x1, y1 in P.c['hero'].get('exclude', []): s.keep[int(y0*s.m['mh']):int(np.ceil(y1*s.m['mh'])), int(x0*s.m['mw']):int(np.ceil(x1*s.m['mw']))] = 0
        s.keep = cv2.GaussianBlur(s.keep, (0, 0), 1.5)
    def z(s, t): return s.m['grow']**((max(t, 0)/s.P.t['end'])**.95)
    def hero(s, n):
        if s.pos > n or n-s.pos > 40: s.cap.set(cv2.CAP_PROP_POS_FRAMES, n); s.pos = n-1
        while s.pos < n:
            ok, f = s.cap.read(); s.pos += 1
            if ok: s.last = f
        m = np.frombuffer(zlib.decompress(s.mat[min(n, len(s.mat)-1)]), np.uint8).reshape(s.m['mh'], s.m['mw'])
        return s.last, (m*s.keep).astype(np.uint8)
    def clip(s, n):
        if n not in s.clips:
            c = cv2.VideoCapture(f'{s.P.work}/shots/{n}.mp4'); a = []
            while 1:
                ok, f = c.read()
                if not ok: break
                a.append(f)
            if not a: raise SystemExit(f'shot {n} is empty: run prep again')
            s.clips[n] = a
        return s.clips[n]
    def text(s, t):
        sf = np.zeros((H, W, 4), np.uint8)
        if t < s.TC: return None
        x = s.P.c['text']; u = skia.Surface(sf); c = u.getCanvas(); z = 1.14*(1+.10*t/s.P.t['end']); c.translate(CX, TXY); c.scale(z, z)
        def line(tx, size, sx, emb, tr, y, al, room, ref=None):
            if not (ref or tx): return
            def widths(size):
                f = skia.Font(s.F, size); f.setScaleX(sx); f.setSubpixel(True); f.setEdging(skia.Font.Edging.kAntiAlias); return f, [f.measureText(ch)*(tr if (ref or tx).isdigit() else tr+.05) for ch in (ref or tx)]
            f, ws = widths(size)
            if sum(ws) > room: size *= room/sum(ws); f, ws = widths(size)
            q = -sum(ws)/2
            for ch, wd in zip(tx, ws): c.drawString(ch, q, y, f, skia.Paint(Color=skia.Color(255,255,255,int(255*al)), AntiAlias=True, Style=skia.Paint.kStrokeAndFill_Style, StrokeWidth=emb)); q += wd
        a, b = x.get('big1', ''), x.get('big2') or x.get('big1', ''); typed = t >= s.SW+.08 or a == b
        cur = a if t < s.SW else b if typed else os.path.commonprefix([a, b])
        line(cur, 136, 1.32, 3.2, .97, 46, 1, 640, b if t >= s.SW else a); q = s.P.unwarp(t)
        if t >= s.TY and q < 8.95: line(x.get('top1', ''), 40, 1.28, 1.1, .99, -76, 1-sm((q-8.2)/.75), 520)
        if t >= s.SW+.08: line(x.get('top2', ''), 40, 1.28, 1.1, .99, -76, 1, 520)
        u.flushAndSubmit(); return sf[..., 3].astype(np.float32)/255
    def frame(s, n):
        t = n/FPS; q = s.P.unwarp(t); bw = t < s.TI; m = s.m; g = s.z(t); cx, cy = m['cx'], m['cy']
        k = m['k0']*g; A = np.float32([[k, 0, cx-m['ax']*k], [0, k, cy-m['ay']*k]])
        h, mt = s.hero(max(n, int(np.ceil(s.T1*FPS)))); src = s.em if t < s.T0 and s.em is not None else h
        o = grade_room(cv2.warpAffine(src, A, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), m['lift']); per = o.copy()
        Am = A.copy(); Am[:, :2] *= m['w']/m['mw']; ma = cv2.warpAffine(mt, Am, (W, H), flags=cv2.INTER_LINEAR).astype(np.float32)/255; sil = ma
        o *= s.VIG*(.80 if s.TC < t and q < 8.5 else .80+.20*sm((q-8.5)/1.2) if q >= 8.5 else 1)
        live = [e for e in s.ev if e['tb'] <= t < e['te']+.12]
        for n_ in set(s.clips)-{e['n'] for e in live}: del s.clips[n_]
        for e in sorted(live, key=lambda e: e['p']):
            a = s.clip(e['n']); i = int((t-e['tb'])*FPS); L = len(a)-1
            if L > 0: i %= 2*L; i = i if i <= L else 2*L-i              # short moments play forwards then backwards
            else: i = 0
            f = a[i]; hh, ww = f.shape[:2]; r = (g/s.z(e['tb']))**(e['p']*1.25); z = e['sz']*1.2/np.sqrt(ww*hh)*r
            x, y = cx+(e['x']-cx)*r, cy+(e['y']-cy)*r; w, h2 = ww*z, hh*z; x0, y0 = x-w/2, y-h2/2
            X0, Y0, X1, Y1 = [int(v) for v in (max(x0, 0), max(y0, 0), min(x0+w+1, W), min(y0+h2+1, H))]
            if X1-X0 < 4 or Y1-Y0 < 4: continue
            if (ww, hh) not in s.fe: s.fe[ww, hh] = feather(ww, hh)
            M = np.float32([[z, 0, x0-X0], [0, z, y0-Y0]]); sz = (X1-X0, Y1-Y0)
            im = grade_clip(cv2.warpAffine(f, M, sz, flags=cv2.INTER_AREA if z < .7 else cv2.INTER_LINEAR)); al = cv2.warpAffine(s.fe[ww, hh], M, sz)
            j = round((t-e['tb'])*FPS); al = al*[.62,.95,1,1][min(j, 3)]*(.96 if t < e['te'] else max(0, .96-(t-e['te'])*8))
            fl = ([.85,.55,.28,.12,.04] if bw else [.38,.2,.08,.03,0])[j] if j < 5 else 0
            im = im*(1-fl)+fl*.88; al = al[..., None]*(.74 if bw else 1); o[Y0:Y1, X0:X1] = o[Y0:Y1, X0:X1]*(1-al)+im*al
        if t >= s.T0 or s.em is None: ma = ma[..., None]; o = o*(1-ma)+per*(.25*s.VIG+.9)*ma
        b = cv2.GaussianBlur(np.clip(cv2.resize(o, (W//4, H//4), interpolation=cv2.INTER_AREA)-.42, 0, 1), (0, 0), 14); o = o+cv2.resize(b, (W, H))*.62
        if not bw:
            R = o.copy()
            for ch, k in ((0, 1.008), (2, .992)): R[..., ch] = cv2.warpAffine(o[..., ch], np.float32([[k,0,W/2*(1-k)],[0,k,H/2*(1-k)]]), (W, H), borderMode=cv2.BORDER_REPLICATE)
            o = o*(1-s.CA)+R*s.CA
        if t < s.TC:                                                     # black and white opening, then a 4-frame negative
            l = (o@np.float32([.30,.40,.30]))[..., None]*1.15*(.45 if q < .08 else .7 if q < .20 else 1); o = l*np.float32([.94,1,.97])
            if not bw: o = np.clip(1-l*1.05, 0, 1)**.8*np.float32([.92,.95,.76])
        tx = s.text(t)
        if tx is not None and tx.any():
            tx = tx[..., None]; sh = cv2.GaussianBlur(cv2.resize(tx, (W//4, H//4)), (0, 0), 7); o = o*(1-.30*cv2.resize(sh, (W, H))[..., None]); o = o*(1-tx)+tx*.985
        if s.T0 <= t < s.T1 or any(a <= n < b for a, b in s.flash):      # white silhouette flash
            v = cv2.GaussianBlur(sil, (0, 0), 1.6)[..., None]*(.86 if t < s.T1 else .97); o = o*(1-v)+v*np.float32([.93,.97,.95])
        gr = np.random.default_rng(n).normal(0, .007, (H//2, W//2)).astype(np.float32); o = o+cv2.resize(gr, (W, H))[..., None]
        return (np.clip(o, 0, 1)*255+.5).astype(np.uint8)


if __name__ == '__main__':
    P = Project(sys.argv[1]); a, b, out = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]; p = Painter(P)
    ff = subprocess.Popen(['ffmpeg','-nostdin','-v','error','-y','-f','rawvideo','-pix_fmt','bgr24','-s',f'{W}x{H}','-r',str(FPS),'-i','pipe:0','-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
        '-c:v','libx264','-preset','medium','-crf','14','-g','24','-threads','2','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709',out], stdin=subprocess.PIPE)
    for n in range(a, b): ff.stdin.write(p.frame(n).tobytes())
    ff.stdin.close(); sys.exit(ff.wait())
