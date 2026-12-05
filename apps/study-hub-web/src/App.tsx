import { useEffect, useState } from 'react';
import { BookOpen, Calendar, Cloud, GraduationCap, HardDrive, TrendingUp } from 'lucide-react';
import { loadSnapshot } from './api';
import type { Count, Snapshot } from './api';
import { MetricCard, Progress, Summary } from './components';
import { Library } from './Library';

const format = (n: Count | undefined) => typeof n === 'number' && Number.isFinite(n) && n >= 0 ? n.toLocaleString('pt-BR') : 'Indisponível';
const ratio = (n: Count | undefined, d: Count | undefined) => typeof n === 'number' && typeof d === 'number' && d > 0 ? n / d : null;
const gib = (n: Count | undefined) => typeof n === 'number' && Number.isFinite(n) && n >= 0 ? `${(n / 1024 ** 3).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} GiB` : 'Indisponível';
const days = (s: Count | undefined) => typeof s === 'number' && Number.isFinite(s) && s >= 0 ? Math.round(s / 86400) : null;
const clockTime = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const labels: Record<string, string> = { transcription: 'Transcrição', catalog: 'Catálogo', materials: 'Materiais', videos: 'Vídeos', index: 'Índice', onedrive: 'OneDrive', ocr: 'OCR' };
const serviceStates: Record<string, string> = { active: 'ativo', inactive: 'inativo', failed: 'falhou', activating: 'iniciando', deactivating: 'encerrando', reloading: 'recarregando', scheduled: 'agendado' };
const syncStates: Record<string, string> = { verified: 'verificado', failed: 'falhou', absent: 'ausente', not_generated: 'não gerado' };
const syncState = (value: string | undefined) => syncStates[value ?? ''] ?? 'Indisponível';
const serviceState = (value: string | undefined) => value ? serviceStates[value] ?? 'Indisponível' : 'Indisponível';
const healthLabels: Record<string, string> = {
  transcription_failed: 'Serviço de transcrição falhou.',
  transcription_stopped: 'Transcrição parada (gate ou preflight).',
  breaker_open: 'Disjuntor da transcrição aberto.',
  transcription_stalled: 'Aula em processamento sem progresso há mais de 2 h.',
  transcription_not_progressing: 'Fila elegível sem processamento há mais de 6 h.',
  materials_failed: 'Coletor de materiais falhou repetidamente.',
  onedrive_stale: 'Sincronização OneDrive desatualizada.',
  onedrive_sync_failed: 'Verificação OneDrive falhou.',
  low_reserve: 'Espaço livre abaixo da reserva do Whisper.',
  growth_risk: 'Crescimento recente esgota a reserva em até 7 dias.',
  source_deferrals_persistent: 'Fontes de vídeo adiadas há mais de 7 dias.',
};
const integrationLabels: Record<string, string> = { catalog: 'Catálogo', downloads: 'Downloads', onedrive: 'OneDrive', whisper: 'Whisper', api_fo: 'API FO', mcp_anki: 'MCP Anki', tunnel: 'Túnel OpenAI', disk: 'Disco' };
const integrationStates: Record<string, string> = { ok: 'ok', warn: 'atenção', fail: 'falha', unknown: 'indisponível' };
// Approvals without new inference, split into SHA-256 republication and checkpoint recovery.
const recovered = (all: Count | undefined, sha: Count | undefined) => {
  if (typeof all !== 'number' || !all) return '';
  const bySha = typeof sha === 'number' && sha >= 0 && sha <= all ? sha : null;
  return bySha === null ? ` (${format(all)} sem nova inferência)`
    : ` (sem nova inferência: ${format(bySha)} por SHA-256, ${format(all - bySha)} por checkpoints)`;
};
const reviewed = (n: Count | undefined) => typeof n === 'number' && n > 0 ? ` · ${format(n)} para revisão` : '';
const hours = (s: Count | undefined) => typeof s === 'number' && Number.isFinite(s) && s >= 0 ? `${(s / 3600).toLocaleString('pt-BR', { maximumFractionDigits: 1 })} h` : 'Indisponível';
const LAGGING_S = 48 * 3600;
const nextReason: Record<string, string> = { resume: 'retomada', reuse: 'reuso aprovado', starvation: 'limite de espera' };
const since = (s: Count | undefined, nowMs: number) => {
  if (typeof s !== 'number' || !Number.isFinite(s) || s < 0) return null;
  const diff = Math.max(0, nowMs / 1000 - s);
  if (diff < 60) return 'agora';
  if (diff < 3600) return `há ${Math.floor(diff / 60)} min`;
  if (diff < 86400) return `há ${Math.floor(diff / 3600)} h`;
  return `há ${Math.floor(diff / 86400)} d`;
};

