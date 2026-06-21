'use strict';

const API = window.location.hostname === 'localhost' ? 'http://localhost:8000' : window.location.origin;
const DEFAULT_CENTER = { lat: 37.5665, lng: 126.9780 };
const DEFAULT_ZOOM = 15;

let map, markers = [];
let salons = [];
let salonCache = new Map(); // id → salon, 드래그/줌해도 누적 유지
let activeSalonId = null;
let reportTargetId = null;
let searchCoord = null;
let lastFetchMs = 0;
let firstIdle = true;
let lastZoom = DEFAULT_ZOOM;
let activeTab = 'all';

const SERVICE_CATEGORIES = {
  cut:  { label: '커트', keywords: ['커트', '이발', '자르기', '트리밍'] },
  perm: { label: '펌',   keywords: ['펌', '웨이브', '볼륨', '매직', '디지털', '스트레이트'] },
  dye:  { label: '염색', keywords: ['염색', '탈색', '컬러', '하이라이트', '블리치', '색'] },
};

function getServicePrice(salon, tab) {
  if (tab === 'all') return salon.min_price;
  const keywords = SERVICE_CATEGORIES[tab]?.keywords || [];
  const matches = salon.prices.filter(p => keywords.some(kw => p.menu_name.includes(kw)));
  return matches.length ? Math.min(...matches.map(p => p.price)) : null;
}

function getAreaAverage(tab) {
  if (tab === 'all') return null;
  const prices = getVisibleSalons().map(s => getServicePrice(s, tab)).filter(p => p !== null);
  if (!prices.length) return null;
  return Math.round(prices.reduce((a, b) => a + b, 0) / prices.length);
}

// 현재 지도 화면(bounds) 안에 있는 미용실만 반환 — 줌/재검색해도 그 화면 범위로 목록 한정
function getVisibleSalons() {
  if (!map || !naver?.maps) return salons;
  const bounds = map.getBounds();
  return salons.filter(s => bounds.hasLatLng(new naver.maps.LatLng(s.lat, s.lng)));
}

function getTabPriceClass(price, tab, avg) {
  if (!price) return 'unknown';
  if (tab === 'all' || tab === 'cut') return getPriceClass(price);
  if (!avg) return 'unknown';
  const ratio = price / avg;
  if (ratio <= 0.82) return 'cheap';
  if (ratio <= 0.98) return 'mid';
  return 'high';
}

function getPriceDiffLabel(price, avg) {
  if (!price || !avg) return '';
  const diff = Math.round((1 - price / avg) * 100);
  if (diff >= 20) return `<span class="diff-badge diff-cheap">주변보다 ${diff}% 저렴</span>`;
  if (diff >= 10) return `<span class="diff-badge diff-mid">주변보다 ${diff}% 저렴</span>`;
  return '';
}

// ─── 전역 오류 캐처 (빨간 바로 표시) ────────────────────────────────────────
window.addEventListener('error', (e) => {
  const bar = document.createElement('div');
  bar.style.cssText = 'position:fixed;bottom:0;left:0;right:0;background:#c0392b;color:#fff;padding:10px 16px;z-index:99999;font-size:13px;font-family:monospace';
  bar.textContent = `[JS 오류] ${e.message}  (${e.filename?.split('/').pop()}:${e.lineno})`;
  document.body.appendChild(bar);
});

// ─── 초기화 ──────────────────────────────────────────────────────────────────

window.addEventListener('load', () => {
  if (typeof naver === 'undefined') {
    showMapError('naver 객체가 없습니다. 네이버 지도 스크립트 로드 실패.');
    return;
  }
  try {
    initMap();
    bindEvents();
  } catch (e) {
    showMapError(e.message);
  }
});

function showMapError(msg) {
  const el = document.getElementById('map');
  el.style.cssText = 'display:flex;align-items:center;justify-content:center;background:#fef2f2;color:#991b1b;font-size:14px;padding:20px;text-align:center';
  el.textContent = '지도 로드 실패: ' + msg;
}

