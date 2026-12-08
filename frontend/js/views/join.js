// Join screen: one code box. The server sets the session cookie.

export default {
  id: 'join',
  label: 'Join',
  icon: 'access',

  mount(el, ctx) {
    const { ui, api } = ctx;
    el.innerHTML = `<div class="join">
      <div class="card join-card">
        <div class="brand"><span class="mark" aria-hidden="true">CX</span><span>Co-X</span></div>
        <h1>Join the team</h1>
        <p class="muted">Co-X is a shared workspace for the five people at Refoldly, a made-up company. Enter the code you were given.</p>
        <form class="join-form" autocomplete="off">
          <label for="join-code" class="eyebrow">Your code</label>
          <input id="join-code" name="code" type="password" autocomplete="off" autocapitalize="off" spellcheck="false" required aria-describedby="join-msg">
          <p class="join-msg" id="join-msg" role="alert" hidden></p>
          <button class="btn primary" type="submit">Join</button>
        </form>
      </div>
    </div>`;
    const form = el.querySelector('form');
    const input = form.elements.code;
    const msg = el.querySelector('#join-msg');
    const button = form.querySelector('button');
    input.focus();

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const code = input.value.trim();
      if (!code) return;
      button.disabled = true;
      msg.hidden = true;
      try {
        await api.join(code);
      } catch (err) {
        msg.textContent = err?.status === 0
          ? "Can't reach the Co-X backend. Check that the server is running."
          : err?.detail || "That code didn't work.";
        msg.hidden = false;
        button.disabled = false;
        input.select();
        return;
      }
      input.value = '';
      await ctx.onJoined();
    });
  },
};
