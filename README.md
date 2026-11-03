# Produtor de Vídeo · Montador

Monta os Reels d'O Quarto das Ideias (Notícias, Quarto e Shopee) a partir dos pacotes que o n8n prepara no Google Drive.
Roda de graça no GitHub Actions: o n8n pede a montagem, este repositório baixa o pacote **pelo próprio n8n**
(nenhuma credencial do Google fica aqui), monta o MP4 com FFmpeg e devolve ao n8n, que salva em
"Produtor de Video · Prontos (MP4)".

## Como funciona

1. **n8n · 🎬 PRODUTOR DE VIDEO · 05 · Ponte do Montador** encontra na aba `Videos` uma linha `pacote_pronto`
   e chama o workflow `montar.yml` com `pasta_id`, `video_id` e `variante`.
2. `montador.py` lista e baixa os arquivos (`/webhook/pv-montador-lista` e `/webhook/pv-montador-arquivo`).
3. `render.py` monta o vídeo:
   - **noticia**: selo da marca + etiqueta NOTÍCIA + crédito da fonte; fotos com movimento, tempo da fala dividido entre elas.
   - **quarto**: sem logo; mesmas fotos com movimento.
   - **shopee**: sem logo. Com vídeo do produto, o vídeo é a base e o áudio original é trocado pela narração + trilha.
     Sem vídeo, slides rápidos (~1,6 s). Legenda perto do meio da tela.
4. O MP4 volta pelo `/webhook/pv-montador-entrega`. Se der erro, o n8n avisa no grupo (`MONTADOR:`) e tenta de novo.

## Configuração (uma vez)

- **Settings → Secrets and variables → Actions → New repository secret**
  - `PV_CHAVE` = a chave combinada com o n8n (está no fluxo 05, nós "Chave ok?").
- No n8n, credencial Header Auth **PV · GitHub**: `Authorization` = `Bearer <token>`
  (token *fine-grained* com acesso só a este repositório e permissão **Actions: Read and write**).

## Trilhas

Coloque músicas sem direitos autorais (`.mp3`) em `assets/trilhas/`. O montador sorteia uma por vídeo;
se a pasta estiver vazia, usa uma trilha neutra gerada na hora.

## Testar localmente

```bash
python render.py caminho/da/pasta_do_pacote saida.mp4
```
