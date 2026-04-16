/**
 * admin.js - JavaScript for admin pages.
 *
 * Responsibilities:
 *  - Auto-submit filter dropdowns on change
 *  - Confirm dialogs for destructive actions
 *  - Auto-dismiss flash messages
 *  - Highlight search terms in table text
 */

document.addEventListener('DOMContentLoaded', () => {

  // ── Auto-submit select filters ────────────────────────────────────────────
  document.querySelectorAll('select[name="type"], select[name="user_id"]').forEach(sel => {
    sel.addEventListener('change', () => sel.closest('form').submit());
  });

  // ── Confirm on toggle-active forms (belt + suspenders) ───────────────────
  document.querySelectorAll('form[data-confirm]').forEach(form => {
    form.addEventListener('submit', e => {
      if (!confirm(form.dataset.confirm)) e.preventDefault();
    });
  });

  // ── Auto-dismiss flash messages after 6 s ────────────────────────────────
  setTimeout(() => {
    document.querySelectorAll('.flash-container .alert').forEach(el => {
      const inst = bootstrap.Alert.getOrCreateInstance(el);
      inst.close();
    });
  }, 6000);

  // ── Highlight search term in table cells ─────────────────────────────────
  const searchInput = document.querySelector('input[name="search"]');
  if (searchInput && searchInput.value.trim()) {
    highlightText(searchInput.value.trim());
  }

});

/**
 * Walk all <td> elements and wrap matched text in a <mark>.
 */
function highlightText(term) {
  const escapedTerm = term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const regex = new RegExp(`(${escapedTerm})`, 'gi');

  document.querySelectorAll('tbody td').forEach(td => {
    // Only process text nodes; skip elements that contain child elements (icons etc.)
    td.childNodes.forEach(node => {
      if (node.nodeType !== Node.TEXT_NODE) return;
      const text = node.textContent;
      if (!regex.test(text)) return;
      const span = document.createElement('span');
      span.innerHTML = text.replace(regex, '<mark class="bg-warning px-0">$1</mark>');
      node.replaceWith(span);
    });
  });
}
