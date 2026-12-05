# Sprint 3A — simulação do scheduler compensatório (05/12/2026 UTC)

Evidência de decisão, não de produção. Nenhuma inferência foi executada.

## Método

- Snapshot read-only da produção em 05/12/2026 00:48 UTC: tabelas do scheduler (`lessons`, fontes, jobs, bindings, deferrals, exclusões, transcripts sem segmentos). 6.431 jobs, 2.834 aulas atuais elegíveis em 14 disciplinas (Inglês e Espanhol excluídos).
- Cada cenário chama o `TranscriptionQueue.lease()` real sobre uma cópia do snapshot, 500 vezes. O RR atual roda o código de `35bf36d` (`git archive`); o compensatório roda o código do commit `6b1606e` com `STARVATION_PACE` variado.
- Cada lease é concluído na hora: aprovado, ou enviado a review para uma fração determinística das aulas (hash do `lesson_id`, mesmas aulas em todos os cenários). Dois cenários: 0 % e 40 % de review (54 reviews em 136 conclusões nos últimos 7 dias).
- Tempo: duração real da aula no catálogo × 2,88 s de parede por s de áudio (86.400 / 29.975 s de áudio por dia observados). Não modela falhas, indisponibilidade de fonte durante a janela, novas aulas nem reuso por SHA-256.
- Spread = maior − menor percentual de aprovadas entre as 14 disciplinas (denominador do snapshot); desvio-padrão dos percentuais (populacional). Intervalo sem atendimento = maior sequência de jobs (e horas) sem a disciplina ser escolhida enquanto ainda tinha aula executável. Spread inicial: 16,74 p.p.

## Resultado

O RR atual distribui o mesmo número de aulas por disciplina, então disciplinas pequenas disparam e grandes ficam para trás: o spread aumenta (16,7 → 50,2 p.p. em 500 jobs com reviews; → 91,5 sem). Menor percentual puro equilibra mais depressa, mas deixa História, Física e Geografia sem nenhuma aula por centenas de jobs (até 500 jobs / 618 h). A guarda proporcional limita essa espera; `P = 3` foi escolhido porque mantém a espera das líderes em ≈ 2 dias (37 jobs / 49–54 h) e ainda reduz o spread à metade dentro de 500 jobs mesmo com 40 % de review. `P = 4` e `P = 6` compensam um pouco mais depressa com esperas de 3–4 dias; `P = 2` não reduz o spread à metade em 500 jobs com reviews.

## Comparação com 40 % das aulas em review (taxa observada em 7 dias)

| Algoritmo | Jobs | Horas | Spread (p.p.) | Desvio-padrão (p.p.) | Maior intervalo (jobs / h) | Maior intervalo das líderes H/F/G (jobs / h) | Fatia das líderes | Metade do spread inicial |
|---|---:|---:|---:|---:|---|---|---:|---|
| RR atual | 50 | 58 | 16.89 | 5.09 | 13 / 16 (Biologia) | 13 / 15 | 18 % | não atingida |
|  | 100 | 107 | 17.07 | 5.09 | 13 / 16 (Biologia) | 13 / 15 | 21 % |  |
|  | 250 | 295 | 35.64 | 9.42 | 13 / 19 (Biologia) | 13 / 18 | 22 % |  |
|  | 500 | 594 | 50.22 | 16.67 | 13 / 19 (Biologia) | 13 / 18 | 22 % |  |
| Menor % puro | 50 | 70 | 14.83 | 4.74 | 50 / 70 (Filosofia) | 50 / 70 | 0 % | job 266 (~340 h) |
|  | 100 | 133 | 12.74 | 3.95 | 100 / 133 (Filosofia) | 100 / 133 | 0 % |  |
|  | 250 | 326 | 8.74 | 2.49 | 250 / 326 (Física) | 250 / 326 | 0 % |  |
|  | 500 | 618 | 2.84 | 0.94 | 500 / 618 (Geografia) | 500 / 618 | 6 % |  |
| Compensatório P=2 | 50 | 68 | 15.55 | 4.93 | 50 / 68 (Filosofia) | 25 / 35 | 10 % | não atingida |
|  | 100 | 125 | 14.30 | 4.50 | 92 / 115 (Ciências Básicas) | 25 / 35 | 13 % |  |
|  | 250 | 323 | 11.30 | 3.52 | 136 / 183 (Ciências Básicas) | 25 / 36 | 15 % |  |
|  | 500 | 593 | 8.87 | 2.40 | 141 / 183 (Ciências Básicas) | 25 / 36 | 15 % |  |
| Compensatório P=3 (escolhido) | 50 | 67 | 15.38 | 4.88 | 50 / 67 (Filosofia) | 37 / 49 | 6 % | job 354 (~423 h) |
|  | 100 | 128 | 13.61 | 4.23 | 90 / 115 (Ciências Básicas) | 37 / 49 | 8 % |  |
|  | 250 | 325 | 10.22 | 3.07 | 130 / 169 (Ciências Básicas) | 37 / 52 | 10 % |  |
|  | 500 | 594 | 6.48 | 1.66 | 134 / 169 (Ciências Básicas) | 37 / 52 | 10 % |  |
| Compensatório P=4 | 50 | 67 | 15.38 | 4.88 | 50 / 67 (Filosofia) | 49 / 67 | 6 % | job 317 (~384 h) |
|  | 100 | 128 | 13.49 | 4.21 | 100 / 128 (Filosofia) | 49 / 67 | 7 % |  |
|  | 250 | 322 | 10.17 | 2.98 | 126 / 168 (Ciências Básicas) | 49 / 67 | 8 % |  |
|  | 500 | 598 | 4.96 | 1.39 | 141 / 170 (Ciências Básicas) | 49 / 69 | 9 % |  |
| Compensatório P=6 | 50 | 69 | 14.96 | 4.80 | 50 / 69 (Filosofia) | 50 / 69 | 4 % | job 309 (~379 h) |
|  | 100 | 130 | 13.45 | 4.17 | 100 / 130 (Filosofia) | 73 / 92 | 5 % |  |
|  | 250 | 327 | 10.02 | 2.89 | 156 / 207 (Filosofia) | 73 / 104 | 5 % |  |
|  | 500 | 608 | 3.40 | 1.08 | 156 / 207 (Filosofia) | 73 / 104 | 7 % |  |

