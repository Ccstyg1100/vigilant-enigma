const API = 'http://localhost:3000';

let mailboxes = [];
let currentIndex = -1;
let pollTimer = null;
let countdownTimer = null;
let startTimestamp = null;
const displayedMsgIds = new Set();

const $ = (id) => document.getElementById(id);

function getCurrentMailbox() {
  return currentIndex >= 0 ? mailboxes[currentIndex] : null;
}

function formatTime(iso) {
  if (!iso) return '--';
  const d = new Date(iso);
  return d.toLocaleString('zh-CN', { hour12: false });
}

function getCountdown(ms) {
  const h = Math.floor(ms / 3600000);
  const m = Math.floor((ms % 3600000) / 60000);
  const s = Math.floor((ms % 60000) / 1000);
  return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

function startCountdown() {
  if (countdownTimer) clearInterval(countdownTimer);
  if (!startTimestamp) return;
  countdownTimer = setInterval(() => {
    const elapsed = Date.now() - startTimestamp;
    const remaining = Math.max(0, 24 * 3600000 - elapsed);
    $('countdown').textContent = getCountdown(remaining);
    if (remaining <= 0) {
      clearInterval(countdownTimer);
      $('countdown').textContent = '已过期';
    }
  }, 1000);
}

function showLoading(show) {
  $('loadingBar').classList.toggle('active', show);
}

function setEmailAddress(addr) {
  $('emailAddress').value = addr;
}

function renderMailboxTabs() {
  const list = $('mailboxTabsList');
  list.innerHTML = '';
  mailboxes.forEach((mb, idx) => {
    const tab = document.createElement('div');
    tab.className = 'mailbox-tab' + (idx === currentIndex ? ' active' : '');
    tab.dataset.idx = idx;
    tab.innerHTML = `
      <span class="addr">${escapeHtml(mb.address)}</span>
      <span class="close">✕</span>
    `;
    tab.addEventListener('click', e => {
      if (e.target.classList.contains('close')) return;
      switchMailbox(idx);
    });
    tab.querySelector('.close').addEventListener('click', e => {
      e.stopPropagation();
      removeMailbox(idx);
    });
    list.appendChild(tab);
  });
  $('btnNewMailbox').disabled = mailboxes.length >= 5;
}

async function switchMailbox(idx) {
  if (idx === currentIndex) return;
  stopPolling();
  if (countdownTimer) { clearInterval(countdownTimer); countdownTimer = null; }

  currentIndex = idx;
  const mb = getCurrentMailbox();
  if (!mb) return;

  setEmailAddress(mb.address);
  startTimestamp = mb.createdAt;
  $('startTime').textContent = formatTime(new Date(mb.createdAt).toISOString());
  $('msgCount').textContent = '0';
  $('badgeCount').textContent = '0';
  displayedMsgIds.clear();
  $('msgBody').innerHTML = '';
  $('emptyState').style.display = 'block';

  startCountdown();
  startPolling();
  renderMailboxTabs();
}

async function addNewMailbox(customAddress) {
  if (mailboxes.length >= 5) {
    alert('最多创建 5 个邮箱');
    return;
  }
  const mb = await createEmail(customAddress);
  mailboxes.push(mb);
  renderMailboxTabs();
  switchMailbox(mailboxes.length - 1);
}

function removeMailbox(idx) {
  if (mailboxes.length <= 1) {
    alert('至少保留一个邮箱');
    return;
  }
  const wasActive = idx === currentIndex;
  mailboxes.splice(idx, 1);
  if (wasActive) {
    switchMailbox(0);
  } else if (idx < currentIndex) {
    currentIndex--;
  }
  renderMailboxTabs();
}

async function createEmail(customAddress) {
  try {
    $('emailAddress').placeholder = '创建邮箱中...';
    showLoading(true);
    const body = {};
    if (customAddress) {
      body.address = customAddress;
    } else {
      const rand = Math.random().toString(36).substring(2, 10);
      body.address = rand + '@deltajohnsons.com';
    }
    const res = await fetch(`${API}/emails/create`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || '创建失败');
    }
    const data = await res.json();
    return {
      address: data.address,
      token: data.token,
      id: data.id,
      createdAt: Date.now(),
    };
  } catch (err) {
    alert('创建邮箱失败：' + err.message);
    throw err;
  } finally {
    showLoading(false);
  }
}

