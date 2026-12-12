import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../views/management/app.js', import.meta.url), 'utf8');
const markup = readFileSync(new URL('../views/management/index.html', import.meta.url), 'utf8');
const styles = readFileSync(new URL('../views/management/style.css', import.meta.url), 'utf8');
const controlsUrl = new URL('../views/management/controls.js', import.meta.url);
const controls = existsSync(controlsUrl) ? readFileSync(controlsUrl, 'utf8') : '';

class Element {
  value = '';
  textContent = '';
  children = [];
  disabled = false;
  hidden = false;
  classList = { toggle() {}, add() {}, remove() {} };
  set innerHTML(value) { this.html = value; this.children = []; this.value = ''; }
  get innerHTML() { return this.html || ''; }
  append(value) { this.children.push(value); }
  replaceChildren(...values) { this.children = values; }
  setAttribute(name, value) { this[name] = value; }
  addEventListener() {}
}

function setup(apiGet, apiPost = async () => ({}), options = {}) {
  const elements = new Map();
  const getElement = name => {
    if (!elements.has(name)) elements.set(name, new Element());
    return elements.get(name);
  };
  const window = { AstrBotPluginView: { ready: () => new Promise(() => {}), apiGet, apiPost }, localStorage: { getItem: () => null, setItem() {} } };
  if (options.withLocalStorage === false) delete window.localStorage;
  const document = { activeElement: null, body: { dataset: {} }, querySelector: getElement, createElement: () => new Element(), querySelectorAll: () => [], documentElement: { dataset: {} } };
  const sandbox = vm.createContext({
    window,
    document,
    console, Date, Map, Set,
  });
  vm.runInContext(source, sandbox);
  return { run: code => vm.runInContext(code, sandbox), element: getElement, document, expose: (name, value) => { sandbox[name] = value; } };
}

test('refreshing target list preserves the selected group', async () => {
  const app = setup(async () => ({ targets: [{ target_id: 'group:A', enabled: true }] }));
  app.element('#target').value = 'group:A';
  await app.run('loadTargets()');
  assert.equal(app.element('#target').value, 'group:A');
});

test('view switching exposes the active page without rebuilding its controls', () => {
  const app = setup(async () => ({}));
  app.run('showView("messages")');
  assert.equal(app.document.body.dataset.view, 'messages');
  assert.equal(app.element('#messages-view').hidden, false);
  assert.equal(app.element('#catalog-view').hidden, true);
  app.run('showView("settings")');
  assert.equal(app.document.body.dataset.view, 'settings');
  assert.equal(app.element('#settings-view').hidden, false);
  assert.equal(app.element('#messages-view').hidden, true);
});

test('a slower group A response cannot overwrite group B subscriptions', async () => {
  const pending = [];
  const app = setup((endpoint, params) => new Promise(resolve => pending.push({ params, resolve })));
  app.element('#target').value = 'group:A';
  const first = app.run('loadSubscriptions()');
  app.element('#target').value = 'group:B';
  const second = app.run('loadSubscriptions()');
  pending[1].resolve({ subscriptions: [{ anime_key: 'B', enabled: true }] });
  await second;
  pending[0].resolve({ subscriptions: [{ anime_key: 'A', enabled: true }] });
  await first;
  assert.equal(app.run('state.subscriptions.has("B")'), true);
  assert.equal(app.run('state.subscriptions.has("A")'), false);
});

test('saving cannot copy the loaded group subscriptions into a different target', async () => {
  let posts = 0;
  const app = setup(async endpoint => endpoint === 'subscriptions'
    ? { subscriptions: [{ anime_key: 'A', enabled: true, on_time: true }] }
    : { targets: [] }, async () => { posts++; return { saved: 1 }; });
  app.element('#target').value = 'group:A';
  await app.run('loadSubscriptions()');
  app.element('#target').value = 'group:B';
  await app.run('saveSubscriptions()');
  assert.equal(posts, 0);
});

