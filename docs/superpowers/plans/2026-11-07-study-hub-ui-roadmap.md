# Study Hub — roadmap UI e observabilidade
Atualização: 05/12/2026 UTC. Documento ativo. As seções "Sprint 1", "Sprint 2" e "Sprint 3A–3D" abaixo são o estado vigente; todas as seções posteriores são histórico técnico preservado, não instruções atuais (inclui Parakeet/revisor acústico, Cronograma FO e gates anteriores ao MVP).

## Escopo definitivo do MVP

Somente: (1) coleta e atualização automáticas do Federal Online; (2) transcrição contínua com Whisper large-v3, Round Robin compensatório por percentual de conclusão entre disciplinas e ordem pedagógica; (3) publicação automática das transcrições aprovadas para o Plugin Anki GPT vNext; (4) hub informativo em `https://study.gatssby.com.br`. Não é um LMS; sem novos modelos, filas ou bancos.

**Política permanente (decisão do proprietário, 05/12/2026; vale até autorização explícita em contrário):** Inglês, Espanhol, Métodos de Estudo, Simulados e Ciências Básicas não são transcritas. Fonte de verdade: `transcription_discipline_exclusions`. Ficam fora do scheduler (prioridade, starvation, progresso, ETA), do painel, da API FO, da busca, da biblioteca e do Plugin Anki GPT vNext. Aulas, vídeos, PDFs, catálogo e originais no OneDrive são preservados. Detalhes: `federal-online/transcription/ACTIVATION.md`, seção "Exclusão permanente de disciplinas".

## Sprint 1 — recuperação operacional (04/12/2026)

Detalhes, causas e rollback: `federal-online/transcription/ACTIVATION.md` (seção Sprint 1). Commits: `7d276c4` (catálogo: stream da aula anterior), `f34adf5` (Round Robin persistente + fonte de outra aula inelegível), `14ef623` (vídeo: revisão já enviada não é baixada de novo), `ff69d76` (QA: marcador musical `♫` não bloqueia a aula).

**Túnel externo recuperado (04/12/2026, 21:43 UTC).** Nova chave de projeto instalada atomicamente, com rollback protegido; perfil existente usa a variável de ambiente, sem alteração de tunnel ID. Serviço reiniciado isoladamente, readiness HTTP 200, metadata aceita pelo control plane. Validação externa via Plugin ChatGPT: `fo_get_sync_status` retornou 126 transcrições atuais, `fo_get_transcript` retornou segmentos com timestamps e QA aprovado, `fo_search_transcripts` retornou resultados, `anki_health` retornou ok. Whisper e API FO permaneceram ativos. Aviso de descoberta OAuth local não impediu os testes; não foi corrigido. Nenhum segredo versionado.

### Sprint 2 — homologação e estabilização (04/12/2026)

Detalhes e evidências: `federal-online/transcription/ACTIVATION.md`, seção Sprint 2. Commits: `ab0f4ae` (retomada prioritária + reuso por SHA-256 do original), `e4a9b8d` (QA: excesso < 1 s na última linha), `8f555dc` (teste da unit), `93cf664` (guarda de duração do stream), `af4d71a`/`d9227e2` (dashboard).

- [x] Túnel: nova chave instalada e MCP validado pelo túnel real em 04/12/2026.
- [x] Coleta completa do Extensivo (1.214 aulas) com a guarda de duração: 153 `media_changed`, todas correções conferidas por playlist; nenhuma aprovada superada; 0 streams contraditórios no checkpoint final. A correção `7d276c4` sozinha ainda deixava ~4% de streams vizinhos.
- [x] QuickXor + SHA-256 nos vínculos de fonte; das 46 aprovadas em versões antigas: 6 recuperadas, 30 não recuperáveis (outro original), 10 inconclusivas (privadas).
- [x] Aula interrompida retoma primeiro, sem mover o cursor; reinterrupção volta ao rodízio. Observado em produção no restart de 22:53 UTC.
- [x] 8 reviews atuais: causa determinística (`bad_timestamp` < 1 s no fim do último bloco), corrigida no QA sem afrouxar outros critérios; requalificação a partir de checkpoints completos.
- [x] Dashboard: disciplinas, job atual/checkpoints, throughput 24 h/7 d, ETA condicionada a amostras, integrações funcionais.
- [x] Limpeza auditada de `tmp/` e units transitórias failed do Study Hub.
- [x] Testes: suíte integrada (FO + Study Hub + MCP) 678 aprovados, observer 26, frontend 24; expectativa obsoleta de `test_units.py` corrigida. A falha restante do Anki vem de alterações locais não commitadas (HEAD: 183 aprovados).

- [x] Auditoria externa pós-deploy (05/12/2026 00:05 UTC / 04/12 BRT): `anki_health` ok, `fo_get_sync_status` coerente com a API FO da VPS (3.325 aulas presentes, 142 transcrições atuais, 2.690 queued, 1 leased a 60,3%, zero stale leases), `fo_get_transcript` retornou 546 segmentos com QA aprovado e timestamps numéricos, `fo_search_transcripts` retornou 2 resultados. Readiness do túnel 200; worker ativo, um `whisper-cli`, zero reinícios automáticos; 144 GiB livres. As 29 reviews globais são históricas conforme a auditoria da sessão. HTTP 401 anônimo do hub; validação visual autenticada foi relatada pelo Hermes, não repetida nesta auditoria. Nenhum card alterado.

**Decisão de aceite:** Sprints 1.1 + 2 aprovados para avançar ao Sprint 3, sem considerar homologação global do catálogo concluída. A guarda de duração é um filtro de incompatibilidade, não prova positiva de identidade; confirmar também a associação aula/original. A ETA de ~150 dias é estimativa, não prazo; com 25.865 s/24 h observados na sessão, a fila de 4.520.726 s corresponderia a ~175 dias se a taxa permanecesse constante. Priorizar benchmark de throughput e estabilidade antes de merge; não trocar o modelo sem decisão explícita.

### Sprint 3A — Round Robin compensatório por percentual (05/12/2026)

Detalhes, fórmula e rollback: `federal-online/transcription/ACTIVATION.md`, seção Sprint 3A; simulação: `federal-online/transcription/SPRINT3A-SIMULATION.md`. Commits: `6b1606e` (scheduler), `cb04ef0` (painel).

- [x] Diagnóstico com snapshot novo: 143 aprovadas em 2.834 aulas elegíveis; História, Física e Geografia com 89,5 %; seis disciplinas em 0.
- [x] Próxima aula = disciplina com menor `(aprovadas + em execução) / total elegível`; empate pela seleção mais antiga; retomada e reuso por SHA-256 continuam antes; ordem pedagógica dentro da disciplina.
- [x] Guarda de starvation persistente com um parâmetro: atende primeiro a disciplina cujas seleções perdidas × acervo ≥ 3 × acervo total (nunca abaixo de 1/3 do ritmo médio).
- [x] Simulação 50/100/250/500 jobs no catálogo real: spread 16,7 → 6,5 p.p. (40 % review) ou 1,7 p.p. (sem review) contra 50,2 / 91,5 p.p. do RR atual; líderes esperam no máximo ~2 dias.
- [x] Testes: 17 focados no scheduler + regressões FO, observer e frontend.
- [x] Painel lê a decisão do próprio scheduler (`preview`), percentual consistente e "sem fonte" separado de concluído.
- [x] Deploy no limite entre jobs (05/12 01:38 UTC): backup SQLite íntegro, SHA dos arquivos conferido, aula interrompida retomada, worker único, 0 leases obsoletos, API FO/MCP Anki/túnel ok, painel prevendo a mesma disciplina que o scheduler. Primeira escolha real (03:12 UTC): Ciências Básicas, como previsto; próxima prevista Redação.
- [ ] Homologação em produção do equilíbrio: exige dezenas de conclusões reais (≈ 20 jobs/dia); acompanhar o spread do painel por ≥ 7 dias.

