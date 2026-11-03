#!/usr/bin/env python3
"""Montador do Produtor de Video (v6) — Notícias, Quarto e Shopee.

uso: render.py <pasta_pacote> <saida.mp4>
A pasta tem pacote.json + narracao.wav + mídias (img_*.jpg, video_produto.mp4) e,
opcionalmente, trilha.mp3. Sem trilha no pacote, sorteia uma de assets/trilhas;
sem nenhuma, gera uma trilha neutra.

Regras por variante:
- noticia: selo da marca (lâmpada + "O Quarto das ideias") + etiqueta NOTÍCIA + crédito da fonte;
           fotos com movimento, tempo da fala dividido igualmente entre elas.
- quarto : sem logo; mesmas fotos com movimento.
- shopee : sem logo. Com vídeo do produto: o vídeo é a base e o áudio dele é TROCADO pela
           narração + trilha. Sem vídeo: slides rápidos (~1,6 s) com movimento.
           Legenda perto do meio da tela.
"""
import json, subprocess, sys, re, math, wave, struct, difflib, unicodedata, random, time
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

AQUI = Path(__file__).resolve().parent
ASS = AQUI / "assets"
FONTES = ASS / "fontes"
OSW, INTB, INTM = str(FONTES / "Oswald-700.ttf"), str(FONTES / "Inter-Bold.otf"), str(FONTES / "Inter-Medium.otf")
W, H, FPS = 1080, 1920, 30
PRE, POS = 0.35, 1.0
AZUL, AMARELO = (24, 42, 92), (242, 194, 15)


def sh(cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(" ".join(map(str, cmd[:4])) + "...\n" + r.stderr[-2500:])
    return r


def dur(p):
    return float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]).stdout)