test('subscription save failure keeps the loaded target and selected values', async () => {
  const app = setup(async endpoint => endpoint === 'subscriptions'
    ? { subscriptions: [{ anime_key: 'A', enabled: true, lead_minutes: 20, on_time: true }] }
    : {}, async () => { throw new Error('server rejected'); });
  app.element('#target').value = 'group:A';
  await app.run('loadSubscriptions()');
  await assert.doesNotReject(() => app.run('saveSubscriptions()'));
  assert.equal(app.run('state.subscriptionsTarget'), 'group:A');
  assert.equal(app.run('state.subscriptions.get("A").lead_minutes'), 20);
  assert.match(app.element('#save-status').textContent, /保存失败/);
});

test('reading subscriptions limits the visible catalog to checked items and can be toggled off', async () => {
  const app = setup(async endpoint => endpoint === 'subscriptions'
    ? { subscriptions: [{ anime_key: 'A', enabled: true }, { anime_key: 'B', enabled: false }] }
    : {});
  app.element('#target').value = 'group:A';
  await app.run('loadSubscriptions()');
  app.run('state.items = [{key:"A"}, {key:"B"}, {key:"C"}]');
  assert.equal(app.run('visibleCatalogItems().map(item => item.key).join(",")'), 'A');
  app.run('state.items = []');
  await app.run('loadSubscriptions()');
  assert.equal(app.run('state.showSubscribedOnly'), false);
  app.run('state.items = [{key:"A"}, {key:"B"}, {key:"C"}]');
  assert.equal(app.run('visibleCatalogItems().map(item => item.key).join(",")'), 'A,B,C');
});

test('card test choices show saved enabled subscriptions from the selected target across seasons', async () => {
  const app = setup(async (endpoint, params) => endpoint === 'subscriptions'
    ? {subscriptions: params.target_id === 'group:A' ? [{anime_key:'mine',enabled:true},{anime_key:'disabled',enabled:false}] : []}
    : {items:[{key:'other',title:'Other',item_type:'tv'}, {key:'mine',title:'Mine',item_type:'web',season:'2026-07'}, {key:'disabled',title:'Disabled',item_type:'tv'}]});
  app.element('#test-target').value = 'group:A';
  app.run('state.items = [{key:"other",title:"Other",item_type:"tv"}]');
  await app.run('loadTestItems()');
  assert.deepEqual(app.element('#test-item').children.map(option => option.value), ['mine']);
  assert.equal(app.element('#test-item').disabled, false);
  app.element('#test-target').value = 'group:empty';
  await app.run('loadTestItems()');
  assert.deepEqual(app.element('#test-item').children, []);
  assert.equal(app.element('#test-item').disabled, true);
});

test('a slow card test target response cannot restore choices from another group', async () => {
  const pending = [];
  const app = setup((endpoint, params) => endpoint === 'subscriptions'
    ? new Promise(resolve => pending.push({params,resolve}))
    : Promise.resolve({items:[{key:'a',title:'A',item_type:'tv'},{key:'b',title:'B',item_type:'tv'}]}));
  app.element('#test-target').value = 'group:A';
  const first = app.run('loadTestItems()');
  app.element('#test-target').value = 'group:B';
  const second = app.run('loadTestItems()');
  pending[1].resolve({subscriptions:[{anime_key:'b',enabled:true}]});
  await second;
  pending[0].resolve({subscriptions:[{anime_key:'a',enabled:true}]});
  await first;
  assert.deepEqual(app.element('#test-item').children.map(option => option.value), ['b']);
});

test('failed subscription loading keeps card test choices empty and prevents a send', async () => {
  let sent = 0;
  const app = setup(async () => { throw new Error('network unavailable'); }, async () => { sent++; });
  app.element('#test-target').value = 'group:A';
  await app.run('loadTestItems()');
  assert.equal(app.element('#test-item').disabled, true);
  assert.match(app.element('#test-push-status').textContent, /读取测试订阅失败/);
  await app.run('sendCardTest("reminder_card")');
  assert.equal(sent, 0);
});

