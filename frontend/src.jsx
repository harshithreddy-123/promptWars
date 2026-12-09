import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { AnimatePresence, MotionConfig, motion, useMotionValue, useReducedMotion, useSpring, useTransform } from 'framer-motion';
import { LngLatBounds, Map as MapLibreMap, Marker, NavigationControl } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import {
  Activity, ArrowLeft, ArrowRight, Bell, Boxes, ChartNoAxesCombined, CheckCircle2,
  ChevronRight, CircleUserRound, Clock3, FileSearch, Fingerprint, ImagePlus, LayoutDashboard,
  LogOut, MapPin, PackageCheck, Plus, RotateCcw, Search, ShieldCheck, Sparkles,
  UploadCloud, UserRoundCheck,
} from 'lucide-react';
import './style.css';
import './design-system.css';

const API = import.meta.env.VITE_API_URL || 'http://localhost:8080';
const MAPTILER_API_KEY = import.meta.env.VITE_MAPTILER_API_KEY || '';
const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID || '';
const transition = { duration: 0.34, ease: [0.22, 1, 0.36, 1] };

async function request(path, options = {}) {
  const makeRequest = (token) => {
    const headers = new Headers(options.headers || {});
    if (token) headers.set('Authorization', `Bearer ${token}`);
    if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }
    return fetch(API + path, { ...options, headers });
  };
  let response = await makeRequest(sessionStorage.getItem('casefile-token'));
  if (response.status === 401 && path !== '/api/auth/refresh' && sessionStorage.getItem('casefile-refresh')) {
    const refreshed = await fetch(API + '/api/auth/refresh', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: sessionStorage.getItem('casefile-refresh') }),
    });
    if (refreshed.ok) {
      const session = await refreshed.json();
      sessionStorage.setItem('casefile-token', session.access_token);
      if (session.refresh_token) sessionStorage.setItem('casefile-refresh', session.refresh_token);
      sessionStorage.setItem('casefile-user', JSON.stringify(session.user));
      response = await makeRequest(session.access_token);
    }
  }
  let data;
  try { data = await response.json(); } catch { data = {}; }
  if (!response.ok) {
    const error = data.detail ?? data.error_description ?? data.error;
    const message = typeof error === 'string'
      ? error
      : Array.isArray(error)
        ? error.map((entry) => {
          if (typeof entry === 'string') return entry;
          if (!entry || typeof entry !== 'object') return '';
          const field = Array.isArray(entry.loc) ? entry.loc[entry.loc.length - 1] : '';
          const detail = entry.msg || entry.message || entry.error_description;
          return typeof detail === 'string' ? `${field ? `${field}: ` : ''}${detail}` : '';
        }).filter(Boolean).join('; ')
        : error?.message || error?.error_description || '';
    throw new Error(message || `Request failed (${response.status})`);
  }
  return data;
}

