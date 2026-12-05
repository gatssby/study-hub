# Study Hub

Dois domínios independentes: Anki GPT vNext (sync oficial, Service Collection, API v2, MCP e Plugin) e Federal Online (catálogo dinâmico, PDFs, vídeos, OneDrive, API de conteúdo e fila de transcrição).

Cronograma FO foi descontinuado e removido. Não executar procedimentos históricos que o recriam.

## Fronteiras

- `anki-vnext/`: mapa do domínio; pacotes em `services/anki-api-v2` e `services/anki-mcp-v2`, preservando imports/deploys estáveis.
- `apps/anki-gpt/gpt-knowledge`: Knowledge, Instructions e metodologias editoriais preservados.
- `federal-online/fo_hub`: banco FO, API somente leitura, fila e integração MCP.
- `federal-online/portal`: core operacional extraído da produção e descoberta dinâmica.
- `ops/study-hub`: units systemd e migração/preparação.
- `contracts`, `packages`, `tests`: contratos e verificações.

## Produção

Anki vNext permanece em `/home/ubuntu/anki-vnext`, sem mover coleção/mídia.
FO: código `/home/ubuntu/study-hub/federal-online`, estado `/home/ubuntu/study-hub-state/federal-online`, ambiente privado `/home/ubuntu/.config/study-hub`, venv `/home/ubuntu/study-hub-venv`.
API FO: `127.0.0.1:8780`, estado `/fo/sync-status`.

O repositório é público. Não versionar dados, PDFs, vídeos, sessões, credenciais ou URLs assinadas.
API Anki antiga na porta 8767 foi retirada. Arquivos locais legados com alterações anteriores não são apagados cegamente; pendências constam no relatório.

## Escopo do MVP

Somente quatro funções: coleta automática do Federal Online, transcrição contínua (Whisper large-v3, Round Robin compensatório pelo percentual de conclusão de cada disciplina, em ordem pedagógica), publicação automática das transcrições aprovadas para o Anki GPT vNext (API FO + MCP) e hub informativo em `study.gatssby.com.br`. Não é um LMS.

## Transcrição

Em produção desde 23/11/2026: um worker permanente (`study-hub-fo-transcription.service`), corpus `whisper_mvp_v1`, publicação automática após QA. Uma aula por disciplina por rodada; a aula interrompida retoma primeiro pelos checkpoints. Transcrição aprovada é reaproveitada só quando o original tem o mesmo SHA-256; streams/originais cuja duração diverge da aula em mais de 3 s são rejeitados. Runbook, histórico e decisões: `federal-online/transcription/ACTIVATION.md`. Roadmap: `docs/superpowers/plans/2026-11-07-study-hub-ui-roadmap.md`.
Histórico: até 22/11/2026 a transcrição ficava bloqueada (`TRANSCRIPTION_ENABLED=false`); pesquisa em `docs/research/2026-10-21-fo-asr-benchmark.md`.

## Verificação

FO: `python -m pytest federal-online/tests -q`, com dependências próprias.
Anki vNext: testes de `services/anki-api-v2` e `services/anki-mcp-v2` em seus ambientes.
Evidências: `docs/migration/2026-10-21/REPORT.md`.
