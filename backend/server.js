const express = require('express');
const fetch = require('node-fetch');

const app = express();
const PORT = 3000;

const API_BASE = 'https://api.mail.tm';

app.use(express.json());
app.use(express.urlencoded({ extended: true }));

app.use((req, res, next) => {
  res.header('Access-Control-Allow-Origin', '*');
  res.header('Access-Control-Allow-Headers', 'Origin, X-Requested-With, Content-Type, Accept, Authorization');
  res.header('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS');
  if (req.method === 'OPTIONS') return res.sendStatus(200);
  next();
});

function randomPassword() {
  const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789!@#$%^&*';
  let pwd = '';
  for (let i = 0; i < 16; i++) {
    pwd += chars.charAt(Math.floor(Math.random() * chars.length));
  }
  return pwd;
}

async function fetchJSON(url, options = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...options.headers },
    ...options,
  });
  const text = await res.text();
  let data = {};
  if (text) {
    try {
      data = JSON.parse(text);
    } catch (e) {
      data = {};
    }
  }
  if (!res.ok) {
    const err = new Error(data.message || data.detail || `HTTP ${res.status}`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

app.post('/emails/create', async (req, res) => {
  try {
    const password = randomPassword();
    let address = req.body.address;

    if (!address) {
      const randomStr = Math.random().toString(36).substring(2, 10);
      address = `temp${randomStr}@deltajohnsons.com`;
    }

    const accountBody = { password, address };

    const account = await fetchJSON(`${API_BASE}/accounts`, {
      method: 'POST',
      body: JSON.stringify(accountBody),
    });

    const tokenData = await fetchJSON(`${API_BASE}/token`, {
      method: 'POST',
      body: JSON.stringify({ address: account.address, password }),
    });

    res.json({ address: account.address, token: tokenData.token });
  } catch (err) {
    console.error('Create email error:', err);
    res.status(err.status || 500).json({ error: err.message });
  }
});

app.get('/emails/:token/messages', async (req, res) => {
  try {
    const { token } = req.params;
    const data = await fetchJSON(`${API_BASE}/messages`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    res.json({ messages: data['hydra:member'] || data });
  } catch (err) {
    console.error('Get messages error:', err);
    res.status(err.status || 500).json({ error: err.message });
  }
});

app.get('/emails/:token/messages/:id', async (req, res) => {
  try {
    const { token, id } = req.params;
    const data = await fetchJSON(`${API_BASE}/messages/${id}`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    res.json(data);
  } catch (err) {
    console.error('Get message detail error:', err);
    res.status(err.status || 500).json({ error: err.message });
  }
});

app.listen(PORT, () => {
  console.log(`Temp Mail backend running on http://localhost:${PORT}`);
});