## Comparação sem reviews

| Algoritmo | Jobs | Horas | Spread (p.p.) | Desvio-padrão (p.p.) | Maior intervalo (jobs / h) | Maior intervalo das líderes H/F/G (jobs / h) | Fatia das líderes | Metade do spread inicial |
|---|---:|---:|---:|---:|---|---|---:|---|
| RR atual | 50 | 58 | 17.07 | 5.30 | 13 / 16 (Biologia) | 13 / 15 | 18 % | não atingida |
|  | 100 | 107 | 22.30 | 6.87 | 13 / 16 (Biologia) | 13 / 15 | 21 % |  |
|  | 250 | 295 | 57.94 | 16.13 | 13 / 19 (Biologia) | 13 / 18 | 22 % |  |
|  | 500 | 594 | 91.51 | 29.43 | 13 / 19 (Biologia) | 13 / 18 | 22 % |  |
| Menor % puro | 50 | 64 | 13.63 | 4.26 | 50 / 64 (Filosofia) | 50 / 64 | 0 % | job 147 (~202 h) |
|  | 100 | 136 | 10.94 | 3.25 | 100 / 136 (Física) | 100 / 136 | 0 % |  |
|  | 250 | 324 | 3.38 | 0.96 | 250 / 324 (Geografia) | 250 / 324 | 4 % |  |
|  | 500 | 622 | 1.69 | 0.50 | 336 / 415 (Geografia) | 336 / 415 | 18 % |  |
| Compensatório P=2 | 50 | 64 | 14.40 | 4.56 | 50 / 64 (Filosofia) | 25 / 34 | 10 % | job 266 (~338 h) |
|  | 100 | 130 | 12.81 | 4.00 | 63 / 81 (Ciências Básicas) | 25 / 34 | 13 % |  |
|  | 250 | 326 | 8.58 | 2.40 | 75 / 105 (Ciências Básicas) | 25 / 37 | 15 % |  |
|  | 500 | 619 | 2.43 | 0.74 | 86 / 106 (Ciências Básicas) | 25 / 39 | 18 % |  |
| Compensatório P=3 (escolhido) | 50 | 63 | 14.26 | 4.47 | 50 / 63 (Filosofia) | 37 / 49 | 6 % | job 209 (~277 h) |
|  | 100 | 133 | 12.12 | 3.69 | 79 / 103 (Filosofia) | 37 / 49 | 8 % |  |
|  | 250 | 318 | 6.63 | 1.74 | 79 / 103 (Filosofia) | 37 / 50 | 10 % |  |
|  | 500 | 622 | 1.69 | 0.50 | 92 / 112 (Ciências Básicas) | 37 / 54 | 18 % |  |
| Compensatório P=4 | 50 | 63 | 14.26 | 4.47 | 50 / 63 (Filosofia) | 49 / 63 | 6 % | job 183 (~249 h) |
|  | 100 | 133 | 12.08 | 3.65 | 97 / 131 (Filosofia) | 49 / 69 | 7 % |  |
|  | 250 | 318 | 5.98 | 1.53 | 97 / 131 (Filosofia) | 49 / 69 | 8 % |  |
|  | 500 | 622 | 1.69 | 0.50 | 97 / 131 (Filosofia) | 49 / 69 | 18 % |  |
| Compensatório P=6 | 50 | 65 | 13.75 | 4.34 | 50 / 65 (Filosofia) | 50 / 65 | 4 % | job 171 (~235 h) |
|  | 100 | 135 | 11.55 | 3.53 | 95 / 128 (Filosofia) | 73 / 97 | 5 % |  |
|  | 250 | 322 | 4.95 | 1.25 | 95 / 128 (Filosofia) | 73 / 103 | 6 % |  |
|  | 500 | 622 | 1.69 | 0.50 | 95 / 111 (Ciências Básicas) | 73 / 103 | 18 % |  |