function initMap() {
  map = new naver.maps.Map('map', {
    center: new naver.maps.LatLng(DEFAULT_CENTER.lat, DEFAULT_CENTER.lng),
    zoom: DEFAULT_ZOOM,
    mapTypeControl: false,
    zoomControl: window.innerWidth > 768,
  });

  // 초기 로드: 내 위치 우선, 거부 시 서울 기본값
  if (navigator.geolocation) {
    navigator.geolocation.getCurrentPosition(
      pos => {
        const { latitude: lat, longitude: lng } = pos.coords;
        map.setCenter(new naver.maps.LatLng(lat, lng));
        fetchSalons(lat, lng, 1000, true);
      },
      () => fetchSalons(DEFAULT_CENTER.lat, DEFAULT_CENTER.lng, 2000),
      { timeout: 6000, maximumAge: 60000 }
    );
  } else {
    fetchSalons(DEFAULT_CENTER.lat, DEFAULT_CENTER.lng, 2000);
  }

  // 드래그 끝나면 즉시 버튼 표시
  naver.maps.Event.addListener(map, 'dragend', () => {
    if (map.getZoom() >= 13) {
      document.getElementById('research-btn').classList.remove('hidden');
    }
  });

  // idle: 줌 변경 시 마커 재렌더링 + 버튼 표시 (검색/위치 직후 제외)
  naver.maps.Event.addListener(map, 'idle', () => {
    if (firstIdle) { firstIdle = false; return; }
    const zoom = map.getZoom();
    if (zoom !== lastZoom) {
      lastZoom = zoom;
      renderMarkers();
      if (Date.now() - lastFetchMs > 800 && zoom >= 13) {
        document.getElementById('research-btn').classList.remove('hidden');
      }
    }
  });
}

function radiusFromZoom(zoom) {
  if (zoom <= 12) return 5000;
  if (zoom === 13) return 3000;
  if (zoom === 14) return 2000;
  if (zoom === 15) return 1000;
  if (zoom === 16) return 500;
  return 300;
}

// ─── 이벤트 바인딩 ─────────────────────────────────────────────────────────────

function on(id, event, fn) {
  const el = document.getElementById(id);
  if (el) el.addEventListener(event, fn);
}

function bindEvents() {
  on('search-btn', 'click', onSearch);
  on('search-input', 'keydown', e => { if (e.key === 'Enter') onSearch(); });
  on('location-btn', 'click', onMyLocation);
  on('research-btn', 'click', onResearch);
  on('sort-select', 'change', renderAll);
  on('price-only-cb', 'change', renderAll);
  on('detail-close', 'click', closeDetail);
  on('report-cancel', 'click', closeReportModal);
  on('report-submit', 'click', submitReport);
  on('suggest-btn', 'click', openSuggestModal);
  on('suggest-cancel', 'click', closeSuggestModal);
  on('feedback-btn', 'click', openFeedbackModal);
  on('feedback-cancel', 'click', closeFeedbackModal);
  on('feedback-submit', 'click', submitFeedback);

  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      activeTab = btn.dataset.tab;
      renderAll();
    });
  });

  on('sidebar-handle', 'click', () => {
    const sidebar = document.querySelector('.sidebar');
    const label = document.querySelector('.handle-label');
    const collapsed = sidebar.classList.toggle('collapsed');
    label.textContent = collapsed ? '목록 펼치기' : '목록 접기';
  });

  // 가게 제보 이름 자동완성
  let _suggestTimer = null;
  const suggestNameEl = document.getElementById('suggest-name');
  if (suggestNameEl) {
    suggestNameEl.addEventListener('input', () => {
      clearTimeout(_suggestTimer);
      const val = suggestNameEl.value.trim();
      if (val.length < 2) { hideSuggestions(); return; }
      _suggestTimer = setTimeout(() => fetchSuggestions(val), 450);
    });
    // 포커스 잃으면 살짝 딜레이 후 닫기 (클릭 이벤트 먼저 처리되게)
    suggestNameEl.addEventListener('blur', () => setTimeout(hideSuggestions, 200));
  }

  on('suggest-submit', 'click', showSuggestConfirm);
  on('confirm-back', 'click', backToSuggestForm);
  on('confirm-final', 'click', submitSuggestion);
}