function App() {
  const [user, setUser] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem('casefile-user') || 'null'); } catch { return null; }
  });
  const [introVisible, setIntroVisible] = useState(() => !sessionStorage.getItem('casefile-intro-seen'));
  const [page, setPage] = useState(user ? 'dashboard' : 'landing');
  const [items, setItems] = useState([]);
  const [myItems, setMyItems] = useState([]);
  const [matches, setMatches] = useState([]);
  const [dashboard, setDashboard] = useState({});
  const [adminData, setAdminData] = useState(null);
  const [analytics, setAnalytics] = useState(null);
  const [notifications, setNotifications] = useState([]);
  const [dataLoading, setDataLoading] = useState(true);
  const [agents, setAgents] = useState([]);
  const [weights, setWeights] = useState({});
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [search, setSearch] = useState('');
  const [authMode, setAuthMode] = useState('login');
  const [credentials, setCredentials] = useState({ email: '', password: '' });
  const [imageFile, setImageFile] = useState(null);
  const [imagePreview, setImagePreview] = useState('');
  const [dragging, setDragging] = useState(false);
  const [demoData, setDemoData] = useState(null);
  const [demoBusy, setDemoBusy] = useState(false);
  const [demoError, setDemoError] = useState('');
  const [demoQuestions, setDemoQuestions] = useState([]);
  const [demoAnswers, setDemoAnswers] = useState([]);
  const [demoEvaluation, setDemoEvaluation] = useState(null);
  const [demoDecision, setDemoDecision] = useState(false);
  const demoRequestId = useRef(0);
  const [form, setForm] = useState({
    type: 'lost', title: '', category: 'Electronics', description: '', location: '',
    occurred_at: new Date().toISOString().slice(0, 16), private_attributes: '',
    latitude: '', longitude: '',
  });

  useEffect(() => {
    const params = new URLSearchParams(window.location.hash.slice(1));
    const accessToken = params.get('access_token');
    const refreshToken = params.get('refresh_token');
    const authError = params.get('error_description') || params.get('error');
    if (!accessToken && !authError) return;

    window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`);
    setIntroVisible(false);
    if (authError) {
      setError(authError);
      return;
    }

    sessionStorage.setItem('casefile-token', accessToken);
    if (refreshToken) sessionStorage.setItem('casefile-refresh', refreshToken);
    setBusy(true);
    request('/api/auth/me')
      .then((profile) => {
        sessionStorage.setItem('casefile-user', JSON.stringify(profile));
        setUser(profile);
        setPage('dashboard');
        setMessage('ACCESS GRANTED · EMAIL VERIFIED.');
      })
      .catch((authError) => {
        sessionStorage.removeItem('casefile-token');
        sessionStorage.removeItem('casefile-refresh');
        sessionStorage.removeItem('casefile-user');
        setError(authError.message);
        setPage('landing');
      })
      .finally(() => setBusy(false));
  }, []);

  async function load() {
    setError('');
    setDataLoading(true);
    try {
      const [itemData, matchData, dashboardData, agentData, health] = await Promise.all([
        request('/api/items'), request('/api/matches'), request('/api/dashboard'), request('/api/agents'), request('/health'),
      ]);
      setItems(itemData);
      setMatches(matchData);
      setDashboard(dashboardData);
      setAgents(agentData.agents || []);
      setWeights(health.match_weights || {});
      if (sessionStorage.getItem('casefile-token')) {
        const [own, alerts, reports] = await Promise.all([
          request('/api/me/dashboard'),
          request('/api/me/notifications'),
          request('/api/me/items'),
        ]);
        setDashboard(own);
        setNotifications(alerts);
        setMyItems(reports);
        if (user?.role === 'admin') {
          const [admin, stats] = await Promise.all([request('/api/admin/dashboard'), request('/api/analytics')]);
          setAdminData(admin);
          setAnalytics(stats);
        }
      }
    } catch (loadError) {
      setError(loadError.message);
    } finally {
      setDataLoading(false);
    }
  }

  useEffect(() => {
    if (sessionStorage.getItem('casefile-token')) load();
    else {
      setDataLoading(true);
      Promise.all([request('/api/dashboard'), request('/api/agents'), request('/health')])
        .then(([stats, agentData, health]) => {
          setDashboard(stats);
          setAgents(agentData.agents || []);
          setWeights(health.match_weights || {});
        })
        .catch((loadError) => setError(loadError.message))
        .finally(() => setDataLoading(false));
    }
  }, [user?.id]);

  useEffect(() => {
    if (!imageFile) { setImagePreview(''); return undefined; }
    const url = URL.createObjectURL(imageFile);
    setImagePreview(url);
    return () => URL.revokeObjectURL(url);
  }, [imageFile]);

  async function authenticate(event) {
    event.preventDefault();
    if (credentials.password.length < 12) {
      setError('Password must contain at least 12 characters.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const endpoint = authMode === 'register' ? '/api/auth/register' : '/api/auth/login';
      const result = await request(endpoint, { method: 'POST', body: JSON.stringify(credentials) });
      if (result.confirmation_required) {
        setMessage(result.message);
        setAuthMode('login');
        return;
      }
      sessionStorage.setItem('casefile-token', result.access_token);
      if (result.refresh_token) sessionStorage.setItem('casefile-refresh', result.refresh_token);
      sessionStorage.setItem('casefile-user', JSON.stringify(result.user));
      setUser(result.user);
      setPage('dashboard');
      setMessage('ACCESS GRANTED · WELCOME, DETECTIVE.');
    } catch (authError) {
      setError(authError.message);
    } finally {
      setBusy(false);
    }
  }

  async function authenticateGoogle(idToken) {
    setBusy(true);
    setError('');
    try {
      const result = await request('/api/auth/google', {
        method: 'POST',
        body: JSON.stringify({ id_token: idToken }),
      });
      sessionStorage.setItem('casefile-token', result.access_token);
      if (result.refresh_token) sessionStorage.setItem('casefile-refresh', result.refresh_token);
      sessionStorage.setItem('casefile-user', JSON.stringify(result.user));
      setUser(result.user);
      setPage('dashboard');
      setMessage('ACCESS GRANTED · WELCOME, DETECTIVE.');
    } catch (authError) {
      setError(authError.message);
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    let statusMessage = 'You are signed out.';
    try {
      await request('/api/auth/logout', { method: 'POST' });
    } catch (signOutError) {
      statusMessage = `Signed out on this device. Server session revocation failed: ${signOutError.message}`;
    }
    sessionStorage.removeItem('casefile-token');
    sessionStorage.removeItem('casefile-refresh');
    sessionStorage.removeItem('casefile-user');
    setUser(null);
    setPage('landing');
    setMatches([]);
    setNotifications([]);
    setMessage(statusMessage);
  }

  function chooseImage(file) {
    if (!file) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
      setError('Choose a JPEG, PNG, or WebP image.');
      return;
    }
    setError('');
    setImageFile(file);
  }

  async function sendImage(itemId, file) {
    if (!file) return;
    setBusy(true);
    setError('');
    try {
      const body = new FormData();
      body.append('file', file);
      const result = await request(`/api/items/${itemId}/image`, { method: 'POST', body });
      const visionStatus = result.provider_status?.gemini_vision;
      const visionNote = visionStatus ? ` Gemini image reasoning: ${visionStatus}.` : '';
      setMessage(`OpenCLIP analysis complete.${visionNote} ${result.matches_updated} matches refreshed.`);
      await load();
    } catch (uploadError) {
      setError(uploadError.message);
    } finally {
      setBusy(false);
    }
  }

  async function submitReport(event) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const payload = {
        ...form,
        occurred_at: new Date(form.occurred_at).toISOString(),
        private_attributes: form.private_attributes.split(',').map((clue) => clue.trim()).filter(Boolean),
        latitude: form.latitude === '' ? null : Number(form.latitude),
        longitude: form.longitude === '' ? null : Number(form.longitude),
      };
      const result = await request('/api/items', { method: 'POST', body: JSON.stringify(payload) });
      if (imageFile) await sendImage(result.item.id, imageFile);
      const locationNote = ['unavailable', 'no_results', 'error'].includes(result.location_enrichment?.status)
        ? ' Location enrichment unavailable; matching will use your text location.'
        : '';
      setMessage(`${form.type === 'lost' ? 'Lost' : 'Found'} report saved. ${result.matches_created.length} candidate matches.${locationNote}`);
      setForm({ ...form, title: '', description: '', private_attributes: '', latitude: '', longitude: '' });
      setImageFile(null);
      await load();
      setPage('matches');
    } catch (submitError) {
      setError(submitError.message);
    } finally {
      setBusy(false);
    }
  }

  async function startVerification(match) {
    if (user?.role !== 'admin') {
      setError('Ownership verification is restricted to authorized reviewers.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const result = await request(`/api/matches/${match.id}/verify`, { method: 'POST' });
      const answers = window.prompt(`Answer in order:\n${result.questions.map((question, index) => `${index + 1}. ${question}`).join('\n')}`);
      if (answers === null) return;
      const evaluation = await request(`/api/matches/${match.id}/verification-answers`, {
        method: 'POST',
        body: JSON.stringify({ answers: answers.split('\n').filter(Boolean) }),
      });
      setMessage(`Evidence saved for human review. Ownership approved: ${evaluation.ownership_approved}.`);
      await load();
    } catch (verifyError) {
      setError(verifyError.message);
    } finally {
      setBusy(false);
    }
  }

  async function notifyMatch(matchId) {
    setBusy(true);
    setError('');
    try {
      const result = await request(`/api/matches/${matchId}/notify`, { method: 'POST' });
      setMessage(`Notification status: ${result.status}`);
      await load();
    } catch (notifyError) {
      setError(notifyError.message);
    } finally {
      setBusy(false);
    }
  }

  async function changeRecovery(match) {
    if (user?.role !== 'admin') {
      setError('Recovery transitions require an authorized administrator.');
      return;
    }
    const status = match.status === 'verification_pending' ? 'verified_pending_handover' : 'recovered';
    setBusy(true);
    setError('');
    try {
      const result = await request(`/api/matches/${match.id}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ status, reason: 'Human review confirmed' }),
      });
      setMessage(`Recovery status updated to ${result.status}.`);
      await load();
    } catch (recoveryError) {
      setError(recoveryError.message);
    } finally {
      setBusy(false);
    }
  }

  async function runDemo() {
    const requestId = ++demoRequestId.current;
    setDemoBusy(true);
    setDemoError('');
    setDemoData(null);
    setDemoQuestions([]);
    setDemoAnswers([]);
    setDemoEvaluation(null);
    setDemoDecision(false);
    try {
      const result = await request('/api/demo/run', { method: 'POST' });
      if (requestId === demoRequestId.current) setDemoData(result);
    } catch (demoRunError) {
      if (requestId === demoRequestId.current) setDemoError(demoRunError.message);
    } finally {
      if (requestId === demoRequestId.current) setDemoBusy(false);
    }
  }

  function resetDemo() {
    demoRequestId.current += 1;
    setDemoData(null);
    setDemoQuestions([]);
    setDemoAnswers([]);
    setDemoEvaluation(null);
    setDemoDecision(false);
    setDemoError('');
    setDemoBusy(false);
  }

  async function generateDemoQuestions() {
    const requestId = ++demoRequestId.current;
    setDemoBusy(true);
    setDemoError('');
    try {
      const result = await request('/api/demo/questions', { method: 'POST' });
      if (requestId === demoRequestId.current) {
        setDemoQuestions(result.questions);
        setDemoAnswers(result.questions.map(() => ''));
      }
    } catch (questionError) {
      if (requestId === demoRequestId.current) setDemoError(questionError.message);
    } finally {
      if (requestId === demoRequestId.current) setDemoBusy(false);
    }
  }

  async function evaluateDemoAnswers(event) {
    event.preventDefault();
    const requestId = ++demoRequestId.current;
    setDemoBusy(true);
    setDemoError('');
    try {
      const result = await request('/api/demo/evaluate', {
        method: 'POST',
        body: JSON.stringify({ answers: demoAnswers }),
      });
      if (requestId === demoRequestId.current) {
        setDemoEvaluation(result.evaluation);
        setDemoDecision(false);
      }
    } catch (evaluationError) {
      if (requestId === demoRequestId.current) setDemoError(evaluationError.message);
    } finally {
      if (requestId === demoRequestId.current) setDemoBusy(false);
    }
  }

  if (introVisible) {
    return <CinematicIntro onEnter={() => { sessionStorage.setItem('casefile-intro-seen', 'true'); setIntroVisible(false); }} />;
  }

  if (page === 'demo') {
    return <DemoWorkspace
      data={demoData}
      busy={demoBusy}
      error={demoError}
      questions={demoQuestions}
      answers={demoAnswers}
      evaluation={demoEvaluation}
      decision={demoDecision}
      onBack={() => setPage('landing')}
      onRun={runDemo}
      onReset={resetDemo}
      onQuestions={generateDemoQuestions}
      onAnswers={setDemoAnswers}
      onEvaluate={evaluateDemoAnswers}
      onConfirm={() => setDemoDecision(true)}
    />;
  }

  if (!user || page === 'landing') {
    return (
      <Landing
        agents={agents}
        dashboard={dashboard}
        error={error}
        message={message}
        authMode={authMode}
        credentials={credentials}
        busy={busy}
        dataLoading={dataLoading}
        onAuth={authenticate}
        onGoogleAuth={authenticateGoogle}
        onMode={setAuthMode}
        onCredentials={setCredentials}
        onHome={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
        onDemo={() => { resetDemo(); setPage('demo'); }}
      />
    );
  }

  const links = [
    { key: 'dashboard', label: 'Overview', icon: LayoutDashboard },
    { key: 'reports', label: 'My reports', icon: Boxes },
    { key: 'report', label: 'New report', icon: Plus },
    { key: 'matches', label: 'AI matches', icon: Sparkles },
    { key: 'analysis', label: 'AI analysis', icon: Activity },
    { key: 'verification', label: 'Verification', icon: ShieldCheck },
    { key: 'recovery', label: 'Recovery', icon: PackageCheck },
    { key: 'notifications', label: 'Notifications', icon: Bell, count: notifications.length },
    ...(user.role === 'admin' ? [
      { key: 'admin', label: 'Admin dashboard', icon: CircleUserRound },
      { key: 'analytics', label: 'Analytics', icon: ChartNoAxesCombined },
    ] : []),
  ];

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <button className="wordmark" onClick={() => setPage('dashboard')}><span className="brand-mark"><FileSearch size={18} /></span> casefile<span className="brand-dot">.</span></button>
        <div className="workspace-label">WORKSPACE</div>
        <nav>{links.map(({ key, label, icon: Icon, count }) => (
          <button key={key} className={`nav-link ${page === key ? 'selected' : ''}`} onClick={() => setPage(key)}>
            {page === key && <motion.span className="nav-indicator" layoutId="active-nav-indicator" transition={transition} />}
            <Icon size={17} /> <span>{label}</span>{count > 0 && <em>{count}</em>}
          </button>
        ))}</nav>
        <div className="sidebar-bottom">
          <div className="sidebar-health"><span className="pulse-dot" /> SYSTEM OPERATIONAL</div>
          <button className="profile" onClick={signOut}>
            <span className="avatar">{user.email.slice(0, 1).toUpperCase()}</span>
            <span className="profile-copy"><b>{user.email}</b><small>{user.role}</small></span>
            <LogOut size={15} />
          </button>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb">CASEFILE <ChevronRight size={14} /> <span>{page.replace('-', ' ').toUpperCase()}</span></div>
          <div className="topbar-right">
            <span className={`api-indicator ${dataLoading ? 'syncing' : error ? 'attention' : 'connected'}`}><i /> {dataLoading ? 'SYNCING' : error ? 'API ATTENTION' : 'API CONNECTED'}</span>
            <button className="icon-button" aria-label="Notifications" onClick={() => setPage('notifications')}><Bell size={17} /></button>
          </div>
        </header>
        <div className="content-area">
          <AnimatePresence mode="wait">
            <motion.div key={page} className="page-content" initial={{ opacity: 0, y: 7 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }} transition={transition}>
              {message && <div className="toast success"><CheckCircle2 size={17} />{message}<button onClick={() => setMessage('')} aria-label="Dismiss">×</button></div>}
              {error && <div className="toast error" role="alert">{error}<button onClick={() => setError('')} aria-label="Dismiss">×</button></div>}
              {page === 'dashboard' && <Dashboard user={user} stats={dashboard} matches={matches} items={items} agents={agents} notifications={notifications} loading={dataLoading} onNavigate={setPage} onVerify={startVerification} />}
              {page === 'reports' && <Reports items={myItems.filter((item) => `${item.title} ${item.type} ${item.category} ${item.location}`.toLowerCase().includes(search.toLowerCase()))} search={search} setSearch={setSearch} onUpload={sendImage} busy={busy} />}
              {page === 'report' && <ReportForm form={form} setForm={setForm} imageFile={imageFile} imagePreview={imagePreview} dragging={dragging} setDragging={setDragging} onImage={chooseImage} onSubmit={submitReport} busy={busy} />}
              {page === 'matches' && <MatchPage matches={matches} items={items} user={user} onVerify={startVerification} onNotify={notifyMatch} onRecovery={changeRecovery} />}
              {page === 'analysis' && <Analysis agents={agents} matches={matches} weights={weights} />}
              {page === 'verification' && <WorkflowMatches title="Ownership verification" items={items} matches={matches.filter((match) => match.status !== 'potential' && match.status !== 'recovered' && match.status !== 'rejected')} onVerify={startVerification} user={user} />}
              {page === 'recovery' && <Recovery matches={matches} items={items} user={user} onAdvance={changeRecovery} />}
              {page === 'notifications' && <Notifications entries={notifications} />}
              {page === 'admin' && <Admin data={adminData} />}
              {page === 'analytics' && <Analytics data={analytics} />}
            </motion.div>
          </AnimatePresence>
        </div>
      </main>
    </div>
  );
}