## Distribuição projetada por disciplina (40 % review): aprovadas adicionadas e % final

| Disciplina | Início | RR 50 | RR 100 | RR 250 | RR 500 | P=3 50 | P=3 100 | P=3 250 | P=3 500 |
|---|---|---|---|---|---|---|---|---|---|
| Biologia | 6/367 (1.6 %) | +2 → 2.2 % | +4 → 2.7 % | +11 → 4.6 % | +21 → 7.4 % | +1 → 1.9 % | +7 → 3.5 % | +21 → 7.4 % | +44 → 13.6 % |
| Ciências Básicas | 0/29 (0.0 %) | +2 → 6.9 % | +3 → 10.3 % | +11 → 37.9 % | +16 → 55.2 % | +1 → 3.5 % | +2 → 6.9 % | +3 → 10.3 % | +4 → 13.8 % |
| Filosofia | 6/110 (5.5 %) | +2 → 7.3 % | +5 → 10.0 % | +8 → 12.7 % | +19 → 22.7 % | +0 → 5.5 % | +1 → 6.4 % | +3 → 8.2 % | +9 → 13.6 % |
| Física | 39/357 (10.9 %) | +2 → 11.5 % | +4 → 12.0 % | +10 → 13.7 % | +21 → 16.8 % | +0 → 10.9 % | +2 → 11.5 % | +5 → 12.3 % | +11 → 14.0 % |
| Geografia | 40/239 (16.7 %) | +2 → 17.6 % | +3 → 18.0 % | +11 → 21.3 % | +17 → 23.9 % | +1 → 17.1 % | +1 → 17.1 % | +2 → 17.6 % | +8 → 20.1 % |
| História | 49/363 (13.5 %) | +1 → 13.8 % | +3 → 14.3 % | +7 → 15.4 % | +19 → 18.7 % | +1 → 13.8 % | +1 → 13.8 % | +5 → 14.9 % | +8 → 15.7 % |
| Literatura | 1/69 (1.4 %) | +1 → 2.9 % | +4 → 7.2 % | +10 → 15.9 % | +20 → 30.4 % | +1 → 2.9 % | +2 → 4.3 % | +5 → 8.7 % | +9 → 14.5 % |
| Matemática | 1/436 (0.2 %) | +2 → 0.7 % | +3 → 0.9 % | +9 → 2.3 % | +21 → 5.0 % | +7 → 1.8 % | +15 → 3.7 % | +32 → 7.6 % | +59 → 13.8 % |
| Métodos de Estudo | 1/49 (2.0 %) | +2 → 6.1 % | +2 → 6.1 % | +8 → 18.4 % | +22 → 46.9 % | +0 → 2.0 % | +1 → 4.1 % | +3 → 8.2 % | +6 → 14.3 % |
| Português | 0/225 (0.0 %) | +3 → 1.3 % | +6 → 2.7 % | +13 → 5.8 % | +21 → 9.3 % | +4 → 1.8 % | +8 → 3.6 % | +17 → 7.6 % | +31 → 13.8 % |
| Química | 0/346 (0.0 %) | +4 → 1.2 % | +6 → 1.7 % | +15 → 4.3 % | +27 → 7.8 % | +7 → 2.0 % | +13 → 3.8 % | +26 → 7.5 % | +48 → 13.9 % |
| Redação | 0/81 (0.0 %) | +2 → 2.5 % | +3 → 3.7 % | +7 → 8.6 % | +16 → 19.8 % | +2 → 2.5 % | +3 → 3.7 % | +6 → 7.4 % | +12 → 14.8 % |
| Simulados | 0/38 (0.0 %) | +2 → 5.3 % | +3 → 7.9 % | +9 → 23.7 % | +21 → 55.3 % | +1 → 2.6 % | +2 → 5.3 % | +3 → 7.9 % | +6 → 15.8 % |
| Sociologia | 0/125 (0.0 %) | +1 → 0.8 % | +2 → 1.6 % | +6 → 4.8 % | +14 → 11.2 % | +3 → 2.4 % | +5 → 4.0 % | +10 → 8.0 % | +17 → 13.6 % |

