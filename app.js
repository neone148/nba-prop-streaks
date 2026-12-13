const DATA_URL = 'data/latest.json';
const MIN_ODDS = 1.20;
const MIN_STREAK = 8;
let snapshot = null;
let activeMarket = 'all';

const $ = (id) => document.getElementById(id);
const fmt = (value, digits = 1) => Number(value).toFixed(digits);
const safe = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

async function loadData() {
  const button = $('reloadButton');
  button.disabled = true;
  button.innerHTML = '<span aria-hidden="true">↻</span> Loading…';
  try {
    const response = await fetch(`${DATA_URL}?t=${Date.now()}`, { cache: 'no-store' });
    if (!response.ok) throw new Error(`Data file returned ${response.status}`);
    snapshot = await response.json();
    render();
  } catch (error) {
    $('statusDot').className = 'status-dot error';
    $('statusText').textContent = 'Could not load the published data snapshot';
    $('emptyTitle').textContent = 'Data snapshot unavailable';
    $('emptyDescription').textContent = `${error.message}. Check that data/latest.json is published with the site.`;
    $('emptyState').hidden = false;
    $('teamBoard').innerHTML = '';
  } finally {
    button.disabled = false;
    button.innerHTML = '<span aria-hidden="true">↻</span> Reload data';
  }
}

function render() {
  const props = Array.isArray(snapshot?.props) ? snapshot.props : [];
  const validProps = props.filter(p => Number(p.streak) >= MIN_STREAK && Number(p.odds_decimal) >= MIN_ODDS);
  const uniquePlayers = new Set(validProps.map(p => p.player_id || p.player_name)).size;
  const longest = validProps.reduce((m,p) => Math.max(m, Number(p.streak) || 0), 0);
  $('propCount').textContent = validProps.length;
  $('playerCount').textContent = uniquePlayers;
  $('longestStreak').textContent = longest ? `${longest}G` : '—';
  $('gameCount').textContent = Array.isArray(snapshot?.games) ? snapshot.games.length : '—';
  $('slateDate').textContent = snapshot?.slate_date ? new Date(`${snapshot.slate_date}T12:00:00+08:00`).toLocaleDateString('en-PH',{weekday:'short',month:'short',day:'numeric'}) : 'Philippine local date';
  $('allTabCount').textContent = validProps.length;

  const generated = snapshot?.generated_at ? new Date(snapshot.generated_at) : null;
  const hasData = Boolean(generated && !Number.isNaN(generated.getTime()));
  const dot = $('statusDot');
  dot.className = 'status-dot' + (snapshot?.status === 'error' ? ' error' : snapshot?.status === 'needs_api_key' || !hasData ? ' stale' : '');
  if (snapshot?.status === 'needs_api_key') {
    $('statusText').textContent = 'Waiting for API key — setup required';
  } else if (snapshot?.status === 'error') {
    $('statusText').textContent = 'Last refresh encountered an error';
  } else if (snapshot?.status === 'partial') {
    dot.className = 'status-dot stale';
    $('statusText').textContent = 'Partial refresh — some feed lookups failed';
  } else if (hasData) {
    $('statusText').textContent = `${validProps.length} props meet the filters`;
  } else {
    $('statusText').textContent = 'No published refresh yet';
  }
  $('updatedAt').textContent = hasData ? `UPDATED ${generated.toLocaleString('en-PH',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Manila'})} PHT` : 'No snapshot loaded';
  $('emptyDescription').textContent = snapshot?.message || 'Once the data feed is connected and the daily refresh runs, qualifying props will appear here.';

  const teams = [...new Set(validProps.map(p => p.team_abbreviation || 'UNK'))].sort();
  const teamSelect = $('teamSelect');
  const oldTeam = teamSelect.value;
  teamSelect.innerHTML = '<option value="all">All teams</option>' + teams.map(t => `<option value="${safe(t)}">${safe(t)}</option>`).join('');
  if (teams.includes(oldTeam)) teamSelect.value = oldTeam;
  drawBoard(validProps);
}

function filteredProps(props) {
  const query = $('searchInput').value.trim().toLowerCase();
  const team = $('teamSelect').value;
  return props.filter(p => {
    const market = String(p.prop_type || '').toLowerCase();
    const matchesMarket = activeMarket === 'all' || market === activeMarket;
    const matchesTeam = team === 'all' || p.team_abbreviation === team;
    const haystack = `${p.player_name} ${p.team_name} ${p.team_abbreviation} ${p.matchup || ''} ${p.opponent_abbreviation || ''}`.toLowerCase();
    return matchesMarket && matchesTeam && haystack.includes(query);
  }).sort((a,b) => Number(b.streak)-Number(a.streak) || Number(b.odds_decimal)-Number(a.odds_decimal) || a.player_name.localeCompare(b.player_name));
}

