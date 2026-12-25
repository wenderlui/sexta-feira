# Agente vigia e professor

Um programa que fica rodando no PC **junto com a Sexta-feira** (`python -m sexta.agente`), de olho nela
e ajudando a IA local a errar menos com o tempo. Tudo local e gratuito: usa o mesmo Ollama da Sexta.

## Como ele liga

- O `scripts\iniciar.ps1` abre o agente escondido antes do servidor.
- Se ele parar, o servidor abre outro em até 10 minutos (só no Windows). `SEXTA_AGENTE_AUTO=0` desliga isso.
- Só um roda por vez (trava na porta 127.0.0.1:8797). O registro fica em `logs\agente.log`.

## O que ele vigia (a cada minuto)

| O quê | Quando avisa no WhatsApp |
| --- | --- |
| Servidor (`/api/health`) | 3 min sem responder, e de novo quando volta (com quanto tempo ficou fora) |
| IA local (Ollama) | 3 min sem responder. Ele também tenta abrir o Ollama de novo (no máximo a cada 15 min) |
| Saúde (`/api/saude`, a cada 10 min) | item vermelho duas vezes seguidas (ex.: WhatsApp desconectado), no máximo a cada 6 h |
| `logs\servidor.log` | não avisa na hora: junta os erros parecidos e conta no relatório |

Se o bot do WhatsApp estiver fora, o aviso vira recado no iPad.

## Como ele ensina (de madrugada)

Às 3h (`AGENTE_HORA_AULA`), com ninguém falando há 10 min:

1. Relê as conversas das últimas 24 h (iPad e WhatsApp) e marca onde ela foi mal:
   a pessoa **corrigiu** ("não, ...", "errado"), **repetiu** a pergunta, ela **disse que não sabia**,
   respondeu **em inglês**, **longo demais** para voz, com **markdown/emoji** na voz, ou **demorou** (> 25 s).
2. Para os casos mais graves (até `AGENTE_MAX_LICOES`, padrão 6), um **professor** lê o trecho e as regras
   da Sexta e escreve uma **lição** curta ("Quando perguntarem o placar de um jogo, use buscar_web e diga a
   fonte; nunca chute") e a **resposta que ela deveria ter dado**.
   - Professor padrão: o mesmo `qwen3:8b`, mas **pensando** (modo raciocínio), que é mais cuidadoso.
   - Para um professor mais forte, só de madrugada: `ollama pull qwen3:14b` e `AGENTE_PROFESSOR=qwen3:14b`
     no `.env` (cabe nos 12 GB da 4070 Ti; ele sai da placa de vídeo quando termina).
3. Lição repetida não duplica: reforça a que já existe.
4. **Prova**: 6 perguntas fixas (hora, tempo agora, bitcoin, capital da Austrália, último jogo do Flamengo,
   17×23). 6 pontos pelo conteúdo (ex.: a temperatura bate com o painel, usou a busca para o jogo) e 4 pela
   forma (português, curta, sem markdown, rápida). A nota mostra se ela está melhorando.
   As perguntas da prova não entram no histórico nem na memória.

## Como a IA usa as lições

- Lição nova nasce **esperando aprovação** (`AGENTE_APROVAR=1`). No relatório da manhã vem a lista; responda
  no WhatsApp **lições ok** (todas valem) ou **lições tira 2** (descarta a 2 e aprova o resto).
  Também dá para aprovar, descartar ou apagar em **Ajustes › AGENTE** no iPad.
- Aprovada, ela entra no prompt **só quando a pergunta for parecida** (no máximo 3 por pergunta), igual à memória.
- As lições aprovadas, com a pergunta e a resposta melhor, viram exemplos em `data\treino\exemplos.jsonl`
  (formato de chat). Quando juntar algumas centenas, dá para fazer um ajuste fino (LoRA) do modelo local;
  isso ainda não é automático.

Diferença para a memória: a memória guarda **fatos sobre vocês** ("a Rafaela não come carne vermelha"); as
lições guardam **jeitos de responder**.

## Relatório da manhã

Às 9h (`AGENTE_HORA_RELATORIO`; `-1` desliga), no WhatsApp do Wender:

```
🛰️ Relatório da Sexta-feira (últimas 24 h)
• Servidor: no ar 99,8% (1 queda, a maior de 3 min)
• IA local: no ar 100,0%
• Conversas: 34, média 6,2 s, 2 lenta(s), 3 com problema
• Erros no registro: 5 (mais comum: sexta WARNING Ferramenta agenda falhou: ...)
• Prova: nota 8,3/10 (antes 7,5); errou: busca
• Aula: 3 caso(s) estudado(s), 2 lição(ões) nova(s)

📚 Lições para aprovar:
1. Quando perguntarem o placar de um jogo, use buscar_web antes e diga a fonte; nunca chute.
2. ...

Responda *lições ok* para valerem, ou *lições tira 2* (os números errados).
```

## Comandos à mão

```powershell
cd "C:\Users\wende\OneDrive\Documentos\sexta feira"
$env:PYTHONPATH = "server"
.\.venv\Scripts\python.exe -m sexta.agente aula       # dá a aula agora (usa a GPU por alguns minutos)
.\.venv\Scripts\python.exe -m sexta.agente prova      # só a prova
.\.venv\Scripts\python.exe -m sexta.agente relatorio  # mostra o relatório na tela
```

## Arquivos

| Arquivo | O quê |
| --- | --- |
| `server/sexta/agente.py` | o agente (vigia, aula, prova, relatório) |
| `server/sexta/licoes.py` | as lições (`data\licoes.db`) e como entram na conversa |
| `data\agente.json` | estado do agente (o iPad e a Saúde leem daqui) |
| `data\treino\exemplos.jsonl` | exemplos para ajuste fino no futuro |

O agente nunca paga, compra, apaga nem manda mensagem para outras pessoas: só avisa o dono.
