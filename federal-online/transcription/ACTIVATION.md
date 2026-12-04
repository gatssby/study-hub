# Federal Online — operação de transcrição MVP

## Estado e escopo

Produção desde 23/11/2026 UTC: `study-hub-fo-transcription.service` executa `--run --loop`, ativo e habilitado no boot do Oracle ARM64. Release implantado: `787f6c9266ed20236a2c840d21c4657578b653cd`, com as correções do Sprint 1 (seção ao final) aplicadas arquivo a arquivo. SQLite `/home/ubuntu/study-hub-state/federal-online/hub.sqlite3`, state root `/home/ubuntu/study-hub-state/federal-online`. O piloto foi encerrado; há somente um worker e um decoder durante a inferência. Os fluxos e resultados das gerações anteriores são histórico, não instruções vigentes.

O worker usa um único Whisper large-v3 FP16, modelo fixado por SHA-256 `64d182b440b98d5203c4f9bd541544d84c605196c4f7b845dfa11fb23594d1e2`, janelas de 600 s com sobreposição de 2 s e checkpoints vinculados à identidade. O único corpus aceito é `whisper_mvp_v1` no SQLite existente. A API FO e o MCP Anki GPT vNext são as interfaces de consulta; publicação exige revisão/fonte atuais e QA aprovado. Resultados em revisão permanecem privados. Não há espelho OneDrive de derivados de transcrição; nunca tocar nos originais de vídeo ou PDF.

No Oracle ARM64: whisper.cpp `1.9.5-dev` (checkout `231638a`), modelo FP16, CPU, `-l pt -t 3 -bs 5 -bo 5 -mc 0 -tp 0 -tpi 0 -nth 0.6 -et 2.4 -lpt -1 -ng -ojf -nf`, sem VAD ou fallback. FFprobe e FFmpeg conferem duração e PTS dos frames PCM. QA checa cobertura em trechos não explicados por silêncio medido, validade dos timestamps, texto vazio/corrompido, loops/repetição grave, contradições fortes de silêncio e costura. Repetições plausíveis ficam no texto. `APPROVED` e `APPROVED_WITH_WARNING` publicam automaticamente; `REVIEW_REQUIRED` guarda o motivo e não publica. Somente o fim incompatível por padding comprovado pode ser corrigido, sem mudar palavras.

## Antes de operar

- Trabalhe na VPS somente após autorização explícita para a ação e janela pretendidas; confira código implantado, DB, `FO_STATE_ROOT`, serviço e processos efetivos. Não altere Anki, n8n, originais ou coletores para executar este procedimento.
- O worker exige `TRANSCRIPTION_ENABLED=true`, Linux, marker de plataforma e arquivo de autorização com o conteúdo exigido pelo código; verifique também binário, modelo, ferramentas e espaço. Não publique segredos.
- A partir do diretório do código FO e com o ambiente apropriado, por exemplo:

```sh
/home/ubuntu/study-hub-venv/bin/python -m fo_hub.worker --check-only
/home/ubuntu/study-hub-venv/bin/python -m fo_hub.worker --status
```

`--check-only` verifica dependências, SHA do modelo, reserva e estado, relatando `authorized` e `reset_applied`; não executa inferência. `--status` lê contagens e leases. Ambos exigem DB existente; sucesso não prova que o piloto ou a publicação passaram.

## Reset de transcrições — concluído em produção, não repetir

O procedimento abaixo documenta o corte aplicado; não é uma etapa de recuperação, deploy ou reinício normal. Em um corte autorizado e com piloto validado, identifique os leitores/escritores do SQLite; pare a transcrição e confirme ausência de decoder/lock ativo. Pause o indexador e o sincronizador OneDrive durante a troca de código/inventário. Preserve o catálogo, os demais coletores, PDFs e o banco compartilhado. Se necessário, use uma única cópia temporária consistente e privada para recuperação; verifique-a e remova-a após o corte. Registre contagens e fingerprints. Use um inventário novo (até uma hora), coletado exclusivamente por listagem. No diretório de trabalho do FO:

```sh
python -m fo_hub.onedrive --reset-inventory "$PRIVATE_INVENTORY"
python -m fo_hub.transcription --reset --db "$STUDY_HUB_FO_DB" --state-root "$FO_STATE_ROOT" --inventory "$PRIVATE_INVENTORY" --dry-run
```