test('both card test buttons submit the chosen subscribed anime', async () => {
  const posts = [];
  const app = setup(async () => ({}), async (endpoint, body) => { posts.push({endpoint,...body}); return {sent:true}; });
  app.element('#test-target').value = 'group:A';
  app.element('#test-item').value = 'mine';
  for (const kind of ['reminder_card', 'update_card']) await app.run(`sendCardTest("${kind}")`);
  assert.deepEqual(JSON.parse(JSON.stringify(posts)), [
    {endpoint:'test-push',target_id:'group:A',kind:'reminder_card',anime_key:'mine'},
    {endpoint:'test-push',target_id:'group:A',kind:'update_card',anime_key:'mine'},
  ]);
});

test('Monday 00:30 Japan displays Sunday 23:30 Beijing', () => {
  const app = setup(async () => ({}));
  const text = app.run('firstTime({schedules:[{weekday:1,hour:0,minute:30}]}, "Asia/Shanghai")');
  assert.match(text, /北京 周日 23:30/);
});

test('Japan display preference keeps the Japanese weekday and clock', () => {
  const app = setup(async () => ({}));
  const text = app.run('firstTime({schedules:[{weekday:1,hour:23,minute:0}]}, "Asia/Tokyo")');
  assert.match(text, /日本 周一 23:00/);
});

test('embedded management view works when sandbox blocks localStorage', () => {
  const app = setup(async () => ({}), async () => ({}), { withLocalStorage: false });
  assert.doesNotThrow(() => app.run('setTheme("dark")'));
  assert.equal(app.run('document.documentElement.dataset.theme'), 'dark');
});

test('year options omit invalid dates and include every catalog year', () => {
  const app = setup(async () => ({}));
  const values = app.run('periodOptions("movie", [{item_type:"movie",release_date:"2025-10-01"},{item_type:"movie",release_date:"2027-04-10"},{item_type:"ova",release_date:"None"}], new Date(2026,10,4)).map(option => option.value).join(",")');
  assert.equal(values, '2025,2026,2027');
});

test('TV and WEB filters use quarters while all types, OVA, and movies use years', () => {
  const app = setup(async () => ({}));
  assert.equal(app.run('catalogPeriodMode("tv")'), 'season');
  assert.equal(app.run('catalogPeriodMode("web")'), 'season');
  assert.equal(app.run('catalogPeriodMode("")'), 'broadcast');
  assert.equal(app.run('catalogPeriodMode("ova")'), 'year');
  assert.equal(app.run('catalogPeriodMode("movie")'), 'year');
});

test('all-types broadcast choices put the current season first and limit fetching scope', () => {
  const app = setup(async () => ({}));
  const options = app.run('periodOptions("", [], new Date(2026,10,4))');
  assert.equal(options.map(option => option.value).join(","), '2026-10,2026-01,2026-04,2026-07,2026-h1,2026-h2,2026-all');
  assert.equal(app.run('periodLabel("", "2026-10")'), '秋 · 10月');
  assert.equal(app.run('periodLabel("", "2026-all")'), '全年');
  assert.equal(app.run('periodsForSelection("", "2026-h1").join(",")'), '2026-01,2026-04');
});