Spread RR atual: 16.89 → 17.07 → 35.64 → 50.22 p.p.

Spread Compensatório P=3 (escolhido): 15.38 → 13.61 → 10.22 → 6.48 p.p.

## Distribuição projetada por disciplina (sem reviews): aprovadas adicionadas e % final

| Disciplina | Início | RR 50 | RR 100 | RR 250 | RR 500 | P=3 50 | P=3 100 | P=3 250 | P=3 500 |
|---|---|---|---|---|---|---|---|---|---|
| Biologia | 6/367 (1.6 %) | +4 → 2.7 % | +7 → 3.5 % | +18 → 6.5 % | +36 → 11.4 % | +5 → 3.0 % | +14 → 5.5 % | +41 → 12.8 % | +77 → 22.6 % |
| Ciências Básicas | 0/29 (0.0 %) | +4 → 13.8 % | +7 → 24.1 % | +18 → 62.1 % | +29 → 100.0 % | +1 → 3.5 % | +2 → 6.9 % | +4 → 13.8 % | +7 → 24.1 % |
| Filosofia | 6/110 (5.5 %) | +4 → 9.1 % | +7 → 11.8 % | +18 → 21.8 % | +36 → 38.2 % | +0 → 5.5 % | +1 → 6.4 % | +8 → 12.7 % | +19 → 22.7 % |
| Física | 39/357 (10.9 %) | +3 → 11.8 % | +7 → 12.9 % | +18 → 16.0 % | +36 → 21.0 % | +1 → 11.2 % | +3 → 11.8 % | +9 → 13.4 % | +42 → 22.7 % |
| Geografia | 40/239 (16.7 %) | +3 → 18.0 % | +7 → 19.7 % | +18 → 24.3 % | +36 → 31.8 % | +1 → 17.1 % | +2 → 17.6 % | +6 → 19.2 % | +14 → 22.6 % |
| História | 49/363 (13.5 %) | +3 → 14.3 % | +7 → 15.4 % | +18 → 18.5 % | +36 → 23.4 % | +1 → 13.8 % | +3 → 14.3 % | +9 → 16.0 % | +33 → 22.6 % |
| Literatura | 1/69 (1.4 %) | +3 → 5.8 % | +7 → 11.6 % | +18 → 27.5 % | +36 → 53.6 % | +1 → 2.9 % | +3 → 5.8 % | +8 → 13.0 % | +15 → 23.2 % |
| Matemática | 1/436 (0.2 %) | +3 → 0.9 % | +7 → 1.8 % | +17 → 4.1 % | +36 → 8.5 % | +12 → 3.0 % | +23 → 5.5 % | +54 → 12.6 % | +97 → 22.5 % |
| Métodos de Estudo | 1/49 (2.0 %) | +3 → 8.2 % | +7 → 16.3 % | +17 → 36.7 % | +36 → 75.5 % | +1 → 4.1 % | +2 → 6.1 % | +6 → 14.3 % | +10 → 22.4 % |
| Português | 0/225 (0.0 %) | +4 → 1.8 % | +8 → 3.6 % | +18 → 8.0 % | +37 → 16.4 % | +7 → 3.1 % | +13 → 5.8 % | +29 → 12.9 % | +51 → 22.7 % |
| Química | 0/346 (0.0 %) | +4 → 1.2 % | +8 → 2.3 % | +18 → 5.2 % | +37 → 10.7 % | +11 → 3.2 % | +19 → 5.5 % | +44 → 12.7 % | +78 → 22.5 % |
| Redação | 0/81 (0.0 %) | +4 → 4.9 % | +7 → 8.6 % | +18 → 22.2 % | +37 → 45.7 % | +3 → 3.7 % | +5 → 6.2 % | +11 → 13.6 % | +19 → 23.5 % |
| Simulados | 0/38 (0.0 %) | +4 → 10.5 % | +7 → 18.4 % | +18 → 47.4 % | +36 → 94.7 % | +2 → 5.3 % | +3 → 7.9 % | +5 → 13.2 % | +9 → 23.7 % |
| Sociologia | 0/125 (0.0 %) | +4 → 3.2 % | +7 → 5.6 % | +18 → 14.4 % | +36 → 28.8 % | +4 → 3.2 % | +7 → 5.6 % | +16 → 12.8 % | +29 → 23.2 % |

Spread RR atual: 17.07 → 22.30 → 57.94 → 91.51 p.p.

Spread Compensatório P=3 (escolhido): 14.26 → 12.12 → 6.63 → 1.69 p.p.
