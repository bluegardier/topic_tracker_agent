"""Gerador dos casos sintéticos de VOLUME do gabarito de novidade (T2).

Por que existe: os casos sintéticos curtos e limpos deram recall de fatos 1,00 com a novidade v1, mas o caso real da
entrevista do Divinity (div_01) deu 3/9. A diferença é o volume: 15 matérias longas, todas repetindo a manchete, e
cada fato secundário aparecendo em UMA matéria só, no meio de texto de enchimento (abertura de SEO, recapitulação,
opinião, "leia também"). Este gerador monta histórias assim, com os fatos do gabarito conhecidos por construção.

Cada matéria = abertura + fato da manchete (com outras palavras) + recapitulação + [um fato secundário, se a matéria
tiver um] + opinião + "leia também". Tudo cabe nos 1.500 caracteres que o workflow lê (conferido aqui).

Uso: `uv run python -m tracker.golden.volume_cases` reescreve o bloco gerado em evals/t2/novidade_sinteticos.toml
(entre os marcadores). Determinístico: rodar de novo dá o mesmo arquivo.
"""

import random
from dataclasses import dataclass
from pathlib import Path

from tracker.story_input import TEXT_CHARS

PATH = Path("evals/t2/novidade_sinteticos.toml")
BEGIN = "# >>> volume (gerado por tracker.golden.volume_cases; não editar à mão)"
END = "# <<< volume"

SOURCES = {"en": ["Portal Fictício TV", "Jornal Fictício Daily", "Blog Fictício Buzz", "Revista Fictícia Play",
                  "Portal Fictício Games", "Jornal Fictício Esports"],
           "pt": ["Site Fictício Séries", "Site Fictício Jogos", "Blog Fictício Nerd"]}

OPENINGS = {
    "en": ["Here's everything you need to know.", "It's official, and fans have been waiting for this one.",
           "Big news this week.", "If you missed it, here's the quick version.", "Mark your calendars."],
    "pt": ["Confira tudo o que se sabe até agora.", "É oficial, e os fãs esperavam por isso.",
           "A semana começou agitada."],
}
OPINIONS = {
    "en": ["Honestly, we can't wait to see more.", "It's shaping up to be a big year.",
           "Fans on social media were quick to react, with many calling it the best news of the month.",
           "Whether it lives up to the hype remains to be seen, but the signs are good.",
           "We'll keep this page updated as more details arrive."],
    "pt": ["A expectativa é enorme.", "Nas redes sociais, a reação foi imediata.",
           "Vamos atualizar esta matéria assim que houver novidades."],
}
# Enchimento: o tipo de texto que ocupa a maior parte de uma matéria real (contexto, histórico, citação genérica).
FILLER = {
    "en": ["The announcement comes after months of near silence, broken only by a handful of teasers on social media.",
           "Longtime followers will remember how the previous instalment changed expectations for what the series "
           "could be, and the team has spoken openly about wanting to top it.",
           "Industry analysts expect this to be one of the most watched releases of the coming months, although "
           "nothing is guaranteed in a crowded schedule.",
           "In earlier interviews, the people behind the project said they prefer to show things when they are ready "
           "rather than make promises they cannot keep.",
           "Community reaction has been overwhelmingly positive so far, with forums and comment sections filling up "
           "with theories within minutes.",
           "As always, plans can change before release, and the official channels remain the best place to confirm "
           "any detail.",
           "Some fans have pointed out that similar moments in the past were followed by long waits for more news.",
           "The team behind it has grown considerably in recent years, opening new offices and hiring heavily.",
           "Critics have praised the direction so far, though a few have warned against getting carried away.",
           "It is still unclear how much more will be revealed before launch, and the company has declined to give "
           "a roadmap.",
           "For newcomers, the short version is that this is one of the biggest names in its genre right now."],
    "pt": ["O anúncio veio depois de meses de silêncio, quebrado só por algumas provocações nas redes sociais.",
           "Quem acompanha há tempo lembra como a edição anterior mudou as expectativas, e a equipe já disse que quer "
           "superá-la.",
           "Analistas esperam que este seja um dos lançamentos mais comentados dos próximos meses.",
           "Em entrevistas anteriores, os responsáveis disseram preferir mostrar as coisas quando estiverem prontas.",
           "A reação da comunidade foi muito positiva, com fóruns cheios de teorias em poucos minutos.",
           "Como sempre, os planos podem mudar, e os canais oficiais continuam sendo o melhor lugar para confirmar.",
           "A equipe cresceu bastante nos últimos anos, com novos escritórios e muitas contratações."],
}
TARGET_CHARS = TEXT_CHARS - 80  # cada matéria chega perto do limite que o workflow lê, como as reais

