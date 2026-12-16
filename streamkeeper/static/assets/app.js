/* ============================================================
 * 流藏 StreamVault — 前端应用
 * 原生 ES Module，无构建步骤；hash 路由 + SSE 实时刷新 + 骨架屏
 * ============================================================ */

// ------------------------------------------------------------------ 图标
const ICON_PATHS = {
  dashboard: '<rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/>',
  works: '<rect x="2.5" y="4" width="19" height="16" rx="3"/><path d="m10 9 5 3-5 3z"/>',
  live: '<circle cx="12" cy="12" r="2.2"/><path d="M8.2 7.8a6 6 0 0 0 0 8.4M15.8 7.8a6 6 0 0 1 0 8.4M5.4 5a10 10 0 0 0 0 14M18.6 5a10 10 0 0 1 0 14"/>',
  tasks: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="m3 6 1.2 1.2L6.5 4.7M3 12l1.2 1.2 2.3-2.5M3 18l1.2 1.2 2.3-2.5"/>',
  bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9"/><path d="M10 21h4"/>',
  settings: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
  cloud: '<path d="M17.5 19a4.5 4.5 0 1 0-1.4-8.8A6 6 0 0 0 4.6 12 4 4 0 0 0 5 20h12.5z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3 7 7 0 0 0 21 12.8z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.6-6.4"/><path d="M21 4v5h-5"/>',
  play: '<path d="M7 4.5v15l12-7.5z"/>',
  pause: '<rect x="6" y="4" width="4" height="16" rx="1"/><rect x="14" y="4" width="4" height="16" rx="1"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  check: '<path d="m5 12 5 5L20 7"/>',
  alert: '<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.6 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.6a2 2 0 0 0-3.4 0z"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5h.01"/>',
  trash: '<path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6M10 11v5M14 11v5"/>',
  download: '<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>',
  upload: '<path d="M12 16V4M7 9l5-5 5 5M4 21h16"/>',
  heart: '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8l1.1 1.1L12 21l7.8-7.5 1.1-1.1a5.5 5.5 0 0 0-.1-7.8z"/>',
  comment: '<path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 9 9 0 0 1-3.8-.8L3 20.5l1.5-4.8A8.3 8.3 0 0 1 3.6 11.5 8.4 8.4 0 0 1 12 3a8.4 8.4 0 0 1 9 8.5z"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  link: '<path d="M10 13a5 5 0 0 0 7.1.1l3-3A5 5 0 0 0 13 3.1l-1.7 1.7M14 11a5 5 0 0 0-7.1-.1l-3 3A5 5 0 0 0 11 20.9l1.7-1.7"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  chevronRight: '<path d="m9 6 6 6-6 6"/>',
  chevronLeft: '<path d="m15 6-6 6 6 6"/>',
  more: '<circle cx="5" cy="12" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="19" cy="12" r="1.4"/>',
  sparkles: '<path d="m12 3 1.9 4.9L19 10l-5.1 2.1L12 17l-1.9-4.9L5 10l5.1-2.1z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>',
  wifi: '<path d="M5 12.5a10 10 0 0 1 14 0M8.5 16a5.5 5.5 0 0 1 7 0M12 20h.01M2 9a15 15 0 0 1 20 0"/>',
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  image: '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>',
  video: '<rect x="2.5" y="5" width="14" height="14" rx="3"/><path d="m16.5 10 5-3v10l-5-3z"/>',
  music: '<path d="M9 18V5l11-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="17" cy="16" r="3"/>',
  external: '<path d="M14 3h7v7M10 14 21 3M21 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="m11 12 9-9M17 6l3 3M14 9l2 2"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  key: '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.7 12.3 8.8-8.8M16 7l2 2M13 10l2 2"/>',
  database: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  activity: '<path d="M22 12h-4l-3 8L9 4l-3 8H2"/>',
  fileText: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6M8 13h8M8 17h5"/>',
  filter: '<path d="M3 5h18l-7 8v6l-4-2v-4z"/>',
  checkCircle: '<circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.4 2.4 4.6-5"/>',
  xCircle: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6M15 9l-6 6"/>',
  alertTriangle: '<path d="M12 9v4M12 17h.01"/><path d="M10.3 3.6 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.6a2 2 0 0 0-3.4 0z"/>',
  layers: '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 12 10 5 10-5M2 17l10 5 10-5"/>',
  zap: '<path d="M13 2 3 14h8l-1 8 10-12h-8z"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a15 15 0 0 1 0 18M12 3a15 15 0 0 0 0 18"/>',
  cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6" rx="1"/><path d="M9 1v3M15 1v3M9 20v3M15 20v3M1 9h3M1 15h3M20 9h3M20 15h3"/>',
  monitor: '<rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/>',
  bookmark: '<path d="M6 3h12a1 1 0 0 1 1 1v17l-7-4-7 4V4a1 1 0 0 1 1-1z"/>',
  arrowUp: '<path d="M12 19V5M5 12l7-7 7 7"/>',
  arrowDown: '<path d="M12 5v14M19 12l-7 7-7-7"/>',
  arrowLeft: '<path d="M19 12H5M12 19l-7-7 7-7"/>',
  stop: '<rect x="5" y="5" width="14" height="14" rx="2"/>',
  radio: '<circle cx="12" cy="12" r="2"/><path d="M16.2 7.8a6 6 0 0 1 0 8.4M7.8 7.8a6 6 0 0 0 0 8.4"/>',
  sliders: '<path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5h13l3.5 7v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6z"/>',
};
function icon(name, cls = '') {
  return `<svg${cls ? ` class="${cls}"` : ''} viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICON_PATHS[name] || ''}</svg>`;
}

// ------------------------------------------------------------------ 常量与状态
const PLATFORM_NAME = { douyin: '抖音', kuaishou: '快手' };
const CATEGORY_NAME = { chat: '聊天', gift: '礼物', like: '点赞', enter: '进房', follow: '关注', social: '分享', viewers: '在线', stats: '数据', notice: '公告', control: '控制', system: '系统', other: '其他' };
const CATEGORY_ORDER = ['chat', 'gift', 'like', 'enter', 'follow', 'social', 'viewers', 'stats', 'notice', 'control', 'system', 'other'];
const STATUS_MAP = {
  pending: ['等待中', 'badge'], running: ['运行中', 'blue'], paused: ['已暂停', 'warn'], completed: ['已完成', 'green'],
  failed: ['失败', 'red'], cancelled: ['已取消', 'badge'], partial: ['部分完成', 'warn'],
};
const WORK_STATUS_MAP = {
  queued: ['排队中', 'badge'], downloading: ['下载中', 'blue'], completed: ['已保存', 'green'],
  partial: ['部分保存', 'warn'], failed: ['失败', 'red'], none: ['仅元数据', 'badge'], '': ['仅元数据', 'badge'],
};
const TASK_TYPE = {
  collect: ['采集', 'works'], collect_comments: ['评论补采', 'comment'], live_record: ['直播录制', 'live'],
  subscription_run: ['订阅检查', 'bell'], storage_sync: ['云端同步', 'cloud'],
};
const DL_STATUS = { pending: '排队中', downloading: '下载中', paused: '已暂停', completed: '已完成', failed: '失败', cancelled: '已取消' };
const ASSET_TYPE = { video: '视频', image: '图文', cover: '封面', music: '音乐', comment_image: '评论图片', sticker: '表情贴纸', avatar: '头像', recording: '录像' };
const ROUTES = {
  overview: ['总览', '采集工作台与实时运行状态'],
  works: ['作品库', '已采集的图文与视频作品'],
  live: ['直播采集', '多画质录制、断线自愈与分类弹幕'],
  tasks: ['任务中心', '后台多任务调度与下载队列'],
  subscriptions: ['订阅监测', '关注账号更新并自动采集新作品'],
  rules: ['规则中心', '平台接口规则热更新与限流参数'],
  identity: ['身份与风控', '游客态优先的 Cookie 与限流策略'],
  storage: ['云存储', 'Hugging Face Bucket 归档与同步'],
  settings: ['设置', '运行参数、外观与系统信息'],
};
const MOBILE_MORE = ['tasks', 'subscriptions', 'rules', 'identity', 'storage', 'settings'];

const state = {
  route: 'overview',
  auth: null,
  systemStatus: null,
  appStarted: false,
  theme: localStorage.getItem('sv-theme') || 'auto',
  connected: false,
  badges: { tasks: 0, live: 0 },
  overview: null,
  works: { items: [], total: 0, loading: false, loaded: false, platform: '', work_type: '', search: '', order: 'updated_at DESC' },
  currentWork: null,
  workTab: 'media',
  workDrawerScroll: 0,
  tasks: { items: [], filter: '', loaded: false, loading: false },
  currentTask: null,
  taskDrawerScroll: 0,
  live: {
    discover: null, discoverLoading: false, platformFilter: 'all', sessions: null, detailId: null, detail: null,
    segments: [], selectedSegment: null, danmaku: { items: [], lastId: 0, cats: {}, filter: '', search: '', auto: true, loaded: false },
    sessionFilter: 'active', pollTimer: null,
  },
  subscriptions: null,
  rules: { items: null, limits: {}, selected: null, editorText: '', dirty: false },
  identities: null,
  risk: [],
  limits: {},
  storage: { status: null, objects: null, remote: null, remoteLoading: false },
  settings: null,
  moreOpen: false,
  modal: null,
  timers: {},
};

// ------------------------------------------------------------------ 基础工具
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
function esc(v) {
  return String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}
function fmtNum(n) {
  n = Number(n || 0);
  if (n >= 100000000) return (n / 100000000).toFixed(1).replace(/\.0$/, '') + '亿';
  if (n >= 10000) return (n / 10000).toFixed(1).replace(/\.0$/, '') + '万';
  return String(n);
}
function fmtBytes(n) {
  n = Number(n || 0);
  if (n <= 0) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return `${n >= 100 || i === 0 ? n.toFixed(0) : n.toFixed(1)} ${units[i]}`;
}
function fmtDateTime(ts) {
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  const p = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
function fmtShort(ts) {
  if (!ts) return '—';
  const d = new Date(ts * 1000);
  const p = n => String(n).padStart(2, '0');
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
function fmtRel(ts) {
  if (!ts) return '从未';
  const diff = Math.floor(Date.now() / 1000) - Number(ts);
  if (diff < 0) return '刚刚';
  if (diff < 60) return '刚刚';
  if (diff < 3600) return `${Math.floor(diff / 60)} 分钟前`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} 小时前`;
  if (diff < 86400 * 2) return `昨天 ${fmtShort(ts).slice(6)}`;
  return fmtShort(ts);
}
function fmtClock(ms) {
  const d = new Date(Number(ms));
  const p = n => String(n).padStart(2, '0');
  return `${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}
function fmtDuration(sec) {
  sec = Math.max(0, Math.floor(Number(sec || 0)));
  if (sec < 60) return `${sec} 秒`;
  if (sec < 3600) return `${Math.floor(sec / 60)} 分 ${sec % 60} 秒`;
  return `${Math.floor(sec / 3600)} 小时 ${Math.floor((sec % 3600) / 60)} 分`;
}
function debounce(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}
function platformBadge(p) {
  return `<span class="badge platform ${esc(p)}">${esc(PLATFORM_NAME[p] || p || '未知')}</span>`;
}
function statusBadge(status) {
  const [label, cls] = STATUS_MAP[status] || [status || '未知', 'badge'];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}
function workStatusBadge(status) {
  const [label, cls] = WORK_STATUS_MAP[status || ''] || [status, 'badge'];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}
function taskTypeIcon(type) {
  const [label, ic] = TASK_TYPE[type] || [type, 'tasks'];
  const cls = type === 'live_record' ? 'live' : type === 'subscription_run' ? 'subscription' : type === 'storage_sync' ? 'storage' : type === 'collect_comments' ? 'comments' : '';
  return `<span class="task-icon ${cls}">${icon(ic)}</span>`;
}
function typeLabel(type) { return (TASK_TYPE[type] || [type])[0]; }
function coverHtml(url, alt = '', cls = '') {
  if (!url) return `<div class="fallback">${icon('video')}</div>`;
  return `<div class="fallback">${icon('video')}</div><img class="${cls}" src="${esc(url)}" alt="${esc(alt)}" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.display='none'">`;
}
function avatarHtml(url, name = '') {
  const letter = esc((name || '?').trim().slice(0, 1).toUpperCase());
  if (!url) return `<span>${letter}</span>`;
  return `<img src="${esc(url)}" alt="" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.display='none'"><span style="display:none">${letter}</span>`;
}
function skeletonCards(n = 8, grid = true) {
  let out = '';
  for (let i = 0; i < n; i++) {
    out += `<div class="sk-card"><div class="skeleton sk-cover"></div><div class="sk-body"><div class="skeleton sk-line" style="width:88%"></div><div class="skeleton sk-line" style="width:60%"></div><div class="skeleton sk-line" style="width:40%"></div></div></div>`;
  }
  return grid ? `<div class="works-grid">${out}</div>` : out;
}
function skeletonRows(n = 4) {
  let out = '';
  for (let i = 0; i < n; i++) {
    out += `<div class="sk-box"><div class="sk-row"><div class="skeleton" style="width:34px;height:34px;border-radius:10px"></div><div style="flex:1"><div class="skeleton sk-line" style="width:45%;margin-bottom:8px"></div><div class="skeleton sk-line" style="width:28%;height:10px"></div></div><div class="skeleton sk-line" style="width:54px"></div></div><div class="skeleton sk-line" style="height:5px;width:100%"></div></div>`;
  }
  return `<div class="task-list">${out}</div>`;
}
function emptyState(iconName, title, text = '', actionHtml = '') {
  return `<div class="empty"><div class="empty-icon">${icon(iconName)}</div><strong>${esc(title)}</strong>${text ? `<p>${esc(text)}</p>` : ''}${actionHtml ? `<div class="empty-actions">${actionHtml}</div>` : ''}</div>`;
}

// ------------------------------------------------------------------ API 客户端
class ApiError extends Error {
  constructor(message, code = 'ERROR', status = 0, detail = {}) {
    super(message);
    this.code = code; this.status = status; this.detail = detail;
  }
}
async function api(path, opts = {}) {
  const { method = 'GET', body, timeout = 60000, signal } = opts;
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeout);
  if (signal) signal.addEventListener('abort', () => ctrl.abort(), { once: true });
  const init = { method, signal: ctrl.signal, headers: {} };
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  try {
    const res = await fetch(path, init);
    const ct = res.headers.get('content-type') || '';
    let data = null;
    if (ct.includes('application/json')) data = await res.json().catch(() => null);
    if (!res.ok) {
      const err = data && data.error;
      if (res.status === 401 && err && err.code === 'AUTH_REQUIRED' && path !== '/api/auth/login') {
        state.auth = { ...(state.auth || {}), authenticated: false };
        if (typeof renderLogin === 'function') renderLogin();
      }
      if (err) throw new ApiError(err.message || '请求失败', err.code || 'HTTP_' + res.status, res.status, err.detail || {});
      if (res.status === 422) throw new ApiError('请求参数不完整或格式不正确', 'VALIDATION_ERROR', 422);
      throw new ApiError(`请求失败（HTTP ${res.status}）`, 'HTTP_' + res.status, res.status);
    }
    return data;
  } catch (e) {
    if (e instanceof ApiError) throw e;
    if (e.name === 'AbortError') throw new ApiError('请求超时，请检查网络或稍后重试', 'TIMEOUT', 0);
    throw new ApiError('无法连接服务：' + (e.message || '网络错误'), 'NETWORK', 0);
  } finally {
    clearTimeout(timer);
  }
}
function toast(message, type = 'info', duration = 3200) {
  const root = $('#toast-root');
  if (!root) return;
  const ic = type === 'success' ? 'checkCircle' : type === 'error' ? 'xCircle' : type === 'warn' ? 'alertTriangle' : 'info';
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.innerHTML = `${icon(ic)}<div class="toast-msg">${esc(message)}</div>`;
  root.appendChild(el);
  setTimeout(() => { el.classList.add('out'); setTimeout(() => el.remove(), 220); }, duration);
}

// ------------------------------------------------------------------ 主题
function resolveTheme() {
  if (state.theme === 'dark') return 'dark';
  if (state.theme === 'light') return 'light';
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}
function applyTheme() {
  const resolved = resolveTheme();
  document.documentElement.dataset.theme = resolved;
  document.documentElement.style.colorScheme = resolved;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', resolved === 'dark' ? '#0b0c0f' : '#ffffff');
  updateThemeButtons();
}
function setTheme(mode) {
  state.theme = mode;
  try { localStorage.setItem('sv-theme', mode); } catch (e) { /* ignore */ }
  applyTheme();
  if (state.route === 'settings' && state.settings) {
    const root = $('#page-root');
    if (root) root.innerHTML = '<div class="page-enter">' + settingsHtml() + '</div>';
  }
}
function toggleTheme() {
  setTheme(resolveTheme() === 'dark' ? 'light' : 'dark');
}
function updateThemeButtons() {
  const dark = resolveTheme() === 'dark';
  const btn = $('#theme-toggle');
  if (btn) { btn.innerHTML = icon(dark ? 'sun' : 'moon'); btn.title = dark ? '切换到浅色模式' : '切换到暗夜模式'; }
  const lbtn = $('#login-theme');
  if (lbtn) { lbtn.innerHTML = icon(dark ? 'sun' : 'moon'); lbtn.title = dark ? '切换到浅色模式' : '切换到暗夜模式'; }
  $$('.btn-theme-icon').forEach(b => { b.innerHTML = icon(dark ? 'sun' : 'moon'); });
  $$('[data-theme-option]').forEach(b => b.classList.toggle('active', b.dataset.themeOption === state.theme));
}
window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if (state.theme === 'auto') applyTheme(); });

// ------------------------------------------------------------------ 图层（Modal / Drawer / Sheet）
const layerStack = [];
function pushLayer(el, onClose) {
  const root = $('#modal-root');
  root.appendChild(el);
  layerStack.push({ el, onClose });
  document.body.style.overflow = 'hidden';
}
function removeLayer(el) {
  const idx = layerStack.findIndex(x => x.el === el);
  if (idx >= 0) {
    const [layer] = layerStack.splice(idx, 1);
    layer.el.remove();
    if (typeof layer.onClose === 'function') { try { layer.onClose(); } catch (e) { /* ignore */ } }
  }
  if (!layerStack.length) document.body.style.overflow = '';
  else {
    const top = layerStack[layerStack.length - 1];
    if (top.el.classList.contains('drawer-overlay')) document.body.style.overflow = 'hidden';
  }
}
function closeAllLayers() {
  while (layerStack.length) removeLayer(layerStack[layerStack.length - 1].el);
}
function closeTopLayer(force = false) {
  if (!layerStack.length) return false;
  const top = layerStack[layerStack.length - 1];
  if (typeof top.onClose === 'function' && top.onClose.close) {
    if (!force) { top.onClose.close(); return true; }
  }
  removeLayer(top.el);
  return true;
}
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && layerStack.length) {
    e.preventDefault();
    const top = layerStack[layerStack.length - 1];
    if (top.el.dataset.closable === '0') return;
    if (typeof top.el._onEscape === 'function') top.el._onEscape();
    else removeLayer(top.el);
  }
});

function openModal({ title = '', subtitle = '', body = '', footer = '', wide = false, modalClass = '', onMount = null, dismissible = true }) {
  const overlay = document.createElement('div');
  overlay.className = 'overlay';
  overlay.dataset.dismissible = dismissible ? '1' : '0';
  overlay.innerHTML = `<div class="modal ${wide ? 'wide' : ''} ${modalClass}" role="dialog" aria-modal="true">
    ${title ? `<div class="modal-head"><div><h2>${title}</h2>${subtitle ? `<p>${subtitle}</p>` : ''}</div>${dismissible ? `<button class="icon-btn ghost sm" data-action="close-modal" aria-label="关闭">${icon('x')}</button>` : ''}</div>` : ''}
    <div class="modal-body">${body}</div>
    ${footer ? `<div class="modal-foot">${footer}</div>` : ''}
  </div>`;
  overlay.addEventListener('click', e => {
    if (e.target === overlay && overlay.dataset.dismissible !== '0') removeLayer(overlay);
  });
  pushLayer(overlay, { close: () => { if (overlay.dataset.dismissible === '0') return; removeLayer(overlay); } });
  if (onMount) onMount(overlay, () => removeLayer(overlay));
  return overlay;
}
function closeModal() {
  const top = layerStack[layerStack.length - 1];
  if (top) removeLayer(top.el);
}
function confirmDialog({ title = '确认操作', message = '', confirmText = '确认', cancelText = '取消', danger = true }) {
  return new Promise(resolve => {
    let settled = false;
    const done = v => { if (settled) return; settled = true; resolve(v); };
    const overlay = document.createElement('div');
    overlay.className = 'overlay';
    overlay.innerHTML = `<div class="modal" style="width:min(430px,100%)" role="alertdialog">
      <div class="modal-head"><div><h2>${esc(title)}</h2></div></div>
      <div class="modal-body"><div style="font-size:13.5px;line-height:1.7;color:var(--text-2)">${esc(message)}</div></div>
      <div class="modal-foot"><button class="btn" data-cf="no">${esc(cancelText)}</button><button class="btn ${danger ? 'btn-danger' : 'btn-primary'}" data-cf="yes">${esc(confirmText)}</button></div>
    </div>`;
    overlay.addEventListener('click', e => {
      if (e.target === overlay) { done(false); removeLayer(overlay); }
      const b = e.target.closest('[data-cf]');
      if (b) { done(b.dataset.cf === 'yes'); removeLayer(overlay); }
    });
    overlay._onEscape = () => { done(false); removeLayer(overlay); };
    pushLayer(overlay, null);
  });
}

// 作品详情抽屉（全局复用，支持根据 state.currentWork 重绘）
function openWorkDrawerShell() {
  const overlay = document.createElement('div');
  overlay.className = 'drawer-overlay';
  overlay.innerHTML = `<div class="drawer wide" id="work-drawer" role="dialog" aria-modal="true"></div>`;
  overlay.addEventListener('click', e => { if (e.target === overlay) removeLayer(overlay); });
  pushLayer(overlay, { close: () => removeLayer(overlay) });
  return overlay;
}
function workDrawerBodyEl() { return $('#work-drawer'); }

function openTaskDrawerShell() {
  const overlay = document.createElement('div');
  overlay.className = 'drawer-overlay';
  overlay.innerHTML = `<div class="drawer" id="task-drawer" role="dialog" aria-modal="true"></div>`;
  overlay.addEventListener('click', e => { if (e.target === overlay) removeLayer(overlay); });
  pushLayer(overlay, { close: () => removeLayer(overlay) });
  return overlay;
}

