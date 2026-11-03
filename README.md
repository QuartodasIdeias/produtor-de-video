# produtor-de-video

Montador de vídeos verticais (1080x1920) para o Produtor de Vídeo do n8n.

Recebe um pacote do Drive (narração, fotos e tempos das palavras), monta o MP4 com FFmpeg, com legenda sincronizada, e devolve o arquivo ao n8n.

## Como dispara

O n8n chama o workflow `montar.yml` (workflow_dispatch) com:
- `pasta_id`: pasta do pacote no Drive
- `video_id`: id da linha na aba Videos
- `variante`: noticia, quarto, shopee...

## Configuração

- Secret do repositório `PV_CHAVE`: a mesma chave usada nos webhooks do n8n (`pv-montador-*`).

## Rodar local (teste)

```
PV_CHAVE=... PASTA=<id da pasta> VIDEO_ID=<id> VARIANTE=noticia python3 montar.py
```