// ─── 검색 ────────────────────────────────────────────────────────────────────

async function onSearch() {
  const q = document.getElementById('search-input').value.trim();
  if (!q) return;

  // 백엔드 Geocoding 엔드포인트 사용 (naver.maps.Service 인증 불필요)
  try {
    const res = await fetch(`${API}/api/geocode?query=${encodeURIComponent(q)}`);
    const data = await res.json();
    if (!data.lat) { alert('주소를 찾을 수 없습니다. 다른 검색어를 시도해 보세요.'); return; }
    if (map && naver?.maps) {
      map.setCenter(new naver.maps.LatLng(data.lat, data.lng));
      map.setZoom(DEFAULT_ZOOM);
    }
    fetchSalons(data.lat, data.lng, 1000, true); // 검색 시 캐시 초기화
  } catch (e) {
    alert('검색 중 오류가 발생했습니다: ' + e.message);
  }
}

function onMyLocation() {
  if (!navigator.geolocation) { alert('이 브라우저는 위치 정보를 지원하지 않습니다.'); return; }
  navigator.geolocation.getCurrentPosition(
    pos => {
      const { latitude: lat, longitude: lng } = pos.coords;
      map.setCenter(new naver.maps.LatLng(lat, lng));
      map.setZoom(DEFAULT_ZOOM);
      fetchSalons(lat, lng, 1000, true); // 내 위치 이동 시 캐시 초기화
    },
    () => alert('위치 권한을 허용해 주세요.')
  );
}

// ─── API 호출 ─────────────────────────────────────────────────────────────────

function onResearch() {
  document.getElementById('research-btn').classList.add('hidden');
  const center = map.getCenter();
  const zoom = map.getZoom();
  fetchSalons(center.lat(), center.lng(), radiusFromZoom(zoom));
}

async function fetchSalons(lat, lng, radius = 1000, resetCache = false) {
  lastFetchMs = Date.now();
  document.getElementById('research-btn').classList.add('hidden');
  if (resetCache) salonCache.clear();
  showLoading(true);
  try {
    const res = await fetch(`${API}/api/salons?lat=${lat}&lng=${lng}&radius=${radius}`);
    if (!res.ok) throw new Error(`서버 오류 ${res.status}`);
    const fresh = await res.json();
    fresh.forEach(s => salonCache.set(s.id, s));
    salons = Array.from(salonCache.values());
    renderAll();
  } catch (e) {
    console.error(e);
    document.getElementById('result-count').textContent = '데이터를 불러오지 못했습니다';
  } finally {
    showLoading(false);
  }
}

async function fetchSalonDetail(id) {
  const res = await fetch(`${API}/api/salons/${id}`);
  if (!res.ok) throw new Error('상세 정보 로드 실패');
  return res.json();
}

// ─── 렌더링 ──────────────────────────────────────────────────────────────────

function renderAll() {
  renderList();
  renderMarkers();
}

function getSortedSalons() {
  const sort = document.getElementById('sort-select').value;
  const priceOnly = document.getElementById('price-only-cb').checked;

  let list = getVisibleSalons();
  if (priceOnly) list = list.filter(s => getServicePrice(s, activeTab) !== null);

  if (sort === 'price') {
    list.sort((a, b) => (getServicePrice(a, activeTab) ?? 999999) - (getServicePrice(b, activeTab) ?? 999999));
  } else if (sort === 'name') {
    list.sort((a, b) => a.name.localeCompare(b.name));
  }
  // distance: 이미 API에서 거리순으로 왔으므로 그대로

  return list;
}

