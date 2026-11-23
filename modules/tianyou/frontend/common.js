(function () {
  'use strict';

  var API = '/api/v1/modules/tianyou';
  var KIND_LABELS = {
    welcome: '初次见面',
    game_reward: '游戏奖励',
    exchange: '道具兑换'
  };
  var ERROR_TEXT = {
    invalid_request: '输入不正确，请检查后重试',
    insufficient_coins: '金币不足',
    item_not_found: '道具不存在或已下架',
    already_owned: '已经拥有该道具',
    session_not_found: '对局不存在',
    session_finished: '本局已经结束',
    session_expired: '本局已过期，请重新开始',
    request_id_conflict: '请求编号已用于其他操作，请重新提交',
    game_disabled: '该玩法已关闭',
    too_many_sessions: '进行中的对局过多，请先完成或稍后再试',
    daily_play_limit: '今日游玩次数已用完',
    rate_limited: '操作太快了，请稍等片刻',
    game_not_found: '玩法不存在'
  };

  async function api(path, options) {
    var opts = Object.assign({ method: 'GET', headers: {} }, options || {});
    if (opts.body && typeof opts.body !== 'string') {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(opts.body);
    }
    var res;
    try {
      res = await fetch(API + path, Object.assign({
        credentials: 'same-origin',
        cache: 'no-store'
      }, opts));
    } catch (error) {
      throw new Error('网络连接失败，请稍后再试');
    }
    if (res.status === 401) {
      window.location.href = '/';
      throw new Error('请先登录');
    }
    var data = null;
    try {
      data = await res.json();
    } catch (error) {
      data = null;
    }
    if (!res.ok || !data || data.ok === false) {
      var err = new Error((data && data.error) || '请求失败');
      err.code = (data && data.code) || '';
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function requestId() {
    if (window.crypto && typeof window.crypto.randomUUID === 'function') {
      return window.crypto.randomUUID();
    }
    return 'ty-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 12);
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatCoins(value) {
    var number = Number(value || 0);
    if (!isFinite(number)) return '0';
    return number.toLocaleString('zh-CN');
  }

  function formatTime(ms) {
    var number = Number(ms || 0);
    if (!number) return '—';
    var date = new Date(number);
    function pad(value) { return String(value).padStart(2, '0'); }
    return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate())
      + ' ' + pad(date.getHours()) + ':' + pad(date.getMinutes());
  }

  function kindLabel(kind) {
    return KIND_LABELS[kind] || String(kind || '');
  }

  function errorText(error) {
    if (!error) return '请求失败';
    return ERROR_TEXT[error.code] || error.message || '请求失败';
  }

  function setText(id, text) {
    var node = document.getElementById(id);
    if (node) node.textContent = text == null ? '' : String(text);
  }

  function setBalance(coins) {
    setText('coinBalance', formatCoins(coins));
  }

  function showError(id, message) {
    var node = document.getElementById(id);
    if (!node) return;
    node.textContent = message || '';
    node.hidden = !message;
  }

  function percent(value, total) {
    var max = Number(total || 0);
    var current = Number(value || 0);
    if (max <= 0) return 0;
    return Math.max(0, Math.min(100, Math.round(current / max * 100)));
  }

  function make(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text != null) node.textContent = String(text);
    return node;
  }

  function setBusy(button, busy, busyText) {
    if (!button) return;
    if (busy) {
      button.dataset.label = button.textContent;
      button.textContent = busyText || '处理中…';
      button.disabled = true;
    } else {
      button.textContent = button.dataset.label || button.textContent;
      button.disabled = false;
    }
  }

  window.Tianyou = {
    API: API,
    api: api,
    requestId: requestId,
    escapeHtml: escapeHtml,
    formatCoins: formatCoins,
    formatTime: formatTime,
    kindLabel: kindLabel,
    errorText: errorText,
    setText: setText,
    setBalance: setBalance,
    showError: showError,
    percent: percent,
    make: make,
    setBusy: setBusy
  };
})();