**Auditoria externa — 05/12/2026, 03:22 UTC:** implementação aprovada. SHA-256 do scheduler e do observer na VPS idênticos ao HEAD `e84d349`; um worker, zero reinícios automáticos e leases obsoletos, readiness do túnel 200. Consulta externa `fo_get_sync_status`: 145 publicadas, 2.688 queued, 1 leased; Ciências Básicas em processamento, próxima Redação por menor progresso. Os 683 testes são resultados relatados pelo Hermes, não reexecutados nesta auditoria. O parâmetro P=3 limita oportunidades de espera sob elegibilidade, não garante aprovação nem prazo em horas. Os 40% de review são um cenário histórico conservador, não uma estimativa da taxa atual.

### Sprint 3B + parte técnica do 3C — desempenho, qualidade e resiliência (concluídos com ressalvas, 05/12/2026)

- [x] Alteração de escopo autorizada (05/12, 05:32 UTC): Métodos de Estudo, Simulados e Ciências Básicas excluídas de forma permanente, somando-se a Inglês/Espanhol. Limpeza seletiva com backup protegido e transação única: 120 jobs, 1 transcript, 254 segmentos e 1 checkpoint removidos; catálogo, fontes, materiais e originais preservados. API FO, MCP, busca, biblioteca e painel verificados sem as disciplinas; indexação real posterior não reenfileirou jobs; no restart real do worker (05:52 UTC) o primeiro lease foi Redação, como previsto. Commits `e9c2306` (ferramenta e testes), `417373b` e `1ee1818` (painel lê as exclusões da telemetria; aprovações das units de requalificação contadas no throughput). Algoritmo compensatório inalterado.

- [x] Baseline (123 recibos com inferência completa): parede/áudio mediana 2,745; inferência = 99,4 % do tempo (download 0,009, QA 0,0003, publicação 0,005 s por s de áudio). Gargalo é decodificação em CPU, não I/O. Painel (07:30 UTC): 8,1 h de áudio/dia, 122 amostras comparáveis, ETA ≈ 159 dias para 2.701 jobs na fila. Detalhes em `federal-online/transcription/SPRINT3B-BENCHMARK.md`.
- [x] Benchmark controlado (3 sessões, 38 execuções, 6 disciplinas, nunca dois decoders ao mesmo tempo, worker restaurado sozinho em todas): 4 threads é mais lento que 3; OpenBLAS sem flash attention é 18–19 % mais rápido de forma reprodutível, mas desligar o flash attention muda conteúdo (frase omitida e troca de palavras em História). **Nada implantado**: sem referência humana não há como provar ausência de regressão. Reabrir com 3–5 trechos transcritos por humano.
- [ ] Qualidade acadêmica: **pendente**, sem referência humana não há WER. Recibos do worker (7 dias): 77 inferências aprovadas, 51 em review; 24 h: 10/5. Reviews recentes são `invalid_segment`; os 29 jobs em review hoje pertencem a versões substituídas. QA técnico não mede fidelidade.
- [x] Catálogo (auditoria HLS 05/12 06:09 UTC, 3.332 aulas com vídeo): 2.952 ok, 57 divergentes, 318 sem URL, 5 indeterminadas (eram 254 divergentes antes das recoletas). As 57: a coleta atual já rejeitou o stream (sem URL), o banco guarda a URL antiga; 28 já superseded, 28 sem job, 1 na fila, e o worker confere a duração do original antes de decodificar (`source_duration_mismatch`), então stream errado não vira transcrição. 314 das 318 sem URL têm original no OneDrive (283 na fila); 4 sem nenhuma fonte. Nenhuma transcrição aprovada foi substituída. Sem correção a fazer.
- [x] Recuperação: dois restarts reais em produção pelos benchmarks: às 05:52 a aula interrompida era de Ciências Básicas, já excluída, e o worker passou para Redação; às 07:24 a aula interrompida voltou primeiro e reaproveitou o checkpoint; `NRestarts=0`, um decoder, 0 leases obsoletos. OneDrive fora do ar: espera de 6 h sem gastar tentativa (teste novo). **Falha corrigida**: credencial OneDrive expirada gastava tentativa e, sem disjuntor, marcaria a fila inteira como `failed` em 1–2 h; agora espera como queda (`8f0f6bb`, implantado com o worker parado, SHA conferido; nunca ocorreu em produção). Runbook de reboot pronto em `ACTIVATION.md`; reboot pendente (`reboot-required` desde 24/11), **não executado**, exige janela autorizada. Atenção: `verbo-founder*` não sobem sozinhos no boot.
- [x] Regressões: 727 testes passando (FO, Anki MCP, observer, telemetria). Scheduler compensatório inalterado além das exclusões.

**Auditoria independente — 05/12/2026, 16:05–16:07 UTC (13:05–13:07 BRT):** Sprint 3B e parte técnica do 3C aprovados para avançar, sem homologação acadêmica ou de estabilidade. HEAD local e remoto `f98305d`; hashes SHA-256 de `worker.py` e `discipline_exclusion.py` implantados iguais ao código versionado. SQLite quick_check=ok. Cinco exclusões persistidas; zero transcripts, jobs e vínculos de fonte de transcrição das três novas disciplinas, catálogo preservado; observer retorna 11 disciplinas (nenhuma excluída). MCP externo: buscas nas três excluídas retornaram zero resultados e leitura da aula anteriormente transcrita retornou 404; status FO confirmou 151 publicadas, 2696 queued, 1 leased, zero stale leases, 3352 aulas presentes. Worker único, ativo desde 07:24 UTC, zero reinícios automáticos; API FO, observer e túnel ativos (readiness 200), disco 143 GiB livres. Hub anônimo HTTP 401; UI autenticada não reavaliada. Catálogo em nova coleta às 16:07 UTC; resultado ainda não verificado. Contagens de remoção, benchmark e 727 testes são evidências relatadas pelo Hermes/documentadas, não reexecutadas nesta auditoria.

**Ressalvas e decisão:** manter configuração atual do Whisper. Redução de RTF de 18,7% (2,673 → 2,172) equivale a ~23% de ganho teórico de throughput nas mesmas condições, não a ganho já implantado. Comparação entre saídas não é WER e diferenças de conteúdo exigem referência humana. Em sete dias, 51/128 inferências foram encaminhadas a review (~39,8%, histórico de eventos, não fila atual); investigar recorrência de invalid_segment, sem relaxar QA. As 57 divergências e cinco casos indeterminados da auditoria anterior ainda exigem confirmação após recoletas; guarda de duração não comprova identidade. Backup protegido da exclusão permanece privado; não reintroduzir conteúdo excluído em eventual restauração. Não fazer reboot sem janela autorizada e plano de partida dos serviços compartilhados; não fazer merge antes dos gates. Início de referência da observação: última retomada pós-deploy em 05/12 às 07:24 UTC; reiniciar janela após alteração relevante.

### Sprint 3C — homologação final

- [ ] Observar 7 dias reais sem intervenção relevante após última mudança de produção; acompanhar spread, seleções/espera por disciplina, fila, leases, reinícios, revisões, media_changed e throughput; substituir o critério de ciclo fixo pelo comportamento proporcional do compensatório.
- [ ] Concluir validação acadêmica humana pendente, auditoria do catálogo, teste de reboot autorizado e recuperação de falhas restantes.
- [ ] PDFs: revisar somente bloqueios que afetem o escopo do MVP, manter privacidade; revisão ampla de OCR é backlog não bloqueante.

### Sprint 3D — consolidação e encerramento

- [ ] Consolidar `feat/study-hub-migration` em `main` somente após gates de qualidade/estabilidade, isolando trabalho Anki preexistente; revisar diff, conflitos, testes e rollback antes de merge.
- [ ] Runbook final, backup/restauração e versão de produção rastreável. Encerrar desenvolvimento ativo do MVP; acervo continua sendo transcrito autonomamente.