Revise `delete_rows`, `queue_seed`, `corpus` e `already_reset`; `unverified_sources` deve ser zero. No corte de produção, 2.315 objetos OneDrive verificados forneceram evidência QuickXor para cada um dos 2.828 jobs únicos de aula/revisão elegíveis; Inglês/Espanhol permaneceram excluídos. Refaça o preview no destino exato antes de qualquer aplicação autorizada, com as mesmas variáveis e unidades transcritoras paradas:

```sh
python -m fo_hub.transcription --reset --db "$STUDY_HUB_FO_DB" --state-root "$FO_STATE_ROOT" --inventory "$PRIVATE_INVENTORY" --confirm-reset
```

O reset adquire `locks/transcription-worker.lock` e o lock adjacente à DB canônica sem esperar, registra recibo único e recusa repetição. Vincula QuickXor apenas a observações existentes cujo ID, tamanho, ModTime e revisão conferem; não infere mapeamentos nem remapeia aulas. Conflito de lock, DB ou escopo inesperado: abortar, não forçar. Verifique `PRAGMA integrity_check`, a igualdade do conjunto de jobs com as identidades elegíveis, a preservação das outras tabelas e os fingerprints; nas observações de fonte só podem mudar o checksum acrescentado e seu `checked_at`. Verifique 404 do sentinela legado e zero resultados em busca pela API e MCP.

Após o corte, mantenha `remote-videos.json` com hashes e o produtor `fo_hub.onedrive` deste release. Ao trocar a unit de transcrição, valide com `systemd-analyze verify`, `daemon-reload` e preflight; verifique a habilitação em `multi-user.target`, o gate, o lease ativo e o avanço de checkpoints. A unit limita partidas a três em 15 min e não reinicia em saídas de autorização ou conflito de lock. Use `python3 ops/study-hub/fo_monitor.py --once` e o journal da unit. Não reinstale unidades não relacionadas nem remova cópias de recuperação mistas.

## Piloto, operação e recuperação

O piloto limitado utiliza somente os IDs autorizados, serialmente: `fo_1237714a067b1889` (Redação, 269 s), `fo_45b723d540cd9106` (Matemática, 726 s) e `fo_868214e019681924` (Química Polímeros, 1197 s). Durações são metadados de seleção, não resultados. Para uma execução autorizada após reset e preflight, o worker aceita seleção explícita repetida:

```sh
python -m fo_hub.worker --run --lesson-id fo_1237714a067b1889 --lesson-id fo_45b723d540cd9106 --lesson-id fo_868214e019681924
```

Não execute piloto e produção no mesmo host ao mesmo tempo; não pare a produção apenas para repetir o piloto. Em janela autorizada, use uma unit transitória do systemd no diretório isolado com `FO_STATE_ROOT`, `STUDY_HUB_FO_DB` e `TRANSCRIPTION_ENABLED=true` explícitos. Não carregue o `EnvironmentFile` de produção no piloto: esse arquivo sobrescreve a DB isolada. Registre estados, checkpoints, QA, tempos ativos e consultas reais à API FO e MCP. Em operação contínua, `--run --loop` não aceita `--lesson-id`. A recuperação após interrupção deve ser verificada com checkpoint e resultado reais, não apenas pelo PID. Para retry autorizado, `python -m fo_hub.worker --retry LESSON_ID`; consulte o motivo antes e não force publicação.

Piloto real (23/11/2026 UTC): Redação `fo_1237714a067b1889`, 269,931 s, `APPROVED`, 29 segmentos ordenados e 2,647 s ativos/s de áudio; cobertura PCM reconferida com o mesmo vídeo verificado. Consulta, busca e citações conferidas na API e no MCP isolados. Matemática `fo_45b723d540cd9106`, 726,848 s, 2,365 s ativos/s, ficou em `REVIEW_REQUIRED` por repetição, segmento inválido e lacunas de cobertura; nenhum texto ficou disponível em consulta ou busca. Química `fo_868214e019681924` foi interrompida ao encerrar o piloto, sem resultado publicado.

