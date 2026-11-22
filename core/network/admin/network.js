/* 公网/网关只读视图：所有页面共用同一套数据渲染，禁止任何保存或应用操作。 */
(function () {
  const view = document.body.dataset.view || 'public';
  const app = document.getElementById('app');
  const titles = {
    public: '公网访问',
    gateway: '网关总览',
    tls: 'TLS 证书',
    cert: '证书续期',
    esa: 'ESA 加速与缓存',
    firewall: '防火墙',
    dns: 'DNS / TLS 检查'
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function renderValue(value) {
    if (value === null || value === undefined) return '—';
    if (typeof value === 'boolean') return value ? '是' : '否';
    if (typeof value === 'object') return JSON.stringify(value, null, 2);
    return String(value);
  }

  function addCard(title, data) {
    const card = el('section', 'card');
    card.appendChild(el('h2', '', title));
    if (data && typeof data === 'object' && !Array.isArray(data)) {
      const table = el('table');
      Object.keys(data).forEach(key => {
        const tr = el('tr');
        tr.appendChild(el('td', '', key));
        const td = el('td');
        const value = data[key];
        if (value && typeof value === 'object') {
          const pre = el('pre', '', JSON.stringify(value, null, 2));
          td.appendChild(pre);
        } else {
          td.textContent = renderValue(value);
          if (key === 'ok') td.className = value ? 'status-ok' : 'status-bad';
        }
        tr.appendChild(td);
        table.appendChild(tr);
      });
      card.appendChild(table);
    } else if (Array.isArray(data)) {
      data.forEach(item => {
        if (item && typeof item === 'object') {
          card.appendChild(el('pre', '', JSON.stringify(item, null, 2)));
        } else {
          card.appendChild(el('pre', '', renderValue(item)));
        }
      });
    } else {
      card.appendChild(el('pre', '', renderValue(data)));
    }
    app.appendChild(card);
  }

  async function fetchJson(url) {
    const res = await fetch(url, { cache: 'no-store' });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.ok === false) {
      throw new Error(data.error || ('HTTP ' + res.status));
    }
    return data;
  }

  async function load() {
    app.textContent = '';
    const banner = el('div', 'banner',
      '只读视图：网页后台不能修改公网、证书或 ESA 配置。修改入口固定在服务器本机的“天枢 · 综合管理器”。');
    app.appendChild(banner);
    try {
      if (view === 'public') {
        const data = await fetchJson('/api/admin/network');
        addCard('公网配置', data.config);
        addCard('监听状态', data.listen);
        addCard('入口', { entry: data.entry, label: data.entry_label, public_url: data.public_url });
        addCard('本机地址', data.local);
      } else if (view === 'gateway') {
        const data = await fetchJson('/api/admin/network');
        addCard('网关入口', { entry: data.entry, label: data.entry_label });
        addCard('Provider 状态', (data.gateway && data.gateway.providers) || {});
      } else if (view === 'tls') {
        const data = await fetchJson('/api/admin/network');
        addCard('TLS 证书', data.tls || {});
      } else if (view === 'cert') {
        const data = await fetchJson('/api/admin/network/cert');
        addCard('续期状态', { status: data.status });
        addCard('续期配置（敏感字段已隐藏）', data.config);
      } else if (view === 'esa') {
        const data = await fetchJson('/api/admin/network/esa');
        addCard('ESA 配置（不含 AccessKey）', data.config);
      } else if (view === 'firewall') {
        const data = await fetchJson('/api/admin/network/firewall');
        addCard('防火墙规则计划（dry-run）', data.items);
      } else if (view === 'dns') {
        const data = await fetchJson('/api/admin/network/dns');
        addCard('检查目标', { host: data.host, port: data.port });
        addCard('检查结果', data.checks);
      }
      addCard('审计记录', await fetchJson('/api/admin/network').then(d => d.audit || []));
    } catch (error) {
      addCard('读取失败', { error: error.message || '未知错误' });
    }
  }

  document.title = (titles[view] || '公网') + ' · 中枢';
  const heading = document.getElementById('viewTitle');
  if (heading) heading.textContent = titles[view] || '公网';
  load();
})();
