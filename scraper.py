import os
import re
import json
import time
import random
import hashlib
from datetime import datetime, timezone
import feedparser
from google import genai
from google.genai import types

# ================= CONFIGURAÇÕES =================
ARQUIVO_JSON = "conteudos.json"
MAX_HISTORICO = 40
MAX_NOVOS_POR_EXECUCAO = 8
MODELO_GEMINI = "gemini-3.5-flash-lite"

# Fontes gringas e de branding/identidade visual (RSS públicos)
FONTES_RSS = [
    # Branding, Marcas, Logos e Identidade Visual
    ("The Dieline", "https://thedieline.com/feed/"),
    ("BP&O", "https://bpando.org/feed/"),
    ("Identity Designed", "https://identitydesigned.com/feed/"),
    ("Logo Design Love", "https://www.logodesignlove.com/feed/"),
    ("Logo Geek", "https://logogeek.uk/feed/"),
    ("Brand New", "https://www.underconsideration.com/brandnew/feed/"),
    # Design Gráfico, Web Design e Criatividade
    ("Creative Bloq", "https://www.creativebloq.com/feeds/all"),
    ("Abduzeedo", "https://abduzeedo.com/rss.xml"),
    ("Smashing Magazine", "https://www.smashingmagazine.com/feed/"),
    ("Webdesigner Depot", "https://www.webdesignerdepot.com/feed/"),
    ("Design Milk", "https://design-milk.com/feed/"),
    # Reddit (hacks reais e discussões)
    ("r/photoshop", "https://www.reddit.com/r/photoshop/top/.rss?t=week"),
    ("r/Illustrator", "https://www.reddit.com/r/Illustrator/top/.rss?t=week"),
    ("r/web_design", "https://www.reddit.com/r/web_design/top/.rss?t=week"),
    # IA e Novas Ferramentas
    ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("Product Hunt", "https://www.producthunt.com/feed"),
]

# ================= PROMPT EDITORIAL =================
SYSTEM_PROMPT = """
Você é o estrategista de conteúdo e redator do perfil @samsena.designer no Instagram (Samuel Sena: designer gráfico, ilustrador, web designer e especialista em ferramentas de IA).
Sua missão é transformar notícias, estudos de marca/rebranding, hacks, tutoriais ou ferramentas em inglês em pacotes de conteúdo prontos para postar em português do Brasil, com tom direto, prático, moderno e profissional (sem enrolação).

Responda ESTRITAMENTE em JSON válido, seguindo este formato exato:
{
  "titulo_interno": "Título curto e chamativo para o painel",
  "categoria": "Branding & Marcas | Photoshop | Illustrator | Web Design | Ferramentas IA | Novidades",
  "formato": "Carrossel | Reels",
  "gancho_capa": "Frase curta e forte (máximo 8 palavras) para travar o scroll na capa",
  "roteiro": [
    {
      "parte": "Slide 1 (Capa) ou Cena 1 (0-3s)",
      "texto": "Texto exato que vai na arte ou na narração",
      "visual": "Sugestão objetiva do que mostrar na tela/arte (ou prompt curto para gerar imagem de referência com IA)"
    }
  ],
  "legenda": "Legenda pronta para Instagram com parágrafos curtos, quebra de linha e CTA no final",
  "hashtags": "#branding #identidadevisual #designgrafico #webdesign #inteligenciaartificial"
}
"""

def gerar_id(link: str) -> str:
    return "rs-" + hashlib.md5(link.encode("utf-8")).hexdigest()[:10]

