"""API de Banco de Questões - TJ-SP Escrevente Técnico Judiciário."""
import json, os, sqlite3, secrets
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, Query, Header, Depends
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

BASE = Path(__file__).parent
DB_PATH = os.getenv("DB_PATH", str(BASE / "questoes.db"))
API_KEY = os.getenv("API_KEY")
LETRAS = ["A", "B", "C", "D", "E"]
RESUMOS = {m["id"]: m for m in json.loads((BASE / "conteudos.json").read_text(encoding="utf-8"))}
CONTEUDOS = [{"pontos": [], "fontes": [], **RESUMOS.get(t["id"], {}), **t,
              "tem_resumo": t["id"] in RESUMOS, "questoes": []}
             for t in json.loads((BASE / "topicos.json").read_text(encoding="utf-8"))]
TOPICOS = {m["id"]: m for m in CONTEUDOS}
CLASSIFICACAO = {}
for caderno in json.loads((BASE / "classificacao.json").read_text(encoding="utf-8")):
    for questao in caderno["questoes"]:
        chave = (caderno["prova"], questao["numero"])
        ids = questao["topicos"]
        if chave in CLASSIFICACAO or not ids or len(ids) != len(set(ids)):
            raise ValueError(f"Classificação repetida ou vazia: {chave}")
        CLASSIFICACAO[chave] = ids
        for id in ids:
            TOPICOS[id]["questoes"].append({"prova": chave[0], "numero": chave[1]})
COLUNAS_NOVAS = {"prova": "TEXT", "numero": "INTEGER", "texto_base": "TEXT",
                 "imagens": "TEXT", "observacoes": "TEXT"}

app = FastAPI(title="Banco de Questões TJ-SP Escrevente", version="1.1.0")
(BASE / "imagens").mkdir(exist_ok=True)
app.mount("/imagens", StaticFiles(directory=BASE / "imagens"), name="imagens")


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    try:
        with c:
            yield c
    finally:
        c.close()


def init_db():
    with conn() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("""CREATE TABLE IF NOT EXISTS questoes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            disciplina TEXT NOT NULL, assunto TEXT, banca TEXT, ano INTEGER,
            dificuldade TEXT, enunciado TEXT NOT NULL,
            alternativas TEXT NOT NULL, gabarito TEXT NOT NULL, comentario TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS respostas(
            id INTEGER PRIMARY KEY AUTOINCREMENT, questao_id INTEGER,
            marcada TEXT, correta INTEGER, em TEXT DEFAULT CURRENT_TIMESTAMP)""")
        existentes = {r["name"] for r in c.execute("PRAGMA table_info(questoes)")}
        for col, tipo in COLUNAS_NOVAS.items():      # migração de bancos antigos
            if col not in existentes:
                c.execute(f"ALTER TABLE questoes ADD COLUMN {col} {tipo}")
        # migração de bancos antigos: nome único de disciplina e prova nomeada nas questões de exemplo
        c.execute("UPDATE questoes SET disciplina='Língua Portuguesa' WHERE disciplina='Português'")
        c.execute("UPDATE questoes SET prova='Questões autorais (exemplo)', numero=id WHERE banca='Autoral' AND prova IS NULL")
        if c.execute("PRAGMA user_version").fetchone()[0] == 0:
            cadernos = sorted((BASE / "dados").glob("*.json"))
            for arquivo in [BASE / "seed.json", *cadernos]:
                for q in json.loads(arquivo.read_text(encoding="utf-8")):
                    insert(c, q)
            c.execute("PRAGMA user_version = 1")


