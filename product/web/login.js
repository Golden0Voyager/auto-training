(function () {
  'use strict';

  const form = document.getElementById('login-form');
  const status = document.getElementById('login-status');
  const submit = document.getElementById('login-submit');
  const params = new URLSearchParams(window.location.search);

  if (params.get('error') === 'invalid') {
    status.textContent = '登录链接无效或已过期，请重新发送。';
    status.className = 'status status--error';
  }

  form.addEventListener('submit', async function (event) {
    event.preventDefault();
    const email = document.getElementById('login-email').value.trim();
    const invite = document.getElementById('login-invite').value.trim();
    if (!email) {
      status.textContent = '请填邮箱。';
      status.className = 'status status--error';
      return;
    }

    submit.disabled = true;
    status.textContent = '正在发送…';
    status.className = 'status';
    try {
      const response = await fetch('/api/auth/request', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email, invite_code: invite || null }),
      });
      if (!response.ok) {
        throw new Error('request failed');
      }
      form.reset();
      status.textContent = '如果邮箱有效（首次登录还需有效邀请码），登录链接已发送。';
      status.className = 'status status--ok';
    } catch (error) {
      status.textContent = '发送失败，请稍后再试。';
      status.className = 'status status--error';
    } finally {
      submit.disabled = false;
    }
  });
})();
