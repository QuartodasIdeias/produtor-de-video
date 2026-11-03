#!/usr/bin/env python3
"""Montador do Produtor de Vídeo (roda no GitHub Actions).

Fluxo:
1. Lista os arquivos do pacote no Drive (via webhook do n8n).
2. Baixa narração, tempos das palavras e as imagens.
3. Monta um vídeo vertical 1080x1920: fotos dividem igualmente o tempo da narração,
   com legenda sincronizada palavra a palavra (queimada no vídeo).
4. Entrega o MP4 de volta ao n8n (webhook de entrega), que salva no Drive.

Variáveis de ambiente:
  PV_CHAVE  chave do webhook (secret do repositório)
  PV_BASE   URL base dos webhooks do n8n
  PASTA     id da pasta do pacote no Drive
  VIDEO_ID  id da linha na aba Videos
  VARIANTE  variante do vídeo (noticia, quarto, shopee...)
"""
import json
import math
import os
import re
import subprocess
import sys
import tempfile

import requests

BASE = os.environ.get("PV_BASE", "https://n8n.srv1266989.hstgr.cloud/webhook").rstrip("/")
CHAVE = os.environ.get("PV_CHAVE", "")
PASTA = os.environ.get("PASTA", "").strip()
VIDEO_ID = os.environ.get("VIDEO_ID", "").strip()
VARIANTE = os.environ.get("VARIANTE", "").strip()
HEADERS = {"X-PV-Chave": CHAVE}
TIMEOUT = 120
W, H = 1080, 1920
FPS = 30


def log(msg):
    print(msg, flush=True)


def run(cmd, cwd=None):
    log("$ " + " ".join(cmd))
    res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError("ffmpeg falhou: " + res.stderr[-800:])
    return res.stdout