def insert(c, q: dict) -> Optional[int]:
    """Insere a questão; se (prova, numero) já existir, ignora e devolve None."""
    if q.get("prova") and q.get("numero") is not None:
        if c.execute("SELECT 1 FROM questoes WHERE prova=? AND numero=?", (q["prova"], q["numero"])).fetchone():
            return None
    cur = c.execute(
        """INSERT INTO questoes(disciplina,assunto,banca,ano,dificuldade,enunciado,alternativas,gabarito,
           comentario,prova,numero,texto_base,imagens,observacoes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (q["disciplina"], q.get("assunto"), q.get("banca"), q.get("ano"), q.get("dificuldade"),
         q["enunciado"], json.dumps(q["alternativas"], ensure_ascii=False), q["gabarito"],
         q.get("comentario"), q.get("prova"), q.get("numero"), q.get("texto_base"),
         json.dumps(q.get("imagens") or [], ensure_ascii=False), q.get("observacoes")))
    return cur.lastrowid


init_db()


class QuestaoIn(BaseModel):
    disciplina: str
    assunto: Optional[str] = None
    banca: Optional[str] = "VUNESP"
    ano: Optional[int] = None
    dificuldade: Optional[str] = Field(None, pattern="^(facil|medio|dificil)$")
    enunciado: str
    alternativas: dict[str, str]
    gabarito: str
    comentario: Optional[str] = None
    prova: Optional[str] = None
    numero: Optional[int] = None
    texto_base: Optional[str] = None
    imagens: list[str] = []
    observacoes: Optional[str] = None


class RespostaIn(BaseModel):
    alternativa: str


def publica(row, com_gabarito=False):
    d = dict(row)
    d["anulada"] = d["gabarito"] == "N"
    d["alternativas"] = json.loads(d["alternativas"])
    d["imagens"] = [f"/imagens/{n}" for n in json.loads(d.get("imagens") or "[]")]
    d["topicos"] = [{"id": id, "titulo": TOPICOS[id]["titulo"]}
                    for id in CLASSIFICACAO.get((d.get("prova"), d.get("numero")), [])]
    if not com_gabarito:
        d.pop("gabarito"); d.pop("comentario")
    return d


def auth(x_api_key: str = Header(default="")):
    if not API_KEY or not secrets.compare_digest(x_api_key.encode(), API_KEY.encode()):
        raise HTTPException(401, "API key inválida")


@app.get("/disciplinas")
def disciplinas():
    with conn() as c:
        rows = c.execute("SELECT disciplina, COUNT(*) total FROM questoes GROUP BY disciplina ORDER BY disciplina").fetchall()
    return [dict(r) for r in rows]


@app.get("/provas")
def provas():
    with conn() as c:
        rows = c.execute("SELECT prova, banca, ano, COUNT(*) total FROM questoes WHERE prova IS NOT NULL GROUP BY prova ORDER BY ano, prova").fetchall()
    return [dict(r) for r in rows]


def anos_selecionados(ano, anos):
    """Normaliza o filtro sem duplicar questões ou aceitar SQL na lista de anos."""
    if anos is None:
        return [] if ano is None else [ano]
    if ano is not None:
        raise HTTPException(422, "Use ano ou anos, não ambos")
    partes = anos.split(",")
    if len(partes) > 30 or any(len(p.strip()) != 4 or
            any(c not in "0123456789" for c in p.strip()) or
            not 1000 <= int(p.strip()) <= 9999 for p in partes):
        raise HTTPException(422, "Informe até 30 anos de quatro dígitos, separados por vírgula")
    return sorted({int(p.strip()) for p in partes}, reverse=True)


def filtrar_anos(where, args, anos):
    if anos:
        where.append("ano IN (" + ",".join("?" for _ in anos) + ")")
        args.extend(anos)


@app.get("/painel")
def painel(ano: Optional[int] = None, disciplina: Optional[str] = None,
           anos: Optional[str] = Query(None, max_length=300, description="Anos separados por vírgula; não combinar com ano")):
    """Contagens agregadas do recorte; não envia questões nem gabaritos ao painel."""
    where, args = [], []
    selecionados = anos_selecionados(ano, anos)
    filtrar_anos(where, args, selecionados)
    if disciplina:
        where.append("disciplina = ? COLLATE NOCASE"); args.append(disciplina)
    sql = "SELECT prova, numero, disciplina, banca FROM questoes"
    with conn() as c:
        rows = c.execute(sql + (" WHERE " + " AND ".join(where) if where else ""), args).fetchall()
    materias = Counter(r["disciplina"] for r in rows)
    reais = [r for r in rows if (r["banca"] or "").casefold() == "vunesp"]
    assuntos = Counter()
    for row in reais:
        for id in CLASSIFICACAO.get((row["prova"], row["numero"]), []):
            # O guia de leitura de notícias é um agrupador; os conteúdos específicos já são contados.
            if id != "atualidades":
                assuntos[id] += 1
    ranking = [{"id": id, "titulo": TOPICOS[id]["titulo"],
                "disciplina": TOPICOS[id]["disciplina"], "total": total}
               for id, total in assuntos.items()]
    ranking.sort(key=lambda item: (-item["total"], item["titulo"].casefold()))
    return {"ano": ano, "anos": selecionados, "total": len(rows), "cadernos": len({r["prova"] for r in rows if r["prova"]}),
            "disciplinas": [{"disciplina": name, "total": total} for name, total in sorted(materias.items())],
            "total_prioridade": len(reais), "cadernos_prioridade": len({r["prova"] for r in reais if r["prova"]}),
            "assuntos": ranking}


def filtro_topico(topico):
    """Classificação por prova/número, independente da ordem de importação."""
    modulo = TOPICOS.get(topico)
    if not modulo:
        raise HTTPException(404, "Assunto não encontrado")
    groups = {}
    for ref in modulo["questoes"]:
        groups.setdefault(ref["prova"], set()).add(ref["numero"])
    clauses, args = [], []
    for prova, numbers in groups.items():
        numbers = sorted(numbers)
        clauses.append("(prova = ? AND numero IN (" + ",".join("?" for _ in numbers) + "))")
        args.extend([prova, *numbers])
    return "(" + " OR ".join(clauses) + ")" if clauses else "0", args


@app.get("/conteudos")
def conteudos():
    result = []
    with conn() as c:
        for modulo in CONTEUDOS:
            clause, args = filtro_topico(modulo["id"])
            rows = c.execute("SELECT disciplina, gabarito FROM questoes WHERE " + clause, args).fetchall()
            result.append({**{k: v for k, v in modulo.items() if k != "questoes"},
                "total": len(rows), "disponiveis": sum(r["gabarito"] != "N" for r in rows),
                "totais_por_disciplina": {d: sum(r["disciplina"] == d for r in rows)
                                          for d in {r["disciplina"] for r in rows}},
                "disciplinas": sorted({r["disciplina"] for r in rows})})
    return result


@app.get("/questoes")
def listar(disciplina: Optional[str] = None, assunto: Optional[str] = None,
           banca: Optional[str] = None, ano: Optional[int] = None,
           anos: Optional[str] = Query(None, max_length=300, description="Anos separados por vírgula; não combinar com ano"),
           dificuldade: Optional[str] = None, prova: Optional[str] = None, topico: Optional[str] = None,
           q: Optional[str] = Query(None, description="busca no enunciado"),
           limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    where, args = [], []
    filtrar_anos(where, args, anos_selecionados(ano, anos))
    for col, val in [("disciplina", disciplina), ("assunto", assunto), ("banca", banca),
                     ("dificuldade", dificuldade), ("prova", prova)]:
        if val is not None:
            where.append(f"{col} = ? COLLATE NOCASE"); args.append(val)
    if q:
        where.append("enunciado LIKE ?"); args.append(f"%{q}%")
    if topico:
        clause, values = filtro_topico(topico)
        where.append(clause); args.extend(values)
    sql = "FROM questoes" + (" WHERE " + " AND ".join(where) if where else "")
    with conn() as c:
        total = c.execute(f"SELECT COUNT(*) {sql}", args).fetchone()[0]
        rows = c.execute(f"SELECT * {sql} ORDER BY COALESCE(prova,''), COALESCE(numero,id) LIMIT ? OFFSET ?",
                         args + [limit, offset]).fetchall()
    return {"total": total, "limit": limit, "offset": offset, "itens": [publica(r) for r in rows]}


@app.get("/questoes/aleatorias")
def aleatorias(n: int = Query(10, ge=1, le=100), disciplina: Optional[str] = None,
               prova: Optional[str] = None, topico: Optional[str] = None, ano: Optional[int] = None,
               anos: Optional[str] = Query(None, max_length=300, description="Anos separados por vírgula; não combinar com ano")):
    where, args = ["gabarito != 'N'"], []
    filtrar_anos(where, args, anos_selecionados(ano, anos))
    if disciplina:
        where.append("disciplina = ? COLLATE NOCASE"); args.append(disciplina)
    if prova:
        where.append("prova = ?"); args.append(prova)
    if topico:
        clause, values = filtro_topico(topico)
        where.append(clause); args.extend(values)
    sql = "SELECT * FROM questoes WHERE " + " AND ".join(where)
    with conn() as c:
        rows = c.execute(sql + " ORDER BY RANDOM() LIMIT ?", args + [n]).fetchall()
    return [publica(r) for r in rows]


@app.get("/questoes/{qid}")
def obter(qid: int):
    with conn() as c:
        r = c.execute("SELECT * FROM questoes WHERE id=?", (qid,)).fetchone()
    if not r:
        raise HTTPException(404, "Questão não encontrada")
    return publica(r)


@app.post("/questoes/{qid}/responder")
def responder(qid: int, body: RespostaIn):
    marcada = body.alternativa.strip().upper()
    with conn() as c:
        r = c.execute("SELECT * FROM questoes WHERE id=?", (qid,)).fetchone()
        if not r:
            raise HTTPException(404, "Questão não encontrada")
        if r["gabarito"] == "N":
            raise HTTPException(409, "Questão anulada pela banca")
        if marcada not in json.loads(r["alternativas"]):
            raise HTTPException(422, "Alternativa inexistente nesta questão")
        ok = marcada == r["gabarito"]
        c.execute("INSERT INTO respostas(questao_id,marcada,correta) VALUES(?,?,?)", (qid, marcada, int(ok)))
    return {"correta": ok, "gabarito": r["gabarito"], "comentario": r["comentario"]}


@app.get("/questoes/{qid}/estatisticas")
def estat_questao(qid: int):
    with conn() as c:
        t, a = c.execute("SELECT COUNT(*), COALESCE(SUM(correta),0) FROM respostas WHERE questao_id=?", (qid,)).fetchone()
    return {"respostas": t, "acertos": a, "taxa_acerto": round(a / t, 3) if t else None}


@app.post("/questoes", status_code=201, dependencies=[Depends(auth)])
def criar(q: QuestaoIn):
    if q.gabarito not in q.alternativas:
        raise HTTPException(422, "Gabarito deve ser uma das alternativas")
    if not set(q.alternativas) <= set(LETRAS):
        raise HTTPException(422, "Alternativas devem usar as letras A-E")
    with conn() as c:
        novo = insert(c, q.model_dump())
    if novo is None:
        raise HTTPException(409, "Já existe questão com esta prova e número")
    return {"id": novo}


@app.delete("/questoes/{qid}", status_code=204, dependencies=[Depends(auth)])
def apagar(qid: int):
    with conn() as c:
        c.execute("DELETE FROM questoes WHERE id=?", (qid,))