function renderList() {
  const list = getSortedSalons();
  const avg = getAreaAverage(activeTab);
  const el = document.getElementById('salon-list');

  const tabLabel = activeTab === 'all' ? '미용실' : `${SERVICE_CATEGORIES[activeTab].label} 정보 미용실`;
  document.getElementById('result-count').textContent = `${tabLabel} ${list.length}곳 발견`;
  const avgEl = document.getElementById('avg-info');
  if (avg && activeTab !== 'all') {
    avgEl.textContent = `이 지역 평균 ${avg.toLocaleString()}원`;
    avgEl.style.display = '';
  } else {
    avgEl.textContent = '💡 성인 커트가 기준';
    avgEl.style.display = '';
  }

  if (!list.length) {
    const msg = activeTab === 'all'
      ? '이 지역에서 미용실을 찾을 수 없습니다.<br/>지도를 이동하거나 검색어를 바꿔보세요.'
      : `이 지역에서 ${SERVICE_CATEGORIES[activeTab].label} 가격 정보가 있는 미용실이 없습니다.<br/>가격을 직접 제보해 주세요!`;
    el.innerHTML = `<div class="empty-state"><div class="empty-icon">🪒</div><p>${msg}</p></div>`;
    return;
  }

  el.innerHTML = list.map((salon, i) => salonCardHTML(salon, i + 1, avg)).join('');

  el.querySelectorAll('.salon-card').forEach(card => {
    card.addEventListener('click', () => {
      const id = parseInt(card.dataset.id);
      openDetail(id);
      highlightCard(id);
      panToSalon(id);
    });
  });
}

function salonCardHTML(salon, rank, avg = null) {
  const servicePrice = getServicePrice(salon, activeTab);
  const priceClass = getTabPriceClass(servicePrice, activeTab, avg);
  const priceLabel = servicePrice ? `${servicePrice.toLocaleString()}원~` : '가격 미확인';
  const rankClass = rank <= 3 ? `rank-${rank}` : '';
  const diffLabel = activeTab !== 'all' ? getPriceDiffLabel(servicePrice, avg) : '';

  const menuChips = salon.prices.slice(0, 3).map(p =>
    `<span class="menu-chip">${p.menu_name} ${p.price.toLocaleString()}원</span>`
  ).join('');

  const status = salon.prices.length === 0
    ? '<span class="card-status">💬 가격을 제보해 주세요</span>'
    : '';

  return `
    <div class="salon-card${salon.id === activeSalonId ? ' active' : ''}" data-id="${salon.id}">
      <div class="card-top">
        <span class="card-rank ${rankClass}">#${rank}</span>
        <span class="card-name">${escHtml(salon.name)}</span>
        <span class="price-tag ${priceClass}">${priceLabel}</span>
      </div>
      ${diffLabel}
      <div class="card-address">📍 ${escHtml(salon.road_address || salon.address)}</div>
      ${salon.phone ? `<div class="card-phone">📞 ${escHtml(salon.phone)}</div>` : ''}
      ${menuChips ? `<div class="card-menus">${menuChips}</div>` : ''}
      ${status}
    </div>`;
}

// ─── 지도 마커 ────────────────────────────────────────────────────────────────

function renderMarkers() {
  markers.forEach(m => m.setMap(null));
  markers = [];
  if (!map || !naver?.maps) return;

  const zoom = map.getZoom();
  if (zoom <= 12) {
    renderClusterMarkers(zoom);
  } else {
    renderIndividualMarkers();
  }
}

function renderClusterMarkers(zoom) {
  const cellSize = zoom <= 9 ? 0.2 : zoom <= 10 ? 0.1 : zoom <= 11 ? 0.05 : 0.025;
  const clusters = new Map();

  salons.forEach(salon => {
    const ci = Math.floor(salon.lat / cellSize);
    const cj = Math.floor(salon.lng / cellSize);
    const key = `${ci},${cj}`;
    if (!clusters.has(key)) {
      clusters.set(key, { lat: (ci + 0.5) * cellSize, lng: (cj + 0.5) * cellSize, count: 0 });
    }
    clusters.get(key).count++;
  });

  clusters.forEach(({ lat, lng, count }) => {
    const size = count >= 100 ? 56 : count >= 30 ? 48 : count >= 10 ? 42 : 36;
    const fontSize = count >= 100 ? 12 : 14;
    const marker = new naver.maps.Marker({
      position: new naver.maps.LatLng(lat, lng),
      map,
      icon: {
        content: [
          `<div style="width:${size}px;height:${size}px;`,
          `background:#03c75a;border-radius:50%;`,
          `display:flex;align-items:center;justify-content:center;`,
          `color:#fff;font-weight:700;font-size:${fontSize}px;`,
          `border:3px solid #fff;`,
          `box-shadow:0 2px 8px rgba(0,0,0,.3);`,
          `cursor:pointer;font-family:sans-serif;">`,
          `${count}</div>`,
        ].join(''),
        anchor: new naver.maps.Point(size / 2, size / 2),
      },
    });
    naver.maps.Event.addListener(marker, 'click', () => {
      map.setCenter(new naver.maps.LatLng(lat, lng));
      map.setZoom(Math.min(zoom + 2, 14));
    });
    markers.push(marker);
  });
}