function CinematicIntro({ onEnter }) {
  const [phase, setPhase] = useState(0);
  const reducedMotion = useReducedMotion();
  useEffect(() => {
    if (reducedMotion) {
      setPhase(5);
      return undefined;
    }
    const cues = [180, 850, 2050, 3650, 5350].map((delay, index) => window.setTimeout(() => setPhase(index + 1), delay));
    return () => cues.forEach(window.clearTimeout);
  }, [reducedMotion]);

  return (
    <main className={`cinematic-intro intro-phase-${phase}`}>
      <div className="emergency-wash wash-blue" /><div className="emergency-wash wash-red" />
      <header className="intro-controls"><SoundControl /><button className="skip-intro" onClick={onEnter}>SKIP INTRO <ArrowRight size={13} /></button></header>
      <div className="intro-room">
        <div className="room-light" />
        <div className="evidence-board">
          <div className="board-heading"><span>ACTIVE INVESTIGATION</span><b>CASE 0084 / UNIDENTIFIED</b></div>
          <svg className="red-thread" viewBox="0 0 760 370" preserveAspectRatio="none" aria-hidden="true">
            <path d="M142 136 C258 265, 348 65, 452 188 S618 132, 668 236" />
            <path d="M214 285 C304 207, 358 276, 476 265" />
          </svg>
          <article className="evidence-photo evidence-main"><span className="pin" /><BackpackSketch variant="lost" /><small>OBJECT / 01</small></article>
          <article className="evidence-photo evidence-found"><span className="pin pin-blue" /><BackpackSketch variant="found" /><small>OBJECT / 02</small></article>
          <article className="evidence-document"><span className="document-stamp">OPEN</span><small>FIELD REPORT</small><b>NORTH LIBRARY<br />ENTRANCE</b><i /><i /><i /></article>
          <article className="evidence-fingerprint"><Fingerprint size={43} strokeWidth={1} /><small>TRACE 04 / UNVERIFIED</small></article>
          <div className="evidence-tag tag-location"><span>LAST KNOWN LOCATION</span><b>37.42° N · CAMPUS</b></div>
          <div className="board-number">EVIDENCE BOARD · 01</div>
        </div>
        <div className="intro-desk"><div className="desk-folder"><small>CASEFILE / 0084</small><b>PROPERTY RECOVERY</b><span>CONFIDENTIAL · INTERNAL USE</span></div><div className="desk-lamp-glow" /></div>
      </div>
      <div className="intro-copy">
        <motion.div className="intro-wordmark" initial={{ opacity: 0, y: 12 }} animate={{ opacity: phase >= 4 ? 1 : 0, y: phase >= 4 ? 0 : 12 }} transition={transition}>
          <span className="intro-brand-mark"><FileSearch size={20} /></span><span>CASEFILE</span><i>.</i>
        </motion.div>
        <motion.p className="intro-motto" initial={{ opacity: 0, y: 10 }} animate={{ opacity: phase >= 5 ? 1 : 0, y: phase >= 5 ? 0 : 10 }} transition={{ ...transition, delay: .12 }}>
          EVERY OBJECT HAS A STORY.<br /><span>EVERY CLUE MATTERS.</span>
        </motion.p>
        <motion.button className="enter-investigation" initial={{ opacity: 0, y: 8 }} animate={{ opacity: phase >= 5 ? 1 : 0, y: phase >= 5 ? 0 : 8 }} transition={{ ...transition, delay: .32 }} onClick={onEnter} disabled={phase < 5}>
          ENTER INVESTIGATION <ArrowRight size={15} />
        </motion.button>
        <span className="intro-caption">A PRIVATE RECOVERY NETWORK · HUMAN REVIEW REQUIRED</span>
      </div>
      <div className="intro-vignette" />
    </main>
  );
}

function SoundControl() {
  const [enabled, setEnabled] = useState(false);
  const [audioError, setAudioError] = useState('');
  const audio = useRef(null);

  function stopTone() {
    const current = audio.current;
    if (!current) return;
    current.gain.gain.setTargetAtTime(0, current.context.currentTime, .08);
    window.setTimeout(() => {
      current.oscillator.stop();
      current.context.close();
    }, 240);
    audio.current = null;
  }

  useEffect(() => () => stopTone(), []);

  async function toggleSound() {
    if (audio.current) {
      stopTone();
      setEnabled(false);
      return;
    }
    const Context = window.AudioContext;
    if (!Context) {
      setAudioError('Ambient audio is unavailable in this browser.');
      return;
    }
    try {
      const context = new Context();
      const oscillator = context.createOscillator();
      const filter = context.createBiquadFilter();
      const gain = context.createGain();
      oscillator.type = 'sine';
      oscillator.frequency.value = 58;
      filter.type = 'lowpass';
      filter.frequency.value = 170;
      gain.gain.value = 0;
      oscillator.connect(filter);
      filter.connect(gain);
      gain.connect(context.destination);
      oscillator.start();
      gain.gain.setTargetAtTime(.006, context.currentTime, .35);
      await context.resume();
      audio.current = { context, oscillator, gain };
      setEnabled(true);
      setAudioError('');
    } catch (error) {
      setAudioError(`Ambient audio could not start: ${error.message}`);
    }
  }

  return <div className="sound-control"><button aria-pressed={enabled} onClick={toggleSound}>{enabled ? 'ROOM TONE ON' : 'SOUND OFF'}</button>{audioError && <span role="status">{audioError}</span>}</div>;
}

function Landing({ agents, dashboard, error, message, authMode, credentials, busy, dataLoading, onAuth, onGoogleAuth, onMode, onCredentials, onHome, onDemo }) {
  return (
    <div className="landing">
      <header className="landing-nav">
        <button className="wordmark" onClick={onHome} aria-label="Casefile home"><span className="brand-mark"><FileSearch size={17} /></span>casefile<span className="brand-dot">.</span></button>
        <nav className="landing-nav-actions" aria-label="Main navigation">
          <a href="#how-it-works">The approach</a>
          <a href="#network">Network <span className="nav-count">{dataLoading ? '…' : dashboard.potential_matches || 0}</span></a>
          <a href="#sign-in">Sign in</a>
          <button className="nav-demo-button" onClick={onDemo}>Open the field demo <ArrowRight size={14} /></button>
        </nav>
      </header>
      <main>
        <section className="landing-hero">
          <div className="hero-copy">
            <div className="eyebrow"><span className="sparkle-dot" /> A BETTER WAY TO FIND WHAT'S BEEN LOST</div>
            <h1>Lost something.<br /><span>Let's bring it home.</span></h1>
            <p>An intelligent recovery network that connects lost belongings with the people who find them.</p>
            <div className="hero-actions">
              <a className="button-primary" href="#sign-in">Start a case <ArrowRight size={16} /></a>
              <button className="button-quiet" onClick={onDemo}>See a recovery unfold <ChevronRight size={15} /></button>
            </div>
            <div className="hero-assurance"><ShieldCheck size={15} /><span>Private by design</span><i /><span>Human decisions, always</span></div>
          </div>
          <DiscoveryVisual onDemo={onDemo} />
        </section>
        <section className="network-ribbon" id="network" aria-label="Live recovery network statistics">
          <div className="network-intro"><span className="network-pulse" /><div><b>THE CASEFILE NETWORK</b><small>{dataLoading ? 'Syncing live reports' : 'Live platform totals'}</small></div></div>
          <Metric label="Lost reports" value={dashboard.lost || 0} />
          <Metric label="Found reports" value={dashboard.found || 0} />
          <Metric label="Potential connections" value={dashboard.potential_matches || 0} />
          <div className="network-agent-count"><small>AGENT SERVICES READY</small><strong>{agents.filter((agent) => ['ready', 'dependencies_installed', 'configured'].includes(agent.status)).length}<span> / {agents.length || 6}</span></strong></div>
        </section>
        <section className="landing-story" id="how-it-works">
          <div className="story-heading">
            <div><div className="eyebrow">A SIGNAL, NOT A GUESS</div><h2>Small details.<br /><span>A much shorter search.</span></h2></div>
            <p>Casefile brings reports together through useful evidence—then gives people the context to make a careful decision.</p>
          </div>
          <div className="how-grid">
            <Feature index="01" icon={<ImagePlus size={18} />} title="Build the case" text="Describe an item, its last known place and time. Keep a distinctive clue private." />
            <Feature index="02" icon={<Sparkles size={18} />} title="Follow the signals" text="Image, language, category and location evidence help surface relevant reports." />
            <Feature index="03" icon={<ShieldCheck size={18} />} title="Return it with care" text="Private verification supports human reviewers. AI never decides who owns an item." />
          </div>
        </section>
        <section className="landing-auth-section">
          <div className="auth-story">
            <div className="eyebrow">YOUR SEARCH STARTS HERE</div>
            <h2>Every item has<br />a way back.</h2>
            <p>Create a secure casefile to report an item, review candidate matches, and follow a human-led recovery.</p>
            <div className="auth-promise"><ShieldCheck size={16} /><span>Private clues stay private.<br /><b>Your reports remain yours.</b></span></div>
          </div>
          <AuthCard authMode={authMode} credentials={credentials} busy={busy} error={error} message={message} onAuth={onAuth} onGoogleAuth={onGoogleAuth} onMode={onMode} onCredentials={onCredentials} />
        </section>
      </main>
      <footer className="landing-footer"><span>CASEFILE</span><span>LOST & FOUND, CONNECTED.</span><button onClick={onHome}>Back to top ↑</button></footer>
    </div>
  );
}

