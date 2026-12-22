/* Run in the official player_rank.html tab after reviewing this script.
 * Uses the website's existing IDE client and existing login session.
 * No credentials are read, logged or exported.
 */
(() => {
  if (!location.pathname.endsWith('/player_rank.html')) throw Error('Wrong page');
  if (window.pelCollection?.running) throw Error('Collection already running');
  const catalog = {
    source_url: location.href.split('?')[0],
    collected_at: new Date().toISOString(),
    events: JSON.parse(lts[0].data),
    teams: JSON.parse(lts[1].data),
    metrics: [...document.querySelectorAll('.datanav li[data-key]')].map(el => ({
      key: el.dataset.key,
      name: el.textContent.trim(),
      dimension: el.parentElement.parentElement.dataset.type,
      category: el.parentElement.dataset.type
    }))
  };
  const state = window.pelCollection = {
    catalog, tasks: [], pages: [], running: false, stop: false, current: null,
    started_at: new Date().toISOString(), errors: []
  };
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  let lastRequest = 0;
  async function request(parameters) {
    await pause(Math.max(0, 2300 - (Date.now() - lastRequest)));
    lastRequest = Date.now();
    return new Promise((resolve, reject) => {
      const timeout = setTimeout(() => reject(Error('Request timeout')), 45000);
      const done = response => {
        clearTimeout(timeout);
        if (Number(response.iRet) !== 0) {
          reject(Error('Official response code ' + response.iRet));
        } else {
          const data = response.data || response.jData;
          if (!data || (data.iRet !== undefined && Number(data.iRet) !== 0) || !Array.isArray(data.data)) {
            reject(Error('Invalid official data payload'));
          } else resolve(data);
        }
      };
      IDE.emit({
        actId: flow_139775.actId,
        token: flow_139775.token,
        loading: false,
        sData: {...parameters, iLeagues: 0, iTeams: 0},
        success: done,
        fail: response => { clearTimeout(timeout); reject(Error('Official failure ' + response.iRet)); }
      });
    });
  }
  window.pelProbe = async () => {
    const parameters = {sLeagueId: '2026PEL_S1', sSort: 'avg_kill_num',
      iPageSize: 200, iPageNum: 1, sTeamId: ''};
    const data = await request(parameters);
    state.probe = {parameters, data, collected_at: new Date().toISOString()};
    console.log('PEL_PROBE', JSON.stringify({rows: data.data.length, next: data.next,
      keys: Object.keys(data.data[0] || {}), catalogs: catalog.events.length,
      metrics: catalog.metrics.length, events: catalog.events}));
    return data.data.length;
  };
  window.pelExport = () => {
    const blob = new Blob([JSON.stringify(state)], {type: 'application/json'});
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'pel_collection_' + state.started_at.replace(/[:.]/g, '-') + '.json';
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    console.log('PEL_EXPORT', state.tasks.length, state.pages.length, blob.size);
  };
  window.pelRun = async (options = {}) => {
    if (state.running) throw Error('Already running');
    state.stop = false;
    state.running = true;
    const events = catalog.events.filter(e => e.league_type === 'PEL' && /PEL/i.test(e.league_id) && !/杯|测试|资格|全球|邀请/.test(e.league_name));
    const selected = options.events ? events.filter(e => options.events.includes(e.league_id)) : events;
    const metrics = options.metrics ? catalog.metrics.filter(m => options.metrics.includes(m.key)) : catalog.metrics;
    try {
      for (const event of selected) {
        for (const metric of metrics) {
          const taskKey = event.league_id + '/' + metric.key;
          if (state.tasks.some(t => t.task_key === taskKey && ['success','verified_empty'].includes(t.status))) continue;
          const task = {task_key: taskKey, event_id: event.league_id, metric: metric.key,
            status: 'running', page_count: 0, row_count: 0, started_at: new Date().toISOString()};
          state.tasks.push(task);
          state.current = taskKey;
          const seen = new Set();
          try {
            for (let page = 1; page <= 100; page++) {
              if (state.stop) throw Error('Stopped');
              const parameters = {sLeagueId: event.league_id, sSort: metric.key,
                iPageSize: options.pageSize || 200, iPageNum: page, sTeamId: ''};
              let data;
              for (let attempt = 0; attempt < 3; attempt++) {
                try { data = await request(parameters); break; }
                catch (error) {
                  if (/101/.test(error.message) || attempt === 2) throw error;
                  await pause(5000 * (attempt + 1));
                }
              }
              const fingerprint = JSON.stringify(data.data.map(row => [row.user_id, row.rank]));
              if (data.data.length && seen.has(fingerprint)) throw Error('Repeated page');
              seen.add(fingerprint);
              state.pages.push({task_key: taskKey, parameters, collected_at: new Date().toISOString(), data});
              task.page_count++;
              task.row_count += data.data.length;
              if (data.next === undefined) throw Error('Missing pagination next flag');
              if (Number(data.next) !== 1) {
                task.status = task.row_count ? 'success' : 'verified_empty';
                break;
              }
              if (!data.data.length || page === 100) throw Error('Pagination termination unresolved');
            }
          } catch (error) {
            task.status = 'failed'; task.error = error.message;
            state.errors.push({task_key: taskKey, error: error.message});
            if (/101|Stopped/.test(error.message)) state.stop = true;
          }
          task.finished_at = new Date().toISOString();
          console.log('PEL_PROGRESS', task.task_key, task.status, task.row_count,
            state.tasks.filter(t => t.status === 'success').length);
          if (state.stop) return;
        }
      }
    } finally {
      state.running = false;
      state.finished_at = new Date().toISOString();
      console.log('PEL_FINISHED', state.tasks.length, state.errors.length);
    }
  };
  console.log('PEL_READY', catalog.events.length, catalog.metrics.length);
})();
