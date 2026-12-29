import os
import json
import time
import hashlib
from datetime import datetime, timezone
import feedparser
from google import genai
from google.genai import types

# ================= CONFIGURAÇÕES =================
ARQUIVO_JSON = "conteudos.json"
MAX_HISTORICO = 30
MAX_NOVOS_POR_EXECUCAO = 4
MODELO_GEMINI = "gemini-3.5-flash-lite"

# Fontes gringas (RSS públicos e estáveis)
FONTES_RSS = [
    # Design Gráfico, Photoshop e Illustrator
    ("Creative Bloq", "https://www.creativebloq.com/feeds/all"),
    ("Abduzeedo", "https://abduzeedo.com/rss.xml"),
    ("Smashing Magazine", "https://www.smashingmagazine.com/feed/"),
    # Reddit (ótimo para hacks reais e discussões gringas)
    ("r/photoshop", "https://www.reddit.com/r/photoshop/top/.rss?t=week"),
    ("r/Illustrator", "https://www.reddit.com/r/Illustrator/top/.rss?t=week"),
    ("r/web_design", "https://www.reddit.com/r/web_design/top/.rss?t=week"),
    # IA e novas ferramentas
    ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("Product Hunt", "https://www.producthunt.com/feed"),
]

# ================= PROMPT EDITORIAL =================
SYSTEM_PROMPT = """
Você é o estrategista de conteúdo e redator do perfil @samsena.designer no Instagram (Samuel Sena: designer gráfico, ilustrador, web designer e especialista em ferramentas de IA).
Sua missão é transformar notícias, hacks, tutoriais ou ferramentas em inglês em pacotes de conteúdo prontos para postar em português do Brasil, com tom direto, prático, moderno e profissional (sem enrolação e sem parecer robô).

Responda ESTRITAMENTE em JSON válido, seguindo este formato exato:
{
  "titulo_interno": "Título curto e chamativo para o painel",
  "categoria": "Photoshop | Illustrator | Web Design | Ferramentas IA | Novidades",
  "formato": "Carrossel | Reels",
  "gancho_capa": "Frase curta e forte (máximo 8 palavras) para travar o scroll na capa",
  "roteiro": [
    {
      "parte": "Slide 1 (Capa) ou Cena 1 (0-3s)",
      "texto": "Texto exato que vai na arte ou na narração",
      "visual": "Sugestão objetiva do que mostrar na tela/arte (ex.: antes e depois, print da interface com destaque, ícone limpo)"
    }
  ],
  "legenda": "Legenda pronta para Instagram com parágrafos curtos, quebra de linha e CTA no final (ex.: salvar o post ou comentar uma palavra-chave)",
  "hashtags": "#designgrafico #webdesign #inteligenciaartificial #photoshop #dicasdedesign"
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

def buscar_itens_rss() -> list:
    itens = []
    for nome_fonte, url in FONTES_RSS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:6]:
                titulo = getattr(entry, "title", "").strip()
                link = getattr(entry, "link", "").strip()
                resumo = getattr(entry, "summary", "") or getattr(entry, "description", "")
                resumo = resumo.strip()[:800]
                if titulo and link:
                    itens.append({
                        "id": gerar_id(link),
                        "fonte": nome_fonte,
                        "titulo_original": titulo,
                        "link": link,
                        "resumo": resumo,
                    })
        except Exception as e:
            print(f"[AVISO] Falha ao ler {nome_fonte}: {e}")
    return itens

def gerar_pacote_instagram(client, item: dict) -> dict | None:
    prompt_usuario = f"""
Transforme este conteúdo em um pacote completo para o Instagram @samsena.designer.
- Fonte: {item['fonte']}
- Título original: {item['titulo_original']}
- Resumo/Contexto: {item['resumo']}
- Link: {item['link']}

Se for um hack, tutorial ou ferramenta prática, prefira o formato "Carrossel" (5 a 7 slides) ou "Reels" (3 a 5 cenas curtas).
Não invente recursos que não existem no contexto; adapte de forma inteligente e fiel para o público brasileiro de design e IA.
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

    print("🔍 Varrendo fontes gringas de Design & IA...")
    candidatos = buscar_itens_rss()
    novos_itens = [c for c in candidatos if c["id"] not in ids_existentes]

    print(f"Encontrados {len(novos_itens)} itens inéditos. Processando até {MAX_NOVOS_POR_EXECUCAO}...")
    gerados = []
    for item in novos_itens[:MAX_NOVOS_POR_EXECUCAO]:
        print(f" -> Gerando pacote: {item['titulo_original']} ({item['fonte']})")
        pacote = gerar_pacote_instagram(client, item)
        if pacote:
            gerados.append(pacote)
        time.sleep(2)  # evita limite de requisições

    if gerados:
        atualizado = gerados + historico
        salvar_historico(atualizado)
        print(f"✅ {len(gerados)} novos pacotes salvos em {ARQUIVO_JSON}.")
    else:
        print("ℹ️ Nenhum conteúdo novo gerado nesta rodada.")

if __name__ == "__main__":
    main()