function DiscoveryVisual({ onDemo }) {
  const reducedMotion = useReducedMotion();
  const pointerX = useMotionValue(0);
  const pointerY = useMotionValue(0);
  const smoothX = useSpring(pointerX, { stiffness: 90, damping: 22, mass: 0.6 });
  const smoothY = useSpring(pointerY, { stiffness: 90, damping: 22, mass: 0.6 });
  const rotateY = useTransform(smoothX, [-0.5, 0.5], [-2.5, 2.5]);
  const rotateX = useTransform(smoothY, [-0.5, 0.5], [2, -2]);
  const initial = reducedMotion ? { opacity: 0 } : { opacity: 0, y: 18 };

  function moveStage(event) {
    if (reducedMotion) return;
    const bounds = event.currentTarget.getBoundingClientRect();
    pointerX.set((event.clientX - bounds.left) / bounds.width - 0.5);
    pointerY.set((event.clientY - bounds.top) / bounds.height - 0.5);
  }

  function resetStage() {
    pointerX.set(0);
    pointerY.set(0);
  }

  return (
    <motion.div className="discovery-visual" initial={initial} animate={{ opacity: 1, y: 0 }} transition={{ ...transition, delay: 0.12 }} onPointerMove={moveStage} onPointerLeave={resetStage} style={reducedMotion ? undefined : { rotateX, rotateY }}>
      <div className="visual-topline"><span><i /> FIELD NOTE 0084</span><span>ILLUSTRATIVE MATCH FLOW</span></div>
      <div className="visual-canvas">
        <div className="canvas-grid" />
        <div className="canvas-coordinates">37°25'19.1"N<br />122°05'02.7"W</div>
        <svg className="visual-connection" viewBox="0 0 540 330" aria-hidden="true"><path d="M92 166 C190 42, 334 282, 448 139" /><circle cx="92" cy="166" r="4" /><circle cx="448" cy="139" r="4" /></svg>
        <motion.article className="fragment fragment-lost" initial={initial} animate={{ opacity: 1, y: 0 }} transition={{ ...transition, delay: 0.26 }}>
          <div className="fragment-image"><BackpackSketch variant="lost" /><span className="fragment-corner">A</span></div>
          <div className="fragment-meta"><small>REPORTED LOST</small><b>Black canvas pack</b><span>Library north entrance</span></div>
        </motion.article>
        <motion.article className="fragment fragment-found" initial={initial} animate={{ opacity: 1, y: 0 }} transition={{ ...transition, delay: 0.4 }}>
          <div className="fragment-image"><BackpackSketch variant="found" /><span className="fragment-corner">B</span></div>
          <div className="fragment-meta"><small>REPORTED FOUND</small><b>Canvas backpack</b><span>Library steps</span></div>
        </motion.article>
        <div className="visual-scan" />
        <div className="visual-crosshair crosshair-one" /><div className="visual-crosshair crosshair-two" />
        <motion.div className="visual-alignment" animate={reducedMotion ? undefined : { opacity: [0.56, 1, 0.56] }} transition={{ duration: 3.4, repeat: Infinity, ease: 'easeInOut' }}>
          <span className="alignment-line" /><span>VISUAL + CONTEXT SIGNALS</span>
        </motion.div>
        <div className="visual-sequence"><span><b>01</b> REPORT</span><i /><span><b>02</b> COMPARE</span><i /><span><b>03</b> REVIEW</span></div>
      </div>
      <div className="visual-footer"><span>Concept illustration · not live case data</span><button onClick={onDemo}>Explore the sample case <ArrowRight size={13} /></button></div>
    </motion.div>
  );
}