## MVP de transcrição em produção — 23/11/2026 UTC

Um worker permanente, habilitado no boot, com Whisper large-v3 FP16, janelas de 600 s/2 s, checkpoints duráveis e QA determinístico. Somente o corpus `whisper_mvp_v1` da fila SQLite existente pode ser publicado pela API FO e pelo MCP Anki GPT vNext. Os registros de transcrição abaixo são históricos, não instruções atuais. Runbook: `federal-online/transcription/ACTIVATION.md`.

Reset de produção às 01:26:11 UTC: 2.828 jobs elegíveis com vínculos verificados e sem duplicatas; catálogo, PDFs e originais OneDrive preservados. Serviço permanente ativo desde 01:28 UTC (release `787f6c9`); primeiro checkpoint de Bioenergética (rev. 2) verificado às 01:55 UTC, 600 s de áudio e 25,5% de progresso. API e MCP de produção mantiveram catálogo/PDFs e bloquearam consulta e busca do corpus anterior. A primeira publicação nova em produção ainda não foi observada no fechamento do corte. A limpeza seletiva recuperou 1,77 GiB sem remover checkpoints atuais nem backups mistos.

No piloto, Redação foi aprovada (29 segmentos, 2,647 s ativos/s de áudio), com busca e citações verificadas. Matemática ficou em revisão privada; Química não concluiu. QA técnico não mede precisão acadêmica; não houve medição independente de WER.

## Decisão

Começar pela **Visão geral operacional** (read-only) e, em seguida, criar Biblioteca → Aula → PDFs/Busca → integração Anki. Interface web responsiva, desktop-first, visual sóbrio, modos claro/escuro, busca e estados explícitos. A futura UI deve mostrar indisponibilidades como avisos, não como bloqueios globais. Não reproduzir o Cronograma FO legado.

## Baseline verificada na VPS — 07/11 ~14h10 BRT

- ASR: service active/enabled; gate true, um worker, Round Robin.
- Transcrições: 12 aprovadas, 2.999 queued, 3 review e 1 leased; 519 superseded excluídas do denominador. Progresso global do conjunto de 3.015 jobs ativos ~0,4%; novas revisões/aulas alteram o denominador.
- PDFs: 174 materiais, 8.457 páginas; 7.912 com texto liberado (93,6%), 545 bloqueadas. Entre as bloqueadas: 523 OCR-review, 20 blocked, 1 OCR-empty e 1 OCR-pending. Os originais privados permanecem no OneDrive.
- Vídeos: 3.001 fontes atuais disponíveis no banco e 2.252 objetos de vídeo no último índice. São grãos diferentes: **não representam percentual de downloads**. Status atual indica 14 fontes pending, mas deferrals classificados historicamente somam 13; reconciliar por ID.
- Timers: catálogo, materiais, vídeos, índice, OneDrive e OCR ativos; ~11 GiB livres na VPS.

## M0 — Monitor operacional de terminal (entregue nesta etapa)

- [x] Criar ops/study-hub/fo_monitor.py, dependente apenas de Python e SSH, consulta somente leitura ao FO API, SQLite mode=ro e systemd; atualização periódica.
- [x] Exibir barras de transcrições aprovadas, progresso da aula corrente e páginas PDF liberadas; mostrar fila, revisões, fontes/objetos, serviços e disco.
- [x] Não inventar % de download; distinguir fontes, jobs e arquivos físicos.
- [x] Incorporar as métricas ao dashboard web, sem acesso SSH direto do navegador (Sprint 2).

Comando: cd "$HOME/Workspace/Study Hub" && python3 ops/study-hub/fo_monitor.py --interval 20.

## M1 — Dashboard web operacional (P0; publicado na Sprint 2 em https://study.gatssby.com.br)

- [x] Aplicação isolada read-only, publicada com TLS próprio + Basic Auth no subdomínio study; observer loopback 3401.
- [~] Sem sidebar (fiel ao Figma original); IA futura: Início, Biblioteca, Aula, PDFs, Sistema. Layout: sidebar Visão geral, Biblioteca, Transcrições, PDFs, Sincronização, Configurações; topo com hora do último snapshot e saúde dos serviços.
- [ ] Cards: aula em processamento (nome, disciplina, versão, percentual e chunks), fila (done, queued, leased, review, deferred), PDFs (aprovados/bloqueados), fontes e disponibilidade, status de timers e disco.
- [x] Poll a cada 15–30 segundos, renderizar estados offline/stale com horário; carga de consulta baixa e read-only; evitar locks de escrita.
- [~] Recibos de estado final de vídeos/OneDrive exibidos (verificados/erro/indisponível); bytes/velocidade em tempo real pendentes. Instrumentar eventos de download/sync reais com estado, bytes concluídos/totais quando disponíveis, horário e destino (vídeo, PDF, OneDrive). Etapas: discovered, queued, downloading, uploaded, verified, deferred, failed. Apenas com telemetria suficiente, mostrar barra de download e velocidade; não usar 2.252/3.001 como progresso.
- [~] Ritmo mediano, aulas/áudio 24 h e ETA com faixa interquartil entregues; série temporal 7 dias pendente. Série temporal (24 h/7 dias), taxa real de transcrições e downloads e histórico de falhas. ETA só quando mensurável; nunca inventar prazo para 3 mil aulas.
- [x] API agregada autenticada de monitoramento, separada das sete rotas FO/MCP; não expor URLs assinadas, nomes pessoais, PDFs brutos, dados privados de review ou segredos.
- [x] Smoke no cliente real: normal, sem conexão, partial/incomplete, job que muda de estado, review fail-closed, privacidade.

## M2 — Biblioteca e aula (MVP entregue em 20/11/2026)

- [x] Navegar curso → disciplina → módulo → aula no catálogo existente, com pesquisa sem distinção de acentos e filtro de disciplina.
- [x] Distinguir validada, na fila, em processamento, em revisão, indisponível e ainda não lançada.
- [x] Exibir metadados e segmentos com timestamps somente da revisão atual aprovada e com fonte vigente. Nenhuma transcrição privada de revisão é servida. Aulas legadas que só têm nomes derivados de caminhos privados aparecem com rótulos neutros.
- [ ] Fora deste MVP: frente e ordem do portal, motivo/cooldown/última verificação, avisos QA e relações com materiais oficiais.
- [ ] Incorporar reprodução/autorização de vídeo somente depois de definir contrato seguro para originais e URLs temporárias.

Publicado em `study.gatssby.com.br` no release `library-mvp-PQlJ1e9c`. O mesmo Basic Auth e HTTPS protegem o frontend e os dois novos GETs do observador SQLite somente leitura: `/api/library` e `/api/lessons/<id>`. O painel existente permanece acessível.

Aceite em produção (20/11/2026, 22:20 UTC): navegador autenticado navegou do painel pela biblioteca, selecionou curso, disciplina e módulo, pesquisou e abriu uma aula validada com 237 segmentos exibidos com timestamps. Catálogo: 3.060 aulas, 105 validadas na verificação pré-publicação. Aula em revisão retornou zero segmentos; rotas protegidas sem credencial retornaram 401; TLS válido. Suite focada: 46 testes Python, 23 frontend e build TypeScript/Vite aprovados. Observer, FO e n8n responderam; worker de transcrição e Anki mantiveram os mesmos PIDs, e os sete timers dos coletores permaneceram registrados.

## M3 — PDFs e pesquisa (P1)

- [ ] Visualização de texto paginado e citável, filtros por tipo/disciplina/aula; indicação de páginas bloqueadas/OCR em revisão.
- [ ] Validar preservação acadêmica por amostragem priorizada: fórmulas, tabelas, diagramas, imagens, enunciados, alternativas, ordem de leitura.
- [ ] Manter saneamento v5; jamais fornecer PDF original privado como fallback. Derivados visuais demandam sanitização e validação reais.