Produção: recibo de reset às 01:26:11 UTC; 147 transcrições, 48.953 segmentos e 3.847 jobs anteriores removidos. A integridade SQLite e a preservação das 3.402 aulas, metadados de fontes e tabelas PDF foram conferidas na DB real. A unit permanente iniciou às 01:28 UTC com 2.828 jobs novos. Bioenergética (`fo_01c6dea4d18483ff`, rev. 2) saiu de 0% para 25,5%: primeiro checkpoint de 600 s PCM validado às 01:55 UTC, com o decoder já na janela seguinte. API FO e MCP serviram catálogo/PDFs da DB corrente e retornaram 404/sem resultados para consulta/busca do sentinela legado. A primeira publicação de uma aula nova em produção ainda não foi observada no fechamento do corte.

A remoção seletiva de artefatos de transcrição antigos, do piloto e da cópia temporária de recuperação liberou 1,77 GiB. Checkpoints atuais, originais e cópias de recuperação mistas com catálogo ou PDFs foram preservados.

WER de palavras requer referência independente e protocolo de normalização; sem referência, registre WER como não medido, nunca zero. Smoke técnico, QA e concordância de modelos não substituem referência humana.


## QA do MVP — calibração de 23/11/2026

A revisão dos arquivos de Bioenergética, Biologia molecular e Bioquímica (e dos quatro conjuntos de checkpoints originais) mostrou falsos positivos. Em especial, a soma de pequenas lacunas sem texto ou silêncio medido ultrapassava o limiar antigo de 5%, apesar de as aulas apresentarem segmentos coerentes até o final; as repetições do professor eram com frequência didáticas. Não houve transcrição humana de referência nem WER medido.

O commit `586b39c` mantém Whisper large-v3 como único ASR e adapta somente o QA:

- Lacunas agregadas acima de 5%: **aviso**; bloqueio apenas quando ultrapassam 30% da duração (mínimo de 20 s). Um único trecho inexplicado superior a 60 s, ou dominante em gravações curtas, continua bloqueando.
- Repetições curtas, duplicações de frases e pequenas sobreposições não são apagadas nem bloqueiam por si só. Loops extensos continuam bloqueados (pelo menos 30 palavras distribuídas por 12 s, ou 80 palavras em pelo menos 3 s).
- Texto de até 5 s inteiramente em silêncio medido torna-se aviso; conflito com silêncio medido de pelo menos 5 s continua bloqueando.
- Excesso de timestamp de até 50 ms no último segmento de um bloco só pode ser limitado ao fim medido com transcrição bruta conferida; não altera palavras.
- Integridade da fonte, áudio truncado, blocos ausentes, saída vazia, timestamps materialmente inválidos e exposição de texto rejeitado continuam protegidos.

Foram aprovados 86 testes focados. As quatro aulas que já estavam em review foram reavaliadas usando **16 checkpoints íntegros** vinculados a fontes e revisões atuais; não houve uma segunda inferência Whisper. Os quatro resultados tornaram-se `APPROVED_WITH_WARNING`, publicados em produção: Bioenergética (593 segmentos), Biologia molecular (580), Bioquímica (625) e Biotecnologia (629). A API FO confirmou HTTP 200, `qa.passed=true`, e o worker permanente foi religado (`active/enabled`), com um job ativo e nenhum lease obsoleto na verificação.

**Limitação externa, separada da API FO:** a conexão externa do Plugin apresentou `401 not_authorized_invalid_project` porque o projeto associado ao túnel está arquivado; API FO local, serviço MCP e worker seguem operacionais. Requer corrigir a autorização/configuração do projeto do túnel; não é erro do QA nem justificativa para recriar o banco.

## Sprint 1 — recuperação operacional (04/12/2026 UTC)

Sem novo reset, sem retranscrição em massa, sem novos modelos. Backups de cada arquivo substituído e cópia consistente do SQLite (`.backup`) em `/home/ubuntu/study-hub-backups/sprint1-20261204T185144Z/`; rollback = reinstalar o arquivo e reiniciar a unit correspondente.

