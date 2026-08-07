"""
Análises sobre dataset/questoes.jsonl para o relatório visual.

Três blocos:
  1. Cobertura edital x dataset  — onde há questão para treinar e onde não há
  2. Questões recicladas         — near-duplicates via TF-IDF + cosseno
  3. Deriva temporal de assuntos — o que sobe rumo a 2027

Saída: dataset/analise.json

Sem sklearn/scipy no ambiente: TF-IDF e cosseno são implementados aqui, com
blocagem por índice invertido para não materializar a matriz N x N.

Uso:
    python analise.py
"""

import json
import math
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

ENTRADA = Path("dataset/questoes.jsonl")
SAIDA = Path("dataset/analise.json")

# ----------------------------------------------------------------- 1. edital
# Tópicos de TI do edital BACEN 2024 (nota "Banco Central - Pré-estudo").
# O peso é o nº de questões que o edital atribui ao bloco.
EDITAL = {
    "Ciência de Dados": (14, [
        ("Aprendizado de máquina", r"aprendizado de m[aá]quina|machine learning|\bsupervisionad|classifica[çc][ãa]o de dados|[aá]rvore de decis[ãa]o|random forest|\bsvm\b|k-?means"),
        ("Deep learning", r"deep learning|aprendizado profundo|rede neural profunda"),
        ("Processamento de linguagem natural", r"linguagem natural|\bpln\b|\bnlp\b|tokeniza|embedding|word2vec|bag of words|\bbow\b|stemming|lematiza"),
        ("Big data", r"big data|hadoop|\bspark\b|mapreduce|\bhdfs\b|namenode"),
        ("Qualidade de dados", r"qualidade de dados|data quality|profiling|deduplica|dados? ausente|dados? faltante|outlier"),
        ("Tipos de aprendizado", r"n[ãa]o supervisionad|semissupervisionad|semi-?supervisionad|por refor[çc]o|reinforcement learning|transfer[êe]ncia de aprendizado|transfer learning"),
        ("LLM e IA generativa", r"\bllm\b|modelos? de linguagem|ia generativa|intelig[êe]ncia artificial generativa|\bgpt\b|transformer|prompt|fine-?tuning|\brag\b"),
        ("Redes neurais", r"rede[s]? neura|perceptron|retropropaga|backpropagation|\bcnn\b|\brnn\b|\blstm\b|fun[çc][ãa]o de ativa"),
        ("MLOps", r"\bmlops\b|versionamento de modelo|implanta[çc][ãa]o de modelo|drift de modelo|ciclo de vida do modelo"),
        ("Governança e ética na IA", r"[ée]tica.{0,30}intelig[êe]ncia artificial|vi[ée]s algor[ií]tmico|explicabilidade|transpar[êe]ncia algor|ia respons[áa]vel|governan[çc]a.{0,20}\bia\b"),
    ]),
    "Segurança da Informação": (7, [
        ("Identidades e acesso (SSO, SAML, OAuth2, OIDC)", r"\bsso\b|single sign|\bsaml\b|oauth|openid|federa[çc][ãa]o de identidade"),
        ("Privacidade e segurança por padrão", r"privacy by design|privacy by default|privacidade desde a concep|seguran[çc]a por padr[ãa]o"),
        ("Ataques e vulnerabilidades", r"ataque|vulnerabilidad|malware|ransomware|phishing|\bddos\b|inje[çc][ãa]o de|explora[çc][ãa]o"),
        ("Controles e testes web / web services", r"\bowasp\b|\bxss\b|cross-?site|sql injection|\bcsrf\b|teste de penetra|pentest|\bsast\b|\bdast\b"),
        ("MFA", r"\bmfa\b|m[uú]ltiplos fatores|dois fatores|\b2fa\b|autentica[çc][ãa]o multifator"),
        ("Soluções (firewall, IDS/IPS, SIEM, PAM…)", r"firewall|\bids\b|\bips\b|\bsiem\b|\bpam\b|\biam\b|antiv[íi]rus|antispam|proxy revers"),
        ("Frameworks (MITRE, CIS, NIST CSF)", r"mitre|att&ck|cis controls|nist.{0,10}csf|cybersecurity framework"),
        ("Tratamento de incidentes", r"incidente[s]? cibern|resposta a incidente|gest[ãa]o de incidente|\bcsirt\b|\bcert\b"),
        ("Criptografia e certificação digital", r"criptografi|assinatura digital|certificad[oa] digital|\bicp-?brasil\b|chave p[úu]blica|\bhash\b|\baes\b|\brsa\b"),
        ("Segurança em nuvem e contêineres", r"seguran[çc]a.{0,20}nuvem|seguran[çc]a.{0,20}cont[êe]iner|\bcspm\b|\bcwpp\b|\bcnapp\b|zero trust"),
    ]),
    "Engenharia de Software": (24, [
        ("Arquitetura web (HTTP, gRPC, WebSocket, TLS…)", r"\bhttp/?[123]\b|\bgrpc\b|websocket|\btls\b|\bssl\b|balanceamento de carga|proxy revers|\bcdn\b|\bdns\b"),
        ("DevOps, DevSecOps, CI/CD", r"devops|devsecops|\bci/?cd\b|integra[çc][ãa]o cont[íi]nua|entrega cont[íi]nua|pipeline de|gitops"),
        ("Desenvolvimento seguro", r"desenvolvimento seguro|\bsdl\b|\bssdlc\b|\bclasp\b|codifica[çc][ãa]o segura"),
        ("Testes (unitário, integração, TDD, BDD)", r"teste[s]? unit|teste[s]? de integra|\btdd\b|\bbdd\b|teste[s]? de software|cobertura de teste|\bmock\b"),
        ("Arquiteturas (microsserviços, eventos, serverless)", r"microssservi|microsservi|micro-?servi|serverless|orienta[çc][ãa]o a eventos|arquitetura em camadas|cliente-?servidor|\bsoa\b|api gateway"),
        ("UX e UI design", r"\bux\b|\bui\b|usabilidade|experi[êe]ncia do usu[áa]rio|design thinking|acessibilidade|\bwcag\b"),
        ("Programação assíncrona", r"ass[íi]ncron|\bajax\b|multithread|concorr[êe]ncia|\bpromise\b|callback"),
        ("RESTful e GraphQL", r"\brest\b|restful|graphql"),
        ("Web services", r"web service|\bsoap\b|\bwsdl\b|\buddi\b"),
        ("Padrões GoF e GRASP", r"\bgof\b|gang of four|padr[ãa]o de projeto|padr[õo]es de projeto|design pattern|\bgrasp\b|singleton|factory|observer|facade|decorator"),
        ("Git", r"\bgit\b|gitflow|reposit[óo]rio.{0,15}vers|controle de vers[ãa]o|\bcommit\b|\bbranch\b|merge request|pull request"),
        ("Python e Java", r"\bpython\b|\bjava\b|\bjvm\b|spring|hibernate|\bpandas\b|\bnumpy\b"),
        ("Transações distribuídas", r"transa[çc][ãa]o distribu|two-?phase commit|\b2pc\b|\bsaga\b|\bcqrs\b|consist[êe]ncia eventual"),
        ("DLT e blockchain", r"\bdlt\b|distributed ledger|blockchain|livro-?raz[ãa]o|tokeniza[çc][ãa]o|\bdrex\b|smart contract"),
    ]),
    "Infraestrutura em TI": (17, [
        ("Infraestrutura como código", r"infraestrutura como c[óo]digo|\biac\b|terraform|cloudformation"),
        ("Docker e Kubernetes", r"docker|kubernetes|cont[êe]iner|container|\bpod\b|\bk8s\b|orquestra[çc][ãa]o de cont"),
        ("Serviços Windows Server (DNS, DHCP, AD…)", r"active directory|\bad\b.{0,15}dom[íi]nio|\bdhcp\b|windows server|\bradius\b|kerberos|controlador de dom"),
        ("Monitoração e observabilidade", r"monitora|observabilidade|prometheus|grafana|nagios|zabbix|\bapm\b|elasticsearch|kibana|\blog[s]? de"),
        ("Protocolos de aplicação (SMTP, LDAP, NFS, SMB)", r"\bsmtp\b|\bldap\b|\bnfs\b|\bsmb\b|\bcifs\b|\bimap\b|\bpop3\b|\bsnmp\b"),
        ("Tolerância a falhas e continuidade", r"toler[âa]ncia a falhas|alta disponibilidade|continuidade de neg|\bdrp\b|recupera[çc][ãa]o de desastre|failover|failback|\bbia\b|\brto\b|\brpo\b"),
        ("Nuvem (IaaS, PaaS, SaaS)", r"\biaas\b|\bpaas\b|\bsaas\b|computa[çc][ãa]o em nuvem|nuvem p[úu]blica|nuvem h[íi]brida|multi-?cloud"),
        ("Virtualização", r"virtualiza|hipervisor|hypervisor|m[áa]quina virtual|\bvm\b|vmware|hyper-?v"),
        ("Sistemas operacionais (Windows Server, Linux)", r"\blinux\b|sistema operacional|\bkernel\b|shell script|powershell|\bbash\b|systemd|permiss[õo]es de arquivo"),
        ("LAN, WAN e SDN", r"\blan\b|\bwan\b|\bsdn\b|\bvlan\b|topologia de rede|rede local"),
        ("Puppet e Ansible", r"\bpuppet\b|\bansible\b|playbook|chef\b"),
    ]),
    "Banco de Dados": (4, [
        ("SGBD SQL e NoSQL", r"\bsgbd\b|\bnosql\b|mongodb|cassandra|redis|neo4j|banco de dados relacional|\bacid\b|teorema cap"),
        ("Modelagem (relacional, multidimensional)", r"modelagem de dados|normaliza[çc][ãa]o|forma normal|\b[123]fn\b|modelo conceitual|entidade-?relacionamento|\bder\b|multidimensional|esquema estrela|star schema"),
        ("SQL e PL/SQL", r"\bselect\b|\binsert\b|\bupdate\b|\bdelete\b|\bjoin\b|subquery|subconsulta|\bpl/?sql\b|stored procedure|trigger|\bindex\b|[íi]ndice"),
        ("BI (DW, DataMart, DataLake, DataMesh)", r"data ?warehouse|data ?mart|data ?lake|data ?mesh|data ?fabric|\betl\b|\belt\b|\bolap\b|business intelligence|\bbi\b"),
    ]),
    "Gestão em TI": (4, [
        ("Kanban", r"\bkanban\b|quadro kanban|\bwip\b|limite de trabalho"),
        ("Scrum", r"\bscrum\b|sprint|product owner|scrum master|backlog|daily|retrospectiva"),
        ("Governança de dados", r"governan[çc]a de dados|\bdama\b|\bdmbok\b|data steward|cat[áa]logo de dados|linhagem de dados"),
        ("ITIL v4", r"\bitil\b|gerenciamento de servi[çc]o|\bitsm\b|cadeia de valor de servi|pr[áa]ticas de gerenciamento"),
    ]),
}