RELATED = {"en": "Read more: our full guide, every rumour so far and what we want to see next.",
           "pt": "Leia também: guia completo, todos os rumores e o que esperar."}


@dataclass(frozen=True)
class FactSpec:
    id: str
    gold: str                 # texto do fato no gabarito (pt)
    en: str                   # como aparece numa matéria em inglês
    pt: str                   # como aparece numa matéria em português
    major: bool = True
    status: str = "confirmado"


@dataclass(frozen=True)
class VolumeCase:
    id: str
    topic: str
    story: str
    day: str
    holdout: bool
    headline: FactSpec        # repetido em todas as matérias
    extras: list[FactSpec]    # cada um em uma matéria só
    recap: dict[str, str]     # recapitulação do que já se sabia (linha do tempo), por idioma
    titles: dict[str, list[str]]
    n_articles: int
    pt_share: float = 0.3


CASES = [
    VolumeCase(
        id="syn_26", topic="syn_traitors", story="trailer_s5", day="2026-12-18", holdout=False,
        headline=FactSpec("syn_26_f1", "A BBC lançou o trailer da série 5 do The Traitors UK.",
                          "The BBC has released the first trailer for The Traitors series 5.",
                          "A BBC lançou o primeiro trailer da quinta série de The Traitors."),
        extras=[
            FactSpec("syn_26_f2", "O trailer mostra uma ala nova do castelo, a Torre, usada para os banimentos.",
                     "The trailer also shows a new wing of the castle, the Tower, where banishments will now happen.",
                     "O trailer mostra ainda uma ala nova do castelo, a Torre, onde agora acontecem os banimentos."),
            FactSpec("syn_26_f3", "O primeiro episódio terá 90 minutos.",
                     "The BBC confirmed the opening episode will run for 90 minutes.",
                     "A BBC confirmou que o primeiro episódio terá 90 minutos."),
            FactSpec("syn_26_f4", "O segundo episódio vai ao ar no dia seguinte à estreia, domingo, 3 de janeiro.",
                     "Episode two follows the next night, Sunday 3 January.",
                     "O segundo episódio vai ao ar na noite seguinte, domingo, 3 de janeiro."),
            FactSpec("syn_26_f5", "Na terceira semana, haverá dois banimentos por mesa redonda.",
                     "In week three, two players will be banished at each round table.",
                     "Na terceira semana, dois participantes serão banidos em cada mesa redonda."),
            FactSpec("syn_26_f6", "O iPlayer vai lançar um podcast de bastidores semanal.",
                     "iPlayer will launch a weekly behind-the-scenes podcast alongside the series.",
                     "O iPlayer vai lançar um podcast semanal de bastidores junto com a série."),
            FactSpec("syn_26_f7", "O trailer tem cerca de dois minutos.", "The trailer runs at around two minutes.",
                     "O trailer tem cerca de dois minutos.", major=False),
        ],
        recap={"en": "The series premieres on Saturday 2 January 2027 at 8pm on BBC One, with Claudia Winkleman "
                     "hosting 22 players.",
               "pt": "A série estreia no sábado, 2 de janeiro de 2027, às 20h, na BBC One, com Claudia Winkleman e "
                     "22 participantes."},
        titles={"en": ["The Traitors series 5 trailer is here", "Watch: first look at The Traitors 5",
                       "The Traitors 5 trailer teases a darker castle", "BBC drops The Traitors series 5 trailer",
                       "Everything we learned from The Traitors 5 trailer"],
                "pt": ["The Traitors 5 ganha trailer", "Veja o trailer da quinta série de The Traitors"]},
        n_articles=14,
    ),
    VolumeCase(
        id="syn_27", topic="syn_apex", story="evento_inverno", day="2026-12-18", holdout=False,
        headline=FactSpec("syn_27_f1", "O evento Frostbite Siege vai de 5 a 19 de janeiro de 2027.",
                          "Respawn has announced the Frostbite Siege event, running from 5 to 19 January 2027.",
                          "A Respawn anunciou o evento Frostbite Siege, de 5 a 19 de janeiro de 2027."),
        extras=[
            FactSpec("syn_27_f2", "O evento traz o modo temporário Snowball Royale.",
                     "The event adds a limited-time mode, Snowball Royale.",
                     "O evento traz um modo temporário, o Snowball Royale."),
            FactSpec("syn_27_f3", "Octane ganha uma skin de Prestígio no evento.",
                     "Octane is getting a Prestige skin as part of the event.",
                     "Octane ganha uma skin de Prestígio no evento."),
            FactSpec("syn_27_f4", "A trilha de recompensas grátis tem 40 níveis.",
                     "The free reward track has 40 levels.",
                     "A trilha de recompensas gratuita tem 40 níveis."),
            FactSpec("syn_27_f5", "A versão com neve de Kings Canyon volta durante o evento.",
                     "The snowy version of Kings Canyon returns for the event.",
                     "A versão com neve de Kings Canyon volta durante o evento."),
            FactSpec("syn_27_f6", "O pacote do evento custa 2.000 moedas.",
                     "The event bundle costs 2,000 Apex Coins.",
                     "O pacote do evento custa 2.000 moedas Apex."),
        ],
        recap={"en": "Season 31 still starts on 10 February 2027 with the new support legend Sparrow.",
               "pt": "A temporada 31 começa em 10 de fevereiro de 2027, com a nova lenda Sparrow."},
        titles={"en": ["Apex Legends Frostbite Siege event announced", "Apex winter event dates revealed",
                       "Frostbite Siege: Apex Legends event details", "Apex Legends goes cold in January"],
                "pt": ["Apex Legends anuncia evento de inverno", "Frostbite Siege chega ao Apex em janeiro"]},
        n_articles=12,
    ),
    VolumeCase(
        id="syn_28", topic="syn_divinity", story="showcase_inverno", day="2026-12-17", holdout=True,
        headline=FactSpec("syn_28_f1", "A Larian mostrou o primeiro chefe de Divinity, o Rei de Cinzas, numa "
                          "transmissão de inverno.",
                          "Larian showed Divinity's first boss, the Ash King, during its winter livestream.",
                          "A Larian mostrou o primeiro chefe de Divinity, o Rei de Cinzas, na transmissão de inverno."),
        extras=[
            FactSpec("syn_28_f2", "A luta contra o Rei de Cinzas tem três fases.",
                     "The Ash King fight has three phases.", "A luta contra o Rei de Cinzas tem três fases."),
            FactSpec("syn_28_f3", "O jogo terá um bestiário que se preenche ao derrotar inimigos.",
                     "Divinity will have a bestiary that fills in as you defeat enemies.",
                     "Divinity terá um bestiário que se preenche conforme você derrota inimigos."),
            FactSpec("syn_28_f4", "A trilha sonora é de Borislav Slavov, compositor de Baldur's Gate 3.",
                     "The soundtrack is by Borislav Slavov, composer of Baldur's Gate 3.",
                     "A trilha sonora é de Borislav Slavov, compositor de Baldur's Gate 3."),
            FactSpec("syn_28_f5", "A transmissão teve 1,2 milhão de espectadores ao vivo.",
                     "The stream peaked at 1.2 million live viewers.",
                     "A transmissão teve pico de 1,2 milhão de espectadores ao vivo."),
        ],
        recap={"en": "The first full gameplay showing is still planned for PAX East in April 2027.",
               "pt": "A primeira apresentação completa de gameplay continua marcada para a PAX East, em abril de 2027."},
        titles={"en": ["Divinity's first boss revealed", "Larian shows off the Ash King", "Divinity winter stream recap",
                       "Meet the Ash King, Divinity's first boss"],
                "pt": ["Divinity: Larian revela o primeiro chefe", "Rei de Cinzas é o primeiro chefe de Divinity"]},
        n_articles=12,
    ),
]