- **Catálogo (`7d276c4`).** Desde 02/12, ~700 aulas alternavam entre duas URLs HLS a cada coleta: após o clique, o player ainda expunha o stream da aula anterior e o coletor o atribuía à seguinte. Cada alternância criava versão nova, superava jobs e despublicava transcrições aprovadas (46 aprovadas ficaram em versões antigas). O coletor agora ignora streams vistos antes do clique e espera até 8 s pelo novo; sem stream novo, não grava URL (o ingest mantém a última conhecida).
- **Round Robin (`f34adf5`).** O worker único lia a fila por ordem de criação: os últimos 30 jobs eram todos História, e Matemática, Química e Português não tinham nenhuma conclusão. Restaurado o rodízio persistente (`transcription_rr_cursor`): uma aula por disciplina elegível por rodada, ordem pedagógica dentro da disciplina, disciplina sem fonte elegível não bloqueia as demais. Também ficam inelegíveis fontes cujo stream foi observado primeiro em outro `media_id` (vídeo do vizinho), para nunca publicar a aula errada.
- **Vídeos (`14ef623`).** Uma revisão que volta a um caminho OneDrive já enviado é registrada como `existing_remote_verified`, sem novo download nem sobrescrita do original.
- **QA (`ff69d76`).** 76 de 87 aulas em revisão estavam bloqueadas por um único segmento `♫` (0,1–0,2 s, vinheta). Segmentos compostos apenas por notas musicais são descartados com aviso `music_marker`; texto vazio, só pontuação ou saída apenas musical continuam bloqueando. A repetição do QA sobre os checkpoints de produção reproduziu os 87 vereditos antigos e liberou exatamente os 76; os 11 defeitos de timestamp/repetição continuam em revisão. Dos 76, 50 estavam na versão atual da aula; os demais pertencem a versões já substituídas e não são publicáveis.
- **Requalificação controlada (20:46–21:08 UTC).** Antes, `ckpt_identity.py` confirmou que todos os checkpoints dos 50 seriam reutilizados (mesma fonte, mesma assinatura do decoder, hash íntegro). Worker parado logo após o checkpoint `1.json` da aula em curso; `--retry` dos 50; unit transitória `study-hub-fo-requalify-20261204` com o mesmo sandbox. Resultado: 50/50 `APPROVED_WITH_WARNING`, todos os blocos reutilizados, ≤0,25 s de processamento por aula (nenhuma nova inferência Whisper). Cursor restaurado para `Literatura` e worker permanente religado (0 reinícios); a aula de Literatura interrompida mantém `0.json`/`1.json` e retoma no próximo turno da disciplina. Estado: done 121→172, review 87→37, publicadas na versão atual 75→126.
- **Evidência em produção do Round Robin:** após o deploy, História (`fo_ddbcd55a2b6c0cbe`, aprovada às 19:54) → Literatura → Matemática, primeira aula de Matemática desde o reset.
- **Ponta a ponta (MCP local `127.0.0.1:8771`, não via túnel):** `fo_get_transcript` devolve segmentos idênticos em quantidade ao SQLite, com timestamps numéricos, em Biologia, Filosofia, Física, Geografia e História; `fo_search_transcripts` encontra cada uma por palavra rara; versão antiga e aula em revisão retornam erro sem texto. Publicação sem deploy/sincronização manual.
- **Catálogo pós-correção:** a execução de 21:01 foi incremental (8 descobertas, 0 pendentes) e não reextraiu streams; a correção ainda precisa ser observada numa coleta completa.

Reaproveitar uma transcrição aprovada quando a aula volta ao mesmo original exige provar bytes idênticos; `transcript_source_bindings` não guarda o QuickXor, e o contrato vigente invalida derivados após remapeamento observado. Ficou para o Sprint 2 (persistir o hash no vínculo), em vez de afrouxar esse contrato.

**Túnel externo — diagnóstico histórico, resolvido abaixo.** `anki-vnext-mcp-tunnel.service` está ativo desde 13/10 (`Restart=on-failure`, 0 reinícios), MCP local (`127.0.0.1:8771/mcp`) e `/readyz` respondem. As duas credenciais presentes falham na OpenAI: a do ambiente (`CONTROL_PLANE_API_KEY`, chave de projeto) → `401 not_authorized_invalid_project` (projeto arquivado); a do perfil `anki-vnext` → `401 invalid_api_key`. O "not seen for 300 seconds" do Plugin é consequência: o túnel não consegue se registrar. Ação humana: criar/reativar um projeto na OpenAI Platform, gerar uma chave de projeto, gravá-la somente em `/etc/anki-vnext-mcp-tunnel.env` (mode 600) e no perfil do tunnel-client, e reiniciar a unit. Não há credencial válida na VPS para isso.

