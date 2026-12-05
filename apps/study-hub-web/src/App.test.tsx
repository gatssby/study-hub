import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { App } from './App';
import { Progress } from './components';

const snapshot = { observed_at: '2026-11-07T18:00:00Z', transcription: { done: 12, queued: 2999, review: 3, processing: 1, current_progress: 0.4 }, pdf: { materials: 174, pages: 8457, released: 7912, blocked: 545 }, video: { available_sources: 3001, indexed_objects: 2252, pending_sources: 14 }, services: { transcription: 'active', catalog: 'active', onedrive: 'active' }, storage: { free_bytes: 11811160064, total_bytes: 49392123904 }, onedrive: { state: 'unknown', last_observed_at: null }, transfer: { state: 'not_instrumented' } };
const load = () => Promise.resolve(snapshot);
afterEach(cleanup);

describe('Dashboard read-only', () => {
  it('uses concise sprint2 labels and keeps technical prose in advanced details', async () => {
    render(<App load={load} />);
    await screen.findByText('Transcrevendo');
    for (const label of ['Concluídas', 'Na fila', 'Revisão', 'Downloads']) {
      expect(screen.getByText(label)).toBeTruthy();
    }
    expect(screen.getByText('CC BY 4.0')).toBeTruthy();
    expect(screen.getByText(/Bytes e velocidade não instrumentados/).closest('details')).toBeTruthy();
    expect(screen.getByText(/Timer ativo não comprova/).closest('details')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /aprovar|reprocessar|excluir/i })).toBeNull();
  });
  it('renders observed counters, no invented download percentage, and accessible details', async () => {
    render(<App load={load} now={() => Date.parse('2026-11-07T18:00:10Z')} />);
    await screen.findByText('2.999');
    expect(screen.getByText('3.001 fontes disponíveis')).toBeTruthy();
    expect(screen.getByText('2.252 objetos no último índice')).toBeTruthy();
    expect(screen.getByText(/Bytes e velocidade não instrumentados/)).toBeTruthy();
    expect(screen.getByRole('progressbar', { name: 'Aula em transcrição' }).getAttribute('aria-valuenow')).toBe('40');
    await userEvent.click(screen.getByRole('button', { name: 'Detalhes de PDFs' }));
    expect(screen.getByText('545 páginas bloqueadas')).toBeTruthy();
    expect(screen.queryByText('Arjun Sharma')).toBeNull();
  });
  it('uses the observed active denominator, not archived or ignored jobs', async () => {
    render(<App load={async () => ({ ...snapshot, queue_scope: { active: 3020, archived: 519, ignored: 7 } })} />);
    await screen.findByText('3.020 no acervo ativo');
    await userEvent.click(screen.getByRole('button', { name: 'Detalhes de Transcrições' }));
    expect(screen.getByText(/Arquivados: 519/)).toBeTruthy();
    expect(screen.getByText(/Ignorados: 7/)).toBeTruthy();
  });
  it('shows loading then offline without falling back to sample data', async () => {
    let reject: (reason: Error) => void = () => {};
    render(<App load={() => new Promise((_, r) => { reject = r; })} />);
    expect(screen.getByText('Carregando observação…')).toBeTruthy();
    reject(new Error('private signed URL'));
    await screen.findByText('Sem conexão com o observador.');
    expect(screen.queryByText('private signed URL')).toBeNull();
    expect(screen.queryByText('2.999')).toBeNull();
  });
  it('marks old observations stale and unknown values unavailable, never zero', async () => {
    render(<App load={async () => ({ ...snapshot, transcription: { ...snapshot.transcription, done: null, current_progress: null } })} now={() => Date.parse('2026-11-07T19:00:00Z')} />);
    await screen.findByText(/Observação desatualizada/);
    expect(screen.queryByRole('progressbar', { name: 'Aula em transcrição' })).toBeNull();
    expect(screen.getAllByText('Indisponível').length).toBeGreaterThan(0);
  });
  it('retains the last timestamp and explicitly marks a failed refresh', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    const loader = vi.fn().mockResolvedValueOnce(snapshot).mockRejectedValue(new Error('down'));
    render(<App load={loader} now={() => Date.parse('2026-11-07T18:00:10Z')} />);
    await screen.findByText('2.999');
    await vi.advanceTimersByTimeAsync(20000);
    await waitFor(() => expect(screen.getByText(/Falha ao atualizar/)).toBeTruthy());
    expect(screen.getByText('2.999')).toBeTruthy();
    vi.useRealTimers();
  });
  it('shows inferred audio, approvals, recovery and ETA from the observed throughput', async () => {
    const throughput = { inferred_24h_s: 25856, inferred_7d_s: 210112, approved_24h: 8, approved_7d: 74, recovered_24h: 2, recovered_7d: 2, review_24h: 0, review_7d: 55, comparable_samples: 126, window_s: 604800, median_wall_per_audio: 2.759, audio_per_day_s: 30016, eta_seconds: 12342728 };
    render(<App load={async () => ({ ...snapshot, throughput, pace: { remaining_active_audio_s: 4287959, ignored_jobs: 178, excluded_disciplines: ['Ciências Básicas', 'Espanhol', 'Inglês', 'Métodos de Estudo', 'Simulados'] }, downloads: { verified: 2997, error: 5, unavailable: 3, other: 0, verified_bytes: 439403911772 }, reviews: [{ discipline: 'Química', severity: 'grave', reasons: { bad_timestamp: 2 }, intervals: [[2091, 2121]], state: 'review' }] })} />);
    await screen.findByText('7,2 h de áudio inferido em 24 h');
    expect(screen.getByText(/Fora da transcrição por decisão do proprietário: Ciências Básicas, Espanhol, Inglês, Métodos de Estudo, Simulados \(178 job\(s\) fora da previsão\)\./)).toBeTruthy();
    expect(screen.queryByText(/Inglês\/Espanhol fora da previsão/)).toBeNull();
    expect(screen.getByText('58,4 h em 7 dias')).toBeTruthy();
    expect(screen.getByText('8 aprovadas em 24 h (2 sem nova inferência)')).toBeTruthy();
    expect(screen.getByText('74 aprovadas em 7 dias (2 sem nova inferência) · 55 para revisão')).toBeTruthy();
    expect(screen.getByText(/8,3 h de áudio\/dia · 2,8× a duração por aula/)).toBeTruthy();
    expect(screen.getByText('ETA da fila: ~143 dias')).toBeTruthy();
    expect(screen.getByText('2.997 verificados')).toBeTruthy();
    expect(screen.getByText(/Química · grave · bad_timestamp ×2/)).toBeTruthy();
    expect(screen.getByText(/34:51–35:21/)).toBeTruthy();
  });
  it('splits approvals without inference into SHA-256 republication and checkpoint recovery', async () => {
    const throughput = { approved_24h: 74, recovered_24h: 64, republished_24h: 6, review_24h: 3 };
    render(<App load={async () => ({ ...snapshot, throughput })} />);
    await screen.findByText('74 aprovadas em 24 h (sem nova inferência: 6 por SHA-256, 58 por checkpoints) · 3 para revisão');
  });
  it('renders OneDrive epoch-second observation as a real date, not 1970', async () => {
    render(<App load={async () => ({ ...snapshot, onedrive: { state: 'active', last_observed_at: 1794082879, pdf_sync: 'verified', transcript_sync: 'verified' } })} />);
    await screen.findByText(/Conclusão: .*2026/);
    expect(screen.queryByText(/1970/)).toBeNull();
  });
  it('shows Study Hub usage, temporaries and Whisper reserve in the storage card', async () => {
    render(<App load={async () => ({ ...snapshot, storage: { ...snapshot.storage, study_hub_bytes: 2486953419, temp_bytes: 140361671, whisper_reserve_bytes: 5097523696, warning: null } })} />);
    await screen.findByText('2,3 GiB Study Hub');
    expect(screen.getByText('0,1 GiB temporários')).toBeTruthy();
    expect(screen.getByText('4,7 GiB reserva Whisper')).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });
  it('withholds ETA when samples are insufficient and surfaces a real storage warning', async () => {
    render(<App load={async () => ({ ...snapshot, throughput: { comparable_samples: 2, eta_seconds: null, audio_per_day_s: null }, storage: { ...snapshot.storage, warning: 'low_reserve' } })} />);
    await screen.findByText('ETA: sem amostra suficiente');
    expect(screen.getByText('Ritmo indisponível')).toBeTruthy();
    expect(screen.getByRole('alert').textContent).toMatch(/abaixo da reserva do Whisper/);
  });
  it('preserves known service failures instead of labelling them unavailable', async () => {
    render(<App load={async () => ({ ...snapshot, services: { ...snapshot.services, materials: 'failed', catalog: 'activating' } })} />);
    await screen.findByText('Materiais: falhou');
    expect(screen.getByText('Catálogo: iniciando')).toBeTruthy();
  });
  it('shows the last approval and distinguishes a scheduled collector from a running one', async () => {
    const last = 1794074400;
    render(<App load={async () => ({ ...snapshot, transcription: { ...snapshot.transcription, last_validated_at: last }, services: { ...snapshot.services, materials: 'scheduled' } })} now={() => Date.parse('2026-11-07T18:30:00Z')} />);
    await screen.findByText((content) => content.startsWith(`Última transcrição aprovada: ${new Date(last * 1000).toLocaleString('pt-BR')}`));
    expect(screen.getByText(/há \d+ (min|h|d)/)).toBeTruthy();
    expect(screen.getByText('Materiais: agendado')).toBeTruthy();
  });
  it('surfaces operational health alerts prominently and review severity totals', async () => {
    render(<App load={async () => ({ ...snapshot,
      health: { observed_at: 1794074400, alerts: ['breaker_open', 'onedrive_stale'], breaker_open: true, leased: 0, phase_age_s: null, last_finished_age_s: 90000, eligible_queued: 2700, materials_fail_streak: 0, onedrive_age_s: 12000, active_deferrals: 13, persistent_deferrals: 0 },
      review_counts: { total: 46, grave: 45, leve: 0, desconhecida: 1 },
      reassessment: { validated: 2, review: 40, error: 1 } })} />);
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toMatch(/Disjuntor da transcrição aberto/);
    expect(alert.textContent).toMatch(/OneDrive desatualizada/);
    await userEvent.click(screen.getByRole('button', { name: 'Detalhes de Transcrições' }));
    expect(screen.getByText(/45 graves/)).toBeTruthy();
    expect(screen.getByText(/Reavaliação automática: 2 publicadas · 40 mantidas · 1 erro/)).toBeTruthy();
  });
  it('shows integration health, current lesson checkpoints and per-discipline balance', async () => {
    const nowMs = Date.parse('2026-12-04T22:30:00Z');
    render(<App now={() => nowMs} load={async () => ({ ...snapshot, catalog: { lessons: 3322 },
      integrations: { catalog: 'ok', downloads: 'ok', onedrive: 'ok', whisper: 'ok', api_fo: 'ok', mcp_anki: 'warn', tunnel: 'fail', disk: 'unknown' },
      processing: { title: 'Análise Combinatória', discipline: 'Matemática', progress: 0.62, checkpoints_done: 2, checkpoints_total: 4, next_discipline: 'Métodos de Estudo', next_priority: 'starvation' },
      disciplines: [
        { discipline: 'Física', total: 357, done: 37, review: 0, pending: 320, ready: 320, unavailable: 0, last_done_at: nowMs / 1000 - 3600, last_title: 'Ondulatória' },
        { discipline: 'Biologia', total: 328, done: 2, review: 1, pending: 315, ready: 315, unavailable: 10, last_done_at: nowMs / 1000 - 72 * 3600, last_title: 'Bioquímica' },
        { discipline: 'Química', total: 326, done: 0, review: 0, pending: 326, ready: 326, last_done_at: null, last_title: null }] })} />);
    await screen.findByText('Processando agora');
    expect(screen.getByText('Túnel OpenAI: falha')).toBeTruthy();
    expect(screen.getByText('MCP Anki: atenção')).toBeTruthy();
    expect(screen.getByText('Disco: indisponível')).toBeTruthy();
    expect(screen.getByText('2 de 4 checkpoints concluídos')).toBeTruthy();
    expect(screen.getByText('Próxima disciplina prevista: Métodos de Estudo · limite de espera')).toBeTruthy();
    // Pending includes lessons whose original is temporarily missing, flagged apart from approvals.
    expect(screen.getByText('· 10 sem fonte').parentElement?.textContent).toBe('326 · 10 sem fonte');
    expect(screen.getByRole('progressbar', { name: 'Aula em processamento' }).getAttribute('aria-valuenow')).toBe('62');
    expect(screen.getByText('3.322 aulas no catálogo')).toBeTruthy();
    expect(screen.getByText('Bioquímica · há 3 d').className).toBe('lagging');
    expect(screen.getByText('Ondulatória · há 1 h').className).toBe('secondary');
    expect(screen.getByText('Nenhuma ainda')).toBeTruthy();
    expect(screen.getByText('10,4%')).toBeTruthy();
  });
  it('does not invent health alerts when the health snapshot is unknown', async () => {
    render(<App load={async () => ({ ...snapshot, health: { observed_at: null, alerts: null } })} />);
    await screen.findByText('Transcrevendo');
    expect(screen.queryByRole('alert')).toBeNull();
  });
});
it('does not render non-finite or out-of-range progress as a real percentage', () => {
  render(<Progress label="Unknown" value={NaN} />);
  expect(screen.queryByRole('progressbar')).toBeNull();
  expect(screen.getByText('Progresso indisponível')).toBeTruthy();
});
