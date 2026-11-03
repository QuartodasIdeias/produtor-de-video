#!/usr/bin/env python3
"""Busca o pacote no n8n, monta o MP4 com render.py e devolve ao n8n.

Variáveis de ambiente: N8N_URL, PV_CHAVE, PASTA_ID, VIDEO_ID
O n8n (fluxo "🎬 PRODUTOR DE VIDEO · 05 · Ponte do Montador") é quem conversa com o Google Drive,
então aqui não existe nenhuma credencial do Google.
"""
import json, os, subprocess, sys, traceback, urllib.request, urllib.parse, uuid
from pathlib import Path

N8N = os.environ["N8N_URL"].rstrip("/")
CHAVE = os.environ["PV_CHAVE"]
PASTA = os.environ["PASTA_ID"]
VID = os.environ["VIDEO_ID"]
H = {"X-PV-Chave": CHAVE, "User-Agent": "produtor-de-video"}
AQUI = Path(__file__).resolve().parent
TRAB = AQUI / "trabalho"; PAC = TRAB / "pacote"; PAC.mkdir(parents=True, exist_ok=True)


def pedir(url, dados=None, cab=None, tempo=180):
    req = urllib.request.Request(url, data=dados, headers=dict(H, **(cab or {})), method="POST" if dados is not None else "GET")
    with urllib.request.urlopen(req, timeout=tempo) as r:
        return r.read()


def entregar(campos, arquivo=None):
    lim = "----pv" + uuid.uuid4().hex
    corpo = b""
    for k, v in campos.items():
        corpo += f"--{lim}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    if arquivo:
        corpo += f"--{lim}\r\nContent-Disposition: form-data; name=\"video\"; filename=\"{VID}.mp4\"\r\nContent-Type: video/mp4\r\n\r\n".encode()
        corpo += Path(arquivo).read_bytes() + b"\r\n"
    corpo += f"--{lim}--\r\n".encode()
    return pedir(N8N + "/webhook/pv-montador-entrega", corpo, {"Content-Type": f"multipart/form-data; boundary={lim}"}, 300)


def main():
    lista = json.loads(pedir(N8N + "/webhook/pv-montador-lista?" + urllib.parse.urlencode({"pasta": PASTA})))
    arquivos = lista.get("arquivos", lista if isinstance(lista, list) else [])
    if not any(a["nome"] == "pacote.json" for a in arquivos):
        raise SystemExit("MONTADOR: pacote.json não encontrado na pasta " + PASTA)
    for a in arquivos:
        nome = a["nome"]
        if not (nome == "pacote.json" or nome == "narracao.wav" or nome.startswith("trilha") or nome.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".mp4"))):
            continue
        (PAC / nome).write_bytes(pedir(N8N + "/webhook/pv-montador-arquivo?" + urllib.parse.urlencode({"id": a["id"]}), tempo=300))
        print("baixado:", nome, (PAC / nome).stat().st_size, "bytes")
    saida = TRAB / f"{VID}.mp4"
    r = subprocess.run([sys.executable, str(AQUI / "render.py"), str(PAC), str(saida)], capture_output=True, text=True)
    print(r.stdout[-3000:]); print(r.stderr[-3000:], file=sys.stderr)
    if r.returncode != 0:
        raise RuntimeError("render.py falhou: " + (r.stderr or r.stdout)[-800:])
    relatorio = r.stdout.strip().splitlines()[-1]
    print(entregar({"id": VID, "pasta": PASTA, "status": "ok", "relatorio": relatorio}, saida).decode()[:500])


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        msg = (str(e) or repr(e))[-900:]
        traceback.print_exc()
        try:
            entregar({"id": VID, "pasta": PASTA, "status": "erro", "erro": msg})
        except Exception:
            traceback.print_exc()
        sys.exit(1)