// ------------------------------------------------------------------ 应用外壳与路由
function renderShell() {
  const navItems = [
    ['overview', '总览', 'dashboard'], ['works', '作品库', 'works'], ['live', '直播采集', 'live'], ['tasks', '任务中心', 'tasks'],
    ['subscriptions', '订阅监测', 'bell'], ['rules', '规则中心', 'layers'], ['identity', '身份与风控', 'shield'], ['storage', '云存储', 'cloud'], ['settings', '设置', 'settings'],
  ];
  const app = $('#app');
  app.innerHTML = `<div class="shell">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-mark"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M3 14c2.4-5 4.8-5 7.2 0s4.8 5 8.6-1.6"/><circle cx="17.8" cy="17.6" r="1.8" fill="currentColor" stroke="none"/></svg></div>
        <div><div class="brand-name">流藏</div><div class="brand-sub">StreamVault</div></div>
      </div>
      <div class="side-cta"><button class="btn btn-primary btn-block" data-action="collect-open">${icon('plus')}新建采集</button></div>
      <div class="nav-list">
        ${navItems.slice(0, 4).map(([key, label, ic]) => `<button class="nav-item" data-nav="${key}" data-route="${key}">${icon(ic)}<span>${label}</span>${key === 'tasks' ? '<span class="nav-badge" id="badge-tasks" style="display:none">0</span>' : key === 'live' ? '<span class="nav-badge" id="badge-live" style="display:none">0</span>' : ''}</button>`).join('')}
      </div>
      <div class="side-section">管理</div>
      <div class="nav-list">
        ${navItems.slice(4).map(([key, label, ic]) => `<button class="nav-item" data-nav="${key}" data-route="${key}">${icon(ic)}<span>${label}</span></button>`).join('')}
      </div>
      <div class="sidebar-foot">
        <div class="side-status">
          <span class="dot" id="side-conn-dot"></span>
          <div><strong id="side-conn-text">正在连接实时事件…</strong><small>流藏 StreamVault v1.0 · 密码保护</small></div>
        </div>
        ${state.auth && state.auth.enabled ? `<button class="btn btn-sm btn-ghost btn-block" data-action="logout" style="margin-top:8px;justify-content:center;color:var(--text-3)">${icon('logout')}退出登录</button>` : ''}
      </div>
    </aside>
    <div class="main">
      <header class="topbar">
        <div class="mobile-brand">
          <div class="brand-mark"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M3 14c2.4-5 4.8-5 7.2 0s4.8 5 8.6-1.6"/></svg></div>
          <span>流藏</span>
        </div>
        <div class="topbar-title"><h1 id="page-title">总览</h1><p id="page-sub"></p></div>
        <div class="topbar-actions">
          <span class="conn-pill"><span class="dot" id="conn-dot"></span><span id="conn-text">连接中</span></span>
          <button class="btn btn-primary desktop-only" data-action="collect-open">${icon('plus')}新建采集</button>
          <button class="icon-btn" id="theme-toggle" data-action="theme-toggle" title="切换主题"></button>
        </div>
        <div class="mobile-header-actions">
          <button class="icon-btn" data-action="open-more" aria-label="更多功能">${icon('more')}</button>
          <button class="icon-btn btn-theme-icon" data-action="theme-toggle" aria-label="切换主题"></button>
        </div>
      </header>
      <main class="content" id="page-root"></main>
    </div>
  </div>
  <nav class="bottom-nav" aria-label="主导航">
    <button class="bn-item" data-nav="overview" data-route="overview">${icon('dashboard')}<span>总览</span></button>
    <button class="bn-item" data-nav="works" data-route="works">${icon('works')}<span>作品</span></button>
    <button class="bn-item bn-center" data-action="collect-open"><span class="fab">${icon('plus')}</span><span>采集</span></button>
    <button class="bn-item" data-nav="live" data-route="live">${icon('live')}<span>直播</span><span class="bn-badge" id="bn-badge-live" style="display:none">0</span></button>
    <button class="bn-item" data-action="open-more" id="bn-more">${icon('more')}<span>更多</span></button>
  </nav>`;
  updateThemeButtons();
  updateConnUI();
  syncNav();
}
function parseRoute() {
  const h = location.hash.replace(/^#\/?/, '').split('?')[0];
  return ROUTES[h] ? h : 'overview';
}
function navigate(route) {
  if (!ROUTES[route]) route = 'overview';
  if (parseRoute() === route && state.route === route) { onRouteChange(); return; }
  location.hash = '#/' + route;
}
function syncNav() {
  const r = state.route;
  $$('.nav-item').forEach(el => el.classList.toggle('active', el.dataset.nav === r));
  const bottomMap = { overview: 'overview', works: 'works', live: 'live' };
  $$('.bn-item[data-nav]').forEach(el => el.classList.toggle('active', bottomMap[r] === el.dataset.nav));
  const moreBtn = $('#bn-more');
  if (moreBtn) moreBtn.classList.toggle('active', MOBILE_MORE.includes(r));
  const [title, sub] = ROUTES[r] || ROUTES.overview;
  const pt = $('#page-title'), ps = $('#page-sub');
  if (pt) pt.textContent = title;
  if (ps) ps.textContent = sub;
  document.title = `${title} · 流藏 StreamVault`;
}
function clearPageTimers() {
  Object.values(state.timers).forEach(t => { if (t) { clearInterval(t); clearTimeout(t); } });
  state.timers = {};
}
function onRouteChange() {
  const r = parseRoute();
  state.route = r;
  clearPageTimers();
  clearPageRefresh();
  if (r !== 'live') { state.live.detailId = null; }
  if (r !== 'rules') { state.rules.selected = null; state.rules.dirty = false; }
  if (state.moreOpen) closeMoreSheet();
  syncNav();
  window.scrollTo({ top: 0, behavior: 'instant' in window ? 'instant' : 'auto' });
  loadRoute(r, { reset: true });
}

async function loadRoute(route, { reset = false, silent = false } = {}) {
  if (route === 'overview') return loadOverview(silent);
  if (route === 'works') return loadWorks(reset || !state.works.loaded, silent);
  if (route === 'live') return loadLive(reset, silent);
  if (route === 'tasks') return loadTasks(reset, silent);
  if (route === 'subscriptions') return loadSubscriptions(silent);
  if (route === 'rules') return loadRules(silent);
  if (route === 'identity') return loadIdentities(silent);
  if (route === 'storage') return loadStorage(silent);
  if (route === 'settings') return loadSettings(silent);
}

function updateConnUI() {
  const on = state.connected;
  const label = on ? '实时连接正常' : '实时连接断开，自动重连中';
  const cdot = $('#conn-dot'), ctext = $('#conn-text');
  if (cdot) { cdot.className = 'dot' + (on ? ' pulse' : ' offline'); }
  if (ctext) ctext.textContent = on ? '实时同步中' : '重连中…';
  const sdot = $('#side-conn-dot'), stext = $('#side-conn-text');
  if (sdot) sdot.className = 'dot' + (on ? ' pulse' : ' offline');
  if (stext) stext.textContent = on ? '游客态运行中' : '实时连接重连中…';
}
function updateBadges() {
  const tasks = state.badges.tasks, live = state.badges.live;
  const bt = $('#badge-tasks'), bl = $('#badge-live'), bnl = $('#bn-badge-live');
  if (bt) { bt.style.display = tasks ? 'inline-grid' : 'none'; bt.textContent = tasks > 99 ? '99+' : tasks; bt.classList.toggle('muted', !tasks); }
  if (bl) { bl.style.display = live ? 'inline-grid' : 'none'; bl.textContent = live; }
  if (bnl) { bnl.style.display = live ? 'grid' : 'none'; bnl.textContent = live; }
}
async function refreshGlobalBadges() {
  try {
    const [tasks, live] = await Promise.all([
      api('/api/tasks?status=active&limit=50').catch(() => null),
      api('/api/live/sessions?active_only=true&limit=50').catch(() => null),
    ]);
    state.badges.tasks = tasks ? tasks.items.length : state.badges.tasks;
    state.badges.live = live ? live.items.length : state.badges.live;
    updateBadges();
  } catch (e) { /* ignore */ }
}

// ------------------------------------------------------------------ SSE 实时事件
const EVENT_NAMES = [
  'task.created', 'task.started', 'task.progress', 'task.log', 'task.retry', 'task.finished',
  'download.progress', 'download.completed', 'download.failed',
  'work.collected', 'comments.collected',
  'live.session', 'live.room', 'live.recording', 'live.segment', 'live.segment_rotated', 'live.segment_rotating', 'live.danmaku', 'live.ending', 'live.ended', 'live.reconnecting', 'live.log', 'live.status',
  'subscription.checked', 'subscription.updated', 'identity.updated', 'rule.updated', 'storage.synced', 'risk',
];
let sse = null;
const routeRefreshTimers = {};
const badgeRefreshDebounced = debounce(refreshGlobalBadges, 1800);
function clearPageRefresh() { Object.keys(routeRefreshTimers).forEach(k => { clearTimeout(routeRefreshTimers[k]); delete routeRefreshTimers[k]; }); }
function scheduleRoute(key, fn, delay = 700) {
  clearTimeout(routeRefreshTimers[key]);
  routeRefreshTimers[key] = setTimeout(() => { delete routeRefreshTimers[key]; fn(); }, delay);
}
function isTypingInPage() {
  const ae = document.activeElement;
  if (!ae) return false;
  const tag = ae.tagName;
  if (tag !== 'INPUT' && tag !== 'TEXTAREA' && tag !== 'SELECT') return false;
  return $('#page-root')?.contains(ae) && ae.type !== 'checkbox' && ae.type !== 'radio' && ae.type !== 'button';
}
function connectSSE() {
  if (sse) sse.close();
  try {
    sse = new EventSource('/api/events');
  } catch (e) {
    setTimeout(connectSSE, 3000);
    return;
  }
  sse.onopen = () => { state.connected = true; updateConnUI(); };
  sse.onerror = () => { state.connected = false; updateConnUI(); };
  const handler = (name, raw) => {
    let data = {};
    try { data = raw ? JSON.parse(raw) : {}; } catch (e) { data = {}; }
    handleBusEvent(name, data);
  };
  EVENT_NAMES.forEach(name => sse.addEventListener(name, e => handler(name, e.data)));
  sse.onmessage = e => handler('message', e.data);
}
function handleBusEvent(name, data) {
  if (!name) return;
  badgeRefreshDebounced();
  // 直播事件
  if (name.startsWith('live.')) {
    if (state.route === 'live') {
      if (state.live.detailId) {
        if (name === 'live.danmaku' && Number(data.session_id) === Number(state.live.detailId)) {
          scheduleRoute('dm', () => pollDanmaku(), 350);
        }
        scheduleRoute('liveDetail', () => refreshLiveDetail(true), 650);
      } else {
        scheduleRoute('liveList', () => loadLive(false, true), 900);
      }
    }
    return;
  }
  // 下载事件
  if (name.startsWith('download.')) {
    if (state.route === 'tasks') scheduleRoute('tasks', () => { if (!isTypingInPage()) loadTasks(true, true); }, 700);
    else if (state.route === 'works') scheduleRoute('works', () => { if (!isTypingInPage()) loadWorks(true, true); }, 900);
    else if (state.route === 'overview') scheduleRoute('overview', () => loadOverview(true), 900);
    if (state.currentTask && layerStack.some(l => l.el.querySelector('#task-drawer'))) scheduleRoute('taskDrawer', () => refreshTaskDrawer(true), 650);
    if (state.currentWork && layerStack.some(l => l.el.querySelector('#work-drawer')) && data.work_id === state.currentWork.work.work_id) scheduleRoute('workDrawer', () => refreshWorkDrawer(true), 800);
    return;
  }
  // 任务事件
  if (name.startsWith('task.')) {
    if (state.route === 'tasks') scheduleRoute('tasks', () => { if (!isTypingInPage()) loadTasks(true, true); }, 700);
    else if (state.route === 'overview') scheduleRoute('overview', () => loadOverview(true), 1000);
    if (state.currentTask && layerStack.some(l => l.el.querySelector('#task-drawer'))) scheduleRoute('taskDrawer', () => refreshTaskDrawer(true), 600);
    return;
  }
  if (name === 'work.collected' || name === 'comments.collected') {
    if (state.route === 'works' && !isTypingInPage()) scheduleRoute('works', () => loadWorks(true, true), 1000);
    if (state.route === 'overview') scheduleRoute('overview', () => loadOverview(true), 1000);
    if (state.route === 'tasks' && !isTypingInPage()) scheduleRoute('tasks', () => loadTasks(true, true), 800);
    return;
  }
  if (name.startsWith('subscription.')) {
    if (state.route === 'subscriptions') scheduleRoute('subs', () => { if (!isTypingInPage()) loadSubscriptions(true); }, 800);
    if (state.route === 'tasks' && !isTypingInPage()) scheduleRoute('tasks', () => loadTasks(true, true), 800);
    return;
  }
  if (name === 'rule.updated') {
    if (state.route === 'rules' && !state.rules.selected && !isTypingInPage()) scheduleRoute('rules', () => loadRules(true), 600);
    return;
  }
  if (name === 'identity.updated') {
    if (state.route === 'identity') scheduleRoute('identity', () => { if (!isTypingInPage()) loadIdentities(true); }, 500);
    return;
  }
  if (name === 'storage.synced') {
    if (state.route === 'storage') scheduleRoute('storage', () => loadStorage(true), 600);
    return;
  }
}

// ------------------------------------------------------------------ 总览页面
async function loadOverview(silent = false) {
  const root = $('#page-root');
  if (!silent) root.innerHTML = overviewSkeleton();
  try {
    const data = await api('/api/overview');
    state.overview = data;
    state.badges.tasks = data.active_tasks || 0;
    state.badges.live = data.active_live || 0;
    updateBadges();
    if (state.route === 'overview') { root.innerHTML = '<div class="page-enter">' + overviewHtml(data) + '</div>'; }
  } catch (e) {
    if (state.route === 'overview') root.innerHTML = emptyState('alertTriangle', '加载失败', e.message, `<button class="btn" data-action="refresh-page">${icon('refresh')}重试</button>`);
  }
}
function overviewSkeleton() {
  return `<div class="page-enter">
    <div class="skeleton" style="height:54px;border-radius:12px;margin-bottom:12px"></div>
    <div class="sk-stat-grid">${'<div class="skeleton sk-stat"></div>'.repeat(4)}</div>
    <div class="overview-grid">
      <div class="card card-pad"><div class="skeleton sk-title" style="margin-bottom:12px"></div><div class="mini-work-grid">${'<div class="skeleton" style="height:60px;border-radius:9px"></div>'.repeat(4)}</div></div>
      <div class="sk-box"><div class="skeleton sk-line" style="width:35%"></div><div class="skeleton" style="height:38px"></div><div class="skeleton" style="height:38px"></div><div class="skeleton" style="height:38px"></div></div>
    </div>
  </div>`;
}
function overviewHtml(d) {
  const st = d.storage || {};
  const totalBytes = (st.media_bytes || 0) + (st.recording_bytes || 0);
  const hf = d.storage_status || {};
  const limits = d.limits || {};
  const platforms = d.platforms || [];
  const works = d.recent_works || [];
  const tasks = d.recent_tasks || [];
  const sessions = d.live_sessions || [];
  const risk = d.risk_events || [];
  const running = d.running_tasks || 0;
  return `
  <div class="command-bar">
    <div class="command-copy">
      <span class="command-icon">${icon('sparkles')}</span>
      <div><strong>采集工作台</strong><span class="sub">抖音 / 快手 · 游客态优先 · 断点续传</span></div>
    </div>
    <div class="quick-capture">
      <div class="input-wrap">${icon('link')}<input class="input" id="quick-url" placeholder="粘贴作品 / 主页 / 直播间链接，立即解析" autocomplete="off" aria-label="快速采集链接"></div>
      <button class="btn btn-primary" data-action="quick-collect">${icon('sparkles')}解析采集</button>
    </div>
    <div class="command-actions"><button class="btn btn-sm" data-action="route-live">${icon('live')}直播录制</button></div>
  </div>
  <div class="stat-grid">
    <div class="stat-card card">
      <div class="stat-top"><span class="stat-label">已入库作品</span><span class="stat-icon">${icon('works')}</span></div>
      <div class="stat-value">${fmtNum(st.works || 0)}<small>条</small></div>
      <div class="stat-foot">${icon('clock')}<span>今日新增 ${d.works_today || 0} 条 · 评论 ${fmtNum(st.comments || 0)}</span></div>
    </div>
    <div class="stat-card card">
      <div class="stat-top"><span class="stat-label">本地归档占用</span><span class="stat-icon green">${icon('database')}</span></div>
      <div class="stat-value">${fmtBytes(totalBytes)}</div>
      <div class="stat-foot">${icon('live')}<span>录像 ${fmtBytes(st.recording_bytes || 0)} · 弹幕 ${fmtNum(st.danmaku || 0)} 条</span></div>
    </div>
    <div class="stat-card card">
      <div class="stat-top"><span class="stat-label">活跃任务</span><span class="stat-icon warn">${icon('activity')}</span></div>
      <div class="stat-value">${d.active_tasks || 0}<small>${running ? `运行中 ${running}` : '个'}</small></div>
      <div class="stat-foot">${icon('checkCircle')}<span>已完成 ${d.completed_tasks || 0} · 失败 ${d.failed_tasks || 0}</span></div>
    </div>
    <div class="stat-card card">
      <div class="stat-top"><span class="stat-label">直播与订阅</span><span class="stat-icon purple">${icon('radio')}</span></div>
      <div class="stat-value">${d.active_live || 0}<small>路直播</small></div>
      <div class="stat-foot">${icon('bell')}<span>启用订阅 ${d.subscriptions || 0} 个</span></div>
    </div>
  </div>
  <div class="overview-grid">
    <div>
      <div class="section-head"><div><h2>最近入库</h2><div class="sub">最新采集保存的作品</div></div><button class="btn btn-sm btn-ghost" data-action="route-works">查看全部 ${icon('chevronRight')}</button></div>
      ${works.length ? `<div class="mini-work-grid">${works.slice(0, 4).map(w => `
        <button class="mini-work" data-action="open-work" data-platform="${esc(w.platform)}" data-work-id="${esc(w.work_id)}">
          <div class="thumb">${coverHtml(w.cover_url, w.title)}</div>
          <div class="info">
            <div class="t">${esc(w.title || w.desc_text || w.work_id)}</div>
            <div class="m">${platformBadge(w.platform)}<span class="m-author">${esc(w.author_name || '未知作者')}</span></div>
            <div class="m">${workStatusBadge(w.download_status)}<span>${fmtRel(w.collected_at)}</span></div>
          </div>
        </button>`).join('')}</div>` : `<div class="card">${emptyState('inbox', '还没有采集过作品', '粘贴抖音或快手作品链接，几秒钟即可完成入库。', `<button class="btn btn-primary btn-sm" data-action="collect-open">${icon('plus')}新建采集</button>`)}</div>`}
      <div class="section-head"><div><h2>直播录制</h2><div class="sub">录制中的会话与自动恢复状态</div></div><button class="btn btn-sm btn-ghost" data-action="route-live">直播采集 ${icon('chevronRight')}</button></div>
      <div class="card">
        ${sessions.length ? sessions.slice(0, 4).map(s => `<div class="live-mini-row" data-action="open-live-session" data-id="${s.id}">
          <span class="dot ${s.status === 'live' ? 'pulse' : 'warn'}"></span>
          <div class="tm"><strong>${esc(s.title || '直播录制')}</strong><span>${esc(PLATFORM_NAME[s.platform] || s.platform)} · ${esc(s.anchor_name || '')} · ${fmtBytes(s.segments_bytes || 0)}</span></div>
          <span class="badge ${s.status === 'live' ? 'green' : s.status === 'reconnecting' ? 'warn' : 'blue'}">${esc(s.status === 'live' ? '录制中' : s.status === 'reconnecting' ? '重连中' : s.status === 'starting' ? '启动中' : s.status)}</span>
        </div>`).join('') : `<div class="empty compact"><div class="empty-icon">${icon('live')}</div><strong>当前没有活跃录制</strong><p>在「直播采集」发现直播间，选择画质即可录制并采集分类弹幕。</p><button class="btn btn-soft btn-sm" data-action="route-live">${icon('radio')}去看看谁在直播</button></div>`}
      </div>
    </div>
    <div>
      <div class="section-head"><div><h2>最近任务</h2><div class="sub">后台任务队列</div></div><button class="btn btn-sm btn-ghost" data-action="route-tasks">任务中心 ${icon('chevronRight')}</button></div>
      <div class="card list-card">
        ${tasks.length ? tasks.slice(0, 6).map(t => `<div class="task-mini-row" data-action="open-task" data-id="${t.id}">
          ${taskTypeIcon(t.type)}
          <div class="tm"><strong>${esc(t.title)}</strong><span>${esc(typeLabel(t.type))} · ${fmtRel(t.updated_at)}</span></div>
          ${statusBadge(t.status)}
        </div>`).join('') : `<div style="padding:20px 14px;text-align:center;font-size:12px;color:var(--text-3)">暂无任务记录</div>`}
      </div>
      <div class="section-head"><div><h2>运行环境</h2></div></div>
      <div class="card storage-mini">
        <div class="row"><span>平台接入</span><span>${platforms.map(p => `${esc(PLATFORM_NAME[p.platform] || p.platform)} <b>${p.works}</b>`).join(' · ') || '抖音 · 快手'}</span></div>
        <div class="row"><span>游客态优先</span><span class="badge green">已启用</span></div>
        ${Object.entries(limits).map(([p, l]) => `<div class="row"><span>${esc(PLATFORM_NAME[p] || p)} 限流</span><span>${l.rate_per_second}/s · 冷却 ${l.cooldown_remaining_s || 0}s</span></div>`).join('')}
        <div class="row"><span>Hugging Face Bucket</span><span>${hf.writable ? `<span class="badge green">已连接</span>` : `<span class="badge outline">未配置</span>`}</span></div>
        <div class="mini-actions">
          <button class="btn btn-sm btn-soft" data-action="route-storage">${icon('cloud')}云存储</button>
          <button class="btn btn-sm" data-action="route-identity">${icon('shield')}风控状态</button>
        </div>
      </div>
      ${risk.length ? `<div class="section-head"><div><h2>最近风控事件</h2><div class="sub">自动冷却与游客身份刷新记录</div></div></div>
      <div class="card card-pad risk-mini-list">
        ${risk.slice(0, 4).map(r => `<div class="risk-mini"><span class="badge ${r.kind === 'risk_control' || r.kind === 'error' ? 'red' : 'warn'}">${esc(r.kind)}</span><div class="rm-main"><div>${esc(r.message)}</div><small>${esc(PLATFORM_NAME[r.platform] || r.platform || '系统')} · ${fmtRel(r.created_at)}</small></div></div>`).join('')}
      </div>` : ''}
    </div>
  </div>`;
}

// ------------------------------------------------------------------ 作品库
async function loadWorks(reset = true, silent = false) {
  const root = $('#page-root');
  const w = state.works;
  if (reset) { w.offset = 0; }
  w.loading = true;
  const aeAtStart = document.activeElement;
  const searchFocused = !!(aeAtStart && aeAtStart.id === 'works-search');
  const searchCaret = searchFocused ? (aeAtStart.selectionStart ?? w.search.length) : null;
  if (!silent && (reset || !w.items.length)) root.innerHTML = worksPageSkeleton();
  try {
    const params = new URLSearchParams();
    if (w.platform) params.set('platform', w.platform);
    if (w.work_type) params.set('work_type', w.work_type);
    if (w.search) params.set('search', w.search);
    params.set('order', w.order);
    params.set('limit', '24');
    params.set('offset', String(w.offset || 0));
    const res = await api('/api/works?' + params.toString());
    if (reset) { w.items = res.items; w.offset = res.items.length; }
    else { w.items = w.items.concat(res.items); w.offset = w.items.length; }
    w.total = res.total; w.loaded = true; w.loading = false;
    if (state.route === 'works') {
      root.innerHTML = '<div class="page-enter">' + worksHtml() + '</div>';
      const inp = $('#works-search');
      if (inp && !searchFocused) inp.value = w.search;
      if (inp && searchFocused) { inp.focus(); try { inp.setSelectionRange(searchCaret, searchCaret); } catch (e) { /* ignore */ } }
    }
  } catch (e) {
    w.loading = false;
    if (state.route === 'works') root.innerHTML = emptyState('alertTriangle', '作品库加载失败', e.message, `<button class="btn" data-action="refresh-page">${icon('refresh')}重试</button>`);
  }
}
function worksPageSkeleton() {
  return `<div class="page-enter">
    <div class="filter-bar card toolbar-skeleton"><div class="skeleton" style="height:32px;flex:1;max-width:300px;border-radius:8px"></div><div class="skeleton" style="height:28px;width:64px;border-radius:99px"></div><div class="skeleton" style="height:28px;width:64px;border-radius:99px"></div><div class="skeleton" style="height:30px;width:96px;border-radius:8px;margin-left:auto"></div></div>
    ${skeletonCards(10)}
  </div>`;
}
function workStats(w) {
  const s = w.stats || {};
  return {
    likes: Number(s.digg ?? s.likes ?? s.digg_count ?? 0),
    comments: Number(s.comment ?? s.comments ?? s.comment_count ?? w.comments_count ?? 0),
    collects: Number(s.collect ?? s.collects ?? s.favorites ?? s.favorite_count ?? 0),
    shares: Number(s.share ?? s.shares ?? s.share_count ?? 0),
    plays: Number(s.play ?? s.plays ?? s.play_count ?? 0),
  };
}
function workCardHtml(w) {
  const stats = workStats(w);
  const isImg = w.work_type === 'image';
  const dur = w.duration_ms ? `${Math.floor(w.duration_ms / 1000 / 60)}:${String(Math.floor(w.duration_ms / 1000) % 60).padStart(2, '0')}` : '';
  return `<article class="work-card" data-action="open-work" data-platform="${esc(w.platform)}" data-work-id="${esc(w.work_id)}" tabindex="0">
    <div class="work-cover">
      ${coverHtml(w.cover_url, w.title)}
      <div class="cover-top">${platformBadge(w.platform)}<span class="glass-badge">${isImg ? `${icon('image')}图文` : `${icon('video')}视频`}</span></div>
      <div class="cover-bottom">
        <span class="glass-badge">${workStatusBadge(w.download_status)}</span>
        ${dur ? `<span class="glass-badge">${dur}</span>` : ''}
      </div>
    </div>
    <div class="work-body">
      <div class="work-title">${esc(w.title || w.desc_text || w.work_id)}</div>
      <div class="work-author"><span class="avatar" style="display:inline-grid;place-items:center;font-size:9px;color:var(--text-3);overflow:hidden">${w.author_avatar ? `<img src="${esc(w.author_avatar)}" referrerpolicy="no-referrer" loading="lazy" onerror="this.style.display='none'">` : ''}</span><span>${esc(w.author_name || '未知作者')}</span></div>
      <div class="work-meta">
        <div class="metrics">
          <span>${icon('heart')}${fmtNum(stats.likes)}</span>
          <span>${icon('comment')}${fmtNum(stats.comments)}</span>
        </div>
        <span>${fmtRel(w.collected_at)}</span>
      </div>
    </div>
  </article>`;
}
function worksHtml() {
  const w = state.works;
  const hasFilter = !!(w.search || w.platform || w.work_type);
  return `
  <div class="filter-bar card">
    <div class="input-wrap search-box">${icon('search')}<input class="input" id="works-search" placeholder="搜索标题、作者或作品 ID…" value="${esc(w.search)}" autocomplete="off"></div>
    <div class="chip-row scroll-x">
      ${[['', '全部平台'], ['douyin', '抖音'], ['kuaishou', '快手']].map(([v, l]) => `<button class="chip ${w.platform === v ? 'active' : ''}" data-action="works-platform" data-value="${v}">${l}</button>`).join('')}
    </div>
    <div class="filter-selects">
      <select class="select input-sm" id="works-type" aria-label="作品类型">
        <option value="" ${w.work_type === '' ? 'selected' : ''}>全部类型</option>
        <option value="video" ${w.work_type === 'video' ? 'selected' : ''}>视频</option>
        <option value="image" ${w.work_type === 'image' ? 'selected' : ''}>图文</option>
      </select>
      <select class="select input-sm" id="works-order" aria-label="排序方式">
        <option value="updated_at DESC" ${w.order === 'updated_at DESC' ? 'selected' : ''}>最近更新</option>
        <option value="create_time DESC" ${w.order === 'create_time DESC' ? 'selected' : ''}>最新发布</option>
        <option value="collected_at DESC" ${w.order === 'collected_at DESC' ? 'selected' : ''}>最近入库</option>
      </select>
      <button class="icon-btn sm" data-action="works-refresh" title="刷新" aria-label="刷新作品库">${icon('refresh')}</button>
    </div>
  </div>
  <div class="result-count">
    <span>共 <b>${fmtNum(w.total)}</b> 条作品${w.search ? ` · 搜索「${esc(w.search)}」` : ''}${w.loading ? ' <span class="spinner" style="width:12px;height:12px;vertical-align:-2px;margin-left:4px"></span>' : ''}</span>
    ${hasFilter ? `<button class="btn btn-sm btn-ghost" data-action="works-clear">${icon('x')}清空筛选</button>` : `<span class="muted">${w.order === 'updated_at DESC' ? '按最近更新排序' : w.order === 'create_time DESC' ? '按最新发布排序' : '按最近入库排序'}</span>`}
  </div>
  ${w.items.length ? `<div class="works-grid">${w.items.map(workCardHtml).join('')}</div>
    ${w.items.length < w.total ? `<div class="load-more-wrap"><button class="btn btn-soft" data-action="works-more" ${w.loading ? 'disabled' : ''}>${w.loading ? '<span class="spinner"></span>加载中…' : `加载更多（剩余 ${w.total - w.items.length} 条）`}</button></div>` : `<div class="load-more-wrap muted-line">已展示全部作品</div>`}`
    : emptyState('works', hasFilter ? '没有符合条件的作品' : '作品库还是空的', w.search ? '试试更换关键词或清空筛选条件。' : '粘贴抖音或快手作品链接开始采集，支持视频、图文、评论与评论图片。', `${hasFilter ? `<button class="btn btn-sm" data-action="works-clear">清空筛选</button>` : ''}<button class="btn btn-primary btn-sm" data-action="collect-open">${icon('plus')}新建采集</button>`)}
  `;
}

// ------------------------------------------------------------------ 作品详情
async function openWorkDetail(platform, workId) {
  state.currentWork = null; state.workTab = 'media'; state.workDrawerScroll = 0;
  const overlay = openWorkDrawerShell();
  const drawer = $('#work-drawer');
  drawer.innerHTML = `<div class="drawer-head"><div class="dh-main"><div class="skeleton sk-line" style="width:65%;height:18px;margin-bottom:10px"></div><div class="skeleton sk-line" style="width:35%"></div></div><button class="icon-btn ghost sm" data-action="close-drawer">${icon('x')}</button></div>
    <div class="drawer-body"><div class="skeleton" style="height:200px;border-radius:14px"></div><div class="sk-row"><div class="skeleton" style="flex:1;height:58px;border-radius:10px"></div><div class="skeleton" style="flex:1;height:58px;border-radius:10px"></div><div class="skeleton" style="flex:1;height:58px;border-radius:10px"></div></div><div class="skeleton" style="height:110px;border-radius:12px"></div></div>`;
  try {
    const data = await api(`/api/works/${encodeURIComponent(platform)}/${encodeURIComponent(workId)}`);
    state.currentWork = data;
    renderWorkDrawer();
  } catch (e) {
    if (drawer.isConnected) drawer.innerHTML = `<div class="drawer-head"><div class="dh-main"><h2>加载失败</h2></div><button class="icon-btn ghost sm" data-action="close-drawer">${icon('x')}</button></div><div class="drawer-body">${emptyState('alertTriangle', '无法打开作品详情', e.message)}</div>`;
  }
}
async function refreshWorkDrawer(silent = false) {
  if (!state.currentWork) return;
  const { platform, work_id } = state.currentWork.work;
  try {
    const data = await api(`/api/works/${encodeURIComponent(platform)}/${encodeURIComponent(work_id)}`);
    const oldTree = state.currentWork.comments;
    // 保留已经展开加载的全部二级回复
    const replyMap = {};
    (oldTree?.items || []).forEach(r => { replyMap[r.comment_id] = r; });
    data.comments.items.forEach(r => {
      const old = replyMap[r.comment_id];
      if (old && old._expanded && old.replies?.length) { r.replies = old.replies; r._expanded = true; r._repliesTotal = old._repliesTotal; }
    });
    data.comments._rootTotal = Math.max(oldTree?._rootTotal || 0, data.comments.items.length);
    state.currentWork = data;
    if (document.querySelector('#work-drawer')) renderWorkDrawer();
  } catch (e) { if (!silent) toast(e.message, 'error'); }
}
function renderWorkDrawer(preserveScroll = true) {
  const drawer = $('#work-drawer');
  if (!drawer || !state.currentWork) return;
  const d = state.currentWork;
  const w = d.work; const stats = workStats(w); const media = w.media || {};
  const assets = d.assets || []; const downloads = d.downloads || [];
  const tree = d.comments || { items: [], total: 0, root_total: 0, has_more: false };
  const scrollEl = drawer.querySelector('.drawer-body');
  const oldScroll = preserveScroll && scrollEl ? scrollEl.scrollTop : 0;
  const pendingJobs = downloads.filter(j => j.status !== 'completed');
  const qualityList = (media.qualities || []).map(q => q.label || q.quality).filter(Boolean);
  const commentStatusMap = { completed: ['已完成', 'green'], partial: ['部分完成', 'warn'], failed: ['采集失败', 'red'], collecting: ['采集中', 'blue'] };
  const cst = commentStatusMap[w.comments_status] || null;
  const tab = state.workTab;
  let tabBody = '';
  if (tab === 'media') {
    tabBody = `
      ${assets.length ? `<div class="asset-grid">${assets.map(a => assetCardHtml(a, w)).join('')}</div>` : emptyState('inbox', '暂无本地媒体', '该作品可能只采集了元数据与评论，或下载任务尚未完成。')}
      ${pendingJobs.length ? `<div><div class="section-head" style="margin:6px 0 8px"><h2 style="font-size:13.5px">下载队列</h2><span class="badge">${pendingJobs.length}</span></div><div class="card card-pad" style="padding:4px 14px">${pendingJobs.map(j => downloadJobRowHtml(j)).join('')}</div></div>` : ''}
      ${d.metadata_exists ? `<div class="notice plain">${icon('fileText')}<div>元数据已写入本地 JSON（含原始字段、媒体画质列表与统计信息），可用于二次分析或迁移。</div></div>` : ''}`;
  } else if (tab === 'comments') {
    tabBody = `
      <div class="section-head" style="margin:0 0 10px">
        <div><h2 style="font-size:13.5px">评论 <span class="badge blue" style="margin-left:4px">已采集 ${fmtNum(tree.total || 0)}</span>${cst ? ` <span class="badge ${cst[1]}" style="margin-left:4px">${cst[0]}</span>` : ''}</h2><div class="sub">已采集一级评论 ${fmtNum(tree.root_total ?? tree.items.length)} 条 · 当前展示 ${tree.items.length} 条</div></div>
        <button class="btn btn-sm btn-soft" data-action="work-recollect" data-platform="${esc(w.platform)}" data-work-id="${esc(w.work_id)}">${icon('refresh')}补充采集</button>
      </div>
      ${w.comments_status === 'partial' ? `<div class="notice plain" style="margin-bottom:10px">${icon('info')}<div>本次评论为「部分完成」：可能是平台侧回复缺失、达到页数/数量上限或存在待续回复。可直接点「补充采集」继续续采，已采集内容不受影响。</div></div>` : ''}
      ${w.comments_status === 'failed' ? `<div class="notice plain" style="margin-bottom:10px">${icon('alertTriangle')}<div>上次评论采集失败（可能是平台风控或接口变动），可稍后点击「补充采集」重试。</div></div>` : ''}
      ${tree.items.length ? `<div>${tree.items.map(c => commentHtml(c, w, true)).join('')}</div>
        ${tree.has_more ? `<div style="text-align:center;padding:14px 0"><button class="btn btn-sm btn-soft" data-action="comments-more" data-platform="${esc(w.platform)}" data-work-id="${esc(w.work_id)}">加载更多一级评论</button></div>` : ''}`
        : emptyState('comment', '还没有评论数据', '点击「补充采集」抓取一级评论、二级回复、表情与评论图片。', `<button class="btn btn-sm btn-soft" data-action="work-recollect" data-platform="${esc(w.platform)}" data-work-id="${esc(w.work_id)}">${icon('comment')}采集评论</button>`)}
      <div class="notice plain">${icon('info')}<div>评论默认按热度展示；一级评论与二级回复均保存在 SQLite，支持随时增量补采与 CSV / JSON 导出。</div></div>`;
  } else {
    tabBody = `
      <div class="card card-pad" style="padding:4px 16px">
        <div class="kv-list">
          <div class="kv-row"><span class="k">作品 ID</span><span class="v" style="font-family:var(--mono);font-size:12px">${esc(w.work_id)}</span></div>
          <div class="kv-row"><span class="k">平台 / 类型</span><span class="v">${platformBadge(w.platform)} <span class="badge">${w.work_type === 'image' ? '图文' : '视频'}</span></span></div>
          <div class="kv-row"><span class="k">作者</span><span class="v">${esc(w.author_name || '—')}${w.author_unique_id ? ` <span style="color:var(--text-3);font-size:12px">@${esc(w.author_unique_id)}</span>` : ''}</span></div>
          <div class="kv-row"><span class="k">发布时间</span><span class="v">${fmtDateTime(w.create_time)}</span></div>
          <div class="kv-row"><span class="k">采集时间</span><span class="v">${fmtDateTime(w.collected_at)}</span></div>
          <div class="kv-row"><span class="k">媒体画质</span><span class="v">${qualityList.length ? qualityList.map(q => `<span class="badge" style="margin:2px">${esc(q)}</span>`).join('') : '—'}</span></div>
          <div class="kv-row"><span class="k">本地目录</span><span class="v" style="font-family:var(--mono);font-size:11.5px">${esc(d.metadata_file ? d.metadata_file.replace(/[\\/][^\\/]+$/, '') : '')}</span></div>
          <div class="kv-row"><span class="k">分享链接</span><span class="v"><a href="${esc(w.share_url || '#')}" target="_blank" rel="noopener">${esc((w.share_url || '—').slice(0, 56))}</a>${w.share_url ? `<button class="copy-btn" data-action="copy-text" data-text="${esc(w.share_url)}">复制</button>` : ''}</span></div>
        </div>
      </div>
      ${w.desc_text ? `<div class="card card-pad"><div style="font-size:12.5px;font-weight:600;color:var(--text-2);margin-bottom:6px">作品文案</div><div class="work-detail-desc">${esc(w.desc_text)}</div></div>` : ''}
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <a class="btn btn-sm" href="/api/works/${encodeURIComponent(w.platform)}/${encodeURIComponent(w.work_id)}/export?format=json" target="_blank">${icon('fileText')}导出元数据 JSON</a>
        <a class="btn btn-sm" href="/api/works/${encodeURIComponent(w.platform)}/${encodeURIComponent(w.work_id)}/export?format=csv" target="_blank">${icon('download')}导出评论 CSV</a>
      </div>`;
  }
  drawer.innerHTML = `
    <div class="drawer-head">
      <div class="dh-main">
        <h2>${esc(w.title || w.desc_text || w.work_id)}</h2>
        <div class="dh-sub">${platformBadge(w.platform)}<span class="badge ${w.work_type === 'image' ? 'purple' : 'blue'}">${w.work_type === 'image' ? '图文' : '视频'}</span>${workStatusBadge(w.download_status)}<span>${esc(w.author_name || '未知作者')}</span><span>· ${fmtRel(w.collected_at)}</span></div>
      </div>
      <button class="icon-btn ghost sm" data-action="close-drawer" aria-label="关闭">${icon('x')}</button>
    </div>
    <div class="drawer-body">
      <div class="work-detail-cover">${coverHtml(w.cover_url, w.title)}</div>
      <div class="work-stat-row">
        <div class="ws"><strong>${fmtNum(stats.likes)}</strong><small>点赞</small></div>
        <div class="ws"><strong>${fmtNum(stats.comments || tree.total || 0)}</strong><small>评论</small></div>
        <div class="ws"><strong>${fmtNum(stats.collects)}</strong><small>收藏</small></div>
        <div class="ws"><strong>${fmtNum(stats.shares)}</strong><small>分享</small></div>
      </div>
      <div class="drawer-tabs">
        <button class="drawer-tab ${tab === 'media' ? 'active' : ''}" data-action="work-tab" data-tab="media">${icon('folder')}媒体文件 <span class="n">${assets.length}</span></button>
        <button class="drawer-tab ${tab === 'comments' ? 'active' : ''}" data-action="work-tab" data-tab="comments">${icon('comment')}评论 <span class="n">${tree.total || 0}</span></button>
        <button class="drawer-tab ${tab === 'info' ? 'active' : ''}" data-action="work-tab" data-tab="info">${icon('info')}详情与导出</button>
        <span style="flex:1"></span>
        <button class="drawer-tab" data-action="work-delete" data-platform="${esc(w.platform)}" data-work-id="${esc(w.work_id)}" style="color:var(--danger)">${icon('trash')}删除</button>
      </div>
      ${tabBody}
    </div>`;
  const newBody = drawer.querySelector('.drawer-body');
  if (newBody) newBody.scrollTop = oldScroll;
}
function assetCardHtml(a, w) {
  const type = a.asset_type || '';
  const isImg = ['image', 'cover', 'comment_image', 'sticker', 'avatar'].includes(type);
  const isVideo = ['video'].includes(type);
  const url = `/api/media/asset/${a.id}`;
  const exists = !!a.local_path;
  let preview;
  if (!exists) preview = `<div class="preview">${icon('folder')}</div>`;
  else if (isImg) preview = `<div class="preview"><img src="${url}" alt="${esc(a.label || type)}" loading="lazy" data-action="lightbox" data-src="${url}" style="cursor:zoom-in" onerror="this.parentElement.innerHTML='<span style=font-size:11px;color:var(--text-3)>无法预览</span>'"></div>`;
  else if (isVideo) preview = `<div class="preview"><video src="${url}#t=0.1" preload="metadata" muted playsinline controls style="object-fit:cover"></video></div>`;
  else preview = `<div class="preview">${icon(type === 'music' ? 'music' : 'fileText')}</div>`;
  return `<div class="asset-card">
    ${preview}
    <div class="meta">
      <div class="a">${esc(a.label || ASSET_TYPE[type] || type)}</div>
      <div class="b"><span>${esc(ASSET_TYPE[type] || type)}${a.quality ? ' · ' + esc(a.quality) : ''}</span><span>${fmtBytes(a.size_bytes)}</span></div>
      <div class="c">${exists ? `<a class="btn btn-sm btn-ghost" style="height:26px;padding:0 7px;font-size:11.5px" href="${url}" target="_blank" download>${icon('download')}打开</a>` : ''}</div>
    </div>
  </div>`;
}
function downloadJobRowHtml(j) {
  const pct = j.total_bytes ? Math.min(100, Math.round((j.downloaded_bytes || 0) / j.total_bytes * 100)) : (j.status === 'completed' ? 100 : 0);
  const running = j.status === 'downloading' || j.status === 'pending';
  return `<div class="dl-row">
    <div class="dl-main">
      <div class="t">${esc(j.label || j.asset_type)} <span class="badge" style="height:18px;font-size:10px">${esc(ASSET_TYPE[j.asset_type] || j.asset_type)}${j.quality ? ' · ' + esc(j.quality) : ''}</span></div>
      <div class="m"><span>${esc(DL_STATUS[j.status] || j.status)}</span><span class="dl-size">${fmtBytes(j.downloaded_bytes)} / ${j.total_bytes ? fmtBytes(j.total_bytes) : '未知大小'}</span>${j.error ? `<span style="color:var(--danger)">${esc(j.error.slice(0, 80))}</span>` : ''}</div>
      ${running ? `<div class="progress" style="margin-top:5px"><i style="width:${pct}%"></i></div>` : ''}
    </div>
    <div style="display:flex;gap:4px;flex:none">
      ${j.status === 'downloading' ? `<button class="btn btn-sm btn-ghost" data-action="download-action" data-id="${j.id}" data-act="pause" title="暂停">${icon('pause')}</button>` : ''}
      ${j.status === 'paused' ? `<button class="btn btn-sm btn-soft" data-action="download-action" data-id="${j.id}" data-act="resume" title="继续">${icon('play')}</button>` : ''}
      ${j.status === 'failed' ? `<button class="btn btn-sm btn-soft" data-action="download-action" data-id="${j.id}" data-act="retry" title="重试">${icon('refresh')}</button>` : ''}
      ${j.status === 'pending' || j.status === 'paused' || j.status === 'failed' ? `<button class="btn btn-sm btn-ghost" data-action="download-action" data-id="${j.id}" data-act="cancel" title="取消">${icon('x')}</button>` : ''}
    </div>
  </div>`;
}
function commentContentHtml(c) {
  let html = esc(c.text || '').replace(/\n/g, '<br>');
  if (c.sticker_url) html += `<img class="c-emoji" src="${esc(c.sticker_url)}" alt="表情" loading="lazy" referrerpolicy="no-referrer" data-action="lightbox" data-src="${esc(c.sticker_url)}" onerror="this.style.display='none'">`;
  return html;
}
function commentHtml(c, w, isRoot, rootId = '') {
  const replies = c.replies || [];
  const totalReplies = c._repliesTotal ?? c.replies_total_collected ?? replies.length;
  const images = c.images || [];
  const expanded = !!c._expanded;
  return `<div class="comment-item" data-comment-id="${esc(c.comment_id)}">
    <div class="c-avatar">${c.user_avatar ? `<img src="${esc(c.user_avatar)}" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.display='none'">` : esc((c.user_name || '?').slice(0, 1))}</div>
    <div class="c-main">
      <div class="c-head">
        <span class="c-name">${esc(c.user_name || '匿名用户')}</span>
        ${c.is_author ? `<span class="badge blue" style="height:18px;font-size:10px">作者</span>` : ''}
        <span class="c-time">${fmtShort(c.create_time)}</span>
        ${c.ip_label ? `<span class="c-ip">${esc(c.ip_label)}</span>` : ''}
      </div>
      <p class="c-text">${commentContentHtml(c)}</p>
      ${images.length ? `<div class="c-images">${images.map(img => { const u = img.thumb || img.url || img; return `<img src="${esc(u)}" alt="评论图片" loading="lazy" referrerpolicy="no-referrer" data-action="lightbox" data-src="${esc(u)}" onerror="this.style.display='none'">`; }).join('')}</div>` : ''}
      <div class="c-foot">
        <span>${icon('heart')}${fmtNum(c.like_count || 0)}</span>
        ${isRoot && totalReplies ? `<span>${icon('comment')}${fmtNum(totalReplies)} 条回复</span>` : ''}
        ${isRoot && totalReplies && !expanded ? `<button class="reply-toggle" data-action="reply-toggle" data-root="${esc(c.comment_id)}" data-platform="${esc(w.platform)}" data-work-id="${esc(w.work_id)}">展开 ${totalReplies > replies.length ? `全部 ${totalReplies}` : ''} 条回复 ${icon('chevronRight')}</button>` : ''}
      </div>
      ${isRoot && replies.length ? `<div class="replies-box" ${expanded ? '' : 'data-collapsed="1"'}>${(expanded ? replies : replies.slice(0, 3)).map(r => commentHtml(r, w, false)).join('')}
        ${!expanded && totalReplies > replies.length ? `<button class="reply-toggle" data-action="reply-toggle" data-root="${esc(c.comment_id)}" data-platform="${esc(w.platform)}" data-work-id="${esc(w.work_id)}">查看全部 ${totalReplies} 条回复 ${icon('chevronRight')}</button>` : ''}
      </div>` : ''}
    </div>
  </div>`;
}

// ------------------------------------------------------------------ 任务中心
async function loadTasks(reset = true, silent = false) {
  const root = $('#page-root');
  const t = state.tasks;
  if (!silent) root.innerHTML = tasksSkeleton();
  try {
    let url = '/api/tasks?limit=60';
    if (t.filter) url += `&status=${encodeURIComponent(t.filter)}`;
    const res = await api(url);
    t.items = res.items; t.loaded = true; t.loading = false;
    if (state.route === 'tasks') root.innerHTML = '<div class="page-enter">' + tasksHtml() + '</div>';
  } catch (e) {
    if (state.route === 'tasks') root.innerHTML = emptyState('alertTriangle', '任务列表加载失败', e.message, `<button class="btn" data-action="refresh-page">${icon('refresh')}重试</button>`);
  }
}
function tasksSkeleton() {
  return `<div class="page-enter"><div class="filter-bar card toolbar-skeleton"><div class="skeleton" style="height:28px;width:220px;border-radius:99px"></div></div>${skeletonRows(6)}</div>`;
}
function taskCardHtml(t) {
  const pct = Math.round(Number(t.progress || 0));
  const active = ['pending', 'running', 'paused'].includes(t.status);
  const actions = [
    t.status === 'running' || t.status === 'pending' ? `<button class="btn btn-sm" data-action="task-action" data-id="${t.id}" data-act="pause">${icon('pause')}暂停</button>` : '',
    t.status === 'paused' ? `<button class="btn btn-sm btn-soft" data-action="task-action" data-id="${t.id}" data-act="resume">${icon('play')}继续</button>` : '',
    active ? `<button class="btn btn-sm btn-ghost" data-action="task-action" data-id="${t.id}" data-act="cancel">${icon('x')}取消</button>` : '',
    t.status === 'failed' || t.status === 'cancelled' ? `<button class="btn btn-sm btn-soft" data-action="task-action" data-id="${t.id}" data-act="retry">${icon('refresh')}重试</button>` : '',
  ].filter(Boolean).join('');
  return `<div class="task-card" data-action="open-task" data-id="${t.id}" tabindex="0">
    <div class="task-head">
      ${taskTypeIcon(t.type)}
      <div class="task-info">
        <div class="t">${esc(t.title)}</div>
        <div class="m">${platformBadge(t.platform)}<span>${esc(typeLabel(t.type))}</span><span class="task-id">#${t.id}</span><span>${fmtRel(t.updated_at)}</span>${t.attempts > 1 ? `<span class="task-attempt">第 ${t.attempts} 次尝试</span>` : ''}</div>
      </div>
      <div class="task-right">${statusBadge(t.status)}<span class="task-chevron">${icon('chevronRight')}</span></div>
    </div>
    ${active || t.status === 'failed' ? `<div class="task-progress-row"><div class="progress ${t.status === 'failed' ? 'red' : t.status === 'paused' ? 'warn' : ''}"><i style="width:${pct}%"></i></div><span class="pct">${pct}%</span></div>` : ''}
    ${t.error ? `<div class="task-error">${icon('alertTriangle')}<span>${esc(t.error.slice(0, 160))}</span></div>` : ''}
    ${actions ? `<div class="task-actions" data-stop>${actions}</div>` : ''}
  </div>`;
}
function tasksHtml() {
  const t = state.tasks;
  const filters = [['', '全部'], ['active', '进行中'], ['completed', '已完成'], ['failed', '失败'], ['paused', '已暂停']];
  const activeCount = t.items.filter(x => ['pending', 'running', 'paused'].includes(x.status)).length;
  return `
  <div class="filter-bar card">
    <div class="chip-row scroll-x">${filters.map(([v, l]) => `<button class="chip ${t.filter === v ? 'active' : ''}" data-action="task-filter" data-value="${v}">${l}</button>`).join('')}</div>
    <div class="spacer"></div>
    <button class="btn btn-sm" data-action="tasks-refresh">${icon('refresh')}刷新</button>
    <button class="btn btn-sm btn-primary" data-action="collect-open">${icon('plus')}新建采集</button>
  </div>
  <div class="result-count"><span>当前显示 <b>${t.items.length}</b> 个任务 · 进行中 ${activeCount} 个</span><span class="muted">活跃任务优先 · 后台自动重试与恢复</span></div>
  ${t.items.length ? `<div class="task-list">${t.items.map(taskCardHtml).join('')}</div>` : emptyState('tasks', t.filter ? '没有该状态的任务' : '还没有任务', '新建采集、直播录制、订阅检查与云端同步任务都会出现在这里。', `<button class="btn btn-primary btn-sm" data-action="collect-open">${icon('plus')}新建采集</button>`)}
  `;
}
async function openTaskDetail(id) {
  state.currentTask = null; state.taskDrawerScroll = 0;
  openTaskDrawerShell();
  const drawer = $('#task-drawer');
  drawer.innerHTML = `<div class="drawer-head"><div class="dh-main"><div class="skeleton sk-line" style="width:60%;height:18px;margin-bottom:10px"></div><div class="skeleton sk-line" style="width:35%"></div></div><button class="icon-btn ghost sm" data-action="close-drawer">${icon('x')}</button></div><div class="drawer-body"><div class="skeleton" style="height:90px;border-radius:12px"></div><div class="skeleton" style="height:160px;border-radius:12px"></div></div>`;
  try {
    const data = await api(`/api/tasks/${id}`);
    state.currentTask = data;
    renderTaskDrawer(false);
  } catch (e) {
    if (drawer.isConnected) drawer.innerHTML = `<div class="drawer-head"><div class="dh-main"><h2>加载失败</h2></div><button class="icon-btn ghost sm" data-action="close-drawer">${icon('x')}</button></div><div class="drawer-body">${emptyState('alertTriangle', '无法打开任务', e.message)}</div>`;
  }
}
async function refreshTaskDrawer(silent = false) {
  if (!state.currentTask) return;
  const id = state.currentTask.task.id;
  const body = document.querySelector('#task-drawer .drawer-body');
  state.taskDrawerScroll = body ? body.scrollTop : state.taskDrawerScroll;
  try {
    const data = await api(`/api/tasks/${id}`);
    state.currentTask = data;
    if (document.querySelector('#task-drawer')) renderTaskDrawer(true);
  } catch (e) { if (!silent) toast(e.message, 'error'); }
}
function renderTaskDrawer(preserveScroll = true) {
  const drawer = $('#task-drawer');
  if (!drawer || !state.currentTask) return;
  const d = state.currentTask; const t = d.task;
  const pct = Math.round(Number(t.progress || 0));
  const active = ['pending', 'running', 'paused'].includes(t.status);
  const downloads = d.downloads || [];
  const logs = d.logs || [];
  const sessions = d.live_sessions || [];
  const oldScroll = preserveScroll ? (drawer.querySelector('.drawer-body')?.scrollTop || 0) : 0;
  drawer.innerHTML = `
    <div class="drawer-head">
      <div class="dh-main"><h2>${esc(t.title)}</h2><div class="dh-sub">${taskTypeIcon(t.type)}${statusBadge(t.status)}${platformBadge(t.platform)}<span>#${t.id}</span><span>创建 ${fmtDateTime(t.created_at)}</span></div></div>
      <button class="icon-btn ghost sm" data-action="close-drawer">${icon('x')}</button>
    </div>
    <div class="drawer-body">
      <div class="card card-pad" style="padding:14px 16px;display:flex;flex-direction:column;gap:9px">
        <div class="task-progress-row"><div class="progress ${t.status === 'failed' ? 'red' : t.status === 'paused' ? 'warn' : t.status === 'completed' ? 'green' : ''}"><i style="width:${pct}%"></i></div><span class="pct">${pct}%</span></div>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          ${t.status === 'running' || t.status === 'pending' ? `<button class="btn btn-sm" data-action="task-action" data-id="${t.id}" data-act="pause">${icon('pause')}暂停任务</button>` : ''}
          ${t.status === 'paused' ? `<button class="btn btn-sm btn-primary" data-action="task-action" data-id="${t.id}" data-act="resume">${icon('play')}继续任务</button>` : ''}
          ${active ? `<button class="btn btn-sm btn-danger" data-action="task-action" data-id="${t.id}" data-act="cancel">${icon('x')}取消任务</button>` : ''}
          ${t.status === 'failed' || t.status === 'cancelled' ? `<button class="btn btn-sm btn-primary" data-action="task-action" data-id="${t.id}" data-act="retry">${icon('refresh')}重新执行</button>` : ''}
          ${sessions.length ? `<button class="btn btn-sm btn-soft" data-action="open-live-session" data-id="${sessions[0].id}">${icon('live')}打开直播会话</button>` : ''}
        </div>
        ${t.error ? `<div class="notice warn" style="padding:8px 11px">${icon('alertTriangle')}<div style="word-break:break-word">${esc(t.error)}</div></div>` : ''}
        <div style="display:flex;gap:12px;flex-wrap:wrap;font-size:11.5px;color:var(--text-3)"><span>尝试 ${t.attempts || 0}/${t.max_attempts || 3}</span><span>开始 ${fmtDateTime(t.started_at)}</span><span>完成 ${fmtDateTime(t.finished_at)}</span></div>
      </div>
      ${downloads.length ? `<div><div class="section-head" style="margin:2px 0 8px"><h2 style="font-size:13.5px">下载队列</h2><span class="badge">${d.download_summary?.completed || 0}/${d.download_summary?.total || downloads.length} 完成</span></div><div class="card card-pad" style="padding:4px 14px">${downloads.map(downloadJobRowHtml).join('')}</div></div>` : ''}
      <div><div class="section-head" style="margin:2px 0 8px"><h2 style="font-size:13.5px">执行日志</h2><span class="badge">${logs.length}</span></div><div class="card card-pad"><div class="log-list">${logs.length ? logs.map(l => `<div class="log-row ${esc(l.level || 'info')}"><span class="log-time">${fmtClock(l.created_at * 1000)}</span><span class="log-msg">${esc(l.message)}</span></div>`).join('') : '<div style="font-size:12px;color:var(--text-3);padding:8px 0">暂无日志</div>'}</div></div></div>
      ${t.result && Object.keys(t.result).length ? `<div><div class="section-head" style="margin:2px 0 8px"><h2 style="font-size:13.5px">任务结果</h2></div><pre class="code-block">${esc(JSON.stringify(t.result, null, 2))}</pre></div>` : ''}
    </div>`;
  if (preserveScroll) { const nb = drawer.querySelector('.drawer-body'); if (nb) nb.scrollTop = oldScroll || state.taskDrawerScroll; }
}

// ------------------------------------------------------------------ 直播采集
async function loadLive(reset = true, silent = false) {
  const root = $('#page-root');
  const lv = state.live;
  if (lv.detailId) return loadLiveDetail(lv.detailId, reset, silent);
  if (!silent) root.innerHTML = liveSkeleton();
  const needDiscover = !lv.discover || reset === 'force';
  try {
    const promises = [api('/api/live/sessions'), needDiscover ? api('/api/live/discover?limit=8', { timeout: 45000 }) : Promise.resolve(null)];
    const [sessionsRes, discRes] = await Promise.all(promises);
    lv.sessions = sessionsRes.items;
    if (discRes) lv.discover = discRes;
    if (state.route === 'live' && !lv.detailId) root.innerHTML = '<div class="page-enter">' + liveHtml() + '</div>';
    startLiveListPoll();
  } catch (e) {
    if (state.route === 'live') root.innerHTML = emptyState('alertTriangle', '直播页面加载失败', e.message, `<button class="btn" data-action="refresh-page">${icon('refresh')}重试</button>`);
  }
}
function liveSkeleton() {
  return `<div class="page-enter">
    <div class="sk-box" style="height:112px;margin-bottom:14px"><div class="skeleton sk-line" style="width:30%"></div><div class="skeleton" style="height:32px;width:100%;border-radius:8px"></div></div>
    <div class="section-head"><div class="skeleton sk-title"></div></div>
    ${skeletonCards(8)}
    <div class="section-head"><div class="skeleton sk-title"></div></div>
    ${skeletonRows(2)}
  </div>`;
}
function startLiveListPoll() {
  if (state.timers.liveList) clearInterval(state.timers.liveList);
  state.timers.liveList = setInterval(() => {
    if (state.route === 'live' && !state.live.detailId && !isTypingInPage()) {
      api('/api/live/sessions').then(res => {
        if (state.route !== 'live' || state.live.detailId) return;
        state.live.sessions = res.items;
        const holder = $('#sessions-holder');
        if (holder) holder.innerHTML = sessionsHtml();
      }).catch(() => {});
    }
  }, 4000);
}
function liveHtml() {
  const lv = state.live;
  const disc = lv.discover || { items: [], errors: [] };
  const rooms = disc.items.filter(r => lv.platformFilter === 'all' || r.platform === lv.platformFilter);
  return `
  <div class="live-control-card card">
    <div class="live-console-head">
      <div class="live-console-title-row"><div class="live-console-title">${icon('radio')}直播录制控制台</div><span class="badge blue">${icon('sparkles')}游客态优先</span></div>
      <div class="live-console-sub">多画质录制 · 断线自动重连 · 卡顿自愈 · 下播优雅收尾 · 弹幕分类入库</div>
    </div>
    <div class="live-control-row">
      <div class="input-wrap">${icon('link')}<input class="input" id="live-url-input" placeholder="粘贴抖音 / 快手直播间链接，例如 https://live.douyin.com/…" autocomplete="off"></div>
      <button class="btn btn-primary" data-action="live-start-url">${icon('play')}解析并录制</button>
    </div>
    <div class="live-console-tip">${icon('info')}<span>可直接粘贴链接，或从下方正在直播的房间一键开录；实时画面、分段与弹幕在录制会话中查看。</span></div>
  </div>
  <div class="section-head">
    <div><h2>正在直播</h2><div class="sub">${disc.cached ? '来自 30 秒内缓存' : '实时拉取平台直播推荐'} · 共 ${rooms.length} 个房间</div></div>
    <div class="actions">
      <div class="chip-row">
        ${[['all', '全部'], ['douyin', '抖音'], ['kuaishou', '快手']].map(([v, l]) => `<button class="chip small ${lv.platformFilter === v ? 'active' : ''}" data-action="live-platform" data-value="${v}">${l}</button>`).join('')}
      </div>
      <button class="btn btn-sm" data-action="live-refresh" title="刷新推荐直播间">${icon('refresh')}刷新</button>
    </div>
  </div>
  ${disc.errors && disc.errors.length ? `<div class="notice warn compact" style="margin-bottom:10px">${icon('alertTriangle')}<div>${disc.errors.map(e => `${esc(PLATFORM_NAME[e.platform] || e.platform)}：${esc(e.message)}`).join('；')}</div></div>` : ''}
  ${lv.discoverLoading ? `<div class="live-rooms-scroll">${'<div class="skeleton" style="height:206px;border-radius:12px"></div>'.repeat(8)}</div>` : rooms.length ? `<div class="live-rooms-scroll">${rooms.map((r) => {
    const realIdx = disc.items.indexOf(r);
    const names = (r.streams || []).slice(0, 3).map(s => s.label || s.quality).join(' / ');
    return `<div class="live-room-card">
      <div class="live-room-cover">
        ${coverHtml(r.cover_url, r.title)}
        <span class="live-mark"><i></i>LIVE</span>
        ${r.online_count ? `<span class="online">${fmtNum(r.online_count)} 在线</span>` : ''}
      </div>
      <div class="live-room-body">
        <div class="t">${esc(r.title || '直播中')}</div>
        <div class="a">${platformBadge(r.platform)}<span>${esc(r.anchor_name || '主播')}</span></div>
        ${r.danmaku_available === false ? `<div class="room-note warn">${icon('alertTriangle')}<span>${esc(r.danmaku_note || '游客态暂不支持弹幕')}</span></div>` : `<div class="room-note">弹幕可用 · 支持分类筛选</div>`}
        <div class="live-room-foot"><span class="stream-count">${r.stream_count || 0} 档 · ${esc(names || '自动画质')}</span><button class="btn btn-sm btn-primary" data-action="live-start-room" data-idx="${realIdx}">${icon('play')}录制</button></div>
      </div>
    </div>`;
  }).join('')}</div>` : emptyState('live', '暂时没有可推荐的直播间', '可以直接粘贴直播间链接开始录制，或在抖音 / 快手客户端开播后刷新。', `<button class="btn btn-sm btn-soft" data-action="live-refresh">${icon('refresh')}刷新直播间</button>`)}
  <div class="section-head">
    <div><h2>录制会话</h2><div class="sub">实时录制、重连与已结束的归档记录</div></div>
    <div class="actions">
      <div class="chip-row">
        <button class="chip small ${lv.sessionFilter === 'active' ? 'active' : ''}" data-action="live-filter-sessions" data-value="active">活跃</button>
        <button class="chip small ${lv.sessionFilter === 'all' ? 'active' : ''}" data-action="live-filter-sessions" data-value="all">全部</button>
      </div>
      <button class="btn btn-sm" data-action="live-sessions-refresh">${icon('refresh')}刷新</button>
    </div>
  </div>
  <div id="sessions-holder">${sessionsHtml()}</div>`;
}
function sessionsHtml() {
  const lv = state.live;
  let list = lv.sessions || [];
  if (lv.sessionFilter === 'active') list = list.filter(s => ['starting', 'live', 'reconnecting'].includes(s.status));
  if (!list.length) return `<div class="card">${emptyState('inbox', lv.sessionFilter === 'active' ? '当前没有活跃录制' : '还没有录制会话', '从上方推荐直播间选择画质开始录制，或粘贴直播间链接。')}</div>`;
  return `<div class="sessions-list">${list.map(s => {
    const active = ['starting', 'live', 'reconnecting'].includes(s.status);
    const statusText = s.status === 'live' ? '录制中' : s.status === 'reconnecting' ? '重连中' : s.status === 'starting' ? '启动中' : s.status === 'ended' ? '已结束' : s.status === 'stopped' ? '已停止' : s.status === 'failed' ? '失败' : s.status;
    const cls = s.status === 'live' ? 'green' : s.status === 'reconnecting' || s.status === 'starting' ? 'warn' : s.status === 'failed' ? 'red' : 'outline';
    const totalDm = Object.values(s.categories || {}).reduce((a, b) => a + Number(b || 0), 0);
    return `<div class="session-row" data-action="open-live-session" data-id="${s.id}">
      <div class="session-cover">${coverHtml(s.cover_url, s.title)}</div>
      <div class="session-main">
        <div class="t">${esc(s.title || '直播录制')}</div>
        <div class="m">${platformBadge(s.platform)}<span class="badge ${cls}">${active ? '<span class="dot" style="width:5px;height:5px;box-shadow:none"></span>' : ''}${esc(statusText)}</span><span>${esc(s.anchor_name || '')}</span>${s.quality_actual ? `<span>画质 ${esc(s.quality_actual)}</span>` : ''}<span>${fmtRel(s.started_at)}</span></div>
      </div>
      <div class="session-stats">
        <div class="st"><small>录像</small><strong>${fmtBytes(s.segments_bytes || 0)}</strong></div>
        <div class="st"><small>片段</small><strong>${s.segment_count || 0}</strong></div>
        <div class="st"><small>弹幕</small><strong>${fmtNum(totalDm)}</strong></div>
      </div>
      <button class="icon-btn sm" data-action="open-live-session" data-id="${s.id}" aria-label="查看">${icon('chevronRight')}</button>
    </div>`;
  }).join('')}</div>`;
}
async function loadLiveDetail(id, reset = true, silent = false) {
  const root = $('#page-root');
  if (!silent) root.innerHTML = liveDetailSkeleton();
  try {
    const [detail, dm] = await Promise.all([
      api(`/api/live/sessions/${id}`),
      api(`/api/live/sessions/${id}/danmaku?limit=100`),
    ]);
    const lv = state.live;
    if (lv.detailId !== id) return;
    lv.detail = detail;
    lv.segments = detail.segments || [];
    lv.danmaku = { items: dm.items || [], lastId: dm.last_id || 0, cats: dm.categories || {}, filter: lv.danmaku.filter || '', search: lv.danmaku.search || '', auto: lv.danmaku.auto !== false, loaded: true, note: dm.note || '' };
    if (state.route === 'live') {
      root.innerHTML = '<div class="page-enter">' + liveDetailHtml() + '</div>';
      scrollDanmakuBottom();
    }
    startLiveDetailPoll();
  } catch (e) {
    if (state.route === 'live') root.innerHTML = `<div class="page-enter"><button class="btn btn-sm btn-ghost" data-action="live-back">${icon('arrowLeft')}返回直播</button><div class="card" style="margin-top:12px">${emptyState('alertTriangle', '直播会话加载失败', e.message)}</div></div>`;
  }
}
function liveDetailSkeleton() {
  return `<div class="page-enter"><div class="skeleton sk-line" style="width:120px;margin-bottom:14px"></div>
    <div class="live-detail-grid"><div class="sk-box"><div class="skeleton" style="aspect-ratio:16/9;border-radius:12px"></div><div class="skeleton sk-line" style="width:50%"></div></div>
    <div class="sk-box"><div class="skeleton sk-line" style="width:40%"></div><div class="skeleton" style="height:320px;border-radius:12px"></div></div></div></div>`;
}
async function refreshLiveDetail(keepDanmaku = true) {
  const id = state.live.detailId;
  if (!id) return;
  try {
    const detail = await api(`/api/live/sessions/${id}`);
    if (state.live.detailId !== id || state.route !== 'live') return;
    state.live.detail = detail;
    state.live.segments = detail.segments || [];
    if (!isTypingInPage()) updateLiveDetailDynamic();
  } catch (e) { /* ignore */ }
}
function updateLiveDetailDynamic() {
  const d = state.live.detail;
  if (!d) return;
  const root = $('#page-root');
  const segHolder = $('#live-segments-holder');
  const statsHolder = $('#live-stats-holder');
  const headHolder = $('#live-head-holder');
  if (segHolder) segHolder.innerHTML = segmentsHtml();
  if (statsHolder) statsHolder.innerHTML = liveStatsHtml(d);
  if (headHolder) headHolder.innerHTML = liveDetailHeadHtml(d);
  if (root && !segHolder) root.innerHTML = '<div class="page-enter">' + liveDetailHtml() + '</div>';
}
function liveDetailHeadHtml(d) {
  const s = d.session;
  const active = ['starting', 'live', 'reconnecting'].includes(s.status);
  const statusText = s.status === 'live' ? '录制中' : s.status === 'reconnecting' ? '重连中' : s.status === 'starting' ? '启动中' : s.status === 'ended' ? '已结束（下播）' : s.status === 'stopped' ? '已手动停止' : s.status === 'failed' ? '录制失败' : s.status;
  return `<button class="btn btn-sm btn-ghost back-btn" data-action="live-back">${icon('arrowLeft')}<span class="back-label">返回直播</span></button>
    <div class="live-cover-tiny">${coverHtml(s.cover_url, s.title)}</div>
    <div class="live-detail-title"><h2>${esc(s.title || '直播录制')}</h2><p>${esc(PLATFORM_NAME[s.platform] || s.platform)} · ${esc(s.anchor_name || '主播')} · 房间 ${esc(s.room_id || '—')}</p></div>
    <span class="badge ${s.status === 'live' ? 'green' : s.status === 'reconnecting' || s.status === 'starting' ? 'warn' : s.status === 'failed' ? 'red' : 'outline'}">${active ? '<span class="dot" style="width:5px;height:5px;box-shadow:none"></span>' : ''}${esc(statusText)}</span>
    ${active ? `<button class="btn btn-sm btn-danger" data-action="live-stop" data-id="${s.id}">${icon('stop')}停止录制</button>` : ''}`;
}
function liveStatsHtml(d) {
  const s = d.session;
  const totalDm = Object.values(d.categories || {}).reduce((a, b) => a + Number(b || 0), 0);
  return `<div class="live-stat"><small>录像大小</small><strong>${fmtBytes(d.total_bytes || 0)}</strong></div>
    <div class="live-stat"><small>分段数量</small><strong>${(d.segments || []).length}</strong></div>
    <div class="live-stat"><small>弹幕总数</small><strong>${fmtNum(totalDm)}</strong></div>
    <div class="live-stat"><small>重连次数</small><strong>${s.reconnect_count || 0}</strong></div>`;
}
function segmentsHtml() {
  const segs = state.live.segments || [];
  if (!segs.length) return `<div style="padding:22px 16px;text-align:center;font-size:12.5px;color:var(--text-3)">等待第一个录制片段生成…（分段落盘（默认每 10 秒），断线不丢已录内容并支持实时预览）</div>`;
  return `<div class="segments-list">${segs.slice().reverse().map((g, i) => `<div class="segment-row">
    <span class="seg-idx">${esc(g.sequence ?? (segs.length - i))}</span>
    <span class="seg-name">${esc((g.path || '').split('/').pop())}</span>
    <span class="seg-time">${fmtShort(g.started_at)}</span>
    <span class="dl-size">${fmtBytes(g.size_bytes)}</span>
    <button class="btn btn-sm btn-soft" data-action="live-preview" data-seg="${g.id}">${icon('play')}预览</button>
    <a class="btn btn-sm btn-ghost" href="/api/live/segments/${g.id}/file?download=true" title="下载片段">${icon('download')}</a>
  </div>`).join('')}</div>`;
}
function liveDetailHtml() {
  const lv = state.live;
  const d = lv.detail; const s = d.session;
  const active = ['starting', 'live', 'reconnecting'].includes(s.status);
  const dm = lv.danmaku;
  const seg = lv.segments.find(g => g.id === lv.selectedSegment) || null;
  const dmNote = s.danmaku_note || dm.note || '';
  const cats = dm.cats || {};
  const totalCats = Object.values(cats).reduce((a, b) => a + Number(b || 0), 0);
  const filterCats = CATEGORY_ORDER.filter(c => cats[c] || dm.filter === c);
  return `
  <div class="live-detail-head" id="live-head-holder">${liveDetailHeadHtml(d)}</div>
  ${s.error ? `<div class="notice warn" style="margin-bottom:12px">${icon('alertTriangle')}<div>${esc(s.error)}</div></div>` : ''}
  ${active && s.status === 'reconnecting' ? `<div class="notice warn" style="margin-bottom:12px">${icon('refresh')}<div>直播流中断，正在自动重连（第 ${s.reconnect_count || 0} 次），已有分段与弹幕不会丢失。</div></div>` : ''}
  <div class="live-detail-grid">
    <div>
      <div class="card live-player-card">
        <div class="live-player-stage">
          ${seg ? `<video controls autoplay playsinline src="/api/live/segments/${seg.id}/preview" onerror="this.style.display='none';this.nextElementSibling.style.display='flex'"></video><div class="no-video" style="display:none">${icon('video')}<div>该片段暂不支持浏览器预览，可点击下方「下载」用本地播放器打开。</div></div>` : `<div class="no-video">${icon('live')}<div>${active ? '正在录制中，点击下方片段右侧「预览」即可播放录像画面' : '录制已结束，可在下方片段列表选择片段预览或下载'}</div></div>`}
        </div>
        <div class="live-player-meta">
          <span>${seg ? `正在预览：${esc((seg.path || '').split('/').pop())} · ${fmtBytes(seg.size_bytes)}` : `画质：${esc(s.quality_actual || '等待选择流…')} · 开始于 ${fmtDateTime(s.started_at)}`}</span>
          <span style="display:flex;gap:6px;align-items:center">${s.stream_url ? `<span class="badge outline" style="max-width:220px;overflow:hidden;text-overflow:ellipsis;display:inline-block;line-height:22px">${esc(s.stream_url)}</span>` : ''}</span>
        </div>
      </div>
      <div class="live-stats-row" id="live-stats-holder">${liveStatsHtml(d)}</div>
      <div class="section-head" style="margin-top:8px"><div><h2>录像片段</h2><div class="sub">最新片段在前 · 断线不丢已录内容</div></div><span class="badge">${lv.segments.length} 段</span></div>
      <div class="card" id="live-segments-holder">${segmentsHtml()}</div>
      <div class="card card-pad" style="margin-top:14px;padding:4px 16px">
        <div class="kv-list">
          <div class="kv-row"><span class="k">录制目录</span><span class="v" style="font-family:var(--mono);font-size:11.5px">${esc(s.record_dir || '—')}</span></div>
          <div class="kv-row"><span class="k">请求画质 / 实际画质</span><span class="v">${esc((s.options && s.options.quality_requested) || 'best')} → ${esc(s.quality_actual || '—')}</span></div>
          <div class="kv-row"><span class="k">分段时长</span><span class="v">${s.options && s.options.segment_seconds ? s.options.segment_seconds + ' 秒' : '10 秒'}</span></div>
          <div class="kv-row"><span class="k">结束时间</span><span class="v">${s.ended_at ? fmtDateTime(s.ended_at) : '—'}</span></div>
        </div>
      </div>
    </div>
    <div class="card danmaku-card">
      <div class="danmaku-head">
        <div class="top">
          <strong>${icon('comment')}直播弹幕 <span class="badge blue">${fmtNum(totalCats)}</span></strong>
          <label class="switch" style="font-size:11.5px;color:var(--text-3)"><input type="checkbox" id="dm-auto-toggle" data-action="dm-auto-toggle" ${dm.auto ? 'checked' : ''}><span class="track"></span>实时滚动</label>
        </div>
        <div class="danmaku-filters">
          <button class="d-cat ${dm.filter === '' ? 'active' : ''}" data-action="danmaku-cat" data-cat="">全部 <span class="count">${fmtNum(totalCats)}</span></button>
          ${CATEGORY_ORDER.map(c => `<button class="d-cat ${dm.filter === c ? 'active' : ''}" data-action="danmaku-cat" data-cat="${c}">${CATEGORY_NAME[c]} <span class="count">${cats[c] || 0}</span></button>`).join('')}
        </div>
        <div class="input-wrap">${icon('search')}<input class="input input-sm" id="danmaku-search" placeholder="搜索弹幕内容或用户…" value="${esc(dm.search || '')}" autocomplete="off" style="height:30px"></div>
      </div>
      <div class="danmaku-feed" id="danmaku-feed">
        ${dm.items.length ? dm.items.map(danmakuRowHtml).join('') : `<div class="danmaku-empty">${esc(dmNote || (active ? '正在等待弹幕到达…' : '该场直播暂无已采集的弹幕'))}</div>`}
      </div>
      <div class="danmaku-foot"><span>${active ? '实时接收中，每 2 秒增量同步并持久化到 SQLite' : '录制已结束，弹幕已归档'}</span><span>${dm.filter ? `已筛选：${CATEGORY_NAME[dm.filter] || dm.filter}` : '全部分类'}</span></div>
    </div>
  </div>`;
}
function danmakuRowHtml(d) {
  const cat = CATEGORY_NAME[d.category] || d.category || '其他';
  const emojiUrl = d.payload && (d.payload.emoji_url || d.payload.emoticon_url || (d.payload.emoji && d.payload.emoji.url));
  let content = esc(d.text || '');
  if (emojiUrl) content += ` <img class="dm-emoji" src="${esc(emojiUrl)}" alt="表情" loading="lazy" referrerpolicy="no-referrer" onerror="this.style.display='none'">`;
  return `<div class="dm-row cat-${esc(d.category || 'other')}" data-dm-id="${d.id}">
    <span class="dm-time">${fmtClock(d.ts_ms || d.created_at * 1000)}</span>
    <span class="dm-cat">${esc(cat)}</span>
    <span class="dm-user">${esc(d.user_name || '')}</span>
    <span class="dm-content">${content}</span>
  </div>`;
}
function scrollDanmakuBottom() {
  const feed = $('#danmaku-feed');
  if (feed) feed.scrollTop = feed.scrollHeight;
}
function startLiveDetailPoll() {
  if (state.timers.liveDetailPoll) clearInterval(state.timers.liveDetailPoll);
  state.timers.liveDetailPoll = setInterval(() => {
    if (state.route !== 'live' || !state.live.detailId) return;
    const s = state.live.detail && state.live.detail.session;
    if (s && ['starting', 'live', 'reconnecting'].includes(s.status)) {
      pollDanmaku();
      refreshLiveDetail(true);
    }
  }, 2200);
}
async function pollDanmaku(forceReplace = false) {
  const id = state.live.detailId;
  if (!id) return;
  const dm = state.live.danmaku;
  if (forceReplace) {
    try {
      const params = new URLSearchParams({ limit: '100' });
      if (dm.filter) params.set('categories', dm.filter);
      if (dm.search) params.set('search', dm.search);
      const res = await api(`/api/live/sessions/${id}/danmaku?` + params.toString());
      if (state.live.detailId !== id) return;
      dm.items = res.items || []; dm.lastId = res.last_id || 0; dm.cats = res.categories || {}; dm.note = res.note || '';
      const feed = $('#danmaku-feed');
      if (feed) {
        feed.innerHTML = dm.items.length ? dm.items.map(danmakuRowHtml).join('') : `<div class="danmaku-empty">${esc(dm.search || dm.filter ? '没有符合条件的弹幕' : (dm.note || '正在等待弹幕到达…'))}</div>`;
        if (dm.auto) feed.scrollTop = feed.scrollHeight;
      }
      updateDanmakuTabsUI();
    } catch (e) { /* ignore */ }
    return;
  }
  if (!dm.auto && dm.loaded === false) return;
  if (!dm.lastId) {
    // 首次加载后，如果此前没有数据仍尝试首屏
    return forceReplace ? undefined : pollDanmaku(true);
  }
  try {
    const params = new URLSearchParams({ after_id: String(dm.lastId), limit: '100' });
    if (dm.filter) params.set('categories', dm.filter);
    if (dm.search) params.set('search', dm.search);
    const res = await api(`/api/live/sessions/${id}/danmaku?` + params.toString());
    if (state.live.detailId !== id) return;
    dm.cats = res.categories || dm.cats;
    if (res.items && res.items.length) {
      const existing = new Set(dm.items.map(x => x.id));
      const fresh = res.items.filter(x => !existing.has(x.id));
      dm.items = dm.items.concat(fresh);
      if (dm.items.length > 600) dm.items = dm.items.slice(-600);
      dm.lastId = Math.max(dm.lastId, res.last_id || 0);
      const feed = $('#danmaku-feed');
      if (feed) {
        if (!dm.items.length) feed.innerHTML = '';
        feed.insertAdjacentHTML('beforeend', fresh.map(danmakuRowHtml).join(''));
        const emptyEl = feed.querySelector('.danmaku-empty');
        if (emptyEl) emptyEl.remove();
        if (dm.auto) feed.scrollTop = feed.scrollHeight;
      }
      updateDanmakuTabsUI();
    }
  } catch (e) { /* ignore */ }
}
function updateDanmakuTabsUI() {
  const dm = state.live.danmaku;
  $$('.d-cat').forEach(btn => {
    const c = btn.dataset.cat;
    btn.classList.toggle('active', c === dm.filter);
    const count = btn.querySelector('.count');
    if (count) count.textContent = c ? (dm.cats[c] || 0) : Object.values(dm.cats || {}).reduce((a, b) => a + Number(b || 0), 0);
  });
}

// 直播开录弹窗
function openLiveStartDialog({ url = '', platform = '', roomKey = '', title = '', anchor = '', streams = [], cover = '', danmakuAvailable = true, danmakuNote = '' }) {
  const qualityOpts = [{ value: 'best', label: '自动 · 选最高可用画质' }];
  (streams || []).forEach(s => {
    const label = `${s.label || s.quality}${s.media_type ? ' · ' + String(s.media_type).toUpperCase() : ''}${s.bitrate ? ' · ' + Math.round(s.bitrate / 1000) + 'kbps' : ''}`;
    qualityOpts.push({ value: s.quality || s.label, label });
  });
  const seen = new Set();
  const uniqOpts = qualityOpts.filter(o => { if (seen.has(o.value)) return false; seen.add(o.value); return true; });
  const body = `
    <div class="notice plain">${icon('live')}<div><strong>${esc(title || '直播录制')}</strong><br>${platformBadge(platform)} ${anchor ? `主播：${esc(anchor)} · ` : ''}直播间 <span style="font-family:var(--mono);font-size:11.5px">${esc(roomKey)}</span></div></div>
    ${danmakuAvailable === false ? `<div class="notice warn">${icon('alertTriangle')}<div>${esc(danmakuNote || '当前平台游客态暂不支持弹幕采集，将仅录制直播画面。')}</div></div>` : ''}
    <div class="field"><label>录制画质</label><select class="select" id="live-quality">${uniqOpts.map(o => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join('')}</select><div class="hint">优先选择指定画质，不可用时自动降级到最接近的可用流；HLS 将自动转为 FLV 录制。</div></div>
    <div class="form-grid">
      <div class="field"><label>分段时长（秒）</label><input class="input" id="live-seg-seconds" type="number" min="2" max="3600" value="10"><div class="hint">长直播按时长滚动切段，默认 10 秒</div></div>
      <div class="field"><label>单文件大小上限（MB）</label><input class="input" id="live-seg-mb" type="number" min="0" max="4096" step="1" value="0"><div class="hint">0 = 不限制；达到上限立即无损切换新分段</div></div>
    </div>
    <div class="form-grid">
      <label class="switch-card"><input type="checkbox" id="live-record" checked><span class="track"></span><div><div class="sc-title">录制直播画面</div><div class="sc-desc">ffmpeg 分段录制，断线重连与卡顿自愈</div></div></label>
      <label class="switch-card"><input type="checkbox" id="live-danmaku" ${danmakuAvailable === false ? '' : 'checked'} ${danmakuAvailable === false ? 'disabled' : ''}><span class="track"></span><div><div class="sc-title">采集直播弹幕</div><div class="sc-desc">${danmakuAvailable === false ? '当前游客态不可用' : '分类入库并支持实时筛选'}</div></div></label>
    </div>
    <div class="field"><label>弹幕分类（全部勾选即记录全部分类）</label><div class="form-grid" style="grid-template-columns:repeat(4,minmax(0,1fr));gap:7px" id="live-dm-cats">
      ${CATEGORY_ORDER.map(c => `<label class="switch-card" style="padding:7px 8px;gap:6px"><input type="checkbox" data-dm-cat="${c}" checked><span class="track" style="transform:scale(.9)"></span><span class="sc-title" style="font-size:12px">${CATEGORY_NAME[c]}</span></label>`).join('')}
    </div></div>`;
  openModal({
    title: '开始直播录制', subtitle: '录制与弹幕均支持断点恢复，任务会在后台持续运行',
    body,
    footer: `<div class="left">${url ? '直播间链接已解析' : '来自正在直播推荐'}</div><button class="btn" data-action="close-modal">取消</button><button class="btn btn-primary" id="live-start-submit">${icon('play')}开始录制</button>`,
    onMount(el, close) {
      const submit = el.querySelector('#live-start-submit');
      submit.addEventListener('click', async () => {
        const quality = el.querySelector('#live-quality').value;
        const record = el.querySelector('#live-record').checked;
        const danmaku = el.querySelector('#live-danmaku').checked && danmakuAvailable !== false;
        const allCats = $$('#live-dm-cats input[data-dm-cat]', el);
        const selected = allCats.filter(i => i.checked).map(i => i.dataset.dmCat);
        let categories = selected.length === CATEGORY_ORDER.length ? [] : selected;
        if (!record && !danmaku) { toast('请至少选择录制直播画面或采集弹幕', 'warn'); return; }
        if (danmaku && danmakuAvailable !== false && !categories.length && selected.length !== CATEGORY_ORDER.length) { toast('请至少选择一个弹幕分类', 'warn'); return; }
        submit.disabled = true; submit.innerHTML = '<span class="spinner"></span>正在启动…';
        try {
          const segSeconds = Math.max(2, Math.min(3600, Number(el.querySelector('#live-seg-seconds').value) || 10));
          const segMb = Math.max(0, Math.min(4096, Number(el.querySelector('#live-seg-mb').value) || 0));
          const res = await api('/api/live/start', { method: 'POST', body: { url, platform, room_key: roomKey, quality, record, danmaku, danmaku_categories: categories, options: { segment_seconds: segSeconds, segment_max_mb: segMb } } });
          close();
          layerStack.length; // noop
          state.live.detailId = null;
          toast('直播录制任务已创建，正在进入直播间…', 'success');
          navigate('live');
          await waitForLiveSession(res.task_id);
        } catch (e) {
          toast(e.message, 'error');
          submit.disabled = false; submit.innerHTML = `${icon('play')}开始录制`;
        }
      });
    },
  });
}
async function waitForLiveSession(taskId, tries = 10) {
  for (let i = 0; i < tries; i++) {
    await new Promise(r => setTimeout(r, 900));
    try {
      const res = await api('/api/live/sessions?limit=20');
      const s = (res.items || []).find(x => Number(x.task_id) === Number(taskId));
      if (s) {
        state.live.sessions = res.items;
        if (state.route === 'live') { state.live.detailId = s.id; state.live.danmaku = { items: [], lastId: 0, cats: {}, filter: '', search: '', auto: true, loaded: false }; await loadLiveDetail(s.id, true); }
        return;
      }
    } catch (e) { /* ignore */ }
  }
  toast('会话正在初始化，可在「录制会话」列表中稍后查看', 'info');
}

// ------------------------------------------------------------------ 订阅监测
async function loadSubscriptions(silent = false) {
  const root = $('#page-root');
  if (!silent) root.innerHTML = subsSkeleton();
  try {
    const res = await api('/api/subscriptions');
    state.subscriptions = res.items || [];
    if (state.route === 'subscriptions') root.innerHTML = '<div class="page-enter">' + subsHtml() + '</div>';
  } catch (e) {
    if (state.route === 'subscriptions') root.innerHTML = emptyState('alertTriangle', '订阅列表加载失败', e.message, `<button class="btn" data-action="refresh-page">${icon('refresh')}重试</button>`);
  }
}
function subsSkeleton() {
  return `<div class="page-enter"><div class="skeleton" style="height:44px;border-radius:10px;margin-bottom:12px"></div><div class="skeleton" style="height:46px;border-radius:12px;margin-bottom:12px"></div><div class="sub-grid">${'<div class="sk-box" style="height:218px"></div>'.repeat(3)}</div></div>`;
}
function fmtInterval(sec) {
  sec = Number(sec || 0);
  if (sec < 3600) return `${Math.max(1, Math.round(sec / 60))} 分钟`;
  if (sec < 86400) return `${Math.round(sec / 3600)} 小时`;
  return `${Math.round(sec / 86400)} 天`;
}
function subOptions(opt) {
  opt = opt || {};
  return {
    download: opt.download !== false, include_comments: opt.include_comments !== false, quality: opt.quality || 'best',
    max_works: opt.max_works || 5, include_replies: opt.include_replies !== false, max_replies: opt.max_replies ?? 30,
    max_new_comments: opt.max_new_comments || 100, auto_record: opt.auto_record !== false,
    danmaku: opt.danmaku !== false, segment_seconds: opt.segment_seconds || 10, segment_max_mb: opt.segment_max_mb ?? 0,
  };
}
function subKind(s) { return (s && s.kind) || 'user'; }
function subKindMeta(kind) {
  return {
    user: { label: '账号作品', icon: 'works', hint: '监测账号主页的新作品，自动创建采集任务' },
    work: { label: '作品评论', icon: 'comment', hint: '监测单条作品的新增一级评论与二级回复' },
    live: { label: '直播间开播', icon: 'live', hint: '监测开播/下播，开播自动录制并采集分类弹幕' },
  }[kind] || { label: '账号作品', icon: 'works', hint: '' };
}
function subsHtml() {
  const list = state.subscriptions || [];
  return `
  <div class="notice compact" style="margin-bottom:12px">${icon('bell')}<div><strong>多类型订阅监测：</strong>账号主页新作品、作品新增评论 / 回复、直播间开播自动录制；首次检查仅建立基线，快手主页需 App 分享的完整链接（含 shareToken）。</div></div>
  <div class="filter-bar card"><span class="filter-summary">共 <b>${list.length}</b> 个订阅 · 已启用 <b>${list.filter(s => s.enabled).length}</b> 个</span><div class="spacer"></div><button class="btn btn-sm" data-action="subs-refresh">${icon('refresh')}刷新</button><button class="btn btn-primary btn-sm" data-action="sub-create">${icon('plus')}新建订阅</button></div>
  ${list.length ? `<div class="sub-grid">${list.map(s => {
    const opt = subOptions(s.options);
    const kind = subKind(s); const km = subKindMeta(kind);
    const nextAt = s.enabled ? ((s.last_checked_at || 0) ? s.last_checked_at + s.interval_sec : 0) : 0;
    const statusMap = { idle: '待检查', ok: '正常', checking: '检查中', live: '直播中', error: '检查异常' };
    const statusColor = s.last_status === 'error' ? 'var(--danger)' : (s.last_status === 'live' || s.last_status === 'ok') ? 'var(--success)' : s.last_status === 'checking' ? 'var(--primary)' : 'var(--text)';
    const thirdLabel = kind === 'work' ? '新增评论' : kind === 'live' ? '新事件' : '新增作品';
    const events = (s.recent_events || []).slice(0, 4);
    const works = (s.recent_works || []).slice(0, 3);
    return `<div class="sub-card card">
      <div class="sub-head">
        <div class="avatar-lg">${avatarHtml(s.avatar, s.account_name || s.account_key)}</div>
        <div class="info"><div class="name">${esc(s.account_name || s.account_key)}</div><div class="meta">${platformBadge(s.platform)}<span class="badge outline" style="height:19px;font-size:10px">${icon(km.icon)} ${esc(km.label)}</span><span>${esc(fmtInterval(s.interval_sec))}检查一次</span></div></div>
        <label class="switch" title="${s.enabled ? '暂停订阅' : '启用订阅'}"><input type="checkbox" data-action="sub-toggle" data-id="${s.id}" ${s.enabled ? 'checked' : ''}><span class="track"></span></label>
      </div>
      <div class="sub-stats">
        <div class="sub-stat"><small>状态</small><strong style="color:${statusColor}">${esc(statusMap[s.last_status] || s.last_status || '待检查')}</strong></div>
        <div class="sub-stat"><small>上次检查</small><strong>${fmtRel(s.last_checked_at)}</strong></div>
        <div class="sub-stat"><small>${thirdLabel}</small><strong>${fmtNum(s.new_count || 0)}</strong></div>
      </div>
      ${s.last_error ? `<div class="notice warn" style="padding:7px 10px;font-size:11.5px">${icon('alertTriangle')}<div style="word-break:break-word">${esc(s.last_error.slice(0, 140))}</div></div>` : ''}
      ${events.length ? `<div class="sub-works">${events.map(ev => `<div class="sub-work-row"><span class="badge" style="height:18px;font-size:10px">${ev.kind === 'live' ? '直播' : ev.kind === 'work' ? '评论' : '作品'}</span><span class="t">${esc(ev.title || ev.event_key || '新事件')}</span><span style="color:var(--text-3);font-size:11px;flex:none">${fmtRel(ev.created_at)}</span></div>`).join('')}</div>` : (works.length ? `<div class="sub-works">${works.map(w => `<div class="sub-work-row"><span class="badge" style="height:18px;font-size:10px">${w.is_new ? '新' : '已采'}</span><span class="t">${esc(w.title || w.work_id)}</span><span style="color:var(--text-3);font-size:11px;flex:none">${fmtRel(w.first_seen_at)}</span></div>`).join('')}</div>` : `<div style="font-size:12px;color:var(--text-3)">${esc(km.hint)} · 暂无新事件</div>`)}
      <div class="sub-actions">
        <button class="btn btn-sm btn-soft" data-action="sub-check" data-id="${s.id}">${icon('refresh')}立即检查</button>
        <button class="btn btn-sm" data-action="sub-edit" data-id="${s.id}">${icon('edit')}设置</button>
        <button class="btn btn-sm btn-ghost" style="margin-left:auto;color:var(--danger)" data-action="sub-delete" data-id="${s.id}">${icon('trash')}删除</button>
      </div>
    </div>`;
  }).join('')}</div>` : `<div class="card">${emptyState('bell', '还没有订阅任务', '粘贴账号主页、单条作品或直播间链接，自动监测新作品、新评论与开播状态。', `<button class="btn btn-primary btn-sm" data-action="sub-create">${icon('plus')}新建订阅</button>`)}</div>`}`;
}
function openSubscriptionModal(existing = null) {
  const s = existing || {};
  const opt = subOptions(s.options || {});
  const kind = existing ? subKind(s) : '';
  const km = existing ? subKindMeta(kind) : null;
  const intervals = [[300, '每 5 分钟'], [600, '每 10 分钟'], [900, '每 15 分钟'], [1800, '每 30 分钟'], [3600, '每 1 小时'], [21600, '每 6 小时']];
  if (s.interval_sec && !intervals.some(x => x[0] === Number(s.interval_sec))) intervals.push([Number(s.interval_sec), fmtInterval(s.interval_sec)]);
  const body = `
    <div class="field"><label>链接（账号主页 / 单条作品 / 直播间）</label><input class="input" id="sub-url" placeholder="账号主页、作品链接或直播间链接，例如 https://v.kuaishou.com/…" value="${esc(existing ? s.url : '')}" ${existing ? 'readonly style="opacity:.72"' : ''} autocomplete="off"><div class="hint">${existing ? `当前监测类型：${esc(km.label)}。链接已绑定，如需更换目标请新建订阅。` : '系统根据链接自动识别类型：账号主页 → 新作品监测；单条作品 → 评论监测；直播间 → 开播监测并自动录制。快手主页需 App 分享的完整链接（带 shareToken 等参数）。'}</div></div>
    <div class="form-grid">
      <div class="field"><label>检查间隔</label><select class="select" id="sub-interval">${intervals.map(([v, l]) => `<option value="${v}" ${Number(s.interval_sec || 900) === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
      <div class="field"><label>画质偏好（作品 / 直播）</label><select class="select" id="sub-quality">${[['best', '最佳画质'], ['1080p', '1080P'], ['720p', '720P'], ['540p', '540P']].map(([v, l]) => `<option value="${v}" ${opt.quality === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
    </div>
    <div class="form-grid">
      <div class="field"><label>账号单次采集作品上限</label><input class="input" id="sub-maxworks" type="number" min="1" max="200" value="${esc(opt.max_works)}"><div class="hint">仅账号作品监测生效</div></div>
      <div class="field"><label>作品评论：新增评论上限 / 每条回复上限</label><div style="display:flex;gap:8px"><input class="input" id="sub-maxnewcomments" type="number" min="1" max="500" value="${esc(opt.max_new_comments)}" title="单次新增评论上限"><input class="input" id="sub-maxreplies" type="number" min="0" max="200" value="${esc(opt.max_replies)}" title="每条评论回复上限"></div></div>
    </div>
    <div class="form-grid">
      <div class="field"><label>直播分段时长（秒）</label><input class="input" id="sub-seg-seconds" type="number" min="2" max="3600" value="${esc(opt.segment_seconds)}"></div>
      <div class="field"><label>单片大小上限（MB，0 不限）</label><input class="input" id="sub-seg-mb" type="number" min="0" max="4096" value="${esc(opt.segment_max_mb)}"></div>
    </div>
    <div class="form-grid">
      <label class="switch-card"><input type="checkbox" id="sub-download" ${opt.download ? 'checked' : ''}><span class="track"></span><div><div class="sc-title">自动下载新作品</div><div class="sc-desc">发现新作品后自动下载视频/图文与封面</div></div></label>
      <label class="switch-card"><input type="checkbox" id="sub-comments" ${opt.include_comments ? 'checked' : ''}><span class="track"></span><div><div class="sc-title">同时采集作品评论</div><div class="sc-desc">抓取一级评论、二级回复与评论图片</div></div></label>
      <label class="switch-card"><input type="checkbox" id="sub-replies" ${opt.include_replies ? 'checked' : ''}><span class="track"></span><div><div class="sc-title">评论监测包含二级回复</div><div class="sc-desc">新一级评论出现时同步抓取其回复</div></div></label>
      <label class="switch-card"><input type="checkbox" id="sub-autorecord" ${opt.auto_record ? 'checked' : ''}><span class="track"></span><div><div class="sc-title">开播自动录制</div><div class="sc-desc">直播间开播时自动创建多画质录制任务</div></div></label>
      <label class="switch-card"><input type="checkbox" id="sub-danmaku" ${opt.danmaku ? 'checked' : ''}><span class="track"></span><div><div class="sc-title">采集直播弹幕</div><div class="sc-desc">按分类实时入库直播弹幕</div></div></label>
    </div>`;
  openModal({
    title: existing ? '编辑订阅设置' : '新建订阅', subtitle: '首次检查建立基线；之后只对新增作品、评论或开播事件自动处理',
    body,
    footer: `<button class="btn" data-action="close-modal">取消</button><button class="btn btn-primary" id="sub-save">${icon('check')}${existing ? '保存修改' : '创建订阅'}</button>`,
    onMount(el, close) {
      el.querySelector('#sub-save').addEventListener('click', async () => {
        const url = el.querySelector('#sub-url').value.trim();
        if (!url) { toast('请输入账号主页、作品或直播间链接', 'warn'); return; }
        const interval_sec = Number(el.querySelector('#sub-interval').value);
        const num = (id, d, lo, hi) => Math.max(lo, Math.min(hi, Number(el.querySelector(id)?.value) || d));
        const options = {
          download: el.querySelector('#sub-download').checked, include_comments: el.querySelector('#sub-comments').checked,
          quality: el.querySelector('#sub-quality').value, max_works: num('#sub-maxworks', 5, 1, 200),
          include_replies: el.querySelector('#sub-replies').checked, max_replies: num('#sub-maxreplies', 30, 0, 200),
          max_new_comments: num('#sub-maxnewcomments', 100, 1, 500), auto_record: el.querySelector('#sub-autorecord').checked,
          danmaku: el.querySelector('#sub-danmaku').checked, segment_seconds: num('#sub-seg-seconds', 10, 2, 3600),
          segment_max_mb: num('#sub-seg-mb', 0, 0, 4096),
        };
        const btn = el.querySelector('#sub-save'); btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>处理中…';
        try {
          if (existing) {
            await api(`/api/subscriptions/${existing.id}`, { method: 'PATCH', body: { interval_sec, options } });
            toast('订阅设置已更新', 'success');
          } else {
            await api('/api/subscriptions', { method: 'POST', body: { url, interval_sec, options } });
            toast('订阅已创建，首次检查将建立基线', 'success');
          }
          close();
          await loadSubscriptions();
        } catch (e) { toast(e.message, 'error'); btn.disabled = false; btn.innerHTML = `${icon('check')}${existing ? '保存修改' : '创建订阅'}`; }
      });
    },
  });
}

// ------------------------------------------------------------------ 规则中心
async function loadRules(silent = false) {
  const root = $('#page-root');
  if (!silent) root.innerHTML = rulesSkeleton();
  try {
    const res = await api('/api/rules');
    state.rules.items = res.items || [];
    state.rules.limits = res.limits || {};
    state.rules.syncUrl = res.rule_sync_url || '';
    if (state.route === 'rules') {
      if (state.rules.selected) renderRuleEditor();
      else root.innerHTML = '<div class="page-enter">' + rulesHtml() + '</div>';
    }
  } catch (e) {
    if (state.route === 'rules') root.innerHTML = emptyState('alertTriangle', '规则加载失败', e.message, `<button class="btn" data-action="refresh-page">${icon('refresh')}重试</button>`);
  }
}
function rulesSkeleton() {
  return `<div class="page-enter"><div class="skeleton" style="height:44px;border-radius:10px;margin-bottom:12px"></div><div class="rules-grid">${'<div class="sk-box" style="height:190px"></div>'.repeat(2)}</div></div>`;
}
function capabilityLabel(k) {
  const map = { work: '作品采集', work_types: '作品类型', work_single: '单作品', work_batch: '批量作品', comments: '评论采集', comments_l1: '一级评论', comments_l2: '二级回复', comment_replies: '二级回复', comment_media: '评论图片', comment_stickers: '评论表情', user_works: '用户作品列表', user_posts: '用户作品列表', live: '直播采集', live_multi_quality: '直播多画质', danmaku: '直播弹幕', danmaku_guest: '游客弹幕', danmaku_requires_login: '弹幕需登录', guest_cookie: '游客 Cookie', login_cookie: '登录 Cookie', subscription: '订阅监测' };
  return map[k] || k;
}
function capabilityItemHtml(k, v) {
  const ok = Array.isArray(v) ? v.length > 0 : !!v;
  let label = capabilityLabel(k);
  if (Array.isArray(v)) label += '：' + v.map(x => ({ video: '视频', image: '图文', atlas: '图集' }[x] || x)).join(' / ');
  return `<span class="cap-item ${ok ? 'ok' : 'no'}">${icon(ok ? 'check' : 'x')}${esc(label)}</span>`;
}
function rulesHtml() {
  const r = state.rules;
  return `
  <div class="notice compact" style="margin-bottom:12px">${icon('sparkles')}<div><strong>规则热更新：</strong>接口域名、端点、签名参数、限流阈值与能力位集中在 JSON 规则中，保存后立即生效并重建适配器，内置默认可一键恢复。</div></div>
  <div class="section-head"><div><h2>平台规则</h2><div class="sub">点击卡片编辑 JSON 规则并热应用</div></div><div class="actions"><button class="btn btn-sm" data-action="rules-refresh">${icon('refresh')}刷新</button></div></div>
  <div class="rules-grid">${(r.items || []).map(item => `
    <div class="rule-card card" data-action="rule-open" data-platform="${esc(item.platform)}" tabindex="0">
      <div class="top"><h3>${platformBadge(item.platform)}<span style="font-weight:600">${esc(item.name)}</span></h3><span class="badge blue">v${esc(item.version)}</span></div>
      <div class="desc">${esc((item.notes || '暂无规则说明').slice(0, 120))}</div>
      <div class="cap-grid">${Object.entries(item.capabilities || {}).map(([k, v]) => capabilityItemHtml(k, v)).join('')}</div>
      <div style="display:flex;align-items:center;justify-content:space-between;font-size:11.5px;color:var(--text-3);border-top:1px solid var(--border);padding-top:9px;margin-top:2px"><span>${esc(item.source === 'builtin' ? '内置规则' : item.source === 'api' ? '控制台热更新' : item.source || '自定义')} · ${fmtRel(item.updated_at)}</span><span style="color:var(--primary);font-weight:500">编辑规则 ${icon('chevronRight')}</span></div>
    </div>`).join('')}</div>
  <div class="section-head"><div><h2>实时限流状态</h2><div class="sub">由规则中的 rate_limit 配置驱动</div></div></div>
  <div class="rules-grid">${Object.entries(r.limits || {}).map(([p, l]) => `<div class="card card-pad">
    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px"><strong style="font-size:13.5px">${platformBadge(p)} 限流器</strong><span class="badge ${l.cooldown_remaining_s > 0 ? 'warn' : 'green'}">${l.cooldown_remaining_s > 0 ? `冷却 ${l.cooldown_remaining_s}s` : '正常'}</span></div>
    <div class="limit-grid">
      <div class="limit-item"><small>速率上限</small><strong>${l.rate_per_second} 次/秒</strong></div>
      <div class="limit-item"><small>最小间隔</small><strong>${l.interval_ms} ms</strong></div>
      <div class="limit-item"><small>连续失败</small><strong>${l.consecutive_failures || 0}</strong></div>
      <div class="limit-item"><small>累计请求</small><strong>${fmtNum(l.total_requests ?? l.requests ?? 0)}</strong></div>
    </div>
    ${l.last_error ? `<div style="font-size:11.5px;color:var(--warn);margin-top:9px;word-break:break-word">${esc(l.last_error)}</div>` : ''}
  </div>`).join('')}</div>
  <div class="section-head"><div><h2>远端规则同步</h2><div class="sub">从自托管 JSON 地址拉取全部平台规则并热应用</div></div></div>
  <div class="card card-pad" style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
    <input class="input" id="rule-sync-url" placeholder="https://your-host/rules.json" value="${esc(state.rules.syncUrl || '')}" style="flex:1;min-width:220px" autocomplete="off">
    <button class="btn btn-soft" data-action="rule-sync">${icon('cloud')}立即同步</button>
  </div>`;
}
async function openRuleEditor(platform) {
  const root = $('#page-root');
  root.innerHTML = `<div class="page-enter"><div class="sk-row" style="margin-bottom:16px"><div class="skeleton" style="width:100px;height:34px;border-radius:10px"></div><div class="skeleton sk-line" style="width:160px"></div></div><div class="skeleton" style="height:560px;border-radius:18px"></div></div>`;
  try {
    const res = await api(`/api/rules/${encodeURIComponent(platform)}`);
    state.rules.selected = res.rule;
    state.rules.editorText = JSON.stringify(res.rule, null, 2);
    state.rules.dirty = false;
    renderRuleEditor();
  } catch (e) {
    root.innerHTML = emptyState('alertTriangle', '规则加载失败', e.message, `<button class="btn" data-action="rule-back">返回规则中心</button>`);
  }
}
function renderRuleEditor() {
  const root = $('#page-root');
  const rule = state.rules.selected;
  if (!rule) return;
  const p = rule.platform;
  const lim = (state.rules.limits || {})[p] || {};
  root.innerHTML = `<div class="page-enter">
    <div class="filter-bar" style="margin-bottom:14px">
      <button class="btn btn-sm" data-action="rule-back">${icon('arrowLeft')}返回规则中心</button>
      <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">${platformBadge(p)}<strong style="font-size:15px">${esc(rule.name || p)} 规则</strong><span class="badge blue">v${esc(rule.version)}</span></div>
      <div class="spacer"></div>
      <button class="btn btn-sm" data-action="rule-format">${icon('fileText')}格式化</button>
      <button class="btn btn-sm" data-action="rule-reset">${icon('refresh')}恢复内置默认</button>
      <button class="btn btn-sm btn-primary" data-action="rule-save">${icon('check')}保存并热应用</button>
    </div>
    <div class="rule-editor-wrap">
      <textarea class="rule-editor" id="rule-editor" spellcheck="false" autocomplete="off" aria-label="平台规则 JSON">${esc(state.rules.editorText)}</textarea>
      <div class="rule-side">
        <div class="notice">${icon('zap')}<div><strong>热生效说明：</strong>保存后会校验版本、接口、限流与能力字段，立即重建对应平台适配器与限流参数；若新规则导致请求异常，可点「恢复内置默认」快速回滚。</div></div>
        <div class="card card-pad" style="padding:14px 16px">
          <div style="font-size:13px;font-weight:700;margin-bottom:8px">规则说明</div>
          <div style="font-size:12.5px;color:var(--text-2);line-height:1.7;white-space:pre-wrap">${esc(rule.notes || '暂无说明')}</div>
        </div>
        <div class="card card-pad" style="padding:14px 16px">
          <div style="font-size:13px;font-weight:700;margin-bottom:8px">能力位</div>
          <div class="cap-grid">${Object.entries(rule.capabilities || {}).map(([k, v]) => capabilityItemHtml(k, v)).join('')}</div>
        </div>
        <div class="card card-pad" style="padding:14px 16px">
          <div style="font-size:13px;font-weight:700;margin-bottom:8px">当前限流与域名</div>
          <div class="limit-grid">
            <div class="limit-item"><small>速率</small><strong>${lim.rate_per_second ?? rule.rate_limit?.rate_per_second ?? '—'}/s</strong></div>
            <div class="limit-item"><small>间隔</small><strong>${lim.interval_ms ?? rule.rate_limit?.interval_ms ?? '—'} ms</strong></div>
            <div class="limit-item"><small>冷却剩余</small><strong>${lim.cooldown_remaining_s ?? 0} s</strong></div>
            <div class="limit-item"><small>连续失败</small><strong>${lim.consecutive_failures ?? 0}</strong></div>
          </div>
          <div style="margin-top:10px;font-size:12px;color:var(--text-2);line-height:1.8">
            <div><span style="color:var(--text-3)">接口域名：</span><span style="font-family:var(--mono);font-size:11px">${esc((rule.hosts || rule.api?.hosts || []).join(', ') || '—')}</span></div>
            <div><span style="color:var(--text-3)">规则来源：</span>${esc(rule.source || 'builtin')}</div>
          </div>
        </div>
        <div class="card card-pad" style="padding:14px 16px">
          <div style="font-size:13px;font-weight:700;margin-bottom:8px">常用字段速查</div>
          <div style="font-size:12px;color:var(--text-2);line-height:1.8">
            <div><code>version</code>：规则版本号，建议日期 + 序号，如 2026.12.16.3</div>
            <div><code>hosts</code>：匹配该平台的链接域名列表</div>
            <div><code>rate_limit</code>：限流阈值、冷却时间与并发参数</div>
            <div><code>api</code>：接口端点与公共查询参数</div>
            <div><code>live_quality_order</code>：直播画质优先级</div>
            <div><code>capabilities</code>：能力开关，控制 UI 与降级提示</div>
          </div>
        </div>
      </div>
    </div>
  </div>`;
  const ta = $('#rule-editor');
  if (ta) ta.addEventListener('input', () => { state.rules.editorText = ta.value; state.rules.dirty = true; });
}

// ------------------------------------------------------------------ 身份与风控
async function loadIdentities(silent = false) {
  const root = $('#page-root');
  if (!silent) root.innerHTML = identitiesSkeleton();
  try {
    const res = await api('/api/identities');
    state.identities = res.items || [];
    state.risk = res.risk_events || [];
    state.limits = res.limits || {};
    state.cookieMode = res.cookie_mode;
    if (state.route === 'identity') root.innerHTML = '<div class="page-enter">' + identitiesHtml() + '</div>';
  } catch (e) {
    if (state.route === 'identity') root.innerHTML = emptyState('alertTriangle', '身份信息加载失败', e.message, `<button class="btn" data-action="refresh-page">${icon('refresh')}重试</button>`);
  }
}
function identitiesSkeleton() {
  return `<div class="page-enter"><div class="skeleton" style="height:44px;border-radius:10px;margin-bottom:12px"></div><div class="identity-grid">${'<div class="sk-box" style="height:210px"></div>'.repeat(4)}</div><div class="sk-box" style="height:160px;margin-top:14px"></div></div>`;
}
function identitiesHtml() {
  const list = state.identities || [];
  const find = (p, k) => list.find(x => x.platform === p && x.kind === k) || { platform: p, kind: k, exists: false, status: 'missing' };
  const limits = state.limits || {};
  const risk = state.risk || [];
  const card = (p, kind, label, desc, extraActions) => {
    const id = find(p, kind);
    const ok = id.exists && id.status === 'active';
    const stCls = ok ? 'green' : id.exists ? (id.status === 'cooldown' ? 'warn' : 'warn') : 'outline';
    const stText = ok ? '可用' : !id.exists ? '未建立' : id.status === 'cooldown' ? '冷却中' : id.status === 'stale' ? '待刷新' : id.status;
    return `<div class="identity-card card">
      <div class="identity-head"><h3>${platformBadge(p)}<span>${label}</span></h3><span class="badge ${stCls}">${esc(stText)}</span></div>
      <div style="font-size:12px;color:var(--text-3);line-height:1.6">${desc}</div>
      <div class="identity-detail">
        <div class="row"><span>Cookie 数量</span><strong>${id.cookie_count || 0}</strong></div>
        ${kind === 'guest' ? `<div class="row"><span>会话 webid</span><strong style="font-family:var(--mono);font-size:11.5px">${esc(id.device?.webid || '—')}${id.device?.verified ? ' <span class="badge green" style="height:18px;font-size:10px">已绑定</span>' : ''}</strong></div>
        <div class="row"><span>引导来源</span><strong>${esc(id.device?.source === 'browser' ? '无头浏览器引导' : id.device?.source === 'manual' ? '手动 Cookie' : id.device?.source || '—')}</strong></div>
        <div class="row"><span>UIFID 长度</span><strong>${id.device?.uifid_len ?? '—'}</strong></div>` : `<div class="row"><span>Cookie 摘要</span><strong style="font-family:var(--mono);font-size:11px">${esc((id.cookie_names || []).slice(0, 4).join(', ') || '—')}</strong></div>`}
        <div class="row"><span>最近使用</span><strong>${fmtRel(id.last_used_at)} · ${id.use_count || 0} 次</strong></div>
        <div class="row"><span>更新时间</span><strong>${fmtRel(id.updated_at)}</strong></div>
        ${id.last_error ? `<div class="row"><span>最近错误</span><strong style="color:var(--warn);font-size:11.5px">${esc(id.last_error.slice(0, 80))}</strong></div>` : ''}
      </div>
      <div class="identity-actions">${extraActions(id)}</div>
    </div>`;
  };
  return `
  <div class="notice compact" style="margin-bottom:12px">${icon('shield')}<div><strong>游客态优先：</strong>抖音通过无头浏览器引导获取 <code>UIFID_TEMP</code>、<code>ttwid</code> 并绑定会话 webid；快手自动生成游客 <code>did</code>。仅游客态无法覆盖的能力才按需使用登录 Cookie。</div></div>
  <div class="identity-grid">
    ${card('douyin', 'guest', '游客身份', '用于抖音作品、评论、用户主页、直播与弹幕的默认身份；过期或风控时自动刷新。', id => `<button class="btn btn-sm btn-soft" data-action="identity-refresh" data-platform="douyin">${icon('refresh')}刷新游客身份</button><button class="btn btn-sm" data-action="identity-guest" data-platform="douyin">${icon('key')}手动设置游客 Cookie</button>${id.exists ? `<button class="btn btn-sm btn-ghost" style="color:var(--danger)" data-action="identity-delete" data-platform="douyin" data-kind="guest">${icon('trash')}清除</button>` : ''}`)}
    ${card('kuaishou', 'guest', '游客身份', '基于随机 did 的 H5 游客会话，用于快手作品、评论、直播推荐与多画质流。', id => `<button class="btn btn-sm btn-soft" data-action="identity-refresh" data-platform="kuaishou">${icon('refresh')}重置游客 did</button>${id.exists ? `<button class="btn btn-sm btn-ghost" style="color:var(--danger)" data-action="identity-delete" data-platform="kuaishou" data-kind="guest">${icon('trash')}清除</button>` : ''}`)}
    ${card('douyin', 'login', '登录态 Cookie（备用）', '仅在游客态受限或需要登录能力时使用；导入后保存到本地 SQLite，不明文展示。', id => `<button class="btn btn-sm btn-soft" data-action="identity-login" data-platform="douyin">${icon('key')}${id.exists ? '更新登录 Cookie' : '导入登录 Cookie'}</button>${id.exists ? `<button class="btn btn-sm btn-ghost" style="color:var(--danger)" data-action="identity-delete" data-platform="douyin" data-kind="login">${icon('trash')}移除</button>` : ''}`)}
    ${card('kuaishou', 'login', '登录态 Cookie（备用）', '当前版本快手游客弹幕与用户主页仍受风控限制；可保存登录态 Cookie 作为后续登录能力的凭证储备，普通请求仍优先游客身份。', id => `<button class="btn btn-sm btn-soft" data-action="identity-login" data-platform="kuaishou">${icon('key')}${id.exists ? '更新登录 Cookie' : '导入登录 Cookie'}</button>${id.exists ? `<button class="btn btn-sm btn-ghost" style="color:var(--danger)" data-action="identity-delete" data-platform="kuaishou" data-kind="login">${icon('trash')}移除</button>` : ''}`)}
  </div>
  <div class="section-head"><div><h2>风控与限流状态</h2><div class="sub">请求令牌桶、冷却时间与最近风控事件</div></div><button class="btn btn-sm" data-action="identity-refresh-page">${icon('refresh')}刷新</button></div>
  <div class="rules-grid">
    ${Object.entries(limits).map(([p, l]) => `<div class="card card-pad">
      <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:10px"><strong style="font-size:13.5px">${platformBadge(p)} 请求保护</strong><span class="badge ${l.cooldown_remaining_s > 0 ? 'warn' : 'green'}">${l.cooldown_remaining_s > 0 ? `冷却 ${l.cooldown_remaining_s}s` : '正常'}</span></div>
      <div class="limit-grid">
        <div class="limit-item"><small>速率 / 间隔</small><strong>${l.rate_per_second}/s · ${l.interval_ms}ms</strong></div>
        <div class="limit-item"><small>连续失败</small><strong>${l.consecutive_failures || 0}</strong></div>
        <div class="limit-item"><small>累计请求</small><strong>${fmtNum(l.total_requests ?? l.requests ?? 0)}</strong></div>
        <div class="limit-item"><small>风控命中</small><strong>${fmtNum(l.risk_controls ?? l.risk_hits ?? 0)}</strong></div>
      </div>
      ${l.last_error ? `<div style="font-size:11.5px;color:var(--warn);margin-top:9px;word-break:break-word">${esc(l.last_error)}</div>` : ''}
    </div>`).join('')}
  </div>
  <div class="card" style="margin-top:14px">
    ${risk.length ? `<div class="table-wrap"><table class="table"><thead><tr><th>时间</th><th>平台</th><th>类型</th><th>说明</th></tr></thead><tbody>${risk.map(r => `<tr><td class="num">${fmtDateTime(r.created_at)}</td><td>${platformBadge(r.platform || '')}</td><td><span class="badge ${r.kind === 'risk_control' || r.kind === 'error' ? 'red' : 'warn'}">${esc(r.kind)}</span></td><td style="word-break:break-word">${esc(r.message)}</td></tr>`).join('')}</tbody></table></div>` : emptyState('shield', '暂无风控事件', '平台限流、冷却与游客身份刷新记录会展示在这里。')}
  </div>`;
}
function openCookieModal(platform, kind) {
  const isGuest = kind === 'guest';
  const body = `
    <div class="notice warn">${icon('alertTriangle')}<div>${isGuest ? '手动游客 Cookie 仅在无法使用无头浏览器引导时使用。需要至少包含 <code>ttwid</code> 与 <code>UIFID_TEMP</code>（页面脚本生成的游客指纹）。' : '登录态 Cookie 仅用于游客态无法覆盖的能力，普通请求仍优先游客身份。请确保你拥有该账号的合法使用权限。'}</div></div>
    <div class="field"><label>Cookie 字符串</label><textarea class="textarea" id="cookie-raw" rows="6" placeholder="从浏览器开发者工具复制完整 Cookie 字符串，例如：ttwid=1%7C...; UIFID_TEMP=...; sessionid=..." style="font-family:var(--mono);font-size:12px"></textarea><div class="hint">仅保存在本地 SQLite 的 platform_identities 表中，接口返回只显示 Cookie 名称数量，不会回显原文。</div></div>`;
  openModal({
    title: isGuest ? '手动设置抖音游客 Cookie' : `导入${PLATFORM_NAME[platform]}${kind === 'login' ? '登录态' : '游客'} Cookie`,
    subtitle: isGuest ? '保存后下一次请求即生效' : '按需使用，可随时移除',
    body,
    footer: `<button class="btn" data-action="close-modal">取消</button><button class="btn btn-primary" id="cookie-save">${icon('check')}保存</button>`,
    onMount(el, close) {
      el.querySelector('#cookie-save').addEventListener('click', async () => {
        const raw = el.querySelector('#cookie-raw').value.trim();
        if (!raw) { toast('请粘贴 Cookie 字符串', 'warn'); return; }
        const btn = el.querySelector('#cookie-save'); btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>保存中…';
        try {
          await api('/api/identities', { method: 'POST', body: { platform, kind, cookie: raw } });
          toast(isGuest ? '游客 Cookie 已保存，将自动绑定会话 webid' : '登录 Cookie 已保存', 'success');
          close(); await loadIdentities();
        } catch (e) { toast(e.message, 'error'); btn.disabled = false; btn.innerHTML = `${icon('check')}保存`; }
      });
    },
  });
}

// ------------------------------------------------------------------ 云存储
async function loadStorage(silent = false) {
  const root = $('#page-root');
  if (!silent) root.innerHTML = storageSkeleton();
  try {
    const [status, objects] = await Promise.all([api('/api/storage/status'), api('/api/storage/objects?limit=100')]);
    state.storage.status = status;
    state.storage.objects = objects.items || [];
    if (state.route === 'storage') root.innerHTML = '<div class="page-enter">' + storageHtml() + '</div>';
  } catch (e) {
    if (state.route === 'storage') root.innerHTML = emptyState('alertTriangle', '存储状态加载失败', e.message, `<button class="btn" data-action="refresh-page">${icon('refresh')}重试</button>`);
  }
}
function storageSkeleton() {
  return `<div class="page-enter"><div class="skeleton" style="height:74px;border-radius:12px;margin-bottom:12px"></div><div class="sk-stat-grid">${'<div class="skeleton sk-stat"></div>'.repeat(4)}</div><div class="sk-box" style="height:170px;margin-top:14px"></div><div class="sk-box" style="height:200px;margin-top:14px"></div></div>`;
}
function storageHtml() {
  const st = state.storage.status || {}; const objs = state.storage.objects || [];
  const o = st.objects || {};
  const stCls = st.writable ? 'green' : st.configured ? 'warn' : 'outline';
  const stText = st.writable ? '可读写 · 已连接' : st.configured ? '缺少 Token' : '未配置';
  return `
  <div class="card storage-hero">
    <div class="logo-box">HF</div>
    <div class="info"><h2>Hugging Face Bucket <span class="badge ${stCls}" style="vertical-align:2px;margin-left:4px">${stText}</span></h2><p>将本地采集的媒体文件、元数据 JSON、评论导出与直播片段归档到 Hugging Face Bucket，支持公共 resolve 链接直连访问。</p></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
      <button class="btn" data-action="storage-refresh">${icon('refresh')}刷新</button>
      <button class="btn btn-primary" data-action="storage-sync" ${st.writable ? '' : 'disabled'}>${icon('upload')}${st.writable ? '同步全部到 Bucket' : '配置后可同步'}</button>
    </div>
  </div>
  ${!st.configured ? `<div class="notice warn" style="margin-top:14px">${icon('alertTriangle')}<div><strong>尚未配置 Hugging Face Bucket。</strong>在项目根目录的 <code>.env</code> 文件中填写以下变量并重启服务即可启用；也可通过系统环境变量注入：</div></div>
  <div class="code-block" style="margin-top:8px">STREAMKEEPER_HF_TOKEN=hf_xxxxxxxxxxxxxxxxxxxx
STREAMKEEPER_HF_BUCKET=your-username/streamvault-media
STREAMKEEPER_HF_AUTO_SYNC=true
# 可选：自定义公共访问域名前缀
# STREAMKEEPER_HF_PUBLIC_BASE_URL=https://huggingface.co/buckets/your-username/streamvault-media/resolve</div>` : (!st.token_set ? `<div class="notice warn" style="margin-top:14px">${icon('alertTriangle')}<div><strong>Bucket 已填写但缺少访问 Token。</strong>请设置 <code>STREAMKEEPER_HF_TOKEN</code> 后重启服务。</div></div>` : '')}
  <div class="stat-grid" style="margin-top:16px">
    <div class="stat-card card"><div class="stat-top"><span class="stat-label">Bucket</span><span class="stat-icon">${icon('cloud')}</span></div><div class="stat-value" style="font-size:16px;letter-spacing:0;word-break:break-all">${esc(st.bucket || '未配置')}</div><div class="stat-foot">公共链接模板：${esc(st.public_url_template || '—')}</div></div>
    <div class="stat-card card"><div class="stat-top"><span class="stat-label">已同步对象</span><span class="stat-icon green">${icon('checkCircle')}</span></div><div class="stat-value">${o.synced || 0}<small>/ ${o.total || 0} 个</small></div><div class="stat-foot">失败 ${o.failed || 0} 个 · 累计 ${fmtBytes(o.bytes || 0)}</div></div>
    <div class="stat-card card"><div class="stat-top"><span class="stat-label">自动同步</span><span class="stat-icon warn">${icon('zap')}</span></div><div class="stat-value" style="font-size:20px">${st.auto_sync ? '已开启' : '未开启'}</div><div class="stat-foot">采集/录制完成后自动上传（需配置）</div></div>
    <div class="stat-card card"><div class="stat-top"><span class="stat-label">访问凭证</span><span class="stat-icon purple">${icon('key')}</span></div><div class="stat-value" style="font-size:20px">${st.token_set ? '已配置' : '未配置'}</div><div class="stat-foot">Token 仅从环境变量读取，不落库</div></div>
  </div>
  <div class="section-head"><div><h2>Bucket 远端目录</h2><div class="sub">通过 Hugging Face Bucket 原生 API 浏览远端对象（只读）</div></div></div>
  <div class="card card-pad">
    <div style="display:flex;gap:8px;flex-wrap:wrap">
      <input class="input" id="storage-prefix" placeholder="目录前缀，例如 media/（留空表示根目录）" style="flex:1;min-width:200px" value="${esc(state.storage.remotePrefix || '')}" autocomplete="off">
      <button class="btn btn-soft" data-action="storage-remote-load" ${st.bucket ? '' : 'disabled'}>${icon('folder')}${state.storage.remoteLoading ? '读取中…' : '读取远端清单'}</button>
    </div>
    ${state.storage.remoteError ? `<div class="notice warn" style="margin-top:10px">${icon('alertTriangle')}<div>${esc(state.storage.remoteError)}</div></div>` : ''}
    ${state.storage.remote && state.storage.remote.length ? `<div class="table-wrap" style="margin-top:12px"><table class="table"><thead><tr><th>路径</th><th>类型</th><th>大小</th></tr></thead><tbody>${state.storage.remote.slice(0, 100).map(r => `<tr><td class="mono">${esc(r.path || '')}</td><td>${esc(r.type || 'file')}</td><td class="num">${fmtBytes(r.size || 0)}</td></tr>`).join('')}</tbody></table></div>` : (state.storage.remote ? `<div style="margin-top:12px;font-size:12.5px;color:var(--text-3)">远端目录为空</div>` : `<div style="margin-top:10px;font-size:12px;color:var(--text-3)">点击「读取远端清单」查看 Bucket 中已归档的文件。</div>`)}
  </div>
  <div class="section-head"><div><h2>本地同步记录</h2><div class="sub">最近 100 个归档对象</div></div></div>
  <div class="card">
    ${objs.length ? `<div class="table-wrap"><table class="table"><thead><tr><th>远端路径</th><th>状态</th><th>大小</th><th>同步时间</th><th>公共链接</th></tr></thead><tbody>${objs.map(x => `<tr><td class="mono">${esc(x.remote_path)}</td><td><span class="badge ${x.status === 'synced' ? 'green' : x.status === 'error' ? 'red' : 'warn'}">${esc(x.status === 'synced' ? '已同步' : x.status === 'error' ? '失败' : '待同步')}</span>${x.error ? `<div style="font-size:11px;color:var(--danger);margin-top:2px">${esc(x.error.slice(0, 60))}</div>` : ''}</td><td class="num">${fmtBytes(x.size_bytes)}</td><td class="num">${fmtRel(x.last_synced_at)}</td><td>${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener" class="mono" style="font-size:11px">打开</a><button class="copy-btn" data-action="copy-text" data-text="${esc(x.url)}">复制</button>` : '—'}</td></tr>`).join('')}</tbody></table></div>` : emptyState('cloud', '还没有同步记录', st.configured ? '点击「同步全部到 Bucket」将本地归档上传到云端。' : '配置 Hugging Face Bucket 后即可上传并生成公共访问链接。')}
  </div>`;
}

// ------------------------------------------------------------------ 设置
async function loadSettings(silent = false) {
  const root = $('#page-root');
  if (!silent) root.innerHTML = settingsSkeleton();
  try {
    const [res, sys] = await Promise.all([api('/api/settings'), api('/api/system/status').catch(() => null)]);
    state.settings = res;
    state.systemStatus = sys;
    if (state.route === 'settings') { root.innerHTML = '<div class="page-enter">' + settingsHtml() + '</div>'; updateThemeButtons(); }
  } catch (e) {
    if (state.route === 'settings') root.innerHTML = emptyState('alertTriangle', '设置加载失败', e.message, `<button class="btn" data-action="refresh-page">${icon('refresh')}重试</button>`);
  }
}
function settingsSkeleton() {
  return `<div class="page-enter"><div class="settings-grid">${'<div class="sk-box" style="height:176px"></div>'.repeat(2)}<div class="sk-box" style="height:200px;grid-column:1/-1"></div>${'<div class="sk-box" style="height:176px"></div>'.repeat(2)}</div></div>`;
}
function settingsHtml() {
  const s = state.settings || {}; const hf = s.hf || {}; const auth = s.auth || {}; const sys = state.systemStatus || {};
  const row = (k, v) => `<div class="setting-row"><span class="k">${k}</span><span class="v">${v}</span></div>`;
  const uptime = sys.uptime_seconds ? fmtDuration(sys.uptime_seconds) : '—';
  const lastMaint = sys.last_maintenance && sys.last_maintenance.at ? fmtRel(sys.last_maintenance.at) : '尚未执行';
  const cache = sys.response_cache || {};
  const cacheHits = Object.values(cache).reduce((a, x) => a + Number(x.hits || 0), 0);
  const runtimeRows = [
    row('应用版本', `流藏 StreamVault v${esc(s.version || '1.0.0')}`),
    row('任务并发槽位', esc(s.max_workers ?? '—') + ' 个（直播录制不占普通槽位）'),
    row('下载并发', esc(s.download_concurrency ?? '—') + ' 个连接'),
    row('平台并发', esc(s.platform_concurrency ?? '—') + ' 个请求'),
    row('默认画质', esc(s.default_quality || 'best')),
    row('直播分段时长', esc(s.segment_seconds ?? '—') + ' 秒'),
    row('单文件大小上限', Number(s.segment_max_mb || 0) > 0 ? esc(s.segment_max_mb) + ' MB' : '不限制（仅按时长分段）'),
    row('订阅调度间隔', esc(s.scheduler_interval ?? '—') + ' 秒'),
    row('连续运行时间', esc(uptime)),
    row('内存 / 数据库', `${esc(sys.memory_rss_mb ?? '—')} MB · DB ${fmtBytes((sys.db_bytes || 0) + (sys.db_wal_bytes || 0))}`),
    row('任务看门狗', esc(sys.task_stale_seconds ? `${Math.round(sys.task_stale_seconds / 60)} 分钟无心跳自动回收` : '已关闭')),
    row('响应缓存', `命中 ${cacheHits} · 合并 ${Object.values(cache).reduce((a, x) => a + Number(x.coalesced || 0), 0)} 次并发`),
    row('最近维护清理', esc(lastMaint)),
  ].join('');
  return `
  <div class="settings-grid">
    <div class="settings-card card">
      <h3>${icon('sun')}外观与主题</h3>
      <div class="setting-rows">
        <div class="setting-row"><div><div class="k">界面主题</div><div class="hint-line">自动模式跟随系统</div></div>
          <div class="segmented">
            <button data-action="theme-set" data-theme-option="auto" class="${state.theme === 'auto' ? 'active' : ''}">自动</button>
            <button data-action="theme-set" data-theme-option="light" class="${state.theme === 'light' ? 'active' : ''}">浅色</button>
            <button data-action="theme-set" data-theme-option="dark" class="${state.theme === 'dark' ? 'active' : ''}">暗夜</button>
          </div>
        </div>
        ${row('当前配色', resolveTheme() === 'dark' ? '暗夜 · 墨黑' : '高级白 · 墨白')}
        ${row('界面密度', '紧凑模式 · 操作与配置优先')}
        ${row('响应式布局', '电脑端侧边导航 · 移动端底部导航')}
        ${row('骨架屏与动效', '已启用 · 遵循系统减弱动态效果设置')}
      </div>
    </div>
    <div class="settings-card card">
      <h3>${icon('lock')}访问安全</h3>
      <div class="setting-rows">
        ${row('密码访问', auth.enabled === false ? '<span class="badge outline">已关闭</span>' : '<span class="badge green">已启用</span>')}
        ${row('当前密码', auth.password_is_default ? '<span class="badge warn">仍为默认密码</span>' : '<span class="badge green">已自定义</span>')}
        ${row('会话有效期', esc(auth.session_days ?? s.auth_session_days ?? 7) + ' 天 · HttpOnly Cookie')}
        ${row('存储方式', 'PBKDF2-HMAC-SHA256 加盐哈希')}
      </div>
      ${auth.password_is_default ? `<div class="notice warn compact" style="margin-top:6px">${icon('alertTriangle')}<div>当前仍在使用默认访问密码，建议立即修改。</div></div>` : ''}
      <div class="settings-actions"><button class="btn btn-sm btn-soft" style="flex:1" data-action="change-password">${icon('key')}修改访问密码</button>${auth.enabled !== false ? `<button class="btn btn-sm" style="flex:1" data-action="logout">${icon('logout')}退出登录</button>` : ''}</div>
    </div>
    <div class="settings-card card span-2">
      <h3>${icon('sliders')}运行参数</h3>
      <div class="setting-rows two-col">${runtimeRows}</div>
    </div>
    <div class="settings-card card">
      <h3>${icon('shield')}Cookie 与身份策略</h3>
      <div class="setting-rows">
        ${row('Cookie 模式', `<span class="badge blue">${esc(s.cookie_mode || 'guest_first')}</span>`)}
        ${row('游客态优先', '普通采集、评论、直播与弹幕默认使用游客身份')}
        ${row('登录态 Cookie', '仅按需启用，单独存储并可从「身份与风控」移除')}
        ${row('身份列表', `${(s.identities || []).filter(i => i.exists).length} 个已建立身份`)}
      </div>
      <div class="settings-actions"><button class="btn btn-sm btn-soft btn-block" data-action="route-identity">${icon('shield')}管理身份与风控</button></div>
    </div>
    <div class="settings-card card">
      <h3>${icon('cpu')}数据与依赖</h3>
      <div class="setting-rows">
        ${row('数据目录', `<span class="mono-val">${esc(s.data_dir || '—')}</span>`)}
        ${row('SQLite 数据库', 'data/streamkeeper.db（WAL 模式）')}
        ${row('ffmpeg', s.ffmpeg_found ? `<span class="badge green">${esc(s.ffmpeg_bin || 'ffmpeg')} 可用</span>` : `<span class="badge red">${esc(s.ffmpeg_bin || 'ffmpeg')} 未找到</span>`)}
        ${row('Hugging Face Bucket', hf.writable ? `<span class="badge green">已连接</span>` : `<span class="badge outline">未配置</span>`)}
        ${row('订阅规则同步', s.rules_sync_url ? `<span class="mono-val">${esc(s.rules_sync_url)}</span>` : '未配置 STREAMKEEPER_RULES_SYNC_URL')}
      </div>
      <div class="settings-actions"><button class="btn btn-sm btn-soft" style="flex:1" data-action="route-storage">${icon('cloud')}云存储</button><button class="btn btn-sm" style="flex:1" data-action="settings-refresh">${icon('refresh')}刷新</button></div>
    </div>
  </div>
  <div class="card settings-about">
    <div class="about-icon">${icon('sparkles')}</div>
    <div><div class="about-title">流藏 StreamVault</div><div class="about-text">模块化 Python 全栈采集工作台：平台 API / 签名 / 逆向 / 规则 / 工具严格分层，支持规则热更新、游客态优先、后台多任务、断点续传、直播多画质录制与分类弹幕、SQLite 归档与 Hugging Face Bucket 同步。</div></div>
  </div>`;
}

// ------------------------------------------------------------------ 新建采集弹窗
let collectDetectSeq = 0;
let collectDetected = null;
function openCollectModal(presetUrl = '') {
  collectDetected = null;
  const body = `
    <div class="field">
      <label>作品 / 账号 / 直播间链接</label>
      <textarea class="textarea" id="collect-urls" rows="3" placeholder="粘贴抖音或快手链接，支持每行一个批量粘贴…&#10;例如：https://www.douyin.com/video/7716965554133877631" autocomplete="off">${esc(presetUrl)}</textarea>
      <div class="hint" id="collect-detect">支持作品链接、用户主页链接（批量采集账号作品）、直播间链接；自动识别平台与类型。</div>
    </div>
    <div id="collect-live-options" style="display:none;flex-direction:column;gap:12px">
      <div class="notice">${icon('live')}<div><strong>已识别为直播间：</strong>将创建直播录制任务，支持多画质、断线重连、卡顿自愈与分类弹幕。</div></div>
      <div class="form-grid">
        <div class="field"><label>直播画质</label><select class="select" id="collect-live-quality"><option value="best">自动 · 最高可用画质</option><option value="origin">原画</option><option value="1080p">1080P</option><option value="720p">720P</option><option value="540p">540P</option><option value="480p">480P</option></select></div>
        <div class="field"><label>弹幕采集</label><select class="select" id="collect-live-danmaku-mode"><option value="1">开启 · 全部分类</option><option value="0">关闭 · 仅录制画面</option></select></div>
      </div>
      <div class="form-grid">
        <div class="field"><label>分段时长（秒）</label><input class="input" id="collect-live-seg-seconds" type="number" min="2" max="3600" value="10"></div>
        <div class="field"><label>单文件大小上限（MB）</label><input class="input" id="collect-live-seg-mb" type="number" min="0" max="4096" value="0"><div class="hint">0 = 不限制</div></div>
      </div>
    </div>
    <div id="collect-work-options" style="display:flex;flex-direction:column;gap:12px">
      <div class="form-grid">
        <div class="field"><label>视频画质偏好</label><select class="select" id="opt-quality"><option value="best">最佳画质（自动）</option><option value="1080p">1080P</option><option value="720p">720P</option><option value="540p">540P</option><option value="480p">480P</option></select></div>
        <div class="field"><label>账号作品采集上限</label><input class="input" id="opt-maxworks" type="number" min="1" max="500" value="10"><div class="hint">仅对账号主页链接生效，支持直接粘贴账号作品链接列表批量采集</div></div>
      </div>
      <div class="form-grid">
        <div class="field"><label>一级评论上限</label><input class="input" id="opt-maxcomments" type="number" min="1" max="50000" value="200"><div class="hint">支持大体量评论，自动断点续传</div></div>
        <div class="field"><label>每条评论回复上限</label><input class="input" id="opt-maxreplies" type="number" min="0" max="5000" value="50"></div>
      </div>
      <div class="form-grid">
        <div class="field"><label>评论分页上限</label><input class="input" id="opt-commentpages" type="number" min="1" max="2000" value="20"></div>
        <div class="field"><label>并发数（作品 / 回复）</label><div class="concurrency-pair"><label class="mini-input"><span>作品</span><input class="input" id="opt-workconcurrency" type="number" min="1" max="6" value="2" title="作品并发"></label><label class="mini-input"><span>回复</span><input class="input" id="opt-replyconcurrency" type="number" min="1" max="6" value="2" title="回复并发"></label></div></div>
      </div>
      <div class="form-grid">
        <label class="switch-card"><input type="checkbox" id="opt-download" checked><span class="track"></span><div><div class="sc-title">保存作品文件</div><div class="sc-desc">视频 / 图文原图，支持 Range 断点续传</div></div></label>
        <label class="switch-card"><input type="checkbox" id="opt-comments" checked><span class="track"></span><div><div class="sc-title">采集一级 + 二级评论</div><div class="sc-desc">包含评论图片、表情贴纸与用户信息</div></div></label>
        <label class="switch-card"><input type="checkbox" id="opt-cover" checked><span class="track"></span><div><div class="sc-title">保存封面与评论媒体</div><div class="sc-desc">封面图、评论图片与表情贴纸</div></div></label>
        <label class="switch-card"><input type="checkbox" id="opt-music"><span class="track"></span><div><div class="sc-title">保存背景音乐</div><div class="sc-desc">提取视频原声音乐（如平台提供）</div></div></label>
      </div>
    </div>
    <div class="notice plain">${icon('info')}<div>任务会进入后台队列执行，支持暂停、取消、自动重试与服务重启后恢复；采集完成后可在作品库查看媒体文件、元数据与评论。</div></div>`;
  openModal({
    title: '新建采集', subtitle: '抖音 / 快手作品、评论、账号主页与直播间，支持单条与批量',
    body, wide: false,
    footer: `<div class="left">批量链接按每行一个处理</div><button class="btn" data-action="close-modal">取消</button><button class="btn btn-primary" id="collect-submit">${icon('sparkles')}开始采集</button>`,
    onMount(el, close) {
      const ta = el.querySelector('#collect-urls');
      const detectEl = el.querySelector('#collect-detect');
      const liveBox = el.querySelector('#collect-live-options');
      const workBox = el.querySelector('#collect-work-options');
      const doDetect = debounce(async () => {
        const lines = ta.value.split('\n').map(s => s.trim()).filter(Boolean);
        const seq = ++collectDetectSeq;
        collectDetected = null;
        if (!lines.length) {
          detectEl.innerHTML = '支持作品链接、用户主页链接（批量采集账号作品）、直播间链接；自动识别平台与类型。';
          liveBox.style.display = 'none'; workBox.style.display = 'flex';
          return;
        }
        if (lines.length > 1) {
          detectEl.innerHTML = `<span class="badge blue">共 ${lines.length} 个链接</span> <span style="color:var(--text-3)">将逐个解析并加入任务队列</span>`;
          liveBox.style.display = 'none'; workBox.style.display = 'flex';
          return;
        }
        detectEl.innerHTML = '<span class="spinner" style="width:12px;height:12px;vertical-align:-2px"></span> 正在识别链接类型…';
        try {
          const res = await api('/api/parse', { method: 'POST', body: { url: lines[0] } });
          if (seq !== collectDetectSeq) return;
          collectDetected = res.target;
          const kindName = { work: '作品', user: '账号主页', live: '直播间' }[res.target.kind] || res.target.kind;
          detectEl.innerHTML = `<span class="badge green">${icon('check')} ${esc(PLATFORM_NAME[res.target.platform] || res.target.platform)}</span> <span class="badge blue">${kindName}</span> <span style="font-family:var(--mono);font-size:11.5px;color:var(--text-2)">${esc(res.target.target_id)}</span>`;
          const isLive = res.target.kind === 'live';
          liveBox.style.display = isLive ? 'flex' : 'none';
          workBox.style.display = isLive ? 'none' : 'flex';
        } catch (e) {
          if (seq !== collectDetectSeq) return;
          detectEl.innerHTML = `<span style="color:var(--danger)">${esc(e.message)}</span> <span style="color:var(--text-3)">— 也可以继续提交，由后台解析</span>`;
          liveBox.style.display = 'none'; workBox.style.display = 'flex';
        }
      }, 420);
      ta.addEventListener('input', doDetect);
      if (presetUrl) doDetect();
      el.querySelector('#collect-submit').addEventListener('click', async () => {
        const urls = Array.from(new Set(ta.value.split('\n').map(s => s.trim()).filter(Boolean)));
        if (!urls.length) { toast('请先粘贴至少一个链接', 'warn'); ta.focus(); return; }
        const btn = el.querySelector('#collect-submit');
        const single = urls.length === 1;
        const isLiveDetected = single && collectDetected && collectDetected.kind === 'live';
        btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>正在提交任务…';
        try {
          let res;
          if (isLiveDetected) {
            const quality = el.querySelector('#collect-live-quality').value;
            const dmOn = el.querySelector('#collect-live-danmaku-mode').value === '1';
            const segSeconds = Math.max(2, Math.min(3600, Number(el.querySelector('#collect-live-seg-seconds').value) || 10));
            const segMb = Math.max(0, Math.min(4096, Number(el.querySelector('#collect-live-seg-mb').value) || 0));
            res = await api('/api/live/start', { method: 'POST', body: { url: urls[0], quality, record: true, danmaku: dmOn, danmaku_categories: [], options: { segment_seconds: segSeconds, segment_max_mb: segMb } } });
            close();
            toast('直播录制任务已创建', 'success');
            state.live.detailId = null;
            navigate('live');
            await waitForLiveSession(res.task_id);
          } else {
            const options = {
              download: el.querySelector('#opt-download').checked, include_comments: el.querySelector('#opt-comments').checked,
              include_replies: el.querySelector('#opt-comments').checked,
              download_cover: el.querySelector('#opt-cover').checked, download_comment_media: el.querySelector('#opt-cover').checked,
              download_music: el.querySelector('#opt-music').checked,
              quality: el.querySelector('#opt-quality').value,
              max_works: Math.max(1, Math.min(500, Number(el.querySelector('#opt-maxworks').value) || 10)),
              max_comments: Math.max(1, Math.min(50000, Number(el.querySelector('#opt-maxcomments').value) || 200)),
              max_replies_per_comment: Math.max(0, Math.min(5000, Number(el.querySelector('#opt-maxreplies').value) || 50)),
              comment_pages: Math.max(1, Math.min(2000, Number(el.querySelector('#opt-commentpages')?.value) || 20)),
              work_concurrency: Math.max(1, Math.min(6, Number(el.querySelector('#opt-workconcurrency')?.value) || 2)),
              reply_concurrency: Math.max(1, Math.min(6, Number(el.querySelector('#opt-replyconcurrency')?.value) || 2)),
              record: true, danmaku: true, danmaku_categories: [],
            };
            res = await api('/api/collect', { method: 'POST', body: { urls, options } });
            close();
            if (single) toast('采集任务已创建，正在后台执行', 'success');
            else {
              const failed = res.failed || 0;
              toast(`批量提交完成：成功 ${res.created || 0} 个${failed ? `，失败 ${failed} 个（请检查链接）` : ''}`, failed ? 'warn' : 'success', 4500);
            }
            refreshGlobalBadges();
            navigate('tasks');
          }
        } catch (e) {
          toast(e.message, 'error');
          btn.disabled = false; btn.innerHTML = `${icon('sparkles')}开始采集`;
        }
      });
    },
  });
}

// ------------------------------------------------------------------ 移动端更多面板
function openMoreSheet() {
  if (state.moreOpen) return;
  state.moreOpen = true;
  const el = document.createElement('div');
  el.className = 'more-sheet';
  el.innerHTML = `<div class="more-sheet-panel">
    <div class="sheet-grabber"></div>
    <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:12px"><strong style="font-size:15px">全部功能</strong><button class="icon-btn ghost sm" data-action="close-more">${icon('x')}</button></div>
    <div class="more-grid">
      ${MOBILE_MORE.map(r => `<button class="more-item ${state.route === r ? 'active' : ''}" data-action="more-route" data-route="${r}">${icon({ tasks: 'tasks', subscriptions: 'bell', rules: 'layers', identity: 'shield', storage: 'cloud', settings: 'settings' }[r])}<span>${ROUTES[r][0]}</span></button>`).join('')}
    </div>
  </div>`;
  el.addEventListener('click', e => { if (e.target === el) closeMoreSheet(); });
  $('#modal-root').appendChild(el);
  state.moreEl = el;
}
function closeMoreSheet() {
  state.moreOpen = false;
  if (state.moreEl) { state.moreEl.remove(); state.moreEl = null; }
}

// ------------------------------------------------------------------ 事件处理
async function handleTaskAction(id, act, btn) {
  if (btn) { btn.disabled = true; }
  try {
    await api(`/api/tasks/${id}/action`, { method: 'POST', body: { action: act } });
    const label = { pause: '已暂停', resume: '已继续执行', cancel: '已取消任务', retry: '已重新排队' }[act] || '操作成功';
    toast(label, 'success');
    refreshGlobalBadges();
    if (state.route === 'tasks') await loadTasks(true, true);
    if (state.currentTask && state.currentTask.task.id === Number(id)) await refreshTaskDrawer(true);
  } catch (e) { toast(e.message, 'error'); if (btn) btn.disabled = false; }
}
async function handleDownloadAction(id, act, btn) {
  if (btn) btn.disabled = true;
  try {
    await api(`/api/downloads/${id}/action`, { method: 'POST', body: { action: act } });
    toast(act === 'pause' ? '已暂停下载' : act === 'cancel' ? '已取消下载' : '已恢复下载', 'success');
    if (state.currentTask) await refreshTaskDrawer(true);
    if (state.currentWork) await refreshWorkDrawer(true);
    if (state.route === 'tasks') loadTasks(true, true);
  } catch (e) { toast(e.message, 'error'); if (btn) btn.disabled = false; }
}

document.addEventListener('click', async e => {
  // 关闭弹层（背景点击统一由各自监听处理，这里只处理关闭按钮）
  const target = e.target.closest('[data-action]');
  if (!target) return;
  const action = target.dataset.action;
  // 避免卡片内按钮触发卡片自身 action
  if (action === 'close-modal') { closeModal(); return; }
  if (action === 'close-drawer') {
    const overlay = target.closest('.drawer-overlay');
    const top = layerStack[layerStack.length - 1];
    if (overlay) removeLayer(overlay); else if (top) removeLayer(top.el);
    return;
  }
  if (action === 'theme-toggle') { toggleTheme(); return; }
  if (action === 'collect-open') { openCollectModal(); return; }
  if (action === 'quick-collect') { const qi = $('#quick-url'); openCollectModal(((qi && qi.value) || '').trim()); return; }
  if (action === 'open-more') { if (state.moreOpen) closeMoreSheet(); else openMoreSheet(); return; }
  if (action === 'close-more') { closeMoreSheet(); return; }
  if (action === 'more-route') { closeMoreSheet(); navigate(target.dataset.route); return; }
  if (action === 'route-live') { navigate('live'); return; }
  if (action === 'route-works') { navigate('works'); return; }
  if (action === 'route-tasks') { navigate('tasks'); return; }
  if (action === 'route-storage') { navigate('storage'); return; }
  if (action === 'route-identity') { navigate('identity'); return; }
  if (action === 'refresh-page') { await loadRoute(state.route, { reset: true }); return; }
  if (action === 'open-work') {
    if (target.closest('[data-stop]')) return;
    openWorkDetail(target.dataset.platform, target.dataset.workId); return;
  }
  if (action === 'works-platform') { state.works.platform = target.dataset.value; state.works.offset = 0; await loadWorks(true); return; }
  if (action === 'works-more') {
    if (state.works.loading) return;
    state.works.offset = state.works.items.length; await loadWorks(false, true); return;
  }
  if (action === 'works-refresh') { await loadWorks(true); return; }
  if (action === 'works-clear') { state.works.search = ''; state.works.platform = ''; state.works.work_type = ''; await loadWorks(true); return; }
  if (action === 'work-tab') {
    if (state.workTab === target.dataset.tab) return;
    const body = document.querySelector('#work-drawer .drawer-body');
    state.workDrawerScroll = body ? body.scrollTop : 0;
    state.workTab = target.dataset.tab; renderWorkDrawer(false);
    const nb = document.querySelector('#work-drawer .drawer-body');
    const tabs = nb && nb.querySelector('.drawer-tabs');
    if (nb && tabs) nb.scrollTop = Math.max(0, tabs.getBoundingClientRect().top - nb.getBoundingClientRect().top);
    else if (nb) nb.scrollTop = 0;
    return;
  }
  if (action === 'reply-toggle') {
    const c = state.currentWork; if (!c) return;
    const rootId = target.dataset.root;
    const root = c.comments.items.find(x => x.comment_id === rootId); if (!root) return;
    const body = document.querySelector('#work-drawer .drawer-body'); state.workDrawerScroll = body ? body.scrollTop : 0;
    if (root._expanded) { root._expanded = false; renderWorkDrawer(false); return; }
    target.innerHTML = '<span class="spinner" style="width:12px;height:12px"></span> 加载回复中…';
    try {
      const res = await api(`/api/works/${encodeURIComponent(target.dataset.platform)}/${encodeURIComponent(target.dataset.workId)}/comments?root_id=${encodeURIComponent(rootId)}&limit=1000`);
      root.replies = res.replies || []; root._expanded = true; root._repliesTotal = res.total ?? root.replies.length;
      renderWorkDrawer(false);
      const nb = document.querySelector('#work-drawer .drawer-body'); if (nb) nb.scrollTop = body ? body.scrollTop : 0;
    } catch (err) { toast(err.message, 'error'); }
    return;
  }
  if (action === 'comments-more') {
    const c = state.currentWork; if (!c) return;
    const body = document.querySelector('#work-drawer .drawer-body'); const oldScroll = body ? body.scrollTop : 0;
    const tree = c.comments;
    target.disabled = true; target.textContent = '加载中…';
    try {
      const res = await api(`/api/works/${encodeURIComponent(target.dataset.platform)}/${encodeURIComponent(target.dataset.workId)}/comments?root_limit=20&root_offset=${tree.items.length}&reply_limit=5`);
      const ids = new Set(tree.items.map(x => x.comment_id));
      res.items.forEach(x => { if (!ids.has(x.comment_id)) tree.items.push(x); });
      tree.has_more = res.has_more; tree.root_total = res.root_total; tree.total = res.total;
      renderWorkDrawer(false);
      const nb = document.querySelector('#work-drawer .drawer-body'); if (nb) nb.scrollTop = oldScroll;
    } catch (err) { toast(err.message, 'error'); target.disabled = false; target.textContent = '加载更多一级评论'; }
    return;
  }
  if (action === 'work-recollect') {
    const platform = target.dataset.platform, workId = target.dataset.workId;
    target.disabled = true; target.innerHTML = '<span class="spinner"></span>提交中…';
    try {
      await api(`/api/works/${encodeURIComponent(platform)}/${encodeURIComponent(workId)}/collect-comments`, { method: 'POST', body: { options: { max_comments: 200, max_replies_per_comment: 50 } } });
      toast('补充评论任务已创建，完成后自动刷新', 'success');
      refreshGlobalBadges();
      setTimeout(() => { if (state.currentWork) refreshWorkDrawer(false); }, 3500);
      target.disabled = false; target.innerHTML = `${icon('refresh')}补充采集`;
    } catch (err) { toast(err.message, 'error'); target.disabled = false; target.innerHTML = `${icon('refresh')}补充采集`; }
    return;
  }
  if (action === 'work-delete') {
    const ok = await confirmDialog({ title: '删除作品记录', message: '将删除该作品的数据库记录、评论与媒体索引（本地文件不会被物理删除）。确定继续吗？', confirmText: '删除', danger: true });
    if (!ok) return;
    try {
      await api(`/api/works/${encodeURIComponent(target.dataset.platform)}/${encodeURIComponent(target.dataset.workId)}`, { method: 'DELETE' });
      toast('作品记录已删除', 'success');
      const top = layerStack[layerStack.length - 1]; if (top && top.el.querySelector('#work-drawer')) removeLayer(top.el);
      state.currentWork = null;
      if (state.route === 'works') await loadWorks(true, true);
      if (state.route === 'overview') await loadOverview(true);
    } catch (err) { toast(err.message, 'error'); }
    return;
  }
  if (action === 'download-action') { await handleDownloadAction(Number(target.dataset.id), target.dataset.act, target); return; }
  if (action === 'open-task') {
    if (target.closest('[data-stop]') && !target.classList.contains('open-task')) {
      // 卡片内的操作按钮已由下方 task-action 处理，此处阻止冒泡逻辑由判断保障
    }
    openTaskDetail(Number(target.dataset.id)); return;
  }
  if (action === 'task-action') { e.stopPropagation(); await handleTaskAction(Number(target.dataset.id), target.dataset.act, target); return; }
  if (action === 'task-filter') { state.tasks.filter = target.dataset.value; await loadTasks(true); return; }
  if (action === 'tasks-refresh') { await loadTasks(true); return; }
  if (action === 'live-refresh') {
    state.live.discoverLoading = true;
    state.live.discover = null;
    if (state.route === 'live' && !state.live.detailId) $('#page-root').innerHTML = '<div class="page-enter">' + liveHtml() + '</div>';
    try {
      state.live.discover = await api('/api/live/discover?limit=8&refresh=true', { timeout: 45000 });
      state.live.discoverLoading = false;
    } catch (err) { state.live.discoverLoading = false; toast(err.message, 'error'); }
    if (state.route === 'live' && !state.live.detailId) $('#page-root').innerHTML = '<div class="page-enter">' + liveHtml() + '</div>';
    return;
  }
  if (action === 'live-platform') { state.live.platformFilter = target.dataset.value; $('#page-root').innerHTML = '<div class="page-enter">' + liveHtml() + '</div>'; return; }
  if (action === 'live-filter-sessions') {
    state.live.sessionFilter = target.dataset.value;
    if (state.route === 'live' && !state.live.detailId) $('#page-root').innerHTML = '<div class="page-enter">' + liveHtml() + '</div>';
    return;
  }
  if (action === 'live-sessions-refresh') {
    try { const res = await api('/api/live/sessions'); state.live.sessions = res.items; const holder = $('#sessions-holder'); if (holder) holder.innerHTML = sessionsHtml(); } catch (err) { toast(err.message, 'error'); }
    return;
  }
  if (action === 'live-start-room') {
    const room = state.live.discover?.items?.[Number(target.dataset.idx)];
    if (!room) return;
    openLiveStartDialog({ url: '', platform: room.platform, roomKey: room.room_key, title: room.title, anchor: room.anchor_name, streams: room.streams || [], danmakuAvailable: room.danmaku_available, danmakuNote: room.danmaku_note });
    return;
  }
  if (action === 'live-start-url') {
    const input = $('#live-url-input'); const url = (input?.value || '').trim();
    if (!url) { toast('请先粘贴直播间链接', 'warn'); input?.focus(); return; }
    target.disabled = true; target.innerHTML = '<span class="spinner"></span>解析中…';
    try {
      const res = await api('/api/parse', { method: 'POST', body: { url } });
      if (res.target.kind !== 'live') { toast('该链接不是直播间链接，请使用「新建采集」', 'warn'); target.disabled = false; target.innerHTML = `${icon('play')}解析并录制`; return; }
      let detail = null;
      try { detail = await api('/api/live/sessions', { timeout: 8000 }); } catch (e) { /* ignore */ }
      target.disabled = false; target.innerHTML = `${icon('play')}解析并录制`;
      openLiveStartDialog({ url: res.target.url || url, platform: res.target.platform, roomKey: res.target.target_id, title: '直播间 ' + res.target.target_id, streams: [] });
    } catch (err) { toast(err.message, 'error'); target.disabled = false; target.innerHTML = `${icon('play')}解析并录制`; }
    return;
  }
  if (action === 'open-live-session') {
    e.stopPropagation();
    const id = Number(target.dataset.id);
    const top = layerStack[layerStack.length - 1];
    if (top && top.el.querySelector('#task-drawer')) removeLayer(top.el);
    state.live.detailId = id;
    state.live.selectedSegment = null;
    state.live.danmaku = { items: [], lastId: 0, cats: {}, filter: '', search: '', auto: true, loaded: false };
    navigate('live');
    return;
  }
  if (action === 'live-back') {
    state.live.detailId = null; state.live.detail = null; state.live.selectedSegment = null;
    clearInterval(state.timers.liveDetailPoll);
    await loadLive(true);
    return;
  }
  if (action === 'live-preview') {
    const id = Number(target.dataset.seg);
    state.live.selectedSegment = id;
    const holder = $('#live-segments-holder');
    const head = $('.live-player-stage');
    const seg = (state.live.segments || []).find(g => g.id === id);
    if (head && seg) {
      head.innerHTML = `<video controls autoplay playsinline src="/api/live/segments/${seg.id}/preview" onerror="this.style.display='none';this.nextElementSibling.style.display='flex'"></video><div class="no-video" style="display:none">${icon('video')}<div>该片段暂不支持浏览器预览，可点击下方「下载」用本地播放器打开。</div></div>`;
      const meta = document.querySelector('.live-player-meta span');
      if (meta) meta.textContent = `正在预览：${(seg.path || '').split('/').pop()} · ${fmtBytes(seg.size_bytes)}`;
    }
    if (holder) holder.innerHTML = segmentsHtml();
    return;
  }
  if (action === 'live-stop') {
    const id = Number(target.dataset.id);
    const ok = await confirmDialog({ title: '停止直播录制', message: '停止后将结束当前录制与弹幕采集，已生成的分段与弹幕会保留。确定停止吗？', confirmText: '停止录制', danger: true });
    if (!ok) return;
    try {
      await api(`/api/live/sessions/${id}/stop`, { method: 'POST', body: {} });
      toast('已停止录制，片段与弹幕已保留', 'success');
      refreshLiveDetail(true);
      refreshGlobalBadges();
    } catch (err) { toast(err.message, 'error'); }
    return;
  }
  if (action === 'danmaku-cat') {
    state.live.danmaku.filter = target.dataset.cat;
    state.live.danmaku.loaded = true;
    await pollDanmaku(true);
    return;
  }
  if (action === 'sub-create') { openSubscriptionModal(); return; }
  if (action === 'subs-refresh') { await loadSubscriptions(); return; }
  if (action === 'sub-edit') {
    const s = (state.subscriptions || []).find(x => x.id === Number(target.dataset.id));
    if (s) openSubscriptionModal(s);
    return;
  }
  if (action === 'sub-check') {
    const id = Number(target.dataset.id);
    target.disabled = true; target.innerHTML = '<span class="spinner"></span>提交中…';
    try {
      await api(`/api/subscriptions/${id}/check`, { method: 'POST', body: {} });
      toast('检查任务已创建，首次检查会建立基线', 'success');
      refreshGlobalBadges();
      if (state.route === 'tasks') loadTasks(true, true);
    } catch (err) { toast(err.message, 'error'); }
    target.disabled = false; target.innerHTML = `${icon('refresh')}立即检查`;
    return;
  }
  if (action === 'sub-delete') {
    const ok = await confirmDialog({ title: '删除订阅', message: '将停止监测该账号，已采集的作品与文件不会被删除。', confirmText: '删除订阅', danger: true });
    if (!ok) return;
    try { await api(`/api/subscriptions/${target.dataset.id}`, { method: 'DELETE' }); toast('订阅已删除', 'success'); await loadSubscriptions(); } catch (err) { toast(err.message, 'error'); }
    return;
  }
  if (action === 'rule-open') { await openRuleEditor(target.dataset.platform); return; }
  if (action === 'rule-back') { state.rules.selected = null; state.rules.dirty = false; await loadRules(); return; }
  if (action === 'rules-refresh') { await loadRules(); return; }
  if (action === 'rule-format') {
    const ta = $('#rule-editor'); if (!ta) return;
    try { const obj = JSON.parse(ta.value); ta.value = JSON.stringify(obj, null, 2); state.rules.editorText = ta.value; toast('JSON 已格式化', 'success'); }
    catch (err) { toast('JSON 语法错误：' + err.message, 'error'); }
    return;
  }
  if (action === 'rule-save') {
    const ta = $('#rule-editor'); if (!ta) return;
    let obj;
    try { obj = JSON.parse(ta.value); } catch (err) { toast('JSON 语法错误：' + err.message, 'error'); return; }
    if (!obj || typeof obj !== 'object' || Array.isArray(obj)) { toast('规则必须是 JSON 对象', 'error'); return; }
    target.disabled = true; target.innerHTML = '<span class="spinner"></span>应用中…';
    try {
      const platform = state.rules.selected.platform;
      const res = await api(`/api/rules/${encodeURIComponent(platform)}?replace=true`, { method: 'PUT', body: obj });
      const result = res.result || {};
      state.rules.selected = res.rule;
      state.rules.editorText = JSON.stringify(res.rule, null, 2);
      renderRuleEditor();
      toast(result.changed ? `规则已热应用：v${result.version}（无需重启）` : '规则内容没有变化', result.changed ? 'success' : 'info');
      const listRes = await api('/api/rules').catch(() => null);
      if (listRes) { state.rules.items = listRes.items; state.rules.limits = listRes.limits; }
    } catch (err) { toast(err.message, 'error'); target.disabled = false; target.innerHTML = `${icon('check')}保存并热应用`; }
    return;
  }
  if (action === 'rule-reset') {
    const ok = await confirmDialog({ title: '恢复内置默认规则', message: '当前对规则的全部自定义修改将被内置默认规则覆盖（立即热生效）。确定恢复吗？', confirmText: '恢复默认', danger: true });
    if (!ok) return;
    try {
      const platform = state.rules.selected.platform;
      const res = await api(`/api/rules/${encodeURIComponent(platform)}/reload`, { method: 'POST', body: {} });
      state.rules.selected = res.rule;
      state.rules.editorText = JSON.stringify(res.rule, null, 2);
      renderRuleEditor();
      toast('已恢复内置默认规则并热生效', 'success');
    } catch (err) { toast(err.message, 'error'); }
    return;
  }
  if (action === 'rule-sync') {
    const input = $('#rule-sync-url'); const url = (input?.value || '').trim();
    if (!url) { toast('请输入远端规则地址', 'warn'); return; }
    target.disabled = true; target.innerHTML = '<span class="spinner"></span>同步中…';
    try {
      const res = await api('/api/rules/sync', { method: 'POST', body: { url } });
      const r = res.result || {};
      toast(`远端规则同步完成：应用 ${(r.applied || []).length ?? 0} 个平台${r.version ? ' v' + r.version : ''}`, 'success');
      await loadRules();
    } catch (err) { toast(err.message, 'error'); target.disabled = false; target.innerHTML = `${icon('cloud')}立即同步`; }
    return;
  }
  if (action === 'identity-refresh') {
    const platform = target.dataset.platform;
    target.disabled = true; target.innerHTML = '<span class="spinner"></span>刷新中…';
    try {
      await api(`/api/identities/${platform}/refresh`, { method: 'POST', body: {} });
      toast(platform === 'douyin' ? '抖音游客身份已刷新并绑定会话' : '快手游客 did 已重置', 'success');
      await loadIdentities();
    } catch (err) { toast(err.message, 'error', 5200); target.disabled = false; target.innerHTML = `${icon('refresh')}刷新游客身份`; }
    return;
  }
  if (action === 'identity-login') { openCookieModal(target.dataset.platform, 'login'); return; }
  if (action === 'identity-guest') { openCookieModal(target.dataset.platform, 'guest'); return; }
  if (action === 'identity-refresh-page') { await loadIdentities(); return; }
  if (action === 'identity-delete') {
    const platform = target.dataset.platform, kind = target.dataset.kind;
    const ok = await confirmDialog({ title: kind === 'guest' ? '清除游客身份' : '移除登录 Cookie', message: kind === 'guest' ? '清除后下一次请求会重新引导/生成游客身份。确定清除吗？' : '移除后仅使用游客身份；不会影响已采集的数据。', confirmText: '清除', danger: true });
    if (!ok) return;
    try { await api(`/api/identities/${encodeURIComponent(platform)}/${encodeURIComponent(kind)}`, { method: 'DELETE' }); toast('已清除身份记录', 'success'); await loadIdentities(); } catch (err) { toast(err.message, 'error'); }
    return;
  }
  if (action === 'storage-sync') {
    target.disabled = true; target.innerHTML = '<span class="spinner"></span>提交中…';
    try {
      const res = await api('/api/storage/sync', { method: 'POST', body: { only_missing: true } });
      toast('同步任务已创建，正在后台上传', 'success');
      refreshGlobalBadges();
      if (state.route === 'tasks') loadTasks(true, true);
      setTimeout(() => { if (state.route === 'storage') loadStorage(true); }, 2500);
      target.disabled = false; target.innerHTML = `${icon('upload')}同步全部到 Bucket`;
    } catch (err) { toast(err.message, 'error'); target.disabled = false; target.innerHTML = `${icon('upload')}同步全部到 Bucket`; }
    return;
  }
  if (action === 'storage-refresh') { await loadStorage(); return; }
  if (action === 'storage-remote-load') {
    const prefix = ($('#storage-prefix')?.value || '').trim();
    state.storage.remotePrefix = prefix; state.storage.remoteLoading = true; state.storage.remoteError = '';
    if (state.route === 'storage') $('#page-root').innerHTML = '<div class="page-enter">' + storageHtml() + '</div>';
    try {
      const res = await api(`/api/storage/remote?prefix=${encodeURIComponent(prefix)}`, { timeout: 30000 });
      state.storage.remote = res.items || [];
    } catch (err) { state.storage.remoteError = err.message; state.storage.remote = null; }
    state.storage.remoteLoading = false;
    if (state.route === 'storage') $('#page-root').innerHTML = '<div class="page-enter">' + storageHtml() + '</div>';
    return;
  }
  if (action === 'settings-refresh') { await loadSettings(); return; }
  if (action === 'logout') { await doLogout(); return; }
  if (action === 'change-password') { openChangePasswordModal(); return; }
  if (action === 'theme-set') { setTheme(target.dataset.themeOption); return; }
  if (action === 'copy-text') {
    e.stopPropagation();
    const text = target.dataset.text || '';
    try { await navigator.clipboard.writeText(text); toast('已复制到剪贴板', 'success', 1800); }
    catch (err) { toast('复制失败，请手动复制链接', 'warn'); }
    return;
  }
  if (action === 'lightbox') {
    const src = target.dataset.src;
    if (!src) return;
    const overlay = document.createElement('div');
    overlay.className = 'overlay';
    overlay.style.background = 'rgba(0,0,0,.82)';
    overlay.innerHTML = `<div style="max-width:92vw;max-height:90vh;display:flex;flex-direction:column;align-items:center;gap:12px"><img src="${esc(src)}" alt="预览" style="max-width:92vw;max-height:82vh;object-fit:contain;border-radius:10px" referrerpolicy="no-referrer"><button class="btn btn-sm" data-action="close-layer" style="background:rgba(255,255,255,.15);color:#fff;border-color:rgba(255,255,255,.25)">关闭预览</button></div>`;
    overlay.addEventListener('click', ev => { if (ev.target === overlay) removeLayer(overlay); });
    pushLayer(overlay, { close: () => removeLayer(overlay) });
    return;
  }
  if (action === 'close-layer') { const top = layerStack[layerStack.length - 1]; if (top) removeLayer(top.el); return; }
});

document.addEventListener('change', async e => {
  const t = e.target;
  if (t && t.id === 'works-type') { state.works.work_type = t.value; loadWorks(true, true); return; }
  if (t && t.id === 'works-order') { state.works.order = t.value; loadWorks(true, true); return; }
  if (!t.dataset || !t.dataset.action) return;
  const action = t.dataset.action;
  if (action === 'sub-toggle') {
    const id = Number(t.dataset.id);
    try { await api(`/api/subscriptions/${id}`, { method: 'PATCH', body: { enabled: t.checked } }); toast(t.checked ? '订阅已启用' : '订阅已暂停', 'success'); await loadSubscriptions(true); }
    catch (err) { toast(err.message, 'error'); t.checked = !t.checked; }
  } else if (action === 'dm-auto-toggle') {
    state.live.danmaku.auto = t.checked;
    if (t.checked) scrollDanmakuBottom();
  }
});

document.addEventListener('input', e => {
  const t = e.target;
  if (!t || !t.id) return;
  if (t.id === 'works-search') {
    state.works.search = t.value.trim();
    clearTimeout(state.timers.worksSearch);
    state.timers.worksSearch = setTimeout(() => { if (state.route === 'works') loadWorks(true, true); }, 350);
  } else if (t.id === 'danmaku-search') {
    state.live.danmaku.search = t.value.trim();
    clearTimeout(state.timers.dmSearch);
    state.timers.dmSearch = setTimeout(() => { if (state.route === 'live' && state.live.detailId) pollDanmaku(true); }, 350);
  } else if (t.id === 'storage-prefix') {
    state.storage.remotePrefix = t.value;
  }
});

// 键盘：卡片回车打开、Esc 关闭更多面板
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && state.moreOpen) { closeMoreSheet(); return; }
  if (e.key === 'Enter' && e.target && e.target.id === 'quick-url') {
    e.preventDefault();
    const qb = document.querySelector('[data-action="quick-collect"]');
    if (qb) qb.click();
    return;
  }
  if (e.key === 'Enter' && e.target && e.target.matches && e.target.matches('[data-action="open-work"], [data-action="open-task"], [data-action="rule-open"]') && e.target.tagName !== 'TEXTAREA') {
    e.target.click();
  }
});

// ------------------------------------------------------------------ 访问认证（密码门）
function clearLayers() {
  while (layerStack.length) {
    const l = layerStack.pop();
    try { l.el.remove(); } catch (e) { /* ignore */ }
  }
  document.body.style.overflow = '';
}
function renderLogin(message = '') {
  if (sse) { try { sse.close(); } catch (e) { /* ignore */ } sse = null; }
  state.connected = false;
  clearPageTimers(); clearPageRefresh(); clearLayers();
  const a = state.auth || {};
  const app = $('#app');
  app.innerHTML = `<div class="login-screen">
    <div class="login-orb o1"></div><div class="login-orb o2"></div>
    <button class="icon-btn login-theme" id="login-theme" data-action="theme-toggle" aria-label="切换主题"></button>
    <div class="login-card">
      <div class="login-brand">
        <div class="brand-mark"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M3 14c2.4-5 4.8-5 7.2 0s4.8 5 8.6-1.6"/><circle cx="17.8" cy="17.6" r="1.8" fill="currentColor" stroke="none"/></svg></div>
        <div><div class="brand-name">流藏</div><div class="brand-sub">StreamVault</div></div>
      </div>
      <h1>欢迎回来</h1>
      <p class="login-sub">工作台已启用访问密码保护，请输入密码继续</p>
      ${a.password_is_default ? `<div class="login-hint">${icon('info')}<span>首次使用默认密码 <code>streamvault</code>，登录后请尽快在「设置 → 访问安全」中修改。</span></div>` : ''}
      <form id="login-form" autocomplete="off" novalidate>
        <div class="login-field">
          <label for="login-password">访问密码</label>
          <div class="login-input-wrap">
            <span class="login-input-icon">${icon('lock')}</span>
            <input class="input" id="login-password" type="password" placeholder="请输入访问密码" maxlength="128" autocomplete="current-password" autofocus>
          </div>
        </div>
        <div class="login-error" id="login-error" style="${message ? '' : 'display:none'}">${icon('alertTriangle')}<span>${esc(message)}</span></div>
        <button class="btn btn-primary btn-block login-submit" id="login-submit" type="submit">${icon('lock')}进入工作台</button>
      </form>
      <div class="login-foot">${icon('shield')}<span>PBKDF2 加盐哈希 · HttpOnly 会话 Cookie · 游客态优先</span></div>
    </div>
  </div>`;
  updateThemeButtons();
  const form = $('#login-form');
  const errEl = $('#login-error');
  form.addEventListener('submit', async ev => {
    ev.preventDefault();
    const input = $('#login-password');
    const btn = $('#login-submit');
    const pwd = input.value;
    if (!pwd) { errEl.style.display = 'flex'; errEl.querySelector('span').textContent = '请输入访问密码'; input.focus(); return; }
    btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>正在验证…';
    errEl.style.display = 'none';
    try {
      const data = await api('/api/auth/login', { method: 'POST', body: { password: pwd } });
      state.auth = { ...(data.status || {}), authenticated: true };
      toast('验证成功，欢迎回来', 'success', 1800);
      startAuthorizedApp();
    } catch (e) {
      errEl.style.display = 'flex'; errEl.querySelector('span').textContent = e.message || '登录失败';
      btn.disabled = false; btn.innerHTML = `${icon('lock')}进入工作台`;
      input.select();
    }
  });
}
async function doLogout() {
  const ok = await confirmDialog({ title: '退出登录', message: '退出后需要重新输入访问密码才能进入工作台，后台采集与录制任务会继续运行。', confirmText: '退出登录' });
  if (!ok) return;
  try { await api('/api/auth/logout', { method: 'POST', body: {} }); } catch (e) { /* ignore */ }
  state.auth = { ...(state.auth || {}), authenticated: false };
  renderLogin();
  toast('已退出登录，后台任务继续运行', 'info');
}
function openChangePasswordModal() {
  const body = `
    <div class="notice plain">${icon('shield')}<div>修改后其他设备上的旧会话会立即失效，当前浏览器会自动续签新的登录会话。</div></div>
    <div class="field"><label>当前访问密码</label><input class="input" id="pwd-current" type="password" autocomplete="current-password" placeholder="请输入当前密码"></div>
    <div class="field"><label>新访问密码</label><input class="input" id="pwd-new" type="password" autocomplete="new-password" placeholder="至少 6 位，建议使用强密码"></div>
    <div class="field"><label>确认新密码</label><input class="input" id="pwd-confirm" type="password" autocomplete="new-password" placeholder="请再次输入新密码"></div>
    <div class="login-error" id="pwd-error" style="display:none"></div>`;
  openModal({
    title: '修改访问密码', subtitle: '保护本地采集工作台与已保存的 Cookie / 数据',
    body,
    footer: `<button class="btn" data-action="close-modal">取消</button><button class="btn btn-primary" id="pwd-save">${icon('check')}确认修改</button>`,
    onMount(el, close) {
      const save = async () => {
        const cur = el.querySelector('#pwd-current').value;
        const nw = el.querySelector('#pwd-new').value;
        const cf = el.querySelector('#pwd-confirm').value;
        const errEl = el.querySelector('#pwd-error');
        const fail = (msg) => { errEl.style.display = 'block'; errEl.textContent = msg; };
        if (!cur) return fail('请输入当前访问密码');
        if (nw.length < 6) return fail('新密码至少需要 6 位');
        if (nw !== cf) return fail('两次输入的新密码不一致');
        if (nw === cur) return fail('新密码不能与当前密码相同');
        const btn = el.querySelector('#pwd-save');
        btn.disabled = true; btn.innerHTML = '<span class="spinner"></span>保存中…'; errEl.style.display = 'none';
        try {
          const data = await api('/api/auth/password', { method: 'POST', body: { current_password: cur, new_password: nw } });
          state.auth = { ...(state.auth || {}), ...(data.status || {}), authenticated: true, password_is_default: false };
          toast('访问密码已修改，旧会话已失效', 'success');
          close();
          if (state.route === 'settings') await loadSettings(true);
        } catch (e) {
          fail(e.message || '修改失败');
          btn.disabled = false; btn.innerHTML = `${icon('check')}确认修改`;
        }
      };
      el.querySelector('#pwd-save').addEventListener('click', save);
      el.querySelector('#pwd-confirm').addEventListener('keydown', ev => { if (ev.key === 'Enter') save(); });
    },
  });
}

function startAuthorizedApp() {
  renderShell();
  applyTheme();
  connectSSE();
  refreshGlobalBadges();
  if (!state.appStarted) {
    state.appStarted = true;
    setInterval(refreshGlobalBadges, 15000);
    // 页面可见性恢复时静默刷新当前页面，避免后台挂起期间数据陈旧
    let hiddenAt = 0;
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) { hiddenAt = Date.now(); }
      else if (hiddenAt && Date.now() - hiddenAt > 12000) {
        hiddenAt = 0;
        if (!layerStack.length && !isTypingInPage()) loadRoute(state.route, { silent: true });
      }
    });
    window.addEventListener('hashchange', onRouteChange);
  }
  if (!location.hash) {
    history.replaceState(null, '', '#/overview');
    state.route = 'overview';
  }
  onRouteChange();
}

async function boot() {
  applyTheme();
  try {
    const status = await api('/api/auth/status');
    state.auth = status || {};
    if (status && status.enabled && !status.authenticated) {
      renderLogin();
      return;
    }
    startAuthorizedApp();
  } catch (e) {
    renderLogin(e && e.message ? e.message : '无法连接服务，请确认后端已启动');
  }
}
boot();