def carregar_historico() -> list:
    if os.path.exists(ARQUIVO_JSON):
        try:
            with open(ARQUIVO_JSON, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []
    return []

def salvar_historico(dados: list):
    with open(ARQUIVO_JSON, "w", encoding="utf-8") as f:
        json.dump(dados[:MAX_HISTORICO], f, ensure_ascii=False, indent=2)

def extrair_imagem(entry) -> str:
    # 1. media_content
    media = entry.get("media_content", [])
    if media and isinstance(media, list):
        url = media[0].get("url", "")
        if url.startswith("http"):
            return url
    # 2. media_thumbnail
    thumb = entry.get("media_thumbnail", [])
    if thumb and isinstance(thumb, list):
        url = thumb[0].get("url", "")
        if url.startswith("http"):
            return url
    # 3. enclosures
    enc = entry.get("enclosures", [])
    if enc and isinstance(enc, list):
        url = enc[0].get("href", "") or enc[0].get("url", "")
        if url.startswith("http") and any(ext in url.lower() for ext in [".jpg", ".jpeg", ".png", ".webp"]):
            return url
    # 4. tag <img> dentro do HTML do resumo ou conteúdo
    html_text = ""
    if "content" in entry and entry["content"]:
        html_text += entry["content"][0].get("value", "")
    html_text += " " + (entry.get("summary", "") or entry.get("description", ""))
    match = re.search(r'<img[^>]+src=["\'](https?://[^"\']+)["\']', html_text, re.IGNORECASE)
    if match:
        return match.group(1)
    return ""

def buscar_itens_rss(ids_existentes: set) -> list:
    candidatos_por_fonte = []
    fontes_embaralhadas = FONTES_RSS[:]
    random.shuffle(fontes_embaralhadas)

    for nome_fonte, url in fontes_embaralhadas:
        try:
            feed = feedparser.parse(url)
            encontrou_da_fonte = 0
            for entry in feed.entries[:6]:
                titulo = getattr(entry, "title", "").strip()
                link = getattr(entry, "link", "").strip()
                if not titulo or not link:
                    continue
                item_id = gerar_id(link)
                if item_id in ids_existentes:
                    continue

                resumo = getattr(entry, "summary", "") or getattr(entry, "description", "")
                resumo_limpo = re.sub(r"<[^>]+>", " ", resumo).strip()[:800]
                imagem = extrair_imagem(entry)

                candidatos_por_fonte.append({
                    "id": item_id,
                    "fonte": nome_fonte,
                    "titulo_original": titulo,
                    "link": link,
                    "resumo": resumo_limpo,
                    "imagem_ref": imagem,
                })
                encontrou_da_fonte += 1
                # Garante no máximo 1 item inédito por fonte nesta rodada (mais variedade!)
                if encontrou_da_fonte >= 1:
                    break
        except Exception as e:
            print(f"[AVISO] Falha ao ler {nome_fonte}: {e}")

    return candidatos_por_fonte

def gerar_pacote_instagram(client, item: dict) -> dict | None:
    prompt_usuario = f"""
Transforme este conteúdo em um pacote completo para o Instagram @samsena.designer.
- Fonte: {item['fonte']}
- Título original: {item['titulo_original']}
- Resumo/Contexto: {item['resumo']}
- Link: {item['link']}

Se for sobre marca, rebranding, logo ou embalagem, use a categoria "Branding & Marcas".
Prefira o formato "Carrossel" (5 a 7 slides) ou "Reels" (3 a 5 cenas curtas).
Não invente recursos ou fatos que não existem no contexto.
"""
    try:
        response = client.models.generate_content(
            model=MODELO_GEMINI,
            contents=prompt_usuario,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                temperature=0.7,
            ),
        )
        pacote = json.loads(response.text)
        pacote["id"] = item["id"]
        pacote["fonte"] = item["fonte"]
        pacote["link_original"] = item["link"]
        pacote["imagem_ref"] = item["imagem_ref"]
        pacote["criado_em"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        return pacote
    except Exception as e:
        print(f"[ERRO] Gemini falhou em '{item['titulo_original']}': {e}")
        return None

def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("Variável de ambiente GEMINI_API_KEY não configurada!")

    client = genai.Client(api_key=api_key)
    historico = carregar_historico()
    ids_existentes = {item.get("id") for item in historico}

    print("🔍 Varrendo fontes variadas de Branding, Design & IA...")
    novos_itens = buscar_itens_rss(ids_existentes)

    print(f"Selecionados {len(novos_itens)} itens inéditos de fontes distintas. Processando até {MAX_NOVOS_POR_EXECUCAO}...")
    gerados = []
    for item in novos_itens[:MAX_NOVOS_POR_EXECUCAO]:
        print(f" -> Gerando pacote: {item['titulo_original']} ({item['fonte']}) | Img: {'SIM' if item['imagem_ref'] else 'NÃO'}")
        pacote = gerar_pacote_instagram(client, item)
        if pacote:
            gerados.append(pacote)
        time.sleep(2)

    if gerados:
        atualizado = gerados + historico
        salvar_historico(atualizado)
        print(f"✅ {len(gerados)} novos pacotes salvos em {ARQUIVO_JSON}.")
    else:
        print("ℹ️ Nenhum conteúdo novo gerado nesta rodada.")

if __name__ == "__main__":
    main()