function drawBoard(allProps) {
  const props = filteredProps(allProps);
  $('resultsLabel').textContent = `Showing ${props.length} of ${allProps.length} qualifying props`;
  const grouped = new Map();
  props.forEach(p => {
    const key = p.team_abbreviation || 'UNK';
    if (!grouped.has(key)) grouped.set(key, []);
    grouped.get(key).push(p);
  });
  const html = [...grouped.entries()].map(([abbr, rows]) => {
    const first = rows[0];
    const teamTitle = first.team_name || abbr;
    const cards = rows.map(p => {
      const type = String(p.prop_type || '').toLowerCase();
      const avgLabel = type === 'points' ? 'PTS / GM' : type === 'rebounds' ? 'REB / GM' : 'AST / GM';
      const avg = Number(p.last_30_average);
      const average = Number.isFinite(avg) ? fmt(avg) : '—';
      const injury = p.injury_status && !['active','available',''].includes(String(p.injury_status).toLowerCase()) ? `<span class="injury-tag">${safe(p.injury_status)}</span>` : '';
      const matchup = p.matchup ? safe(p.matchup) : (p.opponent_abbreviation ? `vs ${safe(p.opponent_abbreviation)}` : 'Today');
      return `<div class="prop-row">
        <div class="player-block"><div class="player-name">${safe(p.player_name)}${injury}</div><div class="player-meta">${matchup}</div></div>
        <div class="prop-market"><span class="prop-type ${safe(type)}">${safe(type.toUpperCase())}</span><span class="prop-line">${safe(p.line_label)}</span></div>
        <div class="streak-cell"><span class="streak-value">${safe(p.streak)} straight</span><span class="cell-label">HIT STREAK</span></div>
        <div class="average-cell"><span class="average-value">${average}</span><span class="cell-label">${avgLabel} · ${safe(p.games_in_window)} GP</span></div>
        <div class="odds-cell"><span class="odds-value">${fmt(p.odds_decimal,2)}</span><span class="odds-book">${safe(p.vendor || 'Book n/a')}</span></div>
      </div>`;
    }).join('');
    const gameLabel = first.matchup || (first.opponent_abbreviation ? `vs ${first.opponent_abbreviation}` : 'Today');
    return `<article class="team-card"><div class="team-head"><div class="team-identity"><div class="team-abbr">${safe(abbr)}</div><div><div class="team-name">${safe(teamTitle)}</div><div class="team-game">${safe(gameLabel)}</div></div></div><div class="team-count">${rows.length} PROP${rows.length===1?'':'S'}</div></div>${cards}</article>`;
  }).join('');
  $('teamBoard').innerHTML = html;
  $('teamBoard').hidden = props.length === 0;
  $('emptyState').hidden = props.length !== 0;
  if (!props.length && allProps.length) {
    $('emptyTitle').textContent = 'No props match these filters';
    $('emptyDescription').textContent = 'Try another market, team, or search term.';
  } else if (!props.length) {
    $('emptyTitle').textContent = snapshot?.status === 'needs_api_key' ? 'Connect the live data feed' : 'No qualifying props yet';
  }
}

document.querySelectorAll('.market-tab').forEach(button => button.addEventListener('click', () => {
  document.querySelectorAll('.market-tab').forEach(b => b.classList.remove('active'));
  button.classList.add('active');
  activeMarket = button.dataset.market;
  if (snapshot) drawBoard((snapshot.props || []).filter(p => Number(p.streak) >= MIN_STREAK && Number(p.odds_decimal) >= MIN_ODDS));
}));
$('searchInput').addEventListener('input', () => snapshot && drawBoard((snapshot.props || []).filter(p => Number(p.streak) >= MIN_STREAK && Number(p.odds_decimal) >= MIN_ODDS)));
$('teamSelect').addEventListener('change', () => snapshot && drawBoard((snapshot.props || []).filter(p => Number(p.streak) >= MIN_STREAK && Number(p.odds_decimal) >= MIN_ODDS)));
$('reloadButton').addEventListener('click', loadData);
loadData();
