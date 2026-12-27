/* =====================================================================
   SIPRO-BESI — Intentional Motion Controller
   Lightweight vanilla JS: sessionStorage splash, role transition, logout curtain.
   Respects prefers-reduced-motion and modifier-key clicks.
   ===================================================================== */
(function () {
  var REDUCED = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* 1. Initial Load Splash (once per tab session) */
  var splash = document.getElementById('sbSplash');
  if (splash) {
    if (REDUCED || !document.documentElement.classList.contains('sb-splash-active')) {
      splash.remove();
      document.documentElement.classList.remove('sb-splash-active');
    } else {
      try { sessionStorage.setItem('sipro_splash_seen', '1'); } catch (e) {}
      setTimeout(function () {
        splash.classList.add('is-leaving');
        setTimeout(function () {
          document.documentElement.classList.remove('sb-splash-active');
          splash.remove();
        }, 500);
      }, 860);
    }
  }

  /* 2. Role-Specific Login Transition (Admin / Kasir / Pemilik) */
  var roleOverlay = document.getElementById('sbRoleOverlay');
  if (roleOverlay) {
    if (REDUCED) {
      roleOverlay.remove();
    } else {
      var role = roleOverlay.getAttribute('data-role') || 'admin';
      var holdMs = role === 'kasir' ? 520 : (role === 'pemilik' ? 840 : 720);
      var exitMs = role === 'kasir' ? 360 : (role === 'pemilik' ? 500 : 440);
      setTimeout(function () {
        roleOverlay.classList.add('is-leaving');
        setTimeout(function () {
          roleOverlay.remove();
        }, exitMs);
      }, holdMs);
    }
  }

  /* 3. Logout Curtain Transition (400–520ms) */
  var logoutOverlay = document.getElementById('sbLogoutOverlay');
  var sedangLogout = false;
  document.addEventListener('click', function (e) {
    if (sedangLogout || REDUCED || !logoutOverlay) return;
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    var link = e.target.closest('a[data-logout="true"], a[href="/logout"]');
    if (!link) return;
    var tujuan = link.getAttribute('href');
    if (!tujuan) return;
    e.preventDefault();
    sedangLogout = true;
    // Close open profile dropdowns cleanly
    document.querySelectorAll('details.profil[open]').forEach(function (d) { d.removeAttribute('open'); });
    // Trigger CSS fade + dimmed logo + closing line
    logoutOverlay.removeAttribute('hidden');
    void logoutOverlay.offsetWidth;
    logoutOverlay.classList.add('is-active');
    setTimeout(function () {
      window.location.href = tujuan;
    }, 460);
  });
})();