## M4 — Anki e operações avançadas (P2)

- [ ] Integração consultiva ao Anki GPT vNext por API/contratos, sem acesso direto à coleção pelo frontend FO.
- [ ] Reprocessamento/rechecagem manual e ações administrativas somente com autenticação, confirmação e trilha de auditoria.
- [ ] Piloto e revisão de permissões antes de abrir a aplicação fora do localhost.

## Backlog técnico remanescente (não bloqueia iniciar a UI)

1. PDFs: 545 páginas bloqueadas, mais QA acadêmica visual. Textos liberados são consultáveis, mas a preservação integral de matemática/diagramas não foi comprovada.
2. Downloads: instrumentação de eventos/bytes por mídia ainda ausente; não há progresso global confiável de transferência.
3. ASR: 53 jobs em review (20/11), 49 com bloqueio grave; reavaliação automática evidence-only ativa desde 20/11, sem aprovar nada sem evidência. Casos de mistura PT/ES e termos científicos seguem pendentes de verificação acústica focal. Não atrasar MVP por perfeccionismo; manter QA grave bloqueante e warnings visíveis.
4. Disponibilidade: itens inacessíveis continuam em cooldown com motivo; conferir a diferença entre 14 pending e 13 deferrals anteriores.
5. Capacidade: ~6,2 GiB livres em 20/11 contra reserva de ~4,75 GiB; crescimento atual negativo (~-165 MB/dia). Margem estreita: monitorar retenção de temporários; estimativa de duração só baseada em throughput.
6. Materiais: coletor rotativo com ciclos reais aprovados, mas cobertura integral dos PDFs e recuperação de falha retida não foram homologadas.
7. Segurança: primeiro dashboard somente leitura, sem expor a porta 8780 publicamente.

## Aceite do dashboard web

Métricas compatíveis com API/banco e denominadores explícitos; polling leve; estado offline/stale; nenhum vazamento de originais/PII/QA review; atualização contínua sem Hermes; testes direcionados e um smoke end-to-end. Evitar testes excessivos e mudanças em serviços Anki/n8n.

## Atualização de domínio e fidelidade visual — 07/11/2026

A arquitetura de implantação, contrato visual e sequenciamento foram desdobrados em `docs/superpowers/plans/2026-11-07-study-hub-domain-figma-ui.md`.

- **Produção desejada:** `https://gatssby.com.br/`, preservando `https://n8n.gatssby.com.br/` e demais vhosts sem alteração; DNS raiz ainda sem A record no snapshot. Nginx/TLS já gerenciam n8n por vhost separado.
- **Design vinculante:** Community file `1531598093643920564`; reprodução fiel do layout após acesso aos frames originais (leitura web automatizada retornou 403). Não partir de inspiração genérica.
- **Primeiro sprint:** auditoria anti-regressão n8n, obtenção de arquivo Figma duplicado, contrato visual, scaffold local-only, sem mudar DNS/Nginx/n8n. Após aceite: backend read-only/telemetria real, host isolado, TLS/auth e cutover com smoke n8n.

## Sprint 1 — implementação local verificada em 07/11/2026

Entregues shell/Dashboard React/TypeScript/Vite em `apps/study-hub-web` e observador local allowlisted em `ops/study-hub/web/observer.py`. Preview127.0.0.1:3400, backend127.0.0.1:3401; browser não acessa FO/SQLite. Dados reais com polling20s, indisponível/null, loading/offline/stale e serviços com falhas explícitas; sem percentual fictício de download. Última conclusão OneDrive permanece desconhecida.

Figma recuperado no Safari autenticado e Remix do proprietário confirmado: Make `kd36an23RU8hgKDxF55sTR`. Preview original da autora inspecionado, contrato/tokens/screenshots em `docs/design/`. Sem sidebar no original; respeitada composição header/quatro resumos/grid2 colunas.10 medidas selecionadas iguais, sem alegar pixel-perfect global. MCP desktop3845 responde, mas não entrega layers/frames de Make.

Build estático e6 testes frontend +5 testes observer aprovados, smoke browser desktop/mobile integrado200. n8n pré/pós raiz/health200, container/PIDs/hashes preservados. Nenhum DNS/Nginx/serviço da VPS alterado. Templates futuros, DNS exato, autenticação/TLS e rollback documentados no roadmap principal e `ops/study-hub/web/README.md`. Publicação e biblioteca continuam próximas fases, não entregues por este sprint.

## Recuperação operacional do MVP — 18/11/2026

- **Transcrição:** em 12/11, três objetos distintos retornaram 585 bytes em cada tentativa do `rclone`, em destinos novos, e abriram o disjuntor. A causa específica da resposta do transporte não ficou registrada. Em 18/11, os três objetos originais passaram em tamanho, QuickXor e `ffprobe`. A revisão rejeitada passa a aguardar 24 h sem consumir tentativas nem bloquear outras aulas; falhas de autenticação e erros não reconhecidos continuam sujeitos ao disjuntor. O fingerprint antigo foi arquivado e removido sob lock. Modelo, checkpoints, Round Robin, QA e exclusões Inglês/Espanhol mantidos. Dos 84 jobs `done` históricos, 77 são das revisões atuais e 7 foram substituídos; não há reconciliação necessária.
- **Disco:** sob `videos.lock`, removidos somente 19 parciais obsoletos sem descritores abertos, com revisão sucessora verificada no OneDrive. Bytes livres antes/depois: 4.792.598.528 → 6.618.906.624; reserva calculada no momento: 5.097.523.696 bytes. O coletor descarta apenas parciais próprios recém-rejeitados após registrar a falha, preservando arquivos completos usados na retomada. Quatro arquivos sem prova suficiente para remoção e os dois snapshots SQLite históricos foram preservados.
- **Materiais:** falha de upload em 13/11 deixou um ciclo pendente que bloqueava as próximas execuções; a causa do upload original não foi preservada. O serviço recuperou o recibo sob os locks existentes, verificou o PDF de 1.321.024 bytes no OneDrive, indexou 201 páginas `text_only` uma única vez, avançou a rotação de 9 para 10 e limpou o staging. O timer voltou a aguardar o próximo ciclo. As 551 páginas bloqueadas para OCR não foram retrabalhadas.
- **Dashboard:** apresenta falha do serviço de materiais separadamente do timer, a última transcrição aprovada e alertas de espaço calculados com o espaço livre atual. O prazo da telemetria opcional preserva o dashboard básico sob o limite de CPU do observador; detalhes de ritmo/download/revisão podem ficar indisponíveis. Smoke: Study Hub HTTPS retorna o desafio Basic esperado (401 sem credenciais), observer interno retorna 200, n8n `/healthz` retorna 200 e os serviços Anki vNext permanecem ativos. Sem mudanças em autenticação, DNS, portas ou n8n.
- **Aceite ASR (21:02 UTC):** `fo_c7bae61ed53e1e65` v1 concluiu em `review` sob a política de QA existente. O mesmo worker, sem reinício e com o disjuntor fechado, iniciou a decodificação de `fo_edf66441311ee288` v1 como único job ativo. O dashboard reportou 77 revisões aprovadas, 35 em revisão, 2.750 na fila e 1 em processamento. O disco tinha 6.497.533.952 bytes livres durante o próximo job.

## Fechamento do sprint MVP — 20/11/2026

Cinco melhorias incrementais entregues, testadas e implantadas na VPS sem novos serviços, dependências ou mudanças em autenticação/DNS/portas/Nginx/n8n:

1. `f41b4c4` — Reavaliação automática limitada de reviews no loop do worker. Evidence-only: não decodifica, não baixa e não executa ASR; skip determinístico por SHA da entrada + versão da política QA; backoff de erro de 24 h e limite de 3 tentativas; preserva as exclusões Inglês/Espanhol e nunca toca no disjuntor. Resultados persistidos em `transcription_review_log`.
2. `33a2e14` — Snapshot horário de saúde operacional (`health_telemetry.py`, executado pelo `study-hub-storage.service`) e alertas de estado no dashboard: disjuntor, falha/parada/stall/ociosidade da transcrição, falha de materiais, OneDrive desatualizada ou com falha, reserva baixa, risco de crescimento e deferrals persistentes. Contagens de review por severidade sobre o total de artefatos atuais (não a lista truncada). Observações desconhecidas permanecem null; alertas são de estado corrente, não fluxo de eventos.
3. `614ac34` — Uma passada de review limitada na inicialização do worker, após `recover()`.
4. `5a61883` — Telemetria de pipeline dentro do orçamento do observador: cache horário de sumários por artefato (`telemetry/pipeline-artifacts.json`, identidade tamanho+mtime, idade máxima 4.500 s, fallback para parse completo), produzido por `pipeline_telemetry.py --refresh-cache` no mesmo serviço horário. `pace`, `downloads`, `review_counts` e `reassessment` voltaram a ser publicados no dashboard.
5. `e328a69` — Varredura conservadora de parciais de vídeo abandonados de revisões não atuais (`video_runtime.py`), preservando as regras existentes de evidência e retenção.

### Verificação local e de implantação (20/11)

- Testes direcionados: FO 658 aprovados; telemetria pipeline/health/storage 27; observer/production 15; frontend 15 (vitest); `tsc --noEmit` limpo.
- SHA-256 dos seis arquivos implantados (`worker.py`, `video_runtime.py`, `pipeline_telemetry.py`, `health_telemetry.py`, `observer.py`, `production.py`) idênticos entre o HEAD local e a VPS. Unidade de storage instalada com as três ExecStart (storage, health, refresh-cache); cache de artefatos presente e atualizado.
- Frontend publicado: release `5a61883-20261120073239` (o commit `e328a69` é apenas backend).

### Estado de produção verificado — 20/11 ~21h15 UTC

- **Transcrição:** worker novo (PID 797393 desde 07:47:42 UTC, NRestarts=0) com `whisper-cli` ativo; disjuntor fechado; 1 lease. Passada de review na inicialização (07:47:46) e passadas periódicas do loop registradas no journal. Jobs: 111 done, 2.896 queued, 53 review, 1 leased, 752 superseded. Projeção de versões atuais no dashboard (21:12 UTC): 104 done, 2.715 queued, 50 review, 1 em processamento.
- **Reavaliação automática conservadora:** 14 registros em `transcription_review_log` (14 aulas distintas), todos `outcome=review`, política QA v4, `attempts=1`; 0 validadas, 0 erros. Nenhum review foi publicado sem evidência e a política QA não foi alterada. Os 49 reviews graves permanecem bloqueados.
- **Reviews projetados:** 50 artefatos atuais — 49 graves, 1 desconhecida.
- **Ritmo (observação 20/11):** 152 amostras comparáveis; mediana ~2,64× a duração do áudio; 12 aulas e ~4,6 h de áudio nas últimas 24 h; ETA ~154 dias (faixa 147–161 dias) para o áudio ativo restante — estimativa por throughput, não prazo; 30 jobs com duração desconhecida.
- **Downloads:** 2.996 fontes verificadas (~439 GB verificados); recibos de estado final, sem progressão em tempo real.
- **Saúde (recibo 20:33 UTC):** `alerts=[]`, materiais `success`, `pdf_sync` e `transcript_sync` verificados, OneDrive ~6 min, 1 deferral ativo, 0 persistentes, crescimento ~-165 MB/dia.
- **Disco (21:14 UTC):** 6.634.176.512 bytes livres (~6,2 GiB) > reserva de 5.097.523.696 bytes (~4,75 GiB).
- **Timers:** catálogo, materiais, vídeos (hourly), índice, OneDrive, OCR e storage ativos; últimos ciclos dos coletores com `Result=success`.
- **Endpoints:** HTTPS sem credenciais retorna o desafio Basic esperado (401); `GET /api/dashboard` autenticado com a credencial vigente retorna 200 (21:12 UTC), sem rotação nem mudança de configuração; observer interno 200; n8n `/healthz` 200.

### Limitações remanescentes do MVP

- 49 reviews graves seguem bloqueadas (repetição sistemática, timestamps inválidos, contradições acústicas). A reavaliação evidence-only não pode aprová-las sem nova evidência; a verificação acústica focal humana continua pendente.
- PDFs: 545 páginas bloqueadas no baseline 07/11 (523 OCR-review, 20 blocked, 1 empty, 1 pending) aguardam revisão visual; preservação integral de fórmulas/diagramas não comprovada. Nenhuma página é liberada por regra.
- Instrumentação de bytes/velocidade de download em tempo real ausente; série temporal de 7 dias pendente.
- Reconciliação por ID entre fontes pending e deferrals históricos (14 vs 13) ainda aberta; snapshots SQLite históricos e janelas ASR de validação aguardam classificação/arquivamento.
- Margem de disco estreita (~6,2 GiB livres vs reserva ~4,75 GiB); crescimento atual negativo, mas a retenção de temporários precisa de monitoramento contínuo.
- O MVP da Biblioteca/Aula (M2) foi publicado no mesmo host; M3 (PDFs/Busca) e M4 (Anki) seguem pendentes.

## Fechamento — recuperação de metadados e reviews + inventário completo (21/11)

Missão autônoma de correção de metadados e recuperação conservadora de reviews, seguida de inventário estruturado completo. Escopo restrito a qualidade de dados; nenhuma feature nova de UI.

### Metadados (Priority A) — commit `e65926f`