function renderIndividualMarkers() {
  const colorMap = { cheap: '#03c75a', mid: '#ff9500', high: '#ff3b30', unknown: '#8e8e93' };
  const avg = getAreaAverage(activeTab);

  salons.forEach(salon => {
    const servicePrice = getServicePrice(salon, activeTab);
    const priceClass = getTabPriceClass(servicePrice, activeTab, avg);
    const priceLabel = servicePrice ? `${servicePrice.toLocaleString()}원~` : '?';
    const bg = colorMap[priceClass] || colorMap.unknown;

    const marker = new naver.maps.Marker({
      position: new naver.maps.LatLng(salon.lat, salon.lng),
      map,
      icon: {
        content: [
          `<div style="`,
          `background:${bg};color:#fff;`,
          `border:2px solid #fff;border-radius:20px;`,
          `padding:4px 10px;font-size:12px;font-weight:700;`,
          `white-space:nowrap;cursor:pointer;`,
          `box-shadow:0 2px 6px rgba(0,0,0,.35);`,
          `font-family:sans-serif;line-height:1.4;`,
          `">&#9988; ${priceLabel}</div>`,
        ].join(''),
        anchor: new naver.maps.Point(40, 16),
      },
      title: salon.name,
    });

    naver.maps.Event.addListener(marker, 'click', () => {
      openDetail(salon.id);
      highlightCard(salon.id);
    });

    markers.push(marker);
  });
}

function panToSalon(id) {
  const salon = salons.find(s => s.id === id);
  if (salon) map.panTo(new naver.maps.LatLng(salon.lat, salon.lng));
}

// ─── 상세 패널 ────────────────────────────────────────────────────────────────

async function openDetail(id) {
  activeSalonId = id;
  highlightCard(id);

  const panel = document.getElementById('detail-panel');
  const content = document.getElementById('detail-content');
  panel.classList.remove('hidden');

  content.innerHTML = '<div class="empty-state"><div class="spinner"></div></div>';

  try {
    const salon = await fetchSalonDetail(id);
    content.innerHTML = detailHTML(salon);

    content.querySelector('.report-btn')?.addEventListener('click', () => openReportModal(salon));
  } catch {
    content.innerHTML = '<p style="padding:20px;color:#6b7280">불러오기 실패</p>';
  }
}

function detailHTML(salon) {
  const priceRows = salon.prices.map(p => `
    <tr>
      <td>${escHtml(p.menu_name)} <span class="source-tag source-${p.source}">${p.source === 'user' ? '제보' : '자동'}</span></td>
      <td>${p.price.toLocaleString()}원</td>
    </tr>`).join('');

  const priceSection = salon.prices.length
    ? `<table class="price-table">${priceRows}</table>`
    : `<div class="no-price-msg">💬 가격 정보가 없습니다<br/><small>직접 방문 후 제보해 주세요!</small></div>`;

  return `
    <div class="detail-name">${escHtml(salon.name)}</div>
    <div class="detail-address">📍 ${escHtml(salon.road_address || salon.address)}</div>
    ${salon.phone ? `<div class="detail-phone">📞 <a href="tel:${escHtml(salon.phone)}">${escHtml(salon.phone)}</a></div>` : ''}

    <div class="detail-section-title">성인 커트 가격</div>
    ${priceSection}

    <div class="detail-actions">
      <a href="${escHtml(salon.naver_url)}" target="_blank" rel="noopener" class="btn-secondary">네이버 지도 보기</a>
      <button class="btn-primary report-btn">가격 제보</button>
    </div>`;
}