# ------------------------------------------------------------------ utilidades
STOPWORDS = set("""
a o as os um uma uns umas de do da dos das em no na nos nas por para com sem sob
sobre entre ate apos e ou mas que se como quando onde qual quais cujo cuja ser
sao foi eram esta estao tem tem ha havia isso isto aquilo seu sua seus suas
ao aos à às pelo pela pelos pelas nao mais menos muito pouco todo toda todos
todas cada outro outra outros outras mesmo mesma tal tais item itens julgue
seguinte seguintes proximo proxima proximos proximas respeito acerca relativo
relativa relativos relativas referente seguir subsequente subsequentes
""".split())


def _sem_acento(s):
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if unicodedata.category(c) != "Mn")


def tokenizar(texto):
    t = _sem_acento(texto.lower())
    return [w for w in re.findall(r"[a-z0-9]{3,}", t) if w not in STOPWORDS]


# --------------------------------------------------------- 1. cobertura edital
def cobertura(qs):
    campos = [(q, " ".join([q["item"], q["comando"], " ".join(q["assuntos"])]))
              for q in qs]
    blocos = []
    for bloco, (peso, topicos) in EDITAL.items():
        linhas = []
        for nome, padrao in topicos:
            rx = re.compile(padrao, re.I)
            casos = [q for q, txt in campos if rx.search(txt)]
            por_ano = Counter(q["ano"] for q in casos)
            linhas.append({
                "topico": nome,
                "questoes": len(casos),
                "por_ano": {str(a): por_ano.get(a, 0) for a in (2024, 2025, 2026)},
                "pct_C": (round(100 * sum(1 for q in casos if q["gabarito"] == "C")
                                / len(casos), 1) if casos else None),
            })
        linhas.sort(key=lambda x: -x["questoes"])
        blocos.append({
            "bloco": bloco,
            "peso_edital": peso,
            "topicos": linhas,
            "sem_questao": [l["topico"] for l in linhas if l["questoes"] == 0],
            "escassos": [l["topico"] for l in linhas if 0 < l["questoes"] < 20],
        })
    return blocos


