// The live connection: one WebSocket per screen. Messages update the same TanStack Query cache
// the pages read from, so a packet reaches every open view without a refetch (§11: <= 2 s).
// N1: the socket reconnects by itself, and after 10 s without any message the app says
// "Connection lost". Reconnects use plain exponential backoff: no random jitter (§3.4).
// On a serverless host (the server's /mode says live_transport "poll") the screen asks
// /live/poll for new messages every few seconds instead. Same messages, same handling.
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { api, ApiError, UNAUTHORIZED_EVENT } from './api';
import { noteServerTime, serverNow } from './clock';
import {
  ACTIVE_STATUSES,
  SEVERITY_RANK,
  type Alert,
  type AlertsResponse,
  type HealthSnapshot,
  type IntegrationState,
  type Mode,
  type ModeResponse,
  type NodeDetailResponse,
  type NodesResponse,
  type NodeStatus,
  type NodeView,
  type PollResponse,
  type Reading,
  type ReadingsResponse,
  type Rule,
  type Severity,
  type WallNode,
  type WallSummary,
  type WsMessage,
} from './types';

export const LOST_AFTER_MS = 10_000;
const BACKOFF_START_MS = 500;
const BACKOFF_MAX_MS = 8_000;
const FEED_SIZE = 50;
/** a hidden tab still checks in, just rarely */
const HIDDEN_POLL_MS = 60_000;

export type SocketStatus = 'connecting' | 'open' | 'closed';

export interface TimerSample {
  ms: number;
  subject: string;
  at: number;
}

export type FeedKind = 'alert' | 'action' | 'node' | 'gateway' | 'rules' | 'connection';

export interface FeedEvent {
  id: number;
  at: number;
  kind: FeedKind;
  key: string;
  params: Record<string, string | number>;
  severity?: Severity | null;
  /** node and gateway events: the state they moved to */
  status?: NodeStatus | IntegrationState;
  link?: string;
}

interface LiveValue {
  status: SocketStatus;
  lost: boolean;
  lastMessageAt: number | null;
  mode: Mode;
  dataset: string | null;
  heartbeat: HealthSnapshot | null;
  sensorToScreen: TimerSample | null;
  thresholdToAlert: TimerSample | null;
  feed: FeedEvent[];
}

const LiveContext = createContext<LiveValue | null>(null);

let feedSeq = 0;

function wsUrl(): string {
  const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
  return `${scheme}://${window.location.host}/ws`;
}

/** Run after the browser has painted the change (two animation frames). */
function afterPaint(fn: () => void): void {
  if (typeof document !== 'undefined' && document.hidden) return; // a hidden tab paints nothing
  requestAnimationFrame(() => requestAnimationFrame(fn));
}

function byNodeId(a: { node_id: string }, b: { node_id: string }) {
  return a.node_id.localeCompare(b.node_id);
}

export function sortAlerts(alerts: Alert[]): Alert[] {
  return [...alerts].sort((a, b) => {
    const r = (b.severity ? SEVERITY_RANK[b.severity] : 0) - (a.severity ? SEVERITY_RANK[a.severity] : 0);
    return r !== 0 ? r : Date.parse(b.opened_at) - Date.parse(a.opened_at);
  });
}

function toWallNode(n: NodeView): WallNode {
  return {
    node_id: n.node_id,
    name: n.name,
    status: n.status,
    last_seen_at: n.last_seen_at,
    expected_interval_s: n.expected_interval_s,
    calibrated: n.calibrated,
    gauge_top_cm: n.gauge_top_cm,
    flags: n.flags,
    values: { depth: n.values.depth, rise: n.values.rise, projected: n.values.projected },
  };
}

function appendReading(old: ReadingsResponse | undefined, r: Reading | null): ReadingsResponse | undefined {
  if (!old || old.mode !== 'raw' || !r || r.origin !== 'live') return old;
  if (old.points.some((p) => p.t === r.observed_at)) return old;
  const point = {
    t: r.observed_at,
    depth_cm: r.depth_cm,
    depth_reason: r.depth_reason,
    plotted: r.plotted,
    rise_cm_per_min: r.rise_cm_per_min,
    projected_min_to_unsafe: r.projected_min_to_unsafe,
    temp_c: r.temp_c,
    turbidity_mv: r.turbidity_mv,
    ph: r.ph ?? null,
    battery_mv: r.battery_mv,
    rain_mm_15: r.rain_mm_15,
    flags: r.flags,
  };
  const points = [...old.points, point].sort((a, b) => Date.parse(a.t) - Date.parse(b.t));
  return { ...old, points };
}

