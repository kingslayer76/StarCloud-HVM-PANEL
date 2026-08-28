/* =====================================================================
   starcloud-theme.js
   Theme behaviour shared by every page. Ported from the source panel's
   templates/base.html client-side code (sidebar toggle, dropdowns, modal,
   toast, formatters) plus a dark/light/auto switcher.

   No new CSS is introduced: every element this script touches uses classes
   that already exist in starcloud-theme.css.
   ===================================================================== */
(function () {
    'use strict';

    /* ---------- theme (dark | light | auto) ---------- */
    var THEME_KEY = 'sc-theme';

    function applyTheme(mode) {
        var root = document.documentElement;
        if (mode === 'auto') {
            root.setAttribute('data-theme-mode', 'auto');
            var prefersLight = window.matchMedia && window.matchMedia('(prefers-color-scheme: light)').matches;
            root.setAttribute('data-theme', prefersLight ? 'light' : 'dark');
        } else {
            root.removeAttribute('data-theme-mode');
            root.setAttribute('data-theme', mode);
        }
        var btns = document.querySelectorAll('[data-theme-btn]');
        for (var i = 0; i < btns.length; i++) {
            var icon = btns[i].querySelector('i');
            if (icon) {
                icon.className = mode === 'light' ? 'fas fa-sun'
                    : mode === 'auto' ? 'fas fa-circle-half-stroke'
                    : 'fas fa-moon';
            }
            btns[i].setAttribute('title', 'Theme: ' + mode);
            if (btns[i].classList.contains('active-mode')) {
                btns[i].classList.remove('active-mode');
            }
        }
        var active = document.querySelector('[data-theme-set="' + mode + '"]');
        if (active) { active.classList.add('active-mode'); }
    }

    function initTheme() {
        var saved = null;
        try { saved = localStorage.getItem(THEME_KEY); } catch (_) {}
        if (saved === 'light' || saved === 'dark' || saved === 'auto') {
            applyTheme(saved);
        }
        document.addEventListener('click', function (e) {
            var setter = e.target.closest && e.target.closest('[data-theme-set]');
            if (setter) {
                var mode = setter.getAttribute('data-theme-set');
                try { localStorage.setItem(THEME_KEY, mode); } catch (_) {}
                applyTheme(mode);
                return;
            }
            var cycle = e.target.closest && e.target.closest('[data-theme-btn]');
            if (cycle) {
                var order = ['dark', 'light', 'auto'];
                var current = document.documentElement.getAttribute('data-theme-mode') === 'auto'
                    ? 'auto'
                    : (document.documentElement.getAttribute('data-theme') || 'dark');
                var next = order[(order.indexOf(current) + 1) % order.length];
                try { localStorage.setItem(THEME_KEY, next); } catch (_) {}
                applyTheme(next);
            }
        });
        if (window.matchMedia) {
            try {
                window.matchMedia('(prefers-color-scheme: light)').addEventListener('change', function (e) {
                    if (document.documentElement.getAttribute('data-theme-mode') === 'auto') {
                        document.documentElement.setAttribute('data-theme', e.matches ? 'light' : 'dark');
                    }
                });
            } catch (_) {}
        }
    }

    /* ---------- mobile sidebar ---------- */
    function initMobileMenu() {
        var menuToggle = document.getElementById('menuToggle');
        var sidebar = document.getElementById('sidebar');
        if (!menuToggle || !sidebar) { return; }

        menuToggle.addEventListener('click', function () {
            sidebar.classList.toggle('mobile-open');
        });

        document.addEventListener('click', function (e) {
            if (sidebar.classList.contains('mobile-open') &&
                !sidebar.contains(e.target) && !menuToggle.contains(e.target)) {
                sidebar.classList.remove('mobile-open');
            }
        });

        window.addEventListener('resize', function () {
            if (window.innerWidth > 768) { sidebar.classList.remove('mobile-open'); }
        });
    }

    /* ---------- header dropdowns (user menu + notifications) ---------- */
    function bindDropdown(btnId, panelId) {
        var btn = document.getElementById(btnId);
        var panel = document.getElementById(panelId);
        if (!btn || !panel) { return; }

        btn.addEventListener('click', function (e) {
            e.stopPropagation();
            panel.classList.toggle('show');
        });
        document.addEventListener('click', function (e) {
            if (!panel.contains(e.target) && !btn.contains(e.target)) {
                panel.classList.remove('show');
            }
        });
    }

    function initDropdowns() {
        bindDropdown('userMenuBtn', 'userDropdown');
        bindDropdown('notificationsBtn', 'notificationsPanel');
    }

    /* ---------- modals ---------- */
    function initModals() {
        document.addEventListener('click', function (e) {
            var opener = e.target.closest && e.target.closest('[data-modal-open]');
            if (opener) {
                var m = document.getElementById(opener.getAttribute('data-modal-open'));
                if (m) { m.classList.add('show'); }
                return;
            }
            var closer = e.target.closest && e.target.closest('[data-modal-close]');
            if (closer) {
                var wrap = closer.closest('.modal');
                if (wrap) { wrap.classList.remove('show'); }
            }
        });
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') {
                var open = document.querySelectorAll('.modal.show');
                for (var i = 0; i < open.length; i++) { open[i].classList.remove('show'); }
            }
        });
    }

    /* ---------- toast (same markup as the panel's showToast) ---------- */
    function showToast(message, type) {
        type = type || 'info';
        var toast = document.createElement('div');
        toast.className = 'alert alert-' + type;
        toast.style.position = 'fixed';
        toast.style.top = '20px';
        toast.style.right = '20px';
        toast.style.zIndex = '9999';
        toast.style.maxWidth = '300px';

        var icon = type === 'success' ? 'check-circle'
            : type === 'danger' ? 'exclamation-circle'
            : type === 'warning' ? 'exclamation-triangle' : 'info-circle';

        toast.innerHTML =
            '<i class="fas fa-' + icon + '"></i>' +
            '<span>' + message + '</span>' +
            '<button class="btn-close" style="margin-left:auto;background:none;border:none;color:currentColor;cursor:pointer;">' +
            '<i class="fas fa-times"></i></button>';

        document.body.appendChild(toast);
        toast.querySelector('.btn-close').addEventListener('click', function () { toast.remove(); });
        setTimeout(function () { if (toast.parentNode) { toast.remove(); } }, 5000);
    }

    /* ---------- loading overlay ---------- */
    function showLoading() {
        var el = document.getElementById('loadingModal');
        if (el) { el.classList.add('show'); }
    }
    function hideLoading() {
        var el = document.getElementById('loadingModal');
        if (el) { el.classList.remove('show'); }
    }

    /* ---------- formatters (copied from the panel) ---------- */
    function formatBytes(bytes, decimals) {
        decimals = decimals === undefined ? 2 : decimals;
        if (!bytes || bytes === 0) { return '0 B'; }
        var k = 1024;
        var dm = decimals < 0 ? 0 : decimals;
        var sizes = ['B', 'KB', 'MB', 'GB', 'TB', 'PB'];
        var i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(dm)) + ' ' + sizes[i];
    }

    function formatDate(date) {
        if (!date) { return 'Never'; }
        var d = new Date(date);
        var diff = (new Date() - d) / 1000;
        if (diff < 60) { return 'just now'; }
        if (diff < 3600) { return Math.floor(diff / 60) + ' minutes ago'; }
        if (diff < 86400) { return Math.floor(diff / 3600) + ' hours ago'; }
        if (diff < 604800) { return Math.floor(diff / 86400) + ' days ago'; }
        return d.toLocaleDateString();
    }

    window.StarCloudTheme = {
        applyTheme: applyTheme,
        showToast: showToast,
        showLoading: showLoading,
        hideLoading: hideLoading,
        formatBytes: formatBytes,
        formatDate: formatDate
    };

    document.addEventListener('DOMContentLoaded', function () {
        initTheme();
        initMobileMenu();
        initDropdowns();
        initModals();
    });
})();