- **Causas-raiz:** (1) a Biblioteca mascarava todo título contendo `/` — 381 títulos acadêmicos legítimos (intervalos de ano `2023/2024` e termos `oxidação/redução`, `Realismo/Naturalismo`); (2) objetos OneDrive em caminhos legacy criavam identidades fallback `remote:` duplicadas de aulas portal já presentes, com subject/module/title derivados de pastas privadas.
- **Correção:** `library.py` permite uma barra acadêmica em títulos (mantém máscara estrita para subject/front/module e fragmentos path-like); `metadata_recovery.py` reconcilia deterministicamente cada fallback remoto a um canonical portal único (source_ref + título, tiers exact/year/separator), retirando duplicatas desprotegidas e backfilling das protegidas; `ingest.py` reaplica metadados canônicos a cada sync; `store.py` preserva metadados verificados não-vazios em syncs não-autoritativos.
- **Aplicação production (sob index.lock, transacional, preimage+ledger):** 46 fallbacks resolvidos, 0 ambíguos → **38 retirados, 8 backfilled** (7 com transcrição validada + 1 em review). Presentes: 3065 → **3027** (3019 portal + 8 aliases protegidos).
- **Verificação:** projeção da Biblioteca com **0** subject/module/title mascarados; 381 títulos com barra visíveis; aliases protegidos com nomes/hierarquia canônicos e agrupados no curso canonical; nenhum vazamento (onedrive:/https:///.mp4/produto-pacote). **Sobrevive à sincronização:** ciclo de ingest com `renamed=0, created=0, missing=0`; retirados permanecem present=0.

### Reviews de transcrição (Priority B) — commit `61572cd`

- **Auditoria:** 58 jobs review (53 aulas) no início; bloqueios `ngram_repetition`, `token_repetition`, `duplicate_segment`, `bad_timestamp`, `acoustic_repetition_unconfirmed`, `text_during_measured_silence`.
- **Recuperação evidence-bound:** o whisper.cpp preenche a última linha do chunk final até ~start+30s, ultrapassando a duração ffprobe → `bad_timestamp` sintético. `normalize_final_padding` clamp apenas o end do segmento final ao bound de áudio provado (cópias, identidade verificada nos originais, texto intacto, fail-closed se re-stitch inconsistente); flags `bad_timestamp` resolvidas viram observação `timestamp_correction` documentada. **5 aulas bloqueadas só por isso foram validadas** (done 117→122): `fo_a32f71f7cfab8eb4`, `fo_40f898e1a4ad480e`, `fo_349df4e4f5027e2f`, `fo_197613d80e6e04fd`, `fo_f731f5eeb1d14ea8`. Originais imutáveis; recibos qa-v5 com SHA do input.
- **QA preservada:** `QA_POLICY_VERSION` 4→5 sinaliza mudança de lógica de processamento (thresholds de `classify_qa` inalterados); review_log SHA+política evita reavaliação indefinida de evidência idêntica.
- **Retidos com razão precisa (50):** 11 repetições isoladas já com `acoustic_repetition_unconfirmed` (checagem acústica anterior não confirmou fala genuína — reexecutar janelas idênticas daria resultado idêntico); 39 loops sistemáticos de decoder / alucinações em silêncio medida (exigem re-decode completo, fora de escopo). Nenhuma aprovação forçada; nenhuma repetição genuína removida.

### Plugin (Priority B5)

- `GET /fo/transcripts/{id}` das aulas recuperadas: 200, segmentos com end clampado, `qa.passed=true`, sem vazamento. `GET /fo/lessons/{id}` dos aliases backfilled: metadados canônicos. Busca `q=cinemática` retorna aula recuperada. **115 transcrições validadas atuais disponíveis**; browse exclui retirados; gate `TRANSCRIPTION_ENABLED=true` verificado via API.

### Inventário completo (tarefa queued) — `docs/research/exports/federal-online/`

- `lessons-current.csv` + `lessons-current.jsonl`: **3027 aulas canônicas atuais** (IDs únicos, == SQLite present=1, sem amostragem). `lessons-historical-and-aliases.csv`: **371** (38 retire_alias com mapeamento canonical, 277 fallback remoto histórico, 56 ausentes do catálogo). `catalog-summary.md`: índice hierárquico Curso→Disciplina→Frente→Módulo→Aula + métricas + validação.
- **9 cursos canônicos, 102 disciplinas, 140 módulos**; 115 validadas; 0 metadados incompletos; 2881 com ordem verificável (`ordem` do catálogo); 22 sem fonte de vídeo verificada; 159 aulas em Inglês/Espanhol (excluídas). Materiais PDF (172) são de nível disciplina, sem vínculo por aula → `pdf_count=null`. Nenhum caminho privado/URL assinada/credencial exportado; course_ids baseados em URL neutralizados para slug.

### Estado de produção verificado — 21/11

- **Worker:** ativo (PID 2011009 após restart controlado), 1 lease novo, job interrompido re-enfileirado com chunks duráveis preservados. Jobs: 122 done, 2852 queued, 50 review, 1 processing, 808 superseded.
- **Saúde:** `study-hub-fo-api`, `study-hub-observer` ativos; Anki vNext (api/mcp/mcp-tunnel/sync) ativos; n8n (docker) Up 6 days.
- **Disco:** ~6,20 GiB livres > reserva de 4 GiB.
- **Testes:** 679 aprovados na passada de integração focada (FO + observer); 3 falhas apenas ambientais (disco local da Mac < reserva; módulos não tocados pela missão). SHA-256 dos arquivos implantados idênticos ao HEAD.
- **Commits pushed:** `e65926f` (metadados), `61572cd` (timestamps) em `origin/feat/study-hub-migration`.

### Limitações remanescentes

- 50 reviews exigem nova evidência acústica (parâmetros de decode distintos ou re-transcrição focal autorizada); não recuperáveis com evidência inalterada.
- 22 aulas atuais sem fonte de vídeo verificada; 146 sem ordem de catálogo verificável.
- PDFs de nível disciplina não vinculados por aula; revisão visual de páginas OCR segue pendente (baseline 07/11).
- `get_lesson` por ID direto ainda retorna registros present=0 (comportamento pré-existente da API; excluídos de browse/busca); nenhum vazamento nas aulas recuperadas.

## Piloto de revisão acústica Parakeet — 22/11/2026 UTC

- **Validado:** Parakeet TDT v3 pt-BR INT8 + Silero no Oracle ARM64, CPU-only (`onnx-asr` 0.11.0, ORT 1.24.4), runtime isolado e ~856 MiB instalados. Smoke de fala sintética PT-BR: 4,069 s de áudio, 3,011 s de VAD + ASR, 1,055 GiB de RSS de pico. Não mede precisão ou custo em aulas reais.
- **Bloqueado em produção:** o Whisper legado detém `transcription.lock` durante todo o loop, inclusive enquanto dorme. O handoff cooperativo foi testado no Oracle com locks descartáveis, sem intervenção no Whisper em execução. O código não foi carregado pelo processo vivo. A troca deve ocorrer somente em uma janela autorizada com o processo anterior já quiescido, sem decoder/lease ativo e preservando checkpoints. Nenhum serviço/timer contínuo foi ativado.
- **Coorte:** os cinco artefatos atuais e suas fontes foram conferidos; nenhuma janela real foi decodificada. 0 recuperadas, 5 mantidas em revisão, sem correção/publicação e sem mudança de QA. Nenhum caso de timestamp já recuperado foi reaberto. Inglês/Espanhol excluídos. Fila: 55 registros em review, 50 atuais e elegíveis após excluir os dois idiomas.
- **Capacidade:** 164.374.413.312 B livres no smoke, contra reserva operacional de 5.097.523.696 B (4 GiB + maior fonte + 100 MiB), além de 1 GiB extra e orçamento temporário exigidos pelo reviewer.

| Aula/revisão | Bloqueio atual | Janelas planejadas (s, não executadas) |
|---|---|---|
| `fo_86307c2dd5ba3e22` v2 — Biologia | Repetição sem confirmação acústica, potencialmente legítima | 661,84–670,00 |
| `fo_2f7972942ef5c195` v1 — História | Repetição isolada sem confirmação acústica | 1488,26–1496,76 |
| `fo_409adc43759b2c92` v1 — Português | Loop de n-gramas/tokens | 1332,10–1340,22; 2056,80–2062,80; 2056,80–2082,80; 2076,80–2092,80 |
| `fo_1d3cbdf905d6c3f9` v1 — Filosofia | Texto durante silêncio medido | 1612,70–1617,55 |
| `fo_d6edf80d9016f394` v1 — Redação | Repetição de tokens e texto durante silêncio medido | 1741,64–1753,72; 2015,40–2021,40; 2178,20–2184,68 |

Próximo aceite: executar as cinco revisões manuais, uma de cada vez no handoff
validado; medir recursos por aula, adjudicar a evidência acústica e preservar as
transcrições originais. Só considerar correção versionada pelo QA existente ou
automação contínua após esse aceite. Runbook:
`federal-online/transcription/parakeet-runtime/README.md`.

### Retomada do cutover — 22/11/2026 UTC

- A interrupção da sessão de operação não encerrou o observador de cutover. Foi
  confirmado um único observador remoto, ainda dentro do limite de 150 min, e
  nenhum segundo observador foi iniciado. A instalação aguarda a primeira
  fronteira comprovada entre tarefas; um decoder ativo ou um lease impede a troca.
- Na retomada, o Whisper ainda rodava com o código legado, zero reinícios e
  progresso persistido de 55,3% em `fo_ffc2128800c4dd37` v1 (janela 3 de 4).
  Dois checkpoints v2 da fonte ativa foram lidos e conferidos por SHA-256. Nenhum
  lease, checkpoint, lock ou gate foi alterado na retomada.
- A API FO registrava 126 transcrições atuais validadas e 55 jobs em revisão.
  As cinco revisões piloto ainda estavam sem recibos acústicos, ocultas no
  Plugin (HTTP 404) e sem aprovação ou publicação. Anki e n8n responderam
  HTTP 200; a interface Study Hub retornou o desafio de autenticação esperado.

### Retomada após desligamento do Mac — 22/11/2026, 01:43 UTC

- Os observadores vinculados ao SSH já tinham saído. O job anterior,
  `fo_ffc2128800c4dd37` v1, terminou com quatro checkpoints; os dois hashes
  anotados antes da interrupção permaneceram idênticos. O Whisper legado
  continuava no PID 2011009, com zero reinícios, decodificando o primeiro de
  quatro blocos de `fo_ab7589742bc156fd` v3. Nenhuma fronteira segura tinha sido
  observada: nenhum processo Whisper, lease ou lock foi interrompido.
- O runtime ARM64 existente passou na verificação dos seis arquivos e de todos
  os pins, sem reinstalação ou inferência adicional. As revisões atuais, os
  hashes dos originais e as respectivas reavaliações QA v5 da coorte também
  passaram na pré-verificação somente leitura.
- O Oracle assumiu a espera em duas unidades systemd transitórias, sem timer
  ou reinício automático: `study-hub-fo-parakeet-cutover` (observador único,
  janela de 180 min) e `study-hub-fo-parakeet-cohort` (limite total de 14 h).
  A segunda aguarda prova do cutover e um lease real do novo líder. Admite
  somente os cinco IDs e versões acima, em ordem e uma vez cada, e encerra se
  faltar recibo acústico privado ou evidência de que o Whisper retomou. Cada
  inferência usa os limites já descritos no runbook e não publica.
- Na retomada: 0 de 5 aulas revisadas com áudio,
  0 recuperadas, 5 ainda em review e HTTP 404 no endpoint de transcrição.
  Espaço livre: 164.355.276.800 B; reserva Whisper: 5.097.523.696 B.
  Nenhum serviço de revisão contínua está habilitado. O aceite continua
  condicionado aos recibos reais e à adjudicação da evidência.

### Cutover imediato autorizado — 22/11/2026 UTC

- Os dois controladores de espera foram retirados. O systemd encerrou o
  Whisper legado (PID 2011009) e sua árvore. `fo_ab7589742bc156fd` v3 voltou
  para `queued` com o lease removido por transação e sem contabilizar falha.
  Os checkpoints duráveis e os hashes foram preservados; a confirmação está
  no recibo privado `immediate-recovery.json`, ao lado do backup legado.
- O Whisper cooperativo de `06981f9` está ativo e habilitado no boot. O PID
  2734583 retomou a publicação normal (`fo_250074bc979134a1` v4 validada) e
  iniciou nova decodificação real. O controlador único da coorte
  `study-hub-fo-parakeet-fixed-pilot` aguarda a primeira fronteira do job do
  processo novo. Na verificação inicial: 0/5 revisões reais, 0 recuperadas e
  cinco HTTP 404 no endpoint de transcrição.
- O timer e serviço de evidência ficaram preparados, não habilitados. A
  sessão systemd validou a notificação de posse do turno, o limite de tempo
  após a notificação, o disparo por timer e a ausência de reinício imediato.
  O serviço só pode ser habilitado após evidência útil em áudio real, prova
  de alternância com retomada do Whisper e verificação de QA e Plugin. Ele
  não aprova transcrições; os limites e o rollback estão no runbook.

### Sprint de transcrição e revisão acústica — 22/11/2026 UTC

- **0 — Auditoria verificada.** Às 17:46 UTC: 3.030 aulas atuais, 135
  transcrições atuais validadas, 2.829 jobs atuais em fila (2.639 elegíveis),
  um lease e 56 reviews atuais. Três outros reviews eram de revisões
  históricas. Nenhum elegível sem job, nenhum lease vencido, 22 aulas sem
  fonte atual disponível (nove sem registro e 13 marcadas indisponíveis,
  nenhuma em disciplina excluída) e aproximadamente 153 GiB livres. O runtime ARM64
  passou na verificação dos seis arquivos e dos pins, sem reinstalação.
- **1 — Alternância verificada em produção.** Cutover do worker `49e6303`
  refileirou somente o lease interrompido e retomou checkpoints verificados.
  Às 18:10:42, o revisor 3427886 pediu o decoder enquanto o Whisper 3402978
  decodificava com o filho 3426725. Às 18:12:00 (78,016 s), adquiriu o lock
  com o filho anterior encerrado e o mesmo lease no checkpoint 1,0. Às
  18:12:38, liberou o lock; o mesmo Whisper retomou com o filho 3429295.
  Em outra fronteira longa, o pedido esperou 1.465 s; o teste detectou e
  corrigiu uma dependência antiga no VPS antes de repetir a prova com sucesso.
- **2 — Piloto parcial.** Biologia v2 (`fo_86307c2dd5ba3e22`) gerou recibo
  privado, imutável e vinculado ao SHA da fonte, com 8,16 s de áudio. Houve
  fala detectada, mas a comparação foi inconclusiva e manteve o bloqueio.
  ASR: 2,90 s; VAD: 0,12 s; CPU total: 9,17 s; tempo ativo: 37,20 s;
  RSS de pico do processo: 1.139.900 KiB; scratch: 186.635.635 B. História v1
  (`fo_2f7972942ef5c195`) foi processada pelo timer: 8,50 s de áudio,
  3,07 s ASR, 0,10 s VAD, 12,83 s CPU, 28,60 s ativos e RSS de pico de
  1.205.244 KiB. Comparação inconclusiva; bloqueio mantido. As revisões
  de Português, Filosofia e Redação estão elegíveis e priorizadas pelo timer.
- **3 — Candidato de correção implementado, publicação bloqueada.** Para
  duplicação exata na sobreposição de blocos, o revisor pode registrar a
  proveniência, o hash do PCM e o resultado projetado de QA após remover
  exatamente uma linha. O candidato não publica: requer escuta independente
  que descarte repetição legítima. Silêncio medido ou acordo entre modelos,
  isoladamente, não liberam conteúdo. Nenhuma aprovação acústica nova.
- **4 — Coleta contínua ativada, sem publicação.** Serviço e timer versionados
  foram instalados após a prova real e o teste de QA do Plugin. Timer ativo e
  habilitado no boot; um job por turno, 15 min após a saída, espera de até 48
  min, execução de até cinco min, 0,5 OCPU, 3 GiB e sem swap. A primeira
  execução autônoma (PID 3436304) iniciou às 18:20:52, adquiriu o decoder
  às 18:37:25 (980,189 s desde o pedido), registrou recibo e terminou às
  18:37:54 com status 0; o Whisper retomou com o filho 3448892. A próxima
  ativação foi agendada pelo systemd. Recuperação por reboot configurada,
  sem teste com reboot real. Rollback apenas do revisor no runbook.
- **5 — Triagem de estado concluída, adjudicação parcial.** Às 18:41 UTC:
  60 jobs em review para 57 aulas (57 atuais, três históricos); 51 aguardavam
  áudio, dois excediam o orçamento de janelas, dois excluídos por disciplina,
  dois inconclusivos com evidência. Motivos QA podem coexistir e não são prova
  de alucinação. Não houve transcrição acústica aprovada nem review removido
  somente para baixar a contagem.
- **6 — Verificação da fila, API e Plugin.** O worker avançou para 136
  transcrições atuais validadas e 2.637 jobs elegíveis em fila (2.827 no
  total). Inglês/Espanhol preservados. Após o cutover, a API retornou
  200 em 136/136 aprovadas e 404 em 57/57 reviews; a auditoria inicial
  confirmou 46.184 segmentos iguais aos artefatos. Oito aprovadas, oito
  reviews e oito buscas focadas foram verificados no MCP real.
  Buscas dirigidas preservaram citações; buscas amplas têm limite de 200.
  Três finais dentro da tolerância de QA (+1 s) e sobreposições já permitidas
  não justificam mudar a política nem retranscrever o acervo.
- **7 — Observabilidade parcial.** Monitor CLI existente mostra fila,
  revisões, recibos, espera média, CPU/RAM, reserva e últimos sucessos.
  `fo_monitor.py --check` sinaliza falhas objetivas sem texto de aulas nem
  alertas por espera normal de um turno; não foi adicionado um novo stack.
  Telemetria no VPS agora exclui reviews de revisões históricas do total atual;
  a amostra de 184 jobs comparáveis mediu 2,6507 s de processamento por
  segundo de áudio; 13 artefatos aprovados somaram 19.740 s de áudio nas
  últimas 24 h. Séries sustentadas do revisor e encaminhamento externo dos
  alertas ainda pendentes.
- **8 — Release.** Runbook e Notion atualizados; branch publicada. Após a
  primeira execução do timer, o worker `c1272a3` foi carregado (PID 3451204).
  O primeiro stop encontrou o flock ainda em liberação e reiniciou a versão
  anterior com checkpoint preservado. Uma única nova tentativa aguardou a
  liberação, verificou a reentrada do lease interrompido sem nova cobrança e
  reiniciou com um único decoder; o timer seguiu habilitado. A proteção do
  líder cobre subprocessos de scratch e solta o decoder antes de aguardar
  um lock externo de publicação. Sem mudanças em serviços não relacionados.

**22/11/2026 — Transferência do revisor e publicação verificadas no VPS.**
- Três falhas antigas foram reproduzidas: o rclone encerrou com código 8
  usando o tamanho exato da fonte como limite HARD. Com 1 MiB de margem,
  as três fontes passaram na conferência de tamanho e SHA-256 e nos recortes
  FFmpeg. O revisor recebeu a correção `6bf717f` sem reiniciar o Whisper.
  Falhas de mídia agora indicam etapa e motivo sem expor argumentos ou stderr;
  o orçamento de tentativas foi mantido. `c248555` desliga o access log HTTP
  da API para não registrar texto de buscas no journal.
- Na auditoria: 139 transcrições atuais validadas, 2.824 jobs na fila
  (13 sem fonte elegível), 57 aulas atuais em revisão e 3 jobs históricos em
  revisão. O journal confirmou cinco revisões automáticas com recibo e
  retomada do Whisper após a entrega do decoder. A cadência e os limites
  do timer foram mantidos.
- API FO e MCP reais entregaram 990 segmentos de três aprovações, com
  metadados, revisão atual, busca e citações conferidos com os artefatos.
  Uma aprovação nova apareceu sem deploy; três aulas rejeitadas não foram
  expostas. A nova política de log foi conferida com uma busca de teste.
- Seis aulas analisadas acusticamente permaneciam inconclusivas; nenhuma
  recuperação publicada. O candidato de sobreposição com QA favorável
  ainda exige escuta independente. A normalização de fim da QA v5 corrigiu
  o timestamp em cinco amostras reais sem mudar texto, mas outros motivos
  de rejeição persistiram. Sem mudança no Whisper ou na política de QA.


---

## Histórico — propostas anteriores ao MVP de transcrição FO (22/11/2026)

**Substituído pela decisão vigente no topo deste documento.** Não executar alternativas, benchmarks ou instruções de revisão acústica deste registro histórico.

### Diagnóstico observado (VPS 22/11, ~22h51 UTC)

- 3.030 aulas atuais; **139 transcrições atuais validadas** (4,6%); 2.824 jobs na fila, dos quais 2.811 têm fonte elegível e 13 não; um lease e 60 jobs em review (57 aulas atuais + três registros históricos).
- Últimas 24h no journal Whisper: **13 eventos validated e sete review**, 20 aulas processadas nessa janela. O ritmo de um único dia sugere ordem de grandeza de **~141 dias para primeira passagem nos 2.824 jobs**, **não** ETA confiável, porque duração das aulas, fila e carga variam.
- Journal acústico: dez pedidos de turno, nove aquisições, cinco eventos review_retained e quatro falhas; esperas entre ~376 e ~1.394 s por turno adquirido. Seis aulas distintas possuem evidência, **zero correções acústicas publicadas**. Código remoto contém o patch 6bf717f, mas o primeiro ciclo inteiramente pós-patch ainda não fora confirmado: uma falha em invocação iniciada antes do patch não comprova regressão do código novo.
- Whisper, API FO, Anki vNext e timer de revisão ativos na inspeção; serviço de revisão pode aparecer activating enquanto espera checkpoint. Plugin já entregou 990 segmentos de três aulas validadas e isolou três rejeições. **QA automatizado não mede WER nem fidelidade lexical real.**

### Avaliação das alternativas

| Opção | Decisão proposta | Justificativa |
| --- | --- | --- |
| Whisper large-v3 + QA + API/Plugin | **Manter como núcleo** | Publicação e isolamento comprovados |
| Silero VAD | **Aplicação focal** | Identifica silêncio suspeito; não prova o conteúdo falado |
| Parakeet INT8 | **Auxiliar de evidência, não requisito para publicação** | Nenhuma recuperação em seis casos; alto custo de turno |
| Correção determinística de estrutura/timestamps | **Priorizar se verificada sem mudar fala** | Menor risco; padding final já possui normalização comprovada |
| Retranscrição focal Whisper com parâmetros alternativos | **Experimento pequeno** | Potencial de recuperar trechos sem outro modelo, mas não fornece ground truth |
| Modelo Whisper mais rápido (ex.: large-v3-turbo) | **Benchmark A/B condicionado a qualidade** | Pode acelerar a fila; não presumir equivalência acadêmica |
| Segundo ASR integral em todas as aulas, nova fila ou dashboard | **Não implementar no MVP** | Custo/complexidade sem retorno demonstrado |
| Referência humana em amostras pequenas | **Prioridade alta** | Necessária para medir WER/CER, omissões e terminologia científica |

### Prioridades propostas para o próximo ciclo (planejamento, sem execução)

- [ ] **P0 — Qualidade de referência.** Amostrar pequenos trechos reais estratificados de aulas validadas e rejeitadas, com disciplinas, termos científicos, números, silêncio e repetições. Estabelecer transcrição humana correta para a amostra e protocolo de normalização; medir WER/CER, inserções, omissões, nomes e alinhamento temporal. QA-pass sozinho não comprova fidelidade.
- [ ] **P0 — Taxa sustentável.** Medir throughput por sete dias ou amostra equivalente, com áudio-hora/dia, aulas aprovadas/rejeitadas, CPU-hora/áudio-hora, tempo de espera Parakeet e falhas. Não produzir ETA definitiva com 24h de dados.
- [ ] **P1 — Benchmark A/B na VPS ARM64.** Comparar Whisper large-v3 atual com large-v3-turbo e/ou ajustes pequenos de VAD/decoding nos mesmos trechos referenciados; medir WER/CER, velocidade, alucinações e retenção de linguagem acadêmica. Migrar somente se houver ganho real sem degradação relevante.
- [ ] **P1 — Revisão proporcional ao benefício.** Separar QA falso positivo, timestamp mecânico, erro de stitching, loop e alucinação; tratar erros determinísticos primeiro, revisão acústica focal depois. Preservar repetições didáticas. Verificar um ciclo inteiramente pós-patch 6bf717f antes de declarar a falha corrigida. Se a revisão Parakeet continuar sem recuperações mensuráveis, considerar seu uso sob demanda.
- [ ] **P2 — Cobertura e publicação.** Recuperar as 13 fontes pendentes e outras lacunas reais; manter Whisper e publicação automática ao Plugin; bloquear apenas versões efetivamente não aprovadas e registrar motivo claro.

**Gates para decisão:** referência humana válida, benchmarks comparáveis no mesmo hardware, throughput melhor sem piora relevante de conteúdo acadêmico, QA inalterado e Plugin isolando rejeições. Se não houver ganho, preservar o pipeline atual.

**Fora de escopo:** novo dashboard, UI, banco/fila adicional, APIs pagas, ASR integral duplo, reprocessamento massivo de aulas validadas e novos modelos não justificados. Esta revisão não muda produção.