function BackpackSketch({ variant }) {
  return (
    <svg viewBox="0 0 180 130" role="img" aria-label={`${variant} backpack illustration`}>
      <path d="M57 35c1-18 12-27 33-27s32 9 33 27" fill="none" stroke="#71819a" strokeWidth="6" strokeLinecap="round" />
      <path d="M47 42c0-9 8-16 17-16h52c9 0 17 7 17 16l9 69c1 8-5 14-13 14H51c-8 0-14-6-13-14z" fill="#141d2a" stroke="#8da0b7" strokeWidth="2" />
      <path d="M58 67c0-8 6-14 14-14h36c8 0 14 6 14 14v31H58z" fill="#202c3b" stroke="#61748a" strokeWidth="2" />
      <path d="M67 68h46M70 97h41" fill="none" stroke="#52647a" strokeWidth="2" strokeLinecap="round" />
      <circle cx="90" cy="80" r="7" fill={variant === 'lost' ? '#d88c5d' : '#74b6ef'} />
      <path d="M45 54c-8 9-11 20-10 34m100-34c8 9 11 20 10 34" fill="none" stroke="#4d6076" strokeWidth="5" strokeLinecap="round" />
      <path d="M72 120v5m36-5v5" stroke="#91a2b7" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

function AuthCard({ authMode, credentials, busy, error, message, onAuth, onGoogleAuth, onMode, onCredentials }) {
  const googleButton = useRef(null);
  const googleCallback = useRef(onGoogleAuth);
  const [googleStatus, setGoogleStatus] = useState('');

  useEffect(() => {
    googleCallback.current = onGoogleAuth;
  }, [onGoogleAuth]);

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID) {
      setGoogleStatus('Google sign-in setup required: configure VITE_GOOGLE_CLIENT_ID.');
      return undefined;
    }
    const renderGoogleButton = () => {
      if (!window.google?.accounts?.id || !googleButton.current) {
        setGoogleStatus('Google sign-in could not load. Check the network and try again.');
        return;
      }
      window.google.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: (response) => {
          if (response.credential) googleCallback.current(response.credential);
          else setGoogleStatus('Google did not return a sign-in token.');
        },
        auto_select: false,
      });
      window.google.accounts.id.renderButton(googleButton.current, {
        theme: 'filled_black',
        size: 'large',
        text: 'continue_with',
        shape: 'rectangular',
        width: Math.min(380, googleButton.current.clientWidth || 300),
        logo_alignment: 'left',
      });
      setGoogleStatus('');
    };
    const script = document.getElementById('google-identity-services');
    const handleScriptError = () => setGoogleStatus('Google sign-in could not load. Check the network and try again.');
    if (window.google?.accounts?.id) renderGoogleButton();
    else {
      script?.addEventListener('load', renderGoogleButton, { once: true });
      script?.addEventListener('error', handleScriptError, { once: true });
    }
    return () => {
      script?.removeEventListener('load', renderGoogleButton);
      script?.removeEventListener('error', handleScriptError);
    };
  }, []);

  return (
    <motion.form id="sign-in" className="auth-card" onSubmit={onAuth} initial={{ opacity: 0, y: 10 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={transition}>
      <div className="terminal-heading"><span>DETECTIVE ACCESS</span><small><i /> SECURE CHANNEL / 01</small></div>
      <div className="fingerprint-scanner" aria-label="Decorative fingerprint visualization">
        <Fingerprint size={51} strokeWidth={1} />
        <span className="fingerprint-scanline" />
        <small>VISUALIZATION ONLY · NO BIOMETRIC DATA COLLECTED</small>
      </div>
      <h2>{authMode === 'login' ? 'Identify yourself.' : 'Create your casefile.'}</h2>
      <p>{authMode === 'login' ? 'Sign in securely to access your investigations.' : 'Create a secure account to begin your investigation.'}</p>
      <label>Email address<input required type="email" autoComplete="email" value={credentials.email} onChange={(event) => onCredentials({ ...credentials, email: event.target.value })} /></label>
      <label>Password<input required type="password" minLength="12" autoComplete={authMode === 'login' ? 'current-password' : 'new-password'} value={credentials.password} onChange={(event) => onCredentials({ ...credentials, password: event.target.value })} /><small>Use at least 12 characters.</small></label>
      {error && <motion.div className="auth-error" role="alert" initial={{ opacity: 0, x: 0 }} animate={{ opacity: 1, x: [0, -4, 4, -2, 2, 0] }} transition={{ duration: .38 }}>{error}</motion.div>}
      {message && <div className="auth-success" role="status">{message}</div>}
      <button className="button-primary auth-submit" disabled={busy}>{busy ? 'Authenticating…' : authMode === 'login' ? 'Authenticate' : 'Create detective file'} <ArrowRight size={16} /></button>
      <div className="google-auth-divider"><span>OR</span></div>
      {GOOGLE_CLIENT_ID
        ? <div className="google-auth-button" ref={googleButton} aria-label="Continue with Google" />
        : <button className="google-auth-unconfigured" type="button" disabled>Continue with Google · setup required</button>}
      {googleStatus && <small className="google-auth-status" role="status">{googleStatus}</small>}
      <p className="auth-switch">{authMode === 'login' ? 'New to Casefile?' : 'Already have an account?'} <button type="button" onClick={() => onMode(authMode === 'login' ? 'register' : 'login')}>{authMode === 'login' ? 'Create account' : 'Sign in'}</button></p>
      <div className="auth-provider-note"><ShieldCheck size={13} /> Supabase-authenticated · private by design</div>
    </motion.form>
  );
}

function DemoWorkspace({ data, busy, error, questions, answers, evaluation, decision, onBack, onRun, onReset, onQuestions, onAnswers, onEvaluate, onConfirm }) {
  const stages = (data?.stages || []).map((stage) => {
    if (stage.name === 'Ownership verification' && questions.length) return { ...stage, status: evaluation ? 'completed' : 'in_progress' };
    if (stage.name === 'Human recovery decision') {
      return {
        ...stage,
        status: decision ? 'demo_only_confirmed' : evaluation ? 'human_confirmation_required' : 'not_started',
        detail: decision
          ? 'A local demo-only human decision was recorded; no real recovery was saved.'
          : evaluation ? 'Waiting for an explicit human demo confirmation.' : stage.detail,
      };
    }
    return stage;
  });
  return (
    <div className="demo-shell">
      <header className="demo-header">
        <button className="button-quiet" onClick={onBack}><ArrowLeft size={15} /> Back to Casefile</button>
        <div className="demo-header-actions">
          <span className="demo-badge">SIMULATED SCENARIO</span>
          <button className="outline-button" onClick={onReset}><RotateCcw size={14} /> Reset demo</button>
        </div>
      </header>
      <main className="demo-content">
        <div className="demo-intro">
          <div className="eyebrow"><span className="sparkle-dot" /> GUIDED END-TO-END WALKTHROUGH</div>
          <h1>One backpack.<br /><span>Six agents. Human judgment.</span></h1>
          <p>A student reports a missing black backpack near the college library. Another reports finding a similar bag nearby. See the configured AI providers work on generated sample illustrations and descriptions.</p>
        </div>
        <div className="demo-warning"><ShieldCheck size={18} /><div><b>Sample data only — nothing is saved to real accounts.</b><span>Illustrations are generated for this demo. Provider outputs are shown only when actual configured agents return them; unavailable stages stay unavailable.</span></div></div>
        {error && <div className="demo-error" role="alert">{error}</div>}
        {!data ? (
          <section className="demo-start panel">
            <span className="demo-start-icon"><PackageCheck size={23} /></span>
            <div><h2>College library backpack scenario</h2><p>Run image intelligence, description analysis and hybrid matching against the seeded reports. Real model availability depends on server configuration.</p></div>
            <button className="button-primary" onClick={onRun} disabled={busy}>{busy ? <><span className="loading-dot" /> Running agents…</> : <>Run the analysis <ArrowRight size={16} /></>}</button>
          </section>
        ) : (
          <>
            <div className="demo-score-row">
              <div><span className="eyebrow">RANKED CANDIDATE · NOT A PROBABILITY</span><strong>{data.match.score}<small>/ 100</small></strong></div>
              <div className="demo-score-copy"><StatusPill value={data.match.confidence_level} /><span>{data.match.confidence_label}</span></div>
              <span className="demo-elapsed">Processing · {data.elapsed_ms} ms</span>
            </div>
            <section className={`demo-report-grid ${data.match.components.visual == null ? '' : 'visual-scored'}`}>
              {data.reports.map((report) => (
                <article className="demo-report-card panel" key={report.id}>
                  <img src={report.image_data_url} alt={report.image_label} />
                  <span className={`type-label ${report.type}`}>{report.type} report · simulated</span>
                  <h2>{report.title}</h2>
                  <p>{report.description}</p>
                  <div className="demo-report-meta"><span><MapPin size={13} /> {report.location}</span><span><Clock3 size={13} /> {new Date(report.occurred_at).toLocaleString()}</span></div>
                  <small className="demo-image-label">{report.image_label}</small>
                  <details><summary>Agent attributes</summary>
                    <div className="demo-attribute-block"><b>Description analysis · {report.description_analysis.status}</b><pre>{JSON.stringify(report.description_analysis.attributes, null, 2)}</pre></div>
                    <div className="demo-attribute-block"><b>OpenCLIP image analysis · {report.image_analysis.status}</b><pre>{JSON.stringify(report.image_analysis.attributes, null, 2)}</pre>{report.image_analysis.error && <small>{report.image_analysis.error}</small>}</div>
                  </details>
                </article>
              ))}
            </section>
            <section className="panel demo-match-panel">
              <div className="panel-heading"><div><h2>Why this match ranked here</h2><p>Available signals are compared; missing model outputs are not invented.</p></div><Sparkles size={18} /></div>
              <div className="demo-components">{['visual', 'description', 'location', 'time', 'category'].map((key) => {
                const value = data.match.components[key];
                return <div key={key}><span>{key === 'description' ? 'Description' : key[0].toUpperCase() + key.slice(1)}</span><b>{value == null ? 'Unavailable' : `${Math.round(value * 100)}%`}</b><i><em style={{ width: `${value == null ? 0 : value * 100}%` }} /></i></div>;
              })}</div>
              {data.match.reasons.length > 0 && <div className="demo-reasons"><b>Supporting reasons</b>{data.match.reasons.map((reason) => <span key={reason}><CheckCircle2 size={14} />{reason}</span>)}</div>}
              {data.match.conflicting_attributes.length > 0 && <div className="conflicts"><b>Conflicting attributes</b>{data.match.conflicting_attributes.map((conflict) => <span key={conflict}>{conflict}</span>)}</div>}
              {data.match.components.distance_km != null && <small className="fine-print">Approximate distance: {data.match.components.distance_km} km. Time and location signals are context, not proof.</small>}
            </section>
            <section className="panel demo-stages-panel">
              <div className="panel-heading"><div><h2>Agent execution timeline</h2><p>Each status reflects the returned provider result, not a simulated success.</p></div><Activity size={18} /></div>
              <div className="demo-timeline">{stages.map((stage, index) => (
                <article className="demo-stage" key={stage.name}>
                  <span className={`demo-stage-mark ${stage.status}`}><b>{index + 1}</b></span>
                  <div><div className="demo-stage-title"><b>{stage.name}</b><StatusPill value={stage.status} />{stage.elapsed_ms != null && <small>{stage.elapsed_ms} ms</small>}</div><p>{stage.detail}</p></div>
                </article>
              ))}</div>
            </section>
            <section className="panel demo-verify-panel">
              <div className="panel-heading"><div><h2>Private ownership verification</h2><p>A synthetic clue is held on the backend. Questions and evaluation require the real Gemini provider.</p></div><ShieldCheck size={18} /></div>
              {!questions.length ? <button className="outline-button" onClick={onQuestions} disabled={busy}><Sparkles size={14} /> {busy ? 'Waiting for Gemini…' : 'Generate private questions'}</button> : (
                <form onSubmit={onEvaluate}>
                  <div className="demo-question-grid">{questions.map((question, index) => <label key={question}>{index + 1}. {question}<textarea required maxLength="500" rows="2" value={answers[index] || ''} onChange={(event) => onAnswers(answers.map((answer, answerIndex) => answerIndex === index ? event.target.value : answer))} /></label>)}</div>
                  <button className="button-primary" disabled={busy || answers.some((answer) => !answer.trim())}>{busy ? 'Evaluating with Gemini…' : 'Evaluate answers'} <ArrowRight size={15} /></button>
                </form>
              )}
              {evaluation && <div className="demo-evaluation">
                <div className="demo-eval-summary"><span><b>Evidence strength</b><StatusPill value={evaluation.evidence_strength} /></span><span><b>Recommendation</b><StatusPill value={evaluation.recommendation} /></span><span><b>Suspicious response</b><StatusPill value={String(evaluation.suspicious)} /></span></div>
                <p>AI did not approve ownership. An authorized human must review the evidence.</p>
                {evaluation.evidence?.length > 0 && <div><b>Evidence returned</b>{evaluation.evidence.map((entry) => <small key={entry}>{entry}</small>)}</div>}
                {evaluation.contradictions?.length > 0 && <div><b>Contradictions returned</b>{evaluation.contradictions.map((entry) => <small key={entry}>{entry}</small>)}</div>}
                {!decision ? <button className="button-primary" onClick={onConfirm}><UserRoundCheck size={15} /> Confirm demo handover (local only)</button> : <div className="demo-decision"><CheckCircle2 size={16} /> Demo-only human decision recorded locally. No real recovery was saved or confirmed.</div>}
              </div>}
            </section>
            <p className="demo-disclaimer">Demo processing never writes reports, verification records or recovery state to the database. Reset clears this page's in-memory demo state.</p>
          </>
        )}
      </main>
    </div>
  );
}

function PageHeading({ eyebrow, title, description, action }) {
  return <div className="page-heading"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1>{description && <p>{description}</p>}</div>{action}</div>;
}

function Metric({ label, value, icon: Icon, trend }) {
  return <motion.div className="metric-card" whileHover={{ y: -2 }} transition={transition}>
    {Icon && <span className="metric-icon"><Icon size={17} /></span>}<small>{label}</small><motion.strong key={value} initial={{ opacity: 0.3, y: 4 }} animate={{ opacity: 1, y: 0 }} transition={transition}>{value}</motion.strong>{trend && <em>{trend}</em>}
  </motion.div>;
}

function Dashboard({ user, stats, matches, items, agents, notifications, loading, onNavigate, onVerify }) {
  if (loading) return <DashboardSkeleton />;
  const reportCount = (Number(stats.lost) || 0) + (Number(stats.found) || 0);
  const topMatch = matches[0];
  return (
    <div className="command-center">
      <header className="command-heading">
        <div><div className="eyebrow">CASEFILE / PRIVATE WORKSPACE</div><h1>Your recovery desk.</h1><p>Good to see you, {user.email.split('@')[0]}. Here’s what’s moving across your cases.</p></div>
        <button className="button-primary" onClick={() => onNavigate('report')}><Plus size={15} /> Open a new case</button>
      </header>
      <section className="desk-ledger" aria-label="Recovery statistics">
        <div className="ledger-total"><small>REPORTS IN YOUR CASEFILE</small><strong>{reportCount}</strong><span>Lost and found reports</span></div>
        <div className="ledger-stat"><small>CANDIDATE CONNECTIONS</small><strong>{stats.matches ?? matches.length}</strong><span>Ranked for review</span></div>
        <div className="ledger-stat"><small>RECOVERED</small><strong>{stats.recovered || 0}</strong><span>Human-confirmed handovers</span></div>
        <div className="ledger-stat ledger-action"><small>OPEN CASES</small><strong>{matches.filter((match) => !['recovered', 'rejected'].includes(match.status)).length}</strong><button className="text-button" onClick={() => onNavigate('recovery')}>View recovery activity <ArrowRight size={13} /></button></div>
      </section>
      <div className="command-columns">
        <div className="command-main">
          <Panel title="The strongest signal" subtitle="A lead to review, never a verdict." action={<button className="text-button" onClick={() => onNavigate('matches')}>All matches <ArrowRight size={14} /></button>}>
            {topMatch
              ? <SpotlightMatch match={topMatch} items={items} isAdmin={user.role === 'admin'} onVerify={onVerify} onOpen={() => onNavigate('matches')} />
              : <EmptyState title="No candidate connections yet" text="When reports share useful signals, the strongest candidate will appear here." action={<button className="text-button" onClick={() => onNavigate('report')}>Create a report <ArrowRight size={13} /></button>} />}
          </Panel>
          <Panel title="Recent notifications" subtitle="Delivery status from your account." action={<button className="text-button" onClick={() => onNavigate('notifications')}>Notification history <ArrowRight size={14} /></button>}>
            {!notifications.length
              ? <EmptyState title="All quiet for now" text="Requested match alerts and delivery updates will appear here." />
              : <div className="activity-feed">{notifications.slice(0, 4).map((entry) => (
                <article className="activity-entry" key={entry.id}>
                  <span className="activity-mark"><Bell size={14} /></span>
                  <div><b>Potential match update</b><small>Match {String(entry.match_id).slice(0, 8)} · {entry.channel} · {entry.attempts} attempt{entry.attempts === 1 ? '' : 's'}</small></div>
                  <StatusPill value={entry.status} />
                </article>
              ))}</div>}
          </Panel>
        </div>
        <aside className="command-side">
          <LocationSignal match={topMatch} items={items} onOpen={() => onNavigate('matches')} />
          <Panel title="Agent readiness" subtitle="Live provider status · backend reported." action={<button className="text-button" onClick={() => onNavigate('analysis')}>Inspect <ArrowRight size={13} /></button>}>
            <AgentList agents={agents} />
          </Panel>
        </aside>
      </div>
      <div className="privacy-banner"><ShieldCheck size={18} /><div><b>AI assists. People decide.</b><span>Similarity scores rank candidate reports. They are not probabilities, proof, or ownership approval.</span></div><span className="privacy-tag">HUMAN REVIEW REQUIRED</span></div>
    </div>
  );
}

function DashboardSkeleton() {
  return <div className="dashboard-skeleton" aria-label="Loading casefile" aria-busy="true">
    <div className="skeleton-heading"><span /><i /><i /></div>
    <div className="skeleton-ledger"><span /><span /><span /><span /></div>
    <div className="skeleton-columns"><div><span /><span /></div><div><span /><span /></div></div>
  </div>;
}

function SpotlightMatch({ match, items, isAdmin, onVerify, onOpen }) {
  const lost = items.find((item) => item.id === match.lost_item_id);
  const found = items.find((item) => item.id === match.found_item_id);
  return (
    <article className="spotlight-case">
      <div className="spotlight-summary"><div><span className="case-kicker">CASE {String(match.id).slice(0, 8).toUpperCase()}</span><StatusPill value={match.confidence_level || 'low'} /></div>
        <div className="spotlight-score"><motion.strong initial={{ opacity: 0, y: 7 }} animate={{ opacity: 1, y: 0 }} transition={transition}>{match.score}</motion.strong><span>/100 similarity</span></div>
      </div>
      <div className="spotlight-pair">
        <ItemTile item={lost} side="lost" fallback="Lost report" />
        <div className="pair-connector" aria-hidden="true"><span>↔</span></div>
        <ItemTile item={found} side="found" fallback="Found report" />
      </div>
      <div className="spotlight-evidence">
        {(match.reasons || []).slice(0, 3).map((reason, reasonIndex) => <motion.span key={reason} initial={{ opacity: 0, x: -5 }} animate={{ opacity: 1, x: 0 }} transition={{ ...transition, delay: .12 + reasonIndex * .09 }}><i />{reason}</motion.span>)}
        {!match.reasons?.length && <span><i />No strong matching reasons recorded</span>}
      </div>
      <div className="spotlight-actions"><span><StatusPill value={match.verification_status || match.status} />{match.ambiguous && <em>Ambiguous candidate group</em>}</span><div>
        {isAdmin && match.status === 'potential' && <button className="outline-button" onClick={() => onVerify(match)}><ShieldCheck size={13} /> Start review</button>}
        <button className="button-primary small-button" onClick={onOpen}>Inspect evidence <ArrowRight size={14} /></button>
      </div></div>
    </article>
  );
}

function ItemTile({ item, side, fallback }) {
  const image = item?.image_url || item?.image_data_url;
  return <div className={`item-tile ${side}`}>
    <div className="item-tile-art">{image ? <img src={image} alt={item?.title || fallback} /> : <><PackageCheck size={23} /><span>PHOTO NOT SHARED</span></>}</div>
    <div className="item-tile-copy"><small>{side === 'lost' ? 'LOST REPORT' : 'FOUND REPORT'}</small><b>{item?.title || fallback}</b><span>{item?.location || 'Location unavailable'}</span></div>
  </div>;
}

function LocationSignal({ match, items, onOpen }) {
  const lost = match && items.find((item) => item.id === match.lost_item_id);
  const found = match && items.find((item) => item.id === match.found_item_id);
  const distance = match?.components?.distance_km;
  return (
    <section className="location-signal">
      <div className="location-heading"><div><span className="case-kicker">SPATIAL INTELLIGENCE</span><h2>Nearby signals</h2></div><MapPin size={16} /></div>
      <LocationMap matchId={match?.id} />
      {match && lost && found ? <>
        <div className="location-ends"><div><small>LAST SEEN</small><b>{lost.location || 'Not specified'}</b></div><span>→</span><div><small>FOUND NEAR</small><b>{found.location || 'Not specified'}</b></div></div>
        <div className="location-distance"><span>{distance == null ? 'Geographic distance unavailable' : `Approximately ${distance.toFixed(2)} km apart`}</span><StatusPill value={`${Math.round((match.components?.location || 0) * 100)}% signal`} /></div>
      </> : <EmptyState title="No location pair yet" text="Location comparisons appear alongside candidate matches." />}
      {match && <button className="text-button location-link" onClick={onOpen}>View location evidence <ArrowRight size={13} /></button>}
    </section>
  );
}

function LocationMap({ matchId }) {
  const container = useRef(null);
  const [locations, setLocations] = useState([]);
  const [coordinatesLoading, setCoordinatesLoading] = useState(false);
  const [mapStatus, setMapStatus] = useState('idle');

  useEffect(() => {
    let active = true;
    if (!MAPTILER_API_KEY || !matchId) {
      setLocations([]);
      setCoordinatesLoading(false);
      return () => { active = false; };
    }
    setCoordinatesLoading(true);
    request(`/api/matches/${encodeURIComponent(matchId)}/location`)
      .then((result) => {
        if (!active) return;
        const valid = (result.locations || []).filter((point) =>
          Number.isFinite(point.latitude) && Number.isFinite(point.longitude)
        );
        setLocations(valid);
      })
      .catch(() => {
        if (active) setLocations([]);
      })
      .finally(() => {
        if (active) setCoordinatesLoading(false);
      });
    return () => { active = false; };
  }, [matchId]);

  useEffect(() => {
    if (!MAPTILER_API_KEY || !locations.length || !container.current) {
      setMapStatus('fallback');
      return undefined;
    }
    setMapStatus('loading');
    const bounds = new LngLatBounds();
    locations.forEach((point) => bounds.extend([point.longitude, point.latitude]));
    const map = new MapLibreMap({
      container: container.current,
      style: `https://api.maptiler.com/maps/streets-v2/style.json?key=${encodeURIComponent(MAPTILER_API_KEY)}`,
      center: [locations[0].longitude, locations[0].latitude],
      zoom: locations.length > 1 ? 13 : 14,
      attributionControl: true,
      dragRotate: false,
      touchPitch: false,
    });
    let mapRemoved = false;
    const removeMap = () => {
      if (mapRemoved) return;
      mapRemoved = true;
      map.remove();
    };
    map.addControl(new NavigationControl({ showCompass: false }), 'top-right');
    map.on('load', () => {
      if (locations.length > 1) map.fitBounds(bounds, { padding: 38, maxZoom: 14, duration: 0 });
      setMapStatus('ready');
    });
    map.on('error', () => {
      setMapStatus('error');
      removeMap();
    });
    locations.forEach((point) => {
      const marker = document.createElement('span');
      marker.className = `maptiler-marker ${point.label === 'lost' ? 'lost-marker' : 'found-marker'}`;
      marker.setAttribute('role', 'img');
      marker.setAttribute('aria-label', `${point.label} report location, approximate`);
      new Marker({ element: marker, anchor: 'center' })
        .setLngLat([point.longitude, point.latitude])
        .addTo(map);
    });
    return removeMap;
  }, [locations]);

  if (MAPTILER_API_KEY && locations.length && mapStatus !== 'error') {
    return <div className="maptiler-wrap">
      <div className="maptiler-canvas" ref={container} role="application" aria-label="Interactive map with approximate lost and found report locations" />
      {mapStatus === 'loading' && <span className="maptiler-status" role="status">Loading MapTiler map…</span>}
      <small>MAPTILER · APPROXIMATE POSITIONS</small>
    </div>;
  }

  const caption = !MAPTILER_API_KEY
    ? 'SCHEMATIC · MAPTILER KEY NOT CONFIGURED'
    : coordinatesLoading
      ? 'LOADING APPROXIMATE POSITIONS'
      : 'SCHEMATIC · COORDINATES UNAVAILABLE';
  return <div className="schematic-map" aria-label="Schematic comparison of report locations, not a street map">
    <div className="map-grid" /><svg viewBox="0 0 300 116" aria-hidden="true"><path d="M37 78 C92 9, 176 115, 264 37" /></svg>
    <span className="map-node node-lost"><i /><b>A</b></span><span className="map-node node-found"><i /><b>B</b></span>
    <small>{caption}</small>
  </div>;
}

function Panel({ title, subtitle, action, children, className = '' }) {
  return <motion.section className={`panel ${className}`} initial={{ opacity: 0, y: 8 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: 0.08 }} transition={transition}><div className="panel-heading"><div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>{action}</div>{children}</motion.section>;
}

function AgentList({ agents }) {
  if (!agents.length) return <EmptyState title="Agent status unavailable" text="Could not load live provider readiness." />;
  return <div className="agent-list">{agents.map((agent, index) => (
    <motion.div className="agent-row" key={agent.name} initial={{ opacity: 0, x: -7 }} whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ ...transition, delay: Math.min(index * 0.035, 0.2) }}><span className="agent-orb"><Sparkles size={14} /></span><span className="agent-copy"><b>{agent.name}</b><small>{agent.provider}</small></span><StatusPill value={agent.status} /></motion.div>
  ))}</div>;
}