function closeDetail() {
  document.getElementById('detail-panel').classList.add('hidden');
  activeSalonId = null;
  document.querySelectorAll('.salon-card.active').forEach(c => c.classList.remove('active'));
}

// ─── 가격 제보 모달 ────────────────────────────────────────────────────────────

function openReportModal(salon) {
  reportTargetId = salon.id;
  document.getElementById('report-salon-name').textContent = salon.name;
  document.getElementById('report-menu').value = '';
  document.getElementById('report-price').value = '';
  document.getElementById('report-modal').classList.remove('hidden');
}

function closeReportModal() {
  document.getElementById('report-modal').classList.add('hidden');
  reportTargetId = null;
}

async function submitReport() {
  if (!reportTargetId) return;
  const menuName = document.getElementById('report-menu').value.trim();
  const price = parseInt(document.getElementById('report-price').value);

  if (!menuName) { alert('메뉴명을 입력해 주세요.'); return; }
  if (!price || price < 3000 || price > 200000) { alert('올바른 가격을 입력해 주세요 (3,000~200,000원).'); return; }

  try {
    const res = await fetch(`${API}/api/salons/${reportTargetId}/prices`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ menu_name: menuName, price }),
    });
    const data = await res.json();
    if (!res.ok) { alert(data.detail || '제보 실패'); return; }
    alert(data.message);
    closeReportModal();
    // 상세 패널 갱신 + 목록 카드도 즉시 반영
    const updated = await fetchSalonDetail(reportTargetId);
    salonCache.set(updated.id, updated);
    salons = Array.from(salonCache.values());
    renderAll();
    openDetail(reportTargetId);
  } catch {
    alert('서버 오류가 발생했습니다.');
  }
}

// ─── 가게 제보 모달 ────────────────────────────────────────────────────────────

function openSuggestModal() {
  ['suggest-name','suggest-address','suggest-phone','suggest-note'].forEach(id => {
    document.getElementById(id).value = '';
  });
  document.getElementById('suggest-price').value = '';
  hideSuggestions();
  document.getElementById('suggest-form-view').classList.remove('hidden');
  document.getElementById('suggest-confirm-view').classList.add('hidden');
  document.getElementById('suggest-modal').classList.remove('hidden');
}

function closeSuggestModal() {
  document.getElementById('suggest-modal').classList.add('hidden');
  hideSuggestions();
}

// 이름 자동완성
async function fetchSuggestions(name) {
  try {
    const res = await fetch(`${API}/api/lookup?name=${encodeURIComponent(name)}`);
    const items = await res.json();
    renderSuggestions(items);
  } catch {
    hideSuggestions();
  }
}

function renderSuggestions(items) {
  const el = document.getElementById('name-suggestions');
  if (!items || !items.length) { hideSuggestions(); return; }
  el.innerHTML = items.map(item => `
    <div class="suggestion-item"
         data-name="${escHtml(item.name)}"
         data-address="${escHtml(item.address)}"
         data-phone="${escHtml(item.phone)}">
      <div class="suggestion-name">${escHtml(item.name)}</div>
      <div class="suggestion-addr">${escHtml(item.address)}</div>
    </div>`).join('');
  el.classList.remove('hidden');
  el.querySelectorAll('.suggestion-item').forEach(row => {
    row.addEventListener('click', () => {
      document.getElementById('suggest-name').value = row.dataset.name;
      document.getElementById('suggest-address').value = row.dataset.address;
      document.getElementById('suggest-phone').value = row.dataset.phone;
      hideSuggestions();
    });
  });
}

function hideSuggestions() {
  const el = document.getElementById('name-suggestions');
  if (el) el.classList.add('hidden');
}