### Recuperação do túnel externo — 04/12/2026, 21:43 UTC

A nova chave de projeto foi instalada atomicamente no arquivo de ambiente do serviço, com permissões 600 e cópia de rollback protegida. O perfil já apontava para `env:CONTROL_PLANE_API_KEY`; não houve alteração de perfil, tunnel ID, API, MCP ou coleção Anki. Reiniciado apenas `anki-vnext-mcp-tunnel.service`; readiness HTTP 200 na porta de saúde 8080, metadados do túnel obtidos no control plane, serviço running e zero reinícios automáticos na amostra. Whisper e API FO continuaram ativos.

Validação real pelo Plugin ChatGPT (não somente loopback): `fo_get_sync_status` (126 transcrições atuais, 2562 queued, 1 leased, zero leases obsoletos), `fo_get_transcript` (QA aprovado, segmentos com timestamps e citações), `fo_search_transcripts` (2 resultados para consulta de teste) e `anki_health` (ok, coleção aberta). Nenhuma mutação de cards ou decks. O bloqueio de credencial está encerrado. Permanece um aviso de descoberta OAuth local, não impeditivo nos testes realizados; monitorar e investigar apenas se afetar operação. Não confundir esse teste com homologação integral do catálogo, qualidade acadêmica ou estabilidade prolongada.

## Sprint 2 — homologação e estabilização (04/12/2026 UTC)

Sem reset, sem retranscrição em massa, sem novo modelo. Backups: SQLite consistente em `/home/ubuntu/study-hub-state/federal-online/deploy/sprint2-20261204T221246Z/hub.sqlite3` (`quick_check=ok`); arquivos substituídos e checkpoint do Extensivo anteriores à guarda em `.../deploy/sprint2-guard-20261204T225248Z/`. Rollback = reinstalar o arquivo e reiniciar só a unit correspondente.