function StatusPill({ value }) {
  return <span className={`status-pill status-${String(value).replaceAll('_', '-')}`}><i />{String(value).replaceAll('_', ' ')}</span>;
}

function MatchList({ matches, items, onVerify }) {
  if (!matches.length) return <EmptyState title="No candidates yet" text="When reports share useful signals, the matching engine will list them here." />;
  return <div className="match-list">{matches.map((match) => {
    const lost = items.find((item) => item.id === match.lost_item_id);
    const found = items.find((item) => item.id === match.found_item_id);
    return <article className="match-row" key={match.id}>
      <div className="match-visual"><PackageCheck size={18} /></div>
      <div className="match-copy"><b>{lost?.title || 'Lost item'} <span>↔</span> {found?.title || 'Found item'}</b><small>{(match.reasons || []).slice(0, 2).join(' · ') || 'No strong reasons recorded'}</small><div className="match-meta"><StatusPill value={match.confidence_level || 'low'} /><span>{match.verification_status || match.status}</span>{match.ambiguous && <em>Ambiguous</em>}</div></div>
      <div className="match-score"><strong>{match.score}</strong><small>similarity</small></div>
      {match.status === 'potential' && onVerify && <button className="icon-button" aria-label="Start verification" title="Start verification" onClick={() => onVerify(match)}><ShieldCheck size={17} /></button>}
    </article>;
  })}</div>;
}