# ------------------------------------------------------- 2. questões recicladas
def recicladas(qs, limiar=0.72):
    docs = [tokenizar(q["item"]) for q in qs]
    N = len(docs)

    df = Counter()
    for d in docs:
        df.update(set(d))
    idf = {t: math.log(N / (1 + n)) for t, n in df.items()}

    vetores = []
    for d in docs:
        tf = Counter(d)
        v = {t: (1 + math.log(c)) * idf[t] for t, c in tf.items()}
        norma = math.sqrt(sum(x * x for x in v.values())) or 1.0
        vetores.append({t: x / norma for t, x in v.items()})

    # blocagem: só termos discriminativos geram candidatos
    invertido = defaultdict(list)
    for i, d in enumerate(docs):
        for t in set(d):
            if 2 <= df[t] <= 60:
                invertido[t].append(i)

    compartilhados = Counter()
    for ids in invertido.values():
        if len(ids) > 60:
            continue
        for a, b in combinations(sorted(ids), 2):
            compartilhados[(a, b)] += 1

    pares = []
    for (a, b), n in compartilhados.items():
        if n < 4:
            continue
        va, vb = vetores[a], vetores[b]
        if len(va) > len(vb):
            va, vb = vb, va
        sim = sum(x * vb.get(t, 0.0) for t, x in va.items())
        if sim >= limiar:
            pares.append((sim, a, b))

    # componentes conexas -> grupos de questões equivalentes
    pai = list(range(N))

    def raiz(x):
        while pai[x] != x:
            pai[x] = pai[pai[x]]
            x = pai[x]
        return x

    for _, a, b in pares:
        ra, rb = raiz(a), raiz(b)
        if ra != rb:
            pai[ra] = rb

    grupos = defaultdict(list)
    for _, a, b in pares:
        grupos[raiz(a)].extend([a, b])

    saida = []
    for membros in grupos.values():
        idx = sorted(set(membros))
        if len(idx) < 2:
            continue
        itens = [qs[i] for i in idx]
        gab = Counter(q["gabarito"] for q in itens)
        saida.append({
            "tamanho": len(idx),
            "disciplina": Counter(q["disciplina"] for q in itens).most_common(1)[0][0],
            "orgaos": sorted({q["orgao"] for q in itens if q["orgao"]}),
            "anos": sorted({q["ano"] for q in itens}),
            "gabaritos": dict(gab),
            "consistente": len(gab) == 1,
            "ids": [q["id"] for q in itens],
            "amostra": itens[0]["item"][:260],
        })
    saida.sort(key=lambda g: (-g["tamanho"], g["disciplina"]))
    return saida