function nodeName(qc: QueryClient, nodeId: string): string {
  const list = qc.getQueryData<NodesResponse>(['nodes'])?.nodes ?? qc.getQueryData<WallSummary>(['wall'])?.nodes;
  const found = list?.find((n) => n.node_id === nodeId);
  return found ? `${found.name} (${nodeId})` : nodeId;
}

export function LiveProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const modeQuery = useQuery({ queryKey: ['mode'], queryFn: () => api<ModeResponse>('/mode'), staleTime: 60_000 });
  // Wait for the server to say how it sends updates. If /mode can't be read, try the WebSocket.
  const transport = modeQuery.data ? (modeQuery.data.live_transport ?? 'websocket') : modeQuery.isError ? 'websocket' : null;
  const pollMs = Math.max(1, modeQuery.data?.poll_interval_s ?? 4) * 1000;

  const [status, setStatus] = useState<SocketStatus>('connecting');
  const [lost, setLost] = useState(false);
  const [lastMessageAt, setLastMessageAt] = useState<number | null>(null);
  const [wsMode, setWsMode] = useState<Mode | null>(null);
  const [heartbeat, setHeartbeat] = useState<HealthSnapshot | null>(null);
  const [sensorToScreen, setSensorToScreen] = useState<TimerSample | null>(null);
  const [thresholdToAlert, setThresholdToAlert] = useState<TimerSample | null>(null);
  const [feed, setFeed] = useState<FeedEvent[]>([]);

  const lastAlive = useRef(Date.now());
  const wallTimer = useRef<number | undefined>(undefined);
  const prevGateways = useRef<Map<string, string> | null>(null);

  useEffect(() => {
    if (transport === null) return undefined;
    const push = (e: Omit<FeedEvent, 'id' | 'at'>) => {
      feedSeq += 1;
      const event: FeedEvent = { ...e, id: feedSeq, at: serverNow() };
      setFeed((old) => [event, ...old].slice(0, FEED_SIZE));
    };

    const refreshWall = () => {
      if (wallTimer.current !== undefined) return;
      wallTimer.current = window.setTimeout(() => {
        wallTimer.current = undefined;
        void qc.invalidateQueries({ queryKey: ['wall'] });
      }, 300);
    };

    const onReading = (data: { node: NodeView; server_received_at: string }) => {
      const node = data.node;
      qc.setQueryData<NodesResponse>(['nodes'], (old) => {
        if (!old) return old;
        const others = old.nodes.filter((n) => n.node_id !== node.node_id);
        const prev = old.nodes.find((n) => n.node_id === node.node_id);
        return { ...old, nodes: [...others, { ...prev, ...node }].sort(byNodeId) };
      });
      qc.setQueryData<NodeDetailResponse>(['node', node.node_id], (old) =>
        old ? { ...old, node: { ...old.node, ...node } } : old,
      );
      qc.setQueriesData<ReadingsResponse>({ queryKey: ['readings', node.node_id] }, (old) =>
        appendReading(old, node.latest_reading),
      );
      void qc.invalidateQueries({ queryKey: ['packets', node.node_id] });
      qc.setQueryData<WallSummary>(['wall'], (old) =>
        old ? { ...old, nodes: old.nodes.map((n) => (n.node_id === node.node_id ? toWallNode(node) : n)) } : old,
      );
      refreshWall();
      const received = Date.parse(data.server_received_at);
      if (Number.isFinite(received)) {
        afterPaint(() => setSensorToScreen({ ms: serverNow() - received, subject: node.node_id, at: Date.now() }));
      }
    };

    const onNodeStatus = (data: { node_id: string; status: NodeStatus; previous?: NodeStatus; last_seen_at: string | null; status_changed_at: string | null }) => {
      const patch = { status: data.status, last_seen_at: data.last_seen_at, status_changed_at: data.status_changed_at };
      qc.setQueryData<NodesResponse>(['nodes'], (old) =>
        old ? { ...old, nodes: old.nodes.map((n) => (n.node_id === data.node_id ? { ...n, ...patch } : n)) } : old,
      );
      qc.setQueryData<NodeDetailResponse>(['node', data.node_id], (old) =>
        old ? { ...old, node: { ...old.node, ...patch } } : old,
      );
      qc.setQueryData<WallSummary>(['wall'], (old) =>
        old
          ? { ...old, nodes: old.nodes.map((n) => (n.node_id === data.node_id ? { ...n, status: data.status, last_seen_at: data.last_seen_at } : n)) }
          : old,
      );
      refreshWall();
      if (data.status !== 'never_seen') {
        push({
          kind: 'node',
          key: `feed.node_${data.status}`,
          params: { node: nodeName(qc, data.node_id) },
          status: data.status,
          link: `/console/sensors/${encodeURIComponent(data.node_id)}`,
        });
      }
    };

    const upsertActive = (alert: Alert) => {
      qc.setQueryData<AlertsResponse>(['alerts', 'active'], (old) => {
        if (!old) return old;
        const others = old.alerts.filter((a) => a.id !== alert.id);
        const next = ACTIVE_STATUSES.includes(alert.status) ? [...others, alert] : others;
        return { ...old, alerts: sortAlerts(next) };
      });
    };

    const onAlert = (data: { kind: 'opened' | 'updated'; alert: Alert }) => {
      const alert = data.alert;
      upsertActive(alert);
      void qc.invalidateQueries({ queryKey: ['alert', alert.id] });
      refreshWall();
      if (data.kind === 'opened') {
        push({ kind: 'alert', key: 'feed.alert_opened', params: { id: alert.id, title: alert.title }, severity: alert.severity, link: '/console/alerts' });
        const crossed = alert.crossed_at ? Date.parse(alert.crossed_at) : NaN;
        if (Number.isFinite(crossed)) {
          afterPaint(() => setThresholdToAlert({ ms: serverNow() - crossed, subject: `#${alert.id}`, at: Date.now() }));
        }
      }
    };

    const onAlertEvent = (data: { alert: Alert; action: string; actor: string }) => {
      upsertActive(data.alert);
      void qc.invalidateQueries({ queryKey: ['alerts', 'closed'] });
      void qc.invalidateQueries({ queryKey: ['alert', data.alert.id] });
      void qc.invalidateQueries({ queryKey: ['audit'] });
      refreshWall();
      push({
        kind: 'action',
        key: `feed.action_${data.action}`,
        params: { id: data.alert.id, actor: data.actor },
        severity: data.alert.severity,
        link: '/console/alerts',
      });
    };

    const onRules = (data: { rule: Rule }) => {
      qc.setQueryData<{ rules: Rule[] }>(['rules'], (old) =>
        old ? { rules: old.rules.map((r) => (r.id === data.rule.id ? data.rule : r)) } : old,
      );
      void qc.invalidateQueries({ queryKey: ['node'] });
      void qc.invalidateQueries({ queryKey: ['readings'] });
      void qc.invalidateQueries({ queryKey: ['audit'] });
      refreshWall();
    };

    const onHeartbeat = (data: HealthSnapshot) => {
      setHeartbeat(data);
      const states = new Map(data.gateways.map((g) => [g.gateway_id, g.state]));
      const prev = prevGateways.current;
      if (prev) {
        for (const [id, state] of states) {
          if (prev.get(id) !== state && state !== 'never_connected') {
            push({ kind: 'gateway', key: `feed.gateway_${state}`, params: { gateway: id }, status: state, link: '/console/health' });
          }
        }
      }
      prevGateways.current = states;
    };

    const handle = (msg: WsMessage) => {
      noteServerTime(msg.server_now);
      if (msg.mode === 'live' || msg.mode === 'replay') setWsMode(msg.mode);
      switch (msg.type) {
        case 'heartbeat':
          onHeartbeat(msg.data as HealthSnapshot);
          break;
        case 'reading':
          onReading(msg.data as { node: NodeView; server_received_at: string });
          break;
        case 'node_status':
          onNodeStatus(msg.data as Parameters<typeof onNodeStatus>[0]);
          break;
        case 'alert':
          onAlert(msg.data as Parameters<typeof onAlert>[0]);
          break;
        case 'alert_event':
          onAlertEvent(msg.data as Parameters<typeof onAlertEvent>[0]);
          break;
        case 'alerts_cleared':
          void qc.invalidateQueries({ queryKey: ['alerts'] });
          void qc.invalidateQueries({ queryKey: ['alert'] });
          break;
        case 'rules':
          onRules(msg.data as { rule: Rule });
          break;
        case 'wall_changed': // what a wall screen gets instead of alert and rule details
          refreshWall();
          break;
        case 'rain': // new outside rain estimates for the hotspots
          void qc.invalidateQueries({ queryKey: ['hotspots'] });
          break;
        case 'model_review': // a new ranked risk review from the model service
          void qc.invalidateQueries({ queryKey: ['model-review'] });
          break;
        case 'camera_check':
          void qc.invalidateQueries({ queryKey: ['camera-checks'] });
          break;
        default:
          break;
      }
    };

    let ws: WebSocket | null = null;
    let retry = 0;
    let retryTimer = 0;
    let stopped = false;
    let openedBefore = false;

    const connect = () => {
      setStatus('connecting');
      const socket = new WebSocket(wsUrl());
      ws = socket;
      socket.onopen = () => {
        retry = 0;
        lastAlive.current = Date.now();
        setStatus('open');
        if (openedBefore) {
          // Messages may have been missed while away: read everything again.
          void qc.invalidateQueries();
          push({ kind: 'connection', key: 'feed.reconnected', params: {} });
        }
        openedBefore = true;
      };
      socket.onmessage = (event) => {
        lastAlive.current = Date.now();
        setLastMessageAt(lastAlive.current);
        try {
          handle(JSON.parse(String(event.data)) as WsMessage);
        } catch (err) {
          console.warn('FloodFront: ignored a WebSocket message that could not be read', err);
        }
      };
      socket.onclose = (event) => {
        if (ws === socket) ws = null;
        setStatus('closed');
        if (stopped) return;
        if (event.code === 4401) {
          window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
          return;
        }
        const delay = Math.min(BACKOFF_START_MS * 2 ** retry, BACKOFF_MAX_MS);
        retry += 1;
        retryTimer = window.setTimeout(connect, delay);
      };
    };

    // --- polling (serverless hosts) ---
    let cursor: number | null = null;
    let pollTimer = 0;
    let inFlight = false;
    let failing = false;

    const pollOnce = async () => {
      if (stopped || inFlight) return;
      inFlight = true;
      window.clearTimeout(pollTimer);
      try {
        const body = await api<PollResponse>(cursor === null ? '/live/poll' : `/live/poll?after=${cursor}`);
        if (stopped) return;
        lastAlive.current = Date.now();
        setLastMessageAt(lastAlive.current);
        setStatus('open');
        if (openedBefore && (failing || body.reset)) {
          // Messages may have been missed: read everything again.
          void qc.invalidateQueries();
          if (failing) push({ kind: 'connection', key: 'feed.reconnected', params: {} });
        }
        failing = false;
        openedBefore = true;
        cursor = body.cursor;
        for (const msg of body.messages) {
          try {
            handle(msg);
          } catch (err) {
            console.warn('FloodFront: ignored a live message that could not be read', err);
          }
        }
      } catch (err) {
        if (stopped) return;
        if (err instanceof ApiError && err.status === 401) return; // api() already sent the user to sign-in
        failing = true;
        setStatus('closed');
      } finally {
        inFlight = false;
      }
      if (!stopped) pollTimer = window.setTimeout(() => void pollOnce(), document.hidden ? HIDDEN_POLL_MS : pollMs);
    };

    const onVisible = () => {
      if (document.hidden || transport !== 'poll') return;
      lastAlive.current = Date.now(); // the hidden pause is not a lost connection
      void pollOnce();
    };

    if (transport === 'poll') {
      setStatus('connecting');
      void pollOnce();
      document.addEventListener('visibilitychange', onVisible);
    } else {
      connect();
    }
    const lostCheck = window.setInterval(() => {
      if (document.hidden) return;
      const isLost = Date.now() - lastAlive.current > LOST_AFTER_MS;
      setLost((old) => (old === isLost ? old : isLost));
    }, 1000);

    return () => {
      stopped = true;
      window.clearTimeout(retryTimer);
      window.clearTimeout(pollTimer);
      window.clearInterval(lostCheck);
      window.clearTimeout(wallTimer.current);
      document.removeEventListener('visibilitychange', onVisible);
      ws?.close();
    };
  }, [qc, transport, pollMs]);

  const value = useMemo<LiveValue>(
    () => ({
      status,
      lost,
      lastMessageAt,
      mode: wsMode ?? modeQuery.data?.mode ?? 'live',
      dataset: modeQuery.data?.dataset ?? null,
      heartbeat,
      sensorToScreen,
      thresholdToAlert,
      feed,
    }),
    [status, lost, lastMessageAt, wsMode, modeQuery.data, heartbeat, sensorToScreen, thresholdToAlert, feed],
  );

  return <LiveContext.Provider value={value}>{children}</LiveContext.Provider>;
}

export function useLive(): LiveValue {
  const v = useContext(LiveContext);
  if (!v) throw new Error('useLive must be used inside <LiveProvider>');
  return v;
}

/** Same as useLive, but returns null outside a LiveProvider (for components used on the login page). */
export function useOptionalLive(): LiveValue | null {
  return useContext(LiveContext);
}
