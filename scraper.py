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
MAX_HISTORICO = 60
MAX_NOVOS_POR_EXECUCAO = 10
MODELO_GEMINI = "gemini-3.5-flash-lite"

# Arsenal ampliado: Brasil + Branding/Logos + IA/Vídeos + Design/Web
FONTES_RSS = [
    # ---------- BRASIL (Design, Marketing, Publicidade e Branding) ----------
    ("B9 (BR)", "https://www.b9.com.br/feed/"),
    ("Mundo do Marketing (BR)", "https://mundodomarketing.com.br/feed"),
    ("Design Culture (BR)", "https://designculture.com.br/feed/"),
    ("Designerd (BR)", "https://www.designerd.com.br/feed/"),
    ("Choco La Design (BR)", "https://chocoladesign.com/feed"),
    ("Clube do Design (BR)", "https://clubedodesign.com/feed/"),
    ("Designerd Notícias (BR)", "https://www.designerd.com.br/noticias/feed/"),
    ("Portal Publicitário - Comunicação (BR)", "https://portalpublicitario.com.br/categoria/comunicacao/feed/"),
    ("Portal Publicitário - Publicidade (BR)", "https://portalpublicitario.com.br/categoria/publicidade/feed/"),
    ("Portal Publicitário - Design (BR)", "https://portalpublicitario.com.br/categoria/design/feed/"),
    ("Portal Publicitário - Redes Sociais (BR)", "https://portalpublicitario.com.br/categoria/redes-sociais/feed/"),

    # ---------- BRANDING, MARCAS, LOGOS & IDENTIDADE VISUAL ----------
    ("The Dieline", "https://thedieline.com/feed/"),
    ("BP&O", "https://bpando.org/feed/"),
    ("Identity Designed", "https://identitydesigned.com/feed/"),
    ("Logo Design Love", "https://www.logodesignlove.com/feed/"),
    ("Logo Geek", "https://logogeek.uk/feed/"),
    ("Brand New", "https://www.underconsideration.com/brandnew/feed/"),

    # ---------- DESIGN GRÁFICO, WEB DESIGN & PORTFÓLIO ----------
    ("Creative Bloq", "https://www.creativebloq.com/feeds/all"),
    ("Abduzeedo", "https://abduzeedo.com/rss.xml"),
    ("Smashing Magazine", "https://www.smashingmagazine.com/feed/"),
    ("Webdesigner Depot", "https://www.webdesignerdepot.com/feed/"),
    ("Design Milk", "https://design-milk.com/feed/"),
    ("r/photoshop", "https://www.reddit.com/r/photoshop/top/.rss?t=week"),
    ("r/Illustrator", "https://www.reddit.com/r/Illustrator/top/.rss?t=week"),
    ("r/web_design", "https://www.reddit.com/r/web_design/top/.rss?t=week"),

    # ---------- IA, CRIAÇÃO DE VÍDEOS & NOVIDADES ----------
    ("OpenAI News", "https://openai.com/news/rss.xml"),
    ("Google AI Blog", "https://blog.google/innovation-and-ai/technology/ai/rss/"),
    ("Hugging Face Blog", "https://huggingface.co/blog/feed.xml"),
    ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("Product Hunt", "https://www.producthunt.com/feed"),
]

# ================= PROMPT EDITORIAL =================
SYSTEM_PROMPT = """
Você é o estrategista de conteúdo e redator do perfil @samsena.designer no Instagram (Samuel Sena: designer gráfico, ilustrador, web designer e especialista em ferramentas de IA).
Sua missão é transformar notícias, cases de marca/logomarca, dicas de portfólio, hacks de Photoshop/Illustrator, marketing ou novidades de IA (incluindo criação de vídeos com IA) em pacotes de conteúdo prontos para postar em português do Brasil, com tom direto, prático, moderno e profissional (sem enrolação).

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
    media = entry.get("media_content", [])
    if media and isinstance(media, list):
        url = media[0].get("url", "")
        if url.startswith("http"):
            return url
    thumb = entry.get("media_thumbnail", [])
    if thumb and isinstance(thumb, list):
        url = thumb[0].get("url", "")
        if url.startswith("http"):
            return url
    enc = entry.get("enclosures", [])
    if enc and isinstance(enc, list):
        url = enc[0].get("href", "") or enc[0].get("url", "")
        if url.startswith("http") and any(ext in url.lower() for ext in [".jpg", ".jpeg", ".png", ".webp"]):
            return url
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
            for entry in feed.entries[:6]:
                titulo = getattr(entry, "title", "").strip()
                link = getattr(entry, "link", "").strip()
                if not titulo or not link:
                    continue
                item_id = gerar_id(link)
                if item_id in ids_existentes:
                    continue

                resumo = getattr(entry, "summary", "") or getattr(entry, "description", "")
                resumo_limpo = re.sub(r"<[^>]+>", " ", resumo).strip()[:900]
                imagem = extrair_imagem(entry)

                candidatos_por_fonte.append({
                    "id": item_id,
                    "fonte": nome_fonte,
                    "titulo_original": titulo,
                    "link": link,
                    "resumo": resumo_limpo,
                    "imagem_ref": imagem,
                })
                # 1 item inédito por fonte nesta rodada para garantir variedade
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

Regras:
- Se for sobre marca, rebranding, logomarca, embalagem ou marketing de marca, use a categoria "Branding & Marcas".
- Se for sobre IA, criação de vídeos/imagens com IA ou ferramentas novas de IA, use "Ferramentas IA".
- Prefira "Carrossel" (5 a 7 slides) para tutoriais, dicas de portfólio e análises de marca; prefira "Reels" (3 a 5 cenas) para novidades quentes e ferramentas de IA.
- No campo "visual" de cada slide/cena, sugira claramente o que mostrar ou um prompt curto para gerar imagem com IA.
- Não invente recursos ou fatos que não estejam no contexto.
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

    print("🔍 Varrendo fontes nacionais e internacionais (Design, Branding, Marketing & IA)...")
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
