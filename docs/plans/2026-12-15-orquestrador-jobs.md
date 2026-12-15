# Orquestrador de jobs multi-cluster — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** monitor all jobs on the 5 clusters from the PC. Health is checked every 20 min with no LLM. Claude runs headless at the rounds (8/13/18h), when a job ends, when health goes bad, and for the report at 10h. It chains plan stages, debugs, keeps the cofre updated, and notifies the user in the Claude app.

**Architecture:** two layers on the hub (this PC, which stays on).
- (1) `monitor.py`, run by a systemd timer: SSH → queue → health check run on the cluster → events in `eventos.jsonl` → it triggers `orq-evento.service` and pings the dead-man.
- (2) `claude -p` with mode prompts (`ronda`/`evento`/`relatorio`) and limited tools. It acts only through the `orq` CLI (deterministic submit/cancel/move with a gate) and the pipeline skills.
- State lives in the cofre: `jobs.json` is the registry; plans are per-material JSON files.

**Tech Stack:** Python 3 stdlib (hub and clusters), bash, OpenSSH (BatchMode + ControlMaster), systemd user timers, Claude Code CLI headless (`CLAUDE_CODE_OAUTH_TOKEN`), healthchecks.io.

**Spec:** `~/skills/docs/specs/2026-12-15-orquestrador-jobs-design.md`