function EmptyState({ title, text, action }) {
  return <div className="empty-state"><span><FileSearch size={21} /></span><b>{title}</b><p>{text}</p>{action}</div>;
}

function Reports({ items, search, setSearch, onUpload, busy }) {
  return <>
    <PageHeading eyebrow="YOUR CASEFILE / REPORTS" title="Item reports" description="Review public report details and add an image for visual analysis." />
    <Panel title="Reports" subtitle={`${items.length} reports available`}>
      <div className="search-field"><Search size={16} /><input placeholder="Search reports" value={search} onChange={(event) => setSearch(event.target.value)} /></div>
      {!items.length ? <EmptyState title="No reports found" text="Create a report to get started." /> : <div className="report-table">{items.map((item) => (
        <div className="report-row" key={item.id}><span className={`type-icon ${item.type}`}><PackageCheck size={17} /></span><div className="report-copy"><b>{item.title}</b><small>{item.category} · <MapPin size={12} /> {item.location}</small></div><span className={`type-label ${item.type}`}>{item.type}</span><label className="outline-button upload-button">{busy ? 'Analyzing…' : 'Add image'}<input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={(event) => onUpload(item.id, event.target.files[0])} /></label></div>
      ))}</div>}
    </Panel>
  </>;
}

function ReportForm({ form, setForm, imageFile, imagePreview, dragging, setDragging, onImage, onSubmit, busy }) {
  function choose(event) { onImage(event.target.files?.[0]); }
  return <>
    <PageHeading eyebrow="NEW CASE / REPORT DETAILS" title="Start a case" description="Add useful public details and keep one or two distinctive clues private." />
    <form className="report-form panel" onSubmit={onSubmit}>
      <div className="form-type"><span>Report type</span><div>{['lost', 'found'].map((type) => <button key={type} type="button" className={form.type === type ? 'active' : ''} onClick={() => setForm({ ...form, type })}>{type === 'lost' ? 'I lost an item' : 'I found an item'}</button>)}</div></div>
      <div className="form-grid">
        <label>Item name<input required minLength="2" maxLength="100" placeholder="e.g. Blue canvas backpack" value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} /></label>
        <label>Category<input required maxLength="50" placeholder="Electronics, bags…" value={form.category} onChange={(event) => setForm({ ...form, category: event.target.value })} /></label>
        <label className="wide">Description<textarea required minLength="8" maxLength="2000" rows="4" placeholder="Describe visible details, wear, shape and material…" value={form.description} onChange={(event) => setForm({ ...form, description: event.target.value })} /></label>
        <label>Location<input required maxLength="180" placeholder="Building, station or area" value={form.location} onChange={(event) => setForm({ ...form, location: event.target.value })} /></label>
        <label>Date and time<input required type="datetime-local" value={form.occurred_at} onChange={(event) => setForm({ ...form, occurred_at: event.target.value })} /></label>
        <label>Latitude <small className="field-note">Optional; improves distance scoring</small><input type="number" step="any" min="-90" max="90" value={form.latitude} onChange={(event) => setForm({ ...form, latitude: event.target.value })} /></label>
        <label>Longitude <small className="field-note">Enter both coordinates together</small><input type="number" step="any" min="-180" max="180" value={form.longitude} onChange={(event) => setForm({ ...form, longitude: event.target.value })} /></label>
        <label className="wide private-field"><span><ShieldCheck size={15} /> Private verification clues</span><input placeholder="Only share clues an owner could know; separate with commas" value={form.private_attributes} onChange={(event) => setForm({ ...form, private_attributes: event.target.value })} /><small>Never add these clues to your public description.</small></label>
      </div>
      <div className={`drop-zone ${dragging ? 'dragging' : ''}`} onDragOver={(event) => { event.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={(event) => { event.preventDefault(); setDragging(false); onImage(event.dataTransfer.files[0]); }}>
        {imagePreview ? <img className="image-preview" src={imagePreview} alt="Selected item preview" /> : <span className="drop-icon"><UploadCloud size={21} /></span>}
        <div><b>{imageFile ? imageFile.name : 'Drop an item photo here'}</b><small>OpenCLIP visual matching · JPEG, PNG or WebP up to 5 MB</small></div>
        <label className="outline-button">{imageFile ? 'Change image' : 'Browse files'}<input type="file" accept="image/jpeg,image/png,image/webp" onChange={choose} /></label>
      </div>
      <div className="form-footer"><span><ShieldCheck size={15} /> Similarity helps prioritize review, never prove ownership.</span><button className="button-primary" disabled={busy}>{busy ? 'Analyzing report…' : 'Create report'} <ArrowRight size={16} /></button></div>
    </form>
  </>;
}

function MatchPage({ matches, items, user, onVerify, onNotify, onRecovery }) {
  return <>
    <PageHeading eyebrow="MATCH INTELLIGENCE / CASE PAIRS" title="Follow the evidence." description="Each connection compares the signals available across two reports. Missing inputs stay missing." action={<span className="queue-count"><b>{matches.length}</b> candidates</span>} />
    <div className="match-integrity-note"><ShieldCheck size={16} /><span>Similarity is a ranking signal—not a probability, proof of ownership, or a recovery decision.</span></div>
    {!matches.length ? <Panel><EmptyState title="No candidate matches" text="New reports are checked against the available report set." /></Panel> : <div className="match-queue">{matches.map((match, index) => {
      const lost = items.find((item) => item.id === match.lost_item_id);
      const found = items.find((item) => item.id === match.found_item_id);
      return <MatchCard key={match.id} match={match} lost={lost} found={found} user={user} index={index} onVerify={onVerify} onNotify={onNotify} onRecovery={onRecovery} />;
    })}</div>}
  </>;
}

function MatchCard({ match, lost, found, user, index, onVerify, onNotify, onRecovery }) {
  const components = match.components || {};
  const distance = components.distance_km;
  const delta = timeBetween(lost?.occurred_at, found?.occurred_at);
  const sharedImagePair = Boolean((lost?.image_url || lost?.image_data_url) && (found?.image_url || found?.image_data_url));
  return (
    <motion.article className="match-record" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ ...transition, delay: Math.min(index * 0.06, 0.3) }}>
      <header className="match-record-header">
        <div><span className="case-kicker">CASE {String(match.id).slice(0, 8).toUpperCase()} · CANDIDATE {String(index + 1).padStart(2, '0')}</span><h2>{lost?.title || 'Lost report'} <span>↔</span> {found?.title || 'Found report'}</h2></div>
        <div className="match-score-lockup"><motion.strong initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ ...transition, delay: 0.12 + Math.min(index * 0.04, 0.2) }}>{match.score}</motion.strong><span>SIMILARITY / 100</span></div>
      </header>
      <div className={`match-pair-stage ${sharedImagePair && components.visual != null ? 'visual-pair-ready' : ''}`}>
        <div className="match-pair">
          <ItemTile item={lost} side="lost" fallback="Lost report" />
          <div className="pair-connector match-connector"><span>↔</span><small>COMPARE</small></div>
          <ItemTile item={found} side="found" fallback="Found report" />
        </div>
        {sharedImagePair && components.visual != null && <span className="forensic-scanline" aria-hidden="true" />}
      </div>
      <div className="match-evidence-heading"><span>AVAILABLE SIGNALS</span><small>Weights renormalize when a signal is missing</small></div>
      <div className="match-signal-list">{['visual', 'description', 'location', 'time', 'category'].map((key) => (
        <div className="match-signal" key={key}>
          <span>{key === 'description' ? 'Semantic description' : key === 'visual' ? 'Visual similarity' : key === 'location' ? 'Location proximity' : key === 'time' ? 'Time proximity' : 'Category fit'}</span>
          <b>{components[key] == null ? 'Not available' : `${Math.round(components[key] * 100)}%`}</b>
          <i><motion.em initial={{ width: 0 }} animate={{ width: `${components[key] == null ? 0 : components[key] * 100}%` }} transition={{ ...transition, delay: 0.16 + index * 0.04 }} /></i>
        </div>
      ))}</div>
      <div className="attribute-evidence">
        <div><span className="case-kicker">ATTRIBUTE COMPARISON</span><b>{components.distinguishing_attributes == null ? 'No comparable public attributes' : `${Math.round(components.distinguishing_attributes * 100)}% attribute agreement`}</b><small>Only attributes returned by the match engine are shown. Private ownership clues are never displayed here.</small></div>
        <div className="public-descriptions"><p><small>LOST REPORT</small>{lost?.description || 'Description unavailable'}</p><p><small>FOUND REPORT</small>{found?.description || 'Description unavailable'}</p></div>
      </div>
      <div className="match-context">
        <div><small>LOCATION</small><b>{distance == null ? 'Distance not provided' : `~${distance.toFixed(2)} km apart`}</b><span>{lost?.location || 'Unknown'} → {found?.location || 'Unknown'}</span></div>
        <div><small>TIME BETWEEN REPORTS</small><b>{delta || 'Time not provided'}</b><span>{components.time == null ? 'No time signal' : `${Math.round(components.time * 100)}% proximity signal`}</span></div>
        <div><small>CATEGORY FIT</small><b>{lost?.category || 'Unknown'} / {found?.category || 'Unknown'}</b><span>{components.category == null ? 'Not evaluated' : `${Math.round(components.category * 100)}% compatibility`}</span></div>
      </div>
      <div className="match-reasons">
        <div><span className="case-kicker">WHY IT SURFACED</span>        {(match.reasons || []).length ? match.reasons.map((reason, reasonIndex) => <motion.span className="reason-line" key={reason} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ ...transition, delay: .1 + reasonIndex * .07 }}><i />{reason}</motion.span>) : <span className="reason-line muted"><i />No strong matching reasons recorded</span>}</div>
        {match.conflicting_attributes?.length > 0 && <div className="match-conflicts"><span className="case-kicker">CONFLICTS TO REVIEW</span>{match.conflicting_attributes.map((conflict) => <span className="conflict-line" key={conflict}>{conflict}</span>)}</div>}
      </div>
      <footer className="match-record-footer">
        <div className="match-statuses"><StatusPill value={match.confidence_level || 'low'} /><StatusPill value={match.verification_status || match.status} />{match.ambiguous && <span className="ambiguity-label">Near-tied candidates</span>}</div>
        <div className="match-actions">
          {match.status === 'potential' && user.role === 'admin' && <button className="outline-button" onClick={() => onVerify(match)}><ShieldCheck size={14} /> Start verification</button>}
          <button className="outline-button" onClick={() => onNotify(match.id)}><Bell size={14} /> Notify me</button>
          {['verification_pending', 'verified_pending_handover'].includes(match.status) && user.role === 'admin' && <button className="button-primary small-button" onClick={() => onRecovery(match)}>{match.status === 'verification_pending' ? 'Review evidence' : 'Confirm recovery'}</button>}
        </div>
      </footer>
    </motion.article>
  );
}