// 다음 → 클릭 시 확인 화면으로
function showSuggestConfirm() {
  const name     = document.getElementById('suggest-name').value.trim();
  const address  = document.getElementById('suggest-address').value.trim();
  const phone    = document.getElementById('suggest-phone').value.trim();
  const priceVal = document.getElementById('suggest-price').value;
  const note     = document.getElementById('suggest-note').value.trim();
  const cut_price = priceVal ? parseInt(priceVal) : null;

  if (!name) { alert('가게명을 입력해 주세요.'); return; }
  if (!address) { alert('주소를 입력해 주세요.'); return; }
  if (cut_price && (cut_price < 3000 || cut_price > 200000)) {
    alert('올바른 가격을 입력해 주세요 (3,000~200,000원).'); return;
  }

  document.getElementById('confirm-name').textContent    = name;
  document.getElementById('confirm-address').textContent = address;
  document.getElementById('confirm-phone').textContent   = phone || '없음';
  document.getElementById('confirm-price').textContent   = cut_price ? `${cut_price.toLocaleString()}원` : '없음';
  document.getElementById('confirm-note').textContent    = note || '없음';

  document.getElementById('suggest-form-view').classList.add('hidden');
  document.getElementById('suggest-confirm-view').classList.remove('hidden');
}

function backToSuggestForm() {
  document.getElementById('suggest-form-view').classList.remove('hidden');
  document.getElementById('suggest-confirm-view').classList.add('hidden');
}

// 최종 제보 API 호출
async function submitSuggestion() {
  const name      = document.getElementById('suggest-name').value.trim();
  const address   = document.getElementById('suggest-address').value.trim();
  const phone     = document.getElementById('suggest-phone').value.trim();
  const priceVal  = document.getElementById('suggest-price').value;
  const note      = document.getElementById('suggest-note').value.trim();
  const cut_price = priceVal ? parseInt(priceVal) : null;

  const btn = document.getElementById('confirm-final');
  btn.disabled = true;
  btn.textContent = '제보 중…';
  try {
    const res = await fetch(`${API}/api/suggestions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, address, phone, cut_price, note }),
    });
    const data = await res.json();
    if (!res.ok) { alert(data.detail || '제보 실패'); return; }
    alert(data.message);
    closeSuggestModal();
    if (data.registered) {
      const center = map?.getCenter();
      const zoom = map?.getZoom() ?? DEFAULT_ZOOM;
      if (center) fetchSalons(center.lat(), center.lng(), radiusFromZoom(zoom), true); // 캐시 초기화 후 재검색
    }
  } catch {
    alert('서버 오류가 발생했습니다.');
  } finally {
    btn.disabled = false;
    btn.textContent = '제보하기';
  }
}

// ─── 피드백 모달 ──────────────────────────────────────────────────────────────

function openFeedbackModal() {
  document.getElementById('feedback-message').value = '';
  document.getElementById('feedback-contact').value = '';
  document.getElementById('feedback-modal').classList.remove('hidden');
}

function closeFeedbackModal() {
  document.getElementById('feedback-modal').classList.add('hidden');
}

async function submitFeedback() {
  const message = document.getElementById('feedback-message').value.trim();
  const contact = document.getElementById('feedback-contact').value.trim();
  if (!message) { alert('피드백 내용을 입력해 주세요.'); return; }

  const btn = document.getElementById('feedback-submit');
  btn.disabled = true;
  btn.textContent = '보내는 중…';
  try {
    const res = await fetch(`${API}/api/feedback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, contact }),
    });
    const data = await res.json();
    if (!res.ok) { alert(data.detail || '전송 실패'); return; }
    alert(data.message);
    closeFeedbackModal();
  } catch {
    alert('서버 오류가 발생했습니다.');
  } finally {
    btn.disabled = false;
    btn.textContent = '보내기';
  }
}

// ─── 유틸 ────────────────────────────────────────────────────────────────────

function getPriceClass(price) {
  if (!price) return 'unknown';
  if (price <= 8000) return 'cheap';
  if (price <= 15000) return 'mid';
  return 'high';
}

function highlightCard(id) {
  document.querySelectorAll('.salon-card').forEach(c => {
    c.classList.toggle('active', parseInt(c.dataset.id) === id);
  });
  const active = document.querySelector(`.salon-card[data-id="${id}"]`);
  active?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

function showLoading(show) {
  document.getElementById('loading-overlay').classList.toggle('hidden', !show);
}

function escHtml(str) {
  if (!str) return '';
  return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}