## Global Constraints
- Code in `~/skills/global/orquestrador/`; tests in `~/skills/global/orquestrador/tests/`; run `python3 -m unittest discover -s ~/skills/global/orquestrador/tests`.
- Stdlib only. `remote_check.py` and `gate.py` run on the clusters: compatible with **Python 3.6** (no walrus, no `dataclasses`, no `match`, no `str.removeprefix`).
- Clusters (fixed): `harpia`→ssh `harpia`, slurm · `access`→`access2.grid.unesp.br`, slurm · `picasso`→`picasso`, slurm · `coaraci`→`coaraci`, slurm · `bohr`→`bohr`, **pbs** (via `gate-unicamp`).
- SSH always `-o BatchMode=yes -o ConnectTimeout=15`, a total timeout of 60 s per command, and ControlMaster `~/.ssh/sockets/%r@%h:%p` with `ControlPersist 10m` passed as `-o` options inside `clusters.run` (never in `~/.ssh/config`: the user uses VS Code Remote-SSH). Key `~/.ssh/id_ed25519` (no passphrase; works without an agent, checked 2026-12-15), so systemd needs no SSH agent.
- Headless Claude has **no** raw `ssh`/`rsync`: every cluster access goes through `orq` (`ler`, `put`, `sh`, `submit`, `cancel`, `mover`), so the gate and the cancel guard cannot be bypassed.
- Validation is **by text** (the stage's `criterio_ok`), never by `COMPLETED`.
- Cancel only a jobid that is in `jobs.json`, with `vigiar` ≠ null, on the cluster it is registered for. Never by name or pattern, never `scancel -u`.
- Every autonomous submission goes through `orq submit` (gate + register). Hard rules enforced by `gate.py`:
  - SLURM `--mail-user=robeerto.aguiar.ramos@gmail.com` + `--mail-type=ALL`; PBS `#PBS -M robeerto.aguiar.ramos@gmail.com` **and** `#PBS -m abe`.
  - `run_watched` present.
  - coaraci: `--partition=par48-x` (or `gpu-x`), `-N 1`/`--nodes=1`, `--exclusive`, `--mem=0`, 48 cores. Exception `gpu-x`: no `--exclusive`, `--gres=gpu:1 --cpus-per-task=16 --mem=32G`.
  - TURBOMOLE: `$scfiterlimit 1500` in `control` and `jobex -c 800` (when the script calls jobex).
  - Folder `work_<codigo>/<material>/<tipo>_<base>_<funcional>` (VASP `paw_<func>_<2x|1.125x>ENMAX_<tipo>`).
- Mode schedule (BRT, America/Sao_Paulo): monitor `*:00/20`; round `08,13,18:00`; report `10:00`; everything with `Persistent=true`.
- Notification: push to the Claude app (channel 1); e-mail through the access `mail` command (backup). The text is short (≤ 300 chars) and points to the file in the cofre.
- Hub runtime state: `~/.local/state/orquestrador/` (`eventos.jsonl`, `ultimo_tick.json`, `lock.monitor`, `lock.claude`). Durable state lives only in the cofre.
- Cofre size caps stay (`tools/budget.sh` green before every commit).

## Review Focus
1. **Unreachable cluster** (SSH timeout, password, VPN): never turn its jobs into "ended". Emit `inacessivel` (once per 6 h per cluster) and keep the last known state. → test in Task 6.
2. **Job left the queue and `sacct`/`qstat -x` no longer knows it** (purged history): state `desconhecido`, event for the round to validate by text. Never assume success. → tests in Tasks 1 and 6.
3. **`COMPLETED` with an unconverged output** (TM `ended abnormally`, VASP without `reached required accuracy`, CP2K `SCF run NOT converged`): `fim` event with `criterio_ok=false`, never chain. → test in Task 3 (`criterio_ok`).
4. **Concurrency:** the monitor triggers an event while a round is running, or two ticks overlap. two locks: `lock.monitor` (ticks never overlap) and `lock.claude` (an event waits for the round); the monitor never waits for Claude; events are consumed by id (no double processing). → test in Task 6.
5. **Cancel outside the registry** (jobid from another project, from another cluster, `vigiar=null`): `orq cancel` refuses with exit 2 and does not call `scancel`/`qdel`. → test in Task 5.

---

### Task 0 (user + verification): hub prerequisites

**Files:** none (environment). Each item is done by the user; the AI verifies it.

- [ ] **Step 1 (user):** `ssh-copy-id harpia` and `ssh-copy-id bohr` (both offer the key and refuse it; `bohr` jumps through `gate-unicamp`).
- [ ] **Step 2 (user):** install the CLI: `curl -fsSL https://claude.ai/install.sh | bash`. Then `claude setup-token` and save the token in `~/.config/orquestrador/env` (mode 600) as `CLAUDE_CODE_OAUTH_TOKEN=...`.
- [ ] **Step 3 (user):** create a check on healthchecks.io: period 20 min, grace 40 min, e-mail alert. Put `HC_PING_URL=https://hc-ping.com/<uuid>` in the same `env`.
- [ ] **Step 4 (user):** turn off suspend: `sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target`.
- [ ] **Step 5 (AI):** verify:
  ```bash
  for h in harpia access2.grid.unesp.br picasso coaraci bohr; do env -u SSH_AUTH_SOCK timeout 60 ssh -o BatchMode=yes $h 'echo OK $(hostname); command -v python3; python3 --version'; done
  command -v claude && stat -c %a ~/.config/orquestrador/env   # expect 600
  systemctl status sleep.target | grep -c masked                # expect ≥1
  ```
  Expected: 5× `OK` with no agent, plus the python3 path of each one (goes into `CLUSTERS[c]["py"]`; ≥ 3.6); `600`; `masked`. Known on 2026-12-15: access `/opt/gridunesp/dist/miniconda/24.4.0/libmamba/bin/python3` 3.12, picasso `/usr/bin/python3` 3.13, coaraci `/opt/spack/.../miniconda3-24.7.1/bin/python3` 3.12; bohr is expected at `~/miniforge3/bin/python3` (non-interactive ssh does not read `.bashrc`).

### Task 1: `clusters.py` — SSH and queue reading

**Files:**
- Create: `~/skills/global/orquestrador/clusters.py`
- Create: `~/skills/global/orquestrador/tests/test_clusters.py`
- Create: `~/skills/global/orquestrador/tests/fixtures/{squeue.txt,sacct.txt,qstat_f.txt,qstat_x.txt}`. Real samples: collect them in Step 1 with `ssh coaraci 'squeue -u roarj -h -o "%i|%T"'`, `ssh coaraci 'sacct -u roarj -n -P -X -S now-7days -o JobID,State,ExitCode'`, and on bohr `qstat -f` / `qstat -x -f <id>`.

**Interfaces:**
- Produces:
  - `CLUSTERS: dict[str, dict]` with keys `ssh`, `sched` (`"slurm"|"pbs"`), `user`, `py` (absolute path of python3 on the cluster; every remote call to `remote_check.py`/`gate.py` uses it).
  - `run(cluster: str, cmd: str, timeout: int = 60, runner=subprocess.run) -> tuple[int, str]`. Returns (rc, stdout+stderr). rc 255 or a timeout → raises `Inacessivel(cluster)`.
  - `estados(cluster: str, jobids: list[str], runner=...) -> dict[str, str]`. Values ∈ `fila|rodando|fim|falha|cancelado|desconhecido`. Order: active queue (`squeue`/`qstat`), then history (`sacct`/`qstat -x`); not found → `desconhecido`.
  - `parse_squeue(txt) -> dict`, `parse_sacct(txt) -> dict`, `parse_qstat(txt) -> dict` (pure, testable).

- [ ] **Step 1: Write the failing tests** (collect the fixtures first):
  ```python
  def test_slurm_mapeia_estados():
      assert parse_squeue("123|RUNNING\n124|PENDING\n") == {"123": "rodando", "124": "fila"}
      assert parse_sacct("125|COMPLETED|0:0\n126|FAILED|1:0\n127|CANCELLED by 1|0:15\n128|TIMEOUT|0:0\n") == \
          {"125": "fim", "126": "falha", "127": "cancelado", "128": "falha"}
  def test_pbs_qstat_f():  # fixture qstat_f.txt: job_state = R / Q / F with Exit_status
      d = parse_qstat(open(FIX + "qstat_f.txt").read())
      assert set(d.values()) <= {"rodando", "fila", "fim", "falha"}
  def test_job_sumido_vira_desconhecido():
      fake = runner_fake({"squeue": "", "sacct": ""})
      assert estados("coaraci", ["999"], runner=fake) == {"999": "desconhecido"}
  def test_ssh_255_levanta_inacessivel():
      with self.assertRaises(Inacessivel): run("harpia", "true", runner=runner_fake(rc=255))
  ```
- [ ] **Step 2:** run `python3 -m unittest tests.test_clusters -v` → FAIL (`ImportError`).
- [ ] **Step 3:** implement. SLURM: `squeue -h -j <ids> -o "%i|%T"` and `sacct -n -P -X -j <ids> -o JobID,State,ExitCode`. PBS: `qstat -f <ids>` and `qstat -x -f <ids>`. Array jobs: normalize `123_4` → key `123_4` (do not merge). `ssh` with the Global Constraints options.
- [ ] **Step 4:** tests → PASS. Smoke test: `python3 -c "import clusters; print(clusters.estados('coaraci', []))"` → `{}` with no error.
- [ ] **Step 5:** `git -C ~/skills add global/orquestrador && git -C ~/skills commit -m "orquestrador: clusters.py (ssh + fila slurm/pbs)"`

### Task 2: `registro.py` — `jobs.json`, plans, and the `running_jobs` view

**Files:**
- Create: `~/skills/global/orquestrador/registro.py`, `tests/test_registro.py`
- Create: `~/skills/global/orquestrador/esquema.md` (schemas below, ≤ 2 KB, read by the prompts)

**Interfaces:**
- Produces:
  - Job (dict): `{"jobid","cluster","projeto","codigo","etapa","dir","saida","vigiar": "metodo_novo"|"material_novo"|null,"estado","submetido": ISO,"atualizado": ISO}`.
  - Plan `~/cofre/02_Memory/<codigo>/_plano/<material>.json`: `{"projeto","codigo","cluster","vigiar","etapa_atual","etapas":[{"id","descricao","dir","criterio_ok":[{"arquivo","contem"|"nao_contem"}],"proxima": id|null,"decisao_usuario": bool,"o_que_levanta": str}]}`. `decisao_usuario=true` marks a stage the user decides (e.g. "escolha da malha" in the VASP rite) and stops the chain.
  - `carregar_jobs(path=JOBS) -> list[dict]`; `salvar_jobs(jobs, path=JOBS)` (atomic: tmp + `os.replace`); `validar_job(d) -> list[str]` (errors).
  - `carregar_plano(codigo, material) -> dict`; `validar_plano(d) -> list[str]` (unique ids; `proxima` points to an existing id or null; `etapa_atual` exists).
  - `render_running(jobs) -> str`: the markdown table "Rodando / na fila", identical in columns to the current `running_jobs.md`. `atualizar_running_md(path)` replaces only the section between `## Rodando / na fila` and the next `## `.

- [ ] **Step 1: tests:**
  ```python
  def test_salvar_e_carregar_ida_e_volta(tmp): salvar_jobs([J], p); assert carregar_jobs(p) == [J]
  def test_validar_rejeita_vigiar_invalido(): assert validar_job({**J, "vigiar": "sim"})
  def test_plano_proxima_inexistente(): assert "proxima" in " ".join(validar_plano(P_quebrado))
  def test_render_preserva_outras_secoes(tmp):
      atualizar_running_md(md_com_maquinas)          # the "## Máquinas" section stays byte for byte
      assert "## Máquinas" in open(md).read() and J["jobid"] in open(md).read()
  ```
- [ ] **Step 2:** FAIL → **Step 3:** implement and write `esquema.md` → **Step 4:** PASS. `wc -c ~/cofre/00_State/running_jobs.md` with the real file after `render` → ≤ 4096.
- [ ] **Step 5:** commit `orquestrador: registro jobs.json + planos + vista running_jobs`.

### Task 3: `remote_check.py` — health and `criterio_ok` (runs on the cluster)

**Files:**
- Create: `~/skills/global/orquestrador/remote_check.py`, `tests/test_remote_check.py`
- Create: `tests/fixtures/saude/{vasp_ok,vasp_sloshing,tm_abnormal,tm_ok,cp2k_notconv,crystal_toomany,parado}/`. Small trimmed outputs. Sloshing: use the OSZICAR from the `scf_monitor.py` calibration (see `vasp-pipeline/references/gotchas.md`, 2026-11-12).

**Interfaces:**
- Consumes: `~/skills/global/scf_monitor.py` (`cycles`, `first_trigger`) by import when present.
- Produces:
  - CLI `python3 remote_check.py saude --codigo <vasp|turbomole|cp2k|crystal> --dir <d> [--saida <f>] [--idle 2700]`. Prints JSON `{"nivel": "ok"|"suspeito"|"ruim", "motivos": [str], "metricas": {...}}`.
  - CLI `python3 remote_check.py criterio --dir <d> --json '<criterio_ok list>'`. Prints `{"ok": bool, "faltando": [str]}`.
- `ruim` (unambiguous, the round may cancel):
  - VASP: `scf_monitor.first_trigger` fires on the current cycle, or a fatal string in the output (`ZBRENT: fatal`, `EDDDAV`, `VERY BAD NEWS`, `BRMIX: very serious`).
  - TM: `ended abnormally` / `ERROR` in `job.last`/output.
  - CP2K: `ABORT`.
  - CRYSTAL: `ERROR` (except benign warnings listed in the skill's gotchas) or `TOO MANY CYCLES`.
  - Any code: nothing written in the dir for longer than `--idle` while the job is running.
  - coaraci (except `gpu-x`), job running for more than 10 min: `ssh <nó> top -b -n2 -u roarj` with total %CPU < 3600 (75 % of 4800) → `ruim` with reason `COARACI_SUBUSO` (hard rule from the global CLAUDE.md: requested and idle cores = failure). Optional parameter `--nos <lista>` comes from `squeue -o %N`.
- `suspeito`: energy rising monotonically for 5 consecutive ionic steps; CP2K `SCF run NOT converged` in an intermediate step.

- [ ] **Step 1: tests** (one per fixture, plus):
  ```python
  def test_vasp_sloshing_ruim(): assert saude("vasp", FIX+"vasp_sloshing")["nivel"] == "ruim"
  def test_tm_abnormal_ruim():   assert saude("turbomole", FIX+"tm_abnormal")["nivel"] == "ruim"
  def test_parado_ruim():        assert saude("vasp", FIX+"parado", idle=1, agora=mtime+10)["nivel"] == "ruim"
  def test_ok_ok():              assert saude("vasp", FIX+"vasp_ok")["nivel"] == "ok"
  def test_criterio_completed_sem_conv():   # Review Focus 3
      r = criterio(FIX+"tm_abnormal", [{"arquivo": "job.last", "nao_contem": "ended abnormally"}])
      assert r["ok"] is False
  ```
- [ ] **Step 2:** FAIL → **Step 3:** implement (pure functions `saude(codigo, dir, saida=None, idle=2700, agora=None)` and `criterio(dir, lista)`, plus the CLI) → **Step 4:** PASS, also under Python 3.6 when available (`ssh coaraci 'python3 --version'`; run the tests there after a `git pull`).
- [ ] **Step 5:** commit.

### Task 4: `gate.py` — pre-submission check (runs on the cluster)

**Files:**
- Create: `~/skills/global/orquestrador/gate.py`, `tests/test_gate.py`, `tests/fixtures/gate/*.sh` (good and bad scripts for each rule)

**Interfaces:**
- Produces: CLI `python3 gate.py --cluster <c> --script <job.sh> [--dir <d>]`. Exit 0 = passed; exit 1 prints one failure per line (`REGRA: detalhe`). Pure function `checar(cluster, texto_script, dir, arquivos: dict[str,str]) -> list[str]`. `arquivos` holds `control` when present in the dir.
- Rules = the Global Constraints list, verbatim.

- [ ] **Step 1: tests:** one per rule, e.g.:
  ```python
  def test_slurm_mail_end_fail_reprova(): assert any("MAIL" in f for f in checar("harpia", S.replace("ALL","END,FAIL"), D, {}))
  def test_pbs_sem_M_reprova():           assert any("MAIL" in f for f in checar("bohr", PBS_sem_M, D, {}))
  def test_coaraci_16_cpus_reprova():     assert any("COARACI" in f for f in checar("coaraci", S16, D, {}))
  def test_coaraci_gpux_sem_exclusive_ok(): assert checar("coaraci", GPUX, D, {}) == []
  def test_sem_run_watched_reprova():     assert any("WATCHDOG" in f for f in checar("access", S_sem_rw, D, {}))
  def test_tm_scfiterlimit():             assert any("TURBOMOLE" in f for f in checar("access", S_tm, D, {"control": "$scfiterlimit 100"}))
  def test_pasta_fora_do_padrao():        assert any("PASTA" in f for f in checar("access", S, "~/scratch/teste", {}))
  def test_script_completo_passa():       assert checar("coaraci", S_ok, "~/work_vasp/nacoo2/paw_pbe_2xENMAX_stress", {}) == []
  ```
- [ ] **Step 2:** FAIL → **Step 3:** implement → **Step 4:** PASS → **Step 5:** commit.

### Task 5: `orq` CLI — submit, cancel, mover, novo, eventos, status, doctor

**Files:**
- Create: `~/skills/global/orquestrador/orq.py` (+ link `~/.local/bin/orq` → `orq.py`, made in Task 9), `tests/test_orq.py`

**Interfaces:**
- Consumes: `clusters.run/estados`, `registro.*`, `gate.py` and `remote_check.py` (remote, through `run`).
- Produces (each subcommand returns exit 0 = ok, 2 = refused by a rule, 1 = error):
  - `orq submit <cluster> <dir> <script> --projeto P --codigo C --etapa E [--vigiar metodo_novo|material_novo] [--depende JOBID]`:
    - runs `git -C ~/skills pull -q` on the cluster;
    - runs remote `gate.py` (fails → exit 2 with the failures);
    - runs `sbatch`/`qsub` in `dir` and parses the jobid (`Submitted batch job N` / `N.host`);
    - adds the job to `jobs.json` and updates the plan's `etapa_atual`;
    - post-submit check (hard rule): SLURM `scontrol show job <id>` with `NumCPUs`/`MailType=…ALL` consistent with the script (coaraci: NumCPUs=48); PBS `qstat -f <id> | grep Mail_` with `abe` and the e-mail. Mismatch → `scancel`/`qdel` of that jobid right away, exit 2;
    - prints the jobid.
  - `orq ler <cluster> <caminho> [--tail N|--grep PAD]`, `orq put <cluster> <arquivo_local> <destino>` (only under `~/work_*`), `orq sh <cluster> "<cmd>"`: limited access for headless Claude. `sh` refuses (exit 2) any command containing `scancel`, `qdel`, `sbatch`, `qsub`, `rm -r`, `mv ` on directories with a running job; it logs to `acoes.log`.
  - `orq cancel <cluster> <jobid> --motivo "<texto>"`:
    - refuses (exit 2) when the jobid is not in `jobs.json`, has a different cluster, or `vigiar` is null;
    - otherwise runs `scancel`/`qdel`, marks it `cancelado`, and appends the reason to `~/.local/state/orquestrador/acoes.log`.
  - `orq mover <projeto> <de> <para> [--dir work_<codigo>/<material>]`:
    - refuses with a job `fila|rodando` for the project at `de`;
    - `rsync -a --partial` `de:~/<dir>/` → `~/.cache/orquestrador/relay/<dir>/` → `para:~/<dir>/`;
    - compares `find . -type f | wc -l` and the total size on both sides;
    - updates `cluster` in the plan.
  - `orq novo <codigo> <material> <cluster> --vigiar ...`: creates a plan skeleton that passes `validar_plano` (stages copied from the skill's rite when `codigo=vasp|crystal`: stress-k → escolha-malha(`decisao_usuario`) → etot → dos).
  - `orq eventos [--pendentes] [--consumir ID...]`: lists or consumes events by `id` (see Task 6).
  - `orq status [--render]`: table by cluster and project; `--render` calls `atualizar_running_md`.
  - `orq doctor`: SSH to the 5 clusters without an agent, `py` from each cluster responding, `claude` in PATH, `env` with mode 600, timers active, age of the last tick < 40 min, last **successful** round < 12 h (from `logs/`), Remote Control session alive (only when path B of Task 7 is in use).

- [ ] **Step 1: tests** (fake `runner`, `tmp` registry):
  ```python
  def test_cancel_fora_do_registro_recusa():          # Review Focus 5
      assert main(["cancel","coaraci","999","--motivo","x"], runner=R) == 2 and "scancel" not in R.chamadas_str()
  def test_cancel_outro_cluster_recusa(): ...         # job in jobs.json under bohr, asked on coaraci → 2
  def test_cancel_vigiar_null_recusa(): ...
  def test_submit_gate_reprova_nao_submete():
      R = runner_fake({"gate.py": (1, "MAIL: END,FAIL")}); assert main(["submit",...], runner=R) == 2
      assert "sbatch" not in R.chamadas_str() and carregar_jobs(p) == []
  def test_submit_registra_jobid():  # sbatch → "Submitted batch job 4242"
      assert main([...], runner=R) == 0 and carregar_jobs(p)[0]["jobid"] == "4242"
  def test_mover_com_job_rodando_recusa(): ...
  def test_sh_recusa_scancel():  assert main(["sh","coaraci","scancel 123"], runner=R) == 2 and not R.chamadas
  def test_submit_pos_check_numcpus(): ...   # scontrol NumCPUs=16 on coaraci → qdel/scancel of the jobid, exit 2
  def test_novo_gera_plano_valido(): assert validar_plano(carregar_plano("vasp","x")) == []
  ```
- [ ] **Step 2:** FAIL → **Step 3:** implement with `argparse`; inject `runner` for the tests → **Step 4:** PASS.
- [ ] **Step 5:** commit.

### Task 6: `monitor.py` — 20-min tick (no LLM)

**Files:**
- Create: `~/skills/global/orquestrador/monitor.py`, `tests/test_monitor.py`

**Interfaces:**
- Consumes: `clusters.estados`, `registro.carregar_jobs/salvar_jobs`, remote `remote_check.py saude` for jobs with `vigiar` and `estado=rodando`.
- Produces:
  - `tick(agora, runner, disparar) -> list[dict]`. Event: `{"id": "<cluster>:<jobid>:<tipo>:<estado>", "ts", "tipo": "fim"|"falha"|"saude"|"desconhecido"|"inacessivel", "cluster", "jobid", "projeto", "detalhe"}`.
  - The id is deterministic, so the same event is never appended twice.
  - Appends to `eventos.jsonl` and writes `ultimo_tick.json` (`{"ts","clusters":{c: "ok"|"inacessivel"}}`).
  - When there are new events, calls `disparar()` = `systemctl --user start --no-block orq-evento.service`.
  - At the end, `curl -fsS -m 10 $HC_PING_URL` (also when a cluster is unreachable; only a monitor crash leaves the dead-man without a ping).
  - `saude.nivel == "suspeito"` produces an event only when it repeats in 2 consecutive ticks; `ruim` produces one immediately.
  - Takes `flock` on `lock.monitor` (non-blocking; never `lock.claude`): busy → skip the tick (exit 0). The monitor never waits for Claude, so health stays watched during long rounds.

- [ ] **Step 1: tests:**
  ```python
  def test_inacessivel_nao_vira_fim():       # Review Focus 1
      ev = tick(T, runner_inacessivel("harpia"), d); assert {e["tipo"] for e in ev} == {"inacessivel"}
      assert carregar_jobs(p)[0]["estado"] == "rodando"
  def test_inacessivel_1x_por_6h(): tick(T); assert tick(T+3600) == []    # no new event
  def test_sumido_vira_desconhecido(): ...   # Review Focus 2
  def test_fim_dispara_uma_vez(): tick(T); tick(T+1200); assert linhas(eventos) == 1 and disparos == 1
  def test_ruim_imediato_suspeito_2x(): ...
  def test_lock_ocupado_pula():               # Review Focus 4
      with flock_tomado("lock.monitor"): assert tick(T, R, d) == [] and R.chamadas == []
  def test_ronda_rodando_nao_bloqueia_monitor():
      with flock_tomado("lock.claude"): tick(T, R, d); assert R.chamadas != []
  ```
- [ ] **Step 2:** FAIL → **Step 3:** implement (`main()` reads `~/.config/orquestrador/env`) → **Step 4:** PASS.
- [ ] **Step 5:** commit.

### Task 7: notification — spike for push in `claude -p`, plus e-mail backup

**Files:**
- Create: `~/skills/global/orquestrador/notificar.py`, `tests/test_notificar.py`
- Modify: `esquema.md` (record which push path won)

**Interfaces:**
- Produces:
  - `notificar(texto: str, urgente: bool, runner=...) -> str`. Returns `"push"|"email"|"falhou"`.
  - E-mail: `ssh access2.grid.unesp.br 'mail -s "[orq] <1ª linha>" robeerto.aguiar.ramos@gmail.com'` with the text on stdin.
  - Text over 300 chars → cut at 300 + `… ver <arquivo>`.

- [ ] **Step 1 (spike, decides the push path):**
  ```bash
  claude -p "Use the PushNotification tool to send 'teste orq' and say whether it worked" --allowedTools PushNotification
  ```
  - Arrived on the phone → **path A**: the round prompts call `PushNotification` directly, and `notificar.py` covers only the e-mail.
  - Did not arrive → **path B**:
    - keep `claude remote-control` resident in `orq-rc.service`, logged in through claude.ai;
    - the headless run writes the alert to `~/cofre/00_State/decisoes.md` and to `~/.local/state/orquestrador/push.queue`;
    - the resident session (prompt: "every 10 min, read `push.queue` and send PushNotification for each line, then empty it", via `/loop 10m`) sends the push.
  - Record the result and the date in `esquema.md`. Path B: `orq-rc.service` with `Restart=always` (Remote Control does not come back by itself after a reboot), and the `/loop` is recreated every 25 days (it expires after 30).
- [ ] **Step 2: tests** (e-mail with a fake runner):
  ```python
  def test_email_corta_300(): notificar("x"*500, False, runner=R); assert len(R.stdin) <= 340
  def test_email_falha_retorna_falhou(): assert notificar("x", True, runner=runner_inacessivel("access")) == "falhou"
  ```
- [ ] **Step 3:** implement → **Step 4:** PASS + one real e-mail received (`notificar("teste orq", False)`).
- [ ] **Step 5:** commit.

### Task 8: headless modes — `run_claude.sh` + prompts `ronda`/`evento`/`relatorio`

**Files:**
- Create: `~/skills/global/orquestrador/run_claude.sh`
- Create: `~/skills/global/orquestrador/prompts/{comum,ronda,evento,relatorio}.md`

**Interfaces:**
- Consumes: `orq` (Task 5), `notificar` (Task 7), the skills `vasp-pipeline`, `turbomole-pipeline`, `cp2k-pipeline`, `crystal-pipeline` and `cofre-sync`.
- Produces: `run_claude.sh <ronda|evento|relatorio>`:
  1. `flock ~/.local/state/orquestrador/lock.claude` (blocking, 30 min max: an event waits for the round);
  2. `source ~/.config/orquestrador/env`;
  3. `git -C ~/cofre pull --rebase -q && git -C ~/skills pull --rebase -q`; conflict → `notificar("conflito git", urgente)` and exit 1;
  4. `claude -p "$(cat prompts/comum.md prompts/$modo.md)" --model sonnet --output-format json --allowedTools "Bash(orq *)" "Bash(python3 ~/skills/*)" "Bash(python3 ~/cofre/tools/*)" "Bash(bash ~/cofre/tools/budget.sh)" "Bash(git -C ~/cofre *)" "Bash(git -C ~/skills *)" Read Edit Write Grep Glob Skill PushNotification`;
  5. log in `~/.local/state/orquestrador/logs/<ts>-<modo>.json` (keep 30 days);
  6. non-zero exit, `"is_error": true`, or an auth/rate-limit error → `notificar("orq <modo> falhou: <1ª linha do erro>", urgente=True)` (expired token and subscription limit otherwise fail silently).
- Required content of the prompts (decisions; the wording is up to the implementer):
  - **comum.md:**
    - the 5 user rules (copy the spec's "Regras do usuário" section);
    - precedence (`~/.claude/CLAUDE.md`, `~/cofre/CLAUDE.md`);
    - submit and cancel **only** through `orq`;
    - validate by text with `remote_check.py criterio`;
    - debugging follows the code's skill; a new lesson goes to the skill's `references/gotchas.md` with the date;
    - "adjustment to the plan" = changing a stage, functional, basis/cutoff, k-mesh, material, or expected cost by more than 50 % → do not submit; write it in `~/cofre/00_State/decisoes.md` (`- [ ] (user) <projeto>: <proposta> — <data>`) and notify as urgent;
    - a fix that keeps the plan (SCF mixing, `$scfiterlimit` already at the limit → damping, restart from the last geometry, walltime) → fix, resubmit, record it in the material's `_log/`, and report it in the next report;
    - at the end: `orq status --render`, the material's state note, `cofre.py check`, `budget.sh`, commit with a message `orq <modo> <data>`, push;
    - never ask a question (headless): anything that needs the user goes to `decisoes.md`.
  - **evento.md:** process `orq eventos --pendentes`:
    - `fim`: run `criterio`. If ok and the next stage does not have `decisao_usuario` → prepare inputs by the skill and `orq submit`. If ok and it has `decisao_usuario` → record it in `decisoes.md` and notify. Not ok → debug.
    - `saude ruim` with `vigiar`: `orq cancel`, debug, resubmit when the plan is kept.
    - `inacessivel`: notify only when it persists for more than 6 h.
    - `desconhecido`: validate by text.
    - Then `orq eventos --consumir <ids>`.
  - **ronda.md:**
    - `orq doctor`;
    - `orq status` against `squeue`/`qstat` on every cluster (jobs outside the registry with the user's username → list them in the round summary, never cancel);
    - pending events → the same flow as `evento.md`;
    - pending items `(ia)` of projects whose job ended.
    - a registered job that became `cancelado` without an entry in `acoes.log` → list it in the summary (cancelled by hand or by the scheduler).
  - **relatorio.md:**
    - write `~/cofre/04_Archive/relatorios/AAAA-MM-DD.md` with, per cluster → per project, ≤ 4 lines: convergence of the jobs that ended in 24 h, results (numbers with units), next stage, and what it will measure (`o_que_levanta` from the plan);
    - add the open `decisoes.md` items at the top;
    - send a push of ≤ 300 chars: "N jobs fechados, M em curso, K decisões suas → relatorios/AAAA-MM-DD.md".

- [ ] **Step 1:** write the 4 prompts and `run_claude.sh`.
- [ ] **Step 2:** dry run with the registry empty: `ORQ_DRY=1 run_claude.sh ronda`. `ORQ_DRY=1` makes `orq submit/cancel` print instead of running. Expected: JSON log with `"is_error": false`, a commit `orq ronda` in the cofre, `budget.sh` green.
- [ ] **Step 3:** event test: inject a fake `fim` event (an ended project whose `criterio_ok` passes) and run `ORQ_DRY=1 run_claude.sh evento`. Expected: the log shows `orq submit` (dry) of the plan's next stage and the event consumed.
- [ ] **Step 4:** commit.

### Task 9: installation — systemd timers, `orq` in PATH, dead-man

**Files:**
- Create: `~/skills/global/orquestrador/systemd/{orq-monitor.service,orq-monitor.timer,orq-ronda.service,orq-ronda.timer,orq-relatorio.service,orq-relatorio.timer,orq-evento.service}`
- Create: `~/skills/global/orquestrador/instalar.sh` (idempotent)

**Interfaces:**
- Timers:
  - `OnCalendar=*:00/20`
  - `OnCalendar=*-*-* 08,13,18:00:00`
  - `OnCalendar=*-*-* 10:00:00`
- All timers: `Persistent=true`, `Timezone` = system (America/Sao_Paulo).
- Services: `Type=oneshot`, `EnvironmentFile=%h/.config/orquestrador/env`, `TimeoutStartSec=45min` (monitor: `5min`).
- `orq-evento.service` has no timer: it is started by the monitor.
- `instalar.sh`:
  - links the units in `~/.config/systemd/user/`;
  - `ln -sfn ~/skills/global/orquestrador/orq.py ~/.local/bin/orq`;
  - `systemctl --user daemon-reload && systemctl --user enable --now orq-*.timer`;
  - `loginctl enable-linger $USER`;
  - creates `~/.ssh/sockets` (700). Does **not** touch `~/.ssh/config`.

- [ ] **Step 1:** write the units and `instalar.sh`.
- [ ] **Step 2:** `bash instalar.sh && systemctl --user list-timers 'orq-*'` → 3 timers with NEXT filled in.
- [ ] **Step 3:** `systemctl --user start orq-monitor.service && journalctl --user -u orq-monitor -n 20` → no traceback; `ultimo_tick.json` updated; the healthchecks.io check turns "up".
- [ ] **Step 4:** `orq doctor` → all green.
- [ ] **Step 5:** commit.

### Task 10: rules, registry bootstrap, and go-live

**Files:**
- Modify: `~/cofre/PROTOCOL.md` §4 ("Cluster = gargalo" bullet)
- Modify: `~/cofre/CLAUDE.md` (1 line; cap 1.5 KB)
- Modify: `~/skills/global/CLAUDE.md` ("Cluster: executar até o sbatch…" bullet)
- Modify: `~/skills/cofre-sync/SKILL.md` (render `running_jobs` with `orq status --render`)
- Modify: `~/skills/README.md` (section "Orquestrador (hub = PC)")
- Create: `~/cofre/00_State/jobs.json`, `~/cofre/00_State/decisoes.md`, `~/cofre/02_Memory/<codigo>/_plano/*.json` for the projects with active jobs

- [ ] **Step 1: amend the rules.**
  - New text in both places: "The session never polls; the hub orchestrator (`~/skills/global/orquestrador`) monitors. Submit/cancel only through `orq` (gate + registry). Rule 1: plan kept → chain; plan adjustment → `00_State/decisoes.md` + notification. Saúde ruim in a watched job → cancel, fix, resubmit, report afterwards."
  - Precedence and the hard rules stay as they are.
- [ ] **Step 2: bootstrap.** For each row of "Rodando / na fila" in the current `running_jobs.md` (≈ 20 jobs: harpia, bohr, picasso, coaraci):
  - create the job in `jobs.json` (`vigiar` per the project's state note; when unclear → `null`, listed for the user to decide);
  - write `_plano/<material>.json` with `criterio_ok` taken from the "Ao terminar" column (e.g. tizrnbfemnal: `SCF ENDED - CONVERGENCE`).
  - Then `orq status --render` and diff against the old table: no job lost.
- [ ] **Step 3: go-live.**
  - `systemctl --user start orq-ronda.service` (real, not dry).
  - Expected: the log shows `doctor` green, the state of every job checked, commit + push in the cofre, and a push/e-mail arriving.
- [ ] **Step 4:** `bash ~/cofre/tools/budget.sh` green; commit and push of `~/skills` and `~/cofre`.
- [ ] **Step 5 (user):** review `decisoes.md` and the `vigiar=null` list from the bootstrap.