function timeBetween(first, second) {
  if (!first || !second) return null;
  const minutes = Math.round(Math.abs(new Date(first) - new Date(second)) / 60000);
  if (!Number.isFinite(minutes)) return null;
  if (minutes < 60) return `${minutes} minute${minutes === 1 ? '' : 's'}`;
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  return `${hours}h${remainder ? ` ${remainder}m` : ''}`;
}

function WorkflowMatches({ title, items, matches, onVerify, user }) {
  return <>
    <PageHeading eyebrow="TRUST AND SAFETY" title={title} description="Question generation and evaluation are evidence aids. Human reviewers remain responsible for every decision." />
    <Panel title="Verification cases" subtitle="Private clues are never returned by public report endpoints.">
      {!matches.length ? <EmptyState title="No verification cases" text="Potential matches will appear after a reviewer starts a verification session." /> : <MatchList matches={matches} items={items} onVerify={user.role === 'admin' ? onVerify : null} />}
    </Panel>
  </>;
}

function Recovery({ matches, items, user, onAdvance }) {
  const recoveries = matches.filter((match) => ['verification_pending', 'verified_pending_handover'].includes(match.status));
  const resolvedCases = matches.filter((match) => match.status === 'recovered');
  return <>
    <PageHeading eyebrow="CASE COORDINATION" title="Recovery tracking" description="Every handover is confirmed by an authorized human and recorded by the backend." />
    <Panel title="Active investigations" subtitle="Verified evidence can move to a human-confirmed handover.">
      {!recoveries.length ? <EmptyState title="No active recovery cases" text="Cases advance here after a reviewer begins verification." /> : <MatchList matches={recoveries} items={items} onVerify={null} />}
      {recoveries.map((match) => {
        const lost = items.find((item) => item.id === match.lost_item_id);
        return <div className="recovery-action" key={`action-${match.id}`}><span>{lost?.title || 'Case'} · {match.status.replaceAll('_', ' ')}</span>{user.role === 'admin' && <button className="outline-button" onClick={() => onAdvance(match)}>{match.status === 'verification_pending' ? 'Review evidence' : 'Confirm recovered'}</button>}</div>;
      })}
    </Panel>
    {resolvedCases.length > 0 && <section className="resolved-case-list">
      <div className="resolved-heading"><span className="case-kicker">BACKEND-CONFIRMED HANDOVERS</span><h2>Resolved with care.</h2></div>
      {resolvedCases.map((match) => {
        const lost = items.find((item) => item.id === match.lost_item_id);
        const found = items.find((item) => item.id === match.found_item_id);
        return <article className="resolved-case" key={match.id}>
          <div className="resolved-seal"><CheckCircle2 size={20} /><span>CASE<br />RESOLVED</span></div>
          <div><span className="case-kicker">HUMAN-CONFIRMED RECOVERY</span><h3>{lost?.title || found?.title || 'Recovered item'}</h3><p>An item has been successfully reunited with its rightful owner.</p><small>{lost?.location || found?.location || 'Location not provided'}</small></div>
        </article>;
      })}
    </section>}
  </>;
}

function Notifications({ entries }) {
  return <>
    <PageHeading eyebrow="YOUR CASEFILE / ALERTS" title="Notifications" description="Delivery status for emails sent to your signed-in account." />
    <Panel title="Delivery history" subtitle="Duplicate alerts are suppressed per account and match.">
      {!entries.length ? <EmptyState title="Nothing to notify you about" text="When you request an alert for a candidate, delivery status will be shown here." /> : <div className="report-table">{entries.map((entry) => <div className="report-row" key={entry.id}><span className="type-icon found"><Bell size={17} /></span><div className="report-copy"><b>Potential match update</b><small>Match {entry.match_id} · {entry.channel} · {entry.attempts} attempts</small></div><StatusPill value={entry.status} /></div>)}</div>}
    </Panel>
  </>;
}

function Analysis({ agents, matches, weights }) {
  const weightLabels = [
    ['Visual similarity', 'visual'],
    ['Description similarity', 'description'],
    ['Location', 'location'],
    ['Time proximity', 'time'],
    ['Category compatibility', 'category'],
  ];
  return <>
    <PageHeading eyebrow="MULTI-AGENT OPERATIONS" title="AI analysis" description="Live readiness and match evidence returned by the backend. Model similarity values are not calibrated probabilities." />
    <div className="analysis-grid"><Panel title="Specialist agents" subtitle="Configuration does not guarantee successful calls."><AgentList agents={agents} /></Panel><Panel title="Engine configuration" subtitle="Scoring weights and provider outputs from live backend settings.">
    <div className="weights-list">{weightLabels.map(([label, key]) => {
      const amount = Math.round((weights[key] || 0) * 100);
      return <div key={key}><span>{label}</span><b>{amount}%</b><i><em style={{ width: `${amount * 2}%` }} /></i></div>;
    })}</div>
      <p className="fine-print">Weights are configurable on the backend with MATCH_WEIGHTS. Missing vector signals are omitted and remaining weights are normalized per candidate.</p>
    </Panel></div>
    <Panel title="Latest candidate evidence"><MatchList matches={matches.slice(0, 5)} items={[]} onVerify={null} /></Panel>
  </>;
}

function Admin({ data }) {
  return <>
    <PageHeading eyebrow="ADMINISTRATION / OPERATIONS" title="Platform overview" description="Live aggregate counts from the authenticated administrative API." />
    {!data ? <Panel><EmptyState title="Admin data unavailable" text="The backend did not return administrative metrics." /></Panel> : <div className="metric-grid admin-metrics">
      <Metric label="Open reports" value={data.open_reports} icon={CircleUserRound} />
      <Metric label="Lost reports" value={data.lost_reports} icon={Search} />
      <Metric label="Found reports" value={data.found_reports} icon={Boxes} />
      <Metric label="Candidate matches" value={data.matches} icon={Sparkles} />
      <Metric label="Pending verification" value={data.pending_verification} icon={Clock3} />
      <Metric label="Recovered cases" value={data.recovered} icon={PackageCheck} />
    </div>}
  </>;
}

function Analytics({ data }) {
  const categories = data?.reports_by_category || [];
  const max = Math.max(1, ...categories.map((entry) => entry.count));
  return <>
    <PageHeading eyebrow="ADMINISTRATION / ANALYTICS" title="Recovery analytics" description="Counts are queried live from the backend; they are operational metrics, not model-quality estimates." />
    {!data ? <Panel><EmptyState title="Analytics unavailable" text="The analytics API did not return data." /></Panel> : <div className="analysis-grid">
      <Panel title="Reports by category" subtitle="Current report distribution.">
        {!categories.length ? <EmptyState title="No categorized reports" text="Categories appear as item reports are submitted." /> : <div className="bar-list">{categories.map((entry) => <div className="bar-row" key={entry.category}><span>{entry.category}</span><i><em style={{ width: `${entry.count / max * 100}%` }} /></i><b>{entry.count}</b></div>)}</div>}
      </Panel>
      <Panel title="Matches by workflow status" subtitle={`Vector search: ${data.agent_providers?.vector_search || 'unknown'}`}>
        {!data.matches_by_status?.length ? <EmptyState title="No match activity" text="Workflow counts will appear when matches are created." /> : <div className="agent-list">{data.matches_by_status.map((entry) => <div className="agent-row" key={entry.status}><span className="agent-orb"><Activity size={14} /></span><span className="agent-copy"><b>{entry.status.replaceAll('_', ' ')}</b></span><strong>{entry.count}</strong></div>)}</div>}
      </Panel>
    </div>}
  </>;
}

function Feature({ index, icon, title, text }) {
  return <motion.article className="feature-card" initial={{ opacity: 0, y: 12 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: 0.2 }} transition={{ ...transition, delay: Number(index) * 0.07 }} whileHover={{ y: -3 }}>
    <small>{index}</small><span>{icon}</span><b>{title}</b><p>{text}</p>
  </motion.article>;
}

createRoot(document.getElementById('root')).render(<MotionConfig reducedMotion="user"><App /></MotionConfig>);
