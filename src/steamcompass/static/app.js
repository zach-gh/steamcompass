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
