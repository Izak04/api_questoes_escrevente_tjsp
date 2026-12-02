# API de questões para Escrevente Técnico Judiciário do TJ-SP

Projeto pessoal de estudos em Python, FastAPI e SQLite. A API permite cadastrar questões de múltipla escolha, selecionar exercícios por disciplina ou ano e conferir o gabarito depois de responder. Cada tentativa registrada contribui para as estatísticas da questão.

## Acervo incluído

A API acompanha **1.190 questões de 13 cadernos de prova**, além de **10 questões autorais de exemplo**, totalizando **1.200 questões**. Os arquivos JSON de cada caderno ficam em [dados/](dados/). O nome do arquivo indica o ano e a versão. Cada aplicação aparece uma vez.

| Ano | Caderno | Questões |
| --- | --- | ---: |
| 2010 | V1 | 80 |
| 2011 | V1 | 80 |
| 2012 | V1 | 80 |
| 2013 | V1 | 80 |
| 2014 | V4 | 100 |
| 2015 | V1 | 100 |
| 2017 | V4 | 100 |
| 2018 | V2 | 100 |
| 2021 | V1 | 100 |
| 2023 | V3 | 100 |
| 2024 | V3, aplicação regular | 100 |
| 2024 | V3, reaplicação | 100 |
| 2025 | V1 | 70 |

As 10 questões de [seed.json](seed.json) aparecem com a banca `Autoral` e o ano 2026. As figuras referenciadas pelos enunciados estão em [imagens/](imagens/). A rota de detalhe de cada questão fornece o endereço das figuras, quando houver.

## Executar localmente

Com o Python instalado, abra o PowerShell na pasta que contém `app.py` e execute os comandos abaixo. Eles criam um ambiente virtual, instalam as dependências e geram uma chave local para cadastrar e excluir questões.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:API_KEY = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:API_KEY
.\.venv\Scripts\python.exe -m uvicorn app:app
```

Copie a chave exibida para usar no campo `x-api-key` da documentação interativa. Mantenha o terminal aberto durante o uso. Na primeira execução, a API cria o arquivo local `questoes.db` e importa automaticamente os cadernos e as questões autorais. As tentativas de resposta começam em zero. [Abrir a documentação local](http://localhost:8000/docs)

Para experimentar o acervo, consulte [as questões de 2025](http://localhost:8000/questoes?ano=2025) ou [a lista de provas](http://localhost:8000/provas).

## Cadastrar e responder a uma questão própria

1. Na documentação, abra `POST /questoes`, clique em **Try it out** e informe sua chave em `x-api-key`.
2. Cole a questão de exemplo abaixo em **Request body** e clique em **Execute**. A API retorna o `id` da questão cadastrada.

```json
{
  "disciplina": "Língua Portuguesa",
  "assunto": "Verbos",
  "banca": "Autoral",
  "enunciado": "Em qual alternativa o verbo está no futuro do presente?",
  "alternativas": {
    "A": "Ontem revisei a matéria.",
    "B": "Agora reviso a matéria.",
    "C": "Amanhã revisarei a matéria."
  },
  "gabarito": "C",
  "comentario": "A forma “revisarei” indica a primeira pessoa do singular do futuro do presente."
}
```

3. Abra `POST /questoes/{qid}/responder`, clique em **Try it out**, preencha `qid` com o ID recebido e envie `{"alternativa": "C"}`. A resposta traz `"correta": true`, o gabarito e o comentário.
4. Consulte `GET /questoes/{qid}/estatisticas` com o mesmo ID para ver quantas tentativas e acertos foram registrados. A taxa de acerto varia de 0 a 1.

## Rotas

| Método | Rota | Função |
| --- | --- | --- |
| GET | `/questoes` | Lista questões com filtros e paginação. |
| GET | `/questoes/{qid}` | Consulta uma questão pelo ID. |
| GET | `/questoes/aleatorias` | Sorteia até 100 questões válidas para praticar. |
| POST | `/questoes/{qid}/responder` | Registra uma tentativa e retorna a correção. |
| GET | `/questoes/{qid}/estatisticas` | Mostra tentativas, acertos e taxa de acerto da questão. |
| GET | `/disciplinas`, `/provas` | Lista as disciplinas ou provas e seus totais de questões. |
| GET | `/conteudos` | Lista os tópicos configurados e seus totais. |
| GET | `/painel` | Retorna contagens do acervo por disciplina e a frequência dos tópicos classificados nas questões da VUNESP. |
| POST | `/questoes` | Cadastra uma questão. Requer `x-api-key`. |
| DELETE | `/questoes/{qid}` | Exclui uma questão pelo ID. Requer `x-api-key`. |

Para encontrar a questão do exemplo, consulte `GET /questoes?assunto=Verbos`. Para selecionar vários anos, use `GET /questoes?anos=2024,2017`. Os arquivos `topicos.json`, `conteudos.json` e `classificacao.json` contêm o catálogo de tópicos, os resumos e as associações entre tópicos e questões.

## Uso de inteligência artificial

Usei o **OpenAI Codex** para adaptar uma API existente do meu projeto de estudos e preparar esta versão para publicação no GitHub. O Codex também auxiliou na verificação do funcionamento da API e na elaboração deste README.
