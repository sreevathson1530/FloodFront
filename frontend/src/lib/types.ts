// Shapes of the FloodFront API (backend/app/api, services/views.py). Build against these, never guess.

export type Role = 'wall' | 'operator' | 'approver' | 'admin';
export type Severity = 'low' | 'moderate' | 'high' | 'critical';
export type NodeStatus = 'never_seen' | 'online' | 'stale' | 'offline';
export type IntegrationState = 'never_connected' | 'connected' | 'stale' | 'error';
export type AlertStatus = 'open' | 'acknowledged' | 'approved' | 'issued' | 'resolved' | 'dismissed';
export type Mode = 'live' | 'replay';

export const SEVERITIES: Severity[] = ['low', 'moderate', 'high', 'critical'];
export const SEVERITY_RANK: Record<Severity, number> = { low: 1, moderate: 2, high: 3, critical: 4 };
export const ACTIVE_STATUSES: AlertStatus[] = ['open', 'acknowledged', 'approved', 'issued'];
export const CONSOLE_ROLES: Role[] = ['operator', 'approver', 'admin'];
export const APPROVER_ROLES: Role[] = ['approver', 'admin'];

export interface User {
  id: number;
  username: string;
  display_name: string;
  role: Role;
  active: boolean;
  created_at: string | null;
}

export interface MeResponse {
  user: User;
  expires_at: string | null;
  org_label: string;
  /** the site opens without sign-in: one shared account, no sign-out, no user accounts */
  open_access?: boolean;
}

/** Every displayable number arrives like this. A null value always carries a reason code. */
export interface Envelope {
  value: number | null;
  unit: string | null;
  reason: string | null;
  origin: string | null;
  observed_at: string | null;
  expected_interval_s: number | null;
  /** turbidity only: whether the divider ratio has been applied (see TurbidityBasis) */
  basis?: TurbidityBasis;
}

export type ValueKey =
  | 'depth'
  | 'rise'
  | 'projected'
  | 'distance'
  | 'temp'
  | 'turbidity'
  | 'ph'
  | 'rain_15'
  | 'rain_60'
  | 'battery'
  | 'rssi'
  | 'snr'
  | 'packet_loss';

export interface Reading {
  id: number;
  node_id: string;
  origin: string;
  boot_count: number;
  seq: number;
  observed_at: string;
  server_received_at: string;
  distance_cm: number | null;
  depth_cm: number | null;
  depth_reason: string | null;
  rise_cm_per_min: number | null;
  rise_reason: string | null;
  projected_min_to_unsafe: number | null;
  projected_reason: string | null;
  unsafe_depth_cm: number | null;
  temp_c: number | null;
  rain_mm_15: number | null;
  rain_mm_60: number | null;
  rain_reason: string | null;
  float_wet: boolean | null;
  battery_mv: number | null;
  rssi_dbm: number | null;
  snr_db: number | null;
  /** as sent: millivolts at the ESP32 pin */
  turbidity_pin_mv: number | null;
  /** with the node's divider ratio applied (the pin value when no ratio is set) */
  turbidity_mv: number | null;
  /** as sent: PH-4502C millivolts at the ESP32 pin */
  ph_pin_mv: number | null;
  /** with the node's divider and two-buffer calibration applied; null until calibrated */
  ph: number | null;
  flags: string[];
  plotted: boolean;
}

/** What turbidity numbers are: the sensor's own output voltage, or the ESP32 pin voltage when no divider ratio is set. */
export type TurbidityBasis = 'sensor' | 'pin';

export interface NodeConfig {
  name: string;
  lat: number | null;
  lon: number | null;
  hotspot_id: string | null;
  mount_height_cm: number | null;
  sensor_offset_cm: number | null;
  ultrasonic_model: string | null;
  min_range_cm: number | null;
  max_range_cm: number | null;
  out_of_range_tolerance_cm: number | null;
  expected_interval_s: number;
  spike_limit_cm: number | null;
  rise_window_s: number | null;
  rain_mm_per_tip: number | null;
  float_height_cm: number | null;
  ph_divider_ratio: number | null;
  turbidity_divider_ratio: number | null;
  ph_calibration: Record<string, unknown> | null;
  turbidity_calibration: Record<string, unknown> | null;
  low_battery_mv: number | null;
  installed_at: string | null;
  notes: string | null;
}