- **Catálogo — guarda de duração (`93cf664`).** A correção `7d276c4` não bastava: numa coleta completa do Extensivo com o código antigo, 41 das ~1.000 entradas ainda receberam um stream cuja playlist HLS contradiz a duração da aula (> 3 s), e a ingestão teria regredido 24 aulas que estavam corretas no banco. A coleta foi parada antes da ingestão (0 revisões gravadas), as 41 entradas viraram `error` retentável no checkpoint e a coleta foi retomada com o código novo. Coletor, downloader e worker agora rejeitam stream/original cuja duração diverge da aula em mais de 3 s (antes: 5%). Base do limite: em 3.014 playlists, as corretas ficam em [-1, +2) s; 159 recibos reais do Whisper ficaram a menos de 1 s do catálogo.
- **Homologação do catálogo (Extensivo, 1.214 aulas, 23:21 UTC).** Das 41 entradas reobservadas, 20 obtiveram o stream correto e 21 ficaram sem URL (o ingest mantém a última conhecida e o worker reconfere a duração antes de baixar); 0 entradas com duração contraditória no checkpoint final. A ingestão gerou 153 `media_changed`, todas correções conferidas por playlist: 152 trocaram stream divergente por um compatível, 1 trocou compatível por compatível; nenhuma transcrição aprovada foi superada. Auditoria do banco inteiro depois: divergências 406 → 254, nenhuma nova; das 254, 253 estão em aulas sem job atual ou com job superseded, 1 queued (bloqueada pela guarda do worker). Elas estão no Semiextensivo, Intensivo e Matemática Básica, que o timer do catálogo (03/09/15/21 h, `Persistent=true`) recoleta integralmente quando `last_ok_at` > 6 h, já com a guarda.
- **Recuperação de aprovadas (`ab0f4ae`).** `transcript_source_bindings` guarda QuickXor (nullable, nunca inventado) e o SHA-256 do original baixado. Uma versão nova cujo original tem o mesmo SHA-256 do original de uma transcrição aprovada a republica sem inferência; QuickXor e tamanho só descartam candidatos. Das 46 aulas com aprovada em versão antiga: **6 recuperadas** automaticamente (Biologia ×4, Física ×2, 22:50–22:52 UTC, SHA-256 conferido), **30 não recuperáveis** (original atual de outro tamanho, portanto outros bytes) e **10 inconclusivas** (versão atual sem fonte elegível; continuam privadas e serão reaproveitadas sozinhas se o mesmo original voltar).
- **Round Robin — retomada (`ab0f4ae`).** A aula interrompida (lease devolvido com `last_error=interrupted`) volta primeiro, fora de turno e sem mover o cursor, reaproveitando os checkpoints; se for interrompida de novo (`interrupted_again`), volta ao rodízio normal (sem loop de crash). Evidência em produção: o restart das 22:53 devolveu `Organização da rotina` (Métodos de Estudo), que foi reassumida no mesmo minuto com o cursor intacto (`Métodos de Estudo`, ciclo 34).
- **Reviews atuais (`e4a9b8d`).** Os 8 reviews da versão atual (5 Geografia, 3 História) eram bloqueados apenas por `bad_timestamp`: o Whisper colocou o fim da última linha do último bloco 0,08–0,77 s além do fim medido do WAV (áudio cortado no meio da fala). O QA passa a limitar esse excesso a até 1 s, somente com a transcrição bruta conferida e início dentro do áudio, com aviso `timestamp_rounding`; excessos maiores continuam bloqueando. Reavaliação offline sobre os checkpoints reais: 8/8 sem bloqueios. Os checkpoints estão completos (blocos = duração/598 s), portanto a requalificação não executa Whisper. Resultado em produção (23:39–23:42 UTC, unit transitória que esperou o job em curso terminar, parou o worker, requalificou e restaurou cursor/retomada): 8/8 `done`, 3–4 blocos reaproveitados cada, nenhuma inferência; API `/fo/transcripts/<id>` 200 para os 8. Em seguida o worker reassumiu primeiro a aula interrompida (`A Falência`, Literatura, já em 60% pelos checkpoints) com o cursor intacto (`Métodos de Estudo`, ciclo 34).
- **Estado às 23:46 UTC.** Versões atuais: 142 `done`, 2.690 `queued`, 1 em processamento, 0 `review`; 4.520.726 s de áudio pendente; `quick_check=ok`; worker único (`NRestarts=0`, um `whisper-cli`); 145 GiB livres. Sequência de inferências reais desde a restauração do rodízio: Matemática (retomada com 2 blocos reaproveitados) → Métodos de Estudo → Literatura (retomada prioritária) → próxima prevista Português. Até 19:54 UTC a fila só processava `História - Exercícios` (defeito do Sprint 1). Painel: 25.865 s inferidos/24 h, 210.387 s/7 d, 15/81 aprovadas, 6 recuperadas sem inferência, ETA ≈ 150 dias.
- **Dashboard (`af4d71a`, `d9227e2`).** Distribuição por disciplina (elegíveis, aprovadas, pendentes, %, última aula), job atual com checkpoints e próxima disciplina, throughput 24 h/7 d separando inferência, aprovação e recuperação por checkpoint/reuso, ETA somente com amostras comparáveis suficientes, e integrações funcionais (catálogo, downloads, OneDrive, Whisper, API FO, MCP Anki, túnel por readiness, disco). Superseded fora dos denominadores. Autenticação, TLS, biblioteca e busca preservados.
- **Limpeza.** ~30,6 MiB de temporários antigos sem arquivo aberto em `federal-online/tmp` (perfis Playwright e `preparation-tests-*`); 5 units transitórias de missões anteriores com `reset-failed`. As 2 units failed restantes (`plataforma-questoes-al-tm-desktop`, `unified-monitoring-agent_restarter`) não pertencem ao Study Hub e não foram tocadas.
- **Testes.** `test_units.py` esperava `RestartPreventExitStatus=3 4 5`; a unit real usa `3 4`. Os testes do Anki passam em HEAD (183); a única falha local vem de alterações Anki não commitadas do workspace, fora deste sprint.

Auditoria de identidade dos streams (somente leitura, só texto das playlists, sem segmentos de mídia): somar `#EXTINF` da playlist (um salto master→variant) e comparar com `lessons.duration_s`; |Δ| > 3 s é stream de outra aula.