def build_articles(case: VolumeCase) -> tuple[list[dict], dict[str, list[str]]]:
    """Matérias do caso e, para cada fato, as matérias onde ele aparece."""
    rng = random.Random(case.id)
    langs = ["pt" if rng.random() < case.pt_share else "en" for _ in range(case.n_articles)]
    langs[0] = "en"
    # os fatos secundários vão para matérias do meio para o fim (a primeira só tem a manchete, como na vida real)
    slots = list(range(1, case.n_articles))
    rng.shuffle(slots)
    owner = {f.id: slots[i % len(slots)] for i, f in enumerate(case.extras)}
    sources = {case.headline.id: []} | {f.id: [] for f in case.extras}
    articles = []
    for i, lang in enumerate(langs):
        mine = [f for f in case.extras if owner[f.id] == i]
        filler = rng.sample(FILLER[lang], len(FILLER[lang]))
        head = [rng.choice(OPENINGS[lang]), getattr(case.headline, lang), case.recap[lang]]
        tail = rng.sample(OPINIONS[lang], 2) + [RELATED[lang]]
        body: list[str] = []
        while filler and len(" ".join(head + body + [getattr(f, lang) for f in mine] + tail + [filler[0]])) <= TARGET_CHARS:
            body.append(filler.pop())
        middle = len(body) // 2  # o fato secundário fica enterrado no meio do enchimento
        text = " ".join(head + body[:middle] + [getattr(f, lang) for f in mine] + body[middle:] + tail)
        assert len(text) <= TEXT_CHARS, (case.id, i, len(text))
        key = f"{case.id}_a{i + 1}"
        articles.append({"id": key, "topic": case.topic, "language": lang,
                         "published_at": f"{case.day}T{8 + i:02d}:{rng.randrange(60):02d}:00Z",
                         "source": rng.choice(SOURCES[lang]), "title": rng.choice(case.titles[lang]), "text": text})
        sources[case.headline.id].append(f"syn:{key}")
        for f in mine:
            sources[f.id].append(f"syn:{key}")
    return articles, sources