def listar(pasta):
    r = requests.get(f"{BASE}/pv-montador-lista", params={"pasta": pasta}, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json().get("arquivos", [])


def baixar(file_id, destino):
    r = requests.get(f"{BASE}/pv-montador-arquivo", params={"id": file_id}, headers=HEADERS, timeout=300, stream=True)
    r.raise_for_status()
    with open(destino, "wb") as f:
        for pedaco in r.iter_content(1 << 20):
            f.write(pedaco)


def entregar(status, relatorio=None, mp4=None, erro=""):
    dados = {
        "id": VIDEO_ID,
        "pasta": PASTA,
        "status": status,
        "relatorio": json.dumps(relatorio or {}),
        "erro": erro,
    }
    arquivos = None
    if mp4:
        arquivos = {"video": (f"{VIDEO_ID}.mp4", open(mp4, "rb"), "video/mp4")}
    r = requests.post(f"{BASE}/pv-montador-entrega", data=dados, files=arquivos, headers=HEADERS, timeout=600)
    log(f"entrega -> HTTP {r.status_code}")
    r.raise_for_status()


def duracao(caminho):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", caminho],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


def ordenar_imagens(nomes):
    def chave(nome):
        m = re.search(r"img_c(\d+)_(\d+)", nome)
        if m:
            return (int(m.group(1)), int(m.group(2)), nome)
        return (10**6, 0, nome)
    return sorted(nomes, key=chave)


def tempo_ass(seg):
    seg = max(0.0, seg)
    h = int(seg // 3600)
    m = int((seg % 3600) // 60)
    s = seg % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def texto_ass(txt):
    return txt.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ").strip()


def gerar_legenda(palavras, caminho):
    """Agrupa as palavras em blocos de até 4 e escreve um arquivo ASS."""
    cabecalho = """[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,64,&H00FFFFFF,&H000000FF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,5,2,2,70,70,300,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    linhas = []
    bloco = []
    for p in palavras:
        if bloco and (p["s"] - bloco[-1]["e"] > 0.6 or len(bloco) >= 4):
            linhas.append(bloco)
            bloco = []
        bloco.append(p)
    if bloco:
        linhas.append(bloco)
    for b in linhas:
        ini = b[0]["s"]
        fim = max(b[-1]["e"], ini + 0.4)
        txt = texto_ass(" ".join(p["w"] for p in b))
        linhas_ass = f"Dialogue: 0,{tempo_ass(ini)},{tempo_ass(fim)},Default,,0,0,0,,{txt}"
        cabecalho += linhas_ass + "\n"
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(cabecalho)
    return len(linhas)


def montar(tmp):
    log("Listando arquivos do pacote…")
    arquivos = listar(PASTA)
    if not arquivos:
        raise RuntimeError("pacote sem arquivos na pasta " + PASTA)
    por_nome = {a["nome"]: a for a in arquivos}

    if "narracao.wav" not in por_nome:
        raise RuntimeError("pacote sem narracao.wav")
    imagens = ordenar_imagens([n for n in por_nome if re.search(r"\.(jpe?g|png)$", n, re.I)])
    if not imagens:
        raise RuntimeError("pacote sem imagens")

    # baixa narração e imagens
    caminho_narr = os.path.join(tmp, "narracao.wav")
    log("Baixando narração…")
    baixar(por_nome["narracao.wav"]["id"], caminho_narr)
    caminhos_img = []
    for nome in imagens:
        destino = os.path.join(tmp, nome)
        log(f"Baixando {nome}…")
        baixar(por_nome[nome]["id"], destino)
        caminhos_img.append(destino)

    # palavras e tempos (para a legenda)
    palavras = []
    if "pacote.json" in por_nome:
        destino_json = os.path.join(tmp, "pacote.json")
        baixar(por_nome["pacote.json"]["id"], destino_json)
        with open(destino_json, encoding="utf-8") as f:
            pacote = json.load(f)
        for p in pacote.get("palavras", []) or []:
            try:
                palavras.append({"w": str(p["w"]), "s": float(p["s"]), "e": float(p["e"])})
            except (KeyError, TypeError, ValueError):
                continue

    total = duracao(caminho_narr)
    if total <= 0:
        raise RuntimeError("narração com duração zero")
    por_foto = total / len(caminhos_img)
    log(f"Narração: {total:.1f} s · {len(caminhos_img)} fotos · {por_foto:.2f} s por foto")

    # clipe por foto (vertical, recorte central)
    clipes = []
    for i, cam in enumerate(caminhos_img):
        clipe = os.path.join(tmp, f"clip_{i:03d}.mp4")
        run([
            "ffmpeg", "-y", "-loop", "1", "-t", f"{por_foto:.3f}", "-i", cam,
            "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,fps={FPS},format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-an", clipe,
        ], cwd=tmp)
        clipes.append(clipe)

    lista = os.path.join(tmp, "lista.txt")
    with open(lista, "w", encoding="utf-8") as f:
        for c in clipes:
            f.write(f"file '{os.path.basename(c)}'\n")
    base = os.path.join(tmp, "base.mp4")
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "lista.txt", "-c", "copy", "base.mp4"], cwd=tmp)

    # legenda e áudio
    blocos = 0
    if palavras:
        blocos = gerar_legenda(palavras, os.path.join(tmp, "legenda.ass"))
        log(f"Legenda: {blocos} blocos de texto")
        filtro = "ass=legenda.ass"
    else:
        log("Sem tempos de palavras: vídeo sai sem legenda")
        filtro = "null"

    saida = os.path.join(tmp, "saida.mp4")
    run([
        "ffmpeg", "-y", "-i", "base.mp4", "-i", "narracao.wav",
        "-vf", filtro,
        "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", "saida.mp4",
    ], cwd=tmp)

    tam_mb = os.path.getsize(saida) / (1024 * 1024)
    dur = duracao(saida)
    relatorio = {
        "modo": "fotos + narração" + (" + legenda" if palavras else " (sem legenda)"),
        "variante": VARIANTE,
        "fotos": len(caminhos_img),
        "mp4": {"duracao": round(dur, 1), "mb": round(tam_mb, 2)},
    }
    return saida, relatorio


def main():
    if not (CHAVE and PASTA and VIDEO_ID):
        print("Faltam PV_CHAVE, PASTA ou VIDEO_ID.", file=sys.stderr)
        sys.exit(2)
    with tempfile.TemporaryDirectory() as tmp:
        try:
            saida, relatorio = montar(tmp)
            log(f"MP4 pronto: {relatorio['mp4']}")
            entregar("ok", relatorio=relatorio, mp4=saida)
        except Exception as e:  # noqa: BLE001
            msg = str(e)[:500]
            log("ERRO: " + msg)
            try:
                entregar("erro", erro=msg)
            except Exception as e2:  # noqa: BLE001
                log("Também não consegui avisar o n8n: " + str(e2))
            sys.exit(1)


if __name__ == "__main__":
    main()