export interface NodeView {
  node_id: string;
  name: string;
  status: NodeStatus;
  status_changed_at: string | null;
  last_seen_at: string | null;
  expected_interval_s: number;
  hotspot_id: string | null;
  calibrated: boolean;
  gauge_top_cm: number | null;
  low_battery: boolean;
  /** parts of the node kit fitted to this node; null when not recorded */
  hardware?: string[] | null;
  flags: string[];
  values: Record<ValueKey, Envelope>;
  latest_reading: Reading | null;
  config?: NodeConfig;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface Threshold {
  rule_key: string;
  label: string;
  threshold: number;
  severity: Severity | null;
  enabled: boolean;
  preset_source: string | null;
}

export interface NodesResponse {
  nodes: NodeView[];
  server_now: string;
}

export interface NodeDetailResponse {
  node: NodeView;
  thresholds: Threshold[];
}

export interface RawPoint {
  t: string;
  depth_cm: number | null;
  depth_reason: string | null;
  plotted: boolean;
  rise_cm_per_min: number | null;
  projected_min_to_unsafe: number | null;
  temp_c: number | null;
  turbidity_mv: number | null;
  ph?: number | null;
  battery_mv: number | null;
  rain_mm_15: number | null;
  flags: string[];
}

/** One downsampled bucket (ranges over 6 h, §11). Depth statistics count plotted readings only. */
export interface BucketPoint {
  t: string;
  min: number | null;
  max: number | null;
  mean: number | null;
  n: number;
  temp_mean: number | null;
  turbidity_mean: number | null;
  ph_mean?: number | null;
}

interface ReadingsBase {
  node_id: string;
  from: string;
  to: string;
  thresholds: Threshold[];
  turbidity: { basis: TurbidityBasis; divider_ratio: number | null };
}

export type ReadingsResponse =
  | (ReadingsBase & { mode: 'raw'; points: RawPoint[] })
  | (ReadingsBase & { mode: 'buckets'; bucket_s: number; points: BucketPoint[] });

export interface Packet {
  id: number;
  origin: string;
  boot_count: number;
  seq: number;
  gateway_id: string | null;
  fw: string | null;
  payload: unknown;
  gateway_received_at: string | null;
  bridge_received_at: string | null;
  server_received_at: string;
  observed_at: string;
}

export interface Alert {
  id: number;
  title: string;
  severity: Severity | null;
  status: AlertStatus;
  origin: string;
  family: string;
  rule_type: string;
  rule_key: string;
  rule_label: string | null;
  subject_key: string;
  node_id: string | null;
  hotspot_id: string | null;
  camera_id: string | null;
  evidence: Record<string, unknown> | null;
  preset_source: string | null;
  crossed_at: string | null;
  opened_at: string;
  last_triggered_at: string | null;
  trigger_count: number;
  cleared_at: string | null;
  escalated_at: string | null;
  supersedes_id: number | null;
  acknowledged_at: string | null;
  acknowledged_by: string | null;
  approved_at: string | null;
  approved_by: string | null;
  issued_at: string | null;
  issued_by: string | null;
  closed_at: string | null;
  closed_by: string | null;
  dismissed_reason: string | null;
}

export interface AuditEvent {
  id: number;
  at: string;
  actor: string | null;
  entity_type: string;
  entity_id: string | null;
  alert_id: number | null;
  action: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  note: string | null;
}

export interface AlertsResponse {
  alerts: Alert[];
  server_now: string;
}

export interface AlertDetailResponse {
  alert: Alert;
  events: AuditEvent[];
}

export type RuleState = 'THRESHOLD_NOT_SET' | 'OFF' | 'ON' | 'ON_SEVERITY_NOT_SET';

export interface Rule {
  id: number;
  rule_type: string;
  rule_key: string;
  label: string;
  unit: string | null;
  numeric: boolean;
  threshold: number | null;
  severity: Severity | null;
  enabled: boolean;
  preset_source: string | null;
  suppression_min: number;
  state: RuleState;
  updated_at: string | null;
}

export interface PresetDescription {
  source: string;
  source_url: string;
  values: { rule_type: string; rule_key: string; threshold: number; severity: Severity }[];
  note: string;
}

export interface GatewayView {
  gateway_id: string;
  name: string;
  state: IntegrationState;
  revoked: boolean;
  last_seen_at: string | null;
  last_heartbeat_at: string | null;
  heartbeat_sender: string | null;
  serial_state: string | null;
  detail: string | null;
  key_prefix?: string;
  created_at?: string | null;
  revoked_at?: string | null;
}

export interface GatewayKeyResponse {
  gateway: GatewayView;
  key: string;
  key_note: string;
}

export interface IngestError {
  at: string;
  code: string;
  message: string;
  status: number;
  problems?: { field: string; problem: string; got?: unknown }[];
  gateway_id?: string;
  node_id?: string;
}

export interface UnknownNode {
  node_id: string;
  count: number;
  first_seen_at: string;
  last_seen_at: string;
  gateway_id: string | null;
}

export interface StateWithReason {
  state: IntegrationState;
  reason?: string;
  last_message_at?: string | null;
}

export interface HealthSnapshot {
  db: { state: IntegrationState };
  sensors: StateWithReason;
  gateways: GatewayView[];
  model: StateWithReason;
  cameras: StateWithReason;
  rain?: StateWithReason & { last_message_at?: string | null };
  nodes: { online: number | null; total: number | null };
  sensor_ingest?: {
    state: IntegrationState;
    last_message_at: string | null;
    messages: number;
    duplicates: number;
    rejected: number;
    last_errors: IngestError[];
    unknown_node_ids: UnknownNode[];
  };
  backend?: { version: string; websocket_clients: number; live_transport?: 'websocket' | 'poll'; poll_interval_s?: number };
  server_now?: string;
}

export interface WallNode {
  node_id: string;
  name: string;
  status: NodeStatus;
  last_seen_at: string | null;
  expected_interval_s: number;
  calibrated: boolean;
  gauge_top_cm: number | null;
  flags: string[];
  values: { depth: Envelope; rise: Envelope; projected: Envelope };
}

export interface WallSummary {
  server_now: string;
  nodes: WallNode[];
  thresholds: Threshold[];
  people_in_water: { confirmed: Envelope; unverified: Envelope; note: string };
  max_depth_now: Envelope & { node_id?: string; node_name?: string };
  critical_alerts: Envelope;
  nodes_online: Envelope & { total: number | null };
  priority_hotspots: { items: WallPriorityItem[]; reason: string | null };
  map: { reason: string | null; hotspots?: number };
}

export interface ModeResponse {
  mode: Mode;
  dataset: string | null;
  replay_available: boolean;
  /** how this server sends live updates; older servers leave it out (= websocket) */
  live_transport?: 'websocket' | 'poll';
  poll_interval_s?: number;
  /** demo mode: a simulated storm is playing through the system */
  simulation?: boolean;
}

export interface PollResponse {
  cursor: number;
  /** messages were missed: refetch everything instead of trusting the cache */
  reset: boolean;
  messages: WsMessage[];
}

export interface WsMessage<T = unknown> {
  type: string;
  mode: Mode;
  server_now: string;
  data: T;
}

export interface HotspotRain {
  mm_15: Envelope;
  mm_60: Envelope;
  mm_24h: Envelope;
  mm_7d: Envelope;
  /** hourly [hour end ISO, mm or null], last 7 days */
  series_7d: [string, number | null][];
  fetched_at: string | null;
  grid: { lat: number | null; lon: number | null } | null;
}

export interface HotspotView {
  hotspot_id: string;
  name: string;
  type: string | null;
  lat: number;
  lon: number;
  police_station: string | null;
  zone: string | null;
  /** citation(s), " | "-separated; always present */
  source: string;
  imported_at: string | null;
  rain: HotspotRain;
}

export interface HotspotsResponse {
  server_now: string;
  map: { style_url: string | null; style_url_dark: string | null; center: [number, number]; zoom: number };
  rain_source: {
    name: string;
    url: string;
    enabled: boolean;
    refresh_s: number;
    last_fetched_at: string | null;
    last_error: { at: string; code: string; message: string } | null;
  };
  hotspots: HotspotView[];
}

/** The top of the latest risk review, as the wall shows it. */
export interface WallPriorityItem {
  rank: number;
  hotspot_id: string;
  name: string;
  priority: import('./model').Priority;
  action: string | null;
  ranking_score: number | null;
  last_hour_mm: number | null;
  next_hour_mm: number | null;
  as_of: string;
  simulated: boolean;
}