def _q(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def render() -> str:
    out = [BEGIN, "# Casos de volume: muitas matérias repetindo a manchete, cada fato secundário numa matéria só,",
           "# no meio de texto de enchimento. Molde: div_01 (entrevista do Divinity, 22 matérias, recall 3/9).", ""]
    for case in CASES:
        articles, sources = build_articles(case)
        for a in articles:
            out += ["[[article]]", f"id = {_q(a['id'])}", f"topic = {_q(a['topic'])}", f"language = {_q(a['language'])}",
                    f"published_at = {a['published_at']}", f"source = {_q(a['source'])}", f"title = {_q(a['title'])}",
                    f"text = {_q(a['text'])}", ""]
        out += ["[[case]]", f"id = {_q(case.id)}", f"topic = {_q(case.topic)}", f"story = {_q(case.story)}",
                f"day = {_q(case.day)}", f"holdout = {str(case.holdout).lower()}", 'novelty = "new"',
                'tags = ["muitos_fatos", "volume_alto", "fatos_espalhados"]',
                "articles = [" + ", ".join(_q(f"syn:{a['id']}") for a in articles) + "]", ""]
        for f in [case.headline, *case.extras]:
            src = sources[f.id][:3]
            out += ["[[case.fact]]", f"id = {_q(f.id)}", f"text = {_q(f.gold)}", f"major = {str(f.major).lower()}",
                    f"status = {_q(f.status)}", "sources = [" + ", ".join(_q(s) for s in src) + "]", ""]
    out.append(END)
    return "\n".join(out) + "\n"


def write(path: Path = PATH) -> None:
    text = path.read_text(encoding="utf-8")
    block = render()
    if BEGIN in text:
        text = text[:text.index(BEGIN)] + block + text[text.index(END) + len(END) + 1:]
    else:
        text = text.rstrip("\n") + "\n\n" + block
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    write()
    print(f"bloco de volume gravado em {PATH}: {', '.join(c.id for c in CASES)}")
