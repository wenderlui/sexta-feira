# Inicia o servidor da Sexta-feira no Windows.
# Uso: clique com o botão direito > "Executar com o PowerShell", ou agende no Agendador de Tarefas.
$ErrorActionPreference = "Stop"
$raiz = Split-Path -Parent $PSScriptRoot
Set-Location $raiz

if (-not (Test-Path ".venv")) {
    Write-Host "Criando ambiente Python (.venv)..."
    py -3 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install --upgrade pip
}

# Instala ou atualiza as dependências (rápido quando já estão instaladas).
$req = if (Test-Path "requirements-voz.txt") { "requirements-voz.txt" } else { "requirements.txt" }
.\.venv\Scripts\python.exe -m pip install -q -r $req

# Só escuta no próprio PC; o Tailscale publica em HTTPS para os seus aparelhos.
# O registro fica em logs\servidor.log (útil quando roda escondido pela Tarefa Agendada).
New-Item -ItemType Directory -Force -Path "logs" | Out-Null
# Registro que se apaga sozinho: passou de 20 MB, vira servidor-AAAA-MM-DD.log; os de mais de 30 dias saem.
$log = "logs\servidor.log"
if ((Test-Path $log) -and ((Get-Item $log).Length -gt 20MB)) {
  Move-Item $log ("logs\servidor-{0:yyyy-MM-dd-HHmm}.log" -f (Get-Date)) -Force -ErrorAction SilentlyContinue
}
Get-ChildItem "logs\servidor-*.log" -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -lt (Get-Date).AddDays(-30) } | Remove-Item -Force -ErrorAction SilentlyContinue
# O uvicorn escreve o registro no stderr; no PowerShell 5.1 com "Stop" isso abortaria o script,
# então o redirecionamento fica a cargo do cmd.
$ErrorActionPreference = "Continue"
# Sem isto, a biblioteca numérica (runtime Intel Fortran) derruba o processo quando o console
# escondido recebe aviso de fechamento (logoff): "forrtl: error (200) ... window-CLOSE event".
$env:FOR_DISABLE_CONSOLE_CTRL_HANDLER = "1"
# Agente vigia e professor (python -m sexta.agente): processo à parte, escondido, para avisar no WhatsApp mesmo
# se o servidor cair e para dar as aulas de madrugada. Se já estiver rodando, o novo sai sozinho.
$env:PYTHONPATH = Join-Path $raiz "server"
$pyw = if (Test-Path ".venv\Scripts\pythonw.exe") { ".venv\Scripts\pythonw.exe" } else { ".venv\Scripts\python.exe" }
Start-Process -FilePath $pyw -ArgumentList "-m", "sexta.agente" -WorkingDirectory $raiz -WindowStyle Hidden -ErrorAction SilentlyContinue
cmd /c ".venv\Scripts\python.exe -m uvicorn sexta.app:app --app-dir server --host 127.0.0.1 --port 8000 >> logs\servidor.log 2>&1"