async function pollMessages() {
  const mb = getCurrentMailbox();
  if (!mb) return;
  try {
    const res = await fetch(`${API}/emails/${mb.token}/messages`);
    if (!res.ok) {
      const err = await res.json();
      if (err.error && err.error.includes('401')) {
        return;
      }
      return;
    }
    const data = await res.json();
    const msgs = data.messages || [];
    $('msgCount').textContent = msgs.length;
    $('badgeCount').textContent = msgs.length;
    renderMessages(msgs);
    $('emptyState').style.display = msgs.length === 0 ? 'block' : 'none';
  } catch (err) {
    // silent
  }
}

function renderMessages(msgs) {
  const tbody = $('msgBody');
  let hasNew = false;
  for (const msg of msgs) {
    if (displayedMsgIds.has(msg.id)) continue;
    displayedMsgIds.add(msg.id);
    hasNew = true;
    const tr = document.createElement('tr');
    tr.className = 'new';
    tr.dataset.id = msg.id;
    tr.innerHTML = `
      <td class="sender">${escapeHtml(msg.from?.name || msg.from?.address || '未知')}</td>
      <td class="subject">${escapeHtml(msg.subject || '(无主题)')}</td>
      <td class="time">${formatTime(msg.createdAt)}</td>
    `;
    tr.addEventListener('click', () => openMessage(msg.id));
    tbody.prepend(tr);
  }
}

async function openMessage(msgId) {
  const mb = getCurrentMailbox();
  if (!mb) return;
  try {
    const res = await fetch(`${API}/emails/${mb.token}/messages/${msgId}`);
    if (!res.ok) return;
    const data = await res.json();
    const from = data.from?.name || data.from?.address || '';
    const subject = data.subject || '(无主题)';
    const date = formatTime(data.createdAt);
    let htmlContent = '';
    if (data.html && data.html.length > 0) {
      htmlContent = data.html[0];
    } else if (data.text && data.text.length > 0) {
      htmlContent = '<pre style="white-space:pre-wrap;font-family:inherit;font-size:14px;">' + escapeHtml(data.text[0]) + '</pre>';
    } else {
      htmlContent = '<p style="color:#999;">(无正文内容)</p>';
    }
    $('modalSubject').textContent = subject;
    $('modalFrom').textContent = from;
    $('modalDate').textContent = date;
    $('modalContent').innerHTML = htmlContent;
    $('modalOverlay').classList.add('open');
  } catch (err) {
    // silent
  }
}

function escapeHtml(str) {
  if (!str) return '';
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
}

function startPolling() {
  if (pollTimer) clearInterval(pollTimer);
  pollMessages();
  pollTimer = setInterval(pollMessages, 3000);
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function renewEmail() {
  if (!confirm('确定要生成新地址吗？当前邮箱的邮件将无法查看。')) return;
  addNewMailbox();
}

// ===== Event Listeners =====

$('copyBtn').addEventListener('click', () => {
  const mb = getCurrentMailbox();
  if (!mb) return;
  navigator.clipboard.writeText(mb.address).then(() => {
    const orig = $('copyBtn').textContent;
    $('copyBtn').textContent = '&#10004; 已复制';
    setTimeout(() => { $('copyBtn').textContent = orig; }, 1500);
  }).catch(() => alert('复制失败'));
});

$('renewBtn').addEventListener('click', renewEmail);
$('renewNavBtn').addEventListener('click', (e) => { e.preventDefault(); renewEmail(); });

$('btnNewMailbox').addEventListener('click', () => addNewMailbox());

$('customToggle').addEventListener('click', () => {
  $('customBody').classList.toggle('open');
});

$('customCreateBtn').addEventListener('click', async () => {
  const user = $('customUser').value.trim();
  if (!user) { alert('请输入用户名'); return; }
  if (!/^[a-zA-Z0-9._-]+$/.test(user)) { alert('用户名只允许字母、数字、.、_、-'); return; }
  const addr = user + '@deltajohnsons.com';
  await addNewMailbox(addr);
  $('customBody').classList.remove('open');
  $('customUser').value = '';
});

$('modalClose').addEventListener('click', () => {
  $('modalOverlay').classList.remove('open');
});

$('modalOverlay').addEventListener('click', (e) => {
  if (e.target === $('modalOverlay')) {
    $('modalOverlay').classList.remove('open');
  }
});

// ===== Init =====
(async () => {
  try {
    const first = await createEmail();
    mailboxes.push(first);
    renderMailboxTabs();
    switchMailbox(0);
  } catch (err) {
    // createEmail already shows alert on failure
  }
})();