def dims(p):
    o = sh(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", p]).stdout.strip()
    w, h = o.split("x")[:2]
    return int(w), int(h)


def trilha_sintetica(p, seg, sr=44100):
    beat = 60 / 100
    prog = [(220.0, 277.18, 329.63), (196.0, 246.94, 293.66), (174.61, 220.0, 261.63), (196.0, 246.94, 329.63)]
    buf = bytearray()
    for k in range(int(seg * sr)):
        t = k / sr; b = t / beat; ac = prog[int(b // 4) % 4]; fb = b % 1
        pad = sum(math.sin(2 * math.pi * f * t) + 0.3 * math.sin(4 * math.pi * f * t) for f in ac) * 0.12
        bass = math.sin(math.pi * ac[0] * t) * 0.35 * math.exp(-3 * fb)
        kick = math.sin(2 * math.pi * (55 + 120 * math.exp(-30 * fb * beat)) * t) * math.exp(-48 * fb * beat) * 0.9
        env = min(1, t / 1.0, (seg - t) / 1.5)
        buf += struct.pack("<h", int(max(-1, min(1, (pad + bass + kick) * env * 0.55)) * 32767))
    with wave.open(str(p), "w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(bytes(buf))


def escolher_trilha(pac, tmp, seg):
    for nome in ("trilha.mp3", "trilha.wav", "trilha.m4a"):
        if (pac / nome).exists():
            return pac / nome
    banco = [f for f in (ASS / "trilhas").glob("*") if f.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg")]
    if banco:
        return random.choice(banco)
    trilha_sintetica(tmp / "trilha.wav", seg + 0.5)
    return tmp / "trilha.wav"


# ---------- camada fixa ----------
def camada(p, variante, creditos, marca):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0)); px = im.load()
    topo = 760 if variante != "shopee" else 520
    for y in range(H):
        a = 0
        if y < topo: a = int(185 * (1 - y / topo) ** 1.2)
        if y > 1100: a = max(a, int(200 * ((y - 1100) / (H - 1100)) ** 1.1))
        for x in range(W): px[x, y] = (8, 10, 22, a)
    d = ImageDraw.Draw(im)
    if marca:
        x0, y0, x1, y1 = 70, 130, 1010, 268
        d.rounded_rectangle((x0 + 8, y0 + 10, x1 + 8, y1 + 10), 14, fill=(0, 0, 0, 110))
        d.rounded_rectangle((x0, y0, x1, y1), 14, fill=(255, 255, 255, 250), outline=(14, 16, 30, 255), width=5)
        logo = Image.open(ASS / "marca" / "logo_lampada.png").convert("RGBA"); logo = logo.crop(logo.getbbox())
        lh = y1 - y0 - 30; logo = logo.resize((int(logo.width * lh / logo.height), lh), Image.LANCZOS)
        im.alpha_composite(logo, (x0 + 34, y0 + 15))
        xd = x0 + 34 + logo.width + 34
        d.rectangle((xd, y0 + 30, xd + 6, y1 - 30), fill=AZUL + (255,))
        d.text((xd + 34, (y0 + y1) // 2), "O Quarto das ideias", font=ImageFont.truetype(OSW, 74), fill=(18, 20, 34, 255), anchor="lm")
        fe = ImageFont.truetype(INTB, 34); et = "NOTÍCIA"; bw = d.textlength(et, font=fe) + 44
        d.rounded_rectangle((x0, y1 + 18, x0 + bw, y1 + 74), 10, fill=AMARELO + (255,))
        d.text((x0 + 22, y1 + 46), et, font=fe, fill=AZUL + (255,), anchor="lm")
    if variante != "shopee":
        d.rounded_rectangle((70, 1748, 110, 1756), 4, fill=AMARELO + (255,))
        d.text((126, 1722), "@oquartodasideias", font=ImageFont.truetype(INTB, 42), fill=(255, 255, 255, 255))
    if creditos:
        d.text((W - 70, 1730), creditos, font=ImageFont.truetype(INTM, 26), fill=(255, 255, 255, 160), anchor="ra")
    im.save(p)


def ajustar(src, dst, centro_y=None):
    """Foto fora do formato 9:16 (produto, matéria) entra inteira sobre fundo desfocado."""
    im = Image.open(src).convert("RGB")
    if abs(im.width / im.height - W / H) < 0.08:
        im.resize((W, H), Image.LANCZOS).save(dst, quality=92); return
    fundo = im.copy(); esc = max(W / fundo.width, H / fundo.height)
    fundo = fundo.resize((int(fundo.width * esc) + 1, int(fundo.height * esc) + 1), Image.LANCZOS)
    fundo = fundo.crop(((fundo.width - W) // 2, (fundo.height - H) // 2, (fundo.width - W) // 2 + W, (fundo.height - H) // 2 + H))
    fundo = fundo.filter(ImageFilter.GaussianBlur(40)).point(lambda v: int(v * 0.55))
    esc = min((W - 60) / im.width, 1250 / im.height); im = im.resize((int(im.width * esc), int(im.height * esc)), Image.LANCZOS)
    cy = centro_y or 960
    fundo.paste(im, ((W - im.width) // 2, max(0, cy - im.height // 2)))
    fundo.save(dst, quality=92)


def ts(s):
    s = max(0, s); return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"


def norm(w):
    w = unicodedata.normalize("NFD", w.lower()); w = "".join(c for c in w if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]", "", w)


def alinhar(roteiro, whisper):
    a = [norm(w) for w in roteiro]; b = [norm(x["w"]) for x in whisper]
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False); tempos = [None] * len(roteiro)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1): tempos[i1 + k] = (whisper[j1 + k]["s"], whisper[j1 + k]["e"])
        elif tag == "replace":
            s0, e0 = whisper[j1]["s"], whisper[j2 - 1]["e"]; n = i2 - i1
            for k in range(n): tempos[i1 + k] = (s0 + (e0 - s0) * k / n, s0 + (e0 - s0) * (k + 1) / n)
    for i, t in enumerate(tempos):
        if t is None:
            ant = next((tempos[j][1] for j in range(i - 1, -1, -1) if tempos[j]), 0.0)
            prox = next((tempos[j][0] for j in range(i + 1, len(tempos)) if tempos[j]), ant + 0.3)
            tempos[i] = (ant, max(ant + 0.05, prox))
    return tempos, sm.ratio()


def legendas(cenas, palavras, tempos, desloc, total, p, variante, marca):
    y_man = 470 if marca else 250                     # manchete
    y_leg = 1010 if variante == "shopee" else 1400   # legenda: Shopee perto do meio da tela
    tam_leg = 82 if variante == "shopee" else 74
    hdr = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Manchete,Oswald,104,&H00FFFFFF,&H00FFFFFF,&H00160A08,&H64000000,-1,0,0,0,100,100,0,0,1,0,6,7,80,80,0,1
Style: Legenda,Inter,{tam_leg},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,7,3,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    AM = "&H000FC2F2&"; ev = []
    t = [(s + desloc, e + desloc) for s, e in tempos]
    for k, c in enumerate(cenas):
        ini = t[c["i0"]][0] - 0.15
        fim = (t[cenas[k + 1]["i0"]][0] - 0.2) if k + 1 < len(cenas) else total
        l1, l2 = (c["manchete"].split("\n") + [""])[:2]
        ev.append(f"Dialogue: 1,{ts(ini)},{ts(fim)},Manchete,,0,0,0,,{{\\fad(200,160)\\move(80,{y_man + 50},80,{y_man},0,280)}}{l1.upper()}\\N{{\\c{AM}}}{l2.upper()}")
    fim_cena = {c["i1"] - 1 for c in cenas}; blocos, atual = [], []
    for i, w in enumerate(palavras):
        atual.append(i)
        if len(atual) == 3 or re.search(r"[,.?!]$", w) or i in fim_cena or i == len(palavras) - 1:
            blocos.append(atual); atual = []
    for bl in blocos:
        for j, i in enumerate(bl):
            partes = [(r"{\c" + AM + r"\fscx112\fscy112}" + palavras[k] + r"{\c&H00FFFFFF&\fscx100\fscy100}") if k == i else palavras[k] for k in bl]
            pop = r"{\fad(70,0)\t(0,90,\fscx106\fscy106)\t(90,180,\fscx100\fscy100)}" if j == 0 else ""
            s = t[i][0]; e = t[bl[j + 1]][0] if j + 1 < len(bl) else t[i][1] + 0.12
            ev.append(f"Dialogue: 0,{ts(s)},{ts(e)},Legenda,,0,0,0,,{{\\pos(540,{y_leg})}}{pop}{' '.join(partes)}")
    p.write_text(hdr + "\n".join(ev) + "\n", encoding="utf-8")


MOVS = ["z='min(zoom+0.0016,1.18)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
        "z='1.15':x='(iw-iw/zoom)*on/{f}':y='ih/2-(ih/zoom/2)'",
        "z='if(eq(on,0),1.2,max(zoom-0.0016,1.02))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'",
        "z='1.15':x='(iw-iw/zoom)*(1-on/{f})':y='ih/2-(ih/zoom/2)'",
        "z='1.15':x='iw/2-(iw/zoom/2)':y='(ih-ih/zoom)*on/{f}'"]


def main():
    pac, saida = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
    tmp = saida.parent / ("tmp_" + saida.stem); tmp.mkdir(parents=True, exist_ok=True)
    dados = json.loads((pac / "pacote.json").read_text())
    variante = dados.get("variante", "quarto")
    marca = dados.get("logo", variante == "noticia")
    log = {"id": dados.get("id"), "variante": variante, "logo": marca, "noticia_id": dados.get("fonte", {}).get("noticia_id", ""), "titulo": dados.get("titulo", ""), "legenda": dados.get("legenda", "")}

    palavras, cenas, i = [], [], 0
    for c in dados["cenas"]:
        ws = c["fala"].split(); c = dict(c, i0=i); palavras += ws; i += len(ws); c["i1"] = i; cenas.append(c)
    tempos, sem = alinhar(palavras, dados["palavras"])
    log["trava_semelhanca"] = round(sem, 3)
    if sem < 0.85:
        raise SystemExit(f"TRAVA DE NARRACAO reprovou no montador: {sem:.3f}")
    sh(["ffmpeg", "-y", "-i", pac / "narracao.wav", "-af", "aresample=44100,loudnorm=I=-16:TP=-1.5", tmp / "voz.wav"])
    fala = dur(tmp / "voz.wav"); total = PRE + fala + POS
    log.update({"fala_seg": round(fala, 2), "total_seg": round(total, 2)})

    arqs = sorted(f for f in pac.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".mp4", ".webp"))
    videos = [f for f in arqs if f.suffix.lower() == ".mp4"]
    fonte = [f for f in arqs if f.suffix.lower() != ".mp4" and ("produto" in f.name or "materia" in f.name)]
    pexels = [f for f in arqs if f.suffix.lower() != ".mp4" and f not in fonte]

    cred = ""
    if pexels and not (variante == "shopee" and videos): cred = "Fotos: Pexels"
    if variante == "noticia" and dados.get("fonte", {}).get("credito"):
        cred = "Fonte: " + dados["fonte"]["credito"] + (" · Pexels" if pexels else "")
    camada(tmp / "camada.png", variante, cred, marca)
    legendas(cenas, palavras, tempos, PRE, total, tmp / "legendas.ass", variante, marca)
    trilha = escolher_trilha(pac, tmp, total)
    ass = str(tmp / "legendas.ass").replace(":", r"\:"); fdir = str(FONTES).replace(":", r"\:")

    cmd = ["ffmpeg", "-y"]; fc = []
    if variante == "shopee" and videos:
        # ===== vídeo do produto como base; áudio original DESCARTADO (-an) =====
        v = videos[0]; vw, vh = dims(v)
        cmd += ["-an", "-stream_loop", "-1", "-t", f"{total:.3f}", "-i", v]
        if abs(vw / vh - W / H) < 0.06:
            fc.append(f"[0:v]fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,format=yuv420p[base]")
        else:
            fc.append(f"[0:v]fps={FPS},split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=30:2,eq=brightness=-0.18[bg];"
                      f"[b]scale={W}:1300:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[base]")
        n = 1; log["modo"] = "video_do_produto_com_audio_trocado"
    else:
        # ===== slides com movimento =====
        if variante == "shopee":
            base_lista = fonte + pexels or pexels
            corte = 1.6; T = 0.2
            qtd = max(4, math.ceil(total / (corte - T)))
            lista = [base_lista[k % len(base_lista)] for k in range(qtd)]
            durs = [corte] * qtd
            log["modo"] = "slides_rapidos"
        else:
            lista = fonte + pexels; qtd = len(lista); T = 0.35
            corte = total / qtd; durs = [corte + (T if k < qtd - 1 else 0) for k in range(qtd)]
            log["modo"] = "fotos_tempo_dividido"
        cache = {}
        for k, f in enumerate(lista):
            if f not in cache:
                cache[f] = tmp / f"m{len(cache):02d}.jpg"; ajustar(f, cache[f])
            cmd += ["-loop", "1", "-t", f"{durs[k]:.3f}", "-i", cache[f]]
        for k, d in enumerate(durs):
            fr = int(round(d * FPS)); m = MOVS[(k * 3 + 1) % len(MOVS)].replace("{f}", str(fr))
            fc.append(f"[{k}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},scale=1620:2880,zoompan={m}:d={fr}:s={W}x{H}:fps={FPS},eq=contrast=1.05:saturation=1.1,setsar=1,format=yuv420p[t{k}]")
        prev, off = "t0", durs[0] - T
        for k in range(1, qtd):
            tr = ["fade", "slideleft", "smoothup", "circleopen", "slideright", "zoomin"][k % 6]
            fc.append(f"[{prev}][t{k}]xfade=transition={tr}:duration={T}:offset={off:.3f}[x{k}]"); prev = f"x{k}"; off += durs[k] - T
        fc.append(f"[{prev}]null[base]"); n = qtd
        log.update({"midias": len(set(lista)), "cortes": qtd, "seg_por_corte": round(corte, 2)})

    cmd += ["-i", tmp / "voz.wav", "-stream_loop", "-1", "-i", trilha, "-i", tmp / "camada.png"]
    fc.append(f"[base][{n + 2}:v]overlay=0:0,ass='{ass}':fontsdir='{fdir}'[vout]")
    fc.append(f"[{n}:a]adelay={int(PRE * 1000)}:all=1,asplit=2[voz][vsc]")
    fc.append(f"[{n + 1}:a]aresample=44100,volume=0.5,afade=t=out:st={max(0, total - 1.5):.2f}:d=1.5[mus]")
    fc.append("[mus][vsc]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=350[musd]")
    fc.append("[voz][musd]amix=inputs=2:normalize=0,aformat=channel_layouts=stereo[aout]")
    cmd += ["-filter_complex", ";".join(fc), "-map", "[vout]", "-map", "[aout]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
            "-pix_fmt", "yuv420p", "-r", str(FPS), "-c:a", "aac", "-b:a", "160k", "-t", f"{total:.3f}", "-movflags", "+faststart", saida]
    t1 = time.time(); sh(cmd); log["render_seg"] = round(time.time() - t1, 1)

    pr = json.loads(sh(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", saida]).stdout)
    v = [s for s in pr["streams"] if s["codec_type"] == "video"][0]; a = [s for s in pr["streams"] if s["codec_type"] == "audio"]
    d = float(pr["format"]["duration"])
    ok = v["width"] == W and v["height"] == H and len(a) == 1 and abs(d - total) < 1.0
    log["mp4"] = {"resolucao": f"{v['width']}x{v['height']}", "duracao": round(d, 2), "faixas_audio": len(a), "mb": round(saida.stat().st_size / 1e6, 1), "ok": ok}
    print(json.dumps(log, ensure_ascii=False))
    if not ok:
        raise SystemExit("MONTADOR: MP4 reprovado na checagem final " + json.dumps(log["mp4"]))


if __name__ == "__main__":
    main()
