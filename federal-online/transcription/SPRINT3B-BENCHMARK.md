# Sprint 3B — gargalo e benchmark do Whisper na VPS (05/12/2026)

Escopo: o mesmo Whisper large-v3 FP16, os mesmos parâmetros de qualidade de produção, um worker. Sem troca de modelo, quantização, VAD ou novo ASR. Áudios, transcrições e resultados por clipe ficam privados em `/home/ubuntu/study-hub-bench/` (0700) e não são versionados.

## Host e runtime

- `oracle-vps`: Ampere Neoverse-N1 ARM64, 4 OCPUs, ~23,4 GiB RAM, sem swap, 143 GiB livres em `/`.
- whisper.cpp `231638a0717b7822784297e5980965ffcec05810`, Release `-O3`, GCC 13.3.0, `GGML_NATIVE=ON`, OpenMP, flags ARM nativas (NEON/dotprod/fp16). Modelo large-v3 FP16 inalterado.
- Produção (`fo_hub/worker.py:37`): `-l pt -t 3 -bs 5 -bo 5 -mc 0 -tp 0 -tpi 0 -nth 0.6 -et 2.4 -lpt -1 -ng -ojf -nf`, janelas de 600 s com 2 s de sobreposição; flash attention ligado por padrão no binário. Unit: `CPUQuota=300%`, `MemoryMax=12G`.

## Onde está o tempo

123 recibos do worker com inferência completa (≥ 600 s de áudio, sem reaproveitamento de checkpoint), medianas por segundo de áudio:

| Fase | Mediana | p90 |
|---|---|---|
| Download do original (OneDrive) | 0,0088 | 0,0153 |
| Inferência (FFmpeg + Whisper) | 2,7369 | 3,1180 |
| QA | 0,0003 | 0,0004 |
| Publicação | 0,0045 | 0,0077 |
| **Ponta a ponta (parede/áudio)** | **2,745** | |

A inferência é 99,4 % do tempo de parede. Download, QA, publicação e checkpoints são irrelevantes; não há o que otimizar em I/O. O teto de throughput é decodificação em CPU: ~8,3 h de áudio por dia.

## Benchmark

Harness `bench2.py` (privado): espera um checkpoint novo do job produtivo, para o worker (o lease é retomado pelos checkpoints), roda as configurações em sequência e reinicia o worker em `ExecStopPost`, mesmo em erro ou timeout. Unit transitória com `CPUQuota=400%`, `MemoryMax=12G`, `TasksMax=128`, `RuntimeMaxSec`, `UMask=0077`. Nunca há dois decoders ao mesmo tempo. WAV 16 kHz gerado pela mesma cadeia FFmpeg do worker. RTF = parede/áudio (menor é melhor).

**Screen 1** (clipes de Matemática, Física e Química; RTF médio): `base_t3` 3,74 · `base_t4` 3,96 · `lf_t3` (build LLAMAFILE) 3,49 · `lf_t4` 3,66 · `base_t3_nfa` (sem flash attention) 3,36 · `base_t3_greedy` 2,59.
- 4 threads é **mais lento** que 3 nos 4 OCPUs: o quarto núcleo atende o resto do sistema. Mantém-se 3.
- Greedy muda o parâmetro de qualidade (beam 5 → 1): fora do escopo.

**Screen 2** (mesmos clipes, mesma sessão):

| Config | RTF médio | vs base | Diferença de texto vs base* |
|---|---|---|---|
| `base_t3` (produção) | 3,161 | — | — |
| `blas_t3` (build OpenBLAS) | 2,958 | −6,4 % | 0,010 |
| `lf_t3_nfa` (LLAMAFILE, sem FA) | 2,685 | −15,1 % | 0,020 |
| `blas_t3_nfa` (OpenBLAS, sem FA) | 2,586 | −18,2 % | 0,016 |

\*Taxa de diferença de palavras contra a saída de produção, não WER: não há transcrição humana de referência. A maioria das diferenças é marcador oral e pontuação ("né?", "tá?"), mas há trocas de palavra ("tranquilinho" → "trunculinho"); nenhuma em números.

O baseline variou ~15 % entre sessões (3,74 × 3,16) com a produção parada nas duas: comparações valem só dentro da mesma sessão, com as configurações intercaladas.

**Finalistas** (`sprint3b-bench-final2`, 06:19–07:24 UTC; trechos de 180 s de Biologia, História e Português, disciplinas fora dos screens; configurações intercaladas; 9/9 execuções `rc=0`, `Result=success`; worker reiniciado sozinho e retomou a aula interrompida pelo checkpoint, `NRestarts=0`):

| Config | Bio | Hist | Port | Média | vs base |
|---|---|---|---|---|---|
| `base_t3` (produção) | 2,847 | 2,522 | 2,650 | 2,673 | — |
| `base_t3_nfa` | 2,494 | 2,256 | 2,372 | 2,374 | −11,2 % |
| `blas_t3_nfa` | 2,289 | 2,075 | 2,152 | 2,172 | −18,7 % |

## Decisão: nada implantado

- **O ganho é reprodutível** (−18,2 % e −18,7 % em duas sessões, seis disciplinas), mas **a mudança de texto vem de desligar o flash attention**, não do build: `blas_t3_nfa` e `base_t3_nfa` produzem texto idêntico palavra por palavra nos três trechos.
- **Desligar o flash attention altera conteúdo**, não só pontuação. Biologia ficou idêntica; Português teve 4 trocas de palavra; História teve 12, incluindo uma frase omitida ("ali na região sul") e "Mão de Ferro" → "manda e ferra". Sem referência humana não há como dizer qual saída está certa, mas é regressão plausível, e a regra da missão exige ausência de regressão de qualidade.
- **OpenBLAS com flash attention ligado** (`blas_t3`): −6,4 % numa única sessão, dentro da variação de ~15 % entre sessões. Não é ganho material comprovado.
- Trocar o runtime também mudaria a identidade dos checkpoints do job em andamento e misturaria duas saídas no mesmo corpus. Sem ganho limpo, não compensa.

Produção continua com o build e os parâmetros atuais. Para reabrir: transcrição humana de 3–5 trechos (≥ 3 min, incluindo História) e comparação de WER de `base_t3` contra `blas_t3_nfa`; se `-nfa` não piorar, o ganho é ~19 % de throughput (≈ 8,3 → ≈ 10 h de áudio/dia).

O build OpenBLAS (`build-blas/`) e o LLAMAFILE (`build-llamafile/`) ficam isolados em `/home/ubuntu/study-hub-bench/`; o binário de produção não foi tocado.