test('weekday dropdown is removed but compact weekday buttons remain', () => {
  assert.doesNotMatch(markup, /id="weekday"/);
  assert.match(markup, /id="weekday-buttons"/);
  assert.match(markup, /data-weekday="1"[^>]*>一/);
  assert.match(markup, /data-weekday="7"[^>]*>日/);
  assert.match(markup, /id="adaptation-filter"/);
  assert.doesNotMatch(markup, /id="role-filter"|跨季续播/);
  assert.match(source, /syncWeekdayButtons/);
  assert.match(source, /state\.weekday/);
  assert.match(source, /#weekday-buttons \[data-weekday\]/);
});

test('adaptation type filter matches Bangumi-origin categories rather than season roles', () => {
  const app = setup(async () => ({}));
  assert.match(markup, />小说改</);
  assert.match(markup, />漫画改</);
  assert.match(markup, />游戏改</);
  assert.match(markup, />原创</);
  assert.match(source, /item\.adaptation_types\s*\|\|\s*\[\]/);
  assert.doesNotMatch(source, /item\.season_role !== role/);
  assert.match(source, /adaptationBadges/);
  assert.equal(app.run('matchesAdaptationType({genres:["轻小说改"]}, "novel")'), true);
  assert.equal(app.run('matchesAdaptationType({genres:["漫画改"]}, "novel")'), false);
});

test('early access type targets the next quarter and keeps only supported filters', () => {
  const app = setup(async () => ({}));
  assert.equal(app.run('catalogPeriodMode("preview")'), 'preview');
  assert.equal(app.run('nextSeason(new Date(2026, 6, 1))'), '2026-10');
  assert.equal(app.run('nextSeason(new Date(2026, 9, 1))'), '2027-01');
  assert.match(markup, /新番抢先看/);
  assert.match(source, /type === "preview"/);
});

test('early access mode keeps TV and WEB items instead of treating preview as an item type', () => {
  const app = setup(async () => ({}));
  assert.equal(app.run('matchesCatalogType("tv", "preview")'), true);
  assert.equal(app.run('matchesCatalogType("web", "preview")'), true);
  assert.equal(app.run('matchesCatalogType("tv", "tv")'), true);
  assert.equal(app.run('matchesCatalogType("web", "tv")'), false);
});

test('preview mode displays the low-source advisory', () => {
  const app = setup(async () => ({}));
  app.run('updatePreviewHint("preview")');
  assert.equal(app.element('#preview-hint').hidden, false);
  app.run('updatePreviewHint("tv")');
  assert.equal(app.element('#preview-hint').hidden, true);
  assert.match(markup, /id="preview-hint"[^>]*>数据源不足，请耐心等待/);
});

test('season choices show the previous, current, and next quarter without a duplicate masthead control', () => {
  const app = setup(async () => ({}));
  const values = app.run('seasonPeriodOptions(new Date(2026,10,4)).map(option => option.value).join(",")');
  assert.equal(values, '2026-10,2026-01,2026-04,2026-07');
  assert.doesNotMatch(markup, /id="season"/);
  assert.match(markup, /id="period"/);
});

test('all-types broadcast filter matches seasons and movie release months', () => {
  const app = setup(async () => ({}));
  assert.equal(app.run('matchesCatalogPeriod({item_type:"tv",season:"2026-10"}, "", "2026-10")'), true);
  assert.equal(app.run('matchesCatalogPeriod({item_type:"movie",release_date:"2026-10-01"}, "", "2026-10")'), true);
  assert.equal(app.run('matchesCatalogPeriod({item_type:"web",season:"2025-10"}, "", "2026-10")'), false);
});

test('broadcast quarter, half-year and whole-year include every movie release month', () => {
  const app = setup(async () => ({}));
  for (const period of ['2026-10', '2026-h2', '2026-all']) {
    for (const month of ['10', '11', '12']) {
      assert.equal(app.run(`matchesCatalogPeriod({item_type:"movie",release_date:"2026-${month}-15"}, "", "${period}")`), true);
    }
  }
  assert.equal(app.run('matchesCatalogPeriod({item_type:"movie",release_date:"2026-09-30"}, "", "2026-10")'), false);
  assert.equal(app.run('matchesCatalogPeriod({item_type:"movie",release_date:"2027-01-01"}, "", "2026-all")'), false);
});

test('movie period filtering uses the effective date from a manual override', () => {
  const app = setup(async () => ({}));
  assert.equal(app.run('matchesCatalogPeriod({item_type:"movie",release_date:"2026-12-20",release_at:"2027-01-05"}, "", "2027-01")'), true);
  assert.equal(app.run('matchesCatalogPeriod({item_type:"movie",release_date:"2026-12-20",release_at:"2027-01-05"}, "movie", "2026")'), false);
  assert.equal(app.run('periodOptions("movie", [{item_type:"movie",release_date:"2026-12-20",release_at:"2028-01-05"}]).some(option => option.value === "2028")'), true);
});

test('movie inspector displays the same effective release date as its card', () => {
  const app = setup(async () => ({}));
  const inspector = app.element('.glass-inspector');
  inspector.append = (...children) => inspector.children.push(...children);
  app.run('renderSessionInspector({key:"movie", title:"Movie", item_type:"movie", release_date:"2026-12-15", release_at:"2028-01-08"})');
  assert.equal(inspector.children.at(-1).textContent, '上映日期：2028-01-08');
});

test('weekday filtering follows Beijing and Japan display time including extended clocks', () => {
  const app = setup(async () => ({}));
  class CatalogElement extends Element {
    dataset = {};
    querySelector() { return new Element(); }
  }
  app.document.createElement = () => new CatalogElement();
  app.element('#type').value = 'tv';
  app.element('#period').value = '2026-10';
  app.run('state.items = [{key:"midnight",title:"Midnight",item_type:"tv",season:"2026-10",schedules:[{weekday:1,hour:0,minute:30}]}]; state.weekday = "7"; render()');
  assert.equal(app.element('#count').textContent, '1 部');
  app.run('state.preferences.display_timezone="Asia/Tokyo"; render()');
  assert.equal(app.element('#count').textContent, '0 部');
  app.run('state.weekday="1"; render()');
  assert.equal(app.element('#count').textContent, '1 部');
  app.run('state.items[0].schedules[0].hour=25; state.weekday="2"; render()');
  assert.equal(app.element('#count').textContent, '1 部');
});

test('saving and resetting a movie date immediately updates year choices and visible count', async () => {
  const app = setup(async () => ({}), async (_endpoint, body) => ({release_at: body.release_at}));
  class CatalogElement extends Element {
    dataset = {};
    querySelector() { return new Element(); }
  }
  app.document.createElement = () => new CatalogElement();
  app.element('#type').value = 'movie';
  app.run('state.items = [{key:"movie", title:"Movie", item_type:"movie", release_date:"2026-12-15"}]; configurePeriodControl(); render()');
  assert.equal(app.element('#count').textContent, '1 部');
  app.expose('testCard', {querySelector: () => ({value: '2028-01-08'})});
  await app.run('saveMovieRelease(state.items[0], testCard)');
  assert.equal(app.element('#count').textContent, '0 部');
  assert.ok(app.element('#period').children.some(option => option.value === '2028'));
  app.element('#period').value = '2028';
  app.run('render()');
  assert.equal(app.element('#count').textContent, '1 部');
  await app.run('resetMovieRelease(state.items[0], testCard)');
  assert.equal(app.element('#period').value, '2026');
  assert.equal(app.element('#count').textContent, '1 部');
  assert.ok(!app.element('#period').children.some(option => option.value === '2028'));
});

test('year catalog queries load all cached seasons for client-side year filtering', async () => {
  const calls = [];
  const app = setup(async (endpoint, params) => {
    calls.push({ endpoint, params });
    return { items: [], count: 0, updated_at: "" };
  });
  app.element('#type').value = 'movie';
  app.element('#period').value = '2026';
  await app.run('configurePeriodControl(); loadItems(false)');
  assert.equal(calls[0].params.season, 'all');
});

test('TV season catalog query requests only the selected quarter', async () => {
  const calls = [];
  const app = setup(async (endpoint, params) => {
    calls.push({ endpoint, params });
    return { items: [], count: 0, updated_at: "" };
  });
  app.element('#type').value = 'tv';
  app.element('#period').value = '2026-07';
  await app.run('configurePeriodControl(); document.querySelector("#period").value="2026-07"; loadItems(false)');
  assert.equal(calls[0].params.season, '2026-07');
});

test('preview selection refreshes the next quarter before reading its catalog', async () => {
  const calls = [];
  const app = setup(async (endpoint, params) => {
    calls.push({kind: 'get', endpoint, params});
    return {items: [], count: 0, updated_at: ""};
  }, async (endpoint, payload) => {
    calls.push({kind: 'post', endpoint, payload});
    return {};
  });
  app.element('#type').value = 'preview';
  await app.run('configurePeriodControl(); loadItems(true)');
  assert.equal(calls.find(call => call.kind === 'post').endpoint, 'refresh');
  assert.equal(calls.find(call => call.kind === 'post').payload.seasons.join(','), '2027-01');
  assert.match(source, /loadItems\(type === "preview"\)/);
});

test('filters use explicit persistent labels separate from selected values', () => {
  assert.match(markup, /class="filter-label" id="region-label">地区/);
  assert.match(markup, /class="filter-label" id="period-label">上映年份/);
});

test('settings page exposes whitelist, test-push, and remote WebUI status', () => {
  assert.match(markup, /id="show-settings"/);
  assert.match(markup, /id="save-whitelist"/);
  assert.match(markup, /id="test-push"/);
  assert.match(markup, /id="remote-webui-status"/);
  assert.match(markup, /id="umo-target"/);
  assert.match(markup, /id="schedule-source"/);
  assert.match(markup, /id="display-timezone"/);
  assert.match(markup, /id="test-reminder-card"/);
  assert.match(markup, /id="test-update-card"/);
  assert.match(markup, /id="test-daily-table"/);
  assert.match(markup, /id="test-weekly-table"/);
  assert.match(source, /sendTableTest/);
  assert.match(markup, /id="toggle-theme"/);
  assert.match(markup, /id="exclude-r18"/);
  assert.match(markup, /排除 R18/);
  assert.match(source, /removeWhitelist/);
  assert.match(source, /class="button button-quiet remove-whitelist"/);
});

test('production layout has Glass+ library, session, settings, and message regions', () => {
  assert.match(source, /function setupGlassLayout\(\)/);
  assert.match(markup, /class="glass-session-side r5-session-side"/);
  assert.match(markup, /class="glass-settings-shell r5-settings-shell"/);
  assert.match(markup, /class="glass-message-layout r5-message-layout"/);
  assert.doesNotMatch(source, /PREVIEW_DATA|previewState|PREVIEW_INITIAL_THEME|PREVIEW_VIEW/);
  assert.match(styles, /\.r5-library-layout/);
  assert.match(styles, /\.r5-session-side/);
  assert.match(styles, /\.r5-settings-shell/);
  assert.match(styles, /\.r5-message-layout/);
});

test('settings page exposes disabled daily and weekly subscription table schedules at midnight', () => {
  assert.match(markup, /id="daily-table-enabled"/);
  assert.match(markup, /id="daily-table-time"[^>]*value="00:00"/);
  assert.match(markup, /id="weekly-table-enabled"/);
  assert.match(markup, /id="weekly-table-time"[^>]*value="00:00"/);
  assert.match(source, /daily_table_enabled/);
  assert.match(source, /weekly_table_time/);
});

test('settings page exposes editable text templates and text/card mode', () => {
  assert.match(markup, /id="push-mode"/);
  assert.match(markup, /id="show-messages"[^>]*>[\s\S]*消息文本</);
  assert.match(markup, /id="messages-view"/);
  assert.match(markup, /id="save-message-templates"/);
  assert.doesNotMatch(markup, /id="message-templates"[\s\S]*id="test-push"/);
  assert.match(source, /renderTemplateEditors/);
  assert.match(source, /collectTemplateValues/);
  assert.match(source, /insertTemplateVariable/);
  assert.match(source, /saveMessageTemplates/);
  assert.match(styles, /\.message-template-list/);
  assert.match(styles, /\.message-template-card textarea/);
});

test('card style and image theme save and reload independently from WebUI theme', async () => {
  let saved;
  const app = setup(async () => ({}), async (endpoint, values) => {
    assert.equal(endpoint, 'preferences');
    saved = values;
    return {preferences: values};
  });
  app.element('#card-style').value = 'poster';
  app.element('#card-theme').value = 'light';
  app.document.documentElement.dataset.theme = 'dark';
  await app.run('savePreferences()');
  assert.equal(saved.card_style, 'poster');
  assert.equal(saved.card_theme, 'light');
  app.element('#card-style').value = '';
  app.element('#card-theme').value = '';
  app.run('applyPreferences()');
  assert.equal(app.element('#card-style').value, 'poster');
  assert.equal(app.element('#card-theme').value, 'light');
  assert.equal(app.document.documentElement.dataset.theme, 'dark');
});

test('message template definitions retain accessible variable actions', () => {
  assert.match(source, /<details class="message-template-card">/);
  assert.match(source, /class="variable-chip"/);
  assert.match(source, /title=\"\$\{safe\(description\)\}\"/);
  assert.match(styles, /\.variable-chip/);
});

test('variable insertion replaces selection, inserts at caret, and appends without focus', async () => {
  class Textarea extends Element {
    value = 'alpha beta gamma';
    selectionStart = 6;
    selectionEnd = 10;
    focus() { this.focused = true; }
    setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
  }
  const app = setup(async () => ({}));
  const textarea = new Textarea();
  const container = app.element('#message-templates');
  container.querySelector = () => textarea;
  app.expose('textarea', textarea);
  app.run('CSS = {escape: value => value}');
  app.run('rememberTemplateSelection("help_english", textarea)');
  app.run('document.activeElement = null');
  await app.run('insertTemplateVariable("help_english", "{title}")');
  assert.equal(textarea.value, 'alpha {title} gamma');
  assert.equal(textarea.selectionStart, 13);

  textarea.value = 'first, second';
  textarea.selectionStart = 7;
  textarea.selectionEnd = 7;
  app.run('rememberTemplateSelection("help_english", textarea)');
  app.run('document.activeElement = null');
  await app.run('insertTemplateVariable("help_english", "{source}")');
  assert.equal(textarea.value, 'first, {source}second');

  textarea.value = 'append here';
  app.run('document.activeElement = null');
  await app.run('insertTemplateVariable("help_english", "{count}")');
  assert.equal(textarea.value, 'append here{count}');
});

test('R18 preference uses a styled yes-or-no select', () => {
  assert.match(markup, /id="exclude-r18"[^>]*>[\s\S]*>否</);
  assert.match(markup, /id="exclude-r18"[^>]*>[\s\S]*>是</);
  assert.doesNotMatch(markup, /id="exclude-r18"[^>]*type="checkbox"/);
});

test('catalog starts with the real search, filters, and session controls', () => {
  assert.match(markup, /class="catalog-command-row"/);
  assert.match(markup, /class="search"/);
  assert.match(markup, /class="target-row"/);
  assert.match(markup, /class="glass-library-layout r5-library-layout"/);
  assert.match(source, /renderSessionInspector/);
});

test('catalog actions use an in-flow session panel with compact status', () => {
  assert.match(markup, /id="save-status"/);
  assert.doesNotMatch(markup, /dismiss-status/);
  assert.doesNotMatch(styles, /\.catalog-command-row\{[^}]*position:fixed/);
  assert.match(styles, /\.status-inline\{/);
  assert.doesNotMatch(styles, /\.status-notice\{/);
});

test('catalog fetch status uses the dedicated Glass+ status host', () => {
  assert.match(markup, /class="r5-status-host glass-status-host"/);
  assert.match(styles, /\.r5-status-host:has\(#save-status\[hidden\]\)\{display:none\}/);
  assert.match(markup, /class="status-inline"[^>]*id="save-status"/);
});

test('calendar month navigation restores focus after rerendering month buttons', () => {
  assert.match(controls, /function renderCalendar\(control, restoreFocus = ""\)/);
  assert.match(controls, /renderCalendar\(control, "previous"\)/);
  assert.match(controls, /renderCalendar\(control, "next"\)/);
  assert.match(controls, /focus\(\{ preventScroll: true \}\)/);
});

test('empty future sources produce a compact fetch result instead of an error toast', () => {
  const app = setup(async () => ({}));
  const message = app.run('state.sources = {bangumi:{status:"ok",count:100}, bgmlist:{status:"empty"}, yuc:{status:"empty"}}; sourceFailureNotice()');
  assert.equal(message, '已获取番组；bgmlist暂无数据、yuc暂无数据');
});

test('source errors use readable Chinese explanations with months and HTTP codes', () => {
  const app = setup(async () => ({}));
  const cases = [
    ['部分月份获取失败：2027-11：HTTP 503', /2027年11月.*服务暂时不可用.*HTTP 503/],
    ['TimeoutError: request timeout', /请求超时/],
    ['ClientConnectorError: Cannot connect to host api.bgm.tv', /无法连接/],
    ['HTTP 429', /请求过于频繁.*HTTP 429/],
    ['HTTP 403', /拒绝访问.*HTTP 403/],
    ['ValueError: unrecognized payload', /获取来源数据时发生错误/],
  ];
  for (const [error, expected] of cases) {
    app.expose('sourceError', error);
    assert.match(app.run('sourceErrorDescription(sourceError)'), expected);
  }
});

test('Chinese source errors retain meaningful reasons and all failed months', () => {
  const app = setup(async () => ({}));
  assert.equal(app.run('sourceErrorDescription("来源返回的数据格式不正确")'), '来源返回的数据格式不正确');
  const error = '部分月份获取失败：2027-10：HTTP 503；2027-11：TimeoutError: timeout';
  app.expose('sourceError', error);
  const description = app.run('sourceErrorDescription(sourceError)');
  assert.match(description, /2027年10月、2027年11月/);
  assert.match(description, /请求超时/);
  assert.match(description, /HTTP 503/);
});

test('catalog fetch action is labelled as getting the schedule', () => {
  assert.match(markup, /id="refresh"[^>]*>获取番组</);
  assert.doesNotMatch(markup, /id="refresh"[^>]*>刷新番组</);
});

test('catalog navigation and headings use subscription wording and settings owns push tests', () => {
  assert.match(markup, /id="show-catalog"[^>]*>[\s\S]*动画订阅</);
  assert.match(markup, /id="show-settings"[^>]*>[\s\S]*设置</);
  assert.match(markup, /<h2>作品片库<\/h2>/);
  assert.doesNotMatch(markup, /季度片单|设置与推送测试/);
  assert.doesNotMatch(markup, /class="section-index"/);
});

test('management UI loads custom controls and does not use native date inputs', () => {
  assert.match(markup, /src="\.\/controls\.js\?v=[\d.]+"/);
  assert.match(controls, /role", "listbox"|role="listbox"/);
  assert.match(controls, /ArrowDown/);
  assert.match(controls, /role", "dialog"|role="dialog"/);
  assert.doesNotMatch(source, /type="date"/);
  assert.match(styles, /\.select-popover/);
  assert.match(styles, /\.date-popover/);
  assert.match(controls, /positionPopover\(control\)/);
  assert.match(controls, /dataset\.placement\s*=\s*below < popupHeight \+ 8 && above > below \? "top" : "bottom"/);
  assert.match(styles, /\.select-popover\[data-placement=top\]/);
  assert.match(styles, /\.date-popover\[data-placement=top\]/);
  assert.match(styles, /\.date-popover\[data-align=right\]/);
});

test('YUC remains available in source filter even when the current items lack it', () => {
  const app = setup(async () => ({}));
  app.run('state.items = []; state.sources = {bangumi: {status:"ok"}}; sourceChoices()');
  assert.equal(app.element('#source').children.some(option => option.value === 'yuc'), true);
});

test('catalog cards make Bangumi covers links and let other card areas toggle selection', () => {
  assert.match(source, /class="cover-link"/);
  assert.match(source, /event\.target\.closest\("a, input, button, select, label, details"\)/);
  assert.match(source, /updateSelected\(\)/);
});
