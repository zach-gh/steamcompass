'use strict';
// Delegate handlers so protected HTMX swaps retain keyboard/click behavior.
document.addEventListener('click', function (event) {
  const collapse = event.target.closest('.collapse');
  if (collapse) {
    const collapsed = document.body.classList.toggle('compact');
    collapse.setAttribute('aria-expanded', String(!collapsed));
    collapse.setAttribute('aria-label', collapsed ? 'Expand navigation' : 'Collapse navigation');
  }
  const reveal = event.target.closest('#reveal-token');
  if (reveal) {
    document.querySelector('#activation').type = 'text';
    reveal.hidden = true;
  }
});

// Only server-selected branded failures may replace the page on error status.
document.addEventListener('htmx:beforeSwap', function (event) {
  if (event.detail.xhr.getResponseHeader('HX-Retarget') === 'body') {
    event.detail.shouldSwap = true;
    event.detail.isError = false;
  }
});

// Switching profile also replaces the navigation. Keep the collapsed state
// and return keyboard users to the new profile's content.
document.addEventListener('htmx:afterSettle', function (event) {
  const form = event.detail.requestConfig?.elt;
  if (form?.matches('.library-filters')) {
    document.querySelector('#main .section-heading h2[tabindex="-1"]')?.focus();
  }
  if (!form?.matches('.profile-picker')) return;
  const collapse = document.querySelector('.collapse');
  if (collapse && document.body.classList.contains('compact')) {
    collapse.setAttribute('aria-expanded', 'false');
    collapse.setAttribute('aria-label', 'Expand navigation');
  }
  document.querySelector('#main')?.focus();
});

function showSelectionCount() {
  const counter = document.querySelector('#selection-count');
  if (!counter) return;
  const count = document.querySelectorAll('.backlog-select input:checked').length;
  counter.textContent = count ? ' (' + count + ')' : '';
  const toggle = document.querySelector('#toggle-selection');
  toggle.hidden = false;
  toggle.textContent = count ? 'Clear selection' : 'Select this page';
  document.querySelector('.bulk-actions .primary').disabled = !count;
}
document.addEventListener('change', function (event) {
  if (event.target.matches('.backlog-select input')) showSelectionCount();
});
document.addEventListener('click', function (event) {
  if (event.target.id !== 'toggle-selection') return;
  const select = !document.querySelector('.backlog-select input:checked');
  document.querySelectorAll('.backlog-select input').forEach(input => input.checked = select);
  showSelectionCount();
});
window.addEventListener('pageshow', showSelectionCount);
document.addEventListener('htmx:afterSettle', showSelectionCount);

// Let the next control receive focus without leaving the account menu over it.
function dismissOutsideMenu(event) {
  const menu = document.querySelector('.mobile-menu[open]');
  if (menu && !menu.contains(event.target)) menu.open = false;
}
document.addEventListener('focusin', dismissOutsideMenu);
document.addEventListener('pointerdown', dismissOutsideMenu);
document.addEventListener('keydown', function (event) {
  if (event.key !== 'Escape') return;
  const menu = event.target.closest('.mobile-menu[open]');
  if (menu) {
    menu.open = false;
    menu.querySelector('summary').focus();
  }
});