export function App(props: { load?: () => Promise<Snapshot>; now?: () => number }) {
  const [route, setRoute] = useState(() => window.location.hash);
  useEffect(() => {
    const navigate = () => setRoute(window.location.hash);
    window.addEventListener('hashchange', navigate);
    return () => window.removeEventListener('hashchange', navigate);
  }, []);
  const lessonId = /^#\/aulas\/(fo_[0-9a-f]{16})$/.exec(route)?.[1];
  return route === '#/biblioteca' || lessonId ? <Library lessonId={lessonId} /> : <Dashboard {...props} />;
}

function Dashboard({ load = loadSnapshot, now = Date.now }: { load?: () => Promise<Snapshot>; now?: () => number }) {
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState(false);
  const [clock, setClock] = useState(now);
  useEffect(() => {
    let cancelled = false;
    let pending = false;
    async function refresh() {
      setClock(now());
      if (pending) return;
      pending = true;
      try { const value = await load(); if (!cancelled) { setData(value); setError(false); } }
      catch { if (!cancelled) setError(true); }
      finally { pending = false; }
    }
    void refresh();
    const interval = setInterval(() => { void refresh(); }, 20000);
    return () => { cancelled = true; clearInterval(interval); };
  }, [load, now]);
  const stale = data !== null && (!Number.isFinite(Date.parse(data.observed_at)) || clock - Date.parse(data.observed_at) > 60000);
  const t = data?.transcription;
  const p = data?.pace;
  const tp = data?.throughput;
  const eta = days(tp?.eta_seconds);
  const job = data?.processing;
  const reviews = data?.reviews ?? [];
  const current = t?.current_progress;
  const validProgress = typeof current === 'number' && Number.isFinite(current) && current >= 0 && current <= 1;
  const total = data?.queue_scope ? data.queue_scope.active : t && [t.done, t.queued, t.review, t.processing].every(n => typeof n === 'number' && Number.isFinite(n) && n >= 0) ? t.done! + t.queued! + t.review! + t.processing! : null;
  const stamp = data ? new Date(data.observed_at).toLocaleString('pt-BR') : null;
  return <main className="page"><div className="container">
    <header className="app-header"><div><h1>Seu Study Hub 👋</h1><p className="secondary subtitle">Federal Online • Visão geral • {stamp ? `Observado em ${stamp}` : 'Seu acervo de estudos'}</p></div><span className="badge"><GraduationCap size={14} /> Federal Online</span></header>
    <nav className="study-nav" aria-label="Study Hub"><a className="study-link" href="#/biblioteca"><BookOpen size={14} /> Biblioteca</a>
      <a className="study-link" href="#/painel" aria-current="page">Painel</a></nav>
    <p role="status" className="observation small secondary">{!data ? (error ? 'Sem conexão com o observador.' : 'Carregando observação…') : error ? 'Falha ao atualizar — exibindo a última observação.' : stale ? 'Observação desatualizada — confira o horário antes de usar os dados.' : 'Observação disponível • atualização a cada 20 segundos'}</p>
    {data?.storage.warning ? <p role="alert" className="observation small">{data.storage.warning === 'low_reserve' ? 'Espaço livre abaixo da reserva do Whisper.' : 'Crescimento recente esgota a reserva em até 7 dias.'}</p> : null}
    {data?.health?.alerts?.length ? <p role="alert" className="observation small">{data.health.alerts.map(code => healthLabels[code] ?? code).join(' · ')}</p> : null}
    <section className="summaries" aria-label="Resumo da transcrição">
      <Summary label="Transcrevendo" value={validProgress ? `${format(Math.round(current * 1000) / 10)}%` : 'Indisponível'} note={<Progress label="Aula em transcrição" value={current ?? null} small />} icon={<Calendar className="blue" />} />
      <Summary label="Concluídas" value={format(t?.done)} note="Transcrições aprovadas" icon={<TrendingUp className="green" />} />
      <Summary label="Na fila" value={format(t?.queued)} note="Aguardando processamento" icon={<BookOpen className="purple" />} />
      <Summary label="Revisão" value={format(t?.review)} note="Aguardando validação" icon={<GraduationCap className="orange" />} />
    </section>
    {data?.integrations ? <section className="service-list" aria-label="Saúde operacional">{Object.entries(integrationLabels).map(([key, label]) => { const value = data.integrations?.[key] ?? 'unknown'; return <span className={`badge health-${value}`} key={key}><span className="dot" aria-hidden="true" />{label}: {integrationStates[value]}</span>; })}</section> : null}
    {job ? <section className="card library-card" aria-labelledby="current-title"><div className="section-heading"><h2 id="current-title" className="card-title">Processando agora</h2>{job.next_discipline ? <span className="badge">Próxima disciplina prevista: {job.next_discipline}{job.next_priority && nextReason[job.next_priority] ? ` · ${nextReason[job.next_priority]}` : ''}</span> : null}</div>
      {job.title ? <><p>{job.title} <span className="secondary">· {job.discipline ?? 'Disciplina indisponível'}</span></p>
      <div className="progress-caption small"><span>{typeof job.checkpoints_done === 'number' && typeof job.checkpoints_total === 'number' ? `${job.checkpoints_done} de ${job.checkpoints_total} checkpoints concluídos` : 'Checkpoints indisponíveis'}</span><span>{typeof job.progress === 'number' ? `${format(Math.round(job.progress * 1000) / 10)}%` : 'Indisponível'}</span></div>
      <Progress label="Aula em processamento" value={job.progress ?? null} /></> : <p className="secondary small">Nenhuma aula em processamento.</p>}
    </section> : null}
    {data?.disciplines?.length ? <section className="card library-card" aria-labelledby="disciplines-title"><h2 id="disciplines-title" className="card-title">Transcrições por disciplina</h2>
      <div className="table-scroll"><table className="discipline-table"><thead><tr><th>Disciplina</th><th className="num">Elegíveis</th><th className="num">Aprovadas</th><th className="num">Pendentes</th><th className="num">Concluído</th><th>Última aprovada</th></tr></thead>
      <tbody>{data.disciplines.map(d => { const lagging = (d.ready ?? 0) > 0 && typeof d.last_done_at === 'number' && clock / 1000 - d.last_done_at > LAGGING_S; return <tr key={d.discipline}>
        <td>{d.discipline}</td><td className="num">{format(d.total)}</td><td className="num">{format(d.done)}</td><td className="num">{format(typeof d.pending === 'number' && typeof d.review === 'number' ? d.pending + d.review + (d.unavailable ?? 0) : null)}{d.unavailable ? <span className="secondary"> · {format(d.unavailable)} sem fonte</span> : null}</td>
        <td className="num">{d.total ? `${format(Math.round((d.done ?? 0) / d.total * 1000) / 10)}%` : '—'}</td>
        <td className={lagging ? 'lagging' : 'secondary'} title={d.last_title ?? undefined}>{typeof d.last_done_at === 'number' ? `${d.last_title ?? 'Aula'} · ${since(d.last_done_at, clock)}` : 'Nenhuma ainda'}</td></tr>; })}</tbody></table></div>
      <p className="micro muted">Somente versões atuais; aulas rejeitadas pela política de fonte e disciplinas excluídas pelo proprietário não entram nos totais. A fila prioriza o menor percentual aprovado, com limite de espera. Laranja: fontes prontas e nenhuma aprovação há mais de 48 h.</p>
    </section> : null}
    <section aria-labelledby="overview-title"><div className="section-heading"><h2 id="overview-title">Seu acervo 📚</h2><span className="badge small">Sistema</span></div>
      <div className="metrics">
        <MetricCard title="Transcrições" badge="QA ativa" tone="tile-blue" icon={<BookOpen />} detail={<><p>{format(t?.processing)} aula(s) em processamento</p><p>{format(t?.review)} revisão(ões) privada(s). Nenhum texto em revisão é exposto.</p><p>O progresso da aula é o último checkpoint durável, não tempo estimado.</p><p>Ativos: {format(data?.queue_scope?.active)} · Arquivados: {format(data?.queue_scope?.archived)} · Ignorados: {format(data?.queue_scope?.ignored)}</p><p>Áudio inferido conta só trechos decodificados pelo Whisper; reuso de transcrição aprovada e requalificação por checkpoint aprovam sem nova inferência. A ETA divide o áudio pendente ({hours(p?.remaining_active_audio_s)}) pelo ritmo observado em {days(tp?.window_s) ?? '—'} dias, com paradas incluídas.{p?.excluded_disciplines?.length ? ` Fora da transcrição por decisão do proprietário: ${p.excluded_disciplines.join(', ')}${p.ignored_jobs ? ` (${format(p.ignored_jobs)} job(s) fora da previsão)` : ''}.` : null}</p>{p?.unknown_duration_jobs ? <p>{format(p.unknown_duration_jobs)} job(s) sem duração no catálogo fora da estimativa.</p> : null}{reviews.length ? <ul className="micro">{reviews.map((r, i) => <li key={i}>{r.discipline} · {r.severity} · {Object.entries(r.reasons).map(([k, v]) => `${k} ×${v}`).join(', ') || 'sem motivo classificado'}{r.intervals.length ? ` · ${r.intervals.map(([a, b]) => `${clockTime(a)}–${clockTime(b)}`).join(', ')}` : ''}</li>)}</ul> : null}</>}>
          <div className="facts"><p>{hours(tp?.inferred_24h_s)} de áudio inferido em 24 h</p><p>{hours(tp?.inferred_7d_s)} em 7 dias</p><p>{format(tp?.approved_24h)} aprovadas em 24 h{recovered(tp?.recovered_24h, tp?.republished_24h)}{reviewed(tp?.review_24h)}</p><p>{format(tp?.approved_7d)} aprovadas em 7 dias{recovered(tp?.recovered_7d, tp?.republished_7d)}{reviewed(tp?.review_7d)}</p><p>{typeof tp?.audio_per_day_s === 'number' ? `${hours(tp.audio_per_day_s)} de áudio/dia` : 'Ritmo indisponível'}{typeof tp?.median_wall_per_audio === 'number' ? ` · ${tp.median_wall_per_audio.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}× a duração por aula` : ''}</p><p>{eta === null ? 'ETA: sem amostra suficiente' : `ETA da fila: ~${eta} dias`}</p></div>
          <p className="micro muted">Última transcrição aprovada: {typeof t?.last_validated_at === 'number' ? `${new Date(t.last_validated_at * 1000).toLocaleString('pt-BR')}${since(t.last_validated_at, clock) ? ` (${since(t.last_validated_at, clock)})` : ''}` : 'Indisponível'}</p>
          {data?.review_counts ? <p className="micro muted">Revisões por gravidade: {format(data.review_counts.grave)} graves · {format(data.review_counts.leve)} leves · {format(data.review_counts.desconhecida)} indefinidas · total {format(data.review_counts.total)}.</p> : null}
          {data?.reassessment ? <p className="micro muted">Reavaliação automática: {format(data.reassessment.validated)} publicadas · {format(data.reassessment.review)} mantidas · {format(data.reassessment.error)} erro(s).</p> : null}
          <div className="facts"><p>{format(data?.catalog?.lessons)} aulas no catálogo</p><p>{format(data?.video.available_sources)} fontes · {format(data?.video.pending_sources)} pendentes</p><p>{format(t?.done)} aprovadas</p><p>{format(total)} no acervo ativo</p><p>{format(t?.queued)} na fila</p><p>{format(t?.review)} em revisão</p></div><div className="progress-caption small"><span>Transcrições aprovadas</span><span>{total ? `${format(Math.round((t!.done! / total) * 1000) / 10)}%` : 'Indisponível'}</span></div><Progress label="Transcrições aprovadas" value={ratio(t?.done, total)} /><div className="micro muted split"><span>Acervo ativo</span><span>Versões atuais</span></div>
        </MetricCard>
        <MetricCard title="PDFs" badge="Privacidade" tone="tile-green" icon={<BookOpen />} detail={<><p>{format(data?.pdf.blocked)} páginas bloqueadas</p><p>OCR em revisão e originais privados não são disponibilizados. Liberação não certifica a integridade acadêmica de fórmulas e figuras.</p></>}>
          <div className="facts"><p>{format(data?.pdf.materials)} materiais indexados</p><p>{format(data?.pdf.pages)} páginas</p><p>{format(data?.pdf.released)} páginas liberadas</p><p>{format(data?.pdf.blocked)} em revisão</p></div><div className="progress-caption small"><span>Páginas liberadas</span><span>{data?.pdf.pages && data.pdf.released !== null ? `${format(Math.round(data.pdf.released / data.pdf.pages * 1000) / 10)}%` : 'Indisponível'}</span></div><Progress label="Páginas PDF liberadas" value={ratio(data?.pdf.released, data?.pdf.pages)} /><div className="micro muted split"><span>Texto consultável</span><span>Originais privados</span></div>
        </MetricCard>
        <MetricCard title="Downloads" badge="Disponibilidade" tone="tile-purple" icon={<BookOpen />} detail={<><p>Fontes, jobs e objetos de vídeo têm grãos diferentes. Esses totais não medem a proporção de downloads concluídos.</p><p>Bytes e velocidade não instrumentados. Progresso de download indisponível.</p></>}>
          <div className="facts"><p>{format(data?.video.available_sources)} fontes disponíveis</p><p>{format(data?.video.indexed_objects)} objetos no último índice</p><p>{format(data?.downloads?.verified)} verificados</p></div><div className="micro muted split"><span>{format(data?.downloads?.error)} com erro</span><span>{format(data?.downloads?.unavailable)} indisponíveis</span></div>
        </MetricCard>
        <MetricCard title="OneDrive" badge="Sincronização" tone="tile-orange" icon={<Cloud />} detail={<p>Timer ativo não comprova sincronização concluída. O estado abaixo só indica o produtor observado; byte check e conclusão exigem telemetria própria.</p>}>
          <div className="facts"><p>Unidade: {serviceState(data?.onedrive.state)}</p><p>PDFs: {syncState(data?.onedrive.pdf_sync)}</p><p>Conclusão: {typeof data?.onedrive.last_observed_at === 'number' ? new Date(data.onedrive.last_observed_at * 1000).toLocaleString('pt-BR') : 'Indisponível'}</p><p>Verificação: {syncState(data?.onedrive.transcript_sync)}</p></div>
        </MetricCard>
        <MetricCard title="Armazenamento" badge="VPS" tone="tile-red" icon={<HardDrive />} detail={<p>Alerta só quando o livre fica abaixo da reserva do Whisper ou o crescimento recente (≥6 h de amostras) a esgota em até 7 dias. Nenhuma limpeza automática. Crescimento: {data?.storage.growth_bytes_per_day == null ? 'amostras insuficientes' : `${gib(data.storage.growth_bytes_per_day)}/dia`}.</p>}>
          <div className="facts"><p>{gib(data?.storage.free_bytes)} livres</p><p>{gib(data?.storage.total_bytes)} totais</p><p>{gib(data?.storage.study_hub_bytes)} Study Hub</p><p>{gib(data?.storage.temp_bytes)} temporários</p><p>{gib(data?.storage.whisper_reserve_bytes)} reserva Whisper</p></div><div className="progress-caption small"><span>Espaço livre na VPS</span></div><Progress label="Espaço livre na VPS" value={ratio(data?.storage.free_bytes, data?.storage.total_bytes)} />
        </MetricCard>
      </div>
    </section>
    <details className="card services"><summary>Detalhes avançados</summary><h2 id="services-title">Serviços observados</h2><div className="service-list">{Object.entries(labels).map(([key, label]) => <span className="badge" key={key}>{label}: {serviceState(data?.services[key])}</span>)}</div><p className="micro muted">Saúde operacional: {typeof data?.health?.observed_at === 'number' ? new Date(data.health.observed_at * 1000).toLocaleString('pt-BR') : 'indisponível'}</p><p className="micro muted">Saúde observacional dos serviços FO; timer ativo não é prova de última execução bem-sucedida.</p></details>
    <footer className="micro muted">Adaptado de <a href="https://www.figma.com/community/file/1531598093643920564/student-dashboard-lms-application" target="_blank" rel="noreferrer">Student Dashboard LMS Application — Sakshi Parashar</a>, <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">CC BY 4.0</a>. Conteúdo e integração modificados para Study Hub.</footer>
  </div></main>;
}