# --------------------------------------------------------- 3. deriva temporal
def deriva(qs, minimo=20):
    total_ano = Counter(q["ano"] for q in qs)
    por_assunto = defaultdict(Counter)
    for q in qs:
        for a in q["assuntos"]:
            por_assunto[a][q["ano"]] += 1

    linhas = []
    for assunto, c in por_assunto.items():
        total = sum(c.values())
        if total < minimo:
            continue
        # densidade = questões do assunto por 1000 questões daquele ano
        dens = {ano: 1000 * c.get(ano, 0) / total_ano[ano] for ano in (2024, 2025, 2026)}
        linhas.append({
            "assunto": assunto,
            "total": total,
            "por_ano": {str(a): c.get(a, 0) for a in (2024, 2025, 2026)},
            "densidade": {str(a): round(dens[a], 2) for a in (2024, 2025, 2026)},
            "delta": round(dens[2026] - dens[2024], 2),
        })
    linhas.sort(key=lambda x: -x["delta"])
    return {"total_por_ano": {str(a): total_ano[a] for a in (2024, 2025, 2026)},
            "assuntos": linhas}


def main():
    qs = [json.loads(l) for l in ENTRADA.open(encoding="utf-8")]
    print(f"lidas {len(qs)} questoes\n")

    print("1/3 cobertura edital...")
    cob = cobertura(qs)
    for b in cob:
        print(f"   {b['bloco']}: {len(b['sem_questao'])} sem questao, "
              f"{len(b['escassos'])} escassos")

    print("2/3 questoes recicladas...")
    rec = recicladas(qs)
    print(f"   {len(rec)} grupos, {sum(g['tamanho'] for g in rec)} questoes envolvidas")
    print(f"   inconsistentes (mesmo texto, gabarito diferente): "
          f"{sum(1 for g in rec if not g['consistente'])}")

    print("3/3 deriva temporal...")
    der = deriva(qs)
    print(f"   {len(der['assuntos'])} assuntos com volume suficiente")

    SAIDA.write_text(json.dumps({
        "total": len(qs),
        "cobertura": cob,
        "recicladas": rec,
        "deriva": der,
    }, ensure_ascii=False), encoding="utf-8")
    print(f"\n-> {SAIDA}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
